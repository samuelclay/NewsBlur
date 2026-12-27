"""Step 21: Sources tests (apps/team/library.py, newsletters.py, page_watchers.py, imports.py,
starter_folders.py, media_sources.py, apps/newsletters/models.py, apps/webfeed/views.py, views.py).

Ways Step 21 can fail, each exercised at the highest level (HTTP views / inbound handlers / sweeps):
- Team library leaks a teammate's private UserSubscription, or fails one-click add to a team folder.
- Flat-team suggestions refuse non-owners, or Approve fails to subscribe the site into the target folder.
- Team newsletter address fails to route inbound emails via EmailNewsletter.receive_newsletter into the target
  team folder, accidentally allows personal `newsletter:<uid>:` feeds into team folders, or leaves old tokens
  working after rotation.
- Page change watcher allows SSRF/invalid CSS selectors, spams a diff story on baseline or sub-threshold edits,
  or fails to publish an HTML diff story when watched selector content changes.
- Shared Web Feeds fail to subscribe directly to a team folder or share an existing Web Feed to a team folder.
- Google Alerts bulk import accepts non-alert URLs or duplicates feeds.
- Team OPML export leaks private personal subscriptions or allows unauthenticated downloads; OPML import allows
  DOCTYPE/XXE or loses nested subfolder hierarchy.
- Starter folders fail to install or folder suggestions repeat sites already in the folder.
- Reddit/YouTube/podcast normalization produces wrong feed URLs, or transcript search leaks transcripts from a
  restricted team folder to a teammate who cannot see that folder."""

import datetime
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock, patch

import redis
from django.conf import settings
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.discover.models import PopularFeed
from apps.newsletters.models import EmailNewsletter
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.team import library, media_sources, page_watchers
from apps.team.models import (
    TeamFeed,
    TeamFolder,
    TeamMember,
    TeamNewsletterAddress,
    TeamPageWatcher,
    TeamSiteSuggestion,
    TeamStoryTranscript,
)
from apps.team.sites import personal_site_reason
from apps.team.test_team_notify_send import NotifySendMixin
from apps.webfeed.models import MWebFeedConfig
from utils.url_safety import UnsafeUrlError

SOURCES_IDS = (("auth_user", 989000), ("feeds", 994039000), ("team_team", 989000))


class SourcesMixin(NotifySendMixin):
    first_ids = SOURCES_IDS

    def setUp(self):
        super().setUp()
        self.add_sites(self.city_hall, self.harbor)
        self._created_story_hashes = []
        self._created_webfeed_ids = []
        self.addCleanup(self._clean_mongo)

    def _clean_mongo(self):
        if self._created_story_hashes:
            MStory.objects(story_hash__in=self._created_story_hashes).delete()
        if self._created_webfeed_ids:
            MWebFeedConfig.objects(feed_id__in=self._created_webfeed_ids).delete()

    def _client_for(self, user):
        client = Client()
        client.force_login(user)
        return client


