const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_notifications.test.js: the server's dates are UTC, so the tests run away from UTC to tell a date read as UTC
// from one read as local time, and the reader's own time from the server's.
process.env.TZ = 'America/Los_Angeles';

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));
const gettext = text => text;
const ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
const interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));
const spaced = text => text.replace(/\s/g, ' ');

// team_notifications.test.js: Harbor Dispatch's teammates, as GET /team/ lists them.
const MEMBERS = [
    { user_id: 23, username: 'maya', role: 'owner' }, { user_id: 24, username: 'devon', role: 'manager' },
    { user_id: 25, username: 'priya', role: 'member' }, { user_id: 26, username: 'jordan', role: 'member' },
    { user_id: 27, username: 'noor', role: 'member' },
];

// team_notifications.test.js: a stand in for $.make keeping each element's attributes, text and children, so a test
// reads what the dialog draws. find lists every element under it carrying a class.
function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [], own: '', length: 1 };
    node[0] = node;
    node.text = value => {
        if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
        node.own = String(value);
        return node;
    };
    node.attr = (name, value) => {
        if (typeof name == 'object') Object.assign(node.attrs, name);
        else if (value === undefined) return node.attrs[name];
        else node.attrs[name] = value;
        return node;
    };
    node.prop = (name, value) => { node.attrs[name] = value; return node; };
    node.classes = () => String(node.attrs.className || '').split(' ');
    node.find = class_name => node.kids.filter(kid => typeof kid != 'string').flatMap(kid =>
        (kid.classes().includes(class_name) ? [kid] : []).concat(kid.find(class_name)));
    const add = items => [].concat(items).flat(Infinity).forEach(item => { if (item || item === 0) node.kids.push(item); });
    const take = value => {
        if (typeof value == 'string') node.own = value;
        else if (Array.isArray(value)) add(value);
        else if (value && value.tag) add([value]);
        else if (value) Object.assign(node.attrs, value);
    };
    take(attributes);
    if (children !== undefined) take(children);
    return node;
}

