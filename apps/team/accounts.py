"""Which account serves each site for the person making a request.

A team is its owner's account. A team site, a site in a team folder, is the owner's UserSubscription: its read state,
counts, mute, title and training are the owner's, and a teammate holds nothing for it. For the person asking, the
owner's account serves the sites in the team folders they can see (apps/team/folders.py overlay_data), and their own
account serves everything else, so a site named by any other feed id is theirs, where they usually follow nothing.
That is the whole access rule. Nothing here hands out a row of another account but the owner's, and only for those
sites (TeamAccounts._through_owner). A seat that ends, a team that lapses or a folder hidden from someone stops serving
the owner's rows on their next request: the seat is read on every request, and what they can see is cached under the
team's folders_version, which each of those changes raises.

For each site two accounts are asked for. read_user_id is the account whose read state the person reads and marks,
and state_user_id the one whose subscription holds the site's title, mute and training. In a shared team folder both
are the owner. A site whose most shared mode among the folders the person sees is read receipts or personal keeps the
person's own read state, on a subscription of theirs the team keeps for it (apps/team/read_rows.py), and everything
else the owner's: reading lays the owner's title, mute, auto mark read days and training over that subscription
(read_subscription, subscriptions), and the team's read state is served in its place until it has started from the
team's, which a mark of theirs starts first (marking_subscription, ensure_read_rows).

What is kept under a team folder's place, its training and its auto mark read setting, is the team's too, kept on
the owner's account under the owner's flat path for the folder. A teammate may see the team's top level folder under
another title (TeamMember.folder_title), so a folder they name is taken to the owner's path (team_folder), and a path
of the team's is sent to them under their own title (sent_folder_name).

Reader code imports this module where it needs it, as it does apps/team/sites.py, since this module imports
apps.reader.models."""

import contextlib
from collections import namedtuple

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Subquery

from apps.reader.folders import retitled_path, tree_feed_ids
from apps.reader.models import (
    MCustomFeedIcon,
    MFolderAutoMarkRead,
    UserSubscription,
    has_unread,
    unread_filter,
)
from apps.rss_feeds.models import MStory
from apps.team import months, story_state
from apps.team.credits import forget_readers
from apps.team.folders import (
    OWNER_PROFILE_DEFERRED,
    forget_seat,
    seat_and_overlay_data,
    team_site_map,
)
from apps.team.models import (
    TeamFeed,
    TeamFolder,
    TeamMember,
    TeamMonthlyReader,
    TeamReadRow,
    TeamSiteMute,
)
from apps.team.read_rows import lay_over, start_own_read_states
from apps.team.reads import (
    read_time,
    reader_message,
    receipts_key,
    team_reads,
    write_team_reads,
)

# accounts.py: a team folder a request names (TeamAccounts.team_folder): reader, its flat path in the person's feed
# list, and owner, the flat path the team keeps its training and settings under on the owner's account.
TeamFolderPath = namedtuple("TeamFolderPath", ["reader", "owner"])

# accounts.py: where a User instance keeps its SiteAccounts for the rest of its request.
ACCOUNTS_MEMO = "_site_accounts"


def site_accounts(user):
    """Which account serves each site for this User (SiteAccounts), kept by the instance for the rest of its request,
    so every helper the request passes it to shares one. Nothing is read for an account without Premium Pro, which
    every teammate holds (apps/team/grants.py). An account with it pays the seat lookup its feed list already makes
    (apps/team/folders.py seat_of), which resolving its folders in the same request shares, and a teammate one cache
    read of the team folders they see."""
    accounts = getattr(user, ACCOUNTS_MEMO, None)
    if accounts is None:
        accounts = _site_accounts(user)
        setattr(user, ACCOUNTS_MEMO, accounts)
    return accounts


def _site_accounts(user):
    if not user.profile.is_pro:
        return SiteAccounts(user)
    seat, data = seat_and_overlay_data(user)
    if not seat:
        return SiteAccounts(user)
    return TeamAccounts(user, seat, data)


def forget_site_accounts(user):
    """Drop what a User instance kept for its request (site_accounts, apps/team/folders.py seat_of), for a request
    that changes the team and then reads the team again for its response."""
    forget_seat(user)
    if hasattr(user, ACCOUNTS_MEMO):
        delattr(user, ACCOUNTS_MEMO)


def feed_id_of(item):
    """The site an item names, as an int: a feed id, a Feed, or a story hash ("<feed id>:<hash>"). None for an item
    that names no site, such as "social:3" or "river:"."""
    if isinstance(item, int):
        return item
    if hasattr(item, "pk"):
        return item.pk
    try:
        return int(str(item).split(":")[0])
    except ValueError:
        return None


