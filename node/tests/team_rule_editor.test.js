const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// team_rule_editor.test.js: the rule editor in a team folder's settings and a site's (reader_team.js
// make_folder_notify_group), on the underscore the reader ships, with gettext's English. A dialog here is the
// dialog's prototype with its drawing and requests replaced, so a test decides when each request is answered.
function editor_context(user_id) {
    const context = {
        NEWSBLUR: {
            Modal: function () {}, Globals: { user_id: user_id }, Preferences: {},
            utils: { interpolate_nodes: message => [message] },
            Views: { FeedNotificationView: { frequency_options: () => [], frequency_note: () => '' } },
        },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        document: { documentElement: { lang: 'en' } },
        JSON: JSON,
    };
    context.$ = Object.assign(() => ({ scrollTop: () => 0, length: 0 }), { make: () => ({ attr() { return this; }, text() { return this; } }), favicon_el: () => null });
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

// team_rule_editor.test.js: the folder listing apps/team/folders.py sends for Harbor Dispatch. Courts holds MetaFilter,
// which Competitors holds too, and Balloon Juice, which only Courts holds. Labor sits inside Port and Shipping.
function folder_listing(changes) {
    const everyone = 'everyone';
    const folder = (id, parent_id, title, fields) => Object.assign({
        id: id, parent_id: parent_id, title: title, path: parent_id === null ? [] : [title], icon: null, audience: everyone,
        effective_audience: everyone, assignees: [], sites: [],
    }, fields);
    const result = {
        team_id: 1,
        can_edit: true,
        members: [
            { user_id: 23, username: 'maya', photo_url: null, role: 'owner' },
            { user_id: 24, username: 'devon', photo_url: null, role: 'manager' },
            { user_id: 25, username: 'priya', photo_url: null, role: 'member' },
            { user_id: 27, username: 'noor', photo_url: null, role: 'member' },
        ],
        folders: [
            folder(1, null, 'Harbor Dispatch'),
            folder(2, 1, 'City Hall', { assignees: [23, 24], sites: [{ feed_id: 84, feed_title: 'MakeUseOf', also_in: [] }] }),
            folder(3, 1, 'Courts', { assignees: [25], sites: [{ feed_id: 74, feed_title: 'MetaFilter', also_in: [8] }, { feed_id: 69, feed_title: 'Balloon Juice', also_in: [] }] }),
            folder(4, 1, 'Port and Shipping', { sites: [{ feed_id: 48, feed_title: 'Ars Technica', also_in: [] }] }),
            folder(5, 4, 'Labor', { path: ['Port and Shipping', 'Labor'], sites: [{ feed_id: 41, feed_title: 'The Verge', also_in: [] }] }),
            folder(8, 1, 'Competitors', { audience: [23, 24], effective_audience: [23, 24], sites: [{ feed_id: 74, feed_title: 'MetaFilter', also_in: [3] }] }),
        ],
    };
    if (changes) changes(result);
    return result;
}

// team_rule_editor.test.js: GET /team/notifications as apps/team/views.py notifications answers: Courts tells phones
// and browsers of Focus stories, City Hall is required by maya and sends phones an hourly summary, Port and Shipping
// sends browsers every 6 hours.
function rules_listing(changes) {
    const rule = (rule_id, place, fields) => Object.assign({
        rule_id: rule_id, place: place, trigger: 'every', audience: 'everyone', user_ids: [], phone: false, browser: false,
        email: false, frequency: 'immediately', required: false, required_by: null, required_date: null,
        set_by: { user_id: 23, username: 'maya' }, set_date: '2026-11-28T17:20:00Z', changed_by: null, changed_date: null,
        channel_ids: [], reaches_you: true, choice: null,
    }, fields);
    const folder = (folder_id, title) => ({ kind: 'folder', folder_id: folder_id, folder_path: [title] });
    const answer = {
        code: 1,
        rules: [
            rule(1, folder(3, 'Courts'), { trigger: 'focus', phone: true, browser: true }),
            rule(2, folder(2, 'City Hall'), { phone: true, frequency: 'hour_1', required: true, required_by: { user_id: 23, username: 'maya' }, required_date: '2026-11-28T17:20:00Z' }),
            rule(3, folder(4, 'Port and Shipping'), { browser: true, frequency: 'hour_6' }),
        ],
        limits: {},
    };
    if (changes) changes(answer, rule);
    return answer;
}

// team_rule_editor.test.js: the checkup: noor turned Courts off and priya dropped phone from it; nobody made a choice
// on Port and Shipping's rule.
function checkup() {
    const ok = { state: 'ok', reason: null, as_of: null };
    const reached = (dropped) => ({ cell: 'reached', state: 'ok', channels: { browser: ok }, dropped: dropped || [] });
    const person = (user_id, username, cells) => ({ user_id: user_id, username: username, channels: {}, cells: cells });
    return {
        code: 1,
        rules: rules_listing().rules.map(rule => ({ rule_id: rule.rule_id, place: rule.place, trigger: rule.trigger, audience: rule.audience, required: rule.required })),
        people: [
            person(23, 'maya', { 1: reached(), 2: reached(), 3: reached() }),
            person(25, 'priya', { 1: reached(['phone']), 2: reached(), 3: reached() }),
            person(27, 'noor', { 1: { cell: 'turned_off' }, 2: reached(), 3: reached() }),
        ],
    };
}

function editor(options) {
    options = options || {};
    const user_id = options.user_id || 23;
    const context = editor_context(user_id);
    const sent = [];
    const folder_sent = [];
    const reads = { listing: [], checkup: [], estimate: [] };
    const role = { 23: 'owner', 24: 'manager', 25: 'member', 27: 'member' }[user_id];
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: { id: 1, name: 'Harbor Dispatch', status: 'active', role: role },
        folders: { listing: folder_listing(options.folders), loading: false, again: false, error: null, stale: false },
        notify: { listing: rules_listing(options.rules), checkup: checkup(), loading: false, again: false, error: null, checkup_error: null, paused: null, as_of: null },
        notify_view: { layout: 'folders', detail: null },
        notify_estimates: {}, notify_made_optional: {}, rule_drafts: {}, rule_error_row: {},
        team_channels: { listing: null, loading: false, again: false, unavailable: false, error: null },
        channel_view: { sheet: null, editing: null, tests: {}, folder_pending: {}, landing_sentence: null },
        folder_view: { folder_id: options.folder_id || 3, from: 'list' },
        active_tab: 'folders',
        busy: {}, errors: {}, drafts: {}, pending: {}, activity: {}, confirming: null,
        render() {},
        set_status() {},
        close() {},
        model: {
            team_action: (action, params, success, failure) => sent.push({ action, params: plain(params), success, failure }),
            team_folder_action: (action, params, success, failure) => folder_sent.push({ action, params: plain(params), success, failure }),
            fetch_team() {},
            fetch_team_folders() {},
            fetch_team_notifications: (team_id, success, failure) => reads.listing.push({ success, failure }),
            fetch_team_notifications_checkup: (team_id, success, failure) => reads.checkup.push({ success, failure }),
            fetch_team_notification_estimate: (params, success, failure) => reads.estimate.push({ params: plain(params), success, failure }),
        },
    });
    const place = () => dialog.open_rule_place();
    return { context, dialog, sent, folder_sent, reads, place };
}

