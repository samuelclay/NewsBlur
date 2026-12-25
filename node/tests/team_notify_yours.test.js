const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_notify_yours.test.js: a person's own notifications on a team site: the page's own common/assetmodel.js,
// views/feed_notification_view.js, views/team_notify_yours_view.js and reader/reader_notifications.js, with
// common/team_notifications.js, loaded in a vm whose make_request is recorded instead of sent, so each request
// asserted is the one the page sends. Drawing is stood in for: $.make keeps what is drawn, and $ answers lookups with
// nothing.
const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));
const gettext = text => text;
const ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
const interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [] };
    node.classes = () => String(node.attrs.className || '').split(' ');
    node.find = class_name => node.kids.filter(kid => kid && kid.tag).flatMap(kid =>
        (kid.classes().includes(class_name) ? [kid] : []).concat(kid.find(class_name)));
    node.text = value => { node.own = value; return node; };
    node[0] = node;
    const take = value => {
        if (typeof value == 'string') node.kids.push(value);
        else if (Array.isArray(value)) [].concat(value).flat(Infinity).forEach(item => { if (item) node.kids.push(item); });
        else if (value && value.tag) node.kids.push(value);
        else if (value) Object.assign(node.attrs, value);
    };
    // team_notify_yours.test.js: what a view does with its own element.
    node.toggleClass = (name, on) => {
        node.attrs.className = node.classes().filter(each => each && each != name).concat(on ? [name] : []).join(' ');
        return node;
    };
    node.empty = () => { node.kids = []; return node; };
    node.append = value => { take(value); return node; };
    take(attributes);
    if (children !== undefined) take(children);
    return node;
}

// team_notify_yours.test.js: the words a drawing holds, in order.
const words = node => (typeof node == 'string' ? node : [node.own || ''].concat(node.kids.map(words)).join(' '));

// team_notify_yours.test.js: a team site's entry for Courts as the feed list gives it to priya (contract section 3).
function courts(changes) {
    return Object.assign({
        rule_id: 1, place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] }, trigger: 'focus', frequency: 'immediately',
        channels: ['phone', 'browser'], dropped: [], off: false, required: false,
        set_by: { user_id: 23, username: 'maya' }, changed_by: null, required_by: null,
    }, changes);
}

function page(options = {}) {
    const sent = [];
    const heard = [];
    const queried = [];
    const chain = new Proxy(function () {}, {
        get: (target, key) => (key === 'length' ? 0 : key === Symbol.toPrimitive ? () => 0 : chain),
        apply: () => chain,
    });
    const context = vm.createContext({
        NEWSBLUR: {
            Views: {}, Globals: { is_authenticated: true, user_id: 25 }, Preferences: {},
            reader: { make_feed_title_in_stories: () => {} },
            utils: { interpolate_nodes: (message, nodes) => [message] },
            text_utils: { decode_entities: text => text },
            Modal: function () {},
        },
        Backbone: {
            Router: { extend: proto => proto },
            // team_notify_yours.test.js: Backbone.View's constructor, as much of it as the views use.
            View: { extend: (proto, statics) => Object.assign(function (view_options) {
                this.el = element('div', { className: proto.className || '' });
                this.$el = this.el;
                this.$ = () => chain;
                if (this.initialize) this.initialize(view_options);
            }, statics, { prototype: proto }) },
        },
        $: Object.assign(target => { queried.push(target); return chain; }, { toJSON: JSON.stringify, make: element, extend: Object.assign }),
        gettext, ngettext, interpolate,
        setTimeout: () => 0,
        document: { documentElement: { lang: 'en' } },
        window: {},
        pgettext: (context, text) => text,
        npgettext: (context, singular, plural, count) => (count == 1 ? singular : plural),
    });
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_coverage.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_plans.js'), context);
    vm.runInContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(read('media/js/newsblur/views/feed_notification_view.js'), context);
    vm.runInContext(read('media/js/newsblur/views/team_notify_yours_view.js'), context);
    vm.runInContext(read('media/js/newsblur/views/team_notify_checkup_view.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_notifications.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_team.js'), context);
    const NEWSBLUR = context.NEWSBLUR;
    const sites = [];
    const site = attributes => {
        const feed = { id: attributes.id || 69, attributes: Object.assign({ feed_title: 'Bayport County Superior Court' }, attributes) };
        feed.get = key => feed.attributes[key];
        feed.set = (key, value) => {
            if (typeof key == 'object') Object.assign(feed.attributes, key);
            else feed.attributes[key] = value;
        };
        feed.unset = key => { delete feed.attributes[key]; };
        sites.push(feed);
        return feed;
    };
    NEWSBLUR.assets = Object.assign(Object.create(NEWSBLUR.AssetModel), {
        make_request(url, data, callback, error_callback, request_options) { sent.push({ url, data, callback, error_callback, request_options }); },
        team_root: () => (options.no_team ? null : { team_id: 1 }),
        team_root_title: () => 'Harbor Dispatch',
        get_feed: feed_id => sites.find(feed => feed.id == feed_id),
        get_feeds: () => ({ select: test => sites.filter(test) }),
        feeds: { each: fn => sites.forEach(fn), map: fn => sites.map(fn) },
        trigger: name => heard.push(name),
    });
    return { NEWSBLUR, site, sent, heard, queried };
}

