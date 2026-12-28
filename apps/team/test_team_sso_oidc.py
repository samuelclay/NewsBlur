"""A team's OpenID Connect provider as its Security tab chooses, saves, removes and reads it (/team/sso, apps/team/
sso_views.py and sso_connection.py), the owner's test sign in through it (/sso/start, /sso/oidc/callback, /sso/finish,
apps/team/sso_signin.py and sso_oidc.py), and the daily check of its settings (apps/team/tasks.py
RefreshTeamSSOMetadata). The provider is the test's own: an RSA key made here, its JWKS, id tokens signed with PyJWT,
the transport of apps/team/sso_oidc.py's public_session stood in for at its _adapter, and validate_public_url stood in
for there too; every connection urllib3 would make reaches a private far end that sends nothing, so no test reaches
the network.

Ways this can fail, listed before the code (the single sign-on design's section 4 and the brief):
- a change on a Premium Team or on an ended team, a manager's or member's change, a member's read, or someone on
  another team reading or changing it, on every endpoint and at /sso/start;
- a token with alg none, or HS256 signed with the client secret or with the public key as its key, is accepted; one
  signed by another key; wrong iss, wrong aud, several audiences with a wrong or missing azp, a wrong or missing
  nonce, a token expired or from the future beyond the leeway, no sub;
- a state works twice, after ten minutes, in another browser, or for another team's connection; a callback with no
  state or with the provider's error;
- a discovery document naming another issuer is saved; a fetch reaches a private address, follows a redirect, has no
  timeout or reads past its cap; an endpoint that is http or private is kept;
- an unknown kid fetches the keys more than once a minute; a known one fetches them every time;
- the client secret shows in an answer, a log line, Activity or an error; with no usable key it is stored in the clear;
  a save without a secret wipes the saved one; a manager sees it or its last four;
- the test signs someone in, makes an account, a seat or an identity, or changes the session's account; someone who
  isn't the owner starts or finishes it; the result page shows the provider's markup;
- a test whose email people couldn't join with (the provider didn't verify it, or named no organization or another one
  for the account) is kept as a failure, or its page doesn't say why people couldn't join with it;
- a new issuer leaves the old test result standing; removing the provider leaves the secret behind;
- the daily check: one failing connection stops the rest; a Premium Team's or ended team's connection is fetched; a
  failure wipes the last good settings; it logs every day instead of once."""

import base64
import hashlib
import hmac
import json
import re
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, quote_plus, urlsplit

import jwt
import requests
import urllib3.util.connection
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from requests.structures import CaseInsensitiveDict

from apps.api import social_auth
from apps.profile.models import SocialIdentity
from apps.profile.session_index import end_sessions, list_key, listed_sessions, session_server
from apps.team import channel_secrets, sso_oidc
from apps.team.billing import start_comp_team
from apps.team.models import Team, TeamActivity, TeamMember, TeamSSOConnection
from apps.team.tests import TeamClientMixin
from utils.url_safety import BLOCKED_PRIVATE_URL_MESSAGE, PublicAddressAdapter, UnsafeUrlError

# apps/team/test_team_sso_oidc.py: the block of ids these tests give accounts, teams and connections, which nobody
# else's tests use.
SSO_OIDC_TEST_IDS = (
    ("auth_user", 967000),
    ("team_team", 967000),
    ("team_teamssoconnection", 967000),
)

CHANNEL_KEY = Fernet.generate_key().decode("ascii")
ISSUER = "https://idp.harbor.example"
CLIENT_ID = "harbor-newsblur-test-client"
CLIENT_SECRET = "not-a-real-secret-made-for-tests-8f2c"
KID = "harbor-test-key-1"
SUBJECT = "harbor-test-subject-1"
EMAIL = "maya@harbor.example"
# apps/team/test_team_sso_oidc.py: Google's issuer, which signs in any Google account, a personal one included.
GOOGLE_ISSUER = "https://accounts.google.com"


def sso_settings(**more):
    """apps/team/test_team_sso_oidc.py: a cache of the test's own for the sign in's state, the provider's keys and the
    rate limit, and a channel key the test made."""
    options = dict(
        CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
        TEAM_CHANNEL_KEYS=[CHANNEL_KEY],
    )
    options.update(more)
    return override_settings(**options)


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class FakeResponse:
    """apps/team/test_team_sso_oidc.py: one answer of the provider, given as a requests response whose body is read
    from the wire in chunks, counting the chunks read and whether the body was closed unread."""

    def __init__(self, status=200, body=b"", headers=None):
        self.status = status
        self.body = body
        self.headers = headers or {}
        self.chunks_read = 0
        self.closed = False

    def response(self, request):
        response = requests.Response()
        response.status_code = self.status
        response.headers = CaseInsensitiveDict(self.headers)
        response.raw = CountingBody(self)
        response.request = request
        response.url = request.url
        return response


class CountingBody:
    """apps/team/test_team_sso_oidc.py: the raw body of a FakeResponse, read as requests reads a file."""

    def __init__(self, answer):
        self.answer = answer
        self.offset = 0

    def read(self, size=-1, **kwargs):
        if size is None or size < 0:
            size = len(self.answer.body) - self.offset
        chunk = self.answer.body[self.offset : self.offset + size]
        self.offset += len(chunk)
        if chunk:
            self.answer.chunks_read += 1
        return chunk

    def close(self):
        self.answer.closed = True


