import base64
import calendar
import copy
import datetime
import re
import smtplib
import threading
import time
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import dateutil.parser
import paypalrestsdk
import stripe
from dateutil.relativedelta import relativedelta
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.cache.backends.locmem import LocMemCache
from django.core.mail import EmailMultiAlternatives
from django.db import DatabaseError, connection, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import dateformat

from apps.archive_assistant.models import MArchiveAssistantUsage
from apps.ask_ai.models import MAITranscriptionUsage, MAskAIUsage
from apps.ask_ai.usage import AskAIUsageTracker, TranscriptionUsageTracker
from apps.feed_import.models import OPMLImporter
from apps.listen.models import MListenUsage
from apps.listen.usage import ListenUsageTracker
from apps.profile import apple_notifications
from apps.profile import models as profile_models
from apps.profile import views as profile_views
from apps.profile.apple_subscriptions import apply_verified_apple_transaction
from apps.profile.fake_app_store import FakeAppStore
from apps.profile.models import (
    GooglePlayIds,
    MGiftCode,
    MRedeemedCode,
    MReferral,
    PaymentHistory,
    PaypalIds,
    Profile,
    StripeIds,
    stripe_subscription_updated,
)
from apps.profile.tasks import (
    EmailNewPremium,
    EmailNewPremiumPro,
    EmailNewPremiumTrial,
    EmailReferralCredit,
    EmailStaffNotification,
    EmailStaffPremiumUpgrade,
    PremiumExpire,
)
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.reader.tasks import MaintainFeedSubscriptions
from apps.rss_feeds.models import Feed
from apps.rss_feeds.tasks import ScheduleImmediateFetches, SchedulePremiumSetup
from apps.social.models import MSocialProfile
from apps.statistics.models import MStatistics
from apps.team import credits as team_credits
from apps.team import months, rates, read_rows, state_move, stripe_billing
from apps.team.accounts import site_accounts
from apps.team.billing import record_team_payment, start_comp_team
from apps.team.grants import activate_team, deactivate_team, release_team_pro
from apps.team.models import (
    Team,
    TeamActivity,
    TeamBillingMonth,
    TeamInvite,
    TeamMember,
    TeamProGrant,
    TeamRateAgreement,
    TeamSeatStint,
    team_owner_id,
    team_scope,
)
from apps.team.rates import PlanRates, RateVersion
from apps.team.tasks import (
    BillTeamMonth,
    ClearTeamFromAccount,
    DeleteTeamStoryState,
    EmailTeamFormerOwner,
    EmailTeamNewOwner,
    EmailTeamPlanEnded,
    EmailTeamTransferRequested,
    EmailTeamWelcome,
    FinishTeamMove,
    IndexTeamSitesForSearch,
    MoveTeamFolderPaths,
    MoveTeamState,
    PostTeamSlackMention,
    RecountTeamSites,
    ReleaseTeamStoryState,
    SendTeamInviteEmail,
    SendTeamNotice,
    SettleHandOver,
    SettleOwnPlanOnJoin,
    SettleTeamParking,
    SettleTeamReadRows,
    SetUpTeamSites,
    StopRenewalsMadeBefore,
    SyncTeamNotificationMarkers,
    TeamOwnerSeen,
    TeamProGrants,
)
from apps.webfeed.models import MWebFeedConfig
from utils import json_functions as json
from utils import urlnorm

# apps/team/tests.py: the Profile flags of each plan, written out here so the tests don't read them from the code
# under test.
PLANS = {
    "free": dict(
        is_premium=False, is_premium_trial=False, is_archive=False, is_archive_extra=False, is_pro=False
    ),
    "trial": dict(
        is_premium=True, is_premium_trial=True, is_archive=False, is_archive_extra=False, is_pro=False
    ),
    "premium": dict(
        is_premium=True, is_premium_trial=False, is_archive=False, is_archive_extra=False, is_pro=False
    ),
    "archive": dict(
        is_premium=True, is_premium_trial=False, is_archive=True, is_archive_extra=False, is_pro=False
    ),
    "archive_extra": dict(
        is_premium=True, is_premium_trial=False, is_archive=True, is_archive_extra=True, is_pro=False
    ),
    "pro": dict(
        is_premium=True, is_premium_trial=False, is_archive=True, is_archive_extra=False, is_pro=True
    ),
}


def utc_time(year, month, day, hour=0, minute=0):
    """apps/team/tests.py: a moment on the UTC calendar, as a Unix time."""
    return int(datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.timezone.utc).timestamp())


class TeamClientMixin:
    def setUp(self):
        super().setUp()
        # apps/team/tests.py: the teammates who read in a month, which the owner's credits are sized by
        # (apps/team/credits.py), are kept in a cache of this test's own, emptied first, so no test reads what another
        # test or the dev server kept for a team id they share.
        credits_cache = LocMemCache("team-credits-%s" % id(self), {})
        credits_cache.clear()
        self.patch(team_credits, "cache", new=credits_cache)
        # apps/team/tests.py: Celery doesn't run tasks eagerly in tests (test_settings.py's CELERY_ALWAYS_EAGER
        # isn't a name this Celery reads), so the invite email task runs in place and every other dispatch is
        # kept off the dev broker.
        self.invite_email_task = self.patch(
            SendTeamInviteEmail, "delay", side_effect=lambda invite_id: SendTeamInviteEmail(invite_id)
        )
        # apps/team/tests.py: apply runs a task's retries in place too, and get() raises what its last try raised.
        for task in (
            SettleOwnPlanOnJoin,
            EmailTeamPlanEnded,
            StopRenewalsMadeBefore,
            EmailTeamTransferRequested,
            EmailTeamNewOwner,
            EmailTeamFormerOwner,
            MoveTeamFolderPaths,
            RecountTeamSites,
            SetUpTeamSites,
            FinishTeamMove,
            ClearTeamFromAccount,
            ReleaseTeamStoryState,
            DeleteTeamStoryState,
            SettleTeamParking,
            SettleTeamReadRows,
            MoveTeamState,
            SyncTeamNotificationMarkers,
            SendTeamNotice,
            PostTeamSlackMention,
        ):
            self.patch(task, "delay", side_effect=lambda task=task, **kwargs: task.apply(kwargs=kwargs).get())
        # apps/team/tests.py: a hand over's move of the team's state runs through in place, its finish waiting for
        # nothing (apps/team/state_move.py), so nothing of it is queued for later.
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(0))
        self.patch(MoveTeamState, "apply_async")
        # apps/team/tests.py: and so does a return to shared of sites teammates read on their own, its catch up waiting
        # for nothing (apps/team/read_rows.py). A catch up queues another only for a return that came while it ran, so
        # one queued from a few nested ones is a settle that would queue itself for ever, and fails the test.
        self.patch(read_rows, "RETURN_CATCH_UP", new=datetime.timedelta(0))
        self.settle_depth = 0

        def settle_in_place(kwargs=None, **options):
            self.settle_depth += 1
            try:
                if self.settle_depth > 3:
                    raise AssertionError("settling a team's own read states queued itself again and again")
                return SettleTeamReadRows.apply(kwargs=kwargs).get()
            finally:
                self.settle_depth -= 1

        self.patch(SettleTeamReadRows, "apply_async", side_effect=settle_in_place)
        # apps/team/tests.py: settling an old owner's subscription asks its provider, so a test that hands over a team
        # whose provider it doesn't stand in for leaves it queued (settle_hand_overs).
        self.patch(SettleHandOver, "delay")
        # apps/team/tests.py: billing a month's teammates asks Stripe some minutes on, so it stays queued, and a test
        # that stands in for Stripe runs what was queued when it chooses (apps/team/test_month_bill.py).
        self.queued_bills = self.patch(BillTeamMonth, "apply_async")
        # apps/team/tests.py: a teammate's visit after an hour away cleans up the owner's account (TeamOwnerSeen),
        # which writes to the dev server's Redis, so only a test that asks for it runs it.
        self.owner_seen = self.patch(TeamOwnerSeen, "delay")
        self.patch(EmailTeamWelcome, "delay", side_effect=lambda team_id: EmailTeamWelcome(team_id))
        # apps/team/tests.py: indexing team sites for search queues its work for the search indexer, which only a test
        # that stands in for the search index runs in place.
        self.index_for_search = self.patch(IndexTeamSitesForSearch, "delay")
        for task in (EmailNewPremiumTrial, EmailStaffPremiumUpgrade, EmailStaffNotification):
            self.patch(task, "delay")
        self.patch(SchedulePremiumSetup, "apply_async")
        self.patch(UserSubscription, "queue_new_feeds")
        self.backfill = self.patch(UserSubscription, "schedule_fetch_archive_feeds_for_user")
        # apps/team/tests.py: a site becoming active looks up similar sites with an OpenAI embedding and an
        # Elasticsearch vector search (Feed.find_similar_feeds), which no test here may reach.
        self.patch(Feed, "find_similar_feeds", return_value=[])

    def patch(self, target, attribute, **kwargs):
        patcher = patch.object(target, attribute, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def settle_hand_overs(self):
        """apps/team/tests.py: a team handed over settles its old owner's subscription in place, for a test that stands
        in for that subscription's provider."""
        self.patch(
            SettleHandOver, "delay", side_effect=lambda **kwargs: SettleHandOver.apply(kwargs=kwargs).get()
        )

    def client_for(self, user):
        client = Client(HTTP_USER_AGENT="Mozilla/5.0")
        if user:
            client.force_login(user)
        return client

    def post(self, user, path, **data):
        """apps/team/tests.py: also runs what the request queued with transaction.on_commit, as the commit at the
        end of a real request would. Django 3.1's TestCase never commits."""
        queued = len(connection.run_on_commit)
        response = self.client_for(user).post("/team/%s" % path, data)
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()
        return json.decode(response.content)

    def get(self, user, path, **data):
        return json.decode(self.client_for(user).get("/team/%s" % path, data).content)

    def create_team(self, owner, name="Newsroom"):
        """apps/team/tests.py: a team started the way staff start one, as a comp whose owner gets Premium Pro."""
        team, reason = start_comp_team(owner, name, Team.PLAN_TEAM)
        self.assertIsNone(reason)
        return team

    def add_member(self, team, user, role=TeamMember.ROLE_MEMBER):
        return TeamMember.objects.create(team=team, user=user, role=role)

    def join_link_token(self, team, manager):
        self.post(manager, "join_link", team_id=team.pk)
        return team.live_join_link().token

    def invite_tokens_from_mail(self):
        """apps/team/tests.py: each invited address and the token its email's join button carries."""
        return {
            message.to[0]: re.search(r"/team/join/([\w-]+)", message.body).group(1) for message in mail.outbox
        }

    def while_held(self, hold, other_request, during=None):
        """apps/team/tests.py: this thread opens a transaction and runs hold(), which takes a lock or writes a
        row another request needs. other_request runs in a second thread and has to wait for it; during() runs
        before this transaction commits and lets it go. Returns during's result and other_request's."""
        other_results = []

        def in_another_request():
            try:
                other_results.append(other_request())
            finally:
                connection.close()

        other_thread = threading.Thread(target=in_another_request)
        try:
            with transaction.atomic():
                hold()
                other_thread.start()
                other_thread.join(timeout=1)
                self.assertTrue(other_thread.is_alive(), "the other request went ahead without waiting")
                held_result = during() if during else None
        finally:
            other_thread.join(timeout=10)
        return held_result, other_results[0]


class Test_TeamSeats(TeamClientMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.owner = User.objects.create_user(username="deskowner", password="password")
        self.team = self.create_team(self.owner, "Newsroom")
        self.team.seat_limit = 3
        self.team.save()
        self.token = self.join_link_token(self.team, self.owner)

    def test_the_last_place_is_taken_and_the_next_join_is_refused_naming_the_owner(self):
        # Invites still waiting hold no place once they are sent, so whoever joins first takes the last one.
        self.post(self.owner, "invite", team_id=self.team.pk, emails="one@example.com, two@example.com")

        for username in ("first", "second"):
            joiner = User.objects.create_user(username=username)
            self.assertEqual(self.post(joiner, "accept_invite", token=self.token)["code"], 1)

        late = User.objects.create_user(username="late")
        response = self.post(late, "accept_invite", token=self.token)

        self.assertEqual(response["reason"], "seat_limit")
        # The owner is the one who can raise the team's maximum size.
        self.assertIn(self.owner.username, response["message"])
        self.assertEqual(self.team.active_members().count(), 3)
        self.assertFalse(TeamMember.objects.filter(team=self.team, user=late).exists())

    def test_a_removed_manager_loses_access_and_returns_only_by_a_new_invite(self):
        manager = User.objects.create_user(username="manager")
        self.add_member(self.team, manager, TeamMember.ROLE_MANAGER)

        response = self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=manager.pk)
        self.assertEqual(response["team"]["seats_used"], 1)

        self.assertIsNone(self.get(manager, "")["team"])
        self.assertEqual(self.get(manager, "activity", team_id=self.team.pk)["reason"], "not_found")
        response = self.post(manager, "invite", team_id=self.team.pk, emails="friend@example.com")
        self.assertEqual(response["reason"], "not_found")
        self.assertEqual(self.post(manager, "accept_invite", token=self.token)["reason"], "removed_by_team")

        self.post(self.owner, "invite", team_id=self.team.pk, emails="manager@example.com")
        response = self.post(
            manager, "accept_invite", token=self.invite_tokens_from_mail()["manager@example.com"]
        )

        self.assertEqual(response["code"], 1)
        self.assertEqual(response["team"]["seats_used"], 2)
        self.assertEqual(response["team"]["role"], TeamMember.ROLE_MEMBER)
        self.assertEqual(TeamMember.objects.filter(team=self.team, user=manager).count(), 1)

    def test_a_removed_teammate_returns_only_by_an_invite_sent_after_the_removal(self):
        manager = User.objects.create_user(username="manager")
        reader = User.objects.create_user(username="reader")
        self.add_member(self.team, manager, TeamMember.ROLE_MANAGER)
        self.post(self.owner, "invite", team_id=self.team.pk, emails="reader@example.com")
        earlier_token = self.invite_tokens_from_mail()["reader@example.com"]
        self.post(reader, "accept_invite", token=self.token)
        self.post(manager, "remove_member", team_id=self.team.pk, user_id=reader.pk)
        # The remover's account going away doesn't make the removal a departure of the reader's own.
        manager.delete()

        self.assertEqual(self.post(reader, "accept_invite", token=self.token)["reason"], "removed_by_team")
        self.assertEqual(self.post(reader, "accept_invite", token=earlier_token)["reason"], "removed_by_team")

        mail.outbox = []
        self.post(self.owner, "invite", team_id=self.team.pk, emails="reader@example.com")
        resent_token = self.invite_tokens_from_mail()["reader@example.com"]
        self.assertEqual(self.post(reader, "accept_invite", token=resent_token)["code"], 1)


class Test_TeamConcurrentJoins(TeamClientMixin, TransactionTestCase):
    def accept_at_once(self, team, token):
        """apps/team/tests.py: two new accounts accept the same token. The first holds the team row while it
        joins, and the second, already inside its own request, has to wait for it. Returns both responses."""
        first_client = self.client_for(User.objects.create_user(username="first"))
        second_client = self.client_for(User.objects.create_user(username="second"))
        return self.while_held(
            team.lock,
            lambda: json.decode(second_client.post("/team/accept_invite", {"token": token}).content),
            lambda: json.decode(first_client.post("/team/accept_invite", {"token": token}).content),
        )

    def test_two_people_taking_the_last_place_at_once_leaves_one_out(self):
        owner = User.objects.create_user(username="owner")
        team = self.create_team(owner, "Desk")
        team.seat_limit = 2
        team.save()

        first_response, second_response = self.accept_at_once(team, self.join_link_token(team, owner))

        self.assertEqual(first_response["code"], 1)
        self.assertEqual(second_response["reason"], "seat_limit")
        self.assertEqual(team.active_members().count(), 2)

    def test_two_people_using_one_email_invite_at_once_lets_one_in(self):
        owner = User.objects.create_user(username="owner")
        team = self.create_team(owner, "Desk")
        self.post(owner, "invite", team_id=team.pk, emails="shared@example.com")

        first_response, second_response = self.accept_at_once(
            team, self.invite_tokens_from_mail()["shared@example.com"]
        )

        self.assertEqual(first_response["code"], 1)
        self.assertEqual(second_response["reason"], "invite_used")
        self.assertEqual(team.active_members().count(), 2)

    def test_one_account_accepting_two_teams_at_once_joins_only_one(self):
        reader = User.objects.create_user(username="reader")
        alpha_owner = User.objects.create_user(username="alphaowner")
        beta_owner = User.objects.create_user(username="betaowner")
        alpha_token = self.join_link_token(self.create_team(alpha_owner, "Alpha"), alpha_owner)
        beta_token = self.join_link_token(self.create_team(beta_owner, "Beta"), beta_owner)
        beta_client = self.client_for(reader)
        beta_results = []

        def accept_beta_in_another_request():
            try:
                beta_results.append(
                    json.decode(beta_client.post("/team/accept_invite", {"token": beta_token}).content)
                )
            finally:
                connection.close()

        beta_request = threading.Thread(target=accept_beta_in_another_request)
        try:
            with transaction.atomic():
                # Alpha's join is written but not committed, so Beta's check for another team cannot see it.
                alpha_response = json.decode(
                    self.client_for(reader).post("/team/accept_invite", {"token": alpha_token}).content
                )
                beta_request.start()
                beta_request.join(timeout=1)
                self.assertTrue(
                    beta_request.is_alive(), "accept_invite let one account join two teams at once"
                )
        finally:
            beta_request.join(timeout=10)

        self.assertEqual(alpha_response["code"], 1)
        self.assertEqual(beta_results[0]["reason"], "already_on_team")
        self.assertEqual(team_owner_id(reader), alpha_owner.pk)


class Test_TeamConcurrentChanges(TeamClientMixin, TransactionTestCase):
    def request(self, user, path, **data):
        return lambda: json.decode(self.client_for(user).post("/team/%s" % path, data).content)

    def test_a_transfer_and_a_leave_at_once_keep_an_owner(self):
        owner = User.objects.create_user(username="owner")
        member = User.objects.create_user(username="member")
        team = self.create_team(owner, "Desk")
        self.add_member(team, member)
        self.request(owner, "transfer_ownership", team_id=team.pk, user_id=member.pk)()

        # The member's leave passes its role check, then waits while they take the comped team over.
        transfer_response, leave_response = self.while_held(
            team.lock,
            self.request(member, "leave", team_id=team.pk),
            self.request(member, "accept_transfer", team_id=team.pk),
        )

        self.assertEqual(transfer_response["code"], 1)
        self.assertEqual(leave_response["reason"], "owner_cannot_leave")
        team.refresh_from_db()
        self.assertEqual(team.owner, member)
        self.assertEqual(team.active_members().get(role=TeamMember.ROLE_OWNER).user, member)

    def test_two_invites_to_one_address_at_once_leave_one_live_invite(self):
        owner = User.objects.create_user(username="owner")
        team = self.create_team(owner, "Desk")

        self.while_held(
            team.lock,
            self.request(owner, "invite", team_id=team.pk, emails="shared@example.com"),
            self.request(owner, "invite", team_id=team.pk, emails="shared@example.com"),
        )

        self.assertEqual(team.pending_invites().filter(email="shared@example.com").count(), 1)

    def test_two_teams_with_one_name_at_once_both_get_made(self):
        first = User.objects.create_user(username="first", is_staff=True)
        second = User.objects.create_user(username="second", is_staff=True)

        # The first team's slug is written but not committed, so the second picks the same one and waits on it.
        _, second_response = self.while_held(
            self.request(first, "create", name="Desk"), self.request(second, "create", name="Desk")
        )

        self.assertEqual(second_response["code"], 1)
        self.assertEqual(sorted(Team.objects.values_list("slug", flat=True)), ["desk", "desk-2"])


class Test_TeamRoles(TeamClientMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.owner = User.objects.create_user(username="owner")
        self.manager = User.objects.create_user(username="manager")
        self.member = User.objects.create_user(username="member")
        self.other_member = User.objects.create_user(username="othermember")
        self.team = self.create_team(self.owner, "Newsroom")
        self.add_member(self.team, self.manager, TeamMember.ROLE_MANAGER)
        self.add_member(self.team, self.member)
        self.add_member(self.team, self.other_member)

    def assert_refused(self, user, path, **data):
        response = self.post(user, path, team_id=self.team.pk, **data)
        self.assertEqual(response.get("reason"), "not_allowed", path)

    def roles(self):
        return dict(self.team.active_members().values_list("user__username", "role"))

    def test_any_active_teammate_manages_the_team_except_owner_account_rules(self):
        # Flat-team principle: any active teammate can rename, invite/revoke, manage join link, remove other
        # members, and read full activity, while owner-account-specific rules and flat-role refusals hold.
        self.assertEqual(self.post(self.member, "rename", team_id=self.team.pk, name="Desk")["code"], 1)
        self.team.refresh_from_db()
        self.assertEqual(self.team.name, "Desk")

        self.assertEqual(
            self.post(self.member, "invite", team_id=self.team.pk, emails="friend@example.com")["code"], 1
        )
        pending = TeamInvite.objects.get(email="friend@example.com")
        self.assertEqual(
            self.post(self.member, "revoke_invite", team_id=self.team.pk, invite_id=pending.pk)["code"], 1
        )
        self.assertEqual(list(self.team.pending_invites()), [])

        self.assertEqual(self.post(self.member, "join_link", team_id=self.team.pk)["code"], 1)
        self.assertIsNotNone(self.team.live_join_link())
        self.assertEqual(self.post(self.member, "revoke_join_link", team_id=self.team.pk)["code"], 1)
        self.assertIsNone(self.team.live_join_link())

        self.assertEqual(
            self.post(self.member, "remove_member", team_id=self.team.pk, user_id=self.other_member.pk)[
                "code"
            ],
            1,
        )
        self.assertTrue(self.get(self.member, "activity", team_id=self.team.pk)["activities"])

        # Owner-account rules and flat-team role rules are still enforced.
        for bad_role in ("manager", "owner"):
            response = self.post(
                self.member, "invite", team_id=self.team.pk, emails="boss@example.com", role=bad_role
            )
            self.assertEqual(response["reason"], "invalid_role")
        self.assertFalse(TeamInvite.objects.filter(email="boss@example.com").exists())
        self.assert_refused(self.member, "remove_member", user_id=self.owner.pk)
        self.assert_refused(self.member, "remove_member", user_id=self.member.pk)
        self.assert_refused(self.member, "change_role", user_id=self.member.pk, role="manager")
        self.assert_refused(self.member, "transfer_ownership", user_id=self.member.pk)

        self.assertEqual(self.post(self.member, "leave", team_id=self.team.pk)["code"], 1)
        # Once gone, a former teammate gets not_found on every team endpoint.
        for path, data in (
            ("rename", {"name": "After leaving"}),
            ("invite", {"emails": "stranger@example.com"}),
            ("join_link", {}),
            ("remove_member", {"user_id": self.manager.pk}),
            ("change_role", {"user_id": self.manager.pk, "role": "manager"}),
            ("transfer_ownership", {"user_id": self.manager.pk}),
        ):
            self.assertEqual(
                self.post(self.member, path, team_id=self.team.pk, **data)["reason"], "not_found", path
            )
        self.assertEqual(self.get(self.member, "activity", team_id=self.team.pk)["reason"], "not_found")

    def test_legacy_manager_row_is_treated_as_a_flat_member(self):
        other_manager = User.objects.create_user(username="othermanager")
        self.add_member(self.team, other_manager, TeamMember.ROLE_MANAGER)

        loaded = self.get(self.manager, "")["team"]
        self.assertEqual(loaded["role"], TeamMember.ROLE_MEMBER)
        self.assertEqual(
            {entry["username"]: entry["role"] for entry in loaded["members"]},
            {
                "owner": TeamMember.ROLE_OWNER,
                "manager": TeamMember.ROLE_MEMBER,
                "member": TeamMember.ROLE_MEMBER,
                "othermember": TeamMember.ROLE_MEMBER,
                "othermanager": TeamMember.ROLE_MEMBER,
            },
        )

        self.assertEqual(self.post(self.manager, "rename", team_id=self.team.pk, name="City Desk")["code"], 1)
        self.assertEqual(
            self.post(self.manager, "invite", team_id=self.team.pk, emails="friend@example.com")["code"], 1
        )
        self.assertEqual(
            self.post(self.manager, "remove_member", team_id=self.team.pk, user_id=self.other_member.pk)[
                "code"
            ],
            1,
        )
        self.assertEqual(
            self.post(self.manager, "remove_member", team_id=self.team.pk, user_id=other_manager.pk)["code"],
            1,
        )
        roles_before = self.roles()

        for bad_role in ("manager", "owner"):
            response = self.post(
                self.manager, "invite", team_id=self.team.pk, emails="boss@example.com", role=bad_role
            )
            self.assertEqual(response["reason"], "invalid_role")
        self.assert_refused(self.manager, "change_role", user_id=self.member.pk, role="manager")
        self.assert_refused(self.manager, "transfer_ownership", user_id=self.manager.pk)
        self.assert_refused(self.manager, "remove_member", user_id=self.owner.pk)

        self.team.refresh_from_db()
        self.assertEqual(self.team.name, "City Desk")
        self.assertEqual(self.roles(), roles_before)
        self.assertFalse(TeamInvite.objects.filter(email="boss@example.com").exists())

    def test_the_team_always_has_exactly_one_owner(self):
        response = self.post(self.owner, "leave", team_id=self.team.pk)
        self.assertEqual(response["reason"], "owner_cannot_leave")
        self.assert_refused(self.owner, "remove_member", user_id=self.owner.pk)
        self.assert_refused(self.manager, "remove_member", user_id=self.owner.pk)
        self.assert_refused(self.owner, "change_role", user_id=self.owner.pk, role="manager")
        response = self.post(
            self.owner, "change_role", team_id=self.team.pk, user_id=self.manager.pk, role="owner"
        )
        self.assertEqual(response["code"], -1)

        owners = [username for username, role in self.roles().items() if role == TeamMember.ROLE_OWNER]
        self.assertEqual(owners, ["owner"])

    def test_change_role_is_refused_for_everyone_on_a_flat_team(self):
        roles_before = self.roles()

        for actor, target, role in (
            (self.owner, self.member, "manager"),
            (self.owner, self.manager, "member"),
            (self.member, self.other_member, "manager"),
        ):
            response = self.post(actor, "change_role", team_id=self.team.pk, user_id=target.pk, role=role)
            self.assertEqual(response["code"], -1)
            self.assertEqual(response["reason"], "not_allowed")

        self.assertEqual(self.roles(), roles_before)

    def test_transferring_ownership_hands_over_every_owner_power(self):
        self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.member.pk)
        response = self.post(self.member, "accept_transfer", team_id=self.team.pk)

        roles = {member["username"]: member["role"] for member in response["team"]["members"]}
        self.assertEqual(roles["member"], TeamMember.ROLE_OWNER)
        self.assertEqual(roles["owner"], TeamMember.ROLE_MEMBER)
        self.assertEqual(list(roles.values()).count(TeamMember.ROLE_OWNER), 1)
        self.team.refresh_from_db()
        self.assertEqual(self.team.owner, self.member)
        self.assertEqual(
            {team_owner_id(user) for user in (self.owner, self.manager, self.member)}, {self.member.pk}
        )
        # The former owner loses owner-only powers and can now leave; the new owner cannot leave or be removed.
        self.assert_refused(self.owner, "transfer_ownership", user_id=self.other_member.pk)
        self.assert_refused(self.owner, "remove_member", user_id=self.member.pk)
        self.assertEqual(
            self.post(self.member, "leave", team_id=self.team.pk)["reason"], "owner_cannot_leave"
        )
        self.assertEqual(self.post(self.member, "rename", team_id=self.team.pk, name="Desk")["code"], 1)
        self.assertEqual(self.post(self.owner, "leave", team_id=self.team.pk)["code"], 1)

    def test_another_teams_owner_cannot_reach_into_this_team(self):
        outsider = User.objects.create_user(username="outsider")
        other_team = self.create_team(outsider, "Elsewhere")
        self.post(self.owner, "invite", team_id=self.team.pk, emails="friend@example.com")
        pending = TeamInvite.objects.get(email="friend@example.com")

        response = self.post(outsider, "revoke_invite", team_id=other_team.pk, invite_id=pending.pk)
        self.assertEqual(response["reason"], "not_found")
        response = self.post(outsider, "remove_member", team_id=other_team.pk, user_id=self.member.pk)
        self.assertEqual(response["reason"], "not_found")
        response = self.post(
            outsider, "change_role", team_id=other_team.pk, user_id=self.member.pk, role="manager"
        )
        self.assertEqual(response["reason"], "not_found")
        response = self.post(
            outsider, "change_role", team_id=self.team.pk, user_id=self.member.pk, role="manager"
        )
        self.assertEqual(response["reason"], "not_found")
        response = self.post(outsider, "transfer_ownership", team_id=other_team.pk, user_id=self.member.pk)
        self.assertEqual(response["reason"], "not_found")
        response = self.post(outsider, "rename", team_id=self.team.pk, name="Mine now")
        self.assertEqual(response["reason"], "not_found")
        response = self.post(outsider, "seat_limit", team_id=self.team.pk, seat_limit="50")
        self.assertEqual(response["reason"], "not_found")

        self.assertEqual(list(self.team.pending_invites()), [pending])
        self.assertEqual(self.roles()["member"], TeamMember.ROLE_MEMBER)


class Test_TeamInvites(TeamClientMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.owner = User.objects.create_user(username="owner")
        self.team = self.create_team(self.owner, "Newsroom")

    def test_an_invite_email_lets_any_account_join_once(self):
        response = self.post(
            self.owner, "invite", team_id=self.team.pk, emails="Ana@Example.com, bo@example.com"
        )
        self.assertEqual(response["code"], 1)
        tokens = self.invite_tokens_from_mail()
        self.assertEqual(set(tokens), {"ana@example.com", "bo@example.com"})

        # The account's own email doesn't have to match the invited address.
        holder = User.objects.create_user(username="holder", email="holder@elsewhere.org")
        self.assertEqual(self.post(holder, "accept_invite", token=tokens["ana@example.com"])["code"], 1)

        latecomer = User.objects.create_user(username="latecomer")
        response = self.post(latecomer, "accept_invite", token=tokens["ana@example.com"])
        self.assertEqual(response["reason"], "invite_used")

    def test_a_list_with_a_bad_address_sends_nothing(self):
        response = self.post(
            self.owner, "invite", team_id=self.team.pk, emails="good@example.com, not-an-address"
        )

        self.assertEqual(response["reason"], "invalid_email")
        self.assertEqual(response["invalid_emails"], ["not-an-address"])
        self.assertEqual(mail.outbox, [])
        self.assertFalse(TeamInvite.objects.exists())

    def test_expired_and_revoked_invites_are_refused(self):
        self.post(self.owner, "invite", team_id=self.team.pk, emails="late@example.com, revoked@example.com")
        tokens = self.invite_tokens_from_mail()
        TeamInvite.objects.filter(email="late@example.com").update(
            expire_date=datetime.datetime.now() - datetime.timedelta(minutes=1)
        )
        revoked = TeamInvite.objects.get(email="revoked@example.com")
        self.assertEqual(
            self.post(self.owner, "revoke_invite", team_id=self.team.pk, invite_id=revoked.pk)["code"], 1
        )
        joiner = User.objects.create_user(username="joiner")

        response = self.post(joiner, "accept_invite", token=tokens["late@example.com"])
        self.assertEqual(response["reason"], "invite_expired")
        response = self.post(joiner, "accept_invite", token=tokens["revoked@example.com"])
        self.assertEqual(response["reason"], "invite_revoked")
        response = self.get(None, "invite_preview", token=tokens["late@example.com"])
        self.assertEqual(response["reason"], "invite_expired")
        self.assertEqual(self.team.active_members().count(), 1)

    def test_regenerating_or_revoking_the_join_link_retires_it(self):
        old_token = self.join_link_token(self.team, self.owner)
        new_token = self.join_link_token(self.team, self.owner)
        first = User.objects.create_user(username="first")
        second = User.objects.create_user(username="second")
        third = User.objects.create_user(username="third")

        self.assertEqual(self.post(first, "accept_invite", token=old_token)["reason"], "invite_revoked")
        self.assertEqual(self.post(first, "accept_invite", token=new_token)["code"], 1)
        self.assertEqual(self.post(second, "accept_invite", token=new_token)["code"], 1)

        self.post(self.owner, "revoke_join_link", team_id=self.team.pk)
        self.assertEqual(self.post(third, "accept_invite", token=new_token)["reason"], "invite_revoked")

    def test_the_preview_is_open_before_login_but_joining_is_not(self):
        token = self.join_link_token(self.team, self.owner)

        preview = self.get(None, "invite_preview", token=token)["invite"]
        self.assertEqual(preview["team_name"], "Newsroom")
        self.assertNotIn("own_plan", preview)
        response = self.client_for(None).post("/team/accept_invite", {"token": token})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.team.active_members().count(), 1)

    def test_a_team_cannot_send_unlimited_invite_emails(self):
        with patch.object(Team, "EMAIL_INVITES_PER_DAY", 2):
            response = self.post(
                self.owner, "invite", team_id=self.team.pk, emails="a@example.com, b@example.com"
            )
            self.assertEqual(response["code"], 1)
            response = self.post(self.owner, "invite", team_id=self.team.pk, emails="c@example.com")
            self.assertEqual(response["reason"], "invite_limit")
            response = self.post(self.owner, "invite", team_id=self.team.pk, emails="a@example.com")
            self.assertEqual(response["reason"], "invite_limit")

        self.assertEqual(len(mail.outbox), 2)

    def test_invitee_addresses_stay_out_of_the_logs(self):
        with self.assertLogs("newsblur", level="INFO") as logs:
            self.post(self.owner, "invite", team_id=self.team.pk, emails="private@example.com")
            pending = TeamInvite.objects.get(email="private@example.com")
            self.post(self.owner, "revoke_invite", team_id=self.team.pk, invite_id=pending.pk)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual([line for line in logs.output if "private@example.com" in line], [])
        revoked = self.get(self.owner, "activity", team_id=self.team.pk)["activities"][0]
        self.assertEqual(revoked["details"]["email"], "private@example.com")

    def test_invite_emails_are_queued_one_per_invite_once_the_invites_commit(self):
        queued = self.patch(SendTeamInviteEmail, "delay")
        commit_callbacks = len(connection.run_on_commit)

        response = self.client_for(self.owner).post(
            "/team/invite", {"team_id": self.team.pk, "emails": "ana@example.com, bo@example.com"}
        )
        self.assertEqual(json.decode(response.content)["code"], 1)
        queued.assert_not_called()
        for _, callback in connection.run_on_commit[commit_callbacks:]:
            callback()

        invite_ids = TeamInvite.objects.filter(team=self.team, kind=TeamInvite.KIND_EMAIL).values_list(
            "pk", flat=True
        )
        self.assertEqual(
            sorted(call.kwargs["invite_id"] for call in queued.call_args_list), sorted(invite_ids)
        )


class Test_TeamCreate(TeamClientMixin, TestCase):
    def test_only_staff_start_a_team_and_an_account_owns_one(self):
        reader = User.objects.create_user(username="reader")
        staff = User.objects.create_user(username="staffer", is_staff=True)

        self.assertEqual(self.post(reader, "create", name="Desk")["reason"], "not_allowed")
        response = self.post(staff, "create", name="Desk")
        self.assertEqual(response["team"]["role"], TeamMember.ROLE_OWNER)
        self.assertEqual(team_owner_id(staff), staff.pk)

        self.assertEqual(self.post(staff, "create", name="Second desk")["reason"], "already_owns_team")
        self.assertEqual(Team.objects.count(), 1)

    def test_a_team_name_and_every_invite_subject_stay_on_one_line(self):
        staff = User.objects.create_user(username="staffer", is_staff=True)

        response = self.post(staff, "create", name="Desk\r\nBcc: someone@example.com")
        self.assertEqual(response["reason"], "invalid_name")
        team = self.create_team(staff, "Desk")
        self.assertEqual(
            self.post(staff, "rename", team_id=team.pk, name="Desk\nTwo")["reason"], "invalid_name"
        )

        # A name saved with a line break before names were checked still sends a one line subject.
        Team.objects.filter(pk=team.pk).update(name="Desk\nTwo")
        self.assertEqual(self.post(staff, "invite", team_id=team.pk, emails="friend@example.com")["code"], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject.splitlines(), [mail.outbox[0].subject])


class Test_TeamOneTeamPerAccount(TeamClientMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.alpha_owner = User.objects.create_user(username="alphaowner")
        self.beta_owner = User.objects.create_user(username="betaowner")
        self.alpha = self.create_team(self.alpha_owner, "Alpha")
        self.beta = self.create_team(self.beta_owner, "Beta")
        self.alpha_link = self.join_link_token(self.alpha, self.alpha_owner)
        self.beta_link = self.join_link_token(self.beta, self.beta_owner)

    def test_a_member_joins_another_team_only_after_leaving_and_can_come_back(self):
        staffer = User.objects.create_user(username="staffer", is_staff=True)
        self.post(staffer, "accept_invite", token=self.alpha_link)

        self.assertEqual(
            self.post(staffer, "accept_invite", token=self.beta_link)["reason"], "already_on_team"
        )
        self.assertEqual(self.post(staffer, "create", name="Mine")["reason"], "already_on_team")
        self.assertEqual(self.beta.active_members().count(), 1)
        self.assertEqual(team_owner_id(staffer), self.alpha_owner.pk)

        self.post(staffer, "leave", team_id=self.alpha.pk)
        self.assertIsNone(team_owner_id(staffer))
        self.assertEqual(self.post(staffer, "accept_invite", token=self.beta_link)["code"], 1)
        self.assertEqual(team_owner_id(staffer), self.beta_owner.pk)

        self.post(staffer, "leave", team_id=self.beta.pk)
        self.assertEqual(self.post(staffer, "accept_invite", token=self.alpha_link)["code"], 1)
        self.assertEqual(team_owner_id(staffer), self.alpha_owner.pk)

    def test_an_owner_cannot_join_another_team(self):
        response = self.post(self.alpha_owner, "accept_invite", token=self.beta_link)

        self.assertEqual(response["reason"], "already_on_team")
        self.assertEqual(self.beta.active_members().count(), 1)
        self.assertEqual(team_owner_id(self.alpha_owner), self.alpha_owner.pk)


class Test_TeamLoad(TeamClientMixin, TestCase):
    def test_every_active_teammate_sees_pending_invites_and_the_join_link(self):
        owner = User.objects.create_user(username="owner")
        member = User.objects.create_user(username="member")
        outsider = User.objects.create_user(username="outsider")
        team = self.create_team(owner)
        self.add_member(team, member)
        self.post(owner, "invite", team_id=team.pk, emails="pending@example.com")
        self.join_link_token(team, owner)

        for user in (owner, member):
            loaded = self.get(user, "")["team"]
            self.assertEqual([invite["email"] for invite in loaded["invites"]], ["pending@example.com"])
            self.assertIn("/team/join/", loaded["join_link"]["url"])
        self.assertIsNone(self.get(outsider, "")["team"])

        self.post(owner, "remove_member", team_id=team.pk, user_id=member.pk)
        self.assertIsNone(self.get(member, "")["team"])

    def test_teammates_carry_the_profile_photo_they_chose_and_nothing_otherwise(self):
        owner = User.objects.create_user(username="owner")
        member = User.objects.create_user(username="member")
        team = self.create_team(owner)
        self.add_member(team, member)
        profile = MSocialProfile.get_user(owner.pk)
        profile.photo_url = "//photos.example.com/owner.jpg"
        profile.save()
        MSocialProfile.get_user(member.pk)

        loaded = self.get(member, "")["team"]

        # The dialog draws a placeholder for a teammate without a photo, so the default photo isn't sent.
        self.assertEqual(
            {teammate["username"]: teammate["photo_url"] for teammate in loaded["members"]},
            {"owner": "https://photos.example.com/owner.jpg", "member": None},
        )


class Test_TeamActivity(TeamClientMixin, TestCase):
    def test_the_activity_log_lists_changes_newest_first_a_page_at_a_time(self):
        owner = User.objects.create_user(username="owner")
        member = User.objects.create_user(username="member")
        team = self.create_team(owner, "Newsroom")
        self.post(member, "accept_invite", token=self.join_link_token(team, owner))
        self.post(owner, "remove_member", team_id=team.pk, user_id=member.pk)

        with patch.object(TeamActivity, "PAGE_SIZE", 3):
            first_page = self.get(owner, "activity", team_id=team.pk)
            second_page = self.get(owner, "activity", team_id=team.pk, page=2)

        self.assertEqual(
            [entry["action"] for entry in first_page["activities"]],
            ["member_removed", "member_joined", "join_link_created"],
        )
        self.assertTrue(first_page["has_more"])
        self.assertEqual([entry["action"] for entry in second_page["activities"]], ["team_created"])
        self.assertFalse(second_page["has_more"])


class TeamProMixin(TeamClientMixin):
    def setUp(self):
        super().setUp()
        self.now = datetime.datetime.now()
        self.welcome_tasks = [
            self.patch(task, "delay")
            for task in (EmailNewPremium, EmailNewPremiumPro, EmailStaffPremiumUpgrade)
        ]
        for task in (EmailStaffNotification, EmailReferralCredit):
            self.patch(task, "delay")
        self.owner = User.objects.create_user(username="owner", email="owner@example.com")
        self.team = self.create_team(self.owner)
        self.token = self.join_link_token(self.team, self.owner)
        self.billing_clock = None

    # tests.py: a second rate version a test offers, as a deploy adds one: Premium Team at $55 a month and $7 a
    # teammate, Enterprise at $89 and $11, under lookup keys of their own (offer_second_rates).
    SECOND_RATES = RateVersion(
        2,
        {
            Team.PLAN_TEAM: PlanRates(5500, 700, "newsblur-premium-team-base-55"),
            Team.PLAN_TEAM_ENTERPRISE: PlanRates(8900, 1100, "newsblur-premium-team-enterprise-base-89"),
        },
    )

    def days(self, count):
        return datetime.timedelta(days=count)

    def offer_second_rates(self, offered_from):
        """apps/team/tests.py: SECOND_RATES, offered from offered_from, a Unix time, beside the version in the code."""
        self.patch(
            rates,
            "RATE_VERSIONS",
            new={1: rates.RATE_VERSIONS[1], 2: self.SECOND_RATES._replace(offered_from=offered_from)},
        )

    def pin_clock(self, unix_time):
        """apps/team/tests.py: the clock team billing reads (apps/team/months.py), and FakeStripeBilling with it, says
        unix_time from now on."""
        self.patch(months, "now_unix", return_value=unix_time)
        self.billing_clock = unix_time

    def mid_month(self):
        """apps/team/tests.py: noon UTC on the 15th of this month, as a Unix time. A team bought then is anchored to the
        next 1st, which is still to come, and neither the half hour before a 1st nor a part month too short to charge
        comes into it, whenever the test runs."""
        today = datetime.datetime.now(datetime.timezone.utc)
        return utc_time(today.year, today.month, 15, 12)

    def common_year(self):
        """apps/team/tests.py: the first year to come whose February has 28 days."""
        return next(year for year in range(self.now.year + 1, self.now.year + 9) if not calendar.isleap(year))

    def team_checkout(self, user, plan=Team.PLAN_TEAM, path="stripe_checkout", **post):
        """apps/team/tests.py: the team dialog's buy button, posting plan, the rates its buyer agreed to and the maximum
        team size they chose, or for a teammate taking the team over the size it has, which they confirm, each as post
        gives it or else as the dialog does, and a value of None left out. Team billing's clock is pinned to the middle
        of the month unless the test pinned it. Returns where the reader is sent."""
        if self.billing_clock is None:
            self.pin_clock(self.mid_month())
        seat = TeamMember.active_membership(user)
        size = seat.team.seat_limit if seat and seat.role != TeamMember.ROLE_OWNER else 5
        data = dict(dict(plan=plan, agreed_plan=plan, agreed_rate_version="1", seat_limit=str(size)), **post)
        return self.profile_post(
            user, path, **{key: value for key, value in data.items() if value is not None}
        )["Location"]

    def switch_plan(self, user, plan, **post):
        """apps/team/tests.py: the upgrade dialog's switch of the team user owns to plan, posting the rate version of the
        rates the Billing tab shows them (billing.rates), or as post gives it, a value of None left out. Returns the
        response."""
        team = self.get(user, "")["team"]
        shown = team["billing"]["rates"]["version"] if team and "billing" in team else None
        data = dict(dict(plan=plan, agreed_rate_version=shown), **post)
        return self.profile_post(
            user,
            "switch_stripe_subscription",
            **{key: value for key, value in data.items() if value is not None}
        )

    def reader(self, username, plan="free", premium_expire=None, feeds=0):
        user = User.objects.create_user(username=username, email="%s@example.com" % username)
        Profile.objects.filter(user=user).update(premium_expire=premium_expire, **PLANS[plan])
        for number in range(feeds):
            feed = Feed.objects.create(feed_address="https://%s.example/%s" % (username, number))
            UserSubscription.objects.create(user=user, feed=feed, active=plan != "free")
        return user

    def plan_of(self, user):
        flags = Profile.objects.filter(user=user).values(*PLANS["free"]).get()
        return next((name for name, plan_flags in PLANS.items() if plan_flags == flags), flags)

    def premium_expire(self, user):
        return Profile.objects.get(user=user).premium_expire

    def muted_sites(self, user):
        return UserSubscription.objects.filter(user=user, active=False).count()

    def join(self, user, token=None):
        self.assertEqual(self.post(user, "accept_invite", token=token or self.token)["code"], 1)

    def leave(self, user, team=None):
        self.assertEqual(self.post(user, "leave", team_id=(team or self.team).pk)["code"], 1)

    def mail_to(self, user):
        return [message for message in mail.outbox if user.email in message.to[0]]

    def pay(
        self,
        user,
        paid_through,
        plan=Team.PLAN_TEAM,
        provider=Team.PROVIDER_STRIPE,
        reference="sub_team",
        paid_at=None,
    ):
        """apps/team/tests.py: a payment the provider confirmed, made at paid_at or else now."""
        return self.committed(
            record_team_payment,
            user,
            plan,
            provider,
            paid_through,
            reference,
            paid_at or datetime.datetime.now(),
        )

    def lapse(self, owner, days_ago=2):
        """apps/team/tests.py: the owner's team was paid through days_ago, and the hourly task has run since."""
        Team.objects.filter(owner=owner).update(paid_through=self.now - self.days(days_ago))
        self.committed(TeamProGrants)

    def committed(self, change, *args, **kwargs):
        """apps/team/tests.py: a change with what it queued for after its commit run in place, as the commit at the
        end of a real webhook or task would."""
        queued = len(connection.run_on_commit)
        result = change(*args, **kwargs)
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()
        return result

    def profile_post(self, user, path, **data):
        """apps/team/tests.py: a POST to /profile/, with what it queued for after its commit run in place."""
        return self.committed(self.client_for(user).post, "/profile/%s" % path, data)

    def owned_team(self, user):
        return Team.objects.filter(owner=user).first()

    def staff_events(self):
        return [call.kwargs["event_type"] for call in EmailStaffNotification.delay.call_args_list]


class Test_TeamProSeat(TeamProMixin, TestCase):
    def test_joining_gives_pro_without_welcome_emails_or_payment_rows(self):
        expired = self.now - self.days(100)
        reader = self.reader("reader", "free", premium_expire=expired, feeds=2)

        self.join(reader)

        self.assertEqual(self.plan_of(reader), "pro")
        self.assertEqual(self.premium_expire(reader), expired)
        self.assertEqual(self.muted_sites(reader), 0)
        self.assertTrue(Profile.objects.get(user=reader).can_register_oauth_application)
        self.assertFalse(PaymentHistory.objects.filter(user=reader).exists())
        self.assertEqual(mail.outbox, [])
        for task in self.welcome_tasks:
            task.assert_not_called()

    def test_only_a_free_account_gets_its_muted_sites_back(self):
        paying = self.reader("paying", "premium", premium_expire=self.now + self.days(100), feeds=2)
        trial = self.reader("trial", "trial", premium_expire=self.now + self.days(20), feeds=2)
        free = self.reader("free", "free", feeds=2)
        for user in (paying, trial):
            UserSubscription.objects.filter(user=user, feed__feed_address__endswith="/0").update(active=False)

        for user in (paying, trial, free):
            self.join(user)
        self.assertEqual([self.muted_sites(user) for user in (paying, trial, free)], [1, 1, 0])

    def test_leaving_or_being_removed_ends_pro_at_once_with_one_email(self):
        leaver = self.reader("leaver", "free", feeds=2)
        removed = self.reader("removed", "free", feeds=2)
        for user in (leaver, removed):
            self.join(user)

        self.leave(leaver)
        self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=removed.pk)

        for user in (leaver, removed):
            self.assertEqual(self.plan_of(user), "free")
            self.assertEqual(self.muted_sites(user), 2)
        TeamProGrants()
        for user in (leaver, removed):
            self.assertEqual(self.plan_of(user), "free")
            self.assertEqual(len(self.mail_to(user)), 1)

        # A second seat starts from the plan they have on their own, never from team Pro.
        self.join(leaver)
        self.leave(leaver)
        self.assertEqual(self.plan_of(leaver), "free")

    def test_leaving_returns_each_teammate_to_their_own_plan_and_says_which(self):
        paid_through = self.now + self.days(200)
        trial_end = self.now + self.days(20)
        paying = self.reader("paying", "archive", premium_expire=paid_through, feeds=2)
        trial = self.reader("trial", "trial", premium_expire=trial_end)
        ran_out = self.reader("ranout", "archive", premium_expire=self.now + self.days(5))
        readers = (paying, trial, ran_out)
        for user in readers:
            self.join(user)
        # The plan ranout paid for themselves ran out while they were on the team.
        Profile.objects.filter(user=ran_out).update(premium_expire=self.now - self.days(1))

        for user in readers:
            self.leave(user)

        self.assertEqual([self.plan_of(user) for user in readers], ["archive", "trial", "free"])
        self.assertEqual(self.premium_expire(paying), paid_through)
        self.assertEqual(self.muted_sites(paying), 0)
        [paying_email], [trial_email], [ran_out_email] = [self.mail_to(user) for user in readers]
        self.assertIn("Premium Archive", paying_email.body)
        self.assertIn(dateformat.format(trial_end, "F j, Y"), trial_email.body)
        self.assertIn("next=feedchooser", ran_out_email.body)
        self.assertNotIn("Premium Archive", ran_out_email.body)

    def test_a_failed_leave_keeps_the_seat_and_its_pro_and_sends_nothing(self):
        reader = self.reader("reader", "free")
        self.join(reader)
        queued = len(connection.run_on_commit)

        with patch.object(TeamActivity, "log", side_effect=DatabaseError("connection lost")):
            with self.assertRaises(DatabaseError):
                TeamMember.active_membership(reader).leave()
        for _, callback in connection.run_on_commit[queued:]:
            callback()

        self.assertIsNotNone(TeamMember.active_membership(reader))
        self.assertEqual(self.plan_of(reader), "pro")
        self.assertEqual(mail.outbox, [])

    def test_a_failed_grant_leaves_no_seat_without_pro(self):
        reader = self.reader("reader", "free")

        with patch("apps.team.grants.grant_team_pro", side_effect=DatabaseError("connection lost")):
            with self.assertRaises(DatabaseError):
                self.team.live_join_link().accept(reader)

        self.assertIsNone(TeamMember.active_membership(reader))


class Test_TeamProOwnPlans(TeamProMixin, TestCase):
    """A plan the teammate gets, loses or renews on their own during the seat is the one they go back to."""

    def test_a_store_expiry_during_the_seat_keeps_team_pro_and_ends_the_own_plan(self):
        reader = self.reader("reader", "premium", premium_expire=self.now + self.days(10), feeds=2)
        self.join(reader)

        Profile.objects.get(user=reader).deactivate_premium()
        self.assertEqual(self.plan_of(reader), "pro")
        self.assertEqual(self.muted_sites(reader), 0)

        self.leave(reader)
        self.assertEqual(self.plan_of(reader), "free")

    def test_archive_gifted_during_the_seat_is_kept_after_it(self):
        reader = self.reader("reader", "trial", premium_expire=self.now + self.days(20))
        self.join(reader)
        gift = MGiftCode.objects.create(
            gifting_user_id=self.owner.pk, gift_code="TEAMGIFT", payment_amount=99, gift_tier="archive"
        )
        self.addCleanup(gift.delete)
        self.addCleanup(lambda: MRedeemedCode.objects.filter(gift_code="TEAMGIFT").delete())

        MRedeemedCode.redeem(reader, "TEAMGIFT")
        self.assertEqual(self.plan_of(reader), "pro")
        self.assertEqual(mail.outbox, [])

        self.leave(reader)
        self.assertEqual(self.plan_of(reader), "archive")
        self.assertGreater(self.premium_expire(reader), self.now + self.days(300))

    def test_a_payment_synced_during_the_seat_is_kept_after_it(self):
        reader = self.reader("reader", "free")
        self.join(reader)
        PaymentHistory.objects.create(
            user=reader, payment_date=self.now, payment_amount=36, payment_provider="paypal"
        )

        Profile.objects.get(user=reader).setup_premium_history()
        self.assertEqual(self.plan_of(reader), "pro")

        self.leave(reader)
        self.assertEqual(self.plan_of(reader), "premium")

    def test_an_app_store_renewal_during_the_seat_is_kept_after_it(self):
        now = self.now.replace(microsecond=0)
        reader = self.reader("reader", "premium", premium_expire=now + self.days(5))
        PaymentHistory.objects.create(
            user=reader,
            payment_date=now - self.days(360),
            payment_amount=36,
            payment_provider="ios-subscription",
            payment_identifier="2000000000001",
        )
        self.join(reader)
        purchase = now - self.days(1)
        expiration = purchase + self.days(365)

        result = apply_verified_apple_transaction(
            {
                "environment": "Production",
                "productId": "newsblur_premium_auto_renew_36",
                "transactionId": "2000000000002",
                "originalTransactionId": "2000000000001",
                "purchaseDate": int(purchase.timestamp() * 1000),
                "expiresDate": int(expiration.timestamp() * 1000),
            },
            now=now,
        )
        self.assertEqual(result["status"], "processed")
        self.assertEqual(self.plan_of(reader), "pro")

        self.leave(reader)
        self.assertEqual(self.plan_of(reader), "premium")
        self.assertEqual(self.premium_expire(reader), expiration)

    def test_referral_credit_follows_the_teammates_own_plan(self):
        reader = self.reader("reader", "free")
        friend = User.objects.create_user(username="friend")
        self.addCleanup(lambda: MReferral.objects(referred_user_id=friend.pk).delete())
        self.join(reader)

        MReferral.create_referral(reader.pk, friend.pk, friend.username)
        MReferral.award_credit(friend.pk, 36, "premium")

        # A year of Premium credit for a $36 referral, not the two months it would buy at Pro's price.
        self.assertGreater(self.premium_expire(reader), self.now + self.days(300))
        self.leave(reader)
        self.assertEqual(self.plan_of(reader), "premium")


class Test_TeamProPremiumExpire(TeamProMixin, TestCase):
    def test_the_nightly_expiry_leaves_teammates_and_active_team_owners_alone(self):
        trial_joiner = self.reader("trialjoiner", "trial", premium_expire=self.now - self.days(1))
        lapsed = self.reader("lapsed", "premium", premium_expire=self.now - self.days(10), feeds=1)
        long_lapsed = self.reader("longlapsed", "premium", premium_expire=self.now - self.days(40))
        for user in (trial_joiner, lapsed, long_lapsed):
            self.join(user)
        Profile.objects.filter(user=self.owner).update(
            is_premium_trial=False, premium_expire=self.now - self.days(40)
        )
        outsider = self.reader("outsider", "premium", premium_expire=self.now - self.days(40))

        PremiumExpire()

        for user, days_ago in ((trial_joiner, 1), (lapsed, 10), (long_lapsed, 40)):
            self.assertEqual(self.plan_of(user), "pro")
            self.assertEqual(self.premium_expire(user), self.now - self.days(days_ago))
        self.assertEqual(self.plan_of(self.owner), "pro")
        # Someone on no team still expires as before.
        self.assertEqual(self.plan_of(outsider), "free")
        self.assertEqual([message.to for message in mail.outbox], [["outsider <outsider@example.com>"]])

        # The plan that ran out during the seat ends with the seat, with no further 30 days.
        self.leave(lapsed)
        self.assertEqual(self.plan_of(lapsed), "free")
        self.assertEqual(self.muted_sites(lapsed), 1)

    def test_a_team_nobody_pays_for_spares_no_one(self):
        # Neither paid through a date nor a comp, like a team started before teams were billed.
        Team.objects.filter(pk=self.team.pk).update(billing_provider=None, paid_through=None)
        reader = self.reader("reader", "free", feeds=1)
        self.join(reader)
        # The owner's own trial ran out 40 days ago.
        Profile.objects.filter(user=self.owner).update(premium_expire=self.now - self.days(40))
        TeamProGrant.objects.filter(user=self.owner).update(own_trial_expire=self.now - self.days(40))

        # The hourly task lapses the team first, and the nightly expiry then reaches its owner.
        TeamProGrants()
        PremiumExpire()

        self.assertEqual(self.plan_of(self.owner), "free")
        self.assertEqual(self.plan_of(reader), "free")
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.STATUS_INACTIVE)


