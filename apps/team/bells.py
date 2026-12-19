"""A person's own notifications on rules of their training, their bells (apps/notifications/models.py
MUserClassifierNotification), on team sites. A bell is its holder's own: rung for them, sent only to them, wherever they
read, team sites included. A team site is held on the account holding the team's sites (apps/team/accounts.py), and a
teammate holds no subscription of their own to it, so a bell of theirs rings there on the team's subscription read as
theirs (apps/team/notifications.py sending_subscription): the team's title for the site, their own address, devices and
plan. A natural language bell is matched only with the verdicts the fetch already cached, never classified for it, so no
bell spends a credit: the team's classifier for a bell on a team site or team folder, cached on the account holding the
team's sites, and the person's own for a bell on all sites or on a folder of their own, cached on theirs.

Markers tell the fetch which sites a team holds for someone with a bell, as the rule map's markers do for the team's
rules (apps/team/notify_rules.py): an MUserClassifierNotification with the user id -<team id>, classifier_type
MARKER_TYPE and every channel off, on each site the team holds that a bell holder sees, while the team is active. A bell
holder is anyone holding a seat but the account holding the team's sites, whose bells ring on its own subscriptions as
they always have; one with a bell on a folder or on all sites is marked every site they see, and one with bells on sites
alone only those sites. The fetch already counts a site's bells to decide whether to queue their task
(MUserClassifierNotification.feed_has_users), so a marked site is sent for with no command added there, and a site no
team holds for a bell holder is sent for exactly as before. The send loop passes over a marker, which has no account.

The team's marker sync (apps/team/notify_rules.py sync_notification_markers) keeps them, queued:
- once a bell request of someone holding a seat on an active team commits (bells_changed);
- once a seat begins for someone who has a bell (seat_began, from apps/team/grants.py grant_team_pro);
- once any change to the team's folders, their sites or people, to who is on the team, or a lapse or a revival commits
  (apps/team/models.py Team.bump_folders_version), for a team that has had a rule or a bell holder: the sync marks a
  team with a bell holder that way (notifications_version) the first time it finds one;
- hourly, for every team with markers or with a bell holder (apps/team/notify_rules.py resync_notification_markers).
Whatever the markers say, a bell rings only for someone who sees the site through the team when it is sent: the seat and
what it sees are read then (apps/team/notifications.py holding_subscription)."""

import collections
import datetime

from pymongo import UpdateOne
from pymongo.errors import BulkWriteError

from apps.analyzer.models import MClassifierPrompt
from apps.notifications.models import MUserClassifierNotification
from apps.team.accounts import site_accounts
from apps.team.folders import seat_of, team_site_map
from apps.team.models import Team, TeamMember
from utils import log as logging

# bells.py: the classifier_type of a team's marker, which no bell has.
MARKER_TYPE = "team"
# bells.py: the code MongoDB refuses a second marker of a site with (the bells' unique index).
DUPLICATE_KEY = 11000


def bells_changed(user):
    """After a bell request of this User: the marker sync of their team, when they hold a seat on an active team and
    are not the account holding its sites. Nothing is read for an account without Premium Pro, which every teammate
    holds (apps/team/grants.py), and an account with it pays its seat lookup (apps/team/folders.py seat_of).
    """
    if not user.profile.is_pro:
        return
    seat = seat_of(user)
    if not seat or seat.user_id == seat.team.state_holder_id:
        return
    _queue_sync(seat.team_id)


def seat_began(team_id, user_id):
    """Once a seat of someone who isn't the team's owner commits: the team's marker sync, when they have a bell."""
    if MUserClassifierNotification.objects(user_id=user_id).only("id").first():
        _queue_sync(team_id)


def bell_sites(team):
    """(the sites the team holds that a bell holder sees, whether it has any bell holder): one query for who holds a
    seat, one Mongo query for their bells, and for a team with a bell holder its site map, from the cache
    (apps/team/folders.py team_site_map), which a team without one never reads here."""
    seat_ids = sorted(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .exclude(user_id=team.state_holder_id)
        .values_list("user_id", flat=True)
    )
    if not seat_ids:
        return set(), False
    everywhere = set()
    on_sites = collections.defaultdict(set)
    for bell in MUserClassifierNotification.objects(user_id__in=seat_ids).only("user_id", "scope", "feed_id"):
        if bell.scope == "feed":
            on_sites[bell.user_id].add(bell.feed_id)
        else:
            everywhere.add(bell.user_id)
    if not everywhere and not on_sites:
        return set(), False
    site_map = team_site_map(team)
    sites = {
        feed_id
        for feed_id, viewers in site_map["viewers"].items()
        if any(viewer in everywhere or feed_id in on_sites.get(viewer, ()) for viewer in viewers)
    }
    return sites, bool(everywhere or on_sites)


