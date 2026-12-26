"""apps/timeless/taxonomy.py: Canonical 25-topic Dewey Decimal taxonomy, format shortcuts, and subject map.

Single source of truth shared by the ingestion pipeline, Claude Haiku batch
tagger, Elasticsearch filter builder, API responses, and sidebar navigation on
Web, iOS, and Android.
"""

# 25 Dewey Decimal–inspired topics (000–900) ordered from Information & Computing
# through Philosophy, Society, Sciences, Engineering, Arts, Literature, and History.
THEMES = [
    # 000 Computer Science, Information & General Works
    {
        "slug": "ai",
        "name": "AI & Machine Learning",
        "description": "Language models, agents, interpretability, safety, and robotics",
        "region_id": 0,
        "kind_id": 0,
    },
    {
        "slug": "computing",
        "name": "Computing & Software",
        "description": "Systems, programming, databases, cryptography, and open source",
        "region_id": 1,
        "kind_id": 1,
    },
    {
        "slug": "internet",
        "name": "Internet & Digital Culture",
        "description": "The web, social media, online communities, indie web, and attention",
        "region_id": 2,
        "kind_id": 2,
    },
    # 100 Philosophy & Psychology
    {
        "slug": "philosophy",
        "name": "Philosophy & Ideas",
        "description": "Ethics, epistemology, rationality, logic, meaning, and metaphysics",
        "region_id": 3,
        "kind_id": 3,
    },
    {
        "slug": "psychology",
        "name": "Psychology & Mind",
        "description": "Cognition, behavior, habits, memory, neuroscience, and mental health",
        "region_id": 4,
        "kind_id": 4,
    },
    {
        "slug": "life",
        "name": "Life & Relationships",
        "description": "Personal essays, friendship, family, parenting, grief, and reflection",
        "region_id": 5,
        "kind_id": 5,
    },
    # 200 Religion & Spirituality
    {
        "slug": "religion",
        "name": "Religion & Spirituality",
        "description": "Faith, theology, meditation, ritual, meaning, and secular thought",
        "region_id": 6,
        "kind_id": 6,
    },
    # 300 Social Sciences, Politics, Economics & Education
    {
        "slug": "society",
        "name": "Society & Institutions",
        "description": "Communities, media, demographics, journalism, trust, and social change",
        "region_id": 7,
        "kind_id": 7,
    },
    {
        "slug": "politics",
        "name": "Politics & Law",
        "description": "Governance, public policy, geopolitics, democracy, courts, and regulation",
        "region_id": 8,
        "kind_id": 8,
    },
    {
        "slug": "economics",
        "name": "Economics & Finance",
        "description": "Macroeconomics, markets, investing, trade, labor, and inequality",
        "region_id": 9,
        "kind_id": 9,
    },
    {
        "slug": "education",
        "name": "Education & Learning",
        "description": "Teaching, universities, pedagogy, self-study, and intellectual craft",
        "region_id": 10,
        "kind_id": 10,
    },
    {
        "slug": "business",
        "name": "Business & Startups",
        "description": "Companies, founders, strategy, management, careers, and work",
        "region_id": 11,
        "kind_id": 11,
    },
    # 500 Natural Sciences & Mathematics
    {
        "slug": "math",
        "name": "Math & Physics",
        "description": "Mathematics, physics, probability, statistics, quantum, and complexity",
        "region_id": 12,
        "kind_id": 12,
    },
    {
        "slug": "space",
        "name": "Space & Astronomy",
        "description": "Spaceflight, cosmology, astrophysics, rockets, and planetary science",
        "region_id": 13,
        "kind_id": 13,
    },
    {
        "slug": "biology",
        "name": "Biology & Nature",
        "description": "Evolution, ecology, genetics, animals, earth science, and natural history",
        "region_id": 14,
        "kind_id": 14,
    },
    {
        "slug": "climate",
        "name": "Climate & Energy",
        "description": "Climate science, nuclear, renewables, grids, environment, and energy",
        "region_id": 15,
        "kind_id": 15,
    },
    # 600 Medicine, Engineering & Applied Technology
    {
        "slug": "health",
        "name": "Health & Medicine",
        "description": "Medicine, biotech, longevity, nutrition, fitness, and public health",
        "region_id": 16,
        "kind_id": 16,
    },
    {
        "slug": "engineering",
        "name": "Engineering & Hardware",
        "description": "Chips, manufacturing, aerospace, materials, infrastructure, and inventions",
        "region_id": 17,
        "kind_id": 17,
    },
    {
        "slug": "food",
        "name": "Food & Travel",
        "description": "Cooking, restaurants, agriculture, travelogues, places, and exploration",
        "region_id": 18,
        "kind_id": 18,
    },
    # 700 Arts, Design, Architecture & Recreation
    {
        "slug": "cities",
        "name": "Cities & Architecture",
        "description": "Urbanism, housing, transit, buildings, infrastructure, and geography",
        "region_id": 19,
        "kind_id": 19,
    },
    {
        "slug": "design",
        "name": "Design & Craft",
        "description": "Interface design, typography, industrial design, tools for thought, and aesthetics",
        "region_id": 20,
        "kind_id": 20,
    },
    {
        "slug": "arts",
        "name": "Arts, Film & Music",
        "description": "Cinema, music, visual art, photography, theater, and cultural criticism",
        "region_id": 21,
        "kind_id": 21,
    },
    {
        "slug": "games",
        "name": "Games & Sports",
        "description": "Video games, board games, chess, sports, puzzles, and play",
        "region_id": 22,
        "kind_id": 22,
    },
    # 800 Literature & Writing
    {
        "slug": "writing",
        "name": "Writing & Literature",
        "description": "Books, literary criticism, linguistics, essays on writing, and publishing",
        "region_id": 23,
        "kind_id": 23,
    },
    # 900 History & Biography
    {
        "slug": "history",
        "name": "History & Biography",
        "description": "World history, biographies, profiles, archaeology, and historical essays",
        "region_id": 24,
        "kind_id": 24,
    },
]

