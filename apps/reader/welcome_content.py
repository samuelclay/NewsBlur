"""Structured content catalogs for the NewsBlur homepage and site-wide public navigation (apps/reader/welcome_content.py)."""

from functools import lru_cache

from django.urls import reverse
from django.utils.translation import gettext as _


def _url(name, anchor=""):
    base = reverse(name)
    return f"{base}#{anchor}" if anchor else base


def build_feature_catalog():
    """Return structured feature data for the homepage flagship bubble and included feature stream."""
    flagship = [
        {
            "key": "training",
            "name": "Intelligence Training",
            "short": "Like, dislike, or permanently hide by author, tag, title, or AI.",
            "url": _url("feature-intelligence-training"),
            "img": "img/features/training-like-dislike-hide.webp",
            "icon": "img/icons/nouns/train.svg",
            "accent": "green",
        },
        {
            "key": "web-feeds",
            "name": "Web Feeds",
            "short": "Follow blogs, changelogs & sites even when they have no RSS.",
            "url": _url("feature-web-feeds"),
            "img": "img/features/web-feeds-patterns.webp",
            "icon": "img/icons/nouns/web-feed.svg",
            "accent": "purple",
        },
        {
            "key": "briefing",
            "name": "Daily Briefing",
            "short": "Customizable daily digest of your top stories, delivered on schedule.",
            "url": _url("feature-daily-briefing"),
            "img": "img/features/daily-briefing-editorial.webp",
            "icon": "img/icons/nouns/briefing.svg",
            "accent": "amber",
        },
        {
            "key": "clustering",
            "name": "Story Clustering",
            "short": "Groups duplicate coverage across all your subscriptions.",
            "url": _url("feature-story-clustering"),
            "img": "img/features/clustering.png",
            "icon": "img/icons/nouns/stack.svg",
            "accent": "indigo",
        },
        {
            "key": "listen",
            "name": "Listen & Podcasts",
            "short": "Natural read-aloud with sentence highlighting plus inline podcasts.",
            "url": _url("feature-listen"),
            "img": "img/features/listen-voices.webp",
            "icon": "img/icons/nouns/listen.svg",
            "accent": "purple",
        },
        {
            "key": "ask-ai",
            "name": "Ask AI",
            "short": "Summarize, fact-check, or ask follow-up questions on any article.",
            "url": _url("feature-ask-ai"),
            "img": "img/features/ask-ai-followup.webp",
            "icon": "img/icons/nouns/prompt.svg",
            "accent": "coral",
        },
    ]

    remaining = [
        {
            "name": "Email Newsletters",
            "desc": "Read email newsletters in your reader, out of your inbox",
            "url": _url("feature-newsletters"),
            "icon": "img/icons/nouns/email.svg",
            "accent": "pink",
            "img": "img/features/newsletters-feed.webp",
        },
        {
            "name": "Discover & Describe",
            "desc": "Find related feeds or describe what you want in English",
            "url": _url("feature-discover"),
            "icon": "img/icons/nouns/discover.svg",
            "accent": "teal",
            "img": "img/features/discover-describe.webp",
        },
        {
            "name": "YouTube Channels",
            "desc": "Follow channels chronologically without recommendations",
            "url": _url("feature-youtube"),
            "icon": "img/icons/phosphor-fill/youtube-logo-fill.svg",
            "accent": "coral",
            "img": "img/features/youtube-story.webp",
        },
        {
            "name": "Reddit & X Feeds",
            "desc": "Follow subreddits and X accounts alongside your blogs",
            "url": _url("feature-reddit-and-x"),
            "icon": "img/icons/phosphor-fill/reddit-logo-fill.svg",
            "accent": "coral",
            "img": "img/features/reddit-x-reader.webp",
        },
        {
            "name": "Reorganize with AI",
            "desc": "Group messy subscriptions into clean folders automatically",
            "url": _url("feature-reorganize"),
            "icon": "img/icons/nouns/dialog-organize.svg",
            "accent": "amber",
            "img": "img/features/reorganize-review.webp",
        },
        {
            "name": "Saved Stories & Tags",
            "desc": "Highlight quotes, save articles, and organize with tags",
            "url": _url("feature-saved-stories"),
            "icon": "img/icons/nouns/tag.svg",
            "accent": "green",
            "img": "img/features/saved-stories-highlight.webp",
        },
        {
            "name": "Story Archive",
            "desc": "Every story kept and searchable forever, never expires",
            "url": _url("feature-archive"),
            "icon": "img/icons/nouns/archive.svg",
            "accent": "amber",
            "img": "img/features/archive-backfill.webp",
        },
        {
            "name": "Full-Text Search",
            "desc": "Instantly search across every subscription and folder",
            "url": _url("feature-search"),
            "icon": "img/icons/nouns/search.svg",
            "accent": "teal",
            "img": "img/features/search.jpg",
        },
        {
            "name": "MCP Server & CLI",
            "desc": "Connect Claude & AI agents or script from the terminal",
            "url": _url("feature-mcp"),
            "icon": "img/icons/nouns/cli-terminal.svg",
            "accent": "slate",
            "img": "img/features/mcp-answer.webp",
        },
        {
            "name": "Five Story Layouts",
            "desc": "Full, Split, List, Grid & Magazine, mixed per site",
            "url": _url("features", "layouts"),
            "icon": "img/icons/nouns/layout-magazine.svg",
            "accent": "indigo",
            "img": "img/features/layouts.png",
        },
        {
            "name": "Dark Mode & Themes",
            "desc": "Light, Warm Sepia, Gray, and Dark with Auto switching",
            "url": _url("features", "themes"),
            "icon": "img/icons/nouns/menu-theme.svg",
            "accent": "slate",
            "img": "img/features/themes-2026.jpg",
        },
        {
            "name": "Read the Full Story",
            "desc": "Automatically expand truncated RSS excerpts in Text view",
            "url": _url("features", "text-view"),
            "icon": "img/icons/nouns/book-open-text.svg",
            "accent": "teal",
            "img": "img/features/text-view.png",
        },
        {
            "name": "River of News",
            "desc": "Read an entire folder in one fast chronological stream",
            "url": _url("features", "river"),
            "icon": "img/icons/nouns/folder-closed.svg",
            "accent": "amber",
            "img": "img/features/premium-river-of-news.webp",
        },
        {
            "name": "Real-time RSS",
            "desc": "Stories pushed live as soon as your sites publish",
            "url": _url("features", "speed"),
            "icon": "img/icons/nouns/lightning-bolt.svg",
            "accent": "amber",
            "img": "img/features/pro-fetch-frequency.webp",
        },
        {
            "name": "Instant Notifications",
            "desc": "Get alerted the moment a favorite site publishes",
            "url": _url("features", "notifications"),
            "icon": "img/icons/nouns/dialog-notifications.svg",
            "accent": "coral",
            "img": "img/features/premium-notifications.webp",
        },
        {
            "name": "Saved Searches",
            "desc": "Turn frequent searches into live feeds of their own",
            "url": _url("features", "saved-searches"),
            "icon": "img/icons/nouns/search.svg",
            "accent": "teal",
            "img": "img/features/discover-search.webp",
        },
        {
            "name": "Original Site View",
            "desc": "Read the publisher's page right inside NewsBlur",
            "url": _url("features", "original"),
            "icon": "img/icons/nouns/eye.svg",
            "accent": "slate",
            "img": "img/features/original.png",
        },
        {
            "name": "Track Changes",
            "desc": "See how a story was edited after publication",
            "url": _url("features", "changes"),
            "icon": "img/icons/phosphor-fill/git-diff-fill.svg",
            "accent": "slate",
            "img": "img/features/changes.png",
        },
        {
            "name": "Keyboard Shortcuts",
            "desc": "Fly through hundreds of stories without a mouse",
            "url": _url("features", "shortcuts"),
            "icon": "img/icons/nouns/dialog-keyboard.svg",
            "accent": "slate",
            "img": "img/features/shortcuts.png",
        },
        {
            "name": "Third-Party Apps",
            "desc": "Sync with Reeder, ReadKit, Unread, NetNewsWire & more",
            "url": _url("integrations"),
            "icon": "img/icons/phosphor-fill/device-mobile-fill.svg",
            "accent": "teal",
            "img": "img/features/integrations-apps.webp",
        },
        {
            "name": "IFTTT & Zapier",
            "desc": "Connect saved stories and feeds to hundreds of services",
            "url": _url("integrations"),
            "icon": "img/icons/phosphor-fill/plug-fill.svg",
            "accent": "indigo",
            "img": "img/features/integrations-ifttt.webp",
        },
        {
            "name": "Shared Blurblog",
            "desc": "Share favorite stories with friends or publicly with privacy controls",
            "url": _url("features", "blurblog"),
            "icon": "img/icons/nouns/share.svg",
            "accent": "indigo",
            "img": "img/features/blurblog.png",
        },
    ]

    return {
        "flagship": flagship,
        "remaining": remaining,
    }