def sync_bell_markers(team_id, wanted):
    """Make the team's markers these sites. Returns (markers added, markers removed)."""
    held = set(MUserClassifierNotification.objects(user_id=-team_id).distinct("feed_id"))
    if held - wanted:
        MUserClassifierNotification.objects(user_id=-team_id, feed_id__in=sorted(held - wanted)).delete()
    if wanted - held:
        _add_markers(team_id, wanted - held)
    if held != wanted:
        logging.info(
            " ---> Team %s bell markers: %s added, %s removed"
            % (team_id, len(wanted - held), len(held - wanted))
        )
    return len(wanted - held), len(held - wanted)


def teams_with_bell_holders():
    """The active teams on which someone with a bell holds a seat, other than as its owner: for the hourly resync, so
    a team whose sync a crash lost is put right."""
    holder_ids = [
        user_id for user_id in MUserClassifierNotification.objects(user_id__gt=0).distinct("user_id")
    ]
    if not holder_ids:
        return set()
    return set(
        TeamMember.objects.filter(
            user_id__in=holder_ids, status=TeamMember.STATUS_ACTIVE, team__status=Team.STATUS_ACTIVE
        )
        .exclude(role=TeamMember.ROLE_OWNER)
        .values_list("team_id", flat=True)
    )


def seeing_site_bells(feed_id, markers, collected_user_ids):
    """The bells on folders and on all sites of everyone who sees this site in a team folder of an active team whose
    marker is on it, but the account holding the team's sites and those collected already: one query for the teams,
    each one's site map from the cache, and one Mongo query."""
    viewers = set()
    teams = Team.objects.filter(
        pk__in=sorted(-marker.user_id for marker in markers), status=Team.STATUS_ACTIVE, owner__isnull=False
    )
    for team in teams:
        viewers.update(set(team_site_map(team)["viewers"].get(feed_id, ())) - {team.state_holder_id})
    viewers -= set(collected_user_ids)
    if not viewers:
        return []
    return list(
        MUserClassifierNotification.objects(scope__in=["folder", "global"], user_id__in=sorted(viewers))
    )


def held_prompt_scores(user, holding, prompt_bells, feed_id, folder_feed_ids, resolved_folders, story_hashes):
    """{bell pk: {story hash: verdict}} of a person's natural language bells on a team site they see, holding being
    the team's subscription to it, each read from the verdicts the fetch cached and never classified: a bell on the site
    or on a team folder reads the team's classifier of its words on the account holding the team's sites, under the
    flat path that account keeps a team folder's training under, and a bell on all sites or on a folder of the person's
    own reads their own classifier on their own account. resolved_folders are the person's folders, read for their
    bells on folders (apps/reader/folders.py resolve_folders)."""
    scores = {}
    for bell in prompt_bells:
        account_id = holding.user_id
        prompt = None
        if bell.scope == "feed":
            prompt = bell.resolve_prompt_classifier(account_id=account_id)
        else:
            team_folder = None
            if bell.scope == "folder" and resolved_folders is not None:
                team_folder = site_accounts(user).team_folder(bell.folder_name, resolved_folders)
            if team_folder:
                prompt = bell.resolve_prompt_classifier(account_id=account_id, folder_id=team_folder.owner)
            else:
                account_id = user.pk
                prompt = bell.resolve_prompt_classifier()
                if prompt and not prompt.applies_to_feed(feed_id, folder_feed_ids):
                    prompt = None
        if prompt:
            scores[bell.pk] = MClassifierPrompt.get_cached_scores(
                account_id, str(prompt.id), feed_id, story_hashes
            )
    return scores


def _queue_sync(team_id):
    # bells.py: apps/team/notify_rules.py imports this module.
    from apps.team.notify_rules import queue_marker_sync

    queue_marker_sync(team_id)


def _add_markers(team_id, feed_ids):
    """A marker for each of these sites, each written once however many syncs write it at the same moment."""
    marker = {
        "classifier_value": "",
        "is_regex": False,
        "folder_name": "",
        "is_email": False,
        "is_web": False,
        "is_ios": False,
        "is_android": False,
        "last_notification_date": datetime.datetime.now(),
    }
    writes = [
        UpdateOne(
            {"user_id": -team_id, "classifier_type": MARKER_TYPE, "scope": "feed", "feed_id": feed_id},
            {"$setOnInsert": marker},
            upsert=True,
        )
        for feed_id in sorted(feed_ids)
    ]
    try:
        MUserClassifierNotification._get_collection().bulk_write(writes, ordered=False)
    except BulkWriteError as error:
        # bells.py: two syncs upserting one marker at once can both try to insert it, and the unique index refuses
        # the second: the marker is there either way.
        if error.details.get("writeConcernErrors") or any(
            write_error.get("code") != DUPLICATE_KEY for write_error in error.details.get("writeErrors", [])
        ):
            raise
