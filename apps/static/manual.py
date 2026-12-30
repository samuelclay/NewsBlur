"""The manual: one registry for NewsBlur's public pages (apps/static/manual.py).

Every public page shares a sidebar, breadcrumb, pager, sign-up button, search metadata and structured
data. This module holds where each page sits (group, label, icon) and what a new account that signed up
from it should be shown first. Each page's search title, description and questions are in
apps/static/manual_copy.py. templates/static/manual_base.xhtml renders all of it through
apps/static/templatetags/manual_tags.py.
"""

import json

from django.urls import NoReverseMatch, reverse
from django.utils.translation import gettext_lazy as _

from apps.static.manual_copy import COPY

SITE_ROOT = "https://www.newsblur.com"
DEFAULT_IMAGE = "welcome/welcome-mac.png"


def _format_team_copy(text):
    """Fill live offered team rates from apps/team/rates.py into manual copy placeholders."""
    text_str = str(text)
    if "%(team_" not in text_str and "%(enterprise_" not in text_str:
        return text
    from apps.team import rates as team_rates
    from apps.team.models import Team

    offered = team_rates.offered_rates()
    standard = offered.of(Team.PLAN_TEAM)
    enterprise = offered.of(Team.PLAN_TEAM_ENTERPRISE)
    return text_str % {
        "team_base": team_rates.dollars(standard.base_cents),
        "team_per_member": team_rates.dollars(standard.teammate_cents),
        "enterprise_base": team_rates.dollars(enterprise.base_cents),
        "enterprise_per_member": team_rates.dollars(enterprise.teammate_cents),
    }


class ManualPage:
    """One public page: its place in the sidebar and the facts its shared parts render."""

    def __init__(self, url_name, label, icon=None, color=None, intent=None):
        self.url_name = url_name
        self.label = label
        self.icon = icon
        self.color = color
        self.intent = intent
        self.group = None
        copy = COPY.get(url_name, {})
        self.title = copy.get("title")
        self.description = copy.get("description")
        self.image = copy.get("image")
        self._faq = copy.get("faq", ())

    @property
    def faq(self):
        if self.url_name != "feature-team":
            return self._faq
        return tuple((question, _format_team_copy(answer)) for question, answer in self._faq)

    @property
    def url(self):
        return reverse(self.url_name)


class ManualGroup:
    """A titled run of pages in the sidebar. `collapsed` groups start closed unless they hold the current page."""

    def __init__(self, key, label, pages, collapsed=False, crumb_url_name=None):
        self.key = key
        self.label = label
        self.pages = pages
        self.collapsed = collapsed
        self.crumb_url_name = crumb_url_name
        for page in pages:
            page.group = self


