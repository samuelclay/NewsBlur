"""The way into a team's single sign-on from NewsBlur's login and signup forms (templates/accounts/social_buttons.html,
utils/templatetags/social_auth_tags.py), the work email /sso hands back to the password form when no team signs in at
its domain (apps/team/sso_find.py login_address), and the page of single sign-on pages for local development
(apps/team/sso_preview.py). The script on the login form that takes the handed back address is run by
node/tests/login_email_from_sso.test.js.

Ways this can fail, listed before the code:
- outside local development, the page of pages or one of its states answers anything but what /reader/dev/autologin
  answers there, whatever the method;
- a state reads or writes the database, the cache or a session, sets a cookie, signs someone in, sends mail, or shows
  this browser's own form token;
- a state shows a reason word, "None", an empty heading or an unfilled %(name)s;
- a state's context drifts from its real view's, so the page of pages shows a screen the site no longer shows;
- a template under templates/team/, or a sentence the sign in pages show, has no state;
- ?lang= is ignored, or the list drops it from its links;
- the SAML post state posts anywhere, or the real page stops posting to the provider by itself;
- the login or signup forms lose Apple, Google, the "or" divider, the password form or "Forgot password?", with Apple
  and Google set up or not; the single sign-on link goes missing, or shows twice on a page that already leads there;
- the link drops next, or carries a next that leads off this site;
- the address handed back from /sso is shown unescaped, is sent to this site in an address, is kept, or reaches a log
  line; or something that isn't an email is handed back."""

import html
import logging
import re
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.test.utils import ContextList
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext

from apps.profile.session_index import end_sessions, list_key, session_server
from apps.team import (
    sso_accounts,
    sso_connection,
    sso_find,
    sso_preview,
    sso_recovery,
    sso_saml,
    sso_signin,
)
from apps.team.grants import own_plan_message
from apps.team.models import Team, TeamIdentity
from apps.team.sso_policy import ENDED_MESSAGE, NOT_ENTERPRISE_MESSAGE
from apps.team.test_team_sso_accounts import AccountsMixin
from apps.team.test_team_sso_oidc import ISSUER, SUBJECT, sso_settings
from apps.team.test_team_sso_people import PASSWORD as PROVEN_PASSWORD
from apps.team.test_team_sso_require import PASSWORD, require_settings
from apps.team.test_team_sso_saml import IDP_SSO_URL, SSOSamlMixin
from apps.team.views import FAILURE_MESSAGES

# apps/team/test_team_sso_preview.py: the block of ids these tests give accounts, teams, connections, domains,
# identities and locks, which nobody else's tests use.
PREVIEW_TEST_IDS = (
    ("auth_user", 975000),
    ("team_team", 975000),
    ("team_teamssoconnection", 975000),
    ("team_teamdomain", 975000),
    ("team_teamidentity", 975000),
    ("team_teamaccountlock", 975000),
)
FIRST_ID = 975000
LAST_ID = 975499
LOCAL_DEVELOPMENT = dict(DEBUG=True, NEWSBLUR_URL="https://localhost")
PROVIDERS_ON = dict(
    SOCIAL_WEB_ENABLED=True,
    SOCIAL_GOOGLE_CLIENT_ID="google-client",
    SOCIAL_GOOGLE_CLIENT_SECRET="stand-in",
    SOCIAL_APPLE_WEB_CLIENT_ID="com.newsblur.web",
    SOCIAL_APPLE_TEAM_ID="team",
    SOCIAL_APPLE_KEY_ID="key",
    SOCIAL_APPLE_PRIVATE_KEY_PATH="/not-a-real-key",
)
PROVIDERS_OFF = dict(SOCIAL_WEB_ENABLED=False)
TEAM_TEMPLATES = Path(__file__).resolve().parents[2] / "templates" / "team"
SSO_LINK = re.compile(r'<a href="([^"]*)" class="NB-social-signin-button NB-social-signin-sso">')
LOGIN_LINK = re.compile(r'<a class="NB-static-card-altlink NB-sso-find-login" href="([^"]*)">')
FORM_TOKEN = re.compile(r'name="csrfmiddlewaretoken" value="([^"]*)"')


