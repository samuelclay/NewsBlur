const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// team_join.test.js: the join screen (media/js/newsblur/common/team_join.js and
// media/js/newsblur/reader/reader_team_join.js) on the underscore the reader ships, with gettext's English, a
// browser storage kept in memory and the welcome page's login form recorded.
function load(globals, storage, session) {
    const opened = [];
    const fields = {};
    const delayed = [];
    const context = {
        NEWSBLUR: { Modal: function () {}, SettingsDialog: {}, Globals: globals || {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        window: { localStorage: storage, sessionStorage: session, location: { href: '/' } },
        Date: Date,
        JSON: JSON,
        $: Object.assign(selector => ({
            width: () => 1440,
            val(value) { fields[selector] = value; return this; },
        }), { extend: Object.assign }),
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    context._.delay = fn => delayed.push(fn);
    vm.runInNewContext(read('media/js/newsblur/common/team_join.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team_join.js'), context);
    // team_join.test.js: a dialog records how it was opened instead of drawing itself.
    context.NEWSBLUR.ReaderTeamJoin.prototype.runner = function () {
        opened.push({ token: this.token, signed_in: this.signed_in });
    };
    return { join: context.NEWSBLUR.team_join, Dialog: context.NEWSBLUR.ReaderTeamJoin, opened, fields, delayed, context };
}

function memory_storage() {
    const items = {};
    return {
        items,
        getItem: key => (key in items ? items[key] : null),
        setItem: (key, value) => { items[key] = String(value); },
        removeItem: key => { delete items[key]; },
    };
}

const invite = { team_name: 'Harbor Dispatch', member_count: 5, inviter: 'maya', role: 'member', kind: 'link' };
const preview = extra => ({ code: 1, invite: Object.assign({}, invite, extra) });

// team_join.test.js: every reason apps/team/views.py invite_preview and accept_invite can refuse an invite with,
// read from the server: TeamInvite.refusal_reason and TeamInvite.accept in apps/team/models.py, and Team.add_seat,
// the seat accept gives.
function server_refusals() {
    const source = read('apps/team/models.py');
    const invite_class = source.slice(source.indexOf('class TeamInvite('), source.indexOf('class TeamActivity('));
    const team_class = source.slice(source.indexOf('class Team('), source.indexOf('class TeamMember('));
    const method_of = (code, name) => code.slice(code.indexOf('def ' + name + '('), code.indexOf('\n    def ', code.indexOf('def ' + name + '(') + 1));
    const method = name => method_of(invite_class, name);
    const reasons = new Set();
    for (const body of [method('refusal_reason'), method('accept'), method_of(team_class, 'add_seat')]) {
        for (const match of body.matchAll(/return "(\w+)"/g)) reasons.add(match[1]);
    }
    // apps/team/views.py invite_preview and accept_invite answer an unknown token with invite_not_found.
    reasons.add('invite_not_found');
    return [...reasons];
}

test('every answer to an invite preview has its own screen', () => {
    const { join } = load();
    const state = (response, viewer) => plain(join.preview_state(response, viewer));

    const ready = state(preview({ own_plan: { on_join: 'cancel_in_store', message: 'Cancel it in the App Store.', manage_url: 'https://apps.apple.com/account/subscriptions' } }), { signed_in: true, team: null });
    assert.equal(ready.kind, 'ready');
    assert.equal(ready.own_plan.on_join, 'cancel_in_store');
    assert.equal(ready.other_email, false);

    // Signed out: the team is named, and joining waits for an account.
    assert.equal(state(preview(), { signed_in: false }).kind, 'signed_out');
    // A signed in viewer is told where they stand as accepting would judge it (apps/team/models.py
    // TeamInvite.relation_of): on this team already, removed from it, or on another one, which they have to leave
    // first, an owner handing theirs over.
    const relation = (kind, extra) => state(preview({ relation: Object.assign({ kind: kind }, extra) }), { signed_in: true });
    assert.equal(relation('none').kind, 'ready');
    assert.deepEqual([relation('this_team', { role: 'manager' }).kind, relation('this_team', { role: 'manager' }).role], ['already_member', 'manager']);
    assert.deepEqual(relation('removed'), { kind: 'refused', reason: 'removed_by_team', message: null });
    const owns = relation('owns_team', { role: 'owner', team_name: 'Lantern Works', team_active: false });
    assert.deepEqual([owns.kind, owns.team_name, owns.owner, owns.team_active], ['on_other_team', 'Lantern Works', true, false]);
    const seat = relation('other_team', { role: 'member', team_name: 'Lantern Works', team_active: true });
    assert.deepEqual([seat.kind, seat.team_name, seat.owner, seat.team_active], ['on_other_team', 'Lantern Works', false, true]);

    // Every refusal the server can give is a screen of its own, with the server's message.
    const reasons = server_refusals();
    assert.ok(reasons.length >= 8, 'found only ' + reasons.join(', '));
    for (const reason of reasons) {
        const refused = state({ code: -1, reason: reason, message: 'From the server.' }, { signed_in: true });
        if (reason == 'already_member' || reason == 'already_on_team') continue;
        assert.deepEqual([refused.kind, refused.reason, refused.message], ['refused', reason, 'From the server.'], reason);
        assert.ok(join.REFUSALS.includes(reason), reason + ' would fall to the screen for a failed request');
    }
    // A request that never reached the server offers to try again.
    assert.deepEqual(state({ status: 502, responseText: '' }, { signed_in: true }), { kind: 'refused', reason: 'failed', message: null });
});

test('the join screen says where someone stands with the team for each relation, and a team whose plan ended still counts', () => {
    const { join } = load();
    const said = (kind, extra) => {
        const state = join.preview_state(preview({ relation: Object.assign({ kind: kind }, extra) }), { signed_in: true });
        return plain(join.standing_text(state));
    };

    assert.deepEqual(said('this_team', { role: 'owner' }), {
        title: 'You\'re already on %(team)s', text: 'You own it, and its folders are at the top of your feed list.',
    });
    assert.equal(said('this_team', { role: 'member' }).text, 'You\'re a member of it, and its folders are at the top of your feed list.');
    // An owner can't leave a team (apps/team/models.py TeamMember.leave), so they hand it over first.
    assert.deepEqual(said('owns_team', { role: 'owner', team_name: 'Lantern Works', team_active: true }), {
        title: 'You own %(team)s',
        text: 'Each account can be on one team. To join this one, hand %(team)s to a teammate from its Members tab, leave it, then open this invite again.',
    });
    // apps/team/models.py TeamInvite.accept refuses a seat on a team whose plan ended as already_on_team too.
    assert.equal(said('owns_team', { role: 'owner', team_name: 'Lantern Works', team_active: false }).title, 'You still own %(team)s');
    assert.match(said('owns_team', { role: 'owner', team_name: 'Lantern Works', team_active: false }).text, /^Its plan has ended/);
    assert.deepEqual(said('other_team', { role: 'member', team_name: 'Lantern Works', team_active: true }), {
        title: 'You\'re on %(team)s',
        text: 'Each account can be on one team. To join this one, leave %(team)s from its Members tab, then open this invite again.',
    });
    assert.equal(said('other_team', { role: 'manager', team_name: 'Lantern Works', team_active: false }).title, 'You\'re still on %(team)s');
    // One who can join, or was removed, gets a screen of its own instead.
    assert.equal(said('none'), null);
    assert.equal(said('removed'), null);
});

test('every answer to joining has its own screen', () => {
    const { join } = load();
    const ready = join.preview_state(preview(), { signed_in: true });
    const after = response => plain(join.accept_state(response, ready));

    const joined = after({ code: 1, team: { id: 1, name: 'Harbor Dispatch' }, own_plan: { on_join: 'renewal_off' } });
    assert.deepEqual([joined.kind, joined.team.name, joined.own_plan.on_join], ['joined', 'Harbor Dispatch', 'renewal_off']);
    assert.deepEqual(after({ code: -1, reason: 'already_member', message: 'You\'re already on this team.' }).kind, 'already_member');
    assert.equal(after({ code: -1, reason: 'already_member' }).team_name, 'Harbor Dispatch');
    const other = after({ code: -1, reason: 'already_on_team', message: 'You can only be on one team at a time. Leave your current team first.' });
    assert.deepEqual([other.kind, other.message], ['on_other_team', 'You can only be on one team at a time. Leave your current team first.']);
    for (const reason of ['seat_limit', 'removed_by_team', 'invite_used', 'invite_expired', 'invite_revoked', 'team_inactive']) {
        assert.deepEqual(after({ code: -1, reason: reason, message: 'm' }).reason, reason);
    }
});

test('an email invite used by an account it wasn\'t sent to says the person it was sent to would need a new one', () => {
    const { join } = load();
    const state = extra => join.preview_state(preview(extra), { signed_in: true }).other_email;

    assert.equal(state({ kind: 'email', sent_to_other_email: true }), true);
    assert.equal(state({ kind: 'email', sent_to_other_email: false }), false);
    assert.equal(state({ kind: 'email' }), false);
    // A join link is for anyone who has it.
    assert.equal(state({ kind: 'link', sent_to_other_email: true }), false);
});

test('an invite opened while signed out survives logging in or signing up and opens the join screen once', () => {
    const storage = memory_storage();
    const now = Date.now();

    // Signed out, on the welcome page: the screen opens for the visitor, and the invite is kept in the browser
    // and in the login and signup forms' next.
    const welcome = load({ is_authenticated: false }, storage);
    welcome.Dialog.open_from_link('tok-123');
    assert.deepEqual(plain(welcome.opened), [{ token: 'tok-123', signed_in: false }]);
    assert.equal(welcome.fields['.NB-formcard-login input[name=next], .NB-formcard-signup input[name=next]'], '/?next=team_join&team_invite=tok-123');
    assert.ok(storage.items[welcome.join.STORAGE_KEY]);

    // Back in the reader after Apple or Google sign in, which comes back to / with no next: the screen opens with
    // the invite.
    const reader = load({ is_authenticated: true }, storage);
    reader.Dialog.open_saved();
    assert.deepEqual(plain(reader.opened), [{ token: 'tok-123', signed_in: true }]);
    // Once: the next page load opens nothing.
    const later = load({ is_authenticated: true }, storage);
    later.Dialog.open_saved();
    assert.deepEqual(later.opened, []);

    // An invite kept more than a day is let go.
    storage.setItem(welcome.join.STORAGE_KEY, JSON.stringify({ token: 'old', saved: now - 25 * 60 * 60 * 1000 }));
    const stale = load({ is_authenticated: true }, storage);
    stale.Dialog.open_saved();
    assert.deepEqual(stale.opened, []);

    // Opening the link itself while signed in lets go of one kept from before, so it can't open again later.
    storage.setItem(welcome.join.STORAGE_KEY, JSON.stringify({ token: 'tok-123', saved: now }));
    const linked = load({ is_authenticated: true }, storage);
    linked.Dialog.open_from_link('tok-123');
    assert.deepEqual(plain(linked.opened), [{ token: 'tok-123', signed_in: true }]);
    assert.equal(storage.getItem(welcome.join.STORAGE_KEY), null);
});

test('Join goes to the reader once the server agrees, shows the server\'s refusal, and stays put when the request fails', () => {
    const answers = [];
    const make = () => {
        const loaded = load({ is_authenticated: true });
        const dialog = Object.assign(Object.create(loaded.Dialog.prototype), {
            token: 'tok-123',
            busy: false,
            error: null,
            state: loaded.join.preview_state(preview(), { signed_in: true }),
            render() {},
            model: { team_action: (action, data, success, error) => answers.push({ action, data, success, error }) },
        });
        return Object.assign(loaded, { dialog });
    };

    const agreed = make();
    agreed.dialog.join();
    assert.deepEqual(plain(answers[0].data), { token: 'tok-123' });
    assert.equal(answers[0].action, 'accept_invite');
    agreed.dialog.join();
    assert.equal(answers.length, 1, 'a second press while joining sends nothing');
    answers[0].success({ code: 1, team: { name: 'Harbor Dispatch' } });
    assert.equal(agreed.dialog.state.kind, 'joined');
    agreed.delayed.forEach(fn => fn());
    assert.equal(agreed.context.window.location.href, '/?next=team_joined');

    const refused = make();
    refused.dialog.join();
    // apps/team/views.py _join_refused names the owner, who can raise the team's maximum size, and the screen says it.
    const full = 'This team is at its maximum size. Ask maya, its owner, to raise it.';
    answers[1].error({ code: -1, reason: 'seat_limit', message: full });
    assert.deepEqual([refused.dialog.state.kind, refused.dialog.state.reason], ['refused', 'seat_limit']);
    assert.equal(refused.dialog.refusal_text(refused.dialog.state.reason, refused.dialog.state.message), full);
    refused.delayed.forEach(fn => fn());
    assert.equal(refused.context.window.location.href, '/');

    const offline = make();
    offline.dialog.join();
    answers[2].error({ status: 0, responseText: '' });
    assert.equal(offline.dialog.state.kind, 'ready');
    assert.equal(offline.dialog.busy, false);
    assert.match(offline.dialog.error, /Check your connection/);
});

// team_join.test.js: Join pressed in a tab whose session storage is session, answered with answer.
function joined_in(session, answer) {
    const loaded = load({ is_authenticated: true }, memory_storage(), session);
    const answers = [];
    const dialog = Object.assign(Object.create(loaded.Dialog.prototype), {
        token: 'tok-123', busy: false, error: null, state: loaded.join.preview_state(preview(), { signed_in: true }), render() {},
        model: { team_action: (action, data, success, error) => answers.push({ success, error }) },
    });
    dialog.join();
    answers[0].success(answer);
    return Object.assign(loaded, { dialog });
}

// apps/team/sso_require.py JOINED_MESSAGE, as accept_invite answers it for a team that requires single sign-on.
const SSO_JOINED = 'Harbor Dispatch requires single sign-on, so from now on you sign in with "Sign in with single sign-on" and your work email.';

test('joining a team that requires single sign-on shows the server\'s sentence on the joined screen and once on the page it lands on', () => {
    const session = memory_storage();
    const { dialog, join } = joined_in(session, { code: 1, team: { name: 'Harbor Dispatch' }, sso_message: SSO_JOINED });
    assert.equal(dialog.state.sso_message, SSO_JOINED);
    // reader.js show_team_joined, on the page joining lands on, takes it once.
    assert.deepEqual([join.take_joined(session), join.take_joined(session)], [SSO_JOINED, null]);
});

test('a join that says nothing of single sign-on lets go of a sentence an earlier join in the tab kept', () => {
    const session = memory_storage();
    joined_in(session, { code: 1, team: { name: 'Harbor Dispatch' }, sso_message: SSO_JOINED });
    const { dialog, join } = joined_in(session, { code: 1, team: { name: 'Pier Seven' }, sso_message: null });
    assert.equal(dialog.state.sso_message, null);
    assert.equal(join.take_joined(session), null);
});
