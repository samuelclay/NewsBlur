"""Tests for team security enforcement, Stripe billing portal scoping, GET/POST email link guards,
and CSRF enforcement on session-authed integration endpoints (threads #12, #26, #30, #33, #40, #61, #62, #76)."""

import datetime
from unittest.mock import MagicMock, patch

from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.profile.models import Profile
from apps.profile.session_index import SignInRefused, sign_in
from apps.team import auth_security, channel_providers, coverage_report, digests
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamDigest,
    TeamDigestRecipient,
    TeamMember,
    TeamSignInEvent,
    UserTwoFactor,
)
from apps.team.test_team_notify_send import NotifySendMixin

ENFORCE_IDS = (("auth_user", 996000), ("feeds", 994046000), ("team_team", 996000))
TEST_FERNET_KEY = Fernet.generate_key().decode("ascii")


@override_settings(TEAM_CHANNEL_KEYS=[TEST_FERNET_KEY])
class Test_TeamAuthSecurityEnforcement(NotifySendMixin, TestCase):
    first_ids = ENFORCE_IDS

    def setUp(self):
        super().setUp()
        self.owner.set_password("owner-pass")
        self.owner.save()
        self.rosa.set_password("rosa-pass")
        self.rosa.save()
        Team.objects.filter(pk=self.team.pk).update(
            plan=Team.PLAN_TEAM_ENTERPRISE,
            billing_provider=Team.PROVIDER_STRIPE,
            billing_reference="sub_enforce_1",
        )
        Profile.objects.filter(user=self.owner).update(stripe_id="cus_owner_enforce")
        Profile.objects.filter(user=self.rosa).update(stripe_id="")
        self.team.refresh_from_db()
        cache.delete(auth_security._two_factor_fail_key(self.rosa.pk))

    def test_start_two_factor_requires_post_and_refuses_when_already_enabled(self):
        """GET is rejected and starting setup again never silently turns off working 2FA."""
        c = Client()
        c.force_login(self.rosa)

        get_resp = c.get(reverse("team-security-2fa-start"))
        self.assertEqual(get_resp.status_code, 405)

        started = c.post(reverse("team-security-2fa-start")).json()
        self.assertEqual(started["code"], 1)
        secret = started["two_factor"]["secret"]
        code, _ = auth_security.totp_code(secret)
        confirmed = c.post(reverse("team-security-2fa-confirm"), {"code": code}).json()
        self.assertEqual(confirmed["code"], 1)

        restart = c.post(reverse("team-security-2fa-start")).json()
        self.assertEqual(restart["code"], -1)
        self.assertEqual(restart["reason"], "two_factor_already_enabled")
        row = UserTwoFactor.objects.get(user=self.rosa)
        self.assertTrue(row.enabled)
        self.assertEqual(len(row.recovery_code_hashes), auth_security.RECOVERY_CODE_COUNT)

    def test_require_two_factor_enforced_on_login_with_totp_and_throttling(self):
        """Team require_two_factor blocks password login until enrolled, requires valid TOTP,
        throttles brute-force guesses, and logs sign-in events."""
        Team.objects.filter(pk=self.team.pk).update(require_two_factor=True)
        api_client = Client(HTTP_USER_AGENT="NewsBlur-Test/1.0")

        # Unenrolled teammate is blocked from password login while team requires 2FA.
        blocked = api_client.post(
            reverse("api-login"),
            {"username": self.rosa.username, "password": "rosa-pass"},
            REMOTE_ADDR="203.0.113.10",
        ).json()
        self.assertEqual(blocked["code"], -1)
        self.assertTrue(
            TeamSignInEvent.objects.filter(
                team=self.team, user=self.rosa, success=False, blocked_reason="two_factor_enrollment_required"
            ).exists()
        )

        # Enroll Rosa in 2FA.
        data, err = auth_security.start_two_factor_enrollment(self.rosa)
        self.assertIsNone(err)
        secret = data["secret"]
        enroll_code, _ = auth_security.totp_code(secret, for_time=1700000000)
        _, err = auth_security.confirm_two_factor_enrollment(self.rosa, enroll_code, for_time=1700000000)
        self.assertIsNone(err)

        # Missing TOTP code is refused.
        no_otp = api_client.post(
            reverse("api-login"),
            {"username": self.rosa.username, "password": "rosa-pass"},
            REMOTE_ADDR="203.0.113.10",
        ).json()
        self.assertEqual(no_otp["code"], -1)

        # Valid TOTP code succeeds and records a successful sign-in event.
        good_code, _ = auth_security.totp_code(secret)
        ok_login = api_client.post(
            reverse("api-login"),
            {"username": self.rosa.username, "password": "rosa-pass", "totp_code": good_code},
            REMOTE_ADDR="203.0.113.10",
        ).json()
        self.assertEqual(ok_login["code"], 1)
        self.assertTrue(
            TeamSignInEvent.objects.filter(
                team=self.team, user=self.rosa, method="password", ip_address="203.0.113.10", success=True
            ).exists()
        )

        # Repeated bad codes trigger rate limiting even before a valid code is tried.
        for _ in range(auth_security.TWO_FACTOR_MAX_ATTEMPTS):
            ok, _ = auth_security.verify_two_factor_login(self.rosa, "000000")
            self.assertFalse(ok)
        ok, err = auth_security.verify_two_factor_login(self.rosa, good_code)
        self.assertFalse(ok)
        self.assertEqual(err, "two_factor_rate_limited")

    def test_enterprise_ip_allowlist_enforced_on_password_and_sso_sign_in(self):
        """Enterprise IP allowlist blocks sign-ins from disallowed IPs and records events."""
        Team.objects.filter(pk=self.team.pk).update(ip_allowlist=["198.51.100.0/24"])
        api_client = Client(HTTP_USER_AGENT="NewsBlur-Test/1.0")

        denied = api_client.post(
            reverse("api-login"),
            {"username": self.rosa.username, "password": "rosa-pass"},
            REMOTE_ADDR="203.0.113.55",
        ).json()
        self.assertEqual(denied["code"], -1)
        self.assertTrue(
            TeamSignInEvent.objects.filter(
                team=self.team,
                user=self.rosa,
                ip_address="203.0.113.55",
                success=False,
                blocked_reason="ip_not_allowed",
            ).exists()
        )

        # Allowed IP succeeds and records sign-in history.
        allowed = api_client.post(
            reverse("api-login"),
            {"username": self.rosa.username, "password": "rosa-pass"},
            REMOTE_ADDR="198.51.100.42",
        ).json()
        self.assertEqual(allowed["code"], 1)
        self.assertTrue(
            TeamSignInEvent.objects.filter(
                team=self.team, user=self.rosa, ip_address="198.51.100.42", success=True
            ).exists()
        )

        # Direct session_index.sign_in (used by SSO callbacks) also enforces IP allowlist.
        from django.test import RequestFactory

        req = RequestFactory().get("/", REMOTE_ADDR="203.0.113.99")
        req.session = api_client.session
        with self.assertRaises(SignInRefused):
            sign_in(req, self.rosa, "sso", team_id=self.team.pk)

    @override_settings(STRIPE_SECRET="sk_test_portal")
    def test_billing_portal_requires_team_billing_and_scopes_teammate_session(self):
        """Teammate without team_billing does not enter owner's portal; with team_billing=1
        portal session is scoped to the team subscription and logged in TeamActivity."""
        rosa_client = Client()
        rosa_client.force_login(self.rosa)

        with patch("apps.profile.views.stripe.billing_portal.Session.create") as mock_portal:
            # Personal change_stripe with no stripe_id must NOT fall back to owner's Stripe customer.
            resp = rosa_client.post(reverse("stripe-checkout"), {"plan": "change_stripe"})
            self.assertEqual(resp.status_code, 302)
            mock_portal.assert_not_called()

            # Explicit team_billing=1 scopes the portal session to the team subscription and logs activity.
            mock_portal.return_value = MagicMock(url="https://billing.stripe.com/p/team")
            team_resp = rosa_client.post(
                reverse("stripe-checkout"), {"plan": "change_stripe", "team_billing": "1"}
            )
            self.assertEqual(team_resp.status_code, 303)
            mock_portal.assert_called_once()
            kwargs = mock_portal.call_args.kwargs
            self.assertEqual(kwargs["customer"], "cus_owner_enforce")
            self.assertEqual(
                kwargs["flow_data"],
                {"type": "subscription_update", "subscription_update": {"subscription": "sub_enforce_1"}},
            )
            self.assertTrue(
                TeamActivity.objects.filter(
                    team=self.team, actor=self.rosa, action="billing_portal_opened"
                ).exists()
            )

    def test_email_unsubscribe_and_verify_links_ignore_get_and_act_on_post(self):
        """Threads #12, #26, #40: GET shows a confirmation page without mutating state; POST executes."""
        anon = Client()

        # #12: Weekly coverage report opt-out.
        cov_token = coverage_report.make_report_off_token(self.team.pk, self.owner.pk)
        cov_url = reverse("team-coverage-report-off", kwargs={"token": cov_token})
        TeamMember.objects.filter(team=self.team, user=self.owner).update(coverage_report=True)
        get_cov = anon.get(cov_url)
        self.assertEqual(get_cov.status_code, 200)
        self.assertIn(b"<form method='post'>", get_cov.content)
        self.assertTrue(TeamMember.objects.get(team=self.team, user=self.owner).coverage_report)
        post_cov = anon.post(cov_url)
        self.assertEqual(post_cov.status_code, 200)
        self.assertFalse(TeamMember.objects.get(team=self.team, user=self.owner).coverage_report)

        # #26: Email list channel verify and unsubscribe.
        ch = TeamChannel.objects.create(
            team=self.team,
            kind=TeamChannel.KIND_EMAIL_LIST,
            name="Desk List",
            address="sealed",
            address_hint="de…@example.com",
            status=TeamChannel.STATUS_PAUSED,
            extra_config={"verified": False, "unsubscribed": False},
        )
        v_url = reverse(
            "team-channels-email-verify", kwargs={"token": channel_providers.email_verify_token(ch.pk)}
        )
        self.assertEqual(anon.get(v_url).status_code, 200)
        ch.refresh_from_db()
        self.assertIsNone(ch.verified_date)
        self.assertEqual(anon.post(v_url).status_code, 200)
        ch.refresh_from_db()
        self.assertIsNotNone(ch.verified_date)

        u_url = reverse(
            "team-channels-email-unsubscribe", kwargs={"token": channel_providers.email_unsub_token(ch.pk)}
        )
        self.assertEqual(anon.get(u_url).status_code, 200)
        ch.refresh_from_db()
        self.assertEqual(ch.status, TeamChannel.STATUS_ACTIVE)
        self.assertEqual(anon.post(u_url).status_code, 200)
        ch.refresh_from_db()
        self.assertEqual(ch.status, TeamChannel.STATUS_PAUSED)

        # #40: Digest unsubscribe.
        digest = TeamDigest.objects.create(team=self.team, name="Morning Brief")
        recipient = TeamDigestRecipient.objects.create(digest=digest, email="reader@example.com")
        d_url = reverse("team-digests-unsubscribe", kwargs={"token": digests.unsub_token(recipient.pk)})
        self.assertEqual(anon.get(d_url).status_code, 200)
        recipient.refresh_from_db()
        self.assertFalse(recipient.unsubscribed)
        self.assertEqual(anon.post(d_url).status_code, 200)
        recipient.refresh_from_db()
        self.assertTrue(recipient.unsubscribed)

    def test_csrf_enforced_for_session_auth_on_csrf_exempt_team_write_views(self):
        """Session-authed writes on @csrf_exempt endpoints reject requests without a CSRF token."""
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.rosa)

        resp = csrf_client.post(
            reverse("team-integrations-hook-subscribe"),
            {
                "team_id": self.team.pk,
                "platform": "zapier",
                "event": "new_story",
                "target_url": "https://hooks.example.com/nb",
            },
        )
        self.assertEqual(resp.json()["code"], -1)
        self.assertEqual(resp.json()["reason"], "csrf_failed")

        triage_resp = csrf_client.post(
            reverse("team-api-v1-triage"),
            {"team_id": self.team.pk, "story_hash": "1:abc", "action": "claim"},
        )
        self.assertEqual(triage_resp.json()["code"], -1)
        self.assertEqual(triage_resp.json()["reason"], "csrf_failed")
