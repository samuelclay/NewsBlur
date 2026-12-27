'use strict';

// team_schedules.test.js: rules for Coverage and schedules (media/js/newsblur/common/team_schedules.js)
// and schedule/escalation/Time-off extensions in media/js/newsblur/common/team_notifications.js.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..', '..');
const read = rel => fs.readFileSync(path.join(root, rel), 'utf8');
const plain = v => JSON.parse(JSON.stringify(v));

const gettext = s => s;
const pgettext = (_ctx, s) => s;
const ngettext = (s, p, n) => (n === 1 ? s : p);
const interpolate = (fmt, obj) => fmt.replace(/%\(([^)]+)\)s/g, (_, k) => String(obj[k]));

function load_modules() {
    const context = { NEWSBLUR: {}, gettext, pgettext, ngettext, interpolate, Intl, Date, Math, JSON, parseInt, isNaN, String, Object, Array };
    vm.createContext(context);
    vm.runInContext(read('media/js/newsblur/common/team_schedules.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_notifications.js'), context);
    return {
        sched: context.NEWSBLUR.team_schedules,
        notify: context.NEWSBLUR.team_notifications
    };
}

const MEMBERS = [
    { user_id: 10, username: 'maya', role: 'owner' },
    { user_id: 11, username: 'priya', role: 'member' },
    { user_id: 12, username: 'devon', role: 'member' }
];

test('Days grid projects weekly shifts, wraps overnight shifts onto the next day, assigns overlap lanes, and separates dated overrides', () => {
    const { sched } = load_modules();
    const shifts = [
        // Mon–Fri 09:00–17:00 (540..1020)
        { user_id: 11, days: 31, date: null, start_minute: 540, end_minute: 1020 },
        // Sunday overnight 22:00–06:00 (1320..360) wraps onto Monday morning
        { user_id: 12, days: 64, date: null, start_minute: 1320, end_minute: 360 },
        // Overlapping Mon 10:00–14:00 (600..840) gets lane 1
        { user_id: 10, days: 1, date: null, start_minute: 600, end_minute: 840 },
        // Dated override (Q2): Dec 25
        { user_id: 10, days: 0, date: '2026-12-25', start_minute: 480, end_minute: 960 }
    ];

    const grid = sched.build_week_grid(shifts, MEMBERS, 'UTC', 'UTC', 'en');
    assert.equal(grid.weekly_count, 3);
    assert.equal(grid.overrides.length, 1);
    assert.equal(grid.overrides[0].date, '2026-12-25');
    assert.equal(grid.overrides[0].username, 'maya');

    // Monday has: devon 00:00-06:00 (wrapped from Sun), priya 09:00-17:00, maya 10:00-14:00 (lane 1)
    const mon = grid.rows[0];
    assert.equal(mon.segments.length, 3);
    assert.equal(mon.segments[0].from_previous, true);
    assert.equal(mon.segments[0].end_minute, 360);
    assert.equal(mon.lanes, 2);
    // Monday covered: 0..360 (6h) + 540..1020 (8h) = 14h -> 840m
    assert.equal(mon.covered_minutes, 840);
    // Sunday covered: 1320..1440 (2h) -> 120m
    assert.equal(grid.rows[6].covered_minutes, 120);
    // Total covered: Mon 14h + Tue-Fri 4*8h (32h) + Sat 0h + Sun 2h = 48h -> 120h gaps
    assert.equal(grid.gap_hours, 120);
});

test('Timezone dual-time note is omitted when zones match and converts across offsets including half-hour zones (Q1)', () => {
    const { sched } = load_modules();
    const winter = new Date('2026-01-15T12:00:00Z');
    assert.equal(sched.format_local_range_note(540, 1020, 'America/New_York', 'America/New_York', 'en', winter), null);

    // 09:00-17:00 EST (UTC-5) = 06:00-14:00 PST (UTC-8)
    const ny_to_la = sched.convert_minute_between_zones(540, 'America/New_York', 'America/Los_Angeles', winter);
    assert.deepEqual(plain(ny_to_la), { minute: 360, day_delta: 0 });

    // 09:00 UTC = 14:30 Asia/Kolkata (UTC+5:30)
    const utc_to_ist = sched.convert_minute_between_zones(540, 'UTC', 'Asia/Kolkata', winter);
    assert.deepEqual(plain(utc_to_ist), { minute: 870, day_delta: 0 });
    const note = sched.format_local_range_note(540, 1020, 'America/New_York', 'America/Los_Angeles', 'en', winter);
    assert.ok(note && note.includes('your time'));
});

