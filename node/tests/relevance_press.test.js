const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// relevance_press.test.js: the rules run with gettext's English, as the page runs them with the language's.
globalThis.gettext = text => text;
globalThis.ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
globalThis.interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

const rules = require('../../media/js/newsblur/common/relevance_press.js');

// relevance_press.test.js: NEWSBLUR.Globals as templates/base.html writes them for each plan.
const FREE = { is_premium: false, is_archive: false, is_pro: false };
const PREMIUM = { is_premium: true, is_archive: false, is_pro: false };
const ARCHIVE = { is_premium: true, is_archive: true, is_pro: false };
const PRO = { is_premium: true, is_archive: true, is_pro: true };
// relevance_press.test.js: NEWSBLUR.reader as reader.js leaves it with a list open (active_feed and its flags).
const reader = (active_feed, flags) => ({ active_feed, flags: flags || {} });

test('only Premium Archive and up get the arrows, and only on the reader\'s own lists of a person\'s sites', () => {
    const own_lists = [reader(627), reader('627'), reader('river:'), reader('river:infrequent'), reader('river:City Hall'),
        reader('river:Harbor Dispatch', { river_view: true })];
    for (const globals of [FREE, PREMIUM, undefined]) {
        for (const list of own_lists) assert.equal(rules.list_gets_arrows(globals, list), false);
        assert.equal(rules.row_gets_arrows(globals, reader(627), {}, '627:a1b2c3'), false);
    }
    for (const globals of [ARCHIVE, PRO]) {
        for (const list of own_lists) assert.equal(rules.list_gets_arrows(globals, list), true, list.active_feed);
    }

    // Lists whose stories carry no relevance_vote (apps/reader/views.py serves them from elsewhere).
    const other_lists = [
        reader('starred', { starred_view: true }), reader('saved:Recipes', { starred_view: true }), reader('read'),
        reader('river:global', { social_view: true }), reader('river:blurblogs', { social_view: true }),
        reader('social:19:maya', { social_view: true }), reader('trending:well_read', { trending_view: true }),
        reader('river:daily-briefing', { briefing_view: true }), reader('archive', { archive_view: true }),
        reader('add-site', { add_site_view: true }), reader(310, { showing_feed_in_tryfeed_view: true }),
        reader(627, { search: 'harbor' }), reader('river:', { searching: true, search: 'ferry' }), reader(null),
    ];
    for (const list of other_lists) assert.equal(rules.list_gets_arrows(PRO, list), false, String(list.active_feed));

    // Rows drawn outside the open list: the dashboard's rivers and the stories of a cluster inside the open story.
    assert.equal(rules.row_gets_arrows(ARCHIVE, reader(627), {}, '627:a1b2c3'), true);
    assert.equal(rules.row_gets_arrows(ARCHIVE, reader(627), { on_dashboard: {}, override_layout: 'split' }, '627:a1b2c3'), false);
    assert.equal(rules.row_gets_arrows(ARCHIVE, reader(627), { is_cluster_detail: true, override_layout: 'split' }, '627:a1b2c3'), false);
    assert.equal(rules.row_gets_arrows(ARCHIVE, reader(627), {}, undefined), false);
});

test('each arrow says what pressing it does now, and on a team site that the press is the team\'s', () => {
    const said = (current, on_team) => plain(rules.buttons(current, on_team).map(button =>
        [button.kind, button.pressed, button.label, button.title, button.key, button.subtitle]));

    assert.deepEqual(said(0, false), [
        ['more', false, 'More like this', 'More like this', ']', null],
        ['less', false, 'Less like this', 'Less like this', '[', null],
    ]);
    assert.deepEqual(said(1, false), [
        ['more', true, 'Clear More like this', 'More like this', ']', 'Chosen. Choose it again to clear'],
        ['less', false, 'Less like this', 'Less like this', '[', null],
    ]);
    assert.deepEqual(said(-1, true), [
        ['more', false, 'More like this for the team', 'More like this for the team', ']', null],
        ['less', true, 'Clear Less like this for the team', 'Less like this for the team', '[', 'Chosen. Choose it again to clear'],
    ]);
});

