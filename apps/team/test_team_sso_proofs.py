"""The other ways to prove an account at a sign in through a team's identity provider, and the people the first sign
in piece left for later (apps/team/sso_signin.py mail_link, open_mailed_link, link_session, link_owner and
link_account's page for several accounts; apps/team/sso_people.py resolve and link): a link mailed to the account,
several accounts under one email, someone signed in whose provider email names no account, the owner linking their
own sign in from the test, joining again after leaving, why a test's email wouldn't count as the Security tab reads it,
and turning joining on or off in Activity. The provider is the one apps/team/test_team_sso_oidc.py stands in for, so
no test reaches the network; mail is read from Django's test outbox.

Ways this can fail, listed before the code (the brief's list):
- the mailed link: it goes to an address the provider gave or someone typed rather than the one on the account; it
  works twice, after thirty minutes, for another pending link, or after its pending link was used by a password;
  opened in another browser it signs that browser in or links there; a fourth mail for one pending link or a sixth in
  an hour for one account goes out; the link shows anywhere but in the mail (its subject, a page, a log line); an
  account a manager removed, or one turned off, is linked by it;
- several accounts: a page or an answer names one of them, or tells a username that is one of them from one that isn't
  before the password is right; a username that isn't one of them is accepted with its own right password; wrong tries
  aren't counted on the pending link and the account;
- a provider email outside the verified domains or not vouched for: an identity is linked for someone not signed in,
  by a GET, from another browser, to an identity another account holds, or for someone a manager removed; someone on
  another team is joined;
- the owner's button: it links anyone but the owner who ran the test, in that browser; it works twice, after a later
  test, after the provider changed or was removed, or comes with a test that didn't work;
- join again: it is offered while joining is off or the team is full, or it joins without Join;
- a seat by sign in: a sign in whose provider email doesn't count (missing, not vouched for, or Google's issuer with no
  organization) or is on none of the team's verified domains gives a seat, or is offered Join or Join again, when it
  links, at a later sign in, or by a join step's record posted for it; a Join pressed after the domain lost its
  verification gives a seat; an invited contractor linking an outside email loses or changes their seat;
- the test's note: it stays after a later test whose email counts, after the provider changes or is removed, shows
  after a test that failed, or reads differently for a manager;
- turning joining on or off isn't in Activity, or is there when nothing changed."""

import datetime
import re
import time
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.utils.html import escape

from apps.api import social_auth
from apps.profile.session_index import (
    end_sessions,
    list_key,
    listed_sessions,
    session_server,
)
from apps.team import sso_people, sso_signin
from apps.team.models import TeamDomain, TeamIdentity, TeamMember, TeamSSOConnection
from apps.team.test_team_sso_oidc import GOOGLE_ISSUER, ISSUER, SUBJECT
from apps.team.test_team_sso_people import (
    DOMAIN,
    OTHER_DOMAIN,
    PASSWORD,
    SSOPeopleMixin,
    people_settings,
)

# apps/team/test_team_sso_proofs.py: the block of ids these tests give accounts, teams, connections, domains and
# identities, which nobody else's tests use.
SSO_PROOFS_TEST_IDS = (
    ("auth_user", 965000),
    ("team_team", 965000),
    ("team_teamssoconnection", 965000),
    ("team_teamdomain", 965000),
    ("team_teamidentity", 965000),
)
FIRST_ID = 965000
LAST_ID = 965999
OUTSIDE_DOMAIN = "contractor.example"
MAILED_PATH = re.compile(r"https://[^/\s\"]+(/sso/link/mail/[A-Za-z0-9_-]+)")
CSRF_VALUE = re.compile(r'name="csrfmiddlewaretoken" value="[^"]*"')


