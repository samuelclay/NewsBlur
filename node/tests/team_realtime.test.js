const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');

// team_realtime.test.js: models/stories.js's story list on the underscore the reader ships, with Backbone's extend
// handing back the methods it is given.
function story_list(open_feed_id) {
    const backbone = { extend: methods => methods };
    const feeds = {};
    const context = {
        clearTimeout,
        Backbone: { Model: backbone, Collection: backbone },
        NEWSBLUR: {
            Models: {},
            Collections: {},
            Globals: { user_id: 23 },
            // team_realtime.test.js: stories.js asks the reader which of its views show a story before a read changes
            // it (reader.js story_read_contexts), and these lists are its only view.
            reader: { active_feed: open_feed_id, story_read_contexts: () => ({}) },
            assets: {
                get_feed: feed_id => feeds[feed_id],
                get_friend_feeds: () => [],
                preference: () => 0,
                mark_story_hash_as_read: story => story.set('read_status', 1),
            },
        },
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_read_status.js'), context);
    vm.runInNewContext(read('media/js/newsblur/models/stories.js'), context);
    const stories = Object.create(context.NEWSBLUR.Collections.Stories);
    const by_hash = {};
    stories.get_by_story_hash = story_hash => by_hash[story_hash];
    return {
        stories,
        feed(feed_id, counts) {
            const attributes = Object.assign({ id: feed_id }, counts);
            feeds[feed_id] = {
                get: name => attributes[name],
                set: (name, value) => { attributes[name] = value; },
                is_feed: () => true,
                is_social: () => false,
            };
            return attributes;
        },
        story(story_hash, feed_id, score, read_status, team_reads) {
            const attributes = { story_hash, story_feed_id: feed_id, read_status, team_reads };
            by_hash[story_hash] = {
                get: name => attributes[name],
                set: (name, value) => { attributes[name] = value; },
                score: () => score,
                // team_realtime.test.js: the site whose count a read changes (stories.js story_read_counts).
                feed: () => feeds[feed_id],
            };
            return attributes;
        },
    };
}

test('a story a teammate reads lowers the count of the site that is open, once, by its score', () => {
    const { stories, feed, story } = story_list(7);
    const harbor = feed(7, { ps: 2, nt: 3, ng: 1 });
    const dredging = story('7:a1', 7, 0, 0);
    const ferry = story('7:b2', 7, 1, 0);

    stories.mark_read_pubsub('7:a1');
    stories.mark_read_pubsub('7:b2');
    assert.deepEqual([dredging.read_status, ferry.read_status], [1, 1]);
    assert.deepEqual([harbor.ps, harbor.nt, harbor.ng], [1, 2, 1]);

    // reader.js: the same read heard twice, or a story this client read itself before the server said so.
    stories.mark_read_pubsub('7:a1');
    assert.deepEqual([harbor.ps, harbor.nt, harbor.ng], [1, 2, 1]);
});

test('a story a teammate marks unread raises the count of the site that is open, once, and one already unread here not at all', () => {
    const { stories, feed, story } = story_list(7);
    const harbor = feed(7, { ps: 0, nt: 3, ng: 0 });
    const dredging = story('7:a1', 7, 0, 1);
    story('7:b2', 7, 0, 0);

    stories.mark_unread_pubsub('7:a1');
    assert.equal(dredging.read_status, 0);
    assert.equal(harbor.nt, 4);

    // stories.js mark_unread: a story this client marked unread itself was counted when it did, and the server's
    // story:unread for it comes after.
    stories.mark_unread_pubsub('7:a1');
    stories.mark_unread_pubsub('7:b2');
    assert.equal(harbor.nt, 4);
});

test('a team story the viewer reads lists them among its readers at once, and a story of no team stays without readers', () => {
    const { stories, feed, story } = story_list(7);
    feed(7, { ps: 0, nt: 3, ng: 0 });
    const team_story = story('7:a1', 7, 0, 0, [[24, 1000]]);
    const own_story = story('7:b2', 7, 0, 0, undefined);

    stories.mark_read(stories.get_by_story_hash('7:a1'), { skip_delay: true });
    assert.deepEqual(team_story.team_reads.map(read => read[0]), [24, 23]);
    // apps/team/reads.py keeps each teammate's first read, so reading it again adds nobody.
    stories.mark_read(stories.get_by_story_hash('7:a1'), { skip_delay: true });
    assert.deepEqual(team_story.team_reads.map(read => read[0]), [24, 23]);

    stories.mark_read(stories.get_by_story_hash('7:b2'), { skip_delay: true });
    assert.equal(own_story.team_reads, undefined);
});

// team_realtime.test.js: devon's reader with Harbor (site 7), a team site, open by itself, on the reader's own
// models/stories.js, common/assetmodel.js and reader/reader.js, as node/tests/briefing_story_read_status.test.js loads
// them. Each request waits in requests until a test answers it, and the page's clock moves only when a test moves it.
function team_site_reader(stories) {
    const clock = { now: Date.UTC(2026, 10, 29, 18, 0, 0) };
    class PageDate extends Date {
        constructor(...args) { if (args.length) { super(...args); } else { super(clock.now); } }
        static now() { return clock.now; }
    }
    const NEWSBLUR = {
        Models: {}, Collections: {}, Views: {}, app: {},
        Globals: { is_authenticated: true, user_id: 24 },
        Preferences: { read_story_delay: -1, default_read_filter: 'all', default_order: 'newest', view_settings: {} },
        log() {}, reader: { flags: { river_view: false, social_view: false }, active_feed: 7 },
        utils: { compute_story_score: () => 0 },
    };
    const jquery = { extend: Object.assign, isFunction: fn => typeof fn === 'function', toJSON: JSON.stringify };
    const context = vm.createContext({
        NEWSBLUR, Date: PageDate, clearTimeout() {}, setTimeout() {}, gettext: text => text,
        $: jquery, jQuery: jquery, window: { addEventListener() {} },
    });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/underscore.string.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/classifier_filter_utils.js', 'newsblur/common/team_read_status.js',
        'newsblur/models/stories.js', 'newsblur/common/assetmodel.js', 'newsblur/reader/reader.js']) {
        vm.runInContext(read('media/js/' + source), context);
    }
    NEWSBLUR.Collections.Comments = context.Backbone.Collection;
    const requests = [];
    const queue = { add: request => requests.push(request) };
    const harbor = new context.Backbone.Model({ id: 7, nt: 3, ps: 0, ng: 0, num_subscribers: 5 });
    harbor.force_update_counts = () => {};
    const assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories: new NEWSBLUR.Collections.Stories(stories), queued_read_stories: {}, pending_unread_requests: {},
        briefing_data: null, get_feed: id => (id == 7 ? harbor : undefined), get_friend_feeds: () => [],
        ajax: { queue, queue_clear: queue, rapid: queue },
        team_folders: [{ id: 1, path: ['Harbor Dispatch'], team_id: 1, role: 'manager' }],
        team_sites: { 7: 'shared' },
    });
    NEWSBLUR.assets = assets;
    const reader = Object.assign(Object.create(NEWSBLUR.Reader.prototype), NEWSBLUR.reader, { model: assets });
    NEWSBLUR.reader = reader;
    const story = assets.stories.at(0);
    return {
        assets, reader, story, harbor, clock, requests,
        heard: message => reader.handle_realtime_update('maya', message),
        to: url => requests.filter(request => request.url == url && !request.answered),
        answer(request, body) { request.answered = true; request.success(body); },
    };
}

