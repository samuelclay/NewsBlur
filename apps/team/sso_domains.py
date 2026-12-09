"""A team's domains for single sign-on as its Security tab reads and changes them (apps/team/sso_views.py,
/team/sso/domains), and the daily check that each verified domain still has its record (apps/team/tasks.py
RecheckTeamDomains). The table is apps/team/models.py TeamDomain.

Who may do what: the team's owner adds, verifies and removes a domain; a manager reads the list without the record's
value; a member and anyone off the team read nothing. Every change is made under the team row lock, the first lock
every team change takes, with the acting seat and apps/team/sso_policy.py is_enterprise read again under it, and
returns a failure reason (apps/team/sso_views.py SSO_FAILURE_MESSAGES) or None.

A lookup asks for the TXT records at _newsblur.<domain> with a resolver whose lifetime is LOOKUP_LIFETIME seconds, and
only a string equal to the record's value passes. DNS saying there is no such name or no TXT there is NOT_FOUND; a
timeout or any other failure to get an answer is UNANSWERED (lookup_record). Verify counts both as a record not found
yet, makes one lookup every VERIFY_EVERY for a domain at most, and holds no lock while it waits on DNS. The daily check
asks once more after an UNANSWERED lookup before it counts a miss.

An Activity entry names a domain by its id, its encoded form and the name a person reads; never the record's value."""

import datetime
import ipaddress
import re
import secrets
import urllib.parse

import idna
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.utils.translation import gettext
from dns.exception import DNSException
from dns.resolver import NXDOMAIN, NoAnswer, Resolver

from apps.notifications.checkups import DATE_FORMAT
from apps.profile.models import Profile
from apps.team import grants
from apps.team.models import (
    Team,
    TeamActivity,
    TeamDomain,
    TeamMember,
    TeamSSOConnection,
)
from apps.team.notify_feedlist import person
from apps.team.public_domains import NEWSBLUR, PUBLIC, never_claimable
from apps.team.sso_policy import ENTERPRISE_ONLY, is_enterprise
from utils import log as logging
from utils.languages import account_translation

# sso_domains.py: the longest any lookup waits for DNS, every server tried included.
LOOKUP_LIFETIME = 5
VERIFY_EVERY = datetime.timedelta(seconds=10)
MAX_DOMAIN_LENGTH = 253
LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")

FOUND = "found"
MISMATCH = "mismatch"
NOT_FOUND = "not_found"
UNANSWERED = "unanswered"

STATE_WAITING = "waiting"
STATE_VERIFIED = "verified"
STATE_FAILING = "failing"
STATE_LOST = "lost"

DOMAIN_ADDED = "domain_added"
DOMAIN_VERIFIED = "domain_verified"
DOMAIN_FAILING = "domain_failing"
DOMAIN_UNVERIFIED = "domain_unverified"
DOMAIN_REMOVED = "domain_removed"

# sso_domains.py: the team's last domain that counts can't be removed while the team requires single sign-on
# (apps/team/sso_require.py).
LAST_DOMAIN = "require_sso_last_domain"

EMAIL_FAILING = "failing"
EMAIL_LOST = "lost"


def clean_domain(value):
    """(domain, None) for a name a team may add: surrounding spaces and a trailing dot dropped, lowercase, IDNA
    encoded, a host name of two or more labels that isn't an IP address, at most MAX_DOMAIN_LENGTH characters, and
    neither a mail provider's nor NewsBlur's (apps/team/public_domains.py). Else (domain or None, reason):
    - domain_has_at or domain_has_path for an email address or a web address pasted in, with the domain it names when
      that is one a team may add, so the sentence can say what to type;
    - public_domain or newsblur_domain, with the domain, also when an address pasted in names one;
    - invalid_domain for anything else."""
    text = (value or "").strip()
    if "@" in text:
        return _named_in_address(text.rpartition("@")[2], "domain_has_at")
    if any(ch in text for ch in "/?#"):
        return _named_in_address(text, "domain_has_path")
    domain = _encoded(text)
    if domain is None:
        return None, "invalid_domain"
    claim = never_claimable(domain)
    if claim == PUBLIC:
        return domain, "public_domain"
    if claim == NEWSBLUR:
        return domain, "newsblur_domain"
    return domain, None


