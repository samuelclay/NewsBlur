const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_channels.test.js: the server's dates are UTC, so the tests run away from UTC to tell a date read as UTC from one
// read as local time.
process.env.TZ = 'America/Los_Angeles';

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));
const gettext = text => text;
const ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
const interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));
const utc = date => date.toISOString().replace(/\.\d+Z$/, 'Z');

// team_channels.test.js: Harbor Dispatch's teammates, as GET /team/ lists them.
const MEMBERS = [
    { user_id: 23, username: 'maya', role: 'owner' }, { user_id: 24, username: 'devon', role: 'manager' },
    { user_id: 25, username: 'priya', role: 'member' }, { user_id: 26, username: 'jordan', role: 'member' },
    { user_id: 27, username: 'noor', role: 'member' },
];

// team_channels.test.js: a stand in for $.make keeping each element's attributes, text and children, so a test reads
// what the dialog draws. find lists every element under it carrying a class.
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
    node.all = () => node.kids.filter(kid => typeof kid != 'string').flatMap(kid => [kid].concat(kid.all()));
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

// team_channels.test.js: the channels' rules (media/js/newsblur/common/team_channels.js) and the team dialog
// (media/js/newsblur/reader/reader_team.js) on the underscore the reader ships, with gettext's English.
function channels_context(user_id) {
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
        Intl: Intl,
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_channels.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

const channels_only = () => channels_context().NEWSBLUR.team_channels;

// team_channels.test.js: GET /team/channels as apps/team/views.py channels answers: Newsroom wall works and Courts and
// Transit post there, Transit's rule only posting there; Ops board is paused because its address is gone; Night desk
// has posted nothing yet.
function channel_list(changes) {
    const channel = fields => Object.assign({
        channel_id: 0, kind: 'webhook', name: '', address_hint: 'hooks.example.com …9wPa', status: 'active', paused_reason: null,
        paused_date: null, failures: 0, failing_since: null, last_post: null, last_accepted_date: null,
        connected_by: { user_id: 25, username: 'priya' }, connected_date: '2026-11-28T10:00:00Z',
        changed_by: { user_id: 25, username: 'priya' }, changed_date: '2026-11-28T10:00:00Z', rules: [], workspace_id: null, is_private: null,
    }, fields);
    const answer = {
        code: 1,
        channels: [
            channel({ channel_id: 31, name: 'Newsroom wall', last_post: { event: 'story', outcome: 'accepted', date: '2026-12-07T15:02:11Z' },
                last_accepted_date: '2026-12-07T15:02:11Z', rules: [
                    { rule_id: 1, place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] }, goes_with_channel: false },
                    { rule_id: 50, place: { kind: 'folder', folder_id: 6, folder_path: ['Transit'] }, goes_with_channel: true }] }),
            channel({ channel_id: 32, name: 'Ops board', status: 'paused', paused_reason: 'gone', paused_date: '2026-12-06T15:02:11Z', failures: 1,
                failing_since: '2026-12-06T15:02:11Z', last_post: { event: 'story', outcome: 'gone', date: '2026-12-06T15:02:11Z' },
                rules: [{ rule_id: 3, place: { kind: 'folder', folder_id: 4, folder_path: ['Port and Shipping'] }, goes_with_channel: false }] }),
            channel({ channel_id: 33, name: 'Night desk', connected_by: { user_id: 23, username: 'maya' } }),
        ],
        channels_limit: 20, can_change: true, slack_available: false, workspaces: [],
    };
    if (changes) changes(answer, channel);
    return answer;
}

// team_channels.test.js: GET /team/notifications's rules: Courts posts to Newsroom wall beside phones and browsers, and
// Transit's rule only posts there.
function rules_listing(changes) {
    const rule = (rule_id, folder_id, title, fields) => Object.assign({
        rule_id: rule_id, place: { kind: 'folder', folder_id: folder_id, folder_path: [title] }, trigger: 'every', audience: 'everyone',
        user_ids: [], phone: false, browser: false, email: false, frequency: 'immediately', required: false, required_by: null,
        required_date: null, set_by: { user_id: 23, username: 'maya' }, set_date: '2026-12-07T05:51:46Z', changed_by: null,
        changed_date: null, channel_ids: [], channels: [], reaches_you: true, choice: null,
    }, fields);
    const wall = { channel_id: 31, name: 'Newsroom wall', kind: 'webhook', status: 'active' };
    const answer = {
        code: 1,
        rules: [
            rule(1, 3, 'Courts', { trigger: 'focus', phone: true, browser: true, channel_ids: [31], channels: [wall] }),
            rule(2, 2, 'City Hall', { phone: true, frequency: 'hour_1', required: true }),
            rule(3, 4, 'Port and Shipping', { browser: true, frequency: 'hour_6', channel_ids: [32], channels: [{ channel_id: 32, name: 'Ops board', kind: 'webhook', status: 'paused' }] }),
            rule(50, 6, 'Transit', { channel_ids: [31], channels: [wall] }),
        ],
        limits: {}, can_set_limits: true,
    };
    if (changes) changes(answer);
    return answer;
}

