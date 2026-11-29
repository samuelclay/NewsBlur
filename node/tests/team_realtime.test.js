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
        Backbone: { Model: backbone, Collection: backbone },
        NEWSBLUR: {
            Models: {},
            Collections: {},
            reader: { active_feed: open_feed_id },
            assets: {
                get_feed: feed_id => feeds[feed_id],
                get_friend_feeds: () => [],
            },
        },
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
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
        story(story_hash, feed_id, score, read_status) {
            const attributes = { story_hash, story_feed_id: feed_id, read_status };
            by_hash[story_hash] = {
                get: name => attributes[name],
                set: (name, value) => { attributes[name] = value; },
                score: () => score,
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