// team_rule_editor.test.js: a stand in for $.make keeping each element's attributes, text and children, so a test
// reads what the story list draws.
function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [], own: '' };
    const take = value => {
        if (typeof value == 'string') node.own = value;
        else if (Array.isArray(value)) value.forEach(kid => { if (kid) node.kids.push(kid); });
        else if (value && value.tag) node.kids.push(value);
        else if (value) Object.assign(node.attrs, value);
    };
    take(attributes);
    if (children !== undefined) take(children);
    node.text = value => {
        if (value === undefined) return [node.own].concat(node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text()))).join(' ');
        node.own = String(value);
        return node;
    };
    node.attr = () => node;
    node.append = kid => { node.kids.push(kid); return node; };
    node.empty = () => { node.kids = []; node.own = ''; return node; };
    return node;
}

// team_rule_editor.test.js: the page around the dialog: the reader's own common/assetmodel.js, whose make_request is
// recorded instead of sent, its feed list's team folders as apps/reader/views.py _team_folder_keys gives them, its
// sites, each a Backbone model's get, set and unset that records what it was told, and the story list
// (views/story_titles_view.js). The dialog then saves through the page's own assets.
const FEED_LIST_FOLDERS = {
    'Harbor Dispatch': {
        id: 1, root: true, path: ['Harbor Dispatch'], read_mode: 'shared', can_edit: true, team_id: 1, team_name: 'Harbor Dispatch',
        members: [{ user_id: 23, username: 'maya' }, { user_id: 25, username: 'priya' }, { user_id: 27, username: 'noor' }],
    },
    'Harbor Dispatch - City Hall': { id: 2, path: ['Harbor Dispatch', 'City Hall'], read_mode: 'shared' },
    'Harbor Dispatch - Courts': { id: 3, path: ['Harbor Dispatch', 'Courts'], read_mode: 'shared' },
    'Harbor Dispatch - Port and Shipping': { id: 4, path: ['Harbor Dispatch', 'Port and Shipping'], read_mode: 'shared' },
    'Harbor Dispatch - Port and Shipping - Labor': { id: 5, path: ['Harbor Dispatch', 'Port and Shipping', 'Labor'], read_mode: 'shared' },
};

