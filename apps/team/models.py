import datetime
import secrets
import uuid
from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, connection, models, transaction
from django.db.models import F, Q
from django.db.models.functions import Coalesce
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.text import slugify
from django.utils.translation import gettext

from apps.team import months
from utils import log as logging
from utils.languages import account_translation


class Team(models.Model):
    PLAN_TEAM = "team"
    PLAN_TEAM_ENTERPRISE = "team_enterprise"
    PLAN_CHOICES = (
        (PLAN_TEAM, "Premium Team"),
        (PLAN_TEAM_ENTERPRISE, "Premium Team Enterprise"),
    )

    STATUS_ACTIVE = "active"
    STATUS_INACTIVE = "inactive"
    STATUS_CHOICES = (
        (STATUS_ACTIVE, "Active"),
        (STATUS_INACTIVE, "Inactive"),
    )

    # models.py: team plans are sold through Stripe on the web alone (apps/team/stripe_billing.py).
    PROVIDER_STRIPE = "stripe"
    # models.py: a team staff give away. Only a comp may leave paid_through empty (apps/team/billing.py).
    PROVIDER_COMP = "comp"
    PROVIDER_CHOICES = (
        (PROVIDER_STRIPE, "Stripe"),
        (PROVIDER_COMP, "Comp"),
    )
    PAID_PROVIDERS = (PROVIDER_STRIPE,)
    # models.py: providers charge a renewal some hours after the paid period ends, so a team lapses only once a
    # day has passed without one, rather than lapsing and coming straight back on every renewal.
    LAPSE_AFTER = datetime.timedelta(days=1)

    # models.py: how long a request to hand the team to a teammate waits for them (request_transfer).
    TRANSFER_DAYS = 7

    # models.py: the maximum team size of a team staff start, until staff or its owner change it (set_seat_limit). A
    # bought team's comes from the size its owner chose before paying (apps/team/billing.py record_team_payment).
    DEFAULT_SEAT_LIMIT = 10
    # models.py: the largest number the seat_limit column holds. The maximum team size has no ceiling of its own, so this
    # is the largest one the server takes (chosen_seat_limit), which clients are told as max_seat_limit.
    SEAT_LIMIT_COLUMN_MAX = 2147483647
    NAME_MAX_LENGTH = 100
    # models.py: counts invite_sent activity, so re-sending a live invite counts against it too.
    EMAIL_INVITES_PER_DAY = 50
    # models.py: attempts at a free slug when teams with the same name are created at the same moment.
    SLUG_ATTEMPTS = 3

    name = models.CharField(max_length=NAME_MAX_LENGTH)
    slug = models.SlugField(max_length=120, unique=True)
    # models.py: the account that pays, and the user id everything the team shares falls under
    # (team_owner_id). An account owns at most one team. TeamMember holds the owner role too; create_team and
    # the hand over (apps/team/billing.py) keep the two in step. The owner can't delete their account while anyone
    # else holds a seat, and a team with nobody else on it is deleted with its owner's account
    # (apps/team/lifecycle.py).
    owner = models.OneToOneField(
        User, related_name="owned_team", null=True, blank=True, on_delete=models.SET_NULL
    )
    plan = models.CharField(max_length=32, choices=PLAN_CHOICES, default=PLAN_TEAM)
    # models.py: the team's maximum size, the most people who may hold a seat on it at once, owner included, which caps
    # what a month can cost (most_a_month_cents). Its owner sets it (set_seat_limit), and every join and email invite
    # is held to it (TeamInvite.accept, invite_by_email).
    seat_limit = models.PositiveIntegerField(default=DEFAULT_SEAT_LIMIT)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    # models.py: the end of the owner's paid period, written by billing. The hourly team-pro-grants task
    # (apps/team/tasks.py) lapses the team a day after it passes. Only a comp may leave it empty (Team.lapsed).
    paid_through = models.DateTimeField(null=True, blank=True)
    # models.py: who bills the team and the id that stays the same across its renewals, written by
    # apps/team/billing.py record_team_payment. Empty until the first payment.
    billing_provider = models.CharField(max_length=16, choices=PROVIDER_CHOICES, null=True, blank=True)
    billing_reference = models.TextField(null=True, blank=True)
    # models.py: when the newest payment record_team_payment applied was made, so an older one arriving late
    # can't change the plan, provider or reference a newer one set.
    last_payment_date = models.DateTimeField(null=True, blank=True)
    # models.py: the plan the owner switched down to, a team plan or one of their own, which starts once the month
    # paid for ends (apps/team/stripe_billing.py). Until then plan stays the one paid for.
    pending_plan = models.CharField(max_length=32, null=True, blank=True)
    # models.py: the teammate the owner asked to take the team over, and when (request_transfer).
    pending_owner = models.ForeignKey(
        User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    transfer_requested_date = models.DateTimeField(null=True, blank=True)
    # models.py: empty while the team still has the default name it was bought with (record_team_payment), so
    # the owner is asked for a real one.
    name_confirmed_date = models.DateTimeField(null=True, blank=True)
    # models.py: part of the cache key of every member's team folders (apps/team/folders.py), so raising it
    # (bump_folders_version) makes every cached copy unreachable. Empty on a team made before it existed.
    folders_version = models.PositiveIntegerField(null=True, blank=True, default=0)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)
    # models.py: how many days without a read Coverage waits before it calls out a team folder with stories still to
    # read (apps/team/coverage.py), set by the owner or a manager. Empty means STALE_DAYS_DEFAULT.
    coverage_stale_days = models.PositiveSmallIntegerField(null=True, blank=True)
    # models.py: the previous owner's account, which still holds the team's sites, read state and training while a hand
    # over moves them to the new owner's (apps/team/state_move.py), so teammates keep reading through it until the
    # move switches them over. Empty the rest of the time, when the owner's account holds them (state_holder_id).
    state_user = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    # models.py: whether the team's members may change its folders as its owner and managers do
    # (TeamMember.can_edit_folders), which the owner and managers set (set_members_edit_folders). Empty on a team
    # made before it existed and on a new team, both of which let them (members_may_edit_folders).
    members_edit_folders = models.BooleanField(null=True, blank=True)
    # models.py: whether the team keeps any TeamSiteTaught rows, which only a team with a personal folder, or one that
    # had one lately, writes, so every other team reads and writes none (apps/team/read_rows.py _settle_taught).
    keeps_taught_since = models.BooleanField(null=True, blank=True)
    # models.py: the agreement to the rates and the maximum team size that the payment billing the team now was made
    # under, linked by that payment (apps/team/billing.py record_team_payment). Empty for a comp and a team that has
    # had no such payment.
    rate_agreement = models.ForeignKey(
        "TeamRateAgreement", related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    # models.py: when the subscription billing the team now began billing it, the start of the first period it paid
    # for, written by apps/team/billing.py record_team_payment when the team's billing moves to another subscription.
    # A span of the team's billing starts at the later of its month's 1st and this (TeamBillingMonth). Empty for a comp
    # and before a first payment.
    billed_since = models.DateTimeField(null=True, blank=True)
    # models.py: the rate version the subscription billing the team now began billing it at, the one its buyer agreed
    # to, written by apps/team/billing.py record_team_payment when the team's billing moves to another subscription.
    # Empty for a team from before versions were recorded, which is billed at the first (apps/team/rates.py
    # rates_in_force).
    rate_version = models.PositiveSmallIntegerField(null=True, blank=True)
    # models.py: a newer rate version the owner is told of by email (apps/team/rate_changes.py), when that email went
    # out, and the first month it applies to, the first 1st at least 30 days after it: the team is billed at it from that
    # month on. The version stays empty until the email is sent, but for an owner it can't be sent to, which keeps
    # rate_notice_date empty. All three stay after that month, so the months before it keep their version, until a
    # newer version is told of.
    rate_notice_version = models.PositiveSmallIntegerField(null=True, blank=True)
    rate_notice_date = models.DateTimeField(null=True, blank=True)
    rate_change_month = models.DateTimeField(null=True, blank=True)
    # models.py: when the subscription's base was moved to the told version's price, in the month before
    # rate_change_month, so the renewal on its 1st charges the new base. Empty until then.
    rate_price_moved_date = models.DateTimeField(null=True, blank=True)
    # models.py: part of the cache key of the team's notification rule map with folders_version
    # (apps/team/notify_rules.py), raised by every change to a rule or a choice (bump_notifications_version). Empty
    # until the team's first rule, or until a marker sync first finds a teammate with a bell of their own
    # (apps/team/bells.py), so a team with neither queues no marker sync on a folder change (bump_folders_version).
    notifications_version = models.PositiveIntegerField(null=True, blank=True)
    # models.py: when the team first claimed, assigned, flagged, reacted to or otherwise acted on a story
    # (apps/team/story_state.py start_story_state). Empty until then, so a story list of a team that never did reads
    # no story state at all (apps/team/accounts.py attach_team_stories) from the row its seat lookup loads.
    story_state_since = models.DateTimeField(null=True, blank=True)
    # models.py: the last day, in the owner's time zone, whose TeamFolderDay rows are counted
    # (apps/team/folder_days.py). Empty until the team's first count, so Coverage reads no rows for a team that has
    # none.
    folder_days_through = models.DateField(null=True, blank=True)
    # models.py: when the team first created a folder schedule, time off, or handoff note (apps/team/schedules.py).
    # Empty until then, so teams that never used schedules pay zero queries in the feed list, Coverage, and rule maps.
    schedules_since = models.DateTimeField(null=True, blank=True)
    # models.py: Step 19 (Alerts and delivery): team-wide quiet hours, duplicate story dedup (None=True by default),
    # broken feed alerts (None=True by default), optional channels for broken feed alerts, and lazy alerts_since marker.
    quiet_hours_start = models.SmallIntegerField(null=True, blank=True)
    quiet_hours_end = models.SmallIntegerField(null=True, blank=True)
    quiet_hours_timezone = models.CharField(max_length=64, null=True, blank=True)
    dedup_alerts = models.BooleanField(null=True, blank=True)
    broken_feed_alerts = models.BooleanField(null=True, blank=True)
    broken_feed_channel_ids = models.JSONField(null=True, blank=True)
    alerts_since = models.DateTimeField(null=True, blank=True)
    # models.py: Step 20 (Digests and reports): team branding, Enterprise-only white label, and shared AI daily
    # team briefing settings. All nullable for backward-compatible migration.
    brand_logo_url = models.TextField(null=True, blank=True)
    brand_accent_color = models.CharField(max_length=16, null=True, blank=True)
    brand_sender_name = models.CharField(max_length=120, null=True, blank=True)
    white_label = models.BooleanField(null=True, blank=True)
    briefing_enabled = models.BooleanField(null=True, blank=True)
    briefing_folder_ids = models.JSONField(null=True, blank=True)
    briefing_hour = models.SmallIntegerField(null=True, blank=True)
    briefing_timezone = models.CharField(max_length=64, null=True, blank=True)
    briefing_email_teammates = models.BooleanField(null=True, blank=True)
    # models.py: Step 23 Admin & security (all nullable for backward-compatible deploys):
    # Premium Team Google/Microsoft OIDC sign-in, 2FA requirement, Enterprise IP allowlist & data retention.
    require_two_factor = models.BooleanField(null=True, blank=True)
    social_oidc_provider = models.CharField(max_length=24, null=True, blank=True)
    social_oidc_domain = models.CharField(max_length=255, null=True, blank=True)
    social_oidc_tenant_id = models.CharField(max_length=120, null=True, blank=True)
    ip_allowlist = models.JSONField(null=True, blank=True)
    retention_days = models.IntegerField(null=True, blank=True)
    # models.py: Step 24 More billing (all nullable for backward-compatible deploys):
    # legal billing company details, Purchase Order number, card vs invoice billing mode, Net terms, and invoice notes.
    billing_company_name = models.CharField(max_length=200, null=True, blank=True)
    billing_email = models.EmailField(max_length=254, null=True, blank=True)
    billing_address = models.TextField(null=True, blank=True)
    billing_po_number = models.CharField(max_length=80, null=True, blank=True)
    billing_method = models.CharField(max_length=16, null=True, blank=True)
    billing_net_days = models.PositiveSmallIntegerField(null=True, blank=True)
    billing_notes = models.TextField(null=True, blank=True)
    # models.py: Step 25 Integrations — rotatable token for live subscribing on-duty .ics / webcal calendar feed.
    calendar_token = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    # models.py: the owner's limits on what the team's notification rules send, each empty for NewsBlur's default
    # (apps/team/notify_rules.py LIMITS): team notifications per teammate an hour, stories from one site per check per
    # teammate, posts per channel an hour, posts per channel per check, and stories one rule sends at once an hour.
    notify_hourly_limit = models.PositiveSmallIntegerField(null=True, blank=True)
    notify_fetch_limit = models.PositiveSmallIntegerField(null=True, blank=True)
    channel_hourly_limit = models.PositiveSmallIntegerField(null=True, blank=True)
    channel_fetch_limit = models.PositiveSmallIntegerField(null=True, blank=True)
    source_hourly_limit = models.PositiveSmallIntegerField(null=True, blank=True)

    def __str__(self):
        return "%s (%s)" % (self.name, self.slug)

    @property
    def members_may_edit_folders(self):
        """Flat-team principle: every active teammate has full folder editing permissions."""
        return True

    @property
    def state_holder_id(self):
        """The account that holds the team's sites, and with them its read state, training, saved stories and
        settings: the owner's, or while a hand over moves them, the previous owner's (state_user)."""
        return self.state_user_id or self.owner_id

    @classmethod
    def bump_folders_version(cls, team_id):
        """The one place that retires every member's cached team folders (apps/team/folders.py). Call it inside
        the transaction of any change to the team's folders, their sites or people, or to who is on the team, so
        no request after the commit reads the old copy. The same change can move which sites the team's notification
        rules cover, or which team sites its teammates' own bells ring on, so for a team that has had a rule or a bell
        holder (notifications_version) it also queues the sync of the team's marker rows once the change commits
        (apps/team/notify_rules.py, apps/team/bells.py); the update returns that column, so no query is added for that.
        """
        table = connection.ops.quote_name(cls._meta.db_table)
        folders_version = connection.ops.quote_name(cls._meta.get_field("folders_version").column)
        notifications_version = connection.ops.quote_name(cls._meta.get_field("notifications_version").column)
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE %s SET %s = COALESCE(%s, 0) + 1 WHERE %s = %%s RETURNING %s"
                % (
                    table,
                    folders_version,
                    folders_version,
                    connection.ops.quote_name(cls._meta.pk.column),
                    notifications_version,
                ),
                [team_id],
            )
            row = cursor.fetchone()
        if row and row[0] is not None:
            # models.py: apps/team/notify_rules.py imports this module.
            from apps.team.notify_rules import sync_markers_on_commit

            sync_markers_on_commit(team_id)

    @classmethod
    def bump_notifications_version(cls, team_id):
        """The one place that retires the team's cached notification rule map (apps/team/notify_rules.py). Call it
        inside the transaction of any change to a rule, its people or a choice, so no request after the commit reads
        the old map."""
        cls.objects.filter(pk=team_id).update(
            notifications_version=Coalesce(F("notifications_version"), 0) + 1
        )

    @classmethod
    def start_schedules(cls, team_id):
        """Stamp schedules_since the first time a team saves a schedule, time off, or handoff note, so read paths
        skip schedule tables for teams that have never used them."""
        cls.objects.filter(pk=team_id, schedules_since__isnull=True).update(
            schedules_since=datetime.datetime.now()
        )

    @classmethod
    def start_alerts(cls, team_id):
        """Stamp alerts_since the first time a team saves a keyword or spike alert, so the send path skips
        TeamKeywordAlert queries for teams that have never configured one."""
        cls.objects.filter(pk=team_id, alerts_since__isnull=True).update(alerts_since=datetime.datetime.now())

    @classmethod
    def lapsed(cls, now):
        """The filter for a team whose plan has lapsed at a moment: nobody owns it, its paid period ended more than
        LAPSE_AFTER before, or it has no paid period and isn't a comp. The hourly task (apps/team/tasks.py) ends an
        active team that matches, and PremiumExpire (apps/profile/tasks.py) stops sparing its owner."""
        return (
            Q(owner__isnull=True)
            | Q(paid_through__lt=now - cls.LAPSE_AFTER)
            | Q(paid_through__isnull=True)
            & (Q(billing_provider__isnull=True) | Q(billing_provider__in=cls.PAID_PROVIDERS))
        )

    @classmethod
    def period_lapsed(cls, paid_through, now):
        """lapsed's rule for one paid period, for a payment before it is written (apps/team/billing.py). An empty
        paid_through is a comp's, which doesn't lapse."""
        return paid_through is not None and paid_through < now - cls.LAPSE_AFTER

    @classmethod
    def paid_for(cls, now):
        """The active teams whose plan hasn't lapsed at a moment (lapsed)."""
        return cls.objects.filter(status=cls.STATUS_ACTIVE).exclude(cls.lapsed(now))

    @property
    def is_comped(self):
        """A comp with no end, which no payment changes (apps/team/billing.py)."""
        return self.billing_provider == self.PROVIDER_COMP and self.paid_through is None

    @property
    def transfer_expire_date(self):
        """When the request to hand this team to a teammate runs out, or None when there is none."""
        if not self.pending_owner_id or not self.transfer_requested_date:
            return None
        return self.transfer_requested_date + datetime.timedelta(days=self.TRANSFER_DAYS)

    def transfer_waits_for(self, user, now=None):
        """Whether a request to hand this team over is waiting for this account to take it up."""
        expire_date = self.transfer_expire_date
        now = now or datetime.datetime.now()
        return bool(expire_date) and self.pending_owner_id == user.pk and expire_date > now

    @classmethod
    def transfers_run_out(cls, now):
        """The teams whose request to hand them over had run out at a moment (expire_transfer)."""
        return cls.objects.filter(
            pending_owner__isnull=False,
            transfer_requested_date__lte=now - datetime.timedelta(days=cls.TRANSFER_DAYS),
        )

    @classmethod
    def create_team(cls, owner, name, plan=PLAN_TEAM, name_confirmed=True):
        """Returns (team, None), or (None, failure reason) when the owner already has a team or is on one.
        name_confirmed is False for a team started with a default name. Teams start through apps/team/billing.py,
        which gives the owner Premium Pro: everything that skips the team lookup for accounts without Pro
        (team_scope) counts on every owner of an active team having it."""
        # models.py: apps/team/folders.py imports apps.reader, which imports apps.profile, which imports this module.
        from apps.team.folders import stored_root_title

        name_confirmed_date = datetime.datetime.now() if name_confirmed else None
        for attempt in range(cls.SLUG_ATTEMPTS):
            try:
                with transaction.atomic():
                    reason = cls._creation_refusal(owner)
                    if reason:
                        return None, reason
                    team = cls.objects.create(
                        name=name,
                        slug=cls._unique_slug(name),
                        owner=owner,
                        plan=plan,
                        name_confirmed_date=name_confirmed_date,
                    )
                    TeamMember.objects.create(
                        team=team,
                        user=owner,
                        role=TeamMember.ROLE_OWNER,
                        folder_title=stored_root_title(owner, name),
                    )
                    TeamSeatStint.open_seat(team.pk, owner.pk)
                    TeamActivity.log(team, owner, "team_created", name=name, plan=plan)
                return team, None
            except IntegrityError:
                # models.py: a create or accept by the same account committed first, so the one team per owner
                # or one active team per account constraint refused this one, and asking again names which.
                # Otherwise a team with the same name took the slug first, and the next attempt picks another.
                reason = cls._creation_refusal(owner)
                if reason:
                    return None, reason
                if attempt == cls.SLUG_ATTEMPTS - 1:
                    raise

    @classmethod
    def _creation_refusal(cls, owner):
        if cls.objects.filter(owner=owner).exists():
            return "already_owns_team"
        if TeamMember.active_membership(owner):
            return "already_on_team"
        return None

    @classmethod
    def _unique_slug(cls, name):
        base = slugify(name)[: cls.NAME_MAX_LENGTH] or "team"
        slug = base
        suffix = 2
        while cls.objects.filter(slug=slug).exists():
            slug = "%s-%s" % (base, suffix)
            suffix += 1
        return slug

    def active_members(self):
        return self.members.filter(status=TeamMember.STATUS_ACTIVE).select_related("user")

    def pending_invites(self):
        return self.invites.filter(
            kind=TeamInvite.KIND_EMAIL,
            accepted_date__isnull=True,
            revoked_date__isnull=True,
            expire_date__gt=datetime.datetime.now(),
        )

    def places_left(self):
        """How many more people the team may invite by email: its maximum size less the seats held and the email
        invites still waiting to be accepted, and never below none (invite_by_email)."""
        held = self.members.filter(status=TeamMember.STATUS_ACTIVE).count()
        return max(0, self.seat_limit - held - self.pending_invites().count())

    def live_join_link(self):
        return self.invites.filter(kind=TeamInvite.KIND_LINK, revoked_date__isnull=True).first()

    def lock(self):
        """Lock this team's row until the surrounding transaction ends. Every change to its seats, roles and
        owner, every invite sent and every new join link happens under this lock."""
        return Team.objects.select_for_update().get(pk=self.pk)

    def add_seat(self, user, role, via, invite=None, session_key=None, directory_record=None):
        """Give user a seat on the team in role, reusing their earlier seat row if they had one: the one join, by
        an invite (TeamInvite.accept) or at a first sign in through the team's provider (apps/team/sso_people.py).
        via is how they came, as Activity names it: "email", "link" or "sso". Returns a failure reason or None:
        "already_member", "removed_by_team" for someone a removal ended (who comes back only by a newer email
        invite, TeamInvite.returns_removed_member, or at a sign in by directory_record, the team's directory record of
        theirs that sign in read under this lock, once it became active after the removal,
        TeamDirectoryUser.brings_back), "already_on_team", "seat_limit" once the seats held reach the
        team's maximum size, or "account_closed" for an account another team's single sign-on closed
        (apps/team/sso_accounts.py open_at_seat, which opens one this team closed). The team row lock makes the maximum
        hold when several people join at once.

        On a team that requires single sign-on, once the join commits, every listed session of a joiner it covers that
        single sign-on didn't make ends, except session_key, the session the join is made in, which stays signed in
        (apps/team/sso_require.py end_other_sessions_at_join). None keeps none."""
        # models.py: apps/team/grants.py, apps/team/tasks.py and apps/team/folders.py import apps.profile, which
        # imports this module; apps/team/sso_require.py imports this module.
        from apps.team.folders import stored_root_title
        from apps.team.grants import grant_team_pro, own_subscription
        from apps.team.read_rows import settle_read_rows_on_commit
        from apps.team.search_indexing import index_search_on_commit
        from apps.team.sso_accounts import open_at_seat
        from apps.team.sso_require import end_other_sessions_at_join
        from apps.team.tasks import SettleOwnPlanOnJoin

        try:
            with transaction.atomic():
                # models.py: the team row locked as Team.lock locks it, with its single sign-on connection read in the
                # same query and left unlocked, so a join learns whether the team requires single sign-on for nothing.
                team = (
                    Team.objects.select_for_update(of=("self",))
                    .select_related("sso_connection")
                    .get(pk=self.pk)
                )
                member = TeamMember.objects.filter(team=team, user=user).first()
                if member and member.status == TeamMember.STATUS_ACTIVE:
                    return "already_member"
                if member and not self._returns(member, invite, directory_record):
                    return "removed_by_team"
                if TeamMember.active_membership(user):
                    return "already_on_team"
                if team.members.filter(status=TeamMember.STATUS_ACTIVE).count() >= team.seat_limit:
                    return "seat_limit"
                # models.py: an account closed when its seat on this team ended opens again here, with the seat or not
                # at all, and nowhere else; a seat on another team is refused, since it can't open the account
                # (apps/team/sso_accounts.py). An open account pays nothing.
                reason = open_at_seat(team, user)
                if reason:
                    return reason

                now = datetime.datetime.now()
                rejoin = {}
                if not member:
                    member = TeamMember(team=team, user=user)
                elif member.removed_date:
                    # models.py: the seat row is reused, so the stint it held is kept on the join for the shared
                    # allowances to count what the team used during it (_earlier_seats).
                    rejoin["earlier_seat"] = [member.joined_date.isoformat(), member.removed_date.isoformat()]
                member.role = role
                member.status = TeamMember.STATUS_ACTIVE
                member.invited_by = invite.created_by if invite else None
                member.joined_date = now
                member.removed_by = None
                member.departure = None
                member.removed_date = None
                # models.py: settled again on every join, since the team may have been renamed since an earlier seat.
                member.folder_title = stored_root_title(user, team.name)
                member.save()
                TeamSeatStint.open_seat(team.pk, user.pk)
                Team.bump_folders_version(team.pk)

                if invite and invite.kind == TeamInvite.KIND_EMAIL:
                    invite.accepted_by = user
                    invite.accepted_date = now
                    invite.save(update_fields=["accepted_by", "accepted_date"])
                TeamActivity.log(team, user, "member_joined", role=role, via=via, **rejoin)
                # models.py: granted in the seat's own transaction, so a seat never commits without its Pro.
                grant = grant_team_pro(member)
                # models.py: the team's sites the joiner sees now are indexed for search when someone who sees them,
                # the joiner included, searches and nobody has indexed them.
                index_search_on_commit(team.pk)
                # models.py: and the joiner starts their own read state of each they read in a read receipts or
                # personal folder (apps/team/read_rows.py).
                settle_read_rows_on_commit(team)
                # models.py: the plan the joiner pays for on their own is settled once the seat commits, and only
                # on a join. A lapsed team coming back (apps/team/grants.py activate_team) leaves it alone. Stripe
                # and PayPal are asked only from the task, never during the join request.
                if own_subscription(user):
                    transaction.on_commit(
                        lambda: SettleOwnPlanOnJoin.delay(grant_id=grant.pk, joined_at=now.timestamp())
                    )
                # models.py: every join gives its seat here, so this is where a joiner a team's Require single sign-on
                # covers is signed out everywhere else, once the seat commits.
                end_other_sessions_at_join(team, user, session_key)
        except IntegrityError:
            # models.py: the same account joined another team at the same moment, and the one active team
            # constraint on TeamMember refused this join.
            if TeamMember.active_membership(user):
                return "already_on_team"
            raise
        return None

    @staticmethod
    def _returns(member, invite, directory_record=None):
        """Whether someone whose seat on the team ended may take one again: anyone who left, and someone a removal
        ended only by a newer email invite (TeamInvite.returns_removed_member) or, signing in, by a directory record of
        theirs that became active after the removal (TeamDirectoryUser.brings_back)."""
        if invite:
            return invite.returns_removed_member(member)
        if member.departure != TeamMember.DEPARTURE_REMOVED:
            return True
        return directory_record is not None and directory_record.brings_back(member)

    def rename(self, actor, name):
        """Only the owner renames the team (apps/team/views.py), and the first rename confirms the name. The team's
        top level folder takes the new name for every member, under its alternate title for a member with a
        private top level folder of that name, and what each member keeps under its old title follows it
        (apps/team/folders.py team_renamed)."""
        # models.py: apps/team/folders.py imports apps.reader, which imports apps.profile, which imports this module.
        from apps.team.folders import team_renamed

        with transaction.atomic():
            team = self.lock()
            old_name = team.name
            team.name = name
            if not team.name_confirmed_date:
                team.name_confirmed_date = datetime.datetime.now()
            team.save(update_fields=["name", "name_confirmed_date", "updated_date"])
            team_renamed(team, old_name)
            Team.bump_folders_version(team.pk)
            TeamActivity.log(team, actor, "team_renamed", old_name=old_name, name=name)
        self.name = team.name
        self.name_confirmed_date = team.name_confirmed_date

    @classmethod
    def chosen_seat_limit(cls, value):
        """A maximum team size as its owner, staff or a buyer gives it (set_seat_limit, apps/team/stripe_billing.py
        team_checkout): a whole number of people from 1 up, owner included, or None. Raising it has no ceiling.
        """
        try:
            size = int(value)
        except (TypeError, ValueError):
            return None
        return size if 1 <= size <= cls.SEAT_LIMIT_COLUMN_MAX else None

    def set_seat_limit(self, actor, seat_limit, as_owner=False):
        """Any active teammate (as_owner) or staff set the team's maximum size (chosen_seat_limit), up as far as they
        like or down to the seats in use and never below, so a lower size takes nobody's seat. The seats are counted
        under the team row lock every join takes (TeamInvite.accept), and the actor's active seat is verified under it.
        Returns a failure reason or None."""
        seat_limit = self.chosen_seat_limit(seat_limit)
        if not seat_limit:
            return "invalid_seat_limit"
        with transaction.atomic():
            team = self.lock()
            if (
                as_owner
                and not TeamMember.objects.filter(
                    team=team, user_id=actor.pk, status=TeamMember.STATUS_ACTIVE
                ).exists()
            ):
                return "not_allowed"
            if team.members.filter(status=TeamMember.STATUS_ACTIVE).count() > seat_limit:
                return "seat_limit_below_seats"
            if team.seat_limit != seat_limit:
                TeamActivity.log(
                    team, actor, "seat_limit_changed", old_seat_limit=team.seat_limit, seat_limit=seat_limit
                )
                team.seat_limit = seat_limit
                team.save(update_fields=["seat_limit", "updated_date"])
        self.seat_limit = seat_limit
        return None

    def set_comped_plan(self, actor, plan):
        """Staff choose a comped team's plan. A team that is paid for is on the plan its payments are for
        (apps/team/billing.py record_team_payment). Returns a failure reason or None."""
        with transaction.atomic():
            team = self.lock()
            if not team.is_comped:
                return "plan_follows_payments"
            if team.plan != plan:
                TeamActivity.log(team, actor, "plan_changed", old_plan=team.plan, plan=plan)
                team.plan = plan
                team.save(update_fields=["plan", "updated_date"])
        self.plan = plan
        return None

    def invite_by_email(self, actor, emails, role, folder_ids=None, group_ids=None):
        """Invite each address, or refresh and resend its live invite. Returns a failure reason or None: "team_full"
        when the seats held, the email invites still waiting and the new ones would pass the team's maximum size
        (places_left), counting a resent invite once. The team row lock keeps the maximum, the daily limit and one live
        invite per address when invites are sent at once, and each email goes out from its own task once the invites
        have committed (apps/team/tasks.py). Optional `folder_ids` and `group_ids` preselect folders/groups
        automatically granted when the invitee joins (Step 23)."""
        # models.py: apps/team/tasks.py imports apps/team/grants.py, which imports apps.profile, which imports
        # this module.
        from apps.team.folders import TeamFolderTree, sees
        from apps.team.tasks import SendTeamInviteEmail

        raw_folders = sorted({int(f) for f in (folder_ids or ()) if str(f).isdigit()})
        raw_groups = sorted({int(g) for g in (group_ids or ()) if str(g).isdigit()})
        if raw_folders or raw_groups:
            tree = TeamFolderTree(self)
            actor_id = actor.pk if actor else None
            visible_fids = {
                fid
                for fid in tree.folders
                if actor_id is None or sees(tree.effective_audience(fid), actor_id)
            }
            pre_folders = [fid for fid in raw_folders if fid in visible_fids] or None
            if raw_groups:
                team_groups = list(
                    TeamGroup.objects.filter(team_id=self.pk, pk__in=raw_groups).values_list("pk", flat=True)
                )
                group_fids = {}
                for gid, fid in TeamGroupFolder.objects.filter(group_id__in=team_groups).values_list(
                    "group_id", "team_folder_id"
                ):
                    group_fids.setdefault(gid, set()).add(fid)
                pre_groups = [
                    gid for gid in team_groups if group_fids.get(gid, set()).issubset(visible_fids)
                ] or None
            else:
                pre_groups = None
        else:
            pre_folders = None
            pre_groups = None

        with transaction.atomic():
            team = self.lock()
            if team.status != Team.STATUS_ACTIVE:
                return "team_inactive"
            waiting = team.pending_invites()
            new_emails = [email for email in emails if not waiting.filter(email__iexact=email).exists()]
            if len(new_emails) > team.places_left():
                return "team_full"
            now = datetime.datetime.now()
            day_ago = now - datetime.timedelta(days=1)
            sent_today = self.activities.filter(action="invite_sent", created_date__gte=day_ago).count()
            if sent_today + len(emails) > self.EMAIL_INVITES_PER_DAY:
                return "invite_limit"

            expire_date = now + datetime.timedelta(days=TeamInvite.EMAIL_INVITE_DAYS)
            for email in emails:
                invite = self.pending_invites().filter(email__iexact=email).first()
                if invite:
                    # models.py: a resend dates the invite anew, which is what lets it bring back someone
                    # removed before it (TeamInvite.accept).
                    invite.role = role
                    invite.created_by = actor
                    invite.created_date = now
                    invite.expire_date = expire_date
                    invite.folder_ids = pre_folders
                    invite.group_ids = pre_groups
                    invite.save(
                        update_fields=[
                            "role",
                            "created_by",
                            "created_date",
                            "expire_date",
                            "folder_ids",
                            "group_ids",
                        ]
                    )
                else:
                    invite = TeamInvite.objects.create(
                        team=self,
                        kind=TeamInvite.KIND_EMAIL,
                        email=email,
                        token=TeamInvite.new_token(),
                        role=role,
                        created_by=actor,
                        created_date=now,
                        expire_date=expire_date,
                        folder_ids=pre_folders,
                        group_ids=pre_groups,
                    )
                TeamActivity.log(self, actor, "invite_sent", email=email, role=role)
                transaction.on_commit(
                    lambda invite_id=invite.pk: SendTeamInviteEmail.delay(invite_id=invite_id)
                )
        return None

    def create_join_link(self, actor):
        """Replace any live join link with a new one, so a team never has two. Returns a failure reason or
        None."""
        with transaction.atomic():
            team = self.lock()
            if team.status != Team.STATUS_ACTIVE:
                return "team_inactive"
            replaced = self.invites.filter(kind=TeamInvite.KIND_LINK, revoked_date__isnull=True).update(
                revoked_date=datetime.datetime.now()
            )
            TeamInvite.objects.create(
                team=self,
                kind=TeamInvite.KIND_LINK,
                token=TeamInvite.new_token(),
                role=TeamMember.ROLE_MEMBER,
                created_by=actor,
            )
            TeamActivity.log(self, actor, "join_link_created", replaced=bool(replaced))
        return None

    def revoke_join_link(self, actor):
        revoked = self.invites.filter(kind=TeamInvite.KIND_LINK, revoked_date__isnull=True).update(
            revoked_date=datetime.datetime.now()
        )
        if revoked:
            TeamActivity.log(self, actor, "join_link_revoked")

    def _locked_seats(self, actor_membership, member):
        """Lock the team row and read both seats again, so a role or seat change decided on an earlier read
        can't cross another one. Every change to who holds which seat goes through this lock. Returns the actor's
        and the member's active seats; either is None once it is no longer active, and the actor's is None when no
        actor_membership is given (the team's directory, end_seat)."""
        self.lock()
        seats = TeamMember.objects.select_related("user").filter(team=self, status=TeamMember.STATUS_ACTIVE)
        actor = seats.filter(pk=actor_membership.pk).first() if actor_membership is not None else None
        return actor, seats.filter(pk=member.pk).first()

    def change_role(self, actor_membership, member, role):
        """Roles are flat (Owner + Member only); ownership moves via transfer_ownership."""
        return "not_allowed"

    def set_members_edit_folders(self, actor_membership, allowed):
        """Flat-team principle: every active teammate can always edit team folders; legacy endpoint is a no-op."""
        with transaction.atomic():
            self.lock()
            actor = TeamMember.objects.filter(
                pk=actor_membership.pk, team=self, status=TeamMember.STATUS_ACTIVE
            ).first()
            if not actor:
                return "not_allowed"
        return None

    def remove_member(self, actor_membership, member):
        """The owner or a manager removes a teammate (end_seat). Returns a failure reason or None."""
        return self.end_seat(member, actor_membership=actor_membership)

    def end_seat(self, member, actor_membership=None, via=None, began_before=None):
        """The one way someone else ends a teammate's seat, with everything that follows: the owner or a manager
        removing them (remove_member, actor_membership being their own seat, held to TeamMember.can_remove), or the
        team's directory deactivating them (apps/team/scim.py: no actor, via "scim"), which skips that permission check
        alone and never ends the owner's seat. began_before, for the directory, ends the seat only when it began before
        that moment, read under the lock, so a seat given after a deactivation stays. Activity names the remover, or no
        one and via for the directory. Returns a failure reason or None: not_allowed, not_found, or team_moving while a
        hand over still needs the seat."""
        # models.py: apps/team/state_move.py, apps/team/sso_sessions.py and apps/team/sso_accounts.py import this
        # module.
        from apps.team.sso_accounts import close_account
        from apps.team.sso_sessions import sign_out_removed_on_commit
        from apps.team.state_move import previous_owner_leaving

        with previous_owner_leaving(self.pk, member.user_id) as mark_leaving, transaction.atomic():
            actor, member = self._locked_seats(actor_membership, member)
            if actor_membership is not None and not actor:
                return "not_allowed"
            if not member or (began_before is not None and member.joined_date >= began_before):
                return "not_found"
            if actor is not None and not actor.can_remove(member):
                return "not_allowed"
            if actor is None and member.role == TeamMember.ROLE_OWNER:
                return "not_allowed"
            # models.py: the previous owner's account holds the team's state until a hand over has moved it
            # (apps/team/state_move.py), so their seat stays until then.
            if Team.objects.filter(pk=self.pk, state_user_id=member.user_id).exists():
                return "team_moving"
            # models.py: a hand over's move stops carrying the sites the previous owner keeps once their seat ends,
            # marked now that nothing can refuse the end, before it commits (apps/team/state_move.py).
            mark_leaving()
            remover = actor.user if actor is not None else None
            member.mark_removed(removed_by=remover, departure=TeamMember.DEPARTURE_REMOVED)
            # models.py: an account this team's single sign-on made is closed with its seat, on a team where a
            # removal signs the person out (apps/team/sso_accounts.py), and the Activity entry says so. The seat's team
            # is read after the lock, so the rule answers for the team as it is now.
            closed = close_account(member.team, member)
            details = dict(closed, via=via) if via else closed
            TeamActivity.log(
                self,
                remover,
                "member_removed",
                user_id=member.user_id,
                username=member.user.username,
                **details
            )
            # models.py: on an active Premium Team Enterprise team with a provider saved, the person is signed out on
            # every device and their connected apps disconnected once this commits (apps/team/sso_sessions.py).
            sign_out_removed_on_commit(self.pk, member.user_id)
        return None

    def request_transfer(self, owner_membership, new_owner_membership):
        """The owner asks another active teammate to take the team over. The team changes hands once that teammate
        pays for a team plan, or accepts a comp, within TRANSFER_DAYS (apps/team/billing.py), and until then the
        owner still owns and pays for it. A new request replaces the one before, and the teammate is emailed once it
        commits. Returns a failure reason or None."""
        # models.py: apps/team/tasks.py imports apps/team/grants.py, which imports apps.profile, which imports
        # this module.
        from apps.team.tasks import EmailTeamTransferRequested

        with transaction.atomic():
            owner, new_owner = self._locked_seats(owner_membership, new_owner_membership)
            if not owner or owner.role != TeamMember.ROLE_OWNER:
                return "not_allowed"
            if not new_owner or new_owner.pk == owner.pk:
                return "not_found"
            # models.py: a hand over still moving the team's state to the last owner's account is finished first
            # (apps/team/state_move.py).
            if TeamStateMove.objects.filter(team_id=self.pk).exists():
                return "team_moving"
            self.pending_owner = new_owner.user
            self.transfer_requested_date = datetime.datetime.now()
            self.save(update_fields=["pending_owner", "transfer_requested_date", "updated_date"])
            TeamActivity.log(
                self,
                owner.user,
                "transfer_requested",
                user_id=new_owner.user_id,
                username=new_owner.user.username,
            )
            transaction.on_commit(
                lambda: EmailTeamTransferRequested.delay(team_id=self.pk, pending_owner_id=new_owner.user_id)
            )
        return None

    def cancel_transfer(self, user):
        """Only the owner cancels the request. Returns a failure reason or None."""
        with transaction.atomic():
            team = self.lock()
            if team.owner_id != user.pk:
                return "not_allowed"
            return team._end_transfer(user, "transfer_cancelled")

    def decline_transfer(self, user):
        """Only the teammate asked declines the request. Returns a failure reason or None."""
        with transaction.atomic():
            team = self.lock()
            if team.pending_owner_id != user.pk:
                return "no_transfer"
            return team._end_transfer(user, "transfer_declined")

    def expire_transfer(self, now):
        """The hourly task (apps/team/tasks.py) ends a request that ran out, read again under the team row lock so a
        request made since is kept."""
        with transaction.atomic():
            team = self.lock()
            if team.transfer_expire_date and team.transfer_expire_date <= now:
                team._end_transfer(None, "transfer_expired")

    def _end_transfer(self, actor, action):
        if not self.pending_owner_id:
            return "no_transfer"
        TeamActivity.log(self, actor, action, user_id=self.pending_owner_id)
        self.pending_owner = None
        self.transfer_requested_date = None
        self.save(update_fields=["pending_owner", "transfer_requested_date", "updated_date"])
        return None

    def transfer_canonical(self, viewer_id):
        """The request waiting on this team for every client's team dialog, or None: who was asked, when it runs
        out, whether the viewer is the one asked, and what the new owner pays from the day they pay, nothing for a comp:
        the base and teammate rate in cents, the rate version and maximum team size their checkout posts, and a
        sentence saying so (apps/team/client_billing.py transfer_terms). These are the rates any account is sold a team
        at now, so everyone on the team may see them."""
        # models.py: apps/team/client_billing.py imports this module.
        from apps.team.client_billing import transfer_terms

        expire_date = self.transfer_expire_date
        if not expire_date or expire_date <= datetime.datetime.now():
            return None
        return {
            "pending_owner_id": self.pending_owner_id,
            "pending_owner": self.pending_owner.username,
            "expire_date": expire_date,
            "is_pending_owner": viewer_id == self.pending_owner_id,
            "plan": self.plan,
            **transfer_terms(self),
        }

    def transfer_rates(self):
        """The rates of the team's plan a new owner agrees to and pays from a hand over on (apps/team/rates.py): its
        base and its rate for each other teammate who reads that month."""
        # models.py: apps/team/rates.py imports this module.
        from apps.team.rates import offered_rates

        return offered_rates().of(self.plan)

    def most_a_month_cents(self):
        """The most a month of the team can cost its owner, in cents, at the rates in force this month
        (apps/team/rates.py): the base of its plan, and the teammate rate for each place its maximum size holds besides
        the owner's, which is what a month costs when every place is held all month by someone who reads. Nothing for
        a comp."""
        if self.is_comped:
            return 0
        rates = self.rates_this_month()
        return rates.base_cents + (self.seat_limit - 1) * rates.teammate_cents

    def rates_this_month(self):
        """The rates of the team's plan in force this month in UTC (apps/team/rates.py): its base and its rate for each
        other teammate who reads a story in the month."""
        # models.py: apps/team/rates.py imports this module.
        from apps.team.rates import rates_in_force

        month = months.month_start(months.now_unix())
        return rates_in_force(self, month).of(self.plan)

    def billing_canonical(self):
        """The team's billing as only its owner sees it in the team dialog (apps/team/client_billing.py
        owner_billing)."""
        # models.py: apps/team/client_billing.py imports this module.
        from apps.team.client_billing import owner_billing

        return owner_billing(self)

    def canonical(self, membership):
        # models.py: apps/team/sso_sessions.py and apps/team/sso_accounts.py import this module.
        from apps.team.sso_accounts import leaving_closes_account, removal_closes_account
        from apps.team.sso_recovery import personal_email_payload
        from apps.team.sso_sessions import removal_sign_out_message

        members = list(self.active_members().order_by("joined_date"))
        photos = profile_photos([member.user_id for member in members])
        data = {
            "id": self.pk,
            "name": self.name,
            "name_needs_confirming": self.name_confirmed_date is None,
            "slug": self.slug,
            "plan": self.plan,
            "status": self.status,
            "presence_hidden": bool(membership.presence_hidden),
            "away_hours": membership.away_hours if membership.away_hours is not None else 8,
            "coverage_report": membership.wants_coverage_report,
            # models.py: the team's maximum size, owner included, how many hold a seat now, and whether this viewer
            # may change the maximum, as only the owner may (set_seat_limit), up to the largest it takes
            # (chosen_seat_limit).
            "seat_limit": self.seat_limit,
            "max_seat_limit": self.SEAT_LIMIT_COLUMN_MAX,
            "seats_used": len(members),
            "can_change_seat_limit": True,
            "can_manage_billing": True,
            "role": TeamMember.ROLE_OWNER
            if membership.role == TeamMember.ROLE_OWNER
            else TeamMember.ROLE_MEMBER,
            "members": [member.canonical(photos.get(member.user_id)) for member in members],
            "transfer": self.transfer_canonical(membership.user_id),
            # models.py: flat-team principle — every active teammate can edit folders and manage the team.
            "members_edit_folders": True,
            "can_change_members_edit_folders": False,
            "can_edit_folders": membership.can_edit_folders(self),
        }
        # models.py: flat-team principle — every active teammate sees and manages billing, invites, and removals.
        data["billing"] = self.billing_canonical()
        if membership.is_manager:
            invites = self.pending_invites().select_related("created_by").order_by("-created_date")
            data["invites"] = [invite.canonical() for invite in invites]
            join_link = self.live_join_link()
            data["join_link"] = join_link and {
                "url": join_link.join_url,
                "created_date": join_link.created_date,
            }
            # models.py: on a team where removing a teammate also signs them out (apps/team/sso_sessions.py), the
            # sentence each client adds to its Remove confirmation; None elsewhere.
            data["removal_signs_out"] = removal_sign_out_message(self)
            # models.py: and which teammates' accounts this team's single sign-on made, whose removal also closes
            # them, with the sentence for that confirmation (apps/team/sso_accounts.py); None elsewhere.
            data["removal_closes_account"] = removal_closes_account(
                self, [member.user_id for member in members], signs_out=data["removal_signs_out"] is not None
            )
        # models.py: the sentence for this viewer's own Leave confirmation when leaving closes their account
        # (apps/team/sso_accounts.py), else None. A manager's is read from the list above, at no cost.
        closes = data.get("removal_closes_account")
        data["leaving_closes_account"] = leaving_closes_account(
            self,
            membership,
            made_user_ids=(closes or {}).get("user_ids", []) if membership.is_manager else None,
        )
        # models.py: on a team that requires single sign-on, whether this viewer is asked for a personal email, the
        # sentence asking them and the address they added (apps/team/sso_recovery.py); None, reading nothing more,
        # anywhere else. Leaving closing their account already says this team's single sign-on made it.
        viewer = next(
            (member.user for member in members if member.user_id == membership.user_id), membership.user
        )
        data["personal_email"] = personal_email_payload(
            self, membership, viewer, made=data["leaving_closes_account"] is not None or None
        )
        if self.schedules_since is not None:
            from apps.team.schedules import load_open_time_off

            usernames = {member.user_id: member.user.username for member in members}
            open_time_off = load_open_time_off(self)
            for item in open_time_off:
                item["username"] = usernames.get(item["user_id"])
            data["time_off"] = open_time_off
        return data

    def staff_canonical(self, user_id):
        """The team as the staff User Admin dialog shows it for the account user_id on it, billing included
        (apps/team/views.py staff_team). Only staff see it."""
        # models.py: apps/team/sso_recovery.py imports this module.
        from apps.team.sso_recovery import closed_accounts_listing

        members = list(self.active_members().order_by("joined_date"))
        transfer = self.transfer_canonical(user_id)
        return {
            "id": self.pk,
            "name": self.name,
            "role": next((member.role for member in members if member.user_id == user_id), None),
            "owner": self.owner.username if self.owner else None,
            "plan": self.plan,
            "status": self.status,
            "seats_used": len(members),
            "seat_limit": self.seat_limit,
            # models.py: the largest maximum team size the server takes (chosen_seat_limit), for the staff input.
            "max_seat_limit": self.SEAT_LIMIT_COLUMN_MAX,
            "billing_provider": self.billing_provider,
            "billing_reference": self.billing_reference,
            "paid_through": self.paid_through,
            "comped": self.is_comped,
            "pending_plan": self.pending_plan,
            "pending_owner": transfer["pending_owner"] if transfer else None,
            "members": [{"username": member.user.username, "role": member.role} for member in members],
            # models.py: the accounts this team's single sign-on closed that are still closed, for staff's two
            # actions on them (apps/team/views.py staff_closed_sites, staff_open_closed_account). One query.
            "closed_accounts": closed_accounts_listing(self),
        }


