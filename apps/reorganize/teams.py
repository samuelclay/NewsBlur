"""What a reorganization leaves alone of the person's team (apps/team).

A team's folders are kept in the team's own tables and merged into each person's feed list as it is
read (apps/reader/folders.py resolve_folders), so none of them is ever in the stored tree a
reorganization reads and writes (UserSubscriptionFolders.folders), the owner's included. No team
folder is shown to the model, counted, changed or given an icon. What a stored tree can hold of a
team is its sites: the owner, or a teammate, may file a team site in a folder of their own as well.

with_team() gives a reorganization's locks (apps/reorganize/plan.py) a "team" entry, which
MReorganizeLocks never stores:
- "sites" (plan.team_sites()): the team sites the person sees, every one of them for the owner, and
  each site the person holds a subscription to for a team (apps/team/sites.py owned_team_site), a
  lapsed team's included. The model is shown none of them and no folder counts them
  (apps/reorganize/derive.py), and no proposal moves, mutes, unsubscribes from or adds one.
- "names" (plan.team_names()): the own names of the team folders the person sees. The web shows a
  folder icon saved under a folder's own name on a team folder of that name too
  (apps/reader/folders.py ResolvedFolders.folder_icons), so no icon is given under one of them
  (apps/reorganize/icons.py) and no folder setting kept under a folder's own name is carried from or
  to one of them (apps/reorganize/state.py).
- "root" (plan.team_root()): the title of the team's top level folder in the person's feed list,
  which none of their own top level folders may take (apps/reader/folders.py own_top_level_title).
"""

from apps.reader.models import UserSubscription
from apps.reorganize.plan import FolderTree, team_sites
from apps.team.folders import team_overlay
from apps.team.sites import owned_team_site


def with_team(user, locks, folders):
    """`locks` with the "team" entry for `user`, whose stored tree is `folders`, or `locks` as they
    are for an account that sees no team folder and holds no subscription for a team.

    One query for the subscriptions held for a team, plus, for an account with Premium Pro, what
    team_overlay() in apps/team/folders.py costs: a seat lookup, then a cache read on a team.
    """
    overlay = team_overlay(user, folders)
    held = UserSubscription.objects.filter(user_id=user.pk).filter(owned_team_site(user.pk))
    sites = set(held.values_list("feed_id", flat=True))
    if overlay is None and not sites:
        return locks
    names, root = set(), None
    if overlay is not None:
        sites |= overlay.feed_ids
        names = {folder["path"][-1] for folder in overlay.folders.values()}
        root = overlay.root_title
    return dict(locks or {}, team={"sites": sorted(sites), "names": sorted(names), "root": root})


def setup_team_folder(user, folders):
    """The team's top level folder as the setup screen of `user`'s own run shows it ("team_folder" in the setup of
    apps/reorganize/views.py ReviewInputs), or None for an account that sees no team folder: {"name", its title in
    their feed list, which pins it above their own folders (media/js/newsblur/common/team_feed_list.js pinned_first),
    "sites", how many team sites they see in it}. `folders` is their stored tree. A personal run never sees a team
    folder (with_team), so it is no row of the setup's folders, none of its sites is sent or counted, and it takes no
    lock.

    What team_overlay() in apps/team/folders.py costs, which the request has mostly paid already: nothing without
    Premium Pro; for Premium Pro the seat lookup, which the User keeps for its request once usage.limits() or with_team()
    made it; and for a seat holder the cache read of the team's folders, kept too once with_team() made it."""
    overlay = team_overlay(user, folders)
    if overlay is None:
        return None
    return {"name": overlay.root_title, "sites": len(overlay.feed_ids)}


def restorable_sites(user, folders, locks):
    """The sites an undo may file in the tree it puts back (restore_folders in
    apps/reorganize/plan.py), with `folders` the stored tree now and `locks` as with_team() gives
    them: each of the user's subscriptions that is no team site, and each team site that `folders`
    still files in a folder of the user's own. A team site the user no longer files, such as one
    whose folder has become a team folder since, is not filed again. One query, of the user's
    subscriptions."""
    pinned = team_sites(locks)
    subscribed = set(UserSubscription.objects.filter(user=user).values_list("feed_id", flat=True))
    return (subscribed - pinned) | (FolderTree.from_list(folders).feed_ids() & pinned)