function page(dialog, context, sites, team_folders) {
    context.Backbone = { Router: { extend: methods => methods }, View: { extend: methods => ({ prototype: methods }) } };
    vm.runInNewContext(read('media/js/newsblur/common/team_feed_list.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInNewContext(read('media/js/newsblur/views/story_titles_view.js'), context);
    context.$.make = element;
    const requests = [];
    const site = (id, attributes) => {
        const feed = { id: id, attributes: Object.assign({}, attributes), told: [] };
        feed.get = key => feed.attributes[key];
        feed.set = values => { Object.assign(feed.attributes, values); feed.told.push(Object.keys(values)); };
        feed.unset = key => { delete feed.attributes[key]; feed.told.push(['-' + key]); };
        return feed;
    };
    const feeds = (sites || []).map(each => site(each[0], each[1]));
    const heard = [];
    const assets = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        make_request: (url, data, success, failure) => requests.push({ url, data: plain(data), success, failure }),
        feeds: { each: fn => feeds.forEach(fn) },
        // The bind and trigger of Backbone.Events, which the reader's AssetModel has as a Backbone.Router.
        bind: (name, callback, view) => heard.push({ name, callback, view }),
        trigger: name => heard.filter(each => each.name == name).forEach(each => each.callback.call(each.view)),
    });
    assets.set_team_folders({ team_folders: team_folders === undefined ? FEED_LIST_FOLDERS : team_folders });
    context.NEWSBLUR.assets = assets;
    dialog.model = assets;
    const team = assets.team_root();
    const prototype = context.NEWSBLUR.Views.StoryTitlesView.prototype;
    const banner = flat_path => {
        const slot = Object.create(prototype).team_notify_slot({ kind: 'folder', entry: assets.team_folders[flat_path], team: team });
        return () => slot.text().replace(/\s+/g, ' ').trim();
    };
    // The reader's own story list, set up by its initialize, whose $el finds the banner's slot while it is on screen.
    const story_list = () => {
        const view = Object.assign(Object.create(prototype), { options: { $story_titles: { scroll() {} } }, collection: { bind() {} }, on_screen: null });
        view.initialize();
        view.$el = { find: () => view.on_screen || { length: 0 } };
        return view;
    };
    return { assets, requests, feeds, banner, story_list, asked: () => requests.filter(each => /^\/team\/notifications(\/checkup)?$/.test(each.url)).length };
}