def _feat(text, icon, cat):
    """Build a pricing feature entry backed by a monochrome SVG icon."""
    if not icon.startswith(("embed/", "img/")):
        icon = f"embed/icons/nouns/{icon}"
    return {"text": text, "icon": icon, "cat": cat}


def build_pricing_catalog():
    """Return structured pricing tier data, comparison matrix rows, and self-hosted extras."""
    categories = [
        {"key": "reading", "label": "Reading & Delivery", "short_label": "Reading"},
        {"key": "ai", "label": "AI & Intelligence", "short_label": "AI"},
        {"key": "org", "label": "Archive & Organization", "short_label": "Archive"},
        {"key": "power", "label": "Power & Integrations", "short_label": "Power"},
    ]

    free_all = [
        _feat("Follow up to 64 sites", "all-stories.svg", "reading"),
        _feat("Real-time RSS updates", "lightning-bolt.svg", "reading"),
        _feat("Train stories by author, tag, or title", "train.svg", "ai"),
        _feat("Save stories for later", "saved-stories.svg", "org"),
        _feat("Public blurblog sharing", "share.svg", "power"),
        _feat("Web, iPhone, iPad, Mac & Android apps", "world.svg", "reading"),
    ]

    premium_all = [
        _feat("Follow up to 1,024 sites", "all-stories.svg", "org"),
        _feat("Sites updated up to 5x more often", "lightning-bolt.svg", "reading"),
        _feat("River of News (reading by folder)", "layout-magazine.svg", "reading"),
        _feat("Full-text search across sites and folders", "search.svg", "org"),
        _feat("Text view extracts truncated stories", "img/icons/phosphor-fill/article-fill.svg", "reading"),
        _feat("Save stories with searchable tags", "tag.svg", "org"),
        _feat("Natural language text & image classifiers (10 credits/mo)", "writing.svg", "ai"),
        _feat("Discover related stories and sites", "discover.svg", "ai"),
        _feat("Custom RSS feeds for saved stories", "share-export.svg", "power"),
        _feat("Privacy options for your blurblog", "lock.svg", "power"),
    ]

    archive_all = [
        _feat("Follow up to 4,096 sites", "all-stories.svg", "org"),
        _feat("Web Feeds from any website, even without RSS", "web-feed.svg", "reading"),
        _feat("Ask AI questions about any story", "prompt.svg", "ai"),
        _feat("Daily Briefing with your top stories and keywords", "briefing.svg", "ai"),
        _feat("Cluster duplicate stories across all your feeds", "stack.svg", "ai"),
        _feat("Listen to 1 hour of stories read aloud a month", "listen.svg", "reading"),
        _feat(
            "Every story archived and searchable forever",
            "img/icons/phosphor-fill/archive-fill.svg",
            "org",
        ),
        _feat("100 credits/mo for natural language classifiers", "writing.svg", "ai"),
        _feat("Apply training across a folder", "folder-open.svg", "ai"),
        _feat("Apply training globally", "world.svg", "ai"),
        _feat("Train stories on full text content", "train.svg", "ai"),
        _feat("Describe Feeds: find sites from plain English", "discover.svg", "ai"),
        _feat("Reorganize subscriptions into folders with AI", "dialog-organize.svg", "ai"),
        _feat("Connect AI agents with MCP server and CLI", "mcp-agent.svg", "power"),
        _feat(
            "Notifications on trained intelligence classifiers",
            "img/icons/phosphor-fill/bell-ringing-fill.svg",
            "power",
        ),
        _feat("Export trained stories from folders", "share-export.svg", "power"),
        _feat("Choose when stories are marked as read", "book-open-text.svg", "reading"),
        _feat("Customize auto-read by site or folder", "mark-read.svg", "reading"),
        _feat("Feeds back-filled for complete archive", "cabinet.svg", "org"),
        _feat("Stories can stay unread forever", "history.svg", "org"),
        _feat("Filter stories by date range", "calendar.svg", "org"),
        _feat("Discover related stories across your archive", "direction.svg", "org"),
    ]

    pro_all = [
        _feat("Follow up to 10,000 sites", "stack.svg", "org"),
        _feat("All feeds fetched every 5–15 minutes", "lightning-bolt.svg", "reading"),
        _feat("Train stories with regular expressions", "train.svg", "ai"),
        _feat("Listen to 10 hours of stories read aloud a week", "listen.svg", "reading"),
        _feat("1,000 credits/mo for natural language classifiers", "writing.svg", "ai"),
        _feat("Create OAuth applications", "dialog-oauth-application.svg", "power"),
        _feat("Priority support", "growth-star.svg", "power"),
    ]

    ordered_tabs = [
        {
            "key": "free",
            "name": "Free",
            "short_name": "Free",
            "price": "$0",
            "period": "forever",
            "tab_price": "$0",
            "period_badge": "Free",
            "billing_note": "Free forever · no credit card",
            "sites": "64 sites",
            "tagline": "Try NewsBlur free on every device.",
            "includes": "Included free:",
            "cta": "Start free",
            "url": _url("pricing"),
            "recommended": False,
            "highlights": free_all,
            "more_features": [],
        },
        {
            "key": "premium",
            "name": "Premium",
            "short_name": "Premium",
            "price": "$36",
            "period": "/year",
            "tab_price": "$36/year",
            "period_badge": "Annual",
            "billing_note": "$36/year ($3/mo)",
            "sites": "1,024 sites",
            "tagline": "The everyday news reader for serious feed followers.",
            "includes": "Everything in Free, plus:",
            "cta": "Start 30-day free trial",
            "url": _url("pricing-premium"),
            "recommended": False,
            "highlights": premium_all[:6],
            "more_features": premium_all[6:],
        },
        {
            "key": "archive",
            "name": "Premium Archive",
            "short_name": "Archive",
            "price": "$99",
            "period": "/year",
            "tab_price": "$99/year",
            "period_badge": "Annual",
            "billing_note": "$99/year ($8.25/mo)",
            "sites": "4,096 sites",
            "tagline": "The complete AI, Web Feeds & forever-archive reader.",
            "includes": "Everything in Premium, plus:",
            "cta": "Start 30-day free trial",
            "url": _url("pricing-archive"),
            "recommended": True,
            "highlights": archive_all[:6],
            "more_features": archive_all[6:],
        },
        {
            "key": "pro",
            "name": "Premium Pro",
            "short_name": "Pro",
            "price": "$29",
            "period": "/mo",
            "tab_price": "$29/mo",
            "period_badge": "Monthly",
            "billing_note": "$29/mo ($348/year)",
            "sites": "10,000 sites",
            "tagline": "Maximum speed, regex filters, and heavy audio & AI power.",
            "includes": "Everything in Archive, plus:",
            "cta": "Start 30-day free trial",
            "url": _url("pricing-pro"),
            "recommended": False,
            "highlights": pro_all,
            "more_features": [],
        },
    ]

    matrix_rows = [
        {
            "label": "Sites",
            "icon": "embed/icons/nouns/all-stories.svg",
            "cat": "org",
            "vals": ["64", "1,024", "4,096", "10,000"],
        },
        {
            "label": "Fetch speed",
            "icon": "embed/icons/nouns/lightning-bolt.svg",
            "cat": "reading",
            "vals": ["Std", "5x", "5x", "5–15m"],
        },
        {
            "label": "River & Search",
            "icon": "embed/icons/nouns/search.svg",
            "cat": "org",
            "vals": [False, True, True, True],
        },
        {
            "label": "Text view & Tags",
            "icon": "img/icons/phosphor-fill/article-fill.svg",
            "cat": "reading",
            "vals": [False, True, True, True],
        },
        {
            "label": "Web Feeds (no RSS)",
            "icon": "embed/icons/nouns/web-feed.svg",
            "cat": "reading",
            "vals": [False, False, True, True],
        },
        {
            "label": "Ask AI & Briefing",
            "icon": "embed/icons/nouns/prompt.svg",
            "cat": "ai",
            "vals": [False, False, True, True],
        },
        {
            "label": "Story Clustering",
            "icon": "embed/icons/nouns/stack.svg",
            "cat": "ai",
            "vals": [False, False, True, True],
        },
        {
            "label": "Forever Archive",
            "icon": "img/icons/phosphor-fill/archive-fill.svg",
            "cat": "org",
            "vals": [False, False, True, True],
        },
        {
            "label": "Listen read-aloud",
            "icon": "embed/icons/nouns/listen.svg",
            "cat": "reading",
            "vals": [False, False, "1h/mo", "10h/wk"],
        },
        {
            "label": "AI credits / mo",
            "icon": "embed/icons/nouns/writing.svg",
            "cat": "ai",
            "vals": ["·", "10", "100", "1,000"],
        },
        {
            "label": "MCP Server & CLI",
            "icon": "embed/icons/nouns/mcp-agent.svg",
            "cat": "power",
            "vals": [False, False, True, True],
        },
        {
            "label": "Regex & OAuth",
            "icon": "embed/icons/nouns/dialog-oauth-application.svg",
            "cat": "power",
            "vals": [False, False, False, True],
        },
    ]

    return {
        "categories": categories,
        "ordered_tabs": ordered_tabs,
        "matrix_rows": matrix_rows,
        "self_hosted": {
            "url": _url("alt-self-hosted"),
            "github_url": "https://github.com/samuelclay/NewsBlur",
        },
        "pricing_url": _url("pricing"),
    }