test('the toast says what a press did, how many stories it moved when the server says, and offers to edit training on a story training hides', () => {
    const press = (before, after) => ({ story_hash: '627:a1b2c3', before, after });
    const toast = (before, after, answer, hidden) => {
        const shown = rules.saved_toast(press(before, after), answer || { code: 1 }, hidden);
        return [shown.text, shown.training && shown.training.text, shown.action, shown.seconds];
    };

    assert.deepEqual(toast(0, 1), ["Got it. We'll show more like this.", null, 'undo', 8]);
    assert.deepEqual(toast(1, -1), ["Got it. We'll show less like this.", null, 'undo', 8]);
    assert.deepEqual(toast(-1, 0), ['Cleared Less like this.', null, 'undo', 8]);

    // A later part of the server answers with the stories a press moved; the pressed story itself is never one of
    // them.
    const moved = list => ({ code: 1, moved: list.map((story_hash, rank) => ({ story_hash, tier: 1, rank })) });
    assert.equal(toast(0, 1, moved(['627:d4e5f6']))[0], 'Got it. 1 similar story moved up.');
    assert.equal(toast(0, 1, moved(['627:d4e5f6', '627:a1b2c3', '109:778899']))[0], 'Got it. 2 similar stories moved up.');
    assert.equal(toast(0, -1, moved(['627:d4e5f6', '109:778899', '109:aabbcc']))[0], 'Got it. 3 similar stories moved down.');
    assert.equal(toast(1, 0, moved(['627:d4e5f6']))[0], 'Cleared. 1 story went back to its group.');

    // More on a story the reader's training hides says so, with a way to the trainer; Less there has nothing to rescue.
    assert.deepEqual(toast(0, 1, null, true).slice(0, 2), ["Got it. We'll show more like this.", 'Your training hides stories like this.']);
    assert.equal(toast(0, -1, null, true)[1], null);

    const undone = rules.saved_toast(Object.assign(press(1, 0), { undo: true }), { code: 1 }, true);
    assert.deepEqual([undone.text, undone.training, undone.action], ['Undone.', null, null]);
});

test('a refused press says the server\'s own reason, and one with no answer offers Retry', () => {
    // apps/relevance/views.py FAILURE_MESSAGES: every reason a press can be refused for.
    const refusals = {
        not_allowed: 'More like this and Less like this come with Premium Archive.',
        invalid: "That story or choice wasn't understood.",
        not_readable: "That story isn't on a site you read.",
        not_found: 'That story is no longer available.',
        invalid_scope: "Choose your own presses or your team's.",
        no_team: "You aren't on a team.",
    };
    for (const [reason, message] of Object.entries(refusals)) {
        const shown = rules.failed_toast({ code: -1, reason, message });
        assert.deepEqual([shown.kind, shown.text, shown.action], ['failed', message, null], reason);
    }
    for (const response of [null, undefined, { code: -1 }]) {
        const shown = rules.failed_toast(response);
        assert.deepEqual([shown.text, shown.action, shown.action_title], ["Couldn't save. Try again.", 'retry', 'Retry']);
    }
});

