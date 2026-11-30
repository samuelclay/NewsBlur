const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// relevance_learned.test.js: the rules run with gettext's English, as the page runs them with the language's.
globalThis.gettext = text => text;
globalThis.ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
globalThis.interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

const rules = require('../../media/js/newsblur/common/relevance_learned.js');

// relevance_learned.test.js: NEWSBLUR.Globals as templates/base.html writes them for each plan.
const FREE = { is_premium: false, is_archive: false, is_pro: false };
const PREMIUM = { is_premium: true, is_archive: false, is_pro: false };
const ARCHIVE = { is_premium: true, is_archive: true, is_pro: false };
const PRO = { is_premium: true, is_archive: true, is_pro: true };

const MAYA = 23;
const DEVON = 24;
const PRIYA = 25;
const NOW = Date.parse('2026-11-30T18:00:00Z');
const hours_ago = hours => new Date(NOW - hours * 3600 * 1000).toISOString();

// relevance_learned.test.js: GET /relevance/history as apps/relevance/feedback.py press_history answers, newest first.
function press(story_hash, value, user_id, username, hours) {
    return {
        story_hash, story_feed_id: parseInt(story_hash, 10), story_title: 'Story ' + story_hash,
        story_permalink: 'https://example.com/' + story_hash, story_author: '', story_date: hours_ago(hours + 1),
        value, user_id, username, date: hours_ago(hours),
    };
}

// relevance_learned.test.js: GET /relevance/contributions as apps/relevance/contributions.py contribution_list answers.
function contribution(story_hash, kind, seconds, hours, excluded) {
    return {
        story_hash, story_feed_id: parseInt(story_hash, 10), story_title: 'Story ' + story_hash,
        story_permalink: 'https://example.com/' + story_hash, story_date: hours_ago(hours + 1), kind,
        seconds: seconds === undefined ? null : seconds, date: hours_ago(hours), excluded: !!excluded,
    };
}

test('the dialog opens on the tab and profile asked for, and on the team\'s only for someone on a team', () => {
    assert.deepEqual(plain(rules.opening({}, true)), { tab: 'votes', scope: 'personal' });
    assert.deepEqual(plain(rules.opening({ tab: 'taught', scope: 'team' }, true)), { tab: 'taught', scope: 'team' });
    // A deep link to the team's profile from someone on no team, and to a tab this part doesn't draw.
    assert.deepEqual(plain(rules.opening({ tab: 'taught', scope: 'team' }, false)), { tab: 'taught', scope: 'personal' });
    assert.deepEqual(plain(rules.opening({ tab: 'interests', scope: 'everyone' }, true)), { tab: 'votes', scope: 'personal' });
    assert.deepEqual(plain(rules.tabs().map(tab => tab.name)), ['votes', 'taught']);
});

test('a list pages as the server pages: the next page goes after the last without repeating a row, ends with no cursor, and keeps the team\'s total from the first page', () => {
    let list = rules.page_started(rules.new_list(), false);
    assert.deepEqual(plain(rules.page_params(list, 'team', false)), { scope: 'team' });
    list = rules.page_loaded(list, 'contributions', {
        code: 1, scope: 'team', next_cursor: 'c1', team_total: 412, feeds: { 109: { id: 109, feed_title: 'BBC News' } },
        contributions: [contribution('109:aaa111', 'read', 95, 2), contribution('109:bbb222', 'save', null, 3)],
    });
    assert.deepEqual([list.rows.length, list.has_more, list.loaded, list.team_total], [2, true, true, 412]);

    list = rules.page_started(list, true);
    assert.deepEqual(plain(rules.page_params(list, 'team', true)), { scope: 'team', cursor: 'c1' });
    // apps/relevance/contributions.py: later pages leave the total out; a row the person sees twice is listed once.
    list = rules.page_loaded(list, 'contributions', {
        code: 1, scope: 'team', next_cursor: null, feeds: { 41: { id: 41, feed_title: 'ZDNET' } },
        contributions: [contribution('109:bbb222', 'save', null, 3), contribution('41:ccc333', 'open', 6, 30)],
    });
    assert.deepEqual(plain(list.rows.map(row => row.key)), ['109:aaa111:read', '109:bbb222:save', '41:ccc333:open']);
    assert.deepEqual([list.has_more, list.cursor, list.team_total, Object.keys(list.feeds).sort()], [false, null, 412, ['109', '41']]);
    assert.deepEqual(plain(rules.page_params(list, 'team', true)), { scope: 'team' });

    // The first page asked again replaces the list.
    list = rules.page_loaded(rules.page_started(list, false), 'history', { code: 1, presses: [press('627:ddd444', 1, MAYA, 'maya', 1)], next_cursor: null, feeds: {} });
    assert.deepEqual(plain(list.rows.map(row => [row.key, row.value, row.last_value])), [['627:ddd444', 1, 1]]);
});

