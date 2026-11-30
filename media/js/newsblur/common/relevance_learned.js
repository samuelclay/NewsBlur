// relevance_learned.js: the rules of "What relevance has learned" (reader/reader_relevance.js), the dialog where a
// person reviews what relevance learns from them: every More and Less press on a profile (GET /relevance/history,
// apps/relevance/feedback.py press_history), and their own contributions to it, the stories they opened and read,
// saved and shared (GET /relevance/contributions, apps/relevance/contributions.py contribution_list), each removable
// (POST /relevance/remove_contribution). A profile is the person's own ("personal") or, for someone on a team, the
// team's ("team"), which ranks the team's folders.
//
// These rules decide which tabs and which profile the dialog opens on, the rows each answer gives, what each row
// says, how a list pages and what a refusal or an expired cursor does to it, what Remove and Undo send, and whether
// a press changed in the dialog shows on the stories loaded in the reader behind it. They are kept free of the DOM so
// node/tests/relevance_learned.test.js can check them. A press is sent and undone with the rules of
// common/relevance_press.js, the same as a press on a story's row.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.relevance_learned = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    var PERSONAL = 'personal';
    var TEAM = 'team';
    var HISTORY = 'history';
    // relevance_learned.js: the person's own presses on the team's profile, for What you taught, asked with mine=1
    // (apps/relevance/views.py feedback_history). A server that doesn't know mine answers everyone's presses, and
    // taught_presses keeps the person's own of those.
    var MINE = 'own_presses';
    var CONTRIBUTIONS = 'contributions';
    // relevance_learned.js: What you taught shows the first few of the person's presses, then links to More and less.
    var TAUGHT_PRESSES_SHOWN = 3;
    var DAY_MS = 24 * 60 * 60 * 1000;
    // relevance_learned.js: presses made in the last week are grouped apart from the earlier ones.
    var RECENT_DAYS = 7;

    // relevance_learned.js: the tabs the dialog draws, in order, each with the list its rows come from. Later parts
    // add theirs here (Interests before More and less; Sites and AI credits after What you taught), each with its own
    // list or none.
    function tabs() {
        return [
            { name: 'votes', title: gettext('More and less'), lists: [HISTORY] },
            { name: 'taught', title: gettext('What you taught'), lists: [HISTORY, CONTRIBUTIONS] }
        ];
    }

    // relevance_learned.js: the lists a tab reads on a profile. What you taught on the team's profile lists the
    // person's own presses from a list of their own (MINE), since the team's newest presses may hold none of theirs;
    // on their own profile every press is theirs, so it shares More and less's list.
    function tab_lists(name, scope) {
        var all = tabs();
        for (var i = 0; i < all.length; i++) {
            if (all[i].name != name) continue;
            var lists = all[i].lists.slice();
            for (var l = 0; l < lists.length; l++) if (lists[l] == HISTORY) lists[l] = press_list(name, scope);
            return lists;
        }
        return [];
    }

    function press_list(tab, scope) {
        return tab == 'taught' && scope == TEAM ? MINE : HISTORY;
    }

    function tab_names() {
        var names = [];
        var all = tabs();
        for (var i = 0; i < all.length; i++) names.push(all[i].name);
        return names;
    }

    // relevance_learned.js: the tab and profile the dialog opens on, from a deep link (/?next=relevance with
    // relevance_tab and relevance_scope, views/feed_list_view.js) or the caller's options. The team's profile only
    // for someone on a team; the choice is never saved.
    function opening(options, on_team) {
        options = options || {};
        var names = tab_names();
        var tab = names.indexOf(options.tab) >= 0 ? options.tab : names[0];
        var scope = options.scope == TEAM && on_team ? TEAM : PERSONAL;
        return { tab: tab, scope: scope };
    }

    // relevance_learned.js: each list is kept apart by what it lists and whose profile, so switching between Yours
    // and the team never mixes their rows, and an answer for one can only ever land in its own list.
    function list_key(kind, scope) {
        return kind + ':' + scope;
    }

    function new_list() {
        return {
            rows: [],
            feeds: {},
            cursor: null,
            has_more: false,
            loaded: false,
            loading: false,
            error: null,
            retry: false,
            restarted: false,
            team_total: null,
            // relevance_learned.js: the counts a first page may carry (own_press_count on a press list, team_totals
            // on the team's contributions), each with the change the dialog's own saved presses made since.
            own_press_count: null,
            own_delta: 0,
            team_totals: null,
            press_delta: 0,
            sequence: 0
        };
    }

    function copy(object, changes) {
        var result = {};
        var key;
        for (key in object) if (Object.prototype.hasOwnProperty.call(object, key)) result[key] = object[key];
        for (key in changes) if (Object.prototype.hasOwnProperty.call(changes, key)) result[key] = changes[key];
        return result;
    }

    // relevance_learned.js: what a page of a list asks the server: the profile, for the person's own presses mine=1,
    // and for the next page the cursor the last page ended at.
    function page_params(list, scope, more, kind) {
        var params = { scope: scope };
        if (kind == MINE) params.mine = '1';
        if (more && list.cursor) params.cursor = list.cursor;
        return params;
    }

    function page_started(list, more) {
        return copy(list, { loading: true, error: null, retry: false, reload: false, more: !!more, sequence: list.sequence + 1 });
    }

    // relevance_learned.js: a row of the More and less tab from one press in the answer. value is what the dialog
    // shows now, which a press made in the dialog changes, and last_value the last More or Less, which Undo of a
    // removal sends back. date is when the press was last made, and listed_date when it was as listed, which keeps
    // the row in its group while the dialog is open. story_gone is the server's word that the story is no longer
    // stored, when it gives one.
    function press_row(press) {
        return {
            key: press.story_hash,
            story_hash: press.story_hash,
            feed_id: press.story_feed_id,
            title: press.story_title || '',
            permalink: press.story_permalink || '',
            date: press.date,
            listed_date: press.date,
            value: press.value,
            last_value: press.value,
            user_id: press.user_id,
            username: press.username,
            story_gone: press.story_gone
        };
    }

    // relevance_learned.js: a row of What you taught from one contribution. An open and a read of one story are one
    // contribution (apps/relevance/contributions.py set_contribution_excluded), so the story's hash names it with
    // its kind.
    function contribution_row(contribution) {
        return {
            key: contribution.story_hash + ':' + contribution.kind,
            story_hash: contribution.story_hash,
            feed_id: contribution.story_feed_id,
            title: contribution.story_title || '',
            permalink: contribution.story_permalink || '',
            date: contribution.date,
            kind: contribution.kind,
            seconds: contribution.seconds,
            excluded: !!contribution.excluded
        };
    }

    function rows_of(kind, answer) {
        var presses = kind != CONTRIBUTIONS;
        var items = (presses ? answer.presses : answer.contributions) || [];
        var rows = [];
        for (var i = 0; i < items.length; i++) rows.push(presses ? press_row(items[i]) : contribution_row(items[i]));
        return rows;
    }

    function has(answer, key) {
        return !!answer && Object.prototype.hasOwnProperty.call(answer, key);
    }

    // relevance_learned.js: a page arrived. The first page replaces the list, a later one goes after it, leaving out
    // any row already listed. A list ends when the server gives no next cursor. The team's total and totals come
    // with the first page only (apps/relevance/views.py contributions), as does how many of the presses are the
    // person's own (feedback_history), and the list keeps them for every page after. Each count a page brings
    // starts its change from the dialog's saved presses again at nothing.
    function page_loaded(list, kind, answer) {
        var rows = rows_of(kind, answer);
        var merged = rows;
        var feeds = copy(list.more ? list.feeds : {}, answer.feeds || {});
        if (list.more) {
            var listed = {};
            var i;
            for (i = 0; i < list.rows.length; i++) listed[list.rows[i].key] = true;
            merged = list.rows.slice();
            for (i = 0; i < rows.length; i++) if (!listed[rows[i].key]) merged.push(rows[i]);
        }
        var has_own_count = has(answer, 'own_press_count') && typeof answer.own_press_count == 'number';
        return totals_answered(copy(list, {
            rows: merged,
            feeds: feeds,
            cursor: answer.next_cursor || null,
            has_more: !!answer.next_cursor,
            loaded: true,
            loading: false,
            error: null,
            retry: false,
            restarted: list.more ? false : list.restarted,
            own_press_count: has_own_count ? answer.own_press_count : list.own_press_count,
            own_delta: has_own_count ? 0 : list.own_delta
        }), answer);
    }

    // relevance_learned.js: the team's total and totals as an answer gives them, from a first page of the team's
    // contributions or from Remove and Undo on the team's profile (apps/relevance/views.py remove_contribution),
    // which count the change. Kept as they were when the answer has none.
    function totals_answered(list, answer) {
        var changes = {};
        if (has(answer, 'team_total')) changes.team_total = answer.team_total;
        if (has(answer, 'team_totals') && answer.team_totals) {
            changes.team_totals = answer.team_totals;
            changes.press_delta = 0;
        }
        return copy(list, changes);
    }

    // relevance_learned.js: a page that didn't come. A cursor the server no longer takes (an hour old, or the list
    // changed) starts the list again from the newest, saying so (reload tells the dialog to ask for the first page).
    // A refusal says the server's own message for its reason and isn't offered again, since it would be refused
    // again; no answer at all offers Try again.
    function page_failed(list, answer) {
        if (answer && answer.reason == 'cursor_expired') {
            return copy(new_list(), { restarted: true, reload: true, sequence: list.sequence + 1 });
        }
        var refused = answer && answer.code < 0 && answer.message;
        return copy(list, {
            loading: false,
            error: refused ? answer.message : gettext("This list didn't load. Check your connection and try again."),
            retry: !refused
        });
    }

    function restarted_notice() {
        return gettext('The list changed while it was open, so it starts again from the newest.');
    }

    // relevance_learned.js: who made a press on the team's profile, which anyone on the team can see and change
    // (the owner's decision). The viewer is "you"; a teammate whose account is gone has no username.
    function who_pressed(row, viewer_id) {
        if (row.user_id == viewer_id) return gettext('Pressed by you');
        if (!row.username) return gettext('Pressed by a former teammate');
        return interpolate(gettext('Pressed by %(username)s'), { username: row.username }, true);
    }

    // relevance_learned.js: what a contribution taught, as its tag in What you taught. A story opened for 3 seconds
    // or more is an open, one read for 30 or more a read (apps/relevance/signals.py), each with how long.
    function contribution_label(row) {
        if (row.kind == 'save') return gettext('Saved');
        if (row.kind == 'share') return gettext('Shared');
        var read = row.kind == 'read';
        var seconds = row.seconds;
        if (seconds === null || seconds === undefined) return read ? gettext('Read') : gettext('Opened');
        if (seconds < 60) {
            return interpolate(read ?
                ngettext('Read for %(count)s second', 'Read for %(count)s seconds', seconds) :
                ngettext('Opened for %(count)s second', 'Opened for %(count)s seconds', seconds), { count: seconds }, true);
        }
        var minutes = Math.round(seconds / 60);
        return interpolate(read ?
            ngettext('Read for %(count)s minute', 'Read for %(count)s minutes', minutes) :
            ngettext('Opened for %(count)s minute', 'Opened for %(count)s minutes', minutes), { count: minutes }, true);
    }

    // relevance_learned.js: What you taught lists saves and shares apart from the stories opened, each newest first
    // as the server listed them.
    function taught_groups(rows) {
        var groups = { saves: [], opened: [] };
        for (var i = 0; i < rows.length; i++) {
            if (rows[i].kind == 'save' || rows[i].kind == 'share') groups.saves.push(rows[i]);
            else groups.opened.push(rows[i]);
        }
        return groups;
    }

    // relevance_learned.js: the person's own presses for What you taught, from the press list of the same profile:
    // every press on their own profile, and on the team's only the ones they made. A teammate's press the person
    // switched in the dialog is theirs from then on (apps/relevance/feedback.py record_press keeps who pressed last),
    // and as their newest it comes first, the latest taken first. The first few are shown, a press removed in the
    // dialog keeping its place. count is how many still stand: the server's own_press_count with the dialog's saved
    // presses since, when the list's first page gave one, or else counted from the rows once the whole list is
    // loaded (complete).
    function taught_presses(list, viewer_id, scope) {
        var taken = [];
        var own = [];
        var count = 0;
        for (var i = 0; i < list.rows.length; i++) {
            var row = list.rows[i];
            if (scope == TEAM && row.user_id != viewer_id) continue;
            (row.taken ? taken : own).push(row);
            if (row.value) count += 1;
        }
        taken.sort(function (a, b) { return b.taken - a.taken; });
        var rows = taken.concat(own).slice(0, TAUGHT_PRESSES_SHOWN);
        if (typeof list.own_press_count == 'number') {
            return { rows: rows, count: Math.max(0, list.own_press_count + list.own_delta), complete: true };
        }
        return { rows: rows, count: count, complete: list.loaded && !list.has_more };
    }

    // relevance_learned.js: what the server holds of a press, as the dialog last heard it: its value (0 once
    // cleared), who made it and when.
    function confirmed_press(row) {
        return { value: row.value || 0, user_id: row.user_id, username: row.username, date: row.date };
    }

    // relevance_learned.js: what the server holds once a press is saved (apps/relevance/feedback.py record_press): a
    // More or Less is the presser's, made now, whoever made the press before; a clear leaves nothing, so who and when
    // stay as they were to say what was cleared.
    function press_saved(confirmed, press, answer, viewer, now) {
        var value = answer && typeof answer.value == 'number' ? answer.value : press.after;
        if (!value) return copy(confirmed, { value: 0 });
        return { value: value, user_id: viewer.user_id, username: viewer.username, date: now.toISOString() };
    }

    // relevance_learned.js: how a saved press changed the counts: whether a press now stands on the profile where
    // none did (1), or the other way (-1), and the same for one of the person's own.
    function press_changes(before, after, viewer_id) {
        var stands = function (press) { return press.value ? 1 : 0; };
        var own = function (press) { return press.value && press.user_id == viewer_id ? 1 : 0; };
        return { standing: stands(after) - stands(before), own: own(after) - own(before) };
    }

    // relevance_learned.js: the link from What you taught to every press in More and less, with how many when the
    // whole list is loaded, and none when there are none.
    function all_presses_link(presses) {
        if (presses.complete) {
            if (presses.count <= TAUGHT_PRESSES_SHOWN) return null;
            return interpolate(ngettext('All %(count)s in More and less', 'All %(count)s in More and less', presses.count),
                { count: presses.count }, true);
        }
        return gettext('See them all in More and less');
    }

    // relevance_learned.js: the team's total (apps/relevance/contributions.py team_story_count): how many stories
    // anyone on the team taught the team's relevance by reading, saving or sharing on team folders, a number only.
    function team_total_sentence(total, language) {
        if (total === null || total === undefined) return null;
        if (!total) return gettext('Nobody on the team has taught it from reading, saving or sharing yet.');
        var formatted = Number(total).toLocaleString((language || 'en') + '-u-nu-latn');
        return interpolate(ngettext('Learned from %(count)s story the team read, saved or shared.',
            'Learned from %(count)s stories the team read, saved or shared.', total), { count: formatted }, true);
    }

    // relevance_learned.js: the team's three counts (apps/relevance/views.py team_totals: stories read or opened,
    // saves and shares, presses), each in its own native plural, when the server gives them. The presses follow the
    // dialog's own saved presses on the team's profile since the counts came (press_delta): a press is one per story
    // on a profile, so each press made or cleared moves the count by exactly one.
    function shown_team_totals(list) {
        var totals = list.team_totals;
        if (!totals) return null;
        return {
            read: totals.read || 0,
            saves_and_shares: totals.saves_and_shares || 0,
            presses: Math.max(0, (totals.presses || 0) + (list.press_delta || 0))
        };
    }

    function team_totals_sentence(totals, language) {
        if (!totals) return null;
        if (!totals.read && !totals.saves_and_shares && !totals.presses) return gettext('Nobody on the team has taught it yet.');
        var format = function (count) { return Number(count).toLocaleString((language || 'en') + '-u-nu-latn'); };
        var read = interpolate(ngettext('%(count)s story the team read', '%(count)s stories the team read', totals.read),
            { count: format(totals.read) }, true);
        var saves = interpolate(ngettext('%(count)s save or share', '%(count)s saves and shares', totals.saves_and_shares),
            { count: format(totals.saves_and_shares) }, true);
        var presses = interpolate(ngettext('%(count)s press', '%(count)s presses', totals.presses),
            { count: format(totals.presses) }, true);
        return interpolate(gettext('Learned from %(read)s, %(saves)s, and %(presses)s.'),
            { read: read, saves: saves, presses: presses }, true);
    }

    // relevance_learned.js: the sentence What you taught says for the team: the three counts when the server gives
    // them, or the one number.
    function team_sentence(list, language) {
        var totals = shown_team_totals(list);
        return totals ? team_totals_sentence(totals, language) : team_total_sentence(list.team_total, language);
    }

    // relevance_learned.js: a row says its story is no longer in the person's feeds when its site isn't one they
    // follow, or when the server says the story itself is no longer stored (story_gone on a press).
    function no_longer_in_feeds(row, site_followed) {
        return row.story_gone === true || !site_followed;
    }

    // relevance_learned.js: what Remove and Undo send for a contribution (apps/relevance/views.py
    // remove_contribution): the story, its kind and the profile, with restore=1 to put it back.
    function remove_request(row, scope, restore) {
        var request = { story_hash: row.story_hash, kind: row.kind, scope: scope };
        if (restore) request.restore = '1';
        return request;
    }

    // relevance_learned.js: a press changed in the dialog shows on the copies of its story loaded in the reader when
    // the profile it changed is the one that ranks the story's site there: the team's for a team site, the person's
    // own for one of theirs. A press kept in the person's own history for a site that has since joined a team
    // folder changes that history only (apps/relevance/feedback.py record_press).
    function shows_on_loaded_story(scope, is_team_site) {
        return scope == TEAM ? !!is_team_site : !is_team_site;
    }

    // relevance_learned.js: the server's dates are UTC with a trailing Z.
    function parse_date(value) {
        if (!value) return null;
        var date = new Date(value);
        return isNaN(date.getTime()) ? null : date;
    }

    function same_day(a, b) {
        return a.getFullYear() == b.getFullYear() && a.getMonth() == b.getMonth() && a.getDate() == b.getDate();
    }

    // relevance_learned.js: when a press or contribution was made, in the reader's own time and language: today and
    // yesterday with the time, then the date.
    function when_label(value, now, language) {
        var date = parse_date(value);
        if (!date) return '';
        var locale = (language || 'en') + '-u-nu-latn';
        var time = date.toLocaleTimeString(locale, { hour: 'numeric', minute: '2-digit' });
        if (same_day(date, now)) return interpolate(gettext('Today at %(time)s'), { time: time }, true);
        var yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
        if (same_day(date, yesterday)) return interpolate(gettext('Yesterday at %(time)s'), { time: time }, true);
        var options = { month: 'long', day: 'numeric' };
        if (date.getFullYear() != now.getFullYear()) options.year = 'numeric';
        return date.toLocaleDateString(locale, options);
    }

    // relevance_learned.js: the More and less tab groups presses of the last week apart from earlier ones, keeping
    // the server's order. Empty groups are left out. A row is grouped by when its press was as listed, so a press
    // made again in the dialog keeps its place until the dialog is opened again.
    function press_groups(rows, now) {
        var recent = [];
        var earlier = [];
        for (var i = 0; i < rows.length; i++) {
            var date = parse_date(rows[i].listed_date || rows[i].date);
            if (date && now.getTime() - date.getTime() < RECENT_DAYS * DAY_MS) recent.push(rows[i]);
            else earlier.push(rows[i]);
        }
        var groups = [];
        if (recent.length) groups.push({ name: 'recent', title: gettext('This week'), rows: recent });
        if (earlier.length) groups.push({ name: 'earlier', title: gettext('Earlier'), rows: earlier });
        return groups;
    }

    // relevance_learned.js: one calm sentence for a tab with nothing in it, saying how to start.
    function empty_text(tab, scope) {
        if (tab == 'votes') {
            return scope == TEAM ?
                gettext('Nobody has pressed More like this or Less like this on a team story yet. Press either on a story in a team folder and it shows here, with who pressed it.') :
                gettext('Press More like this or Less like this on any story in your own folders, from its row, its menu or the open story, and it shows here.');
        }
        return scope == TEAM ?
            gettext('You haven\'t taught the team\'s relevance anything yet. Open, save or share stories in team folders, or press More like this or Less like this on them, and it shows here.') :
            gettext('Nothing yet. Open, save or share stories in your own folders, or press More like this or Less like this, and it shows here.');
    }

    return {
        PERSONAL: PERSONAL,
        TEAM: TEAM,
        HISTORY: HISTORY,
        MINE: MINE,
        CONTRIBUTIONS: CONTRIBUTIONS,
        tabs: tabs,
        tab_lists: tab_lists,
        press_list: press_list,
        opening: opening,
        list_key: list_key,
        new_list: new_list,
        page_params: page_params,
        page_started: page_started,
        page_loaded: page_loaded,
        totals_answered: totals_answered,
        page_failed: page_failed,
        restarted_notice: restarted_notice,
        who_pressed: who_pressed,
        contribution_label: contribution_label,
        taught_groups: taught_groups,
        taught_presses: taught_presses,
        confirmed_press: confirmed_press,
        press_saved: press_saved,
        press_changes: press_changes,
        all_presses_link: all_presses_link,
        team_total_sentence: team_total_sentence,
        shown_team_totals: shown_team_totals,
        team_totals_sentence: team_totals_sentence,
        team_sentence: team_sentence,
        no_longer_in_feeds: no_longer_in_feeds,
        remove_request: remove_request,
        shows_on_loaded_story: shows_on_loaded_story,
        parse_date: parse_date,
        when_label: when_label,
        press_groups: press_groups,
        empty_text: empty_text
    };
});
