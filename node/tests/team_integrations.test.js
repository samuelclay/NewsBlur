const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_integrations.test.js: pure rules (media/js/newsblur/common/team_integrations.js) and DOM/integration
// checks for Step 25 Integrations (Section 19) across assetmodel.js, reader_team.js, and team_story_view.js:
// Team API keys + MCP/CLI + one-time raw_key secret hygiene, all 8 outbound story connectors (Jira, Linear,
// Asana, Trello, Notion, Google Sheets, Salesforce, HubSpot), Zapier/IFTTT/n8n REST hooks & polling triggers,
// Microsoft Teams Workflows + App Manifest v1.17, On-Duty .ics/webcal calendar feed + rotation, TeamStoryView
// inline "Send to..." popover & created item links, flat-team visibility, lapsed read-only mode, and all 8
// Step 25 TeamActivity sentences.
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

const FOLDERS_LISTING = {
    folders: [
        { id: 10, title: 'Harbor Dispatch', path: ['Harbor Dispatch'] },
        { id: 11, title: 'Competitors', path: ['Harbor Dispatch', 'Competitors'] },
        { id: 12, title: 'Security', path: ['Harbor Dispatch', 'Security'] },
    ],
};

const SAMPLE_API_KEYS = [
    {
        id: 401,
        name: 'Claude MCP Desk',
        key_prefix: 'nb_team_abcd1234',
        scopes: ['read', 'triage'],
        folder_ids: [11],
        folders: [{ folder_id: 11, title: 'Competitors' }],
        enabled: true,
        request_count: 142,
        last_used_at: 1765929600,
        created_by: 'priya',
        created_at: 1765123200,
    },
];

const SAMPLE_MCP_CONFIG = {
    mcp_url: 'https://newsblur.com/mcp',
    api_base_url: 'https://newsblur.com/team/api/v1',
    trigger_stories_url: 'https://newsblur.com/team/integrations/triggers/stories',
    mcp_json: JSON.stringify({
        mcpServers: {
            'newsblur-team': {
                url: 'https://newsblur.com/mcp',
                headers: { Authorization: 'Bearer YOUR_TEAM_API_KEY' },
            },
        },
    }, null, 2),
    cli_example: 'curl -H "Authorization: Bearer YOUR_TEAM_API_KEY" "https://newsblur.com/team/api/v1/stories?limit=20"',
};

const SAMPLE_CONNECTORS = [
    {
        id: 501,
        provider: 'jira',
        provider_label: 'Jira',
        category: 'ticketing',
        name: 'Intel Jira',
        config: { site_url: 'https://harbor.atlassian.net', email: 'bot@harbor.com', project_key: 'INTEL', issue_type: 'Task' },
        credential_hint: 'ATATT…9f2a',
        has_credentials: true,
        enabled: true,
        push_count: 8,
        last_pushed_at: 1765929600,
        last_status: 'ok',
        last_error: '',
        created_at: 1765123200,
    },
    {
        id: 502,
        provider: 'linear',
        provider_label: 'Linear',
        category: 'ticketing',
        name: 'Eng Linear',
        config: { team_id: 'lin-team-1' },
        credential_hint: 'lin_…8899',
        has_credentials: true,
        enabled: false,
        push_count: 1,
        last_pushed_at: 1765126800,
        last_status: 'error',
        last_error: 'HTTP 401: Unauthorized',
        created_at: 1765123200,
    },
];

const SAMPLE_HOOKS = [
    {
        id: 601,
        platform: 'zapier',
        event: 'focus_story',
        name: 'Competitor Alerts Zap',
        folder_id: 11,
        folder_title: 'Competitors',
        target_hint: 'https://hooks.zapier.com/hooks/catch/123…xyz',
        enabled: true,
        trigger_count: 19,
        last_triggered_at: 1765929600,
        last_error: '',
        created_at: 1765123200,
    },
];

const SAMPLE_CALENDAR = {
    https_url: 'https://newsblur.com/team/calendar/tok_initial_123.ics',
    webcal_url: 'webcal://newsblur.com/team/calendar/tok_initial_123.ics',
    folder_feeds: [
        {
            folder_id: 11,
            title: 'Competitors',
            https_url: 'https://newsblur.com/team/calendar/tok_initial_123.ics?folder_id=11',
            webcal_url: 'webcal://newsblur.com/team/calendar/tok_initial_123.ics?folder_id=11',
        },
    ],
    schedule_count: 1,
};

const SAMPLE_MS_TEAMS = {
    channels: [
        {
            id: 701,
            name: 'Editorial Teams',
            address_hint: 'prod-01.westus.logic.azure.com …sig1',
            status: 'active',
            channel_label: 'Editorial / Breaking',
        },
    ],
    manifest_url: '/team/integrations/ms_teams/manifest?team_id=7',
};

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

function integrations_context(user_id) {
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
        document: {
            documentElement: { lang: 'en' },
            createTextNode: text => String(text),
        },
        window: {},
        setTimeout: () => 0,
        clearTimeout: () => {},
        Intl: Intl,
        JSON: JSON,
    });
    context.$ = Object.assign(() => chain, {
        make: element,
        trim: value => String(value == null ? '' : value).trim(),
        extend: Object.assign,
        toJSON: JSON.stringify,
        favicon_el: () => null,
    });
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_plans.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_integrations.js'), context);
    vm.runInContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