class Test_TeamLibraryAndSuggestions(SourcesMixin, TestCase):
    def test_library_excludes_private_feeds_and_flat_team_suggestions_approve_or_dismiss(self):
        # Give marta a private subscription — MUST NEVER appear in the team library!
        private_feed = Feed.objects.create(
            feed_address="https://private-diary.example.com/rss",
            feed_link="https://private-diary.example.com/",
            feed_title="PRIVATE_PERSONAL_FEED_SECRET",
            fetched_once=True,
            known_good=True,
        )
        UserSubscription.objects.create(user=self.marta, feed=private_feed, active=True)

        rosa_client = self._client_for(self.rosa)
        marta_client = self._client_for(self.marta)

        # Submit a site to the team library (flat-team: any active teammate).
        sub = rosa_client.post(
            reverse("team-library-submit"),
            {
                "team_id": self.team.pk,
                "url": "https://example.org/engineering-rss.xml",
                "title": "Example Engineering",
                "description": "Systems blog",
                "category": "Engineering",
            },
        ).json()
        self.assertEqual(sub["code"], 1, sub)
        entry_id = sub["entry"]["entry_id"]

        # SSRF / loopback URL rejected.
        bad = rosa_client.post(
            reverse("team-library-submit"),
            {"team_id": self.team.pk, "url": "http://127.0.0.1:8000/internal.xml"},
        ).json()
        self.assertEqual(bad["reason"], "unsafe_source_url")

        # Library lists team feeds + submitted site, NEVER marta's private feed.
        lib = marta_client.get(reverse("team-library"), {"team_id": self.team.pk}).json()["library"]
        titles = [item["title"] for item in lib["items"]]
        self.assertIn("Example Engineering", titles)
        self.assertNotIn("PRIVATE_PERSONAL_FEED_SECRET", titles)

        # One-click add from library into City Hall folder.
        added = marta_client.post(
            reverse("team-library-add-to-folder"),
            {"team_id": self.team.pk, "folder_id": self.city_hall.pk, "entry_id": entry_id},
        ).json()
        self.assertEqual(added["code"], 1)
        self.assertTrue(
            TeamFeed.objects.filter(
                team=self.team, team_folder=self.city_hall, feed_id=added["added"]["feed_id"]
            ).exists()
        )

        # Flat-team Suggestions queue: rosa drops 2 suggestions; marta (also regular member!) approves one & dismisses one.
        s1 = rosa_client.post(
            reverse("team-suggestions-create"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "url": "https://example.org/regulatory-feed.xml",
                "title": "Regulatory Wire",
                "note": "Covers weekly filings",
            },
        ).json()["suggestion"]
        s2 = rosa_client.post(
            reverse("team-suggestions-create"),
            {
                "team_id": self.team.pk,
                "url": "https://example.org/noisy-blog.xml",
                "title": "Noisy Blog",
            },
        ).json()["suggestion"]

        res1 = marta_client.post(
            reverse("team-suggestions-resolve"),
            {"team_id": self.team.pk, "suggestion_id": s1["id"], "decision": "approve"},
        ).json()
        self.assertEqual(res1["code"], 1)
        self.assertEqual(res1["suggestion"]["status"], TeamSiteSuggestion.STATUS_APPROVED)
        self.assertTrue(
            TeamFeed.objects.filter(
                team=self.team, team_folder=self.city_hall, feed_id=res1["suggestion"]["feed_id"]
            ).exists()
        )

        res2 = marta_client.post(
            reverse("team-suggestions-resolve"),
            {"team_id": self.team.pk, "suggestion_id": s2["id"], "decision": "dismiss"},
        ).json()
        self.assertEqual(res2["suggestion"]["status"], TeamSiteSuggestion.STATUS_DISMISSED)

        # Remove explicitly submitted library entry.
        rem = rosa_client.post(
            reverse("team-library-remove"), {"team_id": self.team.pk, "entry_id": entry_id}
        ).json()
        self.assertEqual(rem["code"], 1)

    def test_library_add_by_feed_id_refuses_private_single_subscriber_feed(self):
        # A 1-subscriber feed not in PopularFeed and not followed by rosa must be refused by feed_id.
        private_feed = Feed.objects.create(
            feed_address="https://secret-token.example.com/private-abc123.xml",
            feed_link="https://secret-token.example.com/",
            feed_title="Private Token Feed",
            num_subscribers=1,
            fetched_once=True,
            known_good=True,
        )
        rosa_member = TeamMember.objects.select_related("team", "user").get(team=self.team, user=self.rosa)
        added, reason = library.add_library_site_to_folder(
            rosa_member, self.city_hall.pk, feed_id=private_feed.pk
        )
        self.assertIsNone(added)
        self.assertEqual(reason, "not_by_id")
        self.assertFalse(TeamFeed.objects.filter(team=self.team, feed=private_feed).exists())

        # Once rosa follows the feed personally, adding by feed_id is allowed.
        UserSubscription.objects.create(user=self.rosa, feed=private_feed, active=True)
        added_ok, reason_ok = library.add_library_site_to_folder(
            rosa_member, self.city_hall.pk, feed_id=private_feed.pk
        )
        self.assertIsNone(reason_ok)
        self.assertEqual(added_ok["feed_id"], private_feed.pk)

    def test_library_hides_feeds_in_restricted_folders_from_members_outside_audience(self):
        # self.competitors holds self.rival (visible to marta, hidden from rosa).
        marta_client = self._client_for(self.marta)
        rosa_client = self._client_for(self.rosa)

        marta_lib = marta_client.get(reverse("team-library"), {"team_id": self.team.pk}).json()["library"]
        rosa_lib = rosa_client.get(reverse("team-library"), {"team_id": self.team.pk}).json()["library"]

        marta_feed_ids = {item["feed_id"] for item in marta_lib["items"]}
        rosa_feed_ids = {item["feed_id"] for item in rosa_lib["items"]}
        self.assertIn(self.rival.pk, marta_feed_ids)
        self.assertNotIn(self.rival.pk, rosa_feed_ids)
        self.assertIn(self.city.pk, rosa_feed_ids)


