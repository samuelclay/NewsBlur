"""The team's training as the trainer lists it (apps/reader/views.py all_classifiers). Training on a team site, or on a
team folder, is the team's and is kept on the team owner's account, the folder's under the owner's flat path for it
(apps/team/accounts.py). A teammate's list shows that training for the team sites and team folders they see, each
folder under the title their own feed list gives it, and marks each rule and each site as the team's, so the trainer
can say so. What a teammate keeps on their own account for a team site or a team folder scores nothing while it is
the team's, and is left out. Nothing of the owner's other training is listed. An account on no team lists exactly
what it did."""

from mongoengine.queryset.visitor import Q

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
)
from apps.reader.models import UserSubscription
from apps.team.accounts import site_accounts

# training.py: the trainer's kinds of rule, in the order TeamTraining.listed takes and returns them.
LISTED_KINDS = (
    MClassifierTitle,
    MClassifierAuthor,
    MClassifierTag,
    MClassifierText,
    MClassifierFeed,
    MClassifierUrl,
    MClassifierPrompt,
)
# training.py: the kinds of rule that can be scoped to a folder or kept for every site.
SCOPED_KINDS = (MClassifierTitle, MClassifierAuthor, MClassifierTag, MClassifierText, MClassifierUrl)


class TeamTraining:
    """One request's listing of a User's training with their team's. resolved_folders are their folders
    (apps/reader/folders.py resolve_folders), which already tell whether they are on a team, so nothing more is read
    for an account on none."""

    def __init__(self, user, resolved_folders):
        self.resolved_folders = resolved_folders
        self.accounts = site_accounts(user) if resolved_folders.team else None
        self.on_team = bool(self.accounts and self.accounts.team_id)
        # training.py: the rules listed as the team's, by object, and the folder each team folder rule is listed under.
        self.team_rules = set()
        self.folder_names = {}

    def listed(self, *rule_lists):
        """The person's rules of each kind in LISTED_KINDS, given in that order and returned in it, with the team's
        rules for the team sites and team folders they see."""
        if not self.on_team:
            return rule_lists
        if self.accounts.is_owner:
            for rules in rule_lists:
                self.team_rules.update(id(rule) for rule in rules if self._is_teams(rule, self._owner_folder))
            return rule_lists
        listed = []
        for kind, rules in zip(LISTED_KINDS, rule_lists):
            own = [rule for rule in rules if not self._is_teams(rule, self._names_team_folder)]
            team = self._owner_rules(kind)
            self.team_rules.update(id(rule) for rule in team)
            for rule in team:
                if getattr(rule, "scope", "feed") == "folder":
                    self.folder_names[id(rule)] = self.accounts.sent_folder_name(
                        rule.folder_name, self.resolved_folders
                    )
            listed.append(own + team)
        return tuple(listed)

    def entry(self, rule, entry):
        """A rule's entry in the listing, marked team when it is the team's, and its folder under the person's own
        title for it."""
        if id(rule) in self.team_rules:
            entry["team"] = True
        if id(rule) in self.folder_names:
            entry["folder_name"] = self.folder_names[id(rule)]
        return entry

    def site_entry(self, feed_id, entry):
        """A site's entry in the listing, marked team when it is a team site the person sees."""
        if self.on_team and feed_id in self.accounts.team_feed_ids:
            entry["team"] = True
        return entry

    def site_titles(self, titles, feed_ids):
        """{feed id: title the person gave the site} for these sites, a team site's the title the team gave it."""
        if not self.on_team or self.accounts.is_owner:
            return titles
        team_sites = [feed_id for feed_id in feed_ids if feed_id in self.accounts.team_feed_ids]
        titles = {
            feed_id: title for feed_id, title in titles.items() if feed_id not in self.accounts.team_feed_ids
        }
        if team_sites:
            titles.update(
                UserSubscription.objects.filter(user_id=self.accounts.owner_id, feed_id__in=team_sites)
                .exclude(user_title__isnull=True)
                .exclude(user_title="")
                .values_list("feed_id", "user_title")
            )
        return titles

    def _is_teams(self, rule, names_team_folder):
        """Whether a rule trains a team site or a team folder the person sees."""
        if isinstance(rule, MClassifierPrompt):
            if rule.feed_id:
                return rule.feed_id in self.accounts.team_feed_ids
            return bool(rule.folder_id) and names_team_folder(rule.folder_id)
        scope = getattr(rule, "scope", "feed") or "feed"
        if scope == "global":
            return False
        if scope == "folder":
            return names_team_folder(rule.folder_name)
        return rule.feed_id in self.accounts.team_feed_ids

    def _owner_folder(self, folder_name):
        """For the owner's rule: whether it is kept under a team folder's flat path, as the team's folder training
        is (apps/team/accounts.py team_folder)."""
        return folder_name in self.resolved_folders.team.folders

    def _names_team_folder(self, folder_name):
        """For a teammate's own rule: whether its folder names a team folder and none of their own, so it scores
        nothing while the folder is the team's."""
        return bool(self.resolved_folders.team_folder_matches(folder_name))

    def _owner_rules(self, kind):
        """The owner's rules of a kind that are the team's for the team sites and team folders the person sees."""
        team_sites = sorted(self.accounts.team_feed_ids)
        owner_id = self.accounts.owner_id
        if kind is MClassifierPrompt:
            return list(kind.objects.filter(user_id=owner_id, feed_id__in=team_sites)) if team_sites else []
        on_sites = Q(feed_id__in=team_sites)
        if kind in SCOPED_KINDS:
            on_sites = on_sites | Q(scope="folder", folder_name__in=sorted(self.accounts.owner_team_paths()))
        return list(kind.objects.filter(on_sites, user_id=owner_id, score__ne=0))
