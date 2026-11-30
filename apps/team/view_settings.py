"""View settings of team sites and team folders are the team's. A person keeps how they open each of their sites and
folders (order, read filter, layout and the like) in Profile.view_settings, keyed the way their client names the place:
a site by its feed id, a folder's river by "river:<folder title>". For a team site or a team folder they see, the
setting is kept once for the team instead (apps/team/models.py TeamViewSetting), changed by anyone who sees the place,
and merged over the person's own setting for it, kind by kind, wherever view settings are delivered, so the team opens
a team folder the same way. A folder is kept by its id, so its settings follow it through a rename or a move.

What a person keeps for their own sites and folders, and for every river that is no team folder (All Site Stories,
Infrequent, saved stories and the like), stays theirs. A setting of their own for a place that has since become the
team's rests in their profile, under whatever kinds of setting the team has not set, and is theirs again once the place
is no team place of theirs. Which of the relevance order's groups a person keeps collapsed in a place (kind "t") is
theirs everywhere: for a team site or team folder it is kept with their own setting for the place, under the team's,
and the team's setting never holds it (apps/profile/views.py set_view_setting). An account on no team keeps and reads
its view settings exactly as it did."""

import datetime

import redis
from django.conf import settings
from django.db import transaction

from apps.reader.folders import resolve_folders
from apps.team.accounts import site_accounts
from apps.team.folders import folder_viewers
from apps.team.models import TeamViewSetting
from utils import json_functions as json

# view_settings.py: how a client names a folder's river in its view settings, "river:<folder title>".
RIVER_PREFIX = "river:"


def team_view_settings(user, resolved_folders=None):
    """The team's view settings as this User reads and writes them (TeamViewSettings). resolved_folders are their
    folders (apps/reader/folders.py resolve_folders) when the caller has them."""
    return TeamViewSettings(user, resolved_folders)


class TeamViewSettings:
    """One request's view of the team's view settings for a person. Nothing is read for an account without Premium
    Pro, which every teammate has, and an account with it pays its seat lookup; a teammate's folders are read only
    when a folder's river is named."""

    def __init__(self, user, resolved_folders=None):
        self.user = user
        self.accounts = site_accounts(user)
        self.team_id = self.accounts.team_id
        self._resolved_folders = resolved_folders

    def resolved_folders(self):
        if self._resolved_folders is None:
            self._resolved_folders = resolve_folders(self.user)
        return self._resolved_folders

    def team_key(self, view_key):
        """The team's key (TeamViewSetting.key) for a place a client names in its view settings, a site's feed id or a
        folder's "river:<title>", when it is a team site or a team folder the person sees, or None when the setting is
        the person's own to keep. A folder title names a team folder only when it names none of the person's own and
        only one of the team's folders they see (apps/reader/folders.py ResolvedFolders.team_folder_for)."""
        if not self.team_id:
            return None
        view_key = str(view_key)
        if view_key.isdigit():
            return "feed:%s" % view_key if self.accounts.is_team_site(int(view_key)) else None
        if not view_key.startswith(RIVER_PREFIX) or not view_key[len(RIVER_PREFIX) :].strip():
            return None
        resolved_folders = self.resolved_folders()
        entry = resolved_folders.team and resolved_folders.team_folder_for(view_key[len(RIVER_PREFIX) :])
        return "folder:%s" % entry["id"] if entry and entry["id"] else None

    def save(self, team_key, setting, actor):
        """Set these kinds of setting ({"o": "oldest", ...}) on the team's setting for a place, keeping the kinds this
        names none of. Two teammates changing one place at the same moment each keep what they set: the place's row
        is read locked and written in one transaction. Everyone else who sees the place is told."""
        with transaction.atomic():
            TeamViewSetting.objects.get_or_create(team_id=self.team_id, key=team_key)
            row = TeamViewSetting.objects.select_for_update().get(team_id=self.team_id, key=team_key)
            team_setting = json.decode(row.setting)
            team_setting.update(setting)
            row.setting = json.encode(team_setting)
            row.updated_by = actor
            row.updated_date = datetime.datetime.now()
            row.save(update_fields=["setting", "updated_by", "updated_date"])
        self.announce(team_key)

    def announce(self, team_key):
        """Tell the open clients of everyone else who sees the place that its view settings changed, with the
        reload:feeds every client already handles. The person who changed it has the new settings in the answer.
        """
        kind, _, place_id = team_key.partition(":")
        if kind == "feed":
            usernames = self.accounts.teammates_seeing([int(place_id)])
        else:
            _, viewers = folder_viewers(self.accounts.team, int(place_id))
            usernames = [
                username for user_id, username in viewers.items() if user_id != self.accounts.user_id
            ]
        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        for username in sorted(usernames):
            ps.publish(username, "reload:feeds")

    def team_settings(self):
        """{the person's key for a place: the team's setting for it} of every team site and team folder the person sees
        that the team has a setting for. One query, and the person's folders when the team keeps a folder's.
        """
        if not self.team_id:
            return {}
        found = {}
        folder_rows = []
        for key, setting in TeamViewSetting.objects.filter(team_id=self.team_id).values_list(
            "key", "setting"
        ):
            kind, _, place_id = key.partition(":")
            if kind == "feed" and int(place_id) in self.accounts.team_feed_ids:
                found[place_id] = json.decode(setting)
            elif kind == "folder":
                folder_rows.append((int(place_id), setting))
        if folder_rows:
            resolved_folders = self.resolved_folders()
            entries = (
                {entry["id"]: entry for entry in resolved_folders.team.folders.values()}
                if resolved_folders.team
                else {}
            )
            for folder_id, setting in folder_rows:
                entry = entries.get(folder_id)
                if not entry:
                    continue
                title = entry["path"][-1]
                # view_settings.py: the web names a folder's river by the folder's own title, which names this folder
                # only when no folder of the person's own and no other team folder they see has it.
                if resolved_folders.team_folder_for(title) is entry:
                    found[RIVER_PREFIX + title] = json.decode(setting)
        return found

    def merged(self, view_settings):
        """The person's own view settings, {key: setting}, with the team's merged over them kind by kind for the team
        sites and team folders they see: what the person opens each place with. The same dict for an account on no
        team."""
        for key, team_setting in self.team_settings().items():
            view_settings[key] = dict(self.own(view_settings, key), **team_setting)
        return view_settings

    def payload(self, view_settings):
        """The feed list's team_view_settings for a teammate, {key: setting}: each team site's and team folder's
        setting the person opens it with, their own merged under the team's, for the web to lay over the view settings
        the page started with. None for an account on no team."""
        if not self.team_id:
            return None
        return {
            key: dict(self.own(view_settings, key), **team_setting)
            for key, team_setting in self.team_settings().items()
        }

    @staticmethod
    def own(view_settings, key):
        """The person's own setting for a key as a dict, an older one kept as the view alone."""
        setting = view_settings.get(key) or {}
        return {"v": setting} if isinstance(setting, str) else setting
