// team_reorganize.js: the words for a team's reorganization with AI that the Organize sites dialog
// (reader/reader_organizer_ai.js) and the team dialog's Activity (reader/reader_team.js) both say, kept in one place
// so both say the same: the question before an undo, what an undo put back and what it left and why
// (apps/team/reorganize.py, POST /team/undo_reorganize and /reorganize/undo), and the changes an apply made, as the
// Activity entry lists them. Every count is a plural form of its own, and a list of changes is joined the way the
// reader's language joins a list.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_reorganize = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_reorganize.js: the reasons an undo leaves something as it is (left_items in apps/team/reorganize.py).
    var UNDO_LEFT_REASONS = ['not_covered', 'left_team', 'folder_gone', 'site_limit', 'kept_for_teammates', 'would_cycle'];

    // team_reorganize.js: the counts of an apply's result (apps/reorganize/apply.py, the Activity entry's details),
    // in the order the applied screen lists them (reader_organizer_ai.js result_lines).
    var CHANGE_COUNTS = ['moved', 'copied', 'folders_created', 'folders_changed', 'folders_merged', 'folders_removed',
        'muted', 'unsubscribed', 'added', 'icons'];

    function count_of(value) {
        return typeof value == 'number' && value > 0 ? value : 0;
    }

    // team_reorganize.js: what is asked before the team's reorganization is undone, for everyone on `team_name`.
    function undo_question(team_name) {
        return {
            title: interpolate(gettext('Undo this reorganization for everyone on %(team)s?'), { team: team_name || '' }, true),
            text: gettext('The folders and sites it changed go back to how they were before it, also where teammates changed them since.')
        };
    }

    // team_reorganize.js: why an undo left something as it is (a left_items reason), with how many, as a message whose
    // %(count)s the caller fills. null for a reason this doesn't know.
    function undo_left_sentence(reason, count) {
        var sentences = {
            'not_covered': ngettext(
                '%(count)s stayed as it is, since its folder is shared with chosen teammates or read personally or with read receipts now',
                '%(count)s stayed as they are, since their folders are shared with chosen teammates or read personally or with read receipts now', count),
            'left_team': ngettext(
                "%(count)s site wasn't put back, since the team stopped following it or it is gone",
                "%(count)s sites weren't put back, since the team stopped following them or they are gone", count),
            'folder_gone': ngettext(
                "%(count)s wasn't put back, since the folder it was in is gone",
                "%(count)s weren't put back, since the folders they were in are gone", count),
            'site_limit': ngettext(
                '%(count)s site stays muted, since the team has no room to make it active again',
                '%(count)s sites stay muted, since the team has no room to make them active again', count),
            'kept_for_teammates': ngettext(
                '%(count)s folder the reorganization made stays, since it holds what a teammate put there',
                '%(count)s folders the reorganization made stay, since they hold what teammates put there', count),
            'would_cycle': ngettext(
                '%(count)s folder stays where it is, since the folder it was in is inside it now',
                '%(count)s folders stay where they are, since the folders they were in are inside them now', count)
        };
        return sentences[reason] || null;
    }

    // team_reorganize.js: what an undo answered ({put_back, replaced, left, left_items}) as lines of [kind, count,
    // message], the message's %(count)s for the caller to fill and lines with a count of 0 for it to leave out: how
    // much went back, how much of that went back over a teammate's later change, and what was left, one line for
    // each reason, and one for any reason this doesn't know.
    function undo_lines(outcome) {
        outcome = outcome || {};
        var left = {};
        var items = Object.prototype.toString.call(outcome.left_items) == '[object Array]' ? outcome.left_items : [];
        for (var i = 0; i < items.length; i++) {
            var reason = items[i] && items[i].reason;
            left[reason] = (left[reason] || 0) + 1;
        }
        var lines = [
            ['folder', count_of(outcome.put_back), ngettext(
                '%(count)s folder or site went back to how it was',
                '%(count)s folders and sites went back to how they were', count_of(outcome.put_back))],
            ['skipped', count_of(outcome.replaced), ngettext(
                '%(count)s of them went back over a change a teammate made since',
                '%(count)s of them went back over changes teammates made since', count_of(outcome.replaced))]
        ];
        var known = 0;
        for (var j = 0; j < UNDO_LEFT_REASONS.length; j++) {
            var count = left[UNDO_LEFT_REASONS[j]] || 0;
            known += count;
            lines.push(['skipped', count, undo_left_sentence(UNDO_LEFT_REASONS[j], count)]);
        }
        var other = Math.max(0, count_of(outcome.left) - known);
        lines.push(['skipped', other, ngettext(
            "%(count)s change couldn't be undone",
            "%(count)s changes couldn't be undone", other)]);
        return lines;
    }

    // team_reorganize.js: a folder an undo brought back under a numbered title, since its old one is taken now
    // (`renamed` in the undo's answer), as a message whose %(title)s the caller fills.
    function renamed_sentence() {
        return gettext('A folder came back as “%(title)s”, since its old name is taken now.');
    }

    // team_reorganize.js: an apply's counts as phrases, one for each count that isn't 0, in the applied screen's order,
    // for the Activity entry that lists them.
    function change_phrases(counts) {
        counts = counts || {};
        var phrases = {
            moved: function (n) { return ngettext('%(count)s site moved', '%(count)s sites moved', n); },
            copied: function (n) { return ngettext('%(count)s site added to a second folder', '%(count)s sites added to a second folder', n); },
            folders_created: function (n) { return ngettext('%(count)s folder added', '%(count)s folders added', n); },
            folders_changed: function (n) { return ngettext('%(count)s folder renamed or moved', '%(count)s folders renamed or moved', n); },
            folders_merged: function (n) { return ngettext('%(count)s folder merged into another', '%(count)s folders merged into others', n); },
            folders_removed: function (n) { return ngettext('%(count)s empty folder removed', '%(count)s empty folders removed', n); },
            muted: function (n) { return ngettext('%(count)s dead site muted', '%(count)s dead sites muted', n); },
            unsubscribed: function (n) { return ngettext('%(count)s dead site no longer followed', '%(count)s dead sites no longer followed', n); },
            added: function (n) { return ngettext('%(count)s new site followed', '%(count)s new sites followed', n); },
            icons: function (n) { return ngettext('%(count)s new folder icon', '%(count)s new folder icons', n); }
        };
        var out = [];
        for (var i = 0; i < CHANGE_COUNTS.length; i++) {
            var n = count_of(counts[CHANGE_COUNTS[i]]);
            if (n) out.push(interpolate(phrases[CHANGE_COUNTS[i]](n), { count: n }, true));
        }
        return out;
    }

    // team_reorganize.js: phrases joined as the reader's language lists units, "14 sites moved, 3 folders added".
    function list_changes(phrases, language) {
        if (typeof Intl !== 'undefined' && Intl.ListFormat) {
            return new Intl.ListFormat(language || 'en', { type: 'unit' }).format(phrases);
        }
        return phrases.join(', ');
    }

    return {
        UNDO_LEFT_REASONS: UNDO_LEFT_REASONS,
        CHANGE_COUNTS: CHANGE_COUNTS,
        undo_question: undo_question,
        undo_left_sentence: undo_left_sentence,
        undo_lines: undo_lines,
        renamed_sentence: renamed_sentence,
        change_phrases: change_phrases,
        list_changes: list_changes
    };
});
