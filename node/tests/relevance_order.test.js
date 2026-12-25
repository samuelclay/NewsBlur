const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// relevance_order.test.js: the rules run with gettext's English, as the page runs them with the language's.
globalThis.gettext = text => text;
globalThis.ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
globalThis.interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

const press = require('../../media/js/newsblur/common/relevance_press.js');
const rules = require('../../media/js/newsblur/common/relevance_order.js');

// relevance_order.test.js: NEWSBLUR.Globals as templates/base.html writes them for each plan.
const FREE = { is_premium: false, is_archive: false, is_pro: false };
const PREMIUM = { is_premium: true, is_archive: false, is_pro: false };
const ARCHIVE = { is_premium: true, is_archive: true, is_pro: false };
const PRO = { is_premium: true, is_archive: true, is_pro: true };
const NOW_SECONDS = 1796100000;

test('Relevance is offered on a person\'s own sites and folders, here and in a dashboard module, and nowhere else', () => {
    const offered = [[627], ['627'], ['river:'], ['river:infrequent'], ['river:Port and Shipping'],
        ['river:Harbor Dispatch', { river_view: true }], ['river:', {}, true], ['river:Reading', {}, true], ['feed:627', {}, true]];
    for (const [feed_id, flags, on_dashboard] of offered) {
        assert.equal(rules.offers_relevance(feed_id, flags, on_dashboard), true, String(feed_id));
    }

    // Saved stories, Read stories, blurblogs, the global shared stories, trending, the Daily Briefing, the archive,
    // a site tried before following it and search results keep Newest first and Oldest.
    const others = [['starred', { starred_view: true }], ['saved:Recipes', { starred_view: true }], ['read'],
        ['river:global', { social_view: true }], ['river:blurblogs', { social_view: true }], ['social:19:maya', { social_view: true }],
        ['trending:well_read', { trending_view: true }], ['river:daily-briefing', { briefing_view: true }],
        ['archive', { archive_view: true }], [310, { showing_feed_in_tryfeed_view: true }], [627, { search: 'harbor' }],
        ['river:', { searching: true, search: 'ferry' }], [null], ['river:global', {}, true], ['social:19', {}, true],
        ['trending:long_reads', {}, true], ['search:river:Reading:ferry', {}, true], ['starred', {}, true], [627, {}, true]];
    for (const [feed_id, flags, on_dashboard] of others) {
        assert.equal(rules.offers_relevance(feed_id, flags, on_dashboard), false, String(feed_id));
    }
});

test('the order control shows the order the list was served in, and Newest first for an account without the plan', () => {
    for (const globals of [ARCHIVE, PRO]) {
        assert.equal(rules.shown_order('relevance', globals), 'relevance');
        assert.equal(rules.shown_order('relevance', globals, 'relevance'), 'relevance');
        // A search, a filter view: asked for Relevance and served by date.
        assert.equal(rules.shown_order('relevance', globals, 'newest'), 'newest');
    }
    // An account that lost the plan with Relevance saved, and one that never had it.
    for (const globals of [FREE, PREMIUM, undefined]) {
        assert.equal(rules.shown_order('relevance', globals), 'newest');
        assert.equal(rules.asks_relevance('relevance', globals), false);
    }
    assert.deepEqual(['newest', 'oldest', undefined].map(order => rules.shown_order(order, PRO)), ['newest', 'oldest', 'newest']);
    assert.deepEqual([rules.default_orders(PREMIUM), rules.default_orders(ARCHIVE)],
        [['newest', 'oldest'], ['newest', 'oldest', 'relevance']]);
});

// relevance_order.test.js: maya's reader on the reader's own models/stories.js, common/assetmodel.js and
// reader/reader.js, as node/tests/relevance_press.test.js loads them, with a folder open. Every request waits in
// requests until a test answers it.
function reader_page(globals, view_settings, preferences) {
    const NEWSBLUR = {
        Models: {}, Collections: {}, Views: {}, app: {},
        Globals: Object.assign({ is_authenticated: true, user_id: 23 }, globals),
        Preferences: Object.assign({ read_story_delay: -1, default_read_filter: 'unread', default_order: 'newest',
            view_settings: view_settings || {} }, preferences),
        log() {}, reader: { flags: { river_view: true, social_view: false }, active_feed: 'river:Port and Shipping' },
        // relevance_order.test.js: reader/reader_utils.js days_back_to_timestamp, with now fixed at NOW_SECONDS.
        utils: { compute_story_score: () => 0, days_back_to_timestamp: days => (days > 365 ? days : NOW_SECONDS - (days || 0) * 86400) },
    };
    const requests = [];
    const group = name => ({ add: request => requests.push(Object.assign(request, { group: name })), clear() {} });
    // relevance_order.test.js: $(selector) answers a stand-in that takes the classes the reader adds.
    const chain = { addClass() { return chain; }, removeClass() { return chain; } };
    const jquery = Object.assign(() => chain, {
        extend: Object.assign, isFunction: fn => typeof fn === 'function', toJSON: JSON.stringify,
        manageAjax: { create: name => group(name) },
    });
    const context = vm.createContext({
        NEWSBLUR, clearTimeout() {}, setTimeout() {}, gettext, ngettext, interpolate,
        $: jquery, jQuery: jquery, window: { addEventListener() {} },
    });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/underscore.string.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/classifier_filter_utils.js', 'newsblur/common/relevance_order.js',
        'newsblur/common/relevance_press.js', 'newsblur/common/team_read_status.js', 'newsblur/models/stories.js', 'newsblur/common/assetmodel.js',
        'newsblur/reader/reader.js']) {
        vm.runInContext(read('media/js/' + source), context);
    }
    NEWSBLUR.Collections.Comments = context.Backbone.Collection;
    const groups = {};
    for (const name of ['queue', 'feed', 'feed_page', 'dashboard', 'rapid']) groups[name] = group(name);
    const assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories: new NEWSBLUR.Collections.Stories([]), queued_read_stories: {}, pending_unread_requests: {},
        get_feed: () => undefined, get_friend_feeds: () => [], ajax: groups, team_sites: {}, classifiers: {},
        feeds: { add() {} }, user_profiles: { _byId: {}, add() {} }, team_former_readers: {},
    });
    NEWSBLUR.assets = assets;
    const reader = Object.assign(Object.create(NEWSBLUR.Reader.prototype), NEWSBLUR.reader, { model: assets });
    NEWSBLUR.reader = reader;
    const ends = [];
    assets.stories.on('no_more_stories', () => ends.push(assets.stories.length));
    return {
        NEWSBLUR, assets, reader, requests, ends, context,
        river_pages: () => requests.filter(request => request.url == '/reader/river_stories'),
        answer(request, body) { request.answered = true; request.success(body); },
        // relevance_order.test.js: the reader asks for a page of the open folder as load_page_of_feed_stories does.
        load_page(page, callback, error_callback) {
            assets.fetch_river_stories(reader.active_feed, [627, 109], page, { infrequent: false },
                callback || (() => {}), error_callback || (() => { throw new Error('error box'); }), page == 1);
        },
    };
}

const story = (story_hash, tier, rank, extra) => Object.assign({ id: story_hash, story_hash, story_feed_id: parseInt(story_hash, 10),
    story_timestamp: String(1796000000 - rank), read_status: 0, relevance_tier: tier, relevance_rank: 400000000000000 - rank }, extra);
const page_answer = (stories, cursor, extra) => Object.assign({ code: 1, order: 'relevance', relevance_snapshot: 'b6339ee6eb',
    relevance_cursor: cursor, relevance_counts: { '2': 2, '1': 1, '0': 0, '-1': 0, '-2': 1 }, relevance_hidden: 1,
    relevance_older: false, relevance_unranked: 0, relevance_ranking: 0, stories }, extra);
const relevance_keys = data => Object.keys(data).filter(key => key.indexOf('relevance_') === 0).sort();

test('a list in relevance order names its snapshot and cursor on every later page with the sites it was opened with, and stops where the cursor does', () => {
    const page = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'relevance' } });

    page.load_page(1);
    const first = page.river_pages()[0];
    assert.deepEqual([first.data.order, first.data.page, relevance_keys(first.data)], ['relevance', 1, []]);
    page.answer(first, page_answer([story('627:a1', 2, 1), story('627:a2', 2, 2)], '399999999999998:627:a2'));
    assert.equal(page.assets.stories.served_order, 'relevance');
    assert.deepEqual(plain(page.assets.stories.pluck('story_hash')), ['627:a1', '627:a2']);

    page.load_page(2);
    const second = page.river_pages()[1];
    assert.deepEqual(plain([second.data.order, second.data.relevance_snapshot, second.data.relevance_cursor, second.data.feeds,
        second.data.read_filter, second.data.infrequent, second.data.page]),
    ['relevance', 'b6339ee6eb', '399999999999998:627:a2', [627, 109], 'unread', false, 2]);
    assert.deepEqual(page.ends, []);

    // The last page brings stories and no cursor: the list ends there.
    page.answer(second, page_answer([story('109:b1', 1, 3), story('109:b2', -2, 4)], null));
    assert.deepEqual(plain(page.assets.stories.pluck('story_hash')), ['627:a1', '627:a2', '109:b1', '109:b2']);
    assert.deepEqual([page.assets.stories.no_more_stories, page.ends], [true, [4]]);
});

test('an account that never chose Relevance asks for its lists exactly as before, and one without the plan is served Newest first with nothing kept', () => {
    for (const [globals, saved] of [[PRO, 'newest'], [ARCHIVE, 'oldest'], [PREMIUM, 'newest'], [FREE, 'oldest']]) {
        const page = reader_page(globals, { 'river:Port and Shipping': { o: saved } });
        page.load_page(1);
        page.answer(page.river_pages()[0], { code: 1, stories: [story('627:a1', 0, 1)] });
        page.load_page(2);
        assert.deepEqual(page.river_pages().map(request => [request.data.order, relevance_keys(request.data)]),
            [[saved, []], [saved, []]]);
        assert.deepEqual([page.assets.stories.relevance, page.assets.stories.served_order], [undefined, undefined]);
    }

    // An account that lost the plan with Relevance saved sends its saved order alone and is served Newest first.
    const lost = reader_page(PREMIUM, { 'river:Port and Shipping': { o: 'relevance' } });
    lost.load_page(1);
    lost.answer(lost.river_pages()[0], { code: 1, order: 'newest', stories: [story('627:a1', 0, 1)] });
    lost.load_page(2);
    assert.deepEqual(lost.river_pages().map(request => relevance_keys(request.data)), [[], []]);
    assert.equal(lost.assets.stories.relevance, undefined);
    assert.equal(rules.shown_order(lost.assets.view_setting('river:Port and Shipping', 'order'), PREMIUM), 'newest');
    assert.equal(lost.NEWSBLUR.Preferences.view_settings['river:Port and Shipping'].o, 'relevance');
});

test('a list asking for Relevance and served by date pages by date, and a refused page ends the list with no error', () => {
    // A filter view asks for Relevance and is served by date: no snapshot, no cursor, the control shows Newest.
    const by_date = reader_page(PRO, { 'river:Port and Shipping': { o: 'relevance' } });
    by_date.load_page(1);
    by_date.answer(by_date.river_pages()[0], { code: 1, order: 'newest', stories: [story('627:a1', 0, 1)] });
    by_date.load_page(2);
    assert.deepEqual([by_date.assets.stories.served_order, by_date.assets.stories.relevance], ['newest', null]);
    assert.deepEqual(relevance_keys(by_date.river_pages()[1].data), []);
    assert.equal(rules.shown_order('relevance', PRO, by_date.assets.stories.served_order), 'newest');

    // A snapshot that expired between pages: the page is refused, the list ends where it is, and no error is drawn.
    const expired = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'relevance' } });
    const answered = [];
    expired.load_page(1);
    expired.answer(expired.river_pages()[0], page_answer([story('627:a1', 2, 1)], '399999999999999:627:a1'));
    expired.load_page(2, data => answered.push(data.relevance_reason));
    const refused = expired.river_pages()[1];
    refused.answered = true;
    refused.success({ code: -1, message: 'Refresh to see the latest order.', relevance_reason: 'snapshot_expired',
        stories: [], has_more: false, order: 'relevance' });
    assert.deepEqual(answered, ['snapshot_expired']);
    assert.deepEqual(plain([expired.assets.stories.relevance.refused, expired.assets.stories.no_more_stories,
        expired.assets.stories.pluck('story_hash')]), ['snapshot_expired', true, ['627:a1']]);
});