// team_channels.test.js: the team dialog on its Notifications tab, its drawing and requests replaced so a test answers
// each one. fields stands in for the tab's text fields, by their data-draft.
function channels_dialog(options) {
    options = options || {};
    const user_id = options.user_id || 23;
    const context = channels_context(user_id);
    const sent = [];
    const reads = { channels: [], listing: [], checkup: [], picker: [] };
    const timers = [];
    const fields = {};
    const heard = { feed_notifications: 0, forgotten: 0, left_for: [] };
    context.$ = Object.assign(selector => {
        const match = String(selector).match(/data-draft="([^"]+)"/);
        return (match && fields[match[1]]) || { length: 0, val: () => '', removeAttr() { return this; }, replaceWith() {} };
    }, { make: element, trim: value => String(value).trim(), favicon_el: () => null });
    context.setTimeout = (callback, wait) => { timers.push({ callback, wait }); return timers.length; };
    const role = (MEMBERS.find(member => member.user_id === user_id) || {}).role;
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: options.team === undefined ? { id: 1, name: 'Harbor Dispatch', status: 'active', role: role, members: MEMBERS } : options.team,
        notify: { listing: rules_listing(options.rules), checkup: null, loading: false, again: false, error: null, checkup_error: null, paused: null, as_of: null },
        notify_view: { layout: 'folders', detail: null },
        notify_test: null,
        team_channels: { listing: options.listing === undefined ? null : options.listing, loading: false, again: false, unavailable: false, error: null },
        channel_view: { sheet: null, editing: null, tests: {}, folder_pending: {}, landing_sentence: null },
        slack_landing: options.landing || null,
        folders: { listing: options.folders || null, loading: false },
        active_tab: 'notifications',
        busy: {}, errors: {}, drafts: {}, activity: {}, pending: {}, rule_error_row: {}, notify_made_optional: {}, rule_drafts: {},
        confirming: null,
        render() {},
        set_status() {},
        load_folders() {},
        leave_for(address) { heard.left_for.push(address); },
        model: {
            team_action: (action, params, success, failure) => sent.push({ action, params: plain(params), success, failure }),
            fetch_team() {},
            fetch_team_channels: (team_id, success, failure) => reads.channels.push({ team_id, success, failure }),
            fetch_team_slack_channels: (team_id, workspace_id, refresh, success, failure) => reads.picker.push({ workspace_id, refresh, success, failure }),
            fetch_team_notifications: (team_id, success, failure) => reads.listing.push({ success, failure }),
            fetch_team_notifications_checkup: (team_id, success, failure) => reads.checkup.push({ success, failure }),
            refresh_feed_notifications: () => { heard.feed_notifications += 1; },
            forget_team_notify_summary: () => { heard.forgotten += 1; },
            take_feed_notifications() {},
        },
    });
    // team_channels.test.js: a text field holding what was typed, as render's capture_drafts keeps it.
    const type = (key, value) => {
        const field = { length: 1, typed: value, kept: true, val: () => field.typed, removeAttr() { field.kept = false; return field; } };
        fields[key] = field;
        dialog.drafts[key] = value;
        return field;
    };
    const run_timers = () => { const due = timers.splice(0); due.forEach(timer => timer.callback()); return due; };
    return { context, dialog, sent, reads, timers, run_timers, type, heard, channels: context.NEWSBLUR.team_channels };
}

const fmt = {
    day: date => date.toLocaleDateString('en-US', { month: 'long', day: 'numeric' }),
    time: date => date.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }),
};
const NOW = new Date('2026-12-07T20:00:00Z');

// ===========
// = Part A  =
// ===========

test('a server with no channel key draws no Channels group, and an account on no team asks for no channels', () => {
    const { dialog, reads } = channels_dialog();
    dialog.load_channels();
    reads.channels[0].failure({ code: -1, reason: 'channels_unavailable', message: 'Posting to channels isn\'t available right now.' });
    assert.equal(dialog.make_channels_group(), null);
    // "Also post to" shows only what a rule already names, so it can be taken off.
    const place = { kind: 'folder', folder_id: 2, key: 'folder:2' };
    assert.equal(dialog.make_rule_post_row(place, rules_listing().rules[1]), null);

    const lone = channels_dialog({ team: null });
    lone.dialog.load_channels();
    lone.dialog.load_notifications();
    assert.equal(lone.reads.channels.length, 0);
});