test('an expired cursor starts the list again from the newest and says so, a refusal says the server\'s message for its reason, and no answer offers Try again', () => {
    const loaded = rules.page_loaded(rules.page_started(rules.new_list(), false), 'history',
        { code: 1, presses: [press('627:ddd444', 1, MAYA, 'maya', 1)], next_cursor: 'c1', feeds: {} });
    const expired = rules.page_failed(rules.page_started(loaded, true),
        { code: -1, reason: 'cursor_expired', message: 'This list has changed. Open it again to see the latest.' });
    assert.deepEqual([expired.rows.length, expired.cursor, expired.reload, expired.restarted, expired.error], [0, null, true, true, null]);
    // The first page asked again keeps the notice; the next page after it lets it go.
    const again = rules.page_loaded(rules.page_started(expired, false), 'history', { code: 1, presses: [], next_cursor: 'c2', feeds: {} });
    assert.deepEqual([again.restarted, again.reload], [true, false]);
    assert.equal(rules.page_loaded(rules.page_started(again, true), 'history', { code: 1, presses: [], next_cursor: null }).restarted, false);

    // apps/relevance/views.py: the reasons a list of presses or contributions is refused for.
    const refusals = {
        not_allowed: 'Relevance comes with Premium Archive.',
        invalid_scope: "Choose what you taught yourself or what you taught your team.",
        no_team: "You aren't on a team.",
    };
    for (const [reason, message] of Object.entries(refusals)) {
        const refused = rules.page_failed(rules.page_started(loaded, true), { code: -1, reason, message });
        assert.deepEqual([refused.error, refused.retry, refused.rows.length, !!refused.reload], [message, false, 1, false], reason);
    }
    const lost = rules.page_failed(rules.page_started(loaded, true), null);
    assert.deepEqual([lost.error, lost.retry, lost.cursor], ["This list didn't load. Check your connection and try again.", true, 'c1']);
});

test('each contribution says what it taught, a story opened or read with how long in native plurals', () => {
    const label = (kind, seconds) => rules.contribution_label({ kind, seconds });
    assert.deepEqual([label('save', null), label('share', null)], ['Saved', 'Shared']);
    assert.deepEqual([label('open', 6), label('open', 1), label('read', 45)],
        ['Opened for 6 seconds', 'Opened for 1 second', 'Read for 45 seconds']);
    // apps/relevance/signals.py keeps seconds up to 1,200; a minute and more says minutes, to the nearest.
    assert.deepEqual([label('read', 60), label('read', 89), label('read', 90), label('read', 1200)],
        ['Read for 1 minute', 'Read for 1 minute', 'Read for 2 minutes', 'Read for 20 minutes']);
    assert.deepEqual([label('read', null), label('open', null)], ['Read', 'Opened']);
});

test('a press on the team\'s profile names who made it, the viewer as you and a teammate whose account is gone without a name', () => {
    assert.equal(rules.who_pressed({ user_id: DEVON, username: 'devon' }, MAYA), 'Pressed by devon');
    assert.equal(rules.who_pressed({ user_id: MAYA, username: 'maya' }, MAYA), 'Pressed by you');
    assert.equal(rules.who_pressed({ user_id: 99, username: null }, MAYA), 'Pressed by a former teammate');
});

test('the team\'s total says how many stories the team taught it, for none, one and many', () => {
    assert.equal(rules.team_total_sentence(0, 'en'), 'Nobody on the team has taught it from reading, saving or sharing yet.');
    assert.equal(rules.team_total_sentence(1, 'en'), 'Learned from 1 story the team read, saved or shared.');
    assert.equal(rules.team_total_sentence(1240, 'en'), 'Learned from 1,240 stories the team read, saved or shared.');
    assert.equal(rules.team_total_sentence(null, 'en'), null);
});

test('What you taught shows only the person\'s own presses, the first three, and how many once the list is whole', () => {
    const team_list = rules.page_loaded(rules.page_started(rules.new_list(), false), 'history', {
        code: 1, next_cursor: null, feeds: {}, presses: [
            press('109:a', 1, DEVON, 'devon', 1), press('109:b', -1, MAYA, 'maya', 2), press('109:c', 1, MAYA, 'maya', 3),
            press('109:d', 1, PRIYA, 'priya', 4), press('109:e', -1, MAYA, 'maya', 5), press('109:f', 1, MAYA, 'maya', 6),
        ],
    });
    const mine = rules.taught_presses(team_list, MAYA, 'team');
    assert.deepEqual(plain(mine.rows.map(row => row.story_hash)), ['109:b', '109:c', '109:e']);
    assert.deepEqual([mine.count, mine.complete, rules.all_presses_link(mine)], [4, true, 'All 4 in More and less']);
    // On the person's own profile every press is theirs.
    assert.equal(rules.taught_presses(team_list, PRIYA, 'personal').count, 6);

    // A press removed in the dialog keeps its place and stops counting.
    team_list.rows[1].value = 0;
    const after = rules.taught_presses(team_list, MAYA, 'team');
    assert.deepEqual([after.rows[0].story_hash, after.count, rules.all_presses_link(after)], ['109:b', 3, null]);
    // While more pages wait, how many is not known.
    const partial = rules.taught_presses(Object.assign({}, team_list, { has_more: true }), MAYA, 'team');
    assert.deepEqual([partial.complete, rules.all_presses_link(partial)], [false, 'See them all in More and less']);
});

