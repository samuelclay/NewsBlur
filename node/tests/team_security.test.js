const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_security.test.js: the server's dates are UTC, so the tests run away from UTC to tell a date read as UTC from one
// read as local time.
process.env.TZ = 'America/Los_Angeles';

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));
const gettext = text => text;
const ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
const interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));
const spaced = text => text.replace(/\s+/g, ' ');
const utc = date => date.toISOString().replace(/\.\d+Z$/, 'Z');

// team_security.test.js: Harbor Dispatch's teammates, as GET /team/ lists them.
const MEMBERS = [
    { user_id: 23, username: 'maya', role: 'owner' }, { user_id: 24, username: 'devon', role: 'manager' },
    { user_id: 25, username: 'priya', role: 'member' }, { user_id: 26, username: 'jordan', role: 'member' },
    { user_id: 27, username: 'noor', role: 'member' },
];

// team_security.test.js: a stand in for $.make keeping each element's attributes, text and children, so a test reads
// what the dialog draws. find lists every element under it carrying a class. markup marks an element whose own text
// went in as HTML (.html, or a string handed to $.make, which jquery.newsblur.js sets with .html).
function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [], own: '', length: 1, markup: false };
    node[0] = node;
    node.text = value => {
        if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
        node.own = String(value);
        node.markup = false;
        return node;
    };
    node.html = value => { node.own = String(value); node.markup = true; return node; };
    node.attr = (name, value) => {
        if (typeof name == 'object') Object.assign(node.attrs, name);
        else if (value === undefined) return node.attrs[name];
        else node.attrs[name] = value;
        return node;
    };
    node.prop = (name, value) => {
        if (value === undefined) return node.attrs[name];
        node.attrs[name] = value;
        return node;
    };
    node.val = value => {
        if (value === undefined) return node.attrs.value || '';
        node.attrs.value = String(value);
        return node;
    };
    node.removeAttr = name => { delete node.attrs[name]; return node; };
    node.addClass = name => { node.attrs.className = (node.attrs.className || '') + ' ' + name; return node; };
    node.classes = () => String(node.attrs.className || '').split(' ').filter(Boolean);
    node.find = class_name => node.kids.filter(kid => typeof kid != 'string').flatMap(kid =>
        (kid.classes().includes(class_name) ? [kid] : []).concat(kid.find(class_name)));
    node.all = () => node.kids.filter(kid => typeof kid != 'string').flatMap(kid => [kid].concat(kid.all()));
    node.closest = () => ({ find: () => [] });
    const add = items => [].concat(items).flat(Infinity).forEach(item => { if (item || item === 0) node.kids.push(item); });
    node.append = (...items) => { add(items); return node; };
    const take = value => {
        if (typeof value == 'string') {
            node.own = value;
            node.markup = true;
        } else if (Array.isArray(value)) add(value);
        else if (value && value.tag) add([value]);
        else if (value) Object.assign(node.attrs, value);
    };
    take(attributes);
    if (children !== undefined) take(children);
    return node;
}

