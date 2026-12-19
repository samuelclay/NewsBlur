"""A personal email a teammate adds while their team requires single sign-on (apps/team/sso_recovery.py), and "Email me
my sites" for an account the team's single sign-on closed. Every request goes through its real view and the real
middleware; the provider is the one apps/team/test_team_sso_oidc.py stands in for, mail is read from mail.outbox, and
the export task's body runs in place of queueing it.

Ways this can fail, listed before the code (the brief's list):
- someone not asked adds one: on no team, a Premium Team, a team not requiring single sign-on, the owner, staff, or a
  teammate whose account existed and whose email is on none of the team's domains;
- an unconfirmed address gets a reset, an export, or becomes the account's email;
- a link confirms twice, after 7 days, for another account, or after the address was replaced; the token is stored or
  logged; opening it signs someone in;
- opening the link confirms the address or uses the link up, since some mail services open every link in a message
  before its reader does; a post that doesn't come from the link's own page confirms, or uses the link up;
- an address another account uses is accepted, or becomes the account's email after another account took it;
- a reset goes to a personal email for a covered or closed account, or to the account's own email when a confirmed
  personal email exists; typing the personal email finds no account, or the wrong one;
- setting a password makes it the account's email while a seat is held, doesn't once none is, leaves the row, or half
  happens;
- closed sites go to an unconfirmed address, the account's own, a typed address without staff, or anyone who didn't
  just prove the account (a made up key, a key used twice, from another browser, an old one);
- "Email me my sites" asks nothing when a browser presses it on a page that carries it, or a post from anywhere but
  such a page asks;
- the file holds a team's site; two exports go out in a day; an answer or a log line holds the address;
- the password door's closed page changes what a wrong password, an active account or another inactive account reads;
- a staff action works for non-staff; opening leaves the lock live, the fresh token or the account inactive; sending
  writes nothing to Activity;
- the payload key costs a query off a requiring team; an active account's sign in or signed in request costs more;
- an email to the account's own address holds the personal email."""

import datetime
import hashlib
import re
import time
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.db import DatabaseError
from django.test import TestCase
from django.utils.html import escape

from apps.profile import test_session_index
from apps.profile.models import Profile
from apps.profile.session_index import end_sessions, list_key, session_server
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.models import Feed
from apps.social.models import MSocialProfile
from apps.team.grants import grant_team_pro
from apps.team.models import TeamActivity, TeamMember, TeamRecoveryEmail
from apps.team.test_team_sso_accounts import AccountsMixin
from apps.team.test_team_sso_require import PASSWORD, require_settings

# apps/team/test_team_sso_recovery.py: the block of ids these tests give accounts, teams, connections, domains,
# identities, locks and personal emails, which nobody else's tests use.
RECOVERY_TEST_IDS = (
    ("auth_user", 973000),
    ("team_team", 973000),
    ("team_teamssoconnection", 973000),
    ("team_teamdomain", 973000),
    ("team_teamidentity", 973000),
    ("team_teamaccountlock", 973000),
    ("team_teamrecoveryemail", 973000),
)
FIRST_ID = 973000
LAST_ID = 973499
LINK = re.compile(r"/team/sso/personal_email/confirm/([\w-]+)")
BUTTON = re.compile(r'<form method="post" action="([^"]+)" class="NB-sso-personal-email-confirm">')
SITES_BUTTON = re.compile(r'<form method="post" action="([^"]+)" class="NB-sso-closed-sites">')
KEY = re.compile(r'name="key" value="([^"]+)"')
HELP = "samuel@newsblur.com"
SENT = "We sent your sites to the personal email you added."
SENT_TODAY = "We sent your sites to the personal email you added in the last day. You can ask again tomorrow."
NOT_ASKED = "not_asked"