class Test_TeamNewsletterAddresses(SourcesMixin, TestCase):
    def test_default_and_per_folder_addresses_deliver_into_team_folder_and_rotate(self):
        client = self._client_for(self.rosa)

        # GET /team/newsletters auto-provisions the default team address.
        initial = client.get(reverse("team-newsletters"), {"team_id": self.team.pk}).json()
        self.assertEqual(initial["code"], 1)
        self.assertEqual(len(initial["addresses"]), 1)
        self.assertTrue(initial["addresses"][0]["is_default"])

        # Add a per-folder newsletter address for City Hall.
        folder_resp = client.post(
            reverse("team-newsletters-save"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "label": "City Hall Briefings",
                "enabled": "1",
            },
        ).json()
        self.assertEqual(folder_resp["code"], 1)
        folder_addr = folder_resp["address"]
        old_email = folder_addr["email"]
        self.assertIn("+", old_email)

        # Personal newsletters are STILL refused by personal_site_reason.
        personal_nl = Feed(feed_address="newsletter:999:secret")
        self.assertEqual(personal_nl.is_newsletter, True)
        self.assertEqual(personal_site_reason(personal_nl), "newsletter")

        # Deliver an inbound email to the per-folder team address via EmailNewsletter.receive_newsletter.
        story = EmailNewsletter().receive_newsletter(
            {
                "recipient": old_email,
                "from": "Harbor Weekly <editor@harborweekly.example.com>",
                "subject": "Weekly Infrastructure Roundup",
                "body-html": "<p>Bridge repairs start Monday.</p>",
                "body-plain": "Bridge repairs start Monday.",
                "signature": "sig-team-nl-001",
            }
        )
        self.assertIsNotNone(story)
        self._created_story_hashes.append(story.story_hash)
        feed = Feed.objects.get(pk=story.story_feed_id)
        self.assertTrue(feed.feed_address.startswith("newsletter:team:%s:" % self.team.pk))
        self.assertTrue(
            TeamFeed.objects.filter(team=self.team, team_folder=self.city_hall, feed=feed).exists()
        )
        addr_row = TeamNewsletterAddress.objects.get(pk=folder_addr["id"])
        self.assertEqual(addr_row.received_count, 1)

        # Rotating token invalidates old address immediately.
        rot = client.post(
            reverse("team-newsletters-rotate"),
            {"team_id": self.team.pk, "address_id": folder_addr["id"]},
        ).json()["address"]
        self.assertNotEqual(rot["email"], old_email)
        dropped = EmailNewsletter().receive_newsletter(
            {
                "recipient": old_email,
                "from": "Harbor Weekly <editor@harborweekly.example.com>",
                "subject": "Should drop",
                "body-plain": "Dropped",
                "signature": "sig-team-nl-002",
            }
        )
        self.assertIsNone(dropped)


