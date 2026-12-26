"""apps/timeless/taxonomy.py: Canonical themes, format shortcuts, style tags, and Flaneur subject map.

Single source of truth shared by the ingestion pipeline, Claude Haiku batch
tagger, Elasticsearch filter builder, API responses, and sidebar navigation on
Web, iOS, and Android.
"""

THEMES = [
    {
        "slug": "ai",
        "name": "AI",
        "description": "Language models, agents, interpretability, safety, and robotics",
        "region_id": 0,
        "kind_id": 5,
    },
    {
        "slug": "computing",
        "name": "Computing & Math",
        "description": "Systems, programming, databases, cryptography, math, and engineering",
        "region_id": 1,
        "kind_id": 6,
    },
    {
        "slug": "science",
        "name": "Science & Nature",
        "description": "Biology, physics, neuroscience, medicine, climate, energy, and space",
        "region_id": 2,
        "kind_id": 0,
    },
    {
        "slug": "society",
        "name": "Society & History",
        "description": "History, philosophy, cities, institutions, policy, and ethics",
        "region_id": 3,
        "kind_id": 4,
    },
    {
        "slug": "life",
        "name": "Life & Mind",
        "description": "Psychology, learning, personal essays, creativity, and rationality",
        "region_id": 4,
        "kind_id": 2,
    },
    {
        "slug": "culture",
        "name": "Culture & Arts",
        "description": "Writing, literature, music, film, architecture, food, and games",
        "region_id": 5,
        "kind_id": 1,
    },
    {
        "slug": "design",
        "name": "Design & Internet",
        "description": "Interface design, typography, tools for thought, and indie web",
        "region_id": 6,
        "kind_id": 3,
    },
    {
        "slug": "business",
        "name": "Business & Economics",
        "description": "Startups, economics, investing, management, careers, and strategy",
        "region_id": 7,
        "kind_id": 7,
    },
]

THEME_BY_SLUG = {t["slug"]: t for t in THEMES}
THEME_SLUGS = [t["slug"] for t in THEMES]
THEME_KIND_TO_SLUG = {t["kind_id"]: t["slug"] for t in THEMES}
THEME_NAME_TO_SLUG = {t["name"].lower(): t["slug"] for t in THEMES}

# Sidebar format/mood shortcuts rendered alongside broad themes under Timeless Reads.
FORMAT_SHORTCUTS = [
    {
        "slug": "deep-dives",
        "name": "Deep Dives",
        "description": "Substantial essays and long-form investigations worth settling into",
        "style_tags": ["Deep Dive", "Research"],
        "min_minutes": 12,
        "max_minutes": None,
    },
    {
        "slug": "personal-essays",
        "name": "Personal Essays",
        "description": "Firsthand reflections, letters, and thoughtful narratives",
        "style_tags": ["Personal Essay", "Firsthand"],
        "min_minutes": None,
        "max_minutes": None,
    },
    {
        "slug": "short-reads",
        "name": "Short Reads",
        "description": "Sharp, timeless pieces you can finish in five minutes",
        "style_tags": [],
        "min_minutes": 1,
        "max_minutes": 5,
    },
]

FORMAT_BY_SLUG = {f["slug"]: f for f in FORMAT_SHORTCUTS}
FORMAT_SLUGS = [f["slug"] for f in FORMAT_SHORTCUTS]

STYLE_TAGS = [
    "Deep Dive",
    "Personal Essay",
    "Firsthand",
    "Contrarian",
    "Craft",
    "Historical",
    "Profiles",
    "Research",
    "Tutorial",
    "Manifesto",
]
STYLE_TAG_LOOKUP = {tag.lower(): tag for tag in STYLE_TAGS}

# Starter interest pills shown in the Timeless Reads filter bar (boost or mute).
STARTER_PILLS = [
    "AI",
    "AI Safety",
    "Systems",
    "Programming",
    "Math",
    "Biology",
    "Physics",
    "Startups",
    "Economics",
    "Design",
    "Writing",
    "History",
    "Philosophy",
    "Psychology",
    "Cities",
    "Institutions",
    "Internet Culture",
    "Learning",
    "Firsthand",
    "Deep Dive",
    "Personal Essay",
    "Contrarian",
    "Research",
    "Craft",
]

