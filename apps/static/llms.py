"""Dynamic /llms.txt and /llms-full.txt generators for Answer Engine Optimization (apps/static/llms.py).

Generates concise (/llms.txt) and complete (/llms-full.txt) plain-Markdown references directly from
apps/static/manual.py, apps/static/manual_copy.py, and templates/static/faq.yml so AI agents and answer
engines always see current URLs, pricing, features, MCP/CLI setup, and Q&As without manual drift.
"""

import html
import re

from django.conf import settings
from django.utils import translation
from django.utils.html import strip_tags

from apps.static import manual

_llms_cache = {}


def _plain(text):
    return re.sub(r"\s+", " ", html.unescape(strip_tags(str(text or "")))).strip()


def _header_lines():
    return [
        "# NewsBlur",
        "",
        (
            "> NewsBlur is an independent, open-source (MIT) personal RSS and news reader built by "
            "Samuel Clay since 2009. Follow RSS and Atom feeds, websites without RSS (Web Feeds), "
            "email newsletters, YouTube channels, Reddit, X (Twitter), and podcasts on the web, "
            "Mobile Web, iPhone, iPad, Mac, and Android."
        ),
        "",
        "## Key Facts",
        "",
        "- Official website: https://www.newsblur.com",
        "- Founder & operator: Samuel Clay (independent, reader-funded, zero ads, running since 2009)",
        "- License & source code: MIT License — https://github.com/samuelclay/NewsBlur (self-hostable via Docker Compose)",
        "- Current release: NewsBlur 18 (December 2026) across Web, Mobile Web, iPhone, iPad, Mac, and Android",
        "- Interface languages: 21 languages with full right-to-left (Arabic, Hebrew) support",
        "- Free plan: Up to 64 sites free forever, plus a 30-day free Premium trial (no credit card required)",
        "- Premium ($36/year): Up to 1,024 sites, 5x faster updates, River of News, full-text search, Text view, saved story tags with RSS feeds, notifications, 10 credits/month",
        "- Premium Archive ($99/year): Up to 4,096 sites, every story archived and searchable forever with back-fill, Ask AI (100 questions/day with Claude, GPT, Gemini, or Grok), Daily Briefing, Web Feeds (follow any site without RSS), Listen (1 hr/month read-aloud), Story Clustering across all feeds, Describe Feeds, Reorganize with AI, hosted MCP server & CLI, 100 credits/month",
        "- Premium Archive Extra ($159/year): Everything in Premium Archive plus 10 hours/month of Listen",
        "- Premium Pro ($29/month): Up to 10,000 sites fetched every 5 to 15 minutes, regex classifiers, 10 hours/week of Listen, 1,000 credits/month, self-serve OAuth app registration, priority support",
        "- Third-party app sync (free on every plan): Reeder, NetNewsWire, Unread, ReadKit, Fiery Feeds, lire via open REST API",
        "- AI Agent MCP server: https://newsblur.com/mcp/ (28 tools, OAuth 2.0, works with Claude, Codex, Cursor, Windsurf)",
        "- CLI tool & Agent Skill: `uv pip install newsblur-cli` (25 commands, `--json`, readonly mode) and `npx skills add samuelclay/newsblur-cli-skill`",
        "- Full documentation in a single Markdown file: https://www.newsblur.com/llms-full.txt",
        "",
    ]


def render_llms_txt() -> str:
    """Render the concise /llms.txt directory following the llmstxt.org convention."""
    if "short" in _llms_cache and not settings.DEBUG:
        return _llms_cache["short"]

    with translation.override("en"):
        lines = _header_lines()
        for group in manual.GROUPS:
            lines.append(f"## {group.label}")
            lines.append("")
            for page in group.pages:
                url = f"{manual.SITE_ROOT}{page.url}"
                desc = _plain(page.description) if page.description else ""
                title = _plain(page.title) if page.title else str(page.label)
                if desc:
                    lines.append(f"- [{title}]({url}): {desc}")
                else:
                    lines.append(f"- [{title}]({url})")
            lines.append("")

        lines.extend(
            [
                "## Blog, Community & Sitemaps",
                "",
                "- [The NewsBlur Blog](https://blog.newsblur.com/): Release notes, engineering deep dives, and product launches",
                "- [NewsBlur Support Forum](https://forum.newsblur.com/): Community discussions, feature requests, and troubleshooting",
                "- [NewsBlur on GitHub](https://github.com/samuelclay/NewsBlur): Open-source server, web, iOS, macOS, Android, MCP, and CLI code (MIT)",
                "- [XML Sitemap](https://www.newsblur.com/sitemap.xml): Canonical public pages",
                "- [Full Markdown Knowledge Base](https://www.newsblur.com/llms-full.txt): Complete pricing, comparisons, MCP/CLI instructions, and all FAQs",
                "",
            ]
        )
        content = "\n".join(lines)

    _llms_cache["short"] = content
    return content