function make_dialog(options) {
    options = options || {};
    const user_id = options.user_id || 25;
    const context = integrations_context(user_id);
    const requests = [];
    const asset_model = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        make_request(url, data, callback, error_callback, req_opts) {
            requests.push({ url, data: plain(data), callback, error_callback, req_opts: req_opts || {} });
        },
    });
    const status = options.status || 'active';
    const plan = options.plan || 'team';
    const role = options.role || ((MEMBERS.find(m => m.user_id === user_id) || {}).role || 'member');
    const lib = context.NEWSBLUR.team_integrations;
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: options.team === undefined ? {
            id: 7,
            name: 'Harbor Dispatch',
            plan: plan,
            status: status,
            role: role,
            seat_limit: 5,
            max_seat_limit: 1000,
            seats_used: 3,
            members: MEMBERS,
        } : options.team,
        folders: { listing: plain(FOLDERS_LISTING), loading: false, stale: false },
        team_integrations: {
            loaded: options.loaded !== undefined ? options.loaded : true,
            loading: !!options.loading,
            error: options.error || null,
            can_edit: options.can_edit !== undefined ? options.can_edit : status === 'active',
            api_keys: options.api_keys !== undefined ? options.api_keys : plain(SAMPLE_API_KEYS),
            mcp_config: options.mcp_config !== undefined ? options.mcp_config : plain(SAMPLE_MCP_CONFIG),
            connectors: options.connectors !== undefined ? options.connectors : plain(SAMPLE_CONNECTORS),
            connector_providers: options.connector_providers !== undefined ? options.connector_providers : lib.default_connector_providers(),
            automation_hooks: options.automation_hooks !== undefined ? options.automation_hooks : plain(SAMPLE_HOOKS),
            hook_platforms: lib.default_hook_platforms(),
            hook_events: lib.default_hook_events(),
            calendar_feed: options.calendar_feed !== undefined ? options.calendar_feed : plain(SAMPLE_CALENDAR),
            ms_teams: options.ms_teams !== undefined ? options.ms_teams : plain(SAMPLE_MS_TEAMS),
        },
        integrations_view: {
            created_raw_key: null,
            created_key_name: null,
            key_form_open: false,
            key_draft: null,
            key_notice: null,
            connector_editor: null,
            connector_notice: null,
            connector_test_results: {},
            hook_form_open: false,
            hook_draft: null,
            hook_notice: null,
            ms_teams_form_open: false,
            ms_teams_draft: null,
            ms_teams_notice: null,
            calendar_notice: null,
        },
        active_tab: 'integrations',
        channel_view: { sheet: null },
        busy: {},
        errors: {},
        drafts: {},
        activity: {},
        confirming: null,
        render() {},
        set_status() {},
        switch_tab() {},
        show_active_tab() {},
        resize_modal() {},
        want_team_folders() {},
        forget_sso_token() {},
        forget_sso_secret() {},
        stop_notify_test() {},
        stop_sso_test() {},
        run_blur_saves() {},
        save_name() {},
        model: asset_model,
    });
    return { context, dialog, requests, lib };
}

// ======================================================
// = 1. Pure Rules, Validators & SSRF / Safe URL Checks =
// ======================================================