test('every teammate, whatever their role, gets every channel control, and a lapsed team only removes', () => {
    const controls = user_id => {
        const { dialog } = channels_dialog({ user_id: user_id, listing: channel_list() });
        const group = dialog.make_channels_group();
        return group.all().flatMap(node => node.classes()).filter(name => /^NB-team-channel-(test|try|rename|reconnect|roll|choose-folders|remove|add)$/.test(name)).sort();
    };
    const owner = controls(23);
    assert.ok(owner.includes('NB-team-channel-add') && owner.includes('NB-team-channel-roll') && owner.includes('NB-team-channel-try'));
    assert.deepEqual(controls(24), owner);
    assert.deepEqual(controls(25), owner);

    const { dialog } = channels_dialog({ user_id: 25, listing: channel_list(answer => { answer.can_change = false; }) });
    const lapsed = dialog.make_channels_group().all().flatMap(node => node.classes()).filter(name => /^NB-team-channel-(test|try|rename|reconnect|roll|add|remove)$/.test(name));
    assert.deepEqual([...new Set(lapsed)], ['NB-team-channel-remove']);
});

test('a channel\'s state reads the server\'s words: paused with why and what mends it, failing, working, nothing yet, and never a raw word', () => {
    const channels = channels_only();
    const sentence = (fields, workspace) => channels.channel_state(Object.assign({ name: '#courts-alerts', kind: 'webhook', status: 'active', failures: 0, last_post: null }, fields), workspace || null, NOW, fmt);
    const said = state => state.lines.map(line => interpolate(line.message, line.values)).join(' ');

    const gone = sentence({ status: 'paused', paused_reason: 'gone', paused_date: '2026-12-06T15:00:00Z' });
    assert.equal(gone.tone, 'bad');
    assert.equal(said(gone), 'Paused on December 6. Its address answered that it is gone. Give it a new address with Reconnect.');
    const workspace = { workspace_id: 4, name: 'Harbor Dispatch', status: 'working' };
    assert.match(said(sentence({ kind: 'slack', status: 'paused', paused_reason: 'restricted', paused_date: '2026-12-07T19:00:00Z' }, workspace)),
        /^Paused today at 11:00 AM\. The Harbor Dispatch Slack doesn't let apps post in #courts-alerts\./);
    const failing = sentence({ failures: 3, failing_since: '2026-12-07T17:12:00Z', last_post: { event: 'story', outcome: 'http_404', date: '2026-12-07T19:00:00Z' } });
    assert.equal(failing.tone, 'wait');
    assert.equal(said(failing), 'Failing since 9:12 AM. NewsBlur keeps trying. The last story post didn\'t go through. The address refused it with status 404.');
    const working = sentence({ last_post: { event: 'story', outcome: 'accepted', date: '2026-12-07T19:56:00Z' }, last_accepted_date: '2026-12-07T19:56:00Z' });
    assert.deepEqual([working.tone, said(working)], ['good', 'Working. Last post went through today at 11:56 AM.']);
    assert.deepEqual([sentence({}).tone, said(sentence({}))], ['none', 'Nothing posted yet.']);

    // A reason or an outcome the server adds later reads as a sentence, never as its word.
    for (const word of ['teapot_reason', 'http_9x9', 'brand_new_outcome']) {
        const paused = said(sentence({ status: 'paused', paused_reason: word, paused_date: '2026-12-06T15:00:00Z' }));
        const last = said(sentence({ failures: 1, failing_since: '2026-12-07T17:12:00Z', last_post: { event: 'test', outcome: word, date: '2026-12-07T19:00:00Z' } }));
        assert.ok(!paused.includes(word) && !last.includes(word), word);
    }
});

test('a webhook\'s secret shows once, from the answer that made it, and is kept nowhere once its sheet closes or the tab is left', () => {
    const { dialog, sent, type, reads } = channels_dialog({ listing: channel_list() });
    dialog.open_add_channel();
    assert.equal(dialog.channel_view.sheet.kind, 'webhook');
    type('webhook_name', 'Wall two');
    type('webhook_address', 'https://wall.example.com/in');
    dialog.create_webhook();
    assert.deepEqual(sent[0].params, { team_id: 1, name: 'Wall two', address: 'https://wall.example.com/in' });
    const secret = 'made-up-words-for-the-secret';
    sent[0].success(channel_list(answer => { answer.channels.push(Object.assign({}, answer.channels[2], { channel_id: 40, name: 'Wall two' })); answer.channel_id = 40; answer.secret = secret; }));
    const sheet = dialog.make_channels_group();
    const drawn = sheet.all().filter(node => node.attrs.value === secret || node.own.includes(secret));
    assert.equal(drawn.length, 1);
    assert.ok(!JSON.stringify(dialog.team_channels).includes(secret));

    dialog.close_channel_sheet();
    assert.ok(!JSON.stringify(dialog.channel_view).includes(secret));
    assert.ok(!dialog.make_channels_group().all().some(node => node.attrs.value === secret));

    // A list answer never shows a secret, even one that carried it.
    dialog.load_channels();
    reads.channels[0].success(channel_list(answer => { answer.secret = secret; }));
    assert.equal(dialog.channel_view.sheet, null);
    assert.ok(!JSON.stringify(dialog.team_channels).includes(secret));
});

test('a refused webhook shows the server\'s words under the field it is about, and a refused name puts the saved name back', () => {
    const { dialog, sent, type } = channels_dialog({ listing: channel_list() });
    dialog.open_channel_sheet({ kind: 'webhook' });
    type('webhook_name', 'Wall two');
    type('webhook_address', 'http://10.0.0.4/in');
    dialog.create_webhook();
    sent[0].success({ code: -1, reason: 'address_not_public', message: 'That address isn\'t on the public internet.' });
    assert.deepEqual([dialog.errors['channel_webhook:address'], dialog.errors['channel_webhook:name'], dialog.errors.channel_webhook],
        ['That address isn\'t on the public internet.', undefined, undefined]);

    dialog.edit_channel(31, 'rename');
    const field = type('channel_rename:31', '');
    dialog.save_channel_edit(31, 'rename');
    assert.deepEqual(sent[1].params, { team_id: 1, channel_id: 31, name: '' });
    sent[1].success({ code: -1, reason: 'invalid_channel_name', message: 'Give the channel a name.' });
    assert.equal(dialog.errors['channel_rename:31'], 'Give the channel a name.');
    assert.deepEqual([field.kept, 'channel_rename:31' in dialog.drafts], [false, false]);
    assert.equal(dialog.team_channels.listing.channels[0].name, 'Newsroom wall');
});

test('removing a channel asks in its row first, naming the places that stop and the rule that goes, and sends nothing until Remove', () => {
    const { dialog, sent, heard, reads } = channels_dialog({ listing: channel_list() });
    dialog.ask_channel(31, 'channel_remove', 'channel-remove-yes');
    assert.equal(sent.length, 0);
    const confirm = dialog.make_channels_group().find('NB-team-confirm')[0];
    assert.equal(confirm.text(), 'Remove Newsroom wall?Courts and Transit post their stories there, and stop. ' +
        'Transit\'s rule only posted to Newsroom wall, so it goes too. Anyone on the team can add the channel again.Remove Newsroom wallCancel');
    // One place, and no rule going.
    dialog.ask_channel(32, 'channel_remove', 'channel-remove-yes');
    assert.match(dialog.make_channels_group().find('NB-team-confirm')[0].text(), /Port and Shipping posts its stories there, and stops\. Anyone on the team/);
    // Esc closes it, sending nothing.
    dialog.step_back();
    assert.equal(dialog.confirming, null);
    assert.equal(sent.length, 0);

    dialog.ask_channel(31, 'channel_remove', 'channel-remove-yes');
    dialog.remove_team_channel(31);
    assert.deepEqual(sent[0].params, { team_id: 1, channel_id: 31 });
    sent[0].success(channel_list(answer => { answer.channels.shift(); }));
    // The rules may have changed, so the tab reads them again, the banner asks again and the feed list's settings follow.
    assert.deepEqual([reads.listing.length, heard.forgotten, heard.feed_notifications], [1, 1, 1]);
    assert.equal(dialog.confirming, null);
});

test('a test post is read again every 2 seconds until its outcome shows, at most 30 seconds, and too soon says when to try again', () => {
    const { dialog, sent, reads, timers, run_timers } = channels_dialog({ listing: channel_list() });
    dialog.send_channel_test(33);
    assert.deepEqual(sent[0].params, { team_id: 1, channel_id: 33 });
    sent[0].success(channel_list());
    assert.equal(timers[0].wait, 2000);
    // Two reads with nothing yet, then the test shows.
    run_timers();
    reads.channels[0].success(channel_list());
    run_timers();
    reads.channels[1].success(channel_list(answer => { answer.channels[2].last_post = { event: 'test', outcome: 'http_500', date: '2026-12-07T20:00:04Z' }; }));
    assert.equal(dialog.channel_view.tests[33].state, 'landed');
    assert.equal(timers.length, 0);
    const line = dialog.make_channels_group().find('NB-team-channel-test-line')[0].text();
    assert.match(line, /^Test post sent .*\. The address refused it with status 500\.$/);

    // One that never shows is read for 30 seconds, then let be.
    const later = channels_dialog({ listing: channel_list() });
    later.dialog.send_channel_test(33);
    later.sent[0].success(channel_list());
    let read_count = 0;
    while (later.timers.length && read_count < 40) {
        assert.equal(later.timers[0].wait, 2000);
        later.run_timers();
        later.reads.channels[read_count].success(channel_list());
        read_count += 1;
    }
    assert.equal(read_count, 15);
    assert.equal(later.dialog.channel_view.tests[33].state, 'waited');

    // Too soon says when to try again, in the reader's own time.
    const soon = channels_dialog({ listing: channel_list() });
    soon.dialog.send_channel_test(31);
    soon.sent[0].success({ code: -1, reason: 'channel_test_too_soon', message: 'A test post went there less than a minute ago.', retry_date: utc(new Date(Date.now() + 40000)) });
    assert.match(soon.dialog.errors['channel:31'], /^A test post went there less than a minute ago\. Try again at .+\.$/);
    assert.equal(soon.timers.length, 0);
});

// ===========
// = Part B  =
// ===========

// team_channels.test.js: the list once the team connected its Harbor Dispatch Slack: #courts-alerts, where Courts
// posts, and the private #legal-desk, where Transit posts. Transit's rule posts only to those two channels and sends to
// no teammate, so neither channel alone takes it (goes_with_channel false), but disconnecting the workspace does.
function slack_list(changes) {
    return channel_list((answer, channel) => {
        answer.slack_available = true;
        answer.workspaces = [{ workspace_id: 4, name: 'Harbor Dispatch', status: 'working', connected_by: { user_id: 25, username: 'priya' },
            connected_date: '2026-12-05T10:00:00Z', revoked_date: null, channel_ids: [41, 42] }];
        answer.channels.push(
            channel({ channel_id: 41, kind: 'slack', name: '#courts-alerts', address_hint: '', workspace_id: 4, is_private: false, rules: [
                { rule_id: 1, place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] }, goes_with_channel: false },
                { rule_id: 50, place: { kind: 'folder', folder_id: 6, folder_path: ['Transit'] }, goes_with_channel: false }] }),
            channel({ channel_id: 42, kind: 'slack', name: '#legal-desk', address_hint: '', workspace_id: 4, is_private: true, rules: [
                { rule_id: 50, place: { kind: 'folder', folder_id: 6, folder_path: ['Transit'] }, goes_with_channel: false }] }));
        if (changes) changes(answer);
    });
}

