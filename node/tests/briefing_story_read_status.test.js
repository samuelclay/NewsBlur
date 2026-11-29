const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function briefing_reader() {
    const NEWSBLUR = {
        Models: {}, Collections: {}, Views: {}, app: {}, Globals: { is_authenticated: true }, Preferences: { read_story_delay: -1, default_read_filter: 'all', view_settings: {} },
        log() {}, reader: { flags: { river_view: true }, active_feed: 'river:' }, utils: { compute_story_score: () => 0 },
    };
    const jquery = { extend: Object.assign, isFunction: fn => typeof fn === 'function', toJSON: JSON.stringify };
    const context = vm.createContext({
        NEWSBLUR, clearTimeout, gettext: text => text, $: jquery, jQuery: jquery, window: { addEventListener() {} },
    });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/underscore.string.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/classifier_filter_utils.js', 'newsblur/models/stories.js', 'newsblur/views/story_detail_view.js', 'newsblur/common/assetmodel.js', 'newsblur/reader/reader.js',
        'newsblur/views/dashboard_river_view.js', 'newsblur/views/dashboard_rivers_view.js']) {
        vm.runInContext(fs.readFileSync(path.join(__dirname, '../../media/js', source), 'utf8'), context);
    }
    NEWSBLUR.Collections.Comments = context.Backbone.Collection;
    const summary = { id: 'article', story_hash: '1:abc123', story_feed_id: 1, read_status: 1 };
    const curated = { ...summary };
    const other = { story_hash: '1:other', read_status: 1 };
    const requests = [];
    const stories = new NEWSBLUR.Collections.Stories([summary]);
    const queue = { add: request => requests.push(request) };
    NEWSBLUR.assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories, queued_read_stories: {}, pending_unread_requests: {},
        briefing_data: { briefings: [{ summary_story: summary, curated_stories: [curated, other] }] },
        get_feed: () => undefined,
        ajax: { queue, queue_clear: queue, rapid: queue },
    });

    const dashboard = new NEWSBLUR.Collections.Stories([summary]);
    const feed = new context.Backbone.Model({ nt: 1 });
    feed.force_update_counts = () => {};
    function dashboard_side(rivers) {
        return Object.assign(Object.create(NEWSBLUR.Views.DashboardRivers.prototype), { rivers });
    }
    const river = Object.assign(Object.create(NEWSBLUR.Views.DashboardRiver.prototype), {
        cache: { story_hashes: [summary.story_hash] }, options: { dashboard_stories: dashboard },
    });
    stories.on('change:read_status', river.check_read_stories, river);
    NEWSBLUR.app.dashboard_rivers = {
        left: dashboard_side([river]),
        right: dashboard_side([]),
    };
    const reader = Object.assign(Object.create(NEWSBLUR.Reader.prototype), NEWSBLUR.reader);
    NEWSBLUR.reader = reader;
    function notify(status) {
        reader.handle_realtime_update('subscriber', 'story:' + status + ':' + summary.story_hash);
    }

    function rebuild() {
        const briefing = NEWSBLUR.assets.briefing_data.briefings[0];
        stories.reset([briefing.summary_story, ...briefing.curated_stories], { silent: true });
        return stories.get_by_story_hash(summary.story_hash);
    }
    return { preferences: NEWSBLUR.Preferences, views: NEWSBLUR.Views, assets: NEWSBLUR.assets, stories, summary, curated, other, requests, rebuild, dashboard, reader, notify, feed };
}

test('the manual footer only offers marking for persistent stories, including unfollowed feeds', () => {
    const { stories, views } = briefing_reader();
    function has_button(hash, feed_id) {
        stories.reset([{story_hash: hash, story_feed_id: feed_id}]);
        const rendered = views.StoryDetailView.prototype.template({
            story: stories.at(0), story_header: '', feed: null, options: { skip_content: true }, truncatable: false,
            sharing_services: [], show_sideoption_email: false, show_sideoption_train: false, show_sideoption_save: false,
            show_sideoption_share: false, show_sideoption_related: false, show_sideoption_ask_ai: false,
            show_sideoption_listen: false, inline_story_title: false,
        });
        return rendered.includes('NB-feed-story-toggle-read');
    }
    assert.equal(has_button('briefing-admin:243', 0), false);
    assert.equal(has_button('362:123abc', 362), true);
});

