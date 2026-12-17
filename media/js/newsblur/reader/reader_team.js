// reader_team.js: the team dialog. A team is NewsBlur accounts on one bill, up to the maximum size its owner sets
// (apps/team). The dialog is made of the same pieces as Preferences (common/settings_dialog.js): tabs, titled
// groups of rows, option cards with drawings and the pill that says a change was saved. Each control sends its own
// change to the team endpoints (apps/team/views.py), which answer with the team as it is now, and the dialog
// redraws from that. What a role may not do, the server refuses, so the dialog shows each role only the controls it
// can use.

NEWSBLUR.ReaderTeam = function (options) {
    var defaults = {
        width: Math.min(960, $(window).width() - 48)
    };

    this.options = $.extend({}, defaults, options);
    this.model = NEWSBLUR.assets;
    this.team = null;
    this.loaded = false;
    this.active_tab = this.options.tab || 'members';
    this.busy = {};
    this.errors = {};
    this.drafts = {};
    this.pending_roles = {};
    // reader_team.js: who edits the team's folders, as chosen while its save is out (set_members_edit_folders).
    this.pending_members_edit = null;
    this.confirming = null;
    this.invite_role = 'member';
    this.activity = { entries: [], page: 0, has_more: false, loading: false, error: null, stale: true };
    this.notice = NEWSBLUR.ReaderTeam.purchase_notice(this.options.team_purchase, NEWSBLUR.Globals.team_purchase_refusal);
    // reader_team.js: the Folders tab. listing is the team's folders as the server last sent them
    // (apps/team/folders.py team_folder_listing), folder_view the folder whose settings are open in the tab and
    // where they were opened from, and pending what a control shows while its change is out.
    this.folders = { listing: null, loading: false, again: false, error: null, stale: true };
    this.folder_view = null;
    if (_.isNumber(this.options.folder_id) && !_.isNaN(this.options.folder_id)) {
        this.folder_view = { folder_id: this.options.folder_id, from: 'reader' };
        // reader_team.js: opened with site_id, the dialog shows that site's own notifications inside the folder
        // holding it (make_site_rule_settings).
        if (_.isNumber(this.options.site_id)) this.folder_view.site_id = this.options.site_id;
    }
    this.pending = {};
    this.site_panel = null;
    this.icon_panel = null;
    this.new_folder_open = false;
    this.folder_notice = null;
    // reader_team.js: the Coverage tab. data is the server's answer (apps/team/coverage.py team_coverage), view what
    // the tab shows: the layout the person keeps in their own preferences, an open picker and where the grid was
    // scrolled to.
    this.coverage = { data: null, loading: false, again: false, error: null, pending_days: null };
    this.coverage_view = _.extend(NEWSBLUR.team_coverage.layout(NEWSBLUR.Preferences), {
        picker: null, person_picker: null, grid_scroll: 0, scroll: 0, refused: null
    });
    // reader_team.js: the Notifications tab. listing and checkup are the server's two answers (apps/team/views.py
    // notifications and notification_checkup), view what the tab shows: the checkup's layout, which the person keeps
    // in their own preferences, and the teammate, cell or channel whose details are open. notify_test is the test
    // notification being written or sent, and its results.
    this.notify = { listing: null, checkup: null, loading: false, again: false, error: null, checkup_error: null, paused: null, as_of: null };
    this.notify_view = { layout: NEWSBLUR.team_notifications.layout(NEWSBLUR.Preferences), detail: null };
    // reader_team.js: opened with rule_id, from Checkup on a team folder's banner (views/story_titles_view.js), the
    // checkup opens by folder with that rule's column lit, as "Open the checkup" opens it (open_rule_checkup).
    if (_.isNumber(this.options.rule_id) && !_.isNaN(this.options.rule_id)) {
        this.notify_view.layout = 'folders';
        this.notify_view.lit_rule = this.options.rule_id;
    }
    this.notify_test = null;
    // reader_team.js: opened with test_me, from "Send yourself a test" in a person's own notifications dialog
    // (views/team_notify_checkup_view.js), the tab opens with the test sheet addressed to them, which comes into view
    // with its Send focused once the tab has drawn it and the dialog shows (want_test_me).
    if (this.options.test_me) this.notify_test = { stage: 'compose', to: 'me', chosen: [], refusal: null };
    this.test_me_waiting = !!this.options.test_me;
    // reader_team.js: the rule editor in a folder's settings (make_folder_notify_group). notify_estimates is the
    // estimate each place shows, notify_made_optional what a rule this page made optional said about who had made it
    // required, rule_drafts a "Chosen teammates" picked with nobody chosen yet (saved once someone is), and
    // rule_error_row the row a place's refusal shows under.
    this.notify_estimates = {};
    this.notify_made_optional = {};
    this.rule_drafts = {};
    this.rule_error_row = {};
    // reader_team.js: the team's channels (contract section 10, apps/team/views.py channels). team_channels.listing is
    // the server's last list, and unavailable says the server has no channel key, so no Channels group draws.
    // channel_view is what the Channels group shows: the sheet open in it (adding a channel, a webhook's form, a
    // signing secret shown once, the Slack picker, "Which folders post here?" or how a post looks in Slack), the row
    // being renamed or given a new address, the test posts on their way, and what coming back from Slack said.
    this.team_channels = { listing: null, loading: false, again: false, unavailable: false, error: null };
    this.channel_view = { sheet: null, editing: null, tests: {}, folder_pending: {}, landing_sentence: null };
    // reader_team.js: opened coming back from "Add to Slack" (views/feed_list_view.js), what Slack's answer was,
    // acted on once the list is read (take_slack_landing).
    this.slack_landing = this.options.slack_landing || null;
    // reader_team.js: opened with notify, a folder's or site's settings start at the Notifications group.
    this.scroll_to_notify = !!this.options.notify;
    // reader_team.js: the Security tab (make_security_tab). security.read is the server's last read of the team's
    // single sign-on, sent and out count the changes sent from the tab (sso_act). security_view is what the tab
    // shows: the domains whose DNS record is open, when each domain's Verify comes back on, the provider form being
    // changed and how its settings are given, the setup help open, the test sign in being watched for, and joining and
    // Require single sign-on as switched while their change is out. A SCIM token shown once is in no part of this: it
    // lives in its sheet's one element alone (show_sso_token). token_missed is only that a new token was made the tab
    // never showed, which the token's row says (show_sso_token); token_check is the token hint the tab showed as a
    // token request that got no answer went out, until the next read decides whether one was made (load_security).
    this.security = { read: null, loading: false, again: false, error: null, sent: 0, out: 0, overlapped: false };
    this.security_view = {
        record_open: {}, retry: {}, editing: false, replace_secret: false, way: null, subject: null, file: null,
        help: null, watch: null, pending_joining: null, pending_require: null, token_missed: false, token_check: null
    };
    // reader_team.js: the personal email card on Members (make_personal_email_card). What it asks comes from the
    // team's personal_email; this is what the card is doing: the field opened again by "Use a different address", the
    // server's message from the last answer, and which request is out ('add' or 'again'). A refusal is errors.personal_email.
    this.personal_email_view = { editing: false, notice: null, sending: null };
    // reader_team.js: Coverage and schedules state (Step 18: W1 folder schedule drafts, W2 member Time off editor,
    // and Coverage 12-week first-read trends).
    this.schedule_drafts = {};
    this.time_off_editor = null;
    this.coverage_trend = {};
    this.coverage_trend_open = {};
    // reader_team.js: Step 19 (Alerts and delivery) state — alert settings (dedup + broken feeds), team/personal
    // quiet hours, keyword & spike alerts, and rule active-hours schedule drafts.
    this.team_alerts = { settings: null, quiet_hours: null, keyword_alerts: null, loading: false, error: null };
    this.alert_view = { keyword_editor: null, team_quiet_draft: null, personal_quiet_draft: null };
    this.rule_schedule_drafts = {};
    // reader_team.js: Step 20 (Digests and reports) state — team branding & Enterprise White Label, scheduled
    // email digests, AI daily team briefing, weekly report, and per-folder publishing.
    this.team_digests = {
        branding: null,
        digests: null,
        briefing_settings: null,
        briefings: null,
        report: null,
        report_days: 7,
        publishes: null,
        loading: false,
        error: null
    };
    this.digest_view = {
        branding_draft: null,
        branding_logo_file: null,
        digest_editor: null,
        preview: null,
        stats_digest_id: null,
        stats: null,
        stats_loading: false,
        stats_error: null,
        briefing_draft: null,
        selected_briefing_id: null,
        publish_folder_id: null,
        publish_draft: null,
        last_send_notice: null
    };
    this.runner();
};

NEWSBLUR.ReaderTeam.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderTeam.prototype.constructor = NEWSBLUR.ReaderTeam;

// ==========
// = Rules  =
// ==========

// reader_team.js: what the dialog decides from the team the server sent, kept apart from the drawing so
// node/tests/team_dialog.test.js can check it.
_.extend(NEWSBLUR.ReaderTeam, {

    // reader_team.js: the server's dates are UTC with no zone, "2026-12-11 21:25:54.590000"
    // (utils/json_functions.py). Safari can't read that form and Chrome would read it as local time.
    parse_date: function (value) {
        if (!value) return null;
        var match = String(value).match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?/);
        if (!match) return new Date(value);
        var milliseconds = match[7] ? parseInt((match[7] + '00').slice(0, 3), 10) : 0;
        return new Date(Date.UTC(parseInt(match[1], 10), parseInt(match[2], 10) - 1, parseInt(match[3], 10),
            parseInt(match[4], 10), parseInt(match[5], 10), parseInt(match[6], 10), milliseconds));
    },

    plan_name: function (plan) {
        var names = {
            premium: gettext('Premium'),
            archive: gettext('Premium Archive'),
            archive_extra: gettext('Premium Archive Extra'),
            pro: gettext('Premium Pro'),
            team: gettext('Premium Team'),
            team_enterprise: gettext('Premium Team Enterprise')
        };
        return names[plan] || plan;
    },

    owner_of: function (team) {
        return _.find(team.members, function (member) { return member.role == 'owner'; });
    },

    // reader_team.js: flat-team principle — any active teammate can remove any other member; nobody removes the owner
    // (transfer ownership first) or themselves (leave is its own action). Roles are flat (Owner + Member only).
    seat_controls: function (viewer_role, viewer_id, member) {
        var is_self = member.user_id == viewer_id;
        return {
            change_role: false,
            remove: !is_self && member.role != 'owner',
            leave: is_self && member.role != 'owner'
        };
    },

    // reader_team.js: flat-team principle — every active teammate can rename, invite, manage folders, rules,
    // schedules, security, and billing, and read the full activity log. Only the current owner initiates hand-over.
    team_sections: function (team) {
        var is_owner = team.role == 'owner';
        return {
            rename: true,
            invite: team.status == 'active',
            invite_managers: false,
            hand_over: is_owner,
            leave: !is_owner,
            activity: true,
            full_activity: true
        };
    },

    // reader_team.js: one entry of the activity log as a sentence (apps/team, TeamActivity.log). Returns the
    // translated message and the values for its placeholders, which reader_team.js sets in bold. Changes staff
    // make are said to be NewsBlur staff's, whoever on staff made them. viewer_role is the reader's role on the team:
    // a member's log counts only the sites they see (apps/team/reads.py as_seen_by_member).
    activity_message: function (entry, members, viewer_role) {
        var details = entry.details || {};
        var actor = entry.actor || gettext('Someone');
        var named = function (user_id, username) {
            if (username) return username;
            var member = _.find(members || [], function (member) { return member.user_id == user_id; });
            return member && member.username;
        };
        var plan = NEWSBLUR.ReaderTeam.plan_name(details.plan);
        // reader_team.js: a team folder is logged by its titles below the team's top level folder
        // (apps/team/folder_edits.py), and named here by its own title.
        var folder_name = function (path) {
            return path && path.length ? path[path.length - 1] : gettext('the team\'s top level folder');
        };
        var parent_path = (details.folder_path || []).slice(0, -1);
        var site = details.feed_title || gettext('a site');
        var message;
        var values = { actor: actor };

        switch (entry.action) {
            case 'folder_created':
                message = parent_path.length ?
                    gettext('%(actor)s made the folder %(folder)s inside %(parent)s') :
                    gettext('%(actor)s made the folder %(folder)s');
                values = { actor: actor, folder: folder_name(details.folder_path), parent: folder_name(parent_path) };
                break;
            case 'folder_renamed':
                message = gettext('%(actor)s renamed the folder %(old_folder)s to %(folder)s');
                values = { actor: actor, old_folder: folder_name(details.old_path), folder: folder_name(details.folder_path) };
                break;
            case 'folder_moved':
                message = parent_path.length ?
                    gettext('%(actor)s moved the folder %(folder)s into %(parent)s') :
                    gettext('%(actor)s moved the folder %(folder)s to the team\'s top level folder');
                values = { actor: actor, folder: folder_name(details.folder_path), parent: folder_name(parent_path) };
                break;
            // reader_team.js: rules counts the notification rules that went with the folder: its own, those of the
            // folders inside it, and those of its sites no other team folder holds (apps/team/folder_edits.py).
            case 'folder_deleted':
                message = details.rules > 0 ?
                    ngettext('%(actor)s deleted the folder %(folder)s and everything in it, including %(rules)s notification rule',
                        '%(actor)s deleted the folder %(folder)s and everything in it, including %(rules)s notification rules', details.rules) :
                    gettext('%(actor)s deleted the folder %(folder)s and everything in it');
                values = { actor: actor, folder: folder_name(details.folder_path) };
                if (details.rules > 0) values.rules = details.rules;
                break;
            case 'folder_audience_changed':
                message = details.audience == 'chosen' ?
                    gettext('%(actor)s shared %(folder)s with %(usernames)s') :
                    gettext('%(actor)s shared %(folder)s with the whole team');
                values = { actor: actor, folder: folder_name(details.folder_path), usernames: (details.usernames || []).join(', ') };
                break;
            case 'folder_assignees_changed':
                message = details.usernames && details.usernames.length ?
                    gettext('%(actor)s assigned %(usernames)s to %(folder)s') :
                    gettext('%(actor)s left %(folder)s with nobody assigned');
                values = { actor: actor, folder: folder_name(details.folder_path), usernames: (details.usernames || []).join(', ') };
                break;
            case 'folder_icon_changed':
                message = details.icon_type == 'none' ?
                    gettext('%(actor)s took the icon off %(folder)s') :
                    gettext('%(actor)s changed the icon of %(folder)s');
                values = { actor: actor, folder: folder_name(details.folder_path) };
                break;
            case 'folder_read_mode_changed':
                // reader_team.js: apps/team/folder_edits.py set_folder_read_mode logs the mode the folder took.
                if (details.read_mode == 'receipts') {
                    message = gettext('%(actor)s switched %(folder)s to read receipts');
                } else if (details.read_mode == 'personal') {
                    message = gettext('%(actor)s switched %(folder)s to personal read status');
                } else {
                    message = gettext('%(actor)s switched %(folder)s to shared read status');
                }
                values = { actor: actor, folder: folder_name(details.folder_path) };
                break;
            case 'site_added':
                message = gettext('%(actor)s added %(site)s to %(folder)s');
                values = { actor: actor, site: site, folder: folder_name(details.folder_path) };
                break;
            // reader_team.js: rules is set when the site's notification rule went with it, out of the last team
            // folder that held it (apps/team/sites.py remove_site_rules).
            case 'site_removed':
                message = details.rules > 0 ?
                    gettext('%(actor)s removed %(site)s from %(folder)s. Its notification rule went with it, since no other team folder holds it.') :
                    gettext('%(actor)s removed %(site)s from %(folder)s');
                values = { actor: actor, site: site, folder: folder_name(details.folder_path) };
                break;
            case 'site_moved':
                message = gettext('%(actor)s moved %(site)s from %(old_folder)s to %(folder)s');
                values = { actor: actor, site: site, old_folder: folder_name(details.from_path), folder: folder_name(details.folder_path) };
                break;
            // reader_team.js: a team site's mute and name are the whole team's (apps/team/site_settings.py), logged
            // with what the team called the site before.
            case 'site_muted':
                message = details.days ?
                    ngettext('%(actor)s muted %(site)s for the team for %(days)s day',
                        '%(actor)s muted %(site)s for the team for %(days)s days', details.days) :
                    gettext('%(actor)s muted %(site)s for the team');
                values = { actor: actor, site: site, days: details.days };
                break;
            case 'site_unmuted':
                message = gettext('%(actor)s unmuted %(site)s for the team');
                values = { actor: actor, site: site };
                break;
            case 'site_renamed':
                message = details.title ?
                    gettext('%(actor)s renamed %(site)s to %(title)s') :
                    gettext('%(actor)s renamed %(site)s');
                values = { actor: actor, site: site, title: details.title };
                break;
            // reader_team.js: Move to team (apps/team/move_to_team.py) logs where the folder or site went, never what
            // it was called among the person's own folders.
            case 'moved_to_team':
                if (details.kind == 'site') {
                    message = gettext('%(actor)s moved their site %(site)s into %(folder)s');
                    values = { actor: actor, site: site, folder: folder_name(details.folder_path) };
                } else if (details.joined) {
                    message = gettext('%(actor)s moved one of their folders into %(folder)s');
                    values = { actor: actor, folder: folder_name(details.folder_path) };
                } else {
                    message = gettext('%(actor)s moved their folder %(folder)s to the team');
                    values = { actor: actor, folder: folder_name(details.folder_path) };
                }
                break;
            case 'team_created':
                message = gettext('%(actor)s started the team as %(name)s, on %(plan)s');
                values = { actor: actor, name: details.name, plan: plan };
                break;
            case 'team_renamed':
                message = gettext('%(actor)s renamed the team from %(old_name)s to %(name)s');
                values = { actor: actor, old_name: details.old_name, name: details.name };
                break;
            case 'invite_sent':
                message = details.role == 'manager' ?
                    gettext('%(actor)s invited %(email)s as a manager') :
                    gettext('%(actor)s invited %(email)s as a member');
                values = { actor: actor, email: details.email };
                break;
            case 'invite_revoked':
                message = gettext('%(actor)s cancelled the invite to %(email)s');
                values = { actor: actor, email: details.email };
                break;
            case 'join_link_created':
                message = details.replaced ?
                    gettext('%(actor)s made a new join link and turned off the old one') :
                    gettext('%(actor)s made a join link');
                break;
            case 'join_link_revoked':
                message = gettext('%(actor)s turned off the join link');
                break;
            case 'member_joined':
                if (details.via == 'link') {
                    message = gettext('%(actor)s joined with the join link');
                } else if (details.via == 'sso') {
                    // reader_team.js: a first sign in through the team's provider (apps/team/sso_people.py).
                    message = gettext('%(actor)s joined with single sign-on');
                } else if (details.role == 'manager') {
                    message = gettext('%(actor)s joined from an email invite, as a manager');
                } else {
                    message = gettext('%(actor)s joined from an email invite');
                }
                break;
            // reader_team.js: a removal or a leave that closed an account the team's single sign-on made says so
            // (apps/team/sso_accounts.py close_account, its account_closed detail).
            case 'member_left':
                message = details.account_closed ?
                    gettext('%(actor)s left the team and their account was closed') :
                    gettext('%(actor)s left the team');
                break;
            // reader_team.js: a seat the team's directory ended when it turned the person off is logged with no actor and
            // via scim (apps/team/scim.py).
            case 'member_removed':
                if (details.via == 'scim') {
                    message = details.account_closed ?
                        gettext('Your directory removed %(username)s and their account was closed') :
                        gettext('Your directory removed %(username)s');
                } else {
                    message = details.account_closed ?
                        gettext('%(actor)s removed %(username)s and their account was closed') :
                        gettext('%(actor)s removed %(username)s');
                }
                values = { actor: actor, username: named(details.user_id, details.username) || gettext('a teammate') };
                break;
            case 'role_changed':
                message = details.role == 'manager' ?
                    gettext('%(actor)s made %(username)s a manager') :
                    gettext('%(actor)s made %(username)s a member');
                values = { actor: actor, username: named(details.user_id, details.username) || gettext('a teammate') };
                break;
            case 'transfer_requested':
                message = gettext('%(actor)s asked %(username)s to take over the team');
                values = { actor: actor, username: named(details.user_id, details.username) || gettext('a teammate') };
                break;
            case 'transfer_cancelled':
                var asked = named(details.user_id, details.username);
                message = asked ?
                    gettext('%(actor)s cancelled the request for %(username)s to take over the team') :
                    gettext('%(actor)s cancelled the request to take over the team');
                if (asked) values = { actor: actor, username: asked };
                break;
            case 'transfer_declined':
                message = gettext('%(actor)s declined to take over the team');
                break;
            case 'transfer_expired':
                var waited_for = named(details.user_id, details.username);
                message = waited_for ?
                    gettext('The request for %(username)s to take over the team ran out') :
                    gettext('The request to take over the team ran out');
                values = waited_for ? { username: waited_for } : {};
                break;
            case 'ownership_transferred':
                message = gettext('%(actor)s handed the team over to %(username)s');
                values = { actor: actor, username: named(details.user_id, details.username) || gettext('a teammate') };
                break;
            case 'seat_limit_changed':
                // reader_team.js: the team's owner sets its maximum size, and so can staff (apps/team/models.py
                // Team.set_seat_limit). Someone on the team is named; staff, or an owner who has since left, are not.
                var lowered = details.seat_limit < details.old_seat_limit;
                var by_teammate = !!entry.actor && _.any(members || [], function (member) {
                    return member.user_id == entry.actor_id;
                });
                if (by_teammate) {
                    message = lowered ?
                        gettext('%(actor)s lowered the team\'s maximum size to %(seat_limit)s') :
                        gettext('%(actor)s raised the team\'s maximum size to %(seat_limit)s');
                    values = { actor: actor, seat_limit: details.seat_limit };
                } else {
                    message = lowered ?
                        gettext('The team\'s maximum size was lowered to %(seat_limit)s') :
                        gettext('The team\'s maximum size was raised to %(seat_limit)s');
                    values = { seat_limit: details.seat_limit };
                }
                break;
            case 'plan_changed':
                message = gettext('The team was moved to %(plan)s by NewsBlur staff');
                values = { plan: plan };
                break;
            case 'comp_started':
                message = gettext('NewsBlur staff made the team\'s %(plan)s plan free');
                values = { plan: plan };
                break;
            case 'comp_ended':
                message = gettext('NewsBlur staff ended the team\'s free plan');
                values = {};
                break;
            // reader_team.js: staff helping someone whose account the team's single sign-on closed
            // (apps/team/sso_recovery.py staff_send_closed_sites and staff_open_closed_account).
            case 'staff_sent_closed_sites':
                message = gettext('NewsBlur staff sent %(username)s the sites of their closed account');
                values = { username: named(details.user_id, details.username) || gettext('a teammate') };
                break;
            case 'staff_opened_closed_account':
                message = gettext('NewsBlur staff opened %(username)s\'s closed account');
                values = { username: named(details.user_id, details.username) || gettext('a teammate') };
                break;
            case 'team_deactivated':
                message = gettext('The team\'s plan ended, and everyone went back to their own plan');
                values = {};
                break;
            case 'team_activated':
                message = gettext('The team\'s plan started again');
                values = {};
                break;
            // reader_team.js: a bulk read or unread of team sites (apps/team/reads.py) names its site when it
            // changed one, and otherwise counts them.
            case 'sites_marked_read':
                message = details.feed_title ? gettext('%(actor)s marked %(site)s as read') :
                    ngettext('%(actor)s marked %(count)s team site as read',
                        '%(actor)s marked %(count)s team sites as read', details.sites);
                values = { actor: actor, site: site, count: details.sites };
                break;
            case 'sites_marked_unread':
                message = details.feed_title ? gettext('%(actor)s marked recent stories in %(site)s as unread') :
                    ngettext('%(actor)s marked recent stories in %(count)s team site as unread',
                        '%(actor)s marked recent stories in %(count)s team sites as unread', details.sites);
                values = { actor: actor, site: site, count: details.sites };
                break;
            // reader_team.js: a mark of chosen team stories, as a group of a list in relevance order marks them
            // (apps/team/reads.py TeamBulkRead.mark_stories_read). It names its site when it changed one and otherwise
            // counts the sites; for a member both counts are of the sites they see.
            case 'stories_marked_read':
                if (details.feed_title) {
                    message = ngettext('%(actor)s marked %(count)s story in %(site)s as read',
                        '%(actor)s marked %(count)s stories in %(site)s as read', details.stories);
                    values = { actor: actor, site: site, count: details.stories };
                } else if (details.sites) {
                    message = gettext('%(actor)s marked %(stories)s in %(sites)s as read');
                    values = {
                        actor: actor,
                        stories: interpolate(ngettext('%(count)s story', '%(count)s stories', details.stories),
                            { count: details.stories }, true),
                        sites: interpolate(ngettext('%(count)s team site', '%(count)s team sites', details.sites),
                            { count: details.sites }, true)
                    };
                } else {
                    message = gettext('%(actor)s marked chosen team stories as read');
                    values = { actor: actor };
                }
                break;
            case 'sites_read_undone':
                var undid_unread = details.kind == 'unread_days';
                var undid_stories = details.kind == 'read_stories';
                if (details.feed_title) {
                    message = undid_unread ?
                        gettext('%(actor)s undid marking recent stories in %(site)s as unread') :
                        undid_stories ? gettext('%(actor)s undid marking stories in %(site)s as read') :
                            gettext('%(actor)s undid marking %(site)s as read');
                } else if (details.sites) {
                    message = undid_unread ?
                        ngettext('%(actor)s undid marking recent stories in %(count)s team site as unread',
                            '%(actor)s undid marking recent stories in %(count)s team sites as unread', details.sites) :
                        undid_stories ?
                            ngettext('%(actor)s undid marking stories in %(count)s team site as read',
                                '%(actor)s undid marking stories in %(count)s team sites as read', details.sites) :
                            ngettext('%(actor)s undid marking %(count)s team site as read',
                                '%(actor)s undid marking %(count)s team sites as read', details.sites);
                } else if (viewer_role == 'member' && details.left) {
                    // reader_team.js: for a member, sites and left count only the sites they see, so an undo that
                    // put back only sites they don't see says what it did to theirs: nothing, since each had changed
                    // again since.
                    message = undid_unread ?
                        ngettext('%(actor)s undid marking recent stories unread, but the team site you see had changed again since, so it stayed as it was',
                            '%(actor)s undid marking recent stories unread, but the %(count)s team sites you see had changed again since, so they stayed as they were', details.left) :
                        ngettext('%(actor)s undid a mark as read, but the team site you see was read again since, so it stayed read',
                            '%(actor)s undid a mark as read, but the %(count)s team sites you see were read again since, so they stayed read', details.left);
                    values = { actor: actor, count: details.left };
                    break;
                } else {
                    message = gettext('%(actor)s tried to undo a change to what was read, but every site had changed again since');
                }
                values = { actor: actor, site: site, count: details.sites };
                break;
            // reader_team.js: how long a folder can go unread before Coverage calls it out (apps/team/coverage.py).
            case 'coverage_stale_days_changed':
                message = details.days ?
                    ngettext('%(actor)s set Coverage to call out folders nobody has read in %(days)s day',
                        '%(actor)s set Coverage to call out folders nobody has read in %(days)s days', details.days) :
                    gettext('%(actor)s changed when Coverage calls out folders nobody has read');
                values = { actor: actor, days: details.days };
                break;
            // reader_team.js: a teammate reset what relevance learned for the team's folders
            // (apps/relevance/reset.py, apps/team/relevance.py).
            case 'relevance_reset':
                message = gettext('%(actor)s reset what relevance had learned for the team');
                values = { actor: actor };
                break;
            // reader_team.js: the owner or a manager let members edit the team's folders, or stopped them
            // (apps/team/models.py Team.set_members_edit_folders).
            case 'members_edit_folders_changed':
                message = details.allowed ?
                    gettext('%(actor)s let members edit the team\'s folders') :
                    gettext('%(actor)s stopped members from editing the team\'s folders');
                values = { actor: actor };
                break;
            // reader_team.js: an apply of the team's reorganization with AI (apps/team/reorganize.py ACTION), which
            // only the owner and managers list: what it changed, from its counts that aren't 0, in the order the
            // Organize sites dialog lists them (common/team_reorganize.js change_phrases), and whose proposal it was
            // when someone other than the applier made it. made_by is null for an account deleted since.
            case 'folders_reorganized':
                var changes = NEWSBLUR.team_reorganize.change_phrases(details);
                // reader_team.js: and the notification rules it moved to the folder a merged folder went into, or
                // removed with a folder or site that left (apps/team/reorganize.py), which only this entry counts.
                if (details.rules_moved > 0) {
                    changes.push(interpolate(ngettext('%(count)s notification rule moved with its folder',
                        '%(count)s notification rules moved with their folders', details.rules_moved),
                        { count: details.rules_moved }, true));
                }
                if (details.rules_removed > 0) {
                    changes.push(interpolate(ngettext('%(count)s notification rule removed',
                        '%(count)s notification rules removed', details.rules_removed),
                        { count: details.rules_removed }, true));
                }
                var maker = details.made_by && details.made_by.username;
                var by_other = !!maker && details.made_by.user_id != entry.actor_id;
                if (!changes.length) {
                    message = by_other ?
                        gettext('%(actor)s applied an AI reorganization of the team\'s folders that %(maker)s proposed, and nothing changed') :
                        gettext('%(actor)s applied an AI reorganization of the team\'s folders, and nothing changed');
                } else {
                    message = by_other ?
                        gettext('%(actor)s reorganized the team\'s folders with AI, from a proposal %(maker)s made: %(changes)s') :
                        gettext('%(actor)s reorganized the team\'s folders with AI: %(changes)s');
                }
                values = { actor: actor, changes: NEWSBLUR.team_reorganize.list_changes(changes, document.documentElement.lang) };
                if (by_other) values.maker = maker;
                break;
            // reader_team.js: an undo of the team's reorganization (apps/team/reorganize.py UNDO_ACTION): whose it was,
            // the undoer's own or someone else's, or an account deleted since, and then, each in a sentence of its
            // own, how many changes teammates made since it replaced and how many it couldn't put back.
            case 'folders_reorganization_undone':
                var applier = details.applied_by && details.applied_by.username;
                var own = !!details.applied_by && details.applied_by.user_id == entry.actor_id;
                var sentences = [own ?
                    gettext('%(actor)s undid the AI reorganization of the team\'s folders they had applied.') :
                    applier ?
                        gettext('%(actor)s undid %(applier)s\'s AI reorganization of the team\'s folders.') :
                        gettext('%(actor)s undid an AI reorganization of the team\'s folders.')];
                values = { actor: actor };
                if (applier && !own) values.applier = applier;
                if (details.replaced > 0) {
                    sentences.push(ngettext('It replaced %(replaced)s change a teammate made since.',
                        'It replaced %(replaced)s changes teammates made since.', details.replaced));
                    values.replaced = details.replaced;
                }
                if (details.left > 0) {
                    sentences.push(ngettext('%(left)s change couldn\'t be put back.',
                        '%(left)s changes couldn\'t be put back.', details.left));
                    values.left = details.left;
                }
                // reader_team.js: the notification rules teammates made since on sites the reorganization had added,
                // which went with those sites out of the team's folders (apps/team/reorganize.py _end_added).
                if (details.rules_removed > 0) {
                    sentences.push(ngettext('It removed %(rules_removed)s notification rule a teammate made since on a site it took out of the team\'s folders.',
                        'It removed %(rules_removed)s notification rules teammates made since on sites it took out of the team\'s folders.', details.rules_removed));
                    values.rules_removed = details.rules_removed;
                }
                message = sentences.join(' ');
                break;
            // reader_team.js: a change to the team's notification rules (apps/team/notify_edits.py), whose place is a
            // team folder, logged by its titles below the team's top level folder, or a team site.
            case 'notification_rule_created':
                if (details.trigger == 'off') {
                    message = gettext('%(actor)s turned off the notifications for %(place)s');
                } else if (details.trigger == 'every') {
                    message = details.required ?
                        gettext('%(actor)s turned on required notifications for every new story in %(place)s') :
                        gettext('%(actor)s turned on notifications for every new story in %(place)s');
                } else if (details.trigger == 'focus') {
                    message = details.required ?
                        gettext('%(actor)s turned on required notifications for Focus stories in %(place)s') :
                        gettext('%(actor)s turned on notifications for Focus stories in %(place)s');
                } else {
                    message = gettext('%(actor)s set the notifications for %(place)s');
                }
                values = { actor: actor, place: NEWSBLUR.ReaderTeam.notification_place(details) };
                // reader_team.js: the names of the team channels the new rule posts to (apps/team/notify_edits.py).
                if (details.channels_added && details.channels_added.length) {
                    message = NEWSBLUR.ReaderTeam.ended_sentence(message) + ' ' + gettext('They also post to %(channels_added)s.');
                    values.channels_added = NEWSBLUR.ReaderTeam.join_names(details.channels_added);
                }
                break;
            case 'notification_rule_changed':
                // reader_team.js: changes holds [before, after] of each setting that changed, apart from required,
                // which is an entry of its own.
                var changed = _.keys(details.changes || {});
                var only = function (fields) {
                    return changed.length && _.all(changed, function (field) { return _.contains(fields, field); });
                };
                var trigger = details.changes && details.changes.trigger && details.changes.trigger[1];
                if (trigger == 'off') {
                    message = gettext('%(actor)s turned off the notifications for %(place)s');
                } else if (trigger == 'every') {
                    message = gettext('%(actor)s changed the notifications for %(place)s to every new story');
                } else if (trigger == 'focus') {
                    message = gettext('%(actor)s changed the notifications for %(place)s to Focus stories');
                } else if (only(['phone', 'browser', 'email', 'channel_ids'])) {
                    message = gettext('%(actor)s changed how the notifications for %(place)s are sent');
                } else if (only(['audience', 'user_ids'])) {
                    message = gettext('%(actor)s changed who gets the notifications for %(place)s');
                } else if (only(['frequency'])) {
                    message = gettext('%(actor)s changed how often the notifications for %(place)s are sent');
                } else {
                    message = gettext('%(actor)s changed the notifications for %(place)s');
                }
                values = { actor: actor, place: NEWSBLUR.ReaderTeam.notification_place(details) };
                // reader_team.js: the names of the team channels the change added and took away, never an address.
                var channels_now = details.channels_added || [];
                var channels_no_longer = details.channels_removed || [];
                if (channels_now.length || channels_no_longer.length) message = NEWSBLUR.ReaderTeam.ended_sentence(message);
                if (channels_now.length) {
                    message += ' ' + gettext('They now also post to %(channels_added)s.');
                    values.channels_added = NEWSBLUR.ReaderTeam.join_names(channels_now);
                }
                if (channels_no_longer.length) {
                    message += ' ' + gettext('They no longer post to %(channels_removed)s.');
                    values.channels_removed = NEWSBLUR.ReaderTeam.join_names(channels_no_longer);
                }
                break;
            case 'notification_rule_required':
                message = gettext('%(actor)s made the notifications for %(place)s required');
                values = { actor: actor, place: NEWSBLUR.ReaderTeam.notification_place(details) };
                break;
            // reader_team.js: making a rule optional, or removing one that was required, keeps who had made it
            // required and when, null for an account deleted since.
            case 'notification_rule_optional':
            case 'notification_rule_deleted':
                var optional = entry.action == 'notification_rule_optional';
                var required_by = details.required_by && details.required_by.username;
                var required_on = NEWSBLUR.ReaderTeam.notification_day(details.required_date);
                values = { actor: actor, place: NEWSBLUR.ReaderTeam.notification_place(details) };
                if (!optional && !details.required) {
                    message = gettext('%(actor)s removed the notifications for %(place)s');
                } else if (required_by && required_on) {
                    message = optional ?
                        gettext('%(actor)s made the notifications for %(place)s optional. %(required_by)s had made them required on %(date)s.') :
                        gettext('%(actor)s removed the required notifications for %(place)s. %(required_by)s had made them required on %(date)s.');
                    values.required_by = required_by;
                    values.date = required_on;
                } else if (required_by) {
                    message = optional ?
                        gettext('%(actor)s made the notifications for %(place)s optional. %(required_by)s had made them required.') :
                        gettext('%(actor)s removed the required notifications for %(place)s. %(required_by)s had made them required.');
                    values.required_by = required_by;
                } else {
                    message = optional ?
                        gettext('%(actor)s made the notifications for %(place)s optional') :
                        gettext('%(actor)s removed the required notifications for %(place)s');
                }
                break;
            // reader_team.js: the owner's change of the team's notification limits (apps/team/notify_edits.py
            // set_limits): each limit changed, with the number in force before and after and whether it went back
            // to NewsBlur's default.
            case 'notification_limits_changed':
                var limits = _.compact(_.map(NEWSBLUR.ReaderTeam.NOTIFICATION_LIMITS, function (column) {
                    var change = details.limits && details.limits[column];
                    return change && _.extend({ column: column }, change);
                }));
                values = { actor: actor };
                if (limits.length == 1) {
                    var limit = limits[0];
                    if (limit['default']) {
                        message = gettext('%(actor)s put the team\'s notification limit back to the default of %(limit)s');
                    } else if (limit['new'] < limit['old']) {
                        message = gettext('%(actor)s lowered the team\'s notification limit to %(limit)s');
                    } else {
                        message = gettext('%(actor)s raised the team\'s notification limit to %(limit)s');
                    }
                    values.limit = NEWSBLUR.ReaderTeam.notification_limit_phrase(limit.column, limit['new']);
                } else if (limits.length) {
                    message = gettext('%(actor)s changed the team\'s notification limits to %(limits)s');
                    values.limits = NEWSBLUR.team_reorganize.list_changes(_.map(limits, function (limit) {
                        return NEWSBLUR.ReaderTeam.notification_limit_phrase(limit.column, limit['new']);
                    }), document.documentElement.lang);
                } else {
                    message = gettext('%(actor)s changed the team\'s notification limits');
                }
                break;
            // reader_team.js: a test notification sent to teammates (apps/team/notify_test_send.py), with the
            // usernames it went to, which leave out anyone skipped at their limit.
            case 'notification_test_sent':
                values = { actor: actor };
                if (details.everyone) {
                    message = gettext('%(actor)s sent a test notification to everyone on the team');
                } else if (!(details.usernames || []).length) {
                    // reader_team.js: an entry that names nobody it went to still reads as a whole sentence.
                    message = gettext('%(actor)s sent a test notification to teammates');
                } else {
                    message = gettext('%(actor)s sent a test notification to %(people)s');
                    values.people = NEWSBLUR.team_reorganize.list_changes(details.usernames || [], document.documentElement.lang);
                }
                break;
            // reader_team.js: the team's channels (apps/team/channel_edits.py, apps/team/channel_posts.py), each
            // named by its name and kind, never its address.
            case 'channel_added':
                if (details.kind == 'slack') {
                    message = gettext('%(actor)s added %(name)s in Slack');
                    values = { actor: actor, name: details.name };
                } else if (details.kind == 'webhook' || !details.kind) {
                    message = gettext('%(actor)s added the webhook %(name)s');
                    values = { actor: actor, name: details.name };
                } else {
                    message = gettext('%(actor)s added the %(kind)s channel %(name)s');
                    values = {
                        actor: actor,
                        name: details.name,
                        kind: NEWSBLUR.team_alerts ? NEWSBLUR.team_alerts.channel_kind_label(details.kind) : details.kind
                    };
                }
                break;
            case 'quiet_hours_changed':
                message = details.enabled ?
                    gettext('%(actor)s updated the team\'s quiet hours') :
                    gettext('%(actor)s turned off the team\'s quiet hours');
                values = { actor: actor };
                break;
            case 'alert_settings_changed':
                message = gettext('%(actor)s updated the team\'s alert delivery settings');
                values = { actor: actor };
                break;
            case 'keyword_alert_created':
                message = details.is_spike ?
                    gettext('%(actor)s created the spike alert %(name)s') :
                    gettext('%(actor)s created the keyword alert %(name)s');
                values = { actor: actor, name: details.name || '' };
                break;
            case 'keyword_alert_changed':
                message = details.is_spike ?
                    gettext('%(actor)s updated the spike alert %(name)s') :
                    gettext('%(actor)s updated the keyword alert %(name)s');
                values = { actor: actor, name: details.name || '' };
                break;
            case 'keyword_alert_deleted':
                message = gettext('%(actor)s removed the keyword alert %(name)s');
                values = { actor: actor, name: details.name || '' };
                break;
            case 'broken_feed_alerted':
                message = details.reason == 'silent' ?
                    gettext('%(site)s went unexpectedly quiet') :
                    gettext('%(site)s triggered a broken feed alert');
                values = { site: details.feed_title || site };
                break;
            case 'channel_renamed':
                message = gettext('%(actor)s renamed the channel %(old_name)s to %(name)s');
                values = { actor: actor, name: details.name, old_name: details.old_name };
                break;
            case 'channel_reconnected':
                message = gettext('%(actor)s gave %(name)s a new address');
                values = { actor: actor, name: details.name };
                break;
            case 'channel_secret_rolled':
                message = gettext('%(actor)s made a new signing secret for %(name)s');
                values = { actor: actor, name: details.name };
                break;
            case 'channel_test_sent':
                message = gettext('%(actor)s sent a test post to %(name)s');
                values = { actor: actor, name: details.name };
                break;
            case 'channel_resumed':
                message = gettext('%(actor)s turned posts to %(name)s back on');
                values = { actor: actor, name: details.name };
                break;
            // reader_team.js: places are the folders and sites whose rules posted there, each with whether its rule
            // went with the channel, since it sent to nobody and posted nowhere else.
            case 'channel_removed':
                var stopped = _.map(details.places || [], NEWSBLUR.ReaderTeam.notification_place);
                var went = _.map(_.filter(details.places || [], function (place) { return place.rule_deleted; }),
                    NEWSBLUR.ReaderTeam.notification_place);
                var slack = details.kind == 'slack';
                values = { actor: actor, name: details.name };
                if (went.length) {
                    message = slack ?
                        gettext('%(actor)s removed %(name)s in Slack. %(places)s stopped posting there, and the notifications for %(gone)s went with it.') :
                        gettext('%(actor)s removed the webhook %(name)s. %(places)s stopped posting there, and the notifications for %(gone)s went with it.');
                    values.gone = NEWSBLUR.ReaderTeam.join_names(went);
                } else if (stopped.length) {
                    message = slack ?
                        gettext('%(actor)s removed %(name)s in Slack. %(places)s stopped posting there.') :
                        gettext('%(actor)s removed the webhook %(name)s. %(places)s stopped posting there.');
                } else {
                    message = slack ?
                        gettext('%(actor)s removed %(name)s in Slack') :
                        gettext('%(actor)s removed the webhook %(name)s');
                }
                if (stopped.length) values.places = NEWSBLUR.ReaderTeam.join_names(stopped);
                break;
            // reader_team.js: a channel NewsBlur paused, with no actor (apps/team/channel_posts.py): its address
            // answered that it is gone, or every post to it failed for days.
            case 'channel_broken':
                values = { name: details.name };
                if (details.reason == 'gone') {
                    message = gettext('Posts to %(name)s were paused because its address answered that it is gone');
                } else if (details.reason == 'not_in_channel') {
                    // reader_team.js: Slack's own refusals of a Slack channel's posts (apps/team/slack_posts.py).
                    message = gettext('Posts to %(name)s were paused because NewsBlur was removed from the private channel in Slack');
                } else if (details.reason == 'missing') {
                    message = gettext('Posts to %(name)s were paused because Slack can\'t find the channel any more');
                } else if (details.reason == 'archived') {
                    message = gettext('Posts to %(name)s were paused because the channel was archived in Slack');
                } else if (details.reason == 'restricted') {
                    message = gettext('Posts to %(name)s were paused because Slack doesn\'t let apps post there');
                } else if (details.reason == 'missing_scope') {
                    message = gettext('Posts to %(name)s were paused until someone reconnects Slack');
                } else {
                    var days = details.days || 3;
                    message = ngettext('Posts to %(name)s were paused after every post to it failed for %(days)s day',
                        'Posts to %(name)s were paused after every post to it failed for %(days)s days', days);
                    values = { name: details.name, days: days };
                }
                break;
            // reader_team.js: a team's Slack workspaces (apps/team/slack_edits.py), each named by its name in Slack.
            case 'slack_connected':
                message = gettext('%(actor)s connected the %(name)s Slack');
                values = { actor: actor, name: details.name };
                break;
            case 'slack_reconnected':
                message = gettext('%(actor)s reconnected the %(name)s Slack');
                values = { actor: actor, name: details.name };
                break;
            // reader_team.js: channels are the workspace's channels that went with it, and places the folders and
            // sites whose rules posted to them, each with whether its rule went too.
            case 'slack_disconnected':
                var slack_channels = details.channels || [];
                var slack_stopped = _.map(details.places || [], NEWSBLUR.ReaderTeam.notification_place);
                var slack_went = _.map(_.filter(details.places || [], function (place) { return place.rule_deleted; }),
                    NEWSBLUR.ReaderTeam.notification_place);
                values = { actor: actor, name: details.name };
                if (!slack_channels.length) {
                    message = gettext('%(actor)s disconnected the %(name)s Slack');
                } else if (slack_went.length) {
                    message = ngettext('%(actor)s disconnected the %(name)s Slack and its channel %(channels)s. %(places)s stopped posting there, and the notifications for %(gone)s went with it.',
                        '%(actor)s disconnected the %(name)s Slack and its channels %(channels)s. %(places)s stopped posting there, and the notifications for %(gone)s went with it.', slack_channels.length);
                    values.gone = NEWSBLUR.ReaderTeam.join_names(slack_went);
                } else if (slack_stopped.length) {
                    message = ngettext('%(actor)s disconnected the %(name)s Slack and its channel %(channels)s. %(places)s stopped posting there.',
                        '%(actor)s disconnected the %(name)s Slack and its channels %(channels)s. %(places)s stopped posting there.', slack_channels.length);
                } else {
                    message = ngettext('%(actor)s disconnected the %(name)s Slack and its channel %(channels)s',
                        '%(actor)s disconnected the %(name)s Slack and its channels %(channels)s', slack_channels.length);
                }
                if (slack_channels.length) values.channels = NEWSBLUR.ReaderTeam.join_names(slack_channels);
                if (slack_stopped.length) values.places = NEWSBLUR.ReaderTeam.join_names(slack_stopped);
                break;
            // reader_team.js: Slack said NewsBlur was uninstalled or its token revoked, with no actor: channels are
            // the workspace's channels that were posting and are paused until someone reconnects Slack.
            case 'slack_removed':
                var removed_channels = details.channels || [];
                values = { name: details.name };
                if (removed_channels.length) {
                    message = ngettext('NewsBlur was removed from the %(name)s Slack, so posts to %(channels)s were paused',
                        'NewsBlur was removed from the %(name)s Slack, so posts to %(channels)s were paused', removed_channels.length);
                    values.channels = NEWSBLUR.ReaderTeam.join_names(removed_channels);
                } else {
                    message = gettext('NewsBlur was removed from the %(name)s Slack');
                }
                break;
            // reader_team.js: the team's verified domains for single sign-on (apps/team/sso_domains.py), each named
            // as a person reads it. The owner adds, verifies and removes them; the daily check, with no actor, finds
            // a record again, finds it missing, or takes the verification away.
            case 'domain_added':
                message = gettext('%(actor)s added the domain %(name)s');
                values = { actor: actor, name: details.name };
                break;
            case 'domain_verified':
                if (!details.again) {
                    message = gettext('%(actor)s verified %(name)s');
                    values = { actor: actor, name: details.name };
                } else if (entry.actor) {
                    message = gettext('%(actor)s found %(name)s\'s DNS record again');
                    values = { actor: actor, name: details.name };
                } else {
                    message = gettext('%(name)s\'s DNS record was found again');
                    values = { name: details.name };
                }
                break;
            case 'domain_failing':
                var unverify_day = NEWSBLUR.ReaderTeam.notification_day(details.unverify_date);
                values = { name: details.name };
                if (unverify_day) {
                    message = gettext('NewsBlur couldn\'t find %(name)s\'s DNS record. The domain loses its verification on %(date)s unless the record is back.');
                    values.date = unverify_day;
                } else {
                    message = gettext('NewsBlur couldn\'t find %(name)s\'s DNS record. The domain will lose its verification unless the record is back.');
                }
                break;
            case 'domain_unverified':
                values = { name: details.name };
                if (details.days) {
                    message = ngettext('%(name)s lost its verification after its DNS record was missing for %(days)s day',
                        '%(name)s lost its verification after its DNS record was missing for %(days)s days', details.days);
                    values.days = details.days;
                } else {
                    message = gettext('%(name)s lost its verification after its DNS record went missing');
                }
                break;
            case 'domain_removed':
                message = gettext('%(actor)s removed the domain %(name)s');
                values = { actor: actor, name: details.name };
                break;
            // reader_team.js: the team's single sign-on provider (apps/team/sso_connection.py), named by its protocol
            // and its issuer's host. The owner saves and removes it; the daily check of its settings, with no actor,
            // finds them unreadable or readable again.
            case 'sso_provider_saved':
                var saved_protocol = NEWSBLUR.ReaderTeam.sso_protocol_name(details.protocol);
                values = { actor: actor, host: details.issuer_host };
                if (details.issuer_host && saved_protocol) {
                    message = gettext('%(actor)s saved %(host)s as the team\'s %(protocol)s provider');
                    values.protocol = saved_protocol;
                } else if (details.issuer_host) {
                    message = gettext('%(actor)s saved %(host)s as the team\'s single sign-on provider');
                } else {
                    message = gettext('%(actor)s saved the team\'s single sign-on provider');
                }
                break;
            case 'sso_provider_removed':
                values = { actor: actor, host: details.issuer_host };
                message = details.issuer_host ?
                    gettext('%(actor)s removed %(host)s, the team\'s single sign-on provider') :
                    gettext('%(actor)s removed the team\'s single sign-on provider');
                break;
            case 'sso_check_failing':
                values = { host: details.issuer_host };
                message = details.issuer_host ?
                    gettext('NewsBlur couldn\'t check the single sign-on settings at %(host)s. Sign in keeps using the last settings that worked.') :
                    gettext('NewsBlur couldn\'t check the single sign-on provider\'s settings. Sign in keeps using the last settings that worked.');
                break;
            case 'sso_check_recovered':
                values = { host: details.issuer_host };
                message = details.issuer_host ?
                    gettext('NewsBlur could check the single sign-on settings at %(host)s again') :
                    gettext('NewsBlur could check the single sign-on provider\'s settings again');
                break;
            // reader_team.js: people signing in through the team's provider (apps/team/sso_people.py). The person is
            // the actor once they have an account; someone with none yet is named by their email's domain alone.
            case 'sso_linked':
                message = gettext('%(actor)s linked their account to single sign-on');
                break;
            case 'sso_join_refused':
                var refused_name = details.name;
                if (details.reason == 'joining_off') {
                    if (entry.actor) {
                        message = gettext('%(actor)s signed in with single sign-on but didn\'t join, since joining at first sign in is off');
                    } else if (refused_name) {
                        message = gettext('Someone from %(name)s signed in with single sign-on but didn\'t join, since joining at first sign in is off');
                    } else {
                        message = gettext('Someone signed in with single sign-on but didn\'t join, since joining at first sign in is off');
                    }
                } else if (entry.actor) {
                    message = gettext('%(actor)s couldn\'t join because the team is full');
                } else if (refused_name) {
                    message = gettext('Someone from %(name)s couldn\'t join because the team is full');
                } else {
                    message = gettext('Someone couldn\'t join because the team is full');
                }
                values = entry.actor ? { actor: actor } : (refused_name ? { name: refused_name } : {});
                break;
            // reader_team.js: the owner turning joining at first sign in on or off (apps/team/sso_connection.py
            // set_joining).
            case 'sso_joining_changed':
                if (details.join_on_sign_in === true) {
                    message = gettext('%(actor)s let people join at first sign in');
                } else if (details.join_on_sign_in === false) {
                    message = gettext('%(actor)s turned off joining at first sign in');
                } else {
                    message = gettext('%(actor)s changed who joins at first sign in');
                }
                break;
            // reader_team.js: the owner turning Require single sign-on on or off (apps/team/sso_require.py
            // set_required), with how many teammates it covered then.
            case 'require_sso_on':
                if (details.teammates || details.teammates === 0) {
                    message = ngettext('%(actor)s required single sign-on for %(teammates)s teammate',
                        '%(actor)s required single sign-on for %(teammates)s teammates', details.teammates);
                    values.teammates = details.teammates;
                } else {
                    message = gettext('%(actor)s required single sign-on');
                }
                break;
            case 'require_sso_off':
                message = gettext('%(actor)s stopped requiring single sign-on');
                break;
            // reader_team.js: the owner setting how long teammates stay signed in (apps/team/sso_sessions.py
            // set_session_days), logged with the days before and after, null being no limit.
            case 'session_days_changed':
                if (details.days) {
                    message = ngettext('%(actor)s made teammates sign in again after %(days)s day',
                        '%(actor)s made teammates sign in again after %(days)s days', details.days);
                    values.days = details.days;
                } else if (details.days === null) {
                    message = gettext('%(actor)s stopped limiting how long teammates stay signed in');
                } else {
                    message = gettext('%(actor)s changed how long teammates stay signed in');
                }
                break;
            // reader_team.js: SCIM, where the team's identity provider keeps its directory (apps/team/scim.py): the
            // owner making its token, logged with whether it replaced one, and turning it off, by hand or by removing
            // the provider.
            case 'scim_token_made':
                message = details.replaced ?
                    gettext('%(actor)s made a new SCIM token, and the old one stopped working') :
                    gettext('%(actor)s turned on SCIM');
                break;
            case 'scim_turned_off':
                message = details.provider_removed ?
                    gettext('%(actor)s removed the single sign-on provider, which turned off SCIM') :
                    gettext('%(actor)s turned off SCIM');
                break;
            // reader_team.js: the directory turning off the team's owner, whose seat SCIM never ends; logged with no
            // actor.
            case 'scim_owner_kept':
                message = gettext('Your directory turned off %(username)s, who owns the team and stays on it');
                values = { username: named(details.user_id, details.username) || gettext('the owner') };
                break;
            // reader_team.js: a manager flagging or clearing a story as must read (apps/team/story_state.py).
            case 'story_must_read':
                if (details.story_title) {
                    message = gettext('%(actor)s flagged "%(story)s" as must read');
                    values = { actor: actor, story: details.story_title };
                } else {
                    message = gettext('%(actor)s flagged a story as must read');
                }
                break;
            case 'story_must_read_cleared':
                if (details.story_title) {
                    message = gettext('%(actor)s cleared must read on "%(story)s"');
                    values = { actor: actor, story: details.story_title };
                } else {
                    message = gettext('%(actor)s cleared must read on a story');
                }
                break;
            // reader_team.js: Coverage and schedules (apps/team/schedules.py, time_off.py, unread_alerts.py).
            case 'schedule_changed':
                if (details.kind === 'rotation') {
                    message = gettext('%(actor)s updated the rotation on %(folder)s');
                } else {
                    message = gettext('%(actor)s updated the timetable on %(folder)s');
                }
                values = { actor: actor, folder: folder_name(details.folder_path) };
                break;
            case 'schedule_removed':
                message = gettext('%(actor)s removed the schedule on %(folder)s');
                values = { actor: actor, folder: folder_name(details.folder_path) };
                break;
            case 'rotation_turned':
                if (details.early && entry.actor) {
                    message = gettext('%(actor)s handed the rotation on %(folder)s to %(people)s');
                    values = {
                        actor: actor,
                        folder: folder_name(details.folder_path),
                        people: (details.to_user_ids || []).map(function (id) { return named(id); }).filter(Boolean).join(', ') || gettext('a teammate')
                    };
                } else {
                    message = gettext('The rotation on %(folder)s turned to %(people)s');
                    values = {
                        folder: folder_name(details.folder_path),
                        people: (details.to_user_ids || []).map(function (id) { return named(id); }).filter(Boolean).join(', ') || gettext('the next teammate')
                    };
                }
                break;
            case 'time_off_started':
                message = entry.actor
                    ? gettext('%(actor)s started Time off for %(username)s')
                    : gettext('%(username)s started Time off');
                values = entry.actor
                    ? { actor: actor, username: named(details.user_id, details.username) }
                    : { username: named(details.user_id, details.username) };
                break;
            case 'time_off_ended':
                message = entry.actor
                    ? gettext('%(actor)s ended Time off for %(username)s')
                    : gettext('%(username)s returned from Time off');
                values = entry.actor
                    ? { actor: actor, username: named(details.user_id, details.username) }
                    : { username: named(details.user_id, details.username) };
                break;
            case 'folder_unread_alerted':
                message = gettext('Unread alert sent for %(folder)s (%(days)s days)');
                values = { folder: folder_name(details.folder_path), days: details.days || 7 };
                break;
            // reader_team.js: Step 19 Alerts and delivery activity entries.
            case 'quiet_hours_changed':
                message = details.enabled
                    ? gettext('%(actor)s updated the team quiet hours')
                    : gettext('%(actor)s turned off team quiet hours');
                values = { actor: actor };
                break;
            case 'alert_settings_changed':
                message = gettext('%(actor)s updated the team alert settings');
                values = { actor: actor };
                break;
            case 'broken_feed_alerted':
                message = details.reason === 'silent'
                    ? gettext('Broken feed alert sent: %(feed)s has gone quiet')
                    : gettext('Broken feed alert sent: %(feed)s is failing to fetch');
                values = { feed: details.feed_title || gettext('a team site') };
                break;
            case 'keyword_alert_created':
                message = details.is_spike
                    ? gettext('%(actor)s created the spike alert %(name)s')
                    : gettext('%(actor)s created the keyword alert %(name)s');
                values = { actor: actor, name: details.name || gettext('Untitled') };
                break;
            case 'keyword_alert_changed':
                message = details.is_spike
                    ? gettext('%(actor)s updated the spike alert %(name)s')
                    : gettext('%(actor)s updated the keyword alert %(name)s');
                values = { actor: actor, name: details.name || gettext('Untitled') };
                break;
            case 'keyword_alert_deleted':
                message = gettext('%(actor)s removed the keyword alert %(name)s');
                values = { actor: actor, name: details.name || gettext('Untitled') };
                break;
            // reader_team.js: Step 20 Digests and reports activity entries.
            case 'branding_changed':
                message = details.white_label
                    ? gettext('%(actor)s updated the team branding with White Label')
                    : gettext('%(actor)s updated the team branding');
                values = { actor: actor };
                break;
            case 'digest_created':
                message = gettext('%(actor)s created the digest %(name)s');
                values = { actor: actor, name: details.name || gettext('Untitled') };
                break;
            case 'digest_changed':
                message = gettext('%(actor)s updated the digest %(name)s');
                values = { actor: actor, name: details.name || gettext('Untitled') };
                break;
            case 'digest_deleted':
                message = gettext('%(actor)s removed the digest %(name)s');
                values = { actor: actor, name: details.name || gettext('Untitled') };
                break;
            case 'digest_sent':
                message = gettext('%(actor)s sent the digest %(name)s');
                values = { actor: actor, name: details.name || gettext('Untitled') };
                break;
            case 'briefing_settings_changed':
                message = details.enabled
                    ? gettext('%(actor)s updated the daily team briefing settings')
                    : gettext('%(actor)s turned off the daily team briefing');
                values = { actor: actor };
                break;
            case 'folder_publish_changed':
                message = gettext('%(actor)s updated publishing settings for %(folder)s');
                values = { actor: actor, folder: details.folder_title || gettext('a folder') };
                break;
            // reader_team.js: Step 21 Sources activity entries.
            case 'library_site_added':
                message = gettext('%(actor)s added %(title)s to the team library');
                values = { actor: actor, title: details.title || gettext('a site') };
                break;
            case 'library_site_removed':
                message = gettext('%(actor)s removed %(title)s from the team library');
                values = { actor: actor, title: details.title || gettext('a site') };
                break;
            case 'site_suggested':
                message = gettext('%(actor)s suggested %(title)s for the team');
                values = { actor: actor, title: details.title || gettext('a site') };
                break;
            case 'site_suggestion_approved':
                message = gettext('%(actor)s approved and added %(title)s');
                values = { actor: actor, title: details.title || gettext('a suggested site') };
                break;
            case 'site_suggestion_dismissed':
                message = gettext('%(actor)s dismissed the suggestion for %(title)s');
                values = { actor: actor, title: details.title || gettext('a site') };
                break;
            case 'newsletter_address_changed':
                message = details.enabled === false
                    ? gettext('%(actor)s turned off a team newsletter address')
                    : gettext('%(actor)s updated a team newsletter address');
                values = { actor: actor };
                break;
            case 'newsletter_address_rotated':
                message = gettext('%(actor)s rotated a team newsletter address');
                values = { actor: actor };
                break;
            case 'page_watcher_created':
                message = gettext('%(actor)s started watching %(name)s for changes');
                values = { actor: actor, name: details.name || gettext('a page') };
                break;
            case 'page_watcher_changed':
                message = gettext('%(actor)s updated page watcher %(name)s');
                values = { actor: actor, name: details.name || gettext('a page') };
                break;
            case 'page_watcher_deleted':
                message = gettext('%(actor)s removed page watcher %(name)s');
                values = { actor: actor, name: details.name || gettext('a page') };
                break;
            case 'google_alerts_imported':
                message = ngettext(
                    '%(actor)s imported %(count)s Google Alert into the team',
                    '%(actor)s imported %(count)s Google Alerts into the team',
                    details.added_count || 0
                );
                values = { actor: actor, count: details.added_count || 0 };
                break;
            case 'team_opml_imported':
                message = ngettext(
                    '%(actor)s imported %(count)s site from OPML',
                    '%(actor)s imported %(count)s sites from OPML',
                    details.feeds_added || 0
                );
                values = { actor: actor, count: details.feeds_added || 0 };
                break;
            case 'starter_folder_installed':
                message = gettext('%(actor)s installed the %(folder)s starter folder');
                values = { actor: actor, folder: details.folder_title || gettext('Starter') };
                break;
            case 'media_source_added':
                message = gettext('%(actor)s added %(title)s to the team');
                values = { actor: actor, title: details.feed_title || gettext('a media source') };
                break;
            case 'story_transcribed':
                message = gettext('%(actor)s saved a transcript for %(title)s');
                values = { actor: actor, title: details.story_title || gettext('a story') };
                break;
            default:
                message = entry.actor ? gettext('%(actor)s changed the team') : gettext('The team was changed');
                values = entry.actor ? { actor: actor } : {};
        }
        return { message: message, values: values };
    },

    // reader_team.js: what the Leave row and its confirmation say. When leaving closes the viewer's account, which
    // the team's single sign-on made (apps/team/sso_accounts.py leaving_closes_account), the server's sentence is the
    // row's hint and follows the question, as it comes, and the button says the account closes. A payload without
    // the key reads as one where leaving closes nothing. The question's values are set in bold by reader_team.js.
    leave_confirmation: function (team) {
        var closes = team.leaving_closes_account;
        return {
            hint: closes || gettext('Your account goes back to its own plan right away. On the free plan, your sites are muted until you pick the 64 to keep.'),
            question: gettext('Leave %(team)s now?'),
            values: { team: team.name },
            sentences: closes ? [closes] : [],
            button: closes ? gettext('Leave and close it') : gettext('Leave')
        };
    },

    // reader_team.js: what the Remove confirmation for one teammate says. Removing a teammate whose account the
    // team's single sign-on made closes it (apps/team/sso_accounts.py removal_closes_account), so the question
    // leaves out their plan and the server's closing sentence follows it. On a team where a removal signs the person
    // out (apps/team/sso_sessions.py removal_sign_out_message) that sentence comes last, for every teammate. The
    // server's sentences are shown as they come, and a payload without the keys reads as one where a removal does
    // neither.
    remove_confirmation: function (team, member) {
        var closing = team.removal_closes_account;
        var closes = !!(closing && closing.message && _.contains(closing.user_ids || [], member.user_id));
        return {
            question: closes ? gettext('Remove %(username)s from the team?') :
                gettext('Remove %(username)s from the team? Their account goes back to its own plan right away.'),
            values: { username: member.username },
            sentences: _.compact([closes && closing.message, team.removal_signs_out]),
            button: gettext('Remove')
        };
    },

    // reader_team.js: a single sign-on protocol as the Security tab names it, or nothing for one this version doesn't
    // know. Protocol names stay as they are in every language.
    sso_protocol_name: function (protocol) {
        if (protocol === 'oidc') return 'OpenID Connect';
        if (protocol === 'saml') return 'SAML';
        return '';
    },

    // reader_team.js: an Activity entry's own sentence ended as the reader's language ends a sentence, for an entry
    // that more sentences follow. The message keeps its placeholders for activity_message's values, so it is laid
    // into the translated ending as it is rather than interpolated.
    ended_sentence: function (message) {
        return gettext('%(sentence)s.').replace('%(sentence)s', message);
    },

    // reader_team.js: names inside an Activity sentence joined as the reader's language joins a list, "Courts and
    // Transit", as the dialog's own sentences join them (list_names).
    join_names: function (names) {
        try {
            return new Intl.ListFormat(document.documentElement.lang || 'en', { style: 'long', type: 'conjunction' }).format(names);
        } catch (e) {
            return names.join(', ');
        }
    },

    // reader_team.js: the place of a notification rule an Activity entry names (apps/team/notify_edits.py
    // _place_details): a team site by its title, or a team folder by its own title.
    notification_place: function (details) {
        if (details.feed_id) return details.feed_title || gettext('a site');
        var path = details.folder_path;
        return path && path.length ? path[path.length - 1] : gettext('the team\'s top level folder');
    },

    // reader_team.js: the day a rule was made required, as a notification rule's Activity entry gives it, or null.
    notification_day: function (value) {
        var date = NEWSBLUR.ReaderTeam.parse_date(value);
        if (!date || isNaN(date.getTime())) return null;
        var language = (document.documentElement.lang || 'en');
        return date.toLocaleDateString(language + '-u-nu-latn', { month: 'long', day: 'numeric' });
    },

    // reader_team.js: the team's notification limits in the order the Notifications tab lists them
    // (apps/team/notify_rules.py LIMITS).
    NOTIFICATION_LIMITS: ['notify_hourly_limit', 'notify_fetch_limit', 'source_hourly_limit', 'channel_hourly_limit', 'channel_fetch_limit'],

    // reader_team.js: one of the team's notification limits at a number, as a phrase.
    notification_limit_phrase: function (column, count) {
        var phrases = {
            notify_hourly_limit: ngettext('%(count)s team notification an hour for each teammate',
                '%(count)s team notifications an hour for each teammate', count),
            notify_fetch_limit: ngettext('%(count)s story per site per check for each teammate',
                '%(count)s stories per site per check for each teammate', count),
            source_hourly_limit: ngettext('%(count)s story an hour sent at once from each rule',
                '%(count)s stories an hour sent at once from each rule', count),
            channel_hourly_limit: ngettext('%(count)s channel post an hour',
                '%(count)s channel posts an hour', count),
            channel_fetch_limit: ngettext('%(count)s channel post per site per check',
                '%(count)s channel posts per site per check', count)
        };
        return interpolate(phrases[column], { count: count }, true);
    },

    // reader_team.js: an Activity entry of the team's reorganization with AI that names the record its Undo would
    // undo (apps/team/reorganize.py ACTION, details.reorganization_id).
    reorganize_undo_entry: function (entry) {
        return !!(entry && entry.action == 'folders_reorganized' && entry.details && entry.details.reorganization_id);
    },

    // reader_team.js: whether that entry offers Undo: only while the server says it would go through (undoable, at
    // most one entry on the team), and only to the owner and managers, the only ones it lists such an entry to.
    reorganize_undo_offered: function (entry, team) {
        return NEWSBLUR.ReaderTeam.reorganize_undo_entry(entry) && entry.undoable === true &&
            !!team && NEWSBLUR.ReaderTeam.team_sections(team).full_activity;
    },

    // reader_team.js: the last day that entry can be undone, from its undo_until, an Activity date in the server's
    // naive UTC form (parse_date), or null.
    reorganize_undo_until: function (entry) {
        return entry && entry.undo_until ? NEWSBLUR.ReaderTeam.parse_date(entry.undo_until) : null;
    },

    // reader_team.js: what the Activity tab asks before it undoes a bulk mark (make_activity_undo): a mark unread
    // comes back read, and a mark read of sites or of chosen stories comes back unread, but for what was read since.
    activity_undo_question: function (entry) {
        return entry.action == 'sites_marked_unread' ?
            gettext('Undo this? Those stories are read again for everyone.') :
            gettext('Undo this? Those stories are unread again for everyone, except any read since.');
    },

    // reader_team.js: a time in team.billing, which is Unix seconds (apps/team/client_billing.py), as a Date shown in
    // the reader's own zone.
    unix_date: function (seconds) {
        return _.isNumber(seconds) ? new Date(seconds * 1000) : null;
    },

    // reader_team.js: what the Billing tab shows, to the owner alone: the server sends team.billing to the owner and
    // to nobody else (apps/team/client_billing.py owner_billing). A team is billed by Stripe, where the owner changes
    // the plan and the card, or comped by NewsBlur with nothing to pay (apps/team/models.py Team.PROVIDER_CHOICES),
    // and a team whose plan ended can be bought again on the web (apps/team/stripe_billing.py team_purchase_refusal).
    // Everyone else is a teammate, with no billing to see.
    billing_state: function (team) {
        var owner = NEWSBLUR.ReaderTeam.owner_of(team);
        var state = {
            plan: team.plan,
            ended: team.status != 'active',
            owner: owner && owner.username,
            actions: []
        };
        var billing = team.billing;
        if (!billing) {
            state.kind = 'teammate';
            return state;
        }
        state.kind = 'owner';
        state.provider = billing.comped ? 'comp' : billing.provider;
        state.paid_through = billing.comped ? null : NEWSBLUR.ReaderTeam.unix_date(billing.paid_through);
        if (billing.pending_plan && !state.ended) {
            state.pending = {
                plan: billing.pending_plan,
                ends_team: !_.contains(['team', 'team_enterprise'], billing.pending_plan)
            };
        }
        if (state.ended) {
            state.actions = ['renew'];
        } else if (state.provider == 'stripe') {
            state.actions = ['change_plan', 'manage_stripe'];
        }
        return state;
    },

    // reader_team.js: why the server sent someone back from buying or switching a team plan, in the server's own
    // words: reason is the page's team_purchase, which opened the dialog (views/feed_list_view.js), and refusal is
    // NEWSBLUR.Globals.team_purchase_refusal, which the server reads from that same address and fills in only for a
    // reason it gives (templates/base.html, apps/team/client_billing.py purchase_refusal). Null when either is missing.
    purchase_notice: function (reason, refusal) {
        return NEWSBLUR.team_plans.purchase_notice(reason, refusal);
    },

    // reader_team.js: what the size control shows under the maximum team size the owner types into it, from the
    // team's own rates this month (team.billing). Above the largest size the server takes (team.max_seat_limit,
    // apps/team/models.py Team.chosen_seat_limit), it says so, and Save stays off (seat_limit_changed). At the size
    // the team has, it is the server's own sentence; at another whole number, the most a month would cost at it
    // (common/team_plans.js most_a_month_cents); a size that isn't a whole number of at least 1, or a comp, shows
    // none. Returns {size, cents, message, too_large} or null.
    seat_limit_most: function (team, typed, language) {
        var billing = team.billing;
        var check = NEWSBLUR.team_plans.check_size(typed, team.max_seat_limit);
        if (check.too_large) {
            return {
                size: null,
                cents: null,
                too_large: true,
                message: interpolate(ngettext(
                    'The largest maximum size a team can have is %(count)s person.',
                    'The largest maximum size a team can have is %(count)s people.', team.max_seat_limit), {
                    count: NEWSBLUR.team_plans.format_count(team.max_seat_limit, language)
                }, true)
            };
        }
        var size = check.size;
        if (!billing || billing.comped || !size) return null;
        if (size == team.seat_limit && billing.most_a_month_message) {
            return { size: size, cents: billing.most_a_month_cents, message: billing.most_a_month_message };
        }
        var cents = NEWSBLUR.team_plans.most_a_month_cents(billing.base_cents, billing.teammate_cents, size);
        return {
            size: size,
            cents: cents,
            message: interpolate(ngettext(
                'At a maximum size of %(count)s person, the team costs at most %(amount)s a month.',
                'At a maximum size of %(count)s people, the team costs at most %(amount)s a month.', size), {
                count: size, amount: NEWSBLUR.team_plans.format_money(cents, billing.currency, language)
            }, true)
        };
    },

    // reader_team.js: what the viewer can change on one of the team's folders, the way the server allows it
    // (apps/team/views.py _folder_editor_membership, apps/team/folder_edits.py). Whoever the listing says may edit
    // (can_edit: the owner and managers, and members while the team lets them, apps/team/models.py
    // TeamMember.can_edit_folders) changes every folder they see while the team is active; anyone else reads them.
    // The top level folder takes the team's name, so it is never renamed, moved, deleted or given to only some
    // teammates, but it takes an icon, assignees and sites.
    folder_controls: function (listing, folder, team_status) {
        var editable = !!(listing && listing.can_edit) && team_status == 'active';
        var root = !folder || folder.parent_id === null;
        return {
            editable: editable,
            root: root,
            rename: editable && !root,
            move: editable && !root,
            delete: editable && !root,
            audience: editable && !root,
            icon: editable,
            assignees: editable,
            sites: editable
        };
    },

    // reader_team.js: flat-team principle — every active teammate can always edit team folders; toggle removed.
    members_edit_setting: function (team, pending) {
        return null;
    },

    // reader_team.js: flat-team principle — every active teammate has full access to manage team folders.
    leaves_viewer_out: function (listing, folder_id, audience, viewer) {
        return false;
    },

    // reader_team.js: a team folder's read modes from the least shared to the most (apps/team/models.py
    // TeamFolder.MODE_ORDER). A site in two team folders is read in the more shared of their modes by whoever gets
    // both (apps/team/folders.py overlay_data site_modes).
    READ_MODES: ['personal', 'receipts', 'shared'],

    // reader_team.js: what a folder's read mode means for the people who get it, as its settings say it.
    read_mode_meaning: function (mode) {
        if (mode == 'receipts') return gettext('Everyone who gets it keeps their own read status, and every story shows who has read it.');
        if (mode == 'personal') return gettext('Everyone who gets it keeps their own read status, and nobody sees what anyone reads.');
        return gettext('Everyone who gets it shares one read status: a story read by anyone is read for everyone, and shows who read it first.');
    },

    // reader_team.js: how many people get a folder, the owner among them: everyone on the team for "everyone".
    folder_people: function (listing, folder) {
        var audience = folder.effective_audience;
        return audience == 'everyone' || !_.isArray(audience) ? listing.members.length : audience.length;
    },

    // reader_team.js: what the question before a read mode switch says, as a message and its values, the folder's
    // name to be set in bold. It is true to what the server does (apps/team/read_rows.py): leaving shared, everyone
    // who gets the folder starts from the team's read status and reads on their own; returning to shared, a story any
    // of them has read is read for all of them, and from personal nobody is named as its reader; between read receipts
    // and personal everyone keeps their read status and only what is shown changes. people counts who get it.
    read_mode_question: function (from, to, folder_title, people) {
        var message;
        if (to == 'shared') {
            message = from == 'personal' ?
                ngettext('Switch %(folder)s back to shared read status? What the one person who gets it has read becomes the team\'s read status, with nobody named as its reader.',
                    'Switch %(folder)s back to shared read status? Any story one of the %(count)s teammates who get it has read becomes read for all of them, with nobody named as its reader.', people) :
                ngettext('Switch %(folder)s back to shared read status? What the one person who gets it has read becomes the team\'s read status.',
                    'Switch %(folder)s back to shared read status? Any story one of the %(count)s teammates who get it has read becomes read for all of them.', people);
        } else if (from == 'shared') {
            message = to == 'receipts' ?
                ngettext('Switch %(folder)s to read receipts? The one person who gets it starts from the team\'s read status and reads on their own from then on, and sees who has read each story.',
                    'Switch %(folder)s to read receipts? The %(count)s teammates who get it each start from the team\'s read status and read on their own from then on, and see who has read each story.', people) :
                ngettext('Switch %(folder)s to personal read status? The one person who gets it starts from the team\'s read status and reads on their own from then on, and nobody sees what they read.',
                    'Switch %(folder)s to personal read status? The %(count)s teammates who get it each start from the team\'s read status and read on their own from then on, and nobody sees what anyone reads.', people);
        } else {
            message = to == 'personal' ?
                ngettext('Switch %(folder)s to personal read status? The one person who gets it keeps their read status as it is. Only what is shown changes: nobody sees who has read each story any more.',
                    'Switch %(folder)s to personal read status? The %(count)s teammates who get it keep their read status as it is. Only what is shown changes: nobody sees who has read each story any more.', people) :
                ngettext('Switch %(folder)s to read receipts? The one person who gets it keeps their read status as it is. Only what is shown changes: from now on everyone sees who has read each story.',
                    'Switch %(folder)s to read receipts? The %(count)s teammates who get it keep their read status as it is. Only what is shown changes: from now on everyone sees who has read each story.', people);
        }
        return { message: message, values: { folder: folder_title, count: people } };
    },

    // reader_team.js: the sites of a folder that some of the people who get it read in a more shared mode, because
    // another listed folder that holds them is more shared (apps/team/folders.py overlay_data site_modes), each with
    // that folder, its mode, how many get both folders and whether that is everyone who gets this one. The listing
    // names only the folders the viewer sees, so a folder hidden from a member is not among them.
    more_shared_sites: function (listing, folder) {
        var rules = NEWSBLUR.ReaderTeam;
        var rank = _.indexOf(rules.READ_MODES, folder.read_mode || 'shared');
        var people = function (audience) {
            return audience == 'everyone' || !_.isArray(audience) ? _.pluck(listing.members, 'user_id') : audience;
        };
        var here = people(folder.effective_audience);
        return _.compact(_.map(folder.sites, function (site) {
            var others = _.compact(_.map(site.also_in || [], function (folder_id) {
                var other = rules.listed_folder(listing, folder_id);
                return other && _.indexOf(rules.READ_MODES, other.read_mode || 'shared') > rank ? other : null;
            }));
            if (!others.length) return null;
            var most = _.max(others, function (other) { return _.indexOf(rules.READ_MODES, other.read_mode || 'shared'); });
            var both = _.intersection(here, people(most.effective_audience));
            if (!both.length) return null;
            return {
                feed_id: site.feed_id, feed_title: site.feed_title, folder_title: most.title, mode: most.read_mode || 'shared',
                count: both.length, everyone: both.length == here.length
            };
        }));
    },

    // reader_team.js: the folder a listing names by id, where null names the top level folder (a team with no
    // folders yet lists it without an id).
    listed_folder: function (listing, folder_id) {
        if (!listing) return null;
        return _.find(listing.folders, function (folder) {
            return folder_id === null ? folder.parent_id === null : folder.id === folder_id;
        }) || null;
    },

    // reader_team.js: a folder's id and the ids of every folder inside it, at any depth.
    folder_subtree: function (listing, folder_id) {
        var ids = [folder_id];
        for (var i = 0; i < ids.length; i++) {
            _.each(listing.folders, function (folder) {
                if (folder.parent_id !== null && folder.parent_id === ids[i] && !_.contains(ids, folder.id)) ids.push(folder.id);
            });
        }
        return ids;
    },

    // reader_team.js: who gets a folder once the folders above it narrow it (apps/team/folders.py
    // TeamFolderTree.effective_audience): "everyone", or the user ids every folder on the way up shares it with.
    // change, {folder_id, audience}, asks what it would be with one folder's own audience set to something else.
    effective_audience: function (listing, folder_id, change) {
        var audience = 'everyone';
        var seen = [];
        var folder = NEWSBLUR.ReaderTeam.listed_folder(listing, folder_id);
        while (folder && !_.contains(seen, folder.id)) {
            seen.push(folder.id);
            var own = change && change.folder_id === folder.id ? change.audience : folder.audience;
            if (own != 'everyone') audience = audience == 'everyone' ? own.slice() : _.intersection(audience, own);
            folder = folder.parent_id === null ? null : NEWSBLUR.ReaderTeam.listed_folder(listing, folder.parent_id);
        }
        return audience;
    },

    sees: function (audience, user_id) {
        return audience == 'everyone' || _.contains(audience, user_id);
    },

    // reader_team.js: the assignments a new audience for a folder would end, as {user_id, folder_id}, one for each
    // teammate assigned to it or to a folder inside it who would no longer get that folder. The server drops those
    // assignments when it saves the audience (apps/team/folder_edits.py set_folder_audience), so the dialog says so
    // before it sends the change.
    assignments_lost: function (listing, folder_id, audience) {
        var rules = NEWSBLUR.ReaderTeam;
        var change = { folder_id: folder_id, audience: audience };
        return _.flatten(_.map(rules.folder_subtree(listing, folder_id), function (id) {
            var folder = rules.listed_folder(listing, id);
            var before = rules.effective_audience(listing, id);
            var after = rules.effective_audience(listing, id, change);
            return _.compact(_.map(folder.assignees, function (user_id) {
                return rules.sees(before, user_id) && !rules.sees(after, user_id) ? { user_id: user_id, folder_id: id } : null;
            }));
        }), true);
    },

    // reader_team.js: what deleting a folder takes with it (apps/team/folder_edits.py delete_team_folder): the
    // folders inside it, and its sites, apart from those another team folder also holds, which stay there.
    delete_effects: function (listing, folder_id) {
        var rules = NEWSBLUR.ReaderTeam;
        var ids = rules.folder_subtree(listing, folder_id);
        var leaving = [];
        var staying = [];
        var counted = [];
        _.each(ids, function (id) {
            _.each(rules.listed_folder(listing, id).sites, function (site) {
                if (_.contains(counted, site.feed_id)) return;
                counted.push(site.feed_id);
                var elsewhere = _.find(site.also_in || [], function (other_id) { return !_.contains(ids, other_id); });
                var other = !_.isUndefined(elsewhere) && rules.listed_folder(listing, elsewhere);
                if (other) {
                    staying.push({ feed_title: site.feed_title, folder_title: other.title });
                } else {
                    leaving.push(site.feed_title);
                }
            });
        });
        return { folders_inside: ids.length - 1, leaving: leaving.length, staying: staying };
    }

});

// ==========
// = Dialog =
// ==========

_.extend(NEWSBLUR.ReaderTeam.prototype, NEWSBLUR.SettingsDialog, {

    runner: function () {
        this.options.onOpen = _.bind(function () {
            this.resize_modal();
            this.focus_name_prompt();
            // reader_team.js: a team that loaded before the dialog finished opening was drawn while hidden, where
            // the tab strip has no size to bring the open tab into view in.
            this.show_active_tab();
            this.dialog_shown();
        }, this);
        this.make_modal();
        this.bind_events();
        this.open_modal();
        this.load_team();
    },

    // reader_team.js: every tab the dialog shows, in order. Flat-team principle: every active teammate sees all tabs.
    tabs: function () {
        return [
            { name: 'members', title: gettext('Members'), make: this.make_members_tab },
            { name: 'folders', title: gettext('Folders'), make: this.make_folders_tab },
            { name: 'coverage', title: gettext('Coverage'), make: this.make_coverage_tab },
            { name: 'notifications', title: gettext('Notifications'), make: this.make_notifications_tab },
            { name: 'digests', title: gettext('Digests & reports'), make: this.make_digests_tab },
            { name: 'security', title: gettext('Security'), make: this.make_security_tab },
            { name: 'activity', title: gettext('Activity'), make: this.make_activity_tab },
            { name: 'billing', title: gettext('Billing'), make: this.make_billing_tab }
        ];
    },

    visible_tabs: function () {
        var role = this.team.role;
        return _.filter(this.tabs(), function (tab) {
            return !tab.roles || _.contains(tab.roles, role);
        });
    },

    make_modal: function () {
        this.$modal = $.make('div', { className: 'NB-modal-preferences NB-modal-team NB-modal' }, [
            this.make_tabs([], null),
            $.make('h2', { className: 'NB-modal-title' }, [
                $.make('div', { className: 'NB-icon' }),
                gettext('Team')
            ]),
            $.make('div', { className: 'NB-team-body' }, [
                $.make('div', { className: 'NB-tab NB-active NB-team-loading' }, [
                    $.make('div', { className: 'NB-modal-loading NB-active' })
                ])
            ])
        ]);
    },

    load_team: function () {
        this.load_error = null;
        this.model.fetch_team(_.bind(function (data) {
            this.loaded = true;
            this.team = data.team;
            this.render();
            this.animate_sections($('.NB-tab.NB-active', this.$modal));
            this.focus_name_prompt();
            if (this.team && this.active_tab == 'folders') this.load_folders();
            if (this.team && this.active_tab == 'folders') this.load_notifications();
            if (this.team && this.active_tab == 'coverage') this.load_coverage();
            if (this.team && this.active_tab == 'notifications') this.load_notifications();
            if (this.team && this.active_tab == 'digests') this.load_team_digests_tab();
            // reader_team.js: opened on the Security tab, as its emails' links open it (team_tab=security). render
            // has put a member, who doesn't get the tab, on Members by now.
            if (this.team && this.active_tab == 'security') this.load_security();
            // reader_team.js: opened on the Activity tab, as the notice after a team mark as read opens it
            // (reader.js draw_team_mark_notice).
            if (this.team && this.active_tab == 'activity' && this.activity.stale) this.load_activity(1);
        }, this), _.bind(function (data) {
            this.load_error = this.failure_message(data);
            this.render();
        }, this));
    },

    // reader_team.js: the name prompt takes the cursor once both the team and the open dialog are there,
    // whichever comes last.
    focus_name_prompt: function () {
        var $input = $('.NB-team-name-prompt input', this.$modal);
        if ($input.length && $input.is(':visible') && !this.prompt_focused) {
            this.prompt_focused = true;
            $input.focus().select();
        }
    },

    // ===========
    // = Drawing =
    // ===========

    // reader_team.js: the whole dialog is drawn again from this.team and the dialog's own state after every
    // change, keeping the open tab, where it was scrolled to and anything typed and not yet sent.
    render: function () {
        if (this.closed) return;
        this.rendering = true;
        // reader_team.js: what a tooltip (reader_utils.js show_tip) points at may not survive the redraw.
        NEWSBLUR.utils.hide_tip();
        var $body = $('.NB-team-body', this.$modal);
        var $old_tab = $('.NB-tab.NB-active', $body);
        // reader_team.js: opening a folder's settings starts them at the top, and going back to the list returns
        // to where it was left (scroll_to).
        var scroll_top = _.isNumber(this.scroll_to) ? this.scroll_to : $old_tab.scrollTop();
        this.scroll_to = null;
        var tab_height = $old_tab.length && !$old_tab.hasClass('NB-team-loading') ? $old_tab[0].style.height : '';
        var focus = this.capture_focus();
        this.capture_drafts();
        this.detach_icon_editor();

        var $strip = $('.NB-modal-tabs', this.$modal);
        $strip.children('.NB-modal-tab').remove();
        var $tabs;
        if (!this.loaded) {
            $tabs = [this.make_tab('error', this.make_load_error(), true)];
            this.$modal.addClass('NB-team-single');
        } else if (!this.team) {
            $tabs = [this.make_tab('none', this.make_none_tab(), true)];
            this.$modal.addClass('NB-team-single');
        } else {
            this.$modal.removeClass('NB-team-single');
            var tabs = this.visible_tabs();
            var active_tab = this.active_tab;
            if (!_.find(tabs, function (tab) { return tab.name == active_tab; })) this.active_tab = tabs[0].name;
            _.each(tabs, function (tab) {
                $strip.append($.make('div', {
                    className: 'NB-modal-tab NB-modal-tab-' + tab.name + (tab.name == this.active_tab ? ' NB-active' : ''),
                    role: 'tab',
                    tabindex: '0',
                    'data-tab': tab.name
                }, tab.title));
            }, this);
            $tabs = _.map(tabs, function (tab) {
                return this.make_tab(tab.name, tab.make.call(this), tab.name == this.active_tab);
            }, this);
        }
        $body.empty().append($tabs);

        var $new_tab = $('.NB-tab.NB-active', $body);
        if (tab_height) $('.NB-tab', $body).css('height', tab_height);
        $new_tab.scrollTop(scroll_top);
        this.restore_drafts();
        this.restore_focus(focus);
        this.rendering = false;
        this.resize();
        // reader_team.js: drawing the tabs again starts the phone's tab strip back at its start.
        this.show_active_tab();
        if (this.loaded && this.team) this.after_render($new_tab);
    },

    // reader_team.js: a field drawn with the value it saves (data-saved) holds a draft only while it says
    // something else, so a change a teammate makes shows in a field nobody has touched, and one being typed in stays.
    capture_drafts: function () {
        $('[data-draft]', this.$modal).each(_.bind(function (i, field) {
            var $field = $(field);
            var saved = $field.attr('data-saved');
            if (!_.isUndefined(saved) && $field.val() == saved) {
                delete this.drafts[$field.attr('data-draft')];
            } else {
                this.drafts[$field.attr('data-draft')] = $field.val();
            }
        }, this));
    },

    // reader_team.js: the control that had the keyboard keeps it through a redraw, its caret where it was, so a
    // change arriving from a teammate doesn't take the cursor out of a field. focus_after_render moves it instead.
    capture_focus: function () {
        var active = document.activeElement;
        if (!active || !this.$modal || !$.contains(this.$modal[0], active)) return null;
        var key = $(active).attr('data-focus');
        if (!key) return null;
        var focus = { key: key };
        try {
            focus.start = active.selectionStart;
            focus.end = active.selectionEnd;
        } catch (e) {
            focus.start = null;
        }
        return focus;
    },

    restore_focus: function (focus) {
        var key = this.focus_after_render || (focus && focus.key);
        this.focus_after_render = null;
        if (!key) return;
        var $control = $('[data-focus="' + key + '"]', this.$modal).first();
        if (!$control.length || $control.is(':disabled')) return;
        $control[0].focus({ preventScroll: true });
        if (focus && focus.key == key && _.isNumber(focus.start)) {
            try {
                $control[0].setSelectionRange(focus.start, focus.end);
            } catch (e) {
                // reader_team.js: a button or checkbox has no caret to put back.
            }
        }
    },

    restore_drafts: function () {
        $('[data-draft]', this.$modal).each(_.bind(function (i, field) {
            var name = $(field).attr('data-draft');
            if (_.has(this.drafts, name) && this.drafts[name] !== null) $(field).val(this.drafts[name]);
        }, this));
    },

    make_load_error: function () {
        if (!this.load_error) return [];
        return [
            this.make_notice('error', [
                $.make('div', { className: 'NB-team-notice-text' }).text(this.load_error),
                $.make('div', { className: 'NB-team-notice-buttons' }, [
                    this.make_button('NB-team-retry', gettext('Try again'))
                ])
            ])
        ];
    },

    // reader_team.js: a callout above the groups, for what the reader has to know before anything else.
    make_notice: function (kind, children) {
        return $.make('div', { className: 'NB-team-notice NB-team-notice-' + kind, role: kind == 'error' ? 'alert' : 'status' }, children);
    },

    make_button: function (class_name, label, options) {
        options = options || {};
        return $.make('button', {
            type: 'button',
            className: 'NB-modal-submit-button NB-modal-submit-' + (options.color || 'grey') + ' ' + class_name,
            disabled: !!options.disabled
        }, label);
    },

    make_link_button: function (class_name, label, tip) {
        var attrs = { type: 'button', className: 'NB-team-link-button ' + class_name };
        if (tip) attrs['data-tip'] = tip;
        return $.make('button', attrs, label);
    },

    make_error: function (key) {
        if (!this.errors[key]) return null;
        return $.make('div', { className: 'NB-preference-error NB-team-error', role: 'alert' }).text(this.errors[key]);
    },

    // reader_team.js: a name, address or team name someone typed goes in as text, never as markup, and finds its
    // own direction in a page of the other direction.
    make_text: function (class_name, text) {
        return $.make('span', { className: class_name, dir: 'auto' }).text(text);
    },

    make_value: function (value, detail) {
        return $.make('div', { className: 'NB-team-value' }, _.compact([
            $.make('div', { className: 'NB-team-value-main' }, value),
            detail && $.make('div', { className: 'NB-team-value-detail' }, detail)
        ]));
    },

    // reader_team.js: a translated sentence with names in it, the names in bold and kept as text.
    make_sentence: function (message, values, bold) {
        var nodes = {};
        _.each(values, function (value, key) {
            nodes[key] = _.contains(bold || [], key) ? $.make('b', { dir: 'auto' }).text(String(value))[0] : String(value);
        });
        return NEWSBLUR.utils.interpolate_nodes(message, nodes);
    },

    format_day: function (date) {
        if (!date) return '';
        var language = document.documentElement.lang || 'en';
        return date.toLocaleDateString(language + '-u-nu-latn', { month: 'long', day: 'numeric', year: 'numeric' });
    },

    format_short_day: function (date) {
        if (!date) return '';
        var language = document.documentElement.lang || 'en';
        return date.toLocaleDateString(language + '-u-nu-latn', { month: 'short', day: 'numeric' });
    },

    format_moment: function (date) {
        if (!date) return '';
        var language = document.documentElement.lang || 'en';
        var options = { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' };
        if (date.getFullYear() != new Date().getFullYear()) options.year = 'numeric';
        return date.toLocaleString(language + '-u-nu-latn', options);
    },

    format_money: function (cents, currency) {
        return NEWSBLUR.team_plans.format_money(cents, currency, document.documentElement.lang || 'en');
    },

    format_month: function (month) {
        return NEWSBLUR.team_plans.format_month(month, document.documentElement.lang || 'en');
    },

    make_avatar: function (member) {
        var initial = (member.username || '?').charAt(0).toUpperCase();
        var hue = _.reduce((member.username || '').split(''), function (sum, letter) {
            return (sum * 31 + letter.charCodeAt(0)) % 360;
        }, 0);
        var $initial = $.make('div', { className: 'NB-team-avatar NB-team-avatar-initial', style: '--nb-avatar-hue: ' + hue, 'aria-hidden': 'true' }).text(initial);
        if (!member.photo_url) return $initial;
        // reader_team.js: a photo that fails to load gives way to the initial.
        return $.make('img', { className: 'NB-team-avatar', src: member.photo_url, alt: '' }).on('error', function () {
            $(this).replaceWith($initial);
        });
    },

    // ================
    // = Members tab  =
    // ================

    make_members_tab: function () {
        var team = this.team;
        var sections = NEWSBLUR.ReaderTeam.team_sections(team);
        return [
            this.make_purchase_notice(),
            this.make_ended_notice(),
            this.make_transfer_request(),
            this.make_personal_email_card(),
            sections.rename && team.name_needs_confirming && this.make_name_prompt(),
            this.make_team_group(sections),
            this.make_reading_presence_group(),
            this.make_teammates_group(),
            sections.invite && this.make_invite_group(),
            sections.hand_over && this.make_hand_over_group(),
            sections.leave && this.make_leave_group()
        ];
    },

    make_purchase_notice: function () {
        if (!this.notice) return null;
        return this.make_notice('warning', [$.make('div', { className: 'NB-team-notice-text' }).text(this.notice)]);
    },

    make_ended_notice: function () {
        var team = this.team;
        if (team.status == 'active') return null;
        var state = NEWSBLUR.ReaderTeam.billing_state(team);
        var text;
        if (state.kind == 'owner') {
            text = state.paid_through ?
                interpolate(gettext('The team\'s plan ended on %(date)s, so everyone on it is back on their own plan. Paying for it again brings the team straight back.'), { date: this.format_day(state.paid_through) }, true) :
                gettext('The team\'s plan has ended, so everyone on it is back on their own plan. Paying for it again brings the team straight back.');
        } else {
            text = interpolate(gettext('The team\'s plan has ended, so everyone on it is back on their own plan. When %(owner)s pays for it again, the team comes straight back.'), { owner: state.owner }, true);
        }
        return this.make_notice('warning', _.compact([
            $.make('div', { className: 'NB-team-notice-text' }).text(text),
            state.kind == 'owner' && $.make('div', { className: 'NB-team-notice-buttons' }, [
                this.make_button('NB-team-open-upgrade', gettext('Renew the plan'), { color: 'green' })
            ])
        ]));
    },

    // reader_team.js: the teammate the owner asked to take the team over sees the request first, with what taking it
    // over costs in the server's words (team.transfer.message, apps/team/client_billing.py transfer_terms), and the
    // most a month can cost at the size the team keeps. A paid team's Accept and pay goes to the checkout with the
    // transfer's rate version and size (accept_transfer), and pressing it is the agreement to the rates, which the
    // line under it states; a comp is accepted here, with nothing to agree to.
    make_transfer_request: function () {
        var transfer = this.team.transfer;
        if (!transfer || !transfer.is_pending_owner) return null;
        var owner = NEWSBLUR.ReaderTeam.owner_of(this.team);
        var owner_name = owner ? owner.username : gettext('The owner');
        var values = {
            owner: owner_name,
            team: this.team.name,
            date: this.format_day(NEWSBLUR.ReaderTeam.parse_date(transfer.expire_date))
        };
        var free = NEWSBLUR.team_plans.transfer_is_free(transfer);
        var turning = !free && NEWSBLUR.team_plans.month_turning(NEWSBLUR.Globals.team_month_turning, Date.now() / 1000);
        var agreement = null;
        var most = null;
        if (!free && _.isNumber(transfer.base_cents) && _.isNumber(transfer.teammate_cents) && transfer.seat_limit) {
            var cents = NEWSBLUR.team_plans.most_a_month_cents(transfer.base_cents, transfer.teammate_cents, transfer.seat_limit);
            most = interpolate(ngettext(
                'At its maximum size of %(count)s person, the team costs at most %(amount)s a month.',
                'At its maximum size of %(count)s people, the team costs at most %(amount)s a month.', transfer.seat_limit), {
                count: transfer.seat_limit, amount: this.format_money(cents, transfer.currency)
            }, true);
            agreement = $.make('div', { className: 'NB-team-agree-line NB-team-muted', id: 'NB-team-transfer-agree-line' },
                interpolate(gettext('By accepting you agree to pay %(base)s a month, plus %(teammate)s for each other teammate who reads a story that month.'), {
                    base: this.format_money(transfer.base_cents, transfer.currency),
                    teammate: this.format_money(transfer.teammate_cents, transfer.currency)
                }, true));
        }
        var text = free ?
            gettext('%(owner)s stays on as a member. This request runs out on %(date)s.') :
            gettext('From the day you pay, the team is yours, and %(owner)s stays on as a member. This request runs out on %(date)s.');
        return this.make_notice('accent NB-team-transfer-request', _.compact([
            $.make('div', { className: 'NB-team-notice-title' }, this.make_sentence(
                gettext('%(owner)s asked you to take over %(team)s'), values, ['owner', 'team'])),
            transfer.message && $.make('div', { className: 'NB-team-notice-text' }).text(transfer.message),
            most && $.make('div', { className: 'NB-team-notice-text' }).text(most),
            $.make('div', { className: 'NB-team-notice-text' }, this.make_sentence(text, values, ['owner'])),
            $.make('div', { className: 'NB-team-notice-buttons' }, [
                this.make_button('NB-team-transfer-accept', free ? gettext('Accept') : gettext('Accept and pay'), {
                    color: 'green', disabled: this.busy.transfer || (!free && !!turning)
                }).attr('aria-describedby', agreement ? 'NB-team-transfer-agree-line' : null),
                this.make_button('NB-team-transfer-decline', gettext('Decline'), { disabled: this.busy.transfer })
            ]),
            agreement,
            turning && $.make('div', { className: 'NB-team-notice-text NB-team-turning', role: 'status' }).text(turning.message),
            this.make_error('transfer')
        ]));
    },

    // reader_team.js: on a team that requires single sign-on, someone the server asks for a personal email
    // (team.personal_email.asked) with none confirmed reads the ask at the top of Members, with a field to add one,
    // until one is confirmed or they dismiss the card. Account's row (reader_account.js) follows the same rules
    // (common/team_security.js personal_email_view).
    make_personal_email_card: function () {
        var security = NEWSBLUR.team_security;
        var view = this.personal_email_view;
        var shown = security.personal_email_view(this.team.personal_email, 'card', {
            editing: view.editing,
            notice: view.notice,
            dismissed: security.personal_email_dismissed(NEWSBLUR.Preferences, this.team.id)
        });
        if (!shown) return null;
        var busy = !!this.busy.personal_email;
        var sending_label = gettext('Sending...');
        return this.make_notice('accent NB-team-personal-email', _.compact([
            $.make('button', {
                type: 'button',
                className: 'NB-team-personal-email-dismiss',
                'data-focus': 'personal-email-dismiss',
                title: gettext('Dismiss'),
                'aria-label': gettext('Dismiss')
            }, [$.make('span', { className: 'NB-team-icon NB-team-icon-close', 'aria-hidden': 'true' })]),
            shown.hint && $.make('div', { className: 'NB-team-notice-text NB-team-personal-email-text', dir: 'auto' }).text(shown.hint),
            shown.lines.length && this.make_personal_email_lines(shown.lines),
            shown.field && $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-personal-email-input' }, gettext('Personal email')),
            shown.field && $.make('div', { className: 'NB-team-inline NB-team-personal-email-inline' }, _.compact([
                $.make('input', {
                    type: 'email',
                    id: 'NB-team-personal-email-input',
                    className: 'NB-team-input NB-team-personal-email-input',
                    dir: 'ltr',
                    autocomplete: 'email',
                    spellcheck: 'false',
                    'data-draft': 'personal_email',
                    'data-focus': 'personal-email-input'
                }),
                this.make_button('NB-team-personal-email-add', busy && view.sending == 'add' ? sending_label : gettext('Add'), {
                    color: 'green', disabled: busy
                }).attr('data-focus', 'personal-email-add'),
                shown.cancel && this.make_link_button('NB-team-personal-email-cancel', gettext('Cancel')).attr('data-focus', 'personal-email-cancel')
            ])),
            (shown.send_again || shown.other_address) && $.make('div', { className: 'NB-team-notice-buttons NB-team-personal-email-buttons' }, _.compact([
                shown.send_again && this.make_button('NB-team-personal-email-again', busy && view.sending == 'again' ? sending_label : gettext('Send again'), {
                    disabled: busy
                }).attr('data-focus', 'personal-email-again'),
                shown.other_address && this.make_link_button('NB-team-personal-email-other', gettext('Use a different address'))
                    .attr({ 'data-focus': 'personal-email-other', disabled: busy })
            ])),
            this.make_error('personal_email')
        ]));
    },

    // reader_team.js: the card's lines, each the server's sentence as it sent it, or one of ours with the address laid
    // in as text.
    make_personal_email_lines: function (lines) {
        return $.make('div', { className: 'NB-team-personal-email-lines' }, _.map(lines, function (line) {
            var $text = $.make('div', { className: 'NB-team-notice-text NB-team-personal-email-text', dir: 'auto' });
            return line.values ? $text.append(this.make_sentence(line.message, line.values, ['email'])) : $text.text(line.message);
        }, this));
    },

    // reader_team.js: Add sends the address typed, and Send again the one waiting to be confirmed as the server sent
    // it; either way the request carries the address alone (common/team_security.js personal_email_add). The answer
    // is the person's personal email as it is now, which the card draws from, with the server's sentence to show; a
    // refusal leaves the field holding what was typed, with the refusal under it.
    add_personal_email: function (again) {
        var state = this.team && this.team.personal_email;
        if (!state || this.busy.personal_email) return;
        var $field = $('[data-draft="personal_email"]', this.$modal);
        var params = again ?
            (state.pending_email ? { email: state.pending_email } : null) :
            NEWSBLUR.team_security.personal_email_add($field.val());
        if (!params) {
            if (!again) $field.focus();
            return;
        }
        this.personal_email_view.sending = again ? 'again' : 'add';
        this.act('personal_email', 'sso/personal_email/add', params, {
            send: _.bind(function (data, done, failed) {
                this.model.team_action('sso/personal_email/add', params, done, failed);
            }, this),
            success: function (response) {
                var answer = NEWSBLUR.team_security.personal_email_answer(response, this.personal_email_view);
                if (this.team && answer.state) this.team.personal_email = answer.state;
                this.personal_email_view = _.extend(answer.view, { sending: null });
                if (!again) {
                    this.forget_draft('personal_email', params.email);
                    this.focus_after_render = 'personal-email-other';
                }
            },
            failure: function () {
                this.personal_email_view.sending = null;
                if (!again) this.focus_after_render = 'personal-email-input';
            }
        });
    },

    // reader_team.js: "Use a different address" opens the card's field over the address waiting to be confirmed,
    // and Cancel or Escape closes it again, the keyboard going to the field and back to the link that opened it.
    edit_personal_email: function (editing) {
        this.personal_email_view.editing = editing;
        delete this.errors.personal_email;
        this.focus_after_render = editing ? 'personal-email-input' : 'personal-email-other';
        this.render();
    },

    // reader_team.js: Dismiss hides the card for this team, on the web alone: the account's preferences keep the
    // team's id (common/team_security.js personal_email_dismissed), so it stays gone across reloads and another
    // team asks again. The keyboard goes to the Members tab, where the card was.
    dismiss_personal_email: function () {
        if (!this.team) return;
        this.model.preference(NEWSBLUR.team_security.PERSONAL_EMAIL_DISMISSED, String(this.team.id));
        this.personal_email_view.editing = false;
        this.render();
        $('.NB-modal-tab-members', this.$modal).focus();
    },

    // reader_team.js: a member of a team that requires single sign-on reads so under the team's name. The owner and
    // managers have the Security tab, which says more.
    sso_member_line: function () {
        if (this.team.role != 'member' || !NEWSBLUR.team_security.requires_sso(this.team)) return null;
        return $.make('span', { className: 'NB-team-sso-member-line' }).text(gettext('Your team signs in with single sign-on.'));
    },

    make_name_input: function (class_name) {
        return $.make('input', {
            type: 'text',
            className: 'NB-team-input NB-team-name-input ' + (class_name || ''),
            maxlength: 100,
            dir: 'auto',
            'data-draft': 'team_name',
            'aria-label': gettext('Team name'),
            value: this.team.name
        });
    },

    // reader_team.js: a team bought from a store or the web starts with its owner's name on it
    // (apps/team/billing.py), and the first thing its owner is asked is the name they want.
    make_name_prompt: function () {
        return $.make('div', { className: 'NB-preference-group NB-team-name-prompt' }, [
            $.make('div', { className: 'NB-preference-group-title' }, gettext('Name your team')),
            $.make('div', { className: 'NB-preference-group-rows' }, [
                this.make_row('NB-team-name', gettext('Team name'),
                    gettext('Your team is named after you until you pick a name. Teammates and everyone you invite see it.'), [
                        $.make('div', { className: 'NB-team-inline' }, [
                            this.make_name_input(),
                            this.make_button('NB-team-save-name', this.busy.name ? gettext('Saving...') : gettext('Save name'), {
                                color: 'green', disabled: this.busy.name
                            })
                        ]),
                        this.make_error('name')
                    ])
            ])
        ]);
    },

    make_team_group: function (sections) {
        var team = this.team;
        var open_seats = Math.max(0, team.seat_limit - team.seats_used);
        var rows = [];

        if (!(sections.rename && team.name_needs_confirming)) {
            rows.push(this.make_row('NB-team-name', gettext('Name'), sections.rename ? gettext('Press Enter to save') : null, sections.rename ? _.compact([
                this.make_name_input(),
                this.make_error('name'),
                this.sso_member_line()
            ]) : this.make_value(this.make_text('NB-team-name-text', team.name), this.sso_member_line())));
        }
        // reader_team.js: everyone sees the team's maximum size and how many places are used, and can change it in
        // Billing (make_seat_limit_group).
        rows.push(this.make_row('NB-team-seats', gettext('Team size'),
            open_seats ? interpolate(ngettext('%(count)s place is open', '%(count)s places are open', open_seats), { count: open_seats }, true) :
                gettext('Every place is taken'), _.compact([
                $.make('div', { className: 'NB-team-seats-count' },
                    interpolate(ngettext('%(used)s of a maximum of %(count)s person', '%(used)s of a maximum of %(count)s people', team.seat_limit), {
                        used: team.seats_used, count: team.seat_limit
                    }, true)),
                this.make_seats_meter(team.seats_used, team.seat_limit),
                team.can_change_seat_limit && $.make('div', { className: 'NB-team-link-actions' }, [
                    this.make_link_button('NB-team-change-size', gettext('Change the maximum size'))
                ])
            ])));
        return this.make_group(gettext('Team'), rows);
    },

    // reader_team.js: per-person Reading together preferences in Members (W5, Q12 presence opt-out and Q13
    // "While you were out" absence threshold, defaulting to 8 hours).
    make_reading_presence_group: function () {
        var team = this.team;
        if (!team || team.status !== 'active') return null;
        var assets = this.model || NEWSBLUR.assets || {};
        var hidden = typeof team.presence_hidden === 'boolean' ? team.presence_hidden : !!assets.team_presence_hidden;
        var shown = !hidden;
        var viewer = NEWSBLUR.Globals.username || gettext('You');
        var self_member = _.find(team.members || [], function (m) { return m.user_id == NEWSBLUR.Globals.user_id; });
        var $preview = $.make('div', { className: 'NB-team-presence-preview' }, shown ? [
            (self_member && NEWSBLUR.Views && NEWSBLUR.Views.Folder) ? NEWSBLUR.Views.Folder.make_face(self_member, 'small') :
                $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
            $.make('span', interpolate(gettext('%(name)s is reading this folder now.'), { name: viewer }, true))
        ] : [
            $.make('span', { className: 'NB-team-icon NB-team-icon-eye-slash', 'aria-hidden': 'true' }),
            $.make('span', gettext('Teammates don\'t see where you are.'))
        ]);

        var presence_row = this.make_row(
            'NB-team-presence-own',
            gettext('Show teammates which folder I\'m reading'),
            gettext('Your name shows in the banner of the team folder you\'re reading, and as a dot on its row, for everyone who gets it. It goes 5 minutes after you stop. Never in a personal folder.'),
            [
                $.make('button', {
                    type: 'button',
                    role: 'switch',
                    'aria-checked': shown ? 'true' : 'false',
                    'aria-label': gettext('Show teammates which folder I\'m reading'),
                    className: 'NB-team-notify-switch NB-team-presence-switch' + (shown ? ' NB-active' : '') + (this.busy.presence ? ' NB-disabled' : '')
                }, [$.make('span', { className: 'NB-team-notify-switch-knob' })]),
                $preview,
                this.make_error('presence')
            ]
        );

        var away_hours = typeof team.away_hours === 'number' ? team.away_hours :
            (typeof assets.team_away_hours === 'number' ? assets.team_away_hours : 8);
        var away_choices = [
            [0, gettext('Off')],
            [4, gettext('4 hours')],
            [8, gettext('8 hours')],
            [12, gettext('12 hours')],
            [24, gettext('24 hours')],
            [48, gettext('48 hours')]
        ];
        var away_row = this.make_row(
            'NB-team-away-hours',
            gettext('While you were out'),
            gettext('Show a catch-up card on your dashboard when you return after being away at least this long.'),
            [
                $.make('div', { className: 'NB-team-chips', role: 'radiogroup', 'aria-label': gettext('While you were out') },
                    _.map(away_choices, function (choice) {
                        var active = away_hours === choice[0];
                        return $.make('button', {
                            type: 'button',
                            role: 'radio',
                            'aria-checked': active ? 'true' : 'false',
                            className: 'NB-team-chip NB-team-away-hours-chip' + (active ? ' NB-active' : ''),
                            'data-hours': String(choice[0])
                        }, choice[1]);
                    })),
                this.make_error('away_hours')
            ]
        );

        var $group = this.make_group(gettext('Where you\'re reading'), [presence_row, away_row]);
        $group.addClass('NB-team-presence-group');
        return $group;
    },

    toggle_presence_hidden: function () {
        if (this.busy.presence) return;
        var current_hidden = typeof this.team.presence_hidden === 'boolean' ?
            this.team.presence_hidden : !!NEWSBLUR.assets.team_presence_hidden;
        var next_hidden = !current_hidden;
        this.busy.presence = true;
        delete this.errors.presence;
        this.team.presence_hidden = next_hidden;
        this.render();
        NEWSBLUR.assets.save_team_presence_hidden(next_hidden, _.bind(function (res) {
            this.busy.presence = false;
            if (res && res.code > 0) {
                this.team.presence_hidden = !!res.presence_hidden;
                this.show_saved();
            } else {
                this.team.presence_hidden = current_hidden;
                this.errors.presence = (res && res.message) || gettext('That change could not be saved');
            }
            this.render();
        }, this), _.bind(function () {
            this.busy.presence = false;
            this.team.presence_hidden = current_hidden;
            this.errors.presence = gettext('That change could not be saved');
            this.render();
        }, this));
    },

    set_away_hours: function (hours) {
        if (this.busy.away_hours) return;
        var prev = typeof this.team.away_hours === 'number' ? this.team.away_hours : NEWSBLUR.assets.team_away_hours;
        this.busy.away_hours = true;
        delete this.errors.away_hours;
        this.team.away_hours = hours;
        this.render();
        NEWSBLUR.assets.save_team_away_hours(hours, _.bind(function (res) {
            this.busy.away_hours = false;
            if (res && res.code > 0) {
                this.team.away_hours = res.away_hours;
                this.show_saved();
            } else {
                this.team.away_hours = prev;
                this.errors.away_hours = (res && res.message) || gettext('That change could not be saved');
            }
            this.render();
        }, this), _.bind(function () {
            this.busy.away_hours = false;
            this.team.away_hours = prev;
            this.errors.away_hours = gettext('That change could not be saved');
            this.render();
        }, this));
    },

    make_seats_meter: function (used, limit) {
        if (limit > 20) {
            return $.make('div', { className: 'NB-team-seats-bar', 'aria-hidden': 'true' }, [
                $.make('div', { className: 'NB-team-seats-bar-fill', style: 'width: ' + Math.min(100, Math.round(used / limit * 100)) + '%' })
            ]);
        }
        return $.make('div', { className: 'NB-team-seats-meter', 'aria-hidden': 'true' }, _.map(_.range(limit), function (i) {
            return $.make('span', { className: 'NB-team-seat' + (i < used ? ' NB-taken' : '') });
        }));
    },

    make_teammates_group: function () {
        return this.make_group(gettext('Teammates'), _.map(this.team.members, this.make_member_row, this));
    },

    make_member_row: function (member) {
        var team = this.team;
        var controls = NEWSBLUR.ReaderTeam.seat_controls(team.role, NEWSBLUR.Globals.user_id, member);
        var role_names = { owner: gettext('Owner'), manager: gettext('Manager'), member: gettext('Member') };
        var hint = interpolate(gettext('Joined %(date)s'), {
            date: this.format_day(NEWSBLUR.ReaderTeam.parse_date(member.joined_date))
        }, true);
        var is_self = member.user_id == NEWSBLUR.Globals.user_id;
        var confirm_key = 'remove:' + member.user_id;
        var sched = NEWSBLUR.team_schedules;
        var time_off_list = (team && team.time_off) || (NEWSBLUR.assets && NEWSBLUR.assets.team_time_off) || [];
        var member_off = sched ? sched.time_off_for_user(time_off_list, member.user_id) : null;
        var off_badge = member_off && sched ? sched.time_off_badge_text(member_off, document.documentElement.lang || 'en') : null;
        var can_time_off = sched ? sched.can_manage_time_off(team, member.user_id, NEWSBLUR.Globals.user_id) : false;
        var editing_off = this.time_off_editor && this.time_off_editor.user_id === member.user_id;

        var options;
        if (this.confirming == confirm_key) {
            var confirmation = NEWSBLUR.ReaderTeam.remove_confirmation(team, member);
            options = this.make_confirm(this.make_confirmation_question(confirmation, ['username']),
                'NB-team-remove-confirm', confirmation.button, confirm_key, { 'data-user-id': member.user_id });
        } else {
            options = $.make('div', { className: 'NB-team-member-controls' }, _.compact([
                controls.change_role ? this.make_role_cards(member) :
                    $.make('div', { className: 'NB-team-role-text NB-team-role-' + member.role }, role_names[member.role]),
                can_time_off && this.make_button('NB-team-time-off-open', member_off ? gettext('Edit Time off') : gettext('Time off'), {
                    disabled: this.busy['time_off:' + member.user_id]
                }).attr('data-user-id', member.user_id),
                can_time_off && member_off && this.make_link_button('NB-team-time-off-end', member_off.active ? gettext('End Time off') : gettext('Cancel Time off'))
                    .attr({ 'data-user-id': member.user_id, 'data-time-off-id': member_off.id }),
                controls.remove && this.make_button('NB-team-remove', gettext('Remove'), { disabled: this.busy[confirm_key] }).attr('data-user-id', member.user_id)
            ]));
        }

        var $row = $.make('div', { className: 'NB-preference NB-team-member' + (controls.change_role ? ' NB-team-member-editable' : '') }, [
            $.make('div', { className: 'NB-preference-label NB-team-member-label' }, [
                this.make_avatar(member),
                $.make('div', { className: 'NB-team-member-names' }, _.compact([
                    $.make('div', { className: 'NB-preference-title NB-team-member-name' }, _.compact([
                        this.make_text('NB-team-username', member.username).attr('title', member.username),
                        is_self && $.make('span', { className: 'NB-team-you' }, gettext('You')),
                        off_badge && $.make('span', {
                            className: 'NB-team-time-off-pill' + (member_off.active ? ' NB-active' : '')
                        }, [this.make_glyph('clock'), off_badge])
                    ])),
                    $.make('div', { className: 'NB-preference-sublabel' }).text(hint)
                ]))
            ]),
            $.make('div', { className: 'NB-preference-options' }, _.compact(_.flatten([
                options,
                editing_off && this.make_time_off_editor(member, member_off),
                this.make_error('time_off:' + member.user_id),
                this.make_error('role:' + member.user_id),
                this.confirming != confirm_key && this.make_error(confirm_key)
            ])))
        ]);
        return $row;
    },

    // reader_team.js: inline Time off editor for a teammate in the Members tab (Step 18, W2, Q7/Q8/Q9).
    make_time_off_editor: function (member, existing) {
        var editor = this.time_off_editor;
        if (!editor) return null;
        var busy = !!this.busy['time_off:' + member.user_id];
        var folders = (this.folders.listing && this.folders.listing.folders) || [];
        var members = (this.team && this.team.members) || [];
        var relevant = _.filter(folders, function (f) {
            if (!f.id) return false;
            var assigned = _.contains(f.assignees || [], member.user_id);
            var in_sched = f.schedule && (
                _.any(f.schedule.shifts || [], function (s) { return s.user_id === member.user_id; }) ||
                _.contains(f.schedule.turn_order || [], member.user_id)
            );
            return assigned || in_sched;
        });

        var cover_rows = _.map(relevant, function (f) {
            var eligible = _.filter(members, function (m) {
                return m.user_id !== member.user_id && NEWSBLUR.ReaderTeam.sees(f.effective_audience, m.user_id);
            });
            var current_cover = editor.covers[String(f.id)] || '';
            return $.make('div', { className: 'NB-team-time-off-cover-row' }, [
                $.make('span', { className: 'NB-team-time-off-cover-folder', dir: 'auto' }, f.title),
                $.make('select', {
                    className: 'NB-team-time-off-cover-select',
                    'data-folder-id': String(f.id),
                    disabled: busy
                }, [$.make('option', { value: '', selected: !current_cover }, gettext('No cover'))].concat(
                    _.map(eligible, function (m) {
                        return $.make('option', {
                            value: String(m.user_id),
                            selected: String(current_cover) === String(m.user_id)
                        }, m.username);
                    })
                ))
            ]);
        });

        return $.make('div', { className: 'NB-team-time-off-panel NB-team-appear' }, _.compact([
            $.make('div', { className: 'NB-team-time-off-title' },
                member.user_id === NEWSBLUR.Globals.user_id ?
                    gettext('Your Time off') :
                    interpolate(gettext('Time off for %(name)s'), { name: member.username }, true)),
            $.make('div', { className: 'NB-team-time-off-hint' },
                gettext('While on Time off, all team notifications and team notices pause. Personal notifications stay on.')),
            $.make('div', { className: 'NB-team-time-off-dates' }, [
                $.make('label', { className: 'NB-team-time-off-date-field' }, [
                    $.make('span', gettext('Starts')),
                    $.make('input', {
                        type: 'date',
                        className: 'NB-team-input NB-team-time-off-starts',
                        value: editor.starts || '',
                        disabled: busy
                    })
                ]),
                $.make('label', { className: 'NB-team-time-off-date-field' }, [
                    $.make('span', gettext('Ends (leave blank until back)')),
                    $.make('input', {
                        type: 'date',
                        className: 'NB-team-input NB-team-time-off-ends',
                        value: editor.ends || '',
                        disabled: busy
                    })
                ])
            ]),
            this.folders.loading && !folders.length ?
                $.make('div', { className: 'NB-team-muted' }, gettext('Loading folders for cover choices...')) :
                (cover_rows.length ? $.make('div', { className: 'NB-team-time-off-covers' }, [
                    $.make('div', { className: 'NB-team-field-label' }, gettext('Who covers each folder?'))
                ].concat(cover_rows)) : null),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-time-off-save', busy ? gettext('Saving...') : gettext('Save Time off'), { color: 'green', disabled: busy }),
                this.make_button('NB-team-time-off-cancel', gettext('Cancel'), { disabled: busy })
            ])
        ]));
    },

    open_time_off_editor: function (user_id) {
        var sched = NEWSBLUR.team_schedules;
        var list = (this.team && this.team.time_off) || (NEWSBLUR.assets && NEWSBLUR.assets.team_time_off) || [];
        var existing = sched ? sched.time_off_for_user(list, user_id) : null;
        if (this.time_off_editor && this.time_off_editor.user_id === user_id) {
            this.time_off_editor = null;
            this.render();
            return;
        }
        this.time_off_editor = {
            user_id: user_id,
            time_off_id: existing ? existing.id : null,
            starts: existing ? existing.starts : (sched ? sched.today_iso_local() : ''),
            ends: existing && existing.ends ? existing.ends : '',
            covers: existing && existing.covers ? _.clone(existing.covers) : {}
        };
        delete this.errors['time_off:' + user_id];
        if (!this.folders.listing && !this.folders.loading) {
            this.load_folders();
        }
        this.render();
    },

    save_member_time_off: function () {
        var editor = this.time_off_editor;
        if (!editor || !this.team) return;
        var key = 'time_off:' + editor.user_id;
        if (this.busy[key]) return;
        var starts = $.trim($('.NB-team-time-off-starts', this.$modal).val() || editor.starts);
        var ends = $.trim($('.NB-team-time-off-ends', this.$modal).val() || '');
        var covers = {};
        $('.NB-team-time-off-cover-select', this.$modal).each(function () {
            var fid = $(this).attr('data-folder-id');
            var val = $(this).val();
            if (fid) covers[fid] = val ? parseInt(val, 10) : null;
        });
        editor.starts = starts;
        editor.ends = ends;
        editor.covers = covers;
        var params = {
            team_id: this.team.id,
            user_id: editor.user_id,
            starts: starts,
            ends: ends,
            covers: JSON.stringify(covers)
        };
        if (editor.time_off_id) params.time_off_id = editor.time_off_id;
        this.busy[key] = true;
        delete this.errors[key];
        this.render();
        this.model.save_team_time_off(params, _.bind(function (res) {
            this.busy[key] = false;
            if (res && res.code > 0) {
                this.time_off_editor = null;
                this.show_saved();
                this.refresh_after_schedule_change();
            } else {
                this.errors[key] = (res && res.message) || gettext('That Time off could not be saved.');
                this.render();
            }
        }, this), _.bind(function (res) {
            this.busy[key] = false;
            this.errors[key] = this.failure_message(res);
            this.render();
        }, this));
    },

    end_member_time_off: function (user_id, time_off_id) {
        if (!this.team) return;
        var key = 'time_off:' + user_id;
        if (this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.render();
        var params = { team_id: this.team.id, user_id: user_id };
        if (time_off_id) params.time_off_id = time_off_id;
        this.model.end_team_time_off(params, _.bind(function (res) {
            this.busy[key] = false;
            if (res && res.code > 0) {
                if (this.time_off_editor && this.time_off_editor.user_id === user_id) this.time_off_editor = null;
                this.show_saved();
                this.refresh_after_schedule_change();
            } else {
                this.errors[key] = (res && res.message) || gettext('Could not end Time off.');
                this.render();
            }
        }, this), _.bind(function (res) {
            this.busy[key] = false;
            this.errors[key] = this.failure_message(res);
            this.render();
        }, this));
    },

    refresh_after_schedule_change: function () {
        this.load_team();
        if (this.folders.listing) this.load_folders();
        if (this.coverage.data) this.load_coverage();
        if (NEWSBLUR.reader && NEWSBLUR.reader.reload_feeds) NEWSBLUR.reader.reload_feeds();
    },

    // reader_team.js: the owner sets each teammate's role with two cards, as a choice is made in Preferences.
    make_role_cards: function (member) {
        var role = this.pending_roles[member.user_id] || member.role;
        var $cards = this.make_field_cards([
            { data: { 'data-role': 'member', 'data-user-id': member.user_id }, caption: gettext('Member'), art: 'role-member', tip: gettext('Reads with the team') },
            { data: { 'data-role': 'manager', 'data-user-id': member.user_id }, caption: gettext('Manager'), art: 'role-manager', tip: gettext('Invites and removes members and sees the whole activity log') }
        ], 'NB-team-role-cards' + (this.busy['role:' + member.user_id] ? ' NB-busy' : ''));
        this.mark_cards($cards, 'data-role', role);
        return $cards;
    },

    mark_cards: function ($cards, attribute, value) {
        $('.NB-pref-card', $cards).each(function () {
            var active = $(this).attr(attribute) == value;
            $(this).toggleClass('NB-active', active).attr('aria-checked', active ? 'true' : 'false');
        });
    },

    // reader_team.js: what would be a browser confirm is asked in place, under the control that asked it.
    make_confirm: function (question, button_class, button_label, key, button_data) {
        return $.make('div', { className: 'NB-team-confirm', role: 'group' }, _.compact([
            $.make('div', { className: 'NB-team-confirm-question' }, question),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button(button_class, this.busy[key] ? gettext('Working...') : button_label, { color: 'red', disabled: this.busy[key] }).attr(button_data || {}),
                this.make_button('NB-team-confirm-cancel', gettext('Cancel'), { disabled: this.busy[key] })
            ]),
            this.make_error(key)
        ]));
    },

    // reader_team.js: a confirmation's question (NEWSBLUR.ReaderTeam.leave_confirmation, remove_confirmation) for
    // make_confirm, with each of the server's further sentences under it as a block of its own (reader.css
    // .NB-team-confirm-detail), laid out as text. With none, the question alone.
    make_confirmation_question: function (confirmation, bold) {
        var question = this.make_sentence(confirmation.question, confirmation.values, bold);
        if (!confirmation.sentences.length) return question;
        return [$.make('div', question)].concat(_.map(confirmation.sentences, function (sentence) {
            return this.make_text('NB-team-confirm-detail', sentence);
        }, this));
    },

    make_invite_group: function () {
        var team = this.team;
        var sections = NEWSBLUR.ReaderTeam.team_sections(team);
        var full = team.seats_used >= team.seat_limit;
        var invite_controls = _.compact([
            $.make('textarea', {
                className: 'NB-team-input NB-team-invite-emails',
                rows: 3,
                dir: 'auto',
                'data-draft': 'invite_emails',
                placeholder: gettext('name@example.com'),
                'aria-label': gettext('Email addresses')
            }),
            sections.invite_managers && $.make('div', { className: 'NB-team-invite-as' }, [
                $.make('div', { className: 'NB-team-field-label' }, gettext('They join as')),
                this.make_invite_role_cards()
            ]),
            full && $.make('div', { className: 'NB-team-text NB-team-muted' }, team.can_change_seat_limit ?
                gettext('The team is at its maximum size, so nobody can join until a place opens or you raise it.') :
                gettext('The team is at its maximum size, so nobody can join until a place opens or the owner raises it.')),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-send-invites', this.busy.invite ? gettext('Sending...') : gettext('Send invites'), { color: 'green', disabled: this.busy.invite })
            ]),
            this.make_error('invite')
        ]);
        var rows = [
            this.make_row('NB-team-invite', gettext('Invite by email'), sections.invite_managers ?
                gettext('Put commas or new lines between addresses. Invites last 14 days.') :
                gettext('Put commas or new lines between addresses. Everyone you invite joins as a member, and invites last 14 days.'),
                invite_controls)
        ];
        if (team.invites && team.invites.length) {
            rows.push(this.make_row('NB-team-pending', gettext('Waiting to join'),
                interpolate(ngettext('%(count)s invite', '%(count)s invites', team.invites.length), { count: team.invites.length }, true),
                $.make('div', { className: 'NB-team-invites' }, _.map(team.invites, this.make_invite, this))));
        }
        rows.push(this.make_join_link_row());
        return this.make_group(gettext('Invite'), rows);
    },

    make_invite_role_cards: function () {
        var $cards = this.make_field_cards([
            { data: { 'data-invite-role': 'member' }, caption: gettext('Member'), art: 'role-member', tip: gettext('Reads with the team') },
            { data: { 'data-invite-role': 'manager' }, caption: gettext('Manager'), art: 'role-manager', tip: gettext('Invites and removes members and sees the whole activity log') }
        ], 'NB-team-role-cards NB-team-invite-role');
        this.mark_cards($cards, 'data-invite-role', this.invite_role);
        return $cards;
    },

    make_invite: function (invite) {
        var key = 'revoke:' + invite.id;
        var values = {
            username: invite.invited_by || gettext('someone'),
            date: this.format_day(NEWSBLUR.ReaderTeam.parse_date(invite.expire_date))
        };
        var meta = invite.role == 'manager' ?
            gettext('Manager, invited by %(username)s, until %(date)s') :
            gettext('Member, invited by %(username)s, until %(date)s');
        return $.make('div', { className: 'NB-team-invite-item' }, _.compact([
            $.make('div', { className: 'NB-team-invite-text' }, [
                this.make_text('NB-team-invite-email', invite.email).attr('title', invite.email),
                $.make('div', { className: 'NB-team-invite-meta' }).text(interpolate(meta, values, true))
            ]),
            this.make_link_button('NB-team-revoke-invite', this.busy[key] ? gettext('Cancelling...') : gettext('Cancel invite')).attr({ 'data-invite-id': invite.id, disabled: !!this.busy[key] }),
            this.make_error(key)
        ]));
    },

    make_join_link_row: function () {
        var link = this.team.join_link;
        var controls;
        if (link) {
            controls = [
                $.make('div', { className: 'NB-team-inline' }, [
                    $.make('input', { type: 'text', className: 'NB-team-input NB-team-join-url', readonly: 'readonly', dir: 'ltr', value: link.url, 'aria-label': gettext('Join link') }),
                    this.make_button('NB-team-copy-link', gettext('Copy'))
                ]),
                $.make('div', { className: 'NB-team-link-actions' }, [
                    this.make_link_button('NB-team-new-link', gettext('Make a new link'), gettext('The link above stops working')),
                    this.make_link_button('NB-team-link-off', gettext('Turn the link off'), gettext('Nobody can join with it until you make a new one'))
                ])
            ];
        } else {
            controls = [
                $.make('div', { className: 'NB-team-text NB-team-muted' }, gettext('The team has no join link right now.')),
                $.make('div', { className: 'NB-team-buttons' }, [
                    this.make_button('NB-team-new-link', gettext('Make a join link'))
                ])
            ];
        }
        return this.make_row('NB-team-join-link', gettext('Join link'),
            gettext('Anyone with the link can join, until it\'s turned off.'),
            controls.concat([this.make_error('join_link')]));
    },

    hand_over_note: function () {
        var provider = this.team.billing && (this.team.billing.comped ? 'comp' : this.team.billing.provider);
        if (provider == 'comp') {
            return gettext('The team stays comped, so they have nothing to pay, and you stay on as a member.');
        }
        if (provider == 'stripe') {
            return gettext('They pay for the team from the day they take it over, and you stay on as a member. The unused part of this month\'s base is refunded to you, and the teammates who read a story before then are charged to you.');
        }
        return gettext('They pay for the team\'s plan from then on, and you stay on as a member.');
    },

    make_hand_over_group: function () {
        var team = this.team;
        var transfer = team.transfer;
        var teammates = _.reject(team.members, function (member) { return member.role == 'owner'; });
        var row;
        if (transfer && !transfer.is_pending_owner) {
            row = this.make_row('NB-team-hand-over',
                this.make_sentence(gettext('Waiting for %(username)s'), { username: transfer.pending_owner }, ['username']),
                interpolate(gettext('They have until %(date)s to take over the team.'), {
                    date: this.format_day(NEWSBLUR.ReaderTeam.parse_date(transfer.expire_date))
                }, true), [
                    this.make_button('NB-team-cancel-transfer', this.busy.hand_over ? gettext('Cancelling...') : gettext('Cancel the request'), { disabled: this.busy.hand_over }),
                    this.make_error('hand_over')
                ]);
        } else if (!teammates.length) {
            row = this.make_row('NB-team-hand-over', gettext('New owner'), this.hand_over_note(),
                $.make('div', { className: 'NB-team-text NB-team-muted' }, gettext('Invite a teammate first, then you can hand the team over to them.')));
        } else {
            var hand_over_to = this.hand_over_to;
            var selected = _.find(teammates, function (member) { return member.user_id == hand_over_to; }) ? hand_over_to : teammates[0].user_id;
            this.hand_over_to = selected;
            row = this.make_row('NB-team-hand-over', gettext('New owner'), this.hand_over_note(), [
                $.make('div', { className: 'NB-team-inline' }, [
                    $.make('select', { className: 'NB-team-hand-over-to', 'aria-label': gettext('New owner') }, _.map(teammates, function (member) {
                        return $.make('option', { value: member.user_id, selected: member.user_id == selected }).text(member.username);
                    })),
                    this.make_button('NB-team-request-transfer', this.busy.hand_over ? gettext('Asking...') : gettext('Ask them to take over'), { disabled: this.busy.hand_over })
                ]),
                this.make_error('hand_over')
            ]);
        }
        return this.make_group(gettext('Hand over the team'), [row]);
    },

    make_leave_group: function () {
        var confirmation = NEWSBLUR.ReaderTeam.leave_confirmation(this.team);
        var controls = this.confirming == 'leave' ?
            this.make_confirm(this.make_confirmation_question(confirmation, ['team']), 'NB-team-leave-confirm', confirmation.button, 'leave') :
            [this.make_button('NB-team-leave', gettext('Leave the team')), this.make_error('leave')];
        // reader_team.js: the hint is laid out as text, since the server's sentence for it names the team.
        return this.make_group(gettext('Leave'), [
            this.make_row('NB-team-leave-row', gettext('Leave the team'), [document.createTextNode(confirmation.hint)], controls)
        ]);
    },

    // ================
    // = Folders tab  =
    // ================

    // reader_team.js: the team's folders as a list, or one folder's settings under a breadcrumb back to it. A
    // folder's settings open here, inside the dialog, never in a dialog of their own, so the way back is always one
    // step (step_back).
    make_folders_tab: function () {
        var folders = this.folders;
        if (!folders.listing) {
            if (folders.error) {
                return [this.make_notice('error', [
                    $.make('div', { className: 'NB-team-notice-text' }).text(folders.error),
                    $.make('div', { className: 'NB-team-notice-buttons' }, [
                        this.make_button('NB-team-folders-retry', gettext('Try again'))
                    ])
                ])];
            }
            return [$.make('div', { className: 'NB-team-folders-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ])];
        }
        var folder = this.folder_view && this.listed_folder(this.folder_view.folder_id);
        if (folder) return this.make_folder_settings(folder);
        return this.make_folder_list();
    },

    listed_folder: function (folder_id) {
        return NEWSBLUR.ReaderTeam.listed_folder(this.folders.listing, folder_id);
    },

    // reader_team.js: a folder's name in data- attributes and control keys. The top level folder of a team with
    // no folders yet has no id.
    folder_key: function (folder) {
        return folder.id === null ? 'root' : String(folder.id);
    },

    // reader_team.js: the team endpoints take a folder's id, and take no id as the top level folder
    // (apps/team/views.py _folder_id), as the feed list's menus send it (reader.js team_folder_param).
    folder_params: function (folder, name) {
        var params = {};
        if (folder && folder.parent_id !== null) params[name] = folder.id;
        return params;
    },

    // reader_team.js: what a control shows: the value its change is sending, while one is out, or the saved one.
    shown: function (key, saved) {
        return _.has(this.pending, key) ? this.pending[key] : saved;
    },

    listing_member: function (user_id) {
        return _.find(this.folders.listing.members, function (member) { return member.user_id === user_id; }) || null;
    },

    member_names: function (user_ids) {
        return _.compact(_.map(user_ids, function (user_id) {
            var member = this.listing_member(user_id);
            return member && member.username;
        }, this));
    },

    // reader_team.js: names joined the way the reader's language joins them ("maya, devon and priya").
    list_names: function (names) {
        try {
            return new Intl.ListFormat(document.documentElement.lang || 'en', { style: 'long', type: 'conjunction' }).format(names);
        } catch (e) {
            return names.join(', ');
        }
    },

    manager_names: function () {
        return _.pluck(_.filter(this.folders.listing.members, function (member) {
            return member.role == 'owner' || member.role == 'manager';
        }), 'username');
    },

    make_glyph: function (name) {
        return $.make('span', { className: 'NB-team-icon NB-team-icon-' + name, 'aria-hidden': 'true' });
    },

    // reader_team.js: a teammate's face, the Members tab's avatar (make_avatar) at the size of a line of text.
    make_face: function (member, small) {
        var class_name = 'NB-team-face' + (small ? ' NB-team-face-small' : '');
        if (member.photo_url) {
            return $.make('img', { className: class_name + ' NB-team-face-photo', src: member.photo_url, alt: '' });
        }
        var hue = _.reduce((member.username || '').split(''), function (sum, letter) {
            return (sum * 31 + letter.charCodeAt(0)) % 360;
        }, 0);
        return $.make('span', { className: class_name, style: '--nb-avatar-hue: ' + hue, 'aria-hidden': 'true' })
            .text((member.username || '?').charAt(0).toUpperCase());
    },

    make_faces: function (user_ids, max, small) {
        var members = _.compact(_.map(user_ids, this.listing_member, this));
        var shown = members.slice(0, max);
        return $.make('span', { className: 'NB-team-faces' }, _.compact(_.map(shown, function (member) {
            return this.make_face(member, small);
        }, this).concat([
            members.length > max && $.make('span', { className: 'NB-team-faces-more' }, '+' + (members.length - max))
        ])));
    },

    // reader_team.js: a folder's icon, the team's own when it has one (the payload apps/reader/views.py
    // save_folder_icon takes, drawn as the feed list draws folder icons, jquery.newsblur.js make_folder_icon), the
    // team glyph on the top level folder, or the plain folder glyph.
    make_folder_icon: function (folder, icon) {
        var $holder = $.make('span', { className: 'NB-team-folder-name-icon' });
        if (icon && icon.icon_type == 'preset' && (!icon.icon_color || icon.icon_color == '#000000')) {
            // reader_team.js: a preset with no color of its own takes the color around it, so it reads in
            // every theme.
            var url = $.make_folder_icon(icon);
            return $holder.append($.make('span', {
                className: 'NB-team-folder-custom-icon NB-team-folder-icon-colored NB-team-folder-icon-plain'
            }).css({ '-webkit-mask-image': 'url(' + url + ')', 'mask-image': 'url(' + url + ')' }));
        }
        if (icon && icon.icon_type && icon.icon_type != 'none') {
            var $icon = $.make_icon_element({
                icon_url: $.make_folder_icon(icon),
                icon_color: icon.icon_color,
                image_class: 'NB-team-folder-custom-icon',
                emoji_class: 'NB-team-folder-custom-icon NB-team-folder-emoji',
                colored_class: 'NB-team-folder-custom-icon NB-team-folder-icon-colored'
            });
            if ($icon) return $holder.append($icon);
        }
        return $holder.append(this.make_glyph(folder.parent_id === null ? 'team' : 'folder'));
    },

    // reader_team.js: how often a site posts, from the stories a month the listing gives, in a week where it posts
    // at least weekly.
    site_frequency: function (site) {
        var per_month = site.stories_per_month || 0;
        if (!per_month) return null;
        var per_week = Math.round(per_month * 12 / 52);
        if (per_week >= 1) return interpolate(ngettext('%(count)s a week', '%(count)s a week', per_week), { count: per_week }, true);
        return interpolate(ngettext('%(count)s a month', '%(count)s a month', per_month), { count: per_month }, true);
    },

    make_folders_inactive_notice: function () {
        if (this.team.status == 'active' || !this.folders.listing.can_edit) return null;
        return this.make_notice('warning', [$.make('div', { className: 'NB-team-notice-text' },
            gettext('This team\'s plan has ended, so its folders can\'t be changed until the team is paid for again.'))]);
    },

    // reader_team.js: said once on the list when the folder whose settings were open is gone: a manager deleted it,
    // or, for a member, it no longer goes to them.
    make_folders_gone_notice: function () {
        var notice = this.folder_notice;
        if (!notice) return null;
        var text = notice.can_edit ?
            (notice.title ? gettext('%(folder)s was deleted.') : gettext('That folder was deleted.')) :
            (notice.title ? gettext('%(folder)s is no longer one of your team folders.') : gettext('That folder is no longer one of your team folders.'));
        return this.make_notice('accent NB-team-folders-gone', [
            $.make('div', { className: 'NB-team-notice-text' }, this.make_sentence(text, { folder: notice.title || '' }, ['folder']))
        ]);
    },

    // =================
    // = Folders: list =
    // =================

    make_folder_list: function () {
        var listing = this.folders.listing;
        var controls = NEWSBLUR.ReaderTeam.folder_controls(listing, null, this.team.status);
        var root = listing.folders[0];
        var empty = listing.folders.length == 1 && !root.sites.length;
        var managers = this.list_names(this.manager_names());
        var intro = controls.editable ?
            interpolate(gettext('Everyone a folder is shared with sees it under %(team)s, above their own folders. Its sites act as one account for the team. To bring in a folder you already follow, use Move to team on it in your feed list.'), { team: this.team.name }, true) :
            interpolate(ngettext('%(managers)s looks after the team\'s folders. You can collapse them, change how you view them and train on top of them, and your own folders stay private.',
                '%(managers)s look after the team\'s folders. You can collapse them, change how you view them and train on top of them, and your own folders stay private.',
                this.manager_names().length), { managers: managers }, true);

        var rows;
        if (empty) {
            rows = [this.make_folders_empty(controls)];
        } else {
            rows = [
                $.make('div', { className: 'NB-team-list-intro' }, _.compact([
                    $.make('div', { className: 'NB-team-list-intro-text', dir: 'auto' }).text(intro),
                    controls.editable && !this.new_folder_open && this.make_new_folder_button()
                ])),
                this.new_folder_open && this.make_new_folder_form(),
                $.make('div', { className: 'NB-team-folders-head', 'aria-hidden': 'true' }, [
                    $.make('div', gettext('Folder')),
                    $.make('div', gettext('Who gets it')),
                    $.make('div', gettext('Assigned')),
                    $.make('div', gettext('Notifications')),
                    $.make('div', { className: 'NB-team-folders-head-sites' }, gettext('Sites')),
                    $.make('div')
                ])
            ].concat(_.map(listing.folders, this.make_folder_row, this));
        }
        return [
            this.make_folders_gone_notice(),
            this.make_folders_inactive_notice(),
            this.make_members_edit_group(),
            $.make('div', { className: 'NB-preference-group NB-team-folders-group' }, [
                $.make('div', { className: 'NB-preference-group-title' }, gettext('Team folders')),
                $.make('div', { className: 'NB-preference-group-rows NB-team-folders' }, _.compact(rows))
            ])
        ];
    },

    // reader_team.js: who edits the team's folders, at the top of the Folders tab, since it decides what everyone can
    // do there. The owner and managers choose with two cards, as a teammate's role is chosen on the Members tab, and
    // a member reads the choice. Both say what members can do.
    make_members_edit_group: function () {
        var setting = NEWSBLUR.ReaderTeam.members_edit_setting(this.team, this.pending_members_edit);
        if (!setting) return null;
        var key = 'members_edit_folders';
        var hint = null;
        var controls;
        if (setting.can_change) {
            hint = setting.allowed ?
                gettext('Members make, rename, move and delete folders, add, move and remove their sites, choose who gets a folder and assign teammates, as managers do.') :
                gettext('Only the owner and managers change folders. Members read them, and can still collapse them, change how they view them and train on top of them.');
            var $cards = this.make_field_cards([
                { data: { 'data-members-edit': 'true' }, caption: gettext('Everyone on the team'), art: 'team-folders-everyone', tip: gettext('Members edit folders as managers do') },
                { data: { 'data-members-edit': 'false' }, caption: gettext('The owner and managers'), art: 'team-folders-managers', tip: gettext('Members read the team\'s folders') }
            ], 'NB-team-members-edit-cards' + (this.busy[key] ? ' NB-busy' : ''));
            this.mark_cards($cards, 'data-members-edit', setting.allowed ? 'true' : 'false');
            controls = [$cards, this.make_error(key)];
        } else {
            controls = setting.allowed ?
                this.make_value(gettext('Everyone on the team'),
                    gettext('You make, rename, move and delete folders, add, move and remove their sites, choose who gets a folder and assign teammates, as managers do. The owner and managers choose this.')) :
                this.make_value(gettext('The owner and managers'),
                    gettext('You read the team\'s folders. The owner and managers choose this.'));
        }
        return this.make_group(gettext('Editing folders'), [
            this.make_row('NB-team-members-edit', gettext('Who edits the team\'s folders'), hint, controls)
        ]);
    },

    make_new_folder_button: function () {
        return $.make('button', {
            type: 'button',
            className: 'NB-modal-submit-button NB-modal-submit-green NB-team-new-folder',
            'data-focus': 'new-folder'
        }, [this.make_glyph('plus'), gettext('New folder')]);
    },

    // reader_team.js: a new folder goes in the team's top level folder (apps/team/views.py create_folder), and its
    // settings open once it is made.
    make_new_folder_form: function () {
        var busy = this.busy.new_folder;
        return $.make('div', { className: 'NB-team-new-folder-form NB-team-appear' }, _.compact([
            $.make('div', { className: 'NB-team-inline' }, [
                $.make('input', {
                    type: 'text',
                    className: 'NB-team-input NB-team-new-folder-input',
                    maxlength: 255,
                    dir: 'auto',
                    'data-draft': 'new_folder',
                    'data-focus': 'new-folder-input',
                    placeholder: gettext('Folder name'),
                    'aria-label': gettext('New folder name'),
                    disabled: !!busy
                }),
                this.make_button('NB-team-new-folder-create', busy ? gettext('Making...') : gettext('Make folder'), { color: 'green', disabled: busy }),
                this.make_button('NB-team-new-folder-cancel', gettext('Cancel'), { disabled: busy })
            ]),
            this.make_error('new_folder')
        ]));
    },

    // reader_team.js: what the tab says before the team has any folders, and the two ways to make the first one.
    make_folders_empty: function (controls) {
        var managers = this.manager_names();
        return $.make('div', { className: 'NB-team-folders-empty' }, _.compact([
            $.make('div', { className: 'NB-team-folders-empty-icon' }, [this.make_glyph('folder')]),
            $.make('div', { className: 'NB-team-folders-empty-title' }, gettext('No team folders yet')),
            $.make('div', { className: 'NB-team-folders-empty-text' }, controls.editable ?
                this.make_sentence(gettext('A team folder shows up in the feed list of everyone it is shared with, under %(team)s and above their own folders. Its sites act as one account for the team: reads, saved stories, training and mutes are shared.'), { team: this.team.name }) :
                this.make_sentence(ngettext('Nobody has made a team folder yet. %(managers)s can make them, and they show up in your feed list above your own folders.',
                    'Nobody has made a team folder yet. %(managers)s can make them, and they show up in your feed list above your own folders.',
                    managers.length), { managers: this.list_names(managers) }, ['managers'])),
            controls.editable && (this.new_folder_open ? this.make_new_folder_form() :
                $.make('div', { className: 'NB-team-folders-empty-buttons' }, [this.make_new_folder_button()])),
            controls.editable && $.make('div', { className: 'NB-team-folders-empty-alt' },
                gettext('Or bring in a folder you already follow: open its menu in your feed list and choose Move to team.'))
        ]));
    },

    // reader_team.js: one folder a row, stepped in under the folder it is inside, with who gets it, who is assigned
    // and how many sites it has in columns that line up down the list. A row opens the folder's settings.
    make_folder_row: function (folder) {
        var is_root = folder.parent_id === null;
        var depth = is_root ? 0 : folder.path.length - 1;
        var title = folder.title;
        var audience = folder.effective_audience;
        var gets = audience == 'everyone' ?
            [$.make('span', { className: 'NB-team-folder-gets-text NB-team-folder-gets-everyone' }, gettext('Everyone'))] :
            [this.make_faces(audience, 3, true), $.make('span', { className: 'NB-team-folder-gets-text' },
                interpolate(ngettext('%(count)s teammate', '%(count)s teammates', audience.length), { count: audience.length }, true))];
        // reader_team.js: a folder nobody keeps up with is marked; the top level folder mostly holds other folders,
        // so it isn't.
        var assigned = folder.assignees.length ?
            [this.make_faces(folder.assignees, 3), this.make_text('NB-team-folder-gets-text', this.list_names(this.member_names(folder.assignees)))] :
            is_root ? [$.make('span', { className: 'NB-team-folder-gets-text NB-team-folder-gets-everyone' }, gettext('No one'))] :
            [$.make('span', { className: 'NB-team-folder-assigned-nobody' }, [
                $.make('span', { className: 'NB-team-face NB-team-face-empty', 'aria-hidden': 'true' }),
                gettext('No one')
            ])];
        var label = interpolate(gettext('%(folder)s settings'), { folder: title }, true);
        return $.make('div', {
            className: 'NB-team-folder-row' + (is_root ? ' NB-team-folder-root' : '') + (depth ? ' NB-team-folder-nested' : ''),
            role: 'button',
            tabindex: '0',
            style: '--nb-team-depth: ' + depth,
            'data-folder-key': this.folder_key(folder),
            'data-focus': 'folder-row:' + this.folder_key(folder),
            'aria-label': label
        }, [
            $.make('div', { className: 'NB-team-folder-name' }, [
                this.make_folder_icon(folder, folder.icon),
                $.make('div', { className: 'NB-team-folder-name-text' }, _.compact([
                    this.make_text('NB-team-folder-name-title', title).attr('title', title),
                    is_root && $.make('div', { className: 'NB-team-folder-name-sub' }, gettext('Top level folder'))
                ]))
            ]),
            $.make('div', { className: 'NB-team-folder-gets' }, gets),
            $.make('div', { className: 'NB-team-folder-assigned' }, assigned),
            this.make_folder_notify_cell(folder),
            $.make('div', { className: 'NB-team-folder-sites' },
                interpolate(ngettext('%(count)s site', '%(count)s sites', folder.sites.length), { count: folder.sites.length }, true)),
            $.make('div', { className: 'NB-team-folder-open', 'aria-hidden': 'true' }, [this.make_glyph('caret')])
        ]);
    },

    // reader_team.js: what a folder's team notifications send, in a few words: its own rule's, "Same as" the folder
    // whose rule covers it, or nothing. Pressing it opens the folder's settings at the Notifications group
    // (open_folder_row).
    make_folder_notify_cell: function (folder) {
        if (!this.notify.listing || folder.id === null) return $.make('div', { className: 'NB-team-folder-notify' });
        var rules = NEWSBLUR.team_notifications;
        var place = this.folder_place(folder);
        var rule = this.place_rule(place);
        var above = !rule && this.place_rule_above(place);
        var words = null;
        if (rule) {
            words = { off: gettext('Off'), every: gettext('Every new story'), focus: gettext('Only Focus stories') }[rule.trigger];
        } else if (above) {
            words = interpolate(gettext('Same as %(folder)s'), { folder: rules.place_name(above.place, this.notify_top_title()) }, true);
        }
        if (!words) return $.make('div', { className: 'NB-team-folder-notify' });
        return $.make('div', {
            className: 'NB-team-folder-notify' + (rule ? '' : ' NB-team-folder-notify-same') + (rule && rule.trigger == 'off' ? ' NB-team-folder-notify-off' : ''),
            'data-tip': rules.rule_sentences(rule || above, _.bind(this.notify_names, this)).join(' ')
        }, [
            this.make_glyph(rules.trigger_glyph(rule || above)),
            this.make_text('NB-team-folder-gets-text', words)
        ]);
    },

    // ======================
    // = Folders: settings  =
    // ======================

    make_folder_settings: function (folder) {
        var view = this.folder_view;
        var site = view && view.site_id && _.find(folder.sites, function (each) { return each.feed_id === view.site_id; });
        if (site && folder.id !== null) return this.make_site_rule_settings(folder, site);
        var controls = NEWSBLUR.ReaderTeam.folder_controls(this.folders.listing, folder, this.team.status);
        return [
            this.make_folder_crumbs(folder),
            $.make('div', { className: 'NB-team-drill-body' }, _.compact([
                !controls.editable && (this.make_folders_inactive_notice() || this.make_folder_managed_notice()),
                this.make_folder_identity_group(folder, controls),
                this.make_folder_audience_group(folder, controls),
                this.make_folder_read_mode_group(folder, controls),
                this.make_folder_reading_group(folder),
                this.make_folder_assignees_group(folder, controls),
                this.make_folder_schedule_group(folder, controls),
                folder.id !== null && this.make_folder_notify_group(this.folder_place(folder)),
                folder.id !== null && this.make_folder_publish_link_group(folder),
                this.make_folder_sites_group(folder, controls),
                controls.delete && this.make_folder_delete_group(folder)
            ]))
        ];
    },

    // reader_team.js: the breadcrumb over a folder's settings, in the reader's own go back style (reader.css
    // .NB-tryfeed-go-back). It stays at the top of the tab while the settings scroll under it. Its button goes back
    // to the list; a way back to another tab can follow the folder's name.
    make_folder_crumbs: function (folder) {
        var parent = folder.parent_id !== null && this.listed_folder(folder.parent_id);
        var where = folder.parent_id === null ?
            gettext('The team\'s top level folder') :
            interpolate(gettext('Team folder in %(parent)s'), { parent: parent ? parent.title : this.team.name }, true);
        return $.make('div', { className: 'NB-team-crumbs' }, [
            $.make('button', {
                type: 'button',
                className: 'NB-team-crumb-link NB-team-folders-back',
                'data-focus': 'folders-back',
                'aria-label': gettext('Back to all team folders')
            }, [this.make_glyph('back'), gettext('Folders')]),
            $.make('span', { className: 'NB-team-crumb-sep', 'aria-hidden': 'true' }, '›'),
            $.make('span', { className: 'NB-team-crumb-current' }, [
                this.make_folder_icon(folder, this.shown('folder_icon:' + this.folder_key(folder), folder.icon)),
                this.make_text('NB-team-crumb-title', folder.title).attr('title', folder.title)
            ]),
            $.make('span', { className: 'NB-team-crumb-sub' }).text(where),
            this.folder_view && this.folder_view.from == 'coverage' && this.make_link_button('NB-team-crumb-return NB-team-coverage-back',
                gettext('Back to Coverage')).attr('data-focus', 'coverage-back'),
            this.folder_view && this.folder_view.from == 'notifications' && this.make_link_button('NB-team-crumb-return NB-team-notify-back',
                gettext('Back to Notifications')).attr('data-focus', 'notify-back')
        ]);
    },

    // reader_team.js: one site's own team notifications, a level inside its folder's settings (design 7.1, "A single
    // site's rule"), under the breadcrumb "Folders › Courts › Courthouse Wire West". The folder's name goes back to
    // its settings, as Esc does (close_site_rule).
    make_site_rule_settings: function (folder, site) {
        return [
            $.make('div', { className: 'NB-team-crumbs NB-team-site-crumbs' }, _.compact([
                $.make('button', {
                    type: 'button',
                    className: 'NB-team-crumb-link NB-team-folders-back',
                    'data-focus': 'folders-back',
                    'aria-label': gettext('Back to all team folders')
                }, [this.make_glyph('back'), gettext('Folders')]),
                $.make('span', { className: 'NB-team-crumb-sep', 'aria-hidden': 'true' }, '›'),
                $.make('button', {
                    type: 'button',
                    className: 'NB-team-crumb-link NB-team-site-crumb-folder',
                    'data-focus': 'site-crumb-folder',
                    'aria-label': interpolate(gettext('Back to the settings of %(folder)s'), { folder: folder.title }, true)
                }, [this.make_folder_icon(folder, folder.icon), this.make_text('NB-team-crumb-title', folder.title)]),
                $.make('span', { className: 'NB-team-crumb-sep', 'aria-hidden': 'true' }, '›'),
                $.make('span', { className: 'NB-team-crumb-current' }, _.compact([
                    $.favicon_el(site.feed_id, {
                        image_class: 'NB-team-notify-crumb-favicon',
                        emoji_class: 'NB-team-notify-crumb-favicon NB-feed-emoji',
                        colored_class: 'NB-team-notify-crumb-favicon NB-feed-icon-colored'
                    }),
                    this.make_text('NB-team-crumb-title', site.feed_title).attr('title', site.feed_title)
                ])),
                this.folder_view && this.folder_view.from == 'notifications' && this.make_link_button('NB-team-crumb-return NB-team-notify-back',
                    gettext('Back to Notifications')).attr('data-focus', 'notify-back')
            ])),
            $.make('div', { className: 'NB-team-drill-body' }, [this.make_folder_notify_group(this.site_place(folder, site))])
        ];
    },

    // reader_team.js: a site in more than one team folder the viewer sees: its own rule replaces the rules of each
    // (contract section 8, the nearest rule wins).
    make_rule_site_note: function (place) {
        var folders = this.place_folders(place);
        if (folders.length < 2) return null;
        var titles = _.pluck(folders, 'title');
        var message = folders.length == 2 ?
            gettext('%(site)s is in %(folder)s and %(other)s. A rule here replaces both folders\' rules for it.') :
            gettext('%(site)s is in %(folders)s. A rule here replaces the rules of all those folders for it.');
        return $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet NB-team-notify-site-note' }, [
            this.make_glyph('team'),
            $.make('span', this.make_sentence(message, { site: place.title, folder: titles[0], other: titles[1], folders: this.list_names(titles) }, ['site']))
        ]);
    },

    open_site_rule: function (feed_id) {
        if (!this.folder_view) return;
        this.close_folder_panels();
        this.folder_view.site_id = feed_id;
        this.folder_view.site_scroll = $('.NB-tab.NB-active', this.$modal).scrollTop();
        this.scroll_to = 0;
        this.focus_after_render = 'site-crumb-folder';
        this.render();
        this.load_notifications();
    },

    // reader_team.js: back from a site's own notifications to its folder's settings, where they were left, the
    // keyboard on the site's bell.
    close_site_rule: function () {
        var view = this.folder_view;
        if (!view || !view.site_id) return;
        var feed_id = view.site_id;
        this.close_folder_panels();
        delete view.site_id;
        this.scroll_to = view.site_scroll || 0;
        this.focus_after_render = 'site-bell:' + feed_id;
        this.render();
    },

    // reader_team.js: a member sees a folder's settings as they are, with who looks after them, and nothing to
    // press that would be turned away.
    make_folder_managed_notice: function () {
        var managers = this.manager_names();
        return this.make_notice('accent NB-team-folder-managed', [
            $.make('div', { className: 'NB-team-notice-text' }, [
                $.make('b', gettext('Managed by your team.')),
                ' ',
                this.make_sentence(ngettext('%(managers)s looks after this folder and can change it. You can still collapse it, change how you view it and train on top of it.',
                    '%(managers)s look after this folder and can change it. You can still collapse it, change how you view it and train on top of it.',
                    managers.length), { managers: this.list_names(managers) }, ['managers']),
                ' ',
                // reader_team.js: anyone who gets a folder sets its team notifications (apps/team/notify_edits.py),
                // so the Notifications group below is theirs to change too.
                $.make('span', gettext('You can also set its notifications.'))
            ])
        ]);
    },

    make_folder_identity_group: function (folder, controls) {
        var key = this.folder_key(folder);
        var parent = folder.parent_id !== null && this.listed_folder(folder.parent_id);
        var rows = [];
        if (controls.root) {
            rows.push(this.make_row('NB-team-folder-root-row', gettext('Top level folder'), null,
                $.make('div', { className: 'NB-team-text' }, this.make_sentence(gettext('It takes the team\'s name, %(team)s, and holds every team folder, so it isn\'t renamed, moved, deleted or shared with only some teammates. It takes an icon, sites and people assigned to it like any team folder.'), { team: this.team.name }, ['team']))));
        } else if (controls.rename) {
            rows.push(this.make_row('NB-team-folder-name-row', gettext('Name'), gettext('Press Enter to save. It changes for everyone.'), [
                $.make('input', {
                    type: 'text',
                    className: 'NB-team-input NB-team-folder-title-input',
                    maxlength: 255,
                    dir: 'auto',
                    value: folder.title,
                    'data-saved': folder.title,
                    'data-draft': 'folder_title:' + key,
                    'data-focus': 'folder-title:' + key,
                    'aria-label': gettext('Folder name')
                }),
                this.make_error('folder_title:' + key)
            ]));
        } else {
            rows.push(this.make_row('NB-team-folder-name-row', gettext('Name'), null, this.make_value(
                this.make_text('NB-team-folder-name-value', folder.title),
                this.make_text('', interpolate(gettext('Inside %(parent)s'), { parent: parent ? parent.title : this.team.name }, true)))));
        }
        if (controls.icon) rows.push(this.make_folder_icon_row(folder));
        if (controls.move) rows.push(this.make_folder_parent_row(folder));
        return this.make_group(gettext('Folder'), rows);
    },

    // reader_team.js: the team's icon for the folder, picked with the icon picker the reader's own folder settings
    // use (common/icon_picker.js), opened in place. Everyone who gets the folder sees it in their feed list.
    make_folder_icon_row: function (folder) {
        var key = 'folder_icon:' + this.folder_key(folder);
        var icon = this.shown(key, folder.icon);
        var has_icon = !!(icon && icon.icon_type && icon.icon_type != 'none');
        var open = this.icon_panel == this.folder_key(folder);
        var busy = this.busy[key];
        return this.make_row('NB-team-folder-icon-row', gettext('Icon'), gettext('Everyone who gets the folder sees it in their feed list.'), _.compact([
            $.make('div', { className: 'NB-team-icon-current' }, _.compact([
                this.make_folder_icon(folder, icon),
                $.make('span', { className: 'NB-team-icon-current-text' }, has_icon ? gettext('Its own icon') :
                    folder.parent_id === null ? gettext('The team icon') : gettext('The plain folder icon')),
                !open && this.make_button('NB-team-icon-change', gettext('Change icon'), { disabled: busy }).attr('data-focus', 'icon-change'),
                has_icon && this.make_link_button('NB-team-icon-clear', gettext('Use the plain icon')).attr({ disabled: !!busy, 'data-focus': 'icon-clear' })
            ])),
            open && $.make('div', { className: 'NB-team-icon-panel NB-team-appear' + (busy ? ' NB-busy' : '') }, [
                $.make('div', { className: 'NB-team-icon-editor-slot' }),
                $.make('div', { className: 'NB-team-buttons' }, [
                    this.make_button('NB-team-icon-done', gettext('Done')).attr('data-focus', 'icon-done')
                ])
            ]),
            this.make_error(key)
        ]));
    },

    // reader_team.js: the folder a folder sits in. It can't go into itself or a folder inside it
    // (apps/team/folder_edits.py folder_into_itself), so those aren't offered.
    make_folder_parent_row: function (folder) {
        var key = 'folder_parent:' + folder.id;
        var listing = this.folders.listing;
        var inside = NEWSBLUR.ReaderTeam.folder_subtree(listing, folder.id);
        var parent_id = this.shown(key, folder.parent_id);
        var options = _.compact(_.map(listing.folders, function (other) {
            if (_.contains(inside, other.id)) return null;
            var depth = other.parent_id === null ? 0 : other.path.length;
            var indent = new Array(depth + 1).join('   ');
            return $.make('option', { value: other.id === null ? '' : other.id, selected: other.id === parent_id }).text(indent + other.title);
        }));
        return this.make_row('NB-team-folder-parent-row', gettext('Inside'), gettext('Where it sits among the team\'s folders.'), [
            $.make('select', {
                className: 'NB-team-folder-parent',
                'aria-label': gettext('Inside'),
                'data-focus': 'folder-parent:' + folder.id,
                disabled: !!this.busy[key]
            }, options),
            this.make_error(key)
        ]);
    },

    make_folder_audience_group: function (folder, controls) {
        var key = 'audience:' + this.folder_key(folder);
        var row;
        if (controls.root) {
            row = this.make_row('NB-team-folder-gets-row', gettext('Who gets it'), null, this.make_value(gettext('Everyone on the team'),
                gettext('The top level folder goes to the whole team, and to everyone who joins later.')));
        } else if (controls.audience) {
            var audience = this.shown(key, folder.audience);
            var $cards = this.make_field_cards([
                { data: { 'data-gets': 'everyone' }, caption: gettext('The whole team'), art: 'team-gets-everyone', tip: gettext('Everyone on the team, and everyone who joins later') },
                { data: { 'data-gets': 'chosen' }, caption: gettext('Chosen teammates'), art: 'team-gets-chosen', tip: gettext('Only the teammates picked here') }
            ], 'NB-team-gets-cards' + (this.busy[key] ? ' NB-busy' : ''));
            this.mark_cards($cards, 'data-gets', audience == 'everyone' ? 'everyone' : 'chosen');
            // reader_team.js: a folder inside one shared with chosen teammates goes to those of them it is given
            // to, never further (apps/team/folders.py TeamFolderTree.effective_audience).
            var parent = this.listed_folder(folder.parent_id);
            var narrowed = parent && parent.effective_audience != 'everyone';
            row = this.make_row('NB-team-folder-gets-row', gettext('Who gets it'),
                gettext('Teammates who get it see it in their feed list. Nobody else does. The owner sees every folder.'), _.compact([
                    $cards,
                    narrowed && $.make('div', { className: 'NB-team-text NB-team-folder-gets-note' }, this.make_sentence(
                        gettext('It is inside %(folder)s, so only teammates who get %(folder)s can get it.'), { folder: parent.title }, ['folder'])),
                    audience != 'everyone' && this.make_audience_chips(folder, audience),
                    this.confirming == key && this.make_audience_confirm(folder),
                    this.confirming != key && this.make_error(key)
                ]));
        } else {
            var effective = folder.effective_audience;
            row = this.make_row('NB-team-folder-gets-row', gettext('Who gets it'), null, effective == 'everyone' ?
                this.make_value(gettext('Everyone on the team')) :
                this.make_value($.make('span', { className: 'NB-team-people-value' }, [
                    this.make_faces(effective, 10, true),
                    this.make_text('', this.list_names(this.member_names(effective)))
                ])));
        }
        return this.make_group(gettext('Who gets it'), [row]);
    },

    // reader_team.js: a chip a teammate when a folder goes to chosen teammates. The owner always gets it, and
    // someone the folder it is inside leaves out can't get it either, so neither chip can be changed.
    make_audience_chips: function (folder, audience) {
        var parent_audience = folder.parent_id === null ? 'everyone' :
            NEWSBLUR.ReaderTeam.effective_audience(this.folders.listing, folder.parent_id);
        var parent = folder.parent_id !== null && this.listed_folder(folder.parent_id);
        var busy = this.busy['audience:' + this.folder_key(folder)];
        return $.make('div', { className: 'NB-pref-chips NB-team-person-chips NB-team-appear' }, _.map(this.folders.listing.members, function (member) {
            var owner = member.role == 'owner';
            var left_out = !owner && !NEWSBLUR.ReaderTeam.sees(parent_audience, member.user_id);
            var why = owner ? gettext('Owner') : left_out && interpolate(gettext('Not in %(folder)s'), { folder: parent ? parent.title : '' }, true);
            return this.make_person_chip('gets', folder, member, owner || (!left_out && _.contains(audience, member.user_id)), owner || left_out || busy, why);
        }, this));
    },

    make_person_chip: function (kind, folder, member, checked, disabled, why) {
        var id = 'NB-team-chip-' + kind + '-' + this.folder_key(folder) + '-' + member.user_id;
        return $.make('div', { className: 'NB-pref-chip NB-team-person-chip' + (why ? ' NB-team-chip-locked' : '') }, [
            $.make('input', {
                type: 'checkbox',
                id: id,
                className: 'NB-team-chip-' + kind,
                checked: !!checked,
                disabled: !!disabled,
                'data-user-id': member.user_id,
                'data-focus': 'chip:' + kind + ':' + member.user_id
            }),
            $.make('label', { 'for': id }, _.compact([
                this.make_face(member, true),
                this.make_text('NB-team-chip-name', member.username),
                why && this.make_text('NB-team-chip-why', why)
            ]))
        ]);
    },

    // reader_team.js: narrowing who gets a folder takes it from anyone it leaves out, and their assignments to it
    // or to a folder inside it end with it (apps/team/folder_edits.py set_folder_audience). That is said, and
    // agreed to, before the change is sent.
    make_audience_confirm: function (folder) {
        var change = this.audience_change;
        if (!change || change.folder_id !== folder.id) return null;
        var lost = change.lost;
        var question = null;
        // reader_team.js: a member who leaves themselves out loses the folder at once, and only the owner or a manager
        // can give it back (apps/team/folders.py FolderReach), which is said first. Their own assignments that end
        // with it are said there too, and the sentence after names only teammates'.
        var yours = null;
        if (change.leaves_you) {
            var others = _.reject(lost, function (each) { return each.user_id == NEWSBLUR.Globals.user_id; });
            yours = this.make_sentence(others.length < lost.length ?
                gettext('You won\'t get %(folder)s any more, and your assignment to it ends. Only the owner or a manager can give it back to you.') :
                gettext('You won\'t get %(folder)s any more, and only the owner or a manager can give it back to you.'),
            { folder: folder.title }, ['folder']);
            lost = others;
        }
        if (!lost.length) {
            question = null;
        } else if (lost.length == 1) {
            var lost_folder = this.listed_folder(lost[0].folder_id);
            var member = this.listing_member(lost[0].user_id);
            question = this.make_sentence(lost[0].folder_id === folder.id ?
                gettext('%(username)s is assigned to %(folder)s and wouldn\'t get it any more, so that assignment ends.') :
                gettext('%(username)s is assigned to %(folder)s, inside this folder, and wouldn\'t get it any more, so that assignment ends.'),
            { username: member ? member.username : '', folder: lost_folder ? lost_folder.title : '' }, ['username', 'folder']);
        } else {
            var usernames = this.member_names(_.uniq(_.pluck(lost, 'user_id')));
            question = this.make_sentence(ngettext('%(count)s assignment ends, because %(usernames)s wouldn\'t get a folder they are assigned to any more.',
                '%(count)s assignments end, because %(usernames)s wouldn\'t get folders they are assigned to any more.', lost.length),
            { count: lost.length, usernames: this.list_names(usernames) }, ['usernames']);
        }
        return this.make_confirm(_.compact([yours, yours && question && ' ', question]), 'NB-team-audience-confirm',
            gettext('Save anyway'), 'audience:' + this.folder_key(folder));
    },

    // reader_team.js: how a folder is read (apps/team/views.py folder_read_mode): shared, read receipts or personal,
    // as three cards for whoever the listing says may edit it, the way the dialog makes its other choices, and in words
    // for anyone else. Its sublabel says what the chosen mode means for the people who get it. A switch changes what
    // all of them read, so it is asked about in place first (make_read_mode_confirm). Under it, the sites that some of
    // them read in a more shared mode because another folder holds them too.
    make_folder_read_mode_group: function (folder, controls) {
        var rules = NEWSBLUR.ReaderTeam;
        var key = 'read_mode:' + this.folder_key(folder);
        var mode = this.shown(key, folder.read_mode || 'shared');
        // reader_team.js: the modes' names are short words other parts of the reader use in other senses (a shared
        // story, a personal folder), so they are translated as read modes.
        var names = { shared: pgettext('read mode', 'Shared'), receipts: pgettext('read mode', 'Read receipts'), personal: pgettext('read mode', 'Personal') };
        var options;
        if (controls.editable) {
            var $cards = this.make_field_cards([
                { data: { 'data-read-mode': 'shared' }, caption: names.shared, art: 'team-read-shared', tip: gettext('A story read by anyone is read for everyone') },
                { data: { 'data-read-mode': 'receipts' }, caption: names.receipts, art: 'team-read-receipts', tip: gettext('Everyone reads on their own and sees who has read each story') },
                { data: { 'data-read-mode': 'personal' }, caption: names.personal, art: 'team-read-personal', tip: gettext('Everyone reads on their own, and nobody sees what anyone reads') }
            ], 'NB-team-read-mode-cards' + (this.busy[key] ? ' NB-busy' : ''));
            this.mark_cards($cards, 'data-read-mode', mode);
            options = [
                $cards,
                this.confirming == key && this.make_read_mode_confirm(folder),
                this.confirming != key && this.make_error(key)
            ];
        } else {
            options = this.make_value(names[mode] || names.shared, rules.read_mode_meaning(mode));
        }
        var notes = _.map(rules.more_shared_sites(this.folders.listing, folder), function (note) {
            var message;
            if (note.mode == 'shared') {
                message = note.everyone ?
                    gettext('%(site)s is also in %(folder)s, so everyone who gets this folder reads it with shared read status.') :
                    ngettext('%(site)s is also in %(folder)s, so the %(count)s person who gets both reads it with shared read status.',
                        '%(site)s is also in %(folder)s, so the %(count)s teammates who get both read it with shared read status.', note.count);
            } else {
                message = note.everyone ?
                    gettext('%(site)s is also in %(folder)s, so everyone who gets this folder reads it with read receipts.') :
                    ngettext('%(site)s is also in %(folder)s, so the %(count)s person who gets both reads it with read receipts.',
                        '%(site)s is also in %(folder)s, so the %(count)s teammates who get both read it with read receipts.', note.count);
            }
            return $.make('div', { className: 'NB-team-text NB-team-read-mode-note' }, [
                this.make_glyph('team'),
                $.make('span', this.make_sentence(message, { site: note.feed_title, folder: note.folder_title, count: note.count }, ['site', 'folder']))
            ]);
        }, this);
        return this.make_group(gettext('Read status'), [
            this.make_row('NB-team-read-mode-row', gettext('Read status'), controls.editable ? rules.read_mode_meaning(mode) : null,
                _.compact([].concat(options, notes)))
        ]);
    },

    // reader_team.js: the question before a read mode switch, asked under the cards (read_mode_question).
    make_read_mode_confirm: function (folder) {
        var change = this.read_mode_change;
        if (!change || change.folder_id !== folder.id) return null;
        var question = NEWSBLUR.ReaderTeam.read_mode_question(folder.read_mode || 'shared', change.read_mode, folder.title,
            NEWSBLUR.ReaderTeam.folder_people(this.folders.listing, folder));
        return this.make_confirm(this.make_sentence(question.message, question.values, ['folder']), 'NB-team-read-mode-confirm',
            gettext('Switch'), 'read_mode:' + this.folder_key(folder));
    },

    // reader_team.js: what is one for the whole team on a site in a team folder (apps/team/site_settings.py,
    // apps/team/reads.py). Reads are the team's only in a shared folder; in read receipts and personal ones each
    // person keeps their own (make_folder_read_mode_group), and the rest stays the team's.
    make_folder_reading_group: function (folder) {
        var muted = _.find(folder.sites, function (site) { return site.muted && site.muted_by; });
        var shared = (folder.read_mode || 'shared') == 'shared';
        var items = _.compact([shared && gettext('Reads'), gettext('Saved stories'), gettext('Training'), gettext('Mutes'),
            gettext('Notifications'), gettext('Site names'), gettext('View settings')]);
        var example = muted ?
            this.make_sentence(gettext('%(username)s muted %(site)s, so it is muted for all of you.'), {
                username: muted.muted_by.username, site: muted.feed_title
            }, ['username', 'site']) :
            shared ? gettext('A story anyone reads here is read for all of you, and a site anyone renames is renamed for all of you.') :
            gettext('A story anyone saves here is saved for all of you, and a site anyone renames is renamed for all of you.');
        return this.make_group(gettext('Reading'), [
            this.make_row('NB-team-folder-also-row', gettext('One for the team'),
                gettext('Whoever does these on a site in this folder does them for everyone.'), [
                    $.make('div', { className: 'NB-team-also-shared' }, _.map(items, function (item) {
                        return $.make('span', { className: 'NB-team-also-item' }, item);
                    })),
                    $.make('div', { className: 'NB-team-also-example' }, [this.make_glyph('team'), $.make('span', example)])
                ])
        ]);
    },

    // reader_team.js: assignees come from the teammates who get the folder (apps/team/folder_edits.py
    // assignee_cannot_see), and their faces show on it in the feed list.
    make_folder_assignees_group: function (folder, controls) {
        var key = 'assignees:' + this.folder_key(folder);
        var row;
        if (controls.assignees) {
            var assignees = this.shown(key, folder.assignees);
            var audience = folder.effective_audience;
            var busy = this.busy[key];
            var chips = _.filter(this.folders.listing.members, function (member) {
                return NEWSBLUR.ReaderTeam.sees(audience, member.user_id);
            });
            row = this.make_row('NB-team-folder-assigned-row', gettext('Assigned to'),
                gettext('Who keeps up with this folder. Their faces show on it in the feed list, and Coverage shows how it is going.'), [
                    $.make('div', { className: 'NB-pref-chips NB-team-person-chips' + (busy ? ' NB-busy' : '') }, _.map(chips, function (member) {
                        return this.make_person_chip('assign', folder, member, _.contains(assignees, member.user_id), busy);
                    }, this)),
                    this.make_error(key)
                ]);
        } else {
            row = this.make_row('NB-team-folder-assigned-row', gettext('Assigned to'), null, folder.assignees.length ?
                this.make_value($.make('span', { className: 'NB-team-people-value' }, [
                    this.make_faces(folder.assignees, 10, true),
                    this.make_text('', this.list_names(this.member_names(folder.assignees)))
                ])) :
                this.make_value(gettext('No one is assigned yet')));
        }
        return this.make_group(gettext('Assigned'), [row]);
    },

    // reader_team.js: folder Schedule group (Step 18, W1: Days grid timetable + date overrides (Q2) + rotation +
    // "Hand it on" one-off override + timezone dual-time display (Q1)).
    schedule_draft_for: function (folder) {
        var key = this.folder_key(folder);
        if (!this.schedule_drafts[key]) {
            var sched = folder.schedule;
            var helper = NEWSBLUR.team_schedules;
            var local_tz = helper ? helper.browser_timezone() : 'UTC';
            var today = helper ? helper.today_iso_local() : '';
            var default_order = (folder.assignees && folder.assignees.length) ? folder.assignees.slice() : [];
            if (sched) {
                this.schedule_drafts[key] = {
                    mode: sched.kind || 'timetable',
                    timezone: sched.timezone || local_tz,
                    shifts: _.map(sched.shifts || [], function (s) { return _.clone(s); }),
                    turn_days: sched.turn_days || 7,
                    turn_minute: sched.turn_minute || 540,
                    turn_anchor: sched.turn_anchor || today,
                    turn_order: (sched.turn_order && sched.turn_order.length) ? sched.turn_order.slice() : default_order,
                    per_turn: sched.per_turn || 1,
                    new_days: 31,
                    dirty: false
                };
            } else {
                this.schedule_drafts[key] = {
                    mode: 'none',
                    timezone: local_tz,
                    shifts: [],
                    turn_days: 7,
                    turn_minute: 540,
                    turn_anchor: today,
                    turn_order: default_order,
                    per_turn: 1,
                    new_days: 31,
                    dirty: false
                };
            }
        }
        return this.schedule_drafts[key];
    },

    make_folder_schedule_group: function (folder, controls) {
        var helper = NEWSBLUR.team_schedules;
        if (!helper || !this.folders.listing) return null;
        var key = 'schedule:' + this.folder_key(folder);
        var busy = !!this.busy[key];
        var members = this.folders.listing.members || [];
        var viewers = _.filter(members, function (m) {
            return NEWSBLUR.ReaderTeam.sees(folder.effective_audience, m.user_id);
        });
        var lang = document.documentElement.lang || 'en';
        var viewer_tz = helper.browser_timezone();
        var now_sec = Math.floor(Date.now() / 1000);
        var draft = this.schedule_draft_for(folder);
        var inherited_from = (folder.schedule_folder_id && folder.schedule_folder_id !== folder.id && !folder.schedule) ?
            this.listed_folder(folder.schedule_folder_id) : null;
        var duty = helper.duty_status_line(folder, members, NEWSBLUR.Globals.user_id, now_sec, lang);
        var editable = !!controls.assignees;

        var rows = [];
        if (duty) {
            rows.push(this.make_row('NB-team-schedule-status-row', gettext('Right now'), null, [
                $.make('div', { className: 'NB-team-schedule-duty-pill' + (duty.fallback ? ' NB-team-duty-fallback' : '') }, _.compact([
                    this.make_glyph('clock'),
                    $.make('b', { dir: 'auto' }, duty.primary),
                    duty.next_line && $.make('span', { className: 'NB-team-muted', dir: 'auto' }, ' · ' + duty.next_line)
                ])),
                inherited_from && $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet' },
                    interpolate(gettext('Using the schedule from %(folder)s. Set one here to override it.'), { folder: inherited_from.title }, true))
            ]));
        } else if (inherited_from) {
            rows.push(this.make_row('NB-team-schedule-status-row', gettext('Inherited'), null, [
                $.make('div', { className: 'NB-team-notify-quiet' },
                    interpolate(gettext('Using the schedule from %(folder)s.'), { folder: inherited_from.title }, true))
            ]));
        }

        // Mode switcher (None / Timetable / Rotation)
        var mode_options = [
            { value: 'none', title: gettext('None') },
            { value: 'timetable', title: gettext('Timetable') },
            { value: 'rotation', title: gettext('Rotation') }
        ];
        rows.push(this.make_row('NB-team-schedule-mode-row', gettext('Schedule'),
            gettext('Split coverage by shifts on a weekly timetable, or rotate turns among assigned teammates.'), [
                $.make('div', { className: 'NB-team-segmented NB-team-schedule-mode', role: 'group', 'aria-label': gettext('Schedule mode') },
                    _.map(mode_options, function (opt) {
                        var active = draft.mode === opt.value;
                        return $.make('button', {
                            type: 'button',
                            className: 'NB-team-schedule-mode-btn' + (active ? ' NB-active' : ''),
                            'data-mode': opt.value,
                            'aria-pressed': active ? 'true' : 'false',
                            disabled: !editable || busy
                        }, opt.title);
                    })),
                this.make_error(key)
            ]));

        if (draft.mode === 'timetable') {
            var tz_list = helper.timezone_choices(draft.timezone, viewer_tz);
            var grid = helper.build_week_grid(draft.shifts, members, draft.timezone, viewer_tz, lang);
            var tz_differs = draft.timezone && viewer_tz && draft.timezone !== viewer_tz;
            var day_initials = helper.day_initial_names();
            var day_shorts = helper.day_short_names();
            var hour_ticks = [0, 6, 12, 18, 24];

            var $days_grid = $.make('div', { className: 'NB-team-days-grid' }, [
                $.make('div', { className: 'NB-team-days-grid-axis', 'aria-hidden': 'true' }, [
                    $.make('div', { className: 'NB-team-days-grid-day-spacer' }),
                    $.make('div', { className: 'NB-team-days-grid-hours' }, _.map(hour_ticks, function (hr) {
                        return $.make('span', { style: 'left: ' + ((hr / 24) * 100) + '%' },
                            hr === 24 ? '' : helper.format_minute(hr * 60, lang));
                    }))
                ])
            ].concat(_.map(grid.rows, function (row) {
                var height_px = Math.max(28, row.lanes * 24 + 4);
                return $.make('div', { className: 'NB-team-days-grid-row' }, [
                    $.make('div', { className: 'NB-team-days-grid-day' }, row.day_name),
                    $.make('div', { className: 'NB-team-days-grid-track', style: 'height: ' + height_px + 'px' },
                        _.map(row.gaps, function (gap) {
                            return $.make('div', {
                                className: 'NB-team-days-grid-gap',
                                style: 'left: ' + gap.start_pct + '%; width: ' + gap.width_pct + '%',
                                title: interpolate(gettext('Gap: %(range)s'), { range: helper.format_range(gap.start_minute, gap.end_minute % 1440, lang) }, true)
                            });
                        }).concat(_.map(row.segments, function (seg) {
                            var tip = seg.username + ' · ' + seg.label + (seg.local_note ? ' (' + seg.local_note + ')' : '');
                            return $.make('button', {
                                type: 'button',
                                className: 'NB-team-days-grid-shift',
                                'data-shift-index': String(seg.shift_index),
                                style: 'left: ' + seg.start_pct + '%; width: ' + Math.max(seg.width_pct, 2.5) + '%; top: ' + (seg.lane * 24 + 2) + 'px; --nb-avatar-hue: ' + seg.hue,
                                title: editable ? interpolate(gettext('%(tip)s — click to remove'), { tip: tip }, true) : tip,
                                disabled: !editable || busy
                            }, [
                                $.make('span', { className: 'NB-team-days-grid-shift-name', dir: 'auto' }, seg.username),
                                editable && $.make('span', { className: 'NB-team-days-grid-shift-x', 'aria-hidden': 'true' }, '×')
                            ]);
                        }))
                    )
                ]);
            })));

            // Weekly shift composer
            var $weekly_add = editable && $.make('div', { className: 'NB-team-shift-composer' }, [
                $.make('div', { className: 'NB-team-field-label' }, gettext('Add weekly shift')),
                $.make('div', { className: 'NB-team-shift-composer-row' }, [
                    $.make('select', { className: 'NB-team-shift-user', disabled: busy }, _.map(viewers, function (m) {
                        return $.make('option', { value: String(m.user_id) }, m.username);
                    })),
                    $.make('div', { className: 'NB-team-day-pills', role: 'group', 'aria-label': gettext('Days of week') },
                        _.map(helper.DAY_BITS, function (bit, idx) {
                            var on = !!(draft.new_days & bit);
                            return $.make('button', {
                                type: 'button',
                                className: 'NB-team-day-pill' + (on ? ' NB-active' : ''),
                                'data-day-bit': String(bit),
                                'aria-pressed': on ? 'true' : 'false',
                                'aria-label': day_shorts[idx],
                                disabled: busy
                            }, day_initials[idx]);
                        })),
                    $.make('input', { type: 'time', className: 'NB-team-input NB-team-shift-start', value: '09:00', disabled: busy, 'aria-label': gettext('Start time') }),
                    $.make('span', { className: 'NB-team-shift-dash' }, '–'),
                    $.make('input', { type: 'time', className: 'NB-team-input NB-team-shift-end', value: '17:00', disabled: busy, 'aria-label': gettext('End time') }),
                    this.make_button('NB-team-shift-add', gettext('Add'), { disabled: busy || !viewers.length })
                ])
            ]);

            // Date overrides (Q2)
            var $overrides = $.make('div', { className: 'NB-team-date-overrides' }, _.compact([
                $.make('div', { className: 'NB-team-field-label' }, gettext('Date overrides')),
                $.make('div', { className: 'NB-team-notify-quiet' },
                    gettext('A dated shift replaces that day\'s weekly shifts (useful for holidays or one-off swaps).')),
                grid.overrides.length ? $.make('div', { className: 'NB-team-override-list' }, _.map(grid.overrides, function (ov) {
                    return $.make('div', { className: 'NB-team-override-row' }, _.compact([
                        $.make('b', helper.format_iso_date(ov.date, lang)),
                        $.make('span', { dir: 'auto' }, ov.username),
                        $.make('span', ov.label),
                        ov.local_note && $.make('span', { className: 'NB-team-muted' }, '(' + ov.local_note + ')'),
                        editable && $.make('button', {
                            type: 'button',
                            className: 'NB-team-link NB-team-shift-remove',
                            'data-shift-index': String(ov.shift_index),
                            disabled: busy
                        }, gettext('Remove'))
                    ]));
                })) : null,
                editable && $.make('div', { className: 'NB-team-shift-composer-row NB-team-override-composer' }, [
                    $.make('input', { type: 'date', className: 'NB-team-input NB-team-override-date', value: helper.today_iso_local(), disabled: busy, 'aria-label': gettext('Override date') }),
                    $.make('select', { className: 'NB-team-override-user', disabled: busy }, _.map(viewers, function (m) {
                        return $.make('option', { value: String(m.user_id) }, m.username);
                    })),
                    $.make('input', { type: 'time', className: 'NB-team-input NB-team-override-start', value: '09:00', disabled: busy, 'aria-label': gettext('Override start time') }),
                    $.make('span', { className: 'NB-team-shift-dash' }, '–'),
                    $.make('input', { type: 'time', className: 'NB-team-input NB-team-override-end', value: '17:00', disabled: busy, 'aria-label': gettext('Override end time') }),
                    this.make_button('NB-team-override-add', gettext('Add override'), { disabled: busy || !viewers.length })
                ])
            ]));

            rows.push(this.make_row('NB-team-schedule-tz-row', gettext('Timezone'),
                tz_differs ? interpolate(gettext('This schedule uses %(tz)s. Your local time is %(local)s.'), { tz: draft.timezone, local: viewer_tz }, true) : null, [
                    $.make('select', { className: 'NB-team-schedule-tz', disabled: !editable || busy }, _.map(tz_list, function (tz) {
                        return $.make('option', { value: tz, selected: tz === draft.timezone }, tz);
                    }))
                ]));

            rows.push(this.make_row('NB-team-schedule-grid-row', gettext('Weekly shifts'),
                grid.gap_hours > 0 ?
                    interpolate(gettext('%(hours)s hours a week uncovered — during gaps, notifications fall back to assigned teammates.'), { hours: grid.gap_hours }, true) :
                    gettext('All 168 hours of the week are covered.'),
                _.compact([
                    $days_grid,
                    $weekly_add,
                    $overrides,
                    editable && $.make('div', { className: 'NB-team-buttons NB-team-schedule-save-bar' }, _.compact([
                        this.make_button('NB-team-schedule-save', busy ? gettext('Saving...') : gettext('Save timetable'), { color: 'green', disabled: busy }),
                        folder.schedule && this.make_link_button('NB-team-schedule-delete', gettext('Remove schedule'))
                    ]))
                ])));
        } else if (draft.mode === 'rotation') {
            var tz_list_rot = helper.timezone_choices(draft.timezone, viewer_tz);
            var rot_info = folder.schedule && folder.schedule.kind === 'rotation' ?
                helper.rotation_summary(folder.schedule, members, NEWSBLUR.Globals.user_id, now_sec, lang) : null;
            var can_hand_on = folder.schedule && folder.schedule.kind === 'rotation' &&
                (editable || (duty && duty.viewer_on_duty));

            var order_ids = draft.turn_order || [];
            var eligible_rot = _.filter(viewers, function (m) {
                return !folder.assignees.length || _.contains(folder.assignees, m.user_id);
            });
            var $order_list = $.make('div', { className: 'NB-team-rotation-order' }, _.map(order_ids, function (uid, idx) {
                var m = helper.member_by_id(members, uid);
                var name = m ? m.username : gettext('Former teammate');
                return $.make('div', { className: 'NB-team-rotation-order-row' }, _.compact([
                    $.make('span', { className: 'NB-team-rotation-rank' }, String(idx + 1)),
                    m && this.make_face(m, true),
                    $.make('span', { className: 'NB-team-rotation-name', dir: 'auto' }, name),
                    editable && $.make('span', { className: 'NB-team-rotation-move' }, [
                        $.make('button', { type: 'button', className: 'NB-team-link NB-team-rotation-up', 'data-index': String(idx), disabled: busy || idx === 0 }, gettext('Up')),
                        $.make('button', { type: 'button', className: 'NB-team-link NB-team-rotation-down', 'data-index': String(idx), disabled: busy || idx === order_ids.length - 1 }, gettext('Down')),
                        $.make('button', { type: 'button', className: 'NB-team-link NB-team-rotation-remove', 'data-user-id': String(uid), disabled: busy }, gettext('Remove'))
                    ])
                ]));
            }, this));
            var unadded = _.filter(eligible_rot, function (m) { return !_.contains(order_ids, m.user_id); });

            rows.push(this.make_row('NB-team-schedule-rotation-row', gettext('Rotation'),
                rot_info ? rot_info.cadence : gettext('Rotates automatically among the teammates in order.'), _.compact([
                    rot_info && rot_info.override_active && $.make('div', { className: 'NB-team-schedule-override-note' },
                        interpolate(gettext('Handed on to %(name)s until the next regular turn.'), { name: rot_info.override_name }, true)),
                    $.make('div', { className: 'NB-team-rotation-fields' }, [
                        $.make('label', { className: 'NB-team-rotation-field' }, [
                            $.make('span', gettext('Every (days)')),
                            $.make('input', { type: 'number', min: 1, max: 30, className: 'NB-team-input NB-team-rot-days', value: String(draft.turn_days || 7), disabled: !editable || busy })
                        ]),
                        $.make('label', { className: 'NB-team-rotation-field' }, [
                            $.make('span', gettext('Changes at')),
                            $.make('input', { type: 'time', className: 'NB-team-input NB-team-rot-time', value: helper.minute_to_hhmm(draft.turn_minute || 540), disabled: !editable || busy })
                        ]),
                        $.make('label', { className: 'NB-team-rotation-field' }, [
                            $.make('span', gettext('Starting')),
                            $.make('input', { type: 'date', className: 'NB-team-input NB-team-rot-anchor', value: draft.turn_anchor || helper.today_iso_local(), disabled: !editable || busy })
                        ]),
                        $.make('label', { className: 'NB-team-rotation-field' }, [
                            $.make('span', gettext('On duty at once')),
                            $.make('select', { className: 'NB-team-rot-per-turn', disabled: !editable || busy }, _.map([1, 2, 3, 4], function (n) {
                                return $.make('option', { value: String(n), selected: (draft.per_turn || 1) === n }, String(n));
                            }))
                        ]),
                        $.make('label', { className: 'NB-team-rotation-field' }, [
                            $.make('span', gettext('Timezone')),
                            $.make('select', { className: 'NB-team-schedule-tz', disabled: !editable || busy }, _.map(tz_list_rot, function (tz) {
                                return $.make('option', { value: tz, selected: tz === draft.timezone }, tz);
                            }))
                        ])
                    ]),
                    $.make('div', { className: 'NB-team-field-label' }, gettext('Rotation order')),
                    order_ids.length ? $order_list : $.make('div', { className: 'NB-team-muted' }, gettext('Add at least one teammate to the rotation.')),
                    editable && unadded.length && $.make('div', { className: 'NB-team-rotation-add-chips' }, _.map(unadded, function (m) {
                        return $.make('button', {
                            type: 'button',
                            className: 'NB-team-chip NB-team-rotation-add',
                            'data-user-id': String(m.user_id),
                            disabled: busy
                        }, '+ ' + m.username);
                    })),
                    $.make('div', { className: 'NB-team-buttons NB-team-schedule-save-bar' }, _.compact([
                        editable && this.make_button('NB-team-schedule-save', busy ? gettext('Saving...') : gettext('Save rotation'), { color: 'green', disabled: busy }),
                        can_hand_on && this.make_button('NB-team-schedule-hand-on', gettext('Hand it on'), { disabled: busy }),
                        editable && folder.schedule && this.make_link_button('NB-team-schedule-delete', gettext('Remove schedule'))
                    ]))
                ])));
        } else if (editable && folder.schedule) {
            rows.push(this.make_row('NB-team-schedule-remove-row', gettext('Remove schedule'), null, [
                this.make_button('NB-team-schedule-delete', busy ? gettext('Removing...') : gettext('Remove this schedule'), { color: 'red', disabled: busy })
            ]));
        }

        return this.make_group(gettext('Schedule'), rows);
    },

    set_schedule_mode: function (folder, mode) {
        var draft = this.schedule_draft_for(folder);
        draft.mode = mode;
        draft.dirty = true;
        delete this.errors['schedule:' + this.folder_key(folder)];
        this.render();
    },

    save_folder_schedule: function (folder) {
        var helper = NEWSBLUR.team_schedules;
        var key = 'schedule:' + this.folder_key(folder);
        if (!helper || this.busy[key]) return;
        var draft = this.schedule_draft_for(folder);
        if (draft.mode === 'none') {
            this.delete_folder_schedule(folder);
            return;
        }
        var tz = $('.NB-team-schedule-tz', this.$modal).val() || draft.timezone;
        draft.timezone = tz;
        var params = {
            team_id: this.team.id,
            kind: draft.mode,
            timezone: tz
        };
        if (folder.id !== null) params.folder_id = folder.id;
        if (draft.mode === 'timetable') {
            params.shifts = JSON.stringify(draft.shifts || []);
        } else {
            draft.turn_days = parseInt($('.NB-team-rot-days', this.$modal).val(), 10) || draft.turn_days || 7;
            var tm = helper.hhmm_to_minute($('.NB-team-rot-time', this.$modal).val());
            if (tm !== null) draft.turn_minute = tm;
            draft.turn_anchor = $('.NB-team-rot-anchor', this.$modal).val() || draft.turn_anchor;
            draft.per_turn = parseInt($('.NB-team-rot-per-turn', this.$modal).val(), 10) || 1;
            params.turn_days = draft.turn_days;
            params.turn_minute = draft.turn_minute;
            params.turn_anchor = draft.turn_anchor;
            params.turn_order = JSON.stringify(draft.turn_order || []);
            params.per_turn = draft.per_turn;
        }
        this.busy[key] = true;
        delete this.errors[key];
        this.render();
        this.model.save_team_schedule(params, _.bind(function (res) {
            this.busy[key] = false;
            if (res && res.code > 0) {
                delete this.schedule_drafts[this.folder_key(folder)];
                this.show_saved();
                this.refresh_after_schedule_change();
            } else {
                this.errors[key] = (res && res.message) || gettext('That schedule could not be saved.');
                this.render();
            }
        }, this), _.bind(function (res) {
            this.busy[key] = false;
            this.errors[key] = this.failure_message(res);
            this.render();
        }, this));
    },

    delete_folder_schedule: function (folder) {
        var key = 'schedule:' + this.folder_key(folder);
        if (this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.render();
        this.model.delete_team_schedule(this.team.id, folder.id, _.bind(function (res) {
            this.busy[key] = false;
            if (res && res.code > 0) {
                delete this.schedule_drafts[this.folder_key(folder)];
                this.show_saved();
                this.refresh_after_schedule_change();
            } else {
                this.errors[key] = (res && res.message) || gettext('That schedule could not be removed.');
                this.render();
            }
        }, this), _.bind(function (res) {
            this.busy[key] = false;
            this.errors[key] = this.failure_message(res);
            this.render();
        }, this));
    },

    hand_on_folder_rotation: function (folder) {
        var key = 'schedule:' + this.folder_key(folder);
        if (this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.render();
        this.model.turn_team_rotation(this.team.id, folder.id, null, _.bind(function (res) {
            this.busy[key] = false;
            if (res && res.code > 0) {
                delete this.schedule_drafts[this.folder_key(folder)];
                this.show_saved();
                this.refresh_after_schedule_change();
            } else {
                this.errors[key] = (res && res.message) || gettext('Could not hand on the rotation.');
                this.render();
            }
        }, this), _.bind(function (res) {
            this.busy[key] = false;
            this.errors[key] = this.failure_message(res);
            this.render();
        }, this));
    },

    make_folder_sites_group: function (folder, controls) {
        var key = this.folder_key(folder);
        var count = folder.sites.length;
        var hint = controls.sites ?
            interpolate(ngettext('%(count)s site. A site added here is followed for everyone who gets the folder.',
                '%(count)s sites. A site added here is followed for everyone who gets the folder.', count), { count: count }, true) :
            interpolate(ngettext('%(count)s site', '%(count)s sites', count), { count: count }, true);
        var list = count ?
            $.make('div', { className: 'NB-team-sites' }, _.flatten(_.map(folder.sites, function (site) {
                return this.make_folder_site(folder, site, controls);
            }, this))) :
            $.make('div', { className: 'NB-team-text NB-team-muted NB-team-sites-empty' },
                controls.sites ? gettext('No sites yet. Add the first one below.') : gettext('No sites yet.'));
        var add_key = 'add_site:' + key;
        var busy = this.busy[add_key];
        return this.make_group(gettext('Sites'), [
            this.make_row('NB-team-folder-sites-row', gettext('Sites'), hint, _.compact([
                list,
                controls.sites && $.make('div', { className: 'NB-team-site-add' }, [
                    $.make('input', {
                        type: 'text',
                        className: 'NB-team-input NB-team-site-add-input',
                        dir: 'auto',
                        'data-draft': add_key,
                        'data-focus': add_key,
                        placeholder: gettext('Site address, or a name to search for'),
                        'aria-label': gettext('Add a site'),
                        disabled: !!busy
                    }),
                    this.make_button('NB-team-site-add-button', busy ? gettext('Adding...') : gettext('Add site'), { color: 'green', disabled: busy })
                ]),
                controls.sites && this.make_error(add_key)
            ]))
        ]);
    },

    // reader_team.js: one of a folder's sites, by the team's name for it, with whether it is muted for the team and
    // by whom, and the other team folders it is in. Managers move it or take it out in place, under its row.
    make_folder_site: function (folder, site, controls) {
        var key = 'site:' + this.folder_key(folder) + ':' + site.feed_id;
        var others = _.compact(_.map(site.also_in || [], this.listed_folder, this));
        var frequency = this.site_frequency(site);
        var muted_text = site.muted && (site.muted_by ?
            interpolate(gettext('Muted for the team by %(username)s'), { username: site.muted_by.username }, true) :
            gettext('Muted for the team'));
        var $row = $.make('div', { className: 'NB-team-site', 'data-feed-id': site.feed_id }, _.compact([
            $.favicon_el(site.feed_id, {
                image_class: 'NB-team-site-favicon',
                emoji_class: 'NB-team-site-favicon NB-feed-emoji',
                colored_class: 'NB-team-site-favicon NB-feed-icon-colored'
            }),
            this.make_text('NB-team-site-title', site.feed_title).attr('title', site.feed_title),
            muted_text && $.make('span', { className: 'NB-team-site-muted' }).text(muted_text),
            others.length && $.make('span', { className: 'NB-team-site-also', 'data-tip': gettext('This site is in more than one team folder') }, [
                this.make_glyph('team'),
                $.make('span', { dir: 'auto' }).text(interpolate(gettext('Also in %(folder)s'), { folder: this.list_names(_.pluck(others, 'title')) }, true))
            ]),
            frequency && $.make('span', { className: 'NB-team-site-meta' }, frequency),
            folder.id !== null && this.make_site_rule_mark(site),
            folder.id !== null && this.make_site_rule_bell(site),
            controls.sites && $.make('button', {
                type: 'button',
                className: 'NB-team-site-button NB-team-site-move',
                'data-feed-id': site.feed_id,
                'data-focus': 'site-move:' + site.feed_id,
                'data-tip': gettext('Move to another team folder'),
                'aria-label': interpolate(gettext('Move %(site)s to another team folder'), { site: site.feed_title }, true),
                disabled: !!this.busy[key]
            }, [this.make_glyph('move')]),
            controls.sites && $.make('button', {
                type: 'button',
                className: 'NB-team-site-button NB-team-site-remove',
                'data-feed-id': site.feed_id,
                'data-focus': 'site-remove:' + site.feed_id,
                'data-tip': interpolate(gettext('Remove from %(folder)s for everyone'), { folder: folder.title }, true),
                'aria-label': interpolate(gettext('Remove %(site)s from %(folder)s for everyone'), { site: site.feed_title, folder: folder.title }, true),
                disabled: !!this.busy[key]
            }, [this.make_glyph('x')])
        ]));
        if (this.light_site === site.feed_id) $row.addClass('NB-team-site-new');
        var panel = null;
        if (this.confirming == 'remove:' + key) {
            panel = this.make_site_remove_confirm(folder, site, others, key);
        } else if (this.site_panel == key) {
            panel = this.make_site_move_panel(folder, site, key);
        }
        return _.compact([
            $row,
            panel && $.make('div', { className: 'NB-team-site-panel NB-team-appear' }, [panel]),
            !panel && this.errors[key] && $.make('div', { className: 'NB-team-site-panel' }, [this.make_error(key)])
        ]);
    },

    // reader_team.js: a site with a team notification rule of its own says what it sends in a few words, and every
    // site's bell opens its own notifications (open_site_rule), for anyone who gets the folder.
    make_site_rule_mark: function (site) {
        var rule = this.notify.listing && NEWSBLUR.team_notifications.rule_for_place(this.notify_rules(), 'site', site.feed_id);
        if (!rule) return null;
        var words = { off: gettext('Off'), every: gettext('Every story'), focus: gettext('Focus only') }[rule.trigger] || gettext('Off');
        return $.make('span', {
            className: 'NB-team-notify-site-mark' + (rule.trigger == 'off' ? ' NB-team-notify-site-mark-off' : ''),
            'data-tip': NEWSBLUR.team_notifications.rule_sentences(rule, _.bind(this.notify_names, this)).join(' ')
        }, [this.make_glyph(NEWSBLUR.team_notifications.trigger_glyph(rule)), $.make('span', words)]);
    },

    make_site_rule_bell: function (site) {
        var own = !!(this.notify.listing && NEWSBLUR.team_notifications.rule_for_place(this.notify_rules(), 'site', site.feed_id));
        return $.make('button', {
            type: 'button',
            className: 'NB-team-site-button NB-team-notify-site-bell' + (own ? ' NB-active' : ''),
            'data-feed-id': site.feed_id,
            'data-focus': 'site-bell:' + site.feed_id,
            'data-tip': gettext('Notifications for this site'),
            'aria-label': interpolate(gettext('Notifications for %(site)s'), { site: site.feed_title }, true)
        }, [this.make_glyph('bell')]);
    },

    make_site_remove_confirm: function (folder, site, others, key) {
        var question = this.make_sentence(gettext('Remove %(site)s from %(folder)s for everyone?'), {
            site: site.feed_title, folder: folder.title
        }, ['site', 'folder']);
        var detail = others.length ?
            interpolate(gettext('It stays in %(others)s.'), { others: this.list_names(_.pluck(others, 'title')) }, true) :
            gettext('It leaves the team\'s feed list. Anyone who also follows it in their own folders keeps it there.');
        return this.make_confirm([
            $.make('div', question),
            this.make_text('NB-team-confirm-detail', detail)
        ], 'NB-team-site-remove-confirm', gettext('Remove'), key, { 'data-feed-id': site.feed_id });
    },

    // reader_team.js: a site moves to one other team folder (apps/team/views.py move_site).
    make_site_move_panel: function (folder, site, key) {
        var options = _.compact(_.map(this.folders.listing.folders, function (other) {
            if (other.id === folder.id) return null;
            var depth = other.parent_id === null ? 0 : other.path.length;
            var indent = new Array(depth + 1).join('   ');
            return $.make('option', { value: other.id === null ? '' : other.id }).text(indent + other.title);
        }));
        var busy = this.busy[key];
        return $.make('div', { className: 'NB-team-site-move-form' }, _.compact([
            $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-site-move-' + site.feed_id, dir: 'auto' })
                .text(interpolate(gettext('Move %(site)s to'), { site: site.feed_title }, true)),
            $.make('div', { className: 'NB-team-inline' }, [
                $.make('select', {
                    id: 'NB-team-site-move-' + site.feed_id,
                    className: 'NB-team-site-move-to',
                    'data-focus': 'site-move-to:' + site.feed_id,
                    disabled: !!busy
                }, options),
                this.make_button('NB-team-site-move-save', busy ? gettext('Moving...') : gettext('Move'), { color: 'green', disabled: busy }).attr('data-feed-id', site.feed_id),
                this.make_button('NB-team-site-panel-cancel', gettext('Cancel'), { disabled: busy })
            ]),
            this.make_error(key)
        ]));
    },

    // reader_team.js: deleting a folder takes the folders inside it and its sites with it, apart from sites another
    // team folder also holds (apps/team/folder_edits.py delete_team_folder, apps/team/sites.py end_unplaced_sites).
    make_folder_delete_group: function (folder) {
        var key = 'folder_delete:' + folder.id;
        var controls;
        if (this.confirming == key) {
            var effects = NEWSBLUR.ReaderTeam.delete_effects(this.folders.listing, folder.id);
            var sentences = [effects.folders_inside ?
                interpolate(ngettext('It leaves everyone\'s feed list, and so does the folder inside it.',
                    'It leaves everyone\'s feed list, and so do the %(count)s folders inside it.', effects.folders_inside), { count: effects.folders_inside }, true) :
                gettext('It leaves everyone\'s feed list.')];
            if (effects.leaving) {
                sentences.push(interpolate(ngettext('%(count)s site goes with it.', '%(count)s sites go with it.', effects.leaving), { count: effects.leaving }, true));
            }
            if (effects.staying.length == 1) {
                sentences.push(interpolate(gettext('%(site)s stays in %(folder)s, where it is too.'), {
                    site: effects.staying[0].feed_title, folder: effects.staying[0].folder_title
                }, true));
            } else if (effects.staying.length) {
                sentences.push(interpolate(ngettext('%(count)s site stays, since another team folder has it too.',
                    '%(count)s sites stay, since other team folders have them too.', effects.staying.length), { count: effects.staying.length }, true));
            }
            if (effects.leaving || effects.staying.length) {
                sentences.push(gettext('Anyone who also follows one of these sites in their own folders keeps it there.'));
            }
            controls = this.make_confirm([
                $.make('div', { className: 'NB-team-confirm-title' }, this.make_sentence(gettext('Delete %(folder)s for everyone?'), { folder: folder.title }, ['folder'])),
                this.make_text('NB-team-confirm-detail', sentences.join(' '))
            ], 'NB-team-folder-delete-confirm', gettext('Delete folder'), key);
        } else {
            controls = [
                this.make_button('NB-team-folder-delete', gettext('Delete folder')).attr('data-focus', 'folder-delete'),
                this.make_error(key)
            ];
        }
        return this.make_group(gettext('Delete'), [
            this.make_row('NB-team-folder-delete-row', gettext('Delete this folder'),
                gettext('It leaves the feed list of everyone who gets it.'), controls)
        ]);
    },

    // ============================
    // = Folders: notifications   =
    // ============================

    // reader_team.js: a place a team notification rule is on (contract section 8): a team folder, or one of its sites
    // opened from that folder's settings. key names the place in control keys, what is out, refusals and estimates.
    folder_place: function (folder) {
        return { kind: 'folder', folder_id: folder.id, key: 'folder:' + folder.id, folder: folder, title: folder.title };
    },

    site_place: function (folder, site) {
        return { kind: 'site', feed_id: site.feed_id, key: 'site:' + site.feed_id, folder: folder, site: site, title: site.feed_title };
    },

    notify_rules: function () {
        return (this.notify.listing && this.notify.listing.rules) || [];
    },

    // reader_team.js: the folders holding a folder, nearest first, from the folder listing.
    folder_ancestors: function (folder) {
        var ids = [];
        var parent = folder.parent_id === null ? null : this.listed_folder(folder.parent_id);
        while (parent) {
            ids.push(parent.id);
            parent = parent.parent_id === null ? null : this.listed_folder(parent.parent_id);
        }
        return ids;
    },

    // reader_team.js: the rule a place has of its own, and the rule covering it when it has none: for a folder the
    // nearest folder above it with a rule, for a site the folder its settings were opened from or the nearest above.
    place_rule: function (place) {
        return NEWSBLUR.team_notifications.rule_for_place(this.notify_rules(), place.kind, place.kind == 'site' ? place.feed_id : place.folder_id);
    },

    place_rule_above: function (place) {
        var holders = this.folder_ancestors(place.folder);
        if (place.kind == 'site') holders = [place.folder.id].concat(holders);
        return NEWSBLUR.team_notifications.nearest_rule(this.notify_rules(), holders);
    },

    // reader_team.js: the rule as the editor draws it: the saved one with the change that is out laid over it, none
    // while its removal is out, and with "Chosen teammates" picked and nobody chosen yet, chosen with nobody.
    shown_place_rule: function (place) {
        var rule = this.place_rule(place);
        var pending = this.pending['rule:' + place.key];
        if (pending && pending.removing) return null;
        if (pending) rule = _.extend({}, rule || NEWSBLUR.team_notifications.RULE_DEFAULTS, pending);
        if (rule && this.rule_drafts[place.key] == 'chosen' && rule.audience != 'chosen') {
            rule = _.extend({}, rule, { audience: 'chosen', user_ids: [] });
        }
        return rule;
    },

    // reader_team.js: the folders a place is in that the viewer gets: a folder itself, or each team folder holding a
    // site (its also_in), for who gets it and who is assigned to it.
    place_folders: function (place) {
        if (place.kind == 'folder') return [place.folder];
        return [place.folder].concat(_.compact(_.map(place.site.also_in || [], this.listed_folder, this)));
    },

    place_people: function (place) {
        var folders = this.place_folders(place);
        return _.filter(this.folders.listing.members, function (member) {
            return _.any(folders, function (folder) { return NEWSBLUR.ReaderTeam.sees(folder.effective_audience, member.user_id); });
        });
    },

    place_assignees: function (place) {
        return _.uniq(_.flatten(_.pluck(this.place_folders(place), 'assignees')));
    },

    // reader_team.js: the Notifications group of a folder's settings, or of one of its sites (design 2, 7.1), the
    // same for everyone who gets the place: anyone who gets it makes, changes and removes its rule, a required one too
    // (apps/team/notify_edits.py). Who made and changed it first, then Notify, and once it sends something, who gets
    // it, how, whether teammates can turn it off, how often and who it reaches. Each change saves as it is made
    // (save_place_rule).
    make_folder_notify_group: function (place) {
        var site = place.kind == 'site';
        var title = site ? gettext('Notifications for this site') : gettext('Notifications');
        var rows;
        if (!this.notify.listing) {
            rows = [this.notify.error ? this.make_notify_error(this.notify.error) :
                $.make('div', { className: 'NB-team-notify-group-loading' }, [$.make('div', { className: 'NB-modal-loading NB-active' })])];
        } else {
            var rules = NEWSBLUR.team_notifications;
            var saved = this.place_rule(place);
            var rule = this.shown_place_rule(place);
            var above = this.place_rule_above(place);
            var sends = !!rule && (rule.trigger == 'every' || rule.trigger == 'focus');
            rows = [
                saved && this.make_rule_provenance(saved),
                this.make_rule_trigger_row(place, rule, above)
            ];
            if (sends) {
                rows = rows.concat([
                    this.make_rule_audience_row(place, rule),
                    this.make_rule_how_row(place, rule),
                    this.make_rule_post_row(place, rule),
                    this.make_rule_required_row(place, rule),
                    this.make_rule_frequency_row(place, rule),
                    this.make_rule_active_hours_row(place, rule),
                    this.make_rule_escalate_row(place, rule),
                    saved && this.make_rule_reach_row(place, saved)
                ]);
            }
            if (saved) rows.push(this.make_rule_foot(place, saved, above));
        }
        return $.make('div', { className: 'NB-preference-group NB-team-notify-group', 'data-place': place.key }, [
            $.make('div', { className: 'NB-preference-group-title' }, title),
            $.make('div', { className: 'NB-preference-group-rows' }, _.compact(rows))
        ]);
    },

    // reader_team.js: who made the rule, who last changed it and who made it required, then that anyone can change it
    // and the way to the Activity log, where every change is (common/team_notifications.js provenance).
    make_rule_provenance: function (rule) {
        // reader_team.js: the note this page kept after making the rule optional goes once the listing shows a later
        // change, by anyone (common/team_notifications.js made_optional_note).
        var note = NEWSBLUR.team_notifications.made_optional_note(rule, this.notify_made_optional[rule.rule_id]);
        if (!note) delete this.notify_made_optional[rule.rule_id];
        var lines = NEWSBLUR.team_notifications.provenance(rule, new Date(), this.notify_formats(), note);
        var people = _.uniq(_.compact(_.map([rule.set_by, rule.changed_by, rule.required && rule.required_by], function (person) {
            return person && person.user_id;
        })));
        var text = [];
        _.each(lines, function (line) {
            text.push($.make('span', this.make_sentence(line.message, line.values, ['username'])), ' ');
        }, this);
        return $.make('div', { className: 'NB-team-notify-provenance' }, [
            people.length ? this.make_faces(people, 3, true) : this.make_glyph('bell'),
            $.make('span', { className: 'NB-team-notify-provenance-text' }, text.concat([
                $.make('span', gettext('Anyone on the team can change it.')),
                ' ',
                this.make_link_button('NB-team-notify-activity', gettext('See the Activity log')).attr('data-focus', 'notify-activity')
            ]))
        ]);
    },

    // reader_team.js: option cards whose chosen one is marked as they are drawn, each carrying attribute with its
    // value for the click handler. A caption with a second line is [name, line]. Captions hold folder names and
    // usernames, so they go in as text.
    make_rule_cards: function (options, attribute, value, class_name) {
        return this.make_field_cards(_.map(options, function (option) {
            var data = {};
            data[attribute] = option.value;
            data['aria-checked'] = option.value == value ? 'true' : 'false';
            var lines = _.isArray(option.caption) ? option.caption : [option.caption];
            var caption = _.compact([
                $.make('span', { className: 'NB-team-notify-card-name', dir: 'auto' }).text(lines[0]),
                lines[1] && $.make('span', { className: 'NB-team-notify-card-sub', dir: 'auto' }).text(lines[1])
            ]);
            return { data: data, caption: caption, art: option.art, tip: option.tip, class_name: option.value == value ? 'NB-active' : '' };
        }), class_name);
    },

    // reader_team.js: the refusal of a place's last change, under the row whose control made it.
    make_rule_error: function (place, row) {
        if (this.rule_error_row[place.key] != row || this.confirming == 'rule_remove:' + place.key) return null;
        return this.make_error('rule:' + place.key);
    },

    rule_busy_class: function (place) {
        return this.busy['rule:' + place.key] ? ' NB-busy' : '';
    },

    // reader_team.js: Notify, as picture cards. A folder nothing above covers has Off and the two that send; a folder
    // inside a covered one, and a site, start with "Same as", whose second line says what that rule sends. "Same as",
    // and Off with nothing above, mean no rule of its own (trigger_pick).
    make_rule_trigger_row: function (place, rule, above) {
        var rules = NEWSBLUR.team_notifications;
        var site = place.kind == 'site';
        var names = _.bind(this.notify_names, this);
        var above_name = above ? rules.place_name(above.place, this.notify_top_title()) : '';
        var words = { off: gettext('Off'), every: gettext('Every new story'), focus: gettext('Only Focus stories') };
        var options = {
            same: {
                value: 'same',
                caption: [site ? gettext('Same as the folder') : interpolate(gettext('Same as %(folder)s'), { folder: above_name }, true),
                    above ? words[above.trigger] : gettext('No team notifications')],
                art: 'notify-same',
                tip: above ? rules.rule_sentences(above, names).join(' ') : gettext('No team notifications for this site')
            },
            off: {
                value: 'off',
                caption: site ? gettext('Off for this site') : above ? gettext('Off in this folder') : gettext('Off'),
                art: 'notify-off',
                tip: !above ? (site ? gettext('No team notifications for this site') : gettext('No team notifications for this folder')) :
                    site ? interpolate(gettext('Quiets the rule of %(folder)s for this site only'), { folder: above_name }, true) :
                    interpolate(gettext('Quiets the rule of %(folder)s for this folder'), { folder: above_name }, true)
            },
            every: { value: 'every', caption: words.every, art: 'notify-every', tip: gettext('Every story the team\'s training doesn\'t hide') },
            focus: { value: 'focus', caption: words.focus, art: 'notify-focus', tip: gettext('Stories the team\'s training puts in Focus, every story of a site the team likes included') }
        };
        var values = rules.trigger_values(place.kind, !!above);
        var shown = rules.shown_trigger(rule, place.kind, !!above);
        var $cards = this.make_rule_cards(_.map(values, function (value) { return options[value]; }), 'data-rule-trigger', shown,
            'NB-team-notify-trigger-cards' + (values.length == 4 ? ' NB-team-notify-cards-four' : '') + this.rule_busy_class(place));
        var note = null;
        if (rule && rule.trigger == 'off') {
            note = rules.rule_sentences(_.extend({}, rule, { place: { kind: place.kind } }), names)[0];
        } else if (!rule && above) {
            note = [interpolate(site ? gettext('The rule of %(folder)s covers this site.') : gettext('The rule of %(folder)s covers this folder.'), { folder: above_name }, true)]
                .concat(rules.rule_sentences(above, names)).join(' ');
        }
        var confirming = this.confirming == 'rule_remove:' + place.key && this.rule_remove_from == 'cards';
        return this.make_row('NB-team-notify-trigger-row', gettext('Notify'), site ?
            this.make_sentence(gettext('When %(site)s has a new story.'), { site: place.title }) :
            this.make_sentence(gettext('When a new story arrives in %(folder)s or the folders inside it.'), { folder: place.title }), _.compact([
            $cards,
            rule && this.make_rule_estimate(place, rule),
            note && $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet', dir: 'auto' }).text(note),
            !rule && !above && !site && $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet' }, this.make_sentence(
                gettext('No team notifications for %(folder)s yet. Pick which stories send them, and who gets them comes next. Anyone on the team can set them.'),
                { folder: place.title }, ['folder'])),
            site && this.make_rule_site_note(place),
            confirming && this.make_rule_remove_confirm(place, this.place_rule(place), above),
            this.make_rule_error(place, 'trigger')
        ]));
    },

    // reader_team.js: about how many notifications a day the trigger and "how often" shown would send each teammate
    // (want_rule_estimate asks for it). While it is asked for, the line keeps its place: the last answer dimmed, or a
    // line saying it is being counted. An answer that never came, as from a server without the estimate, shows
    // nothing.
    make_rule_estimate: function (place, rule) {
        if (rule.trigger != 'every' && rule.trigger != 'focus') return null;
        var estimate = this.notify_estimates[place.key];
        var wanted = this.rule_estimate_key(rule);
        if (estimate && !estimate.loading && estimate.key == wanted && !estimate.answer) return null;
        var answer = estimate && estimate.answer;
        var current = !!answer && estimate.key == wanted && !estimate.loading;
        var language = (document.documentElement.lang || 'en') + '-u-nu-latn';
        var fmt = {
            number: function (value, decimals) {
                try {
                    return new Intl.NumberFormat(language, { maximumFractionDigits: decimals }).format(value);
                } catch (e) {
                    return String(value);
                }
            },
            list: _.bind(this.list_names, this)
        };
        // reader_team.js: for "Only Focus stories", what the team's training likes there, and a way to change it. An
        // answer without liked, from an older server, shows what it always has.
        var liked_lines = answer ? NEWSBLUR.team_training.liked_sentences(answer, estimate.trigger, fmt) : [];
        var lines = answer ? NEWSBLUR.team_notifications.estimate_sentences(answer, estimate.trigger, fmt, liked_lines) : [];
        var training_link = answer && estimate.trigger == 'focus' && _.isArray(answer.liked) &&
            NEWSBLUR.team_training.training_link(place, this.notify_top_title());
        return $.make('div', { className: 'NB-team-notify-volume' + (current ? '' : ' NB-team-notify-volume-waiting'), 'aria-live': 'polite' }, _.compact([
            this.make_glyph('clock'),
            $.make('span', { dir: 'auto' }).text(lines.length ? lines.join(' ') : gettext('Counting the stories of the last 30 days...')),
            training_link && $.make('a', { href: '#', className: 'NB-team-notify-training-link' }, gettext('Change the team\'s training'))
        ]));
    },

    // reader_team.js: "Change the team's training" under a Focus rule's estimate: the team dialog closes and the
    // trainer opens on the place (common/team_training.js training_link), a site's own trainer or Manage Training
    // filtered to the folder. The estimate is asked for again whenever the team dialog opens.
    open_place_training: function () {
        var place = this.open_rule_place();
        var link = place && NEWSBLUR.team_training.training_link(place, this.notify_top_title());
        if (!link) return;
        $.modal.close(function () {
            if (link.feed_id) {
                NEWSBLUR.reader.open_feed_intelligence_modal(1, link.feed_id, false);
            } else {
                NEWSBLUR.classifier = new NEWSBLUR.ReaderClassifierTrainer({ manage_feed: link.manage_feed, manage_scope: link.manage_scope });
            }
        });
    },

    rule_estimate_key: function (rule) {
        return rule.trigger + ':' + (rule.frequency || 'immediately') + (rule.audience == 'on_duty' ? ':on_duty' : '');
    },

    // reader_team.js: Who gets them: everyone who gets the place, the teammates assigned to it, whoever is on duty
    // (Step 18 W3), or chosen teammates, with a chip for each who gets the place. "Chosen teammates" is saved once
    // someone is chosen.
    make_rule_audience_row: function (place, rule) {
        var site = place.kind == 'site';
        var people = this.place_people(place);
        var assignees = this.place_assignees(place);
        var busy = !!this.busy['rule:' + place.key];
        var count = interpolate(ngettext('%(count)s teammate', '%(count)s teammates', people.length), { count: people.length }, true);
        var assigned_names = this.list_names(this.member_names(assignees));
        var on_duty_ids = (place.folder && place.folder.on_duty) || [];
        var on_duty_names = this.list_names(this.member_names(on_duty_ids));
        var $cards = this.make_rule_cards([
            {
                value: 'everyone',
                caption: [site ? gettext('Everyone who gets this site') : gettext('Everyone who gets this folder'), count],
                art: 'team-gets-everyone',
                tip: site ? gettext('Everyone who gets this site, and anyone who gets it later') : gettext('Everyone who gets this folder, and anyone who gets it later')
            },
            {
                value: 'assigned',
                caption: [gettext('Assigned teammates'), assigned_names || gettext('No one is assigned yet')],
                art: 'who-assigned',
                tip: gettext('Whoever is assigned, as the assignments change')
            },
            {
                value: 'on_duty',
                caption: [gettext('Whoever is on duty'), on_duty_names || gettext('Falls back to assigned')],
                art: 'who-assigned',
                tip: gettext('Whoever is on shift or on rotation right now, falling back to assigned teammates during schedule gaps')
            },
            { value: 'chosen', caption: gettext('Chosen teammates'), art: 'team-gets-chosen', tip: gettext('Only the teammates picked here') }
        ], 'data-rule-audience', rule.audience, 'NB-team-notify-audience-cards NB-team-notify-cards-four' + this.rule_busy_class(place));
        var chosen = rule.audience == 'chosen';
        var nobody = chosen && !(rule.user_ids || []).length;
        return this.make_row('NB-team-notify-who-row', gettext('Who gets them'), site ?
            this.make_sentence(gettext('Only teammates who get %(site)s can get its notifications.'), { site: place.title }) :
            this.make_sentence(gettext('Only teammates who get %(folder)s can get its notifications.'), { folder: place.title }), _.compact([
            $cards,
            chosen && $.make('div', { className: 'NB-pref-chips NB-team-person-chips NB-team-appear' + (busy ? ' NB-busy' : '') }, _.map(people, function (member) {
                return this.make_person_chip('notify', place.folder, member, _.contains(rule.user_ids || [], member.user_id), busy);
            }, this)),
            nobody && $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet' }, gettext('Nothing changes until you choose someone.')),
            this.make_rule_error(place, 'audience')
        ]));
    },

    // reader_team.js: How: phone, browser and email, each a chip. Each teammate gets them on their own.
    make_rule_how_row: function (place, rule) {
        var rules = NEWSBLUR.team_notifications;
        var busy = !!this.busy['rule:' + place.key];
        var any = _.any(rules.CHANNELS, function (channel) { return rule[channel]; });
        // reader_team.js: a rule that posts to a team channel sends something with no way chosen here (Also post to).
        var posts = !!(rule.channel_ids || []).length;
        return this.make_row('NB-team-notify-how-row', gettext('How'),
            gettext('Each teammate gets them on their own phone, browser and email. On optional rules each teammate can turn off the ones they don\'t want.'), _.compact([
            $.make('div', { className: 'NB-pref-chips NB-team-notify-channel-chips' + (busy ? ' NB-busy' : '') }, _.map(rules.CHANNELS, function (channel) {
                var id = 'NB-team-notify-channel-' + place.key.replace(':', '-') + '-' + channel;
                return $.make('div', { className: 'NB-pref-chip NB-team-notify-channel-chip' }, [
                    $.make('input', {
                        type: 'checkbox',
                        id: id,
                        className: 'NB-team-notify-channel-input',
                        checked: !!rule[channel],
                        disabled: busy,
                        'data-channel': channel,
                        'data-focus': 'notify-channel-chip:' + channel
                    }),
                    $.make('label', { 'for': id }, [this.make_glyph(channel), rules.channel_name(channel)])
                ]);
            }, this)),
            !any && $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet' }, posts ?
                gettext('No teammate gets them. They only post to the channels chosen below.') :
                gettext('Nothing is sent until a way to send them is chosen.')),
            rule.email && $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet' }, [
                this.make_glyph('email'),
                $.make('span', gettext('Email counts toward each teammate\'s 20 notification emails a day.'))
            ]),
            this.make_rule_error(place, 'channels')
        ]));
    },

    // reader_team.js: whether teammates can turn the rule off for themselves. Anyone can make it required, and anyone
    // can make a required rule optional again; everyone sees who did (make_rule_provenance, Activity).
    make_rule_required_row: function (place, rule) {
        var $cards = this.make_rule_cards([
            { value: 'optional', caption: gettext('Yes, it\'s up to each of them'), art: 'rule-optional', tip: gettext('Each teammate can turn it off, or turn off Phone, Browser or Email') },
            { value: 'required', caption: gettext('No, everyone gets them'), art: 'rule-required', tip: gettext('On for everyone it reaches') }
        ], 'data-rule-required', rule.required ? 'required' : 'optional', 'NB-team-notify-required-cards' + this.rule_busy_class(place));
        return this.make_row('NB-team-notify-required-row', gettext('Can teammates turn them off?'), null, _.compact([
            $cards,
            rule.required && $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet' }, [
                this.make_glyph('lock'),
                $.make('span', [
                    gettext('Anyone on the team can make it optional again. Everyone sees who did.'),
                    ' ',
                    gettext('A teammate can still block NewsBlur in their phone\'s settings, and the checkup shows it if they do.')
                ])
            ]),
            this.make_rule_error(place, 'required')
        ]));
    },

    // reader_team.js: how often, the six team rule choices including 15-minute batching
    // (common/team_notifications.js frequency_options and frequency_note), for each teammate.
    make_rule_frequency_row: function (place, rule) {
        var rules = NEWSBLUR.team_notifications;
        var frequency = rule.frequency || 'immediately';
        var busy = !!this.busy['rule:' + place.key];
        var note = rules.frequency_note(frequency);
        return this.make_row('NB-team-notify-frequency-row', gettext('How often'), gettext('For each teammate.'), _.compact([
            $.make('div', { className: 'NB-team-segmented NB-team-notify-frequency', role: 'group', 'aria-label': gettext('How often') }, _.map(rules.frequency_options(), function (option) {
                return $.make('button', {
                    type: 'button',
                    className: 'NB-team-notify-frequency-choice' + (option.value == frequency ? ' NB-active' : ''),
                    'data-value': option.value,
                    'data-focus': 'notify-frequency:' + option.value,
                    'aria-pressed': option.value == frequency ? 'true' : 'false',
                    disabled: busy
                }, option.label);
            })),
            note && $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet' }, note),
            this.make_rule_error(place, 'frequency')
        ]));
    },

    // reader_team.js: optional active-hours schedule for a team notification rule (Step 19). Stories arriving
    // outside active hours are held and flushed as a summary when the next window opens.
    rule_active_draft: function (place, rule) {
        this.rule_schedule_drafts = this.rule_schedule_drafts || {};
        if (!this.rule_schedule_drafts[place.key]) {
            var alerts = NEWSBLUR.team_alerts;
            var sched = rule && rule.active_schedule;
            if (sched) {
                this.rule_schedule_drafts[place.key] = {
                    open: true,
                    days: sched.days !== undefined && sched.days !== null ? sched.days : alerts.ALL_DAYS,
                    start: alerts.minute_to_hhmm(sched.start_minute),
                    end: alerts.minute_to_hhmm(sched.end_minute),
                    timezone: sched.timezone || alerts.browser_timezone()
                };
            } else {
                this.rule_schedule_drafts[place.key] = {
                    open: false,
                    days: alerts.WEEKDAYS,
                    start: '09:00',
                    end: '17:00',
                    timezone: alerts.browser_timezone()
                };
            }
        }
        return this.rule_schedule_drafts[place.key];
    },

    make_rule_active_hours_row: function (place, rule) {
        var alerts = NEWSBLUR.team_alerts;
        if (!alerts) return null;
        var busy = !!this.busy['rule:' + place.key];
        var sched = rule && rule.active_schedule;
        var draft = this.rule_active_draft(place, rule);
        var mode = (!sched && !draft.open) ? 'anytime' :
            (sched && sched.days === alerts.WEEKDAYS && sched.start_minute === 540 && sched.end_minute === 1020 && !draft.custom_clicked) ? 'business' : 'custom';
        var presets = [
            { value: 'anytime', label: gettext('Anytime') },
            { value: 'business', label: gettext('Business hours') },
            { value: 'custom', label: gettext('Custom schedule') }
        ];
        var day_shorts = alerts.day_short_names();
        var tz_list = alerts.timezone_choices(draft.timezone, alerts.browser_timezone());
        var show_editor = draft.open || !!sched;
        return this.make_row('NB-team-notify-active-hours-row', gettext('Active hours'),
            gettext('Stories arriving outside active hours are held and sent as a summary when the next window opens.'),
            _.compact([
                $.make('div', { className: 'NB-team-segmented NB-team-rule-active-modes', role: 'group', 'aria-label': gettext('Active hours') },
                    _.map(presets, function (preset) {
                        var active = mode === preset.value;
                        return $.make('button', {
                            type: 'button',
                            className: 'NB-team-rule-active-mode' + (active ? ' NB-active' : ''),
                            'data-mode': preset.value,
                            'aria-pressed': active ? 'true' : 'false',
                            disabled: busy
                        }, preset.label);
                    })),
                sched && $.make('div', { className: 'NB-team-notify-under NB-team-rule-active-summary' }, [
                    this.make_glyph('clock'),
                    $.make('span', alerts.active_schedule_summary(sched))
                ]),
                show_editor && $.make('div', { className: 'NB-team-active-schedule-editor' }, [
                    $.make('div', { className: 'NB-team-day-pills NB-team-rule-active-days', role: 'group', 'aria-label': gettext('Active days') },
                        _.map(alerts.DAY_BITS, function (bit, idx) {
                            var on = alerts.has_day(draft.days, bit);
                            return $.make('button', {
                                type: 'button',
                                className: 'NB-team-day-pill NB-team-rule-active-day' + (on ? ' NB-active' : ''),
                                'data-day-bit': String(bit),
                                'aria-pressed': on ? 'true' : 'false',
                                'aria-label': day_shorts[idx],
                                disabled: busy
                            }, day_shorts[idx]);
                        })),
                    $.make('div', { className: 'NB-team-active-schedule-times' }, [
                        $.make('input', {
                            type: 'time',
                            className: 'NB-team-input NB-team-rule-active-start',
                            value: draft.start,
                            disabled: busy,
                            'aria-label': gettext('Active hours start time')
                        }),
                        $.make('span', { className: 'NB-team-shift-dash' }, '–'),
                        $.make('input', {
                            type: 'time',
                            className: 'NB-team-input NB-team-rule-active-end',
                            value: draft.end,
                            disabled: busy,
                            'aria-label': gettext('Active hours end time')
                        }),
                        $.make('select', {
                            className: 'NB-team-rule-active-tz',
                            disabled: busy,
                            'aria-label': gettext('Active hours timezone')
                        }, _.map(tz_list, function (tz) {
                            return $.make('option', { value: tz, selected: tz === draft.timezone }, tz);
                        })),
                        this.make_button('NB-team-rule-active-save', busy ? gettext('Saving...') : gettext('Save schedule'), { color: 'green', disabled: busy }),
                        sched && this.make_link_button('NB-team-rule-active-clear', gettext('Clear'))
                    ])
                ]),
                this.make_rule_error(place, 'active_hours')
            ]));
    },

    pick_rule_active_mode: function (place, mode) {
        var alerts = NEWSBLUR.team_alerts;
        var rule = this.place_rule(place);
        if (!alerts || !rule || this.busy['rule:' + place.key]) return;
        this.rule_schedule_drafts = this.rule_schedule_drafts || {};
        delete this.errors['rule:' + place.key];
        if (mode === 'anytime') {
            delete this.rule_schedule_drafts[place.key];
            if (rule.active_schedule) {
                this.save_place_rule(place, {
                    active_days: '',
                    active_start_minute: '',
                    active_end_minute: '',
                    active_timezone: ''
                }, 'active_hours');
            } else {
                this.render();
            }
            return;
        }
        if (mode === 'business') {
            var tz = (rule.active_schedule && rule.active_schedule.timezone) || alerts.browser_timezone();
            this.rule_schedule_drafts[place.key] = {
                open: true,
                custom_clicked: false,
                days: alerts.WEEKDAYS,
                start: '09:00',
                end: '17:00',
                timezone: tz
            };
            this.save_place_rule(place, {
                active_days: alerts.WEEKDAYS,
                active_start_minute: 540,
                active_end_minute: 1020,
                active_timezone: tz
            }, 'active_hours');
            return;
        }
        var draft = this.rule_active_draft(place, rule);
        draft.open = true;
        draft.custom_clicked = true;
        this.render();
    },

    toggle_rule_active_day: function (place, bit) {
        var alerts = NEWSBLUR.team_alerts;
        var rule = this.place_rule(place);
        if (!alerts || !rule) return;
        var draft = this.rule_active_draft(place, rule);
        draft.open = true;
        draft.custom_clicked = true;
        draft.days = alerts.toggle_day(draft.days, bit);
        this.render();
    },

    save_rule_active_hours: function (place) {
        var alerts = NEWSBLUR.team_alerts;
        var rule = this.place_rule(place);
        if (!alerts || !rule || this.busy['rule:' + place.key]) return;
        var draft = this.rule_active_draft(place, rule);
        var key = 'rule:' + place.key;
        if (!draft.days || draft.days < 1 || draft.days > alerts.ALL_DAYS) {
            this.errors[key] = gettext('Pick at least one active day.');
            this.rule_error_row[place.key] = 'active_hours';
            this.render();
            return;
        }
        var check = alerts.validate_window(draft.start, draft.end, draft.timezone);
        if (!check.valid) {
            this.errors[key] = check.error;
            this.rule_error_row[place.key] = 'active_hours';
            this.render();
            return;
        }
        delete this.errors[key];
        this.save_place_rule(place, {
            active_days: draft.days,
            active_start_minute: check.start_minute,
            active_end_minute: check.end_minute,
            active_timezone: check.timezone
        }, 'active_hours');
    },

    // reader_team.js: "If nobody reads it" escalation wait picker (Step 18, W3, Q4/Q5/Q6). Refused on personal
    // folders where reading is private, and only runs on stories sent immediately.
    make_rule_escalate_row: function (place, rule) {
        var busy = !!this.busy['rule:' + place.key];
        var is_personal = place.folder && place.folder.read_mode === 'personal';
        var current = rule.escalate_minutes || null;
        var choices = [
            { value: '', label: gettext('Off') },
            { value: '5', label: gettext('5 min') },
            { value: '15', label: gettext('15 min') },
            { value: '30', label: gettext('30 min') },
            { value: '60', label: gettext('60 min') }
        ];
        return this.make_row('NB-team-notify-escalate-row', gettext('If nobody reads it'),
            is_personal ?
                gettext('Escalation isn\'t available on personal folders because reading is private.') :
                gettext('Notify the team owner and managers who see this folder if nobody on the team reads an immediate story in time.'),
            _.compact([
                $.make('div', { className: 'NB-team-segmented NB-team-notify-escalate', role: 'group', 'aria-label': gettext('If nobody reads it') },
                    _.map(choices, function (opt) {
                        var active = (opt.value === '' && !current) || (opt.value !== '' && String(current) === opt.value);
                        return $.make('button', {
                            type: 'button',
                            className: 'NB-team-notify-escalate-choice' + (active ? ' NB-active' : ''),
                            'data-value': opt.value,
                            'aria-pressed': active ? 'true' : 'false',
                            disabled: busy || is_personal
                        }, opt.label);
                    })),
                current && (rule.frequency || 'immediately') !== 'immediately' && $.make('div', { className: 'NB-team-notify-under NB-team-notify-quiet' },
                    gettext('Escalation runs only on stories sent as they come.')),
                this.make_rule_error(place, 'escalate')
            ]));
    },

    pick_rule_escalate: function (place, value) {
        var rule = this.place_rule(place);
        var next = value ? parseInt(value, 10) : null;
        if (!rule || (rule.escalate_minutes || null) === next) return;
        this.save_place_rule(place, { escalate_minutes: next }, 'escalate');
    },

    // reader_team.js: who the rule reaches, from the checkup the dialog reads with the listing (load_notifications):
    // "Reaching 5 of 6 teammates.", a line for each it can't reach and why, and in grey each teammate's own choice on
    // it, which is never a problem. "Open the checkup" opens the Notifications tab with this rule's column lit.
    make_rule_reach_row: function (place, rule) {
        var rules = NEWSBLUR.team_notifications;
        var reach = rules.rule_reach(this.notify.checkup, rule.rule_id, this.notify_formats());
        if (!reach) return null;
        var short = reach.failing.length > 0;
        var viewer_id = NEWSBLUR.Globals.user_id;
        var names = _.bind(this.list_names, this);
        return this.make_row('NB-team-notify-reach-row', gettext('Reach'), null, [
            $.make('div', { className: 'NB-team-notify-reach' + (short ? ' NB-team-notify-reach-short' : '') }, _.compact([
                $.make('div', { className: 'NB-team-notify-reach-title' }, [
                    this.make_glyph(short ? 'warning' : 'check'),
                    $.make('span').text(rules.reach_sentence(reach)),
                    this.make_link_button('NB-team-notify-open-checkup', gettext('Open the checkup')).attr({ 'data-rule-id': rule.rule_id, 'data-focus': 'notify-open-checkup' })
                ]),
                short && $.make('ul', { className: 'NB-team-notify-reach-list' }, _.map(reach.failing, function (failing) {
                    var own = failing.person.user_id === viewer_id;
                    return $.make('li', [
                        this.make_face(this.notify_member(failing.person), true),
                        $.make('span', [
                            $.make('span', this.make_sentence(own ? gettext('You won\'t get them.') : gettext('%(username)s won\'t get them.'),
                                { username: failing.person.username }, ['username'])),
                            ' ',
                            $.make('span').text(failing.reasons.join(' '))
                        ])
                    ]);
                }, this)),
                reach.choices.length && $.make('div', { className: 'NB-team-notify-reach-choices NB-team-notify-quiet' }, _.flatten(_.map(reach.choices, function (choice, i) {
                    var sentence = rules.choice_sentence(choice, names);
                    return (i ? [' '] : []).concat([$.make('span', this.make_sentence(sentence.message, sentence.values, ['username']))]);
                }, this), true))
            ]))
        ]);
    },

    // reader_team.js: removing the rule, at the foot of the group, asked in place first.
    make_rule_foot: function (place, rule, above) {
        var confirming = this.confirming == 'rule_remove:' + place.key && this.rule_remove_from == 'foot';
        return $.make('div', { className: 'NB-team-notify-foot' }, _.compact([
            confirming ? this.make_rule_remove_confirm(place, rule, above) :
                this.make_link_button('NB-team-notify-remove-link', [this.make_glyph('x'), gettext('Remove these team notifications')]).attr('data-focus', 'notify-remove'),
            !confirming && this.make_rule_error(place, 'remove')
        ]));
    },

    // reader_team.js: the question before a rule is removed: how many teammates stop getting it, as the checkup
    // counts them (common/team_notifications.js rule_reach, which leaves out a teammate who turned it off), and that
    // everyone's own notifications stay. An Off rule, and one no teammate gets now, send nothing, so removing them
    // brings back the rule above, or changes nothing.
    make_rule_remove_confirm: function (place, rule, above) {
        if (!rule) return null;
        var rules = NEWSBLUR.team_notifications;
        var above_name = above ? rules.place_name(above.place, this.notify_top_title()) : '';
        var question = this.make_sentence(place.kind == 'site' ? gettext('Remove the team notifications for %(site)s for everyone?') :
            gettext('Remove the team notifications for %(folder)s for everyone?'), { site: place.title, folder: place.title }, ['site', 'folder']);
        var sentences = [];
        if (rule.trigger == 'off') {
            sentences.push(above ? interpolate(gettext('The rule of %(folder)s covers it again.'), { folder: above_name }, true) :
                gettext('It sends nothing now, so nothing changes for anyone.'));
        } else {
            var reach = rules.rule_reach(this.notify.checkup, rule.rule_id, null);
            if (!reach) {
                sentences.push(gettext('Everyone it reaches stops getting them. Everyone\'s own notifications stay as they are.'));
            } else if (reach.count) {
                sentences.push(interpolate(ngettext('%(count)s teammate stops getting them. Everyone\'s own notifications stay as they are.',
                    '%(count)s teammates stop getting them. Everyone\'s own notifications stay as they are.', reach.count), { count: reach.count }, true));
            } else if (!above) {
                sentences.push(gettext('No teammate gets them now, so nothing changes for anyone.'));
            }
            if (above) sentences.push(interpolate(gettext('The rule of %(folder)s covers it again.'), { folder: above_name }, true));
        }
        return this.make_confirm([
            $.make('div', question),
            this.make_text('NB-team-confirm-detail', sentences.join(' '))
        ], 'NB-team-notify-remove-confirm', gettext('Remove'), 'rule:' + place.key, { 'data-focus': 'notify-remove-confirm' });
    },

    // reader_team.js: the place whose rule the Folders tab shows now, or null.
    open_rule_place: function () {
        if (this.active_tab != 'folders' || !this.folder_view || !this.folders.listing) return null;
        var folder = this.listed_folder(this.folder_view.folder_id);
        if (!folder || folder.id === null) return null;
        var site = this.folder_view.site_id && _.find(folder.sites, function (each) { return each.feed_id === this.folder_view.site_id; }, this);
        return site ? this.site_place(folder, site) : this.folder_place(folder);
    },

    // reader_team.js: picking a Notify card (common/team_notifications.js trigger_pick): it saves the trigger, removes
    // the rule, or asks first when removing would lose a teammate's choice, its chosen teammates or its being
    // required.
    pick_rule_trigger: function (place, value) {
        var key = 'rule:' + place.key;
        if (this.busy[key]) return;
        var pick = NEWSBLUR.team_notifications.trigger_pick(this.place_rule(place), value, place.kind, !!this.place_rule_above(place), this.notify.checkup);
        if (pick.action == 'save') {
            this.save_place_rule(place, pick.fields, 'trigger');
        } else if (pick.action == 'remove') {
            this.remove_place_rule(place, 'trigger');
        } else if (pick.action == 'confirm') {
            this.confirming = 'rule_remove:' + place.key;
            this.rule_remove_from = 'cards';
            delete this.errors[key];
            this.focus_after_render = 'notify-remove-confirm';
            this.render();
        }
    },

    // reader_team.js: everyone and assigned save at once. Chosen waits, chips showing, until someone is chosen.
    pick_rule_audience: function (place, value) {
        var rule = this.place_rule(place);
        if (!rule || this.busy['rule:' + place.key]) return;
        delete this.errors['rule:' + place.key];
        if (value == 'chosen') {
            if (rule.audience != 'chosen') this.rule_drafts[place.key] = 'chosen';
            this.render();
            return;
        }
        delete this.rule_drafts[place.key];
        if (rule.audience == value) {
            this.render();
            return;
        }
        this.save_place_rule(place, { audience: value }, 'audience');
    },

    // reader_team.js: a chip of "Chosen teammates". The first one chosen saves the chosen audience with them; the last
    // one cleared is refused here, since the server refuses chosen with nobody (rule_people).
    toggle_rule_person: function (place, user_id) {
        var key = 'rule:' + place.key;
        var saved = this.place_rule(place);
        var rule = this.shown_place_rule(place);
        if (!saved || !rule || rule.audience != 'chosen' || this.busy[key]) return;
        var current = rule.user_ids || [];
        var user_ids = _.contains(current, user_id) ? _.without(current, user_id) : _.sortBy(current.concat([user_id]), _.identity);
        if (!user_ids.length) {
            if (saved.audience == 'chosen') {
                this.errors[key] = gettext('Keep at least one teammate chosen, or pick who gets them another way.');
                this.rule_error_row[place.key] = 'audience';
                this.set_status('error');
            }
            this.render();
            return;
        }
        this.save_place_rule(place, saved.audience == 'chosen' ? { user_ids: user_ids } : { audience: 'chosen', user_ids: user_ids }, 'audience');
    },

    toggle_rule_channel: function (place, channel) {
        var rule = this.place_rule(place);
        if (!rule) return;
        var fields = {};
        fields[channel] = !rule[channel];
        this.save_place_rule(place, fields, 'channels');
    },

    pick_rule_required: function (place, value) {
        var rule = this.place_rule(place);
        var required = value == 'required';
        if (!rule || rule.required == required) return;
        this.save_place_rule(place, { required: required }, 'required');
    },

    pick_rule_frequency: function (place, value) {
        var rule = this.place_rule(place);
        if (!rule || (rule.frequency || 'immediately') == value) return;
        this.save_place_rule(place, { frequency: value }, 'frequency');
    },

    // reader_team.js: one change to a place's rule (apps/team/views.py notification_rule), sending the place and only
    // the fields changed (common/team_notifications.js rule_params). The control shows the change at once; a refusal
    // puts back what was saved, with the server's words under the row that sent it. The answer is the Notifications
    // tab's listing, which the group draws from, and the checkup is read again for who the rule reaches.
    save_place_rule: function (place, fields, row) {
        var key = 'rule:' + place.key;
        if (this.busy[key]) return;
        var rule = this.place_rule(place);
        var params = NEWSBLUR.team_notifications.rule_params(this.team.id, place, rule, fields);
        if (!params) return;
        // reader_team.js: the answer to making a rule optional no longer says who had made it required, so what it
        // said is kept for the provenance line of this page (make_rule_provenance).
        var made_optional = rule && rule.required && fields.required === false ?
            { required_by: rule.required_by, required_date: rule.required_date } : null;
        if (this.confirming == 'rule_remove:' + place.key) this.confirming = null;
        this.pending[key] = _.extend({}, fields);
        this.rule_error_row[place.key] = row;
        this.notify_changes = (this.notify_changes || 0) + 1;
        this.notify_saves_out = (this.notify_saves_out || 0) + 1;
        this.act(key, 'notifications/rule', _.omit(params, 'team_id'), {
            success: function (response) {
                delete this.pending[key];
                this.notify_saves_out -= 1;
                var rule_id = response.rule_id || (rule && rule.rule_id);
                if (made_optional) {
                    // reader_team.js: the note holds until the rule changes again after this change
                    // (common/team_notifications.js made_optional_note).
                    var answered = _.find(response.rules || [], function (each) { return each.rule_id === rule_id; });
                    made_optional.changed_date = answered ? answered.changed_date : null;
                    this.notify_made_optional[rule_id] = made_optional;
                }
                if (fields.required === true) delete this.notify_made_optional[rule_id];
                if (fields.user_ids) delete this.rule_drafts[place.key];
                this.rule_saved(response);
            },
            failure: function () {
                delete this.pending[key];
                this.notify_saves_out -= 1;
            }
        });
    },

    // reader_team.js: removes a place's rule (apps/team/views.py notification_rule_delete), with its chosen teammates
    // and everyone's choices on it. Nobody's own notifications change.
    remove_place_rule: function (place, row) {
        var key = 'rule:' + place.key;
        var rule = this.place_rule(place);
        if (!rule || this.busy[key]) return;
        this.pending[key] = { removing: true };
        this.rule_error_row[place.key] = row;
        this.notify_changes = (this.notify_changes || 0) + 1;
        this.notify_saves_out = (this.notify_saves_out || 0) + 1;
        this.act(key, 'notifications/rule/delete', { rule_id: rule.rule_id }, {
            saved_message: gettext('Removed'),
            success: function (response) {
                delete this.pending[key];
                this.notify_saves_out -= 1;
                this.confirming = null;
                delete this.notify_made_optional[rule.rule_id];
                delete this.rule_drafts[place.key];
                this.rule_saved(response);
            },
            failure: function () {
                delete this.pending[key];
                this.notify_saves_out -= 1;
            }
        });
    },

    // reader_team.js: after a rule changed or went: the listing it answered with, then the checkup read again. The
    // answer's notifications_by_feed replaces the feed list's notification fields (common/assetmodel.js
    // take_feed_notifications), and what a team folder's banner keeps of the rules is dropped
    // (forget_team_notify_summary), so its next drawing asks again.
    rule_saved: function (response) {
        this.take_notify_listing(response);
        if (response && response.notifications_by_feed && this.model.take_feed_notifications) {
            this.model.take_feed_notifications(response.notifications_by_feed);
        }
        if (this.model.forget_team_notify_summary) this.model.forget_team_notify_summary();
        this.load_notifications();
    },

    // reader_team.js: asks for the estimate of the trigger and "how often" the open place shows, saved or not, once
    // after each drawing (after_render). One request at a time for a place, and none again for what it already
    // asked; an answer for what no longer shows draws, then the next drawing asks for what does. Off and "Same as"
    // send nothing, so they ask nothing.
    want_rule_estimate: function () {
        var place = this.open_rule_place();
        if (!place || !this.notify.listing || !this.model.fetch_team_notification_estimate) return;
        var rule = this.shown_place_rule(place);
        if (!rule || (rule.trigger != 'every' && rule.trigger != 'focus')) return;
        var wanted = this.rule_estimate_key(rule);
        var estimate = this.notify_estimates[place.key] = this.notify_estimates[place.key] || {};
        if (estimate.loading || estimate.asked == wanted) return;
        estimate.loading = true;
        estimate.asked = wanted;
        var params = { team_id: this.team.id, trigger: rule.trigger, frequency: rule.frequency || 'immediately' };
        if (rule.audience == 'on_duty') params.audience = 'on_duty';
        if (place.kind == 'site') params.feed_id = place.feed_id;
        else params.folder_id = place.folder_id;
        var answered = _.bind(function (answer) {
            estimate.loading = false;
            estimate.key = wanted;
            estimate.trigger = params.trigger;
            estimate.answer = answer && answer.code == 1 && _.isNumber(answer.per_day) ? answer : null;
            if (!this.closed) this.render();
        }, this);
        this.model.fetch_team_notification_estimate(params, answered, function () { answered(null); });
    },

    // reader_team.js: "Open the checkup" in a rule's Reach: the Notifications tab by folder, where each rule is a
    // column, with this rule's lit. The person's own choice of layout stays theirs (set_notify_layout).
    open_rule_checkup: function (rule_id) {
        this.notify_view.layout = 'folders';
        this.notify_view.detail = null;
        this.notify_view.lit_rule = rule_id;
        this.switch_to_tab('notifications');
    },

    // reader_team.js: a rule in the Notifications tab's rules list opens its place's editor in the Folders tab: the
    // folder's settings at the Notifications group, or a site's in the first team folder holding it the viewer sees.
    // Stepping back returns to the Notifications tab.
    open_rule_editor: function (folder_id, feed_id, folder_ids) {
        if (feed_id) {
            var listed = _.find(folder_ids || [], function (id) { return !!(this.folders.listing && this.listed_folder(id)); }, this);
            folder_id = _.isUndefined(listed) ? (folder_ids || [])[0] : listed;
        }
        if (!_.isNumber(folder_id)) return;
        this.notify_view.scroll = $('.NB-tab.NB-active', this.$modal).scrollTop();
        this.active_tab = 'folders';
        this.folder_notice = null;
        this.scroll_to_notify = true;
        this.open_folder(folder_id, 'notifications', 0, feed_id || null);
        if (this.folders.stale || !this.folders.listing) this.load_folders();
    },

    open_rule_row: function ($row) {
        var feed_id = parseInt($row.attr('data-feed-id'), 10);
        if (feed_id) {
            var folder_ids = _.map(_.compact(String($row.attr('data-folder-ids') || '').split(',')), function (id) { return parseInt(id, 10); });
            this.open_rule_editor(null, feed_id, folder_ids);
        } else {
            this.open_rule_editor(parseInt($row.attr('data-folder-id'), 10));
        }
    },

    back_to_notifications: function () {
        this.close_folder_panels();
        this.folder_view = null;
        this.scroll_to_notify = false;
        this.active_tab = 'notifications';
        this.scroll_to = this.notify_view.scroll || 0;
        this.render();
        this.load_notifications();
    },

    // =====================
    // = Folders: actions  =
    // =====================

    // reader_team.js: reads the team's folders. A read that was on its way while one of the dialog's own changes
    // went out is dropped, since that change's answer is newer.
    load_folders: function () {
        if (!this.team) return;
        if (this.folders.loading) {
            this.folders.again = true;
            return;
        }
        this.folders.loading = true;
        this.folders.again = false;
        var read = this.folder_changes_sent || 0;
        this.model.fetch_team_folders(this.team.id, _.bind(function (data) {
            this.folders.loading = false;
            if (this.folders.again) {
                this.load_folders();
                return;
            }
            if (read != (this.folder_changes_sent || 0)) return;
            this.folders.error = null;
            this.apply_folder_listing(data);
        }, this), _.bind(function (data) {
            this.folders.loading = false;
            if (this.folders.listing) return;
            this.folders.error = this.failure_message(data);
            this.render();
        }, this));
    },

    listing_of: function (response) {
        return {
            team_id: response.team_id,
            can_edit: response.can_edit,
            members: response.members,
            folders: response.folders
        };
    },

    // reader_team.js: the folders as they are now, from the server. The dialog is drawn again only when they
    // changed, and whatever is being typed stays (capture_drafts).
    apply_folder_listing: function (response) {
        var listing = this.listing_of(response);
        var had_listing = !!this.folders.listing;
        var unchanged = had_listing && JSON.stringify(this.folders.listing) == JSON.stringify(listing);
        this.folders.listing = listing;
        if (had_listing && !unchanged) this.coverage_heard();
        this.folders.stale = false;
        var had_view = !!this.folder_view;
        this.check_open_folder();
        if (!unchanged || had_view != !!this.folder_view) this.render();
    },

    // reader_team.js: a folder whose settings are open and that is no longer listed was deleted, or, for a member,
    // no longer goes to them. The tab goes back to the list and says so.
    check_open_folder: function () {
        var view = this.folder_view;
        if (!view || !this.folders.listing) return;
        var folder = this.listed_folder(view.folder_id);
        if (folder) {
            view.title = folder.title;
            // reader_team.js: a site whose own notifications are open and that left the folder goes back to the
            // folder's settings.
            if (view.site_id && !_.any(folder.sites, function (site) { return site.feed_id === view.site_id; })) delete view.site_id;
            return;
        }
        this.close_folder_panels();
        this.folder_view = null;
        // reader_team.js: a refusal shown in its settings goes with the folder (keys name it second, as
        // "audience:8" or "site:8:412").
        var gone = view.folder_id === null ? 'root' : String(view.folder_id);
        _.each(_.keys(this.errors), function (key) {
            if (key.split(':')[1] === gone) delete this.errors[key];
        }, this);
        this.folder_notice = { title: view.title || null, can_edit: this.folders.listing.can_edit };
        this.scroll_to = view.from == 'list' ? this.folder_list_scroll || 0 : 0;
    },

    // reader_team.js: a question or panel open in a folder's settings closes with them. The Members tab's own
    // questions (leave, remove:<user_id>) are left as they are.
    close_folder_panels: function () {
        if (/^(audience|read_mode|folder_delete|remove:site|rule_remove):/.test(this.confirming || '')) this.confirming = null;
        this.audience_change = null;
        this.read_mode_change = null;
        this.site_panel = null;
        this.rule_drafts = {};
        this.set_icon_panel(null);
    },

    set_icon_panel: function (folder_key) {
        if (this.icon_panel != folder_key && this.$icon_editor) {
            this.$icon_editor.remove();
            this.$icon_editor = null;
        }
        this.icon_panel = folder_key;
    },

    // reader_team.js: a folder's settings open in the Folders tab. from is where they were opened from, which
    // stepping back returns to: "list" for the tab's own list, "reader" for the feed list's menus, "coverage" for
    // the Coverage tab, "notifications" for the Notifications tab's rules. site_id opens one of its sites' own
    // notifications (make_site_rule_settings). The notification rules are read again each time, for the
    // Notifications group.
    open_folder: function (folder_id, from, list_scroll, site_id) {
        this.close_folder_panels();
        this.new_folder_open = false;
        this.folder_notice = null;
        this.folder_view = { folder_id: folder_id, from: from || 'list' };
        if (site_id) this.folder_view.site_id = site_id;
        var folder = this.listed_folder(folder_id);
        if (folder) this.folder_view.title = folder.title;
        if (this.folder_view.from == 'list') this.folder_list_scroll = list_scroll || 0;
        this.scroll_to = 0;
        this.focus_after_render = site_id ? 'site-crumb-folder' : 'folders-back';
        this.render();
        this.load_notifications();
    },

    // reader_team.js: back to the list from a folder's settings, where the list was left, with the folder's row
    // lit once. Opened from the reader, there was no list to leave, so the row is brought into view.
    show_folder_list: function () {
        var view = this.folder_view;
        if (!view) return;
        this.close_folder_panels();
        this.folder_view = null;
        this.light_folder = view.folder_id === null ? 'root' : String(view.folder_id);
        this.scroll_to = view.from == 'list' ? this.folder_list_scroll || 0 : 0;
        this.scroll_folder_into_view = view.from != 'list';
        this.focus_after_render = 'folder-row:' + this.light_folder;
        this.render();
    },

    // reader_team.js: Esc steps up one level: a question or a panel open in place, then a folder's settings, which
    // go back to the list or, when opened from the reader, straight back to the reader, then the dialog itself.
    step_back: function () {
        if (this.security_step_back()) return;
        if (this.confirming || this.audience_change || this.read_mode_change) {
            this.confirming = null;
            this.audience_change = null;
            this.read_mode_change = null;
            this.render();
            return;
        }
        if (this.active_tab == 'members' && this.personal_email_view.editing) {
            this.edit_personal_email(false);
            return;
        }
        if (this.site_panel || this.icon_panel || this.new_folder_open) {
            this.site_panel = null;
            this.set_icon_panel(null);
            this.new_folder_open = false;
            this.render();
            return;
        }
        if (this.active_tab == 'folders' && this.folder_view) {
            // reader_team.js: a site's own notifications step back to its folder's settings first.
            if (this.folder_view.site_id) {
                this.close_site_rule();
                return;
            }
            if (this.folder_view.from == 'reader') {
                this.close();
                return;
            }
            if (this.folder_view.from == 'coverage') {
                this.back_to_coverage();
                return;
            }
            if (this.folder_view.from == 'notifications') {
                this.back_to_notifications();
                return;
            }
            this.show_folder_list();
            return;
        }
        if (this.active_tab == 'coverage' && (this.coverage_view.picker !== null || this.coverage_view.person_picker !== null)) {
            this.close_coverage_pickers();
            this.render();
            return;
        }
        // reader_team.js: in Notifications, a channel's sheet or the row being changed closes first, then the keyword
        // alert editor, then a teammate's details, then the test sheet.
        if (this.active_tab == 'notifications' && this.channel_view && (this.channel_view.sheet || this.channel_view.editing)) {
            this.close_channel_sheet();
            return;
        }
        if (this.active_tab == 'notifications' && this.alert_view && this.alert_view.keyword_editor) {
            this.close_keyword_alert_editor();
            return;
        }
        if (this.active_tab == 'notifications' && this.notify_view.detail) {
            this.close_notify_detail();
            return;
        }
        if (this.active_tab == 'notifications' && this.notify_test) {
            this.close_notify_test();
            return;
        }
        if (this.active_tab == 'digests' && this.digest_view) {
            if (this.digest_view.preview) {
                this.close_digest_preview();
                return;
            }
            if (this.digest_view.digest_editor) {
                this.close_digest_editor();
                return;
            }
            if (this.digest_view.stats_digest_id) {
                this.close_digest_stats();
                return;
            }
        }
        this.close();
    },

    // reader_team.js: a teammate changed the team's folders (reader.js hears reload:feeds, which the server sends
    // to everyone who sees a changed folder). The open tab reads them again; a tab not open reads them when shown.
    // While one of the dialog's own changes is out, its answer may be from before the teammate's change, so the
    // folders are read again once every change is in (settle_folder_changes), whichever tab is showing.
    folders_changed: function () {
        if (this.closed || !this.team) return;
        // reader_team.js: reload:feeds also comes when the owner or a manager lets members edit the team's folders or
        // stops them (apps/team/models.py Team.set_members_edit_folders), so the team is read again too, once any
        // change of the dialog's own is in (settle_changes): the switch shows the new choice, and the Folders tab and
        // Coverage follow what the viewer may now change (take_team).
        this.changes_overlapped = true;
        this.settle_changes();
        if (this.folder_changes_out) {
            this.folder_changes_overlapped = true;
            return;
        }
        this.folders.stale = true;
        // reader_team.js: Coverage shows the folders too, and is read again only when they did change
        // (apply_folder_listing), so the reload:feeds its own assignment sends doesn't read it again.
        if (this.active_tab != 'folders' && this.active_tab != 'coverage') return;
        this.load_folders();
    },

    // reader_team.js: sends one change to the team's folders (apps/team/urls.py folders/*) and draws the tab again
    // from the folders the server answers with. key names the control, which shows its own refusal and stays
    // disabled while its change is out; options.pending is what it shows meanwhile, and a refusal puts it back to
    // the saved value. As with act, only the answer to the newest change is drawn, and the folders are read again
    // once every change is in when two were out together. The feed list is told to read the team's folders again
    // once all of them are in, and leaves reload:feeds to that until then.
    folder_act: function (key, action, data, options) {
        options = options || {};
        if (this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        if (_.has(options, 'pending')) this.pending[key] = options.pending;
        this.set_status('saving', options.saving_message);
        this.render();

        var sent = this.folder_changes_sent = (this.folder_changes_sent || 0) + 1;
        this.folder_changes_out = (this.folder_changes_out || 0) + 1;
        if (this.folder_changes_out > 1) this.folder_changes_overlapped = true;
        this.hold_feed_list(true);

        var params = _.extend({ team_id: this.team.id }, data);
        var answered = _.bind(function (response) {
            delete this.busy[key];
            delete this.pending[key];
            this.folder_changes_out -= 1;
            if (!response || (_.isNumber(response.code) && response.code < 0) || !response.folders) {
                this.fail(key, response, options);
                this.reread_after_not_found(response);
                this.settle_folder_changes();
                return;
            }
            if (sent == this.folder_changes_sent) this.folders.listing = this.listing_of(response);
            this.folders.stale = false;
            this.activity.stale = true;
            this.feed_list_stale = true;
            if (options.success) options.success.call(this, response);
            this.check_open_folder();
            this.set_status('saved', options.saved_message);
            this.render();
            this.settle_folder_changes();
        }, this);
        var refused = _.bind(function (response) {
            delete this.busy[key];
            delete this.pending[key];
            this.folder_changes_out -= 1;
            this.fail(key, response, options);
            this.reread_after_not_found(response);
            this.settle_folder_changes();
        }, this);
        if (options.request) {
            options.request.call(this, params, answered, refused);
        } else {
            this.model.team_folder_action(action, params, answered, refused);
        }
    },

    // reader_team.js: a change to a folder the viewer no longer reaches, because a teammate deleted it or stopped
    // giving it to them, is refused as not found, as a folder that never was (apps/team/folders.py FolderReach). The
    // folders and the feed list are read again once every change is in, so a folder no longer theirs leaves both,
    // and the tab says so calmly (check_open_folder); one still there keeps the server's own words under the
    // control. "Managed by your team", for a change that would reach a folder they don't see, reads nothing again.
    reread_after_not_found: function (response) {
        if (!response || response.reason != 'not_found') return;
        this.folders.stale = true;
        this.folder_changes_overlapped = true;
        this.feed_list_stale = true;
    },

    settle_folder_changes: function () {
        if (this.folder_changes_out) return;
        if (this.coverage && this.coverage.after_changes) {
            this.coverage.after_changes = false;
            this.load_coverage();
        }
        this.hold_feed_list(false);
        if (!this.folder_changes_overlapped) return;
        this.folder_changes_overlapped = false;
        var read = this.folder_changes_sent;
        this.model.fetch_team_folders(this.team.id, _.bind(function (data) {
            if (read != this.folder_changes_sent) {
                this.folder_changes_overlapped = true;
                this.settle_folder_changes();
                return;
            }
            this.apply_folder_listing(data);
        }, this), function () {});
    },

    // reader_team.js: while the dialog's own folder changes are out, the feed list doesn't reload for the
    // reload:feeds each one sends (reader.js), and it reads the team's folders once when the last is in.
    hold_feed_list: function (holding) {
        var reader = NEWSBLUR.reader;
        if (!reader || !reader.flags) return;
        reader.flags.reloading_feeds = holding;
        if (!holding && this.feed_list_stale) {
            this.feed_list_stale = false;
            NEWSBLUR.assets.load_feeds();
        }
    },

    create_folder: function () {
        var title = $.trim($('.NB-team-new-folder-input', this.$modal).val() || '');
        if (!title) {
            this.errors.new_folder = gettext('Give the folder a name.');
            this.set_status('error');
            this.render();
            return;
        }
        this.folder_act('new_folder', 'create', { title: title }, {
            saved_message: gettext('Folder made'),
            success: function (response) {
                this.new_folder_open = false;
                this.forget_draft('new_folder');
                this.close_folder_panels();
                this.folder_view = { folder_id: response.folder_id, from: 'list', title: title };
                this.folder_list_scroll = $('.NB-tab.NB-active', this.$modal).scrollTop();
                this.scroll_to = 0;
                this.focus_after_render = 'folders-back';
            }
        });
    },

    rename_folder: function (folder, title) {
        var key = 'folder_title:' + folder.id;
        title = $.trim(title);
        if (title == folder.title) {
            delete this.errors[key];
            return;
        }
        if (!title) {
            this.errors[key] = gettext('Give the folder a name.');
            this.set_status('error');
            this.render();
            return;
        }
        // reader_team.js: a name saved as the settings close (the click that ended the edit went back to the list)
        // leaves no draft behind to fill the field the next time they open.
        this.folder_act(key, 'rename', { folder_id: folder.id, title: title }, {
            success: function () { this.forget_draft(key, title); }
        });
    },

    move_folder: function (folder, parent_id) {
        if (parent_id === folder.parent_id) return;
        var data = _.extend({ folder_id: folder.id }, this.folder_params(this.listed_folder(parent_id), 'parent_id'));
        this.folder_act('folder_parent:' + folder.id, 'move', data, { pending: parent_id });
    },

    // reader_team.js: a new audience is sent at once unless it would take the folder from someone assigned to it,
    // which is asked about first (make_audience_confirm).
    // reader_team.js: a new audience is asked about first when it ends assignments, or when it leaves out the member
    // making it, who would lose the folder at once (leaves_viewer_out).
    request_audience: function (folder, audience) {
        var lost = NEWSBLUR.ReaderTeam.assignments_lost(this.folders.listing, folder.id, audience);
        var viewer = { user_id: NEWSBLUR.Globals.user_id, role: this.team.role };
        var leaves_you = NEWSBLUR.ReaderTeam.leaves_viewer_out(this.folders.listing, folder.id, audience, viewer);
        if (lost.length || leaves_you) {
            this.confirming = 'audience:' + this.folder_key(folder);
            this.audience_change = { folder_id: folder.id, audience: audience, lost: lost, leaves_you: leaves_you };
            this.render();
            return;
        }
        this.save_audience(folder, audience);
    },

    save_audience: function (folder, audience) {
        this.confirming = null;
        this.audience_change = null;
        this.folder_act('audience:' + this.folder_key(folder), 'audience', {
            folder_id: folder.id,
            audience: audience == 'everyone' ? 'everyone' : 'chosen',
            user_ids: audience == 'everyone' ? [] : audience
        }, { pending: audience });
    },

    // reader_team.js: picking chosen teammates starts from everyone who can get the folder now, so nobody loses it
    // until a chip is cleared.
    choose_audience: function (folder, gets) {
        var key = 'audience:' + this.folder_key(folder);
        var current = this.shown(key, folder.audience);
        if (gets == 'everyone') {
            if (current != 'everyone') this.request_audience(folder, 'everyone');
            return;
        }
        if (current != 'everyone') return;
        var parent_audience = folder.parent_id === null ? 'everyone' :
            NEWSBLUR.ReaderTeam.effective_audience(this.folders.listing, folder.parent_id);
        var user_ids = parent_audience == 'everyone' ? _.pluck(this.folders.listing.members, 'user_id') : parent_audience;
        this.request_audience(folder, _.sortBy(user_ids, _.identity));
    },

    // reader_team.js: a read mode card picked asks first, under the cards (make_read_mode_confirm). A pick while a
    // switch is out waits for it, and the mode already chosen asks nothing.
    choose_read_mode: function (folder, read_mode) {
        var key = 'read_mode:' + this.folder_key(folder);
        if (!NEWSBLUR.ReaderTeam.folder_controls(this.folders.listing, folder, this.team.status).editable) return;
        if (this.busy[key] || read_mode == this.shown(key, folder.read_mode || 'shared')) return;
        this.confirming = key;
        this.read_mode_change = { folder_id: folder.id, read_mode: read_mode };
        delete this.errors[key];
        this.render();
    },

    // reader_team.js: the switch, once agreed to (apps/team/views.py folder_read_mode), sent with the folder's id, or
    // none for the top level folder. The card shows at once; a refusal or no answer puts the saved card back with the
    // reason under the cards. The answer's listing redraws the folder.
    save_read_mode: function (folder, read_mode) {
        this.confirming = null;
        this.read_mode_change = null;
        this.folder_act('read_mode:' + this.folder_key(folder), 'read_mode',
            _.extend(this.folder_params(folder, 'folder_id'), { read_mode: read_mode }), { pending: read_mode });
    },

    toggle_audience_person: function (folder, user_id) {
        var key = 'audience:' + this.folder_key(folder);
        var current = this.shown(key, folder.audience);
        if (current == 'everyone' || this.busy[key]) return;
        var audience = _.contains(current, user_id) ? _.without(current, user_id) : _.sortBy(current.concat([user_id]), _.identity);
        this.request_audience(folder, audience);
    },

    toggle_assignee: function (folder, user_id) {
        var key = 'assignees:' + this.folder_key(folder);
        if (this.busy[key]) return;
        var current = this.shown(key, folder.assignees);
        var assignees = _.contains(current, user_id) ? _.without(current, user_id) : current.concat([user_id]);
        this.folder_act(key, 'assignees', _.extend(this.folder_params(folder, 'folder_id'), { user_ids: assignees }), {
            pending: assignees
        });
    },

    save_folder_icon: function (folder, icon) {
        var key = 'folder_icon:' + this.folder_key(folder);
        this.folder_act(key, 'icon', _.extend(this.folder_params(folder, 'folder_id'), {
            icon_type: icon ? icon.icon_type : 'none',
            icon_data: icon ? icon.icon_data : '',
            icon_color: icon && icon.icon_color ? icon.icon_color : '',
            icon_set: icon && icon.icon_set ? icon.icon_set : 'lucide'
        }), { pending: icon });
    },

    // reader_team.js: the icon picker's choices (common/icon_picker.js), applied the way the reader's own folder
    // settings apply them (reader_feed_exception.js select_preset_icon, select_emoji_icon, select_icon_color).
    pick_folder_icon: function (folder, choice) {
        var current = this.shown('folder_icon:' + this.folder_key(folder), folder.icon) || {};
        var color = current.icon_color || '#000000';
        var icon;
        if (choice.preset) {
            icon = { icon_type: 'preset', icon_data: choice.preset, icon_set: choice.icon_set || 'lucide', icon_color: color };
        } else if (choice.emoji) {
            icon = { icon_type: 'emoji', icon_data: choice.emoji, icon_color: color };
        } else if (choice.color) {
            icon = current.icon_type && current.icon_type != 'none' ?
                _.extend({}, current, { icon_color: choice.color }) :
                { icon_type: 'preset', icon_data: 'folder-open', icon_set: 'lucide', icon_color: choice.color };
        }
        if (icon) this.save_folder_icon(folder, icon);
    },

    // reader_team.js: an image for the icon is checked and sent as the reader's own upload does it
    // (reader_feed_exception.js handle_icon_upload), an SVG drawn into a PNG first.
    upload_folder_icon: function (folder, file) {
        var key = 'folder_icon:' + this.folder_key(folder);
        if (!file) return;
        if (!file.type.match(/^image\/(png|jpeg|gif|webp|svg\+xml)$/)) {
            this.errors[key] = gettext('Please select a valid image file (PNG, JPG, GIF, SVG, or WebP)');
            this.render();
            return;
        }
        if (file.size > 5 * 1024 * 1024) {
            this.errors[key] = gettext('Image must be smaller than 5MB');
            this.render();
            return;
        }
        var send = _.bind(function (image) {
            this.folder_act(key, 'icon', {}, {
                request: function (params, answered, refused) {
                    this.model.upload_team_folder_icon(this.team.id, folder.id, image, answered, refused);
                }
            });
        }, this);
        if (file.type != 'image/svg+xml') {
            send(file);
            return;
        }
        var reader = new FileReader();
        reader.onload = _.bind(function (e) {
            var img = new Image();
            img.onload = function () {
                var canvas = document.createElement('canvas');
                canvas.width = 128;
                canvas.height = 128;
                var scale = Math.min(128 / img.width, 128 / img.height);
                canvas.getContext('2d').drawImage(img, (128 - img.width * scale) / 2, (128 - img.height * scale) / 2, img.width * scale, img.height * scale);
                canvas.toBlob(function (blob) {
                    send(new File([blob], 'icon.png', { type: 'image/png' }));
                }, 'image/png');
            };
            img.onerror = _.bind(function () {
                this.errors[key] = gettext('Failed to load SVG image');
                this.render();
            }, this);
            img.src = e.target.result;
        }, this);
        reader.readAsDataURL(file);
    },

    add_folder_site: function (folder, address) {
        var key = 'add_site:' + this.folder_key(folder);
        address = $.trim(address || '');
        if (!address) {
            this.errors[key] = gettext('Type a site\'s address, or a name to search for.');
            this.set_status('error');
            this.render();
            return;
        }
        this.folder_act(key, 'add_site', _.extend(this.folder_params(folder, 'folder_id'), { url: address }), {
            saving_message: gettext('Adding...'),
            saved_message: gettext('Site added'),
            success: function (response) {
                this.forget_draft(key, address);
                this.light_site = response.feed_id;
            }
        });
    },

    remove_folder_site: function (folder, feed_id) {
        var key = 'site:' + this.folder_key(folder) + ':' + feed_id;
        this.folder_act(key, 'remove_site', _.extend(this.folder_params(folder, 'folder_id'), { feed_id: feed_id }), {
            saved_message: gettext('Site removed'),
            success: function () {
                this.confirming = null;
                this.forget_unplaced_site_rules();
            }
        });
    },

    move_folder_site: function (folder, feed_id, to_folder_id) {
        var key = 'site:' + this.folder_key(folder) + ':' + feed_id;
        var to = this.listed_folder(to_folder_id);
        var data = _.extend({ feed_id: feed_id }, this.folder_params(folder, 'from_folder_id'), this.folder_params(to, 'to_folder_id'));
        this.folder_act(key, 'move_site', data, {
            saved_message: gettext('Site moved'),
            success: function () {
                this.site_panel = null;
                this.forget_unplaced_site_rules();
            }
        });
    },

    // reader_team.js: a site's own notification rule goes with it when it leaves the last team folder holding it
    // (contract section 8, "A rule whose folder or site changes"). After the dialog's own change takes a site out of
    // every folder the viewer gets, its rule leaves the page at once, and the rules are read again.
    forget_unplaced_site_rules: function () {
        var listing = this.notify.listing;
        if (!listing || !this.folders.listing) return;
        var placed = {};
        _.each(this.folders.listing.folders, function (each) {
            _.each(each.sites, function (site) { placed[site.feed_id] = true; });
        });
        var kept = _.filter(listing.rules, function (rule) { return rule.place.kind != 'site' || placed[rule.place.feed_id]; });
        if (kept.length == listing.rules.length) return;
        this.notify.listing = _.extend({}, listing, { rules: kept });
        if (this.model.forget_team_notify_summary) this.model.forget_team_notify_summary();
        // reader_team.js: a read of the rules already out may still list it.
        this.notify_changes = (this.notify_changes || 0) + 1;
        this.load_notifications();
    },

    delete_folder: function (folder) {
        this.folder_act('folder_delete:' + folder.id, 'delete', { folder_id: folder.id }, {
            saved_message: gettext('Folder deleted'),
            success: function () {
                this.forget_unplaced_site_rules();
                this.confirming = null;
                var view = this.folder_view;
                this.folder_view = null;
                this.scroll_to = view && view.from == 'list' ? this.folder_list_scroll || 0 : 0;
                this.focus_after_render = 'new-folder';
            }
        });
    },

    // reader_team.js: after each drawing, what the drawing can't do on its own: light the row going back lands on,
    // bring it into view, put the icon picker back, and hook up the site search.
    after_render: function ($tab) {
        this.place_icon_editor();
        this.setup_site_search();
        if (this.active_tab == 'coverage') this.setup_coverage_grid($tab);
        if (this.active_tab == 'notifications') this.show_notify_opened($tab);
        if (this.active_tab == 'digests' && this.scroll_digests_to) {
            var $digest_target = $(this.scroll_digests_to, $tab);
            this.scroll_digests_to = null;
            if ($digest_target.length && $digest_target[0].scrollIntoView) {
                $digest_target[0].scrollIntoView({ block: 'nearest' });
            }
        }
        if (this.active_tab != 'folders') return;
        this.want_rule_estimate();
        if (this.scroll_to_notify && this.folder_view && this.notify.listing && this.on_screen) {
            // reader_team.js: opened with notify, from the Notifications tab's rules or from what a folder's
            // notifications send in the list, the settings land on the Notifications group, under the breadcrumb
            // that stays at the top.
            var $notify = $('.NB-team-notify-group', $tab);
            if ($notify.length) {
                this.scroll_to_notify = false;
                var top = $('.NB-team-crumbs', $tab).outerHeight() || 0;
                $tab.scrollTop(Math.max(0, $notify.position().top + $tab.scrollTop() - top - 12));
            }
        }
        if (this.scroll_to_assigned) {
            // reader_team.js: the callout's links land on who is assigned, under the breadcrumb that stays at the top.
            this.scroll_to_assigned = false;
            var $assigned = $('.NB-team-folder-assigned-row', $tab);
            if ($assigned.length) {
                var crumbs = $('.NB-team-crumbs', $tab).outerHeight() || 0;
                $tab.scrollTop(Math.max(0, $assigned.position().top + $tab.scrollTop() - crumbs - 12));
            }
        }
        if (this.light_folder) {
            var $row = $('.NB-team-folder-row[data-folder-key="' + this.light_folder + '"]', $tab);
            if ($row.length) {
                if (this.scroll_folder_into_view) {
                    $tab.scrollTop(Math.max(0, $row.position().top + $tab.scrollTop() - $tab.height() / 3));
                }
                $row.addClass('NB-team-row-focus');
            }
            this.light_folder = null;
            this.scroll_folder_into_view = false;
        }
        if (this.light_site) {
            var $site = $('.NB-team-site-new', $tab);
            if ($site.length && $site[0].scrollIntoView) $site[0].scrollIntoView({ block: 'nearest' });
            $site.addClass('NB-team-row-focus');
            this.light_site = null;
        }
    },

    // reader_team.js: the icon picker is made once while it is open and carried through each redraw, so a search
    // typed in it and where it was scrolled stay.
    place_icon_editor: function () {
        var $slot = $('.NB-team-icon-editor-slot', this.$modal);
        var folder = this.folder_view && this.listed_folder(this.folder_view.folder_id);
        if (!$slot.length || !folder) return;
        if (!this.$icon_editor) {
            this.$icon_editor = NEWSBLUR.IconPicker.make_icon_editor({ include_upload: true });
            this.icon_editor_scroll = 0;
        }
        $slot.replaceWith(this.$icon_editor);
        this.$icon_editor.scrollTop(this.icon_editor_scroll || 0);
        var icon = this.shown('folder_icon:' + this.folder_key(folder), folder.icon) || {};
        var $editor = this.$icon_editor;
        $('.NB-folder-icon-preset, .NB-folder-icon-emoji-option, .NB-folder-icon-color', $editor).removeClass('NB-active');
        if (icon.icon_type == 'preset') {
            $(icon.icon_set == 'heroicons-solid' ?
                '.NB-folder-icon-preset[data-icon="' + icon.icon_data + '"][data-icon-set="heroicons-solid"]' :
                '.NB-folder-icon-preset[data-icon="' + icon.icon_data + '"]:not([data-icon-set])', $editor).addClass('NB-active');
        } else if (icon.icon_type == 'emoji') {
            $('.NB-folder-icon-emoji-option', $editor).filter(function () {
                return $(this).data('emoji') === icon.icon_data;
            }).addClass('NB-active');
        }
        var color = icon.icon_color || '#000000';
        $('.NB-folder-icon-color[data-color="' + color + '"]', $editor).addClass('NB-active');
        NEWSBLUR.IconPicker.update_icon_grid_colors($editor, color);
        $editor.toggleClass('NB-busy', !!this.busy['folder_icon:' + this.folder_key(folder)]);
    },

    detach_icon_editor: function () {
        if (!this.$icon_editor) return;
        this.icon_editor_scroll = this.$icon_editor.scrollTop();
        this.$icon_editor.detach();
    },

    // reader_team.js: the add site field suggests sites by name as the reader's own add site field does
    // (reader_add_feed.js setup_autocomplete), and picking one adds it.
    setup_site_search: function () {
        var $input = $('.NB-team-site-add-input', this.$modal);
        if (!$input.length || !$input.autocomplete) return;
        var self = this;
        $input.autocomplete({
            minLength: 2,
            delay: 250,
            appendTo: $input.closest('.NB-team-site-add'),
            position: { my: 'left top+4', at: 'left bottom', collision: 'flip' },
            source: function (request, response) {
                $.getJSON('/discover/autocomplete', { term: request.term })
                    .done(function (data) { response((data || []).slice(0, 8)); })
                    .fail(function () { response([]); });
            },
            select: function (e, ui) {
                var folder = self.folder_view && self.listed_folder(self.folder_view.folder_id);
                $input.val(ui.item.value);
                if (folder) self.add_folder_site(folder, ui.item.value);
                return false;
            },
            focus: function () { return false; }
        }).data('ui-autocomplete')._renderItem = function (ul, item) {
            return $.make('li', { className: 'NB-team-site-suggestion' }, [
                $.make('a', [
                    $.favicon_el(item.id, { image_class: 'NB-team-site-favicon' }),
                    $.make('span', { className: 'NB-team-site-suggestion-text' }, [
                        $.make('span', { className: 'NB-team-site-suggestion-title', dir: 'auto' }).text(item.label || item.value),
                        $.make('span', { className: 'NB-team-site-suggestion-address', dir: 'ltr' }).text(item.value)
                    ])
                ])
            ]).data('ui-autocomplete-item', item).appendTo(ul);
        };
    },

    // =================
    // = Coverage tab  =
    // =================

    // reader_team.js: who keeps up with each team folder the viewer sees, as a grid of teammates against folders or
    // as a list by folder or by person, from one answer (apps/team/coverage.py team_coverage). Every teammate sees
    // all of it; the owner and managers assign in place and choose when a folder is called out. The rules are in
    // common/team_coverage.js.
    make_coverage_tab: function () {
        var coverage = this.coverage;
        if (!coverage.data) {
            if (coverage.error) {
                return [this.make_notice('error', [
                    $.make('div', { className: 'NB-team-notice-text' }).text(coverage.error),
                    $.make('div', { className: 'NB-team-notice-buttons' }, [
                        this.make_button('NB-team-coverage-retry', gettext('Try again'))
                    ])
                ])];
            }
            return [$.make('div', { className: 'NB-team-folders-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ])];
        }
        var data = coverage.data;
        var fresh = this.coverage_fresh();
        this.coverage_drawn_fresh = JSON.stringify(fresh);
        var unread_view = this.coverage_unread_view();
        var view = this.coverage_view;
        var columns = NEWSBLUR.team_coverage.columns(data);
        var main;
        if (!columns.length) {
            main = this.make_coverage_empty();
        } else if (view.layout == 'grid') {
            main = this.make_coverage_grid(data, columns, fresh, unread_view);
        } else if (view.view == 'person') {
            main = this.make_coverage_people(data, columns, fresh, unread_view);
        } else {
            main = this.make_coverage_folders(data, columns, fresh, unread_view);
        }
        return _.compact([
            this.make_coverage_top(data, !!columns.length),
            coverage.error && this.make_notice('error', [
                $.make('div', { className: 'NB-team-notice-text' }).text(coverage.error),
                $.make('div', { className: 'NB-team-notice-buttons' }, [
                    this.make_button('NB-team-coverage-retry', gettext('Try again'))
                ])
            ]),
            columns.length && this.make_coverage_needs(data),
            main,
            this.make_coverage_days(data)
        ]);
    },

    // reader_team.js: each folder's counts from the reader's feed list where it covers the folder
    // (common/team_coverage.js fresh_counts), since the server's are the owner's stored counts and can lag a read.
    coverage_fresh: function () {
        var assets = NEWSBLUR.assets;
        return NEWSBLUR.team_coverage.fresh_counts(this.coverage.data, function (feed_id) {
            var feed = assets.get_feed(feed_id);
            if (!feed) return null;
            var counts = feed.unread_counts();
            return { ps: counts.ps, nt: counts.nt, ng: counts.ng, active: feed.get('active') };
        });
    },

    // reader_team.js: a folder's own icon in Coverage's list, from the folder listing when the dialog has it (the
    // Folders tab read it), or else as the reader's feed list draws the team folder, by its place under the team's
    // top level folder. Coverage reads only its own answer, which names no icon.
    coverage_folder_icon: function (folder) {
        var listed = this.folders.listing && NEWSBLUR.team_coverage.listed_folder(this.folders.listing, folder.id);
        if (listed) return listed.icon;
        var assets = NEWSBLUR.assets;
        if (!assets.get_folder_icon || !assets.team_root_title || !_.isArray(folder.path)) return null;
        return assets.get_folder_icon([assets.team_root_title()].concat(folder.path).join(' - '));
    },

    // reader_team.js: what "still to read" counts, the reader's unread view as the feed list counts it.
    coverage_unread_view: function () {
        return NEWSBLUR.reader && NEWSBLUR.reader.get_unread_view_name ? NEWSBLUR.reader.get_unread_view_name() : 'neutral';
    },

    // reader_team.js: a read mode's name in Coverage, translated as a read mode as the folder's cards translate it
    // (make_folder_read_mode_group).
    coverage_mode_name: function (read_mode) {
        var names = { shared: pgettext('read mode', 'Shared'), receipts: pgettext('read mode', 'Read receipts'), personal: pgettext('read mode', 'Personal') };
        return names[read_mode] || names.shared;
    },

    coverage_mode_glyph: function (read_mode) {
        return { receipts: 'receipts', personal: 'personal' }[read_mode] || 'shared';
    },

    make_coverage_top: function (data, has_folders) {
        var view = this.coverage_view;
        var segmented = function (class_name, label, choices, current) {
            return $.make('div', { className: 'NB-team-segmented ' + class_name, role: 'group', 'aria-label': label }, _.map(choices, function (choice) {
                return $.make('button', {
                    type: 'button',
                    className: choice.class_name + (choice.value == current ? ' NB-active' : ''),
                    'data-value': choice.value,
                    'aria-pressed': choice.value == current ? 'true' : 'false'
                }, _.compact([choice.glyph && $.make('span', { className: 'NB-team-icon NB-team-icon-' + choice.glyph, 'aria-hidden': 'true' }), choice.title]));
            }));
        };
        var editors = _.compact(_.map(data.stale_days_editors, function (user_id) {
            var person = NEWSBLUR.team_coverage.person_by_id(data, user_id);
            return person && person.username;
        }));
        return $.make('div', { className: 'NB-team-coverage-top' }, [
            $.make('div', { className: 'NB-team-coverage-switches' }, _.compact([
                has_folders && segmented('NB-team-layout-switch', gettext('Show coverage as'), [
                    { class_name: 'NB-team-coverage-layout', value: 'grid', glyph: 'grid', title: gettext('Grid') },
                    { class_name: 'NB-team-coverage-layout', value: 'list', glyph: 'list', title: gettext('List') }
                ], view.layout),
                has_folders && view.layout == 'list' && segmented('NB-team-view-switch', gettext('List by'), [
                    { class_name: 'NB-team-coverage-view', value: 'folder', title: gettext('By folder') },
                    { class_name: 'NB-team-coverage-view', value: 'person', title: gettext('By person') }
                ], view.view)
            ])),
            $.make('div', { className: 'NB-team-coverage-asof' }, _.compact([
                !data.can_edit && editors.length && $.make('span', { dir: 'auto' }).text(interpolate(ngettext('Only %(names)s changes who is assigned.',
                    'Only %(names)s change who is assigned.', editors.length), { names: this.list_names(editors) }, true) + ' '),
                $.make('span').text(interpolate(gettext('As of %(time)s'), { time: this.format_moment(new Date(data.as_of * 1000)) }, true))
            ]))
        ]);
    },

    // reader_team.js: one calm callout over the grid or list naming each folder that needs someone and why
    // (common/team_coverage.js needs). The owner and managers get a link into the folder's settings, landing on who
    // is assigned; a member reads it.
    make_coverage_needs: function (data) {
        var rules = NEWSBLUR.team_coverage;
        var needs = rules.needs(data);
        var language = document.documentElement.lang || 'en';
        if (!needs.length) {
            return $.make('div', { className: 'NB-team-coverage-allclear', role: 'status' }, [
                this.make_glyph('check'),
                $.make('span').text(rules.all_clear(data))
            ]);
        }
        var actions = rules.controls(data).callout_actions;
        return this.make_notice('warning NB-team-coverage-needs', [
            $.make('div', { className: 'NB-team-notice-title' }).text(rules.callout_title(needs.length)),
            $.make('ul', { className: 'NB-team-coverage-needs-list' }, _.map(needs, function (need) {
                var sentences = _.map(rules.need_sentences(data, need, language), function (sentence) {
                    return $.make('span', this.make_sentence(sentence.message, sentence.values, ['folder']));
                }, this);
                return $.make('li', _.compact([
                    this.make_glyph(need.unassigned ? 'nobody' : 'clock'),
                    $.make('span', { className: 'NB-team-coverage-need-text' }, _.flatten(_.map(sentences, function ($sentence, i) {
                        return i ? [' ', $sentence] : [$sentence];
                    }), true)),
                    actions && this.make_link_button('NB-team-coverage-need-open', need.action == 'assign' ?
                        gettext('Assign someone') : gettext('Change who is assigned')).attr('data-folder-id', need.folder.id)
                ]));
            }, this))
        ]);
    },

    make_coverage_empty: function () {
        return $.make('div', { className: 'NB-team-folders-empty NB-team-coverage-empty' }, [
            $.make('div', { className: 'NB-team-folders-empty-icon' }, [this.make_glyph('folder')]),
            $.make('div', { className: 'NB-team-folders-empty-title' }, gettext('No team folders yet')),
            $.make('div', { className: 'NB-team-folders-empty-text' },
                gettext('Coverage shows who keeps up with each team folder, how much is still to read and who read it last, once the team has some.')),
            $.make('div', { className: 'NB-team-folders-empty-buttons' }, [
                this.make_button('NB-team-coverage-to-folders', gettext('Go to Folders'))
            ])
        ]);
    },

    // reader_team.js: the key under the grid and the list, saying what a count means in each read mode the folders
    // use: one count for the team in shared folders, each assignee's own in read receipts ones, and in a personal
    // folder, whose reading is each teammate's own, only who is assigned (common/team_coverage.js legend). A count
    // that waits for an assignee's next visit is drawn in italics, and the key says so when one is drawn.
    make_coverage_legend: function (columns) {
        var rules = NEWSBLUR.team_coverage;
        var texts = {
            team: gettext('one unread count for the team, the same for everyone.'),
            each: gettext('each assignee\'s own unread count, and when they last read.')
        };
        var assigned_only = {
            personal: gettext('reading is each teammate\'s own and isn\'t shown, only who is assigned.'),
            other: gettext('only who is assigned.')
        };
        var labels = { shared: gettext('Shared:'), receipts: gettext('Read receipts:'), personal: gettext('Personal:') };
        var lines = _.map(rules.legend(columns), function (line) {
            return $.make('span', [
                this.make_glyph(this.coverage_mode_glyph(line.mode)),
                $.make('b', labels[line.mode] || labels.shared),
                ' ',
                texts[line.shows] || assigned_only[line.mode] || assigned_only.other
            ]);
        }, this);
        if (rules.has_pending(columns)) {
            lines.push($.make('span', { className: 'NB-team-coverage-legend-pending' },
                gettext('A count in italics is from that teammate\'s last visit, so newer stories may not be in it yet.')));
        }
        return $.make('div', { className: 'NB-team-coverage-legend' }, lines);
    },

    // reader_team.js: what Coverage says of one assignee's backlog in a read receipts folder, in full, for the tip on
    // their count in the grid and by person (common/team_coverage.js backlog_view).
    coverage_backlog_tip: function (data, person, shown) {
        var values = { username: person.username, count: shown.count };
        // reader_team.js: caught up is the server's word, which leaves out hidden stories, so in the unread view that
        // counts them a caught up assignee's count is their hidden stories (common/team_coverage.js backlog_view).
        var count = shown.caught_up ? (shown.count ? interpolate(ngettext('%(username)s is caught up, with %(count)s hidden story still unread.',
            '%(username)s is caught up, with %(count)s hidden stories still unread.', shown.count), values, true) :
            interpolate(gettext('%(username)s is caught up.'), values, true)) :
            shown.pending ? interpolate(ngettext('%(username)s has %(count)s story still to read, counted on their last visit.',
                '%(username)s has %(count)s stories still to read, counted on their last visit.', shown.count), values, true) :
                interpolate(ngettext('%(username)s has %(count)s story still to read.',
                    '%(username)s has %(count)s stories still to read.', shown.count), values, true);
        var read = shown.last_read ?
            interpolate(gettext('Last read %(when)s.'), { when: NEWSBLUR.team_read_status.relative_time(data.as_of - shown.last_read) }, true) :
            gettext('Not read yet.');
        return count + ' ' + read;
    },

    // reader_team.js: an assignee's own backlog beside their face in a read receipts folder's column of the grid:
    // what they still have to read by the reader's unread view, or a check once they are caught up, over how long
    // since they last read, amber when the folder calls them out, and in italics while it waits for their next visit.
    make_coverage_backlog_mark: function (data, person, folder, unread_view) {
        var rules = NEWSBLUR.team_coverage;
        var entry = rules.backlog(folder, person.user_id);
        if (!entry) return null;
        var shown = rules.backlog_view(entry, unread_view);
        return $.make('span', {
            className: 'NB-team-matrix-backlog' + (shown.stale ? ' NB-team-matrix-flag-cell' : '') + (shown.pending ? ' NB-team-coverage-pending' : ''),
            'data-tip': this.coverage_backlog_tip(data, person, shown)
        }, [
            shown.caught_up ? this.make_glyph('check') : $.make('b').text(String(shown.count)),
            $.make('span', { className: 'NB-team-matrix-kind' },
                shown.last_read ? rules.short_ago(data.as_of - shown.last_read) : gettext('Not yet'))
        ]);
    },

    // reader_team.js: the message of a refused assignment, beside what was pressed: under the grid, naming the
    // folder, and under the folder's or the person's row in the list.
    coverage_refusal: function (folder) {
        var message = this.errors['assignees:' + this.folder_key(folder)];
        if (!message) return null;
        return $.make('div', { className: 'NB-preference-error NB-team-error NB-team-coverage-error', role: 'alert' },
            this.make_sentence(gettext('%(folder)s: %(message)s'), { folder: folder.title, message: message }, ['folder']));
    },

    // reader_team.js: the grid, teammates down the side and folders across the top, every folder column one width
    // (reader.css .NB-team-matrix), so past what fits it scrolls sideways under a teammate column that stays put.
    // The edge fades where folders are hidden, and the arrows by the title page four folders at a time, turning
    // amber when a folder that needs someone is out of view that way (setup_coverage_grid).
    make_coverage_grid: function (data, columns, fresh, unread_view) {
        var rules = NEWSBLUR.team_coverage;
        var viewer_id = NEWSBLUR.Globals.user_id;
        var language = document.documentElement.lang || 'en';
        var flagged = rules.flagged;
        var head = $.make('tr', [$.make('th', { className: 'NB-team-matrix-who' })].concat(_.map(columns, function (folder) {
            var behind = folder.stale_assignees || [];
            var tip = folder.unassigned ? gettext('No one is assigned') :
                folder.stale ? gettext('Nobody has read it lately') :
                behind.length ? interpolate(ngettext('%(names)s hasn\'t read it lately', '%(names)s haven\'t read it lately', behind.length),
                    { names: rules.names(data, behind, null, language) }, true) :
                folder.parent_id !== null && rules.folder_by_id(data, folder.parent_id) && rules.folder_by_id(data, folder.parent_id).parent_id !== null ?
                    interpolate(gettext('%(mode)s, inside %(parent)s'), { mode: this.coverage_mode_name(folder.read_mode), parent: rules.folder_by_id(data, folder.parent_id).title }, true) :
                    this.coverage_mode_name(folder.read_mode);
            return $.make('th', { className: flagged(folder) ? 'NB-team-flagged' : '', 'data-folder-id': folder.id }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-team-matrix-folder NB-team-coverage-open',
                    'data-folder-id': folder.id,
                    'data-tip': interpolate(gettext('%(about)s. Opens its settings.'), { about: tip }, true)
                }, [
                    this.make_glyph(folder.unassigned ? 'nobody' : folder.stale || behind.length ? 'clock' : this.coverage_mode_glyph(folder.read_mode)),
                    this.make_text('NB-team-matrix-folder-title', folder.title)
                ])
            ]);
        }, this)));
        var body = _.map(data.people, function (person) {
            return $.make('tr', [
                $.make('th', { className: 'NB-team-matrix-who' }, [
                    $.make('div', { className: 'NB-team-coverage-who' }, _.compact([
                        this.make_avatar(person),
                        this.make_text('NB-team-coverage-who-name', person.username).attr('title', person.username),
                        person.user_id === viewer_id && $.make('span', { className: 'NB-team-you' }, gettext('You')),
                        person.time_off && person.time_off.active && $.make('span', {
                            className: 'NB-team-time-off-pill NB-active NB-team-time-off-compact',
                            'data-tip': NEWSBLUR.team_schedules ? NEWSBLUR.team_schedules.time_off_badge_text(person.time_off, language) : null
                        }, gettext('Time off'))
                    ]))
                ])
            ].concat(_.map(columns, function (folder) {
                // reader_team.js: in a read receipts folder each assignee's own backlog sits beside their face.
                var mark = this.make_coverage_backlog_mark(data, person, folder, unread_view);
                return $.make('td', { className: flagged(folder) ? 'NB-team-flagged' : '' }, mark ?
                    [$.make('span', { className: 'NB-team-matrix-each' }, [this.make_coverage_cell(data, person, folder), mark])] :
                    [this.make_coverage_cell(data, person, folder)]);
            }, this)));
        }, this);
        // reader_team.js: under a read receipts folder, how many of its assignees are caught up, their own counts and
        // last reads being in their rows; under a personal one, and one with nobody assigned, nothing of anyone's
        // reading.
        var foot = [
            $.make('tr', [$.make('th', { className: 'NB-team-matrix-who' }, gettext('Still to read'))].concat(_.map(columns, function (folder) {
                var count = rules.still_to_read(folder, fresh, unread_view);
                var caught_up = rules.caught_up_line(folder);
                if (caught_up) {
                    return $.make('td', { className: flagged(folder) ? 'NB-team-flagged' : '' }, [
                        $.make('span', { className: 'NB-team-matrix-caught-up' }).text(interpolate(ngettext('%(count)s of %(total)s caught up',
                            '%(count)s of %(total)s caught up', caught_up.total), caught_up, true))
                    ]);
                }
                return $.make('td', {
                    className: flagged(folder) ? 'NB-team-flagged' : '',
                    'data-tip': count === null ? null : gettext('Unread, one count for the whole team')
                }, count === null ? [$.make('span', { className: 'NB-team-coverage-private' }, gettext('Not shown'))] : [
                    $.make('b').text(String(count)),
                    $.make('span', { className: 'NB-team-matrix-kind' }, gettext('unread'))
                ]);
            }, this))),
            $.make('tr', [$.make('th', { className: 'NB-team-matrix-who' }, gettext('Last read'))].concat(_.map(columns, function (folder) {
                if (rules.caught_up_line(folder)) {
                    return $.make('td', { className: flagged(folder) ? 'NB-team-flagged' : '', 'data-tip': gettext('Each assignee\'s own last read is in their row') }, [
                        $.make('span', { className: 'NB-team-coverage-private' }, gettext('By assignee'))
                    ]);
                }
                var reader = rules.last_reader(folder, viewer_id);
                var text = !folder.shows_reading ? gettext('Not shown') : folder.last_read ?
                    rules.short_ago(data.as_of - folder.last_read.date) : gettext('Not yet');
                return $.make('td', {
                    className: flagged(folder) ? 'NB-team-flagged' : '',
                    'data-tip': reader && interpolate(gettext('Last read by %(name)s'), { name: reader }, true)
                }, [$.make('span', {
                    className: !folder.shows_reading ? 'NB-team-coverage-private' : folder.stale ? 'NB-team-matrix-flag-cell' : ''
                }).text(text)]);
            }, this)))
        ];
        if (NEWSBLUR.team_schedules && _.any(columns, function (f) { return !!f.first_read; })) {
            foot.push($.make('tr', [$.make('th', { className: 'NB-team-matrix-who' }, gettext('First read'))].concat(_.map(columns, function (folder) {
                var med = folder.first_read && folder.first_read.median_seconds;
                var text = !folder.shows_reading ? gettext('Not shown') :
                    (med !== null && med !== undefined) ? NEWSBLUR.team_schedules.format_duration(med) : gettext('—');
                return $.make('td', {
                    className: flagged(folder) ? 'NB-team-flagged' : '',
                    'data-tip': gettext('Median time to first read over the past week')
                }, [$.make('span', {
                    className: !folder.shows_reading ? 'NB-team-coverage-private' : folder.slow ? 'NB-team-matrix-flag-cell' : ''
                }).text(text)]);
            }))));
        }
        var refusals = _.compact(_.map(columns, this.coverage_refusal, this));
        return $.make('div', { className: 'NB-preference-group NB-team-matrix-group' }, _.compact([
            $.make('div', { className: 'NB-team-matrix-heading' }, [
                $.make('div', { className: 'NB-preference-group-title' }, gettext('Who covers what')),
                $.make('div', { className: 'NB-team-matrix-nav' }, [
                    $.make('span', { className: 'NB-team-matrix-count' },
                        interpolate(ngettext('%(count)s folder', '%(count)s folders', columns.length), { count: columns.length }, true)),
                    $.make('button', { type: 'button', className: 'NB-team-matrix-nav-button', 'data-direction': '-1', 'aria-label': gettext('Earlier folders') }, [
                        this.make_glyph('caret').addClass('NB-team-icon-flip')
                    ]),
                    $.make('button', { type: 'button', className: 'NB-team-matrix-nav-button', 'data-direction': '1', 'aria-label': gettext('Later folders') }, [
                        this.make_glyph('caret'),
                        $.make('span', { className: 'NB-team-matrix-nav-flag' })
                    ])
                ])
            ]),
            $.make('div', { className: 'NB-preference-group-rows NB-team-matrix-panel' }, [
                $.make('div', { className: 'NB-team-matrix-scroll' }, [
                    $.make('table', { className: 'NB-team-matrix', style: '--nb-team-matrix-columns: ' + columns.length }, [
                        $.make('colgroup', [$.make('col', { className: 'NB-team-matrix-col-who' })].concat(_.map(columns, function () {
                            return $.make('col', { className: 'NB-team-matrix-col-folder' });
                        }))),
                        $.make('thead', [head]),
                        $.make('tbody', body),
                        $.make('tfoot', foot)
                    ])
                ])
            ]),
            refusals.length && $.make('div', { className: 'NB-team-coverage-errors' }, refusals),
            this.make_coverage_legend(columns)
        ]));
    },

    // reader_team.js: one cell of the grid (common/team_coverage.js cell): a face for an assignment, a faint ring for
    // a teammate who gets the folder, and a dash for one who doesn't. The owner and managers press a ring or a face
    // to assign or unassign; while the change is out the cell shows it, and a refusal puts it back.
    make_coverage_cell: function (data, person, folder) {
        var key = 'assignees:' + this.folder_key(folder);
        var cell = NEWSBLUR.team_coverage.cell(data, person, folder, this.shown(key, folder.assignees));
        var values = { username: person.username, folder: folder.title };
        if (cell.state == 'none') {
            return $.make('span', {
                className: 'NB-team-matrix-cell NB-team-matrix-cell-none',
                'data-tip': interpolate(gettext('%(username)s doesn\'t get %(folder)s'), values, true)
            });
        }
        var assigned = cell.state == 'assigned';
        var face = assigned ? [this.make_face(person)] : [];
        var open_class = assigned ? '' : ' NB-team-matrix-cell-open';
        if (!cell.pressable) {
            return $.make('span', {
                className: 'NB-team-matrix-cell NB-team-matrix-cell-static' + open_class,
                'data-tip': assigned ? interpolate(gettext('%(username)s is assigned to %(folder)s'), values, true) : null
            }, face);
        }
        var refused = this.coverage_view.refused;
        var label = assigned ? interpolate(gettext('Unassign %(username)s from %(folder)s'), values, true) :
            interpolate(gettext('Assign %(username)s to %(folder)s'), values, true);
        return $.make('button', {
            type: 'button',
            className: 'NB-team-matrix-cell NB-team-coverage-cell' + open_class + (this.busy[key] ? ' NB-busy' : '') +
                (refused && refused.folder_id === folder.id && refused.user_id === person.user_id && this.errors[key] ? ' NB-team-matrix-cell-refused' : ''),
            'data-folder-id': folder.id,
            'data-user-id': person.user_id,
            'data-focus': 'cell:' + folder.id + ':' + person.user_id,
            'data-tip': label,
            'aria-label': label,
            'aria-pressed': assigned ? 'true' : 'false',
            disabled: !!this.busy[key]
        }, face);
    },

    // reader_team.js: a face and a username, as Coverage names a teammate in its lists.
    make_coverage_person: function (data, user_id) {
        var person = NEWSBLUR.team_coverage.person_by_id(data, user_id);
        if (!person) return null;
        return $.make('span', { className: 'NB-team-coverage-person' }, [
            this.make_face(person, true),
            this.make_text('', person.username)
        ]);
    },

    // reader_team.js: one assignee's line of a read receipts folder in the list by folder: who, what they still have
    // to read on their own read status, and when they last read it, amber with a clock when the folder calls them
    // out. A count that waits for their next visit says so. Someone assigned since Coverage was read has no count
    // until it is read again (coverage_assign).
    make_coverage_backlog_line: function (data, folder, user_id, unread_view, $assign) {
        var rules = NEWSBLUR.team_coverage;
        var entry = rules.backlog(folder, user_id);
        var shown = entry && rules.backlog_view(entry, unread_view);
        var unread = [];
        var last = [];
        if (shown) {
            // reader_team.js: a caught up assignee's hidden stories, in the unread view that counts them, go under
            // "Caught up" as what they are (common/team_coverage.js backlog_view).
            unread = shown.caught_up ? _.compact([
                $.make('div', { className: 'NB-team-coverage-caught-up' }, [this.make_glyph('check'), gettext('Caught up')]),
                shown.count > 0 && $.make('div', { className: 'NB-team-coverage-pending-note NB-team-coverage-hidden-note' },
                    interpolate(ngettext('%(count)s hidden story still unread', '%(count)s hidden stories still unread', shown.count),
                        { count: shown.count }, true))
            ]) : _.compact([
                $.make('div', { className: 'NB-team-coverage-unread-line' + (shown.pending ? ' NB-team-coverage-pending' : '') }, [
                    $.make('span', { className: 'NB-team-coverage-unread-count' }).text(String(shown.count)),
                    ' ',
                    gettext('unread')
                ]),
                shown.pending && $.make('div', { className: 'NB-team-coverage-pending-note' }, gettext('counted on their last visit'))
            ]);
            last = [$.make('div', { className: shown.stale ? 'NB-team-flag-text' : 'NB-team-coverage-last-when' }, _.compact([
                shown.stale && this.make_glyph('clock'),
                shown.last_read ? NEWSBLUR.team_read_status.relative_time(data.as_of - shown.last_read) : gettext('Not read yet')
            ]))];
        }
        return $.make('div', { className: 'NB-team-coverage-line' }, [
            $.make('div', { className: 'NB-team-coverage-assigned' }, _.compact([this.make_coverage_person(data, user_id), $assign])),
            $.make('div', { className: 'NB-team-coverage-unread-cell' }, unread),
            $.make('div', { className: 'NB-team-coverage-last' }, last)
        ]);
    },

    // reader_team.js: the list by folder: who is assigned, how much is still to read and who last read it. A
    // folder that needs someone gets an amber edge and amber words, nothing louder. A read receipts folder has a line
    // for each assignee, with their own backlog, under its own "1 of 2 caught up"; a personal folder says in one calm
    // line that its reading is each teammate's own and isn't shown.
    make_coverage_folders: function (data, columns, fresh, unread_view) {
        var rules = NEWSBLUR.team_coverage;
        var viewer_id = NEWSBLUR.Globals.user_id;
        var can_assign = rules.controls(data).assign;
        var max = _.max(_.map(columns, function (folder) { return rules.still_to_read(folder, fresh, unread_view) || 0; }).concat([1]));
        var rows = _.map(columns, function (folder) {
            var key = 'assignees:' + this.folder_key(folder);
            var assignees = this.shown(key, folder.assignees);
            var count = rules.still_to_read(folder, fresh, unread_view);
            var parent = folder.parent_id !== null && rules.folder_by_id(data, folder.parent_id);
            var icon = this.coverage_folder_icon(folder);
            var each = _.isArray(folder.backlogs) && assignees.length > 0;
            var caught_up = rules.caught_up_line(folder);
            var assigned = assignees.length ?
                _.compact(_.map(assignees, function (user_id) { return this.make_coverage_person(data, user_id); }, this)) :
                [$.make('span', { className: 'NB-team-flag-text' }, [this.make_glyph('nobody'), gettext('No one assigned')])];
            var last;
            if (!folder.shows_reading) {
                last = [$.make('div', { className: 'NB-team-coverage-private' }, gettext('Not shown'))];
            } else if (!folder.last_read) {
                last = [$.make('div', { className: folder.stale ? 'NB-team-flag-text' : 'NB-team-coverage-last-when' }, _.compact([
                    folder.stale && this.make_glyph('clock'), gettext('Not read yet')
                ]))];
            } else {
                var reader = rules.last_reader(folder, viewer_id);
                var reader_person = rules.person_by_id(data, folder.last_read.user_id);
                last = [
                    $.make('div', { className: 'NB-team-coverage-last-who' + (folder.stale ? ' NB-team-flag-text' : '') }, _.compact([
                        folder.stale ? this.make_glyph('clock') : reader_person && this.make_face(reader_person, true),
                        this.make_text('', reader)
                    ])),
                    $.make('div', { className: 'NB-team-coverage-last-when' },
                        NEWSBLUR.team_read_status.relative_time(data.as_of - folder.last_read.date))
                ];
            }
            var picker_open = can_assign && this.coverage_view.picker === folder.id;
            var $assign = can_assign && $.make('button', {
                type: 'button',
                className: 'NB-team-coverage-assign NB-team-coverage-folder-assign',
                'data-folder-id': folder.id,
                'data-tip': interpolate(gettext('Assign teammates to %(folder)s'), { folder: folder.title }, true),
                'aria-label': interpolate(gettext('Assign teammates to %(folder)s'), { folder: folder.title }, true),
                'aria-expanded': picker_open ? 'true' : 'false'
            }, [this.make_glyph('plus')]);
            var cells;
            if (each) {
                cells = _.map(assignees, function (user_id, index) {
                    return this.make_coverage_backlog_line(data, folder, user_id, unread_view, index == assignees.length - 1 && $assign);
                }, this);
            } else {
                cells = [$.make('div', { className: 'NB-team-coverage-assigned' }, assigned.concat(_.compact([$assign])))];
                if (folder.read_mode == 'personal') {
                    cells.push($.make('div', { className: 'NB-team-coverage-own-line' }, [
                        this.make_glyph('personal'),
                        $.make('span', gettext('Reading here is each teammate\'s own and isn\'t shown.'))
                    ]));
                } else {
                    cells.push(count === null ? $.make('div', { className: 'NB-team-coverage-private' }, gettext('Not shown')) :
                        $.make('div', { className: 'NB-team-coverage-unread-cell', 'data-tip': gettext('Unread, one count for the whole team') }, [
                            $.make('div', { className: 'NB-team-coverage-unread-line' }, [
                                $.make('span', { className: 'NB-team-coverage-unread-count' }).text(String(count)),
                                ' ',
                                gettext('unread')
                            ]),
                            $.make('span', { className: 'NB-team-coverage-bar' }, [
                                $.make('span', { className: 'NB-team-coverage-bar-fill', style: 'width: ' + Math.max(count ? 4 : 0, Math.round(count / max * 100)) + '%' })
                            ])
                        ]));
                    cells.push($.make('div', { className: 'NB-team-coverage-last' }, last));
                }
            }
            return $.make('div', {
                className: 'NB-team-coverage-row' + (each ? ' NB-team-coverage-row-each' : '') + (rules.flagged(folder) ? ' NB-team-flagged' : ''),
                style: each ? '--nb-team-coverage-lines: ' + assignees.length : null
            }, _.compact([
                $.make('button', { type: 'button', className: 'NB-team-folder-name NB-team-folder-name-link NB-team-coverage-open', 'data-folder-id': folder.id,
                    'data-tip': can_assign ? gettext('Folder settings') : gettext('About this folder') }, [
                    this.make_folder_icon(folder, icon),
                    $.make('div', { className: 'NB-team-folder-name-text' }, _.compact([
                        $.make('div', { className: 'NB-team-folder-name-title' }, _.compact([
                            parent && parent.parent_id !== null && $.make('span', { className: 'NB-team-coverage-parent', dir: 'auto' }).text(parent.title + ' / '),
                            $.make('span', { dir: 'auto' }).text(folder.title)
                        ])),
                        $.make('div', { className: 'NB-team-folder-name-sub' }, this.coverage_mode_name(folder.read_mode)),
                        this.make_coverage_folder_schedule_meta(data, folder),
                        caught_up && $.make('div', { className: 'NB-team-folder-name-sub NB-team-coverage-caught-up-line' },
                            interpolate(ngettext('%(count)s of %(total)s caught up', '%(count)s of %(total)s caught up', caught_up.total), caught_up, true))
                    ]))
                ])
            ].concat(cells, [
                this.coverage_trend_open[folder.id] && this.make_coverage_trend_panel(folder),
                picker_open && this.make_coverage_folder_picker(data, folder, assignees),
                !picker_open && this.coverage_refusal(folder)
            ])));
        }, this);
        return $.make('div', { className: 'NB-preference-group' }, [
            $.make('div', { className: 'NB-preference-group-title' }, gettext('By folder')),
            $.make('div', { className: 'NB-preference-group-rows NB-team-coverage-rows' }, [
                $.make('div', { className: 'NB-team-coverage-head', 'aria-hidden': 'true' }, [
                    $.make('div', gettext('Folder')),
                    $.make('div', gettext('Assigned')),
                    $.make('div', gettext('Still to read')),
                    $.make('div', gettext('Last read'))
                ])
            ].concat(rows)),
            this.make_coverage_legend(columns)
        ]);
    },

    // reader_team.js: On-duty status, weekly gap hours, and time-to-first-read median + 12-week trend trigger
    // inside Coverage's By-folder row (Step 18, W2).
    make_coverage_folder_schedule_meta: function (data, folder) {
        var helper = NEWSBLUR.team_schedules;
        if (!helper) return null;
        var lang = document.documentElement.lang || 'en';
        var duty = helper.duty_status_line(folder, data.people || [], NEWSBLUR.Globals.user_id, data.as_of, lang);
        var med = folder.first_read && folder.first_read.median_seconds;
        var med_text = (med !== null && med !== undefined) ? helper.format_duration(med) : null;
        var trend_open = !!this.coverage_trend_open[folder.id];
        if (!duty && !med_text && !(folder.gaps_hours > 0)) return null;
        return $.make('div', { className: 'NB-team-coverage-sched-meta' }, _.compact([
            duty && $.make('span', { className: 'NB-team-coverage-duty-tag' + (duty.fallback ? ' NB-team-duty-fallback' : ''), dir: 'auto' }, duty.primary),
            folder.gaps_hours > 0 && $.make('span', { className: 'NB-team-coverage-gap-tag' },
                interpolate(gettext('%(hours)sh uncovered/wk'), { hours: folder.gaps_hours }, true)),
            med_text && $.make('span', { className: 'NB-team-coverage-first-read' + (folder.slow ? ' NB-team-flag-text' : '') },
                interpolate(gettext('First read: %(time)s'), { time: med_text }, true)),
            folder.shows_reading && folder.first_read && $.make('button', {
                type: 'button',
                className: 'NB-team-link NB-team-coverage-trend-toggle',
                'data-folder-id': String(folder.id),
                'aria-expanded': trend_open ? 'true' : 'false'
            }, trend_open ? gettext('Hide trend') : gettext('12-week trend'))
        ]));
    },

    make_coverage_trend_panel: function (folder) {
        var helper = NEWSBLUR.team_schedules;
        var state = this.coverage_trend[folder.id];
        if (!state || state.loading) {
            return $.make('div', { className: 'NB-team-coverage-trend NB-team-appear' }, [
                $.make('div', { className: 'NB-team-muted' }, gettext('Loading 12-week trend...'))
            ]);
        }
        if (state.error) {
            return $.make('div', { className: 'NB-team-coverage-trend NB-team-appear' }, [
                $.make('div', { className: 'NB-preference-error NB-team-error' }, state.error)
            ]);
        }
        var bars = helper ? helper.trend_bars(state.weeks || [], document.documentElement.lang || 'en') : [];
        if (!bars.length) {
            return $.make('div', { className: 'NB-team-coverage-trend NB-team-appear' }, [
                $.make('div', { className: 'NB-team-muted' }, gettext('Not enough counted days yet for a trend.'))
            ]);
        }
        return $.make('div', { className: 'NB-team-coverage-trend NB-team-appear' }, [
            $.make('div', { className: 'NB-team-coverage-trend-head' }, [
                $.make('b', gettext('Time to first read (last 12 weeks)')),
                $.make('span', { className: 'NB-team-muted' }, gettext('Weekly median wait from arrival to first read'))
            ]),
            $.make('div', { className: 'NB-team-coverage-trend-bars' }, _.map(bars, function (bar) {
                var tip = interpolate(gettext('Week of %(week)s: %(median)s median · %(read)s of %(in)s read'), {
                    week: bar.label,
                    median: bar.median_text,
                    read: bar.stories_read !== null && bar.stories_read !== undefined ? bar.stories_read : 0,
                    'in': bar.stories_in
                }, true);
                return $.make('div', { className: 'NB-team-coverage-trend-col', 'data-tip': tip, title: tip }, [
                    $.make('div', { className: 'NB-team-coverage-trend-val' }, bar.median_text),
                    $.make('div', { className: 'NB-team-coverage-trend-bar-wrap' }, [
                        $.make('div', {
                            className: 'NB-team-coverage-trend-bar' + (bar.slow ? ' NB-slow' : '') + (!bar.height_pct ? ' NB-empty' : ''),
                            style: 'height: ' + (bar.height_pct || 4) + '%'
                        })
                    ]),
                    $.make('div', { className: 'NB-team-coverage-trend-label' }, bar.label)
                ]);
            }))
        ]);
    },

    toggle_coverage_trend: function (folder_id) {
        if (!this.team || !folder_id) return;
        this.coverage_trend_open[folder_id] = !this.coverage_trend_open[folder_id];
        if (this.coverage_trend_open[folder_id] && !this.coverage_trend[folder_id]) {
            this.coverage_trend[folder_id] = { loading: true, weeks: null, error: null };
            this.model.fetch_team_coverage_trend(this.team.id, folder_id, _.bind(function (res) {
                if (res && res.code > 0) {
                    this.coverage_trend[folder_id] = { loading: false, weeks: res.weeks || [], error: null };
                } else {
                    this.coverage_trend[folder_id] = { loading: false, weeks: [], error: (res && res.message) || gettext('Could not load trend.') };
                }
                if (!this.closed) this.render();
            }, this), _.bind(function () {
                this.coverage_trend[folder_id] = { loading: false, weeks: [], error: gettext('Could not load trend.') };
                if (!this.closed) this.render();
            }, this));
        }
        this.render();
    },

    // reader_team.js: assigning from the list by folder, the teammates who get the folder as chips under its row.
    make_coverage_folder_picker: function (data, folder, assignees) {
        var key = 'assignees:' + this.folder_key(folder);
        var people = _.filter(data.people, function (person) {
            return NEWSBLUR.team_coverage.gets(data, folder.id, person.user_id);
        }, this);
        return $.make('div', { className: 'NB-team-coverage-picker NB-team-appear' }, _.compact([
            $.make('span', { className: 'NB-team-coverage-picker-label', dir: 'auto' })
                .text(interpolate(gettext('Assign to %(folder)s'), { folder: folder.title }, true)),
            $.make('div', { className: 'NB-pref-chips NB-team-person-chips' + (this.busy[key] ? ' NB-busy' : '') }, _.map(people, function (person) {
                return this.make_person_chip('cover', folder, person, _.contains(assignees, person.user_id), this.busy[key]);
            }, this)),
            this.make_link_button('NB-team-coverage-picker-done', gettext('Done')),
            this.coverage_refusal(folder)
        ]));
    },

    // reader_team.js: the list by person: the folders each teammate is assigned to, an amber chip for one that has
    // gone unread, how much is still to read in them and when they last read a folder the viewer sees
    // (common/team_coverage.js person_rows).
    make_coverage_people: function (data, columns, fresh, unread_view) {
        var rules = NEWSBLUR.team_coverage;
        var viewer_id = NEWSBLUR.Globals.user_id;
        var can_assign = rules.controls(data).assign;
        var role_names = { owner: gettext('Owner'), manager: gettext('Manager'), member: gettext('Member') };
        var rows = _.map(rules.person_rows(data, fresh, unread_view), function (row) {
            var person = row.person;
            var chips = row.folders.length ? _.map(row.folders, function (folder) {
                var stale = _.contains(row.stale, folder.id);
                // reader_team.js: a read receipts folder calls out the assignee who hasn't read it, from their own
                // last read; a shared one the whole team, from the team's.
                var own = rules.backlog(folder, person.user_id);
                var read = own ? own.last_read : folder.last_read && folder.last_read.date;
                var days = stale && read ? rules.days_between(data.as_of, read) : null;
                var label = days !== null ?
                    interpolate(ngettext('%(folder)s, %(days)s day', '%(folder)s, %(days)s days', days), { folder: folder.title, days: days }, true) :
                    folder.title;
                var tip = !stale ? gettext('Opens its settings') : own ?
                    interpolate(gettext('%(username)s hasn\'t read it lately. Opens its settings.'), { username: person.username }, true) :
                    gettext('Nobody has read it lately. Opens its settings.');
                return $.make('button', {
                    type: 'button',
                    className: 'NB-team-folder-chip NB-team-coverage-open' + (stale ? ' NB-team-flagged' : ''),
                    'data-folder-id': folder.id,
                    'data-tip': tip
                }, [this.make_glyph(stale ? 'clock' : this.coverage_mode_glyph(folder.read_mode)), $.make('span', { dir: 'auto' }).text(label)]);
            }, this) : [$.make('span', { className: 'NB-team-coverage-none' }, gettext('Not assigned to any folder'))];
            var picker_open = can_assign && this.coverage_view.person_picker === person.user_id;
            return $.make('div', { className: 'NB-team-coverage-person-row' }, _.compact([
                $.make('div', { className: 'NB-team-coverage-who' }, [
                    this.make_avatar(person),
                    $.make('div', [
                        $.make('div', { className: 'NB-team-coverage-who-name' }, _.compact([
                            this.make_text('', person.username),
                            person.user_id === viewer_id && $.make('span', { className: 'NB-team-you' }, gettext('You')),
                            person.time_off && person.time_off.active && $.make('span', {
                                className: 'NB-team-time-off-pill NB-active NB-team-time-off-compact'
                            }, gettext('Time off'))
                        ])),
                        $.make('div', { className: 'NB-team-coverage-who-role' }, _.compact([
                            role_names[person.role] || '',
                            (person.on_duty_in && person.on_duty_in.length) && (' · ' + interpolate(
                                ngettext('On duty in %(count)s folder', 'On duty in %(count)s folders', person.on_duty_in.length),
                                { count: person.on_duty_in.length }, true
                            ))
                        ]).join(''))
                    ])
                ]),
                $.make('div', { className: 'NB-team-folder-chips' }, chips.concat(_.compact([
                    can_assign && $.make('button', {
                        type: 'button',
                        className: 'NB-team-coverage-assign NB-team-coverage-person-assign',
                        'data-user-id': person.user_id,
                        'data-tip': interpolate(gettext('Assign %(username)s to folders'), { username: person.username }, true),
                        'aria-label': interpolate(gettext('Assign %(username)s to folders'), { username: person.username }, true),
                        'aria-expanded': picker_open ? 'true' : 'false'
                    }, [this.make_glyph('plus')])
                ]))),
                $.make('div', { className: 'NB-team-coverage-unread' }, [
                    $.make('span', {
                        className: 'NB-team-coverage-unread-count' + (row.pending ? ' NB-team-coverage-pending' : ''),
                        'data-tip': row.pending ? gettext('Some of it was counted on their last visit') : null
                    }).text(row.still_to_read === null ? '' : String(row.still_to_read))
                ]),
                $.make('div', { className: 'NB-team-coverage-last' }, [
                    $.make('div', { className: 'NB-team-coverage-last-when' }, row.last_read ?
                        NEWSBLUR.team_read_status.relative_time(data.as_of - row.last_read) : gettext('Not yet'))
                ]),
                picker_open && this.make_coverage_person_picker(data, columns, person)
            ]));
        }, this);
        return $.make('div', { className: 'NB-preference-group' }, [
            $.make('div', { className: 'NB-preference-group-title' }, gettext('By person')),
            $.make('div', { className: 'NB-preference-group-rows NB-team-coverage-rows' }, [
                $.make('div', { className: 'NB-team-coverage-people-head', 'aria-hidden': 'true' }, [
                    $.make('div', gettext('Teammate')),
                    $.make('div', gettext('Assigned to')),
                    $.make('div', { 'data-tip': gettext('Unread in the folders they\'re assigned to') }, gettext('Still to read')),
                    $.make('div', gettext('Last read'))
                ])
            ].concat(rows)),
            this.make_coverage_legend(columns)
        ]);
    },

    // reader_team.js: assigning one teammate to several folders from the list by person, one change per folder, each
    // with the folder's whole new list (coverage_assign).
    make_coverage_person_picker: function (data, columns, person) {
        var folders = _.filter(columns, function (folder) {
            return NEWSBLUR.team_coverage.gets(data, folder.id, person.user_id);
        }, this);
        return $.make('div', { className: 'NB-team-coverage-picker NB-team-appear' }, _.compact([
            $.make('span', { className: 'NB-team-coverage-picker-label', dir: 'auto' })
                .text(interpolate(gettext('Assign %(username)s to'), { username: person.username }, true)),
            $.make('div', { className: 'NB-pref-chips' }, _.map(folders, function (folder) {
                var key = 'assignees:' + this.folder_key(folder);
                var id = 'NB-team-coverage-chip-' + person.user_id + '-' + folder.id;
                return $.make('div', { className: 'NB-pref-chip NB-team-coverage-folder-chip' }, [
                    $.make('input', {
                        type: 'checkbox',
                        id: id,
                        checked: _.contains(this.shown(key, folder.assignees), person.user_id),
                        disabled: !!this.busy[key],
                        'data-folder-id': folder.id,
                        'data-user-id': person.user_id,
                        'data-focus': 'person-chip:' + person.user_id + ':' + folder.id
                    }),
                    $.make('label', { 'for': id, dir: 'auto' }).text(folder.title)
                ]);
            }, this)),
            this.make_link_button('NB-team-coverage-picker-done', gettext('Done')),
            $.make('div', { className: 'NB-team-coverage-errors' }, _.compact(_.map(folders, this.coverage_refusal, this)))
        ]));
    },

    // reader_team.js: how long a folder with stories waiting can go unread before it is called out. The owner and
    // managers choose it; a member reads it, with who can change it.
    make_coverage_days: function (data) {
        var rules = NEWSBLUR.team_coverage;
        var key = 'stale_days';
        var hint = gettext('When it has stories waiting and nobody has read it for this long. A folder holding sites with nobody assigned is called out too.');
        var controls;
        if (rules.controls(data).days) {
            var days = _.isNumber(this.coverage.pending_days) ? this.coverage.pending_days : data.stale_days;
            controls = [
                $.make('div', { className: 'NB-team-inline-select' }, [
                    $.make('select', {
                        className: 'NB-team-coverage-days',
                        'aria-label': gettext('Call out a folder after'),
                        'data-focus': 'coverage-days',
                        disabled: !!this.busy[key]
                    }, _.map(rules.stale_choices(days), function (choice) {
                        return $.make('option', { value: choice, selected: choice == days },
                            interpolate(ngettext('%(count)s day', '%(count)s days', choice), { count: choice }, true));
                    }))
                ]),
                this.make_error(key)
            ];
        } else {
            var text = rules.stale_days_text(data, document.documentElement.lang || 'en');
            controls = this.make_value(this.make_text('', text.value), this.make_text('', text.detail));
        }
        return this.make_group(gettext('Calling out'), [
            this.make_row('NB-team-coverage-days-row', gettext('Call out a folder'), hint, controls)
        ]);
    },

    // reader_team.js: reads Coverage (apps/team/views.py coverage), one request, which says of each folder who gets
    // it and which sites sit in it (apps/team/coverage.py audience, own_sites, feed_ids). An answer to a read sent
    // while one of the dialog's own folder changes was out, or before one sent since, may be from before that change,
    // so it is never drawn over what the change's answer drew: Coverage is read again once no change is out
    // (reload_coverage_after_changes).
    load_coverage: function () {
        if (!this.team || this.closed) return;
        if (this.coverage.loading) {
            this.coverage.again = true;
            return;
        }
        this.coverage.loading = true;
        this.coverage.again = false;
        this.watch_coverage_counts();
        var sent = this.folder_changes_sent || 0;
        var changing = this.folder_changes_out || 0;
        this.model.fetch_team_coverage(this.team.id, _.bind(function (data) {
            this.coverage.loading = false;
            if (this.coverage.again || changing || sent != (this.folder_changes_sent || 0)) {
                this.reload_coverage_after_changes();
                return;
            }
            if (!data || (_.isNumber(data.code) && data.code < 0) || !data.folders) {
                this.coverage.error = this.failure_message(data);
            } else {
                this.coverage.error = null;
                this.coverage.data = data;
            }
            this.render();
        }, this), _.bind(function (data) {
            this.coverage.loading = false;
            this.coverage.error = this.failure_message(data);
            this.render();
        }, this));
    },

    // reader_team.js: Coverage read again now, or, while one of the dialog's folder changes is out, once the last of
    // them is in (settle_folder_changes), so the read can't be from before any of them.
    reload_coverage_after_changes: function () {
        if (this.folder_changes_out) {
            this.coverage.after_changes = true;
            return;
        }
        this.load_coverage();
    },

    // reader_team.js: a teammate read team stories (reader.js heard_team_reader), marked sites read in bulk, or
    // changed the team's folders, while Coverage is showing, so it is read again once things settle, and its last
    // reads and callout follow without the dialog being closed. Coverage not showing is read again when shown.
    coverage_heard: function () {
        if (this.closed || !this.team || this.active_tab != 'coverage' || !this.coverage || !this.coverage.data) return;
        clearTimeout(this.coverage_reload_timer);
        this.coverage_reload_timer = _.delay(_.bind(this.load_coverage, this), 1500);
    },

    // reader_team.js: the counts Coverage shows come from the feed list where it covers a folder, so while Coverage
    // shows they follow the feed list's, drawn again only when a folder's counts changed.
    watch_coverage_counts: function () {
        if (this.counts_listener) return;
        this.counts_listener = _.bind(function () {
            if (this.closed || this.active_tab != 'coverage' || !this.coverage.data) return;
            clearTimeout(this.coverage_redraw_timer);
            this.coverage_redraw_timer = _.delay(_.bind(function () {
                if (this.closed || this.active_tab != 'coverage') return;
                if (JSON.stringify(this.coverage_fresh()) != this.coverage_drawn_fresh) this.render();
            }, this), 400);
        }, this);
        NEWSBLUR.assets.feeds.bind('change:ps change:nt change:ng', this.counts_listener);
    },

    close_coverage_pickers: function () {
        this.coverage_view.picker = null;
        this.coverage_view.person_picker = null;
    },

    // reader_team.js: assigns a teammate to a folder or takes them off it from Coverage, sending the folder's whole
    // new list (apps/team/views.py folder_assignees), and draws Coverage again from the folders the server answers
    // with, without reading Coverage again (common/team_coverage.js after_assign). A refusal shows the server's
    // message beside what was pressed, and the cell or chip goes back to what it was.
    coverage_assign: function (folder_id, user_id, assign) {
        var data = this.coverage.data;
        var folder = data && NEWSBLUR.team_coverage.folder_by_id(data, folder_id);
        if (!folder || !NEWSBLUR.team_coverage.controls(data).assign) return;
        var key = 'assignees:' + this.folder_key(folder);
        if (this.busy[key]) return;
        var current = this.shown(key, folder.assignees);
        if (_.isUndefined(assign)) assign = !_.contains(current, user_id);
        var assignees = NEWSBLUR.team_coverage.assign_list(current, user_id, assign);
        this.coverage_view.refused = { folder_id: folder_id, user_id: user_id };
        this.focus_after_render = this.coverage_view.layout == 'grid' ? 'cell:' + folder_id + ':' + user_id : null;
        this.folder_act(key, 'assignees', _.extend(this.folder_params(folder, 'folder_id'), { user_ids: assignees }), {
            pending: assignees,
            success: function (response) {
                this.coverage_view.refused = null;
                this.coverage.data = NEWSBLUR.team_coverage.after_assign(this.coverage.data, this.listing_of(response), folder_id);
                // reader_team.js: a read receipts folder shows each assignee's own backlog, which only Coverage
                // answers, so someone newly assigned gets theirs from Coverage read again.
                if (_.isArray(folder.backlogs) && assign) this.reload_coverage_after_changes();
            }
        });
    },

    // reader_team.js: the days a folder can go unread before it is called out (apps/team/views.py
    // coverage_stale_days), which answers with the whole of Coverage as it is after the change.
    save_coverage_days: function (days) {
        var data = this.coverage.data;
        if (!data || !NEWSBLUR.team_coverage.controls(data).days || days == data.stale_days) return;
        this.coverage.pending_days = days;
        this.act('stale_days', 'coverage/stale_days', { days: days }, {
            success: function (response) {
                this.coverage.pending_days = null;
                if (response && response.folders) this.coverage.data = response;
            },
            failure: function () {
                this.coverage.pending_days = null;
            }
        });
    },

    // reader_team.js: a folder's settings open from Coverage in the Folders tab, with "Back to Coverage" in their
    // breadcrumb, and the callout's links land on who is assigned. Esc and "Back to Coverage" come back to Coverage
    // where it was left.
    open_coverage_folder: function (folder_id, to_assigned) {
        this.close_coverage_pickers();
        this.coverage_view.scroll = $('.NB-tab.NB-active', this.$modal).scrollTop();
        this.active_tab = 'folders';
        this.folder_notice = null;
        this.scroll_to_assigned = !!to_assigned;
        this.open_folder(folder_id, 'coverage');
        if (this.folders.stale || !this.folders.listing) this.load_folders();
    },

    back_to_coverage: function () {
        this.close_folder_panels();
        this.folder_view = null;
        this.scroll_to_assigned = false;
        this.active_tab = 'coverage';
        this.scroll_to = this.coverage_view.scroll || 0;
        this.render();
        this.load_coverage();
    },

    // reader_team.js: after the grid is drawn, and as it scrolls, it says which way more folders are and whether a
    // folder that needs someone is among the hidden ones (common/team_coverage.js flagged_out_of_view), and it keeps
    // where it was scrolled to through each redraw.
    setup_coverage_grid: function ($tab) {
        var $scroll = $('.NB-team-matrix-scroll', $tab);
        if (!$scroll.length) return;
        $scroll.scrollLeft(this.coverage_view.grid_scroll || 0);
        $scroll.on('scroll', _.bind(function () {
            this.coverage_view.grid_scroll = $scroll.scrollLeft();
            this.update_coverage_grid($tab);
            NEWSBLUR.utils.hide_tip();
        }, this));
        this.update_coverage_grid($tab);
        // reader_team.js: a dialog still opening, or a phone's sheet sliding in, has no widths yet, so the grid looks
        // again once it has them.
        _.delay(_.bind(this.update_coverage_grid, this, $tab), 450);
    },

    update_coverage_grid: function ($tab) {
        var $scroll = $('.NB-team-matrix-scroll', $tab);
        var scroller = $scroll[0];
        if (!scroller) return;
        var max = scroller.scrollWidth - scroller.clientWidth;
        var left = scroller.scrollLeft;
        var $columns = $('thead th[data-folder-id]', $scroll);
        var flagged = [];
        $columns.each(function (index) {
            if ($(this).hasClass('NB-team-flagged')) flagged.push(index);
        });
        var view_width = scroller.clientWidth - ($('thead th.NB-team-matrix-who', $scroll).outerWidth() || 0);
        var out = NEWSBLUR.team_coverage.flagged_out_of_view(flagged, left, view_width, $columns.first().outerWidth() || 0);
        $scroll.closest('.NB-team-matrix-panel')
            .toggleClass('NB-team-matrix-overflows', max > 1)
            .toggleClass('NB-more-left', left > 1)
            .toggleClass('NB-more-right', left < max - 1);
        var $nav = $('.NB-team-matrix-nav', $tab).toggleClass('NB-hidden-nav', max <= 1);
        $('.NB-team-matrix-nav-button[data-direction="-1"]', $nav).prop('disabled', left <= 1)
            .toggleClass('NB-team-flagged', out.left > 0)
            .attr('data-tip', out.left ? interpolate(ngettext('A folder that needs someone is further back',
                '%(count)s folders that need someone are further back', out.left), { count: out.left }, true) : gettext('Earlier folders'));
        $('.NB-team-matrix-nav-button[data-direction="1"]', $nav).prop('disabled', left >= max - 1)
            .toggleClass('NB-team-flagged', out.right > 0)
            .attr('data-tip', out.right ? interpolate(ngettext('A folder that needs someone is further along',
                '%(count)s folders that need someone are further along', out.right), { count: out.right }, true) : gettext('Later folders'));
    },

    // reader_team.js: the arrows by the grid's title move it four folders at a time.
    page_coverage_grid: function (direction) {
        var $scroll = $('.NB-team-matrix-scroll', this.$modal);
        var scroller = $scroll[0];
        if (!scroller) return;
        var column_width = $('thead th[data-folder-id]', $scroll).first().outerWidth() || 0;
        var target = NEWSBLUR.team_coverage.page_scroll(scroller.scrollLeft, direction, column_width,
            scroller.scrollWidth - scroller.clientWidth);
        $scroll.stop().animate({ scrollLeft: target }, NEWSBLUR.motion ? NEWSBLUR.motion.duration(220) : 220);
    },

    bind_coverage_events: function (on) {
        var self = this;
        on('.NB-team-coverage-retry', function () {
            this.coverage.error = null;
            this.render();
            this.load_coverage();
        });
        // reader_team.js: the layout is the person's own, kept in their preferences, and every teammate picks their
        // own; it is not the team's.
        on('.NB-team-coverage-layout', function ($button) {
            this.close_coverage_pickers();
            this.coverage_view.layout = $button.attr('data-value');
            NEWSBLUR.assets.preference('team_coverage_layout', this.coverage_view.layout);
            this.render();
        });
        on('.NB-team-coverage-view', function ($button) {
            this.close_coverage_pickers();
            this.coverage_view.view = $button.attr('data-value');
            NEWSBLUR.assets.preference('team_coverage_list', this.coverage_view.view);
            this.render();
        });
        on('button.NB-team-coverage-cell', function ($cell) {
            this.coverage_assign(parseInt($cell.attr('data-folder-id'), 10), parseInt($cell.attr('data-user-id'), 10));
        });
        on('.NB-team-coverage-open', function ($link) {
            this.open_coverage_folder(parseInt($link.attr('data-folder-id'), 10));
        });
        on('.NB-team-coverage-trend-toggle', function ($button) {
            this.toggle_coverage_trend(parseInt($button.attr('data-folder-id'), 10));
        });
        on('.NB-team-coverage-need-open', function ($link) {
            this.open_coverage_folder(parseInt($link.attr('data-folder-id'), 10), true);
        });
        on('.NB-team-coverage-folder-assign', function ($button) {
            var folder_id = parseInt($button.attr('data-folder-id'), 10);
            this.coverage_view.person_picker = null;
            this.coverage_view.picker = this.coverage_view.picker === folder_id ? null : folder_id;
            this.render();
        });
        on('.NB-team-coverage-person-assign', function ($button) {
            var user_id = parseInt($button.attr('data-user-id'), 10);
            this.coverage_view.picker = null;
            this.coverage_view.person_picker = this.coverage_view.person_picker === user_id ? null : user_id;
            this.render();
        });
        on('.NB-team-coverage-picker-done', function () {
            this.close_coverage_pickers();
            this.render();
        });
        on('.NB-team-matrix-nav-button', function ($button) {
            this.page_coverage_grid(parseInt($button.attr('data-direction'), 10));
        });
        on('.NB-team-coverage-back', function () { this.back_to_coverage(); });
        on('.NB-team-coverage-to-folders', function () { this.switch_to_tab('folders'); });
        this.$modal.on('change', '.NB-team-chip-cover', function () {
            var folder_id = self.coverage_view.picker;
            if (folder_id !== null) self.coverage_assign(folder_id, parseInt($(this).attr('data-user-id'), 10), this.checked);
        });
        this.$modal.on('change', '.NB-team-coverage-folder-chip input', function () {
            self.coverage_assign(parseInt($(this).attr('data-folder-id'), 10), parseInt($(this).attr('data-user-id'), 10), this.checked);
        });
        this.$modal.on('change', '.NB-team-coverage-days', function () {
            self.save_coverage_days(parseInt($(this).val(), 10));
        });
    },

    // ======================
    // = Notifications tab  =
    // ======================

    // reader_team.js: the team's notifications, one tab for everyone on the team: who a rule can't reach right now,
    // the checkup of every teammate against each rule the viewer sees, by folder or by channel, the rules themselves,
    // the owner's limits, and test notifications to teammates (apps/team/views.py notifications, notification_checkup,
    // notification_limits and notification_test). What each part says is decided in common/team_notifications.js.
    // Making and changing a rule is the rule editor's, in a folder's settings.
    make_notifications_tab: function () {
        var notify = this.notify;
        if (!notify.listing) {
            if (notify.error) return [this.make_notify_error(notify.error)];
            return [$.make('div', { className: 'NB-team-folders-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ])];
        }
        var rules = NEWSBLUR.team_notifications;
        var listed = rules.columns(notify.listing.rules);
        var checkup = notify.checkup;
        var columns = checkup ? rules.columns(checkup.rules) : [];
        return _.compact([
            listed.length && columns.length && this.make_notify_top(),
            notify.error && this.make_notify_error(notify.error),
            this.make_notify_callout(listed, checkup, columns),
            this.make_notify_checkup_group(checkup, columns),
            listed.length && this.make_notify_rules_group(listed),
            this.make_keyword_alerts_group(),
            this.make_quiet_and_delivery_group(),
            this.make_channels_group(),
            this.make_notify_limits_group()
        ]);
    },

    make_notify_error: function (message) {
        return this.make_notice('error', [
            $.make('div', { className: 'NB-team-notice-text' }).text(message),
            $.make('div', { className: 'NB-team-notice-buttons' }, [
                this.make_button('NB-team-notify-retry', gettext('Try again'))
            ])
        ]);
    },

    // reader_team.js: days and times in the tab, in the reader's own zone and language, as notification_day words a
    // day, with the year only when it isn't this year's.
    notify_formats: function () {
        var language = (document.documentElement.lang || 'en') + '-u-nu-latn';
        var this_year = new Date().getFullYear();
        return {
            day: function (date) {
                var options = { month: 'long', day: 'numeric' };
                if (date.getFullYear() != this_year) options.year = 'numeric';
                return date.toLocaleDateString(language, options);
            },
            time: function (date) {
                return date.toLocaleTimeString(language, { hour: 'numeric', minute: '2-digit' });
            }
        };
    },

    // reader_team.js: the team's top level folder by the title the reader's feed list gives it.
    notify_top_title: function () {
        var assets = NEWSBLUR.assets;
        return (assets && assets.team_root_title && assets.team_root_title()) || (this.team && this.team.name) || null;
    },

    // reader_team.js: teammates named by id, as a list in the reader's language, for a rule's chosen teammates.
    notify_names: function (user_ids) {
        var members = (this.team && this.team.members) || [];
        var names = _.compact(_.map(user_ids, function (user_id) {
            var member = _.find(members, function (person) { return person.user_id === user_id; });
            return member && member.username;
        }));
        return names.length ? this.list_names(names) : '';
    },

    // reader_team.js: a checkup row or a test's recipient as the team's members list has them, with their photo. Someone
    // no longer on the team is drawn from the row alone.
    notify_member: function (row) {
        var member = _.find((this.team && this.team.members) || [], function (person) { return person.user_id === row.user_id; });
        return member || { username: row.username || '' };
    },

    make_notify_top: function () {
        var current = this.notify_view.layout;
        var choices = [
            { value: 'folders', glyph: 'grid', title: gettext('By folder') },
            { value: 'channels', glyph: 'phone', title: gettext('By channel') }
        ];
        return $.make('div', { className: 'NB-team-coverage-top NB-team-notify-top' }, [
            $.make('div', { className: 'NB-team-coverage-switches' }, [
                $.make('div', { className: 'NB-team-segmented NB-team-layout-switch', role: 'group', 'aria-label': gettext('Show the checkup') }, _.map(choices, function (choice) {
                    return $.make('button', {
                        type: 'button',
                        className: 'NB-team-notify-layout' + (choice.value == current ? ' NB-active' : ''),
                        'data-value': choice.value,
                        'data-focus': 'notify-layout:' + choice.value,
                        'aria-pressed': choice.value == current ? 'true' : 'false'
                    }, [this.make_glyph(choice.glyph), choice.title]);
                }, this))
            ]),
            $.make('div', { className: 'NB-team-coverage-asof' }, _.compact([
                this.notify.as_of && $.make('span').text(interpolate(gettext('As of %(time)s'), { time: this.format_moment(this.notify.as_of) }, true))
            ]))
        ]);
    },

    // reader_team.js: the callout over the checkup, Coverage's calm amber (make_coverage_needs): each teammate a rule
    // can't reach right now, which rules and why, with a test to send them (common/team_notifications.js callout). With
    // no rules it is one quiet line saying where rules are made.
    make_notify_callout: function (listed, checkup, columns) {
        var rules = NEWSBLUR.team_notifications;
        if (!listed.length) {
            // reader_team.js: the way to set them is a folder's settings, so the line leads to the Folders tab.
            return $.make('div', { className: 'NB-team-notify-none', role: 'status' }, [
                this.make_glyph('bell'),
                $.make('span', [
                    $.make('span', gettext('No team notifications are set up yet. Anyone on the team can set them for a folder in its settings.')),
                    ' ',
                    this.make_link_button('NB-team-notify-choose-folder', gettext('Choose a folder')).attr('data-focus', 'notify-choose-folder')
                ])
            ]);
        }
        if (this.notify.paused) {
            return this.make_notice('info', [$.make('div', { className: 'NB-team-notice-text' }).text(this.notify.paused)]);
        }
        if (this.notify.checkup_error) return this.make_notify_error(this.notify.checkup_error);
        if (!checkup) return null;
        var problems = rules.callout(checkup, columns, this.notify_formats());
        if (!problems.length) {
            return $.make('div', { className: 'NB-team-coverage-allclear', role: 'status' }, [
                this.make_glyph('check'),
                $.make('span').text(gettext('Every teammate who should get team notifications can get them.'))
            ]);
        }
        var viewer_id = NEWSBLUR.Globals.user_id;
        var top = this.notify_top_title();
        return this.make_notice('warning NB-team-coverage-needs NB-team-notify-callout', [
            $.make('div', { className: 'NB-team-notice-title' }).text(rules.callout_title(problems.length)),
            $.make('ul', { className: 'NB-team-coverage-needs-list' }, _.map(problems, function (problem) {
                var person = problem.person;
                var own = person.user_id === viewer_id;
                var places = this.list_names(_.map(problem.rules, function (rule) { return rules.place_name(rule.place, top); }));
                return $.make('li', [
                    this.make_face(this.notify_member(person), true),
                    $.make('span', { className: 'NB-team-coverage-need-text' }, [
                        $.make('span', this.make_sentence(own ? gettext('You won\'t get %(places)s.') : gettext('%(username)s won\'t get %(places)s.'),
                            { username: person.username, places: places }, ['username'])),
                        ' ',
                        $.make('span').text(problem.reasons.join(' '))
                    ]),
                    this.make_link_button('NB-team-notify-test-person', own ? gettext('Send yourself a test') :
                        interpolate(gettext('Send %(username)s a test'), { username: person.username }, true))
                        .attr({ 'data-user-id': person.user_id, 'data-focus': 'notify-callout-test:' + person.user_id })
                ]);
            }, this))
        ]);
    },

    // reader_team.js: the Checkup group: "Send a test" by its title, the test sheet when it is open, the checkup in the
    // layout the person chose, the details they opened under it, and the key.
    make_notify_checkup_group: function (checkup, columns) {
        var by_folder = this.notify_view.layout == 'folders';
        var grid = !!checkup && columns.length > 0;
        return $.make('div', { className: 'NB-preference-group NB-team-notify-checkup-group' }, _.compact([
            $.make('div', { className: 'NB-team-notify-group-heading' }, _.compact([
                $.make('div', { className: 'NB-preference-group-title' }, gettext('Checkup')),
                !this.notify_test && this.make_button('NB-team-notify-test-open', [this.make_glyph('paper-plane'), gettext('Send a test')])
                    .attr('data-focus', 'notify-test-open')
            ])),
            this.notify_test && (this.notify_test.stage == 'compose' ? this.make_notify_test_compose() : this.make_notify_test_results()),
            grid && (by_folder ? this.make_notify_by_folder(checkup, columns) : this.make_notify_by_channel(checkup, columns)),
            grid && this.make_notify_detail(checkup, columns),
            grid && this.make_notify_legend(by_folder)
        ]));
    },

    // reader_team.js: a state's mark, one circle per state with a glyph of its own, so colour is never alone.
    make_notify_state: function (tone) {
        if (tone == 'sending') return $.make('span', { className: 'NB-team-notify-spinner', 'aria-hidden': 'true' });
        var glyph = NEWSBLUR.team_notifications.GLYPHS[tone];
        return $.make('span', { className: 'NB-team-notify-state NB-team-notify-state-' + tone, 'aria-hidden': 'true' },
            glyph ? [this.make_glyph(glyph)] : []);
    },

    // reader_team.js: a teammate at the start of their row, with how each of phone, browser and email reaches them. It
    // opens their details: their channels, and their devices where the server gives them.
    make_notify_who: function (person) {
        var rules = NEWSBLUR.team_notifications;
        var detail = this.notify_view.detail;
        var open = !!detail && detail.kind == 'person' && detail.user_id === person.user_id;
        var label = interpolate(gettext('How notifications reach %(username)s'), { username: person.username }, true);
        return $.make('button', {
            type: 'button',
            className: 'NB-team-notify-who' + (open ? ' NB-active' : ''),
            'data-user-id': person.user_id,
            'data-focus': 'notify-who:' + person.user_id,
            'aria-expanded': open ? 'true' : 'false',
            'data-tip': label
        }, _.compact([
            this.make_face(this.notify_member(person)),
            this.make_text('NB-team-coverage-who-name', person.username),
            person.user_id === NEWSBLUR.Globals.user_id && $.make('span', { className: 'NB-team-you' }, gettext('You')),
            $.make('span', { className: 'NB-team-notify-who-glyphs', 'aria-hidden': 'true' }, _.map(rules.CHANNELS, function (channel) {
                var health = person.channels && person.channels[channel];
                return $.make('span', { className: 'NB-team-notify-glyph-' + rules.state_tone(health && health.state) }, [this.make_glyph(channel)]);
            }, this))
        ]));
    },

    // reader_team.js: the checkup by folder, in Coverage's grid (reader.css .NB-team-matrix): a column for each rule
    // the viewer sees, a row for each teammate, each cell the teammate's state for that rule.
    make_notify_by_folder: function (checkup, columns) {
        var rules = NEWSBLUR.team_notifications;
        var top = this.notify_top_title();
        var names = _.bind(this.notify_names, this);
        var lit = this.notify_view.lit_rule;
        var head = $.make('tr', [$.make('th', { className: 'NB-team-matrix-who' })].concat(_.map(columns, function (rule) {
            return $.make('th', { 'data-rule-id': rule.rule_id, scope: 'col', className: rule.rule_id === lit ? 'NB-team-notify-lit' : '' }, [
                $.make('span', { className: 'NB-team-matrix-folder NB-team-notify-matrix-place', 'data-tip': rules.rule_sentences(rule, names).join(' ') }, [
                    this.make_glyph(rules.trigger_glyph(rule)),
                    this.make_text('NB-team-matrix-folder-title', rules.place_name(rule.place, top))
                ])
            ]);
        }, this)));
        var body = _.map(checkup.people, function (person) {
            return $.make('tr', [
                $.make('th', { className: 'NB-team-matrix-who', scope: 'row' }, [this.make_notify_who(person)])
            ].concat(_.map(columns, function (rule) {
                return $.make('td', [this.make_notify_matrix_cell(person, rule)]);
            }, this)));
        }, this);
        return $.make('div', { className: 'NB-preference-group-rows NB-team-matrix-panel NB-team-notify-matrix-panel' }, [
            $.make('div', { className: 'NB-team-matrix-scroll' }, [
                $.make('table', { className: 'NB-team-matrix NB-team-notify-matrix', style: '--nb-team-matrix-columns: ' + columns.length }, [
                    $.make('colgroup', [$.make('col', { className: 'NB-team-matrix-col-who' })].concat(_.map(columns, function () {
                        return $.make('col', { className: 'NB-team-matrix-col-folder' });
                    }))),
                    $.make('thead', [head]),
                    $.make('tbody', body)
                ])
            ])
        ]);
    },

    // reader_team.js: one teammate's cell for one rule (common/team_notifications.js cell_view). A red cell names its
    // first reason; a rule they turned off is the grey "Turned off by them". A rule that isn't for them is a dash with
    // its sentence as the tip; any other cell opens its details.
    make_notify_matrix_cell: function (person, rule) {
        var rules = NEWSBLUR.team_notifications;
        var cell = rules.cell_of(person, rule);
        var view = rules.cell_view(cell);
        var sentence = rules.cell_sentence(cell, person.username, rules.place_name(rule.place, this.notify_top_title()));
        var tip = interpolate(sentence.message, sentence.values, true);
        if (view.tone == 'blank') {
            return $.make('span', { className: 'NB-team-notify-matrix-cell NB-team-notify-matrix-blank', role: 'img', 'aria-label': tip, 'data-tip': tip });
        }
        var problem = view.tone == 'bad' && rules.first_problem(cell);
        var word = view.tone == 'bad' ? (problem ? rules.short_reason(problem.channel, problem.health) : view.word) :
            view.tone == 'off' ? view.word : null;
        var detail = this.notify_view.detail;
        var open = !!detail && detail.kind == 'cell' && detail.user_id === person.user_id && detail.rule_id === rule.rule_id;
        return $.make('button', {
            type: 'button',
            className: 'NB-team-notify-matrix-cell NB-team-notify-matrix-' + view.tone + (open ? ' NB-active' : ''),
            'data-user-id': person.user_id,
            'data-rule-id': rule.rule_id,
            'data-focus': 'notify-cell:' + person.user_id + ':' + rule.rule_id,
            'aria-expanded': open ? 'true' : 'false',
            'aria-label': tip,
            'data-tip': tip
        }, _.compact([
            this.make_notify_state(view.tone),
            word && $.make('span', { className: 'NB-team-notify-matrix-word' }).text(word)
        ]));
    },

    // reader_team.js: the checkup by channel: teammates down the side, Phone, Browser and Email across, each cell
    // that channel's state and its reason in a few words, and the rules reaching each teammate at the end of the row.
    make_notify_by_channel: function (checkup, columns) {
        var rules = NEWSBLUR.team_notifications;
        var top = this.notify_top_title();
        var head = $.make('tr', [$.make('th', { className: 'NB-team-notify-who-head', scope: 'col' }, gettext('Teammate'))].concat(_.map(rules.CHANNELS, function (channel) {
            return $.make('th', { scope: 'col' }, [this.make_glyph(channel), rules.channel_name(channel)]);
        }, this)).concat([$.make('th', { className: 'NB-team-notify-rules-head', scope: 'col' }, gettext('Rules that reach them'))]));
        var body = _.map(checkup.people, function (person) {
            var reaching = rules.reaching(person, columns);
            var chips = _.map(reaching, function (rule) {
                var view = rules.cell_view(rules.cell_of(person, rule));
                var name = rules.place_name(rule.place, top);
                return $.make('span', {
                    className: 'NB-team-notify-rule-chip NB-team-notify-rule-chip-' + view.tone,
                    'data-tip': interpolate(gettext('%(place)s: %(state)s'), { place: name, state: view.word }, true)
                }, _.compact([
                    this.make_notify_state(view.tone),
                    this.make_text('', name),
                    rule.required && this.make_glyph('lock')
                ]));
            }, this);
            return $.make('tr', [
                $.make('th', { scope: 'row' }, [this.make_notify_who(person)])
            ].concat(_.map(rules.CHANNELS, function (channel) {
                return $.make('td', [this.make_notify_channel_cell(person, channel, columns)]);
            }, this)).concat([
                $.make('td', { className: 'NB-team-notify-rules-td' }, [
                    $.make('div', { className: 'NB-team-notify-rule-chips' }, chips.length ? chips :
                        [$.make('span', { className: 'NB-team-notify-quiet' }, gettext('None'))])
                ])
            ]));
        }, this);
        return $.make('div', { className: 'NB-preference-group-rows NB-team-notify-checkup-panel' }, [
            $.make('table', { className: 'NB-team-notify-checkup' }, [
                $.make('colgroup', [
                    $.make('col', { className: 'NB-team-notify-col-who' }),
                    $.make('col', { className: 'NB-team-notify-col-channel' }),
                    $.make('col', { className: 'NB-team-notify-col-channel' }),
                    $.make('col', { className: 'NB-team-notify-col-channel' }),
                    $.make('col', { className: 'NB-team-notify-col-rules' })
                ]),
                $.make('thead', [head]),
                $.make('tbody', body)
            ])
        ]);
    },

    // reader_team.js: one teammate's cell for one channel (common/team_notifications.js channel_cell). A channel they
    // dropped from every rule that would use it is the grey "Turned off by them"; one they dropped from some rules
    // keeps its state and names those rules. A channel no rule sends them anything on is faded.
    make_notify_channel_cell: function (person, channel, columns) {
        var rules = NEWSBLUR.team_notifications;
        var top = this.notify_top_title();
        var view = rules.channel_cell(person, channel, columns);
        var detail = this.notify_view.detail;
        var open = !!detail && detail.kind == 'channel' && detail.user_id === person.user_id && detail.channel == channel;
        var dropped_places = this.list_names(_.map(view.dropped, function (rule) { return rules.place_name(rule.place, top); }));
        var reason = view.turned_off ? rules.dropped_sentence(channel, person.username, dropped_places) :
            rules.reason_sentence(channel, view.health, this.notify_formats());
        return $.make('button', {
            type: 'button',
            className: 'NB-team-notify-cell NB-team-notify-cell-' + view.tone + (open ? ' NB-active' : '') + (view.used ? '' : ' NB-team-notify-unused'),
            'data-user-id': person.user_id,
            'data-channel': channel,
            'data-focus': 'notify-channel:' + person.user_id + ':' + channel,
            'aria-expanded': open ? 'true' : 'false',
            'aria-label': reason,
            'data-tip': reason
        }, [
            this.make_notify_state(view.tone),
            $.make('span', { className: 'NB-team-notify-cell-text' }, _.compact([
                $.make('span', { className: 'NB-team-notify-cell-channel' }, [this.make_glyph(channel), rules.channel_name(channel)]),
                $.make('span', { className: 'NB-team-notify-cell-short' }).text(view.word),
                view.dropped.length && !view.turned_off && $.make('span', { className: 'NB-team-notify-cell-dropped' }, [
                    this.make_glyph('prohibit'),
                    $.make('span').text(interpolate(gettext('Off for %(places)s, by their choice.'), { places: dropped_places }, true))
                ]),
                !view.used && $.make('span', { className: 'NB-team-notify-cell-device' }, gettext('No rule sends here.'))
            ]))
        ]);
    },

    // reader_team.js: the details of what was opened, under the checkup: a teammate's channels and devices, a cell's
    // channels for its rule, or one channel with the rules on it and its devices. Devices show only where the server
    // gave them (contract section 8, devices): the owner and managers get every row's, and a member their own row's.
    make_notify_detail: function (checkup, columns) {
        var detail = this.notify_view.detail;
        var person = detail && _.find(checkup.people, function (row) { return row.user_id === detail.user_id; });
        if (!person) return null;
        var rules = NEWSBLUR.team_notifications;
        var fmt = this.notify_formats();
        var top = this.notify_top_title();
        var own = person.user_id === NEWSBLUR.Globals.user_id;
        var title;
        var lines = [];
        var devices = null;
        if (detail.kind == 'cell') {
            var rule = _.find(columns, function (column) { return column.rule_id === detail.rule_id; });
            if (!rule) return null;
            var place = rules.place_name(rule.place, top);
            var cell = rules.cell_of(person, rule);
            var sentence = rules.cell_sentence(cell, person.username, place);
            title = interpolate(sentence.message, sentence.values, true);
            lines = _.map(rules.cell_channels(rule, cell), function (item) {
                return item.dropped ? this.make_notify_detail_line('off', rules.channel_name(item.channel), rules.dropped_sentence(item.channel, person.username, place)) :
                    this.make_notify_detail_line(item.health ? rules.state_tone(item.health.state) : 'bad', rules.channel_name(item.channel),
                        rules.reason_sentence(item.channel, item.health, fmt));
            }, this);
        } else if (detail.kind == 'channel') {
            var view = rules.channel_cell(person, detail.channel, columns);
            var titles = own ? { phone: gettext('Your phone'), browser: gettext('Your browser'), email: gettext('Your email') } : {
                phone: interpolate(gettext('%(username)s\'s phone'), { username: person.username }, true),
                browser: interpolate(gettext('%(username)s\'s browser'), { username: person.username }, true),
                email: interpolate(gettext('%(username)s\'s email'), { username: person.username }, true)
            };
            var place_names = _.bind(function (list) {
                return this.list_names(_.map(list, function (item) { return rules.place_name(item.place, top); }));
            }, this);
            title = titles[detail.channel];
            lines = _.compact([
                this.make_notify_detail_line(view.health ? rules.state_tone(view.health.state) : 'bad', rules.channel_name(detail.channel),
                    rules.reason_sentence(detail.channel, view.health, fmt)),
                view.sending.length && this.make_notify_detail_note(interpolate(gettext('The notifications for %(places)s come here.'),
                    { places: place_names(view.sending) }, true)),
                view.dropped.length && this.make_notify_detail_note(rules.dropped_sentence(detail.channel, person.username, place_names(view.dropped)))
            ]);
            if (_.has(person, 'devices') && detail.channel != 'email') {
                devices = _.filter(person.devices, function (device) { return rules.device_channel(device) == detail.channel; });
            }
        } else {
            title = own ? gettext('How notifications reach you') :
                interpolate(gettext('How notifications reach %(username)s'), { username: person.username }, true);
            lines = _.map(rules.CHANNELS, function (channel) {
                var health = person.channels && person.channels[channel];
                return this.make_notify_detail_line(health ? rules.state_tone(health.state) : 'bad', rules.channel_name(channel),
                    rules.reason_sentence(channel, health, fmt));
            }, this);
            if (_.has(person, 'devices')) devices = person.devices || [];
        }
        return $.make('div', { className: 'NB-team-notify-popover NB-team-appear', role: 'region', 'aria-label': title }, _.compact([
            $.make('div', { className: 'NB-team-notify-popover-title' }, [this.make_face(this.notify_member(person), true), $.make('b', { dir: 'auto' }).text(title)]),
            $.make('div', { className: 'NB-team-notify-popover-lines' }, lines),
            devices && this.make_notify_devices(devices, fmt),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-notify-test-person', own ? gettext('Send yourself a test') :
                    interpolate(gettext('Send %(username)s a test'), { username: person.username }, true))
                    .attr({ 'data-user-id': person.user_id, 'data-focus': 'notify-detail-test' }),
                this.make_link_button('NB-team-notify-detail-close', gettext('Close')).attr('data-focus', 'notify-detail-close')
            ])
        ]));
    },

    make_notify_detail_line: function (tone, label, sentence) {
        return $.make('div', { className: 'NB-team-notify-popover-device' }, [
            this.make_notify_state(tone),
            $.make('div', [
                $.make('div', { className: 'NB-team-notify-popover-name' }, label),
                $.make('div', { className: 'NB-team-notify-popover-reason' }).text(sentence)
            ])
        ]);
    },

    make_notify_detail_note: function (sentence) {
        return $.make('div', { className: 'NB-team-notify-popover-note' }).text(sentence);
    },

    // reader_team.js: a teammate's devices, each with its platform, state and reason, and when it last checked in and
    // was last reached (common/team_notifications.js device_view). Never a token or an address: the server sends none.
    make_notify_devices: function (devices, fmt) {
        var rules = NEWSBLUR.team_notifications;
        return $.make('div', { className: 'NB-team-notify-devices' }, [
            $.make('div', { className: 'NB-team-notify-devices-title' }, gettext('Devices')),
            devices.length ? $.make('div', _.map(devices, function (device) {
                var view = rules.device_view(device, fmt);
                return $.make('div', { className: 'NB-team-notify-popover-device NB-team-notify-device' }, [
                    this.make_notify_state(view.tone),
                    $.make('div', [
                        $.make('div', { className: 'NB-team-notify-popover-name' }, [
                            this.make_text('', view.name),
                            $.make('span', { className: 'NB-team-notify-device-platform' }, view.platform)
                        ]),
                        $.make('div', { className: 'NB-team-notify-popover-reason' }).text(view.reason),
                        $.make('div', { className: 'NB-team-notify-popover-meta' }).text(view.dates.join(' '))
                    ])
                ]);
            }, this)) : $.make('div', { className: 'NB-team-notify-popover-note' }, gettext('No phone, tablet or browser has reported in.'))
        ]);
    },

    // reader_team.js: the key under the checkup. A dash is drawn only by folder, where a rule may not be for someone.
    make_notify_legend: function (by_folder) {
        var items = [
            ['good', gettext('Working:'), gettext('the last one went out, or a test was confirmed.')],
            ['wait', gettext('Nothing sent lately:'), gettext('set up, but nothing sent or confirmed in 7 days.')],
            ['bad', gettext('Won\'t arrive:'), gettext('open it to see why.')],
            ['off', gettext('Turned off by them:'), gettext('their own choice, never a problem.')]
        ];
        if (by_folder) items.push(['blank', gettext('A dash:'), gettext('the rule isn\'t for them.')]);
        return $.make('div', { className: 'NB-team-coverage-legend NB-team-notify-legend' }, _.map(items, function (item) {
            return $.make('span', [
                item[0] == 'blank' ? $.make('span', { className: 'NB-team-notify-legend-dash', 'aria-hidden': 'true' }) : this.make_notify_state(item[0]),
                $.make('span', [$.make('b', item[1]), ' ', item[2]])
            ]);
        }, this));
    },

    // reader_team.js: the rules the viewer sees, read only here: each with its place, what it sends, whether it is
    // required and who set it. Each row names its rule and its place (data-rule-id, and data-folder-id or
    // data-feed-id), for the rule editor to open from it.
    make_notify_rules_group: function (listed) {
        var rules = NEWSBLUR.team_notifications;
        var fmt = this.notify_formats();
        var now = new Date();
        var top = this.notify_top_title();
        var names = _.bind(this.notify_names, this);
        return this.make_group(gettext('Rules'), [
            $.make('div', { className: 'NB-team-notify-rules' }, _.map(listed, function (rule) {
                var site = rule.place.kind == 'site';
                // reader_team.js: a row opens its place's rule editor (open_rule_editor), as a folder row opens its
                // settings.
                var attributes = {
                    className: 'NB-team-notify-rule-row',
                    'data-rule-id': rule.rule_id,
                    role: 'button',
                    tabindex: '0',
                    'data-focus': 'notify-rule-row:' + rule.rule_id,
                    'aria-label': interpolate(gettext('Change the team notifications for %(place)s'), { place: rules.place_name(rule.place, top) }, true)
                };
                if (site) {
                    attributes['data-feed-id'] = rule.place.feed_id;
                    attributes['data-folder-ids'] = (rule.place.folder_ids || []).join(',');
                } else {
                    attributes['data-folder-id'] = rule.place.folder_id;
                }
                var provenance = _.map(rules.provenance(rule, now, fmt), function (line) {
                    return $.make('span', this.make_sentence(line.message, line.values, ['username']));
                }, this);
                return $.make('div', attributes, [
                    $.make('div', { className: 'NB-team-notify-rule-place' }, _.compact([
                        site ? ($.favicon_el(rule.place.feed_id, { image_class: 'NB-team-notify-rule-favicon' }) || this.make_glyph('bell')) : this.make_glyph('folder'),
                        $.make('div', _.compact([
                            this.make_text('NB-team-notify-rule-name', rules.place_name(rule.place, top)),
                            this.make_notify_rule_where(rule)
                        ]))
                    ])),
                    $.make('div', { className: 'NB-team-notify-rule-what' }, [
                        $.make('div').text(rules.rule_sentences(rule, names).join(' ')),
                        $.make('div', { className: 'NB-team-notify-rule-tags' }, _.compact([
                            rule.required ?
                                $.make('span', { className: 'NB-team-notify-required-tag' }, [this.make_glyph('lock'), gettext('Required')]) :
                                $.make('span', { className: 'NB-team-notify-optional-tag' }, gettext('Optional')),
                            rule.active_schedule && $.make('span', { className: 'NB-team-notify-schedule-tag' }, [
                                this.make_glyph('clock'),
                                NEWSBLUR.team_notifications.active_schedule_text(rule.active_schedule)
                            ]),
                            $.make('span', { className: 'NB-team-notify-rule-by' }, _.flatten(_.map(provenance, function ($line, i) {
                                return i ? [' ', $line] : [$line];
                            }), true))
                        ]))
                    ])
                ]);
            }, this))
        ]);
    },

    // reader_team.js: where a rule's place sits: the folder holding an inner folder, or the team folders holding a
    // site, as far as the dialog knows their titles.
    make_notify_rule_where: function (rule) {
        var place = rule.place;
        if (place.kind == 'folder') {
            var path = place.folder_path || [];
            if (path.length < 2) return null;
            return $.make('div', { className: 'NB-team-notify-rule-sub', dir: 'auto' }).text(interpolate(gettext('In %(folder)s'), { folder: path[path.length - 2] }, true));
        }
        var titles = _.compact(_.map(place.folder_ids || [], this.notify_folder_title, this));
        return $.make('div', { className: 'NB-team-notify-rule-sub', dir: 'auto' }).text(titles.length ?
            interpolate(gettext('A site in %(folders)s'), { folders: this.list_names(titles) }, true) : gettext('A site'));
    },

    // reader_team.js: a team folder's title, from the Folders tab's listing when the dialog has read it, or from a rule
    // on that folder.
    notify_folder_title: function (folder_id) {
        var listed = this.folders.listing && this.listed_folder(folder_id);
        if (listed) return listed.title;
        var rule = _.find((this.notify.listing && this.notify.listing.rules) || [], function (item) {
            return item.place.kind == 'folder' && item.place.folder_id === folder_id;
        });
        return rule ? NEWSBLUR.team_notifications.place_name(rule.place, this.notify_top_title()) : null;
    },

    // reader_team.js: the Limits group (design 2, 7.2). The owner sets the five limits, the three of notifications to
    // teammates and the two of posts to team channels, each saving as it changes; a value out of its range shows the server's refusal under its field and the field goes back to the
    // saved value. Everyone else reads the numbers with who set them. The day's 20 emails are NewsBlur's, for every
    // account, and not one of the team's limits.
    make_notify_limits_group: function () {
        var rules = NEWSBLUR.team_notifications;
        var listing = this.notify.listing;
        var rows = rules.limit_rows(listing);
        var email = $.make('div', { className: 'NB-team-notify-limits-note' }, [
            this.make_glyph('email'),
            $.make('span', gettext('Notification emails stay at 20 a day for each teammate, counting their own. That limit is NewsBlur\'s, for every account.'))
        ]);
        var items;
        if (listing.can_set_limits) {
            items = _.map(rows, function (row) {
                var key = 'limit:' + row.name;
                return this.make_row('NB-team-notify-limit-row', rules.limit_title(row.name), rules.limit_hint(row), _.compact([
                    $.make('input', {
                        type: 'number',
                        min: row.least,
                        max: row.most,
                        step: 1,
                        inputmode: 'numeric',
                        className: 'NB-team-input NB-team-notify-limit-input' + (this.errors[key] ? ' NB-team-notify-input-error' : ''),
                        'data-limit': row.name,
                        'data-draft': key,
                        'data-saved': row.value,
                        'data-focus': key,
                        'aria-label': rules.limit_title(row.name),
                        value: row.value
                    }),
                    this.make_error(key)
                ]));
            }, this);
            items.push($.make('div', { className: 'NB-team-notify-limits-foot' }, [
                rules.limits_at_default(rows) ?
                    $.make('span', { className: 'NB-team-notify-quiet' }, gettext('These are NewsBlur\'s defaults.')) :
                    this.make_link_button('NB-team-notify-limits-defaults', gettext('Back to NewsBlur\'s defaults'))
                        .attr('data-focus', 'notify-limits-defaults').prop('disabled', !!this.busy.limits_defaults),
                $.make('span', { className: 'NB-team-notify-quiet' }, gettext('Only you, the owner, can change these.'))
            ]));
            items.push(this.make_error('limits_defaults'));
        } else {
            var owner = NEWSBLUR.ReaderTeam.owner_of(this.team);
            var line = rules.limits_line(listing, rows, owner && owner.username, new Date(), this.notify_formats());
            items = [$.make('div', { className: 'NB-team-notify-limits-by' }, _.compact([
                owner && this.make_face(owner, true),
                $.make('span', { className: 'NB-team-notify-limits-line' }, this.make_sentence(line.message, line.values, ['username']))
            ]))].concat(_.map(rows, function (row) {
                return this.make_row('NB-team-notify-limit-row', rules.limit_title(row.name), null, [
                    this.make_value($.make('span', { className: 'NB-team-notify-limit-value' }).text(String(row.value)), row.at_default ? null :
                        interpolate(gettext('NewsBlur\'s default is %(default)s.'), { 'default': row.default_value }, true))
                ]);
            }, this));
        }
        items.push(email);
        return this.make_group(gettext('Limits'), items);
    },

    // reader_team.js: the test sheet before it is sent: who it goes to, the server's refusal with when to try again,
    // and the limits every test keeps to (apps/team/notify_test_send.py).
    make_notify_test_compose: function () {
        var test = this.notify_test;
        var members = this.team.members || [];
        var busy = !!this.busy.notify_test;
        var choices = [
            { value: 'me', title: gettext('Me') },
            { value: 'choose', title: gettext('Choose teammates') },
            { value: 'everyone', title: gettext('Everyone') }
        ];
        var sendable = !busy && (test.to != 'choose' || test.chosen.length > 0);
        var refusal = test.refusal && NEWSBLUR.team_notifications.refusal_sentences(test.refusal, new Date(), this.notify_formats());
        return $.make('div', { className: 'NB-team-notify-test NB-team-appear', role: 'group', 'aria-label': gettext('Send a test notification') }, _.compact([
            $.make('div', { className: 'NB-team-notify-test-title' }, gettext('Send a test notification')),
            $.make('div', { className: 'NB-team-notify-test-line' }, [
                $.make('span', { className: 'NB-team-notify-test-label' }, gettext('To')),
                $.make('div', { className: 'NB-team-segmented NB-team-notify-test-to', role: 'group', 'aria-label': gettext('Send it to') }, _.map(choices, function (choice) {
                    return $.make('button', {
                        type: 'button',
                        className: 'NB-team-notify-test-to-choice' + (choice.value == test.to ? ' NB-active' : ''),
                        'data-value': choice.value,
                        'data-focus': 'notify-test-to:' + choice.value,
                        'aria-pressed': choice.value == test.to ? 'true' : 'false'
                    }, choice.title);
                }))
            ]),
            test.to == 'choose' && $.make('div', { className: 'NB-pref-chips NB-team-person-chips' }, _.map(members, function (member) {
                var id = 'NB-team-notify-test-' + member.user_id;
                return $.make('div', { className: 'NB-pref-chip NB-team-person-chip' }, [
                    $.make('input', {
                        type: 'checkbox',
                        id: id,
                        className: 'NB-team-notify-test-chip',
                        checked: _.contains(test.chosen, member.user_id),
                        'data-user-id': member.user_id,
                        'data-focus': 'notify-test-chip:' + member.user_id
                    }),
                    $.make('label', { 'for': id }, _.compact([
                        this.make_face(member, true),
                        this.make_text('NB-team-chip-name', member.username),
                        member.user_id === NEWSBLUR.Globals.user_id && $.make('span', { className: 'NB-team-you' }, gettext('You'))
                    ]))
                ]);
            }, this)),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-test-note' }, test.to == 'me'
                ? gettext('It goes to every phone and browser you have and to your email, whatever the rules say.')
                : gettext('It goes to every phone and browser they have and to their email, whatever the rules say.')),
            refusal && $.make('div', { className: 'NB-preference-error NB-team-error', role: 'alert' }).text(refusal.join(' ')),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-notify-test-send', busy ? gettext('Sending...') : gettext('Send test'), { color: 'green', disabled: !sendable })
                    .attr('data-focus', 'notify-test-send'),
                this.make_button('NB-team-notify-test-cancel', gettext('Cancel')).attr('data-focus', 'notify-test-cancel')
            ]),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-test-limits' },
                gettext('One test every 5 minutes from each of you, at most 5 an hour to any teammate, and 20 a day for the team.'))
        ]));
    },

    // reader_team.js: the server's time now, by the reader's clock and how far it was from the server's when the test
    // was made, so a test's two minutes are counted as the server counts them.
    notify_test_now: function () {
        var skew = (this.notify_test && this.notify_test.skew) || 0;
        return new Date(Date.now() + skew);
    },

    // reader_team.js: a test's results as they come: a line for each recipient's phone, browser and email, their
    // devices where the server gives them (to the owner and managers), anyone skipped at their limit with when to try
    // again, and the sentence over them (common/team_notifications.js test_line, test_summary).
    make_notify_test_results: function () {
        var rules = NEWSBLUR.team_notifications;
        var test = this.notify_test;
        var fmt = this.notify_formats();
        var now = this.notify_test_now();
        var result = test.result;
        var settled = rules.test_settled(result, now, fmt);
        var recipients = result ? result.recipients || [] : _.map((test.answer && test.answer.sent) || [], function (person) {
            return { user_id: person.user_id, username: person.username, started: false, channels: {} };
        });
        var created = result && result.created_date;
        var skipped = (test.answer && test.answer.skipped) || [];
        return $.make('div', { className: 'NB-team-notify-test NB-team-notify-test-results NB-team-appear', 'aria-live': 'polite' }, _.compact([
            $.make('div', { className: 'NB-team-notify-test-summary' + (settled ? ' NB-team-notify-test-summary-done' : '') }, [
                settled ? this.make_glyph('check') : this.make_notify_state('sending'),
                $.make('span').text(rules.test_summary(result, now, NEWSBLUR.Globals.user_id, fmt))
            ]),
            recipients.length && $.make('div', { className: 'NB-team-notify-test-people' }, _.map(recipients, function (recipient) {
                var name = recipient.username || gettext('A former teammate');
                var lines = _.map(rules.recipient_lines(recipient, created, now, fmt), function (line) {
                    return this.make_notify_test_line(rules.channel_name(line.channel), line.view);
                }, this);
                var devices = _.map(recipient.devices || [], function (device) {
                    return this.make_notify_test_line(device.name || rules.platform_name(device.platform),
                        rules.test_line(device.channel, device, recipient.started, created, now, fmt), true);
                }, this);
                return $.make('div', { className: 'NB-team-notify-test-person' }, [
                    $.make('div', { className: 'NB-team-notify-test-who' }, _.compact([
                        this.make_face(this.notify_member(recipient), true),
                        this.make_text('', name),
                        recipient.user_id === NEWSBLUR.Globals.user_id && $.make('span', { className: 'NB-team-you' }, gettext('You'))
                    ])),
                    $.make('div', { className: 'NB-team-notify-test-lines' }, lines.concat(devices.length ?
                        [$.make('div', { className: 'NB-team-notify-test-devices' }, devices)] : []))
                ]);
            }, this)),
            skipped.length && $.make('div', { className: 'NB-team-notify-test-skipped' }, _.map(skipped, function (person) {
                return $.make('div', { className: 'NB-team-notify-test-skip' }, [
                    this.make_glyph('clock'),
                    $.make('span', { dir: 'auto' }).text(rules.refusal_sentences(person, now, fmt).join(' '))
                ]);
            }, this)),
            test.error && $.make('div', { className: 'NB-preference-error NB-team-error', role: 'alert' }).text(test.error),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-notify-test-done', gettext('Done')).attr('data-focus', 'notify-test-done')
            ])
        ]));
    },

    make_notify_test_line: function (label, view, device) {
        return $.make('div', { className: 'NB-team-notify-test-device NB-team-notify-test-' + view.tone + (device ? ' NB-team-notify-test-device-line' : '') }, [
            this.make_notify_state(view.tone),
            $.make('span', [$.make('b', { dir: 'auto' }).text(label), ' ', $.make('span').text(view.words)])
        ]);
    },

    // reader_team.js: reads the rules and limits and the checkup, the two requests at once, and draws the tab once
    // both are in. While one of the owner's limit changes is out, or one went out after the read did, the listing read
    // may be from before that change, so the listing the change answers with is kept instead.
    load_notifications: function () {
        if (!this.team || this.closed) return;
        if (this.notify.loading) {
            this.notify.again = true;
            return;
        }
        var notify = this.notify;
        notify.loading = true;
        notify.again = false;
        var changes = this.notify_changes || 0;
        var answers = {};
        var done = _.after(2, _.bind(function () {
            notify.loading = false;
            if (this.closed) return;
            if (notify.again) {
                this.load_notifications();
                return;
            }
            var listing = answers.listing;
            var listing_current = changes == (this.notify_changes || 0) && !this.notify_saves_out;
            if (listing && listing.code == 1 && _.isArray(listing.rules)) {
                if (listing_current || !notify.listing) notify.listing = listing;
                notify.error = null;
            } else {
                notify.error = this.failure_message(listing);
            }
            var checkup = answers.checkup;
            notify.paused = null;
            notify.checkup_error = null;
            if (checkup && checkup.code == 1 && _.isArray(checkup.people)) {
                notify.checkup = checkup;
            } else if (checkup && checkup.reason == 'notifications_paused') {
                notify.checkup = null;
                notify.paused = this.failure_message(checkup);
            } else {
                notify.checkup_error = this.failure_message(checkup);
            }
            notify.as_of = new Date();
            this.want_test_me();
            this.render();
        }, this));
        var team_id = this.team.id;
        var take = function (name) {
            return function (data) {
                answers[name] = data;
                done();
            };
        };
        this.model.fetch_team_notifications(team_id, take('listing'), take('listing'));
        this.model.fetch_team_notifications_checkup(team_id, take('checkup'), take('checkup'));
        // reader_team.js: the channels and Step 19 alert settings/quiet hours/keyword alerts are read with the tab.
        this.load_channels();
        this.load_team_alerts();
    },

    // =========================================
    // = Step 19: Alerts, quiet hours & spikes =
    // =========================================

    // reader_team.js: loads quiet hours, alert settings (dedup + broken feeds), and keyword/spike alerts
    // alongside the Notifications tab (apps/team/views.py alerts_settings, quiet_hours_view, keyword_alerts_view).
    load_team_alerts: function () {
        if (!this.team || this.closed || !NEWSBLUR.team_alerts) return;
        if (!this.model.fetch_team_alert_settings && !this.model.fetch_team_quiet_hours && !this.model.fetch_team_keyword_alerts) return;
        this.team_alerts = this.team_alerts || { settings: null, quiet_hours: null, keyword_alerts: null, loading: false, error: null };
        var state = this.team_alerts;
        state.loading = true;
        var team_id = this.team.id;
        var pending = 0;
        var finish = _.bind(function () {
            pending -= 1;
            if (pending <= 0) state.loading = false;
            if (!this.closed) this.render();
        }, this);
        if (this.model.fetch_team_alert_settings) {
            pending += 1;
            this.model.fetch_team_alert_settings(team_id, _.bind(function (res) {
                if (res && res.code == 1) state.settings = res;
                finish();
            }, this), finish);
        }
        if (this.model.fetch_team_quiet_hours) {
            pending += 1;
            this.model.fetch_team_quiet_hours(team_id, _.bind(function (res) {
                if (res && res.code == 1) state.quiet_hours = res;
                finish();
            }, this), finish);
        }
        if (this.model.fetch_team_keyword_alerts) {
            pending += 1;
            this.model.fetch_team_keyword_alerts(team_id, _.bind(function (res) {
                if (res && res.code == 1 && _.isArray(res.alerts)) state.keyword_alerts = res.alerts;
                finish();
            }, this), finish);
        }
        if (!pending) state.loading = false;
    },

    // reader_team.js: Keyword & spike alerts group in the Notifications tab (Step 19). Flat-team principle:
    // every active teammate can create, edit, toggle, and delete alerts (disabled only when team is inactive).
    make_keyword_alerts_group: function () {
        var alerts_lib = NEWSBLUR.team_alerts;
        if (!alerts_lib || !this.team_alerts) return null;
        var can_edit = !!(this.team && this.team.status === 'active');
        var list = this.team_alerts.keyword_alerts;
        var editor = this.alert_view && this.alert_view.keyword_editor;
        var rows = [];
        if (list === null && this.team_alerts.loading) {
            rows.push($.make('div', { className: 'NB-team-notify-group-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]));
        } else if (list && list.length) {
            rows.push($.make('div', { className: 'NB-team-keyword-list' }, _.map(list, function (item) {
                return this.make_keyword_alert_row(item, can_edit);
            }, this)));
        } else if (!editor) {
            rows.push($.make('div', { className: 'NB-team-channels-empty NB-team-notify-quiet' },
                gettext('No keyword or spike alerts yet. Watch team feeds for a phrase, regular expression, or sudden burst of matching stories.')));
        }
        if (editor) {
            rows.push(this.make_keyword_alert_editor(editor, can_edit));
        }
        return $.make('div', { className: 'NB-preference-group NB-team-keyword-alerts' }, [
            $.make('div', { className: 'NB-team-notify-group-heading' }, _.compact([
                $.make('div', { className: 'NB-preference-group-title' }, gettext('Keyword & spike alerts')),
                !editor && this.make_button('NB-team-keyword-add', [this.make_glyph('plus'), gettext('Add keyword alert')], { disabled: !can_edit })
                    .attr('data-focus', 'keyword-add')
            ])),
            $.make('div', { className: 'NB-preference-group-rows' }, _.compact(rows))
        ]);
    },

    make_keyword_alert_row: function (item, can_edit) {
        var alerts_lib = NEWSBLUR.team_alerts;
        var key = 'kw:' + item.id;
        var busy = !!this.busy[key];
        var channels_by_id = {};
        _.each((this.team_channels && this.team_channels.listing && this.team_channels.listing.channels) || [], function (ch) {
            channels_by_id[ch.channel_id] = ch;
        });
        var summary = alerts_lib.keyword_alert_summary(item, { channels_by_id: channels_by_id });
        var confirming = this.confirming === 'keyword_delete:' + item.id;
        var is_spike = !!(item.spike_count && item.spike_count >= 2);
        var channel_badges = _.compact(_.map(item.channel_ids || [], function (cid) {
            var ch = channels_by_id[cid];
            return ch ? $.make('span', { className: 'NB-team-alert-badge NB-team-alert-badge-channel' }, ch.name) : null;
        }));
        return $.make('div', {
            className: 'NB-team-keyword-row' + (item.enabled ? '' : ' NB-team-keyword-row-off'),
            'data-alert-id': item.id
        }, _.compact([
            $.make('div', { className: 'NB-team-keyword-row-head' }, _.compact([
                $.make('button', {
                    type: 'button',
                    role: 'switch',
                    'aria-checked': item.enabled ? 'true' : 'false',
                    'aria-label': interpolate(gettext('Enable %(name)s'), { name: item.name }, true),
                    className: 'NB-team-notify-switch NB-team-keyword-toggle' + (item.enabled ? ' NB-active' : ''),
                    'data-alert-id': item.id,
                    disabled: !can_edit || busy
                }, [$.make('span', { className: 'NB-team-notify-switch-knob' })]),
                $.make('div', { className: 'NB-team-keyword-row-main' }, [
                    $.make('div', { className: 'NB-team-keyword-row-title' }, _.compact([
                        this.make_text('NB-team-keyword-name', item.name),
                        $.make('code', { className: 'NB-team-keyword-query' }, item.is_regex ? ('/' + item.query + '/') : ('"' + item.query + '"')),
                        is_spike && $.make('span', { className: 'NB-team-alert-badge NB-team-alert-badge-spike' }, [
                            this.make_glyph('spike'),
                            interpolate(gettext('Spike: %(count)s+ in %(minutes)s min'), {
                                count: item.spike_count,
                                minutes: item.spike_window_minutes || 60
                            }, true)
                        ]),
                        $.make('span', { className: 'NB-team-alert-badge NB-team-alert-badge-folder' },
                            item.folder_title || gettext('All team folders')),
                        item.active_schedule && $.make('span', { className: 'NB-team-alert-badge NB-team-alert-badge-schedule' }, [
                            this.make_glyph('clock'),
                            alerts_lib.active_schedule_summary(item.active_schedule)
                        ])
                    ].concat(channel_badges))),
                    $.make('div', { className: 'NB-team-keyword-row-summary NB-team-notify-quiet', dir: 'auto' }, summary)
                ]),
                can_edit && $.make('div', { className: 'NB-team-keyword-row-actions' }, [
                    this.make_link_button('NB-team-keyword-edit', gettext('Edit')).attr('data-alert-id', item.id),
                    this.make_link_button('NB-team-keyword-delete NB-team-notify-remove-link', gettext('Delete')).attr('data-alert-id', item.id)
                ])
            ])),
            confirming && this.make_confirm([
                $.make('div', interpolate(gettext('Delete %(name)s?'), { name: item.name }, true)),
                this.make_text('NB-team-confirm-detail', gettext('The team will stop receiving alerts from this rule.'))
            ], 'NB-team-keyword-delete-yes', gettext('Delete'), key, { 'data-alert-id': item.id }),
            this.make_error(key)
        ]));
    },

    make_keyword_alert_editor: function (editor, can_edit) {
        var alerts_lib = NEWSBLUR.team_alerts;
        var key = 'keyword_editor';
        var busy = !!this.busy[key];
        var disabled = !can_edit || busy;
        var folders = (this.folders && this.folders.listing && this.folders.listing.folders) || [];
        var channels = (this.team_channels && this.team_channels.listing && this.team_channels.listing.channels) || [];
        var members = (this.team && this.team.members) || [];
        var day_shorts = alerts_lib.day_short_names();
        var tz_list = alerts_lib.timezone_choices(editor.active_timezone, alerts_lib.browser_timezone());
        var audiences = [
            { value: 'everyone', label: gettext('Everyone') },
            { value: 'assigned', label: gettext('Assigned') },
            { value: 'on_duty', label: gettext('On duty') },
            { value: 'chosen', label: gettext('Chosen') },
            { value: 'none', label: gettext('Channels only') }
        ];
        var delivery_channels = [
            { key: 'phone', label: gettext('Phone') },
            { key: 'browser', label: gettext('Browser') },
            { key: 'email', label: gettext('Email') }
        ];
        return $.make('div', { className: 'NB-team-channel-sheet NB-team-keyword-sheet' }, _.compact([
            $.make('button', { type: 'button', className: 'NB-team-channel-sheet-close NB-team-kw-cancel', 'aria-label': gettext('Close') }, [this.make_glyph('x')]),
            this.make_channel_sheet_title(editor.alert_id ? gettext('Edit keyword alert') : gettext('New keyword alert')),
            $.make('div', { className: 'NB-team-kw-grid' }, [
                $.make('div', { className: 'NB-team-kw-field' }, [
                    $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-kw-name' }, gettext('Alert name')),
                    $.make('input', {
                        type: 'text',
                        id: 'NB-team-kw-name',
                        className: 'NB-team-input NB-team-kw-name',
                        maxlength: 120,
                        value: editor.name || '',
                        placeholder: gettext('e.g. Regulatory filings'),
                        disabled: disabled
                    })
                ]),
                $.make('div', { className: 'NB-team-kw-field' }, [
                    $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-kw-query' }, gettext('Keyword, phrase, or regex')),
                    $.make('div', { className: 'NB-team-kw-query-row' }, [
                        $.make('input', {
                            type: 'text',
                            id: 'NB-team-kw-query',
                            className: 'NB-team-input NB-team-kw-query',
                            maxlength: 300,
                            value: editor.query || '',
                            placeholder: editor.is_regex ? 'acquisition|merger' : gettext('e.g. antitrust'),
                            disabled: disabled
                        }),
                        $.make('label', { className: 'NB-team-kw-check' }, [
                            $.make('input', { type: 'checkbox', className: 'NB-team-kw-regex', checked: !!editor.is_regex, disabled: disabled }),
                            $.make('span', gettext('Regex'))
                        ])
                    ])
                ])
            ]),
            $.make('div', { className: 'NB-team-kw-section' }, [
                $.make('div', { className: 'NB-team-field-label' }, gettext('Match in')),
                $.make('div', { className: 'NB-pref-chips NB-team-kw-fields' }, _.map(alerts_lib.MATCH_FIELDS, function (field) {
                    var on = _.contains(editor.match_fields || ['title', 'text'], field);
                    var id = 'NB-team-kw-field-' + field;
                    return $.make('div', { className: 'NB-pref-chip' }, [
                        $.make('input', { type: 'checkbox', id: id, className: 'NB-team-kw-match-field', 'data-field': field, checked: on, disabled: disabled }),
                        $.make('label', { 'for': id }, alerts_lib.match_field_label(field))
                    ]);
                }))
            ]),
            $.make('div', { className: 'NB-team-kw-section' }, [
                $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-kw-folder' }, gettext('Scope')),
                $.make('select', { id: 'NB-team-kw-folder', className: 'NB-team-kw-folder', disabled: disabled }, [
                    $.make('option', { value: '', selected: !editor.folder_id }, gettext('All team folders'))
                ].concat(_.map(folders, function (f) {
                    return $.make('option', { value: String(f.id), selected: String(editor.folder_id || '') === String(f.id) }, f.title);
                })))
            ]),
            $.make('div', { className: 'NB-team-kw-section' }, _.compact([
                $.make('label', { className: 'NB-team-kw-check NB-team-kw-section-toggle' }, [
                    $.make('input', { type: 'checkbox', className: 'NB-team-kw-spike-toggle', checked: !!editor.spike_enabled, disabled: disabled }),
                    $.make('b', gettext('Spike mode (alert on bursts instead of every match)'))
                ]),
                editor.spike_enabled && $.make('div', { className: 'NB-team-kw-spike-inputs' }, [
                    $.make('label', { className: 'NB-team-kw-num' }, [
                        $.make('span', gettext('Threshold (stories)')),
                        $.make('input', { type: 'number', min: 2, max: 500, className: 'NB-team-input NB-team-kw-spike-count', value: editor.spike_count || 5, disabled: disabled })
                    ]),
                    $.make('label', { className: 'NB-team-kw-num' }, [
                        $.make('span', gettext('Window (min)')),
                        $.make('input', { type: 'number', min: 5, max: 1440, className: 'NB-team-input NB-team-kw-spike-window', value: editor.spike_window_minutes || 60, disabled: disabled })
                    ]),
                    $.make('label', { className: 'NB-team-kw-num' }, [
                        $.make('span', gettext('Cooldown (min)')),
                        $.make('input', { type: 'number', min: 5, max: 1440, className: 'NB-team-input NB-team-kw-spike-cooldown', value: editor.spike_cooldown_minutes || 60, disabled: disabled })
                    ])
                ])
            ])),
            $.make('div', { className: 'NB-team-kw-section' }, _.compact([
                $.make('div', { className: 'NB-team-field-label' }, gettext('Who gets alerted')),
                $.make('div', { className: 'NB-team-segmented NB-team-kw-audiences', role: 'group', 'aria-label': gettext('Who gets alerted') },
                    _.map(audiences, function (opt) {
                        var active = (editor.audience || 'everyone') === opt.value;
                        return $.make('button', {
                            type: 'button',
                            className: 'NB-team-kw-audience' + (active ? ' NB-active' : ''),
                            'data-audience': opt.value,
                            'aria-pressed': active ? 'true' : 'false',
                            disabled: disabled
                        }, opt.label);
                    })),
                editor.audience === 'chosen' && $.make('div', { className: 'NB-pref-chips NB-team-person-chips' }, _.map(members, function (m) {
                    var on = _.contains(editor.user_ids || [], m.user_id);
                    var id = 'NB-team-kw-user-' + m.user_id;
                    return $.make('div', { className: 'NB-pref-chip NB-team-person-chip' }, [
                        $.make('input', { type: 'checkbox', id: id, className: 'NB-team-kw-user', 'data-user-id': m.user_id, checked: on, disabled: disabled }),
                        $.make('label', { 'for': id }, [this.make_face(m, true), this.make_text('NB-team-chip-name', m.username)])
                    ]);
                }, this))
            ])),
            editor.audience !== 'none' && $.make('div', { className: 'NB-team-kw-section' }, [
                $.make('div', { className: 'NB-team-field-label' }, gettext('Personal delivery')),
                $.make('div', { className: 'NB-pref-chips' }, _.map(delivery_channels, function (ch) {
                    var id = 'NB-team-kw-delivery-' + ch.key;
                    return $.make('div', { className: 'NB-pref-chip' }, [
                        $.make('input', { type: 'checkbox', id: id, className: 'NB-team-kw-delivery', 'data-channel': ch.key, checked: !!editor[ch.key], disabled: disabled }),
                        $.make('label', { 'for': id }, [this.make_glyph(ch.key), ch.label])
                    ]);
                }, this))
            ]),
            channels.length > 0 && $.make('div', { className: 'NB-team-kw-section' }, [
                $.make('div', { className: 'NB-team-field-label' }, gettext('Also post to team channels')),
                $.make('div', { className: 'NB-pref-chips' }, _.map(channels, function (ch) {
                    var on = _.contains(editor.channel_ids || [], ch.channel_id);
                    var id = 'NB-team-kw-ch-' + ch.channel_id;
                    return $.make('div', { className: 'NB-pref-chip' }, [
                        $.make('input', { type: 'checkbox', id: id, className: 'NB-team-kw-channel', 'data-channel-id': ch.channel_id, checked: on, disabled: disabled }),
                        $.make('label', { 'for': id }, [this.make_glyph(alerts_lib.channel_kind_glyph(ch.kind)), this.make_text('', ch.name)])
                    ]);
                }, this))
            ]),
            $.make('div', { className: 'NB-team-kw-section' }, _.compact([
                $.make('label', { className: 'NB-team-kw-check NB-team-kw-section-toggle' }, [
                    $.make('input', { type: 'checkbox', className: 'NB-team-kw-active-toggle', checked: !!editor.active_enabled, disabled: disabled }),
                    $.make('b', gettext('Restrict to active hours'))
                ]),
                editor.active_enabled && $.make('div', { className: 'NB-team-active-schedule-editor' }, [
                    $.make('div', { className: 'NB-team-day-pills', role: 'group', 'aria-label': gettext('Active days') },
                        _.map(alerts_lib.DAY_BITS, function (bit, idx) {
                            var on = alerts_lib.has_day(editor.active_days, bit);
                            return $.make('button', {
                                type: 'button',
                                className: 'NB-team-day-pill NB-team-kw-active-day' + (on ? ' NB-active' : ''),
                                'data-day-bit': String(bit),
                                'aria-pressed': on ? 'true' : 'false',
                                'aria-label': day_shorts[idx],
                                disabled: disabled
                            }, day_shorts[idx]);
                        })),
                    $.make('div', { className: 'NB-team-active-schedule-times' }, [
                        $.make('input', { type: 'time', className: 'NB-team-input NB-team-kw-active-start', value: editor.active_start || '09:00', disabled: disabled, 'aria-label': gettext('Active hours start time') }),
                        $.make('span', { className: 'NB-team-shift-dash' }, '–'),
                        $.make('input', { type: 'time', className: 'NB-team-input NB-team-kw-active-end', value: editor.active_end || '17:00', disabled: disabled, 'aria-label': gettext('Active hours end time') }),
                        $.make('select', { className: 'NB-team-kw-active-tz', disabled: disabled, 'aria-label': gettext('Active hours timezone') }, _.map(tz_list, function (tz) {
                            return $.make('option', { value: tz, selected: tz === editor.active_timezone }, tz);
                        }))
                    ])
                ])
            ])),
            this.make_error(key),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-kw-save', busy ? gettext('Saving...') : gettext('Save alert'), { color: 'green', disabled: disabled }),
                this.make_button('NB-team-kw-cancel', gettext('Cancel'), { disabled: busy })
            ])
        ]));
    },

    open_keyword_alert_editor: function (alert_item) {
        var alerts_lib = NEWSBLUR.team_alerts;
        if (!alerts_lib) return;
        this.alert_view = this.alert_view || {};
        this.want_team_folders();
        delete this.errors.keyword_editor;
        if (alert_item) {
            var sched = alert_item.active_schedule;
            this.alert_view.keyword_editor = {
                alert_id: alert_item.id,
                name: alert_item.name || '',
                query: alert_item.query || '',
                is_regex: !!alert_item.is_regex,
                match_fields: (alert_item.match_fields || ['title', 'text']).slice(),
                folder_id: alert_item.folder_id || '',
                enabled: alert_item.enabled !== false,
                spike_enabled: !!(alert_item.spike_count && alert_item.spike_count >= 2),
                spike_count: alert_item.spike_count || 5,
                spike_window_minutes: alert_item.spike_window_minutes || 60,
                spike_cooldown_minutes: alert_item.spike_cooldown_minutes || 60,
                audience: alert_item.audience || 'everyone',
                user_ids: (alert_item.user_ids || []).slice(),
                phone: !!alert_item.phone,
                browser: !!alert_item.browser,
                email: !!alert_item.email,
                channel_ids: (alert_item.channel_ids || []).slice(),
                active_enabled: !!sched,
                active_days: sched ? sched.days : alerts_lib.WEEKDAYS,
                active_start: sched ? alerts_lib.minute_to_hhmm(sched.start_minute) : '09:00',
                active_end: sched ? alerts_lib.minute_to_hhmm(sched.end_minute) : '17:00',
                active_timezone: (sched && sched.timezone) || alerts_lib.browser_timezone()
            };
        } else {
            this.alert_view.keyword_editor = {
                alert_id: null,
                name: '',
                query: '',
                is_regex: false,
                match_fields: ['title', 'text'],
                folder_id: '',
                enabled: true,
                spike_enabled: false,
                spike_count: 5,
                spike_window_minutes: 60,
                spike_cooldown_minutes: 60,
                audience: 'everyone',
                user_ids: [],
                phone: true,
                browser: true,
                email: false,
                channel_ids: [],
                active_enabled: false,
                active_days: alerts_lib.WEEKDAYS,
                active_start: '09:00',
                active_end: '17:00',
                active_timezone: alerts_lib.browser_timezone()
            };
        }
        this.scroll_notify_to = '.NB-team-keyword-sheet';
        this.render();
    },

    close_keyword_alert_editor: function () {
        if (this.alert_view) this.alert_view.keyword_editor = null;
        delete this.errors.keyword_editor;
        this.render();
    },

    save_keyword_alert: function () {
        var alerts_lib = NEWSBLUR.team_alerts;
        var editor = this.alert_view && this.alert_view.keyword_editor;
        if (!alerts_lib || !editor || !this.team || this.busy.keyword_editor) return;
        var draft = {
            name: editor.name,
            query: editor.query,
            is_regex: !!editor.is_regex,
            match_fields: editor.match_fields,
            spike_enabled: !!editor.spike_enabled,
            spike_count: editor.spike_count,
            spike_window_minutes: editor.spike_window_minutes,
            spike_cooldown_minutes: editor.spike_cooldown_minutes,
            audience: editor.audience,
            user_ids: editor.user_ids,
            active_enabled: !!editor.active_enabled,
            active_days: editor.active_days,
            active_start_minute: editor.active_enabled ? editor.active_start : '',
            active_end_minute: editor.active_enabled ? editor.active_end : '',
            active_timezone: editor.active_enabled ? editor.active_timezone : ''
        };
        var check = alerts_lib.validate_keyword_alert(draft);
        if (!check.valid) {
            this.errors.keyword_editor = check.error;
            this.render();
            return;
        }
        var payload = {
            name: $.trim(String(editor.name || '')),
            query: $.trim(String(editor.query || '')),
            is_regex: editor.is_regex ? 1 : 0,
            match_fields: editor.match_fields && editor.match_fields.length ? editor.match_fields : ['title', 'text'],
            folder_id: editor.folder_id || '',
            enabled: editor.enabled === false ? 0 : 1,
            spike_count: editor.spike_enabled ? parseInt(editor.spike_count, 10) : '',
            spike_window_minutes: editor.spike_enabled ? parseInt(editor.spike_window_minutes, 10) : '',
            spike_cooldown_minutes: editor.spike_enabled ? parseInt(editor.spike_cooldown_minutes, 10) : '60',
            audience: editor.audience || 'everyone',
            user_ids: editor.audience === 'chosen' ? (editor.user_ids || []) : [],
            phone: editor.phone ? 1 : 0,
            browser: editor.browser ? 1 : 0,
            email: editor.email ? 1 : 0,
            channel_ids: editor.channel_ids || [],
            active_days: editor.active_enabled ? parseInt(editor.active_days, 10) : '',
            active_start_minute: editor.active_enabled ? alerts_lib.parse_time(editor.active_start) : '',
            active_end_minute: editor.active_enabled ? alerts_lib.parse_time(editor.active_end) : '',
            active_timezone: editor.active_enabled ? (editor.active_timezone || 'UTC') : ''
        };
        if (editor.alert_id) payload.alert_id = editor.alert_id;
        this.busy.keyword_editor = true;
        delete this.errors.keyword_editor;
        this.set_status('saving', gettext('Saving...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy.keyword_editor;
            this.errors.keyword_editor = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_keyword_alert(this.team.id, payload, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy.keyword_editor;
            if (_.isArray(res.alerts)) this.team_alerts.keyword_alerts = res.alerts;
            this.alert_view.keyword_editor = null;
            this.activity.stale = true;
            this.set_status('saved', gettext('Saved'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    toggle_keyword_alert_enabled: function (alert_id) {
        var list = (this.team_alerts && this.team_alerts.keyword_alerts) || [];
        var item = _.find(list, function (a) { return a.id === alert_id; });
        if (!item || !this.team || this.busy['kw:' + alert_id]) return;
        var key = 'kw:' + alert_id;
        var sched = item.active_schedule;
        var payload = {
            alert_id: item.id,
            name: item.name,
            query: item.query,
            is_regex: item.is_regex ? 1 : 0,
            match_fields: item.match_fields || ['title', 'text'],
            folder_id: item.folder_id || '',
            enabled: item.enabled ? 0 : 1,
            spike_count: item.spike_count || '',
            spike_window_minutes: item.spike_window_minutes || '',
            spike_cooldown_minutes: item.spike_cooldown_minutes || 60,
            audience: item.audience || 'everyone',
            user_ids: item.user_ids || [],
            phone: item.phone ? 1 : 0,
            browser: item.browser ? 1 : 0,
            email: item.email ? 1 : 0,
            channel_ids: item.channel_ids || [],
            active_days: sched ? sched.days : '',
            active_start_minute: sched ? sched.start_minute : '',
            active_end_minute: sched ? sched.end_minute : '',
            active_timezone: sched ? sched.timezone : ''
        };
        this.busy[key] = true;
        delete this.errors[key];
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy[key];
            this.errors[key] = this.failure_message(res);
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_keyword_alert(this.team.id, payload, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy[key];
            if (_.isArray(res.alerts)) this.team_alerts.keyword_alerts = res.alerts;
            this.set_status('saved', gettext('Saved'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    delete_keyword_alert: function (alert_id) {
        var key = 'kw:' + alert_id;
        if (!this.team || this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy[key];
            this.errors[key] = this.failure_message(res);
            if (!this.closed) this.render();
        }, this);
        this.model.delete_team_keyword_alert(this.team.id, alert_id, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy[key];
            this.confirming = null;
            if (_.isArray(res.alerts)) this.team_alerts.keyword_alerts = res.alerts;
            this.activity.stale = true;
            this.set_status('saved', gettext('Removed'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    // reader_team.js: Quiet hours & Delivery controls group (Step 19): team-wide quiet hours, personal quiet
    // hours, duplicate story collapsing, and broken feed alerts + optional channels + active outages list.
    make_quiet_and_delivery_group: function () {
        var alerts_lib = NEWSBLUR.team_alerts;
        if (!alerts_lib || !this.team_alerts) return null;
        var can_edit_team = !!(this.team && this.team.status === 'active');
        var qh = this.team_alerts.quiet_hours || { team: null, personal: null, can_edit_team: can_edit_team };
        var settings = this.team_alerts.settings || {
            dedup_alerts: true,
            broken_feed_alerts: true,
            broken_feed_channel_ids: [],
            can_edit: can_edit_team,
            broken_feeds: []
        };
        var editable = can_edit_team && settings.can_edit !== false;
        var channels = (this.team_channels && this.team_channels.listing && this.team_channels.listing.channels) || [];
        var broken_feeds = settings.broken_feeds || [];
        var dedup_busy = !!this.busy.dedup_alerts;
        var broken_busy = !!this.busy.broken_feed_alerts;
        var rows = [
            this.make_quiet_hours_row('team', qh.team, can_edit_team && qh.can_edit_team !== false),
            this.make_quiet_hours_row('personal', qh.personal, can_edit_team),
            this.make_row('NB-team-dedup-row', gettext('Duplicate story collapsing'),
                gettext('When the same story arrives in more than one team feed, send only the first alert and skip duplicates.'),
                _.compact([
                    $.make('div', { className: 'NB-team-delivery-toggle-line' }, [
                        $.make('button', {
                            type: 'button',
                            role: 'switch',
                            'aria-checked': settings.dedup_alerts ? 'true' : 'false',
                            'aria-label': gettext('Collapse duplicate story alerts'),
                            className: 'NB-team-notify-switch NB-team-dedup-switch' + (settings.dedup_alerts ? ' NB-active' : ''),
                            disabled: !editable || dedup_busy
                        }, [$.make('span', { className: 'NB-team-notify-switch-knob' })]),
                        $.make('span', { className: 'NB-team-delivery-toggle-label' },
                            settings.dedup_alerts ? gettext('On — duplicate alerts are skipped') : gettext('Off — every matching feed sends its own alert'))
                    ]),
                    this.make_error('dedup_alerts')
                ])),
            this.make_row('NB-team-broken-feeds-row', gettext('Broken feed alerts'),
                gettext('Alert the team when a feed fails to fetch for 24 hours or goes unexpectedly quiet.'),
                _.compact([
                    $.make('div', { className: 'NB-team-delivery-toggle-line' }, [
                        $.make('button', {
                            type: 'button',
                            role: 'switch',
                            'aria-checked': settings.broken_feed_alerts ? 'true' : 'false',
                            'aria-label': gettext('Enable broken feed alerts'),
                            className: 'NB-team-notify-switch NB-team-broken-switch' + (settings.broken_feed_alerts ? ' NB-active' : ''),
                            disabled: !editable || broken_busy
                        }, [$.make('span', { className: 'NB-team-notify-switch-knob' })]),
                        $.make('span', { className: 'NB-team-delivery-toggle-label' },
                            settings.broken_feed_alerts ? gettext('On — watching all team feeds') : gettext('Off'))
                    ]),
                    settings.broken_feed_alerts && channels.length > 0 && $.make('div', { className: 'NB-team-broken-channels' }, [
                        $.make('div', { className: 'NB-team-field-label' }, gettext('Also post broken feed alerts to')),
                        $.make('div', { className: 'NB-pref-chips' }, _.map(channels, function (ch) {
                            var on = _.contains(settings.broken_feed_channel_ids || [], ch.channel_id);
                            var id = 'NB-team-broken-ch-' + ch.channel_id;
                            return $.make('div', { className: 'NB-pref-chip' }, [
                                $.make('input', {
                                    type: 'checkbox',
                                    id: id,
                                    className: 'NB-team-broken-channel-input',
                                    'data-channel-id': ch.channel_id,
                                    checked: on,
                                    disabled: !editable || broken_busy
                                }),
                                $.make('label', { 'for': id }, [this.make_glyph(alerts_lib.channel_kind_glyph(ch.kind)), this.make_text('', ch.name)])
                            ]);
                        }, this))
                    ]),
                    settings.broken_feed_alerts && (broken_feeds.length ?
                        $.make('div', { className: 'NB-team-broken-feeds-list' }, _.map(broken_feeds, function (item) {
                            return $.make('div', { className: 'NB-team-broken-feed-item', 'data-feed-id': item.feed_id }, [
                                this.make_glyph('warning'),
                                $.make('div', { className: 'NB-team-broken-feed-text' }, [
                                    this.make_text('NB-team-broken-feed-title', item.feed_title || gettext('A team feed')),
                                    $.make('span', { className: 'NB-team-broken-feed-reason' }, alerts_lib.broken_feed_summary(item))
                                ])
                            ]);
                        }, this)) :
                        $.make('div', { className: 'NB-team-broken-feeds-healthy NB-team-notify-quiet' }, [
                            this.make_glyph('check'),
                            $.make('span', gettext('All team feeds look healthy.'))
                        ])),
                    this.make_error('broken_feed_alerts')
                ]))
        ];
        return $.make('div', { className: 'NB-preference-group NB-team-alerts-delivery' }, [
            $.make('div', { className: 'NB-preference-group-title' }, gettext('Quiet hours & delivery')),
            $.make('div', { className: 'NB-preference-group-rows' }, rows)
        ]);
    },

    quiet_draft_for: function (scope, saved_win) {
        var alerts_lib = NEWSBLUR.team_alerts;
        this.alert_view = this.alert_view || {};
        var prop = scope === 'team' ? 'team_quiet_draft' : 'personal_quiet_draft';
        if (this.alert_view[prop]) return this.alert_view[prop];
        if (saved_win) {
            return {
                enabled: true,
                start: alerts_lib.minute_to_hhmm(saved_win.start_minute),
                end: alerts_lib.minute_to_hhmm(saved_win.end_minute),
                timezone: saved_win.timezone || alerts_lib.browser_timezone()
            };
        }
        return {
            enabled: false,
            start: '22:00',
            end: '07:00',
            timezone: alerts_lib.browser_timezone()
        };
    },

    make_quiet_hours_row: function (scope, saved_win, editable) {
        var alerts_lib = NEWSBLUR.team_alerts;
        var is_team = scope === 'team';
        var key = 'quiet_' + scope;
        var busy = !!this.busy[key];
        var draft = this.quiet_draft_for(scope, saved_win);
        var on = !!draft.enabled;
        var summary = alerts_lib.quiet_hours_summary(saved_win);
        var tz_list = alerts_lib.timezone_choices(draft.timezone, alerts_lib.browser_timezone());
        var title = is_team ? gettext('Team quiet hours') : gettext('Your personal quiet hours');
        var subtitle = is_team ?
            gettext('Held stories flush as a summary when quiet hours end. Only unread escalations and PagerDuty/Opsgenie bypass quiet hours.') :
            gettext('Your own quiet hours across all team alerts. Held stories arrive in a summary when your window ends.');
        return this.make_row('NB-team-quiet-' + scope + '-row', title, subtitle, _.compact([
            $.make('div', { className: 'NB-team-delivery-toggle-line' }, [
                $.make('button', {
                    type: 'button',
                    role: 'switch',
                    'aria-checked': on ? 'true' : 'false',
                    'aria-label': title,
                    className: 'NB-team-notify-switch NB-team-quiet-toggle' + (on ? ' NB-active' : ''),
                    'data-scope': scope,
                    disabled: !editable || busy
                }, [$.make('span', { className: 'NB-team-notify-switch-knob' })]),
                $.make('span', { className: 'NB-team-quiet-status-badge' + (saved_win ? ' NB-active' : '') }, [
                    this.make_glyph('moon'),
                    summary
                ])
            ]),
            on && $.make('div', { className: 'NB-team-quiet-controls' }, _.compact([
                $.make('input', {
                    type: 'time',
                    className: 'NB-team-input NB-team-quiet-start',
                    'data-scope': scope,
                    value: draft.start,
                    disabled: !editable || busy,
                    'aria-label': gettext('Quiet hours start time')
                }),
                $.make('span', { className: 'NB-team-shift-dash' }, '–'),
                $.make('input', {
                    type: 'time',
                    className: 'NB-team-input NB-team-quiet-end',
                    'data-scope': scope,
                    value: draft.end,
                    disabled: !editable || busy,
                    'aria-label': gettext('Quiet hours end time')
                }),
                $.make('select', {
                    className: 'NB-team-quiet-tz',
                    'data-scope': scope,
                    disabled: !editable || busy,
                    'aria-label': gettext('Quiet hours timezone')
                }, _.map(tz_list, function (tz) {
                    return $.make('option', { value: tz, selected: tz === draft.timezone }, tz);
                })),
                this.make_button('NB-team-quiet-save', busy ? gettext('Saving...') : gettext('Save'), { color: 'green', disabled: !editable || busy })
                    .attr('data-scope', scope),
                saved_win && this.make_link_button('NB-team-quiet-clear', gettext('Clear')).attr('data-scope', scope)
            ])),
            this.make_error(key)
        ]));
    },

    toggle_quiet_hours: function (scope) {
        var alerts_lib = NEWSBLUR.team_alerts;
        if (!alerts_lib || !this.team) return;
        this.alert_view = this.alert_view || {};
        var prop = scope === 'team' ? 'team_quiet_draft' : 'personal_quiet_draft';
        var saved = this.team_alerts && this.team_alerts.quiet_hours && this.team_alerts.quiet_hours[scope];
        var draft = this.quiet_draft_for(scope, saved);
        if (!draft.enabled) {
            this.alert_view[prop] = {
                enabled: true,
                start: draft.start || '22:00',
                end: draft.end || '07:00',
                timezone: draft.timezone || alerts_lib.browser_timezone()
            };
            delete this.errors['quiet_' + scope];
            this.render();
            return;
        }
        if (saved) {
            this.clear_quiet_hours(scope);
        } else {
            this.alert_view[prop] = null;
            delete this.errors['quiet_' + scope];
            this.render();
        }
    },

    save_quiet_hours: function (scope) {
        var alerts_lib = NEWSBLUR.team_alerts;
        var key = 'quiet_' + scope;
        if (!alerts_lib || !this.team || this.busy[key]) return;
        var saved = this.team_alerts && this.team_alerts.quiet_hours && this.team_alerts.quiet_hours[scope];
        var draft = this.quiet_draft_for(scope, saved);
        var check = alerts_lib.validate_window(draft.start, draft.end, draft.timezone);
        if (!check.valid) {
            this.errors[key] = check.error;
            this.render();
            return;
        }
        this.busy[key] = true;
        delete this.errors[key];
        this.set_status('saving', gettext('Saving...'));
        this.render();
        var prop = scope === 'team' ? 'team_quiet_draft' : 'personal_quiet_draft';
        var done_fail = _.bind(function (res) {
            delete this.busy[key];
            this.errors[key] = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_quiet_hours(this.team.id, scope, {
            start_minute: check.start_minute,
            end_minute: check.end_minute,
            timezone: check.timezone
        }, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy[key];
            this.team_alerts.quiet_hours = res;
            this.alert_view[prop] = null;
            this.activity.stale = true;
            this.set_status('saved', gettext('Saved'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    clear_quiet_hours: function (scope) {
        var key = 'quiet_' + scope;
        if (!this.team || this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.set_status('saving', gettext('Saving...'));
        this.render();
        var prop = scope === 'team' ? 'team_quiet_draft' : 'personal_quiet_draft';
        var done_fail = _.bind(function (res) {
            delete this.busy[key];
            this.errors[key] = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_quiet_hours(this.team.id, scope, {
            start_minute: '',
            end_minute: '',
            timezone: ''
        }, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy[key];
            this.team_alerts.quiet_hours = res;
            this.alert_view[prop] = null;
            this.activity.stale = true;
            this.set_status('saved', gettext('Cleared'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    save_alert_setting_patch: function (key, patch) {
        if (!this.team || this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.set_status('saving', gettext('Saving...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy[key];
            this.errors[key] = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_alert_settings(this.team.id, patch, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy[key];
            this.team_alerts.settings = res;
            this.activity.stale = true;
            this.set_status('saved', gettext('Saved'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    toggle_dedup_alerts: function () {
        var cur = this.team_alerts && this.team_alerts.settings ? this.team_alerts.settings.dedup_alerts !== false : true;
        this.save_alert_setting_patch('dedup_alerts', { dedup_alerts: cur ? 0 : 1 });
    },

    toggle_broken_feed_alerts: function () {
        var cur = this.team_alerts && this.team_alerts.settings ? this.team_alerts.settings.broken_feed_alerts !== false : true;
        this.save_alert_setting_patch('broken_feed_alerts', { broken_feed_alerts: cur ? 0 : 1 });
    },

    toggle_broken_feed_channel: function (channel_id) {
        var settings = (this.team_alerts && this.team_alerts.settings) || {};
        var cur = (settings.broken_feed_channel_ids || []).slice();
        var next = _.contains(cur, channel_id) ? _.without(cur, channel_id) : cur.concat([channel_id]);
        this.save_alert_setting_patch('broken_feed_alerts', { broken_feed_channel_ids: next });
    },

    // reader_team.js: the checkup's layout is the person's own, kept in their preferences so it holds after a reload,
    // and every teammate picks their own; it is not the team's.
    set_notify_layout: function (layout) {
        if (layout == this.notify_view.layout) return;
        this.notify_view.layout = layout;
        this.notify_view.detail = null;
        NEWSBLUR.assets.preference('team_notify_checkup', layout);
        this.render();
    },

    // reader_team.js: opens a teammate's, a cell's or a channel's details under the checkup, or closes them when they
    // are already open. The keyboard goes to the details' Close, and back to what opened them when they close.
    toggle_notify_detail: function (detail) {
        var current = this.notify_view.detail;
        var same = !!current && current.kind == detail.kind && current.user_id === detail.user_id &&
            current.rule_id === detail.rule_id && current.channel === detail.channel;
        this.notify_view.detail = same ? null : detail;
        this.focus_after_render = same ? detail.focus : 'notify-detail-close';
        this.scroll_notify_to = same ? null : '.NB-team-notify-popover';
        this.render();
    },

    close_notify_detail: function () {
        var detail = this.notify_view.detail;
        this.notify_view.detail = null;
        this.focus_after_render = detail && detail.focus;
        this.render();
    },

    // reader_team.js: what was just opened in the tab comes into view.
    show_notify_opened: function ($tab) {
        // reader_team.js: a rule's column, lit once when its Reach opened the checkup (open_rule_checkup), comes
        // into view once the checkup draws it.
        if (this.notify_view.lit_rule) {
            var $lit = $('.NB-team-notify-matrix th.NB-team-notify-lit', $tab);
            if ($lit.length) {
                this.notify_view.lit_rule = null;
                if ($lit[0].scrollIntoView) $lit[0].scrollIntoView({ block: 'nearest', inline: 'center' });
            }
        }
        if (!this.scroll_notify_to) return;
        var $opened = $(this.scroll_notify_to, $tab);
        this.scroll_notify_to = null;
        if ($opened.length && $opened[0].scrollIntoView) $opened[0].scrollIntoView({ block: 'nearest' });
    },

    // reader_team.js: the owner's limit saves as it changes (apps/team/views.py notification_limits), which answers
    // with the tab's listing as it is after. A value the server refuses shows its message under the field, and the
    // field goes back to the saved value. A change made while one is out is sent once that one is in.
    save_notify_limit: function (name) {
        var listing = this.notify.listing;
        var row = listing && _.find(NEWSBLUR.team_notifications.limit_rows(listing), function (item) { return item.name == name; });
        if (!row || !listing.can_set_limits) return;
        var key = 'limit:' + name;
        var $field = $('[data-draft="' + key + '"]', this.$modal);
        var typed = $.trim(String($field.length ? $field.val() : ''));
        if (typed === String(row.value)) return;
        if (this.busy[key]) {
            this.notify_limit_again = _.union(this.notify_limit_again || [], [name]);
            return;
        }
        var data = {};
        data[name] = typed;
        this.notify_changes = (this.notify_changes || 0) + 1;
        this.notify_saves_out = (this.notify_saves_out || 0) + 1;
        var after = function () {
            this.notify_saves_out -= 1;
            this.forget_draft(key, typed);
            if (!_.contains(this.notify_limit_again || [], name)) return;
            this.notify_limit_again = _.without(this.notify_limit_again, name);
            _.defer(_.bind(this.save_notify_limit, this, name));
        };
        this.act(key, 'notifications/limits', data, {
            success: function (response) {
                this.take_notify_listing(response);
                after.call(this);
            },
            failure: function () {
                after.call(this);
            }
        });
    },

    // reader_team.js: "Back to NewsBlur's defaults" sends every limit drawn empty, which the server reads as
    // NewsBlur's defaults.
    reset_notify_limits: function () {
        var listing = this.notify.listing;
        if (!listing || !listing.can_set_limits) return;
        var data = {};
        _.each(NEWSBLUR.team_notifications.SHOWN_LIMITS, function (name) { data[name] = ''; });
        if (this.busy.limits_defaults) return;
        this.notify_changes = (this.notify_changes || 0) + 1;
        this.notify_saves_out = (this.notify_saves_out || 0) + 1;
        this.focus_after_render = 'limit:' + NEWSBLUR.team_notifications.SHOWN_LIMITS[0];
        this.act('limits_defaults', 'notifications/limits', data, {
            success: function (response) {
                this.notify_saves_out -= 1;
                _.each(NEWSBLUR.team_notifications.SHOWN_LIMITS, function (name) {
                    this.forget_draft('limit:' + name);
                    delete this.errors['limit:' + name];
                }, this);
                this.take_notify_listing(response);
            },
            failure: function () {
                this.notify_saves_out -= 1;
            }
        });
    },

    take_notify_listing: function (response) {
        if (response && _.isArray(response.rules)) this.notify.listing = response;
    },

    // reader_team.js: the test sheet opens at the top of the Checkup group, to the reader alone, or to one teammate
    // when it was opened from their line in the callout or their details.
    open_notify_test: function (user_id) {
        this.stop_notify_test();
        var to_someone = _.isNumber(user_id) && user_id !== NEWSBLUR.Globals.user_id;
        this.notify_test = { stage: 'compose', to: to_someone ? 'choose' : 'me', chosen: to_someone ? [user_id] : [], refusal: null };
        this.focus_after_render = 'notify-test-send';
        this.scroll_notify_to = '.NB-team-notify-test';
        this.render();
    },

    // reader_team.js: the dialog has finished opening (runner's onOpen). Nothing drawn while it was hidden can take
    // focus or scroll, so a place's Notifications group the dialog was opened on (options.notify, after_render) and the
    // test sheet it was opened with (options.test_me) come into view now, if they were drawn first.
    dialog_shown: function () {
        this.on_screen = true;
        var test_me = this.want_test_me();
        if (test_me || (this.scroll_to_notify && this.folder_view && this.notify.listing)) this.render();
    },

    // reader_team.js: the test sheet the dialog opened with comes into view with its Send focused, once the tab has
    // drawn it and the dialog shows.
    want_test_me: function () {
        if (!this.test_me_waiting || !this.on_screen || !this.notify.listing) return false;
        this.test_me_waiting = false;
        this.focus_after_render = 'notify-test-send';
        this.scroll_notify_to = '.NB-team-notify-test';
        return true;
    },

    close_notify_test: function () {
        this.stop_notify_test();
        this.notify_test = null;
        this.focus_after_render = 'notify-test-open';
        this.render();
    },

    stop_notify_test: function () {
        if (this.notify_test_timer) clearTimeout(this.notify_test_timer);
        if (this.notify_test_redraw) clearTimeout(this.notify_test_redraw);
        this.notify_test_timer = null;
        this.notify_test_redraw = null;
    },

    // reader_team.js: sends the test (apps/team/views.py notification_test), to the reader, the teammates chosen or
    // everyone. A refusal stays on the sheet with when to try again; a test that went out shows its results and reads
    // them as they come (load_notify_test).
    send_notify_test: function () {
        var test = this.notify_test;
        if (!test || test.stage != 'compose' || this.busy.notify_test || !this.team) return;
        var params = { team_id: this.team.id };
        if (test.to == 'everyone') {
            params.everyone = 1;
        } else if (test.to == 'choose') {
            if (!test.chosen.length) return;
            params.user_ids = test.chosen.slice();
        } else {
            params.user_ids = [NEWSBLUR.Globals.user_id];
        }
        this.busy.notify_test = true;
        test.refusal = null;
        this.render();
        var refused = _.bind(function (response) {
            delete this.busy.notify_test;
            if (this.closed || this.notify_test !== test) return;
            test.refusal = { message: this.failure_message(response), retry_date: response && response.retry_date };
            this.render();
        }, this);
        this.model.team_action('notifications/test', params, _.bind(function (response) {
            if (!response || (_.isNumber(response.code) && response.code < 0)) {
                refused(response);
                return;
            }
            delete this.busy.notify_test;
            if (this.closed || this.notify_test !== test) return;
            test.stage = 'results';
            test.answer = response;
            test.test_id = response.test_id;
            test.sent_at = Date.now();
            test.result = null;
            this.activity.stale = true;
            this.focus_after_render = 'notify-test-done';
            this.render();
            this.load_notify_test();
        }, this), refused);
    },

    // reader_team.js: reads a sent test's results (apps/team/views.py notification_test), then asks again in a moment
    // while they can still change (schedule_notify_test). The first answer says how far the reader's clock is from the
    // server's (notify_test_now).
    load_notify_test: function () {
        var test = this.notify_test;
        if (this.closed || !this.team || !test || !test.test_id) return;
        if (test.loading) {
            test.again = true;
            return;
        }
        test.loading = true;
        test.again = false;
        clearTimeout(this.notify_test_timer);
        var settle = _.bind(function (data) {
            test.loading = false;
            if (this.closed || this.notify_test !== test) return;
            if (data && data.code == 1 && data.test) {
                test.result = data.test;
                test.error = null;
                var created = NEWSBLUR.team_notifications.parse_date(data.test.created_date);
                if (created && !_.isNumber(test.skew)) test.skew = created.getTime() - test.sent_at;
            } else {
                test.error = this.failure_message(data);
            }
            if (test.again) {
                this.load_notify_test();
                return;
            }
            this.render();
            this.schedule_notify_test();
        }, this);
        this.model.fetch_team_notification_test(this.team.id, test.test_id, settle, settle);
    },

    // reader_team.js: the results are asked for again every 5 seconds for 2 minutes from when the test went out,
    // while anything in them can still change (common/team_notifications.js test_settled), as the fallback for the real
    // time message each device's answer sends (heard_team_test). After that, the dialog is drawn once more when a line
    // turns "not received" on its own.
    schedule_notify_test: function () {
        var rules = NEWSBLUR.team_notifications;
        var test = this.notify_test;
        this.stop_notify_test();
        if (this.closed || !test || test.stage != 'results') return;
        var now = this.notify_test_now();
        if (rules.test_settled(test.result, now, this.notify_formats())) return;
        if ((Date.now() - test.sent_at) / 1000 < rules.TEST_WAIT_SECONDS) {
            this.notify_test_timer = setTimeout(_.bind(this.load_notify_test, this), rules.TEST_POLL_SECONDS * 1000);
            return;
        }
        var left = rules.next_change_seconds(test.result, now);
        if (left === null) return;
        this.notify_test_redraw = setTimeout(_.bind(function () {
            this.render();
            this.schedule_notify_test();
        }, this), Math.ceil(left * 1000) + 50);
    },

    // reader_team.js: a device answered a test this person sent: reader.js heard_team_test hears team:test:<test_id> on
    // their own real time channel (contract section 6). The results showing for that test are read again at once; any
    // other test, or a closed dialog, does nothing.
    heard_team_test: function (test_id) {
        var test = this.notify_test;
        if (this.closed || !this.team || !test || test.stage != 'results' || test.test_id !== test_id) return;
        this.load_notify_test();
    },

    bind_notify_events: function (on) {
        var self = this;
        on('.NB-team-notify-retry', function () {
            this.notify.error = null;
            this.notify.checkup_error = null;
            this.render();
            this.load_notifications();
        });
        on('.NB-team-notify-layout', function ($button) { this.set_notify_layout($button.attr('data-value')); });
        on('.NB-team-notify-who', function ($button) {
            var user_id = parseInt($button.attr('data-user-id'), 10);
            this.toggle_notify_detail({ kind: 'person', user_id: user_id, focus: 'notify-who:' + user_id });
        });
        on('button.NB-team-notify-matrix-cell', function ($button) {
            var user_id = parseInt($button.attr('data-user-id'), 10);
            var rule_id = parseInt($button.attr('data-rule-id'), 10);
            this.toggle_notify_detail({ kind: 'cell', user_id: user_id, rule_id: rule_id, focus: 'notify-cell:' + user_id + ':' + rule_id });
        });
        on('.NB-team-notify-cell', function ($button) {
            var user_id = parseInt($button.attr('data-user-id'), 10);
            var channel = $button.attr('data-channel');
            this.toggle_notify_detail({ kind: 'channel', user_id: user_id, channel: channel, focus: 'notify-channel:' + user_id + ':' + channel });
        });
        on('.NB-team-notify-detail-close', function () { this.close_notify_detail(); });
        on('.NB-team-notify-test-open', function () { this.open_notify_test(); });
        on('.NB-team-notify-test-person', function ($button) {
            this.notify_view.detail = null;
            this.open_notify_test(parseInt($button.attr('data-user-id'), 10));
        });
        on('.NB-team-notify-test-to-choice', function ($button) {
            this.notify_test.to = $button.attr('data-value');
            this.notify_test.refusal = null;
            this.render();
        });
        on('.NB-team-notify-test-send', function () { this.send_notify_test(); });
        on('.NB-team-notify-test-cancel, .NB-team-notify-test-done', function () { this.close_notify_test(); });
        on('.NB-team-notify-limits-defaults', function () { this.reset_notify_limits(); });
        on('.NB-team-notify-choose-folder', function () { this.switch_to_tab('folders'); });
        on('.NB-team-notify-rule-row', function ($row) { this.open_rule_row($row); });
        // reader_team.js: a rule row is a button: Enter or Space opens its editor.
        this.$modal.on('keydown', '.NB-team-notify-rule-row', function (e) {
            if (e.which == 13 || e.which == 32) {
                e.preventDefault();
                self.open_rule_row($(this));
            }
        });
        this.$modal.on('change', '.NB-team-notify-test-chip', function () {
            var test = self.notify_test;
            if (!test) return;
            var user_id = parseInt($(this).attr('data-user-id'), 10);
            test.chosen = this.checked ? _.union(test.chosen, [user_id]) : _.without(test.chosen, user_id);
            test.refusal = null;
            self.render();
        });
        this.$modal.on('change', '.NB-team-notify-limit-input', function () {
            self.save_notify_limit($(this).attr('data-limit'));
        });
        this.bind_channel_events(on);
        this.bind_alert_events(on);
        // reader_team.js: Enter saves a limit at once, and Escape puts back the saved one.
        this.$modal.on('keydown', '.NB-team-notify-limit-input', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                self.save_notify_limit($(this).attr('data-limit'));
            } else if (e.which == 27) {
                e.preventDefault();
                e.stopPropagation();
                $(this).val($(this).attr('data-saved'));
                delete self.drafts[$(this).attr('data-draft')];
                $(this).blur();
            }
        });
    },

    // =============================
    // = Notifications: channels   =
    // =============================

    // reader_team.js: reads the team's channels (apps/team/views.py channels) with the Notifications tab and the rule
    // editor. A server with no channel key answers channels_unavailable, and then no Channels group and no "Also post
    // to" draws. A read sent before one of this page's own channel changes never replaces the list that change
    // answered with. An account on no team reads nothing.
    load_channels: function () {
        if (!this.team || this.closed || !this.model.fetch_team_channels) return;
        var state = this.team_channels;
        if (state.loading) {
            state.again = true;
            return;
        }
        state.loading = true;
        state.again = false;
        var changes = this.channel_changes || 0;
        var answered = _.bind(function (answer) {
            state.loading = false;
            if (this.closed) return;
            if (state.again) {
                this.load_channels();
                return;
            }
            if (answer && answer.code == 1 && _.isArray(answer.channels)) {
                if (!state.listing || (changes == (this.channel_changes || 0) && !this.channel_saves_out)) this.take_channels(answer);
                state.unavailable = false;
                state.error = null;
            } else if (answer && answer.reason == 'channels_unavailable') {
                state.listing = null;
                state.unavailable = true;
                this.slack_landing = null;
            } else {
                state.error = this.failure_message(answer);
            }
            this.take_slack_landing();
            this.render();
        }, this);
        this.model.fetch_team_channels(this.team.id, answered, answered);
    },

    // reader_team.js: the list as an answer gives it. A signing secret rides only on the answer to connecting a
    // webhook or rolling its secret and is shown from that answer alone (show_secret), never kept with the list.
    take_channels: function (answer) {
        this.team_channels.listing = _.omit(answer, 'secret');
        this.check_channel_tests();
    },

    // reader_team.js: what coming back from Slack said, once the list is read (contract section 10, "Add to Slack"):
    // a workspace of this team's opens its picker, and a cancel or a failure says so at the top of the Channels group.
    // A workspace that isn't this team's opens nothing.
    take_slack_landing: function () {
        var landing = this.slack_landing;
        var listing = this.team_channels.listing;
        if (!landing || !listing) return;
        this.slack_landing = null;
        var channels = NEWSBLUR.team_channels;
        var workspace = channels.landing_workspace(landing, listing);
        if (workspace) {
            this.open_slack_picker(workspace.workspace_id);
            return;
        }
        this.channel_view.landing_sentence = channels.landing_sentence(landing);
        if (this.channel_view.landing_sentence) this.scroll_notify_to = '.NB-team-channels';
    },

    // reader_team.js: a rule's place by name, for the sentences about the places posting to a channel.
    channel_place_namer: function () {
        var top = this.notify_top_title();
        return function (place) { return NEWSBLUR.team_notifications.place_name(place, top); };
    },

    channel_line: function (line) {
        return interpolate(line.message, line.values, true);
    },

    // reader_team.js: the Channels group (design 2, 6.0 and 7.6), between the rules and the limits and the same for
    // everyone holding a seat (decision 32): a notice while a channel is paused, the team's Slack workspaces, a row
    // for each channel, the sheet open in the group and "Add a channel". While the team's plan has ended the
    // channels show with Remove and Disconnect only (can_change).
    make_channels_group: function () {
        var state = this.team_channels;
        if (state.unavailable) return null;
        var rows;
        if (!state.listing) {
            rows = [state.error ? this.make_notify_error(state.error) :
                $.make('div', { className: 'NB-team-notify-group-loading' }, [$.make('div', { className: 'NB-modal-loading NB-active' })])];
        } else {
            var listing = state.listing;
            var view = this.channel_view;
            var paused = NEWSBLUR.team_channels.paused_notice(listing, _.bind(this.list_names, this));
            rows = _.compact([
                view.landing_sentence && this.make_notice('warning', [$.make('div', { className: 'NB-team-notice-text' }).text(view.landing_sentence)]),
                paused && this.make_notice('error', [$.make('div', { className: 'NB-team-notice-text' }).text(paused)])
            ]);
            rows = rows.concat(_.map(listing.workspaces || [], this.make_workspace_line, this));
            if (listing.channels.length) {
                rows.push($.make('div', { className: 'NB-team-channels-list' }, _.map(listing.channels, this.make_channel_row, this)));
            } else if (!view.sheet) {
                rows.push($.make('div', { className: 'NB-team-channels-empty NB-team-notify-quiet' }, listing.can_change ?
                    gettext('No channels yet. Connect a webhook or a Slack channel, and a folder\'s team notifications can post their stories there.') :
                    gettext('No channels.')));
            }
            rows.push(this.make_channel_sheet());
            if (!view.sheet) rows.push(this.make_channels_foot(listing));
        }
        return $.make('div', { className: 'NB-preference-group NB-team-channels' }, [
            $.make('div', { className: 'NB-preference-group-title' }, gettext('Channels')),
            $.make('div', { className: 'NB-preference-group-rows' }, _.compact(rows))
        ]);
    },

    make_channels_foot: function (listing) {
        if (!listing.can_change) {
            return $.make('div', { className: 'NB-team-channels-foot NB-team-notify-quiet' },
                gettext('The team\'s plan has ended, so channels can only be removed until it is renewed.'));
        }
        return $.make('div', { className: 'NB-team-channels-foot' }, [
            this.make_button('NB-team-channel-add', [this.make_glyph('plus'), gettext('Add a channel')]).attr('data-focus', 'channel-add'),
            $.make('span', { className: 'NB-team-notify-quiet' }, gettext('Anyone on the team can connect, test, rename and remove channels, and disconnect Slack. Each change shows who made it.'))
        ]);
    },

    // reader_team.js: one channel (design 7.6): its kind, its name and where it posts, its state in words and colour,
    // a test post on its way or landed, the places that post there and who added it, its actions, and the confirm in
    // place before it goes or its secret is rolled.
    make_channel_row: function (channel) {
        var channels = NEWSBLUR.team_channels;
        var listing = this.team_channels.listing;
        var workspace = channels.workspace_of(listing, channel);
        var actions = channels.channel_actions(listing, channel);
        var fmt = this.notify_formats();
        var now = new Date();
        var id = channel.channel_id;
        var key = 'channel:' + id;
        var busy = !!this.busy[key];
        var editing = this.channel_view.editing && this.channel_view.editing.channel_id === id ? this.channel_view.editing.kind : null;
        var state = channels.channel_state(channel, workspace, now, fmt);
        var added = channels.added_sentence(channel.connected_by, channel.connected_date, this.team.members, now, fmt);
        var link = function (class_name, label, focus) {
            return this.make_link_button(class_name, label).attr({ 'data-channel-id': id, 'data-focus': focus + ':' + id });
        };
        var links = editing ? [] : _.compact([
            actions.rename && link.call(this, 'NB-team-channel-rename', gettext('Rename'), 'channel-rename'),
            actions.reconnect && link.call(this, 'NB-team-channel-reconnect', gettext('Reconnect'), 'channel-reconnect'),
            actions.roll && link.call(this, 'NB-team-channel-roll', gettext('Roll the secret'), 'channel-roll'),
            actions.rename && link.call(this, 'NB-team-channel-choose-folders', gettext('Choose folders'), 'channel-folders'),
            channel.kind == 'slack' && link.call(this, 'NB-team-channel-preview', gettext('See how a post looks'), 'channel-preview'),
            actions.deliveries && NEWSBLUR.team_alerts && link.call(this, 'NB-team-channel-deliveries', gettext('Delivery log'), 'channel-deliveries'),
            link.call(this, 'NB-team-channel-remove NB-team-notify-remove-link', gettext('Remove'), 'channel-remove')
        ]);
        var primary = null;
        // reader_team.js: a Slack channel paused for a permission NewsBlur lacks is mended by connecting Slack again
        // (common/team_channels.js mends_with), not by Try again.
        if (actions.try_again && listing.slack_available && channels.mends_with(channel, workspace) == 'reconnect_slack' && !actions.blocked) {
            primary = this.make_button('NB-team-slack-reconnect', gettext('Reconnect Slack'), { color: 'green' });
        } else if (actions.try_again) {
            primary = this.make_button('NB-team-channel-try', busy ? gettext('Working...') : gettext('Try again'), { disabled: busy });
        } else if (actions.test) {
            primary = this.make_button('NB-team-channel-test', busy ? gettext('Sending...') : gettext('Send a test post'), { disabled: busy || this.channel_testing(id) });
        }
        if (primary) primary.attr({ 'data-channel-id': id, 'data-focus': 'channel-primary:' + id });
        var confirm = null;
        if (this.confirming == 'channel_remove:' + id) {
            var question = channels.remove_question(listing, channel, this.notify_rules(), this.channel_place_namer(), _.bind(this.list_names, this));
            confirm = this.make_confirm([
                $.make('div', question.question),
                this.make_text('NB-team-confirm-detail', question.detail)
            ], 'NB-team-channel-remove-yes', question.button, key, { 'data-channel-id': id, 'data-focus': 'channel-remove-yes' });
        } else if (this.confirming == 'channel_roll:' + id) {
            confirm = this.make_confirm([
                $.make('div', interpolate(gettext('Make a new signing secret for %(name)s?'), { name: channel.name }, true)),
                this.make_text('NB-team-confirm-detail', gettext('The old secret stops working at once, so give your server the new one.'))
            ], 'NB-team-channel-roll-yes', gettext('Make a new secret'), key, { 'data-channel-id': id, 'data-focus': 'channel-roll-yes' });
        }
        var where = channel.kind == 'slack' ? (workspace ? interpolate(gettext('in the %(name)s Slack'), { name: workspace.name }, true) : '') : channel.address_hint;
        var kind_glyph = NEWSBLUR.team_alerts ? NEWSBLUR.team_alerts.channel_kind_glyph(channel.kind) : (channel.kind == 'slack' ? 'slack' : 'webhook');
        var show_kind_tag = NEWSBLUR.team_alerts && channel.kind != 'slack' && channel.kind != 'webhook';
        return $.make('div', { className: 'NB-team-channel NB-team-channel-' + state.tone, 'data-channel-id': id }, _.compact([
            $.make('span', { className: 'NB-team-channel-kind NB-team-channel-kind-' + channel.kind }, [this.make_glyph(kind_glyph)]),
            $.make('div', { className: 'NB-team-channel-text' }, _.compact([
                editing ? this.make_channel_edit(channel, editing) : $.make('div', { className: 'NB-team-channel-name' }, _.compact([
                    channel.is_private && this.make_glyph('lock'),
                    this.make_text('NB-team-channel-title', channel.name),
                    show_kind_tag && $.make('span', { className: 'NB-team-channel-badge NB-team-channel-badge-kind' }, NEWSBLUR.team_alerts.channel_kind_label(channel.kind)),
                    channel.is_critical && $.make('span', { className: 'NB-team-channel-badge NB-team-channel-badge-critical' }, gettext('Bypasses quiet hours')),
                    channel.kind == 'email_list' && channel.verified === false && $.make('span', { className: 'NB-team-channel-badge NB-team-channel-badge-unverified' }, gettext('Awaiting verification')),
                    where && this.make_text('NB-team-channel-where', where)
                ])),
                $.make('div', { className: 'NB-team-channel-state' }, [
                    this.make_notify_state(state.tone),
                    $.make('span', _.map(state.lines, this.channel_line, this).join(' '))
                ]),
                this.make_channel_test_line(channel, workspace),
                $.make('div', { className: 'NB-team-channel-about' }, _.compact([
                    $.make('span', channels.places_sentence(channel, this.channel_place_namer(), _.bind(this.list_names, this))),
                    added && ' ',
                    added && $.make('span', this.make_sentence(added.message, added.values, ['username']))
                ])),
                links.length && $.make('div', { className: 'NB-team-channel-actions' }, links),
                this.make_error(key),
                confirm
            ])),
            primary && $.make('div', { className: 'NB-team-channel-buttons' }, [primary])
        ]));
    },

    channel_testing: function (channel_id) {
        var test = this.channel_view.tests[channel_id];
        return !!test && test.state == 'sending';
    },

    // reader_team.js: a test post on its way, then what came of it once it shows in the list, or that it hasn't shown
    // within the 30 seconds the list is read again for.
    make_channel_test_line: function (channel, workspace) {
        var test = this.channel_view.tests[channel.channel_id];
        if (!test) return null;
        if (test.state == 'sending') {
            return $.make('div', { className: 'NB-team-channel-test-line', role: 'status' }, [
                this.make_notify_state('sending'),
                $.make('span', gettext('Sending a test post...'))
            ]);
        }
        if (test.state == 'waited') {
            return $.make('div', { className: 'NB-team-channel-test-line', role: 'status' }, [
                this.make_notify_state('wait'),
                $.make('span', gettext('The test post hasn\'t shown up yet. What came of it shows here the next time the list is read.'))
            ]);
        }
        var accepted = channel.last_post && channel.last_post.outcome == 'accepted';
        var lines = NEWSBLUR.team_channels.test_sentences(channel, workspace, new Date(), this.notify_formats());
        return $.make('div', { className: 'NB-team-channel-test-line', role: 'status' }, [
            this.make_notify_state(accepted ? 'good' : 'bad'),
            $.make('span', _.map(lines, this.channel_line, this).join(' '))
        ]);
    },

    // reader_team.js: a channel's name, or a webhook's new address, typed in its row.
    make_channel_edit: function (channel, kind) {
        var id = channel.channel_id;
        var rename = kind == 'rename';
        var key = (rename ? 'channel_rename:' : 'channel_reconnect:') + id;
        var busy = !!this.busy[key];
        var field = 'NB-team-channel-edit-' + id;
        return $.make('div', { className: 'NB-team-channel-edit' }, _.compact([
            $.make('label', { className: 'NB-team-field-label', 'for': field }, rename ? gettext('Name') : gettext('New address (https)')),
            $.make('div', { className: 'NB-team-channel-edit-line' }, [
                $.make('input', {
                    type: 'text',
                    id: field,
                    className: 'NB-team-input NB-team-channel-edit-input' + (this.errors[key] ? ' NB-team-notify-input-error' : ''),
                    dir: rename ? 'auto' : 'ltr',
                    maxlength: rename ? 80 : 2000,
                    autocomplete: 'off',
                    spellcheck: 'false',
                    placeholder: rename ? '' : 'https://',
                    value: rename ? channel.name : '',
                    disabled: busy,
                    'data-draft': key,
                    'data-focus': key,
                    'data-channel-id': id,
                    'data-edit': kind
                }),
                this.make_button('NB-team-channel-edit-save', busy ? gettext('Saving...') : gettext('Save'), { color: 'green', disabled: busy })
                    .attr({ 'data-channel-id': id, 'data-edit': kind }),
                this.make_button('NB-team-channel-edit-cancel', gettext('Cancel'), { disabled: busy })
            ]),
            !rename && $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-under' },
                gettext('Posts go to the new address from now on, and its failures are cleared. Its signing secret stays.')),
            this.make_error(key)
        ]));
    },

    // reader_team.js: a Slack workspace's line (design 2, 6.0): its name, who connected it and when, or that Slack
    // removed NewsBlur from it, with "Add a Slack channel", "Reconnect Slack" and "Disconnect" and the confirm in place
    // before it goes. No Slack control shows while the server can't reach Slack (slack_available).
    make_workspace_line: function (workspace) {
        var channels = NEWSBLUR.team_channels;
        var listing = this.team_channels.listing;
        var id = workspace.workspace_id;
        var key = 'slack:' + id;
        var revoked = workspace.status == 'revoked';
        var slack = !!listing.slack_available;
        var lines = channels.workspace_sentences(workspace, this.team.members, new Date(), this.notify_formats());
        var link = function (class_name, label, focus) {
            return this.make_link_button(class_name, label).attr({ 'data-workspace-id': id, 'data-focus': focus + ':' + id });
        };
        var links = _.compact([
            slack && listing.can_change && !revoked && link.call(this, 'NB-team-slack-add-channel', gettext('Add a Slack channel'), 'slack-add-channel'),
            slack && listing.can_change && !revoked && link.call(this, 'NB-team-slack-reconnect', gettext('Reconnect Slack'), 'slack-reconnect'),
            slack && link.call(this, 'NB-team-slack-disconnect NB-team-notify-remove-link', gettext('Disconnect'), 'slack-disconnect')
        ]);
        var confirm = null;
        if (this.confirming == 'slack_disconnect:' + id) {
            var question = channels.disconnect_question(listing, workspace, this.notify_rules(), this.channel_place_namer(), _.bind(this.list_names, this));
            confirm = this.make_confirm([
                $.make('div', question.question),
                this.make_text('NB-team-confirm-detail', question.detail)
            ], 'NB-team-slack-disconnect-yes', gettext('Disconnect'), key, { 'data-workspace-id': id, 'data-focus': 'slack-disconnect-yes' });
        }
        return $.make('div', { className: 'NB-team-channel NB-team-channel-workspace' + (revoked ? ' NB-team-channel-bad' : '') }, _.compact([
            $.make('span', { className: 'NB-team-channel-kind NB-team-channel-kind-slack' }, [this.make_glyph('slack')]),
            $.make('div', { className: 'NB-team-channel-text' }, _.compact([
                $.make('div', { className: 'NB-team-channel-name' }, [$.make('span', this.make_sentence(gettext('%(name)s Slack'), { name: workspace.name }, ['name']))]),
                $.make('div', { className: revoked ? 'NB-team-channel-state NB-team-channel-revoked' : 'NB-team-channel-about' },
                    _.flatten(_.map(lines, function (line, i) {
                        var $line = $.make('span', this.make_sentence(line.message, line.values, ['username']));
                        return i ? [' ', $line] : [$line];
                    }, this), true)),
                links.length && $.make('div', { className: 'NB-team-channel-actions' }, links),
                this.make_error(key),
                confirm
            ])),
            revoked && slack && listing.can_change && $.make('div', { className: 'NB-team-channel-buttons' }, [
                this.make_button('NB-team-slack-reconnect', gettext('Reconnect Slack'), { color: 'green' }).attr({ 'data-workspace-id': id, 'data-focus': 'slack-reconnect-primary:' + id })
            ])
        ]));
    },

    // reader_team.js: the sheet open in the Channels group, with its close button.
    make_channel_sheet: function () {
        var sheet = this.channel_view.sheet;
        if (!sheet) return null;
        var body = {
            add: this.make_channel_add_sheet,
            webhook: this.make_webhook_sheet,
            provider: this.make_provider_sheet,
            deliveries: this.make_deliveries_sheet,
            secret: this.make_secret_sheet,
            picker: this.make_picker_sheet,
            folders: this.make_folders_sheet,
            preview: this.make_preview_sheet
        }[sheet.kind].call(this, sheet);
        return $.make('div', { className: 'NB-team-channel-sheet NB-team-channel-sheet-' + sheet.kind }, [
            $.make('button', { type: 'button', className: 'NB-team-channel-sheet-close', 'aria-label': gettext('Close'), 'data-focus': 'channel-sheet-close' }, [this.make_glyph('x')])
        ].concat(_.compact(body)));
    },

    make_channel_sheet_title: function (text) {
        return $.make('div', { className: 'NB-team-channel-sheet-title', dir: 'auto' }, text);
    },

    // reader_team.js: "Add a channel": Slack (when configured), Webhook, and all Step 19 providers
    // (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list).
    make_channel_add_sheet: function () {
        var listing = this.team_channels.listing;
        var alerts_lib = NEWSBLUR.team_alerts;
        var provider_cards = alerts_lib ? _.map(alerts_lib.PROVIDER_KINDS, function (kind) {
            var meta = alerts_lib.PROVIDER_META[kind];
            return $.make('div', { className: 'NB-team-channel-kind-choice', 'data-provider': kind }, _.compact([
                $.make('div', { className: 'NB-team-channel-kind-head' }, _.compact([
                    this.make_glyph(meta.glyph),
                    $.make('b', meta.label),
                    meta.is_critical && $.make('span', { className: 'NB-team-channel-badge NB-team-channel-badge-critical' }, gettext('Bypasses quiet hours'))
                ])),
                $.make('div', { className: 'NB-team-notify-quiet' }, meta.description),
                this.make_button('NB-team-channel-kind-provider', interpolate(gettext('Add %(provider)s'), { provider: meta.label }, true))
                    .attr({ 'data-provider': kind, 'data-focus': 'channel-kind-' + kind })
            ]));
        }, this) : [];
        return [
            this.make_channel_sheet_title(gettext('Add a channel')),
            $.make('div', { className: 'NB-team-channel-kinds' }, _.compact([
                listing.slack_available && $.make('div', { className: 'NB-team-channel-kind-choice' }, [
                    $.make('div', { className: 'NB-team-channel-kind-head' }, [this.make_glyph('slack'), $.make('b', 'Slack')]),
                    $.make('div', { className: 'NB-team-notify-quiet' }, gettext('Any public channel, or a private one you invite NewsBlur to. You pick the workspace in Slack, then the channel here.')),
                    $.make('button', { type: 'button', className: 'NB-team-slack-button NB-team-slack-add', 'data-focus': 'slack-add' }, [
                        this.make_glyph('slack'), $.make('span', gettext('Add to Slack'))
                    ]),
                    $.make('div', { className: 'NB-team-notify-quiet' }, gettext('Your Slack admin may need to approve NewsBlur first.'))
                ]),
                $.make('div', { className: 'NB-team-channel-kind-choice' }, [
                    $.make('div', { className: 'NB-team-channel-kind-head' }, [this.make_glyph('webhook'), $.make('b', gettext('Webhook'))]),
                    $.make('div', { className: 'NB-team-notify-quiet' }, gettext('Any https address. NewsBlur posts JSON for each story, signed so your server can check it came from NewsBlur.')),
                    this.make_button('NB-team-channel-kind-webhook', gettext('Add a webhook')).attr('data-focus', 'channel-kind-webhook')
                ])
            ]).concat(provider_cards))
        ];
    },

    // reader_team.js: credential form sheet for Step 19 channel providers (POST /team/channels/provider).
    make_provider_sheet: function (sheet) {
        var alerts_lib = NEWSBLUR.team_alerts;
        var meta = alerts_lib && alerts_lib.PROVIDER_META[sheet.provider];
        if (!meta) return [$.make('div', { className: 'NB-team-notify-quiet' }, gettext('Unknown channel provider.'))];
        var key = 'channel_provider';
        var busy = !!this.busy[key];
        var name_err = key + ':name';
        var field_nodes = _.flatten(_.map(meta.fields, function (spec) {
            var draft_key = 'provider_field:' + spec.key;
            var err_key = key + ':' + spec.key;
            var input_id = 'NB-team-provider-' + spec.key;
            var saved_val = _.has(this.drafts, draft_key) ? this.drafts[draft_key] : (spec.default_value || '');
            var control;
            if (spec.type === 'select') {
                control = $.make('select', {
                    id: input_id,
                    className: 'NB-team-provider-select',
                    disabled: busy,
                    'data-provider-field': spec.key,
                    'data-draft': draft_key,
                    'data-focus': draft_key
                }, _.map(spec.options || [], function (opt) {
                    return $.make('option', { value: opt.value, selected: opt.value === saved_val }, opt.label);
                }));
            } else {
                control = $.make('input', {
                    type: spec.type || 'text',
                    id: input_id,
                    className: 'NB-team-input NB-team-provider-input' + (this.errors[err_key] ? ' NB-team-notify-input-error' : ''),
                    autocomplete: 'off',
                    spellcheck: 'false',
                    dir: 'ltr',
                    placeholder: spec.placeholder || '',
                    value: saved_val,
                    disabled: busy,
                    'data-provider-field': spec.key,
                    'data-draft': draft_key,
                    'data-focus': draft_key
                });
            }
            return _.compact([
                $.make('label', { className: 'NB-team-field-label', 'for': input_id }, spec.label),
                control,
                this.make_error(err_key)
            ]);
        }, this), true);
        return _.flatten([
            this.make_channel_sheet_title(interpolate(gettext('Add %(provider)s'), { provider: meta.label }, true)),
            $.make('div', { className: 'NB-team-notify-quiet' }, meta.description),
            $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-provider-name' }, gettext('Name')),
            $.make('input', {
                type: 'text',
                id: 'NB-team-provider-name',
                className: 'NB-team-input NB-team-provider-input' + (this.errors[name_err] ? ' NB-team-notify-input-error' : ''),
                maxlength: 80,
                autocomplete: 'off',
                spellcheck: 'false',
                dir: 'auto',
                value: this.drafts.provider_name || '',
                disabled: busy,
                'data-draft': 'provider_name',
                'data-focus': 'provider_name'
            }),
            this.make_error(name_err),
            field_nodes,
            meta.is_critical && $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-under' },
                gettext('Critical incident channel: alerts sent here bypass team and personal quiet hours.')),
            meta.verification_note && $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-under' }, meta.verification_note),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-provider-create', busy ? gettext('Connecting...') : gettext('Connect'), { color: 'green', disabled: busy })
                    .attr({ 'data-provider': sheet.provider, 'data-focus': 'provider-create' }),
                this.make_button('NB-team-channel-cancel', gettext('Cancel'), { disabled: busy })
            ]),
            this.make_error(key)
        ], true);
    },

    // reader_team.js: persisted delivery log sheet for one channel (GET /team/channels/deliveries + manual Replay).
    make_deliveries_sheet: function (sheet) {
        var alerts_lib = NEWSBLUR.team_alerts;
        var listing = this.team_channels && this.team_channels.listing;
        var channel = NEWSBLUR.team_channels.channel_by_id(listing, sheet.channel_id);
        if (!channel) return [$.make('div', { className: 'NB-team-notify-quiet' }, gettext('That channel wasn\'t found.'))];
        var fmt = this.notify_formats();
        var can_replay_channel = !!(listing && listing.can_change);
        var content;
        if (sheet.loading && !sheet.deliveries) {
            content = $.make('div', { className: 'NB-team-notify-group-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]);
        } else if (sheet.error) {
            content = $.make('div', { className: 'NB-preference-error NB-team-error', role: 'alert' }).text(sheet.error);
        } else if (!sheet.deliveries || !sheet.deliveries.length) {
            content = $.make('div', { className: 'NB-team-notify-quiet NB-team-deliveries-empty' },
                gettext('No deliveries logged for this channel yet. NewsBlur keeps the last 50 deliveries for 14 days.'));
        } else {
            content = $.make('div', { className: 'NB-team-deliveries-list' }, _.map(sheet.deliveries, function (raw) {
                var row = alerts_lib.format_delivery_row(raw, fmt);
                var replay_key = 'replay:' + channel.channel_id + ':' + row.id;
                var replaying = !!this.busy[replay_key];
                return $.make('div', { className: 'NB-team-delivery-row', 'data-delivery-id': row.id }, _.compact([
                    $.make('div', { className: 'NB-team-delivery-main' }, [
                        $.make('div', { className: 'NB-team-delivery-meta' }, _.compact([
                            $.make('span', { className: 'NB-team-delivery-status NB-team-delivery-status-' + row.tone }, row.status_label),
                            $.make('span', { className: 'NB-team-delivery-event' }, row.event_label),
                            row.http_status_text && $.make('span', { className: 'NB-team-delivery-http' }, row.http_status_text),
                            row.duration_text && $.make('span', { className: 'NB-team-delivery-ms' }, row.duration_text),
                            row.time_text && $.make('span', { className: 'NB-team-delivery-time' }, row.time_text)
                        ])),
                        row.summary && $.make('div', { className: 'NB-team-delivery-summary', dir: 'auto' }, row.summary),
                        this.make_error(replay_key)
                    ]),
                    row.can_replay && can_replay_channel && $.make('div', { className: 'NB-team-delivery-actions' }, [
                        this.make_button('NB-team-delivery-replay', replaying ? gettext('Replaying...') : gettext('Replay'), { disabled: replaying })
                            .attr({ 'data-channel-id': channel.channel_id, 'data-delivery-id': row.id })
                    ])
                ]));
            }, this));
        }
        return [
            $.make('div', { className: 'NB-team-deliveries-head' }, [
                this.make_channel_sheet_title(interpolate(gettext('Delivery log for %(name)s'), { name: channel.name }, true)),
                this.make_button('NB-team-channel-deliveries-refresh', sheet.loading ? gettext('Refreshing...') : gettext('Refresh'), { disabled: !!sheet.loading })
                    .attr('data-channel-id', channel.channel_id)
            ]),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-deliveries-note' },
                gettext('Showing the most recent 50 deliveries (kept for 14 days). Replaying sends a fresh delivery with a new ID.')),
            content,
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-channel-done', gettext('Done'), { color: 'green' }).attr('data-focus', 'channel-done')
            ])
        ];
    },

    // reader_team.js: a webhook's name and https address, each refusal under its own field (contract section 10,
    // POST /team/channels/webhook). What was typed stays in its field, since nothing was saved.
    make_webhook_sheet: function () {
        var key = 'channel_webhook';
        var busy = !!this.busy[key];
        var field = function (draft, label, attributes) {
            var error_key = key + ':' + draft;
            return [
                $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-webhook-' + draft }, label),
                $.make('input', _.extend({
                    type: 'text',
                    id: 'NB-team-webhook-' + draft,
                    className: 'NB-team-input NB-team-webhook-input' + (this.errors[error_key] ? ' NB-team-notify-input-error' : ''),
                    autocomplete: 'off',
                    spellcheck: 'false',
                    disabled: busy,
                    'data-draft': 'webhook_' + draft,
                    'data-focus': 'webhook_' + draft
                }, attributes)),
                this.make_error(error_key)
            ];
        };
        return _.flatten([
            this.make_channel_sheet_title(gettext('Add a webhook')),
            field.call(this, 'name', gettext('Name'), { maxlength: 80, dir: 'auto' }),
            field.call(this, 'address', gettext('Address (https)'), { maxlength: 2000, dir: 'ltr', placeholder: 'https://' }),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-under' },
                gettext('NewsBlur posts JSON for each story to it, signed so your server can check it came from NewsBlur. It never follows a redirect.')),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-webhook-create', busy ? gettext('Creating...') : gettext('Create'), { color: 'green', disabled: busy }).attr('data-focus', 'webhook-create'),
                this.make_button('NB-team-channel-cancel', gettext('Cancel'), { disabled: busy })
            ]),
            this.make_error(key)
        ], true);
    },

    // reader_team.js: a webhook's signing secret, shown once to whoever connected it or rolled it (decision: the
    // secret is shown once). It is drawn here alone, from the answer that carried it, and goes when the sheet closes.
    // A webhook just connected goes on to "Which folders post here?".
    make_secret_sheet: function (sheet) {
        var channel = NEWSBLUR.team_channels.channel_by_id(this.team_channels.listing, sheet.channel_id);
        var name = channel ? channel.name : '';
        return [
            this.make_channel_sheet_title(sheet.rolled ? interpolate(gettext('%(name)s has a new signing secret'), { name: name }, true) :
                interpolate(gettext('%(name)s is ready'), { name: name }, true)),
            $.make('div', { className: 'NB-team-text' }, sheet.rolled ?
                gettext('Your new signing secret. Copy it now: NewsBlur won\'t show it again. The old secret stopped working.') :
                gettext('Your signing secret. Copy it now: NewsBlur won\'t show it again.')),
            $.make('div', { className: 'NB-team-channel-secret' }, [
                $.make('input', { type: 'text', readonly: true, className: 'NB-team-input NB-team-channel-secret-input', dir: 'ltr', spellcheck: 'false', 'aria-label': gettext('Signing secret'), value: sheet.secret }),
                this.make_button('NB-team-channel-copy', [this.make_glyph('copy'), gettext('Copy')]).attr('data-focus', 'channel-copy')
            ]),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-under' },
                gettext('Your server checks the webhook-signature header of each post with it, as any Standard Webhooks library does.')),
            !sheet.rolled && channel && this.make_channel_folders(channel),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-channel-done', gettext('Done'), { color: 'green' }).attr('data-focus', 'channel-done')
            ])
        ];
    },

    // reader_team.js: "Which folders post here?" for a channel, after it is connected or picked, or from its row.
    // A Slack channel shows how a post looks there too.
    make_folders_sheet: function (sheet) {
        var channel = NEWSBLUR.team_channels.channel_by_id(this.team_channels.listing, sheet.channel_id);
        if (!channel) return [$.make('div', { className: 'NB-team-notify-quiet' }, gettext('That channel wasn\'t found.'))];
        return [
            sheet.verification_sent && this.make_notice('info', [
                $.make('div', { className: 'NB-team-notice-text' },
                    gettext('A confirmation email was sent to this address. Alerts will begin going out once someone clicks the verification link.'))
            ]),
            this.make_channel_folders(channel),
            channel.kind == 'slack' && this.make_slack_post(channel),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-channel-done', gettext('Done'), { color: 'green' }).attr('data-focus', 'channel-done')
            ])
        ];
    },

    // reader_team.js: a chip for each team folder the reader gets, on where its own rule posts to the channel. Each
    // choice saves at once (toggle_folder_post), and a refusal shows at its chip. A folder whose notifications are Off
    // posts nothing, so its chip can't be chosen.
    make_channel_folders: function (channel) {
        var title = this.make_channel_sheet_title(interpolate(gettext('Which folders post to %(name)s?'), { name: channel.name }, true));
        if (!this.folders.listing) {
            return $.make('div', { className: 'NB-team-channel-folders' }, [title,
                $.make('div', { className: 'NB-team-notify-group-loading' }, [$.make('div', { className: 'NB-modal-loading NB-active' })])]);
        }
        var rules = this.notify_rules();
        var top = this.notify_top_title();
        var pending = this.channel_view.folder_pending;
        var chips = NEWSBLUR.team_channels.folder_chips(this.folders.listing.folders, function (folder_id) {
            return NEWSBLUR.team_notifications.rule_for_place(rules, 'folder', folder_id);
        }, channel.channel_id, function (folder) { return folder.parent_id === null ? (top || folder.title) : folder.title; });
        return $.make('div', { className: 'NB-team-channel-folders' }, [
            title,
            $.make('div', { className: 'NB-pref-chips NB-team-channel-folder-chips' }, _.flatten(_.map(chips, function (chip) {
                var key = 'post_folder:' + channel.channel_id + ':' + chip.folder_id;
                var waiting = channel.channel_id + ':' + chip.folder_id;
                var id = 'NB-team-channel-folder-' + channel.channel_id + '-' + chip.folder_id;
                var label_attributes = { 'for': id };
                if (chip.off_rule) label_attributes['data-tip'] = gettext('Team notifications are off for this folder, so it posts nowhere.');
                return _.compact([
                    $.make('div', { className: 'NB-pref-chip NB-team-channel-folder-chip' + (this.errors[key] ? ' NB-team-channel-chip-refused' : '') }, [
                        $.make('input', {
                            type: 'checkbox',
                            id: id,
                            className: 'NB-team-channel-folder-input',
                            checked: _.has(pending, waiting) ? pending[waiting] : chip.on,
                            disabled: !!this.busy[key] || chip.off_rule,
                            'data-folder-id': chip.folder_id,
                            'data-channel-id': channel.channel_id,
                            'data-focus': key
                        }),
                        $.make('label', label_attributes, [this.make_glyph('folder'), this.make_text('', chip.title)])
                    ]),
                    this.errors[key] && $.make('div', { className: 'NB-preference-error NB-team-error NB-team-channel-chip-error', role: 'alert' })
                        .text(interpolate(gettext('%(folder)s: %(message)s'), { folder: chip.title, message: this.errors[key] }, true))
                ]);
            }, this), true)),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-under' },
                gettext('Each choice saves at once. A folder with no team notifications gets a rule that only posts here: every new story, sent to no teammate.'))
        ]);
    },

    // reader_team.js: the Slack picker (design 2, 6.3): "Pick a channel in Harbor Dispatch Slack", a search field
    // filtering what Slack listed, public channels and the private ones NewsBlur was invited to, the line about
    // inviting it to a private one, and "Refresh the list".
    make_picker_sheet: function (sheet) {
        var workspace = _.find(this.team_channels.listing.workspaces || [], function (each) { return each.workspace_id === sheet.workspace_id; });
        var list;
        if (sheet.error) {
            list = $.make('div', { className: 'NB-preference-error NB-team-error', role: 'alert' }).text(sheet.error);
        } else if (!sheet.answer) {
            list = $.make('div', { className: 'NB-team-notify-group-loading' }, [$.make('div', { className: 'NB-modal-loading NB-active' })]);
        } else {
            list = this.make_slack_list(sheet);
        }
        return [
            this.make_channel_sheet_title(interpolate(gettext('Pick a channel in %(name)s Slack'), { name: workspace ? workspace.name : '' }, true)),
            $.make('div', { className: 'NB-team-slack-search-line' }, [
                this.make_glyph('search'),
                $.make('input', {
                    type: 'search',
                    className: 'NB-team-input NB-team-slack-search',
                    placeholder: gettext('Search channels'),
                    'aria-label': gettext('Search channels'),
                    autocomplete: 'off',
                    spellcheck: 'false',
                    value: sheet.query,
                    'data-focus': 'slack-search'
                })
            ]),
            sheet.answer && sheet.answer.more && $.make('div', { className: 'NB-team-notify-quiet NB-team-slack-more' },
                gettext('Slack has more channels than NewsBlur reads at once, so some aren\'t listed. Search the list by name.')),
            list,
            this.make_error('slack_pick'),
            $.make('div', { className: 'NB-team-slack-private' }, [
                this.make_glyph('lock'),
                $.make('span', gettext('Private channels show here once someone invites @NewsBlur to them in Slack: open the channel and type /invite @NewsBlur. Then press Refresh the list.')),
                this.make_button('NB-team-slack-refresh', sheet.loading ? gettext('Reading the list...') : gettext('Refresh the list'), { disabled: sheet.loading }).attr('data-focus', 'slack-refresh')
            ])
        ];
    },

    // reader_team.js: the picker's rows, exactly the channels Slack listed that the search holds
    // (common/team_channels.js picker_rows). One the team has already is marked and can't be picked again.
    make_slack_list: function (sheet) {
        var rows = NEWSBLUR.team_channels.picker_rows(sheet.answer, sheet.query);
        var busy = !!this.busy.slack_pick;
        return $.make('div', { className: 'NB-team-slack-list' }, rows.length ? _.map(rows, function (row) {
            return $.make('button', {
                type: 'button',
                className: 'NB-team-slack-pick' + (row.picked ? ' NB-team-slack-picked' : ''),
                disabled: row.picked || busy,
                'data-slack-channel-id': row.slack_channel_id,
                'data-focus': 'slack-pick:' + row.slack_channel_id
            }, _.compact([
                this.make_glyph(row.is_private ? 'lock' : 'hash'),
                this.make_text('NB-team-slack-name', row.name.replace(/^#/, '')),
                row.members !== null && $.make('span', { className: 'NB-team-slack-members' },
                    interpolate(ngettext('%(count)s member', '%(count)s members', row.members), { count: row.members }, true)),
                row.picked ? $.make('span', { className: 'NB-team-slack-tag' }, [this.make_glyph('check'), gettext('Added')]) :
                    row.is_private && $.make('span', { className: 'NB-team-slack-tag' }, gettext('Private'))
            ]));
        }, this) : [$.make('div', { className: 'NB-team-notify-quiet NB-team-slack-none' }, sheet.query ?
            gettext('No channel matches that.') : gettext('Slack lists no channel NewsBlur can post to yet.'))]);
    },

    make_preview_sheet: function (sheet) {
        var channel = NEWSBLUR.team_channels.channel_by_id(this.team_channels.listing, sheet.channel_id);
        if (!channel) return [$.make('div', { className: 'NB-team-notify-quiet' }, gettext('That channel wasn\'t found.'))];
        return [
            this.make_channel_sheet_title(gettext('How a post looks in Slack')),
            this.make_slack_post(channel),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-under' },
                gettext('One post for each story when its rule sends them as they come, otherwise one summary post a window. The title opens the story on its site, and the button opens it in NewsBlur.'))
        ];
    },

    // reader_team.js: how a story's post looks in Slack (contract section 10, "What a Slack channel is posted"), drawn
    // in the page from a story the reader has open, or from example words when none is: its title, the start of its
    // text beside its picture, the site, author and folder, why it is in Focus for a Focus rule, and the button.
    make_slack_post: function (channel) {
        var example = this.channel_preview_story(channel);
        var post = NEWSBLUR.team_channels.slack_post(example.story, example.folder, example.focus_reason);
        return $.make('div', { className: 'NB-team-slack-post', role: 'img', 'aria-label': gettext('How a post looks in Slack') }, _.compact([
            $.make('div', { className: 'NB-team-slack-post-channel' }, [this.make_glyph(channel.is_private ? 'lock' : 'hash'), this.make_text('', channel.name.replace(/^#/, ''))]),
            $.make('div', { className: 'NB-team-slack-post-message' }, [
                $.make('img', { className: 'NB-team-slack-post-avatar', src: '/media/img/favicon_32.png', alt: '' }),
                $.make('div', { className: 'NB-team-slack-post-body' }, [
                    $.make('div', { className: 'NB-team-slack-post-who' }, [$.make('b', 'NewsBlur')]),
                    $.make('div', { className: 'NB-team-slack-post-section' }, _.compact([
                        $.make('div', { className: 'NB-team-slack-post-words' }, [
                            this.make_text('NB-team-slack-post-title', post.title),
                            this.make_text('NB-team-slack-post-text', post.excerpt)
                        ]),
                        post.image && $.make('img', { className: 'NB-team-slack-post-image', src: post.image, alt: '' })
                    ])),
                    $.make('div', { className: 'NB-team-slack-post-context', dir: 'auto' }, _.compact([
                        $.make('span').text(post.context.join(' · ')),
                        post.focus && $.make('span', { className: 'NB-team-slack-post-focus' }).text(post.focus)
                    ])),
                    $.make('div', { className: 'NB-team-slack-post-actions' }, [$.make('span', { className: 'NB-team-slack-post-button' }, post.button)])
                ])
            ]),
            post.focus && $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-under' },
                gettext('A story in Focus says why the team\'s training put it there: a liked title phrase, author, tag or site.'))
        ]));
    },

    // reader_team.js: the story the preview draws: the first story the reader has open, with its site, or example
    // words; the first place posting to the channel the reader gets, and its rule's trigger. A Focus rule's line names
    // the story's site, the reason the team's training gives for a liked site.
    channel_preview_story: function (channel) {
        var entry = _.find(channel.rules || [], function (each) { return !!each.place; });
        var rule = entry && _.find(this.notify_rules(), function (each) { return each.rule_id === entry.rule_id; });
        var assets = NEWSBLUR.assets;
        var model = assets && assets.stories && assets.stories.find && assets.stories.find(function (story) { return !!story.get('story_title'); });
        var story;
        if (model) {
            var feed = assets.get_feed && assets.get_feed(model.get('story_feed_id'));
            var text = new DOMParser().parseFromString(model.get('story_content') || '', 'text/html').body.textContent || '';
            story = {
                title: model.get('story_title'),
                text: text,
                image: (model.get('image_urls') || [])[0] || null,
                site: feed ? feed.get('feed_title') : '',
                author: model.get('story_authors') || ''
            };
        } else {
            story = {
                title: gettext('A story\'s title'),
                text: gettext('The first 200 characters of the story\'s text show here, beside its picture.'),
                image: null,
                site: gettext('Its site'),
                author: '',
                example: true
            };
        }
        var focus = rule && rule.trigger == 'focus';
        return {
            story: story,
            folder: entry ? this.channel_place_namer()(entry.place) : null,
            focus_reason: !focus ? null : story.example ? gettext('a phrase the team liked in its title') :
                interpolate(gettext('the site %(site)s'), { site: story.site }, true)
        };
    },

    // ======================================
    // = Notifications: channels' actions   =
    // ======================================

    // reader_team.js: one change to the team's channels (the endpoints under /team/channels), answered with the list,
    // which the group draws from. A read of the list sent before it is never drawn over it (load_channels).
    channel_act: function (key, action, data, options) {
        options = options || {};
        if (this.busy[key]) return;
        this.channel_changes = (this.channel_changes || 0) + 1;
        this.channel_saves_out = (this.channel_saves_out || 0) + 1;
        this.act(key, action, data, _.extend({}, options, {
            success: function (response) {
                this.channel_saves_out -= 1;
                if (response && _.isArray(response.channels)) this.take_channels(response);
                if (options.success) options.success.call(this, response);
            },
            failure: function (response) {
                this.channel_saves_out -= 1;
                if (options.failure) options.failure.call(this, response);
            }
        }));
    },

    open_channel_sheet: function (sheet, focus) {
        this.channel_view.sheet = sheet;
        this.channel_view.editing = null;
        this.channel_view.landing_sentence = null;
        this.confirming = null;
        this.focus_after_render = focus || 'channel-sheet-close';
        this.scroll_notify_to = '.NB-team-channel-sheet';
        this.render();
    },

    // reader_team.js: the sheet closes, and a signing secret it showed goes with it, kept nowhere in the page.
    close_channel_sheet: function () {
        this.channel_view.sheet = null;
        this.channel_view.editing = null;
        _.each(['channel_webhook', 'channel_webhook:name', 'channel_webhook:address', 'channel_provider', 'channel_provider:name',
            'channel_provider:address', 'channel_provider:email', 'channel_provider:credentials', 'slack_pick'], function (key) {
            delete this.errors[key];
        }, this);
        this.focus_after_render = 'channel-add';
        this.render();
    },

    // reader_team.js: "Add a channel" opens the kind chooser offering Slack (when available), Webhook, and all
    // Step 19 channel providers. When team_alerts is absent and Slack isn't offered, goes straight to webhook.
    open_add_channel: function () {
        var listing = this.team_channels.listing;
        if (!listing || !listing.can_change) return;
        if (listing.slack_available || NEWSBLUR.team_alerts) {
            this.open_channel_sheet({ kind: 'add' }, listing.slack_available ? 'slack-add' : 'channel-kind-webhook');
        } else {
            this.open_channel_sheet({ kind: 'webhook' }, 'webhook_name');
        }
    },

    // reader_team.js: connects a Step 19 provider channel (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list).
    connect_provider_channel: function (provider) {
        var alerts_lib = NEWSBLUR.team_alerts;
        var meta = alerts_lib && alerts_lib.PROVIDER_META[provider];
        var key = 'channel_provider';
        if (!meta || !this.team || this.busy[key]) return;
        var read_val = _.bind(function (draft_key, fallback) {
            var $el = $('[data-draft="' + draft_key + '"]', this.$modal);
            if ($el.length) return $.trim(String($el.val() || ''));
            if (_.has(this.drafts, draft_key)) return $.trim(String(this.drafts[draft_key] || ''));
            return fallback || '';
        }, this);
        var payload = {
            kind: provider,
            name: read_val('provider_name', '')
        };
        delete this.errors[key];
        delete this.errors[key + ':name'];
        _.each(meta.fields, function (spec) {
            delete this.errors[key + ':' + spec.key];
            payload[spec.key] = read_val('provider_field:' + spec.key, spec.default_value || '');
        }, this);
        this.busy[key] = true;
        this.channel_changes = (this.channel_changes || 0) + 1;
        this.channel_saves_out = (this.channel_saves_out || 0) + 1;
        this.set_status('saving', gettext('Connecting...'));
        this.render();
        var done_fail = _.bind(function (response) {
            delete this.busy[key];
            this.channel_saves_out -= 1;
            var message = this.failure_message(response);
            var field = NEWSBLUR.team_channels.refusal_field(response && response.reason);
            if (field && (field === 'name' || _.any(meta.fields, function (s) { return s.key === field; }))) {
                this.errors[key + ':' + field] = message;
            } else {
                this.errors[key] = message;
            }
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.connect_team_channel_provider(this.team.id, payload, _.bind(function (response) {
            if (!response || (_.isNumber(response.code) && response.code < 0)) return done_fail(response);
            delete this.busy[key];
            this.channel_saves_out -= 1;
            if (_.isArray(response.channels)) this.take_channels(response);
            this.forget_draft('provider_name');
            _.each(meta.fields, function (spec) { this.forget_draft('provider_field:' + spec.key); }, this);
            this.activity.stale = true;
            this.set_status('saved', gettext('Connected'));
            this.channel_view.sheet = {
                kind: 'folders',
                channel_id: response.channel_id,
                verification_sent: provider === 'email_list'
            };
            this.focus_after_render = 'channel-done';
            this.want_team_folders();
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    // reader_team.js: opens or refreshes the Delivery log sheet for a channel (GET /team/channels/deliveries).
    open_channel_deliveries: function (channel_id) {
        if (!this.team || !this.model.fetch_team_channel_deliveries) return;
        var existing = this.channel_view.sheet;
        var same = !!existing && existing.kind === 'deliveries' && existing.channel_id === channel_id;
        var sheet = same ? existing : { kind: 'deliveries', channel_id: channel_id, deliveries: null, loading: false, error: null };
        sheet.loading = true;
        sheet.error = null;
        if (same) {
            this.render();
        } else {
            this.open_channel_sheet(sheet, 'channel-done');
        }
        var answered = _.bind(function (res) {
            if (this.channel_view.sheet !== sheet) return;
            sheet.loading = false;
            if (res && res.code == 1 && _.isArray(res.deliveries)) {
                sheet.deliveries = res.deliveries;
                sheet.error = null;
            } else {
                sheet.error = this.failure_message(res);
            }
            if (!this.closed) this.render();
        }, this);
        this.model.fetch_team_channel_deliveries(this.team.id, channel_id, answered, answered);
    },

    // reader_team.js: manually replays one logged delivery row with a fresh delivery_id (POST /team/channels/deliveries/replay).
    replay_channel_delivery: function (channel_id, delivery_id) {
        var key = 'replay:' + channel_id + ':' + delivery_id;
        if (!this.team || this.busy[key] || !this.model.replay_team_channel_delivery) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.set_status('saving', gettext('Replaying...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy[key];
            this.errors[key] = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.replay_team_channel_delivery(this.team.id, channel_id, delivery_id, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy[key];
            var sheet = this.channel_view.sheet;
            if (sheet && sheet.kind === 'deliveries' && sheet.channel_id === channel_id && _.isArray(res.deliveries)) {
                sheet.deliveries = res.deliveries;
            }
            this.set_status('saved', gettext('Replayed'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    // reader_team.js: "Add a channel" under a rule's "Also post to" opens the Channels group's "Add a channel".
    open_channels_from_editor: function () {
        this.notify_view.detail = null;
        this.switch_to_tab('notifications');
        this.open_add_channel();
    },

    // reader_team.js: the Folders tab's listing names the team folders "Which folders post here?" offers.
    want_team_folders: function () {
        if (!this.folders.listing && !this.folders.loading) this.load_folders();
    },

    create_webhook: function () {
        var name = $.trim(String($('[data-draft="webhook_name"]', this.$modal).val() || ''));
        var address = $.trim(String($('[data-draft="webhook_address"]', this.$modal).val() || ''));
        delete this.errors['channel_webhook:name'];
        delete this.errors['channel_webhook:address'];
        this.channel_act('channel_webhook', 'channels/webhook', { name: name, address: address }, {
            saving_message: gettext('Connecting...'),
            saved_message: gettext('Connected'),
            success: function (response) {
                this.forget_draft('webhook_name');
                this.forget_draft('webhook_address');
                this.show_secret(response.channel_id, response.secret, false);
            },
            failure: function (response) {
                var field = NEWSBLUR.team_channels.refusal_field(response && response.reason);
                if (!field) return;
                this.errors['channel_webhook:' + field] = this.errors.channel_webhook;
                delete this.errors.channel_webhook;
            }
        });
    },

    // reader_team.js: the secret an answer carried, shown in the sheet until it closes.
    show_secret: function (channel_id, secret, rolled) {
        this.channel_view.sheet = { kind: 'secret', channel_id: channel_id, secret: secret, rolled: rolled };
        this.confirming = null;
        this.focus_after_render = 'channel-copy';
        this.scroll_notify_to = '.NB-team-channel-sheet';
        if (!rolled) this.want_team_folders();
    },

    copy_channel_secret: function () {
        var sheet = this.channel_view.sheet;
        if (!sheet || sheet.kind != 'secret') return;
        var copied = _.bind(function () { this.set_status('saved', gettext('Secret copied')); }, this);
        var select_and_copy = _.bind(function () {
            $('.NB-team-channel-secret-input', this.$modal).focus().select();
            var worked = false;
            try {
                worked = document.execCommand('copy');
            } catch (e) {
                worked = false;
            }
            if (worked) {
                copied();
            } else {
                this.set_status('error', gettext('Select the secret and copy it'));
            }
        }, this);
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(sheet.secret).then(copied, select_and_copy);
        } else {
            select_and_copy();
        }
    },

    // reader_team.js: a confirm in a channel's row: before it goes, or before its secret is rolled. Nothing is sent
    // until its button is pressed; Cancel and Esc close it (step_back).
    ask_channel: function (channel_id, kind, focus) {
        this.confirming = kind + ':' + channel_id;
        this.channel_view.editing = null;
        delete this.errors['channel:' + channel_id];
        this.focus_after_render = focus;
        this.render();
    },

    edit_channel: function (channel_id, kind) {
        var key = (kind == 'rename' ? 'channel_rename:' : 'channel_reconnect:') + channel_id;
        this.channel_view.editing = { channel_id: channel_id, kind: kind };
        this.confirming = null;
        delete this.errors[key];
        this.focus_after_render = key;
        this.render();
    },

    // reader_team.js: a new name (POST /team/channels/rename) or a webhook's new address (reconnect). A refused name
    // puts the saved one back in its field with the server's words under it; a refused address stays to be fixed,
    // since no address is ever shown back.
    save_channel_edit: function (channel_id, kind) {
        var rename = kind == 'rename';
        var key = (rename ? 'channel_rename:' : 'channel_reconnect:') + channel_id;
        var channel = NEWSBLUR.team_channels.channel_by_id(this.team_channels.listing, channel_id);
        if (!channel || this.busy[key]) return;
        var typed = $.trim(String($('[data-draft="' + key + '"]', this.$modal).val() || ''));
        if (rename && typed === channel.name) {
            this.forget_draft(key);
            this.channel_view.editing = null;
            this.render();
            return;
        }
        var data = { channel_id: channel_id };
        data[rename ? 'name' : 'address'] = typed;
        this.channel_act(key, rename ? 'channels/rename' : 'channels/reconnect', data, {
            success: function () {
                this.forget_draft(key);
                this.channel_view.editing = null;
                this.focus_after_render = (rename ? 'channel-rename:' : 'channel-reconnect:') + channel_id;
            },
            failure: function () {
                if (rename) this.forget_draft(key);
            }
        });
    },

    roll_channel_secret: function (channel_id) {
        this.channel_act('channel:' + channel_id, 'channels/roll_secret', { channel_id: channel_id }, {
            saved_message: gettext('New secret made'),
            success: function (response) {
                this.show_secret(channel_id, response.secret, true);
            }
        });
    },

    // reader_team.js: Send a test post and Try again on a channel of a Slack workspace NewsBlur was removed from say
    // why they can't, as the server would (slack_revoked), and send nothing.
    channel_blocked: function (channel) {
        var listing = this.team_channels.listing;
        var channels = NEWSBLUR.team_channels;
        if (!channels.channel_actions(listing, channel).blocked) return false;
        this.errors['channel:' + channel.channel_id] = channels.paused_sentence('revoked', channel, channels.workspace_of(listing, channel));
        this.render();
        return true;
    },

    // reader_team.js: a test post (POST /team/channels/test), at most one a minute for each channel. It is sent a
    // moment after the answer, so the list is read again until it shows (schedule_channel_tests). Too soon says when
    // to try again.
    send_channel_test: function (channel_id) {
        var key = 'channel:' + channel_id;
        var channel = NEWSBLUR.team_channels.channel_by_id(this.team_channels.listing, channel_id);
        if (!channel || this.busy[key] || this.channel_testing(channel_id) || this.channel_blocked(channel)) return;
        var baseline = channel.last_post;
        this.channel_act(key, 'channels/test', { channel_id: channel_id }, {
            saving_message: gettext('Sending...'),
            saved_message: gettext('Test post sent'),
            success: function () {
                this.channel_view.tests[channel_id] = { state: 'sending', baseline: baseline, reads: 0 };
                this.check_channel_tests();
                this.schedule_channel_tests();
            },
            failure: function (response) {
                if (response && response.retry_date) {
                    this.errors[key] = NEWSBLUR.team_notifications.refusal_sentences(response, new Date(), this.notify_formats()).join(' ');
                }
            }
        });
    },

    try_channel_again: function (channel_id) {
        var key = 'channel:' + channel_id;
        var channel = NEWSBLUR.team_channels.channel_by_id(this.team_channels.listing, channel_id);
        if (!channel || this.channel_blocked(channel)) return;
        this.channel_act(key, 'channels/try_again', { channel_id: channel_id }, { saved_message: gettext('Posts are back on') });
    },

    // reader_team.js: while a test post is on its way the list is read every 2 seconds, for at most 30 (contract
    // section 10, POST /team/channels/test). One read serves every test out.
    schedule_channel_tests: function () {
        if (this.channel_test_timer || this.closed) return;
        if (!_.any(this.channel_view.tests, function (test) { return test.state == 'sending'; })) return;
        this.channel_test_timer = setTimeout(_.bind(function () {
            this.channel_test_timer = null;
            this.read_channel_tests();
        }, this), NEWSBLUR.team_channels.TEST_POLL_SECONDS * 1000);
    },

    read_channel_tests: function () {
        if (this.closed || !this.team) return;
        var changes = this.channel_changes || 0;
        var answered = _.bind(function (answer) {
            if (this.closed) return;
            _.each(this.channel_view.tests, function (test) { if (test.state == 'sending') test.reads = (test.reads || 0) + 1; });
            if (answer && answer.code == 1 && _.isArray(answer.channels) && changes == (this.channel_changes || 0) && !this.channel_saves_out) {
                this.take_channels(answer);
            } else {
                this.check_channel_tests();
            }
            this.render();
            this.schedule_channel_tests();
        }, this);
        this.model.fetch_team_channels(this.team.id, answered, answered);
    },

    // reader_team.js: each test on its way shows once its channel's last post is the test, or stops being read once
    // the list was read for 30 seconds. A test of a channel removed since is let go.
    check_channel_tests: function () {
        var channels = NEWSBLUR.team_channels;
        var listing = this.team_channels.listing;
        var tests = this.channel_view.tests;
        _.each(_.keys(tests), function (channel_id) {
            var test = tests[channel_id];
            if (test.state != 'sending') return;
            var channel = channels.channel_by_id(listing, parseInt(channel_id, 10));
            if (!channel) {
                delete tests[channel_id];
            } else if (channels.test_landed(channel, test.baseline)) {
                test.state = 'landed';
            } else if (!channels.test_reads_again(test.reads || 0)) {
                test.state = 'waited';
            }
        });
    },

    // reader_team.js: removes a channel (POST /team/channels/remove) once Remove is pressed in its confirm.
    remove_team_channel: function (channel_id) {
        this.channel_act('channel:' + channel_id, 'channels/remove', { channel_id: channel_id }, {
            saving_message: gettext('Removing...'),
            saved_message: gettext('Removed'),
            success: function () {
                this.confirming = null;
                delete this.channel_view.tests[channel_id];
                var sheet = this.channel_view.sheet;
                if (sheet && sheet.channel_id === channel_id) this.channel_view.sheet = null;
                this.focus_after_render = 'channel-add';
                this.channels_removed();
            }
        });
    },

    // reader_team.js: disconnects a Slack workspace and every channel of it (POST /team/channels/slack/disconnect)
    // once Disconnect is pressed in its confirm.
    disconnect_slack: function (workspace_id) {
        this.channel_act('slack:' + workspace_id, 'channels/slack/disconnect', { workspace_id: workspace_id }, {
            saving_message: gettext('Disconnecting...'),
            saved_message: gettext('Disconnected'),
            success: function () {
                this.confirming = null;
                var sheet = this.channel_view.sheet;
                if (sheet && (sheet.workspace_id === workspace_id || (sheet.channel_id && !NEWSBLUR.team_channels.channel_by_id(this.team_channels.listing, sheet.channel_id)))) {
                    this.channel_view.sheet = null;
                }
                this.focus_after_render = 'channel-add';
                this.channels_removed();
            }
        });
    },

    // reader_team.js: after a channel or a Slack workspace went, the rules that posted there changed, and a rule that
    // only posted there went with it (contract section 10, remove): the tab's rules are read again, a team folder's
    // banner asks again, and the feed list's notification settings are read again, since the answer doesn't carry
    // them (common/assetmodel.js refresh_feed_notifications).
    channels_removed: function () {
        this.notify_changes = (this.notify_changes || 0) + 1;
        if (this.model.forget_team_notify_summary) this.model.forget_team_notify_summary();
        if (this.model.refresh_feed_notifications) this.model.refresh_feed_notifications();
        this.load_notifications();
    },

    // reader_team.js: "Add to Slack" and "Reconnect Slack" leave the page for the server's start address, in this tab
    // (contract section 10). Slack sends the browser back to the team dialog (take_slack_landing).
    start_slack: function () {
        if (!this.team) return;
        this.leave_for(NEWSBLUR.team_channels.slack_start_address(this.team.id));
    },

    leave_for: function (address) {
        window.location.href = address;
    },

    // reader_team.js: the picker of a workspace's Slack channels (GET /team/channels/slack/channels), read again past
    // the minute the server keeps it with refresh.
    open_slack_picker: function (workspace_id, refresh) {
        if (!this.team) return;
        var sheet = this.channel_view.sheet;
        var same = !!sheet && sheet.kind == 'picker' && sheet.workspace_id === workspace_id;
        if (!same) sheet = { kind: 'picker', workspace_id: workspace_id, answer: null, error: null, query: '', loading: false };
        sheet.loading = true;
        sheet.error = null;
        delete this.errors.slack_pick;
        if (same) {
            this.render();
        } else {
            this.open_channel_sheet(sheet, 'slack-search');
        }
        var answered = _.bind(function (answer) {
            if (this.channel_view.sheet !== sheet) return;
            sheet.loading = false;
            if (answer && answer.code == 1 && _.isArray(answer.channels)) {
                sheet.answer = answer;
            } else {
                sheet.error = this.failure_message(answer);
            }
            if (!this.closed) this.render();
        }, this);
        this.model.fetch_team_slack_channels(this.team.id, workspace_id, !!refresh, answered, answered);
    },

    // reader_team.js: picking a Slack channel (POST /team/channels/slack/pick) makes it one of the team's channels and
    // goes on to "Which folders post here?".
    pick_slack_channel: function (slack_channel_id) {
        var sheet = this.channel_view.sheet;
        if (!sheet || sheet.kind != 'picker') return;
        this.channel_act('slack_pick', 'channels/slack/pick', { workspace_id: sheet.workspace_id, slack_channel_id: slack_channel_id }, {
            saving_message: gettext('Adding...'),
            saved_message: gettext('Added'),
            success: function (response) {
                this.channel_view.sheet = { kind: 'folders', channel_id: response.channel_id };
                this.focus_after_render = 'channel-done';
                this.want_team_folders();
            }
        });
    },

    open_channel_folders: function (channel_id) {
        this.want_team_folders();
        this.open_channel_sheet({ kind: 'folders', channel_id: channel_id }, 'channel-done');
    },

    // reader_team.js: choosing or clearing a folder in "Which folders post here?" saves at once
    // (common/team_channels.js folder_post_change): its rule gains or loses the channel, a folder with no rule gets one
    // that only posts there, and a rule left posting nowhere and sending to no teammate is removed. The answer is the
    // tab's listing, as any rule change's (rule_saved).
    toggle_folder_post: function (channel_id, folder_id, on) {
        var key = 'post_folder:' + channel_id + ':' + folder_id;
        if (this.busy[key] || !this.team) return;
        var rules = NEWSBLUR.team_notifications;
        var rule = rules.rule_for_place(this.notify_rules(), 'folder', folder_id);
        var change = NEWSBLUR.team_channels.folder_post_change(rule, channel_id, on, this.team_channels.listing);
        if (change.action == 'none') {
            this.render();
            return;
        }
        var waiting = channel_id + ':' + folder_id;
        this.channel_view.folder_pending[waiting] = on;
        this.notify_changes = (this.notify_changes || 0) + 1;
        this.notify_saves_out = (this.notify_saves_out || 0) + 1;
        var done = function () {
            delete this.channel_view.folder_pending[waiting];
            this.notify_saves_out -= 1;
        };
        var options = {
            success: function (response) {
                done.call(this);
                this.rule_saved(response);
            },
            failure: function () {
                done.call(this);
            }
        };
        if (change.action == 'remove') {
            this.act(key, 'notifications/rule/delete', { rule_id: rule.rule_id }, options);
        } else {
            this.act(key, 'notifications/rule', _.omit(rules.rule_params(this.team.id, { kind: 'folder', folder_id: folder_id }, rule, change.fields), 'team_id'), options);
        }
    },

    // reader_team.js: Also post to (design 2, 7.1), after How in the rule editor: a chip for each of the team's
    // channels, on where the rule posts. A change saves the rule's whole channel list as the editor's other rows save
    // theirs (save_place_rule). A paused channel's chip says so. Anyone can add a channel from here, and with no
    // channel it is one line with that way. On a server with no channel key it shows only the channels the rule
    // already names, so they can be taken off.
    make_rule_post_row: function (place, rule) {
        var listing = this.team_channels && this.team_channels.listing;
        var chips = NEWSBLUR.team_channels.post_chips(rule, listing);
        if (!listing && !chips.length) return null;
        var busy = !!this.busy['rule:' + place.key];
        var add = listing && listing.can_change &&
            this.make_link_button('NB-team-channel-post-add', [this.make_glyph('plus'), gettext('Add a channel')]).attr('data-focus', 'channel-post-add');
        if (!chips.length) {
            return this.make_row('NB-team-channel-post-row', gettext('Also post to'), null, [
                $.make('div', { className: 'NB-team-channel-post-none' }, _.compact([
                    $.make('span', { className: 'NB-team-notify-quiet' }, gettext('No channel is connected yet.')),
                    add
                ]))
            ]);
        }
        return this.make_row('NB-team-channel-post-row', gettext('Also post to'),
            gettext('A story is posted once to each channel, however many teammates get it. Posts follow How often.'), _.compact([
                $.make('div', { className: 'NB-pref-chips NB-team-channel-post-chips' + (busy ? ' NB-busy' : '') }, _.map(chips, function (chip) {
                    var id = 'NB-team-channel-post-' + place.key.replace(':', '-') + '-' + chip.channel_id;
                    return $.make('div', { className: 'NB-pref-chip NB-team-channel-post-chip' }, [
                        $.make('input', {
                            type: 'checkbox',
                            id: id,
                            className: 'NB-team-channel-post-input',
                            checked: chip.on,
                            disabled: busy,
                            'data-channel-id': chip.channel_id,
                            'data-focus': 'channel-post:' + chip.channel_id
                        }),
                        $.make('label', { 'for': id }, _.compact([
                            this.make_glyph(NEWSBLUR.team_alerts ? NEWSBLUR.team_alerts.channel_kind_glyph(chip.kind) : (chip.kind == 'slack' ? 'slack' : 'webhook')),
                            this.make_text('', chip.name),
                            chip.paused && $.make('span', { className: 'NB-team-channel-post-tag' }, gettext('Paused'))
                        ]))
                    ]);
                }, this)),
                add,
                this.make_rule_error(place, 'post')
            ]));
    },

    toggle_rule_post: function (place, channel_id) {
        var rule = this.place_rule(place);
        if (!rule || this.busy['rule:' + place.key]) return;
        var ids = NEWSBLUR.team_channels.toggled_channel_ids(rule, this.team_channels.listing, channel_id);
        this.save_place_rule(place, { channel_ids: ids }, 'post');
    },

    bind_channel_events: function (on) {
        var self = this;
        var channel_id = function ($element) { return parseInt($element.attr('data-channel-id'), 10); };
        var workspace_id = function ($element) { return parseInt($element.attr('data-workspace-id'), 10); };
        on('.NB-team-channel-add', function () { this.open_add_channel(); });
        on('.NB-team-channel-kind-webhook', function () { this.open_channel_sheet({ kind: 'webhook' }, 'webhook_name'); });
        on('.NB-team-channel-kind-provider', function ($button) {
            this.open_channel_sheet({ kind: 'provider', provider: $button.attr('data-provider') }, 'provider_name');
        });
        on('.NB-team-provider-create', function ($button) {
            this.connect_provider_channel($button.attr('data-provider'));
        });
        on('.NB-team-channel-deliveries, .NB-team-channel-deliveries-refresh', function ($button) {
            this.open_channel_deliveries(channel_id($button));
        });
        on('.NB-team-delivery-replay', function ($button) {
            this.replay_channel_delivery(channel_id($button), parseInt($button.attr('data-delivery-id'), 10));
        });
        on('.NB-team-slack-add, .NB-team-slack-reconnect', function () { this.start_slack(); });
        on('.NB-team-channel-sheet-close, .NB-team-channel-done, .NB-team-channel-cancel', function () { this.close_channel_sheet(); });
        on('.NB-team-webhook-create', function () { this.create_webhook(); });
        on('.NB-team-channel-copy', function () { this.copy_channel_secret(); });
        on('.NB-team-channel-test', function ($button) { this.send_channel_test(channel_id($button)); });
        on('.NB-team-channel-try', function ($button) { this.try_channel_again(channel_id($button)); });
        on('.NB-team-channel-rename', function ($button) { this.edit_channel(channel_id($button), 'rename'); });
        on('.NB-team-channel-reconnect', function ($button) { this.edit_channel(channel_id($button), 'reconnect'); });
        on('.NB-team-channel-edit-save', function ($button) { this.save_channel_edit(channel_id($button), $button.attr('data-edit')); });
        on('.NB-team-channel-edit-cancel', function () {
            this.channel_view.editing = null;
            this.render();
        });
        on('.NB-team-channel-roll', function ($button) { this.ask_channel(channel_id($button), 'channel_roll', 'channel-roll-yes'); });
        on('.NB-team-channel-roll-yes', function ($button) { this.roll_channel_secret(channel_id($button)); });
        on('.NB-team-channel-remove', function ($button) { this.ask_channel(channel_id($button), 'channel_remove', 'channel-remove-yes'); });
        on('.NB-team-channel-remove-yes', function ($button) { this.remove_team_channel(channel_id($button)); });
        on('.NB-team-channel-choose-folders', function ($button) { this.open_channel_folders(channel_id($button)); });
        on('.NB-team-channel-preview', function ($button) { this.open_channel_sheet({ kind: 'preview', channel_id: channel_id($button) }); });
        on('.NB-team-slack-add-channel', function ($button) { this.open_slack_picker(workspace_id($button)); });
        on('.NB-team-slack-disconnect', function ($button) {
            this.confirming = 'slack_disconnect:' + workspace_id($button);
            this.focus_after_render = 'slack-disconnect-yes';
            this.render();
        });
        on('.NB-team-slack-disconnect-yes', function ($button) { this.disconnect_slack(workspace_id($button)); });
        on('.NB-team-slack-refresh', function () {
            var sheet = this.channel_view.sheet;
            if (sheet && sheet.kind == 'picker') this.open_slack_picker(sheet.workspace_id, true);
        });
        on('.NB-team-slack-pick', function ($button) { this.pick_slack_channel($button.attr('data-slack-channel-id')); });
        on('.NB-team-channel-post-add', function () { this.open_channels_from_editor(); });
        this.$modal.on('change', '.NB-team-channel-folder-input', function () {
            self.toggle_folder_post(parseInt($(this).attr('data-channel-id'), 10), parseInt($(this).attr('data-folder-id'), 10), this.checked);
        });
        this.$modal.on('change', '.NB-team-channel-post-input', function () {
            var place = self.open_rule_place();
            if (place) self.toggle_rule_post(place, parseInt($(this).attr('data-channel-id'), 10));
        });
        // reader_team.js: the search filters the picker's list as it is typed, drawing the list alone so the field
        // keeps the keyboard.
        this.$modal.on('input', '.NB-team-slack-search', function () {
            var sheet = self.channel_view.sheet;
            if (!sheet || sheet.kind != 'picker' || !sheet.answer) return;
            sheet.query = $(this).val();
            $('.NB-team-slack-list', self.$modal).replaceWith(self.make_slack_list(sheet));
        });
        // reader_team.js: in a channel's fields Enter saves, and Esc closes the sheet or the row's field, as Esc does
        // anywhere else in the group (step_back).
        this.$modal.on('keydown', '.NB-team-channel-edit-input, .NB-team-webhook-input, .NB-team-provider-input, .NB-team-slack-search', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                if ($(this).hasClass('NB-team-channel-edit-input')) self.save_channel_edit(parseInt($(this).attr('data-channel-id'), 10), $(this).attr('data-edit'));
                if ($(this).hasClass('NB-team-webhook-input')) self.create_webhook();
                if ($(this).hasClass('NB-team-provider-input') && self.channel_view.sheet && self.channel_view.sheet.kind == 'provider') {
                    self.connect_provider_channel(self.channel_view.sheet.provider);
                }
            } else if (e.which == 27) {
                e.preventDefault();
                e.stopPropagation();
                self.close_channel_sheet();
            }
        });
    },

    // reader_team.js: event bindings for Step 19 keyword/spike alerts, quiet hours, dedup, and broken feed controls.
    bind_alert_events: function (on) {
        var self = this;
        var alert_id = function ($el) { return parseInt($el.attr('data-alert-id'), 10); };
        on('.NB-team-keyword-add', function () { this.open_keyword_alert_editor(null); });
        on('.NB-team-keyword-edit', function ($btn) {
            var id = alert_id($btn);
            var item = _.find((this.team_alerts && this.team_alerts.keyword_alerts) || [], function (a) { return a.id === id; });
            if (item) this.open_keyword_alert_editor(item);
        });
        on('.NB-team-keyword-toggle', function ($btn) { this.toggle_keyword_alert_enabled(alert_id($btn)); });
        on('.NB-team-keyword-delete', function ($btn) {
            this.confirming = 'keyword_delete:' + alert_id($btn);
            this.render();
        });
        on('.NB-team-keyword-delete-yes', function ($btn) { this.delete_keyword_alert(alert_id($btn)); });
        on('.NB-team-kw-save', function () { this.save_keyword_alert(); });
        on('.NB-team-kw-cancel', function () { this.close_keyword_alert_editor(); });
        on('.NB-team-kw-audience', function ($btn) {
            var ed = this.alert_view && this.alert_view.keyword_editor;
            if (!ed) return;
            ed.audience = $btn.attr('data-audience');
            this.render();
        });
        on('.NB-team-kw-active-day', function ($btn) {
            var ed = this.alert_view && this.alert_view.keyword_editor;
            if (!ed || !NEWSBLUR.team_alerts) return;
            ed.active_days = NEWSBLUR.team_alerts.toggle_day(ed.active_days, parseInt($btn.attr('data-day-bit'), 10));
            this.render();
        });
        this.$modal.on('input change', '.NB-team-kw-name, .NB-team-kw-query, .NB-team-kw-folder, .NB-team-kw-spike-count, .NB-team-kw-spike-window, .NB-team-kw-spike-cooldown, .NB-team-kw-active-start, .NB-team-kw-active-end, .NB-team-kw-active-tz', function () {
            var ed = self.alert_view && self.alert_view.keyword_editor;
            if (!ed) return;
            var $el = $(this);
            if ($el.hasClass('NB-team-kw-name')) ed.name = $el.val();
            else if ($el.hasClass('NB-team-kw-query')) ed.query = $el.val();
            else if ($el.hasClass('NB-team-kw-folder')) ed.folder_id = $el.val();
            else if ($el.hasClass('NB-team-kw-spike-count')) ed.spike_count = $el.val();
            else if ($el.hasClass('NB-team-kw-spike-window')) ed.spike_window_minutes = $el.val();
            else if ($el.hasClass('NB-team-kw-spike-cooldown')) ed.spike_cooldown_minutes = $el.val();
            else if ($el.hasClass('NB-team-kw-active-start')) ed.active_start = $el.val();
            else if ($el.hasClass('NB-team-kw-active-end')) ed.active_end = $el.val();
            else if ($el.hasClass('NB-team-kw-active-tz')) ed.active_timezone = $el.val();
        });
        this.$modal.on('change', '.NB-team-kw-regex', function () {
            var ed = self.alert_view && self.alert_view.keyword_editor;
            if (!ed) return;
            ed.is_regex = !!this.checked;
            self.render();
        });
        this.$modal.on('change', '.NB-team-kw-match-field', function () {
            var ed = self.alert_view && self.alert_view.keyword_editor;
            if (!ed) return;
            var f = $(this).attr('data-field');
            ed.match_fields = this.checked ? _.union(ed.match_fields || [], [f]) : _.without(ed.match_fields || [], f);
        });
        this.$modal.on('change', '.NB-team-kw-spike-toggle', function () {
            var ed = self.alert_view && self.alert_view.keyword_editor;
            if (!ed) return;
            ed.spike_enabled = !!this.checked;
            self.render();
        });
        this.$modal.on('change', '.NB-team-kw-user', function () {
            var ed = self.alert_view && self.alert_view.keyword_editor;
            if (!ed) return;
            var uid = parseInt($(this).attr('data-user-id'), 10);
            ed.user_ids = this.checked ? _.union(ed.user_ids || [], [uid]) : _.without(ed.user_ids || [], uid);
        });
        this.$modal.on('change', '.NB-team-kw-delivery', function () {
            var ed = self.alert_view && self.alert_view.keyword_editor;
            if (!ed) return;
            ed[$(this).attr('data-channel')] = !!this.checked;
        });
        this.$modal.on('change', '.NB-team-kw-channel', function () {
            var ed = self.alert_view && self.alert_view.keyword_editor;
            if (!ed) return;
            var cid = parseInt($(this).attr('data-channel-id'), 10);
            ed.channel_ids = this.checked ? _.union(ed.channel_ids || [], [cid]) : _.without(ed.channel_ids || [], cid);
        });
        this.$modal.on('change', '.NB-team-kw-active-toggle', function () {
            var ed = self.alert_view && self.alert_view.keyword_editor;
            if (!ed) return;
            ed.active_enabled = !!this.checked;
            self.render();
        });
        // Quiet hours, dedup, and broken feed controls.
        on('.NB-team-quiet-toggle', function ($btn) { this.toggle_quiet_hours($btn.attr('data-scope')); });
        on('.NB-team-quiet-save', function ($btn) { this.save_quiet_hours($btn.attr('data-scope')); });
        on('.NB-team-quiet-clear', function ($btn) { this.clear_quiet_hours($btn.attr('data-scope')); });
        this.$modal.on('change', '.NB-team-quiet-start, .NB-team-quiet-end, .NB-team-quiet-tz', function () {
            var scope = $(this).attr('data-scope');
            var prop = scope === 'team' ? 'team_quiet_draft' : 'personal_quiet_draft';
            var saved = self.team_alerts && self.team_alerts.quiet_hours && self.team_alerts.quiet_hours[scope];
            var draft = _.clone(self.quiet_draft_for(scope, saved));
            draft.enabled = true;
            if ($(this).hasClass('NB-team-quiet-start')) draft.start = $(this).val();
            if ($(this).hasClass('NB-team-quiet-end')) draft.end = $(this).val();
            if ($(this).hasClass('NB-team-quiet-tz')) draft.timezone = $(this).val();
            self.alert_view = self.alert_view || {};
            self.alert_view[prop] = draft;
        });
        on('.NB-team-dedup-switch', function () { this.toggle_dedup_alerts(); });
        on('.NB-team-broken-switch', function () { this.toggle_broken_feed_alerts(); });
        this.$modal.on('change', '.NB-team-broken-channel-input', function () {
            self.toggle_broken_feed_channel(parseInt($(this).attr('data-channel-id'), 10));
        });
    },

    // =========================================
    // = Step 20: Digests & reports tab        =
    // =========================================

    // reader_team.js: loads team branding, scheduled email digests, daily AI team briefing, weekly report, and
    // per-folder publishing settings when the Digests & reports tab opens. Flat-team principle: every active
    // teammate sees and edits all controls except White Label (Premium Team Enterprise only).
    load_team_digests_tab: function () {
        if (!this.team || this.closed || !NEWSBLUR.team_digests) return;
        this.want_team_folders();
        this.team_digests = this.team_digests || {
            branding: null, digests: null, briefing_settings: null, briefings: null,
            report: null, report_days: 7, publishes: null, loading: false, error: null
        };
        var state = this.team_digests;
        state.loading = true;
        var team_id = this.team.id;
        var pending = 0;
        var finish = _.bind(function () {
            pending -= 1;
            if (pending <= 0) state.loading = false;
            if (!this.closed) this.render();
        }, this);
        if (this.model.load_team_branding) {
            pending += 1;
            this.model.load_team_branding(team_id, _.bind(function (res) {
                if (res && res.code == 1 && res.branding) state.branding = res.branding;
                finish();
            }, this), finish);
        }
        if (this.model.load_team_digests) {
            pending += 1;
            this.model.load_team_digests(team_id, _.bind(function (res) {
                if (res && res.code == 1) {
                    if (_.isArray(res.digests)) state.digests = res.digests;
                    if (res.branding) state.branding = res.branding;
                }
                finish();
            }, this), finish);
        }
        if (this.model.load_team_briefing) {
            pending += 1;
            this.model.load_team_briefing(team_id, _.bind(function (res) {
                if (res && res.code == 1) {
                    if (res.settings) state.briefing_settings = res.settings;
                    if (_.isArray(res.briefings)) state.briefings = res.briefings;
                }
                finish();
            }, this), finish);
        }
        if (this.model.load_team_weekly_report) {
            pending += 1;
            this.model.load_team_weekly_report(team_id, state.report_days || 7, _.bind(function (res) {
                if (res && res.code == 1 && res.report) state.report = res.report;
                finish();
            }, this), finish);
        }
        if (this.model.load_team_folder_publish) {
            pending += 1;
            this.model.load_team_folder_publish(team_id, null, _.bind(function (res) {
                if (res && res.code == 1 && _.isArray(res.publishes)) state.publishes = res.publishes;
                finish();
            }, this), finish);
        }
        if (!pending) state.loading = false;
    },

    // reader_team.js: the Digests & reports tab — five cards covering branding & Enterprise White Label,
    // scheduled email digests, daily AI team briefing, weekly report exports, and per-folder publishing.
    make_digests_tab: function () {
        if (!NEWSBLUR.team_digests || !this.team) return [];
        var can_edit = this.team.status === 'active';
        return _.compact([
            !can_edit && this.make_notice('warning', [$.make('div', { className: 'NB-team-notice-text' },
                gettext('This team\'s plan has ended. Digests, briefings, and public folder surfaces are paused until the team is active again.'))]),
            this.make_branding_group(can_edit),
            this.make_digests_group(can_edit),
            this.make_briefing_group(can_edit),
            this.make_weekly_report_group(),
            this.make_folder_publish_group(can_edit)
        ]);
    },

    // reader_team.js: quick link card inside a folder's settings (Folders tab) jumping straight to that folder's
    // publishing settings in Digests & reports.
    make_folder_publish_link_group: function (folder) {
        var lib = NEWSBLUR.team_digests;
        if (!lib || !folder || folder.id === null) return null;
        var publishes = (this.team_digests && this.team_digests.publishes) || [];
        var pub = _.find(publishes, function (p) { return p.folder_id === folder.id; });
        var active_count = pub ? lib.publish_surface_count(pub) : 0;
        var subtitle = pub
            ? (active_count
                ? interpolate(gettext('Currently published: %(surfaces)s.'), { surfaces: lib.publish_status_summary(pub) }, true)
                : gettext('All external surfaces are currently off. Configure a public page, RSS/JSON feed, or intranet widget.'))
            : gettext('Share public story metadata from this folder via a read-only page, RSS/JSON feed, or intranet embed widget.');
        return $.make('div', { className: 'NB-preference-group NB-team-folder-publish-link' }, [
            $.make('div', { className: 'NB-preference-group-title' }, gettext('Publishing & sharing')),
            $.make('div', { className: 'NB-preference-group-rows' }, [
                this.make_row('NB-team-folder-publish-row', gettext('External publishing'), subtitle, [
                    this.make_button('NB-team-folder-open-publish', [this.make_glyph('globe'), gettext('Configure publishing')])
                        .attr('data-folder-id', folder.id)
                ])
            ])
        ]);
    },

    open_folder_publishing: function (folder_id) {
        this.digest_view = this.digest_view || {};
        this.digest_view.publish_folder_id = folder_id;
        this.digest_view.publish_draft = null;
        this.scroll_digests_to = '.NB-team-digests-publish';
        this.switch_to_tab('digests');
    },

    // -----------------------------------------
    // 1. Team branding & Enterprise White Label
    // -----------------------------------------

    branding_draft_for: function () {
        var lib = NEWSBLUR.team_digests;
        this.digest_view = this.digest_view || {};
        if (this.digest_view.branding_draft) return this.digest_view.branding_draft;
        var b = (this.team_digests && this.team_digests.branding) || {};
        return {
            logo_url: b.logo_url || '',
            accent_color: b.accent_color || lib.DEFAULT_ACCENT_COLOR,
            sender_name: b.sender_name || '',
            white_label: !!b.white_label,
            clear_logo: false
        };
    },

    make_branding_group: function (can_edit) {
        var lib = NEWSBLUR.team_digests;
        var b = (this.team_digests && this.team_digests.branding) || {
            logo_url: '',
            accent_color: lib.DEFAULT_ACCENT_COLOR,
            sender_name: '',
            white_label: false,
            white_label_active: false,
            white_label_eligible: false,
            can_edit: can_edit
        };
        var editable = can_edit && b.can_edit !== false;
        var eligible = !!b.white_label_eligible;
        var draft = this.branding_draft_for();
        var pending_file = this.digest_view && this.digest_view.branding_logo_file;
        var busy = !!this.busy.branding;
        var disabled = !editable || busy;
        var accent_preview = lib.is_valid_hex_color(draft.accent_color) ? draft.accent_color.toUpperCase() : lib.DEFAULT_ACCENT_COLOR;
        var shown_logo = !draft.clear_logo && (draft.logo_url || b.logo_url);
        return $.make('div', { className: 'NB-preference-group NB-team-digests-branding' }, [
            $.make('div', { className: 'NB-team-notify-group-heading' }, _.compact([
                $.make('div', { className: 'NB-preference-group-title' }, gettext('Team branding & White Label')),
                b.white_label_active && $.make('span', { className: 'NB-team-digest-badge NB-team-digest-badge-enterprise' }, [
                    this.make_glyph('crown'),
                    gettext('White Label active')
                ])
            ])),
            $.make('div', { className: 'NB-preference-group-rows' }, [
                this.make_row('NB-team-brand-logo-row', gettext('Team logo'),
                    gettext('Shown at the top of email digests, public folder pages, and intranet widgets. PNG, JPEG, WebP, or GIF up to 512 KB.'),
                    _.compact([
                        shown_logo && $.make('div', { className: 'NB-team-brand-logo-preview' }, [
                            $.make('img', { src: shown_logo, alt: gettext('Team logo preview'), className: 'NB-team-brand-logo-img' }),
                            editable && this.make_link_button('NB-team-brand-logo-clear NB-team-notify-remove-link', gettext('Remove logo'))
                        ]),
                        $.make('div', { className: 'NB-team-brand-logo-controls' }, _.compact([
                            $.make('input', {
                                type: 'file',
                                accept: 'image/png,image/jpeg,image/webp,image/gif',
                                className: 'NB-team-brand-logo-file',
                                disabled: disabled,
                                'aria-label': gettext('Upload team logo image')
                            }),
                            this.make_button('NB-team-brand-logo-upload', [this.make_glyph('upload'), gettext('Upload logo')], { disabled: disabled }),
                            pending_file && $.make('span', { className: 'NB-team-digest-file-chip' },
                                interpolate(gettext('Selected: %(filename)s'), { filename: pending_file.name || gettext('image') }, true))
                        ])),
                        $.make('div', { className: 'NB-team-brand-url-line' }, [
                            $.make('input', {
                                type: 'url',
                                className: 'NB-team-input NB-team-brand-logo-url',
                                value: draft.logo_url && draft.logo_url.indexOf('data:') === 0 ? '' : (draft.logo_url || ''),
                                placeholder: 'https://example.com/logo.png',
                                disabled: disabled,
                                'aria-label': gettext('Logo HTTPS URL')
                            })
                        ])
                    ])),
                this.make_row('NB-team-brand-accent-row', gettext('Accent color'),
                    gettext('Used for email banners, headings, links, PDF reports, and published folder pages.'),
                    [
                        $.make('div', { className: 'NB-team-brand-accent-controls' }, [
                            $.make('input', {
                                type: 'color',
                                className: 'NB-team-brand-accent-picker',
                                value: accent_preview,
                                disabled: disabled,
                                'aria-label': gettext('Accent color picker')
                            }),
                            $.make('input', {
                                type: 'text',
                                className: 'NB-team-input NB-team-brand-accent-hex',
                                maxlength: 7,
                                value: draft.accent_color || lib.DEFAULT_ACCENT_COLOR,
                                placeholder: '#3B6B46',
                                disabled: disabled,
                                'aria-label': gettext('Accent color hex code')
                            }),
                            $.make('span', {
                                className: 'NB-team-brand-accent-swatch',
                                style: 'background-color:' + accent_preview
                            })
                        ])
                    ]),
                this.make_row('NB-team-brand-sender-row', gettext('Custom sender name'),
                    gettext('Display name on outgoing digest and briefing emails when Enterprise White Label is active.'),
                    [
                        $.make('input', {
                            type: 'text',
                            className: 'NB-team-input NB-team-brand-sender',
                            maxlength: 120,
                            value: draft.sender_name || '',
                            placeholder: this.team.name || gettext('Team Intelligence'),
                            disabled: disabled,
                            'aria-label': gettext('Custom sender name')
                        })
                    ]),
                this.make_row('NB-team-brand-wl-row', gettext('White Label'),
                    gettext('Remove NewsBlur logos, links, and footers from email digests, PDF/Excel reports, public pages, RSS feeds, and intranet widgets.'),
                    _.compact([
                        $.make('label', { className: 'NB-team-digest-check NB-team-brand-wl-toggle' + (eligible ? '' : ' NB-disabled') }, [
                            $.make('input', {
                                type: 'checkbox',
                                className: 'NB-team-brand-white-label',
                                checked: eligible && !!draft.white_label,
                                disabled: disabled || !eligible
                            }),
                            $.make('span', gettext('Enable White Label branding')),
                            $.make('span', { className: 'NB-team-digest-badge NB-team-digest-badge-enterprise' }, [
                                this.make_glyph('crown'),
                                gettext('Premium Team Enterprise')
                            ])
                        ]),
                        !eligible && $.make('div', { className: 'NB-team-brand-wl-note NB-team-notify-quiet' }, _.compact([
                            $.make('span', gettext('White Label is available on Premium Team Enterprise. ')),
                            can_edit && this.make_link_button('NB-team-open-upgrade', gettext('Upgrade to Enterprise'))
                        ])),
                        this.make_error('branding'),
                        $.make('div', { className: 'NB-team-buttons NB-team-digest-save-row' }, [
                            this.make_button('NB-team-brand-save', busy ? gettext('Saving...') : gettext('Save branding'), { color: 'green', disabled: disabled })
                        ])
                    ]))
            ])
        ]);
    },

    select_branding_logo_file: function (file) {
        var lib = NEWSBLUR.team_digests;
        if (!lib || !file) return;
        var check = lib.validate_logo_file(file);
        if (!check.valid) {
            this.errors.branding = check.error;
            this.render();
            return;
        }
        this.digest_view = this.digest_view || {};
        this.digest_view.branding_draft = _.clone(this.branding_draft_for());
        this.digest_view.branding_draft.clear_logo = false;
        this.digest_view.branding_logo_file = file;
        delete this.errors.branding;
        this.render();
    },

    clear_branding_logo: function () {
        this.digest_view = this.digest_view || {};
        var draft = _.clone(this.branding_draft_for());
        draft.clear_logo = true;
        draft.logo_url = '';
        this.digest_view.branding_draft = draft;
        this.digest_view.branding_logo_file = null;
        this.save_branding();
    },

    save_branding: function () {
        var lib = NEWSBLUR.team_digests;
        if (!lib || !this.team || this.busy.branding) return;
        var current = (this.team_digests && this.team_digests.branding) || {};
        var draft = _.clone(this.branding_draft_for());
        var logo_file = this.digest_view && this.digest_view.branding_logo_file;
        var check = lib.validate_branding(_.extend({}, draft, { logo_file: logo_file }), current);
        if (!check.valid) {
            this.errors.branding = check.error;
            this.render();
            return;
        }
        var payload = {
            accent_color: check.normalized.accent_color,
            sender_name: check.normalized.sender_name
        };
        if (check.normalized.clear_logo) {
            payload.clear_logo = 1;
        } else if (logo_file) {
            payload.logo = logo_file;
        } else if (draft.logo_url !== (current.logo_url || '')) {
            payload.logo_url = check.normalized.logo_url;
        }
        if (current.white_label_eligible) {
            payload.white_label = check.normalized.white_label ? 1 : 0;
        }
        this.busy.branding = true;
        delete this.errors.branding;
        this.set_status('saving', gettext('Saving...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy.branding;
            this.errors.branding = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_branding(this.team.id, payload, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy.branding;
            this.team_digests.branding = res.branding;
            this.digest_view.branding_draft = null;
            this.digest_view.branding_logo_file = null;
            this.activity.stale = true;
            this.set_status('saved', gettext('Saved'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    // -----------------------------------------
    // 2. Scheduled email digests
    // -----------------------------------------

    make_digests_group: function (can_edit) {
        var list = this.team_digests && this.team_digests.digests;
        var editor = this.digest_view && this.digest_view.digest_editor;
        var preview = this.digest_view && this.digest_view.preview;
        var rows = [];
        if (list === null && this.team_digests && this.team_digests.loading) {
            rows.push($.make('div', { className: 'NB-team-notify-group-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]));
        } else if (list && list.length) {
            rows.push($.make('div', { className: 'NB-team-digest-list' }, _.map(list, function (item) {
                return this.make_digest_row(item, can_edit);
            }, this)));
        } else if (!editor) {
            rows.push($.make('div', { className: 'NB-team-channels-empty NB-team-notify-quiet' },
                gettext('No scheduled email digests yet. Send curated updates from any team folder to stakeholders or teammates on a daily or weekly schedule.')));
        }
        if (editor) {
            rows.push(this.make_digest_editor(editor, can_edit));
        }
        if (preview) {
            rows.push(this.make_digest_preview_sheet(preview));
        }
        return $.make('div', { className: 'NB-preference-group NB-team-digests-list-group' }, [
            $.make('div', { className: 'NB-team-notify-group-heading' }, _.compact([
                $.make('div', { className: 'NB-preference-group-title' }, gettext('Email digests')),
                !editor && this.make_button('NB-team-digest-add', [this.make_glyph('plus'), gettext('New digest')], { disabled: !can_edit })
                    .attr('data-focus', 'digest-add')
            ])),
            $.make('div', { className: 'NB-preference-group-rows' }, _.compact(rows))
        ]);
    },

    make_digest_row: function (item, can_edit) {
        var lib = NEWSBLUR.team_digests;
        var key = 'digest:' + item.id;
        var send_key = 'digest_send:' + item.id;
        var busy = !!this.busy[key] || !!this.busy[send_key];
        var active_count = lib.active_recipient_count(item);
        var unsub_count = lib.unsubscribed_recipient_count(item);
        var confirming = this.confirming === 'digest_delete:' + item.id;
        var stats_open = this.digest_view && this.digest_view.stats_digest_id === item.id;
        var send_notice = this.digest_view && this.digest_view.last_send_notice && this.digest_view.last_send_notice.digest_id === item.id
            ? this.digest_view.last_send_notice.send : null;
        var recipient_text = interpolate(
            ngettext('%(count)s recipient', '%(count)s recipients', active_count),
            { count: active_count }, true
        );
        if (unsub_count > 0) {
            recipient_text += ' · ' + interpolate(
                ngettext('%(count)s unsubscribed', '%(count)s unsubscribed', unsub_count),
                { count: unsub_count }, true
            );
        }
        return $.make('div', {
            className: 'NB-team-digest-row' + (item.enabled ? '' : ' NB-team-digest-row-off'),
            'data-digest-id': item.id
        }, _.compact([
            $.make('div', { className: 'NB-team-digest-row-head' }, [
                $.make('div', { className: 'NB-team-digest-row-main' }, [
                    $.make('div', { className: 'NB-team-digest-row-title' }, _.compact([
                        this.make_text('NB-team-digest-name', item.name),
                        $.make('span', {
                            className: 'NB-team-digest-status ' + (item.enabled ? 'NB-team-digest-status-on' : 'NB-team-digest-status-off')
                        }, item.enabled ? gettext('Active') : gettext('Paused')),
                        $.make('span', { className: 'NB-team-digest-badge NB-team-digest-badge-layout' }, lib.layout_label(item.layout)),
                        $.make('span', { className: 'NB-team-digest-badge NB-team-digest-badge-folder' },
                            item.folder_title || gettext('All team folders'))
                    ])),
                    $.make('div', { className: 'NB-team-digest-row-meta NB-team-notify-quiet' }, [
                        $.make('span', lib.schedule_summary(item)),
                        $.make('span', { className: 'NB-team-digest-dot' }, ' · '),
                        $.make('span', { className: 'NB-team-digest-recipients-count' }, recipient_text)
                    ])
                ]),
                $.make('div', { className: 'NB-team-digest-row-actions' }, _.compact([
                    this.make_button('NB-team-digest-send', [
                        this.make_glyph('paper-plane'),
                        this.busy[send_key] ? gettext('Sending...') : gettext('Send now')
                    ], { disabled: !can_edit || busy || active_count === 0 }).attr('data-digest-id', item.id),
                    this.make_link_button('NB-team-digest-stats' + (stats_open ? ' NB-active' : ''), gettext('Stats'))
                        .attr('data-digest-id', item.id),
                    this.make_link_button('NB-team-digest-row-preview', gettext('Preview'))
                        .attr('data-digest-id', item.id),
                    can_edit && this.make_link_button('NB-team-digest-edit', gettext('Edit'))
                        .attr('data-digest-id', item.id),
                    can_edit && this.make_link_button('NB-team-digest-delete NB-team-notify-remove-link', gettext('Delete'))
                        .attr('data-digest-id', item.id)
                ]))
            ]),
            send_notice && $.make('div', { className: 'NB-team-digest-send-notice' }, [
                this.make_glyph('check'),
                $.make('span', interpolate(
                    ngettext('Sent %(stories)s stories to %(count)s recipient.', 'Sent %(stories)s stories to %(count)s recipients.', send_notice.recipient_count || 0),
                    { stories: send_notice.story_count || 0, count: send_notice.recipient_count || 0 }, true
                ))
            ]),
            confirming && this.make_confirm([
                $.make('div', interpolate(gettext('Delete %(name)s?'), { name: item.name }, true)),
                this.make_text('NB-team-confirm-detail', gettext('Scheduled sends and recipient tracking history for this digest will be removed.'))
            ], 'NB-team-digest-delete-yes', gettext('Delete'), key, { 'data-digest-id': item.id }),
            stats_open && this.make_digest_stats_drawer(item),
            this.make_error(key),
            this.make_error(send_key)
        ]));
    },

    make_digest_editor: function (ed, can_edit) {
        var lib = NEWSBLUR.team_digests;
        var key = 'digest_editor';
        var busy = !!this.busy[key];
        var disabled = !can_edit || busy;
        var folders = (this.folders && this.folders.listing && this.folders.listing.folders) || [];
        var layouts = lib.layout_choices();
        var cadences = lib.cadence_choices();
        var weekdays = lib.weekday_names();
        var hours = lib.hour_choices();
        var tz_list = lib.timezone_choices(ed.timezone, lib.browser_timezone());
        var parsed = lib.parse_recipients(ed.recipients_text);
        var rec_badge = parsed.valid
            ? interpolate(ngettext('%(count)s recipient', '%(count)s recipients', parsed.count), { count: parsed.count }, true)
            : parsed.error;
        return $.make('div', { className: 'NB-team-channel-sheet NB-team-digest-sheet' }, _.compact([
            $.make('button', { type: 'button', className: 'NB-team-channel-sheet-close NB-team-digest-cancel', 'aria-label': gettext('Close') }, [this.make_glyph('x')]),
            this.make_channel_sheet_title(ed.digest_id ? gettext('Edit email digest') : gettext('New email digest')),
            $.make('div', { className: 'NB-team-kw-grid' }, [
                $.make('div', { className: 'NB-team-kw-field' }, [
                    $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-digest-name' }, gettext('Digest name')),
                    $.make('input', {
                        type: 'text',
                        id: 'NB-team-digest-name',
                        className: 'NB-team-input NB-team-digest-name-input',
                        maxlength: 120,
                        value: ed.name || '',
                        placeholder: gettext('e.g. Weekly Industry Briefing'),
                        disabled: disabled
                    })
                ]),
                $.make('div', { className: 'NB-team-kw-field' }, [
                    $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-digest-folder' }, gettext('Team folder')),
                    $.make('select', { id: 'NB-team-digest-folder', className: 'NB-team-digest-folder-select', disabled: disabled }, [
                        $.make('option', { value: '', selected: !ed.folder_id }, gettext('All team folders'))
                    ].concat(_.map(folders, function (f) {
                        return $.make('option', { value: String(f.id), selected: String(ed.folder_id || '') === String(f.id) }, f.title);
                    })))
                ])
            ]),
            $.make('div', { className: 'NB-team-kw-section' }, [
                $.make('div', { className: 'NB-team-field-label' }, gettext('Layout')),
                $.make('div', { className: 'NB-team-digest-layout-cards', role: 'radiogroup', 'aria-label': gettext('Digest layout') },
                    _.map(layouts, function (choice) {
                        var active = (ed.layout || 'magazine') === choice.key;
                        return $.make('button', {
                            type: 'button',
                            role: 'radio',
                            'aria-checked': active ? 'true' : 'false',
                            className: 'NB-team-digest-layout-card' + (active ? ' NB-active' : ''),
                            'data-layout': choice.key,
                            disabled: disabled
                        }, [
                            $.make('div', { className: 'NB-team-digest-layout-card-title' }, choice.label),
                            $.make('div', { className: 'NB-team-digest-layout-card-desc' }, choice.description)
                        ]);
                    }))
            ]),
            $.make('div', { className: 'NB-team-kw-section' }, [
                $.make('div', { className: 'NB-team-field-label' }, gettext('Schedule')),
                $.make('div', { className: 'NB-team-digest-schedule-row' }, _.compact([
                    $.make('select', { className: 'NB-team-digest-cadence', disabled: disabled, 'aria-label': gettext('Send cadence') },
                        _.map(cadences, function (c) {
                            return $.make('option', { value: c.value, selected: (ed.cadence || 'weekly') === c.value }, c.label);
                        })),
                    (ed.cadence || 'weekly') === 'weekly' && $.make('select', { className: 'NB-team-digest-day', disabled: disabled, 'aria-label': gettext('Day of week') },
                        _.map(weekdays, function (day_label, idx) {
                            return $.make('option', { value: String(idx), selected: Number(ed.send_day || 0) === idx }, day_label);
                        })),
                    $.make('select', { className: 'NB-team-digest-hour', disabled: disabled, 'aria-label': gettext('Send hour') },
                        _.map(hours, function (h) {
                            return $.make('option', { value: String(h.value), selected: Number(ed.send_hour === undefined ? 8 : ed.send_hour) === h.value }, h.label);
                        })),
                    $.make('select', { className: 'NB-team-digest-tz', disabled: disabled, 'aria-label': gettext('Timezone') },
                        _.map(tz_list, function (tz) {
                            return $.make('option', { value: tz, selected: tz === ed.timezone }, tz);
                        }))
                ]))
            ]),
            $.make('div', { className: 'NB-team-kw-grid NB-team-kw-section' }, [
                $.make('div', { className: 'NB-team-kw-field' }, [
                    $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-digest-max' }, gettext('Max stories per issue (1–50)')),
                    $.make('input', {
                        type: 'number',
                        id: 'NB-team-digest-max',
                        min: 1,
                        max: 50,
                        className: 'NB-team-input NB-team-digest-max-stories',
                        value: ed.max_stories || 20,
                        disabled: disabled
                    })
                ]),
                $.make('div', { className: 'NB-team-kw-field' }, [
                    $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-digest-intro' }, gettext('Intro note (optional)')),
                    $.make('input', {
                        type: 'text',
                        id: 'NB-team-digest-intro',
                        className: 'NB-team-input NB-team-digest-intro',
                        maxlength: 2000,
                        value: ed.intro_note || '',
                        placeholder: gettext('Short context shown at the top of each email'),
                        disabled: disabled
                    })
                ])
            ]),
            $.make('div', { className: 'NB-team-kw-section' }, [
                $.make('div', { className: 'NB-team-digest-recipients-head' }, [
                    $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-digest-recipients' }, gettext('Recipients (teammates or external emails)')),
                    $.make('span', { className: 'NB-team-digest-recipients-badge' + (parsed.valid ? '' : ' NB-invalid') }, rec_badge)
                ]),
                $.make('textarea', {
                    id: 'NB-team-digest-recipients',
                    className: 'NB-team-digest-textarea NB-team-digest-recipients',
                    rows: 3,
                    placeholder: 'Alex Rivera <alex@client.example.com>, team@partner.example.com',
                    disabled: disabled
                }, ed.recipients_text || ''),
                $.make('div', { className: 'NB-team-notify-quiet NB-team-digest-hint' },
                    gettext('Separate addresses with commas or new lines. External recipients are added directly and every digest includes a one-click unsubscribe link.'))
            ]),
            $.make('div', { className: 'NB-team-kw-section NB-team-digest-toggles' }, [
                $.make('label', { className: 'NB-team-digest-check' }, [
                    $.make('input', {
                        type: 'checkbox',
                        className: 'NB-team-digest-ai-summary',
                        checked: !!ed.include_ai_summary || ed.layout === 'executive',
                        disabled: disabled || ed.layout === 'executive'
                    }),
                    $.make('span', ed.layout === 'executive'
                        ? gettext('Include AI executive summary (always on for Executive layout)')
                        : gettext('Include AI executive summary'))
                ]),
                $.make('label', { className: 'NB-team-digest-check' }, [
                    $.make('input', {
                        type: 'checkbox',
                        className: 'NB-team-digest-track',
                        checked: ed.track_opens_clicks !== false,
                        disabled: disabled
                    }),
                    $.make('span', gettext('Track opens and clicks per recipient'))
                ]),
                $.make('label', { className: 'NB-team-digest-check' }, [
                    $.make('input', {
                        type: 'checkbox',
                        className: 'NB-team-digest-enabled',
                        checked: ed.enabled !== false,
                        disabled: disabled
                    }),
                    $.make('span', gettext('Enabled (send automatically on schedule)'))
                ])
            ]),
            this.make_error(key),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button('NB-team-digest-save', busy ? gettext('Saving...') : gettext('Save digest'), { color: 'green', disabled: disabled }),
                this.make_button('NB-team-digest-preview', [this.make_glyph('receipts'), gettext('Preview')], { disabled: busy }),
                this.make_button('NB-team-digest-cancel', gettext('Cancel'), { disabled: busy })
            ])
        ]));
    },

    make_digest_preview_sheet: function (preview) {
        return $.make('div', { className: 'NB-team-channel-sheet NB-team-digest-preview-sheet' }, _.compact([
            $.make('button', { type: 'button', className: 'NB-team-channel-sheet-close NB-team-digest-preview-close', 'aria-label': gettext('Close preview') }, [this.make_glyph('x')]),
            $.make('div', { className: 'NB-team-deliveries-head' }, _.compact([
                this.make_channel_sheet_title(preview.title || gettext('Digest preview')),
                !preview.loading && !preview.error && $.make('span', { className: 'NB-team-digest-badge NB-team-digest-badge-layout' },
                    interpolate(ngettext('%(count)s story', '%(count)s stories', preview.story_count || 0), { count: preview.story_count || 0 }, true))
            ])),
            preview.loading && $.make('div', { className: 'NB-team-notify-group-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]),
            preview.error && $.make('div', { className: 'NB-team-error' }, preview.error),
            !preview.loading && !preview.error && $.make('iframe', {
                className: 'NB-team-digest-preview-frame',
                sandbox: '',
                srcdoc: preview.html || '',
                title: gettext('Digest email preview')
            })
        ]));
    },

    make_digest_stats_drawer: function (item) {
        var lib = NEWSBLUR.team_digests;
        var view = this.digest_view || {};
        var stats = view.stats;
        var summary = stats ? lib.summarize_digest_stats(stats) : null;
        return $.make('div', { className: 'NB-team-digest-stats-drawer' }, _.compact([
            $.make('div', { className: 'NB-team-digest-stats-head' }, [
                $.make('div', { className: 'NB-team-digest-stats-title' }, [
                    $.make('b', gettext('Open & click stats')),
                    stats && $.make('span', { className: 'NB-team-digest-badge NB-team-digest-badge-folder' },
                        stats.track_opens_clicks ? gettext('Tracking on') : gettext('Tracking off'))
                ]),
                this.make_link_button('NB-team-digest-stats-close', gettext('Hide stats'))
            ]),
            view.stats_loading && $.make('div', { className: 'NB-team-notify-group-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]),
            view.stats_error && $.make('div', { className: 'NB-team-error' }, view.stats_error),
            stats && !view.stats_loading && $.make('div', { className: 'NB-team-digest-stats-content' }, [
                $.make('div', { className: 'NB-team-digest-stats-summary' }, [
                    $.make('span', interpolate(ngettext('%(count)s send', '%(count)s sends', summary.send_count), { count: summary.send_count }, true)),
                    $.make('span', interpolate(gettext('Avg open rate: %(rate)s'), { rate: summary.avg_open_rate_text }, true)),
                    $.make('span', interpolate(gettext('Avg click rate: %(rate)s'), { rate: summary.avg_click_rate_text }, true))
                ]),
                $.make('div', { className: 'NB-team-field-label' }, gettext('Recent sends')),
                stats.sends && stats.sends.length
                    ? $.make('table', { className: 'NB-team-digest-table NB-team-digest-stats-sends' }, [
                        $.make('thead', [$.make('tr', [
                            $.make('th', gettext('Sent')),
                            $.make('th', gettext('Subject')),
                            $.make('th', gettext('Recipients')),
                            $.make('th', gettext('Opens')),
                            $.make('th', gettext('Clicks'))
                        ])]),
                        $.make('tbody', _.map(stats.sends, function (row) {
                            var fmt = lib.format_send_stat(row);
                            return $.make('tr', [
                                $.make('td', { className: 'NB-num' }, fmt.date_text),
                                $.make('td', fmt.subject),
                                $.make('td', { className: 'NB-num' }, String(fmt.recipient_count)),
                                $.make('td', { className: 'NB-num' }, fmt.unique_opens + ' (' + fmt.open_rate_text + ')'),
                                $.make('td', { className: 'NB-num' }, fmt.unique_clicks + ' (' + fmt.click_rate_text + ')')
                            ]);
                        }))
                    ])
                    : $.make('div', { className: 'NB-team-notify-quiet NB-team-digest-empty-sub' }, gettext('No issues sent yet.')),
                $.make('div', { className: 'NB-team-field-label NB-team-digest-subhead' }, gettext('Recipients')),
                stats.recipients && stats.recipients.length
                    ? $.make('table', { className: 'NB-team-digest-table NB-team-digest-stats-recipients' }, [
                        $.make('thead', [$.make('tr', [
                            $.make('th', gettext('Recipient')),
                            $.make('th', gettext('Opens')),
                            $.make('th', gettext('Clicks')),
                            $.make('th', gettext('Status'))
                        ])]),
                        $.make('tbody', _.map(stats.recipients, function (rec) {
                            var label = rec.name ? (rec.name + ' <' + rec.email + '>') : rec.email;
                            return $.make('tr', [
                                $.make('td', label),
                                $.make('td', { className: 'NB-num' }, String(rec.opens || 0)),
                                $.make('td', { className: 'NB-num' }, String(rec.clicks || 0)),
                                $.make('td', rec.unsubscribed
                                    ? $.make('span', { className: 'NB-team-digest-unsub-badge' }, gettext('Unsubscribed'))
                                    : $.make('span', { className: 'NB-team-digest-sub-badge' }, gettext('Subscribed')))
                            ]);
                        }))
                    ])
                    : $.make('div', { className: 'NB-team-notify-quiet NB-team-digest-empty-sub' }, gettext('No recipients added yet.'))
            ])
        ]));
    },

    open_digest_editor: function (digest_item) {
        var lib = NEWSBLUR.team_digests;
        if (!lib) return;
        this.digest_view = this.digest_view || {};
        this.want_team_folders();
        delete this.errors.digest_editor;
        if (digest_item) {
            this.digest_view.digest_editor = {
                digest_id: digest_item.id,
                name: digest_item.name || '',
                folder_id: digest_item.folder_id ? String(digest_item.folder_id) : '',
                layout: digest_item.layout || 'magazine',
                cadence: digest_item.cadence || 'weekly',
                send_day: digest_item.send_day !== undefined ? digest_item.send_day : 0,
                send_hour: digest_item.send_hour !== undefined ? digest_item.send_hour : 8,
                timezone: digest_item.timezone || lib.browser_timezone(),
                max_stories: digest_item.max_stories || 20,
                intro_note: digest_item.intro_note || '',
                recipients_text: lib.format_recipients_text(digest_item.recipients),
                include_ai_summary: !!digest_item.include_ai_summary,
                track_opens_clicks: digest_item.track_opens_clicks !== false,
                enabled: digest_item.enabled !== false
            };
        } else {
            this.digest_view.digest_editor = {
                digest_id: null,
                name: '',
                folder_id: '',
                layout: 'magazine',
                cadence: 'weekly',
                send_day: 0,
                send_hour: 8,
                timezone: lib.browser_timezone(),
                max_stories: 20,
                intro_note: '',
                recipients_text: '',
                include_ai_summary: false,
                track_opens_clicks: true,
                enabled: true
            };
        }
        this.scroll_digests_to = '.NB-team-digest-sheet';
        this.render();
    },

    close_digest_editor: function () {
        if (this.digest_view) this.digest_view.digest_editor = null;
        delete this.errors.digest_editor;
        this.render();
    },

    close_digest_preview: function () {
        if (this.digest_view) this.digest_view.preview = null;
        this.render();
    },

    close_digest_stats: function () {
        if (this.digest_view) {
            this.digest_view.stats_digest_id = null;
            this.digest_view.stats = null;
            this.digest_view.stats_loading = false;
            this.digest_view.stats_error = null;
        }
        this.render();
    },

    save_digest: function () {
        var lib = NEWSBLUR.team_digests;
        var ed = this.digest_view && this.digest_view.digest_editor;
        if (!lib || !ed || !this.team || this.busy.digest_editor) return;
        var check = lib.validate_digest({
            name: ed.name,
            folder_id: ed.folder_id,
            layout: ed.layout,
            cadence: ed.cadence,
            send_day: ed.send_day,
            send_hour: ed.send_hour,
            timezone: ed.timezone,
            max_stories: ed.max_stories,
            intro_note: ed.intro_note,
            include_ai_summary: ed.include_ai_summary,
            track_opens_clicks: ed.track_opens_clicks,
            enabled: ed.enabled,
            recipients: ed.recipients_text
        });
        if (!check.valid) {
            this.errors.digest_editor = check.error;
            this.render();
            return;
        }
        var norm = check.normalized;
        var payload = {
            name: norm.name,
            folder_id: norm.folder_id,
            layout: norm.layout,
            cadence: norm.cadence,
            send_day: norm.send_day,
            send_hour: norm.send_hour,
            timezone: norm.timezone,
            max_stories: norm.max_stories,
            intro_note: norm.intro_note,
            include_ai_summary: norm.include_ai_summary ? 1 : 0,
            track_opens_clicks: norm.track_opens_clicks ? 1 : 0,
            enabled: norm.enabled ? 1 : 0,
            recipients: ed.recipients_text || ''
        };
        if (ed.digest_id) payload.digest_id = ed.digest_id;
        this.busy.digest_editor = true;
        delete this.errors.digest_editor;
        this.set_status('saving', gettext('Saving...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy.digest_editor;
            this.errors.digest_editor = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_digest(this.team.id, payload, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy.digest_editor;
            if (_.isArray(res.digests)) this.team_digests.digests = res.digests;
            this.digest_view.digest_editor = null;
            this.activity.stale = true;
            this.set_status('saved', gettext('Saved'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    preview_digest: function (digest_id) {
        if (!this.team) return;
        this.digest_view = this.digest_view || {};
        var payload = {};
        var title = gettext('Digest preview');
        if (digest_id) {
            payload.digest_id = digest_id;
            var item = _.find((this.team_digests && this.team_digests.digests) || [], function (d) { return d.id === digest_id; });
            if (item) title = item.name;
        } else if (this.digest_view.digest_editor) {
            var ed = this.digest_view.digest_editor;
            title = $.trim(ed.name || '') || gettext('Draft preview');
            payload = {
                name: ed.name || '',
                folder_id: ed.folder_id || '',
                layout: ed.layout || 'magazine',
                cadence: ed.cadence || 'weekly',
                max_stories: ed.max_stories || 20,
                intro_note: ed.intro_note || '',
                include_ai_summary: (ed.include_ai_summary || ed.layout === 'executive') ? 1 : 0
            };
        }
        this.digest_view.preview = { loading: true, title: title, html: '', plain: '', story_count: 0, error: null };
        this.scroll_digests_to = '.NB-team-digest-preview-sheet';
        this.render();
        var done_fail = _.bind(function (res) {
            if (this.digest_view && this.digest_view.preview) {
                this.digest_view.preview.loading = false;
                this.digest_view.preview.error = this.failure_message(res);
            }
            if (!this.closed) this.render();
        }, this);
        this.model.preview_team_digest(this.team.id, payload, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            if (this.digest_view && this.digest_view.preview) {
                this.digest_view.preview.loading = false;
                this.digest_view.preview.html = res.html || '';
                this.digest_view.preview.plain = res.plain || '';
                this.digest_view.preview.story_count = res.story_count || 0;
                this.digest_view.preview.ai_summary = res.ai_summary || '';
            }
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    send_digest_now: function (digest_id) {
        var key = 'digest_send:' + digest_id;
        if (!this.team || this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.set_status('saving', gettext('Sending...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy[key];
            this.errors[key] = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.send_team_digest(this.team.id, digest_id, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy[key];
            if (_.isArray(res.digests)) this.team_digests.digests = res.digests;
            this.digest_view = this.digest_view || {};
            this.digest_view.last_send_notice = { digest_id: digest_id, send: res.send || {} };
            this.activity.stale = true;
            this.set_status('saved', gettext('Digest sent'));
            if (this.digest_view.stats_digest_id === digest_id) {
                this.load_digest_stats(digest_id);
            } else if (!this.closed) {
                this.render();
            }
        }, this), done_fail);
    },

    toggle_digest_stats: function (digest_id) {
        this.digest_view = this.digest_view || {};
        if (this.digest_view.stats_digest_id === digest_id) {
            this.close_digest_stats();
            return;
        }
        this.load_digest_stats(digest_id);
    },

    load_digest_stats: function (digest_id) {
        if (!this.team) return;
        this.digest_view = this.digest_view || {};
        this.digest_view.stats_digest_id = digest_id;
        this.digest_view.stats = null;
        this.digest_view.stats_loading = true;
        this.digest_view.stats_error = null;
        this.render();
        var done_fail = _.bind(function (res) {
            if (this.digest_view && this.digest_view.stats_digest_id === digest_id) {
                this.digest_view.stats_loading = false;
                this.digest_view.stats_error = this.failure_message(res);
            }
            if (!this.closed) this.render();
        }, this);
        this.model.load_team_digest_stats(this.team.id, digest_id, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            if (this.digest_view && this.digest_view.stats_digest_id === digest_id) {
                this.digest_view.stats_loading = false;
                this.digest_view.stats = res.stats;
            }
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    delete_digest: function (digest_id) {
        var key = 'digest:' + digest_id;
        if (!this.team || this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy[key];
            this.errors[key] = this.failure_message(res);
            if (!this.closed) this.render();
        }, this);
        this.model.delete_team_digest(this.team.id, digest_id, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy[key];
            this.confirming = null;
            if (_.isArray(res.digests)) this.team_digests.digests = res.digests;
            if (this.digest_view && this.digest_view.stats_digest_id === digest_id) {
                this.digest_view.stats_digest_id = null;
                this.digest_view.stats = null;
            }
            this.activity.stale = true;
            this.set_status('saved', gettext('Removed'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    // -----------------------------------------
    // 3. Daily AI team briefing
    // -----------------------------------------

    briefing_draft_for: function () {
        var lib = NEWSBLUR.team_digests;
        this.digest_view = this.digest_view || {};
        if (this.digest_view.briefing_draft) return this.digest_view.briefing_draft;
        var s = (this.team_digests && this.team_digests.briefing_settings) || {};
        return {
            enabled: !!s.enabled,
            folder_ids: (s.folder_ids || []).slice(),
            hour: s.hour !== undefined ? s.hour : lib.DEFAULT_BRIEFING_HOUR,
            timezone: s.timezone || lib.browser_timezone(),
            email_teammates: !!s.email_teammates
        };
    },

    make_briefing_group: function (can_edit) {
        var lib = NEWSBLUR.team_digests;
        var settings = (this.team_digests && this.team_digests.briefing_settings) || {
            enabled: false, folder_ids: [], hour: lib.DEFAULT_BRIEFING_HOUR, timezone: 'UTC', email_teammates: false, can_edit: can_edit
        };
        var editable = can_edit && settings.can_edit !== false;
        var draft = this.briefing_draft_for();
        var busy_save = !!this.busy.briefing_settings;
        var busy_gen = !!this.busy.briefing_generate;
        var disabled = !editable || busy_save;
        var folders = (this.folders && this.folders.listing && this.folders.listing.folders) || [];
        var hours = lib.hour_choices();
        var tz_list = lib.timezone_choices(draft.timezone, lib.browser_timezone());
        var briefings = (this.team_digests && this.team_digests.briefings) || [];
        var selected_id = this.digest_view && this.digest_view.selected_briefing_id;
        var selected = (selected_id && _.find(briefings, function (b) { return b.id === selected_id; })) || briefings[0] || null;
        var $briefing_body = null;
        if (selected) {
            var safe_html = lib.sanitize_briefing_html(selected.summary_html || '');
            $briefing_body = $.make('div', { className: 'NB-team-briefing-body' });
            if ($briefing_body.html) {
                $briefing_body.html(safe_html);
            } else {
                $briefing_body.text(safe_html);
            }
        }
        return $.make('div', { className: 'NB-preference-group NB-team-digests-briefing' }, [
            $.make('div', { className: 'NB-team-notify-group-heading' }, [
                $.make('div', { className: 'NB-preference-group-title' }, gettext('Daily AI team briefing')),
                this.make_button('NB-team-briefing-generate', [
                    this.make_glyph('sparkle'),
                    busy_gen ? gettext('Generating...') : gettext('Generate now')
                ], { disabled: !editable || busy_gen })
            ]),
            $.make('div', { className: 'NB-preference-group-rows' }, _.compact([
                this.make_row('NB-team-briefing-settings-row', gettext('Briefing schedule'),
                    gettext('One shared AI summary across your team folders each day, billed to the team\'s AI credits.'),
                    _.compact([
                        $.make('div', { className: 'NB-team-delivery-toggle-line' }, [
                            $.make('button', {
                                type: 'button',
                                role: 'switch',
                                'aria-checked': draft.enabled ? 'true' : 'false',
                                'aria-label': gettext('Enable daily AI team briefing'),
                                className: 'NB-team-notify-switch NB-team-briefing-enabled' + (draft.enabled ? ' NB-active' : ''),
                                disabled: disabled
                            }, [$.make('span', { className: 'NB-team-notify-switch-knob' })]),
                            $.make('span', { className: 'NB-team-delivery-toggle-label' },
                                draft.enabled ? lib.briefing_schedule_summary(draft) : gettext('Off'))
                        ]),
                        $.make('div', { className: 'NB-team-digest-schedule-row NB-team-briefing-controls' }, [
                            $.make('select', { className: 'NB-team-briefing-hour', disabled: disabled, 'aria-label': gettext('Briefing hour') },
                                _.map(hours, function (h) {
                                    return $.make('option', { value: String(h.value), selected: Number(draft.hour) === h.value }, h.label);
                                })),
                            $.make('select', { className: 'NB-team-briefing-tz', disabled: disabled, 'aria-label': gettext('Briefing timezone') },
                                _.map(tz_list, function (tz) {
                                    return $.make('option', { value: tz, selected: tz === draft.timezone }, tz);
                                }))
                        ]),
                        folders.length > 0 && $.make('div', { className: 'NB-team-briefing-folders' }, [
                            $.make('div', { className: 'NB-team-field-label' },
                                (draft.folder_ids && draft.folder_ids.length)
                                    ? gettext('Included folders')
                                    : gettext('Included folders (none selected = all team folders)')),
                            $.make('div', { className: 'NB-pref-chips' }, _.map(folders, function (f) {
                                var on = _.contains(draft.folder_ids || [], f.id);
                                var id = 'NB-team-briefing-folder-' + f.id;
                                return $.make('div', { className: 'NB-pref-chip' }, [
                                    $.make('input', {
                                        type: 'checkbox',
                                        id: id,
                                        className: 'NB-team-briefing-folder',
                                        'data-folder-id': f.id,
                                        checked: on,
                                        disabled: disabled
                                    }),
                                    $.make('label', { 'for': id }, [this.make_glyph('folder'), this.make_text('', f.title)])
                                ]);
                            }, this))
                        ]),
                        $.make('label', { className: 'NB-team-digest-check NB-team-briefing-email-line' }, [
                            $.make('input', {
                                type: 'checkbox',
                                className: 'NB-team-briefing-email',
                                checked: !!draft.email_teammates,
                                disabled: disabled
                            }),
                            $.make('span', gettext('Email the daily briefing to active teammates'))
                        ]),
                        this.make_error('briefing'),
                        $.make('div', { className: 'NB-team-buttons NB-team-digest-save-row' }, [
                            this.make_button('NB-team-briefing-save', busy_save ? gettext('Saving...') : gettext('Save settings'), { color: 'green', disabled: disabled })
                        ])
                    ])),
                $.make('div', { className: 'NB-team-briefing-reader' }, _.compact([
                    briefings.length > 1 && $.make('div', { className: 'NB-team-briefing-dates', role: 'tablist', 'aria-label': gettext('Recent briefings') },
                        _.map(briefings, function (b) {
                            var active = selected && b.id === selected.id;
                            return $.make('button', {
                                type: 'button',
                                className: 'NB-team-briefing-date-pill' + (active ? ' NB-active' : ''),
                                'data-briefing-id': b.id,
                                'aria-selected': active ? 'true' : 'false'
                            }, b.date || '');
                        })),
                    selected ? $.make('div', { className: 'NB-team-briefing-card' }, _.compact([
                        $.make('div', { className: 'NB-team-briefing-card-head' }, [
                            this.make_text('NB-team-briefing-title', selected.title || gettext('Daily Team Briefing')),
                            $.make('span', { className: 'NB-team-digest-badge NB-team-digest-badge-layout' },
                                interpolate(ngettext('%(count)s story', '%(count)s stories', selected.story_count || 0), { count: selected.story_count || 0 }, true))
                        ]),
                        selected.model === 'fallback-paused' && $.make('div', { className: 'NB-team-briefing-paused NB-team-notify-quiet' },
                            gettext('AI credits are currently paused — showing a headline roundup.')),
                        $briefing_body
                    ])) : $.make('div', { className: 'NB-team-channels-empty NB-team-notify-quiet' },
                        gettext('No daily team briefings yet. Enable the schedule or click Generate now to summarize the past 24 hours.'))
                ]))
            ]))
        ]);
    },

    save_briefing_settings: function () {
        var lib = NEWSBLUR.team_digests;
        if (!lib || !this.team || this.busy.briefing_settings) return;
        var draft = _.clone(this.briefing_draft_for());
        var check = lib.validate_briefing_settings(draft);
        if (!check.valid) {
            this.errors.briefing = check.error;
            this.render();
            return;
        }
        var payload = {
            enabled: draft.enabled ? 1 : 0,
            folder_ids: draft.folder_ids || [],
            hour: check.hour,
            timezone: check.timezone,
            email_teammates: draft.email_teammates ? 1 : 0
        };
        this.busy.briefing_settings = true;
        delete this.errors.briefing;
        this.set_status('saving', gettext('Saving...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy.briefing_settings;
            this.errors.briefing = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_briefing_settings(this.team.id, payload, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy.briefing_settings;
            this.team_digests.briefing_settings = res.settings;
            this.digest_view.briefing_draft = null;
            this.activity.stale = true;
            this.set_status('saved', gettext('Saved'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    generate_briefing_now: function () {
        if (!this.team || this.busy.briefing_generate) return;
        this.busy.briefing_generate = true;
        delete this.errors.briefing;
        this.set_status('saving', gettext('Generating briefing...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy.briefing_generate;
            this.errors.briefing = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.generate_team_briefing(this.team.id, {}, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy.briefing_generate;
            if (_.isArray(res.briefings)) this.team_digests.briefings = res.briefings;
            else if (res.briefing) this.team_digests.briefings = [res.briefing];
            if (res.briefing && res.briefing.id) {
                this.digest_view = this.digest_view || {};
                this.digest_view.selected_briefing_id = res.briefing.id;
            }
            this.set_status('saved', gettext('Briefing ready'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    // -----------------------------------------
    // 4. Weekly report & PDF/Excel/CSV exports
    // -----------------------------------------

    make_weekly_report_group: function () {
        var lib = NEWSBLUR.team_digests;
        var days = (this.team_digests && this.team_digests.report_days) || 7;
        var report = this.team_digests && this.team_digests.report;
        var summary = (report && report.summary) || {};
        var folders = (report && report.folders) || [];
        var team_id = this.team.id;
        var pdf_url = lib.weekly_report_export_url(team_id, 'pdf', days);
        var xlsx_url = lib.weekly_report_export_url(team_id, 'xlsx', days);
        var csv_url = lib.weekly_report_export_url(team_id, 'csv', days);
        var kpis = [
            { label: gettext('Folders'), value: String(summary.folders || 0) },
            { label: gettext('Feeds'), value: String(summary.feeds || 0) },
            { label: gettext('Stories received'), value: String(summary.stories_received || 0) },
            { label: gettext('Stories read'), value: (summary.stories_read || 0) + ' (' + lib.format_rate(summary.read_pct) + ')' },
            { label: gettext('Broken feeds'), value: String(summary.broken_feed_alerts || 0) },
            {
                label: gettext('Digests'),
                value: interpolate(gettext('%(sent)s sent · %(opens)s opens · %(clicks)s clicks'), {
                    sent: summary.digests_sent || 0,
                    opens: summary.digest_opens || 0,
                    clicks: summary.digest_clicks || 0
                }, true)
            }
        ];
        return $.make('div', { className: 'NB-preference-group NB-team-digests-report' }, [
            $.make('div', { className: 'NB-team-notify-group-heading' }, [
                $.make('div', { className: 'NB-preference-group-title' }, gettext('Weekly report')),
                $.make('div', { className: 'NB-team-segmented NB-team-report-days-group', role: 'group', 'aria-label': gettext('Report period') },
                    _.map(lib.REPORT_DAYS, function (d) {
                        var active = Number(days) === d;
                        return $.make('button', {
                            type: 'button',
                            className: 'NB-team-report-days-btn' + (active ? ' NB-active' : ''),
                            'data-days': String(d),
                            'aria-pressed': active ? 'true' : 'false'
                        }, interpolate(gettext('%(days)s days'), { days: d }, true));
                    }))
            ]),
            $.make('div', { className: 'NB-preference-group-rows NB-team-report-body' }, _.compact([
                $.make('div', { className: 'NB-team-report-bar' }, _.compact([
                    report && $.make('div', { className: 'NB-team-report-period NB-team-notify-quiet' },
                        interpolate(gettext('%(start)s – %(end)s'), { start: report.period_start || '', end: report.period_end || '' }, true)),
                    $.make('div', { className: 'NB-team-report-downloads' }, [
                        $.make('a', {
                            className: 'NB-modal-submit-button NB-modal-submit-grey NB-team-report-download NB-team-report-download-pdf',
                            href: pdf_url,
                            download: ''
                        }, [this.make_glyph('file-pdf'), gettext('Download PDF')]),
                        $.make('a', {
                            className: 'NB-modal-submit-button NB-modal-submit-grey NB-team-report-download NB-team-report-download-xlsx',
                            href: xlsx_url,
                            download: ''
                        }, [this.make_glyph('file-xls'), gettext('Download Excel (.xlsx)')]),
                        $.make('a', {
                            className: 'NB-modal-submit-button NB-modal-submit-grey NB-team-report-download NB-team-report-download-csv',
                            href: csv_url,
                            download: ''
                        }, [this.make_glyph('file-csv'), gettext('Download CSV')])
                    ])
                ])),
                !report && this.team_digests && this.team_digests.loading && $.make('div', { className: 'NB-team-notify-group-loading' }, [
                    $.make('div', { className: 'NB-modal-loading NB-active' })
                ]),
                report && $.make('div', { className: 'NB-team-report-kpis' }, _.map(kpis, function (kpi) {
                    return $.make('div', { className: 'NB-team-report-kpi' }, [
                        $.make('div', { className: 'NB-team-report-kpi-label' }, kpi.label),
                        $.make('div', { className: 'NB-team-report-kpi-value NB-num' }, kpi.value)
                    ]);
                })),
                report && folders.length > 0 && $.make('div', { className: 'NB-team-report-table-wrap' }, [
                    $.make('table', { className: 'NB-team-digest-table NB-team-report-folders-table' }, [
                        $.make('thead', [$.make('tr', [
                            $.make('th', gettext('Folder')),
                            $.make('th', gettext('Feeds')),
                            $.make('th', gettext('Received')),
                            $.make('th', gettext('Read')),
                            $.make('th', gettext('Read %'))
                        ])]),
                        $.make('tbody', _.map(folders, function (f) {
                            return $.make('tr', [
                                $.make('td', f.title || ''),
                                $.make('td', { className: 'NB-num' }, String(f.feed_count || 0)),
                                $.make('td', { className: 'NB-num' }, String(f.stories_received || 0)),
                                $.make('td', { className: 'NB-num' }, String(f.stories_read || 0)),
                                $.make('td', { className: 'NB-num' }, lib.format_rate(f.read_pct))
                            ]);
                        }))
                    ])
                ]),
                this.make_error('report')
            ]))
        ]);
    },

    select_weekly_report_days: function (days) {
        var lib = NEWSBLUR.team_digests;
        if (!lib || !this.team) return;
        var clean = lib.validate_report_days(days);
        this.team_digests = this.team_digests || {};
        this.team_digests.report_days = clean;
        delete this.errors.report;
        this.render();
        this.model.load_team_weekly_report(this.team.id, clean, _.bind(function (res) {
            if (res && res.code == 1 && res.report) {
                this.team_digests.report = res.report;
            } else {
                this.errors.report = this.failure_message(res);
            }
            if (!this.closed) this.render();
        }, this), _.bind(function (res) {
            this.errors.report = this.failure_message(res);
            if (!this.closed) this.render();
        }, this));
    },

    // -----------------------------------------
    // 5. Per-folder publishing (Public page, RSS/JSON, Intranet widget)
    // -----------------------------------------

    selected_publish_record: function () {
        var publishes = (this.team_digests && this.team_digests.publishes) || [];
        if (!publishes.length) return null;
        var wanted = this.digest_view && this.digest_view.publish_folder_id;
        if (wanted) {
            var match = _.find(publishes, function (p) { return p.folder_id === Number(wanted); });
            if (match) return match;
        }
        return publishes[0];
    },

    publish_draft_for: function (pub) {
        this.digest_view = this.digest_view || {};
        if (this.digest_view.publish_draft && this.digest_view.publish_draft.folder_id === pub.folder_id) {
            return this.digest_view.publish_draft;
        }
        return {
            folder_id: pub.folder_id,
            public_page_enabled: !!pub.public_page_enabled,
            public_page_title: pub.public_page_title || '',
            public_page_description: pub.public_page_description || '',
            feed_enabled: !!pub.feed_enabled,
            widget_enabled: !!pub.widget_enabled,
            widget_theme: pub.widget_theme || 'auto',
            widget_max_stories: pub.widget_max_stories || 10,
            widget_show_summaries: pub.widget_show_summaries !== false
        };
    },

    make_copy_field: function (label, value, extra_actions) {
        return $.make('div', { className: 'NB-team-copy-field' }, [
            $.make('div', { className: 'NB-team-copy-field-label' }, label),
            $.make('div', { className: 'NB-team-copy-field-row' }, _.compact([
                $.make('input', {
                    type: 'text',
                    readonly: true,
                    className: 'NB-team-input NB-team-copy-input',
                    value: value,
                    'aria-label': label
                }),
                this.make_button('NB-team-digest-copy', [this.make_glyph('copy'), gettext('Copy')])
                    .attr('data-copy-value', value)
            ].concat(extra_actions || [])))
        ]);
    },

    make_folder_publish_group: function (can_edit) {
        var lib = NEWSBLUR.team_digests;
        var publishes = (this.team_digests && this.team_digests.publishes) || [];
        var pub = this.selected_publish_record();
        var busy = !!this.busy.publish;
        var disabled = !can_edit || busy;
        var rows = [
            $.make('div', { className: 'NB-team-publish-privacy' }, [
                this.make_glyph('lock'),
                $.make('span', lib.privacy_notice())
            ])
        ];
        if (!pub) {
            rows.push($.make('div', { className: 'NB-team-channels-empty NB-team-notify-quiet' },
                (this.team_digests && this.team_digests.loading)
                    ? gettext('Loading team folders...')
                    : gettext('Add a team folder first to publish a public page, RSS/JSON feed, or intranet widget.')));
        } else {
            var draft = this.publish_draft_for(pub);
            var snippets = lib.format_publish_snippets(pub);
            var themes = lib.widget_theme_choices();
            var rotate_confirm = _.bind(function (surface, heading) {
                if (this.confirming !== 'publish_rotate:' + pub.folder_id + ':' + surface) return null;
                return this.make_confirm([
                    $.make('div', heading),
                    this.make_text('NB-team-confirm-detail', gettext('The previous link will stop working immediately. Other publishing surfaces for this folder are unaffected.'))
                ], 'NB-team-publish-rotate-yes', gettext('Rotate link'), 'publish', {
                    'data-folder-id': pub.folder_id,
                    'data-surface': surface
                });
            }, this);
            rows.push($.make('div', { className: 'NB-team-publish-folder-bar' }, [
                $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-publish-folder' }, gettext('Team folder')),
                $.make('select', { id: 'NB-team-publish-folder', className: 'NB-team-publish-folder-select' },
                    _.map(publishes, function (p) {
                        var count = lib.publish_surface_count(p);
                        var label = count > 0
                            ? interpolate(gettext('%(folder)s (%(count)s active)'), { folder: p.folder_title, count: count }, true)
                            : p.folder_title;
                        return $.make('option', { value: String(p.folder_id), selected: p.folder_id === pub.folder_id }, label);
                    }))
            ]));
            // Surface 1: Public read-only page
            rows.push($.make('div', { className: 'NB-team-publish-surface NB-team-publish-surface-page' }, _.compact([
                $.make('div', { className: 'NB-team-publish-surface-head' }, [
                    $.make('div', { className: 'NB-team-publish-surface-title' }, [
                        this.make_glyph('globe'),
                        $.make('b', gettext('Public read-only page')),
                        $.make('span', { className: 'NB-team-notify-quiet' }, gettext('Standalone webpage at a private unguessable URL.'))
                    ]),
                    $.make('button', {
                        type: 'button',
                        role: 'switch',
                        'aria-checked': pub.public_page_enabled ? 'true' : 'false',
                        'aria-label': gettext('Enable public read-only page'),
                        className: 'NB-team-notify-switch NB-team-publish-toggle' + (pub.public_page_enabled ? ' NB-active' : ''),
                        'data-folder-id': pub.folder_id,
                        'data-surface': 'public_page',
                        disabled: disabled
                    }, [$.make('span', { className: 'NB-team-notify-switch-knob' })])
                ]),
                pub.public_page_enabled && $.make('div', { className: 'NB-team-publish-surface-body' }, _.compact([
                    $.make('div', { className: 'NB-team-kw-grid' }, [
                        $.make('div', { className: 'NB-team-kw-field' }, [
                            $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-publish-title' }, gettext('Page title')),
                            $.make('input', {
                                type: 'text',
                                id: 'NB-team-publish-title',
                                className: 'NB-team-input NB-team-publish-title',
                                maxlength: 120,
                                value: draft.public_page_title || '',
                                placeholder: pub.folder_title || '',
                                disabled: disabled
                            })
                        ]),
                        $.make('div', { className: 'NB-team-kw-field' }, [
                            $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-publish-desc' }, gettext('Description')),
                            $.make('input', {
                                type: 'text',
                                id: 'NB-team-publish-desc',
                                className: 'NB-team-input NB-team-publish-desc',
                                maxlength: 500,
                                value: draft.public_page_description || '',
                                placeholder: gettext('Optional intro shown on the public page'),
                                disabled: disabled
                            })
                        ])
                    ]),
                    snippets.public_page_url && this.make_copy_field(gettext('Public page URL'), snippets.public_page_url, [
                        $.make('a', {
                            className: 'NB-team-link-button NB-team-publish-open-link',
                            href: snippets.public_page_url,
                            target: '_blank',
                            rel: 'noopener noreferrer'
                        }, gettext('Open')),
                        can_edit && this.make_link_button('NB-team-publish-rotate', gettext('Rotate link'))
                            .attr('data-folder-id', pub.folder_id).attr('data-surface', 'public_page')
                    ]),
                    rotate_confirm('public_page', gettext('Rotate the public page link?'))
                ]))
            ])));
            // Surface 2: RSS 2.0 & JSON Feed 1.1
            rows.push($.make('div', { className: 'NB-team-publish-surface NB-team-publish-surface-feed' }, _.compact([
                $.make('div', { className: 'NB-team-publish-surface-head' }, [
                    $.make('div', { className: 'NB-team-publish-surface-title' }, [
                        this.make_glyph('rss'),
                        $.make('b', gettext('RSS 2.0 & JSON Feed 1.1')),
                        $.make('span', { className: 'NB-team-notify-quiet' }, gettext('Subscribe from any feed reader, Slack, or automation tool.'))
                    ]),
                    $.make('button', {
                        type: 'button',
                        role: 'switch',
                        'aria-checked': pub.feed_enabled ? 'true' : 'false',
                        'aria-label': gettext('Enable RSS and JSON output feeds'),
                        className: 'NB-team-notify-switch NB-team-publish-toggle' + (pub.feed_enabled ? ' NB-active' : ''),
                        'data-folder-id': pub.folder_id,
                        'data-surface': 'feed',
                        disabled: disabled
                    }, [$.make('span', { className: 'NB-team-notify-switch-knob' })])
                ]),
                pub.feed_enabled && $.make('div', { className: 'NB-team-publish-surface-body' }, _.compact([
                    snippets.rss_url && this.make_copy_field(gettext('RSS 2.0 URL'), snippets.rss_url),
                    snippets.json_url && this.make_copy_field(gettext('JSON Feed 1.1 URL'), snippets.json_url, [
                        can_edit && this.make_link_button('NB-team-publish-rotate', gettext('Rotate link'))
                            .attr('data-folder-id', pub.folder_id).attr('data-surface', 'feed')
                    ]),
                    rotate_confirm('feed', gettext('Rotate the RSS & JSON feed links?'))
                ]))
            ])));
            // Surface 3: Embeddable intranet widget
            rows.push($.make('div', { className: 'NB-team-publish-surface NB-team-publish-surface-widget' }, _.compact([
                $.make('div', { className: 'NB-team-publish-surface-head' }, [
                    $.make('div', { className: 'NB-team-publish-surface-title' }, [
                        this.make_glyph('code'),
                        $.make('b', gettext('Embeddable intranet widget')),
                        $.make('span', { className: 'NB-team-notify-quiet' }, gettext('Drop a live news list into Notion, Confluence, SharePoint, or your intranet.'))
                    ]),
                    $.make('button', {
                        type: 'button',
                        role: 'switch',
                        'aria-checked': pub.widget_enabled ? 'true' : 'false',
                        'aria-label': gettext('Enable embeddable intranet widget'),
                        className: 'NB-team-notify-switch NB-team-publish-toggle' + (pub.widget_enabled ? ' NB-active' : ''),
                        'data-folder-id': pub.folder_id,
                        'data-surface': 'widget',
                        disabled: disabled
                    }, [$.make('span', { className: 'NB-team-notify-switch-knob' })])
                ]),
                pub.widget_enabled && $.make('div', { className: 'NB-team-publish-surface-body' }, _.compact([
                    $.make('div', { className: 'NB-team-publish-widget-options' }, [
                        $.make('label', { className: 'NB-team-kw-num' }, [
                            $.make('span', gettext('Theme')),
                            $.make('select', { className: 'NB-team-publish-widget-theme', disabled: disabled },
                                _.map(themes, function (t) {
                                    return $.make('option', { value: t.value, selected: (draft.widget_theme || 'auto') === t.value }, t.label);
                                }))
                        ]),
                        $.make('label', { className: 'NB-team-kw-num' }, [
                            $.make('span', gettext('Max stories')),
                            $.make('input', {
                                type: 'number',
                                min: 1,
                                max: 50,
                                className: 'NB-team-input NB-team-publish-widget-max',
                                value: draft.widget_max_stories || 10,
                                disabled: disabled
                            })
                        ]),
                        $.make('label', { className: 'NB-team-digest-check NB-team-publish-summaries-check' }, [
                            $.make('input', {
                                type: 'checkbox',
                                className: 'NB-team-publish-widget-summaries',
                                checked: draft.widget_show_summaries !== false,
                                disabled: disabled
                            }),
                            $.make('span', gettext('Show story summaries'))
                        ])
                    ]),
                    snippets.iframe_snippet && this.make_copy_field(gettext('Iframe embed snippet'), snippets.iframe_snippet),
                    snippets.script_snippet && this.make_copy_field(gettext('Script embed snippet'), snippets.script_snippet, [
                        can_edit && this.make_link_button('NB-team-publish-rotate', gettext('Rotate link'))
                            .attr('data-folder-id', pub.folder_id).attr('data-surface', 'widget')
                    ]),
                    rotate_confirm('widget', gettext('Rotate the intranet widget link?'))
                ]))
            ])));
            if (pub.public_page_enabled || pub.widget_enabled) {
                rows.push($.make('div', { className: 'NB-team-publish-save-bar' }, _.compact([
                    this.make_error('publish'),
                    this.make_button('NB-team-publish-save', busy ? gettext('Saving...') : gettext('Save publishing options'), { color: 'green', disabled: disabled })
                        .attr('data-folder-id', pub.folder_id)
                ])));
            } else if (this.errors.publish) {
                rows.push(this.make_error('publish'));
            }
        }
        return $.make('div', { className: 'NB-preference-group NB-team-digests-publish' }, [
            $.make('div', { className: 'NB-preference-group-title' }, gettext('Folder publishing')),
            $.make('div', { className: 'NB-preference-group-rows NB-team-publish-body' }, rows)
        ]);
    },

    apply_publish_response: function (res) {
        if (!res) return;
        if (_.isArray(res.publishes)) {
            this.team_digests.publishes = res.publishes;
        } else if (res.publish) {
            var list = (this.team_digests.publishes || []).slice();
            var idx = -1;
            for (var i = 0; i < list.length; i++) {
                if (list[i].folder_id === res.publish.folder_id) {
                    idx = i;
                    break;
                }
            }
            if (idx >= 0) list[idx] = res.publish;
            else list.push(res.publish);
            this.team_digests.publishes = list;
        }
        this.digest_view = this.digest_view || {};
        this.digest_view.publish_draft = null;
    },

    // reader_team.js: flipping one publishing surface sends ONLY that surface's boolean flag so the other two
    // surfaces stay strictly independent.
    toggle_publish_surface: function (folder_id, surface) {
        if (!this.team || this.busy.publish) return;
        var pub = _.find((this.team_digests && this.team_digests.publishes) || [], function (p) { return p.folder_id === folder_id; });
        if (!pub) return;
        var field = surface === 'public_page' ? 'public_page_enabled' : (surface === 'feed' ? 'feed_enabled' : 'widget_enabled');
        var payload = {};
        payload[field] = pub[field] ? 0 : 1;
        this.busy.publish = true;
        delete this.errors.publish;
        this.set_status('saving', gettext('Saving...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy.publish;
            this.errors.publish = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_folder_publish(this.team.id, folder_id, payload, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy.publish;
            this.apply_publish_response(res);
            this.activity.stale = true;
            this.set_status('saved', gettext('Saved'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    save_folder_publish_options: function (folder_id) {
        var lib = NEWSBLUR.team_digests;
        if (!lib || !this.team || this.busy.publish) return;
        var pub = _.find((this.team_digests && this.team_digests.publishes) || [], function (p) { return p.folder_id === folder_id; });
        if (!pub) return;
        var draft = _.clone(this.publish_draft_for(pub));
        var check = lib.validate_folder_publish(draft);
        if (!check.valid) {
            this.errors.publish = check.error;
            this.render();
            return;
        }
        var norm = check.normalized;
        var payload = {
            public_page_title: norm.public_page_title,
            public_page_description: norm.public_page_description,
            widget_theme: norm.widget_theme,
            widget_max_stories: norm.widget_max_stories,
            widget_show_summaries: norm.widget_show_summaries ? 1 : 0
        };
        this.busy.publish = true;
        delete this.errors.publish;
        this.set_status('saving', gettext('Saving...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy.publish;
            this.errors.publish = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.save_team_folder_publish(this.team.id, folder_id, payload, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy.publish;
            this.apply_publish_response(res);
            this.activity.stale = true;
            this.set_status('saved', gettext('Saved'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    rotate_folder_publish: function (folder_id, surface) {
        if (!this.team || this.busy.publish) return;
        this.busy.publish = true;
        delete this.errors.publish;
        this.set_status('saving', gettext('Rotating link...'));
        this.render();
        var done_fail = _.bind(function (res) {
            delete this.busy.publish;
            this.errors.publish = this.failure_message(res);
            this.set_status('error');
            if (!this.closed) this.render();
        }, this);
        this.model.rotate_team_folder_publish(this.team.id, folder_id, surface, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            delete this.busy.publish;
            this.confirming = null;
            this.apply_publish_response(res);
            this.set_status('saved', gettext('Link rotated'));
            if (!this.closed) this.render();
        }, this), done_fail);
    },

    copy_digest_text: function ($button) {
        var value = $button.attr('data-copy-value');
        if (!value) return;
        var $input = $button.closest('.NB-team-copy-field-row').find('.NB-team-copy-input');
        var copied = _.bind(function () { this.set_status('saved', gettext('Copied')); }, this);
        var select_and_copy = _.bind(function () {
            var worked = false;
            try {
                if ($input.length) $input.focus().select();
                worked = document.execCommand('copy');
            } catch (e) {
                worked = false;
            }
            if (worked) {
                copied();
            } else {
                this.set_status('error', gettext('Select the text and copy it'));
            }
        }, this);
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(value).then(copied, select_and_copy);
        } else {
            select_and_copy();
        }
    },

    // reader_team.js: event bindings for Step 20 Digests & reports controls (branding, email digests,
    // daily AI briefing, weekly reports, and per-folder publishing).
    bind_digest_events: function (on) {
        var self = this;
        var digest_id = function ($el) { return parseInt($el.attr('data-digest-id'), 10); };
        var folder_id = function ($el) { return parseInt($el.attr('data-folder-id'), 10); };

        // Branding & White Label
        on('.NB-team-brand-logo-upload', function () {
            $('.NB-team-brand-logo-file', this.$modal).click();
        });
        this.$modal.on('change', '.NB-team-brand-logo-file', function () {
            var file = this.files && this.files[0];
            $(this).val('');
            if (file) self.select_branding_logo_file(file);
        });
        on('.NB-team-brand-logo-clear', function () { this.clear_branding_logo(); });
        on('.NB-team-brand-save', function () { this.save_branding(); });
        this.$modal.on('input change', '.NB-team-brand-logo-url, .NB-team-brand-accent-hex, .NB-team-brand-accent-picker, .NB-team-brand-sender', function () {
            self.digest_view = self.digest_view || {};
            var draft = _.clone(self.branding_draft_for());
            var $el = $(this);
            if ($el.hasClass('NB-team-brand-logo-url')) {
                draft.logo_url = $el.val();
                draft.clear_logo = false;
            } else if ($el.hasClass('NB-team-brand-accent-picker')) {
                draft.accent_color = String($el.val() || '').toUpperCase();
                $('.NB-team-brand-accent-hex', self.$modal).val(draft.accent_color);
                $('.NB-team-brand-accent-swatch', self.$modal).css('background-color', draft.accent_color);
            } else if ($el.hasClass('NB-team-brand-accent-hex')) {
                draft.accent_color = $el.val();
                if (NEWSBLUR.team_digests && NEWSBLUR.team_digests.is_valid_hex_color(draft.accent_color)) {
                    var up = draft.accent_color.toUpperCase();
                    $('.NB-team-brand-accent-picker', self.$modal).val(up);
                    $('.NB-team-brand-accent-swatch', self.$modal).css('background-color', up);
                }
            } else if ($el.hasClass('NB-team-brand-sender')) {
                draft.sender_name = $el.val();
            }
            self.digest_view.branding_draft = draft;
        });
        this.$modal.on('change', '.NB-team-brand-white-label', function () {
            self.digest_view = self.digest_view || {};
            var draft = _.clone(self.branding_draft_for());
            draft.white_label = !!this.checked;
            self.digest_view.branding_draft = draft;
        });

        // Scheduled email digests
        on('.NB-team-digest-add', function () { this.open_digest_editor(null); });
        on('.NB-team-digest-edit', function ($btn) {
            var id = digest_id($btn);
            var item = _.find((this.team_digests && this.team_digests.digests) || [], function (d) { return d.id === id; });
            if (item) this.open_digest_editor(item);
        });
        on('.NB-team-digest-save', function () { this.save_digest(); });
        on('.NB-team-digest-cancel', function () { this.close_digest_editor(); });
        on('.NB-team-digest-preview', function () { this.preview_digest(null); });
        on('.NB-team-digest-row-preview', function ($btn) { this.preview_digest(digest_id($btn)); });
        on('.NB-team-digest-preview-close', function () { this.close_digest_preview(); });
        on('.NB-team-digest-send', function ($btn) { this.send_digest_now(digest_id($btn)); });
        on('.NB-team-digest-stats', function ($btn) { this.toggle_digest_stats(digest_id($btn)); });
        on('.NB-team-digest-stats-close', function () { this.close_digest_stats(); });
        on('.NB-team-digest-delete', function ($btn) {
            this.confirming = 'digest_delete:' + digest_id($btn);
            this.render();
        });
        on('.NB-team-digest-delete-yes', function ($btn) { this.delete_digest(digest_id($btn)); });
        on('.NB-team-digest-layout-card', function ($card) {
            var ed = this.digest_view && this.digest_view.digest_editor;
            if (!ed) return;
            ed.layout = $card.attr('data-layout');
            if (ed.layout === 'executive') ed.include_ai_summary = true;
            this.render();
        });
        this.$modal.on('input change', '.NB-team-digest-name-input, .NB-team-digest-folder-select, .NB-team-digest-cadence, .NB-team-digest-day, .NB-team-digest-hour, .NB-team-digest-tz, .NB-team-digest-max-stories, .NB-team-digest-intro, .NB-team-digest-recipients', function () {
            var ed = self.digest_view && self.digest_view.digest_editor;
            if (!ed) return;
            var $el = $(this);
            if ($el.hasClass('NB-team-digest-name-input')) ed.name = $el.val();
            else if ($el.hasClass('NB-team-digest-folder-select')) ed.folder_id = $el.val();
            else if ($el.hasClass('NB-team-digest-cadence')) {
                ed.cadence = $el.val();
                self.render();
            } else if ($el.hasClass('NB-team-digest-day')) ed.send_day = parseInt($el.val(), 10);
            else if ($el.hasClass('NB-team-digest-hour')) ed.send_hour = parseInt($el.val(), 10);
            else if ($el.hasClass('NB-team-digest-tz')) ed.timezone = $el.val();
            else if ($el.hasClass('NB-team-digest-max-stories')) ed.max_stories = $el.val();
            else if ($el.hasClass('NB-team-digest-intro')) ed.intro_note = $el.val();
            else if ($el.hasClass('NB-team-digest-recipients')) {
                ed.recipients_text = $el.val();
                if (NEWSBLUR.team_digests) {
                    var parsed = NEWSBLUR.team_digests.parse_recipients(ed.recipients_text);
                    var text = parsed.valid
                        ? interpolate(ngettext('%(count)s recipient', '%(count)s recipients', parsed.count), { count: parsed.count }, true)
                        : parsed.error;
                    $('.NB-team-digest-recipients-badge', self.$modal).text(text).toggleClass('NB-invalid', !parsed.valid);
                }
            }
        });
        this.$modal.on('change', '.NB-team-digest-ai-summary, .NB-team-digest-track, .NB-team-digest-enabled', function () {
            var ed = self.digest_view && self.digest_view.digest_editor;
            if (!ed) return;
            var $el = $(this);
            if ($el.hasClass('NB-team-digest-ai-summary')) ed.include_ai_summary = !!this.checked;
            else if ($el.hasClass('NB-team-digest-track')) ed.track_opens_clicks = !!this.checked;
            else if ($el.hasClass('NB-team-digest-enabled')) ed.enabled = !!this.checked;
        });

        // Daily AI team briefing
        on('.NB-team-briefing-enabled', function () {
            this.digest_view = this.digest_view || {};
            var draft = _.clone(this.briefing_draft_for());
            draft.enabled = !draft.enabled;
            this.digest_view.briefing_draft = draft;
            this.render();
        });
        this.$modal.on('change', '.NB-team-briefing-hour, .NB-team-briefing-tz', function () {
            self.digest_view = self.digest_view || {};
            var draft = _.clone(self.briefing_draft_for());
            if ($(this).hasClass('NB-team-briefing-hour')) draft.hour = parseInt($(this).val(), 10);
            if ($(this).hasClass('NB-team-briefing-tz')) draft.timezone = $(this).val();
            self.digest_view.briefing_draft = draft;
        });
        this.$modal.on('change', '.NB-team-briefing-folder', function () {
            self.digest_view = self.digest_view || {};
            var draft = _.clone(self.briefing_draft_for());
            var fid = folder_id($(this));
            draft.folder_ids = this.checked ? _.union(draft.folder_ids || [], [fid]) : _.without(draft.folder_ids || [], fid);
            self.digest_view.briefing_draft = draft;
        });
        this.$modal.on('change', '.NB-team-briefing-email', function () {
            self.digest_view = self.digest_view || {};
            var draft = _.clone(self.briefing_draft_for());
            draft.email_teammates = !!this.checked;
            self.digest_view.briefing_draft = draft;
        });
        on('.NB-team-briefing-save', function () { this.save_briefing_settings(); });
        on('.NB-team-briefing-generate', function () { this.generate_briefing_now(); });
        on('.NB-team-briefing-date-pill', function ($btn) {
            this.digest_view = this.digest_view || {};
            this.digest_view.selected_briefing_id = parseInt($btn.attr('data-briefing-id'), 10);
            this.render();
        });

        // Weekly report
        on('.NB-team-report-days-btn', function ($btn) {
            this.select_weekly_report_days(parseInt($btn.attr('data-days'), 10));
        });

        // Folder publishing
        on('.NB-team-folder-open-publish', function ($btn) {
            this.open_folder_publishing(folder_id($btn));
        });
        this.$modal.on('change', '.NB-team-publish-folder-select', function () {
            self.digest_view = self.digest_view || {};
            self.digest_view.publish_folder_id = parseInt($(this).val(), 10);
            self.digest_view.publish_draft = null;
            self.confirming = null;
            delete self.errors.publish;
            self.render();
        });
        on('.NB-team-publish-toggle', function ($btn) {
            this.toggle_publish_surface(folder_id($btn), $btn.attr('data-surface'));
        });
        this.$modal.on('input change', '.NB-team-publish-title, .NB-team-publish-desc, .NB-team-publish-widget-theme, .NB-team-publish-widget-max', function () {
            var pub = self.selected_publish_record();
            if (!pub) return;
            self.digest_view = self.digest_view || {};
            var draft = _.clone(self.publish_draft_for(pub));
            var $el = $(this);
            if ($el.hasClass('NB-team-publish-title')) draft.public_page_title = $el.val();
            else if ($el.hasClass('NB-team-publish-desc')) draft.public_page_description = $el.val();
            else if ($el.hasClass('NB-team-publish-widget-theme')) draft.widget_theme = $el.val();
            else if ($el.hasClass('NB-team-publish-widget-max')) draft.widget_max_stories = $el.val();
            self.digest_view.publish_draft = draft;
        });
        this.$modal.on('change', '.NB-team-publish-widget-summaries', function () {
            var pub = self.selected_publish_record();
            if (!pub) return;
            self.digest_view = self.digest_view || {};
            var draft = _.clone(self.publish_draft_for(pub));
            draft.widget_show_summaries = !!this.checked;
            self.digest_view.publish_draft = draft;
        });
        on('.NB-team-publish-save', function ($btn) {
            this.save_folder_publish_options(folder_id($btn));
        });
        on('.NB-team-publish-rotate', function ($btn) {
            this.confirming = 'publish_rotate:' + folder_id($btn) + ':' + $btn.attr('data-surface');
            this.render();
        });
        on('.NB-team-publish-rotate-yes', function ($btn) {
            this.rotate_folder_publish(folder_id($btn), $btn.attr('data-surface'));
        });
        on('.NB-team-digest-copy', function ($btn) {
            this.copy_digest_text($btn);
        });
    },

    // =================
    // = Security tab  =
    // =================

    // reader_team.js: the team's single sign-on, for its owner and managers (apps/team/sso_views.py,
    // common/team_security.js): the domains its teammates' work emails use, the identity provider they sign in with,
    // a test sign in, who joins at their first sign in, whether teammates must sign in through the provider, how long
    // they stay signed in, and, for the owner alone, SCIM. The tab reads GET /team/sso each time it opens
    // (load_security) and draws from each change's answer, which is the whole read again. Before the first read it
    // keeps its groups' shape, each one loading.
    make_security_tab: function () {
        var security = this.security;
        var read = security.read;
        if (!read) {
            if (security.error) return [this.make_security_error(security.error)];
            return _.compact([
                this.make_sso_loading_group('NB-team-sso-domains', gettext('Domains')),
                this.make_sso_loading_group('NB-team-sso-provider', gettext('Identity provider')),
                this.make_sso_loading_group('NB-team-sso-test', gettext('Test sign in')),
                this.make_sso_loading_group('NB-team-sso-joining', gettext('Joining')),
                this.make_sso_loading_group('NB-team-sso-require', gettext('Require single sign-on')),
                this.make_sso_loading_group('NB-team-sso-sessions', gettext('Sessions')),
                this.make_sso_loading_group('NB-team-sso-scim', gettext('Provisioning (SCIM)'))
            ]);
        }
        var mode = NEWSBLUR.team_security.tab_mode(read, this.team.role);
        return _.compact([
            security.error && this.make_security_error(security.error),
            mode.card && this.make_sso_enterprise_card(mode),
            mode.kind == 'ended' && this.make_notice('warning', [
                $.make('div', { className: 'NB-team-notice-text' }).text(mode.notice)
            ]),
            mode.read_only_line && this.make_notice('quiet', [
                $.make('div', { className: 'NB-team-notice-text' }, gettext('Only the team\'s owner can change these settings.'))
            ]),
            this.make_sso_domains_group(read, mode),
            this.make_sso_provider_group(read, mode),
            this.make_sso_test_group(read, mode),
            this.make_sso_joining_group(read, mode),
            this.make_sso_require_group(read, mode),
            this.make_sso_sessions_group(read, mode),
            this.make_sso_scim_group(read, mode)
        ]);
    },

    make_security_error: function (message) {
        return this.make_notice('error', [
            $.make('div', { className: 'NB-team-notice-text' }).text(message),
            $.make('div', { className: 'NB-team-notice-buttons' }, [
                this.make_button('NB-team-sso-retry', gettext('Try again'))
            ])
        ]);
    },

    // reader_team.js: a group of the tab, with the line under its title that says what it is for. On a Premium Team
    // the groups are a preview: drawn as they would be, with nothing in them to press, focus or type in.
    make_sso_group: function (class_name, title, hint, rows, mode) {
        var $group = $.make('div', { className: 'NB-preference-group NB-team-sso-group ' + class_name }, [
            $.make('div', { className: 'NB-preference-group-title' }, title),
            $.make('div', { className: 'NB-preference-group-rows' }, _.compact([
                hint && $.make('div', { className: 'NB-team-sso-hint' }, hint)
            ].concat(rows)))
        ]);
        if (mode && mode.disabled) $group.addClass('NB-team-sso-preview').attr({ inert: '', 'aria-disabled': 'true' });
        return $group;
    },

    make_sso_loading_group: function (class_name, title) {
        return this.make_sso_group(class_name, title, null, [
            $.make('div', { className: 'NB-team-notify-group-loading' }, [$.make('div', { className: 'NB-modal-loading NB-active' })])
        ]);
    },

    // reader_team.js: on Premium Team, what single sign-on is and, for the owner, the way to the plan that has it
    // (open_upgrade, where Billing's "Change plan" goes too).
    make_sso_enterprise_card: function (mode) {
        return this.make_notice('accent', _.compact([
            $.make('div', { className: 'NB-team-notice-title' }, gettext('Single sign-on is part of Premium Team Enterprise')),
            $.make('div', { className: 'NB-team-notice-text' }, gettext('Sign in with Okta, Microsoft Entra ID, Google Workspace, OneLogin or any SAML or OpenID Connect provider, verify your domains, and add and remove teammates from your directory.')),
            mode.switch_plan && $.make('div', { className: 'NB-team-notice-buttons' }, [
                this.make_button('NB-team-open-upgrade', gettext('Switch to Premium Team Enterprise'), { color: 'green' })
            ])
        ]));
    },

    // reader_team.js: days in the tab, in the reader's zone and language: "Dec 3", with the year when it isn't this
    // year's, and full_day always with it, for a certificate's last day.
    security_formats: function () {
        var self = this;
        var language = (document.documentElement.lang || 'en') + '-u-nu-latn';
        var full_day = function (date) {
            return date.toLocaleDateString(language, { month: 'short', day: 'numeric', year: 'numeric' });
        };
        return {
            day: function (date) {
                return date.getFullYear() == new Date().getFullYear() ? self.format_short_day(date) : full_day(date);
            },
            full_day: full_day
        };
    },

    // reader_team.js: lines from common/team_security.js, each a sentence with its values laid in as text, or the
    // server's own sentence as it sent it. A line's tone colors it; with marks, a state mark leads it.
    make_sso_lines: function (lines, marks) {
        return $.make('div', { className: 'NB-team-sso-lines' }, _.map(lines, function (line) {
            var $line = $.make('div', { className: 'NB-team-sso-line' + (line.tone ? ' NB-team-sso-line-' + line.tone : '') });
            var $text = $.make('span', { className: 'NB-team-sso-line-text', dir: 'auto' });
            if (line.values) {
                $text.append(this.make_sentence(line.message, line.values, ['host', 'email']));
            } else {
                $text.text(line.message);
            }
            if (marks && line.tone) $line.append(this.make_notify_state(line.tone));
            return $line.append($text);
        }, this));
    },

    // reader_team.js: a value to paste somewhere else, with its own Copy. key says what Copy copies
    // (common/team_security.js copy_value), so the button copies the value as the server sent it. A row whose title
    // already names the value has no label. options.$value is an element carried from one drawing to the next in
    // place of the value (show_sso_token); options.disabled turns Copy off, in a preview.
    make_sso_copy_row: function (label, value, key, focus, options) {
        options = options || {};
        return $.make('div', { className: 'NB-team-sso-copy-row' }, _.compact([
            label && $.make('div', { className: 'NB-team-sso-copy-label' }, label),
            $.make('div', { className: 'NB-team-sso-copy-line' }, [
                options.$value || $.make('code', { className: 'NB-team-sso-copy-value', dir: 'ltr' }).text(value),
                $.make('button', { type: 'button', className: 'NB-team-sso-copy', 'data-copy': key, 'data-focus': focus, disabled: !!options.disabled }, [
                    this.make_glyph('copy'),
                    $.make('span', gettext('Copy'))
                ])
            ])
        ]));
    },

    // reader_team.js: a question asked in place, as make_confirm asks one, whose Cancel and Esc put the keyboard back
    // on the control that asked it (opener, its data-focus). busy_label is what its button says while the change is
    // out, "Removing..." unless given.
    make_sso_confirm: function (question, button_class, button_label, key, button_data, opener, busy_label) {
        var busy = !!this.busy[key];
        return $.make('div', { className: 'NB-team-confirm NB-team-sso-confirm', role: 'group' }, _.compact([
            $.make('div', { className: 'NB-team-confirm-question' }, question),
            $.make('div', { className: 'NB-team-buttons' }, [
                this.make_button(button_class, busy ? (busy_label || gettext('Removing...')) : button_label, { color: 'red', disabled: busy })
                    .attr(_.extend({ 'data-focus': opener + '-confirm' }, button_data || {})),
                this.make_button('NB-team-sso-cancel', gettext('Cancel'), { disabled: busy }).attr({ 'data-opener': opener })
            ]),
            this.make_error(key)
        ]));
    },

    // reader_team.js: a field of a provider form, holding what was typed through every redraw (data-draft), and the
    // saved value when a saved provider is changed (data-saved).
    make_sso_field: function (name, label, options) {
        options = options || {};
        var id = 'NB-team-' + name.replace(/_/g, '-');
        var attrs = {
            id: id, className: 'NB-team-input NB-team-sso-input', dir: 'ltr', autocomplete: 'off', spellcheck: 'false',
            'data-draft': name, 'data-focus': name, 'data-saved': options.saved || '', value: options.saved || ''
        };
        if (options.placeholder) attrs.placeholder = options.placeholder;
        var $field = options.textarea ?
            $.make('textarea', _.extend(attrs, { rows: options.rows || 5, className: attrs.className + ' NB-team-sso-textarea' })) :
            $.make('input', _.extend({ type: 'text' }, attrs));
        return $.make('div', { className: 'NB-team-sso-field' }, [
            $.make('label', { className: 'NB-team-field-label', 'for': id }, label),
            $field
        ]);
    },

    // reader_team.js: whether this reader may change the team's single sign-on, as the last read says. Every change
    // asks it first, so a preview or a read only tab never sends one.
    sso_changes: function () {
        var read = this.security.read;
        return !!(read && this.team && NEWSBLUR.team_security.tab_mode(read, this.team.role).changes);
    },

    sso_field: function (name) {
        var $field = $('[data-draft="' + name + '"]', this.$modal);
        if ($field.length) return $field.val() || '';
        return this.drafts[name] || '';
    },

    // ===========
    // = Domains =
    // ===========

    make_sso_domains_group: function (read, mode) {
        var fmt = this.security_formats();
        var domains = read.domains || [];
        var rows = _.map(domains, function (domain) { return this.make_sso_domain(domain, mode, fmt); }, this);
        if (!domains.length) rows.push($.make('div', { className: 'NB-team-sso-empty' }, gettext('No domains yet.')));
        if (mode.controls) rows.push(this.make_sso_domain_add(read, mode));
        return this.make_sso_group('NB-team-sso-domains', gettext('Domains'), gettext('Verify the domains your teammates\' work emails use.'), rows, mode);
    },

    // reader_team.js: a domain by the name a person reads (never its encoded form), its state, and for the owner
    // Verify, its DNS record and Remove. A domain's refusals show on its own row.
    make_sso_domain: function (domain, mode, fmt) {
        var rules = NEWSBLUR.team_security;
        var row = rules.domain_row(domain, mode.changes, fmt);
        var id = domain.domain_id;
        var view = this.security_view;
        var verify_key = 'sso_verify:' + id;
        var remove_key = 'sso_remove_domain:' + id;
        var verifying = !!this.busy[verify_key];
        var confirming = this.confirming == 'sso_domain_remove:' + id;
        var record_open = row.record && !!view.record_open[id];
        var actions = _.compact([
            row.verify && this.make_button('NB-team-sso-verify', verifying ? gettext('Checking...') : gettext('Verify'), {
                disabled: !rules.verify_open({ busy: verifying, retry_date: view.retry[id] || null }, new Date()) || !!this.busy[remove_key]
            }).attr({ 'data-domain-id': id, 'data-focus': 'sso-verify:' + id }),
            row.record && this.make_link_button('NB-team-sso-record-toggle', record_open ? gettext('Hide its DNS record') : gettext('Show its DNS record'))
                .attr({ 'data-domain-id': id, 'data-focus': 'sso-record:' + id, 'aria-expanded': record_open ? 'true' : 'false' }),
            row.remove && !confirming && this.make_link_button('NB-team-sso-domain-remove', gettext('Remove'))
                .attr({ 'data-domain-id': id, 'data-focus': 'sso-domain-remove:' + id, disabled: verifying })
        ]);
        return $.make('div', { className: 'NB-team-sso-domain NB-team-sso-domain-' + row.state, 'data-domain-id': id }, _.compact([
            $.make('div', { className: 'NB-team-sso-domain-head' }, _.compact([
                this.make_notify_state(row.tone),
                $.make('div', { className: 'NB-team-sso-domain-text' }, [
                    $.make('div', { className: 'NB-team-sso-domain-name', dir: 'ltr' }).text(row.name),
                    this.make_sso_lines(row.lines)
                ]),
                actions.length && $.make('div', { className: 'NB-team-sso-domain-actions' }, actions)
            ])),
            this.make_error(verify_key),
            record_open && this.make_sso_record(domain),
            confirming && this.make_sso_confirm(
                this.make_sentence(gettext('Remove %(domain)s? Nobody new joins through it. People already signed in with single sign-on keep signing in.'), { domain: row.name }, ['domain']),
                'NB-team-sso-domain-remove-confirm', gettext('Remove'), remove_key, { 'data-domain-id': id }, 'sso-domain-remove:' + id)
        ]));
    },

    // reader_team.js: the TXT record that verifies a domain, each half with its own Copy.
    make_sso_record: function (domain) {
        var id = domain.domain_id;
        return $.make('div', { className: 'NB-team-sso-record' }, [
            $.make('div', { className: 'NB-team-sso-record-intro' }, gettext('Add this TXT record at your DNS provider, then press Verify.')),
            this.make_sso_copy_row(gettext('Name'), domain.record_name, 'record_name:' + id, 'sso-copy:record_name:' + id),
            this.make_sso_copy_row(gettext('Value'), domain.record_value, 'record_value:' + id, 'sso-copy:record_value:' + id),
            $.make('div', { className: 'NB-team-sso-quiet' }, gettext('DNS changes can take a few minutes to show up.'))
        ]);
    },

    // reader_team.js: "Add a domain", or once the team has as many as it may, a line saying how many that is.
    make_sso_domain_add: function (read, mode) {
        if (NEWSBLUR.team_security.domains_full(read)) {
            return $.make('div', { className: 'NB-team-sso-limit' }, interpolate(ngettext(
                'A team can add up to %(count)s domain.', 'A team can add up to %(count)s domains.', read.domains_limit),
                { count: read.domains_limit }, true));
        }
        var busy = !!this.busy.sso_add;
        return this.make_row('NB-team-sso-add-row', gettext('Add a domain'), null, _.compact([
            $.make('div', { className: 'NB-team-inline' }, [
                $.make('input', {
                    type: 'text', className: 'NB-team-input NB-team-sso-add-input', placeholder: 'acme.com', dir: 'ltr',
                    autocomplete: 'off', spellcheck: 'false', 'data-draft': 'sso_domain', 'data-focus': 'sso-add',
                    'aria-label': gettext('Add a domain'), disabled: !!mode.disabled
                }),
                this.make_button('NB-team-sso-add', busy ? gettext('Adding...') : gettext('Add'), { disabled: !!mode.disabled || busy })
                    .attr('data-focus', 'sso-add-button')
            ]),
            this.make_error('sso_add')
        ]));
    },

    add_sso_domain: function () {
        if (!this.sso_changes()) return;
        var $input = $('.NB-team-sso-add-input', this.$modal);
        var domain = $.trim($input.val() || '');
        if (!domain) {
            $input.focus();
            return;
        }
        this.sso_act('sso_add', 'sso/domains/add', { domain: domain }, {
            focus: 'sso-add',
            saved_message: gettext('Domain added'),
            success: function (response) {
                this.forget_draft('sso_domain', domain);
                if (_.isNumber(response.domain_id)) this.security_view.record_open[response.domain_id] = true;
            }
        });
    },

    // reader_team.js: Verify looks for the domain's record once. Until a retry_date the server gave has passed, it
    // stays off (schedule_sso_retry turns it back on).
    verify_sso_domain: function (domain_id) {
        if (!this.sso_changes()) return;
        var view = this.security_view;
        var key = 'sso_verify:' + domain_id;
        if (!NEWSBLUR.team_security.verify_open({ busy: this.busy[key], retry_date: view.retry[domain_id] || null }, new Date())) return;
        delete view.retry[domain_id];
        this.sso_act(key, 'sso/domains/verify', { domain_id: domain_id }, {
            // reader_team.js: a verified domain has no Verify, so the keyboard lands on its Remove.
            focus: 'sso-verify:' + domain_id,
            focus_success: 'sso-domain-remove:' + domain_id,
            saving_message: gettext('Checking...'),
            saved_message: gettext('Domain verified'),
            success: function (response) {
                var domain = NEWSBLUR.team_security.domain_by_id(response, domain_id);
                if (domain && domain.state == 'verified') delete view.record_open[domain_id];
            },
            failure: function (response) {
                var retry = response && response.reason == 'verify_too_soon' && NEWSBLUR.team_security.parse_date(response.retry_date);
                if (!retry) return;
                view.retry[domain_id] = retry;
                this.schedule_sso_retry();
            }
        });
    },

    // reader_team.js: draws the tab again when the soonest retry_date passes, so its Verify comes back on.
    schedule_sso_retry: function () {
        if (this.sso_retry_timer) clearTimeout(this.sso_retry_timer);
        this.sso_retry_timer = null;
        var now = Date.now();
        var next = _.min(_.filter(_.map(this.security_view.retry, function (date) { return date.getTime(); }), function (time) {
            return time > now;
        }));
        if (!_.isFinite(next) || this.closed) return;
        this.sso_retry_timer = setTimeout(_.bind(function () {
            this.sso_retry_timer = null;
            if (this.closed) return;
            this.render();
            this.schedule_sso_retry();
        }, this), Math.min(next - now + 250, 2147483647));
    },

    remove_sso_domain: function (domain_id) {
        if (!this.sso_changes()) return;
        var view = this.security_view;
        this.sso_act('sso_remove_domain:' + domain_id, 'sso/domains/remove', { domain_id: domain_id }, {
            focus: 'sso-domain-remove:' + domain_id + '-confirm',
            focus_success: 'sso-add',
            saved_message: gettext('Domain removed'),
            success: function () {
                this.confirming = null;
                delete view.record_open[domain_id];
                delete view.retry[domain_id];
            }
        });
    },

    // =====================
    // = Identity provider =
    // =====================

    make_sso_provider_group: function (read, mode) {
        var provider = read.provider;
        var view = this.security_view;
        var rows = [];
        var form = false;
        if (mode.controls) rows.push(this.make_sso_protocol_row(provider, mode));
        if (!provider && !mode.controls) rows.push($.make('div', { className: 'NB-team-sso-empty' }, gettext('No provider chosen yet.')));
        if (provider) {
            rows.push(this.make_sso_details_row(provider));
            form = mode.changes && (!provider.saved || view.editing);
            if (form) {
                rows.push(provider.protocol == 'oidc' ? this.make_sso_oidc_form(read, provider) : this.make_sso_saml_form(provider));
            } else if (provider.saved) {
                rows.push(this.make_sso_saved_row(read, provider, mode));
            } else {
                rows.push($.make('div', { className: 'NB-team-sso-empty' }, gettext('Its settings aren\'t saved yet.')));
            }
        }
        // reader_team.js: a client secret field not drawn this time is let go, with whatever was in it.
        if (!form || provider.protocol != 'oidc') this.forget_sso_secret();
        return this.make_sso_group('NB-team-sso-provider', gettext('Identity provider'), gettext('Connect the provider your teammates sign in with.'), rows, mode);
    },

    // reader_team.js: SAML 2.0 or OpenID Connect, as picture cards. The chosen one is lit; the other can be chosen
    // while nothing is saved, and once a provider is saved it is off until that provider is removed.
    make_sso_protocol_row: function (provider, mode) {
        var rules = NEWSBLUR.team_security;
        var chosen = provider && provider.protocol;
        var busy = !!this.busy.sso_protocol;
        var options = [
            { value: 'saml', name: 'SAML 2.0', line: gettext('Okta, Microsoft Entra ID, Google Workspace, OneLogin and most others'), art: 'sso-saml' },
            { value: 'oidc', name: 'OpenID Connect', line: gettext('Providers that give you a client ID and secret'), art: 'sso-oidc' }
        ];
        var $cards = this.make_field_cards(_.map(options, function (option) {
            var on = option.value == chosen;
            var open = !mode.disabled && rules.protocol_choosable(provider, option.value);
            var data = { 'data-sso-protocol': option.value, 'data-focus': 'sso-protocol:' + option.value, 'aria-checked': on ? 'true' : 'false' };
            if (mode.disabled || (!open && !on)) _.extend(data, { tabindex: '-1', 'aria-disabled': 'true' });
            return {
                data: data,
                art: option.art,
                caption: [
                    $.make('span', { className: 'NB-team-notify-card-name' }).text(option.name),
                    $.make('span', { className: 'NB-team-notify-card-sub' }, option.line)
                ],
                class_name: (on ? 'NB-active' : '') + (!open && !on ? ' NB-team-sso-card-off' : '')
            };
        }), 'NB-team-sso-protocol-cards' + (busy ? ' NB-busy' : ''));
        return this.make_row('NB-team-sso-protocol-row', gettext('Protocol'), null, _.compact([
            $cards,
            provider && provider.saved && $.make('div', { className: 'NB-team-sso-quiet NB-team-sso-under' }, gettext('Remove this provider to choose the other kind.')),
            this.make_error('sso_protocol')
        ]));
    },

    choose_sso_protocol: function (protocol) {
        if (!this.sso_changes() || this.busy.sso_protocol) return;
        var provider = this.security.read.provider;
        if (!NEWSBLUR.team_security.protocol_choosable(provider, protocol)) return;
        this.sso_act('sso_protocol', 'sso/provider', { protocol: protocol }, {
            focus: 'sso-protocol:' + protocol,
            success: function () {
                this.reset_sso_form();
                this.security_view.help = null;
            }
        });
    },

    // reader_team.js: what the provider needs from NewsBlur, each value with its own Copy, and for SAML the way to
    // each provider's short setup help.
    make_sso_details_row: function (provider) {
        var details = provider.newsblur_details || {};
        var rows = NEWSBLUR.team_security.detail_rows(provider);
        var controls = _.map(rows, function (row) {
            return this.make_sso_copy_row(row.label, details[row.key], 'detail:' + row.key, 'sso-copy:detail:' + row.key);
        }, this);
        if (provider.protocol == 'saml' && rows.length) controls.push(this.make_sso_help(NEWSBLUR.team_security.HELP_PROVIDERS, details, 'detail:'));
        return this.make_row('NB-team-sso-details-row', gettext('NewsBlur\'s details for your provider'), null, controls);
    },

    // reader_team.js: a saved provider in a line or two, and for the owner Change and "Remove this provider".
    make_sso_saved_row: function (read, provider, mode) {
        var rules = NEWSBLUR.team_security;
        var confirming = this.confirming == 'sso_provider_remove';
        var controls = [this.make_sso_lines(rules.provider_lines(provider, new Date(), this.security_formats()))];
        if (mode.changes && confirming) {
            controls.push(this.make_sso_confirm(_.map(rules.remove_provider_question(read), function (sentence) {
                return $.make('div', { className: 'NB-team-sso-confirm-sentence' }, sentence);
            }), 'NB-team-sso-provider-remove-confirm', gettext('Remove it'), 'sso_remove', {}, 'sso-provider-remove'));
        } else if (mode.changes) {
            controls.push($.make('div', { className: 'NB-team-link-actions' }, [
                this.make_link_button('NB-team-sso-change', gettext('Change')).attr('data-focus', 'sso-change'),
                this.make_link_button('NB-team-sso-provider-remove', gettext('Remove this provider')).attr('data-focus', 'sso-provider-remove')
            ]));
        }
        return this.make_row('NB-team-sso-saved-row', gettext('Your provider'), null, controls);
    },

    // reader_team.js: the client secret's field. It holds no draft and no value attribute: the one field is carried
    // from one drawing to the next (make_sso_oidc_form), and once a save goes out it is emptied and let go
    // (forget_sso_secret), so nothing of what was typed stays in the dialog.
    sso_secret_field: function () {
        if (!this.$sso_secret) {
            this.$sso_secret = $.make('input', {
                type: 'password', id: 'NB-team-sso-client-secret', className: 'NB-team-input NB-team-sso-input NB-team-sso-secret',
                dir: 'ltr', autocomplete: 'off', spellcheck: 'false', 'data-focus': 'sso-secret'
            });
        }
        return this.$sso_secret;
    },

    forget_sso_secret: function () {
        if (this.$sso_secret) this.$sso_secret.val('');
        this.$sso_secret = null;
    },

    make_sso_oidc_form: function (read, provider) {
        var view = this.security_view;
        var busy = !!this.busy.sso_oidc;
        var secrets = read.client_secrets_available !== false;
        var replacing = !provider.client_secret_saved || view.replace_secret;
        var secret_saved = provider.client_secret_hint ?
            interpolate(gettext('Saved, ends in %(hint)s'), { hint: provider.client_secret_hint }, true) : gettext('Saved');
        return this.make_row('NB-team-sso-form-row NB-team-sso-oidc-form', gettext('Your provider\'s settings'), null, _.compact([
            this.make_sso_field('sso_issuer', gettext('Issuer URL'), { placeholder: 'https://acme.okta.com', saved: provider.saved ? provider.issuer : '' }),
            this.make_sso_field('sso_client_id', gettext('Client ID'), { saved: provider.saved ? provider.client_id : '' }),
            $.make('div', { className: 'NB-team-sso-field' }, _.compact([
                $.make('label', { className: 'NB-team-field-label', 'for': 'NB-team-sso-client-secret' }, gettext('Client secret')),
                replacing ? this.sso_secret_field().prop('disabled', !secrets) : $.make('div', { className: 'NB-team-sso-secret-saved' }, [
                    $.make('span', { dir: 'auto' }).text(secret_saved),
                    this.make_link_button('NB-team-sso-replace-secret', gettext('Replace')).attr('data-focus', 'sso-replace-secret')
                ])
            ])),
            !secrets && $.make('div', { className: 'NB-team-sso-line NB-team-sso-line-wait' }, gettext('Client secrets can\'t be saved yet. Try again later.')),
            this.make_sso_form_buttons('NB-team-sso-save-oidc', busy || !secrets, busy, provider),
            this.make_error('sso_oidc')
        ]));
    },

    make_sso_form_buttons: function (save_class, disabled, busy, provider) {
        return $.make('div', { className: 'NB-team-buttons' }, _.compact([
            this.make_button(save_class, busy ? gettext('Saving...') : gettext('Save'), { color: 'green', disabled: disabled })
                .attr('data-focus', 'sso-save'),
            provider.saved && this.make_button('NB-team-sso-cancel-edit', gettext('Cancel'), { disabled: busy })
        ]));
    },

    save_sso_oidc: function () {
        if (!this.sso_changes() || this.busy.sso_oidc) return;
        if (this.security.read.client_secrets_available === false) return;
        var params = NEWSBLUR.team_security.oidc_params({
            issuer: this.sso_field('sso_issuer'),
            client_id: this.sso_field('sso_client_id'),
            client_secret: this.$sso_secret ? this.$sso_secret.val() : ''
        });
        var issuer = params.issuer;
        var client_id = params.client_id;
        // reader_team.js: the secret goes out in this request alone; the field is emptied as it goes.
        if (this.$sso_secret) this.$sso_secret.val('');
        this.sso_act('sso_oidc', 'sso/oidc', params, {
            focus: 'sso-save',
            focus_success: 'sso-change',
            success: function () {
                this.forget_draft('sso_issuer', issuer);
                this.forget_draft('sso_client_id', client_id);
                this.reset_sso_form();
            },
            failure: function () { this.forget_sso_secret(); }
        });
    },

    // reader_team.js: the three ways to give NewsBlur a SAML provider's settings, then who each person is.
    make_sso_saml_form: function (provider) {
        var rules = NEWSBLUR.team_security;
        var view = this.security_view;
        var busy = !!this.busy.sso_saml;
        var way = this.sso_saml_way(provider);
        var subject = this.sso_subject(provider);
        var ways = [['url', gettext('Metadata URL')], ['file', gettext('Metadata file')], ['hand', gettext('Enter by hand')]];
        var fields;
        if (way == 'file') {
            fields = [
                $.make('div', { className: 'NB-team-sso-file' }, _.compact([
                    $.make('input', { type: 'file', className: 'NB-team-sso-file-input', accept: '.xml,application/xml,text/xml', tabindex: '-1', 'aria-hidden': 'true' }),
                    this.make_button('NB-team-sso-choose-file', gettext('Choose file')).attr('data-focus', 'sso-choose-file'),
                    view.file ? $.make('span', { className: 'NB-team-sso-file-name', dir: 'auto' }).text(view.file.name) :
                        $.make('span', { className: 'NB-team-sso-quiet' }, gettext('No file chosen')),
                    view.file && this.make_link_button('NB-team-sso-clear-file', gettext('Clear')).attr('data-focus', 'sso-clear-file')
                ])),
                this.make_sso_field('sso_xml', gettext('Or paste the metadata XML'), { textarea: true, rows: 5 })
            ];
        } else if (way == 'hand') {
            fields = [
                this.make_sso_field('sso_entity_id', gettext('Provider entity ID'), { saved: provider.saved ? provider.issuer : '' }),
                this.make_sso_field('sso_sign_in_url', gettext('Sign in URL'), { placeholder: 'https://...', saved: provider.saved ? provider.sign_in_url : '' }),
                this.make_sso_field('sso_certificate', gettext('Signing certificate'), { textarea: true, rows: 9 })
            ];
        } else {
            fields = [this.make_sso_field('sso_metadata_url', gettext('Metadata URL'), {
                placeholder: 'https://...', saved: provider.saved ? provider.provider_metadata_url : ''
            })];
        }
        var radio = function (value, label) {
            var id = 'NB-team-sso-subject-' + value;
            return $.make('div', { className: 'NB-team-sso-radio' }, [
                $.make('input', { type: 'radio', id: id, name: 'NB-team-sso-subject', value: value, className: 'NB-team-sso-subject-input', checked: subject == value, 'data-focus': 'sso-subject:' + value }),
                $.make('label', { 'for': id }, label)
            ]);
        };
        return this.make_row('NB-team-sso-form-row NB-team-sso-saml-form', gettext('Your provider\'s settings'), null, _.compact([
            $.make('div', { className: 'NB-team-segmented NB-team-sso-ways', role: 'group', 'aria-label': gettext('How to give NewsBlur your provider\'s settings') }, _.map(ways, function (choice) {
                return $.make('button', {
                    type: 'button', className: 'NB-team-sso-way' + (choice[0] == way ? ' NB-active' : ''), 'data-way': choice[0],
                    'data-focus': 'sso-way:' + choice[0], 'aria-pressed': choice[0] == way ? 'true' : 'false'
                }, choice[1]);
            })),
            $.make('div', { className: 'NB-team-sso-fields' }, fields),
            $.make('div', { className: 'NB-team-sso-subject', role: 'radiogroup', 'aria-labelledby': 'NB-team-sso-subject-title' }, _.compact([
                $.make('div', { className: 'NB-team-field-label', id: 'NB-team-sso-subject-title' }, gettext('Who is each person')),
                radio('nameid', gettext('The NameID (usually the email)')),
                radio('attribute', gettext('An attribute')),
                subject == 'attribute' && this.make_sso_field('sso_attribute', gettext('Attribute name'), {
                    saved: provider.saved ? rules.subject_attribute(provider.subject_source) : ''
                }),
                $.make('div', { className: 'NB-team-sso-quiet' }, gettext('Pick a value that never changes, like the user\'s ID. If it changes, the person has to link their account again.'))
            ])),
            this.make_sso_form_buttons('NB-team-sso-save-saml', busy, busy, provider),
            this.make_error('sso_saml')
        ]));
    },

    sso_saml_way: function (provider) {
        return this.security_view.way || (provider.saved ? NEWSBLUR.team_security.saml_way(provider) : 'url');
    },

    sso_subject: function (provider) {
        if (this.security_view.subject) return this.security_view.subject;
        return provider.saved && NEWSBLUR.team_security.subject_attribute(provider.subject_source) ? 'attribute' : 'nameid';
    },

    // reader_team.js: a metadata file over 1 MB is refused here, with the server's sentence, and never sent.
    choose_sso_file: function (file) {
        if (!file) return;
        var rules = NEWSBLUR.team_security;
        if (file.size > rules.MAX_METADATA_BYTES) {
            this.security_view.file = null;
            this.errors.sso_saml = rules.file_refusal().message;
            this.set_status('error');
        } else {
            this.security_view.file = file;
            delete this.errors.sso_saml;
        }
        this.focus_after_render = 'sso-choose-file';
        this.render();
    },

    save_sso_saml: function () {
        if (!this.sso_changes() || this.busy.sso_saml) return;
        var provider = this.security.read.provider;
        var view = this.security_view;
        var names = ['sso_metadata_url', 'sso_xml', 'sso_entity_id', 'sso_sign_in_url', 'sso_certificate', 'sso_attribute'];
        var typed = {
            way: this.sso_saml_way(provider), file: view.file, url: this.sso_field('sso_metadata_url'), xml: this.sso_field('sso_xml'),
            entity_id: this.sso_field('sso_entity_id'), sign_in_url: this.sso_field('sso_sign_in_url'),
            certificate: this.sso_field('sso_certificate'), subject: this.sso_subject(provider), attribute: this.sso_field('sso_attribute')
        };
        var save = NEWSBLUR.team_security.saml_save(typed);
        if (save.refusal) {
            this.errors.sso_saml = save.refusal.message;
            this.set_status('error');
            this.render();
            return;
        }
        var sent = _.map(names, this.sso_field, this);
        var options = {
            focus: 'sso-save',
            focus_success: 'sso-change',
            success: function () {
                _.each(names, function (name, i) { this.forget_draft(name, $.trim(sent[i])); }, this);
                this.reset_sso_form();
            }
        };
        if (save.file) {
            options.send = _.bind(function (params, callback, error_callback) {
                this.model.upload_team_sso_saml(params, save.file, callback, error_callback);
            }, this);
        }
        this.sso_act('sso_saml', 'sso/saml', save.params, options);
    },

    // reader_team.js: after a good save, a protocol chosen or a provider removed, the form starts over: closed when
    // the provider is saved, its way and file and secret let go, and its errors gone.
    reset_sso_form: function () {
        var view = this.security_view;
        view.editing = false;
        view.replace_secret = false;
        view.way = null;
        view.subject = null;
        view.file = null;
        delete this.errors.sso_oidc;
        delete this.errors.sso_saml;
        this.forget_sso_secret();
    },

    cancel_sso_edit: function () {
        _.each(['sso_issuer', 'sso_client_id', 'sso_metadata_url', 'sso_xml', 'sso_entity_id', 'sso_sign_in_url', 'sso_certificate', 'sso_attribute'], function (name) {
            this.forget_draft(name);
        }, this);
        this.reset_sso_form();
        this.focus_after_render = 'sso-change';
        this.render();
    },

    remove_sso_provider: function () {
        if (!this.sso_changes()) return;
        var protocol = this.security.read.provider && this.security.read.provider.protocol;
        this.sso_act('sso_remove', 'sso/remove', {}, {
            focus: 'sso-provider-remove-confirm',
            focus_success: 'sso-protocol:' + protocol,
            saved_message: gettext('Provider removed'),
            success: function () {
                this.confirming = null;
                this.security_view.help = null;
                this.reset_sso_form();
            }
        });
    },

    // ==================
    // = The setup help =
    // ==================

    // reader_team.js: under a SAML provider's details, and under the SCIM base URL, a link to each provider's short
    // help (names), which opens as a sheet in place (a level Esc steps back from). One sheet is open in the tab at a
    // time. values are what its fields paste, each copied by copy_prefix and its key (common/team_security.js
    // copy_value). In a preview the links are off.
    make_sso_help: function (names, values, copy_prefix, disabled) {
        var rules = NEWSBLUR.team_security;
        var open = !disabled && _.contains(names, this.security_view.help) ? this.security_view.help : null;
        return $.make('div', { className: 'NB-team-sso-help' }, _.compact([
            $.make('div', { className: 'NB-team-sso-help-links' }, _.map(names, function (name) {
                return this.make_link_button('NB-team-sso-help-link', interpolate(gettext('How to set this up in %(provider)s'), {
                    provider: rules.help_sheet(name).name
                }, true)).attr({
                    'data-help': name, 'data-focus': 'sso-help:' + name, 'aria-expanded': open == name ? 'true' : 'false', disabled: !!disabled
                });
            }, this)),
            open && this.make_sso_help_sheet(open, values, copy_prefix)
        ]));
    },

    make_sso_help_sheet: function (name, details, copy_prefix) {
        var sheet = NEWSBLUR.team_security.help_sheet(name);
        if (!sheet) return null;
        var fields = _.filter(sheet.fields, function (field) { return typeof details[field.key] == 'string'; });
        return $.make('div', { className: 'NB-team-sso-sheet', role: 'region', 'aria-labelledby': 'NB-team-sso-sheet-title' }, [
            $.make('button', { type: 'button', className: 'NB-team-sso-sheet-close', 'aria-label': gettext('Close'), 'data-focus': 'sso-help-close' }, [
                this.make_glyph('close')
            ]),
            $.make('div', { className: 'NB-team-sso-sheet-title', id: 'NB-team-sso-sheet-title' }, this.make_sentence(
                gettext('Setting up %(provider)s'), { provider: sheet.name })),
            this.make_sso_lines(sheet.where),
            $.make('div', { className: 'NB-team-sso-sheet-fields' }, _.map(fields, function (field, i) {
                return this.make_sso_copy_row(this.make_sentence(gettext('Paste into %(field)s'), { field: field.field }, ['field']),
                    details[field.key], copy_prefix + field.key, 'sso-help-copy:' + i);
            }, this)),
            this.make_sso_lines(sheet.settings),
            this.make_sso_lines(sheet.metadata)
        ]);
    },

    open_sso_help: function (name) {
        var view = this.security_view;
        view.help = view.help == name ? null : name;
        this.focus_after_render = view.help ? 'sso-help-close' : 'sso-help:' + name;
        this.render();
    },

    close_sso_help: function () {
        var name = this.security_view.help;
        this.security_view.help = null;
        this.focus_after_render = 'sso-help:' + name;
        this.render();
    },

    // ===================
    // = Test sign in    =
    // ===================

    make_sso_test_group: function (read, mode) {
        var rules = NEWSBLUR.team_security;
        var provider = read.provider;
        var can_try = mode.changes && provider && provider.saved && provider.test_url;
        var waiting = can_try && rules.test_waiting(this.security_view.watch, read, Date.now());
        return this.make_sso_group('NB-team-sso-test', gettext('Test sign in'), null, [
            this.make_row('NB-team-sso-test-row', gettext('Try signing in'),
                gettext('Sign in through your provider in a new window. Nothing changes for your team.'), _.compact([
                    this.make_sso_lines(rules.test_lines(provider, this.security_formats()), true),
                    waiting && $.make('div', { className: 'NB-team-sso-quiet NB-team-sso-under' }, gettext('Waiting for the sign in to finish in the other window.')),
                    can_try && $.make('div', { className: 'NB-team-buttons' }, [
                        this.make_button('NB-team-sso-try', gettext('Try it')).attr('data-focus', 'sso-try')
                    ])
                ]))
        ], mode);
    },

    // reader_team.js: "Try it" opens the provider's sign in in a window of its own, which can't reach back to this
    // one, and the row catches up with how it went (watch_sso_test).
    try_sso_test: function () {
        if (!this.sso_changes()) return;
        var provider = this.security.read.provider;
        if (!provider || !provider.test_url) return;
        window.open(provider.test_url, '_blank', 'noopener');
        this.security_view.watch = { started: Date.now(), before: (provider.test && provider.test.date) || null };
        this.watch_sso_test();
        this.render();
    },

    // reader_team.js: while a test sign in started from this tab is out, at most TEST_WATCH_SECONDS, the tab reads
    // again when the window comes back into focus, and every TEST_POLL_SECONDS while the tab shows. Once the read
    // carries the test's result, or the time is up, or the dialog closes, both stop.
    watch_sso_test: function () {
        if (this.sso_test_timer) clearTimeout(this.sso_test_timer);
        this.sso_test_timer = null;
        var rules = NEWSBLUR.team_security;
        if (this.closed || !rules.test_waiting(this.security_view.watch, this.security.read, Date.now())) {
            this.security_view.watch = null;
            this.stop_sso_test();
            return;
        }
        if (!this.sso_focus_listener) {
            this.sso_focus_listener = _.bind(function () {
                if (!this.closed && this.active_tab == 'security') this.load_security();
            }, this);
            window.addEventListener('focus', this.sso_focus_listener);
        }
        if (this.active_tab != 'security') return;
        this.sso_test_timer = setTimeout(_.bind(function () {
            this.sso_test_timer = null;
            if (!this.closed && this.active_tab == 'security') this.load_security();
        }, this), rules.TEST_POLL_SECONDS * 1000);
    },

    stop_sso_test: function () {
        if (this.sso_test_timer) clearTimeout(this.sso_test_timer);
        this.sso_test_timer = null;
        if (this.sso_focus_listener) window.removeEventListener('focus', this.sso_focus_listener);
        this.sso_focus_listener = null;
    },

    // reader_team.js: an on or off setting of the tab as two picture cards, as the dialog's other on and off choices
    // are (make_members_edit_group), options.on and options.off naming each card's drawing. The On card can't be
    // pressed while on_open is false (Require single sign-on before the server would let it turn on), and in a preview
    // neither can.
    make_sso_switch: function (name, on, mode, options) {
        var choices = [['on', gettext('On')], ['off', gettext('Off')]];
        return this.make_field_cards(_.map(choices, function (choice) {
            var chosen = (choice[0] == 'on') == on;
            var open = !mode.disabled && (chosen || choice[0] == 'off' || options.on_open !== false);
            var data = {
                'data-sso-switch': name, 'data-value': choice[0], 'data-focus': 'sso-' + name + ':' + choice[0],
                'aria-checked': chosen ? 'true' : 'false'
            };
            if (!open) _.extend(data, { tabindex: '-1', 'aria-disabled': 'true' });
            return {
                data: data,
                art: options[choice[0]].art,
                caption: choice[1],
                class_name: (chosen ? 'NB-active' : '') + (!open && !chosen && !mode.disabled ? ' NB-team-sso-card-off' : '')
            };
        }), 'NB-team-sso-switch' + (options.busy ? ' NB-busy' : ''));
    },

    // reader_team.js: a sentence the server wrote, for a question asked in place, laid out as text.
    make_sso_server_question: function (message) {
        return [$.make('div', { className: 'NB-team-sso-confirm-sentence', dir: 'auto' }).text(message || '')];
    },

    // ===========
    // = Joining =
    // ===========

    // reader_team.js: who joins the team at their first sign in through its provider, as a switch, with what that
    // means beside it. Under it the owner reads what joiners cost, in the server's own sentence, and the way to
    // Billing, where the maximum size is changed; anyone else reads the maximum size. Turning it on asks first, with
    // the server's question, since joiners can cost money. Turning it off ends nobody's seat, so it goes at once.
    make_sso_joining_group: function (read, mode) {
        var joining = read.joining;
        if (!joining) return null;
        var view = NEWSBLUR.team_security.joining_view(joining, mode.changes || mode.kind == 'preview', this.security_view.pending_joining);
        var key = 'sso_joining';
        var confirming = mode.changes && this.confirming == 'sso_joining_on';
        var controls;
        if (mode.controls) {
            controls = [
                this.make_sso_switch('joining', view.on, mode, { busy: !!this.busy[key], on: { art: 'sso-join-on' }, off: { art: 'sso-join-off' } }),
                view.lines.length && this.make_sso_lines(view.lines).addClass('NB-team-sso-switch-lines'),
                view.change_size && $.make('div', { className: 'NB-team-link-actions' }, [
                    this.make_link_button('NB-team-change-size', gettext('Change the maximum size')).prop('disabled', !!mode.disabled)
                ]),
                confirming && this.make_sso_confirm(this.make_sso_server_question(joining.confirm_message), 'NB-team-sso-joining-confirm',
                    gettext('Let them join'), key, {}, 'sso-joining:on', gettext('Working...')),
                !confirming && this.make_error(key)
            ];
        } else {
            controls = [
                this.make_value(view.on ? gettext('On') : gettext('Off')),
                view.lines.length && this.make_sso_lines(view.lines).addClass('NB-team-sso-switch-lines')
            ];
        }
        return this.make_sso_group('NB-team-sso-joining', gettext('Joining'), null, [
            this.make_row('NB-team-sso-joining-row', gettext('Join at first sign in'),
                this.make_sentence(view.hint, { team: this.team.name }), _.compact(controls))
        ], mode);
    },

    // reader_team.js: a press on joining's switch. On asks first; Off is sent at once. Pressing what it already says
    // closes a question left open.
    switch_sso_joining: function (on) {
        var joining = this.security.read && this.security.read.joining;
        if (!this.sso_changes() || !joining || this.busy.sso_joining) return;
        if (on == NEWSBLUR.team_security.joining_view(joining, true, this.security_view.pending_joining).on) {
            if (this.confirming == 'sso_joining_on') {
                this.confirming = null;
                this.render();
            }
            return;
        }
        if (!on) {
            this.confirming = null;
            this.send_sso_joining(false);
            return;
        }
        this.confirming = 'sso_joining_on';
        delete this.errors.sso_joining;
        this.focus_after_render = 'sso-joining:on-confirm';
        this.render();
    },

    // reader_team.js: the switch shows the choice while it is out, and what was saved once the answer is in, so a
    // refusal puts it back.
    send_sso_joining: function (on) {
        if (!this.sso_changes()) return;
        var view = this.security_view;
        view.pending_joining = on;
        this.sso_act('sso_joining', 'sso/joining', { join_on_sign_in: on }, {
            focus: on ? 'sso-joining:on-confirm' : 'sso-joining:off',
            focus_success: 'sso-joining:' + (on ? 'on' : 'off'),
            success: function () {
                view.pending_joining = null;
                this.confirming = null;
            },
            failure: function () { view.pending_joining = null; }
        });
    },

    // ============================
    // = Require single sign-on   =
    // ============================

    // reader_team.js: whether teammates must sign in through the provider, as a switch. While the server says it
    // can't turn on, the On card can't be pressed and the server's reasons are the things to do first. Once on, the
    // owner reads since when, whom it covers, who hasn't signed in through the provider yet, and when the provider
    // needs a new test. Turning it on or off asks first, with the server's own question; a manager reads whether it
    // is on.
    make_sso_require_group: function (read, mode) {
        var require = read.require_sso;
        if (!require) return null;
        var view = NEWSBLUR.team_security.require_view(require, this.security_view.pending_require, this.security_formats());
        var key = 'sso_require';
        var confirm = mode.changes && { sso_require_on: 'on', sso_require_off: 'off' }[this.confirming];
        var controls;
        if (mode.controls) {
            controls = [
                this.make_sso_switch('require', view.on, mode, {
                    busy: !!this.busy[key], on: { art: 'sso-require-on' }, off: { art: 'sso-require-off' }, on_open: view.on || view.can_turn_on
                }),
                view.reasons.length && this.make_sso_lines(view.reasons).addClass('NB-team-sso-switch-lines NB-team-sso-reasons'),
                view.lines.length && this.make_sso_lines(view.lines).addClass('NB-team-sso-switch-lines'),
                confirm == 'on' && this.make_sso_confirm(this.make_sso_server_question(require.confirm_message), 'NB-team-sso-require-confirm',
                    gettext('Require it'), key, { 'data-value': 'on' }, 'sso-require:on', gettext('Working...')),
                confirm == 'off' && this.make_sso_confirm(this.make_sso_server_question(require.off_confirm_message), 'NB-team-sso-require-confirm',
                    gettext('Stop requiring it'), key, { 'data-value': 'off' }, 'sso-require:off', gettext('Working...')),
                !confirm && this.make_error(key)
            ];
        } else {
            controls = [
                this.make_value(view.on ? gettext('On') : gettext('Off')),
                view.lines.length && this.make_sso_lines(view.lines).addClass('NB-team-sso-switch-lines')
            ];
        }
        return this.make_sso_group('NB-team-sso-require', gettext('Require single sign-on'), null, [
            this.make_row('NB-team-sso-require-row', gettext('Require single sign-on'),
                gettext('Teammates sign in only through your provider. Passwords and Apple and Google sign in stop working for them. You keep your password so you can always get back in.'),
                _.compact(controls))
        ], mode);
    },

    // reader_team.js: a press on Require single sign-on's switch asks its question, on only while the server says it
    // can turn on.
    switch_sso_require: function (on) {
        var require = this.security.read && this.security.read.require_sso;
        if (!this.sso_changes() || !require || this.busy.sso_require) return;
        var view = NEWSBLUR.team_security.require_view(require, this.security_view.pending_require, this.security_formats());
        if (on == view.on) {
            if (this.confirming == 'sso_require_on' || this.confirming == 'sso_require_off') {
                this.confirming = null;
                this.render();
            }
            return;
        }
        if (on && !view.can_turn_on) return;
        this.confirming = on ? 'sso_require_on' : 'sso_require_off';
        delete this.errors.sso_require;
        this.focus_after_render = 'sso-require:' + (on ? 'on' : 'off') + '-confirm';
        this.render();
    },

    send_sso_require: function (on) {
        var require = this.security.read && this.security.read.require_sso;
        if (!this.sso_changes() || !require) return;
        if (on && !NEWSBLUR.team_security.require_view(require, null, this.security_formats()).can_turn_on) return;
        var view = this.security_view;
        var side = on ? 'on' : 'off';
        view.pending_require = on;
        this.sso_act('sso_require', 'sso/require', { on: on }, {
            focus: 'sso-require:' + side + '-confirm',
            focus_success: 'sso-require:' + side,
            success: function () {
                view.pending_require = null;
                this.confirming = null;
            },
            failure: function () { view.pending_require = null; }
        });
    },

    // ============
    // = Sessions =
    // ============

    // reader_team.js: how long teammates stay signed in, as "Sign teammates out after [30] days", empty for no limit,
    // with the server's hint. Before a protocol is chosen the server's reason shows and the field is off. Anyone but
    // the owner reads it as a sentence.
    make_sso_sessions_group: function (read, mode) {
        var session = read.session_length;
        if (!session) return null;
        var rules = NEWSBLUR.team_security;
        var controls;
        if (mode.controls) {
            var refusal = session.refusal && session.refusal.message;
            controls = [
                this.make_sso_days_field(session, mode),
                session.hint && $.make('div', { className: 'NB-team-sso-quiet NB-team-sso-under NB-team-sso-days-hint', dir: 'auto' }).text(session.hint),
                refusal && this.make_sso_lines([{ message: refusal, values: null, tone: 'wait' }]).addClass('NB-team-sso-switch-lines'),
                this.make_error('sso_days')
            ];
        } else {
            controls = [this.make_sso_lines([rules.session_line(session.days)]).addClass('NB-team-sso-value-lines')];
        }
        return this.make_sso_group('NB-team-sso-sessions', gettext('Sessions'), null, [
            this.make_row('NB-team-sso-sessions-row', gettext('Sign teammates out after'), null, _.compact(controls))
        ], mode);
    },

    // reader_team.js: the number of days and the words around it, one sentence in the reader's language and
    // direction (common/team_security.js days_words), worded again as the number changes.
    make_sso_days_field: function (session, mode) {
        var saved = typeof session.days == 'number' ? String(session.days) : '';
        var shown = _.isString(this.drafts.sso_days) ? this.drafts.sso_days : saved;
        var words = NEWSBLUR.team_security.days_words(shown);
        var off = !!mode.disabled || !mode.changes || !session.can_change || !!session.refusal || !!this.busy.sso_days;
        return $.make('div', { className: 'NB-team-sso-days' }, [
            $.make('span', { className: 'NB-team-sso-days-before' }).text(words.before),
            $.make('input', {
                type: 'text', inputmode: 'numeric', className: 'NB-team-input NB-team-sso-days-input', dir: 'ltr', autocomplete: 'off',
                spellcheck: 'false', 'data-draft': 'sso_days', 'data-saved': saved, value: saved, 'data-focus': 'sso-days',
                placeholder: gettext('No limit'), 'aria-label': gettext('Sign teammates out after'), disabled: off
            }),
            $.make('span', { className: 'NB-team-sso-days-after' }).text(words.after)
        ]);
    },

    update_sso_days_words: function ($input) {
        var words = NEWSBLUR.team_security.days_words($input.val());
        var $days = $input.closest('.NB-team-sso-days');
        $days.find('.NB-team-sso-days-before').text(words.before);
        $days.find('.NB-team-sso-days-after').text(words.after);
    },

    // reader_team.js: the session length saves as the dialog's other typed fields do, on Enter or on leaving the
    // field, once it says something other than what is saved. What isn't a whole number in the range is refused here,
    // in the server's words, and never sent. The field keeps what was typed, as it does when the server refuses it.
    save_sso_days: function (from_enter) {
        var session = this.security.read && this.security.read.session_length;
        if (!this.sso_changes() || !session || !session.can_change || session.refusal || this.busy.sso_days) return;
        var typed = this.sso_field('sso_days');
        var saved = typeof session.days == 'number' ? String(session.days) : '';
        var choice = NEWSBLUR.team_security.session_days(typed, session);
        if (choice.refusal) {
            this.errors.sso_days = choice.refusal.message;
            this.set_status('error');
            if (from_enter) this.focus_after_render = 'sso-days';
            this.render();
            return;
        }
        if (choice.days === saved) {
            if (this.errors.sso_days) {
                delete this.errors.sso_days;
                this.render();
            }
            return;
        }
        this.sso_act('sso_days', 'sso/session_days', { days: choice.days }, {
            focus: from_enter ? 'sso-days' : null,
            success: function () { this.forget_draft('sso_days', $.trim(typed)); }
        });
    },

    // ========
    // = SCIM =
    // ========

    // reader_team.js: SCIM, for the owner alone (a manager's read has none): the base URL to give the provider with
    // the help to set it up there, the token's state with the way to make one, a new one or turn it off, and how many
    // people the directory sent.
    make_sso_scim_group: function (read, mode) {
        var scim = read.scim;
        if (!scim) return null;
        var rules = NEWSBLUR.team_security;
        var rows = [
            this.make_row('NB-team-sso-scim-url-row', gettext('SCIM base URL'), null, [
                this.make_sso_copy_row(null, scim.base_url, 'scim:base_url', 'sso-copy:scim:base_url', { disabled: !!mode.disabled }),
                this.make_sso_help(rules.SCIM_HELP_PROVIDERS, { base_url: scim.base_url }, 'scim:', !!mode.disabled)
            ]),
            this.make_row('NB-team-sso-scim-row', gettext('Token'), null, this.make_sso_scim_controls(scim, mode))
        ];
        var people = rules.scim_people(scim);
        if (people) rows.push($.make('div', { className: 'NB-team-sso-limit NB-team-sso-people' }, this.make_sentence(people.message, people.values)));
        return this.make_sso_group('NB-team-sso-scim', gettext('Provisioning (SCIM)'),
            gettext('Let your provider add and remove teammates. Removing someone there takes them off the team and signs them out everywhere.'), rows, mode);
    },

    make_sso_scim_controls: function (scim, mode) {
        var rules = NEWSBLUR.team_security;
        var controls = [this.make_sso_lines(rules.scim_lines(scim, new Date(), this.security_formats(), NEWSBLUR.team_read_status.relative_time))];
        if (!mode.controls) return controls;
        if (mode.changes && this.$sso_token) return controls.concat([this.make_sso_token_sheet()]);
        var refusal = scim.refusal && scim.refusal.message;
        var notices = rules.token_notices(scim, this.security_view.token_missed);
        if (notices.length) controls.push(this.make_sso_lines(notices).addClass('NB-team-sso-switch-lines'));
        var confirming = mode.changes ? this.confirming : null;
        if (confirming == 'sso_scim_new') {
            return controls.concat([this.make_sso_confirm([gettext('Make a new token? The old one stops working now, so update your provider right away.')],
                'NB-team-sso-scim-new-confirm', gettext('Make a new token'), 'sso_scim_token', {}, 'sso-scim-token', gettext('Working...'))]);
        }
        if (confirming == 'sso_scim_off') {
            return controls.concat([this.make_sso_confirm([gettext('Turn off SCIM? Your provider can\'t add or remove teammates until you make a new token. Nobody is removed.')],
                'NB-team-sso-scim-off-confirm', gettext('Turn off'), 'sso_scim_off', {}, 'sso-scim-off', gettext('Working...'))]);
        }
        var making = !!this.busy.sso_scim_token;
        var stopping = !!this.busy.sso_scim_off;
        var no_token = !!mode.disabled || !scim.can_change || !!refusal || making || stopping;
        return controls.concat(_.compact([
            $.make('div', { className: 'NB-team-buttons NB-team-sso-switch-lines' }, scim.on ? [
                this.make_button('NB-team-sso-scim-token', making ? gettext('Working...') : gettext('Make a new token'), { disabled: no_token })
                    .attr('data-focus', 'sso-scim-token'),
                this.make_button('NB-team-sso-scim-off', stopping ? gettext('Working...') : gettext('Turn off'), { disabled: !!mode.disabled || making || stopping })
                    .attr('data-focus', 'sso-scim-off')
            ] : [
                this.make_button('NB-team-sso-scim-token', making ? gettext('Working...') : gettext('Make a token'), { color: 'green', disabled: no_token })
                    .attr('data-focus', 'sso-scim-token')
            ]),
            this.make_error('sso_scim_token'),
            this.make_error('sso_scim_off')
        ]));
    },

    // reader_team.js: the SCIM token, shown once, in a sheet in place of the buttons, with Copy, and Done to let it go.
    make_sso_token_sheet: function () {
        return $.make('div', { className: 'NB-team-sso-sheet NB-team-sso-token-sheet', role: 'region', 'aria-labelledby': 'NB-team-sso-token-title' }, [
            $.make('div', { className: 'NB-team-sso-sheet-title', id: 'NB-team-sso-token-title' }, gettext('Your SCIM token')),
            this.make_sso_copy_row(null, null, 'scim_token', 'sso-token-copy', { $value: this.$sso_token }),
            $.make('div', { className: 'NB-team-sso-quiet NB-team-sso-under' }, gettext('Copy it into your provider now. You won\'t see it again.')),
            $.make('div', { className: 'NB-team-buttons NB-team-sso-switch-lines' }, [
                this.make_button('NB-team-sso-token-done', gettext('Done'), { color: 'green' }).attr('data-focus', 'sso-token-done')
            ])
        ]);
    },

    // reader_team.js: "Make a token" makes the first one at once; "Make a new token" stops the old one, so it asks.
    ask_sso_scim_token: function () {
        var scim = this.security.read && this.security.read.scim;
        if (!this.sso_changes() || !scim) return;
        if (!scim.on) {
            this.make_sso_scim_token();
            return;
        }
        this.confirming = 'sso_scim_new';
        delete this.errors.sso_scim_token;
        this.focus_after_render = 'sso-scim-token-confirm';
        this.render();
    },

    ask_sso_scim_off: function () {
        var scim = this.security.read && this.security.read.scim;
        if (!this.sso_changes() || !scim || !scim.on) return;
        this.confirming = 'sso_scim_off';
        delete this.errors.sso_scim_off;
        this.focus_after_render = 'sso-scim-off-confirm';
        this.render();
    },

    // reader_team.js: makes the team's SCIM token, or a new one in place of the old. The answer is the whole read
    // with the token beside it, this once (contract, POST /team/sso/scim_token). The token is taken out of the answer
    // before the dialog keeps the read, and goes into its sheet alone.
    make_sso_scim_token: function () {
        var scim = this.security.read && this.security.read.scim;
        if (!this.sso_changes() || !scim || !scim.can_change || scim.refusal || this.busy.sso_scim_token) return;
        var token = null;
        // reader_team.js: the token hint the tab shows as the request goes out, '' with SCIM off.
        var hint_before = scim.on && _.isString(scim.token_hint) ? scim.token_hint : '';
        this.sso_act('sso_scim_token', 'sso/scim_token', {}, {
            focus: scim.on ? 'sso-scim-token-confirm' : 'sso-scim-token',
            focus_success: 'sso-token-copy',
            send: _.bind(function (params, callback, error_callback) {
                this.model.team_action('sso/scim_token', params, function (response) {
                    if (response && _.has(response, 'scim_token')) {
                        token = response.scim_token;
                        delete response.scim_token;
                    }
                    callback(response);
                }, error_callback);
            }, this),
            success: function () {
                this.confirming = null;
                this.show_sso_token(token);
                token = null;
            },
            // reader_team.js: a refusal is the server's own answer, so no token was made and nothing is remembered. A
            // request that got no answer may have made one: the first read the tab keeps after it decides
            // (load_security), against the oldest such hint still waiting.
            failure: function (response) {
                var refused = !!response && (_.isNumber(response.code) ||
                    (!!response.responseJSON && _.isNumber(response.responseJSON.code)));
                if (!refused && !_.isString(this.security_view.token_check)) this.security_view.token_check = hint_before;
            }
        });
    },

    turn_off_sso_scim: function () {
        var scim = this.security.read && this.security.read.scim;
        if (!this.sso_changes() || !scim) return;
        this.sso_act('sso_scim_off', 'sso/scim_off', {}, {
            focus: 'sso-scim-off-confirm',
            focus_success: 'sso-scim-token',
            success: function () {
                this.confirming = null;
                // reader_team.js: with SCIM off no token works, so a token made and not shown is nothing to act on.
                this.security_view.token_missed = false;
                this.security_view.token_check = null;
            }
        });
    },

    // reader_team.js: the one place the SCIM token is kept while its sheet is open: the text of one element, carried
    // from one drawing to the next as the client secret's field is (sso_secret_field). It is emptied and let go
    // (forget_sso_token) on Done, Esc, leaving the tab, closing the dialog, a new token taking its place, and a read
    // the tab keeps that says SCIM is off or has no scim, or leaves the tab unable to change things, where no sheet is
    // drawn (team_security.js token_stays). Any other read or answer redraws the tab around the open sheet.
    // A token whose sheet can't be drawn (the dialog closed, another tab shown, or the tab no longer able to change
    // things) is dropped unseen, and the token's row says a new one was made (token_missed) until a token is shown,
    // SCIM is turned off, or a kept read says SCIM is off or leaves the tab unable to change things.
    show_sso_token: function (token) {
        this.forget_sso_token();
        if (!_.isString(token) || !token) return;
        var drawn = !this.closed && this.active_tab == 'security' && this.sso_changes();
        this.security_view.token_missed = !drawn;
        // reader_team.js: either way the newest token is known now, so a request that got no answer before it
        // (token_check) has nothing left to tell.
        this.security_view.token_check = null;
        if (!drawn) return;
        this.$sso_token = $.make('code', { className: 'NB-team-sso-copy-value NB-team-sso-token', dir: 'ltr' }).text(token);
    },

    forget_sso_token: function () {
        if (this.$sso_token) this.$sso_token.text('');
        this.$sso_token = null;
    },

    close_sso_token: function () {
        this.forget_sso_token();
        this.focus_after_render = 'sso-scim-token';
        this.render();
    },

    // ======================
    // = Reading and saving =
    // ======================

    security_visible: function () {
        return !!this.team && _.some(this.visible_tabs(), function (tab) { return tab.name == 'security'; });
    },

    // reader_team.js: reads the team's single sign-on. A read asked for while one is out is made once that one is
    // in. The server may answer a read from before a change it crosses, and that change's answer is the whole read,
    // so a read is drawn only if no change was out when it was sent, none was sent since, and none is out when it
    // comes back. A read not drawn for that is asked again once no change is out: at once if none is, otherwise when
    // the last change's answer is in (sso_act). That read goes out with no change out, so it is drawn unless another
    // change starts. A failed read keeps what the tab showed, under a notice with Try again.
    load_security: function () {
        if (this.closed || !this.security_visible()) return;
        var security = this.security;
        if (security.loading) {
            security.again = true;
            return;
        }
        security.loading = true;
        security.again = false;
        var sent = security.sent;
        var sent_while_changing = security.out > 0;
        var done = _.bind(function (data, failed) {
            security.loading = false;
            if (this.closed) return;
            if (security.again) {
                this.load_security();
                return;
            }
            var crossed_a_change = false;
            if (!failed && data && data.code == 1 && _.isArray(data.domains)) {
                crossed_a_change = sent_while_changing || sent != security.sent || security.out > 0;
                if (!crossed_a_change) {
                    security.read = data;
                    // reader_team.js: a token request that got no answer (make_sso_scim_token) is decided by the first
                    // read kept after it: another token hint means one was made and not shown (team_security.js
                    // token_made_since). Either way the remembered hint is let go.
                    if (_.isString(this.security_view.token_check)) {
                        if (NEWSBLUR.team_security.token_made_since(this.security_view.token_check, data)) {
                            this.security_view.token_missed = true;
                        }
                        this.security_view.token_check = null;
                    }
                    // reader_team.js: a read holds no token, so an open SCIM token's sheet stays through it unless
                    // the read says SCIM is off or has no scim, or leaves the tab unable to change things, where no
                    // sheet is drawn (team_security.js token_stays). Such a read ends the notice of a token made and
                    // not shown too (show_sso_token).
                    if (!NEWSBLUR.team_security.token_stays(data, this.team.role)) {
                        this.forget_sso_token();
                        this.security_view.token_missed = false;
                    }
                }
                security.error = null;
            } else {
                security.error = this.failure_message(data);
            }
            if (this.security_view.watch) this.watch_sso_test();
            this.render();
            if (crossed_a_change) {
                if (security.out) {
                    security.overlapped = true;
                } else {
                    this.load_security();
                }
            }
        }, this);
        this.model.fetch_team_sso(this.team.id, function (data) { done(data, false); }, function (data) { done(data, true); });
    },

    // reader_team.js: one change to the team's single sign-on, sent as act sends the team's (assetmodel.js
    // team_action, under sso/), whose answer is the whole read. Only the newest change's answer is drawn; when
    // changes were out together, the tab is read again once the last is in. The control pressed is off while its
    // change is out, so the keyboard goes back to options.focus once the answer is drawn, or to options.focus_success
    // after a change that took away the control pressed.
    sso_act: function (key, action, data, options) {
        if (this.busy[key]) return;
        options = options || {};
        var security = this.security;
        var sent = security.sent = security.sent + 1;
        security.out += 1;
        var answered = _.bind(function () {
            security.out -= 1;
            if (security.out > 0 || sent != security.sent) security.overlapped = true;
            if (!security.out && security.overlapped) {
                security.overlapped = false;
                this.load_security();
            }
        }, this);
        this.act(key, action, data, _.extend({}, options, {
            success: function (response) {
                if (sent == security.sent && response && _.isArray(response.domains)) {
                    security.read = response;
                    security.error = null;
                    // reader_team.js: an answer is a read with no token in it (make_sso_scim_token takes the new one
                    // out first), so an open SCIM token's sheet stays through any change's answer unless the read
                    // says SCIM is off or has no scim, or leaves the tab unable to change things, where no sheet is
                    // drawn (team_security.js token_stays). A new token takes the old one's place (show_sso_token).
                    // Such a read ends the notice of a token made and not shown too.
                    if (!NEWSBLUR.team_security.token_stays(response, this.team.role)) {
                        this.forget_sso_token();
                        this.security_view.token_missed = false;
                    }
                }
                if (options.focus_success || options.focus) this.focus_after_render = options.focus_success || options.focus;
                if (options.success) options.success.call(this, response);
                answered();
            },
            failure: function (response) {
                if (options.focus) this.focus_after_render = options.focus;
                if (options.failure) options.failure.call(this, response);
                answered();
            }
        }));
    },

    // reader_team.js: Copy puts the value exactly as the server sent it on the clipboard, or where the clipboard
    // can't be reached, selects it and copies the selection. The SCIM token is in no read, so it is copied from its
    // sheet (show_sso_token).
    copy_sso_value: function ($button) {
        var key = $button.attr('data-copy');
        var value = key == 'scim_token' ? (this.$sso_token ? this.$sso_token.text() : null) :
            NEWSBLUR.team_security.copy_value(this.security.read, key);
        if (value === null) return;
        var $value = $button.closest('.NB-team-sso-copy-row').find('.NB-team-sso-copy-value');
        var copied = _.bind(function () { this.set_status('saved', gettext('Copied')); }, this);
        var select_and_copy = _.bind(function () {
            var worked = false;
            try {
                var range = document.createRange();
                range.selectNodeContents($value[0]);
                var selection = window.getSelection();
                selection.removeAllRanges();
                selection.addRange(range);
                worked = document.execCommand('copy');
            } catch (e) {
                worked = false;
            }
            if (worked) {
                copied();
            } else {
                this.set_status('error', gettext('Select the text and copy it'));
            }
        }, this);
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(value).then(copied, select_and_copy);
        } else {
            select_and_copy();
        }
    },

    // reader_team.js: Esc in the tab closes a question asked in place first, then the SCIM token's sheet, then a
    // setup help sheet, then a saved provider's form, each putting the keyboard back on what opened it.
    security_step_back: function () {
        if (this.active_tab != 'security') return false;
        var confirming = this.confirming || '';
        var openers = {
            sso_provider_remove: 'sso-provider-remove', sso_joining_on: 'sso-joining:on', sso_require_on: 'sso-require:on',
            sso_require_off: 'sso-require:off', sso_scim_new: 'sso-scim-token', sso_scim_off: 'sso-scim-off'
        };
        if (_.has(openers, confirming) || confirming.indexOf('sso_domain_remove:') === 0) {
            this.focus_after_render = openers[confirming] || 'sso-domain-remove:' + confirming.split(':')[1];
            this.confirming = null;
            this.render();
            return true;
        }
        if (this.$sso_token) {
            this.close_sso_token();
            return true;
        }
        if (this.security_view.help) {
            this.close_sso_help();
            return true;
        }
        if (this.security_view.editing) {
            this.cancel_sso_edit();
            return true;
        }
        return false;
    },

    bind_security_events: function (on) {
        var self = this;
        var domain_id = function ($button) { return parseInt($button.attr('data-domain-id'), 10); };
        on('.NB-team-sso-retry', function () {
            this.security.error = null;
            this.render();
            this.load_security();
        });
        on('.NB-team-sso-add', function () { this.add_sso_domain(); });
        on('.NB-team-sso-verify', function ($button) { this.verify_sso_domain(domain_id($button)); });
        on('.NB-team-sso-record-toggle', function ($button) {
            var id = domain_id($button);
            var open = this.security_view.record_open;
            if (open[id]) {
                delete open[id];
            } else {
                open[id] = true;
            }
            this.focus_after_render = 'sso-record:' + id;
            this.render();
        });
        on('.NB-team-sso-domain-remove', function ($button) {
            if (!this.sso_changes()) return;
            var id = domain_id($button);
            this.confirming = 'sso_domain_remove:' + id;
            delete this.errors['sso_remove_domain:' + id];
            this.focus_after_render = 'sso-domain-remove:' + id + '-confirm';
            this.render();
        });
        on('.NB-team-sso-domain-remove-confirm', function ($button) { this.remove_sso_domain(domain_id($button)); });
        on('.NB-team-sso-cancel', function ($button) {
            this.confirming = null;
            this.focus_after_render = $button.attr('data-opener');
            this.render();
        });
        on('.NB-team-sso-copy', function ($button) { this.copy_sso_value($button); });
        on('.NB-team-sso-protocol-cards .NB-pref-field-card', function ($card) {
            if ($card.attr('aria-disabled') == 'true') return;
            this.choose_sso_protocol($card.attr('data-sso-protocol'));
        });
        on('.NB-team-sso-save-oidc', function () { this.save_sso_oidc(); });
        on('.NB-team-sso-save-saml', function () { this.save_sso_saml(); });
        on('.NB-team-sso-replace-secret', function () {
            if (!this.sso_changes()) return;
            this.security_view.replace_secret = true;
            this.focus_after_render = 'sso-secret';
            this.render();
        });
        on('.NB-team-sso-way', function ($button) {
            this.security_view.way = $button.attr('data-way');
            this.focus_after_render = 'sso-way:' + this.security_view.way;
            this.render();
        });
        on('.NB-team-sso-choose-file', function ($button) {
            $button.siblings('.NB-team-sso-file-input').val('').click();
        });
        on('.NB-team-sso-clear-file', function () {
            this.security_view.file = null;
            this.focus_after_render = 'sso-choose-file';
            this.render();
        });
        on('.NB-team-sso-change', function () {
            if (!this.sso_changes()) return;
            var provider = this.security.read.provider;
            this.security_view.editing = true;
            this.focus_after_render = provider && provider.protocol == 'oidc' ? 'sso_issuer' : 'sso-way:' + this.sso_saml_way(provider);
            this.render();
        });
        on('.NB-team-sso-cancel-edit', function () { this.cancel_sso_edit(); });
        on('.NB-team-sso-provider-remove', function () {
            if (!this.sso_changes()) return;
            this.confirming = 'sso_provider_remove';
            delete this.errors.sso_remove;
            this.focus_after_render = 'sso-provider-remove-confirm';
            this.render();
        });
        on('.NB-team-sso-provider-remove-confirm', function () { this.remove_sso_provider(); });
        on('.NB-team-sso-help-link', function ($button) { this.open_sso_help($button.attr('data-help')); });
        on('.NB-team-sso-sheet-close', function () { this.close_sso_help(); });
        on('.NB-team-sso-try', function () { this.try_sso_test(); });
        on('.NB-team-sso-switch .NB-pref-field-card', function ($card) {
            if ($card.attr('aria-disabled') == 'true') return;
            var on_chosen = $card.attr('data-value') == 'on';
            if ($card.attr('data-sso-switch') == 'joining') this.switch_sso_joining(on_chosen);
            else this.switch_sso_require(on_chosen);
        });
        on('.NB-team-sso-joining-confirm', function () { this.send_sso_joining(true); });
        on('.NB-team-sso-require-confirm', function ($button) { this.send_sso_require($button.attr('data-value') == 'on'); });
        on('.NB-team-sso-scim-token', function () { this.ask_sso_scim_token(); });
        on('.NB-team-sso-scim-new-confirm', function () { this.make_sso_scim_token(); });
        on('.NB-team-sso-scim-off', function () { this.ask_sso_scim_off(); });
        on('.NB-team-sso-scim-off-confirm', function () { this.turn_off_sso_scim(); });
        on('.NB-team-sso-token-done', function () { this.close_sso_token(); });
        // reader_team.js: the session length's words follow the number as it is typed. Enter saves it, Esc puts
        // back what is saved, and leaving the field saves it as the team's name saves (save_after_blur).
        this.$modal.on('input', '.NB-team-sso-days-input', function () {
            self.update_sso_days_words($(this));
        });
        this.$modal.on('keydown', '.NB-team-sso-days-input', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                self.save_sso_days(true);
            } else if (e.which == 27) {
                e.preventDefault();
                e.stopPropagation();
                $(this).val($(this).attr('data-saved'));
                delete self.drafts.sso_days;
                delete self.errors.sso_days;
                self.focus_after_render = 'sso-days';
                self.render();
            }
        });
        this.$modal.on('blur', '.NB-team-sso-days-input', function () {
            if (!self.rendering) self.save_after_blur(function () { this.save_sso_days(false); });
        });
        this.$modal.on('change', '.NB-team-sso-file-input', function () {
            self.choose_sso_file(this.files && this.files[0]);
        });
        this.$modal.on('change', '.NB-team-sso-subject-input', function () {
            self.security_view.subject = $(this).val();
            self.focus_after_render = 'sso-subject:' + self.security_view.subject;
            self.render();
        });
        // reader_team.js: Enter in "Add a domain" adds it, and in a provider form's one line fields saves the form.
        this.$modal.on('keydown', '.NB-team-sso-add-input, .NB-team-sso-form-row input.NB-team-sso-input', function (e) {
            if (e.which != 13) return;
            e.preventDefault();
            if ($(this).hasClass('NB-team-sso-add-input')) self.add_sso_domain();
            else if ($(this).closest('.NB-team-sso-oidc-form').length) self.save_sso_oidc();
            else self.save_sso_saml();
        });
    },

    // =================
    // = Activity tab  =
    // =================

    // reader_team.js: the owner and managers see the whole log. A member sees the bulk marks of the sites they see,
    // from the last 7 days, each of which anyone on the team can undo (apps/team/views.py activity), with a line
    // saying so, and the changes to the notification rules of the folders they get and the sites they see.
    make_activity_tab: function () {
        var activity = this.activity;
        var full = NEWSBLUR.ReaderTeam.team_sections(this.team).full_activity;
        var rows;
        if (activity.error && !activity.entries.length) {
            rows = [$.make('div', { className: 'NB-team-activity-empty' }, [
                $.make('div', { className: 'NB-team-error', role: 'alert' }).text(activity.error),
                this.make_button('NB-team-activity-retry', gettext('Try again'))
            ])];
        } else if (!activity.entries.length) {
            rows = [$.make('div', { className: 'NB-team-activity-empty' }, activity.loading || activity.stale ?
                [$.make('div', { className: 'NB-modal-loading NB-active' })] :
                full ? gettext('Nothing has happened on the team yet.') :
                    gettext('Nobody has changed the notifications of the folders you get, and nobody has marked the team\'s sites read or unread all at once in the last 7 days.'))];
        } else {
            rows = _.map(activity.entries, this.make_activity_entry, this);
            if (activity.has_more || activity.error) {
                rows.push($.make('div', { className: 'NB-team-activity-more' }, _.compact([
                    activity.error && $.make('div', { className: 'NB-team-error', role: 'alert' }).text(activity.error),
                    this.make_button('NB-team-activity-next', activity.loading ? gettext('Loading...') : gettext('Show more'), { disabled: activity.loading })
                ])));
            }
        }
        if (activity.reorganize_outcome) rows.unshift(this.make_reorganize_outcome(activity.reorganize_outcome));
        if (!full) {
            rows.unshift($.make('div', { className: 'NB-team-list-intro NB-team-activity-intro' }, [
                $.make('div', { className: 'NB-team-list-intro-text', dir: 'auto' },
                    gettext('Changes to the notifications of the folders you get, and of their sites, show here. When a teammate marks the team\'s sites read or unread all at once, or a group of the team\'s stories read, it shows here for 7 days, and anyone on the team can undo it.'))
            ]));
        }
        return [this.make_group(gettext('Activity'), rows)];
    },

    make_activity_entry: function (entry) {
        var sentence = NEWSBLUR.ReaderTeam.activity_message(entry, this.team.members, this.team.role);
        var date = NEWSBLUR.ReaderTeam.parse_date(entry.date);
        var undo_key = NEWSBLUR.team_read_status.undo_entry(entry) ? 'undo:' + entry.details.undo_id : null;
        if (NEWSBLUR.ReaderTeam.reorganize_undo_entry(entry)) undo_key = 'reorganize:' + entry.details.reorganization_id;
        var $error = undo_key && this.confirming != undo_key && this.make_error(undo_key);
        var wraps = undo_key && (this.confirming == undo_key || $error);
        return $.make('div', { className: 'NB-team-activity-entry' + (wraps ? ' NB-team-activity-wraps' : '') }, _.compact([
            $.make('div', { className: 'NB-team-activity-text' },
                this.make_sentence(sentence.message, sentence.values,
                    ['actor', 'username', 'email', 'name', 'old_name', 'folder', 'old_folder', 'parent', 'site', 'title', 'usernames',
                        'maker', 'applier', 'place', 'required_by'])),
            this.confirming != undo_key && this.make_activity_undo(entry, undo_key),
            $.make('time', { className: 'NB-team-activity-date', datetime: date ? date.toISOString() : '' }).text(this.format_moment(date)),
            this.confirming == undo_key && this.make_activity_undo(entry, undo_key),
            $error
        ]));
    },

    // reader_team.js: a bulk read or unread of team sites the server still keeps an undo record for (apps/team/views.py
    // activity undoable) offers Undo, asked in place as the Members tab asks before removing a teammate. The server
    // decides who may undo it and says why not.
    make_activity_undo: function (entry, undo_key) {
        if (NEWSBLUR.ReaderTeam.reorganize_undo_entry(entry)) return this.make_reorganize_undo(entry, undo_key);
        if (!NEWSBLUR.team_read_status.activity_offers_undo(entry)) return null;
        var undo_id = entry.details.undo_id;
        if (this.confirming == undo_key) {
            var question = NEWSBLUR.ReaderTeam.activity_undo_question(entry);
            return $.make('div', { className: 'NB-team-activity-undo NB-team-activity-undo-asking' }, [
                this.make_confirm(question, 'NB-team-undo-confirm', gettext('Undo'), undo_key, { 'data-undo-id': undo_id })
            ]);
        }
        return $.make('div', { className: 'NB-team-activity-undo' }, [
            this.make_button('NB-team-undo', gettext('Undo'), { disabled: this.busy[undo_key] }).attr('data-undo-id', undo_id)
        ]);
    },

    // reader_team.js: Undo from the Activity tab (apps/team/views.py undo_mark_read). The log is read again either
    // way, so the entry stops offering Undo and the entry saying it was undone appears; a refusal shows the server's
    // message under the entry.
    undo_mark_read: function (undo_id) {
        var key = 'undo:' + undo_id;
        this.act(key, 'undo_mark_read', { undo_id: undo_id }, {
            // reader_team.js: sent through the Undo request, which ends in a failure whatever way it fails, so an
            // answer that isn't the server's never reads as undone (assetmodel.js undo_team_mark_read).
            send: _.bind(this.model.undo_team_mark_read, this.model),
            saved_message: gettext('Undone'),
            success: function (response) {
                this.confirming = null;
                if (NEWSBLUR.reader && NEWSBLUR.reader.after_team_undo) NEWSBLUR.reader.after_team_undo(response);
                this.load_activity(1);
            },
            failure: function () {
                this.confirming = null;
                this.load_activity(1);
            }
        });
    },

    // reader_team.js: Undo of the team's reorganization with AI, on the one entry the server says can be undone
    // (reorganize_undo_offered), with its last day, asked first in the Organize sites dialog's words
    // (common/team_reorganize.js undo_question).
    make_reorganize_undo: function (entry, undo_key) {
        if (!NEWSBLUR.ReaderTeam.reorganize_undo_offered(entry, this.team)) return null;
        var reorganization_id = entry.details.reorganization_id;
        if (this.confirming == undo_key) {
            var question = NEWSBLUR.team_reorganize.undo_question(this.team.name);
            return $.make('div', { className: 'NB-team-activity-undo NB-team-activity-undo-asking' }, [
                this.make_confirm(question.title + ' ' + question.text, 'NB-team-reorganize-undo-confirm', gettext('Undo'), undo_key,
                    { 'data-reorganization-id': reorganization_id })
            ]);
        }
        var until = NEWSBLUR.ReaderTeam.reorganize_undo_until(entry);
        return $.make('div', { className: 'NB-team-activity-undo NB-team-activity-undo-reorganize' }, _.compact([
            this.make_button('NB-team-undo NB-team-reorganize-undo', gettext('Undo'), { disabled: this.busy[undo_key] })
                .attr('data-reorganization-id', reorganization_id),
            until && $.make('div', { className: 'NB-team-activity-undo-until' })
                .text(interpolate(gettext('You or any manager can undo this until %(date)s.'), { date: this.format_moment(until) }, true))
        ]));
    },

    // reader_team.js: Undo of the team's reorganization from the Activity tab (POST /team/undo_reorganize, named by
    // the entry's reorganization_id). Its answer shows at the top of the tab, in the words the Organize sites dialog's
    // undone screen uses. The log is read again either way, so Undo moves to the entry that can now be undone, if
    // any; a refusal shows the server's message under the entry.
    undo_reorganize: function (reorganization_id) {
        var key = 'reorganize:' + reorganization_id;
        this.activity.reorganize_outcome = null;
        this.act(key, 'undo_reorganize', { reorganization_id: reorganization_id }, {
            saved_message: gettext('Undone'),
            success: function (response) {
                this.confirming = null;
                this.activity.reorganize_outcome = _.pick(response || {}, 'put_back', 'replaced', 'left', 'left_items', 'renamed');
                this.load_activity(1);
            },
            failure: function () {
                this.confirming = null;
                this.load_activity(1);
            }
        });
    },

    // reader_team.js: what an undo of the team's reorganization answered: what went back, how much of that went back
    // over a teammate's later change, what was left and why, and the folders that came back under a numbered title.
    make_reorganize_outcome: function (outcome) {
        var shared = NEWSBLUR.team_reorganize;
        var lines = _.filter(shared.undo_lines(outcome), function (line) { return line[1] > 0 && line[2]; });
        var renamed = _.isArray(outcome.renamed) ? outcome.renamed : [];
        return $.make('div', { className: 'NB-team-activity-outcome', role: 'status' }, [
            $.make('div', { className: 'NB-team-activity-outcome-title' }, gettext('Reorganization undone')),
            $.make('ul', { className: 'NB-team-activity-outcome-lines' }, _.map(lines, function (line) {
                return $.make('li').text(interpolate(line[2], { count: line[1] }, true));
            }).concat(_.map(renamed, _.bind(function (folder) {
                return $.make('li', this.make_sentence(shared.renamed_sentence(), { title: (folder && folder.title) || '' }, ['title']));
            }, this))))
        ]);
    },

    load_activity: function (page) {
        if (this.activity.loading) return;
        this.activity.loading = true;
        this.activity.error = null;
        if (page == 1) this.activity.stale = false;
        this.render();
        this.model.fetch_team_activity(this.team.id, page, _.bind(function (data) {
            this.activity.loading = false;
            this.activity.page = page;
            this.activity.entries = page == 1 ? data.activities : this.activity.entries.concat(data.activities);
            this.activity.has_more = data.has_more;
            this.render();
        }, this), _.bind(function (data) {
            this.activity.loading = false;
            this.activity.error = this.failure_message(data);
            this.render();
        }, this));
    },

    // ===============
    // = Billing tab =
    // ===============

    // reader_team.js: the owner's billing, from team.billing (apps/team/client_billing.py owner_billing): the plan and
    // its rates this month and how it is paid, the teammates who read a story this month and last, and the control
    // for the team's maximum size. A comp shows that it is free and none of the money. Managers and members have no
    // Billing tab (tabs); the server sends them no billing.
    make_billing_tab: function () {
        var state = NEWSBLUR.ReaderTeam.billing_state(this.team);
        if (state.kind != 'owner') return [];
        var billing = this.team.billing;
        return [
            this.make_billing_plan_group(state, billing),
            this.make_billing_months_group(state, billing),
            this.team.can_change_seat_limit && this.make_seat_limit_group(state, billing)
        ];
    },

    make_billing_plan_group: function (state, billing) {
        var plan_name = NEWSBLUR.ReaderTeam.plan_name(state.plan);
        var rows = [];
        if (state.ended) {
            rows.push(this.make_row('NB-team-billing-plan', gettext('Plan'), null, this.make_value(plan_name,
                state.paid_through ? interpolate(gettext('Ended on %(date)s'), { date: this.format_day(state.paid_through) }, true) : gettext('Ended'))));
            rows.push(this.make_row('NB-team-billing-renew', gettext('Bring it back'),
                gettext('Paying for the plan again brings the team straight back, with everyone on it.'),
                this.make_button('NB-team-open-upgrade', gettext('Renew the plan'), { color: 'green' })));
            return this.make_group(gettext('Plan'), rows);
        }
        if (state.provider == 'comp') {
            rows.push(this.make_row('NB-team-billing-plan', gettext('Plan'), null, this.make_value(plan_name,
                gettext('NewsBlur comps this team, so there\'s nothing to pay.'))));
            return this.make_group(gettext('Plan'), rows);
        }

        // reader_team.js: the plan's rates in force for the team this month, in the server's words.
        var rates = billing.rates && billing.rates[state.plan];
        rows.push(this.make_row('NB-team-billing-plan', gettext('Plan'), null, this.make_value(plan_name, rates && rates.message)));
        var manage = _.contains(state.actions, 'manage_stripe') && this.make_button('NB-team-manage-stripe', gettext('Invoices and card'));
        rows.push(this.make_row('NB-team-billing-provider', gettext('Payment'), null, _.compact([
            this.make_value(state.provider == 'stripe' ? gettext('Card, through Stripe') : gettext('Not billed yet')),
            manage && $.make('div', { className: 'NB-team-buttons' }, [manage])
        ])));
        var payment = billing.last_payment;
        if (payment) {
            rows.push(this.make_row('NB-team-billing-last-payment', gettext('Last payment'), null, _.compact([
                this.make_value(interpolate(gettext('%(amount)s on %(date)s'), {
                    amount: this.format_money(payment.cents, billing.currency),
                    date: this.format_day(NEWSBLUR.ReaderTeam.unix_date(payment.date))
                }, true)),
                payment.payment_id && $.make('div', { className: 'NB-team-link-actions' }, [
                    $.make('a', {
                        className: 'NB-team-link-button NB-team-invoice',
                        href: '/profile/invoice/' + payment.payment_id + '/',
                        target: '_blank',
                        rel: 'noopener'
                    }, gettext('Invoice'))
                ])
            ])));
        }
        if (state.paid_through) {
            rows.push(this.make_row('NB-team-billing-paid', gettext('Paid through'), null, this.make_value(this.format_day(state.paid_through))));
        }
        if (state.pending) {
            var change = interpolate(gettext('Moves to %(plan)s on %(date)s'), {
                plan: NEWSBLUR.ReaderTeam.plan_name(state.pending.plan),
                date: this.format_day(state.paid_through)
            }, true);
            rows.push(this.make_row('NB-team-billing-pending', gettext('Coming up'), null, this.make_value(change,
                state.pending.ends_team ? gettext('The team ends that day, and everyone on it goes back to their own plan.') : gettext('The team keeps its current plan until then.'))));
        }
        // reader_team.js: newer rates the owner was emailed about, while the month they start in is still to come.
        if (billing.next_rates) {
            rows.push(this.make_row('NB-team-billing-next-rates', gettext('New rates'), null, this.make_value(
                interpolate(gettext('From %(month)s'), { month: this.format_month(billing.next_rates.month) }, true),
                billing.next_rates.message)));
        }
        // reader_team.js: who agreed to the rates at checkout, and when.
        var agreed = billing.agreed;
        if (agreed) {
            rows.push(this.make_row('NB-team-billing-agreed', gettext('Rates agreed'), null, this.make_value(
                this.make_sentence(gettext('%(username)s agreed on %(date)s'), {
                    username: agreed.username,
                    date: this.format_day(NEWSBLUR.ReaderTeam.unix_date(agreed.date))
                }, ['username']),
                interpolate(ngettext('For %(plan)s, at a maximum size of %(count)s person', 'For %(plan)s, at a maximum size of %(count)s people', agreed.seat_limit), {
                    plan: NEWSBLUR.ReaderTeam.plan_name(agreed.plan), count: agreed.seat_limit
                }, true))));
        }
        if (_.contains(state.actions, 'change_plan')) {
            rows.push(this.make_row('NB-team-billing-change', gettext('Change plan'),
                gettext('Switch between Premium Team and Premium Team Enterprise, or move to a plan of your own.'),
                this.make_button('NB-team-open-upgrade', gettext('Change plan'))));
        }
        return this.make_group(gettext('Plan'), rows);
    },

    // reader_team.js: the teammates other than the owner who read a story this month, with what each costs if they
    // stay on the team until the month ends, and last month's bill for them. The server rounds the month's total
    // down to whole dollars, which it says in its sentence; each teammate's share is shown as it is. A comp lists who
    // read, with no money.
    make_billing_months_group: function (state, billing) {
        var comp = state.provider == 'comp';
        var rows = [];
        var readers = billing.active_teammates || [];
        if (!state.ended && (billing.so_far_message || readers.length)) {
            rows.push(this.make_row('NB-team-billing-month', this.format_month(billing.month), gettext('This month, so far'), _.compact([
                billing.so_far_message && $.make('div', { className: 'NB-team-text NB-team-billing-sentence' }).text(billing.so_far_message),
                readers.length && $.make('div', { className: 'NB-team-billing-readers' }, _.map(readers, function (reader) {
                    return this.make_billing_reader(reader, comp ? null : this.format_money(reader.cents, billing.currency));
                }, this)),
                !comp && readers.length && this.make_billing_total(billing)
            ])));
        }
        var last = billing.last_month;
        if (last && !comp) {
            var status;
            if (last.status == 'billed') {
                status = interpolate(gettext('%(amount)s, billed on %(date)s'), {
                    amount: this.format_money(last.billed_cents, billing.currency),
                    date: this.format_day(NEWSBLUR.ReaderTeam.unix_date(last.billed_date))
                }, true);
            } else if (last.status == 'open') {
                status = interpolate(gettext('%(amount)s, being billed now'), { amount: this.format_money(last.teammates_cents, billing.currency) }, true);
            } else if (last.status == 'billed_nothing') {
                status = gettext('Nothing billed');
            } else {
                // reader_team.js: a month Stripe never billed, or one whose payment was taken back, wasn't charged.
                status = gettext('Not charged');
            }
            rows.push(this.make_row('NB-team-billing-last-month', this.format_month(last.month), gettext('Last month'),
                this.make_value(status, last.message)));
        }
        if (!rows.length) return null;
        return this.make_group(gettext('Teammates who read'), rows);
    },

    make_billing_reader: function (reader, amount) {
        var member = _.find(this.team.members, function (member) { return member.user_id == reader.user_id; });
        return $.make('div', { className: 'NB-team-billing-reader' }, _.compact([
            this.make_avatar(member || { username: reader.username }),
            $.make('div', { className: 'NB-team-billing-reader-names' }, [
                this.make_text('NB-team-billing-reader-name', reader.username),
                $.make('div', { className: 'NB-team-billing-reader-detail' }, interpolate(gettext('First read on %(date)s'), {
                    date: this.format_short_day(NEWSBLUR.ReaderTeam.unix_date(reader.first_read_date))
                }, true))
            ]),
            amount && $.make('div', { className: 'NB-team-billing-amount' }, amount)
        ]));
    },

    make_billing_total: function (billing) {
        var rounded = billing.teammates_so_far_rounded_cents;
        var sum = billing.teammates_so_far_cents;
        return $.make('div', { className: 'NB-team-billing-reader NB-team-billing-total' }, [
            $.make('div', { className: 'NB-team-billing-reader-names' }, _.compact([
                $.make('div', { className: 'NB-team-billing-reader-name' }, gettext('So far')),
                rounded != sum && $.make('div', { className: 'NB-team-billing-reader-detail' }, interpolate(gettext('%(amount)s before rounding down to whole dollars'), {
                    amount: this.format_money(sum, billing.currency)
                }, true))
            ])),
            $.make('div', { className: 'NB-team-billing-amount' }, this.format_money(rounded, billing.currency))
        ]);
    },

    // reader_team.js: the control for the team's maximum size, the owner's alone (apps/team/views.py seat_limit). Save
    // sends what was typed and the server checks it; a refusal shows under the field in the server's words, and the
    // team keeps the size it had. As the owner types, the line under it says the most a month would cost at that
    // size (seat_limit_most).
    make_seat_limit_group: function (state, billing) {
        var team = this.team;
        var typed = _.has(this.drafts, 'seat_limit') && this.drafts.seat_limit !== null ? this.drafts.seat_limit : String(team.seat_limit);
        var most = NEWSBLUR.ReaderTeam.seat_limit_most(team, typed, document.documentElement.lang || 'en');
        return this.make_group(gettext('Team size'), [
            this.make_row('NB-team-seat-limit', gettext('Maximum team size'),
                gettext('The most people who may be on the team, you included. Invites past it are refused until you raise it.'), _.compact([
                    $.make('div', { className: 'NB-team-inline' }, [
                        $.make('input', {
                            type: 'number',
                            min: 1,
                            max: team.max_seat_limit || null,
                            step: 1,
                            inputmode: 'numeric',
                            className: 'NB-team-input NB-team-seat-limit-input',
                            'data-draft': 'seat_limit',
                            'data-saved': team.seat_limit,
                            'data-focus': 'seat_limit',
                            'aria-label': gettext('Maximum team size'),
                            value: team.seat_limit
                        }),
                        this.make_button('NB-team-save-seat-limit', this.busy.seat_limit ? gettext('Saving...') : gettext('Save'), {
                            color: 'green', disabled: this.busy.seat_limit || !this.seat_limit_changed(typed)
                        })
                    ]),
                    $.make('div', { className: 'NB-team-value-detail NB-team-seat-limit-used' },
                        interpolate(ngettext('%(count)s person is on the team now.', '%(count)s people are on the team now.', team.seats_used), { count: team.seats_used }, true)),
                    $.make('div', {
                        className: 'NB-team-text NB-team-seat-limit-most' + (most && most.too_large ? ' NB-team-too-large' : ''),
                        'aria-live': 'polite'
                    }).text(most ? most.message : ''),
                    this.make_error('seat_limit')
                ]))
        ]);
    },

    // reader_team.js: whether what is typed in the size field is something to send: anything but nothing or the
    // size the team has. What isn't a whole number of at least 1 is sent too, for the server to say so.
    seat_limit_changed: function (typed) {
        typed = String(typed || '').trim();
        if (!typed) return false;
        // reader_team.js: above the largest size the server takes, Save stays off and seat_limit_most says why.
        var check = NEWSBLUR.team_plans.check_size(typed, this.team.max_seat_limit);
        if (check.too_large) return false;
        return !(check.size && check.size == this.team.seat_limit);
    },

    // ===============
    // = No team yet =
    // ===============

    make_none_tab: function () {
        var notice = this.left_team ?
            interpolate(gettext('You left %(team)s. Your account is back on its own plan.'), { team: this.left_team }, true) :
            this.notice;
        // reader_team.js: what each team plan costs, in the server's words, at the rates sold now (templates/base.html
        // team_rates).
        var rates = NEWSBLUR.Globals.team_rates;
        var costs = rates ? _.compact(_.map(NEWSBLUR.team_plans.TEAM_PLANS, function (plan) {
            return rates[plan] && this.make_value(NEWSBLUR.ReaderTeam.plan_name(plan), rates[plan].message);
        }, this)) : [];
        return [
            notice && this.make_notice(this.left_team ? 'info' : 'warning', [$.make('div', { className: 'NB-team-notice-text' }).text(notice)]),
            this.make_group(gettext('Premium Team'), [
                this.make_row('NB-team-about', gettext('What a team is'), null, $.make('div', { className: 'NB-team-text' },
                    gettext('Your team\'s NewsBlur accounts on one bill, at a size you choose. Everyone keeps their own account, with their own sites and folders.'))),
                this.make_row('NB-team-about', gettext('What everyone gets'), null, $.make('div', { className: 'NB-team-text' },
                    gettext('Premium Pro, shared by the whole team: 10,000 sites and 10 hours of Listen a week between you.'))),
                this.make_row('NB-team-about', gettext('What it costs'), null, costs.concat([
                    $.make('div', { className: 'NB-team-text' },
                        gettext('A teammate who reads nothing in a month costs nothing that month. The person who starts the team pays, and nobody else does.')),
                    $.make('div', { className: 'NB-team-buttons' }, [
                        this.make_button('NB-team-open-upgrade', gettext('Start a team'), { color: 'green' })
                    ])
                ])),
                this.make_row('NB-team-about', gettext('Joining a team?'), null, $.make('div', { className: 'NB-team-text' },
                    gettext('Open the invite email or the join link a teammate sent you.')))
            ])
        ];
    },

    // ===========
    // = Actions =
    // ===========

    failure_message: function (data) {
        if (data && _.isString(data.message) && data.message && !data.status_code) return data.message;
        if (data && data.responseJSON && data.responseJSON.message) return data.responseJSON.message;
        return gettext('That didn\'t go through. Check your connection and try again.');
    },

    // reader_team.js: sends one change and draws the dialog again from the team the server answers with. key
    // names the control, which shows its own error and stays disabled while its change is out. Two controls can
    // have changes out at once, and their answers can come back in either order, so only the answer to the
    // newest change is drawn, and once every change is in the team is read again (settle_changes). options.send
    // sends a change through a request of its own in place of assetmodel.js team_action.
    act: function (key, action, data, options) {
        options = options || {};
        if (this.busy[key]) return;
        this.busy[key] = true;
        delete this.errors[key];
        this.set_status('saving', options.saving_message);
        this.render();

        var sent = this.changes_sent = (this.changes_sent || 0) + 1;
        this.changes_out = (this.changes_out || 0) + 1;
        if (this.changes_out > 1) this.changes_overlapped = true;

        var params = _.extend(this.team ? { team_id: this.team.id } : {}, data);
        var send = options.send || _.bind(this.model.team_action, this.model, action);
        send(params, _.bind(function (response) {
            delete this.busy[key];
            this.changes_out -= 1;
            if (response && _.isNumber(response.code) && response.code < 0) {
                this.fail(key, response, options);
                this.settle_changes();
                return;
            }
            if (response && _.has(response, 'team') && sent == this.changes_sent) this.team = response.team;
            this.activity.stale = true;
            if (options.success) options.success.call(this, response);
            this.set_status('saved', options.saved_message);
            this.render();
            this.settle_changes();
        }, this), _.bind(function (response) {
            delete this.busy[key];
            this.changes_out -= 1;
            this.fail(key, response, options);
            this.settle_changes();
        }, this));
    },

    // reader_team.js: after changes that were out together, neither answer is sure to hold the other's change,
    // so the team is read once more when the last of them is in. A change sent while that read is out may not
    // be in it, so the read is thrown away and made again once that change is in, whether it went through or
    // not. A failed read leaves the dialog as it is.
    settle_changes: function () {
        if (this.changes_out || !this.changes_overlapped) return;
        this.changes_overlapped = false;
        var read = this.changes_sent;
        this.model.fetch_team(_.bind(function (data) {
            if (read != this.changes_sent) {
                this.changes_overlapped = true;
                this.settle_changes();
                return;
            }
            this.take_team(data.team);
        }, this), function () {});
    },

    // reader_team.js: the team as the server reads it now. The folders are read again by folders_changed; when the
    // viewer may now edit the team's folders and couldn't before, or the other way round, Coverage says so too, so
    // it is read again when it shows, as it is whenever it is next shown (switch_to_tab). Whatever is typed stays
    // (capture_drafts).
    take_team: function (team) {
        var before = this.team;
        this.team = team;
        if (before && team && before.can_edit_folders !== team.can_edit_folders) this.coverage_heard();
        this.render();
    },

    // reader_team.js: render() reads every draft back out of its field, so a draft that was sent is let go at
    // the field. When sent is given, the draft is kept if the field no longer holds it: what was typed while
    // the change was out stays.
    forget_draft: function (name, sent) {
        var $field = $('[data-draft="' + name + '"]', this.$modal);
        if ($field.length && !_.isUndefined(sent) && $.trim($field.val()) != sent) return;
        $field.removeAttr('data-draft');
        delete this.drafts[name];
    },

    fail: function (key, response, options) {
        var message = this.failure_message(response);
        if (response && response.invalid_emails && response.invalid_emails.length) {
            message = interpolate(gettext('%(message)s These don\'t look like addresses: %(emails)s'), {
                message: message, emails: response.invalid_emails.join(', ')
            }, true);
        }
        this.errors[key] = message;
        if (options.failure) options.failure.call(this, response);
        this.set_status('error');
        this.render();
    },

    save_name: function (force) {
        var $input = $('.NB-team-name-input', this.$modal);
        if (!$input.length || !this.team) return;
        var name = $.trim($input.val());
        if (!force && name == this.team.name) {
            delete this.errors.name;
            return;
        }
        if (!name) {
            this.errors.name = gettext('Give the team a name.');
            this.set_status('error');
            this.render();
            return;
        }
        this.act('name', 'rename', { name: name }, {
            success: function () { this.drafts.team_name = null; }
        });
    },

    change_role: function (user_id, role) {
        var member = _.find(this.team.members, function (member) { return member.user_id == user_id; });
        if (!member || member.role == role) return;
        var key = 'role:' + user_id;
        this.pending_roles[user_id] = role;
        this.act(key, 'change_role', { user_id: user_id, role: role }, {
            success: function () { delete this.pending_roles[user_id]; },
            failure: function () { delete this.pending_roles[user_id]; }
        });
    },

    // reader_team.js: the owner or a manager lets members edit the team's folders, or stops them
    // (apps/team/views.py members_edit_folders). The card picked shows at once; a refusal or no answer puts the
    // saved choice back with the reason under the cards, and picking again sends it again. The server tells every
    // teammate to reload their feed list, whose menus then follow (reader.js reload:).
    set_members_edit_folders: function (allowed) {
        var setting = NEWSBLUR.ReaderTeam.members_edit_setting(this.team, this.pending_members_edit);
        var key = 'members_edit_folders';
        if (!setting || !setting.can_change || this.busy[key] || setting.allowed == allowed) return;
        this.pending_members_edit = allowed;
        this.act(key, 'members_edit_folders', { allowed: allowed }, {
            success: function () { this.pending_members_edit = null; },
            failure: function () { this.pending_members_edit = null; }
        });
    },

    send_invites: function () {
        var emails = $.trim($('.NB-team-invite-emails', this.$modal).val());
        if (!emails) {
            this.errors.invite = gettext('Add at least one email address.');
            this.render();
            $('.NB-team-invite-emails', this.$modal).focus();
            return;
        }
        var count = _.compact(emails.split(/[\s,;]+/)).length;
        var role = NEWSBLUR.ReaderTeam.team_sections(this.team).invite_managers ? this.invite_role : 'member';
        this.act('invite', 'invite', { emails: emails, role: role }, {
            saving_message: gettext('Sending...'),
            saved_message: ngettext('Invite sent', 'Invites sent', count),
            success: function () { this.forget_draft('invite_emails', emails); }
        });
    },

    leave_team: function () {
        var name = this.team.name;
        this.act('leave', 'leave', {}, {
            saved_message: gettext('You left the team'),
            success: function () {
                this.team = null;
                this.confirming = null;
                this.left_team = name;
                // reader_team.js: the account's plan changed under the reader, which loads again as the
                // dialog closes to show it.
                this.reload_on_close = true;
            }
        });
    },

    // reader_team.js: a comp is taken over here (apps/team/views.py accept_transfer). A paid team is taken over by
    // buying its plan, so Accept and pay goes to the checkout with the rate version and the size the request gives
    // (apps/team/client_billing.py transfer_terms), outside the half hour before a 1st. Pressing it is the agreement
    // to the rates the request states. A refusal from either comes back in the server's words.
    accept_transfer: function () {
        var transfer = this.team && this.team.transfer;
        if (!transfer || this.busy.transfer) return;
        if (NEWSBLUR.team_plans.transfer_is_free(transfer)) {
            this.act('transfer', 'accept_transfer', {}, { saved_message: gettext('The team is yours') });
            return;
        }
        if (NEWSBLUR.team_plans.month_turning(NEWSBLUR.Globals.team_month_turning, Date.now() / 1000)) return;
        var request = NEWSBLUR.team_plans.checkout_request(transfer.plan, transfer.rate_version, transfer.seat_limit);
        this.busy.transfer = true;
        this.render();
        $('.NB-team-transfer-accept', this.$modal).text(gettext('Loading checkout...'));
        $.redirectPost(request.url, request.data);
    },

    // reader_team.js: the owner sets the team's maximum size (apps/team/views.py seat_limit). The team in the
    // dialog changes only to the one the server answers with; a refusal leaves it as it was, with what was typed
    // still in the field and the server's reason under it.
    save_seat_limit: function () {
        var $input = $('.NB-team-seat-limit-input', this.$modal);
        if (!$input.length || !this.team) return;
        var typed = String($input.val() || '').trim();
        if (!this.seat_limit_changed(typed)) return;
        this.act('seat_limit', 'seat_limit', { seat_limit: typed }, {
            success: function () { this.forget_draft('seat_limit', typed); }
        });
    },

    // reader_team.js: the most a month would cost and Save follow what is typed, drawn in place so the cursor stays.
    update_seat_limit_control: function () {
        var $input = $('.NB-team-seat-limit-input', this.$modal);
        if (!$input.length || !this.team) return;
        var typed = $input.val();
        var most = NEWSBLUR.ReaderTeam.seat_limit_most(this.team, typed, document.documentElement.lang || 'en');
        $('.NB-team-seat-limit-most', this.$modal).text(most ? most.message : '').toggleClass('NB-team-too-large', !!(most && most.too_large));
        $('.NB-team-save-seat-limit', this.$modal).prop('disabled', !!this.busy.seat_limit || !this.seat_limit_changed(typed));
        if (this.errors.seat_limit) {
            delete this.errors.seat_limit;
            $('.NB-team-seat-limit .NB-team-error', this.$modal).remove();
        }
    },

    // reader_team.js: plans are bought and switched in the upgrade dialog (reader_premium_upgrade.js).
    open_upgrade: function () {
        this.close(function () {
            NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'team' });
        });
    },

    copy_join_link: function () {
        var $input = $('.NB-team-join-url', this.$modal);
        var copied = _.bind(function () { this.set_status('saved', gettext('Link copied')); }, this);
        var select_and_copy = _.bind(function () {
            $input.focus().select();
            var worked = false;
            try {
                worked = document.execCommand('copy');
            } catch (e) {
                worked = false;
            }
            if (worked) {
                copied();
            } else {
                this.set_status('error', gettext('Select the link and copy it'));
            }
        }, this);
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText($input.val()).then(copied, select_and_copy);
        } else {
            select_and_copy();
        }
    },

    switch_to_tab: function (name) {
        // reader_team.js: the Folders tab, pressed while a folder's settings are open in it, goes back to its list.
        if (name == 'folders' && this.active_tab == 'folders' && this.folder_view) {
            this.show_folder_list();
            return;
        }
        if (this.active_tab == 'coverage' && name != 'coverage') this.coverage_view.scroll = $('.NB-tab.NB-active', this.$modal).scrollTop();
        // reader_team.js: a signing secret is shown once, so leaving the tab it shows in closes it for good.
        if (name != 'notifications' && this.channel_view.sheet && this.channel_view.sheet.kind == 'secret') this.channel_view.sheet = null;
        this.active_tab = name;
        this.folder_notice = null;
        NEWSBLUR.utils.hide_tip();
        this.switch_tab(name);
        this.show_active_tab();
        if (name == 'activity' && this.activity.stale) this.load_activity(1);
        if (name == 'folders' && this.folders.stale) this.load_folders();
        // reader_team.js: the Folders list says what each folder's team notifications send, from their rules.
        if (name == 'folders' && !this.notify.listing) this.load_notifications();
        // reader_team.js: Coverage is read again whenever it is shown, so what teammates read since it was last
        // drawn is in it.
        if (name == 'coverage') this.load_coverage();
        // reader_team.js: Notifications too, so the checkup shows each teammate's phones and browsers as they are now.
        if (name == 'notifications') this.load_notifications();
        // reader_team.js: Digests & reports refreshes branding, digests, briefings, weekly report, and folder publishing.
        if (name == 'digests') this.load_team_digests_tab();
        // reader_team.js: Security too. Leaving it stops the test sign in's timer, which its next read starts again
        // while the test is still out (watch_sso_test).
        if (name == 'security') {
            this.load_security();
        } else if (this.sso_test_timer) {
            clearTimeout(this.sso_test_timer);
            this.sso_test_timer = null;
        }
        // reader_team.js: a SCIM token is shown once, so leaving the tab lets it go (show_sso_token).
        if (name != 'security') this.forget_sso_token();
        this.resize_modal();
    },

    // reader_team.js: the folder a control in a folder's settings belongs to.
    open_folder_settings_target: function () {
        return this.folder_view && this.listed_folder(this.folder_view.folder_id);
    },

    bind_events: function () {
        var self = this;
        var on = function (selector, handler) {
            self.$modal.on('click', selector, function (e) {
                e.preventDefault();
                if ($(this).is(':disabled')) return;
                handler.call(self, $(this), e);
            });
        };

        on('.NB-modal-tab', function ($tab) { this.switch_to_tab($tab.attr('data-tab')); });
        on('.NB-team-retry', function () {
            $('.NB-team-body', this.$modal).html($.make('div', { className: 'NB-tab NB-active NB-team-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]));
            this.load_team();
        });
        on('.NB-team-save-name', function () { this.save_name(true); });
        on('.NB-team-role-cards:not(.NB-team-invite-role) .NB-pref-field-card', function ($card) {
            this.change_role(parseInt($card.attr('data-user-id'), 10), $card.attr('data-role'));
        });
        on('.NB-team-members-edit-cards .NB-pref-field-card', function ($card) {
            this.set_members_edit_folders($card.attr('data-members-edit') == 'true');
        });
        on('.NB-team-invite-role .NB-pref-field-card', function ($card) {
            this.invite_role = $card.attr('data-invite-role');
            this.mark_cards($card.closest('.NB-pref-cards'), 'data-invite-role', this.invite_role);
        });
        on('.NB-team-remove', function ($button) {
            this.confirming = 'remove:' + $button.attr('data-user-id');
            this.render();
            $('.NB-team-remove-confirm', this.$modal).focus();
        });
        on('.NB-team-remove-confirm', function ($button) {
            var user_id = parseInt($button.attr('data-user-id'), 10);
            this.act('remove:' + user_id, 'remove_member', { user_id: user_id }, {
                success: function () { this.confirming = null; }
            });
        });
        on('.NB-team-confirm-cancel', function () {
            this.confirming = null;
            this.audience_change = null;
            this.read_mode_change = null;
            this.render();
        });
        on('.NB-team-leave', function () {
            this.confirming = 'leave';
            this.render();
            $('.NB-team-leave-confirm', this.$modal).focus();
        });
        on('.NB-team-leave-confirm', function () { this.leave_team(); });
        on('.NB-team-send-invites', function () { this.send_invites(); });
        on('.NB-team-revoke-invite', function ($button) {
            var invite_id = parseInt($button.attr('data-invite-id'), 10);
            this.act('revoke:' + invite_id, 'revoke_invite', { invite_id: invite_id });
        });
        on('.NB-team-copy-link', function () { this.copy_join_link(); });
        on('.NB-team-new-link', function () { this.act('join_link', 'join_link', {}); });
        on('.NB-team-link-off', function () { this.act('join_link', 'revoke_join_link', {}); });
        on('.NB-team-request-transfer', function () {
            this.act('hand_over', 'transfer_ownership', { user_id: this.hand_over_to }, { saved_message: gettext('Request sent') });
        });
        on('.NB-team-cancel-transfer', function () { this.act('hand_over', 'cancel_transfer', {}); });
        on('.NB-team-transfer-accept', function () { this.accept_transfer(); });
        on('.NB-team-transfer-decline', function () { this.act('transfer', 'decline_transfer', {}); });
        on('.NB-team-open-upgrade', function () { this.open_upgrade(); });
        on('.NB-team-personal-email-add', function () { this.add_personal_email(false); });
        on('.NB-team-personal-email-again', function () { this.add_personal_email(true); });
        on('.NB-team-personal-email-other', function () { this.edit_personal_email(true); });
        on('.NB-team-personal-email-cancel', function () { this.edit_personal_email(false); });
        on('.NB-team-personal-email-dismiss', function () { this.dismiss_personal_email(); });
        // reader_team.js: Enter in the personal email field adds the address, as Add does.
        this.$modal.on('keydown', '.NB-team-personal-email-input', function (e) {
            if (e.which != 13) return;
            e.preventDefault();
            self.add_personal_email(false);
        });
        this.bind_security_events(on);
        on('.NB-team-save-seat-limit', function () { this.save_seat_limit(); });
        on('.NB-team-presence-switch', function () { this.toggle_presence_hidden(); });
        on('.NB-team-away-hours-chip', function ($el) {
            this.set_away_hours(parseInt($el.attr('data-hours'), 10));
        });
        on('.NB-team-time-off-open', function ($btn) {
            this.open_time_off_editor(parseInt($btn.attr('data-user-id'), 10));
        });
        on('.NB-team-time-off-save', function () { this.save_member_time_off(); });
        on('.NB-team-time-off-cancel', function () {
            this.time_off_editor = null;
            this.render();
        });
        on('.NB-team-time-off-end', function ($btn) {
            this.end_member_time_off(
                parseInt($btn.attr('data-user-id'), 10),
                parseInt($btn.attr('data-time-off-id'), 10) || null
            );
        });
        on('.NB-team-change-size', function () {
            this.switch_to_tab('billing');
            var $input = $('.NB-team-seat-limit-input', this.$modal);
            if ($input.length) $input.focus().select();
        });
        this.$modal.on('input', '.NB-team-seat-limit-input', function () {
            self.update_seat_limit_control();
        });
        // reader_team.js: Enter saves the maximum size, and Escape puts back the one the team has.
        this.$modal.on('keydown', '.NB-team-seat-limit-input', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                self.save_seat_limit();
            } else if (e.which == 27) {
                e.preventDefault();
                e.stopPropagation();
                $(this).val(self.team.seat_limit);
                delete self.drafts.seat_limit;
                self.update_seat_limit_control();
                $(this).blur();
            }
        });
        on('.NB-team-manage-stripe', function ($button) {
            $button.prop('disabled', true).text(gettext('Opening Stripe...'));
            $.redirectPost('/profile/switch_stripe_subscription', { plan: 'change_stripe', team_billing: 1 });
        });
        on('.NB-team-undo:not(.NB-team-reorganize-undo)', function ($button) {
            this.confirming = 'undo:' + $button.attr('data-undo-id');
            this.render();
            $('.NB-team-undo-confirm', this.$modal).focus();
        });
        on('.NB-team-reorganize-undo', function ($button) {
            this.confirming = 'reorganize:' + $button.attr('data-reorganization-id');
            this.render();
            $('.NB-team-reorganize-undo-confirm', this.$modal).focus();
        });
        on('.NB-team-undo-confirm', function ($button) {
            this.undo_mark_read(parseInt($button.attr('data-undo-id'), 10));
        });
        on('.NB-team-reorganize-undo-confirm', function ($button) {
            this.undo_reorganize(parseInt($button.attr('data-reorganization-id'), 10));
        });
        on('.NB-team-activity-next', function () { this.load_activity(this.activity.page + 1); });
        on('.NB-team-activity-retry', function () { this.load_activity(1); });
        this.bind_folder_events(on);
        this.bind_coverage_events(on);
        this.bind_notify_events(on);
        this.bind_digest_events(on);

        this.$modal.on('change', '.NB-team-hand-over-to', function () {
            self.hand_over_to = parseInt($(this).val(), 10);
        });
        // reader_team.js: the owner's name for the team is saved on Enter or when the field loses focus, and
        // Escape puts the saved name back.
        this.$modal.on('keydown', '.NB-team-name-input', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                self.save_name($(this).closest('.NB-team-name-prompt').length > 0);
            } else if (e.which == 27) {
                e.preventDefault();
                e.stopPropagation();
                $(this).val(self.team.name);
                self.drafts.team_name = null;
                $(this).blur();
            }
        });
        this.$modal.on('blur', '.NB-team-name-input', function () {
            if (!self.rendering) self.save_after_blur(function () { this.save_name(false); });
        });
        // reader_team.js: field cards and tabs are not form fields, so they get the keys a radio button has.
        this.$modal.on('keydown', '.NB-pref-field-card, .NB-modal-tab', function (e) {
            if (e.which == 13 || e.which == 32) {
                e.preventDefault();
                $(this).click();
            }
        });
        this.keep_keys_in_dialog();
        // reader_team.js: Tab goes through the tab strip too, and round the dialog (settings_dialog.js
        // keep_tab_in_dialog).
        this.keep_tab_in_dialog();
        // reader_team.js: a card's tooltip (reader_utils.js show_tip) would be left behind when the tab
        // scrolls its card away.
        this.$modal.on('scroll', '.NB-tab', function () {
            NEWSBLUR.utils.hide_tip();
        });
        // reader_team.js: Esc steps back one level (step_back) instead of closing the whole dialog. It is heard
        // before simplemodal's own Esc (jquery.simplemodal-1.4.js), which would close it. A text field gets the key
        // first: the dialog's fields put back what they hold on Esc.
        this.escape_listener = function (e) {
            if ((e.key != 'Escape' && e.keyCode != 27) || self.closed || !self.$modal || !$.contains(document, self.$modal[0])) return;
            var target = e.target;
            if ($.contains(self.$modal[0], target) && $(target).is('textarea, input:not([type=checkbox]):not([type=radio]):not([type=file])')) return;
            e.preventDefault();
            e.stopPropagation();
            self.step_back();
        };
        document.addEventListener('keydown', this.escape_listener, true);
        // reader_team.js: a field that saves when it loses focus waits for the click that took the focus away
        // (save_after_blur), so where the mouse button is pressed and let go is followed here. A drag of an image
        // or a link ends with dragend instead of mouseup, and a click that opens a select's list ends with its
        // change, or with the next key, since the page hears no mouseup for it. A text field's own change comes
        // just before its blur, in the middle of the click, so it is not one of them.
        this.pointer_listener = function (e) {
            if (e.type == 'change' && e.target.nodeName != 'SELECT') return;
            self.pointer_down = e.type == 'mousedown';
            if (!self.pointer_down) self.run_blur_saves_soon();
        };
        _.each(this.pointer_events, function (type) {
            document.addEventListener(type, this.pointer_listener, true);
        }, this);
    },

    pointer_events: ['mousedown', 'mouseup', 'dragend', 'change', 'keydown'],

    // reader_team.js: the team's name and a folder's name save when their field loses focus, and a save draws the
    // dialog again. When a click took the focus away, the save waits until that click has landed: drawn between
    // its mousedown and its mouseup, the control the click was meant for would be gone before the click reached
    // it. Leaving the field any other way (Tab, another window) saves on the next turn, once the focus has moved.
    save_after_blur: function (save) {
        this.blur_saves = (this.blur_saves || []).concat([save]);
        if (!this.pointer_down) this.run_blur_saves_soon();
    },

    // reader_team.js: a click is sent right after its mouseup, in the same turn, so saves let go at the mouseup run
    // after the click's own handler.
    run_blur_saves_soon: function () {
        if (!this.blur_saves || !this.blur_saves.length) return;
        _.defer(_.bind(this.run_blur_saves, this));
    },

    run_blur_saves: function () {
        var saves = this.blur_saves || [];
        this.blur_saves = [];
        _.each(saves, function (save) { save.call(this); }, this);
    },

    bind_folder_events: function (on) {
        var self = this;
        var folder = _.bind(this.open_folder_settings_target, this);

        on('.NB-team-folders-retry', function () {
            this.folders.error = null;
            this.render();
            this.load_folders();
        });
        on('.NB-team-folder-row', function ($row, e) { this.open_folder_row($row, $(e.target).closest('.NB-team-folder-notify').length > 0); });
        on('.NB-team-folders-back', function () { this.show_folder_list(); });
        on('.NB-team-new-folder', function () {
            this.new_folder_open = true;
            this.focus_after_render = 'new-folder-input';
            this.render();
        });
        on('.NB-team-new-folder-create', function () { this.create_folder(); });
        on('.NB-team-new-folder-cancel', function () { this.close_new_folder(); });
        on('.NB-team-gets-cards .NB-pref-field-card', function ($card) {
            if (folder()) this.choose_audience(folder(), $card.attr('data-gets'));
        });
        on('.NB-team-audience-confirm', function () {
            if (folder() && this.audience_change) this.save_audience(folder(), this.audience_change.audience);
        });
        on('.NB-team-read-mode-cards .NB-pref-field-card', function ($card) {
            if (folder()) this.choose_read_mode(folder(), $card.attr('data-read-mode'));
        });
        on('.NB-team-read-mode-confirm', function () {
            if (folder() && this.read_mode_change) this.save_read_mode(folder(), this.read_mode_change.read_mode);
        });
        on('.NB-team-icon-change', function () {
            if (!folder()) return;
            this.set_icon_panel(this.folder_key(folder()));
            this.render();
            var $search = $('.NB-team-icon-panel .NB-folder-icon-search-input', this.$modal);
            if ($search.length) $search[0].focus({ preventScroll: true });
        });
        on('.NB-team-icon-done', function () {
            this.set_icon_panel(null);
            this.focus_after_render = 'icon-change';
            this.render();
        });
        on('.NB-team-icon-clear', function () {
            if (folder()) this.save_folder_icon(folder(), null);
        });
        on('.NB-team-icon-panel .NB-folder-icon-preset', function ($icon) {
            if (folder()) this.pick_folder_icon(folder(), { preset: $icon.attr('data-icon'), icon_set: $icon.attr('data-icon-set') });
        });
        on('.NB-team-icon-panel .NB-folder-icon-emoji-option', function ($emoji) {
            if (folder()) this.pick_folder_icon(folder(), { emoji: $emoji.attr('data-emoji') });
        });
        on('.NB-team-icon-panel .NB-folder-icon-color', function ($color) {
            if (folder()) this.pick_folder_icon(folder(), { color: $color.attr('data-color') });
        });
        on('.NB-team-icon-panel .NB-folder-icon-upload-button', function () {
            $('.NB-team-icon-panel .NB-folder-icon-file-input', this.$modal).click();
        });
        on('.NB-team-site-add-button', function () {
            if (folder()) this.add_folder_site(folder(), $('.NB-team-site-add-input', this.$modal).val());
        });
        on('.NB-team-site-move', function ($button) {
            if (!folder()) return;
            var feed_id = parseInt($button.attr('data-feed-id'), 10);
            this.confirming = null;
            this.site_panel = 'site:' + this.folder_key(folder()) + ':' + feed_id;
            this.focus_after_render = 'site-move-to:' + feed_id;
            this.render();
        });
        on('.NB-team-site-remove', function ($button) {
            if (!folder()) return;
            this.site_panel = null;
            this.confirming = 'remove:site:' + this.folder_key(folder()) + ':' + $button.attr('data-feed-id');
            this.render();
            $('.NB-team-site-remove-confirm', this.$modal).focus();
        });
        on('.NB-team-site-remove-confirm', function ($button) {
            if (folder()) this.remove_folder_site(folder(), parseInt($button.attr('data-feed-id'), 10));
        });
        on('.NB-team-site-move-save', function ($button) {
            var to = $('.NB-team-site-move-to', this.$modal).val();
            if (folder()) this.move_folder_site(folder(), parseInt($button.attr('data-feed-id'), 10), to === '' ? null : parseInt(to, 10));
        });
        on('.NB-team-site-panel-cancel', function () {
            this.site_panel = null;
            this.render();
        });
        on('.NB-team-folder-delete', function () {
            if (!folder()) return;
            this.confirming = 'folder_delete:' + folder().id;
            this.render();
            $('.NB-team-folder-delete-confirm', this.$modal).focus();
        });
        on('.NB-team-folder-delete-confirm', function () {
            if (folder()) this.delete_folder(folder());
        });
        on('.NB-team-schedule-mode-btn', function ($btn) {
            if (folder()) this.set_schedule_mode(folder(), $btn.attr('data-mode'));
        });
        on('.NB-team-day-pill', function ($btn) {
            var f = folder();
            if (!f) return;
            var draft = this.schedule_draft_for(f);
            var bit = parseInt($btn.attr('data-day-bit'), 10);
            draft.new_days = (draft.new_days || 0) ^ bit;
            this.render();
        });
        on('.NB-team-shift-add', function () {
            var f = folder();
            var helper = NEWSBLUR.team_schedules;
            if (!f || !helper) return;
            var draft = this.schedule_draft_for(f);
            var uid = parseInt($('.NB-team-shift-user', this.$modal).val(), 10);
            var start = helper.hhmm_to_minute($('.NB-team-shift-start', this.$modal).val());
            var end = helper.hhmm_to_minute($('.NB-team-shift-end', this.$modal).val());
            var days = draft.new_days || 0;
            if (!uid || !days || start === null || end === null) {
                this.errors['schedule:' + this.folder_key(f)] = gettext('Pick a teammate, at least one day, and valid start and end times.');
                this.render();
                return;
            }
            draft.shifts.push({ user_id: uid, days: days, date: null, start_minute: start, end_minute: end });
            draft.dirty = true;
            delete this.errors['schedule:' + this.folder_key(f)];
            this.render();
        });
        on('.NB-team-override-add', function () {
            var f = folder();
            var helper = NEWSBLUR.team_schedules;
            if (!f || !helper) return;
            var draft = this.schedule_draft_for(f);
            var date = $.trim($('.NB-team-override-date', this.$modal).val());
            var uid = parseInt($('.NB-team-override-user', this.$modal).val(), 10);
            var start = helper.hhmm_to_minute($('.NB-team-override-start', this.$modal).val());
            var end = helper.hhmm_to_minute($('.NB-team-override-end', this.$modal).val());
            if (!date || !uid || start === null || end === null) {
                this.errors['schedule:' + this.folder_key(f)] = gettext('Choose a date, teammate, and valid times for the override.');
                this.render();
                return;
            }
            draft.shifts.push({ user_id: uid, days: 0, date: date, start_minute: start, end_minute: end });
            draft.dirty = true;
            delete this.errors['schedule:' + this.folder_key(f)];
            this.render();
        });
        on('.NB-team-days-grid-shift, .NB-team-shift-remove', function ($btn) {
            var f = folder();
            if (!f) return;
            var idx = parseInt($btn.attr('data-shift-index'), 10);
            var draft = this.schedule_draft_for(f);
            if (!isNaN(idx) && idx >= 0 && idx < draft.shifts.length) {
                draft.shifts.splice(idx, 1);
                draft.dirty = true;
                this.render();
            }
        });
        on('.NB-team-rotation-up', function ($btn) {
            var f = folder();
            if (!f) return;
            var idx = parseInt($btn.attr('data-index'), 10);
            var draft = this.schedule_draft_for(f);
            if (idx > 0 && idx < draft.turn_order.length) {
                var tmp = draft.turn_order[idx - 1];
                draft.turn_order[idx - 1] = draft.turn_order[idx];
                draft.turn_order[idx] = tmp;
                draft.dirty = true;
                this.render();
            }
        });
        on('.NB-team-rotation-down', function ($btn) {
            var f = folder();
            if (!f) return;
            var idx = parseInt($btn.attr('data-index'), 10);
            var draft = this.schedule_draft_for(f);
            if (idx >= 0 && idx < draft.turn_order.length - 1) {
                var tmp = draft.turn_order[idx + 1];
                draft.turn_order[idx + 1] = draft.turn_order[idx];
                draft.turn_order[idx] = tmp;
                draft.dirty = true;
                this.render();
            }
        });
        on('.NB-team-rotation-remove', function ($btn) {
            var f = folder();
            if (!f) return;
            var uid = parseInt($btn.attr('data-user-id'), 10);
            var draft = this.schedule_draft_for(f);
            draft.turn_order = _.without(draft.turn_order, uid);
            draft.dirty = true;
            this.render();
        });
        on('.NB-team-rotation-add', function ($btn) {
            var f = folder();
            if (!f) return;
            var uid = parseInt($btn.attr('data-user-id'), 10);
            var draft = this.schedule_draft_for(f);
            if (!_.contains(draft.turn_order, uid)) draft.turn_order.push(uid);
            draft.dirty = true;
            this.render();
        });
        on('.NB-team-schedule-save', function () {
            if (folder()) this.save_folder_schedule(folder());
        });
        on('.NB-team-schedule-delete', function () {
            if (folder()) this.delete_folder_schedule(folder());
        });
        on('.NB-team-schedule-hand-on', function () {
            if (folder()) this.hand_on_folder_rotation(folder());
        });
        this.$modal.on('change', '.NB-team-schedule-tz', function () {
            var f = folder();
            if (!f) return;
            self.schedule_draft_for(f).timezone = $(this).val();
            self.render();
        });
        this.bind_rule_events(on);

        this.$modal.on('change', '.NB-team-folder-parent', function () {
            var value = $(this).val();
            if (folder()) self.move_folder(folder(), value === '' ? null : parseInt(value, 10));
        });
        this.$modal.on('change', '.NB-team-chip-gets', function () {
            if (folder()) self.toggle_audience_person(folder(), parseInt($(this).attr('data-user-id'), 10));
        });
        this.$modal.on('change', '.NB-team-chip-assign', function () {
            if (folder()) self.toggle_assignee(folder(), parseInt($(this).attr('data-user-id'), 10));
        });
        this.$modal.on('change', '.NB-team-icon-panel .NB-folder-icon-file-input', function () {
            var file = this.files && this.files[0];
            $(this).val('');
            if (folder()) self.upload_folder_icon(folder(), file);
        });
        // reader_team.js: a folder row is a button: Enter or Space opens its settings.
        this.$modal.on('keydown', '.NB-team-folder-row', function (e) {
            if (e.which == 13 || e.which == 32) {
                e.preventDefault();
                self.open_folder_row($(this));
            }
        });
        // reader_team.js: a folder's name is saved on Enter or when the field loses focus, and Escape puts the
        // saved name back.
        this.$modal.on('keydown', '.NB-team-folder-title-input', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                if (folder()) self.rename_folder(folder(), $(this).val());
            } else if (e.which == 27) {
                e.preventDefault();
                e.stopPropagation();
                $(this).val($(this).attr('data-saved'));
                delete self.drafts[$(this).attr('data-draft')];
                $(this).blur();
            }
        });
        this.$modal.on('blur', '.NB-team-folder-title-input', function () {
            var renamed = folder();
            var title = $(this).val();
            if (!self.rendering && renamed) self.save_after_blur(function () { this.rename_folder(renamed, title); });
        });
        this.$modal.on('keydown', '.NB-team-new-folder-input', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                self.create_folder();
            } else if (e.which == 27) {
                e.preventDefault();
                e.stopPropagation();
                self.close_new_folder();
            }
        });
        // reader_team.js: Enter adds what was typed, unless the list of suggestions used the key to pick one.
        // Escape clears the field, and leaves it once it is empty.
        this.$modal.on('keydown', '.NB-team-site-add-input', function (e) {
            if (e.which != 13 && e.which != 27) return;
            e.stopPropagation();
            if (e.isDefaultPrevented()) return;
            e.preventDefault();
            if (e.which == 13) {
                if (folder()) self.add_folder_site(folder(), $(this).val());
            } else if ($(this).val()) {
                $(this).val('');
                delete self.drafts[$(this).attr('data-draft')];
            } else {
                $(this).blur();
            }
        });
    },

    // reader_team.js: the rule editor's controls (make_folder_notify_group), on the place whose settings are open.
    bind_rule_events: function (on) {
        var self = this;
        var place = _.bind(this.open_rule_place, this);
        on('.NB-team-notify-trigger-cards .NB-pref-field-card', function ($card) {
            if (place()) this.pick_rule_trigger(place(), $card.attr('data-rule-trigger'));
        });
        on('.NB-team-notify-audience-cards .NB-pref-field-card', function ($card) {
            if (place()) this.pick_rule_audience(place(), $card.attr('data-rule-audience'));
        });
        on('.NB-team-notify-required-cards .NB-pref-field-card', function ($card) {
            if (place()) this.pick_rule_required(place(), $card.attr('data-rule-required'));
        });
        on('.NB-team-notify-frequency-choice', function ($button) {
            if (place()) this.pick_rule_frequency(place(), $button.attr('data-value'));
        });
        on('.NB-team-rule-active-mode', function ($button) {
            if (place()) this.pick_rule_active_mode(place(), $button.attr('data-mode'));
        });
        on('.NB-team-rule-active-day', function ($button) {
            if (place()) this.toggle_rule_active_day(place(), parseInt($button.attr('data-day-bit'), 10));
        });
        on('.NB-team-rule-active-save', function () {
            if (place()) this.save_rule_active_hours(place());
        });
        on('.NB-team-rule-active-clear', function () {
            if (place()) this.pick_rule_active_mode(place(), 'anytime');
        });
        this.$modal.on('change', '.NB-team-rule-active-start, .NB-team-rule-active-end, .NB-team-rule-active-tz', function () {
            var p = place();
            if (!p) return;
            var r = self.place_rule(p);
            if (!r) return;
            var draft = self.rule_active_draft(p, r);
            draft.open = true;
            draft.custom_clicked = true;
            if ($(this).hasClass('NB-team-rule-active-start')) draft.start = $(this).val();
            if ($(this).hasClass('NB-team-rule-active-end')) draft.end = $(this).val();
            if ($(this).hasClass('NB-team-rule-active-tz')) draft.timezone = $(this).val();
        });
        on('.NB-team-notify-escalate-choice', function ($button) {
            if (place()) this.pick_rule_escalate(place(), $button.attr('data-value'));
        });
        on('.NB-team-notify-remove-link', function () {
            if (!place()) return;
            this.confirming = 'rule_remove:' + place().key;
            this.rule_remove_from = 'foot';
            this.focus_after_render = 'notify-remove-confirm';
            this.render();
        });
        on('.NB-team-notify-remove-confirm', function () {
            if (place()) this.remove_place_rule(place(), this.rule_remove_from == 'cards' ? 'trigger' : 'remove');
        });
        on('.NB-team-notify-activity', function () { this.switch_to_tab('activity'); });
        on('.NB-team-notify-open-checkup', function ($button) {
            this.open_rule_checkup(parseInt($button.attr('data-rule-id'), 10));
        });
        on('.NB-team-notify-site-bell', function ($button) { this.open_site_rule(parseInt($button.attr('data-feed-id'), 10)); });
        on('.NB-team-site-crumb-folder', function () { this.close_site_rule(); });
        on('.NB-team-notify-back', function () { this.back_to_notifications(); });
        on('.NB-team-notify-training-link', function () { this.open_place_training(); });
        this.$modal.on('change', '.NB-team-notify-channel-input', function () {
            if (place()) self.toggle_rule_channel(place(), $(this).attr('data-channel'));
        });
        this.$modal.on('change', '.NB-team-chip-notify', function () {
            if (place()) self.toggle_rule_person(place(), parseInt($(this).attr('data-user-id'), 10));
        });
    },

    // reader_team.js: a folder row opens its settings; pressed on what its notifications send, they open at the
    // Notifications group.
    open_folder_row: function ($row, to_notify) {
        var key = $row.attr('data-folder-key');
        this.scroll_to_notify = !!to_notify;
        this.open_folder(key == 'root' ? null : parseInt(key, 10), 'list', $('.NB-tab.NB-active', this.$modal).scrollTop());
    },

    close_new_folder: function () {
        this.new_folder_open = false;
        delete this.errors.new_folder;
        this.forget_draft('new_folder');
        this.focus_after_render = 'new-folder';
        this.render();
    },

    // reader_team.js: common/modal.js calls this as the dialog closes, while its fields can still be read, so a
    // new team name typed a moment before closing is saved too.
    handle_modal_closed: function () {
        this.closed = true;
        if (this.channel_test_timer) clearTimeout(this.channel_test_timer);
        this.channel_test_timer = null;
        if (this.channel_view) this.channel_view.sheet = null;
        if (this.escape_listener) document.removeEventListener('keydown', this.escape_listener, true);
        if (this.pointer_listener) {
            _.each(this.pointer_events, function (type) {
                document.removeEventListener(type, this.pointer_listener, true);
            }, this);
        }
        // reader_team.js: a name whose save was waiting for the click that closed the dialog is saved now.
        this.run_blur_saves();
        if (this.team && NEWSBLUR.ReaderTeam.team_sections(this.team).rename && !this.team.name_needs_confirming) {
            this.save_name(false);
        }
        NEWSBLUR.utils.hide_tip();
        // reader_team.js: what Coverage set going while it showed (watch_coverage_counts, coverage_heard) stops.
        if (this.counts_listener) {
            clearTimeout(this.coverage_reload_timer);
            clearTimeout(this.coverage_redraw_timer);
            NEWSBLUR.assets.feeds.unbind('change:ps change:nt change:ng', this.counts_listener);
        }
        // reader_team.js: a test's results stop being asked for (schedule_notify_test).
        this.stop_notify_test();
        // reader_team.js: the Security tab's test sign in stops being watched for (watch_sso_test), Verify's return
        // isn't waited for (schedule_sso_retry), and a client secret typed and never saved is let go, as is a SCIM
        // token shown once.
        this.stop_sso_test();
        if (this.sso_retry_timer) clearTimeout(this.sso_retry_timer);
        this.sso_retry_timer = null;
        this.forget_sso_secret();
        this.forget_sso_token();
        if (this.reload_on_close) {
            _.delay(function () { window.location.reload(); }, 250);
        }
    }

});