def display_name(domain):
    """The name a person reads for an encoded domain: bücher.de for xn--bcher-kva.de."""
    try:
        return idna.decode(domain)
    except (idna.IDNAError, UnicodeError):
        return domain


def domains_listing(team, seat):
    """The team's domains, oldest first, as its owner or a manager reads them, each with its state, the record's name,
    and the record's value for the owner alone. One query."""
    with_value = seat.role == TeamMember.ROLE_OWNER
    rows = TeamDomain.objects.filter(team_id=team.pk).select_related("created_by").order_by("pk")
    return {
        "domains": [_domain_answer(row, with_value) for row in rows],
        "domains_limit": TeamDomain.DOMAINS_PER_TEAM,
    }


def encoded_domain(text):
    """text as a domain is kept (lowercase, IDNA encoded), or None for one that isn't a domain a team could hold."""
    return _encoded(text)


def verified_domain_of(team_id, email):
    """The team's domain an email address is on when that domain counts for single sign-on now
    (apps/team/sso_people.py): verified, and if its record went missing, still inside LOSE_AFTER of failing_since,
    though the daily check hasn't taken the verification away yet. A domain that lost its verification, one still
    waiting for its record and another team's never count. None for those, and for no email or one that names no
    domain. One query."""
    local, at, host = (email or "").strip().rpartition("@")
    if not at or not local:
        return None
    domain = _encoded(host)
    if domain is None:
        return None
    row = TeamDomain.objects.filter(team_id=team_id, domain=domain, verified_date__isnull=False).first()
    if row is None:
        return None
    if row.failing_since and datetime.datetime.now() - row.failing_since >= TeamDomain.LOSE_AFTER:
        return None
    return row


def counting_domains():
    """Every team's domains that count for single sign-on now, as verified_domain_of counts one: verified, and if its
    record went missing, still inside LOSE_AFTER of failing_since. A query, not yet run (apps/team/sso_find.py).
    """
    return TeamDomain.objects.filter(verified_date__isnull=False).exclude(
        failing_since__lte=datetime.datetime.now() - TeamDomain.LOSE_AFTER
    )


def domain_state(row):
    """waiting: added, its record not found yet, or never verified; verified; failing: verified, its record missing
    since failing_since; lost: its record went missing for LOSE_AFTER, so it is no longer verified."""
    if row.verified_date:
        return STATE_FAILING if row.failing_since else STATE_VERIFIED
    return STATE_LOST if row.failing_since else STATE_WAITING


def add_domain(member, domain):
    """Add domain (clean_domain) to the seat member's team, waiting for its record, with a token of its own. Returns
    (its id, None) or (None, reason)."""
    with transaction.atomic():
        team, seat, reason = _locked_owner(member)
        if reason:
            return None, reason
        rows = TeamDomain.objects.filter(team_id=team.pk)
        if rows.filter(domain=domain).exists():
            return None, "domain_listed"
        if rows.count() >= TeamDomain.DOMAINS_PER_TEAM:
            return None, "too_many_domains"
        row = TeamDomain.objects.create(
            team=team, domain=domain, token=secrets.token_urlsafe(24), created_by=seat.user
        )
        TeamActivity.log(team, seat.user, DOMAIN_ADDED, **_details(row))
    return row.pk, None


