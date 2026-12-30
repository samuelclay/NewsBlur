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
// gettext's English and the team plans' shared rules (common/team_plans.js). $ answers the dialog's few lookups:
// fields maps a selector to what that field holds, and redirectPost records what the page would post.
function team_rules(fields) {
    const posted = [];
    const $ = (selector) => ({
        length: fields && selector in fields ? 1 : 0,
        val: () => fields[selector],
        text() { return this; },
        removeAttr() { return this; },
    });
    $.redirectPost = (url, data) => posted.push({ url: url, data: data });
    const context = {
        NEWSBLUR: { Modal: function () {}, SettingsDialog: {}, Globals: {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        document: { documentElement: { lang: 'en' } },
        $: $,
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_plans.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_reorganize.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return {
        rules: context.NEWSBLUR.ReaderTeam, Dialog: context.NEWSBLUR.ReaderTeam, interpolate: context.interpolate,
        plans: context.NEWSBLUR.team_plans, context: context, posted: posted,
    };
}

// team_dialog.test.js: GET /team/ for the owner at 12:00 UTC on October 15, 2027, the contract's example
// (apps/team/test_client_billing.py test_the_owner_sees_this_months_teammates_at_what_the_1st_bills_for_them).
const owner_team = () => ({
    id: 69651, name: 'deskowner\'s team', plan: 'team', status: 'active', seat_limit: 5, seats_used: 4, can_change_seat_limit: true, role: 'owner',
    members: [
        { user_id: 167, username: 'deskowner', role: 'owner' }, { user_id: 168, username: 'ana', role: 'member' },
        { user_id: 169, username: 'ben', role: 'member' }, { user_id: 170, username: 'cal', role: 'member' },
    ],
    transfer: null,
    billing: {
        currency: 'usd', provider: 'stripe', comped: false,
        month: '2027-10', month_start: 1822348800, month_end: 1825027200,
        billed_since: 1821441600, span_start: 1822348800, paid_through: 1825027200,
        last_payment: { payment_id: 34627, date: 1822352400, cents: 5100 },
        pending_plan: null,
        rates: {
            version: 1, currency: 'usd',
            team: { base_cents: 4900, teammate_cents: 600, message: 'It\'s $49 a month, plus $6 for each other teammate who reads a story that month.' },
            team_enterprise: { base_cents: 7900, teammate_cents: 900, message: 'It\'s $79 a month, plus $9 for each other teammate who reads a story that month.' },
        },
        base_cents: 4900, teammate_cents: 600,
        most_a_month_cents: 7300, most_a_month_message: 'At its maximum size of 5 people, the team costs at most $73 a month.',
        active_teammates: [
            { user_id: 168, username: 'ana', first_read_date: 1822694400, cents: 600 },
            { user_id: 169, username: 'ben', first_read_date: 1823299200, cents: 425 },
        ],
        teammates_so_far_cents: 1025, teammates_so_far_rounded_cents: 1000,
        so_far_message: 'So far this month, 2 teammates have read a story: $10 if they stay on the team until the month ends.',
        last_month: {
            month: '2027-09', span_start: 1821441600, span_end: 1822348800, status: 'billed', teammates: 1, teammates_cents: 200,
            billed_cents: 200, billed_date: 1822349100, message: 'In September, 1 teammate read a story, and $2 was billed for them.',
        },
        agreed: { username: 'deskowner', date: 1796302988, plan: 'team', rate_version: 1, seat_limit: 5 },
        next_rates: null,
    },
});

// team_dialog.test.js: a dialog made from the prototype with the drawing replaced, sending through a recorded model.
function dialog_with(loaded, team) {
    const sent = [];
    const dialog = Object.assign(Object.create(loaded.rules.prototype), {
        team: team, busy: {}, errors: {}, drafts: {}, activity: {},
        render() {},
        set_status() {},
        model: {
            team_action: (action, params, success, failure) => sent.push({ action: action, params: params, success: success, failure: failure }),
            fetch_team() {},
        },
    });
    return { dialog: dialog, sent: sent };
}

const team_sources = () => fs.readdirSync(path.join(__dirname, '../../apps/team'))
    .filter(file => file.endsWith('.py') && file != 'tests.py')
    .map(file => read('apps/team/' + file))
    .join('\n');

test('each seat shows only the controls the server lets the viewer use on it', () => {
    const { rules } = team_rules();
    const owner = { user_id: 1, role: 'owner' };
    const other_member = { user_id: 3, role: 'member' };
    const member = { user_id: 4, role: 'member' };
    const none = { change_role: false, remove: false, leave: false };
    const controls = (viewer_role, viewer_id, seat) => plain(rules.seat_controls(viewer_role, viewer_id, seat));

    // Flat-team principle: any active teammate can remove any other non-owner member; no manager role switching.
    assert.deepEqual(controls('owner', 1, owner), none);
    assert.deepEqual(controls('owner', 1, member), { change_role: false, remove: true, leave: false });
    assert.deepEqual(controls('member', 4, other_member), { change_role: false, remove: true, leave: false });
    assert.deepEqual(controls('member', 4, owner), none);
    assert.deepEqual(controls('member', 4, member), { change_role: false, remove: false, leave: true });
});

test('all active teammates can rename, invite, and read the full activity log, while only the owner initiates hand over', () => {
    const { rules, Dialog } = team_rules();
    const sections = (role, status) => plain(rules.team_sections({ role: role, status: status || 'active' }));

    assert.deepEqual(sections('owner'), {
        rename: true, invite: true, invite_managers: false, hand_over: true, leave: false, activity: true, full_activity: true,
    });
    assert.deepEqual(sections('member'), {
        rename: true, invite: true, invite_managers: false, hand_over: false, leave: true, activity: true, full_activity: true,
    });
    const tabs = role => Object.assign(Object.create(Dialog.prototype), { team: { role: role } }).visible_tabs().map(tab => tab.name);
    assert.ok(tabs('member').includes('activity'));
    assert.ok(tabs('member').includes('security'));
    assert.ok(tabs('member').includes('billing'));
    // An inactive team takes no invites (apps/team/models.py Team.invite_by_email).
    assert.equal(sections('owner', 'inactive').invite, false);
    assert.equal(sections('member', 'inactive').invite, false);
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
    // apps/team/reorganize.py logs its two actions through constants (ACTION, UNDO_ACTION): a log call whose action,
    // its third argument, is a name is read through that name's string in the team's sources, so an action added
    // the same way later is seen too, and one whose value can't be read fails here.
    const constants = new Map([...sources.matchAll(/^([A-Z][A-Z0-9_]*) = "(\w+)"$/gm)].map(match => [match[1], match[2]]));
    for (const match of sources.matchAll(/TeamActivity\.log\(\s*[\w.]+,\s*[\w.]+,\s*([A-Z][A-Z0-9_]*)\s*,/g)) {
        assert.ok(constants.has(match[1]), 'TeamActivity.log names ' + match[1] + ', whose action this test cannot read');
        actions.add(constants.get(match[1]));
    }
    assert.ok(actions.has('folders_reorganized') && actions.has('folders_reorganization_undone'), 'found only ' + [...actions].join(', '));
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
        // apps/team/reorganize.py: an apply's record and counts and who made its proposal, and an undo's outcome and
        // whose apply it undid, each person as the owner and managers are given it (contract section 8).
        reorganization_id: 1143, made_by: { user_id: 5, username: 'casey' }, applied_by: { user_id: 5, username: 'casey' },
        moved: 14, copied: 1, folders_created: 1, folders_changed: 3, folders_merged: 1, folders_removed: 1, muted: 2,
        unsubscribed: 1, added: 2, icons: 2, put_back: 12, replaced: 3, left: 2,
        // apps/team/sso_domains.py: the day a domain whose DNS record went missing loses its verification.
        unverify_date: '2027-12-10T18:00:00Z',
        // apps/team/sso_connection.py _provider_details: a single sign-on provider by its protocol and issuer's host.
        protocol: 'oidc', issuer_host: 'idp.acme.example',
        // apps/team/story_state.py set_must_read: flagging or clearing a must read logs the story's title.
        story_title: 'Waterfront overtime',
    };
    // apps/team/folder_edits.py, apps/team/sites.py and apps/team/reorganize.py count the notification rules that went
    // or moved with a folder or a site only when any did, so every action reads with those counts and without them.
    const with_rules = Object.assign({}, details, { rules: 2, rules_moved: 1, rules_removed: 1 });
    const fallback = rules.activity_message({ action: 'not_an_action', actor: 'maya', details: {} }).message;
    for (const action of actions) {
        for (const each of [details, with_rules]) {
            const sentence = rules.activity_message({ action: action, actor: 'maya', details: each }, []);
            assert.notEqual(sentence.message, fallback, action + ' has no sentence of its own');
            assert.doesNotMatch(interpolate(sentence.message, sentence.values), /undefined|%\(/, action);
        }
    }
    const flagged = rules.activity_message({ action: 'story_must_read', actor: 'maya', details: { story_title: 'Waterfront overtime' } }, []);
    assert.equal(interpolate(flagged.message, flagged.values), 'maya flagged "Waterfront overtime" as must read');
    const cleared = rules.activity_message({ action: 'story_must_read_cleared', actor: 'maya', details: { story_title: 'Waterfront overtime' } }, []);
    assert.equal(interpolate(cleared.message, cleared.values), 'maya cleared must read on "Waterfront overtime"');
});

test('a team domain\'s entries each read as a sentence naming the domain, with the daily check\'s own named by nobody', () => {
    const { rules, interpolate } = team_rules();
    const text = (action, more, actor) => {
        // apps/team/sso_domains.py _details: every entry names the domain as a person reads it.
        const details = Object.assign({ domain_id: 7, domain: 'xn--bcher-kva.de', name: 'bücher.de' }, more);
        const sentence = rules.activity_message({ action: action, actor: actor === undefined ? 'maya' : actor, details: details }, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    const sentences = [
        [text('domain_added'), 'maya added the domain bücher.de'],
        // apps/team/sso_domains.py verify_domain logs again when the owner's Verify found a failing domain's record,
        // and _recheck_domain logs it with no actor when the daily check found it.
        [text('domain_verified'), 'maya verified bücher.de'],
        [text('domain_verified', { again: true }), 'maya found bücher.de\'s DNS record again'],
        [text('domain_verified', { again: true }, null), 'bücher.de\'s DNS record was found again'],
        // The daily check's first miss logs the day the domain loses its verification, which reads in the reader's
        // own time zone and language, and an entry without it still reads whole.
        [text('domain_failing', { unverify_date: '2027-12-10T18:00:00Z' }, null),
            'NewsBlur couldn\'t find bücher.de\'s DNS record. The domain loses its verification on December 10 unless the record is back.'],
        [text('domain_failing', {}, null),
            'NewsBlur couldn\'t find bücher.de\'s DNS record. The domain will lose its verification unless the record is back.'],
        [text('domain_unverified', { days: 7 }, null), 'bücher.de lost its verification after its DNS record was missing for 7 days'],
        [text('domain_unverified', { days: 1 }, null), 'bücher.de lost its verification after its DNS record was missing for 1 day'],
        [text('domain_unverified', {}, null), 'bücher.de lost its verification after its DNS record went missing'],
        [text('domain_removed', { was_verified: true }), 'maya removed the domain bücher.de'],
    ];
    for (const [actual, expected] of sentences) {
        assert.equal(actual, expected);
        assert.doesNotMatch(actual, /undefined|null|%\(/);
    }
});

test('a team\'s single sign-on provider\'s entries each read as a sentence naming it, with the daily check\'s own named by nobody', () => {
    const { rules, interpolate } = team_rules();
    const text = (action, more, actor) => {
        // apps/team/sso_connection.py _provider_details: every entry names the provider by protocol and host.
        const details = Object.assign({ protocol: 'oidc', issuer_host: 'idp.acme.example' }, more);
        const sentence = rules.activity_message({ action: action, actor: actor === undefined ? 'maya' : actor, details: details }, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    const sentences = [
        [text('sso_provider_saved'), 'maya saved idp.acme.example as the team\'s OpenID Connect provider'],
        [text('sso_provider_saved', { protocol: 'saml' }), 'maya saved idp.acme.example as the team\'s SAML provider'],
        // An entry from a protocol this version doesn't know, or without a host, still reads whole.
        [text('sso_provider_saved', { protocol: 'other' }), 'maya saved idp.acme.example as the team\'s single sign-on provider'],
        [text('sso_provider_saved', { issuer_host: '' }), 'maya saved the team\'s single sign-on provider'],
        [text('sso_provider_removed'), 'maya removed idp.acme.example, the team\'s single sign-on provider'],
        [text('sso_provider_removed', { issuer_host: '' }), 'maya removed the team\'s single sign-on provider'],
        [text('sso_check_failing', {}, null),
            'NewsBlur couldn\'t check the single sign-on settings at idp.acme.example. Sign in keeps using the last settings that worked.'],
        [text('sso_check_failing', { issuer_host: '' }, null),
            'NewsBlur couldn\'t check the single sign-on provider\'s settings. Sign in keeps using the last settings that worked.'],
        [text('sso_check_recovered', {}, null), 'NewsBlur could check the single sign-on settings at idp.acme.example again'],
        [text('sso_check_recovered', { issuer_host: '' }, null), 'NewsBlur could check the single sign-on provider\'s settings again'],
    ];
    for (const [actual, expected] of sentences) {
        assert.equal(actual, expected);
        assert.doesNotMatch(actual, /undefined|null|%\(/);
    }
});

test('people signing in through the team\'s provider read as who joined, linked or couldn\'t join, naming someone with no account by their email\'s domain alone', () => {
    const { rules, interpolate } = team_rules();
    const text = (action, more, actor) => {
        // apps/team/sso_people.py _domain_details: an email is named by its domain alone.
        const details = Object.assign({ domain: 'xn--bcher-kva.de', name: 'bücher.de' }, more);
        const sentence = rules.activity_message({ action: action, actor: actor === undefined ? 'maya' : actor, details: details }, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    const sentences = [
        // apps/team/models.py Team.add_seat logs member_joined with how the person came.
        [text('member_joined', { role: 'member', via: 'sso' }), 'maya joined with single sign-on'],
        [text('member_joined', { role: 'member', via: 'link' }), 'maya joined with the join link'],
        [text('member_joined', { role: 'member', via: 'email' }), 'maya joined from an email invite'],
        [text('sso_linked'), 'maya linked their account to single sign-on'],
        [text('sso_join_refused', { reason: 'seat_limit' }), 'maya couldn\'t join because the team is full'],
        [text('sso_join_refused', { reason: 'seat_limit' }, null), 'Someone from bücher.de couldn\'t join because the team is full'],
        [text('sso_join_refused', { reason: 'seat_limit', domain: null, name: null }, null), 'Someone couldn\'t join because the team is full'],
        [text('sso_join_refused', { reason: 'joining_off' }),
            'maya signed in with single sign-on but didn\'t join, since joining at first sign in is off'],
        [text('sso_join_refused', { reason: 'joining_off' }, null),
            'Someone from bücher.de signed in with single sign-on but didn\'t join, since joining at first sign in is off'],
        [text('sso_join_refused', { reason: 'joining_off', name: null }, null),
            'Someone signed in with single sign-on but didn\'t join, since joining at first sign in is off'],
    ];
    for (const [actual, expected] of sentences) {
        assert.equal(actual, expected);
        assert.doesNotMatch(actual, /undefined|null|%\(/);
    }
});

test('the owner turning joining at first sign in on or off reads as who and which way', () => {
    const { rules, interpolate } = team_rules();
    const text = (details) => {
        // apps/team/sso_connection.py set_joining logs whether joining is now on.
        const sentence = rules.activity_message({ action: 'sso_joining_changed', actor: 'maya', details: details }, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    const sentences = [
        [text({ join_on_sign_in: true }), 'maya let people join at first sign in'],
        [text({ join_on_sign_in: false }), 'maya turned off joining at first sign in'],
        // An entry without the value still reads whole.
        [text({}), 'maya changed who joins at first sign in'],
    ];
    for (const [actual, expected] of sentences) {
        assert.equal(actual, expected);
        assert.doesNotMatch(actual, /undefined|null|%\(/);
    }
});

test('the owner requiring single sign-on, or stopping, reads as who, which way and for how many teammates', () => {
    const { rules, interpolate } = team_rules();
    const text = (action, details) => {
        // apps/team/sso_require.py set_required logs how many teammates the switch covered.
        const sentence = rules.activity_message({ action: action, actor: 'maya', details: details }, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    const sentences = [
        [text('require_sso_on', { teammates: 12 }), 'maya required single sign-on for 12 teammates'],
        [text('require_sso_on', { teammates: 1 }), 'maya required single sign-on for 1 teammate'],
        [text('require_sso_on', { teammates: 0 }), 'maya required single sign-on for 0 teammates'],
        // An entry without the count still reads whole.
        [text('require_sso_on', {}), 'maya required single sign-on'],
        [text('require_sso_off', { teammates: 12 }), 'maya stopped requiring single sign-on'],
    ];
    for (const [actual, expected] of sentences) {
        assert.equal(actual, expected);
        assert.doesNotMatch(actual, /undefined|null|%\(/);
    }
});

test('the owner setting how long teammates stay signed in reads as who and how long', () => {
    const { rules, interpolate } = team_rules();
    const text = (details) => {
        // apps/team/sso_sessions.py set_session_days logs the days before and after, null being no limit.
        const sentence = rules.activity_message({ action: 'session_days_changed', actor: 'maya', details: details }, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    const sentences = [
        [text({ old_days: null, days: 30 }), 'maya made teammates sign in again after 30 days'],
        [text({ old_days: 30, days: 1 }), 'maya made teammates sign in again after 1 day'],
        [text({ old_days: 7, days: null }), 'maya stopped limiting how long teammates stay signed in'],
        // An entry without the value still reads whole.
        [text({}), 'maya changed how long teammates stay signed in'],
    ];
    for (const [actual, expected] of sentences) {
        assert.equal(actual, expected);
        assert.doesNotMatch(actual, /undefined|null|%\(/);
    }
});

test('a removal or a leave that closed an account single sign-on made says so, and one that didn\'t reads as before', () => {
    const { rules, interpolate } = team_rules();
    const text = (action, details) => {
        // apps/team/sso_accounts.py close_account adds account_closed to the removal's or the leave's entry.
        const sentence = rules.activity_message({ action: action, actor: 'maya', details: details }, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    const sentences = [
        [text('member_removed', { user_id: 5, username: 'casey', account_closed: true }), 'maya removed casey and their account was closed'],
        [text('member_removed', { user_id: 5, username: 'casey' }), 'maya removed casey'],
        [text('member_left', { account_closed: true }), 'maya left the team and their account was closed'],
        [text('member_left', {}), 'maya left the team'],
    ];
    for (const [actual, expected] of sentences) {
        assert.equal(actual, expected);
    }
});

test('the team\'s directory reads as the one who removed, turned on and turned off, never as a person', () => {
    const { rules, interpolate } = team_rules();
    const text = (action, details, actor) => {
        // apps/team/scim.py: a seat the directory ended is logged with no actor and via scim, as is the owner it kept.
        const sentence = rules.activity_message({ action: action, actor: actor, details: details }, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    const sentences = [
        [text('member_removed', { user_id: 5, username: 'casey', via: 'scim' }, null), 'Your directory removed casey'],
        [text('member_removed', { user_id: 5, username: 'casey', via: 'scim', account_closed: true }, null),
            'Your directory removed casey and their account was closed'],
        // A manager's removal reads as before.
        [text('member_removed', { user_id: 5, username: 'casey' }, 'maya'), 'maya removed casey'],
        [text('scim_owner_kept', { user_id: 1, username: 'maya' }, null), 'Your directory turned off maya, who owns the team and stays on it'],
        [text('scim_token_made', { replaced: false }, 'maya'), 'maya turned on SCIM'],
        [text('scim_token_made', { replaced: true }, 'maya'), 'maya made a new SCIM token, and the old one stopped working'],
        [text('scim_turned_off', { provider_removed: false }, 'maya'), 'maya turned off SCIM'],
        [text('scim_turned_off', { provider_removed: true }, 'maya'), 'maya removed the single sign-on provider, which turned off SCIM'],
    ];
    for (const [actual, expected] of sentences) {
        assert.equal(actual, expected);
        assert.doesNotMatch(actual, /undefined|null|Someone|%\(/);
    }
});

// team_dialog.test.js: the sentences GET /team/ carries for the Leave and Remove confirmations on a team where a seat's
// end closes an account its single sign-on made (apps/team/sso_accounts.py) or signs the person out
// (apps/team/sso_sessions.py).
const LEAVING_CLOSES = 'This account was made by Harbor Dispatch\'s single sign-on, so leaving closes it. Your sites and folders are kept.';
const REMOVAL_CLOSES = 'Their account was made by your single sign-on, so removing them also closes it. Their sites and folders are kept.';
const REMOVAL_SIGNS_OUT = 'Removing them also signs them out of NewsBlur on every device they signed in on since NewsBlur added single sign-on, and disconnects the apps they connected to their account.';

test('leaving an account the team\'s single sign-on made says it closes, in the row and under the question, and asks to leave and close it, and anyone else\'s Leave reads as before', () => {
    const { rules, interpolate } = team_rules();
    const leave = (keys) => {
        const confirmation = rules.leave_confirmation(Object.assign({ id: 7, name: 'Harbor Dispatch', role: 'member' }, keys));
        return {
            hint: confirmation.hint,
            question: interpolate(confirmation.question, confirmation.values),
            sentences: plain(confirmation.sentences),
            button: confirmation.button,
        };
    };
    const as_before = {
        hint: 'Your account goes back to its own plan right away. On the free plan, your sites are muted until you pick the 64 to keep.',
        question: 'Leave Harbor Dispatch now?',
        sentences: [],
        button: 'Leave',
    };

    assert.deepEqual(leave({ leaving_closes_account: LEAVING_CLOSES }), {
        hint: LEAVING_CLOSES,
        question: 'Leave Harbor Dispatch now?',
        sentences: [LEAVING_CLOSES],
        button: 'Leave and close it',
    });
    assert.deepEqual(leave({ leaving_closes_account: null }), as_before);
    // A payload from a server that sends no such key reads as one where leaving closes nothing.
    assert.deepEqual(leave({}), as_before);
});

test('removing a teammate whose account the team\'s single sign-on made says it closes in place of its plan, the signing out sentence comes last for every teammate, and a team without either reads as before', () => {
    const { rules, interpolate } = team_rules();
    const casey = { user_id: 5, username: 'casey', role: 'member' };
    const priya = { user_id: 6, username: 'priya', role: 'member' };
    const remove = (keys, member) => {
        const confirmation = rules.remove_confirmation(Object.assign({ id: 7, name: 'Harbor Dispatch', role: 'owner' }, keys), member);
        assert.equal(confirmation.button, 'Remove');
        return [interpolate(confirmation.question, confirmation.values)].concat(plain(confirmation.sentences));
    };
    const as_before = 'Remove priya from the team? Their account goes back to its own plan right away.';
    const closes = { user_ids: [5], message: REMOVAL_CLOSES };

    // A team where a removal signs out and closes the accounts its single sign-on made.
    assert.deepEqual(remove({ removal_signs_out: REMOVAL_SIGNS_OUT, removal_closes_account: closes }, casey),
        ['Remove casey from the team?', REMOVAL_CLOSES, REMOVAL_SIGNS_OUT]);
    assert.deepEqual(remove({ removal_signs_out: REMOVAL_SIGNS_OUT, removal_closes_account: closes }, priya),
        [as_before, REMOVAL_SIGNS_OUT]);
    // A team where a removal signs out and no account was made by its single sign-on.
    assert.deepEqual(remove({ removal_signs_out: REMOVAL_SIGNS_OUT, removal_closes_account: { user_ids: [], message: REMOVAL_CLOSES } }, casey),
        ['Remove casey from the team? Their account goes back to its own plan right away.', REMOVAL_SIGNS_OUT]);
    // A team where a removal does neither, and a payload from a server that sends neither key.
    assert.deepEqual(remove({ removal_signs_out: null, removal_closes_account: null }, priya), [as_before]);
    assert.deepEqual(remove({}, priya), [as_before]);
});

test('the server\'s sentences in the Leave and Remove confirmations are shown as they come, while the dialog\'s own words are translated', () => {
    const { rules, context } = team_rules();
    // team_dialog.test.js: a gettext that marks what it translates, and the server's sentences already in French.
    context.gettext = text => '<' + text + '>';
    const leaving = 'Ce compte a été créé par l\'authentification unique de Harbor Dispatch, donc partir le ferme. Vos sites et dossiers sont conservés.';
    const closing = 'Son compte a été créé par votre authentification unique, donc le retirer le ferme aussi. Ses sites et dossiers sont conservés.';
    const signing_out = 'Le retirer le déconnecte aussi de NewsBlur sur chaque appareil, et déconnecte les applications liées à son compte.';

    const leave = rules.leave_confirmation({ id: 7, name: 'Harbor Dispatch', role: 'member', leaving_closes_account: leaving });
    assert.equal(leave.hint, leaving);
    assert.deepEqual(plain(leave.sentences), [leaving]);
    assert.equal(leave.question, '<Leave %(team)s now?>');
    assert.equal(leave.button, '<Leave and close it>');

    const remove = rules.remove_confirmation({
        id: 7, name: 'Harbor Dispatch', role: 'owner', removal_signs_out: signing_out, removal_closes_account: { user_ids: [5], message: closing },
    }, { user_id: 5, username: 'casey', role: 'member' });
    assert.deepEqual(plain(remove.sentences), [closing, signing_out]);
    assert.equal(remove.question, '<Remove %(username)s from the team?>');
    assert.equal(remove.button, '<Remove>');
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

test('staff helping someone whose account the team closed read as NewsBlur staff, naming that person and never the staff member', () => {
    const { rules, interpolate } = team_rules();
    // apps/team/sso_recovery.py staff_send_closed_sites and staff_open_closed_account log the closed account by id
    // and username, with the staff member as actor.
    for (const action of ['staff_sent_closed_sites', 'staff_opened_closed_account']) {
        const sentence = rules.activity_message(
            { action: action, actor: 'staffer', actor_id: 900, details: { user_id: 3, username: 'priya' } }, []);
        const text = interpolate(sentence.message, sentence.values);
        assert.match(text, /^NewsBlur staff .*priya/, action);
        assert.doesNotMatch(text, /staffer/, action);
    }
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
    const team_with = (billing, status) => ({
        role: 'owner', status: status || 'active', plan: 'team',
        members: [{ user_id: 1, username: 'maya', role: 'owner' }],
        billing: Object.assign({ comped: false, paid_through: 1798761600, pending_plan: null }, billing),
    });
    const state = team => plain(rules.billing_state(team));

    // apps/team/models.py Team.PROVIDER_CHOICES: Stripe bills a team, or NewsBlur comps it.
    assert.deepEqual(state(team_with({ provider: 'stripe' })).actions, ['change_plan', 'manage_stripe']);
    const comped = state(team_with({ provider: 'comp', comped: true, paid_through: null }));
    assert.deepEqual([comped.provider, comped.actions, comped.paid_through], ['comp', [], null]);
    // A team whose plan ended can be bought again on the web.
    const ended = state(team_with({ provider: 'stripe' }, 'inactive'));
    assert.deepEqual([ended.ended, ended.actions], [true, ['renew']]);
    // A switch down to a plan of the owner's own ends the team; one between team plans doesn't.
    assert.equal(state(team_with({ provider: 'stripe', pending_plan: 'pro' })).pending.ends_team, true);
    assert.equal(state(team_with({ provider: 'stripe', pending_plan: 'team' })).pending.ends_team, false);
});

test('all active teammates have a Billing tab and see team billing when present', () => {
    const { rules, Dialog } = team_rules();
    const tabs = role => Object.assign(Object.create(Dialog.prototype), { team: { role: role } }).visible_tabs().map(tab => tab.name);

    assert.ok(tabs('owner').includes('billing'));
    assert.ok(tabs('member').includes('billing'));
    assert.equal(rules.billing_state(owner_team()).kind, 'owner');
    assert.equal(rules.billing_state(Object.assign(owner_team(), { role: 'member' })).kind, 'owner');
    assert.equal(rules.billing_state(Object.assign(owner_team(), { billing: null })).kind, 'teammate');
});

test('the Billing tab reads its times as Unix seconds and names each month from its "YYYY-MM", so a reader west of UTC sees the right month', () => {
    const { rules, plans } = team_rules();
    const team = owner_team();

    // apps/team/client_billing.py: paid_through is 00:00 UTC on November 1, 2027, in Unix seconds.
    assert.equal(rules.billing_state(team).paid_through.toISOString(), '2027-11-01T00:00:00.000Z');
    assert.equal(rules.unix_date(team.billing.last_payment.date).toISOString(), '2027-10-01T01:00:00.000Z');
    // October's month_start is still September 30 in California, where these tests run; the month is named from
    // "2027-10" on the UTC calendar team billing runs on.
    assert.equal(plans.format_month(team.billing.month, 'en'), 'October 2027');
    assert.equal(plans.format_month(team.billing.last_month.month, 'en'), 'September 2027');
    assert.equal(plans.format_month('2028-01', 'en'), 'January 2028');
});

test('the size control shows the server\'s sentence at the team\'s size and the contract\'s formula at any other, and none for a comp', () => {
    const { rules } = team_rules();
    const team = owner_team();
    const most = typed => plain(rules.seat_limit_most(team, typed, 'en'));

    assert.deepEqual(most('5'), { size: 5, cents: 7300, message: 'At its maximum size of 5 people, the team costs at most $73 a month.' });
    // apps/team/client_billing.py owner_billing: base + (size - 1) x teammate, at this month's rates.
    assert.deepEqual(most('7'), { size: 7, cents: 8500, message: 'At a maximum size of 7 people, the team costs at most $85 a month.' });
    assert.deepEqual(most('1'), { size: 1, cents: 4900, message: 'At a maximum size of 1 person, the team costs at most $49 a month.' });
    for (const typed of ['', '0', '2.5', 'many']) assert.equal(most(typed), null, typed);
    const comp = Object.assign(owner_team(), { billing: Object.assign(owner_team().billing, { comped: true, base_cents: 0, teammate_cents: 0, most_a_month_cents: 0, most_a_month_message: null }) });
    assert.equal(rules.seat_limit_most(comp, '7', 'en'), null);
});

test('the size control takes a maximum size up to the largest the server takes and no larger, says why, and sends nothing past it', () => {
    const fields = { '.NB-team-seat-limit-input': '2147483648' };
    const loaded = team_rules(fields);
    // apps/team/models.py Team.canonical: max_seat_limit beside seat_limit.
    const team = Object.assign(owner_team(), { max_seat_limit: 2147483647 });
    const { dialog, sent } = dialog_with(loaded, team);

    const above = plain(loaded.rules.seat_limit_most(team, '2147483648', 'en'));
    assert.deepEqual(above, { size: null, cents: null, too_large: true, message: 'The largest maximum size a team can have is 2,147,483,647 people.' });
    assert.equal(dialog.seat_limit_changed('2147483648'), false);
    dialog.save_seat_limit();
    assert.deepEqual(sent, []);
    // A comp has no money to show, but is told the same.
    const comp = Object.assign(owner_team(), { max_seat_limit: 2147483647, billing: Object.assign(owner_team().billing, { comped: true }) });
    assert.equal(loaded.rules.seat_limit_most(comp, '2147483648', 'en').too_large, true);

    assert.equal(loaded.rules.seat_limit_most(team, '2147483647', 'en').too_large, undefined);
    assert.equal(dialog.seat_limit_changed('2147483647'), true);
    fields['.NB-team-seat-limit-input'] = '2147483647';
    dialog.save_seat_limit();
    assert.deepEqual(plain(sent.map(change => change.params)), [{ team_id: 69651, seat_limit: '2147483647' }]);
});

test('the owner\'s size control sends what was typed, keeps the team\'s size when the server refuses, and shows the refusal in the server\'s words', () => {
    const fields = { '.NB-team-seat-limit-input': ' 3 ' };
    const loaded = team_rules(fields);
    const { dialog, sent } = dialog_with(loaded, owner_team());

    dialog.save_seat_limit();
    assert.deepEqual(plain(sent.map(change => [change.action, change.params])), [['seat_limit', { team_id: 69651, seat_limit: '3' }]]);
    // apps/team/views.py seat_limit: four seats are held, so three is refused.
    const refusal = { code: -1, reason: 'seat_limit_below_seats', message: 'The team has more teammates than that. Remove some first.' };
    sent[0].success(refusal);
    assert.equal(dialog.team.seat_limit, 5);
    assert.equal(dialog.errors.seat_limit, refusal.message);

    // Nothing to send for the size the team has, or for an empty field.
    fields['.NB-team-seat-limit-input'] = '5';
    dialog.save_seat_limit();
    fields['.NB-team-seat-limit-input'] = '';
    dialog.save_seat_limit();
    assert.equal(sent.length, 1);

    // What the server answers with is the team the dialog shows.
    fields['.NB-team-seat-limit-input'] = '12';
    dialog.save_seat_limit();
    sent[1].success({ code: 1, team: Object.assign(owner_team(), { seat_limit: 12 }) });
    assert.equal(dialog.team.seat_limit, 12);
    assert.equal(dialog.errors.seat_limit, undefined);
});

test('a refused team purchase is told in the server\'s own words, whatever the reason, and nothing is shown without them', () => {
    const { rules } = team_rules();
    // apps/team/client_billing.py PURCHASE_MESSAGES: every reason a checkout or switch is sent back with.
    const source = read('apps/team/client_billing.py');
    const body = source.slice(source.indexOf('PURCHASE_MESSAGES = {'), source.indexOf('\n}\n', source.indexOf('PURCHASE_MESSAGES = {')));
    const reasons = [...body.matchAll(/^    "(\w+)":/gm)].map(match => match[1]);
    assert.ok(reasons.length >= 10, 'found only ' + reasons.join(', '));

    for (const reason of reasons) {
        const refusal = { reason: reason, message: 'What the server says about ' + reason + '.', retry_at: null };
        assert.equal(rules.purchase_notice(reason, refusal), refusal.message, reason);
    }
    // templates/base.html writes null for an address the server gave no reason for.
    assert.equal(rules.purchase_notice('call_us', null), null);
    assert.equal(rules.purchase_notice(null, { reason: 'on_team', message: 'You can only be on one team at a time.' }), null);
});

test('a paid take over\'s Accept and pay goes to the checkout at once with the request\'s rate version and size, agreeing to its rates as it is pressed, a comp is accepted in the dialog, and a missing price is no comp', () => {
    const transfer = { plan: 'team', pending_owner: 'ana', is_pending_owner: true, expire_date: '2027-10-20 12:00:00', currency: 'usd',
        base_cents: 5500, teammate_cents: 700, rate_version: 2, seat_limit: 5, message: 'It\'s $55 a month, plus $7 for each other teammate who reads a story that month. The team keeps its maximum size of 5 people.' };
    const take_over = (fields, globals) => {
        const loaded = team_rules();
        Object.assign(loaded.context.NEWSBLUR.Globals, globals);
        const made = dialog_with(loaded, Object.assign(owner_team(), { role: 'member', billing: undefined, transfer: Object.assign({}, transfer, fields) }));
        return Object.assign(made, { posted: loaded.posted });
    };

    // PREMIUM_TEAM.md, Decided on 2026-12-03: pressing the button is the agreement, so the first press of a paid
    // take over outside the half hour goes to the checkout with the plan agreed to, the rate version the request
    // showed and the team's size.
    const paid = take_over({});
    paid.dialog.accept_transfer();
    assert.deepEqual(plain(paid.posted), [{
        url: '/profile/switch_stripe_subscription',
        data: { plan: 'team', agreed_plan: 'team', agreed_rate_version: 2, seat_limit: 5 },
    }]);
    assert.deepEqual(paid.sent, []);

    // In the half hour before a 1st nothing goes to Stripe (templates/base.html team_month_turning).
    const now = Date.now() / 1000;
    const turning = take_over({}, { team_month_turning: { from: now - 60, until: now + 600, message: 'Try again after 7:00pm.' } });
    turning.dialog.accept_transfer();
    assert.deepEqual(turning.posted, []);

    // apps/team/client_billing.py transfer_terms: a comp has no rate version and costs 0 and 0.
    const comp = take_over({ base_cents: 0, teammate_cents: 0, rate_version: null, message: 'The team\'s plan is free, so there\'s nothing to pay.' });
    comp.dialog.accept_transfer();
    assert.deepEqual([comp.posted, comp.sent.map(change => change.action)], [[], ['accept_transfer']]);

    // A request whose price didn't reach the page goes to the checkout, which the server answers in its own words.
    const unpriced = take_over({ base_cents: undefined, teammate_cents: undefined, rate_version: undefined, message: undefined });
    unpriced.dialog.accept_transfer();
    assert.deepEqual([unpriced.posted.length, unpriced.sent], [1, []]);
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

// team_dialog.test.js: a stand in for $.make, keeping each element's text and children, for the few tests that read
// what the dialog draws.
function element(tag, attributes, children) {
    const node = { tag: tag, kids: [], own: '' };
    node.text = value => {
        if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
        node.own = String(value);
        return node;
    };
    node.attr = () => node;
    node[0] = node;
    const add = items => [].concat(items).flat(Infinity).forEach(item => { if (item || item === 0) node.kids.push(item); });
    if (typeof attributes == 'string') node.own = attributes;
    else if (Array.isArray(attributes)) add(attributes);
    if (typeof children == 'string') node.own = children;
    else if (Array.isArray(children)) add(children);
    return node;
}

// team_dialog.test.js: an Activity entry of the team's reorganization with AI as the owner and managers are given it
// (contract section 8, apps/team/reorganize.py ACTION and UNDO_ACTION).
const reorganized = (fields, counts) => Object.assign({
    id: 922964, action: 'folders_reorganized', actor: 'devon', actor_id: 2, date: '2026-12-05 20:57:35.131109',
    details: Object.assign({ reorganization_id: 1143, proposal_id: 'p1', made_by: { user_id: 2, username: 'devon' },
        moved: 0, copied: 0, folders_created: 0, folders_changed: 0, folders_merged: 0, folders_removed: 0, muted: 0,
        unsubscribed: 0, added: 0, icons: 0 }, counts),
    undoable: true, undo_until: '2026-12-12 20:57:35.129915',
}, fields);

test('an AI reorganization of the team\'s folders and its undo each read as a sentence of their own, naming who did it and whose it was', () => {
    const { rules, interpolate } = team_rules();
    const text = entry => {
        const sentence = rules.activity_message(entry, [], 'owner');
        return interpolate(sentence.message, sentence.values);
    };
    const counts = { moved: 14, folders_changed: 3, muted: 2 };
    // Its counts that aren't 0, in the applied screen's order, from the applier's own proposal or another's.
    assert.equal(text(reorganized({}, counts)), 'devon reorganized the team\'s folders with AI: 14 sites moved, 3 folders renamed or moved, 2 dead sites muted');
    assert.equal(text(reorganized({}, Object.assign({ made_by: { user_id: 1, username: 'maya' } }, counts))),
        'devon reorganized the team\'s folders with AI, from a proposal maya made: 14 sites moved, 3 folders renamed or moved, 2 dead sites muted');
    // A proposal by an account deleted since, and an applier deleted since.
    assert.equal(text(reorganized({}, Object.assign({ made_by: null }, counts))), 'devon reorganized the team\'s folders with AI: 14 sites moved, 3 folders renamed or moved, 2 dead sites muted');
    assert.equal(text(reorganized({ actor: null, actor_id: null }, Object.assign({ added: 1, icons: 1 }))),
        'Someone reorganized the team\'s folders with AI, from a proposal devon made: 1 new site followed, 1 new folder icon');
    assert.equal(text(reorganized({}, {})), 'devon applied an AI reorganization of the team\'s folders, and nothing changed');

    const undone = (applied_by, replaced, left) => ({
        id: 922965, action: 'folders_reorganization_undone', actor: 'maya', actor_id: 1, date: '2026-12-05 21:10:00.000000',
        details: { reorganization_id: 1143, applied_by: applied_by, put_back: 12, replaced: replaced, left: left },
    });
    assert.equal(text(undone({ user_id: 2, username: 'devon' }, 3, 2)),
        'maya undid devon\'s AI reorganization of the team\'s folders. It replaced 3 changes teammates made since. 2 changes couldn\'t be put back.');
    assert.equal(text(undone({ user_id: 1, username: 'maya' }, 1, 1)),
        'maya undid the AI reorganization of the team\'s folders they had applied. It replaced 1 change a teammate made since. 1 change couldn\'t be put back.');
    assert.equal(text(undone(null, 0, 0)), 'maya undid an AI reorganization of the team\'s folders.');
});

test('Undo of the team\'s reorganization is offered to every active teammate on the entry the server says can be undone, until a last day read as UTC', () => {
    const { rules } = team_rules();
    const owner = { role: 'owner', status: 'active' };
    const member = { role: 'member', status: 'active' };
    assert.equal(rules.reorganize_undo_offered(reorganized(), owner), true);
    assert.equal(rules.reorganize_undo_offered(reorganized(), member), true);
    assert.equal(rules.reorganize_undo_offered(reorganized({ undoable: false, undo_until: null }), owner), false);
    assert.equal(rules.reorganize_undo_offered({ action: 'folders_reorganization_undone', undoable: true, details: { reorganization_id: 1143 } }, owner), false);
    assert.equal(rules.reorganize_undo_until(reorganized()).getTime(), Date.UTC(2026, 11, 12, 20, 57, 35, 129));
});

test('Undo of the team\'s reorganization sends the entry\'s reorganization_id, tells its answer in the Organize sites dialog\'s words, and shows a refusal\'s message', () => {
    const loaded = team_rules();
    loaded.context.$.make = element;
    loaded.context.NEWSBLUR.utils = {
        interpolate_nodes: (message, nodes) => [message.replace(/%\((\w+)\)s/g, (match, name) => (typeof nodes[name] == 'string' ? nodes[name] : nodes[name].text()))],
    };
    const { dialog, sent } = dialog_with(loaded, { id: 939500, name: 'Harbor Dispatch', role: 'manager', status: 'active', members: [] });
    const reads = [];
    dialog.load_activity = page => reads.push(page);

    // Its Undo says until when, and that any manager can undo it, not the viewer alone.
    // (format_moment names the year only outside the current one.)
    assert.match(dialog.make_reorganize_undo(reorganized(), 'reorganize:1143').text(),
        /^UndoYou or any manager can undo this until Dec 12, (2026, )?12:57 PM\.$/);

    dialog.undo_reorganize(1143);
    assert.equal(sent[0].action, 'undo_reorganize');
    assert.deepEqual(plain(sent[0].params), { team_id: 939500, reorganization_id: 1143 });

    const outcome = { put_back: 12, replaced: 3, left: 2, left_items: [{ kind: 'site', feed_id: 7, reason: 'left_team' },
        { kind: 'folder', folder_id: 9, reason: 'kept_for_teammates' }], renamed: [{ folder_id: 4, title: 'Design (2)' }] };
    sent[0].success(Object.assign({ code: 1 }, outcome));
    assert.deepEqual(reads, [1]);
    const shared = loaded.context.NEWSBLUR.team_reorganize;
    const words = plain(shared.undo_lines(outcome)).filter(line => line[1] > 0).map(line => loaded.interpolate(line[2], { count: line[1] }));
    assert.deepEqual(plain(dialog.make_reorganize_outcome(dialog.activity.reorganize_outcome).kids[1].kids.map(item => item.text())),
        words.concat(['A folder came back as “Design (2)”, since its old name is taken now.']));
    assert.deepEqual(words, ['12 folders and sites went back to how they were', '3 of them went back over changes teammates made since',
        '1 site wasn\'t put back, since the team stopped following it or it is gone',
        '1 folder the reorganization made stays, since it holds what a teammate put there']);

    dialog.undo_reorganize(1142);
    sent[1].success({ code: -1, reason: 'superseded', message: 'A later reorganization of the team\'s folders stands, so this one can\'t be undone.' });
    assert.equal(dialog.errors['reorganize:1142'], 'A later reorganization of the team\'s folders stands, so this one can\'t be undone.');
    assert.deepEqual(reads, [1, 1]);
});

test('Team dialog sidebar groups all 13 screens into 4 sections with existing noun SVG icons', () => {
    const loaded = team_rules();
    const sections = plain(loaded.rules.tab_sections());
    assert.deepEqual(
        sections.map(s => [s.id, s.title, s.tabs.map(t => t.name)]),
        [
            ['team', 'Team', ['members', 'groups', 'activity']],
            ['content', 'Content', ['folders', 'sources', 'search_ai', 'digests']],
            ['monitoring', 'Monitoring', ['coverage', 'notifications', 'usage']],
            ['settings', 'Settings', ['integrations', 'security', 'billing']],
        ]
    );
    const icons_dir = path.join(__dirname, '../../media/embed/icons/nouns');
    for (const section of sections) {
        for (const tab of section.tabs) {
            assert.ok(fs.existsSync(path.join(icons_dir, tab.icon)), `Missing sidebar icon: ${tab.icon}`);
        }
    }
    const { dialog } = dialog_with(loaded, owner_team());
    const flat = dialog.tabs();
    assert.equal(flat.length, 13);
    assert.deepEqual(
        plain(flat.map(t => t.name)),
        ['members', 'groups', 'activity', 'folders', 'sources', 'search_ai', 'digests', 'coverage', 'notifications', 'usage', 'integrations', 'security', 'billing']
    );
    for (const tab of flat) {
        assert.equal(typeof tab.make, 'function', `Tab ${tab.name} missing make function`);
    }
});
