const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_search_ai.test.js: pure rules (media/js/newsblur/common/team_search_ai.js) and DOM/integration checks for
// Step 22 Search and AI across assetmodel.js and reader_team.js: unified archive search & shared saved searches,
// Ask AI across a team folder + XSS sanitization, company/person/topic trackers, shared AI prompt filters,
// team-cached story translation, pooled AI & Listen usage breakdown, BYOK AI keys, lapsed read-only state,
// and Step 22 activity log entries.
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

function search_ai_context(user_id) {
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
    });
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_alerts.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_digests.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_sources.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_search_ai.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_channels.js'), context);
    vm.runInContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

const SAMPLE_USAGE = {
    days: 30,
    byok_active: true,
    byok_providers: ['anthropic'],
    ai: {
        daily_limit: 50,
        today_used: 9,
        window_requests: 64,
        window_transcriptions: 6,
        window_tokens: 185400,
        window_cost_usd: 1.42,
        credits: { included: 2000, used: 420, remaining: 1580, is_paused: false },
        by_feature: [
            { feature: 'team_ask', calls: 18, tokens: 95000, cost_usd: 0.78 },
            { feature: 'team_translate', calls: 12, tokens: 60400, cost_usd: 0.44 },
        ],
        teammates: [
            { user_id: 25, username: 'priya', ask_ai_requests: 40, ask_ai_today: 5, transcriptions: 4, transcription_minutes: 42.5, llm_calls: 20, tokens: 120000, cost_usd: 0.95, share_pct: 62.5 },
            { user_id: 23, username: 'maya', ask_ai_requests: 24, ask_ai_today: 4, transcriptions: 2, transcription_minutes: 18.0, llm_calls: 10, tokens: 65400, cost_usd: 0.47, share_pct: 37.5 },
        ],
    },
    listen: {
        weekly_allowance_seconds: 36000,
        weekly_allowance_label: '10h 0m',
        weekly_used_seconds: 9000,
        weekly_used_label: '2h 30m',
        weekly_remaining_seconds: 27000,
        weekly_remaining_label: '7h 30m',
        weekly_pct: 25.0,
        window_fresh_seconds: 12600,
        window_cached_seconds: 5400,
        window_total_label: '5h 0m',
        teammates: [
            { user_id: 25, username: 'priya', stories: 12, fresh_seconds: 7200, cached_seconds: 3600, total_seconds: 10800, total_label: '3h 0m', fresh_label: '2h 0m', week_fresh_seconds: 5400, share_pct: 60.0 },
            { user_id: 23, username: 'maya', stories: 8, fresh_seconds: 5400, cached_seconds: 1800, total_seconds: 7200, total_label: '2h 0m', fresh_label: '1h 30m', week_fresh_seconds: 3600, share_pct: 40.0 },
        ],
    },
};

const SAMPLE_AI_KEYS = {
    available: true,
    can_edit: true,
    providers: [
        { provider: 'anthropic', display_name: 'Anthropic', default_model: 'claude-haiku-4-5' },
        { provider: 'openai', display_name: 'OpenAI', default_model: 'gpt-4o-mini' },
        { provider: 'google', display_name: 'Google Gemini', default_model: 'gemini-2.0-flash' },
        { provider: 'xai', display_name: 'xAI', default_model: 'grok-3-mini' },
    ],
    keys: [
        {
            id: 51,
            provider: 'anthropic',
            provider_name: 'Anthropic',
            key_hint: 'sk-ant...9a4f',
            label: 'Anthropic Production',
            enabled: true,
            is_default: true,
            last_tested_at: 1765123200,
            last_test_ok: true,
            last_test_error: '',
            updated_by: 'maya',
            updated_at: 1765123200,
        },
    ],
};

