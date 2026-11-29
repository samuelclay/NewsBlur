const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

test('a manual unread action and its rollback survive rebuilding stories from a briefing', () => {
    const NEWSBLUR = {
        Models: {}, Collections: {}, Globals: { is_authenticated: true },
        reader: { flags: {}, active_feed: 'briefing' }, utils: { compute_story_score: () => 0 },
    };
    const context = vm.createContext({ NEWSBLUR, gettext: text => text, $: { isFunction: fn => typeof fn === 'function' } });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/backbone-1.0.0.js',
        'newsblur/models/stories.js', 'newsblur/common/assetmodel.js']) {
        vm.runInContext(fs.readFileSync(path.join(__dirname, '../../media/js', source), 'utf8'), context);
    }
    NEWSBLUR.Collections.Comments = context.Backbone.Collection;
    const summary = { id: 'article', story_hash: '1:article', story_feed_id: 1, read_status: 1 };
    const curated = { ...summary };
    const other = { story_hash: '1:other', read_status: 1 };
    let reject_request;
    const stories = new NEWSBLUR.Collections.Stories([summary]);
    NEWSBLUR.assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories,
        briefing_data: { briefings: [{ summary_story: summary, curated_stories: [curated, other] }] },
        get_feed: () => undefined,
        make_request(url, data, success, error) { reject_request = error; },
    });

    const story = stories.at(0);
    story.toggle_read_status();
    assert.equal(story.get('read_status'), 0);
    assert.equal(summary.read_status, 0);
    assert.equal(curated.read_status, 0);
    assert.equal(other.read_status, 1);
    reject_request({ message: 'Story is too old to mark unread' });
    assert.equal(story.get('read_status'), 1);
    assert.equal(summary.read_status, 1);
    assert.equal(curated.read_status, 1);
});
