import datetime
import json
import os
import random
import re
import struct
from urllib.parse import urlparse

from django import template
from django.conf import settings
from django.contrib.sites.models import Site
from django.utils import dateformat, formats, translation
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext
from pipeline.templatetags.pipeline import (
    JavascriptNode,
    StylesheetNode,
    javascript,
    stylesheet,
)

from apps.ask_ai.prompts import get_prompts_for_frontend
from apps.ask_ai.providers import get_models_for_frontend
from apps.reader.forms import FeatureForm
from apps.reader.models import Feature
from apps.reorganize import rollout
from apps.social.models import MSocialProfile
from utils import log as logging
from utils.story_functions import localized_date, uses_english_dates
from utils.user_functions import get_user
from vendor.timezones.utilities import localtime_for_timezone

register = template.Library()


@register.simple_tag
def current_domain(dev=False, strip_www=False):
    current_site = Site.objects.get_current()
    domain = current_site and current_site.domain
    if dev and settings.SERVER_NAME in ["dev"] and domain:
        domain = domain.replace("www", "dev")
    if strip_www:
        domain = domain.replace("www.", "")
    return domain


@register.simple_tag(takes_context=True)
def licensed_fonts(context, blocking=False):
    """utils_tags.py links the licensed Whitney, Gotham, Chronicle and Sentinel fonts from typography.com.

    typography.com serves these fonts only to newsblur.com and its subdomains, so any other NEWSBLUR_URL
    host (a self-hosted install, or localhost) gets no link and falls back to the rest of each CSS font
    stack. The link doesn't block rendering, except where blocking=True: print.xhtml and invoice.xhtml
    print as soon as their script runs, and a blocking stylesheet holds that script until the fonts arrive.
    """
    host = urlparse(settings.NEWSBLUR_URL).hostname or ""
    if host != "newsblur.com" and not host.endswith(".newsblur.com"):
        return ""
    project = "731824" if context.get("debug_assets") else "711824"
    href = f"https://cloud.typography.com/6565292/{project}/css/fonts.css"
    if blocking:
        return format_html('<link rel="stylesheet" type="text/css" href="{}" />', href)
    return format_html(
        '<link rel="preload" as="style" onload="this.onload=null;this.rel=\'stylesheet\'" '
        'type="text/css" href="{0}" />'
        '<noscript><link rel="stylesheet" type="text/css" href="{0}" /></noscript>',
        href,
    )


@register.simple_tag(takes_context=True)
def localdatetime(context, date, date_format):
    user = get_user(context["user"])
    date = localtime_for_timezone(date, user.profile.timezone).strftime(date_format)
    return date


@register.simple_tag(takes_context=True)
def localdate(context, date, english_format):
    """utils_tags.py shows a calendar date in the viewer's timezone and language."""
    user = get_user(context["user"])
    return localized_date(localtime_for_timezone(date, user.profile.timezone), english_format)


@register.simple_tag
def bidi(left_to_right, right_to_left):
    """utils_tags.py picks a style value by the active language's direction, so emails mirror their layout for
    Arabic and Hebrew readers: float: {% bidi "left" "right" %}."""
    return right_to_left if translation.get_language_bidi() else left_to_right


@register.filter
def language_date(date, english_format):
    """utils_tags.py writes a date in NewsBlur's English style (a Django date format like "F j, Y") for English
    readers and in the active language's own DATE_FORMAT otherwise, as in emails sent in their reader's language.
    """
    if not date:
        return ""
    if uses_english_dates():
        return dateformat.format(date, english_format)
    return formats.date_format(date, "DATE_FORMAT", use_l10n=True)


@register.inclusion_tag("reader/feeds_skeleton.xhtml", takes_context=True)
def render_feeds_skeleton(context):
    user = get_user(context["user"])
    social_profile = MSocialProfile.get_user(user.pk)
    ask_ai_prompts = get_prompts_for_frontend()
    ask_ai_models = get_models_for_frontend()

    return {
        "user": user,
        "social_profile": social_profile,
        "ask_ai_prompts_json": json.dumps(ask_ai_prompts),
        "ask_ai_models_json": json.dumps(ask_ai_models),
        "MEDIA_URL": settings.MEDIA_URL,
    }


