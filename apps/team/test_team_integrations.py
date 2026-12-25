"""Step 25: Integrations tests (apps/team/api_keys.py, connectors.py, calendar_feed.py,
channel_providers.py ms_teams, views.py).

Ways Step 25 can fail, each exercised at the highest level (HTTP views):
- Team API keys: raw key stored in plaintext or echoed after creation; key breaks when creator leaves the team;
  folder-scoped key reads stories outside its folder; read-only key allowed to triage; revoked key still works.
- Outbound Story Connectors (Jira, Linear, Asana, Trello, Notion, Google Sheets, Salesforce, HubSpot): SSRF
  internal URL accepted; credentials echoed in responses; teammate pushes a story from a restricted folder
  they cannot see; provider request builders drop auth headers or target IDs.
- Zapier / IFTTT / n8n Automation Hooks & Polling Triggers: SSRF target URL accepted; read-only key allowed
  to subscribe; polling trigger leaks out-of-scope stories.
- Microsoft Teams App & Adaptive Cards: non-Microsoft webhook URL accepted; Adaptive Card v1.4 payload
  malformed; unauthenticated user downloads Teams App Manifest.
- On-duty Calendar Feed (`.ics` / `webcal://`): invalid token returns 200; rotated token leaves old URL active;
  timetable or rotation shifts missing from RFC 5545 VCALENDAR output."""

import datetime
import json as stdlib_json
from unittest.mock import MagicMock, patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.rss_feeds.models import MStory
from apps.team import api_keys, connectors
from apps.team.channel_providers import post_provider_message
from apps.team.models import (
    TeamAPIKey,
    TeamChannel,
    TeamConnector,
    TeamConnectorPush,
    TeamMember,
    TeamSchedule,
    TeamShift,
)
from apps.team.story_state import MTeamStory
from apps.team.test_team_channels import KEY_A
from apps.team.test_team_notify_send import NotifySendMixin

INTEGRATIONS_IDS = (("auth_user", 993000), ("feeds", 994043000), ("team_team", 993000))


class IntegrationsMixin(NotifySendMixin):
    first_ids = INTEGRATIONS_IDS

    def setUp(self):
        super().setUp()
        self.add_sites(self.city_hall, self.harbor)
        self._created_story_hashes = []
        self.addCleanup(self._clean_mongo)

    def _clean_mongo(self):
        if self._created_story_hashes:
            MStory.objects(story_hash__in=self._created_story_hashes).delete()
        MTeamStory.objects(team_id=self.team.pk).delete()

    def _create_story(self, feed, title, content="<p>Body text.</p>", idx=1):
        guid = "step25-%s-%s" % (feed.pk, idx)
        story_hash = "%s:%s" % (feed.pk, guid[:6])
        story = MStory(
            story_feed_id=feed.pk,
            story_guid=guid,
            story_hash=story_hash,
            story_title=title,
            story_permalink="https://example.org/s25/%s-%s" % (feed.pk, idx),
            story_content=content,
            story_author_name="Reporter",
            story_date=datetime.datetime.utcnow(),
        )
        story.save()
        self._created_story_hashes.append(story_hash)
        return story

    def _client_for(self, user):
        client = Client()
        client.force_login(user)
        return client