def render_llms_full_txt(faq_data=None) -> str:
    """Render the complete /llms-full.txt reference including plans, comparisons, MCP/CLI, and all Q&As."""
    use_cache = faq_data is None
    if use_cache and "full" in _llms_cache and not settings.DEBUG:
        return _llms_cache["full"]

    if use_cache:
        from apps.static.views import _load_faq_data

        faq_data = _load_faq_data()

    with translation.override("en"):
        lines = _header_lines()
        lines.extend(
            [
                "## Plans & Pricing Comparison",
                "",
                "| Plan | Price | Sites | Key Features |",
                "| --- | --- | ---: | --- |",
                "| Free | $0 | 64 | RSS, Reddit, YouTube, email newsletters, podcasts, basic training (Like/Dislike/Hide), saved stories, blurblog, all native apps, 30-day Premium trial |",
                "| Premium | $36/year | 1,024 | Up to 5x faster updates, River of News, full-text search, Text view, saved story tags + RSS feeds, URL & natural language classifiers (10 credits/mo), notifications, custom shortcuts |",
                "| Premium Archive | $99/year | 4,096 | Everything in Premium + permanent story archive & back-fill, Ask AI (100/day), Daily Briefing, Web Feeds (sites without RSS), Listen (1 hr/mo), Story Clustering, Describe Feeds, Reorganize with AI, MCP server & CLI, global/folder/full-text training, 100 credits/mo |",
                "| Premium Archive Extra | $159/year | 4,096 | Everything in Premium Archive + 10 hours/month of Listen read-aloud |",
                "| Premium Pro | $29/month | 10,000 | Everything in Archive + every feed fetched every 5-15 minutes, regex classifiers, 10 hours/week of Listen, 1,000 credits/mo, self-serve OAuth apps, priority support |",
                "",
                "## How NewsBlur Compares to Other Readers",
                "",
                "- **vs Feedly** (https://www.newsblur.com/alternative/feedly): NewsBlur lets you train feeds directly (not an opaque algorithm), costs half as much ($36/yr vs $72/yr Pro; $99/yr vs $144/yr Pro+), includes a native Mac app, Listen read-aloud, and is MIT open source.",
                "- **vs Feedbin** (https://www.newsblur.com/compare/feedbin): Both are independent and MIT open source. NewsBlur adds a free tier (64 sites), lower standard price ($36/yr vs $70/yr), intelligence training, Listen, Ask AI, Web Feeds, and official Mac & Android apps.",
                "- **vs Inoreader** (https://www.newsblur.com/alternative/inoreader): NewsBlur offers lower standard pricing ($36/yr vs $90/yr Pro), MIT open-source code, a native Mac app, choice of 4 AI models, Listen, and a hosted 28-tool MCP server.",
                "- **vs Readwise Reader** (https://www.newsblur.com/compare/readwise-reader): NewsBlur is built for high-volume RSS, newsletters, YouTube, Reddit, and podcasts starting free or $36/yr (vs $96/yr with no free plan). Readwise Reader focuses on PDFs, EPUBs, and spaced-repetition review; both work together via IFTTT, Zapier, and tag RSS feeds.",
                "- **vs Flipboard & Google News** (https://www.newsblur.com/alternative/flipboard-and-google-news): NewsBlur offers visual Magazine and Grid layouts without ads or algorithmic feeds, plus Saved Searches and per-classifier notifications to replace Google News Alerts.",
                "- **vs FreshRSS, Miniflux & Tiny Tiny RSS** (https://www.newsblur.com/alternative/open-source-rss-reader): All are open source. FreshRSS (~256 MB RAM) and Miniflux (~128 MB RAM) are lighter to self-host, while NewsBlur provides an official hosted service with a free tier, official iOS/Mac/Android apps, training, Listen, AI, Web Feeds, MCP, and CLI under MIT.",
                "- **With Reeder & NetNewsWire** (https://www.newsblur.com/integrations): Both sync directly with NewsBlur's open REST API on every plan including Free.",
                "",
                "## Connecting AI Agents (MCP Server & CLI)",
                "",
                "- Hosted MCP endpoint: `https://newsblur.com/mcp/` (OAuth 2.0, 28 tools for reading, saving, searching Reading Archive, training classifiers, notifications, trending stories, and subscriptions; requires Premium Archive or Premium Pro).",
                "- Claude Code setup: `claude mcp add --transport http newsblur https://newsblur.com/mcp/`",
                "- CLI installation: `uv pip install newsblur-cli` or `pip install newsblur-cli`",
                "- CLI readonly safety mode: `newsblur auth readonly --on` blocks all write operations for autonomous agents.",
                "- Agent skill: `npx skills add samuelclay/newsblur-cli-skill`",
                "",
                "## Public Pages & Frequently Asked Questions",
                "",
            ]
        )

        for group in manual.GROUPS:
            for page in group.pages:
                if page.url_name in ("privacy", "tos"):
                    continue
                url = f"{manual.SITE_ROOT}{page.url}"
                title = _plain(page.title) if page.title else str(page.label)
                desc = _plain(page.description) if page.description else ""
                lines.append(f"### {title}")
                lines.append(f"URL: {url}")
                if desc:
                    lines.append(desc)
                lines.append("")
                for question, answer in page.faq:
                    lines.append(f"**Q: {_plain(question)}**")
                    lines.append(f"A: {_plain(answer)}")
                    lines.append("")

        if faq_data and faq_data.get("sections"):
            lines.append("## General NewsBlur FAQ (https://www.newsblur.com/faq)")
            lines.append("")
            for section in faq_data["sections"]:
                sec_title = _plain(section.get("title"))
                if sec_title:
                    lines.append(f"### {sec_title}")
                    lines.append("")
                for item in section.get("items", []):
                    q = _plain(item.get("question"))
                    a = _plain(item.get("answer"))
                    if q and a:
                        lines.append(f"**Q: {q}**")
                        lines.append(f"A: {a}")
                        lines.append("")

        content = "\n".join(lines)

    if use_cache:
        _llms_cache["full"] = content
    return content
