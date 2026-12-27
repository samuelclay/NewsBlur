const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function loadTimelessTracker() {
    const src = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    let now = 100000;
    const handlers = {};
    const sent = [];

    const doc = { hidden: false };
    const win = {};

    function makeJQ(target) {
        return {
            on(events, fn) {
                for (const ev of events.split(/\s+/)) {
                    const name = ev.split('.')[0];
                    handlers[name] = handlers[name] || [];
                    handlers[name].push(fn);
                }
                return this;
            }
        };
    }

    const $ = (target) => makeJQ(target);
    $.trim = (s) => String(s || '').trim();

    const context = {
        Date: { now: () => now },
        document: doc,
        window: win,
        navigator: {},
        $: $,
        _: { extend: Object.assign },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: {
            Globals: { is_authenticated: true },
            assets: {
                record_timeless_telemetry(payload) {
                    sent.push(payload);
                }
            },
            Views: {}
        }
    };

    vm.runInNewContext(src, context);

    return {
        tracker: context.NEWSBLUR.timeless_tracker,
        doc,
        sent,
        advance(ms) { now += ms; },
        trigger(name) {
            for (const fn of handlers[name] || []) fn();
        }
    };
}

function loadStoryTitleSanitizer() {
    const src = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/story_title_view.js'),
        'utf8'
    );
    const $ = () => ({});
    $.trim = (s) => String(s || '').trim();
    const context = {
        $: $,
        _: { template: () => () => '' },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: { Views: {} }
    };
    vm.runInNewContext(src, context);
    return context.NEWSBLUR.Views.StoryTitleView.sanitize_css_image_url;
}

test('timeless_tracker excludes hidden-tab and unfocused intervals from dwell and read time', () => {
    const env = loadTimelessTracker();
    const story = {
        get(key) {
            if (key === 'timeless') return { theme: 'ai' };
            if (key === 'story_hash') return '2851:abc123';
            return false;
        }
    };

    env.tracker.start_reading(story);
    env.advance(1000);

    // Tab goes hidden for 60 seconds
    env.doc.hidden = true;
    env.trigger('visibilitychange');
    env.advance(60000);

    // Tab returns visible for 500 ms
    env.doc.hidden = false;
    env.trigger('visibilitychange');
    env.advance(500);

    // Window loses focus for 30 seconds
    env.trigger('blur');
    env.advance(30000);

    // Window regains focus for 500 ms before flushing
    env.trigger('focus');
    env.advance(500);

    env.tracker.flush(false);
    assert.equal(env.sent.length, 1);
    assert.equal(env.sent[0].story_hash, '2851:abc123');
    assert.equal(env.sent[0].dwell_ms, 2000);
    assert.equal(env.sent[0].read_ms, 2000);
});

test('sanitize_css_image_url zero-pads single-digit hex escapes and rejects non-HTTP schemes', () => {
    const sanitize = loadStoryTitleSanitizer();
    assert.equal(
        sanitize("https://example.org/a\tb\nc'\"().jpg"),
        'https://example.org/a%09b%0Ac%27%22%28%29.jpg'
    );
    assert.equal(sanitize('javascript:alert(1)'), '');
});

test('timeless route slug whitelist rejects crafted XSS slugs and story_titles_view uses .text()', () => {
    const readerSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/reader/reader.js'),
        'utf8'
    );
    const startIdx = readerSrc.indexOf('_timeless_taxonomy_map: function ()');
    const endIdx = readerSrc.indexOf('// reader.js: Keep the active Timeless feed', startIdx);
    assert.ok(startIdx !== -1 && endIdx > startIdx, 'Found timeless slug helper methods in reader.js');
    const snippet = '({ ' + readerSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + ' })';
    const helpers = vm.runInNewContext(snippet, {
        gettext: (s) => s,
        $: { trim: (s) => String(s || '').trim() },
        _: {
            has: (obj, k) => Object.prototype.hasOwnProperty.call(obj, k),
            find: (arr, pred) => arr.find(pred)
        },
        NEWSBLUR: { assets: {} }
    });

    assert.equal(helpers._normalize_timeless_slug('<img src=x onerror=alert(1)>'), '');
    assert.equal(helpers._timeless_theme_name('<img src=x onerror=alert(1)>'), '');
    assert.equal(helpers._normalize_timeless_slug('design'), 'design');
    assert.equal(helpers._timeless_theme_name('design'), 'Design & Craft');

    const titlesSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/story_titles_view.js'),
        'utf8'
    );
    assert.ok(
        titlesSrc.includes("NB-story-titles-explainer-label' }).text(explainer.label"),
        'story_titles_view.js must render explainer label via .text()'
    );
});

test('TimelessFilterView rotates drawer pills neutral -> boost -> mute -> clear', () => {
    const filterSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    const posted = [];
    const callbacks = [];
    let renderCount = 0;
    let reloadCount = 0;
    const context = {
        Date,
        document: { hidden: false },
        window: {},
        navigator: {},
        gettext: (s) => s,
        $: (target) => ({
            data(key) {
                return target[key];
            }
        }),
        _: {
            extend: Object.assign,
            clone: (v) => (Array.isArray(v) ? v.slice() : Object.assign({}, v)),
            reject: (arr, fn) => arr.filter((x) => !fn(x)),
            any: (arr, fn) => arr.some(fn)
        },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: {
            Globals: { is_authenticated: true, is_archive: true },
            assets: {
                timeless_meta: {
                    profile: { boosted_themes: [], muted_themes: [], custom_interests: ['urbanism'] }
                },
                update_timeless_interests(payload, cb) {
                    posted.push(payload);
                    callbacks.push(cb);
                }
            },
            reader: {
                reload_timeless_stories() {
                    reloadCount += 1;
                }
            },
            Views: {}
        }
    };
    vm.runInNewContext(filterSrc, context);
    const view = Object.assign({}, context.NEWSBLUR.Views.TimelessFilterView, {
        render() { renderCount += 1; }
    });

    // 1. Neutral -> Boost (thumbs up)
    view.click_pill({
        preventDefault() {},
        currentTarget: { label: 'Biology', status: 'neutral', mode: 'boost' }
    });
    assert.deepEqual(JSON.parse(JSON.stringify(posted[0])), { label: 'Biology', mode: 'boost', action: 'toggle' });
    assert.deepEqual(JSON.parse(JSON.stringify(context.NEWSBLUR.assets.timeless_meta.profile.boosted_themes)), ['Biology']);

    // 2. Boosted (including custom interest) -> Mute (thumbs down)
    view.click_pill({
        preventDefault() {},
        currentTarget: { label: 'urbanism', status: 'boost', mode: 'custom' }
    });
    assert.deepEqual(JSON.parse(JSON.stringify(posted[1])), { label: 'urbanism', mode: 'mute', action: 'toggle' });
    assert.deepEqual(JSON.parse(JSON.stringify(context.NEWSBLUR.assets.timeless_meta.profile.custom_interests)), []);
    assert.deepEqual(JSON.parse(JSON.stringify(context.NEWSBLUR.assets.timeless_meta.profile.muted_themes)), ['urbanism']);

    // 3. Muted -> Clear (neutral)
    view.click_pill({
        preventDefault() {},
        currentTarget: { label: 'urbanism', status: 'mute', mode: 'mute' }
    });
    assert.deepEqual(JSON.parse(JSON.stringify(posted[2])), { label: 'urbanism', mode: 'mute', action: 'remove' });
    assert.deepEqual(JSON.parse(JSON.stringify(context.NEWSBLUR.assets.timeless_meta.profile.muted_themes)), []);
    assert.equal(renderCount, 3);

    // 4. Stale response from click 1 must not clobber click 3's state
    callbacks[0]({ profile: { boosted_themes: ['Biology'], muted_themes: [], custom_interests: ['urbanism'] } });
    assert.deepEqual(JSON.parse(JSON.stringify(context.NEWSBLUR.assets.timeless_meta.profile.custom_interests)), []);
    assert.equal(reloadCount, 0);

    // Latest response applies and reloads
    callbacks[2]({ profile: { boosted_themes: ['Biology'], muted_themes: [], custom_interests: [] } });
    assert.equal(reloadCount, 1);
});