const fair = { id: 'fair', story_hash: '7:a1', story_feed_id: 7, story_timestamp: '1796000000' };

test('a teammate\'s read of a story this client is marking unread waits for that unread, which then shows what the server has', () => {
    const page = team_site_reader([{ ...fair, read_status: 0, team_reads: [[26, 1795990000]] }]);
    const { assets, story, harbor } = page;

    // apps/reader/views.py mark_story_hashes_as_read: the article's Mark read marks it for the team, and devon is
    // among its readers at once.
    story.toggle_read_status();
    assert.equal(story.get('read_status'), 1);
    assert.deepEqual(story.get('team_reads').map(read => read[0]), [26, 24]);
    assert.equal(harbor.get('nt'), 2);

    story.toggle_read_status();
    assert.equal(story.get('read_status'), 0);
    assert.equal(harbor.get('nt'), 3);
    const unread = page.to('/reader/mark_story_hash_as_unread')[0];
    const shown = [];
    story.on('change:read_status', (model, read_status) => shown.push(read_status));
    harbor.on('change:nt', (model, count) => shown.push('nt ' + count));

    // apps/team/accounts.py announce_readers: who read it says nothing of its read state, and leaves the unread alone.
    page.heard('team:read:26:1796000100:7:a1');
    page.heard('team:unread:26:1796000100:7:a1');
    assert.equal(story.get('read_status'), 0);
    assert.equal(assets.pending_unread_requests['7:a1'].confirmed_read, null);

    // jordan reads it on the team site while devon's unread is on its way: the story stays unread and so does its count.
    page.heard('story:read:7:a1');
    page.heard('feed:7');
    assert.deepEqual(shown, []);

    // devon's unread is in. Which came last is the server's to say, where the team reads the story.
    page.answer(unread, { code: 1 });
    const [lookup] = page.to('/reader/story_read_status');
    assert.equal(lookup.data.story_hash, '7:a1');
    page.answer(lookup, { story_hash: '7:a1', read_status: 1 });
    assert.equal(story.get('read_status'), 1);
    assert.equal(harbor.get('nt'), 2);
    assert.equal(assets.pending_unread_requests['7:a1'], undefined);
});