GROUPS = (
    ManualGroup(
        "main",
        _("Main"),
        (
            ManualPage("features", _("All features")),
            ManualPage("what-is-rss", _("What Is RSS?"), icon="book-open-text", color="orange"),
            ManualPage(
                "best-rss-reader", _("Best RSS Readers"), icon="discover", color="teal", intent="discover"
            ),
            ManualPage("faq", _("FAQ")),
        ),
    ),
    ManualGroup(
        "sources",
        _("Sources"),
        (
            ManualPage("feature-web-feeds", _("Web Feeds"), "web-feed", "purple", intent="web_feeds"),
            ManualPage(
                "feature-reddit-and-x", _("Reddit & X Feeds"), "global-shares", "orange", intent="reddit_x"
            ),
            ManualPage("feature-youtube", _("YouTube Channels"), "youtube", "coral", intent="youtube"),
            ManualPage("feature-newsletters", _("Email Newsletters"), "email", "pink", intent="newsletters"),
            ManualPage("feature-discover", _("Discover & Describe"), "discover", "teal", intent="discover"),
            ManualPage("feature-import", _("Import & Export"), "dialog-import", "blue", intent="import"),
        ),
        crumb_url_name="features",
    ),
    ManualGroup(
        "intelligence",
        _("Intelligence"),
        (
            ManualPage(
                "feature-intelligence-training",
                _("Intelligence Training"),
                "train",
                "blue",
                intent="training",
            ),
            ManualPage("feature-ask-ai", _("Ask AI"), "prompt", "coral", intent="ask_ai"),
            ManualPage(
                "feature-daily-briefing", _("Daily Briefing"), "briefing", "indigo", intent="briefing"
            ),
            ManualPage(
                "feature-reorganize",
                _("Reorganize with AI"),
                "dialog-organize",
                "gold",
                intent="reorganize",
            ),
            ManualPage(
                "feature-story-clustering", _("Story Clustering"), "stack", "indigo", intent="clustering"
            ),
        ),
        crumb_url_name="features",
    ),
    ManualGroup(
        "reading",
        _("Reading"),
        (
            ManualPage("feature-listen", _("Listen & Podcasts"), "listen", "purple", intent="listen"),
            ManualPage("feature-saved-stories", _("Saved Stories & Tags"), "tag", "green", intent="saved"),
            ManualPage("feature-archive", _("Story Archive"), "archive", "orange", intent="archive"),
            ManualPage("feature-search", _("Full-Text Search"), "search", "teal", intent="search"),
            ManualPage("feature-native-apps", _("Native Apps"), "dialog-goodies", "gold", intent="apps"),
        ),
        crumb_url_name="features",
    ),
    ManualGroup(
        "build",
        _("Build"),
        (
            ManualPage("feature-mcp", _("MCP Server"), "mcp-agent", "indigo", intent="mcp"),
            ManualPage("feature-cli", _("CLI Tool"), "cli-terminal", "cyan", intent="cli"),
            ManualPage("integrations", _("Integrations"), "link", "cyan", intent="integrations"),
            ManualPage("api", _("API"), intent="integrations"),
        ),
        crumb_url_name="features",
    ),
    ManualGroup(
        "plans",
        _("Plans"),
        (
            ManualPage("pricing", _("All plans"), intent="premium"),
            ManualPage("pricing-premium", _("Premium"), intent="premium"),
            ManualPage("pricing-archive", _("Premium Archive"), intent="premium_archive"),
            ManualPage("pricing-pro", _("Premium Pro"), intent="premium_pro"),
            ManualPage("feature-team", _("Premium Team"), intent="premium"),
        ),
        crumb_url_name="pricing",
    ),
    ManualGroup(
        "compare",
        _("Compare"),
        (
            ManualPage("compare-rss-readers", _("Compare all readers"), intent="import"),
            ManualPage("alt-feedly", _("Feedly alternative"), intent="import"),
            ManualPage("alt-inoreader", _("Inoreader alternative"), intent="import"),
            ManualPage("alt-flipboard-google-news", _("Flipboard & Google News"), intent="discover"),
            ManualPage("alt-google-reader", _("Google Reader alternative"), intent="import"),
            ManualPage("compare-readwise", _("vs Readwise Reader"), intent="import"),
            ManualPage("compare-the-old-reader", _("vs The Old Reader"), intent="import"),
            ManualPage("compare-feedbin", _("vs Feedbin"), intent="import"),
            ManualPage("alt-open-source", _("Open source readers")),
            ManualPage("alt-self-hosted", _("Self-hosted")),
        ),
        collapsed=True,
    ),
    ManualGroup(
        "apps",
        _("Apps"),
        (
            ManualPage("ios-static", _("iPhone & iPad"), intent="apps"),
            ManualPage("mac-static", _("Mac"), intent="apps"),
            ManualPage("android-static", _("Android"), intent="apps"),
            ManualPage("web-windows-linux", _("Web, Windows & Linux"), intent="apps"),
        ),
        collapsed=True,
    ),
    ManualGroup(
        "company",
        _("About"),
        (
            ManualPage("about", _("About NewsBlur")),
            ManualPage("press", _("Press")),
            ManualPage("contact", _("Contact")),
            ManualPage("privacy", _("Privacy")),
            ManualPage("tos", _("Terms")),
        ),
        collapsed=True,
    ),
)