// team_security.test.js: the Security tab's rules (media/js/newsblur/common/team_security.js) and the team dialog
// (media/js/newsblur/reader/reader_team.js, with common/settings_dialog.js's rows and cards,
// common/team_notifications.js's state marks and common/team_read_status.js's "how long ago") on the underscore the
// reader ships, with gettext's English.
function security_context() {
    const context = {
        NEWSBLUR: {
            Modal: function () {}, Globals: {}, Preferences: {},
            PreferencesArt: { draw: () => '' },
            utils: {
                hide_tip() {},
                interpolate_nodes: (message, nodes) => message.split(/(%\(\w+\)s)/).filter(Boolean).map(part => {
                    const match = part.match(/^%\((\w+)\)s$/);
                    return match ? nodes[match[1]] : part;
                }),
            },
        },
        gettext, ngettext, interpolate,
        document: { documentElement: { lang: 'en' } },
        setTimeout: () => 0,
        clearTimeout: () => {},
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_read_status.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_security.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

const DAY = 24 * 60 * 60 * 1000;
const NOW = Date.now();
const iso = days => utc(new Date(NOW + days * DAY));

// team_security.test.js: a domain as GET /team/sso lists it (apps/team/sso_views.py), for the owner.
const domain = (domain_id, name, encoded, state, fields) => Object.assign({
    domain_id: domain_id, domain: encoded, name: name, state: state,
    record_name: '_newsblur.' + encoded, record_value: 'newsblur-verification=7Qk2xV9mR4tLp8sZ3wN6yB1cF5hJ0dGa',
    added_by: { user_id: 23, username: 'maya' }, added_date: iso(-20),
    verified_date: null, last_checked_date: iso(-1), failing_since: null, unverify_date: null,
}, fields);

// team_security.test.js: Harbor Dispatch's four domains, one in each state, the last an internationalized name.
const four = () => [
    domain(7, 'harbordispatch.com', 'harbordispatch.com', 'verified', { verified_date: iso(-18) }),
    domain(8, 'harbor-dispatch.co.uk', 'harbor-dispatch.co.uk', 'waiting'),
    domain(9, 'harbordispatch.io', 'harbordispatch.io', 'failing', { verified_date: iso(-30), failing_since: iso(-7), unverify_date: iso(1) }),
    domain(10, 'bücher.de', 'xn--bcher-kva.de', 'lost', { verified_date: iso(-40), failing_since: iso(-16) }),
];

const SAML_DETAILS = {
    entity_id: 'https://www.newsblur.com/sso/saml/k3j9x0q2m7v1c8ab/metadata',
    acs_url: 'https://www.newsblur.com/sso/saml/k3j9x0q2m7v1c8ab/acs',
    sign_on_url: 'https://www.newsblur.com/sso/start/k3j9x0q2m7v1c8ab',
    metadata_url: 'https://www.newsblur.com/sso/saml/k3j9x0q2m7v1c8ab/metadata',
    acs_url_pattern: '^https:\\/\\/www\\.newsblur\\.com\\/sso\\/saml\\/k3j9x0q2m7v1c8ab\\/acs$',
};
const TEST_URL = 'https://www.newsblur.com/sso/start/k3j9x0q2m7v1c8ab?purpose=test';

const not_tried = () => ({ state: 'not_tried', date: null, worked_date: null, email: null, by: null, reason: null, message: null, email_note: null });

// team_security.test.js: the provider of GET /team/sso, chosen and not saved, or saved as the owner reads it.
function provider(protocol, saved, fields) {
    const base = {
        protocol: protocol,
        newsblur_details: protocol == 'saml' ? Object.assign({}, SAML_DETAILS) : { redirect_uri: 'https://www.newsblur.com/sso/oidc/callback' },
        saved: saved, issuer: null, issuer_host: null, sign_in_url: null, provider_metadata_url: null,
        metadata_refreshed_date: null, subject_source: null, certificate_valid_until: null, certificate_warning: null,
        client_id: null, client_secret_saved: false, client_secret_hint: null, discovery_refreshed_date: null,
        failing: false, failing_since: null, check_error: null, check_message: null, test: not_tried(), test_url: null,
    };
    if (saved && protocol == 'oidc') {
        Object.assign(base, {
            issuer: 'https://harbordispatch.okta.com', issuer_host: 'harbordispatch.okta.com', client_id: '0oa1b2c3d4E5f6G7h8i9',
            client_secret_saved: true, client_secret_hint: '8f2c', discovery_refreshed_date: iso(0), test_url: TEST_URL,
        });
    }
    if (saved && protocol == 'saml') {
        Object.assign(base, {
            issuer: 'http://www.okta.com/exk1a2b3c4d5e6f7g8h9', issuer_host: 'harbordispatch.okta.com',
            sign_in_url: 'https://harbordispatch.okta.com/app/exk1a2b3c4d5e6f7g8h9/sso/saml',
            provider_metadata_url: 'https://harbordispatch.okta.com/app/exk1a2b3c4d5e6f7g8h9/sso/saml/metadata',
            metadata_refreshed_date: iso(0), subject_source: 'nameid', certificate_valid_until: '2028-03-04T00:00:00Z', test_url: TEST_URL,
        });
    }
    return Object.assign(base, fields);
}

// team_security.test.js: the groups GET /team/sso gives joining at first sign in, Require single sign-on, the session
// length and SCIM, as the owner of an active Premium Team Enterprise team with a saved provider reads them
// (apps/team/sso_connection.py _joining_answer, apps/team/sso_require.py require_listing,
// apps/team/sso_sessions.py session_length_listing, apps/team/scim.py scim_listing).
const SCIM_BASE_URL = 'https://www.newsblur.com/scim/v2';
const SCIM_TOKEN = 'scim_' + 'EXAMPLE'.repeat(6) + 'X';
const joining = fields => Object.assign({
    join_on_sign_in: false, seat_limit: 10, comped: false, currency: 'usd', teammate_cents: 900, most_a_month_cents: 16000,
    message: 'Each one who reads a story in a month adds $9.00 to that month, for the part of the month they were on the team. Your team\'s maximum size is 10, so a month costs at most $160.00.',
    confirm_message: 'Let people join at first sign in? Each new teammate who reads adds $9.00 a month. A month costs at most $160.00 at your maximum size of 10.',
}, fields);
const require_sso = fields => Object.assign({
    on: false, since: null, by: null, covered: 4, unlinked: 4, can_turn_on: true, reasons: [], needs_test: false, needs_test_message: null,
    confirm_message: 'Require single sign-on for 4 teammates? From now on they sign in only through your provider.',
    off_confirm_message: 'Stop requiring single sign-on? Teammates can sign in with their passwords again.',
}, fields);
const session_length = fields => Object.assign({
    days: null, min_days: 1, max_days: 365, can_change: true, refusal: null,
    hint: 'Teammates sign in again after this long, on the web and in the apps. This includes you.',
}, fields);
const scim = fields => Object.assign({
    on: false, token_hint: null, token_date: null, token_by: null, last_request_date: null, base_url: SCIM_BASE_URL,
    people: 0, signed_in: 0, can_change: true, refusal: null,
}, fields);
const SCIM_ON = { on: true, token_hint: 'XMPL', token_date: iso(-3), token_by: { user_id: 23, username: 'maya' } };

// team_security.test.js: GET /team/sso for an active Premium Team Enterprise team's owner.
function sso_read(fields) {
    return Object.assign({
        code: 1, team_id: 1, plan: 'team_enterprise', enterprise_refusal: null, can_change: true, domains: four(), domains_limit: 20,
        client_secrets_available: true, provider: null, joining: joining(), require_sso: require_sso(), session_length: session_length(),
        scim: scim(),
    }, fields);
}

// team_security.test.js: what a manager reads of the same four groups: on or off, the maximum size and the session
// length, nothing that is the owner's alone, and no SCIM.
const manager_groups = () => ({
    joining: joining({ teammate_cents: null, most_a_month_cents: null, message: null, confirm_message: null }),
    require_sso: require_sso({ covered: null, unlinked: null, can_turn_on: false, confirm_message: null, off_confirm_message: null }),
    session_length: session_length({ days: 30, min_days: null, max_days: null, can_change: false, hint: null }),
    scim: null,
});

// team_security.test.js: GET /team/sso as the demo team, on Premium Team, really answers its owner and manager.
const premium_team_read = role => Object.assign({
    code: 1, team_id: 1, plan: 'team', can_change: false, domains: [], domains_limit: 20, client_secrets_available: false, provider: null,
    enterprise_refusal: { reason: 'enterprise_only', message: 'Single sign-on is part of Premium Team Enterprise.' },
    joining: joining({ comped: true, join_on_sign_in: true, teammate_cents: 0, most_a_month_cents: 0,
        message: 'The team\'s plan is free, so people who join when they sign in cost nothing.', confirm_message: 'Let people join at first sign in?' }),
    require_sso: require_sso({ can_turn_on: false }),
    session_length: session_length({ can_change: false }),
    scim: scim({ base_url: 'https://localhost/scim/v2', can_change: false }),
}, role == 'manager' ? Object.assign(manager_groups(), { session_length: session_length({ min_days: null, max_days: null, can_change: false, hint: null }) }) : {});

// team_security.test.js: the team dialog on its Security tab, its drawing replaced and every request recorded so a
// test answers each one: sent for team_action's changes, reads for GET /team/sso, uploads for a SAML file. Timers,
// the window's focus listeners, window.open and the clipboard are recorded too.
function security_dialog(options) {
    options = options || {};
    const context = security_context();
    const role = options.role || 'owner';
    const sent = [];
    const reads = [];
    const uploads = [];
    const timers = [];
    const opened = [];
    const listeners = [];
    const clipboard = [];
    const fields = {};
    const empty = () => ({ length: 0, val: () => '', removeAttr() { return this; }, focus() {} });
    context.$ = Object.assign(selector => {
        const match = String(selector).match(/data-draft="([^"]+)"/);
        if (match) return fields[match[1]] || empty();
        if (selector == '.NB-team-sso-add-input') return fields.sso_domain || empty();
        return empty();
    }, { make: element, trim: value => String(value == null ? '' : value).trim() });
    context.setTimeout = (callback, wait) => { timers.push({ callback, wait, live: true }); return timers.length; };
    context.clearTimeout = id => { if (timers[id - 1]) timers[id - 1].live = false; };
    context.window = {
        open: (...args) => { opened.push(args); return null; },
        addEventListener: (type, listener) => listeners.push({ type, listener }),
        removeEventListener: (type, listener) => {
            const at = listeners.findIndex(entry => entry.type == type && entry.listener == listener);
            if (at >= 0) listeners.splice(at, 1);
        },
    };
    context.navigator = { clipboard: { writeText: text => { clipboard.push(text); return { then: done => done() }; } } };
    const { NEWSBLUR } = context;
    let renders = 0;
    const dialog = Object.assign(Object.create(NEWSBLUR.ReaderTeam.prototype), {
        team: options.team === undefined ? { id: 1, name: 'Harbor Dispatch', status: 'active', role: role, members: MEMBERS } : options.team,
        security: { read: options.read === undefined ? sso_read() : options.read, loading: false, again: false, error: null, sent: 0, out: 0, overlapped: false },
        security_view: {
            record_open: {}, retry: {}, editing: false, replace_secret: false, way: null, subject: null, file: null, help: null, watch: null,
            pending_joining: null, pending_require: null,
        },
        active_tab: options.tab || 'security',
        busy: {}, errors: {}, drafts: {}, activity: {}, folders: {}, notify: {}, channel_view: { sheet: null },
        render() { renders += 1; },
        set_status() {},
        animate_sections() {},
        focus_name_prompt() {},
        switch_tab() {},
        show_active_tab() {},
        resize_modal() {},
        run_blur_saves() {},
        stop_notify_test() {},
        model: {
            team_action: (action, params, success, failure) => sent.push({ action, params: plain(params), success, failure }),
            fetch_team_sso: (team_id, success, failure) => reads.push({ team_id, success, failure }),
            upload_team_sso_saml: (params, file, success, failure) => uploads.push({ params: plain(params), file, success, failure }),
            fetch_team() {},
        },
    });
    // team_security.test.js: a field holding what was typed in it, as render's capture_drafts keeps it.
    const type = (name, value) => {
        const field = { length: 1, typed: value, val: () => field.typed, removeAttr() { return field; }, focus() {} };
        fields[name] = field;
        dialog.drafts[name] = value;
        return field;
    };
    const draw = () => element('div', {}, dialog.make_security_tab());
    const live = () => timers.filter(timer => timer.live);
    const run_timers = () => {
        const due = live();
        due.forEach(timer => { timer.live = false; timer.callback(); });
        return due;
    };
    const focus_window = () => listeners.filter(entry => entry.type == 'focus').forEach(entry => entry.listener());
    return {
        context, NEWSBLUR, dialog, sent, reads, uploads, timers, opened, listeners, clipboard, type, draw, live, run_timers,
        focus_window, rules: NEWSBLUR.team_security, renders: () => renders,
    };
}

const row_of = ($tab, domain_id) => $tab.find('NB-team-sso-domain').find(row => row.attrs['data-domain-id'] === domain_id);
const CHANGE_CONTROLS = [
    'NB-team-sso-add', 'NB-team-sso-add-input', 'NB-team-sso-verify', 'NB-team-sso-record-toggle', 'NB-team-sso-domain-remove',
    'NB-team-sso-protocol-cards', 'NB-team-sso-change', 'NB-team-sso-provider-remove', 'NB-team-sso-save-oidc',
    'NB-team-sso-save-saml', 'NB-team-sso-replace-secret', 'NB-team-sso-try', 'NB-team-sso-secret',
    'NB-team-sso-switch', 'NB-team-change-size', 'NB-team-sso-days-input', 'NB-team-sso-scim-token', 'NB-team-sso-scim-off',
];

// team_security.test.js: every change the four groups after the test sign in can send, called as the page could.
function send_every_w3a_change(dialog, type) {
    dialog.switch_sso_joining(true);
    dialog.send_sso_joining(true);
    dialog.switch_sso_joining(false);
    dialog.switch_sso_require(true);
    dialog.send_sso_require(true);
    dialog.send_sso_require(false);
    type('sso_days', '45');
    dialog.save_sso_days(true);
    dialog.ask_sso_scim_token();
    dialog.make_sso_scim_token();
    dialog.turn_off_sso_scim();
}

test('a manager reads the whole tab with no control that changes anything, and nothing of the client secret', () => {
    const saml = security_dialog({ role: 'manager', read: sso_read(Object.assign({ can_change: false, provider: provider('saml', true, { test_url: null }) }, manager_groups())) });
    // apps/team/sso_views.py sends a manager no secret hint; the tab must not show one even if a read carried it.
    const oidc = security_dialog({ role: 'manager', read: sso_read(Object.assign({ can_change: false, provider: provider('oidc', true, { test_url: null }) }, manager_groups())) });

    for (const { dialog, draw, sent, type, uploads } of [saml, oidc]) {
        const $tab = draw();
        for (const control of CHANGE_CONTROLS) assert.deepEqual($tab.find(control), [], control);
        assert.ok(!$tab.all().some(node => node.attrs.type == 'password'));
        const text = spaced($tab.text());
        assert.ok(text.includes('Only the team\'s owner can change these settings.'), text);
        assert.ok(!text.includes('8f2c'), text);
        // What was saved is still read: the domains, NewsBlur's details and the provider's line, and of the groups
        // after them the maximum size and the session length, with no amount, and no SCIM.
        assert.ok(text.includes('harbordispatch.com') && text.includes('harbordispatch.okta.com'), text);
        assert.ok(text.includes('Your team\'s maximum size is 10.') && text.includes('Teammates are signed out after 30 days.'), text);
        assert.ok(!$tab.find('NB-team-sso-joining')[0].text().includes('$'), text);
        assert.deepEqual($tab.find('NB-team-sso-scim'), []);

        // Nothing a manager's page could still call sends a change.
        type('sso_domain', 'harbor.news');
        dialog.add_sso_domain();
        dialog.verify_sso_domain(8);
        dialog.remove_sso_domain(7);
        dialog.choose_sso_protocol('oidc');
        dialog.save_sso_oidc();
        dialog.save_sso_saml();
        dialog.remove_sso_provider();
        dialog.try_sso_test();
        send_every_w3a_change(dialog, type);
        assert.deepEqual([sent, uploads], [[], []]);
    }
});

test('Copy puts the DNS record and NewsBlur\'s details on the clipboard exactly as the server sent them', () => {
    const { dialog, draw, clipboard } = security_dialog({ read: sso_read({ provider: provider('saml', false) }) });
    const copy_all = $node => $node.find('NB-team-sso-copy').forEach(button => dialog.copy_sso_value(button));

    dialog.security_view.record_open[10] = true;
    copy_all(row_of(draw(), 10));
    assert.deepEqual(clipboard.splice(0), ['_newsblur.xn--bcher-kva.de', 'newsblur-verification=7Qk2xV9mR4tLp8sZ3wN6yB1cF5hJ0dGa']);

    // The OneLogin pattern keeps every backslash.
    copy_all(draw().find('NB-team-sso-details-row')[0]);
    assert.deepEqual(clipboard.splice(0), [
        SAML_DETAILS.entity_id, SAML_DETAILS.acs_url, SAML_DETAILS.sign_on_url, SAML_DETAILS.metadata_url, SAML_DETAILS.acs_url_pattern,
    ]);
    assert.ok(clipboard.length === 0 && SAML_DETAILS.acs_url_pattern.includes('\\/'));
});

test('on Premium Team the groups are a preview nothing in can be pressed, focused or typed in, and nothing posts', () => {
    for (const role of ['owner', 'manager']) {
        const { dialog, draw, sent, uploads, type } = security_dialog({ role: role, read: premium_team_read(role) });
        const $tab = draw();
        const groups = $tab.find('NB-team-sso-group');
        // Domains, Identity provider, Test sign in, Joining, Require single sign-on, Sessions, and for the owner SCIM.
        assert.equal(groups.length, role == 'owner' ? 7 : 6);
        for (const group of groups) assert.deepEqual([group.attrs.inert, group.attrs['aria-disabled']], ['', 'true']);
        const inside = groups.flatMap(group => group.all());
        for (const node of inside.filter(node => node.tag == 'input' || node.tag == 'button')) assert.equal(node.attrs.disabled, true, node.attrs.className);
        for (const card of $tab.find('NB-pref-field-card')) assert.deepEqual([card.attrs.tabindex, card.attrs['aria-disabled']], ['-1', 'true']);
        // The card on top, with the way to the plan for every teammate (flat-team principle).
        assert.ok(spaced($tab.text()).includes('Single sign-on is part of Premium Team Enterprise'));
        assert.equal($tab.find('NB-team-open-upgrade').length, 1);

        type('sso_domain', 'harbordispatch.com');
        dialog.add_sso_domain();
        dialog.choose_sso_protocol('saml');
        dialog.choose_sso_protocol('oidc');
        send_every_w3a_change(dialog, type);
        assert.deepEqual([sent, uploads], [[], []]);
    }
});

test('after "Try it", the test row catches up with the result the other window brought, then stops reading', () => {
    const { dialog, draw, reads, opened, live, run_timers, listeners, focus_window } = security_dialog({
        read: sso_read({ provider: provider('oidc', true) }),
    });
    const row_text = () => spaced(draw().find('NB-team-sso-test')[0].text());

    dialog.try_sso_test();
    assert.deepEqual(opened, [[TEST_URL, '_blank', 'noopener']]);
    assert.ok(row_text().includes('Waiting for the sign in to finish in the other window.'), row_text());
    assert.deepEqual(live().map(timer => timer.wait), [5000]);

    // Nothing yet: the row keeps waiting and reads again in 5 seconds.
    run_timers();
    assert.equal(reads.length, 1);
    reads[0].success(sso_read({ provider: provider('oidc', true) }));
    assert.deepEqual(live().map(timer => timer.wait), [5000]);

    // Back in this window, the tab reads at once, and the read carries the result.
    focus_window();
    assert.equal(reads.length, 2);
    const worked = { state: 'worked', date: iso(0), worked_date: iso(0), email: 'maya@harbordispatch.com', by: { user_id: 23, username: 'maya' }, reason: null, message: null, email_note: null };
    reads[1].success(sso_read({ provider: provider('oidc', true, { test: worked }) }));
    assert.ok(row_text().includes('for maya@harbordispatch.com.'), row_text());
    assert.ok(!row_text().includes('Waiting'), row_text());
    assert.deepEqual([live(), listeners], [[], []]);
});

test('the test sign in\'s timer runs only while the Security tab shows and the dialog is open', () => {
    const { dialog, reads, live, run_timers, listeners, focus_window } = security_dialog({ read: sso_read({ provider: provider('saml', true) }) });
    dialog.try_sso_test();
    assert.equal(live().length, 1);

    dialog.switch_to_tab('members');
    assert.deepEqual(live(), []);
    focus_window();
    assert.equal(reads.length, 0);

    // Back on the tab, it reads at once, and its answer starts the timer again while the test is out.
    dialog.switch_to_tab('security');
    assert.equal(reads.length, 1);
    reads[0].success(sso_read({ provider: provider('saml', true) }));
    assert.equal(live().length, 1);

    dialog.handle_modal_closed();
    assert.deepEqual([live(), listeners], [[], []]);
    run_timers();
    focus_window();
    assert.equal(reads.length, 1);
});

test('a refusal or a failed read goes away once a change goes through', () => {
    const { dialog, draw, sent, reads, type } = security_dialog({ read: sso_read({ provider: provider('saml', false) }) });
    const text = () => spaced(draw().text());

    // A read that failed keeps the tab as it was, under the error and Try again.
    dialog.load_security();
    reads[0].failure({ status_code: 502 });
    assert.equal(draw().find('NB-team-sso-retry').length, 1);

    // The attribute way with no name is refused in the page, and the save that follows goes through.
    dialog.security_view.subject = 'attribute';
    dialog.save_sso_saml();
    assert.ok(text().includes('Type the name of the attribute that says who each person is.'));
    type('sso_metadata_url', 'https://harbordispatch.okta.com/app/exk1/sso/saml/metadata');
    type('sso_attribute', 'employeeNumber');
    dialog.save_sso_saml();
    sent[0].success(sso_read({ provider: provider('saml', true, { subject_source: 'attribute:employeeNumber' }) }));

    assert.ok(!text().includes('Type the name of the attribute'), text());
    assert.equal(draw().find('NB-team-sso-retry').length, 0);
    assert.equal(draw().find('NB-team-sso-saml-form').length, 0);
});

test('a read that crosses a change is never drawn over what the change\'s answer drew, and the one more read made after it is drawn', () => {
    const added = domain(11, 'harbor.news', 'harbor.news', 'waiting');
    const answers = {
        saved: () => Object.assign(sso_read({ domains: four().concat([added]) }), { domain_id: 11 }),
        refused: () => ({ code: -1, reason: 'public_domain', message: 'harbor.news is a public email provider, so it can\'t belong to a team.' }),
    };
    // team_security.test.js: the read that crosses the add, as the server could answer it before the add was saved:
    // harbor-dispatch.co.uk verified meanwhile, and no harbor.news.
    const crossing = () => sso_read({ domains: four().map(row => (row.domain_id == 8 ? Object.assign(row, { state: 'verified' }) : row)) });
    // The read made once no change is out, which is newer than everything before it.
    const after = outcome => sso_read({ domains: four().filter(row => row.domain_id != 10).concat(outcome == 'saved' ? [added] : []) });
    const orders = {
        'read sent during the add, the add answered first': ['add', 'read', 'add answered', 'read answered'],
        'read sent during the add, the read answered first': ['add', 'read', 'read answered', 'add answered'],
        'read sent before the add, the add answered first': ['read', 'add', 'add answered', 'read answered'],
        'read sent before the add, the read answered first': ['read', 'add', 'read answered', 'add answered'],
    };
    const shown = dialog => ({
        domains: dialog.security.read.domains.map(row => row.domain_id + ' ' + row.state),
        record_open: Object.keys(dialog.security_view.record_open).filter(id => dialog.security_view.record_open[id]),
    });
    const seen = {};
    const expected = {};
    for (const outcome of Object.keys(answers)) {
        for (const [order, steps] of Object.entries(orders)) {
            const { dialog, sent, reads, type } = security_dialog();
            const step = {
                add: () => { type('sso_domain', 'harbor.news'); dialog.add_sso_domain(); },
                read: () => dialog.load_security(),
                'add answered': () => sent[0].success(answers[outcome]()),
                'read answered': () => reads[0].success(crossing()),
            };
            steps.forEach(name => step[name]());
            const once_both_are_in = Object.assign(shown(dialog), { reads: reads.length });
            if (reads[1]) reads[1].success(after(outcome));
            seen[outcome + ', ' + order] = { once_both_are_in, then: Object.assign(shown(dialog), { reads: reads.length }) };
            expected[outcome + ', ' + order] = {
                // What the add's answer drew stays, or after a refusal what was drawn before it, with the new
                // domain's DNS record open; and the tab is read once more.
                once_both_are_in: outcome == 'saved' ?
                    { domains: ['7 verified', '8 waiting', '9 failing', '10 lost', '11 waiting'], record_open: ['11'], reads: 2 } :
                    { domains: ['7 verified', '8 waiting', '9 failing', '10 lost'], record_open: [], reads: 2 },
                // That read is drawn, and nothing more is read.
                then: outcome == 'saved' ?
                    { domains: ['7 verified', '8 waiting', '9 failing', '11 waiting'], record_open: ['11'], reads: 2 } :
                    { domains: ['7 verified', '8 waiting', '9 failing'], record_open: [], reads: 2 },
            };
        }
    }
    assert.deepEqual(seen, expected);
});

test('a client secret typed into the form is gone from the dialog once its save goes out', () => {
    for (const answer of ['saved', 'refused']) {
        const { dialog, draw, sent, type } = security_dialog({ read: sso_read({ provider: provider('oidc', false) }) });
        type('sso_issuer', 'https://harbordispatch.okta.com');
        type('sso_client_id', '0oa1b2c3d4E5f6G7h8i9');
        const $secret = draw().find('NB-team-sso-secret')[0];
        $secret.val('s3cr3t-typed-value-8f2c');

        dialog.save_sso_oidc();
        assert.equal(sent[0].params.client_secret, 's3cr3t-typed-value-8f2c');
        assert.equal($secret.val(), '');
        assert.ok(!JSON.stringify(dialog.drafts).includes('s3cr3t'));

        if (answer == 'saved') sent[0].success(sso_read({ provider: provider('oidc', true) }));
        else sent[0].success({ code: -1, reason: 'invalid_issuer', message: 'That issuer URL didn\'t answer as an OpenID Connect provider.' });
        // The form drawn next holds a new, empty field.
        dialog.security_view.editing = true;
        const $next = draw().find('NB-team-sso-secret')[0];
        if ($next) assert.ok($next !== $secret && $next.val() === '');
    }
});

test('an OpenID Connect save sends a client secret only when one was typed', () => {
    const { dialog, draw, sent, type } = security_dialog({ read: sso_read({ provider: provider('oidc', true) }) });
    type('sso_issuer', ' https://harbordispatch.okta.com ');
    type('sso_client_id', '0oa1b2c3d4E5f6G7h8i9');

    // Changing a saved provider keeps its secret: Replace not pressed, or pressed and left blank, sends none.
    dialog.security_view.editing = true;
    assert.equal(draw().find('NB-team-sso-secret').length, 0);
    dialog.save_sso_oidc();
    dialog.security_view.replace_secret = true;
    draw().find('NB-team-sso-secret')[0].val('   ');
    sent[0].failure({});
    dialog.save_sso_oidc();
    assert.deepEqual(sent.map(change => change.params), [
        { team_id: 1, issuer: 'https://harbordispatch.okta.com', client_id: '0oa1b2c3d4E5f6G7h8i9' },
        { team_id: 1, issuer: 'https://harbordispatch.okta.com', client_id: '0oa1b2c3d4E5f6G7h8i9' },
    ]);
});

test('a SAML save sends the fields of the way chosen and none of another way\'s', () => {
    const { dialog, sent, uploads, type } = security_dialog({ read: sso_read({ provider: provider('saml', false) }) });
    type('sso_metadata_url', 'https://harbordispatch.okta.com/app/exk1/sso/saml/metadata');
    type('sso_entity_id', 'http://www.okta.com/exk1a2b3c4d5e6f7g8h9');
    type('sso_sign_in_url', 'https://harbordispatch.okta.com/app/exk1/sso/saml');
    type('sso_certificate', '-----BEGIN CERTIFICATE-----\nMIIC\n-----END CERTIFICATE-----');
    type('sso_xml', '<EntityDescriptor/>');
    const save = way => {
        dialog.security_view.way = way;
        dialog.save_sso_saml();
        const change = sent[sent.length - 1];
        change.failure({});
        return change.params;
    };

    assert.deepEqual(save('url'), { team_id: 1, metadata_url: 'https://harbordispatch.okta.com/app/exk1/sso/saml/metadata', subject_source: 'nameid' });
    assert.deepEqual(save('hand'), {
        team_id: 1, entity_id: 'http://www.okta.com/exk1a2b3c4d5e6f7g8h9', sign_in_url: 'https://harbordispatch.okta.com/app/exk1/sso/saml',
        certificate: '-----BEGIN CERTIFICATE-----\nMIIC\n-----END CERTIFICATE-----', subject_source: 'nameid',
    });
    assert.deepEqual(save('file'), { team_id: 1, metadata_xml: '<EntityDescriptor/>', subject_source: 'nameid' });
    // A file chosen goes up alone, with who each person is.
    dialog.security_view.way = 'file';
    dialog.choose_sso_file({ name: 'okta-metadata.xml', size: 4096 });
    dialog.save_sso_saml();
    assert.deepEqual(uploads.map(upload => [upload.params, upload.file.name]), [[{ team_id: 1, subject_source: 'nameid' }, 'okta-metadata.xml']]);
});

test('a metadata file larger than the server reads is refused in the page and never sent', () => {
    // apps/team/sso_saml.py MAX_DOCUMENT, and the sentence apps/team/sso_views.py refuses it with.
    const most = read('apps/team/sso_saml.py').match(/^MAX_DOCUMENT = ([\d *]+)$/m)[1].split('*').reduce((product, factor) => product * Number(factor), 1);
    const sentence = read('apps/team/sso_views.py').match(/METADATA_TOO_LARGE: gettext_lazy\("([^"]+)"\)/)[1];
    const { dialog, draw, sent, uploads } = security_dialog({ read: sso_read({ provider: provider('saml', false) }) });
    dialog.security_view.way = 'file';

    dialog.choose_sso_file({ name: 'too-big.xml', size: most + 1 });
    assert.ok(spaced(draw().text()).includes(sentence));
    assert.ok(!draw().text().includes('too-big.xml'));
    // Save then goes as an empty paste, which the server refuses for want of settings; the file never goes.
    dialog.save_sso_saml();
    assert.deepEqual([uploads, sent.map(change => change.params)], [[], [{ team_id: 1, metadata_xml: '', subject_source: 'nameid' }]]);
    sent[0].failure({});

    // A file of exactly the most goes.
    dialog.choose_sso_file({ name: 'okta-metadata.xml', size: most });
    assert.ok(!spaced(draw().text()).includes(sentence));
    dialog.save_sso_saml();
    assert.deepEqual(uploads.map(upload => upload.file.name), ['okta-metadata.xml']);
});

test('the attribute way is never sent without an attribute name', () => {
    const sentence = read('apps/team/sso_views.py').match(/INVALID_SUBJECT_SOURCE: gettext_lazy\(\s*"([^"]+)"/)[1];
    const { dialog, draw, sent, type } = security_dialog({ read: sso_read({ provider: provider('saml', false) }) });
    type('sso_metadata_url', 'https://harbordispatch.okta.com/app/exk1/sso/saml/metadata');
    dialog.security_view.subject = 'attribute';

    for (const name of ['', '   ']) {
        type('sso_attribute', name);
        dialog.save_sso_saml();
        assert.deepEqual(sent, []);
        assert.ok(spaced(draw().text()).includes(sentence));
    }
    type('sso_attribute', ' employeeNumber ');
    dialog.save_sso_saml();
    assert.equal(sent[0].params.subject_source, 'attribute:employeeNumber');
});

test('while a provider is saved the other protocol can\'t be chosen', () => {
    const saved = security_dialog({ read: sso_read({ provider: provider('saml', true) }) });
    const cards = saved.draw().find('NB-pref-field-card');
    const oidc_card = cards.find(card => card.attrs['data-sso-protocol'] == 'oidc');
    assert.deepEqual([oidc_card.attrs.tabindex, oidc_card.attrs['aria-disabled']], ['-1', 'true']);
    saved.dialog.choose_sso_protocol('oidc');
    saved.dialog.choose_sso_protocol('saml');
    assert.deepEqual(saved.sent, []);

    // Chosen and not saved, the other one is a choice away; with none chosen, either is.
    const chosen = security_dialog({ read: sso_read({ provider: provider('saml', false) }) });
    chosen.dialog.choose_sso_protocol('oidc');
    const none = security_dialog({ read: sso_read() });
    none.dialog.choose_sso_protocol('saml');
    assert.deepEqual([chosen.sent[0].params, none.sent[0].params], [{ team_id: 1, protocol: 'oidc' }, { team_id: 1, protocol: 'saml' }]);
});

test('after verify_too_soon, Verify stays off until the retry_date the server gave', () => {
    const { dialog, draw, sent, live } = security_dialog();
    const verify_of = id => row_of(draw(), id).find('NB-team-sso-verify')[0];
    const retry = new Date(NOW + 60 * 1000);

    dialog.verify_sso_domain(8);
    sent[0].success({ code: -1, reason: 'verify_too_soon', message: 'Wait a few seconds before checking again.', retry_date: utc(retry) });
    assert.equal(verify_of(8).attrs.disabled, true);
    assert.equal(verify_of(9).attrs.disabled, false);
    dialog.verify_sso_domain(8);
    assert.equal(sent.length, 1);
    // The tab is drawn again just after retry_date, when Verify comes back on.
    const waits = live().map(timer => timer.wait);
    assert.equal(waits.length, 1);
    assert.ok(waits[0] > 55 * 1000 && waits[0] <= 61 * 1000, String(waits[0]));
});

test('a refusal shows on the row of the domain it was about, and on no other', () => {
    const { dialog, draw, sent } = security_dialog();
    const not_found = 'We didn\'t find the record yet. Check its name and value, then try again in a few minutes.';
    const last_domain = 'Turn off Require single sign-on before removing your last verified domain.';

    dialog.verify_sso_domain(9);
    sent[0].success({ code: -1, reason: 'record_not_found', message: not_found });
    dialog.confirming = 'sso_domain_remove:7';
    dialog.remove_sso_domain(7);
    sent[1].success({ code: -1, reason: 'require_sso_last_domain', message: last_domain });

    const $tab = draw();
    const said = id => spaced(row_of($tab, id).text());
    assert.ok(said(9).includes(not_found) && !said(9).includes(last_domain), said(9));
    assert.ok(said(7).includes(last_domain) && !said(7).includes(not_found), said(7));
    for (const id of [8, 10]) assert.ok(!said(id).includes(not_found) && !said(id).includes(last_domain), said(id));
});

test('a domain is named as people read it, never by its encoded form', () => {
    const { dialog, draw } = security_dialog();
    assert.ok(spaced(row_of(draw(), 10).text()).startsWith('bücher.de'));
    assert.ok(!draw().text().includes('xn--'), draw().text());
    dialog.confirming = 'sso_domain_remove:10';
    assert.ok(spaced(row_of(draw(), 10).find('NB-team-sso-confirm')[0].text()).startsWith('Remove bücher.de?'));
});

test('an account on no team never asks for Security, while any active teammate gets the Security tab', () => {
    const no_team = security_dialog({ role: null, read: null, team: null });
    no_team.dialog.model.fetch_team = success => success({ code: 1, team: null });
    no_team.dialog.load_team();
    no_team.dialog.switch_to_tab('security');
    no_team.dialog.load_security();
    assert.deepEqual(no_team.reads, []);

    const team = { id: 1, name: 'Harbor Dispatch', status: 'active', role: 'member', members: MEMBERS };
    const member = security_dialog({ role: 'member', read: null, team: team });
    member.dialog.model.fetch_team = success => success({ code: 1, team: team });
    member.dialog.load_team();
    assert.ok(member.dialog.visible_tabs().some(tab => tab.name == 'security'));
    member.dialog.switch_to_tab('security');
    assert.equal(member.reads.length, 1);
});

test('the address team_tab=security opens the team dialog on Security, which the owner and a manager read at once', () => {
    // feed_list_view.js: the link in the server's emails.
    const opened = [];
    const query = { next: 'team', team_tab: 'security' };
    const page = {
        NEWSBLUR: {
            Views: {}, Globals: { is_authenticated: true },
            reader: new Proxy({}, { get: (target, name) => (...args) => opened.push([name, plain(args)]) }),
            team_plans: { refusal_dialog: () => null },
        },
        Backbone: { View: { extend: proto => ({ prototype: proto }) } },
        console: { log() {} },
        window: { history: { replaceState() {} }, location: { pathname: '/', search: '?next=team&team_tab=security', hash: '' } },
    };
    page.$ = Object.assign(() => ({ val() {} }), { getQueryString: name => query[name] || null });
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), page);
    vm.runInNewContext(read('media/js/newsblur/common/team_channels.js'), page);
    vm.runInNewContext(read('media/js/newsblur/views/feed_list_view.js'), page);
    page.NEWSBLUR.Views.FeedList.prototype.load_url_next_param.call({}, false);
    assert.deepEqual(opened.map(([name, args]) => [name, args[0].tab]), [['open_team_modal', 'security']]);

    for (const role of ['owner', 'manager']) {
        const team = { id: 1, name: 'Harbor Dispatch', status: 'active', role: role, members: MEMBERS };
        const { dialog, reads } = security_dialog({ role: role, read: null, team: null, tab: opened[0][1][0].tab });
        dialog.model.fetch_team = success => success({ code: 1, team: team });
        dialog.load_team();
        assert.equal(dialog.active_tab, 'security');
        assert.equal(reads.length, 1, role);
    }
});