test('presses of the last week are grouped apart from earlier ones, and each says when in the reader\'s own time', () => {
    const now = new Date(2026, 10, 30, 15, 0);
    const at = (days, hour, minute) => new Date(2026, 10, 30 - days, hour, minute).toISOString();
    assert.equal(rules.when_label(at(0, 8, 40), now, 'en'), 'Today at 8:40 AM');
    assert.equal(rules.when_label(at(1, 20, 15), now, 'en'), 'Yesterday at 8:15 PM');
    assert.equal(rules.when_label(at(2, 9, 0), now, 'en'), 'November 28');
    assert.equal(rules.when_label(new Date(2025, 11, 30, 9, 0).toISOString(), now, 'en'), 'December 30, 2025');

    const rows = [{ key: 'a', date: at(0, 8, 40) }, { key: 'b', date: at(6, 9, 0) }, { key: 'c', date: at(8, 9, 0) }];
    assert.deepEqual(plain(rules.press_groups(rows, now).map(group => [group.title, group.rows.map(row => row.key)])),
        [['This week', ['a', 'b']], ['Earlier', ['c']]]);
    assert.deepEqual(plain(rules.press_groups(rows.slice(2), now).map(group => group.title)), ['Earlier']);
});

// relevance_learned.test.js: maya's reader, on the reader's own models/stories.js, common/assetmodel.js and
// reader/reader.js as node/tests/relevance_press.test.js loads them, with the learned dialog
// (reader/reader_relevance.js) opened over it. Its drawing and the Saved pill are left out. Every request waits in
// requests until a test answers it. team says whether maya is on Harbor Dispatch, whose sites include BBC News (109);
// her own site Originally Reported (627) is loaded in the open list.
function learned_dialog(globals, options) {
    options = options || {};
    const NEWSBLUR = {
        Models: {}, Collections: {}, Views: {}, app: {},
        Globals: Object.assign({ is_authenticated: true, user_id: MAYA }, globals),
        Preferences: { read_story_delay: -1, default_read_filter: 'all', default_order: 'newest', view_settings: {} },
        log() {}, reader: { flags: { river_view: false, social_view: false }, active_feed: 627 },
        utils: { compute_story_score: () => 0, hide_tip() {} },
        Modal: function () {},
    };
    const requests = [];
    const created = [];
    const group = name => ({ add: request => requests.push(Object.assign(request, { group: name })) });
    const jquery = Object.assign(() => ({ width: () => 1440 }), {
        extend: Object.assign, isFunction: fn => typeof fn === 'function', toJSON: JSON.stringify,
        manageAjax: { create: (name, settings) => { created.push([name, plain(settings)]); return group(name); } },
    });
    const constructed = [];
    const context = vm.createContext({
        NEWSBLUR, clearTimeout() {}, setTimeout() {}, gettext, ngettext, interpolate,
        $: jquery, jQuery: jquery, window: { addEventListener() {} },
    });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/underscore.string.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/classifier_filter_utils.js', 'newsblur/common/team_feed_list.js', 'newsblur/common/relevance_press.js',
        'newsblur/common/relevance_learned.js', 'newsblur/common/settings_dialog.js', 'newsblur/models/stories.js',
        'newsblur/common/assetmodel.js', 'newsblur/reader/reader.js', 'newsblur/reader/reader_relevance.js']) {
        vm.runInContext(read('media/js/' + source), context);
    }
    NEWSBLUR.Collections.Comments = context.Backbone.Collection;
    const groups = {};
    for (const name of ['queue', 'queue_clear', 'rapid']) groups[name] = group(name);
    const team_folders = options.team ? { 'Harbor Dispatch': { root: true, team_id: 1 } } : null;
    const assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories: new NEWSBLUR.Collections.Stories(options.stories || []), queued_read_stories: {}, pending_unread_requests: {},
        get_feed: () => undefined, get_friend_feeds: () => [], ajax: groups,
        team_folders, team_sites: options.team ? { 109: { read_mode: 'shared' } } : {},
    });
    NEWSBLUR.assets = assets;
    NEWSBLUR.app.dashboard_rivers = {};
    const reader = Object.assign(Object.create(NEWSBLUR.Reader.prototype), NEWSBLUR.reader, { model: assets });
    reader.draw_relevance_toast = () => {};
    NEWSBLUR.reader = reader;
    // relevance_learned.test.js: the dialog is made by its own constructor; opening the modal and drawing are left out.
    const Dialog = NEWSBLUR.ReaderRelevance;
    Dialog.prototype.runner = function () { constructed.push(this); };
    const open = dialog_options => {
        if (!reader.open_relevance_modal(dialog_options)) return null;
        const dialog = constructed[constructed.length - 1];
        Object.assign(dialog, { render() {}, set_status() {}, resize_modal() {} });
        dialog.load_tab();
        return dialog;
    };
    return {
        NEWSBLUR, assets, reader, requests, created, open,
        story: story_hash => assets.stories.get_by_story_hash(story_hash),
        sent: url => requests.filter(request => request.url == url),
        answer(request, body) { request.answered = true; request.success(body); },
        fail(request) { request.answered = true; request.error({ status: 500 }, 'error', 'Internal Server Error'); },
    };
}

const thrift_store = { id: 'thrift', story_hash: '627:a1b2c3', story_feed_id: 627, story_timestamp: '1796000000', read_status: 0 };
const ferry_cranes = { id: 'cranes', story_hash: '109:e51613', story_feed_id: 109, story_timestamp: '1796000000', read_status: 0 };

