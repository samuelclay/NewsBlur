const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_digests.test.js: pure rules (media/js/newsblur/common/team_digests.js) and DOM/integration checks for
// Step 20 Digests and reports across assetmodel.js and reader_team.js: branding & Enterprise White Label,
// scheduled email digests + sandboxed preview + open/click stats, daily AI team briefing, weekly report
// PDF/Excel/CSV exports, and independent per-folder publishing surfaces.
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
    const node = { tag: tag, attrs: {}, kids: [], own: '', html_content: null, length: 1 };
    node[0] = node;
    node.text = value => {
        if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
        node.own = String(value);
        return node;
    };
    node.html = value => {
        if (value === undefined) return node.html_content !== null ? node.html_content : node.text();
        node.html_content = String(value);
        node.own = String(value);
        return node;
    };
    node.attr = (name, value) => {
        if (typeof name == 'object') Object.assign(node.attrs, name);
        else if (value === undefined) return node.attrs[name];
        else node.attrs[name] = value;
        return node;
    };
    node.prop = (name, value) => { node.attrs[name] = value; return node; };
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

class FakeFormData {
    constructor() {
        this.entries = [];
    }
    append(key, value) {
        this.entries.push([key, value]);
    }
}

function digests_context(user_id) {
    const chain = new Proxy(function () {}, {
        get: (target, key) => (key === 'length' ? 0 : key === Symbol.toPrimitive ? () => 0 : chain),
        apply: () => chain,
    });
    const ajax_calls = [];
    const context = vm.createContext({
        NEWSBLUR: {
            Views: {},
            Modal: function () {},
            Globals: { is_authenticated: true, user_id: user_id || 25 },
            Preferences: {},
            reader: { make_feed_title_in_stories: () => {} },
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
        FormData: FakeFormData,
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
    context.$ = Object.assign(() => chain, {
        make: element,
        trim: value => String(value).trim(),
        extend: Object.assign,
        toJSON: JSON.stringify,
        favicon_el: () => null,
        ajax: opts => ajax_calls.push(opts),
    });
    context._ajax_calls = ajax_calls;
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_alerts.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_digests.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_channels.js'), context);
    vm.runInContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

function make_dialog(options) {
    options = options || {};
    const user_id = options.user_id || 25;
    const context = digests_context(user_id);
    const requests = [];
    const switched_tabs = [];
    const asset_model = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        make_request(url, data, callback, error_callback, req_opts) {
            requests.push({ url, data: plain(data), callback, error_callback, req_opts: req_opts || {} });
        },
    });
    const status = options.status || 'active';
    const role = (MEMBERS.find(m => m.user_id === user_id) || {}).role || 'member';
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: options.team === undefined ? { id: 7, name: 'Harbor Dispatch', status: status, role: role, members: MEMBERS } : options.team,
        folders: {
            listing: options.folders_listing || {
                folders: [
                    { id: 1, parent_id: null, title: 'Harbor Dispatch', sites: [] },
                    { id: 3, parent_id: 1, title: 'Courts', sites: [] },
                ],
                members: MEMBERS,
            },
            loading: false,
        },
        team_digests: {
            branding: options.branding !== undefined ? options.branding : {
                logo_url: '',
                accent_color: '#3B6B46',
                sender_name: '',
                white_label: false,
                white_label_active: false,
                white_label_eligible: !!options.white_label_eligible,
                can_edit: status === 'active',
            },
            digests: options.digests !== undefined ? options.digests : [],
            briefing_settings: options.briefing_settings !== undefined ? options.briefing_settings : {
                enabled: false,
                folder_ids: [],
                hour: 7,
                timezone: 'UTC',
                email_teammates: false,
                can_edit: status === 'active',
            },
            briefings: options.briefings !== undefined ? options.briefings : [],
            report: options.report !== undefined ? options.report : null,
            report_days: options.report_days || 7,
            publishes: options.publishes !== undefined ? options.publishes : [
                {
                    folder_id: 3,
                    folder_title: 'Courts',
                    public_page_enabled: false,
                    public_page_url: null,
                    public_page_title: '',
                    public_page_description: '',
                    feed_enabled: false,
                    rss_url: null,
                    json_url: null,
                    widget_enabled: false,
                    widget_url: null,
                    widget_theme: 'auto',
                    widget_max_stories: 10,
                    widget_show_summaries: true,
                    iframe_snippet: null,
                    script_snippet: null,
                },
            ],
            loading: false,
            error: null,
        },
        digest_view: {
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
            last_send_notice: null,
        },
        active_tab: 'digests',
        busy: {},
        errors: {},
        drafts: {},
        activity: {},
        pending: {},
        confirming: null,
        render() {},
        set_status() {},
        want_team_folders() {},
        switch_to_tab(name) {
            switched_tabs.push(name);
            this.active_tab = name;
        },
        model: asset_model,
    });
    return {
        context,
        dialog,
        requests,
        ajax_calls: context._ajax_calls,
        switched_tabs,
        lib: context.NEWSBLUR.team_digests,
    };
}