test('fetch_timeless_stories continues empty unread scan pages before invoking load_feed_precallback', () => {
    const assetSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/common/assetmodel.js'),
        'utf8'
    );
    const startIdx = assetSrc.indexOf('fetch_timeless_stories: function (');
    const endIdx = assetSrc.indexOf('fetch_timeless_themes: function (', startIdx);
    assert.ok(startIdx !== -1 && endIdx > startIdx, 'Found fetch_timeless_stories');
    const snippet = '({ ' + assetSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + ' })';
    const helpers = vm.runInNewContext(snippet, {
        _: { extend: Object.assign }
    });

    const requests = [];
    const responses = [
        { stories: [], has_more: true, next_scan_offset: 120 },
        { stories: [{ story_hash: '1:abc' }], has_more: true, next_scan_offset: 121 }
    ];
    let delivered = null;
    const model = Object.assign({}, helpers, {
        view_setting: () => 'unread',
        make_request(url, params, cb) {
            requests.push(Object.assign({}, params));
            cb(responses.shift());
        },
        load_feed_precallback(data) {
            delivered = data;
        }
    });

    model.fetch_timeless_stories('trending:timeless_reads', 1, { sort: 'top', read_filter: 'unread' }, () => {}, () => {}, true);
    assert.equal(requests.length, 2);
    assert.equal(requests[1].scan_offset, 120);
    assert.equal(delivered.stories.length, 1);
    assert.equal(delivered.stories[0].story_hash, '1:abc');
});

test('StoryListView mounts TimelessFilterView in Full layout and detaches it in Split layout', () => {
    const listSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/story_list_view.js'),
        'utf8'
    );
    const startIdx = listSrc.indexOf('render_timeless_filter_bar: function ()');
    const endIdx = listSrc.indexOf('add: function (options)', startIdx);
    assert.ok(startIdx !== -1 && endIdx > startIdx, 'Found StoryListView.render_timeless_filter_bar');
    const snippet = '({ ' + listSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + ' })';

    let layout = 'full';
    let prepended = 0;
    let detached = 0;
    const filterEl = { parentNode: null };
    const hostEl = {};

    const helpers = vm.runInNewContext(snippet, {
        NEWSBLUR: {
            assets: { view_setting: () => layout },
            reader: { active_feed: 'trending:timeless_reads', is_timeless_feed: () => true },
            Views: {
                TimelessFilterView: function () {
                    this.el = filterEl;
                    this.$el = {
                        detach() {
                            detached += 1;
                            filterEl.parentNode = null;
                        }
                    };
                    this.render = () => {};
                    this.delegateEvents = () => {};
                }
            }
        }
    });

    const view = Object.assign({}, helpers, {
        el: hostEl,
        $el: {
            prepend(el) {
                prepended += 1;
                el.parentNode = hostEl;
            }
        }
    });

    view.render_timeless_filter_bar();
    assert.equal(prepended, 1);
    assert.equal(detached, 0);

    layout = 'split';
    view.render_timeless_filter_bar();
    assert.equal(detached, 1);
});

test('StoryDetailView.render starts timeless tracking for pre-selected stories except prefetched floaters, and MobileStoryPager flushes on close', () => {
    const detailSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/story_detail_view.js'),
        'utf8'
    );
    const pagerSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/mobile_story_pager_view.js'),
        'utf8'
    );

    const started = [];
    let flushes = 0;

    let detailProto = null;
    const detailCtx = {
        $: () => ({}),
        _: { bind: (fn, ctx) => fn.bind(ctx), bindAll() {}, template: () => () => '' },
        Backbone: { View: { extend: (obj) => { detailProto = obj; return obj; } } },
        requestAnimationFrame: () => 1,
        NEWSBLUR: {
            Views: {
                StorySideoptionsView: function () {
                    this.save_view = { render: () => '' };
                    this.share_view = {
                        extract_quote_from_comments: () => ({ quote: '', comments: '' }),
                        template: () => ''
                    };
                }
            },
            assets: { social_services: {}, user_profile: {} },
            motion: { article_parts() {}, pause_parts() {}, article() {} },
            timeless_tracker: {
                start_reading(model) { started.push(model.get('story_hash')); }
            }
        }
    };
    vm.runInNewContext(detailSrc, detailCtx);

    const makeStory = (hash, selected) => ({
        get(k) {
            if (k === 'selected') return selected;
            if (k === 'timeless') return { theme: 'ai' };
            if (k === 'story_hash') return hash;
            if (k === 'shared_comments') return '';
            return null;
        }
    });

    const makeViewStub = (model, feedFloater) => ({
        model,
        options: { feed_floater: feedFloater },
        el: { isConnected: false, getClientRects: () => [] },
        $el: { html() {}, toggleClass() {} },
        $: () => ({}),
        get_render_params: () => ({}),
        story_header_template: () => '',
        share_editor_html: () => '',
        template: () => '',
        setup_classes() {},
        toggle_classes() {},
        toggle_read_status() {},
        toggle_intelligence() {},
        generate_gradients() {},
        mark_lead_image() {},
        render_comments() {},
        render_cluster_stories() {},
        render_briefing_admin_badge() {},
        render_timeless_bar() {},
        attach_handlers() {},
        render: detailProto.render
    });

    makeViewStub(makeStory('2851:prefetched', true), true).render();
    assert.deepEqual(started, []);

    makeViewStub(makeStory('2851:opened-from-grid', true), false).render();
    assert.deepEqual(started, ['2851:opened-from-grid']);

    let pagerProto = null;
    const pagerCtx = {
        $: () => ({}),
        _: { each: (obj, fn, ctx) => Object.values(obj).forEach((v) => fn.call(ctx, v)) },
        Backbone: { View: { extend: (obj) => { pagerProto = obj; return obj; } } },
        NEWSBLUR: {
            Views: {},
            assets: { stories: { bind() {}, unbind() {} } },
            timeless_tracker: {
                start_reading(model) { started.push('pager:' + model.get('story_hash')); },
                flush() { flushes += 1; }
            }
        }
    };
    vm.runInNewContext(pagerSrc, pagerCtx);

    const gridStory = {
        _selected: false,
        get(k) {
            if (k === 'selected') return this._selected;
            if (k === 'timeless') return { theme: 'ai' };
            if (k === 'story_hash') return '2851:mobile-first';
            return null;
        },
        set(k, v) { if (k === 'selected') this._selected = v; },
        bind() {},
        unbind() {}
    };

    const pagerInst = {
        story: null,
        pages: { previous: {}, current: {}, next: {} },
        $track: { removeClass() { return this; }, css() { return this; } },
        mobile: { sync_page_scroll() {} },
        cancel_page_turn() {},
        render_all_pages() {},
        update_chrome() {},
        load_more_if_near_end() {},
        destroy_page() {},
        open: pagerProto.open,
        close: pagerProto.close
    };

    pagerInst.open(gridStory);
    assert.equal(started.includes('pager:2851:mobile-first'), true);
    pagerInst.close();
    assert.equal(flushes, 1);
});

