"""Forgetting the relevance scores kept from training that has changed, so a kept score never outlives the training it
was computed from.

A kept score (apps/relevance/scorer.py) holds the tier its story's own training decided when it was computed: a like
on its title, author, tags, text or URL, a Hide, an AI filter's verdict. A new profile revision marks it stale, but a
change to training alone does not, so every way training is saved, changed or removed calls forget_trained_scores
once its change is saved, and the kept scores that change can reach are forgotten at once (scorer.py forget_scores):
the next ask scores those stories with the training as it is.

What each change forgets, by whose taste ranks the sites it covers (apps/relevance/access.py relevance_profile_for):
- training on one site, or an AI filter's verdict on a story (sites, stories): that site's scores, or that story's,
  in the profile that ranks the site for the person, the team's on the owner's account for a team site they see and
  their own for any other;
- training on one of the person's own folders (own): those sites' scores in their own profile;
- training on a team folder (team): those sites' scores in the team's profile, on the owner's account;
- training for all sites (own=True): every score of the person's own profile, never a team's, since nobody's
  training for all sites scores a team's sites;
- every rule an account holds, as when an account removes its training in bulk (everything): every score of its own
  profile and, when it owns its team, every score of the team's, whose training it holds.
- an AI filter on a folder or on all sites that was deleted (folder_prompt): its folder's sites in the profile its
  folder belongs to, the team's for a team folder and the person's own otherwise, or every score of the person's own
  profile for one on all sites, the folder's sites read only once someone uses relevance.
A rule trained from a blurblog scores only in that blurblog, which relevance doesn't rank, so it forgets nothing.

Each change to training also asks for its forgotten sites' scores to be computed again in the background, and for
the lists open in relevance order that it reaches to be told to sort again (apps/relevance/rescoring.py), in the
round trip that forgets them. An AI filter's verdict on a story forgets that story's score only: the verdict comes
with the story, which its lists score when they open or meet it as a new arrival.

What it costs. A free or Premium account asks nothing, decided from the profile its request has already read. An
account with relevance asks one ZMSCORE of RLVa, the accounts that use relevance, for itself and, when the change can
reach its team's profile, the team owner, and stops there when none of them uses relevance. When one does, it forgets
with at most two more round trips for each of the two profiles a change can reach, however many sites it covers: one
SMEMBERS of the profile's sites for a change to every site, and one pipeline of a DEL of every site's hash and an SREM
from that list, or of an HDEL per site for stories, each forgetting led by an HSET and an EXPIRE of the sites' new
score generation (scorer.py), so a scoring that read the training before the change keeps nothing of it, and, but for
an AI filter's verdicts, followed by the three commands that ask for the rescoring (rescoring.py ask_rescore), in the
same round trip."""

from django.contrib.auth.models import User

from apps.relevance.access import RelevanceProfileKey, profile_has_relevance
from apps.relevance.models import SCOPE_PERSONAL, relevance_accounts_among, team_scope
from apps.team.accounts import feed_id_of, site_accounts


def forget_trained_scores(
    person, accounts=None, sites=(), own=(), team=(), everything=False, stories=(), folder_prompt=None
):
    """Forget the kept relevance scores a change to training can reach, as the module docstring lays out, once the
    change is saved, and return how many sites' scores, or for stories how many stories' scores, were kept.

    person is whose training changed: the User who trained, or the account's Profile, which is all a fetch has for an
    AI filter's verdicts. accounts is their apps/team/accounts.py SiteAccounts when the caller has it, and is read here
    only once someone uses relevance. sites are the sites whose own training changed; own and team the sites of one
    of the person's own folders and of a team folder whose training changed, or True for every site of that profile;
    everything a change to every rule their account holds; stories the story hashes whose own training changed, an AI
    filter's verdicts; folder_prompt an AI filter on a folder or on all sites (apps/analyzer/models.py
    MClassifierPrompt) that was deleted, whose folder's sites are read here once someone uses relevance."""
    if not (sites or own or team or everything or stories or folder_prompt):
        return 0
    profile = person.profile if isinstance(person, User) else person
    if not profile_has_relevance(profile):
        return 0
    asked = {profile.user_id}
    if accounts is not None and accounts.team_id and accounts.owner_id:
        asked.add(accounts.owner_id)
    using = relevance_accounts_among(asked)
    if not using:
        return 0

    # forgetting.py: imported here, so a request that trains reads the scorer's module only once someone uses
    # relevance.
    from apps.relevance.rescoring import ask_rescore
    from apps.relevance.scorer import forget_scores

    if accounts is None:
        accounts = site_accounts(person if isinstance(person, User) else profile.user)
    if folder_prompt is not None:
        own, team = _prompt_folder_sites(accounts, folder_prompt, own, team)
    own_key = RelevanceProfileKey(profile.user_id, SCOPE_PERSONAL)
    team_key = None
    if accounts.team_id and accounts.owner_id:
        team_key = RelevanceProfileKey(accounts.owner_id, team_scope(accounts.team_id))

    def ranking(feed_id):
        """The profile that ranks a site for the person."""
        return team_key if team_key and accounts.is_team_site(feed_id) else own_key

    every_site = set()
    named = {}
    if own is True or everything:
        every_site.add(own_key)
    elif own:
        named.setdefault(own_key, set()).update(int(feed_id) for feed_id in own)
    if team_key and (team is True or (everything and getattr(accounts, "is_owner", False))):
        every_site.add(team_key)
    elif team_key and team:
        named.setdefault(team_key, set()).update(int(feed_id) for feed_id in team)
    for feed_id in sites:
        named.setdefault(ranking(feed_id), set()).add(int(feed_id))
    by_story = {}
    for story_hash in stories:
        by_story.setdefault(ranking(feed_id_of(story_hash)), set()).add(story_hash)

    forgotten = 0
    for key in sorted(set(named) | every_site | set(by_story)):
        if key.account_id not in using:
            continue
        if key in every_site:
            forgotten += forget_scores(key, also=ask_rescore(key))
            continue
        if key in named:
            forgotten += forget_scores(key, sorted(named[key]), also=ask_rescore(key, named[key]))
        if key in by_story:
            forgotten += forget_scores(key, story_hashes=sorted(by_story[key]))
    return forgotten


def _prompt_folder_sites(accounts, prompt, own, team):
    """(own, team) as forget_trained_scores takes them, with what a deleted AI filter on a folder or on all sites
    covers added: on all sites, every site of the person's own profile, since nobody's filter for all sites scores a
    team's sites; on one of the team's folders, kept on the owner's account (apps/team/accounts.py
    holds_team_prompt), that folder's sites in the team's; on one of the person's own folders, its sites in their
    own. A folder covers the sites filed directly in it (apps/analyzer/models.py load_folder_feed_ids)."""
    if not prompt.folder_id:
        return True, team
    # forgetting.py: the person's folders with their team's, read only once someone uses relevance.
    from apps.reader.folders import resolve_folders

    resolved = resolve_folders(accounts.user)
    if accounts.team_id and accounts.holds_team_prompt(prompt):
        if team is True:
            return own, team
        path = accounts.sent_folder_name(prompt.folder_id, resolved)
        return own, sorted(set(team or ()) | set(resolved.flatten_folders().get(path, ())))
    if own is True:
        return own, team
    return sorted(set(own or ()) | set(resolved.flatten_folders().get(prompt.folder_id, ()))), team