READING_TIME_BUCKETS = {
    "all": (None, None),
    "short": (1, 5),
    "medium": (6, 15),
    "long": (16, None),
}

# Exact 140-subject table aligned with flaneur.sdan.io's public index subject IDs (0..139).
# Each entry is (subject_name, theme_slug).
FLANEUR_SUBJECTS = [
    # 0..15
    ("Language Models", "ai"),
    ("AI Agents", "ai"),
    ("AI Coding", "ai"),
    ("AI Products", "ai"),
    ("AI Safety", "ai"),
    ("Interpretability", "ai"),
    ("AI Policy", "ai"),
    ("AI and Work", "ai"),
    ("AI and Culture", "ai"),
    ("Machine Learning", "ai"),
    ("Reinforcement Learning", "ai"),
    ("Computer Vision", "ai"),
    ("Robotics", "ai"),
    ("AI Systems", "ai"),
    ("Chips", "computing"),
    ("AI for Science", "ai"),
    # 16..31
    ("Programming", "computing"),
    ("Web Development", "computing"),
    ("Databases", "computing"),
    ("Computer Systems", "computing"),
    ("Infrastructure", "computing"),
    ("Open Source", "computing"),
    ("Security", "computing"),
    ("Cryptography", "computing"),
    ("Crypto", "computing"),
    ("Algorithms", "computing"),
    ("Mathematics", "computing"),
    ("Statistics", "computing"),
    ("Search Engines", "computing"),
    ("Quantum", "computing"),
    ("Computing History", "computing"),
    ("Engineering", "computing"),
    # 32..43
    ("Interface Design", "design"),
    ("Design", "design"),
    ("Graphic Design", "design"),
    ("Typography", "design"),
    ("Tools for Thought", "design"),
    ("Note-Taking", "design"),
    ("Internet Culture", "design"),
    ("Social Media", "design"),
    ("Personal Sites", "design"),
    ("Creative Coding", "design"),
    ("Virtual Reality", "design"),
    ("Product Management", "design"),
    # 44..58
    ("Startups", "business"),
    ("Venture Capital", "business"),
    ("Investing", "business"),
    ("Economics", "business"),
    ("Marketing", "business"),
    ("Management", "business"),
    ("Careers", "business"),
    ("Work", "business"),
    ("Money", "business"),
    ("Founders", "business"),
    ("Tech Industry", "business"),
    ("Industry", "business"),
    ("Shopping", "business"),
    ("Grants and Fellowships", "business"),
    ("Game Theory", "business"),
    # 59..77
    ("Life Advice", "life"),
    ("Productivity", "life"),
    ("Learning", "life"),
    ("Friendship", "life"),
    ("Love", "life"),
    ("Family", "life"),
    ("Grief", "life"),
    ("Mental Health", "life"),
    ("Emotions", "life"),
    ("Personal Essays", "life"),
    ("Meditation", "life"),
    ("Ambition", "life"),
    ("Rationality", "life"),
    ("Psychology", "life"),
    ("Communication", "life"),
    ("Creativity", "life"),
    ("College", "life"),
    ("Community", "life"),
    ("Gender", "life"),
    # 78..94
    ("Writing", "culture"),
    ("Reading", "culture"),
    ("Fiction", "culture"),
    ("Poetry", "culture"),
    ("Music", "culture"),
    ("Film and TV", "culture"),
    ("Art", "culture"),
    ("Photography", "culture"),
    ("Architecture", "culture"),
    ("Fashion", "culture"),
    ("Food", "culture"),
    ("Travel", "culture"),
    ("Sports", "culture"),
    ("Games", "culture"),
    ("Taste", "culture"),
    ("Pop Culture", "culture"),
    ("Language", "culture"),
    # 95..117
    ("Politics", "society"),
    ("Public Policy", "society"),
    ("Law", "society"),
    ("Privacy", "society"),
    ("History", "society"),
    ("Philosophy", "society"),
    ("Ethics", "society"),
    ("Religion", "society"),
    ("Education", "society"),
    ("Cities", "society"),
    ("Housing", "society"),
    ("War", "society"),
    ("China", "society"),
    ("Immigration", "society"),
    ("Race", "society"),
    ("Crime", "society"),
    ("Journalism", "society"),
    ("Progress", "society"),
    ("Giving", "society"),
    ("Tech and Society", "society"),
    ("Social Theory", "society"),
    ("Inequality", "society"),
    ("The Future", "society"),
    # 118..139
    ("Biology", "science"),
    ("Genetics", "science"),
    ("Biotech", "science"),
    ("Neuroscience", "science"),
    ("Brain Interfaces", "science"),
    ("Consciousness", "science"),
    ("Medicine", "science"),
    ("Health Care", "science"),
    ("Longevity", "science"),
    ("Health", "science"),
    ("Drugs", "science"),
    ("Pandemics", "science"),
    ("Evolution", "science"),
    ("Nature", "science"),
    ("Farming", "science"),
    ("Climate", "science"),
    ("Energy", "science"),
    ("Space", "science"),
    ("Physics", "science"),
    ("Chemistry", "science"),
    ("Research", "science"),
    ("Complex Systems", "science"),
]