class RecoveryMixin(AccountsMixin):
    """apps/team/test_team_sso_recovery.py: S9a's Harbor Dispatch with Require single sign-on on."""

    test_ids = RECOVERY_TEST_IDS

    def setUp(self):
        super().setUp()
        self.require()
        # apps/team/test_team_sso_recovery.py: the export task's body runs in place of queueing it.
        from apps.team.tasks import ExportClosedAccount

        self.exports = self.patch(ExportClosedAccount, "delay", side_effect=self.export_in_place)
        mail.outbox = []

    def export_in_place(self, user_id, staff_key=None):
        from apps.team.tasks import ExportClosedAccount

        ExportClosedAccount(user_id, staff_key=staff_key)

    def end_block_sessions(self):
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def add(self, user, address):
        return self.post(user, "sso/personal_email/add", email=address)

    def token_sent_to(self, address):
        sent = [message for message in mail.outbox if message.to == [address]]
        self.assertTrue(sent, address)
        return LINK.search(sent[-1].body).group(1)

    def link_path(self, token):
        return "/team/sso/personal_email/confirm/%s" % token

    def open_link(self, token, client=None):
        return (client or self.client_for(None)).get(self.link_path(token))

    def form_headers(self, page):
        """The headers a browser sends with a form posted to this site from page, a response of this site, as the Fetch
        standard sets them from the page's Referrer-Policy: under no-referrer the form posts its Origin as null and no
        Referer; under any other policy, this site's Origin and the page's address as Referer. Sec-Fetch-Site is
        same-origin either way."""
        headers = {"HTTP_SEC_FETCH_SITE": "same-origin"}
        if page.get("Referrer-Policy") == "no-referrer":
            headers["HTTP_ORIGIN"] = "null"
        else:
            headers.update(
                HTTP_ORIGIN="http://testserver",
                HTTP_REFERER="http://testserver%s" % page.request["PATH_INFO"],
            )
        return headers

    def press(self, token, client=None, left_open=False):
        """Press "Confirm this address" on the link's page in client, sending what a browser sends with that form
        (form_headers). The link is opened now and its page must carry the button, unless left_open: a page opened
        earlier, while the link was good, still has its button, so the press goes to the link's own address whatever
        the link reads now."""
        client = client or self.client_for(None)
        page = self.open_link(token, client)
        action = self.link_path(token)
        if not left_open:
            button = BUTTON.search(page.content.decode("utf-8"))
            self.assertIsNotNone(button, self.page_reason(page))
            action = button.group(1)
        return client.post(action, **self.form_headers(page))

    def confirmed(self, user, address):
        self.assertEqual(self.add(user, address)["code"], 1)
        self.assertEqual(self.press(self.token_sent_to(address)).status_code, 200)
        self.assertEqual(self.row_of(user).confirmed_email, address)

    def row_of(self, user):
        return TeamRecoveryEmail.objects.filter(user=user).first()

    def existed_with_grant(self, name):
        user = self.existed(name)
        grant_team_pro(TeamMember.objects.get(team=self.team, user=user))
        return user

    def forgot(self, address):
        """Where /profile/forgot_password sends a reset for address, and its answer."""
        mail.outbox = []
        answer = self.client_for(None).post("/profile/forgot_password", {"email": address})
        return [message.to for message in mail.outbox], answer

    def key_on(self, page):
        found = KEY.search(page.content.decode("utf-8"))
        return found.group(1) if found else None

    def ask(self, client, shown_on, key=None, as_page=True):
        """Press "Email me my sites" in client on shown_on, the page that carried the button: its form's action, the
        page's key (or key in its place) and page=1, with the headers a browser sends from that page (form_headers).
        as_page False leaves page=1 out, for the JSON answer."""
        button = SITES_BUTTON.search(shown_on.content.decode("utf-8"))
        self.assertIsNotNone(button, shown_on.status_code)
        data = {"key": key or self.key_on(shown_on)}
        if as_page:
            data["page"] = "1"
        headers = self.form_headers(shown_on)
        return self.committed(lambda: client.post(button.group(1), data, **headers))

    def app_ask(self, client, key):
        """An app's ask with the key its JSON answer carried, posted as an app posts it: none of a browser's
        headers."""
        return self.committed(lambda: client.post("/team/sso/closed_sites", {"key": key}))

    def sites_mail(self):
        return [message for message in mail.outbox if message.subject == "Your NewsBlur sites"]

    def staff(self, name="harborstaff"):
        user = self.person(name)
        User.objects.filter(pk=user.pk).update(is_staff=True)
        return User.objects.get(pk=user.pk)


@require_settings()
class Test_WhoIsAsked(RecoveryMixin, TestCase):
    def test_only_someone_asked_may_add_one(self):
        made, _ = self.made("harborasked")
        existed = self.existed("harborexisting")
        for user in (made, existed):
            with self.subTest(user.username):
                self.assertEqual(self.add(user, "%s@home.example" % user.username)["code"], 1)
        staff = self.teammate("harborstaffer", email="harborstaffer@harbor.example")
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        not_asked = [
            self.person("nobodysteam", email="nobody@harbor.example"),
            self.teammate("tidewaterone", team=self.plain_team, email="tidewaterone@harbor.example"),
            self.teammate("bayportone", team=self.other_team, email="bayportone@harbor.example"),
            self.owner,
            User.objects.get(pk=staff.pk),
            self.teammate("harboroutside", email="harboroutside@outside.example"),
        ]
        mail.outbox = []
        for user in not_asked:
            with self.subTest(user.username):
                self.assertEqual(self.add(user, "%s@home.example" % user.username)["reason"], NOT_ASKED)
                self.assertIsNone(self.row_of(user))
        self.require(on=False)
        self.assertEqual(self.add(existed, "again@home.example")["reason"], NOT_ASKED)
        self.assertEqual(mail.outbox, [])

    def test_the_payload_asks_each_with_its_sentence(self):
        made, _ = self.made("harborpayload")
        existed = self.existed("harborexistingpayload")
        self.confirmed(existed, "existing@home.example")
        self.assertEqual(
            self.get(made, "")["team"]["personal_email"],
            {
                "asked": True,
                "message": "Add a personal email so we can send you your sites if you leave Harbor Dispatch.",
                "email": None,
                "confirmed": False,
                "pending_email": None,
            },
        )
        self.assertEqual(
            self.get(existed, "")["team"]["personal_email"],
            {
                "asked": True,
                "message": "Add a personal email so you can get back into this account if you leave Harbor Dispatch.",
                "email": "existing@home.example",
                "confirmed": True,
                "pending_email": None,
            },
        )
        owner = self.get(self.owner, "")["team"]["personal_email"]
        self.assertEqual((owner["asked"], owner["message"]), (False, None))

    def test_the_payload_reads_nothing_more_off_a_requiring_team(self):
        bayport = self.teammate("bayportreader", team=self.other_team)
        plain = self.teammate("tidewaterreader", team=self.plain_team)
        harbor = self.existed("harboroff")
        self.confirmed(harbor, "harboroff@home.example")
        self.require(on=False)
        for viewer in (self.other_owner, bayport, self.plain_owner, plain, harbor, self.owner):
            with self.subTest(viewer.username):
                sql, _, _ = test_session_index.Test_SessionListCost.record(self, lambda: self.get(viewer, ""))
                self.assertIsNone(self.get(viewer, "")["team"]["personal_email"])
                self.assertFalse([query for query in sql if "team_teamrecoveryemail" in query])
                self.assertFalse([query for query in sql if "team_teamdomain" in query])
                connection_reads = [query for query in sql if "team_teamssoconnection" in query]
                self.assertLessEqual(len(connection_reads), 1)


