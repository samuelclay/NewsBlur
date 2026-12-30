// team_schedules.js: pure rules and formatters for Coverage and schedules (Step 18: apps/team/schedules.py,
// time_off.py, handoffs.py, escalation.py, unread_alerts.py, coverage_report.py). Covers the timetable Days grid
// (weekly repeating shifts + dated override shifts), timezone dual-time display, rotation preview & one-off "Hand it
// on" override, Time off status & cover helpers, handoff banner pinning & shift-end prompt, live team:handoff:
// parsing, schedule notice copy, and Coverage first-read duration & 12-week trend bars.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_schedules = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_schedules.js: Mon=1 .. Sun=64, matching apps/team/schedules.py DAY_BITS.
    var DAY_BITS = [1, 2, 4, 8, 16, 32, 64];
    var MINUTES_PER_DAY = 1440;
    var ESCALATE_OPTIONS = [5, 15, 30, 60];
    var HANDOFF_VISIBLE_SECONDS = 24 * 60 * 60;
    var SHIFT_END_PROMPT_SECONDS = 30 * 60;
    var RECENT_HANDOFF_GRACE_SECONDS = 60 * 60;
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

    function day_short_names() {
        return [
            pgettext('day of week short', 'Mon'),
            pgettext('day of week short', 'Tue'),
            pgettext('day of week short', 'Wed'),
            pgettext('day of week short', 'Thu'),
            pgettext('day of week short', 'Fri'),
            pgettext('day of week short', 'Sat'),
            pgettext('day of week short', 'Sun')
        ];
    }

    function day_initial_names() {
        return [
            pgettext('day of week letter', 'M'),
            pgettext('day of week letter', 'T'),
            pgettext('day of week letter', 'W'),
            pgettext('day of week letter', 'T'),
            pgettext('day of week letter', 'F'),
            pgettext('day of week letter', 'S'),
            pgettext('day of week letter', 'S')
        ];
    }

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

    // team_schedules.js: timezone list for the schedule editor, keeping the current/browser zones present.
    function timezone_choices(current_tz, local_tz) {
        var list = COMMON_TIMEZONES.slice();
        var extras = [current_tz, local_tz];
        for (var i = 0; i < extras.length; i++) {
            var tz = extras[i];
            if (tz && list.indexOf(tz) === -1) list.unshift(tz);
        }
        return list;
    }

    function minute_to_hhmm(minute) {
        var clamped = ((parseInt(minute, 10) || 0) % MINUTES_PER_DAY + MINUTES_PER_DAY) % MINUTES_PER_DAY;
        var h = Math.floor(clamped / 60);
        var m = clamped % 60;
        return pad2(h) + ':' + pad2(m);
    }

    function hhmm_to_minute(value) {
        if (typeof value === 'number' && !isNaN(value)) {
            return Math.max(0, Math.min(MINUTES_PER_DAY, Math.floor(value)));
        }
        var match = String(value || '').trim().match(/^(\d{1,2}):(\d{2})$/);
        if (!match) return null;
        var h = parseInt(match[1], 10);
        var m = parseInt(match[2], 10);
        if (h === 24 && m === 0) return MINUTES_PER_DAY;
        if (h < 0 || h > 23 || m < 0 || m > 59) return null;
        return h * 60 + m;
    }

    // team_schedules.js: normalize a UI shift or override range for apps/team/schedules.py (_clean_shifts):
    // end_minute=0 ("00:00") becomes 1440 (midnight) and start === end becomes 0/1440 (all day).
    function normalize_shift_range(start_minute, end_minute) {
        if (start_minute === null || start_minute === undefined || end_minute === null || end_minute === undefined) {
            return null;
        }
        var start = parseInt(start_minute, 10);
        var end = parseInt(end_minute, 10);
        if (isNaN(start) || isNaN(end) || start < 0 || start > MINUTES_PER_DAY || end < 0 || end > MINUTES_PER_DAY) {
            return null;
        }
        if (start === end || (start === 0 && end === MINUTES_PER_DAY) || (start === MINUTES_PER_DAY && end === 0)) {
            return { start_minute: 0, end_minute: MINUTES_PER_DAY };
        }
        if (start === MINUTES_PER_DAY) start = 0;
        if (end === 0) end = MINUTES_PER_DAY;
        if (start === end) {
            return { start_minute: 0, end_minute: MINUTES_PER_DAY };
        }
        return { start_minute: start, end_minute: end };
    }

    function format_minute(minute, lang) {
        var clamped = ((parseInt(minute, 10) || 0) % MINUTES_PER_DAY + MINUTES_PER_DAY) % MINUTES_PER_DAY;
        var h = Math.floor(clamped / 60);
        var m = clamped % 60;
        try {
            var sample = new Date(Date.UTC(2026, 0, 5, h, m, 0));
            return new Intl.DateTimeFormat(lang || 'en', {
                hour: 'numeric',
                minute: '2-digit',
                timeZone: 'UTC'
            }).format(sample);
        } catch (e) {
            return pad2(h) + ':' + pad2(m);
        }
    }

    function format_range(start_minute, end_minute, lang) {
        if (start_minute === end_minute || (start_minute === 0 && end_minute === MINUTES_PER_DAY)) return gettext('All day');
        var start_text = format_minute(start_minute, lang);
        var end_text = format_minute(end_minute, lang);
        if (end_minute < start_minute) {
            return interpolate(gettext('%(start)s – %(end)s (next day)'), { start: start_text, end: end_text }, true);
        }
        return interpolate(gettext('%(start)s – %(end)s'), { start: start_text, end: end_text }, true);
    }

    // team_schedules.js: Q1 dual-time helper — convert a minute-of-day from schedule_tz to viewer_tz using
    // ref_date (defaults to today) so a teammate in another timezone sees their local equivalent beside it.
    function tz_offset_minutes(tz, ref_date) {
        try {
            var d = ref_date instanceof Date ? ref_date : new Date();
            var parts = new Intl.DateTimeFormat('en-US', {
                timeZone: tz,
                year: 'numeric',
                month: '2-digit',
                day: '2-digit',
                hour: '2-digit',
                minute: '2-digit',
                hour12: false
            }).formatToParts(d);
            var map = {};
            for (var i = 0; i < parts.length; i++) map[parts[i].type] = parts[i].value;
            var hh = parseInt(map.hour, 10);
            if (hh === 24) hh = 0;
            var as_utc = Date.UTC(
                parseInt(map.year, 10),
                parseInt(map.month, 10) - 1,
                parseInt(map.day, 10),
                hh,
                parseInt(map.minute, 10)
            );
            return Math.round((as_utc - d.getTime()) / 60000);
        } catch (e) {
            return null;
        }
    }

    function convert_minute_between_zones(minute, from_tz, to_tz, ref_date) {
        if (!from_tz || !to_tz || from_tz === to_tz) return null;
        var off_from = tz_offset_minutes(from_tz, ref_date);
        var off_to = tz_offset_minutes(to_tz, ref_date);
        if (off_from === null || off_to === null || off_from === off_to) return null;
        var shifted = minute + (off_to - off_from);
        var day_delta = Math.floor(shifted / MINUTES_PER_DAY);
        var local_minute = ((shifted % MINUTES_PER_DAY) + MINUTES_PER_DAY) % MINUTES_PER_DAY;
        return { minute: local_minute, day_delta: day_delta };
    }

    function format_local_range_note(start_minute, end_minute, schedule_tz, viewer_tz, lang, ref_date) {
        if (!schedule_tz || !viewer_tz || schedule_tz === viewer_tz || start_minute === end_minute ||
            (start_minute === 0 && end_minute === MINUTES_PER_DAY)) return null;
        var local_start = convert_minute_between_zones(start_minute, schedule_tz, viewer_tz, ref_date);
        var local_end = convert_minute_between_zones(end_minute, schedule_tz, viewer_tz, ref_date);
        if (!local_start || !local_end) return null;
        var end_min = (local_end.minute === 0 && local_start.minute !== 0) ? MINUTES_PER_DAY : local_end.minute;
        return interpolate(gettext('%(range)s your time'), {
            range: format_range(local_start.minute, end_min, lang)
        }, true);
    }

    function format_days_mask(days) {
        var mask = parseInt(days, 10) || 0;
        if (mask === 127) return gettext('Every day');
        if (mask === 31) return gettext('Mon–Fri');
        if (mask === 96) return gettext('Sat–Sun');
        var short_names = day_short_names();
        var picked = [];
        for (var i = 0; i < DAY_BITS.length; i++) {
            if (mask & DAY_BITS[i]) picked.push(short_names[i]);
        }
        return picked.join(', ');
    }

    function member_by_id(members, user_id) {
        var list = members || [];
        for (var i = 0; i < list.length; i++) {
            if (list[i].user_id === user_id) return list[i];
        }
        return null;
    }

    function join_names(names, lang) {
        var clean = (names || []).filter(Boolean);
        if (!clean.length) return '';
        try {
            return new Intl.ListFormat(lang || 'en', { style: 'long', type: 'conjunction' }).format(clean);
        } catch (e) {
            return clean.join(', ');
        }
    }

    function member_names(user_ids, members, viewer_id, lang) {
        var names = [];
        for (var i = 0; i < (user_ids || []).length; i++) {
            var uid = user_ids[i];
            if (viewer_id && uid === viewer_id) {
                names.push(gettext('you'));
            } else {
                var m = member_by_id(members, uid);
                if (m && m.username) names.push(m.username);
            }
        }
        return join_names(names, lang);
    }

    function avatar_hue(name) {
        var s = String(name || '');
        var h = 0;
        for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) % 360;
        return h;
    }

    // team_schedules.js: Days grid geometry for W1. Each row is one day of the week (Mon..Sun, 0..6) across 0..1440
    // minutes. Weekly repeating shifts (date == null, days > 0) are projected onto each day they cover, wrapping
    // overnight shifts onto the following day's morning segment. Uncovered spans are returned as gaps so the grid
    // shades them inline and summarizes uncovered hours per week.
    function build_week_grid(shifts, members, schedule_tz, viewer_tz, lang, ref_date) {
        var names = day_short_names();
        var rows = [];
        for (var d = 0; d < 7; d++) {
            rows.push({
                day_index: d,
                day_bit: DAY_BITS[d],
                day_name: names[d],
                segments: [],
                gaps: [],
                covered_minutes: 0
            });
        }
        var weekly = [];
        var overrides = [];
        for (var i = 0; i < (shifts || []).length; i++) {
            var shift = shifts[i];
            if (!shift) continue;
            if (shift.date) {
                overrides.push({ index: i, shift: shift });
            } else if ((shift.days || 0) > 0) {
                weekly.push({ index: i, shift: shift });
            }
        }

        for (var w = 0; w < weekly.length; w++) {
            var item = weekly[w];
            var s = item.shift;
            var member = member_by_id(members, s.user_id);
            var username = member ? member.username : gettext('Former teammate');
            var hue = avatar_hue(username);
            var start = Math.max(0, Math.min(MINUTES_PER_DAY - 1, parseInt(s.start_minute, 10) || 0));
            var end = Math.max(0, Math.min(MINUTES_PER_DAY, parseInt(s.end_minute, 10) || 0));
            var all_day = start === end || (start === 0 && end === MINUTES_PER_DAY);
            var overnight = !all_day && end < start;
            var local_note = format_local_range_note(start, end, schedule_tz, viewer_tz, lang, ref_date);
            for (var day = 0; day < 7; day++) {
                if (!(s.days & DAY_BITS[day])) continue;
                if (all_day) {
                    rows[day].segments.push({
                        shift_index: item.index,
                        user_id: s.user_id,
                        username: username,
                        hue: hue,
                        start_minute: 0,
                        end_minute: MINUTES_PER_DAY,
                        start_pct: 0,
                        width_pct: 100,
                        label: format_range(start, end, lang),
                        local_note: local_note,
                        continues_next: false,
                        from_previous: false
                    });
                } else if (!overnight) {
                    rows[day].segments.push({
                        shift_index: item.index,
                        user_id: s.user_id,
                        username: username,
                        hue: hue,
                        start_minute: start,
                        end_minute: end,
                        start_pct: (start / MINUTES_PER_DAY) * 100,
                        width_pct: ((end - start) / MINUTES_PER_DAY) * 100,
                        label: format_range(start, end, lang),
                        local_note: local_note,
                        continues_next: false,
                        from_previous: false
                    });
                } else {
                    rows[day].segments.push({
                        shift_index: item.index,
                        user_id: s.user_id,
                        username: username,
                        hue: hue,
                        start_minute: start,
                        end_minute: MINUTES_PER_DAY,
                        start_pct: (start / MINUTES_PER_DAY) * 100,
                        width_pct: ((MINUTES_PER_DAY - start) / MINUTES_PER_DAY) * 100,
                        label: format_range(start, end, lang),
                        local_note: local_note,
                        continues_next: true,
                        from_previous: false
                    });
                    var next_day = (day + 1) % 7;
                    if (end > 0) {
                        rows[next_day].segments.push({
                            shift_index: item.index,
                            user_id: s.user_id,
                            username: username,
                            hue: hue,
                            start_minute: 0,
                            end_minute: end,
                            start_pct: 0,
                            width_pct: (end / MINUTES_PER_DAY) * 100,
                            label: format_range(start, end, lang),
                            local_note: local_note,
                            continues_next: false,
                            from_previous: true
                        });
                    }
                }
            }
        }

        var total_covered_minutes = 0;
        for (var r = 0; r < 7; r++) {
            var row = rows[r];
            row.segments.sort(function (a, b) { return a.start_minute - b.start_minute || a.user_id - b.user_id; });
            // Assign non-overlapping lanes when shifts overlap on the same day.
            var lane_ends = [];
            for (var k = 0; k < row.segments.length; k++) {
                var seg = row.segments[k];
                var placed = -1;
                for (var l = 0; l < lane_ends.length; l++) {
                    if (lane_ends[l] <= seg.start_minute) {
                        placed = l;
                        break;
                    }
                }
                if (placed === -1) {
                    placed = lane_ends.length;
                    lane_ends.push(seg.end_minute);
                } else {
                    lane_ends[placed] = seg.end_minute;
                }
                seg.lane = placed;
            }
            row.lanes = Math.max(1, lane_ends.length);

            // Merge covered intervals to compute exact gap intervals on this day.
            var merged = [];
            for (var m = 0; m < row.segments.length; m++) {
                var cur = row.segments[m];
                if (!merged.length || cur.start_minute > merged[merged.length - 1][1]) {
                    merged.push([cur.start_minute, cur.end_minute]);
                } else if (cur.end_minute > merged[merged.length - 1][1]) {
                    merged[merged.length - 1][1] = cur.end_minute;
                }
            }
            var cursor = 0;
            for (var g = 0; g < merged.length; g++) {
                if (merged[g][0] > cursor) {
                    row.gaps.push({
                        start_minute: cursor,
                        end_minute: merged[g][0],
                        start_pct: (cursor / MINUTES_PER_DAY) * 100,
                        width_pct: ((merged[g][0] - cursor) / MINUTES_PER_DAY) * 100
                    });
                }
                row.covered_minutes += (merged[g][1] - merged[g][0]);
                cursor = merged[g][1];
            }
            if (cursor < MINUTES_PER_DAY) {
                row.gaps.push({
                    start_minute: cursor,
                    end_minute: MINUTES_PER_DAY,
                    start_pct: (cursor / MINUTES_PER_DAY) * 100,
                    width_pct: ((MINUTES_PER_DAY - cursor) / MINUTES_PER_DAY) * 100
                });
            }
            total_covered_minutes += row.covered_minutes;
        }

        overrides.sort(function (a, b) {
            return String(a.shift.date).localeCompare(String(b.shift.date)) ||
                (a.shift.start_minute || 0) - (b.shift.start_minute || 0);
        });
        var gap_hours = Math.round(((7 * MINUTES_PER_DAY - total_covered_minutes) / 60) * 10) / 10;
        return {
            rows: rows,
            weekly_count: weekly.length,
            overrides: overrides.map(function (item) {
                var m = member_by_id(members, item.shift.user_id);
                return {
                    shift_index: item.index,
                    user_id: item.shift.user_id,
                    username: m ? m.username : gettext('Former teammate'),
                    date: item.shift.date,
                    start_minute: item.shift.start_minute,
                    end_minute: item.shift.end_minute,
                    label: format_range(item.shift.start_minute, item.shift.end_minute, lang),
                    local_note: format_local_range_note(item.shift.start_minute, item.shift.end_minute, schedule_tz, viewer_tz, lang, ref_date)
                };
            }),
            gap_hours: gap_hours
        };
    }

    // team_schedules.js: human-readable rotation summary + active override check ("Hand it on").
    function rotation_summary(schedule, members, viewer_id, now_sec, lang) {
        if (!schedule || schedule.kind !== 'rotation') return null;
        var days = schedule.turn_days || 7;
        var time_text = format_minute(schedule.turn_minute || 0, lang);
        var cadence = interpolate(
            ngettext('Changes every %(days)s day at %(time)s (%(tz)s)',
                'Changes every %(days)s days at %(time)s (%(tz)s)', days),
            { days: days, time: time_text, tz: schedule.timezone || 'UTC' },
            true
        );
        var now = now_sec || Math.floor(Date.now() / 1000);
        var override_active = !!(schedule.turn_override_user_id && schedule.turn_override_until && schedule.turn_override_until > now);
        var override_name = override_active ? member_names([schedule.turn_override_user_id], members, viewer_id, lang) : null;
        return {
            cadence: cadence,
            override_active: override_active,
            override_user_id: override_active ? schedule.turn_override_user_id : null,
            override_name: override_name,
            override_until: override_active ? schedule.turn_override_until : null
        };
    }

    function format_short_time_unix(unix_sec, now_sec, lang) {
        if (!unix_sec) return '';
        var d = new Date(unix_sec * 1000);
        var now = new Date((now_sec || Math.floor(Date.now() / 1000)) * 1000);
        var same_day = d.getFullYear() === now.getFullYear() &&
            d.getMonth() === now.getMonth() &&
            d.getDate() === now.getDate();
        try {
            if (same_day) {
                return new Intl.DateTimeFormat(lang || 'en', { hour: 'numeric', minute: '2-digit' }).format(d);
            }
            return new Intl.DateTimeFormat(lang || 'en', {
                weekday: 'short',
                hour: 'numeric',
                minute: '2-digit'
            }).format(d);
        } catch (e) {
            return d.toISOString();
        }
    }

    function format_iso_date(iso_date, lang) {
        if (!iso_date) return '';
        var parts = String(iso_date).split('-');
        if (parts.length !== 3) return iso_date;
        try {
            var d = new Date(Date.UTC(parseInt(parts[0], 10), parseInt(parts[1], 10) - 1, parseInt(parts[2], 10), 12));
            return new Intl.DateTimeFormat(lang || 'en', {
                month: 'short',
                day: 'numeric',
                timeZone: 'UTC'
            }).format(d);
        } catch (e) {
            return iso_date;
        }
    }

    // team_schedules.js: concise On-duty line for folder banner, folder list, or Coverage.
    function duty_status_line(entry, members, viewer_id, now_sec, lang) {
        if (!entry || (!entry.schedule_folder_id && !entry.schedule && !entry.on_duty)) return null;
        var on_duty = entry.on_duty || [];
        var fallback = !!entry.schedule_fallback;
        var next_change = entry.next_change || null;
        var next_on_duty = entry.next_on_duty || [];
        var primary;
        if (on_duty.length) {
            primary = interpolate(gettext('On duty: %(names)s'), {
                names: member_names(on_duty, members, viewer_id, lang)
            }, true);
        } else if (fallback) {
            primary = gettext('Gap in schedule — falling back to assigned teammates');
        } else {
            primary = gettext('No one on duty right now');
        }
        var next_line = null;
        if (next_change) {
            var when = format_short_time_unix(next_change, now_sec, lang);
            if (next_on_duty.length) {
                next_line = interpolate(gettext('Next: %(names)s at %(when)s'), {
                    names: member_names(next_on_duty, members, viewer_id, lang),
                    when: when
                }, true);
            } else {
                next_line = interpolate(gettext('Shift ends %(when)s'), { when: when }, true);
            }
        }
        return {
            on_duty: on_duty,
            fallback: fallback,
            primary: primary,
            next_line: next_line,
            viewer_on_duty: !!(viewer_id && on_duty.indexOf(viewer_id) !== -1),
            is_rotation: entry.schedule_kind === 'rotation' || (entry.schedule && entry.schedule.kind === 'rotation')
        };
    }

    // team_schedules.js: Time off helpers (Q7, Q8, Q9).
    function can_manage_time_off(team, target_user_id, viewer_id) {
        if (!team || team.status !== 'active') return false;
        if (target_user_id === viewer_id) return true;
        return !!team.can_edit_folders;
    }

    function time_off_for_user(time_off_list, user_id) {
        var matches = (time_off_list || []).filter(function (row) {
            return row && row.user_id === user_id;
        });
        if (!matches.length) return null;
        // Prefer active Time off over upcoming.
        for (var i = 0; i < matches.length; i++) {
            if (matches[i].active) return matches[i];
        }
        matches.sort(function (a, b) { return String(a.starts).localeCompare(String(b.starts)); });
        return matches[0];
    }

    function time_off_badge_text(entry, lang) {
        if (!entry) return null;
        if (entry.active) {
            if (entry.ends) {
                return interpolate(gettext('On Time off until %(date)s'), {
                    date: format_iso_date(entry.ends, lang)
                }, true);
            }
            return gettext('On Time off (until back)');
        }
        if (entry.ends) {
            return interpolate(gettext('Time off %(start)s – %(end)s'), {
                start: format_iso_date(entry.starts, lang),
                end: format_iso_date(entry.ends, lang)
            }, true);
        }
        return interpolate(gettext('Time off from %(start)s'), {
            start: format_iso_date(entry.starts, lang)
        }, true);
    }

    function today_iso_local(now_date) {
        var d = now_date instanceof Date ? now_date : new Date();
        return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
    }

    // team_schedules.js: Handoff note pubsub parser, pinning check, and shift-end prompt (W4, Q10).
    function parse_handoff_message(message) {
        if (typeof message !== 'string' || message.indexOf('team:handoff:') !== 0) return null;
        var rest = message.slice('team:handoff:'.length);
        var sep = rest.indexOf(':');
        if (sep === -1) return null;
        var folder_id = parseInt(rest.slice(0, sep), 10);
        if (isNaN(folder_id)) return null;
        try {
            var payload = JSON.parse(rest.slice(sep + 1));
            if (!payload || typeof payload !== 'object') return null;
            return { folder_id: folder_id, payload: payload };
        } catch (e) {
            return null;
        }
    }

    function is_handoff_visible(note, now_sec) {
        if (!note || !note.id) return false;
        var now = now_sec || Math.floor(Date.now() / 1000);
        var created = note.created_at || 0;
        var for_until = note.for_until || 0;
        return (now - created) <= HANDOFF_VISIBLE_SECONDS || for_until > now;
    }

    function is_handoff_pinned(note, now_sec) {
        if (!note || !note.for_until) return false;
        var now = now_sec || Math.floor(Date.now() / 1000);
        return note.for_until > now;
    }

    // team_schedules.js: gentle shift-end prompt when the viewer is on duty and their shift ends within 30 minutes,
    // unless they already left a handoff note for this folder within the last hour.
    function should_show_shift_end_prompt(folder_entry, viewer_id, now_sec, latest_handoff) {
        if (!folder_entry || !viewer_id || !folder_entry.next_change) return null;
        var on_duty = folder_entry.on_duty || [];
        if (on_duty.indexOf(viewer_id) === -1) return null;
        var now = now_sec || Math.floor(Date.now() / 1000);
        var seconds_left = folder_entry.next_change - now;
        if (seconds_left <= 0 || seconds_left > SHIFT_END_PROMPT_SECONDS) return null;
        if (latest_handoff && latest_handoff.author_id === viewer_id &&
            latest_handoff.created_at && (now - latest_handoff.created_at) < RECENT_HANDOFF_GRACE_SECONDS) {
            return null;
        }
        return {
            minutes_left: Math.max(1, Math.ceil(seconds_left / 60)),
            next_on_duty: folder_entry.next_on_duty || []
        };
    }

    // team_schedules.js: copy for all 6 new schedule notice kinds (S6) in TeamNoticeToast and For You.
    function notice_copy(notice, members, lang) {
        if (!notice || !notice.kind) return null;
        var extra = notice.extra || {};
        var folder_title = extra.folder_title || '';
        switch (notice.kind) {
            case 'cover_started': {
                var off_name = extra.off_username || notice.actor_username || gettext('A teammate');
                var folders = (extra.folders || []).length ? join_names(extra.folders, lang) : folder_title;
                return {
                    title: interpolate(gettext('Covering for %(name)s'), { name: off_name }, true),
                    body: folders ?
                        interpolate(gettext('You\'re covering %(folders)s while %(name)s is on Time off.'), {
                            folders: folders,
                            name: off_name
                        }, true) :
                        interpolate(gettext('%(name)s is on Time off and you\'re covering.'), { name: off_name }, true),
                    action_label: gettext('Open')
                };
            }
            case 'cover_ended': {
                var back_name = extra.off_username || notice.actor_username || gettext('Your teammate');
                return {
                    title: interpolate(gettext('%(name)s is back from Time off'), { name: back_name }, true),
                    body: gettext('Your Time off cover has ended.'),
                    action_label: gettext('Open')
                };
            }
            case 'your_turn':
                return {
                    title: folder_title ?
                        interpolate(gettext('Your turn on %(folder)s'), { folder: folder_title }, true) :
                        gettext('Your turn on duty'),
                    body: notice.text || gettext('You\'re on duty for this rotation now.'),
                    action_label: gettext('Open folder')
                };
            case 'handoff': {
                var author = notice.actor_username || gettext('A teammate');
                return {
                    title: folder_title ?
                        interpolate(gettext('%(name)s left a handoff note in %(folder)s'), {
                            name: author,
                            folder: folder_title
                        }, true) :
                        interpolate(gettext('%(name)s left a handoff note'), { name: author }, true),
                    body: notice.text || '',
                    action_label: gettext('Open folder')
                };
            }
            case 'escalation': {
                var count = extra.count || 1;
                var minutes = extra.minutes || 15;
                return {
                    title: folder_title ?
                        interpolate(gettext('Unread in %(folder)s'), { folder: folder_title }, true) :
                        gettext('Unread story escalated'),
                    body: interpolate(
                        ngettext('%(count)s story went unread for %(minutes)s minutes.',
                            '%(count)s stories went unread for %(minutes)s minutes.', count),
                        { count: count, minutes: minutes },
                        true
                    ),
                    action_label: notice.story_hash ? gettext('Open story') : gettext('Open folder')
                };
            }
            case 'unread_folder': {
                var days = extra.days || 1;
                return {
                    title: folder_title ?
                        interpolate(gettext('%(folder)s has gone unread'), { folder: folder_title }, true) :
                        gettext('Team folder has gone unread'),
                    body: interpolate(
                        ngettext('No one has read it in %(days)s day.',
                            'No one has read it in %(days)s days.', days),
                        { days: days },
                        true
                    ),
                    action_label: gettext('Open folder')
                };
            }
            default:
                return null;
        }
    }

    // team_schedules.js: compact duration formatter for Coverage time-to-first-read & 12-week trend (S5, W2).
    function format_duration(seconds) {
        if (seconds === null || seconds === undefined || isNaN(seconds)) return null;
        var s = Math.max(0, Math.round(seconds));
        if (s < 60) return gettext('< 1m');
        var mins = Math.round(s / 60);
        if (mins < 60) {
            return interpolate(gettext('%(mins)sm'), { mins: mins }, true);
        }
        var hours = Math.floor(mins / 60);
        var rem_mins = mins % 60;
        if (hours < 24) {
            return rem_mins ?
                interpolate(gettext('%(hours)sh %(mins)sm'), { hours: hours, mins: rem_mins }, true) :
                interpolate(gettext('%(hours)sh'), { hours: hours }, true);
        }
        var days = Math.floor(hours / 24);
        var rem_hours = hours % 24;
        return rem_hours ?
            interpolate(gettext('%(days)sd %(hours)sh'), { days: days, hours: rem_hours }, true) :
            interpolate(gettext('%(days)sd'), { days: days }, true);
    }

    // team_schedules.js: compute normalized bar heights for the 12-week first-read trend in Coverage.
    function trend_bars(weeks, lang) {
        var list = weeks || [];
        var max_median = 0;
        for (var i = 0; i < list.length; i++) {
            var m = list[i] && list[i].median_seconds;
            if (typeof m === 'number' && m > max_median) max_median = m;
        }
        return list.map(function (week) {
            var median = week && typeof week.median_seconds === 'number' ? week.median_seconds : null;
            var height_pct = (median !== null && max_median > 0) ? Math.max(8, Math.round((median / max_median) * 100)) : 0;
            var pct_within_hour = (week && week.read > 0 && typeof week.within_hour === 'number') ?
                Math.round((week.within_hour / week.read) * 100) : null;
            return {
                start: week.start,
                end: week.end,
                label: format_iso_date(week.start, lang),
                median_seconds: median,
                median_text: median !== null ? format_duration(median) : gettext('—'),
                height_pct: height_pct,
                stories_in: week['in'] || 0,
                stories_read: week.read,
                within_hour_pct: pct_within_hour,
                slow: median !== null && median > 8 * 3600
            };
        });
    }

    return {
        DAY_BITS: DAY_BITS,
        MINUTES_PER_DAY: MINUTES_PER_DAY,
        ESCALATE_OPTIONS: ESCALATE_OPTIONS,
        HANDOFF_VISIBLE_SECONDS: HANDOFF_VISIBLE_SECONDS,
        SHIFT_END_PROMPT_SECONDS: SHIFT_END_PROMPT_SECONDS,
        COMMON_TIMEZONES: COMMON_TIMEZONES,
        day_short_names: day_short_names,
        day_initial_names: day_initial_names,
        browser_timezone: browser_timezone,
        timezone_choices: timezone_choices,
        minute_to_hhmm: minute_to_hhmm,
        hhmm_to_minute: hhmm_to_minute,
        normalize_shift_range: normalize_shift_range,
        format_minute: format_minute,
        format_range: format_range,
        convert_minute_between_zones: convert_minute_between_zones,
        format_local_range_note: format_local_range_note,
        format_days_mask: format_days_mask,
        member_by_id: member_by_id,
        member_names: member_names,
        join_names: join_names,
        avatar_hue: avatar_hue,
        build_week_grid: build_week_grid,
        rotation_summary: rotation_summary,
        format_short_time_unix: format_short_time_unix,
        format_iso_date: format_iso_date,
        duty_status_line: duty_status_line,
        can_manage_time_off: can_manage_time_off,
        time_off_for_user: time_off_for_user,
        time_off_badge_text: time_off_badge_text,
        today_iso_local: today_iso_local,
        parse_handoff_message: parse_handoff_message,
        is_handoff_visible: is_handoff_visible,
        is_handoff_pinned: is_handoff_pinned,
        should_show_shift_end_prompt: should_show_shift_end_prompt,
        notice_copy: notice_copy,
        format_duration: format_duration,
        trend_bars: trend_bars
    };
});
