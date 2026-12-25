const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_sources.test.js: pure rules (media/js/newsblur/common/team_sources.js) and DOM/integration checks for
// Step 21 Sources across assetmodel.js and reader_team.js: Team Library & flat-team Site Suggestions, Team
// Newsletter Addresses, Page Change Watchers & Shared Web Feeds, Starter Folders & Folder Suggestions, Google
// Alerts & OPML import/export, Reddit/YouTube/Podcast media sources, team-searchable transcripts, and activity log.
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

const STARTER_PACKS = [
    {
        slug: 'security_advisories',
        title: 'Security Advisories',
        description: 'Vulnerability alerts and threat intelligence.',
        category: 'Security',
        site_count: 2,
        sites: [
            { title: 'CISA Cybersecurity Advisories', url: 'https://www.cisa.gov/cybersecurity-advisories/all.xml', description: 'US CISA alerts.', source_kind: 'rss' },
            { title: 'r/netsec', url: 'https://www.reddit.com/r/netsec/.rss', description: 'Security community.', source_kind: 'reddit' },
        ],
    },
    { slug: 'regulators', title: 'Regulators & Policy', description: 'Enforcement & central banks.', category: 'Policy', site_count: 6, sites: [] },
    { slug: 'tech_press', title: 'Tech Press', description: 'Technology reporting.', category: 'Technology', site_count: 6, sites: [] },
    { slug: 'ai_engineering', title: 'AI & Engineering', description: 'AI labs & engineering blogs.', category: 'AI & Engineering', site_count: 6, sites: [] },
    { slug: 'finance_markets', title: 'Finance & Markets', description: 'Markets & macro.', category: 'Finance', site_count: 5, sites: [] },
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

function sources_context(user_id) {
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
    vm.runInContext(read('media/js/newsblur/common/team_sources.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_channels.js'), context);
    vm.runInContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

function make_dialog(options) {
    options = options || {};
    const user_id = options.user_id || 25;
    const context = sources_context(user_id);
    const requests = [];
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
                    { id: 1, parent_id: null, title: 'Harbor Dispatch', path: [], sites: [] },
                    { id: 3, parent_id: 1, title: 'Security', path: ['Security'], sites: [] },
                ],
                members: MEMBERS,
            },
            loading: false,
            stale: false,
        },
        team_sources: {
            library: options.library !== undefined ? options.library : {
                items: [
                    {
                        entry_id: 11,
                        feed_id: 101,
                        feed_address: 'https://krebsonsecurity.com/feed/',
                        feed_link: 'https://krebsonsecurity.com/',
                        title: 'Krebs on Security',
                        description: 'Investigative security reporting.',
                        category: 'Security',
                        source_kind: 'rss',
                        in_team_folders: [{ folder_id: 3, title: 'Security' }],
                        submitted_by: 'maya',
                        can_remove: true,
                    },
                ],
                categories: ['Security'],
                can_edit: status === 'active',
            },
            suggestions: options.suggestions !== undefined ? options.suggestions : [
                {
                    id: 21,
                    url: 'https://www.404media.co/rss/',
                    title: '404 Media',
                    note: 'Strong investigative tech coverage.',
                    status: 'pending',
                    folder_id: 3,
                    folder_title: 'Security',
                    feed_id: null,
                    source_kind: 'rss',
                    suggested_by: 'jordan',
                    resolved_by: null,
                    created_at: 1765123200,
                    resolved_at: null,
                },
            ],
            newsletters: options.newsletters !== undefined ? options.newsletters : [
                {
                    id: 31,
                    is_default: true,
                    folder_id: null,
                    default_folder_id: 1,
                    target_folder_id: 1,
                    target_folder_title: 'Harbor Dispatch',
                    email: 'team-harbor+tokdefault123456@newsletters.newsblur.com',
                    label: 'Harbor Dispatch Newsletters',
                    enabled: true,
                    received_count: 14,
                    last_received_at: 1765123200,
                },
                {
                    id: 32,
                    is_default: false,
                    folder_id: 3,
                    default_folder_id: null,
                    target_folder_id: 3,
                    target_folder_title: 'Security',
                    email: 'team-harbor+toksec1234567890@newsletters.newsblur.com',
                    label: 'Security Advisories Mail',
                    enabled: true,
                    received_count: 4,
                    last_received_at: 1765123200,
                },
            ],
            watchers: options.watchers !== undefined ? options.watchers : [
                {
                    id: 41,
                    name: 'Vendor Status Page',
                    url: 'https://status.example.org/incidents',
                    css_selector: '#active-incidents',
                    folder_id: 3,
                    folder_title: 'Security',
                    feed_id: 501,
                    check_interval_minutes: 60,
                    min_change_chars: 25,
                    enabled: true,
                    has_baseline: true,
                    change_count: 2,
                    last_checked_at: 1765123200,
                    last_changed_at: 1765119600,
                    last_error: '',
                },
            ],
            webfeeds: options.webfeeds !== undefined ? options.webfeeds : [
                {
                    feed_id: 601,
                    title: 'Municipal Press Room',
                    url: 'https://city.example.gov/press',
                    feed_address: 'webfeed:https://city.example.gov/press',
                    mark_unread_on_change: true,
                    staleness_days: 30,
                    folders: [{ folder_id: 3, title: 'Security' }],
                },
            ],
            starter_packs: options.starter_packs !== undefined ? options.starter_packs : STARTER_PACKS,
            folder_suggestions: options.folder_suggestions !== undefined ? options.folder_suggestions : null,
            folder_suggestions_folder_id: null,
            folder_suggestions_loading: false,
            transcripts: options.transcripts !== undefined ? options.transcripts : [],
            transcript_query: '',
            transcript_loading: false,
            loading: false,
            error: null,
        },
        source_view: {
            library_query: '',
            library_category: '',
            library_add_folder: {},
            library_form_open: false,
            library_draft: null,
            library_notice: null,
            suggestion_form_open: false,
            suggestion_draft: null,
            suggestion_filter: 'pending',
            suggestion_folder: {},
            newsletter_default_folder: null,
            newsletter_add_open: false,
            newsletter_add_draft: null,
            watcher_editor: null,
            watcher_notice: null,
            webfeed_share_open: false,
            webfeed_share_draft: null,
            expanded_pack_slug: null,
            pack_parent_folder: {},
            pack_selected_urls: {},
            pack_notice: null,
            folder_suggestions_folder_id: null,
            folder_suggestions_notice: null,
            google_alerts_folder_id: '',
            google_alerts_input: '',
            google_alerts_file: null,
            google_alerts_result: null,
            opml_import_folder_id: '',
            opml_import_xml: '',
            opml_import_file: null,
            opml_import_result: null,
            opml_export_folder_id: '',
            media_url: '',
            media_title: '',
            media_folder_id: '',
            media_notice: null,
            transcript_query: '',
            transcript_folder_id: '',
            transcript_media_kind: '',
            transcript_drawer_open: false,
            transcript_draft: null,
            transcript_notice: null,
        },
        active_tab: 'sources',
        busy: {},
        errors: {},
        drafts: {},
        activity: {},
        pending: {},
        confirming: null,
        render() {},
        set_status() {},
        want_team_folders() {},
        load_folders() {},
        model: asset_model,
    });
    return {
        context,
        dialog,
        requests,
        ajax_calls: context._ajax_calls,
        lib: context.NEWSBLUR.team_sources,
    };
}