def build_style_catalog():
    """Return curated screenshots across Story Titles, Story Detail, and Feed List (6 styles x 4 themes)."""
    themes = [
        {"key": "light", "name": "Light", "swatch": "#ffffff", "ring": "#d4cec2"},
        {"key": "sepia", "name": "Warm", "swatch": "#f4ead4", "ring": "#d2be96"},
        {"key": "gray", "name": "Medium", "swatch": "#3e4145", "ring": "#60656b"},
        {"key": "dark", "name": "Dark", "swatch": "#171c1f", "ring": "#3a454a"},
    ]

    def _styles(view_key, items):
        return [
            {
                "key": key,
                "name": name,
                "img_prefix": f"img/welcome/styles/{view_key}-{key}-",
            }
            for key, name in items
        ]

    views = [
        {
            "key": "titles",
            "label": "Story Titles",
            "aspect": "titles",
            "styles": _styles(
                "titles",
                [
                    ("standard", "Standard"),
                    ("cover", "Cover"),
                    ("gazette", "Gazette"),
                    ("card", "Card"),
                    ("tinted", "Tinted"),
                    ("wire", "Wire"),
                ],
            ),
        },
        {
            "key": "detail",
            "label": "Story Detail",
            "aspect": "detail",
            "styles": _styles(
                "detail",
                [
                    ("standard", "Standard"),
                    ("cover", "Cover"),
                    ("poster", "Poster"),
                    ("gazette", "Gazette"),
                    ("dossier", "Dossier"),
                    ("quiet", "Quiet"),
                ],
            ),
        },
        {
            "key": "feeds",
            "label": "Feed List",
            "aspect": "feeds",
            "styles": _styles(
                "feeds",
                [
                    ("standard", "Standard"),
                    ("shelf", "Shelf"),
                    ("spine", "Spine"),
                    ("meter", "Meter"),
                    ("cards", "Cards"),
                    ("terminal", "Terminal"),
                ],
            ),
        },
    ]

    return {
        "themes": themes,
        "views": views,
    }


