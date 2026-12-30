const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_alerts.test.js: pure rules (media/js/newsblur/common/team_alerts.js) and DOM/integration checks for
// Step 19 Alerts and delivery across team_notifications.js, team_channels.js, assetmodel.js, reader_team.js,
// and views/team_notify_yours_view.js.
process.env.TZ = 'America/Los_Angeles';

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));
const gettext = text => text;
const ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
const interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

const MEMBERS = [
    { user_id: 23, username: 'maya', role: 'owner' },
    { user_id: 25, username: 'priya', role: 'member' },
    { user_id: 26, username: 'jordan', role: 'member' },
];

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
    node.addClass = name => {
        node.attrs.className = ((node.attrs.className || '') + ' ' + name).trim();
        return node;
    };
    node.toggleClass = (name, on) => {
        node.attrs.className = node.classes().filter(each => each && each != name).concat(on ? [name] : []).join(' ');
        return node;
    };
    node.empty = () => { node.kids = []; node.own = ''; return node; };
    node.append = value => { take(value); return node; };
    node.classes = () => String(node.attrs.className || '').split(/\s+/).filter(Boolean);
    node.find = class_name => node.kids.filter(kid => kid && typeof kid != 'string').flatMap(kid =>
        (kid.classes().includes(class_name) ? [kid] : []).concat(kid.find(class_name)));
    node.all = () => node.kids.filter(kid => kid && typeof kid != 'string').flatMap(kid => [kid].concat(kid.all()));
    const add = items => [].concat(items).flat(Infinity).forEach(item => { if (item || item === 0) node.kids.push(item); });
    const take = value => {
        if (typeof value == 'string') node.own += value;
        else if (Array.isArray(value)) add(value);
        else if (value && value.tag) add([value]);
        else if (value) Object.assign(node.attrs, value);
    };
    take(attributes);
    if (children !== undefined) take(children);
    return node;
}

function alerts_context(user_id) {
    const chain = new Proxy(function () {}, {
        get: (target, key) => (key === 'length' ? 0 : key === Symbol.toPrimitive ? () => 0 : chain),
        apply: () => chain,
    });
    const context = vm.createContext({
        NEWSBLUR: {
            Views: {},
            Modal: function () {},
            Globals: { is_authenticated: true, user_id: user_id || 25 },
            Preferences: {},
            reader: { make_feed_title_in_stories: () => {} },
            utils: {
                interpolate_nodes: (message, nodes) => [message.replace(/%\((\w+)\)s/g, (match, name) => (typeof nodes[name] == 'string' ? nodes[name] : nodes[name].text()))],
            },
            text_utils: { decode_entities: text => text },
        },
        Backbone: {
            Router: { extend: proto => proto },
            View: {
                extend: (proto, statics) => Object.assign(function (view_options) {
                    this.el = element('div', { className: proto.className || '' });
                    this.$el = this.el;
                    this.$ = () => chain;
                    if (this.initialize) this.initialize(view_options);
                }, statics, { prototype: proto }),
            },
        },
        gettext,
        ngettext,
        interpolate,
        pgettext: (ctx, text) => text,
        document: { documentElement: { lang: 'en' } },
        window: {},
        setTimeout: () => 0,
        clearTimeout: () => {},
        Intl: Intl,
        JSON: JSON,
    });
    context.$ = Object.assign(() => chain, { make: element, trim: value => String(value).trim(), extend: Object.assign, toJSON: JSON.stringify, favicon_el: () => null });
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_alerts.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_channels.js'), context);
    vm.runInContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(read('media/js/newsblur/views/feed_notification_view.js'), context);
    vm.runInContext(read('media/js/newsblur/views/team_notify_yours_view.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

function make_dialog(options) {
    options = options || {};
    const user_id = options.user_id || 25;
    const context = alerts_context(user_id);
    const requests = [];
    const team_actions = [];
    const fields = {};
    context.$ = Object.assign(selector => {
        const match = String(selector).match(/data-draft="([^"]+)"/);
        return (match && fields[match[1]]) || { length: 0, val: () => '', removeAttr() { return this; } };
    }, { make: element, trim: value => String(value).trim(), extend: Object.assign, favicon_el: () => null });

    const asset_model = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        make_request(url, data, callback, error_callback, req_opts) {
            requests.push({ url, data: plain(data), callback, error_callback, req_opts: req_opts || {} });
        },
        team_action(action, params, success, failure) {
            team_actions.push({ action, params: plain(params), success, failure });
        },
        fetch_team() {},
        fetch_team_folders() {},
        take_feed_notifications() {},
        forget_team_notify_summary() {},
        refresh_feed_notifications() {},
    });

    const role = (MEMBERS.find(m => m.user_id === user_id) || {}).role || 'member';
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: options.team === undefined ? { id: 7, name: 'Harbor Dispatch', status: options.status || 'active', role: role, members: MEMBERS } : options.team,
        notify: {
            listing: options.rules_listing || { code: 1, rules: [], limits: {}, can_set_limits: false },
            checkup: null, loading: false, again: false, error: null, checkup_error: null, paused: null, as_of: null,
        },
        notify_view: { layout: 'folders', detail: null },
        notify_test: null,
        notify_estimates: {},
        notify_made_optional: {},
        rule_drafts: {},
        rule_error_row: {},
        rule_schedule_drafts: {},
        team_channels: {
            listing: options.channels_listing || {
                code: 1,
                can_change: (options.status || 'active') === 'active',
                slack_available: !!options.slack_available,
                workspaces: [],
                channels: [],
            },
            loading: false, again: false, unavailable: false, error: null,
        },
        channel_view: { sheet: null, editing: null, tests: {}, folder_pending: {}, landing_sentence: null },
        team_alerts: {
            settings: options.settings !== undefined ? options.settings : {
                code: 1,
                dedup_alerts: true,
                broken_feed_alerts: true,
                broken_feed_channel_ids: [],
                can_edit: (options.status || 'active') === 'active',
                broken_feeds: [],
            },
            quiet_hours: options.quiet_hours !== undefined ? options.quiet_hours : {
                code: 1,
                team: null,
                personal: null,
                can_edit_team: (options.status || 'active') === 'active',
            },
            keyword_alerts: options.keyword_alerts !== undefined ? options.keyword_alerts : [],
            loading: false,
            error: null,
        },
        alert_view: { keyword_editor: null, team_quiet_draft: null, personal_quiet_draft: null },
        folders: {
            listing: options.folders_listing || {
                folders: [
                    { id: 1, parent_id: null, title: 'Harbor Dispatch', sites: [] },
                    { id: 3, parent_id: 1, title: 'Courts', sites: [] },
                ],
                members: MEMBERS,
            },
            loading: false,
        },
        active_tab: 'notifications',
        busy: {},
        errors: {},
        drafts: {},
        activity: {},
        pending: {},
        confirming: null,
        render() {},
        set_status() {},
        load_folders() {},
        model: asset_model,
    });
    const type = (key, value) => {
        const field = { length: 1, typed: value, val: () => field.typed, removeAttr() { return field; } };
        fields[key] = field;
        dialog.drafts[key] = value;
        return field;
    };
    return { context, dialog, requests, team_actions, type, alerts: context.NEWSBLUR.team_alerts, notify: context.NEWSBLUR.team_notifications };
}