// ======================================================
// = 1. Source classification, normalization & safety   =
// ======================================================

test('classify_source_input normalizes Reddit, YouTube, Podcasts, and RSS while rejecting private/unsafe URLs', () => {
    const { NEWSBLUR } = sources_context();
    const s = NEWSBLUR.team_sources;

    const reddit_short = s.classify_source_input('r/netsec');
    assert.equal(reddit_short.valid, true);
    assert.equal(reddit_short.kind, 'reddit');
    assert.equal(reddit_short.normalized_url, 'https://www.reddit.com/r/netsec/.rss');
    assert.equal(reddit_short.default_title, 'r/netsec');

    const reddit_full = s.classify_source_input('https://old.reddit.com/r/cybersecurity/new/');
    assert.equal(reddit_full.valid, true);
    assert.equal(reddit_full.normalized_url, 'https://www.reddit.com/r/cybersecurity/.rss');

    const yt_chan = s.classify_source_input('https://www.youtube.com/channel/UC1234567890abcd');
    assert.equal(yt_chan.valid, true);
    assert.equal(yt_chan.kind, 'youtube');
    assert.equal(yt_chan.normalized_url, 'https://www.youtube.com/feeds/videos.xml?channel_id=UC1234567890abcd');

    const yt_list = s.classify_source_input('https://youtube.com/playlist?list=PLabcdef123456');
    assert.equal(yt_list.valid, true);
    assert.equal(yt_list.kind, 'youtube');
    assert.equal(yt_list.normalized_url, 'https://www.youtube.com/feeds/videos.xml?playlist_id=PLabcdef123456');

    const yt_handle = s.classify_source_input('youtube.com/@NewsBlur');
    assert.equal(yt_handle.valid, true);
    assert.equal(yt_handle.kind, 'youtube');
    assert.equal(yt_handle.normalized_url, 'https://www.youtube.com/@NewsBlur');

    const apple_pod = s.classify_source_input('https://podcasts.apple.com/us/podcast/risky-business/id123456789');
    assert.equal(apple_pod.valid, true);
    assert.equal(apple_pod.kind, 'podcast');

    const transistor_pod = s.classify_source_input('https://feeds.transistor.fm/security-now');
    assert.equal(transistor_pod.valid, true);
    assert.equal(transistor_pod.kind, 'podcast');

    const rss = s.classify_source_input('krebsonsecurity.com/feed/');
    assert.equal(rss.valid, true);
    assert.equal(rss.kind, 'rss');
    assert.equal(rss.normalized_url, 'https://krebsonsecurity.com/feed/');

    assert.equal(s.detect_source_kind('newsletter:team:7:abc'), 'newsletter');
    assert.equal(s.detect_source_kind('webfeed:https://example.org'), 'webfeed');
    assert.equal(s.detect_source_kind('pagewatch://team/7/41'), 'page_watcher');

    // Reject dangerous protocols & private/local SSRF targets.
    assert.equal(s.classify_source_input('javascript:alert(1)').valid, false);
    assert.equal(s.classify_source_input('http://127.0.0.1/admin').valid, false);
    assert.equal(s.classify_source_input('http://169.254.169.254/latest/meta-data/').valid, false);
    assert.equal(s.classify_source_input('http://10.0.0.12/internal.rss').valid, false);
    assert.equal(s.classify_source_input('http://localhost:8000/feed').valid, false);
});

