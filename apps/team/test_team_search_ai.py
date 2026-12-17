"""Step 22: Search and AI tests (apps/team/prompt_filters.py, folder_ask.py, search_trackers.py,
usage_breakdown.py, ai_keys.py, views.py).

Ways Step 22 can fail, each exercised at the highest level (HTTP views):
- Shared AI prompt filters: saved under the wrong user_id or folder_id (so NewsBlur's classifier scorer misses
  them), non-owner teammate refused, or filters on restricted folders leaked to teammates who can't see them.
- Ask AI across a team folder: fails to cite grounded stories, leaks restricted-folder Q&A history to teammates
  who can't see that folder, or ignores a team's configured BYOK key.
- Team story translation: re-invokes the LLM for a second teammate instead of serving the team cache, or allows
  translating a story in a restricted folder.
- Unified team archive search: misses older stories or team transcripts, leaks private personal feeds, or leaks
  stories from a restricted team folder.
- Shared saved searches & entity trackers: aliases fail word-boundary matching (or false-match substrings),
  or restricted folder scopes leak.
- Pooled AI & Listen usage breakdown: misattributes teammate usage or miscomputes pooled totals / shares.
- Bring Your Own AI Key (BYOK): leaks plaintext or sealed_key in API responses, fails when TEAM_CHANNEL_KEYS
  is absent, or drops the saved key when updating label/enabled."""

import datetime
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.analyzer.models import MClassifierPrompt
from apps.ask_ai.models import MAITranscriptionUsage, MAskAIUsage
from apps.listen.models import MListenUsage
from apps.monitor.models import MLLMCost
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.team import ai_keys
from apps.team.models import TeamAIKey, TeamStoryTranscript
from apps.team.test_team_channels import KEY_A
from apps.team.test_team_notify_send import NotifySendMixin

SEARCH_AI_IDS = (("auth_user", 990000), ("feeds", 994040000), ("team_team", 990000))


class SearchAIMixin(NotifySendMixin):
    first_ids = SEARCH_AI_IDS

    def setUp(self):
        super().setUp()
        self.add_sites(self.city_hall, self.harbor)
        self._created_story_hashes = []
        self._created_user_ids = [self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk]
        self.addCleanup(self._clean_mongo)

    def _clean_mongo(self):
        if self._created_story_hashes:
            MStory.objects(story_hash__in=self._created_story_hashes).delete()
        MClassifierPrompt.objects(user_id__in=self._created_user_ids).delete()
        MAskAIUsage.objects(user_id__in=self._created_user_ids).delete()
        MAITranscriptionUsage.objects(user_id__in=self._created_user_ids).delete()
        MListenUsage.objects(user_id__in=self._created_user_ids).delete()
        MLLMCost.objects(user_id__in=self._created_user_ids).delete()

    def _create_story(self, feed, title, content="<p>Body text.</p>", days_ago=1, idx=1):
        guid = "step22-%s-%s" % (feed.pk, idx)
        story_hash = "%s:%s" % (feed.pk, guid[:6])
        when = datetime.datetime.utcnow() - datetime.timedelta(days=days_ago)
        story = MStory(
            story_feed_id=feed.pk,
            story_guid=guid,
            story_hash=story_hash,
            story_title=title,
            story_permalink="https://example.org/s22/%s-%s" % (feed.pk, idx),
            story_content=content,
            story_author_name="Reporter",
            story_date=when,
        )
        story.save()
        self._created_story_hashes.append(story_hash)
        return story

    def _client_for(self, user):
        client = Client()
        client.force_login(user)
        return client