test('an Enterprise team whose plan ended reads the server\'s sentence over what was saved, not the Premium Team card', () => {
    const message = read('apps/team/sso_policy.py').match(/ENDED_MESSAGE = gettext_lazy\(\s*"([^"]+)"/)[1];
    const ended = sso_read({ can_change: false, enterprise_refusal: { reason: 'enterprise_only', message: message }, provider: provider('oidc', true, { test_url: null }) });
    const { draw, dialog, sent } = security_dialog({ read: ended });
    const $tab = draw();
    const text = spaced($tab.text());

    assert.ok(text.startsWith(message), text);
    assert.ok(!text.includes('Single sign-on is part of Premium Team Enterprise'), text);
    assert.deepEqual($tab.find('NB-team-open-upgrade'), []);
    for (const control of CHANGE_CONTROLS) assert.deepEqual($tab.find(control), [], control);
    assert.ok(text.includes('harbordispatch.okta.com (OpenID Connect).'), text);
    dialog.verify_sso_domain(8);
    assert.deepEqual(sent, []);
});

test('joining at first sign in asks before turning on, in the server\'s own words, and turns off at once', () => {
    const { dialog, draw, sent } = security_dialog();

    dialog.switch_sso_joining(true);
    assert.deepEqual(sent, []);
    const confirm = draw().find('NB-team-sso-joining')[0].find('NB-team-sso-confirm')[0];
    assert.ok(spaced(confirm.text()).startsWith(joining().confirm_message), confirm.text());
    dialog.send_sso_joining(true);
    sent[0].success(sso_read({ joining: joining({ join_on_sign_in: true }) }));
    assert.deepEqual(draw().find('NB-team-sso-joining')[0].find('NB-team-sso-confirm'), []);

    dialog.switch_sso_joining(false);
    assert.deepEqual(sent.map(change => [change.action, change.params]), [
        ['sso/joining', { team_id: 1, join_on_sign_in: true }], ['sso/joining', { team_id: 1, join_on_sign_in: false }],
    ]);
});