test('switching a press from the list sends one request in the list\'s profile and shows on the loaded story at once, and Undo sends the earlier value back', () => {
    const page = learned_dialog(ARCHIVE, { stories: [{ ...thrift_store, relevance_vote: 1 }] });
    const dialog = page.open({});
    const history = page.sent('/relevance/history');
    assert.deepEqual(plain(history.map(request => [request.group, request.type, request.data])), [['rapid', 'GET', { scope: 'personal' }]]);
    page.answer(history[0], { code: 1, scope: 'personal', next_cursor: null, feeds: { 627: { id: 627, feed_title: 'Originally Reported' } },
        presses: [press('627:a1b2c3', 1, MAYA, 'maya', 2)] });

    dialog.press_from_list('627:a1b2c3', -1);
    const presses = page.sent('/relevance/feedback');
    assert.deepEqual(plain(presses.map(request => [request.group, request.data])),
        [['relevance', { story_hash: '627:a1b2c3', value: -1, scope: 'personal' }]]);
    assert.deepEqual([dialog.press_row('personal', '627:a1b2c3').value, page.story('627:a1b2c3').get('relevance_vote')], [-1, -1]);
    page.answer(presses[0], { code: 1, story_hash: '627:a1b2c3', value: -1, scope: 'personal' });
    const note = dialog.notes['personal:627:a1b2c3'];
    assert.deepEqual([note.text, note.action], ["Got it. We'll show less like this.", 'undo']);

    dialog.note_action('personal:627:a1b2c3');
    assert.deepEqual(plain(page.sent('/relevance/feedback')[1].data), { story_hash: '627:a1b2c3', value: 1, scope: 'personal' });
    assert.deepEqual([dialog.press_row('personal', '627:a1b2c3').value, page.story('627:a1b2c3').get('relevance_vote')], [1, 1]);

    // The chosen one pressed again clears it, and the cleared row stays to be pressed again.
    page.answer(page.sent('/relevance/feedback')[1], { code: 1, value: 1 });
    dialog.press_from_list('627:a1b2c3', 1);
    assert.deepEqual(plain(page.sent('/relevance/feedback')[2].data), { story_hash: '627:a1b2c3', value: 0, scope: 'personal' });
    assert.deepEqual([dialog.press_row('personal', '627:a1b2c3').value, page.story('627:a1b2c3').get('relevance_vote')], [0, 0]);
    assert.deepEqual(page.created, [['relevance', { queue: true }]]);
});

test('a press changed on the team\'s profile shows on a team site\'s loaded story, and one in the person\'s own history of a site now in a team folder doesn\'t', () => {
    const page = learned_dialog(PRO, { team: true, stories: [{ ...ferry_cranes, relevance_vote: 1 }] });
    const dialog = page.open({ scope: 'team' });
    page.answer(page.sent('/relevance/history')[0], { code: 1, scope: 'team', next_cursor: null, feeds: {},
        presses: [press('109:e51613', 1, PRIYA, 'priya', 1)] });
    assert.equal(rules.who_pressed(dialog.press_row('team', '109:e51613'), MAYA), 'Pressed by priya');
    dialog.press_from_list('109:e51613', -1);
    assert.equal(page.story('109:e51613').get('relevance_vote'), -1);

    // apps/relevance/feedback.py record_press: a press maya made on BBC News before it joined a team folder stays in her
    // own history, and changing it there leaves the team's press, the one her reader shows, as it is.
    dialog.switch_scope('personal');
    page.answer(page.sent('/relevance/history')[1], { code: 1, scope: 'personal', next_cursor: null, feeds: {},
        presses: [press('109:e51613', 1, MAYA, 'maya', 40)] });
    dialog.press_from_list('109:e51613', 1);
    assert.deepEqual(plain(page.sent('/relevance/feedback')[1].data), { story_hash: '109:e51613', value: 0, scope: 'personal' });
    assert.deepEqual([dialog.press_row('personal', '109:e51613').value, dialog.press_row('team', '109:e51613').value,
        page.story('109:e51613').get('relevance_vote')], [0, -1, -1]);
});

test('a press made in the dialog and one made on the story\'s row are one story\'s presses: the later decides, and when both fail the story goes back to what the server last confirmed', () => {
    const page = learned_dialog(PRO, { team: true, stories: [{ ...ferry_cranes, relevance_vote: 1 }] });
    const dialog = page.open({ scope: 'team' });
    page.answer(page.sent('/relevance/history')[0], { code: 1, scope: 'team', next_cursor: null, feeds: {},
        presses: [press('109:e51613', 1, PRIYA, 'priya', 1)] });
    const story = () => page.story('109:e51613').get('relevance_vote');

    // The dialog switches priya's More to Less; before it is answered, the ] key presses More on the story's row.
    dialog.press_from_list('109:e51613', -1);
    assert.equal(page.reader.press_relevance('109:e51613', 1), true);
    assert.deepEqual(plain(page.sent('/relevance/feedback').map(request => request.data.value)), [-1, 1]);
    assert.deepEqual(plain(Object.keys(page.reader.relevance_press_store().entries)), ['team:109:e51613']);
    page.fail(page.sent('/relevance/feedback')[0]);
    assert.equal(story(), 1);
    page.fail(page.sent('/relevance/feedback')[1]);
    assert.deepEqual([story(), dialog.press_row('team', '109:e51613').value], [1, 1]);
});