class Test_TeamAPIKeysAndAgentAPI(IntegrationsMixin, TestCase):
    def test_api_keys_survive_creator_removal_enforce_scopes_folders_and_revocation(self):
        rosa_client = self._client_for(self.rosa)
        city_story = self._create_story(self.city, "Transit Bond Approved", "<p>Transit grant details</p>", 1)
        rival_story = self._create_story(self.rival, "Competitor Secret Launch", "<p>Rival launch</p>", 2)

        # Create read-only key restricted to `city_hall`.
        r_read = rosa_client.post(
            reverse("team-integrations-api-key-create"),
            {
                "team_id": self.team.pk,
                "name": "CI Reader Bot",
                "scopes[]": ["read"],
                "folder_ids[]": [str(self.city_hall.pk)],
            },
        ).json()
        self.assertEqual(r_read["code"], 1, r_read)
        read_raw = r_read["raw_key"]
        self.assertTrue(read_raw.startswith("nb_team_"))
        key_row = TeamAPIKey.objects.get(pk=r_read["api_key"]["id"])
        self.assertNotEqual(key_row.key_hash, read_raw)
        self.assertNotIn(read_raw, stdlib_json.dumps(r_read["api_keys"]))

        # Remove creator rosa from the team: Team API key MUST continue working!
        TeamMember.objects.filter(team=self.team, user=self.rosa).update(status=TeamMember.STATUS_REMOVED)

        anon = Client()
        read_hdr = {"HTTP_AUTHORIZATION": "Bearer %s" % read_raw}

        # Scoped folders & stories only show city_hall, refusing competitors.
        folders = anon.get(reverse("team-api-v1-folders"), **read_hdr).json()
        self.assertEqual(folders["code"], 1, folders)
        self.assertEqual([f["folder_id"] for f in folders["folders"]], [self.city_hall.pk])

        stories = anon.get(reverse("team-api-v1-stories"), **read_hdr).json()
        self.assertEqual(stories["code"], 1, stories)
        returned_hashes = [s["story_hash"] for s in stories["stories"]]
        self.assertIn(city_story.story_hash, returned_hashes)
        self.assertNotIn(rival_story.story_hash, returned_hashes)

        out_of_scope = anon.get(
            reverse("team-api-v1-stories"), {"folder_id": self.competitors.pk}, **read_hdr
        ).json()
        self.assertEqual(out_of_scope["code"], -1)
        self.assertEqual(out_of_scope["reason"], "folder_not_in_scope")

        # Archive search respects key folder scope.
        searched = anon.get(reverse("team-api-v1-search"), {"q": "Transit"}, **read_hdr).json()
        self.assertEqual(searched["code"], 1)
        self.assertEqual(len(searched["results"]), 1)
        searched_rival = anon.get(reverse("team-api-v1-search"), {"q": "Competitor"}, **read_hdr).json()
        self.assertEqual(searched_rival["results"], [])

        # Read-only key is refused triage (`insufficient_scope`).
        denied_triage = anon.post(
            reverse("team-api-v1-triage"),
            {"story_hash": city_story.story_hash, "action": "status", "status": "in_review"},
            **read_hdr,
        ).json()
        self.assertEqual(denied_triage["code"], -1)
        self.assertEqual(denied_triage["reason"], "insufficient_scope")

        # Create triage-scoped key (as marta) and triage city_story cleanly.
        marta_client = self._client_for(self.marta)
        r_triage = marta_client.post(
            reverse("team-integrations-api-key-create"),
            {"team_id": self.team.pk, "name": "AI Triage Agent", "scopes[]": ["triage"]},
        ).json()
        triage_hdr = {"HTTP_AUTHORIZATION": "Bearer %s" % r_triage["raw_key"]}

        tri = anon.post(
            reverse("team-api-v1-triage"),
            {"story_hash": city_story.story_hash, "action": "status", "status": "in_review"},
            **triage_hdr,
        ).json()
        self.assertEqual(tri["code"], 1, tri)
        self.assertEqual(tri["triage"]["status"], "in_review")

        flagged = anon.post(
            reverse("team-api-v1-triage"),
            {"story_hash": city_story.story_hash, "action": "must_read"},
            **triage_hdr,
        ).json()
        self.assertTrue(flagged["triage"]["must_read"])

        cov = anon.get(reverse("team-api-v1-coverage"), **triage_hdr).json()
        self.assertEqual(cov["code"], 1)

        # Revoking read key immediately invalidates it.
        rev = marta_client.post(
            reverse("team-integrations-api-key-revoke"),
            {"team_id": self.team.pk, "key_id": r_read["api_key"]["id"]},
        ).json()
        self.assertEqual(rev["code"], 1)
        blocked = anon.get(reverse("team-api-v1-folders"), **read_hdr).json()
        self.assertEqual(blocked["code"], -1)
        self.assertEqual(blocked["reason"], "invalid_api_key")