class Test_TeamProStaleProfiles(TeamProMixin, TestCase):
    """A request or task that loaded a teammate's profile before their seat began or ended, and saves the whole
    row after, leaves the plan as the seat left it."""

    def test_a_profile_saved_after_leaving_does_not_give_pro_back(self):
        # An account that never paid has no premium_expire, so nothing would ever take back a Pro written here.
        reader = self.reader("reader", "free")
        self.join(reader)
        stale_profile = Profile.objects.get(user=reader)

        self.leave(reader)
        stale_profile.save()

        self.assertEqual(self.plan_of(reader), "free")

    def test_a_profile_saved_after_joining_does_not_take_pro_away(self):
        reader = self.reader("reader", "trial", premium_expire=self.now + self.days(20))
        stale_profile = Profile.objects.get(user=reader)

        self.join(reader)
        stale_profile.save()

        self.assertEqual(self.plan_of(reader), "pro")


class Test_TeamLapse(TeamProMixin, TestCase):
    def roles(self):
        return dict(self.team.active_members().values_list("user__username", "role"))

    def test_a_lapse_ends_pro_at_once_and_a_payment_brings_it_back(self):
        free_reader = self.reader("freereader", "free", feeds=2)
        archive_reader = self.reader("archivereader", "archive", premium_expire=self.now + self.days(100))
        leaver = self.reader("leaver", "free")
        for user in (free_reader, archive_reader, leaver):
            self.join(user)
        self.post(self.owner, "change_role", team_id=self.team.pk, user_id=archive_reader.pk, role="manager")
        self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=leaver.pk)
        roles = self.roles()
        Team.objects.filter(pk=self.team.pk).update(paid_through=self.now - self.days(2))
        mail.outbox = []

        self.committed(TeamProGrants)
        self.committed(TeamProGrants)

        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.STATUS_INACTIVE)
        self.assertEqual(self.plan_of(free_reader), "free")
        self.assertEqual(self.muted_sites(free_reader), 2)
        self.assertEqual(self.plan_of(archive_reader), "archive")
        self.assertIsNone(team_owner_id(free_reader))
        # One email each to everyone still on the team, and none to the teammate removed before the lapse.
        self.assertEqual(
            sorted(message.to[0] for message in mail.outbox),
            sorted("%s <%s>" % (user, user.email) for user in (self.owner, free_reader, archive_reader)),
        )
        self.assertEqual(self.roles(), roles)

        payment = self.pay(self.owner, self.now + self.days(30))

        self.assertTrue(payment.reactivated)
        self.assertEqual(self.plan_of(free_reader), "pro")
        self.assertEqual(self.muted_sites(free_reader), 0)
        self.assertEqual(self.plan_of(archive_reader), "pro")
        self.assertEqual(team_owner_id(free_reader), self.owner.pk)
        self.assertEqual(self.roles(), roles)

    def test_a_teammate_removed_after_the_lapse_gets_no_second_email(self):
        reader = self.reader("reader", "free", feeds=1)
        self.join(reader)
        self.committed(deactivate_team, self.team)

        self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=reader.pk)

        self.assertEqual(len(self.mail_to(reader)), 1)
        self.assertFalse(TeamProGrant.objects.filter(user=reader).exists())
        self.assertEqual(self.plan_of(reader), "free")

    def test_a_failed_plan_ended_email_holds_up_no_other_teammate(self):
        readers = [self.reader(username, "free") for username in ("first", "second", "third")]
        for user in readers:
            self.join(user)
        mail.outbox = []
        send = EmailMultiAlternatives.send
        attempts = []

        def first_send_fails(message, fail_silently=False):
            attempts.append(message.to[0])
            if len(attempts) == 1:
                raise smtplib.SMTPServerDisconnected("connection lost")
            return send(message, fail_silently)

        with patch.object(EmailMultiAlternatives, "send", autospec=True, side_effect=first_send_fails):
            self.committed(deactivate_team, self.team)

        self.assertEqual(
            sorted(message.to[0] for message in mail.outbox),
            sorted("%s <%s>" % (user, user.email) for user in [self.owner] + readers),
        )

    def test_a_payment_before_the_plan_ended_email_goes_out_cancels_it(self):
        reader = self.reader("reader", "free")
        self.join(reader)
        queued = len(connection.run_on_commit)
        deactivate_team(self.team)
        plan_ended_emails = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]

        activate_team(self.team)
        for _, send_plan_ended_email in plan_ended_emails:
            send_plan_ended_email()

        self.assertEqual(self.mail_to(reader), [])
        self.assertEqual(self.plan_of(reader), "pro")

    def test_an_inactive_team_takes_no_new_teammates(self):
        self.post(self.owner, "invite", team_id=self.team.pk, emails="invited@example.com")
        invite_token = self.invite_tokens_from_mail()["invited@example.com"]
        deactivate_team(self.team)
        reader = self.reader("reader", "trial", premium_expire=self.now + self.days(20))

        for token in (self.token, invite_token):
            self.assertEqual(self.get(None, "invite_preview", token=token)["reason"], "team_inactive")
            self.assertEqual(self.post(reader, "accept_invite", token=token)["reason"], "team_inactive")
        response = self.post(self.owner, "invite", team_id=self.team.pk, emails="another@example.com")
        self.assertEqual(response["reason"], "team_inactive")
        self.assertEqual(self.post(self.owner, "join_link", team_id=self.team.pk)["reason"], "team_inactive")

        self.assertIsNone(TeamMember.active_membership(reader))
        self.assertEqual(self.plan_of(reader), "trial")
        self.assertFalse(TeamInvite.objects.filter(email="another@example.com").exists())

    def test_deleting_the_owners_account_ends_the_team(self):
        reader = self.reader("reader", "free", feeds=1)
        self.join(reader)

        self.owner.delete()
        TeamProGrants()

        self.assertEqual(self.plan_of(reader), "free")
        self.team.refresh_from_db()
        self.assertEqual(self.team.status, Team.STATUS_INACTIVE)


class Test_TeamProRepairAtOnce(TeamProMixin, TransactionTestCase):
    def test_the_hourly_repair_leaves_alone_a_plan_released_while_it_waited(self):
        reader = self.reader("reader", "archive", premium_expire=self.now + self.days(100))
        self.join(reader)
        # A stale save took the reader's Pro, which makes them one the hourly task repairs.
        Profile.objects.filter(user=reader).update(**PLANS["premium"])

        self.while_held(lambda: release_team_pro(reader), TeamProGrants)

        self.assertEqual(self.plan_of(reader), "archive")


class Test_TeamProFeedSetup(TeamClientMixin, TransactionTestCase):
    """Real commits, so the feed setup a grant starts after it commits runs."""

    def test_joining_starts_the_archive_backfill_only_for_teammates_without_archive(self):
        owner = User.objects.create_user(username="owner")
        token = self.join_link_token(self.create_team(owner), owner)
        # The owner's own Pro started a backfill of its own.
        self.backfill.reset_mock()
        trial_reader = User.objects.create_user(username="trialreader")
        archive_reader = User.objects.create_user(username="archivereader")
        Profile.objects.filter(user=archive_reader).update(is_archive=True, is_premium_trial=False)

        for user in (trial_reader, archive_reader):
            self.assertEqual(self.post(user, "accept_invite", token=token)["code"], 1)

        self.backfill.assert_called_once_with(trial_reader.pk)


USAGE_PRICES = dict(
    STRIPE_PRICE_TEXT_CLASSIFICATION="price_text_classifier",
    STRIPE_PRICE_IMAGE_CLASSIFICATION="price_image_classifier",
)


def stripe_subscription(subscription_id, prices, created=None):
    """apps/team/tests.py: a Stripe subscription as the API returns it, with no top level plan once it has two
    items. It was made a month ago unless created says when."""
    created = created or datetime.datetime.now() - datetime.timedelta(days=30)
    items = [
        {
            "id": "si_%s_%s" % (subscription_id, index),
            "object": "subscription_item",
            "price": {"id": price, "object": "price"},
            "plan": {"id": price, "object": "plan", "active": True},
        }
        for index, price in enumerate(prices)
    ]
    return stripe.Subscription.construct_from(
        {
            "id": subscription_id,
            "object": "subscription",
            "created": int(created.timestamp()),
            "status": "active",
            "cancel_at": None,
            "cancel_at_period_end": False,
            "plan": items[0]["plan"] if len(items) == 1 else None,
            "items": {"object": "list", "data": items},
        },
        "sk_test",
    )


class FakeStripe:
    """apps/team/tests.py: Stripe's API for one customer's subscriptions. Turning off renewal shows on the
    subscription, as it would at Stripe."""

    def __init__(self, test, customer_id, subscriptions):
        self.subscriptions = subscriptions
        customer = MagicMock(id=customer_id, email=None, stripe_id=customer_id)
        test.patch(stripe.Customer, "retrieve", return_value=customer)
        test.patch(stripe.Customer, "list", return_value=[customer])
        test.patch(stripe.Charge, "list", return_value=MagicMock(data=[]))
        test.patch(
            stripe.Subscription, "list", side_effect=lambda **kwargs: MagicMock(data=list(self.subscriptions))
        )
        test.patch(stripe.Subscription, "retrieve", side_effect=self._subscription)
        self.modify = test.patch(stripe.Subscription, "modify", side_effect=self._modify)
        self.cancel = test.patch(stripe.Subscription, "cancel")
        self.delete = test.patch(stripe.Subscription, "delete")
        self.refund = test.patch(stripe.Refund, "create")

    def _subscription(self, subscription_id):
        return next(sub for sub in self.subscriptions if sub.id == subscription_id)

    def _modify(self, subscription_id, cancel_at_period_end=False, **changes):
        if cancel_at_period_end:
            subscription = self._subscription(subscription_id)
            subscription["cancel_at_period_end"] = True
            subscription["cancel_at"] = int(datetime.datetime.now().timestamp())

    def renewals_turned_off(self):
        return [(call.args[0], call.kwargs) for call in self.modify.call_args_list]


class FakePayPal:
    """apps/team/tests.py: PayPal's subscriptions API for one subscription."""

    def __init__(self, test, subscription_id):
        self.subscription_id = subscription_id
        self.status = "ACTIVE"
        self.suspends = True
        self.posts = []
        test.patch(profile_models.paypalrestsdk, "Api", return_value=self)

    def get(self, url):
        if "/transactions" in url:
            return {"transactions": []}
        return {
            "id": self.subscription_id,
            "status": self.status,
            "plan_id": "P-TEAMJOINER",
            "create_time": "2026-03-01T08:00:00Z",
        }

    def post(self, url, data):
        self.posts.append(url)
        if url.endswith("/suspend") and self.suspends:
            self.status = "SUSPENDED"
        return {}


class FakeClassicPayPal:
    """apps/team/tests.py: a subscription made through PayPal's Classic API. The REST API doesn't know it and
    answers ResourceNotFound; the Classic API reads and cancels it."""

    def __init__(self, test):
        self.status = "Active"
        self.changes = []
        test.patch(profile_models.paypalrestsdk, "Api", return_value=self)
        self.classic_api = test.patch(Profile, "paypal_classic_api", return_value=self)

    def get(self, url):
        raise paypalrestsdk.ResourceNotFound(MagicMock())

    def get_recurring_payments_profile_details(self, profileid):
        return {"PROFILEID": profileid, "STATUS": self.status, "PROFILESTARTDATE": "2019-03-01T08:00:00Z"}

    def manage_recurring_payments_profile_status(self, profileid, action, note=None):
        self.changes.append((profileid, action))
        if action == "Cancel":
            self.status = "Cancelled"