class TeamMember(models.Model):
    ROLE_OWNER = "owner"
    ROLE_MANAGER = "manager"
    ROLE_MEMBER = "member"
    ROLE_CHOICES = (
        (ROLE_OWNER, "Owner"),
        (ROLE_MANAGER, "Manager"),
        (ROLE_MEMBER, "Member"),
    )

    STATUS_ACTIVE = "active"
    STATUS_REMOVED = "removed"
    STATUS_CHOICES = (
        (STATUS_ACTIVE, "Active"),
        (STATUS_REMOVED, "Removed"),
    )

    DEPARTURE_LEFT = "left"
    DEPARTURE_REMOVED = "removed"
    DEPARTURE_CHOICES = (
        (DEPARTURE_LEFT, "Left"),
        (DEPARTURE_REMOVED, "Removed"),
    )

    team = models.ForeignKey(Team, related_name="members", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="team_memberships", on_delete=models.CASCADE)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default=ROLE_MEMBER)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    invited_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    # models.py: who ended the seat. The member themselves when they left, a manager or owner when removed.
    removed_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    # models.py: whether the seat ended by leaving or by a removal. It outlives removed_by, which empties when the
    # remover's account is deleted, and decides how the person may come back (TeamInvite.accept).
    departure = models.CharField(max_length=8, choices=DEPARTURE_CHOICES, null=True, blank=True)
    joined_date = models.DateTimeField(default=datetime.datetime.now)
    removed_date = models.DateTimeField(null=True, blank=True)
    # models.py: the title this member sees on the team's top level folder when one of their own top level folders
    # already has the team's name, so neither folder's sites hide the other's (apps/team/folders.py). Empty means
    # the team's name. Set on joining, when the team starts and when it is renamed, and kept so it doesn't shift.
    folder_title = models.CharField(max_length=255, null=True, blank=True)
    # models.py: the span of the team's billing this teammate last read a story in, keyed as TeamMonthlyReader keys
    # it, so once their first read of a span is recorded every other read in it compares the seat the request already
    # holds and writes nothing (apps/team/accounts.py TeamAccounts.note_reading). Empty until their first read, and
    # kept when they leave and come back, since the span's record of them stays too.
    active_month = models.DateTimeField(null=True, blank=True)
    # models.py: when this teammate last viewed their team notices ("For you": mentions, sent/assigned stories, must
    # reads, apps/team/notices.py). Nullable so existing rows default to unseen without locking team_teammember.
    notices_seen_date = models.DateTimeField(null=True, blank=True)
    # models.py: when True, this teammate opts out of live folder presence (Q12, apps/team/presence.py). Nullable
    # so existing rows default to visible (False) without locking team_teammember.
    presence_hidden = models.BooleanField(null=True, blank=True)
    # models.py: when this teammate's last long absence started, for "While you were out" (apps/team/while_away.py).
    # Cleared on dismiss; replaced on the next visit after away_hours away.
    away_since = models.DateTimeField(null=True, blank=True)
    # models.py: per-person threshold in hours before "While you were out" greets them (Q13; None means 8, 0 means off).
    away_hours = models.PositiveSmallIntegerField(null=True, blank=True)
    # models.py: whether this teammate receives the weekly coverage report email (apps/team/coverage_report.py).
    # None means the role default: on for owner and managers, off for members (Q11).
    coverage_report = models.BooleanField(null=True, blank=True)
    # models.py: per-teammate quiet hours (Step 19, apps/team/quiet_hours.py). Minute of day 0..1439 in their chosen zone.
    quiet_hours_start = models.SmallIntegerField(null=True, blank=True)
    quiet_hours_end = models.SmallIntegerField(null=True, blank=True)
    quiet_hours_timezone = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        unique_together = ("team", "user")
        constraints = [
            # models.py: an account is active on one team at a time, as owner or member. This settles one
            # account accepting two teams' invites at the same moment, which no single team lock can.
            models.UniqueConstraint(
                fields=["user"], condition=Q(status="active"), name="team_member_one_active_team"
            ),
        ]

    def __str__(self):
        return "%s on %s (%s, %s)" % (self.user_id, self.team_id, self.role, self.status)

    @classmethod
    def active_membership(cls, user):
        return cls.objects.select_related("team").filter(user=user, status=cls.STATUS_ACTIVE).first()

    @property
    def is_manager(self):
        """Flat-team principle: every active teammate has full team permissions."""
        return self.status == self.STATUS_ACTIVE

    @property
    def wants_coverage_report(self):
        """Whether this seat receives the weekly coverage report email (default ON for every active teammate)."""
        if self.coverage_report is None:
            return self.status == self.STATUS_ACTIVE
        return bool(self.coverage_report)

    @classmethod
    def role_edits_folders(cls, role, team):
        """Flat-team principle: every active teammate may change the team's folders."""
        return True

    def can_edit_folders(self, team=None):
        """Flat-team principle: every active teammate may manage the team's folders, sites, schedules, and settings."""
        return self.status == self.STATUS_ACTIVE

    def can_remove(self, member):
        """Flat-team principle: any active teammate can remove any other member; nobody removes the owner (transfer
        ownership first) or themselves (leave is its own action)."""
        if self.status != self.STATUS_ACTIVE or member.pk == self.pk or member.role == self.ROLE_OWNER:
            return False
        return True

    def mark_removed(self, removed_by, departure):
        """Called under the team row lock (Team._locked_seats, leave). Team Pro ends with the seat, in the same
        transaction, and once that commits the person gets one email saying which plan they are on now. A
        teammate of a lapsed team has no Pro left to end, and the lapse already emailed them. Nothing of the team stays
        on the person's account (apps/team/lifecycle.py seat_ended)."""
        # models.py: apps/team/grants.py imports apps.profile, which imports this module.
        from apps.relevance.models import delete_team_reading
        from apps.team.grants import release_team_pro, send_seat_ended_email
        from apps.team.lifecycle import seat_ended

        self.status = self.STATUS_REMOVED
        self.removed_by = removed_by
        self.departure = departure
        self.removed_date = datetime.datetime.now()
        self.save(update_fields=["status", "removed_by", "departure", "removed_date"])
        TeamSeatStint.close_seats(self.team_id, user_id=self.user_id)
        # models.py: a request to hand the team to this teammate ends with their seat.
        Team.objects.filter(pk=self.team_id, pending_owner_id=self.user_id).update(
            pending_owner=None, transfer_requested_date=None
        )
        # models.py: the teammates' cached team folders list this person among the members, audiences and
        # assignees.
        Team.bump_folders_version(self.team_id)
        seat_ended(self)
        # models.py: what the person taught the team's relevance by reading, saving and sharing goes with the seat once
        # its end commits, and their presses stay with the team, like their training (apps/relevance/models.py).
        team_id, user_id = self.team_id, self.user_id
        transaction.on_commit(lambda: delete_team_reading(team_id, user_id))

        plan = release_team_pro(self.user)
        if plan is None:
            return
        team = self.team
        transaction.on_commit(lambda: send_seat_ended_email(self.user, team, plan))

    def leave(self):
        """Returns a failure reason or None. The role is read again under the team row lock, so a transfer that
        makes this member the owner at the same moment can't leave the team without one."""
        # models.py: apps/team/state_move.py and apps/team/sso_accounts.py import this module.
        from apps.team.sso_accounts import close_account
        from apps.team.state_move import previous_owner_leaving

        with previous_owner_leaving(self.team_id, self.user_id) as mark_leaving, transaction.atomic():
            self.team.lock()
            seat = (
                TeamMember.objects.filter(pk=self.pk, status=self.STATUS_ACTIVE)
                .select_related("team")
                .first()
            )
            if not seat:
                return "not_found"
            if seat.role == self.ROLE_OWNER:
                return "owner_cannot_leave"
            if seat.team.state_user_id == seat.user_id:
                return "team_moving"
            # models.py: a hand over's move stops carrying the sites the previous owner keeps once their seat ends,
            # marked now that nothing can refuse the end, before it commits (apps/team/state_move.py).
            mark_leaving()
            seat.mark_removed(removed_by=self.user, departure=self.DEPARTURE_LEFT)
            # models.py: leaving closes an account this team's single sign-on made, as a removal does, and signs it
            # out once this commits (apps/team/sso_accounts.py). This one call is the whole of it at a leave.
            closed = close_account(seat.team, seat, sign_out=True)
            TeamActivity.log(seat.team, self.user, "member_left", **closed)
        return None

    def canonical(self, photo_url=None):
        return {
            "user_id": self.user_id,
            "username": self.user.username,
            "role": self.ROLE_OWNER if self.role == self.ROLE_OWNER else self.ROLE_MEMBER,
            "joined_date": self.joined_date,
            "photo_url": photo_url,
        }


