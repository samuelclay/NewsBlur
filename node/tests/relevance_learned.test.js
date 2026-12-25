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

test('the dialog opens on the tab and profile asked for, on Interests when none is named, and on the team\'s only for someone on a team', () => {
    assert.deepEqual(plain(rules.opening({}, true)), { tab: 'interests', scope: 'personal' });
    assert.deepEqual(plain(rules.opening({ tab: 'taught', scope: 'team' }, true)), { tab: 'taught', scope: 'team' });
    // A deep link to the team's profile from someone on no team, and to a tab the dialog doesn't draw.
    assert.deepEqual(plain(rules.opening({ tab: 'taught', scope: 'team' }, false)), { tab: 'taught', scope: 'personal' });
    assert.deepEqual(plain(rules.opening({ tab: 'credits', scope: 'everyone' }, true)), { tab: 'interests', scope: 'personal' });
    // The deep link's relevance_tab=sites (views/feed_list_view.js) opens Sites, and Why's link to the interests
    // (views/relevance_why_popover.js open_interests) the team's Interests.
    assert.deepEqual(plain(rules.opening({ tab: 'sites', scope: 'team' }, true)), { tab: 'sites', scope: 'team' });
    assert.deepEqual(plain(rules.opening({ tab: 'interests', scope: 'team' }, true)), { tab: 'interests', scope: 'team' });
    assert.deepEqual(plain(rules.tabs().map(tab => tab.name)), ['interests', 'votes', 'taught', 'sites']);
});

