"""SCIM 2.0 for a Premium Team Enterprise team (apps/team/scim.py): the owner's token, the provider's requests at
/scim/v2/, a deactivation ending the seat through the code a manager's removal runs, the sweep that finishes what one
couldn't, and what a team's directory record changes at a sign in through its provider (apps/team/sso_people.py).
Every request goes through its real view and the real middleware; the identity provider is the one
apps/team/test_team_sso_oidc.py stands in for, the SCIM requests are the ones Okta and Microsoft Entra ID send, mail is
read from mail.outbox, and no test reaches the network or queues a real task.

The three lists these tests come from are in the S10 report; in short, it fails if:
- a request reads or changes another team's records, or anything at all with no token, a made up, malformed,
  replaced or cleared token, or for a team no longer on Premium Team Enterprise;
- the token is kept, logged, put in Activity or answered more than once;
- an unsupported filter answers everyone, a page past the end errors, or a count above the most is served whole;
- a body that isn't a bounded JSON object, or a known attribute of the wrong form, is saved;
- a request makes an account or a seat, bills, sends mail, ties a record without the provider's proof, moves a tie,
  or changes an account;
- Okta's or Entra's deactivation, or a DELETE, leaves the seat, its sessions, its connected apps or its account open;
- the owner's seat ends, or a seat given after a deactivation does, or the sweep ends anything where SCIM isn't on;
- a burst past the limit is served, one token's burst slows another's, or the site's other limits count a sync;
- an inactive record's person gets a seat by signing in, someone removed gets back by a request that only repeats
  active, or a record lets in someone on no verified domain, on another team or past the seat limit;
- a team with no token pays any query at a sign in, or one with a token more than one."""

import contextlib
import datetime
import hashlib
import json
import logging
import time
import types
from unittest.mock import patch

import redis
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core import mail
from django.core.cache import cache
from django.core.cache.backends import base as cache_base
from django.core.cache.backends import locmem as cache_locmem
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.profile.models import Profile
from apps.profile.session_index import (
    end_sessions,
    list_key,
    listed_sessions,
    session_server,
)
from apps.team import scim, sso_people
from apps.team.grants import grant_team_pro
from apps.team.models import (
    Team,
    TeamActivity,
    TeamDirectoryUser,
    TeamIdentity,
    TeamMember,
    TeamSSOConnection,
)
from apps.team.test_team_sso_accounts import AccountsMixin
from apps.team.test_team_sso_oidc import ISSUER
from apps.team.test_team_sso_require import require_settings

# apps/team/test_team_scim.py: the block of ids these tests give accounts, teams, connections, domains, identities,
# locks and directory records, which nobody else's tests use.
SCIM_TEST_IDS = (
    ("auth_user", 974000),
    ("team_team", 974000),
    ("team_teamssoconnection", 974000),
    ("team_teamdomain", 974000),
    ("team_teamidentity", 974000),
    ("team_teamaccountlock", 974000),
    ("team_teamdirectoryuser", 974000),
)
FIRST_ID = 974000
LAST_ID = 974499
SCIM_JSON = "application/scim+json"
OKTA = "Okta SCIM Client 1.0.0"
ENTRA = "Microsoft Azure AD SCIM Client"
PATCH_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
# apps/team/test_team_scim.py: the address a provider's request arrives from, as the load balancer records it.
PROVIDER_ADDRESS = "198.51.100.40"
ANOTHER_ADDRESS = "198.51.100.41"
# apps/team/test_team_scim.py: a moment that starts a minute, for scim.py's clock.
A_MINUTE = 1900000020.0
INACTIVE_SENTENCE = "Your team's directory doesn't list you as active. Ask your administrator."


def okta_user(user_name, active=True, **more):
    """The body Okta's SCIM 2.0 app sends to create a user, password and group list included."""
    body = {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
        "userName": user_name,
        "name": {"givenName": "Ana", "familyName": "Ruiz"},
        "emails": [{"primary": True, "value": user_name, "type": "work"}],
        "displayName": "Ana Ruiz",
        "locale": "en-US",
        "externalId": "00u%s" % hashlib.sha256(user_name.encode()).hexdigest()[:12],
        "groups": [],
        "password": "a-password-okta-sends",
        "active": active,
    }
    body.update(more)
    return body


def entra_user(user_name, active=True):
    """The body Microsoft Entra ID's provisioning sends to create a user, with its enterprise extension."""
    return {
        "schemas": [
            "urn:ietf:params:scim:schemas:core:2.0:User",
            "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User",
        ],
        "externalId": user_name.split("@")[0],
        "userName": user_name,
        "active": active,
        "displayName": "Ana Ruiz",
        "emails": [{"primary": True, "type": "work", "value": user_name}],
        "meta": {"resourceType": "User"},
        "name": {"formatted": "Ana Ruiz", "familyName": "Ruiz", "givenName": "Ana"},
        "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User": {"department": "News"},
    }


def patch_ops(*operations):
    return {"schemas": [PATCH_SCHEMA], "Operations": list(operations)}


def unknown_token(number):
    """A token in the right form that no team holds, one for each number."""
    return "scim_" + ("unknown%s" % number).ljust(43, "x")


class ScimMixin(AccountsMixin):
    """apps/team/test_team_scim.py: S9a's Harbor Dispatch (Premium Team Enterprise, provider saved, harbor.example
    verified) with SCIM on, its token made by its owner through the Security tab's endpoint."""

    test_ids = SCIM_TEST_IDS

    def setUp(self):
        # apps/team/test_team_scim.py: a cache store of the test's own, so what scim.py counts and marks there by
        # token and by address starts empty, and is cleared with that store alone afterwards.
        own_cache = override_settings(
            CACHES={
                "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": self.id()}
            }
        )
        own_cache.enable()
        self.addCleanup(own_cache.disable)
        self.addCleanup(cache.clear)
        super().setUp()
        mail.outbox = []
        self.scim_token = self.make_token()

    def end_block_sessions(self):
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def make_token(self, user=None, team=None):
        answer = self.post(user or self.owner, "sso/scim_token", team_id=(team or self.team).pk)
        self.assertEqual(answer["code"], 1, answer)
        return answer["scim_token"]

    def scim(self, method, path, body=None, token=None, raw=None, agent=OKTA, **headers):
        """A request of the team's identity provider to /scim/v2/<path>, with the team's token unless token says
        otherwise ("" for none), and what it queued once committed."""
        token = self.scim_token if token is None else token
        if token:
            headers["HTTP_AUTHORIZATION"] = "Bearer " + token
        client = Client(HTTP_USER_AGENT=agent) if agent else Client()
        self.last_client = client
        if method == "GET":
            return self.committed(lambda: client.get("/scim/v2/" + path, body or {}, **headers))
        data = raw if raw is not None else (json.dumps(body) if body is not None else "")
        send = getattr(client, method.lower())
        return self.committed(lambda: send("/scim/v2/" + path, data, content_type=SCIM_JSON, **headers))

    def answer(self, response):
        self.assertEqual(response["Content-Type"], SCIM_JSON, response.content[:300])
        return json.loads(response.content) if response.content else None

    def create(self, user_name, active=True, token=None, **more):
        response = self.scim("POST", "Users", okta_user(user_name, active=active, **more), token=token)
        self.assertEqual(response.status_code, 201, response.content[:400])
        return self.answer(response)

    def record(self, user_name, team=None):
        return TeamDirectoryUser.objects.get(team=team or self.team, user_name_key=user_name.lower())

    def deactivate(self, resource, token=None):
        """Okta's deactivation: a path-less replace of active."""
        response = self.scim(
            "PATCH",
            "Users/%s" % resource["id"],
            patch_ops({"op": "replace", "value": {"active": False}}),
            token=token,
        )
        self.assertEqual(response.status_code, 200, response.content[:400])
        return self.answer(response)

    def activate(self, resource):
        response = self.scim(
            "PATCH", "Users/%s" % resource["id"], patch_ops({"op": "replace", "value": {"active": True}})
        )
        self.assertEqual(response.status_code, 200, response.content[:400])
        return self.answer(response)

    def error(self, response, status, scim_type=None):
        body = self.answer(response)
        self.assertEqual(response.status_code, status, body)
        self.assertEqual(body["schemas"], ["urn:ietf:params:scim:api:messages:2.0:Error"])
        self.assertEqual(body["status"], str(status))
        self.assertTrue(body["detail"])
        if scim_type:
            self.assertEqual(body.get("scimType"), scim_type, body)
        return body

    def directory_actions(self, team=None):
        return list(
            TeamActivity.objects.filter(
                team=team or self.team, action__in=["member_removed", "scim_owner_kept"]
            )
            .order_by("pk")
            .values_list("actor_id", "action", "details")
        )

    def enterprise_with_token(self, team):
        """Another team's own provider saved and SCIM token made."""
        self.saved(team)
        return self.make_token(team.owner, team)

    def linked(self, name, team=None):
        """A teammate whose account existed, linked to Harbor's provider by name@harbor.example, holding Team Pro."""
        user = self.existed(name)
        grant_team_pro(TeamMember.objects.get(team=self.team, user=user))
        return user

    def seat_status(self, user, team=None):
        return TeamMember.objects.get(team=team or self.team, user=user).status