@override_settings(**USAGE_PRICES)
class Test_TeamJoinOwnPlan(TeamProMixin, TestCase):
    """What joining does to a plan the teammate pays for on their own."""

    def subscriber(self, username, plan, provider, paid_through):
        user = self.reader(username, plan, premium_expire=paid_through)
        Profile.objects.filter(user=user).update(premium_renewal=True, active_provider=provider)
        return user

    def store_subscriber(self, username, payment_provider):
        user = self.reader(username, "premium", premium_expire=self.now + self.days(335))
        PaymentHistory.objects.create(
            user=user,
            payment_date=self.now - self.days(30),
            payment_amount=36,
            payment_provider=payment_provider,
        )
        return user

    def own_plan_preview(self, user):
        return self.get(user, "invite_preview", token=self.token)["invite"]["own_plan"]

    def accept(self, user):
        response = self.post(user, "accept_invite", token=self.token)
        self.assertEqual(response["code"], 1)
        return response["own_plan"]

    def test_joining_turns_off_a_stripe_renewal_at_the_period_end_and_keeps_usage_billing(self):
        paid_through = self.now + self.days(200)
        reader = self.subscriber("reader", "archive", "stripe", paid_through)
        Profile.objects.filter(user=reader).update(stripe_id="cus_reader", is_usage_billing=True)
        StripeIds.objects.create(user=reader, stripe_id="cus_reader")
        usage_sub = stripe_subscription("sub_usage", ["price_text_classifier", "price_image_classifier"])
        archive_sub = stripe_subscription("sub_archive", [Profile.plan_to_stripe_price("archive")])
        fake_stripe = FakeStripe(self, "cus_reader", [usage_sub, archive_sub])

        # A join the team refuses changes nothing.
        Team.objects.filter(pk=self.team.pk).update(seat_limit=1)
        self.assertEqual(self.post(reader, "accept_invite", token=self.token)["reason"], "seat_limit")
        self.assertEqual(fake_stripe.renewals_turned_off(), [])
        Team.objects.filter(pk=self.team.pk).update(seat_limit=10)

        self.assertEqual(self.own_plan_preview(reader)["on_join"], "renewal_off")
        own_plan = self.accept(reader)

        self.assertEqual((own_plan["subscription"], own_plan["on_join"]), ("stripe", "renewal_off"))
        self.assertEqual(fake_stripe.renewals_turned_off(), [("sub_archive", {"cancel_at_period_end": True})])
        for refused in (fake_stripe.cancel, fake_stripe.delete, fake_stripe.refund):
            refused.assert_not_called()
        self.assertEqual(self.premium_expire(reader), paid_through)
        [email] = self.mail_to(reader)
        self.assertIn(dateformat.format(paid_through, "F j, Y"), email.body)

        # What they paid for stays theirs once the seat ends.
        self.leave(reader)
        self.assertEqual(self.plan_of(reader), "archive")

    def test_joining_suspends_a_paypal_renewal_without_a_refund(self):
        reader = self.subscriber("reader", "premium", "paypal", self.now + self.days(300))
        Profile.objects.filter(user=reader).update(paypal_sub_id="I-TEAMJOINER")
        PaypalIds.objects.create(user=reader, paypal_sub_id="I-TEAMJOINER")
        fake_paypal = FakePayPal(self, "I-TEAMJOINER")

        own_plan = self.accept(reader)

        self.assertEqual((own_plan["subscription"], own_plan["on_join"]), ("paypal", "renewal_off"))
        self.assertEqual(fake_paypal.posts, ["/v1/billing/subscriptions/I-TEAMJOINER/suspend"])
        self.assertFalse(Profile.objects.get(user=reader).premium_renewal)
        self.assertEqual(len(self.mail_to(reader)), 1)

    def stripe_subscriber(self, username):
        user = self.subscriber(username, "archive", "stripe", self.now + self.days(200))
        Profile.objects.filter(user=user).update(stripe_id="cus_%s" % username)
        StripeIds.objects.create(user=user, stripe_id="cus_%s" % username)
        return user

    def held_join_task(self):
        """apps/team/tests.py: the next join's own plan task, kept in the queue until the test runs it."""
        held = self.patch(SettleOwnPlanOnJoin, "delay")
        return lambda: SettleOwnPlanOnJoin.apply(kwargs=held.call_args_list[0].kwargs).get()

    def test_a_join_task_turns_off_only_what_renewed_at_the_join(self):
        reader = self.stripe_subscriber("reader")
        archive_sub = stripe_subscription("sub_archive", [Profile.plan_to_stripe_price("archive")])
        fake_stripe = FakeStripe(self, "cus_reader", [archive_sub])
        run_join_task = self.held_join_task()
        self.accept(reader)
        # The join itself waits on neither Stripe nor PayPal.
        stripe.Subscription.list.assert_not_called()

        # A plan bought after joining is theirs to keep.
        fake_stripe.subscriptions.append(
            stripe_subscription(
                "sub_pro", [Profile.plan_to_stripe_price("pro")], created=self.now + self.days(1)
            )
        )
        run_join_task()

        self.assertEqual(fake_stripe.renewals_turned_off(), [("sub_archive", {"cancel_at_period_end": True})])
        self.assertEqual(len(self.mail_to(reader)), 1)

    def test_a_join_task_whose_seat_ended_first_turns_nothing_off(self):
        reader = self.stripe_subscriber("reader")
        archive_sub = stripe_subscription("sub_archive", [Profile.plan_to_stripe_price("archive")])
        fake_stripe = FakeStripe(self, "cus_reader", [archive_sub])
        run_join_task = self.held_join_task()
        self.accept(reader)
        self.leave(reader)
        fake_stripe.subscriptions.append(
            stripe_subscription(
                "sub_pro", [Profile.plan_to_stripe_price("pro")], created=self.now + self.days(1)
            )
        )
        mail.outbox = []

        run_join_task()

        self.assertEqual(fake_stripe.renewals_turned_off(), [])
        self.assertEqual(self.mail_to(reader), [])

    def test_a_renewal_stripe_or_paypal_wont_confirm_off_goes_to_staff_not_the_teammate(self):
        stripe_reader = self.stripe_subscriber("stripereader")
        fake_stripe = FakeStripe(
            self,
            "cus_stripereader",
            [stripe_subscription("sub_archive", [Profile.plan_to_stripe_price("archive")])],
        )
        fake_stripe.modify.side_effect = stripe.error.InvalidRequestError("No such subscription", None)
        paypal_reader = self.subscriber("paypalreader", "premium", "paypal", self.now + self.days(300))
        Profile.objects.filter(user=paypal_reader).update(paypal_sub_id="I-TEAMJOINER")
        PaypalIds.objects.create(user=paypal_reader, paypal_sub_id="I-TEAMJOINER")
        fake_paypal = FakePayPal(self, "I-TEAMJOINER")
        fake_paypal.suspends = False

        for user in (stripe_reader, paypal_reader):
            self.accept(user)

        for user in (stripe_reader, paypal_reader):
            self.assertEqual(self.mail_to(user), [])
        self.assertGreater(fake_stripe.modify.call_count, 1)
        self.assertGreater(len(fake_paypal.posts), 1)
        staff_notices = [call.kwargs["event_type"] for call in EmailStaffNotification.delay.call_args_list]
        self.assertEqual(staff_notices.count("team_own_plan_unconfirmed"), 2)

    def test_a_renewal_stripe_or_paypal_cant_read_goes_to_staff_after_retries_not_the_teammate(self):
        stripe_reader = self.stripe_subscriber("stripereader")
        fake_stripe = FakeStripe(
            self,
            "cus_stripereader",
            [stripe_subscription("sub_archive", [Profile.plan_to_stripe_price("archive")])],
        )
        stripe.Subscription.list.side_effect = stripe.error.APIConnectionError("timed out")
        paypal_reader = self.subscriber("paypalreader", "premium", "paypal", self.now + self.days(300))
        Profile.objects.filter(user=paypal_reader).update(paypal_sub_id="I-TEAMJOINER")
        PaypalIds.objects.create(user=paypal_reader, paypal_sub_id="I-TEAMJOINER")
        fake_paypal = FakePayPal(self, "I-TEAMJOINER")
        # A PayPal answer without the subscription's status.
        fake_paypal.get = lambda url: {"id": "I-TEAMJOINER"}

        for user in (stripe_reader, paypal_reader):
            self.accept(user)

        for user in (stripe_reader, paypal_reader):
            self.assertEqual(self.mail_to(user), [])
            self.assertEqual(self.plan_of(user), "pro")
        self.assertEqual(fake_stripe.renewals_turned_off(), [])
        self.assertGreater(stripe.Subscription.list.call_count, 1)
        staff_notices = [call.kwargs["event_type"] for call in EmailStaffNotification.delay.call_args_list]
        self.assertEqual(staff_notices.count("team_own_plan_unconfirmed"), 2)

    def classic_paypal_subscriber(self, username):
        user = self.subscriber(username, "premium", "paypal", self.now + self.days(300))
        Profile.objects.filter(user=user).update(paypal_sub_id="I-CLASSIC")
        PaypalIds.objects.create(user=user, paypal_sub_id="I-CLASSIC")
        return user

    def test_joining_cancels_a_classic_paypal_renewal_through_the_classic_api(self):
        reader = self.classic_paypal_subscriber("reader")
        classic_paypal = FakeClassicPayPal(self)

        self.accept(reader)

        self.assertEqual(classic_paypal.changes, [("I-CLASSIC", "Cancel")])
        self.assertEqual(len(self.mail_to(reader)), 1)

    def test_a_classic_paypal_renewal_paypal_cant_read_goes_to_staff_not_the_teammate(self):
        reader = self.classic_paypal_subscriber("reader")
        FakeClassicPayPal(self).classic_api.return_value = None

        self.accept(reader)

        self.assertEqual(self.mail_to(reader), [])
        staff_notices = [call.kwargs["event_type"] for call in EmailStaffNotification.delay.call_args_list]
        self.assertEqual(staff_notices, ["team_own_plan_unconfirmed"])

    def test_store_subscribers_are_told_to_cancel_in_their_own_store(self):
        ios_reader = self.store_subscriber("iosreader", "ios-subscription")
        android_reader = self.store_subscriber("androidreader", "android-archive")

        for user, store, store_domain in (
            (ios_reader, "app_store", "apps.apple.com"),
            (android_reader, "play", "play.google.com"),
        ):
            self.assertEqual(self.own_plan_preview(user)["on_join"], "cancel_in_store")
            own_plan = self.accept(user)
            self.assertEqual(own_plan["subscription"], store)
            self.assertIn(store_domain, own_plan["manage_url"])
            [email] = self.mail_to(user)
            self.assertIn(store_domain, email.body)

    def test_someone_without_a_renewing_plan_of_their_own_gets_no_email(self):
        free_reader = self.reader("freereader", "free")
        # Renewal already off: their plan runs out on its own date.
        cancelled = self.reader("cancelled", "premium", premium_expire=self.now + self.days(100))
        Profile.objects.filter(user=cancelled).update(active_provider="stripe", premium_renewal=False)
        lapsed_store = self.store_subscriber("lapsedstore", "ios-subscription")
        Profile.objects.filter(user=lapsed_store).update(premium_expire=self.now - self.days(1))

        for user in (free_reader, cancelled, lapsed_store):
            self.assertIsNone(self.own_plan_preview(user)["subscription"])
            self.join(user)

        self.assertEqual(mail.outbox, [])

    def test_a_lapsed_team_coming_back_cancels_and_emails_nothing_again(self):
        stripe_reader = self.subscriber("stripereader", "archive", "stripe", self.now + self.days(200))
        Profile.objects.filter(user=stripe_reader).update(stripe_id="cus_reader")
        StripeIds.objects.create(user=stripe_reader, stripe_id="cus_reader")
        fake_stripe = FakeStripe(
            self,
            "cus_reader",
            [stripe_subscription("sub_archive", [Profile.plan_to_stripe_price("archive")])],
        )
        ios_reader = self.store_subscriber("iosreader", "ios-subscription")
        for user in (stripe_reader, ios_reader):
            self.join(user)
        deactivate_team(self.team)
        # While the team was off, the reader turned their own renewal back on.
        Profile.objects.filter(user=stripe_reader).update(premium_renewal=True)
        mail.outbox = []

        activate_team(self.team)

        self.assertEqual(self.plan_of(stripe_reader), "pro")
        self.assertEqual(len(fake_stripe.renewals_turned_off()), 1)
        self.assertEqual(mail.outbox, [])


class Test_TeamProSeatEndsMidChange(TeamProMixin, TestCase):
    """A plan of the teammate's own that changes at the moment their seat ends is applied to the plan the seat's
    end left them on."""

    def ending_the_seat_at_the_grant_lookup(self, user):
        """apps/team/tests.py: the seat ends right after apps/profile/models.py has looked up the grant, before it
        records anything on it."""
        lookup = profile_models.team_pro_grant
        seat = TeamMember.active_membership(user)
        ended = []

        def lookup_then_seat_ends(user_id):
            grant = lookup(user_id)
            if not ended:
                ended.append(True)
                seat.leave()
            return grant

        return patch.object(profile_models, "team_pro_grant", side_effect=lookup_then_seat_ends)

    def test_a_plan_bought_as_the_seat_ends_is_applied(self):
        reader = self.reader("reader", "free", feeds=2)
        self.join(reader)
        # Loaded during the seat, as a payment webhook loads it.
        profile = Profile.objects.get(user=reader)

        with self.ending_the_seat_at_the_grant_lookup(reader):
            profile.activate_archive_extra()

        self.assertEqual(self.plan_of(reader), "archive_extra")
        self.assertEqual(self.muted_sites(reader), 0)

    def test_an_own_plan_ending_as_the_seat_ends_is_not_put_back(self):
        reader = self.reader("reader", "premium", premium_expire=self.now + self.days(100))
        self.join(reader)
        profile = Profile.objects.get(user=reader)

        with self.ending_the_seat_at_the_grant_lookup(reader):
            profile.deactivate_premium()

        self.assertEqual(self.plan_of(reader), "free")

    def test_a_credit_given_as_the_seat_ends_is_applied(self):
        reader = self.reader("reader", "free")
        self.join(reader)
        profile = Profile.objects.get(user=reader)

        with self.ending_the_seat_at_the_grant_lookup(reader):
            profile.extend_premium_by_days(365, tier="archive")

        self.assertEqual(self.plan_of(reader), "archive")

    def test_a_stripe_purchase_whose_history_sync_overlaps_the_seat_ending_is_applied(self):
        # The trial this account once had ran out long ago, so a seat ending before the purchase's paid through
        # date is synced puts it on free.
        reader = self.reader("reader", "free", premium_expire=self.now - self.days(100))
        Profile.objects.filter(user=reader).update(stripe_id="cus_reader")
        StripeIds.objects.create(user=reader, stripe_id="cus_reader")
        self.join(reader)
        FakeStripe(
            self, "cus_reader", [stripe_subscription("sub_pro", [Profile.plan_to_stripe_price("pro")])]
        )
        seat = TeamMember.active_membership(reader)
        charge = MagicMock(created=int(self.now.timestamp()), status="succeeded", amount=2900, refunded=False)

        def charges_as_the_seat_ends(**kwargs):
            seat.leave()
            return MagicMock(data=[charge])

        self.patch(stripe.Charge, "list", side_effect=charges_as_the_seat_ends)

        Profile.objects.get(user=reader).activate_pro()

        self.assertEqual(self.plan_of(reader), "pro")
        self.assertGreater(self.premium_expire(reader), self.now)


class Test_TeamProUpkeep(TeamProMixin, TestCase):
    def test_paid_counts_leave_teammates_out_and_count_them_as_seats(self):
        MStatistics.objects(key__startswith="munin:users_").delete()
        Profile.objects.filter(user=self.owner).update(**PLANS["free"])
        self.reader("subscriber", "pro", premium_expire=self.now + self.days(20))
        for username in ("first", "second", "third", "leaver"):
            self.join(self.reader(username, "free"))
        self.leave(User.objects.get(username="leaver"))
        # The owner of a team someone pays for counts as paying, not as a seat.
        self.pay(self.reader("payingowner"), self.now + self.days(31))

        body = self.client_for(None).get("/monitor/users").content.decode("utf-8")

        counts = dict(re.findall(r'users\{category="(\w+)"\} (\d+)', body))
        self.assertEqual(
            {category: counts[category] for category in ("premium", "archive", "pro", "team_seats")},
            {"premium": "2", "archive": "2", "pro": "2", "team_seats": "3"},
        )

    def test_the_hourly_task_puts_back_pro_a_trial_expiry_took_from_a_new_teammate(self):
        reader = self.reader("reader", "trial", premium_expire=self.now - self.days(1))
        outsider = self.reader("outsider", "free")
        # The nightly expiry loaded the trial before the reader joined. They join while its email goes out, and
        # it then ends the trial on the profile it loaded.
        with patch.object(Profile, "send_premium_trial_expire_email", side_effect=lambda: self.join(reader)):
            PremiumExpire()
        self.assertEqual(self.plan_of(reader), "premium")

        TeamProGrants()

        self.assertEqual([self.plan_of(user) for user in (reader, outsider)], ["pro", "free"])

    def test_leaving_keeps_whether_the_account_can_start_a_trial(self):
        never_tried = self.reader("nevertried", "free")
        Profile.objects.filter(user=never_tried).update(is_premium_trial=None)
        used_trial = self.reader("usedtrial", "free")
        trial_ran_out = self.reader("trialranout", "trial", premium_expire=self.now + self.days(5))
        readers = (never_tried, used_trial, trial_ran_out)
        for user in readers:
            self.join(user)
        TeamProGrant.objects.filter(user=trial_ran_out).update(own_trial_expire=self.now - self.days(1))

        for user in readers:
            self.leave(user)

        self.assertEqual(
            [Profile.objects.get(user=user).start_premium_trial() for user in readers], [True, False, False]
        )

    def test_a_stripe_switch_from_archive_extra_to_archive_during_the_seat_is_kept(self):
        reader = self.reader("reader", "archive_extra", premium_expire=self.now + self.days(200))
        Profile.objects.filter(user=reader).update(stripe_id="cus_reader")
        StripeIds.objects.create(user=reader, stripe_id="cus_reader")
        self.join(reader)
        archive_price = Profile.plan_to_stripe_price("archive")
        FakeStripe(self, "cus_reader", [stripe_subscription("sub_archive", [archive_price])])
        self.patch(
            stripe.Subscription, "retrieve", return_value={"status": "active", "plan": {"id": archive_price}}
        )

        stripe_subscription_updated(
            None,
            {
                "data": {
                    "object": {
                        "id": "sub_archive",
                        "customer": "cus_reader",
                        "plan": {"id": archive_price, "active": True},
                        "cancel_at": None,
                        "items": {"data": []},
                    }
                }
            },
        )
        self.assertEqual(self.plan_of(reader), "pro")

        self.leave(reader)
        self.assertEqual(self.plan_of(reader), "archive")


class TeamSitesMixin(TeamProMixin):
    """apps/team/tests.py: Premium Pro's site limit is patched down to three, so a team reaches it with a few rows.
    The owner, alexis and casey are on the team. The owner and alexis both follow "shared", alexis follows
    "followed" and has "muted" muted, and a former teammate who still pays for their own plan follows "former".
    That's two of the three sites counted, because a site counts once and only while someone on the team follows it
    actively, so one site of room is left. Casey has none yet."""

    def setUp(self):
        super().setUp()
        self.patch(Profile, "PRO_FEED_LIMIT", new=3)
        self.patch(MaintainFeedSubscriptions, "delay")
        User.objects.filter(pk=self.owner.pk).update(username="editor_in_chief")
        Profile.objects.filter(user=self.owner).update(**PLANS["pro"])
        self.shared, self.followed, self.muted, self.former, self.new, self.newer = (
            self.site(name) for name in ("shared", "followed", "muted", "former", "new", "newer")
        )
        self.follow(self.owner, self.shared)
        self.alexis = self.reader("alexis")
        self.join(self.alexis)
        self.follow(self.alexis, self.shared, self.followed)
        self.follow(self.alexis, self.muted, active=False)
        former = self.reader("formerteammate", "premium", premium_expire=self.now + self.days(30))
        self.join(former)
        self.follow(former, self.former)
        self.leave(former)
        self.casey = self.reader("casey")
        self.join(self.casey)

    def site(self, name):
        return Feed.objects.create(
            feed_address=urlnorm.normalize("https://%s.example/feed.xml" % name),
            feed_link=urlnorm.normalize("https://%s.example/" % name),
            feed_title=name,
            num_subscribers=20,
        )

    def follow(self, user, *feeds, active=True):
        for feed in feeds:
            UserSubscription.objects.create(user=user, feed=feed, active=active)

    def active_sites(self, user):
        return set(
            UserSubscription.objects.filter(user=user, active=True).values_list("feed__feed_title", flat=True)
        )

    def reader_post(self, user, path, **data):
        return json.decode(self.client_for(user).post("/reader/%s" % path, data).content)

    def add_url(self, user, feed):
        with patch("apps.reader.views.validate_public_url"), patch.object(
            Feed, "get_feed_from_url", return_value=feed
        ):
            return self.reader_post(user, "add_url", url=feed.feed_address)

    def assert_team_refusal(self, message):
        self.assertIn("Newsroom", message)
        self.assertIn("editor_in_chief", message)


class Test_TeamSiteLimit(TeamSitesMixin, TestCase):
    def test_adding_a_site_stops_at_the_teams_limit_except_for_sites_it_already_follows(self):
        self.assertEqual(self.add_url(self.casey, self.new)["code"], 1)

        refused = self.add_url(self.casey, self.newer)
        self.assertEqual(refused["code"], -1)
        self.assert_team_refusal(refused["message"])
        self.assertEqual(self.add_url(self.casey, self.followed)["code"], 1)
        self.assertEqual(self.active_sites(self.casey), {"new", "followed"})

    def test_the_owner_of_a_team_staff_started_is_held_to_its_limit(self):
        staffer = self.reader("staffer")
        User.objects.filter(pk=staffer.pk).update(is_staff=True)
        desk = Team.objects.get(pk=self.post(staffer, "create", name="Desk")["team"]["id"])
        deskmate = self.reader("deskmate")
        self.join(deskmate, self.join_link_token(desk, staffer))
        self.follow(deskmate, self.shared, self.followed, self.new)

        refused = self.add_url(staffer, self.newer)

        self.assertEqual(refused["code"], -1)
        self.assertIn("Desk", refused["message"])
        self.assertEqual(self.active_sites(staffer), set())

    def test_batch_subscribe_stops_at_the_teams_limit(self):
        self.follow(self.casey, self.new)

        response = self.reader_post(self.casey, "add_feeds", feed_ids=[self.newer.pk, self.followed.pk])

        results = {result["feed_id"]: result for result in response["results"]}
        self.assertEqual([results[feed.pk]["code"] for feed in (self.newer, self.followed)], [-1, 1])
        self.assert_team_refusal(results[self.newer.pk]["message"])
        self.assertEqual(self.active_sites(self.casey), {"new", "followed"})

    def test_unmuting_stops_at_the_teams_limit(self):
        self.follow(self.casey, self.new)
        self.follow(self.casey, self.newer, self.followed, active=False)

        refused = self.reader_post(self.casey, "set_feed_mute", feed_id=self.newer.pk, mute="false")
        unmuted = self.reader_post(self.casey, "set_feed_mute", feed_id=self.followed.pk, mute="false")

        self.assertEqual((refused["code"], unmuted["code"]), (-1, 1))
        self.assert_team_refusal(refused["message"])
        self.assertEqual(self.active_sites(self.casey), {"new", "followed"})

    def test_the_feed_chooser_swaps_sites_within_the_teams_limit(self):
        self.follow(self.casey, self.new)
        self.follow(self.casey, self.newer, self.followed, active=False)

        too_many = self.reader_post(
            self.casey, "save_feed_chooser", approved_feeds=[self.new.pk, self.newer.pk, self.followed.pk]
        )
        self.assert_team_refusal(too_many["message"])
        self.assertEqual(self.active_sites(self.casey), {"new", "followed"})

        # Letting go of "new" makes room for "newer".
        swapped = self.reader_post(
            self.casey, "save_feed_chooser", approved_feeds=[self.newer.pk, self.followed.pk]
        )
        self.assertNotIn("message", swapped)
        self.assertEqual(self.active_sites(self.casey), {"newer", "followed"})

    def test_an_opml_import_makes_active_only_what_fits(self):
        self.follow(self.casey, self.new)
        outlines = "".join(
            '<outline title="%s" type="rss" xmlUrl="%s" htmlUrl="%s" />'
            % (feed.feed_title, feed.feed_address, feed.feed_link)
            for feed in (self.newer, self.followed)
        )

        casey = User.objects.get(pk=self.casey.pk)
        OPMLImporter('<opml version="1.0"><body>%s</body></opml>' % outlines, casey).process()

        self.assertEqual(self.active_sites(self.casey), {"new", "followed"})
        self.assertTrue(UserSubscription.objects.filter(user=self.casey, feed=self.newer).exists())

    def test_turning_sites_back_on_for_an_account_with_none_active_stops_at_the_limit(self):
        self.follow(self.casey, self.new, self.newer, self.followed, active=False)
        UserSubscriptionFolders.objects.create(
            user=self.casey, folders=json.encode([self.new.pk, self.newer.pk, self.followed.pk])
        )

        UserSubscriptionFolders.objects.get(user=self.casey).auto_activate()

        self.assertEqual(self.active_sites(self.casey), {"new", "followed"})

    def test_a_web_feed_stops_at_the_teams_limit(self):
        self.follow(self.casey, self.new)
        url = "https://pages.example/news"
        self.addCleanup(lambda: MWebFeedConfig.objects(url=url).delete())

        with patch("apps.webfeed.views.validate_public_url"):
            response = json.decode(
                self.client_for(self.casey)
                .post(
                    "/webfeed/subscribe",
                    {"url": url, "variant_index": 0, "story_container_xpath": "//li", "title_xpath": ".//a"},
                )
                .content
            )

        self.assertEqual(response["code"], -1)
        self.assert_team_refusal(response["message"])
        self.assertEqual(self.active_sites(self.casey), {"new"})

    def test_timed_mutes_running_out_come_back_only_as_far_as_the_limit(self):
        self.follow(self.casey, self.new)
        self.follow(self.casey, self.newer, self.followed, active=False)
        UserSubscriptionFolders.objects.create(
            user=self.casey, folders=json.encode([self.new.pk, self.newer.pk, self.followed.pk])
        )
        fetches = self.patch(ScheduleImmediateFetches, "apply_async")

        for flat in ("true", "false"):
            UserSubscription.objects.filter(user=self.casey, feed__in=(self.newer, self.followed)).update(
                active=False, mute_expires_at=self.now - self.days(1)
            )
            fetches.reset_mock()

            response = self.client_for(self.casey).get("/reader/feeds", {"flat": flat})
            feeds = json.decode(response.content)["feeds"]

            self.assertEqual(self.active_sites(self.casey), {"new", "followed"})
            listed_active = {feed["feed_title"] for feed in feeds.values() if feed["active"]}
            self.assertEqual(listed_active, {"new", "followed"})
            scheduled = {
                feed_id for call in fetches.call_args_list for feed_id in call.kwargs["kwargs"]["feed_ids"]
            }
            self.assertNotIn(self.newer.pk, scheduled)

    def test_joining_past_the_limit_mutes_only_the_joiners_newest_sites(self):
        joiner = self.reader("joiner", "premium", premium_expire=self.now + self.days(30))
        self.follow(joiner, self.followed, self.new, self.newer)

        self.join(joiner)

        self.assertEqual(self.active_sites(joiner), {"followed", "new"})
        self.assertEqual(self.active_sites(self.alexis), {"shared", "followed"})
        self.assertEqual(self.active_sites(self.owner), {"shared"})

    def test_a_free_account_joining_gets_back_only_what_fits_oldest_first(self):
        joiner = self.reader("joiner")
        self.follow(joiner, self.newer, self.followed, self.new, active=False)

        self.join(joiner)

        self.assertEqual(self.active_sites(joiner), {"newer", "followed"})

    def test_an_account_on_no_team_keeps_the_limits_it_had(self):
        solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))
        self.follow(solo, self.shared, self.followed, self.muted)
        self.follow(solo, self.new, active=False)

        self.assertEqual(self.add_url(solo, self.newer)["code"], 1)
        unmuted = self.reader_post(solo, "set_feed_mute", feed_id=self.new.pk, mute="false")
        self.assertEqual(unmuted["code"], 1)

    def test_a_full_team_leaves_the_web_client_to_ask_the_server_about_each_site(self):
        self.follow(self.casey, self.new)
        solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))

        def limits_shown(user):
            page = self.client_for(user).get(reverse("index")).content.decode("utf-8")
            return re.findall(r"'(?:max|add)_feed_limit'\s*:\s*(\w+)", page)

        self.assertEqual(limits_shown(self.casey), limits_shown(solo))


class Test_TeamSiteLimitAtOnce(TeamSitesMixin, TransactionTestCase):
    def test_two_teammates_adding_the_last_site_at_once_leaves_one_out(self):
        def add(user, feed):
            return lambda: self.reader_post(user, "add_feeds", feed_ids=[feed.pk])

        casey_response, alexis_response = self.while_held(
            self.team.lock, add(self.alexis, self.newer), add(self.casey, self.new)
        )

        self.assertEqual(casey_response["code"], 1)
        self.assertEqual(alexis_response["code"], -1)
        self.assert_team_refusal(alexis_response["message"])
        self.assertEqual(
            self.active_sites(self.casey) | self.active_sites(self.alexis), {"shared", "followed", "new"}
        )


class Test_TeamSharedAllowances(TeamProMixin, TestCase):
    """The owner, alexis and brooke are on the team. Listen, Ask AI and the Archive Assistant each give the team
    one allowance between them, counted against the owner."""

    def setUp(self):
        super().setUp()
        for document in (MListenUsage, MAskAIUsage, MAITranscriptionUsage, MArchiveAssistantUsage):
            document.drop_collection()
            self.addCleanup(document.drop_collection)
        Profile.objects.filter(user=self.owner).update(**PLANS["pro"])
        self.alexis = self.reader("alexis")
        self.brooke = self.reader("brooke")
        for user in (self.alexis, self.brooke):
            self.join(user)
        # apps/team/tests.py: Mongo keeps milliseconds, so usage saved right after a join could read as before it.
        TeamMember.objects.filter(team=self.team).update(joined_date=self.now - datetime.timedelta(minutes=1))
        self.week_start = ListenUsageTracker(self.fresh(self.owner)).week_window()[0]

    def fresh(self, user):
        return User.objects.get(pk=user.pk)

    def at(self, fraction):
        """apps/team/tests.py: a moment between the start of the owner's Listen week and now."""
        now = datetime.datetime.utcnow()
        return self.week_start + (now - self.week_start) * fraction

    def listened(self, user, hours, at=None):
        MListenUsage(
            user_id=user.pk, kind="segment", seconds=hours * 3600, cached=False, created_at=at or self.at(1)
        ).save()

    def can_listen(self, user):
        return ListenUsageTracker(self.fresh(user)).check_segment("900:story", cached=False)

    def used(self, document, user, count):
        document.objects.insert([document(user_id=user.pk) for _ in range(count)])

    def test_listen_is_one_weekly_allowance_for_the_whole_team(self):
        outsider = self.reader("outsider", "pro", premium_expire=self.now + self.days(30))
        self.listened(outsider, 9)
        self.listened(self.owner, 4)
        self.listened(self.alexis, 5)
        self.assertTrue(self.can_listen(self.brooke)[0])

        self.listened(self.brooke, 1)

        for user in (self.owner, self.alexis, self.brooke):
            allowed, reason, message = self.can_listen(user)
            self.assertEqual((allowed, reason), (False, "cap_reached"))
        self.assertIn("Newsroom", message)
        self.assertNotIn("alexis", message)
        self.assertTrue(self.can_listen(outsider)[0])

    def test_only_listening_while_on_the_team_counts_for_it(self):
        leaver = self.reader("leaver")
        self.join(leaver)
        self.leave(leaver)
        TeamMember.objects.filter(user=leaver).update(joined_date=self.at(0.3), removed_date=self.at(0.6))
        self.listened(leaver, 9, at=self.at(0.2))
        self.listened(leaver, 2, at=self.at(0.4))
        self.listened(leaver, 9, at=self.at(0.8))

        self.assertEqual(ListenUsageTracker(self.fresh(self.alexis)).seconds_used(), 2 * 3600)

    def test_a_teammate_who_left_and_came_back_still_counts_their_first_seat(self):
        TeamMember.objects.filter(user=self.alexis).update(joined_date=self.at(0.1))
        self.leave(self.alexis)
        TeamMember.objects.filter(user=self.alexis).update(removed_date=self.at(0.4))
        self.join(self.alexis)
        TeamMember.objects.filter(user=self.alexis).update(joined_date=self.at(0.8))
        self.listened(self.alexis, 3, at=self.at(0.2))
        self.listened(self.alexis, 9, at=self.at(0.6))
        self.listened(self.alexis, 1, at=self.at(0.9))

        self.assertEqual(ListenUsageTracker(self.fresh(self.brooke)).seconds_used(), 4 * 3600)

    def test_only_a_reset_of_the_owners_starts_the_teams_week_over(self):
        self.listened(self.alexis, 10, at=self.now - datetime.timedelta(seconds=30))
        # A reset brooke had on their own before joining is not the team's.
        MListenUsage(user_id=self.brooke.pk, kind="reset", reason="manual").save()
        self.assertFalse(self.can_listen(self.brooke)[0])

        staff = User.objects.create_user(username="staffer", is_staff=True)
        self.client_for(staff).post("/listen/staff_usage", {"user_id": self.owner.pk})

        self.assertTrue(self.can_listen(self.alexis)[0])

    def test_after_the_team_lapses_each_teammate_listens_on_their_own(self):
        paying = self.reader("paying", "pro", premium_expire=self.now + self.days(30))
        self.join(paying)
        self.listened(self.alexis, 10)
        self.assertFalse(self.can_listen(paying)[0])

        deactivate_team(self.team)

        self.assertTrue(self.can_listen(paying)[0])

    def test_ask_ai_and_transcription_are_one_daily_allowance_for_the_team(self):
        self.used(MAskAIUsage, self.owner, 60)
        self.used(MAskAIUsage, self.alexis, 39)
        self.assertTrue(AskAIUsageTracker(self.fresh(self.brooke)).can_use()[0])

        self.used(MAskAIUsage, self.brooke, 1)

        allowed, message = AskAIUsageTracker(self.fresh(self.alexis)).can_use()
        self.assertFalse(allowed)
        self.assertIn("Newsroom", message)
        self.used(MAITranscriptionUsage, self.owner, 100)
        self.used(MAITranscriptionUsage, self.brooke, 10)
        self.assertTrue(TranscriptionUsageTracker(self.fresh(self.alexis)).is_over_quota())

    def test_after_a_hand_over_the_teams_allowances_follow_its_new_owner(self):
        Profile.objects.filter(user=self.alexis).update(timezone="Asia/Tokyo")
        self.listened(self.owner, 6)
        self.used(MAskAIUsage, self.owner, 99)
        self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.alexis.pk)
        self.post(self.alexis, "accept_transfer", team_id=self.team.pk)
        self.listened(self.brooke, 4)
        self.used(MAskAIUsage, self.alexis, 1)

        # What the old owner used before the hand over counts as a teammate's, in the new owner's days and weeks.
        scope = team_scope(self.fresh(self.brooke))
        self.assertEqual((scope.owner_id, str(scope.owner_timezone)), (self.alexis.pk, "Asia/Tokyo"))
        self.assertFalse(self.can_listen(self.alexis)[0])
        self.assertFalse(AskAIUsageTracker(self.fresh(self.brooke)).can_use()[0])
        # A staff reset for any of them starts the team's week over.
        staff = User.objects.create_user(username="staffer", is_staff=True)
        self.client_for(staff).post("/listen/staff_usage", {"user_id": self.owner.pk})
        self.assertTrue(self.can_listen(self.brooke)[0])

    def test_the_archive_assistant_is_one_daily_allowance_for_the_team(self):
        self.used(MArchiveAssistantUsage, self.owner, 60)
        self.used(MArchiveAssistantUsage, self.alexis, 39)
        self.assertTrue(MArchiveAssistantUsage.can_use(self.fresh(self.brooke))[0])

        self.used(MArchiveAssistantUsage, self.brooke, 1)

        allowed, message = MArchiveAssistantUsage.can_use(self.fresh(self.alexis))
        self.assertFalse(allowed)
        self.assertIn("Newsroom", message)