const slack_rules = () => rules_listing(answer => {
    const transit = answer.rules.find(rule => rule.rule_id == 50);
    transit.channel_ids = [41, 42];
});

test('coming back from Slack opens this team\'s workspace in the picker, never another team\'s, says what a cancel or a failure means, and leaves no trace in the address', () => {
    const channels = channels_only();
    const query = search => name => new URLSearchParams(search).get(name);
    assert.deepEqual(plain(channels.slack_landing(query('?next=team&team_tab=notifications&slack=4'))), { kind: 'workspace', workspace_id: 4 });
    assert.equal(channels.slack_landing(query('?next=team&team_tab=notifications')), null);
    assert.equal(channels.tidied_address('/', '?next=team&team_tab=notifications&slack=failed&reason=expired', ''), '/');
    assert.equal(channels.tidied_address('/site/12', '?next=team&slack=4&story=abc', '#x'), '/site/12?story=abc#x');

    const { dialog, reads } = channels_dialog({ landing: { kind: 'workspace', workspace_id: 4 }, rules: answer => answer });
    dialog.load_channels();
    reads.channels[0].success(slack_list());
    assert.deepEqual([dialog.channel_view.sheet.kind, dialog.channel_view.sheet.workspace_id, reads.picker.length], ['picker', 4, 1]);
    assert.equal(dialog.slack_landing, null);

    const other = channels_dialog({ landing: { kind: 'workspace', workspace_id: 99 } });
    other.dialog.load_channels();
    other.reads.channels[0].success(slack_list());
    assert.deepEqual([other.dialog.channel_view.sheet, other.reads.picker.length], [null, 0]);

    const failed = channels_dialog({ landing: { kind: 'failed', reason: 'expired' } });
    failed.dialog.load_channels();
    failed.reads.channels[0].success(slack_list());
    assert.equal(failed.dialog.channel_view.landing_sentence, 'Slack didn\'t connect: more than 10 minutes passed since Add to Slack. Try again.');
    assert.equal(channels.landing_sentence({ kind: 'failed', reason: 'never_heard_of_it' }), 'Slack didn\'t connect. Try again.');
});