function pending_lookups(requests) {
    const pending = requests.filter(req => req.url === '/reader/story_read_status' && !req.answered);
    assert.ok(pending.length);
    return pending;
}

function settle_lookups(lookups, answer) {
    for (const lookup of lookups) {
        lookup.answered = true;
        answer(lookup);
    }
}

function answer_lookups(requests, hash, status) {
    settle_lookups(pending_lookups(requests), req => req.success({ story_hash: hash, read_status: status }));
}

test('a rejected unread action restores the briefing and its rebuilt story', () => {
    const { stories, summary, curated, other, requests, rebuild } = briefing_reader();
    const story = stories.at(0);
    story.toggle_read_status();
    assert.equal(story.get('read_status'), 0);
    assert.equal(summary.read_status, 0);
    assert.equal(curated.read_status, 0);
    assert.equal(other.read_status, 1);
    const displayed = rebuild();
    assert.notEqual(displayed, story);
    assert.equal(displayed.get('read_status'), 0);
    let displayed_error;
    displayed.on('change:read_status', (model, status, options) => { displayed_error = options.message; });
    requests[0].success({ code: -1, message: 'Story is too old to mark unread' });
    assert.equal(displayed.get('read_status'), 1);
    assert.equal(displayed_error, 'Story is too old to mark unread');
    assert.equal(story.get('read_status'), 1);
    assert.equal(summary.read_status, 1);
    assert.equal(curated.read_status, 1);
});

test('a rejection from an earlier unread action cannot undo a later toggle', () => {
    const { stories, summary, curated, requests, rebuild } = briefing_reader();
    const original = stories.at(0);
    original.toggle_read_status();
    const displayed = rebuild();
    displayed.toggle_read_status();
    let stale_error;
    original.on('change:read_status', (model, status, options) => { stale_error = options.message; });
    requests[0].success({ code: -1, message: 'Superseded by an explicit read' });
    assert.equal(stale_error, undefined);
    assert.equal(summary.read_status, 1);

    // briefing_story_read_status.test.js: reject an older request while a newer unread is still pending.
    displayed.toggle_read_status();
    const older_unread = requests.at(-1);
    displayed.toggle_read_status();
    displayed.toggle_read_status();
    older_unread.success({ code: -1, message: 'Superseded by another unread' });
    assert.equal(summary.read_status, 0);
    assert.equal(curated.read_status, 0);
    assert.equal(displayed.get('read_status'), 0);
    assert.equal(rebuild().get('read_status'), 0);
    requests.at(-1).success({ code: -1, message: 'Latest request failed' });
    assert.equal(stories.at(0).get('read_status'), 1);
});

test('a confirmed unread survives a briefing rebuild and a late HTTP rejection', () => {
    const { stories, notify, requests, rebuild, summary } = briefing_reader();
    stories.at(0).toggle_read_status();
    const displayed = rebuild();
    notify('unread');
    requests[0].success({ code: -1, message: 'Late rejection' });
    answer_lookups(requests, summary.story_hash, 0);
    assert.equal(displayed.get('read_status'), 0);
    assert.equal(rebuild().get('read_status'), 0);
});

test('a dashboard notification updates its own story and the next briefing even when the reader is empty', () => {
    const { stories, dashboard, notify, requests, rebuild, summary } = briefing_reader();
    stories.at(0).toggle_read_status();
    stories.reset([]);
    notify('unread');
    requests[0].success({ code: -1 });
    answer_lookups(requests, summary.story_hash, 0);
    assert.equal(dashboard.at(0).get('read_status'), 0);
    assert.equal(rebuild().get('read_status'), 0);
    stories.reset([]);
    notify('read');
    assert.equal(dashboard.at(0).get('read_status'), 1);
    assert.equal(rebuild().get('read_status'), 1);
});

test('a superseded request cannot retry over a newer toggle or retire its rollback', () => {
    const { stories, notify, requests, rebuild } = briefing_reader();
    const story = stories.at(0);
    story.toggle_read_status();
    notify('unread');
    story.toggle_read_status();
    story.toggle_read_status();
    const request_count = requests.length;
    requests[0].error({ status: 503 }, 'error', 'Service Unavailable');
    assert.equal(requests.length, request_count);
    requests.at(-1).success({ code: -1, message: 'Latest request failed' });
    assert.equal(rebuild().get('read_status'), 1);
});

