const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');

// team_requests.test.js: the reader's team code on the jQuery the reader ships, loaded in a page just big enough for
// jQuery to start, so every request goes through jQuery's own $.ajax, the reader's request groups
// (jquery.ajaxmanager.3.js) and assetmodel.js make_request, and leaves as the query string or body the server would
// get. Each request waits until a test answers it, as the server or the network would, and the page's clock and
// timers move only when a test moves them.
function element(tag, page) {
    return {
        nodeType: 1, nodeName: String(tag).toUpperCase(), style: {}, childNodes: [], attributes: [], ownerDocument: page,
        get firstChild() { return this.childNodes[0] || null; },
        get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; },
        setAttribute(name, value) { this[name] = value; },
        getAttribute() { return null; },
        removeAttribute() {},
        appendChild(child) { this.childNodes.push(child); child.parentNode = this; return child; },
        removeChild(child) { this.childNodes = this.childNodes.filter(node => node !== child); return child; },
        getElementsByTagName: () => [],
        getElementsByClassName: () => [],
        querySelectorAll: () => [],
        cloneNode(deep) {
            const copy = Object.assign(element(tag, page), { checked: this.checked, value: this.value, type: this.type });
            if (deep) this.childNodes.forEach(child => copy.appendChild(child.cloneNode ? child.cloneNode(true) : child));
            return copy;
        },
        addEventListener() {},
        removeEventListener() {},
        contains: () => false,
    };
}

