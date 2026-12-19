"""Curated Starter Folders by field and Discover-powered Suggested Sites for team folders
(Step 21: Sources, Section 15)."""

import re

from apps.discover.models import PopularFeed
from apps.rss_feeds.models import Feed
from apps.team.folder_edits import create_team_folder
from apps.team.folders import TeamFolderTree
from apps.team.media_sources import detect_source_kind, get_or_create_feed_for_url
from apps.team.models import Team, TeamActivity, TeamFeed, TeamFolder
from apps.team.sites import add_team_site

STARTER_PACKS = [
    {
        "slug": "security_advisories",
        "title": "Security Advisories",
        "description": "Vulnerability alerts, threat intelligence, and incident response feeds.",
        "category": "Security",
        "sites": [
            {
                "title": "CISA Cybersecurity Advisories",
                "url": "https://www.cisa.gov/cybersecurity-advisories/all.xml",
                "description": "US CISA alerts, advisories, and ICS bulletins.",
            },
            {
                "title": "Krebs on Security",
                "url": "https://krebsonsecurity.com/feed/",
                "description": "In-depth security news and investigation.",
            },
            {
                "title": "Schneier on Security",
                "url": "https://www.schneier.com/feed/atom/",
                "description": "Cryptography, privacy, and security policy commentary.",
            },
            {
                "title": "Google Project Zero",
                "url": "https://googleprojectzero.blogspot.com/feeds/posts/default",
                "description": "Zero-day vulnerability research from Google.",
            },
            {
                "title": "BleepingComputer",
                "url": "https://www.bleepingcomputer.com/feed/",
                "description": "Breaking ransomware, breach, and patch coverage.",
            },
            {
                "title": "The Hacker News",
                "url": "https://feeds.feedburner.com/TheHackersNews",
                "description": "Daily cybersecurity news and vulnerability reports.",
            },
            {
                "title": "r/netsec",
                "url": "https://www.reddit.com/r/netsec/.rss",
                "description": "Technical network and information security community.",
            },
        ],
    },
    {
        "slug": "regulators",
        "title": "Regulators & Policy",
        "description": "Primary regulatory press releases, enforcement actions, and central bank announcements.",
        "category": "Policy",
        "sites": [
            {
                "title": "SEC Press Releases",
                "url": "https://www.sec.gov/news/pressreleases.rss",
                "description": "U.S. Securities and Exchange Commission announcements.",
            },
            {
                "title": "FTC Press Releases",
                "url": "https://www.ftc.gov/feeds/press-release.xml",
                "description": "Federal Trade Commission antitrust and consumer protection news.",
            },
            {
                "title": "Federal Reserve Press Releases",
                "url": "https://www.federalreserve.gov/feeds/press_all.xml",
                "description": "Monetary policy and banking supervision announcements.",
            },
            {
                "title": "CFPB Newsroom",
                "url": "https://www.consumerfinance.gov/about-us/newsroom/feed/",
                "description": "Consumer Financial Protection Bureau updates.",
            },
            {
                "title": "FCC Headlines",
                "url": "https://www.fcc.gov/news-events/headlines/rss",
                "description": "Federal Communications Commission policy and rulings.",
            },
            {
                "title": "European Commission Press",
                "url": "https://ec.europa.eu/commission/presscorner/api/rss?language=en",
                "description": "EU regulatory, competition, and digital policy news.",
            },
        ],
    },
    {
        "slug": "tech_press",
        "title": "Tech Press",
        "description": "Leading technology reporting, product launches, and industry analysis.",
        "category": "Technology",
        "sites": [
            {
                "title": "Ars Technica",
                "url": "https://feeds.arstechnica.com/arstechnica/index",
                "description": "Deep technical journalism across hardware, software, and policy.",
            },
            {
                "title": "The Verge",
                "url": "https://www.theverge.com/rss/index.xml",
                "description": "Consumer tech, platforms, and digital culture.",
            },
            {
                "title": "TechCrunch",
                "url": "https://techcrunch.com/feed/",
                "description": "Startups, venture funding, and product launches.",
            },
            {
                "title": "WIRED",
                "url": "https://www.wired.com/feed/rss",
                "description": "Technology, science, business, and security reporting.",
            },
            {
                "title": "404 Media",
                "url": "https://www.404media.co/rss/",
                "description": "Independent investigative journalism on tech and security.",
            },
            {
                "title": "Hacker News Frontpage",
                "url": "https://hnrss.org/frontpage",
                "description": "Top stories discussed by developers and founders.",
            },
        ],
    },
    {
        "slug": "ai_engineering",
        "title": "AI & Engineering",
        "description": "Frontier AI lab announcements, systems engineering blogs, and developer tooling.",
        "category": "AI & Engineering",
        "sites": [
            {
                "title": "OpenAI News",
                "url": "https://openai.com/news/rss.xml",
                "description": "Research and product announcements from OpenAI.",
            },
            {
                "title": "Google DeepMind Blog",
                "url": "https://deepmind.google/blog/rss.xml",
                "description": "AI research papers and breakthroughs.",
            },
            {
                "title": "Simon Willison's Weblog",
                "url": "https://simonwillison.net/atom/everything/",
                "description": "Daily practical AI engineering, LLM tools, and Python notes.",
            },
            {
                "title": "The Pragmatic Engineer",
                "url": "https://newsletter.pragmaticengineer.com/feed",
                "description": "Software engineering leadership and industry trends.",
            },
            {
                "title": "Lobsters",
                "url": "https://lobste.rs/rss",
                "description": "Computing-focused link aggregator and technical discussions.",
            },
            {
                "title": "InfoQ",
                "url": "https://feed.infoq.com/",
                "description": "Software architecture, cloud, and engineering practices.",
            },
        ],
    },
    {
        "slug": "finance_markets",
        "title": "Finance & Markets",
        "description": "Global market coverage, macroeconomics, and corporate finance commentary.",
        "category": "Finance",
        "sites": [
            {
                "title": "Financial Times — Markets",
                "url": "https://www.ft.com/markets?format=rss",
                "description": "Global equities, bonds, commodities, and currencies.",
            },
            {
                "title": "Bloomberg Markets",
                "url": "https://feeds.bloomberg.com/markets/news.rss",
                "description": "Breaking financial market news and data.",
            },
            {
                "title": "Marginal Revolution",
                "url": "https://marginalrevolution.com/feed",
                "description": "Economics, policy, and global market commentary.",
            },
            {
                "title": "Calculated Risk",
                "url": "https://www.calculatedriskblog.com/feeds/posts/default",
                "description": "Housing, macroeconomics, and economic indicators.",
            },
            {
                "title": "Seeking Alpha Market News",
                "url": "https://seekingalpha.com/market_currents.xml",
                "description": "Real-time earnings and corporate market movers.",
            },
        ],
    },
]