@register.inclusion_tag("reader/features_module.xhtml", takes_context=True)
def render_features_module(context):
    user = get_user(context["user"])
    features = Feature.objects.all()[:3]
    feature_form = FeatureForm() if user.is_staff else None

    return {
        "user": user,
        "features": features,
        "feature_form": feature_form,
    }


@register.inclusion_tag("reader/recommended_users.xhtml", takes_context=True)
def render_recommended_users(context):
    user = get_user(context["user"])
    profile = MSocialProfile.profile(user.pk)

    return {
        "user": user,
        "profile": profile,
    }


@register.inclusion_tag("reader/getting_started.xhtml", takes_context=True)
def render_getting_started(context):
    user = get_user(context["user"])
    profile = MSocialProfile.profile(user.pk)

    return {
        "user": user,
        "user_profile": user.profile,
        "social_profile": profile,
    }


@register.inclusion_tag("reader/dashboard_rivers.xhtml", takes_context=True)
def render_dashboard_rivers_left(context, dashboard_rivers):
    user = get_user(context["user"])

    return {"user": user, "dashboard_rivers": dashboard_rivers, "side": "left"}


@register.inclusion_tag("reader/dashboard_rivers.xhtml", takes_context=True)
def render_dashboard_rivers_right(context, dashboard_rivers):
    user = get_user(context["user"])

    return {"user": user, "dashboard_rivers": dashboard_rivers, "side": "right"}


@register.inclusion_tag("reader/dashboard_river.xhtml", takes_context=True)
def render_dashboard_river(context, dashboard_river):
    user = get_user(context["user"])

    return {
        "user": user,
        "dashboard_river": dashboard_river,
    }


@register.inclusion_tag("reader/account_module.xhtml", takes_context=True)
def render_account_module(context):
    user = get_user(context["user"])
    reasons = [
        "Follow up to 1,024 sites",
        "Sites updated up to 5x more often",
        "Read the River of News (reading by folder)",
        "Search sites and folders",
        "Save stories with searchable tags",
        "Privacy options for your blurblog",
        "Custom RSS feeds for saved stories",
        "Text view conveniently recreates the full story",
        "Discover related stories and sites",
        "Ask AI questions about stories",
        f"You feed Lyric, NewsBlur's hungry hound, for 6 days<img class='NB-feedchooser-premium-poor-hungry-dog' src='{settings.MEDIA_URL}img/reader/lyric.jpg'>",
    ]
    rand_int = (datetime.datetime.now().timetuple().tm_yday) % len(reasons)
    return {
        "user": user,
        "user_profile": user.profile,
        "social_profile": context["social_profile"],
        "feed_count": context["feed_count"],
        "reason": reasons[rand_int],
        "rand_int": rand_int + 1,
    }


@register.inclusion_tag("reader/premium_archive_module.xhtml", takes_context=True)
def render_premium_archive_module(context):
    user = get_user(context["user"])

    # utils_tags.py: Each reason pairs with the NB-feature-<slug> line in the premium
    # upgrade modal's archive tier so the button can highlight the matching feature.
    reasons = [
        (gettext("Stories can stay unread for however long you choose"), "stay-unread"),
        (gettext("Every story from every site is archived and searchable forever"), "archive-forever"),
        (gettext("Feeds that support paging are back-filled in for a complete archive"), "backfill"),
        (gettext("Train stories on full text content, not just titles and tags"), "text-training"),
        (gettext("Export trained stories from folders as RSS feeds"), "export-folders"),
        (gettext("Choose when stories are automatically marked as read"), "choose-mark-read"),
        (gettext("Ask AI questions about stories"), "ask-ai"),
        (gettext("Customize auto-read settings by site or folder"), "auto-mark-read"),
        (gettext("Filter stories by date range to find exactly what you need"), "date-filter"),
        (gettext("Listen to stories read aloud"), "listen"),
    ]
    rand_int = (datetime.datetime.now().timetuple().tm_sec) % len(reasons)

    return {
        "user": user,
        "user_profile": user.profile,
        "reason": reasons[rand_int][0],
        "feature": reasons[rand_int][1],
        "rand_int": rand_int + 1 + 1,
    }


@register.inclusion_tag("reader/premium_trial_module.xhtml", takes_context=True)
def render_premium_trial_module(context):
    user = get_user(context["user"])

    return {
        "user": user,
        "user_profile": user.profile,
    }