test('Relevance as the default order opens a site or folder without a setting of its own in it, and leaves the lists that don\'t offer it in Newest first', () => {
    const page = reader_page(ARCHIVE, { 'river:Reading': { o: 'oldest' } }, { default_order: 'relevance' });
    const order = feed_id => page.assets.view_setting(feed_id, 'order');
    assert.deepEqual(['river:Port and Shipping', 'river:', 'river:infrequent', 627].map(order),
        ['relevance', 'relevance', 'relevance', 'relevance']);
    assert.equal(order('river:Reading'), 'oldest');
    assert.deepEqual(['starred', 'read', 'river:global', 'river:blurblogs', 'social:19', 'trending:well_read'].map(order),
        ['newest', 'newest', 'newest', 'newest', 'newest', 'newest']);
});

// relevance_order.test.js: the feed options popover (views/feed_options_popover.js) on the reader page above, without
// its drawing: each element it asks for is a plain record of the classes, text and content it was given.
function order_popover(page, options) {
    const elements = {};
    const element = selector => elements[selector] || (elements[selector] = {
        selector, classes: {}, content: [], length: 1,
        toggleClass(name, on) { this.classes[name] = !!on; return this; },
        addClass(name) { this.classes[name] = true; return this; },
        removeClass(name) { this.classes[name] = false; return this; },
        text(value) { this.content = [value]; return this; },
        empty() { this.content = []; return this; },
        append(child) { this.content.push(child); return this; },
        find: sub => element(selector + ' ' + sub),
    });
    const NEWSBLUR = page.NEWSBLUR;
    page.context.$.make = (tag, attributes, children) => ({ tag, attributes, children });
    NEWSBLUR.ReaderPopover = { extend: methods => methods };
    NEWSBLUR.app.story_titles_header = { $: () => element('header') };
    NEWSBLUR.assets.preference = () => null;
    vm.runInContext(read('media/js/newsblur/views/feed_options_popover.js'), page.context);
    const calls = [];
    NEWSBLUR.reader.reload_feed = settings => calls.push(['reload_feed', settings]);
    NEWSBLUR.reader.open_premium_upgrade_modal = settings => calls.push(['upgrade', settings]);
    NEWSBLUR.FeedOptionsPopover.create = settings => calls.push(['popover', settings]);
    const popover = Object.assign(Object.create(NEWSBLUR.FeedOptionsPopover), {
        options: Object.assign({}, options), create_options: Object.assign({}, options), $: element,
        update_clustering_ui() {}, update_date_ui() {}, update_auto_mark_read_ui() {},
        close(callback) { calls.push(['close']); if (callback) callback(); },
    });
    popover.relevance_upsell = false;
    page.context.$ = Object.assign(target => (target && target.hasClass ? target : { closest: () => ({ length: 1 }) }), page.context.$);
    const event = name => ({ currentTarget: { hasClass: cls => cls == name }, preventDefault() {}, stopPropagation() {} });
    return {
        popover, calls, element,
        choose(order) { popover.change_view_setting(event('NB-view-setting-order-' + order)); },
        click(handler) { popover[handler](event()); },
        active: () => ['newest', 'oldest', 'relevance'].filter(order => element('.NB-view-setting-order-' + order).classes['NB-active']),
        line: () => JSON.stringify(element('.NB-relevance-order-line').content),
    };
}

test('choosing Relevance without the plan keeps the order and sends nothing, and offers Premium Archive, which the popover comes back to', () => {
    for (const globals of [FREE, PREMIUM]) {
        const page = reader_page(globals, { 'river:Port and Shipping': { o: 'oldest' } });
        const control = order_popover(page, { feed_id: 'river:Port and Shipping', anchor: '.NB-feedbar-options' });
        control.popover.show_correct_feed_view_options_in_menu();
        assert.deepEqual(control.active(), ['oldest']);

        control.choose('relevance');
        assert.deepEqual([page.requests.length, control.calls.length], [0, 0]);
        assert.equal(page.NEWSBLUR.Preferences.view_settings['river:Port and Shipping'].o, 'oldest');
        assert.deepEqual(control.active(), ['oldest']);
        assert.equal(control.element('.NB-view-setting-order-relevance').classes['NB-relevance-asking'], true);
        assert.match(control.line(), /Relevance sorts this list into five groups/);
        assert.match(control.line(), /Get Premium Archive/);

        // The offer opens the upgrade dialog on Relevance's row; closing it opens the popover again, still offering.
        control.click('open_relevance_upgrade');
        const upgrade = control.calls.find(call => call[0] == 'upgrade')[1];
        assert.equal(upgrade.highlight_feature, 'relevance');
        upgrade.on_closed();
        const again = control.calls.find(call => call[0] == 'popover');
        assert.deepEqual([again[1].feed_id, again[1].relevance_upsell], ['river:Port and Shipping', true]);
        assert.equal(page.requests.length, 0);
    }
});

test('choosing Relevance with the plan saves it as the list\'s order and loads the list again in it', () => {
    const page = reader_page(ARCHIVE, {});
    const control = order_popover(page, { feed_id: 'river:Port and Shipping' });
    control.popover.show_correct_feed_view_options_in_menu();
    assert.deepEqual([control.active(), control.line()], [['newest'], '[]']);

    control.choose('relevance');
    const saved = page.requests.filter(request => request.url == '/profile/set_view_setting');
    assert.deepEqual(plain(saved.map(request => [request.data.feed_id, request.data.feed_order_setting])),
        [['river:Port and Shipping', 'relevance']]);
    assert.equal(control.calls.filter(call => call[0] == 'reload_feed').length, 1);
    assert.deepEqual(control.active(), ['relevance']);
    assert.match(control.line(), /Most relevant first, and newest first inside each group/);
    assert.match(control.line(), /What relevance has learned/);
});

// =========================
// = The list in its groups =
// =========================

// relevance_order.test.js: a rank as apps/relevance/order.py rank_of makes it: the group first, then newest first.
const rank = (tier, timestamp, tie) => (tier + 2) * 100000000000000 + timestamp * 10000 + (tie || 0);
const placed = (story_hash, tier, timestamp, extra) => Object.assign({ id: story_hash, story_hash,
    story_feed_id: parseInt(story_hash, 10), story_timestamp: String(timestamp), read_status: 0, relevance_tier: tier,
    relevance_rank: rank(tier, timestamp) }, extra);
const RED = { intelligence: { feed: 0, author: -1, tags: 0, title: 0 } };
const GREEN = { intelligence: { feed: 0, author: 1, tags: 0, title: 0 } };

// relevance_order.test.js: maya's Port and Shipping opened in relevance order on the reader page above: its first
// page answered with these stories, the realtime and drawing parts the tests need stubbed, and stories scored by
// their intelligence as reader/reader_utils.js scores them.
function relevance_page(stories, answer, options) {
    options = options || {};
    const page = reader_page(options.globals || ARCHIVE, Object.assign({ 'river:Port and Shipping': Object.assign({ o: 'relevance' },
        options.collapsed ? { t: options.collapsed } : {}) }, options.view_settings));
    const NEWSBLUR = page.NEWSBLUR;
    NEWSBLUR.utils.compute_story_score = story => {
        const intelligence = story.get('intelligence') || {};
        const values = ['title', 'author', 'tags'].map(name => intelligence[name] || 0);
        return Math.max(...values) > 0 ? Math.max(...values) : Math.min(...values) < 0 ? Math.min(...values) : (intelligence.feed || 0);
    };
    const feeds = { 627: { id: 627, active: true }, 109: { id: 109, active: true } };
    page.assets.get_feed = feed_id => {
        const feed = feeds[parseInt(feed_id, 10)];
        return feed && { id: feed.id, get: name => feed[name], set: (name, value) => { feed[name] = value; } };
    };
    const drawn = [];
    NEWSBLUR.app.story_titles = { draw_relevance: () => drawn.push(1) };
    NEWSBLUR.app.new_stories_indicator = { show() {}, hide() {} };
    Object.assign(page.reader, {
        active_folder: { feed_ids_in_folder: () => [627, 109] }, locks: {}, cache: { river_feeds_with_unreads: [627, 109] },
        constants: { REALTIME_NEW_STORY_CAP: 20, REALTIME_NEW_STORY_MAX_HASHES: 100, REALTIME_NEW_STORY_FUTURE_TOLERANCE: 3600,
            REALTIME_NEW_STORY_BATCH_DELAY: 1000, REALTIME_NEW_STORY_MS_PER_SUBSCRIBER: 2, REALTIME_NEW_STORY_MAX_JITTER: 10000,
            REALTIME_NEW_STORY_ARRIVAL_HOLD: 1000 },
        $s: { $story_titles: [{}], $body: { hasClass: () => false } },
        team_mark_read_question: options.team_question || (() => null),
    });
    page.load_page(1);
    page.answer(page.river_pages()[0], page_answer(stories, answer && answer.cursor !== undefined ? answer.cursor : null,
        Object.assign({ relevance_snapshot: 'b6339ee6eb' }, answer)));
    page.state = () => page.assets.stories.relevance;
    page.drawn = drawn;
    page.feeds = feeds;
    return page;
}

const hashes = list => plain(list.map(story => (story.get ? story.get('story_hash') : story.story_hash)));

test('a list comes in its groups in the server\'s order, a group without stories has no header, and the bottom header says how many training hides', () => {
    const page = relevance_page([placed('627:a1', 2, 1796000100), placed('109:b1', 0, 1796000300),
        placed('109:b2', -2, 1796000400, RED), placed('627:a3', -2, 1796000050, RED)],
    { cursor: null, relevance_counts: { 2: 1, 1: 0, 0: 1, '-1': 0, '-2': 2 }, relevance_hidden: 2 });
    const groups = rules.groups(page.state(), page.assets.stories.models);
    assert.deepEqual(plain(groups.map(group => [group.tier, group.label, group.count, group.hidden, group.level])), [
        [2, 'Highly relevant', 1, null, 4],
        [0, 'Neutral', 1, null, 2],
        [-2, 'Not at all relevant', 2, '2 hidden by training', 0],
    ]);
    assert.equal(rules.hidden_text(1), '1 hidden by training');

    // Nothing is hidden or faded by the slider: every story is listed, and the reader's view score is the lowest.
    page.NEWSBLUR.Preferences.unread_view = 1;
    assert.equal(page.reader.get_unread_view_score(), -2);
    assert.deepEqual(hashes(page.assets.stories.visible()), ['627:a1', '109:b1', '109:b2', '627:a3']);
});

test('the groups\' counts follow reads, unreads, arrivals and a group marked read, and never go below zero or below what is loaded', () => {
    const page = relevance_page([placed('627:a1', 2, 1796000100), placed('627:a2', 2, 1796000090),
        placed('109:b2', -2, 1796000400, RED)],
    { cursor: '399999999999999:627:a2', relevance_counts: { 2: 5, 1: 0, 0: 0, '-1': 0, '-2': 1 }, relevance_hidden: 1 });
    const state = page.state();
    const count = () => {
        const tallied = rules.counts(state, page.assets.stories.models);
        return [tallied.counts[2], tallied.counts[-2], tallied.hidden];
    };
    assert.deepEqual(count(), [5, 1, 1]);

    page.assets.stories.get_by_story_hash('627:a1').set('read_status', 1);
    page.assets.stories.get_by_story_hash('109:b2').set('read_status', 1);
    assert.deepEqual(count(), [4, 0, 0]);
    page.assets.stories.get_by_story_hash('627:a1').set('read_status', 0);
    assert.deepEqual(count(), [5, 0, 0]);

    // An arrival's answer carries the new totals.
    rules.take_arrivals(state, { code: 1, relevance_counts: { 2: 6, 1: 0, 0: 0, '-1': 0, '-2': 1 }, relevance_hidden: 1 });
    assert.deepEqual(count(), [6, 0, 0]);

    // Stories a group's menu marked read before they loaded lower the count, and take that read as they load.
    rules.note_marked(state, [{ story_hash: '627:x1', tier: 2, hidden: false }, { story_hash: '627:x2', tier: 2, hidden: false }]);
    assert.deepEqual(count(), [4, 0, 0]);
    const marked_on_load = rules.note_stories(state, [placed('627:x1', 2, 1796000010)]);
    assert.equal(marked_on_load.length, 1);

    // A count never drops below zero, nor below the unread stories loaded in its group.
    rules.note_marked(state, [1, 2, 3, 4, 5, 6].map(n => ({ story_hash: '627:y' + n, tier: 2, hidden: false })));
    assert.deepEqual(count(), [2, 0, 0]);
    state.counts = { 2: 0, 1: 0, 0: 0, '-1': 0, '-2': 0 };
    assert.deepEqual(count(), [2, 0, 0]);
    page.assets.stories.each(story => story.set('read_status', 1));
    assert.deepEqual(count(), [0, 0, 0]);
});