test('the picker lists exactly the channels Slack listed, finds one however its name is typed, and a channel the team has already can\'t be picked again', () => {
    const { dialog, reads, sent } = channels_dialog({ listing: slack_list() });
    dialog.open_slack_picker(4);
    reads.picker[0].success({ code: 1, workspace_id: 4, more: true, channels: [
        { slack_channel_id: 'C01', name: '#courts-alerts', is_private: false, members: 12, channel_id: 41 },
        { slack_channel_id: 'C02', name: '#Photo-Desk', is_private: false, members: 1, channel_id: null },
        { slack_channel_id: 'G01', name: '#legal-desk', is_private: true, members: null, channel_id: null }] });
    const rows = () => dialog.make_channels_group().find('NB-team-slack-pick');
    assert.deepEqual(rows().map(row => [row.attrs['data-slack-channel-id'], !!row.attrs.disabled]), [['C01', true], ['C02', false], ['G01', false]]);
    assert.match(rows()[1].text(), /^Photo-Desk1 member$/);
    assert.match(dialog.make_channels_group().text(), /Slack has more channels than NewsBlur reads at once/);

    dialog.channel_view.sheet.query = '#photo';
    assert.deepEqual(rows().map(row => row.attrs['data-slack-channel-id']), ['C02']);
    dialog.channel_view.sheet.query = 'DESK';
    assert.deepEqual(rows().map(row => row.attrs['data-slack-channel-id']), ['C02', 'G01']);

    // Refresh the list reads Slack again past the minute the server keeps it.
    dialog.open_slack_picker(4, true);
    assert.equal(reads.picker[1].refresh, true);
    // Picking goes on to "Which folders post here?".
    dialog.pick_slack_channel('C02');
    assert.deepEqual(sent[0].params, { team_id: 1, workspace_id: 4, slack_channel_id: 'C02' });
    sent[0].success(slack_list(answer => { answer.channel_id = 43; }));
    assert.deepEqual(plain(dialog.channel_view.sheet), { kind: 'folders', channel_id: 43 });
});