test('a press in relevance order names the list\'s snapshot and the reader\'s story, and its Undo says it is one whatever moved, the pressed story never among them', () => {
    const answer = { code: 1, moved: [
        { story_hash: '627:d4e5f6', tier: 1, rank: 1 },
        { story_hash: '109:778899', tier: 0, rank: 3 },
        { story_hash: '627:a1b2c3', tier: 2, rank: 0 },
        { story_hash: '285:000111', tier: 1, rank: 2 },
    ] };
    assert.deepEqual(plain(rules.moved_entries(answer, '627:a1b2c3').map(entry => entry.story_hash)), ['627:d4e5f6', '109:778899', '285:000111']);

    // apps/relevance/views.py save_feedback: snapshot and after_story_hash, from a list open in relevance order.
    const press = { story_hash: '627:a1b2c3', before: -1, after: 1, snapshot: 'b6339ee6eb', after_story_hash: '109:778899' };
    assert.deepEqual(plain(rules.press_request(press)),
        { story_hash: '627:a1b2c3', value: 1, snapshot: 'b6339ee6eb', after_story_hash: '109:778899' });
    // Undo sends the value the story had before, the stories the press moved and the snapshot, for the server to put
    // back what it moved in that list.
    const request = rules.press_request(rules.undo_press(press, answer));
    assert.deepEqual([request.story_hash, request.value, request.snapshot], ['627:a1b2c3', -1, 'b6339ee6eb']);
    assert.deepEqual(JSON.parse(request.undo_moved).map(entry => entry.story_hash), ['627:d4e5f6', '109:778899', '285:000111']);
    // In relevance order an Undo says it is one when nothing moved too; anywhere else it is a plain press of the
    // earlier value.
    assert.equal(rules.press_request(rules.undo_press(press, { code: 1, moved: [] })).undo_moved, '[]');
    assert.deepEqual(plain(rules.press_request(rules.undo_press({ story_hash: '627:a1b2c3', before: 0, after: 1 }, { code: 1 }))),
        { story_hash: '627:a1b2c3', value: 0 });
});

// relevance_press.test.js: maya's reader with her own site Originally Reported (627) open, on the reader's own
// models/stories.js, common/assetmodel.js and reader/reader.js, as node/tests/team_realtime.test.js loads them, with a
// dashboard river holding its own copy of one story. Every request waits in requests until a test answers it, and
// request groups are made the way assetmodel.js makes them ($.manageAjax.create), so a test sees which group a
// request went to. The toast's drawing is left out: what it says is the reader's relevance_toast.
function own_site_reader(globals, stories, dashboard_stories) {
    const NEWSBLUR = {
        Models: {}, Collections: {}, Views: {}, app: {},
        Globals: Object.assign({ is_authenticated: true, user_id: 23 }, globals),
        Preferences: { read_story_delay: -1, default_read_filter: 'all', default_order: 'newest', view_settings: {} },
        log() {}, reader: { flags: { river_view: false, social_view: false }, active_feed: 627 },
        utils: { compute_story_score: () => 0 },
    };
    const requests = [];
    const groups = {};
    const created = [];
    const group = name => ({ add: request => requests.push(Object.assign(request, { group: name })) });
    const jquery = {
        extend: Object.assign, isFunction: fn => typeof fn === 'function', toJSON: JSON.stringify,
        manageAjax: { create: (name, options) => { created.push([name, plain(options)]); return group(name); } },
    };
    const context = vm.createContext({
        NEWSBLUR, clearTimeout() {}, setTimeout() {}, gettext, ngettext, interpolate,
        $: jquery, jQuery: jquery, window: { addEventListener() {} },
    });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/underscore.string.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/classifier_filter_utils.js', 'newsblur/common/relevance_press.js',
        'newsblur/models/stories.js', 'newsblur/common/assetmodel.js', 'newsblur/reader/reader.js']) {
        vm.runInContext(read('media/js/' + source), context);
    }
    NEWSBLUR.Collections.Comments = context.Backbone.Collection;
    for (const name of ['queue', 'queue_clear', 'rapid']) groups[name] = group(name);
    const assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories: new NEWSBLUR.Collections.Stories(stories), queued_read_stories: {}, pending_unread_requests: {},
        get_feed: () => undefined, get_friend_feeds: () => [], ajax: groups, team_sites: {},
    });
    NEWSBLUR.assets = assets;
    const dashboard = new NEWSBLUR.Collections.Stories(dashboard_stories || []);
    // relevance_press.test.js: a dashboard side (views/dashboard_rivers_view.js) lists its rivers' stories and takes
    // read state as reader.js apply_story_read_status gives it.
    NEWSBLUR.app.dashboard_rivers = { left: { story_lists: () => [dashboard], set_story_read_status() {} } };
    const reader = Object.assign(Object.create(NEWSBLUR.Reader.prototype), NEWSBLUR.reader, { model: assets });
    reader.draw_relevance_toast = () => {};
    reader.hide_relevance_toast = () => { reader.relevance_toast = null; };
    NEWSBLUR.reader = reader;
    return {
        assets, reader, dashboard, requests, created,
        story: story_hash => assets.stories.get_by_story_hash(story_hash),
        presses: () => requests.filter(request => request.url == '/relevance/feedback'),
        unanswered: () => requests.filter(request => !request.answered),
        answer(request, body) { request.answered = true; request.success(body); },
        fail(request) { request.answered = true; request.error({ status: 500 }, 'error', 'Internal Server Error'); },
        toast: () => reader.relevance_toast && reader.relevance_toast.toast,
    };
}

