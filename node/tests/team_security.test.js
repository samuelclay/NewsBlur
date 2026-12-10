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
// what the dialog draws. find lists every element under it carrying a class.
function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [], own: '', length: 1 };
    node[0] = node;
    node.text = value => {
        if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
        node.own = String(value);
        return node;
    };
    node.html = value => { node.own = String(value); return node; };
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
        if (typeof value == 'string') node.own = value;
        else if (Array.isArray(value)) add(value);
        else if (value && value.tag) add([value]);
        else if (value) Object.assign(node.attrs, value);
    };
    take(attributes);
    if (children !== undefined) take(children);
    return node;
}

// team_security.test.js: the Security tab's rules (media/js/newsblur/common/team_security.js) and the team dialog
// (media/js/newsblur/reader/reader_team.js, with common/settings_dialog.js's rows and cards and
// common/team_notifications.js's state marks) on the underscore the reader ships, with gettext's English.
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

// team_security.test.js: GET /team/sso for an active Premium Team Enterprise team's owner.
function sso_read(fields) {
    return Object.assign({
        code: 1, team_id: 1, plan: 'team_enterprise', enterprise_refusal: null, can_change: true, domains: four(), domains_limit: 20,
        client_secrets_available: true, provider: null, require_sso: { on: false }, session_length: { days: null }, scim: { on: false },
    }, fields);
}

// team_security.test.js: GET /team/sso as the demo team, on Premium Team, really answers its owner and manager.
const premium_team_read = () => ({
    code: 1, team_id: 1, plan: 'team', can_change: false, domains: [], domains_limit: 20, client_secrets_available: false, provider: null,
    enterprise_refusal: { reason: 'enterprise_only', message: 'Single sign-on is part of Premium Team Enterprise.' },
    require_sso: { on: false }, session_length: { days: null }, scim: { on: false },
});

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
        security_view: { record_open: {}, retry: {}, editing: false, replace_secret: false, way: null, subject: null, file: null, help: null, watch: null },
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
];

test('a manager reads the whole tab with no control that changes anything, and nothing of the client secret', () => {
    const saml = security_dialog({ role: 'manager', read: sso_read({ can_change: false, provider: provider('saml', true, { test_url: null }) }) });
    // apps/team/sso_views.py sends a manager no secret hint; the tab must not show one even if a read carried it.
    const oidc = security_dialog({ role: 'manager', read: sso_read({ can_change: false, provider: provider('oidc', true, { test_url: null }) }) });

    for (const { dialog, draw, sent, type, uploads } of [saml, oidc]) {
        const $tab = draw();
        for (const control of CHANGE_CONTROLS) assert.deepEqual($tab.find(control), [], control);
        assert.ok(!$tab.all().some(node => node.attrs.type == 'password'));
        const text = spaced($tab.text());
        assert.ok(text.includes('Only the team\'s owner can change these settings.'), text);
        assert.ok(!text.includes('8f2c'), text);
        // What was saved is still read: the domains, NewsBlur's details and the provider's line.
        assert.ok(text.includes('harbordispatch.com') && text.includes('harbordispatch.okta.com'), text);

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
        const { dialog, draw, sent, uploads, type } = security_dialog({ role: role, read: premium_team_read() });
        const $tab = draw();
        const groups = $tab.find('NB-team-sso-group');
        assert.equal(groups.length, 3);
        for (const group of groups) assert.deepEqual([group.attrs.inert, group.attrs['aria-disabled']], ['', 'true']);
        const inside = groups.flatMap(group => group.all());
        for (const node of inside.filter(node => node.tag == 'input' || node.tag == 'button')) assert.equal(node.attrs.disabled, true, node.attrs.className);
        for (const card of $tab.find('NB-pref-field-card')) assert.deepEqual([card.attrs.tabindex, card.attrs['aria-disabled']], ['-1', 'true']);
        // The card on top, with the way to the plan for the owner alone.
        assert.ok(spaced($tab.text()).includes('Single sign-on is part of Premium Team Enterprise'));
        assert.equal($tab.find('NB-team-open-upgrade').length, role == 'owner' ? 1 : 0);

        type('sso_domain', 'harbordispatch.com');
        dialog.add_sso_domain();
        dialog.choose_sso_protocol('saml');
        dialog.choose_sso_protocol('oidc');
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

test('an account on no team, or a member, never asks for the read, even opened with team_tab=security', () => {
    for (const role of ['member', null]) {
        const team = role ? { id: 1, name: 'Harbor Dispatch', status: 'active', role: role, members: MEMBERS } : null;
        const { dialog, reads } = security_dialog({ role: role, read: null, team: team });
        dialog.model.fetch_team = success => success({ code: 1, team: team });
        dialog.load_team();
        dialog.switch_to_tab('security');
        dialog.load_security();
        assert.deepEqual(reads, [], String(role));
        if (team) assert.ok(!dialog.visible_tabs().some(tab => tab.name == 'security'));
    }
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
