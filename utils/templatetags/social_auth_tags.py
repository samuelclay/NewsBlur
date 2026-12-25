"""Shared provider buttons for the login, signup, and welcome templates."""

from django import template

from apps.profile.web_social_auth import available_providers
from apps.team.sso_find import sso_address

register = template.Library()


@register.inclusion_tag("accounts/social_buttons.html", takes_context=True)
def social_signin_buttons(context):
    request = context["request"]
    next_url = context.get("next") or request.GET.get("next", "")
    return dict(
        providers=available_providers(),
        csrf_token=context.get("csrf_token"),
        MEDIA_URL=context.get("MEDIA_URL", "/media/"),
        next=next_url,
        referrer=context.get("referrer", ""),
        gift_code=context.get("gift_code", ""),
        last_provider=request.COOKIES.get("nb_last_social_provider", ""),
        # social_auth_tags.py: the link to /sso, carrying next only when it is a page of this site. A page that already
        # leads there because a team requires single sign-on (templates/accounts/social_continue.html) gets none.
        sso_url=None if context.get("sso_required") else sso_address(request, next_url),
    )
