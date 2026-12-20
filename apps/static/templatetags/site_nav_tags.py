"""Template tags providing the site-wide N2 Full-Width Curtain header and mobile drawer (apps/static/templatetags/site_nav_tags.py)."""

from django import template
from django.conf import settings

from apps.reader.welcome_content import build_nav_catalog
from apps.static import manual

register = template.Library()


@register.inclusion_tag("includes/_site_nav.xhtml", takes_context=True)
def render_site_nav(context, variant="default"):
    """Render the shared public top navigation bar, N2 Full-Width Curtain menus, and mobile drawer."""
    request = context.get("request")
    user = context.get("user")
    is_authenticated = bool(user and getattr(user, "is_authenticated", False))

    signup_url = "/#signup"
    active_section = ""
    if request is not None:
        path = request.path or "/"
        if variant == "manual":
            page = manual.page_for_request(request)
            signup_url = manual.signup_url(page)
        if path.startswith(
            (
                "/features",
                "/compare",
                "/alternatives",
                "/integrations",
                "/ios",
                "/android",
                "/mac",
                "/what-is-rss",
            )
        ):
            active_section = "features"
        elif path.startswith("/pricing"):
            active_section = "pricing"
        elif path.startswith("/faq"):
            active_section = "faq"
        elif path.startswith(("/about", "/press", "/contact", "/api", "/privacy", "/tos")):
            active_section = "about"

    return {
        "variant": variant,
        "nav_catalog": build_nav_catalog(),
        "MEDIA_URL": settings.MEDIA_URL,
        "is_authenticated": is_authenticated,
        "signup_url": signup_url,
        "active_section": active_section,
    }