test('a change to a rule sends its place and only the field changed, so a teammate\'s change to another field stays', () => {
    const { dialog, sent, place } = editor({ folder_id: 3 });

    dialog.pick_rule_frequency(place(), 'hour_1');
    assert.deepEqual([sent[0].action, sent[0].params], ['notifications/rule', { team_id: 1, folder_id: 3, frequency: 'hour_1' }]);

    // A site's rule is sent by its feed id, and making it sends what it sends (contract section 8).
    dialog.folder_view.site_id = 69;
    dialog.pick_rule_trigger(place(), 'every');
    assert.deepEqual(sent[1].params, { team_id: 1, feed_id: 69, trigger: 'every' });
});

test('a refused change shows the saved value again, with the server\'s words under the row that sent it', () => {
    const { dialog, sent, place } = editor({ folder_id: 3 });

    dialog.pick_rule_frequency(place(), 'hour_6');
    assert.equal(dialog.shown_place_rule(place()).frequency, 'hour_6');
    sent[0].success({ code: -1, reason: 'not_allowed', message: 'Your role on this team can\'t do that.' });

    assert.equal(dialog.shown_place_rule(place()).frequency, 'immediately');
    assert.equal(dialog.errors['rule:folder:3'], 'Your role on this team can\'t do that.');
    assert.equal(dialog.rule_error_row['folder:3'], 'frequency');
});

test('Chosen teammates waits for its first teammate, who goes with it, and the last one chosen is never cleared', () => {
    const { dialog, sent, place } = editor({ folder_id: 3 });

    dialog.pick_rule_audience(place(), 'chosen');
    assert.equal(sent.length, 0);
    assert.deepEqual([dialog.shown_place_rule(place()).audience, plain(dialog.shown_place_rule(place()).user_ids)], ['chosen', []]);
    dialog.toggle_rule_person(place(), 25);
    assert.deepEqual(sent[0].params, { team_id: 1, folder_id: 3, audience: 'chosen', user_ids: [25] });
    sent[0].success(rules_listing(answer => Object.assign(answer.rules[0], { audience: 'chosen', user_ids: [25] })));

    // The last one chosen stays: chosen with nobody is never sent.
    dialog.toggle_rule_person(place(), 25);
    assert.equal(sent.length, 1);
    assert.equal(dialog.errors['rule:folder:3'], 'Keep at least one teammate chosen, or pick who gets them another way.');
});

test('Off and "Same as" remove a rule at once when nothing would be lost, and ask first when it is required or teammates made choices on it', () => {
    const { dialog, sent, place } = editor({ folder_id: 4 });

    // Port and Shipping: nobody turned it off or dropped a channel.
    dialog.pick_rule_trigger(place(), 'off');
    assert.deepEqual([sent[0].action, sent[0].params], ['notifications/rule/delete', { team_id: 1, rule_id: 3 }]);

    // Courts: noor turned it off and priya dropped phone.
    dialog.folder_view = { folder_id: 3, from: 'list' };
    dialog.pick_rule_trigger(place(), 'off');
    assert.deepEqual([sent.length, dialog.confirming], [1, 'rule_remove:folder:3']);

    // City Hall is required.
    dialog.confirming = null;
    dialog.folder_view = { folder_id: 2, from: 'list' };
    dialog.pick_rule_trigger(place(), 'off');
    assert.deepEqual([sent.length, dialog.confirming], [1, 'rule_remove:folder:2']);
});

test('Esc steps back from a site\'s notifications to its folder\'s settings with the keyboard on the site\'s bell, then to the list', () => {
    const { dialog } = editor();
    dialog.open_folder(3, 'list', 0);
    dialog.open_site_rule(74);
    assert.equal(dialog.open_rule_place().key, 'site:74');

    dialog.step_back();
    assert.deepEqual([dialog.folder_view.folder_id, dialog.folder_view.site_id, dialog.focus_after_render], [3, undefined, 'site-bell:74']);
    assert.equal(dialog.open_rule_place().key, 'folder:3');

    dialog.step_back();
    assert.equal(dialog.folder_view, null);
});