function reader_page() {
    const clock = { now: Date.UTC(2026, 10, 29, 18, 0, 0) };
    const timers = [];
    const requests = [];
    const page = {
        nodeType: 9, readyState: 'complete',
        addEventListener() {}, removeEventListener() {},
        getElementsByTagName: () => [], getElementById: () => null, querySelectorAll: () => [],
    };
    page.createElement = tag => element(tag, page);
    page.createDocumentFragment = () => element('#fragment', page);
    page.createTextNode = text => ({ nodeType: 3, nodeValue: text });
    page.documentElement = element('html', page);
    page.implementation = { createHTMLDocument() { const other = Object.create(page); other.body = element('body', other); return other; } };
    class PageDate extends Date {
        constructor(...args) { if (args.length) { super(...args); } else { super(clock.now); } }
        static now() { return clock.now; }
    }
    const window = {
        document: page,
        location: { href: 'https://localhost/', protocol: 'https:' },
        navigator: { userAgent: 'node' },
        Date: PageDate,
        setTimeout: (fn, ms) => timers.push({ fn, ms: ms || 0, done: false }),
        clearTimeout: id => { if (timers[id - 1]) timers[id - 1].done = true; },
        addEventListener() {},
        removeEventListener() {},
        console: { log() {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        Backbone: { Router: { extend: methods => methods } },
    };
    window.window = window;
    const context = vm.createContext(window);
    vm.runInContext(read('media/js/vendor/jquery-3.6.0.js'), context);
    vm.runInContext(read('media/js/vendor/jquery.json.js'), context);
    vm.runInContext(read('media/js/vendor/jquery.ajaxmanager.3.js'), context);
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/vendor/underscore.string.js'), context);
    const constructor = function () {};
    context.NEWSBLUR = {
        Models: new Proxy({}, { get: () => constructor }),
        Collections: new Proxy({}, { get: () => constructor }),
        Modal: function () {},
        SettingsDialog: {},
        Globals: { is_authenticated: true, debug: false, user_id: 24 },
        Preferences: { view_settings: {}, default_order: 'newest', default_read_filter: 'unread', markread_nextfeed: 'stay' },
        app: {},
        log() {},
    };
    for (const file of ['reader/reader_utils.js', 'common/team_read_status.js', 'common/assetmodel.js',
        'reader/reader.js', 'reader/reader_team.js']) {
        vm.runInContext(read('media/js/newsblur/' + file), context);
    }

    // team_requests.test.js: what leaves the page. The transport stands where the browser's XMLHttpRequest
    // does, after jQuery has built the request.
    const $ = context.jQuery;
    $.ajaxTransport('+*', options => {
        const request = { url: options.url, type: options.type, body: options.type == 'POST' ? options.data : null };
        request.query = new URL(options.url, 'https://localhost').searchParams;
        request.form = new URLSearchParams(request.body || '');
        return {
            send(headers, complete) {
                request.answer = (status, body, content_type) => complete(status, status == 200 ? 'success' : 'error',
                    { text: body }, 'Content-Type: ' + (content_type || 'application/json'));
                request.json = (body, status) => request.answer(status || 200, JSON.stringify(body));
                // team_requests.test.js: no connection at all, as XMLHttpRequest's onerror reports it.
                request.unreachable = () => complete(0, '');
                requests.push(request);
            },
            abort() { request.aborted = true; },
        };
    });

    const assets = Object.create(context.NEWSBLUR.AssetModel);
    assets.initialize();
    context.NEWSBLUR.assets = assets;
    const reader = Object.assign(Object.create(context.NEWSBLUR.Reader), {
        model: assets,
        flags: { river_view: false, social_view: false },
        cache: {},
        active_feed: null,
        active_folder: null,
        update_realtime_new_story_read_state() {},
    });
    context.NEWSBLUR.reader = reader;

    return {
        context, assets, reader, requests, clock,
        to: url => requests.filter(request => request.url.split('?')[0] == url),
        // team_requests.test.js: the page's timers of this many milliseconds, run as the browser would once
        // they are due.
        run_timers(ms) {
            timers.filter(timer => !timer.done && timer.ms == ms).forEach(timer => { timer.done = true; timer.fn(); });
        },
    };
}

// team_requests.test.js: a story list holding these stories, as models/stories.js holds them, with a story
// message from the server setting its read state as stories.js mark_read_pubsub and mark_unread_pubsub do, and as
// reader.js apply_story_read_status then sets it for every copy of the story, a briefing's among them.
function story_list(stories) {
    const models = stories.map(attributes => ({
        attributes,
        get: name => attributes[name],
        set(name, value) { attributes[name] = value; },
        score: () => 0,
    }));
    const by_hash = hash => models.find(story => story.get('story_hash') == hash);
    return {
        models,
        length: models.length,
        each: fn => models.forEach(fn),
        first: () => models[0],
        select: fn => models.filter(fn),
        any: fn => models.some(fn),
        mark_read_pubsub(hash) { if (by_hash(hash)) by_hash(hash).set('read_status', 1); },
        mark_unread_pubsub(hash) { if (by_hash(hash)) by_hash(hash).set('read_status', 0); },
        set_story_read_status(hash, read_status) { if (by_hash(hash)) by_hash(hash).set('read_status', read_status); },
        sync_briefing_read_status() {},
        state: () => Object.fromEntries(models.map(story => [story.get('story_hash'), story.get('read_status')])),
    };
}

// team_requests.test.js: devon on Harbor Dispatch, with one of the team's sites open by itself.
function team_site_open(fixture, feed_id, stories) {
    const { assets, reader } = fixture;
    assets.team_folders = [{ id: 1, path: ['Harbor Dispatch'], team_id: 1, role: 'manager' }];
    assets.team_sites = { 41: 'shared', 84: 'shared', 113: 'shared' };
    assets.stories = story_list(stories);
    assets.get_feed = id => ({ id, get: name => ({ num_subscribers: 5, fetched_once: true })[name], set() {} });
    reader.active_feed = feed_id;
    return assets.stories;
}

// team_requests.test.js: the server's unread stories of one site with include_timestamps, newest first, as many as
// apps/reader/models.py UserSubscription.story_hashes lists at most: Gizmodo has more unread stories than that.
function full_site_answer(feed_id, newest, listed) {
    listed = listed.slice();
    for (let index = 0; listed.length < 500; index++) listed.push([feed_id + ':other' + index, newest - index]);
    return listed.sort((a, b) => b[1] - a[1]);
}

test('a list following a teammate\'s bulk change takes the read state only of the stories the server\'s answer speaks for', () => {
    const fixture = reader_page();
    const newest = 1764400000;
    const answer = full_site_answer(41, newest, [['41:listed', newest - 10]]);
    const edge = answer[answer.length - 1][1];
    const stories = team_site_open(fixture, 41, [
        { story_hash: '41:fresh', story_feed_id: 41, story_timestamp: String(newest + 50), read_status: 0 },
        { story_hash: '41:listed', story_feed_id: 41, story_timestamp: String(newest - 10), read_status: 1 },
        { story_hash: '41:at-edge', story_feed_id: 41, story_timestamp: String(edge), read_status: 0 },
        { story_hash: '41:older', story_feed_id: 41, story_timestamp: String(edge - 3600), read_status: 0 },
    ]);

    // apps/team/reads.py: a teammate undid a mark of Gizmodo, which tells devon feed:41 and nothing per story.
    fixture.reader.handle_realtime_update('maya', 'feed:41');
    const [asked] = fixture.to('/reader/unread_story_hashes');
    assert.deepEqual(asked.query.getAll('feed_id'), ['41']);
    assert.equal(asked.query.get('include_timestamps'), 'true');
    assert.equal(asked.query.get('order'), 'newest');

    // The answer is full: the 500 newest unread stories, back to the edge. A story newer than the edge that it
    // doesn't list is read, and one it lists is unread. One older than everything listed, or of the edge's own
    // second, may be among the unread stories past the 500th, so it keeps its state.
    asked.json({ code: 1, unread_feed_story_hashes: { 41: answer } });
    assert.deepEqual(stories.state(), { '41:fresh': 1, '41:listed': 0, '41:at-edge': 0, '41:older': 0 });

    // A list that isn't full holds every unread story, so the same story leaves out of it is read.
    fixture.reader.handle_realtime_update('maya', 'feed:41');
    fixture.to('/reader/unread_story_hashes')[1].json({ code: 1, unread_feed_story_hashes: { 41: [['41:listed', newest - 10]] } });
    assert.deepEqual(stories.state(), { '41:fresh': 1, '41:listed': 0, '41:at-edge': 1, '41:older': 1 });
});

test('a list read oldest first asks for the oldest unread stories, so the stories it has loaded are the ones the answer covers', () => {
    const fixture = reader_page();
    fixture.context.NEWSBLUR.Preferences.view_settings['41'] = { o: 'oldest' };
    const oldest = 1764000000;
    const stories = team_site_open(fixture, 41, [
        { story_hash: '41:first', story_feed_id: 41, story_timestamp: String(oldest + 20), read_status: 1 },
        { story_hash: '41:second', story_feed_id: 41, story_timestamp: String(oldest + 30), read_status: 0 },
        { story_hash: '41:late', story_feed_id: 41, story_timestamp: String(oldest + 9000), read_status: 0 },
    ]);

    fixture.reader.handle_realtime_update('maya', 'feed:41');
    const [asked] = fixture.to('/reader/unread_story_hashes');
    assert.equal(asked.query.get('order'), 'oldest');
    // Oldest first, the edge is the newest story listed, and the answer speaks for the stories before it.
    const listed = [['41:first', oldest + 20]];
    for (let index = 1; index < 500; index++) listed.push(['41:filler' + index, oldest + 20 + index * 10]);
    asked.json({ code: 1, unread_feed_story_hashes: { 41: listed } });
    assert.deepEqual(stories.state(), { '41:first': 0, '41:second': 1, '41:late': 0 });
});

test('a bulk change heard right after a teammate\'s single read of the same site is followed, and a single read alone asks for nothing', () => {
    const fixture = reader_page();
    team_site_open(fixture, 84, [{ story_hash: '84:a1', story_feed_id: 84, story_timestamp: '1764400000', read_status: 0 }]);
    const { reader } = fixture;
    const asked = () => fixture.to('/reader/unread_story_hashes').length;
    const heard = messages => messages.forEach(message => { reader.handle_realtime_update('jordan', message); fixture.clock.now += 40; });

    // apps/reader/views.py mark_story_hashes_as_read: jordan reads two stories, and devon hears each story, then the
    // site once. The list follows story by story and asks for nothing.
    heard(['story:read:84:a1', 'story:read:84:b2', 'feed:84']);
    assert.equal(asked(), 0);

    // apps/team/reads.py publish_sites_changed: maya marks the site read a moment later. Only feed:84 says so.
    heard(['feed:84']);
    assert.equal(asked(), 1);
    // A change of several sites, heard just after a single read of one of them, is never that read's.
    heard(['story:read:84:c3', 'refresh:84,113']);
    assert.equal(asked(), 2);
    heard(['feed:84']);
    assert.equal(asked(), 2);

    // maya's mark is heard between jordan's story and jordan's feed:, so jordan's feed: is the one followed.
    heard(['story:read:84:d4', 'feed:84', 'feed:84']);
    assert.equal(asked(), 3);

    // apps/reader/views.py mark_story_hash_as_unread sends feed: before story:unread, and that feed: is followed as
    // it always has been. A bulk change right after it is followed too.
    heard(['feed:84', 'story:unread:84:a1']);
    assert.equal(asked(), 4);
    heard(['feed:84']);
    assert.equal(asked(), 5);

    // A story message whose feed: never came pairs with nothing once its moment has passed.
    heard(['story:read:84:e5']);
    fixture.clock.now += 5000;
    heard(['feed:84']);
    assert.equal(asked(), 6);
});

// team_requests.test.js: maya's notice after marking City Hall read, with its Undo, and the team dialog's Activity
// tab, each with the drawing replaced by a record of the state drawn.
function undo_controls(fixture) {
    const { context, assets, reader } = fixture;
    assets.team_root = () => ({ team_id: 1, role: 'owner', members: [] });
    assets.stories = story_list([]);
    reader.draw_team_mark_notice = () => {};
    reader.team_mark_notice = context.NEWSBLUR.team_read_status.mark_notice({ code: 1, team_undo_id: 7, teammates: 4 },
        { kind: 'read', scope: 'all', title: 'City Hall', reach: 4, sees_activity: true });
    const statuses = [];
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        model: assets,
        team: { id: 1, name: 'Harbor Dispatch', role: 'owner', members: [] },
        busy: {}, errors: {}, activity: {}, pending: {}, drafts: {},
        confirming: 'undo:7',
        render() {},
        set_status(status) { statuses.push(status); },
        load_activity() {},
    });
    return { notice: () => reader.team_mark_notice, dialog, statuses };
}

