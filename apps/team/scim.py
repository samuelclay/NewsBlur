"""SCIM 2.0 (RFC 7643 and RFC 7644) for a Premium Team Enterprise team: its identity provider keeps the team's directory
here (apps/team/models.py TeamDirectoryUser), at /scim/v2/ (apps/team/scim_urls.py), and turning someone off there ends
their seat as a manager's removal does.

The token. The team's owner makes one once the team's provider is saved (make_token, POST /team/sso/scim_token in
apps/team/sso_views.py): TOKEN_PREFIX and 32 random bytes, answered once, in the answer that made it, and kept only as
its SHA-256 hex (TeamSSOConnection.scim_token_hash) with its last four characters, when and by whom. Making another
stops the old one at once. Turning SCIM off (turn_off) or removing the provider (apps/team/sso_connection.py
remove_provider) clears it, and the records stay. The Security tab reads its state (scim_listing). No log line, Activity
entry or later answer holds the token.

A request. The bearer token finds its team by its hash in one indexed lookup (_authenticate): no token, one in another
form or an unknown one is 401 with WWW-Authenticate: Bearer; a team that is not an active Premium Team Enterprise team
is 403; past REQUESTS_PER_MINUTE for one token, 429 with Retry-After. An address's unknown tokens are counted for the
minute: past FAILED_LOOKUPS_PER_MINUTE, its requests are 429 with Retry-After before any lookup, except those whose
token was accepted within ACCEPTED_FOR (30 days) and has failed no lookup since, since a provider sends every team's
requests from a few shared addresses and may leave a team quiet for weeks.
Every answer, errors included, is application/scim+json in SCIM's shapes. The views read no session, write none and
set no cookie, and the site's own per address count, User-Agent check and ban check leave SCIM requests out
(apps/profile/middleware.py SCIM_PATH_PREFIX). A write takes the team row lock, as every seat change and sign in does,
and checks the token and the plan again under it.

What a request never does: make an account, give a seat, bill, send mail, or change anything of an account. A record is
tied to an account (TeamDirectoryUser.user) only by what the team's provider proved: here, the account of a live
TeamIdentity of this team whose email is the record's userName, or else its primary email (_tie_candidate); at a sign in,
the account that sign in resolved (apps/team/sso_people.py). A tie is never moved by a request, and an account is tied
to one record of a team at most.

Deactivation. A record that goes inactive (active false by PUT or PATCH, DELETE, or one created or tied while inactive)
ends its account's seat on this team when that seat began before the record went inactive, through Team.end_seat, the
code a manager's removal runs, with via "scim" and no actor: team folders go, the account drops to its own plan, the
seat ended email is sent, and the sign out and an account's closing follow. The owner's seat never ends here: their
record goes inactive and Activity says once that they stay (SCIM_OWNER_KEPT). A removal that can't happen at that
moment (a hand over still needs the seat, or the process stops) is answered as done, and end_owed_seats, every ten
minutes (apps/team/tasks.py EndOwedDirectorySeats), finishes it; a seat given after the deactivation is left alone. A
deleted record whose seat is still owed stays hidden (deleted_date) until the sweep has ended it."""

import datetime
import hashlib
import json
import re
import secrets
import time
import uuid

import redis
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Count, Exists, F, OuterRef, Q
from django.http import HttpResponse
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt

from apps.notifications.checkups import DATE_FORMAT
from apps.team import sso_connection
from apps.team.models import (
    Team,
    TeamActivity,
    TeamDirectoryUser,
    TeamIdentity,
    TeamMember,
    TeamSSOConnection,
)
from apps.team.sso_connection import SCIM_FIELDS, SCIM_TURNED_OFF
from apps.team.sso_policy import is_enterprise
from apps.team.sso_require import PROVIDER_NOT_SAVED, REASON_MESSAGES
from utils import log as logging
from utils.ip_rate_tracker import client_address

SCIM_TOKEN_MADE = "scim_token_made"
SCIM_OWNER_KEPT = "scim_owner_kept"
# scim.py: how Activity's member_removed names a seat the team's directory ended (Team.end_seat).
VIA_SCIM = "scim"

# scim.py: a token is TOKEN_PREFIX and secrets.token_urlsafe(32), 43 characters of base64url. Anything else in the
# Authorization header is refused by its form before it is hashed or looked up.
TOKEN_PREFIX = "scim_"
TOKEN_FORM = re.compile(r"\Ascim_[A-Za-z0-9_-]{43}\Z")
MAX_AUTHORIZATION_LENGTH = 128
HINT_LENGTH = 4
REQUESTS_PER_MINUTE = 600
# scim.py: how many tokens in the right form that no team holds one address may send in a minute
# (_count_failed_lookup); past it, its requests are answered 429 before any lookup, but for a token accepted within
# ACCEPTED_FOR (_note_request marks it). A provider that pushes only when something changes can leave a team quiet for
# weeks, so the mark lasts 30 days from the last served request; a lookup the token fails takes it away at once.
FAILED_LOOKUPS_PER_MINUTE = 60
ACCEPTED_FOR = 30 * 24 * 60 * 60
# scim.py: scim_last_request_date is written at most once in this long.
LAST_REQUEST_EVERY = datetime.timedelta(minutes=1)
MAX_BODY_BYTES = 64 * 1024
DEFAULT_COUNT = 100
MAX_COUNT = 200
MAX_OPERATIONS = 100
MAX_PATH_LENGTH = 200

CONTENT_TYPE = "application/scim+json"
USER_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:User"
LIST_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:ListResponse"
ERROR_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:Error"
PATCH_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
SERVICE_PROVIDER_CONFIG_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"
RESOURCE_TYPE_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:ResourceType"
SCHEMA_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:Schema"