PAGES = {page.url_name: page for group in GROUPS for page in group.pages}
ORDERED_PAGES = [page for group in GROUPS for page in group.pages]


def page_for_request(request):
    """The registry entry for the page being served, or None when the page is not in the manual."""
    match = getattr(request, "resolver_match", None)
    return PAGES.get(getattr(match, "url_name", None))


def next_page(page):
    """The page after this one in sidebar order, staying inside the feature groups for a feature page."""
    if page is None:
        return None
    index = ORDERED_PAGES.index(page)
    following = ORDERED_PAGES[index + 1 :]
    if page.group.crumb_url_name == "features":
        following = [candidate for candidate in following if candidate.group.crumb_url_name == "features"]
    return following[0] if following else None


def breadcrumbs(page):
    """Pairs of (label, url or None) from the site root down to this page."""
    if page is None:
        return []
    crumbs = []
    hub_name = page.group.crumb_url_name
    if hub_name and hub_name != page.url_name:
        hub = PAGES.get(hub_name)
        crumbs.append((_("Features") if hub_name == "features" else hub.group.label, reverse(hub_name)))
    if page.group.key not in ("main",) and page.url_name != hub_name:
        if not hub_name or hub_name == "features":
            crumbs.append((page.group.label, None))
    crumbs.append((page.label, None))
    return crumbs


def _script_json(payload):
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def structured_data(page):
    """JSON-LD blocks for a page: its breadcrumb trail and, when it has questions, a FAQPage."""
    if page is None:
        return []
    blocks = []
    trail = [("NewsBlur", "/")] + [(label, url) for label, url in breadcrumbs(page)]
    items = []
    for position, (label, url) in enumerate(trail, start=1):
        item = {"@type": "ListItem", "position": position, "name": str(label)}
        item["item"] = SITE_ROOT + (url if url else page.url)
        items.append(item)
    blocks.append(
        _script_json({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items})
    )
    if page.faq:
        entities = [
            {
                "@type": "Question",
                "name": str(question),
                "acceptedAnswer": {"@type": "Answer", "text": str(answer)},
            }
            for question, answer in page.faq
        ]
        blocks.append(
            _script_json({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": entities})
        )
    return blocks


def image_url(page):
    """Absolute address of the page's sharing image, for the og:image and twitter:image tags."""
    image = page.image if page is not None and page.image else DEFAULT_IMAGE
    return "%s/media/img/%s" % (SITE_ROOT, image)


def signup_url(page):
    """Where this page's sign-up button goes: the homepage form, carrying what the visitor came for."""
    try:
        base = reverse("index")
    except NoReverseMatch:
        base = "/"
    if page is not None and page.intent:
        return "%s?intent=%s#signup" % (base, page.intent)
    return base + "#signup"


def intent_label(intent):
    """The name of the feature an intent opens, as the sidebar labels it, for the homepage sign-up form.
    None for the plan intents: they open the plans, which is no one feature to name."""
    if not intent:
        return None
    fallback = None
    for page in ORDERED_PAGES:
        if page.intent == intent and page.group.key != "plans":
            if page.group.crumb_url_name == "features":
                return page.label
            if fallback is None:
                fallback = page.label
    return fallback


def sidebar(current):
    """Sidebar groups as plain dicts for templates/static/_manual_sidebar.xhtml."""
    groups = []
    for group in GROUPS:
        holds_current = current is not None and current.group is group
        groups.append(
            {
                "key": group.key,
                "label": group.label,
                "collapsible": group.collapsed,
                "open": holds_current or not group.collapsed,
                "pages": [
                    {
                        "url": page.url,
                        "label": page.label,
                        "icon": page.icon,
                        "color": page.color,
                        "current": page is current,
                    }
                    for page in group.pages
                ],
            }
        )
    return groups