def build_testimonial_catalog():
    """Return curated reader, press, and community testimonials for the 2-row homepage marquee."""
    row1 = [
        {
            "name": "Cory Doctorow",
            "role": "Author & Journalist",
            "avatar": "img/testimonials/cory_doctorow.svg",
            "href": "https://pluralistic.net/2024/10/16/keep-it-really-simple-stupid/",
            "text": "I have nothing but praise for NewsBlur. The $36 I send them every year is a very good investment.",
            "kind": "reader",
        },
        {
            "name": "WIRED",
            "role": "Publication",
            "avatar": "img/testimonials/wired.svg",
            "href": "https://www.wired.com/story/best-rss-feed-readers/",
            "text": "A refreshingly simple old-school RSS reader.",
            "kind": "press",
        },
        {
            "name": "Lobsters",
            "role": "Community",
            "avatar": "img/testimonials/lobsters.svg",
            "href": "https://lobste.rs/s/8otsv9/what_rss_reader_do_you_use",
            "text": "I’ve been paying for the hosted version of NewsBlur for 12 years and am very happy with it!",
            "kind": "community",
        },
        {
            "name": "Erez Zukerman",
            "role": "PCWorld",
            "avatar": "img/testimonials/pcworld.svg",
            "href": "https://www.pcworld.com/article/452315/review-newsblur-is-a-worthy-powerful-google-reader-replacement.html",
            "text": "NewsBlur is everything Google Reader should have been.",
            "kind": "press",
        },
        {
            "name": "Ben Werdmuller",
            "role": "Tech Entrepreneur",
            "avatar": "img/testimonials/ben_werdmuller.svg",
            "href": "https://werd.io/2022/inputs",
            "text": "Less interruptive, less antagonizing, and less annoying as an interface, with no upsells or user engagement hacks.",
            "kind": "reader",
        },
        {
            "name": "Hacker News",
            "role": "Community",
            "avatar": "img/testimonials/hn.svg",
            "href": "https://news.ycombinator.com/item?id=3140885",
            "text": "The best feed reading experience of my life.",
            "kind": "community",
        },
        {
            "name": "Linux.com",
            "role": "Publication",
            "avatar": "img/testimonials/linux_com.svg",
            "href": "https://www.linux.com/training-tutorials/newsblur-open-source-feed-reader-brains/",
            "text": "The Open Source Feed Reader with Brains.",
            "kind": "press",
        },
        {
            "name": "NewsBlur Forum",
            "role": "Community",
            "avatar": "img/testimonials/forum.svg",
            "href": "https://forum.newsblur.com/t/thank-you-newsblur/9601",
            "text": "It’s literally the only service I’ve been genuinely delighted to spend money on.",
            "kind": "community",
        },
        {
            "name": "Diego Elio Pettenò",
            "role": "Gentoo Developer",
            "avatar": "img/testimonials/diego_petteno.svg",
            "href": "https://flameeyes.blog/2021/01/19/newsblur-review/",
            "text": "NewsBlur is my favorite tool for reading feeds. The Intelligence Trainer is a killer feature.",
            "kind": "reader",
        },
        {
            "name": "Gabe Weatherhead",
            "role": "Macdrifter",
            "avatar": "img/testimonials/gabe_weatherhead.svg",
            "href": "https://www.macdrifter.com/2013/05/the-feed-reader-reviews-newsblur.html",
            "text": "NewsBlur was the fastest feed reader tested.",
            "kind": "press",
        },
        {
            "name": "Lobsters",
            "role": "Community",
            "avatar": "img/testimonials/lobsters.svg",
            "href": "https://lobste.rs/s/k0bmip/what_rss_reader_aggregator_do_you_use",
            "text": "NewsBlur is indie web software at its best.",
            "kind": "community",
        },
        {
            "name": "Popular Science",
            "role": "Publication",
            "avatar": "img/testimonials/popular_science.svg",
            "href": "https://www.popsci.com/diy/rss-readers/",
            "text": "Still got plenty to offer, from story tagging and filtering to a comprehensive search tool.",
            "kind": "press",
        },
    ]

    row2 = [
        {
            "name": "Austin Frakt",
            "role": "Health Economist, NY Times",
            "avatar": "img/testimonials/austin_frakt.svg",
            "href": "https://theincidentaleconomist.com/wordpress/a-partial-conversion-to-newsblur/",
            "text": "The web version is better than Google Reader. NewsBlur can pull in full content of partial feeds more reliably than other methods.",
            "kind": "reader",
        },
        {
            "name": "Hacker News",
            "role": "Community",
            "avatar": "img/testimonials/hn.svg",
            "href": "https://news.ycombinator.com/item?id=28414458",
            "text": "Been using and paying for NewsBlur for years. Absolutely love it. Cross-platform with an excellent Android app.",
            "kind": "community",
        },
        {
            "name": "Search Engine Land",
            "role": "Publication",
            "avatar": "img/testimonials/search_engine_land.svg",
            "href": "https://searchengineland.com/google-reader-alternative-newsblur-151541",
            "text": "Easy to use, dependable, fast, and gets the job done.",
            "kind": "press",
        },
        {
            "name": "BSAG",
            "role": "But She’s A Girl",
            "avatar": "img/testimonials/bsag.svg",
            "href": "https://www.rousette.org.uk/archives/newsblur/",
            "text": "The crowning feature of NewsBlur is the ability to train it with your preferences. The iOS client works extremely well.",
            "kind": "reader",
        },
        {
            "name": "Lobsters",
            "role": "Community",
            "avatar": "img/testimonials/lobsters.svg",
            "href": "https://lobste.rs/s/8otsv9/what_rss_reader_do_you_use",
            "text": "Rock solid and worth far more than the paltry annual fee I pay for it.",
            "kind": "community",
        },
        {
            "name": "Trustpilot",
            "role": "Verified Review",
            "avatar": "img/testimonials/trustpilot.svg",
            "href": "https://www.trustpilot.com/review/www.newsblur.com",
            "text": "I moved to NewsBlur when Google Reader was shut down. Excellent styling, features, and no issues.",
            "kind": "reader",
        },
        {
            "name": "How-To Geek",
            "role": "Publication",
            "avatar": "img/testimonials/howtogeek.svg",
            "href": "https://www.howtogeek.com/708264/how-rss-feeds-work/",
            "text": "The best way to get started with RSS is probably to set up a cloud-based RSS reader like NewsBlur.",
            "kind": "press",
        },
        {
            "name": "Hacker News",
            "role": "Community",
            "avatar": "img/testimonials/hn.svg",
            "href": "https://news.ycombinator.com/item?id=26581739",
            "text": "NewsBlur also lets you subscribe to YouTube channels, which is a much nicer experience than notifications.",
            "kind": "community",
        },
        {
            "name": "Appmus",
            "role": "Publication",
            "avatar": "img/testimonials/appmus.svg",
            "href": "https://appmus.com/app/newsblur",
            "text": "Prioritizes control, customization, and a respectful approach to online content.",
            "kind": "press",
        },
        {
            "name": "NewsBlur Forum",
            "role": "Community",
            "avatar": "img/testimonials/forum.svg",
            "href": "https://forum.newsblur.com/t/the-web-is-bearable-with-rss/13447",
            "text": "NewsBlur had the poweruser features I wanted. Much better experience than I had with Feedly and Inoreader.",
            "kind": "community",
        },
        {
            "name": "Slant",
            "role": "Community",
            "avatar": "img/testimonials/slant.svg",
            "href": "https://www.slant.co/options/1450/~newsblur-review",
            "text": "Allows users to customize font size, line spacing, story layout, and typefaces. Very fast to navigate.",
            "kind": "community",
        },
        {
            "name": "Neil Patel",
            "role": "neilpatel.com",
            "avatar": "img/testimonials/neil_patel.svg",
            "href": "https://neilpatel.com/blog/rss-readers/",
            "text": "NewsBlur is deceptively sophisticated. After selecting your preferences, it becomes a custom-tailored magazine.",
            "kind": "reader",
        },
    ]

    return {
        "row1_loop": row1 + row1,
        "row2_loop": row2 + row2,
    }