def state_address(name):
    return reverse("sso-dev-page", kwargs={"name": name})


def page_reason(response):
    found = re.search(r'data-reason="([^"]*)"', response.content.decode("utf-8"))
    return found.group(1) if found else None


def visible_text(response):
    """What a page shows: its markup without scripts, styles, comments and tags, entities read."""
    body = re.sub(
        r"(?s)<script.*?</script>|<style.*?</style>|<!--.*?-->", " ", response.content.decode("utf-8")
    )
    return html.unescape(re.sub(r"<[^>]+>", " ", body))


def shown_text(response):
    return html.unescape(response.content.decode("utf-8"))


def context_names(response, template):
    """The names template was given when the response rendered it, the context processors' included. Only that
    template's: what anything else rendered during the request was given (a debugging middleware's own template, or an
    include rendered inside a block) is no part of the page's context."""
    contexts = response.context if isinstance(response.context, ContextList) else [response.context]
    for used, context in zip(response.templates, contexts):
        if used.name == template:
            return set(context.flatten())
    raise AssertionError("%s not rendered: %s" % (template, templates_of(response)))


def templates_of(response):
    return [used.name for used in response.templates]


class LogLines(logging.Handler):
    """Every line logged while it is attached, at any level."""

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class Test_SSOPagesOnlyInLocalDevelopment(TestCase):
    def test_anywhere_else_every_address_answers_as_dev_autologin_does(self):
        addresses = [reverse("sso-dev-pages")]
        addresses += [state_address(state.name) for state in sso_preview.STATES]
        addresses.append(state_address("no-such-state"))
        for debug, url in (
            (False, "https://localhost"),
            (True, "https://www.newsblur.com"),
            (False, "https://www.newsblur.com"),
        ):
            with self.subTest(debug=debug, url=url), override_settings(DEBUG=debug, NEWSBLUR_URL=url):
                expected = self.client.get("/reader/dev/autologin/")
                self.assertEqual(expected.status_code, 403)
                for address in addresses:
                    for method in (self.client.get, self.client.post):
                        answer = method(address + "?lang=fr")
                        self.assertEqual(
                            (answer.status_code, answer["Content-Type"], answer.content),
                            (expected.status_code, expected["Content-Type"], expected.content),
                            address,
                        )