test('a late success cannot apply an earlier server read over a new local unread', () => {
    const { stories, notify, requests, rebuild } = briefing_reader();
    const story = stories.at(0);
    story.toggle_read_status();
    notify('unread');
    notify('read');
    const displayed = rebuild();
    displayed.toggle_read_status();
    displayed.toggle_read_status();
    requests[0].success({ code: 1 });
    assert.equal(displayed.get('read_status'), 0);
    requests.at(-1).success({ code: -1 });
    assert.equal(displayed.get('read_status'), 1);
});

const network_error = request => request.error({ status: 503 }, 'error', 'Service Unavailable');
const lost_authentication = request => request.success({ authenticated: false });
const abort = request => request.error({ status: 0 }, 'abort', 'abort');
const reject = request => request.success({ code: -1, message: 'Too old' });
const accept = request => request.success({ code: 1 });

test('a cutoff read updates the standalone feed and its buffer but keeps Saved and Briefing unread', () => {
    const { reader, stories, dashboard, summary, requests, notify } = briefing_reader();
    const hash = summary.story_hash;
    reader.active_feed = 1;
    dashboard.read_context = 'explicit';
    reader.realtime_new_story_list = () => ({ key: '1|newest|all', unread_only: false });
    reader.show_realtime_new_stories_pill = () => {};
    const buffered = { read_status: 1 };
    reader.realtime_new_stories = { key: '1|newest|all', buffered: { [hash]: buffered }, overflow: {} };
    notify('unread');
    reader.handle_realtime_update('subscriber', 'story:invalidate:' + hash);
    assert.deepEqual(requests.map(r => r.data.read_context).sort(), ['explicit', 'single_feed']);
    for (const req of requests) {
        req.success({ story_hash: hash, read_status: req.data.read_context === 'explicit' ? 0 : 1 });
    }
    assert.equal(stories.at(0).get('read_status'), 1);
    assert.equal(buffered.read_status, 1);
    assert.equal(dashboard.at(0).get('read_status'), 0);
    assert.equal(summary.read_status, 0);
});

test('a second click in Saved changes the feed badge only if its RSS copy changes', () => {
    const { assets, reader, stories, dashboard, feed, requests, notify, summary } = briefing_reader();
    reader.active_feed = 1;
    dashboard.read_context = 'explicit';
    assets.get_feed = id => id === 1 ? feed : undefined;
    const story = stories.at(0);
    story.toggle_read_status();
    notify('read');
    accept(requests[0]);
    settle_lookups(pending_lookups(requests), req => req.success({
        story_hash: summary.story_hash, read_status: req.data.read_context === 'single_feed' ? 1 : 0
    }));
    assert.equal(story.get('read_status'), 1);
    assert.equal(dashboard.at(0).get('read_status'), 0);
    assert.equal(feed.get('nt'), 1);
    dashboard.at(0).toggle_read_status();
    assert.equal(story.get('read_status'), 1);
    assert.equal(dashboard.at(0).get('read_status'), 1);
    assert.equal(feed.get('nt'), 1);
    dashboard.at(0).toggle_read_status();
    assert.equal(feed.get('nt'), 2);
});

test('Read History follows the mutation result while a Saved copy uses its own verified status', () => {
    const { reader, stories, dashboard, requests, notify, summary } = briefing_reader();
    reader.active_feed = 'read';
    dashboard.read_context = 'explicit';
    const story = stories.at(0);
    let message;
    story.on('change:read_status', (model, status, options) => { message = options.message; });
    story.toggle_read_status();
    notify('unread');
    reject(requests[0]);
    const lookups = pending_lookups(requests);
    assert.deepEqual(lookups.map(req => req.data.read_context), ['explicit']);
    settle_lookups(lookups, req => req.success({ story_hash: summary.story_hash, read_status: 0 }));
    assert.equal(story.get('read_status'), 1);
    assert.equal(message, 'Too old');
    assert.equal(dashboard.at(0).get('read_status'), 0);
    assert.equal(summary.read_status, 0);
});

