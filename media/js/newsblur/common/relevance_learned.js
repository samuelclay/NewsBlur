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

    // relevance_learned.js: the tabs the dialog draws, in order, each with the list its rows come from. Later parts
    // add theirs here (Interests before More and less; Sites and AI credits after What you taught), each with its own
    // list or none.
    function tabs() {
        return [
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
            // say, with the change the dialog's own saved presses made since.
            own_press_count: null,
            own_delta: 0,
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

    function rows_of(kind, answer) {
        var make = kind == CONTRIBUTIONS ? contribution_row : kind == SITES ? site_row : press_row;
        var items = (kind == CONTRIBUTIONS ? answer.contributions : kind == SITES ? answer.sites : answer.presses) || [];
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
    // for every page after. A count a page brings starts its change from the dialog's saved presses again at
    // nothing.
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
        return copy(list, {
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

    // relevance_learned.js: what the header says of a profile. One that doesn't exist yet or has learned nothing has
    // nothing to go on, in the words of the relevance order's first run. One that learned says what it learned from,
    // and on the team's that these are the team's totals for everyone on it. Under that: how many stories it compares
    // new ones with and how many sites it ranks by habit, when it was reset, and a status line while it rebuilds or
    // after a rebuild failed.
    function header(profile, scope, language, now) {
        var answer = profile.answer || {};
        var team = scope == TEAM;
        var totals = answer.totals || {};
        var format = function (count) { return Number(count || 0).toLocaleString((language || 'en') + '-u-nu-latn'); };
        var result = { learned: !!(answer.exists && answer.learned), title: null, text: null, people: null, meta: [], status: null };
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
        } else {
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
        return [list_key(HISTORY, scope), list_key(MINE, scope), list_key(CONTRIBUTIONS, scope), list_key(SITES, scope)];
    }

    return {
        PERSONAL: PERSONAL,
        TEAM: TEAM,
        HISTORY: HISTORY,
        MINE: MINE,
        CONTRIBUTIONS: CONTRIBUTIONS,
        SITES: SITES,
        RESET_WORD: RESET_WORD,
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