@require_settings()
class Test_ScimToken(ScimMixin, TestCase):
    def test_only_the_owner_of_an_enterprise_team_with_a_provider_makes_a_token(self):
        outsider = self.person("scimoutsider")
        for user, team, reason in (
            (self.manager, self.team, "not_allowed"),
            (self.member, self.team, "not_allowed"),
            (outsider, self.team, "not_found"),
            (self.plain_owner, self.plain_team, "enterprise_only"),
            (self.other_owner, self.other_team, "provider_not_saved"),
        ):
            with self.subTest(user=user.username):
                answer = self.post(user, "sso/scim_token", team_id=team.pk)
                self.assert_refused(answer, reason)
                self.assertNotIn("scim_token", answer)
                if reason != "provider_not_saved":
                    self.assert_refused(self.post(user, "sso/scim_off", team_id=team.pk), reason)
        self.assertFalse(
            TeamSSOConnection.objects.filter(scim_token_hash__isnull=False).exclude(team=self.team)
        )
        self.assertEqual(self.scim("GET", "Users").status_code, 200)

        # The owner reads the state; a manager reads nothing of it.
        self.assertIsNone(self.read(self.manager)["scim"])
        state = self.read(self.owner)["scim"]
        self.assertEqual(
            (state["on"], state["token_hint"], state["token_by"]["user_id"], state["can_change"]),
            (True, self.scim_token[-4:], self.owner.pk, True),
        )
        self.assertEqual(state["base_url"], "https://%s/scim/v2" % Site.objects.get_current().domain)
        refused = self.read(self.other_owner, team=self.other_team)["scim"]
        self.assertEqual((refused["on"], refused["can_change"]), (False, False))
        self.assertEqual(refused["refusal"]["reason"], "provider_not_saved")

    def test_the_token_is_answered_once_and_kept_only_as_its_hash(self):
        with patch("utils.log.user") as user_lines, patch("utils.log.info") as info_lines:
            answer = self.post(self.owner, "sso/scim_token", team_id=self.team.pk)
            token = answer["scim_token"]
            self.assertRegex(token, r"^scim_[A-Za-z0-9_-]{43}$")
            self.assertEqual(self.scim("GET", "Users", token=token).status_code, 200)
            read = json.dumps(self.read(self.owner))
        lines = " ".join(str(call) for call in user_lines.call_args_list + info_lines.call_args_list)
        stored = TeamSSOConnection.objects.get(team=self.team)
        self.assertEqual(stored.scim_token_hash, hashlib.sha256(token.encode()).hexdigest())
        self.assertNotIn(token, read)
        self.assertNotIn(token[5:], read)
        self.assertNotIn(token[5:], lines)
        details = json.dumps(
            list(TeamActivity.objects.filter(team=self.team).values_list("details", flat=True))
        )
        self.assertNotIn(token[5:], details)
        self.assertNotIn(
            token[5:],
            json.dumps(TeamSSOConnection.objects.filter(team=self.team).values().first(), default=str),
        )
        made = list(
            TeamActivity.objects.filter(team=self.team, action="scim_token_made")
            .order_by("pk")
            .values_list("details", flat=True)
        )
        self.assertEqual(made, [{"replaced": False}, {"replaced": True}])

    def test_a_replaced_or_turned_off_token_stops_at_once_and_the_records_stay(self):
        first = self.scim_token
        self.create("ana@harbor.example")
        second = self.make_token()
        self.error(self.scim("GET", "Users", token=first), 401)
        self.assertEqual(self.scim("GET", "Users", token=second).status_code, 200)

        self.assertEqual(self.post(self.owner, "sso/scim_off", team_id=self.team.pk)["code"], 1)
        self.error(self.scim("GET", "Users", token=second), 401)
        self.error(self.scim("POST", "Users", okta_user("bo@harbor.example"), token=second), 401)
        self.assertEqual(TeamDirectoryUser.objects.filter(team=self.team).count(), 1)
        self.assertFalse(self.read(self.owner)["scim"]["on"])
        self.assertEqual(self.read(self.owner)["scim"]["people"], 1)
        # Turning off what is off answers the same and logs nothing more.
        self.assertEqual(self.post(self.owner, "sso/scim_off", team_id=self.team.pk)["code"], 1)
        self.assertEqual(TeamActivity.objects.filter(team=self.team, action="scim_turned_off").count(), 1)

    def test_removing_the_provider_turns_scim_off_and_keeps_the_records(self):
        self.create("ana@harbor.example")
        self.assertEqual(self.remove()["code"], 1)
        self.error(self.scim("GET", "Users"), 401)
        self.assertEqual(TeamDirectoryUser.objects.filter(team=self.team).count(), 1)
        self.assertEqual(self.actions("scim_turned_off"), [(self.owner.pk, {"provider_removed": True})])
        # With the provider saved again, a token needs making again.
        self.saved()
        self.assertFalse(self.read(self.owner)["scim"]["on"])

    def test_the_last_request_is_noted_at_most_once_a_minute(self):
        self.scim("GET", "Users")
        noted = TeamSSOConnection.objects.get(team=self.team).scim_last_request_date
        self.assertIsNotNone(noted)
        recent = datetime.datetime.now() - datetime.timedelta(seconds=30)
        TeamSSOConnection.objects.filter(team=self.team).update(scim_last_request_date=recent)
        with CaptureQueriesContext(connection) as queries:
            self.scim("GET", "Users")
        self.assertEqual(TeamSSOConnection.objects.get(team=self.team).scim_last_request_date, recent)
        self.assertFalse([query for query in queries if query["sql"].startswith("UPDATE")])
        TeamSSOConnection.objects.filter(team=self.team).update(
            scim_last_request_date=recent - datetime.timedelta(minutes=1)
        )
        self.scim("GET", "Users")
        self.assertGreater(TeamSSOConnection.objects.get(team=self.team).scim_last_request_date, recent)
        self.assertIsNotNone(self.read(self.owner)["scim"]["last_request_date"])