class SiteAccounts:
    """For an account on no active team: its own account serves every site, and each method makes exactly the query
    the code it stands in for made."""

    team_id = None
    owner_id = None
    # accounts.py: the sites in the team folders the person sees, in any read mode.
    team_feed_ids = frozenset()
    # accounts.py: those whose read state the person shares with the team, the sites they see in a shared folder.
    shared_feed_ids = frozenset()
    # accounts.py: whether any site the person reads is served by another account, the team owner's. Code that
    # reads stories runs as it always has while this is false (apps/reader/models.py UserSubscription.subs_for_feeds).
    through_owner = False
    # accounts.py: the sites whose reads the team sees, those the person sees in a shared or read receipts folder: the
    # team records who read each of their stories and when (apps/team/reads.py).
    recorded_feed_ids = frozenset()
    # accounts.py: the team sites whose read state the person keeps on their own, those whose most shared mode among
    # the folders they see is read receipts or personal (apps/team/read_rows.py).
    own_read_feed_ids = frozenset()

    def __init__(self, user):
        self.user = user
        self.user_id = user.pk

    def read_user_id(self, feed_id):
        """The account whose read state of this site the person reads and marks."""
        return self.user_id

    def state_user_id(self, feed_id):
        """The account whose subscription to this site holds its counts, title, mute and training for the person."""
        return self.user_id

    def is_team_site(self, feed_id):
        return feed_id_of(feed_id) in self.team_feed_ids

    def reads_through_owner(self, feed_id):
        """Whether the person reads and marks this site's read state on another account's subscription, their team
        owner's, rather than on a subscription of their own."""
        return self.read_user_id(feed_id) != self.user_id

    def reads_with_team(self, feed_id):
        """Whether this site's read state is the team's: one the person sees in a shared team folder, held on the
        owner's subscription, whoever of the team marks it."""
        return feed_id_of(feed_id) in self.shared_feed_ids

    def records_reads(self, feed_id):
        return feed_id_of(feed_id) in self.recorded_feed_ids

    def keeps_own_read_state(self, feed_id):
        """Whether the person keeps their own read state of this team site, in a read receipts or personal folder,
        with everything else of it the team's (apps/team/read_rows.py)."""
        return feed_id_of(feed_id) in self.own_read_feed_ids

    def serves_marks(self, feed_id):
        """Whether a mark of this site's stories by the person goes to the subscription marking_subscription hands
        out, rather than to their own looked up as it always has been: a team site, read through the owner's or on a
        read state of their own the team keeps."""
        return self.reads_through_owner(feed_id) or self.keeps_own_read_state(feed_id)

    def read_subscription(self, feed):
        """The subscription that holds the person's read state of this site as reading it serves it (subscription for
        everything but a team site whose read state they keep on their own)."""
        return self.subscription(feed)

    def marking_subscription(self, feed):
        """The subscription a mark of this site's stories by the person changes (serves_marks): the owner's for a team
        site read through it, and for one whose read state they keep on their own, theirs, started from the team's
        first if it hasn't started (ensure_read_rows)."""
        return self.subscription(feed)

    def ensure_read_rows(self, items):
        """Start the person's own read state of each team site among these feed ids, Feeds or story hashes that they
        keep their own read state of and whose own read state hasn't started, as a copy of the team's
        (apps/team/read_rows.py start_own_read_states), before a mark changes it. Nothing for anything else.
        """

    def dirty_read_rows(self, feed_ids):
        """Mark for a recount every teammate's own read state of these team sites, after a change to the team's
        training, mute or auto mark read setting of them, which counts every one of them (apps/team/read_rows.py).
        No query for a site nobody keeps their own read state of."""

    def site_story_ids(self, feed_id, story_ids):
        """Of these story ids sent for one site, the ones it marks for the person. On a subscription of their own,
        every one, as the reader has always taken them. Through another account's subscription only the site's own
        stories, an old style story id or a hash of this site, so a hash of any other site writes, records and tells
        nothing on that account."""
        return story_ids

    def subscription(self, feed):
        """The subscription that holds this site, a Feed or a feed id, for the person, or None. Their own is found as
        UserSubscription.objects.get finds it, through a site merged into another too."""
        try:
            return UserSubscription.objects.get(user=self.user, feed=feed)
        except UserSubscription.DoesNotExist:
            return None

    def subscriptions(
        self,
        *filters,
        feed_ids=None,
        select_feed=False,
        only=None,
        unread_counts=None,
        state_rows=False,
        **lookups
    ):
        """The subscriptions that hold the person's sites, as a list: filtered by Q objects and field lookups as
        UserSubscription.objects.filter filters, to those with an unread story in any of unread_counts when given
        (apps/reader/models.py unread_filter), to feed_ids when any are given, with each site's Feed read alongside
        when select_feed, and reading only these fields when only names them. One query. state_rows asks for the
        subscriptions holding each site's title, mute and training rather than the person's read state of it, which
        differ only for a team site whose read state the person keeps on their own."""
        if unread_counts:
            filters = (unread_filter(unread_counts),) + filters
        return list(self._own_rows(filters, feed_ids, select_feed, lookups, only))

    def subscribed_feed_ids(self, *filters, **lookups):
        """The feed ids of subscriptions(*filters, **lookups), without reading the rows. One query."""
        return list(self._own_rows(filters, None, False, lookups).values_list("feed_id", flat=True))

    def owner_feed_ids(self, *filters, **lookups):
        """The feed ids of the team owner's subscriptions, filtered as subscriptions() filters, to the team sites the
        person reads through the owner's account, for a place that has read the person's own already: none, and no
        query, for anyone else."""
        return []

    def classifier_contexts(self, trained_feed_ids, feed_ids, feed_id=None, resolved_folders=None):
        """The training each story of these sites is scored with (ClassifierContexts). trained_feed_ids are those
        whose subscription is trained, feed_id the one site of a single site's view when its subscription is, and
        resolved_folders the person's folders (apps/reader/folders.py resolve_folders) when the view has them. For
        the person's own sites, exactly what the story views read for them: their classifiers, and with folder or
        global training every scoped classifier of theirs and their folders."""
        from apps.analyzer.models import ClassifierContext

        personal = ClassifierContext(
            self.user, trained_feed_ids=trained_feed_ids, feed_id=feed_id, resolved_folders=resolved_folders
        )
        return ClassifierContexts(personal)

    def _own_rows(self, filters, feed_ids, select_feed, lookups, only=None):
        rows = UserSubscription.objects.select_related("feed") if select_feed else UserSubscription.objects
        rows = rows.filter(*filters, user=self.user, **lookups)
        if feed_ids:
            rows = rows.filter(feed__in=feed_ids)
        if only:
            rows = rows.only(*only)
        return rows

    def site_count(self):
        """How many sites the person follows, muted ones included. One query."""
        return UserSubscription.objects.filter(user=self.user).count()

    def site_titles(self, feed_ids=None, **lookups):
        """{feed id: the name the person gave the site} of their sites among feed_ids, or of all of them, filtered by
        field lookups as subscriptions() filters, for the sites that have one: for a team site they see, the name the
        team gave it. One query, the one the story views have always made for the person's own names."""
        if feed_ids is not None:
            lookups["feed_id__in"] = feed_ids
        rows = UserSubscription.objects.filter(user=self.user, **lookups)
        return dict(
            rows.exclude(user_title__isnull=True).exclude(user_title="").values_list("feed_id", "user_title")
        )

    def split(self, items, by="read"):
        """{account user id: [items]}: feed ids or story hashes grouped by the account that serves each, by its read
        state (read_user_id) or by everything else (state_user_id), each group in the order given. With no items,
        the person's own account with none."""
        return {self.user_id: list(items)}

    def read_channels(self, feed_ids):
        """The usernames whose open clients must hear that the person's read state of these sites changed."""
        return [self.user.username]

    def state_channels(self, feed_ids):
        """The usernames whose open clients must hear that a mute, a title or training on these sites changed."""
        return [self.user.username]

    def teammates_reading(self, feed_ids):
        """{username: [feed ids]}: everyone but the person whose read state of some of these sites is the team's,
        each with those sites."""
        return {}

    def teammates_seeing(self, feed_ids):
        """{username: [feed ids]}: everyone but the person who sees some of these sites in a team folder, each with
        those sites."""
        return {}

    def write_reads(self, pipeline, story_hashes, last_read=True):
        """Into a pipeline that writes the read state: that the person read these stories now, for the ones whose
        site's reads the team sees (apps/team/reads.py write_team_reads), and everyone told of the read hears that
        the person read them (announce_readers). Whether it wrote anything."""
        return False

    def record_reads(self, story_hashes, last_read=True):
        """write_reads in a pipeline of its own, sent only when it has something to write. Only the stories the
        person reads for the first time are announced, since an app may send every story it has read on each sync.
        """

    def note_reading(self, story_hashes=None):
        """The person is about to read stories they mark read one by one, or a story they share for the first time, on
        a site of the team's or their own: for a teammate the team's billing counts them active in this span
        (apps/team/models.py TeamMonthlyReader). The code that marks stories calls this before it marks any, so a
        failure here leaves them unread for the client to send again. With story_hashes, those it is about to mark,
        only a story the person hasn't read counts: one not yet in their read state of its site, or a team story the
        team's record of who read it doesn't name them for. Without, the caller knows one is new. Marking a whole site,
        a folder or everything read is not reading and doesn't call this. Nothing, and no query or Redis command, for
        an account on no team."""

    def reading_together(self):
        """A context for note_reading and the change that makes the reading, such as a new share (apps/api/views.py
        share_story), so either both happen or neither does: a transaction while a teammate's span is unrecorded, which
        a refused change rolls the record back with, and nothing at all, not even a savepoint, for anyone else.
        """
        return contextlib.nullcontext()

    def note_share_found(self, shared_date):
        """A share the person made already, which a request finds again, such as a try sent again after its share was
        saved and the transaction holding its record of the month didn't commit (reading_together). It counts as
        their reading, recorded now as its making would have recorded it (note_reading), only when it was made in the
        team's current span while they held their seat; changing a share from an earlier span, or one made before they
        joined, is not reading. shared_date is the share's, in UTC as apps/social/models.py MSharedStory keeps it.
        Nothing, and no query, for an account on no team."""

    def announce_reads(self, story_hashes, unread=False):
        """Tell everyone else who reads the team's read state of these stories' sites that they are now read, or
        unread, as the person's own clients are told: story:read or story:unread for each, then feed: for each site.
        Nothing for a site whose read state isn't the team's."""

    def announce_readers(self, story_hashes, now=None, unread=False):
        """Tell everyone whose story lists show who read these stories (receipt_channels) that the person read them, or
        marked them unread, at now: one message for each site whose reads the team sees (apps/team/reads.py
        reader_message), beside the story:read or story:unread those who share its read state hear. Nothing for any
        other site."""

    def attach_team_reads(self, stories):
        """Give each story payload of a site whose reads the team sees team_reads, who on the team read it and when
        ([[user id, Unix time], ...], first reader first), in one Redis round trip for them all. {user id: username}
        of the readers on the page who are no longer on the team, for the story list to name them, in one query and
        only when there are any: an account since deleted has no name and is left out."""
        return {}

    def attach_team_stories(self, stories, former_names):
        """Give each story payload of a team site the person sees team_story, the team's state of the story: who
        claimed it, its assignment, status, must read, reactions and how many comments it has (apps/team/story_state.py
        attach), in one query for the page once the team has acted on any story. Returns former_names, the names
        attach_team_reads returned, with anyone the page's team_story names who has left the team added, for the
        story list's team_former_readers. Nothing, and no query or Redis command, for an account on no team.
        """
        return former_names

    def announce_state(self, feed_ids, message):
        """Tell the open clients of everyone who sees these sites (state_channels) that their mute, title, icon,
        settings or training changed: message is what every client already handles and names no site, reload:feeds.
        A message naming sites goes through announce_sites, so each person hears only the sites they see.
        """
        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        for channel in self.state_channels(feed_ids):
            ps.publish(channel, message)

    def announce_sites(self, feed_ids, message):
        """Tell the open clients of everyone who sees these sites that their training, and so their counts, changed,
        with the feed: message every client already handles. The person's own clients are told message, as they have
        always been, and everyone else who sees some of these sites in a team folder (teammates_seeing) is told
        feed:<those sites>, so nobody hears the id of a site of the person's own, or of a team site hidden from them.
        """
        redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).publish(self.user.username, message)

    def team_folder(self, folder, resolved_folders):
        """For a folder a request names, by its flat path or its own title as the folder endpoints take either:
        where the team keeps what is set on it (TeamFolderPath), when it is a team folder the person sees and names
        none of their own folders, or None when it is the person's own to keep. resolved_folders are the person's
        folders (apps/reader/folders.py resolve_folders)."""
        return None

    def holds_team_prompt(self, prompt):
        """Whether an AI prompt (apps/analyzer/models.py MClassifierPrompt) is the team's training on a team site or a
        team folder the person sees, kept on the owner's account."""
        return False

    def feed_icons(self):
        """The feed list's feed_icons, {feed id: custom icon}, of the person's sites: their own, and for each team
        site the team's (apps/reader/models.py MCustomFeedIcon). One query for an account on no team."""
        return {
            str(icon.feed_id): icon.to_json()
            for icon in MCustomFeedIcon.get_feed_icons_for_user(self.user_id)
        }

    def folder_auto_mark_read(self, resolved_folders):
        """The feed list's folder_auto_mark_read, {folder title: setting}: the person's own folder settings, and for
        the team's folders the team's, under the titles the person's feed list gives them. One query for an account
        on no team."""
        return {
            setting.folder_title: setting.to_json()
            for setting in MFolderAutoMarkRead.get_folder_settings_for_user(self.user_id)
        }

    def site_mutes(self, feed_ids):
        """{feed id: who muted it for the team, {"user_id", "username", "date"}} for the team sites among these
        that a teammate muted for the team (apps/team/models.py TeamSiteMute)."""
        return {}