test('a list pages as the server pages: the next page goes after the last without repeating a row, and ends with no cursor', () => {
    let list = rules.page_started(rules.new_list(), false);
    assert.deepEqual(plain(rules.page_params(list, 'team', false)), { scope: 'team' });
    list = rules.page_loaded(list, 'contributions', {
        code: 1, scope: 'team', next_cursor: 'c1', team_total: 412, feeds: { 109: { id: 109, feed_title: 'BBC News' } },
        contributions: [contribution('109:aaa111', 'read', 95, 2), contribution('109:bbb222', 'save', null, 3)],
    });
    assert.deepEqual([list.rows.length, list.has_more, list.loaded], [2, true, true]);

    list = rules.page_started(list, true);
    assert.deepEqual(plain(rules.page_params(list, 'team', true)), { scope: 'team', cursor: 'c1' });
    // apps/relevance/contributions.py: a row the person sees twice is listed once.
    list = rules.page_loaded(list, 'contributions', {
        code: 1, scope: 'team', next_cursor: null, feeds: { 41: { id: 41, feed_title: 'ZDNET' } },
        contributions: [contribution('109:bbb222', 'save', null, 3), contribution('41:ccc333', 'open', 6, 30)],
    });
    assert.deepEqual(plain(list.rows.map(row => row.key)), ['109:aaa111:read', '109:bbb222:save', '41:ccc333:open']);
    assert.deepEqual([list.has_more, list.cursor, Object.keys(list.feeds).sort()], [false, null, ['109', '41']]);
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
    // relevance_learned.test.js: the dialog is made by its own constructor, and asks what its runner asks: the
    // header's profile, then the open tab's lists. Opening the modal and drawing are left out.
    const Dialog = NEWSBLUR.ReaderRelevance;
    Dialog.prototype.runner = function () { constructed.push(this); };
    const open = dialog_options => {
        if (!reader.open_relevance_modal(dialog_options)) return null;
        const dialog = constructed[constructed.length - 1];
        Object.assign(dialog, { render() {}, set_status() {}, resize_modal() {}, fit_footer() {} });
        dialog.load_profile_once(dialog.scope);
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
    const dialog = page.open({ tab: 'votes' });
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
    const dialog = page.open({ tab: 'votes', scope: 'team' });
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

test('a teammate\'s press, switch or clear heard live shows on the team\'s More and less rows with who made it, and a press of a story the tab doesn\'t list yet asks for its first page again', () => {
    const page = learned_dialog({ ...PRO, username: 'maya' }, { team: true, stories: [{ ...ferry_cranes, relevance_vote: 1 }] });
    const dialog = page.open({ tab: 'votes', scope: 'team' });
    page.answer(page.sent('/relevance/history')[0], { code: 1, scope: 'team', next_cursor: null, feeds: {},
        presses: [press('109:e51613', 1, MAYA, 'maya', 1)] });
    const shown = () => {
        const row = dialog.press_row('team', '109:e51613');
        return [row.value, row.username, page.story('109:e51613').get('relevance_vote'), page.story('109:e51613').get('relevance_voted_by')];
    };

    // apps/relevance/moves.py announce_press: devon switches maya's More to Less, then clears it.
    page.reader.handle_realtime_update('maya', 'relevance:vote:109:e51613:-1:24:devon');
    assert.deepEqual(shown(), [-1, 'devon', -1, 'devon']);
    assert.equal(rules.who_pressed(dialog.press_row('team', '109:e51613'), MAYA), 'Pressed by devon');
    page.reader.handle_realtime_update('maya', 'relevance:vote:109:e51613:0:24:devon');
    assert.deepEqual(shown(), [0, 'devon', 0, null]);
    // A clear of a story the tab doesn't list changes nothing; a press of one asks for the tab's first page again.
    page.reader.handle_realtime_update('maya', 'relevance:vote:109:aa11bb:0:25:priya');
    assert.equal(page.sent('/relevance/history').length, 1);
    page.reader.handle_realtime_update('maya', 'relevance:vote:109:aa11bb:1:25:priya');
    assert.deepEqual(plain(page.sent('/relevance/history').map(request => request.data.scope)), ['team', 'team']);

    // devon's press heard while one of maya's waits, made here: the row and the loaded story go on showing hers, the
    // row naming devon as the presser the server holds meanwhile. Saved, it is hers on the row and on every loaded
    // copy, a dashboard's drawn while it waited too.
    const dashboard = new page.NEWSBLUR.Collections.Stories([]);
    page.NEWSBLUR.app.dashboard_rivers = { left: { story_lists: () => [dashboard] } };
    const everywhere = () => shown().concat([dashboard.get_by_story_hash('109:e51613').get('relevance_vote'),
        dashboard.get_by_story_hash('109:e51613').get('relevance_voted_by')]);
    dialog.press_from_list('109:e51613', 1);
    page.reader.handle_realtime_update('maya', 'relevance:vote:109:e51613:-1:24:devon');
    assert.deepEqual(shown(), [1, 'devon', 1, 'maya']);
    dashboard.reset([{ ...ferry_cranes, relevance_vote: -1, relevance_voted_by: 'devon' }]);
    page.answer(page.sent('/relevance/feedback')[0], { code: 1, story_hash: '109:e51613', value: 1, scope: 'team' });
    assert.deepEqual(everywhere(), [1, 'maya', 1, 'maya', 1, 'maya']);
    assert.equal(rules.who_pressed(dialog.press_row('team', '109:e51613'), MAYA), 'Pressed by you');
    // Made on the story's row and failed: the row and every copy go back to devon's press, which the server holds.
    page.reader.press_relevance('109:e51613', -1);
    page.reader.handle_realtime_update('maya', 'relevance:vote:109:e51613:1:24:devon');
    assert.deepEqual(everywhere(), [-1, 'devon', -1, 'maya', -1, 'maya']);
    page.fail(page.sent('/relevance/feedback')[1]);
    assert.deepEqual(everywhere(), [1, 'devon', 1, 'devon', 1, 'devon']);
});

test('a press made in the dialog and one made on the story\'s row are one story\'s presses: the later decides, and when both fail the story goes back to what the server last confirmed', () => {
    const page = learned_dialog(PRO, { team: true, stories: [{ ...ferry_cranes, relevance_vote: 1 }] });
    const dialog = page.open({ tab: 'votes', scope: 'team' });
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
    const dialog = page.open({ tab: 'votes' });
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
    // What you taught on the team's profile lists only maya's own presses (mine=1), after the header's profile and
    // interests.
    assert.deepEqual(plain(page.requests.map(request => [request.url, request.data])), [['/relevance/profile', { scope: 'team' }],
        ['/relevance/interests', { scope: 'team' }], ['/relevance/history', { scope: 'team', mine: '1' }],
        ['/relevance/contributions', { scope: 'team' }]]);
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

test('two requests on a press that both fail leave it as the server last confirmed it', () => {
    const page = learned_dialog(PRO, { team: true, stories: [{ ...ferry_cranes, relevance_vote: 1 }] });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: null, feeds: {}, presses: [press('109:e51613', 1, MAYA, 'maya', 1)] });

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

// relevance_learned.test.js: GET /relevance/profile as apps/relevance/summary.py profile_summary answers.
function profile_answer(scope, fields) {
    return Object.assign({
        code: 1, scope, exists: true, learned: true, revision: 3, state: 'built', failure: null, rebuilding: false,
        created_date: '2026-11-20T10:00:00Z', built_date: '2026-11-30T10:00:00Z', used_date: '2026-11-30T10:00:00Z',
        reset_date: null, presses: 21, examples: { more: 12, read: 40, total: 64 }, sites: 5,
        totals: { stories_read: 412, saves_and_shares: 38, presses: 21, people: scope == 'team' ? 5 : 1 },
    }, scope == 'team' ? { team_name: 'Harbor Dispatch' } : {}, fields);
}

test('the header on the team\'s profile says the team\'s three totals, asks again after a removal and its Undo to follow them, and counts the dialog\'s own presses, those saved while it is asked again too, and What you taught counts the person\'s own presses before the list is whole', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    page.answer(page.sent('/relevance/profile')[0], profile_answer('team'));
    page.answer(page.sent('/relevance/history')[0], { code: 1, scope: 'team', next_cursor: 'c1', press_count: 30, own_press_count: 7, feeds: {},
        presses: [press('109:a', 1, MAYA, 'maya', 1), press('109:b', -1, MAYA, 'maya', 2), press('109:c', 1, MAYA, 'maya', 3)] });
    page.answer(page.sent('/relevance/contributions')[0], { code: 1, scope: 'team', next_cursor: null, feeds: {},
        contributions: [contribution('109:e51613', 'read', 180, 1)] });
    const sentence = () => rules.header(dialog.profile('team'), 'team', 'en', new Date(NOW)).title;
    const yours = () => rules.taught_presses(dialog.list(rules.MINE, 'team'), MAYA, 'team');
    assert.equal(sentence(), 'Learned from 412 stories the team read, 38 saves and shares, and 21 presses.');
    assert.deepEqual([yours().count, rules.all_presses_link(yours())], [7, 'All 7 in More and less']);

    // apps/relevance/views.py remove_contribution: what the profile learned from changed, so the header asks again,
    // once a Remove and once its Undo is saved.
    dialog.change_contribution('109:e51613:read', false, 'team');
    page.answer(page.sent('/relevance/remove_contribution')[0], { code: 1, excluded: true });
    assert.equal(page.sent('/relevance/profile').length, 2);
    page.answer(page.sent('/relevance/profile')[1], profile_answer('team', { totals: { stories_read: 411, saves_and_shares: 38, presses: 21, people: 5 } }));
    assert.equal(sentence(), 'Learned from 411 stories the team read, 38 saves and shares, and 21 presses.');
    dialog.change_contribution('109:e51613:read', true, 'team');
    page.answer(page.sent('/relevance/remove_contribution')[1], { code: 1, excluded: false });
    page.answer(page.sent('/relevance/profile')[2], profile_answer('team'));
    assert.equal(sentence(), 'Learned from 412 stories the team read, 38 saves and shares, and 21 presses.');

    // A press removed from Your presses is one press fewer, maya's and the team's, and its Undo one more.
    dialog.remove_press('109:a', false);
    page.answer(page.sent('/relevance/feedback')[0], { code: 1, value: 0 });
    assert.deepEqual([sentence(), yours().count], ['Learned from 412 stories the team read, 38 saves and shares, and 20 presses.', 6]);
    dialog.remove_press('109:a', true);
    page.answer(page.sent('/relevance/feedback')[1], { code: 1, value: 1 });
    assert.deepEqual([sentence(), yours().count], ['Learned from 412 stories the team read, 38 saves and shares, and 21 presses.', 7]);
    assert.equal(page.sent('/relevance/profile').length, 3);

    // A press saved while the header is asked again still counts once the answer comes, since the server built the
    // answer before it; one saved before it was asked is in the answer and isn't counted twice.
    dialog.remove_press('109:a', false);
    page.answer(page.sent('/relevance/feedback')[2], { code: 1, value: 0 });
    dialog.change_contribution('109:e51613:read', false, 'team');
    page.answer(page.sent('/relevance/remove_contribution')[2], { code: 1, excluded: true });
    assert.equal(page.sent('/relevance/profile').length, 4);
    dialog.remove_press('109:b', false);
    page.answer(page.sent('/relevance/feedback')[3], { code: 1, value: 0 });
    page.answer(page.sent('/relevance/profile')[3], profile_answer('team', { totals: { stories_read: 411, saves_and_shares: 38, presses: 20, people: 5 } }));
    assert.equal(sentence(), 'Learned from 411 stories the team read, 38 saves and shares, and 19 presses.');
    // The next answer holds both and is counted as it says.
    dialog.change_contribution('109:e51613:read', true, 'team');
    page.answer(page.sent('/relevance/remove_contribution')[3], { code: 1, excluded: false });
    page.answer(page.sent('/relevance/profile')[4], profile_answer('team', { totals: { stories_read: 412, saves_and_shares: 38, presses: 19, people: 5 } }));
    assert.equal(sentence(), 'Learned from 412 stories the team read, 38 saves and shares, and 19 presses.');

    assert.equal(rules.learned_from_sentence(1, 1, 1, true, 'en'), 'Learned from 1 story the team read, 1 save or share, and 1 press.');
    assert.equal(rules.learned_from_sentence(1240, 0, 2, false, 'en'), 'Learned from 1,240 stories you read, 0 saves and shares, and 2 presses.');
});

test('without the counts, What you taught takes Your presses from everyone\'s, a switched press first, and tags only a site no longer followed', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    // A server that doesn't know mine=1 answers everyone's presses, with no counts.
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: null, feeds: {},
        presses: [press('109:b', -1, MAYA, 'maya', 2), press('109:a', 1, DEVON, 'devon', 40)] });
    page.answer(page.sent('/relevance/contributions')[0], { code: 1, next_cursor: null, feeds: {},
        contributions: [contribution('109:e51613', 'read', 180, 1)] });
    const yours = () => rules.taught_presses(dialog.list(rules.MINE, 'team'), MAYA, 'team');
    assert.deepEqual([plain(yours().rows.map(row => row.story_hash)), yours().count, yours().complete], [['109:b'], 1, true]);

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
    const dialog = page.open({ tab: 'votes' });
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
    const dialog = page.open({ tab: 'votes' });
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
    const dialog = page.open({ tab: 'votes' });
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

test('the header has nothing to go on for a profile that doesn\'t exist or learned nothing, says what one learned from, on the team\'s for all of them, with its counts, the day it was reset and how a rebuild stands', () => {
    const now = new Date(2026, 10, 30, 15, 0);
    const header = (scope, answer, press_delta) => plain(rules.header(Object.assign(rules.profile_loaded(rules.new_profile(), answer),
        { press_delta: press_delta || 0 }), scope, 'en', now));
    // apps/relevance/summary.py: no profile yet, and one that has presses but no rebuild has learned from them.
    for (const answer of [profile_answer('personal', { exists: false, learned: false, presses: 0, examples: { total: 0 }, sites: 0 }),
        profile_answer('personal', { learned: false, state: null, presses: 3, examples: { total: 0 }, sites: 0 })]) {
        assert.deepEqual(header('personal', answer), { learned: false, nothing: true, title: 'Nothing to go on yet',
            text: "Every story is Neutral for now. Press More like this or Less like this on a few stories and they'll start to sort.",
            people: null, meta: [], status: null });
    }
    assert.equal(header('team', profile_answer('team', { learned: false })).text,
        "Every story in team folders is Neutral for now. Press More like this or Less like this on a few team stories and they'll start to sort.");

    assert.deepEqual(header('personal', profile_answer('personal')), { learned: true, nothing: false,
        title: 'Learned from 412 stories you read, 38 saves and shares, and 21 presses.', text: null, people: null,
        meta: ['64 stories to compare with', '5 sites ranked by habit'], status: null });
    const team = header('team', profile_answer('team', { reset_date: '2026-11-28T09:30:01Z', examples: { more: 1, total: 1 }, sites: 1 }), -1);
    assert.deepEqual(team, { learned: true, nothing: false, title: 'Learned from 412 stories the team read, 38 saves and shares, and 20 presses.', text: null,
        people: "Totals for all 5 of you, on team folders only. Nobody's private reading is counted.",
        meta: ['1 story to compare with', '1 site ranked by habit', 'Reset on November 28'], status: null });
    // A team of one seat, and a profile that learned only from training.
    assert.equal(header('team', profile_answer('team', { totals: { stories_read: 0, saves_and_shares: 0, presses: 0, people: 1 } })).people,
        "Totals for you, on team folders only. Nobody's private reading is counted.");
    assert.equal(header('personal', profile_answer('personal', { totals: { stories_read: 0, saves_and_shares: 0, presses: 0, people: 1 } })).title,
        'Learned from your training so far.');

    // apps/relevance/builder.py rebuild_state: a rebuild under way, and one that failed or whose worker stopped.
    assert.deepEqual(header('personal', profile_answer('personal', { rebuilding: true, state: 'building' })).status,
        { kind: 'rebuilding', text: 'Learning from the latest presses and reading. This takes a minute or two.' });
    assert.deepEqual(header('team', profile_answer('team', { state: 'failed', failure: 'stopped' })).status,
        { kind: 'failed', text: "The last update didn't finish. Relevance keeps ranking with what it learned before and tries again later." });
    assert.equal(header('personal', profile_answer('personal', { learned: false, rebuilding: true, state: 'building' })).status.kind, 'rebuilding');
});

test('the Sites tab splits the sites ranked up from those ranked down in the server\'s order, each with its bar and the habits behind it, and names a site as the reader does before the answer does', () => {
    // apps/relevance/habits.py sites_page: strongest first either way.
    const site = (feed_id, affinity, facts) => Object.assign({ feed_id, affinity, direction: affinity > 0 ? 1 : -1, stories: 0, read: 0,
        measured: false, long_reads: 0, saves: 0, shares: 0, trained: 0 }, facts);
    const list = rules.page_loaded(rules.page_started(rules.new_list(), false), rules.SITES, { code: 1, scope: 'personal', next_cursor: 'c1',
        feeds: { 310: { id: 310, feed_title: "HN's home page" }, 195: { id: 195, feed_title: 'Slickdeals' }, 627: { id: 627, feed_title: 'Originally Reported' } },
        sites: [site(310, 0.5, { stories: 50, read: 41, measured: true, saves: 4 }), site(195, -0.3, { stories: 50, read: 2, measured: true, trained: -1 }),
            site(627, 0.002, { stories: 3, read: 1, long_reads: 1 })] });
    const titles = { 310: 'Hacker News front page' };
    const rows = plain(rules.site_rows(list, feed_id => titles[feed_id] || '', 'en'));
    assert.deepEqual(rows.up.map(row => [row.title, row.width, row.facts]), [
        ['Hacker News front page', 100, 'Read 82% of its stories · Saved 4 stories'],
        ['Originally Reported', 2, 'Read 1 of its 3 stories · Read 1 for a while']]);
    assert.deepEqual(rows.down.map(row => [row.title, row.width, row.up, row.facts]),
        [['Slickdeals', 60, false, 'Read 4% of its stories · Site trained as a dislike']]);
    assert.equal(rules.bar_width(-0.9), 100);
    assert.deepEqual(plain(rules.page_params(list, 'personal', true, rules.SITES)), { scope: 'personal', cursor: 'c1' });
});

test('Reset takes the word as the server does, sends the profile and the word, asks with how many presses it forgets, on the team\'s that it is everyone\'s and Activity names who, and says what each answer means', () => {
    assert.deepEqual(['reset', ' Reset ', 'RESET', 'resett', 'rese', '', null].map(rules.reset_matches), [true, true, true, false, false, false, false]);
    assert.deepEqual(plain(rules.reset_request('team', '  Reset ')), { scope: 'team', confirm: 'Reset' });
    assert.equal(rules.reset_prompt(), 'Type "reset" to confirm');

    assert.deepEqual(plain(rules.reset_question('personal', 7, null, 'en')), {
        question: 'Reset your relevance?',
        forgets: 'It forgets your 7 presses and what it learned from your reading, saves and shares.',
        interests: 'Your interests go too, those you added among them.',
        keeps: 'Your training, saved and shared stories, and what you have read stay as they are.', activity: null });
    assert.equal(rules.reset_question('personal', 1, null, 'en').forgets, 'It forgets your 1 press and what it learned from your reading, saves and shares.');
    assert.equal(rules.reset_question('personal', null, null, 'en').forgets, 'It forgets your presses and what it learned from your reading, saves and shares.');
    assert.deepEqual(plain(rules.reset_question('team', 1240, 'Harbor Dispatch', 'en')), {
        question: 'Reset relevance for everyone on Harbor Dispatch?',
        forgets: "It forgets the team's presses, 1,240 of them in folders you see, and what it learned from the team's reading, saves and shares.",
        interests: "The team's interests go too, those added by hand among them.",
        keeps: 'Training, saved and shared stories, and what everyone has read stay as they are.',
        activity: "The team's Activity will show that you reset it." });
    assert.equal(rules.reset_question('team', 0, 'Harbor Dispatch', 'en').forgets,
        "It forgets the team's presses and what it learned from the team's reading, saves and shares.");

    // apps/relevance/views.py reset: each refusal says the server's message and isn't offered again; no answer is.
    for (const [reason, message] of [['not_confirmed', 'Type "reset" to reset relevance.'], ['no_team', "You aren't on a team."],
        ['invalid_scope', "Choose your own relevance or your team's."], ['not_allowed', 'Relevance comes with Premium Archive.']]) {
        assert.deepEqual(plain(rules.reset_failed({ code: -1, reason, message })), { text: message, retry: false }, reason);
    }
    assert.deepEqual(plain(rules.reset_failed(null)), { text: "Couldn't reset. Try again.", retry: true });
    assert.deepEqual(plain(rules.reset_lists('team')), ['interests:team', 'history:team', 'own_presses:team', 'contributions:team', 'sites:team']);
});

test('the header is asked once a profile whichever tabs are shown, and the Sites tab pages by its cursor, starting again from the top when the cursor expired', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'votes' });
    page.answer(page.sent('/relevance/profile')[0], profile_answer('personal'));
    dialog.switch_to_tab('taught');
    dialog.switch_to_tab('sites');
    assert.deepEqual(plain(page.sent('/relevance/sites').map(request => [request.group, request.type, request.data])),
        [['rapid', 'GET', { scope: 'personal' }]]);
    dialog.switch_scope('team');
    dialog.switch_to_tab('votes');
    dialog.switch_scope('personal');
    dialog.switch_scope('team');
    assert.deepEqual(plain(page.sent('/relevance/profile').map(request => request.data)), [{ scope: 'personal' }, { scope: 'team' }]);

    // The team's Sites: Show more after the first page, a cursor the server no longer takes (a rebuild or a reset
    // since), and the first page asked again, saying so.
    dialog.switch_to_tab('sites');
    const sites = () => page.sent('/relevance/sites');
    page.answer(sites()[1], { code: 1, scope: 'team', next_cursor: 'c1', feeds: {},
        sites: [{ feed_id: 134, affinity: 0.3, direction: 1, stories: 50, read: 0, measured: true, long_reads: 0, saves: 0, shares: 0, trained: 1 }] });
    dialog.load_list(rules.SITES, true, 'team');
    assert.deepEqual(plain(sites()[2].data), { scope: 'team', cursor: 'c1' });
    page.answer(sites()[2], { code: -1, reason: 'cursor_expired', message: 'This list has changed. Open it again to see the latest.' });
    assert.deepEqual(plain(sites()[3].data), { scope: 'team' });
    page.answer(sites()[3], { code: 1, scope: 'team', next_cursor: null, feeds: {}, sites: [] });
    const list = dialog.list(rules.SITES, 'team');
    assert.deepEqual([list.restarted, list.rows.length, list.has_more, sites().length], [true, 0, false, 4]);
});