@require_settings()
class Test_TheLink(RecoveryMixin, TestCase):
    def test_opening_the_link_however_often_confirms_nothing_and_shows_the_button(self):
        user = self.existed("harboropen")
        self.add(user, "open@home.example")
        token = self.token_sent_to("open@home.example")
        waiting = self.row_of(user)
        anyone = self.client_for(None)
        for _ in range(3):
            page = self.open_link(token, anyone)
            content = page.content.decode("utf-8")
            self.assertEqual((page.status_code, self.page_reason(page)), (200, "waiting"))
            self.assertIn("open@home.example", content)
            self.assertNotIn(user.username, content)
            self.assertEqual(BUTTON.search(content).group(1), self.link_path(token))
            self.assertEqual(dict(page.cookies), {})
        self.assertIsNone(self.signed_in_as(anyone))
        row = self.row_of(user)
        self.assertEqual(
            (row.confirmed_email, row.confirmed_date, row.pending_email, row.token_hash, row.link_sent_date),
            (None, None, "open@home.example", waiting.token_hash, waiting.link_sent_date),
        )
        self.assertEqual(self.page_reason(self.press(token, anyone)), "confirmed")

    def test_the_button_confirms_once_signed_out_and_signs_nobody_in(self):
        user = self.existed("harborlink")
        with self.assertLogs("newsblur", level="INFO") as logs:
            self.assertEqual(self.add(user, "link@home.example")["code"], 1)
            token = self.token_sent_to("link@home.example")
            anyone = self.client_for(None)
            page = self.press(token, anyone)
        self.assertEqual((page.status_code, self.page_reason(page)), (200, "confirmed"))
        self.assertEqual(dict(page.cookies), {})
        self.assertIsNone(self.signed_in_as(anyone))
        row = self.row_of(user)
        self.assertEqual(
            (row.confirmed_email, row.pending_email, row.token_hash), ("link@home.example", None, None)
        )
        self.assertFalse(TeamRecoveryEmail.objects.filter(token_hash=token).exists())
        for line in logs.output:
            self.assertNotIn(token, line)
            self.assertNotIn("link@home.example", line)
        for again in (self.press(token, left_open=True), self.open_link(token)):
            self.assertEqual((again.status_code, self.page_reason(again)), (400, "dead"))
        self.assertEqual(
            TeamRecoveryEmail.objects.filter(pk=row.pk).values("email", "confirmed_date").get(),
            {"email": "link@home.example", "confirmed_date": row.confirmed_date},
        )

    def test_only_a_press_from_our_own_page_confirms_and_any_other_post_leaves_the_link_good(self):
        user = self.existed("harborcross")
        self.add(user, "cross@home.example")
        token = self.token_sent_to("cross@home.example")
        waiting = self.row_of(user)
        for headers in (
            {"HTTP_SEC_FETCH_SITE": "cross-site"},
            {"HTTP_ORIGIN": "https://elsewhere.example"},
        ):
            with self.subTest(headers):
                page = self.client_for(None).post(self.link_path(token), **headers)
                self.assertEqual((page.status_code, self.page_reason(page)), (400, "dead"))
        row = self.row_of(user)
        self.assertEqual(
            (row.confirmed_email, row.pending_email, row.token_hash),
            (None, "cross@home.example", waiting.token_hash),
        )
        self.assertEqual(self.page_reason(self.press(token)), "confirmed")

    def test_the_link_is_kept_only_as_its_hash(self):
        user = self.existed("harborhash")
        self.add(user, "hash@home.example")
        token = self.token_sent_to("hash@home.example")
        row = self.row_of(user)
        self.assertEqual(row.token_hash, hashlib.sha256(token.encode("utf-8")).hexdigest())
        self.assertNotIn(token, str(TeamRecoveryEmail.objects.filter(pk=row.pk).values().get()))

    def test_an_old_link_or_one_for_a_replaced_address_confirms_nothing(self):
        user = self.existed("harborreplace")
        self.add(user, "first@home.example")
        first = self.token_sent_to("first@home.example")
        self.add(user, "second@home.example")
        for page in (self.open_link(first), self.press(first, left_open=True)):
            self.assertEqual(self.page_reason(page), "dead")
        self.assertEqual(self.row_of(user).pending_email, "second@home.example")
        self.assertEqual(self.press(self.token_sent_to("second@home.example")).status_code, 200)
        # A replacement waits while the confirmed address stands.
        self.add(user, "third@home.example")
        row = self.row_of(user)
        self.assertEqual(
            (row.confirmed_email, row.pending_email), ("second@home.example", "third@home.example")
        )
        third = self.token_sent_to("third@home.example")
        TeamRecoveryEmail.objects.filter(pk=row.pk).update(
            link_sent_date=datetime.datetime.now() - datetime.timedelta(days=7, minutes=1)
        )
        for page in (self.open_link(third), self.press(third, left_open=True)):
            self.assertEqual(self.page_reason(page), "dead")
        self.assertEqual(self.row_of(user).confirmed_email, "second@home.example")

    def test_a_link_confirmed_in_another_accounts_browser_confirms_only_its_own_row(self):
        user = self.existed("harborowner")
        self.add(user, "mine@home.example")
        browser = self.client_for(self.member)
        self.assertEqual(self.press(self.token_sent_to("mine@home.example"), browser).status_code, 200)
        self.assertEqual(self.signed_in_as(browser), self.member.pk)
        self.assertEqual(self.row_of(user).confirmed_email, "mine@home.example")
        self.assertIsNone(self.row_of(self.member))

    def test_sending_links_is_limited_to_a_few_a_day(self):
        user = self.existed("harborlimit")
        for number in range(TeamRecoveryEmail.LINKS_PER_DAY):
            self.assertEqual(self.add(user, "limit%s@home.example" % number)["code"], 1)
        refused = self.add(user, "limit@home.example")
        self.assertEqual(
            (refused["reason"], refused["message"]),
            ("too_many_links", "You can send up to 3 links a day. Try again tomorrow."),
        )
        self.assertEqual(len(mail.outbox), TeamRecoveryEmail.LINKS_PER_DAY)
        TeamRecoveryEmail.objects.filter(user=user).update(
            link_sends_since=datetime.datetime.now() - datetime.timedelta(days=1, minutes=1)
        )
        self.assertEqual(self.add(user, "limit@home.example")["code"], 1)

    def test_the_link_email_carries_no_way_into_the_account(self):
        user = self.existed("harborquiet")
        self.add(user, "quiet@home.example")
        sent = [message for message in mail.outbox if message.to == ["quiet@home.example"]][0]
        token = Profile.objects.get(user=user).secret_token
        for text in (sent.body, sent.alternatives[0][0], str(sent.extra_headers)):
            self.assertNotIn(token, text)
            self.assertNotIn(user.username, text)