test('Rotation summary detects active vs expired one-off Hand it on overrides', () => {
    const { sched } = load_modules();
    const active = sched.rotation_summary({
        kind: 'rotation',
        timezone: 'UTC',
        turn_days: 7,
        turn_minute: 540,
        turn_override_user_id: 12,
        turn_override_until: 2000
    }, MEMBERS, 10, 1500, 'en');
    assert.equal(active.override_active, true);
    assert.equal(active.override_name, 'devon');

    const expired = sched.rotation_summary({
        kind: 'rotation',
        timezone: 'UTC',
        turn_days: 7,
        turn_minute: 540,
        turn_override_user_id: 12,
        turn_override_until: 1000
    }, MEMBERS, 10, 1500, 'en');
    assert.equal(expired.override_active, false);
});

test('Shift-end prompt shows within 30 minutes of shift end and stays quiet after the viewer leaves a handoff note', () => {
    const { sched } = load_modules();
    const now = 100000;
    const entry = { on_duty: [11], next_change: now + 15 * 60, next_on_duty: [12] };

    const prompt = sched.should_show_shift_end_prompt(entry, 11, now, null);
    assert.deepEqual(plain(prompt), { minutes_left: 15, next_on_duty: [12] });

    // Not shown to someone not on duty
    assert.equal(sched.should_show_shift_end_prompt(entry, 12, now, null), null);

    // Not shown more than 30 minutes before shift end
    assert.equal(sched.should_show_shift_end_prompt({ on_duty: [11], next_change: now + 45 * 60 }, 11, now, null), null);

    // Suppressed if the viewer already left a handoff note in the last hour
    assert.equal(sched.should_show_shift_end_prompt(entry, 11, now, { author_id: 11, created_at: now - 300 }), null);
});

test('Time off permissions (Q9) and active-over-upcoming selection', () => {
    const { sched } = load_modules();
    const active_team_editor = { status: 'active', can_edit_folders: true };
    const active_team_member = { status: 'active', can_edit_folders: false };
    assert.equal(sched.can_manage_time_off(active_team_member, 11, 11), true);
    assert.equal(sched.can_manage_time_off(active_team_member, 12, 11), false);
    assert.equal(sched.can_manage_time_off(active_team_editor, 12, 10), true);
    assert.equal(sched.can_manage_time_off({ status: 'inactive', can_edit_folders: true }, 10, 10), false);

    const picked = sched.time_off_for_user([
        { id: 2, user_id: 11, starts: '2026-12-28', ends: '2026-12-30', active: false },
        { id: 1, user_id: 11, starts: '2026-12-16', ends: '2026-12-18', active: true }
    ], 11);
    assert.equal(picked.id, 1);
    assert.ok(sched.time_off_badge_text(picked, 'en').includes('On Time off until'));
});

test('Live team:handoff: parser handles new notes, deletions, and malformed strings safely', () => {
    const { sched } = load_modules();
    const created = sched.parse_handoff_message('team:handoff:42:{"id":9,"text":"Watch courts feed"}');
    assert.deepEqual(plain(created), { folder_id: 42, payload: { id: 9, text: 'Watch courts feed' } });

    const deleted = sched.parse_handoff_message('team:handoff:42:{"deleted":true,"note_id":9,"latest":null}');
    assert.equal(deleted.folder_id, 42);
    assert.equal(deleted.payload.deleted, true);

    assert.equal(sched.parse_handoff_message('team:notice:{}'), null);
    assert.equal(sched.parse_handoff_message('team:handoff:bad:{not-json'), null);
});