test('Timeless taxonomy labels prefer localized gettext strings over raw English API names', () => {
    const readerSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/reader/reader.js'),
        'utf8'
    );
    const startIdx = readerSrc.indexOf('_timeless_taxonomy_map: function ()');
    const endIdx = readerSrc.indexOf('// reader.js: Keep the active Timeless feed', startIdx);
    const snippet = '({ ' + readerSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + ' })';
    const fr = {
        'Design & Craft': 'Design et Artisanat',
        'Deep Dives': 'Analyses approfondies'
    };
    const apiThemes = {
        themes: [{ slug: 'design', name: 'Design & Craft', count: 12 }],
        formats: [{ slug: 'deep-dives', name: 'Deep Dives', count: 8 }]
    };
    const helpers = vm.runInNewContext(snippet, {
        gettext: (s) => fr[s] || s,
        $: { trim: (s) => String(s || '').trim() },
        _: {
            has: (obj, k) => Object.prototype.hasOwnProperty.call(obj, k),
            find: (arr, pred) => arr.find(pred)
        },
        NEWSBLUR: { assets: { timeless_themes_data: apiThemes } }
    });

    assert.equal(helpers._timeless_theme_name('design'), 'Design et Artisanat');
    assert.equal(helpers._timeless_theme_name('deep-dives'), 'Analyses approfondies');

    const feedListSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/feed_list_view.js'),
        'utf8'
    );
    const makeStart = feedListSrc.indexOf('make_timeless_themes: function (themes_data)');
    const makeEnd = feedListSrc.indexOf('make_social_feeds: function ()', makeStart);
    const makeSnippet = '({ ' + feedListSrc.slice(makeStart, makeEnd).trim().replace(/,\s*$/, '') + ' })';

    let appended = [];
    const jq = () => ({
        empty() { return this; },
        append(rows) { appended = rows; return this; },
        css() { return this; },
        find() { return { length: 0 }; }
    });
    jq.make = (tag, attrs, children) => ({ tag, attrs: attrs || {}, children });
    const feedList = vm.runInNewContext(makeSnippet, {
        $: jq,
        _: { each: (arr, fn) => arr.forEach(fn) },
        Inflector: { commas: (n) => String(n) },
        NEWSBLUR: {
            Globals: { is_staff: true },
            reader: {
                timeless_state: {},
                is_timeless_feed: () => false,
                _timeless_theme_name: (slug) => helpers._timeless_theme_name(slug)
            },
            assets: { preference: () => true },
            app: { sidebar: { check_timeless_collapsed: () => false } }
        }
    });

    feedList.make_timeless_themes(apiThemes);
    const themeRow = appended.find((r) => r.attrs['data-slug'] === 'design');
    const formatRow = appended.find((r) => r.attrs['data-slug'] === 'deep-dives');
    assert.equal(themeRow.attrs['data-name'], 'Design et Artisanat');
    assert.equal(themeRow.children[1].children, 'Design et Artisanat');
    assert.equal(formatRow.attrs['data-name'], 'Analyses approfondies');
    assert.equal(formatRow.children[1].children, 'Analyses approfondies');
});