@require_settings()
class Test_TheAddress(RecoveryMixin, TestCase):
    def test_the_address_is_held_to_the_rule_account_holds_an_email_to(self):
        user = self.existed("harborrule")
        other = self.existed("harborother")
        self.confirmed(other, "taken@home.example")
        mail.outbox = []
        for address, reason in (
            (user.email.upper(), "own_email"),
            (self.member.email.upper(), "email_taken"),
            ("Taken@Home.example", "email_taken"),
            ("not an address", "invalid_email"),
        ):
            with self.subTest(address):
                self.assertEqual(self.add(user, address)["reason"], reason)
        self.assertIsNone(self.row_of(user))
        self.assertEqual(mail.outbox, [])

    def test_confirming_checks_the_address_again(self):
        user = self.existed("harborcheck")
        self.add(user, "check@home.example")
        User.objects.filter(pk=self.member.pk).update(email="check@home.example")
        page = self.press(self.token_sent_to("check@home.example"))
        self.assertEqual((page.status_code, self.page_reason(page)), (400, "taken"))
        row = self.row_of(user)
        self.assertEqual((row.confirmed_email, row.pending_email, row.token_hash), (None, None, None))

    def test_two_accounts_may_wait_on_one_address_and_the_first_confirmed_takes_it(self):
        first = self.existed("harborfirst")
        second = self.existed("harborsecond")
        self.assertEqual(self.add(first, "shared@home.example")["code"], 1)
        first_token = self.token_sent_to("shared@home.example")
        self.assertEqual(self.add(second, "shared@home.example")["code"], 1)
        second_token = self.token_sent_to("shared@home.example")
        self.assertEqual(self.page_reason(self.press(first_token)), "confirmed")
        page = self.press(second_token)
        self.assertEqual((page.status_code, self.page_reason(page)), (400, "taken"))
        row = self.row_of(second)
        self.assertEqual((row.confirmed_email, row.pending_email, row.token_hash), (None, None, None))
        self.assertEqual(self.row_of(first).confirmed_email, "shared@home.example")