test('disconnecting Slack asks first, naming each channel with its places and every rule that goes, one posting only to two of its channels too, and sends nothing until Disconnect', () => {
    const { dialog, sent, heard } = channels_dialog({ listing: slack_list() });
    dialog.notify.listing = slack_rules();
    dialog.confirming = 'slack_disconnect:4';
    const confirm = dialog.make_channels_group().find('NB-team-confirm')[0];
    assert.equal(sent.length, 0);
    assert.equal(confirm.text(), 'Disconnect the Harbor Dispatch Slack?Its 2 channels stop getting posts: #courts-alerts (Courts, Transit) and ' +
        '#legal-desk (Transit). Transit\'s rule only posted to Slack, so it goes too. Anyone on the team can add it again.DisconnectCancel');
    dialog.disconnect_slack(4);
    assert.deepEqual([sent[0].action, sent[0].params], ['channels/slack/disconnect', { team_id: 1, workspace_id: 4 }]);
    sent[0].success(channel_list());
    assert.deepEqual([dialog.confirming, heard.feed_notifications, heard.forgotten], [null, 1, 1]);
});

test('on a Slack workspace NewsBlur was removed from, Send a test post and Try again say why and send nothing, and Reconnect Slack goes to the server\'s start address', () => {
    const revoked = slack_list(answer => {
        answer.workspaces[0].status = 'revoked';
        answer.workspaces[0].revoked_date = '2026-12-07T15:00:00Z';
        answer.channels[3] = Object.assign({}, answer.channels[3], { status: 'paused', paused_reason: 'revoked', paused_date: '2026-12-07T15:00:00Z' });
    });
    const { dialog, sent, heard } = channels_dialog({ listing: revoked });
    dialog.send_channel_test(42);
    dialog.try_channel_again(41);
    assert.equal(sent.length, 0);
    assert.equal(dialog.errors['channel:42'], 'NewsBlur was removed from the Harbor Dispatch Slack. Reconnect Slack to post here again.');
    assert.equal(dialog.errors['channel:41'], 'NewsBlur was removed from the Harbor Dispatch Slack. Reconnect Slack to post here again.');
    const group = dialog.make_channels_group();
    assert.equal(group.find('NB-team-slack-add-channel').length, 0);
    assert.equal(group.find('NB-team-slack-reconnect').length, 1);
    dialog.start_slack();
    assert.deepEqual(heard.left_for, ['/team/channels/slack/start?team_id=1']);

    // With Slack not offered there is no Slack control at all, and "Add a channel" is the webhook's form.
    const off = channels_dialog({ listing: slack_list(answer => { answer.slack_available = false; }) });
    const controls = off.dialog.make_channels_group().all().flatMap(node => node.classes()).filter(name => /^NB-team-slack-/.test(name));
    assert.deepEqual(controls, []);
    off.dialog.open_add_channel();
    assert.equal(off.dialog.channel_view.sheet.kind, 'webhook');
});

// ===========
// = Part C  =
// ===========

// team_channels.test.js: a place in the rule editor, as reader_team.js folder_place makes it.
const folder_place = (folder_id, title) => ({ kind: 'folder', folder_id: folder_id, key: 'folder:' + folder_id, folder: { id: folder_id, title: title }, title: title });