// ====================================
// = 1. team_alerts.js pure functions =
// ====================================

test('format_minute, minute_to_hhmm, and parse_time convert 0..1439 cleanly and reject invalid inputs', () => {
    const { NEWSBLUR } = alerts_context();
    const a = NEWSBLUR.team_alerts;

    assert.equal(a.minute_to_hhmm(0), '00:00');
    assert.equal(a.minute_to_hhmm(540), '09:00');
    assert.equal(a.minute_to_hhmm(1350), '22:30');
    assert.equal(a.minute_to_hhmm(1439), '23:59');
    assert.equal(a.minute_to_hhmm(1440), '');
    assert.equal(a.minute_to_hhmm(null), '');

    assert.equal(a.format_minute(0, { format: '12h' }), '12:00 AM');
    assert.equal(a.format_minute(540, { format: '12h' }), '9:00 AM');
    assert.equal(a.format_minute(720, { format: '12h' }), '12:00 PM');
    assert.equal(a.format_minute(1350, { format: '12h' }), '10:30 PM');
    assert.equal(a.format_minute(540, { format: '24h' }), '09:00');
    assert.equal(a.format_minute(1350, { format: '24h' }), '22:30');

    assert.equal(a.parse_time('00:00'), 0);
    assert.equal(a.parse_time('9:05'), 545);
    assert.equal(a.parse_time('22:30'), 1350);
    assert.equal(a.parse_time('12:00 AM'), 0);
    assert.equal(a.parse_time('12:00 PM'), 720);
    assert.equal(a.parse_time('9:30 pm'), 1290);
    assert.equal(a.parse_time(540), 540);
    assert.equal(a.parse_time('24:00'), null);
    assert.equal(a.parse_time('12:60'), null);
    assert.equal(a.parse_time('not-a-time'), null);
    assert.equal(a.parse_time(-5), null);
});