for (const source of [1, 'social:72']) {
    test('an oldest-first unread in ' + source + ' outside the 500 newest keeps its manual action after navigation', () => {
        const { reader, assets, stories, dashboard, feed, preferences, requests } = briefing_reader();
        reader.active_feed = source;
        reader.flags = { social_view: source !== 1 };
        preferences.view_settings[source] = { o: 'oldest', r: 'unread' };
        assets.briefing_data = null;
        dashboard.reset([]);
        feed.set({ id: source, user_id: 72 });
        assets.get_feed = () => feed;
        assets.feeds = { get: () => feed };
        assets.ajax.feed = { add: assets.ajax.queue.add, clear() {} };
        function load() {
            if (source === 1) assets.load_feed(source, 1, true);
            else assets.fetch_social_stories(source, 1, undefined, undefined, true);
            return requests.at(-1);
        }
        const unread_by_date = Array.from({ length: 501 }, (_, i) => ({
            id: i + 1, story_hash: '1:' + i.toString(16).padStart(6, '0'), story_feed_id: 1, read_status: 0
        }));
        const unread_page = load();
        assert.equal(unread_page.data.read_filter, 'unread');
        assert.equal(unread_page.data.order, 'oldest');
        unread_page.success({ stories: unread_by_date.slice(0, 6) });
        const oldest = stories.at(0), hash = oldest.get('story_hash');
        oldest.toggle_read_status();
        oldest.toggle_read_status();
        const action = requests.at(-1);
        assert.equal(action.url, '/reader/mark_story_hash_as_unread');
        if (source === 1) {
            reader.realtime_new_stories = { key: '1|oldest|unread', buffered: { [hash]: { read_status: 0 } }, overflow: {} };
            reader.realtime_new_story_list = () => ({ unread_only: true });
            reader.show_realtime_new_stories_pill = () => {};
        }
        // briefing_story_read_status.test.js: the user switches to All while the unread list is still on screen.
        delete preferences.view_settings[source];
        const next_page = load();
        assert.equal(next_page.data.read_filter, 'all');
        reader.recheck_committed_story_reads([hash]);
        accept(action);
        assert.equal(requests.filter(req => req.url === '/reader/story_read_status').length, 0);
        assert.equal(oldest.get('read_status'), 0);
        assert.equal(assets.pending_unread_requests[hash], undefined);

        const newest_500 = new Set(unread_by_date.slice(-500).map(row => row.story_hash));
        const all_rows = unread_by_date.slice(0, 6).map(row => ({ ...row, read_status: Number(!newest_500.has(row.story_hash)) }));
        next_page.success({ stories: all_rows });
        const displayed = stories.at(0);
        assert.equal(displayed.get('read_status'), 1);
        displayed.toggle_read_status();
        reader.recheck_committed_story_reads([hash]);
        accept(requests.at(-1));
        const lookup = pending_lookups(requests);
        assert.deepEqual(lookup.map(req => req.data.read_context), [source === 1 ? 'single_feed' : source]);
        settle_lookups(lookup, req => req.success({ story_hash: hash, read_status: Number(!newest_500.has(hash)) }));
        assert.equal(displayed.get('read_status'), 1);
        assert.equal(oldest.get('read_status'), 0);
        if (source === 1) assert.equal(reader.realtime_new_stories.buffered[hash].read_status, 0);
    });
}

test('a Blurblog dashboard uses its own unread filter while the main reader displays All', () => {
    const { reader, assets, dashboard, feed, requests, stories } = briefing_reader();
    stories.reset([]);
    assets.briefing_data = null;
    assets.ajax.dashboard = assets.ajax.queue;
    feed.set('user_id', 72);
    assets.get_feed = () => feed;
    assets.fetch_dashboard_stories('social:72', [], 1, dashboard, { order: 'oldest', read_filter: 'unread' }, () => {});
    const request = requests.at(-1);
    assert.equal(request.url, '/social/stories/72/');
    const hash = '1:aaa111';
    request.success({ stories: [{ id: 'oldest', story_hash: hash, story_feed_id: 1, read_status: 0 }] });
    dashboard.at(0).toggle_read_status();
    dashboard.at(0).toggle_read_status();
    const action = requests.at(-1);
    reader.recheck_committed_story_reads([hash]);
    accept(action);
    assert.equal(requests.filter(req => req.url === '/reader/story_read_status').length, 0);
    assert.equal(dashboard.at(0).get('read_status'), 0);
    assert.equal(assets.pending_unread_requests[hash], undefined);
});