class Test_TeamLookupCost(TeamProMixin, TestCase):
    """Listen, Ask AI, the Archive Assistant and adding a site run on every request of their kind. An account that
    isn't Pro is on no team, so it never looks one up, and a Pro account looks once."""

    def team_lookups(self, user, run):
        user = User.objects.get(pk=user.pk)
        with CaptureQueriesContext(connection) as queries:
            run(user)
        return len([query for query in queries.captured_queries if '"team_' in query["sql"]])

    def test_accounts_not_on_a_team_look_one_up_at_most_once(self):
        feed = Feed.objects.create(feed_address="https://desk.example/feed.xml", num_subscribers=20)
        checks = {
            "listen": lambda user: ListenUsageTracker(user).check_segment("900:story", cached=False),
            "ask_ai": lambda user: AskAIUsageTracker(user).can_use(),
            "archive_assistant": lambda user: MArchiveAssistantUsage.can_use(user),
            "add_site": lambda user: UserSubscription.add_subscription(user, feed.feed_address, folder=""),
        }
        free = self.reader("free")
        pro = self.reader("pro", "pro", premium_expire=self.now + self.days(30))

        with patch.object(Feed, "get_feed_from_url", return_value=feed):
            for name, check in checks.items():
                with self.subTest(check=name):
                    self.assertEqual(self.team_lookups(free, check), 0)
                    self.assertEqual(self.team_lookups(pro, check), 1)


class Test_TeamBilling(TeamProMixin, TestCase):
    """apps/team/billing.py: a payment for a team plan that a provider confirmed."""

    def test_the_first_payment_starts_a_team_with_the_owner_on_pro_as_their_own_plan(self):
        buyer = self.reader("buyer", "free", feeds=2)
        paid_through = self.now + self.days(31)

        payment = self.pay(buyer, paid_through)

        self.assertTrue(payment.created)
        team = self.owned_team(buyer)
        self.assertEqual((team.status, team.paid_through), (Team.STATUS_ACTIVE, paid_through))
        self.assertEqual(self.plan_of(buyer), "pro")
        self.assertEqual(self.muted_sites(buyer), 0)
        EmailNewPremiumPro.delay.assert_not_called()
        EmailStaffPremiumUpgrade.delay.assert_called_once_with(
            user_id=buyer.pk, tier=Team.PLAN_TEAM, previous_tier="free"
        )
        [welcome] = self.mail_to(buyer)
        self.assertIn("?next=team", welcome.body)

    def test_renewals_move_the_paid_period_only_forward_and_welcome_nobody_again(self):
        buyer = self.reader("buyer", "free")
        first_period = self.now + self.days(31)
        second_period = first_period + self.days(31)
        self.pay(buyer, first_period)
        mail.outbox = []

        renewal = self.pay(buyer, second_period)
        late_notice = self.pay(buyer, first_period)

        self.assertFalse(renewal.created or late_notice.created)
        self.assertEqual(self.owned_team(buyer).paid_through, second_period)
        self.assertEqual(self.premium_expire(buyer), second_period)
        self.assertEqual(mail.outbox, [])
        EmailStaffPremiumUpgrade.delay.assert_called_once()

    def test_someone_with_a_seat_on_another_team_gets_no_team_and_keeps_their_own_plan(self):
        own_paid_through = self.now + self.days(100)
        reader = self.reader("reader", "premium", premium_expire=own_paid_through)
        self.join(reader)

        payment = self.pay(reader, self.now + self.days(31))

        self.assertEqual(payment.reason, "on_team")
        self.assertIsNone(self.owned_team(reader))
        self.assertEqual(TeamProGrant.objects.get(user=reader).own_tier, TeamProGrant.TIER_PREMIUM)
        self.assertEqual(self.premium_expire(reader), own_paid_through)
        self.assertEqual(self.staff_events(), ["team_purchase_on_team"])

        # A seat on a team whose plan has lapsed is still a seat.
        deactivate_team(self.team)
        self.assertEqual(self.pay(reader, self.now + self.days(31)).reason, "on_team")
        self.assertIsNone(self.owned_team(reader))
        self.assertEqual(self.plan_of(reader), "premium")

    def test_the_hourly_task_lapses_a_team_a_day_after_its_paid_period_and_never_an_open_comp(self):
        renewing, overdue, comped = (self.reader(username) for username in ("renewing", "overdue", "comped"))
        self.pay(renewing, self.now - datetime.timedelta(hours=12))
        self.pay(overdue, self.now + self.days(31))
        Team.objects.filter(owner=overdue).update(paid_through=self.now - self.days(3))
        self.pay(comped, None, provider=Team.PROVIDER_COMP, reference="staff")

        TeamProGrants()

        self.assertEqual(
            [self.owned_team(user).status for user in (renewing, overdue, comped)],
            [Team.STATUS_ACTIVE, Team.STATUS_INACTIVE, Team.STATUS_ACTIVE],
        )

    def test_a_renewal_landing_while_the_hourly_task_lapses_the_team_keeps_it(self):
        buyer = self.reader("buyer")
        team = self.pay(buyer, self.now + self.days(31)).team
        reader = self.reader("reader")
        self.join(reader, self.join_link_token(team, buyer))
        Team.objects.filter(pk=team.pk).update(paid_through=self.now - self.days(2))

        def renewed_first(team, **kwargs):
            # The renewal commits after the task chose the team and before it locks the team's row.
            self.pay(buyer, self.now + self.days(29))
            return deactivate_team(team, **kwargs)

        with patch("apps.team.tasks.deactivate_team", side_effect=renewed_first):
            TeamProGrants()

        self.assertEqual(self.owned_team(buyer).status, Team.STATUS_ACTIVE)
        self.assertEqual(self.plan_of(reader), "pro")

    def test_only_a_comp_makes_a_team_never_lapse_and_no_payment_ends_one(self):
        comped = self.reader("comped")
        self.pay(comped, None, provider=Team.PROVIDER_COMP, reference="staff")
        paying = self.reader("paying")
        paid_through = self.now + self.days(31)
        self.pay(paying, paid_through)

        self.assertEqual(self.pay(comped, self.now + self.days(31)).reason, "comped")
        self.assertEqual(self.pay(paying, None).reason, "no_paid_through")

        comp_team = self.owned_team(comped)
        self.assertEqual((comp_team.billing_provider, comp_team.paid_through), (Team.PROVIDER_COMP, None))
        self.assertEqual(self.owned_team(paying).paid_through, paid_through)
        self.assertEqual(self.staff_events(), ["team_comp_paid", "team_payment_without_date"])

    def test_paying_in_a_second_place_bills_the_team_through_the_newest_and_tells_staff(self):
        buyer = self.reader("buyer")
        newer_period = self.now + self.days(31)
        self.pay(buyer, self.now + self.days(20), reference="sub_first")
        # A renewal of the subscription that bills the team is no second place.
        self.pay(buyer, self.now + self.days(25), reference="sub_first")
        self.assertEqual(self.staff_events(), [])

        self.pay(buyer, newer_period, plan=Team.PLAN_TEAM_ENTERPRISE, reference="sub_second")

        team = self.owned_team(buyer)
        self.assertEqual(
            (team.plan, team.billing_provider, team.billing_reference, team.paid_through),
            (Team.PLAN_TEAM_ENTERPRISE, Team.PROVIDER_STRIPE, "sub_second", newer_period),
        )
        self.assertEqual(self.staff_events(), ["team_paid_twice"])

    def test_an_older_payment_arriving_late_changes_nothing_a_newer_one_set(self):
        buyer = self.reader("buyer")
        older_period, older_paid_at = self.now + self.days(20), self.now - self.days(11)
        newer_period, newer_paid_at = self.now + self.days(31), self.now
        newer_payment = dict(plan=Team.PLAN_TEAM_ENTERPRISE, reference="sub_newer", paid_at=newer_paid_at)
        self.pay(buyer, older_period, reference="sub_older", paid_at=older_paid_at)
        self.pay(buyer, newer_period, **newer_payment)
        staff_events = self.staff_events()

        # The older subscription's notice again, delayed or replayed, and a repeat of the newer one's.
        self.pay(buyer, older_period, reference="sub_older", paid_at=older_paid_at)
        self.pay(buyer, newer_period, **newer_payment)

        team = self.owned_team(buyer)
        self.assertEqual(
            (team.plan, team.billing_reference, team.paid_through),
            (Team.PLAN_TEAM_ENTERPRISE, "sub_newer", newer_period),
        )
        self.assertEqual(self.staff_events(), staff_events)

    def test_a_payment_for_a_period_that_has_lapsed_brings_back_and_starts_nothing(self):
        buyer = self.reader("buyer")
        team = self.pay(buyer, self.now + self.days(31)).team
        reader = self.reader("reader")
        self.join(reader, self.join_link_token(team, buyer))
        old_period = self.now - self.days(3)
        self.lapse(buyer, days_ago=3)
        mail.outbox = []

        replay = self.pay(buyer, old_period, paid_at=self.now - self.days(34))
        self.committed(TeamProGrants)

        self.assertEqual(replay.reason, "lapsed")
        self.assertEqual(self.owned_team(buyer).status, Team.STATUS_INACTIVE)
        self.assertEqual(self.plan_of(reader), "free")
        self.assertEqual(mail.outbox, [])

        stale = self.reader("stale")
        self.assertEqual(self.pay(stale, old_period).reason, "lapsed")
        self.assertIsNone(self.owned_team(stale))
        self.assertEqual(self.plan_of(stale), "free")
        self.assertEqual(mail.outbox, [])

    def test_an_owner_goes_back_to_a_plan_of_their_own_once_the_team_ends(self):
        lifetime = self.reader("lifetime", "archive")
        store_paid_through = self.now + self.days(200)
        store = self.reader("store", "premium", premium_expire=store_paid_through)
        gifted = self.reader("gifted", "premium")
        owners = (lifetime, store, gifted)
        for user in owners:
            self.pay(user, self.now + self.days(31))
        # Profile.setup_premium_history dates a lifetime plan from the team's payments once they sync, and that
        # date has passed by the lapse.
        Profile.objects.filter(user=lifetime).update(premium_expire=self.now - self.days(1))
        # A plan given while owning the team is still theirs after it, until it ends.
        Profile.objects.get(user=gifted).extend_premium_by_days(365, tier="archive")
        self.assertEqual([self.plan_of(user) for user in owners], ["pro", "pro", "pro"])

        for user in owners:
            self.lapse(user)

        self.assertEqual([self.plan_of(user) for user in owners], ["archive", "premium", "archive"])
        self.assertIsNone(self.premium_expire(lifetime))
        self.assertEqual(self.premium_expire(store), store_paid_through)
        self.assertGreater(self.premium_expire(gifted), self.now + self.days(364))

    def test_an_owner_paying_monthly_for_pro_on_their_own_goes_back_to_the_month_it_paid_for(self):
        # Premium Pro's $29 is billed monthly as the team plans are, and is still a plan of the owner's own.
        owner = self.reader("monthly", "pro", premium_expire=self.now + self.days(5))
        self.pay(owner, self.now + self.days(31))
        renewal = PaymentHistory.objects.create(
            user=owner, payment_date=self.now - self.days(1), payment_amount=29, payment_provider="paypal"
        )

        self.lapse(owner)

        self.assertEqual(self.plan_of(owner), "pro")
        self.assertEqual(
            self.premium_expire(owner), renewal.payment_date + self.days(Profile.MONTHLY_PERIOD_DAYS)
        )

    def test_the_owner_of_a_lapsed_team_expires_like_any_plan_unless_the_team_comes_back(self):
        lapsed = self.reader("lapsed", "free", feeds=2)
        returning = self.reader("returning", "free")
        # Both teams were paid through 40 days ago, past the usual 30 days an expired plan is kept.
        for user in (lapsed, returning):
            self.pay(user, self.now + self.days(31))
            Profile.objects.filter(user=user).update(premium_expire=self.now - self.days(40))
            self.lapse(user, days_ago=40)
        self.assertEqual(self.plan_of(lapsed), "pro")
        self.pay(returning, self.now + self.days(31))

        PremiumExpire()

        self.assertEqual(self.plan_of(lapsed), "free")
        self.assertEqual(self.muted_sites(lapsed), 2)
        self.assertEqual(self.plan_of(returning), "pro")

        # Paying after their own account expired brings back Pro and the sites the expiry muted.
        self.pay(lapsed, self.now + self.days(31))
        self.assertEqual(self.plan_of(lapsed), "pro")
        self.assertEqual(self.muted_sites(lapsed), 0)

    def test_the_profile_payload_names_the_team_plan_and_shows_billing_to_every_teammate(self):
        owner = self.reader("teamowner")
        paid_through = self.now + self.days(31)
        team = self.pay(owner, paid_through, plan=Team.PLAN_TEAM_ENTERPRISE).team
        member = self.reader("member")
        self.join(member, self.join_link_token(team, owner))
        solo_pro = self.reader("solopro", "pro", premium_expire=paid_through)
        free = self.reader("free")
        # Every account, on a team or not, is told the rates team plans are sold at and where they are bought.
        everyone = ("team_rates", "team_plans_url")

        def payload(user):
            profile = Profile.objects.get(user=user)
            with CaptureQueriesContext(connection) as queries:
                data = profile.canonical()
            team_lookups = [query for query in queries.captured_queries if '"team_' in query["sql"]]
            fields = {key: value for key, value in data.items() if key.startswith("team_")}
            return (
                {key: value for key, value in fields.items() if key not in everyone},
                fields,
                len(team_lookups),
            )

        owner_fields, owner_all, _ = payload(owner)
        member_fields, member_all, member_lookups = payload(member)
        expected_billing = dict(
            team_plan=Team.PLAN_TEAM_ENTERPRISE,
            team_billing_provider=Team.PROVIDER_STRIPE,
            team_paid_through=int(paid_through.strftime("%s")),
            team_pending_plan=None,
            team_pending_owner=None,
            team_transfer_expire_date=None,
            team_is_pending_owner=None,
            team_transfer_base_cents=None,
            team_transfer_teammate_cents=None,
            team_transfer_seat_limit=None,
            team_transfer_rate_version=None,
        )
        self.assertEqual(owner_fields, dict(expected_billing, team_role=TeamMember.ROLE_OWNER))
        self.assertEqual(member_fields, dict(expected_billing, team_role=TeamMember.ROLE_MEMBER))
        # Flat-team principle: every active teammate manages the team's plan in its Billing tab; non-members are
        # sent to the team plans themselves.
        self.assertEqual(parse_qs(urlparse(owner_all["team_plans_url"]).query)["team_tab"], ["billing"])
        self.assertEqual(parse_qs(urlparse(member_all["team_plans_url"]).query)["team_tab"], ["billing"])
        for user in (solo_pro, free):
            fields, all_fields, _ = payload(user)
            self.assertEqual(set(fields.values()), {None})
            self.assertEqual(parse_qs(urlparse(all_fields["team_plans_url"]).query)["plan"], ["teams"])
            self.assertEqual(all_fields["team_rates"], owner_all["team_rates"])
        # The credits account lookup (Profile.credits_profile), once for every credits field, and the plan's.
        self.assertLessEqual(member_lookups, 2)
        self.assertEqual(payload(free)[2], 0)

    def test_the_team_dialog_shows_billing_to_every_teammate_at_the_rates_of_its_plan(self):
        owner = self.reader("teamowner")
        paid_through = self.now + self.days(31)
        team = self.pay(owner, paid_through, plan=Team.PLAN_TEAM_ENTERPRISE).team
        member, outsider = self.reader("member"), self.reader("outsider")
        self.join(member, self.join_link_token(team, owner))

        def billing(user):
            return self.get(user, "")["team"].get("billing")

        owner_billing = billing(owner)
        plan_rates = owner_billing["rates"][Team.PLAN_TEAM_ENTERPRISE]
        # Flat-team principle: every active teammate sees the team's billing details and rates; outsiders do not.
        for user in (owner, member):
            with self.subTest(user=user.username):
                team_payload = self.get(user, "")["team"]
                self.assertTrue(team_payload["can_manage_billing"])
                user_billing = team_payload["billing"]
                self.assertEqual(
                    (
                        user_billing["provider"],
                        user_billing["comped"],
                        user_billing["base_cents"],
                        user_billing["teammate_cents"],
                    ),
                    (Team.PROVIDER_STRIPE, False, plan_rates["base_cents"], plan_rates["teammate_cents"]),
                )
                self.assertEqual(user_billing["paid_through"], int(paid_through.timestamp()))
        self.assertIsNone(self.get(outsider, "")["team"])
        # A team of any maximum size pays its plan's base, and a comp costs nothing.
        Team.objects.filter(pk=team.pk).update(seat_limit=25)
        self.assertEqual(billing(owner)["base_cents"], plan_rates["base_cents"])
        comp_billing = billing(self.owner)
        self.assertEqual(
            (
                comp_billing["comped"],
                comp_billing["base_cents"],
                comp_billing["teammate_cents"],
                comp_billing["most_a_month_cents"],
            ),
            (True, 0, 0, 0),
        )

    def test_a_team_owners_renewal_notice_names_the_team_plan_its_base_and_its_teammate_rate(self):
        owner = self.reader("teamowner")
        self.pay(owner, self.now + self.days(31), plan=Team.PLAN_TEAM_ENTERPRISE)
        mail.outbox = []

        Profile.objects.get(user=owner).send_premium_renewal_notice_email(force=True)

        [notice] = mail.outbox
        self.assertIn("Premium Team Enterprise", notice.subject)
        self.assertIn("$79 for the next month, plus $9 for each other teammate", notice.body)

    def test_each_new_team_gets_a_default_name_within_the_name_rules_and_a_slug_of_its_own(self):
        owners = [self.reader(username) for username in ("samuel", "samuel.", "s" * 150)]

        for user in owners:
            self.pay(user, self.now + self.days(31))

        teams = [self.owned_team(user) for user in owners]
        self.assertEqual(len({team.slug for team in teams}), len(owners))
        for user, team in zip(owners, teams):
            self.assertIn(user.username[:20], team.name)
            self.assertEqual(self.post(user, "rename", team_id=team.pk, name=team.name)["code"], 1)

    def test_the_owners_first_rename_confirms_the_default_name(self):
        buyer = self.reader("buyer")
        team = self.pay(buyer, self.now + self.days(31)).team

        self.assertTrue(self.get(buyer, "")["team"]["name_needs_confirming"])
        self.post(buyer, "rename", team_id=team.pk, name="Desk")
        self.assertFalse(self.get(buyer, "")["team"]["name_needs_confirming"])
        # A team started with a name its owner chose has nothing to confirm.
        self.assertFalse(self.get(self.owner, "")["team"]["name_needs_confirming"])


class Test_TeamBillingAtOnce(TeamClientMixin, TransactionTestCase):
    """Real commits, so two notices of one payment can race."""

    def test_two_notices_of_one_payment_at_once_start_one_team_and_send_one_welcome(self):
        buyer = User.objects.create_user(username="buyer", email="buyer@example.com")
        paid_through = datetime.datetime.now() + datetime.timedelta(days=31)
        paid_at = datetime.datetime.now()
        first = []

        def notice():
            return record_team_payment(
                buyer, Team.PLAN_TEAM, Team.PROVIDER_STRIPE, paid_through, "sub_team", paid_at
            )

        # The first notice's team is written but not committed, so the second can't see it and waits on it.
        _, second = self.while_held(lambda: first.append(notice()), notice)

        self.assertTrue(first[0].created)
        self.assertEqual((second.reason, second.created), (None, False))
        self.assertEqual(Team.objects.filter(owner=buyer).count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        EmailStaffPremiumUpgrade.delay.assert_called_once()


class Test_TeamTransfer(TeamProMixin, TestCase):
    """A team's owner hands it to a teammate, who takes it over by paying for its plan or, for a comp, by accepting.
    The paid teams here are billed through Stripe. Settling the old owner's subscription once a team changes hands
    asks Stripe (apps/team/billing.py settle_former_owners_plan), which Test_TeamStripeBilling stands in for, so here
    that task stays queued (SettleHandOver)."""

    OLD_REFERENCE = "sub_oldowner"

    def paid_team(self, owner, paid_through=None):
        """apps/team/tests.py: owner's team, paid for through Stripe 11 days ago, and a token to join it."""
        team = self.pay(
            owner,
            paid_through or self.now + self.days(20),
            reference=self.OLD_REFERENCE,
            paid_at=self.now - self.days(11),
        ).team
        return team, self.join_link_token(team, owner)

    def checkout_refusal(self, user, plan=Team.PLAN_TEAM):
        """apps/team/tests.py: why Stripe Checkout refused user a team plan, or None when it sent them to Stripe."""
        location = self.profile_post(user, "stripe_checkout", plan=plan)["Location"]
        refused = re.search(r"team_purchase=(\w+)", location)
        return refused.group(1) if refused else None

    def ask(self, owner, user, team=None):
        return self.post(owner, "transfer_ownership", team_id=(team or self.team).pk, user_id=user.pk)

    def take_over(self, user, paid_through=None, **payment):
        """apps/team/tests.py: user pays for a team plan through Stripe."""
        return self.pay(
            user, paid_through or self.now + self.days(31), reference="sub_%s" % user.username, **payment
        )

    def grant(self, user):
        return TeamProGrant.objects.get(user=user)

    def pending_owner_id(self, team=None):
        return Team.objects.get(pk=(team or self.team).pk).pending_owner_id

    def test_only_the_owner_asks_another_teammate_and_a_new_request_replaces_the_last(self):
        manager, member, outsider = (self.reader(username) for username in ("manager", "member", "outsider"))
        for user in (manager, member):
            self.join(user)
        self.post(self.owner, "change_role", team_id=self.team.pk, user_id=manager.pk, role="manager")
        mail.outbox = []

        self.assertEqual(self.ask(manager, member)["reason"], "not_allowed")
        self.assertEqual(self.ask(member, manager)["reason"], "not_allowed")
        self.assertEqual(self.ask(self.owner, outsider)["reason"], "not_found")
        self.assertEqual(self.ask(self.owner, self.owner)["reason"], "not_found")
        self.assertIsNone(self.pending_owner_id())

        self.ask(self.owner, member)
        self.ask(self.owner, manager)

        self.assertEqual(self.pending_owner_id(), manager.pk)
        self.assertEqual(self.post(member, "accept_transfer", team_id=self.team.pk)["reason"], "no_transfer")
        self.assertEqual(len(self.mail_to(member)), 1)
        [request_email] = self.mail_to(manager)
        self.assertIn("?next=team", request_email.body)
        self.assertIn(
            dateformat.format(Team.objects.get(pk=self.team.pk).transfer_expire_date, "F j, Y"),
            request_email.body,
        )
        # A comp has nothing to pay for.
        self.assertNotIn("$", request_email.body)

    def test_a_request_ends_when_cancelled_declined_or_its_teammate_leaves(self):
        stays, leaves, removed = (self.reader(username) for username in ("stays", "leaves", "removed"))
        for user in (stays, leaves, removed):
            self.join(user)

        self.ask(self.owner, stays)
        self.assertEqual(self.post(leaves, "decline_transfer", team_id=self.team.pk)["reason"], "no_transfer")
        self.assertEqual(self.post(stays, "cancel_transfer", team_id=self.team.pk)["reason"], "not_allowed")
        self.assertEqual(self.post(stays, "decline_transfer", team_id=self.team.pk)["code"], 1)
        self.assertIsNone(self.pending_owner_id())
        self.ask(self.owner, stays)
        self.assertEqual(self.post(self.owner, "cancel_transfer", team_id=self.team.pk)["code"], 1)
        self.assertIsNone(self.pending_owner_id())

        self.ask(self.owner, leaves)
        self.leave(leaves)
        self.assertIsNone(self.pending_owner_id())
        self.ask(self.owner, removed)
        self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=removed.pk)
        self.assertIsNone(self.pending_owner_id())

        # Coming back doesn't bring the request back.
        self.join(leaves)
        self.assertEqual(self.post(leaves, "accept_transfer", team_id=self.team.pk)["reason"], "no_transfer")
        self.assertEqual(
            list(
                TeamActivity.objects.filter(action__in=("transfer_declined", "transfer_cancelled"))
                .order_by("pk")
                .values_list("action", "actor")
            ),
            [("transfer_declined", stays.pk), ("transfer_cancelled", self.owner.pk)],
        )

    def test_a_request_runs_out_after_a_week(self):
        member = self.reader("member")
        self.join(member)
        self.ask(self.owner, member)
        other_owner, heir = self.reader("otherowner"), self.reader("heir")
        other_team, token = self.paid_team(other_owner)
        self.join(heir, token)
        self.ask(other_owner, heir, other_team)
        Team.objects.filter(pk=self.team.pk).update(transfer_requested_date=self.now - self.days(8))
        Team.objects.filter(pk=other_team.pk).update(transfer_requested_date=self.now - self.days(6))

        self.assertIsNone(self.get(member, "")["team"]["transfer"])
        self.assertIsNone(Profile.objects.get(user=member).canonical()["team_pending_owner"])
        self.assertEqual(self.post(member, "accept_transfer", team_id=self.team.pk)["reason"], "no_transfer")
        self.assertEqual(self.checkout_refusal(member), "on_team")

        TeamProGrants()

        self.assertEqual([self.pending_owner_id(team) for team in (self.team, other_team)], [None, heir.pk])
        self.assertTrue(TeamActivity.objects.filter(team=self.team, action="transfer_expired").exists())

    def test_both_people_see_the_request_with_when_it_runs_out_and_what_the_new_owner_pays(self):
        member = self.reader("member")
        self.join(member)
        self.ask(self.owner, member)
        old_owner, heir = self.reader("oldowner"), self.reader("heir")
        team, token = self.paid_team(old_owner)
        self.join(heir, token)
        self.ask(old_owner, heir, team)
        # Newer rates are sold from now on, and the team stays on the ones it was bought at until its owner is told.
        self.offer_second_rates(0)
        size = Team.objects.get(pk=team.pk).seat_limit

        def seen(user):
            payload = Profile.objects.get(user=user).canonical()
            transfer = self.get(user, "")["team"]["transfer"]
            return (
                payload["team_pending_owner"],
                payload["team_is_pending_owner"],
                payload["team_transfer_base_cents"],
                payload["team_transfer_teammate_cents"],
                payload["team_transfer_seat_limit"],
                payload["team_transfer_rate_version"],
                transfer["is_pending_owner"],
                transfer["base_cents"],
                transfer["teammate_cents"],
                transfer["seat_limit"],
                transfer["rate_version"],
            )

        # A new owner pays the rates sold now, from the day they pay, and confirms the team's maximum size.
        self.assertEqual(seen(old_owner), ("heir", False, 5500, 700, size, 2, False, 5500, 700, size, 2))
        self.assertEqual(seen(heir), ("heir", True, 5500, 700, size, 2, True, 5500, 700, size, 2))
        self.assertEqual(self.get(old_owner, "")["team"]["billing"]["base_cents"], 4900)
        # A comp's new owner pays nothing and buys nothing.
        comp_size = Team.objects.get(pk=self.team.pk).seat_limit
        self.assertEqual(seen(member), ("member", True, 0, 0, comp_size, None, True, 0, 0, comp_size, None))
        runs_out = Profile.objects.get(user=heir).canonical()["team_transfer_expire_date"]
        self.assertAlmostEqual(runs_out, (self.now + self.days(Team.TRANSFER_DAYS)).timestamp(), delta=60)

    def test_the_welcome_and_the_request_to_take_a_team_over_say_its_base_and_its_teammate_rate(self):
        owner, heir = self.reader("oldowner"), self.reader("heir")
        team = self.pay(owner, self.now + self.days(20), plan=Team.PLAN_TEAM_ENTERPRISE).team
        self.join(heir, self.join_link_token(team, owner))

        self.ask(owner, heir, team)

        [welcome] = self.mail_to(owner)
        self.assertIn(
            "Each month costs $79, plus $9 for each other teammate who reads a story that month", welcome.body
        )
        [request_email] = self.mail_to(heir)
        self.assertIn(
            "It's $79 a month, plus $9 for each other teammate who reads a story that month",
            request_email.body,
        )

    def test_paying_hands_the_team_over_on_the_new_owners_billing_with_no_moment_off_pro(self):
        old_owner = self.reader("oldowner", "premium", premium_expire=self.now + self.days(15))
        team, token = self.paid_team(old_owner, paid_through=self.now + self.days(40))
        heir = self.reader("heir", "archive", premium_expire=self.now + self.days(5), feeds=2)
        teammate = self.reader("teammate", "free", feeds=2)
        for user in (heir, teammate):
            self.join(user, token)
        grants = {user.username: self.grant(user).pk for user in (old_owner, heir, teammate)}
        self.ask(old_owner, heir, team)
        [request_email] = self.mail_to(heir)
        self.assertIn("$49", request_email.body)
        mail.outbox = []

        # Only the teammate asked takes the team over by paying.
        self.assertEqual(self.take_over(teammate).reason, "on_team")
        self.assertEqual(self.owned_team(old_owner), team)
        # The new owner's month ends before the old owner's did, and it is the team's from now on.
        heir_paid_through = self.now + self.days(31)
        payment = self.take_over(heir, heir_paid_through, plan=Team.PLAN_TEAM_ENTERPRISE)

        team.refresh_from_db()
        self.assertEqual(payment.team.pk, team.pk)
        self.assertEqual(
            (
                team.owner,
                team.pending_owner,
                team.status,
                team.plan,
                team.billing_provider,
                team.billing_reference,
            ),
            (heir, None, Team.STATUS_ACTIVE, Team.PLAN_TEAM_ENTERPRISE, Team.PROVIDER_STRIPE, "sub_heir"),
        )
        self.assertEqual(team.paid_through, heir_paid_through)
        self.assertEqual(
            dict(team.active_members().values_list("user__username", "role")),
            {"oldowner": "member", "heir": "owner", "teammate": "member"},
        )
        held = TeamProGrant.objects.filter(user__in=(old_owner, heir, teammate))
        self.assertEqual({grant.user.username: grant.pk for grant in held}, grants)
        for user in (old_owner, heir, teammate):
            self.assertEqual((self.plan_of(user), self.muted_sites(user)), ("pro", 0))
        heir_grant, old_owner_grant = self.grant(heir), self.grant(old_owner)
        self.assertEqual(
            (heir_grant.own_tier, heir_grant.own_premium_expire), ("archive", self.now + self.days(5))
        )
        self.assertEqual(self.premium_expire(heir), heir_paid_through)
        self.assertEqual((old_owner_grant.own_tier, old_owner_grant.own_premium_expire), ("premium", None))
        self.assertEqual(self.premium_expire(old_owner), self.now + self.days(15))
        self.assertEqual(len(self.mail_to(heir)), 1)
        # What is settled once the hand over commits is the old owner's subscription, not the new owner's.
        [settle] = SettleHandOver.delay.call_args_list
        self.assertEqual(
            (settle.kwargs["user_id"], settle.kwargs["provider"], settle.kwargs["reference"]),
            (old_owner.pk, Team.PROVIDER_STRIPE, self.OLD_REFERENCE),
        )
        self.assertEqual(self.staff_events(), ["team_purchase_on_team"])

        # The old owner's subscription renewing before it stops changes nothing on the team and tells staff nothing
        # more.
        self.pay(old_owner, self.now + self.days(70), reference=self.OLD_REFERENCE)
        team.refresh_from_db()
        self.assertEqual(
            (team.owner, team.plan, team.billing_reference, team.paid_through),
            (heir, Team.PLAN_TEAM_ENTERPRISE, "sub_heir", heir_paid_through),
        )
        self.assertEqual(self.staff_events(), ["team_purchase_on_team"])

    def test_the_old_owners_team_payments_give_them_no_plan_of_their_own(self):
        old_owner = self.reader("oldowner")
        team, token = self.paid_team(old_owner)
        PaymentHistory.objects.create(
            user=old_owner,
            payment_date=self.now - self.days(11),
            payment_amount=79,
            payment_provider="stripe",
            plan=Team.PLAN_TEAM,
        )
        heir = self.reader("heir")
        self.join(heir, token)
        self.ask(old_owner, heir, team)
        self.take_over(heir)

        Profile.objects.get(user=old_owner).setup_premium_history()

        self.assertEqual((self.grant(old_owner).own_tier, self.premium_expire(old_owner)), ("free", None))
        self.leave(old_owner, team)
        self.assertEqual(self.plan_of(old_owner), "free")

    def test_a_hand_over_then_a_lapse_puts_each_on_their_own_plan_and_a_payment_brings_everyone_back(self):
        old_owner = self.reader("oldowner", "premium", premium_expire=self.now + self.days(15), feeds=2)
        team, token = self.paid_team(old_owner, paid_through=self.now + self.days(40))
        heir = self.reader("heir", "free", feeds=2)
        teammate = self.reader("teammate", "free", feeds=2)
        for user in (heir, teammate):
            self.join(user, token)
        self.ask(old_owner, heir, team)
        heir_paid_through = self.now + self.days(31)
        self.take_over(heir, heir_paid_through)
        # The new owner never paid for a plan of their own, so their account expires from the team's paid period.
        self.assertEqual(self.premium_expire(heir), heir_paid_through)

        self.lapse(heir)

        self.assertEqual(
            [self.plan_of(user) for user in (old_owner, heir, teammate)], ["premium", "pro", "free"]
        )
        self.assertEqual(self.premium_expire(old_owner), self.now + self.days(15))
        self.assertEqual([self.muted_sites(user) for user in (old_owner, heir, teammate)], [0, 0, 2])
        # Once that period is long past, the new owner expires like any lapsed plan.
        Profile.objects.filter(user=heir).update(premium_expire=self.now - self.days(40))
        PremiumExpire()
        self.assertEqual(self.plan_of(heir), "free")

        self.take_over(heir)

        self.assertEqual([self.plan_of(user) for user in (old_owner, heir, teammate)], ["pro", "pro", "pro"])
        self.assertEqual([self.muted_sites(user) for user in (old_owner, heir, teammate)], [0, 0, 0])
        self.assertEqual(self.grant(old_owner).own_tier, TeamProGrant.TIER_PREMIUM)

    def test_the_old_owners_own_plan_running_out_keeps_their_seat_and_sites(self):
        old_owner = self.reader("oldowner", "premium", premium_expire=self.now + self.days(5), feeds=2)
        team, token = self.paid_team(old_owner)
        heir = self.reader("heir")
        self.join(heir, token)
        self.ask(old_owner, heir, team)
        self.take_over(heir)

        # The plan the old owner pays for on their own runs out, past the usual 30 days, and in the store.
        Profile.objects.filter(user=old_owner).update(premium_expire=self.now - self.days(40))
        PremiumExpire()
        Profile.objects.get(user=old_owner).deactivate_premium()

        self.assertEqual((self.plan_of(old_owner), self.muted_sites(old_owner)), ("pro", 0))
        self.leave(old_owner, team)
        self.assertEqual(self.plan_of(old_owner), "free")

    def test_a_payment_that_cant_take_the_team_over_changes_nothing(self):
        old_owner = self.reader("oldowner")
        team, token = self.paid_team(old_owner)
        heir = self.reader("heir")
        self.join(heir, token)
        billing = Team.objects.filter(pk=team.pk).values_list("owner", "billing_reference", "paid_through")
        before = billing.get()
        self.ask(old_owner, heir, team)

        lapsed = self.take_over(heir, self.now - self.days(3), paid_at=self.now - self.days(34))
        Team.objects.filter(pk=team.pk).update(transfer_requested_date=self.now - self.days(8))
        ran_out = self.take_over(heir)

        self.assertEqual((lapsed.reason, ran_out.reason), ("lapsed", "on_team"))
        self.assertEqual(billing.get(), before)
        self.assertEqual(self.plan_of(heir), "pro")

    def test_a_team_that_lapsed_after_the_request_comes_back_with_its_new_owner(self):
        old_owner = self.reader("oldowner")
        team, token = self.paid_team(old_owner)
        heir = self.reader("heir", "archive", premium_expire=self.now + self.days(5))
        teammate = self.reader("teammate")
        for user in (heir, teammate):
            self.join(user, token)
        self.ask(old_owner, heir, team)
        # The team was paid through two days ago, and its owner has no plan of their own.
        Profile.objects.filter(user=old_owner).update(premium_expire=self.now - self.days(2))
        self.lapse(old_owner)
        self.assertEqual(self.plan_of(teammate), "free")

        self.take_over(heir)

        team.refresh_from_db()
        self.assertEqual((team.owner, team.status), (heir, Team.STATUS_ACTIVE))
        self.assertEqual([self.plan_of(user) for user in (old_owner, heir, teammate)], ["pro", "pro", "pro"])
        # The Pro the lapse left the old owner until it expired is no plan of theirs.
        self.assertEqual(self.grant(old_owner).own_tier, TeamProGrant.TIER_FREE)
        heir_grant = self.grant(heir)
        self.assertEqual(
            (heir_grant.own_tier, heir_grant.own_premium_expire), ("archive", self.now + self.days(5))
        )

    def test_a_lapse_landing_while_the_new_owner_pays_keeps_the_team(self):
        old_owner = self.reader("oldowner")
        team, token = self.paid_team(old_owner)
        heir, teammate = self.reader("heir"), self.reader("teammate")
        for user in (heir, teammate):
            self.join(user, token)
        self.ask(old_owner, heir, team)
        Team.objects.filter(pk=team.pk).update(paid_through=self.now - self.days(2))

        def paid_first(team, **kwargs):
            # The new owner's payment commits after the task chose the team and before it locks the team's row.
            self.take_over(heir)
            return deactivate_team(team, **kwargs)

        with patch("apps.team.tasks.deactivate_team", side_effect=paid_first):
            TeamProGrants()

        team.refresh_from_db()
        self.assertEqual((team.owner, team.status), (heir, Team.STATUS_ACTIVE))
        self.assertEqual(self.plan_of(teammate), "pro")

    def test_a_comped_team_changes_hands_on_accepting_and_stays_comped(self):
        # apps/team/tests.py: a comp has no subscription to settle, so the old owner's email goes out in place.
        self.settle_hand_overs()
        heir = self.reader("heir", "archive", premium_expire=self.now + self.days(5))
        self.join(heir)
        mail.outbox = []
        self.ask(self.owner, heir)
        self.assertEqual(self.checkout_refusal(heir), "team_comped")
        self.assertEqual(self.pay(heir, self.now + self.days(31)).reason, "comped")
        self.assertEqual(Team.objects.get(pk=self.team.pk).owner, self.owner)

        response = self.post(heir, "accept_transfer", team_id=self.team.pk)

        self.team.refresh_from_db()
        self.assertEqual(
            (
                response["code"],
                self.team.owner,
                self.team.status,
                self.team.billing_provider,
                self.team.paid_through,
            ),
            (1, heir, Team.STATUS_ACTIVE, Team.PROVIDER_COMP, None),
        )
        self.assertEqual(self.grant(heir).own_premium_expire, self.now + self.days(5))
        self.assertEqual(self.premium_expire(heir), self.now + self.days(5))
        self.assertIsNone(self.grant(self.owner).own_premium_expire)
        [old_owner_email] = self.mail_to(self.owner)
        self.assertNotIn("$", old_owner_email.body)
        self.assertEqual(self.staff_events(), ["team_comp_paid"])

        # A team that is paid for changes hands only on a payment.
        old_owner, other = self.reader("oldowner"), self.reader("other")
        team, token = self.paid_team(old_owner)
        self.join(other, token)
        self.ask(old_owner, other, team)
        self.assertEqual(
            self.post(other, "accept_transfer", team_id=team.pk)["reason"], "transfer_needs_payment"
        )
        self.assertEqual(Team.objects.get(pk=team.pk).owner, old_owner)


