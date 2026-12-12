"""Who may use relevance, and whose taste ranks each site for them.

Relevance comes with Premium Archive and up: Premium Archive, Archive Extra, Premium Pro and both team plans, whose
seats all carry Premium Pro. For any other account has_relevance is the only question asked, from the profile the
request has already read, and every caller stops there, so a free or Premium account makes no query and no Redis
command for relevance anywhere.

The taste that ranks a site is a profile, (account, scope). A site in a team folder the person sees is ranked by the
team's taste, kept on the team owner's account in that team's own scope (apps/relevance/models.py team_scope), so
every teammate who sees it teaches the same ranking and reads it, and another team the same account owns before or
after keeps a taste of its own. Any other site is the person's own, ranked by their own taste in the personal scope.
That is the rule for which account serves each site (apps/team/accounts.py site_accounts), which an account on no
team answers without a query."""

from collections import namedtuple

from apps.relevance.models import SCOPE_PERSONAL, is_team_scope, team_scope
from apps.team.accounts import feed_id_of, site_accounts

# access.py: whose taste ranks a site, the account it is kept on and its scope.
RelevanceProfileKey = namedtuple("RelevanceProfileKey", ["account_id", "scope"])


def has_relevance(user):
    """Whether this account may use relevance: Premium Archive and up."""
    return profile_has_relevance(user.profile)


def profile_has_relevance(profile):
    """has_relevance from an account's Profile, for code that has read only the profile."""
    return profile.is_archive


def relevance_profile_for(user, feed_id):
    """The profile whose taste ranks this site, a feed id or a story hash, for this person (RelevanceProfileKey), or
    None for an account without relevance: the team owner's account in the team's own scope for a team site in a
    folder they see, and their own account in the personal scope for any other site."""
    if not has_relevance(user):
        return None
    accounts = site_accounts(user)
    if accounts.is_team_site(feed_id_of(feed_id)):
        return RelevanceProfileKey(accounts.owner_id, team_scope(accounts.team_id))
    return RelevanceProfileKey(user.pk, SCOPE_PERSONAL)


def reading_teaches(user, key, feed_id):
    """Whether this person's reading of this site, a feed id or a story hash, teaches the profile key that ranks it
    for them (relevance_profile_for): always on their own profile, and on their team's only for a site they read in a
    shared or read receipts folder, whose reads the team records with who read them (apps/team/accounts.py
    records_reads). Reading in personal folders alone is the person's own, so it teaches the team nothing, while what
    they press, save and share there still does. Asks nothing that finding the profile didn't."""
    if not is_team_scope(key.scope):
        return True
    return site_accounts(user).records_reads(feed_id_of(feed_id))