const thrift_store = { id: 'thrift', story_hash: '627:a1b2c3', story_feed_id: 627, story_timestamp: '1796000000', read_status: 0 };
const ferry = { id: 'ferry', story_hash: '627:d4e5f6', story_feed_id: 627, story_timestamp: '1795990000', read_status: 0 };

test('one press switches to the other choice and a press of the current one clears it, each one request on the presses\' own queue, and the story is never selected or read', () => {
    const page = own_site_reader(ARCHIVE, [{ ...thrift_store }, { ...ferry }]);
    const story = page.story('627:a1b2c3');
    const changes = [];
    story.on('change', model => changes.push(Object.keys(model.changedAttributes()).join()));

    assert.equal(page.reader.press_relevance('627:a1b2c3', 1), true);
    assert.equal(story.get('relevance_vote'), 1);
    page.answer(page.presses()[0], { code: 1, story_hash: '627:a1b2c3', value: 1, scope: 'personal' });
    assert.equal(page.toast().text, "Got it. We'll show more like this.");

    page.reader.press_relevance('627:a1b2c3', -1);
    assert.equal(story.get('relevance_vote'), -1);
    page.answer(page.presses()[1], { code: 1, value: -1 });
    page.reader.press_relevance('627:a1b2c3', -1);
    assert.equal(story.get('relevance_vote'), 0);
    page.answer(page.presses()[2], { code: 1, value: 0 });
    assert.equal(page.toast().text, 'Cleared Less like this.');

    assert.deepEqual(page.presses().map(request => [request.group, request.data.story_hash, request.data.value]),
        [['relevance', '627:a1b2c3', 1], ['relevance', '627:a1b2c3', -1], ['relevance', '627:a1b2c3', 0]]);
    assert.deepEqual(page.created, [['relevance', { queue: true }]]);
    assert.equal(page.requests.length, 3);
    assert.deepEqual(changes, ['relevance_vote', 'relevance_vote', 'relevance_vote']);
    assert.deepEqual([story.get('read_status'), story.get('selected'), page.story('627:d4e5f6').get('relevance_vote')], [0, undefined, undefined]);
});

test('a refused or failed press puts the story back exactly as it was and says why, and Retry sends it again', () => {
    const page = own_site_reader(PRO, [{ ...thrift_store, relevance_vote: -1 }]);
    const story = page.story('627:a1b2c3');

    page.reader.press_relevance('627:a1b2c3', 1);
    assert.equal(story.get('relevance_vote'), 1);
    page.answer(page.presses()[0], { code: -1, reason: 'not_readable', message: "That story isn't on a site you read." });
    assert.equal(story.get('relevance_vote'), -1);
    assert.deepEqual([page.toast().text, page.toast().action], ["That story isn't on a site you read.", null]);

    page.reader.press_relevance('627:a1b2c3', -1);
    assert.equal(story.get('relevance_vote'), 0);
    page.fail(page.presses()[1]);
    assert.equal(story.get('relevance_vote'), -1);
    assert.deepEqual([page.toast().text, page.toast().action], ["Couldn't save. Try again.", 'retry']);
    page.reader.retry_relevance_press();
    assert.deepEqual([story.get('relevance_vote'), page.presses()[2].data.value], [0, 0]);

    // A press made again before the last one is answered decides, whatever becomes of the one before.
    page.reader.press_relevance('627:a1b2c3', 1);
    page.fail(page.presses()[2]);
    assert.equal(story.get('relevance_vote'), 1);
    page.answer(page.presses()[3], { code: 1, value: 1 });
    assert.equal(story.get('relevance_vote'), 1);
});