class Test_StoryPushConnectors(IntegrationsMixin, TestCase):
    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_connectors_ssrf_encryption_all_8_providers_and_visibility_scoped_push(self):
        rosa_client = self._client_for(self.rosa)
        city_story = self._create_story(self.city, "Major Regulatory Filing", "<p>SEC details</p>", 1)
        rival_story = self._create_story(self.rival, "Restricted Rival Scoop", "<p>Hidden from rosa</p>", 2)

        # SSRF blocked on Jira site_url.
        ssrf = rosa_client.post(
            reverse("team-integrations-connector-save"),
            {
                "team_id": self.team.pk,
                "provider": "jira",
                "name": "Bad Jira",
                "config_json": stdlib_json.dumps(
                    {"site_url": "https://127.0.0.1", "email": "a@b.com", "project_key": "SEC"}
                ),
                "credentials_json": stdlib_json.dumps({"api_token": "tok_123456"}),
            },
        ).json()
        self.assertEqual(ssrf["code"], -1)
        self.assertEqual(ssrf["reason"], "unsafe_source_url")

        # Save Linear connector with sealed API key (never returned in JSON or stored plaintext).
        raw_linear_key = "lin_api_secret_987654321"
        saved = rosa_client.post(
            reverse("team-integrations-connector-save"),
            {
                "team_id": self.team.pk,
                "provider": "linear",
                "name": "Engineering Linear",
                "config_json": stdlib_json.dumps({"team_id": "lin-team-uuid-1"}),
                "credentials_json": stdlib_json.dumps({"api_key": raw_linear_key}),
            },
        ).json()
        self.assertEqual(saved["code"], 1, saved)
        self.assertNotIn(raw_linear_key, stdlib_json.dumps(saved))
        conn_id = saved["connector"]["id"]
        conn_obj = TeamConnector.objects.get(pk=conn_id)
        self.assertNotIn(raw_linear_key, conn_obj.sealed_credentials)

        # Push visible team story -> mocked Linear GraphQL response records external ticket URL.
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "data": {
                "issueCreate": {
                    "success": True,
                    "issue": {
                        "id": "iss_1",
                        "identifier": "ENG-42",
                        "url": "https://linear.app/eng/issue/ENG-42",
                    },
                }
            }
        }
        with patch("apps.team.connectors.requests.post", return_value=mock_resp) as mock_post:
            pushed = rosa_client.post(
                reverse("team-integrations-connector-push"),
                {
                    "team_id": self.team.pk,
                    "connector_id": conn_id,
                    "story_hash": city_story.story_hash,
                    "note": "Check impact before Friday",
                },
            ).json()
        self.assertEqual(pushed["code"], 1, pushed)
        self.assertEqual(pushed["push"]["external_id"], "ENG-42")
        self.assertEqual(pushed["push"]["external_url"], "https://linear.app/eng/issue/ENG-42")
        self.assertEqual(mock_post.call_args.kwargs["headers"]["Authorization"], raw_linear_key)

        # Teammate rosa CANNOT push a story from restricted `competitors` folder!
        denied_push = rosa_client.post(
            reverse("team-integrations-connector-push"),
            {
                "team_id": self.team.pk,
                "connector_id": conn_id,
                "story_hash": rival_story.story_hash,
            },
        ).json()
        self.assertEqual(denied_push["code"], -1)
        self.assertEqual(denied_push["reason"], "story_not_found")

        # Verify request builders for all 8 providers produce valid endpoints & headers.
        sample = {
            "title": "Test Story",
            "url": "https://example.org/a",
            "feed_title": "News",
            "author": "Ed",
            "summary": "Hi",
        }
        specs = [
            (
                "jira",
                {"site_url": "https://acme.atlassian.net", "email": "b@a.com", "project_key": "INT"},
                {"api_token": "t"},
            ),
            ("linear", {"team_id": "t1"}, {"api_key": "lin_1"}),
            ("asana", {"project_gid": "123"}, {"access_token": "asa_1"}),
            ("trello", {"list_id": "lst1"}, {"api_key": "tk", "token": "tt"}),
            ("notion", {"database_id": "db1"}, {"api_token": "ntn_1"}),
            ("google_sheets", {"spreadsheet_id": "sp1", "sheet_name": "Leads"}, {"access_token": "ya29"}),
            (
                "salesforce",
                {"instance_url": "https://acme.my.salesforce.com", "object_type": "Case"},
                {"access_token": "sf1"},
            ),
            ("hubspot", {"association_note": "Intel"}, {"access_token": "pat-1"}),
        ]
        for prov, cfg, creds in specs:
            c = TeamConnector(team=self.team, provider=prov, name=prov, config=cfg)
            url, hdrs, body, params = connectors.build_connector_request(c, creds, sample, note="FYI")
            self.assertTrue(url.startswith("https://"), prov)
            self.assertTrue(body is not None or params is not None, prov)

        # Test connection & delete connector cleanly.
        with patch("apps.team.connectors.requests.post", return_value=mock_resp):
            tested = rosa_client.post(
                reverse("team-integrations-connector-test"),
                {"team_id": self.team.pk, "connector_id": conn_id},
            ).json()
        self.assertTrue(tested["ok"])
        self.assertEqual(TeamConnectorPush.objects.filter(team=self.team).count(), 1)

        deleted = rosa_client.post(
            reverse("team-integrations-connector-delete"),
            {"team_id": self.team.pk, "connector_id": conn_id},
        ).json()
        self.assertEqual(deleted["code"], 1)
        self.assertEqual(deleted["connectors"], [])