test('Reset with a word that isn\'t the one sends nothing and says so; with it, Reset is sent once on the presses\' queue, can\'t be pressed again while it waits, and once done the header and each tab\'s lists are asked again once, from the top', () => {
    const page = learned_dialog(PRO, { team: true, stories: [{ ...thrift_store, relevance_vote: 1 }, { ...ferry_cranes, relevance_vote: -1 }] });
    const dialog = page.open({ tab: 'votes' });
    page.answer(page.sent('/relevance/profile')[0], profile_answer('personal', { presses: 3 }));
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: 'c1', feeds: {}, presses: [press('627:a1b2c3', 1, MAYA, 'maya', 2)] });
    dialog.switch_to_tab('sites');
    page.answer(page.sent('/relevance/sites')[0], { code: 1, next_cursor: null, feeds: {}, sites: [] });
    // A page of More and less still on its way when the reset is done is set aside.
    dialog.load_list(rules.HISTORY, true, 'personal');
    const late = page.sent('/relevance/history')[1];

    dialog.ask_reset();
    dialog.reset_state('personal').word = 'resett';
    dialog.confirm_reset();
    assert.deepEqual([page.sent('/relevance/reset').length, dialog.reset_state('personal').error], [0, 'Type "reset" to reset relevance.']);

    dialog.reset_state('personal').word = ' Reset ';
    dialog.confirm_reset();
    dialog.confirm_reset();
    assert.deepEqual(plain(page.sent('/relevance/reset').map(request => [request.group, request.data])),
        [['relevance', { scope: 'personal', confirm: 'Reset' }]]);
    assert.deepEqual([dialog.reset_state('personal').busy, dialog.reset_state('personal').error], [true, null]);
    page.answer(page.sent('/relevance/reset')[0], { code: 1, scope: 'personal' });
    assert.deepEqual(plain(dialog.reset_state('personal')), { asking: false, word: '', busy: false, error: null,
        done: 'Your relevance was reset. It learns again from what you do from now on.' });

    // The header and the open tab are asked again at once, the other tabs when they are shown, each once.
    assert.deepEqual([page.sent('/relevance/profile').length, page.sent('/relevance/sites').length, page.sent('/relevance/history').length], [2, 2, 2]);
    page.answer(late, { code: 1, next_cursor: null, feeds: {}, presses: [press('627:fff999', -1, MAYA, 'maya', 30)] });
    assert.deepEqual([dialog.list(rules.HISTORY, 'personal').loaded, dialog.list(rules.HISTORY, 'personal').rows.length], [false, 0]);
    dialog.switch_to_tab('votes');
    dialog.switch_to_tab('taught');
    dialog.switch_to_tab('sites');
    dialog.switch_to_tab('votes');
    assert.deepEqual(plain(page.sent('/relevance/history').slice(2).map(request => request.data)), [{ scope: 'personal' }]);
    assert.deepEqual([page.sent('/relevance/contributions').length, page.sent('/relevance/sites').length, page.sent('/relevance/profile').length], [1, 2, 2]);

    // The reader's loaded story of maya's own site shows no press now; the team's press on a team site stays.
    assert.deepEqual([page.story('627:a1b2c3').get('relevance_vote'), page.story('109:e51613').get('relevance_vote')], [0, -1]);
});