test('a site\'s own rule leaves the page when this dialog takes the site out of the last team folder holding it, and stays while another holds it', () => {
    const { dialog, folder_sent, reads } = editor({
        folder_id: 3,
        rules: (answer, rule) => answer.rules.push(
            rule(4, { kind: 'site', feed_id: 69, feed_title: 'Balloon Juice', folder_ids: [3] }),
            rule(5, { kind: 'site', feed_id: 74, feed_title: 'MetaFilter', folder_ids: [3, 8] })),
    });
    const courts = dialog.listed_folder(3);
    dialog.folder_view.site_id = 69;
    const site_rule = feed_id => dialog.notify.listing.rules.find(rule => rule.place.feed_id === feed_id);

    dialog.remove_folder_site(courts, 69);
    folder_sent[0].success(folder_listing(result => { result.folders[2].sites = result.folders[2].sites.filter(site => site.feed_id != 69); }));
    assert.equal(site_rule(69), undefined);
    assert.equal(dialog.folder_view.site_id, undefined);
    assert.equal(reads.listing.length, 1);

    dialog.remove_folder_site(dialog.listed_folder(3), 74);
    folder_sent[1].success(folder_listing(result => {
        result.folders[2].sites = [];
        result.folders[5].sites[0].also_in = [];
    }));
    assert.equal(site_rule(74).rule_id, 5);
});

test('the estimate is asked once for what the rule shows, one request at a time, and never for Off or "Same as"', () => {
    const { dialog, reads, place } = editor({ folder_id: 3 });

    dialog.want_rule_estimate();
    dialog.want_rule_estimate();
    assert.deepEqual(plain(reads.estimate.map(read => read.params)), [{ team_id: 1, trigger: 'focus', frequency: 'immediately', folder_id: 3 }]);

    // A change shows at once; its count is asked for once the one out is answered.
    dialog.pick_rule_frequency(place(), 'hour_1');
    dialog.want_rule_estimate();
    assert.equal(reads.estimate.length, 1);
    reads.estimate[0].success({ code: 1, per_day: 1.4, days: 30, site_count: 2 });
    dialog.want_rule_estimate();
    dialog.want_rule_estimate();
    assert.deepEqual(plain(reads.estimate.map(read => read.params.frequency)), ['immediately', 'hour_1']);

    // Labor has no rule of its own, so it shows "Same as Port and Shipping"; Competitors has none and shows Off.
    dialog.folder_view = { folder_id: 5, from: 'list' };
    dialog.want_rule_estimate();
    dialog.folder_view = { folder_id: 8, from: 'list' };
    dialog.want_rule_estimate();
    assert.equal(reads.estimate.length, 2);
});

test('a member makes a required rule optional, and the page that did says so, with who had made it required', () => {
    const { context, dialog, sent, place } = editor({ user_id: 25, folder_id: 2, folders: result => { result.can_edit = false; } });

    dialog.pick_rule_required(place(), 'optional');
    assert.deepEqual(sent[0].params, { team_id: 1, folder_id: 2, required: false });
    // apps/team/views.py notification_rule answers with the listing: the rule optional, its required_by cleared.
    sent[0].success(Object.assign(rules_listing(answer => Object.assign(answer.rules[1], {
        required: false, required_by: null, required_date: null, changed_by: { user_id: 25, username: 'priya' }, changed_date: '2026-11-29T10:00:00Z',
    })), { rule_id: 2 }));

    // reader_team.js make_rule_provenance draws these lines. The change that made it optional is the note, so its
    // "Changed by" line is left out.
    const fmt = { day: () => 'November 28', time: () => '9:20 AM' };
    const said = () => {
        const rule = dialog.place_rule(place());
        dialog.make_rule_provenance(rule);
        const lines = context.NEWSBLUR.team_notifications.provenance(rule, new Date('2026-12-03T18:00:00Z'), fmt, dialog.notify_made_optional[rule.rule_id]);
        return plain(lines.map(line => [line.message, line.values.username || null]));
    };
    assert.deepEqual(said(), [
        ['Set by %(username)s on %(date)s.', 'maya'],
        ['Made optional by you just now.', null],
        ['%(username)s had made it required on %(date)s.', 'maya'],
    ]);

    // devon changes it later: the ordinary line is back and the note goes.
    dialog.take_notify_listing(rules_listing(answer => Object.assign(answer.rules[1], {
        required: false, required_by: null, required_date: null, frequency: 'hour_6',
        changed_by: { user_id: 24, username: 'devon' }, changed_date: '2026-11-29T11:00:00Z',
    })));
    assert.deepEqual(said(), [
        ['Set by %(username)s on %(date)s.', 'maya'],
        ['Changed by %(username)s on %(date)s.', 'devon'],
    ]);
    assert.equal(dialog.notify_made_optional[2], undefined);
});