// team_notifications.test.js: the Notifications tab's rules (media/js/newsblur/common/team_notifications.js) and the
// team dialog (media/js/newsblur/reader/reader_team.js, with common/settings_dialog.js's groups and rows) on the
// underscore the reader ships, with gettext's English.
function notify_context(user_id) {
    const context = {
        NEWSBLUR: {
            Modal: function () {}, Globals: { user_id: user_id || 23 }, Preferences: {},
            utils: {
                interpolate_nodes: (message, nodes) => [message.replace(/%\((\w+)\)s/g, (match, name) => (typeof nodes[name] == 'string' ? nodes[name] : nodes[name].text()))],
            },
        },
        gettext, ngettext, interpolate,
        document: { documentElement: { lang: 'en' } },
        setTimeout: () => 0,
        clearTimeout: () => {},
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

const rules_only = () => notify_context().NEWSBLUR.team_notifications;

// team_notifications.test.js: GET /team/notifications as apps/team/views.py notifications answers maya, the owner:
// Courts tells phones and browsers of Focus stories, City Hall is required and sends phones an hourly summary, Port
// and Shipping sends browsers every 6 hours. The limits list the two channel limits too.
function listing(changes) {
    const rule = (rule_id, folder_id, title, fields) => Object.assign({
        rule_id: rule_id, place: { kind: 'folder', folder_id: folder_id, folder_path: [title] }, trigger: 'every', audience: 'everyone',
        user_ids: [], phone: false, browser: false, email: false, frequency: 'immediately', required: false, required_by: null,
        required_date: null, set_by: { user_id: 23, username: 'maya' }, set_date: '2026-12-07T05:51:46Z', changed_by: null,
        changed_date: null, channel_ids: [], reaches_you: true, choice: null,
    }, fields);
    const answer = {
        code: 1,
        rules: [
            rule(1, 3, 'Courts', { trigger: 'focus', phone: true, browser: true }),
            rule(2, 2, 'City Hall', { phone: true, frequency: 'hour_1', required: true, required_by: { user_id: 23, username: 'maya' }, required_date: '2026-12-07T05:51:46Z' }),
            rule(3, 4, 'Port and Shipping', { browser: true, frequency: 'hour_6' }),
        ],
        limits: {
            notify_hourly_limit: { value: 20, default: 20, least: 5, most: 40 },
            notify_fetch_limit: { value: 3, default: 3, least: 1, most: 6 },
            channel_hourly_limit: { value: 60, default: 60, least: 10, most: 120 },
            channel_fetch_limit: { value: 10, default: 10, least: 1, most: 20 },
            source_hourly_limit: { value: 12, default: 12, least: 3, most: 24 },
        },
        limits_changed_by: null, limits_changed_date: null, can_set_limits: true,
    };
    if (changes) changes(answer);
    return answer;
}

// team_notifications.test.js: GET /team/notifications/checkup as apps/team/views.py notification_checkup answers
// priya, a member: her phone can't take notifications, she dropped phone from Courts, noor turned Courts off, and
// only her own row carries devices.
function checkup(changes) {
    const problem = reason => ({ state: 'problem', reason: reason, as_of: null });
    const person = (user_id, username, fields) => Object.assign({
        user_id: user_id, username: username,
        channels: { phone: problem('no_device'), browser: problem('no_device'), email: { state: 'ok', reason: null, as_of: null } },
        cells: {
            1: { cell: 'reached', state: 'problem', channels: { phone: problem('no_device'), browser: problem('no_device') }, dropped: [] },
            2: { cell: 'reached', state: 'problem', channels: { phone: problem('no_device') }, dropped: [] },
            3: { cell: 'reached', state: 'problem', channels: { browser: problem('no_device') }, dropped: [] },
        },
    }, fields);
    const pushless = { state: 'problem', reason: 'push_unavailable', as_of: '2026-12-06T12:40:05Z' };
    const answer = {
        code: 1,
        rules: listing().rules.map(rule => ({ rule_id: rule.rule_id, place: rule.place, trigger: rule.trigger, audience: rule.audience,
            phone: rule.phone, browser: rule.browser, email: rule.email, required: rule.required })),
        people: [
            person(23, 'maya'), person(24, 'devon'),
            person(25, 'priya', {
                channels: { phone: pushless, browser: problem('no_device'), email: { state: 'ok', reason: null, as_of: null } },
                cells: {
                    1: { cell: 'reached', state: 'problem', channels: { browser: problem('no_device') }, dropped: ['phone'] },
                    2: { cell: 'reached', state: 'problem', channels: { phone: pushless }, dropped: [] },
                    3: { cell: 'reached', state: 'problem', channels: { browser: problem('no_device') }, dropped: [] },
                },
                devices: [{ platform: 'ios', name: 'iPhone 17', state: 'problem', reason: 'push_unavailable', reported_date: '2026-12-06T12:40:05Z', reached_date: null }],
            }),
            person(26, 'jordan'),
            person(27, 'noor', { cells: {
                1: { cell: 'turned_off' },
                2: { cell: 'reached', state: 'problem', channels: { phone: problem('no_device') }, dropped: [] },
                3: { cell: 'reached', state: 'problem', channels: { browser: problem('no_device') }, dropped: [] },
            } }),
        ],
    };
    if (changes) changes(answer);
    return answer;
}

// team_notifications.test.js: the team dialog on its Notifications tab, its drawing and requests replaced so a test
// answers each one. fields stands in for the tab's limit fields, by their data-draft.
function notify_dialog(options) {
    options = options || {};
    const user_id = options.user_id || 23;
    const context = notify_context(user_id);
    const sent = [];
    const reads = { listing: [], checkup: [], test: [] };
    const timers = [];
    const fields = {};
    context.$ = Object.assign(selector => {
        const match = String(selector).match(/data-draft="([^"]+)"/);
        return (match && fields[match[1]]) || { length: 0, val: () => '', removeAttr() { return this; } };
    }, { make: element, trim: value => String(value).trim(), favicon_el: () => null });
    context.setTimeout = (callback, wait) => { timers.push({ callback, wait }); return timers.length; };
    const role = (MEMBERS.find(member => member.user_id === user_id) || {}).role;
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: options.team === undefined ? { id: 1, name: 'Harbor Dispatch', status: 'active', role: role, members: MEMBERS } : options.team,
        notify: { listing: options.listing === undefined ? listing() : options.listing, checkup: checkup(), loading: false, again: false, error: null, checkup_error: null, paused: null, as_of: null },
        notify_view: { layout: 'folders', detail: null },
        notify_test: null,
        folders: { listing: null },
        active_tab: 'notifications',
        busy: {}, errors: {}, drafts: {}, activity: {},
        render() {},
        set_status() {},
        model: {
            team_action: (action, params, success, failure) => sent.push({ action, params: plain(params), success, failure }),
            fetch_team() {},
            fetch_team_notifications: (team_id, success, failure) => reads.listing.push({ team_id, success, failure }),
            fetch_team_notifications_checkup: (team_id, success, failure) => reads.checkup.push({ team_id, success, failure }),
            fetch_team_notification_test: (team_id, test_id, success, failure) => reads.test.push({ team_id, test_id, success, failure }),
        },
    });
    // team_notifications.test.js: a limit field holding what the owner typed, as render's capture_drafts keeps it.
    const type = (name, value) => {
        const key = 'limit:' + name;
        const field = { length: 1, typed: value, kept: true, val: () => field.typed, removeAttr() { field.kept = false; return field; } };
        fields[key] = field;
        dialog.drafts[key] = value;
        return field;
    };
    const run_timers = () => { const due = timers.splice(0); due.forEach(timer => timer.callback()); return due; };
    return { context, dialog, sent, reads, timers, run_timers, type, rules: context.NEWSBLUR.team_notifications };
}

const utc = date => date.toISOString().replace(/\.\d+Z$/, 'Z');

