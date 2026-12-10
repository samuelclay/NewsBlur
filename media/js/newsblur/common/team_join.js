// team_join.js: what the join screen (reader/reader_team_join.js) shows for an invite to a team, from what the
// server says about it (apps/team/views.py invite_preview and accept_invite), and how an invite link opened while
// signed out is kept until the visitor has logged in or signed up. Kept free of the DOM so
// node/tests/team_join.test.js can check it directly.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_join = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_join.js: where a signed out visitor's invite waits, and for how long, as a gift code waits a day in its
    // cookie (apps/profile/views.py gift_data).
    var STORAGE_KEY = 'NB:team_invite';
    var KEEP_MS = 24 * 60 * 60 * 1000;
    // team_join.js: the invite link, in the form the server writes it (apps/team/models.py TeamInvite.join_url).
    var NEXT = 'team_join';
    // team_join.js: where the reader lands after joining, to say the team's folders are in the feed list
    // (views/feed_list_view.js load_url_next_param).
    var JOINED_URL = '/?next=team_joined';
    // team_join.js: where the server's sentence about signing in with the team's single sign-on waits, in the tab's
    // own session storage, for the page joining lands on (reader.js show_team_joined). The address carries none of
    // it, so no link can put words there.
    var JOINED_KEY = 'NB:team_joined_sso';

    // The reasons the server refuses an invite with (apps/team/views.py FAILURE_MESSAGES), each its own screen.
    var REFUSALS = [
        'invite_not_found', 'invite_expired', 'invite_revoked', 'invite_used', 'team_inactive', 'seat_limit',
        'removed_by_team', 'already_member', 'already_on_team'
    ];

    // The path the reader opens the join screen at for an invite token.
    function join_path(token) {
        return '/?next=' + NEXT + '&team_invite=' + encodeURIComponent(token);
    }

    // The screen for what invite_preview answered. viewer is {signed_in}. For a signed in viewer the preview says
    // where they stand with the team, as accepting would judge it (invite.relation, apps/team/models.py
    // TeamInvite.relation_of): on this team with their role, removed from it, owning another team or holding a seat
    // on one, with that team's name and whether it is still active, or free to join.
    //   ready: they can join; signed_out: they have to log in or sign up first.
    //   already_member: they're on this team. on_other_team: they're on another one and have to leave it first.
    //   refused: the invite can't be used, with the server's reason and message, or they were removed from this
    //   team and only a new email invite brings them back.
    function preview_state(response, viewer) {
        viewer = viewer || {};
        if (!response || response.code != 1 || !response.invite) return refused_state(response);
        var invite = response.invite;
        if (!viewer.signed_in) return { kind: 'signed_out', invite: invite };
        var relation = invite.relation || { kind: 'none' };
        if (relation.kind == 'this_team') {
            return { kind: 'already_member', team_name: invite.team_name, role: relation.role, invite: invite };
        }
        if (relation.kind == 'removed') {
            return { kind: 'refused', reason: 'removed_by_team', message: null };
        }
        if (relation.kind == 'owns_team' || relation.kind == 'other_team') {
            return {
                kind: 'on_other_team',
                team_name: relation.team_name,
                owner: relation.kind == 'owns_team',
                team_active: relation.team_active !== false,
                invite: invite
            };
        }
        return {
            kind: 'ready',
            invite: invite,
            own_plan: invite.own_plan || null,
            // team_join.js: an email invite sent to an address other than the account's own can still be used by
            // this account, once, so the screen says the person it was sent to would need a new one.
            other_email: invite.kind == 'email' && invite.sent_to_other_email === true
        };
    }

    // The screen for what accept_invite answered, from the screen it was pressed on. Joining a team that requires single
    // sign-on answers sso_message, the server's sentence on how the joiner signs in from now on, shown as sent.
    function accept_state(response, previous) {
        if (response && response.code == 1) {
            return {
                kind: 'joined',
                team: response.team || null,
                own_plan: response.own_plan || null,
                sso_message: typeof response.sso_message == 'string' && response.sso_message ? response.sso_message : null
            };
        }
        var state = refused_state(response);
        var invite = previous && previous.invite;
        if (state.reason == 'already_member') {
            return { kind: 'already_member', team_name: invite ? invite.team_name : null, invite: invite };
        }
        if (state.reason == 'already_on_team') {
            return { kind: 'on_other_team', team_name: null, owner: false, invite: invite, message: state.message };
        }
        return state;
    }

    // What the screen says for where a signed in viewer stands with the team: {title, text}, each a translated
    // message with %(team)s, the team they are on now (already_member: this one). A seat on a team whose plan has
    // ended still counts, since an account can be on one team at a time, and an owner, who can't leave a team, hands
    // it to a teammate first (apps/team/models.py TeamMember.leave, Team.request_transfer).
    function standing_text(state) {
        if (state.kind == 'already_member') {
            var roles = {
                owner: gettext('You own it, and its folders are at the top of your feed list.'),
                manager: gettext('You\'re a manager on it, and its folders are at the top of your feed list.'),
                member: gettext('You\'re a member of it, and its folders are at the top of your feed list.')
            };
            return {
                title: gettext('You\'re already on %(team)s'),
                text: roles[state.role] || gettext('Its folders are at the top of your feed list.')
            };
        }
        if (state.kind != 'on_other_team') return null;
        if (!state.team_name) {
            return {
                title: gettext('You\'re on another team'),
                text: state.message || gettext('You can only be on one team at a time. Leave your current team first, then open this invite again.')
            };
        }
        if (state.owner) {
            return state.team_active ? {
                title: gettext('You own %(team)s'),
                text: gettext('Each account can be on one team. To join this one, hand %(team)s to a teammate from its Members tab, leave it, then open this invite again.')
            } : {
                title: gettext('You still own %(team)s'),
                text: gettext('Its plan has ended, but it is still your team, and each account can be on one team. To join this one, hand %(team)s to a teammate from its Members tab, leave it, then open this invite again.')
            };
        }
        return state.team_active ? {
            title: gettext('You\'re on %(team)s'),
            text: gettext('Each account can be on one team. To join this one, leave %(team)s from its Members tab, then open this invite again.')
        } : {
            title: gettext('You\'re still on %(team)s'),
            text: gettext('Its plan has ended, but your seat on it still counts, and each account can be on one team. To join this one, leave %(team)s from its Members tab, then open this invite again.')
        };
    }

    function refused_state(response) {
        var reason = response && response.reason;
        return {
            kind: 'refused',
            reason: contains(REFUSALS, reason) ? reason : 'failed',
            message: (response && typeof response.message == 'string' && !response.status_code && response.message) || null
        };
    }

    function contains(list, value) {
        return list.indexOf(value) != -1;
    }

    // Keeps the token of an invite opened while signed out, so the join screen opens with it once the visitor has
    // logged in or signed up, however they come back to the reader (the welcome page's login form carries it too,
    // but signing up and Apple and Google sign in come back without it). storage is window.localStorage.
    function remember_token(storage, token, now) {
        if (!storage || !token) return;
        try {
            storage.setItem(STORAGE_KEY, JSON.stringify({ token: token, saved: now }));
        } catch (e) {
            // team_join.js: a browser that keeps no storage still has the login form's next.
        }
    }

    // The kept token, taken so the screen opens with it once, or null when there is none or it is over a day old.
    function take_token(storage, now) {
        if (!storage) return null;
        var saved = null;
        try {
            saved = JSON.parse(storage.getItem(STORAGE_KEY) || 'null');
            storage.removeItem(STORAGE_KEY);
        } catch (e) {
            return null;
        }
        if (!saved || typeof saved.token != 'string' || !saved.token) return null;
        if (!(now - saved.saved < KEEP_MS)) return null;
        return saved.token;
    }

    // Lets go of a kept token, as the join screen opens from the link itself.
    function forget_token(storage) {
        if (!storage) return;
        try {
            storage.removeItem(STORAGE_KEY);
        } catch (e) {
            // team_join.js: nothing was kept.
        }
    }

    // Keeps the joined screen's sso_message for the page joining lands on, or lets go of one an earlier join kept, so
    // the landing never shows another join's sentence. storage is window.sessionStorage.
    function remember_joined(storage, message) {
        if (!storage) return;
        try {
            if (message) {
                storage.setItem(JOINED_KEY, message);
            } else {
                storage.removeItem(JOINED_KEY);
            }
        } catch (e) {
            // team_join.js: a browser that keeps no storage showed the sentence on the joined screen.
        }
    }

    // The kept sentence, taken so it shows once, or null.
    function take_joined(storage) {
        if (!storage) return null;
        try {
            var message = storage.getItem(JOINED_KEY);
            storage.removeItem(JOINED_KEY);
            return message || null;
        } catch (e) {
            return null;
        }
    }

    return {
        STORAGE_KEY: STORAGE_KEY,
        NEXT: NEXT,
        JOINED_URL: JOINED_URL,
        REFUSALS: REFUSALS,
        join_path: join_path,
        preview_state: preview_state,
        standing_text: standing_text,
        accept_state: accept_state,
        remember_token: remember_token,
        take_token: take_token,
        forget_token: forget_token,
        remember_joined: remember_joined,
        take_joined: take_joined
    };
});
