'use strict';
// utils/test_realtime_reconnect.cjs: reproduces and verifies web reader.js WebSocket reconnect on return
// and open-list catch-up for the New Stories pill across Unread, Focus, and All views.

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const reader_src = fs.readFileSync('media/js/newsblur/reader/reader.js', 'utf8');

function extract_method(name) {
    const marker = new RegExp(`\\n\\s{8}${name}:\\s*function\\s*\\([^)]*\\)\\s*\\{`);
    const match = marker.exec(reader_src);
    if (!match) return null;
    const start = match.index + 1;
    const brace_start = reader_src.indexOf('{', start);
    let depth = 0;
    let in_str = null;
    let escaped = false;
    let in_line_comment = false;
    let in_block_comment = false;
    for (let i = brace_start; i < reader_src.length; i++) {
        const ch = reader_src[i];
        const next = reader_src[i + 1];
        if (in_line_comment) {
            if (ch === '\n') in_line_comment = false;
            continue;
        }
        if (in_block_comment) {
            if (ch === '*' && next === '/') { in_block_comment = false; i++; }
            continue;
        }
        if (in_str) {
            if (escaped) { escaped = false; continue; }
            if (ch === '\\') { escaped = true; continue; }
            if (ch === in_str) in_str = null;
            continue;
        }
        if (ch === '/' && next === '/') { in_line_comment = true; i++; continue; }
        if (ch === '/' && next === '*') { in_block_comment = true; i++; continue; }
        if (ch === "'" || ch === '"' || ch === '`') { in_str = ch; continue; }
        if (ch === '{') depth++;
        else if (ch === '}') {
            depth--;
            if (depth === 0) return reader_src.slice(start, i + 1).trim();
        }
    }
    throw new Error(`Unterminated method ${name}`);
}

const underscore = {
    bind(fn, ctx, ...args) { return fn.bind(ctx, ...args); },
    each(col, fn, ctx) {
        if (!col) return;
        if (Array.isArray(col)) col.forEach((v, i) => fn.call(ctx, v, i, col));
        else Object.keys(col).forEach(k => fn.call(ctx, col[k], k, col));
    },
    map(col, fn, ctx) {
        if (!col) return [];
        if (Array.isArray(col)) return Array.from(col, (v, i) => fn.call(ctx, v, i, col));
        return Object.keys(col).map(k => fn.call(ctx, col[k], k, col));
    },
    filter(col, fn, ctx) {
        if (!col) return [];
        if (Array.isArray(col)) {
            const out = [];
            col.forEach((v, i) => { if (fn.call(ctx, v, i, col)) out.push(v); });
            return out;
        }
        return Object.keys(col).filter(k => fn.call(ctx, col[k], k, col)).map(k => col[k]);
    },
    values(obj) { return obj ? Object.values(obj) : []; },
    keys(obj) { return obj ? Object.keys(obj) : []; },
    size(col) { return !col ? 0 : (Array.isArray(col) ? col.length : Object.keys(col).length); },
    isEmpty(col) { return underscore.size(col) === 0; },
    has(obj, key) { return obj != null && Object.prototype.hasOwnProperty.call(obj, key); },
    sortBy(arr, fn) { return arr.slice().sort((a, b) => fn(a) - fn(b)); },
    delay(fn) { return setTimeout(fn, 0); },
    isNumber(v) { return typeof v === 'number'; },
    string: {
        startsWith(str, prefix) { return String(str || '').startsWith(prefix); },
    },
};

function make_emitter() {
    const map = {};
    const any_handlers = [];
    return {
        on(ev, fn) { (map[ev] = map[ev] || []).push(fn); return this; },
        off(ev, fn) {
            if (!map[ev]) return this;
            map[ev] = fn ? map[ev].filter(h => h !== fn) : [];
            return this;
        },
        onAny(fn) { any_handlers.push(fn); return this; },
        removeAllListeners(ev) { if (ev) delete map[ev]; return this; },
        emit_local(ev, ...args) {
            (map[ev] || []).slice().forEach(fn => fn(...args));
            if (ev !== 'connect' && ev !== 'disconnect' && ev !== 'error' && ev !== 'connect_error' && ev !== 'connect_timeout') {
                any_handlers.slice().forEach(fn => fn(ev, ...args));
            }
        },
        listener_count(ev) { return (map[ev] || []).length; },
    };
}