@register.inclusion_tag("reader/manage_module.xhtml", takes_context=True)
def render_manage_module(context):
    user = get_user(context["user"])

    return {
        "user": user,
        "user_profile": user.profile,
    }


@register.inclusion_tag("reader/footer.xhtml", takes_context=True)
def render_footer(context, page=None, show_language=True):
    return {
        "page": page,
        "show_language": show_language,
        "MEDIA_URL": settings.MEDIA_URL,
        "request": context.get("request"),
        "user": context.get("user"),
        # utils_tags.py hands every language_context value to the footer's language selector.
        **{key: value for key, value in context.flatten().items() if key.startswith("ui_")},
    }


@register.filter
def get(h, key):
    print(h, key)
    return h[key]


@register.filter
def hex2rgba(hex, alpha):
    colors = struct.unpack("BBB", hex.decode("hex"))
    return "rgba(%s, %s, %s, %s)" % (colors[0], colors[1], colors[2], alpha)


@register.filter
def rgb2rgba(rgb, alpha):
    rgb = rgb.replace("rgb", "rgba")
    rgb = rgb.replace(")", ", %s)" % alpha)
    return rgb


@register.filter
def color2rgba(color, alpha):
    if "#" in color:
        return hex2rgba(color, alpha)
    elif "rgb" in color:
        return rgb2rgba(color, alpha)


@register.filter
def get_range(value):
    """
    Filter - returns a list containing range made from given value
    Usage (in template):

    <ul>{% for i in 3|get_range %}
      <li>{{ i }}. Do something</li>
    {% endfor %}</ul>

    Results with the HTML:
    <ul>
      <li>0. Do something</li>
      <li>1. Do something</li>
      <li>2. Do something</li>
    </ul>

    Instead of 3 one may use the variable set in the views
    """
    return list(range(value))


@register.filter
def commify(n):
    """
    Add commas to an integer n.
    >>> commify(1)
    '1'
    >>> commify(123)
    '123'
    >>> commify(1234)
    '1,234'
    >>> commify(1234567890)
    '1,234,567,890'
    >>> commify(123.0)
    '123.0'
    >>> commify(1234.5)
    '1,234.5'
    >>> commify(1234.56789)
    '1,234.56789'
    >>> commify('%.2f' % 1234.5)
    '1,234.50'
    >>> commify(None)

    """
    if n is None:
        return None
    if not uses_english_dates():
        # utils_tags.py groups digits like the active language; English keeps its original commas.
        return formats.number_format(n, use_l10n=True, force_grouping=True)
    n = str(n)
    if "." in n:
        dollars, cents = n.split(".")
    else:
        dollars, cents = n, None

    r = []
    for i, c in enumerate(reversed(dollars)):
        if i and (not (i % 3)):
            r.insert(0, ",")
        r.insert(0, c)
    out = "".join(r)
    if cents:
        out += "." + cents
    return out


@register.simple_tag
def settings_value(name):
    value = getattr(settings, name, "")
    # Template tags must return strings - convert non-string values
    return str(value) if value is not None else ""


@register.simple_tag
def organize_prompt_percent():
    """Today's share of readers, 0 to 100, that the growth prompt inviting them into Reorganize with
    AI reaches, as a bare number for NEWSBLUR.Globals in templates/base.html
    (apps/reorganize/rollout.py)."""
    # utils_tags.py: Django 4+ NodeList.render joins tag outputs directly, so simple_tag must return str.
    return str(rollout.page_percent())


@register.filter
def smooth_timedelta(timedeltaobj):
    """Convert a datetime.timedelta object into Days, Hours, Minutes, Seconds."""
    if isinstance(timedeltaobj, datetime.datetime):
        timedeltaobj = timedeltaobj - datetime.datetime.now()
    secs = timedeltaobj.total_seconds()
    overdue = secs < 0
    secs = abs(secs)
    timetot = ""
    if not overdue:
        timetot += "in "

    if secs > 86400:  # 60sec * 60min * 24hrs
        days = secs // 86400
        timetot += "{} days".format(int(days))
        secs = secs - days * 86400

    if secs > 3600:
        hrs = secs // 3600
        timetot += " {} hours".format(int(hrs))
        secs = secs - hrs * 3600

    if secs > 60:
        mins = secs // 60
        timetot += " {} min".format(int(mins))
        secs = secs - mins * 60

    if secs > 0:
        timetot += " {} sec".format(int(secs))

    if overdue:
        timetot += " ago"

    return timetot