class SSOProofsMixin(SSOPeopleMixin):
    """apps/team/test_team_sso_proofs.py: SSOPeopleMixin's Harbor Dispatch and Bayport Courier, on this module's ids,
    with the rate limit stood in for, as these tests take more steps a minute than one address may."""

    test_ids = SSO_PROOFS_TEST_IDS

    def setUp(self):
        super().setUp()
        self.patch(social_auth, "rate_limited", return_value=False)

    def end_block_sessions(self):
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def ask_for_mail(self, browser, page, **more):
        return self.committed(
            lambda: browser.post("/sso/link/mail", dict({"link": self.form_value(page, "link")}, **more))
        )

    def mailed_path(self, message=None):
        message = message or mail.outbox[-1]
        found = MAILED_PATH.search(message.body)
        self.assertIsNotNone(found, message.body)
        return found.group(1)

    def open_mail(self, browser, path):
        return self.committed(lambda: browser.get(path))

    def link_by_session(self, browser, page):
        return self.committed(
            lambda: browser.post("/sso/link/session", {"link": self.form_value(page, "link")})
        )

    def link_owner(self, browser, page):
        return self.committed(
            lambda: browser.post("/sso/link/owner", {"link": self.form_value(page, "link")})
        )

    def ended_seat(self, user, departure):
        """A seat on Harbor that ended by leaving or by a manager's removal, as TeamMember.mark_removed leaves it."""
        seat = self.add_member(self.team, user)
        TeamMember.objects.filter(pk=seat.pk).update(
            status=TeamMember.STATUS_REMOVED,
            departure=departure,
            removed_by=self.owner if departure == TeamMember.DEPARTURE_REMOVED else user,
            removed_date=datetime.datetime.now(),
        )

    def text(self, response):
        """A page's text without its CSRF token, which differs on every page."""
        return CSRF_VALUE.sub("", response.content.decode("utf-8"))


@people_settings()
class Test_TeamSSOMailedLink(SSOProofsMixin, TestCase):
    def test_the_link_goes_only_to_the_accounts_own_address_and_proves_it_once_in_the_browser_that_asked(
        self,
    ):
        holder = self.holder(email="maya@harbor.example")
        browser = self.client_for(None)
        # The provider gives the address in another case, and the request names another address: the mail goes to the
        # one on the account.
        page = self.sign_in_through(browser, email="MAYA@Harbor.Example")
        self.assertIn('action="/sso/link/mail"', page.content.decode("utf-8"))
        sent = self.ask_for_mail(browser, page, email="kim@elsewhere.example", to="kim@elsewhere.example")
        self.assertEqual((sent.status_code, self.page_reason(sent)), (200, "mail_sent"))
        self.assertIn("MAYA@Harbor.Example", sent.content.decode("utf-8"))
        self.assertEqual([message.to for message in mail.outbox], [["harborholder <maya@harbor.example>"]])
        path = self.mailed_path()
        token = path.rsplit("/", 1)[1]
        self.assertNotIn(token, mail.outbox[0].subject)
        self.assertIn(path, mail.outbox[0].alternatives[0][0])
        self.assertNotIn(token, sent.content.decode("utf-8"))

        # Opened in another browser, signed out or signed in as someone else, it links nothing, signs nobody in and
        # says where to open it.
        for stranger, signed_in in (
            (self.client_for(None), None),
            (self.client_for(self.member), self.member.pk),
        ):
            elsewhere = self.open_mail(stranger, path)
            self.assertEqual((elsewhere.status_code, self.page_reason(elsewhere)), (403, "other_device"))
            self.assertEqual(self.signed_in_as(stranger), signed_in)
        self.assertEqual(self.identities(), [])
        self.assertEqual(listed_sessions(holder.pk), {})

        # In the browser that asked, it proves the account as its password does: linked, signed in, asked to join.
        done = self.open_mail(browser, path)
        self.assert_template(done, "team/sso_join.html")
        self.assertEqual(self.signed_in_as(browser), holder.pk)
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, holder.pk, False)])
        self.assertEqual(self.actions("sso_linked"), [(holder.pk, {"domain": DOMAIN, "name": DOMAIN})])
        self.assertIsNone(self.seat(holder))
        # Once.
        self.assertEqual(self.page_reason(self.open_mail(browser, path)), "link_expired")
        self.assertEqual(len(self.identities()), 1)

    def test_a_link_works_for_thirty_minutes_for_its_own_pending_link_while_that_is_unused(self):
        holder = self.holder()
        browser = self.client_for(None)
        page = self.sign_in_through(browser, sub="subject-late")
        self.ask_for_mail(browser, page)
        path = self.mailed_path()
        with patch("time.time", return_value=time.time() + 30 * 60 + 5):
            self.assertEqual(self.page_reason(self.open_mail(browser, path)), "link_expired")
        self.assertEqual(self.identities(), [])
        # Inside the thirty minutes, after the pending link's own ten, it still proves the account.
        browser = self.client_for(None)
        page = self.sign_in_through(browser)
        self.ask_for_mail(browser, page)
        path = self.mailed_path()
        with patch("time.time", return_value=time.time() + 25 * 60):
            self.assert_template(self.open_mail(browser, path), "team/sso_join.html")
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, holder.pk, False)])

        # Once the pending link was used by the password, its mailed link proves nothing.
        browser = self.client_for(None)
        page = self.sign_in_through(browser, sub="subject-password")
        self.ask_for_mail(browser, page)
        path = self.mailed_path()
        self.assert_template(self.prove(browser, page, PASSWORD), "team/sso_join.html")
        self.assertEqual(self.page_reason(self.open_mail(browser, path)), "link_expired")

        # A link mailed for one pending link proves nothing for a newer one in the same browser.
        browser = self.client_for(None)
        first = self.sign_in_through(browser, sub="subject-first")
        self.ask_for_mail(browser, first)
        path = self.mailed_path()
        self.sign_in_through(browser, sub="subject-newer")
        self.assertEqual(self.page_reason(self.open_mail(browser, path)), "other_device")
        self.assertEqual([subject for _, subject, _, _ in self.identities()], [SUBJECT, "subject-password"])

    def test_at_most_three_links_go_out_for_one_pending_link_and_five_an_hour_for_one_account(self):
        self.holder()
        browser = self.client_for(None)
        page = self.sign_in_through(browser)
        for _ in range(3):
            self.assertEqual(self.page_reason(self.ask_for_mail(browser, page)), "mail_sent")
        refused = self.ask_for_mail(browser, page)
        self.assertEqual((refused.status_code, self.page_reason(refused)), (429, "too_many_mails"))
        self.assertEqual(len(mail.outbox), 3)
        # The same account, from another browser and another pending link: two more this hour, then none.
        browser = self.client_for(None)
        page = self.sign_in_through(browser, sub="subject-second")
        for _ in range(2):
            self.assertEqual(self.page_reason(self.ask_for_mail(browser, page)), "mail_sent")
        self.assertEqual(self.page_reason(self.ask_for_mail(browser, page)), "too_many_mails")
        self.assertEqual(len(mail.outbox), 5)

    def test_an_account_with_no_password_proves_itself_with_its_mailed_link(self):
        holder = self.holder()
        holder.set_unusable_password()
        holder.save()
        browser = self.client_for(None)
        page = self.sign_in_through(browser)
        content = page.content.decode("utf-8")
        self.assertNotIn('name="password"', content)
        self.assertIn('action="/sso/link/mail"', content)
        self.ask_for_mail(browser, page)
        self.assert_template(self.open_mail(browser, self.mailed_path()), "team/sso_join.html")
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, holder.pk, False)])

    def test_a_mailed_link_links_nobody_a_manager_removed_and_no_account_turned_off(self):
        removed = self.holder("harborremoved", email="removed@harbor.example")
        self.ended_seat(removed, TeamMember.DEPARTURE_REMOVED)
        off = self.holder("harboroff", email="off@harbor.example")
        User.objects.filter(pk=off.pk).update(is_active=False)
        for user, reason in ((removed, "removed_by_team"), (off, "account_inactive")):
            browser = self.client_for(None)
            page = self.sign_in_through(browser, sub="subject-%s" % user.username, email=user.email)
            self.ask_for_mail(browser, page)
            done = self.open_mail(browser, self.mailed_path())
            self.assertEqual(self.page_reason(done), reason)
            self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.identities(), [])

    def test_no_log_line_carries_the_link_or_the_address(self):
        holder = self.holder()
        browser = self.client_for(None)
        page = self.sign_in_through(browser)
        with self.assertLogs("newsblur", level="DEBUG") as logged:
            self.ask_for_mail(browser, page)
            path = self.mailed_path()
            self.open_mail(self.client_for(None), path)
            self.open_mail(browser, path)
        token = path.rsplit("/", 1)[1]
        for line in logged.output:
            self.assertNotIn(token, line)
            self.assertNotIn(holder.email, line.lower())
        self.assertEqual(TeamIdentity.objects.get(subject=SUBJECT).user_id, holder.pk)


