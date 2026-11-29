const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function briefing_reader() {
    const NEWSBLUR = {
        Models: {}, Collections: {}, Globals: { is_authenticated: true }, Preferences: { read_story_delay: -1 },
        reader: { flags: {}, active_feed: 'briefing' }, utils: { compute_story_score: () => 0 },
    };
    const context = vm.createContext({ NEWSBLUR, clearTimeout, gettext: text => text, $: { isFunction: fn => typeof fn === 'function' } });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/backbone-1.0.0.js',
        'newsblur/models/stories.js', 'newsblur/common/assetmodel.js']) {
        vm.runInContext(fs.readFileSync(path.join(__dirname, '../../media/js', source), 'utf8'), context);
    }
    NEWSBLUR.Collections.Comments = context.Backbone.Collection;
    const summary = { id: 'article', story_hash: '1:article', story_feed_id: 1, read_status: 1 };
    const curated = { ...summary };
    const other = { story_hash: '1:other', read_status: 1 };
    const requests = [];
    const stories = new NEWSBLUR.Collections.Stories([summary]);
    NEWSBLUR.assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories, queued_read_stories: {}, pending_unread_requests: {},
        briefing_data: { briefings: [{ summary_story: summary, curated_stories: [curated, other] }] },
        get_feed: () => undefined,
        make_request(url, data, success, error) { requests.push({ url, success, error }); },
    });

    function rebuild() {
        const briefing = NEWSBLUR.assets.briefing_data.briefings[0];
        stories.reset([briefing.summary_story, ...briefing.curated_stories], { silent: true });
        return stories.get_by_story_hash(summary.story_hash);
    }
    return { stories, summary, curated, other, requests, rebuild };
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
    requests[0].error({ message: 'Story is too old to mark unread' });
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
    requests[0].error({ message: 'Superseded by an explicit read' });
    assert.equal(stale_error, undefined);
    assert.equal(summary.read_status, 1);

    // briefing_story_read_status.test.js: reject an older request while a newer unread is still pending.
    displayed.toggle_read_status();
    const older_unread = requests.at(-1);
    displayed.toggle_read_status();
    displayed.toggle_read_status();
    older_unread.error({ message: 'Superseded by another unread' });
    assert.equal(summary.read_status, 0);
    assert.equal(curated.read_status, 0);
    assert.equal(displayed.get('read_status'), 0);
    assert.equal(rebuild().get('read_status'), 0);
    requests.at(-1).error({ message: 'Latest request failed' });
    assert.equal(stories.at(0).get('read_status'), 1);
});