test('day bitmask helpers, quiet hours, and active schedules validate and summarize overnight and weekday windows', () => {
    const { NEWSBLUR } = alerts_context();
    const a = NEWSBLUR.team_alerts;

    assert.equal(a.WEEKDAYS, 31);
    assert.equal(a.ALL_DAYS, 127);
    assert.equal(a.days_summary(127), 'Every day');
    assert.equal(a.days_summary(31), 'Weekdays');
    assert.equal(a.days_summary(96), 'Weekends');
    assert.equal(a.days_summary(1 | 4 | 16), 'Mon, Wed, Fri');
    assert.equal(a.days_summary(0), 'No days');
    assert.equal(a.has_day(31, 16), true);
    assert.equal(a.has_day(31, 32), false);
    assert.equal(a.toggle_day(31, 32), 63);
    assert.equal(a.toggle_day(31, 1), 30);

    // Overnight quiet hours (22:00..07:00) are valid; identical start==end and bogus timezones are rejected.
    const overnight = a.validate_window('22:00', '07:00', 'America/New_York');
    assert.deepEqual(plain(overnight), { valid: true, start_minute: 1320, end_minute: 420, timezone: 'America/New_York' });
    assert.equal(a.validate_window('09:00', '09:00', 'UTC').valid, false);
    assert.equal(a.validate_window('09:00', '17:00', 'Mars/Olympus').valid, false);

    assert.equal(a.quiet_hours_summary(null), 'Off');
    assert.equal(
        a.quiet_hours_summary({ start_minute: 1320, end_minute: 420, timezone: 'America/New_York' }, { format: '12h' }),
        '10:00 PM – 7:00 AM (America/New_York)'
    );

    assert.equal(a.active_schedule_summary(null), 'Anytime');
    assert.equal(
        a.active_schedule_summary({ days: 31, start_minute: 540, end_minute: 1020, timezone: 'America/New_York' }, { format: '12h' }),
        'Weekdays, 9:00 AM – 5:00 PM (America/New_York)'
    );
});

test('validate_keyword_alert checks required fields, regex syntax, spike bounds, and chosen audience', () => {
    const { NEWSBLUR } = alerts_context();
    const a = NEWSBLUR.team_alerts;

    assert.equal(a.validate_keyword_alert({ name: '', query: 'antitrust' }).field, 'name');
    assert.equal(a.validate_keyword_alert({ name: 'Watch', query: '   ' }).field, 'query');
    assert.equal(a.validate_keyword_alert({ name: 'Bad regex', query: '[unclosed', is_regex: true }).field, 'query');
    assert.equal(a.validate_keyword_alert({ name: 'Good regex', query: 'merger|acquisition', is_regex: true }).valid, true);

    assert.equal(a.validate_keyword_alert({ name: 'Burst', query: 'outage', spike_enabled: true, spike_count: 1, spike_window_minutes: 60 }).field, 'spike_count');
    assert.equal(a.validate_keyword_alert({ name: 'Burst', query: 'outage', spike_enabled: true, spike_count: 501, spike_window_minutes: 60 }).field, 'spike_count');
    assert.equal(a.validate_keyword_alert({ name: 'Burst', query: 'outage', spike_enabled: true, spike_count: 5, spike_window_minutes: 3 }).field, 'spike_window_minutes');
    assert.equal(a.validate_keyword_alert({ name: 'Burst', query: 'outage', spike_enabled: true, spike_count: 5, spike_window_minutes: 60, spike_cooldown_minutes: 2000 }).field, 'spike_cooldown_minutes');
    assert.equal(a.validate_keyword_alert({ name: 'Burst', query: 'outage', spike_enabled: true, spike_count: 5, spike_window_minutes: 60, spike_cooldown_minutes: 30 }).valid, true);

    assert.equal(a.validate_keyword_alert({ name: 'Watch', query: 'antitrust', audience: 'chosen', user_ids: [] }).field, 'audience');
    assert.equal(a.validate_keyword_alert({ name: 'Watch', query: 'antitrust', active_enabled: true, active_days: 0, active_start_minute: '09:00', active_end_minute: '17:00', active_timezone: 'UTC' }).field, 'active_schedule');

    const summary = a.keyword_alert_summary({
        name: 'Outage spike',
        query: 'outage',
        spike_count: 6,
        spike_window_minutes: 30,
        folder_title: 'Ops',
        active_schedule: { days: 31, start_minute: 540, end_minute: 1020, timezone: 'UTC' },
        channel_ids: [11],
    }, { channels_by_id: { 11: { name: 'PagerDuty On-Call' } }, format: '12h' });
    assert.match(summary, /Spike: 6\+ stories in 30 min/);
    assert.match(summary, /Folder: Ops/);
    assert.match(summary, /Weekdays, 9:00 AM – 5:00 PM \(UTC\)/);
    assert.match(summary, /Channels: PagerDuty On-Call/);
});

test('PROVIDER_META defines all 6 providers with exact critical bypass, verification notes, and field specs', () => {
    const { NEWSBLUR } = alerts_context();
    const a = NEWSBLUR.team_alerts;

    assert.deepEqual(plain(a.PROVIDER_KINDS), ['discord', 'telegram', 'google_chat', 'pagerduty', 'opsgenie', 'email_list']);
    assert.equal(a.PROVIDER_META.pagerduty.is_critical, true);
    assert.equal(a.PROVIDER_META.opsgenie.is_critical, true);
    assert.equal(a.PROVIDER_META.discord.is_critical, false);
    assert.equal(a.PROVIDER_META.telegram.is_critical, false);
    assert.equal(a.PROVIDER_META.google_chat.is_critical, false);
    assert.equal(a.PROVIDER_META.email_list.is_critical, false);
    assert.equal(a.PROVIDER_META.email_list.requires_verification, true);
    assert.match(a.PROVIDER_META.email_list.verification_note, /confirmation link/i);

    assert.deepEqual(plain(a.PROVIDER_META.discord.fields.map(f => f.key)), ['address']);
    assert.deepEqual(plain(a.PROVIDER_META.google_chat.fields.map(f => f.key)), ['address']);
    assert.deepEqual(plain(a.PROVIDER_META.telegram.fields.map(f => f.key)), ['bot_token', 'chat_id']);
    assert.deepEqual(plain(a.PROVIDER_META.pagerduty.fields.map(f => f.key)), ['routing_key', 'severity']);
    assert.deepEqual(plain(a.PROVIDER_META.opsgenie.fields.map(f => f.key)), ['api_key', 'region', 'priority']);
    assert.deepEqual(plain(a.PROVIDER_META.email_list.fields.map(f => f.key)), ['email']);
});