test('each checkup cell takes its colour and words from the state the server gives the rule, not from the worst of its channels', () => {
    const rules = rules_only();
    const ok = { state: 'ok', reason: null, as_of: '2026-12-06T15:00:00Z' };
    const quiet = { state: 'warning', reason: 'nothing_delivered_yet', as_of: '2026-11-20T15:00:00Z' };
    const dead = { state: 'problem', reason: 'no_device', as_of: null };
    const view = cell => plain(rules.cell_view(cell));

    // A reached cell's state is its least severe channel's (apps/notifications/checkups.py): a working browser
    // beside a phone that won't arrive is a working cell.
    assert.deepEqual(view({ cell: 'reached', state: 'ok', channels: { phone: dead, browser: ok }, dropped: [] }),
        { kind: 'reached', tone: 'good', glyph: 'check', word: 'Working' });
    assert.deepEqual(view({ cell: 'reached', state: 'warning', channels: { phone: dead, browser: quiet }, dropped: [] }),
        { kind: 'reached', tone: 'wait', glyph: 'clock', word: 'Nothing sent lately' });
    assert.deepEqual(view({ cell: 'reached', state: 'problem', channels: { phone: dead }, dropped: [] }),
        { kind: 'reached', tone: 'bad', glyph: 'x', word: 'Won\'t arrive' });
    // A rule that isn't for them, or sends them nothing now, is a dash; a state the contract doesn't name is red.
    for (const kind of ['not_seeing', 'not_included', 'not_covered']) assert.equal(view({ cell: kind }).tone, 'blank');
    assert.equal(view({ cell: 'reached', state: 'unheard_of', channels: {}, dropped: [] }).tone, 'bad');
    // A red cell names its first channel's reason in a few words.
    const red = { cell: 'reached', state: 'problem', channels: { phone: dead, browser: { state: 'problem', reason: 'permission_denied' } }, dropped: [] };
    const first = rules.first_problem(red);
    assert.equal(rules.short_reason(first.channel, first.health), 'No phone');
});

test('a rule a teammate turned off, or a channel they dropped, is their grey choice and never red, and the callout leaves it out', () => {
    const rules = rules_only();
    const answer = checkup();
    const columns = rules.columns(answer.rules);
    const noor = answer.people[4];
    const priya = answer.people[2];

    assert.equal(rules.cell_view(rules.cell_of(noor, columns[1])).tone, 'off');
    assert.equal(rules.cell_view({ cell: 'reached', state: null, channels: {}, dropped: ['phone', 'browser'] }).tone, 'off');
    // By channel, noor's browser takes notifications only from Courts, which she turned off, so it is grey though her
    // browser has nothing set up.
    const courts_only = columns.filter(rule => rule.place.folder_path[0] == 'Courts');
    const browser = rules.channel_cell(noor, 'browser', courts_only);
    assert.deepEqual([browser.tone, browser.word, browser.turned_off], ['off', 'Turned off by them', true]);
    // priya dropped phone from Courts only: City Hall still sends there, so her phone keeps its own state and names
    // where she dropped it.
    const phone = rules.channel_cell(priya, 'phone', columns);
    assert.deepEqual(plain([phone.tone, phone.dropped.map(rule => rule.rule_id), phone.sending.map(rule => rule.rule_id)]), ['bad', [1], [2]]);
    assert.equal(rules.dropped_sentence('phone', 'priya', 'Courts'), 'Phone is off for Courts, at priya\'s choice.');
    // For Courts the callout names priya by her browser alone, the phone she dropped there left out, and never noor.
    const named = rules.callout(answer, courts_only, {});
    assert.deepEqual(plain(named.map(problem => [problem.person.username, problem.reasons])), [
        ['maya', ['No phone or tablet with the NewsBlur app is set up for notifications.', 'No browser has notifications from NewsBlur turned on.']],
        ['devon', ['No phone or tablet with the NewsBlur app is set up for notifications.', 'No browser has notifications from NewsBlur turned on.']],
        ['priya', ['No browser has notifications from NewsBlur turned on.']],
        ['jordan', ['No phone or tablet with the NewsBlur app is set up for notifications.', 'No browser has notifications from NewsBlur turned on.']],
    ]);
});