test('"Also post to" sends the rule\'s whole channel list in the list\'s order, none as one empty value, and a save of another field never sends its channels', () => {
    const { dialog, sent } = channels_dialog({ listing: channel_list() });
    const courts = folder_place(3, 'Courts');
    const chips = dialog.make_rule_post_row(courts, dialog.place_rule(courts)).find('NB-team-channel-post-input');
    assert.deepEqual(chips.map(chip => [chip.attrs['data-channel-id'], chip.attrs.checked]), [[31, true], [32, false], [33, false]]);
    // Ops board's chip says it is paused.
    assert.match(dialog.make_rule_post_row(courts, dialog.place_rule(courts)).find('NB-team-channel-post-chip')[1].text(), /Ops boardPaused$/);

    dialog.toggle_rule_post(courts, 33);
    assert.deepEqual(sent[0].params, { team_id: 1, folder_id: 3, channel_ids: [31, 33] });
    sent[0].success(rules_listing(answer => { answer.rules[0].channel_ids = [31, 33]; }));

    dialog.toggle_rule_post(courts, 31);
    sent[1].success(rules_listing(answer => { answer.rules[0].channel_ids = [33]; }));
    dialog.toggle_rule_post(courts, 33);
    assert.deepEqual(sent[2].params, { team_id: 1, folder_id: 3, channel_ids: '' });
    sent[2].success(rules_listing(answer => { answer.rules[0].channel_ids = []; }));

    dialog.pick_rule_frequency(courts, 'hour_6');
    assert.deepEqual(sent[3].params, { team_id: 1, folder_id: 3, frequency: 'hour_6' });

    // With no channel it is one line with "Add a channel".
    const none = channels_dialog({ listing: channel_list(answer => { answer.channels = []; }) });
    const row = none.dialog.make_rule_post_row(folder_place(2, 'City Hall'), none.dialog.place_rule(folder_place(2, 'City Hall')));
    assert.equal(row.text(), 'Also post toNo channel is connected yet.Add a channel');
});

test('a rule that sends to no teammate but posts to a channel says where it posts, never "Sent nowhere", in its sentences, the editor and a folder\'s banner, with one channel singular', () => {
    const { dialog, context } = channels_dialog({ listing: channel_list() });
    const team_notifications = context.NEWSBLUR.team_notifications;
    const transit = rules_listing().rules[3];
    const said = team_notifications.rule_sentences(transit, () => '').join(' ');
    assert.equal(said, 'Every new story. Posted only to the channel Newsroom wall, and sent to no teammate. Each story arrives as it comes.');
    const two = Object.assign({}, transit, { channels: transit.channels.concat([{ channel_id: 33, name: 'Night desk', kind: 'webhook', status: 'active' }]) });
    assert.match(team_notifications.rule_sentences(two, () => '').join(' '), /Posted only to the channels Newsroom wall and Night desk, and sent to no teammate\./);
    const courts = team_notifications.rule_sentences(rules_listing().rules[0], () => '').join(' ');
    assert.match(courts, /^Only Focus stories\. Sent to phones and browsers\. Also posted to the channel Newsroom wall\. Each story/);

    const how = dialog.make_rule_how_row(folder_place(6, 'Transit'), transit).text();
    assert.ok(!how.includes('Nothing is sent until a way to send them is chosen.'));
    assert.match(how, /No teammate gets them\. They only post to the channels chosen below\./);

    const banner = team_notifications.banner_line(rules_listing(), null, [6, 1], 'Transit', 'Harbor Dispatch', () => '');
    assert.deepEqual(plain(banner.sentences), ['Team notifications: every new story, as it comes.', 'Posted only to the channel Newsroom wall, and sent to no teammate.']);
});