test('delivery_status_label, format_delivery_row, broken_feed_summary, and notice_sentence format every Step 19 outcome and alert', () => {
    const { NEWSBLUR } = alerts_context();
    const a = NEWSBLUR.team_alerts;

    assert.deepEqual(plain(a.delivery_status_label({ outcome: 'accepted' })), { label: 'Delivered', tone: 'good' });
    assert.deepEqual(plain(a.delivery_status_label({ outcome: 'unverified' })), { label: 'Awaiting verification', tone: 'wait' });
    assert.deepEqual(plain(a.delivery_status_label({ outcome: 'http_502' })), { label: 'HTTP 502', tone: 'bad' });
    assert.deepEqual(plain(a.delivery_status_label({ outcome: 'unreachable' })), { label: 'Unreachable', tone: 'bad' });

    const formatted = a.format_delivery_row({
        id: 99,
        delivery_id: 'msg_abc',
        event: 'spike',
        outcome: 'http_503',
        http_status: 503,
        duration_ms: 412,
        summary: 'Spike alert: 5 stories in 30 min',
        can_replay: true,
        at: 1765123200,
    });
    assert.equal(formatted.event_label, 'Spike alert');
    assert.equal(formatted.status_label, 'HTTP 503');
    assert.equal(formatted.tone, 'bad');
    assert.equal(formatted.http_status_text, 'HTTP 503');
    assert.equal(formatted.duration_text, '412 ms');
    assert.equal(formatted.can_replay, true);

    assert.equal(a.broken_feed_summary({ reason: 'exception', details: { hours_failing: 36 } }), 'Failing to fetch for 36 hours');
    assert.equal(a.broken_feed_summary({ reason: 'silent', details: { silent_days: 10 } }), 'Silent for 10 days');

    const kw_notice = a.notice_sentence({ kind: 'keyword_alert', story_hash: '1:abc', extra: { alert_name: 'SEC filings', story_title: 'Form 8-K filed' } });
    assert.equal(kw_notice.title, 'Keyword alert: SEC filings');
    assert.equal(kw_notice.body, 'Form 8-K filed');
    assert.equal(kw_notice.action_label, 'Open story');

    const spike_notice = a.notice_sentence({ kind: 'spike_alert', extra: { alert_name: 'Outage', count: 8, window_minutes: 30 } });
    assert.equal(spike_notice.title, 'Spike on Outage (8 stories in 30 min)');

    const broken_exc = a.notice_sentence({ kind: 'broken_feed', extra: { feed_title: 'City Wire', reason: 'exception' } });
    assert.equal(broken_exc.title, 'City Wire is failing to fetch');
    const broken_silent = a.notice_sentence({ kind: 'broken_feed', extra: { feed_title: 'City Wire', reason: 'silent' } });
    assert.equal(broken_silent.title, 'City Wire has gone quiet');
    assert.equal(a.notice_sentence({ kind: 'mention' }), null);
});

// ======================================================
// = 2. min_15 frequency & rule active_schedule editor  =
// ======================================================