test('every reason the server gives a channel or a device, and every way a test delivery ends, reads as a sentence of its own', () => {
    const rules = rules_only();
    // apps/notifications/checkups.py: each reason written into a channel's or a device's health.
    const reasons = new Set([...read('apps/notifications/checkups.py').matchAll(/(?:"reason": |\((?:PROBLEM|WARNING), )"([a-z0-9_]+)"/g)].map(match => match[1]));
    assert.ok(reasons.size >= 10, [...reasons].join(' '));
    const fmt = { day: date => date.toISOString().slice(0, 10), time: date => date.toISOString().slice(11, 16) };
    for (const reason of reasons) {
        for (const channel of ['phone', 'browser', 'email']) {
            const sentence = rules.reason_sentence(channel, { state: 'problem', reason: reason, as_of: '2026-12-06T12:40:05Z' }, fmt);
            assert.notEqual(sentence, 'Not working.', reason + ' on ' + channel);
            assert.match(sentence, /^[A-Z].*\.$/, reason);
        }
        assert.notEqual(rules.short_reason('phone', { state: 'problem', reason: reason }), 'Not working', reason);
    }
    assert.equal(rules.reason_sentence('phone', { state: 'problem', reason: 'something_new' }, fmt), 'Not working.');

    // Every outcome the senders write on a test's delivery (apps/notifications, apps/team), and a refusal they write
    // from a push service's own status.
    const sources = ['apps/notifications', 'apps/team'].flatMap(folder => fs.readdirSync(path.join(__dirname, '../..', folder))
        .filter(file => file.endsWith('.py') && !file.startsWith('test')).map(file => read(folder + '/' + file))).join('\n');
    const outcomes = new Set([...sources.matchAll(/"((?:skipped|refused):[a-z_]+)"/g)].map(match => match[1]).concat(['refused:410']));
    assert.ok(outcomes.has('skipped:limit') && outcomes.has('refused:unregistered'), [...outcomes].join(' '));
    const now = new Date(Date.UTC(2026, 11, 7, 18, 0, 0));
    for (const outcome of outcomes) {
        for (const channel of outcome.startsWith('refused:') ? ['phone', 'email'] : ['phone']) {
            const line = rules.test_line(channel, { outcome: outcome, sent_date: '2026-12-07T17:59:30Z' }, true, '2026-12-07T17:59:00Z', now, fmt);
            assert.notEqual(line.words, 'Not working.', outcome);
        }
    }
});

test('the checkup opens by folder until the person picks by channel, and opens their way again after a reload', () => {
    const { context, dialog, rules } = notify_dialog();
    const saved = [];
    context.NEWSBLUR.assets = {
        preference: (name, value) => { saved.push(name); context.NEWSBLUR.Preferences[name] = value; },
    };
    assert.equal(rules.layout(context.NEWSBLUR.Preferences), 'folders');

    dialog.set_notify_layout('channels');
    assert.equal(dialog.notify_view.layout, 'channels');
    // reader_team.js reads the layout from the preferences when the dialog opens again.
    assert.equal(rules.layout(context.NEWSBLUR.Preferences), 'channels');
    dialog.set_notify_layout('folders');
    assert.equal(rules.layout(context.NEWSBLUR.Preferences), 'folders');
    assert.deepEqual(saved, ['team_notify_checkup', 'team_notify_checkup']);
});

test('a teammate\'s devices show only where the server gave them: a member sees their own and no one else\'s', () => {
    const { dialog } = notify_dialog({ user_id: 25 });
    const detail = (user_id) => {
        dialog.notify_view.detail = { kind: 'person', user_id: user_id };
        return dialog.make_notify_detail(dialog.notify.checkup, dialog.notify.checkup.rules);
    };

    const own = detail(25);
    assert.equal(own.find('NB-team-notify-devices').length, 1);
    assert.match(own.text(), /iPhone 17/);
    assert.match(own.text(), /This copy of the NewsBlur app can't get notifications\./);

    // noor's row came with no devices (contract section 8), so the details neither list nor deny any.
    const other = detail(27);
    assert.equal(other.find('NB-team-notify-devices').length, 0);
    assert.doesNotMatch(other.text(), /reported in/);
});

test('only the owner gets limit fields, for the three limits of teammates\' notifications and the two of channel posts; a manager and a member read the numbers and who can change them', () => {
    const owner = notify_dialog();
    const fields = owner.dialog.make_notify_limits_group().find('NB-team-notify-limit-input');
    assert.deepEqual(fields.map(field => [field.attrs['data-limit'], field.attrs.min, field.attrs.max, field.attrs.value]),
        [['notify_hourly_limit', 5, 40, 20], ['notify_fetch_limit', 1, 6, 3], ['source_hourly_limit', 3, 24, 12],
            ['channel_hourly_limit', 10, 120, 60], ['channel_fetch_limit', 1, 20, 10]]);

    for (const user_id of [24, 25]) {
        // apps/team/views.py notifications says can_set_limits for the owner alone.
        const { dialog } = notify_dialog({ user_id: user_id, listing: listing(answer => { answer.can_set_limits = false; }) });
        const group = dialog.make_notify_limits_group();
        assert.equal(group.find('NB-team-notify-limit-input').length, 0);
        assert.equal(group.find('NB-team-notify-limit-value').length, 5);
        assert.match(group.text(), /These are NewsBlur's defaults\. Only maya, the owner, can change them\./);
        assert.match(group.text(), /Notification emails stay at 20 a day for each teammate/);
    }
});

test('an owner\'s value out of range is refused under its field, which goes back to the saved value, and one in range saves as it changes', () => {
    const { dialog, sent, type } = notify_dialog();
    const field = type('notify_hourly_limit', '99');
    dialog.save_notify_limit('notify_hourly_limit');
    assert.deepEqual(sent[0].params, { team_id: 1, notify_hourly_limit: '99' });
    // apps/team/views.py notification_limits refuses it with the range.
    sent[0].success({ code: -1, reason: 'invalid_limit', message: 'Choose a number from 5 to 40.' });
    assert.equal(dialog.errors['limit:notify_hourly_limit'], 'Choose a number from 5 to 40.');
    assert.deepEqual([field.kept, 'limit:notify_hourly_limit' in dialog.drafts], [false, false]);
    assert.equal(dialog.notify.listing.limits.notify_hourly_limit.value, 20);

    const again = type('notify_hourly_limit', '30');
    dialog.save_notify_limit('notify_hourly_limit');
    sent[1].success(listing(answer => { answer.limits.notify_hourly_limit.value = 30; }));
    assert.equal(dialog.notify.listing.limits.notify_hourly_limit.value, 30);
    assert.equal(dialog.errors['limit:notify_hourly_limit'], undefined);
    assert.equal(again.kept, false);
    // The same value again sends nothing.
    type('notify_hourly_limit', '30');
    dialog.save_notify_limit('notify_hourly_limit');
    assert.equal(sent.length, 2);
});

test('a read of the tab sent before a limit change never draws the limits from before it', () => {
    const { dialog, sent, reads, type } = notify_dialog();
    dialog.load_notifications();
    type('notify_fetch_limit', '5');
    dialog.save_notify_limit('notify_fetch_limit');
    sent[0].success(listing(answer => { answer.limits.notify_fetch_limit.value = 5; }));

    // The read answers after the change is in, with the limits from before it.
    reads.listing[0].success(listing());
    reads.checkup[0].success(checkup(answer => { answer.people = answer.people.slice(0, 2); }));
    assert.equal(dialog.notify.listing.limits.notify_fetch_limit.value, 5);
    assert.equal(dialog.notify.checkup.people.length, 2);
});

test('a sent test reads its results again when the page hears a device answer it, and another test or a closed dialog hears nothing', () => {
    const NEWSBLUR = {
        Models: {}, Collections: {}, Views: {}, app: {}, Modal: function () {},
        Globals: { is_authenticated: true, user_id: 23 },
        Preferences: { read_story_delay: -1, default_read_filter: 'all', default_order: 'newest', view_settings: {} },
        log() {}, reader: { flags: { river_view: false, social_view: false }, active_feed: null },
        utils: { compute_story_score: () => 0 },
    };
    const jquery = { extend: Object.assign, isFunction: fn => typeof fn === 'function', toJSON: JSON.stringify };
    const context = vm.createContext({
        NEWSBLUR, clearTimeout() {}, setTimeout() {}, gettext, ngettext, interpolate,
        $: jquery, jQuery: jquery, window: { addEventListener() {} }, document: { documentElement: { lang: 'en' } },
    });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/underscore.string.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/classifier_filter_utils.js', 'newsblur/common/team_read_status.js', 'newsblur/models/stories.js',
        'newsblur/common/assetmodel.js', 'newsblur/reader/reader.js', 'newsblur/common/settings_dialog.js',
        'newsblur/common/team_notifications.js', 'newsblur/reader/reader_team.js']) {
        vm.runInContext(read('media/js/' + source), context);
    }
    NEWSBLUR.Collections.Comments = context.Backbone.Collection;
    const requests = [];
    const queue = { add: request => requests.push(request) };
    const assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories: new NEWSBLUR.Collections.Stories([]), queued_read_stories: {}, pending_unread_requests: {},
        get_feed: () => undefined, get_friend_feeds: () => [], ajax: { queue, queue_clear: queue, rapid: queue }, team_sites: {},
    });
    NEWSBLUR.assets = assets;
    const reader = Object.assign(Object.create(NEWSBLUR.Reader.prototype), NEWSBLUR.reader, { model: assets });
    NEWSBLUR.reader = reader;
    const heard = message => reader.handle_realtime_update('maya', message);
    const tests = () => requests.filter(request => request.url == '/team/notifications/test');

    // An account on no team has no team dialog, and the message changes nothing.
    heard('team:test:41');
    assert.equal(requests.length, 0);

    const dialog = Object.assign(Object.create(NEWSBLUR.ReaderTeam.prototype), {
        team: { id: 1, members: MEMBERS }, model: assets, busy: {}, errors: {}, drafts: {}, activity: {},
        notify_test: { stage: 'results', test_id: 41, sent_at: Date.now(), result: null },
        render() {},
    });
    NEWSBLUR.team_dialog = dialog;
    heard('team:test:41');
    assert.deepEqual(tests().map(request => [request.type, plain(request.data)]), [['GET', { team_id: 1, test_id: 41 }]]);

    tests()[0].success({ code: 1, test: { test_id: 41, created_date: utc(new Date()), recipients: [] } });
    heard('team:test:42');
    assert.equal(tests().length, 1);
    dialog.closed = true;
    heard('team:test:41');
    assert.equal(tests().length, 1);
});