@sso_settings(**LOCAL_DEVELOPMENT)
class Test_SSOPages(TestCase):
    def show(self, name, **query):
        return self.client.get(state_address(name), query)

    def every_state(self):
        return {state.name: self.show(state.name) for state in sso_preview.STATES}

    def test_every_state_reads_and_writes_nothing_and_signs_nobody_in(self):
        # apps/team/test_team_sso_preview.py: the site's own first request reads what it keeps for the rest
        # (django.contrib.sites), so the count starts after one.
        self.client.get(reverse("sso-dev-pages"))
        self.show("find")
        cache.clear()
        for state in sso_preview.STATES:
            with self.subTest(state=state.name):
                with self.assertNumQueries(0):
                    page = self.show(state.name)
                self.assertEqual(page.status_code, 200)
                self.assertIn(state.template, templates_of(page))
                self.assertEqual(list(page.cookies), [])
                self.assertNotIn(settings.SESSION_COOKIE_NAME, self.client.cookies)
                self.assertEqual(len(cache._cache), 0)
                self.assertEqual(mail.outbox, [])
                for token in FORM_TOKEN.findall(page.content.decode("utf-8")):
                    self.assertEqual(token, sso_preview.FORM_WORD)

    def test_every_state_shows_finished_sentences_and_no_reason_word(self):
        reason_words = {
            word
            for table in (
                sso_signin.SIGN_IN_MESSAGES,
                sso_signin.PAGE_MESSAGES,
                sso_connection.TEST_MESSAGES,
                sso_connection.TEST_EMAIL_NOTES,
                sso_recovery.MESSAGES,
                sso_find.FIND_MESSAGES,
                FAILURE_MESSAGES,
            )
            for word in table
            if "_" in word
        }
        for name, page in self.every_state().items():
            with self.subTest(state=name):
                text = visible_text(page)
                title = re.search(
                    r'(?s)<h1 class="NB-static-card-title">(.*?)</h1>', page.content.decode("utf-8")
                )
                self.assertTrue(title and title.group(1).strip(), name)
                self.assertNotIn("%(", text)
                self.assertNotIn("%s", text)
                self.assertIsNone(re.search(r"\bNone\b", text))
                for word in reason_words:
                    self.assertNotIn(word, text)

    def test_every_page_and_every_sentence_of_single_sign_on_has_a_state(self):
        pages = self.every_state()
        used = {name for page in pages.values() for name in templates_of(page)}
        for template in sorted(TEAM_TEMPLATES.glob("*.html")):
            self.assertIn("team/%s" % template.name, used)
        shown = "\n".join(shown_text(page) for page in pages.values())
        harbor = sso_preview._team()
        expected = [sso_preview._sign_in_sentence(reason) for reason in sso_signin.SIGN_IN_MESSAGES]
        expected += [
            sso_preview._sign_in_sentence(reason, signed_in=True) for reason in sso_signin.SIGNED_IN_MESSAGES
        ]
        expected += [str(message) for message in sso_signin.PAGE_MESSAGES.values()]
        expected += [str(FAILURE_MESSAGES["not_found"]), str(NOT_ENTERPRISE_MESSAGE), str(ENDED_MESSAGE)]
        expected += [str(message) for message in sso_connection.TEST_MESSAGES.values()]
        expected += [str(message) for message in sso_connection.SAML_TEST_MESSAGES.values()]
        expected += [str(message) for message in sso_connection.TEST_EMAIL_NOTES.values()]
        expected += [
            sso_accounts.closed_message(sso_preview._closed_lock(harbor)),
            sso_accounts.closed_message(sso_preview._closed_lock(None)),
            sso_accounts.LEAVING_CLOSES_MESSAGE % {"team": harbor.name},
        ]
        expected += [
            sso_recovery.message(reason)
            for reason in (
                sso_recovery.SITES_SENT,
                sso_recovery.SITES_SENT_TODAY,
                sso_recovery.SITES_NO_PERSONAL_EMAIL,
                sso_recovery.SITES_EXPIRED,
                sso_recovery.SITES_TRY_LATER,
            )
        ]
        expected += [
            str(sso_recovery.WAITING_MESSAGE) % {"email": sso_preview.PERSONAL_EMAIL},
            str(sso_recovery.CONFIRMED_MESSAGE) % {"email": sso_preview.PERSONAL_EMAIL},
            str(sso_recovery.LINK_TAKEN_MESSAGE),
            str(sso_recovery.LINK_DEAD_MESSAGE),
        ]
        expected += [sso_find.find_message(reason, sso_preview.DOMAIN) for reason in sso_find.FIND_MESSAGES]
        expected += [
            own_plan_message(subscription, paid_through)
            for subscription, paid_through in (
                ("stripe", sso_preview.PAID_THROUGH),
                ("stripe", None),
                ("app_store", None),
                ("play", None),
            )
        ]
        for sentence in expected:
            self.assertIn(sentence, shown)

    def test_the_list_names_every_state_and_carries_the_language_it_was_given(self):
        for query, carried in (({}, {}), ({"lang": "fr"}, {"lang": ["fr"]}), ({"lang": "xx"}, {})):
            with self.subTest(query=query):
                listed = self.client.get(reverse("sso-dev-pages"), query)
                self.assertEqual(listed.status_code, 200)
                links = [
                    urlsplit(html.unescape(link))
                    for link in re.findall(r'href="(/sso/dev/pages/[^"]+)"', listed.content.decode("utf-8"))
                ]
                self.assertEqual(
                    [link.path.rsplit("/", 1)[1] for link in links],
                    [state.name for state in sso_preview.STATES],
                )
                for link in links:
                    self.assertEqual(parse_qs(link.query), carried)

    def test_lang_shows_a_state_in_that_language(self):
        with translation.override("fr"):
            french_way_back = gettext("Back to NewsBlur")
            french_sentence = sso_accounts.closed_message(sso_preview._closed_lock(sso_preview._team()))
        self.assertNotEqual(french_way_back, "Back to NewsBlur")
        french = shown_text(self.show("closed", lang="fr"))
        self.assertIn(french_way_back, french)
        self.assertIn(french_sentence, french)
        self.assertIn('dir="rtl"', self.show("closed", lang="ar").content.decode("utf-8"))
        self.assertIn("Back to NewsBlur", shown_text(self.show("closed", lang="xx")))

    def test_the_saml_post_state_posts_nowhere(self):
        content = self.show("saml-post").content.decode("utf-8")
        form = re.search(r'(?s)<form[^>]*class="NB-sso-saml-post-form[^"]*">.*?</form>', content).group(0)
        self.assertNotIn("action=", form)
        self.assertNotIn("method=", form)
        self.assertNotIn('type="submit"', form)
        self.assertNotIn('document.querySelector(".NB-sso-saml-post-form").submit()', content)

    def test_a_state_nobody_made_is_not_found(self):
        self.assertEqual(self.show("no-such-state").status_code, 404)