test('timeless_tracker tracks mobile pager scroll depth in container and page-scroll modes and ignores neighbors', () => {
    const src = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    let now = 100000;
    const listeners = new Map();
    const sent = [];
    const doc = { hidden: false, documentElement: { scrollHeight: 2000 } };
    const win = { scrollY: 0, innerHeight: 800 };
    let pageScrollTarget = null;

    function makeJQ(target) {
        return {
            on(events, fn) {
                for (const ev of events.split(/\s+/)) {
                    let map = listeners.get(target);
                    if (!map) { map = new Map(); listeners.set(target, map); }
                    map.set(ev, fn);
                }
                return this;
            },
            off(events) {
                const map = listeners.get(target);
                if (!map) return this;
                for (const ev of events.split(/\s+/)) map.delete(ev);
                return this;
            }
        };
    }
    const $ = (target) => makeJQ(target);
    $.trim = (s) => String(s || '').trim();

    const context = {
        Date: { now: () => now },
        document: doc,
        window: win,
        navigator: {},
        $: $,
        _: { extend: Object.assign },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: {
            Globals: { is_authenticated: true },
            app: {
                mobile: {
                    active: true,
                    page_scrolls(el) { return el === pageScrollTarget; }
                }
            },
            assets: {
                record_timeless_telemetry(payload) { sent.push(payload); }
            },
            Views: {}
        }
    };
    vm.runInNewContext(src, context);
    const tracker = context.NEWSBLUR.timeless_tracker;

    const triggerScroll = (el) => {
        const map = listeners.get(el);
        if (!map) return;
        for (const [ev, fn] of map.entries()) {
            if (ev.startsWith('scroll')) fn.call(el);
        }
    };

    const pageA = { scrollTop: 0, scrollHeight: 1600, clientHeight: 600 };
    const pageB = { scrollTop: 0, scrollHeight: 1600, clientHeight: 600 };
    const story1 = {
        get(k) {
            if (k === 'timeless') return { theme: 'ai' };
            if (k === 'story_hash') return '2851:mob1';
            return false;
        }
    };
    const story2 = {
        get(k) {
            if (k === 'timeless') return { theme: 'design' };
            if (k === 'story_hash') return '2851:mob2';
            return false;
        }
    };

    // Container-scroll mode on pageA; scrolling prefetched neighbor pageB is ignored.
    tracker.start_reading(story1);
    tracker.set_mobile_scroller(pageA);
    pageB.scrollTop = 900;
    triggerScroll(pageB);
    pageA.scrollTop = 500;
    triggerScroll(pageA);
    now += 1500;

    // Rotate to pageB in page-scroll mode (where pageB.scrollHeight == pageB.clientHeight).
    pageScrollTarget = pageB;
    pageB.scrollHeight = 800;
    pageB.clientHeight = 800;
    tracker.start_reading(story2);
    tracker.set_mobile_scroller(pageB);
    // Old demoted pageA scrolling no longer affects story2.
    pageA.scrollTop = 1000;
    triggerScroll(pageA);
    win.scrollY = 900;
    triggerScroll(pageB);
    now += 1500;
    tracker.flush(false);

    assert.equal(sent.length, 2);
    assert.equal(sent[0].story_hash, '2851:mob1');
    assert.equal(sent[0].depth, 0.5);
    assert.equal(sent[1].story_hash, '2851:mob2');
    assert.equal(sent[1].depth, 0.75);
});

test('timeless_tracker computes desktop multi-story depth relative to the active essay rather than total stream height', () => {
    const src = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    let now = 200000;
    const listeners = new Map();
    const sent = [];

    const streamEl = {
        scrollTop: 0,
        scrollHeight: 20000,
        clientHeight: 800,
        classList: { contains: (c) => c === 'NB-feed-stories-container' },
        contains: () => true,
        getBoundingClientRect: () => ({ top: 100, bottom: 900, height: 800 })
    };
    const $ = (target) => ({
        on(events, fn) {
            const key = (typeof target === 'string' && target.includes('.NB-feed-stories-container')) ? streamEl : target;
            for (const ev of events.split(/\s+/)) {
                let map = listeners.get(key);
                if (!map) { map = new Map(); listeners.set(key, map); }
                map.set(ev, fn);
            }
            return this;
        },
        off() { return this; }
    });
    $.trim = (s) => String(s || '').trim();

    const context = {
        Date: { now: () => now },
        document: { hidden: false },
        window: {},
        navigator: {},
        $: $,
        _: { extend: Object.assign },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: {
            Globals: { is_authenticated: true },
            assets: { record_timeless_telemetry(payload) { sent.push(payload); } },
            Views: {}
        }
    };
    vm.runInNewContext(src, context);
    const tracker = context.NEWSBLUR.timeless_tracker;

    const triggerStreamScroll = () => {
        const map = listeners.get(streamEl);
        for (const [ev, fn] of map.entries()) {
            if (ev.startsWith('scroll')) fn.call(streamEl);
        }
    };

    // Essay 1 is 2400px tall (scrollable = 1600px) inside a 20,000px multi-story stream.
    let essay1Top = 100;
    const essay1El = { getBoundingClientRect: () => ({ top: essay1Top, bottom: essay1Top + 2400, height: 2400 }) };
    const story1 = {
        story_view: { el: essay1El },
        get(k) {
            if (k === 'timeless') return { theme: 'ai' };
            if (k === 'story_hash') return '2851:desk1';
            return false;
        }
    };

    tracker.start_reading(story1);
    // Scroll to bottom of Essay 1: story top is at container.top - 1600 = -1500.
    streamEl.scrollTop = 1600;
    essay1Top = 100 - 1600;
    triggerStreamScroll();
    now += 2000;

    // Essay 5 starts far down the stream (scrollTop = 15000), 2400px tall.
    let essay5Top = 100;
    const essay5El = { getBoundingClientRect: () => ({ top: essay5Top, bottom: essay5Top + 2400, height: 2400 }) };
    const story5 = {
        story_view: { el: essay5El },
        get(k) {
            if (k === 'timeless') return { theme: 'design' };
            if (k === 'story_hash') return '2851:desk5';
            return false;
        }
    };

    tracker.start_reading(story5);
    streamEl.scrollTop = 15000;
    essay5Top = 100; // Top of Essay 5 sits at top of viewport -> depth 0.0
    triggerStreamScroll();
    assert.equal(tracker.current.max_depth, 0);

    // Scroll halfway down Essay 5 (800px of 1600px scrollable), even after pagination doubles streamHeight.
    streamEl.scrollHeight = 40000;
    essay5Top = 100 - 800;
    triggerStreamScroll();
    now += 2000;
    tracker.flush(false);

    assert.equal(sent.length, 2);
    assert.equal(sent[0].story_hash, '2851:desk1');
    assert.equal(sent[0].depth, 1);
    assert.equal(sent[1].story_hash, '2851:desk5');
    assert.equal(sent[1].depth, 0.5);
});

test('timeless_tracker samples live save/share state on flush including brief save-and-leave sessions', () => {
    const src = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    let now = 500000;
    const sent = [];
    const jq = () => ({ on() { return this; }, off() { return this; } });
    const ctx = {
        Date: { now: () => now },
        $: jq,
        _: {},
        Backbone: { View: { extend: () => function () {} } },
        document: { hidden: false },
        window: {},
        navigator: {},
        NEWSBLUR: {
            Globals: { is_authenticated: true },
            assets: { record_timeless_telemetry: (payload) => sent.push(payload) },
            Views: {}
        }
    };
    vm.runInNewContext(src, ctx);
    const tracker = ctx.NEWSBLUR.timeless_tracker;

    const attrs = { story_hash: '42:save1', timeless: { theme: 'ai' }, starred: false, shared: false };
    const story = { get: (k) => attrs[k] };

    tracker.start_reading(story);
    now += 250; // brief save-and-leave (< 600ms)
    attrs.starred = true;
    tracker.flush();

    assert.equal(sent.length, 1);
    assert.equal(sent[0].story_hash, '42:save1');
    assert.equal(sent[0].saved, 'true');
    assert.equal(sent[0].shared, 'false');

    // Also verify sharing after opening an essay is captured on flush.
    const attrs2 = { story_hash: '42:share2', timeless: { theme: 'ai' }, starred: false, shared: false };
    const story2 = { get: (k) => attrs2[k] };
    tracker.start_reading(story2);
    now += 1200;
    attrs2.shared = true;
    tracker.flush();

    assert.equal(sent.length, 2);
    assert.equal(sent[1].story_hash, '42:share2');
    assert.equal(sent[1].saved, 'false');
    assert.equal(sent[1].shared, 'true');
});