class TeamInvite(models.Model):
    KIND_EMAIL = "email"
    KIND_LINK = "link"
    KIND_CHOICES = (
        (KIND_EMAIL, "Email"),
        (KIND_LINK, "Join link"),
    )

    EMAIL_INVITE_DAYS = 14

    team = models.ForeignKey(Team, related_name="invites", on_delete=models.CASCADE)
    kind = models.CharField(max_length=8, choices=KIND_CHOICES)
    email = models.EmailField(blank=True)
    token = models.CharField(max_length=64, unique=True)
    role = models.CharField(max_length=16, choices=TeamMember.ROLE_CHOICES, default=TeamMember.ROLE_MEMBER)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    # models.py: email invites expire; a join link lives until it is revoked or regenerated.
    expire_date = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    accepted_date = models.DateTimeField(null=True, blank=True)
    revoked_date = models.DateTimeField(null=True, blank=True)
    # models.py: Step 23 preselected folders and groups granted immediately when the invitee joins.
    folder_ids = models.JSONField(null=True, blank=True)
    group_ids = models.JSONField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team"],
                condition=Q(kind="link", revoked_date__isnull=True),
                name="team_invite_one_live_join_link",
            ),
        ]

    def __str__(self):
        return "%s invite to %s (%s)" % (self.kind, self.team_id, self.email or "link")

    @staticmethod
    def new_token():
        return secrets.token_urlsafe(24)

    @property
    def join_url(self):
        # models.py: a path, which the iOS and Android apps can claim and the web sends on to its join screen
        # (apps/team/views.py join).
        return "https://%s%s" % (Site.objects.get_current().domain, reverse("team-join", args=[self.token]))

    def refusal_reason(self):
        if self.revoked_date:
            return "invite_revoked"
        if self.kind == self.KIND_EMAIL and self.accepted_date:
            return "invite_used"
        if self.expire_date and self.expire_date <= datetime.datetime.now():
            return "invite_expired"
        if self.team.status != Team.STATUS_ACTIVE:
            return "team_inactive"
        return None

    def returns_removed_member(self, member):
        """Someone a manager removed comes back only by an email invite sent after the removal, so neither a
        join link they kept nor an older invite still in their inbox reopens the seat. Someone who left can
        come back with either."""
        if member.departure != TeamMember.DEPARTURE_REMOVED:
            return True
        return self.kind == self.KIND_EMAIL and self.created_date > member.removed_date

    def accept(self, user, session_key=None):
        """Join the team, reusing the user's earlier seat row if they had one. Returns a failure reason or
        None: "seat_limit" once the seats held reach the team's maximum size, whatever invite or join link is used.
        The team row lock makes the maximum and the single use of an email invite hold when several people accept at
        once: the invite is read again under it, and the seat is given by Team.add_seat in the same transaction.
        session_key is the session the invite is accepted in, which stays signed in on a team that requires single
        sign-on (Team.add_seat).
        """
        with transaction.atomic():
            team = self.team.lock()
            invite = TeamInvite.objects.select_related("team").get(pk=self.pk)
            reason = invite.refusal_reason()
            if reason:
                return reason
            reason = team.add_seat(user, invite.role, invite.kind, invite=invite, session_key=session_key)
            if not reason and (invite.folder_ids or invite.group_ids):
                from apps.team.groups_workspaces import apply_invite_preselections

                apply_invite_preselections(team, user, invite)
            return reason

    def revoke(self, actor):
        self.revoked_date = datetime.datetime.now()
        self.save(update_fields=["revoked_date"])
        TeamActivity.log(self.team, actor, "invite_revoked", email=self.email)

    def send_email(self):
        """Sent by SendTeamInviteEmail (apps/team/tasks.py) once the invite has committed."""
        inviter = self.created_by
        with account_translation(inviter.profile):
            data = dict(inviter=inviter, team=self.team, join_url=self.join_url, expire_date=self.expire_date)
            text = render_to_string("mail/email_team_invite.txt", data)
            html = render_to_string("mail/email_team_invite.xhtml", data)
            subject = gettext("%(username)s invited you to join %(team)s on NewsBlur") % {
                "username": inviter.username,
                "team": self.team.name,
            }
        msg = EmailMultiAlternatives(
            one_line(subject),
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=[self.email],
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        # models.py: the invite id, never the address, which stays in the access controlled invite row.
        logging.user(inviter, "~BB~FM~SBSending team invite %s for team %s" % (self.pk, self.team_id))

    def preview(self):
        """What the join screen shows to whoever holds the token, before they accept."""
        return {
            "team_name": self.team.name,
            "member_count": self.team.members.filter(status=TeamMember.STATUS_ACTIVE).count(),
            "inviter": self.created_by.username if self.created_by else None,
            "role": self.role,
            "kind": self.kind,
        }

    def sent_to_other_email(self, user):
        """Whether this is an email invite sent to an address other than the account's own, for the join screen's
        note. The screen gets only this, never either address."""
        if self.kind != self.KIND_EMAIL or not self.email or not user.email:
            return False
        return self.email.strip().lower() != user.email.strip().lower()

    def relation_of(self, user):
        """Where an account stands with this invite's team, for the join screen, judged as accept judges it: "kind"
        is "this_team" with its "role" when it holds a seat here, "removed" when a manager removed it and only a
        newer email invite brings it back, "owns_team" or "other_team" with its "role", the "team_name" and whether
        that team is active ("team_active") when it holds a seat on another team, and "none" when it can join.
        """
        member = TeamMember.objects.filter(team_id=self.team_id, user=user).first()
        if member and member.status == TeamMember.STATUS_ACTIVE:
            return {"kind": "this_team", "role": member.role}
        if member and not self.returns_removed_member(member):
            return {"kind": "removed"}
        seat = TeamMember.active_membership(user)
        if seat:
            return {
                "kind": "owns_team" if seat.role == TeamMember.ROLE_OWNER else "other_team",
                "role": seat.role,
                "team_name": seat.team.name,
                "team_active": seat.team.status == Team.STATUS_ACTIVE,
            }
        return {"kind": "none"}

    def canonical(self):
        return {
            "id": self.pk,
            "email": self.email,
            "role": self.role,
            "invited_by": self.created_by.username if self.created_by else None,
            "created_date": self.created_date,
            "expire_date": self.expire_date,
        }


class TeamActivity(models.Model):
    PAGE_SIZE = 50

    team = models.ForeignKey(Team, related_name="activities", on_delete=models.CASCADE)
    actor = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=32)
    details = models.JSONField(default=dict, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    def __str__(self):
        return "%s on %s by %s" % (self.action, self.team_id, self.actor_id)

    @classmethod
    def log(cls, team, actor, action, **details):
        # models.py: details can hold an invitee's address, so the log line names only their keys. The row keeps
        # the values, where only the team's managers can read them.
        logging.user(actor, "~FC~SBTeam %s~SN: %s %s" % (team.pk, action, ", ".join(sorted(details))))
        return cls.objects.create(team=team, actor=actor, action=action, details=details)

    def canonical(self):
        return {
            "id": self.pk,
            "action": self.action,
            "actor_id": self.actor_id,
            "actor": self.actor.username if self.actor else None,
            "details": self.details,
            "date": self.created_date,
        }


class TeamFolder(models.Model):
    """A folder the team shares. Team folders are never written into anyone's own folders
    (UserSubscriptionFolders); each member's feed list merges in the ones they may see at read time, as one more top
    level folder (apps/team/folders.py, apps/reader/folders.py). The team's top level folder is the one row without
    a parent. Its title is unused: members see it under the team's name (TeamMember.folder_title). Every write to a
    folder, its sites or its people calls Team.bump_folders_version in the same transaction."""

    MODE_PERSONAL = "personal"
    MODE_RECEIPTS = "receipts"
    MODE_SHARED = "shared"
    MODE_CHOICES = (
        (MODE_PERSONAL, "Personal"),
        (MODE_RECEIPTS, "Read receipts"),
        (MODE_SHARED, "Shared"),
    )
    # models.py: least shared first, so a site in several folders takes the mode that comes last (site_modes in
    # apps/team/folders.py).
    MODE_ORDER = (MODE_PERSONAL, MODE_RECEIPTS, MODE_SHARED)

    AUDIENCE_EVERYONE = "everyone"
    AUDIENCE_CHOSEN = "chosen"
    AUDIENCE_CHOICES = (
        (AUDIENCE_EVERYONE, "Everyone"),
        (AUDIENCE_CHOSEN, "Chosen teammates"),
    )

    TITLE_MAX_LENGTH = 255
    ICON_FIELDS = ("icon_type", "icon_data", "icon_color", "icon_set")

    team = models.ForeignKey(Team, related_name="folders", on_delete=models.CASCADE)
    parent = models.ForeignKey(
        "self", related_name="children", null=True, blank=True, on_delete=models.CASCADE
    )
    title = models.CharField(max_length=TITLE_MAX_LENGTH, blank=True)
    # models.py: a team folder acts as one account unless a manager picks another mode.
    read_mode = models.CharField(max_length=16, choices=MODE_CHOICES, default=MODE_SHARED)
    # models.py: when the folder last stopped being a personal folder, from which Coverage counts its assignees' days
    # without a read (apps/team/coverage.py), since reading in a personal folder is never recorded. None for a folder
    # that was never personal.
    read_mode_since = models.DateTimeField(null=True, blank=True)
    # models.py: who sees the folder. A chosen audience is its TeamFolderMember rows, and a folder is seen only by
    # people who see its parent, so a child can narrow its parent's audience but never widen it. The team's top
    # level folder is everyone's.
    audience = models.CharField(max_length=16, choices=AUDIENCE_CHOICES, default=AUDIENCE_EVERYONE)
    # models.py: the same icon payload as a personal folder's MFolderIcon (apps/reader/models.py).
    icon_type = models.CharField(max_length=20, null=True, blank=True)
    icon_data = models.TextField(null=True, blank=True)
    icon_color = models.CharField(max_length=20, null=True, blank=True)
    icon_set = models.CharField(max_length=30, null=True, blank=True)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team"], condition=Q(parent__isnull=True), name="team_folder_one_root"
            ),
        ]

    def __str__(self):
        return "%s on %s (%s)" % (self.title or "(top level)", self.team_id, self.read_mode)

    @classmethod
    def root_of(cls, team):
        """The team's top level folder, made the first time a team folder or site needs it. Call it under the team
        row lock, as every team folder write takes it. Making it gives the top level folder an id in every member's
        feed list, so it raises folders_version too."""
        root, created = cls.objects.get_or_create(team=team, parent=None)
        if created:
            Team.bump_folders_version(team.pk)
        return root

    @staticmethod
    def icon_json(icon_type, icon_data, icon_color, icon_set):
        """A folder's ICON_FIELDS in MFolderIcon.to_json's shape, or None when it has no icon."""
        if not icon_type or icon_type == "none":
            return None
        return {
            "icon_type": icon_type,
            "icon_data": icon_data,
            "icon_color": icon_color,
            "icon_set": icon_set or "lucide",
        }


class TeamFeed(models.Model):
    """A site in a team folder. The site can be in several team folders, and in a member's own folders too."""

    # models.py: the team as well as the folder, for every site of a team in one indexed query.
    team = models.ForeignKey(Team, related_name="team_feeds", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(TeamFolder, related_name="feeds", on_delete=models.CASCADE)
    feed = models.ForeignKey("rss_feeds.Feed", related_name="team_feeds", on_delete=models.CASCADE)
    added_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = ("team_folder", "feed")
        indexes = [models.Index(fields=["team", "feed"])]

    def __str__(self):
        return "%s in %s" % (self.feed_id, self.team_folder_id)

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id, team_id=None):
        """merge_feeds (apps/rss_feeds/models.py) folds a duplicate feed into its original and then deletes it, which
        would take the team's site with it. Each team's site moves to the original instead, once per folder: a
        folder that already holds the original keeps that entry alone. Who muted the team's site stays named on the
        original (TeamSiteMute), and a site a lapse set aside stays set aside on it (TeamParkedSite), unless the team
        keeps such a record for the original already. The team's owner's
        subscription moves with the other subscriptions (UserSubscription.switch_feed). Each team is changed under
        its row lock, as every team folder write is, and its members' cached folders retired. With team_id only that
        team's site moves, as an exception fix that leaves its feed for another moves it
        (apps/team/site_settings.py switch_team_site). Once each team's change commits, the feed its site follows now
        is indexed for the searches of the teammates who see it if nobody has indexed it (apps/team/search_indexing.py).
        A team's notification rule on the site moves to the original too (TeamNotificationRule.switch_feed), a rule
        on a site no team folder holds as well.
        """
        # models.py: this module loads no other app's modules, so that apps/profile/models.py and the rest can import it.
        from apps.reader.models import UserSubscription
        from apps.rss_feeds.models import renew_merge_feeds_locks
        from apps.team.read_rows import end_read_rows, settle_read_rows_on_commit
        from apps.team.search_indexing import index_search_on_commit

        # models.py: the loop below names each team team_id, so the one an exception fix asks for is kept here.
        only_team_id = team_id
        team_feeds = cls.objects.filter(feed_id=duplicate_feed_id)
        if team_id is not None:
            team_feeds = team_feeds.filter(team_id=team_id)
        team_ids = set(team_feeds.values_list("team_id", flat=True))
        for team_id in team_ids:
            renew_merge_feeds_locks()
            with transaction.atomic():
                team = Team.objects.select_for_update().filter(pk=team_id).first()
                for team_feed in cls.objects.filter(team_id=team_id, feed_id=duplicate_feed_id):
                    if cls.objects.filter(
                        team_folder_id=team_feed.team_folder_id, feed_id=original_feed_id
                    ).exists():
                        team_feed.delete()
                    else:
                        team_feed.feed_id = original_feed_id
                        team_feed.save(update_fields=["feed"])
                for records in (
                    TeamSiteMute.objects.filter(team_id=team_id),
                    TeamParkedSite.objects.filter(team_id=team_id),
                ):
                    if records.filter(feed_id=original_feed_id).exists():
                        records.filter(feed_id=duplicate_feed_id).delete()
                    else:
                        records.filter(feed_id=duplicate_feed_id).update(feed_id=original_feed_id)
                # models.py: a teammate's own read state of the site follows it where a merge moved their subscription
                # onto the original (UserSubscription.switch_feed), and any other ends with the feed it was kept for;
                # the original's own read states start once the change commits (apps/team/read_rows.py).
                for record in TeamReadRow.objects.filter(team_id=team_id, feed_id=duplicate_feed_id):
                    if (
                        UserSubscription.objects.filter(
                            user_id=record.user_id, feed_id=original_feed_id
                        ).exists()
                        and not TeamReadRow.objects.filter(
                            user_id=record.user_id, feed_id=original_feed_id
                        ).exists()
                    ):
                        TeamReadRow.objects.filter(pk=record.pk).update(feed_id=original_feed_id)
                if team:
                    end_read_rows(team, feed_ids=[duplicate_feed_id], keep_shared=False)
                    settle_read_rows_on_commit(team)
                Team.bump_folders_version(team_id)
                index_search_on_commit(team_id)
        if team_ids:
            logging.info(
                " ---> Switched the team sites of %s teams from feed %s to %s"
                % (len(team_ids), duplicate_feed_id, original_feed_id)
            )
        TeamNotificationRule.switch_feed(original_feed_id, duplicate_feed_id, team_id=only_team_id)
        return len(team_ids)


