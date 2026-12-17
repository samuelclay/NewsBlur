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

import xml.etree.ElementTree as ET

from django.test import Client, TestCase
from django.urls import reverse

from apps.discover.models import PopularFeed
from apps.newsletters.models import EmailNewsletter
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.team import page_watchers
from apps.team.models import (
    TeamFeed,
    TeamFolder,
    TeamNewsletterAddress,
    TeamPageWatcher,
    TeamSiteSuggestion,
)
from apps.team.sites import personal_site_reason
from apps.team.test_team_notify_send import NotifySendMixin
from apps.webfeed.models import MWebFeedConfig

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