@people_settings()
class Test_TeamSSOSeveralAccounts(SSOProofsMixin, TestCase):
    def test_the_person_names_their_account_by_username_and_nothing_tells_one_of_them_from_any_other(self):
        first = self.holder("harborholder", email="maya@harbor.example")
        second = self.holder("harborsecond", email="Maya@harbor.example", password="second-password")
        self.holder("harboroutside", email="outside@example.com", password="outside-password")
        browser = self.client_for(None)
        page = self.sign_in_through(browser)
        self.assert_template(page, "team/sso_prove.html")
        self.assertEqual(self.page_reason(page), "")
        self.assertIn('name="username"', page.content.decode("utf-8"))
        for username in (first.username, second.username):
            self.assertNotIn(username, page.content.decode("utf-8"))
        # One of them with another's password, a username that is no account, an account that doesn't use the email
        # with its own right password, and one of them with no password: one and the same answer.
        answers = set()
        for username, password in (
            ("harborsecond", PASSWORD),
            ("nobody", PASSWORD),
            ("harboroutside", "outside-password"),
            ("harborholder", ""),
        ):
            refused = self.prove(browser, page, password, username=username)
            self.assertEqual((refused.status_code, self.page_reason(refused)), (400, "wrong_password"))
            self.assertIsNone(self.signed_in_as(browser))
            answers.add(self.text(refused))
        self.assertEqual(len(answers), 1)
        answer = next(iter(answers))
        for username in (first.username, second.username, "harboroutside"):
            self.assertNotIn(username, answer)
        self.assertEqual(self.identities(), [])
        # The right username, in any case, with its own password.
        done = self.prove(browser, page, "second-password", username="HarborSecond")
        self.assert_template(done, "team/sso_join.html")
        self.assertEqual(self.signed_in_as(browser), second.pk)
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, second.pk, False)])

    def test_wrong_tries_count_on_the_pending_link_and_on_the_account_named(self):
        first = self.holder("harborholder", email="maya@harbor.example")
        self.holder("harborsecond", email="Maya@harbor.example", password="second-password")
        browser = self.client_for(None)
        for _ in range(2):
            page = self.sign_in_through(browser)
            for _ in range(4):
                refused = self.prove(browser, page, "wrong", username="harborsecond")
                self.assertEqual(self.page_reason(refused), "wrong_password")
            self.assertEqual(
                self.page_reason(self.prove(browser, page, "wrong", username="harborsecond")),
                "too_many_tries",
            )
            # The ended pending link takes no more, the right password included.
            self.assertIn(
                self.page_reason(self.prove(browser, page, "second-password", username="harborsecond")),
                ("link_expired", "too_many_tries"),
            )
        # The account took ten wrong passwords this hour: its right one is one more wrong answer, read the same.
        page = self.sign_in_through(browser)
        refused = self.prove(browser, page, "second-password", username="harborsecond")
        self.assertEqual(self.page_reason(refused), "wrong_password")
        self.assertIsNone(self.signed_in_as(browser))
        # The other account under the email isn't held back.
        self.assert_template(
            self.prove(browser, page, PASSWORD, username="harborholder"), "team/sso_join.html"
        )
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, first.pk, False)])