test('collapsing a group saves only the person\'s collapsed groups and paging skips it; one opened again after the list paged past it is asked for alone and follows its own cursor', () => {
    const page = relevance_page([placed('627:a1', 2, 1796000100), placed('109:c1', 1, 1796000200)],
        { cursor: rank(1, 1796000200) + ':109:c1', relevance_counts: { 2: 1, 1: 4, 0: 3, '-1': 0, '-2': 2 } }, { collapsed: '-2' });
    const state = page.state();
    assert.deepEqual(plain(page.river_pages()[0].data.relevance_tiers), '2,1,0,-1');
    assert.deepEqual(plain(state.collapsed), { '-2': true });

    // The person collapses Highly relevant, which the list has paged past.
    state.collapsed[2] = true;
    page.assets.save_relevance_collapsed(state.place, state.collapsed);
    const saved = page.requests.filter(request => request.url == '/profile/set_view_setting');
    assert.deepEqual(plain(saved.map(request => request.data)), [{ feed_id: 'river:Port and Shipping', feed_relevance_collapsed_setting: '2,-2' }]);
    assert.equal(page.NEWSBLUR.Preferences.view_settings['river:Port and Shipping'].o, 'relevance');
    assert.deepEqual(hashes(page.assets.stories.visible()), ['109:c1']);

    page.load_page(2);
    assert.deepEqual(plain([page.river_pages()[1].data.relevance_tiers, page.river_pages()[1].data.relevance_cursor]),
        ['1,0,-1', rank(1, 1796000200) + ':109:c1']);

    // Opening the bottom group, which the list hasn't reached, asks nothing more: the next page names it.
    page.reader.open_relevance_group(-2);
    assert.equal(page.requests.filter(request => request.url == '/reader/river_stories').length, 2);
    // Opening Highly relevant again, which the list paged past, asks for it alone, from its top, with the snapshot.
    page.reader.open_relevance_group(2);
    const group_pages = () => page.river_pages().filter(request => request.data.relevance_tiers == '2');
    assert.deepEqual(plain([group_pages()[0].data.relevance_snapshot, 'relevance_cursor' in group_pages()[0].data,
        group_pages()[0].data.feeds, group_pages()[0].data.read_filter]), ['b6339ee6eb', false, [627, 109], 'unread']);
    page.answer(group_pages()[0], page_answer([placed('627:a1', 2, 1796000100), placed('627:a0', 2, 1796000110)],
        rank(2, 1796000100) + ':627:a1'));
    assert.deepEqual(hashes(page.assets.stories.models), ['627:a0', '627:a1', '109:c1']);
    page.reader.load_relevance_group_page(2);
    assert.equal(group_pages()[1].data.relevance_cursor, rank(2, 1796000100) + ':627:a1');
    page.answer(group_pages()[1], page_answer([], null));
    page.reader.load_relevance_group_page(2);
    assert.equal(group_pages().length, 2);
});

test('collapsed groups stay the person\'s own on a team folder when the team changes its order and when it clears its setting', () => {
    const page = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'newest', l: 'list' } });
    const assets = page.assets;
    const settings = () => plain(page.NEWSBLUR.Preferences.view_settings['river:Port and Shipping']);
    // The team sets the folder's order: the person's own setting goes underneath.
    assets.take_team_view_settings({ team_view_settings: { 'river:Port and Shipping': { o: 'relevance', l: 'list' } } });
    assert.equal(settings().o, 'relevance');

    assets.save_relevance_collapsed('river:Port and Shipping', { '-2': true, '-1': true });
    assert.equal(settings().t, '-1,-2');

    // The team changes the folder's order: the next feed list names the team's setting, without the person's groups.
    assets.take_team_view_settings({ team_view_settings: { 'river:Port and Shipping': { o: 'oldest', l: 'list' } } });
    assert.deepEqual([settings().o, settings().t], ['oldest', '-1,-2']);

    // The team clears its setting: the person's own comes back, with their collapsed groups.
    assets.take_team_view_settings({ team_view_settings: {} });
    assert.deepEqual([settings().o, settings().t], ['newest', '-1,-2']);
    assert.deepEqual(rules.collapsed_from(settings().t), { '-1': true, '-2': true });
});

test('mark read on scroll marks what the reader scrolled past, stories training hides included, and never a story in a collapsed group', () => {
    const page = relevance_page([placed('627:a1', 2, 1796000100), placed('109:c1', 1, 1796000200),
        placed('109:c2', 1, 1796000190), placed('109:b1', 0, 1796000300), placed('109:r1', -2, 1796000400, RED),
        placed('627:r2', -2, 1796000300, RED)], { cursor: null }, { collapsed: '1' });
    const stories = page.assets.stories.models;
    const story = hash => page.assets.stories.get_by_story_hash(hash);
    // The reader is on the second story training hides: everything above it is read except the collapsed group's.
    assert.deepEqual(hashes(rules.scroll_marks(page.state(), stories, story('627:r2'), false)), ['627:a1', '109:b1', '109:r1']);
    // At the bottom every unread story is read, but the collapsed group's stay unread.
    story('109:b1').set('read_status', 1);
    assert.deepEqual(hashes(rules.scroll_marks(page.state(), stories, null, true)), ['627:a1', '109:r1', '627:r2']);
});

test('next unread goes group by group and skips collapsed groups, and next and previous follow the list', () => {
    const page = relevance_page([placed('109:old', 2, 1795000000), placed('627:c1', 1, 1796000200),
        placed('109:new', 0, 1796009999), placed('109:r1', -2, 1796000400, RED)], { cursor: null }, { collapsed: '1' });
    const stories = page.assets.stories;
    const next = () => {
        const story = stories.get_next_unread_story();
        story.set('selected', true);
        story.set('read_status', 1);
        return story.get('story_hash');
    };
    assert.deepEqual([next(), next(), next()], ['109:old', '109:new', '109:r1']);
    assert.equal(stories.get_by_story_hash('627:c1').get('read_status'), 0);
    stories.get_by_story_hash('109:new').set('selected', true);
    assert.deepEqual([stories.get_next_story(1).get('story_hash'), stories.get_previous_story().get('story_hash')],
        ['109:r1', '109:old']);
});

test('a new story fetched with the snapshot joins once at the top of its group when that is above where paging reached, and an expired snapshot offers a refresh', () => {
    const page = relevance_page([placed('627:a1', 2, 1796000100), placed('109:c1', 0, 1796000200)],
        { cursor: rank(0, 1796000200) + ':109:c1', relevance_counts: { 2: 1, 1: 0, 0: 9, '-1': 0, '-2': 0 } });
    const reader = page.reader;
    // relevance_order.test.js: new stories are dated just before now; the reader ignores ones dated well ahead.
    const now = Math.floor(Date.now() / 1000);
    reader.clear_realtime_new_stories();
    reader.handle_realtime_new_story('627:n1', now - 100);
    reader.handle_realtime_new_story('109:n2', now - 50);
    reader.fetch_realtime_new_stories();
    const arrival = page.requests.filter(request => request.url == '/reader/river_stories' && request.data.h)[0];
    assert.deepEqual(plain([arrival.data.h, arrival.data.order, arrival.data.relevance_snapshot]),
        [['627:n1', '109:n2'], 'relevance', 'b6339ee6eb']);
    // One lands at the top of Highly relevant, above where the list has paged; the other below it, for paging.
    page.answer(arrival, { code: 1, relevance_counts: { 2: 2, 1: 0, 0: 9, '-1': 1, '-2': 0 }, relevance_snapshot: 'b6339ee6eb',
        stories: [placed('627:n1', 2, now - 100, { relevance_rank: rank(2, 1796000100) + 1 }),
            placed('109:n2', -1, now - 50, { relevance_rank: rank(-1, now - 50) })] });
    assert.deepEqual(plain(Object.keys(reader.realtime_new_stories.buffered)), ['627:n1']);
    assert.equal(rules.counts(page.state(), page.assets.stories.models).counts[-1], 1);
    reader.insert_realtime_new_stories();
    assert.deepEqual(hashes(page.assets.stories.models), ['627:n1', '627:a1', '109:c1']);
    reader.insert_realtime_new_stories();
    assert.equal(page.assets.stories.length, 3);

    // The snapshot expired: the new story comes back without a place, nothing is inserted, and the list offers a refresh.
    reader.handle_realtime_new_story('627:n3', now - 10);
    reader.fetch_realtime_new_stories();
    const expired = page.requests.filter(request => request.url == '/reader/river_stories' && request.data.h)[1];
    expired.answered = true;
    expired.success({ code: -1, relevance_reason: 'snapshot_expired', message: 'Refresh to see the latest order.',
        stories: [placed('627:n3', 0, now - 10, { relevance_tier: undefined, relevance_rank: undefined })] });
    assert.deepEqual([page.state().stale, Object.keys(reader.realtime_new_stories.buffered).length, page.assets.stories.length],
        [true, 0, 3]);
});

test('a new story of a collapsed group only counts there, neither offered, put in the list nor scrolled to, and one of an open group is offered and placed', () => {
    // Neutral is collapsed and the list has paged to its end.
    const page = relevance_page([placed('627:a1', 2, 1796000100)],
        { cursor: null, relevance_counts: { 2: 1, 1: 0, 0: 4, '-1': 0, '-2': 0 } }, { collapsed: '0' });
    const reader = page.reader;
    const pill = { count: 0, show(count) { this.count = count; }, hide() { this.count = 0; } };
    page.NEWSBLUR.app.new_stories_indicator = pill;
    const now = Math.floor(Date.now() / 1000);
    reader.clear_realtime_new_stories();
    reader.handle_realtime_new_story('627:n1', now - 100);
    reader.handle_realtime_new_story('109:n2', now - 50);
    reader.fetch_realtime_new_stories();
    const arrival = page.requests.filter(request => request.url == '/reader/river_stories' && request.data.h)[0];
    page.answer(arrival, { code: 1, relevance_counts: { 2: 2, 1: 0, 0: 5, '-1': 0, '-2': 0 }, relevance_snapshot: 'b6339ee6eb',
        stories: [placed('627:n1', 2, now - 100, { relevance_rank: rank(2, 1796000100) + 1 }), placed('109:n2', 0, now - 50)] });

    // Neutral's count takes its story, and the pill offers only Highly relevant's.
    const counted = rules.counts(page.state(), page.assets.stories.models).counts;
    assert.deepEqual([counted[2], counted[0]], [2, 5]);
    assert.deepEqual(plain(Object.keys(reader.realtime_new_stories.buffered)), ['627:n1']);
    assert.equal(pill.count, 1);
    reader.insert_realtime_new_stories();
    assert.deepEqual(hashes(page.assets.stories.models), ['627:n1', '627:a1']);
});

test('a group\'s Mark as read marks its loaded unread stories and those paging hasn\'t reached, never one still waiting behind the new stories notice, and on a team list asks first and can be undone', () => {
    const page = relevance_page([placed('627:a1', 2, 1796000100), placed('627:a2', 2, 1796000090, { read_status: 1 }),
        placed('109:c1', 0, 1796000200)], { cursor: rank(0, 1796000200) + ':109:c1', relevance_counts: { 2: 4, 1: 0, 0: 5, '-1': 0, '-2': 0 } },
    { team_question: feed_ids => ({ teammates: 4, feed_ids }) });
    const asked = [];
    page.reader.show_mark_read_confirm = (container, send, options) => asked.push([options.message, send]);
    page.reader.feedbar_mark_read_container = () => null;
    page.reader.draw_team_mark_notice = () => {};
    page.reader.clear_realtime_new_stories();
    page.reader.realtime_new_stories.buffered['627:new'] = placed('627:new', 2, 1796300000);

    page.reader.mark_relevance_group_read(2);
    const group = page.river_pages().filter(request => request.data.relevance_tiers == '2')[0];
    assert.deepEqual(plain([group.data.relevance_snapshot, group.data.include_story_content, group.data.limit]), ['b6339ee6eb', false, 500]);
    page.answer(group, page_answer([placed('627:new', 2, 1796300000), placed('627:a1', 2, 1796000100), placed('627:u1', 2, 1796000080),
        placed('627:u2', 2, 1796000070), placed('627:u3', 2, 1796000060, { read_status: 1 })], null));

    // The team's question comes first, and nothing is marked until it is answered.
    assert.equal(asked[0][0], 'Mark the 3 unread stories in Highly relevant read for you and the teammates who read them? You can undo it for 7 days.');
    assert.equal(page.requests.filter(request => request.url == '/reader/mark_story_hashes_as_read').length, 0);
    asked[0][1]();
    const marked = page.requests.filter(request => request.url == '/reader/mark_story_hashes_as_read')[0];
    assert.deepEqual(plain(marked.data.story_hash), ['627:a1', '627:u1', '627:u2']);
    assert.equal(rules.counts(page.state(), page.assets.stories.models).counts[2], 1);
    // apps/reader/views.py mark_story_hashes_as_read: an answer without the team's undo (none of its team stories
    // turned read) keeps the notice's own Undo.
    page.answer(marked, { code: 1, story_hashes: ['627:a1', '627:u1', '627:u2'], feed_ids: ['627'], friend_user_ids: [] });
    assert.equal(page.reader.team_mark_notice.text, 'Marked 3 stories read for you and your teammates');

    page.reader.undo_team_mark_read();
    const undone = page.requests.filter(request => request.url == '/reader/mark_story_hash_as_unread')[0];
    assert.deepEqual(plain(undone.data.story_hash), ['627:a1', '627:u1', '627:u2']);
    assert.deepEqual([rules.counts(page.state(), page.assets.stories.models).counts[2],
        page.assets.stories.get_by_story_hash('627:a1').get('read_status')], [4, 0]);
});

