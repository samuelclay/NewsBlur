import unittest
from unittest.mock import patch

from localization.manage import (
    BudgetExhausted,
    Translator,
    entry,
    gettext_catalog,
    glossary_prompt,
    glossary_violation,
    ios_plural_entries,
    is_valid,
    protected,
    source_entries,
    validate,
)


class Test_Translation(unittest.TestCase):
    def test_changed_placeholders_are_rejected(self):
        for original, translated in [
            ("%1$s stories", "histoires"),
            ("<b>Read</b>", "<i>Lire</i>"),
            ("%(count)d items", "%s éléments"),
        ]:
            with self.assertRaises(ValueError):
                validate(original, translated)

    def test_unicode_and_preserved_placeholders_are_accepted(self):
        validate("%1$d stories", "%1$d ストーリー")
        validate("<b>Read</b>", "<b>Lire</b>")
        validate("Expected 'https://' in URL", "URL에 'https://'이(가) 필요합니다")
        validate("NewsBlur is a reader", "NewsBlurはリーダーです")
        validate("Visit https://newsblur.com", "https://newsblur.comを開く")
        validate(
            "%(label)s must be a public https:// URL.", "%(label)s debe ser una URL pública de https://."
        )
        validate(
            "%(label)s must be a public https:// URL.", "%(label)s muss eine öffentliche https://-URL sein."
        )
        validate(
            "It starts with https://, like https://acme.okta.com.",
            "Deze begint met https://, zoals https://acme.okta.com.",
        )

    def test_unnumbered_format_arguments_cannot_change_order(self):
        with self.assertRaises(ValueError):
            validate("%@ has %ld stories", "%ld articles pour %@")

    @patch.dict("os.environ", {"OPENAI_API_KEY": "local-test-key"})
    @patch("urllib.request.urlopen")
    def test_budget_is_enforced_before_sending_a_request(self, request):
        with self.assertRaises(BudgetExhausted):
            Translator(0).translate("fr", [("title", "Read stories", "button")], [])
        request.assert_not_called()

    def test_an_invented_masking_token_is_rejected(self):
        # A model once returned a third __NB_TOKEN__ for a string with two, and it reached a subject line.
        with self.assertRaises(ValueError):
            validate(
                "Your NewsBlur %(tier_name)s gift is ready to share!",
                "Dein NewsBlur-Geschenk für %(tier_name)s __NB_TOKEN_2__ kann jetzt geteilt werden!",
            )

    def test_markup_must_still_nest_after_reordering(self):
        source = 'You have <a href="%(url)s">email notifications for %(feed_title)s</a>.'
        # Japanese moved the feed title, and its closing tag, ahead of the link it closes.
        with self.assertRaises(ValueError):
            validate(source, '%(feed_title)s</a>に関する<a href="%(url)s">メール通知を設定しています。')
        validate(source, '<a href="%(url)s">%(feed_title)sのメール通知</a>を設定しています。')

    def test_stray_percent_in_a_format_string_is_rejected(self):
        with self.assertRaises(ValueError):
            validate("Only 1.9%% of users", "Yalnızca %1,9%%'u")
        validate("Save 50% off", "Économisez 50 % de")

    def test_arabic_plurals_use_cldr_order(self):
        catalog = gettext_catalog("ar")
        import gettext

        plural = gettext.c2py(catalog.plural_expr)
        self.assertEqual([plural(n) for n in (0, 1, 2, 5, 11, 99, 100, 102)], [0, 1, 2, 3, 4, 4, 5, 5])

    def test_changed_source_invalidates_translation_key(self):
        self.assertNotEqual(entry("ios", "save", "Save")["id"], entry("ios", "save", "Save story")["id"])

    def test_context_distinguishes_different_meanings(self):
        self.assertNotEqual(
            entry("android", "read_verb", "Read")["id"], entry("android", "read_adjective", "Read")["id"]
        )

    def test_date_range_labels_do_not_share_the_email_recipient_message(self):
        # archive_view.js's date range "To" must not reuse reader_send_email.js's recipient "To",
        # or one translation ("end date" or "recipient") is wrong in the other dialog.
        contexts = {
            item.get("msgctxt")
            for item in source_entries()
            if item["platform"] == "web" and item["source"] == "To"
        }
        self.assertIn("date range", contexts)
        self.assertIn(None, contexts)

    def test_lazy_form_errors_are_in_the_translation_inventory(self):
        messages = [item["source"] for item in source_entries() if item["platform"] == "web"]
        self.assertIn("Your old password is incorrect.", messages)

    def test_arabic_plural_resources_cover_all_categories(self):
        entries = source_entries("ar")
        contexts = {item["context"] for item in entries if item["platform"] == "android"}
        for quantity in ("zero", "one", "two", "few", "many", "other"):
            self.assertIn("discover_subscribers:" + quantity, contexts)

    def test_ios_plural_entries_preserve_counts_and_all_arabic_forms(self):
        entries = list(ios_plural_entries("ar"))
        subscribers = [item for item in entries if item["key"] == "%@ subscribers"]
        self.assertEqual(
            {item["quantity"] for item in subscribers}, {"zero", "one", "two", "few", "many", "other"}
        )
        self.assertTrue(all(protected(item["source"])["%@"] == 1 for item in subscribers))
        singular = next(item for item in subscribers if item["quantity"] == "one")
        self.assertEqual(singular["source"], "%@ subscriber")

    def test_ios_context_keeps_each_use_of_a_word_separate(self):
        # "Medium" is a grid height, a text size and a theme; each needs its own translation.
        contexts = {item["context"] for item in source_entries() if item["platform"] == "ios"}
        for key in ("Medium [grid height]", "Medium [text size]", "Medium [theme]", "Short [preview length]"):
            self.assertIn(key, contexts)

    @patch("localization.manage.load_glossary")
    def test_glossary_steers_new_translations_and_rejects_avoided_forms(self, glossary):
        import re

        term = {"concept": "sign up", "en": r"\bsigned up\b", "use": "registriert", "avoid": ["angemeldet"]}
        glossary.return_value = ("Informal du.", [(re.compile(term["en"], re.I), term)])
        prompt = glossary_prompt("de", ["You signed up for NewsBlur"])
        self.assertIn('sign up: use "registriert"', prompt)
        self.assertEqual(glossary_prompt("de", ["Save story"]), "Register: Informal du.\n")
        self.assertTrue(glossary_violation("de", "You signed up for NewsBlur", "Du hast dich angemeldet"))
        self.assertIsNone(glossary_violation("de", "You logged in", "Du hast dich angemeldet"))
        rule = {"concept": "typography", "en": None, "use": None, "avoid": ["  "], "note": "single spaces"}
        glossary.return_value = ("", [(re.compile(term["en"], re.I), term), (None, rule)])
        self.assertIn("typography", glossary_prompt("de", ["Save story"]))
        self.assertTrue(glossary_violation("de", "Save story", "Story  speichern"))
        memory = {"k": "Du hast dich bei NewsBlur angemeldet"}
        self.assertFalse(is_valid("You signed up for NewsBlur", memory, "k", "de"))
        self.assertTrue(is_valid("You signed up for NewsBlur", memory, "k"))

    @patch("localization.manage.load_glossary")
    def test_glossary_ignores_placeholders_markup_and_urls(self, glossary):
        import re

        # Identifiers a translation must copy verbatim can contain a word the glossary avoids.
        term = {
            "concept": "classifier",
            "en": r"\bclassifier\b",
            "use": "pengklasifikasi",
            "avoid": ["classifier"],
        }
        spaces = {"concept": "typography", "en": None, "use": None, "avoid": ["  "]}
        glossary.return_value = ("", [(re.compile(term["en"], re.I), term), (None, spaces)])
        source = (
            'A classifier match (%(classifier_match_desc)s) on <a href="https://x.com/classifier">%(t)s</a>'
        )
        good = 'Kecocokan pengklasifikasi (%(classifier_match_desc)s) di <a href="https://x.com/classifier">%(t)s</a>'
        self.assertIsNone(glossary_violation("id", source, good))
        self.assertTrue(glossary_violation("id", source, good.replace("pengklasifikasi", "classifier")))
        self.assertIsNone(
            glossary_violation("id", "A classifier: %(a)s %(b)s", "Pengklasifikasi: %(a)s %(b)s")
        )
        # Email domain literals like @newsletters.newsblur.com must stay verbatim and not trigger glossary avoids.
        newsletter_term = {
            "concept": "newsletter",
            "en": r"\bnewsletters?\b",
            "use": "boletín",
            "avoid": ["newsletter"],
        }
        glossary.return_value = ("", [(re.compile(newsletter_term["en"], re.I), newsletter_term)])
        self.assertIsNone(
            glossary_violation(
                "es",
                "Unique email address (@newsletters.newsblur.com)",
                "Dirección de correo única (@newsletters.newsblur.com)",
            )
        )

    def test_android_xml_quotes_are_unescaped_and_leaked_possessives_are_rejected(self):
        android_sources = {
            item["context"]: item["source"] for item in source_entries() if item["platform"] == "android"
        }
        self.assertTrue(
            all(r"\'" not in src and r"\"" not in src for src in android_sources.values()),
            "Android source_entries must unescape \\' and \\\" before translating",
        )
        # Stray escaped apostrophes and leaked English 's possessives must fail validation.
        for code, source, bad in [
            ("es", "in the device's settings.", r"en la configuración del dispositivo\'s."),
            ("es", "in the device's settings.", "en la configuración del dispositivo's."),
            ("de", "this team's sites", "die Websites dieses Teams's"),
            ("zh-Hans", "NewsBlur's defaults", "这是 NewsBlur' 的默认设置。"),
            ("ja", "%2$s's choice", "%2$s'の設定"),
            ("ko", "this team's sites", "이 팀'의 사이트"),
            ("ar", "your team's plan", "خطة فريقك'"),
            ("he", "your team's plan", r"התוכנית של הצוות\'"),
            ("nl", "app's settings", r"instellingen van de app\'s"),
        ]:
            with self.assertRaises(ValueError, msg=f"Should reject {code}: {bad!r}"):
                validate(source, bad, code=code)

        # Legitimate apostrophes in Hebrew (geresh), Dutch, Turkish, German contractions, and Polish declensions stay valid.
        for code, source, good in [
            ("he", "Team chat", "צ'אט צוותי"),
            ("nl", "Put commas between pages", "Zet komma's tussen pagina's"),
            ("tr", "NewsBlur's defaults", "NewsBlur'un varsayılanları"),
            ("de", "Let's Get Started", "Los geht’s"),
            ("pl", "iPhone app", "Aplikacja na iPhone'a"),
            ("fr", "your team's sites", "les sites de votre équipe"),
        ]:
            validate(source, good, code=code)