test('All six schedule notice kinds produce user-facing toast copy', () => {
    const { sched } = load_modules();
    const samples = [
        { kind: 'cover_started', extra: { off_username: 'priya', folders: ['Courts'] } },
        { kind: 'cover_ended', extra: { off_username: 'priya' } },
        { kind: 'your_turn', extra: { folder_title: 'Courts' } },
        { kind: 'handoff', actor_username: 'priya', text: 'Check filing', extra: { folder_title: 'Courts' } },
        { kind: 'escalation', story_hash: '1:abc', extra: { folder_title: 'Courts', count: 2, minutes: 15 } },
        { kind: 'unread_folder', extra: { folder_title: 'Courts', days: 3 } }
    ];
    for (const notice of samples) {
        const copy = sched.notice_copy(notice, MEMBERS, 'en');
        assert.ok(copy && copy.title && copy.action_label, `missing copy for ${notice.kind}`);
    }
});

test('Coverage duration formatter and 12-week trend bar scaling', () => {
    const { sched } = load_modules();
    assert.equal(sched.format_duration(30), '< 1m');
    assert.equal(sched.format_duration(900), '15m');
    assert.equal(sched.format_duration(5400), '1h 30m');
    assert.equal(sched.format_duration(90000), '1d 1h');

    const bars = sched.trend_bars([
        { start: '2026-12-01', end: '2026-12-07', median_seconds: 1800, in: 10, read: 8, within_hour: 6 },
        { start: '2026-12-08', end: '2026-12-14', median_seconds: 36000, in: 12, read: 9, within_hour: 2 }
    ], 'en');
    assert.equal(bars[0].height_pct, 8);
    assert.equal(bars[0].slow, false);
    assert.equal(bars[1].height_pct, 100);
    assert.equal(bars[1].slow, true);
    assert.equal(bars[0].within_hour_pct, 75);
});

test('team_notifications handles on_duty audience, escalate_minutes, and calm grey time_off / not_scheduled checkup cells', () => {
    const { notify } = load_modules();
    const off_view = notify.cell_view({ cell: 'time_off', until: '2026-12-20' });
    assert.equal(off_view.tone, 'off');
    assert.equal(off_view.word, 'On Time off');

    const unsched_view = notify.cell_view({ cell: 'not_scheduled' });
    assert.equal(unsched_view.tone, 'off');
    assert.equal(unsched_view.word, 'Not on shift');

    // Never counted as failing in checkup callout or rule_reach
    const checkup = {
        rules: [{ rule_id: 5, place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] }, phone: true }],
        people: [
            { user_id: 11, username: 'priya', cells: { '5': { cell: 'time_off', until: '2026-12-20' } } },
            { user_id: 12, username: 'devon', cells: { '5': { cell: 'not_scheduled' } } }
        ]
    };
    assert.deepEqual(plain(notify.callout(checkup, checkup.rules, {})), []);
    const reach = notify.rule_reach(checkup, 5, {});
    assert.equal(reach.failing.length, 0);

    // on_duty + escalate_minutes sentences & rule_params clearing
    const sentences = notify.rule_sentences({
        place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] },
        trigger: 'every',
        audience: 'on_duty',
        phone: true,
        frequency: 'immediately',
        escalate_minutes: 15
    });
    assert.ok(sentences.some(s => s.includes('whoever is on duty')));
    assert.ok(sentences.some(s => s.includes('15 minutes')));

    const cleared = notify.rule_params(1, { kind: 'folder', folder_id: 3 }, { rule_id: 5, audience: 'on_duty' }, { escalate_minutes: null });
    assert.equal(cleared.escalate_minutes, '');
});