function make_harness(opts = {}) {
    let now_ms = opts.start_ms || 1_700_000_000_000;
    const prefs = Object.assign({ realtime_new_stories: true, infrequent_stories_per_month: 30 }, opts.prefs || {});
    const view_settings = Object.assign({ order: 'newest', read_filter: 'unread' }, opts.view_settings || {});
    const feeds_by_id = {};
    (opts.feeds || [{ id: '12', active: true, num_subscribers: 50 }, { id: '34', active: true, num_subscribers: 10 }]).forEach(f => {
        feeds_by_id[String(f.id)] = { get: k => f[k] };
    });

    const listed = (opts.listed || []).map(s => ({ get: k => s[k], attributes: s }));
    const pill_calls = [];
    const requests = [];
    const timeouts = [];
    const intervals = [];

    const engine = make_emitter();
    const manager = make_emitter();
    manager.engine = engine;
    const socket = make_emitter();
    socket.io = manager;
    socket.connected = false;
    socket.connect_calls = 0;
    socket.disconnect_calls = 0;
    socket.emitted = [];
    socket.emit = (ev, ...args) => { socket.emitted.push([ev, args]); };
    socket.connect = () => {
        socket.connect_calls += 1;
        if (opts.auto_connect !== false) {
            socket.connected = true;
            socket.emit_local('connect');
        }
        return socket;
    };
    socket.disconnect = () => {
        socket.disconnect_calls += 1;
        const was = socket.connected;
        socket.connected = false;
        if (was) socket.emit_local('disconnect', 'io client disconnect');
        return socket;
    };

    const jq_stub = () => ({
        attr() { return this; },
        removeClass() { return this; },
        addClass() { return this; },
    });

    const doc_listeners = {};
    const win_listeners = {};
    const FakeDate = class extends Date {
        constructor(...args) { super(...(args.length ? args : [now_ms])); }
        static now() { return now_ms; }
    };

    const context = {
        _: underscore,
        $: jq_stub,
        Date: FakeDate,
        Math: Object.assign(Object.create(Math), { random: () => 0 }),
        console,
        gettext: s => s,
        ngettext: (a, b, n) => (n === 1 ? a : b),
        interpolate: s => s,
        document: {
            visibilityState: 'visible',
            addEventListener(ev, fn) { (doc_listeners[ev] = doc_listeners[ev] || []).push(fn); },
        },
        window: {
            location: { protocol: 'https:', hostname: 'www.newsblur.com', host: 'www.newsblur.com', port: '' },
            addEventListener(ev, fn) { (win_listeners[ev] = win_listeners[ev] || []).push(fn); },
        },
        io: {
            connect() {
                socket.connect_calls += 1;
                return socket;
            },
        },
        setTimeout(fn, ms) {
            const id = timeouts.length + 1;
            timeouts.push({ id, fn, ms, at: now_ms + (ms || 0), cleared: false, ran: false });
            return id;
        },
        clearTimeout(id) {
            const t = timeouts.find(x => x.id === id);
            if (t) t.cleared = true;
        },
        setInterval(fn, ms) {
            const id = intervals.length + 1;
            intervals.push({ id, fn, ms });
            return id;
        },
        clearInterval() {},
        NEWSBLUR: {
            log() {},
            Globals: { is_anonymous: false, is_premium: opts.is_premium !== false, username: 'samuel' },
            app: {
                new_stories_indicator: {
                    show(count, at_bottom) { pill_calls.push({ type: 'show', count, at_bottom }); },
                    hide() { pill_calls.push({ type: 'hide' }); },
                },
            },
            assets: {
                preference: k => prefs[k],
                get_feed: id => feeds_by_id[String(id)] || null,
                save_feed_list_counts() {},
                stories: { retry_failed_marked_read_stories() {} },
            },
            Models: {
                Story: function (attrs) {
                    this.attrs = attrs;
                    this.score = () => {
                        const intel = attrs.intelligence || {};
                        const vals = [intel.feed || 0, intel.author || 0, intel.tags || 0, intel.title || 0];
                        if (vals.some(v => v < 0)) return -1;
                        if (vals.some(v => v > 0)) return 1;
                        return 0;
                    };
                },
            },
        },
    };

    const method_names = [
        'setup_socket_realtime_unread_counts',
        'ensure_socket_connected_on_return',
        'realtime_new_story_list',
        'clear_realtime_new_stories',
        'handle_realtime_new_story',
        'realtime_new_story_ranks_ahead',
        'rank_realtime_new_stories',
        'realtime_new_story_places',
        'keep_realtime_new_story_places',
        'queue_realtime_new_story_fetch',
        'fetch_realtime_new_stories',
        'buffer_realtime_new_stories',
        'realtime_offered_new_stories',
        'realtime_visible_new_story_count',
        'show_realtime_new_stories_pill',
        'catch_up_realtime_new_stories',
        'prune_buffered_unread_stories',
        'reconcile_catch_up_unread_hashes',
        'reconcile_catch_up_all_stories',
        'handle_realtime_update',
        'handle_wakeup',
    ];
    const snippets = method_names.map(extract_method).filter(Boolean);
    const methods = vm.runInNewContext(`({ ${snippets.join(',\n')} })`, context);

    const reader = Object.assign({
        constants: {
            REALTIME_NEW_STORY_CAP: 20,
            REALTIME_NEW_STORY_FUTURE_TOLERANCE: 60 * 60,
            REALTIME_NEW_STORY_BATCH_DELAY: 1000,
            REALTIME_NEW_STORY_MS_PER_SUBSCRIBER: 2,
            REALTIME_NEW_STORY_MAX_JITTER: 10000,
            REALTIME_NEW_STORY_MAX_HASHES: 100,
            REALTIME_STALE_SOCKET_MS: 45 * 1000,
            REALTIME_CATCH_UP_COOLDOWN_MS: 30 * 1000,
            REALTIME_UNREAD_HASHES_FEED_LIMIT: 500,
            REALTIME_MAX_FEED_IDS_GET: 100,
        },
        flags: Object.assign({
            river_view: opts.river_view !== undefined ? opts.river_view : true,
            refresh_interval: 60,
        }, opts.flags || {}),
        active_feed: opts.active_feed !== undefined ? opts.active_feed : 'river:Tech',
        active_folder: {
            feed_ids_in_folder: () => Object.keys(feeds_by_id),
        },
        model: {
            view_setting: (feed, key) => view_settings[key],
            stories: {
                no_more_stories: !!opts.no_more_stories,
                get_by_story_hash: hash => listed.find(s => s.get('story_hash') === hash) || null,
                min: fn => {
                    if (!listed.length) return Infinity;
                    return listed.reduce((best, s) => (fn(s) < fn(best) ? s : best), listed[0]);
                },
                max: fn => {
                    if (!listed.length) return -Infinity;
                    return listed.reduce((best, s) => (fn(s) > fn(best) ? s : best), listed[0]);
                },
                each: fn => listed.forEach(fn),
            },
            make_request(url, data, success, error, options) {
                const req = { url, data, success, error, options };
                requests.push(req);
                if (opts.responder) opts.responder(req);
            },
        },
        get_unread_view_score: () => (opts.score !== undefined ? opts.score : 0),
        send_socket_active_feeds: () => Object.keys(feeds_by_id),
        setup_feed_refresh() {},
        apply_tipsy_titles() {},
        handle_ask_ai_start() {},
        handle_ask_ai_chunk() {},
        handle_ask_ai_complete() {},
        handle_ask_ai_error() {},
        handle_ask_ai_usage() {},
        handle_archive_assistant_start() {},
        handle_archive_assistant_chunk() {},
        handle_archive_assistant_tool_call() {},
        handle_archive_assistant_tool_result() {},
        handle_archive_assistant_complete() {},
        handle_archive_assistant_error() {},
        handle_archive_assistant_truncated() {},
        handle_webfeed_start() {},
        handle_webfeed_progress() {},
        handle_webfeed_variants() {},
        handle_webfeed_complete() {},
        handle_webfeed_error() {},
        handle_webfeed_subscribe_update() {},
        handle_reorganize_event() {},
        handle_describe_event() {},
        handle_archive_new() {},
        handle_archive_deleted() {},
        handle_archive_categories() {},
        handle_briefing_start() {},
        handle_briefing_progress() {},
        handle_briefing_complete() {},
        handle_briefing_error() {},
    }, methods);

    reader.clear_realtime_new_stories();
    return {
        reader,
        socket,
        engine,
        manager,
        requests,
        pill_calls,
        timeouts,
        intervals,
        prefs,
        view_settings,
        advance(ms) { now_ms += ms; },
        now() { return now_ms; },
        last_pill() { return pill_calls[pill_calls.length - 1] || null; },
    };
}