def build_faq_catalog():
    """Return all 8 homepage FAQ items and all 8 SEO Compare/Alternative links."""
    items = [
        {
            "q": "Is there a free trial?",
            "a": "Every new account gets a free 30-day premium trial. No credit card required. When it ends, you keep your feeds and training on the free tier.",
        },
        {
            "q": "Can I import feeds from another reader?",
            "a": "Yes. Upload your OPML file and NewsBlur imports all your subscriptions and folders in seconds. Works with Google Reader exports, Feedly, Inoreader, and more.",
        },
        {
            "q": "Is NewsBlur open source?",
            "a": "Fully open source under the MIT license. Run your own instance with Docker, contribute on GitHub, or just read the code. No lock-in, ever.",
            "link_label": "View on GitHub",
            "link_url": "https://github.com/samuelclay/NewsBlur",
            "link_external": True,
        },
        {
            "q": "What happens if I cancel?",
            "a": "Your account reverts to the free tier. You keep all your feeds (up to 64), training, and saved stories. No data is deleted. Upgrade again anytime and everything is restored.",
        },
        {
            "q": "Does NewsBlur work with other apps?",
            "a": "Yes. Full sync with Reeder, ReadKit, Unread, NetNewsWire, and many more. Your read state, saved stories, and training sync across every app.",
        },
        {
            "q": "Do I need RSS feeds to follow a site?",
            "a": "No. Web Feeds let you follow any website, even without RSS. NewsBlur monitors the page for changes and delivers new content to you automatically.",
            "link_label": "Explore Web Feeds",
            "link_url": _url("feature-web-feeds"),
            "link_external": False,
        },
        {
            "q": "How does NewsBlur compare to Feedly?",
            "a": "NewsBlur offers intelligence training, full-text search, Ask AI, Web Feeds, native apps, and is fully open source. No ads, no tracking, no algorithmic feeds.",
            "link_label": "See the full comparison",
            "link_url": _url("alt-feedly"),
            "link_external": False,
        },
        {
            "q": "How does NewsBlur compare to Inoreader?",
            "a": "NewsBlur gives you personal training instead of rules, built-in AI features, story clustering, and a fully open source codebase you can self-host.",
            "link_label": "See the full comparison",
            "link_url": _url("alt-inoreader"),
            "link_external": False,
        },
    ]

    versus = [
        {"name": "Readwise Reader", "url": _url("compare-readwise")},
        {"name": "The Old Reader", "url": _url("compare-the-old-reader")},
        {"name": "Feedbin", "url": _url("compare-feedbin")},
    ]

    alternatives = [
        {"label": _("Feedly Alternative"), "url": _url("alt-feedly")},
        {"label": _("Inoreader Alternative"), "url": _url("alt-inoreader")},
        {"label": _("Flipboard & Google News"), "url": _url("alt-flipboard-google-news")},
        {"label": _("Google Reader Alternative"), "url": _url("alt-google-reader")},
        {"label": _("Open Source RSS"), "url": _url("alt-open-source")},
        {"label": _("Self-Hosted RSS"), "url": _url("alt-self-hosted")},
        {"label": _("Compare All RSS Readers"), "url": _url("compare-rss-readers")},
        {"label": _("Best RSS Reader Guide"), "url": _url("best-rss-reader")},
    ]

    return {
        "items": items,
        "versus": versus,
        "alternatives": alternatives,
        "faq_url": _url("faq"),
    }


def build_welcome_json_ld(faq_catalog):
    """Build JSON-LD blocks (Organization, WebSite, SoftwareApplication, FAQPage) for templates/reader/welcome.xhtml."""
    import json

    def _dump(payload):
        return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    organization = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "NewsBlur",
        "url": "https://www.newsblur.com",
        "logo": "https://www.newsblur.com/media/img/logo_newsblur_512.png",
        "foundingDate": "2009",
        "founder": {
            "@type": "Person",
            "name": "Samuel Clay",
            "url": "https://www.samuelclay.com",
        },
        "sameAs": [
            "https://github.com/samuelclay/NewsBlur",
            "https://x.com/newsblur",
            "https://mastodon.social/@newsblur",
            "https://blog.newsblur.com",
            "https://apps.apple.com/app/newsblur/id463981119",
            "https://play.google.com/store/apps/details?id=com.newsblur",
        ],
        "description": "Independent, open-source personal RSS and news reader built by Samuel Clay since 2009.",
    }

    website = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "NewsBlur",
        "url": "https://www.newsblur.com",
        "description": (
            "Personal RSS and news reader with intelligence training, Web Feeds, email newsletters, "
            "Ask AI, Daily Briefing, Listen, and open-source apps."
        ),
    }

    software = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": "NewsBlur",
        "applicationCategory": "NewsApplication",
        "applicationSubCategory": "RSS Reader",
        "operatingSystem": "Web, iOS, iPadOS, macOS, Android, Windows, Linux",
        "softwareVersion": "18.0",
        "isAccessibleForFree": True,
        "url": "https://www.newsblur.com",
        "downloadUrl": "https://apps.apple.com/app/newsblur/id463981119",
        "license": "https://opensource.org/licenses/MIT",
        "description": (
            "Open-source personal RSS and news reader with intelligence training, Web Feeds for sites "
            "without RSS, email newsletters, YouTube, Reddit, X, Ask AI, Daily Briefing, Listen read-aloud, "
            "and a hosted MCP server and CLI."
        ),
        "featureList": [
            "RSS, Atom, YouTube, Reddit, X, and email newsletter feeds",
            "Web Feeds for following websites without RSS",
            "Intelligence training with Like, Dislike, Hide, natural language, and regex classifiers",
            "Ask AI summaries and Daily Briefing with Claude, GPT, Gemini, and Grok",
            "Listen read-aloud in 21 languages and built-in podcast player",
            "Story Clustering to group duplicate news stories",
            "Full-text search and permanent Story Archive",
            "Native offline apps for iPhone, iPad, Mac, and Android plus Mobile Web",
            "Hosted MCP server (28 tools) and command-line interface for AI agents",
            "MIT open source and self-hostable via Docker Compose",
        ],
        "offers": [
            {"@type": "Offer", "name": "Free", "price": "0", "priceCurrency": "USD"},
            {
                "@type": "Offer",
                "name": "Premium",
                "price": "36",
                "priceCurrency": "USD",
                "priceSpecification": {
                    "@type": "UnitPriceSpecification",
                    "price": "36",
                    "priceCurrency": "USD",
                    "unitCode": "ANN",
                },
            },
            {
                "@type": "Offer",
                "name": "Premium Archive",
                "price": "99",
                "priceCurrency": "USD",
                "priceSpecification": {
                    "@type": "UnitPriceSpecification",
                    "price": "99",
                    "priceCurrency": "USD",
                    "unitCode": "ANN",
                },
            },
            {
                "@type": "Offer",
                "name": "Premium Pro",
                "price": "29",
                "priceCurrency": "USD",
                "priceSpecification": {
                    "@type": "UnitPriceSpecification",
                    "price": "29",
                    "priceCurrency": "USD",
                    "unitCode": "MON",
                },
            },
        ],
    }

    faq_entities = [
        {
            "@type": "Question",
            "name": item["q"],
            "acceptedAnswer": {"@type": "Answer", "text": item["a"]},
        }
        for item in (faq_catalog or {}).get("items", [])
        if item.get("q") and item.get("a")
    ]
    blocks = [_dump(organization), _dump(website), _dump(software)]
    if faq_entities:
        blocks.append(
            _dump(
                {
                    "@context": "https://schema.org",
                    "@type": "FAQPage",
                    "mainEntity": faq_entities,
                }
            )
        )
    return blocks