// ======================================================
// = 2. Page Watcher validation & intervals             =
// ======================================================

test('validate_watcher enforces name, public URL, interval whitelist, and min_change_chars bounds', () => {
    const { NEWSBLUR } = sources_context();
    const s = NEWSBLUR.team_sources;

    assert.equal(s.validate_watcher({ name: '', url: 'https://example.org' }).field, 'name');
    assert.equal(s.validate_watcher({ name: 'Pricing', url: '' }).field, 'url');
    assert.equal(s.validate_watcher({ name: 'Internal', url: 'http://192.168.1.10/status' }).field, 'url');
    assert.equal(s.validate_watcher({ name: 'Pricing', url: 'https://example.org', check_interval_minutes: 15 }).field, 'check_interval_minutes');
    assert.equal(s.validate_watcher({ name: 'Pricing', url: 'https://example.org', min_change_chars: 9999 }).field, 'min_change_chars');
    assert.equal(s.validate_watcher({ name: 'Pricing', url: 'https://example.org', min_change_chars: -1 }).field, 'min_change_chars');

    const ok = s.validate_watcher({
        name: '  Competitor Pricing ',
        url: 'example.com/pricing',
        css_selector: ' #tiers .price ',
        folder_id: 3,
        check_interval_minutes: 1440,
        min_change_chars: 40,
        enabled: true,
    });
    assert.equal(ok.valid, true);
    assert.deepEqual(plain(ok.normalized), {
        name: 'Competitor Pricing',
        url: 'https://example.com/pricing',
        css_selector: '#tiers .price',
        folder_id: '3',
        check_interval_minutes: 1440,
        min_change_chars: 40,
        enabled: true,
    });
    assert.equal(s.watcher_interval_label(60), 'Every hour');
    assert.equal(s.watcher_interval_label(360), 'Every 6 hours');
    assert.equal(s.watcher_interval_label(1440), 'Daily');
    assert.equal(s.watcher_interval_label(10080), 'Weekly');
});