function make_dialog(options) {
    options = options || {};
    const user_id = options.user_id || 25;
    const context = search_ai_context(user_id);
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
                    { id: 3, parent_id: 1, title: 'Competitors', path: ['Competitors'], sites: [] },
                    { id: 4, parent_id: 1, title: 'Security', path: ['Security'], sites: [] },
                ],
                members: MEMBERS,
            },
            loading: false,
            stale: false,
        },
        team_search_ai: {
            prompts: options.prompts !== undefined ? options.prompts : [
                {
                    id: '65f1a2b3c4d5e6f7a8b9c0d1',
                    folder_id: 3,
                    folder_title: 'Competitors',
                    folder_key: 'Harbor Dispatch - Competitors',
                    prompt: 'Pricing tier changes or enterprise contract wins',
                    classifier_type: 'focus',
                    include_images: false,
                    created_at: 1765123200,
                },
            ],
            prompts_can_edit: status === 'active',
            ask_history: options.ask_history !== undefined ? options.ask_history : [
                {
                    id: 101,
                    folder_id: 3,
                    folder_title: 'Competitors',
                    question: 'What happened with our competitors this week?',
                    days: 7,
                    answer_html: '<p><strong>Acme</strong> launched a new tier.<script>alert(1)</script></p>',
                    answer_text: 'Acme launched a new tier.',
                    citations: [
                        { story_hash: '301:abc', title: 'Acme Launches Enterprise Plan', feed_title: 'TechWire', permalink: 'https://techwire.example.com/acme', published_at: 1765123200 },
                    ],
                    story_count: 14,
                    model: 'claude-haiku-4-5',
                    used_byok: true,
                    asked_by: 'priya',
                    created_at: 1765123200,
                },
            ],
            latest_ask: null,
            languages: context.NEWSBLUR.team_search_ai.SUPPORTED_LANGUAGES,
            translations: options.translations !== undefined ? options.translations : [],
            active_translation: null,
            active_translation_cached: false,
            search_results: options.search_results !== undefined ? options.search_results : null,
            search_loading: false,
            saved_searches: options.saved_searches !== undefined ? options.saved_searches : [
                {
                    id: 201,
                    name: 'Pricing Changes',
                    query: '"pricing" enterprise',
                    folder_id: 3,
                    folder_title: 'Competitors',
                    include_transcripts: true,
                    pinned: true,
                    created_by: 'maya',
                    created_at: 1765123200,
                },
            ],
            trackers: options.trackers !== undefined ? options.trackers : [
                {
                    id: 301,
                    name: 'Acme Corp',
                    kind: 'company',
                    aliases: ['ACME', 'Acme Inc'],
                    notes: 'Primary rival in enterprise tier.',
                    folder_id: 3,
                    folder_title: 'Competitors',
                    enabled: true,
                    recent_matches: 4,
                    created_by: 'priya',
                    created_at: 1765123200,
                },
                {
                    id: 302,
                    name: 'Zero-Day Disclosure',
                    kind: 'topic',
                    aliases: ['0-day', 'CVE'],
                    notes: '',
                    folder_id: 4,
                    folder_title: 'Security',
                    enabled: true,
                    recent_matches: 2,
                    created_by: 'jordan',
                    created_at: 1765123200,
                },
            ],
            tracker_matches: null,
            tracker_matches_id: null,
            tracker_matches_loading: false,
            usage: options.usage !== undefined ? options.usage : SAMPLE_USAGE,
            usage_days: 30,
            usage_loading: false,
            ai_keys: options.ai_keys !== undefined ? options.ai_keys : SAMPLE_AI_KEYS,
            loading: false,
            error: null,
        },
        search_ai_view: {
            search_query: '',
            search_folder_id: '',
            search_days: '',
            search_include_transcripts: true,
            save_search_open: false,
            save_search_draft: null,
            search_notice: null,
            ask_folder_id: '',
            ask_days: 7,
            ask_question: '',
            selected_ask_id: null,
            ask_notice: null,
            tracker_kind_filter: '',
            tracker_editor: null,
            tracker_matches_days: 30,
            tracker_notice: null,
            prompt_folder_id: '3',
            prompt_type: 'focus',
            prompt_text: '',
            prompt_include_images: false,
            prompt_filter_folder: '',
            prompt_notice: null,
            translate_story_hash: '',
            translate_story_title: '',
            translate_feed_id: '',
            translate_language: 'es',
            translate_notice: null,
            usage_days: 30,
            key_editor: null,
            key_notice: null,
        },
        active_tab: 'search_ai',
        channel_view: { sheet: null },
        busy: {},
        errors: {},
        drafts: {},
        activity: {},
        pending: {},
        confirming: null,
        render() {},
        set_status() {},
        switch_tab() {},
        show_active_tab() {},
        resize_modal() {},
        forget_sso_token() {},
        want_team_folders() {},
        load_folders() {},
        model: asset_model,
    });
    return {
        context,
        dialog,
        requests,
        lib: context.NEWSBLUR.team_search_ai,
    };
}

// ======================================================
// = 1. Prompt Filter validation & metadata             =
// ======================================================

test('validate_prompt_filter enforces folder, prompt length, classifier_type, and badge metadata', () => {
    const { NEWSBLUR } = search_ai_context();
    const lib = NEWSBLUR.team_search_ai;

    assert.equal(lib.validate_prompt_filter({ folder_id: '', prompt: 'Pricing', classifier_type: 'focus' }).field, 'folder_id');
    assert.equal(lib.validate_prompt_filter({ folder_id: 3, prompt: '   ', classifier_type: 'focus' }).field, 'prompt');
    assert.equal(lib.validate_prompt_filter({ folder_id: 3, prompt: 'x'.repeat(501), classifier_type: 'focus' }).field, 'prompt');
    assert.equal(lib.validate_prompt_filter({ folder_id: 3, prompt: 'Pricing', classifier_type: 'boost' }).field, 'classifier_type');

    const ok_focus = lib.validate_prompt_filter({
        folder_id: '3',
        prompt: '  Enterprise   pricing changes  ',
        classifier_type: 'focus',
        include_images: true,
    });
    assert.equal(ok_focus.valid, true);
    assert.deepEqual(plain(ok_focus.normalized), {
        folder_id: 3,
        prompt: 'Enterprise pricing changes',
        classifier_type: 'focus',
        include_images: true,
    });

    const ok_hide = lib.validate_prompt_filter({
        folder_id: 4,
        prompt: 'Sponsored listicles',
        classifier_type: 'hidden',
        include_images: false,
    });
    assert.equal(ok_hide.valid, true);
    assert.equal(ok_hide.normalized.classifier_type, 'hidden');
    assert.equal(lib.prompt_type_label('focus'), 'Focus');
    assert.equal(lib.prompt_type_label('hidden'), 'Hide');
    assert.equal(lib.prompt_type_meta('hidden').badge_class, 'NB-team-ai-prompt-hidden');
});

// ======================================================
// = 2. Ask AI validation & XSS-safe HTML sanitization  =
// ======================================================