@people_settings()
class Test_TeamSSOSignedInLinks(SSOProofsMixin, TestCase):
    def test_someone_signed_in_links_this_sign_in_to_their_own_account_with_a_button(self):
        contractor = self.person("harborcontractor", email="kim@%s" % OUTSIDE_DOMAIN)
        browser = self.client_for(contractor)
        page = self.sign_in_through(browser, email="kim@%s" % OUTSIDE_DOMAIN)
        self.assert_template(page, "team/sso_link_session.html")
        self.assertIn("harborcontractor", page.content.decode("utf-8"))
        # A GET links nothing.
        self.assertEqual(
            browser.get("/sso/link/session", {"link": self.form_value(page, "link")}).status_code, 405
        )
        # The button pressed in another browser, signed out or signed in as someone else, links nothing.
        for stranger in (self.client_for(None), self.client_for(self.member)):
            page = self.sign_in_through(browser, email="kim@%s" % OUTSIDE_DOMAIN)
            self.assertEqual(self.page_reason(self.link_by_session(stranger, page)), "account_changed")
        self.assertEqual(self.identities(), [])

        page = self.sign_in_through(browser, email="kim@%s" % OUTSIDE_DOMAIN)
        done = self.link_by_session(browser, page)
        # Linked and signed in with no seat and no Join: an email on none of the verified domains gives no seat, so
        # the person is told to ask the owner for an invite.
        self.assertEqual(self.page_reason(done), "ask_for_invite")
        self.assertNotIn('name="join"', done.content.decode("utf-8"))
        self.assertEqual(self.signed_in_as(browser), contractor.pk)
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, contractor.pk, False)])
        self.assertEqual(
            self.actions("sso_linked"), [(contractor.pk, {"domain": OUTSIDE_DOMAIN, "name": OUTSIDE_DOMAIN})]
        )
        self.assertIsNone(self.seat(contractor))
        self.assertEqual(self.page_reason(self.link_by_session(browser, page)), "link_expired")

        # An email on a verified domain that the provider doesn't vouch for is offered the same way.
        reader = self.person("harborunvouched", email="lee@%s" % DOMAIN)
        page = self.sign_in_through(
            self.client_for(reader), sub="subject-unvouched", email=reader.email, email_verified=False
        )
        self.assert_template(page, "team/sso_link_session.html")
        # Someone not signed in is told to sign in first, and nothing is linked.
        stranger = self.client_for(None)
        page = self.sign_in_through(stranger, sub="subject-stranger", email="sam@%s" % OUTSIDE_DOMAIN)
        self.assertEqual(self.page_reason(page), "ask_for_invite")
        self.assertIsNone(self.signed_in_as(stranger))
        self.assertEqual(len(self.identities()), 1)

    def test_a_signed_in_link_follows_the_join_rules_and_never_takes_an_identity_another_account_holds(self):
        removed = self.person("harborgone", email="gone@%s" % OUTSIDE_DOMAIN)
        self.ended_seat(removed, TeamMember.DEPARTURE_REMOVED)
        page = self.sign_in_through(self.client_for(removed), sub="subject-gone", email=removed.email)
        self.assertEqual(self.page_reason(page), "removed_by_team")
        self.assertNotIn('name="link"', page.content.decode("utf-8"))

        bayport = self.person("bayportreader", email="reader@%s" % OTHER_DOMAIN)
        self.add_member(self.other_team, bayport)
        browser = self.client_for(bayport)
        page = self.sign_in_through(browser, sub="subject-bayport", email="reader@%s" % OUTSIDE_DOMAIN)
        done = self.link_by_session(browser, page)
        # Someone on another team is linked too, and told to ask for an invite, which an email on none of the
        # verified domains needs whatever team its person is on.
        self.assertEqual(self.page_reason(done), "ask_for_invite")
        self.assertNotIn('name="join"', done.content.decode("utf-8"))
        self.assertIsNone(self.seat(bayport))
        self.assertTrue(TeamIdentity.objects.filter(user=bayport, subject="subject-bayport").exists())

        contractor = self.person("harborcontractor", email="kim@%s" % OUTSIDE_DOMAIN)
        browser = self.client_for(contractor)
        page = self.sign_in_through(browser, sub="subject-taken", email=contractor.email)
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject="subject-taken", user=self.member)
        self.assertEqual(self.page_reason(self.link_by_session(browser, page)), "try_again")
        self.assertFalse(TeamIdentity.objects.filter(user=contractor).exists())
        self.assertFalse(TeamIdentity.objects.filter(user=removed).exists())