# scim.py: the two filters served, attribute and operator in any case, the value a JSON string.
FILTER = re.compile(r'\A\s*(userName|externalId)\s+eq\s+"((?:[^"\\]|\\.)*)"\s*\Z', re.IGNORECASE)
# scim.py: an email chosen by its type, as Microsoft Entra ID names it: emails[type eq "work"].value.
EMAIL_PATH = re.compile(r'\Aemails\[\s*type\s+eq\s+"([^"\\]*)"\s*\](?:\.value)?\Z', re.IGNORECASE)

# scim.py: what each answer's detail says. SCIM's details are read by whoever sets up the provider, in English.
DETAILS = {
    "no_token": "Send this team's SCIM token as a bearer token.",
    "bad_token": "This token isn't valid. Make a new one in your NewsBlur team's Security settings.",
    "not_enterprise": "This team's plan doesn't include SCIM. It needs an active Premium Team Enterprise plan.",
    "rate_limited": "Too many requests for this token. Try again in a minute.",
    "failed_lookups": "Too many tokens that aren't valid came from this address. Try again in a minute.",
    "no_user": "No such user.",
    "no_groups": "Groups are not provisioned. Turn off group provisioning for this app.",
    "not_found": "Not found.",
    "method": "This method isn't supported here.",
    "filter": 'Only the filters userName eq "value" and externalId eq "value" are supported.',
    "paging": "startIndex and count must be whole numbers.",
    "body_size": "The request body is larger than 64 KB.",
    "body_form": "The request body must be a JSON object.",
    "uniqueness": "A user with this userName already exists.",
    "too_many": "This team's directory holds as many people as it can (%s). Delete someone to add another."
    % TeamDirectoryUser.MAX_PER_TEAM,
    "operations": "Operations must be a list of at most %s add, replace or remove operations."
    % MAX_OPERATIONS,
    "no_target": "A remove operation needs a path.",
    "path": "That path isn't valid.",
}


def make_token(member):
    """The team's owner makes its SCIM token, or a new one, which stops the old one at once. (token, None), the token
    answered this once, or (None, reason): the owner refusals (apps/team/sso_connection.py _locked_owner), then
    provider_not_saved before the team's provider is saved. Activity says whether it replaced one, and nothing of it.
    """
    with transaction.atomic():
        team, seat, reason = sso_connection._locked_owner(member)
        if reason:
            return None, reason
        connection = TeamSSOConnection.objects.filter(team=team).first()
        if connection is None or not sso_connection._has_provider(connection):
            return None, PROVIDER_NOT_SAVED
        token = TOKEN_PREFIX + secrets.token_urlsafe(32)
        replaced = bool(connection.scim_token_hash)
        connection.scim_token_hash = _digest(token)
        connection.scim_token_hint = token[-HINT_LENGTH:]
        connection.scim_token_date = datetime.datetime.now()
        connection.scim_token_by = seat.user
        connection.scim_last_request_date = None
        connection.save(update_fields=list(SCIM_FIELDS))
        TeamActivity.log(team, seat.user, SCIM_TOKEN_MADE, replaced=replaced)
    return token, None


def turn_off(member):
    """The team's owner turns SCIM off: its token is cleared, so the next request is refused, and the team's directory
    records stay. Turning off what is off changes nothing. None, or the owner refusals."""
    with transaction.atomic():
        team, seat, reason = sso_connection._locked_owner(member)
        if reason:
            return reason
        connection = TeamSSOConnection.objects.filter(team=team).first()
        if connection is None or not connection.scim_token_hash:
            return None
        for field in SCIM_FIELDS:
            setattr(connection, field, None)
        connection.save(update_fields=list(SCIM_FIELDS))
        TeamActivity.log(team, seat.user, SCIM_TURNED_OFF, provider_removed=False)
    return None


def base_url():
    """The SCIM base URL an owner gives their provider, over https."""
    users = reverse("scim-users")
    return "https://%s%s" % (Site.objects.get_current().domain, users.rpartition("/")[0])


def scim_listing(team, seat):
    """The SCIM group of the Security tab (apps/team/sso_views.py _sso_response), for the team's owner alone; managers
    read None. Whether it is on, the token's last four characters, when and by whom it was made, when a request last
    came (to the minute), the base URL, how many people the directory sent and how many of them are tied to an account
    (signed in through the team's provider, or found by their identity), whether the owner can make a token now, and
    why not. Two queries: the connection and the counts."""
    if seat.role != TeamMember.ROLE_OWNER:
        return {"scim": None}
    connection = TeamSSOConnection.objects.filter(team_id=team.pk).select_related("scim_token_by").first()
    counts = TeamDirectoryUser.objects.filter(team_id=team.pk, deleted_date__isnull=True).aggregate(
        people=Count("pk"), signed_in=Count("user")
    )
    enterprise = is_enterprise(team)
    provider = connection is not None and sso_connection._has_provider(connection)
    on = connection is not None and bool(connection.scim_token_hash)
    by = connection.scim_token_by if on else None
    refusal = None
    if enterprise and not provider:
        refusal = {"reason": PROVIDER_NOT_SAVED, "message": str(REASON_MESSAGES[PROVIDER_NOT_SAVED])}
    return {
        "scim": {
            "on": on,
            "token_hint": connection.scim_token_hint if on else None,
            "token_date": _date(connection.scim_token_date) if on else None,
            "token_by": {"user_id": by.pk, "username": by.username} if by else None,
            "last_request_date": _date(connection.scim_last_request_date) if on else None,
            "base_url": base_url(),
            "people": counts["people"],
            "signed_in": counts["signed_in"],
            "can_change": enterprise and provider,
            "refusal": refusal,
        }
    }