// team_notify_yours.test.js: a view with its drawing stood in for, so what it holds is read directly.
function yours_view(NEWSBLUR, options) {
    const view = Object.create(NEWSBLUR.Views.TeamNotifyYoursView.prototype);
    return Object.assign(view, { options: options || {}, pending: {}, errors: {}, redraws: 0, redraw() { view.redraws += 1; }, $: () => ({ removeClass: () => ({ text: () => {} }) }) });
}

test('every save sends own=1 with the setting its row shows: on a team site the person\'s own setting, never what the rules send, with its answer laid on the feed list, and on a site that is no team\'s the site\'s setting as always', () => {
    const { NEWSBLUR, site, sent } = page();
    const View = NEWSBLUR.Views.FeedNotificationView;
    const feed = site({
        team_notifications: [courts()], notification_types: ['web', 'ios', 'android'], notification_filter: 'focus',
        notification_own: { notification_types: ['email'], notification_filter: 'unread', notification_frequency: 'hour_6' },
    });
    assert.deepEqual(plain(View.setting_of(feed).notification_types), ['email']);
    assert.equal(View.frequency_of(feed), 'hour_6');
    const row = Object.assign(Object.create(View.prototype), { model: feed, options: {}, $: () => ({ toggleClass: () => {}, each: () => {}, text: () => ({ toggleClass: () => {} }), addClass: () => {}, removeClass: () => {} }) });
    row.toggle_type('ios');
    assert.equal(sent.length, 1);
    assert.equal(sent[0].url, '/notifications/feed/');
    assert.deepEqual(plain(sent[0].data), {
        feed_id: 69, notification_types: ['email', 'ios'], notification_filter: 'unread', notification_frequency: 'hour_6', own: 1,
    });
    // What the rules send stays as the feed list gave it until the answer says what reaches the person now.
    assert.deepEqual(plain(feed.get('notification_types')), ['web', 'ios', 'android']);
    sent[0].callback({ notifications_by_feed: { 69: {
        notification_types: ['email', 'web', 'ios', 'android'], notification_filter: 'unread', notification_frequency: 'hour_6',
        team_notifications: [courts()], notification_own: { notification_types: ['email', 'ios'], notification_filter: 'unread', notification_frequency: 'hour_6' },
    } } });
    assert.deepEqual(plain(feed.get('notification_types')), ['email', 'web', 'ios', 'android']);
    assert.deepEqual(plain(feed.get('notification_own').notification_types), ['email', 'ios']);

    // A site that is no team's reads as it always did, and its save is the site's setting, sent with own=1 too.
    const own_site = site({ id: 255, notification_types: ['email'], notification_filter: 'unread', notification_frequency: 'hour_1' });
    assert.deepEqual(plain(View.setting_of(own_site).notification_types), ['email']);
    const plain_row = Object.assign(Object.create(View.prototype), { model: own_site, options: {}, $: row.$ });
    plain_row.toggle_type('web');
    assert.deepEqual(plain(sent[1].data), {
        feed_id: 255, notification_types: ['email', 'web'], notification_filter: 'unread', notification_frequency: 'hour_1', own: 1,
    });
    sent[1].callback({ notifications_by_feed: { 255: { notification_types: ['email', 'web'], notification_filter: 'unread' } } });
    assert.deepEqual(plain(own_site.get('notification_types')), ['email', 'web']);
    assert.equal(own_site.get('notification_frequency'), 'hour_1');
});