test('team notifications support min_15 batching across sentences, banner, estimate, and rule editor while personal feeds stay at 5 options', () => {
    const { context, dialog, team_actions, notify } = make_dialog({
        rules_listing: {
            code: 1,
            rules: [{
                rule_id: 1,
                place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] },
                trigger: 'every',
                audience: 'everyone',
                user_ids: [],
                phone: true,
                browser: false,
                email: false,
                frequency: 'min_15',
                active_schedule: { days: 31, start_minute: 540, end_minute: 1020, timezone: 'America/New_York' },
                required: false,
                channel_ids: [],
                channels: [],
            }],
            limits: {},
            can_set_limits: false,
        },
    });

    assert.deepEqual(plain(notify.FREQUENCIES), ['immediately', 'min_15', 'hour_1', 'hour_6', 'hour_12', 'hour_24']);
    assert.equal(notify.frequency_options().length, 6);
    assert.equal(notify.frequency_options()[1].label, 'Every 15 minutes');
    assert.equal(context.NEWSBLUR.Views.FeedNotificationView.FREQUENCIES.length, 5);

    const rule = dialog.notify.listing.rules[0];
    const sentences = notify.rule_sentences(rule, () => '').join(' ');
    assert.match(sentences, /one summary every 15 minutes\./);
    assert.match(sentences, /Active Weekdays, 9:00 AM – 5:00 PM \(America\/New_York\)\./);

    const banner = notify.banner_line(dialog.notify.listing, null, [3, 1], 'Courts', 'Harbor Dispatch', () => '');
    assert.match(banner.sentences.join(' '), /in a summary every 15 minutes\./);
    assert.match(banner.sentences.join(' '), /Active Weekdays, 9:00 AM – 5:00 PM/);

    const est = notify.estimate_sentences({ site_count: 2, per_day: 4, days: 30, limited_by: [{ limit: 'frequency', value: 'min_15' }] }, 'every', { number: n => String(n), list: xs => xs.join(', ') });
    assert.ok(est.some(line => line.includes('Sending a summary every 15 minutes keeps it down.')));

    const entry = notify.entry_sentence({ place: { kind: 'folder' }, trigger: 'focus', frequency: 'min_15' }, 'Courts');
    assert.equal(interpolate(entry.message, entry.values), 'Only Focus stories in Courts, every 15 minutes.');

    // Rule editor: switching frequency, applying Business hours preset, saving midnight custom schedule, and clearing with Anytime.
    const place = { kind: 'folder', folder_id: 3, key: 'folder:3', folder: { id: 3, title: 'Courts' }, title: 'Courts' };
    const freq_row = dialog.make_rule_frequency_row(place, rule);
    assert.equal(freq_row.find('NB-team-notify-frequency-choice').length, 6);

    const active_row = dialog.make_rule_active_hours_row(place, rule);
    assert.equal(active_row.find('NB-team-rule-active-day').length, 7);

    // Midnight (00:00 -> 0) must stay numeric 0, not get cleared to empty string.
    dialog.rule_schedule_drafts['folder:3'] = { open: true, days: 1 | 4, start: '00:00', end: '06:00', timezone: 'UTC' };
    dialog.save_rule_active_hours(place);
    assert.deepEqual(team_actions[0].params, {
        team_id: 7,
        folder_id: 3,
        active_days: 5,
        active_start_minute: 0,
        active_end_minute: 360,
        active_timezone: 'UTC',
    });

    // Clearing via Anytime sends empty active_start_minute & active_end_minute.
    dialog.busy = {};
    dialog.pick_rule_active_mode(place, 'anytime');
    assert.deepEqual(team_actions[1].params, {
        team_id: 7,
        folder_id: 3,
        active_days: '',
        active_start_minute: '',
        active_end_minute: '',
        active_timezone: '',
    });

    // Rule list displays active schedule pill.
    const rules_group = dialog.make_notify_rules_group(dialog.notify.listing.rules);
    assert.equal(rules_group.find('NB-team-notify-schedule-tag').length, 1);
});

// =========================================================================
// = 3. Notifications tab: quiet hours, alert settings, keyword/spike UI   =
// =========================================================================