class StandInProvider(requests.adapters.BaseAdapter):
    """apps/team/test_team_sso_oidc.py: an OpenID Connect provider at ISSUER, as the transport the provider's fetches
    go through (apps/team/sso_oidc.py _adapter, in place of utils/url_safety.py's PublicAddressAdapter). It keeps each
    request it is sent with what requests handed the transport, and raises if a fetch has no timeout or a longer one
    than sso_oidc.FETCH_TIMEOUT. A request to a host in private_when_connected goes to a real PublicAddressAdapter
    instead, whose connection reaches the private far end the test set up, as a name public when it was checked but
    private when it is connected to would. private_hosts is what the stand in for validate_public_url calls private,
    when an endpoint is checked at save."""

    def __init__(self, key):
        super().__init__()
        self.key = key
        self.private_hosts = set()
        self.private_when_connected = set()
        self.real = PublicAddressAdapter()
        self.answers = {}
        self.attempts = []
        self.calls = []
        self.token = None
        self.discovery = {
            "issuer": ISSUER,
            "authorization_endpoint": ISSUER + "/authorize",
            "token_endpoint": ISSUER + "/token",
            "jwks_uri": ISSUER + "/keys",
            "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
            "id_token_signing_alg_values_supported": ["RS256"],
        }
        self.jwks = {"keys": [self.jwk(key, KID)]}

    def jwk(self, key, kid):
        data = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
        data.update(kid=kid, use="sig", alg="RS256")
        return data

    def check(self, url):
        if urlsplit(url).hostname in self.private_hosts:
            raise UnsafeUrlError("%s 10.0.0.5" % BLOCKED_PRIVATE_URL_MESSAGE)
        return url

    def send(self, request, **kwargs):
        self.attempts.append(request.url)
        timeout = kwargs.get("timeout")
        if not timeout or timeout > sso_oidc.FETCH_TIMEOUT:
            raise AssertionError("a fetch of %s without a timeout" % request.url)
        if urlsplit(request.url).hostname in self.private_when_connected:
            return self.real.send(request, **kwargs)
        self.calls.append((request.method, request.url, request, kwargs))
        answer = self.answers.get(request.url)
        if isinstance(answer, BaseException):
            raise answer
        return (answer or self.answer(request)).response(request)

    def answer(self, request):
        if request.url == ISSUER + sso_oidc.WELL_KNOWN:
            return FakeResponse(body=json.dumps(self.discovery).encode("utf-8"))
        if request.url == self.discovery["jwks_uri"]:
            return FakeResponse(body=json.dumps(self.jwks).encode("utf-8"))
        if request.url == self.discovery["token_endpoint"] and request.method == "POST":
            return FakeResponse(
                body=json.dumps({"id_token": self.token, "token_type": "Bearer"}).encode("utf-8")
            )
        return FakeResponse(status=404)

    def close(self):
        self.real.close()

    def fetched(self, url):
        return [call for call in self.calls if call[1] == url]


# apps/team/test_team_sso_oidc.py: reuse two RSA-2048 keys across every SSOOidcMixin subclass so tests do not
# regenerate ~190 RSA keys per run. Keys are immutable; each test still gets fresh nonces, states, and JWTs.
_SHARED_OIDC_KEYS = None


def _shared_oidc_keys():
    global _SHARED_OIDC_KEYS
    if _SHARED_OIDC_KEYS is None:
        _SHARED_OIDC_KEYS = (
            rsa.generate_private_key(public_exponent=65537, key_size=2048),
            rsa.generate_private_key(public_exponent=65537, key_size=2048),
        )
    return _SHARED_OIDC_KEYS


class SSOOidcMixin(TeamClientMixin):
    """apps/team/test_team_sso_oidc.py: Harbor Dispatch on Premium Team Enterprise with its owner, a manager and a
    member; Bayport Courier, another Enterprise team; and Tidewater, a team on Premium Team. The owner's browser is
    self.owner_browser, signed in."""

    # apps/team/test_team_sso_oidc.py: the id block a test module gives its accounts, teams and connections; another
    # module reusing this mixin (apps/team/test_team_sso_people.py) names its own.
    test_ids = SSO_OIDC_TEST_IDS

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.provider_key, cls.other_key = _shared_oidc_keys()

    def setUp(self):
        # apps/team/test_team_sso_oidc.py: a sequence keeps its place through a test's rollback, so it goes back to
        # where it was for the tests that follow.
        with connection.cursor() as cursor:
            for table, first_id in self.test_ids:
                cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [table])
                sequence = cursor.fetchone()[0]
                cursor.execute("SELECT last_value, is_called FROM %s" % sequence)
                self.addCleanup(self.set_sequence, sequence, *cursor.fetchone())
                self.set_sequence(sequence, first_id, False)
        super().setUp()
        cache.clear()
        self.provider = StandInProvider(self.provider_key)
        self.patch(sso_oidc, "_adapter", side_effect=lambda: self.provider)
        self.patch(sso_oidc, "validate_public_url", side_effect=self.provider.check)
        # apps/team/test_team_sso_oidc.py: every connection urllib3 would make reaches a far end that is a private
        # address and records what is sent on it (urllib3/util/connection.py create_connection), so no name is
        # resolved and nothing leaves, whichever transport a request takes.
        self.far_end = SimpleNamespace(sent=[], closed=[])
        self.far_end.getpeername = lambda: ("10.0.0.5", 443)
        self.far_end.sendall = self.far_end.sent.append
        self.far_end.send = self.far_end.sent.append
        self.far_end.close = lambda: self.far_end.closed.append(True)
        self.far_end.settimeout = lambda timeout: None
        self.far_end.setsockopt = lambda *args: None
        self.patch(urllib3.util.connection, "create_connection", return_value=self.far_end)
        self.users = []
        self.addCleanup(self.end_test_sessions)
        self.owner = self.person("oidcowner")
        self.team = self.enterprise_team(self.owner, "Harbor Dispatch")
        self.manager = self.person("oidcmanager")
        self.add_member(self.team, self.manager, TeamMember.ROLE_MANAGER)
        self.member = self.person("oidcmember")
        self.add_member(self.team, self.member)
        self.other_owner = self.person("oidcother")
        self.other_team = self.enterprise_team(self.other_owner, "Bayport Courier")
        self.plain_owner = self.person("oidcplain")
        self.plain_team = self.create_team(self.plain_owner, "Tidewater")
        self.owner_browser = self.client_for(self.owner)

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def end_test_sessions(self):
        """apps/team/test_team_sso_oidc.py: the sessions these tests' accounts signed in with, and their lists, go."""
        for user in self.users:
            end_sessions(user.pk)
            session_server().delete(list_key(user.pk))

    def person(self, username, email=None):
        user = User.objects.create_user(
            username=username, password="password", email=email or "%s@example.com" % username
        )
        self.users.append(user)
        return user

    def enterprise_team(self, owner, name):
        team, reason = start_comp_team(owner, name, Team.PLAN_TEAM_ENTERPRISE)
        self.assertIsNone(reason)
        return team

    def read(self, user, team=None):
        return self.get(user, "sso", team_id=(team or self.team).pk)

    def choose(self, user, protocol="oidc", team=None):
        return self.post(user, "sso/provider", team_id=(team or self.team).pk, protocol=protocol)

    def save(self, user=None, team=None, issuer=ISSUER, client_id=CLIENT_ID, client_secret=CLIENT_SECRET):
        data = dict(team_id=(team or self.team).pk, issuer=issuer, client_id=client_id)
        if client_secret is not None:
            data["client_secret"] = client_secret
        return self.post(user or self.owner, "sso/oidc", **data)

    def remove(self, user=None, team=None):
        return self.post(user or self.owner, "sso/remove", team_id=(team or self.team).pk)

    def saved(self, team=None):
        """The team's connection after its owner saved the provider through the endpoint."""
        team = team or self.team
        answer = self.save(user=team.owner, team=team)
        self.assertEqual(answer["code"], 1, answer)
        return TeamSSOConnection.objects.get(team=team)

    def provider_at(self, issuer, team=None):
        """apps/team/test_team_sso_oidc.py: the team's saved connection naming issuer in place of ISSUER, as if its
        owner had saved that provider, with the stand in still answering at ISSUER's endpoints. A token for it says
        iss=issuer."""
        saved = TeamSSOConnection.objects.get(team=team or self.team)
        TeamSSOConnection.objects.filter(pk=saved.pk).update(
            oidc_issuer=issuer, oidc_discovery=dict(saved.oidc_discovery, issuer=issuer)
        )

    def assert_refused(self, answer, reason):
        self.assertEqual(answer["code"], -1, answer)
        self.assertEqual(answer["reason"], reason, answer)
        self.assertTrue(answer["message"], answer)

    def token(self, nonce, key=None, kid=KID, algorithm="RS256", drop=(), **changes):
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": SUBJECT,
            "email": EMAIL,
            "name": "Maya Ruiz",
            "nonce": nonce,
            "iat": now,
            "exp": now + 300,
        }
        claims.update(changes)
        for name in drop:
            claims.pop(name, None)
        return jwt.encode(claims, key or self.provider_key, algorithm=algorithm, headers={"kid": kid})

    def hand_made_token(self, nonce, algorithm, secret=b""):
        """A token PyJWT won't make: alg none, unsigned, or HS256 keyed with secret."""
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": SUBJECT,
            "nonce": nonce,
            "iat": now,
            "exp": now + 300,
        }
        signing_input = "%s.%s" % (
            b64(json.dumps({"alg": algorithm, "typ": "JWT", "kid": KID}).encode("utf-8")),
            b64(json.dumps(claims).encode("utf-8")),
        )
        signature = ""
        if algorithm == "HS256":
            signature = b64(hmac.new(secret, signing_input.encode("ascii"), hashlib.sha256).digest())
        return signing_input + "." + signature

    def start(self, browser=None, connection=None, purpose="test"):
        public_id = (connection or TeamSSOConnection.objects.get(team=self.team)).public_id
        return (browser or self.owner_browser).get("/sso/start/%s" % public_id, {"purpose": purpose})

    def try_sign_in(self, make_token=None, browser=None, finish_browser=None, callback=None):
        """The owner's test sign in from start to finish: the provider answers the token make_token(nonce) makes, or
        a good one. Returns the finish page."""
        browser = browser or self.owner_browser
        started = self.start(browser)
        self.assertEqual(started.status_code, 302, started.content[:400])
        query = parse_qs(urlsplit(started["Location"]).query)
        self.started_query = query
        self.provider.token = (make_token or self.token)(query["nonce"][0])
        returned = browser.get(
            "/sso/oidc/callback",
            dict({"state": query["state"][0], "code": "harbor-code"}, **(callback or {})),
        )
        self.assertEqual(returned.status_code, 303, returned.content[:400])
        return (finish_browser or browser).get(returned["Location"])

    def page_reason(self, response):
        found = re.search(r'data-reason="([^"]*)"', response.content.decode("utf-8"))
        return found.group(1) if found else None

    def sso_actions(self, team=None):
        return list(
            TeamActivity.objects.filter(team=team or self.team, action__startswith="sso_")
            .order_by("pk")
            .values_list("action", "details")
        )


