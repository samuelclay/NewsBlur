const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_dialog.test.js: the server's dates are UTC with no zone, so the tests run away from UTC to tell a date read
// as UTC from one read as local time.
process.env.TZ = 'America/Los_Angeles';

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// team_dialog.test.js: reader_team.js's rules (NEWSBLUR.ReaderTeam) on the underscore the reader ships, with
// gettext's English.
function team_rules() {
    const context = {
        NEWSBLUR: { Modal: function () {}, SettingsDialog: {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return { rules: context.NEWSBLUR.ReaderTeam, Dialog: context.NEWSBLUR.ReaderTeam, interpolate: context.interpolate };
}

const team_sources = () => fs.readdirSync(path.join(__dirname, '../../apps/team'))
    .filter(file => file.endsWith('.py') && file != 'tests.py')
    .map(file => read('apps/team/' + file))
    .join('\n');

test('each seat shows only the controls the server lets the viewer use on it', () => {
    const { rules } = team_rules();
    const owner = { user_id: 1, role: 'owner' };
    const manager = { user_id: 2, role: 'manager' };
    const other_manager = { user_id: 3, role: 'manager' };
    const member = { user_id: 4, role: 'member' };
    const none = { change_role: false, remove: false, leave: false };
    const controls = (viewer_role, viewer_id, seat) => plain(rules.seat_controls(viewer_role, viewer_id, seat));

    // apps/team/models.py TeamMember.can_remove and apps/team/views.py change_role.
    assert.deepEqual(controls('owner', 1, owner), none);
    assert.deepEqual(controls('owner', 1, manager), { change_role: true, remove: true, leave: false });
    assert.deepEqual(controls('owner', 1, member), { change_role: true, remove: true, leave: false });
    assert.deepEqual(controls('manager', 2, member), { change_role: false, remove: true, leave: false });
    assert.deepEqual(controls('manager', 2, other_manager), none);
    assert.deepEqual(controls('manager', 2, owner), none);
    assert.deepEqual(controls('manager', 2, manager), { change_role: false, remove: false, leave: true });
    assert.deepEqual(controls('member', 4, manager), none);
    assert.deepEqual(controls('member', 4, member), { change_role: false, remove: false, leave: true });
});

test('only owners and managers invite and read the whole activity log, members get the bulk marks they can undo, and only the owner renames, hands over and invites managers', () => {
    const { rules, Dialog } = team_rules();
    const sections = (role, status) => plain(rules.team_sections({ role: role, status: status || 'active' }));

    assert.deepEqual(sections('owner'), {
        rename: true, invite: true, invite_managers: true, hand_over: true, leave: false, activity: true, full_activity: true,
    });
    assert.deepEqual(sections('manager'), {
        rename: false, invite: true, invite_managers: false, hand_over: false, leave: true, activity: true, full_activity: true,
    });
    // apps/team/views.py activity answers a member with the bulk marks of sites they see, any of which they can undo.
    assert.deepEqual(sections('member'), {
        rename: false, invite: false, invite_managers: false, hand_over: false, leave: true, activity: true, full_activity: false,
    });
    const tabs = role => Object.assign(Object.create(Dialog.prototype), { team: { role: role } }).visible_tabs().map(tab => tab.name);
    assert.ok(tabs('member').includes('activity'));
    // An inactive team takes no invites (apps/team/models.py Team.invite_by_email).
    assert.equal(sections('owner', 'inactive').invite, false);
});

test('a member\'s log says an undo that put back only sites they don\'t see changed none of theirs, without counting zero sites', () => {
    const { rules, interpolate } = team_rules();
    const text = (details, role) => {
        const sentence = rules.activity_message({ action: 'sites_read_undone', actor: 'devon', details: details }, [], role);
        return interpolate(sentence.message, sentence.values);
    };

    // apps/team/reads.py as_seen_by_member: sites counts what was put back and left what stayed, of the sites the
    // member sees; the owner sees the whole undo.
    assert.equal(text({ undo_id: 40, kind: 'read', sites: 0, left: 1 }, 'member'),
        'devon undid a mark as read, but the team site you see was read again since, so it stayed read');
    assert.equal(text({ undo_id: 40, kind: 'read', sites: 0, left: 3 }, 'member'),
        'devon undid a mark as read, but the 3 team sites you see were read again since, so they stayed read');
    assert.equal(text({ undo_id: 41, kind: 'unread_days', sites: 0, left: 2 }, 'member'),
        'devon undid marking recent stories unread, but the 2 team sites you see had changed again since, so they stayed as they were');
    assert.equal(text({ undo_id: 40, kind: 'read', sites: 1, left: 1 }, 'member'), 'devon undid marking 1 team site as read');
    // An undo that put nothing back anywhere reads as it always has for the owner and managers.
    assert.equal(text({ undo_id: 40, kind: 'read', sites: 0, left: 2 }, 'owner'),
        'devon tried to undo a change to what was read, but every site had changed again since');
});

test('every action the server logs reads as its own sentence with every name filled in', () => {
    const { rules, interpolate } = team_rules();
    const sources = team_sources();
    const actions = new Set(
        [...sources.matchAll(/(?:TeamActivity\.log|_end_transfer)\((?:[^()"]|\([^()]*\))*?"(\w+)"/g)].map(match => match[1]));
    assert.ok(actions.size >= 20, 'found only ' + [...actions].join(', '));

    const details = {
        name: 'Desk', old_name: 'Newsroom', email: 'casey@example.com', role: 'manager', user_id: 5, username: 'casey',
        plan: 'team_enterprise', old_plan: 'team', seat_limit: 25, old_seat_limit: 10, seats: 25, via: 'email', replaced: true,
        // apps/team/folder_edits.py and apps/team/sites.py log a team folder by its titles below the team's top level folder.
        feed_title: 'Bayport Ledger', folder_path: ['City Hall', 'Budget'], old_path: ['Courts'], from_path: [],
        audience: 'chosen', user_ids: [1, 5], usernames: ['maya', 'casey'], icon_type: 'emoji', days: 14, old_days: 7,
        // apps/team/reads.py TeamBulkRead.finish: a bulk mark counts the sites it changed, and a mark of chosen
        // stories the stories it keeps to undo, and the teammates it reached.
        sites: 2, stories: 3, teammates: 3,
        // apps/team/models.py Team.set_members_edit_folders: whether members may now edit the team's folders.
        allowed: true,
    };
    const fallback = rules.activity_message({ action: 'not_an_action', actor: 'maya', details: {} }).message;
    for (const action of actions) {
        const sentence = rules.activity_message({ action: action, actor: 'maya', details: details }, []);
        assert.notEqual(sentence.message, fallback, action + ' has no sentence of its own');
        assert.doesNotMatch(interpolate(sentence.message, sentence.values), /undefined|%\(/, action);
    }
});

test('letting members edit the team\'s folders, or stopping them, says which and who did it', () => {
    const { rules, interpolate } = team_rules();
    const text = (allowed, actor) => {
        const sentence = rules.activity_message({ action: 'members_edit_folders_changed', actor: actor, details: { allowed: allowed } }, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    // apps/team/models.py Team.set_members_edit_folders logs the choice made, by whoever made it.
    assert.equal(text(true, 'maya'), 'maya let members edit the team\'s folders');
    assert.equal(text(false, 'devon'), 'devon stopped members from editing the team\'s folders');
});

test('a mark of chosen stories names its one site or counts its stories and sites, as a member sees them, and its undo and Undo question read as a mark read', () => {
    const { rules, interpolate } = team_rules();
    const text = (action, details, role) => {
        const sentence = rules.activity_message({ action: action, actor: 'devon', details: details }, [], role || 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    // apps/team/reads.py TeamBulkRead.finish: feed_title only when the mark changed one site.
    assert.equal(text('stories_marked_read', { undo_id: 50, kind: 'read_stories', sites: 1, stories: 3, teammates: 3, feed_title: 'Bayport Ledger' }),
        'devon marked 3 stories in Bayport Ledger as read');
    assert.equal(text('stories_marked_read', { undo_id: 50, kind: 'read_stories', sites: 1, stories: 1, teammates: 3, feed_title: 'Bayport Ledger' }),
        'devon marked 1 story in Bayport Ledger as read');
    assert.equal(text('stories_marked_read', { undo_id: 51, kind: 'read_stories', sites: 4, stories: 120, teammates: 3 }),
        'devon marked 120 stories in 4 team sites as read');
    // apps/team/reads.py as_seen_by_member: a member sees the counts of the sites they see, and no title when the
    // mark changed more sites than the one they see.
    assert.equal(text('stories_marked_read', { undo_id: 51, kind: 'read_stories', sites: 1, stories: 2, teammates: 3 }, 'member'),
        'devon marked 2 stories in 1 team site as read');

    // Its undo says it put back stories, not whole sites.
    assert.equal(text('sites_read_undone', { undo_id: 50, kind: 'read_stories', sites: 1, left: 0, feed_title: 'Bayport Ledger' }),
        'devon undid marking stories in Bayport Ledger as read');
    assert.equal(text('sites_read_undone', { undo_id: 51, kind: 'read_stories', sites: 2, left: 0 }),
        'devon undid marking stories in 2 team sites as read');
    assert.equal(text('sites_read_undone', { undo_id: 40, kind: 'read', sites: 2, left: 0 }), 'devon undid marking 2 team sites as read');

    // reader_team.js make_activity_undo: Undo on it asks as for any mark read.
    assert.equal(rules.activity_undo_question({ action: 'stories_marked_read', details: { undo_id: 51 } }),
        'Undo this? Those stories are unread again for everyone, except any read since.');
    assert.equal(rules.activity_undo_question({ action: 'sites_marked_unread', details: { undo_id: 52 } }),
        'Undo this? Those stories are read again for everyone.');
});

test('an action the dialog has no sentence for, or by an account since deleted, still reads sensibly', () => {
    const { rules, interpolate } = team_rules();
    const text = entry => {
        const sentence = rules.activity_message(entry, []);
        return interpolate(sentence.message, sentence.values);
    };

    assert.equal(text({ action: 'team_archived', actor: 'maya', details: {} }), 'maya changed the team');
    assert.equal(text({ action: 'team_archived', actor: null, details: {} }), 'The team was changed');
    assert.equal(text({ action: 'member_left', actor: null, details: {} }), 'Someone left the team');
});

test('a change staff made never names the staff member, and a change of the maximum team size names the owner who made it', () => {
    const { rules, interpolate } = team_rules();
    const members = [{ user_id: 1, username: 'maya', role: 'owner' }, { user_id: 3, username: 'priya', role: 'member' }];
    const text = (action, details, actor) => {
        const entry = Object.assign({ action: action, actor: 'staffer', actor_id: 900, details: details }, actor);
        const sentence = rules.activity_message(entry, members);
        return interpolate(sentence.message, sentence.values);
    };

    for (const action of ['plan_changed', 'comp_started', 'comp_ended']) {
        assert.doesNotMatch(text(action, { plan: 'team' }), /staffer/, action);
    }
    // apps/team/models.py Team.set_seat_limit: the owner sets the maximum size, and staff can too.
    const maya = { actor: 'maya', actor_id: 1 };
    assert.equal(text('seat_limit_changed', { seat_limit: 25, old_seat_limit: 10 }, maya), 'maya raised the team\'s maximum size to 25');
    assert.equal(text('seat_limit_changed', { seat_limit: 6, old_seat_limit: 25 }, maya), 'maya lowered the team\'s maximum size to 6');
    assert.equal(text('seat_limit_changed', { seat_limit: 40, old_seat_limit: 25 }), 'The team\'s maximum size was raised to 40');
});

test('a teammate the log names only by id is found among the members, or left out of the sentence', () => {
    const { rules, interpolate } = team_rules();
    const text = (members) => {
        // apps/team/models.py Team._end_transfer logs who was asked by id alone.
        const sentence = rules.activity_message({ action: 'transfer_cancelled', actor: 'maya', details: { user_id: 3 } }, members);
        return interpolate(sentence.message, sentence.values);
    };

    assert.equal(text([{ user_id: 3, username: 'devon' }]), 'maya cancelled the request for devon to take over the team');
    assert.equal(text([]), 'maya cancelled the request to take over the team');
});

test('the Billing tab offers a change of plan only where the web can make it', () => {
    const { rules } = team_rules();
    const owner_team = (billing, status) => ({
        role: 'owner', status: status || 'active', plan: 'team',
        members: [{ user_id: 1, username: 'maya', role: 'owner' }],
        billing: Object.assign({ comped: false, paid_through: '2026-12-27 10:00:00', pending_plan: null, monthly_price: 79 }, billing),
    });
    const state = team => plain(rules.billing_state(team));

    assert.deepEqual(state(owner_team({ provider: 'stripe' })).actions, ['change_plan', 'manage_stripe']);
    assert.deepEqual(state(owner_team({ provider: 'paypal' })).actions, ['change_plan', 'manage_paypal']);
    // A store's subscription is changed in that store; the web would refuse it (apps/team/stripe_billing.py).
    for (const provider of ['app_store', 'play']) {
        const store = state(owner_team({ provider: provider }));
        assert.deepEqual([store.store, store.actions], [true, []], provider);
    }
    const comped = state(owner_team({ provider: 'comp', comped: true, paid_through: null }));
    assert.deepEqual([comped.provider, comped.actions, comped.paid_through], ['comp', [], null]);
    // A team whose plan ended can be bought again on the web, whoever billed it before.
    const ended = state(owner_team({ provider: 'app_store' }, 'inactive'));
    assert.deepEqual([ended.ended, ended.actions], [true, ['renew']]);
    // A switch down to a plan of the owner's own ends the team; one between team plans doesn't.
    assert.equal(state(owner_team({ provider: 'stripe', pending_plan: 'pro' })).pending.ends_team, true);
    assert.equal(state(owner_team({ provider: 'stripe', pending_plan: 'team' })).pending.ends_team, false);
});

test('a teammate\'s Billing tab names the owner and the plan, with nothing to change', () => {
    const { rules } = team_rules();
    const teammate = plain(rules.billing_state({
        role: 'manager', status: 'active', plan: 'team_enterprise',
        members: [{ user_id: 2, username: 'devon', role: 'manager' }, { user_id: 1, username: 'maya', role: 'owner' }],
    }));

    assert.deepEqual([teammate.kind, teammate.owner, teammate.plan, teammate.actions], ['teammate', 'maya', 'team_enterprise', []]);
});

test('every reason the server turns a team purchase away with has a message', () => {
    const { rules } = team_rules();
    const source = read('apps/team/stripe_billing.py');
    const body = source.slice(source.indexOf('def team_purchase_refusal'), source.indexOf('\ndef ', source.indexOf('def team_purchase_refusal') + 1));
    const reasons = [...body.matchAll(/return "(\w+)"/g)].map(match => match[1]);
    assert.ok(reasons.length >= 3, 'found only ' + reasons.join(', '));

    for (const reason of reasons) {
        assert.ok(rules.purchase_refusal_message(reason), reason);
    }
    assert.equal(rules.purchase_refusal_message('not_a_reason'), null);
});

test('a server date is read as UTC', () => {
    const { rules } = team_rules();

    assert.equal(rules.parse_date('2026-12-11 21:25:54.590000').toISOString(), '2026-12-11T21:25:54.590Z');
    assert.equal(rules.parse_date('2026-12-11 21:25:54').toISOString(), '2026-12-11T21:25:54.000Z');
    assert.equal(rules.parse_date(null), null);
});

test('answers that come back out of order leave the newest change showing, and the team is read again once all are in', () => {
    const { rules } = team_rules();
    const sent = [];
    const reads = [];
    const dialog = Object.assign(Object.create(rules.prototype), {
        team: { id: 7, invites: [{ id: 1 }] },
        busy: {},
        errors: {},
        activity: {},
        render() {},
        set_status() {},
        model: {
            team_action: (action, params, success) => sent.push(success),
            fetch_team: success => reads.push(success),
        },
    });

    // reader_team.js act: a change made on its own is drawn from its own answer.
    dialog.act('name', 'rename', { name: 'Harbor Dispatch' });
    sent[0]({ code: 1, team: { id: 7, name: 'Harbor Dispatch', invites: [{ id: 1 }] } });
    assert.equal(dialog.team.name, 'Harbor Dispatch');
    assert.equal(reads.length, 0);

    // An invite goes out, then the older invite is cancelled before the first answer is back. The cancel is
    // answered first, and the invite's answer, made before the cancel, still lists the cancelled invite.
    dialog.act('invite', 'invite', { emails: 'casey@example.com' });
    dialog.act('revoke:1', 'revoke_invite', { invite_id: 1 });
    sent[2]({ code: 1, team: { id: 7, invites: [] } });
    assert.equal(reads.length, 0);
    sent[1]({ code: 1, team: { id: 7, invites: [{ id: 1 }, { id: 2 }] } });
    assert.deepEqual(plain(dialog.team.invites), []);

    assert.equal(reads.length, 1);

    // A third change goes out while that read is on its way, and fails. The read was made before it, so it is
    // not drawn, and the team is read again now that the change is in.
    dialog.act('name', 'rename', { name: '' });
    reads[0]({ team: { id: 7, invites: [{ id: 1 }, { id: 2 }] } });
    assert.deepEqual(plain(dialog.team.invites), []);
    assert.equal(reads.length, 1);
    sent[3]({ code: -1, message: 'Give the team a name.' });
    assert.equal(reads.length, 2);
    reads[1]({ team: { id: 7, invites: [{ id: 2 }] } });
    assert.deepEqual(plain(dialog.team.invites), [{ id: 2 }]);
});