class FakeStripeBilling:
    """apps/team/tests.py: Stripe's records for every customer in a test: the prices and their lookup keys,
    subscriptions with their latest invoice and any schedule, the charges and each customer's balance, Checkout
    sessions, and what switching, scheduling, cancelling and refunding do there, including what Stripe refuses. Also
    invoices of their own, invoice items, which go on the draft they name or else wait for the customer's next invoice,
    finalizing and paying, cards Stripe declines, and idempotency keys, which give back what the first request with the
    key made for 24 hours and refuse one with other parameters. Its clock is the one team billing reads
    (apps/team/months.py now_unix), which a test may set. A test that reaches Stripe's API anyway fails."""

    MONTH = 31 * 24 * 3600
    YEAR = 365 * 24 * 3600
    ANNUAL_PLANS = ("premium", "archive", "archive_extra")
    # tests.py: what each plan of an account's own costs, in cents.
    AMOUNTS = {"premium": 3600, "archive": 9900, "archive_extra": 15900, "pro": 2900}
    # tests.py: the team plans' monthly prices as they are set up in Stripe, written out here so the tests don't read
    # them from the code under test: the base prices by their lookup keys, and the $79 and $129 prices that came
    # before them, archived.
    TEAM_PRICES = {
        Team.PLAN_TEAM: ("price_team_base_49", "newsblur-premium-team-base-49", 4900),
        Team.PLAN_TEAM_ENTERPRISE: (
            "price_enterprise_base_79",
            "newsblur-premium-team-enterprise-base-79",
            7900,
        ),
    }
    ARCHIVED_PRICES = (
        ("price_team_79", "newsblur-premium-team-79", 7900),
        ("price_enterprise_129", "newsblur-premium-team-enterprise-129", 12900),
    )
    # tests.py: the least Stripe charges a card. A smaller invoice is marked paid with no charge, and what it was for
    # is carried on the customer's balance to the next invoice.
    MINIMUM_CHARGE = 50
    # tests.py: how long Stripe keeps what a request with an idempotency key made.
    IDEMPOTENCY_SECONDS = 24 * 3600
    # tests.py: how many of an invoice's lines come with it, and in each page Invoice.list_lines gives by default.
    LINES_PAGE = 10

    def __init__(self, test):
        self.subscriptions = []
        self.invoices = {}
        self.charges = []
        self.schedules = {}
        self.released = []
        self.sessions = []
        # tests.py: each customer's balance in cents, below zero while Stripe holds a credit for them, and every change
        # to it made by hand, as a hand over's credit is.
        self.balances = {}
        self.balance_transactions = []
        # tests.py: (charge id, cents) of every refund Stripe made, and each refund as Stripe lists it.
        self.refunds = []
        self.refund_objects = []
        self.prices = {}
        # tests.py: every invoice item Stripe made, each made once however often a request with its key came.
        self.items = []
        self.idempotency = {}
        # tests.py: every request to make an invoice item, those an idempotency key answered among them.
        self.item_requests = 0
        # tests.py: the customers whose card Stripe declines, and those deleted, whom Stripe bills no more.
        self.declines = set()
        self.deleted_customers = set()
        for plan, (price_id, lookup_key, amount) in self.TEAM_PRICES.items():
            self.prices[price_id] = self._price(price_id, lookup_key, amount, active=True)
        for price_id, lookup_key, amount in self.ARCHIVED_PRICES:
            self.prices[price_id] = self._price(price_id, lookup_key, amount, active=False)
        test.patch(
            stripe._api_requestor._APIRequestor,
            "request_raw",
            side_effect=AssertionError("a test reached Stripe's API"),
        )
        # tests.py: the price a lookup key found is kept in a cache of this test's own, so nothing another test or
        # the dev server cached reaches it. LocMemCache keeps its entries in the process under its name after the
        # cache object is gone, and an earlier test's fake, once freed, can leave this one its address and so its
        # id(), so the cache is emptied first, as TeamClientMixin empties its credits cache.
        rates_cache = LocMemCache("team-rates-%s" % id(self), {})
        rates_cache.clear()
        test.patch(rates, "cache", new=rates_cache)
        test.patch(stripe.Customer, "retrieve", side_effect=self._customer)
        test.patch(
            stripe.Customer,
            "list",
            side_effect=lambda email: [self._customer(self.customer_id(User.objects.get(email=email)))],
        )
        self.price_list = test.patch(stripe.Price, "list", side_effect=self._list_prices)
        test.patch(stripe.Charge, "list", side_effect=self._charges)
        test.patch(stripe.Charge, "retrieve", side_effect=self.charge)
        test.patch(stripe.Subscription, "list", side_effect=self._subscriptions)
        test.patch(stripe.Subscription, "retrieve", side_effect=self.subscription)
        self.modify = test.patch(stripe.Subscription, "modify", side_effect=self._modify)
        self.cancel = test.patch(stripe.Subscription, "cancel", side_effect=self._cancel)
        test.patch(stripe.Invoice, "retrieve", side_effect=self._invoice)
        test.patch(stripe.Invoice, "create", side_effect=self._create_invoice)
        test.patch(stripe.Invoice, "list", side_effect=self._list_invoices)
        test.patch(stripe.Invoice, "finalize_invoice", side_effect=self._finalize)
        test.patch(stripe.Invoice, "pay", side_effect=self._pay)
        test.patch(stripe.Invoice, "list_lines", side_effect=self._list_lines)
        test.patch(stripe.Invoice, "upcoming", side_effect=self._upcoming)
        test.patch(stripe.InvoiceItem, "create", side_effect=self._create_item)
        test.patch(stripe.InvoiceItem, "list", side_effect=self._list_items)
        test.patch(stripe.SubscriptionSchedule, "create", side_effect=self._create_schedule)
        test.patch(stripe.SubscriptionSchedule, "modify", side_effect=self._modify_schedule)
        test.patch(stripe.SubscriptionSchedule, "release", side_effect=self._release_schedule)
        test.patch(
            stripe.SubscriptionSchedule,
            "retrieve",
            side_effect=lambda schedule_id: self.schedules[schedule_id],
        )
        self.checkout = test.patch(stripe.checkout.Session, "create", side_effect=self._create_session)
        test.patch(stripe.Refund, "create", side_effect=self.refund)
        test.patch(stripe.Refund, "list", side_effect=self._list_refunds)
        test.patch(stripe.Customer, "create_balance_transaction", side_effect=self._credit_balance)

    def now(self):
        return int(months.now_unix())

    def _price(self, price_id, lookup_key, amount, active):
        return stripe.Price.construct_from(
            {
                "id": price_id,
                "object": "price",
                "lookup_key": lookup_key,
                "unit_amount": amount,
                "active": active,
                "recurring": {"interval": "month", "interval_count": 1},
                "metadata": {},
            },
            "sk_test",
        )

    def _list_prices(self, lookup_keys=None, active=None, limit=None):
        found = [
            price
            for price in self.prices.values()
            if (lookup_keys is None or price.lookup_key in lookup_keys)
            and (active is None or price.active == active)
        ]
        return MagicMock(data=found[:limit] if limit else found)

    def price_id(self, plan):
        """The id of the price Stripe sells plan at: a team plan's base, or the price of one of an account's own."""
        if plan in self.TEAM_PRICES:
            return self.TEAM_PRICES[plan][0]
        return Profile.plan_to_stripe_price(plan)

    def plan_of(self, price_id):
        team_plan = next((plan for plan, price in self.TEAM_PRICES.items() if price[0] == price_id), None)
        if not team_plan and price_id in self.prices:
            # tests.py: a team plan's price at another rate version, which a test sets up (add_price), is named by its
            # lookup key.
            team_plan = Profile.stripe_price_plan(self.prices[price_id])
        return team_plan or Profile.stripe_price_plan(price_id)

    def amount(self, plan):
        if plan in self.TEAM_PRICES:
            return self.TEAM_PRICES[plan][2]
        return self.AMOUNTS.get(plan, 100)

    def price_amount(self, price_id):
        """What Stripe charges a period of price_id, in cents: a price set up here at its unit amount, and a plan of an
        account's own at what it costs."""
        if price_id in self.prices:
            return self.prices[price_id].unit_amount
        return self.amount(self.plan_of(price_id))

    def add_price(self, price_id, lookup_key, amount):
        """A monthly price set up in Stripe's dashboard, active, with its lookup key, as a later rate version's are."""
        self.prices[price_id] = self._price(price_id, lookup_key, amount, active=True)

    def customer_id(self, user):
        return "cus_%s" % user.username

    def _customer(self, customer_id):
        return MagicMock(id=customer_id, email=None, stripe_id=customer_id)

    def known_customer(self, user):
        """The account paid through Stripe before, so Stripe's events find it by its customer id."""
        Profile.objects.filter(user=user).update(stripe_id=self.customer_id(user))
        StripeIds.objects.get_or_create(user=user, stripe_id=self.customer_id(user))

    def _charges(self, customer, limit=None, expand=None, starting_after=None):
        """stripe.Charge.list, newest first, each charge's invoice expanded when asked for, as the history sync and the
        refunds list them (Profile.is_ai_credits_charge, apps/team/payments.py)."""
        found = [charge for charge in self.charges[::-1] if charge.customer == customer][:limit]
        if "data.invoice" in (expand or ()):
            found = [
                stripe.Charge.construct_from(
                    dict(
                        charge.to_dict_recursive(), invoice=self._invoice(charge.invoice).to_dict_recursive()
                    ),
                    "sk_test",
                )
                for charge in found
            ]
        return MagicMock(data=found)

    def _subscriptions(self, customer, **kwargs):
        # tests.py: cancel_premium_stripe passes the customer object, the others its id.
        customer_id = getattr(customer, "id", customer)
        return MagicMock(
            data=[
                sub
                for sub in self.subscriptions[::-1]
                if sub.customer == customer_id and sub.status != "canceled"
            ]
        )

    def subscription(self, subscription_id):
        return next(sub for sub in self.subscriptions if sub.id == subscription_id)

    def charge(self, charge_id):
        return next(charge for charge in self.charges if charge.id == charge_id)

    def balance(self, user):
        return self.balances.get(self.customer_id(user), 0)

    def subscribe(
        self,
        user,
        plan,
        period_end=None,
        invoice_status="paid",
        status="active",
        prices=None,
    ):
        """A subscription as Stripe leaves it, its first invoice paid unless told otherwise. prices gives it several
        items, as the AI filter usage billing subscription has."""
        annual = plan in self.ANNUAL_PLANS
        now = self.now()
        end = int(period_end.timestamp()) if period_end else now + (self.YEAR if annual else self.MONTH)
        subscription = self._new_subscription(
            user,
            prices or [self.price_id(plan)],
            now - 30 * 24 * 3600,
            end - (self.YEAR if annual else self.MONTH),
            end,
        )
        subscription["status"] = status
        self.invoice(subscription, invoice_status, self.amount(plan), "subscription_create")
        return subscription

    def _new_subscription(self, user, prices, created, period_start, period_end, metadata=None):
        index = len(self.subscriptions) + 1
        subscription = stripe.Subscription.construct_from(
            {
                "id": "sub_%s" % index,
                "object": "subscription",
                "created": created,
                "customer": self.customer_id(user),
                "status": "active",
                "cancel_at": None,
                "cancel_at_period_end": False,
                "schedule": None,
                "metadata": dict(metadata or {}),
                "current_period_start": period_start,
                "current_period_end": period_end,
                "default_payment_method": None,
                "items": {
                    "object": "list",
                    "data": [
                        {"id": "si_%s_%s" % (index, n), "object": "subscription_item", "quantity": 1}
                        for n in range(len(prices))
                    ],
                },
                "latest_invoice": None,
            },
            "sk_test",
        )
        for item, price in zip(subscription["items"].data, prices):
            self._set_price(item, price)
        subscription["plan"] = subscription["items"].data[0].plan if len(prices) == 1 else None
        self.subscriptions.append(subscription)
        return subscription

    def _price_object(self, price_id):
        return self.prices.get(price_id) or stripe.Price.construct_from(
            {"id": price_id, "object": "price", "lookup_key": None, "metadata": {}}, "sk_test"
        )

    def _set_price(self, item, price_id):
        item["price"] = self._price_object(price_id)
        item["plan"] = stripe.Plan.construct_from(
            {"id": price_id, "object": "plan", "active": True}, "sk_test"
        )

    def set_plan(self, subscription, plan):
        item = subscription["items"].data[0]
        self._set_price(item, self.price_id(plan))
        subscription["plan"] = item.plan

    def _create_session(self, **params):
        """stripe.checkout.Session.create, which refuses what Stripe refuses: a session open for less than 30
        minutes or more than a day, an anchor that isn't in the subscription's first month, a price that isn't
        active."""
        now = self.now()
        expires_at = params.get("expires_at", now + 24 * 3600)
        if not now + 30 * 60 <= expires_at <= now + 24 * 3600:
            raise stripe.error.InvalidRequestError(
                "expires_at must be 30 minutes to 24 hours away.", "expires_at"
            )
        anchor = (params.get("subscription_data") or {}).get("billing_cycle_anchor")
        if anchor is not None and not now < anchor <= now + self.MONTH:
            raise stripe.error.InvalidRequestError(
                "billing_cycle_anchor must fall in the first period.", "billing_cycle_anchor"
            )
        for line_item in params["line_items"]:
            price = self.prices.get(line_item["price"])
            if line_item["price"] in self.prices and not price.active:
                raise stripe.error.InvalidRequestError("The price is not active.", "line_items")
        session = stripe.checkout.Session.construct_from(
            dict(
                params,
                id="cs_%s" % (len(self.sessions) + 1),
                object="checkout.session",
                url="https://checkout.stripe.com/c/pay/cs_%s" % (len(self.sessions) + 1),
                expires_at=expires_at,
            ),
            "sk_test",
        )
        self.sessions.append(session)
        return session

    def complete_checkout(self, user, session=None, at=None):
        """The buyer pays on Stripe's page at at, a Unix time, or now: Stripe makes the subscription the session
        describes and pays its first invoice. With an anchor, the first period runs from then to the anchor and,
        with proration, its invoice charges the price's share of the month that ends at the anchor, or nothing
        without. A session that has expired can't be paid."""
        session = session or self.sessions[-1]
        at = at or self.now()
        if at >= session.expires_at:
            raise stripe.error.InvalidRequestError("This Checkout Session has expired.", None)
        price_id = session.line_items[0]["price"]
        data = session.get("subscription_data") or {}
        anchor = data.get("billing_cycle_anchor")
        amount = (
            self.prices[price_id].unit_amount
            if price_id in self.prices
            else self.amount(self.plan_of(price_id))
        )
        if anchor and data.get("proration_behavior", "create_prorations") == "create_prorations":
            month_length = anchor - months.month_start(anchor - 1)
            amount = int(round(amount * (anchor - at) / month_length))
        elif anchor:
            amount = 0
        subscription = self._new_subscription(
            user, [price_id], at, at, anchor or at + self.MONTH, metadata=data.get("metadata")
        )
        # tests.py: Checkout keeps the card the buyer paid with on the subscription it makes.
        subscription["default_payment_method"] = self.card(user)
        self.invoice(subscription, "paid", amount, "subscription_create", paid_at=at)
        return subscription

    def card(self, user):
        return "pm_card_%s" % user.username

    def invoice(
        self, subscription, status, amount, billing_reason="subscription_cycle", paid_at=None, lines=None
    ):
        """A new latest invoice for the subscription, for amount in cents, its line charging the subscription's
        price over its current period, or the lines given. billing_reason is why Stripe made it: the subscription
        starting, a new period, or a change to the subscription such as a switch. The customer's balance pays toward
        it first, and a total below zero is credited to the balance. A paid one has its charge, unless what is left to
        pay is below Stripe's least charge."""
        price = subscription["items"].data[0].price
        invoice_id = self._new_invoice(
            subscription.customer,
            status,
            billing_reason,
            subscription=subscription.id,
            lines=lines
            or [
                self._line(price, amount, subscription.current_period_start, subscription.current_period_end)
            ],
        )
        if paid_at:
            self.invoices[invoice_id]["status_transitions"] = {"paid_at": paid_at}
        subscription["latest_invoice"] = invoice_id
        if status == "paid":
            self._collect(invoice_id)

    def _line(self, price, amount, start, end):
        """An invoice line charging, or crediting below zero, a price over a service period."""
        return {
            "type": "subscription",
            "amount": amount,
            "price": {
                "id": price.id,
                "lookup_key": price.get("lookup_key"),
                "metadata": dict(price.get("metadata") or {}),
            },
            "period": {"start": start, "end": end},
        }

    def _new_invoice(
        self, customer, status, billing_reason, subscription=None, lines=(), takes_pending=True, **more
    ):
        """An invoice of the customer's, its total the sum of its lines. One for a subscription, or one of its own
        unless it leaves them out, takes the invoice items waiting for the customer's next invoice, which Stripe lists
        first, newest first, before the subscription's lines; an item added to a draft later comes after them.
        """
        invoice_id = "in_%s" % (len(self.invoices) + 1)
        self.invoices[invoice_id] = dict(
            more,
            id=invoice_id,
            object="invoice",
            customer=customer,
            status=status,
            subscription=subscription,
            billing_reason=billing_reason,
            created=self.now(),
            total=sum(line["amount"] for line in lines),
            lines={"data": list(lines)},
        )
        if takes_pending:
            pending = [item for item in self.items if item.customer == customer and item.invoice is None]
            for position, item in enumerate(reversed(pending)):
                self._put_on(item, invoice_id, position)
        return invoice_id

    def _put_on(self, item, invoice_id, position=None):
        item["invoice"] = invoice_id
        invoice = self.invoices[invoice_id]
        line = {
            "type": "invoiceitem",
            "invoice_item": item.id,
            "amount": item.amount,
            "description": item.description,
            "period": dict(item.period),
            "metadata": dict(item.metadata),
            "price": None,
        }
        if position is None:
            invoice["lines"]["data"].append(line)
        else:
            invoice["lines"]["data"].insert(position, line)
        invoice["total"] += item.amount

    def _lines(self, invoice_id):
        """Every line of an invoice, each with the id Stripe gives it."""
        return [
            dict(line, id="il_%s_%s" % (invoice_id, number))
            for number, line in enumerate(self.invoices[invoice_id]["lines"]["data"], 1)
        ]

    def _lines_page(self, invoice_id, lines, page_size=None):
        page_size = page_size or self.LINES_PAGE
        return {
            "object": "list",
            "data": lines[:page_size],
            "has_more": len(lines) > page_size,
            "url": "/v1/invoices/%s/lines" % invoice_id,
        }

    def _upcoming(self, customer):
        """stripe.Invoice.upcoming: the next renewal of the customer's newest subscription that still renews, at the
        price on its item for the period after its current one, as Stripe previews it before the 1st, which holds no
        line for a month's teammates yet. With nothing renewing Stripe answers that there is no upcoming invoice.
        """
        renewing = [
            sub
            for sub in self.subscriptions[::-1]
            if sub.customer == customer and sub.status == "active" and not sub.cancel_at_period_end
        ]
        if not renewing:
            raise stripe.error.InvalidRequestError("No upcoming invoices for customer: %s" % customer, None)
        subscription = renewing[0]
        price = subscription["items"].data[0].price
        start = subscription.current_period_end
        line = self._line(price, self.price_amount(price.id), start, months.next_month_start(start))
        return stripe.Invoice.construct_from(
            {
                "id": "upcoming_%s" % subscription.id,
                "object": "invoice",
                "customer": customer,
                "amount_due": line["amount"],
                "lines": {"object": "list", "data": [line]},
            },
            "sk_test",
        )

    def _list_lines(self, invoice, limit=None, starting_after=None):
        """stripe.Invoice.list_lines: the page of an invoice's lines after starting_after."""
        lines = self._lines(invoice)
        if starting_after:
            lines = lines[[line["id"] for line in lines].index(starting_after) + 1 :]
        return stripe.ListObject.construct_from(self._lines_page(invoice, lines, limit), "sk_test")

    def _collect(self, invoice_id):
        invoice = self.invoices[invoice_id]
        customer = invoice["customer"]
        due = invoice["total"] + self.balances.get(customer, 0)
        self.balances[customer] = min(due, 0)
        if due >= self.MINIMUM_CHARGE:
            self.charge_invoice(invoice_id, due)
        elif due > 0:
            self.balances[customer] = due

    def charge_invoice(self, invoice_id, amount):
        """A charge of amount cents that paid the invoice."""
        charge = stripe.Charge.construct_from(
            {
                "id": "ch_%s" % (len(self.charges) + 1),
                "object": "charge",
                "customer": self.invoices[invoice_id]["customer"],
                "invoice": invoice_id,
                "amount": amount,
                "amount_refunded": 0,
                "created": self.invoices[invoice_id].get("status_transitions", {}).get("paid_at")
                or self.now(),
                "status": "succeeded",
                "refunded": False,
                "disputed": False,
            },
            "sk_test",
        )
        self.charges.append(charge)
        self.invoices[invoice_id]["charge"] = charge.id
        return charge

    def _invoice(self, invoice_id, expand=None):
        """stripe.Invoice.retrieve, with the first page of its lines, as Stripe gives an invoice."""
        invoice = dict(self.invoices[invoice_id])
        invoice["lines"] = self._lines_page(invoice_id, self._lines(invoice_id))
        charge_id = invoice.pop("charge", None)
        invoice["charge"] = self.charge(charge_id).to_dict_recursive() if charge_id else None
        if invoice["status"] == "paid" and "status_transitions" not in invoice:
            # tests.py: Stripe records when an invoice was paid, which here is when its charge was made.
            paid_at = invoice["charge"]["created"] if charge_id else self.now()
            invoice["status_transitions"] = {"paid_at": paid_at}
        return stripe.Invoice.construct_from(invoice, "sk_test")

    def latest_charge(self, subscription):
        return self.charge(self.invoices[subscription.latest_invoice]["charge"])

    def renew(self, subscription, invoice_status="draft", status="active"):
        """The next period starts: one ending on a 1st at 00:00 UTC, as every team's is anchored, runs to the next 1st,
        and any other a month on. Stripe charges its invoice about an hour later, and a failed charge leaves the
        subscription past due."""
        start = subscription.current_period_end
        subscription["current_period_start"] = start
        subscription["current_period_end"] = (
            months.next_month_start(start) if months.month_start(start) == start else start + self.MONTH
        )
        subscription["status"] = status
        self.invoice(subscription, invoice_status, self.price_amount(subscription.plan.id))

    def pay_latest_invoice(self, subscription):
        invoice = self.invoices[subscription.latest_invoice]
        invoice["status"] = "paid"
        self._collect(invoice["id"])
        subscription["status"] = "active"

    def finish_draft(self, invoice_id):
        """About an hour after opening a draft, Stripe finalizes it with the lines it has and charges it. A card it
        declines leaves the invoice open and the subscription past due."""
        if self.invoices[invoice_id]["status"] != "draft":
            raise AssertionError("invoice %s isn't a draft" % invoice_id)
        self._charge_open(invoice_id)

    def _charge_open(self, invoice_id, raises=False):
        invoice = self.invoices[invoice_id]
        if invoice["customer"] in self.declines:
            invoice["status"] = "open"
            if invoice["subscription"]:
                self.subscription(invoice["subscription"])["status"] = "past_due"
            if raises:
                raise stripe.error.CardError("Your card was declined.", None, "card_declined")
            return
        invoice["status"] = "paid"
        invoice["status_transitions"] = {"paid_at": self.now()}
        self._collect(invoice_id)

    def _idempotent(self, key, request, params, make):
        """What the first request with an idempotency key made, given back for 24 hours to one with the same
        parameters, and the key refused with any other. A request Stripe refused saves nothing."""
        seen = self.idempotency.get(key) if key else None
        if seen and self.now() - seen["at"] < self.IDEMPOTENCY_SECONDS:
            if (seen["request"], seen["params"]) != (request, params):
                raise stripe.error.IdempotencyError(
                    "Keys for idempotent requests can only be used with the same parameters they were first used "
                    "with.",
                    None,
                )
            return seen["made"]
        made = make()
        if key:
            self.idempotency[key] = {
                "request": request,
                "params": copy.deepcopy(params),
                "made": made,
                "at": self.now(),
            }
        return made

    def _refuse_deleted(self, customer):
        if customer in self.deleted_customers:
            raise stripe.error.InvalidRequestError(
                "No such customer: '%s'" % customer, "customer", code="resource_missing"
            )

    def _create_item(self, idempotency_key=None, **params):
        """stripe.InvoiceItem.create: on the draft invoice it names, which Stripe refuses once the invoice is
        finalized, or without one waiting for the customer's next invoice."""
        self.item_requests += 1

        def make():
            self._refuse_deleted(params["customer"])
            invoice_id = params.get("invoice")
            if invoice_id:
                invoice = self.invoices.get(invoice_id)
                if not invoice or invoice["customer"] != params["customer"]:
                    raise stripe.error.InvalidRequestError("No such invoice: '%s'" % invoice_id, "invoice")
                if invoice["status"] != "draft":
                    raise stripe.error.InvalidRequestError(
                        "You can only add invoice items to draft invoices.", "invoice"
                    )
            item = stripe.InvoiceItem.construct_from(
                {
                    "id": "ii_%s" % (len(self.items) + 1),
                    "object": "invoiceitem",
                    "customer": params["customer"],
                    "amount": params["amount"],
                    "currency": params["currency"],
                    "description": params.get("description"),
                    "period": dict(params.get("period") or {"start": self.now(), "end": self.now()}),
                    "metadata": dict(params.get("metadata") or {}),
                    "invoice": None,
                    "date": self.now(),
                },
                "sk_test",
            )
            self.items.append(item)
            if invoice_id:
                self._put_on(item, invoice_id)
            return item

        return self._idempotent(idempotency_key, "invoiceitem", params, make)

    def _list(self, data, url):
        return stripe.ListObject.construct_from(
            {"object": "list", "data": data, "has_more": False, "url": url}, "sk_test"
        )

    def _list_items(self, invoice=None, customer=None, created=None, limit=None, pending=None):
        """stripe.InvoiceItem.list, newest first: those on an invoice, or a customer's, made since created["gte"]."""
        found = [
            item
            for item in self.items[::-1]
            if (invoice is None or item.invoice == invoice)
            and (customer is None or item.customer == customer)
            and (not created or item.date >= created.get("gte", 0))
            and (pending is None or (item.invoice is None) == pending)
        ]
        return self._list(found[:limit] if limit else found, "/v1/invoiceitems")

    def _create_invoice(self, idempotency_key=None, **params):
        """stripe.Invoice.create: a draft of its own for the customer, which leaves out the items waiting for the
        customer's next invoice unless told to take them."""

        def make():
            self._refuse_deleted(params["customer"])
            invoice_id = self._new_invoice(
                params["customer"],
                "draft",
                "manual",
                takes_pending=params.get("pending_invoice_items_behavior") == "include",
                metadata=dict(params.get("metadata") or {}),
                description=params.get("description"),
                auto_advance=params.get("auto_advance", True),
                collection_method=params.get("collection_method", "charge_automatically"),
                default_payment_method=params.get("default_payment_method"),
            )
            return self._invoice(invoice_id)

        return self._idempotent(idempotency_key, "invoice", params, make)

    def _list_invoices(
        self, customer=None, subscription=None, created=None, limit=None, status=None, expand=None
    ):
        """stripe.Invoice.list, newest first, each with its lines and its charge, as expand=["data.charge"] gives it."""
        found = [
            self._invoice(invoice_id)
            for invoice_id, invoice in reversed(list(self.invoices.items()))
            if (customer is None or invoice["customer"] == customer)
            and (subscription is None or invoice["subscription"] == subscription)
            and (not created or invoice["created"] >= created.get("gte", 0))
            and (status is None or invoice["status"] == status)
        ]
        return self._list(found[:limit] if limit else found, "/v1/invoices")

    def _finalize(self, invoice_id, auto_advance=None):
        """stripe.Invoice.finalize_invoice: a draft becomes open, or paid with nothing to pay."""
        invoice = self.invoices[invoice_id]
        if invoice["status"] != "draft":
            raise stripe.error.InvalidRequestError("This invoice is already finalized.", None)
        if auto_advance is not None:
            invoice["auto_advance"] = auto_advance
        invoice["status"] = "open" if invoice["total"] > 0 else "paid"
        return self._invoice(invoice_id)

    def _pay(self, invoice_id):
        """stripe.Invoice.pay: charges an open invoice now, or raises CardError for a card Stripe declines."""
        if self.invoices[invoice_id]["status"] != "open":
            raise stripe.error.InvalidRequestError(
                "Invoice is already %s." % self.invoices[invoice_id]["status"], None
            )
        self._charge_open(invoice_id, raises=True)
        return self._invoice(invoice_id)

    def items_on(self, invoice_id):
        return [item for item in self.items if item.invoice == invoice_id]

    def own_invoices(self, user):
        """The invoices of their own Stripe made for the account, for no subscription."""
        return [
            invoice
            for invoice in self.invoices.values()
            if invoice["customer"] == self.customer_id(user) and not invoice["subscription"]
        ]

    def charged(self, user):
        """Every charge Stripe made to the account, in cents, oldest first."""
        return [charge.amount for charge in self.charges if charge.customer == self.customer_id(user)]

    def invoice_created_event(self, invoice_id):
        """invoice.created as the webhook delivers it."""
        invoice = self.invoices[invoice_id]
        return {
            "id": invoice_id,
            "object": "invoice",
            "customer": invoice["customer"],
            "subscription": invoice["subscription"],
            "status": invoice["status"],
            "billing_reason": invoice["billing_reason"],
        }

    def _modify(self, subscription_id, **changes):
        """stripe.Subscription.modify. A switch Stripe invoices at once that a declined card can't pay is refused,
        changing nothing, with error_if_incomplete, and otherwise made, its invoice left open and the subscription past
        due."""
        subscription = self.subscription(subscription_id)
        if subscription.schedule and ("items" in changes or "cancel_at_period_end" in changes):
            raise stripe.error.InvalidRequestError(
                "The subscription is managed by the subscription schedule `%s`." % subscription.schedule, None
            )
        if changes.get("items"):
            now = self.now()
            old_price, new_price = subscription.plan.id, changes["items"][0]["price"]
            old_plan = self.plan_of(old_price)
            new_plan = self.plan_of(new_price)
            new_period = changes.get("billing_cycle_anchor") == "now" or (old_plan in self.ANNUAL_PLANS) != (
                new_plan in self.ANNUAL_PLANS
            )
            proration = None
            if new_period:
                # tests.py: a new billing interval, or a new anchor, starts a new period now and charges it whole.
                amount = self.price_amount(new_price)
            else:
                # tests.py: the change in price for what is left of the period, charged or, when it is less, credited,
                # on two lines over what is left of it, as Stripe prorates: a credit for the price on the subscription
                # and a charge for the new one.
                start, end = subscription.current_period_start, subscription.current_period_end
                left = max(end - now, 0) / (end - start)
                amount = int(round((self.price_amount(new_price) - self.price_amount(old_price)) * left))
                credit = -int(round(self.price_amount(old_price) * left))
                proration = [
                    self._line(subscription["items"].data[0].price, credit, now, end),
                    self._line(self._price_object(changes["items"][0]["price"]), amount - credit, now, end),
                ]
            invoiced = changes.get("proration_behavior") == "always_invoice"
            declined = invoiced and amount >= self.MINIMUM_CHARGE and subscription.customer in self.declines
            if declined and changes.get("payment_behavior") == "error_if_incomplete":
                raise stripe.error.CardError("Your card was declined.", None, "card_declined")
        if "cancel_at_period_end" in changes:
            subscription["cancel_at_period_end"] = changes["cancel_at_period_end"]
            subscription["cancel_at"] = (
                subscription.current_period_end if changes["cancel_at_period_end"] else None
            )
        if changes.get("items"):
            item = subscription["items"].data[0]
            self._set_price(item, new_price)
            subscription["plan"] = item.plan
            if new_period:
                subscription["current_period_start"] = now
                subscription["current_period_end"] = now + self.MONTH
            if invoiced:
                self.invoice(
                    subscription,
                    "open" if declined else "paid",
                    amount,
                    "subscription_update",
                    lines=proration,
                )
                if declined:
                    subscription["status"] = "past_due"
        return subscription

    def _cancel(self, subscription_id, prorate=False, invoice_now=False):
        """stripe.Subscription.cancel: the subscription ends now. With prorate, Stripe credits the unused part of
        the period to the customer's balance, on a final invoice with invoice_now or on the next one without.
        """
        subscription = self.subscription(subscription_id)
        now = self.now()
        if prorate:
            start, end = subscription.current_period_start, subscription.current_period_end
            unused = int(round(self.price_amount(subscription.plan.id) * max(end - now, 0) / (end - start)))
            customer = subscription.customer
            self.balances[customer] = self.balances.get(customer, 0) - unused
        subscription["status"] = "canceled"
        subscription["ended_at"] = now
        return subscription

    def _create_schedule(self, from_subscription):
        subscription = self.subscription(from_subscription)
        if subscription.schedule or subscription.cancel_at_period_end:
            raise stripe.error.InvalidRequestError("This subscription can't take a schedule.", None)
        schedule_id = "sub_sched_%s" % (len(self.schedules) + 1)
        phase = {
            "start_date": subscription.current_period_start,
            "end_date": subscription.current_period_end,
            "items": [{"price": subscription.plan.id, "quantity": 1}],
        }
        self.schedules[schedule_id] = stripe.SubscriptionSchedule.construct_from(
            {
                "id": schedule_id,
                "object": "subscription_schedule",
                "subscription": subscription.id,
                "current_phase": {"start_date": phase["start_date"], "end_date": phase["end_date"]},
                "phases": [phase],
            },
            "sk_test",
        )
        subscription["schedule"] = schedule_id
        return self.schedules[schedule_id]

    def _modify_schedule(self, schedule_id, phases, **settings):
        schedule = self.schedules[schedule_id]
        built = []
        for phase in phases:
            start = phase.get("start_date") or built[-1]["end_date"]
            end = phase.get("end_date") or start + self.MONTH * phase.get("iterations", 1)
            built.append(dict(phase, start_date=start, end_date=end))
        schedule["phases"] = built
        schedule["end_behavior"] = settings.get("end_behavior")
        return schedule

    def _release_schedule(self, schedule_id):
        for subscription in self.subscriptions:
            if subscription.schedule == schedule_id:
                subscription["schedule"] = None
        self.released.append(schedule_id)

    def reach_next_phase(self, subscription, invoice_status="paid"):
        """The period paid for ends, the schedule moves the subscription to its next phase's price, and Stripe
        charges that period's invoice, or opens it as a draft to charge an hour later. A charge that fails leaves the
        invoice open and the subscription past due."""
        schedule = self.schedules[subscription.schedule]
        plan = self.plan_of(schedule["phases"][1]["items"][0]["price"])
        start = subscription.current_period_end
        self.set_plan(subscription, plan)
        subscription["current_period_start"] = start
        subscription["current_period_end"] = start + (self.YEAR if plan in self.ANNUAL_PLANS else self.MONTH)
        subscription["schedule"] = None
        subscription["status"] = "past_due" if invoice_status == "open" else "active"
        self.invoice(subscription, invoice_status, self.amount(plan))

    def refund(self, charge, amount=None, metadata=None, idempotency_key=None):
        """stripe.Refund.create: amount cents of the charge, or all it has left, added to what was refunded of it
        before, made once for an idempotency key. Stripe refuses more than the charge has left."""

        def make():
            found = self.charge(charge)
            left = found.amount - found.amount_refunded
            cents = left if amount is None else amount
            if cents <= 0 or cents > left:
                raise stripe.error.InvalidRequestError(
                    "Refund amount (%s) is greater than unrefunded amount on charge (%s)" % (cents, left),
                    "amount",
                )
            found["amount_refunded"] += cents
            found["refunded"] = found.amount_refunded >= found.amount
            self.refunds.append((found.id, cents))
            refund = stripe.Refund.construct_from(
                {
                    "id": "re_%s" % len(self.refunds),
                    "object": "refund",
                    "charge": found.id,
                    "amount": cents,
                    "metadata": dict(metadata or {}),
                },
                "sk_test",
            )
            self.refund_objects.append(refund)
            return refund

        params = {"charge": charge, "amount": amount, "metadata": metadata}
        return self._idempotent(idempotency_key, "refund", params, make)

    def _list_refunds(self, charge=None, limit=None):
        """stripe.Refund.list: the refunds of a charge, newest first."""
        found = [refund for refund in self.refund_objects[::-1] if refund.charge == charge]
        return MagicMock(data=found, auto_paging_iter=lambda: iter(found))

    def _credit_balance(self, customer, idempotency_key=None, **params):
        """stripe.Customer.create_balance_transaction: amount cents added to the customer's balance, below zero for a
        credit, made once for an idempotency key."""

        def make():
            self._refuse_deleted(customer)
            self.balances[customer] = self.balances.get(customer, 0) + params["amount"]
            made = dict(params, customer=customer)
            self.balance_transactions.append(made)
            return MagicMock(id="cbtxn_%s" % len(self.balance_transactions), **made)

        return self._idempotent(idempotency_key, "balance_transaction", dict(params, customer=customer), make)

    def subscription_event(self, subscription):
        """customer.subscription.* as the webhook delivers it."""
        return {
            "id": subscription.id,
            "customer": subscription.customer,
            "status": "active",
            "plan": {"id": subscription.plan.id, "active": True},
            "cancel_at": subscription.cancel_at,
            "metadata": dict(subscription.get("metadata") or {}),
            "items": {
                "data": [
                    {
                        "price": {
                            "id": item.price.id,
                            "lookup_key": item.price.get("lookup_key"),
                            "metadata": dict(item.price.get("metadata") or {}),
                        }
                    }
                    for item in subscription["items"].data
                ]
            },
        }

    def invoice_event(self, subscription):
        """invoice.paid as the webhook delivers it."""
        return {"id": subscription.latest_invoice, "customer": subscription.customer}