@require_settings()
class Test_TheReset(RecoveryMixin, TestCase):
    def test_an_unconfirmed_address_does_nothing_anywhere(self):
        user = self.existed("harborpending")
        self.add(user, "pending@home.example")
        self.assertEqual(self.leave(user)["code"], 1)
        sent, answer = self.forgot("pending@home.example")
        self.assertEqual((sent, answer.status_code), ([], 200))
        sent, _ = self.forgot(user.email)
        self.assertEqual(sent, [["%s <%s>" % (user, user.email)]])
        self.client_for(user).post("/profile/forgot_password_return", {"password": "new-password"})
        self.assertEqual(User.objects.get(pk=user.pk).email, user.email)

    def test_a_reset_goes_to_the_confirmed_personal_email_instead_whichever_is_typed(self):
        user = self.existed("harborreset")
        self.confirmed(user, "reset@home.example")
        # On a team that no longer requires single sign-on, still holding the seat.
        self.require(on=False)
        for typed in (user.email, "RESET@home.example"):
            with self.subTest(typed):
                sent, answer = self.forgot(typed)
                self.assertEqual(sent, [["%s <%s>" % (user, "reset@home.example")]])
                self.assertEqual(answer.status_code, 302)
        self.assertEqual(self.leave(user)["code"], 1)
        sent, _ = self.forgot(user.email)
        self.assertEqual(sent, [["%s <%s>" % (user, "reset@home.example")]])

    def test_no_reset_for_a_covered_or_closed_account_whatever_is_typed(self):
        covered = self.existed("harborcovered")
        self.confirmed(covered, "covered@home.example")
        closed, _ = self.made("harborclosedreset")
        self.confirmed(closed, "closed@home.example")
        self.assertEqual(self.remove_teammate(self.manager, closed)["code"], 1)
        anyone = self.person("harboranyone")
        _, expected = self.forgot(anyone.email)
        for typed in (covered.email, "covered@home.example", closed.email, "closed@home.example"):
            with self.subTest(typed):
                sent, answer = self.forgot(typed)
                self.assertEqual(sent, [])
                self.assertEqual((answer.status_code, answer["Location"]), (302, expected["Location"]))

    def test_another_accounts_own_email_is_found_before_a_personal_email(self):
        user = self.existed("harborfirst")
        self.confirmed(user, "shared@home.example")
        self.assertEqual(self.leave(user)["code"], 1)
        other = self.person("elsewhere")
        User.objects.filter(pk=other.pk).update(email="shared@home.example")
        sent, _ = self.forgot("shared@home.example")
        self.assertEqual(sent, [["%s <%s>" % (other, "shared@home.example")]])


@require_settings()
class Test_ThePasswordPage(RecoveryMixin, TestCase):
    def set_password(self, user, password="new-password"):
        client = self.client_for(user)
        return self.committed(lambda: client.post("/profile/forgot_password_return", {"password": password}))

    def test_with_no_seat_setting_a_password_makes_it_the_accounts_email(self):
        user = self.existed("harborswitch")
        self.confirmed(user, "switch@home.example")
        self.assertEqual(self.leave(user)["code"], 1)
        self.addCleanup(lambda: MSocialProfile.objects(user_id=user.pk).delete())
        self.assertEqual(self.set_password(user).status_code, 302)
        user = User.objects.get(pk=user.pk)
        self.assertEqual(user.email, "switch@home.example")
        self.assertTrue(user.check_password("new-password"))
        self.assertIsNone(self.row_of(user))
        self.assertEqual(MSocialProfile.get_user(user.pk).email, "switch@home.example")

    def test_with_a_seat_the_work_email_stays(self):
        user = self.existed("harborseat")
        self.confirmed(user, "seat@home.example")
        self.require(on=False)
        self.set_password(user)
        self.assertEqual(User.objects.get(pk=user.pk).email, user.email)
        self.assertEqual(self.row_of(user).confirmed_email, "seat@home.example")

    def test_an_address_another_account_took_meanwhile_stays_out(self):
        user = self.existed("harbortaken")
        self.confirmed(user, "taken@home.example")
        self.assertEqual(self.leave(user)["code"], 1)
        User.objects.filter(pk=self.member.pk).update(email="taken@home.example")
        page = self.set_password(user)
        self.assertEqual(page.status_code, 200)
        self.assertIn(
            escape("Another account uses the personal email you added now"), page.content.decode("utf-8")
        )
        self.assertEqual(User.objects.get(pk=user.pk).email, user.email)
        self.assertTrue(User.objects.get(pk=user.pk).check_password("new-password"))
        self.assertIsNotNone(self.row_of(user))

    def test_a_failure_while_switching_leaves_the_email_the_row_and_the_password(self):
        user = self.existed("harborhalf")
        self.confirmed(user, "half@home.example")
        self.assertEqual(self.leave(user)["code"], 1)
        with patch.object(TeamRecoveryEmail, "delete", side_effect=DatabaseError("stand-in")):
            with self.assertRaises(DatabaseError):
                self.set_password(user)
        user = User.objects.get(pk=user.pk)
        self.assertEqual(user.email, "harborhalf@harbor.example")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(self.row_of(user).confirmed_email, "half@home.example")


