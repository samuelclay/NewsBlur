const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function extractMethod(source, name) {
    const marker = `        ${name}: function`;
    const start = source.indexOf(marker);
    assert.notEqual(start, -1, `${name} not found in reader.js`);
    let i = source.indexOf('{', start);
    let depth = 0;
    for (; i < source.length; i++) {
        const ch = source[i];
        if (ch === '{') depth++;
        else if (ch === '}') {
            depth--;
            if (depth === 0) {
                return source.slice(start + marker.length - 'function'.length, i + 1);
            }
        }
    }
    throw new Error(`Could not find closing brace for ${name}`);
}

function loadReaderDispatcher() {
    const readerSource = fs.readFileSync(
        path.join(__dirname, '../../media/js/newsblur/reader/reader.js'),
        'utf8'
    );
    const isTimelessSrc = extractMethod(readerSource, 'is_timeless_feed');
    const openSavedSearchSrc = extractMethod(readerSource, 'open_saved_search');

    const calls = { timeless: [], reload: 0, history: [], shown: 0 };
    const ctx = {
        _: {
            isString: (v) => typeof v === 'string',
            extend: (...args) => Object.assign(...args),
            string: {
                startsWith: (s, prefix) => typeof s === 'string' && s.startsWith(prefix),
            },
        },
        $: {
            updateQueryString: (key, val, pathname) => `${pathname}?${key}=${encodeURIComponent(val)}`,
        },
        window: {
            location: { pathname: '/timeless' },
            history: {
                replaceState: (_s, _t, url) => calls.history.push(url),
            },
        },
        NEWSBLUR: {
            assets: { get_feed: () => null },
            app: {
                story_titles_header: {
                    show_hidden_story_titles: () => { calls.shown += 1; },
                },
            },
            reader: {
                flags: { searching: false, search: '' },
                reload_feed: () => { calls.reload += 1; },
            },
        },
    };

    const obj = vm.runInNewContext(
        `({ is_timeless_feed: ${isTimelessSrc}, open_saved_search: ${openSavedSearchSrc} })`,
        ctx
    );
    obj.open_timeless_stories = function (opts) {
        calls.timeless.push(opts);
        ctx.window.location.pathname = opts.theme ? `/timeless/${opts.theme}` : '/timeless';
    };
    return { reader: obj, calls };
}

test('open_saved_search routes trending:timeless_reads and timeless:<theme> to open_timeless_stories', () => {
    const { reader, calls } = loadReaderDispatcher();

    const makeModel = (feed_id, query) => {
        const attrs = { feed_id, query, selected: false };
        return {
            get: (k) => attrs[k],
            set: (k, v) => { attrs[k] = v; },
        };
    };

    const rootSearch = makeModel('trending:timeless_reads', 'paul graham');
    reader.open_saved_search({ search_model: rootSearch });
    assert.equal(calls.timeless.length, 1);
    assert.equal(calls.timeless[0].theme, '');
    assert.equal(calls.timeless[0].query, 'paul graham');
    assert.equal(calls.reload, 0);
    assert.equal(rootSearch.get('selected'), true);
    assert.equal(calls.history[0], '/timeless?search=paul%20graham');

    const themeSearch = makeModel('timeless:design', 'typography');
    reader.open_saved_search({ search_model: themeSearch });
    assert.equal(calls.timeless.length, 2);
    assert.equal(calls.timeless[1].theme, 'design');
    assert.equal(calls.timeless[1].query, 'typography');
    assert.equal(calls.reload, 0);
    assert.equal(themeSearch.get('selected'), true);
    assert.equal(calls.history[1], '/timeless/design?search=typography');
});