@sso_settings()
class Test_TheAddressHandedBackFromSSO(TestCase):
    def find(self, email, **headers):
        return self.client.post("/sso/find", {"email": email}, **headers)

    def test_no_team_hands_the_address_typed_to_the_password_form_after_the_hash(self):
        # apps/team/test_team_sso_preview.py: markup, and what an address would read differently unless quoted (an
        # escape, the mark between query values, a second hash).
        typed = 'o"<b>zq7reader+x%41&#@Nowhere.Example'
        logged = LogLines()
        # apps/team/test_team_sso_preview.py: the test settings configure no logging, so both loggers are turned up to
        # their most talkative, as newsblur_web/settings.py LOGGING has the site's own.
        for logger in (logging.getLogger(), logging.getLogger("newsblur")):
            self.addCleanup(logger.setLevel, logger.level)
            self.addCleanup(logger.removeHandler, logged)
            logger.addHandler(logged)
            logger.setLevel(logging.DEBUG)
        cache.clear()
        page = self.find("  %s  " % typed)
        self.assertEqual(page.status_code, 200)
        content = page.content.decode("utf-8")
        address = urlsplit(html.unescape(LOGIN_LINK.search(content).group(1)))
        self.assertEqual((address.path, address.query), (reverse("login"), ""))
        self.assertTrue(address.fragment.startswith("email="), address.fragment)
        self.assertEqual(unquote(address.fragment[len("email=") :]), typed)
        # apps/team/test_team_sso_preview.py: shown nowhere as markup, and kept nowhere: no session, and nothing in
        # the cache but the rate limit's count by client address.
        self.assertNotIn("<b>", content)
        self.assertEqual(content.count("zq7reader"), 1)
        self.assertNotIn(settings.SESSION_COOKIE_NAME, self.client.cookies)
        for key, value in cache._cache.items():
            self.assertNotIn("zq7reader", key)
            self.assertNotIn(b"zq7reader", value)
        self.assertFalse([line for line in logged.lines if "zq7reader" in line], logged.lines)

    def test_the_way_back_keeps_next_and_hands_back_nothing_that_isnt_an_email(self):
        page = self.client.post("/sso/find", {"email": "reader@nowhere.example", "next": "/folder/news"})
        address = urlsplit(html.unescape(LOGIN_LINK.search(page.content.decode("utf-8")).group(1)))
        self.assertEqual(parse_qs(address.query), {"next": ["/folder/news"]})
        self.assertEqual(unquote(address.fragment), "email=reader@nowhere.example")
        for typed in ("zq7reader", "zq7reader@", "zq7 reader@nowhere.example"):
            page = self.find(typed)
            self.assertEqual(page_reason(page), sso_find.BAD_EMAIL)
            self.assertEqual(LOGIN_LINK.search(page.content.decode("utf-8")).group(1), reverse("login"))
            self.assertNotIn("zq7", page.content.decode("utf-8"))


