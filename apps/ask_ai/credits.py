"""Tells Sentry when an AI vendor's account needs money (apps/ask_ai/credits.py).

A vendor that runs out of credits, or hits the spending limit set on the account, refuses every
request until someone tops it up. Briefings and Ask AI answer from the default model instead, so
readers rarely notice, and neither did we: Gemini was out for a month in late 2026. Each refusal
is reported here under one Sentry issue per vendor, a warning while the default model is covering
for it and an error once a reader got nothing.
"""

from contextlib import contextmanager

import anthropic
import openai
from google.genai import errors as genai_errors
from sentry_sdk import capture_message
from sentry_sdk.scope import add_global_event_processor

# Vendor slug to its name and the page where its account is topped up.
BILLING_PAGES = {
    "xai": ("xAI", "https://console.x.ai"),
    "google": ("Gemini", "https://ai.studio/projects"),
    "openai": ("OpenAI", "https://platform.openai.com/settings/organization/billing"),
    "anthropic": ("Anthropic", "https://console.anthropic.com/settings/billing"),
}
OPENAI_LIBRARY_HOSTS = {"api.x.ai": "xai", "api.openai.com": "openai"}

# What the vendors say when the money has run out, on statuses they also use for other refusals:
# xAI's 403 is a bad key too, and a 429 is usually a rate limit that passes by itself.
OUT_OF_CREDITS_PHRASES = (
    "used all available credits",
    "monthly spending limit",
    "spending cap",
    "credits are depleted",
    "credit balance is too low",
    "insufficient_quota",
)


def refusing_vendor(error):
    """The slug of the vendor that raised this error. xAI and self-hosted models are called with
    OpenAI's library, so their errors are told apart by the host. apps/ask_ai/credits.py"""
    if isinstance(error, genai_errors.APIError):
        return "google"
    if isinstance(error, anthropic.APIError):
        return "anthropic"
    if isinstance(error, openai.APIError):
        host = error.request.url.host
        return OPENAI_LIBRARY_HOSTS.get(host, host)
    return None


def is_out_of_credits(error):
    """Did the vendor refuse because the account has no credits left or hit its spending limit?
    apps/ask_ai/credits.py"""
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        # credits.py: google-genai reports the HTTP status as `code` instead
        status_code = getattr(error, "code", None)
    if status_code == 402:
        return True
    if status_code not in (400, 403, 429):
        return False
    said = ("%s %s" % (error, getattr(error, "body", ""))).lower()
    return any(phrase in said for phrase in OUT_OF_CREDITS_PHRASES)


def report_out_of_credits(error, feature, answered_by=None):
    """Report a vendor that needs topping up, and say whether it was one. answered_by names the
    model that answered instead; without it the reader got nothing and the report is an error.
    The two are separate Sentry issues, so a fallback that stops covering raises a new one.
    apps/ask_ai/credits.py"""
    if not is_out_of_credits(error):
        return False

    vendor = refusing_vendor(error)
    name, billing_page = BILLING_PAGES.get(vendor, (vendor, None))
    if answered_by:
        level, outcome = "warning", "%s is answering with %s instead" % (feature, answered_by)
    else:
        level, outcome = "error", "%s failed" % feature
    message = "%s is out of credits or at its spending limit, %s." % (name, outcome)
    if billing_page:
        message += " Add credits at %s" % billing_page
    capture_message(
        message,
        level=level,
        fingerprint=["ai-vendor-out-of-credits", str(vendor), level],
        tags={"ai_vendor": vendor, "ai_feature": feature},
        extras={"refusal": str(error)},
    )
    return True


@contextmanager
def fallback_answer(refusal, feature, fallback_model):
    """Wraps the default model answering for a vendor that refused, and reports the refusal by
    how that turned out. apps/ask_ai/credits.py"""
    try:
        yield
    except Exception:
        report_out_of_credits(refusal, feature)
        raise
    report_out_of_credits(refusal, feature, answered_by=fallback_model)


def drop_raw_refusals(event, hint):
    """Sentry's OpenAI integration sends every exception that library raises as an error, even one
    the default model then covers for. xAI is only called through apps/ask_ai/providers.py, whose
    callers report a refusal themselves at the right level, so the raw copy is dropped. OpenAI's
    own refusals still go through, because search calls it without reporting here.
    apps/ask_ai/credits.py"""
    error = (hint.get("exc_info") or (None, None, None))[1]
    if isinstance(error, openai.APIStatusError) and refusing_vendor(error) == "xai":
        if is_out_of_credits(error):
            return None
    return event


add_global_event_processor(drop_raw_refusals)
