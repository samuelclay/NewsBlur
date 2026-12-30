import httpx
import openai
import sentry_sdk
from django.test import SimpleTestCase
from google.genai import errors as genai_errors

from apps.ask_ai.credits import fallback_answer, report_out_of_credits

XAI_OUT_OF_CREDITS = (
    "Your team eae94d47 has either used all available credits or reached its monthly spending limit. "
    "To continue making API requests, please purchase more credits or raise your spending limit."
)


def openai_library_error(url, status_code, body):
    """The error OpenAI's library raises for this response, which xAI is called through too."""
    client = openai.OpenAI(api_key="test")
    response = httpx.Response(status_code, request=httpx.Request("POST", url), json=body)
    return client._make_status_error_from_response(response)


def gemini_error(status_code, message, status="RESOURCE_EXHAUSTED"):
    return genai_errors.ClientError(
        status_code, {"error": {"code": status_code, "message": message, "status": status}}
    )


class Test_OutOfCredits(SimpleTestCase):
    """What reaches Sentry when an AI vendor refuses the account (apps/ask_ai/credits.py). Read
    off a real Sentry client, whose OpenAI integration also reports errors by itself."""

    def setUp(self):
        self.events = []
        client = sentry_sdk.Client(dsn="https://key@sentry.example.com/1", transport=self.events.append)
        iso = sentry_sdk.isolation_scope()
        scope = iso.__enter__()
        scope.set_client(client)
        self.addCleanup(iso.__exit__, None, None, None)
        self.xai = openai_library_error(
            "https://api.x.ai/v1/chat/completions",
            403,
            {"code": "permission-denied", "error": XAI_OUT_OF_CREDITS},
        )
        self.gemini = gemini_error(402, "Your prepayment credits are depleted.")

    def test_a_refusal_the_default_model_covers_for_is_a_warning(self):
        for vendor, refusal, billing_page in (
            ("xAI", self.xai, "https://console.x.ai"),
            ("Gemini", self.gemini, "https://ai.studio/projects"),
        ):
            with self.subTest(vendor=vendor):
                self.events.clear()
                with fallback_answer(refusal, "Daily briefing", "openai"):
                    pass
                (event,) = self.events
                self.assertEqual(event["level"], "warning")
                self.assertIn(vendor, event["message"])
                self.assertIn(billing_page, event["message"])

    def test_a_refusal_nothing_covers_for_is_an_error(self):
        with self.assertRaises(ValueError):
            with fallback_answer(self.gemini, "Ask AI", "openai"):
                raise ValueError("the default model is down too")

        (event,) = self.events
        self.assertEqual(event["level"], "error")
        self.assertIn("Gemini", event["message"])

    def test_each_vendor_and_level_is_its_own_issue_however_many_readers_hit_it(self):
        for refusal in (self.xai, self.gemini):
            for feature in ("Ask AI", "Daily briefing"):
                report_out_of_credits(refusal, feature)
                report_out_of_credits(refusal, feature, answered_by="openai")

        self.assertEqual(len(self.events), 8)
        self.assertEqual(len({tuple(event["fingerprint"]) for event in self.events}), 4)

    def test_other_refusals_do_not_ask_for_money(self):
        bad_key = openai_library_error(
            "https://api.x.ai/v1/chat/completions", 403, {"error": "API key is not allowed to use this model"}
        )
        rate_limit = gemini_error(429, "Resource has been exhausted (e.g. check quota).")

        for refusal in (bad_key, rate_limit):
            self.assertFalse(report_out_of_credits(refusal, "Ask AI"))
        self.assertEqual(self.events, [])

    def test_sentrys_own_copy_is_dropped_only_where_the_refusal_is_reported_here(self):
        sentry_sdk.capture_exception(self.xai)
        self.assertEqual(self.events, [])

        # Search calls OpenAI without reporting here, and a bad request is a bug to hear about.
        no_quota = openai_library_error(
            "https://api.openai.com/v1/embeddings", 429, {"error": {"code": "insufficient_quota"}}
        )
        bad_request = openai_library_error(
            "https://api.x.ai/v1/chat/completions", 400, {"error": "Unknown model"}
        )
        for error in (no_quota, bad_request):
            sentry_sdk.capture_exception(error)
        self.assertEqual(len(self.events), 2)
