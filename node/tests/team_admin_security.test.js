const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_admin_security.test.js: pure rules (media/js/newsblur/common/team_admin_security.js) and DOM/integration
// checks for Step 23 Admin and security (Section 17) across assetmodel.js and reader_team.js: invite preselections,
// Team Groups & Enterprise IdP sync, Client Workspaces, Usage Dashboard, Premium Team Google/Microsoft OIDC,
// built-in TOTP 2FA enrollment/recovery/disable & team compliance, Enterprise Compliance Suite (audit CSV, SIEM,
// sign-in history, IP allowlist, data retention, full ZIP export), secret hygiene, lapsed team state, and
// Step 23 activity log entries.
process.env.TZ = 'America/Los_Angeles';

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));
const gettext = text => text;
const ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
const interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

const MEMBERS = [
    { user_id: 23, username: 'maya', role: 'owner' },
    { user_id: 25, username: 'priya', role: 'member' },
    { user_id: 26, username: 'jordan', role: 'member' },
];

function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [], own: '', length: 1 };
    node[0] = node;
    node.text = value => {
        if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
        node.own = String(value);
        return node;
    };
    node.html = value => {
        if (value === undefined) return node.text();
        node.own = String(value);
        return node;
    };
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
    node.addClass = name => {
        node.attrs.className = ((node.attrs.className || '') + ' ' + name).trim();
        return node;
    };
    node.toggleClass = (name, on) => {
        node.attrs.className = node.classes().filter(each => each && each != name).concat(on ? [name] : []).join(' ');
        return node;
    };
    node.empty = () => { node.kids = []; node.own = ''; return node; };
    node.append = value => { take(value); return node; };
    node.classes = () => String(node.attrs.className || '').split(/\s+/).filter(Boolean);
    node.find = class_name => node.kids.filter(kid => kid && typeof kid != 'string').flatMap(kid =>
        (kid.classes().includes(class_name) ? [kid] : []).concat(kid.find(class_name)));
    node.find_tag = target_tag => node.kids.filter(kid => kid && typeof kid != 'string').flatMap(kid =>
        (kid.tag === target_tag ? [kid] : []).concat(kid.find_tag(target_tag)));
    const add = items => [].concat(items).flat(Infinity).forEach(item => { if (item || item === 0) node.kids.push(item); });
    const take = value => {
        if (typeof value == 'string') node.own += value;
        else if (Array.isArray(value)) add(value);
        else if (value && value.tag) add([value]);
        else if (value) Object.assign(node.attrs, value);
    };
    take(attributes);
    if (children !== undefined) take(children);
    return node;
}