test('flat-team principle: regular member edits team quiet hours, personal quiet hours, dedup, broken feeds, and keyword/spike alerts', () => {
    const { dialog, requests } = make_dialog({
        user_id: 25,
        channels_listing: {
            code: 1,
            can_change: true,
            slack_available: false,
            workspaces: [],
            channels: [{ channel_id: 41, kind: 'pagerduty', name: 'On-Call PD', status: 'active', is_critical: true, verified: true, address_hint: 'PagerDuty …1234', rules: [] }],
        },
        settings: {
            code: 1,
            dedup_alerts: true,
            broken_feed_alerts: true,
            broken_feed_channel_ids: [41],
            can_edit: true,
            broken_feeds: [{ id: 1, feed_id: 90, feed_title: 'City Wire', reason: 'exception', details: { hours_failing: 48 } }],
        },
    });

    // Team quiet hours save & clear.
    dialog.toggle_quiet_hours('team');
    dialog.alert_view.team_quiet_draft = { enabled: true, start: '22:00', end: '07:00', timezone: 'America/New_York' };
    dialog.save_quiet_hours('team');
    assert.equal(requests[0].url, '/team/quiet_hours/team');
    assert.deepEqual(requests[0].data, { team_id: 7, start_minute: 1320, end_minute: 420, timezone: 'America/New_York' });
    requests[0].callback({ code: 1, team: { start_minute: 1320, end_minute: 420, timezone: 'America/New_York' }, personal: null, can_edit_team: true });
    assert.equal(dialog.team_alerts.quiet_hours.team.start_minute, 1320);

    dialog.clear_quiet_hours('team');
    assert.equal(requests[1].url, '/team/quiet_hours/team');
    assert.deepEqual(requests[1].data, { team_id: 7, start_minute: '', end_minute: '', timezone: '' });
    requests[1].callback({ code: 1, team: null, personal: null, can_edit_team: true });

    // Personal quiet hours save.
    dialog.alert_view.personal_quiet_draft = { enabled: true, start: '23:00', end: '06:30', timezone: 'UTC' };
    dialog.save_quiet_hours('personal');
    assert.equal(requests[2].url, '/team/quiet_hours/personal');
    assert.deepEqual(requests[2].data, { team_id: 7, start_minute: 1380, end_minute: 390, timezone: 'UTC' });
    requests[2].callback({ code: 1, team: null, personal: { start_minute: 1380, end_minute: 390, timezone: 'UTC' }, can_edit_team: true });

    // Dedup toggle and clearing broken_feed_channel_ids sends '' for empty array.
    dialog.toggle_dedup_alerts();
    assert.equal(requests[3].url, '/team/alerts/settings');
    assert.deepEqual(requests[3].data, { team_id: 7, dedup_alerts: 0 });
    requests[3].callback({ code: 1, dedup_alerts: false, broken_feed_alerts: true, broken_feed_channel_ids: [41], can_edit: true, broken_feeds: [] });

    dialog.toggle_broken_feed_channel(41);
    assert.equal(requests[4].url, '/team/alerts/settings');
    assert.deepEqual(requests[4].data, { team_id: 7, broken_feed_channel_ids: '' });
    requests[4].callback({ code: 1, dedup_alerts: false, broken_feed_alerts: true, broken_feed_channel_ids: [], can_edit: true, broken_feeds: [] });

    // Broken feed outage renders in Quiet hours & delivery group.
    dialog.team_alerts.settings.broken_feeds = [{ id: 1, feed_id: 90, feed_title: 'City Wire', reason: 'silent', details: { silent_days: 9 } }];
    const qd_group = dialog.make_quiet_and_delivery_group();
    assert.match(qd_group.find('NB-team-broken-feed-item')[0].text(), /City Wire.*Silent for 9 days/);

    // Keyword & spike alert creation + validation + deletion.
    dialog.open_keyword_alert_editor(null);
    dialog.alert_view.keyword_editor.name = 'Bad Regex';
    dialog.alert_view.keyword_editor.query = '(unclosed';
    dialog.alert_view.keyword_editor.is_regex = true;
    dialog.save_keyword_alert();
    assert.equal(requests.length, 5);
    assert.match(dialog.errors.keyword_editor, /regular expression/i);

    dialog.alert_view.keyword_editor.name = 'Outage Burst';
    dialog.alert_view.keyword_editor.query = 'outage|downtime';
    dialog.alert_view.keyword_editor.spike_enabled = true;
    dialog.alert_view.keyword_editor.spike_count = 5;
    dialog.alert_view.keyword_editor.spike_window_minutes = 30;
    dialog.alert_view.keyword_editor.spike_cooldown_minutes = 45;
    dialog.alert_view.keyword_editor.channel_ids = [41];
    dialog.alert_view.keyword_editor.active_enabled = true;
    dialog.alert_view.keyword_editor.active_days = 31;
    dialog.alert_view.keyword_editor.active_start = '08:00';
    dialog.alert_view.keyword_editor.active_end = '18:00';
    dialog.alert_view.keyword_editor.active_timezone = 'UTC';
    dialog.save_keyword_alert();
    assert.equal(requests[5].url, '/team/keyword_alerts/save');
    assert.deepEqual(requests[5].data, {
        team_id: 7,
        name: 'Outage Burst',
        query: 'outage|downtime',
        is_regex: 1,
        match_fields: ['title', 'text'],
        folder_id: '',
        enabled: 1,
        spike_count: 5,
        spike_window_minutes: 30,
        spike_cooldown_minutes: 45,
        audience: 'everyone',
        user_ids: [],
        phone: 1,
        browser: 1,
        email: 0,
        channel_ids: [41],
        active_days: 31,
        active_start_minute: 480,
        active_end_minute: 1080,
        active_timezone: 'UTC',
    });
    const created_alert = {
        id: 101,
        name: 'Outage Burst',
        query: 'outage|downtime',
        is_regex: true,
        match_fields: ['title', 'text'],
        folder_id: null,
        folder_title: null,
        enabled: true,
        spike_count: 5,
        spike_window_minutes: 30,
        spike_cooldown_minutes: 45,
        audience: 'everyone',
        user_ids: [],
        phone: true,
        browser: true,
        email: false,
        channel_ids: [41],
        active_schedule: { days: 31, start_minute: 480, end_minute: 1080, timezone: 'UTC' },
    };
    requests[5].callback({ code: 1, alert: created_alert, alerts: [created_alert] });
    assert.equal(dialog.alert_view.keyword_editor, null);

    const kw_group = dialog.make_keyword_alerts_group();
    assert.equal(kw_group.find('NB-team-keyword-row').length, 1);
    assert.equal(kw_group.find('NB-team-alert-badge-spike').length, 1);
    assert.equal(kw_group.find('NB-team-alert-badge-schedule').length, 1);
    assert.equal(kw_group.find('NB-team-alert-badge-channel').length, 1);

    dialog.delete_keyword_alert(101);
    assert.equal(requests[6].url, '/team/keyword_alerts/delete');
    assert.deepEqual(requests[6].data, { team_id: 7, alert_id: 101 });
    requests[6].callback({ code: 1, alerts: [] });
    assert.equal(dialog.team_alerts.keyword_alerts.length, 0);
});

