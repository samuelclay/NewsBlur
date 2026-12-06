// relevance_why.js: the rules of "Why it's here" (views/relevance_why_popover.js), the popover that says why a story
// sits in its group of the relevance order. It opens from "Why it's here" in a story's menu (reader.js
// make_manage_menu), the row's and the open story's alike, and asks GET /relevance/why once (apps/relevance/why.py
// explain), which scores the story now with the profile that ranks its site for the person: their own, or their
// team's for a team site.
//
// The server gives reasons as data and these rules write each one's sentence in the reader's language: a press on
// the story, the training that decided it, a press on a similar story that moved it, the stories it is similar to,
// the site's reading habits, an interest it matches, a story not yet ready to compare, one AI matching hasn't checked
// against the interests yet, and nothing to go on, each kind as the answer carries it. A reason of a kind not known
// here is
// left out, so a newer server never breaks the popover. They also decide who gets the menu item, what the line under
// the group's name says (whose taste ranked it), where the link to "What relevance has learned" opens, and what a
// refusal says. They are kept free of the DOM so node/tests/relevance_why.test.js can check them. A sentence is a
// message with named placeholders and the values that fill them (values), so names, titles and trained words can
// be drawn bold or as the trainer's pill inside one translatable sentence (reader_utils.js interpolate_nodes); its
// text is the same sentence written out, for tests and for tips.
//
// Relevance comes with Premium Archive and up (common/relevance_press.js has_plan): an account without it gets no
// menu item, so nothing here runs for it.
(function (root, factory) {
    var api = factory(root);

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.relevance_why = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (root) {
    var TEAM = 'team';
    var PERSONAL = 'personal';
    // relevance_why.js: the separator between the facts of a site's habits, as the rows of the learned dialog join
    // their parts (reader/reader_relevance.js make_row_meta).
    var FACTS_SEPARATOR = ' · ';

    // relevance_why.js: the order rules (common/relevance_order.js: which lists take relevance, the groups' names)
    // live beside this file; the page loads them first and node loads them by path.
    function order_rules() {
        if (root.NEWSBLUR && root.NEWSBLUR.relevance_order) return root.NEWSBLUR.relevance_order;
        return typeof require === 'function' ? require('./relevance_order.js') : null;
    }

    function press_rules() {
        if (root.NEWSBLUR && root.NEWSBLUR.relevance_press) return root.NEWSBLUR.relevance_press;
        return typeof require === 'function' ? require('./relevance_press.js') : null;
    }

    // relevance_why.js: whether a story's menu offers "Why it's here": for an account with relevance, on a story of a
    // list that takes relevance, whatever order the list is in, by the test the order control offers Relevance with
    // (common/relevance_order.js offers_relevance). reader is NEWSBLUR.reader: its active_feed names the open list
    // and its flags say what kind of list it is.
    function offers_why(globals, reader, story_hash) {
        var press = press_rules();
        var order = order_rules();
        if (!press || !order || !press.has_plan(globals) || !story_hash || !reader) return false;
        return order.offers_relevance(reader.active_feed, reader.flags || {}, false);
    }

    // relevance_why.js: what the one request of an opening asks (apps/relevance/views.py why).
    function request(story_hash) {
        return { story_hash: story_hash };
    }

    function format_count(count, language) {
        return Number(count || 0).toLocaleString((language || 'en') + '-u-nu-latn');
    }

    // relevance_why.js: a message's placeholders filled from its values, each value its text or, for a value that
    // is itself a message, that message written out. The popover draws the same values as nodes.
    function written(message, values) {
        return String(message).replace(/%\(([a-z_]+)\)s/g, function (match, name) {
            var value = values && values[name];
            if (value === undefined || value === null) return match;
            if (value.message) return written(value.message, value.values);
            return String(value.text);
        });
    }

    function sentence(message, values) {
        values = values || {};
        return { message: message, values: values, text: written(message, values) };
    }

    // relevance_why.js: the group a tier names, with its Signal bars filled by rank (four for Highly relevant, none
    // for Not at all relevant), as the group headers draw it (views/relevance_groups_view.js).
    function tier_info(tier) {
        var order = order_rules();
        var value = order && order.TIERS.indexOf(tier) >= 0 ? tier : 0;
        return { tier: value, level: value + 2, label: order ? order.tier_label(value) : '' };
    }

    // relevance_why.js: whose taste ranked the story, from the answer's ranked_by: the team's for a team site, with
    // the team's name beside it, or the person's own.
    function taste(ranked_by) {
        var team = !!(ranked_by && ranked_by.scope == TEAM);
        return {
            team: team,
            text: team ? gettext("Ranked by your team's taste") : gettext('Ranked by your taste'),
            team_name: team && ranked_by.team_name ? ranked_by.team_name : null
        };
    }

    // relevance_why.js: the link to "What relevance has learned", opening on the profile that ranked the story.
    function learned_link(ranked_by) {
        var team = !!(ranked_by && ranked_by.scope == TEAM);
        return {
            scope: team ? TEAM : PERSONAL,
            text: team ? gettext("What the team's relevance has learned") : gettext('What relevance has learned')
        };
    }

    // relevance_why.js: who made a press, from the viewer's side: "you", a teammate by username, or a teammate whose
    // account is gone. A press on the person's own profile is always theirs.
    function presser(user_id, username, viewer_id, team) {
        if (!team || user_id === undefined || user_id === null || user_id == viewer_id) return { who: 'you' };
        if (!username) return { who: 'former' };
        return { who: 'teammate', username: username };
    }

    function choice_value(value) {
        return { text: value > 0 ? gettext('More like this') : gettext('Less like this'), strong: true };
    }

    // ==========
    // = Press  =
    // ==========

    function press_line(reason, viewer_id, team) {
        var by = presser(reason.user_id, reason.username, viewer_id, team);
        var values = { choice: choice_value(reason.value) };
        var line;
        if (by.who == 'you') {
            line = sentence(gettext('You said %(choice)s on this story.'), values);
        } else if (by.who == 'former') {
            line = sentence(gettext('A former teammate said %(choice)s on this story.'), values);
        } else {
            values.username = { text: by.username, strong: true };
            line = sentence(gettext('%(username)s said %(choice)s on this story.'), values);
        }
        line.icon = reason.value > 0 ? 'more' : 'less';
        return line;
    }

    // ============
    // = Training =
    // ============

    // relevance_why.js: what was trained, as a noun phrase with the trained value (apps/relevance/why.py
    // TRAINED_KINDS): a title, author, text or address may be a pattern, and an AI filter is named by its words.
    function trained_what(reason, mark) {
        var value = { text: reason.value, trained: mark };
        var regex = !!reason.regex;
        var message;
        if (reason.trained == 'title') message = regex ? gettext('the title pattern %(value)s') : gettext('the title phrase %(value)s');
        else if (reason.trained == 'author') message = regex ? gettext('the author pattern %(value)s') : gettext('the author %(value)s');
        else if (reason.trained == 'tag') message = gettext('the tag %(value)s');
        else if (reason.trained == 'text') message = regex ? gettext('the text pattern %(value)s') : gettext('the text phrase %(value)s');
        else if (reason.trained == 'url') message = regex ? gettext('the address pattern %(value)s') : gettext('the address %(value)s');
        else if (reason.trained == 'ai_filter') message = gettext('the AI filter %(value)s');
        else message = gettext('the rule %(value)s');
        return { message: message, values: { value: value } };
    }

    // relevance_why.js: one reason a rule of the story's own training gives. Its sign is like, dislike or hide (the
    // trainer's Hide). A rule kept on a team folder the person doesn't see has no value and is named only as the
    // team's training on a folder. A story that training would hide sits in the bottom group instead (the owner's
    // decision), which the reason says. Training a press overruled (decided false) says the press decides, and the
    // first such reason offers Edit training, which opens the trainer on the story.
    function training_line(reason, team) {
        var sign = reason.sign == 'like' ? 'like' : reason.sign == 'hide' ? 'hide' : 'dislike';
        var hidden_folder = team && (reason.value === null || reason.value === undefined) && reason.scope == 'folder';
        var line;
        if (hidden_folder) {
            line = sentence(sign == 'like' ? gettext("The team's training on a folder likes this story.") :
                sign == 'hide' ? gettext("The team's training on a folder hides this story.") :
                    gettext("The team's training on a folder dislikes this story."));
        } else {
            var what = reason.value === null || reason.value === undefined ? { text: gettext('this story') } :
                trained_what(reason, sign == 'like' ? 'like' : 'dislike');
            var message;
            if (team) {
                message = sign == 'like' ? gettext("The team's training likes %(what)s.") :
                    sign == 'hide' ? gettext("The team's training hides %(what)s.") : gettext("The team's training dislikes %(what)s.");
            } else {
                message = sign == 'like' ? gettext('Your training likes %(what)s.') :
                    sign == 'hide' ? gettext('Your training hides %(what)s.') : gettext('Your training dislikes %(what)s.');
            }
            line = sentence(message, { what: what });
        }
        line.icon = sign == 'like' ? 'thumb-up' : 'thumb-down';
        line.tone = sign == 'like' ? 'like' : 'dislike';
        if (reason.decided === false) {
            line.note = gettext('The press decides where this story sits, over this training.');
            line.overruled = true;
        } else if (sign != 'like') {
            line.note = team ? gettext("Stories the team's training would hide sit here instead, so you can still see them.") :
                gettext('Stories your training would hide sit here instead, so you can still see them.');
        }
        return line;
    }

    // ===========
    // = Similar =
    // ===========

    // relevance_why.js: what made a story one of the profile's examples, and who, for a press on the team's.
    function example_source(example, viewer_id, team) {
        var kind = example.example;
        if (kind == 'more' || kind == 'less') {
            var by = presser(example.user_id, example.username, viewer_id, team);
            return { kind: kind, who: by.who, username: by.username || null };
        }
        return { kind: kind, who: null, username: null };
    }

    function same_source(a, b) {
        return a.kind == b.kind && a.who == b.who && a.username == b.username;
    }

    // relevance_why.js: the tag an example carries when the examples of one reason are of different kinds.
    function example_tag(source) {
        if (source.kind == 'more' || source.kind == 'less') {
            var more = source.kind == 'more';
            if (source.who == 'you') return more ? gettext('You said More like this') : gettext('You said Less like this');
            if (source.who == 'former') return more ? gettext('A former teammate said More like this') : gettext('A former teammate said Less like this');
            return interpolate(more ? gettext('%(username)s said More like this') : gettext('%(username)s said Less like this'),
                { username: source.username }, true);
        }
        if (source.kind == 'save') return gettext('Saved');
        if (source.kind == 'share') return gettext('Shared');
        if (source.kind == 'read') return gettext('Read');
        if (source.kind == 'open') return gettext('Opened');
        if (source.kind == 'trained') return gettext('Trained');
        return null;
    }

    // relevance_why.js: the sentence over a reason's examples when they are all of one kind and, for presses, by one
    // person, as native plurals of how many there are. Each plural is an ngettext call with both messages written at
    // the call, which is what the extractor reads (localization/manage.py). Returns null for a kind not known here.
    function source_heading(source, sign, count, team) {
        var message;
        if (source.kind == 'more' || source.kind == 'less') {
            var more = source.kind == 'more';
            if (source.who == 'you') {
                message = more ? ngettext('Similar to a story you said More like this on:', 'Similar to stories you said More like this on:', count) :
                    ngettext('Similar to a story you said Less like this on:', 'Similar to stories you said Less like this on:', count);
            } else if (source.who == 'former') {
                message = more ? ngettext('A former teammate said More like this on a similar story:', 'A former teammate said More like this on similar stories:', count) :
                    ngettext('A former teammate said Less like this on a similar story:', 'A former teammate said Less like this on similar stories:', count);
            } else {
                message = more ? ngettext('%(username)s said More like this on a similar story:', '%(username)s said More like this on similar stories:', count) :
                    ngettext('%(username)s said Less like this on a similar story:', '%(username)s said Less like this on similar stories:', count);
                return sentence(message, { username: { text: source.username, strong: true } });
            }
        } else if (source.kind == 'save') {
            message = team ? ngettext('Similar to a story the team saved:', 'Similar to stories the team saved:', count) :
                ngettext('Similar to a story you saved:', 'Similar to stories you saved:', count);
        } else if (source.kind == 'share') {
            message = team ? ngettext('Similar to a story the team shared:', 'Similar to stories the team shared:', count) :
                ngettext('Similar to a story you shared:', 'Similar to stories you shared:', count);
        } else if (source.kind == 'read') {
            message = team ? ngettext('Similar to a story the team read:', 'Similar to stories the team read:', count) :
                ngettext('Similar to a story you read:', 'Similar to stories you read:', count);
        } else if (source.kind == 'open') {
            message = team ? ngettext('Similar to a story the team opened:', 'Similar to stories the team opened:', count) :
                ngettext('Similar to a story you opened:', 'Similar to stories you opened:', count);
        } else if (source.kind == 'trained') {
            if (sign > 0) {
                message = team ? ngettext("Similar to a story the team's training likes:", "Similar to stories the team's training likes:", count) :
                    ngettext('Similar to a story your training likes:', 'Similar to stories your training likes:', count);
            } else {
                message = team ? ngettext("Similar to a story the team's training dislikes:", "Similar to stories the team's training dislikes:", count) :
                    ngettext('Similar to a story your training dislikes:', 'Similar to stories your training dislikes:', count);
            }
        } else {
            return null;
        }
        return sentence(message);
    }

    var SOURCE_ICONS = { more: 'more', less: 'less', save: 'bookmark', share: 'bookmark', read: 'book', open: 'book' };

    // relevance_why.js: a site's name to draw, from the sites the answer gives (feeds), or the reader's own feed list.
    function site_title(feeds, feed_id, title_of) {
        var feed = feeds && (feeds[feed_id] || feeds[String(feed_id)]);
        var title = (feed && feed.feed_title) || (title_of && title_of(feed_id)) || '';
        return title;
    }

    // relevance_why.js: the story is like stories the profile learned to want (sign 1) or not to want (-1), named by
    // up to three of the nearest (apps/relevance/why.py WHY_EXAMPLES). When they all came from one kind of signal, by
    // one person for presses, the sentence says which: "Similar to stories you saved", "devon said More like this on
    // a similar story". Otherwise it says which way and each example says what it was. Teammates are named only for
    // their presses, the viewer is "you", and an expired example is marked as no longer in the person's feeds.
    function similar_line(reason, viewer_id, team, feeds, title_of) {
        var examples = reason.examples || [];
        var sign = reason.sign < 0 ? -1 : 1;
        var sources = [];
        for (var i = 0; i < examples.length; i++) sources.push(example_source(examples[i], viewer_id, team));
        var one = sources.length && sources.every(function (source) { return same_source(source, sources[0]); });
        var line = one ? source_heading(sources[0], sign, sources.length, team) : null;
        var tagged = !line;
        if (!examples.length) {
            line = sentence(sign > 0 ? (team ? gettext('Similar to what the team wants more of.') : gettext('Similar to what you want more of.')) :
                (team ? gettext('Similar to what the team wants less of.') : gettext('Similar to what you want less of.')));
        } else if (!line) {
            line = sentence(sign > 0 ? (team ? gettext('Similar to stories the team wants more of:') : gettext('Similar to stories you want more of:')) :
                (team ? gettext('Similar to stories the team wants less of:') : gettext('Similar to stories you want less of:')));
        }
        line.icon = (one && SOURCE_ICONS[sources[0].kind]) || (sign > 0 ? 'more' : 'less');
        line.examples = example_rows(examples, tagged ? sources : null, feeds, title_of);
        return line;
    }

    // relevance_why.js: the stories a reason names, each with its title, a link to it, its site, whether it is no
    // longer in the person's feeds and, given sources, the tag saying what each one was.
    function example_rows(examples, sources, feeds, title_of) {
        var rows = [];
        for (var e = 0; e < examples.length; e++) {
            var example = examples[e];
            var feed_id = example.story_feed_id || parseInt(String(example.story_hash).split(':')[0], 10);
            rows.push({
                story_hash: example.story_hash,
                feed_id: feed_id,
                title: example.story_title || '',
                link: /^https?:\/\//i.test(example.story_permalink || '') ? example.story_permalink : null,
                site_title: site_title(feeds, feed_id, title_of),
                expired: !!example.expired,
                tag: sources ? example_tag(sources[e]) : null
            });
        }
        return rows;
    }

    // ===================
    // = A press moved it =
    // ===================

    // relevance_why.js: the story moved because someone pressed More like this or Less like this on a story similar
    // to it in a list in relevance order, before relevance learned the press (apps/relevance/why.py
    // _pressed_similar): up for More and down for Less, as the reason's sign says. It names who pressed, the viewer as
    // "you", and the pressed stories (at most three, strongest first), linked as similar stories are; pressed by
    // different people, each one is tagged with who. A press on a team site in a folder the viewer doesn't see is
    // never named, so a team's reason may name none.
    function pressed_similar_line(reason, viewer_id, team, feeds, title_of) {
        var examples = reason.examples || [];
        var up = reason.sign >= 0;
        var sources = [];
        for (var i = 0; i < examples.length; i++) sources.push(example_source(examples[i], viewer_id, team));
        var one = sources.length && sources.every(function (source) { return same_source(source, sources[0]); });
        var count = examples.length;
        var line;
        if (!count) {
            line = sentence(team ?
                (up ? gettext('Moved up because a press on a similar story taught your team.') :
                    gettext('Moved down because a press on a similar story taught your team.')) :
                (up ? gettext('Moved up because of a press on a similar story.') :
                    gettext('Moved down because of a press on a similar story.')));
        } else if (one && sources[0].who == 'you') {
            line = sentence(up ?
                ngettext('Moved up because you pressed More like this on a similar story:',
                    'Moved up because you pressed More like this on similar stories:', count) :
                ngettext('Moved down because you pressed Less like this on a similar story:',
                    'Moved down because you pressed Less like this on similar stories:', count));
        } else if (one && sources[0].who == 'former') {
            line = sentence(up ?
                ngettext('Moved up because a former teammate pressed More like this on a similar story:',
                    'Moved up because a former teammate pressed More like this on similar stories:', count) :
                ngettext('Moved down because a former teammate pressed Less like this on a similar story:',
                    'Moved down because a former teammate pressed Less like this on similar stories:', count));
        } else if (one) {
            line = sentence(up ?
                ngettext('Moved up because %(username)s pressed More like this on a similar story:',
                    'Moved up because %(username)s pressed More like this on similar stories:', count) :
                ngettext('Moved down because %(username)s pressed Less like this on a similar story:',
                    'Moved down because %(username)s pressed Less like this on similar stories:', count),
            { username: { text: sources[0].username, strong: true } });
        } else {
            line = sentence(up ? gettext('Moved up because of presses on similar stories:') :
                gettext('Moved down because of presses on similar stories:'));
        }
        line.icon = up ? 'more' : 'less';
        line.examples = example_rows(examples, one ? null : sources, feeds, title_of);
        return line;
    }

    // ==========
    // = Sites  =
    // ==========

    // relevance_why.js: the habits behind a site's affinity, as short facts in the reader's language, the same for
    // the person's own profile and the team's, which speaks only in the team's totals (apps/relevance/habits.py
    // site_facts): how much of its recent stories were read, as a share once there are enough of them to count
    // (measured) and as a count before; how many were read for a while, saved and shared; and the site's own
    // training. Shared by the Sites tab of the learned dialog (common/relevance_learned.js site_rows).
    function site_facts(facts, language) {
        var parts = [];
        var locale = (language || 'en') + '-u-nu-latn';
        var stories = facts.stories || 0;
        var read = facts.read || 0;
        if (stories && facts.measured) {
            var percent = new Intl.NumberFormat(locale, { style: 'percent', maximumFractionDigits: 0 }).format(read / stories);
            parts.push(interpolate(gettext('Read %(percent)s of its stories'), { percent: percent }, true));
        } else if (stories) {
            parts.push(interpolate(ngettext('Read %(read)s of its %(count)s story', 'Read %(read)s of its %(count)s stories', stories),
                { read: format_count(read, language), count: format_count(stories, language) }, true));
        }
        if (facts.long_reads) {
            parts.push(interpolate(ngettext('Read %(count)s for a while', 'Read %(count)s for a while', facts.long_reads),
                { count: format_count(facts.long_reads, language) }, true));
        }
        if (facts.saves) {
            parts.push(interpolate(ngettext('Saved %(count)s story', 'Saved %(count)s stories', facts.saves),
                { count: format_count(facts.saves, language) }, true));
        }
        if (facts.shares) {
            parts.push(interpolate(ngettext('Shared %(count)s story', 'Shared %(count)s stories', facts.shares),
                { count: format_count(facts.shares, language) }, true));
        }
        if (facts.trained > 0) parts.push(gettext('Site trained as a like'));
        if (facts.trained < 0) parts.push(gettext('Site trained as a dislike'));
        return parts.join(FACTS_SEPARATOR);
    }

    // relevance_why.js: the site's reading habits moved the story: up when the person, or the team, reads most of its
    // stories, down when they read few. When the share read isn't what moved it (too few stories to measure, or
    // saves, long reads or the site's training did), the sentence says only which way the habits rank the site. The
    // facts behind it follow.
    function site_line(reason, team, feeds, title_of, language) {
        var up = (reason.direction || (reason.affinity > 0 ? 1 : -1)) > 0;
        var stories = reason.stories || 0;
        var most = reason.measured && stories && reason.read * 2 >= stories;
        var few = reason.measured && stories && reason.read * 2 < stories;
        var values = { site: { text: site_title(feeds, reason.feed_id, title_of) || gettext('this site'), strong: true } };
        var message;
        if (up && most) {
            message = team ? gettext('The team reads most stories from %(site)s.') : gettext('You read most stories from %(site)s.');
        } else if (!up && few) {
            message = team ? gettext('The team reads few stories from %(site)s.') : gettext('You read few stories from %(site)s.');
        } else if (up) {
            message = team ? gettext("The team's habits rank %(site)s up.") : gettext('Your habits rank %(site)s up.');
        } else {
            message = team ? gettext("The team's habits rank %(site)s down.") : gettext('Your habits rank %(site)s down.');
        }
        var line = sentence(message, values);
        line.icon = 'book';
        line.facts = site_facts(reason, language) || null;
        return line;
    }

    // ==============
    // = Interests  =
    // ==============

    // relevance_why.js: the story matches one of the profile's interests, as AI matching answered (apps/relevance/
    // why.py _interest_reasons), one line for each, the heaviest first as the server lists them: More names the
    // interest and Less says it is wanted less of, with its description under it. On the team's profile a learned
    // interest the person doesn't see has no label (apps/relevance/interests.py visible), and is named only as the
    // team's interest learned on a folder, as hidden folder training is (training_line).
    function interest_line(reason, team) {
        var more = reason.direction >= 0;
        var hidden = reason.label === null || reason.label === undefined;
        var line;
        if (hidden) {
            line = sentence(team ? (more ? gettext("It matches an interest the team learned on a folder.") :
                gettext("It matches something the team wants less of, learned on a folder.")) :
                (more ? gettext('It matches one of your interests.') : gettext('It matches something you want less of.')));
        } else {
            var values = { label: { text: reason.label, strong: true } };
            line = sentence(team ? (more ? gettext("It matches the team's interest in %(label)s.") : gettext('It matches %(label)s, which the team wants less of.')) :
                (more ? gettext('It matches your interest in %(label)s.') : gettext('It matches %(label)s, which you want less of.')), values);
            line.facts = reason.description || null;
        }
        line.icon = more ? 'more' : 'less';
        line.hidden = hidden;
        return line;
    }

    // relevance_why.js: the link from the first interest the person sees to the Interests tab of "What relevance has
    // learned", on the profile that ranked the story.
    function interests_link(team) {
        return { scope: team ? TEAM : PERSONAL, text: team ? gettext("Edit the team's interests") : gettext('Edit your interests') };
    }

    // relevance_why.js: AI matching hasn't checked the story against the profile's interests yet, and what it finds
    // may still move the story (apps/relevance/why.py KIND_INTERESTS_UNASKED).
    function interests_unasked_line(team) {
        var line = sentence(team ? gettext("AI matching hasn't checked this story against the team's interests yet, so it may still move.") :
            gettext("AI matching hasn't checked this story against your interests yet, so it may still move."));
        line.icon = 'waiting';
        return line;
    }

    // ======================
    // = Waiting, nothing   =
    // ======================

    function waiting_line() {
        var line = sentence(gettext("This story isn't ready to compare with what relevance learned yet."));
        line.icon = 'waiting';
        return line;
    }

    // relevance_why.js: nothing moved the story out of Neutral, one sentence for each cause the server gives
    // (apps/relevance/why.py _nothing_cause), and the plainest of them for a cause not known here.
    function nothing_line(reason, team) {
        var message;
        if (reason.cause == 'nothing_learned') {
            message = team ? gettext("Nothing to go on yet. Press More like this or Less like this on a few team stories and they'll start to sort.") :
                gettext("Nothing to go on yet. Press More like this or Less like this on a few stories and they'll start to sort.");
        } else if (reason.cause == 'no_embedding') {
            message = gettext("This story can't be compared with what relevance learned, and its site has no reading habits yet.");
        } else if (reason.cause == 'no_habits') {
            message = team ? gettext("Relevance hasn't learned enough from the team's reading to compare stories, and this site has no reading habits yet.") :
                gettext("Relevance hasn't learned enough from your reading to compare stories, and this site has no reading habits yet.");
        } else if (reason.cause == 'no_interest_match') {
            message = team ? gettext("It matches none of the team's interests, and nothing else is strong enough to move it.") :
                gettext('It matches none of your interests, and nothing else is strong enough to move it.');
        } else {
            message = gettext('Nothing points either way strongly enough to move it.');
        }
        var line = sentence(message);
        line.icon = 'neutral';
        return line;
    }

    // relevance_why.js: one sentence for each reason, in the server's order, the one that decided the story first. A
    // reason of a kind not known here is left out. viewer_id is the person's own id, title_of finds a site's name in
    // the reader's feed list when the answer doesn't give one. The first training a press overruled offers Edit
    // training, and the first interest the person sees offers the link to the Interests tab (interests_link).
    function reason_lines(answer, viewer_id, title_of, language) {
        var team = !!(answer.ranked_by && answer.ranked_by.scope == TEAM);
        var reasons = answer.reasons || [];
        var lines = [];
        var offered = false;
        var linked = false;
        for (var i = 0; i < reasons.length; i++) {
            var reason = reasons[i] || {};
            var line = null;
            if (reason.kind == 'press') line = press_line(reason, viewer_id, team);
            else if (reason.kind == 'training') line = training_line(reason, team);
            else if (reason.kind == 'similar') line = similar_line(reason, viewer_id, team, answer.feeds, title_of);
            else if (reason.kind == 'pressed_similar') line = pressed_similar_line(reason, viewer_id, team, answer.feeds, title_of);
            else if (reason.kind == 'site') line = site_line(reason, team, answer.feeds, title_of, language);
            else if (reason.kind == 'interest') line = interest_line(reason, team);
            else if (reason.kind == 'waiting') line = waiting_line();
            else if (reason.kind == 'interests_unasked') line = interests_unasked_line(team);
            else if (reason.kind == 'nothing') line = nothing_line(reason, team);
            if (!line) continue;
            line.kind = reason.kind;
            line.edit_training = !!(line.overruled && !offered);
            if (line.edit_training) offered = true;
            line.interests_link = reason.kind == 'interest' && !line.hidden && !linked ? interests_link(team) : null;
            if (line.interests_link) linked = true;
            lines.push(line);
        }
        return lines;
    }

    // relevance_why.js: everything the popover draws from an answer: the group, whose taste ranked the story, the
    // reasons and the link to the learned dialog.
    function explained(answer, viewer_id, title_of, language) {
        return {
            story_hash: answer.story_hash,
            feed_id: answer.story_feed_id,
            tier: tier_info(answer.tier),
            taste: taste(answer.ranked_by),
            lines: reason_lines(answer, viewer_id, title_of, language),
            learned: learned_link(answer.ranked_by)
        };
    }

    // relevance_why.js: which side of what it was opened from the note goes when it can't sit beside it, and how tall
    // it may be there (views/relevance_why_popover.js place). Below when it fits below, above when it fits only above,
    // and when it fits neither, the side with more room, where it is held to that room and scrolls inside. The rooms
    // are the window's pixels between the row and the window's edge, less the gap and margin; a row partly out of
    // the window has none on that side.
    function note_fit(room_above, room_below, height) {
        var above = Math.max(0, room_above || 0);
        var below = Math.max(0, room_below || 0);
        if (height <= below) return { side: 'below', max_height: below };
        if (height <= above) return { side: 'above', max_height: above };
        return below >= above ? { side: 'below', max_height: below } : { side: 'above', max_height: above };
    }

    // relevance_why.js: what the popover says when the server refuses (apps/relevance/views.py LEARNED_MESSAGES and
    // FAILURE_MESSAGES: not_allowed, invalid, not_readable, not_found), which asking again would not change, or when
    // no answer came, which Try again asks again. The server's own message is said when it gives one; each reason has
    // its own sentence here for when it doesn't.
    function refusal(response) {
        if (response && response.code < 0) {
            var known = {
                not_allowed: gettext('Relevance comes with Premium Archive.'),
                invalid: gettext("That story wasn't understood."),
                not_readable: gettext("That story isn't on a site you read."),
                not_found: gettext('That story is no longer available.')
            };
            var text = response.message || known[response.reason] || gettext("Why this story is here couldn't be worked out.");
            return { text: text, retry: false };
        }
        return { text: gettext("Couldn't load why this story is here."), retry: true };
    }

    return {
        TEAM: TEAM,
        PERSONAL: PERSONAL,
        offers_why: offers_why,
        request: request,
        tier_info: tier_info,
        taste: taste,
        learned_link: learned_link,
        reason_lines: reason_lines,
        explained: explained,
        refusal: refusal,
        note_fit: note_fit,
        site_facts: site_facts,
        written: written
    };
});