test('mobile_layout_view discards suspended story state when desktop selects a different story', () => {
    const src = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/mobile_layout_view.js'),
        'utf8'
    );
    const storyA = { get: (k) => (k === 'story_hash' ? '10:storyA' : null) };
    const storyB = { get: (k) => (k === 'story_hash' ? '10:storyB' : null) };
    const storiesByHash = { '10:storyA': storyA, '10:storyB': storyB };
    const opened = [];
    const tagged = [];
    let currentScroller = { scrollTop: 420 };
    let historyState = { nb_mobile: { screen: 'story', story_hash: '10:storyA', depth: 1 } };

    const makeEl = () => ({
        addClass() { return this; },
        removeClass() { return this; },
        css() { return this; },
        find() { return this; },
        off() { return this; },
        on() { return this; },
        0: { style: { removeProperty() {} } }
    });

    const ctx = {
        clearTimeout() {},
        setTimeout() { return 1; },
        $: () => makeEl(),
        _: { each: (obj, fn) => Object.values(obj).forEach(fn) },
        Backbone: { View: { extend: (proto) => proto } },
        document: { hidden: false },
        window: {
            innerWidth: 390,
            history: { get state() { return historyState; } },
            location: { pathname: '/timeless/ai' },
            requestAnimationFrame: (fn) => fn()
        },
        NEWSBLUR: {
            Globals: { is_anonymous: false },
            reader: {
                active_feed: 'timeless:ai',
                active_story: storyA,
                flags: { mobile: true, splash_page_frontmost: false },
                layout: {},
                resize_window() {}
            },
            assets: {
                stories: {
                    length: 2,
                    get_by_story_hash: (h) => storiesByHash[h] || null,
                    selected: () => ctx.NEWSBLUR.reader.active_story
                }
            },
            Views: {}
        }
    };
    vm.runInNewContext(src, ctx);
    const proto = ctx.NEWSBLUR.Views.MobileLayout;

    const view = Object.assign(Object.create(proto), {
        active: true,
        screen: 'story',
        $body: makeEl(),
        $screens: { feeds: makeEl(), titles: makeEl(), story: makeEl() },
        utils: {
            read_history_state: (st) => ({
                screen: st.nb_mobile.screen,
                story_hash: st.nb_mobile.story_hash,
                depth: st.nb_mobile.depth,
                tagged: true
            })
        },
        story_pager: {
            story: storyA,
            story_hash() { return this.story ? this.story.get('story_hash') : null; },
            open(s) { this.story = s; opened.push(s.get('story_hash')); },
            close() { this.story = null; }
        },
        finish_transition() {},
        leave_page_scroll() {},
        close_sideoption_sheet() {},
        screen_body_classes() { return ''; },
        own_scroll_restoration() {},
        release_scroll_restoration() {},
        measure_browser_chrome() {},
        restore_parent() {},
        refresh_story_layout() {},
        set_screen(s) { this.screen = s; },
        tag_entry(screen, hash) {
            tagged.push({ screen, hash });
            historyState = { nb_mobile: { screen, story_hash: hash, depth: 1 } };
        },
        update_titles_bar() {},
        dock_player() {},
        sync_page_scroll() {},
        page_scroller() { return currentScroller; }
    });

    // 1. Widen window while reading storyA scrolled to 420px.
    view.deactivate();
    assert.equal(view.suspended_story.story_hash, '10:storyA');
    assert.equal(view.suspended_story.scroll_top, 420);

    // 2. While on desktop, user selects storyB in the same feed.
    ctx.NEWSBLUR.reader.active_story = storyB;
    view.story_selected(storyB, true);
    assert.equal(view.suspended_story, null);

    // 3. Narrow window back to mobile: must open storyB at scrollTop 0, not stale storyA at 420.
    currentScroller = { scrollTop: 0 };
    view.activate();
    assert.deepEqual(opened, ['10:storyB']);
    assert.equal(currentScroller.scrollTop, 0);
    assert.equal(tagged[0].hash, '10:storyB');

    // 4. Widening and narrowing back without changing desktop selection still restores scroll position.
    currentScroller = { scrollTop: 310 };
    view.deactivate();
    assert.equal(view.suspended_story.story_hash, '10:storyB');
    currentScroller = { scrollTop: 0 };
    view.activate();
    assert.deepEqual(opened, ['10:storyB', '10:storyB']);
    assert.equal(currentScroller.scrollTop, 310);
});

test('Timeless Reads uses an independent mark-read-on-scroll preference defaulting to off', () => {
    const readerSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/reader/reader.js'),
        'utf8'
    );
    const startIdx = readerSrc.indexOf('is_timeless_feed: function (feed_id)');
    const endIdx = readerSrc.indexOf('open_timeless_stories: function (options)', startIdx);
    assert.ok(startIdx !== -1 && endIdx > startIdx, 'Found timeless mark-read-on-scroll helpers in reader.js');
    const snippet = '({ ' + readerSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + ' })';

    const prefs = {
        mark_read_on_scroll_titles: true,
        timeless_mark_read_on_scroll_titles: false
    };
    const helpers = vm.runInNewContext(snippet, {
        _: {
            isString: (v) => typeof v === 'string',
            string: { startsWith: (s, prefix) => s.startsWith(prefix) }
        },
        NEWSBLUR: {
            assets: {
                preference(key, val) {
                    if (val !== undefined) prefs[key] = val;
                    return prefs[key];
                }
            }
        }
    });

    // Global is true, but Timeless root and every Dewey topic default to Leave unread (false).
    helpers.active_feed = 'trending:timeless_reads';
    assert.equal(helpers.mark_read_on_scroll_preference_key(), 'timeless_mark_read_on_scroll_titles');
    assert.equal(helpers.is_mark_read_on_scroll_titles(), false);
    assert.equal(helpers.is_mark_read_on_scroll_titles('timeless:cities'), false);
    assert.equal(helpers.is_mark_read_on_scroll_titles('feed:42'), true);

    // Turning Timeless on leaves the global preference untouched; turning global off leaves Timeless on.
    prefs[helpers.mark_read_on_scroll_preference_key('timeless:ai')] = true;
    assert.equal(helpers.is_mark_read_on_scroll_titles('trending:timeless_reads'), true);
    assert.equal(helpers.is_mark_read_on_scroll_titles('timeless:history'), true);
    prefs[helpers.mark_read_on_scroll_preference_key('feed:42')] = false;
    assert.equal(helpers.is_mark_read_on_scroll_titles('feed:42'), false);
    assert.equal(helpers.is_mark_read_on_scroll_titles('timeless:cities'), true);
});