@sso_settings()
class Test_TeamSSOProviderGate(SSOOidcMixin, TestCase):
    def test_a_premium_team_or_an_ended_teams_owner_saves_no_provider_and_tries_no_sign_in(self):
        connection = self.saved()
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        fetches = len(self.provider.calls)
        for team, owner in ((self.plain_team, self.plain_owner), (self.team, self.owner)):
            self.assert_refused(self.choose(owner, team=team), "enterprise_only")
            self.assert_refused(self.save(owner, team=team), "enterprise_only")
            self.assert_refused(self.remove(owner, team=team), "enterprise_only")
            listing = self.read(owner, team=team)
            self.assertEqual(listing["enterprise_refusal"]["reason"], "enterprise_only")

        self.assertFalse(TeamSSOConnection.objects.filter(team=self.plain_team).exists())
        kept = TeamSSOConnection.objects.get(pk=connection.pk)
        self.assertEqual(kept.oidc_issuer, ISSUER)
        self.assertEqual(len(self.provider.calls), fetches)
        started = self.start(self.client_for(self.owner), connection=kept)
        self.assertEqual(started.status_code, 403)
        self.assertEqual(self.page_reason(started), "enterprise_only")
        self.assertEqual(len(self.provider.calls), fetches)

    def test_every_active_teammate_reads_and_changes_the_provider_while_outsiders_cannot(self):
        self.saved()
        for answer in (
            self.read(self.other_owner),
            self.choose(self.other_owner),
            self.save(self.other_owner),
            self.remove(self.other_owner),
        ):
            self.assert_refused(answer, "not_found")
        self.assertEqual(TeamSSOConnection.objects.get(team=self.team).oidc_issuer, ISSUER)

        for user in (self.owner, self.manager, self.member):
            view = self.read(user)["provider"]
            self.assertTrue(view["client_secret_saved"], user.username)
            self.assertEqual(view["client_secret_hint"], "8f2c", user.username)
            self.assertTrue(view["test_url"], user.username)
            self.assertEqual(view["client_id"], CLIENT_ID, user.username)

        self.assertEqual(self.remove(self.member)["code"], 1)
        self.assertEqual(self.choose(self.member)["code"], 1)
        self.assertEqual(self.save(self.member)["code"], 1)

    def test_any_active_teammate_starts_or_finishes_a_test_sign_in_and_removed_teammates_cannot(self):
        connection = self.saved()
        for user, status, reason in (
            (self.other_owner, 404, "not_found"),
            (None, 401, "signed_out"),
        ):
            started = self.start(self.client_for(user), connection=connection)
            self.assertEqual(started.status_code, status, user)
            self.assertEqual(self.page_reason(started), reason)
        for user in (self.owner, self.manager, self.member):
            started = self.start(self.client_for(user), connection=connection)
            self.assertEqual(started.status_code, 302, user)

        # apps/team/test_team_sso_oidc.py: the teammate's seat ends while they are at the provider.
        def seat_ended(nonce):
            TeamMember.objects.filter(team=self.team, user=self.owner).update(
                status=TeamMember.STATUS_REMOVED
            )
            return self.token(nonce)

        finished = self.try_sign_in(seat_ended)
        self.assertEqual(finished.status_code, 404)
        self.assertEqual(self.page_reason(finished), "not_found")
        self.assertEqual(self.provider.fetched(ISSUER + "/token"), [])
        kept = TeamSSOConnection.objects.get(pk=connection.pk)
        self.assertIsNone(kept.last_test_date)


