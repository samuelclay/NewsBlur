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

    // reader_team.js make_rule_provenance draws these lines.
    const rule = dialog.place_rule(place());
    const fmt = { day: () => 'November 28', time: () => '9:20 AM' };
    const lines = context.NEWSBLUR.team_notifications.provenance(rule, new Date('2026-11-29T18:00:00Z'), fmt, dialog.notify_made_optional[rule.rule_id]);
    assert.deepEqual(plain(lines.slice(2).map(line => [line.message, line.values.username || null])), [
        ['Made optional by you just now.', null],
        ['%(username)s had made it required on %(date)s.', 'maya'],
    ]);
});