test('a group\'s Mark as read is one mark for the team whose Undo the team keeps, says when it held too many stories to keep, and on no team marks as it always did', () => {
    // relevance_order.test.js: the group's three unread stories, two loaded and one paging hasn't reached, marked from
    // its menu, the question (when the list asks one) answered yes, and the mark answered as apps/reader/views.py
    // mark_story_hashes_as_read does.
    const HASHES = ['627:a1', '109:b1', '627:u1'];
    const mark = (answer, team_question) => {
        const page = relevance_page([placed('627:a1', 2, 1796000100), placed('109:b1', 2, 1796000090)],
            { cursor: null, relevance_counts: { 2: 3, 1: 0, 0: 0, '-1': 0, '-2': 0 } }, { team_question });
        const asked = [];
        page.reader.show_mark_read_confirm = (container, send, options) => { asked.push(options.message); send(); };
        page.reader.feedbar_mark_read_container = () => null;
        page.reader.draw_team_mark_notice = () => {};
        page.assets.team_root = () => ({ team_id: 9 });
        page.reader.mark_relevance_group_read(2);
        page.answer(page.river_pages().filter(request => request.data.relevance_tiers == '2')[0], page_answer([
            placed('627:a1', 2, 1796000100), placed('109:b1', 2, 1796000090), placed('627:u1', 2, 1796000080)], null));
        const sent = url => page.requests.filter(request => request.url == url);
        const marked = sent('/reader/mark_story_hashes_as_read')[0];
        page.answer(marked, Object.assign({ code: 1, story_hashes: HASHES, feed_ids: ['627', '109'], friend_user_ids: [] }, answer));
        return { page, marked, asked, sent, notice: page.reader.team_mark_notice, unread: () => rules.counts(page.state(), page.assets.stories.models).counts[2] };
    };
    const team = feed_ids => ({ teammates: 4, feed_ids });

    // apps/team/reads.py TeamBulkRead: the server kept the team's undo of the mark, so the notice is the team's, as
    // after a site's mark, and its Undo goes through the team.
    const kept = mark({ team_undo_id: 41, teammates: 4 }, team);
    assert.deepEqual([kept.marked.data.team_bulk, kept.unread()], [1, 0]);
    assert.deepEqual(plain(kept.notice), { undo_id: 41, kind: 'read_stories', text: 'Marked 3 stories read for you and 4 teammates',
        later: 'Anyone on the team can undo it from the team\'s Activity tab for 7 days.' });
    kept.page.reader.undo_team_mark_read();
    assert.deepEqual(plain(kept.sent('/team/undo_mark_read').map(request => request.data)), [{ team_id: 9, undo_id: 41 }]);
    assert.equal(kept.sent('/reader/mark_story_hash_as_unread').length, 0);
    // The team put the stories back (apps/team/views.py undo_mark_read), and the list asks which of its sites' stories
    // are unread now: the loaded ones show it, and the one the group marked before it loaded counts in the group again.
    Object.assign(kept.page.assets, { team_folders: [{}], team_sites: { 627: 'shared', 109: 'shared' }, refresh_feeds() {} });
    kept.page.answer(kept.sent('/team/undo_mark_read')[0], { code: 1, restored_feed_ids: [627, 109], unchanged_feed_ids: [] });
    kept.page.answer(kept.sent('/reader/unread_story_hashes')[0], { code: 1, unread_feed_story_hashes: {
        627: [['627:a1', 1796000100], ['627:u1', 1796000080]], 109: [['109:b1', 1796000090]] } });
    assert.deepEqual([kept.page.assets.stories.get_by_story_hash('627:a1').get('read_status'), kept.unread()], [0, 3]);

    // More team stories than one undo keeps: the stories are marked, the notice says Activity can't undo it, and its
    // own Undo marks them unread again.
    const capped = mark({ team_undo_reason: 'too_many_stories', team_undo_limit: 2000 }, team);
    assert.deepEqual([capped.notice.text, capped.notice.later], ['Marked 3 stories read for you and your teammates',
        'A mark of more than 2000 stories can\'t be undone from the team\'s Activity tab.']);
    capped.page.reader.undo_team_mark_read();
    assert.deepEqual(plain(capped.sent('/reader/mark_story_hash_as_unread').map(request => request.data.story_hash)), [HASHES]);
    assert.deepEqual([capped.sent('/team/undo_mark_read').length, capped.unread()], [0, 3]);

    // A list that also holds sites of the person's own says the team's undo is of the team's stories.
    const mixed = mark({ team_undo_id: 42, teammates: 2 }, feed_ids => ({ teammates: 2, feed_ids, mixed: true }));
    assert.equal(mixed.asked[0], 'Mark the 3 unread stories in Highly relevant read? Team stories among them are read for the teammates who read them too, and you can undo that for 7 days.');

    // An account on no team sends team_bulk too, which the server reads only for an account on a team, gets no team
    // keys back, and marks as it always did: no question, no notice, the stories read.
    const own = mark({}, undefined);
    assert.equal(own.marked.data.team_bulk, 1);
    assert.deepEqual([own.asked.length, !!own.notice, own.page.assets.stories.get_by_story_hash('627:a1').get('read_status')], [0, false, 1]);
});

test('the list\'s states say what is happening in their own words, and Sort again comes only for the open snapshot', () => {
    const page = relevance_page([placed('109:b1', 0, 1796000300), placed('109:b2', 0, 1796000200)],
        { cursor: null, relevance_counts: { 2: 0, 1: 0, 0: 2, '-1': 0, '-2': 0 }, relevance_ranking: 0 });
    const state = page.state();
    const stories = page.assets.stories.models;
    // Nothing to go on yet: every story Neutral.
    assert.equal(rules.intro(state, stories, false).card.kind, 'nothing');
    assert.equal(rules.intro(state, stories, true).line.text, 'Nothing to go on yet, so every story is Neutral for now.');
    state.counts = { 2: 1, 1: 0, 0: 2, '-1': 0, '-2': 0 };
    assert.equal(rules.intro(state, stories, false).card.kind, 'first');

    state.ranking = 1240;
    assert.equal(rules.intro(state, stories, true).line.text, "Ranking 1,240 more stories. They'll sort when you open this again.");
    page.reader.handle_realtime_update('maya', 'relevance:ranked:another1');
    assert.equal(rules.intro(state, stories, true).line.kind, 'ranking');
    page.reader.handle_realtime_update('maya', 'relevance:ranked:b6339ee6eb');
    assert.deepEqual(plain(rules.intro(state, stories, true).line), { kind: 'ranked', text: '1,240 more stories are ranked.',
        action: 'sort', action_title: 'Sort again' });
    assert.ok(page.drawn.length);

    // The end of the list: unread stories only collapsed groups hold, older stories, a refused page.
    state.counts = { 2: 0, 1: 0, 0: 2, '-1': 0, '-2': 0 };
    state.collapsed = { 0: true };
    assert.deepEqual(plain(rules.end_lines(state, stories).map(line => line.text)), ['2 unread in a collapsed group']);
    state.collapsed = { 0: true, 2: true };
    state.older = true;
    state.counts = { 2: 1, 1: 0, 0: 2, '-1': 0, '-2': 0 };
    assert.deepEqual(plain(rules.end_lines(state, stories).map(line => line.text)),
        ['3 unread in collapsed groups', 'Older unread stories are in Newest first.']);
    state.collapsed = { 2: true };
    assert.deepEqual(plain(rules.end_lines(state, stories).map(line => line.kind)), ['older']);
    state.refused = 'invalid_cursor';
    assert.deepEqual(plain(rules.end_lines(state, stories).map(line => [line.kind, line.action])), [['refused', 'refresh']]);
});

test('a row training colors says what was trained in the trainer\'s colors, and a dashboard river in relevance order shows every story in the server\'s order', () => {
    const story = (attributes, score) => ({ get: name => attributes[name], score: () => score });
    const classifiers = { titles: { apple: 1, crypto: -1 }, tags: { deals: -1 } };
    assert.deepEqual(plain(rules.trained_pill(story({ story_title: 'Apple ships', intelligence: { title: 1 } }, 1), classifiers)),
        { like: true, text: 'apple', tip: 'Trained title' });
    assert.deepEqual(plain(rules.trained_pill(story({ story_authors: 'Justin Carter', intelligence: { author: -1, title: 0 } }, -1), classifiers)),
        { like: false, text: 'Justin Carter', tip: 'Trained author' });
    assert.deepEqual(plain(rules.trained_pill(story({ story_tags: ['gadgets', 'deals'], intelligence: { tags: -1 } }, -1), classifiers)),
        { like: false, text: 'deals', tip: 'Trained tag' });
    assert.deepEqual(plain(rules.trained_pill(story({ intelligence: { feed: -1 } }, -1), {}, 'Gizmodo')),
        { like: false, text: 'Gizmodo', tip: 'Trained site' });
    assert.equal(rules.trained_pill(story({ intelligence: { feed: 0 } }, 0), {}), null);

    const page = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'relevance', d: 5 } });
    page.NEWSBLUR.Preferences.unread_view = 0;
    page.NEWSBLUR.utils.compute_story_score = model => (model.get('intelligence') || {}).author || 0;
    const dashboard = new page.NEWSBLUR.Collections.Stories([]);
    dashboard.limit_visible_on_dashboard = () => {};
    page.assets.fetch_dashboard_stories('river:Port and Shipping', [627, 109], 1, dashboard, {}, () => {}, () => {});
    const module_page = page.requests.filter(request => request.url == '/reader/river_stories')[0];
    // relevance_order.test.js: the bottom group's story is the older one, so neither date order gives the server's.
    page.answer(module_page, page_answer([placed('109:r1', -2, 1796000050, RED), placed('627:a1', 2, 1796000100)],
        rank(-2, 1796000050) + ':109:r1'));
    assert.deepEqual([hashes(dashboard.models), hashes(dashboard.visible())], [['627:a1', '109:r1'], ['627:a1', '109:r1']]);
    page.assets.fetch_dashboard_stories('river:Port and Shipping', [627, 109, 310], 2, dashboard, {}, () => {}, () => {});
    const second = page.requests.filter(request => request.url == '/reader/river_stories')[1];
    assert.deepEqual(plain([second.data.feeds, second.data.relevance_snapshot]), [[627, 109], 'b6339ee6eb']);
});

// =================
// = Mark as read  =
// =================

const marks = page => plain(page.requests.filter(request => request.url == '/reader/mark_feed_as_read')
    .map(request => [request.data.feed_id, request.data.cutoff_timestamp]));