class Test_SharedPromptFilters(SearchAIMixin, TestCase):
    def test_prompt_filters_stored_under_team_owner_and_scoped_by_folder_visibility(self):
        rosa_client = self._client_for(self.rosa)
        marta_client = self._client_for(self.marta)

        # Flat-team: regular member rosa saves a Focus AI prompt filter on city_hall.
        r1 = rosa_client.post(
            reverse("team-ai-prompts-save"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "prompt": "Highlight municipal bond issuances and transit grants",
                "classifier_type": "focus",
                "include_images": "0",
            },
        ).json()
        self.assertEqual(r1["code"], 1, r1)
        f1_id = r1["filter"]["id"]

        # Verify canonical MClassifierPrompt row under team owner with exact folder_id path.
        doc = MClassifierPrompt.objects(
            user_id=self.owner.pk,
            feed_id=0,
            folder_id="%s - %s" % (self.team.name, self.city_hall.title),
        ).first()
        self.assertIsNotNone(doc)
        self.assertEqual(doc.classifier_type, "focus")

        # Marta saves a Hide filter on restricted `competitors` folder (which rosa cannot see).
        r2 = marta_client.post(
            reverse("team-ai-prompts-save"),
            {
                "team_id": self.team.pk,
                "folder_id": self.competitors.pk,
                "prompt": "Hide routine press releases without pricing changes",
                "classifier_type": "hidden",
            },
        ).json()
        self.assertEqual(r2["code"], 1, r2)
        f2_id = r2["filter"]["id"]

        # Marta sees both filters; rosa sees ONLY city_hall's filter and cannot delete competitors' filter.
        marta_list = marta_client.get(reverse("team-ai-prompts"), {"team_id": self.team.pk}).json()["filters"]
        rosa_list = rosa_client.get(reverse("team-ai-prompts"), {"team_id": self.team.pk}).json()["filters"]
        self.assertEqual(len(marta_list), 2)
        self.assertEqual(len(rosa_list), 1)
        self.assertEqual(rosa_list[0]["id"], f1_id)

        denied = rosa_client.post(
            reverse("team-ai-prompts-delete"), {"team_id": self.team.pk, "filter_id": f2_id}
        ).json()
        self.assertEqual(denied["reason"], "not_found")

        # Rosa deletes her visible city_hall filter cleanly.
        deleted = rosa_client.post(
            reverse("team-ai-prompts-delete"), {"team_id": self.team.pk, "filter_id": f1_id}
        ).json()
        self.assertEqual(deleted["code"], 1)
        self.assertEqual(deleted["filters"], [])