def verify_domain(member, domain_id):
    """Look for the record of one of the team's domains and, when it matches, verify the domain, or clear failing_since
    of one already verified. Returns (reason, row), row being the domain as read (for the sentence that names it), or
    (None, row). Another team holding the domain verified is settled by team_domain_one_verified alone, so two teams
    verifying at the same moment end with one of them told domain_taken."""
    with transaction.atomic():
        team, seat, row, reason = _locked_domain(member, domain_id)
        if reason:
            return reason, row
        now = datetime.datetime.now()
        if row.last_checked_date and now - row.last_checked_date < VERIFY_EVERY:
            return "verify_too_soon", row
        row.last_checked_date = now
        row.save(update_fields=["last_checked_date"])
    outcome = lookup_record(row.domain, row.record_value)
    if outcome in (NOT_FOUND, UNANSWERED):
        return "record_not_found", row
    if outcome == MISMATCH:
        return "record_mismatch", row
    with transaction.atomic():
        team, seat, row, reason = _locked_domain(member, domain_id)
        if reason:
            return reason, row
        if row.verified_date and not row.failing_since:
            return None, row
        again = bool(row.verified_date)
        if not again:
            row.verified_date = datetime.datetime.now()
        row.failing_since = None
        try:
            with transaction.atomic():
                row.save(update_fields=["verified_date", "failing_since"])
        except IntegrityError:
            return "domain_taken", row
        if again:
            TeamActivity.log(team, seat.user, DOMAIN_VERIFIED, again=True, **_details(row))
        else:
            TeamActivity.log(team, seat.user, DOMAIN_VERIFIED, **_details(row))
    return None, row


def remove_domain(member, domain_id):
    """Remove one of the team's domains, verified or not. Once removed, any team may verify it. While the team
    requires single sign-on (apps/team/sso_require.py), its last domain that counts (counting_domains) stays:
    require_sso_last_domain."""
    with transaction.atomic():
        team, seat, row, reason = _locked_domain(member, domain_id)
        if reason:
            return reason
        if _is_last_required_domain(team, row):
            return LAST_DOMAIN
        details = _details(row)
        was_verified = row.verified_date is not None
        row.delete()
        TeamActivity.log(team, seat.user, DOMAIN_REMOVED, was_verified=was_verified, **details)
    return None


def lookup_record(domain, value):
    """FOUND when a TXT record at _newsblur.<domain> equals value, MISMATCH when TXT records are there but none equals
    it, NOT_FOUND when DNS answers that there is no such name or no TXT record there, and UNANSWERED when no answer
    came: a timeout, no server answering, or any other DNS or network error. The lookup lasts LOOKUP_LIFETIME seconds
    at most, and no DNS error is raised."""
    try:
        resolver = Resolver()
        resolver.timeout = LOOKUP_LIFETIME
        resolver.lifetime = LOOKUP_LIFETIME
        answer = resolver.resolve(TeamDomain.RECORD_PREFIX + domain + ".", "TXT", lifetime=LOOKUP_LIFETIME)
        values = [b"".join(rdata.strings) for rdata in answer]
    except (NXDOMAIN, NoAnswer):
        return NOT_FOUND
    except (DNSException, OSError):
        return UNANSWERED
    if value.encode("ascii") in values:
        return FOUND
    return MISMATCH if values else NOT_FOUND


