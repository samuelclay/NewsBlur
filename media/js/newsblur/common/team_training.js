// team_training.js: what the trainer (reader/reader_classifier.js) and the rule editor's Focus card
// (reader/reader_team.js make_rule_estimate) say about a team's training, from the server's answers: the trainer's
// team, trained_by, focus_rule and focus_places (notifications client contract, section 11) and the estimate's liked
// and liked_rule_count (section 8). Training on a team site or a team folder is the team's: anyone on the team
// changes it, it is kept on the owner's account and it decides Focus and hidden stories for every teammate. Kept free
// of the DOM so node/tests/team_training.test.js can check it. Only a team site, a team rule or the team dialog ever
// asks it anything, so an account on no team runs none of this.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_training = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_training.js: the estimate names at most this many liked rules (apps/team/notify_estimate.py LIKED_NAMED).
    var LIKED_NAMED = 5;

    // The line under a team site's trainer question, which the owner reads too: their training there is the team's.
    function team_line(site_title, team_name) {
        if (!team_name) {
            return interpolate(gettext('Training on %(site)s is your team\'s. Anyone on the team can change it, and it decides Focus and hidden stories for everyone.'),
                { site: site_title }, true);
        }
        return interpolate(gettext('Training on %(site)s is your team\'s. Anyone on %(team)s can change it, and it decides Focus and hidden stories for everyone.'),
            { site: site_title, team: team_name }, true);
    }

    // "All sites" saves the person's own rule, which scores none of the team's sites (the server keeps it that way),
    // so on a team site its caption says whose sites it reaches. Nothing on any other site.
    function all_sites_caption(team_site) {
        return team_site ? gettext('Your own sites, not the team\'s') : null;
    }

    // The natural language classifiers' card on a team site: whose classifiers they are and whose credits they spend.
    function ai_line() {
        return gettext('Natural language classifiers here are the team\'s and spend the team\'s credits.');
    }

    // Who set a team rule, when the answer names someone: "Set by you" for the reader's own. A rule set before names
    // were kept, by someone who has left, or a person without a name, says nothing.
    function set_by(trained_by, viewer_id) {
        if (!trained_by || typeof trained_by.username != 'string' || !trained_by.username) return null;
        if (viewer_id && trained_by.user_id === viewer_id) return gettext('Set by you');
        return interpolate(gettext('Set by %(username)s'), { username: trained_by.username }, true);
    }

    // The line at the top of a team site's trainer while its nearest team rule is a Focus rule (focus_rule).
    function focus_line(focus_rule) {
        if (!focus_rule || !focus_rule.title) return null;
        return interpolate(gettext('Liked training here sends the team\'s notifications: %(place)s sends Focus stories.'),
            { place: focus_rule.title }, true);
    }

    // The places a liked rule's Focus mark names: a site's focus_rule, or a team folder rule's focus_places, each
    // place once.
    function focus_titles(focus_rules) {
        var titles = [];
        (focus_rules || []).forEach(function (focus_rule) {
            if (focus_rule && focus_rule.title && titles.indexOf(focus_rule.title) == -1) titles.push(focus_rule.title);
        });
        return titles;
    }

    // The words of the bell mark on a liked rule that sends a Focus rule's notifications, for hover and screen
    // readers. list joins names in the reader's language.
    function focus_mark(titles, list) {
        if (!titles || !titles.length) return null;
        return interpolate(gettext('Sends notifications for %(places)s'), { places: list(titles) }, true);
    }

    // Only a liked rule puts stories in Focus, so only a liked one carries the mark; never one saved for all sites,
    // which is the person's own and scores no team site.
    function marks_rule(score, scope) {
        return score > 0 && scope != 'global';
    }

    // One liked rule of the estimate, worded by its kind.
    function liked_phrase(rule) {
        var value = { value: rule.value };
        var phrases = rule.is_regex ? {
            title: gettext('the title pattern “%(value)s”'),
            author: gettext('the author pattern “%(value)s”'),
            text: gettext('the text pattern “%(value)s”'),
            url: gettext('the address pattern “%(value)s”')
        } : {
            title: gettext('“%(value)s” in the title'),
            author: gettext('the author %(value)s'),
            tag: gettext('the tag %(value)s'),
            text: gettext('“%(value)s” in the text'),
            url: gettext('“%(value)s” in the address'),
            prompt: gettext('the natural language classifier “%(value)s”'),
            image_prompt: gettext('the natural language image classifier “%(value)s”')
        };
        var phrase = phrases[rule.kind];
        return phrase ? interpolate(phrase, value, true) : null;
    }

    // What the team's training likes where an "Only Focus stories" rule is made, as whole sentences, said before the
    // estimate's limits (common/team_notifications.js estimate_sentences). An "every" answer, and an answer from a
    // server that sends no liked, say nothing here. fmt.list joins names in the reader's language.
    function liked_sentences(answer, trigger, fmt) {
        if (trigger != 'focus' || !answer || !Array.isArray(answer.liked)) return [];
        var phrases = answer.liked.slice(0, LIKED_NAMED).map(liked_phrase).filter(function (phrase) { return !!phrase; });
        if (!phrases.length) {
            if ((answer.liked_sites || []).length) return [];
            return [gettext('The team\'s training likes nothing here yet, so this rule sends nothing until someone trains it.')];
        }
        var more = Math.max(answer.liked_rule_count || 0, answer.liked.length) - phrases.length;
        if (more > 0) {
            return [interpolate(ngettext('Liked here: %(rules)s, and one more.', 'Liked here: %(rules)s, and %(count)s more.', more),
                { rules: fmt.list(phrases), count: more }, true)];
        }
        return [interpolate(gettext('Liked here: %(rules)s.'), { rules: fmt.list(phrases) }, true)];
    }

    // Where "Change the team's training" opens the trainer for a rule editor's place: a site's own trainer, or the
    // trainer's Manage Training filtered to the folder by the title the reader's feed list gives it, as the trainer
    // on a folder is, its add row starting on that folder (reader_classifier.js manage_feed and manage_scope).
    // top_title is the team's top level folder as the feed list names it.
    function training_link(place, top_title) {
        if (!place) return null;
        if (place.kind == 'site') return { feed_id: place.feed_id };
        var folder = place.folder || {};
        var root = folder.parent_id === null;
        var title = root ? top_title : folder.title;
        if (!title) return null;
        var path = root ? [top_title] : [top_title].concat(folder.path || [folder.title]);
        return { manage_feed: 'river:' + title, manage_scope: 'folder:' + path.join(' - ') };
    }

    return {
        LIKED_NAMED: LIKED_NAMED,
        team_line: team_line,
        all_sites_caption: all_sites_caption,
        ai_line: ai_line,
        set_by: set_by,
        focus_line: focus_line,
        focus_titles: focus_titles,
        focus_mark: focus_mark,
        marks_rule: marks_rule,
        liked_phrase: liked_phrase,
        liked_sentences: liked_sentences,
        training_link: training_link
    };
});