const tests = [];
function test(name, fn) { tests.push({ name, fn }); }

test('visibilitychange registers a return-to-visible socket check in reader.js init', () => {
    assert.match(reader_src, /visibilityState\s*===\s*'visible'[\s\S]{0,160}ensure_socket_connected_on_return/);
    assert.match(reader_src, /window\.addEventListener\(\s*'online'/);
});

test('returning with a stale connected socket forces a disconnect and immediate reconnect', () => {
    const h = make_harness({ auto_connect: false });
    assert.equal(typeof h.reader.ensure_socket_connected_on_return, 'function',
        'reader.js must define ensure_socket_connected_on_return');
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');

    // Fresh socket within pingInterval + 15s stays open.
    h.advance(20_000);
    h.engine.emit_local('packet', { type: 'ping' });
    h.advance(20_000);
    h.reader.ensure_socket_connected_on_return();
    assert.equal(h.socket.disconnect_calls, 0, 'Recent Engine.IO ping keeps socket alive');

    // After >45s without inbound frames (tab slept), returning forces a fresh reconnect.
    h.advance(50_000);
    h.reader.ensure_socket_connected_on_return();
    assert.equal(h.socket.disconnect_calls, 1, 'Stale socket is torn down on return');
    assert.equal(h.socket.connect_calls, 2, 'Reconnect is started immediately without waiting on pingTimeout');
});

test('reconnecting after a gap on an active folder catches up unread stories and prefetches before showing pill', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        listed: [
            { story_hash: '12:old1', story_feed_id: 12, story_timestamp: base_ts - 600 },
            { story_hash: '34:old2', story_feed_id: 34, story_timestamp: base_ts - 300 },
        ],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.requests.length, 0, 'Initial connect does not run catch-up');

    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(120_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');

    assert.equal(h.requests.length, 1, 'Reconnect checks unread_story_hashes for the open folder');
    assert.equal(h.requests[0].url, '/reader/unread_story_hashes');
    assert.equal(h.pill_calls.filter(c => c.type === 'show' && c.count > 0).length, 0,
        'Pill stays hidden until fetched stories are verified');

    // Server returns 1 existing, 1 older page-2 unread, and 2 genuinely new stories.
    h.requests[0].success({
        unread_feed_story_hashes: {
            '12': [['12:old1', base_ts - 600], ['12:page2', base_ts - 1200], ['12:new1', base_ts + 60]],
            '34': [['34:new2', base_ts + 90]],
        },
    });
    assert.equal(h.requests.length, 2, 'Only unseen edge candidates are fetched via river_stories');
    assert.equal(h.requests[1].url, '/reader/river_stories');
    assert.deepEqual(h.requests[1].data.h.slice().sort(), ['12:new1', '34:new2']);

    h.requests[1].success({
        stories: [
            { story_hash: '34:new2', story_feed_id: 34, story_timestamp: base_ts + 90, read_status: 0, intelligence: {} },
            { story_hash: '12:new1', story_feed_id: 12, story_timestamp: base_ts + 60, read_status: 0, intelligence: {} },
        ],
    });
    assert.deepEqual(h.last_pill(), { type: 'show', count: 2, at_bottom: false });
    assert.equal(Object.keys(h.reader.realtime_new_stories.buffered).length, 2,
        'New stories are already buffered for instant insertion on tap');
});