def recheck_team_domains():
    """RecheckTeamDomains (apps/team/tasks.py): one lookup for each verified domain of an active Premium Team
    Enterprise team, and a second at once after one that got no answer (_daily_lookup). The first miss sets failing_since, logs domain_failing and emails the owner once; the record found
    again clears it; still missing LOSE_AFTER after the first miss, the domain loses its verification, with
    domain_unverified and a second email. A domain whose check breaks is left as it was until tomorrow and never stops
    the others. Returns how many domains were checked."""
    domain_ids = list(
        TeamDomain.objects.filter(
            verified_date__isnull=False,
            team__plan=Team.PLAN_TEAM_ENTERPRISE,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
        )
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    checked = 0
    for domain_id in domain_ids:
        try:
            checked += _recheck_domain(domain_id)
        except Exception as e:
            # sso_domains.py: whatever broke one domain's check, the others still run today.
            logging.info(" ---> ~FRCouldn't recheck team domain %s: %r" % (domain_id, e))
    return checked


def send_domain_email(domain_id, event):
    """The email to the team's owner that a verified domain's record went missing (EMAIL_FAILING) or that the domain
    lost its verification (EMAIL_LOST), in their language, naming the domain, the team and the record's name, and
    linking to the team dialog. Nothing is sent once the domain has left that state, is gone, or its team can't use
    single sign-on."""
    row = TeamDomain.objects.select_related("team__owner").filter(pk=domain_id).first()
    if row is None or not is_enterprise(row.team):
        return
    if event == EMAIL_FAILING and domain_state(row) != STATE_FAILING:
        return
    if event == EMAIL_LOST and domain_state(row) != STATE_LOST:
        return
    owner = row.team.owner
    if not owner.email:
        logging.user(owner, "~FMNot sending team domain email, no email address")
        return
    profile = Profile.objects.get(user=owner)
    name = display_name(row.domain)
    data = {
        "user": owner,
        "team_name": row.team.name,
        "domain": name,
        "record_name": row.record_name,
        "lose_date": row.failing_since + TeamDomain.LOSE_AFTER,
        "days": TeamDomain.LOSE_AFTER.days,
    }
    with account_translation(profile):
        if event == EMAIL_FAILING:
            text = render_to_string("mail/email_team_domain_failing.txt", data)
            html = render_to_string("mail/email_team_domain_failing.xhtml", data)
            subject = gettext("%(domain)s stopped verifying") % {"domain": name}
        else:
            text = render_to_string("mail/email_team_domain_lost.txt", data)
            html = render_to_string("mail/email_team_domain_lost.xhtml", data)
            subject = gettext("%(domain)s is no longer verified") % {"domain": name}
    grants._send(profile, subject, text, html, "team_domain_%s" % event)


def _recheck_domain(domain_id):
    """One domain's daily check (recheck_team_domains): its lookup with no lock held, then what it found written under
    the team row lock, as long as the domain is still verified on a team that may use single sign-on. Returns 1 when
    it was checked, else 0."""
    row = TeamDomain.objects.select_related("team").filter(pk=domain_id).first()
    if row is None or row.verified_date is None or not is_enterprise(row.team):
        return 0
    outcome = _daily_lookup(row)
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=row.team_id).first()
        row = TeamDomain.objects.filter(pk=domain_id).first()
        if team is None or row is None or row.verified_date is None or not is_enterprise(team):
            return 0
        now = datetime.datetime.now()
        row.last_checked_date = now
        if outcome == FOUND:
            if row.failing_since:
                row.failing_since = None
                TeamActivity.log(team, None, DOMAIN_VERIFIED, again=True, **_details(row))
        elif row.failing_since is None:
            row.failing_since = now
            TeamActivity.log(
                team, None, DOMAIN_FAILING, unverify_date=_date(now + TeamDomain.LOSE_AFTER), **_details(row)
            )
            _queue_email(row.pk, EMAIL_FAILING)
        elif now - row.failing_since >= TeamDomain.LOSE_AFTER:
            row.verified_date = None
            TeamActivity.log(team, None, DOMAIN_UNVERIFIED, days=TeamDomain.LOSE_AFTER.days, **_details(row))
            _queue_email(row.pk, EMAIL_LOST)
        row.save(update_fields=["last_checked_date", "failing_since", "verified_date"])
    return 1


def _daily_lookup(row):
    """The daily check's lookup of a domain's record (lookup_record): one that got no answer is made once more at once,
    so a passing timeout doesn't tell the owner a domain stopped verifying. A second with no answer counts as a miss,
    so a domain whose DNS never answers still loses its verification."""
    outcome = lookup_record(row.domain, row.record_value)
    if outcome == UNANSWERED:
        outcome = lookup_record(row.domain, row.record_value)
    return outcome


def _queue_email(domain_id, event):
    # sso_domains.py: apps/team/tasks.py imports this module, so the task is loaded only when needed.
    from apps.team.tasks import EmailTeamDomainProblem

    transaction.on_commit(lambda: EmailTeamDomainProblem.delay(domain_id=domain_id, event=event))