def end_owed_seats():
    """The sweep (apps/team/tasks.py EndOwedDirectorySeats): every seat a directory deactivation still owes ends. A
    seat is owed by an inactive record tied to its account, on an active Premium Team Enterprise team with an owner and
    SCIM on, when the seat is active, isn't the owner's, and began before the record went inactive; a seat a manager
    gave after it is not. Each ends through Team.end_seat (_end_owed_seat). Then a deleted record kept hidden for its
    owed seat is gone once nothing is owed. One query for what is owed, and what follows for each seat it names.
    Returns how many seats ended."""
    owed = (
        TeamDirectoryUser.objects.filter(
            active=False,
            user__isnull=False,
            deactivated_date__isnull=False,
            team__status=Team.STATUS_ACTIVE,
            team__plan=Team.PLAN_TEAM_ENTERPRISE,
            team__owner__isnull=False,
            team__sso_connection__scim_token_hash__isnull=False,
        )
        .exclude(user_id=F("team__owner_id"))
        .filter(Exists(_owed_seats()))
        .select_related("team")
        .order_by("team_id", "pk")
    )
    ended = 0
    for record in owed:
        if _end_owed_seat(record.team, record.user_id, record.deactivated_date):
            ended += 1
    TeamDirectoryUser.objects.filter(deleted_date__isnull=False).exclude(Exists(_owed_seats())).delete()
    if ended:
        logging.info(" ---> ~FCSCIM sweep: ended %s seats owed by directory deactivations" % ended)
    return ended


@csrf_exempt
def service_provider_config(request):
    """scim.py: GET /scim/v2/ServiceProviderConfig, what this server supports."""
    connection, refusal = _request(request, ("GET",))
    if refusal:
        return refusal
    return _answer(
        {
            "schemas": [SERVICE_PROVIDER_CONFIG_SCHEMA],
            "patch": {"supported": True},
            "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
            "filter": {"supported": True, "maxResults": MAX_COUNT},
            "changePassword": {"supported": False},
            "sort": {"supported": False},
            "etag": {"supported": False},
            "authenticationSchemes": [
                {
                    "type": "oauthbearertoken",
                    "name": "Bearer token",
                    "description": "The SCIM token made in the team's Security settings.",
                    "primary": True,
                }
            ],
            "meta": {
                "resourceType": "ServiceProviderConfig",
                "location": base_url() + "/ServiceProviderConfig",
            },
        }
    )


@csrf_exempt
def resource_types(request, name=None):
    """scim.py: GET /scim/v2/ResourceTypes, and /ResourceTypes/User: the one resource type served."""
    connection, refusal = _request(request, ("GET",))
    if refusal:
        return refusal
    user_type = {
        "schemas": [RESOURCE_TYPE_SCHEMA],
        "id": "User",
        "name": "User",
        "endpoint": "/Users",
        "schema": USER_SCHEMA,
        "meta": {"resourceType": "ResourceType", "location": base_url() + "/ResourceTypes/User"},
    }
    if name is not None:
        return _answer(user_type) if name == "User" else _error(404, DETAILS["not_found"])
    return _list([user_type], 1, 1)


@csrf_exempt
def schemas(request, urn=None):
    """scim.py: GET /scim/v2/Schemas, and /Schemas/<the User schema's URN>: the User attributes kept."""
    connection, refusal = _request(request, ("GET",))
    if refusal:
        return refusal
    schema = _user_schema()
    if urn is not None:
        return _answer(schema) if urn == USER_SCHEMA else _error(404, DETAILS["not_found"])
    return _list([schema], 1, 1)


@csrf_exempt
def users(request):
    """scim.py: GET /scim/v2/Users, the team's records a page at a time or by one of the two filters; POST, a new
    record."""
    connection, refusal = _request(request, ("GET", "POST"))
    if refusal:
        return refusal
    if request.method == "POST":
        data, refusal = _body(request)
        if refusal:
            return refusal
        return _create(connection, data)
    return _search(connection, request.GET)


@csrf_exempt
def user(request, scim_id):
    """scim.py: GET, PUT, PATCH and DELETE /scim/v2/Users/<id>, a record of this team's alone; any other id, a
    malformed one included, is 404."""
    connection, refusal = _request(request, ("GET", "PUT", "PATCH", "DELETE"))
    if refusal:
        return refusal
    if request.method == "GET":
        record = _records(connection).filter(scim_id=_uuid(scim_id)).first() if _uuid(scim_id) else None
        return _answer(_resource(record)) if record else _error(404, DETAILS["no_user"])
    if request.method == "DELETE":
        return _delete(connection, scim_id)
    data, refusal = _body(request)
    if refusal:
        return refusal
    if request.method == "PUT":
        return _write(connection, scim_id, lambda record: _replaced(record, data))
    return _write(connection, scim_id, lambda record: _patched(record, data))


@csrf_exempt
def groups(request):
    """scim.py: /scim/v2/Groups and anything under it. A team's people are provisioned one by one, never in groups."""
    connection, refusal = _request(request, None)
    if refusal:
        return refusal
    return _error(404, DETAILS["no_groups"])


@csrf_exempt
def unknown(request):
    """scim.py: any other path under /scim/v2/."""
    connection, refusal = _request(request, None)
    if refusal:
        return refusal
    return _error(404, DETAILS["not_found"])