class Test_PageWatchersAndSharedWebFeeds(SourcesMixin, TestCase):
    def test_page_watcher_validation_baseline_diff_story_and_shared_webfeeds(self):
        client = self._client_for(self.rosa)

        # Invalid CSS selector rejected.
        bad_sel = client.post(
            reverse("team-watchers-save"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "name": "Pricing",
                "url": "https://example.org/pricing",
                "css_selector": "div[[[bad",
            },
        ).json()
        self.assertEqual(bad_sel["reason"], "invalid_selector")

        # SSRF blocked.
        bad_ssrf = client.post(
            reverse("team-watchers-save"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "name": "Internal",
                "url": "http://169.254.169.254/latest/meta-data/",
            },
        ).json()
        self.assertEqual(bad_ssrf["reason"], "unsafe_source_url")

        # Create valid watcher targeting `#pricing`.
        saved = client.post(
            reverse("team-watchers-save"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "name": "Competitor Pricing",
                "url": "https://example.org/pricing",
                "css_selector": "#pricing",
                "check_interval_minutes": "60",
                "min_change_chars": "15",
            },
        ).json()
        self.assertEqual(saved["code"], 1, saved)
        watcher = TeamPageWatcher.objects.get(pk=saved["watcher"]["id"])
        self.assertIsNotNone(watcher.feed_id)
        self.assertTrue(
            TeamFeed.objects.filter(
                team=self.team, team_folder=self.city_hall, feed_id=watcher.feed_id
            ).exists()
        )

        # 1. Baseline check stores snapshot without creating a diff story.
        html_v1 = "<html><body><header>Menu</header><div id='pricing'>Starter plan is $29 per month.</div></body></html>"
        r1 = page_watchers.check_page_watcher(watcher, html_override=html_v1)
        self.assertTrue(r1["baseline_set"])
        self.assertFalse(r1["changed"])

        # 2. Change outside `#pricing` produces no change.
        html_v1_header = "<html><body><header>New Banner Ad!</header><div id='pricing'>Starter plan is $29 per month.</div></body></html>"
        r2 = page_watchers.check_page_watcher(watcher, html_override=html_v1_header)
        self.assertFalse(r2["changed"])

        # 3. Real price change inside `#pricing` publishes a diff story onto watcher.feed!
        html_v2 = "<html><body><div id='pricing'>Starter plan is now $49 per month with annual billing.</div></body></html>"
        r3 = page_watchers.check_page_watcher(watcher, html_override=html_v2)
        self.assertTrue(r3["changed"])
        self.assertIsNotNone(r3["story_hash"])
        self._created_story_hashes.append(r3["story_hash"])
        story = MStory.objects.get(story_hash=r3["story_hash"])
        self.assertIn("$49", story.story_content_str)
        self.assertIn("$29", story.story_content_str)

        # Shared Web Feeds: subscribe directly to a team folder via /webfeed/subscribe with team_id + team_folder_id.
        wf_resp = client.post(
            reverse("webfeed-subscribe"),
            {
                "url": "https://example.org/releases",
                "variant_index": "0",
                "story_container_xpath": "//article[@class='release']",
                "title_xpath": ".//h2",
                "link_xpath": ".//a/@href",
                "feed_title": "Example Releases",
                "team_id": str(self.team.pk),
                "team_folder_id": str(self.city_hall.pk),
            },
        ).json()
        self.assertEqual(wf_resp["code"], 1, wf_resp)
        wf_feed_id = wf_resp["feed_id"]
        self._created_webfeed_ids.append(wf_feed_id)
        self.assertTrue(
            TeamFeed.objects.filter(team=self.team, team_folder=self.city_hall, feed_id=wf_feed_id).exists()
        )
        # Listed by GET /team/webfeeds.
        wfs = client.get(reverse("team-webfeeds"), {"team_id": self.team.pk}).json()["webfeeds"]
        self.assertTrue(any(w["feed_id"] == wf_feed_id for w in wfs))

    def test_share_webfeed_refuses_private_single_subscriber_and_list_respects_folder_visibility(self):
        # Private Web Feed followed by neither rosa nor the team -> refused by id.
        private_wf = Feed.objects.create(
            feed_address="webfeed:https://private.example.org/secret-wf",
            feed_link="https://private.example.org/secret-wf",
            feed_title="Secret Web Feed",
            num_subscribers=1,
            fetched_once=True,
            known_good=True,
        )
        MWebFeedConfig(
            feed_id=private_wf.pk,
            url="https://private.example.org/secret-wf",
            story_container_xpath="//article",
            title_xpath=".//h2",
            link_xpath=".//a/@href",
        ).save()
        self._created_webfeed_ids.append(private_wf.pk)

        rosa_member = TeamMember.objects.select_related("team", "user").get(team=self.team, user=self.rosa)
        shared, reason = page_watchers.share_webfeed_to_team(
            rosa_member, private_wf.pk, folder_id=self.city_hall.pk
        )
        self.assertIsNone(shared)
        self.assertEqual(reason, "not_by_id")
        self.assertFalse(TeamFeed.objects.filter(team=self.team, feed=private_wf).exists())

        # Once rosa follows the Web Feed personally, sharing it into City Hall succeeds.
        UserSubscription.objects.create(user=self.rosa, feed=private_wf, active=True)
        shared_ok, reason_ok = page_watchers.share_webfeed_to_team(
            rosa_member, private_wf.pk, folder_id=self.city_hall.pk
        )
        self.assertIsNone(reason_ok)
        self.assertEqual(shared_ok["feed_id"], private_wf.pk)

        # Restricted Web Feed placed only in Competitors (hidden from rosa, visible to marta).
        restricted_wf = Feed.objects.create(
            feed_address="webfeed:https://restricted.example.org/comp-wf",
            feed_link="https://restricted.example.org/comp-wf",
            feed_title="Competitor Web Feed",
            num_subscribers=2,
            fetched_once=True,
            known_good=True,
        )
        MWebFeedConfig(
            feed_id=restricted_wf.pk,
            url="https://restricted.example.org/comp-wf",
            story_container_xpath="//article",
            title_xpath=".//h2",
            link_xpath=".//a/@href",
        ).save()
        self._created_webfeed_ids.append(restricted_wf.pk)
        TeamFeed.objects.create(team=self.team, team_folder=self.competitors, feed=restricted_wf)

        marta_wfs = (
            self._client_for(self.marta)
            .get(reverse("team-webfeeds"), {"team_id": self.team.pk})
            .json()["webfeeds"]
        )
        rosa_wfs = (
            self._client_for(self.rosa)
            .get(reverse("team-webfeeds"), {"team_id": self.team.pk})
            .json()["webfeeds"]
        )
        self.assertIn(restricted_wf.pk, {w["feed_id"] for w in marta_wfs})
        self.assertNotIn(restricted_wf.pk, {w["feed_id"] for w in rosa_wfs})
        self.assertIn(private_wf.pk, {w["feed_id"] for w in rosa_wfs})

    def test_page_watcher_uses_safe_requests_get_caps_bytes_skips_fetcher_and_enqueues_per_watcher(self):
        watcher = TeamPageWatcher.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            name="Release Notes",
            url="https://example.org/releases",
            check_interval_minutes=TeamPageWatcher.INTERVAL_HOURLY,
            enabled=True,
        )
        feed = page_watchers._ensure_watcher_feed(watcher)

        # test_team_sources.py: Feed.is_page_watcher skips regular fetcher and Redis scheduling.
        self.assertTrue(feed.is_page_watcher)
        self.assertFalse(self.city.is_page_watcher)
        feed.num_subscribers = 1
        feed.active_subscribers = 1
        feed.save(update_fields=["num_subscribers", "active_subscribers"])

        r_update = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        r_update.zrem("scheduled_updates", feed.pk)
        with patch("utils.feed_fetcher.Dispatcher") as mock_disp:
            feed.update()
            mock_disp.assert_not_called()
        feed.set_next_scheduled_update()
        feed.schedule_feed_fetch_immediately()
        self.assertIsNone(r_update.zscore("scheduled_updates", feed.pk))

        # test_team_sources.py: redirect SSRF via safe_requests_get is blocked cleanly.
        with patch(
            "apps.team.page_watchers.safe_requests_get",
            side_effect=UnsafeUrlError("Blocked redirect to 169.254.169.254"),
        ) as mock_get:
            blocked = page_watchers.check_page_watcher(watcher)
        mock_get.assert_called_once()
        self.assertTrue(mock_get.call_args.kwargs.get("stream"))
        self.assertFalse(blocked["checked"])
        self.assertEqual(blocked["error"], "Blocked unsafe URL")

        # test_team_sources.py: huge streamed response stops reading at MAX_PAGE_BYTES without exhausting body.
        yielded = {"count": 0}

        class OversizedResp:
            encoding = "utf-8"
            closed = False

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.closed = True

            def raise_for_status(self):
                return None

            def iter_content(self, chunk_size=65536):
                for _ in range(100):
                    yielded["count"] += 1
                    yield b"<html><body>" + (b"x" * 65536) + b"</body></html>"

        fake_resp = OversizedResp()
        with patch("apps.team.page_watchers.safe_requests_get", return_value=fake_resp):
            bounded = page_watchers.check_page_watcher(watcher)
        self.assertTrue(bounded["checked"])
        self.assertTrue(fake_resp.closed)
        # Stopped well before all 100 chunks (~6.4 MB) once MAX_PAGE_BYTES (2 MB) was reached.
        self.assertLess(yielded["count"], 40)

        # test_team_sources.py: sweep filters due watchers in DB and queues one CheckTeamPageWatcher per due watcher.
        now = datetime.datetime(2026, 6, 15, 12, 0, 0)
        due_never = TeamPageWatcher.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            name="Due Never",
            url="https://example.org/a",
            check_interval_minutes=TeamPageWatcher.INTERVAL_HOURLY,
            last_checked_date=None,
            enabled=True,
        )
        due_elapsed = TeamPageWatcher.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            name="Due Elapsed",
            url="https://example.org/b",
            check_interval_minutes=TeamPageWatcher.INTERVAL_HOURLY,
            last_checked_date=now - datetime.timedelta(minutes=90),
            enabled=True,
        )
        TeamPageWatcher.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            name="Not Due Yet",
            url="https://example.org/c",
            check_interval_minutes=TeamPageWatcher.INTERVAL_HOURLY,
            last_checked_date=now - datetime.timedelta(minutes=10),
            enabled=True,
        )
        TeamPageWatcher.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            name="Disabled",
            url="https://example.org/d",
            check_interval_minutes=TeamPageWatcher.INTERVAL_HOURLY,
            last_checked_date=None,
            enabled=False,
        )
        # Mark original watcher as recently checked so only due_never and due_elapsed are due.
        TeamPageWatcher.objects.filter(pk=watcher.pk).update(
            last_checked_date=now - datetime.timedelta(minutes=5)
        )
        with patch("apps.team.tasks.CheckTeamPageWatcher.delay") as mock_delay:
            sweep_res = page_watchers.check_due_page_watchers(now=now)
        self.assertEqual(sweep_res["queued"], 2)
        queued_ids = {call.args[0] for call in mock_delay.call_args_list}
        self.assertEqual(queued_ids, {due_never.pk, due_elapsed.pk})