@require_settings()
class Test_TheSeatEndedEmail(RecoveryMixin, TestCase):
    def ended_mail(self, user):
        sent = [message for message in mail.outbox if user.email in message.to[0]]
        self.assertEqual(len(sent), 1, user.username)
        return sent[0].body + sent[0].alternatives[0][0]

    def test_it_tells_where_a_reset_goes_without_the_address(self):
        added = self.existed_with_grant("harboradded")
        self.confirmed(added, "added@home.example")
        none = self.existed_with_grant("harbornone")
        outside = self.teammate("harboroutsider", email="harboroutsider@outside.example")
        grant_team_pro(TeamMember.objects.get(team=self.team, user=outside))
        closed, _ = self.made("harborclosedmail")
        self.confirmed(closed, "closedmail@home.example")
        mail.outbox = []
        for user in (added, none, outside):
            self.assertEqual(self.leave(user)["code"], 1)
        self.assertEqual(self.remove_teammate(self.manager, closed)["code"], 1)
        reset = "use Forgot password and we'll write to the personal email you added."
        help_line = "write to %s and we" % HELP
        body = self.ended_mail(added)
        self.assertIn(reset, body)
        self.assertNotIn("added@home.example", body)
        body = self.ended_mail(none)
        self.assertIn(help_line, body)
        self.assertNotIn(reset, body)
        for user in (outside, closed):
            body = self.ended_mail(user)
            self.assertNotIn("Forgot password", body)
            self.assertNotIn(HELP, body)
            self.assertNotIn("closedmail@home.example", body)