@people_settings()
class Test_TeamSSOOwnerLinksTheirTest(SSOProofsMixin, TestCase):
    def test_the_owner_links_their_own_sign_in_from_a_test_that_worked_once_in_that_browser(self):
        members = self.team.active_members().count()
        for other in (self.client_for(self.manager), self.client_for(self.owner), self.client_for(None)):
            result = self.try_sign_in()
            self.assertEqual(self.page_reason(self.link_owner(other, result)), "account_changed")
        self.assertEqual(self.identities(), [])

        result = self.try_sign_in()
        done = self.link_owner(self.owner_browser, result)
        self.assertEqual((done.status_code, self.page_reason(done)), (200, ""))
        self.assertIn("oidcowner", done.content.decode("utf-8"))
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, self.owner.pk, False)])
        self.assertEqual(self.actions("sso_linked"), [(self.owner.pk, {"domain": DOMAIN, "name": DOMAIN})])
        self.assertEqual(self.team.active_members().count(), members)
        self.assertEqual(self.seat(self.owner).role, TeamMember.ROLE_OWNER)
        self.assertEqual(self.signed_in_as(self.owner_browser), self.owner.pk)
        self.assertEqual(self.page_reason(self.link_owner(self.owner_browser, result)), "link_expired")
        # Linked, a test of the same sign in offers nothing more.
        self.assertNotIn('name="link"', self.try_sign_in().content.decode("utf-8"))

    def test_the_button_comes_only_with_a_test_that_worked_and_ends_with_that_test_or_its_provider(self):
        failed = self.try_sign_in(make_token=lambda nonce: self.token(nonce, key=self.other_key))
        self.assertNotEqual(self.page_reason(failed), "")
        self.assertNotIn('name="link"', failed.content.decode("utf-8"))

        # A later test ends the button of the one before it.
        earlier = self.try_sign_in()
        self.try_sign_in()
        self.assertEqual(self.page_reason(self.link_owner(self.owner_browser, earlier)), "link_expired")
        # So does another client id, and the provider's removal.
        result = self.try_sign_in()
        self.assertEqual(self.save(client_id="harbor-newsblur-second-client", client_secret=None)["code"], 1)
        self.assertEqual(self.page_reason(self.link_owner(self.owner_browser, result)), "provider_changed")
        self.assertEqual(self.save(client_secret=None)["code"], 1)
        result = self.try_sign_in()
        self.assertEqual(self.remove()["code"], 1)
        self.assertEqual(self.page_reason(self.link_owner(self.owner_browser, result)), "provider_changed")
        self.assertEqual(self.identities(), [])