test('lapsed team disables edits to quiet hours, alert settings, keyword alerts, and delivery replay', () => {
    const { dialog } = make_dialog({
        status: 'lapsed',
        channels_listing: {
            code: 1,
            can_change: false,
            slack_available: false,
            workspaces: [],
            channels: [{ channel_id: 41, kind: 'discord', name: 'News Discord', status: 'active', is_critical: false, verified: true, rules: [] }],
        },
        keyword_alerts: [{
            id: 5, name: 'Courts watch', query: 'ruling', is_regex: false, enabled: true, match_fields: ['title'],
            audience: 'everyone', user_ids: [], channel_ids: [],
        }],
    });

    const kw_group = dialog.make_keyword_alerts_group();
    assert.equal(kw_group.find('NB-team-keyword-add')[0].attrs.disabled, true);
    assert.equal(kw_group.find('NB-team-keyword-toggle')[0].attrs.disabled, true);
    assert.equal(kw_group.find('NB-team-keyword-edit').length, 0);

    const qd_group = dialog.make_quiet_and_delivery_group();
    assert.equal(qd_group.find('NB-team-dedup-switch')[0].attrs.disabled, true);
    assert.equal(qd_group.find('NB-team-broken-switch')[0].attrs.disabled, true);
    assert.equal(qd_group.find('NB-team-quiet-toggle')[0].attrs.disabled, true);

    dialog.channel_view.sheet = {
        kind: 'deliveries',
        channel_id: 41,
        loading: false,
        deliveries: [{ id: 1, event: 'story', outcome: 'http_500', http_status: 500, duration_ms: 120, summary: 'Failed', can_replay: true, at: 1765123200 }],
    };
    const ch_group = dialog.make_channels_group();
    assert.equal(ch_group.find('NB-team-delivery-replay').length, 0);
});

// =========================================================================
// = 4. New channel providers, badges, delivery log, and manual Replay     =
// =========================================================================

test('channels UI offers all 6 providers, badges critical and unverified channels, and runs delivery log + Replay', () => {
    const { dialog, requests, type } = make_dialog({
        slack_available: false,
        channels_listing: {
            code: 1,
            can_change: true,
            slack_available: false,
            workspaces: [],
            channels: [
                { channel_id: 41, kind: 'pagerduty', name: 'On-Call PD', status: 'active', is_critical: true, verified: true, address_hint: 'PagerDuty …1234', rules: [] },
                { channel_id: 42, kind: 'email_list', name: 'Editors List', status: 'active', is_critical: false, verified: false, address_hint: 'ed…@example.com', rules: [] },
            ],
        },
    });

    // Add channel opens chooser sheet even when Slack isn't available, showing Webhook + 6 providers.
    dialog.open_add_channel();
    assert.equal(dialog.channel_view.sheet.kind, 'add');
    const add_sheet = dialog.make_channels_group();
    assert.equal(add_sheet.find('NB-team-channel-kind-webhook').length, 1);
    assert.equal(add_sheet.find('NB-team-channel-kind-provider').length, 6);

    // Channel rows show critical quiet-hours bypass badge, awaiting verification badge, and Delivery log link.
    assert.equal(add_sheet.find('NB-team-channel-badge-critical').length >= 1, true);
    assert.equal(add_sheet.find('NB-team-channel-badge-unverified').length, 1);
    assert.equal(add_sheet.find('NB-team-channel-deliveries').length, 2);

    // Connect an email_list provider channel.
    dialog.open_channel_sheet({ kind: 'provider', provider: 'email_list' });
    type('provider_name', 'Desk Alerts');
    type('provider_field:email', 'desk@example.com');
    dialog.connect_provider_channel('email_list');
    assert.equal(requests[0].url, '/team/channels/provider');
    assert.deepEqual(requests[0].data, { team_id: 7, kind: 'email_list', name: 'Desk Alerts', email: 'desk@example.com' });
    requests[0].callback({
        code: 1,
        channel_id: 43,
        can_change: true,
        slack_available: false,
        workspaces: [],
        channels: dialog.team_channels.listing.channels.concat([{
            channel_id: 43, kind: 'email_list', name: 'Desk Alerts', status: 'active', is_critical: false, verified: false, address_hint: 'de…@example.com', rules: [],
        }]),
    });
    assert.equal(dialog.channel_view.sheet.kind, 'folders');
    assert.equal(dialog.channel_view.sheet.verification_sent, true);

    // Connect a PagerDuty channel with severity.
    dialog.open_channel_sheet({ kind: 'provider', provider: 'pagerduty' });
    type('provider_name', 'Primary Pager');
    type('provider_field:routing_key', '0123456789abcdef0123456789abcdef');
    type('provider_field:severity', 'critical');
    dialog.connect_provider_channel('pagerduty');
    assert.equal(requests[1].url, '/team/channels/provider');
    assert.deepEqual(requests[1].data, {
        team_id: 7,
        kind: 'pagerduty',
        name: 'Primary Pager',
        routing_key: '0123456789abcdef0123456789abcdef',
        severity: 'critical',
    });

    // Open delivery log & replay a failed delivery.
    dialog.open_channel_deliveries(41);
    assert.equal(requests[2].url, '/team/channels/deliveries');
    assert.deepEqual(requests[2].data, { team_id: 7, channel_id: 41 });
    requests[2].callback({
        code: 1,
        deliveries: [
            { id: 10, delivery_id: 'msg_1', event: 'spike', outcome: 'http_502', http_status: 502, duration_ms: 215, summary: 'Outage burst', can_replay: true, at: 1765123200 },
            { id: 11, delivery_id: 'msg_2', event: 'story', outcome: 'accepted', http_status: 202, duration_ms: 88, summary: 'Story posted', can_replay: false, at: 1765123100 },
        ],
    });
    const log_group = dialog.make_channels_group();
    assert.equal(log_group.find('NB-team-delivery-row').length, 2);
    assert.equal(log_group.find('NB-team-delivery-replay').length, 1);

    dialog.replay_channel_delivery(41, 10);
    assert.equal(requests[3].url, '/team/channels/deliveries/replay');
    assert.deepEqual(requests[3].data, { team_id: 7, channel_id: 41, delivery_id: 10 });
    requests[3].callback({
        code: 1,
        delivery: { id: 12, delivery_id: 'msg_3', event: 'replay', outcome: 'accepted', http_status: 202, duration_ms: 95, summary: 'Replay: Outage burst', can_replay: true, at: 1765123300 },
        deliveries: [
            { id: 12, delivery_id: 'msg_3', event: 'replay', outcome: 'accepted', http_status: 202, duration_ms: 95, summary: 'Replay: Outage burst', can_replay: true, at: 1765123300 },
            { id: 10, delivery_id: 'msg_1', event: 'spike', outcome: 'http_502', http_status: 502, duration_ms: 215, summary: 'Outage burst', can_replay: true, at: 1765123200 },
        ],
    });
    assert.equal(dialog.channel_view.sheet.deliveries[0].id, 12);
});