for (const [scenario, source, read_filter, options, response_context] of [
    ['a saved-filtered RSS search', 1, 'starred', { query: 'trains' }, 'verified'],
    ['a date range promoted from Unread in a Blurblog', 'social:72', 'unread', { date_filter_start: '2019-01-01' }, 'verified'],
    ['an All request that the server marks unverifiable', 1, 'all', {}, null],
    ['an older server that omits the context for All', 'social:72', 'all', {}, undefined],
]) {
    test(scenario + ' reconciles the reader, a Blurblog dashboard and a cached briefing', () => {
        const { reader, assets, stories, dashboard, summary, feed, preferences, requests } = briefing_reader();
        const main_context = source === 1 ? 'single_feed' : source;
        const widget = 'social:81';
        const hash = summary.story_hash;
        reader.active_feed = source;
        reader.flags = { social_view: source !== 1, search: options.query, date_filter_start: options.date_filter_start };
        preferences.view_settings[source] = { r: read_filter };
        assets.ajax.feed = { add: assets.ajax.queue.add, clear() {} };
        assets.ajax.dashboard = assets.ajax.queue;
        const blurblog = feed.clone().set({ id: 'social:72', user_id: 72 });
        const dashboard_feed = feed.clone().set({ id: widget, user_id: 81 });
        assets.get_feed = id => id === widget ? dashboard_feed : id === 'social:72' ? blurblog : feed;
        assets.feeds = { get: () => feed };
        if (source === 1) assets.load_feed(source, 1, true);
        else assets.fetch_social_stories(source, 1, undefined, undefined, true);
        assets.fetch_dashboard_stories(widget, [], 1, dashboard, { ...options, read_filter }, () => {});
        const [main, card] = requests;
        assert.equal(main.url, source === 1 ? '/reader/feed/1' : '/social/stories/72/');
        assert.equal(card.url, '/social/stories/81/');
        for (const [request, context] of [[main, main_context], [card, widget]]) {
            assert.equal(request.data.read_filter, read_filter);
            for (const [key, value] of Object.entries(options)) assert.equal(request.data[key], value);
            const page = { stories: [{ ...summary }] };
            if (response_context !== undefined) page.read_context = response_context && context;
            request.success(page);
        }
        const displayed = stories.at(0);
        displayed.toggle_read_status();
        const unread = requests.at(-1);
        reader.recheck_committed_story_reads([hash]);
        accept(unread);
        const checks = pending_lookups(requests);
        const expected = response_context === null ? ['explicit'] : ['explicit', main_context, widget];
        assert.deepEqual(checks.map(req => req.data.read_context).sort(), expected.sort());
        settle_lookups(checks, req => req.success({
            story_hash: hash, read_status: Number(req.data.read_context !== 'explicit')
        }));
        assert.equal(displayed.get('read_status'), Number(response_context !== null));
        assert.equal(dashboard.at(0).get('read_status'), Number(response_context !== null));
        assert.equal(summary.read_status, 0);
    });
}

test('a later Blurblog dashboard page cannot change the read rules of already displayed stories', () => {
    const { reader, assets, stories, dashboard, feed, requests } = briefing_reader();
    stories.reset([]);
    assets.briefing_data = null;
    assets.ajax.dashboard = assets.ajax.queue;
    feed.set('user_id', 72);
    assets.get_feed = () => feed;
    function page(number, hash, context) {
        assets.fetch_dashboard_stories('social:72', [], number, dashboard,
            { read_filter: 'unread', query: 'trains' }, () => {});
        const result = { stories: [{ id: hash, story_hash: hash, story_feed_id: 1, read_status: 0 }] };
        if (context !== undefined) result.read_context = context;
        requests.at(-1).success(result);
    }
    const first = '1:aaa001', second = '1:aaa002';
    page(1, first, 'social:72');
    page(2, second, undefined);
    reader.recheck_committed_story_reads([first, second]);
    const checks = pending_lookups(requests);
    assert.deepEqual(checks.map(req => req.data.story_hash), [first]);
    settle_lookups(checks, req => req.success({ story_hash: first, read_status: 1 }));
    assert.equal(dashboard.get_by_story_hash(first).get('read_status'), 1);
    assert.equal(dashboard.get_by_story_hash(second).get('read_status'), 0);
    page(3, '1:aaa003', 'social:72');
    const count = requests.length;
    reader.recheck_committed_story_reads([second]);
    assert.equal(requests.length, count);
});