test('a failed press puts the row and the loaded story back and offers Retry, and a refused one says why', () => {
    const page = learned_dialog(ARCHIVE, { stories: [{ ...thrift_store, relevance_vote: -1 }] });
    const dialog = page.open({});
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: null, feeds: {}, presses: [press('627:a1b2c3', -1, MAYA, 'maya', 2)] });
    const row = () => dialog.press_row('personal', '627:a1b2c3');

    dialog.press_from_list('627:a1b2c3', 1);
    page.fail(page.sent('/relevance/feedback')[0]);
    assert.deepEqual([row().value, page.story('627:a1b2c3').get('relevance_vote')], [-1, -1]);
    assert.deepEqual([dialog.notes['personal:627:a1b2c3'].text, dialog.notes['personal:627:a1b2c3'].action], ["Couldn't save. Try again.", 'retry']);
    dialog.note_action('personal:627:a1b2c3');
    assert.deepEqual(plain(page.sent('/relevance/feedback')[1].data), { story_hash: '627:a1b2c3', value: 1, scope: 'personal' });

    // apps/relevance/feedback.py: a story that expired keeps its press to switch or clear, but a cleared one can't be
    // made again.
    page.answer(page.sent('/relevance/feedback')[1], { code: -1, reason: 'not_found', message: 'That story is no longer available.' });
    assert.deepEqual([row().value, page.story('627:a1b2c3').get('relevance_vote')], [-1, -1]);
    assert.deepEqual([dialog.notes['personal:627:a1b2c3'].text, dialog.notes['personal:627:a1b2c3'].action], ['That story is no longer available.', null]);
});

test('Remove and Undo on a contribution send its story, kind and profile, and a failed one puts the row back and says why', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    // What you taught on the team's profile lists only maya's own presses (mine=1).
    assert.deepEqual(plain(page.requests.map(request => [request.url, request.data])),
        [['/relevance/history', { scope: 'team', mine: '1' }], ['/relevance/contributions', { scope: 'team' }]]);
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: null, feeds: {}, presses: [] });
    page.answer(page.sent('/relevance/contributions')[0], { code: 1, scope: 'team', next_cursor: null, feeds: {}, team_total: 412,
        contributions: [contribution('109:e51613', 'read', 180, 1), contribution('41:9f0e1d', 'save', null, 5)] });
    const row = key => dialog.contribution_row('team', key);

    dialog.change_contribution('109:e51613:read', false, 'team');
    assert.equal(row('109:e51613:read').excluded, true);
    const removes = page.sent('/relevance/remove_contribution');
    assert.deepEqual(plain(removes.map(request => [request.group, request.data])),
        [['relevance', { story_hash: '109:e51613', kind: 'read', scope: 'team' }]]);
    page.fail(removes[0]);
    assert.equal(row('109:e51613:read').excluded, false);
    assert.deepEqual([dialog.notes['team:109:e51613:read'].text, dialog.notes['team:109:e51613:read'].action], ["Couldn't save. Try again.", 'retry']);

    dialog.note_action('team:109:e51613:read');
    page.answer(page.sent('/relevance/remove_contribution')[1], { code: 1, story_hash: '109:e51613', kind: 'read', scope: 'team', excluded: true });
    assert.equal(row('109:e51613:read').excluded, true);
    dialog.change_contribution('109:e51613:read', true, 'team');
    assert.deepEqual(plain(page.sent('/relevance/remove_contribution')[2].data), { story_hash: '109:e51613', kind: 'read', scope: 'team', restore: '1' });
    page.answer(page.sent('/relevance/remove_contribution')[2], { code: -1, reason: 'not_found', message: 'That contribution is no longer there.' });
    assert.deepEqual([row('109:e51613:read').excluded, dialog.notes['team:109:e51613:read'].text], [true, 'That contribution is no longer there.']);
    assert.equal(row('41:9f0e1d:save').excluded, false);
});

