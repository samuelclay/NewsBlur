"""What the team's Activity records of relevance (apps/relevance/reset.py). Kept among the team's own modules, as
every action the team logs is, so the team dialog's sentences for them are checked against the actions logged here
(node/tests/team_dialog.test.js)."""

from apps.team.models import TeamActivity


def log_relevance_reset(team, actor):
    """Record in the team's Activity that actor reset the team's relevance: every press, what the team's reading,
    saves and shares taught it, and what it learned from them are forgotten, and it learns again from then on.
    """
    return TeamActivity.log(team, actor, "relevance_reset")