class Test_GoogleAlertsAndTeamOPML(SourcesMixin, TestCase):
    def test_google_alerts_import_and_opml_roundtrip_without_private_leaks(self):
        # Private feed on owner — MUST NEVER appear in team OPML export!
        priv = Feed.objects.create(
            feed_address="https://secret-personal.example.com/rss",
            feed_link="https://secret-personal.example.com/",
            feed_title="OWNER_PRIVATE_FEED_DO_NOT_EXPORT",
            fetched_once=True,
            known_good=True,
        )
        UserSubscription.objects.create(user=self.owner, feed=priv, active=True)

        client = self._client_for(self.rosa)

        # Import Google Alerts RSS URLs (valid + duplicate + invalid mixed).
        ga = client.post(
            reverse("team-imports-google-alerts"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "urls": "\n".join(
                    [
                        "Harbor Policy: https://www.google.com/alerts/feeds/1234567890/111111",
                        "https://www.google.com/alerts/feeds/1234567890/222222",
                        "https://not-google-alerts.example.com/feed.xml",
                    ]
                ),
            },
        ).json()
        self.assertEqual(ga["code"], 1, ga)
        self.assertEqual(ga["result"]["added_count"], 2)
        self.assertEqual(ga["result"]["invalid_count"], 1)

        # Export Team OPML 2.0: authenticated teammate gets valid OPML without owner's private feed.
        exp = client.get(reverse("team-opml-export"), {"team_id": self.team.pk})
        self.assertEqual(exp.status_code, 200)
        xml_text = exp.content.decode("utf-8")
        root = ET.fromstring(xml_text)
        self.assertEqual(root.tag, "opml")
        self.assertIn("https://www.google.com/alerts/feeds/1234567890/111111", xml_text)
        self.assertNotIn("OWNER_PRIVATE_FEED_DO_NOT_EXPORT", xml_text)

        # Unauthenticated OPML export refused with 403.
        self.assertEqual(
            Client().get(reverse("team-opml-export"), {"team_id": self.team.pk}).status_code, 403
        )

        # Import OPML with nested subfolder into City Hall.
        opml_in = """<?xml version="1.0" encoding="UTF-8"?>
        <opml version="2.0"><head><title>Import</title></head><body>
          <outline text="Transit Agencies" title="Transit Agencies">
            <outline type="rss" text="Metro Alerts" xmlUrl="https://example.org/metro.rss" />
            <outline type="rss" text="Ferry Bulletins" xmlUrl="https://example.org/ferry.rss" />
          </outline>
        </body></opml>"""
        imp = client.post(
            reverse("team-opml-import"),
            {"team_id": self.team.pk, "folder_id": self.city_hall.pk, "opml_xml": opml_in},
        ).json()
        self.assertEqual(imp["code"], 1, imp)
        self.assertEqual(imp["result"]["folders_created"], 1)
        self.assertEqual(imp["result"]["feeds_added"], 2)
        self.assertTrue(
            TeamFolder.objects.filter(
                team=self.team, parent=self.city_hall, title="Transit Agencies"
            ).exists()
        )

        # XXE / DOCTYPE rejected safely.
        xxe = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><opml><body></body></opml>'
        bad_opml = client.post(
            reverse("team-opml-import"),
            {"team_id": self.team.pk, "opml_xml": xxe},
        ).json()
        self.assertEqual(bad_opml["reason"], "invalid_opml")