def _locked_owner(member):
    """(team, seat, None) with the team row locked and the seat read again under the lock, or (None, None, reason):
    not_found once the seat ended, enterprise_only for a team that may not use single sign-on (apps/team/sso_policy.py),
    not_allowed for anyone but the owner."""
    team = Team.objects.select_for_update().filter(pk=member.team_id).first()
    seat = (
        TeamMember.objects.select_related("user")
        .filter(pk=member.pk, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if not team or not seat:
        return None, None, "not_found"
    if not is_enterprise(team):
        return None, None, ENTERPRISE_ONLY
    if seat.role != TeamMember.ROLE_OWNER:
        return None, None, "not_allowed"
    return team, seat, None


def _is_last_required_domain(team, row):
    """Whether row is the last of the team's domains that count for single sign-on while the team requires it. A
    domain that doesn't count may always go."""
    if not TeamSSOConnection.objects.filter(team_id=team.pk, require_sso_date__isnull=False).exists():
        return False
    counting = counting_domains().filter(team_id=team.pk)
    return counting.filter(pk=row.pk).exists() and not counting.exclude(pk=row.pk).exists()


def _locked_domain(member, domain_id):
    """(team, seat, domain, None) as _locked_owner reads them, with the team's domain domain_id, or a reason for all
    four: domain_not_found for a domain of another team or none."""
    team, seat, reason = _locked_owner(member)
    if reason:
        return None, None, None, reason
    row = TeamDomain.objects.filter(team_id=team.pk, pk=domain_id).first()
    if row is None:
        return None, None, None, "domain_not_found"
    return team, seat, row, None


def _named_in_address(text, reason):
    """(domain, reason) for an email address or a web address pasted in: the domain it names, when a team may add it,
    so the sentence says to type just that; the domain and why not, when it is a mail provider's or NewsBlur's; or
    (None, reason) when it names none."""
    host = text
    if any(ch in text for ch in "/?#:"):
        try:
            host = urllib.parse.urlsplit(text if "://" in text else "//" + text).hostname or ""
        except ValueError:
            host = ""
    domain = _encoded(host)
    if domain is None:
        return None, reason
    claim = never_claimable(domain)
    if claim == PUBLIC:
        return domain, "public_domain"
    if claim == NEWSBLUR:
        return domain, "newsblur_domain"
    return domain, reason


def _encoded(text):
    """text as a lowercase, IDNA encoded host name of two or more labels without a trailing dot, or None for one that
    isn't, for an IP address, and for one longer than MAX_DOMAIN_LENGTH."""
    name = (text or "").strip().rstrip(".")
    if not name or any(ch.isspace() for ch in name) or _is_ip_address(name):
        return None
    try:
        domain = idna.encode(name, uts46=True).decode("ascii")
    except (idna.IDNAError, UnicodeError, ValueError):
        return None
    labels = domain.split(".")
    if (
        len(domain) > MAX_DOMAIN_LENGTH
        or len(labels) < 2
        or not all(LABEL.match(label) for label in labels)
        or labels[-1].isdigit()
    ):
        return None
    return domain


def _domain_answer(row, with_value):
    state = domain_state(row)
    return {
        "domain_id": row.pk,
        "domain": row.domain,
        "name": display_name(row.domain),
        "state": state,
        "record_name": row.record_name,
        "record_value": row.record_value if with_value else None,
        "added_by": person(row.created_by_id, row.created_by and row.created_by.username),
        "added_date": _date(row.created_date),
        "verified_date": _date(row.verified_date),
        "last_checked_date": _date(row.last_checked_date),
        "failing_since": _date(row.failing_since),
        "unverify_date": _date(row.failing_since + TeamDomain.LOSE_AFTER) if state == STATE_FAILING else None,
    }


def _details(row):
    """How an Activity entry names a domain: never the record's value."""
    return {"domain_id": row.pk, "domain": row.domain, "name": display_name(row.domain)}


def _is_ip_address(host):
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return True


def _date(value):
    return value.strftime(DATE_FORMAT) if value else None