// ======================================================
// = 3. Google Alerts, OPML builders & Transcript rules =
// ======================================================

test('Google Alerts preview parser, OPML export URL/validation, and transcript formatting work cleanly', () => {
    const { NEWSBLUR } = sources_context();
    const s = NEWSBLUR.team_sources;

    const ga_lines = s.parse_google_alerts_input(
        'CVE Watch: https://www.google.com/alerts/feeds/111/222\n' +
        'https://www.google.com/alerts/feeds/111/222\n' +
        'https://google.co.uk/alerts/feeds/333/444,\n' +
        'https://example.com/not-a-google-alert'
    );
    assert.equal(ga_lines.valid_count, 2);
    assert.equal(ga_lines.invalid_count, 1);
    assert.equal(ga_lines.is_opml, false);

    const ga_opml = s.parse_google_alerts_input(
        '<opml version="2.0"><body><outline text="AI" xmlUrl="https://www.google.com/alerts/feeds/555/666" /></body></opml>'
    );
    assert.equal(ga_opml.is_opml, true);
    assert.equal(ga_opml.valid_count, 1);

    // OPML export URL builder & XXE / size validation.
    assert.equal(s.opml_export_url(7), '/team/opml/export?team_id=7');
    assert.equal(s.opml_export_url(7, 3), '/team/opml/export?team_id=7&folder_id=3');
    assert.equal(s.validate_opml_text('<!DOCTYPE foo><opml><body></body></opml>').valid, false);
    assert.equal(s.validate_opml_text('<opml version="2.0"><body><outline text="A"/></body></opml>').valid, true);
    assert.equal(s.validate_opml_file({ name: 'feeds.opml', size: 1024 }).valid, true);
    assert.equal(s.validate_opml_file({ name: 'huge.opml', size: 5 * 1024 * 1024 }).valid, false);
    assert.equal(s.validate_opml_file({ name: 'image.png', type: 'image/png', size: 1024 }).valid, false);

    // Transcript timestamp formatting, duration parsing, validation & safe highlight splitting.
    assert.equal(s.format_timestamp(0), '00:00');
    assert.equal(s.format_timestamp(134), '02:14');
    assert.equal(s.format_timestamp(3665), '1:01:05');
    assert.equal(s.format_timestamp(-10), '00:00');
    assert.equal(s.parse_duration_seconds('2:14'), 134);
    assert.equal(s.parse_duration_seconds('1:01:05'), 3665);
    assert.equal(s.parse_duration_seconds('bad'), null);

    assert.equal(s.validate_transcript({ story_hash: '' }).field, 'story_hash');
    assert.equal(s.validate_transcript({ story_hash: '101:abc' }).field, 'transcript_text');
    assert.equal(s.validate_transcript({ story_hash: '101:abc', media_url: 'http://127.0.0.1/a.mp3' }).field, 'media_url');
    assert.equal(s.validate_transcript({ story_hash: '101:abc', transcript_text: 'Zero day analysis', duration_seconds: '02:14' }).normalized.duration_seconds, 134);

    const parts = plain(s.highlight_snippet_parts('We discussed zero day patches in detail.', 'zero day'));
    assert.deepEqual(parts, [
        { text: 'We discussed ', match: false },
        { text: 'zero', match: true },
        { text: ' ', match: false },
        { text: 'day', match: true },
        { text: ' patches in detail.', match: false },
    ]);

    assert.match(s.library_privacy_notice(), /Private personal feeds never appear here/i);
});