@sso_settings()
class Test_SingleSignOnFromTheLoginForms(TestCase):
    def page(self, address, **query):
        answer = self.client.get(address, query)
        self.assertEqual(answer.status_code, 200)
        return answer.content.decode("utf-8")

    def test_every_form_keeps_what_it_had_and_adds_the_link_with_apple_and_google_or_without(self):
        forms = {
            reverse("login"): (
                ['action="%s"' % reverse("login"), 'name="username"', 'name="password"'],
                1,
            ),
            reverse("signup"): (
                [
                    'action="%s"' % reverse("signup"),
                    'name="signup-username"',
                    'name="signup-password"',
                    'name="signup-email"',
                ],
                1,
            ),
            reverse("index"): (
                [
                    'action="%s"' % reverse("welcome-login"),
                    'name="login-username"',
                    'name="login-password"',
                    'action="%s"' % reverse("welcome-signup"),
                    'name="signup-username"',
                    '<a href="%s" class="NB-welcome-forgot">Forgot password?</a>'
                    % reverse("profile-forgot-password"),
                ],
                2,
            ),
        }
        for providers in (PROVIDERS_ON, PROVIDERS_OFF):
            for address, (kept, panels) in forms.items():
                with self.subTest(address=address, apple_and_google=providers["SOCIAL_WEB_ENABLED"]):
                    with override_settings(**providers):
                        content = self.page(address)
                    for piece in kept:
                        self.assertIn(piece, content)
                    on = providers["SOCIAL_WEB_ENABLED"]
                    self.assertEqual(content.count('value="apple"'), panels if on else 0)
                    self.assertEqual(content.count('value="google"'), panels if on else 0)
                    self.assertEqual(SSO_LINK.findall(content), [reverse("sso")] * panels)
                    self.assertEqual(content.count('class="NB-social-signin-divider"'), panels)
                    # Each panel reads its ways in, then "or", then its password form.
                    first_form = content.index(kept[0])
                    self.assertLess(
                        SSO_LINK.search(content).start(), content.index("NB-social-signin-divider")
                    )
                    self.assertLess(content.index("NB-social-signin-divider"), first_form)

    def test_the_link_carries_next_only_when_it_is_a_page_of_this_site(self):
        for address in (reverse("login"), reverse("signup")):
            for next_value, carried in (
                ("/folder/news?x=1", "/sso?next=%2Ffolder%2Fnews%3Fx%3D1"),
                ("https://evil.example/", "/sso"),
                ("//evil.example/", "/sso"),
                ("javascript:alert(1)", "/sso"),
                ("", "/sso"),
            ):
                with self.subTest(address=address, next=next_value):
                    link = html.unescape(SSO_LINK.search(self.page(address, next=next_value)).group(1))
                    self.assertEqual(link, carried)
        # /sso keeps the next the link carried for the sign in it finds.
        asked = html.unescape(self.page("/sso", next="/folder/news?x=1"))
        self.assertIn('name="next" value="/folder/news?x=1"', asked)