STARTER_PACKS_BY_SLUG = {p["slug"]: p for p in STARTER_PACKS}


def list_starter_packs():
    return [
        {
            "slug": p["slug"],
            "title": p["title"],
            "description": p["description"],
            "category": p["category"],
            "site_count": len(p["sites"]),
            "sites": [
                {
                    "title": s["title"],
                    "url": s["url"],
                    "description": s["description"],
                    "source_kind": detect_source_kind(s["url"], s["title"]),
                }
                for s in p["sites"]
            ],
        }
        for p in STARTER_PACKS
    ]


def install_starter_pack(member, pack_slug, parent_folder_id=None, folder_title="", feed_urls=None):
    """Create a starter folder (or reuse existing folder of same name) and subscribe its curated sites."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    pack = STARTER_PACKS_BY_SLUG.get((pack_slug or "").strip().lower())
    if not pack:
        return None, "not_found"

    tree = TeamFolderTree(member.team)
    parent_id = None
    if parent_folder_id not in (None, ""):
        try:
            pid = int(parent_folder_id)
        except (TypeError, ValueError):
            return None, "not_found"
        if pid not in tree.folders:
            return None, "not_found"
        parent_id = pid

    title = " ".join((folder_title or pack["title"]).split())[:64]
    parent_folder = (
        TeamFolder.objects.filter(team_id=member.team_id, pk=parent_id).first()
        if parent_id
        else TeamFolder.root_of(member.team)
    )
    folder = TeamFolder.objects.filter(
        team_id=member.team_id, parent_id=parent_folder.pk, title__iexact=title
    ).first()
    if not folder:
        folder, err = create_team_folder(member, parent_folder.pk, title)
        if err:
            return None, err

    allowed_urls = set(feed_urls) if feed_urls else None
    added = []
    for site in pack["sites"]:
        if allowed_urls is not None and site["url"] not in allowed_urls:
            continue
        feed = get_or_create_feed_for_url(site["url"], title=site["title"])
        reason = add_team_site(member, folder, feed)
        if not reason:
            added.append({"feed_id": feed.pk, "title": feed.feed_title or site["title"], "url": site["url"]})

    TeamActivity.log(
        member.team,
        member.user,
        "starter_folder_installed",
        pack_slug=pack["slug"],
        folder_id=folder.pk,
        folder_title=folder.title,
        added_count=len(added),
    )
    return {
        "pack_slug": pack["slug"],
        "folder_id": folder.pk,
        "folder_title": folder.title,
        "added_count": len(added),
        "feeds": added,
    }, None


def _tokens(text):
    return {
        tok
        for tok in re.findall(r"[a-z0-9]{3,}", (text or "").lower())
        if tok
        not in {
            "the",
            "and",
            "for",
            "with",
            "from",
            "news",
            "blog",
            "feed",
            "rss",
            "http",
            "https",
            "www",
            "com",
            "org",
            "xml",
        }
    }


def suggest_sites_for_folder(member, folder_id, limit=12):
    """Suggest relevant sites for a team folder based on the feeds already in it, using NewsBlur's PopularFeed
    catalog plus curated starter packs, excluding feeds already in the folder."""
    tree = TeamFolderTree(member.team)
    try:
        fid = int(folder_id)
    except (TypeError, ValueError):
        return None, "not_found"
    if fid not in tree.folders:
        return None, "not_found"

    folder_title = (tree.folders[fid].get("title") or "").strip()
    existing_ids = list(
        TeamFeed.objects.filter(team_id=member.team_id, team_folder_id=fid).values_list("feed_id", flat=True)
    )
    existing_feeds = list(Feed.objects.filter(pk__in=existing_ids))
    existing_urls = {(f.feed_address or "").strip().lower() for f in existing_feeds}
    existing_id_set = set(existing_ids)

    seed_tokens = _tokens(folder_title)
    for f in existing_feeds:
        seed_tokens |= _tokens(f.feed_title)
        seed_tokens |= _tokens(f.feed_address)

    # Match categories from PopularFeed rows whose feed_id or URL is already in this folder.
    matched_categories = set(
        PopularFeed.objects.filter(is_active=True, feed_id__in=existing_id_set).values_list(
            "category", flat=True
        )
    )
    if existing_urls:
        matched_categories |= set(
            PopularFeed.objects.filter(is_active=True, feed_url__in=list(existing_urls)).values_list(
                "category", flat=True
            )
        )

    candidates = []
    seen_urls = set(existing_urls)

    # 1. Pull same-category PopularFeed entries first (highest relevance).
    if matched_categories:
        for pf in PopularFeed.objects.filter(is_active=True, category__in=matched_categories).order_by(
            "-subscriber_count"
        )[:40]:
            u_low = (pf.feed_url or "").strip().lower()
            if not u_low or u_low in seen_urls or (pf.feed_id and pf.feed_id in existing_id_set):
                continue
            seen_urls.add(u_low)
            candidates.append(
                (
                    100 + min(50, (pf.subscriber_count or 0) // 100),
                    {
                        "title": pf.title,
                        "url": pf.feed_url,
                        "description": pf.description or "",
                        "category": pf.category,
                        "source_kind": pf.feed_type or detect_source_kind(pf.feed_url, pf.title),
                        "reason": "Matches %s sources in %s" % (pf.category, folder_title or "this folder"),
                    },
                )
            )

    # 2. Score remaining PopularFeed and Starter Pack sites by token overlap with the folder's title & feeds.
    for pack in STARTER_PACKS:
        pack_tokens = _tokens(pack["title"] + " " + pack["description"] + " " + pack["category"])
        for site in pack["sites"]:
            u_low = site["url"].strip().lower()
            if u_low in seen_urls:
                continue
            site_tokens = pack_tokens | _tokens(site["title"] + " " + site["description"])
            overlap = len(seed_tokens & site_tokens)
            if overlap > 0 or not candidates:
                seen_urls.add(u_low)
                reason = (
                    "Similar to %s (%s)" % (folder_title or "your folder", pack["title"])
                    if overlap > 0
                    else "Popular %s source" % pack["title"]
                )
                candidates.append(
                    (
                        overlap * 25 + 10,
                        {
                            "title": site["title"],
                            "url": site["url"],
                            "description": site["description"],
                            "category": pack["category"],
                            "source_kind": detect_source_kind(site["url"], site["title"]),
                            "reason": reason,
                        },
                    )
                )

    candidates.sort(key=lambda item: item[0], reverse=True)
    return {
        "folder_id": fid,
        "folder_title": folder_title,
        "suggestions": [item[1] for item in candidates[: max(1, min(25, int(limit or 12)))]],
    }, None