class TeamAccounts(SiteAccounts):
    """For someone holding a seat on an active team. The team's owner holds every team site in subscriptions of
    their own, so for them only the channels differ from SiteAccounts. A teammate reads each team site they see
    through the owner's subscription. Their own subscription to the same site, if they kept one, rests while it is a
    team site of theirs: it is left out, nothing here writes it, and once the site is no team site of theirs it holds
    the site again with the state it kept.

    While a hand over moves the team's state to the new owner's account (apps/team/state_move.py), the previous
    owner's account holds it still (Team.state_user), and owner_id, owner and is_owner name that account: everyone,
    the new owner among them, reads and writes the team's sites there until the move switches them over. The account
    is read in one query then, and in none the rest of the time, when the seat's team names the owner.

    Each subscription carries the account it is read as, so a recount runs as that account: the person's own as the
    requesting User, and the owner's as the owner's User from the seat, one instance shared by all of them."""

    def __init__(self, user, seat, data):
        super().__init__(user)
        self.seat = seat
        self.team = seat.team
        self.team_id = self.team.pk
        self.owner_id = self.team.state_holder_id
        self.owner = self.team.owner if self.owner_id == self.team.owner_id else _state_holder(self.owner_id)
        self.is_owner = self.user_id == self.owner_id
        self.team_feed_ids = frozenset(tree_feed_ids(data["tree"]))
        self.shared_feed_ids = frozenset(
            feed_id for feed_id, mode in data["site_modes"].items() if mode == TeamFolder.MODE_SHARED
        )
        # accounts.py: site_modes holds the sites the person sees in shared and read receipts folders.
        self.recorded_feed_ids = frozenset(data["site_modes"])
        # accounts.py: the account holding the team's sites reads the team's own subscription in every mode.
        self.own_read_feed_ids = frozenset() if self.is_owner else self.team_feed_ids - self.shared_feed_ids
        # accounts.py: the sites whose own read state of the person's has started (TeamReadRow), as far as the request
        # has asked (ensure_read_rows).
        self._started_read_sites = set()
        # accounts.py: everyone on the team now, whom the feed list names (apps/team/folders.py overlay_data).
        self.member_ids = frozenset(member["user_id"] for member in data["members"])
        # accounts.py: and their usernames, for naming who did something of the team's (apps/team/saves.py).
        self.member_names = {member["user_id"]: member["username"] for member in data["members"]}
        self.through_owner = not self.is_owner and bool(self.team_feed_ids)
        self._site_map = None
        # accounts.py: the team folders the person sees, each by its titles below the team's top level folder,
        # which is [] (apps/team/folders.py overlay_data).
        self.overlay_data = data
        self.team_folder_paths = [entry["path"] for entry in data["folders"]]
        self._owner_root_title = None

    def read_user_id(self, feed_id):
        if self.is_owner or feed_id_of(feed_id) in self.shared_feed_ids:
            return self.owner_id
        return self.user_id

    def state_user_id(self, feed_id):
        return self.owner_id if self.is_team_site(feed_id) else self.user_id

    def subscription(self, feed):
        if self.is_owner or not self.is_team_site(feed):
            subscription = super().subscription(feed)
            if subscription:
                subscription.user = self.user
            return subscription
        # accounts.py: the owner's row for this very site, never one a merge points to instead
        # (UserSubscriptionManager.get), which may be no team site of the person's.
        rows = self._through_owner(
            UserSubscription.objects.filter(user_id=self.owner_id, feed_id=feed_id_of(feed))
        )
        return rows[0] if rows else None

    def subscriptions(
        self,
        *filters,
        feed_ids=None,
        select_feed=False,
        only=None,
        unread_counts=None,
        state_rows=False,
        **lookups
    ):
        """For a teammate, a team site whose read state they keep on their own is listed as their own subscription
        with the team's columns laid over it once it has started, and as the owner's until then: one more query for
        those subscriptions, and the owner's are then read without unread_counts, which are asked of whichever
        subscription is listed."""
        counts = (unread_filter(unread_counts),) if unread_counts else ()
        own = list(self._own_rows(counts + filters, feed_ids, select_feed, lookups, only))
        for row in own:
            row.user = self.user
        if self.is_owner:
            return own
        own = [row for row in own if row.feed_id not in self.team_feed_ids]
        read_sites = set() if state_rows else self._read_sites(feed_ids)
        if not read_sites:
            owners = self._owner_rows(counts + filters, feed_ids, select_feed, lookups, only)
            return own + (self._through_owner(owners) if owners is not None else [])
        owners = self._owner_rows(filters, feed_ids, select_feed, lookups, only)
        read_rows = self._read_rows(read_sites, feed_ids, select_feed, only)
        listed = []
        for row in self._through_owner(owners) if owners is not None else []:
            read_row = read_rows.get(row.feed_id)
            if read_row is not None:
                row = lay_over(read_row, row, self.owner, self.user)
            if unread_counts and not has_unread(row, unread_counts):
                continue
            listed.append(row)
        return own + listed

    def _read_sites(self, feed_ids):
        """The sites among feed_ids, or of all, whose read state the person keeps on their own."""
        if not self.own_read_feed_ids:
            return set()
        if not feed_ids:
            return set(self.own_read_feed_ids)
        return {feed_id_of(feed_id) for feed_id in feed_ids} & self.own_read_feed_ids

    def _read_rows(self, read_sites, feed_ids, select_feed, only):
        """{feed_id: the person's own subscription} of read_sites whose own read state has started (TeamReadRow): one
        query, taking the sites from the records when every site is asked for."""
        rows = UserSubscription.objects.select_related("feed") if select_feed else UserSubscription.objects
        started = TeamReadRow.objects.filter(user_id=self.user_id)
        if feed_ids:
            rows = rows.filter(user_id=self.user_id, feed_id__in=sorted(read_sites)).filter(
                Exists(started.filter(feed_id=OuterRef("feed_id")))
            )
        else:
            rows = rows.filter(user_id=self.user_id, feed_id__in=Subquery(started.values("feed_id")))
        if only:
            rows = rows.only(*only)
        read_rows = {row.feed_id: row for row in rows if row.feed_id in read_sites}
        self._started_read_sites.update(read_rows)
        return read_rows

    def read_subscription(self, feed):
        """For a team site whose read state the person keeps on their own, their subscription with the team's columns
        laid over it once it has started, and the owner's until then: one query for both."""
        if not self.keeps_own_read_state(feed):
            return self.subscription(feed)
        feed_id = feed_id_of(feed)
        rows = (
            UserSubscription.objects.annotate(
                started=Exists(TeamReadRow.objects.filter(user_id=self.user_id, feed_id=OuterRef("feed_id")))
            )
            .filter(Q(user_id=self.owner_id) | Q(user_id=self.user_id, started=True), feed_id=feed_id)
            .select_related("feed")
        )
        team_row = read_row = None
        for row in rows:
            if row.user_id == self.owner_id:
                team_row = row
            else:
                read_row = row
        team_rows = self._through_owner([team_row] if team_row else [])
        if not team_rows:
            return None
        if read_row is None:
            return team_rows[0]
        self._started_read_sites.add(feed_id)
        return lay_over(read_row, team_rows[0], self.owner, self.user)

    def marking_subscription(self, feed):
        if self.keeps_own_read_state(feed):
            self.ensure_read_rows([feed])
            return self.read_subscription(feed)
        return self.subscription(feed)

    def ensure_read_rows(self, items):
        """One query to see which have started, and the starting of those that haven't under the team row lock with the
        team's folders and people read again (apps/team/read_rows.py start_own_read_states). A site the person turns
        out to keep no read state of their own of any more, since a change committed after this request read their
        seat, is read for the rest of the request as it is read now (_read_as_now)."""
        sites = {feed_id_of(item) for item in items} & self.own_read_feed_ids
        sites -= self._started_read_sites
        if not sites:
            return
        started = set(
            TeamReadRow.objects.filter(user_id=self.user_id, feed_id__in=sorted(sites)).values_list(
                "feed_id", flat=True
            )
        )
        missing = sorted(sites - started)
        if missing:
            refused = start_own_read_states(self.team, self.user_id, missing)
            if refused:
                self._read_as_now(refused)
                sites -= set(refused)
        self._started_read_sites.update(sites)

    def _read_as_now(self, modes):
        """These sites, {feed_id: the mode the person reads it in now, or None when they get it in no team folder}, read
        for the rest of the request as they are read now: with the team for one shared for them now, a mark of it going
        to the team's read state, and as none of the team's for one they don't get, a mark of it going to their own
        subscription, as a mark of any site does, and to no record or teammate of the team's."""
        shared = {feed_id for feed_id, mode in modes.items() if mode == TeamFolder.MODE_SHARED}
        gone = {feed_id for feed_id, mode in modes.items() if mode is None}
        self.own_read_feed_ids = self.own_read_feed_ids - set(modes)
        self.shared_feed_ids = self.shared_feed_ids | shared
        self.recorded_feed_ids = (self.recorded_feed_ids | shared) - gone
        self.team_feed_ids = self.team_feed_ids - gone

    def dirty_read_rows(self, feed_ids):
        """Everyone who sees a site in a team folder but not in a shared one keeps their own read state of it, the
        holding account aside: read from the team's site map, which the change's announcement reads too, and one
        update when anyone does."""
        team_sites = {feed_id_of(feed_id) for feed_id in feed_ids} & self.team_feed_ids
        if not team_sites:
            return
        site_map = self.site_map()
        people, sites = set(), set()
        for feed_id in team_sites:
            own_readers = (
                set(site_map["viewers"].get(feed_id, ()))
                - set(site_map["readers"].get(feed_id, ()))
                - {self.owner_id}
            )
            if own_readers:
                people |= own_readers
                sites.add(feed_id)
        if people:
            UserSubscription.objects.filter(user_id__in=sorted(people), feed_id__in=sorted(sites)).filter(
                Exists(TeamReadRow.objects.filter(user_id=OuterRef("user_id"), feed_id=OuterRef("feed_id")))
            ).update(needs_unread_recalc=True)

    def subscribed_feed_ids(self, *filters, **lookups):
        own = super().subscribed_feed_ids(*filters, **lookups)
        if self.is_owner:
            return own
        owners = self._owner_rows(filters, None, False, lookups)
        owner_feed_ids = [] if owners is None else owners.values_list("feed_id", flat=True)
        return [feed_id for feed_id in own if feed_id not in self.team_feed_ids] + [
            feed_id for feed_id in owner_feed_ids if feed_id in self.team_feed_ids
        ]

    def owner_feed_ids(self, *filters, **lookups):
        """One query, for a teammate who sees a team site."""
        owners = self._owner_rows(filters, None, False, lookups) if self.through_owner else None
        if owners is None:
            return []
        return [
            feed_id for feed_id in owners.values_list("feed_id", flat=True) if feed_id in self.team_feed_ids
        ]

    def site_count(self):
        if self.is_owner:
            return super().site_count()
        return len(self.subscribed_feed_ids())

    def site_titles(self, feed_ids=None, **lookups):
        """For a teammate, their own names for their own sites and the team's for the team sites they see, with one
        more query for the owner's subscriptions; the owner's own names are the team's."""
        if not self.through_owner:
            return super().site_titles(feed_ids, **lookups)
        if feed_ids is not None and not feed_ids:
            return {}
        rows = self.subscriptions(
            feed_ids=feed_ids, only=("id", "user_id", "feed_id", "user_title"), state_rows=True, **lookups
        )
        return {row.feed_id: row.user_title for row in rows if row.user_title}

    def classifier_contexts(self, trained_feed_ids, feed_ids, feed_id=None, resolved_folders=None):
        """The person's own training for their own sites, as SiteAccounts reads it, and for the team sites among
        feed_ids the team's: the training on the owner's account that the owner's counts of those sites are scored
        with, read once for all of them. Each is read only when a site of its kind is among feed_ids."""
        from apps.analyzer.models import ClassifierContext

        team_sites = {feed_id_of(site) for site in feed_ids} & self.team_feed_ids
        on_team = [site for site in trained_feed_ids if feed_id_of(site) in self.team_feed_ids]
        own = [site for site in trained_feed_ids if feed_id_of(site) not in self.team_feed_ids]
        # accounts.py: feed_id comes only with a single site's view, whose one site is feed_ids, as the view names it
        # (a site merged into another keeps its old id there).
        single_on_team = feed_id is not None and bool(team_sites)

        def personal_context(trained=(), site=None):
            return ClassifierContext(
                self.user, trained_feed_ids=list(trained), feed_id=site, resolved_folders=resolved_folders
            )

        def team_context(trained=(), site=None, personal=None):
            if self.is_owner:
                owner = self.user
                # accounts.py: the owner's folders hold the team's, so the ones already read serve both.
                owner_folders = (personal and personal.resolved_folders) or resolved_folders
            else:
                owner, owner_folders = self.owner, None
            return ClassifierContext(
                owner,
                trained_feed_ids=list(trained),
                feed_id=site,
                resolved_folders=owner_folders,
                team_folder_paths=self.team_folder_paths,
                reader_root_title=self.root_title(resolved_folders),
            )

        personal = None
        if not feed_ids or len(team_sites) < len({feed_id_of(site) for site in feed_ids}):
            personal = personal_context(own, None if single_on_team else feed_id)
        team = None
        if team_sites:
            team = team_context(on_team, feed_id if single_on_team else None, personal)
        contexts = ClassifierContexts(
            personal,
            team,
            self.team_feed_ids,
            read_personal=personal_context,
            read_team=lambda: team_context(personal=contexts.personal),
        )
        return contexts

    def split(self, items, by="read"):
        account_of = self.read_user_id if by == "read" else self.state_user_id
        groups = {}
        for item in items:
            groups.setdefault(account_of(item), []).append(item)
        return groups or {self.user_id: []}

    def read_channels(self, feed_ids):
        return self._channels(feed_ids, self.shared_feed_ids, "readers")

    def receipt_channels(self, feed_ids):
        """The person's own username, and everyone whose story lists show who read these sites' stories: those who see
        them in a shared or read receipts folder (announce_readers). In a read receipts folder a read tells them the
        story has one more reader, never that it is read for them."""
        return self._channels(feed_ids, self.recorded_feed_ids, "receivers")

    def state_channels(self, feed_ids):
        return self._channels(feed_ids, self.team_feed_ids, "viewers")

    def _channels(self, feed_ids, team_sites, kind):
        """The person's own username, and for each of these sites that is one of team_sites, everyone the team's
        site map (apps/team/folders.py team_site_map) lists as its kind. The map is read only when a site needs it,
        and once a request."""
        usernames = {self.user.username}
        for feed_id in map(feed_id_of, feed_ids):
            if feed_id not in team_sites:
                continue
            site_map = self.site_map()
            usernames.update(
                site_map["usernames"][user_id]
                for user_id in site_map[kind].get(feed_id, ())
                if user_id in site_map["usernames"]
            )
        return sorted(usernames)

    def site_map(self):
        if self._site_map is None:
            self._site_map = team_site_map(self.team)
        return self._site_map

    def teammates_reading(self, feed_ids):
        return self._teammates(feed_ids, self.shared_feed_ids, "readers")

    def teammates_seeing(self, feed_ids):
        return self._teammates(feed_ids, self.team_feed_ids, "viewers")

    def _teammates(self, feed_ids, team_sites, kind):
        """{username: [feed ids]}: everyone but the person whom the team's site map lists as one of kind for some of
        these sites that are among team_sites, each with those sites, read as _channels reads the map."""
        teammates = {}
        for feed_id in map(feed_id_of, feed_ids):
            if feed_id not in team_sites:
                continue
            site_map = self.site_map()
            for user_id in site_map[kind].get(feed_id, ()):
                if user_id != self.user_id and user_id in site_map["usernames"]:
                    teammates.setdefault(site_map["usernames"][user_id], []).append(feed_id)
        return teammates

    def announce_sites(self, feed_ids, message):
        super().announce_sites(feed_ids, message)
        # accounts.py: each site once, however often the request named it.
        sites = list(dict.fromkeys(map(feed_id_of, feed_ids)))
        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        for username, seen in self.teammates_seeing(sites).items():
            ps.publish(username, "feed:%s" % ",".join(map(str, seen)))

    def write_reads(self, pipeline, story_hashes, last_read=True):
        recorded = [story_hash for story_hash in story_hashes if self.records_reads(story_hash)]
        if recorded:
            now, _ = write_team_reads(pipeline, self.team_id, self.user_id, recorded, last_read=last_read)
            self.announce_readers(recorded, now)
            if not self.seat.presence_hidden:
                from apps.team.presence import touch_on_read

                touch_on_read(self)
        return bool(recorded)

    def record_reads(self, story_hashes, last_read=True):
        recorded = [story_hash for story_hash in story_hashes if self.records_reads(story_hash)]
        if not recorded:
            return
        pipeline = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline()
        now, first_reads = write_team_reads(
            pipeline, self.team_id, self.user_id, recorded, last_read=last_read
        )
        results = pipeline.execute()
        self.announce_readers([story_hash for story_hash, index in first_reads if results[index]], now)
        if not self.seat.presence_hidden:
            from apps.team.presence import touch_on_read

            touch_on_read(self)

    def note_reading(self, story_hashes=None):
        """A teammate's first read of a span (apps/team/months.py span_start, the moment taken from team billing's
        clock) writes, in one transaction, the span on their seat where it isn't there yet and their record as one of
        the span's readers, a record already there left as it is, so two first reads at once leave one, and once that
        has committed retires the month's readers the cache kept for the owner's credits (apps/team/credits.py), one
        cache command. Every other
        read compares the span with the seat this request read with the team (apps/team/folders.py active_seat) and
        runs nothing: story_hashes are looked up only on a read that would record, in one Redis round trip
        (reads_a_story_first). The owner, whose subscription pays for the span, is never one of its readers, and a
        former owner still holding the team's state during a hand over is a teammate again (Team.state_holder_id).
        """
        now = months.now_unix()
        span_start = self._unrecorded_span(now)
        if span_start is None:
            return
        if story_hashes is not None and not self.reads_a_story_first(story_hashes):
            return
        with transaction.atomic():
            first_read = (
                TeamMember.objects.filter(pk=self.seat.pk)
                .exclude(active_month=span_start)
                .update(active_month=span_start)
            )
            TeamMonthlyReader.objects.bulk_create(
                [
                    TeamMonthlyReader(
                        team_id=self.team_id,
                        user_id=self.user_id,
                        username=self.user.username,
                        span_start=span_start,
                        first_read_date=months.as_datetime(now),
                    )
                ],
                ignore_conflicts=True,
            )
        if first_read:
            # accounts.py: one more person active this month can grow the owner's credits (apps/team/credits.py), so
            # the month's cached readers are retired, once for each teammate and span, when their record has committed:
            # inside a share's transaction (reading_together) a request counting them before that would find it
            # missing. At once when no transaction is open.
            team_id = self.team_id
            transaction.on_commit(lambda: forget_readers(team_id, span_start))
        self.seat.active_month = span_start

    def reading_together(self):
        if self._unrecorded_span(months.now_unix()) is None:
            return contextlib.nullcontext()
        return transaction.atomic()

    def note_share_found(self, shared_date):
        span_start = self._unrecorded_span(months.now_unix())
        if span_start is None or shared_date is None:
            return
        made_at = shared_date.replace(tzinfo=months.UTC).timestamp()
        if made_at < max(months.as_unix(span_start), months.as_unix(self.seat.joined_date)):
            return
        self.note_reading()

    def _unrecorded_span(self, now):
        """The start of the span of the team's billing that holds now, when the person is a teammate whose seat, as this
        request read it, doesn't hold that span yet, or None: no query."""
        if self.user_id == self.team.owner_id:
            return None
        span_start = months.span_start(now, self.team.billed_since)
        return None if self.seat.active_month == span_start else span_start

    def reads_a_story_first(self, story_hashes):
        """Whether marking these stories read would be the person's reading of one: a story not in both of the read
        sets mark_story_hashes_as_read (apps/reader/views.py) tests a story read already by, those of the account whose
        read state of its site the person reads (read_user_id), or a story of a site whose reads the team records that
        the record doesn't name them for (apps/team/reads.py write_team_reads), such as one another teammate read
        first. One Redis round trip, before anything is marked."""
        story_hashes = [story_hash for story_hash in dict.fromkeys(story_hashes) if story_hash]
        if not story_hashes:
            return False
        pipeline = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline(transaction=False)
        recorded = []
        for story_hash in story_hashes:
            read_user_id = self.read_user_id(story_hash)
            pipeline.sismember("RS:%s" % read_user_id, story_hash)
            pipeline.sismember("RS:%s:%s" % (read_user_id, feed_id_of(story_hash)), story_hash)
            recorded.append(self.records_reads(story_hash))
            if recorded[-1]:
                pipeline.hexists(receipts_key(self.team_id, story_hash), self.user_id)
        results = iter(pipeline.execute())
        for is_recorded in recorded:
            in_read_state = all([next(results), next(results)])
            named_in_record = next(results) if is_recorded else True
            if not in_read_state or not named_in_record:
                return True
        return False

    def announce_readers(self, story_hashes, now=None, unread=False):
        by_site = {}
        for story_hash in story_hashes:
            if self.records_reads(story_hash):
                by_site.setdefault(feed_id_of(story_hash), []).append(story_hash)
        if not by_site:
            return
        now = read_time() if now is None else now
        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        for feed_id, site_hashes in by_site.items():
            message = reader_message(self.user_id, now, site_hashes, unread=unread)
            for channel in self.receipt_channels([feed_id]):
                ps.publish(channel, message)

    def site_story_ids(self, feed_id, story_ids):
        if not self.reads_through_owner(feed_id):
            return story_ids
        site = feed_id_of(feed_id)
        return [
            story_id
            for story_id in story_ids
            if feed_id_of(MStory.ensure_story_hash(story_id, story_feed_id=site)) == site
        ]

    def announce_reads(self, story_hashes, unread=False):
        by_site = {}
        for story_hash in story_hashes:
            if self.reads_with_team(story_hash):
                by_site.setdefault(feed_id_of(story_hash), []).append(story_hash)
        if not by_site:
            return
        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        message = "story:unread:%s" if unread else "story:read:%s"
        for feed_id, site_hashes in by_site.items():
            for channel in self.read_channels([feed_id]):
                for story_hash in site_hashes:
                    ps.publish(channel, message % story_hash)
                ps.publish(channel, "feed:%s" % feed_id)

    def attach_team_reads(self, stories):
        recorded = [story for story in stories if self.records_reads(story["story_feed_id"])]
        if not recorded:
            return {}
        reads = team_reads(self.team_id, [story["story_hash"] for story in recorded])
        former_ids = set()
        for story in recorded:
            story["team_reads"] = reads[story["story_hash"]]
            former_ids.update(user_id for user_id, _ in story["team_reads"] if user_id not in self.member_ids)
        if not former_ids:
            return {}
        return dict(User.objects.filter(pk__in=sorted(former_ids)).values_list("pk", "username"))

    def attach_team_stories(self, stories, former_names):
        return story_state.attach(self, stories, former_names)

    def root_title(self, resolved_folders=None):
        """The title of the team's top level folder in the person's feed list: as their folders, when the request
        read them, settle it (apps/team/folders.py settled_root_title), or as their seat keeps it."""
        if resolved_folders is not None and resolved_folders.team:
            return resolved_folders.team.root_title
        return self.seat.folder_title or self.team.name

    def owner_root_title(self, resolved_folders=None):
        """The title of the team's top level folder in the owner's feed list, the first title of every path the team
        keeps its folder training and folder settings under. For a teammate one query, once a request.
        resolved_folders, the person's folders, settle the title only for the owner."""
        if self.is_owner:
            return self.root_title(resolved_folders)
        if self._owner_root_title is None:
            folder_title = (
                TeamMember.objects.filter(
                    team_id=self.team_id, user_id=self.owner_id, status=TeamMember.STATUS_ACTIVE
                )
                .values_list("folder_title", flat=True)
                .first()
            )
            self._owner_root_title = folder_title or self.team.name
        return self._owner_root_title

    def owner_team_paths(self):
        """The owner's flat paths of the team folders the person sees."""
        root = self.owner_root_title()
        return {" - ".join([root] + list(path)) for path in self.team_folder_paths}

    def team_folder(self, folder, resolved_folders):
        entry = resolved_folders.team_folder_for(folder) if resolved_folders.team else None
        if not entry:
            return None
        return TeamFolderPath(
            " - ".join(entry["path"]),
            " - ".join([self.owner_root_title(resolved_folders)] + entry["path"][1:]),
        )

    def sent_folder_name(self, folder_name, resolved_folders=None):
        """A flat path the team keeps on the owner's account, as the person's feed list names that folder."""
        return retitled_path(
            folder_name, self.owner_root_title(resolved_folders), self.root_title(resolved_folders)
        )

    def holds_team_prompt(self, prompt):
        if prompt.user_id != self.owner_id:
            return False
        if prompt.feed_id:
            return prompt.feed_id in self.team_feed_ids
        return bool(prompt.folder_id) and prompt.folder_id in self.owner_team_paths()

    def feed_icons(self):
        icons = super().feed_icons()
        if self.is_owner or not self.team_feed_ids:
            return icons
        # accounts.py: a teammate's own icon on a team site rests with their own subscription to it.
        icons = {feed_id: icon for feed_id, icon in icons.items() if int(feed_id) not in self.team_feed_ids}
        for icon in MCustomFeedIcon.get_feed_icons_for_user(self.owner_id):
            if icon.feed_id in self.team_feed_ids:
                icons[str(icon.feed_id)] = icon.to_json()
        return icons

    def folder_auto_mark_read(self, resolved_folders):
        own = super().folder_auto_mark_read(resolved_folders)
        if not resolved_folders.team:
            return own
        # accounts.py: what the person keeps for a title that names only team folders scores nothing, the team's
        # setting on such a folder being the owner's, so it is left out; a setting on a folder of their own stays.
        settings_out = {
            title: setting
            for title, setting in own.items()
            if not resolved_folders.team_folder_matches(title)
        }
        if self.is_owner:
            team_settings = {
                title: setting for title, setting in own.items() if title in resolved_folders.team.folders
            }
        else:
            owner_settings = list(MFolderAutoMarkRead.get_folder_settings_for_user(self.owner_id))
            team_paths = self.owner_team_paths() if owner_settings else set()
            team_settings = {
                setting.folder_title: setting.to_json()
                for setting in owner_settings
                if setting.folder_title in team_paths
            }
        for owner_path, setting in team_settings.items():
            path = self.sent_folder_name(owner_path, resolved_folders)
            settings_out[path] = dict(setting, folder_title=path)
            # accounts.py: the web looks a folder's setting up by the folder's own title, as it does its icon
            # (apps/reader/folders.py ResolvedFolders.folder_icons), wherever no folder of the person's own has it.
            entry = resolved_folders.team.folders.get(path)
            leaf = entry["path"][-1] if entry else None
            if leaf and leaf not in settings_out and resolved_folders.team_folder_matches(leaf) is not None:
                settings_out[leaf] = dict(setting, folder_title=leaf)
        return settings_out

    def site_mutes(self, feed_ids):
        team_sites = sorted({feed_id_of(feed_id) for feed_id in feed_ids} & self.team_feed_ids)
        if not team_sites:
            return {}
        return {
            feed_id: {"user_id": user_id, "username": username, "date": muted_date}
            for feed_id, user_id, username, muted_date in TeamSiteMute.objects.filter(
                team_id=self.team_id, feed_id__in=team_sites
            ).values_list("feed_id", "muted_by_id", "muted_by__username", "muted_date")
        }

    def _owner_rows(self, filters, feed_ids, select_feed, lookups, only=None):
        """The query for the owner's subscriptions to the team sites among feed_ids, or to every team site when none
        are given, or None when there is nothing of the owner's to read."""
        if feed_ids:
            wanted = {feed_id_of(feed_id) for feed_id in feed_ids} & self.team_feed_ids
            if not wanted:
                return None
            sites = sorted(wanted)
        elif self.team_feed_ids:
            # accounts.py: the team's sites as a subquery rather than a list of up to 10,000 ids;
            # _through_owner keeps the ones this person sees.
            sites = Subquery(TeamFeed.objects.filter(team_id=self.team_id).values("feed_id"))
        else:
            return None
        rows = UserSubscription.objects.select_related("feed") if select_feed else UserSubscription.objects
        rows = rows.filter(*filters, user_id=self.owner_id, feed_id__in=sites, **lookups)
        return rows.only(*only) if only else rows

    def _through_owner(self, rows):
        """The owner's subscriptions among rows to the sites this person sees in team folders, each read as the
        owner. The one way a row of another account leaves this module."""
        through_owner = []
        for row in rows:
            if row.user_id == self.owner_id and row.feed_id in self.team_feed_ids:
                row.user = self.owner
                through_owner.append(row)
        return through_owner


