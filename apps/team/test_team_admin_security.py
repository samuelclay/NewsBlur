"""Step 23: Admin and security tests (apps/team/groups_workspaces.py, auth_security.py, compliance.py,
views.py, models.py).

Ways Step 23 can fail, each exercised at the highest level (HTTP views):
- Team groups & invite preselections: adding a teammate to a group (or accepting an invite with preselected
  folders/groups) fails to create `TeamFolderMember(kind=KIND_AUDIENCE)` rows, or regular Team can invoke
  Enterprise IdP/SCIM group sync, or IdP sync accidentally deletes manual groups.
- Client workspaces: duplicate names allowed, or invalid/foreign folder/channel/member IDs accepted.
- Premium Team Google/Microsoft OIDC & built-in TOTP 2FA: regular Team blocked from Google/Microsoft OIDC,
  invalid domain accepted, TOTP replay step not blocked, recovery code reusable twice, or `disable` works
  without verifying a valid code.
- Usage dashboard: fails on regular Team plan, or misclassifies read vs. unread sites.
- Enterprise compliance suite: leaks Enterprise features (Audit CSV, SIEM, Sign-in history, IP allowlist,
  Data retention, Full ZIP export) to regular Team or unauthenticated users; SIEM accepts SSRF loopback URL
  or returns raw bearer token; IP allowlist accepts invalid CIDR or fails CIDR matching; retention prunes
  recent rows or misses expired rows; full ZIP export leaks secrets or misses expected archive members."""

import csv
import datetime
import io
import json as stdlib_json
import time
import zipfile
from unittest.mock import MagicMock, patch

import requests
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.rss_feeds.models import MStory
from apps.team import auth_security, compliance
from apps.team.folders import TeamFolderTree, sees
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamDigest,
    TeamDigestSend,
    TeamFolderAskHistory,
    TeamFolderDay,
    TeamFolderMember,
    TeamGroup,
    TeamGroupFolder,
    TeamInvite,
    TeamSIEMStream,
    TeamSignInEvent,
    TeamStoryTranscript,
    UserTwoFactor,
)
from apps.team.test_team_channels import KEY_A
from apps.team.test_team_notify_send import NotifySendMixin
from utils.url_safety import UnsafeUrlError

ADMIN_SEC_IDS = (("auth_user", 991000), ("feeds", 994041000), ("team_team", 991000))


class AdminSecurityMixin(NotifySendMixin):
    first_ids = ADMIN_SEC_IDS

    def setUp(self):
        super().setUp()
        self.add_sites(self.city_hall, self.harbor)

    def _client_for(self, user):
        client = Client()
        client.force_login(user)
        return client

    def _make_enterprise(self):
        Team.objects.filter(pk=self.team.pk).update(plan=Team.PLAN_TEAM_ENTERPRISE)
        self.team.refresh_from_db()


