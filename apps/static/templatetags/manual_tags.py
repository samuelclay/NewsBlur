"""Template tags for the shared parts of NewsBlur's public manual pages (apps/static/templatetags/manual_tags.py)."""

from django import template
from django.conf import settings
from django.utils.safestring import mark_safe

from apps.static import manual

register = template.Library()


def _page(context):
    request = context.get("request")
    return manual.page_for_request(request) if request is not None else None


@register.inclusion_tag("static/_manual_sidebar.xhtml", takes_context=True)
def manual_sidebar(context):
    return {"groups": manual.sidebar(_page(context)), "MEDIA_URL": settings.MEDIA_URL}


@register.inclusion_tag("static/_manual_breadcrumb.xhtml", takes_context=True)
def manual_breadcrumb(context):
    return {"crumbs": manual.breadcrumbs(_page(context))}


@register.inclusion_tag("static/_manual_faq.xhtml", takes_context=True)
def manual_faq(context):
    page = _page(context)
    return {"faq": page.faq if page else ()}


@register.inclusion_tag("static/_manual_pager.xhtml", takes_context=True)
def manual_pager(context):
    page = _page(context)
    return {"page": page, "next_page": manual.next_page(page)}


@register.simple_tag(takes_context=True)
def manual_structured_data(context):
    """Breadcrumb and FAQ JSON-LD for the page being served, one script element each."""
    blocks = manual.structured_data(_page(context))
    return mark_safe("\n".join('<script type="application/ld+json">%s</script>' % block for block in blocks))


@register.simple_tag(takes_context=True)
def manual_title(context):
    page = _page(context)
    return page.title if page is not None and page.title else "NewsBlur"


@register.inclusion_tag("static/_manual_meta.xhtml", takes_context=True)
def manual_meta(context):
    """Description and sharing tags for the page being served, from apps/static/manual_copy.py."""
    page = _page(context)
    request = context.get("request")
    return {
        "page": page,
        "image_url": manual.image_url(page),
        "page_url": manual.SITE_ROOT + (request.path if request is not None else "/"),
    }


@register.simple_tag(takes_context=True)
def manual_signup_url(context):
    return manual.signup_url(_page(context))