test('router timeless handler restores ?search= query on /timeless and /timeless/:slug', () => {
    const routerSource = fs.readFileSync(
        path.join(__dirname, '../../media/js/newsblur/common/router.js'),
        'utf8'
    );
    const marker = '    timeless: function';
    const start = routerSource.indexOf(marker);
    assert.notEqual(start, -1, 'timeless route handler not found in router.js');
    let i = routerSource.indexOf('{', start);
    let depth = 0;
    for (; i < routerSource.length; i++) {
        if (routerSource[i] === '{') depth++;
        else if (routerSource[i] === '}') {
            depth--;
            if (depth === 0) break;
        }
    }
    const timelessFnSrc = routerSource.slice(start + marker.length - 'function'.length, i + 1);

    const opened = [];
    const ctx = {
        NEWSBLUR: {
            reader: {
                flags: { searching: false, search: '' },
                open_timeless_stories: (opts) => opened.push(opts),
            },
        },
    };
    const router = vm.runInNewContext(`({ timeless: ${timelessFnSrc} })`, ctx);
    router.extract_query = () => 'typography';

    router.timeless('design');
    assert.equal(opened.length, 1);
    assert.equal(opened[0].theme, 'design');
    assert.equal(opened[0].query, 'typography');
    assert.equal(opened[0].search, 'typography');
    assert.equal(ctx.NEWSBLUR.reader.flags.searching, true);
    assert.equal(ctx.NEWSBLUR.reader.flags.search, 'typography');

    router.extract_query = () => '';
    router.timeless();
    assert.equal(opened.length, 2);
    assert.equal(opened[1].theme, '');
    assert.equal(opened[1].query, '');
    assert.equal(opened[1].search, '');
});

test('timeless_tracker resumes reading telemetry after persisted pageshow without counting away time', () => {
    const src = fs.readFileSync(
        path.join(__dirname, '../../media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    const startIdx = src.indexOf('NEWSBLUR.timeless_tracker = {');
    const endIdx = src.indexOf('\nNEWSBLUR.Views.TimelessFilterView =');
    assert.notEqual(startIdx, -1);
    assert.notEqual(endIdx, -1);
    const trackerSrc = src.slice(startIdx, endIdx);

    const winHandlers = {};
    const docHandlers = {};
    let now = 10000;
    const beacons = [];
    const recorded = [];

    const winObj = {};
    const docObj = { hidden: false, hasFocus: () => true };

    function $(target) {
        const map = target === winObj ? winHandlers : (target === docObj ? docHandlers : {});
        return {
            on(events, fn) {
                for (const ev of events.split(/\s+/)) {
                    const base = ev.split('.')[0];
                    (map[base] = map[base] || []).push(fn);
                }
            },
            off() {},
        };
    }

    const story = {
        get(k) {
            if (k === 'timeless') return { theme: 'design' };
            if (k === 'story_hash') return '42:abc123';
            return false;
        },
    };

    const ctx = {
        $,
        window: winObj,
        document: docObj,
        URLSearchParams,
        navigator: {
            sendBeacon(_url, form) {
                beacons.push(Object.fromEntries(form.entries()));
                return true;
            },
        },
        Date: { now: () => now },
        NEWSBLUR: {
            Globals: { is_authenticated: true },
            reader: { active_story: story },
            assets: {
                record_timeless_telemetry(payload) {
                    recorded.push(payload);
                },
            },
        },
    };

    vm.runInNewContext(trackerSrc, ctx);
    const tracker = ctx.NEWSBLUR.timeless_tracker;

    // 1. Read for 5s before navigating away into bfcache.
    tracker.start_reading(story);
    now += 5000;
    for (const fn of winHandlers.blur || []) fn({});
    for (const fn of winHandlers.pagehide || []) fn({ originalEvent: { persisted: true } });
    assert.equal(beacons.length, 1);
    assert.equal(beacons[0].dwell_ms, '5000');
    assert.equal(tracker.current, null);

    // 2. Spend 120s away on another page, then return via bfcache (persisted pageshow).
    now += 120000;
    for (const fn of winHandlers.pageshow || []) fn({ originalEvent: { persisted: true } });
    assert.ok(tracker.current, 'tracker should restart session on persisted pageshow');

    // 3. Read for another 30s and flush; only the 30s after restore is counted, not the 120s away.
    now += 30000;
    tracker.flush(false);
    assert.equal(recorded.length, 1);
    assert.equal(recorded[0].story_hash, '42:abc123');
    assert.equal(recorded[0].dwell_ms, 30000);
});