// =========================================================================
// = 4. Flat-team UI integration: Library, Suggestions, Newsletters, Watch =
// =========================================================================

test('flat-team member sees Sources tab, privacy notice, and manages Team Library, Suggestions, and Newsletters', () => {
    const { dialog, requests } = make_dialog({ user_id: 25 }); // regular member (priya)

    assert.ok(dialog.visible_tabs().some(tab => tab.name === 'sources'));

    const tab = element('div', {}, dialog.make_sources_tab());
    assert.match(tab.find('NB-team-source-library-privacy')[0].text(), /Private personal feeds never appear here/i);
    assert.equal(tab.find('NB-team-source-library-row').length, 1);
    assert.equal(tab.find('NB-team-source-suggestion-row').length, 1);
    assert.equal(tab.find('NB-team-source-sugg-approve')[0].attrs.disabled, false);
    assert.equal(tab.find('NB-team-source-sugg-dismiss')[0].attrs.disabled, false);

    // Submit site to library.
    dialog.source_view.library_form_open = true;
    dialog.source_view.library_draft = { url: 'https://www.schneier.com/feed/atom/', title: 'Schneier on Security', category: 'Security', description: 'Crypto blog' };
    dialog.submit_library_site();
    assert.equal(requests[0].url, '/team/library/submit');
    assert.equal(requests[0].data.team_id, 7);
    assert.equal(requests[0].data.url, 'https://www.schneier.com/feed/atom/');
    requests[0].callback({ code: 1, library: dialog.team_sources.library });
    assert.equal(dialog.source_view.library_form_open, false);

    // One-click Add to folder from Team Library.
    dialog.source_view.library_add_folder['entry:11'] = '3';
    dialog.add_library_site_to_folder('entry:11', dialog.team_sources.library.items[0]);
    assert.equal(requests[1].url, '/team/library/add_to_folder');
    assert.deepEqual(requests[1].data, { team_id: 7, folder_id: '3', entry_id: 11 });
    requests[1].callback({ code: 1, added: { title: 'Krebs on Security' }, library: dialog.team_sources.library });

    // Flat-team member creates a suggestion and approves an existing pending suggestion.
    dialog.source_view.suggestion_form_open = true;
    dialog.source_view.suggestion_draft = { url: 'r/netsec', title: 'r/netsec', folder_id: '3', note: 'Great threat intel' };
    dialog.create_site_suggestion();
    assert.equal(requests[2].url, '/team/suggestions/create');
    assert.equal(requests[2].data.url, 'r/netsec');
    requests[2].callback({ code: 1, suggestions: dialog.team_sources.suggestions });

    dialog.resolve_site_suggestion(21, 'approve', '3');
    assert.equal(requests[3].url, '/team/suggestions/resolve');
    assert.deepEqual(requests[3].data, { team_id: 7, suggestion_id: 21, decision: 'approve', folder_id: '3' });
    requests[3].callback({ code: 1, suggestions: [], library: dialog.team_sources.library });
    assert.equal(dialog.team_sources.suggestions.length, 0);

    // Newsletter default address update, folder address create, rotate, and delete.
    dialog.source_view.newsletter_default_folder = '3';
    dialog.save_default_newsletter();
    assert.equal(requests[4].url, '/team/newsletters/save');
    assert.deepEqual(requests[4].data, { team_id: 7, folder_id: '', default_folder_id: '3', enabled: 1 });
    requests[4].callback({ code: 1, addresses: dialog.team_sources.newsletters });

    dialog.source_view.newsletter_add_draft = { folder_id: '3', label: 'Security Briefings' };
    dialog.create_folder_newsletter();
    assert.equal(requests[5].url, '/team/newsletters/save');
    assert.deepEqual(requests[5].data, { team_id: 7, folder_id: '3', label: 'Security Briefings', enabled: 1 });
    requests[5].callback({ code: 1, addresses: dialog.team_sources.newsletters });

    dialog.rotate_newsletter_address(31);
    assert.equal(requests[6].url, '/team/newsletters/rotate');
    assert.deepEqual(requests[6].data, { team_id: 7, address_id: 31 });
    requests[6].callback({ code: 1, addresses: dialog.team_sources.newsletters });

    dialog.delete_newsletter_address(32);
    assert.equal(requests[7].url, '/team/newsletters/delete');
    assert.deepEqual(requests[7].data, { team_id: 7, address_id: 32 });
    requests[7].callback({ code: 1, addresses: [dialog.team_sources.newsletters[0]] });
    assert.equal(dialog.team_sources.newsletters.length, 1);
});

