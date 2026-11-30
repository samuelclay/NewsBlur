// team_coverage.js: what the team dialog's Coverage tab (reader/reader_team.js) shows, from the one answer the server
// gives it (apps/team/coverage.py team_coverage, GET /team/coverage), which says of each folder who gets it and which
// sites sit directly in it: which folders are columns of the grid and in what order, which
// folders are called out and the sentence for each, each cell of the grid, each teammate's row of the list, how much
// is still to read by the reader's unread view, what the viewer may press, and Coverage as it is after one of its own
// assignments. Kept free of the DOM so node/tests/team_coverage.test.js can check it. Only someone on a team ever
// opens Coverage, so an account on no team runs none of this.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_coverage = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_coverage.js: the numbers of days the owner and managers choose from (apps/team/coverage.py takes 1 to 90),
    // and how many folders the grid's arrows move it by.
    var STALE_CHOICES = [3, 7, 14, 30];
    var PAGE_FOLDERS = 4;
    var DAY_SECONDS = 24 * 60 * 60;

    function contains(list, value) {
        return (list || []).indexOf(value) != -1;
    }

    function folder_by_id(coverage, folder_id) {
        var folders = (coverage && coverage.folders) || [];
        for (var i = 0; i < folders.length; i++) {
            if (folders[i].id === folder_id) return folders[i];
        }
        return null;
    }

    // The folder the team's folder listing names by id (apps/team/views.py folders, which an assignment answers
    // with). A manager's listing holds every team folder, some of them ones Coverage leaves out, so folders are
    // always looked up by id, never by place.
    function listed_folder(listing, folder_id) {
        var folders = (listing && listing.folders) || [];
        for (var i = 0; i < folders.length; i++) {
            if (folders[i].id === folder_id) return folders[i];
        }
        return null;
    }

    function person_by_id(coverage, user_id) {
        var people = (coverage && coverage.people) || [];
        for (var i = 0; i < people.length; i++) {
            if (people[i].user_id === user_id) return people[i];
        }
        return null;
    }

    // A folder's id and the ids of the folders inside it that Coverage lists, at any depth, so a folder the viewer
    // can't see adds nothing.
    function subtree_ids(coverage, folder_id) {
        var ids = [folder_id];
        for (var i = 0; i < ids.length; i++) {
            (coverage.folders || []).forEach(function (folder) {
                if (folder.parent_id !== null && folder.parent_id === ids[i] && !contains(ids, folder.id)) ids.push(folder.id);
            });
        }
        return ids;
    }

    // Whether sites sit directly in a folder, muted ones included (own_sites, apps/team/coverage.py), or null for an
    // answer that doesn't say.
    function holds_own_sites(folder) {
        return folder && typeof folder.own_sites == 'number' ? folder.own_sites > 0 : null;
    }

    // The grid's columns, in the server's order (the top level folder first, then each folder before the folders
    // inside it, siblings by title). The team's top level folder mostly holds other folders, so it is a column only
    // when sites sit directly in it; for an answer that doesn't say, only when it is called out for having nobody
    // assigned, which the server says only of a folder holding sites of its own.
    function columns(coverage) {
        return ((coverage && coverage.folders) || []).filter(function (folder) {
            if (folder.parent_id !== null) return true;
            var own = holds_own_sites(folder);
            return own === null ? !!folder.unassigned : own;
        });
    }

    // Who gets a folder: "everyone", or the user ids it goes to once the folders above it narrow it (audience,
    // apps/team/coverage.py, computed as apps/team/folders.py TeamFolderTree.effective_audience). For an answer that
    // doesn't say, every teammate counts as getting it, and the server turns away an assignment of someone who
    // doesn't.
    function audience(coverage, folder_id) {
        var folder = folder_by_id(coverage, folder_id);
        return folder && folder.audience ? folder.audience : 'everyone';
    }

    function gets(coverage, folder_id, user_id) {
        var who = audience(coverage, folder_id);
        return who == 'everyone' || contains(who, user_id);
    }

    // What the viewer may do on Coverage. Every teammate sees all of it; only those who may edit the team's folders
    // (can_edit: the owner and managers, and members while the team lets them) assign and change the days, and only
    // they get the callout's actions. Anyone may open a folder's settings, which the others read.
    function controls(coverage) {
        var can_edit = !!(coverage && coverage.can_edit);
        return { assign: can_edit, days: can_edit, callout_actions: can_edit, open_settings: true };
    }

    // One cell of the grid. assignees is the folder's list as shown, which while an assignment is out is the one
    // being sent. state is "assigned", "open" (gets the folder, not assigned) or "none" (doesn't get it); pressable
    // says whether the viewer can change it there.
    function cell(coverage, person, folder, assignees) {
        var state = contains(assignees || folder.assignees, person.user_id) ? 'assigned' :
            gets(coverage, folder.id, person.user_id) ? 'open' : 'none';
        return { state: state, pressable: controls(coverage).assign && state != 'none' };
    }

    // The folder's whole new list of assignees with one teammate assigned or not, as /team/folders/assignees takes
    // it (apps/team/views.py folder_assignees).
    function assign_list(assignees, user_id, assign) {
        var list = (assignees || []).filter(function (id) { return id !== user_id; });
        if (assign) list.push(user_id);
        return list;
    }

    // Whole days between two server times, in Unix seconds.
    function days_between(as_of, date) {
        return Math.max(0, Math.floor((as_of - date) / DAY_SECONDS));
    }

    // The folders that need someone, in the grid's order, and why: nobody assigned while it holds sites
    // (unassigned), or stories waiting while nobody has read it for the team's number of days (stale), with how many
    // days since the last read from the answer's own time, or never read.
    function needs(coverage) {
        return ((coverage && coverage.folders) || []).filter(function (folder) {
            return folder.unassigned || folder.stale;
        }).map(function (folder) {
            var read = folder.stale && folder.last_read && folder.last_read.date;
            return {
                folder: folder,
                unassigned: !!folder.unassigned,
                stale: !!folder.stale,
                days: read ? days_between(coverage.as_of, read) : null,
                never_read: !!folder.stale && !read,
                action: folder.unassigned ? 'assign' : 'change'
            };
        });
    }

    // The usernames of these teammates, as they are, joined the way the reader's language joins a list.
    function names(coverage, user_ids, viewer_id, language) {
        var list = (user_ids || []).map(function (user_id) {
            if (user_id === viewer_id) return gettext('you');
            var person = person_by_id(coverage, user_id);
            return person && person.username;
        }).filter(function (name) { return !!name; });
        if (typeof Intl !== 'undefined' && Intl.ListFormat) {
            return new Intl.ListFormat(language || 'en', { type: 'conjunction' }).format(list);
        }
        return list.join(', ');
    }

    // What the callout says of one folder that needs someone: a list of sentences, each {message, values}, with the
    // folder's name in %(folder)s.
    function need_sentences(coverage, need, language) {
        var folder = need.folder;
        var values = { folder: folder.title, days: need.days };
        if (need.unassigned && need.stale) {
            return [{
                message: need.days === null ? gettext('%(folder)s has no one assigned, and nobody has read it yet.') :
                    ngettext('%(folder)s has no one assigned, and nobody has read it in %(days)s day.',
                        '%(folder)s has no one assigned, and nobody has read it in %(days)s days.', need.days),
                values: values
            }];
        }
        if (need.unassigned) return [{ message: gettext('%(folder)s has no one assigned.'), values: values }];
        var sentences = [{
            message: need.days === null ? gettext('Nobody has read %(folder)s yet.') :
                ngettext('Nobody has read %(folder)s in %(days)s day.', 'Nobody has read %(folder)s in %(days)s days.', need.days),
            values: values
        }];
        // team_coverage.js: teammates are named by their usernames as they are, the viewer too, as the grid names them.
        var assignees = folder.assignees || [];
        if (assignees.length) {
            sentences.push({
                message: ngettext('%(names)s is assigned.', '%(names)s are assigned.', assignees.length),
                values: { names: names(coverage, assignees, null, language) }
            });
        }
        return sentences;
    }

    function callout_title(count) {
        return interpolate(ngettext('%(count)s folder needs someone', '%(count)s folders need someone', count), { count: count }, true);
    }

    function all_clear(coverage) {
        return interpolate(ngettext('Every folder has someone assigned, and none has gone unread for %(days)s day.',
            'Every folder has someone assigned, and none has gone unread for %(days)s days.', coverage.stale_days),
        { days: coverage.stale_days }, true);
    }

    // The counts of what is still to read by the reader's unread view, summed as the feed list sums a folder
    // (models/folders.js unread_counts): Focus stories alone, those and unscored ones, or every story.
    function unread_total(counts, unread_view) {
        if (!counts) return null;
        var ps = counts.ps || 0;
        var nt = counts.nt || 0;
        var ng = counts.ng || 0;
        if (unread_view == 'positive') return ps;
        if (unread_view == 'negative') return ps + nt + ng;
        return ps + nt;
    }

    // Each folder's counts from the feed list, which follows reads as they happen, where Coverage's are the owner's
    // stored counts and can lag a read until a feed list recounts the site (apps/team/coverage.py). A folder counts
    // its own sites (feed_ids) and those of the folders inside it that Coverage lists, each site once, leaving out
    // muted sites, as the server does: feed_ids holds muted sites too, which the feed list shows as inactive.
    // feed_counts(feed_id) gives a site's {ps, nt, ng, active} in this reader's feed list, or null for one it hasn't
    // loaded, and then the folder keeps the server's counts. Returns {folder id: counts} for the folders the feed
    // list covers and that show reading.
    function fresh_counts(coverage, feed_counts) {
        var fresh = {};
        if (!feed_counts) return fresh;
        ((coverage && coverage.folders) || []).forEach(function (folder) {
            if (!folder.shows_reading) return;
            var seen = {};
            var counts = { ps: 0, nt: 0, ng: 0 };
            var complete = subtree_ids(coverage, folder.id).every(function (id) {
                var listed = folder_by_id(coverage, id);
                if (!listed || !Array.isArray(listed.feed_ids)) return false;
                return listed.feed_ids.every(function (feed_id) {
                    if (seen[feed_id]) return true;
                    seen[feed_id] = true;
                    var site_counts = feed_counts(feed_id);
                    if (!site_counts) return false;
                    if (site_counts.active === false) return true;
                    counts.ps += site_counts.ps || 0;
                    counts.nt += site_counts.nt || 0;
                    counts.ng += site_counts.ng || 0;
                    return true;
                });
            });
            if (complete) fresh[folder.id] = counts;
        });
        return fresh;
    }

    // How much of a folder is still to read, by the reader's unread view, from the feed list where it covers the
    // folder and from the server where it doesn't, or null for a folder whose reading isn't shown.
    function still_to_read(folder, fresh, unread_view) {
        if (!folder.shows_reading) return null;
        return unread_total((fresh && fresh[folder.id]) || folder.unread, unread_view);
    }

    // Each teammate's row of the list by person: the folders they are assigned to, in the grid's order, the ones
    // among them called out for going unread, how much is still to read in them, and when they last read a folder
    // the viewer sees. A folder inside another one they are assigned to is in that one's count already, so it isn't
    // counted again. still_to_read is null when none of their folders shows reading.
    function person_rows(coverage, fresh, unread_view) {
        return ((coverage && coverage.people) || []).map(function (person) {
            var folders = ((coverage && coverage.folders) || []).filter(function (folder) {
                return contains(person.assigned, folder.id);
            });
            var total = null;
            folders.forEach(function (folder) {
                if (!folder.shows_reading) return;
                var parent = folder.parent_id;
                while (parent !== null && parent !== undefined) {
                    if (contains(person.assigned, parent)) return;
                    var above = folder_by_id(coverage, parent);
                    parent = above ? above.parent_id : null;
                }
                total = (total || 0) + (still_to_read(folder, fresh, unread_view) || 0);
            });
            return {
                person: person,
                folders: folders,
                stale: folders.filter(function (folder) { return folder.stale; }).map(function (folder) { return folder.id; }),
                still_to_read: total,
                last_read: person.last_read || null
            };
        });
    }

    // Who last read a folder, as the viewer names them: "you", their username as the answer gives it, which it
    // fills in for someone who has left the team too, or "a former teammate" for an account since deleted.
    function last_reader(folder, viewer_id) {
        var read = folder.last_read;
        if (!read) return null;
        if (read.user_id === viewer_id) return gettext('you');
        return read.username || gettext('a former teammate');
    }

    // How long ago, short enough for a grid column: "just now", "14 min", "3 hours", "9 days".
    function short_ago(seconds_ago) {
        seconds_ago = Math.max(0, seconds_ago || 0);
        if (seconds_ago < 60) return gettext('just now');
        if (seconds_ago < 60 * 60) {
            var minutes = Math.floor(seconds_ago / 60);
            return interpolate(ngettext('%(count)s min', '%(count)s min', minutes), { count: minutes }, true);
        }
        if (seconds_ago < DAY_SECONDS) {
            var hours = Math.floor(seconds_ago / 60 / 60);
            return interpolate(ngettext('%(count)s hour', '%(count)s hours', hours), { count: hours }, true);
        }
        var days = Math.floor(seconds_ago / DAY_SECONDS);
        return interpolate(ngettext('%(count)s day', '%(count)s days', days), { count: days }, true);
    }

    // Coverage as it is after one of the viewer's own assignments to a folder, from the folder listing the assignment
    // answers with (apps/team/views.py folder_assignees), without asking for Coverage again: the folder's assignees,
    // whether it has nobody assigned while it holds sites of its own, and each teammate's folders. Assigning moves no
    // count, no last read and no stale flag. The folder is looked up by id, since a manager's listing holds folders
    // Coverage leaves out, and only that folder is taken from the answer, since answers to assignments of other
    // folders sent at the same time can come back in either order.
    function after_assign(coverage, listing, folder_id) {
        var folders = coverage.folders.map(function (folder) {
            var listed = folder.id === folder_id && listed_folder(listing, folder.id);
            if (!listed) return folder;
            var copy = {};
            Object.keys(folder).forEach(function (key) { copy[key] = folder[key]; });
            copy.assignees = (listed.assignees || []).slice();
            var own = holds_own_sites(folder);
            if (own === null) own = Array.isArray(listed.sites) && listed.sites.length > 0;
            copy.unassigned = !copy.assignees.length && own;
            return copy;
        });
        var people = coverage.people.map(function (person) {
            var copy = {};
            Object.keys(person).forEach(function (key) { copy[key] = person[key]; });
            copy.assigned = folders.filter(function (folder) {
                return contains(folder.assignees, person.user_id);
            }).map(function (folder) { return folder.id; });
            return copy;
        });
        var result = {};
        Object.keys(coverage).forEach(function (key) { result[key] = coverage[key]; });
        result.folders = folders;
        result.people = people;
        return result;
    }

    // What a member reads in place of the days control: "After 7 days, set by maya and devon", the owner and
    // managers being who can change it (stale_days_editors).
    function stale_days_text(coverage, language) {
        var days = coverage.stale_days;
        return {
            value: interpolate(ngettext('After %(days)s day', 'After %(days)s days', days), { days: days }, true),
            detail: interpolate(gettext('Set by %(names)s'), { names: names(coverage, coverage.stale_days_editors, null, language) }, true)
        };
    }

    // The numbers of days offered, with the team's own when staff or another app set one that isn't among them.
    function stale_choices(current) {
        var choices = STALE_CHOICES.slice();
        if (current && !contains(choices, current)) choices.push(current);
        return choices.sort(function (a, b) { return a - b; });
    }

    // Where the grid scrolls when its arrows move it a page of folders: to the column PAGE_FOLDERS columns along,
    // kept within what it can scroll.
    function page_scroll(scroll_left, direction, column_width, max_scroll) {
        if (!column_width) return scroll_left;
        var column = Math.round(scroll_left / column_width) + direction * PAGE_FOLDERS;
        return Math.max(0, Math.min(max_scroll, column * column_width));
    }

    // How many of the columns that need someone are out of view on each side of the grid, so that side's arrow
    // can say so. flagged holds their column indexes, view_width the width the folder columns show in.
    function flagged_out_of_view(flagged, scroll_left, view_width, column_width) {
        var out = { left: 0, right: 0 };
        (flagged || []).forEach(function (index) {
            var start = index * column_width;
            var end = start + column_width;
            if (end <= scroll_left + 2) out.left += 1;
            else if (start >= scroll_left + view_width - 2) out.right += 1;
        });
        return out;
    }

    // The lines of the key under the grid and the list: each read mode the drawn folders use, once, in the order they
    // first appear, and whether the grid shows that mode's reading. A folder shows what is still to read and who read
    // it last only when the server says so (shows_reading, apps/team/coverage.py coverage_shows), so a mode whose
    // folders don't is keyed as showing only who is assigned.
    function legend(columns) {
        var lines = [];
        var by_mode = {};
        (columns || []).forEach(function (folder) {
            var mode = folder.read_mode || 'shared';
            if (!by_mode[mode]) {
                by_mode[mode] = { mode: mode, shows_reading: false };
                lines.push(by_mode[mode]);
            }
            if (folder.shows_reading) by_mode[mode].shows_reading = true;
        });
        return lines;
    }

    // The layout the person last chose, kept in their own preferences (team_coverage_layout, team_coverage_list):
    // the grid unless they picked the list, and the list by folder unless they picked by person.
    function layout(preferences) {
        preferences = preferences || {};
        return {
            layout: preferences.team_coverage_layout == 'list' ? 'list' : 'grid',
            view: preferences.team_coverage_list == 'person' ? 'person' : 'folder'
        };
    }

    return {
        STALE_CHOICES: STALE_CHOICES,
        PAGE_FOLDERS: PAGE_FOLDERS,
        folder_by_id: folder_by_id,
        listed_folder: listed_folder,
        person_by_id: person_by_id,
        subtree_ids: subtree_ids,
        columns: columns,
        audience: audience,
        gets: gets,
        controls: controls,
        cell: cell,
        assign_list: assign_list,
        days_between: days_between,
        needs: needs,
        names: names,
        need_sentences: need_sentences,
        callout_title: callout_title,
        all_clear: all_clear,
        unread_total: unread_total,
        fresh_counts: fresh_counts,
        still_to_read: still_to_read,
        person_rows: person_rows,
        last_reader: last_reader,
        short_ago: short_ago,
        after_assign: after_assign,
        stale_days_text: stale_days_text,
        stale_choices: stale_choices,
        page_scroll: page_scroll,
        flagged_out_of_view: flagged_out_of_view,
        legend: legend,
        layout: layout
    };
});