@require_settings()
class Test_ClosedSites(RecoveryMixin, TestCase):
    def closed_with_sites(self, name, address=None):
        """An account Harbor's single sign-on made, with a site in a folder of its own and, with address, that
        confirmed personal email, closed by a manager's removal."""
        user, _ = self.made(name, password=PASSWORD)
        own = Feed.objects.create(
            feed_address="https://%s.example/feed.xml" % name, feed_title="Own %s" % name
        )
        UserSubscription.objects.create(user=user, feed=own)
        UserSubscriptionFolders.objects.update_or_create(
            user=user, defaults={"folders": '[{"Kept folder": [%s]}]' % own.pk}
        )
        if address:
            self.confirmed(user, address)
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        self.assertTrue(self.is_closed(user))
        return user

    def test_the_sites_go_to_the_confirmed_personal_email_once_a_day(self):
        team_site = Feed.objects.create(
            feed_address="https://harbordesk.example/feed.xml", feed_title="Team desk"
        )
        UserSubscription.objects.create(user=self.owner, feed=team_site)
        user = self.closed_with_sites("harborsites", "sites@home.example")
        browser = self.client_for(None)
        page = self.web_login(browser, user)
        self.assertEqual(page.status_code, 403)
        self.assertIn(escape(self.closed_sentence()), page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(browser))
        mail.outbox = []
        with self.assertLogs("newsblur", level="INFO") as logs:
            answer = self.ask(browser, page)
        self.assertEqual(answer.status_code, 200)
        self.assertIn(escape(SENT), answer.content.decode("utf-8"))
        self.assertNotIn("sites@home.example", answer.content.decode("utf-8"))
        for line in logs.output:
            self.assertNotIn("sites@home.example", line)
        sent = self.sites_mail()
        self.assertEqual([message.to for message in sent], [["sites@home.example"]])
        opml = sent[0].attachments[0][1]
        self.assertIn("Kept folder", opml)
        self.assertIn("Own harborsites", opml)
        self.assertNotIn("Team desk", opml)
        lock = self.lock_of(user)
        self.assertIsNotNone(lock.export_requested_date)
        self.assertIsNotNone(lock.export_sent_date)
        # A second ask the same day, from a fresh sign in, sends nothing.
        again = self.client_for(None)
        page = self.web_login(again, user)
        answer = self.ask(again, page, as_page=False)
        self.assertEqual(answer.json(), {"code": -1, "reason": "sites_sent_today", "message": SENT_TODAY})
        self.assertEqual(len(self.sites_mail()), 1)

    def test_an_ask_a_day_after_the_last_ask_is_sent_however_recent_its_send(self):
        user = self.closed_with_sites("harborsitesagain", "again@home.example")
        now = datetime.datetime.now()
        lock = self.lock_of(user)
        lock.export_requested_date = now - datetime.timedelta(days=1, minutes=2)
        lock.export_sent_date = now - datetime.timedelta(days=1) + datetime.timedelta(minutes=2)
        lock.save(update_fields=["export_requested_date", "export_sent_date"])
        mail.outbox = []
        browser = self.client_for(None)
        answer = self.ask(browser, self.web_login(browser, user), as_page=False)
        self.assertEqual(answer.json()["reason"], "sites_sent")
        self.assertEqual([message.to for message in self.sites_mail()], [["again@home.example"]])
        # The same ask's task delivered a second time sends nothing more.
        self.export_in_place(user.pk)
        self.assertEqual(len(self.sites_mail()), 1)

    def test_a_key_made_up_used_twice_from_another_browser_or_old_sends_nothing(self):
        user = self.closed_with_sites("harborkeys", "keys@home.example")
        browser = self.client_for(None)
        shown = self.web_login(browser, user)
        self.assertEqual(self.ask(self.client_for(None), shown).status_code, 400)
        # The key went with the try from another browser.
        self.assertEqual(self.ask(browser, shown).status_code, 400)
        self.assertEqual(self.ask(browser, shown, key="made-up-key").status_code, 400)
        shown = self.web_login(browser, user)
        later = time.time() + 601
        with patch("django.core.cache.backends.locmem.time.time", return_value=later):
            self.assertEqual(self.ask(browser, shown).status_code, 400)
        shown = self.web_login(browser, user)
        self.assertEqual(self.ask(browser, shown).status_code, 200)
        self.assertEqual(self.ask(browser, shown).status_code, 400)
        self.assertEqual(len(self.sites_mail()), 1)

    def test_an_unconfirmed_or_missing_personal_email_reads_where_to_write(self):
        user, _ = self.made("harborunsent", password=PASSWORD)
        self.add(user, "unsent@home.example")
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        app = self.client_for(None, app=True)
        answer = self.app_login(app, user)
        reply = self.app_ask(app, answer["closed_sites_key"]).json()
        self.assertEqual(reply["reason"], "sites_no_personal_email")
        self.assertIn(HELP, reply["message"])
        self.assertEqual(self.sites_mail(), [])
        self.assertIsNone(self.lock_of(user).export_requested_date)

    def test_every_door_carries_the_way_to_ask(self):
        user = self.closed_with_sites("harbordoors", "doors@home.example")
        pages = []
        for door in (self.web_login, self.account_login):
            browser = self.client_for(None)
            pages.append((browser, door(browser, user)))
        browser = self.client_for(None)
        pages.append((browser, self.again(user, browser)))
        left, _ = self.left("harborleftdoor")
        browser = self.client_for(None)
        pages.append((browser, self.again(left, browser)))
        keys = []
        for answer in (
            self.old_app_login(self.client_for(None, app=True), user),
            self.app_login(self.client_for(None, app=True), user),
        ):
            keys.append(answer["closed_sites_key"])
        made, _ = self.made("harborhandoffdoor")
        _, page = self.app_again(made)
        handoff = self.landing_handoff(page["Location"])
        self.assertEqual(self.remove_teammate(self.manager, made)["code"], 1)
        _, status, answer = self.complete(handoff)
        self.assertEqual(status, 403)
        keys.append(answer["closed_sites_key"])
        for browser, page in pages:
            with self.subTest(page=page.request["PATH_INFO"]):
                self.assertTrue(self.key_on(page))
                self.assertEqual(self.ask(browser, page, as_page=False).status_code, 200)
        for key in keys:
            with self.subTest(key=bool(key)):
                self.assertTrue(key)
                self.assertEqual(self.app_ask(self.client_for(None, app=True), key).status_code, 200)

    def test_the_button_asks_from_each_page_that_carries_it(self):
        removed = self.closed_with_sites("harborbuttonsignin", "buttonsignin@home.example")
        door = self.closed_with_sites("harborbuttondoor", "buttondoor@home.example")
        left, _ = self.made("harborbuttonjoin")
        self.confirmed(left, "buttonjoin@home.example")
        self.assertEqual(self.leave(left)["code"], 1)
        for user, address, template, show in (
            (door, "buttondoor@home.example", "team/sso_closed.html", self.web_login),
            (
                removed,
                "buttonsignin@home.example",
                "team/sso_signin.html",
                lambda browser, user: self.again(user, browser),
            ),
            (
                left,
                "buttonjoin@home.example",
                "team/sso_join.html",
                lambda browser, user: self.again(user, browser),
            ),
        ):
            with self.subTest(template):
                mail.outbox = []
                browser = self.client_for(None)
                page = show(browser, user)
                self.assertIn(template, [used.name for used in page.templates])
                answer = self.ask(browser, page)
                self.assertEqual((answer.status_code, self.page_reason(answer)), (200, "sites_sent"))
                self.assertEqual([message.to for message in self.sites_mail()], [[address]])

    def test_only_a_post_from_the_page_asks_and_any_other_leaves_its_key(self):
        user = self.closed_with_sites("harborcrosssites", "crosssites@home.example")
        browser = self.client_for(None)
        page = self.web_login(browser, user)
        data = {"key": self.key_on(page), "page": "1"}
        for headers in (
            {"HTTP_SEC_FETCH_SITE": "cross-site"},
            {"HTTP_ORIGIN": "https://elsewhere.example"},
        ):
            with self.subTest(headers):
                answer = self.committed(lambda: browser.post("/team/sso/closed_sites", data, **headers))
                self.assertEqual((answer.status_code, self.page_reason(answer)), (400, "sites_expired"))
        self.assertIsNone(self.lock_of(user).export_requested_date)
        self.assertEqual(self.sites_mail(), [])
        answer = self.ask(browser, page)
        self.assertEqual((answer.status_code, self.page_reason(answer)), (200, "sites_sent"))

    def test_the_password_door_reads_as_before_for_everyone_else(self):
        user = self.closed_with_sites("harborelse")
        turned_off = self.person("harborturnedoffelse")
        User.objects.filter(pk=turned_off.pk).update(is_active=False)
        anyone = self.person("harboranyoneelse")
        for account, password in ((user, "not-the-password"), (turned_off, PASSWORD), (anyone, "wrong")):
            with self.subTest(account.username):
                browser = self.client_for(None)
                sql, _, _ = test_session_index.Test_SessionListCost.record(
                    self, lambda: self.web_login(browser, account, password=password)
                )
                page = self.web_login(browser, account, password=password)
                self.assertEqual(page.status_code, 200)
                self.assertNotIn("Email me my sites", page.content.decode("utf-8"))
                self.assertFalse([query for query in sql if "team_teamrecoveryemail" in query])
                self.assertIsNone(self.key_on(page))

    def test_the_task_sends_only_to_a_confirmed_address_of_an_account_still_closed(self):
        from apps.team.tasks import ExportClosedAccount

        open_account = self.existed("harboropenexport")
        self.confirmed(open_account, "open@home.example")
        pending, _ = self.made("harborpendingexport")
        self.add(pending, "pendingexport@home.example")
        self.assertEqual(self.remove_teammate(self.manager, pending)["code"], 1)
        mail.outbox = []
        for user in (open_account, pending):
            ExportClosedAccount(user.pk)
        self.assertEqual(self.sites_mail(), [])