// ==================================================
// = 1. Branding validation & Enterprise WL gating  =
// ==================================================

test('branding validation rejects bad hex, non-HTTPS/SVG logos, oversized uploads, and non-Enterprise white label', () => {
    const { NEWSBLUR } = digests_context();
    const d = NEWSBLUR.team_digests;

    assert.equal(d.normalize_hex_color('#1a2b3c'), '#1A2B3C');
    assert.equal(d.normalize_hex_color(''), '');
    assert.equal(d.normalize_hex_color('red'), null);
    assert.equal(d.normalize_hex_color('#12345'), null);
    assert.equal(d.normalize_hex_color('#GGGGGG'), null);
    assert.equal(d.normalize_hex_color('3B6B46'), null);

    assert.equal(d.validate_logo_url('https://cdn.example.com/logo.png').valid, true);
    assert.equal(d.validate_logo_url('data:image/png;base64,iVBORw0KGgo=').valid, true);
    assert.equal(d.validate_logo_url('http://insecure.example.com/logo.png').valid, false);
    assert.equal(d.validate_logo_url('javascript:alert(1)').valid, false);
    assert.equal(d.validate_logo_url('data:image/svg+xml;base64,PHN2Zz4=').valid, false);

    assert.equal(d.validate_logo_file({ type: 'image/png', size: 12000 }).valid, true);
    assert.equal(d.validate_logo_file({ type: 'image/svg+xml', size: 1200 }).valid, false);
    assert.equal(d.validate_logo_file({ type: 'image/png', size: 600 * 1024 }).valid, false);

    // Regular Team plan cannot enable White Label; Enterprise plan can.
    const team_check = d.validate_branding(
        { accent_color: '#1a2b3c', sender_name: 'Harbor', white_label: true },
        { white_label_eligible: false }
    );
    assert.equal(team_check.valid, false);
    assert.equal(team_check.field, 'white_label');

    const ent_check = d.validate_branding(
        { accent_color: '#1a2b3c', sender_name: 'Harbor Research', white_label: true },
        { white_label_eligible: true }
    );
    assert.equal(ent_check.valid, true);
    assert.deepEqual(plain(ent_check.normalized), {
        accent_color: '#1A2B3C',
        sender_name: 'Harbor Research',
        logo_url: '',
        clear_logo: false,
        white_label: true,
    });
});

// =================================================================
// = 2. Digest form validation, recipients, schedules, and stats   =
// =================================================================