class TeamFolderMember(models.Model):
    """A teammate a team folder is shared with (audience) or assigned to (assigned). Rows of someone who has left are
    kept, so rejoining brings them back, and every read leaves out people without an active seat."""

    KIND_AUDIENCE = "audience"
    KIND_ASSIGNED = "assigned"
    KIND_CHOICES = (
        (KIND_AUDIENCE, "Audience"),
        (KIND_ASSIGNED, "Assigned"),
    )

    team_folder = models.ForeignKey(TeamFolder, related_name="people", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    granted_by_group_id = models.IntegerField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = ("team_folder", "user", "kind")

    def __str__(self):
        return "%s %s on %s" % (self.user_id, self.kind, self.team_folder_id)


class TeamFolderDay(models.Model):
    """How one day's stories of a team folder waited for their first read, a day in the owner's time zone, counted
    once two days later and never changed after (apps/team/folder_days.py). own is the folder's own sites, tree the
    folder and every folder inside it, each site once, so someone who doesn't get a folder inside it reads own. Each is
    {"in", "read", "within", "seconds", "first", "reads", "escalations", "handoffs"}, and in a read receipts folder
    also each reader's own "reader_within" and "reader_seconds". A row is written only for a folder that had a story
    come in that day, and kept for folder_days.KEEP_DAYS."""

    team = models.ForeignKey(Team, related_name="folder_days", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(TeamFolder, related_name="days", on_delete=models.CASCADE)
    day = models.DateField()
    own = models.JSONField(default=dict)
    tree = models.JSONField(default=dict)

    class Meta:
        unique_together = ("team_folder", "day")
        indexes = [models.Index(fields=["team", "day"], name="team_folder_day_team_day")]

    def __str__(self):
        return "%s on %s" % (self.team_folder_id, self.day)


# models.py: the names of NotificationFrequency (apps/notifications/models.py), which this module can't import, as a
# person's own setting gives them (MUserFeedNotification.settings_by_feed), immediately first. Past immediately, the
# first story of a window is sent at once and the rest in one summary when it ends (apps/notifications/frequency.py).
NOTIFICATION_FREQUENCIES = ("immediately", "min_15", "hour_1", "hour_6", "hour_12", "hour_24")


class TeamNotificationRule(models.Model):
    """A team's notification rule, on one team folder or on one team site, at most one on each. Who it reaches is read
    from the team's folders whenever they change (apps/team/notify_rules.py team_rule_map): a folder's rule covers the
    folders inside it unless one of them has its own, the nearest rule of each chain wins and Off quiets the ones above
    it, a site's rule replaces its folders', and each person is reached only for the folders they see. Anyone who sees
    the place may make, change and remove it, a required one too. Every write to a rule or its people calls
    apps/team/notify_rules.py rules_changed in the same transaction."""

    TRIGGER_OFF = "off"
    TRIGGER_EVERY = "every"
    TRIGGER_FOCUS = "focus"
    TRIGGER_CHOICES = (
        (TRIGGER_OFF, "Off"),
        (TRIGGER_EVERY, "Every new story"),
        (TRIGGER_FOCUS, "Only Focus stories"),
    )

    AUDIENCE_EVERYONE = "everyone"
    AUDIENCE_ASSIGNED = "assigned"
    AUDIENCE_CHOSEN = "chosen"
    AUDIENCE_ON_DUTY = "on_duty"
    AUDIENCE_CHOICES = (
        (AUDIENCE_EVERYONE, "Everyone who gets it"),
        (AUDIENCE_ASSIGNED, "Assigned teammates"),
        (AUDIENCE_CHOSEN, "Chosen teammates"),
        (AUDIENCE_ON_DUTY, "Whoever is on duty"),
    )

    ESCALATE_MINUTES_CHOICES = (5, 15, 30, 60)
    ESCALATE_MINUTES_DEFAULT = 15
    ESCALATE_TO_MANAGERS = "managers"

    FREQUENCY_IMMEDIATELY = NOTIFICATION_FREQUENCIES[0]
    FREQUENCIES = NOTIFICATION_FREQUENCIES

    team = models.ForeignKey(Team, related_name="notification_rules", on_delete=models.CASCADE)
    # models.py: exactly one of team_folder and feed. A site's rule goes once no team folder holds the site
    # (apps/team/sites.py remove_site_rules), and a folder's goes with the folder.
    team_folder = models.ForeignKey(
        TeamFolder, related_name="notification_rules", null=True, blank=True, on_delete=models.CASCADE
    )
    feed = models.ForeignKey(
        "rss_feeds.Feed", related_name="+", null=True, blank=True, on_delete=models.CASCADE
    )
    trigger = models.CharField(max_length=16, choices=TRIGGER_CHOICES)
    audience = models.CharField(max_length=16, choices=AUDIENCE_CHOICES, default=AUDIENCE_EVERYONE)
    # models.py: phone is every NewsBlur app a teammate has: iPhone, iPad, Mac and Android. Browser is Web Push and
    # open tabs.
    phone = models.BooleanField(default=False)
    browser = models.BooleanField(default=False)
    email = models.BooleanField(default=False)
    # models.py: a required rule can't be turned off by the teammates it reaches (TeamNotificationChoice). Who last
    # made it required and when, empty while it is optional.
    required = models.BooleanField(default=False)
    required_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    required_date = models.DateTimeField(null=True, blank=True)
    frequency = models.CharField(
        max_length=16,
        choices=tuple((name, name) for name in FREQUENCIES),
        default=FREQUENCY_IMMEDIATELY,
    )
    # models.py: if set (5, 15, 30 or 60 minutes), an unread immediately-sent story escalates once to managers who see
    # the folder (apps/team/escalation.py; rests on personal folders per Q4).
    escalate_minutes = models.PositiveSmallIntegerField(null=True, blank=True)
    escalate_to = models.CharField(max_length=16, null=True, blank=True)
    # models.py: Step 19 active-hours schedule for a rule (e.g. Mon-Fri 09:00-17:00). Stories outside active hours are
    # held via frequency.py until the window next opens. All None means always active.
    active_days = models.SmallIntegerField(null=True, blank=True)
    active_start_minute = models.SmallIntegerField(null=True, blank=True)
    active_end_minute = models.SmallIntegerField(null=True, blank=True)
    active_timezone = models.CharField(max_length=64, null=True, blank=True)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team", "team_folder"],
                condition=Q(team_folder__isnull=False),
                name="team_notification_rule_one_per_folder",
            ),
            models.UniqueConstraint(
                fields=["team", "feed"],
                condition=Q(feed__isnull=False),
                name="team_notification_rule_one_per_site",
            ),
            models.CheckConstraint(
                check=Q(team_folder__isnull=False, feed__isnull=True)
                | Q(team_folder__isnull=True, feed__isnull=False),
                name="team_notification_rule_one_place",
            ),
            models.CheckConstraint(
                check=Q(frequency__in=NOTIFICATION_FREQUENCIES),
                name="team_notification_rule_frequency",
            ),
        ]

    def __str__(self):
        place = "folder %s" % self.team_folder_id if self.team_folder_id else "site %s" % self.feed_id
        return "%s on %s of team %s" % (self.trigger, place, self.team_id)

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id, team_id=None):
        """A feed merge, or an exception fix that leaves a team's site for another feed (TeamFeed.switch_feed), moves
        each team's rule on the duplicate to the original. A team with a rule on the original already keeps that one,
        and the duplicate's goes with its choices. Each team is changed under its row lock, as every rule write is.
        With team_id only that team's rule moves."""
        # models.py: apps/team/notify_rules.py imports this module.
        from apps.rss_feeds.models import renew_merge_feeds_locks
        from apps.team.notify_rules import rules_changed

        rules = cls.objects.filter(feed_id=duplicate_feed_id)
        if team_id is not None:
            rules = rules.filter(team_id=team_id)
        team_ids = sorted(set(rules.values_list("team_id", flat=True)))
        for rule_team_id in team_ids:
            renew_merge_feeds_locks()
            with transaction.atomic():
                Team.objects.select_for_update().filter(pk=rule_team_id).first()
                duplicate_rules = cls.objects.filter(team_id=rule_team_id, feed_id=duplicate_feed_id)
                if cls.objects.filter(team_id=rule_team_id, feed_id=original_feed_id).exists():
                    duplicate_rules.delete()
                else:
                    duplicate_rules.update(feed_id=original_feed_id)
                rules_changed(rule_team_id)
        if team_ids:
            logging.info(
                " ---> Switched the notification rules of %s teams from feed %s to %s"
                % (len(team_ids), duplicate_feed_id, original_feed_id)
            )
        return len(team_ids)


class TeamNotificationRulePerson(models.Model):
    """A teammate a rule with the chosen audience reaches. Rows of someone who has left are kept, as TeamFolderMember's
    are, and the rule map keeps to the seats held now and to the people who see the rule's place."""

    rule = models.ForeignKey(TeamNotificationRule, related_name="people", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = ("rule", "user")

    def __str__(self):
        return "%s on rule %s" % (self.user_id, self.rule_id)


class TeamNotificationChoice(models.Model):
    """One teammate's choice on one rule: the whole rule off for them, or some of the channels it names dropped. It
    counts only while the rule is optional, and is kept while the rule is required so it counts again if the rule goes
    back to optional. A choice with nothing off is deleted rather than kept. Every change calls
    Team.bump_notifications_version in the same transaction."""

    rule = models.ForeignKey(TeamNotificationRule, related_name="choices", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    off = models.BooleanField(default=False)
    phone_off = models.BooleanField(default=False)
    browser_off = models.BooleanField(default=False)
    email_off = models.BooleanField(default=False)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("rule", "user")

    def __str__(self):
        return "%s on rule %s" % (self.user_id, self.rule_id)


class TeamNoticeChoice(models.Model):
    """One teammate's delivery choices for team notices (mentions, sent/assigned stories, must reads;
    apps/team/notices.py) and for schedule/alert notices (covering, rotation turn, handoff note, escalation, unread
    folder; Q14). Phone, browser and email are all on by default when no row exists or when the schedule columns are
    null."""

    team = models.ForeignKey(Team, related_name="notice_choices", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    phone = models.BooleanField(default=True)
    browser = models.BooleanField(default=True)
    email = models.BooleanField(default=True)
    schedule_phone = models.BooleanField(null=True, blank=True)
    schedule_browser = models.BooleanField(null=True, blank=True)
    schedule_email = models.BooleanField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("team", "user")

    def __str__(self):
        return "%s notices on team %s" % (self.user_id, self.team_id)


class TeamSchedule(models.Model):
    """A team folder's on-duty schedule (apps/team/schedules.py): either a weekly/dated timetable of shifts
    (KIND_TIMETABLE) or a rotation among assigned teammates (KIND_ROTATION). A folder without a schedule of its own
    inherits the nearest ancestor's schedule."""

    KIND_TIMETABLE = "timetable"
    KIND_ROTATION = "rotation"
    KIND_CHOICES = (
        (KIND_TIMETABLE, "Timetable"),
        (KIND_ROTATION, "Rotation"),
    )

    TURN_DAYS_MIN = 1
    TURN_DAYS_MAX = 30
    TURN_DAYS_DEFAULT = 7
    PER_TURN_MIN = 1
    PER_TURN_MAX = 4
    MAX_SHIFTS = 200

    team = models.ForeignKey(Team, related_name="schedules", on_delete=models.CASCADE)
    team_folder = models.OneToOneField(TeamFolder, related_name="schedule", on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    timezone = models.CharField(max_length=64, default="UTC")
    turn_days = models.PositiveSmallIntegerField(null=True, blank=True)
    turn_minute = models.PositiveSmallIntegerField(null=True, blank=True)
    turn_anchor = models.DateField(null=True, blank=True)
    turn_order = models.JSONField(default=list, blank=True)
    per_turn = models.PositiveSmallIntegerField(default=1)
    # models.py: index of the last rotation turn announced by the beat task, so turns are announced once.
    turn_announced = models.IntegerField(null=True, blank=True)
    # models.py: one-off early handoff ("Hand it on") override until the next regular rotation boundary, so handing
    # a turn on early never shifts the regular change day/time.
    turn_override_user = models.ForeignKey(
        User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    turn_override_until = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "%s schedule on folder %s of team %s" % (self.kind, self.team_folder_id, self.team_id)


class TeamShift(models.Model):
    """One shift inside a timetable TeamSchedule (apps/team/schedules.py). Either a weekly repeating shift (date is
    None, days is a bitmask with bit 0 = Monday .. bit 6 = Sunday) or a date-specific override shift (date set,
    days = 0; Q2: dated shifts replace that calendar date's weekly shifts). end_minute <= start_minute wraps past
    midnight into the following day."""

    schedule = models.ForeignKey(TeamSchedule, related_name="shifts", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    days = models.PositiveSmallIntegerField(default=0)
    date = models.DateField(null=True, blank=True)
    start_minute = models.PositiveSmallIntegerField()
    end_minute = models.PositiveSmallIntegerField()

    class Meta:
        indexes = [models.Index(fields=["schedule", "date"], name="team_shift_schedule_date")]

    def __str__(self):
        return "Shift %s on schedule %s (%s-%s)" % (
            self.user_id,
            self.schedule_id,
            self.start_minute,
            self.end_minute,
        )


class TeamTimeOff(models.Model):
    """A teammate's Time off (apps/team/time_off.py): starts..ends (both inclusive in the person's timezone, ends
    None for until ended), with optional per-folder covers {str(folder_id): cover_user_id_or_None}. While active
    (started_date set and ended_date None), all team notification rules and team notices pause for the teammate (Q8)
    and their covers stand in on covered folders."""

    team = models.ForeignKey(Team, related_name="time_off", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="team_time_off", on_delete=models.CASCADE)
    starts = models.DateField()
    ends = models.DateField(null=True, blank=True)
    covers = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    started_date = models.DateTimeField(null=True, blank=True)
    ended_date = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["team", "ended_date"], name="team_time_off_team_ended"),
            models.Index(fields=["starts"], name="team_time_off_starts"),
            models.Index(fields=["ends"], name="team_time_off_ends"),
        ]

    def __str__(self):
        return "Time off for %s on team %s (%s..%s)" % (self.user_id, self.team_id, self.starts, self.ends)


class TeamHandoffNote(models.Model):
    """A handoff note left on a team folder at the end of a shift (apps/team/handoffs.py). Notifies for_user_ids
    immediately and stays pinned at the top of the folder until their shift ends (for_date) and visible for 24h (Q10).
    """

    MAX_LENGTH = 2000
    KEEP_DAYS = 90
    KEEP_PER_FOLDER = 200

    team = models.ForeignKey(Team, related_name="handoff_notes", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(TeamFolder, related_name="handoff_notes", on_delete=models.CASCADE)
    author = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    text = models.TextField()
    for_user_ids = models.JSONField(default=list, blank=True)
    # models.py: UTC naive datetime when the incoming person's shift ends (for pinning in the folder banner).
    for_date = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [models.Index(fields=["team_folder", "created_date"], name="team_handoff_folder_created")]

    def __str__(self):
        return "Handoff note %s on folder %s" % (self.pk, self.team_folder_id)


class TeamFolderAlert(models.Model):
    """Tracks one alerted stale-unread episode of a team folder (apps/team/unread_alerts.py): user is None for a
    shared folder episode, or the stale assignee for a read-receipts folder episode. Deleted once the folder/assignee
    is no longer stale so a future episode alerts again."""

    team_folder = models.ForeignKey(TeamFolder, related_name="unread_alerts", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.CASCADE)
    alerted_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team_folder", "user"],
                condition=Q(user__isnull=False),
                name="team_folder_alert_one_per_user",
            ),
            models.UniqueConstraint(
                fields=["team_folder"],
                condition=Q(user__isnull=True),
                name="team_folder_alert_one_shared",
            ),
        ]

    def __str__(self):
        return "Unread alert on folder %s (user %s)" % (self.team_folder_id, self.user_id)


class TeamNotificationTest(models.Model):
    """A test notification someone on the team sent, to everyone or to the teammates in recipient_ids, kept for the
    limits on how many tests a team and a person may send."""

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    sender = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    everyone = models.BooleanField(default=False)
    recipient_ids = models.JSONField(default=list, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [
            models.Index(fields=["team", "created_date"], name="team_notification_test_team"),
            models.Index(fields=["sender", "created_date"], name="team_notification_test_sender"),
        ]

    def __str__(self):
        return "Test by %s on team %s" % (self.sender_id, self.team_id)


class TeamChannel(models.Model):
    """A place outside NewsBlur a team's rules post stories to: a webhook, an https address the team gave, or a Slack
    channel (apps/team/channel_edits.py). Anyone holding a seat on the team connects, changes, tests and removes one;
    who did it is kept here and in the team's Activity. The address and a webhook's signing secret are sealed with
    TEAM_CHANNEL_KEYS (apps/team/channel_secrets.py), never stored, logged or answered in the clear; address_hint is
    all of the address anyone is shown.

    A channel is active or paused. Posting pauses it (apps/team/channel_posts.py) when the address answers that it is
    gone, or when every post to it has failed for PAUSE_AFTER, and "Try again" makes it active again. failures and
    failing_since count the failed story posts since the last accepted one; last_post is the outcome of the last post
    of any kind, a test included."""

    KIND_SLACK = "slack"
    KIND_WEBHOOK = "webhook"
    KIND_DISCORD = "discord"
    KIND_TELEGRAM = "telegram"
    KIND_GOOGLE_CHAT = "google_chat"
    KIND_PAGERDUTY = "pagerduty"
    KIND_OPSGENIE = "opsgenie"
    KIND_EMAIL_LIST = "email_list"
    KIND_MS_TEAMS = "ms_teams"
    KIND_CHOICES = (
        (KIND_SLACK, "Slack"),
        (KIND_WEBHOOK, "Webhook"),
        (KIND_DISCORD, "Discord"),
        (KIND_TELEGRAM, "Telegram"),
        (KIND_GOOGLE_CHAT, "Google Chat"),
        (KIND_PAGERDUTY, "PagerDuty"),
        (KIND_OPSGENIE, "Opsgenie"),
        (KIND_EMAIL_LIST, "Email list"),
        (KIND_MS_TEAMS, "Microsoft Teams"),
    )
    CRITICAL_KINDS = (KIND_PAGERDUTY, KIND_OPSGENIE)

    STATUS_ACTIVE = "active"
    STATUS_PAUSED = "paused"
    STATUS_CHOICES = ((STATUS_ACTIVE, "Active"), (STATUS_PAUSED, "Paused"))

    PAUSED_GONE = "gone"
    PAUSED_FAILING = "failing"

    team = models.ForeignKey(Team, related_name="channels", on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    name = models.CharField(max_length=80)
    # models.py: Fernet tokens (apps/team/channel_secrets.py seal), empty where the kind has none.
    address = models.TextField(blank=True, default="")
    address_hint = models.CharField(max_length=300, blank=True, default="")
    secret = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    paused_reason = models.CharField(max_length=16, blank=True, default="")
    paused_date = models.DateTimeField(null=True, blank=True)
    failures = models.PositiveIntegerField(default=0)
    failing_since = models.DateTimeField(null=True, blank=True)
    last_post = models.JSONField(null=True, blank=True)
    last_accepted_date = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    # models.py: a Slack channel's workspace, Slack's id for the channel (C... or G...) and whether it is private
    # (apps/team/slack_edits.py pick_channel); null for a webhook. A Slack channel's address and secret are empty,
    # since its workspace holds the token.
    workspace = models.ForeignKey(
        "TeamSlackWorkspace", related_name="channels", null=True, blank=True, on_delete=models.CASCADE
    )
    slack_channel_id = models.CharField(max_length=32, null=True, blank=True)
    is_private = models.BooleanField(null=True, blank=True)
    # models.py: Step 19 provider-specific non-secret metadata (e.g. Telegram chat_id, Opsgenie region,
    # PagerDuty severity, email_list unsubscribe state) and verified_date for email_list confirmation.
    extra_config = models.JSONField(null=True, blank=True)
    verified_date = models.DateTimeField(null=True, blank=True)

    @property
    def is_critical(self):
        return self.kind in self.CRITICAL_KINDS

    def __str__(self):
        return "%s channel %s of team %s" % (self.kind, self.pk, self.team_id)


class TeamKeywordAlert(models.Model):
    """Step 19: Team-wide (or folder-scoped) keyword and spike alert rule (apps/team/keyword_alerts.py)."""

    MATCH_FIELDS = ("title", "text", "tags", "author")
    AUDIENCE_NONE = "none"
    AUDIENCE_CHOICES = TeamNotificationRule.AUDIENCE_CHOICES + ((AUDIENCE_NONE, "Channels only"),)

    team = models.ForeignKey(Team, related_name="keyword_alerts", on_delete=models.CASCADE)
    name = models.CharField(max_length=120)
    query = models.CharField(max_length=300)
    is_regex = models.BooleanField(default=False)
    match_fields = models.JSONField(default=list)
    team_folder = models.ForeignKey(
        TeamFolder, related_name="keyword_alerts", null=True, blank=True, on_delete=models.SET_NULL
    )
    enabled = models.BooleanField(default=True)
    # models.py: when spike_count >= 2, alerts only once spike_count matching stories arrive within
    # spike_window_minutes (with spike_cooldown_minutes between spike alerts). None = alert on every match.
    spike_count = models.PositiveSmallIntegerField(null=True, blank=True)
    spike_window_minutes = models.PositiveSmallIntegerField(null=True, blank=True)
    spike_cooldown_minutes = models.PositiveSmallIntegerField(default=60)
    audience = models.CharField(
        max_length=16, choices=AUDIENCE_CHOICES, default=TeamNotificationRule.AUDIENCE_EVERYONE
    )
    user_ids = models.JSONField(default=list)
    phone = models.BooleanField(default=True)
    browser = models.BooleanField(default=True)
    email = models.BooleanField(default=False)
    channel_ids = models.JSONField(default=list)
    active_days = models.SmallIntegerField(null=True, blank=True)
    active_start_minute = models.SmallIntegerField(null=True, blank=True)
    active_end_minute = models.SmallIntegerField(null=True, blank=True)
    active_timezone = models.CharField(max_length=64, null=True, blank=True)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)
    last_triggered_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["team", "enabled"])]

    def __str__(self):
        return "Keyword alert %s (%s) of team %s" % (self.pk, self.name, self.team_id)


class TeamChannelDelivery(models.Model):
    """Step 19: Persisted delivery log per channel (last 50 kept, 14 day retention) with replay payload
    (apps/team/channel_providers.py). Never stores webhook URLs, tokens, or signing secrets."""

    channel = models.ForeignKey(TeamChannel, related_name="deliveries", on_delete=models.CASCADE)
    team = models.ForeignKey(Team, related_name="channel_deliveries", on_delete=models.CASCADE)
    delivery_id = models.CharField(max_length=64, db_index=True)
    event = models.CharField(max_length=24, default="story")
    outcome = models.CharField(max_length=32)
    http_status = models.SmallIntegerField(null=True, blank=True)
    attempt = models.PositiveSmallIntegerField(default=1)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    story_hash = models.CharField(max_length=64, blank=True, default="")
    rule_id = models.IntegerField(null=True, blank=True)
    summary = models.CharField(max_length=240, blank=True, default="")
    payload_json = models.TextField(blank=True, default="")
    created_date = models.DateTimeField(default=datetime.datetime.now, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["channel", "-created_date"])]

    def __str__(self):
        return "Delivery %s on channel %s (%s)" % (self.delivery_id, self.channel_id, self.outcome)


class TeamBrokenFeedAlert(models.Model):
    """Step 19: Tracks active broken/silent feed outages per team so each outage alerts once until recovery
    (apps/team/broken_feeds.py)."""

    REASON_EXCEPTION = "exception"
    REASON_SILENT = "silent"
    REASON_CHOICES = ((REASON_EXCEPTION, "Exception"), (REASON_SILENT, "Silent"))

    team = models.ForeignKey(Team, related_name="broken_feed_alerts_log", on_delete=models.CASCADE)
    feed_id = models.IntegerField(db_index=True)
    reason = models.CharField(max_length=24, choices=REASON_CHOICES)
    alerted_date = models.DateTimeField(default=datetime.datetime.now)
    resolved_date = models.DateTimeField(null=True, blank=True)
    details = models.JSONField(default=dict)

    class Meta:
        indexes = [models.Index(fields=["team", "feed_id", "resolved_date"])]

    def __str__(self):
        return "Broken feed %s (%s) of team %s" % (self.feed_id, self.reason, self.team_id)


class TeamDigest(models.Model):
    """Step 20: Scheduled email digest of a team folder (or all team folders) sent to external recipients or teammates
    (apps/team/digests.py)."""

    LAYOUT_MAGAZINE = "magazine"
    LAYOUT_COMPACT = "compact"
    LAYOUT_EXECUTIVE = "executive"
    LAYOUT_CHOICES = (
        (LAYOUT_MAGAZINE, "Magazine"),
        (LAYOUT_COMPACT, "Compact"),
        (LAYOUT_EXECUTIVE, "Executive"),
    )

    CADENCE_DAILY = "daily"
    CADENCE_WEEKDAYS = "weekdays"
    CADENCE_WEEKLY = "weekly"
    CADENCE_CHOICES = (
        (CADENCE_DAILY, "Daily"),
        (CADENCE_WEEKDAYS, "Weekdays"),
        (CADENCE_WEEKLY, "Weekly"),
    )

    team = models.ForeignKey(Team, related_name="digests", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(
        TeamFolder, related_name="digests", null=True, blank=True, on_delete=models.SET_NULL
    )
    name = models.CharField(max_length=120)
    layout = models.CharField(max_length=24, choices=LAYOUT_CHOICES, default=LAYOUT_MAGAZINE)
    cadence = models.CharField(max_length=24, choices=CADENCE_CHOICES, default=CADENCE_WEEKLY)
    # models.py: 0=Mon..6=Sun (used when cadence == weekly).
    send_day = models.SmallIntegerField(default=0)
    send_hour = models.SmallIntegerField(default=8)
    timezone = models.CharField(max_length=64, default="UTC")
    max_stories = models.SmallIntegerField(default=20)
    intro_note = models.TextField(blank=True, default="")
    include_ai_summary = models.BooleanField(default=False)
    track_opens_clicks = models.BooleanField(default=True)
    enabled = models.BooleanField(default=True)
    last_sent_date = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["team", "enabled"], name="team_digest_team_en")]

    def __str__(self):
        return "Digest %s of team %s (%s)" % (self.name, self.team_id, self.cadence)


