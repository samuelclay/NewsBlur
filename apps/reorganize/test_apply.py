"""Tests for apps/reorganize/apply.py, which applies a stored proposal to an account and undoes it."""

import datetime
import json
import re
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.db import DatabaseError, connection, transaction
from django.db.models.query import QuerySet
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from kombu.exceptions import OperationalError
from mongoengine.queryset import QuerySet as MongoQuerySet
from pymongo.collection import Collection
from pymongo.errors import AutoReconnect

from apps.analyzer.models import MClassifierTitle
from apps.briefing.models import MBriefingPreferences
from apps.profile.models import MSentEmail, Profile
from apps.reader.models import (
    MFolderAutoMarkRead,
    MFolderIcon,
    UserSubscription,
    UserSubscriptionFolders,
)
from apps.reader.subscription_batch import add_feed_ids
from apps.reorganize import apply, state
from apps.reorganize.apply import apply_proposal, undo_proposal
from apps.reorganize.models import MReorganizeLocks, MReorganizeProposal
from apps.reorganize.plan import FolderTree, PlanError
from apps.rss_feeds.models import DuplicateFeed, Feed
from apps.social.models import MActivity

# Keys a proposal made on the tree setUp() stores uses for its existing folders.
TECH, BLOGS, PEOPLE, OLD = "e0", "e1", "e2", "e3"

# The first id of the sites whose subscribers a test counts (counted_site).
COUNTED_FEED_ID = 2_000_400_000


def move(move_id, feed_id, source, destination):
    return {"id": move_id, "feed_id": feed_id, "from": source, "to": destination, "reason": "fits better"}


def op(op_id, op_type, folder, **fields):
    return {"id": op_id, "type": op_type, "folder": folder, "reason": "tidier", **fields}


def dead_site(dead_id, feed_id, suggest):
    return {"id": dead_id, "feed_id": feed_id, "reason": "no stories in a year", "suggest": suggest}


def add(add_id, feed_id, destination):
    return {"id": add_id, "feed_id": feed_id, "to": destination, "reason": "fits the folder"}


def icon_entry(icon_id, folder, name="newspaper", color="#1e88e5", icon_set="lucide"):
    return {"id": icon_id, "folder": folder, "set": icon_set, "icon": name, "color": color}