const RETRY_TEXT = 'That didn\'t go through. Check your connection and try again.';

// team_requests.test.js: each way an Undo request can fail for good, as the request it is answered with.
const FAILURES = {
    'a server error page': request => request.answer(500, '<html><h1>Server Error (500)</h1></html>', 'text/html'),
    'a server error in JSON': request => request.answer(500, JSON.stringify({ result: 'error', text: 'boom' })),
    'a proxy with nothing behind it': request => request.answer(502, '', 'text/html'),
    'no connection': request => request.unreachable(),
    'a page that is not the server\'s answer': request => request.answer(200, '<html>Sign in</html>', 'text/html'),
    'an empty answer': request => request.answer(200, 'null'),
    'an answer saying the session is gone': request => request.json({ code: 1, authenticated: false }),
};

test('an Undo that fails, however it fails, leaves Undoing for Try again in the notice and in the Activity tab', () => {
    const failures = Object.assign({}, FAILURES, {
        'a timeout': (request, fixture) => fixture.run_timers(15000),
        'an abort': (request, fixture) => fixture.assets.ajax.rapid.abort(),
    });
    for (const [failure, fail] of Object.entries(failures)) {
        const fixture = reader_page();
        const { notice, dialog, statuses } = undo_controls(fixture);

        fixture.reader.undo_team_mark_read();
        assert.equal(notice().undoing, true, failure);
        const [sent] = fixture.to('/team/undo_mark_read');
        assert.equal(sent.form.get('undo_id'), '7', failure);
        fail(sent, fixture);
        assert.equal(notice().undoing, false, failure);
        assert.deepEqual({ retry: notice().result.retry, text: notice().result.text }, { retry: true, text: RETRY_TEXT }, failure);

        dialog.undo_mark_read(7);
        const activity_undo = fixture.to('/team/undo_mark_read')[1];
        fail(activity_undo, fixture);
        assert.equal(dialog.busy['undo:7'], undefined, failure);
        assert.equal(dialog.errors['undo:7'], RETRY_TEXT, failure);
        assert.equal(statuses[statuses.length - 1], 'error', failure);
        assert.equal(dialog.confirming, null, failure);
    }
});