test('a refused or unanswered Reset says why, changes nothing, and can be pressed again', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'votes', scope: 'team' });
    page.answer(page.sent('/relevance/profile')[0], profile_answer('team'));
    dialog.ask_reset();
    dialog.reset_state('team').word = 'reset';
    dialog.confirm_reset();
    page.answer(page.sent('/relevance/reset')[0], { code: -1, reason: 'no_team', message: "You aren't on a team." });
    assert.deepEqual([dialog.reset_state('team').asking, dialog.reset_state('team').busy, dialog.reset_state('team').error],
        [true, false, "You aren't on a team."]);
    dialog.confirm_reset();
    page.fail(page.sent('/relevance/reset')[1]);
    assert.deepEqual([dialog.reset_state('team').busy, dialog.reset_state('team').error, page.sent('/relevance/reset').length],
        [false, "Couldn't reset. Try again.", 2]);
    assert.equal(page.sent('/relevance/profile').length, 1);
    assert.deepEqual(plain(page.sent('/relevance/reset')[1].data), { scope: 'team', confirm: 'reset' });
});

// relevance_learned.test.js: an interest and GET /relevance/interests as apps/relevance/interests.py interests_answer
// answers, which an edit's answer and an interests_changed refusal carry too.
function interest(id, fields) {
    return Object.assign({
        id, label: 'Label ' + id, description: 'Stories about ' + id, direction: 1, strength: 2, source: 'learned', set_by_hand: false,
        paused: false, removed: false, counts: true, added_by: null, added_by_username: null, edited_by: null, edited_by_username: null,
        updated_date: '2026-12-01T10:00:00Z', evidence: [],
    }, fields);
}

function interests_answer(scope, interests, fields) {
    return Object.assign({
        code: 1, scope, revision: 4, interests,
        learning: { available: true, learned_date: '2026-12-01T09:00:00Z', presses_since: 0, learns_after: 3 },
        matching: { resting: false, reason: null, until: null, used: { relevance_matching: 0, relevance_interests: 0 }, available: true },
    }, scope == 'team' ? { team_name: 'Harbor Dispatch' } : {}, fields);
}

const ADDED = { source: 'added', set_by_hand: true, added_by: MAYA, added_by_username: 'maya', edited_by: MAYA, edited_by_username: 'maya' };

test('the dialog opens on the profile\'s interests, and each edit is one request naming the revision the last answer gave, shown at once, one at a time, put back when no answer comes and sent again by Try again', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({});
    assert.deepEqual(plain(page.sent('/relevance/interests').map(request => [request.group, request.type, request.data])),
        [['rapid', 'GET', { scope: 'personal' }]]);
    page.answer(page.sent('/relevance/interests')[0], interests_answer('personal', [interest('i1'), interest('i2', ADDED)]));
    const edits = () => page.sent('/relevance/interest');
    const shown = id => rules.interest_groups(dialog.list(rules.INTERESTS).rows, dialog.interest_state('personal').pending).listed.find(row => row.id == id);

    dialog.edit_interest_field('i1', 'strength', 3);
    assert.deepEqual(plain(edits().map(request => [request.group, request.data])),
        [['relevance', { scope: 'personal', revision: '4', action: 'edit', interest_id: 'i1', strength: '3' }]]);
    assert.equal(shown('i1').strength, 3);
    // While it waits another edit sends nothing, since it would name the revision the first one changes.
    dialog.change_interest('i2', 'pause');
    assert.equal(edits().length, 1);
    page.answer(edits()[0], interests_answer('personal', [interest('i1', { strength: 3, set_by_hand: true, edited_by: MAYA }),
        interest('i2', ADDED)], { revision: 5 }));

    dialog.change_interest('i2', 'pause');
    assert.deepEqual(plain(edits()[1].data), { scope: 'personal', revision: '5', action: 'pause', interest_id: 'i2' });
    assert.equal(shown('i2').paused, true);
    // No answer: the interest shows as it was, and Try again sends the same edit.
    page.fail(edits()[1]);
    const note = dialog.notes['personal:interest:i2'];
    assert.deepEqual([shown('i2').paused, note.text, note.action_title], [false, "Couldn't save. Check your connection and try again.", 'Try again']);
    dialog.note_action('personal:interest:i2');
    assert.deepEqual(plain(edits()[2].data), { scope: 'personal', revision: '5', action: 'pause', interest_id: 'i2' });
    page.answer(edits()[2], interests_answer('personal', [interest('i1', { strength: 3 }), interest('i2', { ...ADDED, paused: true })], { revision: 6 }));
    assert.equal(dialog.notes['personal:interest:i2'], undefined);

    // The strength already chosen sends nothing; More or Less, Resume, Remove and Restore each send theirs.
    dialog.edit_interest_field('i1', 'strength', 3);
    assert.equal(edits().length, 3);
    dialog.edit_interest_field('i1', 'direction', -1);
    page.answer(edits()[3], interests_answer('personal', [interest('i1', { strength: 3, direction: -1 }), interest('i2', { ...ADDED, paused: true })], { revision: 7 }));
    dialog.change_interest('i2', 'resume');
    page.answer(edits()[4], interests_answer('personal', [interest('i1', { strength: 3, direction: -1 }), interest('i2', ADDED)], { revision: 8 }));
    dialog.change_interest('i1', 'remove');
    assert.deepEqual(plain(rules.interest_groups(dialog.list(rules.INTERESTS).rows, dialog.interest_state('personal').pending).removed.map(row => row.id)), ['i1']);
    page.answer(edits()[5], interests_answer('personal', [interest('i1', { strength: 3, direction: -1, removed: true }), interest('i2', ADDED)], { revision: 9 }));
    dialog.change_interest('i1', 'restore');
    assert.deepEqual(plain(edits().slice(3).map(request => request.data)), [
        { scope: 'personal', revision: '6', action: 'edit', interest_id: 'i1', direction: '-1' },
        { scope: 'personal', revision: '7', action: 'resume', interest_id: 'i2' },
        { scope: 'personal', revision: '8', action: 'remove', interest_id: 'i1' },
        { scope: 'personal', revision: '9', action: 'restore', interest_id: 'i1' }]);
});