@override_settings(**LOCAL_DEVELOPMENT)
@require_settings()
class Test_SSOPagesMatchTheRealPages(AccountsMixin, TestCase):
    """Each template's state, against its real view in its simplest real state, both in local development."""

    test_ids = PREVIEW_TEST_IDS

    def end_block_sessions(self):
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def assert_same_names(self, real, template, *names):
        self.assertIn(template, templates_of(real))
        for name in names:
            with self.subTest(state=name):
                shown = self.client_for(None).get(state_address(name))
                self.assertIn(template, templates_of(shown))
                self.assertEqual(context_names(shown, template), context_names(real, template))

    def test_the_work_email_page(self):
        self.assert_same_names(
            self.client_for(None).get("/sso"), "team/sso_find.html", "find", "find-no-team"
        )

    def test_a_refused_sign_in(self):
        real = self.client_for(None).get("/sso/start/aaaaaaaaaaaaaaaa", {"purpose": "signin"})
        self.assertEqual(self.page_reason(real), "connection_not_found")
        self.assert_same_names(
            real, "team/sso_signin.html", "refused-connection-not-found", "refused-closed", "refused-app"
        )

    def test_a_sign_in_that_gave_no_seat(self):
        made = self.holder("previewfull", email="full@harbor.example")
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="subject-full", user=made, made_account=True
        )
        Team.objects.filter(pk=self.team.pk).update(seat_limit=3)
        real = self.sign_in_through(self.client_for(None), sub="subject-full", email=made.email)
        self.assertEqual(self.page_reason(real), "seat_limit")
        self.assert_same_names(
            real, "team/sso_signin.html", "notice-seat-limit", "notice-already-on-team", "notice-app"
        )

    def test_the_proof_and_the_join_step(self):
        self.holder()
        browser = self.client_for(None)
        proof = self.sign_in_through(browser)
        self.assert_same_names(proof, "team/sso_prove.html", "prove", "prove-choose", "prove-app")
        joining = self.prove(browser, proof, PROVEN_PASSWORD)
        self.assert_same_names(joining, "team/sso_join.html", "join", "join-closed", "join-app")

    def test_the_offer_to_link_the_account_signed_in(self):
        contractor = self.person("previewcontractor", email="kim@contractor.example")
        real = self.sign_in_through(self.client_for(contractor), email=contractor.email)
        self.assert_same_names(real, "team/sso_link_session.html", "link-session", "link-session-app")

    def test_the_question_before_switching_accounts(self):
        holder = self.holder()
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject=SUBJECT, user=holder, email=holder.email
        )
        real = self.sign_in_through(self.client_for(self.person("previewsignedin")))
        self.assert_same_names(real, "team/sso_switch.html", "switch")

    def test_the_owners_test_that_worked(self):
        real = self.try_sign_in()
        self.assertEqual(self.page_reason(real), "")
        self.assert_same_names(real, "team/sso_result.html", "test-worked", "test-worked-no-email")

    def test_the_closed_account_page(self):
        # An account Harbor's single sign-on made, closed when a manager removes its seat
        # (apps/team/sso_accounts.py), then proved at the password form.
        user, _ = self.made("previewclosed", password=PASSWORD)
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        self.assertTrue(self.is_closed(user))
        real = self.web_login(self.client_for(None), user)
        self.assert_same_names(real, "team/sso_closed.html", "closed", "closed-ended-team")

    def test_the_personal_email_page(self):
        real = self.client_for(None).get("/team/sso/personal_email/confirm/%s" % sso_preview.CONFIRM_WORD)
        self.assertEqual(self.page_reason(real), "dead")
        self.assert_same_names(
            real, "team/sso_personal_email.html", "personal-email-dead", "personal-email-waiting"
        )

    def test_a_refused_apple_or_google_sign_in_leads_to_single_sign_on_once(self):
        self.require()
        page = self.web_provider(self.client_for(None), self.social_identity(self.member, "google"))
        content = page.content.decode("utf-8")
        self.assertIn("accounts/social_continue.html", templates_of(page))
        self.assertEqual(content.count('href="%s"' % reverse("sso")), 1)
        self.assertNotIn("NB-social-signin-sso", content)


@override_settings(**LOCAL_DEVELOPMENT)
@sso_settings(AUTO_ENABLE_NEW_USERS=True, AUTO_PREMIUM_NEW_USERS=False)
class Test_SSOPagesMatchTheSamlPostPage(SSOSamlMixin, TestCase):
    test_ids = PREVIEW_TEST_IDS

    def end_block_sessions(self):
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def test_the_real_page_posts_to_the_provider_by_itself_and_its_state_names_the_same(self):
        answer = self.save_saml(metadata_xml=self.metadata(services=[(sso_saml.BINDING_POST, IDP_SSO_URL)]))
        self.assertEqual(answer["code"], 1)
        real = self.start()
        content = real.content.decode("utf-8")
        self.assertIn('<form method="post" action="%s" class="NB-sso-saml-post-form">' % IDP_SSO_URL, content)
        self.assertIn('<button type="submit" class="NB-static-card-submit">', content)
        self.assertIn('document.querySelector(".NB-sso-saml-post-form").submit();', content)
        shown = self.client_for(None).get(state_address("saml-post"))
        self.assertIn("team/sso_saml_post.html", templates_of(shown))
        template = "team/sso_saml_post.html"
        self.assertEqual(context_names(shown, template) - {"preview"}, context_names(real, template))