class Test_FolderAskTranslationAndBYOK(SearchAIMixin, TestCase):
    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_byok_write_only_encryption_folder_ask_citations_and_cached_translation(self):
        st_city = self._create_story(
            self.city,
            "Harbor Ferry Electrification Grant Approved",
            content="<p>The transit board approved $40M for electric ferries starting Q3.</p>",
            idx=1,
        )
        st_rival = self._create_story(
            self.rival,
            "Competitor Secret Merger Talks",
            content="<p>Private competitor intelligence for restricted folder.</p>",
            idx=2,
        )

        marta_client = self._client_for(self.marta)
        rosa_client = self._client_for(self.rosa)

        # 1. Save BYOK Anthropic key (flat-team: marta saves it) — NEVER returned in plaintext!
        secret_key = "sk-ant-api03-SUPERSECRETKEY1234567890"
        saved_key = marta_client.post(
            reverse("team-ai-keys-save"),
            {
                "team_id": self.team.pk,
                "provider": "anthropic",
                "api_key": secret_key,
                "label": "Team Anthropic",
                "is_default": "1",
            },
        )
        self.assertEqual(saved_key.json()["code"], 1)
        self.assertNotIn(secret_key, saved_key.content.decode("utf-8"))
        self.assertEqual(saved_key.json()["key"]["key_hint"], "sk-ant...7890")
        self.assertTrue(saved_key.json()["key"]["is_default"])

        # Updating label without re-entering api_key preserves the sealed key!
        upd = marta_client.post(
            reverse("team-ai-keys-save"),
            {"team_id": self.team.pk, "provider": "anthropic", "label": "Primary Claude Key"},
        ).json()
        self.assertEqual(upd["key"]["label"], "Primary Claude Key")
        self.assertEqual(upd["key"]["key_hint"], "sk-ant...7890")

        # Verify resolve_team_llm picks up the team's BYOK key.
        prov, _, resolved_key, used_byok = ai_keys.resolve_team_llm(self.team)
        self.assertEqual(prov, "anthropic")
        self.assertEqual(resolved_key, secret_key)
        self.assertTrue(used_byok)

        # Test Key stores last_test_ok without exposing the key.
        with patch("apps.team.ai_keys._ping_provider_key", return_value=(True, "")):
            tested = rosa_client.post(
                reverse("team-ai-keys-test"), {"team_id": self.team.pk, "provider": "anthropic"}
            ).json()
        self.assertTrue(tested["key"]["last_test_ok"])

        # 2. Ask AI across city_hall folder with mocked LLM -> returns citations & marks used_byok=True.
        with patch(
            "apps.team.ai_keys.call_team_llm",
            return_value=("The board approved $40M for electric ferries [1].", "claude-haiku-4-5", True),
        ):
            ask_resp = rosa_client.post(
                reverse("team-ai-ask-run"),
                {
                    "team_id": self.team.pk,
                    "folder_id": self.city_hall.pk,
                    "question": "What happened with ferry funding this week?",
                    "days": "7",
                },
            ).json()
        self.assertEqual(ask_resp["code"], 1, ask_resp)
        self.assertTrue(ask_resp["ask"]["used_byok"])
        self.assertEqual(len(ask_resp["ask"]["citations"]), 1)
        self.assertEqual(ask_resp["ask"]["citations"][0]["story_hash"], st_city.story_hash)

        # Marta asks on restricted `competitors` folder -> rosa MUST NOT see that Q&A in history!
        with patch(
            "apps.team.ai_keys.call_team_llm",
            return_value=("Secret merger talks reported [1].", "claude-haiku-4-5", True),
        ):
            marta_client.post(
                reverse("team-ai-ask-run"),
                {
                    "team_id": self.team.pk,
                    "folder_id": self.competitors.pk,
                    "question": "Any merger rumors?",
                },
            )
        rosa_hist = rosa_client.get(reverse("team-ai-ask"), {"team_id": self.team.pk}).json()["history"]
        marta_hist = marta_client.get(reverse("team-ai-ask"), {"team_id": self.team.pk}).json()["history"]
        self.assertEqual(len(marta_hist), 2)
        self.assertEqual(len(rosa_hist), 1)

        # 3. Team-cached story translation: marta translates to Spanish (calls LLM once); rosa gets cache hit!
        llm_json = '{"title":"Aprobada subvencion de ferris","body_html":"<p>La junta aprobo $40M.</p>","source_language":"en"}'
        with patch(
            "apps.team.ai_keys.call_team_llm", return_value=(llm_json, "claude-haiku-4-5", True)
        ) as mock_llm:
            t1 = marta_client.post(
                reverse("team-ai-translate-run"),
                {"team_id": self.team.pk, "story_hash": st_city.story_hash, "target_language": "es"},
            ).json()
            self.assertEqual(t1["code"], 1)
            self.assertFalse(t1["cached"])
            self.assertEqual(t1["translation"]["translated_title"], "Aprobada subvencion de ferris")

            t2 = rosa_client.post(
                reverse("team-ai-translate-run"),
                {"team_id": self.team.pk, "story_hash": st_city.story_hash, "target_language": "es"},
            ).json()
            self.assertEqual(t2["code"], 1)
            self.assertTrue(t2["cached"])
            self.assertEqual(mock_llm.call_count, 1)

        # Rosa cannot translate a story in restricted `competitors`.
        denied_tr = rosa_client.post(
            reverse("team-ai-translate-run"),
            {"team_id": self.team.pk, "story_hash": st_rival.story_hash, "target_language": "es"},
        ).json()
        self.assertEqual(denied_tr["reason"], "not_found")

        # Remove BYOK key cleanly.
        rem = rosa_client.post(
            reverse("team-ai-keys-delete"), {"team_id": self.team.pk, "provider": "anthropic"}
        ).json()
        self.assertEqual(rem["code"], 1)
        self.assertEqual(TeamAIKey.objects.filter(team=self.team).count(), 0)

    @override_settings(TEAM_CHANNEL_KEYS=[])
    def test_byok_refuses_cleanly_when_server_encryption_keys_missing(self):
        resp = (
            self._client_for(self.owner)
            .post(
                reverse("team-ai-keys-save"),
                {"team_id": self.team.pk, "provider": "openai", "api_key": "sk-proj-1234567890abcdef"},
            )
            .json()
        )
        self.assertEqual(resp["reason"], "ai_keys_unavailable")