class Test_GroupsWorkspacesAndInvites(AdminSecurityMixin, TestCase):
    def test_groups_grant_folder_access_and_invite_preselections_apply_on_accept(self):
        marta_client = self._client_for(self.marta)
        rosa_client = self._client_for(self.rosa)

        # Member marta (who sees restricted folder `competitors`) creates a TeamGroup with rosa.
        r1 = marta_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "name": "Market Desk",
                "description": "Competitor monitoring group",
                "member_ids[]": [str(self.marta.pk), str(self.rosa.pk)],
                "folder_ids[]": [str(self.competitors.pk)],
            },
        ).json()
        self.assertEqual(r1["code"], 1, r1)
        grp_id = r1["group"]["id"]
        self.assertIn(self.rosa.pk, r1["group"]["member_ids"])
        self.assertIn(self.competitors.pk, r1["group"]["folder_ids"])

        # Sharing `competitors` with the group grants rosa `KIND_AUDIENCE` tracked by `granted_by_group_id`,
        # while marta's existing direct share keeps `granted_by_group_id=None`.
        rosa_row = TeamFolderMember.objects.filter(
            team_folder_id=self.competitors.pk,
            user_id=self.rosa.pk,
            kind=TeamFolderMember.KIND_AUDIENCE,
        ).first()
        self.assertIsNotNone(rosa_row)
        self.assertEqual(rosa_row.granted_by_group_id, grp_id)
        marta_row = TeamFolderMember.objects.filter(
            team_folder_id=self.competitors.pk,
            user_id=self.marta.pk,
            kind=TeamFolderMember.KIND_AUDIENCE,
        ).first()
        self.assertIsNotNone(marta_row)
        self.assertIsNone(marta_row.granted_by_group_id)

        # Duplicate group name is rejected.
        dup = rosa_client.post(
            reverse("team-groups-save"),
            {"team_id": self.team.pk, "name": "market desk"},
        ).json()
        self.assertEqual(dup["code"], -1)
        self.assertEqual(dup["reason"], "duplicate_group_name")

        # Invite a brand-new teammate with preselected group + direct folder (`city_hall`).
        inv_resp = marta_client.post(
            reverse("team-invite"),
            {
                "team_id": self.team.pk,
                "emails": "newbie@example.com",
                "folder_ids[]": [str(self.city_hall.pk)],
                "group_ids[]": [str(grp_id)],
            },
        ).json()
        self.assertEqual(inv_resp["code"], 1, inv_resp)

        invite = TeamInvite.objects.filter(team=self.team, email__iexact="newbie@example.com").first()
        self.assertIsNotNone(invite)
        self.assertEqual(invite.folder_ids, [self.city_hall.pk])
        self.assertEqual(invite.group_ids, [grp_id])

        newbie = User.objects.create_user("step23_newbie", "newbie@example.com", "pw")
        err = invite.accept(newbie)
        self.assertIsNone(err)

        # Accepting the invite joins Market Desk and grants both city_hall and group-shared competitors.
        self.assertTrue(TeamGroup.objects.filter(pk=grp_id, members__user_id=newbie.pk).exists())
        newbie_city = TeamFolderMember.objects.filter(
            team_folder_id=self.city_hall.pk,
            user_id=newbie.pk,
            kind=TeamFolderMember.KIND_AUDIENCE,
        ).first()
        self.assertIsNotNone(newbie_city)
        self.assertIsNone(newbie_city.granted_by_group_id)
        newbie_comp = TeamFolderMember.objects.filter(
            team_folder_id=self.competitors.pk,
            user_id=newbie.pk,
            kind=TeamFolderMember.KIND_AUDIENCE,
        ).first()
        self.assertIsNotNone(newbie_comp)
        self.assertEqual(newbie_comp.granted_by_group_id, grp_id)

        # Regular Team cannot call Enterprise IdP group sync.
        denied = rosa_client.post(
            reverse("team-groups-idp-sync"),
            {
                "team_id": self.team.pk,
                "groups_json": stdlib_json.dumps(
                    [{"external_id": "okta-1", "name": "Okta Eng", "members": []}]
                ),
            },
        ).json()
        self.assertEqual(denied["code"], -1)
        self.assertEqual(denied["reason"], "enterprise_only")

        # Enterprise IdP sync creates, updates, and prunes only IdP-synced groups while keeping manual ones.
        self._make_enterprise()
        sync1 = rosa_client.post(
            reverse("team-groups-idp-sync"),
            {
                "team_id": self.team.pk,
                "groups_json": stdlib_json.dumps(
                    [
                        {
                            "external_id": "okta-eng",
                            "name": "Engineering",
                            "members": [self.marta.username, "nobody@example.com"],
                        },
                        {
                            "external_id": "okta-temp",
                            "name": "Temp Group",
                            "members": [self.rosa.username],
                        },
                    ]
                ),
            },
        ).json()
        self.assertEqual(sync1["code"], 1, sync1)
        self.assertEqual(sync1["synced_count"], 2)
        self.assertEqual(sync1["removed_count"], 0)

        sync2 = rosa_client.post(
            reverse("team-groups-idp-sync"),
            {
                "team_id": self.team.pk,
                "groups_json": stdlib_json.dumps(
                    [
                        {
                            "external_id": "okta-eng",
                            "name": "Engineering Core",
                            "members": [self.marta.username],
                        }
                    ]
                ),
            },
        ).json()
        self.assertEqual(sync2["code"], 1, sync2)
        self.assertEqual(sync2["synced_count"], 1)
        self.assertEqual(sync2["removed_count"], 1)
        names = {g["name"] for g in sync2["groups"]}
        self.assertIn("Market Desk", names)
        self.assertIn("Engineering Core", names)
        self.assertNotIn("Temp Group", names)

    def test_member_outside_folder_audience_cannot_share_it_via_group_or_invite_preselection(self):
        rosa_client = self._client_for(self.rosa)
        marta_client = self._client_for(self.marta)

        # rosa is NOT in `competitors`'s chosen audience and tries to share it to her own group.
        self.assertFalse(
            sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk)
        )
        r_self = rosa_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "name": "Rosa Attempt",
                "member_ids[]": [str(self.rosa.pk)],
                "folder_ids[]": [str(self.competitors.pk)],
            },
        ).json()
        self.assertEqual(r_self["code"], 1, r_self)
        self.assertNotIn(self.competitors.pk, r_self["group"]["folder_ids"])
        self.assertFalse(
            TeamFolderMember.objects.filter(
                team_folder_id=self.competitors.pk,
                user_id=self.rosa.pk,
                kind=TeamFolderMember.KIND_AUDIENCE,
            ).exists()
        )
        self.assertFalse(
            sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk)
        )

        # marta creates a group sharing `competitors`; rosa cannot edit it to add herself.
        r_secret = marta_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "name": "Secret Desk",
                "member_ids[]": [str(self.marta.pk)],
                "folder_ids[]": [str(self.competitors.pk)],
            },
        ).json()
        self.assertEqual(r_secret["code"], 1, r_secret)
        secret_gid = r_secret["group"]["id"]

        hijack = rosa_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "group_id": str(secret_gid),
                "name": "Secret Desk",
                "member_ids[]": [str(self.marta.pk), str(self.rosa.pk)],
            },
        ).json()
        self.assertEqual(hijack["code"], -1)
        self.assertEqual(hijack["reason"], "not_found")
        self.assertFalse(
            sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk)
        )

        # Even if an invite row holds `competitors` or `Secret Desk`, `apply_invite_preselections`
        # enforces the inviter's (`created_by`) visibility and denies hidden folders/groups.
        inv = TeamInvite.objects.create(
            team=self.team,
            kind=TeamInvite.KIND_EMAIL,
            email="outsider_pre@example.com",
            token=TeamInvite.new_token(),
            created_by=self.rosa,
            folder_ids=[self.competitors.pk, self.city_hall.pk],
            group_ids=[secret_gid],
        )
        joiner = User.objects.create_user("step23_outsider_pre", "outsider_pre@example.com", "pw")
        self.assertIsNone(inv.accept(joiner))
        self.assertFalse(sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), joiner.pk))
        self.assertFalse(TeamGroup.objects.filter(pk=secret_gid, members__user_id=joiner.pk).exists())
        self.assertTrue(
            TeamFolderMember.objects.filter(
                team_folder_id=self.city_hall.pk,
                user_id=joiner.pk,
                kind=TeamFolderMember.KIND_AUDIENCE,
            ).exists()
        )

    def test_removing_member_unsharing_folder_deleting_group_and_idp_prune_revoke_group_access(self):
        marta_client = self._client_for(self.marta)

        # Group A shares `competitors` with marta (direct share) and rosa (group-granted).
        ga = marta_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "name": "Group Alpha",
                "member_ids[]": [str(self.marta.pk), str(self.rosa.pk)],
                "folder_ids[]": [str(self.competitors.pk)],
            },
        ).json()["group"]
        # Group B also shares `competitors` with rosa.
        gb = marta_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "name": "Group Beta",
                "member_ids[]": [str(self.rosa.pk)],
                "folder_ids[]": [str(self.competitors.pk)],
            },
        ).json()["group"]

        # Remove both marta and rosa from Group Alpha:
        # - marta keeps her direct share (`granted_by_group_id=None`)
        # - rosa keeps access because Group Beta still links her to `competitors` (reassigned to gb["id"])
        marta_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "group_id": str(ga["id"]),
                "name": "Group Alpha",
                "members_present": "1",
                "folder_ids[]": [str(self.competitors.pk)],
            },
        )
        marta_row = TeamFolderMember.objects.get(
            team_folder_id=self.competitors.pk, user_id=self.marta.pk, kind=TeamFolderMember.KIND_AUDIENCE
        )
        self.assertIsNone(marta_row.granted_by_group_id)
        rosa_row = TeamFolderMember.objects.get(
            team_folder_id=self.competitors.pk, user_id=self.rosa.pk, kind=TeamFolderMember.KIND_AUDIENCE
        )
        self.assertEqual(rosa_row.granted_by_group_id, gb["id"])
        self.assertTrue(sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk))

        # Removing rosa from Group Beta (her last group for `competitors`) revokes access and bumps version.
        self.team.refresh_from_db()
        v_before = self.team.folders_version
        marta_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "group_id": str(gb["id"]),
                "name": "Group Beta",
                "members_present": "1",
                "folder_ids[]": [str(self.competitors.pk)],
            },
        )
        self.team.refresh_from_db()
        self.assertGreater(self.team.folders_version, v_before)
        self.assertFalse(
            sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk)
        )

        # Re-add rosa to Group Beta, then unshare `competitors` from Group Beta -> revokes access.
        marta_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "group_id": str(gb["id"]),
                "name": "Group Beta",
                "member_ids[]": [str(self.rosa.pk)],
                "folder_ids[]": [str(self.competitors.pk)],
            },
        )
        self.assertTrue(sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk))
        marta_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "group_id": str(gb["id"]),
                "name": "Group Beta",
                "member_ids[]": [str(self.rosa.pk)],
                "folders_present": "1",
            },
        )
        self.assertFalse(
            sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk)
        )

        # Deleting a group revokes access it granted to tomas.
        gc = marta_client.post(
            reverse("team-groups-save"),
            {
                "team_id": self.team.pk,
                "name": "Group Gamma",
                "member_ids[]": [str(self.tomas.pk)],
                "folder_ids[]": [str(self.competitors.pk)],
            },
        ).json()["group"]
        self.assertTrue(
            sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.tomas.pk)
        )
        del_r = marta_client.post(
            reverse("team-groups-delete"),
            {"team_id": self.team.pk, "group_id": str(gc["id"])},
        ).json()
        self.assertEqual(del_r["code"], 1)
        self.assertFalse(
            sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.tomas.pk)
        )

        # Enterprise IdP sync removing a member or pruning a synced group revokes folder access.
        self._make_enterprise()
        marta_client.post(
            reverse("team-groups-idp-sync"),
            {
                "team_id": self.team.pk,
                "groups_json": stdlib_json.dumps(
                    [{"external_id": "okta-comp", "name": "Okta Comp", "members": [self.rosa.username]}]
                ),
            },
        )
        idp_grp = TeamGroup.objects.get(team=self.team, external_id="okta-comp")
        TeamGroupFolder.objects.create(group=idp_grp, team_folder=self.competitors)
        # Re-sync with rosa present so access is granted by the IdP group.
        marta_client.post(
            reverse("team-groups-idp-sync"),
            {
                "team_id": self.team.pk,
                "groups_json": stdlib_json.dumps(
                    [{"external_id": "okta-comp", "name": "Okta Comp", "members": [self.rosa.username]}]
                ),
            },
        )
        self.assertTrue(sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk))

        # Sync removes rosa from Okta Comp -> access revoked.
        marta_client.post(
            reverse("team-groups-idp-sync"),
            {
                "team_id": self.team.pk,
                "groups_json": stdlib_json.dumps(
                    [{"external_id": "okta-comp", "name": "Okta Comp", "members": []}]
                ),
            },
        )
        self.assertFalse(
            sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk)
        )

        # Sync re-adds rosa, then prunes Okta Comp completely -> access revoked.
        marta_client.post(
            reverse("team-groups-idp-sync"),
            {
                "team_id": self.team.pk,
                "groups_json": stdlib_json.dumps(
                    [{"external_id": "okta-comp", "name": "Okta Comp", "members": [self.rosa.username]}]
                ),
            },
        )
        self.assertTrue(sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk))
        marta_client.post(
            reverse("team-groups-idp-sync"),
            {"team_id": self.team.pk, "groups_json": stdlib_json.dumps([])},
        )
        self.assertFalse(
            sees(TeamFolderTree(self.team).effective_audience(self.competitors.pk), self.rosa.pk)
        )

    def test_client_workspaces_crud_and_duplicate_guard(self):
        rosa_client = self._client_for(self.rosa)
        ch = TeamChannel.objects.create(
            team=self.team,
            kind=TeamChannel.KIND_WEBHOOK,
            name="Acme Alerts",
            address_hint="https://example.org/h",
        )
        grp = TeamGroup.objects.create(team=self.team, name="Acme Squad", created_by=self.rosa)

        created = rosa_client.post(
            reverse("team-workspaces-save"),
            {
                "team_id": self.team.pk,
                "name": "Acme Corp Launch",
                "client_name": "Acme Corp",
                "description": "Press, regulators, and channels for Acme Corp.",
                "color": "#2E6F95",
                "folder_ids[]": [str(self.city_hall.pk), "99999999"],
                "channel_ids[]": [str(ch.pk)],
                "member_ids[]": [str(self.rosa.pk), str(self.marta.pk)],
                "group_ids[]": [str(grp.pk)],
            },
        ).json()
        self.assertEqual(created["code"], 1, created)
        ws = created["workspace"]
        self.assertEqual(ws["name"], "Acme Corp Launch")
        self.assertEqual(ws["client_name"], "Acme Corp")
        self.assertEqual(ws["color"], "#2E6F95")
        self.assertEqual(ws["folder_ids"], [self.city_hall.pk])
        self.assertEqual(ws["channel_ids"], [ch.pk])
        self.assertEqual(ws["group_ids"], [grp.pk])

        dup = rosa_client.post(
            reverse("team-workspaces-save"),
            {"team_id": self.team.pk, "name": "acme corp launch"},
        ).json()
        self.assertEqual(dup["code"], -1)
        self.assertEqual(dup["reason"], "duplicate_workspace_name")

        deleted = rosa_client.post(
            reverse("team-workspaces-delete"),
            {"team_id": self.team.pk, "workspace_id": ws["id"]},
        ).json()
        self.assertEqual(deleted["code"], 1)
        self.assertEqual(deleted["workspaces"], [])