function admin_context(user_id, fields) {
    const chain = new Proxy(function () {}, {
        get: (target, key) => (key === 'length' ? 0 : key === Symbol.toPrimitive ? () => 0 : chain),
        apply: () => chain,
    });
    const context = vm.createContext({
        NEWSBLUR: {
            Views: {},
            Modal: function () {},
            Globals: { is_authenticated: true, user_id: user_id || 25 },
            Preferences: {},
            reader: {},
            utils: {
                interpolate_nodes: (message, nodes) => [message.replace(/%\((\w+)\)s/g, (match, name) => (typeof nodes[name] == 'string' ? nodes[name] : nodes[name].text()))],
                hide_tip: () => {},
            },
            text_utils: { decode_entities: text => text },
        },
        Backbone: {
            Router: { extend: proto => proto },
            View: { extend: (proto, statics) => Object.assign(function () {}, statics, { prototype: proto }) },
        },
        gettext,
        ngettext,
        interpolate,
        pgettext: (ctx, text) => text,
        document: { documentElement: { lang: 'en' } },
        window: {},
        setTimeout: () => 0,
        clearTimeout: () => {},
        Intl: Intl,
        JSON: JSON,
    });
    context.$ = Object.assign(selector => {
        if (fields && selector in fields) {
            return { length: 1, val: () => fields[selector], focus: () => {} };
        }
        return chain;
    }, {
        make: element,
        trim: value => String(value == null ? '' : value).trim(),
        extend: Object.assign,
        toJSON: JSON.stringify,
        favicon_el: () => null,
    });
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_read_status.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_security.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_admin_security.js'), context);
    vm.runInContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

const SAMPLE_GROUPS = [
    {
        id: 11,
        name: 'Security Desk',
        description: 'AppSec and incident response',
        external_id: '',
        synced_from_idp: false,
        member_ids: [23, 25],
        members: [{ user_id: 23, username: 'maya' }, { user_id: 25, username: 'priya' }],
        folder_ids: [4],
        folders: [{ folder_id: 4, title: 'Security' }],
        created_at: 1765123200,
    },
];

const SAMPLE_WORKSPACES = [
    {
        id: 21,
        name: 'Acme Launch',
        client_name: 'Acme Corp',
        description: 'Competitor and press tracking',
        color: '#2563EB',
        folder_ids: [3],
        folders: [{ folder_id: 3, title: 'Competitors' }],
        channel_ids: [8],
        channels: [{ channel_id: 8, name: '#acme-alerts' }],
        member_ids: [25],
        members: [{ user_id: 25, username: 'priya' }],
        group_ids: [11],
        groups: [{ group_id: 11, name: 'Security Desk' }],
        created_at: 1765123200,
    },
];

const SAMPLE_USAGE = {
    days: 30,
    summary: {
        total_teammates: 3,
        active_teammates: 2,
        active_pct: 66.7,
        total_sites: 5,
        most_read_count: 2,
        unread_sites_count: 1,
    },
    teammates: [
        { user_id: 25, username: 'priya', active: true, actions: 19, last_active_at: 1765123200 },
        { user_id: 23, username: 'maya', active: true, actions: 8, last_active_at: 1765036800 },
        { user_id: 26, username: 'jordan', active: false, actions: 0, last_active_at: null },
    ],
    most_read_sites: [
        { feed_id: 101, title: 'Krebs on Security', feed_address: 'https://krebsonsecurity.com/feed', folder_id: 4, folder_title: 'Security', stories_received: 22, reads: 18, last_story_at: 1765123200 },
        { feed_id: 102, title: 'TechWire', feed_address: 'https://techwire.example/rss', folder_id: 3, folder_title: 'Competitors', stories_received: 40, reads: 12, last_story_at: 1765120000 },
    ],
    unread_sites: [
        { feed_id: 109, title: 'PR Newswire Dump', feed_address: 'https://pr.example/rss', folder_id: 3, folder_title: 'Competitors', stories_received: 84, reads: 0, last_story_at: 1765123200 },
    ],
};

const SAMPLE_AUTH = {
    can_edit: true,
    two_factor_available: true,
    require_two_factor: false,
    viewer_two_factor_enabled: false,
    viewer_recovery_codes_remaining: 0,
    enrolled_count: 1,
    member_count: 3,
    teammates: [
        { user_id: 23, username: 'maya', two_factor_enabled: true },
        { user_id: 25, username: 'priya', two_factor_enabled: false },
        { user_id: 26, username: 'jordan', two_factor_enabled: false },
    ],
    social_oidc: {
        provider: 'google',
        provider_name: 'Google Workspace',
        domain: 'harbordispatch.com',
        tenant_id: '',
        discovery_url: 'https://accounts.google.com/.well-known/openid-configuration',
        providers: [
            { provider: 'google', display_name: 'Google Workspace' },
            { provider: 'microsoft', display_name: 'Microsoft Entra ID' },
        ],
    },
};

function make_compliance(enterprise_eligible) {
    return {
        enterprise_eligible: !!enterprise_eligible,
        siem: {
            configured: !!enterprise_eligible,
            eligible: !!enterprise_eligible,
            endpoint_url: enterprise_eligible ? 'https://siem.harbordispatch.com/ingest' : '',
            token_hint: enterprise_eligible ? 'tok_...9a4f' : '',
            format: 'json',
            enabled: !!enterprise_eligible,
            events_sent: enterprise_eligible ? 42 : 0,
            last_sent_at: enterprise_eligible ? 1765123200 : null,
            last_status_code: enterprise_eligible ? 200 : null,
            last_error: '',
        },
        ip_allowlist: {
            eligible: !!enterprise_eligible,
            cidrs: enterprise_eligible ? ['203.0.113.0/24'] : [],
            enforced: !!enterprise_eligible,
        },
        retention: {
            eligible: !!enterprise_eligible,
            retention_days: enterprise_eligible ? 365 : null,
            min_days: 30,
            max_days: 3650,
        },
    };
}

function make_dialog(options) {
    options = options || {};
    const user_id = options.user_id || 25;
    const context = admin_context(user_id, options.fields);
    const requests = [];
    const asset_model = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        make_request(url, data, callback, error_callback, req_opts) {
            requests.push({ url, data: plain(data), callback, error_callback, req_opts: req_opts || {} });
        },
    });
    const status = options.status || 'active';
    const plan = options.plan || 'team';
    const enterprise = options.enterprise_eligible !== undefined ? options.enterprise_eligible : (plan === 'team_enterprise' && status === 'active');
    const role = (MEMBERS.find(m => m.user_id === user_id) || {}).role || 'member';
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: options.team === undefined ? {
            id: 7, name: 'Harbor Dispatch', plan: plan, status: status, role: role,
            seat_limit: 10, seats_used: 3, members: MEMBERS, invites: options.invites || [],
        } : options.team,
        folders: {
            listing: options.folders_listing || {
                folders: [
                    { id: 1, parent_id: null, title: 'Harbor Dispatch', path: [], sites: [] },
                    { id: 3, parent_id: 1, title: 'Competitors', path: ['Competitors'], sites: [] },
                    { id: 4, parent_id: 1, title: 'Security', path: ['Security'], sites: [] },
                ],
                members: MEMBERS,
            },
            loading: false,
            stale: false,
        },
        team_channels: {
            listing: { channels: [{ channel_id: 8, name: '#acme-alerts', kind: 'slack' }] },
            loading: false,
        },
        security: { read: options.sso_read || null, loading: false, again: false, error: null, sent: 0, out: 0, overlapped: false },
        security_view: { record_open: {}, retry: {}, editing: false, replace_secret: false, way: null, subject: null, file: null, help: null, watch: null, pending_joining: null, pending_require: null },
        team_admin: {
            groups: options.groups !== undefined ? options.groups : plain(SAMPLE_GROUPS),
            groups_can_edit: status === 'active',
            idp_sync_eligible: enterprise,
            groups_loading: false,
            workspaces: options.workspaces !== undefined ? options.workspaces : plain(SAMPLE_WORKSPACES),
            workspaces_can_edit: status === 'active',
            workspaces_loading: false,
            usage: options.usage !== undefined ? options.usage : plain(SAMPLE_USAGE),
            usage_days: 30,
            usage_loading: false,
            auth: options.auth !== undefined ? options.auth : plain(Object.assign({}, SAMPLE_AUTH, { can_edit: status === 'active' })),
            auth_loading: false,
            compliance: options.compliance !== undefined ? options.compliance : make_compliance(enterprise),
            compliance_loading: false,
            sign_ins: options.sign_ins !== undefined ? options.sign_ins : (enterprise ? [
                { id: 501, user_id: 25, username: 'priya', method: 'google', ip_address: '203.0.113.14', user_agent: 'Mozilla/5.0 Chrome', success: true, blocked_reason: '', created_at: 1765123200 },
                { id: 502, user_id: 26, username: 'jordan', method: 'password', ip_address: '198.51.100.7', user_agent: 'Mozilla/5.0 Safari', success: false, blocked_reason: 'ip_allowlist', created_at: 1765120000 },
            ] : []),
            sign_ins_loading: false,
        },
        admin_view: {
            invite_preselect_open: false,
            invite_folder_ids: [],
            invite_group_ids: [],
            group_editor: null,
            group_notice: null,
            idp_sync_open: false,
            idp_sync_json: '',
            idp_sync_result: null,
            workspace_editor: null,
            workspace_notice: null,
            oidc_draft: null,
            oidc_notice: null,
            two_factor_setup: null,
            two_factor_recovery: null,
            two_factor_disable_open: false,
            two_factor_disable_code: '',
            two_factor_notice: null,
            audit_csv_days: 90,
            siem_draft: null,
            siem_notice: null,
            siem_test_result: null,
            sign_in_filter_user_id: '',
            ip_allowlist_text: null,
            ip_allowlist_notice: null,
            retention_value: null,
            retention_notice: null,
        },
        active_tab: options.tab || 'groups',
        channel_view: { sheet: null },
        busy: {},
        errors: {},
        drafts: {},
        activity: {},
        pending: {},
        confirming: null,
        invite_role: 'member',
        render() {},
        set_status() {},
        switch_tab() {},
        show_active_tab() {},
        resize_modal() {},
        forget_sso_token() {},
        want_team_folders() {},
        load_folders() {},
        load_channels() {},
        model: asset_model,
    });
    return { context, dialog, requests, lib: context.NEWSBLUR.team_admin_security };
}