@people_settings()
class Test_TeamSSOJoinAgain(SSOProofsMixin, TestCase):
    def left_with_identity(self):
        left = self.holder("harborleft", email="left@harbor.example")
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="subject-left", user=left, email=left.email
        )
        self.ended_seat(left, TeamMember.DEPARTURE_LEFT)
        return left

    def test_someone_who_left_is_asked_to_join_again_and_joins_only_by_pressing_join(self):
        left = self.left_with_identity()
        browser = self.client_for(None)
        asked = self.sign_in_through(browser, next_path="/", sub="subject-left", email=left.email)
        self.assert_template(asked, "team/sso_join.html")
        self.assertIn("Join Harbor Dispatch again", asked.content.decode("utf-8"))
        self.assertEqual(self.signed_in_as(browser), left.pk)
        self.assertEqual(self.seat(left).status, TeamMember.STATUS_REMOVED)
        joined = self.press_join(browser, asked)
        self.assertEqual((joined.status_code, joined["Location"]), (302, "/"))
        self.assertEqual(self.seat(left).status, TeamMember.STATUS_ACTIVE)
        actor, details = self.actions("member_joined")[-1]
        self.assertEqual((actor, details["via"], "earlier_seat" in details), (left.pk, "sso", True))

    def test_join_again_is_not_offered_while_joining_is_off_or_the_team_is_full(self):
        left = self.left_with_identity()
        TeamSSOConnection.objects.filter(pk=self.connection.pk).update(join_on_sign_in=False)
        self.team.seat_limit = 10
        self.team.save()
        for reason in ("joining_off", "seat_limit"):
            browser = self.client_for(None)
            page = self.sign_in_through(browser, next_path="/", sub="subject-left", email=left.email)
            self.assertEqual(self.page_reason(page), reason)
            self.assertNotIn('name="join"', page.content.decode("utf-8"))
            self.assertEqual(self.signed_in_as(browser), left.pk)
            self.assertEqual(self.seat(left).status, TeamMember.STATUS_REMOVED)
            TeamSSOConnection.objects.filter(pk=self.connection.pk).update(join_on_sign_in=True)
            self.team.seat_limit = self.team.active_members().count()
            self.team.save()


@people_settings()
class Test_TeamSSOTestEmailNote(SSOProofsMixin, TestCase):
    def note(self, user=None):
        return self.read(user or self.owner)["provider"]["test"]["email_note"]

    def stored(self):
        return TeamSSOConnection.objects.get(pk=self.connection.pk).tested_email_note

    def unverified(self, nonce):
        return self.token(nonce, email_verified=False)

    def test_the_security_tab_says_why_a_tests_email_wouldnt_count_until_a_test_whose_email_does(self):
        self.try_sign_in(make_token=self.unverified)
        owners = self.note()
        self.assertEqual(owners["reason"], "email_not_verified")
        self.assertTrue(owners["message"])
        self.assertEqual(self.note(self.manager), owners)
        # A test that fails afterwards shows no note.
        self.try_sign_in(make_token=lambda nonce: self.token(nonce, key=self.other_key))
        self.assertIsNone(self.note())
        # A later test whose email counts clears it.
        self.try_sign_in(make_token=self.unverified)
        self.assertIsNotNone(self.note())
        self.try_sign_in()
        self.assertIsNone(self.note())
        self.assertIsNone(self.stored())
        # Another provider, or its removal, clears it with the test.
        self.try_sign_in(make_token=lambda nonce: self.token(nonce, hd=OTHER_DOMAIN))
        self.assertEqual(self.note()["reason"], "other_organization")
        self.assertEqual(self.save(client_id="harbor-newsblur-second-client", client_secret=None)["code"], 1)
        self.assertIsNone(self.note())
        self.assertIsNone(self.stored())
        self.assertEqual(self.save(client_secret=None)["code"], 1)
        self.try_sign_in(make_token=self.unverified)
        self.assertEqual(self.stored(), "email_not_verified")
        self.assertEqual(self.remove()["code"], 1)
        self.assertIsNone(self.note())
        self.assertIsNone(self.stored())