test('a refused change puts the joining switch back and says why on the Joining group alone', () => {
    const { dialog, draw, sent } = security_dialog();
    const chosen = () => draw().find('NB-team-sso-joining')[0].find('NB-active').map(card => card.attrs['data-value']);
    const refusal = 'Choose your provider before changing who joins.';

    dialog.switch_sso_joining(true);
    dialog.send_sso_joining(true);
    assert.deepEqual(chosen(), ['on']);
    sent[0].success({ code: -1, reason: 'no_connection', message: refusal });
    assert.deepEqual(chosen(), ['off']);

    const $tab = draw();
    assert.ok(spaced($tab.find('NB-team-sso-joining')[0].text()).includes(refusal));
    for (const other of ['NB-team-sso-require', 'NB-team-sso-sessions', 'NB-team-sso-scim']) {
        assert.ok(!$tab.find(other)[0].text().includes(refusal), other);
    }
});

test('Require single sign-on can\'t be turned on while the server says not yet, and its reasons show in the order sent', () => {
    const reasons = [
        { reason: 'not_tested', message: 'Try signing in first. A test that worked in the last 30 days is needed.' },
        { reason: 'no_verified_domain', message: 'Verify a domain first.' },
    ];
    const { dialog, draw, sent } = security_dialog({ read: sso_read({ require_sso: require_sso({ can_turn_on: false, reasons: reasons }) }) });
    const $group = draw().find('NB-team-sso-require')[0];
    const on_card = $group.find('NB-pref-field-card').find(card => card.attrs['data-value'] == 'on');

    assert.deepEqual([on_card.attrs.tabindex, on_card.attrs['aria-disabled']], ['-1', 'true']);
    assert.deepEqual($group.find('NB-team-sso-reasons')[0].find('NB-team-sso-line').map(line => line.text()), reasons.map(reason => reason.message));
    dialog.switch_sso_require(true);
    dialog.send_sso_require(true);
    assert.deepEqual(sent, []);
    assert.deepEqual($group.find('NB-team-sso-confirm'), []);
});