for (const [when, seconds] of [['a moment after', 1], ['long after, its first try having failed,', 12]]) {
    test('a teammate\'s mark of the whole site heard ' + when + ' this client marked one of its stories unread leaves it to that unread', () => {
        const page = team_site_reader([{ ...fair, read_status: 1 }]);
        const { assets, story, clock } = page;

        story.toggle_read_status();
        const first_try = page.to('/reader/mark_story_hash_as_unread')[0];
        clock.now += seconds * 1000;
        if (seconds > 10) {
            first_try.answered = true;
            first_try.error({ status: 503 }, 'error', 'Service Unavailable');
        }
        const unread = page.to('/reader/mark_story_hash_as_unread')[0];

        // apps/team/reads.py: maya marks Harbor read, and devon's list asks what is unread there now.
        page.heard('feed:7');
        page.answer(page.to('/reader/unread_story_hashes')[0], { unread_feed_story_hashes: { 7: [] } });
        assert.equal(story.get('read_status'), 0);
        assert.equal(assets.pending_unread_requests['7:a1'].confirmed_read, 1);

        // Whether devon's unread or maya's mark came last is the server's to say.
        page.answer(unread, { code: 1 });
        const [lookup] = page.to('/reader/story_read_status');
        const server = seconds > 10 ? 0 : 1;
        page.answer(lookup, { story_hash: '7:a1', read_status: server });
        assert.equal(story.get('read_status'), server);
        assert.equal(assets.pending_unread_requests['7:a1'], undefined);
    });
}

test('a teammate\'s read heard as it happens names them once on each loaded copy of the story, and nothing else changes', () => {
    const page = team_site_reader([
        { ...fair, read_status: 0, team_reads: [[26, 1795990000]] },
        { id: 'tide', story_hash: '7:b2', story_feed_id: 7, story_timestamp: '1796000050', read_status: 0, team_reads: [] },
        { id: 'own', story_hash: '7:c3', story_feed_id: 7, story_timestamp: '1796000060', read_status: 0 },
    ]);
    const [first, second, own] = page.assets.stories.models;
    const redrawn = [];
    page.assets.stories.on('change:team_reads', story => redrawn.push(story.get('story_hash')));
    const readers = story => (story.get('team_reads') || []).map(read => read[0]);
    // apps/team/reads.py reader_message: one message per site, after story:read and before feed:.
    page.heard('team:read:27:1796000300:7:a1,7:b2,7:zz');
    assert.deepEqual([readers(first), readers(second)], [[26, 27], [27]]);
    assert.deepEqual(JSON.parse(JSON.stringify(second.get('team_reads'))), [[27, 1796000300]]);
    // A story that isn't a team story here, or isn't loaded, is left as it is.
    assert.equal(own.get('team_reads'), undefined);
    assert.deepEqual(redrawn, ['7:a1', '7:b2']);

    // The same reader heard again, and devon's own read heard back after it listed him at once, list nobody twice.
    page.heard('team:read:27:1796000400:7:a1');
    second.toggle_read_status();
    assert.deepEqual(readers(second), [27, 24]);
    page.heard('team:read:24:1796000500:7:b2');
    assert.deepEqual(readers(second), [27, 24]);
    // A story marked unread keeps who read it, and neither message changes a story's read state.
    page.heard('team:unread:27:1796000600:7:a1');
    assert.deepEqual(readers(first), [26, 27]);
    assert.deepEqual([first.get('read_status'), second.get('read_status')], [0, 1]);
    assert.deepEqual(redrawn, ['7:a1', '7:b2', '7:b2']);
});