test('a choice saves at once through the choice endpoint and lays its answer on the feed list without loading it again, one at a time, and a refusal says why with the control put back', () => {
    const { NEWSBLUR, site, sent, heard } = page();
    const feed = site({ team_notifications: [courts()], notification_types: ['web', 'ios', 'android'], notification_own: null });
    const view = yours_view(NEWSBLUR);
    view.send_choice(courts(), { phone_off: true }, 'chip:1:phone');
    assert.equal(sent.length, 1);
    assert.equal(sent[0].url, '/team/notifications/choice');
    assert.deepEqual(plain(sent[0].data), { team_id: 1, rule_id: 1, phone_off: true });
    // Shown at once, before the answer.
    assert.deepEqual(plain(view.pending[1].dropped), ['phone']);
    // A second choice waits for the first's answer, so a later answer always holds the earlier choice.
    view.send_choice(courts(), { browser_off: true }, 'chip:1:browser');
    assert.equal(sent.length, 1);

    sent[0].callback({ code: 1, rule_id: 1, choice: { off: false, phone_off: true, browser_off: false, email_off: false }, notifications_by_feed: {
        69: { notification_types: ['web'], notification_filter: 'focus', notification_frequency: 'immediately', team_notifications: [courts({ dropped: ['phone'] })], notification_own: null },
    } });
    assert.deepEqual(plain(feed.get('notification_types')), ['web']);
    assert.deepEqual(plain(feed.get('team_notifications')[0].dropped), ['phone']);
    assert.deepEqual(plain(view.pending), {});
    // Only the choice was asked for: the feed list is not loaded again, and a team folder's banner asks again.
    assert.equal(sent.length, 1);
    assert.deepEqual(heard, ['team_notify_forgotten']);

    view.send_choice(feed.get('team_notifications')[0], { browser_off: true }, 'chip:1:browser');
    sent[1].callback({ code: -1, reason: 'rule_required', message: 'devon made these notifications required.' });
    assert.equal(view.errors[1], 'devon made these notifications required.');
    assert.deepEqual(plain(view.pending), {});
    assert.deepEqual(plain(feed.get('team_notifications')[0].dropped), ['phone']);
    // A request that fails for good lets the next choice go.
    view.send_choice(feed.get('team_notifications')[0], { phone_off: false }, 'chip:1:phone');
    sent[2].request_options.complete();
    view.send_choice(feed.get('team_notifications')[0], { phone_off: false }, 'chip:1:phone');
    assert.equal(sent.length, 4);
});

test('a required rule\'s block is locked: its chips are drawn disabled with no switch, and nothing a control sends reaches the server', () => {
    const { NEWSBLUR, site, sent } = page();
    const required = courts({ required: true, required_by: { user_id: 24, username: 'devon' } });
    site({ team_notifications: [required], notification_types: ['web', 'ios', 'android'] });
    const view = yours_view(NEWSBLUR);
    view.make_glyph = name => element('span', { className: 'NB-team-icon NB-team-icon-' + name });
    view.make_sentence = said => [interpolate(said.message, said.values)];
    view.place_name = NEWSBLUR.Views.TeamNotifyYoursView.prototype.place_name;
    const block = view.make_block(required, 69);
    const chips = block.find('NB-team-notify-yours-chip');
    assert.equal(chips.length, 2);
    chips.forEach(chip => assert.equal(chip.attrs.disabled, 'disabled'));
    assert.equal(block.find('NB-team-notify-switch').length, 0);
    assert.ok(words(block).includes('Required by devon for Courts.'));
    const rules = NEWSBLUR.team_notifications;
    view.send_choice(required, rules.choice_change(required, 'chip', 'phone'), 'chip:1:phone');
    view.send_choice(required, rules.choice_change(required, 'switch'), 'switch:1');
    assert.equal(sent.length, 0);
});