test('a sent test\'s results are read every 5 seconds while they can still change, and no more once settled', () => {
    const { dialog, sent, reads, timers, run_timers } = notify_dialog();
    const created = utc(new Date());
    const results = phone => ({ code: 1, test: {
        test_id: 41, sender: { user_id: 23, username: 'maya' }, everyone: false, created_date: created,
        recipients: [{ user_id: 25, username: 'priya', started: true, channels: {
            phone: phone, browser: { outcome: 'skipped:web_push_unavailable' }, email: { outcome: 'accepted', sent_date: created, acked_date: null },
        } }],
    } });

    dialog.open_notify_test(25);
    assert.deepEqual([dialog.notify_test.to, plain(dialog.notify_test.chosen)], ['choose', [25]]);
    dialog.send_notify_test();
    assert.deepEqual(sent[0].params, { team_id: 1, user_ids: [25] });
    sent[0].success({ code: 1, test_id: 41, everyone: false, sent: [{ user_id: 25, username: 'priya' }], skipped: [] });
    assert.deepEqual(reads.test.map(read => read.test_id), [41]);

    reads.test[0].success(results({ outcome: 'accepted', sent_date: created, acked_date: null }));
    assert.deepEqual(timers.map(timer => timer.wait), [5000]);
    run_timers();
    assert.equal(reads.test.length, 2);

    // priya's phone shows it: nothing in the results can change now, so nothing more is read.
    reads.test[1].success(results({ outcome: 'accepted', sent_date: created, acked_date: created, shown: true }));
    assert.deepEqual(timers, []);
});