class TeamStripeMixin(TeamProMixin):
    """apps/team/tests.py: team plans bought and paid for through FakeStripeBilling, with Stripe's events posted to the
    webhook."""

    def setUp(self):
        super().setUp()
        self.stripe = FakeStripeBilling(self)
        self.staff = User.objects.create_user(username="staff", is_staff=True)

    def stripe_event(self, event_type, obj):
        """apps/team/tests.py: a Stripe event posted to the webhook, with what it queued for after its commit run in
        place."""
        queued = len(connection.run_on_commit)
        response = Client().post(
            reverse("zebra:webhooks_v2"),
            json.encode({"type": event_type, "data": {"object": obj}}),
            content_type="application/json",
        )
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()
        self.assertEqual(response.status_code, 200)

    def paid_through(self, subscription):
        return datetime.datetime.fromtimestamp(subscription.current_period_end)

    def team_owner(self, username, plan=Team.PLAN_TEAM, period_end=None):
        """apps/team/tests.py: an owner whose team a paid Stripe subscription bills, and the subscription."""
        owner = self.reader(username)
        self.stripe.known_customer(owner)
        subscription = self.stripe.subscribe(owner, plan, period_end=period_end)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
        self.assertEqual(self.owned_team(owner).billing_reference, subscription.id)
        return owner, subscription

    def buy_team(self, user, plan=Team.PLAN_TEAM, path="stripe_checkout", **post):
        """apps/team/tests.py: user agrees to plan's rates and a maximum team size in the team dialog, pays on Stripe
        Checkout, and Stripe tells NewsBlur the first invoice is paid. Returns the subscription Checkout made.
        """
        self.stripe.known_customer(user)
        location = self.team_checkout(user, plan, path, **post)
        self.assertTrue(location.startswith("https://checkout.stripe.com/"), location)
        subscription = self.stripe.complete_checkout(user)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
        return subscription

    def refusal(self, location):
        """apps/team/tests.py: why a team checkout was refused, from where the reader was sent, or None."""
        return parse_qs(urlparse(location).query).get("team_purchase", [None])[0]

    def joins(self, username, team, at):
        """apps/team/tests.py: a new account joins the team by its join link at at, a Unix time."""
        self.pin_clock(at)
        user = self.reader(username)
        self.join(user, self.join_link_token(team, Team.objects.get(pk=team.pk).owner))
        return user

    def reads(self, user, at):
        """apps/team/tests.py: user opens a story at at, a Unix time, which every way of reading records through
        note_reading (apps/team/accounts.py)."""
        self.pin_clock(at)
        site_accounts(User.objects.get(pk=user.pk)).note_reading()

    def renews(self, subscription, at, notify=True):
        """apps/team/tests.py: at at, a 1st, Stripe opens the subscription's renewal invoice as a draft and, unless told
        not to, sends invoice.created. Returns the draft's id."""
        self.pin_clock(at)
        self.stripe.renew(subscription)
        if notify:
            self.stripe_event(
                "invoice.created", self.stripe.invoice_created_event(subscription.latest_invoice)
            )
        return subscription.latest_invoice

    def charge_draft(self, subscription, draft, at):
        """apps/team/tests.py: Stripe finalizes and charges the draft at at, and sends invoice.paid."""
        self.pin_clock(at)
        self.stripe.finish_draft(draft)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))

    def run_bills(self, at):
        """apps/team/tests.py: what was queued to bill a month's teammates (apps/team/month_bill.py) runs at at, a Unix
        time, as a Celery worker runs it once its countdown is over."""
        calls = list(self.queued_bills.call_args_list)
        self.queued_bills.reset_mock()
        self.pin_clock(at)
        for call in calls:
            BillTeamMonth.apply(kwargs=call.kwargs["kwargs"]).get()

    def backstop(self, at):
        """apps/team/tests.py: the hourly TeamProGrants runs at at, a Unix time, and the bills it queued run."""
        self.pin_clock(at)
        self.committed(TeamProGrants)
        self.run_bills(at)

    def heir_of(self, owner):
        """apps/team/tests.py: a teammate the owner asked to take their team over."""
        team = self.owned_team(owner)
        heir = self.reader("heir")
        self.join(heir, self.join_link_token(team, owner))
        self.post(owner, "transfer_ownership", team_id=team.pk, user_id=heir.pk)
        return heir, team


@override_settings(**USAGE_PRICES)
class Test_TeamStripeBilling(TeamStripeMixin, TestCase):
    """apps/team/stripe_billing.py: team plans bought, renewed, switched, cancelled and refunded through Stripe."""

    def test_a_team_bought_on_any_day_renews_from_the_next_1st_at_midnight_utc(self):
        year = self.common_year()
        base = self.stripe.amount(Team.PLAN_TEAM)
        # Each buyer, when they buy, the 1st their team is anchored to, and what Stripe charges for the part month.
        purchases = [
            # An hour before February: under Stripe's least charge, so the invoice is paid with no charge at all.
            ("lastday", utc_time(year, 1, 31, 23), utc_time(year, 2, 1), None),
            # 18 and a half of a February's 28 days are left.
            ("february", utc_time(year, 2, 10, 12), utc_time(year, 3, 1), round(base * 18.5 / 28)),
            ("december", utc_time(year, 12, 16), utc_time(year + 1, 1, 1), round(base * 16 / 31)),
        ]
        # The server's clock and the buyers' own are 14 hours ahead of UTC, where January 31 at 23:00 is February 1.
        with self.settings(TIME_ZONE="Pacific/Kiritimati"):
            self.assertEqual(datetime.datetime.fromtimestamp(purchases[0][1]).day, 1)
            for username, bought_at, first_of_month, first_charge in purchases:
                with self.subTest(username):
                    self.pin_clock(bought_at)
                    buyer = self.reader(username)
                    Profile.objects.filter(user=buyer).update(timezone="Pacific/Kiritimati")

                    subscription = self.buy_team(buyer)

                    self.assertEqual(
                        self.owned_team(buyer).paid_through, datetime.datetime.fromtimestamp(first_of_month)
                    )
                    charges = [
                        charge.amount
                        for charge in self.stripe.charges
                        if charge.customer == subscription.customer
                    ]
                    self.assertEqual(charges, [first_charge] if first_charge else [])
                    self.assertEqual(self.plan_of(buyer), "pro")

    def test_a_team_checkout_closes_by_the_1st_its_subscription_is_anchored_to(self):
        first_of_month = utc_time(self.common_year(), 3, 1)
        early, late = self.reader("early"), self.reader("late")
        for user in (early, late):
            self.stripe.known_customer(user)
        # Ten days before the 1st the session stays open as long as Stripe keeps one.
        self.pin_clock(first_of_month - 10 * 24 * 3600)
        self.assertTrue(self.team_checkout(early).startswith("https://checkout.stripe.com/"))

        # Ten hours before it, the session closes at the 1st, so it can't be paid once the month it was for has begun.
        self.pin_clock(first_of_month - 10 * 3600)
        self.team_checkout(late)

        with self.assertRaises(stripe.error.InvalidRequestError):
            self.stripe.complete_checkout(late, at=first_of_month + 3600)
        self.assertIsNone(self.owned_team(late))

    def test_no_team_checkout_opens_in_the_half_hour_before_a_1st(self):
        year = self.common_year()
        buyer = self.reader("buyer")
        self.stripe.known_customer(buyer)
        self.pin_clock(utc_time(year, 4, 30, 23, 40))

        location = urlparse(self.team_checkout(buyer))

        self.assertEqual(
            (parse_qs(location.query)["team_purchase"], parse_qs(location.query)["retry_at"]),
            (["month_turning"], [str(utc_time(year, 5, 1))]),
        )
        self.stripe.checkout.assert_not_called()
        self.assertFalse(TeamRateAgreement.objects.filter(user_id=buyer.pk).exists())
        # Forty minutes before the 1st it still opens, and from the 1st on it is anchored to the 1st after.
        for bought_at, first_of_month in (
            (utc_time(year, 4, 30, 23, 20), utc_time(year, 5, 1)),
            (utc_time(year, 5, 1), utc_time(year, 6, 1)),
        ):
            self.pin_clock(bought_at)
            self.team_checkout(buyer)
            anchor = self.stripe.checkout.call_args.kwargs["subscription_data"]["billing_cycle_anchor"]
            self.assertEqual(anchor, first_of_month)

    def test_a_team_checkout_needs_the_rates_agreed_to_and_a_maximum_team_size(self):
        buyer = self.reader("buyer")
        self.stripe.known_customer(buyer)
        refused = [
            (dict(agreed_plan=None, agreed_rate_version=None), "agree_to_rates"),
            (dict(agreed_plan=Team.PLAN_TEAM_ENTERPRISE), "agree_to_rates"),
            (dict(agreed_rate_version="0"), "agree_to_rates"),
            (dict(seat_limit=None), "choose_size"),
            (dict(seat_limit="0"), "choose_size"),
            (dict(seat_limit="ten"), "choose_size"),
        ]
        for post, reason in refused:
            with self.subTest(post=post):
                self.assertEqual(self.refusal(self.team_checkout(buyer, Team.PLAN_TEAM, **post)), reason)
        self.stripe.checkout.assert_not_called()
        self.assertFalse(TeamRateAgreement.objects.exists())

        location = self.team_checkout(buyer, Team.PLAN_TEAM_ENTERPRISE, seat_limit="12")

        [session] = self.stripe.sessions
        self.assertEqual(location, session.url)
        [agreement] = TeamRateAgreement.objects.all()
        self.assertEqual(
            (
                agreement.user_id,
                agreement.plan,
                agreement.seat_limit,
                agreement.checkout_session_id,
                agreement.team,
            ),
            (buyer.pk, Team.PLAN_TEAM_ENTERPRISE, 12, session.id, None),
        )
        # Both plans' rates as the dialog showed them, whichever was chosen.
        self.assertEqual(
            (
                agreement.team_base_cents,
                agreement.team_teammate_cents,
                agreement.enterprise_base_cents,
                agreement.enterprise_teammate_cents,
            ),
            (4900, 600, 7900, 900),
        )

    def test_the_first_payment_links_the_agreement_and_sets_the_teams_size_once(self):
        buyer = self.reader("buyer")

        subscription = self.buy_team(buyer, seat_limit="25")

        team = self.owned_team(buyer)
        agreement = TeamRateAgreement.objects.get(user_id=buyer.pk)
        self.assertEqual(
            (team.seat_limit, team.rate_agreement_id, agreement.team_id), (25, agreement.pk, team.pk)
        )
        # A size changed since stays through the renewals, whose subscription still names the agreement.
        Team.objects.filter(pk=team.pk).update(seat_limit=30)
        self.stripe.renew(subscription, invoice_status="paid")
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
        self.assertEqual(self.owned_team(buyer).seat_limit, 30)

    def test_the_teammate_taking_a_team_over_agrees_to_its_rates_and_keeps_its_maximum_size(self):
        owner, _ = self.team_owner("teamowner")
        heir, team = self.heir_of(owner)
        for username in ("first", "second"):
            self.join(self.reader(username), self.join_link_token(team, owner))
        self.stripe.known_customer(heir)
        self.assertEqual(team.seat_limit, Team.DEFAULT_SEAT_LIMIT)

        self.assertEqual(self.refusal(self.team_checkout(heir, agreed_plan=None)), "agree_to_rates")
        # Four people hold seats on it, and the team's maximum is what the new owner confirms.
        self.assertEqual(self.refusal(self.team_checkout(heir, seat_limit="3")), "seat_limit_below_seats")
        self.assertEqual(self.refusal(self.team_checkout(heir, seat_limit="6")), "confirm_size")
        self.team_checkout(heir, seat_limit=str(Team.DEFAULT_SEAT_LIMIT))
        # The old owner raises it before the new owner's payment lands, and the hand over keeps it.
        self.post(owner, "seat_limit", team_id=team.pk, seat_limit="12")
        subscription = self.stripe.complete_checkout(heir)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))

        team.refresh_from_db()
        self.assertEqual(
            (team.owner, team.billing_reference, team.seat_limit, team.rate_agreement.user_id),
            (heir, subscription.id, 12, heir.pk),
        )

    def test_a_checkout_starts_one_team_whatever_order_its_events_arrive_in(self):
        buyer = self.reader("buyer", "free", feeds=2)
        subscription = self.stripe.subscribe(buyer, Team.PLAN_TEAM)
        # A usage billing subscription started after the team's, which Stripe lists ahead of it.
        self.stripe.subscribe(
            buyer, "usage", invoice_status="draft", prices=["price_text_classifier", "price_image_classifier"]
        )
        charge = self.stripe.latest_charge(subscription)

        # Stripe sends these before checkout.session.completed stores the customer on the account.
        self.stripe_event("customer.subscription.created", self.stripe.subscription_event(subscription))
        self.stripe_event("charge.succeeded", {"id": charge.id, "customer": charge.customer})
        self.assertIsNone(self.owned_team(buyer))
        self.stripe_event(
            "checkout.session.completed",
            {
                "customer": subscription.customer,
                "subscription": subscription.id,
                "metadata": {"newsblur_user_id": str(buyer.pk)},
            },
        )
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))

        [team] = Team.objects.filter(owner=buyer)
        self.assertEqual(
            (team.plan, team.status, team.billing_provider, team.billing_reference, team.paid_through),
            (
                Team.PLAN_TEAM,
                Team.STATUS_ACTIVE,
                Team.PROVIDER_STRIPE,
                subscription.id,
                self.paid_through(subscription),
            ),
        )
        self.assertEqual(self.plan_of(buyer), "pro")
        self.assertEqual(self.muted_sites(buyer), 0)
        [welcome] = self.mail_to(buyer)
        self.assertIn("?next=team", welcome.body)
        EmailNewPremium.delay.assert_not_called()
        EmailNewPremiumPro.delay.assert_not_called()
        EmailStaffPremiumUpgrade.delay.assert_called_once_with(
            user_id=buyer.pk, tier=Team.PLAN_TEAM, previous_tier="free"
        )

    def test_a_team_starts_only_once_stripe_shows_its_invoice_paid(self):
        buyer = self.reader("buyer")
        self.stripe.known_customer(buyer)
        subscription = self.stripe.subscribe(
            buyer, Team.PLAN_TEAM, invoice_status="open", status="incomplete"
        )

        # The event says the subscription is active on the team price. Stripe says otherwise.
        self.stripe_event("customer.subscription.created", self.stripe.subscription_event(subscription))
        self.assertIsNone(self.owned_team(buyer))

        # Charged, but the invoice isn't marked paid yet: neither a team nor Premium.
        subscription["status"] = "active"
        charge = self.stripe.charge_invoice(subscription.latest_invoice, self.stripe.amount(Team.PLAN_TEAM))
        self.stripe_event("charge.succeeded", {"id": charge.id, "customer": charge.customer})
        self.assertIsNone(self.owned_team(buyer))
        self.assertEqual(self.plan_of(buyer), "free")
        EmailNewPremium.delay.assert_not_called()

        self.stripe.invoices[subscription.latest_invoice]["status"] = "paid"
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
        self.assertEqual(self.owned_team(buyer).paid_through, self.paid_through(subscription))
        self.assertEqual(self.plan_of(buyer), "pro")

    def test_only_a_charged_renewal_moves_the_paid_period(self):
        owner, subscription = self.team_owner("teamowner")
        first_period = self.paid_through(subscription)

        # The new period starts before Stripe charges it, and then the charge fails.
        self.stripe.renew(subscription)
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        self.assertEqual(self.owned_team(owner).paid_through, first_period)
        self.stripe.invoices[subscription.latest_invoice]["status"] = "open"
        subscription["status"] = "past_due"
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        TeamProGrants()
        team = self.owned_team(owner)
        self.assertEqual((team.paid_through, team.status), (first_period, Team.STATUS_ACTIVE))

        self.stripe.pay_latest_invoice(subscription)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
        self.assertEqual(self.owned_team(owner).paid_through, self.paid_through(subscription))

    def test_a_recovered_payment_brings_a_lapsed_team_back(self):
        owner, subscription = self.team_owner("teamowner")
        member = self.reader("member")
        self.join(member, self.join_link_token(self.owned_team(owner), owner))
        # Its first month ended two days ago.
        subscription["current_period_end"] = int((self.now - self.days(2)).timestamp())
        Team.objects.filter(owner=owner).update(paid_through=self.paid_through(subscription))
        self.stripe.renew(subscription, invoice_status="open", status="past_due")
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        self.committed(TeamProGrants)
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        self.assertEqual(self.plan_of(member), "free")

        self.stripe.pay_latest_invoice(subscription)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))

        team = self.owned_team(owner)
        self.assertEqual(
            (team.status, team.paid_through), (Team.STATUS_ACTIVE, self.paid_through(subscription))
        )
        self.assertEqual(self.plan_of(member), "pro")

    def test_a_teammate_or_an_owner_billed_elsewhere_cannot_buy_a_team(self):
        member = self.reader("member")
        self.join(member)
        # Staff comp self.owner's team, which is paid for that way.
        for buyer, reason in ((member, "on_team"), (self.owner, "team_billed_elsewhere")):
            self.stripe.known_customer(buyer)
            self.stripe.subscribe(buyer, "premium")
            for path in ("stripe_checkout", "switch_stripe_subscription"):
                response = self.profile_post(buyer, path, plan=Team.PLAN_TEAM_ENTERPRISE)
                self.assertIn("team_purchase=%s" % reason, response["Location"])
        self.stripe.checkout.assert_not_called()
        self.stripe.modify.assert_not_called()
        self.assertIsNone(self.owned_team(member))
        self.assertEqual(self.owned_team(self.owner).billing_provider, Team.PROVIDER_COMP)

        # Anyone else goes to Stripe Checkout, for the active price the plan's lookup key finds, and comes back to a page
        # that waits for the team. Stripe is asked for the price once a day.
        buyer = self.reader("buyer")
        self.assertEqual(self.team_checkout(buyer), "https://checkout.stripe.com/c/pay/cs_1")
        session = self.stripe.checkout.call_args.kwargs
        self.assertEqual(session["line_items"][0]["price"], self.stripe.TEAM_PRICES[Team.PLAN_TEAM][0])
        self.assertTrue(session["success_url"].endswith("%s?plan=team" % reverse("stripe-return")))
        self.team_checkout(self.reader("another"))
        self.assertEqual(self.stripe.price_list.call_count, 1)

    def return_status(self, user, plan, retries=0):
        """apps/team/tests.py: what the page after a purchase reads each time it polls (apps/profile/views.py
        profile_is_premium), with what it queued for after its commit run in place."""
        response = self.committed(
            self.client_for(user).get, "/profile/is_premium", {"plan": plan, "retries": retries}
        )
        return json.decode(response.content)

    def forget_return_reads(self, user):
        # tests.py: the minute-long holds on reading the provider outlive a test run, and user ids repeat.
        cache.delete_many(["payment_return_sync:%s:%s" % (user.pk, stage) for stage in ("early", "last")])

    def test_the_page_after_a_team_checkout_waits_for_the_team_not_a_plan_of_the_buyers_own(self):
        buyer = self.reader("buyer", "pro", premium_expire=self.now + self.days(200))
        self.forget_return_reads(buyer)
        self.stripe.known_customer(buyer)
        subscription = self.stripe.subscribe(buyer, Team.PLAN_TEAM_ENTERPRISE)

        # Stripe's notifications haven't arrived, so the page waits until it reads Stripe itself.
        self.assertFalse(self.return_status(buyer, Team.PLAN_TEAM_ENTERPRISE)["ready"])
        status = self.return_status(
            buyer, Team.PLAN_TEAM_ENTERPRISE, retries=profile_views.PAYMENT_RETURN_SYNC_RETRY
        )

        self.assertTrue(status["ready"])
        team = self.owned_team(buyer)
        self.assertEqual((team.plan, team.billing_reference), (Team.PLAN_TEAM_ENTERPRISE, subscription.id))

    def test_a_team_plans_page_is_ready_only_for_the_owner_of_a_team_on_that_plan(self):
        owner, _ = self.team_owner("teamowner")
        member = self.reader("member")
        self.join(member, self.join_link_token(self.owned_team(owner), owner))

        self.assertTrue(self.return_status(owner, Team.PLAN_TEAM)["ready"])
        self.assertFalse(self.return_status(owner, Team.PLAN_TEAM_ENTERPRISE)["ready"])
        self.assertFalse(self.return_status(member, Team.PLAN_TEAM)["ready"])

        # Enterprise covers what the Team plan's page waits for.
        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)
        self.assertTrue(self.return_status(owner, Team.PLAN_TEAM_ENTERPRISE)["ready"])
        self.assertTrue(self.return_status(owner, Team.PLAN_TEAM)["ready"])

    def test_a_team_that_never_starts_gives_the_buyer_no_plan_of_their_own_and_tells_staff(self):
        buyer = self.reader("buyer")
        self.forget_return_reads(buyer)
        self.stripe.known_customer(buyer)

        status = self.return_status(buyer, Team.PLAN_TEAM, retries=profile_views.PAYMENT_RETURN_LAST_RETRY)

        self.assertEqual((status["code"], status["ready"]), (-1, False))
        self.assertEqual(self.plan_of(buyer), "free")
        self.assertIsNone(self.owned_team(buyer))
        [staff_email] = [message for message in mail.outbox if "activation failed" in message.subject]
        self.assertIn("team", staff_email.subject.lower())

    def test_a_stripe_plan_holder_buys_a_team_on_a_subscription_of_its_own_and_their_plan_turns_to_credit(
        self,
    ):
        self.pin_clock(self.mid_month())
        subscriber = self.reader("subscriber", "premium", premium_expire=self.now + self.days(200))
        self.stripe.known_customer(subscriber)
        own = self.stripe.subscribe(
            subscriber,
            "premium",
            period_end=datetime.datetime.fromtimestamp(self.billing_clock) + self.days(200),
        )

        # Asking to move their Premium onto Premium Team sends them to Stripe Checkout instead.
        subscription = self.buy_team(subscriber, path="switch_stripe_subscription")

        self.assertNotEqual(subscription.id, own.id)
        team = self.owned_team(subscriber)
        self.assertEqual((team.plan, team.billing_reference), (Team.PLAN_TEAM, subscription.id))
        self.assertEqual(self.plan_of(subscriber), "pro")
        # Their Premium ends at once, and the 200 days left of the year it paid for are a credit on their Stripe
        # balance, which pays toward the team's next invoices.
        self.assertEqual(own.status, "canceled")
        self.assertAlmostEqual(self.stripe.balance(subscriber), -3600 * 200 / 365, delta=1)
        self.stripe.modify.assert_not_called()

        # Team up to Enterprise is at once, on the team's own subscription.
        self.switch_plan(subscriber, Team.PLAN_TEAM_ENTERPRISE)
        [switch] = self.stripe.modify.call_args_list
        self.assertEqual(
            (switch.args, switch.kwargs["proration_behavior"]), ((subscription.id,), "always_invoice")
        )
        self.assertEqual(self.owned_team(subscriber).plan, Team.PLAN_TEAM_ENTERPRISE)
        self.assertEqual(len(self.stripe.sessions), 1)

    def test_switching_from_a_team_plan_to_an_own_plan_keeps_the_team_until_the_paid_month_ends(self):
        owner, subscription = self.team_owner("teamowner", plan=Team.PLAN_TEAM_ENTERPRISE)
        member = self.reader("member")
        self.join(member, self.join_link_token(self.owned_team(owner), owner))
        period_end = subscription.current_period_end

        self.profile_post(owner, "switch_stripe_subscription", plan="pro")

        schedule = self.stripe.schedules[subscription.schedule]
        self.assertEqual(schedule["phases"][0]["end_date"], period_end)
        self.assertEqual(schedule["phases"][1]["items"][0]["price"], Profile.plan_to_stripe_price("pro"))
        team = self.owned_team(owner)
        self.assertEqual(
            (team.plan, team.status, team.paid_through),
            (Team.PLAN_TEAM_ENTERPRISE, Team.STATUS_ACTIVE, self.paid_through(subscription)),
        )
        self.assertEqual(Profile.objects.get(user=owner).canonical()["team_pending_plan"], "pro")
        self.assertEqual(Profile.objects.get(user=member).canonical()["team_pending_plan"], "pro")
        self.stripe.modify.assert_not_called()
        self.assertEqual(self.plan_of(member), "pro")

        # Moving to the other team plan meanwhile happens at once and drops the switch waiting for the month's end.
        self.switch_plan(owner, Team.PLAN_TEAM)
        self.assertIsNone(subscription.schedule)
        team = self.owned_team(owner)
        self.assertEqual((team.plan, team.pending_plan), (Team.PLAN_TEAM, None))

        # Choosing the team plan paid for again drops a waiting switch too.
        self.profile_post(owner, "switch_stripe_subscription", plan="pro")
        self.switch_plan(owner, Team.PLAN_TEAM)
        self.assertIsNone(subscription.schedule)
        self.assertIsNone(Profile.objects.get(user=owner).canonical()["team_pending_plan"])
        self.assertIsNone(Profile.objects.get(user=member).canonical()["team_pending_plan"])

        # A lower price put on the subscription some other way still waits for the month paid for.
        self.stripe.set_plan(subscription, "pro")
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)

    def test_a_switch_between_the_team_plans_happens_at_once_and_prorates_the_base(self):
        # Ten days are left of the month the team paid for.
        owner, subscription = self.team_owner(
            "teamowner", plan=Team.PLAN_TEAM_ENTERPRISE, period_end=self.now + self.days(10)
        )
        period = (subscription.current_period_start, subscription.current_period_end)

        down = self.switch_plan(owner, Team.PLAN_TEAM)

        location = urlparse(down["Location"])
        self.assertEqual(
            (location.path, parse_qs(location.query)), (reverse("stripe-return"), {"plan": [Team.PLAN_TEAM]})
        )
        team = self.owned_team(owner)
        self.assertEqual(
            (team.plan, team.pending_plan, team.billing_reference), (Team.PLAN_TEAM, None, subscription.id)
        )
        self.assertIsNone(subscription.schedule)
        # The subscription keeps its dates, so it still renews on the same day, and what is left of the month at
        # Enterprise's higher base comes back as credit.
        self.assertEqual((subscription.current_period_start, subscription.current_period_end), period)
        left = (period[1] - time.time()) / (period[1] - period[0])
        enterprise, team_base = self.stripe.amount(Team.PLAN_TEAM_ENTERPRISE), self.stripe.amount(
            Team.PLAN_TEAM
        )
        self.assertAlmostEqual(self.stripe.balance(owner), -(enterprise - team_base) * left, delta=2)

        # Back up at once, which that credit pays for.
        up = self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)
        self.assertEqual(parse_qs(urlparse(up["Location"]).query), {"plan": [Team.PLAN_TEAM_ENTERPRISE]})
        self.assertEqual(self.owned_team(owner).plan, Team.PLAN_TEAM_ENTERPRISE)
        self.assertAlmostEqual(self.stripe.balance(owner), 0, delta=2)

    def test_a_teammate_who_switches_their_own_plan_down_keeps_team_pro_until_the_seat_ends(self):
        member = self.reader("member", "pro", premium_expire=self.now + self.days(25))
        self.stripe.known_customer(member)
        self.stripe.subscribe(member, "pro")
        self.join(member)

        self.profile_post(member, "switch_stripe_subscription", plan="archive")

        self.assertEqual(self.plan_of(member), "pro")
        self.leave(member)
        self.assertEqual(self.plan_of(member), "archive")

    def test_a_switch_down_starts_the_lower_plan_once_the_paid_month_ends(self):
        # Both months ended an hour ago, which is when Stripe moves a subscription on to its next phase.
        period_end = self.now - datetime.timedelta(hours=1)
        down, down_subscription = self.team_owner("down", period_end=period_end)
        member = self.reader("member", "archive", premium_expire=self.now + self.days(100))
        self.join(member, self.join_link_token(self.owned_team(down), down))
        # An owner who also has Archive of their own until well after the switch keeps it.
        kept = self.reader("kept", "archive", premium_expire=self.now + self.days(200))
        self.stripe.known_customer(kept)
        kept_subscription = self.stripe.subscribe(kept, Team.PLAN_TEAM, period_end=period_end)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(kept_subscription))
        for owner in (down, kept):
            self.profile_post(owner, "switch_stripe_subscription", plan="premium")
        self.assertEqual(self.owned_team(down).status, Team.STATUS_ACTIVE)

        for subscription in (down_subscription, kept_subscription):
            self.stripe.reach_next_phase(subscription)
            self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
            self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))

        team = self.owned_team(down)
        self.assertEqual((team.status, team.pending_plan), (Team.STATUS_INACTIVE, None))
        self.assertEqual(self.plan_of(down), "premium")
        self.assertEqual(self.plan_of(member), "archive")
        self.assertEqual(
            (self.owned_team(kept).status, self.plan_of(kept)), (Team.STATUS_INACTIVE, "archive")
        )

    def test_cancelling_runs_to_the_end_of_the_paid_month_keeps_the_team_and_bills_its_last_teammates_once(
        self,
    ):
        year = self.common_year()
        self.pin_clock(utc_time(year, 11, 10, 12))
        owner = self.reader("teamowner")
        subscription = self.buy_team(owner)
        member = self.joins("member", self.owned_team(owner), utc_time(year, 11, 10, 13))
        self.reads(member, utc_time(year, 11, 11))
        self.profile_post(owner, "switch_stripe_subscription", plan="pro")
        schedule_id = subscription.schedule

        self.profile_post(owner, "cancel_premium")

        self.assertEqual(self.stripe.released, [schedule_id])
        self.assertTrue(subscription.cancel_at_period_end)
        team = self.owned_team(owner)
        self.assertEqual(
            (team.status, team.paid_through, team.pending_plan),
            (Team.STATUS_ACTIVE, self.paid_through(subscription), None),
        )
        # Stripe ends the subscription at the 1st, with no renewal draft, and sends its event twice.
        self.pin_clock(utc_time(year, 12, 1))
        subscription["status"] = "canceled"
        for _ in range(2):
            self.stripe_event("customer.subscription.deleted", self.stripe.subscription_event(subscription))
        self.run_bills(utc_time(year, 12, 1, 0, 5))

        # A few minutes on, the last month's teammates are charged on an invoice of its own to the card the team was
        # paid with: 20 days and 11 hours of November's 30 for the member, $4.
        [invoice] = self.stripe.own_invoices(owner)
        [item] = self.stripe.items
        self.assertEqual(
            (item.invoice, item.amount, invoice["status"], invoice["default_payment_method"]),
            (invoice["id"], 400, "paid", self.stripe.card(owner)),
        )
        # Stripe ending the subscription changes nothing until the month paid for has passed (apps/team/tasks.py),
        # and no month after it is billed.
        self.backstop(utc_time(year, 12, 1, 3))
        self.backstop(utc_time(year + 1, 1, 1, 3))
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)
        self.assertEqual(len(self.stripe.items), 1)
        self.assertEqual(self.stripe.charged(owner)[1:], [400])

    def test_a_full_refund_ends_the_team_at_once_for_good(self):
        owner, subscription = self.team_owner("teamowner")
        member = self.reader("member")
        self.join(member, self.join_link_token(self.owned_team(owner), owner))

        # A partial refund is a credit, not the end of the team.
        self.profile_post(self.staff, "refund_premium", user_id=owner.pk, partial="true")
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)

        self.profile_post(self.staff, "refund_premium", user_id=owner.pk)

        team = self.owned_team(owner)
        self.assertEqual(team.status, Team.STATUS_INACTIVE)
        self.assertLess(team.paid_through, datetime.datetime.now())
        self.assertEqual(self.plan_of(member), "free")
        # Later events for the subscription, which Stripe still shows as paid up, don't bring it back.
        charge = self.stripe.latest_charge(subscription)
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        self.stripe_event("charge.refunded", {"id": charge.id, "customer": charge.customer})
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        # The owner, with no plan of their own, expires from now through the usual window, not from the end of the
        # month the refund paid back.
        self.assertEqual(self.plan_of(owner), "pro")
        self.assertLessEqual(self.premium_expire(owner), datetime.datetime.now())

    def test_a_refund_made_in_stripe_or_a_dispute_ends_the_team(self):
        refunded, refunded_subscription = self.team_owner("refunded")
        disputed, disputed_subscription = self.team_owner("disputed")

        refunded_charge = self.stripe.latest_charge(refunded_subscription)
        self.stripe.refund(refunded_charge.id)
        self.stripe_event("charge.refunded", {"id": refunded_charge.id, "customer": refunded_charge.customer})
        disputed_charge = self.stripe.latest_charge(disputed_subscription)
        disputed_charge["disputed"] = True
        self.stripe_event("charge.dispute.created", {"id": "dp_1", "charge": disputed_charge.id})

        for owner, subscription in ((refunded, refunded_subscription), (disputed, disputed_subscription)):
            self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
            self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
            self.assertEqual(self.plan_of(owner), "pro")
            self.assertLessEqual(self.premium_expire(owner), datetime.datetime.now())

    def own_paypal_subscriber(self, username):
        """apps/team/tests.py: someone paying for Premium through PayPal on their own, with PayPal stood in for by
        FakePayPal, and that stand in."""
        user = self.reader(username, "premium", premium_expire=self.now + self.days(200))
        Profile.objects.filter(user=user).update(paypal_sub_id="I-OWN")
        PaypalIds.objects.create(user=user, paypal_sub_id="I-OWN")
        return user, FakePayPal(self, "I-OWN")

    def test_a_stripe_team_purchase_stops_the_owners_own_paypal_renewal_without_a_refund(self):
        owner, paypal = self.own_paypal_subscriber("teamowner")
        self.stripe.known_customer(owner)
        subscription = self.stripe.subscribe(owner, Team.PLAN_TEAM_ENTERPRISE)

        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))

        team = self.owned_team(owner)
        self.assertEqual(
            (team.plan, team.billing_provider, team.billing_reference),
            (Team.PLAN_TEAM_ENTERPRISE, Team.PROVIDER_STRIPE, subscription.id),
        )
        self.assertEqual(paypal.posts, ["/v1/billing/subscriptions/I-OWN/suspend"])
        self.assertEqual(self.staff_events(), [])
        # The Premium they paid for through PayPal stays theirs beneath the team.
        self.assertEqual(TeamProGrant.objects.get(user=owner).own_tier, TeamProGrant.TIER_PREMIUM)

    def test_a_stripe_payment_older_than_the_teams_newest_leaves_its_billing_alone(self):
        owner, subscription = self.team_owner("teamowner")
        # Stripe was paid for this subscription two days before the owner bought Enterprise on another.
        self.stripe.invoices[subscription.latest_invoice]["status_transitions"] = {
            "paid_at": int((self.now - self.days(2)).timestamp())
        }
        self.pay(owner, self.now + self.days(31), plan=Team.PLAN_TEAM_ENTERPRISE, reference="sub_newer")

        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))

        team = self.owned_team(owner)
        self.assertEqual(
            (team.plan, team.billing_provider, team.billing_reference),
            (Team.PLAN_TEAM_ENTERPRISE, Team.PROVIDER_STRIPE, "sub_newer"),
        )

    def test_an_owner_gets_back_a_plan_kept_beside_the_team_but_not_one_turned_into_credit(self):
        lifetime = self.reader("lifetime", "archive")
        self.stripe.known_customer(lifetime)
        subscription = self.stripe.subscribe(lifetime, Team.PLAN_TEAM)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
        self.assertEqual(self.plan_of(lifetime), "pro")

        self.profile_post(self.staff, "refund_premium", user_id=lifetime.pk)

        self.assertEqual(self.owned_team(lifetime).status, Team.STATUS_INACTIVE)
        self.assertEqual(self.plan_of(lifetime), "archive")
        self.assertIsNone(self.premium_expire(lifetime))

        # A Premium subscription the team's first payment ended, its unused part credited toward the team, isn't put
        # back.
        subscriber = self.reader("subscriber", "premium", premium_expire=self.now + self.days(200))
        self.stripe.known_customer(subscriber)
        self.stripe.subscribe(subscriber, "premium")
        self.buy_team(subscriber)
        self.assertEqual(self.plan_of(subscriber), "pro")

        self.lapse(subscriber)

        self.assertEqual(self.owned_team(subscriber).status, Team.STATUS_INACTIVE)
        self.assertEqual(self.plan_of(subscriber), "pro")
        self.assertFalse(TeamProGrant.objects.filter(user=subscriber).exists())

    def test_a_stripe_subscription_set_to_end_leaves_the_team_with_the_subscription_billing_it(self):
        owner = self.reader("teamowner")
        self.stripe.known_customer(owner)
        subscription = self.stripe.subscribe(owner, Team.PLAN_TEAM)
        self.stripe.invoices[subscription.latest_invoice]["status_transitions"] = {
            "paid_at": int((self.now - self.days(10)).timestamp())
        }
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
        # Another subscription bills the team from five days ago. The first is charged again now and set to end.
        self.pay(owner, self.now + self.days(31), reference="sub_other", paid_at=self.now - self.days(5))
        self.stripe.renew(subscription, invoice_status="paid")
        subscription["cancel_at_period_end"] = True
        subscription["cancel_at"] = subscription.current_period_end

        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))

        self.assertEqual(self.owned_team(owner).billing_reference, "sub_other")

    def test_a_paypal_renewal_a_stripe_purchase_replaces_is_retried_and_then_goes_to_staff(self):
        owner, paypal = self.own_paypal_subscriber("teamowner")
        # PayPal answers every suspend, but the subscription goes on renewing.
        paypal.suspends = False
        self.stripe.known_customer(owner)
        subscription = self.stripe.subscribe(owner, Team.PLAN_TEAM_ENTERPRISE)

        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))

        self.assertEqual(self.owned_team(owner).billing_reference, subscription.id)
        self.assertEqual(paypal.status, "ACTIVE")
        self.assertGreater(paypal.posts.count("/v1/billing/subscriptions/I-OWN/suspend"), 1)
        self.assertEqual(self.staff_events(), ["team_renewal_unconfirmed"])
        # The subscription that bills the team now keeps renewing.
        self.assertFalse(subscription.cancel_at_period_end)

    def test_a_payment_that_renews_the_team_first_keeps_it_from_an_older_refund_or_switch_down(self):
        refunded, refunded_subscription = self.team_owner("refunded")
        down, down_subscription = self.team_owner("down", period_end=self.now - datetime.timedelta(hours=1))
        self.profile_post(down, "switch_stripe_subscription", plan="premium")

        def renewed_first(owner, end_team):
            def renew_then_end(*args, **kwargs):
                # A payment on another of the owner's subscriptions commits after the Stripe event read the team and
                # before it ends the team.
                self.pay(owner, self.now + self.days(31), reference="sub_newer")
                return end_team(*args, **kwargs)

            return renew_then_end

        charge = self.stripe.latest_charge(refunded_subscription)
        self.stripe.refund(charge.id)
        with patch.object(
            stripe_billing, "end_team_now", side_effect=renewed_first(refunded, stripe_billing.end_team_now)
        ):
            self.stripe_event("charge.refunded", {"id": charge.id, "customer": charge.customer})
        self.stripe.reach_next_phase(down_subscription)
        with patch.object(
            stripe_billing,
            "end_team_switched_down",
            side_effect=renewed_first(down, stripe_billing.end_team_switched_down),
        ):
            self.stripe_event(
                "customer.subscription.updated", self.stripe.subscription_event(down_subscription)
            )

        for owner in (refunded, down):
            team = self.owned_team(owner)
            self.assertEqual((team.status, team.billing_reference), (Team.STATUS_ACTIVE, "sub_newer"))
            self.assertEqual(self.plan_of(owner), "pro")

    def test_a_switch_down_whose_first_charge_fails_starts_the_lower_plan_only_once_stripe_collects_it(self):
        owner, subscription = self.team_owner("teamowner", period_end=self.now - datetime.timedelta(hours=1))
        member = self.reader("member")
        self.join(member, self.join_link_token(self.owned_team(owner), owner))
        self.profile_post(owner, "switch_stripe_subscription", plan="premium")

        # The month paid for ends and the subscription moves to Premium, whose first charge fails.
        self.stripe.reach_next_phase(subscription, invoice_status="open")
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))

        team = self.owned_team(owner)
        self.assertEqual((team.status, team.pending_plan), (Team.STATUS_INACTIVE, "premium"))
        # The owner, with no plan of their own, has the usual expiry window, not a Premium nobody paid for.
        self.assertEqual((self.plan_of(owner), self.plan_of(member)), ("pro", "free"))
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        self.assertEqual(self.plan_of(owner), "pro")

        # Stripe collects it on a later try.
        self.stripe.pay_latest_invoice(subscription)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))

        self.assertEqual(self.plan_of(owner), "premium")
        self.assertIsNone(self.owned_team(owner).pending_plan)

    def test_an_owner_gets_back_a_plan_of_their_own_only_until_it_ends(self):
        own_end = self.now + self.days(3)
        archive_owner = self.reader("archiveowner", "archive", premium_expire=own_end)
        lapsed = self.reader("lapsed", "archive", premium_expire=own_end)
        credited = self.reader("credited")
        owners = (archive_owner, lapsed, credited)
        for owner in owners:
            self.stripe.known_customer(owner)
            subscription = self.stripe.subscribe(owner, Team.PLAN_TEAM)
            self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
            self.assertGreater(self.premium_expire(owner), own_end)
        # Ten days of Premium given while owning the team are a plan of their own.
        Profile.objects.get(user=credited).extend_premium_by_days(10)

        for owner in (archive_owner, credited):
            self.profile_post(self.staff, "refund_premium", user_id=owner.pk)
        self.lapse(lapsed)

        for owner in (archive_owner, lapsed):
            self.assertEqual((self.plan_of(owner), self.premium_expire(owner)), ("archive", own_end))
        self.assertEqual(self.plan_of(credited), "premium")
        self.assertLess(self.premium_expire(credited), self.now + self.days(11))

    def test_a_subscription_switched_down_to_an_own_plan_is_that_plan_from_then_on(self):
        self.pin_clock(self.mid_month())
        owner, subscription = self.team_owner("teamowner", period_end=self.now - datetime.timedelta(hours=1))
        self.profile_post(owner, "switch_stripe_subscription", plan="archive")
        self.stripe.reach_next_phase(subscription)
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        self.assertEqual(self.plan_of(owner), "archive")
        self.assertFalse(subscription.cancel_at_period_end)

        # The owner changes that subscription's plan again, to Pro, and then buys Premium Team again, on a new
        # subscription from Stripe Checkout that brings the team back.
        self.profile_post(owner, "switch_stripe_subscription", plan="pro")
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        self.assertEqual(self.plan_of(owner), "pro")
        team_subscription = self.buy_team(owner, path="switch_stripe_subscription")

        team = self.owned_team(owner)
        self.assertEqual((team.status, team.billing_reference), (Team.STATUS_ACTIVE, team_subscription.id))
        # Pro ended at once, its unused part credited toward the team, so it isn't a plan of their own to go back to.
        self.assertEqual(subscription.status, "canceled")
        self.assertEqual(TeamProGrant.objects.get(user=owner).own_tier, TeamProGrant.TIER_FREE)

    def test_the_teammate_asked_to_take_a_team_over_may_buy_it_through_stripe(self):
        owner, _ = self.team_owner("teamowner")
        heir, team = self.heir_of(owner)
        teammate = self.reader("teammate")
        self.join(teammate, self.join_link_token(team, owner))
        comped_heir = self.reader("compedheir")
        self.join(comped_heir)
        self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=comped_heir.pk)

        def answer(user):
            checkout = self.team_checkout(user)
            refused = re.search(r"team_purchase=(\w+)", checkout)
            return refused.group(1) if refused else checkout

        self.assertEqual(answer(heir), "https://checkout.stripe.com/c/pay/cs_1")
        self.assertEqual(answer(teammate), "on_team")
        self.assertEqual(answer(comped_heir), "team_comped")
        # Once the request runs out, the teammate asked is on the team like anyone else.
        Team.objects.filter(pk=team.pk).update(transfer_requested_date=self.now - self.days(8))
        self.assertEqual(answer(heir), "on_team")

    def test_paying_through_stripe_takes_a_team_over_refunds_the_old_owners_base_and_bills_each_their_teammates(
        self,
    ):
        self.settle_hand_overs()
        year = self.common_year()
        base = self.stripe.amount(Team.PLAN_TEAM)
        self.pin_clock(utc_time(year, 10, 10, 12))
        owner = self.reader("teamowner")
        old_subscription = self.buy_team(owner)
        team = self.owned_team(owner)
        ana = self.joins("ana", team, utc_time(year, 10, 15))
        ben = self.joins("ben", team, utc_time(year, 10, 15))
        self.reads(ana, utc_time(year, 10, 20))
        # November's renewal charges its base and October's teammates: 17 of 31 days of $6 for Ana, $3.
        november = self.renews(old_subscription, utc_time(year, 11, 1))
        self.run_bills(utc_time(year, 11, 1, 0, 5))
        self.charge_draft(old_subscription, november, utc_time(year, 11, 1, 1))
        self.assertEqual(self.stripe.charged(owner)[-1], base + 300)
        self.reads(ana, utc_time(year, 11, 5))
        self.pin_clock(utc_time(year, 11, 15))
        heir, team = self.heir_of(owner)
        self.reads(heir, utc_time(year, 11, 16))
        mail.outbox = []

        # The heir pays on November 20 at midnight, when 11 of November's 30 days are left.
        self.pin_clock(utc_time(year, 11, 20))
        self.stripe.known_customer(heir)
        self.team_checkout(heir)
        subscription = self.stripe.complete_checkout(heir)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))

        team.refresh_from_db()
        self.assertEqual(
            (team.owner, team.billing_reference, team.paid_through),
            (heir, subscription.id, self.paid_through(subscription)),
        )
        # The old owner gets back 11 of 30 days of the base, and none of October's teammates it was charged with.
        old_charge = self.stripe.latest_charge(old_subscription)
        self.assertEqual(old_charge.amount_refunded, int(base * 11 / 30))
        self.assertTrue(old_subscription.cancel_at_period_end)
        self.assertFalse(subscription.cancel_at_period_end)
        [old_owner_email] = self.mail_to(owner)
        self.assertIn("$%.2f" % (old_charge.amount_refunded / 100), old_owner_email.body)
        self.assertEqual(self.staff_events(), [])
        # A few minutes on the old owner is charged for the teammates who read before the hand over, on an invoice of
        # its own: 19 days of 30 for Ana and 5 for the heir, $4.80, so $4.
        self.run_bills(utc_time(year, 11, 20, 0, 5))
        [old_invoice] = self.stripe.own_invoices(owner)
        [old_item] = self.stripe.items_on(old_invoice["id"])
        self.assertEqual(
            (old_item.amount, old_invoice["status"], old_invoice["default_payment_method"]),
            (400, "paid", self.stripe.card(owner)),
        )
        self.assertEqual(self.stripe.charged(owner)[-1], 400)

        # Stripe's notice of the old subscription winding down changes nothing on the team and tells no one.
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(old_subscription))
        team.refresh_from_db()
        self.assertEqual(
            (team.owner, team.billing_reference, team.paid_through),
            (heir, subscription.id, self.paid_through(subscription)),
        )
        self.assertEqual(self.plan_of(owner), "pro")
        self.assertEqual(self.staff_events(), [])

        # Ben reads only after the hand over, and the old owner, a teammate now, reads too: the new owner's first
        # draft carries them, 11 days of 30 each, $4.40, so $4, and the old subscription ends with nothing more to bill.
        self.reads(ben, utc_time(year, 11, 22))
        self.reads(owner, utc_time(year, 11, 23))
        december = self.renews(subscription, utc_time(year, 12, 1))
        old_subscription["status"] = "canceled"
        self.stripe_event("customer.subscription.deleted", self.stripe.subscription_event(old_subscription))
        self.run_bills(utc_time(year, 12, 1, 0, 5))
        [heir_item] = self.stripe.items_on(december)
        self.assertEqual(heir_item.amount, 400)
        heirs_span = TeamBillingMonth.objects.get(team=team, payer_id=heir.pk)
        self.assertEqual([share["username"] for share in heirs_span.shares], ["ben", "teamowner"])
        self.assertEqual(len(self.stripe.items), 3)

    def test_a_refund_stripe_refuses_waits_for_the_next_hour_and_the_team_keeps_its_new_owner(self):
        self.settle_hand_overs()
        owner, old_subscription = self.team_owner("teamowner", period_end=self.now + self.days(10))
        heir, team = self.heir_of(owner)
        mail.outbox = []

        self.stripe.known_customer(heir)
        subscription = self.stripe.subscribe(heir, Team.PLAN_TEAM)
        with patch.object(
            stripe.Refund, "create", side_effect=stripe.error.APIConnectionError("Stripe can't be reached")
        ):
            self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))

        # The team has its new owner and the old subscription won't renew, while the refund waits quietly.
        team.refresh_from_db()
        self.assertEqual((team.owner, team.billing_reference), (heir, subscription.id))
        self.assertTrue(old_subscription.cancel_at_period_end)
        self.assertEqual((self.staff_events(), self.mail_to(owner)), ([], []))

        # The next hour Stripe refunds it, and the old owner is emailed what came back.
        self.committed(TeamProGrants)

        old_charge = self.stripe.latest_charge(old_subscription)
        self.assertGreater(old_charge.amount_refunded, 0)
        [old_owner_email] = self.mail_to(owner)
        self.assertIn("$%.2f" % (old_charge.amount_refunded / 100), old_owner_email.body)
        self.assertEqual(self.staff_events(), [])