@sso_settings()
class Test_TeamSSOProviderSave(SSOOidcMixin, TestCase):
    def test_choosing_openid_connect_makes_the_connection_with_its_redirect_address(self):
        self.assertIsNone(self.read(self.owner)["provider"])
        self.assertIsNone(self.read(self.manager)["provider"])
        self.assertFalse(TeamSSOConnection.objects.filter(team=self.team).exists())

        chosen = self.choose(self.owner, "oidc")
        self.assertEqual(chosen["code"], 1, chosen)
        connection = TeamSSOConnection.objects.get(team=self.team)
        self.assertRegex(connection.public_id, r"^[a-z0-9]{16}$")
        provider = chosen["provider"]
        self.assertEqual(provider["protocol"], "oidc")
        self.assertFalse(provider["saved"])
        self.assertRegex(provider["newsblur_details"]["redirect_uri"], r"^https://[^/]+/sso/oidc/callback$")
        self.assertEqual(provider["test"]["state"], "not_tried")
        self.assertEqual(self.provider.calls, [])

    def test_the_client_secret_is_sealed_and_never_answered_logged_or_put_in_activity(self):
        # apps/team/test_team_sso_oidc.py: settings at a path below the issuer that name the issuer itself.
        self.provider.answers[ISSUER + "/other" + sso_oidc.WELL_KNOWN] = FakeResponse(
            body=json.dumps(self.provider.discovery).encode("utf-8")
        )
        with self.assertLogs("newsblur", level="DEBUG") as logs:
            answer = self.save()
            listing = self.read(self.owner)
            finished = self.try_sign_in()
            mismatch = self.save(issuer="https://idp.harbor.example/other", client_secret=CLIENT_SECRET + "x")
        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual(self.page_reason(finished), "")
        self.assert_refused(mismatch, "issuer_mismatch")
        row = TeamSSOConnection.objects.get(team=self.team)
        self.assertNotIn(CLIENT_SECRET, row.oidc_client_secret)
        self.assertEqual(channel_secrets.open_sealed(row.oidc_client_secret), CLIENT_SECRET)
        everything = [
            json.dumps(answer),
            json.dumps(listing),
            json.dumps(mismatch),
            finished.content.decode("utf-8"),
            json.dumps([details for _, details in self.sso_actions()]),
        ] + logs.output
        for text in everything:
            self.assertNotIn(CLIENT_SECRET, text)
            self.assertNotIn(CLIENT_SECRET[:-4], text)
        for text in logs.output + [json.dumps([details for _, details in self.sso_actions()])]:
            self.assertNotIn(CLIENT_ID, text)
            self.assertNotIn(EMAIL, text)
            self.assertNotIn("harbor-code", text)
        self.assertEqual(
            self.sso_actions(),
            [("sso_provider_saved", {"protocol": "oidc", "issuer_host": "idp.harbor.example"})],
        )
        # apps/team/test_team_sso_oidc.py: the secret goes to the provider's token endpoint and nowhere else.
        (exchange,) = self.provider.fetched(ISSUER + "/token")
        basic = "%s:%s" % (quote_plus(CLIENT_ID), quote_plus(CLIENT_SECRET))
        self.assertEqual(
            exchange[2].headers["Authorization"], "Basic " + base64.b64encode(basic.encode("ascii")).decode()
        )

    def test_with_no_usable_channel_key_a_secret_is_refused_and_never_stored_in_the_clear(self):
        for keys in ([], ["not-a-fernet-key"]):
            with override_settings(TEAM_CHANNEL_KEYS=keys):
                self.assert_refused(self.save(), "secrets_unavailable")
                self.assertFalse(self.read(self.owner)["client_secrets_available"])
        self.assertFalse(
            TeamSSOConnection.objects.filter(team=self.team).exclude(oidc_client_secret__isnull=True).exists()
        )
        self.assertEqual(self.provider.calls, [])
        self.assertTrue(self.read(self.owner)["client_secrets_available"])

    def test_a_save_without_a_secret_keeps_the_saved_one(self):
        self.assert_refused(self.save(client_secret=None), "client_secret_missing")
        sealed = self.saved().oidc_client_secret

        answer = self.save(client_id="harbor-newsblur-second-client", client_secret="")
        self.assertEqual(answer["code"], 1, answer)
        row = TeamSSOConnection.objects.get(team=self.team)
        self.assertEqual(row.oidc_client_id, "harbor-newsblur-second-client")
        self.assertEqual(row.oidc_client_secret, sealed)
        self.assertEqual(channel_secrets.open_sealed(row.oidc_client_secret), CLIENT_SECRET)
        self.assertEqual(answer["provider"]["client_secret_hint"], "8f2c")

    def test_a_new_issuer_or_client_id_clears_the_last_test_sign_in(self):
        self.saved()
        self.assertEqual(self.page_reason(self.try_sign_in()), "")
        self.assertEqual(self.read(self.owner)["provider"]["test"]["state"], "worked")
        self.save(client_secret=None)
        self.assertEqual(self.read(self.owner)["provider"]["test"]["state"], "worked")

        self.save(client_id="harbor-newsblur-second-client", client_secret=None)
        self.assertEqual(self.read(self.owner)["provider"]["test"]["state"], "not_tried")

        self.save(client_secret=None)
        self.assertEqual(self.page_reason(self.try_sign_in()), "")
        second_issuer = "https://idp2.harbor.example"
        self.provider.answers[second_issuer + sso_oidc.WELL_KNOWN] = FakeResponse(
            body=json.dumps(dict(self.provider.discovery, issuer=second_issuer)).encode("utf-8")
        )
        self.assertEqual(self.save(issuer=second_issuer, client_secret=None)["code"], 1)
        test = self.read(self.owner)["provider"]["test"]
        self.assertEqual(test["state"], "not_tried")
        self.assertIsNone(TeamSSOConnection.objects.get(team=self.team).tested_date)

    def test_removing_the_provider_takes_its_secret_and_test_result_with_it(self):
        connection = self.saved()
        self.assertEqual(self.page_reason(self.try_sign_in()), "")
        self.assertIsNotNone(cache.get("sso:keys:%s" % connection.pk))

        answer = self.remove()
        self.assertEqual(answer["code"], 1, answer)
        row = TeamSSOConnection.objects.get(pk=connection.pk)
        self.assertEqual(row.public_id, connection.public_id)
        for field in (
            "oidc_issuer",
            "oidc_client_id",
            "oidc_client_secret",
            "oidc_client_secret_hint",
            "oidc_discovery",
            "tested_date",
            "tested_by",
            "tested_email",
            "last_test_date",
        ):
            self.assertIsNone(getattr(row, field), field)
        self.assertIsNone(cache.get("sso:keys:%s" % connection.pk))
        self.assertFalse(answer["provider"]["saved"])
        self.assertEqual(answer["provider"]["test"]["state"], "not_tried")
        self.assertEqual(
            [action for action, _ in self.sso_actions()], ["sso_provider_saved", "sso_provider_removed"]
        )
        self.assertEqual(self.sso_actions()[-1][1], {"protocol": "oidc", "issuer_host": "idp.harbor.example"})
        self.assert_refused(self.remove(), "no_provider")
        self.assertEqual(self.page_reason(self.start()), "not_set_up")