test('Require single sign-on asks before turning on and before turning off, each in the server\'s own words', () => {
    const { dialog, draw, sent } = security_dialog();
    const group = () => draw().find('NB-team-sso-require')[0];
    const question = () => spaced(group().find('NB-team-sso-confirm')[0].text());

    dialog.switch_sso_require(true);
    assert.deepEqual(sent, []);
    assert.ok(question().startsWith(require_sso().confirm_message), question());
    dialog.send_sso_require(true);
    sent[0].success(sso_read({
        require_sso: require_sso({ on: true, since: iso(-2), by: { user_id: 23, username: 'maya' }, can_turn_on: false, unlinked: 1 }),
    }));
    // On, the owner reads who it covers, and how many of them haven't signed in through the provider yet.
    const said = spaced(group().text());
    assert.ok(said.includes('It covers 4 teammates.') && said.includes('1 of them hasn\'t signed in through this provider yet.'), said);

    dialog.switch_sso_require(false);
    assert.equal(sent.length, 1);
    assert.ok(question().startsWith(require_sso().off_confirm_message), question());
    dialog.send_sso_require(false);
    assert.deepEqual(sent.map(change => change.params), [{ team_id: 1, on: true }, { team_id: 1, on: false }]);
});

test('a session length the server wouldn\'t take is refused in the page, in the server\'s words, and never sent', () => {
    const refusal = read('apps/team/sso_sessions.py').match(/INVALID_SESSION_DAYS: gettext_lazy\(\s*"([^"]+)"/)[1]
        .replace('%(min)s', '1').replace('%(max)s', '365');
    const { dialog, draw, sent, type } = security_dialog();

    for (const typed of ['0', '366', '1.5', '30 days', '-3', 'e']) {
        type('sso_days', typed);
        dialog.save_sso_days(true);
        assert.deepEqual(sent, [], typed);
        assert.ok(spaced(draw().find('NB-team-sso-sessions')[0].text()).includes(refusal), typed);
    }
    // Digits typed on an Arabic keyboard are the number they are.
    type('sso_days', ' ٣٦٥ ');
    dialog.save_sso_days(true);
    assert.deepEqual(sent.map(change => [change.action, change.params]), [['sso/session_days', { team_id: 1, days: '365' }]]);
});

test('no limit is sent as an empty days, never left out', () => {
    const { dialog, sent, type } = security_dialog({ read: sso_read({ session_length: session_length({ days: 30 }) }) });

    // What is saved already isn't sent again.
    type('sso_days', '30');
    dialog.save_sso_days(true);
    type('sso_days', '  ');
    dialog.save_sso_days(true);
    assert.deepEqual(sent.map(change => change.params), [{ team_id: 1, days: '' }]);
});

test('a refused session length keeps what was typed and says why on the Sessions group', () => {
    const { dialog, draw, sent, type } = security_dialog({ read: sso_read({ session_length: session_length({ days: 30 }) }) });
    const refusal = 'Choose your provider before setting how long teammates stay signed in.';

    type('sso_days', '45');
    dialog.save_sso_days(true);
    sent[0].success({ code: -1, reason: 'no_connection', message: refusal });
    assert.equal(dialog.drafts.sso_days, '45');
    assert.ok(spaced(draw().find('NB-team-sso-sessions')[0].text()).includes(refusal));
});

test('before a provider is chosen the session length can\'t be typed in or sent, and the server\'s reason shows', () => {
    const no_connection = { reason: 'no_connection', message: 'Choose your provider before setting how long teammates stay signed in.' };
    const { dialog, draw, sent, type } = security_dialog({
        read: sso_read({ session_length: session_length({ can_change: false, refusal: no_connection }) }),
    });
    const $sessions = draw().find('NB-team-sso-sessions')[0];

    assert.equal($sessions.find('NB-team-sso-days-input')[0].attrs.disabled, true);
    assert.ok(spaced($sessions.text()).includes(no_connection.message));
    type('sso_days', '30');
    dialog.save_sso_days(true);
    assert.deepEqual(sent, []);
});

test('a SCIM token is in no read, draft or attribute, and Done, Esc, leaving the tab and closing the dialog each let it go', () => {
    const ways = {
        Done: ({ dialog }) => dialog.close_sso_token(),
        Esc: ({ dialog }) => assert.equal(dialog.security_step_back(), true),
        'another tab': ({ dialog }) => dialog.switch_to_tab('members'),
        'closing the dialog': ({ dialog }) => dialog.handle_modal_closed(),
    };
    for (const [way, let_go] of Object.entries(ways)) {
        const harness = security_dialog({ read: sso_read({ scim: scim(SCIM_ON) }) });
        const { dialog, draw, sent } = harness;
        dialog.ask_sso_scim_token();
        dialog.make_sso_scim_token();
        sent[0].success(Object.assign(sso_read({ scim: scim(SCIM_ON) }), { scim_token: SCIM_TOKEN }));

        const $tab = draw();
        const $token = $tab.find('NB-team-sso-token-sheet')[0].find('NB-team-sso-token')[0];
        assert.equal($token.text(), SCIM_TOKEN, way);
        assert.ok(!JSON.stringify([dialog.security, dialog.drafts, dialog.errors]).includes(SCIM_TOKEN), way);
        assert.ok(!$tab.all().some(node => JSON.stringify(node.attrs).includes(SCIM_TOKEN)), way);

        let_go(harness);
        assert.equal($token.text(), '', way);
        assert.ok(!draw().text().includes(SCIM_TOKEN), way);
    }
});

test('an open SCIM token\'s sheet stays through the watch\'s read and other changes\' answers in either order, since no read holds a token', () => {
    const worked = { state: 'worked', date: iso(0), worked_date: iso(0), email: 'maya@harbordispatch.com', by: { user_id: 23, username: 'maya' }, reason: null, message: null, email_note: null };
    const with_token = read => Object.assign(read, { scim_token: SCIM_TOKEN });
    const days_45 = fields => sso_read(Object.assign({ session_length: session_length({ days: 45 }) }, fields));
    // team_security.test.js: an owner types a number of days and presses "Make a token" (SCIM off, so it posts at
    // once); leaving the field saves it first, so the two changes are out together.
    const days_then_token = harness => {
        harness.type('sso_days', '45');
        harness.dialog.save_sso_days(false);
        harness.dialog.ask_sso_scim_token();
        assert.deepEqual(harness.sent.map(change => change.action), ['sso/session_days', 'sso/scim_token']);
    };
    const paths = {
        'the watch\'s read after "Try it"': () => {
            const harness = security_dialog({ read: sso_read({ provider: provider('saml', true) }) });
            const { dialog, draw, sent, reads, run_timers } = harness;
            dialog.try_sso_test();
            dialog.ask_sso_scim_token();
            sent[0].success(with_token(sso_read({ provider: provider('saml', true), scim: scim(SCIM_ON) })));
            dialog.focus_after_render = null;
            run_timers();
            reads[0].success(sso_read({ provider: provider('saml', true, { test: worked }), scim: scim(SCIM_ON) }));
            // The test row catches up behind the open sheet.
            assert.ok(spaced(draw().find('NB-team-sso-test')[0].text()).includes('for maya@harbordispatch.com.'));
            return harness;
        },
        'a session length saved on blur, answered after the token, then the catch-up read': () => {
            const harness = security_dialog();
            const { dialog, sent, reads } = harness;
            days_then_token(harness);
            sent[1].success(with_token(days_45({ scim: scim(SCIM_ON) })));
            dialog.focus_after_render = null;
            sent[0].success(days_45({ scim: scim(SCIM_ON) }));
            reads[0].success(days_45({ scim: scim(SCIM_ON) }));
            return harness;
        },
        'the same two changes answered in the other order, then the catch-up read': () => {
            const harness = security_dialog();
            const { dialog, sent, reads } = harness;
            days_then_token(harness);
            sent[0].success(days_45());
            sent[1].success(with_token(days_45({ scim: scim(SCIM_ON) })));
            dialog.focus_after_render = null;
            reads[0].success(days_45({ scim: scim(SCIM_ON) }));
            return harness;
        },
    };
    const seen = {};
    const stays = { token: SCIM_TOKEN, kept_anywhere: false, focus_moved_to: null, focus_keys: ['sso-token-copy', 'sso-token-done'] };
    for (const [way, run] of Object.entries(paths)) {
        const { dialog, draw } = run();
        const $sheet = draw().find('NB-team-sso-token-sheet')[0];
        seen[way] = {
            token: $sheet ? $sheet.find('NB-team-sso-token')[0].text() : null,
            kept_anywhere: JSON.stringify([dialog.security, dialog.drafts, dialog.errors]).includes(SCIM_TOKEN),
            // A redraw for a read leaves the keyboard on Copy or Done, wherever it was (reader_team.js restore_focus).
            focus_moved_to: dialog.focus_after_render || null,
            focus_keys: $sheet ? $sheet.all().map(node => node.attrs['data-focus']).filter(Boolean) : [],
        };
    }
    assert.deepEqual(seen, Object.fromEntries(Object.keys(paths).map(way => [way, stays])));
});

test('the token lives only in its open sheet: a kept read that says SCIM is off, carries no scim, or leaves the tab unable to change things (the plan ended) lets it go', () => {
    const ended_message = read('apps/team/sso_policy.py').match(/ENDED_MESSAGE = gettext_lazy\(\s*"([^"]+)"/)[1];
    const reads_after = {
        'SCIM off': sso_read({ scim: scim() }),
        'no scim': sso_read({ scim: null }),
        // The plan ended while the sheet was open: SCIM is still on, but the tab reads what was saved and changes nothing.
        'the plan ended': sso_read({ can_change: false, enterprise_refusal: { reason: 'enterprise_only', message: ended_message }, scim: scim(SCIM_ON) }),
    };
    for (const [way, read_after] of Object.entries(reads_after)) {
        const { dialog, draw, sent, reads } = security_dialog();
        dialog.ask_sso_scim_token();
        sent[0].success(Object.assign(sso_read({ scim: scim(SCIM_ON) }), { scim_token: SCIM_TOKEN }));
        const $token = draw().find('NB-team-sso-token-sheet')[0].find('NB-team-sso-token')[0];
        assert.equal($token.text(), SCIM_TOKEN, way);

        dialog.load_security();
        reads[0].success(read_after);
        assert.equal($token.text(), '', way);
        assert.deepEqual(draw().find('NB-team-sso-token-sheet'), [], way);
        assert.ok(!draw().text().includes(SCIM_TOKEN), way);
        if (way == 'the plan ended') assert.ok(spaced(draw().text()).startsWith(ended_message), way);
    }
});

test('Copy puts the SCIM base URL, from its row and from each setup help, and the SCIM token on the clipboard exactly', () => {
    const { dialog, draw, sent, clipboard } = security_dialog({ read: sso_read({ scim: scim(SCIM_ON) }) });
    const copy_all = $node => $node.find('NB-team-sso-copy').forEach(button => dialog.copy_sso_value(button));

    copy_all(draw().find('NB-team-sso-scim-url-row')[0]);
    for (const name of ['scim_okta', 'scim_entra']) {
        dialog.open_sso_help(name);
        copy_all(draw().find('NB-team-sso-sheet')[0]);
    }
    dialog.close_sso_help();
    dialog.make_sso_scim_token();
    sent[0].success(Object.assign(sso_read({ scim: scim(SCIM_ON) }), { scim_token: SCIM_TOKEN }));
    copy_all(draw().find('NB-team-sso-token-sheet')[0]);
    assert.deepEqual(clipboard, [SCIM_BASE_URL, SCIM_BASE_URL, SCIM_BASE_URL, SCIM_TOKEN]);
});

