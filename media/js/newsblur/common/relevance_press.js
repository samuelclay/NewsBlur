// relevance_press.js: More like this and Less like this, the presses that teach relevance which stories a person
// wants more or less of (apps/relevance/feedback.py, POST /relevance/feedback). These rules decide who and which lists
// get the arrows, what a press sends, what each button and menu item says, what the toast after a press says, what
// Undo sends and what a failure puts back. They are kept free of the DOM so node/tests/relevance_press.test.js can
// check them. reader.js sends the presses, places the stories a press moved (common/relevance_order.js move_places)
// and draws the toast, views/story_title_view.js draws the arrows on a row and views/story_detail_view.js the two
// sideoptions.
//
// A press is the account's own on a site of its own, and the team's on a team site, where any teammate's press
// teaches the team (apps/relevance/access.py relevance_profile_for). An account without the plan (free and Premium)
// gets none of it: every rule here says no, and nothing is drawn or sent.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.relevance_press = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    var MORE = 1;
    var LESS = -1;
    var NONE = 0;
    // relevance_press.js: how long the toast after a press offers Undo, and how long "Undone." stays.
    var UNDO_SECONDS = 8;
    var UNDONE_SECONDS = 3;
    // relevance_press.js: } and { press More like this and Less like this (common/keyboard_shortcuts.js), since ]
    // and [ move between folders.
    var KEYS = { '1': '}', '-1': '{' };
    // relevance_press.js: the reader's flags (reader.js) for lists that are not its own lists of a person's sites,
    // whose stories carry no relevance_vote: Saved stories, blurblogs and the global shared stories (river:blurblogs,
    // river:global), trending, the Daily Briefing, the archive, a site tried before following it, and search results.
    var OTHER_LIST_FLAGS = ['starred_view', 'social_view', 'trending_view', 'briefing_view', 'briefing_admin_view',
        'archive_view', 'add_site_view', 'showing_feed_in_tryfeed_view', 'showing_social_feed_in_tryfeed_view',
        'search', 'searching'];
    // relevance_press.js: rows drawn outside the open list, each told apart by an option of
    // views/story_title_view.js: the dashboard's rivers, the stories of a cluster inside the open story, the add site
    // and discover popovers, and trending and popular sites.
    var OTHER_ROW_OPTIONS = ['override_layout', 'on_dashboard', 'is_cluster_detail', 'in_add_site_view',
        'on_discover_feed', 'on_discover_story', 'on_trending_feed', 'on_popular_feed'];

    // relevance_press.js: relevance comes with Premium Archive and up, Premium Pro and every team seat included
    // (apps/relevance/access.py has_relevance reads the same flag), which the page has as NEWSBLUR.Globals.is_archive.
    function has_plan(globals) {
        return !!(globals && globals.is_archive);
    }

    // relevance_press.js: whether the list the reader has open gets the arrows: a site, a folder, All Site Stories
    // or Infrequent Site Stories, the lists whose stories carry relevance_vote (apps/reader/views.py load_single_feed
    // and load_river_stories__redis). reader is NEWSBLUR.reader: its active_feed names the list and its flags say
    // what kind of list it is.
    function list_gets_arrows(globals, reader) {
        if (!has_plan(globals) || !reader || reader.active_feed === null || reader.active_feed === undefined) return false;
        var flags = reader.flags || {};
        for (var i = 0; i < OTHER_LIST_FLAGS.length; i++) {
            if (flags[OTHER_LIST_FLAGS[i]]) return false;
        }
        var list = String(reader.active_feed);
        return /^\d+$/.test(list) || list.indexOf('river:') === 0;
    }

    // relevance_press.js: whether a story row gets the arrows: a row of the open list (a row drawn with any of
    // OTHER_ROW_OPTIONS is not), in a list that gets them, for a story the server keeps (a story without a hash, such
    // as one being added, has nothing to press).
    function row_gets_arrows(globals, reader, row_options, story_hash) {
        if (!has_plan(globals)) return false;
        row_options = row_options || {};
        for (var i = 0; i < OTHER_ROW_OPTIONS.length; i++) {
            if (row_options[OTHER_ROW_OPTIONS[i]]) return false;
        }
        return !!story_hash && list_gets_arrows(globals, reader);
    }

    // relevance_press.js: the value a press sends: pressing the other choice switches to it in one request, and
    // pressing the current choice clears it.
    function next_value(current, pressed) {
        return current == pressed ? NONE : pressed;
    }

    // relevance_press.js: what one of the two says, on a row, in the open story and in the row menu. label says what
    // pressing it does now: the name of its choice, or for the current choice that pressing clears it. On a team site
    // the press is the team's, said the way the team's other controls say it, and the chosen one says who made it
    // (voted_by, the story's relevance_voted_by): a teammate by username, the viewer (viewer_username) as "you". tip
    // is what its tip and its name for a screen reader say, subtitle what the row menu says under it. A person's own
    // site names no one.
    function button(value, current, on_team, voted_by, viewer_username) {
        var pressed = current == value;
        var more = value > 0;
        var title;
        var label;
        if (on_team) {
            title = more ? gettext('More like this for the team') : gettext('Less like this for the team');
            if (pressed) {
                label = more ? gettext('Clear More like this for the team') : gettext('Clear Less like this for the team');
            }
        } else {
            title = more ? gettext('More like this') : gettext('Less like this');
            if (pressed) label = more ? gettext('Clear More like this') : gettext('Clear Less like this');
        }
        var said = pressed && on_team && voted_by ? said_by(more, voted_by == viewer_username ? null : voted_by) : null;
        return {
            value: value,
            pressed: pressed,
            kind: more ? 'more' : 'less',
            key: KEYS[String(value)],
            short_title: more ? gettext('More') : gettext('Less'),
            title: title,
            label: label || title,
            tip: said ? said.tip : label || title,
            subtitle: pressed ? (said ? said.subtitle : gettext('Chosen. Choose it again to clear')) : null
        };
    }

    // relevance_press.js: who chose a team story's More or Less: a teammate by username, or with none the viewer.
    function said_by(more, username) {
        if (!username) {
            return {
                tip: more ? gettext('You said More like this for the team. Choose it again to clear.') :
                    gettext('You said Less like this for the team. Choose it again to clear.'),
                subtitle: gettext('You chose it for the team. Choose it again to clear')
            };
        }
        return {
            tip: interpolate(more ? gettext('%(username)s said More like this for the team. Choose it again to clear.') :
                gettext('%(username)s said Less like this for the team. Choose it again to clear.'), { username: username }, true),
            subtitle: interpolate(gettext('%(username)s chose it for the team. Choose it again to clear'), { username: username }, true)
        };
    }

    function buttons(current, on_team, voted_by, viewer_username) {
        return [button(MORE, current, on_team, voted_by, viewer_username), button(LESS, current, on_team, voted_by, viewer_username)];
    }

    // relevance_press.js: a press, switch or clear on a team story heard live (apps/relevance/moves.py
    // announce_press, VOTE_MESSAGE): "relevance:vote:<story hash>:<value>:<user id>:<username>". The story hash holds
    // a colon of its own, so it is the first two fields, and the username comes last so nothing in it breaks the
    // reading. Returns {story_hash, value, user_id, username}, or null for any other message.
    function vote_message(message) {
        var prefix = 'relevance:vote:';
        if (typeof message != 'string' || message.indexOf(prefix) !== 0) return null;
        var parts = message.slice(prefix.length).split(':');
        if (parts.length < 5 || !parts[0] || !parts[1]) return null;
        var value = parseInt(parts[2], 10);
        var user_id = parseInt(parts[3], 10);
        if ([MORE, LESS, NONE].indexOf(value) < 0 || !isFinite(user_id)) return null;
        return { story_hash: parts[0] + ':' + parts[1], value: value, user_id: user_id, username: parts.slice(4).join(':') };
    }

    // relevance_press.js: the stories a press, or its Undo, moved in the list it was made in (apps/relevance/moves.py:
    // moved, each {story_hash, tier, rank}), the pressed story never.
    function moved_entries(answer, story_hash) {
        var moved = answer && answer.moved;
        if (!moved || !moved.length) return [];
        var entries = [];
        for (var i = 0; i < moved.length; i++) {
            if (moved[i] && moved[i].story_hash && moved[i].story_hash != story_hash) entries.push(moved[i]);
        }
        return entries;
    }

    // relevance_press.js: what the toast says once the server has a press. press is { story_hash, before, after },
    // answer the server's, whose moved list names the similar unread stories below the reader that a press made in a
    // list in relevance order moved to another group (apps/relevance/moves.py); with none, the plain wording shows. An
    // Undo says it was undone, also when the server had nothing left to move back (undone false), since the earlier
    // press is back either way. hidden_by_training is whether the reader's training hides the story, where More adds a
    // way to change that training.
    function saved_toast(press, answer, hidden_by_training) {
        var count = moved_entries(answer, press.story_hash).length;
        var text;
        if (press.undo) {
            text = gettext('Undone.');
        } else if (press.after == NONE) {
            if (count) {
                text = interpolate(ngettext('Cleared. %(count)s story went back to its group.',
                    'Cleared. %(count)s stories went back to their groups.', count), { count: count }, true);
            } else {
                text = press.before > 0 ? gettext('Cleared More like this.') : gettext('Cleared Less like this.');
            }
        } else if (press.after > 0) {
            text = count ? interpolate(ngettext('Got it. %(count)s similar story moved up.',
                'Got it. %(count)s similar stories moved up.', count), { count: count }, true) :
                gettext("Got it. We'll show more like this.");
        } else {
            text = count ? interpolate(ngettext('Got it. %(count)s similar story moved down.',
                'Got it. %(count)s similar stories moved down.', count), { count: count }, true) :
                gettext("Got it. We'll show less like this.");
        }
        var training = !press.undo && press.after > 0 && hidden_by_training ? {
            text: gettext('Your training hides stories like this.'),
            link: gettext('Edit training')
        } : null;
        return {
            kind: press.undo ? 'undone' : 'saved',
            text: text,
            training: training,
            action: press.undo ? null : 'undo',
            action_title: press.undo ? null : gettext('Undo'),
            seconds: press.undo ? UNDONE_SECONDS : UNDO_SECONDS
        };
    }

    // relevance_press.js: what the toast says when a press was not saved. A refusal says the server's own message
    // for its reason (apps/relevance/views.py FAILURE_MESSAGES), and trying it again would be refused again. A
    // failure with no message, a timeout or the server down, offers Retry.
    function failed_toast(response) {
        if (response && response.code < 0 && response.message) {
            return { kind: 'failed', text: response.message, reason: response.reason || null, action: null,
                action_title: null, seconds: UNDO_SECONDS };
        }
        return { kind: 'failed', text: gettext("Couldn't save. Try again."), reason: null, action: 'retry',
            action_title: gettext('Retry'), seconds: UNDO_SECONDS };
    }

    // relevance_press.js: what a press sends (apps/relevance/views.py save_feedback): the story and the value it
    // leaves the story with, and for an Undo the stories the press it undoes moved. A press made on a list open in
    // relevance order (reader.js press_relevance) names the list's snapshot and the story the reader is on, so the
    // server moves similar stories below the reader in that list (apps/relevance/moves.py). A press made from a list
    // of presses (reader/reader_relevance.js) names that list's profile, personal or team, so it changes the press
    // listed there.
    function press_request(press) {
        var request = { story_hash: press.story_hash, value: press.after };
        if (press.snapshot) {
            request.snapshot = press.snapshot;
            if (press.after_story_hash) request.after_story_hash = press.after_story_hash;
        }
        if (press.undo_moved) request.undo_moved = press.undo_moved;
        if (press.scope) request.scope = press.scope;
        return request;
    }

    // relevance_press.js: Undo is a press of the value the story had before, which puts the server's press back as it
    // was. With a moved list it also sends that list back (JSON, as undo_moved), so the server can put those stories'
    // scores back as they were. One made in a list in relevance order says it is an Undo whatever moved, an empty
    // list included, and names the list's snapshot, so the server puts back what it moved in that list and nowhere
    // else (apps/relevance/moves.py, within a minute of the press).
    function undo_press(press, answer) {
        var undo = { story_hash: press.story_hash, before: press.after, after: press.before, undo: true };
        if (press.scope) undo.scope = press.scope;
        var moved = moved_entries(answer, press.story_hash);
        if (press.snapshot) {
            undo.snapshot = press.snapshot;
            undo.list_state = press.list_state;
            undo.undo_moved = JSON.stringify(moved);
        } else if (moved.length) {
            undo.undo_moved = JSON.stringify(moved);
        }
        return undo;
    }

    // relevance_press.js: what the server holds once a press is saved (apps/relevance/feedback.py record_press): a More
    // or Less is the presser's, made now, whoever made the press before; a clear leaves nothing, so who and when stay
    // as they were, to say what was cleared. confirmed is what it held before: { value, user_id, username, date }.
    function held_after_saved(confirmed, press, answer, viewer, now) {
        var value = answer && typeof answer.value == 'number' ? answer.value : press.after;
        if (!value) {
            return { value: NONE, user_id: confirmed.user_id, username: confirmed.username, date: confirmed.date };
        }
        return { value: value, user_id: viewer.user_id, username: viewer.username, date: now.toISOString() };
    }

    // relevance_press.js: one place for each press still being made: what the server last confirmed it holds, and the
    // latest press still waiting for its answer, which is what every copy of the story shows meanwhile. The story
    // rows, the open story and the row menu (reader.js send_relevance_press) and "What relevance has learned"
    // (reader/reader_relevance.js) share one store, the reader's, so whichever press was made last decides for all
    // of them. An entry is keyed by the profile and the story (scope:story_hash) and lives while one of its presses
    // waits: once every one is answered, each copy shows what the server holds, and the next press starts from that.
    function PressStore() {
        this.entries = {};
        this.sequence = 0;
    }

    PressStore.prototype = {
        // relevance_press.js: a press goes out. held tells what the server holds now, read only when no other press
        // of the story waits.
        send: function (key, press, held) {
            var entry = this.entries[key];
            if (!entry) {
                entry = this.entries[key] = { key: key, confirmed: held(), confirmed_sequence: 0, pending: null, waiting: 0 };
            }
            this.sequence += 1;
            press.sequence = this.sequence;
            entry.pending = press;
            entry.waiting += 1;
            return entry;
        },

        // relevance_press.js: the server saved a press, and now holds held. An answer to a press made before the one
        // last confirmed changes nothing. Returns whether the press is still the story's latest, whose answer says
        // what happened.
        saved: function (entry, press, held) {
            if (press.sequence > entry.confirmed_sequence) {
                entry.confirmed = held;
                entry.confirmed_sequence = press.sequence;
            }
            return this.answered(entry, press);
        },

        // relevance_press.js: a teammate's press heard live while a press made here waits (reader.js
        // heard_relevance_vote): the server holds the teammate's press now, so a press here that fails puts every copy
        // back to it. The press waiting here is still what every copy shows, and its answer what the server holds.
        heard: function (entry, held) {
            entry.confirmed = held;
        },

        // relevance_press.js: a press was refused or got no answer. When it was the story's latest, every copy goes
        // back to what the server last confirmed, however many presses were made since: returns that value. Otherwise
        // a later press decides, and it returns null.
        failed: function (entry, press) {
            return this.answered(entry, press) ? entry.confirmed.value : null;
        },

        answered: function (entry, press) {
            var latest = entry.pending === press;
            if (latest) entry.pending = null;
            entry.waiting -= 1;
            if (entry.waiting <= 0 && this.entries[entry.key] === entry) delete this.entries[entry.key];
            return latest;
        },

        // relevance_press.js: the value every copy of the story shows: the latest press while it waits, or what the
        // server confirmed.
        shown: function (entry) {
            return entry.pending ? entry.pending.after : entry.confirmed.value;
        }
    };

    return {
        MORE: MORE,
        LESS: LESS,
        NONE: NONE,
        OTHER_LIST_FLAGS: OTHER_LIST_FLAGS,
        has_plan: has_plan,
        list_gets_arrows: list_gets_arrows,
        row_gets_arrows: row_gets_arrows,
        next_value: next_value,
        button: button,
        buttons: buttons,
        saved_toast: saved_toast,
        failed_toast: failed_toast,
        press_request: press_request,
        undo_press: undo_press,
        held_after_saved: held_after_saved,
        PressStore: PressStore,
        moved_entries: moved_entries,
        vote_message: vote_message
    };
});