class Test_ArchiveSearchSavedSearchesAndEntityTrackers(SearchAIMixin, TestCase):
    def test_archive_search_respects_visibility_saved_searches_and_entity_aliases(self):
        # Private feed on owner — MUST NEVER appear in team archive search!
        priv_feed = Feed.objects.create(
            feed_address="https://priv-notes.example.com/rss",
            feed_link="https://priv-notes.example.com/",
            feed_title="Owner Private Feed",
            fetched_once=True,
            known_good=True,
        )
        UserSubscription.objects.create(user=self.owner, feed=priv_feed, active=True)
        self._create_story(priv_feed, "Quantum Battery Secret", content="<p>Private ACME memo.</p>", idx=99)

        # Old story (120 days ago) in city_hall + restricted story in competitors + transcript.
        self._create_story(
            self.city,
            "ACME Launches Quantum Battery",
            content="<p>Acme Labs unveiled a new solid-state pack.</p>",
            days_ago=120,
            idx=10,
        )
        self._create_story(
            self.city,
            "Recent ACME Partnership",
            content="<p>ACME signed a harbor power deal.</p>",
            days_ago=2,
            idx=11,
        )
        # Substring trap: "macme" must NOT match alias "ACME"!
        self._create_story(
            self.city,
            "Macme Software Update",
            content="<p>Unrelated macme toolkit release.</p>",
            days_ago=1,
            idx=12,
        )
        self._create_story(
            self.rival,
            "Competitor Quantum Battery Leak",
            content="<p>ACME mentioned in restricted folder.</p>",
            days_ago=1,
            idx=13,
        )
        TeamStoryTranscript.objects.create(
            team=self.team,
            feed_id=self.city.pk,
            story_hash="%s:pod77" % self.city.pk,
            story_title="Energy Podcast",
            media_kind="podcast",
            transcript_text="Interview on quantum battery costs and harbor charging.",
        )

        marta_client = self._client_for(self.marta)
        rosa_client = self._client_for(self.rosa)

        # 1. Unified team archive search finds 120-day-old story + transcript; hides private feed AND hides competitors from rosa!
        rosa_res = rosa_client.get(
            reverse("team-search"), {"team_id": self.team.pk, "q": "quantum battery"}
        ).json()
        self.assertEqual(rosa_res["code"], 1)
        self.assertEqual(rosa_res["total_stories"], 1)
        self.assertEqual(rosa_res["stories"][0]["title"], "ACME Launches Quantum Battery")
        self.assertEqual(rosa_res["total_transcripts"], 1)

        marta_res = marta_client.get(
            reverse("team-search"), {"team_id": self.team.pk, "q": "quantum battery"}
        ).json()
        self.assertEqual(marta_res["total_stories"], 2)  # city_hall + competitors, still NEVER private feed!

        # 2. Shared Saved Searches CRUD + visibility.
        ss1 = rosa_client.post(
            reverse("team-saved-searches-save"),
            {"team_id": self.team.pk, "name": "Quantum Watch", "query": "quantum battery", "pinned": "1"},
        ).json()
        self.assertEqual(ss1["code"], 1)
        self.assertTrue(ss1["saved_search"]["pinned"])
        marta_client.post(
            reverse("team-saved-searches-save"),
            {
                "team_id": self.team.pk,
                "name": "Competitor Quantum",
                "query": "quantum",
                "folder_id": self.competitors.pk,
            },
        )
        self.assertEqual(
            len(
                rosa_client.get(reverse("team-saved-searches"), {"team_id": self.team.pk}).json()[
                    "saved_searches"
                ]
            ),
            1,
        )
        self.assertEqual(
            len(
                marta_client.get(reverse("team-saved-searches"), {"team_id": self.team.pk}).json()[
                    "saved_searches"
                ]
            ),
            2,
        )

        # 3. Entity Tracker with aliases matches word boundaries ("ACME", "Acme Labs"), skips "Macme"!
        tr = rosa_client.post(
            reverse("team-trackers-save"),
            {
                "team_id": self.team.pk,
                "name": "Acme Corp",
                "kind": "company",
                "aliases": "ACME, Acme Labs",
            },
        ).json()
        self.assertEqual(tr["code"], 1)
        tracker_id = tr["tracker"]["id"]

        matches = rosa_client.get(
            reverse("team-trackers-matches"),
            {"team_id": self.team.pk, "tracker_id": tracker_id, "days": "180"},
        ).json()
        self.assertEqual(matches["match_count"], 2)
        matched_titles = {m["title"] for m in matches["matches"]}
        self.assertIn("ACME Launches Quantum Battery", matched_titles)
        self.assertIn("Recent ACME Partnership", matched_titles)
        self.assertNotIn("Macme Software Update", matched_titles)
        self.assertNotIn("Competitor Quantum Battery Leak", matched_titles)