test('an add sends what is typed with More or Less and a strength, and nothing while nothing is typed; once saved the field is empty and the new interest says whether its description was rewritten; an edit in place sends only what changed and says so too', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'interests', scope: 'team' });
    page.answer(page.sent('/relevance/interests')[0], interests_answer('team', [interest('i1')]));
    const edits = () => page.sent('/relevance/interest');
    const state = dialog.interest_state('team');

    state.add.text = '   ';
    dialog.add_interest('team');
    assert.equal(edits().length, 0);
    Object.assign(state.add, { text: '  no more   crypto price talk ', direction: -1, strength: 3 });
    dialog.add_interest('team');
    assert.deepEqual(plain(edits()[0].data),
        { scope: 'team', revision: '4', action: 'add', text: 'no more crypto price talk', direction: '-1', strength: '3' });
    // apps/relevance/interests.py: saved as typed, then rewritten in neutral words in the same request.
    page.answer(edits()[0], interests_answer('team', [interest('i1'), interest('n1', { ...ADDED, label: 'no more crypto price talk',
        description: 'Stories about cryptocurrency prices', direction: -1, strength: 3 })], { revision: 5 }));
    assert.deepEqual(plain(state.add), rules.new_add_draft());
    assert.equal(dialog.notes['team:interest:n1'].text,
        'Added. Its description above is what you wrote, in neutral words for AI matching. Edit it if it reads wrong.');
    // A rewrite that couldn't be made leaves the description as typed, and the row says only that it was added.
    state.add.text = 'harbor cranes';
    dialog.add_interest('team');
    page.answer(edits()[1], interests_answer('team', [interest('i1'), interest('n2', { ...ADDED, label: 'harbor cranes', description: 'harbor cranes' })], { revision: 6 }));
    assert.equal(dialog.notes['team:interest:n2'].text, 'Added.');

    // Edited in place: only the description changed is sent, with the spaces the server takes out taken out, and the
    // editor closes once it is saved. Saving with nothing changed sends nothing.
    dialog.open_interest_editor('i1');
    state.editing.i1.description = ' Stories about  ferry   timetables ';
    dialog.save_interest_editor('i1');
    assert.deepEqual(plain(edits()[2].data),
        { scope: 'team', revision: '6', action: 'edit', interest_id: 'i1', description: 'Stories about ferry timetables' });
    page.answer(edits()[2], interests_answer('team', [interest('i1', { description: 'Stories about ferry timetables', set_by_hand: true })], { revision: 7 }));
    assert.deepEqual([state.editing.i1, dialog.notes['team:interest:i1']], [undefined, undefined]);
    // A description the server rewrote says so on the row, as an add does.
    dialog.open_interest_editor('i1');
    state.editing.i1.description = 'ferry gossip, no ads';
    dialog.save_interest_editor('i1');
    page.answer(edits()[3], interests_answer('team', [interest('i1', { description: 'Stories about ferry services', set_by_hand: true })], { revision: 8 }));
    assert.equal(dialog.notes['team:interest:i1'].text,
        'Saved. Its description above is what you wrote, in neutral words for AI matching. Edit it if it reads wrong.');
    dialog.open_interest_editor('i1');
    state.editing.i1.label = 'Label i1 ';
    dialog.save_interest_editor('i1');
    assert.deepEqual([edits().length, state.editing.i1], [4, undefined]);
});

test('an edit refused because the interests changed takes the interests the refusal carries and keeps what was typed for Save again with the new revision; other refusals say the server\'s words where the edit was made', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'interests', scope: 'team' });
    page.answer(page.sent('/relevance/interests')[0], interests_answer('team', [interest('i1')]));
    const edits = () => page.sent('/relevance/interest');
    const state = dialog.interest_state('team');
    const changed = { code: -1, reason: 'interests_changed',
        message: 'These interests changed while you were editing. Your edit is still here, so save it again to apply it.' };

    // devon added one from another session since the list was read.
    state.add.text = 'harbor cranes';
    dialog.add_interest('team');
    page.answer(edits()[0], interests_answer('team', [interest('i1'), interest('d1', { source: 'added', added_by: DEVON, added_by_username: 'devon' })],
        { ...changed, revision: 9 }));
    assert.deepEqual(plain([dialog.list(rules.INTERESTS).revision, dialog.list(rules.INTERESTS).rows.map(row => row.id), state.add.text]),
        [9, ['i1', 'd1'], 'harbor cranes']);
    assert.deepEqual([dialog.notes['team:interest:add'].text, dialog.notes['team:interest:add'].action_title], [changed.message, 'Save again']);
    dialog.note_action('team:interest:add');
    assert.deepEqual(plain(edits()[1].data), { scope: 'team', revision: '9', action: 'add', text: 'harbor cranes', direction: '1', strength: '2' });
    // apps/relevance/interests.py INTERESTS_CAP: the server's own words, and nothing offered, since it would refuse again.
    page.answer(edits()[1], { code: -1, reason: 'too_many', message: "That's as many interests as relevance keeps. Remove one to add another." });
    assert.deepEqual([dialog.notes['team:interest:add'].text, dialog.notes['team:interest:add'].action, state.add.text],
        ["That's as many interests as relevance keeps. Remove one to add another.", null, 'harbor cranes']);

    // An edit in place keeps its fields open as typed.
    dialog.open_interest_editor('i1');
    state.editing.i1.label = 'Ferries';
    dialog.save_interest_editor('i1');
    page.answer(edits()[2], interests_answer('team', [interest('i1', { strength: 1 })], { ...changed, revision: 12 }));
    assert.deepEqual(plain([state.editing.i1.label, dialog.notes['team:interest:i1'].action_title]), ['Ferries', 'Save again']);
    dialog.note_action('team:interest:i1');
    assert.deepEqual(plain(edits()[3].data), { scope: 'team', revision: '12', action: 'edit', interest_id: 'i1', label: 'Ferries' });
    // An interest no longer there says so, and the list is asked again.
    page.answer(edits()[3], { code: -1, reason: 'not_found', message: 'That interest is no longer there.' });
    assert.deepEqual([dialog.notes['team:interest:i1'].text, page.sent('/relevance/interests').length], ['That interest is no longer there.', 2]);
});