THEME_BY_SLUG = {t["slug"]: t for t in THEMES}
THEME_SLUGS = [t["slug"] for t in THEMES]
THEME_KIND_TO_SLUG = {t["kind_id"]: t["slug"] for t in THEMES}
THEME_NAME_TO_SLUG = {t["name"].lower(): t["slug"] for t in THEMES}

# Sidebar format/mood shortcuts rendered at the top of the Timeless Reads folder.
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
    "Physics",
    "Space",
    "Biology",
    "Climate",
    "Medicine",
    "Engineering",
    "Startups",
    "Economics",
    "Design",
    "Writing",
    "History",
    "Philosophy",
    "Psychology",
    "Cities",
    "Politics",
    "Education",
    "Religion",
    "Arts",
    "Games",
    "Food",
    "Deep Dive",
    "Personal Essay",
    "Firsthand",
    "Contrarian",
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
    ("AI Policy", "politics"),
    ("AI and Work", "business"),
    ("AI and Culture", "internet"),
    ("Machine Learning", "ai"),
    ("Reinforcement Learning", "ai"),
    ("Computer Vision", "ai"),
    ("Robotics", "engineering"),
    ("AI Systems", "ai"),
    ("Chips", "engineering"),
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
    ("Crypto", "economics"),
    ("Algorithms", "computing"),
    ("Mathematics", "math"),
    ("Statistics", "math"),
    ("Search Engines", "internet"),
    ("Quantum", "math"),
    ("Computing History", "history"),
    ("Engineering", "engineering"),
    # 32..43
    ("Interface Design", "design"),
    ("Design", "design"),
    ("Graphic Design", "design"),
    ("Typography", "design"),
    ("Tools for Thought", "design"),
    ("Note-Taking", "education"),
    ("Internet Culture", "internet"),
    ("Social Media", "internet"),
    ("Personal Sites", "internet"),
    ("Creative Coding", "design"),
    ("Virtual Reality", "computing"),
    ("Product Management", "business"),
    # 44..58
    ("Startups", "business"),
    ("Venture Capital", "business"),
    ("Investing", "economics"),
    ("Economics", "economics"),
    ("Marketing", "business"),
    ("Management", "business"),
    ("Careers", "business"),
    ("Work", "business"),
    ("Money", "economics"),
    ("Founders", "business"),
    ("Tech Industry", "business"),
    ("Industry", "engineering"),
    ("Shopping", "economics"),
    ("Grants and Fellowships", "education"),
    ("Game Theory", "math"),
    # 59..77
    ("Life Advice", "life"),
    ("Productivity", "psychology"),
    ("Learning", "education"),
    ("Friendship", "life"),
    ("Love", "life"),
    ("Family", "life"),
    ("Grief", "life"),
    ("Mental Health", "psychology"),
    ("Emotions", "psychology"),
    ("Personal Essays", "life"),
    ("Meditation", "religion"),
    ("Ambition", "life"),
    ("Rationality", "philosophy"),
    ("Psychology", "psychology"),
    ("Communication", "writing"),
    ("Creativity", "arts"),
    ("College", "education"),
    ("Community", "society"),
    ("Gender", "society"),
    # 78..94
    ("Writing", "writing"),
    ("Reading", "writing"),
    ("Fiction", "writing"),
    ("Poetry", "writing"),
    ("Music", "arts"),
    ("Film and TV", "arts"),
    ("Art", "arts"),
    ("Photography", "arts"),
    ("Architecture", "cities"),
    ("Fashion", "design"),
    ("Food", "food"),
    ("Travel", "food"),
    ("Sports", "games"),
    ("Games", "games"),
    ("Taste", "arts"),
    ("Pop Culture", "arts"),
    ("Language", "writing"),
    # 95..117
    ("Politics", "politics"),
    ("Public Policy", "politics"),
    ("Law", "politics"),
    ("Privacy", "internet"),
    ("History", "history"),
    ("Philosophy", "philosophy"),
    ("Ethics", "philosophy"),
    ("Religion", "religion"),
    ("Education", "education"),
    ("Cities", "cities"),
    ("Housing", "cities"),
    ("War", "history"),
    ("China", "politics"),
    ("Immigration", "politics"),
    ("Race", "society"),
    ("Crime", "society"),
    ("Journalism", "society"),
    ("Progress", "society"),
    ("Giving", "philosophy"),
    ("Tech and Society", "society"),
    ("Social Theory", "society"),
    ("Inequality", "economics"),
    ("The Future", "society"),
    # 118..139
    ("Biology", "biology"),
    ("Genetics", "biology"),
    ("Biotech", "health"),
    ("Neuroscience", "psychology"),
    ("Brain Interfaces", "engineering"),
    ("Consciousness", "philosophy"),
    ("Medicine", "health"),
    ("Health Care", "health"),
    ("Longevity", "health"),
    ("Health", "health"),
    ("Drugs", "health"),
    ("Pandemics", "health"),
    ("Evolution", "biology"),
    ("Nature", "biology"),
    ("Farming", "food"),
    ("Climate", "climate"),
    ("Energy", "climate"),
    ("Space", "space"),
    ("Physics", "math"),
    ("Chemistry", "biology"),
    ("Research", "education"),
    ("Complex Systems", "math"),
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
    # Soft aliases produced occasionally by LLMs, legacy 8-theme links, or user filters
    aliases = {
        "artificial intelligence": "ai",
        "machine learning": "ai",
        "ai & ml": "ai",
        "tech": "computing",
        "technology": "computing",
        "computer science": "computing",
        "computing & math": "computing",
        "software": "computing",
        "systems": "computing",
        "web": "internet",
        "digital culture": "internet",
        "ideas": "philosophy",
        "mind": "psychology",
        "life & mind": "life",
        "personal": "life",
        "relationships": "life",
        "spirituality": "religion",
        "faith": "religion",
        "society & history": "society",
        "law": "politics",
        "policy": "politics",
        "geopolitics": "politics",
        "finance": "economics",
        "markets": "economics",
        "business & economics": "business",
        "startups": "business",
        "science": "biology",
        "science & nature": "biology",
        "nature": "biology",
        "environment": "climate",
        "energy": "climate",
        "astronomy": "space",
        "physics": "math",
        "mathematics": "math",
        "medicine": "health",
        "hardware": "engineering",
        "urbanism": "cities",
        "architecture": "cities",
        "design & internet": "design",
        "craft": "design",
        "culture": "arts",
        "culture & arts": "arts",
        "film": "arts",
        "music": "arts",
        "sports": "games",
        "travel": "food",
        "cooking": "food",
        "literature": "writing",
        "books": "writing",
        "biography": "history",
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
