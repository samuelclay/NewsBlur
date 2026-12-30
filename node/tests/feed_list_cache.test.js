const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const cache = require('../../media/js/newsblur/common/feed_list_cache.js');

function response(overrides) {
    return Object.assign({
        user_id: 7,
        folders: [1, { Tech: [2, 3] }],
        feeds: [
            { id: 1, feed_title: 'One', active: true, ps: 0, nt: 4, ng: 0, updated: '1 minute ago' },
            { id: 2, feed_title: 'Two', active: true, ps: 1, nt: 0, ng: 2, updated: '2 hours ago' },
            { id: 3, feed_title: 'Three', active: false, ps: 0, nt: 0, ng: 0 }
        ],
        social_feeds: [{ id: 'social:9', feed_title: 'Friend', username: 'friend', ps: 0, nt: 1, ng: 0 }],
        starred_counts: [{ tag: 'later', count: 2 }],
        share_ext_token: 'secret',
        social_services: { twitter: { twitter_uid: '1' } },
        user_profile: { secret_token: 'secret' },
        playback_state: { position: 12 }
    }, overrides);
}

test('the stored feed list leaves out secrets, the account and Listen state', function () {
    const stored = cache.storable(response());
    ['share_ext_token', 'social_services', 'user_profile', 'playback_state'].forEach(function (key) {
        assert.equal(key in stored, false, key);
    });
    assert.equal(stored.feeds.length, 3);
    assert.deepEqual(stored.folders, [1, { Tech: [2, 3] }]);
});

function chooser_reader(cached) {
    const NEWSBLUR = {
        Globals: { is_authenticated: true, is_premium: true, max_feed_limit: 1024 },
        Models: {}, Collections: {}, Views: {}, Modal: function () {},
        ReaderLanguage: { should_show_dialog: () => false },
        SignupIntent: { handle_load: () => false }
    };
    const jquery = () => ({ addClass() { return this; }, removeClass() { return this; }, val() {} });
    jquery.getQueryString = () => null;
    const context = vm.createContext({
        NEWSBLUR, window: { addEventListener() {} }, jQuery: jquery, $: jquery, gettext: text => text
    });
    for (const file of ['vendor/underscore-1.4.3.js', 'vendor/backbone-1.0.0.js',
        'newsblur/models/feeds.js', 'newsblur/common/assetmodel.js', 'newsblur/reader/reader.js',
        'newsblur/reader/reader_feedchooser.js', 'newsblur/views/feed_badge_view.js']) {
        vm.runInContext(fs.readFileSync(path.join(__dirname, '../../media/js', file), 'utf8'), context);
    }
    const feeds = new NEWSBLUR.Collections.Feeds(cached.feeds);
    const requests = [];
    NEWSBLUR.assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        feeds, folders: cached.folders, flags: { has_chosen_feeds: feeds.has_chosen_feeds() },
        preference: key => key === 'has_setup_feeds',
        make_request: (url, data) => requests.push(data)
    });
    NEWSBLUR.reader = Object.assign(Object.create(NEWSBLUR.Reader.prototype), { flags: {}, model: NEWSBLUR.assets });
    const chooser = Object.assign(Object.create(NEWSBLUR.ReaderFeedchooser.prototype), {
        model: NEWSBLUR.assets, feed_count: feeds.length
    });
    return { reader: NEWSBLUR.reader, chooser, feeds, requests, FeedBadge: NEWSBLUR.Views.FeedBadge };
}

test('opening Statistics before Add keeps the feed address already on the badge', () => {
    const { reader, feeds, FeedBadge } = chooser_reader(response());
    const address = 'https://example.org/feed.xml';
    const badge = Object.create(FeedBadge.prototype);
    badge.model = feeds.get(1).set({ temp: true, feed_address: address });
    reader.model.classifiers = {};
    reader.model.make_request = (url, params, done) => done({ id: 1, feed_address: '', classifiers: {} });
    reader.open_feed_statistics_modal = () => {};
    let added;
    reader.open_add_feed_modal = options => { added = options.url; };
    badge.open_stats();
    badge.add_feed();
    assert.equal(added, address);
});

test('loading a cached list with no active sites after renewal never saves a feed selection', () => {
    const cached = response();
    cached.feeds.forEach(feed => { feed.active = false; });
    const { reader, requests } = chooser_reader(cached);
    reader.open_dialog_after_feeds_loaded();
    assert.deepEqual(requests, []);
});

