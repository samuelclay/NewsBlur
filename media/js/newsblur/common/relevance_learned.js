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
// common/relevance_press.js, the same as a press on a story's row. The Interests tab's rules (GET
// /relevance/interests and POST /relevance/interest, apps/relevance/interests.py) are here too: what each interest
// says and offers, what each edit sends, what a refusal does to the list, and when AI matching rests.
(function (root, factory) {
    var api = factory(root);

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.relevance_learned = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (root) {
    var PERSONAL = 'personal';
    var TEAM = 'team';
    var HISTORY = 'history';
    // relevance_learned.js: the person's own presses on the team's profile, for What you taught, asked with mine=1
    // (apps/relevance/views.py feedback_history). A server that doesn't know mine answers everyone's presses, and
    // taught_presses keeps the person's own of those.
    var MINE = 'own_presses';
    var CONTRIBUTIONS = 'contributions';
    // relevance_learned.js: what a profile learned about its sites from its people's habits there (GET
    // /relevance/sites, apps/relevance/habits.py sites_page), read only, strongest first.
    var SITES = 'sites';
    // relevance_learned.js: the profile's interests, read in one answer with the revision an edit names (GET
    // /relevance/interests, apps/relevance/interests.py interests_answer).
    var INTERESTS = 'interests';
    // relevance_learned.js: the longest label and description the server keeps (apps/relevance/interests.py
    // LABEL_CHARS and DESCRIPTION_CHARS), as the fields' own limits; the server checks them again.
    var LABEL_CHARS = 60;
    var DESCRIPTION_CHARS = 200;
    // relevance_learned.js: an interest's strength, 1 to 3, and the one a new interest starts with.
    var STRENGTHS = [1, 2, 3];
    var DEFAULT_STRENGTH = 2;
    // relevance_learned.js: a site's affinity runs from -0.5 to 0.5 (apps/relevance/builder.py _affinity); its bar is
    // full at either end, and never so thin it can't be seen.
    var AFFINITY_RANGE = 0.5;
    var MIN_BAR = 2;
    // relevance_learned.js: the word a reset is confirmed with (apps/relevance/reset.py confirmed), kept as it is in
    // every language, as the account deletion form keeps "delete".
    var RESET_WORD = 'reset';
    // relevance_learned.js: What you taught shows the first few of the person's presses, then links to More and less.
    var TAUGHT_PRESSES_SHOWN = 3;
    var DAY_MS = 24 * 60 * 60 * 1000;
    // relevance_learned.js: presses made in the last week are grouped apart from the earlier ones.
    var RECENT_DAYS = 7;

    // relevance_learned.js: the tabs the dialog draws, in order, each with the list its rows come from. Interests
    // comes first, so the dialog opens on it, and also says what relevance's AI work used of the month's credits
    // (interests_credits), since that work is matching stories with interests; learning them is free. A later tab adds
    // its own here, with its own list or none.
    function tabs() {
        return [
            { name: 'interests', title: gettext('Interests'), lists: [INTERESTS] },
            { name: 'votes', title: gettext('More and less'), lists: [HISTORY] },
            { name: 'taught', title: gettext('What you taught'), lists: [HISTORY, CONTRIBUTIONS] },
            { name: 'sites', title: gettext('Sites'), lists: [SITES] }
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
            // relevance_learned.js: how many of a press list's presses are the person's own, as its first page may
            // say, with the change the dialog's own saved presses made since, and what that change was when the
            // list's latest page was asked (own_asked).
            own_press_count: null,
            own_delta: 0,
            own_asked: 0,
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
        return copy(list, { loading: true, error: null, retry: false, reload: false, more: !!more, sequence: list.sequence + 1,
            own_asked: list.own_delta || 0 });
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

    // relevance_learned.js: a row of the Sites tab from one site of the answer: its affinity, which way it moves the
    // site's stories, and the habits behind it.
    function site_row(site) {
        return {
            key: String(site.feed_id),
            feed_id: site.feed_id,
            affinity: site.affinity,
            direction: site.direction || (site.affinity > 0 ? 1 : -1),
            stories: site.stories,
            read: site.read,
            measured: site.measured,
            long_reads: site.long_reads,
            saves: site.saves,
            shares: site.shares,
            trained: site.trained
        };
    }

    // relevance_learned.js: a row of the Interests tab from one interest of the answer, in the answer's order: what
    // it is, which way and how strongly it counts, whether it counts now, who added or changed it, and the presses it
    // was learned from, each saying whether it supports the interest or speaks against it.
    function interest_row(interest) {
        var evidence = [];
        var pressed = interest.evidence || [];
        for (var i = 0; i < pressed.length; i++) {
            evidence.push({
                key: pressed[i].story_hash,
                story_hash: pressed[i].story_hash,
                feed_id: pressed[i].story_feed_id,
                title: pressed[i].story_title || '',
                permalink: pressed[i].story_permalink || '',
                value: pressed[i].value,
                supports: pressed[i].supports !== false,
                user_id: pressed[i].user_id,
                username: pressed[i].username
            });
        }
        return {
            key: interest.id,
            id: interest.id,
            label: interest.label || '',
            description: interest.description || '',
            direction: interest.direction < 0 ? -1 : 1,
            strength: STRENGTHS.indexOf(interest.strength) >= 0 ? interest.strength : DEFAULT_STRENGTH,
            source: interest.source,
            set_by_hand: !!interest.set_by_hand,
            paused: !!interest.paused,
            removed: !!interest.removed,
            counts: interest.counts !== false,
            added_by: interest.added_by,
            added_by_username: interest.added_by_username,
            edited_by: interest.edited_by,
            edited_by_username: interest.edited_by_username,
            evidence: evidence
        };
    }

    function rows_of(kind, answer) {
        var make = kind == CONTRIBUTIONS ? contribution_row : kind == SITES ? site_row : kind == INTERESTS ? interest_row : press_row;
        var items = (kind == CONTRIBUTIONS ? answer.contributions : kind == SITES ? answer.sites :
            kind == INTERESTS ? answer.interests : answer.presses) || [];
        var rows = [];
        for (var i = 0; i < items.length; i++) rows.push(make(items[i]));
        return rows;
    }

    function has(answer, key) {
        return !!answer && Object.prototype.hasOwnProperty.call(answer, key);
    }

    // relevance_learned.js: a page arrived. The first page replaces the list, a later one goes after it, leaving out
    // any row already listed. A list ends when the server gives no next cursor. How many of the presses are the
    // person's own comes with the first page only (apps/relevance/views.py feedback_history), and the list keeps it
    // for every page after. A count a page brings holds the presses the dialog saved before the page was asked, so
    // only those it saved while the page was on its way still count on top of it, as the header's do
    // (profile_loaded).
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
        // relevance_learned.js: the interests answer, an edit's answer and an interests_changed refusal alike, also
        // says the revision the next edit names, where learning stands and whether AI matching rests.
        var interests = kind == INTERESTS ? {
            revision: answer.revision || 0,
            learning: answer.learning || null,
            matching: answer.matching || null
        } : {};
        return copy(copy(list, interests), {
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
            own_delta: has_own_count ? (list.own_delta || 0) - (list.own_asked || 0) : list.own_delta,
            own_asked: 0
        });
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
    // cleared), who made it and when. What a saved press leaves it holding is relevance_press.js held_after_saved.
    function confirmed_press(row) {
        return { value: row.value || 0, user_id: row.user_id, username: row.username, date: row.date };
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

    // relevance_learned.js: what the header says a profile learned from (apps/relevance/summary.py totals): "Learned
    // from 412 stories the team read, 38 saves and shares, and 21 presses", or the stories "you read" on the person's
    // own profile, each count in its own native plural.
    function learned_from_sentence(read, saves_and_shares, presses, team, language) {
        var format = function (count) { return Number(count || 0).toLocaleString((language || 'en') + '-u-nu-latn'); };
        var stories = interpolate(team ? ngettext('%(count)s story the team read', '%(count)s stories the team read', read) :
            ngettext('%(count)s story you read', '%(count)s stories you read', read), { count: format(read) }, true);
        var saves = interpolate(ngettext('%(count)s save or share', '%(count)s saves and shares', saves_and_shares),
            { count: format(saves_and_shares) }, true);
        var pressed = interpolate(ngettext('%(count)s press', '%(count)s presses', presses), { count: format(presses) }, true);
        return interpolate(gettext('Learned from %(read)s, %(saves)s, and %(presses)s.'),
            { read: stories, saves: saves, presses: pressed }, true);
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
        return date_label(date, now, language);
    }

    // relevance_learned.js: a day in the reader's own language, with its year when it isn't this one.
    function date_label(date, now, language) {
        var options = { month: 'long', day: 'numeric' };
        if (date.getFullYear() != now.getFullYear()) options.year = 'numeric';
        return date.toLocaleDateString((language || 'en') + '-u-nu-latn', options);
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
        if (tab == 'sites') {
            return scope == TEAM ?
                gettext("No team site ranks up or down yet. Relevance works this out from what the team reads, saves and shares on each site, and from training a site.") :
                gettext('No site ranks up or down yet. Relevance works this out from what you read, save and share on each site, and from training a site.');
        }
        if (tab == 'votes') {
            return scope == TEAM ?
                gettext('Nobody has pressed More like this or Less like this on a team story yet. Press either on a story in a team folder and it shows here, with who pressed it.') :
                gettext('Press More like this or Less like this on any story in your own folders, from its row, its menu or the open story, and it shows here.');
        }
        return scope == TEAM ?
            gettext('You haven\'t taught the team\'s relevance anything yet. Open, save or share stories in team folders, or press More like this or Less like this on them, and it shows here.') :
            gettext('Nothing yet. Open, save or share stories in your own folders, or press More like this or Less like this, and it shows here.');
    }

    // =========
    // = Sites =
    // =========

    // relevance_learned.js: the sentences of a site's habits are Why's too (common/relevance_why.js site_facts), which
    // the page loads beside this file and node loads by its path.
    function why_rules() {
        if (root.NEWSBLUR && root.NEWSBLUR.relevance_why) return root.NEWSBLUR.relevance_why;
        return typeof require === 'function' ? require('./relevance_why.js') : null;
    }

    // relevance_learned.js: how wide a site's bar is, in percent: its affinity's strength out of the most there is.
    function bar_width(affinity) {
        var strength = Math.min(1, Math.abs(affinity || 0) / AFFINITY_RANGE);
        return Math.max(MIN_BAR, Math.round(strength * 100));
    }

    // relevance_learned.js: the Sites tab's rows, the sites the profile's habits rank up apart from those they rank
    // down, each kept in the server's order, strongest first. Each says its name (the reader's own, through
    // title_of, or else the one the answer gives), how wide its bar is, and the habits behind it, the same whether
    // they are the person's or the team's totals.
    function site_rows(list, title_of, language) {
        var groups = { up: [], down: [] };
        var facts = why_rules().site_facts;
        for (var i = 0; i < list.rows.length; i++) {
            var row = list.rows[i];
            var listed = list.feeds && (list.feeds[row.feed_id] || list.feeds[String(row.feed_id)]);
            var title = (title_of && title_of(row.feed_id)) || (listed && listed.feed_title) || '';
            (row.direction > 0 ? groups.up : groups.down).push({
                key: row.key,
                feed_id: row.feed_id,
                title: title,
                up: row.direction > 0,
                width: bar_width(row.affinity),
                facts: facts(row, language)
            });
        }
        return groups;
    }

    function sites_note(scope) {
        return scope == TEAM ?
            gettext("Read only. Relevance works these out from the last 30 days of the team's reading, as the team's totals. To change a site for good, train it.") :
            gettext('Read only. Relevance works these out from the last 30 days of your reading. To change a site for good, train it.');
    }

    // =============
    // = Interests =
    // =============

    // relevance_learned.js: the list an edit's answer, or an interests_changed refusal carrying the interests as they
    // are now, leaves: every row, the revision and the rest from the answer, as the tab's own answer does.
    function interests_taken(list, answer) {
        return page_loaded(copy(list, { more: false }), INTERESTS, answer);
    }

    function normalized(text) {
        return String(text || '').split(/\s+/).join(' ').trim();
    }

    // relevance_learned.js: what one edit of an interest sends (apps/relevance/views.py interest): the profile, the
    // revision the list was read with, the action, and for it the interest and the fields it changes. More and Less go
    // as 1 and -1 and a strength as 1 to 3. An add sends the text as typed, More or Less and a strength; the server
    // makes its label from the text.
    function interest_request(edit, scope, revision) {
        var request = { scope: scope, revision: String(revision || 0), action: edit.action };
        if (edit.interest_id) request.interest_id = edit.interest_id;
        if (edit.action == 'add') {
            request.text = normalized(edit.text);
            request.direction = edit.direction < 0 ? '-1' : '1';
            request.strength = String(STRENGTHS.indexOf(edit.strength) >= 0 ? edit.strength : DEFAULT_STRENGTH);
        } else if (edit.action == 'edit') {
            if (edit.label !== undefined) request.label = normalized(edit.label);
            if (edit.description !== undefined) request.description = normalized(edit.description);
            if (edit.direction !== undefined) request.direction = edit.direction < 0 ? '-1' : '1';
            if (edit.strength !== undefined) request.strength = String(edit.strength);
        }
        return request;
    }

    // relevance_learned.js: a new interest in the person's own words, More and Some until they choose otherwise.
    function new_add_draft() {
        return { text: '', direction: 1, strength: DEFAULT_STRENGTH };
    }

    // relevance_learned.js: the add, from what is typed in its field, or null while nothing is.
    function add_edit(draft) {
        if (!normalized(draft && draft.text)) return null;
        return { action: 'add', text: draft.text, direction: draft.direction, strength: draft.strength };
    }

    // relevance_learned.js: an interest edited in place: its label and description as typed, and as the editor opened
    // with them (opened_label, opened_description), which tell what the person changed.
    function new_editor_draft(row) {
        return { label: row.label, description: row.description, opened_label: row.label, opened_description: row.description };
    }

    // relevance_learned.js: the edit Save makes from a label and description changed in place: only the fields that
    // differ from what the editor opened with, with the spaces the server takes out taken out, or null when neither
    // does. A field the person didn't change is never sent, so Save again after the interests changed doesn't send
    // back a teammate's earlier text.
    function editor_edit(row, draft) {
        var edit = { action: 'edit', interest_id: row.id };
        var changed = false;
        if (normalized(draft.label) != normalized(draft.opened_label)) {
            edit.label = draft.label;
            changed = true;
        }
        if (normalized(draft.description) != normalized(draft.opened_description)) {
            edit.description = draft.description;
            changed = true;
        }
        return changed ? edit : null;
    }

    // relevance_learned.js: an open editor once the list takes the interests as they are now (an edit's answer, an
    // interests_changed refusal, a page): a field the person left as it opened follows the interest's new value, on
    // screen and in what the editor opened with; a field they changed keeps what they typed. An interest no longer
    // listed leaves the editor as it is.
    function editor_followed(draft, row) {
        if (!row) return draft;
        var followed = copy(draft, {});
        if (normalized(draft.label) == normalized(draft.opened_label)) {
            followed.label = row.label;
            followed.opened_label = row.label;
        }
        if (normalized(draft.description) == normalized(draft.opened_description)) {
            followed.description = row.description;
            followed.opened_description = row.description;
        }
        return followed;
    }

    // relevance_learned.js: an interest as the tab shows it while an edit of it waits for its answer: as the edit
    // leaves it, so a choice shows at once. An answer replaces the list, and a refusal or no answer shows it as it was.
    function interest_shown(row, edit) {
        if (!edit || edit.interest_id != row.id) return row;
        var changes = {};
        if (edit.action == 'edit') {
            if (edit.direction !== undefined) changes.direction = edit.direction;
            if (edit.strength !== undefined) changes.strength = edit.strength;
            if (edit.label !== undefined) changes.label = normalized(edit.label);
            if (edit.description !== undefined) changes.description = normalized(edit.description);
        } else if (edit.action == 'pause' || edit.action == 'resume') {
            changes.paused = edit.action == 'pause';
        } else if (edit.action == 'remove' || edit.action == 'restore') {
            changes.removed = edit.action == 'remove';
        }
        return copy(row, changes);
    }

    // relevance_learned.js: the interests that count or are paused, in the answer's order, apart from the removed
    // ones, each as a waiting edit leaves it.
    function interest_groups(rows, pending) {
        var groups = { listed: [], removed: [] };
        for (var i = 0; i < rows.length; i++) {
            var row = interest_shown(rows[i], pending);
            (row.removed ? groups.removed : groups.listed).push(row);
        }
        return groups;
    }

    // relevance_learned.js: who someone is to the viewer: "you", a teammate by name, or one whose account is gone.
    function interest_person(user_id, username, viewer_id) {
        if (user_id == viewer_id) return { who: 'you' };
        if (!username) return { who: 'former' };
        return { who: 'teammate', username: username };
    }

    function added_by_text(person) {
        if (person.who == 'you') return gettext('Added by you');
        if (person.who == 'former') return gettext('Added by a former teammate');
        return interpolate(gettext('Added by %(username)s'), { username: person.username }, true);
    }

    function changed_by_text(person) {
        if (person.who == 'you') return gettext('Changed by you');
        if (person.who == 'former') return gettext('Changed by a former teammate');
        return interpolate(gettext('Changed by %(username)s'), { username: person.username }, true);
    }

    // relevance_learned.js: where an interest came from: added by someone, or learned from the profile's presses, and
    // who changed it last when that isn't whoever added it (apps/relevance/interests.py sets edited_by on every edit,
    // a pause and a removal among them). On the team's profile any teammate may have done either.
    function interest_who(row, viewer_id, scope) {
        var parts = [];
        var added = row.source == 'added';
        if (added && row.added_by) {
            parts.push(added_by_text(interest_person(row.added_by, row.added_by_username, viewer_id)));
        } else {
            parts.push(scope == TEAM ? gettext("Learned from the team's presses") : gettext('Learned from your presses'));
        }
        if (row.edited_by && (!added || row.edited_by != row.added_by)) {
            parts.push(changed_by_text(interest_person(row.edited_by, row.edited_by_username, viewer_id)));
        }
        return parts;
    }

    // relevance_learned.js: the presses an interest was learned from, each a story with who pressed More or Less on
    // it, the viewer as "you", and, for one pressed the other way, that it speaks against the interest.
    function interest_evidence(row, viewer_id, scope) {
        var stories = [];
        for (var i = 0; i < row.evidence.length; i++) {
            var pressed = row.evidence[i];
            var more = pressed.value > 0;
            var person = scope == TEAM ? interest_person(pressed.user_id, pressed.username, viewer_id) : { who: 'you' };
            var said;
            if (person.who == 'you') said = more ? gettext('You said More like this') : gettext('You said Less like this');
            else if (person.who == 'former') said = more ? gettext('A former teammate said More like this') : gettext('A former teammate said Less like this');
            else said = interpolate(more ? gettext('%(username)s said More like this') : gettext('%(username)s said Less like this'), { username: person.username }, true);
            stories.push({
                key: pressed.key,
                feed_id: pressed.feed_id,
                title: pressed.title,
                permalink: pressed.permalink,
                said: said,
                against: !pressed.supports
            });
        }
        return stories;
    }

    // relevance_learned.js: what an interest's row says and offers by its state. A paused or removed interest says it
    // doesn't count, as does one the server says doesn't count for another reason (apps/relevance/learned.py
    // counting_interests). A removed one offers only Restore; any other offers More or Less, its strength, Edit, Pause
    // or Resume, and Remove.
    function interest_view(row, viewer_id, scope) {
        var status = row.removed ? 'removed' : row.paused ? 'paused' : row.counts ? null : 'not_counting';
        var notes = {
            removed: gettext("Removed, so it doesn't count. Restore it to count it again."),
            paused: gettext("Paused, so it doesn't count until it's resumed."),
            not_counting: gettext("It doesn't count until it has a description.")
        };
        return {
            status: status,
            counts: !status,
            note: status ? notes[status] : null,
            offers: row.removed ? ['restore'] : ['direction', 'strength', 'edit', row.paused ? 'resume' : 'pause', 'remove'],
            who: interest_who(row, viewer_id, scope),
            evidence: interest_evidence(row, viewer_id, scope)
        };
    }

    // relevance_learned.js: the choices for a strength, read at a glance.
    function strength_choices() {
        return [
            { value: 1, title: gettext('A little') },
            { value: 2, title: gettext('Some') },
            { value: 3, title: gettext('A lot') }
        ];
    }

    function evidence_toggle(count, open) {
        if (open) return gettext('Hide stories');
        return interpolate(ngettext('Show %(count)s story', 'Show %(count)s stories', count), { count: count }, true);
    }

    function removed_toggle(count, open) {
        if (open) return gettext('Hide removed interests');
        return interpolate(ngettext('Show %(count)s removed interest', 'Show %(count)s removed interests', count), { count: count }, true);
    }

    // relevance_learned.js: the line at the top of the tab, saying whose interests these are and how they come about.
    function interests_note(scope) {
        return scope == TEAM ?
            gettext("Relevance learns the team's interests from everyone's presses on team folders, and AI matching checks new stories against each description. Anyone on the team can change them, and a change stays when relevance learns again.") :
            gettext('Relevance learns your interests from your More like this and Less like this presses, and AI matching checks new stories against each description. Change any of them and your change stays when relevance learns again.');
    }

    // relevance_learned.js: what the tab says with no interest listed, from where learning stands (the answer's
    // learning): that relevance learns them once enough presses are made and how many have been, that it learns from
    // the latest within a day once there are enough (apps/relevance/interests.py LEARN_AFTER_PRESSES, LEARN_EVERY), or,
    // when it can't learn any now, that one can still be added.
    function interests_empty(learning, scope, language) {
        var team = scope == TEAM;
        learning = learning || {};
        if (learning.available === false) {
            return team ?
                gettext("No interests yet. Relevance isn't learning the team's interests from presses right now, but anyone on the team can add one in their own words.") :
                gettext("No interests yet. Relevance isn't learning interests from presses right now, but you can add one in your own words.");
        }
        var needed = learning.learns_after || 0;
        var made = learning.presses_since || 0;
        var format = function (count) { return Number(count || 0).toLocaleString((language || 'en') + '-u-nu-latn'); };
        if (needed && made >= needed) {
            return team ?
                gettext("No interests yet. Relevance learns the team's from its latest presses within a day.") :
                gettext('No interests yet. Relevance learns yours from your latest presses within a day.');
        }
        var how = interpolate(team ?
            ngettext("No interests yet. After %(count)s press of More like this or Less like this on team stories, relevance learns what the team's presses have in common.",
                "No interests yet. After %(count)s presses of More like this or Less like this on team stories, relevance learns what the team's presses have in common.", needed) :
            ngettext('No interests yet. After %(count)s press of More like this or Less like this, relevance learns what your presses have in common.',
                'No interests yet. After %(count)s presses of More like this or Less like this, relevance learns what your presses have in common.', needed),
            { count: format(needed) }, true);
        if (!made) return how;
        var since = learning.learned_date;
        var so_far = interpolate(team ?
            (since ? ngettext('The team has made %(count)s since it last learned.', 'The team has made %(count)s since it last learned.', made) :
                ngettext('The team has made %(count)s so far.', 'The team has made %(count)s so far.', made)) :
            (since ? ngettext("You've made %(count)s since it last learned.", "You've made %(count)s since it last learned.", made) :
                ngettext("You've made %(count)s so far.", "You've made %(count)s so far.", made)),
            { count: format(made) }, true);
        return how + ' ' + so_far;
    }

    // relevance_learned.js: the add row's hint: what is typed is rewritten in neutral words once it is added, when
    // the server can rewrite it (the same model learns interests, apps/relevance/interests.py _rewrite_saved), and
    // kept as typed otherwise.
    function add_hint(learning) {
        return learning && learning.available === false ?
            gettext('AI matching checks new stories against what you write.') :
            gettext('Once it is added, it is rewritten in neutral words for AI matching, and you can edit it.');
    }

    // relevance_learned.js: what the new interest's row says once an add is saved: its description is the server's
    // neutral rewrite of what was typed when one could be made (the answer carries the typed text when not).
    function added_note(row, typed) {
        if (!row) return null;
        return normalized(row.description) != normalized(typed) ?
            gettext('Added. Its description above is what you wrote, in neutral words for AI matching. Edit it if it reads wrong.') :
            gettext('Added.');
    }

    // relevance_learned.js: what an interest's row says once a description edited in place is saved, which the
    // server rewrites the same way: nothing when the description is as typed, since the dialog's Saved says enough.
    function edited_note(row, typed) {
        if (!row || normalized(row.description) == normalized(typed)) return null;
        return gettext('Saved. Its description above is what you wrote, in neutral words for AI matching. Edit it if it reads wrong.');
    }

    // relevance_learned.js: the interest an add made: one in the answer that wasn't listed before, added by the
    // person. Returns null when the answer has none, as when someone's edit followed it.
    function added_row(rows, before_ids, viewer_id) {
        for (var i = 0; i < rows.length; i++) {
            if (before_ids.indexOf(rows[i].id) < 0 && rows[i].source == 'added' && rows[i].added_by == viewer_id) return rows[i];
        }
        return null;
    }

    // relevance_learned.js: what an edit's refusal or failure does (apps/relevance/views.py INTEREST_MESSAGES): the
    // server's message, said where the edit was made. interests_changed carries the interests as they are now, which
    // the list takes, and offers Save again with the person's edit kept; a refusal that names no interests asks for
    // the list again. No answer offers Try again. Any other refusal would be refused again, so it offers nothing.
    function interest_refusal(response) {
        if (response && response.code < 0) {
            var known = {
                not_allowed: gettext('Relevance comes with Premium Archive.'),
                invalid_scope: gettext("Choose your own relevance or your team's."),
                invalid: gettext('Give the interest a description of up to 200 characters, More or Less, and a strength from 1 to 3.'),
                not_found: gettext('That interest is no longer there.'),
                interests_changed: gettext('These interests changed while you were editing. Your edit is still here, so save it again to apply it.'),
                too_many: gettext("That's as many interests as relevance keeps. Remove one to add another."),
                no_team: gettext("You aren't on a team.")
            };
            var changed = response.reason == 'interests_changed';
            return {
                text: response.message || known[response.reason] || gettext("That change couldn't be saved."),
                takes: changed && has(response, 'interests'),
                reload: (changed && !has(response, 'interests')) || response.reason == 'not_found',
                action: changed ? 'save_again' : null,
                action_title: changed ? gettext('Save again') : null
            };
        }
        return { text: gettext("Couldn't save. Check your connection and try again."), takes: false, reload: false,
            action: 'retry', action_title: gettext('Try again') };
    }

    // relevance_learned.js: the server's day (YYYY-MM-DD) as a date in the reader's own time zone, the day it names.
    function parse_day(value) {
        var parts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '');
        return parts ? new Date(parseInt(parts[1], 10), parseInt(parts[2], 10) - 1, parseInt(parts[3], 10)) : null;
    }

    // relevance_learned.js: the line that says AI matching rests on the month's credits (apps/analyzer/ai_credits.py
    // included_only_state, reason "credits"), until the day the month turns, and that stories are still ranked from
    // reading and training. Learning interests carries on while matching rests, since it spends no credits. A plan
    // without credits (reason "plan") and a server without AI matching (available false) say nothing here.
    function interests_resting(matching, scope, language, now) {
        if (!matching || matching.available === false || !matching.resting || matching.reason != 'credits') return null;
        var team = scope == TEAM;
        var until = parse_day(matching.until);
        if (!until) {
            return team ?
                gettext("AI matching is paused for the rest of the month. Stories are still ranked from the team's reading and training.") :
                gettext('AI matching is paused for the rest of the month. Stories are still ranked from your reading and training.');
        }
        return interpolate(team ?
            gettext("AI matching is paused until %(date)s. Stories are still ranked from the team's reading and training.") :
            gettext('AI matching is paused until %(date)s. Stories are still ranked from your reading and training.'),
            { date: date_label(until, now, language) }, true);
    }

    // relevance_learned.js: what AI matching stories with interests used this month, in credits (the answer's
    // matching.used, relevance_matching), the only part of relevance that spends any: learning interests from presses
    // and rewriting those added by hand spend none. Matching spends a flat price a story
    // (apps/analyzer/ai_credits.py RELEVANCE_STORIES_PER_CREDIT), so the figure moves in steps of 0.05, and it reads
    // as the Usage credits tab reads credits (reader/reader_ai_credits.js credits_text): whole credits, and "Less than
    // 1 credit" for a fraction under one. A figure the answer doesn't carry reads 0. They are the credits of the
    // account the matching spends (apps/profile/models.py Profile.credits_profile), which on a team is the team's,
    // everyone's matching counted together, which on_team says. Nothing for a plan without credits or a server
    // without AI matching.
    function interests_credits(matching, on_team, language) {
        if (!matching || matching.available === false || matching.reason == 'plan') return null;
        var credits = Number((matching.used || {}).relevance_matching) || 0;
        var under_one = credits > 0 && credits < 1;
        var whole = Math.round(credits);
        var count = under_one ? gettext('Less than 1') : whole.toLocaleString((language || 'en') + '-u-nu-latn');
        return {
            title: gettext('Credits used this month'),
            note: on_team ? gettext("Everyone on the team uses the team's credits, so these count all of the team's relevance.") : null,
            rows: [
                { name: 'relevance_matching', title: gettext('Matching stories with interests'),
                    amount: interpolate(ngettext('%(count)s credit', '%(count)s credits', under_one ? 1 : whole), { count: count }, true) }
            ]
        };
    }

    // ==============
    // = The header =
    // ==============

    // relevance_learned.js: what the dialog's header knows of a profile (GET /relevance/profile, apps/relevance/
    // summary.py profile_summary): asked once a profile when it is first shown, whichever tab is open, and again after
    // a change that moves its counts. press_delta is how the dialog's own saved presses moved its presses since the
    // answer it shows, and delta_asked what press_delta was when the header was last asked again.
    function new_profile() {
        return { answer: null, loaded: false, loading: false, error: null, retry: false, sequence: 0, press_delta: 0,
            delta_asked: 0 };
    }

    function profile_started(profile) {
        return copy(profile, { loading: true, error: null, retry: false, sequence: profile.sequence + 1,
            delta_asked: profile.press_delta || 0 });
    }

    // relevance_learned.js: the answer holds the presses saved before it was asked, so only those the dialog saved
    // while it was on its way still count on top of it.
    function profile_loaded(profile, answer) {
        return copy(profile, { answer: answer, loaded: true, loading: false, error: null, retry: false,
            press_delta: (profile.press_delta || 0) - (profile.delta_asked || 0), delta_asked: 0 });
    }

    // relevance_learned.js: a header that didn't come keeps what it said before, if it said anything, and otherwise
    // says why: the server's message for a refusal, or Try again when no answer came.
    function profile_failed(profile, response) {
        var refused = response && response.code < 0 && response.message;
        return copy(profile, {
            loading: false,
            error: refused ? response.message : gettext("What relevance has learned didn't load. Check your connection and try again."),
            retry: !refused
        });
    }

    // relevance_learned.js: whether a side's interests rank stories, from its interests list as the dialog read it
    // (GET /relevance/interests): one counts (apps/relevance/learned.py counting_interests: not paused or removed,
    // with a description) and the server has AI matching. null until the list is read.
    function interests_rank(list) {
        if (!list || !list.loaded) return null;
        if (list.matching && list.matching.available === false) return false;
        for (var i = 0; i < list.rows.length; i++) {
            var row = list.rows[i];
            if (row.counts && !row.paused && !row.removed) return true;
        }
        return false;
    }

    // relevance_learned.js: what the header says of a profile. One that doesn't exist yet or has learned nothing has
    // nothing to go on, in the words of the relevance order's first run, unless its interests rank stories
    // (interests_rank, true), when it says nothing of that. One that learned says what it learned from, and on the
    // team's that these are the team's totals for everyone on it. Under that: how many stories it compares new ones
    // with and how many sites it ranks by habit, when it was reset, and a status line while it rebuilds or after a
    // rebuild failed.
    function header(profile, scope, language, now, ranked_by_interests) {
        var answer = profile.answer || {};
        var team = scope == TEAM;
        var totals = answer.totals || {};
        var format = function (count) { return Number(count || 0).toLocaleString((language || 'en') + '-u-nu-latn'); };
        var result = { learned: !!(answer.exists && answer.learned), nothing: false, title: null, text: null, people: null, meta: [],
            status: null };
        if (result.learned) {
            var read = totals.stories_read || 0;
            var saves = totals.saves_and_shares || 0;
            var presses = Math.max(0, (totals.presses || 0) + (profile.press_delta || 0));
            result.title = read || saves || presses ? learned_from_sentence(read, saves, presses, team, language) :
                (team ? gettext("Learned from the team's training so far.") : gettext('Learned from your training so far.'));
            if (team) {
                var people = totals.people || 1;
                result.people = people > 1 ?
                    interpolate(ngettext("Totals for all %(count)s of you, on team folders only. Nobody's private reading is counted.",
                        "Totals for all %(count)s of you, on team folders only. Nobody's private reading is counted.", people),
                        { count: format(people) }, true) :
                    gettext("Totals for you, on team folders only. Nobody's private reading is counted.");
            }
            var examples = (answer.examples && answer.examples.total) || 0;
            if (examples) {
                result.meta.push(interpolate(ngettext('%(count)s story to compare with', '%(count)s stories to compare with', examples),
                    { count: format(examples) }, true));
            }
            if (answer.sites) {
                result.meta.push(interpolate(ngettext('%(count)s site ranked by habit', '%(count)s sites ranked by habit', answer.sites),
                    { count: format(answer.sites) }, true));
            }
        } else if (ranked_by_interests !== true) {
            result.nothing = true;
            result.title = gettext('Nothing to go on yet');
            result.text = team ?
                gettext("Every story in team folders is Neutral for now. Press More like this or Less like this on a few team stories and they'll start to sort.") :
                gettext("Every story is Neutral for now. Press More like this or Less like this on a few stories and they'll start to sort.");
        }
        var reset = parse_date(answer.reset_date);
        if (reset) result.meta.push(interpolate(gettext('Reset on %(date)s'), { date: date_label(reset, now, language) }, true));
        if (answer.rebuilding) {
            result.status = { kind: 'rebuilding', text: gettext('Learning from the latest presses and reading. This takes a minute or two.') };
        } else if (answer.state == 'failed') {
            result.status = { kind: 'failed', text: gettext("The last update didn't finish. Relevance keeps ranking with what it learned before and tries again later.") };
        }
        return result;
    }

    // =========
    // = Reset =
    // =========

    // relevance_learned.js: the word typed matches as the server matches it: trimmed, in any case.
    function reset_matches(typed) {
        return String(typed || '').trim().toLowerCase() == RESET_WORD;
    }

    // relevance_learned.js: what Reset sends (apps/relevance/views.py reset): the profile and the word typed.
    function reset_request(scope, typed) {
        return { scope: scope, confirm: String(typed || '').trim() };
    }

    function reset_prompt() {
        return interpolate(gettext('Type "%(word)s" to confirm'), { word: RESET_WORD }, true);
    }

    function reset_mistyped() {
        return interpolate(gettext('Type "%(word)s" to reset relevance.'), { word: RESET_WORD }, true);
    }

    // relevance_learned.js: what Reset asks before it resets (apps/relevance/reset.py): on whose relevance, what it
    // forgets, with how many presses the header counted, what it keeps, and on the team's that the reset is for
    // everyone on the team and the team's Activity names who did it. presses is null when the header hasn't said.
    // A teammate's count is of the presses in folders they see, since the header names nothing of the others.
    function reset_question(scope, presses, team_name, language) {
        var team = scope == TEAM;
        var count = Number(presses || 0).toLocaleString((language || 'en') + '-u-nu-latn');
        var forgets;
        if (team) {
            forgets = presses ? interpolate(ngettext(
                "It forgets the team's presses, %(count)s of them in folders you see, and what it learned from the team's reading, saves and shares.",
                "It forgets the team's presses, %(count)s of them in folders you see, and what it learned from the team's reading, saves and shares.",
                presses), { count: count }, true) :
                gettext("It forgets the team's presses and what it learned from the team's reading, saves and shares.");
        } else {
            forgets = presses ? interpolate(ngettext(
                'It forgets your %(count)s press and what it learned from your reading, saves and shares.',
                'It forgets your %(count)s presses and what it learned from your reading, saves and shares.',
                presses), { count: count }, true) :
                gettext('It forgets your presses and what it learned from your reading, saves and shares.');
        }
        return {
            question: team ? interpolate(gettext('Reset relevance for everyone on %(team)s?'), { team: team_name || '' }, true) :
                gettext('Reset your relevance?'),
            forgets: forgets,
            // relevance_learned.js: its interests go with it, learned or added by hand (apps/relevance/reset.py).
            interests: team ? gettext("The team's interests go too, those added by hand among them.") :
                gettext('Your interests go too, those you added among them.'),
            keeps: team ? gettext('Training, saved and shared stories, and what everyone has read stay as they are.') :
                gettext('Your training, saved and shared stories, and what you have read stay as they are.'),
            activity: team ? gettext("The team's Activity will show that you reset it.") : null
        };
    }

    // relevance_learned.js: what Reset says once the server answers: done, with what happens from now on; refused,
    // with the server's message for its reason, which asking again would not change; or no answer, with Try again.
    function reset_done(scope) {
        return scope == TEAM ?
            gettext("The team's relevance was reset. It learns again from what anyone on the team does from now on.") :
            gettext('Your relevance was reset. It learns again from what you do from now on.');
    }

    function reset_failed(response) {
        if (response && response.code < 0) {
            return { text: response.message || reset_mistyped(), retry: false };
        }
        return { text: gettext("Couldn't reset. Try again."), retry: true };
    }

    // relevance_learned.js: the lists a reset of a profile empties, every tab's, to be asked again from the top.
    function reset_lists(scope) {
        return [list_key(INTERESTS, scope), list_key(HISTORY, scope), list_key(MINE, scope), list_key(CONTRIBUTIONS, scope),
            list_key(SITES, scope)];
    }

    return {
        PERSONAL: PERSONAL,
        TEAM: TEAM,
        HISTORY: HISTORY,
        MINE: MINE,
        CONTRIBUTIONS: CONTRIBUTIONS,
        SITES: SITES,
        INTERESTS: INTERESTS,
        LABEL_CHARS: LABEL_CHARS,
        DESCRIPTION_CHARS: DESCRIPTION_CHARS,
        RESET_WORD: RESET_WORD,
        interests_taken: interests_taken,
        interest_request: interest_request,
        new_add_draft: new_add_draft,
        add_edit: add_edit,
        new_editor_draft: new_editor_draft,
        editor_edit: editor_edit,
        editor_followed: editor_followed,
        interest_shown: interest_shown,
        interest_groups: interest_groups,
        interest_who: interest_who,
        interest_view: interest_view,
        strength_choices: strength_choices,
        evidence_toggle: evidence_toggle,
        removed_toggle: removed_toggle,
        interests_note: interests_note,
        interests_empty: interests_empty,
        add_hint: add_hint,
        added_note: added_note,
        edited_note: edited_note,
        added_row: added_row,
        interest_refusal: interest_refusal,
        interests_resting: interests_resting,
        interests_credits: interests_credits,
        tabs: tabs,
        tab_lists: tab_lists,
        press_list: press_list,
        opening: opening,
        list_key: list_key,
        new_list: new_list,
        page_params: page_params,
        page_started: page_started,
        page_loaded: page_loaded,
        page_failed: page_failed,
        restarted_notice: restarted_notice,
        who_pressed: who_pressed,
        contribution_label: contribution_label,
        taught_groups: taught_groups,
        taught_presses: taught_presses,
        confirmed_press: confirmed_press,
        press_changes: press_changes,
        all_presses_link: all_presses_link,
        no_longer_in_feeds: no_longer_in_feeds,
        remove_request: remove_request,
        shows_on_loaded_story: shows_on_loaded_story,
        parse_date: parse_date,
        when_label: when_label,
        press_groups: press_groups,
        empty_text: empty_text,
        learned_from_sentence: learned_from_sentence,
        date_label: date_label,
        bar_width: bar_width,
        site_rows: site_rows,
        sites_note: sites_note,
        new_profile: new_profile,
        profile_started: profile_started,
        profile_loaded: profile_loaded,
        profile_failed: profile_failed,
        header: header,
        interests_rank: interests_rank,
        reset_matches: reset_matches,
        reset_request: reset_request,
        reset_prompt: reset_prompt,
        reset_mistyped: reset_mistyped,
        reset_question: reset_question,
        reset_done: reset_done,
        reset_failed: reset_failed,
        reset_lists: reset_lists
    };
});