@require_settings()
class Test_ScimRequests(ScimMixin, TestCase):
    def test_no_token_a_made_up_one_or_one_in_the_wrong_form_reads_nothing(self):
        self.create("ana@harbor.example")
        made_up = "scim_" + "A" * 43
        for header in (
            None,
            "Basic " + self.scim_token,
            "Bearer",
            "Bearer ",
            "Bearer " + made_up,
            "Bearer " + self.scim_token[:-1],
            "Bearer " + self.scim_token + "A",
            "Bearer " + self.scim_token[5:],
            "Bearer " + self.scim_token.replace("scim_", "SCIM_"),
            "Bearer " + "x" * 10000,
        ):
            with self.subTest(header=(header or "")[:20]):
                headers = {"HTTP_AUTHORIZATION": header} if header is not None else {}
                for method, path, body in (
                    ("GET", "Users", None),
                    ("POST", "Users", okta_user("bo@harbor.example")),
                    ("DELETE", "Users/%s" % self.record("ana@harbor.example").scim_id, None),
                ):
                    response = self.scim(method, path, body, token="", **headers)
                    self.error(response, 401)
                    self.assertTrue(response["WWW-Authenticate"].startswith("Bearer"))
        self.assertEqual(TeamDirectoryUser.objects.filter(team=self.team).count(), 1)
        self.assertTrue(self.record("ana@harbor.example").active)

    def test_a_team_no_longer_enterprise_is_refused_and_changes_nothing(self):
        ana = self.create("ana@harbor.example")
        for change in ({"plan": Team.PLAN_TEAM}, {"status": Team.STATUS_INACTIVE}, {"owner_id": None}):
            with self.subTest(change=change):
                before = Team.objects.filter(pk=self.team.pk).values("plan", "status", "owner_id").first()
                Team.objects.filter(pk=self.team.pk).update(**change)
                self.error(self.scim("GET", "Users"), 403)
                self.error(self.scim("POST", "Users", okta_user("bo@harbor.example")), 403)
                self.error(self.scim("DELETE", "Users/%s" % ana["id"]), 403)
                Team.objects.filter(pk=self.team.pk).update(**before)
        self.assertEqual(
            list(TeamDirectoryUser.objects.filter(team=self.team).values_list("user_name", flat=True)),
            ["ana@harbor.example"],
        )
        self.assertEqual(self.scim("GET", "Users/%s" % ana["id"]).status_code, 200)

    def test_a_token_reads_and_changes_only_its_own_teams_directory(self):
        ana = self.create("ana@harbor.example")
        bayport = self.enterprise_with_token(self.other_team)
        theirs = self.create("cal@bayport.example", token=bayport)

        self.error(self.scim("GET", "Users/%s" % ana["id"], token=bayport), 404)
        self.error(
            self.scim("PUT", "Users/%s" % ana["id"], okta_user("x@bayport.example"), token=bayport), 404
        )
        self.error(
            self.scim(
                "PATCH",
                "Users/%s" % ana["id"],
                patch_ops({"op": "replace", "value": {"active": False}}),
                token=bayport,
            ),
            404,
        )
        self.error(self.scim("DELETE", "Users/%s" % ana["id"], token=bayport), 404)
        found = self.answer(
            self.scim("GET", "Users", {"filter": 'userName eq "ana@harbor.example"'}, token=bayport)
        )
        self.assertEqual((found["totalResults"], found["Resources"]), (0, []))
        listed = self.answer(self.scim("GET", "Users", token=bayport))
        self.assertEqual([resource["id"] for resource in listed["Resources"]], [theirs["id"]])
        # The same userName on another team is that team's own record.
        self.create("cal@bayport.example")
        self.assertTrue(self.record("ana@harbor.example").active)
        self.assertEqual(self.record("ana@harbor.example").user_name, "ana@harbor.example")

    def test_only_the_two_equality_filters_are_served(self):
        self.create("Ana@Harbor.example", externalId="00uana")
        self.create("bo@harbor.example", externalId="00ubo")
        for text, expected in (
            ('userName eq "ana@harbor.example"', ["Ana@Harbor.example"]),
            ('USERNAME EQ "ANA@HARBOR.EXAMPLE"', ["Ana@Harbor.example"]),
            ('externalId eq "00ubo"', ["bo@harbor.example"]),
            ('externalId eq "00UBO"', []),
            ('userName eq "nobody@harbor.example"', []),
        ):
            with self.subTest(text=text):
                found = self.answer(self.scim("GET", "Users", {"filter": text}))
                self.assertEqual([resource["userName"] for resource in found["Resources"]], expected)
        for text in (
            "userName pr",
            'userName co "ana"',
            'userName sw "a"',
            'userName eq "ana@harbor.example" or userName eq "bo@harbor.example"',
            'emails.value eq "ana@harbor.example"',
            "userName eq ana@harbor.example",
            'displayName eq "Ana Ruiz"',
            "",
            'userName eq "\\x"',
        ):
            with self.subTest(text=text):
                self.error(self.scim("GET", "Users", {"filter": text}), 400, "invalidFilter")

    def test_paging_is_stable_and_bounded(self):
        names = ["p%s@harbor.example" % number for number in range(5)]
        for name in names:
            self.create(name)

        def page(**query):
            return self.answer(self.scim("GET", "Users", {key: str(value) for key, value in query.items()}))

        first, second = page(startIndex=1, count=2), page(startIndex=3, count=2)
        self.assertEqual([r["userName"] for r in first["Resources"] + second["Resources"]], names[:4])
        self.assertEqual((first["totalResults"], first["startIndex"], first["itemsPerPage"]), (5, 1, 2))
        past = page(startIndex=99, count=2)
        self.assertEqual((past["totalResults"], past["Resources"], past["itemsPerPage"]), (5, [], 0))
        total = page(count=0)
        self.assertEqual((total["totalResults"], total["Resources"]), (5, []))
        self.assertEqual([r["userName"] for r in page(startIndex=0, count=1)["Resources"]], names[:1])
        self.assertEqual(len(page()["Resources"]), 5)
        with patch.object(scim, "MAX_COUNT", 3):
            self.assertEqual(len(page(count=500)["Resources"]), 3)
        for query in ({"startIndex": "one"}, {"count": "1.5"}):
            with self.subTest(query=query):
                self.error(self.scim("GET", "Users", query), 400, "invalidValue")

    def test_bodies_are_json_objects_of_bounded_size_with_checked_types(self):
        ana = self.create("ana@harbor.example")
        for raw in ("[]", '"ana"', "{not json", b"\xff\xfe{}", "null", "17"):
            with self.subTest(raw=raw):
                self.error(self.scim("POST", "Users", raw=raw), 400, "invalidSyntax")
                self.error(self.scim("PUT", "Users/%s" % ana["id"], raw=raw), 400, "invalidSyntax")
        huge = json.dumps(okta_user("big@harbor.example", displayName="x" * (65 * 1024)))
        self.error(self.scim("POST", "Users", raw=huge), 413)
        for wrong in (
            {"userName": 17},
            {"userName": ""},
            {"userName": "x" * 256 + "@harbor.example"},
            {"active": "maybe"},
            {"active": None},
            {"emails": "ana@harbor.example"},
            {"emails": [{"value": 17}]},
            {"emails": [{"value": "a@harbor.example"}] * 11},
            {"emails": [{"value": "a@harbor.example", "primary": "perhaps"}]},
            {"externalId": 17},
            {"name": "Ana Ruiz"},
            {"displayName": ["Ana"]},
        ):
            with self.subTest(wrong=str(wrong)[:40]):
                self.error(
                    self.scim("POST", "Users", okta_user("wrong@harbor.example", **wrong)),
                    400,
                    "invalidValue",
                )
                self.error(
                    self.scim("PUT", "Users/%s" % ana["id"], okta_user("ana@harbor.example", **wrong)),
                    400,
                    "invalidValue",
                )
        self.assertFalse(
            TeamDirectoryUser.objects.filter(team=self.team, user_name_key="wrong@harbor.example")
        )
        self.assertEqual(self.record("ana@harbor.example").display_name, "Ana Ruiz")
        # A body read whatever content type it names.
        plain = self.committed(
            lambda: Client(HTTP_USER_AGENT=OKTA).post(
                "/scim/v2/Users",
                json.dumps(okta_user("plain@harbor.example")),
                content_type="application/json",
                HTTP_AUTHORIZATION="Bearer " + self.scim_token,
            )
        )
        self.assertEqual(plain.status_code, 201)

    def test_groups_unknown_paths_and_methods_answer_in_the_scim_shape(self):
        for path in ("Groups", "Groups/", "Groups/abc", "Groups?filter=x"):
            with self.subTest(path=path):
                body = self.error(self.scim("GET", path), 404)
                self.assertEqual(
                    body["detail"], "Groups are not provisioned. Turn off group provisioning for this app."
                )
        self.error(self.scim("POST", "Groups", {"displayName": "Desk"}), 404)
        self.error(self.scim("GET", "Bulk"), 404)
        self.error(self.scim("GET", "Users/not-an-id"), 404)
        self.error(self.scim("DELETE", "Users"), 405)
        self.error(self.scim("POST", "ServiceProviderConfig", {}), 405)
        config = self.answer(self.scim("GET", "ServiceProviderConfig"))
        self.assertEqual(
            (
                config["patch"]["supported"],
                config["filter"],
                config["bulk"]["supported"],
                config["sort"]["supported"],
                config["etag"]["supported"],
                config["changePassword"]["supported"],
            ),
            (True, {"supported": True, "maxResults": 200}, False, False, False, False),
        )
        types = self.answer(self.scim("GET", "ResourceTypes"))
        self.assertEqual([kind["id"] for kind in types["Resources"]], ["User"])
        schemas = self.answer(self.scim("GET", "Schemas"))
        attributes = [attribute["name"] for attribute in schemas["Resources"][0]["attributes"]]
        self.assertEqual(attributes, ["userName", "externalId", "name", "displayName", "emails", "active"])

    def test_a_request_makes_no_session_and_sets_no_cookie(self):
        ana = self.create("ana@harbor.example")
        for method, path, body in (
            ("GET", "Users", None),
            ("POST", "Users", okta_user("bo@harbor.example")),
            (
                "PATCH",
                "Users/%s" % ana["id"],
                patch_ops({"op": "replace", "path": "displayName", "value": "A"}),
            ),
            ("GET", "Groups", None),
            ("GET", "Users", None),
        ):
            with self.subTest(method=method, path=path):
                response = self.scim(method, path, body)
                self.assertEqual(dict(response.cookies), {})
                self.assertEqual(dict(self.last_client.cookies), {})
        self.assertEqual(dict(self.scim("GET", "Users", token="").cookies), {})

    def test_a_burst_past_the_limit_is_refused_for_that_token_alone(self):
        bayport = self.enterprise_with_token(self.other_team)
        with patch.object(scim, "REQUESTS_PER_MINUTE", 3):
            statuses = [self.scim("GET", "Users").status_code for _ in range(3)]
            refused = self.scim("GET", "Users")
            served = self.scim("GET", "Users", token=bayport)
            created = self.scim("POST", "Users", okta_user("late@harbor.example"))
        self.assertEqual(statuses, [200, 200, 200])
        self.error(refused, 429)
        self.assertTrue(1 <= int(refused["Retry-After"]) <= 60)
        self.assertEqual(served.status_code, 200)
        self.error(created, 429)
        self.assertFalse(TeamDirectoryUser.objects.filter(user_name_key="late@harbor.example"))

    def test_a_team_keeps_at_most_its_limit_of_records(self):
        with patch.object(TeamDirectoryUser, "MAX_PER_TEAM", 2):
            self.create("ana@harbor.example")
            self.create("bo@harbor.example")
            self.error(self.scim("POST", "Users", okta_user("cy@harbor.example")), 400)
            # Another team's directory is its own.
            self.create("dee@bayport.example", token=self.enterprise_with_token(self.other_team))
        self.assertEqual(TeamDirectoryUser.objects.filter(team=self.team).count(), 2)

    @override_settings(TEST_DEBUG=False, DEBUG_QUERIES=True)
    def test_no_log_line_holds_a_requests_query_body_or_token(self):
        """Every line logged while SCIM requests are served and refused, through every middleware as in production,
        with the SQL log on."""
        self.create("ana@harbor.example")
        made_up = "scim_" + "B" * 43
        query = {"filter": 'userName eq "ana@harbor.example"'}
        # apps/team/test_team_scim.py: the site's own log at the level production writes it (newsblur_web/settings.py
        # LOGGING); the test settings leave it at the root's.
        site_log = logging.getLogger("newsblur")
        self.addCleanup(site_log.setLevel, site_log.level)
        site_log.setLevel(logging.DEBUG)
        lines = []
        handle = logging.Logger.handle

        def recorded(logger, record):
            lines.append(record.getMessage())
            return handle(logger, record)

        sent_from = {"HTTP_X_FORWARDED_FOR": PROVIDER_ADDRESS}
        with patch.object(logging.Logger, "handle", recorded), CaptureQueriesContext(connection):
            answers = [
                self.scim("GET", "Users", query, **sent_from),
                self.scim("GET", "Users", query, token=made_up, **sent_from),
                self.scim("GET", "Users", query, token="", **sent_from),
                self.scim("POST", "Users", okta_user("bo@harbor.example"), **sent_from),
                self.scim("POST", "Users", okta_user("cy@harbor.example"), token=made_up, **sent_from),
            ]
        self.assertEqual([answer.status_code for answer in answers], [200, 401, 401, 201, 401])
        self.assertEqual(self.answer(answers[0])["totalResults"], 1)
        logged = "\n".join(lines)
        # apps/team/test_team_scim.py: the refusals are logged, by their path alone.
        self.assertIn("/scim/v2/Users", logged)
        for held in ("harbor.example", "Bearer", self.scim_token[5:], made_up[5:], "a-password-okta-sends"):
            with self.subTest(held=held[:12]):
                self.assertNotIn(held, logged)

    @contextlib.contextmanager
    def stores_spied(self):
        """The Redis commands sent, and scim.py's calls of the cache, while it is open."""
        sent = []
        send = redis.connection.Connection.send_packed_command

        def recorded(redis_connection, command, *args, **kwargs):
            sent.append(command)
            return send(redis_connection, command, *args, **kwargs)

        with patch.object(redis.connection.Connection, "send_packed_command", recorded), patch.object(
            scim, "cache", wraps=cache
        ) as scim_cache:
            yield sent, scim_cache

    def clock_at(self, seconds):
        """Holds scim.py's clock this many seconds after A_MINUTE."""
        if not hasattr(self, "clock"):
            patcher = patch.object(scim, "time")
            self.clock = patcher.start()
            self.addCleanup(patcher.stop)
        self.clock.time.return_value = A_MINUTE + seconds

    def from_address(self, address, token, method="GET", body=None, path="Users", **headers):
        """A request of the provider from address with token ("" for none), and the queries it cost."""
        with CaptureQueriesContext(connection) as queries:
            response = self.scim(method, path, body, token=token, HTTP_X_FORWARDED_FOR=address, **headers)
        return response, len(queries)

    def quiet_for(self, span):
        """The team's directory sends nothing for span: the clock this test's cache store reads, and dates expiries by
        (django/core/cache/backends/base.py and locmem.py), moves on by span, and the team's last request is dated
        that long ago. scim.py's minute clock (clock_at) is left where it is."""
        real_time = time.time
        moved = types.SimpleNamespace(time=lambda: real_time() + span.total_seconds())
        for module in (cache_base, cache_locmem):
            patcher = patch.object(module, "time", moved)
            patcher.start()
            self.addCleanup(patcher.stop)
        TeamSSOConnection.objects.filter(team=self.team).update(
            scim_last_request_date=datetime.datetime.now() - span
        )

    @override_settings(TEST_DEBUG=False)
    def test_no_token_costs_nothing_an_unknown_one_a_lookup_and_a_count_and_a_served_one_one_more_read(self):
        """Through every middleware as in production: without a token in the right form no query and nothing read or
        written; an unknown one costs one indexed lookup and its address's count; a served request reads the cache
        once besides its own limit, and marks its token only when it notes the request."""
        query = {"filter": 'userName eq "ana@harbor.example"'}
        for header, lookups, calls in (
            (None, 0, []),
            ("Bearer scim_short", 0, []),
            ("Basic " + self.scim_token, 0, []),
            ("Bearer " + unknown_token(0), 1, ["get_many", "add"]),
        ):
            with self.subTest(header=(header or "")[:12]):
                headers = {"HTTP_X_FORWARDED_FOR": PROVIDER_ADDRESS}
                if header:
                    headers["HTTP_AUTHORIZATION"] = header
                with self.stores_spied() as (sent, scim_cache), CaptureQueriesContext(connection) as queries:
                    response = self.scim("GET", "Users", query, token="", **headers)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(len(queries), lookups, [each["sql"] for each in queries])
                if lookups:
                    self.assertIn('FROM "team_teamssoconnection"', queries[0]["sql"])
                    self.assertIn('"scim_token_hash" =', queries[0]["sql"])
                self.assertEqual(sent, [])
                self.assertEqual([call[0] for call in scim_cache.method_calls], calls)

        reads, marks = [], []
        for _ in range(2):
            with self.stores_spied() as (sent, scim_cache):
                response = self.scim("GET", "Users", query, HTTP_X_FORWARDED_FOR=PROVIDER_ADDRESS)
            self.assertEqual(response.status_code, 200)
            calls = [call[0] for call in scim_cache.method_calls]
            reads.append(calls.count("get") + calls.count("get_many"))
            marks.append(calls.count("set"))
        self.assertEqual((reads, marks), ([1, 1], [1, 0]))

    def test_an_address_past_its_limit_of_unknown_tokens_is_refused_before_any_lookup_until_its_minute_ends(
        self,
    ):
        self.clock_at(15)
        with patch.object(scim, "FAILED_LOOKUPS_PER_MINUTE", 3):
            looked_up = [self.from_address(PROVIDER_ADDRESS, unknown_token(n)) for n in range(3)]
            refused, refused_queries = self.from_address(PROVIDER_ADDRESS, unknown_token(3))
            elsewhere = self.from_address(ANOTHER_ADDRESS, unknown_token(4))
            self.clock_at(59)
            late, late_queries = self.from_address(PROVIDER_ADDRESS, unknown_token(5))
            self.clock_at(60)
            next_minute = self.from_address(PROVIDER_ADDRESS, unknown_token(6))

        self.assertEqual([(response.status_code, cost) for response, cost in looked_up], [(401, 1)] * 3)
        self.error(refused, 429)
        self.assertEqual((refused["Retry-After"], refused_queries), ("45", 0))
        self.assertEqual((elsewhere[0].status_code, elsewhere[1]), (401, 1))
        self.error(late, 429)
        self.assertEqual((late["Retry-After"], late_queries), ("1", 0))
        self.assertEqual((next_minute[0].status_code, next_minute[1]), (401, 1))

    def test_a_token_accepted_before_is_served_where_its_address_is_past_the_limit(self):
        """A provider sends every team's requests from a few shared addresses: a token never accepted waits there for
        the next minute, one accepted before reads and writes as before."""
        self.clock_at(15)
        bayport = self.enterprise_with_token(self.other_team)
        with patch.object(scim, "FAILED_LOOKUPS_PER_MINUTE", 3):
            accepted = self.from_address(PROVIDER_ADDRESS, self.scim_token)[0]
            for n in range(3):
                self.from_address(PROVIDER_ADDRESS, unknown_token(n))
            read = self.from_address(PROVIDER_ADDRESS, self.scim_token)[0]
            written = self.from_address(
                PROVIDER_ADDRESS, self.scim_token, "POST", okta_user("ana@harbor.example")
            )[0]
            never_accepted, its_queries = self.from_address(PROVIDER_ADDRESS, bayport)
            self.clock_at(60)
            next_minute = self.from_address(PROVIDER_ADDRESS, bayport)[0]

        self.assertEqual((accepted.status_code, read.status_code, written.status_code), (200, 200, 201))
        self.assertTrue(self.record("ana@harbor.example").active)
        self.error(never_accepted, 429)
        self.assertEqual(its_queries, 0)
        self.assertEqual(next_minute.status_code, 200)

    def test_a_quiet_teams_next_push_is_served_at_once_where_its_address_is_past_the_limit(self):
        """A provider that pushes only when something changes can leave a team quiet for weeks. Its next push, here a
        deactivation, is looked up and served at once from an address another tenant's tokens took past the limit.
        """
        self.clock_at(15)
        with patch.object(scim, "FAILED_LOOKUPS_PER_MINUTE", 3):
            created = self.from_address(
                PROVIDER_ADDRESS, self.scim_token, "POST", okta_user("ana@harbor.example")
            )[0]
            self.quiet_for(datetime.timedelta(days=14))
            for n in range(3):
                self.from_address(PROVIDER_ADDRESS, unknown_token(n))
            past = self.from_address(PROVIDER_ADDRESS, unknown_token(3))[0]
            pushed = self.from_address(
                PROVIDER_ADDRESS,
                self.scim_token,
                "PATCH",
                patch_ops({"op": "replace", "value": {"active": False}}),
                path="Users/%s" % self.answer(created)["id"],
            )[0]

        self.assertEqual((created.status_code, past.status_code, pushed.status_code), (201, 429, 200))
        self.assertFalse(self.record("ana@harbor.example").active)

    def test_a_token_quiet_for_longer_than_its_mark_lasts_waits_out_the_minute_then_is_marked_again(self):
        self.clock_at(15)
        with patch.object(scim, "FAILED_LOOKUPS_PER_MINUTE", 3):
            accepted = self.from_address(PROVIDER_ADDRESS, self.scim_token)[0]
            self.quiet_for(datetime.timedelta(seconds=scim.ACCEPTED_FOR) + datetime.timedelta(days=1))
            for n in range(3):
                self.from_address(PROVIDER_ADDRESS, unknown_token(n))
            waits, its_queries = self.from_address(PROVIDER_ADDRESS, self.scim_token)
            self.clock_at(60)
            served = self.from_address(PROVIDER_ADDRESS, self.scim_token)[0]
            for n in range(3, 6):
                self.from_address(PROVIDER_ADDRESS, unknown_token(n))
            past = self.from_address(PROVIDER_ADDRESS, unknown_token(6))[0]
            marked_again = self.from_address(PROVIDER_ADDRESS, self.scim_token)[0]

        self.assertEqual(accepted.status_code, 200)
        self.error(waits, 429)
        self.assertEqual(its_queries, 0)
        self.assertEqual((served.status_code, past.status_code, marked_again.status_code), (200, 429, 200))

    def test_no_token_or_one_in_the_wrong_form_is_never_counted_or_stored(self):
        self.clock_at(15)
        wrong = (
            {},
            {"HTTP_AUTHORIZATION": "Basic " + self.scim_token},
            {"HTTP_AUTHORIZATION": "Bearer scim_short"},
            {"HTTP_AUTHORIZATION": "Bearer " + unknown_token(0) + "A"},
        )
        with patch.object(scim, "FAILED_LOOKUPS_PER_MINUTE", 3):
            with self.stores_spied() as (sent, scim_cache):
                answers = [self.from_address(PROVIDER_ADDRESS, "", **headers) for headers in wrong * 3]
            after = self.from_address(PROVIDER_ADDRESS, unknown_token(1))

        self.assertEqual([(response.status_code, cost) for response, cost in answers], [(401, 0)] * 12)
        self.assertEqual((sent, scim_cache.method_calls), ([], []))
        self.assertEqual((after[0].status_code, after[1]), (401, 1))

    def test_a_replaced_token_loses_its_mark_at_its_refusal_which_is_counted(self):
        self.clock_at(15)
        with patch.object(scim, "FAILED_LOOKUPS_PER_MINUTE", 3):
            accepted = self.from_address(PROVIDER_ADDRESS, self.scim_token)[0]
            replaced, self.scim_token = self.scim_token, self.make_token()
            refused, refused_queries = self.from_address(PROVIDER_ADDRESS, replaced)
            unknown = [self.from_address(PROVIDER_ADDRESS, unknown_token(n))[0].status_code for n in range(3)]
            again, again_queries = self.from_address(PROVIDER_ADDRESS, replaced)

        self.assertEqual((accepted.status_code, refused.status_code, refused_queries), (200, 401, 1))
        # apps/team/test_team_scim.py: its refusal was counted, so the third unknown token is past the limit.
        self.assertEqual(unknown, [401, 401, 429])
        # And it lost its mark: it is refused before any lookup.
        self.error(again, 429)
        self.assertEqual(again_queries, 0)