test('Mark as read on a list in relevance order marks up to the newest story its snapshot holds, which a later page raises and never lowers, or the newest it loaded when the server never said', () => {
    // relevance_order.test.js: the first page holds the top group, days old; the snapshot's newest story sits in
    // Neutral, which no page has loaded yet.
    const page = relevance_page([placed('627:a1', 2, 1795600000), placed('109:b1', 2, 1795500000)],
        { cursor: rank(2, 1795500000) + ':109:b1', relevance_newest: 1796000000 });
    const folder = Object.assign(page.reader.active_folder, { get: () => 'Port and Shipping' });
    page.reader.mark_folder_as_read(folder);
    assert.deepEqual(marks(page), [[[627, 109], 1796000000]]);

    // A later page that says the snapshot holds a newer story raises it; one that says an older date doesn't lower it.
    page.load_page(2);
    page.answer(page.river_pages()[1], page_answer([placed('627:c1', 0, 1796000500)], rank(0, 1796000500) + ':627:c1',
        { relevance_newest: 1796000900 }));
    page.load_page(3);
    page.answer(page.river_pages()[2], page_answer([placed('109:d1', -2, 1795000000)], null, { relevance_newest: 1795000000 }));
    page.reader.mark_folder_as_read(folder);
    assert.equal(marks(page)[1][1], 1796000900);
    // A new story given a place joined the snapshot, so its own date raises it too.
    rules.take_arrivals(page.state(), { code: 1, stories: [placed('109:e1', 0, 1796001200), { story_hash: '109:e2', story_timestamp: '1796009999' }] });
    assert.equal(page.state().newest, 1796001200);

    // A snapshot whose answers never said marks up to the newest story the list loaded, the Neutral one below the
    // top group's older story here, so stories that arrived since stay unread. An empty one marks up to now, as a
    // mark from the feed list does.
    const older = relevance_page([placed('627:a1', 2, 1795600000), placed('109:b1', 0, 1795900000)], { cursor: null });
    older.reader.mark_folder_as_read(Object.assign(older.reader.active_folder, { get: () => 'Port and Shipping' }));
    assert.deepEqual(marks(older), [[[627, 109], 1795900000]]);
    const empty = relevance_page([], { cursor: null });
    empty.reader.mark_folder_as_read(Object.assign(empty.reader.active_folder, { get: () => 'Port and Shipping' }));
    assert.deepEqual(marks(empty), [[[627, 109], NOW_SECONDS]]);
});

test('a mark of a site outside the open list goes up to now, not to the open list\'s cutoff, in relevance order and Newest first, and Newest first marks up to its first story', () => {
    const page = relevance_page([placed('627:a1', 2, 1795600000)], { cursor: null, relevance_newest: 1796000000 });
    page.NEWSBLUR.text_utils = { decode_entities: text => text };
    // From the feed list while Port and Shipping is open: ZDNET (41) is in another folder, Originally Reported (627)
    // is one of its sites.
    page.reader.mark_feed_as_read(41);
    page.reader.mark_feed_as_read(627);
    assert.deepEqual(marks(page), [[[41], NOW_SECONDS], [[627], 1796000000]]);

    const dated = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'newest' } });
    Object.assign(dated.reader, {
        active_folder: { feed_ids_in_folder: () => [627, 109], get: () => 'Port and Shipping' },
        team_mark_read_question: () => null,
    });
    dated.load_page(1);
    dated.answer(dated.river_pages()[0], { code: 1, stories: [story('627:a1', 0, 1), story('109:b1', 0, 2)] });
    dated.reader.mark_folder_as_read(dated.reader.active_folder);
    // Competitors holds the first story's site and a site outside the open list.
    dated.reader.mark_folder_as_read({ feed_ids_in_folder: () => [627, 41], get: () => 'Competitors' });
    assert.deepEqual(marks(dated), [[[627, 109], '1795999999'], [[627, 41], NOW_SECONDS]]);
});

// ===========================================
// = Pages that come back short, counts, sites =
// ===========================================

test('a later page that comes back short or empty with a cursor never ends the list: an empty one asks for the next at once, three in a row, then the list waits for the reader', () => {
    const page = relevance_page([placed('627:a1', 2, 1796000100), placed('627:a2', 2, 1796000090)],
        { cursor: rank(2, 1796000090) + ':627:a2' });
    // relevance_order.test.js: the reader's own paging (reader.js load_page_of_feed_stories), its drawing left out.
    page.NEWSBLUR.app.story_titles.show_loading = () => {};
    page.NEWSBLUR.app.taskbar_info = { show_stories_error() {} };
    Object.assign(page.reader, { counts: { page: 1 }, post_open_river_stories() { this.flags.opening_feed = false; } });
    const cursor = n => rank(0, 1796000000 - n) + ':109:x' + n;
    const done = () => { page.reader.flags.opening_feed = false; };

    // A short page: one story where twelve were asked for, with more to come.
    page.load_page(2, done);
    page.answer(page.river_pages()[1], page_answer([placed('109:b1', 0, 1796000050)], cursor(1)));
    assert.deepEqual([page.river_pages().length, page.ends], [2, []]);

    // Empty pages with a cursor: each asks for the next at once, by its cursor, three in a row.
    page.load_page(3, done);
    for (let n = 2; n <= 5; n++) {
        page.answer(page.river_pages()[n], page_answer([], cursor(n + 1)));
    }
    assert.deepEqual(plain(page.river_pages().slice(3).map(request => request.data.relevance_cursor)), [cursor(3), cursor(4), cursor(5)]);
    assert.deepEqual([page.river_pages().length, page.ends, !!page.assets.stories.no_more_stories, rules.waits(page.state())],
        [6, [], false, true]);

    // The reader scrolls to the end: a page that brings a story starts the count again, and a page with no cursor ends it.
    page.load_page(7, done);
    page.answer(page.river_pages()[6], page_answer([placed('109:c1', -2, 1795999000)], cursor(7)));
    assert.equal(rules.waits(page.state()), false);
    page.load_page(8, done);
    page.answer(page.river_pages()[7], page_answer([], null));
    assert.deepEqual([page.river_pages().length, page.ends], [8, [4]]);
});

test('a later page or a new stories answer that brings lower counts gives the new totals, which reads since still lower', () => {
    const page = relevance_page([placed('627:a1', 2, 1796000100), placed('627:a2', 2, 1796000090),
        placed('109:z1', -2, 1795000000, RED)],
    { cursor: rank(-2, 1795000000) + ':109:z1', relevance_counts: { 2: 5, 1: 0, 0: 0, '-1': 0, '-2': 3 }, relevance_hidden: 3 });
    const count = () => {
        const tallied = rules.counts(page.state(), page.assets.stories.models);
        return [tallied.counts[2], tallied.counts[-2], tallied.hidden];
    };
    page.assets.stories.get_by_story_hash('627:a1').set('read_status', 1);
    assert.deepEqual(count(), [4, 3, 3]);

    // apps/relevance/order.py: stories gone from their site, or of a site no longer read, are taken off with their
    // counts, and a later page says so. a1 read before that page still counts as read.
    page.load_page(2);
    page.answer(page.river_pages()[1], page_answer([], null, { relevance_counts: { 2: 3, 1: 0, 0: 0, '-1': 0, '-2': 1 }, relevance_hidden: 1 }));
    assert.deepEqual(count(), [2, 1, 1]);
    // A new stories answer the same way.
    rules.take_arrivals(page.state(), { code: 1, relevance_counts: { 2: 2, 1: 0, 0: 0, '-1': 0, '-2': 1 }, relevance_hidden: 1, stories: [] });
    assert.deepEqual(count(), [1, 1, 1]);
    page.assets.stories.get_by_story_hash('627:a2').set('read_status', 1);
    assert.deepEqual(count(), [0, 1, 1]);
});

// relevance_order.test.js: a folder opened as the feed list opens it (reader.js open_river_stories), on the reader
// page above, its drawing left out. Its sites: Originally Reported (627) and BBC News (109) have unread stories,
// ZDNET (41) has none.
function open_river(page, folder) {
    const NEWSBLUR = page.NEWSBLUR;
    const chain = page.context.$();
    page.context.window.location = { pathname: '/' };
    NEWSBLUR.router = { navigate() {} };
    NEWSBLUR.app.feed_list = { scroll_to_show_selected_folder() {} };
    NEWSBLUR.app.story_titles = { show_loading() {}, draw_relevance() {} };
    NEWSBLUR.app.taskbar_info = { hide_stories_error() {}, show_stories_error() {} };
    NEWSBLUR.app.new_stories_indicator = { show() {}, hide() {} };
    const feeds = { 627: { id: 627, active: true }, 109: { id: 109, active: true }, 41: { id: 41, active: true } };
    page.assets.get_feed = feed_id => {
        const feed = feeds[parseInt(feed_id, 10)];
        return feed && { id: feed.id, get: name => feed[name], set: (name, value) => { feed[name] = value; } };
    };
    page.assets.folders = { get_view: () => null, feed_ids_in_folder: () => [627, 109, 41, 310], feeds_with_unreads: () => [{ id: 627 }, { id: 109 }, { id: 310 }] };
    Object.assign(page.reader, {
        reset_feed() {}, hide_splash_page() {}, set_correct_story_view_for_feed() {}, switch_taskbar_view() {},
        switch_story_layout() {}, setup_mousemove_on_views() {}, make_feed_title_in_stories() {},
        post_open_river_stories() { this.flags.opening_feed = false; },
        $s: { $feed_list: {}, $layout: chain, $river_sites_header: chain, $taskbar: {}, $story_titles: [{}], $body: { hasClass: () => false } },
        cache: {}, counts: { page: 1 }, flags: { river_view: false, social_view: false }, locks: {},
        constants: { REALTIME_NEW_STORY_CAP: 20, REALTIME_NEW_STORY_MAX_HASHES: 100, REALTIME_NEW_STORY_FUTURE_TOLERANCE: 3600,
            REALTIME_NEW_STORY_BATCH_DELAY: 1000, REALTIME_NEW_STORY_MS_PER_SUBSCRIBER: 2, REALTIME_NEW_STORY_MAX_JITTER: 10000,
            REALTIME_NEW_STORY_ARRIVAL_HOLD: 1000 },
    });
    page.reader.open_river_stories(null, folder);
}

const port_and_shipping = { get: name => (name == 'folder_title' ? 'Port and Shipping' : undefined),
    feed_ids_in_folder: () => [627, 109, 41], feeds_with_unreads: () => [{ id: 627 }, { id: 109 }] };

test('a folder in relevance order names every site of it on every page and new stories request, those with nothing unread included, All Site Stories names none, and Newest first names what it always did', () => {
    const page = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'relevance' } });
    open_river(page, port_and_shipping);
    const first = page.river_pages()[0];
    assert.deepEqual(plain([first.data.feeds, first.data.read_filter, first.data.order]), [[627, 109, 41], 'unread', 'relevance']);
    page.answer(first, page_answer([placed('627:a1', 2, 1796000100)], rank(2, 1796000100) + ':627:a1'));
    page.reader.load_page_of_feed_stories();
    assert.deepEqual(plain(page.river_pages()[1].data.feeds), [627, 109, 41]);
    // A new story on ZDNET, which had nothing unread when the folder opened.
    const now = Math.floor(Date.now() / 1000);
    page.reader.clear_realtime_new_stories();
    page.reader.handle_realtime_new_story('41:n1', now - 100);
    page.reader.fetch_realtime_new_stories();
    const arrival = page.requests.filter(request => request.url == '/reader/river_stories' && request.data.h)[0];
    assert.deepEqual(plain([arrival.data.h, arrival.data.feeds, arrival.data.relevance_snapshot]), [['41:n1'], [627, 109, 41], 'b6339ee6eb']);

    const everything = reader_page(ARCHIVE, { 'river:': { o: 'relevance' } });
    open_river(everything, null);
    assert.deepEqual(plain([everything.reader.active_feed, everything.river_pages()[0].data.feeds]), ['river:', []]);

    // Newest first: the sites with unread stories for an unread list, every site for an all stories one, as before.
    for (const [read_filter, sent] of [['unread', [627, 109]], ['all', [627, 109, 41]]]) {
        const dated = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'newest', r: read_filter } });
        open_river(dated, port_and_shipping);
        dated.answer(dated.river_pages()[0], { code: 1, stories: [story('627:a1', 0, 1)] });
        dated.reader.load_page_of_feed_stories();
        assert.deepEqual(plain(dated.river_pages().map(request => [request.data.feeds, relevance_keys(request.data)])),
            [[sent, []], [sent, []]], read_filter);
    }
    const dated_everything = reader_page(ARCHIVE, { 'river:': { o: 'newest' } });
    open_river(dated_everything, null);
    assert.deepEqual(plain(dated_everything.river_pages()[0].data.feeds), [627, 109, 310]);
});

// relevance_order.test.js: the requests for new stories by hash (reader.js fetch_realtime_new_stories).
const by_hash = page => page.requests.filter(request => request.url == '/reader/river_stories' && request.data.h);