test('an Undo the server refuses shows its reason, one it makes says so, and Undo never waits behind the reader\'s other requests', () => {
    const fixture = reader_page();
    const { notice, dialog, statuses } = undo_controls(fixture);

    // A feed list refresh is still out when Undo is pressed. Undo goes out anyway.
    fixture.assets.make_request('/reader/refresh_feeds', {}, () => {});
    fixture.reader.undo_team_mark_read();
    assert.equal(fixture.to('/team/undo_mark_read').length, 1);
    const refused = fixture.to('/team/undo_mark_read')[0];
    refused.json({ code: -1, reason: 'already_undone', message: 'That change was already undone.' });
    assert.deepEqual({ retry: notice().result.retry, text: notice().result.text }, { retry: false, text: 'That change was already undone.' });

    dialog.undo_mark_read(7);
    fixture.to('/team/undo_mark_read')[1].json({ code: -1, reason: 'already_undone', message: 'That change was already undone.' });
    assert.equal(dialog.errors['undo:7'], 'That change was already undone.');

    // apps/team/views.py undo_mark_read: the sites were put back.
    fixture.reader.team_mark_notice.result = null;
    fixture.reader.undo_team_mark_read();
    fixture.to('/team/undo_mark_read')[2].json({ code: 1, restored_feed_ids: [], unchanged_feed_ids: [] });
    assert.equal(notice().result.ok, true);
    dialog.undo_mark_read(7);
    fixture.to('/team/undo_mark_read')[3].json({ code: 1, restored_feed_ids: [], unchanged_feed_ids: [] });
    assert.equal(statuses[statuses.length - 1], 'saved');
    assert.equal(dialog.errors['undo:7'], undefined);
});