def _build_spark_bars(values, max_value, is_float=False):
    """Normalize a 24-hour metric list into responsive percentage bars."""
    seq = list(values or [])
    if not seq:
        seq = [0] * 24
    peak = float(max_value or 0)
    if peak <= 0:
        peak = max((float(v or 0) for v in seq), default=0.0)
    bars = []
    for raw in seq:
        val = float(raw or 0)
        if peak > 0 and val > 0:
            pct = max(12, min(100, int(round((val / peak) * 100))))
        else:
            pct = 8
        bars.append({"pct": pct, "active": val > 0})
    return bars


def build_bottom_catalog(statistics=None):
    """Return live What's New releases, Community Forum topics, Real-time Stats, and Footer links."""
    from apps.reader.models import Feature
    from apps.statistics.models import MFeedback
    from utils.story_functions import relative_date

    stats = statistics or {}

    def _compact_age(raw_age):
        text = (raw_age or "").strip().lower()
        if not text:
            return ""
        if "just now" in text or "second" in text:
            return "now"
        parts = text.split()
        if len(parts) >= 2 and parts[0].isdigit():
            unit = parts[1]
            if unit.startswith("min"):
                return f"{parts[0]}m"
            if unit.startswith("hour"):
                return f"{parts[0]}h"
            if unit.startswith("day"):
                return f"{parts[0]}d"
            if unit.startswith("week"):
                return f"{parts[0]}w"
            if unit.startswith("month"):
                return f"{parts[0]}mo"
            if unit.startswith("year"):
                return f"{parts[0]}y"
        return raw_age

    short_style_map = {
        "problem": "Problem",
        "updates": "Updates",
        "praise": "Praise",
        "idea": "Idea",
        "question": "Question",
    }

    import html as html_module
    import re

    from django.utils.html import strip_tags

    blog_home_url = "https://blog.newsblur.com"
    blog_post_anchor_re = re.compile(
        r"\s*<a\b([^>]*)>\s*read the blog post\.?\s*</a>\.?\s*$",
        re.IGNORECASE,
    )
    href_re = re.compile(r'\bhref=["\'](https?://[^"\']+)["\']', re.IGNORECASE)

    def _parse_feature_entry(raw_description):
        raw = (raw_description or "").strip()
        # welcome_content.py: prefer the trailing "Read the blog post" anchor href over earlier links in the summary.
        blog_match = blog_post_anchor_re.search(raw)
        blog_href = href_re.search(blog_match.group(1)) if blog_match else None
        if blog_href:
            url = html_module.unescape(blog_href.group(1))
        else:
            href_match = href_re.search(raw)
            url = html_module.unescape(href_match.group(1)) if href_match else blog_home_url
        # Strip trailing "Read the blog post." link so the whole row links cleanly without nested anchors.
        cleaned = raw[: blog_match.start()] if blog_match else raw
        text = " ".join(html_module.unescape(strip_tags(cleaned)).split())
        return text, url

    features = []
    try:
        for feat in Feature.objects.all()[:5]:
            text, url = _parse_feature_entry(feat.description)
            if not text:
                continue
            features.append(
                {
                    "short_date": feat.date.strftime("%b %d").replace(" 0", " ") if feat.date else "",
                    "text": text,
                    "url": url,
                }
            )
    except Exception:
        features = []

    if not features:
        features = [
            {
                "short_date": "Dec 19",
                "text": "New Reader Styles for Story Titles, Story Detail, and Feed List across every theme",
                "url": blog_home_url,
            },
            {
                "short_date": "Nov 28",
                "text": "Describe Feeds finds blogs and newsletters from a plain-English description",
                "url": blog_home_url,
            },
            {
                "short_date": "Oct 14",
                "text": "Daily Briefing, Ask AI, and Story Clustering live on Web, iOS, Mac, and Android",
                "url": blog_home_url,
            },
            {
                "short_date": "Sep 22",
                "text": "Web Feeds turn any website into a live feed even without RSS",
                "url": blog_home_url,
            },
            {
                "short_date": "Aug 9",
                "text": "Listen & Podcasts with natural read-aloud and sentence highlighting",
                "url": blog_home_url,
            },
        ]

    feedbacks = []
    try:
        for fb in MFeedback.all()[:5]:
            raw_age = relative_date(fb.date)
            style_key = (fb.style or "updates").lower()
            if style_key == "bug":
                style_key = "problem"
            feedbacks.append(
                {
                    "short_age": _compact_age(raw_age),
                    "style": style_key,
                    "short_style": short_style_map.get(style_key, style_key.title()),
                    "subject": fb.subject,
                    "url": fb.url,
                }
            )
    except Exception:
        feedbacks = []

    premium_users = int(stats.get("premium_users") or 0)
    standard_users = int(stats.get("standard_users") or 0)
    feeds_fetched = int(stats.get("feeds_fetched") or 0)
    total_sites_loaded = int(stats.get("total_sites_loaded") or 0)
    last_1_min = float(stats.get("last_1_min_time_taken") or 0.0)
    total_stories_shared = int(stats.get("total_stories_shared") or 0)

    kpis = [
        {"value": f"{premium_users:,}", "label": "Premium Users"},
        {"value": f"{standard_users:,}", "label": "Standard Users"},
        {"value": f"{feeds_fetched:,}", "label": "Feeds Fetched"},
    ]

    charts = [
        {
            "label": "Sites loaded",
            "value": f"{total_sites_loaded:,}",
            "unit": "",
            "bars": _build_spark_bars(stats.get("sites_loaded"), stats.get("max_sites_loaded")),
        },
        {
            "label": "Avg. load time",
            "value": f"{last_1_min:.2f}",
            "unit": "sec",
            "bars": _build_spark_bars(
                stats.get("avg_time_taken"), stats.get("max_avg_time_taken"), is_float=True
            ),
        },
        {
            "label": "Story Shared" if total_stories_shared == 1 else "Stories Shared",
            "value": f"{total_stories_shared:,}",
            "unit": "",
            "bars": _build_spark_bars(stats.get("stories_shared"), stats.get("max_stories_shared")),
        },
    ]

    footer_groups = [
        {
            "title": "Product",
            "links": [
                {"label": "Features", "url": _url("features"), "external": False},
                {"label": "Pricing", "url": _url("pricing"), "external": False},
                {"label": "Integrations", "url": _url("integrations"), "external": False},
                {"label": "FAQ", "url": _url("faq"), "external": False},
                {"label": "API", "url": _url("api"), "external": False},
            ],
        },
        {
            "title": "Apps & Info",
            "links": [
                {"label": "iOS", "url": _url("ios-static"), "external": False},
                {"label": "Mac", "url": _url("mac-static"), "external": False},
                {"label": "Android", "url": _url("android-static"), "external": False},
                {"label": "About", "url": _url("about"), "external": False},
                {"label": "Press", "url": _url("press"), "external": False},
            ],
        },
        {
            "title": "Community",
            "links": [
                {"label": "GitHub", "url": "https://github.com/samuelclay/NewsBlur", "external": True},
                {"label": "Support", "url": "https://forum.newsblur.com", "external": True},
                {"label": "The Blog", "url": "https://blog.newsblur.com", "external": True},
                {"label": "Privacy", "url": _url("privacy"), "external": False},
                {"label": "Terms", "url": _url("tos"), "external": False},
            ],
        },
    ]

    socials = [
        {
            "name": "GitHub",
            "url": "https://github.com/samuelclay/NewsBlur",
            "icon": "img/reader/github-mark.svg",
        },
        {"name": "X", "url": "https://x.com/newsblur", "icon": "img/welcome/x_favicon.png"},
        {
            "name": "Mastodon",
            "url": "https://mastodon.social/@newsblur",
            "icon": "img/welcome/mastodon_logo.svg",
        },
    ]

    return {
        "features": features,
        "feedbacks": feedbacks,
        "kpis": kpis,
        "charts": charts,
        "footer_groups": footer_groups,
        "socials": socials,
        "index_url": _url("index"),
        "forum_url": "https://forum.newsblur.com",
        "blog_url": "https://blog.newsblur.com",
    }