test('parse_recipients, validate_digest, schedule_summary, and stats formatters cover all edge cases', () => {
    const { NEWSBLUR } = digests_context();
    const d = NEWSBLUR.team_digests;

    const parsed = d.parse_recipients('Alex Rivera <Alex@Client.Example.com>, bob@client.example.com\nALEX@client.example.com');
    assert.equal(parsed.valid, true);
    assert.equal(parsed.count, 2);
    assert.deepEqual(plain(parsed.recipients), [
        { email: 'alex@client.example.com', name: 'Alex Rivera' },
        { email: 'bob@client.example.com', name: '' },
    ]);

    const bad = d.parse_recipients('alex@client.example.com, not-an-email');
    assert.equal(bad.valid, false);
    assert.deepEqual(plain(bad.invalid), ['not-an-email']);

    assert.equal(d.validate_digest({ name: '   ' }).field, 'name');
    assert.equal(d.validate_digest({ name: 'Daily', max_stories: 0 }).field, 'max_stories');
    assert.equal(d.validate_digest({ name: 'Daily', max_stories: 51 }).field, 'max_stories');
    assert.equal(d.validate_digest({ name: 'Daily', timezone: 'Mars/Olympus' }).field, 'timezone');
    assert.equal(d.validate_digest({ name: 'Daily', recipients: 'bad-address' }).field, 'recipients');

    // Executive layout automatically enables include_ai_summary.
    const exec = d.validate_digest({
        name: 'Morning Executive',
        layout: 'executive',
        cadence: 'weekdays',
        send_hour: 8,
        timezone: 'America/New_York',
        max_stories: 12,
        include_ai_summary: false,
        recipients: 'vp@client.example.com',
    });
    assert.equal(exec.valid, true);
    assert.equal(exec.normalized.include_ai_summary, true);

    assert.equal(
        d.schedule_summary({ cadence: 'daily', send_hour: 8, timezone: 'America/New_York' }),
        'Daily at 8:00 AM (America/New_York)'
    );
    assert.equal(
        d.schedule_summary({ cadence: 'weekdays', send_hour: 0, timezone: 'UTC' }),
        'Weekdays at 12:00 AM (UTC)'
    );
    assert.equal(
        d.schedule_summary({ cadence: 'weekly', send_day: 4, send_hour: 17, timezone: 'Europe/London' }),
        'Weekly on Friday at 5:00 PM (Europe/London)'
    );

    const stats_summary = d.summarize_digest_stats({
        sends: [
            { id: 1, recipient_count: 4, opens: 3, unique_opens: 2, open_rate: 50.0, clicks: 2, unique_clicks: 1, click_rate: 25.0 },
            { id: 2, recipient_count: 4, opens: 5, unique_opens: 4, open_rate: 100.0, clicks: 4, unique_clicks: 2, click_rate: 50.0 },
        ],
        recipients: [
            { id: 1, email: 'a@example.com', unsubscribed: false },
            { id: 2, email: 'b@example.com', unsubscribed: true },
        ],
    });
    assert.equal(stats_summary.send_count, 2);
    assert.equal(stats_summary.avg_open_rate_text, '75%');
    assert.equal(stats_summary.avg_click_rate_text, '37.5%');
    assert.equal(stats_summary.active_recipients, 1);
    assert.equal(stats_summary.unsubscribed_recipients, 1);
});

// =========================================================================
// = 3. Briefing HTML safety, report export URLs, and publish snippets     =
// =========================================================================