test('new stories in relevance order are asked for in a POST with every parameter in its body, and Newest first asks with the GET it always did', () => {
    const now = Math.floor(Date.now() / 1000);
    const page = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'relevance' } });
    open_river(page, port_and_shipping);
    page.answer(page.river_pages()[0], page_answer([placed('627:a1', 2, 1796000100)], rank(2, 1796000100) + ':627:a1'));
    page.reader.clear_realtime_new_stories();
    page.reader.handle_realtime_new_story('41:n1', now - 100);
    page.reader.fetch_realtime_new_stories();
    const arrival = by_hash(page)[0];
    assert.equal(arrival.type, 'POST');
    assert.deepEqual(plain(arrival.data), { h: ['41:n1'], include_hidden: true, order: 'relevance',
        relevance_snapshot: 'b6339ee6eb', feeds: [627, 109, 41] });

    const dated = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'newest' } });
    open_river(dated, port_and_shipping);
    dated.answer(dated.river_pages()[0], { code: 1, stories: [story('627:a1', 0, 1)] });
    dated.reader.clear_realtime_new_stories();
    dated.reader.handle_realtime_new_story('41:n1', now - 100);
    dated.reader.fetch_realtime_new_stories();
    const dated_arrival = by_hash(dated)[0];
    assert.equal(dated_arrival.type, 'GET');
    assert.deepEqual(plain(dated_arrival.data), { h: ['41:n1'], include_hidden: true });
});

// relevance_order.test.js: Port and Shipping opened in relevance order with its first page still out, the pill's
// count and every timer the page sets recorded.
function opening_river() {
    const page = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'relevance' } });
    open_river(page, port_and_shipping);
    page.pill = { count: 0, show(count) { this.count = count; }, hide() { this.count = 0; } };
    page.NEWSBLUR.app.new_stories_indicator = page.pill;
    page.timers = [];
    page.context.setTimeout = (fn, delay) => { page.timers.push(delay); };
    page.reader.clear_realtime_new_stories();
    return page;
}

test('a new story announced while the first page in relevance order is out waits for its snapshot, with nothing asked, counted or timed meanwhile, then is asked for with it and placed by the tap', () => {
    const now = Math.floor(Date.now() / 1000);
    const page = opening_river();
    const reader = page.reader;
    reader.handle_realtime_new_story('41:n1', now - 100);
    // A story the first page brings too.
    reader.handle_realtime_new_story('627:a1', now - 200);
    assert.deepEqual([by_hash(page).length, page.pill.count, page.timers.length], [0, 0, 0]);

    page.answer(page.river_pages()[0], page_answer([placed('627:a1', 2, 1796000100)], rank(2, 1796000100) + ':627:a1'));
    reader.fetch_realtime_new_stories();
    const arrival = by_hash(page)[0];
    assert.deepEqual(plain([arrival.type, arrival.data.h, arrival.data.relevance_snapshot]), ['POST', ['41:n1'], 'b6339ee6eb']);
    page.answer(arrival, { code: 1, relevance_counts: { 2: 2, 1: 0, 0: 0, '-1': 0, '-2': 0 }, relevance_snapshot: 'b6339ee6eb',
        stories: [placed('41:n1', 2, now - 100, { relevance_rank: rank(2, 1796000100) + 1 })] });
    assert.equal(page.pill.count, 1);
    reader.insert_realtime_new_stories();
    assert.deepEqual(hashes(page.assets.stories.models), ['41:n1', '627:a1']);
});

test('new stories that waited on a first page that fails, answers by date or is refused are counted by the pill with later ones, nothing asked or timed, and the tap opens the list afresh', () => {
    const now = Math.floor(Date.now() / 1000);
    const outcomes = {
        // The page fails, and so does make_request's one retry of it.
        fails: page => {
            page.river_pages()[0].error({ status: 502 }, 'error', 'Bad Gateway');
            page.river_pages()[1].error({ status: 502 }, 'error', 'Bad Gateway');
        },
        'by date': page => page.answer(page.river_pages()[0], { code: 1, stories: [story('627:a1', 0, 1)] }),
        refused: page => page.answer(page.river_pages()[0], { code: -1, relevance_reason: 'snapshot_expired',
            message: 'Refresh to see the latest order.' }),
    };
    for (const [outcome, settle] of Object.entries(outcomes)) {
        const page = opening_river();
        const reader = page.reader;
        reader.handle_realtime_new_story('41:n1', now - 100);
        settle(page);
        const asked = page.river_pages().length;
        assert.deepEqual([page.pill.count, by_hash(page).length, page.timers.length], [1, 0, 0], outcome);
        reader.handle_realtime_new_story('109:n2', now - 50);
        assert.deepEqual([page.pill.count, by_hash(page).length, page.timers.length], [2, 0, 0], outcome);

        reader.insert_realtime_new_stories();
        const reopened = page.river_pages().slice(asked);
        assert.deepEqual(plain(reopened.map(request => [request.data.page, request.data.order, 'relevance_snapshot' in request.data])),
            [[1, 'relevance', false]], outcome);
    }
});

test('a dashboard module in relevance order names every site of its folder, follows a page that added nothing while its cursor leads on, and stops where the cursor ends, whatever the folder\'s unread counts say', () => {
    const page = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'relevance', d: 5 }, 'river:Competitors': { o: 'newest', d: 5 } });
    const NEWSBLUR = page.NEWSBLUR;
    NEWSBLUR.Preferences.unread_view = 0;
    vm.runInContext(read('media/js/newsblur/views/dashboard_river_view.js'), page.context);
    NEWSBLUR.app.taskbar_info = { show_stories_error() {} };
    page.assets.get_folder = () => port_and_shipping;
    page.assets.folders = { unread_counts: () => ({ ps: 40, nt: 40, ng: 0 }) };
    const pages = () => page.requests.filter(request => request.url == '/reader/river_stories');
    // relevance_order.test.js: a dashboard module of a river, its drawing left out, asking for its first page as
    // dashboard_river_view.js load_stories does.
    const module_of = river_id => {
        const dashboard = new NEWSBLUR.Collections.Stories([]);
        dashboard.limit_visible_on_dashboard = () => {};
        const ended = [];
        const view = Object.assign(Object.create(NEWSBLUR.Views.DashboardRiver.prototype), {
            options: { dashboard_stories: dashboard }, page: 1, cache: {},
            model: { get: name => ({ river_id })[name] },
            story_titles: { end_loading() {}, show_loading() {}, check_premium_river() {} },
            show_end_line() { ended.push('end'); }, complete_fill() { ended.push('complete'); },
        });
        page.assets.fetch_dashboard_stories(river_id, view.feeds(), 1, dashboard, {}, data => view.post_load_stories(data), () => {});
        return { ended, first: pages().length - 1 };
    };
    const { ended } = module_of('river:Port and Shipping');
    assert.deepEqual(plain(pages()[0].data.feeds), [627, 109, 41]);

    page.answer(pages()[0], page_answer([placed('627:a1', 2, 1796000100), placed('109:b1', 0, 1796000050)], rank(0, 1796000050) + ':109:b1'));
    page.answer(pages()[1], page_answer([], rank(0, 1796000000) + ':109:b2'));
    page.answer(pages()[2], page_answer([placed('41:c1', -2, 1795999000)], null));
    assert.deepEqual(plain(pages().map(request => [request.data.page, request.data.relevance_cursor || null, request.data.feeds])), [
        [1, null, [627, 109, 41]],
        [2, rank(0, 1796000050) + ':109:b1', [627, 109, 41]],
        [3, rank(0, 1796000000) + ':109:b2', [627, 109, 41]],
    ]);
    assert.deepEqual([pages().length, ended], [3, ['end']]);

    // The folder's counts leave nothing neutral or positive unread, yet its relevance order still holds the stories
    // training ranks at the bottom: with its cursor leading on and room for another row, the module asks for its
    // next page in either unread view. A module in date order ends at those counts, as it always has.
    page.assets.folders = { unread_counts: () => ({ ps: 0, nt: 0, ng: 12 }) };
    for (const unread_view of [0, 1]) {
        NEWSBLUR.Preferences.unread_view = unread_view;
        const low = module_of('river:Port and Shipping');
        page.answer(pages()[low.first], page_answer([placed('41:d1', -2, 1795990000, RED)], rank(-2, 1795990000) + ':41:d1'));
        const next = pages()[low.first + 1];
        assert.deepEqual(plain([pages().length - low.first, next && [next.data.page, next.data.relevance_cursor], low.ended]),
            [2, [2, rank(-2, 1795990000) + ':41:d1'], []], 'unread view ' + unread_view);
    }
    NEWSBLUR.Preferences.unread_view = 0;
    const dated = module_of('river:Competitors');
    page.answer(pages()[dated.first], { code: 1, stories: [story('41:e1', 0, 1)] });
    assert.deepEqual([pages().length - dated.first, dated.ended], [1, ['end']]);
});

// ==============================
// = A press that moves stories =
// ==============================

// relevance_order.test.js: a press on the list open in relevance order, with the toast's drawing left out and the
// story titles' row work (views/story_titles_view.js move_relevance_rows, light_relevance_rows) recorded.
function press_page(stories, answer, options) {
    const page = relevance_page(stories, answer, options);
    const rows = [];
    page.reader.draw_relevance_toast = () => {};
    page.reader.hide_relevance_toast = () => { page.reader.relevance_toast = null; };
    Object.assign(page.NEWSBLUR.app.story_titles, {
        relevance_row_places: places => new Map(places.map(place => [place.story_hash, {}])),
        move_relevance_rows: (moved, left, before, lit) => rows.push({ moved: hashes(moved), left: hashes(left), lit: plain(lit) }),
        light_relevance_rows: lit => rows.push({ lit_inserted: hashes(lit) }),
    });
    page.rows = rows;
    page.presses = () => page.requests.filter(request => request.url == '/relevance/feedback');
    page.by_hash = () => page.requests.filter(request => request.url == '/reader/river_stories' && request.data.h);
    page.toast = () => page.reader.relevance_toast && page.reader.relevance_toast.toast;
    page.count = tier => rules.counts(page.state(), page.assets.stories.models).counts[tier];
    return page;
}

// relevance_order.test.js: Port and Shipping, paged as far as 109:b2 in Neutral: two Highly relevant stories, two
// Neutral ones, the cursor on the last of them.
const PRESS_LIST = () => [placed('627:a1', 2, 1796000100), placed('627:a2', 2, 1796000090), placed('109:b1', 0, 1796000300),
    placed('109:b2', 0, 1796000200)];
const PRESS_COUNTS = { 2: 2, 1: 0, 0: 6, '-1': 1, '-2': 0 };

test('a press in relevance order names the snapshot and the reader\'s story, and in date order neither', () => {
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    // No story open: the reader is on the pressed one.
    page.reader.press_relevance('627:a2', 1);
    assert.deepEqual(plain(page.presses()[0].data), { story_hash: '627:a2', value: 1, snapshot: 'b6339ee6eb', after_story_hash: '627:a2' });
    // The open story is later in the list than the pressed one: the reader is on the open story.
    page.reader.active_story = page.assets.stories.get_by_story_hash('109:b1');
    page.reader.press_relevance('627:a1', -1);
    assert.equal(page.presses()[1].data.after_story_hash, '109:b1');
    // The open story is earlier: the reader is on the pressed one.
    page.reader.active_story = page.assets.stories.get_by_story_hash('627:a1');
    page.reader.press_relevance('109:b2', 1);
    assert.equal(page.presses()[2].data.after_story_hash, '109:b2');

    // The same list in Newest first sends the story and its value only.
    const dated = reader_page(ARCHIVE, { 'river:Port and Shipping': { o: 'newest' } });
    Object.assign(dated.reader, { active_folder: { feed_ids_in_folder: () => [627, 109] }, draw_relevance_toast() {} });
    dated.load_page(1);
    dated.answer(dated.river_pages()[0], { code: 1, stories: [story('627:a1', 0, 1)] });
    dated.reader.press_relevance('627:a1', 1);
    const sent = dated.requests.filter(request => request.url == '/relevance/feedback')[0];
    assert.deepEqual(plain(sent.data), { story_hash: '627:a1', value: 1 });
});

