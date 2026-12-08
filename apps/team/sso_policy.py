"""Single sign-on and everything on the team's Security tab belong to Premium Team Enterprise. Every single sign-on
endpoint asks enterprise_refusal first and answers its refusal as it is (apps/team/sso_views.py), and every change
asks it again under the team row lock (apps/team/sso_domains.py), so a team that is not an active Premium Team
Enterprise team changes nothing here, whatever its client shows."""

from django.utils.translation import gettext_lazy

from apps.team.models import Team

ENTERPRISE_ONLY = "enterprise_only"

# sso_policy.py: one reason for every team that can't use single sign-on, with the sentence that fits why: its plan is
# Premium Team, or its plan has ended.
NOT_ENTERPRISE_MESSAGE = gettext_lazy("Single sign-on is part of Premium Team Enterprise.")
ENDED_MESSAGE = gettext_lazy("This team's plan has ended, so its single sign-on can't be changed right now.")


def is_enterprise(team):
    """Whether the team may use single sign-on: an active Premium Team Enterprise team with an owner."""
    return (
        team.plan == Team.PLAN_TEAM_ENTERPRISE and team.status == Team.STATUS_ACTIVE and bool(team.owner_id)
    )


def enterprise_refusal(team):
    """None for an active Premium Team Enterprise team, else the refusal to answer:
    {"code": -1, "reason": "enterprise_only", "message": <one sentence in the reader's language>}."""
    if is_enterprise(team):
        return None
    ended = team.plan == Team.PLAN_TEAM_ENTERPRISE
    return {
        "code": -1,
        "reason": ENTERPRISE_ONLY,
        "message": str(ENDED_MESSAGE if ended else NOT_ENTERPRISE_MESSAGE),
    }