test('sanitize_briefing_html, weekly_report_export_url, and format_publish_snippets enforce security and independence', () => {
    const { NEWSBLUR } = digests_context();
    const d = NEWSBLUR.team_digests;

    const dirty = '<p>Top story</p><script>alert(1)</script><a href="javascript:evil()" onclick="steal()">Bad</a><a href="https://example.org/a">Good</a>';
    const clean = d.sanitize_briefing_html(dirty);
    assert.doesNotMatch(clean, /<script/i);
    assert.doesNotMatch(clean, /onclick/i);
    assert.doesNotMatch(clean, /javascript:/i);
    assert.match(clean, /href="https:\/\/example\.org\/a"/);

    assert.equal(d.weekly_report_export_url(7, 'pdf', 7), '/team/reports/weekly/export?team_id=7&format=pdf&days=7');
    assert.equal(d.weekly_report_export_url(7, 'xlsx', 30), '/team/reports/weekly/export?team_id=7&format=xlsx&days=30');
    assert.equal(d.weekly_report_export_url(7, 'csv', 999), '/team/reports/weekly/export?team_id=7&format=csv&days=90');
    assert.equal(d.weekly_report_export_url(7, 'bogus', -5), '/team/reports/weekly/export?team_id=7&format=pdf&days=1');

    // Only public_page enabled -> feed & widget URLs/snippets MUST remain null even if URLs were populated.
    const partial = d.format_publish_snippets({
        public_page_enabled: true,
        public_page_url: 'https://newsblur.com/team/public/tok1/',
        feed_enabled: false,
        rss_url: 'https://newsblur.com/team/feed/tok2/rss',
        json_url: 'https://newsblur.com/team/feed/tok2/json',
        widget_enabled: false,
        widget_url: 'https://newsblur.com/team/widget/tok3/',
        iframe_snippet: '<iframe src="x"></iframe>',
    });
    assert.equal(partial.public_page_url, 'https://newsblur.com/team/public/tok1/');
    assert.equal(partial.rss_url, null);
    assert.equal(partial.json_url, null);
    assert.equal(partial.widget_url, null);
    assert.equal(partial.iframe_snippet, null);
    assert.equal(partial.script_snippet, null);

    // Widget enabled generates/preserves both iframe and script snippets; privacy notice names exclusion of comments/claims/member names.
    const widget_on = d.format_publish_snippets({
        widget_enabled: true,
        widget_url: 'https://newsblur.com/team/widget/tok3/',
    });
    assert.match(widget_on.iframe_snippet, /<iframe src="https:\/\/newsblur\.com\/team\/widget\/tok3\/"/);
    assert.match(widget_on.script_snippet, /<script async src="https:\/\/newsblur\.com\/team\/widget\/tok3\/embed\.js"><\/script>/);
    assert.match(d.privacy_notice(), /comments.*claims.*teammate names/i);
});

// =========================================================================
// = 4. Team dialog UI contracts: Flat-team, Enterprise WL, Digests, Stats =
// =========================================================================

test('flat-team member gets Digests & reports tab, uploads logo via FormData, and is gated from White Label on Team plan', () => {
    const { dialog, requests, ajax_calls } = make_dialog({
        user_id: 25, // regular member (priya)
        white_label_eligible: false,
    });

    assert.ok(dialog.visible_tabs().some(tab => tab.name === 'digests'));

    // White Label checkbox is disabled on regular Team plan and displays Enterprise note.
    const brand_group = dialog.make_branding_group(true);
    const wl_checkbox = brand_group.find('NB-team-brand-white-label')[0];
    assert.equal(wl_checkbox.attrs.disabled, true);
    assert.equal(brand_group.find('NB-team-brand-wl-note').length, 1);

    // Selecting an SVG file is rejected before upload.
    dialog.select_branding_logo_file({ name: 'bad.svg', type: 'image/svg+xml', size: 400 });
    assert.match(dialog.errors.branding, /SVG/i);

    // Selecting a valid PNG and saving sends multipart FormData to /team/branding.
    const png_file = { name: 'logo.png', type: 'image/png', size: 12000 };
    dialog.select_branding_logo_file(png_file);
    dialog.digest_view.branding_draft.accent_color = '#1a2b3c';
    dialog.digest_view.branding_draft.sender_name = 'Harbor Intelligence';
    dialog.save_branding();
    assert.equal(requests.length, 0);
    assert.equal(ajax_calls.length, 1);
    assert.equal(ajax_calls[0].url, '/team/branding');
    assert.equal(ajax_calls[0].processData, false);
    assert.equal(ajax_calls[0].contentType, false);
    const entries = Object.fromEntries(ajax_calls[0].data.entries);
    assert.equal(entries.team_id, 7);
    assert.equal(entries.accent_color, '#1A2B3C');
    assert.equal(entries.sender_name, 'Harbor Intelligence');
    assert.equal(entries.logo, png_file);
    assert.equal('white_label' in entries, false);

    // On Enterprise plan, regular member enables White Label cleanly.
    const ent = make_dialog({ user_id: 25, white_label_eligible: true });
    const ent_group = ent.dialog.make_branding_group(true);
    assert.equal(ent_group.find('NB-team-brand-white-label')[0].attrs.disabled, false);
    ent.dialog.digest_view.branding_draft = { accent_color: '#3B6B46', sender_name: 'Harbor Desk', white_label: true, logo_url: '', clear_logo: false };
    ent.dialog.save_branding();
    assert.equal(ent.requests[0].url, '/team/branding');
    assert.equal(ent.requests[0].data.white_label, 1);
});