@lru_cache(maxsize=1)
def build_nav_catalog():
    """Return structured site-wide navigation data for the Full-Width Curtain and mobile drawer."""
    features_core = [
        {
            "name": "Intelligence Training",
            "desc": "Like, dislike, or hide by author, tag, title, text & AI",
            "url": _url("feature-intelligence-training"),
            "icon": "img/icons/nouns/train.svg",
            "accent": "green",
        },
        {
            "name": "Web Feeds",
            "desc": "Follow any website, even without an RSS feed",
            "url": _url("feature-web-feeds"),
            "icon": "img/icons/nouns/web-feed.svg",
            "accent": "purple",
        },
        {
            "name": "Daily Briefing",
            "desc": "Curated daily summaries of your top unread stories",
            "url": _url("feature-daily-briefing"),
            "icon": "img/icons/nouns/briefing.svg",
            "accent": "gold",
        },
        {
            "name": "Story Clustering",
            "desc": "Group duplicate coverage of the same story together",
            "url": _url("feature-story-clustering"),
            "icon": "img/icons/nouns/stack.svg",
            "accent": "indigo",
        },
        {
            "name": "Listen & Podcasts",
            "desc": "Natural read-aloud with sentence highlighting & podcasts",
            "url": _url("feature-listen"),
            "icon": "img/icons/nouns/listen.svg",
            "accent": "purple",
        },
        {
            "name": "Ask AI",
            "desc": "Summaries & questions with Claude, GPT, Gemini, and Grok",
            "url": _url("feature-ask-ai"),
            "icon": "img/icons/nouns/prompt.svg",
            "accent": "coral",
        },
        {
            "name": "Full-Text Search",
            "desc": "Instant search across every story, tag & saved article",
            "url": _url("feature-search"),
            "icon": "img/icons/nouns/search.svg",
            "accent": "teal",
        },
        {
            "name": "Forever Story Archive",
            "desc": "Every story kept and searchable with automatic backfill",
            "url": _url("feature-archive"),
            "icon": "img/icons/nouns/archive.svg",
            "accent": "orange",
        },
        {
            "name": "Email Newsletters",
            "desc": "Your own newsletter address turns senders into feeds",
            "url": _url("feature-newsletters"),
            "icon": "img/icons/nouns/email.svg",
            "accent": "pink",
        },
        {
            "name": "Native Apps",
            "desc": "Web, mobile web, iPhone, iPad, Mac & Android in sync",
            "url": _url("feature-native-apps"),
            "icon": "img/icons/nouns/dialog-goodies.svg",
            "accent": "blue",
        },
    ]

    features_compare = [
        {"name": "vs Readwise Reader", "url": _url("compare-readwise")},
        {"name": "vs Feedbin", "url": _url("compare-feedbin")},
        {"name": "vs The Old Reader", "url": _url("compare-the-old-reader")},
        {"name": "Feedly Alternative", "url": _url("alt-feedly")},
        {"name": "Inoreader Alternative", "url": _url("alt-inoreader")},
        {"name": "Google Reader Alt", "url": _url("alt-google-reader")},
        {"name": "Open Source Reader", "url": _url("alt-open-source")},
        {"name": "Self-Hosted Docker", "url": _url("alt-self-hosted")},
    ]

    features_categories = [
        {
            "key": "intelligence",
            "label": "Intelligence & AI",
            "items": [
                features_core[0],
                features_core[2],
                features_core[3],
                features_core[5],
                {
                    "name": "Reorganize with AI",
                    "desc": "Audit folders and group hundreds of feeds cleanly",
                    "url": _url("feature-reorganize"),
                    "icon": "img/icons/nouns/dialog-organize.svg",
                    "accent": "teal",
                },
                {
                    "name": "Discover & Describe",
                    "desc": "Find blogs and newsletters from a plain-English description",
                    "url": _url("feature-discover"),
                    "icon": "img/icons/nouns/discover.svg",
                    "accent": "blue",
                },
            ],
        },
        {
            "key": "sources",
            "label": "Sources & Feeds",
            "items": [
                features_core[1],
                features_core[8],
                {
                    "name": "Reddit & X Feeds",
                    "desc": "Follow subreddits, users & public X accounts chronologically",
                    "url": _url("feature-reddit-and-x"),
                    "icon": "img/icons/nouns/global-shares.svg",
                    "accent": "orange",
                },
                {
                    "name": "YouTube Channels",
                    "desc": "Watch channel videos with captions and mini player",
                    "url": _url("feature-youtube"),
                    "icon": "img/icons/nouns/youtube.svg",
                    "accent": "coral",
                },
                {
                    "name": "Import & Export OPML",
                    "desc": "Bring your sites and folders from any reader in seconds",
                    "url": _url("feature-import"),
                    "icon": "img/icons/nouns/dialog-import.svg",
                    "accent": "blue",
                },
                {
                    "name": "What Is RSS?",
                    "desc": "Plain-English guide to following sites without algorithms",
                    "url": _url("what-is-rss"),
                    "icon": "img/icons/nouns/book-open-text.svg",
                    "accent": "gold",
                },
            ],
        },
        {
            "key": "reading",
            "label": "Reading & Apps",
            "items": [
                features_core[4],
                features_core[6],
                features_core[7],
                features_core[9],
                {
                    "name": "Saved Stories & Tags",
                    "desc": "Bookmark stories, highlight passages & publish tag feeds",
                    "url": _url("feature-saved-stories"),
                    "icon": "img/icons/nouns/tag.svg",
                    "accent": "green",
                },
                {
                    "name": "MCP Server & CLI",
                    "desc": "Connect Claude, scripts & terminal workflows to your feeds",
                    "url": _url("feature-mcp"),
                    "icon": "img/icons/nouns/mcp-agent.svg",
                    "accent": "indigo",
                },
            ],
        },
        {
            "key": "compare",
            "label": "Compare & Switch",
            "items": [
                {
                    "name": "vs Readwise Reader",
                    "desc": "RSS depth vs read-it-later inbox",
                    "url": _url("compare-readwise"),
                    "icon": "img/icons/nouns/arrow-right.svg",
                    "accent": "gold",
                },
                {
                    "name": "vs Feedbin",
                    "desc": "Training, AI, Web Feeds & open source",
                    "url": _url("compare-feedbin"),
                    "icon": "img/icons/nouns/arrow-right.svg",
                    "accent": "blue",
                },
                {
                    "name": "vs The Old Reader",
                    "desc": "Active development across every screen",
                    "url": _url("compare-the-old-reader"),
                    "icon": "img/icons/nouns/arrow-right.svg",
                    "accent": "teal",
                },
                {
                    "name": "Feedly Alternative",
                    "desc": "Independent, reader-funded & no upsell bloat",
                    "url": _url("alt-feedly"),
                    "icon": "img/icons/nouns/arrow-right.svg",
                    "accent": "green",
                },
                {
                    "name": "Inoreader Alternative",
                    "desc": "Full archive, Listen & honest pricing",
                    "url": _url("alt-inoreader"),
                    "icon": "img/icons/nouns/arrow-right.svg",
                    "accent": "purple",
                },
                {
                    "name": "Self-Hosted & Open Source",
                    "desc": "MIT-licensed server & apps on GitHub",
                    "url": _url("alt-open-source"),
                    "icon": "img/icons/nouns/arrow-right.svg",
                    "accent": "orange",
                },
            ],
        },
    ]

    pricing_tiers = [
        {
            "key": "free",
            "name": "Free",
            "price": "$0",
            "cadence": " forever",
            "desc": "64 sites, real-time RSS, per-feed training, newsletters & all native apps",
            "highlight": "64 sites · 30-day Premium trial",
            "url": _url("pricing"),
        },
        {
            "key": "premium",
            "name": "Premium",
            "price": "$36",
            "cadence": "/year",
            "desc": "1,024 sites, full-text search, Text view, River of News & 5x faster updates",
            "highlight": "1,024 sites · Full-text search",
            "url": _url("pricing-premium"),
        },
        {
            "key": "archive",
            "name": "Premium Archive",
            "price": "$99",
            "cadence": "/year",
            "desc": "4,096 sites, forever archive, Ask AI, Daily Briefing, Listen, Web Feeds & Clustering",
            "highlight": "Most popular · All AI & Archive",
            "url": _url("pricing-archive"),
            "featured": True,
        },
        {
            "key": "pro",
            "name": "Premium Pro",
            "price": "$29",
            "cadence": "/mo",
            "desc": "10,000 sites, 5-15 min fetching, regex training, 10 hrs/wk Listen & OAuth apps",
            "highlight": "10,000 sites · 5-15 min refresh",
            "url": _url("pricing-pro"),
        },
    ]

    faq_sections = [
        {
            "name": "Getting Started",
            "desc": "What NewsBlur is, free tier, adding feeds & RSS basics",
            "url": _url("faq", "getting-started"),
            "icon": "img/icons/nouns/book-open-text.svg",
            "accent": "gold",
        },
        {
            "name": "Reading & Views",
            "desc": "Layouts, Text view, Listen audio & River of News",
            "url": _url("faq", "reading-and-views"),
            "icon": "img/icons/nouns/layout-magazine.svg",
            "accent": "blue",
        },
        {
            "name": "Intelligence Training",
            "desc": "Green Focus, Hide rules, full-text & regex classifiers",
            "url": _url("faq", "intelligence"),
            "icon": "img/icons/nouns/train.svg",
            "accent": "green",
        },
        {
            "name": "AI Features",
            "desc": "Ask AI, Daily Briefing, Describe Feeds & Story Clustering",
            "url": _url("faq", "ai"),
            "icon": "img/icons/nouns/prompt.svg",
            "accent": "coral",
        },
        {
            "name": "Search & Archive",
            "desc": "Full-text search, forever story history & backfill",
            "url": _url("faq", "search-archive"),
            "icon": "img/icons/nouns/archive.svg",
            "accent": "orange",
        },
        {
            "name": "Apps & Customization",
            "desc": "iPhone, iPad, Mac, Android, themes, languages & shortcuts",
            "url": _url("faq", "apps-customization"),
            "icon": "img/icons/nouns/dialog-goodies.svg",
            "accent": "purple",
        },
        {
            "name": "Integrations & API",
            "desc": "Notifications, MCP Server, CLI, OAuth & third-party apps",
            "url": _url("faq", "notifications-integrations"),
            "icon": "img/icons/nouns/mcp-agent.svg",
            "accent": "teal",
        },
        {
            "name": "Account & Billing",
            "desc": "Trials, cancellations, data export & self-hosting",
            "url": _url("faq", "troubleshooting"),
            "icon": "img/icons/nouns/dialog-account.svg",
            "accent": "slate",
        },
    ]

    faq_quick = [
        {
            "q": "Is NewsBlur free?",
            "a": "Free forever for 64 sites, plus a 30-day Premium trial.",
            "url": _url("faq", "faq-is-newsblur-free"),
        },
        {
            "q": "Is NewsBlur open source?",
            "a": "100% MIT open source across web, apps & server.",
            "url": _url("faq", "faq-is-newsblur-open-source"),
        },
        {
            "q": "Can I import from Feedly or Inoreader?",
            "a": "Yes. Drop in an OPML file and keep every folder.",
            "url": _url("feature-import"),
        },
        {
            "q": "What is RSS and how does it work?",
            "a": "Chronological feeds with zero algorithms or tracking.",
            "url": _url("what-is-rss"),
        },
    ]

    about_company = [
        {
            "name": "Our Story",
            "desc": "Started underground on the NYC A train in 2009",
            "url": _url("about", "the-story"),
            "icon": "img/icons/nouns/history.svg",
            "accent": "gold",
        },
        {
            "name": "Independent Maker",
            "desc": "Built by Samuel Clay and funded directly by readers",
            "url": _url("about", "the-team"),
            "icon": "img/icons/nouns/dialog-account.svg",
            "accent": "blue",
        },
        {
            "name": "100% Open Source",
            "desc": "MIT-licensed server, web reader, iOS, Mac & Android",
            "url": _url("alt-open-source"),
            "icon": "img/icons/nouns/cli-terminal.svg",
            "accent": "green",
        },
        {
            "name": "Press Kit",
            "desc": "Logos, screenshots, fast facts & media coverage",
            "url": _url("press"),
            "icon": "img/icons/nouns/writing.svg",
            "accent": "purple",
        },
        {
            "name": "Contact & Support",
            "desc": "Email support and direct answers from Samuel",
            "url": _url("contact"),
            "icon": "img/icons/nouns/email.svg",
            "accent": "teal",
        },
        {
            "name": "API & Integrations",
            "desc": "OAuth 2.0, MCP Server, CLI, IFTTT & third-party apps",
            "url": _url("api"),
            "icon": "img/icons/nouns/link.svg",
            "accent": "orange",
        },
    ]

    about_community = [
        {"name": "The NewsBlur Blog", "url": "https://blog.newsblur.com", "external": True},
        {"name": "Community Forum", "url": "https://forum.newsblur.com", "external": True},
        {"name": "GitHub (7,700+ stars)", "url": "https://github.com/samuelclay/NewsBlur", "external": True},
        {"name": "iOS, Mac & Android", "url": _url("feature-native-apps"), "external": False},
        {"name": "Privacy Policy", "url": _url("privacy"), "external": False},
        {"name": "Terms of Service", "url": _url("tos"), "external": False},
    ]

    return {
        "features_url": _url("features"),
        "pricing_url": _url("pricing"),
        "faq_url": _url("faq"),
        "about_url": _url("about"),
        "what_is_rss_url": _url("what-is-rss"),
        "import_url": _url("feature-import"),
        "features_core": features_core,
        "features_compare": features_compare,
        "features_categories": features_categories,
        "pricing_tiers": pricing_tiers,
        "faq_sections": faq_sections,
        "faq_quick": faq_quick,
        "about_company": about_company,
        "about_community": about_community,
    }