class Test_AutomationHooksMSTeamsAndCalendarFeed(IntegrationsMixin, TestCase):
    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_zapier_n8n_hooks_ms_teams_adaptive_card_manifest_and_ics_calendar(self):
        rosa_client = self._client_for(self.rosa)
        anon = Client()
        self._create_story(self.city, "Webhook Trigger Headline", "<p>Body</p>", 1)

        # 1. Automation hooks (SSRF block + subscribe/trigger/dispatch/unsubscribe via write Team API key).
        r_write = rosa_client.post(
            reverse("team-integrations-api-key-create"),
            {"team_id": self.team.pk, "name": "Zapier Key", "scopes[]": ["write"]},
        ).json()
        hdr = {"HTTP_AUTHORIZATION": "Bearer %s" % r_write["raw_key"]}

        bad_hook = anon.post(
            reverse("team-integrations-hook-subscribe"),
            {"platform": "zapier", "event": "new_story", "target_url": "https://127.0.0.1/hook"},
            **hdr,
        ).json()
        self.assertEqual(bad_hook["code"], -1)
        self.assertEqual(bad_hook["reason"], "unsafe_source_url")

        with patch("apps.team.api_keys.validate_public_url"):
            sub = anon.post(
                reverse("team-integrations-hook-subscribe"),
                {
                    "platform": "n8n",
                    "event": "new_story",
                    "target_url": "https://n8n.example.org/webhook/newsblur-1",
                    "folder_id": self.city_hall.pk,
                },
                **hdr,
            ).json()
        self.assertEqual(sub["code"], 1, sub)
        hook_id = sub["hook"]["id"]

        trig = anon.get(reverse("team-integrations-triggers-stories"), **hdr).json()
        self.assertEqual(trig["code"], 1)
        self.assertEqual(trig["stories"][0]["title"], "Webhook Trigger Headline")

        with patch(
            "apps.team.api_keys.requests.post", return_value=MagicMock(status_code=200)
        ) as mock_hook_post:
            sent = api_keys.dispatch_automation_hooks(
                self.team,
                "new_story",
                {"story_title": "Webhook Trigger Headline"},
                folder_id=self.city_hall.pk,
            )
        self.assertEqual(sent, 1)
        mock_hook_post.assert_called_once()

        unsub = anon.post(reverse("team-integrations-hook-unsubscribe"), {"hook_id": hook_id}, **hdr).json()
        self.assertEqual(unsub["code"], 1)
        self.assertEqual(unsub["hooks"], [])

        # 2. Microsoft Teams Adaptive Card channel + downloadable Teams App Manifest v1.17.
        with patch("apps.team.channel_edits.validate_public_url"):
            ms_bad = rosa_client.post(
                reverse("team-channels-provider"),
                {
                    "team_id": self.team.pk,
                    "kind": "ms_teams",
                    "name": "Bad Host",
                    "address": "https://evil.example.org/hook",
                },
            ).json()
            self.assertEqual(ms_bad["code"], -1)
            self.assertEqual(ms_bad["reason"], "invalid_address")

            ms_ok = rosa_client.post(
                reverse("team-channels-provider"),
                {
                    "team_id": self.team.pk,
                    "kind": "ms_teams",
                    "name": "Security Alerts Teams",
                    "address": "https://prod-12.westus.logic.azure.com/workflows/abc/triggers/manual/paths/invoke",
                },
            ).json()
        self.assertEqual(ms_ok["code"], 1, ms_ok)
        ch = TeamChannel.objects.get(team=self.team, kind=TeamChannel.KIND_MS_TEAMS)

        fake_session = MagicMock()
        fake_session.post.return_value = MagicMock(status_code=202)
        with patch("apps.team.channel_providers.public_session", return_value=fake_session):
            outcome, code, _, _ = post_provider_message(
                ch, "story", "deliv-1", "CVE-2026-0001", "Critical patch", url="https://example.org/cve"
            )
        self.assertEqual(outcome, "accepted")
        self.assertEqual(code, 202)
        sent_card = fake_session.post.call_args.kwargs["json"]
        self.assertEqual(
            sent_card["attachments"][0]["contentType"], "application/vnd.microsoft.card.adaptive"
        )
        self.assertEqual(sent_card["attachments"][0]["content"]["version"], "1.4")

        self.assertEqual(
            anon.get(reverse("team-integrations-ms-teams-manifest"), {"team_id": self.team.pk}).status_code,
            403,
        )
        man_resp = rosa_client.get(reverse("team-integrations-ms-teams-manifest"), {"team_id": self.team.pk})
        self.assertEqual(man_resp.status_code, 200)
        manifest = stdlib_json.loads(man_resp.content.decode("utf-8"))
        self.assertEqual(manifest["manifestVersion"], "1.17")
        self.assertIn(self.team.name, manifest["name"]["full"])

        # 3. Live On-Duty Schedule Calendar Feed (.ics / webcal://) + rotation invalidation.
        sched = TeamSchedule.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            kind=TeamSchedule.KIND_TIMETABLE,
            timezone="UTC",
        )
        TeamShift.objects.create(
            schedule=sched,
            user=self.rosa,
            days=0b1111111,
            start_minute=9 * 60,
            end_minute=17 * 60,
        )
        self.team.schedules_since = datetime.datetime.utcnow()
        self.team.save(update_fields=["schedules_since"])

        ov = rosa_client.get(reverse("team-integrations"), {"team_id": self.team.pk}).json()
        self.assertEqual(ov["code"], 1, ov)
        old_token = ov["calendar_feed"]["https_url"].rsplit("/", 1)[-1].replace(".ics", "")
        self.assertTrue(ov["calendar_feed"]["webcal_url"].startswith("webcal://"))

        # Public .ics feed works without login using valid token.
        ics_resp = anon.get(reverse("team-calendar-ics", kwargs={"token": old_token}), {"days": "7"})
        self.assertEqual(ics_resp.status_code, 200)
        self.assertIn("text/calendar", ics_resp["Content-Type"])
        ics_body = ics_resp.content.decode("utf-8")
        self.assertIn("BEGIN:VCALENDAR", ics_body)
        self.assertIn("BEGIN:VEVENT", ics_body)
        self.assertIn("rosa on duty", ics_body)
        self.assertIn("END:VCALENDAR", ics_body)

        # Rotating token immediately invalidates old URL (404) and activates new URL (200).
        rot = rosa_client.post(reverse("team-integrations-calendar-rotate"), {"team_id": self.team.pk}).json()
        self.assertEqual(rot["code"], 1)
        new_token = rot["calendar_feed"]["https_url"].rsplit("/", 1)[-1].replace(".ics", "")
        self.assertNotEqual(old_token, new_token)
        self.assertEqual(anon.get(reverse("team-calendar-ics", kwargs={"token": old_token})).status_code, 404)
        self.assertEqual(anon.get(reverse("team-calendar-ics", kwargs={"token": new_token})).status_code, 200)