test('a press in date order sends the story and its value only, shows on the open list and a dashboard river alike, and Undo sends the earlier value back', () => {
    const page = own_site_reader(ARCHIVE, [{ ...thrift_store }, { ...ferry, relevance_tier: 0 }],
        [{ ...thrift_store }, { ...ferry, relevance_tier: 0 }]);
    const copies = story_hash => [page.story(story_hash), page.dashboard.get_by_story_hash(story_hash)];

    page.reader.press_relevance('627:a1b2c3', 1);
    assert.deepEqual(plain(page.presses()[0].data), { story_hash: '627:a1b2c3', value: 1 });
    assert.deepEqual(copies('627:a1b2c3').map(story => story.get('relevance_vote')), [1, 1]);
    page.answer(page.presses()[0], { code: 1, value: 1 });
    assert.equal(page.toast().text, "Got it. We'll show more like this.");

    page.reader.undo_relevance_press();
    const undo = page.presses()[1];
    assert.deepEqual([undo.group, plain(undo.data)], ['relevance', { story_hash: '627:a1b2c3', value: 0 }]);
    assert.deepEqual(copies('627:a1b2c3').map(story => story.get('relevance_vote')), [0, 0]);
    page.answer(undo, { code: 1, value: 0 });
    assert.deepEqual([page.toast().text, page.toast().action], ['Undone.', null]);
    assert.deepEqual(copies('627:d4e5f6').map(story => story.get('relevance_tier')), [0, 0]);
});

test('two presses on a story that both fail leave every copy as the server last confirmed it, and an answer to an earlier press never overwrites a later one\'s', () => {
    const page = own_site_reader(ARCHIVE, [{ ...thrift_store }], [{ ...thrift_store }]);
    const shown = () => [page.story('627:a1b2c3').get('relevance_vote'), page.dashboard.get_by_story_hash('627:a1b2c3').get('relevance_vote')];

    // More, then Less before More is answered, and both fail: unpressed, as the server has it.
    page.reader.press_relevance('627:a1b2c3', 1);
    page.reader.press_relevance('627:a1b2c3', -1);
    page.fail(page.presses()[0]);
    assert.deepEqual(shown(), [-1, -1]);
    page.fail(page.presses()[1]);
    assert.deepEqual([shown(), page.toast().action], [[0, 0], 'retry']);

    // More saved, then Less fails: More.
    page.reader.press_relevance('627:a1b2c3', 1);
    page.reader.press_relevance('627:a1b2c3', -1);
    page.answer(page.presses()[2], { code: 1, value: 1 });
    page.fail(page.presses()[3]);
    assert.deepEqual(shown(), [1, 1]);

    // Less, More, then a clear. More is answered before the Less made ahead of it, whose answer then comes late, and
    // the clear fails: the server last confirmed More, and the story comes back to it.
    page.reader.press_relevance('627:a1b2c3', -1);
    page.reader.press_relevance('627:a1b2c3', 1);
    page.reader.press_relevance('627:a1b2c3', 1);
    assert.deepEqual(page.presses().slice(4).map(request => request.data.value), [-1, 1, 0]);
    page.answer(page.presses()[5], { code: 1, value: 1 });
    page.answer(page.presses()[4], { code: 1, value: -1 });
    assert.deepEqual(shown(), [0, 0]);
    page.fail(page.presses()[6]);
    assert.deepEqual(shown(), [1, 1]);

    // Undo straight after a saved press sends the value before it.
    page.reader.press_relevance('627:a1b2c3', -1);
    page.answer(page.presses()[7], { code: 1, value: -1 });
    page.reader.undo_relevance_press();
    assert.deepEqual([page.presses()[8].data.value, shown()], [1, [1, 1]]);
    assert.deepEqual(Object.keys(page.reader.relevance_press_store().entries), ['personal:627:a1b2c3']);
    page.answer(page.presses()[8], { code: 1, value: 1 });
    assert.deepEqual(Object.keys(page.reader.relevance_press_store().entries), []);
});

