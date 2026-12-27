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
import uuid
from unittest.mock import MagicMock, patch

import requests
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.rss_feeds.models import MStory
from apps.team import api_keys, connectors
from apps.team.channel_providers import post_provider_message
from apps.team.models import (
    TeamAPIKey,
    TeamAutomationHook,
    TeamChannel,
    TeamConnector,
    TeamConnectorPush,
    TeamFolderMember,
    TeamMember,
    TeamSchedule,
    TeamShift,
    TeamTimeOff,
)
from apps.team.story_comments import MTeamComment
from apps.team.story_state import MTeamStory
from apps.team.test_team_channels import KEY_A
from apps.team.test_team_notify_send import NotifySendMixin
from utils.url_safety import UnsafeUrlError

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
        MTeamComment.objects(team_id=self.team.pk).delete()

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

    def test_audience_visibility_enforced_for_session_unscoped_keys_and_key_creation(self):
        rosa_client = self._client_for(self.rosa)
        marta_client = self._client_for(self.marta)
        anon = Client()

        city_story = self._create_story(self.city, "Public City Update", "<p>Everyone sees this</p>", 10)
        rival_story = self._create_story(
            self.rival, "Confidential Competitor Memo", "<p>Secret rival scoop</p>", 11
        )

        # 1. Teammate outside `competitors` audience (rosa) gets nothing from /stories or /search.
        rosa_stories = rosa_client.get(reverse("team-api-v1-stories"), {"team_id": self.team.pk}).json()
        self.assertEqual(rosa_stories["code"], 1, rosa_stories)
        rosa_hashes = [s["story_hash"] for s in rosa_stories["stories"]]
        self.assertIn(city_story.story_hash, rosa_hashes)
        self.assertNotIn(rival_story.story_hash, rosa_hashes)

        rosa_comp = rosa_client.get(
            reverse("team-api-v1-stories"), {"team_id": self.team.pk, "folder_id": self.competitors.pk}
        ).json()
        self.assertEqual(rosa_comp["code"], -1)
        self.assertEqual(rosa_comp["reason"], "folder_not_in_scope")

        rosa_search = rosa_client.get(
            reverse("team-api-v1-search"), {"team_id": self.team.pk, "q": "Confidential"}
        ).json()
        self.assertEqual(rosa_search["code"], 1)
        self.assertEqual(rosa_search["results"], [])

        # Direct session-scoped helpers respect `user_id`: rosa cannot see `competitors`, marta can.
        rosa_rows, err = api_keys.fetch_scoped_stories(self.team, user_id=self.rosa.pk)
        self.assertIsNone(err)
        self.assertNotIn(rival_story.story_hash, [r["story_hash"] for r in rosa_rows])
        marta_rows, err = api_keys.fetch_scoped_stories(self.team, user_id=self.marta.pk)
        self.assertIsNone(err)
        self.assertIn(rival_story.story_hash, [r["story_hash"] for r in marta_rows])
        rosa_hits, _ = api_keys.search_scoped_archive(self.team, None, "Confidential", user_id=self.rosa.pk)
        self.assertEqual(rosa_hits, [])
        marta_hits, _ = api_keys.search_scoped_archive(self.team, None, "Confidential", user_id=self.marta.pk)
        self.assertEqual([h["story_hash"] for h in marta_hits], [rival_story.story_hash])

        # 2. rosa cannot create an API key scoped to `competitors`.
        bad_key = rosa_client.post(
            reverse("team-integrations-api-key-create"),
            {
                "team_id": self.team.pk,
                "name": "Sneaky Key",
                "scopes[]": ["read"],
                "folder_ids[]": [str(self.competitors.pk)],
            },
        ).json()
        self.assertEqual(bad_key["code"], -1)
        self.assertEqual(bad_key["reason"], "folder_not_in_scope")

        # 3. Unscoped Team API key (even created by marta, who sees `competitors`) ONLY accesses
        #    everyone-visible folders and excludes audience-restricted folders.
        unscoped = marta_client.post(
            reverse("team-integrations-api-key-create"),
            {"team_id": self.team.pk, "name": "Unscoped Key", "scopes[]": ["read"]},
        ).json()
        self.assertEqual(unscoped["code"], 1, unscoped)
        unscoped_hdr = {"HTTP_AUTHORIZATION": "Bearer %s" % unscoped["raw_key"]}

        u_folders = anon.get(reverse("team-api-v1-folders"), **unscoped_hdr).json()
        self.assertEqual(u_folders["code"], 1)
        u_fids = [f["folder_id"] for f in u_folders["folders"]]
        self.assertIn(self.city_hall.pk, u_fids)
        self.assertNotIn(self.competitors.pk, u_fids)

        u_stories = anon.get(reverse("team-api-v1-stories"), **unscoped_hdr).json()
        self.assertIn(city_story.story_hash, [s["story_hash"] for s in u_stories["stories"]])
        self.assertNotIn(rival_story.story_hash, [s["story_hash"] for s in u_stories["stories"]])

        u_search = anon.get(reverse("team-api-v1-search"), {"q": "Confidential"}, **unscoped_hdr).json()
        self.assertEqual(u_search["results"], [])

        # 4. Key explicitly scoped by marta to `competitors` CAN access `competitors`.
        scoped_comp = marta_client.post(
            reverse("team-integrations-api-key-create"),
            {
                "team_id": self.team.pk,
                "name": "Competitors Key",
                "scopes[]": ["read"],
                "folder_ids[]": [str(self.competitors.pk)],
            },
        ).json()
        self.assertEqual(scoped_comp["code"], 1, scoped_comp)
        comp_hdr = {"HTTP_AUTHORIZATION": "Bearer %s" % scoped_comp["raw_key"]}
        c_stories = anon.get(reverse("team-api-v1-stories"), **comp_hdr).json()
        self.assertEqual([s["story_hash"] for s in c_stories["stories"]], [rival_story.story_hash])

    def test_triage_comment_action_succeeds_for_active_actor_and_refuses_removed_creator(self):
        marta_client = self._client_for(self.marta)
        rosa_client = self._client_for(self.rosa)
        anon = Client()
        city_story = self._create_story(self.city, "Budget Hearing", "<p>Hearing notes</p>", 20)

        # Valid comment via triage-scoped Team API key whose creator (marta) holds an active seat.
        r_marta = marta_client.post(
            reverse("team-integrations-api-key-create"),
            {"team_id": self.team.pk, "name": "Marta Triage Bot", "scopes[]": ["triage"]},
        ).json()
        self.assertEqual(r_marta["code"], 1, r_marta)
        marta_hdr = {"HTTP_AUTHORIZATION": "Bearer %s" % r_marta["raw_key"]}

        commented = anon.post(
            reverse("team-api-v1-triage"),
            {
                "story_hash": city_story.story_hash,
                "action": "comment",
                "comment": "Assigning to transit desk.",
            },
            **marta_hdr,
        ).json()
        self.assertEqual(commented["code"], 1, commented)
        self.assertEqual(commented["action"], "comment")
        self.assertEqual(commented["triage"]["comments_count"], 1)
        self.assertEqual(commented["comment"]["text"], "Assigning to transit desk.")
        self.assertEqual(
            MTeamComment.objects(team_id=self.team.pk, story_hash=city_story.story_hash).count(), 1
        )

        # Key whose creator (rosa) has been removed from the team is refused `action=comment`.
        r_rosa = rosa_client.post(
            reverse("team-integrations-api-key-create"),
            {"team_id": self.team.pk, "name": "Rosa Triage Bot", "scopes[]": ["triage"]},
        ).json()
        self.assertEqual(r_rosa["code"], 1, r_rosa)
        rosa_hdr = {"HTTP_AUTHORIZATION": "Bearer %s" % r_rosa["raw_key"]}
        TeamMember.objects.filter(team=self.team, user=self.rosa).update(status=TeamMember.STATUS_REMOVED)

        denied = anon.post(
            reverse("team-api-v1-triage"),
            {
                "story_hash": city_story.story_hash,
                "action": "comment",
                "comment": "Should not post after removal",
            },
            **rosa_hdr,
        ).json()
        self.assertEqual(denied["code"], -1)
        self.assertEqual(denied["reason"], "not_teammate")
        self.assertEqual(
            MTeamComment.objects(team_id=self.team.pk, story_hash=city_story.story_hash).count(), 1
        )

    def test_coverage_endpoint_returns_on_duty_rotation_teammate_and_respects_time_off(self):
        marta_client = self._client_for(self.marta)
        anon = Client()

        # Assign marta and rosa to `city_hall` and set up a 7-day rotation anchored yesterday (marta's turn).
        TeamFolderMember.objects.get_or_create(
            team_folder=self.city_hall, user=self.marta, kind=TeamFolderMember.KIND_ASSIGNED
        )
        TeamFolderMember.objects.get_or_create(
            team_folder=self.city_hall, user=self.rosa, kind=TeamFolderMember.KIND_ASSIGNED
        )
        TeamSchedule.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            kind=TeamSchedule.KIND_ROTATION,
            timezone="UTC",
            turn_days=7,
            turn_minute=0,
            turn_anchor=datetime.date.today() - datetime.timedelta(days=1),
            turn_order=[self.marta.pk, self.rosa.pk],
            per_turn=1,
        )
        self.team.schedules_since = datetime.datetime.utcnow()
        self.team.save(update_fields=["schedules_since"])

        r_key = marta_client.post(
            reverse("team-integrations-api-key-create"),
            {
                "team_id": self.team.pk,
                "name": "Coverage Bot",
                "scopes[]": ["read"],
                "folder_ids[]": [str(self.city_hall.pk)],
            },
        ).json()
        hdr = {"HTTP_AUTHORIZATION": "Bearer %s" % r_key["raw_key"]}

        cov = anon.get(reverse("team-api-v1-coverage"), **hdr).json()
        self.assertEqual(cov["code"], 1, cov)
        city_cov = next(f for f in cov["folders"] if f["folder_id"] == self.city_hall.pk)
        self.assertTrue(city_cov["has_schedule"])
        self.assertEqual([u["user_id"] for u in city_cov["on_duty"]], [self.marta.pk])

        # When marta is on active Time off with rosa covering `city_hall`, rosa is returned on duty.
        TeamTimeOff.objects.create(
            team=self.team,
            user=self.marta,
            starts=datetime.date.today() - datetime.timedelta(days=1),
            ends=datetime.date.today() + datetime.timedelta(days=2),
            covers={str(self.city_hall.pk): self.rosa.pk},
            started_date=datetime.datetime.utcnow(),
        )
        cov_off = anon.get(reverse("team-api-v1-coverage"), **hdr).json()
        self.assertEqual(cov_off["code"], 1, cov_off)
        city_cov_off = next(f for f in cov_off["folders"] if f["folder_id"] == self.city_hall.pk)
        self.assertEqual([u["user_id"] for u in city_cov_off["on_duty"]], [self.rosa.pk])
        self.assertEqual([u["user_id"] for u in city_cov_off["effective_assignees"]], [self.rosa.pk])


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
        mock_resp = MagicMock(status_code=200, is_redirect=False)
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
        with patch("apps.team.connectors.safe_requests_request", return_value=mock_resp) as mock_post:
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
        self.assertEqual(mock_post.call_args.args[0], "POST")
        self.assertFalse(mock_post.call_args.kwargs["allow_redirects"])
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
        with patch("apps.team.connectors.safe_requests_request", return_value=mock_resp):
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

    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_connector_push_blocks_ssrf_redirects_and_sanitizes_errors(self):
        rosa_client = self._client_for(self.rosa)
        city_story = self._create_story(self.city, "SSRF Guard Story", "<p>Body</p>", 30)

        with patch("apps.team.connectors.validate_public_url"):
            saved = rosa_client.post(
                reverse("team-integrations-connector-save"),
                {
                    "team_id": self.team.pk,
                    "provider": "jira",
                    "name": "Custom Jira",
                    "config_json": stdlib_json.dumps(
                        {
                            "site_url": "https://jira.example.org",
                            "email": "bot@example.org",
                            "project_key": "OPS",
                        }
                    ),
                    "credentials_json": stdlib_json.dumps({"api_token": "tok_secret_777"}),
                },
            ).json()
        self.assertEqual(saved["code"], 1, saved)
        conn_id = saved["connector"]["id"]

        # 1. DNS rebinding / private IP at dispatch time is blocked before any HTTP request is made.
        with patch(
            "utils.url_safety.validate_public_url",
            side_effect=UnsafeUrlError("Blocked private 169.254.169.254"),
        ), patch("utils.url_safety.requests.request") as mock_raw_req:
            tested = rosa_client.post(
                reverse("team-integrations-connector-test"),
                {"team_id": self.team.pk, "connector_id": conn_id},
            ).json()
        self.assertEqual(tested["code"], 1, tested)
        self.assertFalse(tested["ok"])
        mock_raw_req.assert_not_called()
        self.assertEqual(tested["error"], "Blocked unsafe destination URL")
        self.assertNotIn("169.254.169.254", tested["connector"]["last_error"])

        # 2. 302 redirect is blocked (`allow_redirects=False`) and does not reflect internal body.
        redir_resp = MagicMock(
            status_code=302,
            is_redirect=True,
            text="SECRET_METADATA_CREDS",
            headers={"Location": "http://169.254.169.254/latest/meta-data/"},
        )
        with patch("apps.team.connectors.safe_requests_request", return_value=redir_resp) as mock_req:
            r_redir = rosa_client.post(
                reverse("team-integrations-connector-test"),
                {"team_id": self.team.pk, "connector_id": conn_id},
            ).json()
        self.assertFalse(r_redir["ok"])
        self.assertFalse(mock_req.call_args.kwargs["allow_redirects"])
        self.assertEqual(r_redir["error"], "Redirect blocked (HTTP 302)")
        self.assertNotIn("SECRET_METADATA_CREDS", r_redir["connector"]["last_error"])

        # 3. Non-2xx response body is NOT reflected into `last_error` or push history error.
        err_resp = MagicMock(status_code=500, is_redirect=False, text="INTERNAL CONSUL BODY 10.0.0.8")
        with patch("apps.team.connectors.safe_requests_request", return_value=err_resp):
            pushed = rosa_client.post(
                reverse("team-integrations-connector-push"),
                {
                    "team_id": self.team.pk,
                    "connector_id": conn_id,
                    "story_hash": city_story.story_hash,
                },
            ).json()
        self.assertEqual(pushed["code"], -1)
        conn_obj = TeamConnector.objects.get(pk=conn_id)
        self.assertEqual(conn_obj.last_error, "HTTP 500")
        self.assertNotIn("CONSUL", conn_obj.last_error)
        push_obj = TeamConnectorPush.objects.filter(connector_id=conn_id).latest("pk")
        self.assertEqual(push_obj.error, "HTTP 500")
        self.assertNotIn("10.0.0.8", push_obj.error)

        # 4. Connection exception details (e.g. URL/query creds/internal IP) are not leaked.
        with patch(
            "apps.team.connectors.safe_requests_request",
            side_effect=requests.ConnectionError("https://10.0.0.2/?token=tok_secret_777 refused"),
        ):
            r_exc = rosa_client.post(
                reverse("team-integrations-connector-test"),
                {"team_id": self.team.pk, "connector_id": conn_id},
            ).json()
        self.assertFalse(r_exc["ok"])
        self.assertEqual(r_exc["error"], "Connection error (ConnectionError)")
        self.assertNotIn("tok_secret_777", r_exc["connector"]["last_error"])
        self.assertNotIn("10.0.0.2", r_exc["connector"]["last_error"])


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
            "apps.team.api_keys.safe_requests_request",
            return_value=MagicMock(status_code=200, is_redirect=False),
        ) as mock_hook_post:
            sent = api_keys.dispatch_automation_hooks(
                self.team,
                "new_story",
                {"story_title": "Webhook Trigger Headline"},
                folder_id=self.city_hall.pk,
            )
        self.assertEqual(sent, 1)
        mock_hook_post.assert_called_once()
        self.assertEqual(mock_hook_post.call_args.args[0], "POST")
        self.assertFalse(mock_hook_post.call_args.kwargs["allow_redirects"])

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

    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_automation_hook_dispatch_blocks_ssrf_redirects_sanitizes_errors_and_dedups(self):
        rosa_client = self._client_for(self.rosa)
        anon = Client()
        r_write = rosa_client.post(
            reverse("team-integrations-api-key-create"),
            {"team_id": self.team.pk, "name": "Hook SSRF Key", "scopes[]": ["write"]},
        ).json()
        hdr = {"HTTP_AUTHORIZATION": "Bearer %s" % r_write["raw_key"]}

        secret_hook_url = "https://hooks.example.org/zapier/secret-token-999"
        with patch("apps.team.api_keys.validate_public_url"):
            sub = anon.post(
                reverse("team-integrations-hook-subscribe"),
                {
                    "platform": "zapier",
                    "event": "new_story",
                    "target_url": secret_hook_url,
                    "folder_id": self.city_hall.pk,
                },
                **hdr,
            ).json()
        self.assertEqual(sub["code"], 1, sub)
        hook_id = sub["hook"]["id"]

        # 1. DNS rebinding / private IP at dispatch time is blocked before any HTTP call.
        with patch(
            "utils.url_safety.validate_public_url",
            side_effect=UnsafeUrlError("Blocked 10.0.0.1"),
        ), patch("utils.url_safety.requests.request") as mock_raw_req:
            sent_ssrf = api_keys.dispatch_automation_hooks(
                self.team, "new_story", {"story_title": "Test"}, folder_id=self.city_hall.pk
            )
        self.assertEqual(sent_ssrf, 0)
        mock_raw_req.assert_not_called()
        hook = TeamAutomationHook.objects.get(pk=hook_id)
        self.assertEqual(hook.last_error, "Blocked unsafe target URL")
        self.assertNotIn("10.0.0.1", hook.last_error)

        # 2. 307 redirect is not followed (`allow_redirects=False`).
        redir = MagicMock(status_code=307, is_redirect=True)
        with patch("apps.team.api_keys.safe_requests_request", return_value=redir) as mock_req:
            sent_redir = api_keys.dispatch_automation_hooks(
                self.team, "new_story", {"story_title": "Test"}, folder_id=self.city_hall.pk
            )
        self.assertEqual(sent_redir, 0)
        self.assertFalse(mock_req.call_args.kwargs["allow_redirects"])
        hook.refresh_from_db()
        self.assertEqual(hook.last_error, "Redirect blocked (HTTP 307)")

        # 3. ConnectionError never leaks the sealed webhook URL into `last_error`.
        with patch(
            "apps.team.api_keys.safe_requests_request",
            side_effect=requests.ConnectionError("Failed to POST %s" % secret_hook_url),
        ):
            sent_err = api_keys.dispatch_automation_hooks(
                self.team, "new_story", {"story_title": "Test"}, folder_id=self.city_hall.pk
            )
        self.assertEqual(sent_err, 0)
        hook.refresh_from_db()
        self.assertEqual(hook.last_error, "Connection error (ConnectionError)")
        self.assertNotIn("secret-token-999", hook.last_error)

        # 4. Celery-safe invocation by `team_id` int with `dedup_key` is idempotent on retry.
        ok_resp = MagicMock(status_code=200, is_redirect=False)
        dedup_token = "celery-test-%s-%s-%s" % (self.team.pk, hook_id, uuid.uuid4().hex[:12])
        with patch("apps.team.api_keys.safe_requests_request", return_value=ok_resp) as mock_ok:
            first = api_keys.dispatch_automation_hooks(
                self.team.pk,
                "new_story",
                {"story_title": "Delivered Once", "at": datetime.datetime.utcnow()},
                folder_id=self.city_hall.pk,
                dedup_key=dedup_token,
            )
            second = api_keys.dispatch_automation_hooks(
                self.team.pk,
                "new_story",
                {"story_title": "Delivered Once", "at": datetime.datetime.utcnow()},
                folder_id=self.city_hall.pk,
                dedup_key=dedup_token,
            )
        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        mock_ok.assert_called_once()

    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_story_claim_and_flag_enqueue_automation_hooks_task(self):
        """Subscribed REST hooks are queued asynchronously via Celery on claim and flag events."""
        story = self._create_story(self.city, "Hook Trigger Story", idx=201)
        with patch("apps.team.api_keys.validate_public_url"):
            _, err1 = api_keys.subscribe_hook(
                self.team, self.owner, "zapier", "story_claimed", "https://hooks.example.com/claim"
            )
            _, err2 = api_keys.subscribe_hook(
                self.team, self.owner, "zapier", "story_flagged", "https://hooks.example.com/flag"
            )
        self.assertIsNone(err1)
        self.assertIsNone(err2)

        owner_client = self._client_for(self.owner)
        with patch("apps.team.tasks.DispatchTeamAutomationHooks.delay") as mock_delay:
            r_claim = owner_client.post(
                reverse("team-stories-claim"),
                {"story_hash": story.story_hash},
            ).json()
            self.assertEqual(r_claim["code"], 1, r_claim)
            r_flag = owner_client.post(
                reverse("team-stories-must-read"),
                {"story_hash": story.story_hash, "must_read": "1"},
            ).json()
            self.assertEqual(r_flag["code"], 1, r_flag)

        events = [call.args[1] for call in mock_delay.call_args_list]
        self.assertEqual(events, ["story_claimed", "story_flagged"])