class Test_ApplyProposal(TestCase):
    def setUp(self):
        self.user = self.make_user("reorganizer")
        self.home = self.subscribe(self.user, "home")
        self.gadgets = self.subscribe(self.user, "gadgets")
        self.phones = self.subscribe(self.user, "phones")
        self.essays = self.subscribe(self.user, "essays")
        self.diary = self.subscribe(self.user, "diary")
        self.silent = self.subscribe(self.user, "silent")
        self.set_tree(
            self.user,
            [
                self.home,
                {"Tech": [self.gadgets, self.phones]},
                {"Blogs": [self.essays, {"People": [self.diary]}]},
                {"Old": [self.silent]},
            ],
        )

    def make_user(self, username, archive=True, pro=False):
        user = User.objects.create_user(username=username, email=username + "@example.com", password="test")
        for model, field in (
            (MReorganizeProposal, "user_id"),
            (MReorganizeLocks, "user_id"),
            (MFolderIcon, "user_id"),
            (MFolderAutoMarkRead, "user_id"),
            (MBriefingPreferences, "user_id"),
            (MClassifierTitle, "user_id"),
            (MActivity, "user_id"),
            (MSentEmail, "receiver_user_id"),
        ):
            model.objects(**{field: user.pk}).delete()
            self.addCleanup(model.objects(**{field: user.pk}).delete)
        return self.set_plan(user, archive=archive, pro=pro)

    def set_plan(self, user, archive, pro):
        """The user, fetched again, on Premium with the given Archive and Pro flags."""
        Profile.objects.filter(user=user).update(is_premium=True, is_archive=archive, is_pro=pro)
        return User.objects.get(pk=user.pk)

    def subscribe(self, user, name):
        feed = Feed.objects.create(
            feed_address="https://%s.example.com/rss" % name,
            feed_link="https://%s.example.com" % name,
            feed_title=name.title(),
        )
        UserSubscription.objects.create(user=user, feed=feed, active=True)
        return feed.pk

    def set_tree(self, user, folders):
        UserSubscriptionFolders.objects.update_or_create(user=user, defaults={"folders": json.dumps(folders)})

    def tree(self, user):
        return json.loads(UserSubscriptionFolders.objects.get(user=user).folders)

    def propose(
        self,
        user,
        ops=(),
        moves=(),
        dead=(),
        new_folders=None,
        decisions=None,
        status="ready",
        adds=(),
        icons=(),
    ):
        """A stored proposal made on the user's tree as it is now."""
        paths = FolderTree.from_list(self.tree(user)).folder_keys()
        folders = {key: {"path": path} for key, path in paths.items()}
        folders.update(new_folders or {})
        return MReorganizeProposal.objects.create(
            user_id=user.pk,
            request_id="request-%s" % user.pk,
            status=status,
            level="reorganize",
            locks=MReorganizeLocks.for_user(user.pk),
            proposal={
                "folders": folders,
                "ops": list(ops),
                "moves": list(moves),
                "dead": list(dead),
                "adds": list(adds),
                "icons": list(icons),
            },
            decisions=decisions or {},
        )

    def suggested_site(self, name, subscribers=5):
        """A site nobody here follows yet, of the kind a proposal suggests."""
        feed = Feed.objects.create(
            feed_address="https://%s.example.com/rss" % name,
            feed_link="https://%s.example.com" % name,
            feed_title=name.title(),
            num_subscribers=subscribers,
            fetched_once=True,
        )
        return feed.pk

    def counted_site(self, name, stored):
        """A site outside the public catalogue whose stored subscriber count is `stored`. Counting its
        subscribers keeps them in the Redis the dev server shares, so it takes an id far above any
        local feed's and apart from the ids other test modules use."""
        feed_id = getattr(self, "next_counted_id", COUNTED_FEED_ID)
        self.next_counted_id = feed_id + 1
        feed_redis = redis.Redis(connection_pool=settings.REDIS_FEED_SUB_POOL)
        self.addCleanup(
            feed_redis.delete, *["%s:%s" % (prefix, feed_id) for prefix in ("s", "sp", "sarchive", "spro")]
        )
        Feed.objects.create(
            pk=feed_id,
            feed_address="https://%s.example.com/rss" % name,
            feed_link="https://%s.example.com" % name,
            feed_title=name.title(),
            num_subscribers=stored,
            fetched_once=True,
        )
        return feed_id

    def committed(self, action):
        """Run `action`, then the commit callbacks it registered, in order, as Django runs them once
        a transaction commits. Returns the stand-in for Redis's publish, which the reload of the
        user's other clients calls."""
        return self.run_callbacks(self.callbacks_of(action))

    def callbacks_of(self, action):
        """Run `action` and return the commit callbacks it registered. Django 3.1 has no
        captureOnCommitCallbacks, and a TestCase never commits, so they wait in
        connection.run_on_commit as (savepoint ids, function)."""
        start = len(connection.run_on_commit)
        action()
        callbacks = [callback for _, callback, *_ in connection.run_on_commit[start:]]
        del connection.run_on_commit[start:]
        return callbacks

    def run_callbacks(self, callbacks):
        """Run `callbacks` in order, as Django runs them once a transaction commits, and return the
        stand-in for Redis's publish."""
        with patch.object(redis.Redis, "publish") as publish:
            for callback in callbacks:
                callback()
        return publish

    def committing(self):
        """Run the commit callbacks apply_proposal() or undo_proposal() registers as its outermost
        atomic block exits, before it goes on to move the proposal along, which is when Django runs
        them once that block commits. A TestCase never commits, so otherwise they wait until
        callbacks_of() collects them, once the function has returned."""
        depth = []

        @contextmanager
        def atomic(*args, **kwargs):
            outermost = not depth
            depth.append(True)
            start = len(connection.run_on_commit)
            try:
                with transaction.atomic(*args, **kwargs):
                    yield
            finally:
                depth.pop()
            if outermost:
                callbacks = [callback for _, callback, *_ in connection.run_on_commit[start:]]
                del connection.run_on_commit[start:]
                for callback in callbacks:
                    callback()

        return patch.object(
            apply, "transaction", SimpleNamespace(atomic=atomic, on_commit=transaction.on_commit)
        )

    def refusing_broker(self):
        return patch(
            "apps.reorganize.tasks.RecountSubscribers.apply_async",
            side_effect=OperationalError("broker down"),
        )

    def follows(self, feed_id):
        return self.follows_as(self.user, feed_id)

    def follows_as(self, user, feed_id):
        return UserSubscription.objects.filter(user=user, feed_id=feed_id).exists()

    def stored(self, proposal):
        return MReorganizeProposal.objects.get(id=proposal.id)

    def is_active(self, feed_id):
        return UserSubscription.objects.get(user=self.user, feed_id=feed_id).active

    def mute(self, feed_id):
        UserSubscription.objects.filter(user=self.user, feed_id=feed_id).update(active=False)

    def skips(self, response):
        return {item["id"]: item["reason"] for item in response["result"]["skipped"]}

    def folder_icons(self):
        """{folder title: (type, data, color, set)} for the user's folder icons."""
        return {
            document.folder_title: (
                document.icon_type,
                document.icon_data,
                document.icon_color,
                document.icon_set,
            )
            for document in MFolderIcon.objects(user_id=self.user.pk)
        }

    @contextmanager
    def subscription_writes_fail(self):
        """Make every bulk update, as muting makes, and every UserSubscription save, as unmuting
        makes, a statement Postgres refuses."""

        def rejected_statement(*args, **kwargs):
            # Postgres refuses every statement after this one until the transaction rolls back.
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")

        with patch.object(UserSubscription, "save", rejected_statement):
            with patch.object(QuerySet, "update", rejected_statement):
                yield

    def test_a_plan_error_saves_nothing(self):
        icon = MFolderIcon.objects.create(user_id=self.user.pk, folder_title="Tech", icon_type="emoji")
        before = self.tree(self.user)
        proposal = self.propose(self.user, ops=[op("op1", "rename", TECH, name="Gadgets")])

        with patch("apps.reorganize.apply.apply_plan", side_effect=PlanError("Feed set changed")):
            with self.assertRaises(PlanError):
                apply_proposal(self.user, proposal)

        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(MFolderIcon.objects.get(id=icon.id).folder_title, "Tech")
        stored = self.stored(proposal)
        self.assertEqual(stored.status, "ready")
        self.assertEqual(stored.undo, {})
        self.assertIsNone(stored.applied_date)

    def test_a_backup_email_that_cannot_be_sent_leaves_the_proposal_ready_to_apply(self):
        icon = MFolderIcon.objects.create(user_id=self.user.pk, folder_title="Tech", icon_type="emoji")
        before = self.tree(self.user)
        proposal = self.propose(self.user, ops=[op("op1", "rename", TECH, name="Gadgets")])

        unreachable = ConnectionError("mail provider unreachable")
        with patch.object(Profile, "send_opml_export_email", side_effect=unreachable):
            with self.assertRaises(ConnectionError):
                apply_proposal(self.user, proposal)

        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(MFolderIcon.objects.get(id=icon.id).folder_title, "Tech")
        stored = self.stored(proposal)
        self.assertEqual((stored.status, stored.undo, stored.applied_date), ("ready", {}, None))

        self.assertEqual(apply_proposal(self.user, stored)["code"], "applied")

        self.assertEqual(MFolderIcon.objects.get(id=icon.id).folder_title, "Gadgets")

    def test_a_decision_saved_after_the_proposal_was_loaded_is_honored(self):
        proposal = self.propose(
            self.user,
            dead=[dead_site("d1", self.silent, "mute")],
            decisions={"dead": {"d1": "unsubscribe"}},
        )
        # Another tab keeps the site after this request loaded the proposal.
        MReorganizeProposal.change_decisions(proposal.id, proposal.decisions, {"dead": {"d1": "keep"}})

        response = apply_proposal(self.user, proposal)

        self.assertEqual((response["result"]["unsubscribed"], response["result"]["muted"]), (0, 0))
        self.assertTrue(self.is_active(self.silent))

    def test_items_that_no_longer_fit_are_reported_and_the_rest_applies(self):
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", OLD, name="Archive")],
            moves=[move("m1", self.gadgets, TECH, BLOGS), move("m2", self.phones, TECH, BLOGS)],
        )
        # Since the proposal was made, the user moved Gadgets to the top level and renamed Old.
        self.set_tree(
            self.user,
            [
                self.home,
                self.gadgets,
                {"Tech": [self.phones]},
                {"Blogs": [self.essays, {"People": [self.diary]}]},
                {"Dormant": [self.silent]},
            ],
        )

        response = apply_proposal(self.user, proposal)

        self.assertEqual(response["code"], "applied")
        self.assertEqual(self.skips(response), {"m1": "feed_not_in_folder", "op1": "folder_changed"})
        self.assertEqual(self.stored(proposal).result["skipped"], response["result"]["skipped"])
        self.assertEqual(
            self.tree(self.user),
            [
                self.home,
                self.gadgets,
                {"Tech": []},
                {"Blogs": [self.essays, {"People": [self.diary]}, self.phones]},
                {"Dormant": [self.silent]},
            ],
        )

    def test_a_proposal_applies_once(self):
        before = self.tree(self.user)
        proposal = self.propose(self.user, moves=[move("m1", self.gadgets, TECH, BLOGS)])
        apply_proposal(self.user, proposal)
        applied = self.stored(proposal)
        # The user puts Gadgets back where it was, where the same move would apply again.
        self.set_tree(self.user, before)

        response = apply_proposal(self.user, proposal)

        self.assertEqual(response["code"], "already_applied")
        self.assertEqual(self.tree(self.user), before)
        stored = self.stored(proposal)
        self.assertEqual(stored.status, "applied")
        self.assertEqual(stored.undo, applied.undo)
        self.assertEqual(stored.applied_date, applied.applied_date)

        working = self.propose(self.user, moves=[move("m1", self.gadgets, TECH, BLOGS)], status="working")

        self.assertEqual(apply_proposal(self.user, working)["code"], "not_ready")
        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(self.stored(working).status, "working")

    def test_applying_needs_premium_archive_or_pro(self):
        before = self.tree(self.user)
        premium = self.set_plan(self.user, archive=False, pro=False)
        proposal = self.propose(premium, moves=[move("m1", self.gadgets, TECH, BLOGS)])

        response = apply_proposal(premium, proposal)

        self.assertEqual(response["code"], "archive_required")
        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(self.stored(proposal).status, "ready")
        self.assertEqual(mail.outbox, [])

        pro = self.set_plan(self.user, archive=False, pro=True)

        self.assertEqual(apply_proposal(pro, proposal)["code"], "applied")

    def test_another_users_proposal_cannot_be_applied_or_undone(self):
        other = self.make_user("bystander")
        self.set_tree(other, [{"Tech": [self.gadgets]}])
        theirs = self.propose(other, moves=[move("m1", self.gadgets, TECH, "root")])
        mine = self.tree(self.user)

        self.assertEqual(apply_proposal(self.user, theirs)["code"], "not_found")

        self.assertEqual(self.tree(self.user), mine)
        self.assertEqual(self.tree(other), [{"Tech": [self.gadgets]}])
        self.assertEqual(self.stored(theirs).status, "ready")

        self.assertEqual(apply_proposal(other, theirs)["code"], "applied")

        self.assertEqual(undo_proposal(self.user, theirs)["code"], "not_found")

        self.assertEqual(self.tree(self.user), mine)
        self.assertEqual(self.tree(other), [{"Tech": []}, self.gadgets])
        self.assertEqual(self.stored(theirs).status, "applied")

    def test_a_lock_added_after_the_proposal_was_made_is_honored(self):
        before = self.tree(self.user)
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", TECH, name="Gadgets")],
            moves=[move("m1", self.essays, BLOGS, TECH)],
        )
        MReorganizeLocks.save_locks(self.user.pk, keep=[["Tech"]], skip=[])

        response = apply_proposal(self.user, proposal)

        self.assertEqual(self.skips(response), {"op1": "locked", "m1": "locked"})
        self.assertEqual(self.tree(self.user), before)

    def test_muting_records_only_the_sites_it_muted_and_undo_unmutes_only_those(self):
        self.mute(self.phones)
        proposal = self.propose(
            self.user, dead=[dead_site("d1", self.gadgets, "mute"), dead_site("d2", self.phones, "mute")]
        )

        apply_proposal(self.user, proposal)

        self.assertFalse(self.is_active(self.gadgets))
        self.assertFalse(self.is_active(self.phones))
        self.assertEqual(self.stored(proposal).undo["muted_feed_ids"], [self.gadgets])

        # Since then the user muted another site themselves.
        self.mute(self.essays)

        self.assertEqual(undo_proposal(self.user, proposal)["code"], "undone")

        self.assertTrue(self.is_active(self.gadgets))
        self.assertFalse(self.is_active(self.phones))
        self.assertFalse(self.is_active(self.essays))

    def test_a_suggested_unsubscribe_removes_the_subscription_and_undo_leaves_it_removed(self):
        # The user made no choice, so the suggestion applies.
        proposal = self.propose(self.user, dead=[dead_site("d1", self.silent, "unsubscribe")])

        response = apply_proposal(self.user, proposal)

        self.assertEqual((response["result"]["unsubscribed"], response["result"]["muted"]), (1, 0))

        self.assertFalse(UserSubscription.objects.filter(user=self.user, feed_id=self.silent).exists())
        self.assertNotIn(self.silent, FolderTree.from_list(self.tree(self.user)).feed_ids())

        self.assertEqual(undo_proposal(self.user, proposal)["code"], "undone")

        self.assertFalse(UserSubscription.objects.filter(user=self.user, feed_id=self.silent).exists())
        self.assertEqual(
            self.tree(self.user),
            [
                self.home,
                {"Tech": [self.gadgets, self.phones]},
                {"Blogs": [self.essays, {"People": [self.diary]}]},
                {"Old": []},
            ],
        )

    def test_unsubscribing_a_merged_site_removes_the_subscription_it_merged_into(self):
        # Old still lists the id of a feed that has since merged into Silent's feed.
        retired = Feed.objects.create(feed_address="https://retired.example.com/rss", feed_title="Retired")
        DuplicateFeed.objects.create(
            duplicate_address=retired.feed_address, duplicate_feed_id=str(retired.pk), feed_id=self.silent
        )
        self.set_tree(self.user, [self.home, {"Old": [retired.pk]}])
        proposal = self.propose(
            self.user,
            dead=[dead_site("d1", retired.pk, "mute")],
            decisions={"dead": {"d1": "unsubscribe"}},
        )

        response = apply_proposal(self.user, proposal)

        self.assertEqual(response["result"]["unsubscribed"], 1)
        self.assertFalse(UserSubscription.objects.filter(user=self.user, feed_id=self.silent).exists())
        self.assertEqual(self.tree(self.user), [self.home, {"Old": []}])

    def test_suggested_sites_are_subscribed_unless_turned_down_and_undo_unsubscribes_only_those(self):
        before = self.tree(self.user)
        fitting = self.suggested_site("fitting")
        turned_down = self.suggested_site("turned-down")
        for_new_folder = self.suggested_site("for-new-folder")
        proposal = self.propose(
            self.user,
            ops=[op("op1", "create", "n0")],
            new_folders={"n0": {"name": "Podcasts", "parent": "root"}},
            adds=[add("a1", fitting, TECH), add("a2", turned_down, BLOGS), add("a3", for_new_folder, "n0")],
            decisions={"adds": {"a2": False}, "ops": {"op1": False}},
        )

        response = apply_proposal(self.user, proposal)

        # Turning down a site or the new folder it was for is the user's choice, not a skip.
        self.assertEqual((response["result"]["added"], self.skips(response)), (1, {}))
        self.assertEqual(
            [self.follows(feed_id) for feed_id in (fitting, turned_down, for_new_folder)],
            [True, False, False],
        )
        self.assertTrue(self.is_active(fitting))
        tree = FolderTree.from_list(self.tree(self.user))
        self.assertEqual(tree.feeds_in(["Tech"]), [self.gadgets, self.phones, fitting])
        self.assertNotIn(["Podcasts"], list(tree.folder_keys().values()))

        # Since the apply, the user subscribed to another site, and moved and muted the one added.
        later = self.subscribe(self.user, "later")
        self.set_tree(
            self.user,
            [
                self.home,
                {"Tech": [self.gadgets, self.phones]},
                {"Blogs": [self.essays, fitting, {"People": [self.diary]}]},
                {"Old": [self.silent]},
                later,
            ],
        )
        self.mute(fitting)

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertFalse(self.follows(fitting))
        self.assertTrue(self.follows(later))
        self.assertEqual(self.tree(self.user), before + [later])
        self.assertTrue(all(self.is_active(feed_id) for feed_id in (self.home, self.gadgets, self.silent)))

    def test_suggested_sites_stop_at_the_site_limit_and_the_ones_that_cannot_be_added_are_reported(self):
        first, second, third = (self.suggested_site(name) for name in ("first", "second", "third"))
        lonely = self.suggested_site("lonely", subscribers=1)
        since = self.suggested_site("since")
        elsewhere = self.suggested_site("elsewhere")
        proposal = self.propose(
            self.user,
            dead=[dead_site("d1", self.silent, "mute")],
            adds=[
                add("a1", first, TECH),
                add("a2", lonely, TECH),
                add("a3", second, BLOGS),
                add("a4", third, PEOPLE),
                add("a5", since, TECH),
                add("a6", elsewhere, OLD),
            ],
        )
        # Since the proposal, the user subscribed to one of its sites and renamed Old.
        UserSubscription.objects.create(user=self.user, feed_id=since, active=True)
        self.set_tree(
            self.user,
            [
                self.home,
                {"Tech": [self.gadgets, self.phones]},
                {"Blogs": [self.essays, {"People": [self.diary]}]},
                {"Archive": [self.silent]},
                since,
            ],
        )

        # Eight active sites at most: seven now, less the one this apply mutes, leaves room for two.
        with patch.object(Profile, "ARCHIVE_FEED_LIMIT", 8):
            response = apply_proposal(self.user, proposal)

        self.assertEqual(response["result"]["added"], 2)
        self.assertEqual(
            self.skips(response),
            {"a2": "unavailable", "a4": "site_limit", "a5": "already_subscribed", "a6": "folder_changed"},
        )
        self.assertEqual(
            [self.follows(feed_id) for feed_id in (first, second, third, lonely)], [True] * 2 + [False] * 2
        )
        self.assertNotIn(third, FolderTree.from_list(self.tree(self.user)).feed_ids())

    def test_an_apply_that_fails_after_subscribing_leaves_no_subscription_and_can_be_undone(self):
        before = self.tree(self.user)
        suggested = self.suggested_site("suggested")
        proposal = self.propose(self.user, adds=[add("a1", suggested, TECH)])
        record_undo = apply._record_undo
        records = []

        def lost_once_subscribed(proposal_doc, **fields):
            records.append(fields)
            if "added_subscription_ids" in fields:
                raise AutoReconnect("connection lost")
            record_undo(proposal_doc, **fields)

        # The record of the subscriptions is saved once they are made.
        with patch.object(apply, "_record_undo", side_effect=lost_once_subscribed):
            with self.assertRaises(AutoReconnect):
                apply_proposal(self.user, proposal)

        subscriptions = [
            fields["added_subscription_ids"] for fields in records if "added_subscription_ids" in fields
        ]
        self.assertEqual([len(ids) for ids in subscriptions], [1])
        self.assertFalse(self.follows(suggested))
        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(self.stored(proposal).status, "applying")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertFalse(self.follows(suggested))
        self.assertEqual(self.tree(self.user), before)

    def test_undo_keeps_a_suggested_site_the_user_unsubscribed_from_and_then_subscribed_to_again(self):
        suggested = self.suggested_site("suggested")
        proposal = self.propose(self.user, adds=[add("a1", suggested, TECH)])
        apply_proposal(self.user, proposal)
        # Since, the user unsubscribed from the site and then subscribed to it again, in Blogs.
        UserSubscription.objects.filter(user=self.user, feed_id=suggested).delete()
        UserSubscription.objects.create(user=self.user, feed_id=suggested, active=True)
        self.set_tree(
            self.user,
            [
                self.home,
                {"Tech": [self.gadgets, self.phones]},
                {"Blogs": [self.essays, suggested, {"People": [self.diary]}]},
                {"Old": [self.silent]},
            ],
        )

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertTrue(self.follows(suggested))
        self.assertEqual(
            FolderTree.from_list(self.tree(self.user)).feeds_in(["Blogs"]), [self.essays, suggested]
        )

    def test_an_apply_locks_the_users_rows_in_the_order_adding_sites_does(self):
        """An apply takes the user's row and folder row in the order add_feed_ids() in
        apps/reader/subscription_batch.py takes them, since an apply that subscribes needs both, so
        the two never each hold one while waiting for the other."""

        def locked_tables(action):
            with CaptureQueriesContext(connection) as queries:
                action()
            tables = [
                re.search(r'FROM "(\w+)"', query["sql"]).group(1)
                for query in queries.captured_queries
                if "FOR UPDATE" in query["sql"]
            ]
            return list(dict.fromkeys(tables))

        with patch("apps.reader.subscription_batch.redis.Redis"):
            adding = locked_tables(
                lambda: add_feed_ids(self.user, [self.suggested_site("added")], folder_path=[])
            )
        proposal = self.propose(self.user, adds=[add("a1", self.suggested_site("suggested"), TECH)])
        applying = locked_tables(lambda: apply_proposal(self.user, proposal))

        self.assertEqual(len(adding), 2)
        self.assertEqual([table for table in applying if table in adding], adding)

    def test_once_a_change_commits_each_small_site_it_left_has_its_exact_count(self):
        """Once an apply or undo commits, each site with few readers that it unsubscribed the user
        from has its total of readers written at once, since whether it can be added by id depends
        on that count, even when the task that recounts every site cannot be queued."""
        stranger = self.make_user("reorganize_stranger")
        other = self.make_user("reorganize_other")
        # Sites outside the public catalogue with two readers and stored counts already too high,
        # one of them above the few readers a site once had to have to be counted at once, and a
        # site the user alone reads.
        left = self.counted_site("left", stored=3)
        crowded = self.counted_site("crowded", stored=11)
        alone = self.counted_site("alone", stored=1)
        for feed_id in (left, crowded, alone):
            UserSubscription.objects.create(user=self.user, feed_id=feed_id, active=True)
        for feed_id in (left, crowded):
            UserSubscription.objects.create(user=other, feed_id=feed_id, active=True)
        self.set_tree(
            self.user,
            [
                self.home,
                {"Tech": [self.gadgets, self.phones]},
                {"Blogs": [self.essays, {"People": [self.diary]}]},
                {"Old": [self.silent, left, crowded, alone]},
            ],
        )
        leaving = self.propose(
            self.user,
            dead=[
                dead_site("d1", left, "unsubscribe"),
                dead_site("d2", crowded, "unsubscribe"),
                dead_site("d3", alone, "unsubscribe"),
            ],
        )

        with self.refusing_broker():
            self.committed(lambda: apply_proposal(self.user, leaving))

        counts = dict(Feed.objects.filter(pk__in=[left, crowded, alone]).values_list("pk", "num_subscribers"))
        self.assertEqual(counts, {left: 1, crowded: 1, alone: 0})
        with patch("apps.reader.subscription_batch.redis.Redis"):
            added = add_feed_ids(stranger, [left, crowded], folder_path=[])
        self.assertEqual([result["code"] for result in added["results"]], [-1, -1])

        # A suggested site two others follow, added and then taken away by an undo before any task
        # that sets up or recounts subscriptions ran.
        followed = self.counted_site("followed", stored=2)
        for name in ("first", "second"):
            follower = self.make_user("reorganize_follower_" + name)
            UserSubscription.objects.create(user=follower, feed_id=followed, active=True)
        adding = self.propose(self.user, adds=[add("a1", followed, TECH)])

        with self.refusing_broker(), patch("apps.reader.tasks.MaintainFeedSubscriptions.delay"):
            self.committed(lambda: apply_proposal(self.user, adding))
            self.committed(lambda: undo_proposal(self.user, self.stored(adding)))

        self.assertEqual(Feed.objects.get(pk=followed).num_subscribers, 2)
        with patch("apps.reader.subscription_batch.redis.Redis"):
            self.assertEqual(add_feed_ids(stranger, [followed], folder_path=[])["code"], 1)

    def test_counting_the_sites_a_change_left_takes_no_more_queries_for_more_sites(self):
        """The totals are counted and written in bulk, so the commit callbacks of an apply that
        leaves a dozen small sites, each with its own number of readers, run as many queries as
        those of one that leaves two."""
        others = [self.make_user("reorganize_other_%d" % index) for index in range(11)]

        def leaving(name, count):
            # The nth site keeps n readers once the user leaves it, so the totals differ. Each site
            # needs its own address, since a feed at an address another feed has is never saved.
            sites = [self.counted_site("%s-%d" % (name, index), stored=20) for index in range(count)]
            for index, feed_id in enumerate(sites):
                UserSubscription.objects.create(user=self.user, feed_id=feed_id, active=True)
                for reader in others[:index]:
                    UserSubscription.objects.create(user=reader, feed_id=feed_id, active=True)
            self.set_tree(self.user, [self.home, {"Old": [self.silent] + sites}])
            dead = [dead_site("d%d" % index, feed_id, "unsubscribe") for index, feed_id in enumerate(sites)]
            return self.propose(self.user, dead=dead), sites

        def callback_queries(proposal):
            callbacks = self.callbacks_of(lambda: apply_proposal(self.user, proposal))
            with self.refusing_broker(), CaptureQueriesContext(connection) as queries:
                self.run_callbacks(callbacks)
            return len(queries.captured_queries)

        dozen, dozen_sites = leaving("dozen", 12)
        many = callback_queries(dozen)
        pair, pair_sites = leaving("pair", 2)
        few = callback_queries(pair)

        self.assertEqual(many, few)
        counts = dict(
            Feed.objects.filter(pk__in=dozen_sites + pair_sites).values_list("pk", "num_subscribers")
        )
        expected = {
            feed_id: index for sites in (dozen_sites, pair_sites) for index, feed_id in enumerate(sites)
        }
        self.assertEqual(counts, expected)

    def test_a_count_that_fails_once_a_change_commits_raises_nothing(self):
        """The count runs among an apply's commit callbacks, after its change has committed, so a
        database error in it is logged, the full recount is still queued and the callbacks after it
        still run."""
        left = self.counted_site("left", stored=2)
        UserSubscription.objects.create(user=self.user, feed_id=left, active=True)
        self.set_tree(self.user, [self.home, {"Old": [self.silent, left]}])
        leaving = self.propose(self.user, dead=[dead_site("d1", left, "unsubscribe")])
        callbacks = self.callbacks_of(lambda: apply_proposal(self.user, leaving))
        failing = patch.object(QuerySet, "update", side_effect=DatabaseError("connection lost"))

        with patch("apps.reorganize.tasks.RecountSubscribers.apply_async") as queued, failing:
            publish = self.run_callbacks(callbacks)

        queued.assert_called_once_with(kwargs={"feed_ids": [left]}, queue=settings.REORGANIZE_QUEUE)
        publish.assert_called_once_with(self.user.username, "reload:feeds")
        self.assertEqual(self.stored(leaving).status, "applied")

    def test_a_recount_of_an_unmuted_site_that_fails_once_an_undo_commits_raises_nothing(self):
        """An undo recounts each site it unmutes among its commit callbacks, after its change has
        committed, so a database error in that recount is logged and the callbacks after it still
        run."""
        proposal = self.propose(self.user, dead=[dead_site("d1", self.silent, "mute")])
        apply_proposal(self.user, proposal)
        self.assertFalse(self.is_active(self.silent))
        failing = patch.object(Feed, "count_subscribers", side_effect=DatabaseError("connection lost"))

        with failing:
            publish = self.committed(lambda: undo_proposal(self.user, self.stored(proposal)))

        self.assertTrue(self.is_active(self.silent))
        publish.assert_called_once_with(self.user.username, "reload:feeds")
        self.assertEqual(self.stored(proposal).status, "undone")

    def test_an_apply_whose_added_sites_cannot_be_queued_for_setup_still_ends_applied(self):
        """The setup of the new subscriptions is queued among the commit callbacks, after the change
        has committed, so a broker that refuses it is logged and the apply still finishes."""
        suggested = self.suggested_site("suggested")
        proposal = self.propose(self.user, adds=[add("a1", suggested, TECH)])
        refusing = patch(
            "apps.reader.tasks.MaintainFeedSubscriptions.delay", side_effect=OperationalError("down")
        )

        with self.committing(), refusing, patch.object(redis.Redis, "publish") as publish:
            applied = apply_proposal(self.user, proposal)

        self.assertEqual((applied["code"], applied["result"]["added"]), ("applied", 1))
        stored = self.stored(proposal)
        self.assertEqual((stored.status, stored.result["added"]), ("applied", 1))
        self.assertTrue(self.follows(suggested))
        publish.assert_called_once_with(self.user.username, "reload:feeds")

    def test_an_apply_or_undo_whose_reload_cannot_be_published_still_finishes(self):
        """The other clients are told to reload among the commit callbacks, after the change has
        committed, so a Redis that refuses the message is logged and the apply and the undo still
        finish."""
        suggested = self.suggested_site("suggested")
        proposal = self.propose(self.user, adds=[add("a1", suggested, TECH)])
        refusing = patch.object(redis.Redis, "publish", side_effect=redis.ConnectionError("down"))

        with self.committing(), refusing, patch("apps.reader.tasks.MaintainFeedSubscriptions.delay"):
            applied = apply_proposal(self.user, proposal)
            stored = self.stored(proposal)
            self.assertEqual(
                (applied["code"], stored.status, stored.result["added"]), ("applied", "applied", 1)
            )
            self.assertTrue(self.follows(suggested))

            undone = undo_proposal(self.user, stored)

        self.assertEqual((undone["code"], self.stored(proposal).status), ("undone", "undone"))
        self.assertFalse(self.follows(suggested))

    def test_a_rename_carries_folder_settings_and_undo_puts_them_back(self):
        # The web names a folder icon by the folder's own name and a folder rule by its full path.
        icon = MFolderIcon.objects.create(user_id=self.user.pk, folder_title="Blogs", icon_type="emoji")
        rule = MClassifierTitle.objects.create(
            user_id=self.user.pk,
            feed_id=0,
            social_user_id=0,
            scope="folder",
            folder_name="Blogs - People",
            score=1,
            title="diary",
        )

        def keys():
            return (
                MFolderIcon.objects.get(id=icon.id).folder_title,
                MClassifierTitle.objects.get(id=rule.id).folder_name,
            )

        proposal = self.propose(self.user, ops=[op("op1", "rename", BLOGS, name="Weblogs")])

        apply_proposal(self.user, proposal)

        self.assertEqual(keys(), ("Weblogs", "Weblogs - People"))

        undo_proposal(self.user, proposal)

        self.assertEqual(keys(), ("Blogs", "Blogs - People"))

    def test_undo_keeps_sites_subscribed_since(self):
        proposal = self.propose(self.user, ops=[op("op1", "rename", TECH, name="Gadgets")])
        apply_proposal(self.user, proposal)
        # Since then the user subscribed to one site in Blogs, which the tree before had, and one in
        # Gadgets, which it did not.
        novel = self.subscribe(self.user, "novel")
        podcast = self.subscribe(self.user, "podcast")
        self.set_tree(
            self.user,
            [
                self.home,
                {"Gadgets": [self.gadgets, self.phones, podcast]},
                {"Blogs": [self.essays, {"People": [self.diary]}, novel]},
                {"Old": [self.silent]},
            ],
        )

        undo_proposal(self.user, proposal)

        self.assertEqual(
            self.tree(self.user),
            [
                self.home,
                {"Tech": [self.gadgets, self.phones]},
                {"Blogs": [self.essays, {"People": [self.diary]}, novel]},
                {"Old": [self.silent]},
                podcast,
            ],
        )

    def test_undo_is_refused_for_a_proposal_never_applied(self):
        before = self.tree(self.user)
        proposal = self.propose(self.user, ops=[op("op1", "rename", TECH, name="Gadgets")])

        self.assertEqual(undo_proposal(self.user, proposal)["code"], "not_applied")

        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(self.stored(proposal).status, "ready")

    def test_undo_is_refused_more_than_30_days_after_applying(self):
        proposal = self.propose(self.user, ops=[op("op1", "rename", TECH, name="Gadgets")])
        apply_proposal(self.user, proposal)
        applied = self.tree(self.user)
        MReorganizeProposal.objects(id=proposal.id).update_one(
            set__applied_date=datetime.datetime.now() - datetime.timedelta(days=31)
        )

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "expired")

        self.assertEqual(self.tree(self.user), applied)
        self.assertEqual(self.stored(proposal).status, "applied")

    def test_undo_is_refused_once_a_later_proposal_is_applied(self):
        before = self.tree(self.user)
        first = self.propose(self.user, ops=[op("op1", "rename", TECH, name="Gadgets")])
        apply_proposal(self.user, first)
        second = self.propose(self.user, ops=[op("op1", "rename", OLD, name="Dormant")])
        apply_proposal(self.user, second)
        after_second = self.tree(self.user)

        self.assertEqual(undo_proposal(self.user, first)["code"], "superseded")

        self.assertEqual(self.tree(self.user), after_second)
        self.assertEqual(self.stored(first).status, "applied")

        # Once the later one is undone, the first can be undone too.
        self.assertEqual(undo_proposal(self.user, second)["code"], "undone")
        self.assertEqual(undo_proposal(self.user, first)["code"], "undone")
        self.assertEqual(self.tree(self.user), before)

    def test_a_database_error_partway_puts_folder_settings_back_and_leaves_the_proposal_to_undo(self):
        icon = MFolderIcon.objects.create(user_id=self.user.pk, folder_title="Tech", icon_type="emoji")
        rule = MClassifierTitle.objects.create(
            user_id=self.user.pk,
            feed_id=0,
            social_user_id=0,
            scope="folder",
            folder_name="Tech",
            score=1,
            title="gadgets",
        )

        def keys():
            return (
                MFolderIcon.objects.get(id=icon.id).folder_title,
                MClassifierTitle.objects.get(id=rule.id).folder_name,
            )

        before = self.tree(self.user)
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", TECH, name="Gadgets")],
            dead=[dead_site("d1", self.silent, "mute")],
            icons=[icon_entry("i1", BLOGS)],
        )

        # The tree is saved, the folder settings have followed the rename and Blogs has its icon
        # when muting fails.
        with self.subscription_writes_fail():
            with self.assertRaises(DatabaseError):
                apply_proposal(self.user, proposal)

        self.assertEqual(keys(), ("Tech", "Tech"))
        self.assertNotIn("Blogs", self.folder_icons())
        self.assertEqual(self.tree(self.user), before)
        self.assertTrue(self.is_active(self.silent))
        self.assertEqual(self.stored(proposal).status, "applying")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(keys(), ("Tech", "Tech"))
        self.assertEqual(self.stored(proposal).status, "undone")

    def test_a_lost_undo_record_puts_folder_settings_back_and_leaves_the_proposal_to_undo(self):
        icon = MFolderIcon.objects.create(user_id=self.user.pk, folder_title="Tech", icon_type="emoji")
        before = self.tree(self.user)
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", TECH, name="Gadgets")],
            dead=[dead_site("d1", self.silent, "mute")],
        )
        record_undo = apply._record_undo
        records = []

        def lost_once_muted(proposal_doc, **fields):
            records.append(fields)
            if "muted_feed_ids" in fields:
                raise AutoReconnect("connection lost")
            record_undo(proposal_doc, **fields)

        # The record of the mutes is saved once the tree, the folder settings and the mutes are written.
        with patch.object(apply, "_record_undo", side_effect=lost_once_muted):
            with self.assertRaises(AutoReconnect):
                apply_proposal(self.user, proposal)

        self.assertEqual(MFolderIcon.objects.get(id=icon.id).folder_title, "Tech")
        self.assertEqual(self.tree(self.user), before)
        self.assertTrue(self.is_active(self.silent))
        self.assertEqual(self.stored(proposal).status, "applying")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(MFolderIcon.objects.get(id=icon.id).folder_title, "Tech")
        self.assertTrue(self.is_active(self.silent))

    def test_an_undo_that_fails_partway_leaves_the_reorganization_whole_and_can_be_tried_again(self):
        icon = MFolderIcon.objects.create(user_id=self.user.pk, folder_title="Tech", icon_type="emoji")
        # A folder rule moves under the classifier lock in apps/analyzer/models.py, a Postgres query.
        rule = MClassifierTitle.objects.create(
            user_id=self.user.pk,
            feed_id=0,
            social_user_id=0,
            scope="folder",
            folder_name="Tech",
            score=1,
            title="gadgets",
        )

        def keys():
            return (
                MFolderIcon.objects.get(id=icon.id).folder_title,
                MClassifierTitle.objects.get(id=rule.id).folder_name,
            )

        before = self.tree(self.user)
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", TECH, name="Gadgets")],
            dead=[dead_site("d1", self.silent, "mute")],
            icons=[icon_entry("i1", BLOGS)],
        )
        apply_proposal(self.user, proposal)
        applied = self.tree(self.user)

        # The tree and the folder settings are already put back, and the icon taken away, when
        # unmuting fails.
        with self.subscription_writes_fail():
            with self.assertRaises(DatabaseError):
                undo_proposal(self.user, self.stored(proposal))

        self.assertEqual(self.tree(self.user), applied)
        self.assertEqual(keys(), ("Gadgets", "Gadgets"))
        self.assertEqual(self.folder_icons()["Blogs"], ("preset", "newspaper", "#1e88e5", "lucide"))
        self.assertFalse(self.is_active(self.silent))
        self.assertEqual(self.stored(proposal).status, "applied")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(keys(), ("Tech", "Tech"))
        self.assertNotIn("Blogs", self.folder_icons())
        self.assertTrue(self.is_active(self.silent))

    def test_approved_icons_are_saved_under_each_folders_name_then_and_undo_takes_away_only_those(self):
        before = self.tree(self.user)
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", TECH, name="Gadgets"), op("op2", "create", "n0")],
            new_folders={"n0": {"name": "Handsets", "parent": "root"}},
            moves=[move("m1", self.phones, TECH, "n0")],
            icons=[
                icon_entry("i1", TECH),
                icon_entry("i2", "n0", name="phone", color="#43a047"),
                icon_entry("i3", OLD),
                icon_entry("i4", PEOPLE, name="user", icon_set="heroicons-solid"),
            ],
            decisions={"icons": {"i3": False}},
        )
        # Blogs, and People inside it, are locked after the proposal was made.
        MReorganizeLocks.save_locks(self.user.pk, keep=[], skip=[["Blogs"]])

        response = apply_proposal(self.user, proposal)

        # The web finds a folder's icon by the folder's own name.
        self.assertEqual(
            self.folder_icons(),
            {
                "Gadgets": ("preset", "newspaper", "#1e88e5", "lucide"),
                "Handsets": ("preset", "phone", "#43a047", "lucide"),
            },
        )
        self.assertEqual((response["result"]["icons"], self.skips(response)), (2, {}))

        # Since then the reader picked another color for the Handsets icon, which is theirs now.
        MFolderIcon.save_folder_icon(self.user.pk, "Handsets", "preset", "phone", "#e53935", "lucide")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(self.folder_icons(), {"Handsets": ("preset", "phone", "#e53935", "lucide")})

    def test_an_icon_the_reader_saves_while_the_apply_runs_is_kept_and_never_counted_or_undone(self):
        """The icon picker saves without the folder lock an apply holds, so the reader can give a
        folder an icon after the apply has looked and before it writes."""
        proposal = self.propose(self.user, icons=[icon_entry("i1", TECH), icon_entry("i2", OLD)])
        looked = apply._icons_to_add

        def reader_saves_one_meanwhile(*args):
            adding = looked(*args)
            MFolderIcon.save_folder_icon(self.user.pk, "Tech", "emoji", "T")
            return adding

        with patch.object(apply, "_icons_to_add", side_effect=reader_saves_one_meanwhile):
            response = apply_proposal(self.user, proposal)

        self.assertEqual(response["result"]["icons"], 1)
        self.assertEqual(
            self.folder_icons(),
            {"Tech": ("emoji", "T", None, "lucide"), "Old": ("preset", "newspaper", "#1e88e5", "lucide")},
        )

        undo_proposal(self.user, self.stored(proposal))

        self.assertEqual(self.folder_icons(), {"Tech": ("emoji", "T", None, "lucide")})

    def test_an_icon_the_reader_saves_like_a_proposed_one_survives_a_failed_apply_and_its_undo(self):
        proposal = self.propose(
            self.user,
            icons=[icon_entry("i1", TECH), icon_entry("i2", OLD)],
            dead=[dead_site("d1", self.silent, "mute")],
        )
        looked = apply._icons_to_add

        def reader_saves_the_same_one_meanwhile(*args):
            adding = looked(*args)
            MFolderIcon.save_folder_icon(self.user.pk, "Tech", "preset", "newspaper", "#1e88e5", "lucide")
            return adding

        with patch.object(apply, "_icons_to_add", side_effect=reader_saves_the_same_one_meanwhile):
            with patch.object(apply, "_mute", side_effect=DatabaseError("connection lost")):
                with self.assertRaises(DatabaseError):
                    apply_proposal(self.user, proposal)

        self.assertEqual(self.folder_icons(), {"Tech": ("preset", "newspaper", "#1e88e5", "lucide")})
        # Since then the reader gave Old the very icon the apply had given it and took away.
        MFolderIcon.save_folder_icon(self.user.pk, "Old", "preset", "newspaper", "#1e88e5", "lucide")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(
            self.folder_icons(),
            {
                "Tech": ("preset", "newspaper", "#1e88e5", "lucide"),
                "Old": ("preset", "newspaper", "#1e88e5", "lucide"),
            },
        )

    def test_an_icon_the_reader_changes_before_a_failed_apply_puts_back_is_never_undone_later(self):
        proposal = self.propose(
            self.user,
            icons=[icon_entry("i1", TECH), icon_entry("i2", OLD)],
            dead=[dead_site("d1", self.silent, "mute")],
        )

        def reader_changes_one_then_the_apply_fails(*args):
            MFolderIcon.save_folder_icon(self.user.pk, "Tech", "preset", "newspaper", "#e53935", "lucide")
            raise DatabaseError("connection lost")

        with patch.object(apply, "_mute", side_effect=reader_changes_one_then_the_apply_fails):
            with self.assertRaises(DatabaseError):
                apply_proposal(self.user, proposal)

        self.assertEqual(self.folder_icons(), {"Tech": ("preset", "newspaper", "#e53935", "lucide")})
        # The reader goes back to the color the apply had given Tech.
        MFolderIcon.save_folder_icon(self.user.pk, "Tech", "preset", "newspaper", "#1e88e5", "lucide")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(self.folder_icons(), {"Tech": ("preset", "newspaper", "#1e88e5", "lucide")})

    def test_an_icon_a_failed_apply_took_back_before_mongodb_failed_is_never_undone_later(self):
        proposal = self.propose(
            self.user,
            icons=[icon_entry("i1", TECH), icon_entry("i2", OLD)],
            dead=[dead_site("d1", self.silent, "mute")],
        )
        delete = MongoQuerySet.delete

        def lost_on_old(queryset, *args, **kwargs):
            if queryset._document is MFolderIcon and queryset._query.get("folder_title") == "Old":
                raise AutoReconnect("connection lost")
            return delete(queryset, *args, **kwargs)

        with patch.object(apply, "_mute", side_effect=DatabaseError("connection lost")):
            with patch.object(MongoQuerySet, "delete", lost_on_old):
                with self.assertRaises(DatabaseError):
                    apply_proposal(self.user, proposal)

        self.assertEqual(self.folder_icons(), {"Old": ("preset", "newspaper", "#1e88e5", "lucide")})
        # The reader gave Tech the very icon the apply had given it and took back.
        MFolderIcon.save_folder_icon(self.user.pk, "Tech", "preset", "newspaper", "#1e88e5", "lucide")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(self.folder_icons(), {"Tech": ("preset", "newspaper", "#1e88e5", "lucide")})

    def test_a_folder_named_too_long_to_save_an_icon_under_is_left_without_one(self):
        # A folder's name has no limit, but MFolderIcon.folder_title in apps/reader/models.py keeps
        # 256 characters, so saving an icon under this name would fail the whole apply.
        long_name = "Long " * 60
        self.set_tree(self.user, [{long_name: [self.gadgets]}, {"Old": [self.silent]}])
        proposal = self.propose(self.user, icons=[icon_entry("i1", "e0"), icon_entry("i2", "e1")])

        response = apply_proposal(self.user, proposal)

        self.assertEqual(response["code"], "applied")
        self.assertEqual(self.folder_icons(), {"Old": ("preset", "newspaper", "#1e88e5", "lucide")})

    def test_an_icon_the_folder_was_given_since_the_proposal_is_never_replaced(self):
        proposal = self.propose(
            self.user, icons=[icon_entry("i1", TECH), icon_entry("i2", PEOPLE), icon_entry("i3", OLD)]
        )
        # The reader gave Tech an icon of their own, and a mobile app saved one for People by its path.
        MFolderIcon.objects.create(
            user_id=self.user.pk, folder_title="Tech", icon_type="emoji", icon_data="T"
        )
        MFolderIcon.objects.create(
            user_id=self.user.pk, folder_title="Blogs - People", icon_type="preset", icon_data="user"
        )

        response = apply_proposal(self.user, proposal)

        self.assertEqual(response["result"]["icons"], 1)
        icons = self.folder_icons()
        self.assertEqual(
            (icons["Tech"][:2], icons["Blogs - People"][:2], icons["Old"][:2]),
            (("emoji", "T"), ("preset", "user"), ("preset", "newspaper")),
        )
        self.assertNotIn("People", icons)

        undo_proposal(self.user, self.stored(proposal))

        self.assertEqual(set(self.folder_icons()), {"Tech", "Blogs - People"})
        self.assertEqual(self.folder_icons()["Tech"][:2], ("emoji", "T"))

    def test_undo_takes_away_a_new_icon_before_a_renamed_folders_icon_moves_back_to_that_name(self):
        tech_icon = MFolderIcon.objects.create(
            user_id=self.user.pk, folder_title="Tech", icon_type="emoji", icon_data="T"
        )
        # Tech's icon follows it to Gadgets, and Old takes the name Tech without an icon, so it is given one.
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", TECH, name="Gadgets"), op("op2", "rename", OLD, name="Tech")],
            icons=[icon_entry("i1", OLD)],
        )
        apply_proposal(self.user, proposal)
        self.assertEqual(self.folder_icons()["Tech"], ("preset", "newspaper", "#1e88e5", "lucide"))
        self.assertEqual(MFolderIcon.objects.get(id=tech_icon.id).folder_title, "Gadgets")

        undo_proposal(self.user, self.stored(proposal))

        self.assertEqual(MFolderIcon.objects.get(id=tech_icon.id).folder_title, "Tech")
        self.assertEqual(set(self.folder_icons()), {"Tech"})

    def story_sources(self):
        return MBriefingPreferences.objects.get(user_id=self.user.pk).story_sources

    def test_undo_leaves_a_setting_the_user_changed_before_the_apply_reached_it(self):
        MBriefingPreferences.objects.create(user_id=self.user.pk, story_sources="folder:Tech")
        proposal = self.propose(self.user, ops=[op("op1", "rename", TECH, name="Gadgets")])

        def user_picks_gadgets_first(user, carried):
            # Another request sets the briefing to read Gadgets after the apply worked out its moves.
            MBriefingPreferences.objects(user_id=user.pk).update_one(set__story_sources="folder:Gadgets")
            return state.write_folder_state(user, carried)

        with patch.object(apply, "write_folder_state", side_effect=user_picks_gadgets_first):
            self.assertEqual(apply_proposal(self.user, proposal)["code"], "applied")

        self.assertEqual(self.story_sources(), "folder:Gadgets")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(self.story_sources(), "folder:Gadgets")

    def swap_people_and_places(self):
        """A proposal that swaps the names of Blogs > People and Travel > Places, which each have an
        icon, and the icons' ids by their folder's name."""
        self.set_tree(
            self.user,
            [
                {"Blogs": [self.essays, {"People": [self.diary]}]},
                {"Travel": [self.silent, {"Places": [self.home]}]},
            ],
        )
        icons = {
            name: MFolderIcon.objects.create(user_id=self.user.pk, folder_title=name, icon_type="emoji").id
            for name in ("People", "Places")
        }
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", "e1", name="Places"), op("op2", "rename", "e3", name="People")],
        )
        return icons, proposal

    def icon_names(self, icons):
        return {name: MFolderIcon.objects.get(id=icon_id).folder_title for name, icon_id in icons.items()}

    def folder_icon_writes_fail(self, failing):
        """Make each folder icon write that `failing(n)` picks raise, counting the writes from 1."""
        update_one = Collection.update_one
        writes = []

        def write(collection, *args, **kwargs):
            if collection.name == MFolderIcon._get_collection_name():
                writes.append(collection.name)
                if failing(len(writes)):
                    raise AutoReconnect("connection lost")
            return update_one(collection, *args, **kwargs)

        return patch.object(Collection, "update_one", autospec=True, side_effect=write)

    def test_a_failed_folder_setting_write_puts_back_what_moved_and_leaves_the_proposal_to_undo(self):
        icons, proposal = self.swap_people_and_places()
        before = self.tree(self.user)

        # The first write parks one icon on a key of its own so the other can take its name.
        with self.folder_icon_writes_fail(lambda count: count == 2):
            with self.assertRaises(AutoReconnect):
                apply_proposal(self.user, proposal)

        self.assertEqual(self.icon_names(icons), {"People": "People", "Places": "Places"})
        self.assertEqual(self.tree(self.user), before)
        self.assertEqual(self.stored(proposal).status, "applying")

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(self.icon_names(icons), {"People": "People", "Places": "Places"})
        self.assertEqual(self.tree(self.user), before)

    def test_undo_puts_back_what_a_failed_apply_moved_when_the_apply_could_not(self):
        icons, proposal = self.swap_people_and_places()
        before = self.tree(self.user)

        # The connection stays lost while the apply tries to put back the icon it parked.
        with self.folder_icon_writes_fail(lambda count: count >= 2):
            with self.assertRaises(AutoReconnect):
                apply_proposal(self.user, proposal)

        self.assertNotEqual(self.icon_names(icons), {"People": "People", "Places": "Places"})
        self.assertEqual(self.tree(self.user), before)

        self.assertEqual(undo_proposal(self.user, self.stored(proposal))["code"], "undone")

        self.assertEqual(self.icon_names(icons), {"People": "People", "Places": "Places"})
        self.assertEqual(self.tree(self.user), before)

    def test_a_failed_undo_of_a_failed_apply_moves_forward_only_what_it_put_back(self):
        icons, proposal = self.swap_people_and_places()
        before = self.tree(self.user)
        # The apply stops partway and puts both icons back, so its undo finds nothing to put back.
        with self.folder_icon_writes_fail(lambda count: count == 2):
            with self.assertRaises(AutoReconnect):
                apply_proposal(self.user, proposal)

        with patch.object(apply, "_unmute", side_effect=DatabaseError("connection lost")):
            with self.assertRaises(DatabaseError):
                undo_proposal(self.user, self.stored(proposal))

        self.assertEqual(self.icon_names(icons), {"People": "People", "Places": "Places"})
        self.assertEqual(self.tree(self.user), before)

    def needs_recount(self):
        return set(
            UserSubscription.objects.filter(user=self.user, needs_unread_recalc=True).values_list(
                "feed_id", flat=True
            )
        )

    def test_only_sites_whose_auto_mark_read_days_change_have_their_unread_counts_recalculated(self):
        """A site's folders decide its unread cutoff only through folder auto mark read settings, and
        the next feed refresh recounts every marked site before it answers, so a move that leaves a
        site's days as they were marks nothing: Silent's folder is renamed and Phones moves between
        folders without settings, while Gadgets moves into Blogs, which keeps a week."""
        MFolderAutoMarkRead.objects.create(user_id=self.user.pk, folder_title="Blogs", auto_mark_read_days=7)
        self.set_tree(
            self.user,
            [
                self.home,
                {"Tech": [self.gadgets, self.phones]},
                {"Blogs": [self.essays, {"People": [self.diary]}]},
                {"Old": [self.silent]},
                {"Spare": []},
            ],
        )
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", OLD, name="Dormant")],
            moves=[move("m1", self.gadgets, TECH, BLOGS), move("m2", self.phones, TECH, "e4")],
        )
        UserSubscription.objects.filter(user=self.user).update(needs_unread_recalc=False)

        apply_proposal(self.user, proposal)

        self.assertEqual(self.needs_recount(), {self.gadgets})
        UserSubscription.objects.filter(user=self.user).update(needs_unread_recalc=False)

        undo_proposal(self.user, proposal)

        self.assertEqual(self.needs_recount(), {self.gadgets})

    def test_a_site_whose_two_folders_change_order_has_its_unread_count_recalculated(self):
        # Gadgets sits in Tech and Blogs. Tech is renamed, Old takes its name and Gadgets is filed
        # into Old, so Gadgets sits in folders with the same names but Blogs now comes first, and
        # Blogs' week decides its cutoff instead of Tech's three days, which follow Tech to Gear.
        MFolderAutoMarkRead.objects.create(user_id=self.user.pk, folder_title="Tech", auto_mark_read_days=3)
        MFolderAutoMarkRead.objects.create(user_id=self.user.pk, folder_title="Blogs", auto_mark_read_days=7)
        self.set_tree(
            self.user,
            [{"Tech": [self.gadgets]}, {"Blogs": [self.gadgets, self.essays]}, {"Old": [self.silent]}],
        )
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", "e0", name="Gear"), op("op2", "rename", "e2", name="Tech")],
            moves=[move("m1", self.gadgets, "e0", "e2")],
        )
        UserSubscription.objects.filter(user=self.user).update(needs_unread_recalc=False)

        apply_proposal(self.user, proposal)

        self.assertEqual(
            self.tree(self.user),
            [{"Gear": []}, {"Blogs": [self.gadgets, self.essays]}, {"Tech": [self.silent, self.gadgets]}],
        )
        self.assertEqual(self.needs_recount(), {self.gadgets})
        UserSubscription.objects.filter(user=self.user).update(needs_unread_recalc=False)

        undo_proposal(self.user, proposal)

        self.assertEqual(self.needs_recount(), {self.gadgets})

    def test_a_site_leaving_a_folder_named_with_spaces_around_it_has_its_unread_count_recalculated(self):
        # The reader strips a folder's full title before it looks up the folder's setting
        # (UserSubscriptionFolders.get_feed_folder_mapping in apps/reader/models.py), so Gadgets in
        # "Tech " keeps the week saved under "Tech" until it moves to Blogs.
        MFolderAutoMarkRead.objects.create(user_id=self.user.pk, folder_title="Tech", auto_mark_read_days=7)
        self.set_tree(self.user, [{"Tech ": [self.gadgets]}, {"Blogs": [self.essays]}])
        proposal = self.propose(self.user, moves=[move("m1", self.gadgets, "e0", "e1")])
        UserSubscription.objects.filter(user=self.user).update(needs_unread_recalc=False)

        apply_proposal(self.user, proposal)

        self.assertEqual(self.tree(self.user), [{"Tech ": []}, {"Blogs": [self.essays, self.gadgets]}])
        self.assertEqual(self.needs_recount(), {self.gadgets})
        UserSubscription.objects.filter(user=self.user).update(needs_unread_recalc=False)

        undo_proposal(self.user, proposal)

        self.assertEqual(self.needs_recount(), {self.gadgets})

    def test_a_site_whose_folder_lost_its_auto_mark_read_setting_has_its_unread_count_recalculated(self):
        # Tech's setting follows Tech to its new name, Gear, while Gadgets is filed into Old, which
        # takes the name Tech. Gadgets still sits in a folder named Tech, now without the setting.
        MFolderAutoMarkRead.objects.create(user_id=self.user.pk, folder_title="Tech", auto_mark_read_days=7)
        self.set_tree(self.user, [{"Tech": [self.gadgets]}, {"Old": [self.silent]}])
        proposal = self.propose(
            self.user,
            ops=[op("op1", "rename", "e0", name="Gear"), op("op2", "rename", "e1", name="Tech")],
            moves=[move("m1", self.gadgets, "e0", "e1")],
        )
        UserSubscription.objects.filter(user=self.user).update(needs_unread_recalc=False)

        apply_proposal(self.user, proposal)

        self.assertEqual(self.tree(self.user), [{"Gear": []}, {"Tech": [self.silent, self.gadgets]}])
        self.assertEqual(
            list(MFolderAutoMarkRead.objects(user_id=self.user.pk).scalar("folder_title")), ["Gear"]
        )
        self.assertEqual(self.needs_recount(), {self.gadgets})
        UserSubscription.objects.filter(user=self.user).update(needs_unread_recalc=False)

        undo_proposal(self.user, proposal)

        self.assertEqual(self.needs_recount(), {self.gadgets})

    def test_an_apply_backs_up_and_mutes_in_as_many_queries_for_more_sites(self):
        """The backup's export and the mutes are each made in bulk, so applying a proposal that moves
        and mutes a dozen sites runs as many queries as one that moves and mutes two, and an account
        with hundreds of sites applies in a moment."""

        def apply_queries(name, count):
            user = self.make_user(name)
            # New keeps a week, so every moved site's unread cutoff changes and each is compared.
            MFolderAutoMarkRead.objects.create(user_id=user.pk, folder_title="New", auto_mark_read_days=7)
            moving = [self.subscribe(user, "%s-moving-%d" % (name, index)) for index in range(count)]
            silent = [self.subscribe(user, "%s-silent-%d" % (name, index)) for index in range(count)]
            self.set_tree(user, [{"Old": moving + silent}, {"New": []}])
            proposal = self.propose(
                user,
                moves=[move("m%d" % index, feed_id, "e0", "e1") for index, feed_id in enumerate(moving)],
                dead=[dead_site("d%d" % index, feed_id, "mute") for index, feed_id in enumerate(silent)],
            )
            with CaptureQueriesContext(connection) as queries:
                response = apply_proposal(user, proposal)
            self.assertEqual((response["result"]["moved"], response["result"]["muted"]), (count, count))
            self.assertEqual(len(mail.outbox[-1].attachments), 1)
            return len(queries.captured_queries)

        self.assertEqual(apply_queries("dozen", 12), apply_queries("pair", 2))

    def test_the_backup_email_holds_the_tree_before(self):
        proposal = self.propose(self.user, ops=[op("op1", "rename", TECH, name="Gadgets")])

        apply_proposal(self.user, proposal)

        self.assertEqual(len(mail.outbox), 1)
        _, opml, _ = mail.outbox[0].attachments[0]
        folder_titles = {
            outline.get("title")
            for outline in ElementTree.fromstring(opml).iter("outline")
            if outline.get("xmlUrl") is None
        }
        self.assertEqual(folder_titles, {"Tech", "Blogs", "People", "Old"})