@people_settings()
class Test_TeamSSOJoiningInActivity(SSOProofsMixin, TestCase):
    def test_turning_joining_on_or_off_is_written_to_activity_by_who_and_which_way(self):
        self.assert_refused(
            self.post(self.other_owner, "sso/joining", team_id=self.team.pk, join_on_sign_in="false"),
            "not_found",
        )
        for user, value in ((self.member, "false"), (self.owner, "false"), (self.owner, "true")):
            self.assertEqual(
                self.post(user, "sso/joining", team_id=self.team.pk, join_on_sign_in=value)["code"], 1
            )
        self.assertEqual(
            self.actions("sso_joining_changed"),
            [(self.member.pk, {"join_on_sign_in": False}), (self.owner.pk, {"join_on_sign_in": True})],
        )


@people_settings()
class Test_TeamSSOSeatNeedsAVerifiedDomain(SSOProofsMixin, TestCase):
    """A sign in gives a seat (by itself, by Join, or by Join again) only when its provider email counts
    (apps/team/sso_people.py vouched_email) and is on one of the team's verified domains, checked again when the seat
    is given. Everyone else is linked and signed in as before, and joins by invite."""

    def joined(self, *users):
        return [entry for entry in self.actions("member_joined") if entry[0] in [user.pk for user in users]]

    def lose(self, domain):
        """The domain as the daily check leaves one whose record stayed missing past its seven days."""
        TeamDomain.objects.filter(pk=domain.pk).update(
            verified_date=None, failing_since=datetime.datetime.now() - datetime.timedelta(days=9)
        )

    def join_by_hand(self, browser, user, issuer, subject, email):
        """The join step's record for user's sign in, made as apps/team/sso_signin.py _act_on makes one (email is the
        one the sign in's provider vouched for, or None), and posted to /sso/join from user's browser."""
        join = social_auth.remember(
            sso_signin.JOIN_KIND,
            {
                "connection_id": self.connection.pk,
                "public_id": self.connection.public_id,
                "issuer": issuer,
                "subject": subject,
                "email": email,
                "user_id": user.pk,
                "session_key": browser.session.session_key,
                "next": "/",
            },
        )
        return self.committed(lambda: browser.post("/sso/join", {"join": join}))

    def assert_signed_in_without_a_seat(self, browser, page, user, why):
        self.assertEqual(
            (self.signed_in_as(browser), self.page_reason(page)), (user.pk, "ask_for_invite"), why
        )
        self.assertNotIn('name="join"', page.content.decode("utf-8"), why)
        # Someone signed in is never told to sign in first.
        signed_out = sso_signin._sign_in_message(sso_people.ASK_FOR_INVITE, self.team)
        self.assertNotIn(escape(signed_out), page.content.decode("utf-8"), why)
        seat = self.seat(user)
        self.assertTrue(seat is None or seat.status != TeamMember.STATUS_ACTIVE, why)

    def test_linking_a_sign_in_whose_email_doesnt_count_on_a_verified_domain_signs_in_and_gives_no_seat(self):
        for name, email, claims, vouched in (
            ("kim", "kim@%s" % OUTSIDE_DOMAIN, {}, "kim@%s" % OUTSIDE_DOMAIN),
            ("lee", "lee@%s" % DOMAIN, {"email_verified": False}, None),
            ("pat", "pat@%s" % DOMAIN, {"iss": GOOGLE_ISSUER}, None),
        ):
            issuer = claims.get("iss", ISSUER)
            if issuer != ISSUER:
                self.provider_at(issuer)
            person = self.person("harbor%s" % name, email=email)
            browser = self.client_for(person)
            subject = "subject-%s" % name
            offer = self.sign_in_through(browser, next_path="/", sub=subject, email=email, **claims)
            self.assert_template(offer, "team/sso_link_session.html")
            done = self.link_by_session(browser, offer)
            self.assert_signed_in_without_a_seat(browser, done, person, name)
            self.assertTrue(TeamIdentity.objects.filter(issuer=issuer, subject=subject, user=person).exists())
            # The join step's record for this sign in, posted all the same, gives no seat.
            refused = self.join_by_hand(browser, person, issuer, subject, vouched)
            self.assert_signed_in_without_a_seat(browser, refused, person, name)
            self.assertEqual(self.joined(person), [], name)

    def test_a_later_sign_in_whose_email_doesnt_count_on_a_verified_domain_signs_in_and_never_joins(self):
        existed = self.person("harborexisted", email="kim@%s" % OUTSIDE_DOMAIN)
        made = self.person("harbormade", email="made@%s" % DOMAIN)
        for user, made_account in ((existed, False), (made, True)):
            TeamIdentity.objects.create(
                team=self.team,
                issuer=ISSUER,
                subject="subject-%s" % user.username,
                user=user,
                email=user.email,
                made_account=made_account,
            )
        for claims in (
            {"email": "kim@%s" % OUTSIDE_DOMAIN},
            {"email": "made@%s" % DOMAIN, "email_verified": False},
            {"email": "made@%s" % DOMAIN, "hd": OUTSIDE_DOMAIN},
            {"drop": ("email",)},
        ):
            for user in (existed, made):
                browser = self.client_for(None)
                page = self.sign_in_through(
                    browser, next_path="/", sub="subject-%s" % user.username, **claims
                )
                self.assert_signed_in_without_a_seat(browser, page, user, (user.username, claims))
        self.assertEqual(self.joined(existed, made), [])

    def test_an_invited_contractor_links_their_outside_email_and_lands_in_the_seat_their_invite_gave(self):
        contractor = self.person("harborcontractor", email="kim@%s" % OUTSIDE_DOMAIN)
        token = self.join_link_token(self.team, self.owner)
        self.assertEqual(self.post(contractor, "accept_invite", token=token)["code"], 1)
        seat = self.seat(contractor)
        browser = self.client_for(contractor)
        offer = self.sign_in_through(browser, next_path="/?next=team", email=contractor.email)
        done = self.link_by_session(browser, offer)
        self.assertEqual((done.status_code, self.page_reason(done)), (302, None))
        self.assertEqual(done["Location"], "/?next=team")
        self.assertEqual(self.signed_in_as(browser), contractor.pk)
        later = self.client_for(None)
        landed = self.sign_in_through(later, next_path="/", email=contractor.email)
        self.assertEqual((landed.status_code, self.signed_in_as(later)), (302, contractor.pk))
        kept = self.seat(contractor)
        self.assertEqual(
            (kept.pk, kept.status, kept.role), (seat.pk, TeamMember.STATUS_ACTIVE, TeamMember.ROLE_MEMBER)
        )
        self.assertEqual([details["via"] for _, details in self.joined(contractor)], ["link"])

    def test_someone_who_left_is_asked_to_join_again_only_while_their_email_counts_on_a_verified_domain(self):
        left = self.holder("harborleft", email="left@%s" % DOMAIN)
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="subject-left", user=left, email=left.email
        )
        self.ended_seat(left, TeamMember.DEPARTURE_LEFT)
        browser = self.client_for(None)
        asked = self.sign_in_through(browser, next_path="/", sub="subject-left", email=left.email)
        self.assertIn("Join Harbor Dispatch again", asked.content.decode("utf-8"))
        for claims in (
            {"email": left.email, "email_verified": False},
            {"email": "left@%s" % OUTSIDE_DOMAIN},
            {"drop": ("email",)},
        ):
            later = self.client_for(None)
            page = self.sign_in_through(later, next_path="/", sub="subject-left", **claims)
            self.assert_signed_in_without_a_seat(later, page, left, claims)
        # The team's domain lost its verification: Join again isn't offered, and the one shown before gives no seat.
        self.lose(self.domain)
        later = self.client_for(None)
        page = self.sign_in_through(later, next_path="/", sub="subject-left", email=left.email)
        self.assert_signed_in_without_a_seat(later, page, left, "lost")
        self.assert_signed_in_without_a_seat(browser, self.press_join(browser, asked), left, "pressed")
        self.assertEqual(self.seat(left).status, TeamMember.STATUS_REMOVED)
        self.assertEqual(self.joined(left), [])

    def test_no_account_is_made_when_the_domain_lost_its_verification_while_the_sign_in_went_on(self):
        username_for = sso_people.available_username

        def losing_the_domain(email):
            # The daily check takes the domain's verification away after resolve read it, before the lock is taken.
            self.lose(self.domain)
            return username_for(email)

        before = (User.objects.count(), self.team.active_members().count())
        browser = self.client_for(None)
        with patch.object(sso_people, "available_username", side_effect=losing_the_domain):
            page = self.sign_in_through(browser, next_path="/", sub="subject-new", email="new@%s" % DOMAIN)
        self.assertEqual((self.page_reason(page), self.signed_in_as(browser)), ("ask_for_invite", None))
        self.assertEqual((User.objects.count(), self.team.active_members().count()), before)
        self.assertEqual(self.identities(), [])

    def test_join_gives_no_seat_once_the_domain_lost_its_verification_after_the_join_step_was_shown(self):
        holder = self.holder()
        browser = self.client_for(None)
        asked = self.prove(browser, self.sign_in_through(browser, next_path="/"), PASSWORD)
        self.assert_template(asked, "team/sso_join.html")
        self.lose(self.domain)
        refused = self.press_join(browser, asked)
        self.assert_signed_in_without_a_seat(browser, refused, holder, "pressed")
        self.assertIsNone(self.seat(holder))
        self.assertEqual(self.joined(holder), [])