class TeamDigestRecipient(models.Model):
    """Step 20: External or internal recipient of a TeamDigest (apps/team/digests.py)."""

    digest = models.ForeignKey(TeamDigest, related_name="recipients", on_delete=models.CASCADE)
    email = models.EmailField(max_length=254)
    name = models.CharField(max_length=120, blank=True, default="")
    unsubscribed = models.BooleanField(default=False)
    unsubscribed_date = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = (("digest", "email"),)
        indexes = [models.Index(fields=["digest", "unsubscribed"], name="team_digest_rcpt_unsub")]

    def __str__(self):
        return "Digest %s recipient %s" % (self.digest_id, self.email)


class TeamDigestSend(models.Model):
    """Step 20: One sent issue of a TeamDigest for stats & history (apps/team/digests.py)."""

    digest = models.ForeignKey(TeamDigest, related_name="sends", on_delete=models.CASCADE)
    team = models.ForeignKey(Team, related_name="digest_sends", on_delete=models.CASCADE)
    subject = models.CharField(max_length=200)
    story_count = models.IntegerField(default=0)
    recipient_count = models.IntegerField(default=0)
    sent_date = models.DateTimeField(default=datetime.datetime.now)
    ai_summary = models.TextField(blank=True, default="")
    story_hashes = models.JSONField(default=list)

    class Meta:
        indexes = [models.Index(fields=["digest", "-sent_date"], name="team_digest_send_dt")]

    def __str__(self):
        return "Digest send %s (%s stories to %s)" % (self.digest_id, self.story_count, self.recipient_count)


class TeamDigestEvent(models.Model):
    """Step 20: Per-recipient open and click events for a TeamDigestSend (apps/team/digests.py)."""

    KIND_OPEN = "open"
    KIND_CLICK = "click"
    KIND_CHOICES = ((KIND_OPEN, "Open"), (KIND_CLICK, "Click"))

    send = models.ForeignKey(TeamDigestSend, related_name="events", on_delete=models.CASCADE)
    recipient = models.ForeignKey(TeamDigestRecipient, related_name="events", on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    story_hash = models.CharField(max_length=64, blank=True, default="")
    target_url = models.TextField(blank=True, default="")
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [
            models.Index(fields=["send", "kind"], name="team_digest_evt_send"),
            models.Index(fields=["recipient", "kind"], name="team_digest_evt_rcpt"),
        ]

    def __str__(self):
        return "Digest event %s for send %s recipient %s" % (self.kind, self.send_id, self.recipient_id)


class TeamBriefing(models.Model):
    """Step 20: Shared AI-written daily team briefing across chosen (or all) team folders
    (apps/team/team_briefing.py)."""

    team = models.ForeignKey(Team, related_name="briefings", on_delete=models.CASCADE)
    briefing_date = models.DateField(db_index=True)
    title = models.CharField(max_length=200)
    summary_html = models.TextField(blank=True, default="")
    sections = models.JSONField(default=list)
    story_count = models.IntegerField(default=0)
    folder_ids = models.JSONField(default=list)
    model = models.CharField(max_length=64, blank=True, default="")
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = (("team", "briefing_date"),)
        indexes = [models.Index(fields=["team", "-briefing_date"], name="team_briefing_team_dt")]

    def __str__(self):
        return "Team briefing %s for team %s" % (self.briefing_date, self.team_id)


class TeamFolderPublish(models.Model):
    """Step 20: Independent publishing controls for one team folder: Public read-only page, RSS/JSON output feeds,
    and Embeddable intranet widget (apps/team/publishing.py). Public surfaces expose only story metadata, never team
    comments, notes, read status, or teammate names."""

    THEME_AUTO = "auto"
    THEME_LIGHT = "light"
    THEME_DARK = "dark"
    THEME_CHOICES = (
        (THEME_AUTO, "Auto"),
        (THEME_LIGHT, "Light"),
        (THEME_DARK, "Dark"),
    )

    team = models.ForeignKey(Team, related_name="published_folders", on_delete=models.CASCADE)
    team_folder = models.OneToOneField(TeamFolder, related_name="publish", on_delete=models.CASCADE)
    public_page_enabled = models.BooleanField(default=False)
    public_page_token = models.CharField(max_length=64, unique=True, null=True, blank=True)
    public_page_slug = models.CharField(max_length=80, blank=True, default="")
    public_page_title = models.CharField(max_length=120, blank=True, default="")
    public_page_description = models.TextField(blank=True, default="")
    feed_enabled = models.BooleanField(default=False)
    feed_token = models.CharField(max_length=64, unique=True, null=True, blank=True)
    widget_enabled = models.BooleanField(default=False)
    widget_token = models.CharField(max_length=64, unique=True, null=True, blank=True)
    widget_theme = models.CharField(max_length=16, choices=THEME_CHOICES, default=THEME_AUTO)
    widget_max_stories = models.SmallIntegerField(default=10)
    widget_show_summaries = models.BooleanField(default=True)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_date = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "Publish settings for folder %s of team %s" % (self.team_folder_id, self.team_id)


class TeamLibraryEntry(models.Model):
    """Step 21: Explicitly submitted site in a team's shared library (apps/team/library.py).
    The library combines feeds in team folders plus TeamLibraryEntry rows; private personal feeds never appear.
    """

    team = models.ForeignKey(Team, related_name="library_entries", on_delete=models.CASCADE)
    feed = models.ForeignKey(
        "rss_feeds.Feed", related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    feed_address = models.CharField(max_length=764)
    title = models.CharField(max_length=200, blank=True, default="")
    description = models.TextField(blank=True, default="")
    category = models.CharField(max_length=80, blank=True, default="")
    source_kind = models.CharField(max_length=24, blank=True, default="rss")
    submitted_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = (("team", "feed_address"),)
        indexes = [models.Index(fields=["team", "category"], name="team_lib_team_cat")]

    def __str__(self):
        return "Library site %s for team %s" % (self.title or self.feed_address, self.team_id)


class TeamSiteSuggestion(models.Model):
    """Step 21: Lightweight site suggestion queue under the flat-team principle (apps/team/library.py).
    Any active teammate can drop a site in Suggestions or approve/dismiss any pending suggestion."""

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_DISMISSED = "dismissed"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_DISMISSED, "Dismissed"),
    )

    team = models.ForeignKey(Team, related_name="site_suggestions", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(
        TeamFolder, related_name="site_suggestions", null=True, blank=True, on_delete=models.SET_NULL
    )
    url = models.CharField(max_length=764)
    title = models.CharField(max_length=200, blank=True, default="")
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    suggested_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    resolved_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    resolved_date = models.DateTimeField(null=True, blank=True)
    feed = models.ForeignKey(
        "rss_feeds.Feed", related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [models.Index(fields=["team", "status"], name="team_sugg_team_st")]

    def __str__(self):
        return "Suggestion %s (%s) for team %s" % (self.url, self.status, self.team_id)


class TeamNewsletterAddress(models.Model):
    """Step 21: Team-wide default (team_folder=None) and per-folder newsletter email addresses
    (apps/team/newsletters.py), with rotatable unguessable tokens."""

    team = models.ForeignKey(Team, related_name="newsletter_addresses", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(
        TeamFolder, related_name="newsletter_addresses", null=True, blank=True, on_delete=models.CASCADE
    )
    default_folder = models.ForeignKey(
        TeamFolder, related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    token = models.CharField(max_length=48, unique=True)
    label = models.CharField(max_length=120, blank=True, default="")
    enabled = models.BooleanField(default=True)
    received_count = models.IntegerField(default=0)
    last_received_date = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = (("team", "team_folder"),)
        indexes = [models.Index(fields=["team", "enabled"], name="team_nl_team_en")]

    def __str__(self):
        return "Newsletter address %s for team %s" % (self.pk, self.team_id)


class TeamPageWatcher(models.Model):
    """Step 21: Scheduled page change tracker for non-feed web pages (pricing, legal, release pages)
    publishing visible-text diffs as stories into a chosen team folder (apps/team/page_watchers.py)."""

    INTERVAL_HOURLY = 60
    INTERVAL_SIX_HOURS = 360
    INTERVAL_DAILY = 1440
    INTERVAL_WEEKLY = 10080
    INTERVAL_CHOICES = (
        (INTERVAL_HOURLY, "Hourly"),
        (INTERVAL_SIX_HOURS, "Every 6 hours"),
        (INTERVAL_DAILY, "Daily"),
        (INTERVAL_WEEKLY, "Weekly"),
    )

    team = models.ForeignKey(Team, related_name="page_watchers", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(TeamFolder, related_name="page_watchers", on_delete=models.CASCADE)
    feed = models.ForeignKey(
        "rss_feeds.Feed", related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    name = models.CharField(max_length=160)
    url = models.CharField(max_length=764)
    css_selector = models.CharField(max_length=255, blank=True, default="")
    check_interval_minutes = models.IntegerField(choices=INTERVAL_CHOICES, default=INTERVAL_SIX_HOURS)
    min_change_chars = models.IntegerField(default=20)
    enabled = models.BooleanField(default=True)
    last_hash = models.CharField(max_length=64, blank=True, default="")
    last_text = models.TextField(blank=True, default="")
    last_checked_date = models.DateTimeField(null=True, blank=True)
    last_changed_date = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True, default="")
    change_count = models.IntegerField(default=0)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["team", "enabled"], name="team_pw_team_en")]

    def __str__(self):
        return "Page watcher %s (%s) for team %s" % (self.name, self.url, self.team_id)


class TeamStoryTranscript(models.Model):
    """Step 21: Searchable podcast and video transcripts shared across a team (apps/team/media_sources.py)."""

    KIND_PODCAST = "podcast"
    KIND_VIDEO = "video"
    KIND_AUDIO = "audio"
    KIND_CHOICES = (
        (KIND_PODCAST, "Podcast"),
        (KIND_VIDEO, "Video"),
        (KIND_AUDIO, "Audio"),
    )

    team = models.ForeignKey(Team, related_name="story_transcripts", on_delete=models.CASCADE)
    feed_id = models.IntegerField(db_index=True)
    story_hash = models.CharField(max_length=64, db_index=True)
    story_title = models.CharField(max_length=300, blank=True, default="")
    story_permalink = models.CharField(max_length=764, blank=True, default="")
    media_kind = models.CharField(max_length=16, choices=KIND_CHOICES, default=KIND_PODCAST)
    media_url = models.CharField(max_length=764, blank=True, default="")
    transcript_text = models.TextField(blank=True, default="")
    segments = models.JSONField(default=list)
    duration_seconds = models.IntegerField(default=0)
    model = models.CharField(max_length=64, blank=True, default="")
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = (("team", "story_hash"),)
        indexes = [models.Index(fields=["team", "feed_id"], name="team_tr_team_feed")]

    def __str__(self):
        return "Transcript %s (%s) for team %s" % (self.story_hash, self.media_kind, self.team_id)


class TeamSavedSearch(models.Model):
    """Step 22: Shared saved searches across visible team folders & transcripts (apps/team/search_trackers.py)."""

    team = models.ForeignKey(Team, related_name="saved_searches", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(
        TeamFolder, related_name="saved_searches", null=True, blank=True, on_delete=models.SET_NULL
    )
    name = models.CharField(max_length=120)
    query = models.CharField(max_length=300)
    include_transcripts = models.BooleanField(default=True)
    pinned = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["team", "-pinned"], name="team_ssearch_team_pin")]

    def __str__(self):
        return "Saved search %s (%s) for team %s" % (self.name, self.query, self.team_id)


class TeamEntityTracker(models.Model):
    """Step 22: Track a company, person, or topic (with optional aliases) across all visible team feeds
    (apps/team/search_trackers.py)."""

    KIND_COMPANY = "company"
    KIND_PERSON = "person"
    KIND_TOPIC = "topic"
    KIND_CHOICES = (
        (KIND_COMPANY, "Company"),
        (KIND_PERSON, "Person"),
        (KIND_TOPIC, "Topic"),
    )

    team = models.ForeignKey(Team, related_name="entity_trackers", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(
        TeamFolder, related_name="entity_trackers", null=True, blank=True, on_delete=models.SET_NULL
    )
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default=KIND_COMPANY)
    aliases = models.JSONField(default=list)
    notes = models.TextField(blank=True, default="")
    enabled = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["team", "kind"], name="team_ent_team_kind")]

    def __str__(self):
        return "Entity tracker %s (%s) for team %s" % (self.name, self.kind, self.team_id)


class TeamFolderAskHistory(models.Model):
    """Step 22: Shared Q&A history for Ask AI across a team folder or the whole team (apps/team/folder_ask.py)."""

    team = models.ForeignKey(Team, related_name="folder_asks", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(
        TeamFolder, related_name="folder_asks", null=True, blank=True, on_delete=models.SET_NULL
    )
    question = models.TextField()
    days = models.SmallIntegerField(default=7)
    answer_html = models.TextField(blank=True, default="")
    answer_text = models.TextField(blank=True, default="")
    citations = models.JSONField(default=list)
    source_feed_ids = models.JSONField(null=True, blank=True)
    story_count = models.IntegerField(default=0)
    model = models.CharField(max_length=64, blank=True, default="")
    used_byok = models.BooleanField(default=False)
    asked_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [models.Index(fields=["team", "-created_date"], name="team_ask_team_dt")]

    def __str__(self):
        return "Team Ask #%s for team %s" % (self.pk, self.team_id)


class TeamStoryTranslation(models.Model):
    """Step 22: Team-cached story translations so teammates share translations without paying twice
    (apps/team/folder_ask.py)."""

    team = models.ForeignKey(Team, related_name="story_translations", on_delete=models.CASCADE)
    story_hash = models.CharField(max_length=64, db_index=True)
    feed_id = models.IntegerField(db_index=True)
    target_language = models.CharField(max_length=32)
    source_language = models.CharField(max_length=32, blank=True, default="")
    translated_title = models.CharField(max_length=500, blank=True, default="")
    translated_html = models.TextField(blank=True, default="")
    model = models.CharField(max_length=64, blank=True, default="")
    used_byok = models.BooleanField(default=False)
    translated_by = models.ForeignKey(
        User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = (("team", "story_hash", "target_language"),)
        indexes = [models.Index(fields=["team", "story_hash"], name="team_trans_team_sh")]

    def __str__(self):
        return "Translation %s -> %s for team %s" % (self.story_hash, self.target_language, self.team_id)


class TeamAIKey(models.Model):
    """Step 22: Bring Your Own AI Key (BYOK) encrypted at rest via Fernet (apps/team/ai_keys.py).
    Write-only: plaintext keys are never returned or logged after save."""

    PROVIDER_ANTHROPIC = "anthropic"
    PROVIDER_OPENAI = "openai"
    PROVIDER_GOOGLE = "google"
    PROVIDER_XAI = "xai"
    PROVIDER_CHOICES = (
        (PROVIDER_ANTHROPIC, "Anthropic"),
        (PROVIDER_OPENAI, "OpenAI"),
        (PROVIDER_GOOGLE, "Google Gemini"),
        (PROVIDER_XAI, "xAI"),
    )

    team = models.ForeignKey(Team, related_name="ai_keys", on_delete=models.CASCADE)
    provider = models.CharField(max_length=24, choices=PROVIDER_CHOICES)
    sealed_key = models.TextField()
    key_hint = models.CharField(max_length=24, blank=True, default="")
    label = models.CharField(max_length=80, blank=True, default="")
    enabled = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    last_tested_date = models.DateTimeField(null=True, blank=True)
    last_test_ok = models.BooleanField(null=True, blank=True)
    last_test_error = models.CharField(max_length=200, blank=True, default="")
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = (("team", "provider"),)
        indexes = [models.Index(fields=["team", "enabled"], name="team_aikey_team_en")]

    def __str__(self):
        return "AI key %s for team %s" % (self.provider, self.team_id)


class TeamGroup(models.Model):
    """Step 23: Named group of teammates used to share folders; optionally synced from an Enterprise IdP/SCIM
    directory (apps/team/groups_workspaces.py)."""

    team = models.ForeignKey(Team, related_name="groups", on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=240, blank=True, default="")
    external_id = models.CharField(max_length=128, blank=True, default="")
    synced_from_idp = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = (("team", "name"),)
        indexes = [models.Index(fields=["team", "external_id"], name="team_grp_team_ext")]

    def __str__(self):
        return "Group %s of team %s" % (self.name, self.team_id)


class TeamGroupMember(models.Model):
    """Step 23: Membership linking a teammate to a TeamGroup (apps/team/groups_workspaces.py)."""

    group = models.ForeignKey(TeamGroup, related_name="members", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="team_group_memberships", on_delete=models.CASCADE)
    added_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = (("group", "user"),)


class TeamGroupFolder(models.Model):
    """Step 23: Sharing link between a TeamGroup and a TeamFolder (apps/team/groups_workspaces.py)."""

    group = models.ForeignKey(TeamGroup, related_name="folders", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(TeamFolder, related_name="shared_groups", on_delete=models.CASCADE)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = (("group", "team_folder"),)


class TeamWorkspace(models.Model):
    """Step 23: Client workspace inside one team bundling named folders, channels, teammates, and groups per
    client (apps/team/groups_workspaces.py)."""

    team = models.ForeignKey(Team, related_name="workspaces", on_delete=models.CASCADE)
    name = models.CharField(max_length=120)
    client_name = models.CharField(max_length=120, blank=True, default="")
    description = models.TextField(blank=True, default="")
    color = models.CharField(max_length=16, blank=True, default="")
    folder_ids = models.JSONField(default=list)
    channel_ids = models.JSONField(default=list)
    member_ids = models.JSONField(default=list)
    group_ids = models.JSONField(default=list)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = (("team", "name"),)
        indexes = [models.Index(fields=["team", "name"], name="team_ws_team_nm")]

    def __str__(self):
        return "Workspace %s of team %s" % (self.name, self.team_id)


class UserTwoFactor(models.Model):
    """Step 23: Built-in TOTP Authenticator App 2FA (RFC 6238) with Fernet-sealed secret and SHA-256 recovery
    codes (apps/team/auth_security.py)."""

    user = models.OneToOneField(User, related_name="two_factor", on_delete=models.CASCADE)
    sealed_secret = models.TextField()
    recovery_code_hashes = models.JSONField(default=list)
    enabled = models.BooleanField(default=False)
    verified_date = models.DateTimeField(null=True, blank=True)
    last_used_step = models.BigIntegerField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "2FA for %s (%s)" % (self.user_id, "enabled" if self.enabled else "pending")


class TeamSignInEvent(models.Model):
    """Step 23: Enterprise sign-in history per teammate (apps/team/compliance.py)."""

    team = models.ForeignKey(Team, related_name="sign_in_events", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=150, blank=True, default="")
    method = models.CharField(max_length=32, default="password")
    ip_address = models.CharField(max_length=64, blank=True, default="")
    user_agent = models.CharField(max_length=300, blank=True, default="")
    success = models.BooleanField(default=True)
    blocked_reason = models.CharField(max_length=64, blank=True, default="")
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [models.Index(fields=["team", "-created_date"], name="team_signin_team_dt")]

    def __str__(self):
        return "Sign-in %s (%s) on team %s" % (self.username, self.method, self.team_id)


class TeamSIEMStream(models.Model):
    """Step 23: Enterprise audit log streaming to a SIEM endpoint in JSON or CEF format with Fernet-sealed
    bearer/signing token (apps/team/compliance.py)."""

    FORMAT_JSON = "json"
    FORMAT_CEF = "cef"
    FORMAT_CHOICES = ((FORMAT_JSON, "JSON"), (FORMAT_CEF, "CEF"))

    team = models.OneToOneField(Team, related_name="siem_stream", on_delete=models.CASCADE)
    endpoint_url = models.CharField(max_length=764)
    sealed_token = models.TextField(blank=True, default="")
    token_hint = models.CharField(max_length=24, blank=True, default="")
    format = models.CharField(max_length=16, choices=FORMAT_CHOICES, default=FORMAT_JSON)
    enabled = models.BooleanField(default=True)
    last_sent_date = models.DateTimeField(null=True, blank=True)
    last_status_code = models.IntegerField(null=True, blank=True)
    last_error = models.CharField(max_length=240, blank=True, default="")
    events_sent = models.IntegerField(default=0)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "SIEM stream for team %s (%s)" % (self.team_id, self.format)


class TeamTaxID(models.Model):
    """Step 24: Structured Tax ID (EU VAT, UK VAT, US EIN, CA BN/GST, AU ABN, etc.) shown on team invoices and
    synced to Stripe Customer Tax IDs when available (apps/team/billing_invoices.py)."""

    team = models.ForeignKey(Team, related_name="tax_ids", on_delete=models.CASCADE)
    tax_type = models.CharField(max_length=32)
    value = models.CharField(max_length=100)
    stripe_tax_id = models.CharField(max_length=64, blank=True, default="")
    verification_status = models.CharField(max_length=24, blank=True, default="unverified")
    added_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = (("team", "tax_type", "value"),)
        indexes = [models.Index(fields=["team", "tax_type"], name="team_taxid_team_tp")]

    def __str__(self):
        return "%s:%s for team %s" % (self.tax_type, self.value, self.team_id)


class TeamPurchaseOrder(models.Model):
    """Step 24: Team invoice / purchase order record with frozen billing & Tax ID snapshot for audit-grade
    printable invoices and Stripe Invoicing sync (apps/team/billing_invoices.py)."""

    STATUS_REQUESTED = "requested"
    STATUS_ISSUED = "issued"
    STATUS_PAID = "paid"
    STATUS_VOID = "void"
    STATUS_CHOICES = (
        (STATUS_REQUESTED, "Requested"),
        (STATUS_ISSUED, "Issued"),
        (STATUS_PAID, "Paid"),
        (STATUS_VOID, "Void"),
    )

    team = models.ForeignKey(Team, related_name="purchase_orders", on_delete=models.CASCADE)
    invoice_number = models.CharField(max_length=40, unique=True)
    po_number = models.CharField(max_length=80, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_REQUESTED)
    amount_cents = models.IntegerField(default=0)
    base_rate_cents = models.IntegerField(null=True, blank=True)
    teammate_rate_cents = models.IntegerField(null=True, blank=True)
    currency = models.CharField(max_length=8, default="usd")
    seat_count = models.PositiveIntegerField(default=1)
    billing_months = models.PositiveSmallIntegerField(default=1)
    net_days = models.PositiveSmallIntegerField(default=30)
    due_date = models.DateField(null=True, blank=True)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    company_name = models.CharField(max_length=200, blank=True, default="")
    billing_email = models.EmailField(max_length=254, blank=True, default="")
    billing_address = models.TextField(blank=True, default="")
    tax_ids_snapshot = models.JSONField(default=list)
    notes = models.TextField(blank=True, default="")
    stripe_invoice_id = models.CharField(max_length=100, blank=True, default="")
    stripe_hosted_url = models.CharField(max_length=764, blank=True, default="")
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    paid_date = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["team", "-created_date"], name="team_po_team_dt")]

    def __str__(self):
        return "PO Invoice %s (%s) for team %s" % (self.invoice_number, self.status, self.team_id)


class TeamAPIKey(models.Model):
    """Step 25: Team-owned API key not tied to any individual teammate (apps/team/api_keys.py).
    Raw key (`nb_team_...`) is shown once on creation; only SHA-256 hex digest is stored."""

    SCOPE_READ = "read"
    SCOPE_TRIAGE = "triage"
    SCOPE_WRITE = "write"
    SCOPES = (SCOPE_READ, SCOPE_TRIAGE, SCOPE_WRITE)

    team = models.ForeignKey(Team, related_name="api_keys", on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    key_prefix = models.CharField(max_length=20)
    key_hash = models.CharField(max_length=64, unique=True)
    scopes = models.JSONField(default=list)
    folder_ids = models.JSONField(default=list)
    enabled = models.BooleanField(default=True)
    last_used_date = models.DateTimeField(null=True, blank=True)
    request_count = models.IntegerField(default=0)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    revoked_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["team", "enabled"], name="team_apikey_team_en")]

    def __str__(self):
        return "API key %s (%s...) for team %s" % (self.name, self.key_prefix, self.team_id)