class Test_SocialOIDCAndTwoFactor(AdminSecurityMixin, TestCase):
    def test_google_and_microsoft_oidc_presets_available_on_regular_team(self):
        rosa_client = self._client_for(self.rosa)

        # Google Workspace preset on regular Premium Team (not Enterprise).
        r1 = rosa_client.post(
            reverse("team-security-social-oidc"),
            {"team_id": self.team.pk, "provider": "google", "domain": "newsdesk.org"},
        ).json()
        self.assertEqual(r1["code"], 1, r1)
        self.assertEqual(r1["auth"]["social_oidc"]["provider"], "google")
        self.assertEqual(r1["auth"]["social_oidc"]["domain"], "newsdesk.org")
        self.assertIn(
            "accounts.google.com/.well-known/openid-configuration", r1["auth"]["social_oidc"]["discovery_url"]
        )

        # Microsoft Entra ID preset with tenant ID.
        r2 = rosa_client.post(
            reverse("team-security-social-oidc"),
            {
                "team_id": self.team.pk,
                "provider": "microsoft",
                "domain": "contoso.com",
                "tenant_id": "contoso-guid-1234",
            },
        ).json()
        self.assertEqual(r2["code"], 1, r2)
        self.assertIn(
            "login.microsoftonline.com/contoso-guid-1234/v2.0/.well-known/openid-configuration",
            r2["auth"]["social_oidc"]["discovery_url"],
        )

        # Invalid provider or domain rejected.
        bad = rosa_client.post(
            reverse("team-security-social-oidc"),
            {"team_id": self.team.pk, "provider": "yahoo", "domain": "not a domain"},
        ).json()
        self.assertEqual(bad["code"], -1)
        self.assertEqual(bad["reason"], "invalid_social_oidc")

    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_totp_two_factor_enrollment_replay_protection_recovery_codes_and_policy(self):
        rosa_client = self._client_for(self.rosa)

        started = rosa_client.post(reverse("team-security-2fa-start"), {}).json()
        self.assertEqual(started["code"], 1, started)
        secret = started["two_factor"]["secret"]
        self.assertTrue(started["two_factor"]["otpauth_uri"].startswith("otpauth://totp/"))

        # Plaintext secret must not be stored directly on the DB row (Fernet-sealed).
        row = UserTwoFactor.objects.get(user=self.rosa)
        self.assertNotIn(secret, row.sealed_secret)
        self.assertFalse(row.enabled)

        # Wrong 6-digit code fails confirmation.
        bad_confirm = rosa_client.post(reverse("team-security-2fa-confirm"), {"code": "000000"}).json()
        if bad_confirm["code"] == 1:
            # Extremely unlikely 1-in-1,000,000 collision; retry with different code.
            self.fail("000000 unexpectedly matched TOTP")
        self.assertEqual(bad_confirm["reason"], "invalid_two_factor_code")

        # Valid TOTP confirms enrollment and returns 8 one-time recovery codes.
        code_now, _ = auth_security.totp_code(secret, for_time=time.time())
        confirmed = rosa_client.post(reverse("team-security-2fa-confirm"), {"code": code_now}).json()
        self.assertEqual(confirmed["code"], 1, confirmed)
        self.assertTrue(confirmed["two_factor"]["enabled"])
        recovery_codes = confirmed["two_factor"]["recovery_codes"]
        self.assertEqual(len(recovery_codes), 8)

        # Replaying the exact same TOTP code/step must fail.
        ok_replay, _ = auth_security.verify_two_factor_login(self.rosa, code_now)
        self.assertFalse(ok_replay)

        # A recovery code works once and is consumed so reusing it fails.
        ok_rec, method = auth_security.verify_two_factor_login(self.rosa, recovery_codes[0])
        self.assertTrue(ok_rec)
        self.assertEqual(method, "recovery_code")
        ok_rec_again, _ = auth_security.verify_two_factor_login(self.rosa, recovery_codes[0])
        self.assertFalse(ok_rec_again)

        # Toggle team-wide `require_two_factor` policy and verify compliance count.
        pol = rosa_client.post(
            reverse("team-security-2fa-require"),
            {"team_id": self.team.pk, "required": "1"},
        ).json()
        self.assertEqual(pol["code"], 1, pol)
        self.assertTrue(pol["auth"]["require_two_factor"])
        self.assertEqual(pol["auth"]["enrolled_count"], 1)
        self.assertGreaterEqual(pol["auth"]["member_count"], 3)

        # Disable fails with invalid code, succeeds with a remaining recovery code.
        bad_dis = rosa_client.post(reverse("team-security-2fa-disable"), {"code": "XXXX-YYYY"}).json()
        self.assertEqual(bad_dis["code"], -1)
        good_dis = rosa_client.post(reverse("team-security-2fa-disable"), {"code": recovery_codes[1]}).json()
        self.assertEqual(good_dis["code"], 1)
        self.assertFalse(UserTwoFactor.objects.filter(user=self.rosa).exists())