test('pure validators enforce API key scopes, all 8 connectors, SSRF blocks, MS Teams hosts, and safe URLs', () => {
    const { lib } = make_dialog();

    // API key validation & canonical scope expansion.
    assert.equal(lib.validate_api_key({ name: '   ' }, []).field, 'name');
    assert.deepEqual(plain(lib.expand_scopes('write')), ['read', 'triage', 'write']);
    assert.deepEqual(plain(lib.expand_scopes(['triage'])), ['read', 'triage']);
    assert.deepEqual(plain(lib.expand_scopes([])), ['read']);
    const fifty_keys = Array.from({ length: 50 }, (_, i) => ({ id: i + 1 }));
    assert.equal(lib.validate_api_key({ name: 'Overflow' }, fifty_keys).valid, false);
    const ok_key = lib.validate_api_key({ name: '  Agent  Bot ', scope: 'triage', folder_ids: ['12', 11, 12, 'bad'] }, []);
    assert.equal(ok_key.valid, true);
    assert.deepEqual(plain(lib.build_api_key_payload(ok_key.normalized)), {
        name: 'Agent Bot',
        scopes: ['read', 'triage'],
        folder_ids: [11, 12],
    });

    // All 8 default connector providers exist with expected fields.
    const providers = lib.default_connector_providers();
    assert.deepEqual(
        plain(providers.map(p => p.provider)),
        ['jira', 'linear', 'asana', 'trello', 'notion', 'google_sheets', 'salesforce', 'hubspot']
    );

    // Jira SSRF & required field checks.
    assert.equal(lib.validate_connector({
        provider: 'jira',
        name: 'Internal Jira',
        config: { site_url: 'https://localhost/jira', email: 'a@b.com', project_key: 'ENG' },
        credentials: { api_token: 'tok' },
    }).field, 'site_url');
    assert.equal(lib.validate_connector({
        provider: 'jira',
        name: 'Private IP Jira',
        config: { site_url: 'https://192.168.1.5', email: 'a@b.com', project_key: 'ENG' },
        credentials: { api_token: 'tok' },
    }).field, 'site_url');
    assert.equal(lib.validate_connector({
        provider: 'jira',
        name: 'Missing Token',
        config: { site_url: 'https://acme.atlassian.net', email: 'a@b.com', project_key: 'ENG' },
        credentials: {},
    }).field, 'api_token');
    // Editing existing connector allows blank credentials (write-only keep saved).
    const edit_jira = lib.validate_connector({
        connector_id: 501,
        provider: 'jira',
        name: 'Intel Jira',
        config: { site_url: 'https://harbor.atlassian.net/', email: 'bot@harbor.com', project_key: 'INTEL' },
        credentials: {},
    });
    assert.equal(edit_jira.valid, true);
    assert.equal(edit_jira.normalized.config.site_url, 'https://harbor.atlassian.net');

    // Trello requires both api_key and token on create.
    assert.equal(lib.validate_connector({
        provider: 'trello',
        name: 'Triage Board',
        config: { list_id: 'list123' },
        credentials: { api_key: 'k1' },
    }).field, 'token');

    // Google Sheets: requires webhook_url OR (access_token + spreadsheet_id), and SSRF-checks webhook_url.
    assert.equal(lib.validate_connector({
        provider: 'google_sheets',
        name: 'Sheet',
        config: {},
        credentials: {},
    }).field, 'webhook_url');
    assert.equal(lib.validate_connector({
        provider: 'google_sheets',
        name: 'Sheet OAuth',
        config: {},
        credentials: { access_token: 'ya29.abc' },
    }).field, 'spreadsheet_id');
    assert.equal(lib.validate_connector({
        provider: 'google_sheets',
        name: 'Sheet Internal Webhook',
        config: {},
        credentials: { webhook_url: 'https://10.0.0.1/exec' },
    }).field, 'webhook_url');
    assert.equal(lib.validate_connector({
        provider: 'google_sheets',
        name: 'Sheet OK',
        config: {},
        credentials: { webhook_url: 'https://script.google.com/macros/s/abc/exec' },
    }).valid, true);

    // Salesforce normalizes unknown object_type to Task and checks instance_url.
    const sf_ok = lib.validate_connector({
        provider: 'salesforce',
        name: 'CRM',
        config: { instance_url: 'https://acme.my.salesforce.com/', object_type: 'Bogus' },
        credentials: { access_token: 'sf_tok' },
    });
    assert.equal(sf_ok.valid, true);
    assert.equal(sf_ok.normalized.config.object_type, 'Task');

    // Zapier/IFTTT/n8n hooks reject HTTP and private/local URLs.
    assert.equal(lib.validate_automation_hook({ platform: 'zapier', event: 'new_story', target_url: 'http://hooks.zapier.com/1' }).field, 'target_url');
    assert.equal(lib.validate_automation_hook({ platform: 'n8n', event: 'new_story', target_url: 'https://127.0.0.1/hook' }).field, 'target_url');
    assert.equal(lib.validate_automation_hook({ platform: 'ifttt', event: 'story_flagged', target_url: 'https://maker.ifttt.com/trigger/x/with/key/y' }).valid, true);

    // Microsoft Teams webhook URL must be an official Power Automate / Teams suffix.
    assert.equal(lib.is_ms_teams_webhook_url('https://prod-01.westus.logic.azure.com/workflows/abc'), true);
    assert.equal(lib.is_ms_teams_webhook_url('https://default.01.environment.api.powerplatform.com/powerautomate/automations/direct/workflows/abc'), true);
    assert.equal(lib.is_ms_teams_webhook_url('https://acme.webhook.office.com/webhookb2/abc'), true);
    assert.equal(lib.is_ms_teams_webhook_url('https://evil.example.com/workflows/abc'), false);
    assert.equal(lib.validate_ms_teams_channel({ name: 'Desk', address: 'https://example.com/hook' }).field, 'address');

    // Safe URL & calendar URL hygiene.
    assert.equal(lib.safe_external_url('javascript:alert(1)'), '');
    assert.equal(lib.safe_external_url('//evil.example/x'), '');
    assert.equal(lib.safe_external_url('https://harbor.atlassian.net/browse/INTEL-42'), 'https://harbor.atlassian.net/browse/INTEL-42');
    assert.equal(lib.safe_calendar_url('webcal://newsblur.com/team/calendar/abc.ics'), 'webcal://newsblur.com/team/calendar/abc.ics');
    assert.equal(lib.safe_calendar_url('http://newsblur.com/team/calendar/abc.ics'), '');
    assert.equal(lib.safe_calendar_url('javascript:alert(1)'), '');
});

// ======================================================
// = 2. Integrations Tab Load, API Keys & Secret Hygiene
// ======================================================