test('a refused test says why and when to try again, in the reader\'s own time', () => {
    const { dialog, sent } = notify_dialog();
    const soon = new Date(Date.now() + 4 * 60 * 1000);
    dialog.open_notify_test();
    dialog.send_notify_test();
    assert.deepEqual(sent[0].params, { team_id: 1, user_ids: [23] });
    // apps/team/notify_test_send.py refuses a second test inside 5 minutes with when the next can go.
    sent[0].success({ code: -1, reason: 'test_too_soon', message: 'You sent a test a moment ago.', retry_date: utc(soon) });
    const sheet = spaced(dialog.make_notify_test_compose().text());
    const at = soon.toLocaleTimeString('en-u-nu-latn', { hour: 'numeric', minute: '2-digit' });
    assert.ok(sheet.includes('You sent a test a moment ago. Try again at ' + spaced(at) + '.'), sheet);

    // On another day, the day is said too.
    const rules = rules_only();
    const fmt = dialog.notify_formats();
    assert.equal(spaced(rules.retry_sentence('2026-12-08T17:05:00Z', new Date(Date.UTC(2026, 11, 7, 18, 0, 0)), fmt)),
        'Try again on December 8 at 9:05 AM.');
});

test('a tab with no team reads nothing and sends nothing', () => {
    const { dialog, sent, reads } = notify_dialog({ team: null });
    dialog.load_notifications();
    dialog.heard_team_test(41);
    assert.deepEqual([reads.listing.length, reads.checkup.length, reads.test.length, sent.length], [0, 0, 0, 0]);
});

test('"Not received" shows once a push has gone 2 minutes unanswered from when it was sent, and never for an email', () => {
    const rules = rules_only();
    const fmt = { day: date => date.toISOString().slice(0, 10), time: date => date.toISOString().slice(11, 16) };
    const created = '2026-12-07T18:00:00Z';
    // The phone's push went out 30 seconds after the test was made.
    const phone = { outcome: 'accepted', sent_date: '2026-12-07T18:00:30Z', acked_date: null };
    const at = seconds => new Date(Date.UTC(2026, 11, 7, 18, 0, 0) + seconds * 1000);
    const line = (channel, delivery, seconds, started) => rules.test_line(channel, delivery, started === undefined ? true : started, created, at(seconds), fmt);

    assert.deepEqual([line('phone', phone, 130).tone, line('phone', phone, 149).tone], ['sending', 'sending']);
    assert.deepEqual(plain(line('phone', phone, 151)), { tone: 'wait', settled: true, words: 'Not received.' });
    assert.deepEqual(plain(line('email', { outcome: 'accepted', sent_date: created, acked_date: null }, 3600)),
        { tone: 'good', settled: true, words: 'Email sent.' });
    // A delivery still waiting to go counts from when the test was made.
    assert.equal(line('phone', { outcome: 'pending' }, 119).tone, 'sending');
    assert.equal(line('phone', { outcome: 'pending' }, 121).words, 'Not received.');
    assert.equal(line('phone', {}, 121, false).words, 'Not received.');
});

test('a rule says who made it, who changed it last and who made it required, and never names an account deleted since', () => {
    const rules = rules_only();
    const fmt = { day: () => 'November 28', time: () => '9:14 AM' };
    const now = new Date('2026-12-07T18:00:00Z');
    const said = lines => plain(lines.map(line => [line.message, line.values.username || null]));
    const rule = listing().rules[1];

    assert.deepEqual(said(rules.provenance(Object.assign({}, rule, {
        set_date: '2026-11-28T17:20:00Z', changed_by: { user_id: 25, username: 'priya' }, changed_date: '2026-12-07T17:14:00Z',
        required_by: null, required_date: '2026-11-28T17:20:00Z',
    }), now, fmt)), [
        ['Set by %(username)s on %(date)s.', 'maya'],
        ['Changed by %(username)s today at %(time)s.', 'priya'],
        ['Required by %(username)s on %(date)s.', 'a former teammate'],
    ]);
});

test('what a rule change sends: the place, only the fields changed, a new rule\'s trigger, and chosen teammates only with Chosen and never none', () => {
    const rules = rules_only();
    const courts = { kind: 'folder', folder_id: 3 };
    const saved = listing().rules[0];

    assert.deepEqual(plain(rules.rule_params(1, courts, saved, { email: true })), { team_id: 1, folder_id: 3, email: true });
    // A place with no rule is made by what it sends, so nothing else can make it.
    assert.equal(rules.rule_params(1, { kind: 'site', feed_id: 74 }, null, { frequency: 'hour_1' }), null);
    assert.deepEqual(plain(rules.rule_params(1, { kind: 'site', feed_id: 74 }, null, { trigger: 'focus' })), { team_id: 1, feed_id: 74, trigger: 'focus' });
    // Teammates go only with Chosen, and Chosen never goes with nobody.
    assert.deepEqual(plain(rules.rule_params(1, courts, saved, { audience: 'everyone', user_ids: [25] })), { team_id: 1, folder_id: 3, audience: 'everyone' });
    assert.equal(rules.rule_params(1, courts, saved, { audience: 'chosen', user_ids: [] }), null);
});