test('TimelessFilterView recent searches dropdown filters, selects via keyboard, and soft-deletes', () => {
    const src = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    const updated_filters = [];
    const delete_calls = [];

    function makeEl(tag, attrs = {}, children = []) {
        const node = {
            tag,
            attrs: { ...attrs },
            classes: new Set((attrs.className || '').split(/\s+/).filter(Boolean)),
            children: [],
            textContent: '',
            value: attrs.value || '',
            addClass(c) { this.classes.add(c); return this; },
            removeClass(c) { this.classes.delete(c); return this; },
            hasClass(c) { return this.classes.has(c); },
            attr(k, v) {
                if (v === undefined) return this.attrs[k];
                this.attrs[k] = String(v);
                return this;
            },
            val(v) {
                if (v === undefined) return this.value;
                this.value = String(v);
                return this;
            },
            text(t) { this.textContent = String(t); return this; },
            empty() { this.children = []; return this; },
            append(...items) {
                for (const it of items.flat()) {
                    if (it) this.children.push(it);
                }
                return this;
            }
        };
        if (Array.isArray(children)) {
            node.append(...children);
        } else if (typeof children === 'string') {
            node.textContent = children;
        }
        return node;
    }

    const $input = makeEl('input', { className: 'NB-timeless-search-input', value: '' });
    const $dropdown = makeEl('div', { className: 'NB-timeless-search-dropdown' });

    const $ = (target) => target;
    $.trim = (s) => String(s || '').trim();
    $.make = (tag, attrs, children) => makeEl(tag, attrs, children);

    const context = {
        Date: { now: () => 1000 },
        document: { hidden: false },
        window: {},
        navigator: {},
        gettext: (s) => s,
        $: $,
        _: {
            extend: Object.assign,
            each: (arr, fn) => (arr || []).forEach(fn),
            map: (arr, fn) => (arr || []).map(fn),
            filter: (arr, fn) => (arr || []).filter(fn),
            isString: (v) => typeof v === 'string'
        },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: {
            Globals: { is_authenticated: true, is_archive: true },
            assets: {
                timeless_meta: {
                    recent_searches: [
                        { query: 'why housing became unaffordable', semantic_active: true, result_count: 12 },
                        { query: 'typography and book craft', semantic_active: true, result_count: 9 }
                    ]
                },
                delete_timeless_search_history(params, cb) {
                    delete_calls.push(params);
                    if (cb) cb({ code: 1, recent_searches: context.NEWSBLUR.assets.timeless_meta.recent_searches });
                }
            },
            reader: {
                update_timeless_filter(patch) {
                    updated_filters.push(patch);
                }
            },
            Views: {}
        }
    };

    vm.runInNewContext(src, context);
    const view = Object.create(context.NEWSBLUR.Views.TimelessFilterView);
    view.initialize();
    view.$ = (sel) => {
        if (sel === '.NB-timeless-search-input') return $input;
        if (sel === '.NB-timeless-search-dropdown') return $dropdown;
        return makeEl('div');
    };

    // Focus opens dropdown with both recent searches.
    view.open_recent_searches();
    assert.equal(view.recent_open, true);
    assert.equal($dropdown.hasClass('NB-open'), true);
    assert.equal($dropdown.children.length, 3); // header + 2 rows

    // Typing narrows the list case-insensitively.
    $input.val('CRAFT');
    view.filter_recent_searches();
    assert.equal($dropdown.children.length, 2); // header + 1 row

    // ArrowDown highlights the match and Enter submits it cleanly.
    let prevented = false;
    view.keydown_search_input({ which: 40, stopPropagation() {}, preventDefault() { prevented = true; } });
    assert.equal(prevented, true);
    assert.equal(view.recent_active_index, 0);

    view.keydown_search_input({ which: 13, stopPropagation() {}, preventDefault() {} });
    assert.deepEqual(JSON.parse(JSON.stringify(updated_filters)), [{ query: 'typography and book craft' }]);
    assert.equal(view.recent_open, false);

    // Removing one entry optimistically drops it and calls delete_timeless_search_history.
    $input.val('');
    view.open_recent_searches();
    view.remove_recent_search({
        preventDefault() {},
        stopPropagation() {},
        currentTarget: makeEl('button', { 'data-query': 'why housing became unaffordable' })
    });
    assert.deepEqual(JSON.parse(JSON.stringify(delete_calls)), [{ query: 'why housing became unaffordable' }]);
    assert.deepEqual(
        Array.from(context.NEWSBLUR.assets.timeless_meta.recent_searches, (i) => i.query),
        ['typography and book craft']
    );
    assert.equal(view.recent_open, true);

    // Clear removes remaining entries and closes the dropdown.
    view.clear_recent_searches({ preventDefault() {}, stopPropagation() {} });
    assert.equal(delete_calls.length, 2);
    assert.deepEqual(JSON.parse(JSON.stringify(delete_calls[1])), { clear_all: 'true' });
    assert.equal(view.recent_open, false);
    assert.equal(context.NEWSBLUR.assets.timeless_meta.recent_searches.length, 0);

    // Unauthenticated users never see recent searches.
    context.NEWSBLUR.assets.timeless_meta.recent_searches = [{ query: 'leaked' }];
    context.NEWSBLUR.Globals.is_authenticated = false;
    view.open_recent_searches();
    assert.equal(view.recent_open, false);
});

test('Collapsing a selected Timeless story flushes active dwell tracking immediately', () => {
    const detailSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/story_detail_view.js'),
        'utf8'
    );
    const startIdx = detailSrc.indexOf('toggle_selected: function (model, selected, options)');
    const endIdx = detailSrc.indexOf('toggle_starred:', startIdx);
    assert.ok(startIdx !== -1 && endIdx > startIdx, 'Found toggle_selected in story_detail_view.js');
    const snippet = '({ ' + detailSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + ' })';

    const trackerEnv = loadTimelessTracker();
    const story = {
        _selected: true,
        get(key) {
            if (key === 'timeless') return { theme: 'ai' };
            if (key === 'story_hash') return '2851:inline1';
            if (key === 'selected') return this._selected;
            return false;
        }
    };

    const view = vm.runInNewContext(snippet, {
        _: { defer: () => {}, bind: (fn, ctx) => fn.bind(ctx) },
        NEWSBLUR: {
            timeless_tracker: trackerEnv.tracker,
            motion: { article_parts() {}, pause_parts() {} },
            assets: { preference: () => false },
            app: {
                taskbar_info: { hide_stories_error() {} },
                story_list: { scroll_to_selected_story() {} }
            },
            reader: { story_view: 'feed', flags: {}, switch_to_correct_view() {} }
        }
    });
    view.model = story;
    view.el = {};
    view.$el = { toggleClass() {} };
    view.update_sideoptions_sticky_state = () => {};

    view.toggle_selected(story, true, {});
    trackerEnv.advance(1000);

    // User clicks the title again to collapse the inline article, then sits idle for 60s.
    story._selected = false;
    view.toggle_selected(story, false, {});
    trackerEnv.advance(60000);
    trackerEnv.tracker.flush(false);

    assert.equal(trackerEnv.sent.length, 1);
    assert.equal(trackerEnv.sent[0].story_hash, '2851:inline1');
    assert.equal(trackerEnv.sent[0].dwell_ms, 1000);
});

