"""The team's training as the trainer lists it (apps/reader/views.py all_classifiers). Training on a team site, or on a
team folder, is the team's and is kept on the team owner's account, the folder's under the owner's flat path for it
(apps/team/accounts.py). A teammate's list shows that training for the team sites and team folders they see, each
folder under the title their own feed list gives it, and marks each rule and each site as the team's, so the trainer
can say so. What a teammate keeps on their own account for a team site or a team folder scores nothing while it is
the team's, and is left out. Nothing of the owner's other training is listed. An account on no team lists exactly
what it did.

The three answers a trainer reads for a team site (all_classifiers, feeds_trainer and GET /classifier/<feed_id>) also
say, for the trainer to show:
- who set each of the team's rules, when the rule records it (trained_by, written by apps/analyzer/views.py) and that
  person is on the team now (TeamAccounts.member_names, already read): {"user_id", "username"};
- which team notification rule sends the Focus stories a team site's training decides (FocusRules), read in one Redis
  call from the team's cached rule map, and nothing for a team that has never had a rule."""

from mongoengine.queryset.visitor import Q

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
    classifier_matches_story_feed,
)
from apps.reader.models import UserSubscription
from apps.team.accounts import site_accounts
from apps.team.folders import seat_and_overlay_data
from apps.team.models import TeamNotificationRule
from apps.team.notify_rules import rule_entries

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
# training.py: where a site's classifiers payload (apps/analyzer/models.py get_classifiers_for_user) keeps each kind
# of a ClassifierContext's rules: the context's list, the field holding a rule's value, and the payload's key for a
# plain rule and for a pattern.
PAYLOAD_KINDS = (
    ("authors", "author", "authors", "author_regex"),
    ("titles", "title", "titles", "title_regex"),
    ("tags", "tag", "tags", "tags"),
    ("texts", "text", "texts", "text_regex"),
    ("urls", "url", "urls", "url_regex"),
)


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
        # training.py: the entries of the team's folder rules, and each listed team site's Focus rule (FocusRules), as
        # read_focus_rules finds them.
        self.folder_entries = []
        self.focus_of_site = {}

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
        """A rule's entry in the listing, marked team when it is the team's, with who set it when that is someone on
        the team now, and its folder under the person's own title for it."""
        if id(rule) in self.team_rules:
            entry["team"] = True
            trained_by = trainer(self.accounts, getattr(rule, "trained_by", None))
            if trained_by:
                entry["trained_by"] = trained_by
            if getattr(rule, "scope", "feed") == "folder":
                self.folder_entries.append(entry)
        if id(rule) in self.folder_names:
            entry["folder_name"] = self.folder_names[id(rule)]
        return entry

    def read_focus_rules(self, flat_folders, feed_ids, names):
        """Once every rule's entry is made: which Focus rule each listed team site's training sends (FocusRules), for
        site_entry, and for each team folder rule listed, focus_places, the Focus rules of the sites filed directly in
        its folder, the sites its training scores (apps/analyzer/models.py classifier_matches_story_feed), in the order
        they were made. flat_folders are the person's folders by flat path, feed_ids the listed sites, and names as
        FocusRules.answers takes them. One Redis call for all of them, and nothing for an account on no team.
        """
        if not self.on_team:
            return
        team_feed_ids = self.accounts.team_feed_ids
        folder_sites = {
            id(entry): [
                feed_id for feed_id in flat_folders.get(entry["folder_name"], []) if feed_id in team_feed_ids
            ]
            for entry in self.folder_entries
        }
        asked = list(feed_ids) + [feed_id for sites in folder_sites.values() for feed_id in sites]
        self.focus_of_site = FocusRules(self.accounts, asked).answers(names, self.resolved_folders)
        for entry in self.folder_entries:
            places = {}
            for feed_id in folder_sites[id(entry)]:
                focus_rule = self.focus_of_site.get(feed_id)
                if focus_rule:
                    places.setdefault(focus_rule["rule_id"], focus_rule)
            if places:
                entry["focus_places"] = [places[rule_id] for rule_id in sorted(places)]

    def site_entry(self, feed_id, entry):
        """A site's entry in the listing, marked team when it is a team site the person sees, with the Focus rule its
        training sends when there is one (read_focus_rules)."""
        if self.on_team and feed_id in self.accounts.team_feed_ids:
            entry["team"] = True
            if feed_id in self.focus_of_site:
                entry["focus_rule"] = self.focus_of_site[feed_id]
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