class Test_UsageDashboardAndEnterpriseCompliance(AdminSecurityMixin, TestCase):
    def _clear_usage_cache(self, days=30):
        self.team.refresh_from_db()
        cache.delete(compliance.usage_dashboard_cache_key(self.team.pk, self.team.folders_version, days))

    def test_usage_dashboard_works_on_regular_team_and_splits_read_vs_unread_sites(self):
        self._clear_usage_cache(30)
        self.addCleanup(self._clear_usage_cache, 30)
        rosa_client = self._client_for(self.rosa)
        # Seed activity for rosa + direct feed engagement on `self.city`, leave `self.harbor` unread.
        TeamFolderDay.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            day=datetime.date.today() - datetime.timedelta(days=1),
            own={"in": 10, "read": 8},
            tree={"in": 10, "read": 8},
        )
        ch_feed_id = self.city.pk
        harbor_feed_id = self.harbor.pk
        TeamActivity.log(self.team, self.rosa, "stories_marked_read", feed_id=ch_feed_id, stories=3, sites=1)

        resp = rosa_client.get(
            reverse("team-usage-dashboard"), {"team_id": self.team.pk, "days": "30"}
        ).json()
        self.assertEqual(resp["code"], 1, resp)
        dash = resp["dashboard"]
        self.assertGreaterEqual(dash["summary"]["active_teammates"], 1)
        most_read_ids = [s["feed_id"] for s in dash["most_read_sites"]]
        unread_ids = [s["feed_id"] for s in dash["unread_sites"]]
        self.assertIn(ch_feed_id, most_read_ids)
        self.assertIn(harbor_feed_id, unread_ids)

    def test_usage_dashboard_uses_mongo_aggregation_and_caches_per_team(self):
        self._clear_usage_cache(14)
        self.addCleanup(self._clear_usage_cache, 14)
        created_hashes = []
        self.addCleanup(
            lambda: MStory.objects(story_hash__in=created_hashes).delete() if created_hashes else None
        )

        now = datetime.datetime.utcnow()
        for idx in (1, 2):
            guid = "usage-agg-%s-%s" % (self.city.pk, idx)
            sh = "%s:%s" % (self.city.pk, guid[:6])
            MStory(
                story_feed_id=self.city.pk,
                story_guid=guid,
                story_hash=sh,
                story_title="Usage Story %s" % idx,
                story_permalink="https://example.org/u/%s" % idx,
                story_content="<p>Hi</p>",
                story_date=now - datetime.timedelta(hours=idx),
            ).save()
            created_hashes.append(sh)

        rosa_client = self._client_for(self.rosa)
        with patch.object(
            MStory, "objects", side_effect=AssertionError("should aggregate in Mongo, not load MStory docs")
        ):
            r1 = rosa_client.get(
                reverse("team-usage-dashboard"), {"team_id": self.team.pk, "days": "14"}
            ).json()
        self.assertEqual(r1["code"], 1, r1)
        all_rows = r1["dashboard"]["most_read_sites"] + r1["dashboard"]["unread_sites"]
        city_row = next(r for r in all_rows if r["feed_id"] == self.city.pk)
        self.assertEqual(city_row["stories_received"], 2)
        self.assertIsNotNone(city_row["last_story_at"])

        # Second call within TTL returns cached payload without hitting Mongo aggregation again.
        with patch.object(
            MStory, "_get_collection", side_effect=AssertionError("expected cached usage dashboard")
        ):
            r2 = rosa_client.get(
                reverse("team-usage-dashboard"), {"team_id": self.team.pk, "days": "14"}
            ).json()
        self.assertEqual(r2["code"], 1, r2)
        self.assertEqual(r2["dashboard"], r1["dashboard"])

    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_siem_dispatch_blocks_ssrf_redirects_and_sanitizes_errors(self):
        self._make_enterprise()
        rosa_client = self._client_for(self.rosa)
        with patch("apps.team.compliance.validate_public_url"):
            saved = rosa_client.post(
                reverse("team-compliance-siem-save"),
                {
                    "team_id": self.team.pk,
                    "endpoint_url": "https://siem.example.org/events",
                    "auth_token": "siem-secret-abc",
                    "format": "json",
                    "enabled": "1",
                },
            ).json()
        self.assertEqual(saved["code"], 1, saved)

        # 1. DNS rebinding / private IP at dispatch time is blocked by safe_requests_request before any HTTP call.
        with patch(
            "utils.url_safety.validate_public_url",
            side_effect=UnsafeUrlError("Blocked private IP 169.254.169.254"),
        ), patch("utils.url_safety.requests.request") as mock_raw_req:
            res_ssrf = rosa_client.post(
                reverse("team-compliance-siem-test"), {"team_id": self.team.pk}
            ).json()
        self.assertEqual(res_ssrf["code"], 1, res_ssrf)
        self.assertFalse(res_ssrf["ok"])
        mock_raw_req.assert_not_called()
        self.assertEqual(res_ssrf["error"], "Blocked unsafe endpoint URL")
        self.assertNotIn("169.254.169.254", res_ssrf["stream"]["last_error"])

        # 2. Redirect (307) is never followed and returns a sanitized error.
        redirect_resp = MagicMock(status_code=307, is_redirect=True, text="http://10.0.0.5/secret")
        with patch("apps.team.compliance.safe_requests_request", return_value=redirect_resp) as mock_req:
            res_redir = rosa_client.post(
                reverse("team-compliance-siem-test"), {"team_id": self.team.pk}
            ).json()
        self.assertFalse(res_redir["ok"])
        self.assertFalse(mock_req.call_args.kwargs["allow_redirects"])
        self.assertEqual(res_redir["error"], "Redirect blocked (HTTP 307)")
        self.assertNotIn("10.0.0.5", res_redir["stream"]["last_error"])

        # 3. Internal connection exception text is sanitized and never leaked to the admin.
        with patch(
            "apps.team.compliance.safe_requests_request",
            side_effect=requests.ConnectionError("Connection refused to 10.0.0.9:9200 internal-host"),
        ):
            res_err = rosa_client.post(reverse("team-compliance-siem-test"), {"team_id": self.team.pk}).json()
        self.assertFalse(res_err["ok"])
        self.assertEqual(res_err["error"], "Connection error (ConnectionError)")
        self.assertNotIn("10.0.0.9", res_err["stream"]["last_error"])
        self.assertNotIn("internal-host", res_err["stream"]["last_error"])

    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_enterprise_compliance_suite_gating_and_full_lifecycle(self):
        rosa_client = self._client_for(self.rosa)
        anon = Client()

        # Unauthenticated downloads return 403.
        self.assertEqual(
            anon.get(reverse("team-compliance-audit-csv"), {"team_id": self.team.pk}).status_code, 403
        )
        self.assertEqual(
            anon.get(reverse("team-compliance-full-export"), {"team_id": self.team.pk}).status_code, 403
        )

        # Regular Team plan is denied every Enterprise compliance action.
        self.assertEqual(
            rosa_client.get(reverse("team-compliance-audit-csv"), {"team_id": self.team.pk}).status_code, 403
        )
        self.assertEqual(
            rosa_client.get(reverse("team-compliance-full-export"), {"team_id": self.team.pk}).status_code,
            403,
        )
        for url_name, method, params in (
            (
                "team-compliance-siem-save",
                "post",
                {"team_id": self.team.pk, "endpoint_url": "https://siem.example.org/in"},
            ),
            ("team-compliance-sign-ins", "get", {"team_id": self.team.pk}),
            ("team-compliance-ip-allowlist", "post", {"team_id": self.team.pk, "cidrs": "10.0.0.0/8"}),
            ("team-compliance-retention", "post", {"team_id": self.team.pk, "retention_days": "90"}),
        ):
            r = getattr(rosa_client, method)(reverse(url_name), params).json()
            self.assertEqual(r["code"], -1, url_name)
            self.assertEqual(r["reason"], "enterprise_only", url_name)

        # Upgrade team to Enterprise and verify every compliance feature end-to-end.
        self._make_enterprise()

        # 1. Audit log CSV export
        TeamActivity.log(self.team, self.rosa, "group_created", name="Audit Check")
        csv_resp = rosa_client.get(
            reverse("team-compliance-audit-csv"), {"team_id": self.team.pk, "days": "30"}
        )
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])
        rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8"))))
        self.assertEqual(rows[0], ["Timestamp (UTC)", "Action", "Actor", "Details"])
        self.assertTrue(any(r[1] == "group_created" and r[2] == self.rosa.username for r in rows[1:]))

        # 2. SIEM streaming: SSRF block, save sealed token (never echoed), JSON/CEF format, test dispatch, delete
        ssrf = rosa_client.post(
            reverse("team-compliance-siem-save"),
            {"team_id": self.team.pk, "endpoint_url": "https://127.0.0.1/siem", "format": "json"},
        ).json()
        self.assertEqual(ssrf["code"], -1)
        self.assertEqual(ssrf["reason"], "unsafe_source_url")

        raw_token = "siem-secret-token-99887766"
        with patch("apps.team.compliance.validate_public_url"):
            siem_saved = rosa_client.post(
                reverse("team-compliance-siem-save"),
                {
                    "team_id": self.team.pk,
                    "endpoint_url": "https://siem.example.org/events",
                    "auth_token": raw_token,
                    "format": "cef",
                    "enabled": "1",
                },
            ).json()
        self.assertEqual(siem_saved["code"], 1, siem_saved)
        self.assertNotIn(raw_token, stdlib_json.dumps(siem_saved))
        self.assertEqual(siem_saved["siem"]["format"], "cef")

        stream_obj = TeamSIEMStream.objects.get(team=self.team)
        self.assertNotIn(raw_token, stream_obj.sealed_token)
        cef_line = compliance.format_siem_payload(stream_obj, {"action": "member_joined", "actor": "rosa"})
        self.assertTrue(cef_line.startswith("CEF:0|NewsBlur|TeamAudit|1.0|member_joined|"))

        mock_resp = MagicMock(status_code=202, is_redirect=False)
        with patch("apps.team.compliance.safe_requests_request", return_value=mock_resp) as mock_post:
            tested = rosa_client.post(reverse("team-compliance-siem-test"), {"team_id": self.team.pk}).json()
        self.assertEqual(tested["code"], 1, tested)
        self.assertTrue(tested["ok"])
        self.assertEqual(tested["status_code"], 202)
        self.assertEqual(tested["stream"]["events_sent"], 1)
        self.assertEqual(mock_post.call_args.args[:2], ("POST", "https://siem.example.org/events"))
        self.assertFalse(mock_post.call_args.kwargs["allow_redirects"])
        self.assertEqual(mock_post.call_args.kwargs["headers"]["Authorization"], "Bearer %s" % raw_token)

        # 3. Sign-in history + per-user filtering
        compliance.record_sign_in_event(self.team, self.rosa, method="oidc", ip_address="198.51.100.12")
        compliance.record_sign_in_event(self.team, self.marta, method="password", ip_address="203.0.113.5")
        si_all = rosa_client.get(reverse("team-compliance-sign-ins"), {"team_id": self.team.pk}).json()
        self.assertEqual(si_all["code"], 1)
        self.assertEqual(len(si_all["events"]), 2)
        si_rosa = rosa_client.get(
            reverse("team-compliance-sign-ins"), {"team_id": self.team.pk, "user_id": self.rosa.pk}
        ).json()
        self.assertEqual(len(si_rosa["events"]), 1)
        self.assertEqual(si_rosa["events"][0]["method"], "oidc")

        # 4. IP allowlist (CIDR validation + matching)
        bad_ip = rosa_client.post(
            reverse("team-compliance-ip-allowlist"),
            {"team_id": self.team.pk, "cidrs": "not-a-cidr"},
        ).json()
        self.assertEqual(bad_ip["code"], -1)
        self.assertEqual(bad_ip["reason"], "invalid_ip_allowlist")

        good_ip = rosa_client.post(
            reverse("team-compliance-ip-allowlist"),
            {"team_id": self.team.pk, "cidrs": "198.51.100.0/24\n2001:db8::/32"},
        ).json()
        self.assertEqual(good_ip["code"], 1, good_ip)
        self.team.refresh_from_db()
        self.assertTrue(compliance.is_ip_allowed(self.team, "198.51.100.42"))
        self.assertTrue(compliance.is_ip_allowed(self.team, "2001:db8::1"))
        self.assertFalse(compliance.is_ip_allowed(self.team, "203.0.113.5"))

        # 5. Full Team Export (.zip) — verifies all expected files and zero secret leakage
        zip_resp = rosa_client.get(reverse("team-compliance-full-export"), {"team_id": self.team.pk})
        self.assertEqual(zip_resp.status_code, 200)
        self.assertEqual(zip_resp["Content-Type"], "application/zip")
        zf = zipfile.ZipFile(io.BytesIO(zip_resp.content))
        expected_members = {
            "team.json",
            "folders.opml",
            "audit_log.csv",
            "digests.json",
            "saved_searches.json",
            "entity_trackers.json",
            "sign_in_history.json",
        }
        self.assertEqual(set(zf.namelist()), expected_members)
        for member_name in expected_members:
            blob = zf.read(member_name).decode("utf-8", errors="ignore")
            self.assertNotIn(raw_token, blob)
            self.assertNotIn(stream_obj.sealed_token, blob)
        team_json = stdlib_json.loads(zf.read("team.json"))
        self.assertEqual(team_json["team_id"], self.team.pk)
        self.assertEqual(team_json["ip_allowlist"], ["198.51.100.0/24", "2001:db8::/32"])

        # Delete SIEM stream cleanly
        del_siem = rosa_client.post(reverse("team-compliance-siem-delete"), {"team_id": self.team.pk}).json()
        self.assertEqual(del_siem["code"], 1)
        self.assertFalse(del_siem["siem"]["configured"])

        # 6. Data retention policy validation + automatic pruning
        bad_ret = rosa_client.post(
            reverse("team-compliance-retention"),
            {"team_id": self.team.pk, "retention_days": "7"},
        ).json()
        self.assertEqual(bad_ret["code"], -1)
        self.assertEqual(bad_ret["reason"], "invalid_retention_days")

        ok_ret = rosa_client.post(
            reverse("team-compliance-retention"),
            {"team_id": self.team.pk, "retention_days": "60"},
        ).json()
        self.assertEqual(ok_ret["code"], 1, ok_ret)
        self.assertEqual(ok_ret["retention"]["retention_days"], 60)

        old_dt = datetime.datetime.utcnow() - datetime.timedelta(days=120)
        fresh_dt = datetime.datetime.utcnow() - datetime.timedelta(days=5)
        old_act = TeamActivity.objects.create(
            team=self.team, actor=self.rosa, action="old_event", created_date=old_dt
        )
        fresh_act = TeamActivity.objects.create(
            team=self.team, actor=self.rosa, action="fresh_event", created_date=fresh_dt
        )
        old_ask = TeamFolderAskHistory.objects.create(team=self.team, question="Old Q", created_date=old_dt)
        old_tr = TeamStoryTranscript.objects.create(
            team=self.team, feed_id=1, story_hash="1:old123", transcript_text="Old text", created_date=old_dt
        )
        old_si = TeamSignInEvent.objects.create(
            team=self.team, user=self.rosa, username="rosa", created_date=old_dt
        )
        dig = TeamDigest.objects.create(team=self.team, name="Retention Test")
        old_send = TeamDigestSend.objects.create(team=self.team, digest=dig, subject="Old", sent_date=old_dt)

        self.team.refresh_from_db()
        res = compliance.enforce_team_retention(self.team)
        self.assertGreaterEqual(res["pruned"], 5)
        self.assertFalse(TeamActivity.objects.filter(pk=old_act.pk).exists())
        self.assertTrue(TeamActivity.objects.filter(pk=fresh_act.pk).exists())
        self.assertFalse(TeamFolderAskHistory.objects.filter(pk=old_ask.pk).exists())
        self.assertFalse(TeamStoryTranscript.objects.filter(pk=old_tr.pk).exists())
        self.assertFalse(TeamSignInEvent.objects.filter(pk=old_si.pk).exists())
        self.assertFalse(TeamDigestSend.objects.filter(pk=old_send.pk).exists())