test('email digests builder saves, previews in sandboxed iframe, sends now, shows open/click stats, and deletes', () => {
    const { dialog, requests } = make_dialog({ user_id: 25 });

    dialog.open_digest_editor(null);
    dialog.digest_view.digest_editor.name = 'Morning Executive Briefing';
    dialog.digest_view.digest_editor.folder_id = '3';
    dialog.digest_view.digest_editor.layout = 'executive';
    dialog.digest_view.digest_editor.cadence = 'daily';
    dialog.digest_view.digest_editor.send_hour = 8;
    dialog.digest_view.digest_editor.timezone = 'America/New_York';
    dialog.digest_view.digest_editor.max_stories = 10;
    dialog.digest_view.digest_editor.intro_note = 'Top regional developments.';
    dialog.digest_view.digest_editor.recipients_text = 'Alex <alex@client.example.com>, bob@client.example.com';

    // Live draft preview renders inside strictly sandboxed iframe (sandbox="" + srcdoc).
    dialog.preview_digest(null);
    assert.equal(requests[0].url, '/team/digests/preview');
    assert.equal(requests[0].data.layout, 'executive');
    assert.equal(requests[0].data.include_ai_summary, 1);
    requests[0].callback({ code: 1, html: '<html><body><h1>Executive Summary</h1></body></html>', plain: 'Executive Summary', story_count: 4 });
    const preview_group = dialog.make_digests_group(true);
    const frames = preview_group.find('NB-team-digest-preview-frame');
    assert.equal(frames.length, 1);
    assert.equal(frames[0].attrs.sandbox, '');
    assert.match(frames[0].attrs.srcdoc, /Executive Summary/);

    // Save digest.
    dialog.save_digest();
    assert.equal(requests[1].url, '/team/digests/save');
    assert.equal(requests[1].data.name, 'Morning Executive Briefing');
    assert.equal(requests[1].data.include_ai_summary, 1);
    assert.equal(requests[1].data.track_opens_clicks, 1);
    const saved_digest = {
        id: 11,
        name: 'Morning Executive Briefing',
        folder_id: 3,
        folder_title: 'Courts',
        layout: 'executive',
        cadence: 'daily',
        send_day: 0,
        send_hour: 8,
        timezone: 'America/New_York',
        max_stories: 10,
        intro_note: 'Top regional developments.',
        include_ai_summary: true,
        track_opens_clicks: true,
        enabled: true,
        recipients: [
            { id: 1, email: 'alex@client.example.com', name: 'Alex', unsubscribed: false },
            { id: 2, email: 'bob@client.example.com', name: '', unsubscribed: false },
        ],
        active_recipient_count: 2,
    };
    requests[1].callback({ code: 1, digest: saved_digest, digests: [saved_digest] });
    assert.equal(dialog.digest_view.digest_editor, null);

    // Send now.
    dialog.send_digest_now(11);
    assert.equal(requests[2].url, '/team/digests/send');
    assert.deepEqual(requests[2].data, { team_id: 7, digest_id: 11 });
    requests[2].callback({
        code: 1,
        send: { id: 91, subject: 'Morning Executive Briefing', story_count: 4, recipient_count: 2, sent_at: 1765123200 },
        digests: [saved_digest],
    });

    // Open inline stats drawer with sends & per-recipient unsubscribed badge.
    dialog.toggle_digest_stats(11);
    assert.equal(requests[3].url, '/team/digests/stats');
    assert.deepEqual(requests[3].data, { team_id: 7, digest_id: 11 });
    requests[3].callback({
        code: 1,
        stats: {
            digest_id: 11,
            name: 'Morning Executive Briefing',
            track_opens_clicks: true,
            sends: [{ id: 91, subject: 'Morning Executive Briefing', sent_at: 1765123200, story_count: 4, recipient_count: 2, opens: 2, unique_opens: 1, open_rate: 50.0, clicks: 1, unique_clicks: 1, click_rate: 50.0 }],
            recipients: [
                { id: 1, email: 'alex@client.example.com', name: 'Alex', unsubscribed: false, opens: 2, clicks: 1 },
                { id: 2, email: 'bob@client.example.com', name: '', unsubscribed: true, opens: 0, clicks: 0 },
            ],
        },
    });
    const list_group = dialog.make_digests_group(true);
    assert.equal(list_group.find('NB-team-digest-stats-drawer').length, 1);
    assert.equal(list_group.find('NB-team-digest-stats-sends').length, 1);
    assert.equal(list_group.find('NB-team-digest-unsub-badge').length, 1);
    assert.match(list_group.find('NB-team-digest-stats-drawer')[0].text(), /50%/);

    // Delete digest.
    dialog.delete_digest(11);
    assert.equal(requests[4].url, '/team/digests/delete');
    assert.deepEqual(requests[4].data, { team_id: 7, digest_id: 11 });
    requests[4].callback({ code: 1, digests: [] });
    assert.equal(dialog.team_digests.digests.length, 0);
});