@require_settings()
class Test_StaffAndClosedAccounts(RecoveryMixin, TestCase):
    def test_staff_actions_refuse_anyone_else(self):
        user, _ = self.made("harborstaffonly")
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        for path, data in (
            ("/team/staff/closed_sites", {"user_id": user.pk, "email": "typed@home.example"}),
            ("/team/staff/open_closed_account", {"user_id": user.pk}),
        ):
            for client in (self.client_for(self.owner), self.client_for(None)):
                with self.subTest(path):
                    self.assertNotEqual(client.post(path, data).status_code, 200)
        self.assertTrue(self.is_closed(user))
        self.assertEqual(self.sites_mail(), [])

    def test_staff_send_a_closed_accounts_sites_to_the_address_they_type(self):
        user, _ = self.made("harborstaffsend")
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        staff = self.staff()
        mail.outbox = []
        answer = self.post(staff, "staff/closed_sites", user_id=user.pk, email="typed@home.example")
        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual([message.to for message in self.sites_mail()], [["typed@home.example"]])
        for call in self.exports.call_args_list:
            self.assertNotIn("typed@home.example", str(call))
        entry = TeamActivity.objects.get(team=self.team, action="staff_sent_closed_sites")
        self.assertEqual((entry.actor_id, entry.details["user_id"]), (staff.pk, user.pk))
        self.assertNotIn("typed@home.example", str(entry.details))

    def test_staff_open_a_closed_account_without_a_seat(self):
        user, _ = self.made("harborstaffopen", password=PASSWORD)
        own_token = self.token_of(user)
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        staff = self.staff()
        answer = self.post(staff, "staff/open_closed_account", user_id=user.pk)
        self.assertEqual(answer["code"], 1, answer)
        self.assertIsNone(answer["closed_account"])
        self.assertTrue(self.is_open(user))
        self.assertEqual(self.token_of(user), own_token)
        self.assertFalse(TeamMember.objects.filter(user=user, status=TeamMember.STATUS_ACTIVE).exists())
        entry = TeamActivity.objects.get(team=self.team, action="staff_opened_closed_account")
        self.assertEqual((entry.actor_id, entry.details["user_id"]), (staff.pk, user.pk))
        browser = self.client_for(None)
        self.web_login(browser, user)
        self.assertEqual(self.signed_in_as(browser), user.pk)

    def test_staff_see_the_teams_closed_accounts(self):
        user, _ = self.made("harborlisted")
        self.confirmed(user, "listed@home.example")
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        staff = self.staff()
        listed = self.get(staff, "staff", user_id=self.owner.pk)["team"]["closed_accounts"]
        self.assertEqual(
            [(entry["user_id"], entry["personal_email_confirmed"]) for entry in listed], [(user.pk, True)]
        )
        self.assertNotIn("listed@home.example", str(listed))
        self.assertEqual(self.get(staff, "staff", user_id=self.plain_owner.pk)["team"]["closed_accounts"], [])
        closed = self.get(staff, "staff", user_id=user.pk)["closed_account"]
        self.assertEqual((closed["team_id"], closed["personal_email_confirmed"]), (self.team.pk, True))


@require_settings()
class Test_PersonalEmailCost(RecoveryMixin, TestCase):
    def test_an_active_accounts_sign_in_and_signed_in_requests_read_no_personal_email(self):
        plain = self.teammate("tidewatercost", team=self.plain_team)
        browser = self.client_for(None)
        sql, _, _ = test_session_index.Test_SessionListCost.record(
            self, lambda: self.web_login(browser, plain)
        )
        self.assertEqual(self.signed_in_as(browser), plain.pk)
        self.assertFalse([query for query in sql if "team_teamrecoveryemail" in query])
        app = self.client_for(None, app=True)
        sql, _, _ = test_session_index.Test_SessionListCost.record(self, lambda: self.app_login(app, plain))
        self.assertFalse([query for query in sql if "team_teamrecoveryemail" in query])
        for client, path in ((browser, "/reader/feeds"), (app, "/reader/refresh_feeds")):
            with self.subTest(path):
                client.get(path)
                sql, _, _ = test_session_index.Test_SessionListCost.record(self, lambda: client.get(path))
                self.assertFalse([query for query in sql if "team_teamrecoveryemail" in query])