class Test_PooledUsageBreakdown(SearchAIMixin, TestCase):
    def test_pooled_ai_and_listen_usage_breakdown_per_teammate(self):
        now = datetime.datetime.utcnow()
        MAskAIUsage(user_id=self.marta.pk, created_at=now, source="live").save()
        MAskAIUsage(user_id=self.marta.pk, created_at=now, source="live").save()
        MAskAIUsage(user_id=self.rosa.pk, created_at=now, source="cache").save()
        MAITranscriptionUsage(user_id=self.rosa.pk, created_at=now, duration_seconds=180).save()
        MLLMCost(
            timestamp=now,
            provider="anthropic",
            model="claude-haiku-4-5",
            feature="team_ask",
            input_tokens=1000,
            output_tokens=300,
            cost_usd=0.0025,
            user_id=self.marta.pk,
        ).save()
        MListenUsage(user_id=self.owner.pk, created_at=now, kind="segment", seconds=1800, cached=False).save()
        MListenUsage(user_id=self.rosa.pk, created_at=now, kind="segment", seconds=600, cached=False).save()
        MListenUsage(user_id=self.rosa.pk, created_at=now, kind="segment", seconds=300, cached=True).save()

        resp = (
            self._client_for(self.rosa)
            .get(reverse("team-usage"), {"team_id": self.team.pk, "days": "30"})
            .json()
        )
        self.assertEqual(resp["code"], 1)
        usage = resp["usage"]
        self.assertEqual(usage["ai"]["window_requests"], 3)
        self.assertEqual(usage["ai"]["today_used"], 3)
        self.assertEqual(usage["ai"]["window_transcriptions"], 1)
        self.assertEqual(usage["ai"]["window_tokens"], 1300)

        ai_by_name = {r["username"]: r for r in usage["ai"]["teammates"]}
        self.assertEqual(ai_by_name[self.marta.username]["ask_ai_requests"], 2)
        self.assertEqual(ai_by_name[self.rosa.username]["ask_ai_requests"], 1)
        self.assertEqual(ai_by_name[self.rosa.username]["transcriptions"], 1)

        # Pooled Listen: 1800 + 600 = 2400s fresh (40m), 300s cached (5m).
        self.assertEqual(usage["listen"]["weekly_used_seconds"], 2400)
        self.assertEqual(usage["listen"]["weekly_used_label"], "40m")
        self.assertEqual(usage["listen"]["window_cached_seconds"], 300)
        listen_by_name = {r["username"]: r for r in usage["listen"]["teammates"]}
        self.assertEqual(listen_by_name[self.owner.username]["fresh_seconds"], 1800)
        self.assertEqual(listen_by_name[self.rosa.username]["fresh_seconds"], 600)
        self.assertEqual(listen_by_name[self.rosa.username]["cached_seconds"], 300)
