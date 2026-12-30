"""Template tags for the shared parts of NewsBlur's public manual pages (apps/static/templatetags/manual_tags.py)."""

from django import template
from django.conf import settings
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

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
    # manual_tags.py: force lazy translation proxies to str for Django 4+ NodeList.render.
    return str(page.title) if page is not None and page.title else "NewsBlur"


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


@register.simple_tag(takes_context=True)
def manual_plan_url(context, plan_url_name):
    """Where a button for a plan goes: that plan's page, or from the plan's own page the way to get the plan.

    A new visitor signs up with the plan as what they came for, and someone signed in opens the reader's
    upgrade dialog. Used by templates/static/_manual_plans_foot.xhtml and the plan pages.
    """
    page = _page(context)
    if page is None or page.url_name != plan_url_name:
        return reverse(plan_url_name)
    request = context.get("request")
    if request is not None and request.user.is_authenticated:
        return reverse("index") + "?next=premium"
    return manual.signup_url(page)


def _plan_mark(kind, label):
    """A check mark or a dash for a plans table cell, drawn by .NB-manual-mark in media/css/pages/manual.css.

    The word stays in the page, hidden from sight, so a screen reader, a search engine and a copy of the
    table all still read it.
    """
    return format_html('<span class="NB-manual-mark NB-manual-mark-{}"><span>{}</span></span>', kind, label)


@register.simple_tag
def manual_included():
    return _plan_mark("yes", _("Included"))


@register.simple_tag
def manual_not_included():
    return _plan_mark("no", _("Not included"))