test('Integrations tab loads overview, creates/revokes Team API keys, renders MCP/CLI, and wipes raw_key on tab switch or modal close', () => {
    const { dialog, requests } = make_dialog({ user_id: 25, role: 'member', loaded: false });

    dialog.switch_to_tab('integrations');
    assert.equal(requests[0].url, '/team/integrations');
    assert.deepEqual(requests[0].data, { team_id: 7 });
    assert.equal(requests[0].req_opts.request_type, 'GET');

    requests[0].callback({
        code: 1,
        can_edit: true,
        api_keys: SAMPLE_API_KEYS,
        mcp_config: SAMPLE_MCP_CONFIG,
        connectors: SAMPLE_CONNECTORS,
        connector_providers: dialog.team_integrations.connector_providers,
        automation_hooks: SAMPLE_HOOKS,
        hook_platforms: dialog.team_integrations.hook_platforms,
        hook_events: dialog.team_integrations.hook_events,
        calendar_feed: SAMPLE_CALENDAR,
        ms_teams: SAMPLE_MS_TEAMS,
    });
    assert.equal(dialog.team_integrations.loaded, true);

    // All 5 Integrations cards render cleanly.
    const tab = element('div', {}, dialog.make_integrations_tab());
    assert.equal(tab.find('NB-team-int-api-keys-group').length, 1);
    assert.equal(tab.find('NB-team-int-connectors-group').length, 1);
    assert.equal(tab.find('NB-team-int-hooks-group').length, 1);
    assert.equal(tab.find('NB-team-int-ms-teams-group').length, 1);
    assert.equal(tab.find('NB-team-int-calendar-group').length, 1);
    assert.match(tab.find('NB-team-int-mcp-json')[0].text(), /"newsblur-team"/);
    assert.match(tab.find('NB-team-int-cli-cmd')[0].text(), /curl -H "Authorization: Bearer YOUR_TEAM_API_KEY"/);

    // Create Team API key with write scope and folder restriction.
    dialog.open_integration_key_form();
    dialog.integrations_view.key_draft = { name: 'CI Automation', scope: 'write', folder_ids: [11, 12] };
    dialog.create_integration_api_key();
    assert.equal(requests[1].url, '/team/integrations/api_keys/create');
    assert.deepEqual(requests[1].data, {
        team_id: 7,
        name: 'CI Automation',
        'scopes[]': ['read', 'triage', 'write'],
        'folder_ids[]': [11, 12],
    });
    const created_key = {
        id: 402,
        name: 'CI Automation',
        key_prefix: 'nb_team_99887766',
        scopes: ['read', 'triage', 'write'],
        folder_ids: [11, 12],
        folders: [{ folder_id: 11, title: 'Competitors' }, { folder_id: 12, title: 'Security' }],
        enabled: true,
        request_count: 0,
        last_used_at: null,
        created_by: 'priya',
        created_at: 1765929600,
    };
    requests[1].callback({
        code: 1,
        api_key: created_key,
        raw_key: 'nb_team_99887766554433221100ffeeddccbbaa',
        api_keys: [created_key].concat(SAMPLE_API_KEYS),
    });

    // One-time raw key banner renders with copy text and never leaks into api_keys list.
    const card_with_raw = dialog.make_integrations_api_keys_group(true);
    assert.equal(card_with_raw.find('NB-team-int-raw-key-banner').length, 1);
    assert.equal(card_with_raw.find('NB-team-int-raw-key-value')[0].text(), 'nb_team_99887766554433221100ffeeddccbbaa');
    assert.equal(card_with_raw.find('NB-team-int-raw-key-copy')[0].attrs['data-copy-text'], 'nb_team_99887766554433221100ffeeddccbbaa');
    assert.doesNotMatch(JSON.stringify(dialog.team_integrations.api_keys), /nb_team_99887766554433221100ffeeddccbbaa/);

    // Secret hygiene: leaving the Integrations tab wipes raw_key & unsaved secrets.
    dialog.integrations_view.connector_editor = { provider: 'linear', credentials: { api_key: 'lin_api_secret' } };
    dialog.integrations_view.ms_teams_draft = { name: 'Desk', address: 'https://prod.westus.logic.azure.com/workflows/secret' };
    dialog.integrations_view.hook_draft = { target_url: 'https://hooks.zapier.com/hooks/catch/secret' };
    dialog.switch_to_tab('members');
    assert.equal(dialog.integrations_view.created_raw_key, null);
    assert.equal(dialog.integrations_view.created_key_name, null);
    assert.deepEqual(plain(dialog.integrations_view.connector_editor.credentials), {});
    assert.equal(dialog.integrations_view.ms_teams_draft.address, '');
    assert.equal(dialog.integrations_view.hook_draft.target_url, '');

    // Secret hygiene: handle_modal_closed also wipes raw_key.
    dialog.integrations_view.created_raw_key = 'nb_team_ephemeral';
    dialog.handle_modal_closed();
    assert.equal(dialog.integrations_view.created_raw_key, null);

    // Revoke key posts to /team/integrations/api_keys/revoke.
    dialog.closed = false;
    dialog.revoke_integration_api_key(402);
    assert.equal(requests[2].url, '/team/integrations/api_keys/revoke');
    assert.deepEqual(requests[2].data, { team_id: 7, key_id: 402 });
    requests[2].callback({ code: 1, api_keys: SAMPLE_API_KEYS });
    assert.equal(dialog.team_integrations.api_keys.length, 1);
});

// ======================================================
// = 3. Ticketing, Docs & CRM Connectors Card           =
// ======================================================