test('a press places each story it moved against where paging has got to: a loaded one moves, one paging passed is fetched by hash and put in place, and the rest wait for paging, the counts the answer\'s', () => {
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    page.reader.press_relevance('627:a1', 1);
    // apps/relevance/moves.py: moved below the reader, top first, with the snapshot's totals after the press.
    page.answer(page.presses()[0], { code: 1, value: 1, moved_count: 3, moved: [
        { story_hash: '109:b2', tier: 2, rank: rank(2, 1796000099) },
        { story_hash: '109:n1', tier: 2, rank: rank(2, 1796000098) },
        { story_hash: '109:n2', tier: 0, rank: rank(0, 1796000100) },
    ], relevance_counts: { 2: 4, 1: 0, 0: 4, '-1': 1, '-2': 0 }, relevance_hidden: 0 });

    // A loaded story above the cursor moves to its place, with the light; the pressed one stays.
    assert.deepEqual(hashes(page.assets.stories.models), ['627:a1', '109:b2', '627:a2', '109:b1']);
    assert.deepEqual(page.rows[0], { moved: ['109:b2'], left: [], lit: ['109:b2'] });
    assert.deepEqual(plain(page.assets.stories.get_by_story_hash('109:b2').attributes).relevance_tier, 2);
    // One paging has passed is asked for by hash with the snapshot, and put at the place its answer gives.
    assert.deepEqual(plain(page.by_hash().map(request => [request.data.h, request.data.relevance_snapshot, request.data.order])),
        [[['109:n1'], 'b6339ee6eb', 'relevance']]);
    page.answer(page.by_hash()[0], { code: 1, stories: [placed('109:n1', 2, 1796000098, { relevance_rank: rank(2, 1796000098) })],
        relevance_counts: { 2: 4, 1: 0, 0: 4, '-1': 1, '-2': 0 }, relevance_hidden: 0 });
    assert.deepEqual(hashes(page.assets.stories.models), ['627:a1', '109:b2', '109:n1', '627:a2', '109:b1']);
    assert.deepEqual(page.rows[1], { lit_inserted: ['109:n1'] });
    // One below the cursor waits for the page that reaches it.
    assert.equal(page.assets.stories.get_by_story_hash('109:n2'), undefined);

    // The counts are the answer's, the moved story counted once, in its new group, and a read of it lowers that group.
    assert.deepEqual([page.count(2), page.count(0)], [4, 4]);
    page.assets.stories.get_by_story_hash('109:b2').set('read_status', 1);
    assert.deepEqual([page.count(2), page.count(0)], [3, 4]);
    assert.equal(page.toast().text, 'Got it. 3 similar stories moved up.');
});

test('a Less press takes a loaded story it moved below the cursor out of the list, and one moved into a collapsed group changes only the counts, a group paged on its own by its own cursor', () => {
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS },
        { collapsed: '-1' });
    // relevance_order.js group_params: Not at all relevant was opened again after the list paged past it, and is
    // paged on its own, up to its own cursor.
    page.state().chains[-2] = { cursor: rank(-2, 1795000000) + ':627:z1', done: false, loading: false };
    page.reader.press_relevance('627:a1', -1);
    page.answer(page.presses()[0], { code: 1, value: -1, moved_count: 3, moved: [
        { story_hash: '627:a2', tier: -1, rank: rank(-1, 1796000090) },
        { story_hash: '109:b1', tier: 0, rank: rank(0, 1796000150) },
        { story_hash: '109:c1', tier: -2, rank: rank(-2, 1795500000) },
    ], relevance_counts: { 2: 1, 1: 0, 0: 6, '-1': 2, '-2': 1 }, relevance_hidden: 0 });

    // Into a collapsed group: it takes its new group, out of view, and no row slides or lights.
    assert.equal(page.assets.stories.get_by_story_hash('627:a2').get('relevance_tier'), -1);
    // Below the cursor: the row leaves, for the next page to bring it once.
    assert.equal(page.assets.stories.get_by_story_hash('109:b1'), undefined);
    assert.deepEqual(page.rows[0], { moved: ['627:a2'], left: ['109:b1'], lit: [] });
    // Into the group paged on its own, above its own cursor though below the list's: fetched by hash.
    assert.deepEqual(plain(page.by_hash().map(request => request.data.h)), [['109:c1']]);
    assert.deepEqual([page.count(-1), page.count(0), page.toast().text], [2, 6, 'Got it. 3 similar stories moved down.']);
});

// relevance_order.test.js: a new story announced for the open list, fetched by hash with its snapshot, and answered
// as apps/relevance/order.py _arrive places it, with the list's counts after it.
function arrive(page, story_hash, rank_value, counts) {
    const reader = page.reader;
    const before = page.by_hash().length;
    reader.handle_realtime_new_story(story_hash, Math.floor(Date.now() / 1000) - 100);
    reader.fetch_realtime_new_stories();
    const request = page.by_hash()[before];
    page.answer(request, { code: 1, relevance_snapshot: 'b6339ee6eb', relevance_counts: counts, relevance_hidden: 0,
        stories: [placed(story_hash, rules.tier_of(rank_value), 1796000400, { relevance_rank: rank_value })] });
    return request;
}

test('a group collapsed with the list\'s paging inside it shows, once opened, the new story and the story a press moved there above the cursor, each once at its place, and paging on brings neither again', () => {
    // Port and Shipping paged as far as 109:b2 in Neutral, and the reader collapses Neutral.
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    const reader = page.reader;
    const pill = { count: 0, show(count) { this.count = count; }, hide() { this.count = 0; } };
    page.NEWSBLUR.app.new_stories_indicator = pill;
    reader.clear_realtime_new_stories();
    page.state().collapsed[0] = true;

    // A new story arrives at Neutral's top, above the cursor, and only counts there.
    arrive(page, '627:n1', rank(0, 1796000400), { 2: 2, 1: 0, 0: 7, '-1': 1, '-2': 0 });
    assert.deepEqual([Object.keys(reader.realtime_new_stories.buffered).length, pill.count, page.count(0)], [0, 0, 7]);
    // A Less press moves a story the list hasn't loaded into Neutral, also above the cursor, and it only counts too.
    reader.press_relevance('627:a1', -1);
    page.answer(page.presses()[0], { code: 1, value: -1, moved_count: 1,
        moved: [{ story_hash: '109:m1', tier: 0, rank: rank(0, 1796000250) }],
        relevance_counts: { 2: 2, 1: 0, 0: 8, '-1': 1, '-2': 0 }, relevance_hidden: 0 });
    assert.deepEqual([page.by_hash().length, page.count(0), hashes(page.assets.stories.models)],
        [1, 8, ['627:a1', '627:a2', '109:b1', '109:b2']]);

    // Opening Neutral asks for both by hash with the snapshot, and nothing from Neutral's top: the list's own paging
    // is still inside it.
    reader.open_relevance_group(0);
    assert.equal(page.river_pages().filter(request => request.data.relevance_tiers == '0').length, 0);
    const opened = page.by_hash()[1];
    assert.deepEqual(plain([opened.data.h.slice().sort(), opened.data.relevance_snapshot]), [['109:m1', '627:n1'], 'b6339ee6eb']);
    page.answer(opened, { code: 1, relevance_counts: { 2: 2, 1: 0, 0: 8, '-1': 1, '-2': 0 }, relevance_hidden: 0, stories: [
        placed('627:n1', 0, 1796000400), placed('109:m1', 0, 1796000250)] });
    assert.deepEqual(hashes(page.assets.stories.visible()), ['627:a1', '627:a2', '627:n1', '109:b1', '109:m1', '109:b2']);
    assert.equal(page.count(0), 8);

    // Paging on starts from the cursor, below both, and nothing more is asked by hash.
    page.load_page(2);
    const next = page.river_pages().filter(request => !request.data.h && request.data.page == 2)[0];
    assert.deepEqual(plain([next.data.relevance_cursor, 'relevance_tiers' in next.data]), [rank(0, 1796000200) + ':109:b2', false]);
    page.answer(next, page_answer([placed('109:b3', 0, 1796000100)], null));
    assert.deepEqual([hashes(page.assets.stories.models), page.by_hash().length],
        [['627:a1', '627:a2', '627:n1', '109:b1', '109:m1', '109:b2', '109:b3'], 2]);
});

test('a collapsed group the list paged past after a new story reached it opens from its top, which brings the story, with nothing asked by hash, and once paging on its own a later one above its own cursor is asked for by hash', () => {
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    const reader = page.reader;
    reader.clear_realtime_new_stories();
    page.state().collapsed[0] = true;
    arrive(page, '627:n1', rank(0, 1796000400), { 2: 2, 1: 0, 0: 7, '-1': 1, '-2': 0 });

    // The list pages on past Neutral, which paging skips while it is collapsed.
    page.load_page(2);
    const next = page.river_pages().filter(request => !request.data.h && request.data.page == 2)[0];
    assert.equal(next.data.relevance_tiers, '2,1,-1,-2');
    page.answer(next, page_answer([placed('109:d1', -1, 1796000500)], rank(-1, 1796000500) + ':109:d1'));

    // Opening Neutral reads it from its top, which brings the new story at its place, each loaded story once.
    reader.open_relevance_group(0);
    const group_pages = () => page.river_pages().filter(request => request.data.relevance_tiers == '0');
    assert.deepEqual([group_pages().length, 'relevance_cursor' in group_pages()[0].data, page.by_hash().length], [1, false, 1]);
    page.answer(group_pages()[0], page_answer([placed('627:n1', 0, 1796000400), placed('109:b1', 0, 1796000300),
        placed('109:b2', 0, 1796000200)], rank(0, 1796000200) + ':109:b2'));
    assert.deepEqual(hashes(page.assets.stories.models), ['627:a1', '627:a2', '627:n1', '109:b1', '109:b2', '109:d1']);

    // Collapsed again while Neutral pages on its own, a new story at its top is above its own cursor: opening it
    // asks for that story by hash, and Neutral keeps its own paging rather than starting from its top again.
    page.state().collapsed[0] = true;
    arrive(page, '627:n2', rank(0, 1796000450), { 2: 2, 1: 0, 0: 8, '-1': 1, '-2': 0 });
    reader.open_relevance_group(0);
    assert.deepEqual(plain([group_pages().length, page.by_hash().map(request => request.data.h)]), [1, [['627:n1'], ['627:n2'], ['627:n2']]]);
});

// relevance_order.test.js: a request by hash that fails, as does make_request's one retry of it.
function fail_twice(page, request) {
    request.error({ status: 502 }, 'error', 'Bad Gateway');
    page.by_hash()[page.by_hash().length - 1].error({ status: 502 }, 'error', 'Bad Gateway');
}

test('the kept stories of a collapsed group stay kept when their request by hash fails, so opening the group again asks for them again, and the answer puts each it brings once at its place and lets them all go, one it left out too', () => {
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    const reader = page.reader;
    reader.clear_realtime_new_stories();
    page.state().collapsed[0] = true;
    // A new story and two a press moved reach collapsed Neutral above the cursor, and are kept for its opening.
    arrive(page, '627:n1', rank(0, 1796000400), { 2: 2, 1: 0, 0: 7, '-1': 1, '-2': 0 });
    reader.press_relevance('627:a1', -1);
    page.answer(page.presses()[0], { code: 1, value: -1, moved_count: 2, moved: [
        { story_hash: '109:m1', tier: 0, rank: rank(0, 1796000250) },
        { story_hash: '109:m2', tier: 0, rank: rank(0, 1796000240) },
    ], relevance_counts: { 2: 2, 1: 0, 0: 9, '-1': 1, '-2': 0 }, relevance_hidden: 0 });

    // Opening Neutral asks for the three, and the request fails: nothing joins the list.
    reader.open_relevance_group(0);
    fail_twice(page, page.by_hash()[1]);
    assert.deepEqual(hashes(page.assets.stories.models), ['627:a1', '627:a2', '109:b1', '109:b2']);

    // Collapsed and opened again, Neutral asks for the same three. The answer brings two, each once at its place;
    // 109:m2 has left its site, so the snapshot no longer holds it.
    page.state().collapsed[0] = true;
    reader.open_relevance_group(0);
    const again = page.by_hash()[3];
    assert.deepEqual(plain(again.data.h.slice().sort()), ['109:m1', '109:m2', '627:n1']);
    page.answer(again, { code: 1, relevance_counts: { 2: 2, 1: 0, 0: 8, '-1': 1, '-2': 0 }, relevance_hidden: 0, stories: [
        placed('627:n1', 0, 1796000400), placed('109:m1', 0, 1796000250)] });
    assert.deepEqual(hashes(page.assets.stories.models), ['627:a1', '627:a2', '627:n1', '109:b1', '109:m1', '109:b2']);

    // The answer let all three go: opening Neutral once more asks for nothing.
    page.state().collapsed[0] = true;
    reader.open_relevance_group(0);
    assert.equal(page.by_hash().length, 4);
});

