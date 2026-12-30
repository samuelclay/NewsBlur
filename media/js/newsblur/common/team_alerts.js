// team_alerts.js: pure rules, validation, metadata, and formatters for Step 19 (Alerts and delivery):
// quiet hours (team-wide and personal), rule & alert active-hours schedules, keyword & spike alerts,
// additional channel providers (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list),
// persisted delivery log + manual replay, broken feed alerts, and alert notice sentences. Kept free of
// the DOM so node/tests/team_alerts.test.js can test every rule directly.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_alerts = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_alerts.js: day-of-week bitmask matching apps/team/quiet_hours.py and apps/team/schedules.py (Mon=1 .. Sun=64).
    var MINUTES_PER_DAY = 1440;
    var DAY_BITS = [1, 2, 4, 8, 16, 32, 64];
    var WEEKDAYS = 31;
    var WEEKEND = 96;
    var ALL_DAYS = 127;
    var MAX_ALERT_NAME_LENGTH = 120;
    var MAX_ALERT_QUERY_LENGTH = 300;
    var MATCH_FIELDS = ['title', 'text', 'tags', 'author'];
    var PROVIDER_KINDS = ['discord', 'telegram', 'google_chat', 'pagerduty', 'opsgenie', 'email_list'];
    var ALL_CHANNEL_KINDS = ['slack', 'webhook', 'discord', 'telegram', 'google_chat', 'pagerduty', 'opsgenie', 'email_list'];
    var PAGERDUTY_SEVERITIES = ['critical', 'error', 'warning', 'info'];
    var OPSGENIE_REGIONS = ['us', 'eu'];
    var OPSGENIE_PRIORITIES = ['P1', 'P2', 'P3', 'P4', 'P5'];
    var COMMON_TIMEZONES = [
        'UTC',
        'America/New_York',
        'America/Chicago',
        'America/Denver',
        'America/Los_Angeles',
        'America/Anchorage',
        'Pacific/Honolulu',
        'America/Toronto',
        'America/Sao_Paulo',
        'Europe/London',
        'Europe/Dublin',
        'Europe/Paris',
        'Europe/Berlin',
        'Europe/Madrid',
        'Europe/Stockholm',
        'Europe/Helsinki',
        'Africa/Johannesburg',
        'Asia/Dubai',
        'Asia/Kolkata',
        'Asia/Singapore',
        'Asia/Hong_Kong',
        'Asia/Tokyo',
        'Asia/Seoul',
        'Australia/Sydney',
        'Pacific/Auckland'
    ];

    function pad2(n) {
        return n < 10 ? '0' + n : String(n);
    }

    function browser_timezone() {
        try {
            var tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
            if (tz) return tz;
        } catch (e) {}
        return 'UTC';
    }

    function timezone_choices(current_tz, local_tz) {
        var list = COMMON_TIMEZONES.slice();
        var extras = [current_tz, local_tz];
        for (var i = 0; i < extras.length; i++) {
            var tz = extras[i];
            if (tz && list.indexOf(tz) === -1) list.unshift(tz);
        }
        return list;
    }

    function is_valid_timezone(tz) {
        var clean = String(tz || '').trim();
        if (!clean) return false;
        if (clean === 'UTC') return true;
        try {
            new Intl.DateTimeFormat('en-US', { timeZone: clean });
            return true;
        } catch (e) {
            return false;
        }
    }

    // ======================
    // = Time & day helpers =
    // ======================

    // team_alerts.js: convert minute-of-day (0..1439) to "HH:MM" for <input type="time">.
    function minute_to_hhmm(minute) {
        if (minute === null || minute === undefined || minute === '') return '';
        var parsed = parseInt(minute, 10);
        if (isNaN(parsed) || parsed < 0 || parsed >= MINUTES_PER_DAY) return '';
        return pad2(Math.floor(parsed / 60)) + ':' + pad2(parsed % 60);
    }

    // team_alerts.js: format minute-of-day (0..1439) as friendly 12h ("9:00 AM") or 24h ("09:00") display.
    function format_minute(minute, options) {
        if (minute === null || minute === undefined || minute === '') return '';
        var parsed = parseInt(minute, 10);
        if (isNaN(parsed)) return '';
        var clamped = ((parsed % MINUTES_PER_DAY) + MINUTES_PER_DAY) % MINUTES_PER_DAY;
        var h = Math.floor(clamped / 60);
        var m = clamped % 60;
        var opts = typeof options === 'string' ? { lang: options } : (options || {});
        if (opts.format === '24h' || opts.clock_24) {
            return pad2(h) + ':' + pad2(m);
        }
        if (opts.format === '12h') {
            var period = h >= 12 ? 'PM' : 'AM';
            var h12 = h % 12;
            if (h12 === 0) h12 = 12;
            return h12 + ':' + pad2(m) + ' ' + period;
        }
        try {
            var sample = new Date(Date.UTC(2026, 0, 5, h, m, 0));
            return new Intl.DateTimeFormat(opts.lang || 'en-US', {
                hour: 'numeric',
                minute: '2-digit',
                timeZone: 'UTC'
            }).format(sample).replace(/[\u202f\u00a0]/g, ' ');
        } catch (e) {
            return pad2(h) + ':' + pad2(m);
        }
    }

    // team_alerts.js: parse "HH:MM", "H:MM", "9:30 AM", "10:15 pm", or numeric minute (0..1439) into 0..1439 or null.
    function parse_time(value) {
        if (value === null || value === undefined || value === '') return null;
        if (typeof value === 'number') {
            if (!isFinite(value) || Math.floor(value) !== value) return null;
            return value >= 0 && value < MINUTES_PER_DAY ? value : null;
        }
        var raw = String(value).trim();
        if (!raw) return null;
        if (/^\d{1,4}$/.test(raw)) {
            var num = parseInt(raw, 10);
            return num >= 0 && num < MINUTES_PER_DAY ? num : null;
        }
        var ampm = raw.match(/^(\d{1,2}):(\d{2})\s*([AaPp][Mm])$/);
        if (ampm) {
            var ah = parseInt(ampm[1], 10);
            var am = parseInt(ampm[2], 10);
            var meridiem = ampm[3].toLowerCase();
            if (ah < 1 || ah > 12 || am < 0 || am > 59) return null;
            if (meridiem === 'am') {
                ah = ah === 12 ? 0 : ah;
            } else {
                ah = ah === 12 ? 12 : ah + 12;
            }
            return ah * 60 + am;
        }
        var match = raw.match(/^(\d{1,2}):(\d{2})$/);
        if (!match) return null;
        var h = parseInt(match[1], 10);
        var m = parseInt(match[2], 10);
        if (h < 0 || h > 23 || m < 0 || m > 59) return null;
        return h * 60 + m;
    }

    function day_short_names() {
        return [
            gettext('Mon'),
            gettext('Tue'),
            gettext('Wed'),
            gettext('Thu'),
            gettext('Fri'),
            gettext('Sat'),
            gettext('Sun')
        ];
    }

    function has_day(mask, bit) {
        return !!(parseInt(mask || 0, 10) & bit);
    }

    function toggle_day(mask, bit) {
        return (parseInt(mask || 0, 10) ^ bit) & ALL_DAYS;
    }

    function days_summary(mask) {
        var val = (mask === null || mask === undefined) ? ALL_DAYS : (parseInt(mask, 10) & ALL_DAYS);
        if (val === ALL_DAYS) return gettext('Every day');
        if (val === WEEKDAYS) return gettext('Weekdays');
        if (val === WEEKEND) return gettext('Weekends');
        var names = day_short_names();
        var picked = [];
        for (var i = 0; i < DAY_BITS.length; i++) {
            if (val & DAY_BITS[i]) picked.push(names[i]);
        }
        return picked.length ? picked.join(', ') : gettext('No days');
    }

    // ================================
    // = Quiet hours & active hours   =
    // ================================

    // team_alerts.js: validate a quiet-hours or active-hours window against apps/team/quiet_hours.py rules.
    function validate_window(start_min, end_min, tz) {
        var s = parse_time(start_min);
        var e = parse_time(end_min);
        if (s === null || e === null) {
            return { valid: false, error: gettext('Pick both a start time and an end time.') };
        }
        if (s === e) {
            return { valid: false, error: gettext('Start time and end time can\'t be the same.') };
        }
        var clean_tz = String(tz || '').trim() || 'UTC';
        if (!is_valid_timezone(clean_tz)) {
            return { valid: false, error: gettext('Pick a valid timezone.') };
        }
        return { valid: true, start_minute: s, end_minute: e, timezone: clean_tz };
    }

    function quiet_hours_summary(win, options) {
        if (!win || win.start_minute === null || win.start_minute === undefined ||
            win.end_minute === null || win.end_minute === undefined) {
            return gettext('Off');
        }
        var start_text = format_minute(win.start_minute, options);
        var end_text = format_minute(win.end_minute, options);
        var tz = win.timezone || 'UTC';
        return interpolate(gettext('%(start)s – %(end)s (%(tz)s)'), {
            start: start_text,
            end: end_text,
            tz: tz
        }, true);
    }

    function active_schedule_summary(sched, options) {
        if (!sched || sched.start_minute === null || sched.start_minute === undefined ||
            sched.end_minute === null || sched.end_minute === undefined) {
            return gettext('Anytime');
        }
        var days = days_summary(sched.days === undefined || sched.days === null ? ALL_DAYS : sched.days);
        var start_text = format_minute(sched.start_minute, options);
        var end_text = format_minute(sched.end_minute, options);
        var tz = sched.timezone || 'UTC';
        return interpolate(gettext('%(days)s, %(start)s – %(end)s (%(tz)s)'), {
            days: days,
            start: start_text,
            end: end_text,
            tz: tz
        }, true);
    }

    // ==========================
    // = Keyword & spike alerts =
    // ==========================

    function match_field_label(field) {
        var labels = {
            title: gettext('Title'),
            text: gettext('Text'),
            tags: gettext('Tags'),
            author: gettext('Author')
        };
        return labels[field] || field;
    }

    function validate_keyword_alert(draft) {
        draft = draft || {};
        var name = String(draft.name || '').replace(/\s+/g, ' ').trim();
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Give this alert a name.') };
        }
        if (name.length > MAX_ALERT_NAME_LENGTH) {
            return { valid: false, field: 'name', error: gettext('Alert names can be at most 120 characters.') };
        }
        var query = String(draft.query || '').trim();
        if (!query) {
            return { valid: false, field: 'query', error: gettext('Enter a keyword, phrase, or pattern to match.') };
        }
        if (query.length > MAX_ALERT_QUERY_LENGTH) {
            return { valid: false, field: 'query', error: gettext('Queries can be at most 300 characters.') };
        }
        if (draft.is_regex) {
            try {
                new RegExp(query, 'i');
            } catch (err) {
                return { valid: false, field: 'query', error: gettext('That regular expression isn\'t valid.') };
            }
        }
        var fields = (draft.match_fields || []).filter(function (f) { return MATCH_FIELDS.indexOf(f) !== -1; });
        if (draft.match_fields && !fields.length) {
            return { valid: false, field: 'match_fields', error: gettext('Pick at least one story field to search.') };
        }
        var spike_on = draft.spike_enabled !== undefined ? !!draft.spike_enabled :
            (draft.spike_count !== null && draft.spike_count !== undefined && draft.spike_count !== '' && Number(draft.spike_count) !== 0);
        if (spike_on) {
            var count = parseInt(draft.spike_count, 10);
            var win = parseInt(draft.spike_window_minutes, 10);
            var cool = parseInt(draft.spike_cooldown_minutes === undefined || draft.spike_cooldown_minutes === '' ? 60 : draft.spike_cooldown_minutes, 10);
            if (isNaN(count) || count < 2 || count > 500) {
                return { valid: false, field: 'spike_count', error: gettext('Spike threshold must be between 2 and 500 stories.') };
            }
            if (isNaN(win) || win < 5 || win > 1440) {
                return { valid: false, field: 'spike_window_minutes', error: gettext('Spike window must be between 5 and 1440 minutes.') };
            }
            if (isNaN(cool) || cool < 5 || cool > 1440) {
                return { valid: false, field: 'spike_cooldown_minutes', error: gettext('Spike cooldown must be between 5 and 1440 minutes.') };
            }
        }
        if (draft.audience === 'chosen' && !(draft.user_ids && draft.user_ids.length)) {
            return { valid: false, field: 'audience', error: gettext('Choose at least one teammate, or pick another audience.') };
        }
        var active_on = draft.active_enabled !== undefined ? !!draft.active_enabled :
            (draft.active_start_minute !== null && draft.active_start_minute !== undefined && draft.active_start_minute !== '');
        if (active_on) {
            var days = parseInt(draft.active_days, 10);
            if (isNaN(days) || days < 1 || days > ALL_DAYS) {
                return { valid: false, field: 'active_schedule', error: gettext('Pick at least one active day.') };
            }
            var check = validate_window(draft.active_start_minute, draft.active_end_minute, draft.active_timezone);
            if (!check.valid) {
                return { valid: false, field: 'active_schedule', error: check.error };
            }
        }
        return { valid: true };
    }

    function keyword_alert_summary(alert, options) {
        if (!alert) return '';
        options = options || {};
        var parts = [];
        if (alert.spike_count && alert.spike_count >= 2) {
            var win_min = alert.spike_window_minutes || 60;
            parts.push(interpolate(gettext('Spike: %(count)s+ stories in %(window)s min'), {
                count: alert.spike_count,
                window: win_min
            }, true));
        } else {
            var query_label = alert.is_regex ? '/' + alert.query + '/' : '"' + alert.query + '"';
            var fields = (alert.match_fields && alert.match_fields.length) ? alert.match_fields : ['title', 'text'];
            parts.push(interpolate(gettext('Matches %(query)s in %(fields)s'), {
                query: query_label,
                fields: fields.map(match_field_label).join(', ')
            }, true));
        }
        var folder_name = alert.folder_title || (alert.folder_id && options.folders_by_id && options.folders_by_id[alert.folder_id]);
        parts.push(folder_name ? interpolate(gettext('Folder: %(folder)s'), { folder: folder_name }, true) : gettext('All team folders'));
        if (alert.active_schedule) {
            parts.push(active_schedule_summary(alert.active_schedule, options));
        }
        var channel_ids = alert.channel_ids || [];
        if (channel_ids.length) {
            var channel_names = [];
            if (options.channels_by_id) {
                for (var i = 0; i < channel_ids.length; i++) {
                    var ch = options.channels_by_id[channel_ids[i]];
                    if (ch && ch.name) channel_names.push(ch.name);
                }
            }
            if (channel_names.length) {
                parts.push(interpolate(gettext('Channels: %(channels)s'), { channels: channel_names.join(', ') }, true));
            } else {
                parts.push(interpolate(ngettext('%(count)s channel', '%(count)s channels', channel_ids.length), {
                    count: channel_ids.length
                }, true));
            }
        }
        return parts.join(' · ');
    }

    // =============================
    // = Channel provider metadata =
    // =============================

    // team_alerts.js: credential field specs and metadata for the 6 Step 19 channel providers
    // (apps/team/channel_providers.py). Uses lazy getters so gettext evaluates at call time in every environment.
    var PROVIDER_META = {
        discord: {
            kind: 'discord',
            glyph: 'discord',
            is_critical: false,
            requires_verification: false,
            get label() { return gettext('Discord'); },
            get description() { return gettext('Post team alerts and stories to a Discord channel via an incoming webhook.'); },
            get fields() {
                return [
                    {
                        key: 'address',
                        type: 'url',
                        required: true,
                        label: gettext('Discord webhook URL'),
                        placeholder: 'https://discord.com/api/webhooks/...'
                    }
                ];
            }
        },
        telegram: {
            kind: 'telegram',
            glyph: 'telegram',
            is_critical: false,
            requires_verification: false,
            get label() { return gettext('Telegram'); },
            get description() { return gettext('Send team alerts to a Telegram group or channel using a bot token and chat ID.'); },
            get fields() {
                return [
                    {
                        key: 'bot_token',
                        type: 'password',
                        required: true,
                        label: gettext('Bot token'),
                        placeholder: '123456:ABC-DEF...'
                    },
                    {
                        key: 'chat_id',
                        type: 'text',
                        required: true,
                        label: gettext('Chat ID'),
                        placeholder: '-1001234567890'
                    }
                ];
            }
        },
        google_chat: {
            kind: 'google_chat',
            glyph: 'google_chat',
            is_critical: false,
            requires_verification: false,
            get label() { return gettext('Google Chat'); },
            get description() { return gettext('Post team alerts and stories to a Google Chat space via an incoming webhook.'); },
            get fields() {
                return [
                    {
                        key: 'address',
                        type: 'url',
                        required: true,
                        label: gettext('Google Chat webhook URL'),
                        placeholder: 'https://chat.googleapis.com/v1/spaces/...'
                    }
                ];
            }
        },
        pagerduty: {
            kind: 'pagerduty',
            glyph: 'pagerduty',
            is_critical: true,
            requires_verification: false,
            get label() { return gettext('PagerDuty'); },
            get description() { return gettext('Trigger PagerDuty Events v2 incidents. Critical incident channels bypass quiet hours.'); },
            get fields() {
                return [
                    {
                        key: 'routing_key',
                        type: 'password',
                        required: true,
                        label: gettext('Integration routing key'),
                        placeholder: ''
                    },
                    {
                        key: 'severity',
                        type: 'select',
                        required: false,
                        default_value: 'error',
                        label: gettext('Severity'),
                        options: [
                            { value: 'critical', label: gettext('Critical') },
                            { value: 'error', label: gettext('Error') },
                            { value: 'warning', label: gettext('Warning') },
                            { value: 'info', label: gettext('Info') }
                        ]
                    }
                ];
            }
        },
        opsgenie: {
            kind: 'opsgenie',
            glyph: 'opsgenie',
            is_critical: true,
            requires_verification: false,
            get label() { return gettext('Opsgenie'); },
            get description() { return gettext('Create Opsgenie alerts via API integration. Critical incident channels bypass quiet hours.'); },
            get fields() {
                return [
                    {
                        key: 'api_key',
                        type: 'password',
                        required: true,
                        label: gettext('API key'),
                        placeholder: ''
                    },
                    {
                        key: 'region',
                        type: 'select',
                        required: false,
                        default_value: 'us',
                        label: gettext('Region'),
                        options: [
                            { value: 'us', label: gettext('US (api.opsgenie.com)') },
                            { value: 'eu', label: gettext('EU (api.eu.opsgenie.com)') }
                        ]
                    },
                    {
                        key: 'priority',
                        type: 'select',
                        required: false,
                        default_value: 'P2',
                        label: gettext('Priority'),
                        options: [
                            { value: 'P1', label: 'P1' },
                            { value: 'P2', label: 'P2' },
                            { value: 'P3', label: 'P3' },
                            { value: 'P4', label: 'P4' },
                            { value: 'P5', label: 'P5' }
                        ]
                    }
                ];
            }
        },
        email_list: {
            kind: 'email_list',
            glyph: 'email',
            is_critical: false,
            requires_verification: true,
            get label() { return gettext('Email list'); },
            get description() { return gettext('Forward team alerts to a shared distribution address or mailing list.'); },
            get verification_note() { return gettext('NewsBlur emails a confirmation link to this address before any alerts go out. Every alert includes a one-click unsubscribe link.'); },
            get fields() {
                return [
                    {
                        key: 'email',
                        type: 'email',
                        required: true,
                        label: gettext('Email address'),
                        placeholder: 'alerts@example.com'
                    }
                ];
            }
        }
    };

    function channel_kind_label(kind) {
        if (kind === 'slack') return gettext('Slack');
        if (kind === 'webhook') return gettext('Webhook');
        if (PROVIDER_META[kind]) return PROVIDER_META[kind].label;
        return kind || '';
    }

    function channel_kind_glyph(kind) {
        if (kind === 'slack') return 'slack';
        if (kind === 'webhook') return 'webhook';
        if (PROVIDER_META[kind]) return PROVIDER_META[kind].glyph;
        return 'webhook';
    }

    // ==========================
    // = Delivery log & replay  =
    // ==========================

    function delivery_event_label(event) {
        var labels = {
            story: gettext('Story'),
            summary: gettext('Summary'),
            keyword: gettext('Keyword alert'),
            spike: gettext('Spike alert'),
            broken_feed: gettext('Broken feed'),
            test: gettext('Test post'),
            replay: gettext('Replay'),
            connected: gettext('Connected')
        };
        return labels[event] || gettext('Alert');
    }

    function delivery_status_label(row) {
        var outcome = row && row.outcome ? String(row.outcome) : '';
        if (outcome === 'accepted') {
            return { label: gettext('Delivered'), tone: 'good' };
        }
        if (outcome === 'unverified') {
            return { label: gettext('Awaiting verification'), tone: 'wait' };
        }
        if (outcome === 'rate_limited') {
            return { label: gettext('Rate limited'), tone: 'wait' };
        }
        if (outcome === 'too_large') {
            return { label: gettext('Too large'), tone: 'wait' };
        }
        if (outcome === 'unreachable') {
            return { label: gettext('Unreachable'), tone: 'bad' };
        }
        if (outcome === 'gone') {
            return { label: gettext('Address gone'), tone: 'bad' };
        }
        if (outcome === 'redirect') {
            return { label: gettext('Redirect refused'), tone: 'bad' };
        }
        if (outcome === 'unreadable') {
            return { label: gettext('Credentials unreadable'), tone: 'bad' };
        }
        if (outcome === 'rejected') {
            return { label: gettext('Rejected'), tone: 'bad' };
        }
        var http_match = outcome.match(/^http_(\d{3})$/);
        if (http_match) {
            return {
                label: interpolate(gettext('HTTP %(status)s'), { status: http_match[1] }, true),
                tone: 'bad'
            };
        }
        return { label: gettext('Failed'), tone: 'bad' };
    }

    function format_delivery_row(row, fmt) {
        row = row || {};
        var status = delivery_status_label(row);
        var time_text = '';
        if (row.at) {
            var date = new Date(Number(row.at) * 1000);
            if (!isNaN(date.getTime())) {
                if (fmt && fmt.day && fmt.time) {
                    var now = new Date();
                    var same_day = date.getFullYear() === now.getFullYear() &&
                        date.getMonth() === now.getMonth() &&
                        date.getDate() === now.getDate();
                    time_text = same_day ? fmt.time(date) : (fmt.day(date) + ' ' + fmt.time(date));
                } else {
                    time_text = date.toISOString().replace('T', ' ').slice(0, 16) + ' UTC';
                }
            }
        }
        return {
            id: row.id,
            delivery_id: row.delivery_id || '',
            event: row.event || '',
            event_label: delivery_event_label(row.event),
            outcome: row.outcome || '',
            status_label: status.label,
            tone: status.tone,
            http_status: row.http_status !== undefined ? row.http_status : null,
            http_status_text: row.http_status ? interpolate(gettext('HTTP %(status)s'), { status: row.http_status }, true) : '',
            duration_ms: typeof row.duration_ms === 'number' ? row.duration_ms : null,
            duration_text: typeof row.duration_ms === 'number' ? interpolate(gettext('%(ms)s ms'), { ms: row.duration_ms }, true) : '',
            attempt: row.attempt || 1,
            summary: row.summary || '',
            time_text: time_text,
            can_replay: !!row.can_replay
        };
    }

    // ==========================
    // = Broken feed alerts     =
    // ==========================

    function broken_feed_summary(item) {
        if (!item) return '';
        var details = item.details || {};
        if (item.reason === 'exception') {
            var hours = parseInt(details.hours_failing, 10) || 24;
            return interpolate(
                ngettext('Failing to fetch for %(hours)s hour', 'Failing to fetch for %(hours)s hours', hours),
                { hours: hours },
                true
            );
        }
        var days = parseInt(details.silent_days, 10) || 7;
        return interpolate(
            ngettext('Silent for %(days)s day', 'Silent for %(days)s days', days),
            { days: days },
            true
        );
    }

    // ==========================
    // = Alert notice sentences =
    // ==========================

    // team_alerts.js: title, body, action_label, and glyph for keyword_alert, spike_alert, and broken_feed
    // notices in TeamNoticeToast and For You (reader.js, views/team_places_view.js).
    function notice_sentence(notice) {
        if (!notice || !notice.kind) return null;
        var extra = notice.extra || {};
        if (notice.kind === 'keyword_alert') {
            var kw_name = extra.alert_name || extra.query || gettext('Keyword alert');
            return {
                title: interpolate(gettext('Keyword alert: %(name)s'), { name: kw_name }, true),
                body: extra.story_title || notice.story_title || notice.text || gettext('A story matched your team keyword alert.'),
                action_label: notice.story_hash ? gettext('Open story') : gettext('Open folder'),
                glyph: 'search'
            };
        }
        if (notice.kind === 'spike_alert') {
            var spike_name = extra.alert_name || extra.query || gettext('Keyword spike');
            var count = parseInt(extra.count, 10) || 0;
            var window_minutes = parseInt(extra.window_minutes, 10) || 60;
            return {
                title: count ?
                    interpolate(
                        ngettext('Spike on %(name)s (%(count)s story in %(minutes)s min)',
                            'Spike on %(name)s (%(count)s stories in %(minutes)s min)', count),
                        { name: spike_name, count: count, minutes: window_minutes },
                        true
                    ) :
                    interpolate(gettext('Spike on %(name)s'), { name: spike_name }, true),
                body: extra.story_title || notice.story_title || notice.text || gettext('Unusual burst of matching stories.'),
                action_label: notice.story_hash ? gettext('Open story') : gettext('Open folder'),
                glyph: 'spike'
            };
        }
        if (notice.kind === 'broken_feed') {
            var feed_title = extra.feed_title || gettext('A team feed');
            return {
                title: extra.reason === 'silent' ?
                    interpolate(gettext('%(feed)s has gone quiet'), { feed: feed_title }, true) :
                    interpolate(gettext('%(feed)s is failing to fetch'), { feed: feed_title }, true),
                body: notice.text || gettext('Check this feed in your team folders.'),
                action_label: gettext('Open notifications'),
                glyph: 'warning'
            };
        }
        return null;
    }

    return {
        MINUTES_PER_DAY: MINUTES_PER_DAY,
        DAY_BITS: DAY_BITS,
        WEEKDAYS: WEEKDAYS,
        WEEKEND: WEEKEND,
        ALL_DAYS: ALL_DAYS,
        MATCH_FIELDS: MATCH_FIELDS,
        PROVIDER_KINDS: PROVIDER_KINDS,
        ALL_CHANNEL_KINDS: ALL_CHANNEL_KINDS,
        PAGERDUTY_SEVERITIES: PAGERDUTY_SEVERITIES,
        OPSGENIE_REGIONS: OPSGENIE_REGIONS,
        OPSGENIE_PRIORITIES: OPSGENIE_PRIORITIES,
        COMMON_TIMEZONES: COMMON_TIMEZONES,
        PROVIDER_META: PROVIDER_META,
        browser_timezone: browser_timezone,
        timezone_choices: timezone_choices,
        is_valid_timezone: is_valid_timezone,
        minute_to_hhmm: minute_to_hhmm,
        format_minute: format_minute,
        parse_time: parse_time,
        day_short_names: day_short_names,
        has_day: has_day,
        toggle_day: toggle_day,
        days_summary: days_summary,
        validate_window: validate_window,
        quiet_hours_summary: quiet_hours_summary,
        active_schedule_summary: active_schedule_summary,
        match_field_label: match_field_label,
        validate_keyword_alert: validate_keyword_alert,
        keyword_alert_summary: keyword_alert_summary,
        channel_kind_label: channel_kind_label,
        channel_kind_glyph: channel_kind_glyph,
        delivery_event_label: delivery_event_label,
        delivery_status_label: delivery_status_label,
        format_delivery_row: format_delivery_row,
        broken_feed_summary: broken_feed_summary,
        notice_sentence: notice_sentence
    };
});