test('Connectors card renders dynamic provider fields, saves, tests with external link, and deletes connectors', () => {
    const { dialog, requests } = make_dialog({ user_id: 25, role: 'member' });

    // Open new connector editor -> Jira fields render by default.
    dialog.open_integration_connector_editor(null);
    let form = dialog.make_integration_connector_form(true);
    assert.equal(form.find('NB-team-int-conn-config-field').length, 4);
    assert.equal(form.find('NB-team-int-conn-secret-field').length, 1);

    // Switching provider to Trello updates to 1 config field + 2 secret fields.
    dialog.integrations_view.connector_editor.provider = 'trello';
    form = dialog.make_integration_connector_form(true);
    assert.equal(form.find('NB-team-int-conn-config-field').length, 1);
    assert.equal(form.find('NB-team-int-conn-secret-field').length, 2);

    // Switching provider to Salesforce renders select dropdown for object_type.
    dialog.integrations_view.connector_editor.provider = 'salesforce';
    form = dialog.make_integration_connector_form(true);
    const obj_field = form.find('NB-team-int-conn-config-field').find(n => n.attrs['data-field-key'] === 'object_type');
    assert.equal(obj_field.tag, 'select');

    // Save a new Notion connector.
    dialog.integrations_view.connector_editor = {
        connector_id: null,
        provider: 'notion',
        name: 'Research Wiki',
        enabled: true,
        config: { database_id: 'db-uuid-1', title_property: 'Name' },
        credentials: { api_token: 'secret_notion_123' },
    };
    dialog.save_integration_connector();
    assert.equal(requests[0].url, '/team/integrations/connectors/save');
    assert.equal(requests[0].data.provider, 'notion');
    assert.equal(requests[0].data.name, 'Research Wiki');
    assert.equal(requests[0].data.enabled, '1');
    assert.deepEqual(JSON.parse(requests[0].data.config_json), { database_id: 'db-uuid-1', title_property: 'Name' });
    assert.deepEqual(JSON.parse(requests[0].data.credentials_json), { api_token: 'secret_notion_123' });

    const new_conn = {
        id: 503, provider: 'notion', provider_label: 'Notion', category: 'knowledge', name: 'Research Wiki',
        config: { database_id: 'db-uuid-1', title_property: 'Name' }, credential_hint: 'secr…_123',
        has_credentials: true, enabled: true, push_count: 0, last_pushed_at: null, last_status: '', last_error: '',
    };
    requests[0].callback({ code: 1, connector: new_conn, connectors: SAMPLE_CONNECTORS.concat([new_conn]) });
    assert.equal(dialog.integrations_view.connector_editor, null);
    assert.equal(dialog.team_integrations.connectors.length, 3);

    // Test connection sends POST /team/integrations/connectors/test and renders external link safely.
    dialog.test_integration_connector(501);
    assert.equal(requests[1].url, '/team/integrations/connectors/test');
    assert.deepEqual(requests[1].data, { team_id: 7, connector_id: 501 });
    requests[1].callback({
        code: 1,
        ok: true,
        status_code: 201,
        external_id: 'INTEL-99',
        external_url: 'https://harbor.atlassian.net/browse/INTEL-99',
        error: '',
        connector: SAMPLE_CONNECTORS[0],
        connectors: dialog.team_integrations.connectors,
    });
    const card_after_test = dialog.make_integrations_connectors_group(true);
    assert.equal(card_after_test.find('NB-team-int-conn-test-result').length, 1);
    assert.equal(card_after_test.find('NB-team-int-test-link')[0].attrs.href, 'https://harbor.atlassian.net/browse/INTEL-99');
    assert.equal(card_after_test.find('NB-team-int-test-link')[0].attrs.target, '_blank');
    assert.equal(card_after_test.find('NB-team-int-test-link')[0].attrs.rel, 'noopener');

    // Delete connector posts to /team/integrations/connectors/delete.
    dialog.delete_integration_connector(503);
    assert.equal(requests[2].url, '/team/integrations/connectors/delete');
    assert.deepEqual(requests[2].data, { team_id: 7, connector_id: 503 });
    requests[2].callback({ code: 1, connectors: SAMPLE_CONNECTORS });
    assert.equal(dialog.team_integrations.connectors.length, 2);
});

// ======================================================
// = 4. Hooks, Microsoft Teams & On-Duty Calendar Feed  =
// ======================================================

