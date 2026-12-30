"""What a relevance profile learned about each site from the habits of its people there, read only: the Sites tab of
the learned dialog (sites_page, GET /relevance/sites) and the site reason of Why (apps/relevance/why.py).

A site's affinity is what the profile's last rebuild learned (apps/relevance/builder.py _affinity), between -0.5 and
0.5, which lifts or lowers every story of the site. The facts beside it are read now, the way the builder reads them,
from the last HABIT_DAYS days, or from the profile's reset when that is later, the moment the builder measured from
(apps/relevance/builder.py measured_since), so they are always the reading the affinity was learned from (site_facts):
- stories: how many of the site's newest stories of those days its reading was measured on, at most the builder's
  HABIT_STORIES_PER_SITE, and read: how many of those the profile's reading holds, opened or scrolled past alike.
  measured says whether there were enough of them (READ_SHARE_MIN_STORIES) for how much is read to count. On a
  team's profile a site its people get only in personal folders has none, and a read state that read the site only in
  personal folders for a time counts only on stories published since it began to teach (apps/relevance/builder.py
  _recent_reading);
- long_reads, saves and shares: how many of its stories the profile's people read for 30 seconds or more, saved and
  shared, each story once a kind, leaving out what they removed from what relevance learns;
- trained: the site's own training, 1 liked, -1 disliked, 0 none.
On a team's profile they are the team's totals, and nothing in them says who read, saved or shared what. Only sites the
profile ranks for the person are listed: on their own profile their own sites, and on their team's the team sites in
the folders they see, so nothing of a folder hidden from them is shown.

A page of the Sites tab costs the same whatever the profile's size: one Mongo find of the profile's revision (and one
of the profile the first time a process sees that revision, apps/relevance/learned.py), one SQL query of the page's
sites, one Redis round trip of their newest stories and one of their read state, one Mongo find of the site training
and one of the page's long reads, saves and shares, and for a teammate the team's site map, read from the cache it is
kept in under the team's folders_version (apps/team/folders.py team_site_map)."""

import datetime
from collections import defaultdict, namedtuple

from django.core import signing

from apps.analyzer.models import MClassifierFeed
from apps.relevance.builder import (
    ENGAGED_KINDS,
    HABIT_DAYS,
    READ_SHARE_MIN_STORIES,
    ProfileSites,
    _recent_reading,
    measured_since,
    team_readers,
    team_taught_since,
)
from apps.relevance.learned import learned_profile
from apps.relevance.models import (
    SIGNAL_READ,
    SIGNAL_SAVE,
    SIGNAL_SHARE,
    MRelevanceSignal,
    is_team_scope,
)
from apps.rss_feeds.models import Feed
from apps.team.folders import team_site_map

SITES_PAGE_SIZE = 20
SITES_CURSOR_SALT = "relevance-sites"
# habits.py: how long a page of the Sites tab leads on to the next.
SITES_CURSOR_SECONDS = 60 * 60

# habits.py: a site's habits under a profile, as site_facts reads them. See the module docstring.
SiteFacts = namedtuple(
    "SiteFacts", ["stories", "read", "measured", "long_reads", "saves", "shares", "trained"]
)
NO_FACTS = SiteFacts(0, 0, False, 0, 0, 0, 0)

# habits.py: which count each kind of signal adds to.
ENGAGED_COUNTS = {SIGNAL_READ: "long_reads", SIGNAL_SAVE: "saves", SIGNAL_SHARE: "shares"}


def ranks_for_person(key, accounts, feed_id):
    """Whether the profile key ranks this site for the person whose SiteAccounts these are: their own profile their
    own sites, and their team's the team sites in folders they see."""
    return accounts.is_team_site(feed_id) == is_team_scope(key.scope)


def site_facts(key, accounts, feed_ids, reset_date=None, now=None):
    """{feed id: SiteFacts} of these sites under the profile key, for the person whose SiteAccounts accounts are, as
    the module docstring lays them out. reset_date is the profile's, as its LearnedProfile carries it: after a reset
    the facts count from it, the moment the builder measured the affinity beside them from. A site with no stories,
    reading or training lately gets NO_FACTS."""
    feed_ids = sorted(set(feed_ids))
    if not feed_ids:
        return {}
    habit_since = measured_since(now or datetime.datetime.utcnow(), HABIT_DAYS, reset_date)
    readers, people, taught_since = _readers_and_people(key, accounts, feed_ids)
    _, read = _recent_reading(
        ProfileSites(
            account=None,
            feed_ids=feed_ids,
            trained=[],
            context=None,
            readers=readers,
            people=people,
            taught_since=taught_since,
        ),
        habit_since,
    )
    engaged = defaultdict(lambda: defaultdict(set))
    for signal in MRelevanceSignal.objects(
        account_id=key.account_id,
        scope=key.scope,
        date__gte=habit_since,
        kind__in=ENGAGED_KINDS,
        excluded__ne=True,
        __raw__={"story_hash": {"$regex": "^(?:%s):" % "|".join(str(feed_id) for feed_id in feed_ids)}},
    ).only("story_hash", "kind", "user_id"):
        if signal.user_id in people:
            engaged[int(signal.story_hash.split(":")[0])][signal.kind].add(signal.story_hash)
    trained = {
        classifier.feed_id: classifier.score
        for classifier in MClassifierFeed.objects(
            user_id=key.account_id, social_user_id=0, feed_id__in=feed_ids
        ).only("feed_id", "score")
    }
    facts = {}
    for feed_id in feed_ids:
        stories, read_count = read.get(feed_id, (0, 0))
        kinds = engaged.get(feed_id, {})
        facts[feed_id] = SiteFacts(
            stories=stories,
            read=read_count,
            measured=stories >= READ_SHARE_MIN_STORIES,
            long_reads=len(kinds.get(SIGNAL_READ, ())),
            saves=len(kinds.get(SIGNAL_SAVE, ())),
            shares=len(kinds.get(SIGNAL_SHARE, ())),
            trained=(trained.get(feed_id, 0) > 0) - (trained.get(feed_id, 0) < 0),
        )
    return facts


