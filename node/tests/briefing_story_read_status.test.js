const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function briefing_reader() {
    const NEWSBLUR = {
        Models: {}, Collections: {}, Globals: { is_authenticated: true }, Preferences: { read_story_delay: -1 },
        log() {}, reader: { flags: {}, active_feed: 'briefing' }, utils: { compute_story_score: () => 0 },
    };
    const context = vm.createContext({ NEWSBLUR, clearTimeout, gettext: text => text, $: { extend: Object.assign, isFunction: fn => typeof fn === 'function' } });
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
    const queue = { add: request => requests.push(request) };
    NEWSBLUR.assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories, queued_read_stories: {}, pending_unread_requests: {},
        briefing_data: { briefings: [{ summary_story: summary, curated_stories: [curated, other] }] },
        get_feed: () => undefined,
        ajax: { queue, queue_clear: queue },
    });

    function rebuild() {
        const briefing = NEWSBLUR.assets.briefing_data.briefings[0];
        stories.reset([briefing.summary_story, ...briefing.curated_stories], { silent: true });
        return stories.get_by_story_hash(summary.story_hash);
    }
    return { assets: NEWSBLUR.assets, stories, summary, curated, other, requests, rebuild };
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
    const { stories, summary, requests, rebuild } = briefing_reader();
    stories.at(0).toggle_read_status();
    const displayed = rebuild();
    stories.mark_unread_pubsub(summary.story_hash);
    requests[0].success({ code: -1, message: 'Late rejection' });
    assert.equal(displayed.get('read_status'), 0);
    assert.equal(rebuild().get('read_status'), 0);
});

test('a dashboard notification updates its own story and the next briefing even when the reader is empty', () => {
    const { stories, summary, requests, rebuild } = briefing_reader();
    const dashboard = new stories.constructor([summary]);
    stories.at(0).toggle_read_status();
    stories.reset([]);
    stories.mark_unread_pubsub(summary.story_hash);
    dashboard.mark_unread_pubsub(summary.story_hash);
    requests[0].success({ code: -1 });
    assert.equal(dashboard.at(0).get('read_status'), 0);
    assert.equal(rebuild().get('read_status'), 0);
    stories.reset([]);
    stories.mark_read_pubsub(summary.story_hash);
    dashboard.mark_read_pubsub(summary.story_hash);
    assert.equal(dashboard.at(0).get('read_status'), 1);
    assert.equal(rebuild().get('read_status'), 1);
});

test('a superseded request cannot retry over a newer toggle or retire its rollback', () => {
    const { stories, summary, requests, rebuild } = briefing_reader();
    const story = stories.at(0);
    const dashboard = new stories.constructor([summary]);
    story.toggle_read_status();
    stories.mark_unread_pubsub(summary.story_hash);
    story.toggle_read_status();
    story.toggle_read_status();
    dashboard.mark_unread_pubsub(summary.story_hash);
    const request_count = requests.length;
    requests[0].error({ status: 503 }, 'error', 'Service Unavailable');
    assert.equal(requests.length, request_count);
    requests.at(-1).success({ code: -1, message: 'Latest request failed' });
    assert.equal(rebuild().get('read_status'), 1);
});

const network_error = request => request.error({ status: 503 }, 'error', 'Service Unavailable');
const lost_authentication = request => request.success({ authenticated: false });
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
