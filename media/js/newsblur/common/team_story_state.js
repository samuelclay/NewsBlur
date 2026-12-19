// team_story_state.js: what the reader says and decides for Reading together (apps/team/story_state.py,
// story_comments.py, notices.py, presence.py, while_away.py): a story row's one quiet line of team state and counts,
// the open story's team bar and must read / assignment lines, @mention parsing and autocomplete, comment thread
// merging, site audience lookup, live presence per folder, realtime message parsing, and "While you were out" copy.
// Kept free of the DOM and Backbone so node/tests/team_story_state.test.js can test every rule directly. An account
// on no team never calls into these rules.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_story_state = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_story_state.js: matches apps/team/presence.py FADE_SECONDS.
    var PRESENCE_FADE_SECONDS = 300;

    // team_story_state.js: quick-pick reactions shown first in the reaction picker, followed by categorized Unicode
    // emoji groups so teammates can react with any single emoji (Q3).
    var QUICK_REACTIONS = ['👍', '👀', '🔥', '✅', '❤️', '😂'];

    var EMOJI_GROUPS = [
        {
            key: 'work',
            label: function () { return gettext('Editorial'); },
            emojis: ['👍', '👎', '👀', '🔥', '✅', '❤️', '🎯', '📌', '⚡', '🚨', '💡', '🔍', '📝', '📰', '📣', '🙌', '👏', '🤔', '😮', '😂', '🙏', '💯', '🚀', '⏰']
        },
        {
            key: 'faces',
            label: function () { return gettext('Faces'); },
            emojis: ['😀', '😃', '😄', '😊', '🙂', '😉', '😍', '🤩', '😎', '🤓', '🧐', '🤨', '😕', '😟', '😮', '😲', '😳', '🤯', '😬', '😅', '😢', '😭', '😤', '😴']
        },
        {
            key: 'hands',
            label: function () { return gettext('Hands'); },
            emojis: ['👌', '✌️', '🤞', '🤟', '🤘', '🤙', '👈', '👉', '👆', '👇', '☝️', '✋', '🤚', '👋', '🤝', '💪', '✍️', '🫡', '🫶', '🫵']
        },
        {
            key: 'symbols',
            label: function () { return gettext('Symbols'); },
            emojis: ['⭐', '🌟', '✨', '💥', '❗', '❓', '⚠️', '🛑', '🟢', '🟡', '🔴', '🔵', '✔️', '❌', '➕', '➖', '💬', '🏷️', '📎', '🔒']
        }
    ];

    var STATUS_KEYS = ['new', 'in_review', 'done', 'ignored'];
    var STATUS_ICONS = {
        'new': 'status-new',
        in_review: 'status-review',
        done: 'status-done',
        ignored: 'prohibit'
    };

    function list_names(names, language) {
        if (!names || !names.length) return '';
        if (typeof Intl !== 'undefined' && Intl.ListFormat) {
            return new Intl.ListFormat(language || 'en', { type: 'conjunction' }).format(names);
        }
        if (names.length === 1) return names[0];
        if (names.length === 2) return interpolate(gettext('%(a)s and %(b)s'), { a: names[0], b: names[1] }, true);
        return names.slice(0, -1).join(', ') + ', ' + names[names.length - 1];
    }

    function member_of(members, user_id) {
        if (user_id === null || user_id === undefined) return null;
        for (var i = 0; i < (members || []).length; i++) {
            if (members[i].user_id == user_id) return members[i];
        }
        return null;
    }

    // team_story_state.js: resolve a teammate id to their display info, naming former teammates from
    // team_former_readers or falling back to "a former teammate".
    function person_info(user_id, members, viewer_id, former_names) {
        var member = member_of(members, user_id);
        var is_viewer = user_id !== null && user_id !== undefined && user_id == viewer_id;
        var former_name = !member && former_names && former_names[String(user_id)];
        var name;
        var cap_name;
        if (is_viewer) {
            name = gettext('you');
            cap_name = gettext('You');
        } else if (member) {
            name = member.username;
            cap_name = member.username;
        } else if (former_name) {
            name = former_name;
            cap_name = former_name;
        } else {
            name = gettext('a former teammate');
            cap_name = gettext('A former teammate');
        }
        return {
            user_id: user_id,
            name: name,
            cap_name: cap_name,
            member: member,
            viewer: is_viewer,
            former: !member && !is_viewer,
            named: !!(member || former_name) || is_viewer
        };
    }

    function person_name(user_id, members, viewer_id, former_names, capitalize) {
        var info = person_info(user_id, members, viewer_id, former_names);
        return capitalize ? info.cap_name : info.name;
    }

    // team_story_state.js: local YYYY-MM-DD for a Date (default now).
    function local_ymd(date) {
        var d = date || new Date();
        var m = d.getMonth() + 1;
        var day = d.getDate();
        return d.getFullYear() + '-' + (m < 10 ? '0' + m : m) + '-' + (day < 10 ? '0' + day : day);
    }

    function parse_ymd(ymd) {
        if (!ymd || typeof ymd !== 'string') return null;
        var match = ymd.match(/^(\d{4})-(\d{2})-(\d{2})$/);
        if (!match) return null;
        return {
            year: parseInt(match[1], 10),
            month: parseInt(match[2], 10),
            day: parseInt(match[3], 10)
        };
    }

    function day_number(ymd) {
        var parts = parse_ymd(ymd);
        if (!parts) return null;
        return Math.floor(Date.UTC(parts.year, parts.month - 1, parts.day) / 86400000);
    }

    // team_story_state.js: classify an assignment's due date against today_ymd (YYYY-MM-DD) without timezone drift.
    function due_state(due_ymd, assign_done_at, today_ymd) {
        if (assign_done_at) return 'done';
        if (!due_ymd) return null;
        var due_num = day_number(due_ymd);
        var today_num = day_number(today_ymd || local_ymd());
        if (due_num === null || today_num === null) return null;
        var diff = due_num - today_num;
        if (diff < 0) return 'overdue';
        if (diff === 0) return 'today';
        if (diff === 1) return 'tomorrow';
        return 'later';
    }

    function format_short_ymd(ymd, language) {
        var parts = parse_ymd(ymd);
        if (!parts) return ymd || '';
        var dt = new Date(Date.UTC(parts.year, parts.month - 1, parts.day, 12, 0, 0));
        try {
            if (typeof Intl !== 'undefined' && Intl.DateTimeFormat) {
                return new Intl.DateTimeFormat(language || 'en', {
                    month: 'short',
                    day: 'numeric',
                    timeZone: 'UTC'
                }).format(dt);
            }
        } catch (e) {
            // Fall through to ISO date.
        }
        return ymd;
    }

    function format_due(due_ymd, today_ymd, language) {
        var state = due_state(due_ymd, null, today_ymd);
        if (state === 'today') return gettext('today');
        if (state === 'tomorrow') return gettext('tomorrow');
        return format_short_ymd(due_ymd, language);
    }

    function relative_time(seconds_ago) {
        seconds_ago = Math.max(0, seconds_ago || 0);
        if (seconds_ago < 60) return gettext('just now');
        if (seconds_ago < 3600) {
            var minutes = Math.floor(seconds_ago / 60);
            return interpolate(ngettext('%(count)s minute ago', '%(count)s minutes ago', minutes), { count: minutes }, true);
        }
        if (seconds_ago < 86400) {
            var hours = Math.floor(seconds_ago / 3600);
            return interpolate(ngettext('%(count)s hour ago', '%(count)s hours ago', hours), { count: hours }, true);
        }
        var days = Math.floor(seconds_ago / 86400);
        return interpolate(ngettext('%(count)s day ago', '%(count)s days ago', days), { count: days }, true);
    }

    function status_label(status) {
        if (status === 'in_review') return gettext('In review');
        if (status === 'done') return gettext('Done');
        if (status === 'ignored') return gettext('Ignored');
        return gettext('New');
    }

    function status_hint(status) {
        if (status === 'in_review') return gettext('Someone is on it');
        if (status === 'done') return gettext('Nothing more to do (marks read)');
        if (status === 'ignored') return gettext('Not for us (marks read)');
        return gettext('Nobody has looked yet');
    }

    function claim_words(team_story, members, viewer_id, former_names) {
        if (!team_story || !team_story.claimed_by) return null;
        if (team_story.claimed_by == viewer_id) return gettext('You have this');
        return interpolate(gettext('%(name)s has this'), {
            name: person_name(team_story.claimed_by, members, viewer_id, former_names)
        }, true);
    }

    // team_story_state.js: describe an assignment or handed story for a story row (short) and the open story bar
    // (long). kind drives color: overdue (red), today (amber), done (green), for-you (team accent).
    function assignment_words(team_story, members, viewer_id, former_names, today_ymd, language) {
        if (!team_story || !team_story.assignee) return null;
        var assignee = person_info(team_story.assignee, members, viewer_id, former_names);
        var by = person_info(team_story.assigned_by, members, viewer_id, former_names);
        var state = due_state(team_story.due, team_story.assign_done_at, today_ymd);

        if (state === 'done') {
            return {
                kind: 'done',
                due_state: 'done',
                short: interpolate(gettext('Done by %(name)s'), { name: assignee.name }, true),
                long: interpolate(gettext('Done by %(name)s'), { name: assignee.name }, true)
            };
        }

        if (team_story.handed) {
            if (assignee.viewer) {
                var sent_to_you = interpolate(gettext('%(name)s sent you this'), { name: by.name }, true);
                return { kind: 'for-you', due_state: state, short: sent_to_you, long: sent_to_you };
            }
            if (by.viewer) {
                var you_sent = interpolate(gettext('Sent to %(name)s'), { name: assignee.name }, true);
                return { kind: 'sent', due_state: state, short: you_sent, long: you_sent };
            }
            return {
                kind: 'sent',
                due_state: state,
                short: interpolate(gettext('Sent to %(name)s'), { name: assignee.name }, true),
                long: interpolate(gettext('%(by)s sent it to %(to)s'), { by: by.name, to: assignee.name }, true)
            };
        }

        var due_text = team_story.due ? format_due(team_story.due, today_ymd, language) : null;
        if (state === 'overdue') {
            return {
                kind: 'overdue',
                due_state: 'overdue',
                short: interpolate(gettext('%(who)s, overdue since %(date)s'), { who: assignee.cap_name, date: due_text }, true),
                long: interpolate(gettext('%(who)s, due %(date)s, overdue'), { who: assignee.cap_name, date: due_text }, true)
            };
        }
        if (!due_text) {
            var assigned_text = interpolate(gettext('Assigned to %(name)s'), { name: assignee.name }, true);
            return {
                kind: assignee.viewer ? 'for-you' : 'assigned',
                due_state: null,
                short: assigned_text,
                long: assigned_text
            };
        }
        var kind = state === 'today' ? 'today' : (assignee.viewer ? 'for-you' : 'assigned');
        var with_due = interpolate(gettext('%(who)s, due %(date)s'), { who: assignee.cap_name, date: due_text }, true);
        return { kind: kind, due_state: state, short: with_due, long: with_due };
    }

    // team_story_state.js: must read details. Server payload has must_read: {by, at, acks: [[uid, at], ...], audience}.
    // Explicit "Got it" press only (Q4); flagger is auto-acknowledged on the server.
    function must_read_info(team_story, members, viewer_id, former_names, site_viewer_ids) {
        var mr = team_story && team_story.must_read;
        if (!mr || !mr.by) return null;
        var raw_acks = Array.isArray(mr.acks) ? mr.acks : [];
        var ack_ids = [];
        var ack_times = {};
        for (var i = 0; i < raw_acks.length; i++) {
            var uid = Array.isArray(raw_acks[i]) ? raw_acks[i][0] : raw_acks[i];
            var at = Array.isArray(raw_acks[i]) ? raw_acks[i][1] : null;
            if (uid === null || uid === undefined) continue;
            ack_ids.push(uid);
            ack_times[String(uid)] = at;
        }
        var acked = viewer_id !== null && viewer_id !== undefined && ack_times.hasOwnProperty(String(viewer_id));
        var total = typeof mr.audience === 'number' && mr.audience > 0 ?
            mr.audience :
            (site_viewer_ids && site_viewer_ids.length ? site_viewer_ids.length : (members || []).length);
        if (total < ack_ids.length) total = ack_ids.length;

        var waiting_ids = [];
        var audience_ids = site_viewer_ids && site_viewer_ids.length ?
            site_viewer_ids :
            (members || []).map(function (m) { return m.user_id; });
        for (var j = 0; j < audience_ids.length; j++) {
            if (!ack_times.hasOwnProperty(String(audience_ids[j]))) {
                waiting_ids.push(audience_ids[j]);
            }
        }
        return {
            by_id: mr.by,
            by_name: person_name(mr.by, members, viewer_id, former_names),
            at: mr.at || null,
            ack_ids: ack_ids,
            ack_times: ack_times,
            acked: acked,
            count: ack_ids.length,
            total: total,
            count_words: interpolate(gettext('%(count)s of %(total)s got it'), { count: ack_ids.length, total: total }, true),
            waiting_ids: waiting_ids
        };
    }

    // team_story_state.js: sorted reactions list [{emoji, user_ids, count}] (most reactions first, then emoji).
    function reaction_list(team_story) {
        var map = team_story && team_story.reactions;
        if (!map || typeof map !== 'object') return [];
        var list = [];
        var keys = Object.keys(map);
        for (var i = 0; i < keys.length; i++) {
            var emoji = keys[i];
            var users = map[emoji];
            if (Array.isArray(users) && users.length) {
                list.push({ emoji: emoji, user_ids: users.slice(), count: users.length });
            }
        }
        list.sort(function (a, b) {
            if (b.count !== a.count) return b.count - a.count;
            return a.emoji < b.emoji ? -1 : (a.emoji > b.emoji ? 1 : 0);
        });
        return list;
    }

    function reaction_tip(emoji, user_ids, members, viewer_id, former_names, language) {
        var names = (user_ids || []).map(function (uid) {
            return person_name(uid, members, viewer_id, former_names);
        });
        return interpolate(gettext('%(emoji)s from %(names)s'), {
            emoji: emoji,
            names: list_names(names, language)
        }, true);
    }

    function thread_mentions_viewer(team_story, viewer_id) {
        if (!team_story || !Array.isArray(team_story.comment_thread) || viewer_id === null || viewer_id === undefined) {
            return false;
        }
        for (var i = 0; i < team_story.comment_thread.length; i++) {
            var c = team_story.comment_thread[i];
            if (c.removed) continue;
            if (Array.isArray(c.mentions) && c.mentions.indexOf(viewer_id) >= 0) return true;
        }
        return false;
    }

    // team_story_state.js: one quiet line of words under a story row's date line (split/grid/magazine) or title
    // (list), with reaction and comment counts at its end. Returns null when a story has nothing to say.
    function row_summary(team_story, options) {
        if (!team_story || typeof team_story !== 'object') return null;
        options = options || {};
        var members = options.members || [];
        var viewer_id = options.viewer_id;
        var former_names = options.former_names || {};
        var today_ymd = options.today_ymd || local_ymd();
        var language = options.language || 'en';
        var words = [];

        var mr = must_read_info(team_story, members, viewer_id, former_names);
        if (mr) {
            words.push({
                kind: 'must',
                icon: 'flag',
                acked: mr.acked,
                text: mr.acked ? gettext('Must read, you got it') : gettext('Must read')
            });
        }

        var assign = assignment_words(team_story, members, viewer_id, former_names, today_ymd, language);
        if (assign && assign.kind === 'for-you' && !options.in_for_you) {
            words.push({ kind: 'for-you', text: assign.short });
        }

        var claim = claim_words(team_story, members, viewer_id, former_names);
        if (claim) {
            words.push({
                kind: 'claim',
                mine: team_story.claimed_by == viewer_id,
                text: claim
            });
        }

        if (assign && assign.kind !== 'for-you') {
            words.push({ kind: assign.kind, text: assign.short });
        }

        // team_story_state.js: a finished assignment already says "Done by ...", so status "done" doesn't repeat it.
        var done_twice = assign && assign.kind === 'done' && team_story.status === 'done';
        if (team_story.status && team_story.status !== 'new' && !done_twice) {
            words.push({
                kind: 'status',
                status: team_story.status,
                text: status_label(team_story.status)
            });
        }

        var counts = [];
        var reactions = reaction_list(team_story);
        for (var i = 0; i < reactions.length; i++) {
            var r = reactions[i];
            counts.push({
                kind: 'reaction',
                emoji: r.emoji,
                count: r.count,
                tip: reaction_tip(r.emoji, r.user_ids, members, viewer_id, former_names, language)
            });
        }

        if (team_story.comments > 0) {
            var mentioned = thread_mentions_viewer(team_story, viewer_id);
            var tip = interpolate(ngettext('%(count)s comment', '%(count)s comments', team_story.comments),
                { count: team_story.comments }, true);
            if (mentioned) {
                tip = interpolate(gettext('%(comments)s, one mentions you'), { comments: tip }, true);
            }
            counts.push({
                kind: 'comments',
                icon: mentioned ? 'at' : 'comment',
                count: team_story.comments,
                mentioned: mentioned,
                tip: tip
            });
        }

        if (!words.length && !counts.length) return null;
        return { words: words, counts: counts };
    }

    // team_story_state.js: active teammates who see a site. For a private site (is_private=true, Q10), any active
    // teammate may be offered. For a team site, uses folder audiences from team_folders holding the site (or
    // team_site_receivers / team_site_readers if available, falling back to all active members).
    function site_viewers(options) {
        options = options || {};
        var members = options.members || [];
        if (options.is_private) return members.slice();

        var allowed = null;
        var folder_entries = options.folder_entries || [];
        if (folder_entries.length) {
            var union = {};
            var all = false;
            for (var i = 0; i < folder_entries.length; i++) {
                var aud = folder_entries[i] && folder_entries[i].audience;
                if (aud === 'everyone' || !Array.isArray(aud)) {
                    all = true;
                    break;
                }
                for (var j = 0; j < aud.length; j++) {
                    union[String(aud[j])] = true;
                }
            }
            if (!all) {
                for (var k = 0; k < members.length; k++) {
                    if (members[k].role === 'owner') union[String(members[k].user_id)] = true;
                }
                allowed = union;
            }
        }
        if (!allowed) return members.slice();
        return members.filter(function (m) { return !!allowed[String(m.user_id)]; });
    }

    // team_story_state.js: parse comment text into text & @mention segments for rendering. A mention starts after
    // start-of-string or whitespace/punctuation (never inside an email address like a@b.com).
    function parse_mentions(text, members, viewer_id) {
        var str = String(text == null ? '' : text);
        if (!str) return [];
        var by_lower = {};
        for (var i = 0; i < (members || []).length; i++) {
            by_lower[String(members[i].username || '').toLowerCase()] = members[i];
        }
        var segments = [];
        var re = /(^|[\s([{"'.,;:!?])(@([A-Za-z0-9_.-]+))/g;
        var last = 0;
        var match;
        while ((match = re.exec(str)) !== null) {
            var prefix = match[1];
            var token = match[2];
            var uname = match[3];
            // Strip trailing punctuation like "hello @maya." -> "@maya" + "."
            var trimmed = uname.replace(/[.,;:!?]+$/, '');
            var trailing = uname.slice(trimmed.length);
            var token_start = match.index + prefix.length;
            if (token_start > last) {
                segments.push({ type: 'text', text: str.slice(last, token_start) });
            }
            if (!trimmed) {
                segments.push({ type: 'text', text: token });
            } else {
                var found = by_lower[trimmed.toLowerCase()] || null;
                segments.push({
                    type: 'mention',
                    text: '@' + trimmed,
                    username: trimmed,
                    user_id: found ? found.user_id : null,
                    is_you: !!(found && found.user_id == viewer_id),
                    active: !!found
                });
                if (trailing) {
                    segments.push({ type: 'text', text: trailing });
                }
            }
            last = match.index + match[0].length;
        }
        if (last < str.length) {
            segments.push({ type: 'text', text: str.slice(last) });
        }
        return segments;
    }

    // team_story_state.js: extract mentioned active user_ids from text, limited to offered_members (teammates who
    // see the site). Mirrors apps/team/story_comments.py allowed_mentions.
    function extract_mention_ids(text, offered_members, viewer_id) {
        var segments = parse_mentions(text, offered_members, viewer_id);
        var seen = {};
        var ids = [];
        for (var i = 0; i < segments.length; i++) {
            var seg = segments[i];
            if (seg.type === 'mention' && seg.user_id !== null && !seen[seg.user_id]) {
                seen[seg.user_id] = true;
                ids.push(seg.user_id);
            }
        }
        return ids;
    }

    // team_story_state.js: detect whether the cursor in a comment composer is actively typing an @mention query.
    // Returns {query, start, end} (start points at '@') or null.
    function active_mention_query(text, cursor_pos) {
        var str = String(text == null ? '' : text);
        var pos = typeof cursor_pos === 'number' ? Math.max(0, Math.min(cursor_pos, str.length)) : str.length;
        var before = str.slice(0, pos);
        var match = before.match(/(^|[\s([{"'])@([A-Za-z0-9_.-]*)$/);
        if (!match) return null;
        return {
            query: match[2],
            start: pos - match[2].length - 1,
            end: pos
        };
    }

    // team_story_state.js: merge an arriving/edited/removed comment into a chronological thread array without
    // duplicates. Returns a new array.
    function merge_comment(thread, comment) {
        if (!comment || !comment.id) return (thread || []).slice();
        var list = (thread || []).slice();
        var found = false;
        for (var i = 0; i < list.length; i++) {
            if (list[i].id === comment.id) {
                list[i] = comment;
                found = true;
                break;
            }
        }
        if (!found) {
            list.push(comment);
            list.sort(function (a, b) {
                var diff = (a.created_at || 0) - (b.created_at || 0);
                if (diff !== 0) return diff;
                return String(a.id) < String(b.id) ? -1 : (String(a.id) > String(b.id) ? 1 : 0);
            });
        }
        return list;
    }

    // team_story_state.js: live presence for a team folder (never personal, never the viewer, fades after 300s).
    // team_presence is { "<user_id>": { place: "folder:<id>"|"feed:<id>", since: <unix> } }.
    function presence_for_folder(folder_id, team_presence, viewer_id, now_seconds, read_mode) {
        if (!folder_id || !team_presence || read_mode === 'personal') return [];
        var target = 'folder:' + folder_id;
        var now = typeof now_seconds === 'number' ? now_seconds : Math.floor(Date.now() / 1000);
        var cutoff = now - PRESENCE_FADE_SECONDS;
        var active = [];
        var keys = Object.keys(team_presence);
        for (var i = 0; i < keys.length; i++) {
            var uid = parseInt(keys[i], 10);
            if (isNaN(uid) || uid == viewer_id) continue;
            var entry = team_presence[keys[i]];
            if (!entry || entry.place !== target) continue;
            if (typeof entry.since === 'number' && entry.since < cutoff) continue;
            active.push({ user_id: uid, since: entry.since || 0 });
        }
        active.sort(function (a, b) { return (a.since - b.since) || (a.user_id - b.user_id); });
        return active.map(function (item) { return item.user_id; });
    }

    function presence_line_text(user_ids, members, language, folder_name) {
        if (!user_ids || !user_ids.length) return '';
        var names = user_ids.map(function (uid) {
            var m = member_of(members, uid);
            return m ? m.username : gettext('Someone');
        });
        var joined = list_names(names, language);
        if (folder_name) {
            return interpolate(ngettext(
                '%(names)s is reading %(folder)s now',
                '%(names)s are reading %(folder)s now',
                names.length
            ), { names: joined, folder: folder_name }, true);
        }
        return interpolate(ngettext(
            '%(names)s is reading this folder now.',
            '%(names)s are reading this folder now.',
            names.length
        ), { names: joined }, true);
    }

    // team_story_state.js: parse realtime pubsub messages published by apps/team/{story_state,story_comments,
    // notices,presence,while_away}.py.
    function parse_story_message(message) {
        if (typeof message !== 'string' || message.indexOf('team:story:') !== 0) return null;
        var rest = message.slice('team:story:'.length);
        var json_start = rest.indexOf(':{');
        if (json_start < 1) return null;
        var story_hash = rest.slice(0, json_start);
        try {
            var payload = JSON.parse(rest.slice(json_start + 1));
            return { story_hash: story_hash, team_story: payload };
        } catch (e) {
            return null;
        }
    }

    function parse_comment_message(message) {
        if (typeof message !== 'string' || message.indexOf('team:comment:') !== 0) return null;
        var rest = message.slice('team:comment:'.length);
        var json_start = rest.indexOf(':{');
        if (json_start < 1) return null;
        var story_hash = rest.slice(0, json_start);
        try {
            var comment = JSON.parse(rest.slice(json_start + 1));
            return { story_hash: story_hash, comment: comment };
        } catch (e) {
            return null;
        }
    }

    function parse_notice_message(message) {
        if (typeof message !== 'string' || message.indexOf('team:notice:') !== 0) return null;
        try {
            return JSON.parse(message.slice('team:notice:'.length));
        } catch (e) {
            return null;
        }
    }

    function parse_presence_message(message) {
        if (typeof message !== 'string' || message.indexOf('team:presence:') !== 0) return null;
        var rest = message.slice('team:presence:'.length);
        var first = rest.indexOf(':');
        var last = rest.lastIndexOf(':');
        if (first < 1 || last <= first) return null;
        var user_id = parseInt(rest.slice(0, first), 10);
        var place = rest.slice(first + 1, last);
        var at = parseInt(rest.slice(last + 1), 10);
        if (isNaN(user_id) || isNaN(at) || !place) return null;
        return { user_id: user_id, place: place, at: at };
    }

    function parse_away_message(message) {
        if (typeof message !== 'string' || message.indexOf('team:away:') !== 0) return null;
        var value = message.slice('team:away:'.length);
        if (value === 'none') return { since: null };
        var since = parseInt(value, 10);
        if (isNaN(since)) return null;
        return { since: since };
    }

    // team_story_state.js: one-line "While you were out" message when nothing was sent, mentioned, or flagged.
    function while_away_empty_text(since_label, total_reads) {
        var reads = total_reads || 0;
        if (reads > 0) {
            return interpolate(ngettext(
                'Nothing was sent to you or flagged for you since %(since)s. The team read %(count)s story meanwhile.',
                'Nothing was sent to you or flagged for you since %(since)s. The team read %(count)s stories meanwhile.',
                reads
            ), { since: since_label, count: reads }, true);
        }
        return interpolate(gettext('Nothing new for you since %(since)s.'), { since: since_label }, true);
    }

    return {
        PRESENCE_FADE_SECONDS: PRESENCE_FADE_SECONDS,
        QUICK_REACTIONS: QUICK_REACTIONS,
        EMOJI_GROUPS: EMOJI_GROUPS,
        STATUS_KEYS: STATUS_KEYS,
        STATUS_ICONS: STATUS_ICONS,
        list_names: list_names,
        member_of: member_of,
        person_info: person_info,
        person_name: person_name,
        local_ymd: local_ymd,
        due_state: due_state,
        format_due: format_due,
        relative_time: relative_time,
        status_label: status_label,
        status_hint: status_hint,
        claim_words: claim_words,
        assignment_words: assignment_words,
        must_read_info: must_read_info,
        reaction_list: reaction_list,
        reaction_tip: reaction_tip,
        thread_mentions_viewer: thread_mentions_viewer,
        row_summary: row_summary,
        site_viewers: site_viewers,
        parse_mentions: parse_mentions,
        extract_mention_ids: extract_mention_ids,
        active_mention_query: active_mention_query,
        merge_comment: merge_comment,
        presence_for_folder: presence_for_folder,
        presence_line_text: presence_line_text,
        parse_story_message: parse_story_message,
        parse_comment_message: parse_comment_message,
        parse_notice_message: parse_notice_message,
        parse_presence_message: parse_presence_message,
        parse_away_message: parse_away_message,
        while_away_empty_text: while_away_empty_text
    };
});