test('daily AI team briefing, weekly report exports, per-folder publishing, Folders link, lapsed team, and activity log', () => {
    const { dialog, requests, switched_tabs, context } = make_dialog({
        user_id: 25,
        report: {
            team_name: 'Harbor Dispatch',
            period_start: '2026-12-09',
            period_end: '2026-12-16',
            days: 7,
            branding: { white_label: false, show_newsblur_branding: true },
            summary: { folders: 2, feeds: 8, teammates: 3, stories_received: 50, stories_read: 40, read_pct: 80.0, broken_feed_alerts: 1, digests_sent: 2, digest_opens: 6, digest_clicks: 3 },
            folders: [{ folder_id: 3, title: 'Courts', feed_count: 5, stories_received: 30, stories_read: 24, read_pct: 80.0 }],
            top_feeds: [],
            teammates: [],
        },
    });

    // Save briefing settings & generate now.
    dialog.digest_view.briefing_draft = { enabled: true, folder_ids: [3], hour: 7, timezone: 'UTC', email_teammates: true };
    dialog.save_briefing_settings();
    assert.equal(requests[0].url, '/team/briefing/settings');
    assert.deepEqual(requests[0].data, { team_id: 7, enabled: 1, folder_ids: [3], hour: 7, timezone: 'UTC', email_teammates: 1 });
    requests[0].callback({ code: 1, settings: { enabled: true, folder_ids: [3], hour: 7, timezone: 'UTC', email_teammates: true, can_edit: true } });

    dialog.generate_briefing_now();
    assert.equal(requests[1].url, '/team/briefing/generate');
    requests[1].callback({
        code: 1,
        briefing: { id: 5, date: '2026-12-16', title: 'Harbor Daily Briefing', summary_html: '<p>Transit deal reached.</p><script>bad()</script>', story_count: 6, model: 'fallback-paused' },
        briefings: [
            { id: 5, date: '2026-12-16', title: 'Harbor Daily Briefing', summary_html: '<p>Transit deal reached.</p><script>bad()</script>', story_count: 6, model: 'fallback-paused' },
        ],
    });
    const briefing_group = dialog.make_briefing_group(true);
    assert.equal(briefing_group.find('NB-team-briefing-paused').length, 1);
    assert.doesNotMatch(briefing_group.find('NB-team-briefing-body')[0].html(), /<script/i);

    // Weekly report renders KPI strip, folder table, and PDF/XLSX/CSV download links; switching days reloads report.
    const report_group = dialog.make_weekly_report_group();
    assert.equal(report_group.find('NB-team-report-kpi').length, 6);
    assert.equal(report_group.find('NB-team-report-download-pdf')[0].attrs.href, '/team/reports/weekly/export?team_id=7&format=pdf&days=7');
    assert.equal(report_group.find('NB-team-report-download-xlsx')[0].attrs.href, '/team/reports/weekly/export?team_id=7&format=xlsx&days=7');
    assert.equal(report_group.find('NB-team-report-download-csv')[0].attrs.href, '/team/reports/weekly/export?team_id=7&format=csv&days=7');
    dialog.select_weekly_report_days(30);
    assert.equal(requests[2].url, '/team/reports/weekly');
    assert.deepEqual(requests[2].data, { team_id: 7, days: 30 });

    // Per-folder publishing: toggling ONLY public_page sends ONLY public_page_enabled, never touching feed or widget.
    dialog.toggle_publish_surface(3, 'public_page');
    assert.equal(requests[3].url, '/team/folders/publish');
    assert.deepEqual(requests[3].data, { team_id: 7, folder_id: 3, public_page_enabled: 1 });
    requests[3].callback({
        code: 1,
        publish: {
            folder_id: 3, folder_title: 'Courts',
            public_page_enabled: true, public_page_url: 'https://newsblur.com/team/public/tok1/',
            public_page_title: '', public_page_description: '',
            feed_enabled: false, rss_url: null, json_url: null,
            widget_enabled: false, widget_url: null, widget_theme: 'auto', widget_max_stories: 10, widget_show_summaries: true,
            iframe_snippet: null, script_snippet: null,
        },
    });
    const pub_group = dialog.make_folder_publish_group(true);
    assert.match(pub_group.find('NB-team-publish-privacy')[0].text(), /never exposed/i);
    assert.equal(pub_group.find('NB-team-copy-input').length, 1);

    // Rotating public_page calls /team/folders/publish/rotate for that surface.
    dialog.rotate_folder_publish(3, 'public_page');
    assert.equal(requests[4].url, '/team/folders/publish/rotate');
    assert.deepEqual(requests[4].data, { team_id: 7, folder_id: 3, surface: 'public_page' });

    // Folders tab quick link opens Digests & reports with that folder selected.
    const folder_link = dialog.make_folder_publish_link_group({ id: 3, title: 'Courts' });
    assert.equal(folder_link.find('NB-team-folder-open-publish').length, 1);
    dialog.open_folder_publishing(3);
    assert.equal(dialog.digest_view.publish_folder_id, 3);
    assert.equal(switched_tabs[0], 'digests');

    // Lapsed team disables edits across branding, digests, briefing, and publishing.
    const lapsed = make_dialog({ status: 'lapsed', white_label_eligible: false });
    const lapsed_tab = element('div', {}, lapsed.dialog.make_digests_tab());
    assert.equal(lapsed_tab.find('NB-team-brand-save')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-digest-add')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-briefing-generate')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-publish-toggle').every(btn => btn.attrs.disabled === true), true);

    // Activity log handles both Step 19 and Step 20 actions cleanly.
    const act = (action, details) => context.NEWSBLUR.ReaderTeam.activity_message({ action, actor: 'priya', details: details || {} }, MEMBERS, 'member');
    assert.match(act('quiet_hours_changed', { enabled: true }).message, /quiet hours/);
    assert.match(act('branding_changed', { white_label: true }).message, /White Label/);
    assert.match(act('digest_sent', { name: 'Morning' }).message, /sent the digest/);
    assert.match(act('folder_publish_changed', { folder_title: 'Courts' }).message, /publishing settings/);
});