class DebugAssetsAwareJavascriptNode(JavascriptNode):
    """JavascriptNode that respects DEBUG_ASSETS instead of DEBUG."""

    def render(self, context):
        # Temporarily override DEBUG setting for Pipeline to respect DEBUG_ASSETS
        original_debug = settings.DEBUG
        try:
            if hasattr(settings, "DEBUG_ASSETS"):
                settings.DEBUG = settings.DEBUG_ASSETS
            return super().render(context)
        finally:
            settings.DEBUG = original_debug


@register.tag
def include_javascripts(parser, token):
    """Prints out a template of <script> tags based on an asset package name."""
    tag_name, name = token.split_contents()
    return DebugAssetsAwareJavascriptNode(name)
    # asset_type = 'javascripts'
    # return mark_safe(settings.JAMMIT.render_tags(asset_type, asset_package))


class RawJSNode(JavascriptNode):
    def render(self, context):
        output = super(RawJSNode, self).render(context)
        paths = re.findall(r"src=\"/(.*?)\"", output, re.MULTILINE)
        assert paths
        output = ""
        for filename in paths:
            abs_filename = os.path.join(settings.NEWSBLUR_DIR, filename)
            f = open(abs_filename, "r")
            output += f.read()
        return output


@register.tag
def include_javascripts_raw(parser, token):
    """Prints out the JS code found in the static asset packages."""
    tag_name, name = token.split_contents()
    scripts = RawJSNode(name)
    return scripts


class RawStylesheetNode(StylesheetNode):
    def render(self, context):
        output = super(RawStylesheetNode, self).render(context)
        paths = re.findall(r"href=\"/(.*?)\"", output, re.MULTILINE)
        assert paths
        output = ""
        for filename in paths:
            abs_filename = os.path.join(settings.NEWSBLUR_DIR, filename)
            f = open(abs_filename, "r")
            output += f.read().replace('"', '\\"').replace("\n", "")
        return output


@register.tag
def include_stylesheets_raw(parser, token):
    """Prints out the CSS code found in the static asset packages."""
    tag_name, name = token.split_contents()
    scripts = RawStylesheetNode(name)
    return scripts


class DebugAssetsAwareStylesheetNode(StylesheetNode):
    """StylesheetNode that respects DEBUG_ASSETS instead of DEBUG, and links mirrored CSS on RTL pages."""

    def render(self, context):
        # utils_tags.py: a right-to-left page links the mirrored copy of "common" or "blurblog"
        # (utils/rtl_css.py, served by apps/profile/language.py) instead of the LTR bundle, so every
        # template that includes one, including pages that include "common" twice, stays mirrored.
        flipped_stylesheets = context.get("ui_flipped_stylesheets")
        if flipped_stylesheets:
            flipped_url = flipped_stylesheets.get(template.Variable(self.name).resolve(context))
            if flipped_url:
                return format_html(
                    '<link href="{}" rel="stylesheet" type="text/css" media="all" />', flipped_url
                )
        # Temporarily override DEBUG setting for Pipeline to respect DEBUG_ASSETS
        original_debug = settings.DEBUG
        try:
            if hasattr(settings, "DEBUG_ASSETS"):
                settings.DEBUG = settings.DEBUG_ASSETS
            return super().render(context)
        except ValueError as error:
            # utils_tags.py keeps right-to-left pages up when code ships before its static build:
            # the hand-written rtl overrides are optional, the mirrored common sheet still loads.
            if template.Variable(self.name).resolve(context) != "rtl":
                raise
            logging.error(" ***> Missing the rtl stylesheet bundle, run deploy_static: %s" % error)
            return ""
        finally:
            settings.DEBUG = original_debug


@register.tag
def include_stylesheets(parser, token):
    """Prints out a template of <link> tags based on an asset package name."""
    tag_name, name = token.split_contents()
    return DebugAssetsAwareStylesheetNode(name)
    # asset_type = 'stylesheets'
    # return mark_safe(settings.JAMMIT.render_tags(asset_type, asset_package))