test('a request by hash still out when its group is collapsed and opened again is not sent a second time, and its slow answer puts the story in the list once', () => {
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    const reader = page.reader;
    reader.clear_realtime_new_stories();
    page.state().collapsed[0] = true;
    arrive(page, '627:n1', rank(0, 1796000400), { 2: 2, 1: 0, 0: 7, '-1': 1, '-2': 0 });

    // Opened, collapsed and opened again before the answer comes: one request for the story.
    reader.open_relevance_group(0);
    page.state().collapsed[0] = true;
    reader.open_relevance_group(0);
    assert.deepEqual(plain(page.by_hash().map(request => request.data.h)), [['627:n1'], ['627:n1']]);

    page.answer(page.by_hash()[1], { code: 1, relevance_counts: { 2: 2, 1: 0, 0: 7, '-1': 1, '-2': 0 }, relevance_hidden: 0,
        stories: [placed('627:n1', 0, 1796000400)] });
    assert.deepEqual([hashes(page.assets.stories.models), page.rows],
        [['627:a1', '627:a2', '627:n1', '109:b1', '109:b2'], [{ lit_inserted: ['627:n1'] }]]);
});

test('a story a press moved above the cursor of an open group whose request by hash fails is kept for the group, and asked for again when the group is collapsed and opened again', () => {
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    const reader = page.reader;
    reader.press_relevance('627:a1', -1);
    page.answer(page.presses()[0], { code: 1, value: -1, moved_count: 1,
        moved: [{ story_hash: '109:m1', tier: 0, rank: rank(0, 1796000250) }],
        relevance_counts: { 2: 2, 1: 0, 0: 7, '-1': 1, '-2': 0 }, relevance_hidden: 0 });
    // Neutral is open and paging has passed the story's place, so it is asked for by hash, and the request fails.
    assert.deepEqual(plain(page.by_hash().map(request => request.data.h)), [['109:m1']]);
    fail_twice(page, page.by_hash()[0]);
    assert.equal(page.assets.stories.get_by_story_hash('109:m1'), undefined);

    // The reader collapses Neutral and opens it again: the story is asked for again and put at its place.
    page.state().collapsed[0] = true;
    reader.open_relevance_group(0);
    const again = page.by_hash()[2];
    assert.deepEqual(plain(again.data.h), ['109:m1']);
    page.answer(again, { code: 1, relevance_counts: { 2: 2, 1: 0, 0: 7, '-1': 1, '-2': 0 }, relevance_hidden: 0,
        stories: [placed('109:m1', 0, 1796000250)] });
    assert.deepEqual(hashes(page.assets.stories.models), ['627:a1', '627:a2', '109:b1', '109:m1', '109:b2']);
});

test('Undo places the stories from its own answer, and one the server could no longer honour leaves them where they are and still says the press was undone', () => {
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    page.reader.press_relevance('627:a1', 1);
    page.answer(page.presses()[0], { code: 1, value: 1, moved: [{ story_hash: '109:b2', tier: 2, rank: rank(2, 1796000099) }],
        relevance_counts: { 2: 3, 1: 0, 0: 5, '-1': 1, '-2': 0 }, relevance_hidden: 0 });
    page.reader.undo_relevance_press();
    const undo = page.presses()[1];
    assert.deepEqual([undo.data.value, undo.data.snapshot, JSON.parse(undo.data.undo_moved).length], [0, 'b6339ee6eb', 1]);
    // apps/relevance/moves.py: undone, with the stories moved back to their places and the counts.
    page.answer(undo, { code: 1, value: 0, undone: true, moved: [{ story_hash: '109:b2', tier: 0, rank: rank(0, 1796000200) }],
        relevance_counts: PRESS_COUNTS, relevance_hidden: 0 });
    assert.deepEqual(hashes(page.assets.stories.models), ['627:a1', '627:a2', '109:b1', '109:b2']);
    assert.deepEqual([page.count(2), page.count(0), page.toast().text], [2, 6, 'Undone.']);

    // Pressed again, and the Undo comes too late for the server: the rows stay.
    page.reader.press_relevance('627:a1', 1);
    page.answer(page.presses()[2], { code: 1, value: 1, moved: [{ story_hash: '109:b2', tier: 2, rank: rank(2, 1796000099) }],
        relevance_counts: { 2: 3, 1: 0, 0: 5, '-1': 1, '-2': 0 }, relevance_hidden: 0 });
    page.reader.undo_relevance_press();
    page.answer(page.presses()[3], { code: 1, value: 0, undone: false, moved: [] });
    assert.deepEqual([hashes(page.assets.stories.models), page.toast().text],
        [['627:a1', '109:b2', '627:a2', '109:b1'], 'Undone.']);
});

test('a press that fails moves nothing and puts the story back as the server last had it', () => {
    const page = press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    page.reader.press_relevance('627:a1', 1);
    page.requests.filter(request => request.url == '/relevance/feedback')[0].error({ status: 500 }, 'error', 'Internal Server Error');
    assert.deepEqual([hashes(page.assets.stories.models), page.rows.length, page.by_hash().length, page.count(2),
        page.assets.stories.get_by_story_hash('627:a1').get('relevance_vote'), page.toast().action],
    [['627:a1', '627:a2', '109:b1', '109:b2'], 0, 0, 2, 0, 'retry']);
});

// relevance_order.test.js: an element that keeps its children in order, and a $ over such elements that does what
// Backbone and the story views ask of jQuery here: make an element, append, put in place, take out and empty. Anything
// else the views call on it (classes, attributes, events, scrolling) does nothing and returns the same $, and is(...)
// says no, so nothing is measured.
function element() {
    const node = {
        children: [], parentNode: null,
        appendChild(child) { take_out(child); child.parentNode = node; node.children.push(child); return child; },
        insertBefore(child, next) {
            if (!next) return node.appendChild(child);
            take_out(child);
            child.parentNode = node;
            node.children.splice(node.children.indexOf(next), 0, child);
            return child;
        },
        removeChild(child) { node.children.splice(node.children.indexOf(child), 1); child.parentNode = null; return child; },
        getBoundingClientRect: () => ({ top: 0, left: 0, width: 0, height: 0 }),
    };
    return node;
}
const take_out = node => node.parentNode && node.parentNode.removeChild(node);

function dom(target) {
    if (target && target.is_dom) return target;
    if (typeof target == 'string' && target[0] == '<') return wrap([element()]);
    if (target && target.appendChild) return wrap([target]);
    if (Array.isArray(target)) return wrap(target);
    return wrap([]);
}

function wrap(nodes) {
    const children = items => [].concat(...items).flatMap(item => (item && item.is_dom ? item.nodes : [item]));
    const methods = {
        is_dom: true, nodes, length: nodes.length, 0: nodes[0],
        append(...items) { if (nodes.length) children(items).forEach(child => nodes[0].appendChild(child)); return found; },
        html(items) { found.empty(); return found.append(items || []); },
        empty() { nodes.forEach(node => node.children.slice().forEach(take_out)); return found; },
        remove() { nodes.forEach(take_out); return found; },
        find: () => wrap([]),
        is: () => false,
    };
    const found = new Proxy(methods, { get: (target, name) => (name in target || typeof name == 'symbol' ? target[name] : () => found) });
    return found;
}

// relevance_order.test.js: the press page above drawn by the reader's own story titles and story pane in Feed view
// (views/story_titles_view.js, story_title_view.js, story_list_view.js, story_detail_view.js) on elements as above.
// The rows' and stories' drawing is left out: each draws an empty element. Motion is off.
function drawn_press_page(stories, answer) {
    const page = relevance_page(stories, answer, { view_settings: { 'river:Port and Shipping': { o: 'relevance', l: 'split' } } });
    const { NEWSBLUR, context } = page;
    page.reader.draw_relevance_toast = () => {};
    const get_feed = page.assets.get_feed;
    page.assets.get_feed = feed_id => { const feed = get_feed(feed_id); return feed && Object.assign(feed, { on() {}, off() {} }); };
    NEWSBLUR.motion = { duration: () => 0, slide() {}, watch() {}, remove() {}, unwatch_parts() {}, depart() {} };
    page.reader.$s = Object.assign(page.reader.$s, { $story_titles: dom(element()), $feed_scroll: dom(element()), $story_pane: dom(element()) });
    const $ = Object.assign(function (target) { return dom(target); }, context.$, { make: () => wrap([element()]) });
    context.$ = context.jQuery = context.Backbone.$ = $;
    for (const source of ['views/story_title_view.js', 'views/story_detail_view.js', 'views/story_titles_view.js', 'views/story_list_view.js']) {
        vm.runInContext(read('media/js/newsblur/' + source), context);
    }
    NEWSBLUR.Views.StoryTitleView.prototype.render = function () { this.$st = this.$el; return this; };
    NEWSBLUR.Views.StoryDetailView.prototype.render = function () { return this; };
    NEWSBLUR.Views.StoryDetailView.prototype.attach_handlers = function () {};
    const collection = page.assets.stories;
    const titles = new NEWSBLUR.Views.StoryTitlesView({ el: element(), collection, $story_titles: page.reader.$s.$story_titles });
    const pane = new NEWSBLUR.Views.StoryListView({ el: element(), collection });
    NEWSBLUR.app.story_titles = titles;
    NEWSBLUR.app.story_list = pane;
    // relevance_order.test.js: the first page came before the views, so they draw it as they draw a page.
    titles.add({ added: collection.length });
    pane.render();
    // relevance_order.test.js: which story each drawn element is, in the order the titles and the pane hold them.
    const order = view => view.el.children.map(child => [...view.stories].find(each => each.el === child).model.get('story_hash'));
    return Object.assign(page, {
        titles, pane,
        rows: () => order(titles), shown: () => order(pane),
        // relevance_order.test.js: the story views the list calls when it asks its stories to draw their training
        // again, excluding the list container's own layout listener.
        listening: () => (collection._events['render:intelligence'] || []).map(event => event.context).filter(view => view !== titles),
        presses: () => page.requests.filter(request => request.url == '/relevance/feedback'),
    });
}

test('a story a press moves out of the list takes its row and its story in the pane with it, nothing holding or calling them after, and a page that brings it back gives it a row and a story of their own', () => {
    const page = drawn_press_page(PRESS_LIST(), { cursor: rank(0, 1796000200) + ':109:b2', relevance_counts: PRESS_COUNTS });
    const leaving = page.assets.stories.get_by_story_hash('109:b1');
    const departed = [leaving.story_title_view, leaving.story_view];
    assert.deepEqual([page.rows(), page.shown(), page.listening().length], [hashes(PRESS_LIST()), hashes(PRESS_LIST()), 8]);

    // More on 627:a1 moves 109:b2 up, among the stories loaded, and 109:b1 below where paging has got to.
    page.reader.press_relevance('627:a1', 1);
    page.answer(page.presses()[0], { code: 1, value: 1, moved: [
        { story_hash: '109:b2', tier: 2, rank: rank(2, 1796000099) },
        { story_hash: '109:b1', tier: -1, rank: rank(-1, 1796000300) },
    ], relevance_counts: { 2: 3, 1: 0, 0: 5, '-1': 2, '-2': 0 }, relevance_hidden: 0 });
    assert.deepEqual([page.rows(), page.shown()], [['627:a1', '109:b2', '627:a2'], ['627:a1', '109:b2', '627:a2']]);
    // Neither the list nor the story the row and the pane drew hold the views that left, and nothing calls them.
    assert.deepEqual([page.listening().length, page.listening().filter(view => departed.includes(view)).length], [6, 0]);
    assert.deepEqual(departed.map(view => Object.keys(leaving._events || {}).filter(name => leaving._events[name].some(event => event.context === view))), [[], []]);
    assert.deepEqual(departed.map(view => [page.titles.stories.includes(view), page.pane.stories.includes(view), view.el.parentNode]), [[false, false, null], [false, false, null]]);

    // The page that reaches its new place brings it back: a new story in the list, with a row and a story of its own
    // that the list calls and that follow a press on it.
    page.load_page(2);
    page.answer(page.river_pages()[1], page_answer([placed('109:b1', -1, 1796000300)], rank(-1, 1796000300) + ':109:b1'));
    const back = page.assets.stories.get_by_story_hash('109:b1');
    assert.notEqual(back, leaving);
    assert.deepEqual([page.rows(), page.shown()], [['627:a1', '109:b2', '627:a2', '109:b1'], ['627:a1', '109:b2', '627:a2', '109:b1']]);
    const fresh = [back.story_title_view, back.story_view];
    assert.deepEqual(fresh.map(view => !departed.includes(view) && page.listening().includes(view)), [true, true]);
    assert.deepEqual(fresh.map(view => back._events['change:relevance_vote'].some(event => event.context === view)), [true, true]);
});