class FocusRules:
    """For the trainer: which of the team's notification rules sends the Focus stories each team site's training
    decides. A site's nearest rule is the one the team's rule map gives it (apps/team/notify_rules.py: the site's own
    rule, or else the nearest folder rule up each chain of folders holding it, an Off rule quieting its chain), and a
    site has one here when that is a Focus rule on a place the person sees, the first made when its folders give it
    two. A rule that reaches nobody and posts to no channel sends nothing, and the map leaves it out. One Redis call
    for every site asked about while the map is cached; nothing is read for an account on no team, nor for a team that
    has never had a rule (Team.notifications_version)."""

    def __init__(self, accounts, feed_ids):
        self.accounts = accounts
        # training.py: {feed_id: (rule id, "folder" or "site", the id of the folder or site it is on)}.
        self.of_site = {}
        if not accounts.team_id or accounts.team.notifications_version is None:
            return
        team_sites = sorted({feed_id for feed_id in feed_ids if feed_id in accounts.team_feed_ids})
        if not team_sites:
            return
        # training.py: the person's team folders and sites, which their request already read (site_accounts).
        _, data = seat_and_overlay_data(accounts.user)
        self.folder_paths = {
            entry["id"]: entry["path"] for entry in data["folders"] if entry["id"] is not None
        }
        self.site_folders = _site_folder_ids(data)
        for feed_id, entries in rule_entries(accounts.team, team_sites).items():
            for entry in entries:
                kind, place_id = entry.place
                seen = kind == "site" or place_id in self.folder_paths
                if entry.trigger == TeamNotificationRule.TRIGGER_FOCUS and seen:
                    self.of_site[feed_id] = (entry.rule_id, kind, place_id)
                    break

    def answers(self, names, resolved_folders=None):
        """{feed_id: {"rule_id", "place", "title"}} of the sites with a Focus rule: place as the client contract's
        section 8 writes a rule's place, and title the place as the person's feed list names it, a folder by its own
        title, the team's top level folder by theirs for it. names(feed_ids) gives {feed_id: (the site's title, the
        person's title for it)} of the sites whose own rule it is, asked once and only for those."""
        site_ids = sorted({place_id for _, kind, place_id in self.of_site.values() if kind == "site"})
        named = names(site_ids) if site_ids else {}
        answers = {}
        for feed_id, (rule_id, kind, place_id) in self.of_site.items():
            if kind == "folder":
                path = self.folder_paths[place_id]
                place = {"kind": "folder", "folder_id": place_id, "folder_path": path}
                title = path[-1] if path else self.accounts.root_title(resolved_folders)
            elif place_id in named:
                feed_title, title = named[place_id]
                place = {
                    "kind": "site",
                    "feed_id": place_id,
                    "feed_title": feed_title,
                    "folder_ids": self.site_folders.get(place_id, []),
                }
            else:
                continue
            answers[feed_id] = {"rule_id": rule_id, "place": place, "title": title}
        return answers


def _site_folder_ids(data):
    """{feed_id: [the ids of the team folders holding the site that the person sees]}, in the order their feed list
    walks them, from what their request already read of the team (apps/team/folders.py overlay_data)."""
    ids_by_path = {tuple(entry["path"]): entry["id"] for entry in data["folders"]}
    holders = {}

    def walk(tree, path):
        folder_id = ids_by_path.get(path)
        for item in tree:
            if isinstance(item, dict):
                for title, subtree in item.items():
                    walk(subtree, path + (title,))
            elif folder_id is not None:
                holders.setdefault(item, []).append(folder_id)

    walk(data["tree"], ())
    return holders


def team_site_names(accounts, feed_ids):
    """{feed_id: (the site's title, the team's title for it)} of these team sites, from the subscriptions of the
    account holding them, in one query: FocusRules.answers' names for an answer that read neither."""
    rows = UserSubscription.objects.filter(user_id=accounts.owner_id, feed_id__in=list(feed_ids)).values_list(
        "feed_id", "user_title", "feed__feed_title"
    )
    return {feed_id: (feed_title, user_title or feed_title) for feed_id, user_title, feed_title in rows}


def trainer(accounts, user_id):
    """Who set a rule of the team's, {"user_id", "username"}, while they are on the team (TeamAccounts.member_names,
    read with the person's team), or None for a rule that records nobody or someone who has left."""
    username = getattr(accounts, "member_names", {}).get(user_id) if user_id else None
    return {"user_id": user_id, "username": username} if username else None


def trainers_by_feed(accounts, context, feed_ids):
    """{feed_id: {payload key: {value: who set it}}} of the team sites' rules that name who set them (trainer), under
    the key and value the site's classifiers payload scores each rule under (apps/analyzer/models.py
    get_classifiers_for_user, of this ClassifierContext, the team's), so a client finds who set a rule with the keys it
    reads the rule's score with. The payload keeps one score for a value, the last rule's of its kind, and so does
    this: a rule that names nobody takes the name away. A site whose rules name nobody is left out."""
    named = {}
    for feed_id in feed_ids:
        trainers = {}
        for rule in context.feeds:
            if rule.feed_id == feed_id:
                _name_trainer(accounts, trainers, "feeds", rule.feed_id, rule)
        for listed, field, plain_key, pattern_key in PAYLOAD_KINDS:
            for rule in getattr(context, listed):
                if _in_payload(context, rule, feed_id):
                    key = pattern_key if getattr(rule, "is_regex", False) else plain_key
                    _name_trainer(accounts, trainers, key, getattr(rule, field), rule)
        trainers = {key: values for key, values in trainers.items() if values}
        if trainers:
            named[feed_id] = trainers
    return named


def _in_payload(context, rule, feed_id):
    """Whether a site's classifiers payload of the context lists the rule, as get_classifiers_for_user picks them."""
    if not classifier_matches_story_feed(rule, feed_id, context.folder_feed_ids):
        return False
    scope = getattr(rule, "scope", "feed")
    if context.sent_folder_paths is None or scope == "feed":
        return True
    return scope == "folder" and rule.folder_name in context.sent_folder_paths


def _name_trainer(accounts, trainers, key, value, rule):
    person = trainer(accounts, getattr(rule, "trained_by", None))
    values = trainers.setdefault(key, {})
    if person:
        values[value] = person
    else:
        values.pop(value, None)