test('Automation Hooks, Microsoft Teams App, and Calendar Feed cards wire all endpoints and manifest/feed links', () => {
    const { dialog, requests } = make_dialog({ user_id: 25, role: 'member' });

    // 3. Automation Hooks: polling trigger URL renders; subscribe & unsubscribe work.
    const hooks_card = dialog.make_integrations_hooks_group(true);
    assert.equal(hooks_card.find('NB-team-int-trigger-url')[0].text(), SAMPLE_MCP_CONFIG.trigger_stories_url);
    assert.equal(hooks_card.find('NB-team-int-hook-row').length, 1);

    dialog.open_integration_hook_form();
    dialog.integrations_view.hook_draft = {
        platform: 'n8n',
        event: 'story_claimed',
        folder_id: '12',
        name: 'SecOps n8n',
        target_url: 'https://n8n.harbor.io/webhook/secops',
    };
    dialog.subscribe_integration_hook();
    assert.equal(requests[0].url, '/team/integrations/hooks/subscribe');
    assert.deepEqual(requests[0].data, {
        team_id: 7,
        platform: 'n8n',
        event: 'story_claimed',
        folder_id: 12,
        name: 'SecOps n8n',
        target_url: 'https://n8n.harbor.io/webhook/secops',
    });
    const new_hook = {
        id: 602, platform: 'n8n', event: 'story_claimed', name: 'SecOps n8n',
        folder_id: 12, folder_title: 'Security', target_hint: 'https://n8n.harbor.io/webhook/secops',
        enabled: true, trigger_count: 0, last_triggered_at: null, last_error: '',
    };
    requests[0].callback({ code: 1, hook: new_hook, hooks: [new_hook].concat(SAMPLE_HOOKS) });
    assert.equal(dialog.team_integrations.automation_hooks.length, 2);

    dialog.unsubscribe_integration_hook(602);
    assert.equal(requests[1].url, '/team/integrations/hooks/unsubscribe');
    assert.deepEqual(requests[1].data, { team_id: 7, hook_id: 602 });
    requests[1].callback({ code: 1, hooks: SAMPLE_HOOKS });
    assert.equal(dialog.team_integrations.automation_hooks.length, 1);

    // 4. Microsoft Teams App: manifest link renders, non-Teams URL rejected, valid Workflows URL connects via /team/channels/provider.
    const ms_card = dialog.make_integrations_ms_teams_group(true);
    assert.equal(ms_card.find('NB-team-int-msteams-manifest')[0].attrs.href, '/team/integrations/ms_teams/manifest?team_id=7');
    assert.equal(ms_card.find('NB-team-int-msteams-manifest')[0].attrs.target, '_blank');
    assert.equal(ms_card.find('NB-team-int-msteams-manifest')[0].attrs.rel, 'noopener');
    assert.equal(ms_card.find('NB-team-int-msteams-row').length, 1);

    dialog.open_integration_ms_teams_form();
    dialog.integrations_view.ms_teams_draft = { name: 'Bad', address: 'https://hooks.slack.com/services/T/B/X', channel_label: '' };
    dialog.connect_integration_ms_teams();
    assert.equal(requests.length, 2);
    assert.ok(dialog.errors.ms_teams_connect);

    dialog.integrations_view.ms_teams_draft = {
        name: 'Security Desk Teams',
        address: 'https://prod-09.westus.logic.azure.com/workflows/abc123/triggers/manual/paths/invoke',
        channel_label: 'SecOps / Alerts',
    };
    dialog.connect_integration_ms_teams();
    assert.equal(requests[2].url, '/team/channels/provider');
    assert.deepEqual(requests[2].data, {
        team_id: 7,
        kind: 'ms_teams',
        name: 'Security Desk Teams',
        address: 'https://prod-09.westus.logic.azure.com/workflows/abc123/triggers/manual/paths/invoke',
        channel_label: 'SecOps / Alerts',
    });
    requests[2].callback({
        code: 1,
        channel_id: 702,
        channels: [
            { channel_id: 701, kind: 'ms_teams', name: 'Editorial Teams', address_hint: 'prod-01.westus.logic.azure.com …sig1', status: 'active' },
            { channel_id: 702, kind: 'ms_teams', name: 'Security Desk Teams', address_hint: 'prod-09.westus.logic.azure.com …voke', status: 'active' },
        ],
    });
    assert.equal(dialog.team_integrations.ms_teams.channels.length, 2);
    assert.equal(dialog.team_integrations.ms_teams.channels[1].channel_label, 'SecOps / Alerts');

    // 5. On-Duty Calendar Feed: webcal & https & per-folder links render; rotate posts to /team/integrations/calendar/rotate.
    let cal_card = dialog.make_integrations_calendar_group(true);
    assert.equal(cal_card.find('NB-team-int-cal-webcal')[0].text(), SAMPLE_CALENDAR.webcal_url);
    assert.equal(cal_card.find('NB-team-int-cal-https')[0].text(), SAMPLE_CALENDAR.https_url);
    assert.equal(cal_card.find('NB-team-int-cal-folder-row').length, 1);

    dialog.rotate_integration_calendar();
    assert.equal(requests[3].url, '/team/integrations/calendar/rotate');
    assert.deepEqual(requests[3].data, { team_id: 7 });
    requests[3].callback({
        code: 1,
        calendar_feed: {
            https_url: 'https://newsblur.com/team/calendar/tok_rotated_999.ics',
            webcal_url: 'webcal://newsblur.com/team/calendar/tok_rotated_999.ics',
            folder_feeds: [],
            schedule_count: 1,
        },
    });
    cal_card = dialog.make_integrations_calendar_group(true);
    assert.equal(cal_card.find('NB-team-int-cal-webcal')[0].text(), 'webcal://newsblur.com/team/calendar/tok_rotated_999.ics');
    assert.match(dialog.integrations_view.calendar_notice, /Rotated/);
});

// ======================================================
// = 5. TeamStoryView Inline "Send to..." Push Popover  =
// ======================================================