// team_security.test.js: a new SCIM token the dialog made but never showed. The ways it can fail, listed before its
// code: the notice shows when the token was shown; it is missing when the token's answer came after Security was left,
// or once the tab could no longer change things; the dropped token is held anywhere once the notice is set; the notice
// stays after a new token is shown, SCIM is turned off, or a kept read says SCIM is off or the tab can't change things;
// leaving Security and coming back loses it; a refused request shows it in place of the refusal's own sentence.
const MISSED_TOKEN = 'made-up-scim-token-1031';
const TOKEN_MISSED = 'A new token was made but wasn\'t shown, and the one before it has stopped working. Make a new token to copy one.';
// team_security.test.js: SCIM on with the token the server made in place of the one before (SCIM_ON's XMPL).
const SCIM_REMADE = { on: true, token_hint: '1031', token_date: iso(0), token_by: { user_id: 23, username: 'maya' } };
const token_row = draw => spaced(draw().find('NB-team-sso-scim-row')[0].text());
const held_anywhere = (dialog, token) => !!dialog.$sso_token ||
    JSON.stringify([dialog.security, dialog.security_view, dialog.drafts, dialog.errors]).includes(token);

// team_security.test.js: the owner confirms "Make a new token" and picks Members while it is out; the server makes it,
// and its answer comes; the owner comes back to Security, which reads the team's single sign-on again.
function token_answered_away() {
    const harness = security_dialog({ read: sso_read({ scim: scim(SCIM_ON) }) });
    const { dialog, sent, reads } = harness;
    dialog.ask_sso_scim_token();
    dialog.make_sso_scim_token();
    dialog.switch_to_tab('members');
    sent[0].success(Object.assign(sso_read({ scim: scim(SCIM_REMADE) }), { scim_token: MISSED_TOKEN }));
    assert.equal(held_anywhere(dialog, MISSED_TOKEN), false, 'The token answered away is dropped');
    dialog.switch_to_tab('security');
    reads[reads.length - 1].success(sso_read({ scim: scim(SCIM_REMADE) }));
    return harness;
}

test('a new SCIM token shown in its sheet leaves its row without the notice, and one answered after Security was left is dropped unseen and its row says so, through leaving and coming back', () => {
    const shown = security_dialog({ read: sso_read({ scim: scim(SCIM_ON) }) });
    shown.dialog.ask_sso_scim_token();
    shown.dialog.make_sso_scim_token();
    shown.sent[0].success(Object.assign(sso_read({ scim: scim(SCIM_REMADE) }), { scim_token: MISSED_TOKEN }));
    assert.equal(shown.draw().find('NB-team-sso-token-sheet')[0].find('NB-team-sso-token')[0].text(), MISSED_TOKEN);
    shown.dialog.close_sso_token();
    assert.ok(!token_row(shown.draw).includes(TOKEN_MISSED), token_row(shown.draw));

    const away = token_answered_away();
    const $tab = away.draw();
    assert.deepEqual($tab.find('NB-team-sso-token-sheet'), []);
    assert.ok(!$tab.text().includes(MISSED_TOKEN));
    assert.equal(held_anywhere(away.dialog, MISSED_TOKEN), false);
    assert.ok(token_row(away.draw).includes(TOKEN_MISSED), token_row(away.draw));
    // Leaving Security again, and a read that keeps SCIM on, keep the notice: that is when the owner reads it.
    away.dialog.switch_to_tab('members');
    away.dialog.switch_to_tab('security');
    away.reads[away.reads.length - 1].success(sso_read({ scim: scim(Object.assign({}, SCIM_REMADE, { last_request_date: iso(0) })) }));
    assert.ok(token_row(away.draw).includes(TOKEN_MISSED), token_row(away.draw));
});

test('a new SCIM token answered once the tab could no longer change things is never held, and its row says so when the tab can change things again', () => {
    const ended_message = read('apps/team/sso_policy.py').match(/ENDED_MESSAGE = gettext_lazy\(\s*"([^"]+)"/)[1];
    const ended = fields => sso_read(Object.assign({ can_change: false, enterprise_refusal: { reason: 'enterprise_only', message: ended_message } }, fields));
    const { dialog, sent, reads, draw, type } = security_dialog({ read: sso_read({ scim: scim(SCIM_ON) }) });
    // team_security.test.js: "Make a new token", then a session length saved while it is out. The server makes the
    // token, then finds the plan ended; the session length's answer, which says so, comes before the token's.
    dialog.ask_sso_scim_token();
    dialog.make_sso_scim_token();
    type('sso_days', '45');
    dialog.save_sso_days(false);
    assert.deepEqual(sent.map(change => change.action), ['sso/scim_token', 'sso/session_days']);
    sent[1].success(ended({ scim: scim(SCIM_REMADE), session_length: session_length({ days: 45 }) }));
    sent[0].success(Object.assign(sso_read({ scim: scim(SCIM_REMADE) }), { scim_token: MISSED_TOKEN }));
    assert.equal(held_anywhere(dialog, MISSED_TOKEN), false);
    assert.ok(!draw().text().includes(MISSED_TOKEN));
    // The read made once both are in finds the plan going again, with the token the server made.
    reads[reads.length - 1].success(sso_read({ scim: scim(SCIM_REMADE) }));
    assert.deepEqual(draw().find('NB-team-sso-token-sheet'), []);
    assert.ok(token_row(draw).includes(TOKEN_MISSED), token_row(draw));
});

test('the notice of a token made and not shown goes once a new token is shown, SCIM is turned off, or a kept read says SCIM is off or the tab can\'t change things', () => {
    const ended_message = read('apps/team/sso_policy.py').match(/ENDED_MESSAGE = gettext_lazy\(\s*"([^"]+)"/)[1];
    const ways = {
        'a new token shown, then Done': ({ dialog, sent }) => {
            dialog.ask_sso_scim_token();
            dialog.make_sso_scim_token();
            sent[sent.length - 1].success(Object.assign(sso_read({ scim: scim(SCIM_REMADE) }), { scim_token: 'made-up-scim-token-1032' }));
            dialog.close_sso_token();
        },
        // team_security.test.js: a session length saved while "Turn off" is out is answered first, from before SCIM
        // went off, so it is "Turn off"'s own answer that ends the notice.
        'SCIM turned off': ({ dialog, sent, type }) => {
            dialog.ask_sso_scim_off();
            dialog.turn_off_sso_scim();
            type('sso_days', '45');
            dialog.save_sso_days(false);
            sent[sent.length - 1].success(sso_read({ scim: scim(SCIM_REMADE), session_length: session_length({ days: 45 }) }));
            sent[sent.length - 2].success(sso_read({ scim: scim() }));
        },
        'a kept read with SCIM off': ({ dialog, reads }) => {
            dialog.load_security();
            reads[reads.length - 1].success(sso_read({ scim: scim() }));
        },
        // The plan ended draws no buttons and no notice; the notice must not come back with the plan.
        'a kept read whose plan ended': ({ dialog, reads }) => {
            dialog.load_security();
            reads[reads.length - 1].success(sso_read({ can_change: false, enterprise_refusal: { reason: 'enterprise_only', message: ended_message }, scim: scim(SCIM_REMADE) }));
            dialog.load_security();
            reads[reads.length - 1].success(sso_read({ scim: scim(SCIM_REMADE) }));
        },
    };
    for (const [way, end] of Object.entries(ways)) {
        const harness = token_answered_away();
        assert.ok(token_row(harness.draw).includes(TOKEN_MISSED), way);
        end(harness);
        assert.ok(!token_row(harness.draw).includes(TOKEN_MISSED), `${way}: ${token_row(harness.draw)}`);
    }
});

test('a refused SCIM token request shows the refusal\'s own sentence and no notice, even when it is answered after Security was left', () => {
    const refused = { code: -1, reason: 'provider_not_saved', message: 'Save your provider\'s settings first.' };
    const { dialog, sent, reads, draw } = security_dialog({ read: sso_read({ scim: scim(SCIM_ON) }) });
    dialog.ask_sso_scim_token();
    dialog.make_sso_scim_token();
    dialog.switch_to_tab('members');
    sent[0].success(refused);
    dialog.switch_to_tab('security');
    reads[reads.length - 1].success(sso_read({ scim: scim(SCIM_ON) }));
    const row = token_row(draw);
    assert.ok(row.includes(refused.message), row);
    assert.ok(!row.includes(TOKEN_MISSED), row);
});

// team_security.test.js: a token request that got no answer at all (the connection dropped), as assetmodel.js
// make_request's error callback hands it on: a jqXHR, with no code of the server's.
const NO_ANSWER = { status: 0, readyState: 0, statusText: 'error' };

test('a token request that got no answer shows what it shows today, and the next read decides: another token hint sets the notice, the same hint or SCIM still off sets none', () => {
    const no_answer = 'That didn\'t go through. Check your connection and try again.';
    // team_security.test.js: SCIM as the tab showed it when the request went out, SCIM as the next read finds it, and
    // whether the notice shows then. With SCIM off the request is "Make a token", with no hint before it.
    const cases = {
        'another hint': [SCIM_ON, SCIM_REMADE, true],
        'the same hint': [SCIM_ON, SCIM_ON, false],
        'SCIM was off and is on': [{}, SCIM_REMADE, true],
        'SCIM still off': [{}, {}, false],
    };
    const seen = {};
    for (const [name, [before, after]] of Object.entries(cases)) {
        const { dialog, sent, reads, draw } = security_dialog({ read: sso_read({ scim: scim(before) }) });
        dialog.ask_sso_scim_token();
        dialog.make_sso_scim_token();
        sent[0].failure(NO_ANSWER);
        const row = token_row(draw);
        assert.ok(row.includes(no_answer) && !row.includes(TOKEN_MISSED), `${name}: ${row}`);
        dialog.load_security();
        reads[reads.length - 1].success(sso_read({ scim: scim(after) }));
        seen[name] = token_row(draw).includes(TOKEN_MISSED);
    }
    assert.deepEqual(seen, Object.fromEntries(Object.entries(cases).map(([name, [, , notice]]) => [name, notice])));
});

test('the token hint remembered after a request that got no answer is let go once a read has compared it', () => {
    const { dialog, sent, reads, draw } = security_dialog({ read: sso_read({ scim: scim(SCIM_ON) }) });
    dialog.ask_sso_scim_token();
    dialog.make_sso_scim_token();
    sent[0].failure(NO_ANSWER);
    dialog.load_security();
    reads[reads.length - 1].success(sso_read({ scim: scim(SCIM_ON) }));
    // A token made after that, in another window, is not one this dialog made and missed.
    dialog.load_security();
    reads[reads.length - 1].success(sso_read({ scim: scim(SCIM_REMADE) }));
    assert.ok(!token_row(draw).includes(TOKEN_MISSED), token_row(draw));
});

test('a refused token request remembers no hint, so a later read with another token hint sets no notice', () => {
    const message = 'Save your provider\'s settings first.';
    const refusals = {
        'a refusal in the answer': ({ sent }) => sent[0].success({ code: -1, reason: 'provider_not_saved', message: message }),
        'a refusal with an HTTP error': ({ sent }) => sent[0].failure({ status: 400, responseJSON: { code: -1, reason: 'provider_not_saved', message: message } }),
    };
    for (const [way, refuse] of Object.entries(refusals)) {
        const harness = security_dialog({ read: sso_read({ scim: scim(SCIM_ON) }) });
        const { dialog, reads, draw } = harness;
        dialog.ask_sso_scim_token();
        dialog.make_sso_scim_token();
        refuse(harness);
        assert.ok(token_row(draw).includes(message), way);
        // team_security.test.js: a token made meanwhile in another window, not by this request.
        dialog.load_security();
        reads[reads.length - 1].success(sso_read({ scim: scim(SCIM_REMADE) }));
        assert.ok(!token_row(draw).includes(TOKEN_MISSED), `${way}: ${token_row(draw)}`);
    }
});