def paypal_time(moment):
    """apps/team/tests.py: a local time as PayPal writes times, in UTC to the second."""
    return moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_time(paypal_moment):
    return datetime.datetime.fromtimestamp(dateutil.parser.parse(paypal_moment).timestamp())


class FakePayPalBilling:
    """apps/team/tests.py: PayPal's records for every account in a test: subscriptions with their billing info and
    transactions, plans with their billing cycles, and what creating, approving, charging, suspending and refunding
    do there. A test that reaches PayPal's API anyway fails. PayPal also keeps plans NewsBlur no longer sells, which a
    test names by their plan ids in retired_plans."""

    MONTHLY_PLANS = ("pro", "team")
    AMOUNTS = {
        "premium": 36,
        "archive": 99,
        "archive_extra": 159,
        "pro": 29,
        "team": 79,
    }

    def __init__(self, test):
        self.subscriptions = {}
        self.transactions = {}
        self.created = []
        self.refunds = []
        self.clock = datetime.datetime.now()
        # tests.py: False while PayPal answers a read of a plan with a server error.
        self.plans_readable = True
        # tests.py: False while PayPal answers a refund with a server error.
        self.refunds_answered = True
        # tests.py: the plan each plan id PayPal has but NewsBlur no longer sells is for.
        self.retired_plans = {}
        test.patch(profile_models.paypalrestsdk, "Api", return_value=self)
        test.patch(
            paypalrestsdk.api.Api, "http_call", side_effect=AssertionError("a test reached PayPal's API")
        )

    def plan(self, subscription):
        plan_id = subscription["plan_id"]
        return Profile.paypal_plan_id_to_plan(plan_id) or self.retired_plans.get(plan_id)

    def subscribe(self, user, plan, created=None, start=None, status="ACTIVE", plan_id=None):
        """A subscription to plan the account approved through PayPal's button, made at created or else just after
        the last one. It bills from start, at once unless a switch scheduled it, and has no payment until charged.
        plan_id is the id of a plan NewsBlur no longer sells (retired_plans).
        """
        if not created:
            self.clock = created = max(datetime.datetime.now(), self.clock + datetime.timedelta(seconds=1))
        subscription = {
            "id": "I-%s%s" % (plan.upper().replace("_", ""), len(self.subscriptions) + 1),
            "status": status,
            "plan_id": plan_id or Profile.plan_to_paypal_plan_id(plan),
            "custom_id": str(user.pk),
            "create_time": paypal_time(created),
            "start_time": paypal_time(start or created),
            "billing_info": {
                "next_billing_time": paypal_time(start or created),
                "failed_payments_count": 0,
                "outstanding_balance": {"currency_code": "USD", "value": "0.0"},
            },
        }
        self.subscriptions[subscription["id"]] = subscription
        self.transactions[subscription["id"]] = []
        return subscription

    def known(self, user, subscription):
        """The account paid through PayPal before, so its history sync reads this subscription."""
        Profile.objects.filter(user=user).update(paypal_sub_id=subscription["id"])
        PaypalIds.objects.create(user=user, paypal_sub_id=subscription["id"])

    def approve(self, subscription):
        subscription["status"] = "ACTIVE"
        return subscription

    def period(self, subscription):
        if self.plan(subscription) in self.MONTHLY_PLANS:
            return relativedelta(months=1)
        return relativedelta(years=1)

    def charge(self, subscription, at=None):
        """PayPal collects the subscription's payment for the cycle starting at at, or now, and bills the next cycle
        a period later."""
        at = at or datetime.datetime.now()
        amount = "%.2f" % self.AMOUNTS[self.plan(subscription)]
        transaction = {
            "id": "TX%s" % (sum(len(transactions) for transactions in self.transactions.values()) + 1),
            "status": "COMPLETED",
            "time": paypal_time(at),
            "amount_with_breakdown": {"gross_amount": {"currency_code": "USD", "value": amount}},
        }
        # tests.py: PayPal lists a subscription's newest transaction first.
        self.transactions[subscription["id"]].insert(0, transaction)
        subscription["status"] = "ACTIVE"
        subscription["billing_info"].update(
            last_payment={"time": paypal_time(at), "amount": {"currency_code": "USD", "value": amount}},
            next_billing_time=paypal_time(at + self.period(subscription)),
            failed_payments_count=0,
            outstanding_balance={"currency_code": "USD", "value": "0.0"},
        )
        return transaction

    def fail_renewal(self, subscription):
        """PayPal couldn't collect the next cycle's payment. It moves on to the cycle after and holds the amount as
        outstanding."""
        billing_info = subscription["billing_info"]
        next_billing = local_time(billing_info["next_billing_time"])
        billing_info["next_billing_time"] = paypal_time(next_billing + self.period(subscription))
        billing_info["failed_payments_count"] += 1
        billing_info["outstanding_balance"] = {
            "currency_code": "USD",
            "value": "%.2f" % self.AMOUNTS[self.plan(subscription)],
        }

    def take_back(self, subscription, status):
        """PayPal took the subscription's latest payment back, refunded in its dashboard or reversed after a
        dispute."""
        transaction = self.transactions[subscription["id"]][0]
        transaction["status"] = status
        return transaction

    def next_billing(self, subscription):
        return local_time(subscription["billing_info"]["next_billing_time"])

    def plan_record(self, plan_id):
        unit = "MONTH" if self.plan({"plan_id": plan_id}) in self.MONTHLY_PLANS else "YEAR"
        return {
            "id": plan_id,
            "billing_cycles": [
                {"tenure_type": "REGULAR", "frequency": {"interval_unit": unit, "interval_count": 1}}
            ],
        }

    def latest_payment(self, subscription):
        return self.transactions[subscription["id"]][0]

    def _transaction(self, transaction_id):
        return next(
            (subscription_id, transaction)
            for subscription_id, transactions in self.transactions.items()
            for transaction in transactions
            if transaction["id"] == transaction_id
        )

    def get(self, url):
        path = url.split("?")[0]
        parts = path.strip("/").split("/")
        if path.startswith("/v1/billing/subscriptions/") and path.endswith("/transactions"):
            return {"transactions": copy.deepcopy(self.transactions[parts[3]])}
        if path.startswith("/v1/billing/subscriptions/"):
            if parts[3] not in self.subscriptions:
                raise paypalrestsdk.ResourceNotFound(MagicMock())
            subscription = copy.deepcopy(self.subscriptions[parts[3]])
            if "fields=plan" in url:
                # tests.py: asked for, PayPal includes the subscription's plan with its billing cycles.
                subscription["plan"] = self.plan_record(subscription["plan_id"])
            return subscription
        if path.startswith("/v1/billing/plans/"):
            if not self.plans_readable:
                raise paypalrestsdk.exceptions.ServerError(MagicMock())
            return self.plan_record(parts[3])
        if path.startswith("/v1/payments/sale/"):
            subscription_id, transaction = self._transaction(parts[3])
            return {"id": transaction["id"], "billing_agreement_id": subscription_id}
        raise AssertionError("PayPal has no GET %s" % url)

    def post(self, url, data):
        path = url.split("?")[0]
        parts = path.strip("/").split("/")
        if path == "/v1/billing/subscriptions":
            user = User.objects.get(pk=data["custom_id"])
            start = local_time(data["start_time"]) if "start_time" in data else None
            subscription = self.subscribe(
                user, Profile.paypal_plan_id_to_plan(data["plan_id"]), start=start, status="APPROVAL_PENDING"
            )
            self.created.append((data, subscription))
            approve_url = (
                "https://www.paypal.com/webapps/billing/subscriptions?ba_token=BA-%s" % subscription["id"]
            )
            return {"id": subscription["id"], "links": [{"rel": "approve", "href": approve_url}]}
        if path.startswith("/v1/billing/subscriptions/") and path.endswith("/suspend"):
            self.subscriptions[parts[3]]["status"] = "SUSPENDED"
            return {}
        if path.startswith("/v2/payments/captures/") and path.endswith("/refund"):
            if not self.refunds_answered:
                raise paypalrestsdk.exceptions.ServerError(MagicMock())
            _, transaction = self._transaction(parts[3])
            gross = float(transaction["amount_with_breakdown"]["gross_amount"]["value"])
            refunded = float(data["amount"]["value"])
            transaction["status"] = "REFUNDED" if refunded >= gross else "PARTIALLY_REFUNDED"
            self.refunds.append((transaction["id"], data["amount"]["value"]))
            return {"id": "REFUND-%s" % transaction["id"], "status": "COMPLETED"}
        raise AssertionError("PayPal has no POST %s" % url)