test('individual feed with zero new stories shows no button and skips river_stories', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        river_view: false,
        active_feed: '12',
        feeds: [{ id: '12', active: true, num_subscribers: 5 }],
        listed: [{ story_hash: '12:only', story_feed_id: 12, story_timestamp: base_ts - 200 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(90_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');

    assert.equal(h.requests.length, 1);
    h.requests[0].success({ unread_feed_story_hashes: { '12': [['12:only', base_ts - 200]] } });
    assert.equal(h.requests.length, 1, 'No river_stories fetch when nothing new arrived');
    assert.equal(h.pill_calls.filter(c => c.type === 'show' && c.count > 0).length, 0);
});

test('catch-up prunes buffered stories read elsewhere while respecting 500-hash feed cap', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        listed: [{ story_hash: '12:base', story_feed_id: 12, story_timestamp: base_ts - 10_000 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');

    const list = h.reader.realtime_new_story_list();
    h.reader.clear_realtime_new_stories(list.key);
    h.reader.realtime_new_stories.buffered['12:read_away'] = {
        story_hash: '12:read_away', story_feed_id: 12, story_timestamp: base_ts - 50, read_status: 0, intelligence: {},
    };
    h.reader.realtime_new_stories.buffered['12:still_unread'] = {
        story_hash: '12:still_unread', story_feed_id: 12, story_timestamp: base_ts - 20, read_status: 0, intelligence: {},
    };
    // Feed 34 has 500 newer unreads; buffered story older than the 500th must NOT be pruned blindly.
    h.reader.realtime_new_stories.buffered['34:below_500'] = {
        story_hash: '34:below_500', story_feed_id: 34, story_timestamp: base_ts - 5000, read_status: 0, intelligence: {},
    };
    const five_hundred = [];
    for (let i = 0; i < 500; i++) five_hundred.push([`34:f${i}`, base_ts - i]);

    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(60_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');

    h.requests[0].success({
        unread_feed_story_hashes: {
            '12': [['12:still_unread', base_ts - 20]],
            '34': five_hundred,
        },
    });
    assert.equal(h.reader.realtime_new_stories.buffered['12:read_away'], undefined, 'Read-elsewhere story pruned');
    assert.ok(h.reader.realtime_new_stories.buffered['12:still_unread'], 'Still-unread story kept');
    assert.ok(h.reader.realtime_new_stories.buffered['34:below_500'], 'Story below 500-hash window not false-pruned');
});

test('catch-up keeps buffered stories tied at the 500-hash boundary in both sort orders', () => {
    const base_ts = 1_700_000_000;

    // Newest-first: 500 hashes spanning base_ts..base_ts-499, omitting base_ts-498 while duplicating base_ts-499.
    const newest_h = make_harness({
        start_ms: base_ts * 1000,
        view_settings: { order: 'newest', read_filter: 'unread' },
        listed: [{ story_hash: '34:base', story_feed_id: 34, story_timestamp: base_ts - 10_000 }],
    });
    newest_h.reader.setup_socket_realtime_unread_counts();
    newest_h.socket.connected = true;
    newest_h.socket.emit_local('connect');
    const newest_list = newest_h.reader.realtime_new_story_list();
    newest_h.reader.clear_realtime_new_stories(newest_list.key);
    newest_h.reader.realtime_new_stories.buffered['34:tied_min'] = {
        story_hash: '34:tied_min', story_feed_id: 34, story_timestamp: base_ts - 499, read_status: 0, intelligence: {},
    };
    newest_h.reader.realtime_new_stories.buffered['34:inside_min'] = {
        story_hash: '34:inside_min', story_feed_id: 34, story_timestamp: base_ts - 498, read_status: 0, intelligence: {},
    };
    const newest_page = [];
    for (let i = 0; i < 498; i++) newest_page.push([`34:n${i}`, base_ts - i]);
    newest_page.push(['34:n498', base_ts - 499], ['34:n499', base_ts - 499]);
    assert.equal(newest_page.length, 500);
    newest_h.reader.reconcile_catch_up_unread_hashes(
        { unread_feed_story_hashes: { '34': newest_page } },
        newest_h.reader.realtime_new_stories.generation
    );
    assert.ok(newest_h.reader.realtime_new_stories.buffered['34:tied_min'], 'Newest-first: tied min_ts story stays buffered');
    assert.equal(newest_h.reader.realtime_new_stories.buffered['34:inside_min'], undefined, 'Newest-first: strictly newer omitted story pruned');

    // Oldest-first: 500 hashes spanning base_ts..base_ts+499, omitting base_ts+498 while duplicating base_ts+499.
    const oldest_h = make_harness({
        start_ms: (base_ts + 1000) * 1000,
        view_settings: { order: 'oldest', read_filter: 'unread' },
        no_more_stories: true,
        listed: [{ story_hash: '34:base', story_feed_id: 34, story_timestamp: base_ts - 10_000 }],
    });
    oldest_h.reader.setup_socket_realtime_unread_counts();
    oldest_h.socket.connected = true;
    oldest_h.socket.emit_local('connect');
    const oldest_list = oldest_h.reader.realtime_new_story_list();
    oldest_h.reader.clear_realtime_new_stories(oldest_list.key);
    oldest_h.reader.realtime_new_stories.buffered['34:tied_max'] = {
        story_hash: '34:tied_max', story_feed_id: 34, story_timestamp: base_ts + 499, read_status: 0, intelligence: {},
    };
    oldest_h.reader.realtime_new_stories.buffered['34:inside_max'] = {
        story_hash: '34:inside_max', story_feed_id: 34, story_timestamp: base_ts + 498, read_status: 0, intelligence: {},
    };
    const oldest_page = [];
    for (let i = 0; i < 498; i++) oldest_page.push([`34:o${i}`, base_ts + i]);
    oldest_page.push(['34:o498', base_ts + 499], ['34:o499', base_ts + 499]);
    assert.equal(oldest_page.length, 500);
    oldest_h.reader.reconcile_catch_up_unread_hashes(
        { unread_feed_story_hashes: { '34': oldest_page } },
        oldest_h.reader.realtime_new_stories.generation
    );
    assert.ok(oldest_h.reader.realtime_new_stories.buffered['34:tied_max'], 'Oldest-first: tied max_ts story stays buffered');
    assert.equal(oldest_h.reader.realtime_new_stories.buffered['34:inside_max'], undefined, 'Oldest-first: strictly older omitted story pruned');
});

test('reconcile_catch_up_unread_hashes indexes loaded stories once instead of scanning per unread hash', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        listed: [
            { story_hash: '12:oldest', story_feed_id: 12, story_timestamp: base_ts - 1000 },
            { story_hash: '12:loaded', story_feed_id: 12, story_timestamp: base_ts - 100 },
        ],
    });
    let get_by_hash_calls = 0;
    let each_calls = 0;
    const orig_each = h.reader.model.stories.each;
    h.reader.model.stories.get_by_story_hash = () => {
        get_by_hash_calls += 1;
        return null;
    };
    h.reader.model.stories.each = fn => {
        each_calls += 1;
        return orig_each(fn);
    };

    const list = h.reader.realtime_new_story_list();
    h.reader.clear_realtime_new_stories(list.key);
    const entries = [['12:loaded', base_ts - 100], ['12:fresh', base_ts + 10]];
    for (let i = 1; i <= 200; i++) entries.push([`12:old_${i}`, base_ts - 2000 - i]);

    h.reader.reconcile_catch_up_unread_hashes(
        { unread_feed_story_hashes: { '12': entries } },
        h.reader.realtime_new_stories.generation
    );
    assert.equal(get_by_hash_calls, 0, 'Must not call get_by_story_hash per unread hash');
    assert.equal(each_calls, 1, 'Must scan loaded stories exactly once to build hash set and bounds');
    assert.equal(h.requests.length, 1);
    assert.deepEqual(h.requests[0].data.h, ['12:fresh']);
});

test('Focus view only shows verified Focus stories and never counts unverified neutral unreads as overflow', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        score: 1,
        listed: [{ story_hash: '12:focus_old', story_feed_id: 12, story_timestamp: base_ts - 3600 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(60_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');

    const hashes = [];
    for (let i = 0; i < 25; i++) hashes.push([`12:n${i}`, base_ts + i]);
    h.requests[0].success({ unread_feed_story_hashes: { '12': hashes } });
    assert.equal(h.requests.length, 2);
    assert.equal(h.requests[1].data.h.length, 20);
    h.requests[1].success({
        stories: h.requests[1].data.h.map((hash, idx) => ({
            story_hash: hash, story_feed_id: 12, story_timestamp: base_ts + 24 - idx,
            read_status: 0, intelligence: { feed: 0 },
        })),
    });
    assert.equal(Object.keys(h.reader.realtime_new_stories.overflow).length, 0);
    assert.equal(h.pill_calls.filter(c => c.type === 'show' && c.count > 0).length, 0);
});

test('All view catches up via river_stories page 1 with dashboard=true to preserve river pagination cache', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        view_settings: { order: 'newest', read_filter: 'all' },
        listed: [{ story_hash: '12:old', story_feed_id: 12, story_timestamp: base_ts - 100 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(60_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');

    assert.equal(h.requests.length, 1);
    assert.equal(h.requests[0].url, '/reader/river_stories');
    assert.equal(h.requests[0].data.read_filter, 'all');
    assert.equal(h.requests[0].data.dashboard, true);
    h.requests[0].success({
        stories: [
            { story_hash: '12:fresh_read', story_feed_id: 12, story_timestamp: base_ts + 20, read_status: 1, intelligence: {} },
            { story_hash: '12:hidden', story_feed_id: 12, story_timestamp: base_ts + 10, read_status: 0, intelligence: { tags: -1 } },
            { story_hash: '12:old', story_feed_id: 12, story_timestamp: base_ts - 100, read_status: 1, intelligence: {} },
        ],
    });
    assert.deepEqual(h.last_pill(), { type: 'show', count: 1, at_bottom: false });
});

test('30s cooldown and realtime_new_stories preference guard catch-up requests', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        listed: [{ story_hash: '12:old', story_feed_id: 12, story_timestamp: base_ts - 100 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');

    // Within 30s of opening list, quick disconnect/reconnect does not catch up.
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(10_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.requests.length, 0, 'Skipped within 30s of initial list load');

    // After 30s, catch-up fires once; another drop 5s later is skipped by cooldown.
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(35_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.requests.length, 1);

    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(5_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.requests.length, 1, 'Skipped inside 30s cooldown');

    // Turning off realtime_new_stories suppresses catch-up even after cooldown.
    h.prefs.realtime_new_stories = false;
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(60_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.requests.length, 1, 'Disabled toggle suppresses catch-up');
});

test('rejected_catch_up prevents re-fetching hidden or non-Focus stories on later reconnects', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        score: 1,
        listed: [{ story_hash: '12:old', story_feed_id: 12, story_timestamp: base_ts - 600 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');

    const reconnect = () => {
        h.socket.connected = false;
        h.socket.emit_local('disconnect', 'transport close');
        h.advance(60_000);
        h.socket.connected = true;
        h.socket.emit_local('connect');
    };

    reconnect();
    assert.equal(h.requests.length, 1);
    h.requests[0].success({
        unread_feed_story_hashes: {
            '12': [['12:neutral', base_ts + 10], ['12:hidden', base_ts + 20], ['12:missing', base_ts + 30]],
        },
    });
    assert.equal(h.requests.length, 2);
    h.requests[1].success({
        stories: [
            { story_hash: '12:neutral', story_feed_id: 12, story_timestamp: base_ts + 10, read_status: 0, intelligence: {} },
            { story_hash: '12:hidden', story_feed_id: 12, story_timestamp: base_ts + 20, read_status: 0, intelligence: { title: -1 } },
        ],
    });
    assert.equal(Object.keys(h.reader.realtime_new_stories.buffered).length, 0, 'Rejected stories stay out of buffered');
    assert.equal(h.reader.realtime_new_stories.rejected_catch_up['12:neutral'], true);
    assert.equal(h.reader.realtime_new_stories.rejected_catch_up['12:hidden'], true);
    assert.equal(h.reader.realtime_new_stories.rejected_catch_up['12:missing'], true);

    // Reconnecting again with the same hashes skips river_stories completely.
    reconnect();
    assert.equal(h.requests.length, 3);
    assert.equal(h.requests[2].url, '/reader/unread_story_hashes');
    h.requests[2].success({
        unread_feed_story_hashes: {
            '12': [['12:neutral', base_ts + 10], ['12:hidden', base_ts + 20], ['12:missing', base_ts + 30]],
        },
    });
    assert.equal(h.requests.length, 3, 'Rejected catch-up hashes are not re-fetched');
});

test('non-Focus > 20 overflow counts only candidates newer than newest listed story after verification', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        listed: [
            { story_hash: '12:oldest', story_feed_id: 12, story_timestamp: base_ts - 1000 },
            { story_hash: '12:newest', story_feed_id: 12, story_timestamp: base_ts },
        ],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(60_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');

    // 23 brand-new stories strictly > newest_listed (base_ts), plus 4 mid-list gap stories <= newest_listed.
    const hashes = [];
    for (let i = 1; i <= 23; i++) hashes.push([`12:new_${i}`, base_ts + i]);
    for (let i = 1; i <= 4; i++) hashes.push([`12:gap_${i}`, base_ts - i * 100]);

    h.requests[0].success({ unread_feed_story_hashes: { '12': hashes } });
    assert.equal(h.requests.length, 2);
    assert.equal(h.requests[1].data.h.length, 20);
    assert.equal(Object.keys(h.reader.realtime_new_stories.overflow).length, 0,
        'Overflow stays empty until river_stories responds');
    assert.equal(h.pill_calls.filter(c => c.type === 'show' && c.count > 0).length, 0,
        'Pill does not flash before river_stories resolves');

    h.requests[1].success({
        stories: h.requests[1].data.h.map(hash => ({
            story_hash: hash,
            story_feed_id: 12,
            story_timestamp: base_ts + parseInt(hash.split('_')[1], 10),
            read_status: 0,
            intelligence: {},
        })),
    });
    assert.deepEqual(Object.keys(h.reader.realtime_new_stories.overflow).sort(), ['12:new_1', '12:new_2', '12:new_3'],
        'Only unverified candidates strictly newer than newest_listed enter overflow');
    const positive_shows = h.pill_calls.filter(c => c.type === 'show' && c.count > 0);
    assert.deepEqual(positive_shows, [{ type: 'show', count: 23, at_bottom: false }],
        'Pill updates once with final verified + overflow count');

    // When all 20 fetched stories are hidden in non-Focus view, unverified overflow stays suppressed.
    const h_hidden = make_harness({
        start_ms: base_ts * 1000,
        listed: [{ story_hash: '12:newest', story_feed_id: 12, story_timestamp: base_ts }],
    });
    h_hidden.reader.setup_socket_realtime_unread_counts();
    h_hidden.socket.connected = true;
    h_hidden.socket.emit_local('connect');
    h_hidden.socket.connected = false;
    h_hidden.socket.emit_local('disconnect', 'transport close');
    h_hidden.advance(60_000);
    h_hidden.socket.connected = true;
    h_hidden.socket.emit_local('connect');

    const hidden_hashes = [];
    for (let i = 1; i <= 25; i++) hidden_hashes.push([`12:h_${i}`, base_ts + i]);
    h_hidden.requests[0].success({ unread_feed_story_hashes: { '12': hidden_hashes } });
    h_hidden.requests[1].success({
        stories: h_hidden.requests[1].data.h.map(hash => ({
            story_hash: hash,
            story_feed_id: 12,
            story_timestamp: base_ts + parseInt(hash.split('_')[1], 10),
            read_status: 0,
            intelligence: { tags: -1 },
        })),
    });
    assert.equal(Object.keys(h_hidden.reader.realtime_new_stories.overflow).length, 0);
    assert.equal(h_hidden.pill_calls.filter(c => c.type === 'show' && c.count > 0).length, 0);
});

test('free single feed in All view catches up via /reader/feed/<id> and updates buffered read_status', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        is_premium: false,
        river_view: false,
        active_feed: '12',
        feeds: [{ id: '12', active: true, num_subscribers: 5 }],
        view_settings: { order: 'newest', read_filter: 'all' },
        listed: [{ story_hash: '12:old', story_feed_id: 12, story_timestamp: base_ts - 200 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');

    const list = h.reader.realtime_new_story_list();
    h.reader.clear_realtime_new_stories(list.key);
    h.reader.realtime_new_stories.buffered['12:existing_buf'] = {
        story_hash: '12:existing_buf', story_feed_id: 12, story_timestamp: base_ts + 10, read_status: 0, intelligence: {},
    };

    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(60_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');

    assert.equal(h.requests.length, 1);
    assert.equal(h.requests[0].url, '/reader/feed/12');
    assert.equal(h.requests[0].options.request_type, 'GET');
    assert.deepEqual(Object.assign({}, h.requests[0].data), {
        page: 1,
        order: 'newest',
        read_filter: 'all',
        include_hidden: true,
    });
    h.requests[0].success({
        stories: [
            { story_hash: '12:existing_buf', story_feed_id: 12, story_timestamp: base_ts + 10, read_status: 1, intelligence: {} },
            { story_hash: '12:fresh', story_feed_id: 12, story_timestamp: base_ts + 20, read_status: 0, intelligence: {} },
            { story_hash: '12:too_old', story_feed_id: 12, story_timestamp: base_ts - 500, read_status: 0, intelligence: {} },
        ],
    });
    assert.equal(h.reader.realtime_new_stories.buffered['12:existing_buf'].read_status, 1,
        'Buffered story read_status synced from authoritative feed response');
    assert.equal(h.reader.realtime_new_stories.buffered['12:too_old'], undefined,
        'Story older than oldest_listed ignored');
    assert.deepEqual(h.last_pill(), { type: 'show', count: 2, at_bottom: false });
});

test('oldest-first view waits for loaded_last_page before running catch-up', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        view_settings: { order: 'oldest', read_filter: 'unread' },
        no_more_stories: false,
        listed: [{ story_hash: '12:first', story_feed_id: 12, story_timestamp: base_ts - 500 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');

    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(60_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.requests.length, 0, 'Skipped while oldest-first list has unloaded pages');

    h.reader.model.stories.no_more_stories = true;
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(5_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.requests.length, 1, 'Runs once loaded_last_page becomes true without false cooldown');
    assert.equal(h.requests[0].data.order, 'oldest');
    h.requests[0].success({
        unread_feed_story_hashes: { '12': [['12:first', base_ts - 500], ['12:tail', base_ts + 30]] },
    });
    h.requests[1].success({
        stories: [
            { story_hash: '12:tail', story_feed_id: 12, story_timestamp: base_ts + 30, read_status: 0, intelligence: {} },
        ],
    });
    assert.deepEqual(h.last_pill(), { type: 'show', count: 1, at_bottom: true });
});

test('Engine.IO packet listener deduplicates across reconnects and detaches from replaced engine', () => {
    const h = make_harness({ auto_connect: false });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.engine.listener_count('packet'), 1);

    // Reconnect on same engine does not stack listeners.
    h.socket.emit_local('disconnect', 'transport close');
    h.socket.emit_local('connect');
    assert.equal(h.engine.listener_count('packet'), 1);

    // Reconnect with a new Engine.IO engine detaches from the previous engine.
    const next_engine = make_emitter();
    h.manager.engine = next_engine;
    h.socket.emit_local('disconnect', 'transport close');
    h.socket.emit_local('connect');
    assert.equal(h.engine.listener_count('packet'), 0, 'Previous engine listener detached');
    assert.equal(next_engine.listener_count('packet'), 1, 'New engine listener attached once');

    // Inbound Socket.IO event via onAny also refreshes activity timestamp.
    h.advance(30_000);
    h.socket.emit_local('media:update', {});
    h.advance(30_000);
    h.reader.ensure_socket_connected_on_return();
    assert.equal(h.socket.disconnect_calls, 0, 'Inbound onAny event keeps socket fresh');
});

test('heartbeat interval reconnects a silently blackholed socket without timer drift', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        listed: [{ story_hash: '12:old', story_feed_id: 12, story_timestamp: base_ts - 100 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.intervals.length, 1);
    const tick = h.intervals[0].fn;

    // 30s and 60s with no packets stay under the 70s silence threshold.
    h.advance(30_000);
    tick();
    assert.equal(h.socket.disconnect_calls, 0);
    h.advance(30_000);
    tick();
    assert.equal(h.socket.disconnect_calls, 0);

    // At 90s (timer delta is still 30s, so no sleep drift), 90s silence trips reconnect + catch-up.
    h.advance(30_000);
    tick();
    assert.equal(h.socket.disconnect_calls, 1, 'Blackholed socket torn down after >70s silence');
    assert.equal(h.requests.length, 1, 'Reconnect triggers catch-up');
    assert.equal(h.requests[0].url, '/reader/unread_story_hashes');
});

test('large feed lists (>100 feeds) omit feed_id on GET unread_story_hashes and POST river_stories when needed', () => {
    const base_ts = 1_700_000_000;
    const many_feeds = [];
    for (let i = 1; i <= 105; i++) many_feeds.push({ id: String(i), active: true, num_subscribers: 1 });

    // Unread view with >100 feeds omits feed_id so GET URL stays compact.
    const h_unread = make_harness({ start_ms: base_ts * 1000, feeds: many_feeds });
    h_unread.reader.setup_socket_realtime_unread_counts();
    h_unread.socket.connected = true;
    h_unread.socket.emit_local('connect');
    h_unread.socket.connected = false;
    h_unread.socket.emit_local('disconnect', 'transport close');
    h_unread.advance(60_000);
    h_unread.socket.connected = true;
    h_unread.socket.emit_local('connect');
    assert.equal(h_unread.requests[0].url, '/reader/unread_story_hashes');
    assert.equal(h_unread.requests[0].options.request_type, 'GET');
    assert.equal(h_unread.requests[0].data.feed_id, undefined);

    // All view folder with >100 feeds uses POST with feeds[].
    const h_folder = make_harness({
        start_ms: base_ts * 1000,
        feeds: many_feeds,
        active_feed: 'river:Huge',
        view_settings: { order: 'newest', read_filter: 'all' },
    });
    h_folder.reader.setup_socket_realtime_unread_counts();
    h_folder.socket.connected = true;
    h_folder.socket.emit_local('connect');
    h_folder.socket.connected = false;
    h_folder.socket.emit_local('disconnect', 'transport close');
    h_folder.advance(60_000);
    h_folder.socket.connected = true;
    h_folder.socket.emit_local('connect');
    assert.equal(h_folder.requests[0].url, '/reader/river_stories');
    assert.equal(h_folder.requests[0].options.request_type, 'POST');
    assert.equal(h_folder.requests[0].data.feeds.length, 105);

    // river:everything omits feeds altogether.
    const h_all = make_harness({
        start_ms: base_ts * 1000,
        feeds: many_feeds,
        active_feed: 'river:everything',
        view_settings: { order: 'newest', read_filter: 'all' },
    });
    h_all.reader.setup_socket_realtime_unread_counts();
    h_all.socket.connected = true;
    h_all.socket.emit_local('connect');
    h_all.socket.connected = false;
    h_all.socket.emit_local('disconnect', 'transport close');
    h_all.advance(60_000);
    h_all.socket.connected = true;
    h_all.socket.emit_local('connect');
    assert.equal(h_all.requests[0].url, '/reader/river_stories');
    assert.equal(h_all.requests[0].data.feeds, undefined);
    assert.equal(h_all.requests[0].options.request_type, 'GET');
});

test('pruning in-flight pending story sets read_elsewhere and catch-up error leaves overflow empty', () => {
    const base_ts = 1_700_000_000;
    const h = make_harness({
        start_ms: base_ts * 1000,
        listed: [{ story_hash: '12:base', story_feed_id: 12, story_timestamp: base_ts - 500 }],
    });
    h.reader.setup_socket_realtime_unread_counts();
    h.socket.connected = true;
    h.socket.emit_local('connect');

    const list = h.reader.realtime_new_story_list();
    h.reader.clear_realtime_new_stories(list.key);
    h.reader.realtime_new_stories.pending.push('12:queued_read');
    h.reader.realtime_new_stories.pending_at['12:queued_read'] = base_ts + 5;
    h.reader.realtime_new_stories.pending_at['12:inflight_read'] = base_ts + 6;
    h.reader.realtime_new_stories.refilling['12:inflight_read'] = true;

    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(60_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');

    const hashes = [];
    for (let i = 1; i <= 25; i++) hashes.push([`12:c${i}`, base_ts + 10 + i]);
    h.requests[0].success({ unread_feed_story_hashes: { '12': hashes } });

    assert.deepEqual(h.reader.realtime_new_stories.pending, []);
    assert.equal(h.reader.realtime_new_stories.pending_at['12:inflight_read'], undefined);
    assert.equal(h.reader.realtime_new_stories.refilling['12:inflight_read'], undefined);
    assert.equal(h.reader.realtime_new_stories.read_elsewhere['12:inflight_read'], true);

    // Late arrival of the pruned in-flight story is dropped by buffer_realtime_new_stories.
    h.reader.buffer_realtime_new_stories({
        stories: [
            { story_hash: '12:inflight_read', story_feed_id: 12, story_timestamp: base_ts + 6, read_status: 0, intelligence: {} },
        ],
    }, ['12:inflight_read']);
    assert.equal(h.reader.realtime_new_stories.buffered['12:inflight_read'], undefined);

    // Error on river_stories resets catch_up_in_flight without stuffing unverified hashes into overflow.
    h.requests[1].error();
    assert.equal(h.reader.realtime_new_stories.catch_up_in_flight, false);
    assert.equal(Object.keys(h.reader.realtime_new_stories.overflow).length, 0);

    // Cooldown still blocks an immediate reconnect after catch-up finishes.
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(10_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.requests.length, 2, 'Cooldown applies even when catch_up_in_flight is false');

    // After cooldown expires, catch-up fires again; clearing the list mid-flight discards the stale response.
    h.socket.connected = false;
    h.socket.emit_local('disconnect', 'transport close');
    h.advance(25_000);
    h.socket.connected = true;
    h.socket.emit_local('connect');
    assert.equal(h.requests.length, 3);
    h.reader.clear_realtime_new_stories();
    h.requests[2].success({ unread_feed_story_hashes: { '12': [['12:stale', base_ts + 99]] } });
    assert.equal(h.requests.length, 3, 'Stale catch-up response ignored after list reset');
});

let failed = 0;
for (const t of tests) {
    try {
        t.fn();
        console.log(`PASS: ${t.name}`);
    } catch (err) {
        failed += 1;
        console.error(`FAIL: ${t.name}\n  ${err.message}`);
    }
}
console.log(`\n${tests.length - failed}/${tests.length} passed`);
process.exit(failed ? 1 : 0);