class TeamConnector(models.Model):
    """Step 25: Outbound story push connector for Jira, Linear, Asana, Trello, Notion, Google Sheets,
    Salesforce, and HubSpot with Fernet-sealed write-only credentials (apps/team/connectors.py)."""

    PROVIDER_JIRA = "jira"
    PROVIDER_LINEAR = "linear"
    PROVIDER_ASANA = "asana"
    PROVIDER_TRELLO = "trello"
    PROVIDER_NOTION = "notion"
    PROVIDER_GOOGLE_SHEETS = "google_sheets"
    PROVIDER_SALESFORCE = "salesforce"
    PROVIDER_HUBSPOT = "hubspot"
    PROVIDER_CHOICES = (
        (PROVIDER_JIRA, "Jira"),
        (PROVIDER_LINEAR, "Linear"),
        (PROVIDER_ASANA, "Asana"),
        (PROVIDER_TRELLO, "Trello"),
        (PROVIDER_NOTION, "Notion"),
        (PROVIDER_GOOGLE_SHEETS, "Google Sheets"),
        (PROVIDER_SALESFORCE, "Salesforce"),
        (PROVIDER_HUBSPOT, "HubSpot"),
    )

    team = models.ForeignKey(Team, related_name="connectors", on_delete=models.CASCADE)
    provider = models.CharField(max_length=24, choices=PROVIDER_CHOICES)
    name = models.CharField(max_length=80)
    sealed_credentials = models.TextField(blank=True, default="")
    credential_hint = models.CharField(max_length=40, blank=True, default="")
    config = models.JSONField(default=dict)
    enabled = models.BooleanField(default=True)
    last_pushed_date = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(max_length=32, blank=True, default="")
    last_error = models.CharField(max_length=240, blank=True, default="")
    push_count = models.IntegerField(default=0)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["team", "provider"], name="team_conn_team_pr")]

    def __str__(self):
        return "%s connector %s for team %s" % (self.provider, self.name, self.team_id)


class TeamConnectorPush(models.Model):
    """Step 25: Audit log of a team story pushed to Jira, Linear, Asana, Trello, Notion, Google Sheets,
    Salesforce, or HubSpot (apps/team/connectors.py)."""

    connector = models.ForeignKey(TeamConnector, related_name="pushes", on_delete=models.CASCADE)
    team = models.ForeignKey(Team, related_name="connector_pushes", on_delete=models.CASCADE)
    story_hash = models.CharField(max_length=64, db_index=True)
    story_title = models.CharField(max_length=300, blank=True, default="")
    story_url = models.CharField(max_length=764, blank=True, default="")
    external_id = models.CharField(max_length=128, blank=True, default="")
    external_url = models.CharField(max_length=764, blank=True, default="")
    status = models.CharField(max_length=24, default="ok")
    error = models.CharField(max_length=240, blank=True, default="")
    pushed_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [
            models.Index(fields=["team", "story_hash"], name="team_cpush_team_sh"),
            models.Index(fields=["connector", "-created_date"], name="team_cpush_conn_dt"),
        ]

    def __str__(self):
        return "Push %s -> %s (%s)" % (self.story_hash, self.connector_id, self.status)


class TeamAutomationHook(models.Model):
    """Step 25: REST Hook subscription for Zapier, IFTTT, n8n, or custom automation triggers on team folders
    (apps/team/api_keys.py). Target URL is SSRF-validated and Fernet-sealed."""

    PLATFORM_ZAPIER = "zapier"
    PLATFORM_IFTTT = "ifttt"
    PLATFORM_N8N = "n8n"
    PLATFORM_CUSTOM = "custom"
    PLATFORM_CHOICES = (
        (PLATFORM_ZAPIER, "Zapier"),
        (PLATFORM_IFTTT, "IFTTT"),
        (PLATFORM_N8N, "n8n"),
        (PLATFORM_CUSTOM, "Custom"),
    )

    EVENT_NEW_STORY = "new_story"
    EVENT_FOCUS_STORY = "focus_story"
    EVENT_STORY_CLAIMED = "story_claimed"
    EVENT_STORY_FLAGGED = "story_flagged"
    EVENT_STORY_SAVED = "story_saved"
    EVENT_CHOICES = (
        (EVENT_NEW_STORY, "New story"),
        (EVENT_FOCUS_STORY, "Focus story"),
        (EVENT_STORY_CLAIMED, "Story claimed"),
        (EVENT_STORY_FLAGGED, "Story flagged"),
        (EVENT_STORY_SAVED, "Story saved"),
    )

    team = models.ForeignKey(Team, related_name="automation_hooks", on_delete=models.CASCADE)
    team_folder = models.ForeignKey(
        TeamFolder, related_name="automation_hooks", null=True, blank=True, on_delete=models.SET_NULL
    )
    platform = models.CharField(max_length=16, choices=PLATFORM_CHOICES, default=PLATFORM_ZAPIER)
    event = models.CharField(max_length=24, choices=EVENT_CHOICES, default=EVENT_NEW_STORY)
    name = models.CharField(max_length=80, blank=True, default="")
    sealed_target_url = models.TextField()
    target_hint = models.CharField(max_length=200, blank=True, default="")
    enabled = models.BooleanField(default=True)
    trigger_count = models.IntegerField(default=0)
    last_triggered_date = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=240, blank=True, default="")
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [models.Index(fields=["team", "event", "enabled"], name="team_hook_team_ev")]

    def __str__(self):
        return "%s hook (%s) for team %s" % (self.platform, self.event, self.team_id)


class TeamSlackWorkspace(models.Model):
    """A Slack workspace a team connected with "Add to Slack" (apps/team/slack_edits.py), whose bot token its Slack
    channels post with. Anyone holding a seat connects, reconnects or disconnects one; installed_by is whoever
    completed the install or the last reconnect. One Slack workspace may be connected to two teams, each with its
    own row.

    The token is sealed with TEAM_CHANNEL_KEYS (apps/team/channel_secrets.py) and opened only in the call to Slack
    that uses it (apps/team/slack_api.py call); it is never answered, logged or kept in any other form. A workspace is
    working or revoked: revoked once Slack said the app was uninstalled or its token was revoked, or answered a post
    as a token that is gone. A revoked workspace holds no token, and its channels are paused until someone reconnects
    it."""

    STATUS_WORKING = "working"
    STATUS_REVOKED = "revoked"
    STATUS_CHOICES = ((STATUS_WORKING, "Working"), (STATUS_REVOKED, "Revoked"))

    team = models.ForeignKey(Team, related_name="slack_workspaces", on_delete=models.CASCADE)
    slack_team_id = models.CharField(max_length=32, db_index=True)
    slack_team_name = models.CharField(max_length=255)
    enterprise_id = models.CharField(max_length=32, null=True, blank=True)
    bot_user_id = models.CharField(max_length=32)
    app_id = models.CharField(max_length=32)
    scopes = models.CharField(max_length=255)
    token = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_WORKING)
    installed_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    installed_date = models.DateTimeField(default=datetime.datetime.now)
    revoked_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("team", "slack_team_id")

    def __str__(self):
        return "Slack workspace %s of team %s" % (self.slack_team_id, self.team_id)


class TeamNotificationRuleChannel(models.Model):
    """A team channel a rule posts its stories to. It goes with the rule or the channel. Removing a channel deletes a
    rule that sent to nobody and posted only there (apps/team/channel_edits.py remove_channel)."""

    rule = models.ForeignKey(TeamNotificationRule, related_name="channel_links", on_delete=models.CASCADE)
    channel = models.ForeignKey(TeamChannel, related_name="rule_links", on_delete=models.CASCADE)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = ("rule", "channel")

    def __str__(self):
        return "Rule %s posts to channel %s" % (self.rule_id, self.channel_id)


class TeamDomain(models.Model):
    """A domain a Premium Team Enterprise team added for single sign-on (apps/team/sso_domains.py), verified by a TXT
    record at _newsblur.<domain> whose value is newsblur-verification=<token>. Only the team's owner adds, verifies and
    removes one; its managers read it.

    Several teams may add one domain, and the first to verify it holds it: team_domain_one_verified lets a domain be
    verified on one team at most, which settles two teams verifying at the same moment. A daily check
    (apps/team/tasks.py RecheckTeamDomains) looks for the record again: the first miss sets failing_since, and a
    domain still missing it LOSE_AFTER later loses verified_date but keeps failing_since, which is how a domain that
    lost its verification is told from one never verified."""

    # models.py: the most domains one team may add, verified or not.
    DOMAINS_PER_TEAM = 20
    LOSE_AFTER = datetime.timedelta(days=7)
    RECORD_PREFIX = "_newsblur."
    VALUE_PREFIX = "newsblur-verification="

    team = models.ForeignKey(Team, related_name="domains", on_delete=models.CASCADE)
    # models.py: lowercase and IDNA encoded, without a trailing dot (apps/team/sso_domains.py clean_domain).
    domain = models.CharField(max_length=253, db_index=True)
    # models.py: 32 url safe characters, shown to the owner alone inside the record's value.
    token = models.CharField(max_length=64)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    verified_date = models.DateTimeField(null=True, blank=True)
    last_checked_date = models.DateTimeField(null=True, blank=True)
    failing_since = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("team", "domain")
        constraints = [
            models.UniqueConstraint(
                fields=["domain"], condition=Q(verified_date__isnull=False), name="team_domain_one_verified"
            ),
        ]

    def __str__(self):
        return "Domain %s of team %s" % (self.domain, self.team_id)

    @property
    def record_name(self):
        return self.RECORD_PREFIX + self.domain

    @property
    def record_value(self):
        return self.VALUE_PREFIX + self.token


class TeamSSOConnection(models.Model):
    """A Premium Team Enterprise team's one connection to the identity provider its teammates sign in with
    (apps/team/sso_connection.py), made when the owner chooses a protocol, with public_id naming the team's single
    sign-on addresses without showing its id. Only the owner changes it; its managers read it without the client
    secret.

    The table holds every column single sign-on needs, so no later piece adds one: the SAML provider's (read by the
    SAML piece), OpenID Connect's (apps/team/sso_oidc.py), the last test sign in, the daily check of the provider's
    settings (apps/team/tasks.py RefreshTeamSSOMetadata), joining at first sign in, Require single sign-on, the session
    length and SCIM. The OpenID Connect client secret is sealed with TEAM_CHANNEL_KEYS (apps/team/channel_secrets.py),
    never stored, logged or answered in the clear; oidc_client_secret_hint is all of it anyone is shown. A SCIM token
    is kept only as its SHA-256."""

    PROTOCOL_SAML = "saml"
    PROTOCOL_OIDC = "oidc"
    PROTOCOL_CHOICES = ((PROTOCOL_SAML, "SAML 2.0"), (PROTOCOL_OIDC, "OpenID Connect"))
    PUBLIC_ID_LENGTH = 16

    team = models.OneToOneField(Team, related_name="sso_connection", on_delete=models.CASCADE)
    # models.py: 16 random lowercase letters and digits (new_public_id), in the addresses /sso/start/<public_id> and
    # SAML's /sso/saml/<public_id>/...
    public_id = models.CharField(max_length=16, unique=True)
    protocol = models.CharField(max_length=8, choices=PROTOCOL_CHOICES)
    created_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    # models.py: the SAML provider, as its metadata or the owner gave it. None of it is secret. subject_source is
    # "nameid" or "attribute:<name>".
    idp_entity_id = models.CharField(max_length=512, null=True, blank=True)
    idp_sso_url = models.TextField(null=True, blank=True)
    idp_certificates = models.JSONField(null=True, blank=True)
    metadata_url = models.TextField(null=True, blank=True)
    metadata_xml = models.TextField(null=True, blank=True)
    metadata_refreshed_date = models.DateTimeField(null=True, blank=True)
    subject_source = models.CharField(max_length=255, null=True, blank=True)

    # models.py: the OpenID Connect provider. oidc_issuer is the issuer its discovery document names; oidc_discovery
    # keeps that document's issuer, authorization_endpoint, token_endpoint, jwks_uri,
    # token_endpoint_auth_methods_supported and id_token_signing_alg_values_supported as last read successfully.
    oidc_issuer = models.CharField(max_length=512, null=True, blank=True)
    oidc_client_id = models.CharField(max_length=255, null=True, blank=True)
    # models.py: a Fernet token (apps/team/channel_secrets.py seal), and the secret's last four characters.
    oidc_client_secret = models.TextField(null=True, blank=True)
    oidc_client_secret_hint = models.CharField(max_length=4, null=True, blank=True)
    oidc_discovery = models.JSONField(null=True, blank=True)
    oidc_discovery_refreshed_date = models.DateTimeField(null=True, blank=True)

    # models.py: the provider's settings as last checked, at save or by the daily check, for either protocol:
    # failing_since is the first check that failed since the last that worked, and check_error that failure's reason.
    checked_date = models.DateTimeField(null=True, blank=True)
    failing_since = models.DateTimeField(null=True, blank=True)
    check_error = models.CharField(max_length=32, null=True, blank=True)

    # models.py: the owner's test sign in. tested_date, tested_by and tested_email are the last one that worked, and
    # tested_email_note why its email wouldn't count for a teammate (apps/team/sso_people.py vouched_email), or null;
    # last_test_date is the last one of any outcome, and last_test_error its reason when it didn't work.
    tested_date = models.DateTimeField(null=True, blank=True)
    tested_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    tested_email = models.CharField(max_length=254, null=True, blank=True)
    tested_email_note = models.CharField(max_length=32, null=True, blank=True)
    last_test_date = models.DateTimeField(null=True, blank=True)
    last_test_error = models.CharField(max_length=32, null=True, blank=True)

    # models.py: joining at first sign in, on until the owner turns it off.
    join_on_sign_in = models.BooleanField(default=True)
    # models.py: Require single sign-on, on since require_sso_date.
    require_sso_date = models.DateTimeField(null=True, blank=True)
    require_sso_by = models.ForeignKey(
        User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    # models.py: how many days a teammate's session lasts, or no limit.
    session_days = models.PositiveSmallIntegerField(null=True, blank=True)

    # models.py: SCIM. The token is kept as its SHA-256 hex alone, unique so a request finds its team in one lookup.
    scim_token_hash = models.CharField(max_length=64, null=True, blank=True, unique=True)
    scim_token_hint = models.CharField(max_length=4, null=True, blank=True)
    scim_token_date = models.DateTimeField(null=True, blank=True)
    scim_token_by = models.ForeignKey(
        User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL
    )
    scim_last_request_date = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return "Single sign-on connection %s of team %s" % (self.public_id, self.team_id)

    @classmethod
    def new_public_id(cls):
        alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
        return "".join(secrets.choice(alphabet) for _ in range(cls.PUBLIC_ID_LENGTH))


class TeamIdentity(models.Model):
    """Who a person is at a team's identity provider, linked to their NewsBlur account (apps/team/sso_people.py): the
    provider's issuer and the subject it names them by. A sign in through the team's connection finds the account by
    these alone, never by email. The issuer is part of the key, so a provider replaced by another never matches the
    old subjects.

    An identity is made by the first sign in that made its account (made_account), or once the owner of an account
    that already used the email proves the account is theirs. It is ended rather than deleted (ended_date), so how an
    account was made outlives an unlink; team_identity_one_live lets one live identity hold a subject on a team.
    """

    team = models.ForeignKey(Team, related_name="identities", on_delete=models.CASCADE)
    # models.py: the OpenID Connect issuer or the SAML entity ID, as the connection named it at the sign in.
    issuer = models.CharField(max_length=512)
    subject = models.CharField(max_length=255)
    user = models.ForeignKey(User, related_name="team_identities", on_delete=models.CASCADE)
    # models.py: the email the provider gave at the last sign in, which follows the provider.
    email = models.CharField(max_length=254, null=True, blank=True)
    # models.py: whether this identity's first sign in made the account, rather than linking one that existed.
    made_account = models.BooleanField(default=False)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    last_sign_in_date = models.DateTimeField(null=True, blank=True)
    ended_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team", "issuer", "subject"],
                condition=Q(ended_date__isnull=True),
                name="team_identity_one_live",
            ),
        ]

    def __str__(self):
        return "Identity %s of user %s on team %s" % (self.pk, self.user_id, self.team_id)