// ======================================================
// = 1. Invite Preselections (Pure + Members Tab + API) =
// ======================================================

test('invite preselections normalize IDs, omit empty arrays, forward folder_ids[] & group_ids[], and clear on success', () => {
    const { dialog, requests, lib } = make_dialog({
        user_id: 25,
        fields: { '.NB-team-invite-emails': 'alex@harbordispatch.com, sam@harbordispatch.com' },
        invites: [{ id: 9, email: 'pending@harbordispatch.com', role: 'member', invited_by: 'maya', expire_date: '2026-12-30 00:00:00', folder_ids: [3, 4], group_ids: [11] }],
    });

    // Without selections, folder_ids[] and group_ids[] are omitted.
    assert.deepEqual(plain(lib.build_invite_payload('a@b.com', 'member', {})), {
        emails: 'a@b.com',
        role: 'member',
    });
    assert.equal(lib.invite_preselection_summary([], []), '');
    assert.equal(lib.invite_preselection_summary([4, 3, 3], [11]), '2 folders, 1 group');

    // Render expanded preselection widget inside Members invite group and verify pending invite summary.
    dialog.admin_view.invite_preselect_open = true;
    dialog.admin_view.invite_folder_ids = [4, 3];
    dialog.admin_view.invite_group_ids = [11];
    const invite_group = dialog.make_invite_group();
    assert.equal(invite_group.find('NB-team-admin-invite-folder-check').length, 3);
    assert.equal(invite_group.find('NB-team-admin-invite-group-check').length, 1);
    assert.match(invite_group.find('NB-team-admin-preselect-count')[0].text(), /2 folders, 1 group/);
    assert.match(invite_group.find('NB-team-admin-invite-preselect-meta')[0].text(), /2 folders, 1 group/);

    // Sending invites includes folder_ids[] and group_ids[] and clears preselections once accepted.
    dialog.send_invites();
    assert.equal(requests[0].url, '/team/invite');
    assert.deepEqual(requests[0].data, {
        team_id: 7,
        emails: 'alex@harbordispatch.com, sam@harbordispatch.com',
        role: 'member',
        'folder_ids[]': [3, 4],
        'group_ids[]': [11],
    });
    requests[0].callback({ code: 1, team: dialog.team });
    assert.deepEqual(plain(dialog.admin_view.invite_folder_ids), []);
    assert.deepEqual(plain(dialog.admin_view.invite_group_ids), []);

    // AssetModel.invite_team forwards optional folder_ids and group_ids too.
    dialog.model.invite_team(7, 'casey@harbordispatch.com', { folder_ids: [3], group_ids: [11] }, () => {});
    assert.equal(requests[1].url, '/team/invite');
    assert.deepEqual(requests[1].data, {
        team_id: 7,
        emails: 'casey@harbordispatch.com',
        role: 'member',
        'folder_ids[]': [3],
        'group_ids[]': [11],
    });
});