test('the estimate says a day\'s notifications in whole sentences: one, none, about so many, and what keeps it down without naming a ceiling', () => {
    const rules = rules_only();
    const fmt = { number: (value, decimals) => value.toFixed(decimals), list: names => names.join(' and ') };
    const say = (answer, trigger) => plain(rules.estimate_sentences(Object.assign({ days: 30, site_count: 3, sites: [], liked_sites: [], limited_by: [] }, answer), trigger || 'every', fmt));

    // 0.96 shows as 1.0, which reads as one.
    assert.deepEqual(say({ per_day: 0.96 }), ['1.0 notification a day for each teammate, going by the stories of the last 30 days.']);
    assert.deepEqual(say({ per_day: 0 }), ['None of the stories of the last 30 days would have sent a notification.']);
    assert.deepEqual(say({ per_day: 14.4, approximate: true, limited_by: [{ limit: 'notify_hourly_limit', value: 10 }] }), [
        'About 14 notifications a day for each teammate, going by the stories of the last 30 days.',
        'The team\'s limit of 10 notifications an hour for each teammate keeps it down. The rest of each hour come in a summary for each site.',
    ]);
    assert.deepEqual(say({ per_day: 2, liked_sites: [{ feed_id: 69, feed_title: 'Balloon Juice' }], liked_site_count: 1 }, 'focus').slice(1),
        ['Every story from Balloon Juice is in Focus, since the team likes the whole site.']);
    assert.deepEqual(say({ site_count: 0, per_day: 0 }), ['No site here would send these notifications now.']);
});

test('who a rule reaches leaves out a teammate who turned it off, counts one who dropped a channel by what is left, and fails only where nothing would arrive', () => {
    const rules = rules_only();
    const reach = rules.rule_reach(checkup(), 1, null);

    // Courts: noor turned it off, priya dropped phone and her browser has nothing, the rest have nothing set up.
    assert.deepEqual([reach.count, reach.reaching], [4, 0]);
    assert.deepEqual(plain(reach.failing.map(failing => failing.person.username)), ['maya', 'devon', 'priya', 'jordan']);
    assert.deepEqual(plain(reach.choices.map(choice => [choice.person.username, choice.off, choice.channels])), [['priya', false, ['phone']], ['noor', true, []]]);
    assert.equal(rules.reach_sentence(reach), 'Reaching 0 of 4 teammates.');

    // jordan dropped phone and their browser works, so they are reached by what is left; devon dropped both channels,
    // so nothing comes to them, by their own choice.
    const ok = { state: 'ok', reason: null, as_of: null };
    const dropping = rules.rule_reach(checkup(answer => {
        answer.people[3].cells[1] = { cell: 'reached', state: 'ok', channels: { browser: ok }, dropped: ['phone'] };
        answer.people[1].cells[1] = { cell: 'reached', state: null, channels: {}, dropped: ['phone', 'browser'] };
    }), 1, null);
    assert.equal(rules.reach_sentence(dropping), 'Reaching 1 of 3 teammates.');

    // Everyone turned it off: nobody gets it.
    const nobody = rules.rule_reach(checkup(answer => answer.people.forEach(person => { person.cells[1] = { cell: 'turned_off' }; })), 1, null);
    assert.deepEqual([nobody.count, nobody.choices.length], [0, 5]);
    assert.equal(rules.reach_sentence(nobody), 'No teammate gets these notifications now.');
});

test('a team folder\'s banner says what its rule sends, how often and to whom, whose rule it is when a folder above holds it, and counts its reach as the editor does', () => {
    const rules = rules_only();
    const names = ids => ids.map(id => MEMBERS.find(member => member.user_id == id).username).join(' and ');
    const said = (folder_ids, title, changes) => {
        const line = rules.banner_line(listing(changes), checkup(), folder_ids, title, 'Harbor Dispatch', names);
        return plain(line.sentences.concat(line.reach ? [rules.reach_sentence(line.reach)] : []));
    };

    // Courts' own rule: noor turned it off, so it is for four.
    assert.deepEqual(said([3, 1], 'Courts'), ['Team notifications: only Focus stories, as they come.', 'For everyone who gets Courts.', 'Reaching 0 of 4 teammates.']);
    // Labor, inside Port and Shipping, has no rule of its own. Everyone is whoever gets Labor (apps/team/notify_rules.py
    // reached), while Assigned teammates are those of Port and Shipping, the rule's folder.
    assert.deepEqual(said([5, 4, 1], 'Labor'), ['Team notifications: every new story, in a summary every 6 hours.',
        'For everyone who gets Labor.', 'It is the rule of Port and Shipping.', 'Reaching 0 of 5 teammates.']);
    assert.deepEqual(said([5, 4, 1], 'Labor', answer => { answer.rules[2].audience = 'assigned'; }).slice(1, 3),
        ['For the teammates assigned to Port and Shipping.', 'It is the rule of Port and Shipping.']);
    // Competitors has none, and none above it.
    assert.deepEqual(said([8, 1], 'Competitors'), ['No team notifications.']);
    // An Off rule, seen from its own folder and from one inside it.
    const quiet = answer => { answer.rules[2].trigger = 'off'; };
    assert.deepEqual(said([5, 4, 1], 'Labor', quiet), ['Team notifications are off here, by the rule of Port and Shipping.']);
    assert.deepEqual(said([4, 1], 'Port and Shipping', quiet), ['Team notifications are off for Port and Shipping.']);
    // Chosen teammates are named.
    assert.deepEqual(said([2, 1], 'City Hall', answer => Object.assign(answer.rules[1], { audience: 'chosen', user_ids: [24, 25] })).slice(0, 2),
        ['Team notifications: every new story, in a summary every hour.', 'For devon and priya.']);
});