test('a press heard live is read from its message, whose story hash holds a colon and whose username may, and the chosen arrow on a team story names who chose it', () => {
    // apps/relevance/moves.py VOTE_MESSAGE: relevance:vote:<story hash>:<value>:<user id>:<username>.
    assert.deepEqual(plain(rules.vote_message('relevance:vote:991007301:514d85:1:917302:rosa')),
        { story_hash: '991007301:514d85', value: 1, user_id: 917302, username: 'rosa' });
    assert.deepEqual(plain(rules.vote_message('relevance:vote:109:e51613:-1:24:dev:on')),
        { story_hash: '109:e51613', value: -1, user_id: 24, username: 'dev:on' });
    assert.equal(rules.vote_message('relevance:vote:109:e51613:0:24:devon').value, 0);
    for (const other of ['relevance:ranked:b6339ee6eb', 'relevance:vote:109:e51613:2:24:devon', 'relevance:vote:109:e51613:1:devon',
        'story:read:109:e51613', null]) {
        assert.equal(rules.vote_message(other), null, String(other));
    }

    // apps/relevance/feedback.py attach_relevance_votes: relevance_voted_by on a team story, the viewer's own included.
    const said = (current, voted_by, on_team) => plain(rules.buttons(current, on_team, voted_by, 'maya').map(button =>
        [button.kind, button.tip, button.subtitle]));
    assert.deepEqual(said(1, 'devon', true), [
        ['more', 'devon said More like this for the team. Choose it again to clear.', 'devon chose it for the team. Choose it again to clear'],
        ['less', 'Less like this for the team', null],
    ]);
    assert.deepEqual(said(-1, 'maya', true)[1],
        ['less', 'You said Less like this for the team. Choose it again to clear.', 'You chose it for the team. Choose it again to clear']);
    // A person's own site names no one.
    assert.deepEqual(said(1, 'devon', false)[0], ['more', 'Clear More like this', 'Chosen. Choose it again to clear']);
});