test('hhmm_to_minute accepts 24:00, normalize_shift_range maps midnight-ending and equal-time ranges to 1440 and 0/1440, and build_week_grid renders 0/1440 all-day shifts without a 1-minute gap', () => {
    const { sched } = load_modules();

    // Parsing 24:00 -> 1440, rejecting out-of-range times
    assert.equal(sched.hhmm_to_minute('00:00'), 0);
    assert.equal(sched.hhmm_to_minute('24:00'), 1440);
    assert.equal(sched.hhmm_to_minute('24:01'), null);
    assert.equal(sched.hhmm_to_minute('25:00'), null);

    // Midnight-ending shifts: 16:00 -> 00:00 and 16:00 -> 24:00 both normalize to 960..1440
    assert.deepEqual(plain(sched.normalize_shift_range(960, 0)), { start_minute: 960, end_minute: 1440 });
    assert.deepEqual(plain(sched.normalize_shift_range(960, 1440)), { start_minute: 960, end_minute: 1440 });

    // All-day shifts: start === end (00:00..00:00 or 09:00..09:00) and 00:00..24:00 all normalize to 0..1440
    assert.deepEqual(plain(sched.normalize_shift_range(0, 0)), { start_minute: 0, end_minute: 1440 });
    assert.deepEqual(plain(sched.normalize_shift_range(540, 540)), { start_minute: 0, end_minute: 1440 });
    assert.deepEqual(plain(sched.normalize_shift_range(0, 1440)), { start_minute: 0, end_minute: 1440 });

    // Overnight shifts stay intact
    assert.deepEqual(plain(sched.normalize_shift_range(1320, 360)), { start_minute: 1320, end_minute: 360 });

    // build_week_grid: 0/1440 all-day weekly shift covers all 1440 minutes every day with zero gap
    const all_day_grid = sched.build_week_grid([
        { user_id: 11, days: 127, date: null, start_minute: 0, end_minute: 1440 }
    ], MEMBERS, 'UTC', 'UTC', 'en');
    assert.equal(all_day_grid.gap_hours, 0);
    for (const row of all_day_grid.rows) {
        assert.equal(row.covered_minutes, 1440);
        assert.equal(row.gaps.length, 0);
        assert.equal(row.segments.length, 1);
        assert.equal(row.segments[0].start_minute, 0);
        assert.equal(row.segments[0].end_minute, 1440);
        assert.equal(row.segments[0].width_pct, 100);
        assert.equal(row.segments[0].label, 'All day');
    }

    // build_week_grid: midnight-ending evening shift (16:00..24:00) covers Mon 960..1440 with no Tue wrap and no trailing gap
    const evening_grid = sched.build_week_grid([
        { user_id: 12, days: 1, date: null, start_minute: 960, end_minute: 1440 },
        { user_id: 10, days: 0, date: '2026-12-25', start_minute: 0, end_minute: 1440 },
        { user_id: 11, days: 0, date: '2026-12-26', start_minute: 960, end_minute: 1440 }
    ], MEMBERS, 'UTC', 'UTC', 'en');
    const mon = evening_grid.rows[0];
    const tue = evening_grid.rows[1];
    assert.equal(mon.segments.length, 1);
    assert.equal(mon.segments[0].start_minute, 960);
    assert.equal(mon.segments[0].end_minute, 1440);
    assert.equal(mon.covered_minutes, 480);
    assert.equal(mon.gaps.length, 1);
    assert.equal(mon.gaps[0].start_minute, 0);
    assert.equal(mon.gaps[0].end_minute, 960);
    assert.doesNotMatch(mon.segments[0].label, /next day/i);
    assert.equal(tue.segments.length, 0);

    // Dated overrides: 0/1440 displays "All day" and 960/1440 displays without "(next day)"
    assert.equal(evening_grid.overrides.length, 2);
    assert.equal(evening_grid.overrides[0].label, 'All day');
    assert.doesNotMatch(evening_grid.overrides[1].label, /next day/i);
});