test('a pending readback follows a rebuilt Blurblog without applying the former feed cutoff to it', () => {
    const { reader, stories, dashboard, summary, requests, notify, rebuild } = briefing_reader();
    reader.active_feed = 1;
    dashboard.read_context = 'explicit';
    const original = stories.at(0);
    original.toggle_read_status();
    notify('read');
    accept(requests.at(-1));
    const lookups = requests.slice(1);
    reader.active_feed = 'social:72';
    reader.flags.social_view = true;
    const social = rebuild();
    const changes = [];
    social.on('change:read_status', (model, value) => changes.push(value));
    for (const req of lookups) {
        req.success({ story_hash: summary.story_hash, read_status: req.data.read_context === 'explicit' ? 0 : 1 });
    }
    assert.deepEqual(changes, []);
    const social_lookup = requests.find(req => req.data.read_context === 'social:72');
    assert.ok(social_lookup);
    social_lookup.success({ story_hash: summary.story_hash, read_status: 1 });
    assert.deepEqual(changes, [1]);
    assert.equal(dashboard.at(0).get('read_status'), 0);
    assert.equal(summary.read_status, 0);
});

for (const [failure, fail_lookup] of [
    ['timed out', lookup => lookup.error({ status: 0 }, 'timeout', 'timeout')],
    ['returned no status', lookup => lookup.success({})],
    ['returned an invalid status', lookup => lookup.success({ story_hash: lookup.data.story_hash, read_status: 2 })],
    ['returned the wrong hash', lookup => lookup.success({ story_hash: '1:ffffff', read_status: 0 })],
]) {
    test('a rejected unread restores its message and count when the lookup ' + failure, () => {
        const { assets, stories, dashboard, feed, requests, rebuild, notify } = briefing_reader();
        const story = stories.at(0);
        assets.get_feed = id => id === story.get('story_feed_id') ? feed : undefined;
        story.toggle_read_status();
        const displayed = rebuild();
        let message;
        displayed.on('change:read_status', (model, status, options) => { message = options.message; });
        notify('unread');
        reject(requests.at(-1));
        settle_lookups(pending_lookups(requests), fail_lookup);
        assert.equal(displayed.get('read_status'), 1);
        assert.equal(dashboard.at(0).get('read_status'), 1);
        assert.equal(feed.get('nt'), 1);
        assert.equal(message, 'Too old');
    });
}

test('a saved story keeps its original read rules after changing views during the request', () => {
    const { reader, stories, notify, requests } = briefing_reader();
    reader.flags.starred_view = true;
    stories.at(0).toggle_read_status();
    reader.flags.starred_view = false;
    notify('read');
    accept(requests.at(-1));
    assert.ok(pending_lookups(requests).some(req => req.data.read_context === 'explicit'));
});

test('a postcommit invalidation repairs a precommit lookup and coalesces overlapping notifications', () => {
    const { assets, reader, stories, dashboard, requests, notify, summary, rebuild } = briefing_reader();
    const hash = summary.story_hash;
    const invalidate = () => reader.handle_realtime_update('subscriber', 'story:invalidate:1:absent,' + hash);
    invalidate();
    assert.equal(requests.length, 0);
    stories.at(0).toggle_read_status();
    notify('read');
    notify('unread');
    accept(requests.at(-1));
    answer_lookups(requests, hash, 0);
    assert.equal(assets.pending_unread_requests[hash], undefined);
    stories.reset([]);
    invalidate();
    const committed = pending_lookups(requests);
    const count = requests.length;
    invalidate();
    invalidate();
    assert.equal(requests.length, count);
    settle_lookups(committed, req => req.success({ story_hash: hash, read_status: 0 }));
    assert.equal(requests.length, count + committed.length);
    answer_lookups(requests, hash, 1);
    assert.equal(dashboard.at(0).get('read_status'), 1);
    assert.equal(rebuild().get('read_status'), 1);
    assert.equal(assets.pending_unread_requests[hash], undefined);
    invalidate();
    assert.equal(requests.length, count + committed.length);
});