test('an interest says whether it counts and offers what its state allows, who added and changed it with the viewer as you and a teammate by name, and the presses it was learned from, one pressed the other way speaking against it', () => {
    const row = fields => rules.page_loaded(rules.page_started(rules.new_list(), false), rules.INTERESTS,
        interests_answer('team', [interest('i1', fields)])).rows[0];
    const view = (fields, scope) => plain(rules.interest_view(row(fields), MAYA, scope || 'team'));

    const counting = view({}, 'personal');
    assert.deepEqual([counting.status, counting.counts, counting.note, counting.offers, counting.who],
        [null, true, null, ['direction', 'strength', 'edit', 'pause', 'remove'], ['Learned from your presses']]);
    const paused = view({ paused: true, counts: false });
    assert.deepEqual([paused.status, paused.counts, paused.note, paused.offers],
        ['paused', false, "Paused, so it doesn't count until it's resumed.", ['direction', 'strength', 'edit', 'resume', 'remove']]);
    const removed = view({ removed: true, counts: false });
    assert.deepEqual([removed.status, removed.counts, removed.note, removed.offers],
        ['removed', false, "Removed, so it doesn't count. Restore it to count it again.", ['restore']]);
    assert.deepEqual([view({ counts: false }).status, view({ counts: false }).counts], ['not_counting', false]);

    // apps/relevance/interests.py sets edited_by on every edit: whoever added it, and whoever changed it last when
    // that is someone else.
    assert.deepEqual(view(ADDED).who, ['Added by you']);
    assert.deepEqual(view({ source: 'added', added_by: DEVON, added_by_username: 'devon', edited_by: PRIYA, edited_by_username: 'priya' }).who,
        ['Added by devon', 'Changed by priya']);
    assert.deepEqual(view({ source: 'added', added_by: PRIYA, added_by_username: 'priya', edited_by: MAYA, edited_by_username: 'maya' }).who,
        ['Added by priya', 'Changed by you']);
    assert.deepEqual(view({ set_by_hand: true, edited_by: 31, edited_by_username: null }).who,
        ["Learned from the team's presses", 'Changed by a former teammate']);

    const pressed = (story_hash, value, supports, user_id, username) => ({ story_hash, story_feed_id: parseInt(story_hash, 10),
        story_title: 'Story ' + story_hash, story_permalink: 'https://example.com/' + story_hash, story_date: '2026-11-30T10:00:00Z',
        value, supports, user_id, username });
    const evidence = view({ evidence: [pressed('109:a', 1, true, DEVON, 'devon'), pressed('109:b', -1, false, MAYA, 'maya')] }).evidence;
    assert.deepEqual(evidence.map(story => [story.title, story.said, story.against]),
        [['Story 109:a', 'devon said More like this', false], ['Story 109:b', 'You said Less like this', true]]);
    assert.deepEqual([rules.evidence_toggle(2, false), rules.evidence_toggle(1, false), rules.evidence_toggle(2, true)],
        ['Show 2 stories', 'Show 1 story', 'Hide stories']);
});

test('with no interests the tab says how they come about from where learning stands, and that one can still be added when relevance can\'t learn them', () => {
    const learning = fields => Object.assign({ available: true, learned_date: null, presses_since: 0, learns_after: 3 }, fields);
    assert.equal(rules.interests_empty(learning(), 'personal', 'en'),
        'No interests yet. After 3 presses of More like this or Less like this, relevance learns what your presses have in common.');
    assert.equal(rules.interests_empty(learning({ presses_since: 1 }), 'personal', 'en'),
        "No interests yet. After 3 presses of More like this or Less like this, relevance learns what your presses have in common. You've made 1 so far.");
    assert.equal(rules.interests_empty(learning({ presses_since: 2, learned_date: '2026-11-30T09:00:00Z' }), 'team', 'en'),
        "No interests yet. After 3 presses of More like this or Less like this on team stories, relevance learns what the team's presses have in common. The team has made 2 since it last learned.");
    // apps/relevance/interests.py LEARN_EVERY: enough presses, learned within a day.
    assert.equal(rules.interests_empty(learning({ presses_since: 3 }), 'personal', 'en'), 'No interests yet. Relevance learns yours from your latest presses within a day.');
    assert.equal(rules.interests_empty(learning({ presses_since: 5 }), 'team', 'en'), "No interests yet. Relevance learns the team's from its latest presses within a day.");
    assert.equal(rules.interests_empty(learning({ available: false, presses_since: 5 }), 'personal', 'en'),
        "No interests yet. Relevance isn't learning interests from presses right now, but you can add one in your own words.");
});

test('AI matching resting on the month\'s credits says until when and that ranking goes on; a plan without credits and a server without AI matching say nothing of credits, and the month\'s use is said in credits', () => {
    const now = new Date(2026, 11, 2, 15, 0);
    const matching = fields => Object.assign({ resting: false, reason: null, until: null,
        used: { relevance_matching: 1240 }, available: true }, fields);
    const resting = matching({ resting: true, reason: 'credits', until: '2027-01-01' });
    // relevance_learned.test.js: learning interests spends no credits, so it carries on while matching rests, and the
    // line says nothing of it, with a date or without.
    assert.equal(rules.interests_resting(resting, 'personal', 'en', now),
        'AI matching is paused until January 1, 2027. Stories are still ranked from your reading and training.');
    assert.equal(rules.interests_resting(matching({ resting: true, reason: 'credits', until: '2026-12-31' }), 'team', 'en', now),
        "AI matching is paused until December 31. Stories are still ranked from the team's reading and training.");
    assert.equal(rules.interests_resting(matching({ resting: true, reason: 'credits' }), 'personal', 'en', now),
        'AI matching is paused for the rest of the month. Stories are still ranked from your reading and training.');
    assert.equal(rules.interests_resting(matching({ resting: true, reason: 'credits', until: 'soon' }), 'team', 'en', now),
        "AI matching is paused for the rest of the month. Stories are still ranked from the team's reading and training.");
    for (const quiet of [matching(), matching({ resting: true, reason: 'plan' }), { ...resting, available: false }, null]) {
        assert.equal(rules.interests_resting(quiet, 'personal', 'en', now), null);
    }

    const credits = rules.interests_credits(resting, false, 'en');
    assert.deepEqual(plain([credits.title, credits.note, credits.rows.map(row => [row.title, row.amount])]), ['Credits used this month', null, [
        ['Matching stories with interests', '1,240 credits']]]);
    assert.equal(rules.interests_credits(matching(), true, 'en').note,
        "Everyone on the team uses the team's credits, so these count all of the team's relevance.");
    assert.deepEqual([rules.interests_credits(matching({ resting: true, reason: 'plan' }), false, 'en'),
        rules.interests_credits(matching({ available: false }), false, 'en')], [null, null]);
});

test("the month's matching credits read as the Usage credits tab reads credits, whole or less than 1, in one row whatever else the answer carries", () => {
    // relevance_learned.test.js: matching spends 0.05 credit a story (apps/analyzer/ai_credits.py
    // RELEVANCE_STORIES_PER_CREDIT), and an answer from before learning was free still carries relevance_interests.
    const amounts = used => {
        const credits = rules.interests_credits({ resting: false, reason: null, until: null, used: used, available: true }, false, 'en');
        return plain(credits.rows.map(row => [row.title, row.amount]));
    };
    const matching_row = amount => [['Matching stories with interests', amount]];
    assert.deepEqual(amounts({ relevance_matching: 0.35 }), matching_row('Less than 1 credit'));
    assert.deepEqual(amounts({ relevance_matching: 0.05 }), matching_row('Less than 1 credit'));
    assert.deepEqual(amounts({ relevance_matching: 1 }), matching_row('1 credit'));
    assert.deepEqual(amounts({ relevance_matching: 12.35 }), matching_row('12 credits'));
    assert.deepEqual(amounts({ relevance_matching: 0 }), matching_row('0 credits'));
    assert.deepEqual(amounts({ relevance_matching: 3.2, relevance_interests: 135 }), matching_row('3 credits'));
    for (const missing of [{}, undefined, { relevance_matching: null }]) {
        assert.deepEqual(amounts(missing), matching_row('0 credits'));
    }
});