test('a teammate\'s press heard live shows on every loaded copy with their name and a clear takes the name away, this person\'s own press still waiting is let go, and a press made here is theirs at once', () => {
    const page = own_site_reader({ ...ARCHIVE, username: 'maya' }, [{ ...thrift_store }, { ...ferry }], [{ ...thrift_store }]);
    // relevance_press.test.js: Originally Reported (627) is a team site here; maya is user 23.
    page.assets.team_sites = { 627: { read_mode: 'shared' } };
    const copies = () => [page.story('627:a1b2c3'), page.dashboard.get_by_story_hash('627:a1b2c3')].map(story =>
        [story.get('relevance_vote'), story.get('relevance_voted_by')]);

    page.reader.handle_realtime_update('maya', 'relevance:vote:627:a1b2c3:1:24:devon');
    assert.deepEqual(copies(), [[1, 'devon'], [1, 'devon']]);
    // The list doesn't move, and nothing is sent.
    assert.equal(page.requests.length, 0);
    page.reader.handle_realtime_update('maya', 'relevance:vote:627:a1b2c3:0:24:devon');
    assert.deepEqual(copies(), [[0, null], [0, null]]);

    // Switching a teammate's press makes it this person's at once; a failed switch gives the teammate's back.
    page.reader.handle_realtime_update('maya', 'relevance:vote:627:a1b2c3:1:24:devon');
    page.reader.press_relevance('627:a1b2c3', -1);
    assert.deepEqual(copies(), [[-1, 'maya'], [-1, 'maya']]);
    // This person's own presses, heard while one still waits here, are let go: here an earlier More of theirs.
    page.reader.handle_realtime_update('maya', 'relevance:vote:627:a1b2c3:1:23:maya');
    assert.deepEqual(copies(), [[-1, 'maya'], [-1, 'maya']]);
    page.fail(page.presses()[0]);
    assert.deepEqual(copies(), [[1, 'devon'], [1, 'devon']]);
    // Once nothing waits, this person's press from another tab shows as theirs.
    page.reader.handle_realtime_update('maya', 'relevance:vote:627:a1b2c3:-1:23:maya');
    assert.deepEqual(copies(), [[-1, 'maya'], [-1, 'maya']]);

    // A teammate's press heard while one of this person's waits: every copy goes on showing hers until it is answered.
    // Saved, it is hers with her as its presser on every copy, the dashboard's drawn again while it waited too, and
    // the open story's More says she chose it.
    page.reader.active_story = page.story('627:a1b2c3');
    const open_more = () => rules.buttons(page.reader.active_story.get('relevance_vote'), true,
        page.reader.active_story.get('relevance_voted_by'), 'maya')[0].tip;
    page.reader.press_relevance('627:a1b2c3', 1);
    page.reader.handle_realtime_update('maya', 'relevance:vote:627:a1b2c3:-1:24:devon');
    assert.deepEqual(copies(), [[1, 'maya'], [1, 'maya']]);
    page.dashboard.reset([{ ...thrift_store, relevance_vote: -1, relevance_voted_by: 'devon' }]);
    page.answer(page.presses()[1], { code: 1, value: 1 });
    assert.deepEqual([copies(), open_more()], [[[1, 'maya'], [1, 'maya']], 'You said More like this for the team. Choose it again to clear.']);
    // Failed, every copy goes back to the teammate's press, the one the server holds, with their name.
    page.reader.press_relevance('627:a1b2c3', -1);
    page.reader.handle_realtime_update('maya', 'relevance:vote:627:a1b2c3:1:24:devon');
    assert.deepEqual(copies(), [[-1, 'maya'], [-1, 'maya']]);
    page.fail(page.presses()[2]);
    assert.deepEqual([copies(), open_more()], [[[1, 'devon'], [1, 'devon']], 'devon said More like this for the team. Choose it again to clear.']);
});

test('a press on a site the team keeps in a personal folder is the team\'s, kept in the team\'s profile and naming who made it, and a feed list without team_site_modes keeps it the person\'s own', () => {
    // apps/reader/views.py _team_folder_keys: Originally Reported (627) sits only in Schools, a personal team folder,
    // so it is in team_site_modes and not in team_sites, which says what is read with the team.
    const keys = { team_folders: { 'Harbor Dispatch': { id: 1, root: true, path: ['Harbor Dispatch'] } }, team_sites: {} };
    const pressed = page => [page.story('627:a1b2c3').get('relevance_voted_by'),
        Object.keys(page.reader.relevance_press_store().entries)];

    const page = own_site_reader({ ...ARCHIVE, username: 'maya' }, [{ ...thrift_store }]);
    page.assets.set_team_folders({ ...keys, team_site_modes: { 627: 'personal' } });
    page.reader.handle_realtime_update('maya', 'relevance:vote:627:a1b2c3:1:24:devon');
    assert.equal(page.story('627:a1b2c3').get('relevance_voted_by'), 'devon');
    page.reader.press_relevance('627:a1b2c3', -1);
    assert.deepEqual(pressed(page), ['maya', ['team:627:a1b2c3']]);

    const before = own_site_reader({ ...ARCHIVE, username: 'maya' }, [{ ...thrift_store }]);
    before.assets.set_team_folders(keys);
    before.reader.handle_realtime_update('maya', 'relevance:vote:627:a1b2c3:1:24:devon');
    before.reader.press_relevance('627:a1b2c3', -1);
    assert.deepEqual(pressed(before), [undefined, ['personal:627:a1b2c3']]);
});