// ======================================================
// = 2. Team Groups, IdP Sync & Client Workspaces       =
// ======================================================

test('flat-team member manages Team Groups (with members_present/folders_present), Enterprise IdP sync, and Client Workspaces', () => {
    // Regular member on Premium Team (non-Enterprise): full CRUD on Groups & Workspaces, Enterprise badge on IdP sync.
    const regular = make_dialog({ user_id: 25, plan: 'team', enterprise_eligible: false });
    assert.ok(regular.dialog.visible_tabs().some(tab => tab.name === 'groups'));

    const tab = element('div', {}, regular.dialog.make_groups_workspaces_tab());
    assert.equal(tab.find('NB-team-admin-group-row').length, 1);
    assert.equal(tab.find('NB-team-admin-workspace-row').length, 1);
    assert.equal(tab.find('NB-team-admin-idp-panel')[0].find('NB-team-admin-enterprise-badge').length, 1);
    assert.equal(tab.find('NB-team-admin-idp-panel')[0].find('NB-team-open-upgrade').length, 1);

    // Validation guards for groups and workspaces.
    assert.equal(regular.lib.validate_group({ name: '   ' }).field, 'name');
    assert.equal(regular.lib.validate_group({ name: 'g'.repeat(81) }).field, 'name');
    assert.equal(regular.lib.validate_group({ name: 'Ops', description: 'd'.repeat(241) }).field, 'description');
    assert.equal(regular.lib.validate_workspace({ name: '' }).field, 'name');
    assert.equal(regular.lib.validate_workspace({ name: 'Client A', color: 'not-hex' }).field, 'color');
    assert.equal(regular.lib.normalize_workspace_color('#2563eb'), '#2563EB');
    assert.equal(regular.lib.normalize_workspace_color('bad'), '#3B6B46');

    // Saving a group with EMPTY member_ids/folder_ids still sends members_present=1 and folders_present=1
    // so clearing all members/folders takes effect on the server instead of being ignored.
    regular.dialog.open_group_editor(SAMPLE_GROUPS[0]);
    regular.dialog.admin_view.group_editor.name = 'Security & Risk';
    regular.dialog.admin_view.group_editor.member_ids = [];
    regular.dialog.admin_view.group_editor.folder_ids = [];
    regular.dialog.save_team_group();
    assert.equal(regular.requests[0].url, '/team/groups/save');
    assert.deepEqual(regular.requests[0].data, {
        team_id: 7,
        group_id: 11,
        name: 'Security & Risk',
        description: 'AppSec and incident response',
        members_present: 1,
        folders_present: 1,
    });
    regular.requests[0].callback({ code: 1, groups: [] });
    assert.equal(regular.dialog.admin_view.group_editor, null);

    // Delete group.
    regular.dialog.delete_team_group(11);
    assert.equal(regular.requests[1].url, '/team/groups/delete');
    assert.deepEqual(regular.requests[1].data, { team_id: 7, group_id: 11 });
    regular.requests[1].callback({ code: 1, groups: [] });

    // Create client workspace with folders, channels, members, groups, and color.
    regular.dialog.open_workspace_editor(null);
    Object.assign(regular.dialog.admin_view.workspace_editor, {
        name: 'Globex Watch',
        client_name: 'Globex',
        description: 'Weekly executive brief',
        color: '#7c3aed',
        folder_ids: [3, 4],
        channel_ids: [8],
        member_ids: [23, 25],
        group_ids: [11],
    });
    regular.dialog.save_team_workspace();
    assert.equal(regular.requests[2].url, '/team/workspaces/save');
    assert.deepEqual(regular.requests[2].data, {
        team_id: 7,
        name: 'Globex Watch',
        client_name: 'Globex',
        description: 'Weekly executive brief',
        color: '#7C3AED',
        'folder_ids[]': [3, 4],
        'channel_ids[]': [8],
        'member_ids[]': [23, 25],
        'group_ids[]': [11],
    });
    regular.requests[2].callback({ code: 1, workspaces: SAMPLE_WORKSPACES });
    assert.equal(regular.dialog.admin_view.workspace_editor, null);

    // Delete workspace.
    regular.dialog.delete_team_workspace(21);
    assert.equal(regular.requests[3].url, '/team/workspaces/delete');
    assert.deepEqual(regular.requests[3].data, { team_id: 7, workspace_id: 21 });

    // Enterprise team: IdP JSON sync validates malformed input and posts valid groups_json.
    const ent = make_dialog({ user_id: 25, plan: 'team_enterprise', enterprise_eligible: true });
    assert.equal(ent.lib.validate_idp_sync_json('{not json').valid, false);
    assert.equal(ent.lib.validate_idp_sync_json('{}').valid, false);
    assert.equal(ent.lib.validate_idp_sync_json('[{"name":"MissingExt"}]').valid, false);
    ent.dialog.admin_view.idp_sync_open = true;
    ent.dialog.admin_view.idp_sync_json = JSON.stringify([
        { external_id: 'okta_sec', name: 'SecOps', members: ['maya@harbordispatch.com', 'priya'] },
    ]);
    ent.dialog.sync_idp_groups();
    assert.equal(ent.requests[0].url, '/team/groups/idp_sync');
    assert.equal(ent.requests[0].data.team_id, 7);
    assert.equal(JSON.parse(ent.requests[0].data.groups_json)[0].external_id, 'okta_sec');
    ent.requests[0].callback({ code: 1, synced_count: 1, removed_count: 0, groups: SAMPLE_GROUPS });
    assert.equal(ent.dialog.admin_view.idp_sync_result.synced_count, 1);
});