@require_settings()
class Test_ScimRecords(ScimMixin, TestCase):
    def test_okta_and_entra_requests_as_they_send_them(self):
        # Okta: is the user there, then create, then a profile push by PUT.
        found = self.answer(
            self.scim(
                "GET",
                "Users",
                {"filter": 'userName eq "ana@harbor.example"', "startIndex": "1", "count": "100"},
            )
        )
        self.assertEqual(found["totalResults"], 0)
        response = self.scim("POST", "Users", okta_user("ana@harbor.example"))
        ana = self.answer(response)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response["Location"], ana["meta"]["location"])
        self.assertTrue(ana["meta"]["location"].endswith("/scim/v2/Users/%s" % ana["id"]))
        self.assertEqual(
            (ana["userName"], ana["active"], ana["name"]["givenName"]), ("ana@harbor.example", True, "Ana")
        )
        self.assertNotIn("password", ana)
        self.error(self.scim("POST", "Users", okta_user("ANA@harbor.example")), 409, "uniqueness")
        pushed = dict(ana, displayName="Ana R.", name={"givenName": "Ana", "familyName": "R."})
        updated = self.answer(self.scim("PUT", "Users/%s" % ana["id"], pushed))
        self.assertEqual((updated["displayName"], updated["name"]["familyName"]), ("Ana R.", "R."))
        self.assertEqual(self.answer(self.scim("GET", "Users/%s" % ana["id"]))["displayName"], "Ana R.")

        # Entra: its create, then its PATCH of an email chosen by type, a name, and an extension it keeps.
        response = self.scim("POST", "Users", entra_user("bo@harbor.example"), agent=ENTRA)
        bo = self.answer(response)
        self.assertEqual((response.status_code, bo["externalId"]), (201, "bo"))
        changed = self.answer(
            self.scim(
                "PATCH",
                "Users/%s" % bo["id"],
                patch_ops(
                    {
                        "op": "Replace",
                        "path": 'emails[type eq "work"].value',
                        "value": "bo.ruiz@harbor.example",
                    },
                    {"op": "Replace", "path": "name.familyName", "value": "Ruiz Diaz"},
                    {
                        "op": "Add",
                        "path": "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User:department",
                        "value": "Desk",
                    },
                    {"op": "Replace", "path": "displayName", "value": "Bo Ruiz Diaz"},
                    {"op": "Add", "path": "externalId", "value": "bo-2"},
                ),
                agent=ENTRA,
            )
        )
        self.assertEqual(
            changed["emails"], [{"value": "bo.ruiz@harbor.example", "type": "work", "primary": True}]
        )
        self.assertEqual(
            (changed["name"]["familyName"], changed["displayName"], changed["externalId"]),
            ("Ruiz Diaz", "Bo Ruiz Diaz", "bo-2"),
        )
        self.assertEqual(self.record("bo@harbor.example").primary_email_key, "bo.ruiz@harbor.example")
        renamed = self.answer(
            self.scim(
                "PATCH",
                "Users/%s" % bo["id"],
                patch_ops({"op": "Replace", "path": "userName", "value": "bo.ruiz@harbor.example"}),
            )
        )
        self.assertEqual(renamed["userName"], "bo.ruiz@harbor.example")
        self.error(
            self.scim(
                "PATCH",
                "Users/%s" % bo["id"],
                patch_ops({"op": "replace", "path": "userName", "value": "ANA@harbor.example"}),
            ),
            409,
            "uniqueness",
        )
        self.error(self.scim("PATCH", "Users/%s" % bo["id"], patch_ops({"op": "remove"})), 400, "noTarget")
        self.error(
            self.scim("PATCH", "Users/%s" % bo["id"], patch_ops({"op": "move", "path": "userName"})), 400
        )
        self.error(self.scim("PATCH", "Users/%s" % bo["id"], {"schemas": [PATCH_SCHEMA]}), 400)

    def test_a_create_makes_no_account_no_seat_no_bill_and_no_mail(self):
        holder = self.person("scimholder", email="holder@harbor.example")
        counts = (User.objects.count(), TeamMember.objects.count(), TeamIdentity.objects.count())
        activity = TeamActivity.objects.filter(team=self.team).count()
        for name in ("new@harbor.example", "holder@harbor.example", "scimholder"):
            self.create(name)
            self.create(name + ".off", active=False)
        self.assertEqual(
            (User.objects.count(), TeamMember.objects.count(), TeamIdentity.objects.count()), counts
        )
        self.assertEqual(TeamActivity.objects.filter(team=self.team).count(), activity)
        self.assertEqual(mail.outbox, [])
        self.settle_own_plan.assert_not_called()
        self.queued_bills.assert_not_called()
        self.assertFalse(TeamDirectoryUser.objects.filter(user__isnull=False))
        self.assertIsNone(self.seat(holder))

    def test_a_record_is_tied_only_by_this_teams_live_identity(self):
        linked = self.existed("harborlinked")
        self.assertEqual(
            self.create("HarborLinked@harbor.example")["id"],
            str(self.record("harborlinked@harbor.example").scim_id),
        )
        self.assertEqual(self.record("harborlinked@harbor.example").user_id, linked.pk)

        by_primary = self.existed("harborprimary")
        self.create("someone-else", emails=[{"value": "harborprimary@harbor.example", "primary": True}])
        self.assertEqual(self.record("someone-else").user_id, by_primary.pk)

        # An account's own email, a username, a name or an externalId ties nothing.
        self.person("scimown", email="own@harbor.example")
        self.create("own@harbor.example")
        self.create("scimown", displayName="scimown", externalId="scimown")
        # Nor an ended identity, another team's identity, or an address two accounts' identities hold.
        ended = self.existed("harborended")
        TeamIdentity.objects.filter(user=ended).update(ended_date=datetime.datetime.now())
        self.create("harborended@harbor.example")
        theirs = self.person("bayportperson", email="theirs@bayport.example")
        TeamIdentity.objects.create(
            team=self.other_team, issuer=ISSUER, subject="theirs", user=theirs, email="shared@harbor.example"
        )
        self.create("shared@harbor.example")
        first, second = self.person("twinone"), self.person("twintwo")
        for twin in (first, second):
            TeamIdentity.objects.create(
                team=self.team, issuer=ISSUER, subject=twin.username, user=twin, email="twin@harbor.example"
            )
        self.create("twin@harbor.example")
        for name in (
            "own@harbor.example",
            "scimown",
            "harborended@harbor.example",
            "shared@harbor.example",
            "twin@harbor.example",
        ):
            with self.subTest(name=name):
                self.assertIsNone(self.record(name).user_id)

    def test_a_tied_record_is_never_moved_by_a_request(self):
        first, second = self.existed("harborfirst"), self.existed("harborsecond")
        resource = self.create("harborfirst@harbor.example")
        self.scim(
            "PATCH",
            "Users/%s" % resource["id"],
            patch_ops({"op": "replace", "path": "userName", "value": "harborsecond@harbor.example"}),
        )
        self.scim("PUT", "Users/%s" % resource["id"], okta_user("harborsecond@harbor.example"))
        self.assertEqual(self.record("harborsecond@harbor.example").user_id, first.pk)
        # And second's own record, made after, can't take an account another record holds.
        other = self.create("harborfirst@harbor.example")
        self.assertIsNone(TeamDirectoryUser.objects.get(scim_id=other["id"]).user_id)
        self.assertFalse(TeamDirectoryUser.objects.filter(user=second))

    def test_two_records_naming_one_address_tie_one_account_once(self):
        linked = self.existed("harbortwice")
        self.create("harbortwice@harbor.example")
        self.create("alias", emails=[{"value": "harbortwice@harbor.example", "primary": True}])
        self.assertEqual(self.record("harbortwice@harbor.example").user_id, linked.pk)
        self.assertIsNone(self.record("alias").user_id)
        self.assertEqual(TeamDirectoryUser.objects.filter(team=self.team, user=linked).count(), 1)

    def test_a_request_changes_nothing_of_an_account(self):
        linked = self.linked("harborkeeps")
        before = User.objects.filter(pk=linked.pk).values().first()
        profile = Profile.objects.filter(user=linked).values().first()
        resource = self.create("harborkeeps@harbor.example")
        self.assertEqual(self.record("harborkeeps@harbor.example").user_id, linked.pk)
        self.scim(
            "PATCH",
            "Users/%s" % resource["id"],
            patch_ops(
                {"op": "replace", "path": "userName", "value": "renamed@harbor.example"},
                {
                    "op": "replace",
                    "path": "emails",
                    "value": [{"value": "renamed@harbor.example", "primary": True}],
                },
                {"op": "replace", "path": "name.givenName", "value": "Renamed"},
                {"op": "replace", "path": "active", "value": True},
            ),
        )
        self.scim(
            "PUT", "Users/%s" % resource["id"], okta_user("again@harbor.example", password="new-password")
        )
        self.assertEqual(User.objects.filter(pk=linked.pk).values().first(), before)
        self.assertEqual(Profile.objects.filter(user=linked).values().first(), profile)
        self.assertEqual(self.seat_status(linked), TeamMember.STATUS_ACTIVE)
        self.assertEqual(TeamIdentity.objects.get(user=linked).email, "harborkeeps@harbor.example")
        # The record answers what the directory sent and nothing of the account it is tied to.
        answered = self.answer(self.scim("GET", "Users/%s" % resource["id"]))
        self.assertEqual(
            set(answered),
            {"schemas", "id", "userName", "name", "emails", "active", "meta", "externalId", "displayName"},
        )
        self.assertNotIn(linked.username, json.dumps(answered))

    def test_delete_answers_204_then_404_and_frees_the_user_name(self):
        ana = self.create("ana@harbor.example")
        gone = self.scim("DELETE", "Users/%s" % ana["id"])
        self.assertEqual((gone.status_code, gone.content), (204, b""))
        for method in ("GET", "DELETE"):
            self.error(self.scim(method, "Users/%s" % ana["id"]), 404)
        self.error(self.scim("DELETE", "Users/not-an-id"), 404)
        again = self.create("ana@harbor.example")
        self.assertNotEqual(again["id"], ana["id"])
        self.assertEqual(TeamDirectoryUser.objects.filter(team=self.team).count(), 1)
        # An inactive record deletes as an active one does.
        self.deactivate(again)
        self.assertEqual(self.scim("DELETE", "Users/%s" % again["id"]).status_code, 204)
        self.assertFalse(TeamDirectoryUser.objects.filter(team=self.team))