test('an account without the plan presses nothing, even with a story whose answer once carried a press, and sends nothing', () => {
    for (const globals of [FREE, PREMIUM]) {
        const page = own_site_reader(globals, [{ ...thrift_store, relevance_vote: 1 }]);
        assert.equal(page.reader.press_relevance('627:a1b2c3', 1), false);
        assert.equal(page.reader.press_relevance('627:a1b2c3', -1), false);
        assert.deepEqual([page.requests.length, page.created.length, page.story('627:a1b2c3').get('relevance_vote')], [0, 0, 1]);
        assert.equal(page.reader.relevance_toast, undefined);
    }
});

// relevance_press.test.js: a story row (views/story_title_view.js) on the underscore the reader ships, without a page.
// Each element is a plain object that knows whether it sits inside the row's arrows (.NB-relevance-vote). A mouseup
// the page hears is played by mouseup(); one let go outside the window is never played. The row's selection is what
// select_story sets on the story.
function story_row() {
    const document = { mouseup: [] };
    const element = (inside_arrows) => ({ inside_arrows });
    const jquery = target => {
        if (target === document) return { one: (type, handler) => document[type].push(handler) };
        if (target && typeof target == 'object' && 'inside_arrows' in target) return { closest: selector => ({ length: selector == '.NB-relevance-vote' && target.inside_arrows ? 1 : 0 }) };
        return { length: 0 };
    };
    const context = {
        NEWSBLUR: { Views: {}, reader: { active_feed: 627 }, hotkeys: {}, assets: { view_setting: () => 'split' } },
        Backbone: { View: { extend: methods => methods } },
        $: jquery, document, console: { log() {} }, gettext, ngettext, interpolate,
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    context._.defer = fn => fn();
    vm.runInNewContext(read('media/js/newsblur/views/story_title_view.js'), context);
    const selected = [];
    const row = Object.assign(Object.create(context.NEWSBLUR.Views.StoryTitleView), {
        options: {},
        model: { get: () => false, set: (name, value) => selected.push([name, value]) },
        opens_mobile_story_page: () => false,
    });
    const event = (target, which) => ({ target, which: which || 1, preventDefault() {}, stopPropagation() {} });
    return {
        row, selected,
        arrow: element(true), title: element(false),
        // relevance_press.test.js: a mousedown is heard by every handler of the elements it is inside, the arrows'
        // first, as jQuery's delegated events run from the innermost match out.
        mousedown(target) {
            if (target.inside_arrows) row.hold_relevance_press(event(target));
            row.start_row_press(event(target));
        },
        mouseup() { document.mouseup.splice(0).forEach(handler => handler()); },
        click(target) { row.select_story(event(target)); },
    };
}

test('a press that began on an arrow selects nothing, and one let go outside the window never holds back the row\'s next click', () => {
    const page = story_row();

    // A press on an arrow let go over the rest of the row is no click on the row. Its mouseup lets the hold go only
    // after the click (story_title_view.js defers it), so it is played after the click here.
    page.mousedown(page.arrow);
    page.click(page.title);
    assert.deepEqual(page.selected, []);
    page.mouseup();
    page.mousedown(page.title);
    page.click(page.title);
    assert.deepEqual(page.selected, [['selected', true]]);

    // A press on an arrow let go outside the window: the page never hears its mouseup. The next plain click on the
    // row selects the story.
    page.mousedown(page.arrow);
    page.mousedown(page.title);
    page.click(page.title);
    assert.deepEqual(page.selected, [['selected', true], ['selected', true]]);
});
