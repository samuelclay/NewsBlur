"""A notification setting on a team site. Every MUserFeedNotification is its holder's own: a teammate's setting on a
team site is theirs, changed only by them (apps/notifications/views.py) and sent only to them, and the team owner's is
the owner's own. A team site is held on the owner's account (apps/team/accounts.py), and a teammate holds no
subscription of their own for it, so a teammate's setting on one is sent on the team's subscription, read as theirs:
the site's stories are scored with the team's training, as the site is scored when they read it, and go under the
team's title for the site to their own devices, email address and plan."""

from apps.reader.models import UserSubscription
from apps.team.accounts import site_accounts


def holding_subscription(user, feed_id):
    """The subscription holding a site for the person, or None when nothing holds it for them: their own, read as
    sending a site's notifications always read it, or for a team site they see, the team's on the owner's account,
    whose training a setting of theirs on the site is scored with. Nothing more is read for an account without Premium
    Pro, and an account with it pays its seat lookup (apps/team/accounts.py site_accounts)."""
    accounts = site_accounts(user)
    if accounts.state_user_id(feed_id) != user.pk:
        return accounts.subscription(feed_id)
    try:
        return UserSubscription.objects.get(user=user.pk, feed=feed_id)
    except UserSubscription.DoesNotExist:
        return None


def sending_subscription(usersub, user):
    """The subscription a notification of usersub's site is sent on to the person: usersub when it is theirs, and for
    the team's a copy that is never saved, read as theirs, so the site keeps the team's title and everything checked
    and sent is theirs: their email address, plan and language (usersub.user)."""
    if usersub.user_id == user.pk:
        return usersub
    return UserSubscription(
        user=user,
        feed=usersub.feed,
        user_title=usersub.user_title,
        is_trained=usersub.is_trained,
    )
