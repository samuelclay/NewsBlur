"""Search indexing for team sites. A site's stories are indexed for search once, for everyone who searches
(apps/rss_feeds/models.py Feed.index_stories_for_search), and from then on each new story as it is fetched. A person's
own sites are indexed when their first search asks for them, team sites they see included, and each site they add
afterwards when they add it (apps/search/models.py MUserSearch, apps/reader/views.py add_url).

A team site is indexed the same way for the teammates who search. Whenever sites join the team or someone comes to see
more of its folders, each team site not indexed yet that someone who sees it searches is queued for indexing, off the
request and a few sites a task. That is when a site goes into a team folder, by adding it, by Move to team, or when an
exception fix or a merge leaves it on another feed (apps/team/models.py TeamFeed.switch_feed); when someone joins the
team, or a team that lapsed comes back; and when a folder is shared with more people, moved under another folder, a
site moves into another folder, or a teammate becomes the owner, who sees every folder."""

from django.db import transaction

from apps.rss_feeds.models import Feed
from apps.search.models import MUserSearch
from apps.team.folders import team_site_map
from apps.team.models import Team


def index_search_on_commit(team_id):
    """Once the change being made to this team commits, queue its sites that need indexing for search
    (index_team_sites), in a task, so the change's request pays for nothing but queueing it. Call it in the change's
    transaction."""
    # search_indexing.py: apps/team/tasks.py imports apps/team/grants.py, which imports apps/team/sites.py, which
    # imports this module.
    from apps.team.tasks import IndexTeamSitesForSearch

    transaction.on_commit(lambda: IndexTeamSitesForSearch.delay(team_id=team_id))


def index_team_sites(team_id):
    """Queue each site of this active team that isn't indexed for search yet, and that someone holding a seat who sees
    it in a team folder searches, for indexing, as add_url queues a site for the person adding it
    (MUserSearch.schedule_index_feeds_for_search, its decision of who searches), a few sites to a task. Returns the feed
    ids queued, in id order.

    It costs the same few queries however many sites and teammates the team has: the team and its sites not indexed
    yet, two queries, and only when there are any, who sees each of them (team_site_map, kept in the cache under the
    team's folders version and four queries to build) and which of those people search, one Mongo query. A team that
    has lapsed has its sites set aside and is skipped, and comes back through here once it is paid for again
    (apps/team/grants.py activate_team)."""
    team = Team.objects.filter(pk=team_id, status=Team.STATUS_ACTIVE).first()
    if not team:
        return []
    unindexed = list(
        Feed.objects.filter(team_feeds__team_id=team.pk)
        .exclude(search_indexed=True)
        .order_by("pk")
        .values_list("pk", flat=True)
        .distinct()
    )
    if not unindexed:
        return []
    viewers = team_site_map(team)["viewers"]
    people = {user_id for feed_id in unindexed for user_id in viewers.get(feed_id, ())}
    if not people:
        return []
    searchers = MUserSearch.searchers_among(people)
    queued = [feed_id for feed_id in unindexed if searchers.intersection(viewers.get(feed_id, ()))]
    if queued:
        MUserSearch.schedule_index_feeds_in_chunks(queued, min(searchers))
    return queued