test('the dialog draws the team\'s blocks only on a site team rules reach the person on, "From your team" only for someone on a team, and an account on no team runs nothing new', () => {
    const built = [];
    const dialog = (options = {}) => {
        const { NEWSBLUR, site, queried } = page(options);
        NEWSBLUR.Views.TeamNotifyYoursView = function (view_options) { built.push(view_options); };
        NEWSBLUR.Views.TeamNotifyYoursView.prototype.render = function () { return { $el: 'team' }; };
        const proto = NEWSBLUR.ReaderNotifications.prototype;
        const make = feed => proto.make_site_notification.call(Object.assign(Object.create(proto), {
            feed: feed, feed_id: feed.id, model: NEWSBLUR.assets, make_feed_notification: () => 'own row', close: () => {},
        }));
        const all = () => proto.make_feed_notifications.call(Object.assign(Object.create(proto), { feed: null, model: NEWSBLUR.assets, close: () => {}, make_feed_notification: () => 'own row' }));
        return { site, make, all, queried };
    };
    const team = dialog();
    assert.deepEqual(plain(team.make(team.site({ team_notifications: [courts()] }))), ['team']);
    assert.equal(built.length, 1);
    assert.deepEqual(plain(team.make(team.site({ id: 255, notification_types: ['email'] }))), ['own row']);
    assert.equal(built.length, 1);
    team.all();
    assert.equal(built.length, 2);
    assert.equal(built[1].all, true);

    const no_team = dialog({ no_team: true });
    no_team.site({ id: 255, notification_types: ['email'] });
    no_team.all();
    assert.equal(built.length, 2);
    assert.deepEqual(no_team.queried, []);
});

// team_notify_yours.test.js: GET /team/notifications/checkup holding every row, as a server that ignores own=1 would
// send it, for priya (user 25): her browser has nothing set up, she dropped phone from Courts while City Hall still
// sends it there, and her own row carries her devices.
function own_checkup() {
    const ok = { state: 'ok', reason: null, as_of: null };
    const no_browser = { state: 'problem', reason: 'no_device', as_of: null };
    return {
        code: 1,
        rules: [
            { rule_id: 1, place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] }, trigger: 'focus', audience: 'everyone', phone: true, browser: true, email: false, required: false },
            { rule_id: 2, place: { kind: 'folder', folder_id: 2, folder_path: ['City Hall'] }, trigger: 'every', audience: 'everyone', phone: true, browser: false, email: false, required: true },
        ],
        people: [
            { user_id: 23, username: 'maya', channels: { phone: ok, browser: ok, email: ok }, cells: {
                1: { cell: 'reached', state: 'ok', channels: { phone: ok, browser: ok }, dropped: [] },
                2: { cell: 'reached', state: 'ok', channels: { phone: ok }, dropped: [] },
            } },
            { user_id: 25, username: 'priya', channels: { phone: ok, browser: no_browser, email: ok }, cells: {
                1: { cell: 'reached', state: 'problem', channels: { browser: no_browser }, dropped: ['phone'] },
                2: { cell: 'reached', state: 'ok', channels: { phone: ok }, dropped: [] },
            }, devices: [{ platform: 'android', name: 'Pixel 8', state: 'ok', reason: null, reported_date: '2026-12-05T09:58:00Z', reached_date: '2026-12-05T10:00:00Z' }] },
        ],
    };
}

// team_notify_yours.test.js: the notifications dialog's "Your checkup" section, made as the dialog makes it.
function checkup_section(options) {
    const opened = page(options);
    const proto = opened.NEWSBLUR.ReaderNotifications.prototype;
    const dialog = Object.assign(Object.create(proto), { model: opened.NEWSBLUR.assets, close: open => open(), resize: () => {} });
    return Object.assign(opened, { section: proto.make_checkup.call(dialog) });
}