def _request(request, methods):
    """(connection, None) for a request this server answers, or (None, the refusal): 401, 403, 429 (_authenticate),
    then 405 for a method other than methods (None takes any)."""
    connection, refusal = _authenticate(request)
    if refusal:
        return None, refusal
    if methods is not None and request.method not in methods:
        response = _error(405, DETAILS["method"])
        response["Allow"] = ", ".join(methods)
        return None, response
    return connection, None


def _authenticate(request):
    """(connection, None) for a request bearing a live token of an active Premium Team Enterprise team, within its
    limit, or (None, the refusal). The token is checked by its form first, before anything is read or written. Then
    one cache read: the address's count of unknown tokens this minute, and whether this token carries its mark
    (accepted within ACCEPTED_FOR, no lookup failed since). An address past FAILED_LOOKUPS_PER_MINUTE is answered 429
    there unless the token carries it; otherwise the token is found by its SHA-256 in one indexed lookup (the hash is
    unique), compared in constant time. An unknown one is counted for the address, and loses its mark if it had one.
    A request that passes notes when it came, at most once a minute, and marks its token then."""
    header = request.META.get("HTTP_AUTHORIZATION", "")
    if not header:
        return None, _unauthorized(DETAILS["no_token"])
    if len(header) > MAX_AUTHORIZATION_LENGTH:
        return None, _unauthorized(DETAILS["bad_token"])
    scheme, _, token = header.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not TOKEN_FORM.match(token):
        return None, _unauthorized(DETAILS["bad_token"])
    digest = _digest(token)
    now = time.time()
    failed_key = _failed_lookups_key(request, now)
    accepted_key = _accepted_key(digest)
    held = cache.get_many([failed_key, accepted_key])
    accepted = accepted_key in held
    if not accepted and held.get(failed_key, 0) >= FAILED_LOOKUPS_PER_MINUTE:
        return None, _too_many(DETAILS["failed_lookups"], _rest_of_minute(now))
    connection = TeamSSOConnection.objects.select_related("team").filter(scim_token_hash=digest).first()
    if connection is None or not secrets.compare_digest(connection.scim_token_hash, digest):
        _count_failed_lookup(failed_key)
        if accepted:
            cache.delete(accepted_key)
        return None, _unauthorized(DETAILS["bad_token"])
    if not is_enterprise(connection.team):
        return None, _error(403, DETAILS["not_enterprise"])
    wait = _rate_limited(digest)
    if wait:
        return None, _too_many(DETAILS["rate_limited"], wait)
    _note_request(connection, accepted_key)
    return connection, None


def _too_many(detail, wait):
    response = _error(429, detail)
    response["Retry-After"] = str(wait)
    return response


def _rest_of_minute(now):
    """The whole seconds left in the minute now falls in, at least one: the Retry-After of a count kept by minute."""
    return max(1, int(60 - now % 60))