test('only saving a chooser with every site deselected requests mute all', () => {
    const { chooser, feeds, requests } = chooser_reader(response());
    feeds.each(feed => feed.highlight_in_folder('Tech', feed.id === 1, feed.id !== 1));
    chooser.save();
    assert.deepEqual(Array.from(requests[0].approved_feeds), [1]);
    assert.ok(!requests[0].mute_all);

    feeds.get(1).highlight_in_folder('Tech', false, true);
    chooser.save();
    assert.equal(requests[1].mute_all, true);
});

test('replacing the feeds while the chooser is open does not turn lost selections into mute all', () => {
    const { chooser, feeds, requests } = chooser_reader(response());
    feeds.get(1).highlight_in_folder('Tech', true, false);
    feeds.reset(response().feeds);
    chooser.save();
    assert.ok(!requests.some(data => data.mute_all));
});

test('lists that differ only in counts, timestamps or saved tags draw the same', function () {
    const fresher = response({
        feeds: response().feeds.map(function (feed) {
            return Object.assign({}, feed, { nt: feed.nt + 5, updated: 'just now' });
        }).reverse(),
        starred_counts: [{ tag: 'later', count: 9 }]
    });
    assert.equal(cache.structure_signature(fresher), cache.structure_signature(response()));
});

test('a renamed feed, a new folder or a feed in exception redraws the list', function () {
    const base = cache.structure_signature(response());
    const renamed = response({
        feeds: response().feeds.map(function (feed) {
            return feed.id === 2 ? Object.assign({}, feed, { feed_title: 'Two, renamed' }) : feed;
        })
    });
    const refoldered = response({ folders: [1, { Tech: [2] }, { News: [3] }] });
    const broken = response({
        feeds: response().feeds.map(function (feed) {
            return feed.id === 1 ? Object.assign({}, feed, { has_exception: true, exception_type: 'feed' }) : feed;
        })
    });
    [renamed, refoldered, broken].forEach(function (data) {
        assert.notEqual(cache.structure_signature(data), base);
    });
});

test('merging the server list keeps the counts on screen', function () {
    const merged = cache.without_counts(response().feeds);
    merged.forEach(function (feed) {
        assert.equal('ps' in feed || 'nt' in feed || 'ng' in feed, false);
    });
    assert.equal(merged[1].feed_title, 'Two');
});

test('the counts on screen are written back into the stored list', function () {
    const patched = cache.with_counts(response(), { 2: { ps: 0, nt: 7, ng: 1 }, 'social:9': { ps: 0, nt: 0, ng: 0 } });
    assert.deepEqual([patched.feeds[1].ps, patched.feeds[1].nt, patched.feeds[1].ng], [0, 7, 1]);
    assert.equal(patched.feeds[0].nt, 4);
    assert.equal(patched.social_feeds[0].nt, 0);
    assert.equal(response().feeds[1].nt, 0, 'the original response is untouched');
});

test('each user has a key of their own', function () {
    assert.notEqual(cache.cache_key(7), cache.cache_key(8));
    assert.equal(cache.cache_key(7).indexOf(cache.KEY_PREFIX), 0);
});

// feed_list_cache.test.js: write reads window.localStorage, so each test lends it one.
function with_storage(store, run) {
    const had_window = typeof global.window !== 'undefined';
    const previous = had_window ? global.window : undefined;
    global.window = { localStorage: store };
    try {
        run();
    } finally {
        if (had_window) global.window = previous;
        else delete global.window;
    }
}

test('a kept list says so, and one too big for storage is dropped and says so', function () {
    const items = {};
    const roomy = {
        setItem: function (key, value) { items[key] = value; },
        removeItem: function (key) { delete items[key]; }
    };
    with_storage(roomy, function () {
        assert.equal(cache.write(7, response()), true);
        assert.ok(items[cache.cache_key(7)]);
    });

    const full = {
        setItem: function () { throw new Error('QuotaExceededError'); },
        removeItem: function (key) { delete items[key]; }
    };
    with_storage(full, function () {
        assert.equal(cache.write(7, response()), false);
        assert.equal(items[cache.cache_key(7)], undefined, 'the stale list is removed');
    });
});