// ======================================================
// = 3. Usage Dashboard (ALL active team plans)         =
// ======================================================

test('Usage Dashboard is available on Premium Team, switches 7/30/90 windows, and renders KPIs and tables', () => {
    const { dialog, requests } = make_dialog({ user_id: 25, plan: 'team', enterprise_eligible: false, tab: 'usage' });
    assert.ok(dialog.visible_tabs().some(tab => tab.name === 'usage'));

    const tab = element('div', {}, dialog.make_usage_dashboard_tab());
    assert.equal(tab.find('NB-team-admin-kpi-card').length, 4);
    assert.match(tab.find('NB-team-admin-kpi-card')[0].text(), /2 \/ 3 \(66\.7%\)/);
    assert.equal(tab.find('NB-team-admin-teammate-usage-row').length, 3);
    assert.equal(tab.find('NB-team-admin-most-read-row').length, 2);
    assert.equal(tab.find('NB-team-admin-unread-site-row').length, 1);
    assert.match(tab.find('NB-team-admin-unread-site-row')[0].text(), /PR Newswire Dump/);

    dialog.load_team_usage_dashboard_tab(90);
    assert.equal(requests[0].url, '/team/usage_dashboard');
    assert.deepEqual(requests[0].data, { team_id: 7, days: 90 });
    requests[0].callback({ code: 1, dashboard: Object.assign({}, SAMPLE_USAGE, { days: 90 }) });
    assert.equal(dialog.team_admin.usage_days, 90);
});

// ======================================================
// = 4. Premium Team Social OIDC & Built-in TOTP 2FA    =
// ======================================================