test('SCIM on without its token\'s date or hint says only "On.", never a sentence with a gap, and with both says the whole line', () => {
    const token_row = fields => {
        const { draw } = security_dialog({ read: sso_read({ scim: scim(Object.assign({}, SCIM_ON, fields)) }) });
        return spaced(draw().find('NB-team-sso-scim-row')[0].text());
    };
    const whole = token_row({});
    assert.ok(/On\. Token made .+ by maya, ends in XMPL\./.test(whole), whole);
    const sparse = {
        'a date without a hint': { token_hint: null },
        'a date with an empty hint': { token_hint: '' },
        'a hint without a date': { token_date: null },
        'neither': { token_date: null, token_hint: null, token_by: null }
    };
    for (const [name, fields] of Object.entries(sparse)) {
        const text = token_row(fields);
        assert.ok(text.includes('On.'), `${name}: ${text}`);
        assert.ok(!text.includes('Token made') && !text.includes('ends in'), `${name}: ${text}`);
    }
});

test('"Make a new token" and "Turn off" are sent only once their question is answered, and no token is made before the provider is saved', () => {
    const { dialog, draw, sent } = security_dialog({ read: sso_read({ scim: scim(SCIM_ON) }) });
    const $scim = () => draw().find('NB-team-sso-scim')[0];

    dialog.ask_sso_scim_token();
    assert.deepEqual([sent, $scim().find('NB-team-sso-scim-new-confirm').length], [[], 1]);
    dialog.make_sso_scim_token();
    sent[0].failure({});
    dialog.security_step_back();
    dialog.ask_sso_scim_off();
    assert.deepEqual([sent.length, $scim().find('NB-team-sso-scim-off-confirm').length], [1, 1]);
    dialog.turn_off_sso_scim();
    assert.deepEqual(sent.map(change => change.action), ['sso/scim_token', 'sso/scim_off']);

    // Off, the first token needs no question.
    const off = security_dialog();
    off.dialog.ask_sso_scim_token();
    assert.deepEqual(off.sent.map(change => change.action), ['sso/scim_token']);

    // Before the provider is saved the server's reason shows, and Make a token is off and sends nothing.
    const not_saved = { reason: 'provider_not_saved', message: 'Save your provider\'s settings first.' };
    const unsaved = security_dialog({ read: sso_read({ scim: scim({ can_change: false, refusal: not_saved }) }) });
    const $unsaved = unsaved.draw().find('NB-team-sso-scim')[0];
    assert.ok(spaced($unsaved.text()).includes(not_saved.message));
    assert.equal($unsaved.find('NB-team-sso-scim-token')[0].attrs.disabled, true);
    unsaved.dialog.ask_sso_scim_token();
    assert.deepEqual(unsaved.sent, []);
});

// ==========================================
// = Single sign-on outside the Security tab =
// ==========================================

// team_security.test.js: personal_email as GET /team/ and GET /team/sso/personal_email send it
// (apps/team/sso_recovery.py personal_email_state), and the server's answer to an address added.
const ASK_MESSAGE = 'Add a personal email so you can get back into this account if you leave Harbor Dispatch.';
const personal_email = fields => Object.assign({ asked: true, message: ASK_MESSAGE, email: null, confirmed: false, pending_email: null }, fields);
const NOT_ASKED = { asked: false, message: null };
const link_sent = email => ({
    code: 1, message: 'We sent a link to ' + email + '. Open it within 7 days to confirm the address.',
    personal_email: personal_email({ pending_email: email }),
});

// team_security.test.js: the team dialog on Members, its team carrying personal_email, with preferences saved as
// assetmodel.js preference saves them (into NEWSBLUR.Preferences and to the server). members draws the whole tab,
// card the personal email card alone and team_group the Team group.
function members_dialog(state, options) {
    options = options || {};
    const role = options.role || 'member';
    const team = {
        id: options.team_id || 1, name: 'Harbor Dispatch', status: 'active', role: role, members: MEMBERS, plan: 'team',
        seat_limit: 10, seats_used: 5, invites: [], personal_email: state,
    };
    const harness = security_dialog({ role: role, team: team, tab: 'members', read: null });
    harness.context.document.createTextNode = text => String(text);
    const saved = [];
    Object.assign(harness.NEWSBLUR.Preferences, options.preferences || {});
    harness.dialog.personal_email_view = { editing: false, notice: null, sending: null };
    harness.dialog.model.preference = (name, value) => {
        saved.push([name, value]);
        harness.NEWSBLUR.Preferences[name] = value;
    };
    harness.dialog.close = () => { harness.closed = true; };
    return Object.assign(harness, {
        saved,
        members: () => element('div', {}, harness.dialog.make_members_tab()),
        card: () => element('div', {}, harness.dialog.make_members_tab()).find('NB-team-personal-email')[0] || null,
        team_group: () => harness.dialog.make_team_group(harness.NEWSBLUR.ReaderTeam.team_sections(harness.dialog.team)),
    });
}

test('the personal email card shows on Members to someone asked with none confirmed, until they dismiss it for that team', () => {
    // apps/team/sso_recovery.py: the owner, staff and anyone else not asked read asked false; a team that requires
    // nothing sends null, and then nothing is drawn or sent.
    for (const state of [null, personal_email(NOT_ASKED), personal_email({ email: 'casey@home.example', confirmed: true })]) {
        const { card, dialog, sent } = members_dialog(state);
        assert.equal(card(), null, JSON.stringify(state));
        dialog.add_personal_email(false);
        dialog.add_personal_email(true);
        assert.deepEqual(sent, []);
    }

    const asked = members_dialog(personal_email());
    const $card = asked.card();
    assert.ok(spaced($card.text()).includes(ASK_MESSAGE), $card.text());
    assert.equal($card.find('NB-team-personal-email-input').length, 1);

    asked.dialog.dismiss_personal_email();
    assert.equal(asked.card(), null);
    assert.equal(asked.saved.length, 1);
    assert.deepEqual(asked.sent, []);
    // The preference comes back with the page, so the card stays gone for this team and asks again on another.
    const preferences = Object.fromEntries(asked.saved);
    assert.equal(members_dialog(personal_email(), { preferences }).card(), null);
    assert.notEqual(members_dialog(personal_email(), { preferences, team_id: 2 }).card(), null);
});

test('Add sends the address typed and nothing else, and a refusal shows the server\'s words with what was typed kept', () => {
    const { dialog, sent, type, card } = members_dialog(personal_email());
    type('personal_email', '   ');
    dialog.add_personal_email(false);
    assert.deepEqual(sent, []);

    type('personal_email', ' casey@home.example ');
    dialog.add_personal_email(false);
    assert.deepEqual(sent.map(change => [change.action, change.params]), [['sso/personal_email/add', { email: 'casey@home.example' }]]);

    const refusal = { code: -1, reason: 'email_taken', message: 'Another account uses that email. Try a different one.' };
    sent[0].failure(refusal);
    const $card = card();
    assert.ok(spaced($card.text()).includes(refusal.message), $card.text());
    assert.equal($card.find('NB-team-personal-email-input').length, 1);
    assert.equal(dialog.drafts.personal_email, ' casey@home.example ');
});

test('once Add goes through the card says where the link went in the server\'s words, and Send again sends that address', () => {
    const { dialog, sent, type, card } = members_dialog(personal_email());
    type('personal_email', 'casey@home.example');
    dialog.add_personal_email(false);
    const answer = link_sent('casey@home.example');
    sent[0].success(answer);

    const $card = card();
    assert.ok(spaced($card.text()).includes(answer.message), $card.text());
    assert.equal($card.find('NB-team-personal-email-input').length, 0);
    // Send again reads no field: the address is the one the server answered with.
    type('personal_email', 'someone@else.example');
    dialog.add_personal_email(true);
    assert.deepEqual(sent.map(change => change.params), [{ email: 'casey@home.example' }, { email: 'casey@home.example' }]);
});

test('an Add answered after more was typed keeps what was typed', () => {
    const { dialog, sent, type } = members_dialog(personal_email());
    type('personal_email', 'casey@home.example');
    dialog.add_personal_email(false);
    type('personal_email', 'casey@work.example');
    sent[0].success(link_sent('casey@home.example'));
    assert.equal(dialog.drafts.personal_email, 'casey@work.example');
});

test('the server\'s sentence and the address go into the card as text, never as markup', () => {
    // A team's name is whatever its owner typed, and the server's sentence carries it.
    const message = 'Add a personal email so you can get back into this account if you leave <img src=x onerror=alert(1)>.';
    const address = '<b onmouseover=alert(1)>casey</b>@home.example';
    for (const [state, text] of [[personal_email({ message }), message], [personal_email({ pending_email: address }), address]]) {
        const $card = members_dialog(state).card();
        const holding = [$card].concat($card.all()).filter(node => node.own.includes(text));
        assert.ok(holding.length > 0, text);
        assert.ok(holding.every(node => !node.markup), text);
    }
});

test('"Use a different address" opens the field over the waiting address, and Escape closes it without closing the dialog', () => {
    const harness = members_dialog(personal_email({ pending_email: 'casey@home.example' }));
    const { dialog, card } = harness;
    dialog.edit_personal_email(true);
    assert.equal(card().find('NB-team-personal-email-input').length, 1);
    dialog.step_back();
    assert.equal(card().find('NB-team-personal-email-input').length, 0);
    assert.equal(harness.closed, undefined);
    assert.equal(dialog.focus_after_render, 'personal-email-other');
});

// team_security.test.js: the Account dialog (media/js/newsblur/reader/reader_account.js) with its personal email
// read and changes recorded for a test to answer. row is the row it last placed under Email address (null for none),
// type puts text in that row's field, and keydown runs the dialog's key handler on the field.
function account_dialog() {
    const context = security_context();
    vm.runInNewContext(read('media/js/newsblur/reader/reader_account.js'), context);
    const reads = [];
    const sent = [];
    const keys = [];
    let placed;
    const input = () => (placed ? placed.find('NB-account-personal-email-input')[0] : null);
    const empty = () => ({ length: 0, val: () => '', focus() {} });
    context.$ = Object.assign(selector => {
        const node = selector == '.NB-account-personal-email-input' && input();
        return node ? { length: 1, val: () => node.attrs.value || '', focus() {} } : empty();
    }, { make: element, noop() {}, trim: value => String(value == null ? '' : value).trim() });
    context.document.activeElement = null;
    const account = Object.create(context.NEWSBLUR.ReaderAccount.prototype);
    account.$modal = { on: (event, selector, handler) => keys.push({ event, selector, handler }) };
    account.model = {
        fetch_personal_email: (success, failure) => reads.push({ success, failure }),
        team_action: (action, params, success, failure) => sent.push({ action, params: plain(params), success, failure }),
    };
    account.place_personal_email_row = $row => { placed = $row; };
    const type = value => { input().attrs.value = value; };
    const keydown = which => {
        let prevented = false;
        keys.find(entry => entry.selector == '.NB-account-personal-email-input').handler({
            which, preventDefault() { prevented = true; }, stopPropagation() {},
        });
        return prevented;
    };
    const open = state => {
        account.fetch_personal_email();
        reads[reads.length - 1].success({ code: 1, personal_email: state });
    };
    return { context, account, reads, sent, type, keydown, open, row: () => placed };
}