test('a teammate\'s press switched on the team\'s profile is the person\'s own once saved: it says Pressed by you with the new time and joins Your presses at once, and one that fails stays the teammate\'s', () => {
    const page = learned_dialog(PRO, { team: true, stories: [{ ...ferry_cranes, relevance_vote: 1 }] });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    // apps/relevance/views.py feedback_history: maya's own presses (mine=1), 4 in all, and her contributions.
    page.answer(page.sent('/relevance/history')[0], { code: 1, scope: 'team', next_cursor: 'c1', press_count: 9, own_press_count: 4, feeds: {},
        presses: [press('109:aaa111', -1, MAYA, 'maya', 2), press('109:bbb222', 1, MAYA, 'maya', 3), press('109:ccc333', 1, MAYA, 'maya', 4)] });
    page.answer(page.sent('/relevance/contributions')[0], { code: 1, scope: 'team', next_cursor: null, feeds: {}, team_total: 0, contributions: [] });
    const yours = () => rules.taught_presses(dialog.list(rules.MINE, 'team'), MAYA, 'team');
    assert.deepEqual([plain(yours().rows.map(row => row.story_hash)), yours().count], [['109:aaa111', '109:bbb222', '109:ccc333'], 4]);

    // More and less: priya's More on the ferry cranes story, pressed ten days ago, and devon's Less on another.
    dialog.switch_to_tab('votes');
    page.answer(page.sent('/relevance/history')[1], { code: 1, scope: 'team', next_cursor: null, feeds: {}, presses: [
        press('109:aaa111', -1, MAYA, 'maya', 2), press('109:e51613', 1, PRIYA, 'priya', 240), press('109:fff666', -1, DEVON, 'devon', 260)] });
    const row = story_hash => dialog.press_row('team', story_hash);
    const said = story_hash => [rules.who_pressed(row(story_hash), MAYA), row(story_hash).date, row(story_hash).value];

    dialog.press_from_list('109:e51613', -1);
    assert.deepEqual(said('109:e51613'), ['Pressed by priya', hours_ago(240), -1]);
    page.answer(page.sent('/relevance/feedback')[0], { code: 1, story_hash: '109:e51613', value: -1, scope: 'team' });
    assert.deepEqual([rules.who_pressed(row('109:e51613'), MAYA), row('109:e51613').value], ['Pressed by you', -1]);
    assert.ok(Math.abs(Date.parse(row('109:e51613').date) - Date.now()) < 60 * 1000);
    // It keeps its place among the earlier presses until the dialog is opened again.
    assert.deepEqual(plain(rules.press_groups(dialog.list(rules.HISTORY).rows, new Date(NOW)).map(group => [group.name, group.rows.map(each => each.key)])),
        [['recent', ['109:aaa111']], ['earlier', ['109:e51613', '109:fff666']]]);

    // What you taught has it first under Your presses, as maya's newest, and counts it, with nothing asked again.
    dialog.switch_to_tab('taught');
    assert.deepEqual([plain(yours().rows.map(each => each.story_hash)), yours().count, rules.all_presses_link(yours())],
        [['109:e51613', '109:aaa111', '109:bbb222'], 5, 'All 5 in More and less']);
    assert.equal(page.sent('/relevance/history').length, 2);

    // Undo is a press of priya's value made by maya, so the server keeps it as maya's (apps/relevance/feedback.py
    // record_press), and the row says so.
    dialog.note_action('team:109:e51613');
    assert.deepEqual(plain(page.sent('/relevance/feedback')[1].data), { story_hash: '109:e51613', value: 1, scope: 'team' });
    page.answer(page.sent('/relevance/feedback')[1], { code: 1, story_hash: '109:e51613', value: 1, scope: 'team' });
    assert.deepEqual([rules.who_pressed(row('109:e51613'), MAYA), row('109:e51613').value, yours().count], ['Pressed by you', 1, 5]);

    // A switch that fails leaves devon's press as it was, his, and out of Your presses.
    dialog.switch_to_tab('votes');
    dialog.press_from_list('109:fff666', 1);
    page.fail(page.sent('/relevance/feedback')[2]);
    assert.deepEqual(said('109:fff666'), ['Pressed by devon', hours_ago(260), -1]);
    dialog.switch_to_tab('taught');
    assert.deepEqual([plain(yours().rows.map(each => each.story_hash)), yours().count], [['109:e51613', '109:aaa111', '109:bbb222'], 5]);
});

test('two requests on a row that both fail leave it as the server last confirmed it, for a contribution and for a press', () => {
    const page = learned_dialog(PRO, { team: true, stories: [{ ...ferry_cranes, relevance_vote: 1 }] });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: null, feeds: {}, presses: [press('109:e51613', 1, MAYA, 'maya', 1)] });
    page.answer(page.sent('/relevance/contributions')[0], { code: 1, next_cursor: null, feeds: {}, team_total: 1,
        contributions: [contribution('41:9f0e1d', 'save', null, 5)] });
    const saved = () => dialog.contribution_row('team', '41:9f0e1d:save').excluded;
    const removes = () => page.sent('/relevance/remove_contribution');

    // Remove, then its Undo before the Remove is answered, and both fail: the save still teaches.
    dialog.change_contribution('41:9f0e1d:save', false, 'team');
    dialog.change_contribution('41:9f0e1d:save', true, 'team');
    page.fail(removes()[0]);
    page.fail(removes()[1]);
    assert.deepEqual([saved(), dialog.notes['team:41:9f0e1d:save'].action], [false, 'retry']);
    // A Remove that saves and an Undo that fails leave it removed, as the server has it.
    dialog.change_contribution('41:9f0e1d:save', false, 'team');
    dialog.change_contribution('41:9f0e1d:save', true, 'team');
    page.answer(removes()[2], { code: 1, story_hash: '41:9f0e1d', kind: 'save', scope: 'team', excluded: true });
    assert.equal(saved(), false);
    page.fail(removes()[3]);
    assert.equal(saved(), true);

    // More and less: maya's More switched to Less, then cleared, and both fail: More, in the list and the reader.
    dialog.switch_to_tab('votes');
    page.answer(page.sent('/relevance/history')[1], { code: 1, next_cursor: null, feeds: {}, presses: [press('109:e51613', 1, MAYA, 'maya', 1)] });
    const shown = () => [dialog.press_row('team', '109:e51613').value, page.story('109:e51613').get('relevance_vote')];
    const feedback = () => page.sent('/relevance/feedback');
    dialog.press_from_list('109:e51613', -1);
    dialog.press_from_list('109:e51613', -1);
    assert.deepEqual(plain(feedback().map(request => request.data.value)), [-1, 0]);
    page.fail(feedback()[0]);
    assert.deepEqual(shown(), [0, 0]);
    page.fail(feedback()[1]);
    assert.deepEqual(shown(), [1, 1]);
    // The switch saves and the clear fails: Less, as the server has it.
    dialog.press_from_list('109:e51613', -1);
    dialog.press_from_list('109:e51613', -1);
    page.answer(feedback()[2], { code: 1, value: -1 });
    page.fail(feedback()[3]);
    assert.deepEqual(shown(), [-1, -1]);
});