@require_settings()
class Test_ScimDeactivation(ScimMixin, TestCase):
    def test_each_providers_deactivation_ends_the_seat_as_a_managers_removal_does(self):
        shapes = {
            "okta_patch": lambda resource: self.scim(
                "PATCH", "Users/%s" % resource["id"], patch_ops({"op": "replace", "value": {"active": False}})
            ),
            "okta_put": lambda resource: self.scim(
                "PUT", "Users/%s" % resource["id"], dict(resource, active=False)
            ),
            "entra_string": lambda resource: self.scim(
                "PATCH",
                "Users/%s" % resource["id"],
                patch_ops({"op": "Replace", "path": "active", "value": "False"}),
                agent=ENTRA,
            ),
            "entra_boolean": lambda resource: self.scim(
                "PATCH",
                "Users/%s" % resource["id"],
                patch_ops({"op": "Replace", "path": "active", "value": False}),
                agent=ENTRA,
            ),
            "delete": lambda resource: self.scim("DELETE", "Users/%s" % resource["id"]),
        }
        for number, (shape, send) in enumerate(shapes.items()):
            with self.subTest(shape=shape):
                name = "harbormade%s" % number
                user, browser = self.made(name)
                app = self.app_of_made(user)
                resource = self.create("%s@harbor.example" % name)
                self.assertEqual(self.record("%s@harbor.example" % name).user_id, user.pk)
                response = send(resource)
                self.assertIn(response.status_code, (200, 204), response.content[:300])
                seat = self.seat(user)
                self.assertEqual(
                    (seat.status, seat.departure, seat.removed_by_id),
                    (TeamMember.STATUS_REMOVED, TeamMember.DEPARTURE_REMOVED, None),
                )
                self.assertTrue(self.is_closed(user))
                self.assertEqual((self.signed_in_as(browser), self.signed_in_as(app)), (None, None))
                self.assertEqual(listed_sessions(user.pk), {})
                entry = TeamActivity.objects.filter(team=self.team, action="member_removed").latest("pk")
                self.assertEqual(
                    (entry.actor_id, entry.details),
                    (
                        None,
                        {
                            "user_id": user.pk,
                            "username": user.username,
                            "account_closed": True,
                            "via": "scim",
                        },
                    ),
                )

        # An account that existed before stays open, drops to its own plan, and is mailed as at a manager's removal.
        linked = self.linked("harborlinked")
        tokens = self.grants(linked)
        self.deactivate(self.create("harborlinked@harbor.example"))
        self.assertEqual(self.seat_status(linked), TeamMember.STATUS_REMOVED)
        self.assertTrue(self.is_open(linked))
        self.assertFalse(self.app_reaches(tokens))
        sent = [
            message.subject for message in mail.outbox if message.to == ["%s <%s>" % (linked, linked.email)]
        ]
        self.assertEqual(sent, ["You're no longer on Harbor Dispatch"])
        self.assertEqual(
            TeamActivity.objects.filter(team=self.team, action="member_removed").latest("pk").details,
            {"user_id": linked.pk, "username": linked.username, "via": "scim"},
        )

    def test_the_owner_stays_when_their_record_is_deactivated(self):
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="owner", user=self.owner, email="boss@harbor.example"
        )
        resource = self.create("boss@harbor.example")
        self.deactivate(resource)
        self.deactivate(resource)
        self.scim("PUT", "Users/%s" % resource["id"], dict(resource, active=False))
        self.assertEqual(scim.end_owed_seats(), 0)
        self.assertEqual(self.seat_status(self.owner), TeamMember.STATUS_ACTIVE)
        self.assertFalse(self.record("boss@harbor.example").active)
        self.assertEqual(
            self.directory_actions(),
            [(None, "scim_owner_kept", {"user_id": self.owner.pk, "username": self.owner.username})],
        )
        self.assertEqual(self.scim("DELETE", "Users/%s" % resource["id"]).status_code, 204)
        self.assertEqual(self.seat_status(self.owner), TeamMember.STATUS_ACTIVE)
        self.assertEqual(len(self.directory_actions()), 1)
        # The shared removal itself, with no one removing, refuses the owner's seat, whoever reached it.
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        self.assertEqual(self.committed(lambda: self.team.end_seat(owner_seat, via="scim")), "not_allowed")
        self.assertEqual(self.seat_status(self.owner), TeamMember.STATUS_ACTIVE)

    def test_a_former_owner_turned_off_while_owner_loses_the_seat_once_the_hand_over_has_moved(self):
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="owner", user=self.owner, email="boss@harbor.example"
        )
        self.deactivate(self.create("boss@harbor.example"))
        # The team handed to its manager as apps/team/billing.py _hand_over leaves it, the former owner a manager,
        # while the move of the team's state from their account still runs (apps/team/state_move.py).
        Team.objects.filter(pk=self.team.pk).update(owner=self.manager, state_user=self.owner)
        TeamMember.objects.filter(team=self.team, user=self.owner).update(role=TeamMember.ROLE_MANAGER)
        TeamMember.objects.filter(team=self.team, user=self.manager).update(role=TeamMember.ROLE_OWNER)
        self.team.refresh_from_db()
        self.assertEqual(scim.end_owed_seats(), 0)
        self.assertEqual(self.seat_status(self.owner), TeamMember.STATUS_ACTIVE)

        Team.objects.filter(pk=self.team.pk).update(state_user=None)
        self.assertEqual(scim.end_owed_seats(), 1)
        self.assertEqual(self.seat_status(self.owner), TeamMember.STATUS_REMOVED)
        self.assertEqual(self.seat_status(self.manager), TeamMember.STATUS_ACTIVE)
        removal = TeamActivity.objects.filter(team=self.team, action="member_removed").get()
        self.assertEqual(
            (removal.actor_id, removal.details),
            (None, {"user_id": self.owner.pk, "username": self.owner.username, "via": "scim"}),
        )

    def test_a_deactivation_ends_only_a_seat_on_this_team_that_began_before_it(self):
        # Someone on another team now.
        moved = self.existed("harbormoved")
        self.assertEqual(self.leave(moved)["code"], 1)
        self.add_member(self.other_team, moved)
        # Someone whose seat already ended.
        gone = self.existed("harborgone")
        self.assertEqual(self.remove_teammate(self.manager, gone)["code"], 1)
        before = TeamActivity.objects.filter(team=self.team, action="member_removed").count()
        mail.outbox = []
        for name in ("harbormoved", "harborgone"):
            self.deactivate(self.create("%s@harbor.example" % name))
        self.assertEqual(self.seat_status(moved, self.other_team), TeamMember.STATUS_ACTIVE)
        self.assertEqual(TeamActivity.objects.filter(team=self.team, action="member_removed").count(), before)
        self.assertEqual(mail.outbox, [])

        # Someone the directory removed whom a manager invites back keeps the seat given since, whatever repeats.
        back = self.linked("harborback")
        resource = self.create("harborback@harbor.example")
        self.deactivate(resource)
        self.assertEqual(self.seat_status(back), TeamMember.STATUS_REMOVED)
        invite = self.invite_for(back.email)
        self.assertIsNone(invite.accept(back))
        self.deactivate(resource)
        self.scim("PUT", "Users/%s" % resource["id"], dict(resource, active=False))
        self.assertEqual(scim.end_owed_seats(), 0)
        self.assertEqual(self.seat_status(back), TeamMember.STATUS_ACTIVE)
        # Until the directory turns them on and off again.
        self.activate(resource)
        self.deactivate(resource)
        self.assertEqual(self.seat_status(back), TeamMember.STATUS_REMOVED)

    def test_a_removal_that_cant_happen_now_is_finished_by_the_sweep(self):
        handing = self.linked("harborhanding")
        Team.objects.filter(pk=self.team.pk).update(state_user=handing)
        resource = self.create("harborhanding@harbor.example")
        self.deactivate(resource)
        self.assertEqual(self.seat_status(handing), TeamMember.STATUS_ACTIVE)
        self.assertEqual(scim.end_owed_seats(), 0)
        self.assertEqual(self.seat_status(handing), TeamMember.STATUS_ACTIVE)
        Team.objects.filter(pk=self.team.pk).update(state_user=None)
        self.assertEqual(scim.end_owed_seats(), 1)
        self.assertEqual(self.seat_status(handing), TeamMember.STATUS_REMOVED)
        self.assertEqual(self.directory_actions()[-1][2]["via"], "scim")

        # A DELETE whose removal can't happen yet keeps a hidden record for the sweep, then nothing.
        later = self.linked("harborlater")
        Team.objects.filter(pk=self.team.pk).update(state_user=later)
        gone = self.create("harborlater@harbor.example")
        self.assertEqual(self.scim("DELETE", "Users/%s" % gone["id"]).status_code, 204)
        self.error(self.scim("GET", "Users/%s" % gone["id"]), 404)
        self.assertEqual(
            self.answer(self.scim("GET", "Users", {"filter": 'userName eq "harborlater@harbor.example"'}))[
                "totalResults"
            ],
            0,
        )
        self.assertEqual(self.seat_status(later), TeamMember.STATUS_ACTIVE)
        Team.objects.filter(pk=self.team.pk).update(state_user=None)
        self.assertEqual(scim.end_owed_seats(), 1)
        self.assertEqual(self.seat_status(later), TeamMember.STATUS_REMOVED)
        self.assertFalse(TeamDirectoryUser.objects.filter(team=self.team, deleted_date__isnull=False))

    def test_the_sweep_ends_owed_seats_and_leaves_seats_given_since(self):
        owed, given = self.linked("harborowed"), self.linked("harborgiven")
        Team.objects.filter(pk=self.team.pk).update(state_user=owed)
        self.deactivate(self.create("harborowed@harbor.example"))
        Team.objects.filter(pk=self.team.pk).update(state_user=None)
        self.deactivate(self.create("harborgiven@harbor.example"))
        self.assertIsNone(self.invite_for(given.email).accept(given))
        self.assertEqual(scim.end_owed_seats(), 1)
        self.assertEqual(
            (self.seat_status(owed), self.seat_status(given)),
            (TeamMember.STATUS_REMOVED, TeamMember.STATUS_ACTIVE),
        )
        self.assertEqual(scim.end_owed_seats(), 0)
        # A seat given again after a removal read it, before the lock: the shared removal reads it again under the
        # lock, so the seat given since stays.
        deactivated = self.record("harborgiven@harbor.example").deactivated_date
        stale = TeamMember.objects.get(team=self.team, user=given)
        stale.joined_date = deactivated - datetime.timedelta(days=1)
        self.assertEqual(
            self.committed(lambda: self.team.end_seat(stale, via="scim", began_before=deactivated)),
            "not_found",
        )
        self.assertEqual(self.seat_status(given), TeamMember.STATUS_ACTIVE)

    def test_the_sweep_ends_nothing_where_scim_is_not_on(self):
        owed = self.linked("harboridle")
        Team.objects.filter(pk=self.team.pk).update(state_user=owed)
        self.deactivate(self.create("harboridle@harbor.example"))
        Team.objects.filter(pk=self.team.pk).update(state_user=None)
        token = TeamSSOConnection.objects.get(team=self.team).scim_token_hash
        for change, undo in (
            (
                lambda: Team.objects.filter(pk=self.team.pk).update(plan=Team.PLAN_TEAM),
                lambda: Team.objects.filter(pk=self.team.pk).update(plan=Team.PLAN_TEAM_ENTERPRISE),
            ),
            (
                lambda: Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE),
                lambda: Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_ACTIVE),
            ),
            (
                lambda: TeamSSOConnection.objects.filter(team=self.team).update(scim_token_hash=None),
                lambda: TeamSSOConnection.objects.filter(team=self.team).update(scim_token_hash=token),
            ),
        ):
            change()
            self.assertEqual(scim.end_owed_seats(), 0)
            self.assertEqual(self.seat_status(owed), TeamMember.STATUS_ACTIVE)
            undo()
        self.assertEqual(scim.end_owed_seats(), 1)

    def test_the_sweep_costs_two_queries_when_nothing_is_owed(self):
        self.deactivate(self.create("nobody@harbor.example"))
        with self.assertNumQueries(2):
            self.assertEqual(scim.end_owed_seats(), 0)