def _failed_lookups_key(request, now):
    """An address's count of unknown tokens for the minute, under a digest of the address the site's other limits
    count by (utils/ip_rate_tracker.py client_address), as apps/api/social_auth.py rate_limited keys its own.
    """
    address = hashlib.sha256(client_address(request).encode("utf-8")).hexdigest()
    return "scim:failed:%s:%s" % (address, int(now // 60))


def _count_failed_lookup(key):
    if cache.add(key, 1, 120):
        return
    try:
        cache.incr(key)
    except ValueError:
        # scim.py: the count lapsed between add and incr.
        cache.add(key, 1, 120)


def _accepted_key(digest):
    """A token's mark once accepted, under part of its hash, as _rate_limited keys its count."""
    return "scim:accepted:%s" % digest[:32]


def _rate_limited(digest):
    """The seconds until this token may send again once it has sent REQUESTS_PER_MINUTE in this minute, else None.
    Counted in the cache for each token alone, under part of its hash, so one team's burst never slows another's.
    """
    now = time.time()
    key = "scim:requests:%s:%s" % (digest[:32], int(now // 60))
    if cache.add(key, 1, 120):
        return None
    try:
        count = cache.incr(key)
    except ValueError:
        # scim.py: the count lapsed between add and incr.
        cache.add(key, 1, 120)
        return None
    if count <= REQUESTS_PER_MINUTE:
        return None
    return _rest_of_minute(now)


def _note_request(connection, accepted_key):
    """Notes when the team's directory last sent a request, at most once in LAST_REQUEST_EVERY, and marks the token
    accepted for ACCEPTED_FOR with it, so a served request writes nothing more than before."""
    now = datetime.datetime.now()
    last = connection.scim_last_request_date
    if last is not None and now - last < LAST_REQUEST_EVERY:
        return
    TeamSSOConnection.objects.filter(pk=connection.pk).update(scim_last_request_date=now)
    cache.set(accepted_key, 1, ACCEPTED_FOR)


def _digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _records(connection):
    """The team's records a request can name: never another team's, never a deleted one."""
    return TeamDirectoryUser.objects.filter(team_id=connection.team_id, deleted_date__isnull=True)


def _search(connection, query):
    """A ListResponse of the team's records in a stable order (the table's own), a page at a time: startIndex from 1,
    count up to MAX_COUNT (0 answers the total alone), and at most one of the two filters (FILTER). Any other filter is
    400 invalidFilter, never everyone."""
    try:
        start = max(1, int(query.get("startIndex") or 1))
        count = min(MAX_COUNT, max(0, int(query.get("count") or DEFAULT_COUNT)))
    except ValueError:
        return _error(400, DETAILS["paging"], "invalidValue")
    records = _records(connection)
    text = query.get("filter")
    if text is not None:
        match = FILTER.match(text)
        if match is None:
            return _error(400, DETAILS["filter"], "invalidFilter")
        try:
            value = json.loads('"%s"' % match.group(2))
        except ValueError:
            return _error(400, DETAILS["filter"], "invalidFilter")
        if match.group(1).lower() == "username":
            records = records.filter(user_name_key=value.strip().lower())
        else:
            records = records.filter(external_id=value)
    total = records.count()
    page = list(records.order_by("pk")[start - 1 : start - 1 + count]) if count and start <= total else []
    return _list([_resource(record) for record in page], total, start)


def _create(connection, data):
    """POST /Users: a new record, 201 with its id and meta. 409 uniqueness when the userName is taken on this team, in
    any case; 400 invalidValue for a userName missing or not usable, or any known attribute of the wrong form; 400 once
    the team holds TeamDirectoryUser.MAX_PER_TEAM records. Nothing else is made: no account, no seat, no mail.
    """
    attributes = _blank_attributes()
    error = _put_resource(attributes, data)
    if error:
        return _error(400, error, "invalidValue")
    clean, error = _checked(attributes)
    if error:
        return _error(400, error, "invalidValue")
    now = datetime.datetime.now()
    with transaction.atomic():
        team, refusal = _locked_team(connection)
        if refusal:
            return refusal
        if TeamDirectoryUser.objects.filter(team_id=team.pk).count() >= TeamDirectoryUser.MAX_PER_TEAM:
            return _error(400, DETAILS["too_many"])
        if _records(connection).filter(user_name_key=clean["user_name"].lower()).exists():
            return _error(409, DETAILS["uniqueness"], "uniqueness")
        record = TeamDirectoryUser(team=team)
        change = _apply(team, record, clean, now, created=True)
    _after(team, record, change)
    return _answer(_resource(record), status=201, location=True)


def _write(connection, scim_id, build):
    """PUT or PATCH /Users/<id>: build(record) answers (the attributes to keep, None) or (None, the refusal), and the
    record is saved under the team row lock, then a deactivation ends what it owes (_after). 200 with the record.
    """
    key = _uuid(scim_id)
    if key is None:
        return _error(404, DETAILS["no_user"])
    now = datetime.datetime.now()
    with transaction.atomic():
        team, refusal = _locked_team(connection)
        if refusal:
            return refusal
        record = _records(connection).filter(scim_id=key).first()
        if record is None:
            return _error(404, DETAILS["no_user"])
        clean, refusal = build(record)
        if refusal:
            return refusal
        if (
            _records(connection)
            .filter(user_name_key=clean["user_name"].lower())
            .exclude(pk=record.pk)
            .exists()
        ):
            return _error(409, DETAILS["uniqueness"], "uniqueness")
        change = _apply(team, record, clean, now)
    _after(team, record, change)
    return _answer(_resource(record))


def _delete(connection, scim_id):
    """DELETE /Users/<id>: the record is deactivated (its seat ends, as any deactivation's does) and then gone: its id
    answers 404 and its userName can be made again. 204, or 404 for one already gone. A record whose seat couldn't end
    yet stays hidden for the sweep (end_owed_seats)."""
    key = _uuid(scim_id)
    if key is None:
        return _error(404, DETAILS["no_user"])
    now = datetime.datetime.now()
    with transaction.atomic():
        team, refusal = _locked_team(connection)
        if refusal:
            return refusal
        record = _records(connection).filter(scim_id=key).first()
        if record is None:
            return _error(404, DETAILS["no_user"])
        clean, _ = _checked(dict(_attributes(record), active=False))
        change = _apply(team, record, clean, now)
        record.deleted_date = now
        record.user_name_key = None
        record.save(update_fields=["deleted_date", "user_name_key", "updated_date"])
    _after(team, record, change, owed_too=True)
    if not _owes_seat(record):
        TeamDirectoryUser.objects.filter(pk=record.pk).delete()
    return _empty(204)


def _locked_team(connection):
    """(team, None) with the team row locked and the request's token still the team's, the team still an active Premium
    Team Enterprise team; or (None, the refusal), when either changed since the request was authenticated."""
    team = Team.objects.select_for_update().filter(pk=connection.team_id).first()
    live = TeamSSOConnection.objects.filter(
        pk=connection.pk, scim_token_hash=connection.scim_token_hash
    ).exists()
    if team is None or not live:
        return None, _unauthorized(DETAILS["bad_token"])
    if not is_enterprise(team):
        return None, _error(403, DETAILS["not_enterprise"])
    return team, None


def _apply(team, record, clean, now, created=False):
    """Save clean on record, under the team row lock, with when it became active or inactive, and tie it to an account
    when it has none and the team's provider proved one (_tie_candidate). Returns what changed for _after: whether it
    went inactive or was tied while inactive (ends), and the owner's record going so (owner_kept, logged here).
    """
    was_active = None if created else record.active
    record.user_name = clean["user_name"]
    record.user_name_key = clean["user_name"].lower()
    record.external_id = clean["external_id"]
    record.given_name = clean["given_name"]
    record.family_name = clean["family_name"]
    record.display_name = clean["display_name"]
    record.emails = clean["emails"]
    record.primary_email_key = _primary_email_key(clean["emails"])
    record.active = clean["active"]
    if record.active and was_active is not True:
        record.activated_date = now
    if not record.active and was_active is not False:
        record.deactivated_date = now
    went_inactive = not record.active and was_active is not False
    tied = False
    if record.user_id is None:
        user_id = _tie_candidate(team, record)
        if user_id is not None:
            record.user_id = user_id
            tied = True
    record.save()
    ends = record.user_id is not None and not record.active and (went_inactive or tied)
    if ends and record.user_id == team.owner_id:
        # scim.py: the owner's seat never ends by SCIM; Activity says once that the directory turned them off.
        owner = record.user
        TeamActivity.log(team, None, SCIM_OWNER_KEPT, user_id=owner.pk, username=owner.username)
        ends = False
    return {"ends": ends}


def _after(team, record, change, owed_too=False):
    """Once the record's change has committed: a deactivation ends the seat it owes (_end_owed_seat). owed_too, for a
    DELETE, ends a seat an earlier deactivation still owes as well."""
    if change["ends"] or (owed_too and record.user_id is not None and record.user_id != team.owner_id):
        _end_owed_seat(team, record.user_id, record.deactivated_date)


def _end_owed_seat(team, user_id, deactivated_date):
    """End user_id's seat on team when it began before deactivated_date and isn't the owner's, through Team.end_seat,
    which reads it again under the lock. A removal that can't happen now (a hand over still needs the seat, or the
    database or Redis failed) is logged with the team's id alone and left to the sweep. Returns whether a seat ended.
    """
    seat = (
        TeamMember.objects.select_related("user")
        .filter(
            team_id=team.pk,
            user_id=user_id,
            status=TeamMember.STATUS_ACTIVE,
            joined_date__lt=deactivated_date,
        )
        .exclude(role=TeamMember.ROLE_OWNER)
        .first()
    )
    if seat is None:
        return False
    try:
        reason = team.end_seat(seat, via=VIA_SCIM, began_before=deactivated_date)
    except (DatabaseError, redis.RedisError) as error:
        logging.info(
            " ***> ~FRSCIM: team %s's directory removal left to the sweep: %s"
            % (team.pk, error.__class__.__name__)
        )
        return False
    if reason:
        logging.info(" ---> ~FCSCIM: team %s's directory removal left to the sweep: %s" % (team.pk, reason))
        return False
    return True


def _owed_seats():
    """The active seats a record's deactivation owes: its account's, on its team, begun before it went inactive, not
    the owner's (end_owed_seats, _owes_seat)."""
    return TeamMember.objects.filter(
        team_id=OuterRef("team_id"),
        user_id=OuterRef("user_id"),
        status=TeamMember.STATUS_ACTIVE,
        joined_date__lt=OuterRef("deactivated_date"),
    ).exclude(role=TeamMember.ROLE_OWNER)


def _owes_seat(record):
    if record.user_id is None or record.deactivated_date is None:
        return False
    return (
        TeamMember.objects.filter(
            team_id=record.team_id,
            user_id=record.user_id,
            status=TeamMember.STATUS_ACTIVE,
            joined_date__lt=record.deactivated_date,
        )
        .exclude(role=TeamMember.ROLE_OWNER)
        .exists()
    )


def _tie_candidate(team, record):
    """The account a record is tied to at a SCIM request, or None: the one account of this team's live identities whose
    email is the record's userName, else its primary email, case ignored, that no other record of the team holds.
    Never an account's own email, a username, a name or the externalId; never an ended identity or another team's; no
    one when two accounts' identities hold the address."""
    keys = [record.user_name_key]
    if record.primary_email_key and record.primary_email_key != record.user_name_key:
        keys.append(record.primary_email_key)
    for key in keys:
        accounts = list(
            TeamIdentity.objects.filter(team_id=team.pk, ended_date__isnull=True, email__iexact=key)
            .values_list("user_id", flat=True)
            .distinct()[:2]
        )
        if len(accounts) == 1:
            held = TeamDirectoryUser.objects.filter(team_id=team.pk, user_id=accounts[0]).exclude(
                pk=record.pk
            )
            return None if held.exists() else accounts[0]
        if accounts:
            return None
    return None


def _blank_attributes():
    return {
        "userName": None,
        "externalId": None,
        "givenName": "",
        "familyName": "",
        "displayName": "",
        "emails": [],
        "active": True,
    }


def _attributes(record):
    return {
        "userName": record.user_name,
        "externalId": record.external_id,
        "givenName": record.given_name,
        "familyName": record.family_name,
        "displayName": record.display_name,
        "emails": [dict(email) for email in record.emails],
        "active": record.active,
    }


def _replaced(record, data):
    """PUT: the kept attributes as sent, and active, which keeps its value when it isn't sent."""
    attributes = dict(_blank_attributes(), active=record.active)
    error = _put_resource(attributes, data)
    if error:
        return None, _error(400, error, "invalidValue")
    clean, error = _checked(attributes)
    if error:
        return None, _error(400, error, "invalidValue")
    return clean, None


def _patched(record, data):
    """PATCH: a PatchOp's operations applied in order to the record's attributes (_operate), then checked as a whole."""
    operations = data.get("Operations")
    if operations is None:
        operations = data.get("operations")
    if not isinstance(operations, list) or not operations or len(operations) > MAX_OPERATIONS:
        return None, _error(400, DETAILS["operations"], "invalidSyntax")
    attributes = _attributes(record)
    for operation in operations:
        refusal = _operate(attributes, operation)
        if refusal:
            return None, refusal
    clean, error = _checked(attributes)
    if error:
        return None, _error(400, error, "invalidValue")
    return clean, None


def _operate(attributes, operation):
    """One PATCH operation: add, replace or remove in any case, with a path (an attribute, name.givenName or
    name.familyName, emails, or an email chosen by its type) or, for add and replace, a value object of attributes.
    Unknown attributes are accepted and ignored. Returns the refusal, or None."""
    if not isinstance(operation, dict):
        return _error(400, DETAILS["operations"], "invalidSyntax")
    kind = operation.get("op")
    kind = kind.lower() if isinstance(kind, str) else None
    if kind not in ("add", "replace", "remove"):
        return _error(400, DETAILS["operations"], "invalidSyntax")
    path = operation.get("path")
    value = operation.get("value")
    if path is None or path == "":
        if kind == "remove":
            return _error(400, DETAILS["no_target"], "noTarget")
        if not isinstance(value, dict):
            return _error(400, "A value object is needed without a path.", "invalidValue")
        error = _put_resource(attributes, value, add=kind == "add")
        return _error(400, error, "invalidValue") if error else None
    if not isinstance(path, str) or len(path) > MAX_PATH_LENGTH:
        return _error(400, DETAILS["path"], "invalidPath")
    path = _without_schema(path.strip())
    email = EMAIL_PATH.match(path)
    if email:
        error = _put_typed_email(attributes, email.group(1), None if kind == "remove" else value)
    elif kind == "remove":
        error = _remove(attributes, path.lower())
    else:
        error = _put(attributes, path.lower(), value, add=kind == "add")
    return _error(400, error, "invalidValue") if error else None


def _put_resource(attributes, data, add=False):
    """Every attribute of a resource or a value object put on attributes, keys in any case, dotted ones included."""
    for key, value in data.items():
        if not isinstance(key, str):
            continue
        error = _put(attributes, _without_schema(key).lower(), value, add=add)
        if error:
            return error
    return None


def _put(attributes, key, value, add=False):
    """Put one attribute, named in lowercase. Values are checked as a whole later (_checked), except name, whose
    form decides what it holds. add on emails adds to them; anything else replaces."""
    if key == "username":
        attributes["userName"] = value
    elif key == "externalid":
        attributes["externalId"] = value
    elif key == "displayname":
        attributes["displayName"] = value
    elif key == "active":
        attributes["active"] = value
    elif key == "name.givenname":
        attributes["givenName"] = value
    elif key == "name.familyname":
        attributes["familyName"] = value
    elif key == "name":
        if value is None:
            attributes["givenName"] = attributes["familyName"] = ""
        elif not isinstance(value, dict):
            return "name must be an object."
        else:
            for part, item in value.items():
                if isinstance(part, str) and part.lower() in ("givenname", "familyname"):
                    _put(attributes, "name." + part.lower(), item)
    elif key == "emails":
        if add and isinstance(value, list) and isinstance(attributes["emails"], list):
            attributes["emails"] = attributes["emails"] + value
        elif add and isinstance(value, dict) and isinstance(attributes["emails"], list):
            attributes["emails"] = attributes["emails"] + [value]
        else:
            attributes["emails"] = value
    return None


def _remove(attributes, key):
    if key in ("username", "active"):
        return "%s can't be removed." % ("userName" if key == "username" else "active")
    if key == "externalid":
        attributes["externalId"] = None
    elif key == "displayname":
        attributes["displayName"] = ""
    elif key == "name":
        attributes["givenName"] = attributes["familyName"] = ""
    elif key == "name.givenname":
        attributes["givenName"] = ""
    elif key == "name.familyname":
        attributes["familyName"] = ""
    elif key == "emails":
        attributes["emails"] = []
    return None


def _put_typed_email(attributes, kind, value):
    """emails[type eq "<kind>"].value: the email of that type set to value, added when there is none, or removed with
    value None."""
    emails = list(attributes["emails"]) if isinstance(attributes["emails"], list) else []
    if isinstance(value, dict):
        value = value.get("value")
    chosen = [
        index
        for index, email in enumerate(emails)
        if isinstance(email, dict) and str(email.get("type") or "").lower() == kind.lower()
    ]
    if value is None:
        attributes["emails"] = [email for index, email in enumerate(emails) if index not in chosen]
    elif chosen:
        emails[chosen[0]] = dict(emails[chosen[0]], value=value)
        attributes["emails"] = emails
    else:
        attributes["emails"] = emails + [{"value": value, "type": kind, "primary": not emails}]
    return None


def _checked(attributes):
    """(the record's attributes, None) once every known attribute has its form and fits its column, or (None, the
    detail). userName is a string of 1 to 255 characters; externalId, a string or nothing; the names, strings or
    nothing; emails, at most TeamDirectoryUser.MAX_EMAILS objects with a value; active, true or false, or the strings
    "True" and "False" in any case, as Microsoft Entra ID sends them."""
    user_name = attributes["userName"]
    if not isinstance(user_name, str) or not user_name.strip():
        return None, "userName is required, as a string."
    user_name = user_name.strip()
    if len(user_name) > TeamDirectoryUser.USER_NAME_MAX_LENGTH:
        return None, "userName is longer than %s characters." % TeamDirectoryUser.USER_NAME_MAX_LENGTH
    external_id = attributes["externalId"]
    if external_id is not None and not isinstance(external_id, str):
        return None, "externalId must be a string."
    external_id = (external_id or "").strip() or None
    if external_id is not None and len(external_id) > TeamDirectoryUser.EXTERNAL_ID_MAX_LENGTH:
        return None, "externalId is longer than %s characters." % TeamDirectoryUser.EXTERNAL_ID_MAX_LENGTH
    names = {}
    for field, attribute in (
        ("given_name", "givenName"),
        ("family_name", "familyName"),
        ("display_name", "displayName"),
    ):
        value = attributes[attribute]
        if value is not None and not isinstance(value, str):
            return None, "%s must be a string." % attribute
        value = (value or "").strip()
        if len(value) > TeamDirectoryUser.NAME_MAX_LENGTH:
            return None, "%s is longer than %s characters." % (attribute, TeamDirectoryUser.NAME_MAX_LENGTH)
        names[field] = value
    emails, error = _checked_emails(attributes["emails"])
    if error:
        return None, error
    active = _boolean(attributes["active"])
    if active is None:
        return None, "active must be true or false."
    return dict(names, user_name=user_name, external_id=external_id, emails=emails, active=active), None


def _checked_emails(emails):
    if emails is None:
        return [], None
    if not isinstance(emails, list):
        return None, "emails must be a list."
    if len(emails) > TeamDirectoryUser.MAX_EMAILS:
        return None, "At most %s emails are kept." % TeamDirectoryUser.MAX_EMAILS
    kept = []
    for email in emails:
        if not isinstance(email, dict):
            return None, "Each email must be an object."
        value = email.get("value")
        if not isinstance(value, str) or not value.strip():
            return None, "Each email needs a value, as a string."
        value = value.strip()
        if len(value) > TeamDirectoryUser.EMAIL_MAX_LENGTH:
            return None, "An email is longer than %s characters." % TeamDirectoryUser.EMAIL_MAX_LENGTH
        entry = {"value": value}
        kind = email.get("type")
        if kind is not None:
            if not isinstance(kind, str) or len(kind) > TeamDirectoryUser.EMAIL_TYPE_MAX_LENGTH:
                return None, "An email's type must be a short string."
            entry["type"] = kind
        if email.get("primary") is not None:
            primary = _boolean(email.get("primary"))
            if primary is None:
                return None, "An email's primary must be true or false."
            entry["primary"] = primary
        kept.append(entry)
    return kept, None


def _primary_email_key(emails):
    """The email marked primary, else the first, lowercased, or None."""
    chosen = next((email for email in emails if email.get("primary")), emails[0] if emails else None)
    return chosen["value"].lower() if chosen else None


def _boolean(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    return None


def _without_schema(path):
    """A path or key without the core User schema's URN in front, as some providers send it."""
    prefix = USER_SCHEMA + ":"
    return path[len(prefix) :] if path.lower().startswith(prefix.lower()) else path


def _uuid(value):
    """The record id a path names, or None for anything that isn't one."""
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def _body(request):
    """(the JSON object a request sent, None), read from its body whatever content type it names, or (None, the
    refusal): 413 past MAX_BODY_BYTES, 400 invalidSyntax for anything but a JSON object."""
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    if length > MAX_BODY_BYTES:
        return None, _error(413, DETAILS["body_size"])
    raw = request.read(MAX_BODY_BYTES + 1)
    if len(raw) > MAX_BODY_BYTES:
        return None, _error(413, DETAILS["body_size"])
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, _error(400, DETAILS["body_form"], "invalidSyntax")
    if not isinstance(data, dict):
        return None, _error(400, DETAILS["body_form"], "invalidSyntax")
    return data, None


def _resource(record):
    """A record as SCIM's User: only what the directory sent and the record's own id and dates, nothing of an
    account."""
    resource = {
        "schemas": [USER_SCHEMA],
        "id": str(record.scim_id),
        "userName": record.user_name,
        "name": {"givenName": record.given_name, "familyName": record.family_name},
        "emails": record.emails,
        "active": record.active,
        "meta": {
            "resourceType": "User",
            "created": _date(record.created_date),
            "lastModified": _date(record.updated_date),
            "location": "%s/Users/%s" % (base_url(), record.scim_id),
        },
    }
    if record.external_id is not None:
        resource["externalId"] = record.external_id
    if record.display_name:
        resource["displayName"] = record.display_name
    return resource


def _user_schema():
    def attribute(name, kind="string", **more):
        described = {
            "name": name,
            "type": kind,
            "multiValued": False,
            "required": False,
            "caseExact": False,
            "mutability": "readWrite",
            "returned": "default",
            "uniqueness": "none",
        }
        described.update(more)
        return described

    return {
        "schemas": [SCHEMA_SCHEMA],
        "id": USER_SCHEMA,
        "name": "User",
        "description": "A person in the team's directory.",
        "attributes": [
            attribute("userName", required=True, uniqueness="server"),
            attribute("externalId", caseExact=True),
            attribute(
                "name",
                "complex",
                subAttributes=[attribute("givenName"), attribute("familyName")],
            ),
            attribute("displayName"),
            attribute(
                "emails",
                "complex",
                multiValued=True,
                subAttributes=[attribute("value"), attribute("type"), attribute("primary", "boolean")],
            ),
            attribute("active", "boolean"),
        ],
        "meta": {"resourceType": "Schema", "location": "%s/Schemas/%s" % (base_url(), USER_SCHEMA)},
    }


def _list(resources, total, start):
    return _answer(
        {
            "schemas": [LIST_SCHEMA],
            "totalResults": total,
            "startIndex": start,
            "itemsPerPage": len(resources),
            "Resources": resources,
        }
    )


def _answer(body, status=200, location=False):
    response = HttpResponse(json.dumps(body), status=status, content_type=CONTENT_TYPE)
    if location:
        response["Location"] = body["meta"]["location"]
    return response


def _empty(status):
    return HttpResponse(status=status, content_type=CONTENT_TYPE)


def _error(status, detail, scim_type=None):
    body = {"schemas": [ERROR_SCHEMA], "status": str(status), "detail": detail}
    if scim_type:
        body["scimType"] = scim_type
    return _answer(body, status=status)


def _unauthorized(detail):
    response = _error(401, detail)
    response["WWW-Authenticate"] = 'Bearer realm="NewsBlur SCIM"'
    return response


def _date(value):
    return value.strftime(DATE_FORMAT) if value else None