test('reader_team.js shift composer, override composer, and save_folder_schedule normalize midnight-ending and all-day shifts', () => {
    const handlers = {};
    let field_values = {};
    const context = {
        NEWSBLUR: { Modal: function () {}, SettingsDialog: {}, Globals: { user_id: 10 } },
        gettext,
        pgettext,
        ngettext,
        interpolate,
        Intl,
        Date,
        Math,
        JSON,
        parseInt,
        isNaN,
        String,
        Object,
        Array,
        document: { documentElement: { lang: 'en' }, addEventListener() {}, removeEventListener() {} },
        window: { addEventListener() {}, removeEventListener() {} },
    };
    const $modal = {
        on(event, selector, fn) {
            if (event === 'click') handlers[selector] = fn;
            return $modal;
        },
        off() { return $modal; },
    };
    context.$ = Object.assign(selector => {
        if (selector === $modal) return $modal;
        return {
            val: () => (selector in field_values ? field_values[selector] : ''),
            is: () => false,
            on() { return this; },
            off() { return this; },
        };
    }, {
        trim: v => String(v || '').trim(),
    });
    vm.createContext(context);
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_schedules.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_team.js'), context);

    const saved_payloads = [];
    const folder = { id: 42, title: 'Courts', schedule: null, assignees: [11, 12] };
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: { id: 7, status: 'active' },
        $modal,
        schedule_drafts: {},
        busy: {},
        errors: {},
        tab: 'folders',
        folder_view: { folder_id: 42 },
        folders: { listing: { folders: [folder], members: MEMBERS } },
        model: {
            save_team_schedule(params) { saved_payloads.push(params); },
        },
        render() {},
        capture_drafts() {},
        keep_keys_in_dialog() {},
        set_status() {},
        show_saved() {},
        refresh_after_schedule_change() {},
    });
    dialog.bind_events();

    const draft = dialog.schedule_draft_for(folder);
    draft.mode = 'timetable';
    draft.new_days = 31;

    // Weekly shift ending at 00:00 -> 960..1440
    field_values = { '.NB-team-shift-user': '11', '.NB-team-shift-start': '16:00', '.NB-team-shift-end': '00:00' };
    handlers['.NB-team-shift-add'].call({}, { preventDefault() {} });
    // Weekly shift 00:00..00:00 -> 0..1440 (all day)
    field_values = { '.NB-team-shift-user': '12', '.NB-team-shift-start': '00:00', '.NB-team-shift-end': '00:00' };
    handlers['.NB-team-shift-add'].call({}, { preventDefault() {} });
    // Weekly shift 09:00..09:00 -> 0..1440 (all day)
    field_values = { '.NB-team-shift-user': '11', '.NB-team-shift-start': '09:00', '.NB-team-shift-end': '09:00' };
    handlers['.NB-team-shift-add'].call({}, { preventDefault() {} });
    // Override ending at 00:00 -> 960..1440
    field_values = { '.NB-team-override-date': '2026-12-25', '.NB-team-override-user': '11', '.NB-team-override-start': '16:00', '.NB-team-override-end': '00:00' };
    handlers['.NB-team-override-add'].call({}, { preventDefault() {} });
    // Override 00:00..24:00 -> 0..1440 (all day)
    field_values = { '.NB-team-override-date': '2026-12-26', '.NB-team-override-user': '12', '.NB-team-override-start': '00:00', '.NB-team-override-end': '24:00' };
    handlers['.NB-team-override-add'].call({}, { preventDefault() {} });

    assert.deepEqual(plain(draft.shifts), [
        { user_id: 11, days: 31, date: null, start_minute: 960, end_minute: 1440 },
        { user_id: 12, days: 31, date: null, start_minute: 0, end_minute: 1440 },
        { user_id: 11, days: 31, date: null, start_minute: 0, end_minute: 1440 },
        { user_id: 11, days: 0, date: '2026-12-25', start_minute: 960, end_minute: 1440 },
        { user_id: 12, days: 0, date: '2026-12-26', start_minute: 0, end_minute: 1440 },
    ]);

    // Also ensure save_folder_schedule normalizes any pre-existing unnormalized shift before JSON serialization
    draft.shifts.push({ user_id: 11, days: 1, date: null, start_minute: 1080, end_minute: 0 });
    field_values = { '.NB-team-schedule-tz': 'UTC' };
    dialog.save_folder_schedule(folder);
    assert.equal(saved_payloads.length, 1);
    const sent = JSON.parse(saved_payloads[0].shifts);
    assert.deepEqual(sent[sent.length - 1], { user_id: 11, days: 1, date: null, start_minute: 1080, end_minute: 1440 });
});