test('Account reads the personal email once as it opens and draws its row only for someone it concerns', () => {
    const failed = account_dialog();
    failed.account.fetch_personal_email();
    assert.equal(failed.reads.length, 1);
    failed.reads[0].failure({ status: 500 });
    assert.equal(failed.row(), undefined);

    // Not asked and holding no address: the read answers, and no row is drawn.
    const none = account_dialog();
    none.open(personal_email({ asked: false, message: null }));
    assert.equal(none.row(), null);

    const asked = account_dialog();
    asked.open(personal_email());
    assert.ok(spaced(asked.row().text()).includes(ASK_MESSAGE));
    assert.equal(asked.row().find('NB-account-personal-email-input').length, 1);
    // Someone a team no longer asks still reads, and can remove, the address they hold.
    const kept = account_dialog();
    kept.open(personal_email({ asked: false, message: null, email: 'casey@home.example', confirmed: true }));
    assert.deepEqual(['NB-account-personal-email-remove', 'NB-account-personal-email-change'].map(name => kept.row().find(name).length), [1, 0]);
});

test('Account\'s row draws the address as text, left to right, never as markup', () => {
    const address = '<img src=x onerror=alert(1)>@home.example';
    for (const state of [personal_email({ email: address, confirmed: true }), personal_email({ pending_email: address })]) {
        const { open, row } = account_dialog();
        open(state);
        const holding = [row()].concat(row().all()).filter(node => node.own.includes(address));
        assert.ok(holding.length > 0);
        assert.ok(holding.every(node => !node.markup && node.attrs.dir == 'ltr'), JSON.stringify(state));
    }
});

test('Remove posts at once and the row shows the server\'s words, even to someone no longer asked', () => {
    const { account, open, sent, row } = account_dialog();
    open(personal_email({ asked: false, message: null, email: 'casey@home.example', confirmed: true }));
    account.remove_personal_email();
    assert.deepEqual(sent.map(change => [change.action, change.params]), [['sso/personal_email/remove', {}]]);
    const removed = 'Your personal email is removed.';
    sent[0].success({ code: 1, message: removed, personal_email: personal_email({ asked: false, message: null }) });
    assert.ok(spaced(row().text()).includes(removed), row().text());
    assert.deepEqual(row().find('NB-modal-submit-button'), []);
});

test('Account\'s Add sends the address alone, a refusal keeps what was typed, and an answer after more typing keeps that too', () => {
    const { account, open, sent, type, row } = account_dialog();
    open(personal_email());
    type(' casey@home.example ');
    account.add_personal_email(false);
    assert.deepEqual(sent[0].params, { email: 'casey@home.example' });
    const refusal = { code: -1, reason: 'own_email', message: 'That\'s this account\'s own email. Add one you\'ll keep if you leave the team.' };
    sent[0].failure(refusal);
    assert.ok(spaced(row().text()).includes(refusal.message));
    assert.equal(row().find('NB-account-personal-email-input')[0].attrs.value, ' casey@home.example ');

    type('casey@home.example');
    account.add_personal_email(false);
    type('casey@work.example');
    sent[1].success(link_sent('casey@home.example'));
    account.edit_personal_email(true, 'other');
    assert.equal(row().find('NB-account-personal-email-input')[0].attrs.value, 'casey@work.example');
});

test('Save never sends the personal email field, and Enter in it adds the address instead of submitting the form', () => {
    const { context, account, open, type, keydown, sent, row } = account_dialog();
    open(personal_email());
    type('casey@home.example');
    account.render_personal_email();
    assert.equal(keydown(13), true);
    assert.deepEqual(sent.map(change => change.params), [{ email: 'casey@home.example' }]);

    // reader_account.js serialize_preferences, run over a form holding the Email address field and the row, with a $
    // that reads its selectors ("input[type=text]", "input[type=radio]:checked", "select") against what was drawn.
    const $form = element('form', { className: 'NB-preferences-form' }, [
        element('input', { type: 'text', name: 'email', value: 'priya@example.com' }), row(),
    ]);
    const nodes = $form.all();
    const matches = (node, simple) => {
        const [, tag, type_name, checked] = simple.trim().match(/^(\w+)(?:\[type=(\w+)\])?(:checked)?$/);
        return node.tag == tag && (!type_name || node.attrs.type == type_name) && (!checked || !!node.attrs.checked);
    };
    context.$ = Object.assign((selector, scope) => {
        if (selector && selector.tag) return { attr: name => selector.attrs[name], val: () => selector.attrs.value, is: () => !!selector.attrs.checked };
        const found = scope ? nodes.filter(node => String(selector).split(',').some(simple => matches(node, simple))) : [];
        return { each: callback => found.forEach(node => callback.call(node)) };
    }, { make: element });
    assert.deepEqual(plain(account.serialize_preferences.call({ $modal: { find: () => $form } })), { email: 'priya@example.com' });
});

test('Change opens the field with the address kept until a new one is confirmed, and Cancel puts the keyboard back on Change', () => {
    const { account, open, row } = account_dialog();
    open(personal_email({ email: 'casey@home.example', confirmed: true }));
    account.edit_personal_email(true, 'change');
    assert.ok(spaced(row().text()).includes('casey@home.example stays your personal email until the new one is confirmed.'));
    assert.equal(row().find('NB-account-personal-email-remove').length, 0);
    account.edit_personal_email(false);
    assert.equal(row().find('NB-account-personal-email-change').length, 1);
    assert.equal(account.personal_email.focus, 'change');
});

// team_security.test.js: the staff User Admin dialog's Team block (media/js/newsblur/reader/reader_admin.js) drawn
// from GET /team/staff's answer (apps/team/views.py _staff_response), its actions recorded for a test to answer.
// Dates are written as the server writes them, in GMT; this test runs in Los Angeles, eight hours behind.
function staff_dialog(data) {
    const context = security_context();
    vm.runInNewContext(read('media/js/newsblur/reader/reader_admin.js'), context);
    const sent = [];
    const $team = element('div', { className: 'NB-admin-team' });
    $team.empty = () => { $team.kids.length = 0; return $team; };
    const field = () => $team.find('NB-admin-team-closed-email')[0];
    const nothing = () => ({ length: 0, prop() { return this; }, first() { return this; }, focus() {} });
    context.$ = Object.assign(selector => {
        if (selector == '.NB-admin-team') return $team;
        if (selector == '.NB-admin-team-closed-email' && field()) {
            return { length: 1, val: () => field().attrs.value || '', first() { return this; }, focus() {} };
        }
        if (selector == '.NB-admin-action-closed-sites') return { length: 1, prop: () => false, first() { return this; }, focus() {} };
        return nothing();
    }, { make: element, trim: value => String(value == null ? '' : value).trim() });
    const admin = Object.create(context.NEWSBLUR.ReaderUserAdmin.prototype);
    admin.user = { get: () => 31 };
    admin.model = { team_staff_action: (action, params, success, failure) => sent.push({ action, params: plain(params), success, failure }) };
    admin.render_team(data);
    return {
        admin, sent, $team, type: value => { field().attrs.value = value; }, typed: () => field().attrs.value,
        text: () => spaced($team.text()),
    };
}

const closed_account = fields => Object.assign({
    team_id: 1, team_name: 'Harbor Dispatch', closed_date: '2026-12-10 03:00:00.123456', personal_email_confirmed: true,
    export_requested_date: null, export_sent_date: null,
}, fields);
const staff_read = closed => ({ code: 1, team: null, can_comp: false, closed_account: closed });

test('the staff dialog says when and why an account closed, whether a personal email is confirmed, and when its sites went', () => {
    const { text } = staff_dialog(staff_read(closed_account({ export_sent_date: '2026-12-11 04:30:00' })));
    assert.ok(text().includes('Closed on December 9, 2026 when its seat on Harbor Dispatch ended.'), text());
    assert.ok(text().includes('Personal email confirmed'), text());
    assert.ok(text().includes('Sites asked for:Never'), text());
    assert.ok(text().includes('Sites sent:December 10, 2026'), text());
    // An account that isn't closed has no block.
    assert.ok(!staff_dialog(staff_read(null)).text().includes('Closed account'));
});

test('a team lists its closed accounts by name with the day each closed, and has no such row when there are none', () => {
    const team = accounts => ({
        id: 1, name: 'Harbor Dispatch', role: 'member', owner: 'maya', plan: 'team_enterprise', status: 'active', seats_used: 3,
        seat_limit: 10, max_seat_limit: 1000, billing_provider: null, billing_reference: null, paid_through: null, comped: true,
        pending_plan: null, pending_owner: null, members: [{ username: 'maya', role: 'owner' }], closed_accounts: accounts,
    });
    const listed = staff_dialog({ code: 1, can_comp: false, closed_account: null, team: team([
        { user_id: 26, username: 'jordan', closed_date: '2026-12-10 03:00:00', personal_email_confirmed: false, export_requested_date: null, export_sent_date: null },
        { user_id: 27, username: 'noor', closed_date: '2026-12-08 12:00:00', personal_email_confirmed: true, export_requested_date: null, export_sent_date: null },
    ]) }).text();
    assert.ok(listed.includes('jordan, closed on December 9, 2026, no confirmed personal email'), listed);
    assert.ok(listed.includes('noor, closed on December 8, 2026, personal email confirmed'), listed);
    assert.ok(!staff_dialog({ code: 1, can_comp: false, closed_account: null, team: team([]) }).text().includes('Closed accounts:'));
});

test('"Send their sites" posts the address typed and shows the server\'s sentence, and a refusal keeps the address', () => {
    const { admin, sent, type, typed, text } = staff_dialog(staff_read(closed_account()));
    type(' casey@home.example ');
    admin.send_closed_sites();
    assert.deepEqual(sent.map(change => [change.action, change.params]), [['closed_sites', { user_id: 31, email: 'casey@home.example' }]]);
    const refusal = { code: -1, reason: 'invalid_email', message: 'That isn\'t an email address.' };
    sent[0].failure(refusal);
    assert.ok(text().includes(refusal.message), text());
    assert.equal(typed(), ' casey@home.example ');

    admin.send_closed_sites();
    const message = 'Their sites are on their way to casey@home.example.';
    sent[1].success(Object.assign(staff_read(closed_account({ export_sent_date: '2026-12-10 18:00:00' })), { message }));
    assert.ok(text().includes(message), text());
});

test('"Open the account" asks first in place, and posts only once the question is answered', () => {
    const { admin, sent, $team, text } = staff_dialog(staff_read(closed_account()));
    assert.deepEqual($team.find('NB-admin-action-open-closed-confirm'), []);
    admin.ask_open_closed(true);
    assert.ok(text().includes('Open this account? It will hold no seat, and its owner can sign in with a password reset.'), text());
    assert.deepEqual(sent, []);
    admin.ask_open_closed(false);
    assert.deepEqual($team.find('NB-admin-action-open-closed-confirm'), []);

    admin.ask_open_closed(true);
    admin.closed_action({ length: 1, prop: () => false }, 'open_closed_account', {});
    assert.deepEqual(sent.map(change => [change.action, change.params]), [['open_closed_account', { user_id: 31 }]]);
    sent[0].success(Object.assign(staff_read(null), { message: 'The account is open. It holds no seat.' }));
    assert.ok(text().includes('The account is open. It holds no seat.'), text());
    assert.ok(!text().includes('Closed account'), text());
});

test('a member of a team that requires single sign-on reads so on Members, and nobody else does', () => {
    const line = 'Your team signs in with single sign-on.';
    const says = (state, role) => spaced(members_dialog(state, { role }).team_group().text()).includes(line);
    assert.deepEqual([says(personal_email(), 'member'), says(personal_email(NOT_ASKED), 'member')], [true, true]);
    assert.deepEqual([says(personal_email(NOT_ASKED), 'owner'), says(personal_email(NOT_ASKED), 'manager'), says(null, 'member')], [false, false, false]);
});