test('validate_folder_ask and sanitize_ai_html neutralize XSS vectors while preserving safe markup', () => {
    const { NEWSBLUR } = search_ai_context();
    const lib = NEWSBLUR.team_search_ai;

    assert.equal(lib.validate_folder_ask({ question: '   ', days: 7 }).field, 'question');
    assert.equal(lib.validate_folder_ask({ question: 'q'.repeat(1001), days: 7 }).field, 'question');
    assert.equal(lib.validate_folder_ask({ question: 'What changed?', days: 45 }).field, 'days');

    const ok = lib.validate_folder_ask({ question: '  What  happened this week? ', folder_id: 3, days: 14 });
    assert.equal(ok.valid, true);
    assert.deepEqual(plain(ok.normalized), { question: 'What happened this week?', folder_id: '3', days: 14 });

    const dirty =
        '<p onclick="steal()" style="color:red">Summary for <strong>Competitors</strong></p>' +
        '<script>alert(1)</script>' +
        '<iframe src="https://evil.example/x"></iframe>' +
        '<svg onload="alert(2)"><circle/></svg>' +
        '<a href="javascript:alert(3)">Bad JS Link</a>' +
        '<a href="data:text/html,<script>x</script>">Bad Data Link</a>' +
        '<a href="https://newsblur.com/story/1">Good Link</a>' +
        '<img src="https://cdn.example.com/a.png" onerror="alert(4)">' +
        '<img/src/onerror=alert(document.cookie)>' +
        '<img src="https://x.invalid/a.png"onerror="alert(1)">' +
        '<a/href="javascript:alert(1)">x</a>' +
        '<a href="&#106;avascript:alert(5)">Encoded JS Link</a>';
    const clean = lib.sanitize_ai_html(dirty);

    assert.doesNotMatch(clean, /<script/i);
    assert.doesNotMatch(clean, /<iframe/i);
    assert.doesNotMatch(clean, /<svg/i);
    assert.doesNotMatch(clean, /\bonclick\b/i);
    assert.doesNotMatch(clean, /\bonerror\b/i);
    assert.doesNotMatch(clean, /\bonload\b/i);
    assert.doesNotMatch(clean, /\bstyle=/i);
    assert.doesNotMatch(clean, /javascript:/i);
    assert.doesNotMatch(clean, /data:text\/html/i);
    assert.doesNotMatch(clean, /document\.cookie/i);
    assert.doesNotMatch(clean, /alert\(/i);
    assert.match(clean, /<strong>Competitors<\/strong>/);
    assert.match(clean, /href="https:\/\/newsblur\.com\/story\/1" target="_blank" rel="noopener noreferrer"/);
    assert.match(clean, /src="https:\/\/cdn\.example\.com\/a\.png"/);

    // Explicitly verify each of the three slash/quote-separator XSS bypass payloads on their own.
    assert.equal(lib.sanitize_ai_html('<img/src/onerror=alert(document.cookie)>'), '');
    assert.equal(
        lib.sanitize_ai_html('<img src="https://x.invalid/a.png"onerror="alert(1)">'),
        '<img src="https://x.invalid/a.png">'
    );
    assert.equal(lib.sanitize_ai_html('<a/href="javascript:alert(1)">x</a>'), '<a>x</a>');
});

test('sanitize_ai_html DOMParser allowlist path strips event handlers, disallowed tags, and non-http URLs', () => {
    const dom_text = value => ({ nodeType: 3, nodeValue: value });
    const dom_el = (tagName, attrs, childNodes) => ({
        nodeType: 1,
        tagName: tagName.toUpperCase(),
        childNodes: childNodes || [],
        getAttribute(name) {
            return Object.prototype.hasOwnProperty.call(attrs || {}, name) ? attrs[name] : null;
        },
    });
    const dom_context = vm.createContext({
        NEWSBLUR: {},
        DOMParser: function () {
            this.parseFromString = () => ({
                body: dom_el('body', {}, [
                    dom_el('p', { onclick: 'alert(1)', style: 'color:red' }, [
                        dom_text('Hello '),
                        dom_el('strong', {}, [dom_text('Team')]),
                    ]),
                    dom_el('script', {}, [dom_text('alert(document.cookie)')]),
                    dom_el('img', { src: '', onerror: 'alert(document.cookie)' }, []),
                    dom_el('img', { src: 'https://x.invalid/a.png', onerror: 'alert(1)' }, []),
                    dom_el('a', { href: 'javascript:alert(1)' }, [dom_text('x')]),
                    dom_el('a', { href: 'https://newsblur.com/story/2' }, [dom_text('Safe')]),
                ]),
            });
        },
    });
    vm.runInContext(read('media/js/newsblur/common/team_search_ai.js'), dom_context);
    const out = dom_context.NEWSBLUR.team_search_ai.sanitize_ai_html('ignored-by-mock');
    assert.equal(
        out,
        '<p>Hello <strong>Team</strong></p>' +
        '<img src="https://x.invalid/a.png">' +
        '<a>x</a>' +
        '<a href="https://newsblur.com/story/2" target="_blank" rel="noopener noreferrer">Safe</a>'
    );
});

// ======================================================
// = 3. Languages, Saved Searches & Entity Trackers     =
// ======================================================

test('translation languages, saved searches, highlight splitting, and entity alias parser enforce server rules', () => {
    const { NEWSBLUR } = search_ai_context();
    const lib = NEWSBLUR.team_search_ai;

    assert.equal(lib.supported_languages().length, 20);
    assert.equal(lib.language_name('zh-Hans'), 'Chinese (Simplified)');
    assert.equal(lib.validate_translation_request({ story_hash: '', target_language: 'es' }).field, 'story_hash');
    assert.equal(lib.validate_translation_request({ story_hash: '301:abc', target_language: 'xx' }).field, 'target_language');
    assert.equal(lib.validate_translation_request({ story_hash: '301:abc', target_language: 'ja', force: true }).normalized.force, true);

    assert.equal(lib.validate_saved_search({ name: '', query: 'pricing' }).field, 'name');
    assert.equal(lib.validate_saved_search({ name: 'Alerts', query: '   ' }).field, 'query');
    const ss = lib.validate_saved_search({ name: '  Pricing Moves ', query: ' "tier change" acme ', folder_id: 3, pinned: true });
    assert.equal(ss.valid, true);
    assert.deepEqual(plain(ss.normalized), {
        name: 'Pricing Moves',
        query: '"tier change" acme',
        folder_id: '3',
        include_transcripts: true,
        pinned: true,
    });

    const parts = plain(lib.highlight_query_parts('Acme announced a tier change in Q4.', '"tier change" acme'));
    assert.deepEqual(parts, [
        { text: 'Acme', match: true },
        { text: ' announced a ', match: false },
        { text: 'tier change', match: true },
        { text: ' in Q4.', match: false },
    ]);

    // Entity alias parser: splits comma/semicolon/newline, dedupes case-insensitively, caps at 20.
    const aliases = lib.parse_entity_aliases('AAPL, Apple Inc;\naapl\n  Cupertino , AAPL');
    assert.deepEqual(plain(aliases), ['AAPL', 'Apple Inc', 'Cupertino']);

    const many_aliases = Array.from({ length: 30 }, (_, i) => `Alias ${i + 1}`).join(', ');
    assert.equal(lib.parse_entity_aliases(many_aliases).length, 20);

    assert.equal(lib.validate_entity_tracker({ name: '', kind: 'company' }).field, 'name');
    assert.equal(lib.validate_entity_tracker({ name: 'Acme', kind: 'brand' }).field, 'kind');
    assert.equal(lib.validate_entity_tracker({ name: 'Acme', kind: 'company', notes: 'n'.repeat(1001) }).field, 'notes');
    const tr = lib.validate_entity_tracker({ name: '  Jane  Doe ', kind: 'person', aliases: 'J. Doe\nJane D.', folder_id: 3 });
    assert.equal(tr.valid, true);
    assert.deepEqual(plain(tr.normalized.aliases), ['J. Doe', 'Jane D.']);
    assert.equal(tr.normalized.aliases_text, 'J. Doe, Jane D.');
});

// ======================================================
// = 4. Usage formatters & BYOK key validation          =
// ======================================================

test('pooled usage formatters and BYOK write-only validation work cleanly', () => {
    const { NEWSBLUR } = search_ai_context();
    const lib = NEWSBLUR.team_search_ai;

    assert.equal(lib.format_duration(0), '0m');
    assert.equal(lib.format_duration(-45), '0m');
    assert.equal(lib.format_duration(1500), '25m');
    assert.equal(lib.format_duration(9000), '2h 30m');
    assert.equal(lib.format_duration(36000), '10h 0m');

    assert.equal(lib.format_usd(0), '$0.00');
    assert.equal(lib.format_usd(0.0042), '$0.0042');
    assert.equal(lib.format_usd(1.42), '$1.42');

    assert.equal(lib.format_tokens(0), '0');
    assert.equal(lib.format_tokens(850), '850');
    assert.equal(lib.format_tokens(1500), '1.5K');
    assert.equal(lib.format_tokens(185400), '185K');
    assert.equal(lib.format_tokens(1250000), '1.25M');

    assert.equal(lib.format_pct(0), '0%');
    assert.equal(lib.format_pct(25.0), '25%');
    assert.equal(lib.format_pct(62.5), '62.5%');
    assert.equal(lib.usage_feature_label('team_ask'), 'Folder Ask AI');
    assert.equal(lib.usage_feature_label('team_translate'), 'Story translation');

    // BYOK rules
    assert.equal(lib.provider_list().length, 4);
    assert.equal(lib.mask_key_hint('short'), '••••');
    assert.equal(lib.mask_key_hint('sk-ant-api03-123456789a4f'), 'sk-ant...9a4f');
    assert.match(lib.byok_privacy_notice(), /write-only/i);

    assert.equal(lib.validate_ai_key({ provider: 'unknown', api_key: 'sk-123456789012' }).field, 'provider');
    assert.equal(lib.validate_ai_key({ provider: 'anthropic', api_key: '' }, null).field, 'api_key');
    assert.equal(lib.validate_ai_key({ provider: 'anthropic', api_key: 'short' }, null).field, 'api_key');
    assert.equal(lib.validate_ai_key({ provider: 'openai', api_key: 'sk-has space 12345' }, null).field, 'api_key');

    // Updating an existing key without replacing the secret is valid.
    const update_ok = lib.validate_ai_key({ provider: 'anthropic', api_key: '', label: 'Prod', enabled: true, is_default: true }, { id: 51 });
    assert.equal(update_ok.valid, true);
    assert.equal(update_ok.prefix_warning, null);

    // Non-matching prefix yields a non-blocking warning while matching prefix yields none.
    const mismatch = lib.validate_ai_key({ provider: 'anthropic', api_key: 'custom-enterprise-key-12345' }, null);
    assert.equal(mismatch.valid, true);
    assert.match(mismatch.prefix_warning, /sk-ant-/);

    const exact = lib.validate_ai_key({ provider: 'google', api_key: 'AIzaSyD1234567890abcdef' }, null);
    assert.equal(exact.valid, true);
    assert.equal(exact.prefix_warning, null);
});

// =========================================================================
// = 5. Flat-team UI integration: Search, Saved Searches, Ask AI, Trackers =
// =========================================================================

test('flat-team member uses Search & AI tab: Archive Search, Saved Searches, Ask AI, and Entity Trackers', () => {
    const { dialog, requests } = make_dialog({ user_id: 25 }); // regular member (priya)

    assert.ok(dialog.visible_tabs().some(tab => tab.name === 'search_ai'));

    const tab = element('div', {}, dialog.make_search_ai_tab());
    assert.match(tab.find('NB-team-ai-archive-privacy')[0].text(), /Personal private subscriptions are never searched/i);
    assert.match(tab.find('NB-team-ai-byok-privacy')[0].text(), /write-only/i);
    assert.equal(tab.find('NB-team-ai-saved-pill').length, 1);
    assert.equal(tab.find('NB-team-ai-tracker-row').length, 2);
    assert.equal(tab.find('NB-team-ai-prompt-row').length, 1);
    assert.equal(tab.find('NB-team-ai-byok-card').length, 4);

    // Ask AI answer card sanitizes HTML on render and displays BYOK badge.
    const answer_body = tab.find('NB-team-ai-answer-body')[0];
    assert.doesNotMatch(answer_body.html(), /<script/i);
    assert.match(answer_body.html(), /<strong>Acme<\/strong>/);
    assert.ok(tab.find('NB-team-ai-byok-badge').length >= 1);

    // 1. Archive search + Saved Searches (run, save, pin toggle, delete).
    dialog.search_ai_view.search_query = 'enterprise pricing';
    dialog.search_ai_view.search_folder_id = '3';
    dialog.search_ai_view.search_days = '30';
    dialog.run_archive_search();
    assert.equal(requests[0].url, '/team/search');
    assert.deepEqual(requests[0].data, {
        team_id: 7,
        q: 'enterprise pricing',
        folder_id: '3',
        days: '30',
        include_transcripts: 1,
    });
    requests[0].callback({
        code: 1,
        query: 'enterprise pricing',
        folder_id: 3,
        stories: [
            {
                story_hash: '301:xyz',
                feed_id: 301,
                feed_title: 'TechWire',
                title: 'New Enterprise Pricing Announced',
                permalink: 'https://techwire.example.com/pricing',
                author: 'Sam',
                snippet: 'Details on the new enterprise pricing model for teams.',
                published_at: 1765123200,
            },
        ],
        transcripts: [
            {
                id: 91,
                story_hash: '301:ep1',
                story_title: 'Earnings Call',
                feed_title: 'SaaS Pod',
                snippet: 'We updated enterprise pricing in Q4.',
                matched_timestamp: '04:12',
                duration_label: '32:00',
            },
        ],
        total_stories: 1,
        total_transcripts: 1,
    });
    const archive_group = dialog.make_search_ai_archive_group(true);
    assert.equal(archive_group.find('NB-team-ai-story-result').length, 1);
    assert.equal(archive_group.find('NB-team-ai-transcript-result').length, 1);
    assert.ok(archive_group.find('NB-team-ai-mark').length >= 2);
    assert.equal(archive_group.find('NB-team-ai-result-translate')[0].attrs['data-story-hash'], '301:xyz');

    dialog.search_ai_view.save_search_open = true;
    dialog.search_ai_view.save_search_draft = { name: 'Enterprise Watch', query: 'enterprise pricing', folder_id: '3', include_transcripts: true, pinned: true };
    dialog.save_saved_search();
    assert.equal(requests[1].url, '/team/saved_searches/save');
    assert.deepEqual(requests[1].data, {
        team_id: 7,
        name: 'Enterprise Watch',
        query: 'enterprise pricing',
        folder_id: '3',
        include_transcripts: 1,
        pinned: 1,
    });
    requests[1].callback({ code: 1, saved_searches: dialog.team_search_ai.saved_searches });
    assert.equal(dialog.search_ai_view.save_search_open, false);

    dialog.toggle_pin_saved_search(dialog.team_search_ai.saved_searches[0]);
    assert.equal(requests[2].url, '/team/saved_searches/save');
    assert.equal(requests[2].data.search_id, 201);
    assert.equal(requests[2].data.pinned, 0);
    requests[2].callback({ code: 1, saved_searches: dialog.team_search_ai.saved_searches });

    dialog.delete_saved_search(201);
    assert.equal(requests[3].url, '/team/saved_searches/delete');
    assert.deepEqual(requests[3].data, { team_id: 7, search_id: 201 });
    requests[3].callback({ code: 1, saved_searches: [] });
    assert.equal(dialog.team_search_ai.saved_searches.length, 0);

    // 2. Ask AI across a team folder (run + delete).
    dialog.search_ai_view.ask_folder_id = '3';
    dialog.search_ai_view.ask_days = 14;
    dialog.search_ai_view.ask_question = 'What launched in Competitors?';
    dialog.run_folder_ask();
    assert.equal(requests[4].url, '/team/ai/ask/run');
    assert.deepEqual(requests[4].data, {
        team_id: 7,
        question: 'What launched in Competitors?',
        days: 14,
        folder_id: '3',
    });
    requests[4].callback({
        code: 1,
        ask: {
            id: 102,
            folder_id: 3,
            folder_title: 'Competitors',
            question: 'What launched in Competitors?',
            days: 14,
            answer_html: '<p>Two launches this fortnight.</p>',
            answer_text: 'Two launches this fortnight.',
            citations: [],
            story_count: 5,
            model: 'claude-haiku-4-5',
            used_byok: true,
            asked_by: 'priya',
            created_at: 1765123200,
        },
        history: dialog.team_search_ai.ask_history,
    });
    assert.equal(dialog.search_ai_view.ask_question, '');
    assert.equal(dialog.team_search_ai.latest_ask.id, 102);

    dialog.delete_folder_ask(101);
    assert.equal(requests[5].url, '/team/ai/ask/delete');
    assert.deepEqual(requests[5].data, { team_id: 7, ask_id: 101 });
    requests[5].callback({ code: 1, history: [] });

    // 3. Entity Trackers: filter by kind, create/edit, view matches drawer, delete.
    dialog.search_ai_view.tracker_kind_filter = 'company';
    const filtered_group = dialog.make_search_ai_trackers_group(true);
    assert.equal(filtered_group.find('NB-team-ai-tracker-row').length, 1);

    dialog.open_tracker_editor(null);
    dialog.search_ai_view.tracker_editor.name = 'Globex';
    dialog.search_ai_view.tracker_editor.kind = 'company';
    dialog.search_ai_view.tracker_editor.aliases = 'GLBX, Globex Labs';
    dialog.search_ai_view.tracker_editor.folder_id = '3';
    dialog.save_entity_tracker();
    assert.equal(requests[6].url, '/team/trackers/save');
    assert.equal(requests[6].data.aliases, 'GLBX, Globex Labs');
    requests[6].callback({ code: 1, trackers: dialog.team_search_ai.trackers });
    assert.equal(dialog.search_ai_view.tracker_editor, null);

    dialog.load_tracker_matches(301, 30);
    assert.equal(requests[7].url, '/team/trackers/matches');
    assert.deepEqual(requests[7].data, { team_id: 7, tracker_id: 301, days: 30 });
    requests[7].callback({
        code: 1,
        tracker: dialog.team_search_ai.trackers[0],
        days: 30,
        match_count: 1,
        matches: [
            {
                story_hash: '301:m1',
                feed_id: 301,
                feed_title: 'TechWire',
                title: 'ACME quarterly earnings',
                permalink: 'https://techwire.example.com/m1',
                matched_term: 'ACME',
                snippet: 'ACME beat estimates in enterprise renewals.',
                published_at: 1765123200,
            },
        ],
    });
    const drawer_group = dialog.make_search_ai_trackers_group(true);
    assert.equal(drawer_group.find('NB-team-ai-matches-drawer').length, 1);
    assert.equal(drawer_group.find('NB-team-ai-matched-term')[0].text(), 'ACME');

    dialog.delete_entity_tracker(301);
    assert.equal(requests[8].url, '/team/trackers/delete');
    assert.deepEqual(requests[8].data, { team_id: 7, tracker_id: 301 });
    requests[8].callback({ code: 1, trackers: [dialog.team_search_ai.trackers[1]] });
    assert.equal(dialog.team_search_ai.tracker_matches_id, null);
});

// =========================================================================
// = 6. Prompt Filters, Translation, Pooled Usage & Write-Only BYOK Keys   =
// =========================================================================

test('Prompt Filters, Team Story Translation, Pooled AI & Listen Usage, and write-only BYOK Keys work end-to-end', () => {
    const { dialog, requests } = make_dialog({ user_id: 25 });

    // 4. Shared AI Prompt Filters (save + delete).
    dialog.search_ai_view.prompt_folder_id = '4';
    dialog.search_ai_view.prompt_type = 'hidden';
    dialog.search_ai_view.prompt_text = 'Sponsored press releases';
    dialog.search_ai_view.prompt_include_images = true;
    dialog.save_ai_prompt_filter();
    assert.equal(requests[0].url, '/team/ai/prompts/save');
    assert.deepEqual(requests[0].data, {
        team_id: 7,
        folder_id: 4,
        prompt: 'Sponsored press releases',
        classifier_type: 'hidden',
        include_images: 1,
    });
    requests[0].callback({ code: 1, filters: dialog.team_search_ai.prompts });
    assert.equal(dialog.search_ai_view.prompt_text, '');

    dialog.delete_ai_prompt_filter('65f1a2b3c4d5e6f7a8b9c0d1');
    assert.equal(requests[1].url, '/team/ai/prompts/delete');
    assert.deepEqual(requests[1].data, { team_id: 7, filter_id: '65f1a2b3c4d5e6f7a8b9c0d1' });
    requests[1].callback({ code: 1, filters: [] });

    // 5. Team Story Translation (pick story -> translate cached vs fresh -> re-translate force=1).
    dialog.pick_story_for_translation('301:abc', 'Acme Launches Enterprise Plan', 301);
    assert.equal(requests[2].url, '/team/ai/translate');
    assert.deepEqual(requests[2].data, { team_id: 7, story_hash: '301:abc' });
    requests[2].callback({ code: 1, languages: dialog.team_search_ai.languages, translations: [] });

    dialog.search_ai_view.translate_language = 'es';
    dialog.run_story_translation(false);
    assert.equal(requests[3].url, '/team/ai/translate/run');
    assert.deepEqual(requests[3].data, {
        team_id: 7,
        story_hash: '301:abc',
        target_language: 'es',
        feed_id: '301',
        force: 0,
    });
    requests[3].callback({
        code: 1,
        cached: true,
        translation: {
            id: 401,
            story_hash: '301:abc',
            feed_id: 301,
            target_language: 'es',
            target_language_name: 'Spanish',
            source_language: 'en',
            translated_title: 'Acme lanza plan empresarial',
            translated_html: '<p>Detalles del plan.<img src="javascript:alert(1)"/></p>',
            model: 'claude-haiku-4-5',
            used_byok: true,
            translated_by: 'maya',
            created_at: 1765123200,
        },
    });
    const tr_group = dialog.make_search_ai_translate_group(true);
    assert.equal(tr_group.find('NB-team-ai-cache-hit')[0].text(), 'Team cache');
    assert.doesNotMatch(tr_group.find('NB-team-ai-translation-body')[0].html(), /javascript:/i);

    dialog.run_story_translation(true);
    assert.equal(requests[4].url, '/team/ai/translate/run');
    assert.equal(requests[4].data.force, 1);
    requests[4].callback({ code: 1, cached: false, translation: dialog.team_search_ai.active_translation });
    const tr_fresh = dialog.make_search_ai_translate_group(true);
    assert.equal(tr_fresh.find('NB-team-ai-cache-fresh')[0].text(), 'Freshly translated');

    // 6. Pooled AI & Listen Usage Breakdown (render + change period to 90 days).
    const usage_group = dialog.make_search_ai_usage_group();
    assert.equal(usage_group.find('NB-team-ai-kpi-card').length, 6);
    assert.equal(usage_group.find('NB-team-ai-usage-member-row').length, 2);
    assert.equal(usage_group.find('NB-team-ai-listen-member-row').length, 2);
    assert.equal(usage_group.find('NB-team-ai-listen-bar')[0].attrs['aria-valuenow'], '25');

    dialog.load_usage_breakdown(90);
    assert.equal(requests[5].url, '/team/usage');
    assert.deepEqual(requests[5].data, { team_id: 7, days: 90 });
    requests[5].callback({ code: 1, usage: Object.assign({}, SAMPLE_USAGE, { days: 90 }) });
    assert.equal(dialog.team_search_ai.usage_days, 90);

    // 7. Bring Your Own AI Key (BYOK): add key, verify secret cleared from memory, test key, toggle, delete.
    dialog.open_byok_editor('openai');
    dialog.search_ai_view.key_editor.api_key = 'sk-proj-testkey1234567890';
    dialog.search_ai_view.key_editor.label = 'OpenAI Team Key';
    dialog.search_ai_view.key_editor.enabled = true;
    dialog.search_ai_view.key_editor.is_default = false;
    dialog.save_byok_key();
    assert.equal(requests[6].url, '/team/ai/keys/save');
    assert.deepEqual(requests[6].data, {
        team_id: 7,
        provider: 'openai',
        api_key: 'sk-proj-testkey1234567890',
        label: 'OpenAI Team Key',
        enabled: 1,
        is_default: 0,
    });
    requests[6].callback({ code: 1, ai_keys: SAMPLE_AI_KEYS });
    // Write-only hygiene: key_editor (and plaintext key) is purged immediately after save.
    assert.equal(dialog.search_ai_view.key_editor, null);

    // Unsaved BYOK key draft is also purged when leaving the Search & AI tab.
    dialog.open_byok_editor('google');
    dialog.search_ai_view.key_editor.api_key = 'AIzaSyUnsavedSecretKey12345';
    dialog.switch_to_tab('members');
    assert.equal(dialog.search_ai_view.key_editor, null);

    dialog.test_byok_key('anthropic');
    assert.equal(requests[7].url, '/team/ai/keys/test');
    assert.deepEqual(requests[7].data, { team_id: 7, provider: 'anthropic' });
    requests[7].callback({ code: 1, key: SAMPLE_AI_KEYS.keys[0], ai_keys: SAMPLE_AI_KEYS });
    assert.match(dialog.search_ai_view.key_notice, /Anthropic key verified/i);

    dialog.toggle_byok_key('anthropic', { enabled: false });
    assert.equal(requests[8].url, '/team/ai/keys/save');
    assert.equal(requests[8].data.api_key, '');
    assert.equal(requests[8].data.enabled, 0);
    requests[8].callback({ code: 1, ai_keys: SAMPLE_AI_KEYS });

    dialog.delete_byok_key('anthropic');
    assert.equal(requests[9].url, '/team/ai/keys/delete');
    assert.deepEqual(requests[9].data, { team_id: 7, provider: 'anthropic' });
    requests[9].callback({ code: 1, ai_keys: Object.assign({}, SAMPLE_AI_KEYS, { keys: [] }) });
    assert.equal(dialog.team_search_ai.ai_keys.keys.length, 0);
});

// =========================================================================
// = 7. Lapsed team read-only state & Step 22 activity log entries         =
// =========================================================================

test('lapsed team disables all Search & AI mutations and Step 22 activity sentences format cleanly', () => {
    const lapsed = make_dialog({ status: 'lapsed' });
    const tab = element('div', {}, lapsed.dialog.make_search_ai_tab());

    assert.equal(tab.find('NB-team-ai-save-search-toggle')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-saved-pin')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-saved-delete')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-ask-submit')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-ask-delete')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-tracker-add')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-tracker-edit')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-tracker-delete')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-prompt-add')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-prompt-delete')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-translate-run')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-key-test')[0].attrs.disabled, true);
    assert.equal(tab.find('NB-team-ai-key-edit').every(btn => btn.attrs.disabled === true), true);
    assert.equal(tab.find('NB-team-ai-key-remove')[0].attrs.disabled, true);

    // Every Step 22 activity action formats cleanly with expected actor and details.
    const act = (action, details) => {
        const res = lapsed.context.NEWSBLUR.ReaderTeam.activity_message(
            { action, actor: 'priya', details: details || {} },
            MEMBERS,
            'member'
        );
        return interpolate(res.message, res.values);
    };
    assert.equal(act('ai_prompt_filter_saved', { classifier_type: 'focus', folder_title: 'Competitors' }),
        'priya added an AI focus filter on Competitors');
    assert.equal(act('ai_prompt_filter_saved', { classifier_type: 'hidden', folder_title: 'Competitors' }),
        'priya added an AI hide filter on Competitors');
    assert.equal(act('ai_prompt_filter_deleted', { folder_title: 'Competitors' }),
        'priya removed an AI prompt filter from Competitors');
    assert.equal(act('team_folder_asked', { folder_title: 'Competitors' }),
        'priya asked AI about Competitors');
    assert.equal(act('story_translated', { story_title: 'Acme Launches Plan', target_language_name: 'Spanish' }),
        'priya translated Acme Launches Plan to Spanish');
    assert.equal(act('saved_search_created', { name: 'Pricing Changes' }),
        'priya saved the team search Pricing Changes');
    assert.equal(act('saved_search_changed', { name: 'Pricing Changes' }),
        'priya updated the team search Pricing Changes');
    assert.equal(act('saved_search_deleted', { name: 'Pricing Changes' }),
        'priya removed the team search Pricing Changes');
    assert.equal(act('entity_tracker_created', { name: 'Acme Corp' }),
        'priya started tracking Acme Corp');
    assert.equal(act('entity_tracker_changed', { name: 'Acme Corp' }),
        'priya updated tracker Acme Corp');
    assert.equal(act('entity_tracker_deleted', { name: 'Acme Corp' }),
        'priya stopped tracking Acme Corp');
    assert.equal(act('ai_key_saved', { provider_name: 'Anthropic' }),
        'priya saved a custom Anthropic AI key');
    assert.equal(act('ai_key_removed', { provider_name: 'Anthropic' }),
        'priya removed the custom Anthropic AI key');
});