// =========================================================================
// = 5. TeamNotifyYoursView personal quiet hours under "From your team"    =
// =========================================================================

test('TeamNotifyYoursView renders personal quiet hours under From your team and saves/clears via /team/quiet_hours/personal', () => {
    const context = alerts_context(25);
    const sent = [];
    context.NEWSBLUR.assets = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        make_request(url, data, callback, error_callback) {
            sent.push({ url, data: plain(data), callback, error_callback });
        },
        team_root: () => ({ team_id: 7 }),
        team_root_title: () => 'Harbor Dispatch',
        feeds: { map: () => [] },
    });

    const view = Object.assign(Object.create(context.NEWSBLUR.Views.TeamNotifyYoursView.prototype), {
        options: { all: true },
        el: element('div'),
        $el: element('div'),
        pending: {},
        errors: {},
        notice_choices: { phone: true, browser: true, email: true },
        schedule_choices: { phone: true, browser: true, email: true },
        coverage_report: true,
        personal_quiet: null,
        personal_quiet_loaded: false,
        personal_quiet_loading: false,
        personal_quiet_draft: null,
        personal_quiet_saving: false,
        personal_quiet_saved: false,
        personal_quiet_error: null,
        $: () => ({ val: () => '' }),
        restore_focus() {},
        redraw() { this.render(); },
    });

    view.render();
    assert.equal(sent.length, 1);
    assert.equal(sent[0].url, '/team/quiet_hours');
    sent[0].callback({ code: 1, team: null, personal: { start_minute: 1320, end_minute: 420, timezone: 'America/New_York' } });
    assert.equal(view.$el.find('NB-team-personal-quiet-block').length, 1);
    assert.match(view.$el.find('NB-team-personal-quiet-block')[0].text(), /10:00 PM – 7:00 AM \(America\/New_York\)/);

    // Saving updated personal quiet hours.
    view.personal_quiet_draft = { enabled: true, start: '21:30', end: '06:00', timezone: 'UTC' };
    view.save_personal_quiet_hours({ preventDefault() {} });
    assert.equal(sent[1].url, '/team/quiet_hours/personal');
    assert.deepEqual(sent[1].data, { team_id: 7, start_minute: 1290, end_minute: 360, timezone: 'UTC' });
    sent[1].callback({ code: 1, personal: { start_minute: 1290, end_minute: 360, timezone: 'UTC' } });
    assert.equal(view.personal_quiet.start_minute, 1290);

    // Turning switch off clears personal quiet hours.
    view.press_personal_quiet_switch({ preventDefault() {}, currentTarget: {} });
    assert.equal(sent[2].url, '/team/quiet_hours/personal');
    assert.deepEqual(sent[2].data, { team_id: 7, start_minute: '', end_minute: '', timezone: '' });
    sent[2].callback({ code: 1, personal: null });
    assert.equal(view.personal_quiet, null);
});