test('show_only_selected_story preserves the Full-layout Timeless filter bar', () => {
    const listSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/story_list_view.js'),
        'utf8'
    );
    const startIdx = listSrc.indexOf('show_only_selected_story: function (model)');
    const endIdx = listSrc.indexOf('show_no_more_stories: function ()', startIdx);
    assert.ok(startIdx !== -1 && endIdx > startIdx, 'Found show_only_selected_story in story_list_view.js');
    const snippet = '({ ' + listSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + ' })';

    const calls = [];
    const view = vm.runInNewContext(snippet, {
        _: {
            contains: (arr, v) => arr.includes(v),
            bind: (fn, ctx) => fn.bind(ctx)
        },
        NEWSBLUR: {
            assets: {
                preference: (k) => k === 'feed_view_single_story',
                view_setting: () => 'full'
            },
            reader: { active_feed: 'trending:timeless_reads' }
        }
    });
    const story = {
        get: (k) => k === 'selected',
        story_view: {
            el: { tag: 'story' },
            setElement() {},
            render() { calls.push('render_story'); }
        }
    };
    view.collection = { any: (fn) => fn(story) };
    view.clear_explainer = () => {};
    view.show_no_more_stories = () => {};
    view.$el = { html() { calls.push('replace_html'); } };
    view.timeless_filter_view = { $el: { detach() { calls.push('detach_filter'); } } };
    view.render_timeless_filter_bar = () => calls.push('remount_filter');

    view.show_only_selected_story(story);
    assert.deepEqual(calls, ['detach_filter', 'replace_html', 'render_story', 'remount_filter']);
});

test('reload_timeless_stories flushes tracker and clears active_story before fetching replacements', () => {
    const readerSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/reader/reader.js'),
        'utf8'
    );
    const startIdx = readerSrc.indexOf('reload_timeless_stories: function ()');
    const endIdx = readerSrc.indexOf('_handle_timeless_stories_error: function ()', startIdx);
    assert.ok(startIdx !== -1 && endIdx > startIdx, 'Found reload_timeless_stories in reader.js');
    const snippet = '({ ' + readerSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + ' })';

    let flushed = 0;
    let deselected = false;
    let fetched = false;
    const readerObj = vm.runInNewContext(snippet, {
        _: { bind: (fn, ctx) => fn.bind(ctx) },
        NEWSBLUR: {
            timeless_tracker: { flush() { flushed += 1; } },
            assets: {
                stories: { no_more_stories: true },
                view_setting: () => 'split'
            },
            reader: { active_feed: 'trending:timeless_reads' },
            app: {
                story_titles: { show_loading() {} },
                story_list: { show_loading() {} },
                taskbar_info: { hide_stories_error() {} }
            }
        }
    });
    readerObj.active_feed = 'trending:timeless_reads';
    readerObj.timeless_state = { sort: 'shuffle' };
    readerObj.flags = {};
    readerObj.counts = {};
    readerObj.is_timeless_feed = () => true;
    readerObj.active_story = {
        set(k, v) { if (k === 'selected' && v === false) deselected = true; }
    };
    readerObj.model = {
        cancel_story_pages() {},
        fetch_timeless_stories() { fetched = true; }
    };
    readerObj.post_open_timeless_stories = () => {};
    readerObj._handle_timeless_stories_error = () => {};

    readerObj.reload_timeless_stories();
    assert.equal(flushed, 1);
    assert.equal(deselected, true);
    assert.equal(readerObj.active_story, null);
    assert.equal(fetched, true);
});

test('fetch_dashboard_stories routes saved Timeless searches to /timeless/stories with theme and query', () => {
    const assetSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/common/assetmodel.js'),
        'utf8'
    );
    const startIdx = assetSrc.indexOf('dashboard_target_river_id: function (river_id)');
    const endIdx = assetSrc.indexOf('fetch_timeless_stories: function', startIdx);
    assert.ok(startIdx !== -1 && endIdx > startIdx, 'Found dashboard routing helpers in assetmodel.js');
    const snippet = '({ ' + assetSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + '\n})';

    const requests = [];
    const addedFeeds = [];
    const model = vm.runInNewContext(snippet, {
        $: { extend: Object.assign },
        _: {
            isString: (v) => typeof v === 'string',
            any: (arr, fn) => arr.some(fn),
            each: (arr, fn) => (arr || []).forEach(fn),
            string: { startsWith: (s, p) => String(s || '').startsWith(p) }
        },
        NEWSBLUR: {
            Globals: { is_premium: true, is_authenticated: true },
            assets: { view_setting: () => 5 }
        }
    });
    model.view_setting = () => 'all';
    model.get_feed = () => null;
    model.feeds = { add: (feeds) => addedFeeds.push(...feeds) };
    model.make_request = (url, params, cb) => {
        requests.push({ url, params: JSON.parse(JSON.stringify(params)) });
        cb({ stories: [], feeds: [{ id: 10 }] });
    };
    const dashboardStories = {
        reset() {},
        limit_visible_on_dashboard() {},
        trigger() {}
    };

    model.fetch_dashboard_stories(
        'search:timeless:design:typography',
        [1, 2],
        1,
        dashboardStories,
        { query: 'typography', limit: 5 },
        () => {}
    );

    assert.equal(requests.length, 1);
    assert.equal(requests[0].url, '/timeless/stories');
    assert.equal(requests[0].params.theme, 'design');
    assert.equal(requests[0].params.query, 'typography');
    assert.equal(addedFeeds[0].temp, true);
});