test('with the server\'s counts, What you taught says the team\'s three totals and follows a removal and its Undo, and counts the person\'s own presses before the list is whole', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    page.answer(page.sent('/relevance/history')[0], { code: 1, scope: 'team', next_cursor: 'c1', press_count: 30, own_press_count: 7, feeds: {},
        presses: [press('109:a', 1, MAYA, 'maya', 1), press('109:b', -1, MAYA, 'maya', 2), press('109:c', 1, MAYA, 'maya', 3)] });
    page.answer(page.sent('/relevance/contributions')[0], { code: 1, scope: 'team', next_cursor: null, feeds: {}, team_total: 412,
        team_totals: { read: 412, saves_and_shares: 38, presses: 21 }, contributions: [contribution('109:e51613', 'read', 180, 1)] });
    const sentence = () => rules.team_sentence(dialog.list(rules.CONTRIBUTIONS, 'team'), 'en');
    const yours = () => rules.taught_presses(dialog.list(rules.MINE, 'team'), MAYA, 'team');
    assert.equal(sentence(), 'Learned from 412 stories the team read, 38 saves and shares, and 21 presses.');
    assert.deepEqual([yours().count, rules.all_presses_link(yours())], [7, 'All 7 in More and less']);

    // apps/relevance/views.py remove_contribution: the totals after the change, for a Remove and for its Undo.
    dialog.change_contribution('109:e51613:read', false, 'team');
    page.answer(page.sent('/relevance/remove_contribution')[0], { code: 1, excluded: true, team_total: 411,
        team_totals: { read: 411, saves_and_shares: 38, presses: 21 } });
    assert.equal(sentence(), 'Learned from 411 stories the team read, 38 saves and shares, and 21 presses.');
    dialog.change_contribution('109:e51613:read', true, 'team');
    page.answer(page.sent('/relevance/remove_contribution')[1], { code: 1, excluded: false, team_total: 412,
        team_totals: { read: 412, saves_and_shares: 38, presses: 21 } });
    assert.equal(sentence(), 'Learned from 412 stories the team read, 38 saves and shares, and 21 presses.');

    // A press removed from Your presses is one press fewer, maya's and the team's, and its Undo one more.
    dialog.remove_press('109:a', false);
    page.answer(page.sent('/relevance/feedback')[0], { code: 1, value: 0 });
    assert.deepEqual([sentence(), yours().count], ['Learned from 412 stories the team read, 38 saves and shares, and 20 presses.', 6]);
    dialog.remove_press('109:a', true);
    page.answer(page.sent('/relevance/feedback')[1], { code: 1, value: 1 });
    assert.deepEqual([sentence(), yours().count], ['Learned from 412 stories the team read, 38 saves and shares, and 21 presses.', 7]);

    assert.equal(rules.team_totals_sentence({ read: 1, saves_and_shares: 1, presses: 1 }, 'en'), 'Learned from 1 story the team read, 1 save or share, and 1 press.');
    assert.equal(rules.team_totals_sentence({ read: 0, saves_and_shares: 0, presses: 0 }, 'en'), 'Nobody on the team has taught it yet.');
});

test('without them, What you taught keeps the one number, takes Your presses from everyone\'s, a switched press first, and tags only a site no longer followed', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    // A server that doesn't know mine=1 answers everyone's presses, with no counts.
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: null, feeds: {},
        presses: [press('109:b', -1, MAYA, 'maya', 2), press('109:a', 1, DEVON, 'devon', 40)] });
    page.answer(page.sent('/relevance/contributions')[0], { code: 1, next_cursor: null, feeds: {}, team_total: 412,
        contributions: [contribution('109:e51613', 'read', 180, 1)] });
    const sentence = () => rules.team_sentence(dialog.list(rules.CONTRIBUTIONS, 'team'), 'en');
    const yours = () => rules.taught_presses(dialog.list(rules.MINE, 'team'), MAYA, 'team');
    assert.equal(sentence(), 'Learned from 412 stories the team read, saved or shared.');
    assert.deepEqual([plain(yours().rows.map(row => row.story_hash)), yours().count, yours().complete], [['109:b'], 1, true]);

    dialog.change_contribution('109:e51613:read', false, 'team');
    page.answer(page.sent('/relevance/remove_contribution')[0], { code: 1, excluded: true });
    assert.equal(sentence(), 'Learned from 412 stories the team read, saved or shared.');

    // devon's press switched in More and less is maya's, first under Your presses.
    dialog.switch_to_tab('votes');
    page.answer(page.sent('/relevance/history')[1], { code: 1, next_cursor: null, feeds: {},
        presses: [press('109:b', -1, MAYA, 'maya', 2), press('109:a', 1, DEVON, 'devon', 40)] });
    dialog.press_from_list('109:a', -1);
    page.answer(page.sent('/relevance/feedback')[0], { code: 1, value: -1 });
    dialog.switch_to_tab('taught');
    assert.deepEqual([plain(yours().rows.map(row => row.story_hash)), yours().count], [['109:a', '109:b'], 2]);

    // story_gone, when a press carries it, tags a story no longer stored on a site still followed.
    const rows = rules.page_loaded(rules.page_started(rules.new_list(), false), 'history', { code: 1, next_cursor: null, feeds: {}, presses: [
        { ...press('109:g', 1, MAYA, 'maya', 1), story_gone: true }, { ...press('109:h', 1, MAYA, 'maya', 2), story_gone: false },
        press('109:i', 1, MAYA, 'maya', 3)] }).rows;
    assert.deepEqual(rows.map(row => [rules.no_longer_in_feeds(row, true), rules.no_longer_in_feeds(row, false)]),
        [[true, true], [false, true], [false, true]]);
});