// =========================================================================
// = 8. TeamStoryView inline Translate for team popover & banner           =
// =========================================================================

test('TeamStoryView renders compact Translate button, popover, and sanitized team-cached translation banner', () => {
    const context = search_ai_context(25);
    const requests = [];
    const asset_model = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        team_former_readers: {},
        team_presence: {},
        team_root: () => ({ team_id: 7, team_name: 'Harbor Dispatch', role: 'member', members: MEMBERS }),
        is_team_site: () => true,
        team_site_viewers: () => MEMBERS,
        team_folder_for_site: () => ({ id: 3, path: ['Competitors'], read_mode: 'shared' }),
        make_request(url, data, callback, error_callback) {
            requests.push({ url, data: plain(data), callback, error_callback });
        },
    });
    context.NEWSBLUR.assets = asset_model;
    context.NEWSBLUR.Views.Folder = { make_face: () => element('span', { className: 'NB-team-face' }) };
    context.document.createTextNode = text => String(text);
    vm.runInContext(read('media/js/newsblur/common/team_feed_list.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_story_state.js'), context);
    vm.runInContext(read('media/js/newsblur/views/team_story_view.js'), context);

    const story_attrs = { story_hash: '301:abc', story_feed_id: 301, team_story: {} };
    const story_model = { get: key => story_attrs[key], set: (k, v) => { story_attrs[k] = v; } };
    const view = Object.assign(Object.create(context.NEWSBLUR.Views.TeamStoryView.prototype), {
        cid: 'v1',
        model: story_model,
        $el: element('div'),
        open_pop: 'translate',
        translate_loading: false,
        translate_languages: null,
        translate_cached: [{ target_language: 'fr', target_language_name: 'French' }],
        active_translation: null,
        active_translation_cached: false,
        render() {},
    });

    const bar = view.render_bar();
    assert.equal(bar.find('NB-team-bar-translate').length, 1);
    assert.equal(bar.find('NB-team-pop-translate').length, 1);
    assert.equal(bar.find('NB-team-translate-lang-item').length, 20);
    assert.equal(bar.find('NB-team-translate-cached-pill').length, 1);

    // Trigger translation via popover pick and verify sanitized banner renders.
    const prev_dollar = context.$;
    context.$ = Object.assign(() => ({ attr: name => (name === 'data-lang' ? 'fr' : undefined) }), prev_dollar);
    view.press_translate_pick({ preventDefault() {}, currentTarget: {} });
    context.$ = prev_dollar;

    assert.equal(requests.length, 1);
    assert.equal(requests[0].url, '/team/ai/translate/run');
    assert.deepEqual(requests[0].data, {
        team_id: 7,
        story_hash: '301:abc',
        target_language: 'fr',
        feed_id: 301,
    });
    requests[0].callback({
        code: 1,
        cached: true,
        translation: {
            story_hash: '301:abc',
            target_language: 'fr',
            target_language_name: 'French',
            translated_title: 'Plan entreprise Acme',
            translated_html: '<p>Texte traduit.<script>evil()</script></p>',
        },
    });
    const banner = view.render_translation_box();
    assert.ok(banner);
    assert.match(banner.find('NB-team-translate-cached-pill')[0].text(), /French · Team cache/);
    assert.doesNotMatch(banner.find('NB-team-story-translation-body')[0].html(), /<script/i);
    assert.match(banner.find('NB-team-story-translation-body')[0].html(), /Texte traduit\./);
});