class PayPalNoticesMixin:
    """apps/team/tests.py: PayPal's notices posted to the webhook (apps/profile/views.py paypal_webhooks)."""

    def paypal_event(self, event_type, resource):
        """apps/team/tests.py: a PayPal notification posted to the webhook, with what it queued for after its commit
        run in place."""
        response = self.committed(
            Client().post,
            reverse("paypal-webhooks"),
            json.encode({"event_type": event_type, "resource": resource}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

    def subscription_event(self, event_type, subscription):
        """BILLING.SUBSCRIPTION.* as PayPal sends it."""
        resource = {key: subscription[key] for key in ("id", "status", "plan_id", "custom_id")}
        self.paypal_event(event_type, resource)


@override_settings(**USAGE_PRICES)
class Test_PayPalOwnPlans(PayPalNoticesMixin, TeamProMixin, TestCase):
    """PayPal subscriptions to plans of an account's own: one that replaces another refunds what is left of the period
    the other bills, PayPal's refund notices reach the account the sale was for, and a plan bought by the owner of a
    team Stripe bills leaves the team's subscription alone."""

    def setUp(self):
        super().setUp()
        self.paypal = FakePayPalBilling(self)

    def own_subscriber(self, username, plan, paid_days_ago):
        """apps/team/tests.py: someone paying for plan through PayPal on their own, last paid paid_days_ago, and the
        subscription and that payment."""
        paid_at = self.now - self.days(paid_days_ago)
        user = self.reader(username, plan, premium_expire=paid_at + relativedelta(years=1))
        subscription = self.paypal.subscribe(user, plan, created=paid_at)
        payment = self.paypal.charge(subscription, at=paid_at)
        self.paypal.known(user, subscription)
        return user, subscription, payment

    def month_left(self, amount, paid_days_ago):
        """apps/team/tests.py: what is left of a month's payment made paid_days_ago, the month being the one after
        that payment."""
        paid_at = self.now - self.days(paid_days_ago)
        month = (paid_at + relativedelta(months=1) - paid_at).days
        return "%.2f" % (amount * (month - paid_days_ago) / month)

    def test_a_replaced_plan_is_refunded_over_the_period_known_for_its_payment_when_paypal_cant_say(self):
        """PayPal answers no read of a plan. A payment at a monthly or an annual price, recorded before payment rows
        kept their period, and one at an unlisted price whose row kept its year, are prorated over those periods. One
        at an unlisted price with no period recorded isn't refunded on a guess, and staff are told."""
        subscribers = [
            self.own_subscriber("monthly", "pro", paid_days_ago=20),
            self.own_subscriber("annual", "premium", paid_days_ago=100),
            self.own_subscriber("recorded", "archive", paid_days_ago=100),
            self.own_subscriber("unknown", "archive", paid_days_ago=100),
        ]
        for _, _, payment in subscribers[2:]:
            payment["amount_with_breakdown"]["gross_amount"]["value"] = "60.00"
        for user, _, _ in subscribers:
            Profile.objects.get(user=user).setup_premium_history()
        PaymentHistory.objects.filter(user__username__in=["monthly", "annual", "unknown"]).update(
            plan=None, period_end=None
        )
        self.paypal.plans_readable = False

        # Each moves to another plan of their own, which replaces the one they had.
        for user, subscription, _ in subscribers:
            replacement = self.paypal.subscribe(
                user, "archive" if self.paypal.plan(subscription) == "pro" else "pro"
            )
            self.paypal.charge(replacement)
            self.subscription_event("BILLING.SUBSCRIPTION.ACTIVATED", replacement)

        monthly, annual, recorded, _ = [payment["id"] for _, _, payment in subscribers]
        paid_at = self.now - self.days(100)
        year = (paid_at + relativedelta(years=1) - paid_at).days
        # A year's proration of the $29 month would refund $27.41.
        self.assertEqual(
            self.paypal.refunds,
            [
                (monthly, self.month_left(29, 20)),
                (annual, "26.14"),
                (recorded, "%.2f" % (60 * (year - 100) / year)),
            ],
        )
        self.assertEqual([subscription["status"] for _, subscription, _ in subscribers], ["SUSPENDED"] * 4)
        self.assertEqual(self.staff_events(), ["paypal_refund_not_made"])

    def test_staff_hear_of_a_refund_not_made_when_one_own_plan_replaces_another(self):
        """Someone on Archive at an unlisted price, with no period recorded for the payment, moves to Pro while
        PayPal answers no read of a plan. The old subscription stops, nothing is refunded on a guess, and staff get
        the payment to look at."""
        user, subscription, payment = self.own_subscriber("mover", "archive", paid_days_ago=100)
        payment["amount_with_breakdown"]["gross_amount"]["value"] = "60.00"
        Profile.objects.get(user=user).setup_premium_history()
        PaymentHistory.objects.filter(user=user).update(plan=None, period_end=None)
        self.paypal.plans_readable = False

        self.profile_post(user, "switch_paypal_subscription", plan="pro")
        _, pro_subscription = self.paypal.created[-1]
        self.paypal.approve(pro_subscription)
        self.paypal.charge(pro_subscription)
        self.subscription_event("BILLING.SUBSCRIPTION.ACTIVATED", pro_subscription)

        self.assertEqual(subscription["status"], "SUSPENDED")
        self.assertEqual(self.paypal.refunds, [])
        self.assertEqual(self.staff_events(), ["paypal_refund_not_made"])
        [notice] = EmailStaffNotification.delay.call_args_list
        self.assertIn(payment["id"], notice.kwargs["body"])

    def test_staff_hear_when_paypal_does_not_answer_the_refund_of_a_replaced_plan(self):
        user, subscription, _ = self.own_subscriber("mover", "archive", paid_days_ago=100)
        Profile.objects.get(user=user).setup_premium_history()
        self.paypal.refunds_answered = False

        self.profile_post(user, "switch_paypal_subscription", plan="pro")
        _, pro_subscription = self.paypal.created[-1]
        self.paypal.approve(pro_subscription)
        self.paypal.charge(pro_subscription)
        self.subscription_event("BILLING.SUBSCRIPTION.ACTIVATED", pro_subscription)

        # The notice was taken, the old plan stopped and the new one started. Staff check the refund at PayPal.
        self.assertEqual(subscription["status"], "SUSPENDED")
        self.assertEqual(self.plan_of(user), "pro")
        self.assertEqual(self.staff_events(), ["paypal_refund_not_made"])
        [notice] = EmailStaffNotification.delay.call_args_list
        self.assertIn(subscription["id"], notice.kwargs["body"])

    def test_an_ordinary_switch_refunds_the_old_plan_for_what_is_left_of_the_period_it_bills(self):
        pro, pro_subscription, pro_payment = self.own_subscriber("prouser", "pro", paid_days_ago=20)
        premium, premium_subscription, premium_payment = self.own_subscriber(
            "premiumuser", "premium", paid_days_ago=100
        )

        for user, subscription in ((pro, pro_subscription), (premium, premium_subscription)):
            archive = self.paypal.subscribe(user, "archive")
            self.paypal.charge(archive)
            self.subscription_event("BILLING.SUBSCRIPTION.ACTIVATED", archive)
            self.assertEqual(subscription["status"], "SUSPENDED")

        # Pro bills monthly, so 20 days in a year's proration would refund $27.41. Premium bills yearly.
        self.assertEqual(
            self.paypal.refunds,
            [(pro_payment["id"], self.month_left(29, 20)), (premium_payment["id"], "26.14")],
        )

    def test_a_refund_paypal_reports_reaches_the_account_whose_sale_it_was(self):
        user, subscription, payment = self.own_subscriber("refunded", "archive", paid_days_ago=10)

        # Refunded in PayPal's dashboard. The notice names only the sale.
        self.paypal.take_back(subscription, "REFUNDED")
        self.paypal_event("PAYMENT.SALE.REFUNDED", {"id": "REFUND-1", "sale_id": payment["id"]})

        self.assertEqual(
            list(PaymentHistory.objects.filter(user=user).values_list("payment_provider", "refunded")),
            [("paypal", True)],
        )

    def test_a_plan_bought_through_paypal_by_a_team_owner_leaves_the_teams_stripe_subscription_alone(self):
        fake_stripe = FakeStripeBilling(self)
        owner = self.reader("teamowner")
        fake_stripe.known_customer(owner)
        team_subscription = fake_stripe.subscribe(owner, Team.PLAN_TEAM)
        self.pay(owner, self.now + self.days(20), reference=team_subscription.id)

        pro = self.paypal.subscribe(owner, "pro")
        self.paypal.charge(pro)
        self.subscription_event("BILLING.SUBSCRIPTION.ACTIVATED", pro)

        team = self.owned_team(owner)
        self.assertEqual((team.status, team.billing_reference), (Team.STATUS_ACTIVE, team_subscription.id))
        self.assertFalse(team_subscription.cancel_at_period_end)
        self.assertEqual([charge.amount_refunded for charge in fake_stripe.charges], [0])
        # Pro, bought on their own, is theirs once the team ends.
        self.assertEqual(TeamProGrant.objects.get(user=owner).own_tier, TeamProGrant.TIER_PRO)

    def test_a_receipt_names_the_plan_and_the_period_the_provider_billed_for(self):
        fake_stripe = FakeStripeBilling(self)
        subscriber = self.reader("subscriber", "premium", premium_expire=self.now + self.days(265))
        fake_stripe.known_customer(subscriber)
        fake_stripe.subscribe(subscriber, "premium")
        # The Premium year was paid for 100 days ago. Premium Team is bought now, on a subscription of its own whose
        # first invoice charges the base for the part of a month left before the 1st.
        fake_stripe.charges[-1]["created"] = int((self.now - self.days(100)).timestamp())
        self.team_checkout(subscriber)
        subscription = fake_stripe.complete_checkout(subscriber)
        self.committed(Profile.objects.get(user=subscriber).setup_premium_history)
        paypal_pro, _, pro_payment = self.own_subscriber("paypalpro", "pro", paid_days_ago=20)
        Profile.objects.get(user=paypal_pro).setup_premium_history()

        def receipt(user):
            payment = PaymentHistory.objects.filter(user=user, payment_amount__gt=0).latest("payment_date")
            return self.client_for(user).get(reverse("profile-invoice", args=[payment.pk])).content.decode()

        def day(moment, format="F j, Y"):
            return dateformat.format(moment, format)

        # The base line runs from the purchase to the day before the 1st, in UTC, for the cents Stripe charged.
        first_month = receipt(subscriber)
        started = datetime.datetime.fromtimestamp(subscription.current_period_start, datetime.timezone.utc)
        last_day = datetime.datetime.fromtimestamp(subscription.current_period_end - 1, datetime.timezone.utc)
        self.assertIn("Premium Team base for %s" % day(started, "F Y"), first_month)
        self.assertIn("%s to %s" % (day(started, "F j"), day(last_day)), first_month)
        self.assertIn("$%.2f" % (fake_stripe.latest_charge(subscription).amount / 100), first_month)
        self.assertNotIn(day(self.now + relativedelta(years=1)), first_month)
        pro = receipt(paypal_pro)
        self.assertIn("NewsBlur Premium Pro Subscription", pro)
        self.assertIn(day(local_time(pro_payment["time"]) + relativedelta(months=1)), pro)

    def test_the_payments_list_shows_when_paypal_bills_next(self):
        user, subscription, _ = self.own_subscriber("prouser", "pro", paid_days_ago=20)
        Profile.objects.get(user=user).setup_premium_history()

        response = json.decode(self.client_for(user).get(reverse("profile-payment-history")).content)

        next_billing = dateutil.parser.parse(subscription["billing_info"]["next_billing_time"])
        self.assertEqual(response["next_invoice"]["payment_date"], str(next_billing.replace(tzinfo=None)))


@override_settings(**USAGE_PRICES)
class Test_TeamPlansSoldOnlyThroughStripe(PayPalNoticesMixin, TeamProMixin, TestCase):
    """Team plans are sold through Stripe on the web alone (apps/team/stripe_billing.py). PayPal sells none, to start a
    team or to take one over, and a team product bought in the App Store or on Google Play starts nothing and records
    no payment. A payment PayPal takes on a team plan it still has is recorded and gives the account no plan.
    """

    # apps/team/tests.py: the Premium Team plan PayPal still has, which NewsBlur no longer sells.
    RETIRED_PAYPAL_TEAM_PLAN = "P-8S7370738J488325JNMEUTOI"

    def setUp(self):
        super().setUp()
        self.paypal = FakePayPalBilling(self)
        self.app_store = FakeAppStore()
        self.patch(apple_notifications, "apple_verifier", side_effect=self.app_store.verifier)
        # apps/team/tests.py: Google is never asked about a product NewsBlur doesn't sell.
        self.patch(profile_views, "get_google_play_subscription", return_value=None)

    def paypal_subscriber(self, username):
        """apps/team/tests.py: someone paying for Premium through PayPal on their own, whom the upgrade dialog sends to
        PayPal for a new plan."""
        user = self.reader(username, "premium", premium_expire=self.now + self.days(200))
        subscription = self.paypal.subscribe(user, "premium")
        self.paypal.charge(subscription)
        self.paypal.known(user, subscription)
        return user

    def apple_notice(self, kind, transaction):
        """apps/team/tests.py: Apple's notification, with what it queued after its commit run in place. Returns the
        status Apple gets back."""
        body = self.app_store.notification(kind, transaction)
        return self.committed(
            self.client_for(None).post,
            reverse("profile-ios-subscription-status"),
            data=json.encode(body),
            content_type="application/json",
        ).status_code

    def play_notice(self, token, product):
        """apps/team/tests.py: Google's PURCHASED notification as Pub/Sub pushes it. Returns the status Pub/Sub gets
        back."""
        notification = {
            "version": "1.0",
            "packageName": "com.newsblur",
            "subscriptionNotification": {
                "version": "1.0",
                "notificationType": 4,
                "purchaseToken": token,
                "subscriptionId": product,
            },
        }
        body = {
            "message": {
                "data": base64.b64encode(json.encode(notification).encode()).decode(),
                "messageId": "1",
            }
        }
        return self.committed(
            self.client_for(None).post,
            reverse("google-play-rtdn"),
            data=json.encode(body),
            content_type="application/json",
        ).status_code

    def test_paypal_starts_no_team_and_takes_none_over(self):
        buyer = self.paypal_subscriber("buyer")
        heir = self.paypal_subscriber("heir")
        old_owner = self.reader("oldowner")
        team = self.pay(old_owner, self.now + self.days(20), reference="sub_oldowner").team
        self.join(heir, self.join_link_token(team, old_owner))
        self.post(old_owner, "transfer_ownership", team_id=team.pk, user_id=heir.pk)

        for user in (buyer, heir):
            for plan in (Team.PLAN_TEAM, Team.PLAN_TEAM_ENTERPRISE):
                with self.subTest(user=user.username, plan=plan):
                    response = self.profile_post(user, "switch_paypal_subscription", plan=plan)
                    self.assertEqual(response["Location"], reverse("index") + "?next=premium")

        self.assertEqual(self.paypal.created, [])
        self.assertIsNone(self.owned_team(buyer))
        self.assertEqual(Team.objects.get(pk=team.pk).owner, old_owner)

    def test_a_team_plan_bought_in_the_app_store_or_on_google_play_starts_nothing(self):
        buyer = self.reader("buyer")
        team_purchase = self.app_store.transaction(buyer, "newsblur_premium_team", "3000001")
        # A token the account posted before, which Google's notifications find it by.
        GooglePlayIds.objects.create(user=buyer, purchase_token="token-1", product_id="nb.premium.team.79")

        responses = [
            self.profile_post(
                buyer, "save_ios_receipt", signed_transaction=self.app_store.sign(team_purchase)
            ),
            self.profile_post(
                buyer,
                "save_android_receipt",
                product_id="nb.premium.team.79",
                order_id="GPA.1",
                purchase_token="token-1",
            ),
        ]
        notices = [
            self.apple_notice("SUBSCRIBED", team_purchase),
            self.play_notice("token-1", "nb.premium.team.79"),
        ]

        self.assertEqual(
            [json.decode(response.content)["reason"] for response in responses], ["unknown_product"] * 2
        )
        self.assertEqual(notices, [200, 200])
        self.assertIsNone(self.owned_team(buyer))
        self.assertEqual(self.plan_of(buyer), "free")
        self.assertFalse(PaymentHistory.objects.filter(user=buyer).exists())

    def test_a_payment_on_a_team_plan_paypal_still_has_is_recorded_and_gives_no_plan(self):
        buyer = self.reader("buyer")
        self.paypal.retired_plans[self.RETIRED_PAYPAL_TEAM_PLAN] = Team.PLAN_TEAM
        subscription = self.paypal.subscribe(buyer, Team.PLAN_TEAM, plan_id=self.RETIRED_PAYPAL_TEAM_PLAN)
        self.paypal.charge(subscription)

        self.subscription_event("BILLING.SUBSCRIPTION.ACTIVATED", subscription)

        # The payment names the team plan PayPal took it on, so it pays for a team the buyer doesn't own, and nothing
        # reads its amount as a plan of their own.
        self.assertIsNone(self.owned_team(buyer))
        self.assertEqual(self.plan_of(buyer), "free")
        self.assertEqual(
            list(
                PaymentHistory.objects.filter(user=buyer).values_list(
                    "payment_provider", "payment_amount", "plan"
                )
            ),
            [("paypal", 79, Team.PLAN_TEAM)],
        )


class Test_TeamStaffTools(TeamProMixin, TestCase):
    """apps/team/views.py: the team block of the staff User Admin dialog, and what staff change on a team there."""

    def setUp(self):
        super().setUp()
        self.staff = User.objects.create_user(username="staff", is_staff=True)

    def staff_post(self, action, user, **data):
        return self.post(self.staff, "staff/%s" % action, user_id=user.pk, **data)

    def staff_actor(self, team, action):
        return TeamActivity.objects.get(team=team, action=action).actor

    def test_only_staff_see_or_change_a_team(self):
        member = self.reader("member")
        self.join(member)
        outsider = self.reader("outsider")
        team_before = Team.objects.filter(pk=self.team.pk).values().get()
        requests = (
            ("staff/seat_limit", dict(user_id=self.owner.pk, seat_limit=20)),
            ("staff/plan", dict(user_id=self.owner.pk, plan=Team.PLAN_TEAM_ENTERPRISE)),
            ("staff/end_comp", dict(user_id=self.owner.pk)),
            ("staff/comp", dict(user_id=outsider.pk, plan=Team.PLAN_TEAM)),
        )

        for user in (self.owner, member, None):
            client = self.client_for(user)
            block = client.get("/team/staff", dict(user_id=self.owner.pk))
            self.assertNotIn(b"billing_provider", block.content)
            for path, data in requests:
                client.post("/team/%s" % path, data)

        self.assertEqual(Team.objects.filter(pk=self.team.pk).values().get(), team_before)
        self.assertIsNone(self.owned_team(outsider))
        self.assertEqual(self.plan_of(member), "pro")

    def test_staff_never_set_the_maximum_team_size_below_the_seats_in_use(self):
        for username in ("first", "second"):
            self.join(self.reader(username))

        for seat_limit, reason in (
            ("2", "seat_limit_below_seats"),
            ("0", "invalid_seat_limit"),
            ("-3", "invalid_seat_limit"),
            ("ten", "invalid_seat_limit"),
            ("2.5", "invalid_seat_limit"),
        ):
            self.assertEqual(
                self.staff_post("seat_limit", self.owner, seat_limit=seat_limit)["reason"], reason
            )
        self.assertEqual(Team.objects.get(pk=self.team.pk).seat_limit, Team.DEFAULT_SEAT_LIMIT)

        team = self.staff_post("seat_limit", self.owner, seat_limit="3")["team"]

        self.assertEqual((team["seat_limit"], team["seats_used"]), (3, 3))
        self.assertEqual(
            self.post(self.reader("late"), "accept_invite", token=self.token)["reason"], "seat_limit"
        )

    def test_staff_raising_the_maximum_team_size_lets_an_eleventh_teammate_join(self):
        for number in range(Team.DEFAULT_SEAT_LIMIT - 1):
            self.add_member(self.team, User.objects.create_user(username="seat%s" % number))
        eleventh = self.reader("eleventh")
        self.assertEqual(self.post(eleventh, "accept_invite", token=self.token)["reason"], "seat_limit")

        # The maximum team size has no ceiling.
        team = self.staff_post("seat_limit", self.owner, seat_limit="5000")["team"]

        self.assertEqual(team["seat_limit"], 5000)
        self.join(eleventh)
        self.assertEqual(self.plan_of(eleventh), "pro")
        self.assertEqual(self.staff_actor(self.team, "seat_limit_changed"), self.staff)

    def test_the_staff_dialog_is_told_the_largest_maximum_team_size_the_server_takes(self):
        largest = self.get(self.staff, "staff", user_id=self.owner.pk)["team"]["max_seat_limit"]

        too_large = self.staff_post("seat_limit", self.owner, seat_limit=str(largest + 1))
        team = self.staff_post("seat_limit", self.owner, seat_limit=str(largest))["team"]

        self.assertEqual(too_large["reason"], "invalid_seat_limit")
        self.assertEqual(team["seat_limit"], largest)

    def test_only_a_comped_teams_plan_is_chosen_by_staff(self):
        paying = self.reader("paying")
        self.pay(paying, self.now + self.days(20))

        team = self.staff_post("plan", self.owner, plan=Team.PLAN_TEAM_ENTERPRISE)["team"]
        refused = self.staff_post("plan", paying, plan=Team.PLAN_TEAM_ENTERPRISE)

        self.assertEqual(team["plan"], Team.PLAN_TEAM_ENTERPRISE)
        self.assertEqual(self.staff_actor(self.team, "plan_changed"), self.staff)
        self.assertEqual(refused["reason"], "plan_follows_payments")
        self.assertEqual(self.owned_team(paying).plan, Team.PLAN_TEAM)

    def test_comping_an_account_on_no_team_starts_a_team_its_owner_names(self):
        solo = self.reader("solo", feeds=2)
        block = self.get(self.staff, "staff", user_id=solo.pk)
        self.assertEqual((block["team"], block["can_comp"]), (None, True))

        response = self.staff_post("comp", solo, plan=Team.PLAN_TEAM_ENTERPRISE)

        team = self.owned_team(solo)
        self.assertEqual(
            (response["team"]["role"], response["team"]["comped"], response["can_comp"]),
            (TeamMember.ROLE_OWNER, True, False),
        )
        self.assertEqual((team.plan, team.name_confirmed_date), (Team.PLAN_TEAM_ENTERPRISE, None))
        self.assertEqual((self.plan_of(solo), self.muted_sites(solo)), ("pro", 0))
        self.assertEqual(self.staff_actor(team, "comp_started"), self.staff)

    def test_a_team_a_provider_bills_is_comped_only_once_its_paid_period_has_lapsed(self):
        owner = self.reader("teamowner")
        team = self.pay(owner, self.now + self.days(20)).team
        member = self.reader("member", feeds=2)
        self.join(member, self.join_link_token(team, owner))

        self.assertFalse(self.get(self.staff, "staff", user_id=owner.pk)["can_comp"])
        self.assertEqual(self.staff_post("comp", owner, plan=Team.PLAN_TEAM)["reason"], "team_billed")
        self.assertEqual(self.staff_post("comp", member, plan=Team.PLAN_TEAM)["reason"], "comp_not_owner")
        self.assertEqual(self.owned_team(owner).billing_provider, Team.PROVIDER_STRIPE)

        self.lapse(owner)
        self.assertEqual(self.plan_of(member), "free")
        response = self.staff_post("comp", owner, plan=Team.PLAN_TEAM_ENTERPRISE)

        self.assertEqual((response["team"]["status"], response["team"]["comped"]), (Team.STATUS_ACTIVE, True))
        self.assertEqual((self.plan_of(member), self.muted_sites(member)), ("pro", 0))
        # The subscription that paid for it before is charged again, and a comp ignores it. No date ends it either.
        self.assertEqual(self.pay(owner, self.now + self.days(31)).reason, "comped")
        self.committed(TeamProGrants)
        PremiumExpire()
        team = self.owned_team(owner)
        self.assertEqual(
            (team.status, team.plan, team.billing_provider, team.paid_through),
            (Team.STATUS_ACTIVE, Team.PLAN_TEAM_ENTERPRISE, Team.PROVIDER_COMP, None),
        )
        self.assertEqual((self.plan_of(owner), self.plan_of(member)), ("pro", "pro"))
        self.assertIn("team_comp_paid", self.staff_events())

    def test_ending_a_comp_ends_the_team_now_and_its_owner_expires_from_now(self):
        # One owner's own plan ended long ago, and the other never had one.
        expired_long_ago = self.reader("expiredlongago", premium_expire=self.now - self.days(400), feeds=2)
        never_paid = self.reader("neverpaid", feeds=2)
        owners = (expired_long_ago, never_paid)
        for owner in owners:
            self.staff_post("comp", owner, plan=Team.PLAN_TEAM)
        team = self.owned_team(expired_long_ago)
        member = self.reader("member", feeds=2)
        self.join(member, self.join_link_token(team, expired_long_ago))
        mail.outbox = []
        started = datetime.datetime.now()

        response = self.staff_post("end_comp", expired_long_ago)
        self.staff_post("end_comp", never_paid)

        self.assertEqual(
            (response["team"]["status"], response["team"]["comped"]), (Team.STATUS_INACTIVE, False)
        )
        self.assertEqual((self.plan_of(member), self.muted_sites(member)), ("free", 2))
        self.assertEqual(len(self.mail_to(member)), 1)
        self.assertEqual(self.staff_actor(team, "comp_ended"), self.staff)
        for owner in owners:
            self.assertGreaterEqual(self.premium_expire(owner), started)
        # The owners keep Premium Pro through the usual window, and lose it once it has passed.
        PremiumExpire()
        self.assertEqual(
            [(self.plan_of(owner), self.muted_sites(owner)) for owner in owners], [("pro", 0)] * 2
        )
        Profile.objects.filter(user__in=owners).update(premium_expire=self.now - self.days(31))
        PremiumExpire()
        self.assertEqual([self.plan_of(owner) for owner in owners], ["free", "free"])

        self.assertEqual(self.staff_post("end_comp", expired_long_ago)["reason"], "not_comped")


class Test_TeamMaximumSize(TeamProMixin, TestCase):
    """apps/team/models.py Team.seat_limit: the team's maximum size, owner included, which its owner sets, which every
    join and email invite is held to, and which caps what a month can cost."""

    def set_size(self, user, seat_limit, team=None):
        return self.post(user, "seat_limit", team_id=(team or self.team).pk, seat_limit=seat_limit)

    def invite(self, user, *emails):
        return self.post(user, "invite", team_id=self.team.pk, emails=", ".join(emails))

    def test_any_active_teammate_sets_the_maximum_size_with_no_ceiling_and_never_below_the_seats_held(self):
        other, member, outsider = self.reader("other"), self.reader("member"), self.reader("outsider")
        for user in (other, member):
            self.join(user)

        self.assertEqual(self.set_size(outsider, "20")["reason"], "not_found")
        for user in (self.owner, member):
            self.assertTrue(self.get(user, "")["team"]["can_change_seat_limit"])
            for seat_limit, reason in (("2", "seat_limit_below_seats"), ("0", "invalid_seat_limit")):
                self.assertEqual(self.set_size(user, seat_limit)["reason"], reason)
        self.assertEqual(Team.objects.get(pk=self.team.pk).seat_limit, Team.DEFAULT_SEAT_LIMIT)

        team = self.set_size(member, "3")["team"]

        self.assertEqual(
            (team["seat_limit"], team["seats_used"], team["can_change_seat_limit"]), (3, 3, True)
        )
        self.assertEqual(
            self.post(self.reader("late"), "accept_invite", token=self.token)["reason"], "seat_limit"
        )
        self.assertEqual(self.set_size(self.owner, "2500")["team"]["seat_limit"], 2500)
        changes = TeamActivity.objects.filter(team=self.team, action="seat_limit_changed").order_by("pk")
        self.assertEqual(
            [(change.actor, change.details["seat_limit"]) for change in changes],
            [(member, 3), (self.owner, 2500)],
        )

        self.assertEqual(self.post(other, "leave", team_id=self.team.pk)["code"], 1)
        self.assertEqual(self.set_size(other, "20")["reason"], "not_found")

    def test_an_email_invite_past_the_maximum_size_is_refused_counting_the_invites_still_waiting(self):
        self.join(self.reader("member"))
        self.set_size(self.owner, "4")
        self.assertEqual(self.invite(self.owner, "waiting@example.com")["code"], 1)
        mail.outbox = []

        # Two people hold seats and one invite waits, so the team has room for one more.
        refused = self.invite(self.owner, "first@example.com", "second@example.com")

        self.assertEqual((refused["reason"], refused["places_left"]), ("team_full", 1))
        self.assertIn("1", refused["message"])
        self.assertEqual(mail.outbox, [])
        # Sending a waiting invite again takes no more room, and one new invite fills the team.
        self.assertEqual(self.invite(self.owner, "waiting@example.com")["code"], 1)
        self.assertEqual(self.invite(self.owner, "first@example.com")["code"], 1)
        refused = self.invite(self.owner, "second@example.com")
        self.assertEqual((refused["reason"], refused["places_left"]), ("team_full", 0))
        self.assertEqual(self.invite(self.owner, "first@example.com")["code"], 1)
        self.assertEqual(
            sorted(self.team.pending_invites().values_list("email", flat=True)),
            ["first@example.com", "waiting@example.com"],
        )
        # A join link is made whatever the team's size, and joining through it is what the maximum refuses.
        self.assertEqual(self.post(self.owner, "join_link", team_id=self.team.pk)["code"], 1)

    def test_the_most_a_month_can_cost_is_the_base_and_the_teammate_rate_for_every_other_place(self):
        owner = self.reader("teamowner")
        team = self.pay(owner, self.now + self.days(31), plan=Team.PLAN_TEAM_ENTERPRISE).team
        self.set_size(owner, "25", team)

        billing = self.get(owner, "")["team"]["billing"]

        # Enterprise's $79 base, and $9 for each of the 24 places besides the owner's.
        self.assertEqual(billing["most_a_month_cents"], 7900 + 24 * 900)
        self.assertEqual(self.get(self.owner, "")["team"]["billing"]["most_a_month_cents"], 0)


@override_settings(**USAGE_PRICES)
class Test_TeamBillingSpans(TeamStripeMixin, TestCase):
    """apps/team/billing.py record_team_payment: the span of each calendar month in UTC that a team's subscription paid
    the base for (TeamBillingMonth), which the month's teammates are billed against."""

    def spans(self, team):
        """apps/team/tests.py: each span of the team's billing, earliest first, as its start and end in Unix times, who
        pays it and the plan."""
        return [
            (
                int(months.as_unix(span.span_start)),
                int(months.as_unix(span.span_end)),
                span.payer_id,
                span.plan,
            )
            for span in TeamBillingMonth.objects.filter(team=team).order_by("span_start")
        ]

    def test_a_team_bought_on_the_31st_pays_from_its_purchase_to_the_1st_and_each_renewal_for_its_own_month_once(
        self,
    ):
        year = self.common_year()
        # The server's clock and the buyer's own are 14 hours ahead of UTC, where January 31 at 23:00 is February 1.
        with self.settings(TIME_ZONE="Pacific/Kiritimati"):
            self.pin_clock(utc_time(year, 1, 31, 23))
            buyer = self.reader("buyer")
            subscription = self.buy_team(buyer)

            team = self.owned_team(buyer)
            first = (utc_time(year, 1, 31, 23), utc_time(year, 2, 1), buyer.pk, Team.PLAN_TEAM)
            self.assertEqual(self.spans(team), [first])
            self.assertEqual(months.as_unix(team.billed_since), utc_time(year, 1, 31, 23))

            self.stripe.renew(subscription, invoice_status="paid")
            february = (utc_time(year, 2, 1), utc_time(year, 3, 1), buyer.pk, Team.PLAN_TEAM)
            # Stripe's notice of the renewal arrives a minute before the 1st by NewsBlur's clock, again ten days into
            # February, and once more in March, and each finds the one span it paid for.
            for noticed_at in (utc_time(year, 1, 31, 23, 59), utc_time(year, 2, 11), utc_time(year, 3, 10)):
                self.pin_clock(noticed_at)
                self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
                self.assertEqual(self.spans(team), [first, february])
            self.assertEqual(months.as_unix(self.owned_team(buyer).billed_since), utc_time(year, 1, 31, 23))

    def test_a_team_bought_again_mid_month_after_a_lapse_pays_from_the_purchase(self):
        year = self.common_year()
        self.pin_clock(utc_time(year, 3, 5, 12))
        buyer = self.reader("buyer")
        first_subscription = self.buy_team(buyer)
        # Its April renewal is never paid, the subscription ends, and the team lapses.
        stripe.Subscription.cancel(first_subscription.id)
        self.lapse(buyer)
        self.assertEqual(self.owned_team(buyer).status, Team.STATUS_INACTIVE)

        self.pin_clock(utc_time(year, 5, 15, 12))
        self.buy_team(buyer)

        team = self.owned_team(buyer)
        self.assertEqual(team.status, Team.STATUS_ACTIVE)
        self.assertEqual(
            self.spans(team),
            [
                (utc_time(year, 3, 5, 12), utc_time(year, 4, 1), buyer.pk, Team.PLAN_TEAM),
                (utc_time(year, 5, 15, 12), utc_time(year, 6, 1), buyer.pk, Team.PLAN_TEAM),
            ],
        )

    def test_a_hand_over_ends_the_old_owners_span_where_the_new_owners_subscription_begins(self):
        year = self.common_year()
        self.pin_clock(utc_time(year, 4, 3, 12))
        owner = self.reader("teamowner")
        self.buy_team(owner)
        heir, team = self.heir_of(owner)

        self.pin_clock(utc_time(year, 4, 20))
        self.buy_team(heir)

        self.assertEqual(self.owned_team(heir).pk, team.pk)
        self.assertEqual(
            self.spans(team),
            [
                (utc_time(year, 4, 3, 12), utc_time(year, 4, 20), owner.pk, Team.PLAN_TEAM),
                (utc_time(year, 4, 20), utc_time(year, 5, 1), heir.pk, Team.PLAN_TEAM),
            ],
        )

    def test_a_hand_over_at_the_turn_of_a_month_leaves_the_new_month_to_the_new_owners_subscription(self):
        year = self.common_year()
        self.pin_clock(utc_time(year, 8, 10))
        owner = self.reader("teamowner")
        old_subscription = self.buy_team(owner)
        heir, team = self.heir_of(owner)
        # The new owner pays an hour before September, and the old owner's renewal for September is recorded before
        # Stripe's notice of that payment arrives.
        self.pin_clock(utc_time(year, 8, 31, 23))
        self.stripe.known_customer(heir)
        self.team_checkout(heir)
        new_subscription = self.stripe.complete_checkout(heir)
        self.pin_clock(utc_time(year, 9, 1, 0, 5))
        self.stripe.renew(old_subscription, invoice_status="paid")
        self.stripe_event("invoice.paid", self.stripe.invoice_event(old_subscription))
        self.assertEqual(len(self.spans(team)), 2)

        self.pin_clock(utc_time(year, 9, 1, 0, 10))
        self.stripe_event("invoice.paid", self.stripe.invoice_event(new_subscription))
        self.stripe.renew(new_subscription, invoice_status="paid")
        self.stripe_event("invoice.paid", self.stripe.invoice_event(new_subscription))

        self.assertEqual(self.owned_team(heir).pk, team.pk)
        self.assertEqual(
            self.spans(team),
            [
                (utc_time(year, 8, 10), utc_time(year, 8, 31, 23), owner.pk, Team.PLAN_TEAM),
                (utc_time(year, 8, 31, 23), utc_time(year, 9, 1), heir.pk, Team.PLAN_TEAM),
                (utc_time(year, 9, 1), utc_time(year, 10, 1), heir.pk, Team.PLAN_TEAM),
            ],
        )

    def test_a_switch_between_the_team_plans_moves_its_span_to_the_plan_the_team_is_on_now(self):
        year = self.common_year()
        self.pin_clock(utc_time(year, 6, 10))
        owner = self.reader("teamowner")
        subscription = self.buy_team(owner)
        team = self.owned_team(owner)

        self.pin_clock(utc_time(year, 6, 20))
        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)

        june = (utc_time(year, 6, 10), utc_time(year, 7, 1), owner.pk, Team.PLAN_TEAM_ENTERPRISE)
        self.assertEqual(self.spans(team), [june])
        # The purchase's own payment, older than the switch, arriving again late leaves the span on Enterprise.
        purchase = months.as_datetime(utc_time(year, 6, 10))
        self.committed(
            record_team_payment,
            owner,
            Team.PLAN_TEAM,
            Team.PROVIDER_STRIPE,
            months.as_datetime(utc_time(year, 7, 1)),
            subscription.id,
            purchase,
            paid_from=purchase,
        )
        self.assertEqual(self.spans(team), [june])


class Test_TeamSeatStints(TeamProMixin, TestCase):
    """apps/team/models.py TeamSeatStint: the times each person held a seat on the team while it was active."""

    def stints(self, user):
        """apps/team/tests.py: each of the person's stints on the team, earliest first, as Unix times, the end None
        while it is open."""
        return [
            (
                int(months.as_unix(stint.start_date)),
                int(months.as_unix(stint.end_date)) if stint.end_date else None,
            )
            for stint in TeamSeatStint.objects.filter(team=self.team, user_id=user.pk).order_by("start_date")
        ]

    def test_a_stint_runs_from_joining_to_leaving_and_a_lapse_ends_every_one_until_the_team_comes_back(self):
        start = utc_time(self.common_year(), 3, 10)

        def hours(count):
            return start + count * 3600

        member, removed, left_while_off = (
            self.reader("member"),
            self.reader("removed"),
            self.reader("leftoff"),
        )
        self.pin_clock(hours(1))
        self.join(member)
        self.pin_clock(hours(2))
        self.leave(member)
        self.pin_clock(hours(3))
        self.join(member)
        self.pin_clock(hours(4))
        self.join(removed)
        self.join(left_while_off)
        self.pin_clock(hours(5))
        self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=removed.pk)
        self.pin_clock(hours(6))
        self.committed(deactivate_team, self.team)
        self.pin_clock(hours(7))
        self.leave(left_while_off)
        self.pin_clock(hours(8))
        self.committed(activate_team, self.team)

        self.assertEqual(self.stints(member), [(hours(1), hours(2)), (hours(3), hours(6)), (hours(8), None)])
        self.assertEqual(self.stints(removed), [(hours(4), hours(5))])
        self.assertEqual(self.stints(left_while_off), [(hours(4), hours(6))])
        # The owner's first stint began when staff started the team.
        self.assertEqual([stint[1] for stint in self.stints(self.owner)], [hours(6), None])
        self.assertEqual(self.stints(self.owner)[1][0], hours(8))
        # A comp has no subscription paying for a span.
        self.assertFalse(TeamBillingMonth.objects.filter(team=self.team).exists())
        self.assertIsNone(Team.objects.get(pk=self.team.pk).billed_since)