// =========================================================================
// = 5. Watchers, Web Feeds, Starters, Imports, Media & Transcripts        =
// =========================================================================

test('Page Watchers, Shared Web Feeds, Starter Folders, Folder Suggestions, Google Alerts, OPML, Media & Transcripts', () => {
    const { dialog, requests, ajax_calls } = make_dialog({ user_id: 25 });

    // Page Watcher save & check now.
    dialog.open_watcher_editor(null);
    dialog.source_view.watcher_editor.name = 'Pricing Page';
    dialog.source_view.watcher_editor.url = 'https://competitor.example.com/pricing';
    dialog.source_view.watcher_editor.css_selector = '.pricing-grid';
    dialog.source_view.watcher_editor.folder_id = '3';
    dialog.source_view.watcher_editor.check_interval_minutes = 360;
    dialog.source_view.watcher_editor.min_change_chars = 30;
    dialog.save_page_watcher();
    assert.equal(requests[0].url, '/team/watchers/save');
    assert.equal(requests[0].data.css_selector, '.pricing-grid');
    assert.equal(requests[0].data.check_interval_minutes, 360);
    requests[0].callback({ code: 1, watchers: dialog.team_sources.watchers });
    assert.equal(dialog.source_view.watcher_editor, null);

    dialog.check_page_watcher_now(41);
    assert.equal(requests[1].url, '/team/watchers/check');
    assert.deepEqual(requests[1].data, { team_id: 7, watcher_id: 41 });
    requests[1].callback({ code: 1, result: { checked: true, changed: true, baseline_set: false, error: '' }, watchers: dialog.team_sources.watchers });
    assert.match(dialog.source_view.watcher_notice.text, /Page changed/i);

    // Share existing Web Feed.
    dialog.source_view.webfeed_share_draft = { feed_id: '777', folder_id: '3' };
    dialog.share_webfeed_to_folder();
    assert.equal(requests[2].url, '/team/webfeeds/share');
    assert.deepEqual(requests[2].data, { team_id: 7, feed_id: 777, folder_id: '3' });
    requests[2].callback({ code: 1, webfeeds: dialog.team_sources.webfeeds });

    // Starter Folders: 5 curated packs rendered, expandable preview & selective install.
    const starters_group = dialog.make_sources_starters_group(true);
    assert.equal(starters_group.find('NB-team-source-starter-card').length, 5);
    dialog.toggle_starter_pack_preview('security_advisories');
    dialog.source_view.pack_selected_urls.security_advisories = {
        'https://www.cisa.gov/cybersecurity-advisories/all.xml': true,
        'https://www.reddit.com/r/netsec/.rss': false,
    };
    dialog.install_starter_pack('security_advisories');
    assert.equal(requests[3].url, '/team/starter_folders/install');
    assert.deepEqual(requests[3].data.feed_urls, ['https://www.cisa.gov/cybersecurity-advisories/all.xml']);
    requests[3].callback({ code: 1, installed: { folder_title: 'Security Advisories', added_count: 1 } });

    // Folder suggestions load & one-click add.
    dialog.load_folder_suggestions('3');
    assert.equal(requests[4].url, '/team/folders/suggestions');
    assert.deepEqual(requests[4].data, { team_id: 7, folder_id: '3', limit: 12 });
    requests[4].callback({
        code: 1,
        folder_id: 3,
        folder_title: 'Security',
        suggestions: [{ title: 'BleepingComputer', url: 'https://www.bleepingcomputer.com/feed/', description: 'Breach news', category: 'Security', source_kind: 'rss', reason: 'Similar to Security' }],
    });
    dialog.add_folder_suggestion(0, 'https://www.bleepingcomputer.com/feed/', 'BleepingComputer');
    assert.equal(requests[5].url, '/team/library/add_to_folder');
    assert.deepEqual(requests[5].data, { team_id: 7, folder_id: '3', feed_address: 'https://www.bleepingcomputer.com/feed/' });
    requests[5].callback({ code: 1, added: { title: 'BleepingComputer' } });

    // Google Alerts import & OPML file upload + direct export links.
    const imports_group = dialog.make_sources_imports_group(true);
    assert.equal(imports_group.find('NB-team-source-opml-export-all')[0].attrs.href, '/team/opml/export?team_id=7');
    assert.equal(imports_group.find('NB-team-source-opml-export-folder-link')[0].attrs.href, '/team/opml/export?team_id=7&folder_id=1');

    dialog.source_view.google_alerts_input = 'https://www.google.com/alerts/feeds/111/222';
    dialog.source_view.google_alerts_folder_id = '3';
    dialog.import_google_alerts();
    assert.equal(requests[6].url, '/team/imports/google_alerts');
    assert.deepEqual(requests[6].data, { team_id: 7, folder_id: '3', urls: 'https://www.google.com/alerts/feeds/111/222' });
    requests[6].callback({ code: 1, result: { added_count: 1, existing_count: 0, invalid_count: 0 } });

    const opml_file = { name: 'team.opml', type: 'text/xml', size: 512 };
    dialog.select_opml_import_file(opml_file);
    dialog.source_view.opml_import_folder_id = '3';
    dialog.import_team_opml();
    assert.equal(ajax_calls.length, 1);
    assert.equal(ajax_calls[0].url, '/team/opml/import');
    assert.equal(ajax_calls[0].processData, false);
    const form_entries = Object.fromEntries(ajax_calls[0].data.entries);
    assert.equal(form_entries.team_id, 7);
    assert.equal(form_entries.folder_id, '3');
    assert.equal(form_entries.opml, opml_file);

    // Media source adder (r/netsec) & transcript save + highlighted search results with timestamp badge.
    dialog.source_view.media_url = 'r/netsec';
    dialog.source_view.media_folder_id = '3';
    dialog.add_media_source();
    assert.equal(requests[7].url, '/team/sources/add_media');
    assert.deepEqual(requests[7].data, { team_id: 7, url: 'r/netsec', title: '', folder_id: '3' });
    requests[7].callback({ code: 1, source: { feed_id: 801, title: 'r/netsec', source_kind: 'reddit', folder_id: 3 } });

    dialog.source_view.transcript_drawer_open = true;
    dialog.source_view.transcript_draft = {
        story_hash: '801:ep42',
        story_title: 'Zero-Day Postmortem',
        media_kind: 'podcast',
        duration_seconds: '28:10',
        transcript_text: 'At 02:14 we analyzed the supply chain vulnerability.',
    };
    dialog.save_story_transcript();
    assert.equal(requests[8].url, '/team/transcripts/transcribe');
    assert.equal(requests[8].data.story_hash, '801:ep42');
    assert.equal(requests[8].data.duration_seconds, 1690);
    requests[8].callback({ code: 1, transcript: { id: 91 } });
    // Saving automatically refreshes transcript search.
    assert.equal(requests[9].url, '/team/transcripts/search');

    dialog.source_view.transcript_query = 'supply chain';
    dialog.search_transcripts();
    assert.equal(requests[10].url, '/team/transcripts/search');
    assert.equal(requests[10].data.q, 'supply chain');
    requests[10].callback({
        code: 1,
        query: 'supply chain',
        results: [
            {
                id: 91,
                feed_id: 801,
                feed_title: 'Security Podcast',
                story_hash: '801:ep42',
                story_title: 'Zero-Day Postmortem',
                story_permalink: 'https://podcast.example.org/ep42',
                media_kind: 'podcast',
                duration_label: '28:10',
                snippet: 'We analyzed the supply chain vulnerability in detail.',
                matched_start: 134,
                matched_timestamp: '02:14',
            },
        ],
    });
    const media_group = dialog.make_sources_media_group(true);
    assert.equal(media_group.find('NB-team-source-tr-result').length, 1);
    assert.equal(media_group.find('NB-team-source-tr-timestamp')[0].text(), '02:14');
    assert.equal(media_group.find('NB-team-source-tr-mark').length, 2);
});