test('a mark as read names a direction in its request only when the mark has one', () => {
    const fixture = reader_page();
    const { assets, reader } = fixture;
    const newest_story = 1764400000;
    assets.stories = story_list([{ story_hash: '84:a1', story_feed_id: 84, story_timestamp: String(newest_story), read_status: 0 }]);
    assets.get_feed = () => null;
    reader.active_feed = 84;
    // reader.js mark_feeds_as_read: with the real time connection up, the server's messages bring the counts.
    reader.socket = { connected: true };
    const now = Math.round(fixture.clock.now / 1000);
    const body = () => {
        const sent = fixture.to('/reader/mark_feed_as_read');
        const request = sent[sent.length - 1];
        request.json({ code: 1 });
        return [...request.form.entries()];
    };

    // views/feed_title_view.js and the feed list's menu mark a site read with no days and no direction, as main
    // marks it with neither given. The cutoff is the newest story loaded (reader.js mark_feeds_as_read).
    reader.mark_feed_as_read(84, null, null, {});
    assert.deepEqual(body(), [['feed_id', '84'], ['cutoff_timestamp', String(newest_story)]]);
    // views/feed_title_view.js: stories of the last day only.
    reader.mark_feed_as_read(84, 1, null, {});
    assert.deepEqual(body(), [['feed_id', '84'], ['cutoff_timestamp', String(now - 86400)]]);
    // The story menu's newer and older marks.
    reader.mark_feed_as_read(84, newest_story, 'newer', {});
    assert.deepEqual(body(), [['feed_id', '84'], ['cutoff_timestamp', String(newest_story)], ['direction', 'newer']]);
    reader.mark_feed_as_read(84, newest_story, 'older', {});
    assert.deepEqual(body(), [['feed_id', '84'], ['cutoff_timestamp', String(newest_story)], ['direction', 'older']]);
    // The feed list's menu on the open folder.
    const city_hall = { feed_ids_in_folder: () => [84, 113], get: () => 'City Hall' };
    Object.assign(reader, { active_feed: 'river:City Hall', active_folder: city_hall });
    reader.flags.river_view = true;
    reader.mark_folder_as_read(city_hall, null, null, {});
    assert.deepEqual(body(), [['feed_id', '84'], ['feed_id', '113'], ['cutoff_timestamp', String(newest_story)]]);
});