test('"Which folders post here?" adds the channel to a folder\'s rule, gives a folder with no rule one that only posts there, removes a rule left posting nowhere, and shows a refusal at its chip', () => {
    const folders = { folders: [
        { id: 1, parent_id: null, title: 'Harbor Dispatch' }, { id: 2, parent_id: 1, title: 'City Hall' },
        { id: 3, parent_id: 1, title: 'Courts' }, { id: 6, parent_id: 1, title: 'Transit' }, { id: 7, parent_id: 1, title: 'Schools' }] };
    const { dialog, sent, reads } = channels_dialog({ listing: channel_list(), folders: folders });
    dialog.open_channel_folders(33);
    const chips = () => dialog.make_channels_group().find('NB-team-channel-folder-input').map(chip => [chip.attrs['data-folder-id'], chip.attrs.checked]);
    assert.deepEqual(chips(), [[1, false], [2, false], [3, false], [6, false], [7, false]]);

    dialog.toggle_folder_post(33, 2, true);
    assert.deepEqual(sent[0].params, { team_id: 1, folder_id: 2, channel_ids: [33] });
    // The chip shows the choice while it is out.
    assert.deepEqual(chips()[1], [2, true]);
    dialog.toggle_folder_post(33, 7, true);
    assert.deepEqual(sent[1].params, { team_id: 1, folder_id: 7, trigger: 'every', phone: false, browser: false, email: false, channel_ids: [33] });
    sent[1].success({ code: -1, reason: 'notifications_inactive', message: 'The team\'s plan has ended.' });
    assert.deepEqual(chips()[4], [7, false]);
    assert.match(dialog.make_channels_group().find('NB-team-channel-chip-error')[0].text(), /^Schools: The team's plan has ended\.$/);

    // Transit's rule only posts to Newsroom wall, so clearing it there removes the rule.
    dialog.toggle_folder_post(31, 6, false);
    assert.deepEqual([sent[2].action, sent[2].params], ['notifications/rule/delete', { team_id: 1, rule_id: 50 }]);
    sent[2].success(rules_listing(answer => { answer.rules.pop(); }));
    assert.equal(reads.listing.length, 1);
});

test('a rule\'s Activity entry ends its own sentence before the sentences naming its channels, and one with no channel change reads as before', () => {
    const { context } = channels_dialog();
    const message = details => context.NEWSBLUR.ReaderTeam.activity_message(Object.assign({ actor: 'priya' }, details), MEMBERS).message;
    const place = { folder_id: 3, folder_path: ['Courts'], rule_id: 1 };
    assert.equal(message({ action: 'notification_rule_changed', details: Object.assign({ changes: { channel_ids: [[31], [41]] }, channels_added: ['#courts-alerts'], channels_removed: ['Newsroom wall'] }, place) }),
        '%(actor)s changed how the notifications for %(place)s are sent. They now also post to %(channels_added)s. They no longer post to %(channels_removed)s.');
    assert.equal(message({ action: 'notification_rule_created', details: Object.assign({ trigger: 'focus', required: false, channels_added: ['#courts-alerts'] }, place) }),
        '%(actor)s turned on notifications for Focus stories in %(place)s. They also post to %(channels_added)s.');
    assert.equal(message({ action: 'notification_rule_changed', details: Object.assign({ changes: { frequency: ['immediately', 'hour_1'] } }, place) }),
        '%(actor)s changed how often the notifications for %(place)s are sent');
});

test('the channel and Slack Activity entries join the names they list as the dialog\'s sentences do, "Courts and Transit"', () => {
    const { context } = channels_dialog();
    const entry = (action, details) => context.NEWSBLUR.ReaderTeam.activity_message({ action: action, actor: 'jordan', details: details }, MEMBERS).values;
    const places = [{ rule_id: 1, folder_id: 3, folder_path: ['Courts'], rule_deleted: false }, { rule_id: 50, folder_id: 6, folder_path: ['Transit'], rule_deleted: true }];
    const removed = entry('channel_removed', { channel_id: 31, name: 'Newsroom wall', kind: 'webhook', places: places });
    assert.deepEqual([removed.places, removed.gone], ['Courts and Transit', 'Transit']);
    const disconnected = entry('slack_disconnected', { workspace_id: 4, name: 'Harbor Dispatch', channels: ['#courts-alerts', '#transit-desk'], places: places });
    assert.deepEqual([disconnected.channels, disconnected.places], ['#courts-alerts and #transit-desk', 'Courts and Transit']);
    const changed = entry('notification_rule_changed', Object.assign({ changes: { channel_ids: [[], [41, 42]] }, channels_added: ['#courts-alerts', '#legal-desk'] }, places[0]));
    assert.equal(changed.channels_added, '#courts-alerts and #legal-desk');
});

test('signed out, the team dialog\'s address opens nothing and asks nothing, and signing in carries on to the same tab', () => {
    const page = (signed_in, team_tab) => {
        const heard = { opened: [], asked: [], next: [] };
        const recorder = list => new Proxy({}, { get: (target, name) => (...args) => { list.push(name); } });
        const query = { next: 'team', team_tab: team_tab };
        const context = {
            NEWSBLUR: { Views: {}, Globals: { is_authenticated: signed_in }, reader: recorder(heard.opened), assets: recorder(heard.asked),
                ReaderTeamJoin: recorder(heard.opened), team_plans: { refusal_dialog: () => null } },
            Backbone: { View: { extend: proto => ({ prototype: proto }) } },
            console: { log() {} },
            window: { history: { replaceState() {} }, location: { pathname: '/', search: '?next=team', hash: '' } },
            _: null,
        };
        context.$ = Object.assign(selector => ({ val: value => heard.next.push([selector, value]) }), { getQueryString: name => query[name] || null });
        vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
        vm.runInNewContext(read('media/js/newsblur/common/team_channels.js'), context);
        vm.runInNewContext(read('media/js/newsblur/views/feed_list_view.js'), context);
        context.NEWSBLUR.Views.FeedList.prototype.load_url_next_param.call({}, false);
        return heard;
    };
    const signed_out = page(false, 'notifications');
    assert.deepEqual([signed_out.opened, signed_out.asked], [[], []]);
    assert.deepEqual(signed_out.next, [['form input[type="hidden"][name="next"]', '/?next=team&team_tab=notifications']]);
    // Only a tab's name goes on to the form.
    assert.deepEqual(page(false, 'notifications&next=premium').next[0][1], '/?next=team');
    // Signed in, the address opens the dialog as before.
    assert.deepEqual(page(true, 'notifications').opened, ['open_team_modal']);
});

test('an Activity entry for a test notification that names nobody it went to reads as a whole sentence', () => {
    const { context } = channels_dialog();
    const entry = context.NEWSBLUR.ReaderTeam.activity_message({ action: 'notification_test_sent', actor: 'priya', details: { test_id: 4, everyone: false, user_ids: [], usernames: [] } }, MEMBERS);
    assert.equal(entry.message, '%(actor)s sent a test notification to teammates');
});