class Test_StarterFoldersSuggestionsMediaAndTranscripts(SourcesMixin, TestCase):
    def test_starter_folders_folder_suggestions_media_normalization_and_scoped_transcript_search(self):
        client = self._client_for(self.marta)
        rosa_client = self._client_for(self.rosa)

        # 1. Starter folders list & install.
        packs = client.get(reverse("team-starter-folders"), {"team_id": self.team.pk}).json()["packs"]
        slugs = [p["slug"] for p in packs]
        self.assertIn("security_advisories", slugs)
        self.assertIn("regulators", slugs)
        self.assertIn("tech_press", slugs)

        inst = client.post(
            reverse("team-starter-folders-install"),
            {"team_id": self.team.pk, "pack_slug": "security_advisories"},
        ).json()
        self.assertEqual(inst["code"], 1, inst)
        self.assertGreaterEqual(inst["installed"]["added_count"], 5)
        sec_folder_id = inst["installed"]["folder_id"]

        # 2. Folder-based suggestions exclude sites already in the folder and surface matching PopularFeed items.
        PopularFeed.objects.create(
            feed_url="https://krebsonsecurity.com/feed/",
            feed_type="rss",
            category="Security",
            title="Krebs on Security",
            subscriber_count=5000,
        )
        PopularFeed.objects.create(
            feed_url="https://threatpost.example.org/feed/",
            feed_type="rss",
            category="Security",
            title="Threatpost Extra",
            subscriber_count=4200,
        )
        sug = client.get(
            reverse("team-folders-suggestions"), {"team_id": self.team.pk, "folder_id": sec_folder_id}
        ).json()
        self.assertEqual(sug["code"], 1)
        sug_urls = [s["url"] for s in sug["suggestions"]]
        self.assertIn("https://threatpost.example.org/feed/", sug_urls)
        self.assertNotIn("https://krebsonsecurity.com/feed/", sug_urls)

        # 3. Reddit, YouTube, and Podcast URL normalization.
        rd = client.post(
            reverse("team-sources-add-media"),
            {"team_id": self.team.pk, "folder_id": self.city_hall.pk, "url": "r/netsec"},
        ).json()["source"]
        self.assertEqual(rd["source_kind"], "reddit")
        self.assertEqual(rd["feed_address"], "https://www.reddit.com/r/netsec/.rss")

        yt = client.post(
            reverse("team-sources-add-media"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "url": "https://www.youtube.com/channel/UC_x5XG1OV2P6uZZ5FSM9Ttw",
            },
        ).json()["source"]
        self.assertEqual(yt["source_kind"], "youtube")
        self.assertEqual(
            yt["feed_address"], "https://www.youtube.com/feeds/videos.xml?channel_id=UC_x5XG1OV2P6uZZ5FSM9Ttw"
        )

        # 4. Team-searchable transcripts respect folder visibility (rosa cannot see `competitors`!).
        # Marta sees BOTH `city_hall` (self.city) and `competitors` (self.rival); rosa sees ONLY `city_hall`.
        tr_public = client.post(
            reverse("team-transcripts-transcribe"),
            {
                "team_id": self.team.pk,
                "story_hash": "%s:ep01" % self.city.pk,
                "feed_id": self.city.pk,
                "story_title": "Harbor Podcast Episode 1",
                "media_kind": "podcast",
                "duration_seconds": "900",
                "segments_json": '[{"start": 134, "text": "The port authority approved zero-emission cranes."}]',
            },
        ).json()
        self.assertEqual(tr_public["code"], 1, tr_public)

        tr_restricted = client.post(
            reverse("team-transcripts-transcribe"),
            {
                "team_id": self.team.pk,
                "story_hash": "%s:vid99" % self.rival.pk,
                "feed_id": self.rival.pk,
                "story_title": "Competitor Earnings Video",
                "media_kind": "video",
                "transcript_text": "Competitor CEO discusses zero-emission cranes in Q4.",
            },
        ).json()
        self.assertEqual(tr_restricted["code"], 1, tr_restricted)

        # Marta searches "zero-emission cranes" -> sees BOTH transcripts with formatted timestamp 02:14.
        marta_hits = client.get(
            reverse("team-transcripts-search"), {"team_id": self.team.pk, "q": "zero-emission cranes"}
        ).json()["results"]
        self.assertEqual(len(marta_hits), 2)
        ep_hit = next(h for h in marta_hits if h["story_hash"] == "%s:ep01" % self.city.pk)
        self.assertEqual(ep_hit["matched_timestamp"], "02:14")

        # Rosa searches the exact same phrase -> sees ONLY the `city_hall` transcript, NEVER `competitors`!
        rosa_hits = rosa_client.get(
            reverse("team-transcripts-search"), {"team_id": self.team.pk, "q": "zero-emission cranes"}
        ).json()["results"]
        self.assertEqual(len(rosa_hits), 1)
        self.assertEqual(rosa_hits[0]["story_hash"], "%s:ep01" % self.city.pk)

    @override_settings(OPENAI_API_KEY="sk-test-whisper")
    def test_media_transcription_queues_celery_enforces_daily_limit_and_caps_stream(self):
        quota_key = media_sources._daily_transcription_key(self.team)
        r = media_sources._redis()
        r.delete(quota_key)
        self.addCleanup(lambda: r.delete(quota_key))

        marta_member = TeamMember.objects.select_related("team", "user").get(team=self.team, user=self.marta)

        # 1. URL-based transcription queues TranscribeTeamMedia instead of blocking the web request.
        with (
            patch("apps.team.media_sources.validate_public_url", return_value="https://example.org/ep99.mp3"),
            patch("apps.team.tasks.TranscribeTeamMedia.delay") as mock_delay,
        ):
            queued, err = media_sources.save_or_transcribe_story(
                marta_member,
                "%s:ep99" % self.city.pk,
                feed_id=self.city.pk,
                story_title="Async Episode",
                media_url="https://example.org/ep99.mp3",
            )
            self.assertIsNone(err)
            self.assertTrue(queued["queued"])
            self.assertEqual(queued["status"], "queued")
            mock_delay.assert_called_once()
            self.assertEqual(mock_delay.call_args.kwargs["media_url"], "https://example.org/ep99.mp3")

            # 2. Exceeding DAILY_TRANSCRIPTION_LIMIT refuses further requests with transcription_limit.
            r.set(quota_key, media_sources.DAILY_TRANSCRIPTION_LIMIT, ex=3600)
            over, over_err = media_sources.queue_transcription(
                marta_member,
                "%s:ep100" % self.city.pk,
                feed_id=self.city.pk,
                media_url="https://example.org/ep100.mp3",
            )
            self.assertIsNone(over)
            self.assertEqual(over_err, "transcription_limit")
            self.assertEqual(mock_delay.call_count, 1)

        # 3. Worker helper run_transcription streams via safe_requests_get capped at MAX_MEDIA_BYTES (20 MB).
        captured_size = {}

        class FakeAudioResp:
            closed = False

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.closed = True

            def raise_for_status(self):
                return None

            def iter_content(self, chunk_size=65536):
                # Yield 25 MB total; reader must stop at MAX_MEDIA_BYTES (20 MB).
                for _ in range(25):
                    yield b"\x00" * (1024 * 1024)

        fake_transcription = MagicMock(
            text="Transcribed harbor update.",
            duration=120,
            segments=[{"start": 5.0, "text": "Transcribed harbor update."}],
        )

        def fake_create(**kwargs):
            captured_size["bytes"] = len(kwargs["file"].read())
            return fake_transcription

        fake_client = MagicMock()
        fake_client.audio.transcriptions.create.side_effect = fake_create
        fake_resp = FakeAudioResp()

        with (
            patch("apps.team.media_sources.safe_requests_get", return_value=fake_resp) as mock_get,
            patch("openai.OpenAI", return_value=fake_client),
            patch("apps.team.media_sources.LLMCostTracker.record_usage") as mock_cost,
        ):
            tr_data = media_sources.run_transcription(
                team_id=self.team.pk,
                actor_id=self.marta.pk,
                story_hash="%s:ep99" % self.city.pk,
                feed_id=self.city.pk,
                story_title="Async Episode",
                media_url="https://example.org/ep99.mp3",
            )
        mock_get.assert_called_once()
        self.assertTrue(mock_get.call_args.kwargs.get("stream"))
        self.assertTrue(fake_resp.closed)
        self.assertEqual(captured_size["bytes"], media_sources.MAX_MEDIA_BYTES)
        self.assertIsNotNone(tr_data)
        self.assertEqual(tr_data["transcript_text"], "Transcribed harbor update.")
        self.assertTrue(
            TeamStoryTranscript.objects.filter(team=self.team, story_hash="%s:ep99" % self.city.pk).exists()
        )
        mock_cost.assert_called_once()

        # 4. SSRF redirect blocked inside run_transcription does not invoke OpenAI.
        with (
            patch("apps.team.media_sources.safe_requests_get", side_effect=UnsafeUrlError("private ip")),
            patch("openai.OpenAI") as mock_openai,
        ):
            blocked = media_sources.run_transcription(
                team_id=self.team.pk,
                actor_id=self.marta.pk,
                story_hash="%s:ep101" % self.city.pk,
                feed_id=self.city.pk,
                media_url="https://example.org/redirect-internal.mp3",
            )
        self.assertIsNone(blocked)
        mock_openai.assert_not_called()