test('TeamStoryView renders inline Send to... popover, filters enabled connectors, pushes story with note, and shows safe item links', () => {
    const context = integrations_context(25);
    const requests = [];
    let opened_modal_opts = null;
    const asset_model = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        team_former_readers: {},
        team_presence: {},
        team_root: () => ({ team_id: 7, team_name: 'Harbor Dispatch', role: 'member', members: MEMBERS }),
        is_team_site: () => true,
        team_site_viewers: () => MEMBERS,
        team_folder_for_site: () => ({ id: 11, path: ['Competitors'], read_mode: 'shared' }),
        make_request(url, data, callback, error_callback, req_opts) {
            requests.push({ url, data: plain(data), callback, error_callback, req_opts: req_opts || {} });
        },
    });
    context.NEWSBLUR.assets = asset_model;
    context.NEWSBLUR.reader = { open_team_modal: opts => { opened_modal_opts = opts; } };
    context.NEWSBLUR.Views.Folder = { make_face: () => element('span', { className: 'NB-team-face' }) };
    vm.runInContext(read('media/js/newsblur/common/team_feed_list.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_story_state.js'), context);
    vm.runInContext(read('media/js/newsblur/views/team_story_view.js'), context);

    const story_attrs = { story_hash: '301:abc', story_feed_id: 301, team_story: {} };
    const story_model = { get: key => story_attrs[key], set: (k, v) => { story_attrs[k] = v; } };
    const view = Object.assign(Object.create(context.NEWSBLUR.Views.TeamStoryView.prototype), {
        cid: 'v_push',
        model: story_model,
        $el: element('div'),
        open_pop: 'push',
        push_loading: false,
        push_sending: false,
        push_connectors: null,
        push_connectors_loaded: false,
        push_selected_id: null,
        push_note: '',
        push_history: [],
        push_notice: null,
        pop_error: null,
        render() {},
    });

    // Opening push popover loads connectors and existing pushes for this story.
    view.load_story_push_context();
    assert.equal(requests.length, 2);
    assert.equal(requests[0].url, '/team/integrations');
    assert.equal(requests[1].url, '/team/integrations/connectors/pushes');
    assert.deepEqual(requests[1].data, { team_id: 7, story_hash: '301:abc' });

    // Only enabled connectors are offered (501 Jira enabled; 502 Linear disabled).
    requests[0].callback({ code: 1, connectors: SAMPLE_CONNECTORS });
    requests[1].callback({ code: 1, pushes: [] });
    assert.equal(view.push_connectors.length, 1);
    assert.equal(view.push_selected_id, 501);

    const bar = view.render_bar();
    assert.equal(bar.find('NB-team-bar-push').length, 1);
    assert.equal(bar.find('NB-team-pop-push').length, 1);
    assert.equal(bar.find('NB-team-push-connector-item').length, 1);

    // Push story with optional note.
    view.push_note = 'Escalate for Q1 brief';
    view.press_push_send({ preventDefault() {} });
    assert.equal(requests[2].url, '/team/integrations/connectors/push');
    assert.deepEqual(requests[2].data, {
        team_id: 7,
        connector_id: 501,
        story_hash: '301:abc',
        note: 'Escalate for Q1 brief',
    });

    const created_push = {
        id: 801,
        connector_id: 501,
        connector_name: 'Intel Jira',
        provider: 'jira',
        story_hash: '301:abc',
        external_id: 'INTEL-42',
        external_url: 'https://harbor.atlassian.net/browse/INTEL-42',
        status: 'ok',
        error: '',
    };
    const unsafe_push = {
        id: 802,
        connector_id: 501,
        connector_name: 'Bad Link',
        provider: 'jira',
        story_hash: '301:abc',
        external_id: 'BAD-1',
        external_url: 'javascript:alert(1)',
        status: 'ok',
        error: '',
    };
    requests[2].callback({ code: 1, push: created_push, pushes: [created_push, unsafe_push] });
    assert.equal(view.push_note, '');
    assert.match(view.push_notice, /INTEL-42/);

    // Popover history + bar line render safe link and strip javascript: URL.
    const pop_after = view.render_push_pop();
    const ext_links = pop_after.find('NB-team-push-external-link');
    assert.equal(ext_links.length, 1);
    assert.equal(ext_links[0].attrs.href, 'https://harbor.atlassian.net/browse/INTEL-42');
    assert.equal(ext_links[0].attrs.target, '_blank');
    assert.equal(ext_links[0].attrs.rel, 'noopener');

    const lines = element('div', {}, view.render_bar_lines());
    assert.equal(lines.find('NB-team-line-pushes').length, 1);
    assert.equal(lines.find('NB-team-push-item-link').length, 1);
    assert.equal(lines.find('NB-team-push-item-pill').length, 1);

    // Empty connectors state offers "Open Integrations" button that opens the Integrations tab.
    view.push_connectors = [];
    view.push_selected_id = null;
    const empty_pop = view.render_push_pop();
    assert.equal(empty_pop.find('NB-team-push-open-int').length, 1);
    view.press_open_integrations({ preventDefault() {} });
    assert.deepEqual(plain(opened_modal_opts), { tab: 'integrations' });
});

test('TeamStoryView push popover escapes untrusted external_id and pop_error via .text() so no HTML/img element is rendered', () => {
    // Mirror media/js/vendor/jquery.newsblur.js $.make: string 3rd arg calls .html(), which parses HTML
    // tags (such as <img onerror=...>) into child elements, whereas .text() keeps literal text with no tags.
    function html_aware_element(tag, attributes, children) {
        const node = element(tag);
        node.used_html = false;
        const parse_html_tags = str => {
            node.used_html = true;
            node.own += str;
            for (const match of str.matchAll(/<([a-z][a-z0-9-]*)\b[^>]*>/gi)) {
                node.kids.push(element(match[1].toLowerCase()));
            }
        };
        node.html = value => {
            if (value === undefined) return node.text();
            node.kids = [];
            node.own = '';
            parse_html_tags(String(value));
            return node;
        };
        node.text = value => {
            if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
            node.kids = [];
            node.own = String(value);
            return node;
        };
        const take = value => {
            if (typeof value == 'string') parse_html_tags(value);
            else if (Array.isArray(value)) value.flat(Infinity).forEach(item => { if (item || item === 0) node.kids.push(item); });
            else if (value && value.tag) node.kids.push(value);
            else if (value) Object.assign(node.attrs, value);
        };
        take(attributes);
        if (children !== undefined) take(children);
        return node;
    }

    const context = integrations_context(25);
    context.$.make = html_aware_element;
    context.NEWSBLUR.assets = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        team_former_readers: {},
        team_presence: {},
        team_root: () => ({ team_id: 7, team_name: 'Harbor Dispatch', role: 'member', members: MEMBERS }),
        is_team_site: () => true,
        team_site_viewers: () => MEMBERS,
        team_folder_for_site: () => ({ id: 11, path: ['Competitors'], read_mode: 'shared' }),
    });
    context.NEWSBLUR.Views.Folder = { make_face: () => html_aware_element('span', { className: 'NB-team-face' }) };
    vm.runInContext(read('media/js/newsblur/common/team_feed_list.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_story_state.js'), context);
    vm.runInContext(read('media/js/newsblur/views/team_story_view.js'), context);

    const payload = '<img src=x onerror=alert(1)>';
    const story_attrs = { story_hash: '301:xss', story_feed_id: 301, team_story: {} };
    const view = Object.assign(Object.create(context.NEWSBLUR.Views.TeamStoryView.prototype), {
        cid: 'v_push_xss',
        model: { get: key => story_attrs[key], set: (k, v) => { story_attrs[k] = v; } },
        $el: html_aware_element('div'),
        open_pop: 'push',
        push_loading: false,
        push_sending: false,
        push_connectors: [SAMPLE_CONNECTORS[0]],
        push_connectors_loaded: true,
        push_selected_id: 501,
        push_note: '',
        push_history: [
            {
                id: 901,
                connector_id: 501,
                connector_name: 'Intel Jira',
                provider: 'jira',
                story_hash: '301:xss',
                external_id: payload,
                external_url: 'https://harbor.atlassian.net/browse/XSS-1',
                status: 'ok',
                error: '',
            },
        ],
        push_notice: null,
        pop_error: payload,
        render() {},
    });

    const pop = view.render_push_pop();
    assert.equal(pop.find_tag('img').length, 0);

    const ext_links = pop.find('NB-team-push-external-link');
    assert.equal(ext_links.length, 1);
    assert.equal(ext_links[0].used_html, false);
    assert.equal(ext_links[0].text(), payload);
    assert.equal(ext_links[0].find_tag('img').length, 0);

    const err_nodes = pop.find('NB-team-pop-error');
    assert.equal(err_nodes.length, 1);
    assert.equal(err_nodes[0].used_html, false);
    assert.equal(err_nodes[0].text(), payload);
    assert.equal(err_nodes[0].find_tag('img').length, 0);
});