test('a late postcommit lookup cannot undo a new local unread', () => {
    const { reader, stories, requests, notify, summary } = briefing_reader();
    notify('unread');
    reader.handle_realtime_update('subscriber', 'story:invalidate:' + summary.story_hash);
    const committed = pending_lookups(requests);
    stories.at(0).toggle_read_status();
    stories.at(0).toggle_read_status();
    settle_lookups(committed, req => req.success({ story_hash: summary.story_hash, read_status: 1 }));
    assert.equal(stories.at(0).get('read_status'), 0);
    reject(requests.at(-1));
    assert.equal(stories.at(0).get('read_status'), 1);
});

for (const [outcome, snapshot, newer, expected] of [
    ['the third unread succeeded', 0, null, 0],
    ['a different device read it', 1, null, 1],
    ['the lookup failed', 'error', null, 0],
    ['the lookup was cancelled', 'abort', null, 0],
    ['the lookup returned no story', null, null, 0],
    ['an old unread echo arrived during the lookup', 0, 'unread', 1],
    ['an old read echo arrived during the lookup', 1, 'read', 0],
    ['the user toggled twice again', 1, 'local', 0],
]) {
    test('two older echoes during a third toggle: ' + outcome, () => {
        const { assets, stories, dashboard, feed, requests, rebuild, notify, summary } = briefing_reader();
        const story = stories.at(0);
        assets.get_feed = id => id === story.get('story_feed_id') ? feed : undefined;
        story.toggle_read_status();
        story.toggle_read_status();
        story.toggle_read_status();
        const displayed = rebuild();
        notify('unread');
        notify('read');
        accept(requests.at(-1));
        const lookups = pending_lookups(requests);
        assert.ok(lookups.every(req => req.data.story_hash === summary.story_hash));
        const request_count = requests.length;
        if (newer === 'local') {
            displayed.toggle_read_status();
            displayed.toggle_read_status();
        } else if (newer) {
            notify('unread');
            notify(newer);
            assert.equal(requests.length, request_count);
        }
        settle_lookups(lookups, req => {
            if (snapshot === 'error') network_error(req);
            else if (snapshot === 'abort') abort(req);
            else req.success(snapshot === null ? null : { story_hash: summary.story_hash, read_status: snapshot });
        });
        if (newer === 'read' || newer === 'unread') {
            assert.equal(requests.length, request_count + lookups.length);
            assert.equal(displayed.get('read_status'), 0);
            answer_lookups(requests, summary.story_hash, expected);
        }
        assert.equal(displayed.get('read_status'), expected);
        assert.equal(dashboard.at(0).get('read_status'), expected);
        assert.equal(summary.read_status, expected);
        assert.equal(feed.get('nt'), 2 - expected);
        if (newer === 'local') {
            reject(requests.at(-1));
            assert.equal(displayed.get('read_status'), 1);
        } else {
            assert.equal(assets.pending_unread_requests[summary.story_hash], undefined);
        }
    });
}