def _state_holder(user_id):
    """The account holding a team's state while a hand over moves it (Team.state_user), with its profile but for the
    long columns a seat leaves unread too (apps/team/folders.py active_seat)."""
    return (
        User.objects.select_related("profile")
        .defer(*("profile__%s" % field for field in OWNER_PROFILE_DEFERRED))
        .get(pk=user_id)
    )


class ClassifierContexts:
    """The training each story of a view is scored with (apps/analyzer/models.py ClassifierContext): the person's own
    for their own sites, and for team sites the team's, read on the owner's account. personal or team is None when
    no site of its kind is in the view, and read_personal and read_team read it, without any site's own training,
    when serving needs it."""

    def __init__(self, personal, team=None, team_feed_ids=frozenset(), read_personal=None, read_team=None):
        self.personal = personal
        self.team = team
        self.team_feed_ids = team_feed_ids
        self._read_personal = read_personal
        self._read_team = read_team

    def for_feed(self, feed_id):
        if self.team and feed_id_of(feed_id) in self.team_feed_ids:
            return self.team
        return self.personal

    def serving(self, feed_id):
        """The training that scores this site's stories, for a site the view may not hold, such as that of a story
        in a cluster with one on the page (apps/clustering/models.py apply_clustering_to_stories): the team's for a
        team site and the person's own for any other, as for_feed gives them, the one the view had no site of its
        kind for read now, once."""
        if feed_id_of(feed_id) in self.team_feed_ids:
            if self.team is None:
                self.team = self._read_team()
            return self.team
        if self.personal is None:
            self.personal = self._read_personal()
        return self.personal

    def groups(self, feed_ids):
        """[(context, [feed ids it scores])] for these feed ids, each list in the order given. The person's own
        context comes first, and is listed with no sites when the view has none of theirs, as the views have always
        asked it for its classifiers."""
        groups = []
        if self.personal:
            groups.append(
                (self.personal, [feed_id for feed_id in feed_ids if self.for_feed(feed_id) is self.personal])
            )
        if self.team:
            groups.append(
                (self.team, [feed_id for feed_id in feed_ids if self.for_feed(feed_id) is self.team])
            )
        return groups
