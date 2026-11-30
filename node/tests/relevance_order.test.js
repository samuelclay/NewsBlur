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
        utils: { compute_story_score: () => 0 },
    };
    const requests = [];
    const group = name => ({ add: request => requests.push(Object.assign(request, { group: name })), clear() {} });
    const jquery = {
        extend: Object.assign, isFunction: fn => typeof fn === 'function', toJSON: JSON.stringify,
        manageAjax: { create: name => group(name) },
    };
    const context = vm.createContext({
        NEWSBLUR, clearTimeout() {}, setTimeout() {}, gettext, ngettext, interpolate,
        $: jquery, jQuery: jquery, window: { addEventListener() {} },
    });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/underscore.string.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/classifier_filter_utils.js', 'newsblur/common/relevance_order.js',
        'newsblur/common/relevance_press.js', 'newsblur/models/stories.js', 'newsblur/common/assetmodel.js',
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