for (const [outcome, confirmations, settle, final_status] of [
    ['retry succeeds after an old read echo', ['read'], accept, 0],
    ['unread is rejected after an old read echo', ['read'], reject, 1],
    ['unread is confirmed before rejection', ['read', 'unread'], reject, 0],
    ['an earlier unread echo conflicts with a verified rejection', ['read', 'unread'], reject, 1],
    ['a newer server read arrives before unread succeeds', ['unread', 'read'], accept, 1],
    ['a newer server unread arrives before unread succeeds', ['unread', 'read', 'unread'], accept, 0],
    ['a newer server read arrives before an aborted retry', ['unread', 'read'], abort, 1],
    ['a newer server read arrives before terminal lost auth', ['unread', 'read'], lost_authentication, 1],
    ['read is confirmed again before rejection', ['unread', 'read'], reject, 1],
    ['read is confirmed before an abort', ['read'], abort, 1],
    ['read is confirmed before authentication is lost', ['read'], lost_authentication, 1],
]) {
    test(outcome + ' while the story is rebuilt', () => {
        const { assets, stories, dashboard, reader, summary, requests, rebuild, notify, feed } = briefing_reader();
        const story = stories.at(0);
        const hash = summary.story_hash;
        assets.get_feed = id => id === story.get('story_feed_id') ? feed : undefined;
        reader.realtime_new_story_list = () => ({ key: 'feed:1', feed_ids: { 1: true }, unread_only: true });
        reader.keep_realtime_new_story_places = reader.show_realtime_new_stories_pill = () => {};

        story.set('read_status', 0);
        story.toggle_read_status();
        assert.equal(feed.get('nt'), 0);
        reader.realtime_new_stories = {
            key: 'feed:1', buffered: { [hash]: { read_status: 0 } }, overflow: {}, read_elsewhere: {},
        };
        story.toggle_read_status();
        const unread = requests.at(-1);
        const displayed = rebuild();
        let message;
        displayed.on('change:read_status', (model, status, options) => { message = options.message; });
        confirmations.forEach(notify);
        assert.equal(displayed.get('read_status'), 0);
        assert.equal(summary.read_status, 0);
        assert.equal(dashboard.at(0).get('read_status'), 0);
        assert.ok(reader.realtime_new_stories.buffered[hash]);
        assert.equal(feed.get('nt'), 1);

        const attempts = requests.length;
        network_error(unread);
        assert.equal(requests.length, attempts + 1);
        settle(requests.at(-1));
        const last_request = requests.at(-1);
        if (last_request.url === '/reader/story_read_status') {
            answer_lookups(requests, hash, final_status);
        }
        assert.equal(rebuild().get('read_status'), final_status);
        assert.equal(dashboard.at(0).get('read_status'), final_status);
        assert.equal(Boolean(reader.realtime_new_stories.buffered[hash]), !final_status);
        assert.equal(feed.get('nt'), 1 - final_status);
        assert.equal(message, final_status && settle === reject ? 'Too old' : undefined);
    });
}

for (const rebuild_before_rejection of [false, true]) {
    test('rejecting a dashboard story restores its message and count with the main reader ' +
        (rebuild_before_rejection ? 'rebuilt' : 'empty'), () => {
        const { assets, dashboard, feed, requests, stories, rebuild } = briefing_reader();
        const story = dashboard.at(0);
        assets.get_feed = id => id === story.get('story_feed_id') ? feed : undefined;
        stories.reset([]);
        let error;
        story.on('change:read_status', (model, status, options) => {
            if (options.error_marking_unread) error = options.message;
        });
        story.toggle_read_status();
        assert.equal(feed.get('nt'), 2);
        assert.equal(requests[0].data.story_hash, story.get('story_hash'));
        if (rebuild_before_rejection) rebuild();
        reject(requests[0]);
        assert.equal(story.get('read_status'), 1);
        assert.equal(feed.get('nt'), 1);
        assert.equal(error, 'Too old');
    });
}

test('a second local toggle updates the dashboard and buffered story before their socket echo', () => {
    const { stories, reader, dashboard, summary } = briefing_reader();
    const hash = summary.story_hash;
    reader.realtime_new_story_list = () => ({ unread_only: false });
    reader.show_realtime_new_stories_pill = () => {};
    const buffered = { read_status: 1 };
    reader.realtime_new_stories = { buffered: { [hash]: buffered }, overflow: {} };
    for (const status of [0, 1]) {
        stories.at(0).toggle_read_status();
        assert.equal(dashboard.at(0).get('read_status'), status);
        assert.equal(buffered.read_status, status);
        assert.equal(summary.read_status, status);
    }
});

for (const [outcome, first_attempt, second_attempt, final_status] of [
    ['a successful retry', network_error, request => request.success({ code: 1 }), 0],
    ['a failed retry', network_error, network_error, 1],
    ['an aborted retry', network_error, request => request.error({ status: 0 }, 'abort', 'abort'), 0],
    ['a second lost authentication response', lost_authentication, lost_authentication, 0],
]) {
    test(`the pending unread survives the first attempt and is retired after ${outcome}`, () => {
        const { assets, stories, summary, requests } = briefing_reader();
        const hash = summary.story_hash;
        stories.at(0).toggle_read_status();
        const token = assets.pending_unread_requests[hash];
        assert.ok(token);
        first_attempt(requests[0]);
        assert.equal(requests.length, 2);
        assert.equal(assets.pending_unread_requests[hash], token);
        second_attempt(requests[1]);
        assert.equal(assets.pending_unread_requests[hash], undefined);
        assert.equal(stories.at(0).get('read_status'), final_status);
    });
}