test('timeless_tracker binds desktop .NB-feed-stories-container and .NB-text-view and tracks depth', () => {
    const filterSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    const boundSelectors = [];
    const context = {
        Date,
        document: { hidden: false, hasFocus: () => true },
        window: {},
        navigator: {},
        gettext: (s) => s,
        $: (sel) => {
            if (typeof sel === 'string') boundSelectors.push(sel);
            return { on() {}, off() {} };
        },
        _: { extend: Object.assign },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: { Globals: { is_authenticated: true }, assets: {}, reader: {}, Views: {}, app: {} }
    };
    vm.runInNewContext(filterSrc, context);
    const tracker = context.NEWSBLUR.timeless_tracker;
    tracker._bind_scroll();
    assert.ok(
        boundSelectors.some((s) => s.includes('.NB-feed-stories-container') && s.includes('.NB-text-view')),
        'must bind actual desktop scroll containers'
    );

    const storyEl = { getBoundingClientRect: () => ({ top: -500, bottom: 500, height: 1000 }) };
    const containerEl = {
        classList: { contains: (c) => c === 'NB-feed-stories-container' },
        contains: (node) => node === storyEl,
        getBoundingClientRect: () => ({ top: 0, height: 500 }),
        clientHeight: 500
    };
    tracker.start_reading({
        get: (k) => (k === 'story_hash' ? '1:abc' : k === 'timeless' ? { theme: 'ai' } : false),
        story_view: { el: storyEl }
    });
    tracker._record_scroll_depth(containerEl);
    assert.equal(tracker.current.max_depth, 1);
});

test('TimelessFilterView rotates an active filter pill directly to mute and drops it from timeless_state.tags', () => {
    const filterSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    const posted = [];
    const context = {
        Date,
        document: { hidden: false },
        window: {},
        navigator: {},
        gettext: (s) => s,
        $: (target) => ({ data: (key) => target[key] }),
        _: {
            extend: Object.assign,
            clone: (v) => (Array.isArray(v) ? v.slice() : Object.assign({}, v)),
            reject: (arr, fn) => arr.filter((x) => !fn(x)),
            any: (arr, fn) => arr.some(fn)
        },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: {
            Globals: { is_authenticated: true, is_archive: true },
            assets: {
                timeless_meta: { profile: { boosted_themes: [], muted_themes: [], custom_interests: [] } },
                update_timeless_interests(payload) { posted.push(payload); }
            },
            reader: { timeless_state: { tags: ['Compilers', 'Craft'] } },
            Views: {}
        }
    };
    vm.runInNewContext(filterSrc, context);
    const view = Object.assign({}, context.NEWSBLUR.Views.TimelessFilterView, { render() {} });
    view.click_pill({
        preventDefault() {},
        currentTarget: { label: 'Compilers', status: 'filter', mode: 'boost' }
    });
    assert.deepEqual(JSON.parse(JSON.stringify(posted[0])), { label: 'Compilers', mode: 'mute', action: 'toggle' });
    assert.deepEqual(JSON.parse(JSON.stringify(context.NEWSBLUR.reader.timeless_state.tags)), ['Craft']);
});

test('DashboardRiverView loads saved Timeless searches even when user has zero RSS subscriptions', () => {
    const dashSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/dashboard_river_view.js'),
        'utf8'
    );
    const startIdx = dashSrc.indexOf('load_stories: function (options)');
    const endIdx = dashSrc.indexOf('post_load_stories: function (data)', startIdx);
    assert.ok(startIdx !== -1 && endIdx > startIdx, 'Found load_stories in dashboard_river_view.js');
    const snippet = '({ ' + dashSrc.slice(startIdx, endIdx).trim().replace(/,\s*$/, '') + '\n})';

    const fetched = [];
    const obj = vm.runInNewContext(snippet, {
        _: {
            extend: Object.assign,
            bind: (fn) => fn,
            string: { startsWith: (s, p) => String(s || '').startsWith(p) }
        },
        NEWSBLUR: {
            assets: {
                get_feed: () => ({ get: (k) => (k === 'query' ? 'urbanism' : 'timeless:cities') }),
                dashboard_target_river_id: () => 'timeless:cities',
                fetch_dashboard_stories: (riverId, feeds) => fetched.push({ riverId, feeds })
            },
            app: { taskbar_info: { show_stories_error() {} } }
        }
    });
    obj.model = { get: () => 'search:timeless:cities:urbanism' };
    obj.options = { dashboard_stories: [] };
    obj.is_starred_river = () => false;
    obj.feeds = () => [];
    obj.$stories = { length: 1 };
    obj.story_titles = { show_loading() {} };
    obj.setup_dashboard_refresh = () => {};

    obj.load_stories();
    assert.equal(fetched.length, 1);
    assert.equal(fetched[0].riverId, 'search:timeless:cities:urbanism');
});

test('TimelessFilterView keeps Themes drawer collapsed by default even when active interests exist', () => {
    const filterSrc = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    const createdNodes = [];
    const makeStubEl = (tag, attrs) => {
        const node = { tag, attrs: attrs || {}, text() { return node; }, html() { return node; }, empty() { return node; }, append() { return node; } };
        createdNodes.push(node);
        return node;
    };
    const $ = () => makeStubEl('query');
    $.make = makeStubEl;
    $.trim = (s) => String(s || '').trim();
    const context = {
        Date,
        document: { hidden: false },
        window: {},
        navigator: {},
        gettext: (s) => s,
        $: $,
        _: {
            extend: Object.assign,
            keys: Object.keys,
            each: (arr, fn) => (arr || []).forEach(fn),
            map: (arr, fn) => (arr || []).map(fn),
            filter: (arr, fn) => (arr || []).filter(fn),
            contains: (arr, v) => (arr || []).includes(v),
            clone: (v) => (Array.isArray(v) ? v.slice() : Object.assign({}, v))
        },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: {
            Globals: { is_authenticated: true, is_archive: true },
            assets: {
                timeless_meta: {
                    profile: { boosted_themes: ['AI', 'Cities'], muted_themes: ['Games'], custom_interests: [] },
                    starter_pills: ['AI', 'Cities', 'Games']
                }
            },
            reader: { timeless_state: { sort: 'for_you', reading_time: 'all', query: '', tags: [] } },
            Views: {}
        }
    };
    vm.runInNewContext(filterSrc, context);
    const view = Object.assign({}, context.NEWSBLUR.Views.TimelessFilterView, {
        $el: makeStubEl('root'),
        $: () => makeStubEl('query')
    });
    view.initialize();
    view.render();

    const drawer = createdNodes.find((n) => n.attrs.className && n.attrs.className.includes('NB-timeless-pills-drawer'));
    assert.ok(drawer, 'rendered Themes drawer');
    assert.ok(!drawer.attrs.className.includes('NB-open'), 'Themes drawer must start collapsed even with active interests');
});