test('removing a rule says how many teammates stop getting it, never counting one who turned it off, and that nothing changes when nobody gets it', () => {
    const { dialog, place } = editor({ folder_id: 3 });
    dialog.make_confirm = children => children;
    dialog.make_text = (class_name, text) => text;
    const said = () => dialog.make_rule_remove_confirm(place(), dialog.place_rule(place()), null)[1];

    // Courts: maya and priya get it; noor turned it off.
    assert.equal(said(), '2 teammates stop getting them. Everyone\'s own notifications stay as they are.');
    dialog.notify.checkup.people.forEach(person => { person.cells[1] = { cell: 'turned_off' }; });
    assert.equal(said(), 'No teammate gets them now, so nothing changes for anyone.');
});

test('a rule change lays the answer\'s notifications_by_feed on the feed list\'s sites: a site it leaves out loses its notification fields, and a site whose fields stay hears nothing', () => {
    const { dialog, place, context } = editor({ folder_id: 3 });
    const courts_rule = { rule_id: 1, place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] }, trigger: 'focus', frequency: 'immediately',
        channels: ['phone', 'browser'], dropped: [], off: false, required: false, set_by: { user_id: 23, username: 'maya' }, changed_by: null, required_by: null };
    const own = { notification_types: ['email'], notification_filter: 'unread', notification_frequency: 'immediately' };
    const { requests, feeds } = page(dialog, context, [
        // Balloon Juice and MetaFilter in Courts, as the feed list gave them before; Slate Magazine is maya's own setting.
        [69, { feed_title: 'Balloon Juice', notification_types: ['web', 'ios', 'android'], notification_filter: 'focus', notification_frequency: 'immediately', team_notifications: [courts_rule], notification_own: null }],
        [74, { feed_title: 'MetaFilter', notification_types: ['web', 'ios', 'android'], notification_filter: 'focus', notification_frequency: 'immediately', team_notifications: [courts_rule], notification_own: null }],
        [103, Object.assign({ feed_title: 'Slate Magazine' }, own)],
        [41, { feed_title: 'The Verge' }],
    ]);

    // maya takes phone and browser off Courts. apps/team/notify_feedlist.py feed_notifications answers with maya's
    // whole map: Courts' sites send maya nothing now, so they carry only the rule and maya's own setting; MetaFilter
    // now has a site rule of its own that leaves maya out, so it is in no part of the map; Slate Magazine is as it was.
    dialog.pick_rule_trigger(place(), 'every');
    const sent = requests.find(each => each.url == '/team/notifications/rule');
    const now_courts = Object.assign({}, courts_rule, { trigger: 'every', channels: [] });
    sent.success(Object.assign(rules_listing(), { rule_id: 1, notifications_by_feed: {
        69: { team_notifications: [now_courts], notification_own: null },
        103: own,
    } }));

    const fields = feed => plain(Object.keys(feed.attributes).filter(key => key != 'feed_title').sort());
    assert.deepEqual(fields(feeds[0]), ['notification_own', 'team_notifications']);
    assert.equal(feeds[0].get('team_notifications')[0].trigger, 'every');
    assert.deepEqual(fields(feeds[1]), []);
    assert.deepEqual([feeds[2].told, feeds[3].told], [[], []]);
});