test('a side that learned nothing has nothing to go on only while no interest of it counts, on every tab, which asks its interests with its header', () => {
    const now = new Date(2026, 11, 2, 15, 0);
    const interests = (list, fields) => rules.page_loaded(rules.page_started(rules.new_list(), false), rules.INTERESTS,
        interests_answer('personal', list, fields));
    const nothing = (answer, list) => plain(rules.header(rules.profile_loaded(rules.new_profile(), answer), 'personal', 'en', now,
        rules.interests_rank(list)));
    const cold = profile_answer('personal', { learned: false, presses: 0, examples: { total: 0 }, sites: 0 });

    // apps/relevance/learned.py counting_interests: paused, removed and undescribed ones rank nothing, nor do any
    // on a server without AI matching; one that counts does, as a learned profile always did.
    for (const list of [interests([]), interests([interest('p1', { paused: true, counts: false }), interest('r1', { removed: true, counts: false }),
        interest('d1', { description: '', counts: false })]), interests([interest('i1')], { matching: { available: false } })]) {
        assert.equal(nothing(cold, list).title, 'Nothing to go on yet');
    }
    const ranked = nothing(cold, interests([interest('i1', ADDED)]));
    assert.deepEqual([ranked.nothing, ranked.title, ranked.text], [false, null, null]);
    assert.equal(nothing(profile_answer('personal'), interests([interest('i1', ADDED)])).title,
        'Learned from 412 stories you read, 38 saves and shares, and 21 presses.');
    // A reset or a rebuild still has its line when there is nothing else to say.
    assert.deepEqual(nothing({ ...cold, reset_date: '2026-11-28T09:30:01Z' }, interests([interest('i1')])).meta, ['Reset on November 28']);
    // Interests not read yet, or that didn't load, leave the header as it was.
    assert.equal(nothing(cold, rules.new_list()).title, 'Nothing to go on yet');

    // The dialog asks a side's interests once with its header, on whichever tab opens, and again after a reset.
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'votes' });
    assert.deepEqual(plain(page.sent('/relevance/interests').map(request => request.data)), [{ scope: 'personal' }]);
    dialog.switch_scope('team');
    dialog.switch_to_tab('interests');
    assert.deepEqual(plain(page.sent('/relevance/interests').map(request => request.data)), [{ scope: 'personal' }, { scope: 'team' }]);
    dialog.reset_profile_done('personal');
    assert.deepEqual(plain(page.sent('/relevance/interests').map(request => request.data)).slice(2), [{ scope: 'personal' }]);
});

test('Save again sends only the fields the person changed from what the editor opened with, and a field left as it opened follows the interests as they are now', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'interests', scope: 'team' });
    page.answer(page.sent('/relevance/interests')[0], interests_answer('team',
        [interest('i1', { ...ADDED, label: 'Port cranes', description: 'Cranes and berths at the port.' })], { revision: 7 }));
    const edits = () => page.sent('/relevance/interest');
    const state = dialog.interest_state('team');
    const changed = { code: -1, reason: 'interests_changed',
        message: 'These interests changed while you were editing. Your edit is still here, so save it again to apply it.' };

    // maya changes the label only, while priya changes the description from another session.
    dialog.open_interest_editor('i1');
    state.editing.i1.label = 'Harbor cranes';
    dialog.save_interest_editor('i1');
    assert.deepEqual(plain(edits()[0].data), { scope: 'team', revision: '7', action: 'edit', interest_id: 'i1', label: 'Harbor cranes' });
    page.answer(edits()[0], interests_answer('team', [interest('i1', { ...ADDED, label: 'Port cranes',
        description: 'Cranes, berths and tugboats in the harbor.', edited_by: PRIYA, edited_by_username: 'priya' })], { ...changed, revision: 9 }));
    // The label keeps what maya typed; the description she left alone shows priya's.
    assert.deepEqual(plain([state.editing.i1.label, state.editing.i1.description]), ['Harbor cranes', 'Cranes, berths and tugboats in the harbor.']);
    dialog.note_action('team:interest:i1');
    assert.deepEqual(plain(edits()[1].data), { scope: 'team', revision: '9', action: 'edit', interest_id: 'i1', label: 'Harbor cranes' });
    page.answer(edits()[1], interests_answer('team', [interest('i1', { ...ADDED, label: 'Harbor cranes',
        description: 'Cranes, berths and tugboats in the harbor.' })], { revision: 10 }));

    // A description maya changed keeps her text when the list is read again, and the label she left follows priya's.
    dialog.open_interest_editor('i1');
    state.editing.i1.description = 'Harbor cranes and the ships they load';
    dialog.load_list(rules.INTERESTS, false, 'team');
    page.answer(page.sent('/relevance/interests')[1], interests_answer('team', [interest('i1', { ...ADDED, label: 'Cranes',
        description: 'Cranes and tugboats.' })], { revision: 11 }));
    assert.deepEqual(plain([state.editing.i1.label, state.editing.i1.description]), ['Cranes', 'Harbor cranes and the ships they load']);
    dialog.save_interest_editor('i1');
    assert.deepEqual(plain(edits()[2].data),
        { scope: 'team', revision: '11', action: 'edit', interest_id: 'i1', description: 'Harbor cranes and the ships they load' });
});

test('Try again on a failed More or Less or strength sends that change again with the revision the list holds now, and leaves the open editor as typed', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({});
    page.answer(page.sent('/relevance/interests')[0], interests_answer('personal', [interest('i1', { label: 'Port cranes' })], { revision: 7 }));
    const edits = () => page.sent('/relevance/interest');
    const state = dialog.interest_state('personal');
    dialog.open_interest_editor('i1');
    state.editing.i1.label = 'Harbor cr';

    dialog.edit_interest_field('i1', 'direction', -1);
    page.fail(edits()[0]);
    dialog.note_action('personal:interest:i1');
    assert.deepEqual(plain(edits()[1].data), { scope: 'personal', revision: '7', action: 'edit', interest_id: 'i1', direction: '-1' });
    page.answer(edits()[1], interests_answer('personal', [interest('i1', { label: 'Port cranes', direction: -1 })], { revision: 8 }));
    assert.equal(state.editing.i1.label, 'Harbor cr');

    // A strength refused because the interests changed goes again with the revision the refusal brought.
    dialog.edit_interest_field('i1', 'strength', 3);
    page.answer(edits()[2], interests_answer('personal', [interest('i1', { label: 'Port cranes', direction: -1 })],
        { code: -1, reason: 'interests_changed', message: 'These interests changed while you were editing.', revision: 10 }));
    dialog.note_action('personal:interest:i1');
    assert.deepEqual(plain(edits().slice(2).map(request => request.data)), [
        { scope: 'personal', revision: '8', action: 'edit', interest_id: 'i1', strength: '3' },
        { scope: 'personal', revision: '10', action: 'edit', interest_id: 'i1', strength: '3' }]);
    assert.equal(state.editing.i1.label, 'Harbor cr');
});

test('Remove and Undo on a contribution go one request at a time: the row shows the latest choice at once, a choice made while one waits goes after its answer only when it differs from what the server then holds, and a page arriving while one waits keeps the choice', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: null, feeds: {}, presses: [] });
    const contributions = excluded => ({ code: 1, scope: 'team', next_cursor: null, feeds: {}, contributions: [contribution('41:9f0e1d', 'save', null, 5, excluded)] });
    page.answer(page.sent('/relevance/contributions')[0], contributions(false));
    const key = '41:9f0e1d:save';
    const saved = () => dialog.contribution_row('team', key).excluded;
    const removes = () => page.sent('/relevance/remove_contribution');
    const confirmed = (request, excluded) => page.answer(request, { code: 1, story_hash: '41:9f0e1d', kind: 'save', scope: 'team', excluded });

    // Remove, then Undo while the Remove waits: one request, and the row shows the Undo at once.
    dialog.change_contribution(key, false, 'team');
    dialog.change_contribution(key, true, 'team');
    assert.deepEqual([removes().length, saved()], [1, false]);
    // A page of What you taught that arrives meanwhile, already leaving it out, keeps the person's choice.
    dialog.load_list(rules.CONTRIBUTIONS, false, 'team');
    page.answer(page.sent('/relevance/contributions')[1], contributions(true));
    assert.equal(saved(), false);
    // The server left it out, so the Undo goes next.
    confirmed(removes()[0], true);
    assert.deepEqual(plain(removes().map(request => request.data)), [{ story_hash: '41:9f0e1d', kind: 'save', scope: 'team' },
        { story_hash: '41:9f0e1d', kind: 'save', scope: 'team', restore: '1' }]);
    confirmed(removes()[1], false);
    assert.deepEqual([removes().length, saved()], [2, false]);

    // Remove, Undo and Remove again before the first answer: the server confirms the latest, so nothing more goes.
    dialog.change_contribution(key, false, 'team');
    dialog.change_contribution(key, true, 'team');
    dialog.change_contribution(key, false, 'team');
    confirmed(removes()[2], true);
    assert.deepEqual([removes().length, saved()], [3, true]);

    // Undo, then Remove while it waits, and the Undo fails: the row is as the server holds it, and nothing is offered,
    // since the person no longer wants the Undo. An Undo that fails while it is still wanted offers Retry.
    dialog.change_contribution(key, true, 'team');
    dialog.change_contribution(key, false, 'team');
    page.fail(removes()[3]);
    assert.deepEqual([removes().length, saved(), dialog.notes['team:' + key]], [4, true, undefined]);
    dialog.change_contribution(key, true, 'team');
    page.fail(removes()[4]);
    assert.deepEqual([saved(), dialog.notes['team:' + key].action], [true, 'retry']);

    // With nothing waiting, a page shows what the server holds, as another session left it.
    dialog.load_list(rules.CONTRIBUTIONS, false, 'team');
    page.answer(page.sent('/relevance/contributions')[2], contributions(false));
    assert.equal(saved(), false);
});