// team_notifications.test.js: a team site's team_notifications entry as the feed list gives it (contract section 3):
// Courts sends phones and browsers, optional, set by maya.
function entry(changes) {
    return Object.assign({
        rule_id: 1, place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] }, trigger: 'focus', frequency: 'immediately',
        channels: ['phone', 'browser'], dropped: [], off: false, required: false,
        set_by: { user_id: 23, username: 'maya' }, changed_by: null, required_by: null,
    }, changes);
}

test('a rule\'s block has a chip for each channel it names and no other, on unless the person dropped it, and a required rule\'s are all on and locked', () => {
    const rules = rules_only();
    const chips = view => plain(view.chips).map(chip => chip.channel + (chip.on ? '+' : '-') + (chip.locked ? 'L' : ''));
    assert.deepEqual(chips(rules.block_view(entry({ dropped: ['phone'] }))), ['phone-', 'browser+']);
    assert.deepEqual(chips(rules.block_view(entry({ channels: ['email'] }))), ['email+']);
    // priya dropped phone while Courts was optional; once required, choices don't count.
    const required = rules.block_view(entry({ dropped: ['phone'], off: true, required: true, required_by: { user_id: 24, username: 'devon' } }));
    assert.deepEqual(chips(required), ['phone+L', 'browser+L']);
    assert.equal(required.switch_on, true);
    assert.equal(required.off, false);
});

test('turning the last chip off turns the whole rule off with the chips kept, so turning it on brings them back as they were, and a required rule\'s controls send nothing', () => {
    const rules = rules_only();
    assert.deepEqual(plain(rules.choice_change(entry(), 'chip', 'phone')), { phone_off: true });
    // browser is the last chip on: the rule goes off and phone stays as priya left it.
    const last = entry({ dropped: ['phone'] });
    const sent = rules.choice_change(last, 'chip', 'browser');
    assert.deepEqual(plain(sent), { off: true });
    const after = rules.choice_applied(last, sent);
    assert.equal(rules.block_view(after).switch_on, false);
    assert.deepEqual(plain(rules.choice_change(after, 'switch')), { off: false });
    assert.deepEqual(plain(rules.block_view(rules.choice_applied(after, { off: false })).chips.map(chip => chip.on)), [false, true]);
    assert.deepEqual(plain(rules.choice_change(entry({ dropped: ['phone'] }), 'chip', 'phone')), { phone_off: false });
    // A rule with every channel dropped and not turned off takes them all back when switched on.
    assert.deepEqual(plain(rules.choice_change(entry({ dropped: ['phone', 'browser'] }), 'switch')), { off: false, phone_off: false, browser_off: false });
    const required = entry({ required: true, required_by: { user_id: 24, username: 'devon' } });
    assert.equal(rules.choice_change(required, 'chip', 'phone'), null);
    assert.equal(rules.choice_change(required, 'switch'), null);
    assert.equal(rules.choice_change(entry(), 'chip', 'email'), null);
});

test('the result line says what reaches the person on the site from every source, as its notification_types says, a dropped channel their own setting asks for included', () => {
    const rules = rules_only();
    const said = types => interpolate(rules.result_sentence(types).message, { site: 'Bayport County Superior Court' });
    // priya dropped phone from Courts, and her own setting asks for Android and email.
    assert.equal(said(['email', 'web', 'android']), 'You get Bayport County Superior Court on your phone, in your browser and by email.');
    assert.equal(said(['email', 'ios', 'android']), 'You get Bayport County Superior Court on your phone and by email.');
    assert.equal(said(['web']), 'You get Bayport County Superior Court in your browser.');
    assert.equal(said(undefined), 'No notifications from Bayport County Superior Court reach you.');
});

test('"From your team" lists each rule reaching the person once, however many sites it reaches them on, folders in the team\'s order', () => {
    const rules = rules_only();
    const city_hall = entry({ rule_id: 2, place: { kind: 'folder', folder_id: 2, folder_path: ['City Hall'] }, trigger: 'every', channels: ['phone'] });
    const site_rule = entry({ rule_id: 9, place: { kind: 'site', feed_id: 41 } });
    const listed = rules.rules_reaching_me([
        { id: 69, team_notifications: [entry()] }, { id: 459, team_notifications: [city_hall] },
        { id: 74, team_notifications: [entry()] }, { id: 41, team_notifications: [site_rule] },
        { id: 12, notification_types: ['email'] }, { id: 84, team_notifications: [] },
    ]);
    assert.deepEqual(plain(listed.map(listing => [listing.entry.rule_id, listing.feed_ids])), [[2, [459]], [1, [69, 74]], [9, [41]]]);
});