class TeamAccountLock(models.Model):
    """An account single sign-on made (TeamIdentity.made_account), closed when its seat on that team ended
    (apps/team/sso_accounts.py): it is inactive, its sites and folders are kept, and it opens again only with a seat on
    the same team. One row for an account, used again if it is closed a second time; it is closed while unlocked_date
    is empty.

    While it is closed, the account's secret token waits here (kept_secret_token) and its profile holds a fresh one
    nobody is told, so every address made with the old token (its feed addresses, its newsletter address, the share
    extension's, autologin and unsubscribe links) stops answering, and works again unchanged once it opens. The export
    dates are the next piece's, for sending the person their sites."""

    user = models.OneToOneField(User, related_name="team_account_lock", on_delete=models.CASCADE)
    # models.py: the team whose single sign-on made the account and whose seat ended, kept empty once that team goes.
    team = models.ForeignKey(Team, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    locked_date = models.DateTimeField(default=datetime.datetime.now)
    unlocked_date = models.DateTimeField(null=True, blank=True)
    # models.py: as long as Profile.secret_token, empty while the account is open.
    kept_secret_token = models.CharField(max_length=12, null=True, blank=True)
    export_requested_date = models.DateTimeField(null=True, blank=True)
    export_sent_date = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return "Account lock of user %s from team %s" % (self.user_id, self.team_id)

    @classmethod
    def closed_lock(cls, user):
        """The lock that keeps user's account closed, with its team, or None. Only an inactive account can be closed,
        so an active one is answered from the account already loaded and pays nothing; an inactive one costs one
        query."""
        if user is None or user.is_active:
            return None
        return cls.objects.select_related("team").filter(user_id=user.pk, unlocked_date__isnull=True).first()


class TeamRecoveryEmail(models.Model):
    """A personal email a teammate adds while a team that requires single sign-on holds their seat
    (apps/team/sso_recovery.py), so that once they are off the team a password reset of an account that is theirs goes
    there, and a closed account's sites can be sent there. One row for an account.

    email is the confirmed address, which alone counts anywhere; pending_email is an address waiting for its link,
    which counts for nothing until it is opened, and a confirmed address stays until then. The link's token is kept
    only as its SHA-256 (token_hash), cleared once used, and works for LINK_DAYS from link_sent_date. link_sends counts
    the links sent since link_sends_since, which limits them to LINKS_PER_DAY."""

    LINK_DAYS = 7
    LINKS_PER_DAY = 3

    user = models.OneToOneField(User, related_name="team_recovery_email", on_delete=models.CASCADE)
    email = models.CharField(max_length=254, null=True, blank=True)
    confirmed_date = models.DateTimeField(null=True, blank=True)
    pending_email = models.CharField(max_length=254, null=True, blank=True)
    # models.py: the SHA-256 hex of the pending address's link token, never the token.
    token_hash = models.CharField(max_length=64, null=True, blank=True, unique=True)
    link_sent_date = models.DateTimeField(null=True, blank=True)
    link_sends = models.PositiveSmallIntegerField(default=0)
    link_sends_since = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    def __str__(self):
        return "Personal email of user %s" % self.user_id

    @property
    def confirmed_email(self):
        return self.email if self.confirmed_date is not None else None


class TeamDirectoryUser(models.Model):
    """A person in a Premium Team Enterprise team's directory, as its identity provider keeps it through SCIM
    (apps/team/scim.py), with the attributes it sent. A record makes no account and gives no seat: it is tied to an
    account (user) only by what the team's provider proved, at a sign in through it (apps/team/sso_people.py) or at a
    SCIM request through a live TeamIdentity of the team holding its address, and a request never moves a tie. An
    account is tied to one record of a team at most.

    active is what the directory says now. activated_date is when it last became active (created active, or turned
    from inactive), which takes back someone a removal ended at their next sign in when it is later than the removal
    (brings_back); deactivated_date is when it last went inactive, and a seat that began before it is the one its
    deactivation ends. A record deleted through SCIM while its seat couldn't end yet stays hidden (deleted_date, its
    keys emptied so its id answers 404 and its userName can be made again) until the sweep ends that seat."""

    # models.py: the most records one team keeps; one more create is refused (apps/team/scim.py).
    MAX_PER_TEAM = 10000
    USER_NAME_MAX_LENGTH = 255
    EXTERNAL_ID_MAX_LENGTH = 255
    NAME_MAX_LENGTH = 255
    EMAIL_MAX_LENGTH = 254
    EMAIL_TYPE_MAX_LENGTH = 32
    MAX_EMAILS = 10

    team = models.ForeignKey(Team, related_name="directory_users", on_delete=models.CASCADE)
    # models.py: the id a provider names the record by, never the table's own.
    scim_id = models.UUIDField(default=uuid.uuid4, unique=True)
    external_id = models.CharField(max_length=EXTERNAL_ID_MAX_LENGTH, null=True, blank=True)
    user_name = models.CharField(max_length=USER_NAME_MAX_LENGTH)
    # models.py: user_name lowercased, since Django 3.1 has no unique constraint on an expression; empty only on a
    # hidden record (deleted_date).
    user_name_key = models.CharField(max_length=USER_NAME_MAX_LENGTH, null=True, blank=True)
    # models.py: the email marked primary, else the first, lowercased.
    primary_email_key = models.CharField(max_length=EMAIL_MAX_LENGTH, null=True, blank=True)
    # models.py: [{"value", "type", "primary"}], as sent, at most MAX_EMAILS of them.
    emails = models.JSONField(default=list, blank=True)
    given_name = models.CharField(max_length=NAME_MAX_LENGTH, blank=True, default="")
    family_name = models.CharField(max_length=NAME_MAX_LENGTH, blank=True, default="")
    display_name = models.CharField(max_length=NAME_MAX_LENGTH, blank=True, default="")
    active = models.BooleanField(default=True)
    activated_date = models.DateTimeField(null=True, blank=True)
    deactivated_date = models.DateTimeField(null=True, blank=True)
    deleted_date = models.DateTimeField(null=True, blank=True)
    user = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("team", "user_name_key")
        indexes = [
            models.Index(fields=["team", "external_id"], name="team_directory_external_id"),
            models.Index(fields=["team", "primary_email_key"], name="team_directory_primary_email"),
        ]
        constraints = [
            # models.py: an account is tied to one record of a team at most, so one deactivation names one seat.
            models.UniqueConstraint(
                fields=["team", "user"],
                condition=Q(user__isnull=False),
                name="team_directory_one_per_account",
            ),
        ]

    def __str__(self):
        return "Directory record %s of team %s" % (self.scim_id, self.team_id)

    def brings_back(self, member):
        """Whether this record takes back member, whose seat a removal ended (by a manager or by the directory): it is
        the record of member's account, active, and became active after the seat ended. A request repeating that an
        active record is active changes nothing of when it became active, so it brings back nobody."""
        return (
            self.user_id == member.user_id
            and self.active
            and self.deleted_date is None
            and self.activated_date is not None
            and member.removed_date is not None
            and self.activated_date > member.removed_date
        )


class TeamMove(models.Model):
    """What a Move to team (apps/team/move_to_team.py) leaves to move once its tables have changed: what Redis and Mongo
    keep for its sites and folders, which goes from the mover's account to the owner's. It is written in the
    transaction that hands the sites over, so it can't be lost to a crash after that commit, and deleted once
    everything in it has moved (finish_team_move). Every step of finishing it can run again. A finish that leaves a
    site's read state for later keeps it holding only those sites, in taken_feed_ids."""

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    mover = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    # models.py: the owner whose subscriptions the sites became, kept as it was at the move.
    owner = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    # models.py: sites whose subscription went from the mover to the owner, with everything kept for it.
    taken_feed_ids = models.JSONField(default=list, blank=True)
    # models.py: sites the owner already followed, whose state stays the owner's; the mover's training fills the gaps.
    merged_feed_ids = models.JSONField(default=list, blank=True)
    # models.py: [own path, team path] of each folder that left the mover's own folders for a team folder made for it,
    # the own path from their top level down and the team path below the team's top level folder.
    folder_moves = models.JSONField(default=list, blank=True)
    # models.py: who to tell to reload once the sites' read state and training have moved.
    usernames = models.JSONField(default=list, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    def __str__(self):
        return "Move to team %s by %s" % (self.team_id, self.mover_id)


class TeamPathMove(models.Model):
    """What a rename or move of a team folder, or a rename of the team, leaves to move once it commits: what each
    account keeps under the folder's old place, which goes to its new one (apps/team/folders.py move_paths_on_commit).
    It is written in the change's transaction, under the team row lock, so a team's rows are in the order its changes
    were made, and each is applied oldest first and deleted once it has moved (apply_path_moves)."""

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    # models.py: [user_id, old_path, new_path] for each account that saw the folder, as the change wrote them, each path
    # its titles from the top level down under that account's own title for the team's top level folder.
    moves = models.JSONField(default=list, blank=True)
    # models.py: how many of moves, from the first, have moved: apply_path_moves counts each account in the
    # transaction its move commits in, so a checkpoint writes one number however many accounts the row lists. None
    # is none, as on a row written before this was kept, whose moves are the accounts it had still to do.
    moves_done = models.PositiveIntegerField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    def __str__(self):
        return "Path move %s for team %s" % (self.pk, self.team_id)


class TeamReadUndo(models.Model):
    """What a bulk read or unread of team sites changed on the team owner's subscriptions, kept so anyone on the team
    can put it back for KEEP_DAYS (apps/team/reads.py). Each site's entry in changes holds
    what it takes to put that site back, and undoing puts back only the sites whose read date nothing has moved since
    and that are still the team's. An undo goes site by site, keeping in undone_sites each site it finished, so one
    that fails partway is finished by the next, and it is undone once every site is. The hourly team task deletes the
    rows that ran out (apps/team/tasks.py TeamProGrants)."""

    KEEP_DAYS = 7

    # models.py: a site marked read to a date (mark_feed_as_read, mark_all_as_read), its stories newer than a date
    # marked read one by one, its last days marked unread (mark_stories_as_unread), or chosen stories of the sites
    # marked read by their hashes as one bulk mark (mark_story_hashes_as_read with team_bulk).
    KIND_READ = "read"
    KIND_READ_NEWER = "read_newer"
    KIND_UNREAD_DAYS = "unread_days"
    KIND_READ_STORIES = "read_stories"
    KIND_CHOICES = (
        (KIND_READ, "Marked read"),
        (KIND_READ_NEWER, "Newer stories marked read"),
        (KIND_UNREAD_DAYS, "Last days marked unread"),
        (KIND_READ_STORIES, "Chosen stories marked read"),
    )

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    actor = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    # models.py: {feed_id: {"from": [mark_read_date, oldest_unread_story_date, last_read_date], "to": mark_read_date,
    # "unreads": [[story_hash, score], ...], "read": [story_hash, ...], "unread": [story_hash, ...],
    # "added_unreads": [story_hash, ...]}}, dates in ISO format. "unreads" are the manual unreads of a Premium Archive
    # owner the change cleared, "read" and "unread" the story hashes it marked read or unread one by one, and
    # "added_unreads" the manual unreads it added. A mark of chosen stories keeps in "read" only the stories it turned
    # from unread to read, and in "unreads" the manual unreads among them it cleared. A mark as read also keeps "last_read": {"by": user id, "at": Unix
    # time, "site": the team's last read of the site it replaced, "reader": the person's own}, the replaced values as
    # apps/team/reads.py replace_last_reads read them, or None.
    changes = models.JSONField(default=dict, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    expire_date = models.DateTimeField(db_index=True)
    undone_date = models.DateTimeField(null=True, blank=True)
    undone_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    # models.py: {feed_id: true once the undo put the site back, false once it left it as it is}, for the sites an
    # undo has finished so far (apps/team/reads.py undo_bulk_read).
    undone_sites = models.JSONField(null=True, blank=True)

    def __str__(self):
        return "%s of %s sites on %s by %s" % (self.kind, len(self.changes), self.team_id, self.actor_id)


class TeamReorganization(models.Model):
    """The record of a Reorganize with AI proposal applied to the team's folders: what the team's folders were and
    what the apply changed, so it can be undone for KEEP_DAYS after created_date, until expire_date.

    before holds the team's covered folders as they were, every site placed in them included, so at the team's site
    limit it is a few hundred KB, and changes can run long too. Anything that lists rows reads only the columns it
    shows (values(), only(), or defer("before", "changes")), and only an undo loads a row whole: what a client is
    told of whether a reorganization can be undone, in the team's proposal and its Activity, is one query of the team's
    newest record not undone (apps/team/reorganize.py standing_undo).

    The hourly team task deletes each record once it is past expire_date and holds no work (pending_work), or work
    left more than seven days before (apps/team/tasks.py TeamProGrants, apps/team/reorganize.py
    delete_expired_reorganizations), in one DELETE that reads no row, since nothing references this table. Its Activity
    entries stay, without Undo. A proposal that still reads its state from the record, left applying by an apply or
    applied by an undo whose process ended, is moved on by the record first."""

    # models.py: the same 7 days a bulk mark keeps its undo (TeamReadUndo.KEEP_DAYS), not the 30 a person's own
    # proposal keeps (apps/reorganize/apply.py UNDO_DAYS).
    KEEP_DAYS = 7

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    # models.py: who applied it. A teammate who leaves stays named; a deleted account leaves None.
    actor = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    # models.py: the applied MReorganizeProposal's id (apps/reorganize/models.py), a Mongo ObjectId as 24 hex digits.
    proposal_id = models.CharField(max_length=24)
    # models.py: the team's owner at the apply, the account whose subscriptions it changed. A deleted account leaves
    # None, which matches no team's owner.
    owner = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    expire_date = models.DateTimeField(db_index=True)
    undone_date = models.DateTimeField(null=True, blank=True)
    undone_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    # models.py: the covered tree read under the team row lock before the apply's first write: "covered" (the ids of
    # the covered folders, each before the folders inside it), "folders" (each covered folder's columns and people
    # rows, those of people who have left included), "placements" (every TeamFeed row in a covered folder, in id order)
    # and "sites" (the owner's subscription, TeamSiteMute and own folder placing of each site the run mutes,
    # unsubscribes or adds).
    before = models.JSONField(default=dict, blank=True)
    # models.py: what the run did and the values it left, in apply order, a list for each kind of change
    # ("folders_created", "folders_changed", "placements_moved", "muted", "added", "assignees_moved" and the rest).
    changes = models.JSONField(default=dict, blank=True)
    # models.py: what the undo put back, replaced and left, None until it is undone.
    outcome = models.JSONField(null=True, blank=True)
    # models.py: the work the apply, or its undo, left for after its commit and that is not done yet, written in the
    # same transaction as its changes: {"since": when it was left, as ISO text, "recount": [the feed ids whose owner
    # subscription ended], "set_up": [[feed id, whether its subscription was made, allow_skip_resync] for each whose
    # subscription started]}, or None once nothing is left (apps/team/reorganize.py queue_left_work).
    pending_work = models.JSONField(null=True, blank=True)

    def __str__(self):
        return "Reorganization %s of team %s by %s" % (self.pk, self.team_id, self.actor_id)


class TeamSiteMute(models.Model):
    """Who muted a team site for the team, and when (apps/team/site_settings.py). The mute itself is the team owner's
    subscription to the site, which holds every team site; this row names who made it, for the feed list and the
    Folders tab to say so. It is written by a mute and removed by anything that brings the site back for the team:
    an unmute, a timed mute running out, or a manager adding the site to a team folder. It moves with the team's site
    to the feed a merge or an exception fix leaves it on (TeamFeed.switch_feed)."""

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    feed = models.ForeignKey("rss_feeds.Feed", related_name="+", on_delete=models.CASCADE)
    muted_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    muted_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = ("team", "feed")

    def __str__(self):
        return "%s muted on %s by %s" % (self.feed_id, self.team_id, self.muted_by_id)


class TeamViewSetting(models.Model):
    """How the team opens one of its sites or folders: the view settings (order, read filter, layout and the like)
    a person keeps for their own sites and folders in Profile.view_settings, kept here once for the team
    (apps/team/view_settings.py). key is "feed:<feed id>" for a team site and "folder:<team folder id>" for a team
    folder, so a folder keeps its settings through a rename or a move. setting is the JSON a profile keeps for the
    same place, {"o": "oldest", "l": "split", ...}, one letter per kind of setting."""

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    key = models.CharField(max_length=64)
    setting = models.TextField(default="{}")
    updated_by = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    updated_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = ("team", "key")

    def __str__(self):
        return "%s on %s: %s" % (self.key, self.team_id, self.setting)


class TeamParkedSite(models.Model):
    """A team site a lapse set aside (apps/team/lifecycle.py): the subscription an account holds for the team alone,
    filed in none of its own folders, muted while the team is inactive so it is neither fetched nor counted against
    that account's own plan, and recorded here so the team's revival brings back exactly these. user is the account
    whose subscription it is. mute_expires_at keeps a timed mute the team had on it when it lapsed, which the revival
    puts back while it hasn't run out. A site the team had muted for good is never parked, so it stays muted.
    """

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    feed = models.ForeignKey("rss_feeds.Feed", related_name="+", on_delete=models.CASCADE)
    mute_expires_at = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        unique_together = ("team", "feed")

    def __str__(self):
        return "%s parked on %s for %s" % (self.feed_id, self.user_id, self.team_id)


class TeamParking(models.Model):
    """A team whose sites a lapse has still to set aside, or a revival to bring back (apps/team/lifecycle.py
    settle_parking): which way is the team's status at each step. It is written in the lapse's or the revival's
    transaction, under the team row lock, so the work can't be lost to a crash after the commit, and deleted once
    there is nothing left to do. progress_date is when a step last committed, which the hourly sweep reads to restart
    one whose task was lost (finish_left_parking)."""

    team = models.OneToOneField(Team, related_name="+", on_delete=models.CASCADE)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    progress_date = models.DateTimeField(default=datetime.datetime.now)

    def __str__(self):
        return "Parking for team %s" % self.team_id


class TeamReadRow(models.Model):
    """A teammate's own read state of one team site (apps/team/read_rows.py): the person's UserSubscription to the
    site, kept for the team while the most shared mode of the folders they see holding it is read receipts or
    personal. Its read state (RS, zU, uU, the read date and the counts) is the person's own, and everything else about
    the site stays the team's on the account holding the team's sites (apps/team/accounts.py lays that account's title,
    mute, auto mark read days and training over it). The subscription may be one the team made, placed in none of the
    person's folders, or one of theirs from before: a row exists only once its read state started from the team's,
    and when its reason goes the subscription stays theirs only if their own folders place the site."""

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    feed = models.ForeignKey("rss_feeds.Feed", related_name="+", on_delete=models.CASCADE)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        # models.py: an account holds one subscription to a site and is on one team at a time.
        unique_together = ("user", "feed")
        indexes = [models.Index(fields=["team", "feed"])]

    def __str__(self):
        return "%s keeps its own read state of %s on team %s" % (self.user_id, self.feed_id, self.team_id)


class TeamSiteTaught(models.Model):
    """When a read state of a team site began to teach the team's relevance after a time it was read only in personal
    folders: a teammate's own read state of it, or with no user the team's own read state on the account holding its
    sites. taught_since is empty while the site is read that way only in personal folders, and the moment that ended
    once it has, from which the team's profile measures how much of the site that read state read
    (apps/relevance/builder.py _recent_reading). A teammate or a team read state with no row for a site has taught all
    along, or never read it in a personal folder. Kept by the task as the team's folders change (apps/team/read_rows.py
    _settle_taught), and gone once the person no longer gets the site or the moment is past what the profile measures
    (KEPT)."""

    # models.py: how long a moment is kept: as long as the team's profile measures a site's reading
    # (apps/relevance/builder.py HABIT_DAYS), after which no story it would leave out is measured anyway.
    KEPT = datetime.timedelta(days=30)

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    user = models.ForeignKey(User, related_name="+", null=True, blank=True, on_delete=models.CASCADE)
    feed = models.ForeignKey("rss_feeds.Feed", related_name="+", on_delete=models.CASCADE)
    taught_since = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["team", "user", "feed"], name="team_site_taught_person"),
            # models.py: a unique constraint lets many rows with no user through, so the team's own has its own.
            models.UniqueConstraint(
                fields=["team", "feed"], condition=Q(user=None), name="team_site_taught_team"
            ),
        ]

    def __str__(self):
        return "%s of %s on team %s taught since %s" % (
            self.user_id or "the team",
            self.feed_id,
            self.team_id,
            self.taught_since,
        )


class TeamReadRowSettling(models.Model):
    """A team whose teammates' own read states (TeamReadRow) have still to be started from the team's or ended
    (apps/team/read_rows.py settle_read_rows). It is written in the transaction of the change that calls for it, so the
    work can't be lost to a crash after the commit, and deleted once nothing is left to do. progress_date is when a
    page last committed, which the hourly sweep reads to restart one whose task was lost (finish_left_read_rows).
    """

    team = models.OneToOneField(Team, related_name="+", on_delete=models.CASCADE)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    progress_date = models.DateTimeField(default=datetime.datetime.now)

    def __str__(self):
        return "Read rows to settle for team %s" % self.team_id


class TeamStateMove(models.Model):
    """A team handed to a new owner whose sites, read state, training, saved stories and settings are moving from the
    previous owner's account to the new owner's (apps/team/state_move.py). It is written in the hand over's
    transaction, so the move can't be lost to a crash after the commit, and goes through its phases a batch of sites at
    a time: copy, the new owner's account readied with the team's read state while teammates still read through the
    previous owner's (Team.state_user); flip, the one moment the team's subscriptions change account; settle, the
    training, saved stories and settings moved and the reads and unreads written to the previous account since its
    copy carried over; finish, after a short wait, what
    requests already under way wrote to the previous account carried over once more and the rest of it cleared. cursor
    is the last feed id the current phase has done, so a run that stops picks up after it, and progress_date when a
    batch last committed, which the hourly sweep reads to restart a move nothing has moved on."""

    PHASE_COPY = "copy"
    PHASE_FLIP = "flip"
    PHASE_SETTLE = "settle"
    PHASE_FINISH = "finish"

    team = models.OneToOneField(Team, related_name="+", on_delete=models.CASCADE)
    from_user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    to_user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    phase = models.CharField(max_length=8, default=PHASE_COPY)
    cursor = models.BigIntegerField(null=True, blank=True)
    # models.py: written by the flip: the team's sites the previous owner also files in folders of their own, which
    # they keep as their own with a copy of what the team had, and those the new owner already followed, whose
    # previous subscription the flip deleted, for counting their followers again once the move is done.
    kept_feed_ids = models.JSONField(default=list, blank=True)
    dropped_feed_ids = models.JSONField(default=list, blank=True)
    # models.py: whose accounts saved stories went to, the team's on stories the new owner had saved on their own, for
    # counting their saved stories again once the move is done.
    saver_ids = models.JSONField(default=list, blank=True)
    # models.py: when the previous owner's seat ended during the move, by leaving, by removal or by the team's lapse,
    # written in the transaction that ends it. From then on the sites they keep are theirs to read on their own account,
    # and the move carries nothing more of them, whatever seat they hold later (apps/team/state_move.py CATCH_UP_SITE).
    from_user_left_date = models.DateTimeField(null=True, blank=True)
    flipped_date = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)
    progress_date = models.DateTimeField(default=datetime.datetime.now)

    def __str__(self):
        return "State move of team %s from %s to %s (%s)" % (
            self.team_id,
            self.from_user_id,
            self.to_user_id,
            self.phase,
        )


class TeamProGrant(models.Model):
    """The Premium Pro a team gives one person on it, its owner included (apps/team/grants.py). Their Profile
    carries the real Pro flags while they hold it, so this row keeps the plan they have on their own to go back to
    when the seat or the team's plan ends. It exists exactly as long as the seat is held on an active team."""

    TIER_FREE = "free"
    TIER_TRIAL = "trial"
    TIER_PREMIUM = "premium"
    TIER_ARCHIVE = "archive"
    TIER_ARCHIVE_EXTRA = "archive_extra"
    TIER_PRO = "pro"
    # models.py: lowest first. A plan bought during the seat only ever raises own_tier along this order.
    TIER_ORDER = (TIER_FREE, TIER_TRIAL, TIER_PREMIUM, TIER_ARCHIVE, TIER_ARCHIVE_EXTRA, TIER_PRO)
    TIER_CHOICES = tuple((tier, tier) for tier in TIER_ORDER)
    PAID_TIERS = (TIER_PREMIUM, TIER_ARCHIVE, TIER_ARCHIVE_EXTRA, TIER_PRO)
    # models.py: the Profile flags (apps/profile/models.py) that hold each plan.
    TIER_FLAGS = {
        TIER_FREE: dict(
            is_premium=False, is_premium_trial=False, is_archive=False, is_archive_extra=False, is_pro=False
        ),
        TIER_TRIAL: dict(
            is_premium=True, is_premium_trial=True, is_archive=False, is_archive_extra=False, is_pro=False
        ),
        TIER_PREMIUM: dict(
            is_premium=True, is_premium_trial=False, is_archive=False, is_archive_extra=False, is_pro=False
        ),
        TIER_ARCHIVE: dict(
            is_premium=True, is_premium_trial=False, is_archive=True, is_archive_extra=False, is_pro=False
        ),
        TIER_ARCHIVE_EXTRA: dict(
            is_premium=True, is_premium_trial=False, is_archive=True, is_archive_extra=True, is_pro=False
        ),
        TIER_PRO: dict(
            is_premium=True, is_premium_trial=False, is_archive=True, is_archive_extra=False, is_pro=True
        ),
    }

    user = models.OneToOneField(User, related_name="team_pro_grant", on_delete=models.CASCADE)
    # models.py: the seat the grant came from.
    member = models.ForeignKey(TeamMember, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    own_tier = models.CharField(max_length=16, choices=TIER_CHOICES)
    own_trial_expire = models.DateTimeField(null=True, blank=True)
    # models.py: Profile.is_premium_trial when the grant began. None means the account never had a trial and
    # can still start one (Profile.start_premium_trial), which team Pro's flags would otherwise take away.
    own_premium_trial = models.BooleanField(null=True, blank=True)
    # models.py: the paid plan they had when the grant began never ends (an empty premium_expire). It goes back
    # without an end, even after a payment synced during the grant gave premium_expire a date.
    own_lifetime = models.BooleanField(null=True, blank=True)
    # models.py: for a team's owner, when the plan they have on their own ends, as their premium_expire said when the
    # grant began and moved by a credit given since (record_own_credit). Their premium_expire follows the team's
    # paid period while they own it (apps/team/billing.py), so it can't say. Empty for a teammate, whose
    # premium_expire the team never touches.
    own_premium_expire = models.DateTimeField(null=True, blank=True)
    granted_date = models.DateTimeField(default=datetime.datetime.now)

    def __str__(self):
        return "Team Pro for %s (own %s)" % (self.user_id, self.own_tier)

    @classmethod
    def tier_of(cls, profile):
        if profile.is_pro:
            return cls.TIER_PRO
        if profile.is_archive:
            return cls.TIER_ARCHIVE_EXTRA if profile.is_archive_extra else cls.TIER_ARCHIVE
        if profile.is_premium:
            return cls.TIER_TRIAL if profile.is_premium_trial else cls.TIER_PREMIUM
        return cls.TIER_FREE

    def own_flags(self):
        """The Profile flags of the plan this person has on their own, for code that compares a payment with it."""
        return SimpleNamespace(**self.TIER_FLAGS[self.own_tier])

    def own_plan_on(self, premium_expire, date):
        """The plan this person is on by themselves on a date: their tier while premium_expire, when the plan they
        have on their own ends, covers it, their trial while it runs, and otherwise free."""
        if self.own_tier in self.PAID_TIERS and (
            self.own_lifetime or premium_expire is None or premium_expire > date
        ):
            return self.own_tier
        if self.own_tier == self.TIER_TRIAL and self.own_trial_expire and self.own_trial_expire > date:
            return self.TIER_TRIAL
        return self.TIER_FREE

    def record_own_plan(self, tier, downgrade_extra=False):
        """The person bought, renewed or was given a plan of their own while holding team Pro. It can only raise
        the tier they go back to, except that a confirmed switch from Archive Extra to Archive lowers it, as in
        Profile.activate_archive. Returns True when the tier changed."""
        with transaction.atomic():
            grant = TeamProGrant.objects.select_for_update().filter(pk=self.pk).first()
            if not grant:
                return False
            if downgrade_extra and tier == self.TIER_ARCHIVE and grant.own_tier == self.TIER_ARCHIVE_EXTRA:
                own_tier = self.TIER_ARCHIVE
            elif self.TIER_ORDER.index(tier) > self.TIER_ORDER.index(grant.own_tier):
                own_tier = tier
            else:
                return False
            # models.py: a plan bought or given during the grant has an end of its own.
            TeamProGrant.objects.filter(pk=self.pk).update(own_tier=own_tier, own_lifetime=False)
        self.own_tier = own_tier
        self.own_lifetime = False
        logging.user(self.user, "~FMTeam Pro: own plan is now %s" % own_tier)
        return True

    def record_own_credit(self, days):
        """A credit of days given to a team's owner while they hold team Pro (Profile.extend_premium_by_days) moves
        the end of the plan they have on their own. A teammate's end is their premium_expire, which the credit
        moves itself."""
        if not TeamMember.objects.filter(pk=self.member_id, role=TeamMember.ROLE_OWNER).exists():
            return
        with transaction.atomic():
            grant = TeamProGrant.objects.select_for_update().filter(pk=self.pk).first()
            if not grant:
                return
            now = datetime.datetime.now()
            own_premium_expire = max(grant.own_premium_expire or now, now) + datetime.timedelta(days=days)
            TeamProGrant.objects.filter(pk=self.pk).update(own_premium_expire=own_premium_expire)
        self.own_premium_expire = own_premium_expire

    def record_own_plan_ended(self):
        """A plan of the person's own expired or was cancelled while they held team Pro."""
        TeamProGrant.objects.filter(pk=self.pk).update(own_tier=self.TIER_FREE, own_trial_expire=None)
        self.own_tier = self.TIER_FREE
        self.own_trial_expire = None
        logging.user(self.user, "~FMTeam Pro: own plan ended, now free")


class TeamRateAgreement(models.Model):
    """An account agreeing, in the team dialog before Stripe Checkout, to a team plan's rates and to the most people
    the team may hold, its maximum team size, owner included (apps/team/stripe_billing.py team_checkout). It keeps
    both team plans' rates as they were shown, so it says who agreed to what and when. The first payment made through
    that checkout links it to the team and sets the team's seat_limit from it (apps/team/billing.py
    record_team_payment), and its rate version is the one the team is billed at from that payment on (Team.rate_version).
    Billing reads nothing else of it: a month is billed at the rates in force for it (apps/team/rates.py)."""

    # models.py: a plain id and the name it had, so the record outlives the account.
    user_id = models.IntegerField(db_index=True)
    username = models.CharField(max_length=150)
    team = models.ForeignKey(
        Team, related_name="rate_agreements", null=True, blank=True, on_delete=models.SET_NULL
    )
    plan = models.CharField(max_length=32, choices=Team.PLAN_CHOICES)
    rate_version = models.PositiveSmallIntegerField()
    team_base_cents = models.PositiveIntegerField()
    team_teammate_cents = models.PositiveIntegerField()
    enterprise_base_cents = models.PositiveIntegerField()
    enterprise_teammate_cents = models.PositiveIntegerField()
    seat_limit = models.PositiveIntegerField()
    agreed_date = models.DateTimeField(default=datetime.datetime.now)
    checkout_session_id = models.TextField(null=True, blank=True)

    @classmethod
    def record(cls, user, plan, seat_limit, version):
        """The account agrees to plan at rate version, the one offered now, with a maximum team size of seat_limit."""
        # models.py: apps/team/rates.py imports this module.
        from apps.team.rates import RATE_VERSIONS

        rates = RATE_VERSIONS[version]
        team_rates, enterprise_rates = rates.of(Team.PLAN_TEAM), rates.of(Team.PLAN_TEAM_ENTERPRISE)
        return cls.objects.create(
            user_id=user.pk,
            username=user.username,
            plan=plan,
            rate_version=rates.version,
            team_base_cents=team_rates.base_cents,
            team_teammate_cents=team_rates.teammate_cents,
            enterprise_base_cents=enterprise_rates.base_cents,
            enterprise_teammate_cents=enterprise_rates.teammate_cents,
            seat_limit=seat_limit,
        )


class TeamBillingMonth(models.Model):
    """A span: the part of one calendar month in UTC (apps/team/months.py) that one owner's subscription paid the team's
    base for. It runs from span_start, the later of the month's 1st and when that subscription began billing the team
    (Team.billed_since), to span_end, the next 1st, or the moment another subscription began billing it, as a new
    owner's does on a hand over. The teammates who read during a span are billed once for it, to its payer, at the
    rates in force for the month and the plan the span ends on, which a switch between the team plans inside it
    changes. Only apps/team/billing.py record_team_payment writes one, for a payment Stripe confirmed, so no span opens
    without a paid base and a comp has none."""

    STATUS_OPEN = "open"
    STATUS_BILLED = "billed"
    STATUS_WAIVED = "waived"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = (
        (STATUS_OPEN, "Open"),
        (STATUS_BILLED, "Billed"),
        (STATUS_WAIVED, "Waived"),
        (STATUS_FAILED, "Failed, for staff to settle"),
    )

    team = models.ForeignKey(Team, related_name="billing_months", on_delete=models.CASCADE)
    span_start = models.DateTimeField()
    span_end = models.DateTimeField()
    # models.py: the owner whose subscription paid for the span, as a plain id so the record outlives the account, and
    # that subscription (Team.billing_reference). The payer is never billed as one of the span's teammates.
    payer_id = models.IntegerField()
    billing_reference = models.TextField()
    plan = models.CharField(max_length=32, choices=Team.PLAN_CHOICES)
    # models.py: open until its teammates are billed, which a span whose teammates come to less than a dollar is too,
    # with nothing charged, or until the payment for its base is taken back by a full refund or a dispute, which
    # waives it (apps/team/month_bill.py). One Stripe still refuses to bill days after it ended is failed: tried no
    # more, with what it comes to kept for staff, who bill it by hand, set it open to be tried again, or waive it. A
    # span is billed once, so whatever bills it acts only on an open one.
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_OPEN)
    # models.py: the rate version in force for the span's month as it opened, which its teammates are billed at
    # (apps/team/billing.py _open_span), empty on a span opened before spans kept it. Then what billing the span's
    # teammates writes: the rate version and teammate cents it billed at (apps/team/rates.py), how many teammates and
    # the cents charged for them, or for a failed span the cents it comes to, the Stripe invoice and invoice item that
    # carry the charge, and when. Empty while it is open.
    rate_version = models.PositiveSmallIntegerField(null=True, blank=True)
    teammate_cents = models.PositiveIntegerField(null=True, blank=True)
    teammates = models.PositiveIntegerField(null=True, blank=True)
    teammates_cents = models.PositiveIntegerField(null=True, blank=True)
    stripe_invoice_id = models.TextField(null=True, blank=True)
    stripe_item_id = models.TextField(null=True, blank=True)
    billed_date = models.DateTimeField(null=True, blank=True)
    # models.py: each teammate billed, for the receipt: user_id, username, the seconds they held a seat inside the
    # span, those seconds as [start, end] Unix times, and their cents before the total was rounded down
    # (apps/team/month_bill.py span_bill). Empty while it is open.
    shares = models.JSONField(null=True, blank=True)
    # models.py: when staff were told of a failed span, empty until the notice is queued, so the hourly task sends one
    # whose queueing failed (apps/team/month_bill.py tell_staff_of_failed_spans).
    staff_told_date = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team", "span_start"], name="team_billing_month_one_span_per_start"
            ),
        ]
        indexes = [
            # models.py: Stripe's invoice.created, sent for every subscription's invoices, asks for a subscription's
            # open spans before the webhook answers, and the hourly backstop for the open spans that have ended
            # (apps/team/month_bill.py). Only open spans are looked up, and they are few.
            models.Index(
                fields=["billing_reference"], condition=Q(status="open"), name="team_billing_month_open_ref"
            ),
            models.Index(fields=["span_end"], condition=Q(status="open"), name="team_billing_month_open_end"),
            # models.py: and each hour for the failed spans staff haven't been told of, which are fewer still.
            models.Index(
                fields=["span_end"],
                condition=Q(status="failed", staff_told_date=None),
                name="team_billing_month_untold",
            ),
        ]

    def __str__(self):
        return "Span of team %s from %s to %s paid by %s (%s)" % (
            self.team_id,
            self.span_start,
            self.span_end,
            self.payer_id,
            self.status,
        )


