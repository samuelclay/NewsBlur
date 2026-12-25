"""What templates/base.html writes of team plans into NEWSBLUR.Globals, as JavaScript literals that are safe inside its
script block (apps/team/client_billing.py)."""

from django import template
from django.utils.safestring import mark_safe

from apps.profile.language import SCRIPT_ESCAPES
from apps.team.client_billing import month_turning, purchase_refusal
from utils import json_functions as json

register = template.Library()


@register.filter
def script_json(value):
    """A value as a JavaScript literal inside templates/base.html's script block, null for None."""
    return mark_safe(json.encode(value).translate(SCRIPT_ESCAPES))


@register.simple_tag(takes_context=True)
def team_purchase_refusal(context):
    """Why a team plan's checkout or switch sent the reader to this page (apps/profile/views.py _team_purchase_refused,
    team_purchase and retry_at in its query), in the server's words, or null. Only a reason the server gives is read,
    so a page address can't put words of its own on the page."""
    request, profile = context.get("request"), context.get("user_profile")
    reason = request.GET.get("team_purchase") if request else None
    if not reason or not profile:
        return script_json(None)
    return script_json(purchase_refusal(reason, request.GET.get("retry_at"), profile))


@register.simple_tag(takes_context=True)
def team_month_turning(context):
    """The next half hour before a 1st when no team plan can be bought, with what the buy button says then, or null for
    a visitor who isn't signed in."""
    profile = context.get("user_profile")
    return script_json(month_turning(profile) if profile else None)