// ======================================================
// = 6. Flat-Team, Lapsed Mode & All 8 Activity Sentences
// ======================================================

test('flat-team Owner and Member on Team & Enterprise see Integrations, lapsed pauses edits, and all 8 Step 25 activity sentences format cleanly', () => {
    for (const [role, user_id] of [['owner', 23], ['member', 25]]) {
        for (const plan of ['team', 'team_enterprise']) {
            const { dialog } = make_dialog({ user_id, role, plan });
            assert.ok(dialog.visible_tabs().some(t => t.name === 'integrations'), `${role}/${plan} missing integrations tab`);
            const tab = element('div', {}, dialog.make_integrations_tab());
            assert.equal(tab.find('NB-team-int-key-toggle')[0].attrs.disabled, false);
            assert.equal(tab.find('NB-team-int-conn-add')[0].attrs.disabled, false);
            assert.equal(tab.find('NB-team-int-hook-toggle')[0].attrs.disabled, false);
            assert.equal(tab.find('NB-team-int-msteams-toggle')[0].attrs.disabled, false);
            assert.equal(tab.find('NB-team-int-cal-rotate')[0].attrs.disabled, false);
        }
    }

    // Load error shows Retry button cleanly.
    const errored = make_dialog({ user_id: 25, role: 'member', loaded: false, error: 'Network error' });
    const err_tab = element('div', {}, errored.dialog.make_integrations_tab());
    assert.equal(err_tab.find('NB-team-int-retry').length, 1);

    // Lapsed team pauses mutations while keeping manifest download & calendar URLs readable.
    const lapsed = make_dialog({ user_id: 25, role: 'member', status: 'inactive' });
    const lapsed_tab = element('div', {}, lapsed.dialog.make_integrations_tab());
    assert.equal(lapsed_tab.find('NB-team-notice-warning').length, 1);
    assert.equal(lapsed_tab.find('NB-team-int-key-toggle')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-int-conn-add')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-int-hook-toggle')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-int-msteams-toggle')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-int-cal-rotate')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-int-msteams-manifest').length, 1);
    assert.equal(lapsed_tab.find('NB-team-int-cal-webcal').length, 1);

    // All 8 Step 25 TeamActivity actions format into complete sentences with zero undefined/null/placeholder leaks.
    const rules = lapsed.context.NEWSBLUR.ReaderTeam;
    const cases = [
        ['api_key_created', { name: 'Claude MCP Desk' }, 'priya created Team API key Claude MCP Desk'],
        ['api_key_created', {}, 'priya created a Team API key'],
        ['api_key_revoked', { name: 'Claude MCP Desk' }, 'priya revoked Team API key Claude MCP Desk'],
        ['api_key_revoked', {}, 'priya revoked a Team API key'],
        ['connector_saved', { provider_label: 'Jira', name: 'Intel Jira' }, 'priya saved Jira integration Intel Jira'],
        ['connector_saved', {}, 'priya updated a team integration'],
        ['connector_deleted', { provider_label: 'Linear', name: 'Eng Linear' }, 'priya removed Linear integration Eng Linear'],
        ['connector_deleted', {}, 'priya removed a team integration'],
        ['story_pushed', { connector_name: 'Intel Jira' }, 'priya sent a story to Intel Jira'],
        ['story_pushed', {}, 'priya sent a story to an integration'],
        ['automation_hook_created', { platform: 'zapier' }, 'priya added a zapier automation hook'],
        ['automation_hook_created', {}, 'priya added a automation automation hook'],
        ['automation_hook_deleted', { platform: 'n8n' }, 'priya removed a n8n automation hook'],
        ['calendar_token_rotated', {}, 'priya rotated the on-duty schedule calendar link'],
    ];
    for (const [action, details, expected] of cases) {
        const sentence = rules.activity_message({ action, actor: 'priya', details }, MEMBERS);
        const rendered = interpolate(sentence.message, sentence.values);
        assert.equal(rendered, expected, action);
        assert.doesNotMatch(rendered, /undefined|null|%\(/, action + ': ' + rendered);
    }
});