@sso_settings()
class Test_TeamSSODiscovery(SSOOidcMixin, TestCase):
    def assert_nothing_saved(self):
        self.assertFalse(
            TeamSSOConnection.objects.filter(team=self.team).exclude(oidc_issuer__isnull=True).exists()
        )
        self.assertEqual(self.sso_actions(), [])

    def test_a_discovery_document_naming_another_issuer_is_not_saved(self):
        self.provider.discovery["issuer"] = "https://idp.elsewhere.example"
        refused = self.save()
        self.assert_refused(refused, "issuer_mismatch")
        self.assertEqual(refused["other_issuer"], "https://idp.elsewhere.example")
        self.assertIn("https://idp.elsewhere.example", refused["message"])
        self.assert_nothing_saved()

    def test_no_fetch_follows_a_redirect(self):
        private = "https://metadata.internal.example/.well-known/openid-configuration"
        self.provider.answers[ISSUER + sso_oidc.WELL_KNOWN] = FakeResponse(302, headers={"Location": private})
        self.assert_refused(self.save(), "discovery_invalid")
        self.assert_nothing_saved()

        del self.provider.answers[ISSUER + sso_oidc.WELL_KNOWN]
        self.saved()
        self.provider.answers[ISSUER + "/token"] = FakeResponse(
            307, headers={"Location": "https://metadata.internal.example/token"}
        )
        self.assertEqual(self.page_reason(self.try_sign_in()), "token_failed")
        self.assertNotIn(private, self.provider.attempts)
        self.assertNotIn("https://metadata.internal.example/token", self.provider.attempts)

    def test_a_name_public_when_checked_but_private_when_connected_is_refused_on_every_fetch(self):
        # apps/team/test_team_sso_oidc.py: the issuer's own name, at save.
        self.provider.private_when_connected = {"idp.harbor.example"}
        self.assert_refused(self.save(), "not_public")
        self.assert_nothing_saved()

        # apps/team/test_team_sso_oidc.py: the keys and the token endpoint, on hosts of their own that were public
        # when the provider was saved, each private by the time of a sign in.
        self.provider.private_when_connected = set()
        self.provider.discovery["jwks_uri"] = "https://keys.harbor.example/keys"
        self.provider.discovery["token_endpoint"] = "https://token.harbor.example/token"
        self.saved()
        self.provider.private_when_connected = {"keys.harbor.example"}
        self.assertEqual(self.page_reason(self.try_sign_in()), "not_public")
        self.assertIn("https://keys.harbor.example/keys", self.provider.attempts)

        token = "https://token.harbor.example/token"
        answered = len(self.provider.fetched(token))
        self.provider.private_when_connected = {"token.harbor.example"}
        self.assertEqual(self.page_reason(self.try_sign_in()), "not_public")
        self.assertIn(token, self.provider.attempts)
        self.assertEqual(len(self.provider.fetched(token)), answered)
        self.assertEqual(TeamSSOConnection.objects.get(team=self.team).last_test_error, "not_public")
        # apps/team/test_team_sso_oidc.py: each connection was closed before anything went on it, the token request
        # with its client secret included.
        self.assertEqual(self.far_end.sent, [])
        self.assertGreaterEqual(len(self.far_end.closed), 3)

    def test_every_fetch_has_a_timeout_and_stops_reading_at_its_size_cap(self):
        document = json.dumps(self.provider.discovery).encode("utf-8")
        oversized = FakeResponse(body=document + b" " * (2 * sso_oidc.MAX_BODY))
        self.provider.answers[ISSUER + sso_oidc.WELL_KNOWN] = oversized
        self.assert_refused(self.save(), "discovery_invalid")
        self.assert_nothing_saved()
        self.assertLessEqual(oversized.chunks_read, sso_oidc.MAX_BODY // sso_oidc.READ_CHUNK + 1)
        self.assertTrue(oversized.closed)
        announced = FakeResponse(body=document, headers={"Content-Length": str(sso_oidc.MAX_BODY + 1)})
        self.provider.answers[ISSUER + sso_oidc.WELL_KNOWN] = announced
        self.assert_refused(self.save(), "discovery_invalid")
        self.assertEqual(announced.chunks_read, 0)

        del self.provider.answers[ISSUER + sso_oidc.WELL_KNOWN]
        self.saved()
        self.provider.answers[ISSUER + "/token"] = FakeResponse(
            body=b"{" + b" " * (2 * sso_oidc.MAX_BODY) + b"}"
        )
        self.assertEqual(self.page_reason(self.try_sign_in()), "token_failed")
        for method, url, request, kwargs in self.provider.calls:
            self.assertEqual(kwargs["timeout"], sso_oidc.FETCH_TIMEOUT, url)
            self.assertIs(kwargs["stream"], True, url)

    def test_an_endpoint_that_is_not_https_or_not_public_is_not_kept(self):
        self.provider.discovery["token_endpoint"] = "http://idp.harbor.example/token"
        self.assert_refused(self.save(), "endpoint_not_https")
        self.assert_nothing_saved()
        self.provider.discovery["token_endpoint"] = ISSUER + "/token"
        self.provider.discovery["jwks_uri"] = "https://keys.internal.example/keys"
        self.provider.private_hosts.add("keys.internal.example")
        self.assert_refused(self.save(), "endpoint_not_public")
        self.assert_nothing_saved()
        self.provider.discovery["jwks_uri"] = ISSUER + "/keys"
        self.provider.discovery["authorization_endpoint"] = "https://keys.internal.example/authorize"
        self.assert_refused(self.save(), "endpoint_not_public")
        self.assert_nothing_saved()
        self.assertNotIn("https://keys.internal.example/keys", self.provider.attempts)


@sso_settings()
class Test_TeamSSOIdToken(SSOOidcMixin, TestCase):
    def setUp(self):
        super().setUp()
        # apps/team/test_team_sso_oidc.py: these tests sign in more often than the rate limit lets one address do in
        # a minute; Test_TeamSSOSignInState keeps it.
        self.patch(social_auth, "rate_limited", return_value=False)
        self.connection = self.saved()

    def assert_refused_token(self, make_token, reason):
        finished = self.try_sign_in(make_token)
        self.assertEqual(self.page_reason(finished), reason, finished.content[:600])
        row = TeamSSOConnection.objects.get(pk=self.connection.pk)
        self.assertEqual(row.last_test_error, reason)
        self.assertIsNone(row.tested_date)

    def test_a_token_the_providers_key_signed_shows_who_signed_in_with_pkce(self):
        finished = self.try_sign_in()
        self.assertEqual(finished.status_code, 200)
        self.assertEqual(self.page_reason(finished), "")
        page = finished.content.decode("utf-8")
        for said in (EMAIL, SUBJECT, "Maya Ruiz"):
            self.assertIn(said, page)
        row = TeamSSOConnection.objects.get(pk=self.connection.pk)
        self.assertEqual((row.tested_by, row.tested_email, row.last_test_error), (self.owner, EMAIL, None))
        test = self.read(self.owner)["provider"]["test"]
        self.assertEqual(
            (test["state"], test["email"], test["by"]["user_id"]), ("worked", EMAIL, self.owner.pk)
        )
        # apps/team/test_team_sso_oidc.py: the code goes back with the PKCE verifier whose S256 challenge started it.
        self.assertEqual(self.started_query["code_challenge_method"], ["S256"])
        (exchange,) = self.provider.fetched(ISSUER + "/token")
        form = parse_qs(exchange[2].body)
        verifier = form["code_verifier"][0]
        self.assertEqual(
            self.started_query["code_challenge"][0], b64(hashlib.sha256(verifier.encode("ascii")).digest())
        )
        self.assertEqual(form["code"], ["harbor-code"])

    def test_a_token_with_no_algorithm_or_an_hmac_one_is_refused(self):
        public_pem = self.provider_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        self.assert_refused_token(lambda nonce: self.hand_made_token(nonce, "none"), "bad_token")
        self.assert_refused_token(
            lambda nonce: self.hand_made_token(nonce, "HS256", CLIENT_SECRET.encode("utf-8")), "bad_token"
        )
        self.assert_refused_token(lambda nonce: self.hand_made_token(nonce, "HS256", public_pem), "bad_token")

    def test_a_token_signed_by_another_key_is_refused(self):
        self.assert_refused_token(lambda nonce: self.token(nonce, key=self.other_key), "bad_token")

    def test_a_token_from_another_issuer_or_for_another_client_is_refused(self):
        self.assert_refused_token(
            lambda nonce: self.token(nonce, iss="https://idp.elsewhere.example"), "wrong_issuer"
        )
        self.assert_refused_token(lambda nonce: self.token(nonce, drop=("iss",)), "wrong_issuer")
        self.assert_refused_token(lambda nonce: self.token(nonce, aud="another-client"), "wrong_audience")
        self.assert_refused_token(
            lambda nonce: self.token(nonce, aud=[CLIENT_ID, "another-client"]), "wrong_audience"
        )
        self.assert_refused_token(
            lambda nonce: self.token(nonce, aud=[CLIENT_ID, "another-client"], azp="another-client"),
            "wrong_audience",
        )
        finished = self.try_sign_in(
            lambda nonce: self.token(nonce, aud=[CLIENT_ID, "another-client"], azp=CLIENT_ID)
        )
        self.assertEqual(self.page_reason(finished), "")

    def test_a_token_with_a_wrong_or_missing_nonce_is_refused(self):
        self.assert_refused_token(lambda nonce: self.token(nonce + "x"), "nonce_mismatch")
        self.assert_refused_token(lambda nonce: self.token(nonce, drop=("nonce",)), "nonce_mismatch")

    def test_a_token_expired_or_from_the_future_beyond_the_leeway_is_refused(self):
        now = int(time.time())
        self.assert_refused_token(lambda nonce: self.token(nonce, exp=now - 180, iat=now - 600), "expired")
        self.assert_refused_token(lambda nonce: self.token(nonce, iat=now + 300, exp=now + 900), "expired")
        for changes in ({"exp": now - 60, "iat": now - 600}, {"iat": now + 60, "exp": now + 900}):
            finished = self.try_sign_in(lambda nonce: self.token(nonce, **changes))
            self.assertEqual(self.page_reason(finished), "", changes)

    def test_a_token_without_a_subject_is_refused(self):
        self.assert_refused_token(lambda nonce: self.token(nonce, drop=("sub",)), "no_subject")
        self.assert_refused_token(lambda nonce: self.token(nonce, sub=""), "no_subject")

    def test_an_unknown_kid_fetches_the_keys_at_most_once_a_minute_and_a_known_one_uses_those_kept(self):
        clock = [time.time()]
        self.patch(sso_oidc, "_now", side_effect=lambda: clock[0])
        keys = ISSUER + "/keys"

        def reason_with(**changes):
            return self.page_reason(self.try_sign_in(lambda nonce: self.token(nonce, **changes)))

        for _ in range(2):
            self.assertEqual(reason_with(), "")
        self.assertEqual(len(self.provider.fetched(keys)), 1)
        for _ in range(3):
            self.assertEqual(reason_with(kid="made-up-kid"), "bad_token")
        self.assertEqual(len(self.provider.fetched(keys)), 1)

        # apps/team/test_team_sso_oidc.py: a minute on, the provider has rotated to a new key.
        clock[0] += 61
        self.provider.jwks["keys"].append(self.provider.jwk(self.other_key, "harbor-test-key-2"))
        self.assertEqual(reason_with(key=self.other_key, kid="harbor-test-key-2"), "")
        self.assertEqual(len(self.provider.fetched(keys)), 2)
        for _ in range(2):
            self.assertEqual(reason_with(kid="another-made-up-kid"), "bad_token")
        self.assertEqual(len(self.provider.fetched(keys)), 2)


@sso_settings()
class Test_TeamSSOSignInState(SSOOidcMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.connection = self.saved()

    def started(self, browser=None):
        started = self.start(browser)
        self.assertEqual(started.status_code, 302)
        query = parse_qs(urlsplit(started["Location"]).query)
        self.provider.token = self.token(query["nonce"][0])
        return query["state"][0]

    def assert_nothing_recorded(self):
        row = TeamSSOConnection.objects.get(pk=self.connection.pk)
        self.assertIsNone(row.last_test_date)
        self.assertEqual(self.provider.fetched(ISSUER + "/token"), [])

    def test_a_state_works_once(self):
        state = self.started()
        first = self.owner_browser.get("/sso/oidc/callback", {"state": state, "code": "harbor-code"})
        self.assertEqual(first.status_code, 303)
        again = self.owner_browser.get("/sso/oidc/callback", {"state": state, "code": "harbor-code"})
        self.assertEqual(self.page_reason(again), "sign_in_expired")
        finished = self.owner_browser.get(first["Location"])
        self.assertEqual(self.page_reason(finished), "")
        self.assertEqual(self.page_reason(self.owner_browser.get(first["Location"])), "other_browser")

    def test_a_state_ten_minutes_old_is_refused(self):
        state = self.started()
        later = time.time() + 601
        with patch("time.time", return_value=later):
            late = self.owner_browser.get("/sso/oidc/callback", {"state": state, "code": "harbor-code"})
        self.assertEqual(self.page_reason(late), "sign_in_expired")
        self.assert_nothing_recorded()

    def test_a_sign_in_finished_in_another_browser_is_refused(self):
        for browser in (self.client_for(self.owner), self.client_for(self.manager), self.client_for(None)):
            state = self.started()
            returned = self.owner_browser.get("/sso/oidc/callback", {"state": state, "code": "harbor-code"})
            refused = browser.get(returned["Location"])
            self.assertEqual(self.page_reason(refused), "other_browser")
        self.assert_nothing_recorded()

    def test_a_state_for_another_teams_connection_is_refused_and_records_nothing(self):
        other = self.saved(self.other_team)
        state = self.started()
        kept = cache.get("social:sso-state:%s" % state)
        kept.update(connection_id=other.pk, public_id=other.public_id, team_id=self.other_team.pk)
        cache.set("social:sso-state:%s" % state, kept, 600)
        returned = self.owner_browser.get("/sso/oidc/callback", {"state": state, "code": "harbor-code"})
        finished = self.owner_browser.get(returned["Location"])
        self.assertEqual(self.page_reason(finished), "not_found")
        self.assertIsNone(TeamSSOConnection.objects.get(pk=other.pk).last_test_date)
        self.assert_nothing_recorded()

    def test_a_callback_with_no_state_or_the_providers_error_shows_why(self):
        missing = self.owner_browser.get("/sso/oidc/callback", {"code": "harbor-code"})
        self.assertEqual(self.page_reason(missing), "no_state")
        self.assert_nothing_recorded()

        state = self.started()
        returned = self.owner_browser.get(
            "/sso/oidc/callback",
            {"state": state, "error": "access_denied", "error_description": "<script>provider()</script>"},
        )
        finished = self.owner_browser.get(returned["Location"])
        self.assertEqual(self.page_reason(finished), "provider_refused")
        self.assertNotIn("provider()", finished.content.decode("utf-8"))
        self.assertNotIn("access_denied", finished.content.decode("utf-8"))
        self.assertEqual(
            TeamSSOConnection.objects.get(pk=self.connection.pk).last_test_error, "provider_refused"
        )
        self.assertEqual(self.provider.fetched(ISSUER + "/token"), [])

    def test_a_sign_in_for_a_purpose_this_server_doesnt_know_is_refused(self):
        self.assertEqual(self.page_reason(self.start(purpose="connect_account")), "unknown_purpose")
        state = social_auth.remember(
            "sso-state",
            {
                "protocol": "oidc",
                "purpose": "connect_account",
                "connection_id": self.connection.pk,
                "public_id": self.connection.public_id,
            },
        )
        refused = self.client_for(None).get("/sso/oidc/callback", {"state": state, "code": "harbor-code"})
        self.assertEqual(self.page_reason(refused), "unknown_purpose")
        self.assert_nothing_recorded()

    def test_the_sign_in_steps_are_rate_limited(self):
        for _ in range(30):
            self.assertEqual(self.start().status_code, 302)
        refused = self.start()
        self.assertEqual(refused.status_code, 429)
        self.assertEqual(self.page_reason(refused), "rate_limited")


@sso_settings()
class Test_TeamSSOTestSignsNobodyIn(SSOOidcMixin, TestCase):
    def test_a_test_sign_in_signs_nobody_in_and_makes_no_account_seat_or_identity(self):
        holder = self.person("oidcholder", email=EMAIL)
        self.saved()
        holder_browser = self.client_for(holder)
        owner_sessions = set(listed_sessions(self.owner.pk))
        holder_sessions = set(listed_sessions(holder.pk))
        counts = (User.objects.count(), TeamMember.objects.count(), SocialIdentity.objects.count())

        finished = self.try_sign_in()
        self.assertEqual(self.page_reason(finished), "")
        self.assertIn(EMAIL, finished.content.decode("utf-8"))
        self.assertEqual(
            (User.objects.count(), TeamMember.objects.count(), SocialIdentity.objects.count()), counts
        )
        self.assertEqual(int(self.owner_browser.session["_auth_user_id"]), self.owner.pk)
        self.assertEqual(int(holder_browser.session["_auth_user_id"]), holder.pk)
        self.assertEqual(set(listed_sessions(self.owner.pk)), owner_sessions)
        self.assertEqual(set(listed_sessions(holder.pk)), holder_sessions)
        self.assertFalse(TeamMember.objects.filter(user=holder).exists())

    def test_the_result_page_escapes_what_the_provider_said(self):
        self.saved()
        finished = self.try_sign_in(
            lambda nonce: self.token(
                nonce, name="<b>Maya</b>", sub='<img src="harbor">', email="<i>maya</i>@harbor.example"
            )
        )
        page = finished.content.decode("utf-8")
        self.assertEqual(self.page_reason(finished), "")
        self.assertIn("&lt;b&gt;Maya&lt;/b&gt;", page)
        for markup in ("<b>Maya", '<img src="harbor"', "<i>maya"):
            self.assertNotIn(markup, page)

    def email_note(self, response):
        """The reason word and the sentence the result page gives for an email people couldn't join with, or empty
        strings."""
        found = re.search(
            r'data-email-note="([^"]*)"[^>]*>([^<]*)<', response.content.decode("utf-8"), flags=re.DOTALL
        )
        return (found.group(1), found.group(2).strip()) if found else ("", "")

    def test_a_test_whose_email_people_couldnt_join_with_still_works_and_says_why(self):
        connection = self.saved()
        # apps/team/test_team_sso_oidc.py: these tests sign in more often than the rate limit lets one address do in
        # a minute, as Test_TeamSSOIdToken does.
        self.patch(social_auth, "rate_limited", return_value=False)
        sentences = {}
        for issuer, claims, note in (
            (ISSUER, {}, ""),
            (ISSUER, {"email_verified": True, "hd": "Harbor.example"}, ""),
            (ISSUER, {"email_verified": False}, "email_not_verified"),
            (ISSUER, {"email_verified": "false"}, "email_not_verified"),
            (ISSUER, {"hd": "bayport.example"}, "other_organization"),
            (GOOGLE_ISSUER, {}, "no_organization"),
            (GOOGLE_ISSUER, {"hd": "harbor.example"}, ""),
        ):
            self.provider_at(issuer)
            finished = self.try_sign_in(lambda nonce: self.token(nonce, iss=issuer, **claims))
            self.assertEqual((finished.status_code, self.page_reason(finished)), (200, ""), claims)
            said, sentence = self.email_note(finished)
            self.assertEqual(said, note, claims)
            self.assertEqual(bool(sentence), bool(note), claims)
            sentences.setdefault(note, set()).add(sentence)
            row = TeamSSOConnection.objects.get(pk=connection.pk)
            self.assertEqual(
                (row.last_test_error, row.tested_by, row.tested_email), (None, self.owner, EMAIL)
            )
            self.assertEqual(self.read(self.owner)["provider"]["test"]["state"], "worked")
        # apps/team/test_team_sso_oidc.py: each reason has a sentence of its own.
        notes = [sentence for note, said in sentences.items() if note for sentence in said]
        self.assertEqual(len(notes), 3)
        self.assertEqual(len(set(notes)), 3)


@sso_settings()
class Test_TeamSSODailyRefresh(SSOOidcMixin, TestCase):
    def refresh(self):
        from apps.team.tasks import RefreshTeamSSOMetadata

        RefreshTeamSSOMetadata()

    def test_a_failing_check_keeps_the_last_good_settings_and_says_so_once(self):
        connection = self.saved()
        good = connection.oidc_discovery
        self.provider.answers[ISSUER + sso_oidc.WELL_KNOWN] = requests.ConnectionError("no answer")
        for _ in range(2):
            self.refresh()
        row = TeamSSOConnection.objects.get(pk=connection.pk)
        self.assertEqual(row.oidc_discovery, good)
        self.assertIsNotNone(row.failing_since)
        self.assertEqual(row.check_error, "unreachable")
        self.assertTrue(self.read(self.owner)["provider"]["failing"])
        self.assertEqual(
            [action for action, _ in self.sso_actions()], ["sso_provider_saved", "sso_check_failing"]
        )

        del self.provider.answers[ISSUER + sso_oidc.WELL_KNOWN]
        self.provider.discovery["authorization_endpoint"] = ISSUER + "/v2/authorize"
        self.refresh()
        self.refresh()
        row = TeamSSOConnection.objects.get(pk=connection.pk)
        self.assertIsNone(row.failing_since)
        self.assertEqual(row.oidc_discovery["authorization_endpoint"], ISSUER + "/v2/authorize")
        self.assertEqual(
            [action for action, _ in self.sso_actions()],
            ["sso_provider_saved", "sso_check_failing", "sso_check_recovered"],
        )
        self.assertEqual(self.sso_actions()[-1][1], {"protocol": "oidc", "issuer_host": "idp.harbor.example"})

    def test_one_connection_whose_check_breaks_never_stops_the_others(self):
        third_owner = self.person("oidcthird")
        third_team = self.enterprise_team(third_owner, "Seawall Weekly")
        broken = self.saved(self.team)
        failing = self.saved(self.other_team)
        working = self.saved(third_team)
        for row in (broken, failing):
            TeamSSOConnection.objects.filter(pk=row.pk).update(oidc_issuer=ISSUER + "/%s" % row.pk)
            self.provider.answers[ISSUER + "/%s" % row.pk + sso_oidc.WELL_KNOWN] = (
                RuntimeError("a provider breaking the check") if row == broken else FakeResponse(status=500)
            )
        TeamSSOConnection.objects.update(checked_date=None)

        self.refresh()
        rows = {row.pk: row for row in TeamSSOConnection.objects.all()}
        self.assertIsNone(rows[broken.pk].checked_date)
        self.assertEqual(rows[failing.pk].check_error, "discovery_invalid")
        self.assertIsNotNone(rows[working.pk].checked_date)
        self.assertIsNone(rows[working.pk].failing_since)

    def test_only_active_enterprise_teams_providers_are_checked(self):
        connection = self.saved()
        plain = TeamSSOConnection.objects.create(
            team=self.plain_team,
            public_id=TeamSSOConnection.new_public_id(),
            protocol="oidc",
            oidc_issuer=ISSUER,
            oidc_discovery=connection.oidc_discovery,
        )
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        fetches = len(self.provider.calls)
        self.refresh()
        self.assertEqual(len(self.provider.calls), fetches)
        for row in TeamSSOConnection.objects.filter(pk__in=[connection.pk, plain.pk]):
            self.assertIsNone(row.failing_since)
        self.assertEqual(
            TeamSSOConnection.objects.get(pk=connection.pk).checked_date,
            connection.checked_date,
        )