SUBJECT_NAME_TO_ID = {name.lower(): idx for idx, (name, _) in enumerate(FLANEUR_SUBJECTS)}


def subject_to_theme_and_name(subject_id):
    """Map a Flaneur subject ID (0..139) to (theme_slug, subject_name) or (None, None)."""
    if subject_id is None:
        return None, None
    try:
        idx = int(subject_id)
    except (TypeError, ValueError):
        return None, None
    if 0 <= idx < len(FLANEUR_SUBJECTS):
        name, theme = FLANEUR_SUBJECTS[idx]
        return theme, name
    return None, None


def match_exact_theme(value):
    """Return canonical theme slug ONLY for explicit theme slugs or display names (never subtopics)."""
    if not value:
        return None
    cleaned = str(value).strip().lower()
    if cleaned in THEME_BY_SLUG:
        return cleaned
    if cleaned in THEME_NAME_TO_SLUG:
        return THEME_NAME_TO_SLUG[cleaned]
    return None


def normalize_theme(value):
    """Normalize a theme slug or display name into one of THEME_SLUGS, or None."""
    if not value:
        return None
    cleaned = str(value).strip().lower()
    if cleaned in THEME_BY_SLUG:
        return cleaned
    if cleaned in THEME_NAME_TO_SLUG:
        return THEME_NAME_TO_SLUG[cleaned]
    if cleaned in SUBJECT_NAME_TO_ID:
        return FLANEUR_SUBJECTS[SUBJECT_NAME_TO_ID[cleaned]][1]
    # Soft aliases produced occasionally by LLMs or user filters
    aliases = {
        "artificial intelligence": "ai",
        "machine learning": "ai",
        "tech": "computing",
        "technology": "computing",
        "computer science": "computing",
        "math": "computing",
        "software": "computing",
        "systems": "computing",
        "science": "science",
        "nature": "science",
        "society": "society",
        "history": "society",
        "philosophy": "society",
        "politics": "society",
        "life": "life",
        "mind": "life",
        "psychology": "life",
        "personal": "life",
        "culture": "culture",
        "arts": "culture",
        "literature": "culture",
        "design": "design",
        "internet": "design",
        "business": "business",
        "economics": "business",
        "startups": "business",
    }
    return aliases.get(cleaned)


def normalize_style_tags(tags):
    """Return deduplicated canonical style tags from an arbitrary sequence."""
    if not tags:
        return []
    out = []
    seen = set()
    for raw in tags:
        if not raw:
            continue
        cleaned = str(raw).strip()
        canon = STYLE_TAG_LOOKUP.get(cleaned.lower())
        if canon and canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out


def theme_region_id(theme_slug):
    theme = THEME_BY_SLUG.get(theme_slug)
    return theme["region_id"] if theme else 0


def topic_id_for_subtopics(subtopics, theme_slug=None):
    """Pick a stable integer topic_id (0..139) from subtopics or hash fallback."""
    for sub in subtopics or []:
        idx = SUBJECT_NAME_TO_ID.get(str(sub).strip().lower())
        if idx is not None:
            return idx
    if theme_slug and theme_slug in THEME_BY_SLUG:
        return 140 + THEME_BY_SLUG[theme_slug]["region_id"]
    return 140