// =========================================================================
// = 6. Lapsed team read-only state & Step 21 activity sentences           =
// =========================================================================

test('lapsed team disables all Sources mutations and Step 21 activity sentences format cleanly', () => {
    const lapsed = make_dialog({ status: 'lapsed' });
    const tab = element('div', {}, lapsed.dialog.make_sources_tab());

    assert.equal(tab.find('NB-team-source-library-open')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-suggest-open')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-lib-add-folder')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-sugg-approve')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-nl-add-open')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-watcher-add')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-watcher-check')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-starter-install').every(btn => btn.attrs.disabled === true), true);
    assert.equal(tab.find('NB-team-source-ga-submit')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-opml-submit')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-media-submit')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-source-tr-drawer-toggle')[0].attrs.disabled, true);

    // Every Step 21 activity action formats with its expected actor and details.
    const act = (action, details) => {
        const res = lapsed.context.NEWSBLUR.ReaderTeam.activity_message(
            { action, actor: 'priya', details: details || {} },
            MEMBERS,
            'member'
        );
        return interpolate(res.message, res.values);
    };
    assert.equal(act('library_site_added', { title: 'Krebs on Security' }), 'priya added Krebs on Security to the team library');
    assert.equal(act('library_site_removed', { title: 'Krebs on Security' }), 'priya removed Krebs on Security from the team library');
    assert.equal(act('site_suggested', { title: '404 Media' }), 'priya suggested 404 Media for the team');
    assert.equal(act('site_suggestion_approved', { title: '404 Media' }), 'priya approved and added 404 Media');
    assert.equal(act('site_suggestion_dismissed', { title: '404 Media' }), 'priya dismissed the suggestion for 404 Media');
    assert.equal(act('newsletter_address_changed', { enabled: true }), 'priya updated a team newsletter address');
    assert.equal(act('newsletter_address_changed', { enabled: false }), 'priya turned off a team newsletter address');
    assert.equal(act('newsletter_address_rotated'), 'priya rotated a team newsletter address');
    assert.equal(act('page_watcher_created', { name: 'Pricing' }), 'priya started watching Pricing for changes');
    assert.equal(act('page_watcher_changed', { name: 'Pricing' }), 'priya updated page watcher Pricing');
    assert.equal(act('page_watcher_deleted', { name: 'Pricing' }), 'priya removed page watcher Pricing');
    assert.equal(act('google_alerts_imported', { added_count: 1 }), 'priya imported 1 Google Alert into the team');
    assert.equal(act('google_alerts_imported', { added_count: 4 }), 'priya imported 4 Google Alerts into the team');
    assert.equal(act('team_opml_imported', { feeds_added: 1 }), 'priya imported 1 site from OPML');
    assert.equal(act('team_opml_imported', { feeds_added: 9 }), 'priya imported 9 sites from OPML');
    assert.equal(act('starter_folder_installed', { folder_title: 'Security Advisories' }), 'priya installed the Security Advisories starter folder');
    assert.equal(act('media_source_added', { feed_title: 'r/netsec' }), 'priya added r/netsec to the team');
    assert.equal(act('story_transcribed', { story_title: 'Zero-Day Postmortem' }), 'priya saved a transcript for Zero-Day Postmortem');
});