@require_settings()
class Test_DirectoryAtSignIn(ScimMixin, TestCase):
    def joining(self, on):
        TeamSSOConnection.objects.filter(team=self.team).update(join_on_sign_in=on)

    def new_coworker(self, name, browser=None):
        return self.sign_in_through(
            browser or self.client_for(None),
            next_path="/",
            sub="subject-%s" % name,
            email="%s@harbor.example" % name,
        )

    def test_an_active_record_lets_someone_join_with_joining_off(self):
        self.joining(False)
        self.create("listed@harbor.example")
        browser = self.client_for(None)
        self.new_coworker("listed", browser)
        user = User.objects.get(pk=self.signed_in_as(browser))
        self.assertEqual(self.seat_status(user), TeamMember.STATUS_ACTIVE)
        self.assertEqual(self.record("listed@harbor.example").user_id, user.pk)

        # An account that existed, linked, with no seat here, is asked to join and joins.
        linked = self.person("harborlinked", email="harborlinked@harbor.example")
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="subject-linked", user=linked, email=linked.email
        )
        self.create("harborlinked@harbor.example")
        browser = self.client_for(None)
        page = self.sign_in_through(browser, next_path="/", sub="subject-linked", email=linked.email)
        self.assert_template(page, "team/sso_join.html")
        self.press_join(browser, page)
        self.assertEqual(self.seat_status(linked), TeamMember.STATUS_ACTIVE)

        # With no record, joining off refuses as before.
        browser = self.client_for(None)
        page = self.new_coworker("unlisted", browser)
        self.assertEqual(self.page_reason(page), "joining_off")
        self.assertFalse(User.objects.filter(email="unlisted@harbor.example"))

    def test_an_inactive_record_refuses_the_seat_a_sign_in_would_give(self):
        self.create("turnedoff@harbor.example", active=False)
        for joining in (True, False):
            with self.subTest(joining=joining):
                self.joining(joining)
                browser = self.client_for(None)
                page = self.new_coworker("turnedoff", browser)
                self.assertEqual((page.status_code, self.page_reason(page)), (403, "directory_inactive"))
                self.assertIn(INACTIVE_SENTENCE.replace("'", "&#x27;"), page.content.decode("utf-8"))
                self.assertIsNone(self.signed_in_as(browser))
                self.assertFalse(User.objects.filter(email="turnedoff@harbor.example"))

        # Someone linked with no seat is signed in and told, and their invite still takes them in.
        self.joining(True)
        linked = self.person("harboroff", email="harboroff@harbor.example")
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="subject-off", user=linked, email=linked.email
        )
        self.create("harboroff@harbor.example", active=False)
        browser = self.client_for(None)
        page = self.sign_in_through(browser, next_path="/", sub="subject-off", email=linked.email)
        self.assertEqual(
            (self.page_reason(page), self.signed_in_as(browser)), ("directory_inactive", linked.pk)
        )
        self.assertIsNone(self.seat(linked))
        invite = self.invite_for(linked.email)
        self.assertEqual(self.post(linked, "accept_invite", token=invite.token)["code"], 1)
        self.assertEqual(self.seat_status(linked), TeamMember.STATUS_ACTIVE)

    def test_a_record_never_loosens_the_domain_the_other_team_or_the_seat_limit(self):
        self.joining(False)
        # An email on no verified domain.
        self.create("outside@elsewhere.example")
        browser = self.client_for(None)
        page = self.sign_in_through(
            browser, next_path="/", sub="subject-outside", email="outside@elsewhere.example"
        )
        self.assertEqual(self.page_reason(page), "ask_for_invite")
        self.assertFalse(User.objects.filter(email="outside@elsewhere.example"))
        # Someone on another team.
        elsewhere = self.person("bayportseat", email="bayportseat@harbor.example")
        self.add_member(self.other_team, elsewhere)
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="subject-elsewhere", user=elsewhere, email=elsewhere.email
        )
        self.create("bayportseat@harbor.example")
        page = self.sign_in_through(
            self.client_for(None), next_path="/", sub="subject-elsewhere", email=elsewhere.email
        )
        self.assertEqual(self.page_reason(page), "already_on_team")
        self.assertIsNone(self.seat(elsewhere))
        # A full team.
        Team.objects.filter(pk=self.team.pk).update(
            seat_limit=TeamMember.objects.filter(team=self.team, status=TeamMember.STATUS_ACTIVE).count()
        )
        self.create("full@harbor.example")
        page = self.new_coworker("full")
        self.assertEqual(self.page_reason(page), "seat_limit")
        self.assertFalse(User.objects.filter(email="full@harbor.example"))

    def test_someone_removed_comes_back_only_when_their_record_became_active_since(self):
        removed = self.linked("harborremoved")
        resource = self.create("harborremoved@harbor.example")
        self.assertEqual(self.remove_teammate(self.manager, removed)["code"], 1)

        page = self.again(removed)
        self.assertEqual(self.page_reason(page), "removed_by_team")
        # A request that only says again that an active record is active brings nobody back.
        self.activate(resource)
        self.scim("PUT", "Users/%s" % resource["id"], dict(resource, active=True))
        self.assertEqual(self.page_reason(self.again(removed)), "removed_by_team")
        subject = TeamIdentity.objects.get(user=removed).subject
        self.assertEqual(
            sso_people.finish_refusal(self.team.pk, ISSUER, subject, removed.pk), "removed_by_team"
        )

        # Turned off and on again, they are asked to join, as someone who left is.
        self.deactivate(resource)
        self.activate(resource)
        self.assertIsNone(sso_people.finish_refusal(self.team.pk, ISSUER, subject, removed.pk))
        browser = self.client_for(None)
        page = self.again(removed, browser)
        self.assert_template(page, "team/sso_join.html")
        self.assertEqual(self.seat_status(removed), TeamMember.STATUS_REMOVED)
        self.press_join(browser, page)
        self.assertEqual(self.seat_status(removed), TeamMember.STATUS_ACTIVE)
        joined = TeamActivity.objects.filter(team=self.team, action="member_joined").latest("pk")
        self.assertEqual((joined.actor_id, joined.details["via"]), (removed.pk, "sso"))

        # A record made after a manager's removal brings back too.
        other = self.linked("harborother")
        self.assertEqual(self.remove_teammate(self.manager, other)["code"], 1)
        self.create("harborother@harbor.example")
        self.assert_template(self.again(other), "team/sso_join.html")

    def test_a_closed_account_comes_back_when_its_record_became_active_since(self):
        user, _ = self.made("harborclosed")
        resource = self.create("harborclosed@harbor.example")
        self.deactivate(resource)
        self.assertTrue(self.is_closed(user))
        page = self.again(user)
        self.assertEqual(self.page_reason(page), "account_closed")
        self.activate(resource)
        browser = self.client_for(None)
        page = self.again(user, browser)
        self.assertIsNone(self.signed_in_as(browser))
        self.press_join(browser, page)
        self.assertTrue(self.is_open(user))
        self.assertEqual(self.seat_status(user), TeamMember.STATUS_ACTIVE)
        self.assertEqual(self.signed_in_as(browser), user.pk)

    def test_an_inactive_record_a_sign_in_ties_leaves_the_seat_to_the_sweep(self):
        # A teammate whose provider now vouches for an address the directory lists as inactive, which no request
        # could tie: no identity of the team held that address.
        user = self.linked("harborrenamed")
        self.create("renamed@harbor.example", active=False)
        self.assertIsNone(self.record("renamed@harbor.example").user_id)
        browser = self.client_for(None)
        self.sign_in_through(
            browser, next_path="/", sub="subject-harborrenamed", email="renamed@harbor.example"
        )
        self.assertEqual(self.record("renamed@harbor.example").user_id, user.pk)
        self.assertEqual(self.signed_in_as(browser), user.pk)
        self.assertEqual(self.seat_status(user), TeamMember.STATUS_ACTIVE)
        self.assertEqual(scim.end_owed_seats(), 1)
        self.assertEqual(self.seat_status(user), TeamMember.STATUS_REMOVED)
        self.assertEqual(self.directory_actions()[-1][2]["via"], "scim")

    def test_with_scim_off_records_change_nothing_and_cost_nothing(self):
        linked = self.linked("harborcost")
        self.create("harborcost@harbor.example")
        self.create("off@harbor.example", active=False)
        self.again(linked)

        def sign_in_queries():
            with CaptureQueriesContext(connection) as queries:
                self.again(linked)
            return len(queries)

        on = sign_in_queries()
        self.assertEqual(self.post(self.owner, "sso/scim_off", team_id=self.team.pk)["code"], 1)
        off = sign_in_queries()
        self.assertEqual(on, off + 1)
        # A signed in teammate's request costs the same either way.
        browser = self.browser_of(linked)
        browser.get("/team/")
        with CaptureQueriesContext(connection) as without_scim:
            browser.get("/team/")
        self.make_token()
        with CaptureQueriesContext(connection) as with_scim:
            browser.get("/team/")
        self.assertEqual(len(with_scim), len(without_scim))

        # A first sign in, which makes the account and gives the seat, reads the record once too.
        def first_sign_in_queries(name):
            with CaptureQueriesContext(connection) as queries:
                self.new_coworker(name)
            user = User.objects.get(email="%s@harbor.example" % name)
            self.assertEqual(self.seat_status(user), TeamMember.STATUS_ACTIVE)
            return len(queries)

        made_on = first_sign_in_queries("harborfirstone")
        self.assertEqual(self.post(self.owner, "sso/scim_off", team_id=self.team.pk)["code"], 1)
        made_off = first_sign_in_queries("harborfirsttwo")
        self.assertEqual(made_on, made_off + 1)
        # With SCIM off, an inactive record refuses nobody.
        browser = self.client_for(None)
        self.sign_in_through(browser, sub="subject-off", email="off@harbor.example")
        self.assertEqual(
            self.seat_status(User.objects.get(email="off@harbor.example")), TeamMember.STATUS_ACTIVE
        )