def _readers_and_people(key, accounts, feed_ids):
    """({feed id: the accounts whose read state is the profile's reading of it}, the user ids whose long reads, saves
    and shares count, {(reader, feed id): when that reader's reading began to teach the profile} or None), as the
    builder takes them (apps/relevance/builder.py profile_sites): for a person's own profile, their own; for a team's,
    those of team_readers, everyone holding a seat, and team_taught_since."""
    if not is_team_scope(key.scope):
        return {feed_id: [key.account_id] for feed_id in feed_ids}, {key.account_id}, None
    site_map = team_site_map(accounts.team)
    return (
        team_readers(site_map, key.account_id, feed_ids),
        set(accounts.member_ids),
        team_taught_since(site_map, key.account_id),
    )


def facts_json(feed_id, affinity, facts):
    """A site's habits as answers give them: its affinity, which way it moves the site's stories (1 up, -1 down) and
    the facts behind it."""
    return dict(
        feed_id=feed_id,
        affinity=affinity,
        direction=(affinity > 0) - (affinity < 0),
        **facts._asdict(),
    )


def site_drawings(feed_ids):
    """{feed id: what a client needs to draw the site}: its title and favicon, in one query."""
    if not feed_ids:
        return {}
    return {
        feed.pk: {
            "id": feed.pk,
            "feed_title": feed.feed_title,
            "favicon_url": feed.favicon_url,
            "favicon_color": feed.favicon_color,
            "favicon_fade": feed.favicon_fade(),
            "favicon_border": feed.favicon_border(),
            "favicon_text_color": feed.favicon_text_color(),
        }
        for feed in Feed.objects.filter(pk__in=sorted(set(feed_ids)))
    }


def sites_page(user, key, accounts, cursor=None):
    """A page of the Sites tab of the profile key for this person: the sites it ranks for them that have an affinity,
    strongest first either way (then by feed id), SITES_PAGE_SIZE a page after the one cursor ends at, each with its
    habits (facts_json), the sites to draw, and the next page's cursor. Returns (reason, page): reason None, or
    "cursor_expired" for a cursor this person wasn't given for this profile, one over an hour old, or one given before
    the profile was rebuilt or reset, either of which can reorder its sites. A reset starts the profile's revisions
    again, so the cursor names the reset it was given under as well as the revision."""
    learned = learned_profile(key)
    ranked = sorted(
        (
            (feed_id, value)
            for feed_id, value in learned.affinity.items()
            if ranks_for_person(key, accounts, feed_id)
        ),
        key=lambda site: (-abs(site[1]), site[0]),
    )
    learned_since = _reset_mark(learned.reset_date)
    offset = 0
    if cursor:
        offset = _read_cursor(cursor, user, key, learned.revision, learned_since)
        if offset is None:
            return "cursor_expired", None
    page = ranked[offset : offset + SITES_PAGE_SIZE]
    facts = site_facts(key, accounts, [feed_id for feed_id, _ in page], reset_date=learned.reset_date)
    next_cursor = None
    if offset + SITES_PAGE_SIZE < len(ranked):
        next_cursor = signing.dumps(
            {
                "u": user.pk,
                "a": key.account_id,
                "s": key.scope,
                "r": learned.revision,
                "t": learned_since,
                "o": offset + SITES_PAGE_SIZE,
            },
            salt=SITES_CURSOR_SALT,
        )
    return None, {
        "sites": [facts_json(feed_id, value, facts.get(feed_id, NO_FACTS)) for feed_id, value in page],
        "feeds": site_drawings([feed_id for feed_id, _ in page]),
        "next_cursor": next_cursor,
    }


def _reset_mark(reset_date):
    """How a Sites cursor names the profile's last reset: its moment as a string, or None for a profile never reset."""
    return reset_date.isoformat() if reset_date else None


def _read_cursor(cursor, user, key, revision, learned_since):
    """The offset a Sites cursor leads on from, or None unless this person was given it for this profile at this
    revision since its last reset (learned_since, _reset_mark) within the hour."""
    try:
        boundary = signing.loads(cursor, salt=SITES_CURSOR_SALT, max_age=SITES_CURSOR_SECONDS)
        if (boundary["u"], boundary["a"], boundary["s"], boundary["r"], boundary["t"]) != (
            user.pk,
            key.account_id,
            key.scope,
            revision,
            learned_since,
        ):
            return None
        return int(boundary["o"])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return None