test('answers asked before a reset don\'t land after it: each side\'s lists and header keep counting their requests through the reset', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({});
    const headers = () => page.sent('/relevance/profile');
    const interests = () => page.sent('/relevance/interests');
    // maya's header and interests, then the team's, are on their way when she resets her own side.
    dialog.switch_scope('team');
    dialog.switch_scope('personal');
    dialog.ask_reset();
    dialog.reset_state('personal').word = 'reset';
    dialog.confirm_reset();
    page.answer(page.sent('/relevance/reset')[0], { code: 1, scope: 'personal' });
    assert.deepEqual(plain([headers().map(request => request.data.scope), interests().map(request => request.data.scope)]),
        [['personal', 'team', 'personal'], ['personal', 'team', 'personal']]);

    page.answer(headers()[0], profile_answer('personal', { presses: 21 }));
    page.answer(interests()[0], interests_answer('personal', [interest('old')]));
    assert.deepEqual([dialog.profile('personal').loaded, dialog.list(rules.INTERESTS, 'personal').loaded], [false, false]);
    // The team's side wasn't reset, so its answers land.
    page.answer(headers()[1], profile_answer('team'));
    page.answer(interests()[1], interests_answer('team', [interest('t1')]));
    assert.deepEqual(plain([dialog.profile('team').loaded, dialog.list(rules.INTERESTS, 'team').rows.map(row => row.id)]), [true, ['t1']]);

    page.answer(headers()[2], profile_answer('personal', { learned: false, presses: 0 }));
    page.answer(interests()[2], interests_answer('personal', [interest('new')]));
    assert.deepEqual(plain([dialog.profile('personal').answer.presses, dialog.list(rules.INTERESTS, 'personal').rows.map(row => row.id)]), [0, ['new']]);
});

test('a page of What you taught asked before a change\'s answer shows what the answer confirmed, one asked after it wins, and a failed request leaves the stamp of the last answer, so with none any page wins', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    page.answer(page.sent('/relevance/history')[0], { code: 1, next_cursor: null, feeds: {}, presses: [] });
    const contributions = excluded => ({ code: 1, scope: 'team', next_cursor: null, feeds: {}, contributions: [contribution('41:9f0e1d', 'save', null, 5, excluded)] });
    const pages = () => page.sent('/relevance/contributions');
    page.answer(pages()[0], contributions(false));
    const key = '41:9f0e1d:save';
    const saved = () => dialog.contribution_row('team', key).excluded;
    const removes = () => page.sent('/relevance/remove_contribution');
    const reload = () => dialog.load_list(rules.CONTRIBUTIONS, false, 'team');

    // A page that arrives while the removal waits shows the removal.
    dialog.change_contribution(key, false, 'team');
    reload();
    page.answer(pages()[1], contributions(false));
    assert.equal(saved(), true);
    // A page asked before the removal's answer arrives after it, and after an Undo that failed: it still lists the
    // save as taught, and the row shows the removal the server confirmed.
    reload();
    page.answer(removes()[0], { code: 1, story_hash: '41:9f0e1d', kind: 'save', scope: 'team', excluded: true });
    dialog.change_contribution(key, true, 'team');
    page.fail(removes()[1]);
    page.answer(pages()[2], contributions(false));
    assert.equal(saved(), true);
    // A page asked after the answer is newer: the save was put back in another session.
    reload();
    page.answer(pages()[3], contributions(false));
    assert.equal(saved(), false);

    // A removal that fails with nothing confirmed for it since: a page asked before the failure is as new as anything
    // the dialog knows, and wins.
    dialog.change_contribution(key, false, 'team');
    reload();
    page.fail(removes()[2]);
    assert.equal(saved(), false);
    page.answer(pages()[4], contributions(true));
    assert.deepEqual([saved(), removes().length], [true, 3]);
});

test('a page of More and less asked before a press\'s answer shows what the answer confirmed, which a press that fails after it goes back to; one asked after the answer wins; one that arrives while the press waits shows the press', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'votes' });
    const presses = value => ({ code: 1, next_cursor: null, feeds: {}, presses: [press('627:a1b2c3', value, MAYA, 'maya', 2)] });
    const pages = () => page.sent('/relevance/history');
    page.answer(pages()[0], presses(1));
    const shown = () => dialog.press_row('personal', '627:a1b2c3').value;
    const feedback = () => page.sent('/relevance/feedback');
    const reload = () => dialog.load_list(rules.HISTORY, false, 'personal');

    dialog.press_from_list('627:a1b2c3', -1);
    reload();
    page.answer(pages()[1], presses(1));
    assert.equal(shown(), -1);
    // Asked before the Less is answered and arriving after it, the page still says More: the row says Less, and a
    // More that fails next goes back to Less.
    reload();
    page.answer(feedback()[0], { code: 1, value: -1 });
    page.answer(pages()[2], presses(1));
    assert.equal(shown(), -1);
    dialog.press_from_list('627:a1b2c3', 1);
    page.fail(feedback()[1]);
    assert.equal(shown(), -1);
    // A page asked after the answer is newer: More was pressed again in another session.
    reload();
    page.answer(pages()[3], presses(1));
    assert.equal(shown(), 1);
});

test('the person\'s own press count keeps a press saved while a page of their presses was on its way, and takes the count a page asked after it brings', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    const mine = (own_press_count, value) => ({ code: 1, scope: 'team', next_cursor: 'c1', press_count: 30, own_press_count, feeds: {},
        presses: [press('109:a', value, MAYA, 'maya', 1), press('109:b', -1, MAYA, 'maya', 2)] });
    const pages = () => page.sent('/relevance/history');
    page.answer(pages()[0], mine(7, 1));
    const yours = () => rules.taught_presses(dialog.list(rules.MINE, 'team'), MAYA, 'team');
    const reload = () => dialog.load_list(rules.MINE, false, 'team');

    // maya removes a press, and a page asked before its answer arrives after it, still counting it: 6 stand.
    dialog.remove_press('109:a', false);
    reload();
    page.answer(page.sent('/relevance/feedback')[0], { code: 1, value: 0 });
    page.answer(pages()[1], mine(7, 1));
    assert.deepEqual([yours().count, dialog.press_row('team', '109:a').value], [6, 0]);
    // A page asked after the answer counts it already.
    reload();
    page.answer(pages()[2], mine(6, 1));
    assert.equal(yours().count, 6);
});

test('the team\'s header asked before a removal\'s answer and arriving after the one asked once it was saved keeps the newer totals', () => {
    const page = learned_dialog(PRO, { team: true });
    const dialog = page.open({ tab: 'taught', scope: 'team' });
    const headers = () => page.sent('/relevance/profile');
    page.answer(headers()[0], profile_answer('team'));
    page.answer(page.sent('/relevance/contributions')[0], { code: 1, scope: 'team', next_cursor: null, feeds: {},
        contributions: [contribution('109:e51613', 'read', 180, 1)] });
    const sentence = () => rules.header(dialog.profile('team'), 'team', 'en', new Date(NOW)).title;

    dialog.change_contribution('109:e51613:read', false, 'team');
    dialog.load_profile('team');
    page.answer(page.sent('/relevance/remove_contribution')[0], { code: 1, excluded: true });
    page.answer(headers()[2], profile_answer('team', { totals: { stories_read: 411, saves_and_shares: 38, presses: 21, people: 5 } }));
    page.answer(headers()[1], profile_answer('team'));
    assert.equal(sentence(), 'Learned from 411 stories the team read, 38 saves and shares, and 21 presses.');
});