class TeamSeatStint(models.Model):
    """A time someone held a seat on the team while it was active, from start_date to end_date, empty while they hold
    it, so a span's share of a teammate counts only the time they had a seat (TeamBillingMonth). A stint opens when the
    team starts, for its owner (Team.create_team), and when someone joins (TeamInvite.accept), and closes when their
    seat ends (TeamMember.mark_removed). A lapse closes every open stint and a revival opens a new one for each seat
    (apps/team/grants.py deactivate_team, activate_team), so days the team was off count for nobody. Leaving and coming
    back makes a stint for each time. The owner has stints like everyone; a span never bills its payer, and a hand over
    changes no stint."""

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    # models.py: a plain id, so the record outlives the account.
    user_id = models.IntegerField()
    start_date = models.DateTimeField()
    end_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # models.py: a seat is held once at a time, so a stint never opens beside one still open.
            models.UniqueConstraint(
                fields=["team", "user_id"], condition=Q(end_date=None), name="team_seat_stint_one_open"
            ),
        ]

    def __str__(self):
        return "%s held a seat on %s from %s to %s" % (
            self.user_id,
            self.team_id,
            self.start_date,
            self.end_date,
        )

    @classmethod
    def open_seat(cls, team_id, user_id):
        """Someone takes a seat now, or the team comes back with them on it, by the clock team billing reads
        (apps/team/months.py). Call it under the team row lock, as every seat change is made. A stint already open goes
        on as it is."""
        if not cls.objects.filter(team_id=team_id, user_id=user_id, end_date=None).exists():
            cls.objects.create(
                team_id=team_id, user_id=user_id, start_date=months.as_datetime(months.now_unix())
            )

    @classmethod
    def close_seats(cls, team_id, user_id=None):
        """The seat of user_id ends now, or with no user_id the team lapses with everyone on it, by the clock team
        billing reads. Call it under the team row lock."""
        stints = cls.objects.filter(team_id=team_id, end_date=None)
        if user_id is not None:
            stints = stints.filter(user_id=user_id)
        stints.update(end_date=months.as_datetime(months.now_unix()))


class TeamMonthlyReader(models.Model):
    """A teammate who read at least one story while on the team, on its sites or their own, in a span of the team's
    billing (TeamBillingMonth), and so is billed for that span. A span is keyed by its start, the later of its calendar
    month's 1st in UTC and when the subscription billing the team began billing it (apps/team/months.py span_start); a
    comp's month and the part of a month before a team's first payment are keyed by the 1st and belong to no paid span.
    Written once per teammate and span, on their first read in it (apps/team/accounts.py TeamAccounts.note_reading),
    and kept when they leave or delete their account, so their share of the span is still billed. The owner, who pays
    for the span, has none."""

    team = models.ForeignKey(Team, related_name="monthly_readers", on_delete=models.CASCADE)
    # models.py: a plain id and the name it had, so the record outlives the account and the receipt can name them.
    user_id = models.IntegerField()
    username = models.CharField(max_length=150)
    span_start = models.DateTimeField()
    first_read_date = models.DateTimeField()

    class Meta:
        constraints = [
            # models.py: a teammate is one reader of a span however many of their first reads land at once.
            models.UniqueConstraint(
                fields=["team", "user_id", "span_start"], name="team_monthly_reader_once_per_span"
            ),
        ]

    def __str__(self):
        return "%s read on %s in the span from %s, first at %s" % (
            self.username,
            self.team_id,
            self.span_start,
            self.first_read_date,
        )


class TeamCharge(models.Model):
    """A Stripe charge that paid for anything of a team's: a base, a switch between the team plans, a month's
    teammates on an invoice of their own, or the first invoice of the owner's own plan after a switch down, which
    carries the team's last month. Its payment row (apps/profile/models.py PaymentHistory) is the one row of the charge,
    found by the charge's id, whatever else was charged that day (apps/team/payments.py record_team_charge). This keeps
    the lines of the invoice it paid in cents, which the row's whole dollars can't, for the receipt
    (apps/profile/views.py invoice). What the lines come to less charged_cents was paid from the account's Stripe
    balance, or brought forward to it."""

    payment = models.OneToOneField(
        "profile.PaymentHistory", related_name="team_charge", on_delete=models.CASCADE
    )
    charge_id = models.CharField(max_length=100, unique=True)
    invoice_id = models.CharField(max_length=100)
    # models.py: the subscription the invoice was for, or None for an invoice of the teammates' own.
    subscription_id = models.CharField(max_length=100, null=True, blank=True)
    charged_cents = models.IntegerField()
    # models.py: how much of the charge was refunded in all, in cents, kept once staff refunded its unused share
    # (apps/team/stripe_billing.py refund_unused_share), which marks its row refunded though part of it is left, so its
    # receipt says how much went back without asking Stripe. None for any other charge, whose row is refunded only when
    # all of it was.
    refunded_cents = models.IntegerField(null=True, blank=True)
    # models.py: each line of the invoice as {"kind", "plan", "cents", "start", "end", "span", "description"}: kind
    # "plan" for a line of a plan's price, "teammates" for a span's line (apps/team/month_bill.py), with span its key,
    # and "other" for any other line; start and end are the line's period as Unix times.
    lines = models.JSONField(default=list)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [
            # models.py: the owner's team dialog asks for the newest charge of the subscription billing the team
            # (apps/team/client_billing.py subscription_charges), so one subscription's charges are found without
            # reading every team's.
            models.Index(fields=["subscription_id"], name="team_charge_subscription"),
        ]

    def __str__(self):
        return "Team charge %s of %s cents on %s" % (self.charge_id, self.charged_cents, self.invoice_id)

    @property
    def balance_cents(self):
        """What the account's Stripe balance paid toward the invoice, below zero, or what it brought forward to it from
        an invoice too small to charge, above zero."""
        return self.charged_cents - sum(line["cents"] for line in self.lines)


class TeamOwnPlanCredit(models.Model):
    """A plan of a team owner's own that Stripe billed, ended at once when their team's subscription began billing,
    with the unused part of its period credited to their Stripe balance (apps/team/renewals.py). Its payment rows are
    then made to end where it ended, which reads its invoices from Stripe (apps/team/payments.py
    own_plan_turned_to_credit). This records that work until it is done: a read Stripe refuses leaves it unsettled for
    the hourly TeamProGrants to finish, and settled_date is set only once the rows are right."""

    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    subscription_id = models.CharField(max_length=100, unique=True)
    ended_date = models.DateTimeField()
    settled_date = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [
            # models.py: the hourly TeamProGrants looks only for the few not settled yet.
            models.Index(
                fields=["created_date"], condition=Q(settled_date=None), name="team_own_plan_credit_unsettled"
            ),
        ]

    def __str__(self):
        return "Own plan %s of %s ended as credit at %s, settled %s" % (
            self.subscription_id,
            self.user_id,
            self.ended_date,
            self.settled_date,
        )


class TeamHandOverRefund(models.Model):
    """What a team's old owner gets back of the base they paid through Stripe for the rest of the month the team was
    handed over in: a refund to the cards that paid it, and a credit on their Stripe balance for what their account
    credit paid (apps/team/billing.py settle_former_owners_plan). One for each hand over of a team Stripe billed, written
    by the first try, so a task delivered again finds it. A try that Stripe failed before anything went back leaves it
    waiting, and the hourly TeamProGrants tries it again (retry_hand_over_refunds) until a day from the hand over, when
    it goes to staff. Only a try that claimed it, by moving it from waiting to settling in one conditional update, asks
    Stripe for anything, so two tries never both give it back."""

    STATUS_WAITING = "waiting"
    STATUS_SETTLING = "settling"
    STATUS_SETTLED = "settled"
    STATUS_STAFF = "staff"
    STATUS_CHOICES = (
        (STATUS_WAITING, "Waiting for the next try"),
        (STATUS_SETTLING, "Being tried now"),
        (STATUS_SETTLED, "Settled"),
        (STATUS_STAFF, "Left to staff"),
    )

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    # models.py: the old owner, and the subscription they paid for the team with until the hand over.
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    reference = models.CharField(max_length=100)
    handed_over_date = models.DateTimeField()
    # models.py: settled once a try gave back what it could, all of it or part with staff told of the rest; left to
    # staff once it failed for a day before anything went back, or a try stopped part way, as when its worker restarted.
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_WAITING)
    tries = models.PositiveIntegerField(default=0)
    # models.py: Stripe's answer to the last try that failed, which staff are told when they take it over.
    error = models.TextField(null=True, blank=True)
    claimed_date = models.DateTimeField(null=True, blank=True)
    settled_date = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        constraints = [
            # models.py: a team is handed over once at a moment, so every delivery of its settle task finds one record.
            models.UniqueConstraint(fields=["team", "handed_over_date"], name="team_hand_over_refund_once"),
        ]
        indexes = [
            # models.py: the hourly TeamProGrants looks only for the few still waiting or being tried.
            models.Index(
                fields=["created_date"],
                condition=Q(status__in=("waiting", "settling")),
                name="team_hand_over_refund_open",
            ),
        ]

    def __str__(self):
        return "Refund of %s for handing team %s over at %s (%s, %s tries)" % (
            self.user_id,
            self.team_id,
            self.handed_over_date,
            self.status,
            self.tries,
        )


class TeamShareRefund(models.Model):
    """A staff refund of the unused share of a team's latest charge (apps/team/stripe_billing.py refund_unused_share),
    one for each charge. The amount is decided once and committed here before Stripe is asked, and Stripe is asked for
    that amount with a key named for this record, so a press interrupted anywhere is finished by the next press, never
    refunded twice: with the refund Stripe made for the record, or else with the first press's amount for a day from
    created_date, as long as Stripe keeps the key, and only while the team is still active, owned by user and billed by
    subscription_id. A record a day old that Stripe never refunded is dropped, and the press decides afresh
    (apps/team/stripe_billing.py SHARE_REFUND_KEPT_FOR); one whose team changed hands or ended is dropped, and nothing
    more is refunded (_kept_share_refund_lapsed). Once the refund and the end of the team
    have committed, the team's own subscription, the one that made the charge, stops renewing, which every staff press
    on the charge and the hourly TeamProGrants try until Stripe confirms it (stop_share_refund_renewals)."""

    STATUS_ASKED = "asked"
    STATUS_REFUNDED = "refunded"
    STATUS_CHOICES = (
        (STATUS_ASKED, "Decided, Stripe asked or about to be"),
        (STATUS_REFUNDED, "Refunded and the team ended"),
    )

    team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    # models.py: the team's owner, whose charge it was.
    user = models.ForeignKey(User, related_name="+", on_delete=models.CASCADE)
    charge_id = models.CharField(max_length=100, unique=True)
    # models.py: the team's own subscription, which made the charge, and the only one this stops.
    subscription_id = models.CharField(max_length=100)
    # models.py: the cents the first press decided to refund, and what Stripe had refunded of the charge before it.
    cents = models.IntegerField()
    refunded_before = models.IntegerField(default=0)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ASKED)
    refund_id = models.CharField(max_length=100, null=True, blank=True)
    refunded_date = models.DateTimeField(null=True, blank=True)
    # models.py: when Stripe confirmed the subscription won't renew; None until it has.
    renewal_stopped_date = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        indexes = [
            # models.py: the hourly TeamProGrants looks only for the few refunded whose renewal isn't confirmed off.
            models.Index(
                fields=["created_date"],
                condition=Q(status="refunded", renewal_stopped_date__isnull=True),
                name="team_share_refund_renewing",
            ),
        ]

    def __str__(self):
        return "Refund of %s cents of charge %s of team %s (%s)" % (
            self.cents,
            self.charge_id,
            self.team_id,
            self.status,
        )


def profile_photos(user_ids):
    """The profile photo each of these accounts chose, by user id, for the teammates in the team dialog. An account
    that never chose one is left out, so the dialog draws its own placeholder rather than the default photo.
    """
    # models.py: apps.social imports apps.profile, which imports this module.
    from apps.social.models import MSocialProfile

    photos = {}
    for profile in MSocialProfile.objects.filter(user_id__in=user_ids).only("user_id", "photo_url"):
        if profile.photo_url:
            photos[profile.user_id] = (
                "https:" + profile.photo_url if profile.photo_url.startswith("//") else profile.photo_url
            )
    return photos


def one_line(text):
    """An email subject has to be one line, or Django refuses to send it. Team names are checked for line breaks
    when saved (apps/team/views.py); this keeps a subject one line whatever it was built from."""
    return " ".join(text.splitlines())


def team_pro_grant(user):
    """The Premium Pro this account holds from a team, or None. apps/profile reads it here, where it can
    without importing apps/team/grants.py."""
    return TeamProGrant.objects.filter(user=user).first()


def active_team(user):
    """The one team this account holds a seat on while that team is active, or None when it is on no team or its team
    is inactive: one query, the seat with its team (TeamMember.active_membership)."""
    membership = TeamMember.active_membership(user)
    if not membership or membership.team.status != Team.STATUS_ACTIVE:
        return None
    return membership.team


def team_owner_id(user):
    """The user id this account's team usage falls under: the owner of the one team it is active on, which is
    its own id when it owns the team, or None when it is on no team or its team is inactive."""
    team = active_team(user)
    return team.owner_id if team else None


def _earlier_seats(team_activities, seats, since):
    """A seat row is reused when someone rejoins (TeamInvite.accept), so its dates cover only their latest stint.
    Each rejoin keeps the stint before it on its member_joined activity. These are the earlier stints that ended
    after since, for the seats that started after it."""
    rejoined = [user_id for user_id, joined_date, _ in seats if joined_date > since]
    if not rejoined:
        return []
    joins = team_activities.filter(action="member_joined", actor_id__in=rejoined, created_date__gt=since)
    earlier = []
    for user_id, details in joins.values_list("actor_id", "details"):
        if "earlier_seat" not in details:
            continue
        joined_date, removed_date = (
            datetime.datetime.fromisoformat(date) for date in details["earlier_seat"]
        )
        if removed_date > since:
            earlier.append((user_id, joined_date, removed_date))
    return earlier


class TeamScope:
    """Whose usage counts as one active team's. A team is one Premium Pro account that up to ten people use, so
    everything Pro meters is one allowance for the team, counted against its owner: the owner's usage always,
    and each teammate's for the time they held a seat. Usage rows keep the user id of whoever used it, which is
    the per teammate breakdown."""

    def __init__(self, team_id, team_name, owner_id, owner_timezone, seats):
        self.team_id = team_id
        self.team_name = team_name
        self.owner_id = owner_id
        self.owner_timezone = owner_timezone
        # models.py: (user_id, joined_date, removed_date) of every seat on the team but the owner's, held or ended.
        self.seats = seats

    @property
    def member_ids(self):
        """The owner and everyone holding a seat now."""
        return [self.owner_id] + [user_id for user_id, _, removed_date in self.seats if removed_date is None]

    def windows(self, since):
        """(user_id, from, until) for each account whose usage since a moment is the team's. The owner's counts
        throughout, so its from and until are None."""
        seats = [seat for seat in self.seats if seat[2] is None or seat[2] > since]
        earlier = _earlier_seats(TeamActivity.objects.filter(team_id=self.team_id), seats, since)
        return [(self.owner_id, None, None)] + seats + earlier


def team_scope(user):
    """Whose usage counts with this account's (TeamScope), in one query, or None when it is on no active team so
    a caller counts the account alone. Everyone on an active team carries the Pro flags, so other accounts skip
    the lookup."""
    if not user.profile.is_pro:
        return None
    rows = list(
        TeamMember.objects.filter(
            team__members__user_id=user.pk,
            team__members__status=TeamMember.STATUS_ACTIVE,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
        ).values_list(
            "team_id",
            "team__name",
            "team__owner_id",
            "team__owner__profile__timezone",
            "user_id",
            "joined_date",
            "removed_date",
        )
    )
    if not rows:
        return None
    team_id, team_name, owner_id, owner_timezone = rows[0][:4]
    seats = [row[4:] for row in rows if row[4] != owner_id]
    return TeamScope(team_id, team_name, owner_id, owner_timezone, seats)


def team_plan_fields(profile):
    """The team plan an account is on, for every client's profile payload (Profile.canonical and
    templates/base.html), where an owner and a teammate otherwise both look like Premium Pro. Owners and
    teammates alike get the plan and their role; only the owner gets the billing provider, "stripe" or "comp", the paid
    through date, as a Unix time, and the plan a switch down moves them to on that date. While the owner's request to
    hand the team over waits (Team.request_transfer), everyone gets who was asked, when it runs out, as a Unix time,
    whether they are the one asked, and what the new owner pays from the day they pay, in cents, 0 for a comp, with the
    rate version and maximum team size their checkout posts, None and the team's size for a comp
    (apps/team/client_billing.py transfer_terms). Each is None for an account
    on no active team. Every account, on a team or not, gets the rates team plans are sold at now (team_rates) and the
    web address where they are bought and managed (team_plans_url), which cost no query. The owner of a team that is no
    longer active, while they carry the Pro flags, also gets the plan it had as team_owned_inactive_plan, which nobody
    else gets at all, since buying it again brings the team back (apps/team/billing.py record_team_payment). Everyone
    on an active team carries the Pro flags, so other accounts skip the lookup, and the rest take one query.
    """
    # models.py: apps/team/client_billing.py imports this module.
    from apps.team.client_billing import offered_rates_canonical, team_plans_url, transfer_terms

    fields = dict(
        team_plan=None,
        team_role=None,
        team_billing_provider=None,
        team_paid_through=None,
        team_pending_plan=None,
        team_pending_owner=None,
        team_transfer_expire_date=None,
        team_is_pending_owner=None,
        team_transfer_base_cents=None,
        team_transfer_teammate_cents=None,
        team_transfer_seat_limit=None,
        team_transfer_rate_version=None,
        team_rates=offered_rates_canonical(),
        team_plans_url=team_plans_url(owns_active_team=False),
    )
    if not profile.is_pro:
        return fields
    seat = (
        TeamMember.objects.filter(user_id=profile.user_id, status=TeamMember.STATUS_ACTIVE)
        .filter(Q(team__status=Team.STATUS_ACTIVE) | Q(role=TeamMember.ROLE_OWNER))
        .values(
            "role",
            "team__status",
            "team__plan",
            "team__seat_limit",
            "team__billing_provider",
            "team__paid_through",
            "team__pending_plan",
            "team__pending_owner_id",
            "team__pending_owner__username",
            "team__transfer_requested_date",
        )
        .first()
    )
    if not seat:
        return fields
    if seat["team__status"] != Team.STATUS_ACTIVE:
        fields["team_owned_inactive_plan"] = seat["team__plan"]
        return fields
    fields.update(
        team_plan=seat["team__plan"],
        team_role=TeamMember.ROLE_OWNER if seat["role"] == TeamMember.ROLE_OWNER else TeamMember.ROLE_MEMBER,
    )
    # models.py: the team as this query read it, so the request is judged by Team's own rules.
    team = Team(
        plan=seat["team__plan"],
        seat_limit=seat["team__seat_limit"],
        billing_provider=seat["team__billing_provider"],
        paid_through=seat["team__paid_through"],
        pending_owner_id=seat["team__pending_owner_id"],
        transfer_requested_date=seat["team__transfer_requested_date"],
    )
    expire_date = team.transfer_expire_date
    if expire_date and expire_date > datetime.datetime.now():
        terms = transfer_terms(team)
        fields.update(
            team_pending_owner=seat["team__pending_owner__username"],
            team_transfer_expire_date=int(expire_date.strftime("%s")),
            team_is_pending_owner=team.pending_owner_id == profile.user_id,
            team_transfer_base_cents=terms["base_cents"],
            team_transfer_teammate_cents=terms["teammate_cents"],
            team_transfer_seat_limit=terms["seat_limit"],
            team_transfer_rate_version=terms["rate_version"],
        )
    paid_through = seat["team__paid_through"]
    fields.update(
        team_billing_provider=seat["team__billing_provider"],
        team_paid_through=int(paid_through.strftime("%s")) if paid_through else None,
        team_pending_plan=seat["team__pending_plan"],
        team_plans_url=team_plans_url(owns_active_team=True),
    )
    return fields


def usage_query(scope, user_id, since, date_field):
    """A Mongo query for the usage rows that count against an allowance from a moment on: one account's, or
    with a TeamScope everyone's on its team, each in their own window. Rows keep the user in user_id and their
    date in date_field."""
    if not scope:
        return {"user_id": user_id}
    clauses = []
    for window_user_id, start, end in scope.windows(since):
        clause = {"user_id": window_user_id}
        dates = {}
        if start:
            dates["$gte"] = start
        if end:
            dates["$lt"] = end
        if dates:
            clause[date_field] = dates
        clauses.append(clause)
    return {"$or": clauses}