test('Google/Microsoft OIDC validation, built-in TOTP 2FA enroll/confirm/disable lifecycle, team 2FA policy, and secret hygiene', () => {
    const { dialog, requests, lib } = make_dialog({ user_id: 25, plan: 'team', enterprise_eligible: false, tab: 'security' });

    // OIDC validation & live discovery URL preview.
    assert.equal(lib.validate_social_oidc({ provider: 'okta' }).field, 'provider');
    assert.equal(lib.validate_social_oidc({ provider: 'google', domain: 'bad domain' }).field, 'domain');
    assert.equal(lib.validate_social_oidc({ provider: 'microsoft', tenant_id: 'bad tenant!' }).field, 'tenant_id');
    assert.equal(
        lib.social_oidc_discovery_url('microsoft', 'contoso.onmicrosoft.com'),
        'https://login.microsoftonline.com/contoso.onmicrosoft.com/v2.0/.well-known/openid-configuration'
    );
    assert.equal(
        lib.social_oidc_discovery_url('microsoft', ''),
        'https://login.microsoftonline.com/common/v2.0/.well-known/openid-configuration'
    );
    // Turning off OIDC clears domain and tenant_id in normalized payload.
    assert.deepEqual(plain(lib.validate_social_oidc({ provider: '', domain: 'acme.com', tenant_id: 't1' }).normalized), {
        provider: '', domain: '', tenant_id: '',
    });

    // Save Microsoft Entra OIDC on Premium Team.
    dialog.admin_view.oidc_draft = { provider: 'microsoft', domain: 'harbordispatch.com', tenant_id: 'tenant-123' };
    dialog.save_social_oidc();
    assert.equal(requests[0].url, '/team/security/social_oidc');
    assert.deepEqual(requests[0].data, {
        team_id: 7, provider: 'microsoft', domain: 'harbordispatch.com', tenant_id: 'tenant-123',
    });
    requests[0].callback({ code: 1, auth: SAMPLE_AUTH });

    // Built-in TOTP 2FA: start -> show secret + otpauth_uri -> reject bad code -> confirm -> show 8 recovery codes -> disable.
    assert.equal(lib.format_totp_secret('JBSWY3DPEHPK3PXP'), 'JBSW Y3DP EHPK 3PXP');
    assert.equal(lib.validate_totp_code('12345', false).valid, false);
    assert.equal(lib.validate_totp_code('123 456', false).normalized, '123456');
    assert.equal(lib.validate_totp_code('A1B2-C3D4', false).valid, false);
    assert.equal(lib.validate_totp_code('a1b2-c3d4', true).kind, 'recovery');

    dialog.start_two_factor_setup();
    assert.equal(requests[1].url, '/team/security/two_factor/start');
    requests[1].callback({
        code: 1,
        two_factor: {
            enabled: false,
            secret: 'JBSWY3DPEHPK3PXP',
            otpauth_uri: 'otpauth://totp/NewsBlur%3Apriya?secret=JBSWY3DPEHPK3PXP&issuer=NewsBlur',
        },
    });
    const wizard_group = dialog.make_security_two_factor_group();
    assert.equal(wizard_group.find('NB-team-admin-2fa-secret')[0].text(), 'JBSW Y3DP EHPK 3PXP');
    assert.match(wizard_group.find('NB-team-admin-2fa-uri')[0].text(), /^otpauth:\/\/totp\//);

    // Invalid 6-digit code blocks request and shows inline error.
    dialog.admin_view.two_factor_setup.code = '12';
    dialog.confirm_two_factor_setup();
    assert.equal(requests.length, 2);
    assert.ok(dialog.errors.two_factor_confirm);

    // Valid 6-digit code confirms enrollment and displays 8 recovery codes.
    dialog.admin_view.two_factor_setup.code = '482 901';
    dialog.confirm_two_factor_setup();
    assert.equal(requests[2].url, '/team/security/two_factor/confirm');
    assert.deepEqual(requests[2].data, { code: '482901' });
    requests[2].callback({
        code: 1,
        two_factor: {
            enabled: true,
            recovery_codes: ['AAAA-1111', 'BBBB-2222', 'CCCC-3333', 'DDDD-4444', 'EEEE-5555', 'FFFF-6666', '1111-AAAA', '2222-BBBB'],
            recovery_codes_remaining: 8,
        },
    });
    // Confirm also triggers auth reload (`requests[3]`).
    assert.equal(requests[3].url, '/team/security/auth');
    const rec_group = dialog.make_security_two_factor_group();
    assert.equal(rec_group.find('NB-team-admin-recovery-code').length, 8);

    // Team-wide require 2FA toggle.
    dialog.toggle_require_two_factor(true);
    assert.equal(requests[4].url, '/team/security/two_factor/require');
    assert.deepEqual(requests[4].data, { team_id: 7, required: '1' });
    requests[4].callback({ code: 1, auth: Object.assign({}, SAMPLE_AUTH, { require_two_factor: true, viewer_two_factor_enabled: true }) });
    assert.equal(dialog.team_admin.auth.require_two_factor, true);

    // Disable 2FA accepts a recovery code.
    dialog.admin_view.two_factor_disable_code = 'AAAA-1111';
    dialog.disable_two_factor_auth();
    assert.equal(requests[5].url, '/team/security/two_factor/disable');
    assert.deepEqual(requests[5].data, { code: 'AAAA1111' });
    requests[5].callback({ code: 1, enabled: false });
    assert.equal(dialog.team_admin.auth.viewer_two_factor_enabled, false);

    // Secret hygiene: switching away from security tab clears one-time secrets, recovery codes, and SIEM token draft.
    dialog.admin_view.two_factor_setup = { secret: 'TEMPSECRET', otpauth_uri: 'otpauth://...', code: '111111' };
    dialog.admin_view.two_factor_recovery = { recovery_codes: ['AAAA-1111'] };
    dialog.admin_view.two_factor_disable_code = '999999';
    dialog.admin_view.siem_draft = { endpoint_url: 'https://siem.example.com', auth_token: 'secret-bearer', format: 'json', enabled: true };
    dialog.switch_to_tab('members');
    assert.equal(dialog.admin_view.two_factor_setup, null);
    assert.equal(dialog.admin_view.two_factor_recovery, null);
    assert.equal(dialog.admin_view.two_factor_disable_code, '');
    assert.equal(dialog.admin_view.siem_draft.auth_token, '');
});

// ======================================================
// = 5. Enterprise Compliance Suite & Tier Gating       =
// ======================================================

test('Enterprise Compliance gates cleanly on Premium Team and enables Audit CSV, SIEM, Sign-ins, IP Allowlist, Retention & ZIP Export on Enterprise', () => {
    // Non-Enterprise team sees Enterprise badge, upgrade upsell, and disabled controls (no active download anchors).
    const regular = make_dialog({ user_id: 25, plan: 'team', enterprise_eligible: false, tab: 'security' });
    const reg_tab = element('div', {}, regular.dialog.make_security_tab());
    const reg_comp = reg_tab.find('NB-team-admin-compliance-group')[0];
    assert.ok(reg_comp.find('NB-team-admin-enterprise-badge').length >= 1);
    assert.equal(reg_comp.find('NB-team-admin-compliance-upsell').length, 1);
    assert.equal(reg_comp.find('NB-team-admin-audit-csv-btn')[0].tag, 'button');
    assert.equal(reg_comp.find('NB-team-admin-audit-csv-btn')[0].attrs.disabled, true);
    assert.equal(reg_comp.find('NB-team-admin-full-export-btn')[0].tag, 'button');
    assert.equal(reg_comp.find('NB-team-admin-full-export-btn')[0].attrs.disabled, true);

    // Enterprise team sees live download links and active compliance controls.
    const { dialog, requests, lib } = make_dialog({ user_id: 25, plan: 'team_enterprise', enterprise_eligible: true, tab: 'security' });
    dialog.admin_view.audit_csv_days = 365;
    const comp_group = dialog.make_security_compliance_group();
    assert.equal(comp_group.find('NB-team-admin-compliance-upsell').length, 0);
    const csv_link = comp_group.find('NB-team-admin-audit-csv-btn')[0];
    assert.equal(csv_link.tag, 'a');
    assert.equal(csv_link.attrs.href, '/team/compliance/audit_csv?team_id=7&days=365');
    const zip_link = comp_group.find('NB-team-admin-full-export-btn')[0];
    assert.equal(zip_link.tag, 'a');
    assert.equal(zip_link.attrs.href, '/team/compliance/full_export?team_id=7');

    // SIEM validation rejects non-HTTPS and localhost; saving without auth_token omits auth_token to preserve saved secret.
    assert.equal(lib.validate_siem_stream({ endpoint_url: 'http://siem.example.com/in', format: 'json' }).valid, false);
    assert.equal(lib.validate_siem_stream({ endpoint_url: 'https://localhost/in', format: 'json' }).valid, false);
    assert.equal(lib.validate_siem_stream({ endpoint_url: 'https://siem.example.com/in', format: 'xml' }).valid, false);

    dialog.admin_view.siem_draft = { endpoint_url: 'https://siem.harbordispatch.com/v2', auth_token: '', format: 'cef', enabled: true };
    dialog.save_siem_stream();
    assert.equal(requests[0].url, '/team/compliance/siem/save');
    assert.deepEqual(requests[0].data, {
        team_id: 7, endpoint_url: 'https://siem.harbordispatch.com/v2', format: 'cef', enabled: '1',
    });
    assert.ok(!('auth_token' in requests[0].data));
    requests[0].callback({ code: 1, siem: make_compliance(true).siem });

    // SIEM test & delete.
    dialog.test_siem_stream();
    assert.equal(requests[1].url, '/team/compliance/siem/test');
    requests[1].callback({ code: 1, ok: true, status_code: 202, error: '', stream: make_compliance(true).siem });
    assert.equal(dialog.admin_view.siem_test_result.ok, true);

    dialog.delete_siem_stream();
    assert.equal(requests[2].url, '/team/compliance/siem/delete');
    requests[2].callback({ code: 1, siem: make_compliance(false).siem });
    assert.equal(dialog.team_admin.compliance.siem.configured, false);

    // Sign-in history filter by teammate.
    assert.equal(comp_group.find('NB-team-admin-signin-row').length, 2);
    assert.match(comp_group.find('NB-team-admin-signin-row')[1].text(), /Blocked by IP allowlist/);
    dialog.load_team_sign_ins('25');
    assert.equal(requests[3].url, '/team/compliance/sign_ins');
    assert.deepEqual(requests[3].data, { team_id: 7, user_id: '25', limit: 100 });
    requests[3].callback({ code: 1, events: [dialog.team_admin.sign_ins[0]] });
    assert.equal(dialog.team_admin.sign_ins.length, 1);

    // IP allowlist validation (IPv4, IPv6, CIDR, malformed, overflow, and clearing).
    assert.equal(lib.parse_ip_allowlist('256.0.0.1').valid, false);
    assert.equal(lib.parse_ip_allowlist('203.0.113.0/33').valid, false);
    assert.equal(lib.parse_ip_allowlist('2001:db8::/129').valid, false);
    assert.equal(lib.parse_ip_allowlist('not-an-ip').valid, false);
    const valid_ips = lib.parse_ip_allowlist('203.0.113.0/24, 198.51.100.1\n2001:db8::/32\n203.0.113.0/24');
    assert.equal(valid_ips.valid, true);
    assert.deepEqual(plain(valid_ips.cidrs), ['203.0.113.0/24', '198.51.100.1', '2001:db8::/32']);

    dialog.admin_view.ip_allowlist_text = '203.0.113.0/24\n2001:db8::/32';
    dialog.save_ip_allowlist(false);
    assert.equal(requests[4].url, '/team/compliance/ip_allowlist');
    assert.deepEqual(requests[4].data, { team_id: 7, cidrs: '203.0.113.0/24\n2001:db8::/32' });
    requests[4].callback({ code: 1, ip_allowlist: { eligible: true, cidrs: ['203.0.113.0/24', '2001:db8::/32'], enforced: true } });

    dialog.save_ip_allowlist(true);
    assert.equal(requests[5].url, '/team/compliance/ip_allowlist');
    assert.deepEqual(requests[5].data, { team_id: 7, cidrs: '' });

    // Retention policy validation & save.
    assert.equal(lib.validate_retention_days('15').valid, false);
    assert.equal(lib.validate_retention_days('4000').valid, false);
    assert.equal(lib.validate_retention_days('forever').days, null);
    assert.equal(lib.validate_retention_days('180').days, 180);

    dialog.admin_view.retention_value = '180';
    dialog.save_retention_policy();
    assert.equal(requests[6].url, '/team/compliance/retention');
    assert.deepEqual(requests[6].data, { team_id: 7, retention_days: '180' });
    requests[6].callback({ code: 1, retention: { eligible: true, retention_days: 180, min_days: 30, max_days: 3650 } });
    assert.equal(dialog.team_admin.compliance.retention.retention_days, 180);
});

// ======================================================
// = 6. Lapsed Team Read-Only & Step 23 Activity Log    =
// ======================================================

test('lapsed team pauses group/workspace/auth edits and every Step 23 activity action formats cleanly', () => {
    const { context, dialog } = make_dialog({ user_id: 25, status: 'inactive', plan: 'team' });
    const gw_tab = element('div', {}, dialog.make_groups_workspaces_tab());
    assert.equal(gw_tab.find('NB-team-notice-warning').length, 1);
    assert.equal(gw_tab.find('NB-team-admin-group-add')[0].attrs.disabled, true);
    assert.equal(gw_tab.find('NB-team-admin-ws-add')[0].attrs.disabled, true);

    const oidc_group = dialog.make_security_social_oidc_group();
    assert.equal(oidc_group.find('NB-team-admin-oidc-save')[0].attrs.disabled, true);
    const tf_group = dialog.make_security_two_factor_group();
    assert.equal(tf_group.find('NB-team-admin-2fa-require')[0].attrs.disabled, true);

    // Every Step 23 TeamActivity action renders a complete sentence with zero undefined/placeholder leaks.
    const rules = context.NEWSBLUR.ReaderTeam;
    const cases = [
        ['group_created', { name: 'Security Desk' }],
        ['group_changed', { name: 'Security Desk' }],
        ['group_deleted', { name: 'Security Desk' }],
        ['idp_groups_synced', { synced_count: 3 }],
        ['workspace_created', { name: 'Acme Launch' }],
        ['workspace_changed', { name: 'Acme Launch' }],
        ['workspace_deleted', { name: 'Acme Launch' }],
        ['social_signin_changed', { provider: 'google', provider_name: 'Google Workspace' }],
        ['social_signin_changed', { provider: '' }],
        ['two_factor_policy_changed', { required: true }],
        ['two_factor_policy_changed', { required: false }],
        ['siem_stream_changed', { enabled: true }],
        ['siem_stream_changed', { enabled: false }],
        ['ip_allowlist_changed', { count: 2 }],
        ['ip_allowlist_changed', { count: 0 }],
        ['retention_policy_changed', { retention_days: 90 }],
        ['retention_policy_changed', { retention_days: null }],
        ['full_team_exported', {}],
    ];
    for (const [action, details] of cases) {
        const sentence = rules.activity_message({ action, actor: 'priya', details }, MEMBERS);
        const rendered = interpolate(sentence.message, sentence.values);
        assert.notEqual(rendered, 'priya changed the team', action + ' fell through to default');
        assert.doesNotMatch(rendered, /undefined|null|%\(/, action + ': ' + rendered);
    }
});