test('"Your checkup" asks the team\'s checkup once each time the dialog opens, for the reader\'s own row with own=1, and an account on no team asks nothing', () => {
    const { section, sent } = checkup_section();
    assert.deepEqual(sent.map(request => [request.url, plain(request.data), request.request_options.request_type]),
        [['/team/notifications/checkup', { team_id: 1, own: 1 }, 'GET']]);
    sent[0].callback(own_checkup());
    assert.equal(sent.length, 1);
    assert.equal(section.find('NB-team-notify-cell').length, 3);

    const no_team = checkup_section({ no_team: true });
    assert.equal(no_team.section, null);
    assert.deepEqual([no_team.sent.length, no_team.queried.length], [0, 0]);
});

test('"Your checkup" draws the reader\'s own row alone: their channels in the checkup\'s words, a channel they dropped as their choice, and their own devices', () => {
    const { section, sent } = checkup_section();
    sent[0].callback(own_checkup());
    const cells = section.find('NB-team-notify-cell');
    // priya's browser has nothing set up, where maya's works.
    assert.deepEqual(cells.map(cell => [cell.attrs['data-channel'], cell.classes()[1]]),
        [['phone', 'NB-team-notify-cell-good'], ['browser', 'NB-team-notify-cell-bad'], ['email', 'NB-team-notify-cell-good']]);
    const said = words(section);
    assert.ok(said.includes('No browser has notifications from NewsBlur turned on.'), said);
    assert.ok(said.includes('Off for Courts, by your choice.'), said);
    assert.ok(said.includes('Pixel 8'), said);
});

test('while the team\'s notifications are paused "Your checkup" is the server\'s quiet line alone, with no cells and no test, and a server without the checkup shows no section', () => {
    const paused = checkup_section();
    const message = 'This team\'s plan has ended, so its notifications aren\'t sent right now.';
    paused.sent[0].error_callback({ code: -1, reason: 'notifications_paused', message: message });
    assert.ok(words(paused.section).includes(message));
    assert.deepEqual([paused.section.find('NB-team-notify-cell').length, paused.section.find('NB-team-notify-own-test').length], [0, 0]);

    const older = checkup_section();
    older.sent[0].error_callback({ status: 404 });
    assert.ok(older.section.classes().includes('NB-hidden'));
});

test('"Send yourself a test" opens the team dialog on its test sheet, which comes into view once the tab draws and sends the test to the reader alone', () => {
    const { NEWSBLUR, sent } = checkup_section();
    sent[0].callback(own_checkup());
    const opened = [];
    NEWSBLUR.reader.open_team_modal = options => opened.push(options);
    const view = Object.assign(Object.create(NEWSBLUR.Views.TeamNotifyCheckupView.prototype), { options: { leave: open => open() } });
    view.send_test({ preventDefault() {} });
    assert.equal(opened.length, 1);

    // reader_team.js's constructor with what the button opened it with, its loading and drawing left out.
    const reads = [];
    const tests = [];
    const dialog = Object.assign(Object.create(NEWSBLUR.ReaderTeam.prototype), { runner() {} });
    NEWSBLUR.ReaderTeam.call(dialog, opened[0]);
    Object.assign(dialog, {
        team: { id: 1, members: [] }, render() {},
        model: {
            fetch_team_notifications: (team_id, success) => reads.push(success),
            fetch_team_notifications_checkup: (team_id, success) => reads.push(success),
            team_action: (action, params) => tests.push([action, plain(params)]),
        },
    });
    assert.equal(dialog.active_tab, 'notifications');
    // The tab's listing can come in before the dialog has finished opening, while nothing can take focus: the sheet
    // comes into view, its Send focused, once the dialog shows.
    dialog.load_notifications();
    reads[0]({ code: 1, rules: [], limits: {} });
    reads[1](own_checkup());
    assert.equal(dialog.focus_after_render, undefined);
    dialog.dialog_shown();
    assert.deepEqual([dialog.focus_after_render, dialog.scroll_notify_to], ['notify-test-send', '.NB-team-notify-test']);
    dialog.send_notify_test();
    assert.deepEqual(tests, [['notifications/test', { team_id: 1, user_ids: [25] }]]);
});