test('a press whose story is gone is tagged, and Undo of its clear presses it again with the same request; past the hour the server\'s message says why', () => {
    const page = learned_dialog(ARCHIVE);
    const dialog = page.open({});
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: null, feeds: {}, press_count: 1, own_press_count: 1,
        presses: [{ ...press('627:a1b2c3', 1, MAYA, 'maya', 30), story_gone: true }] });
    const row = () => dialog.press_row('personal', '627:a1b2c3');
    const feedback = () => page.sent('/relevance/feedback');
    assert.equal(rules.no_longer_in_feeds(row(), true), true);

    // apps/relevance/feedback.py: a clear keeps what the press held for an hour, and the same press within it is
    // made again from that.
    dialog.press_from_list('627:a1b2c3', 1);
    page.answer(feedback()[0], { code: 1, story_hash: '627:a1b2c3', value: 0, scope: 'personal' });
    assert.equal(dialog.notes['personal:627:a1b2c3'].action, 'undo');
    dialog.note_action('personal:627:a1b2c3');
    assert.deepEqual(plain(feedback()[1].data), { story_hash: '627:a1b2c3', value: 1, scope: 'personal' });
    page.answer(feedback()[1], { code: 1, story_hash: '627:a1b2c3', value: 1, scope: 'personal' });
    assert.equal(row().value, 1);

    // Past the hour the server can't make it again: the row stays cleared and says why, with no Retry.
    dialog.press_from_list('627:a1b2c3', 1);
    page.answer(feedback()[2], { code: 1, story_hash: '627:a1b2c3', value: 0, scope: 'personal' });
    dialog.note_action('personal:627:a1b2c3');
    page.answer(feedback()[3], { code: -1, reason: 'not_found', message: 'That story is no longer available.' });
    assert.deepEqual([row().value, dialog.notes['personal:627:a1b2c3'].text, dialog.notes['personal:627:a1b2c3'].action],
        [0, 'That story is no longer available.', null]);
});

test('the Team and Yours switch asks the profile chosen, and a page that comes after a switch lands only in its own list', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({});
    assert.equal(dialog.team_name, 'Harbor Dispatch');
    dialog.switch_scope('team');
    const [personal, team] = page.sent('/relevance/history');
    assert.deepEqual(plain([personal.data, team.data]), [{ scope: 'personal' }, { scope: 'team' }]);

    // maya's own page answers while the team's is shown.
    page.answer(personal, { code: 1, next_cursor: null, feeds: {}, presses: [press('627:a1b2c3', 1, MAYA, 'maya', 1)] });
    page.answer(team, { code: 1, next_cursor: null, feeds: {}, presses: [press('109:e51613', -1, DEVON, 'devon', 1)] });
    const shown = () => dialog.list(rules.HISTORY).rows.map(row => row.story_hash);
    assert.deepEqual(plain(shown()), ['109:e51613']);
    dialog.switch_scope('personal');
    assert.deepEqual(plain(shown()), ['627:a1b2c3']);
    assert.equal(page.sent('/relevance/history').length, 2);

    // Someone on no team has no switch, and the team's profile can't be chosen.
    const solo = learned_dialog(PRO).open({ scope: 'team' });
    solo.switch_scope('team');
    assert.deepEqual([solo.team_name, solo.scope], [null, 'personal']);
});

test('Show more asks for the page after the last, and a cursor that expired loads the list again from the newest', () => {
    const page = learned_dialog(ARCHIVE);
    const dialog = page.open({});
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: 'c1', feeds: {},
        presses: [press('627:a1b2c3', 1, MAYA, 'maya', 1)] });
    dialog.load_list(rules.HISTORY, true, 'personal');
    assert.deepEqual(plain(page.sent('/relevance/history')[1].data), { scope: 'personal', cursor: 'c1' });
    page.answer(page.sent('/relevance/history')[1], { code: -1, reason: 'cursor_expired', message: 'This list has changed. Open it again to see the latest.' });
    assert.deepEqual(plain(page.sent('/relevance/history')[2].data), { scope: 'personal' });
    page.answer(page.sent('/relevance/history')[2], { code: 1, next_cursor: null, feeds: {},
        presses: [press('627:fff999', -1, MAYA, 'maya', 0), press('627:a1b2c3', 1, MAYA, 'maya', 1)] });
    const list = dialog.list(rules.HISTORY);
    assert.deepEqual([list.rows.length, list.restarted, list.error], [2, true, null]);
});

test('an account without the plan opens nothing and asks nothing', () => {
    for (const globals of [FREE, PREMIUM]) {
        const page = learned_dialog(globals, { team: true });
        assert.equal(page.open({ tab: 'taught', scope: 'team' }), null);
        assert.deepEqual([page.requests.length, page.created.length, page.NEWSBLUR.relevance_dialog], [0, 0, undefined]);
    }
});