test('a team folder\'s banner asks for the team\'s rules once and keeps them for the next team folder, asks again after this page changes a rule, and a page on no team asks nothing', () => {
    const { dialog, place, context } = editor({ folder_id: 3 });
    const { requests, banner, asked } = page(dialog, context, []);

    // The first team folder's banner draws without the line, and asks for the rules and their checkup once.
    const courts = banner('Harbor Dispatch - Courts');
    assert.deepEqual([courts(), asked()], ['', 2]);
    requests[0].success(rules_listing());
    requests[1].success(Object.assign(checkup(), { code: 1 }));
    assert.equal(courts(), 'Team notifications: only Focus stories, as they come. For everyone who gets Courts. Reaching 2 of 2 teammates. Checkup');

    // Labor, inside Port and Shipping, draws its line at once from what is kept.
    assert.equal(banner('Harbor Dispatch - Port and Shipping - Labor')(), 'Team notifications: every new story, in a summary every 6 hours. ' +
        'For everyone who gets Labor. It is the rule of Port and Shipping. Reaching 3 of 3 teammates. Checkup');
    assert.equal(asked(), 2);

    // This page changes Courts' rule: the next banner asks again.
    dialog.pick_rule_frequency(place(), 'hour_1');
    requests.find(each => each.url == '/team/notifications/rule').success(Object.assign(rules_listing(), { rule_id: 1, notifications_by_feed: {} }));
    const after_save = asked();
    banner('Harbor Dispatch - City Hall');
    assert.equal(asked(), after_save + 2);

    // On no team the story list draws no banner and asks nothing.
    const lone = editor({ folder_id: 3 });
    const nobody = page(lone.dialog, lone.context, [], null);
    const view = Object.assign(Object.create(lone.context.NEWSBLUR.Views.StoryTitlesView.prototype), { options: {}, $el: { prepend() {} } });
    lone.context.NEWSBLUR.reader = { flags: { river_view: true }, active_folder: { team_folder: () => null } };
    view.render_team_banner();
    assert.equal(nobody.requests.length, 0);
});

test('a rule this page changes draws the line of a team folder banner on screen again in its place, and with no banner on screen asks nothing until the next banner', () => {
    const { dialog, place, context } = editor({ folder_id: 3 });
    const { assets, requests, story_list } = page(dialog, context, []);
    const reads = from => requests.slice(from).filter(each => /^\/team\/notifications(\/checkup)?$/.test(each.url));
    const answer = (asked, frequency) => {
        asked[0].success(rules_listing(listing => { listing.rules[0].frequency = frequency; }));
        asked[1].success(checkup());
    };
    // Each save is answered; the reads it starts come back in the order they were sent: the banner's first, when it
    // asks, then the dialog's own.
    const save = frequency => {
        const from = requests.length;
        dialog.pick_rule_frequency(place(), frequency);
        requests.slice(from).find(each => each.url == '/team/notifications/rule')
            .success(Object.assign(rules_listing(listing => { listing.rules[0].frequency = frequency; }), { rule_id: 1, notifications_by_feed: {} }));
        return reads(from);
    };

    // The reader's story list shows Courts' banner.
    const view = story_list();
    const slot = view.team_notify_slot({ kind: 'folder', entry: assets.team_folders['Harbor Dispatch - Courts'], team: assets.team_root() });
    view.on_screen = Object.assign(slot, { length: 1 });
    const line = () => slot.text().replace(/\s+/g, ' ').trim();
    answer(reads(0), 'immediately');
    assert.equal(line(), 'Team notifications: only Focus stories, as they come. For everyone who gets Courts. Reaching 2 of 2 teammates. Checkup');

    // A change while it shows: the banner asks again before the dialog does, and its line stays until the answer
    // comes, then the new line takes its place in the same slot.
    let asked = save('hour_6');
    assert.equal(asked.length, 4);
    assert.equal(line(), 'Team notifications: only Focus stories, as they come. For everyone who gets Courts. Reaching 2 of 2 teammates. Checkup');
    answer(asked, 'hour_6');
    assert.equal(line(), 'Team notifications: only Focus stories, in a summary every 6 hours. For everyone who gets Courts. Reaching 2 of 2 teammates. Checkup');
    answer(asked.slice(2), 'hour_6');

    // A site is open now, so no banner is on screen: only the dialog reads again.
    view.on_screen = null;
    asked = save('hour_12');
    assert.equal(asked.length, 2);
});
