// team_read_status.js: what the reader says about the reading of team sites (apps/team). On a site in a shared team
// folder, a read, an unread and a mark as read by any teammate are everyone's (apps/team/reads.py). These rules decide
// a story row's "Read by" pill and the open story's "Read by" line from the story's team_reads, the sentence at the top
// of a team folder's stories, whether a mark as read asks first and what it says, and what the notice after it and its
// Undo say. They are kept free of the DOM so node/tests/team_read_status.test.js can check them, and each takes a mode
// or a kind, so read receipts and personal folders can be added beside shared ones. An account on no team has no
// team_reads and no team_site_readers, and every rule here then says nothing.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_read_status = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_read_status.js: a bulk read or unread of team sites can be undone for this many days (apps/team/models.py
    // TeamReadUndo), from the notice after it and from the team's Activity tab.
    var UNDO_DAYS = 7;
    // team_read_status.js: the Activity entries of a bulk mark that Undo can take back (apps/team/reads.py
    // UNDOABLE_ACTIONS): whole sites read or unread, and chosen stories read, as a group of a list in relevance order.
    var UNDOABLE_ACTIONS = ['sites_marked_read', 'sites_marked_unread', 'stories_marked_read'];

    // team_read_status.js: names joined the way the reader's language joins a list ("maya and devon"), as
    // views/folder_view.js list_names joins them.
    function list_names(names, language) {
        if (typeof Intl !== 'undefined' && Intl.ListFormat) {
            return new Intl.ListFormat(language || 'en', { type: 'conjunction' }).format(names);
        }
        return names.join(', ');
    }

    function member_of(members, user_id) {
        for (var i = 0; i < (members || []).length; i++) {
            if (members[i].user_id == user_id) return members[i];
        }
        return null;
    }

    // The people who read a story, first reader first, each named as the reader names them: "you" for the viewer,
    // their username as it is, or, for someone the server still lists who has since left the team, the username the
    // story list answer gives for them (former_names, team_former_readers in apps/reader/views.py load_single_feed and
    // load_river_stories__redis, keyed by user id as a string), or "a former teammate" for one it doesn't name, such
    // as a deleted account.
    function readers(team_reads, members, viewer_id, former_names) {
        if (!Array.isArray(team_reads)) return [];
        var list = team_reads.map(function (read, index) {
            var user_id = read[0];
            var member = member_of(members, user_id);
            var former_name = !member && former_names && former_names[String(user_id)];
            var name;
            if (user_id == viewer_id) {
                name = gettext('you');
            } else if (member) {
                name = member.username;
            } else if (former_name) {
                name = former_name;
            } else {
                name = gettext('a former teammate');
            }
            return {
                user_id: user_id, time: read[1], index: index, name: name, member: member,
                viewer: user_id == viewer_id, former: !member && user_id != viewer_id,
                named: !!(member || former_name) || user_id == viewer_id
            };
        });
        list.sort(function (a, b) { return (a.time - b.time) || (a.index - b.index); });
        return list;
    }

    // A story row's pill, or null when there is nothing to say: team_reads absent (not a team story for this viewer)
    // or empty (nobody has read it). One reader is named; several show the first reader and how many more, short
    // enough for a narrow list, and the tip and the open story list them all. A story marked unread again keeps its
    // pill: it says who has seen the story. former_names names readers who have left the team (readers).
    // mode is the site's read mode for the viewer (team_sites): a read receipts site counts its readers instead
    // (receipts_pill), and a personal site says nothing of anyone's reading.
    function pill(team_reads, members, viewer_id, language, former_names, mode, receivers) {
        if (mode == 'personal') return null;
        if (mode == 'receipts') return receipts_pill(team_reads, members, viewer_id, language, receivers);
        var list = readers(team_reads, members, viewer_id, former_names);
        if (!list.length) return null;
        var first = list[0];
        var others = list.length - 1;
        var text = others ?
            interpolate(ngettext('Read by %(name)s and %(count)s other', 'Read by %(name)s and %(count)s others', others),
                { name: first.name, count: others }, true) :
            interpolate(gettext('Read by %(name)s'), { name: first.name }, true);

        var named = list.filter(function (reader) { return reader.named; }).map(function (reader) { return reader.name; });
        var former = list.length - named.length;
        if (former > 1 || (former == 1 && named.length)) {
            named.push(interpolate(ngettext('%(count)s former teammate', '%(count)s former teammates', former),
                { count: former }, true));
        } else if (former == 1) {
            named.push(gettext('a former teammate'));
        }
        return {
            text: text,
            tip: interpolate(gettext('Read by %(names)s'), { names: list_names(named, language) }, true),
            readers: list
        };
    }

    // The readers of a story in a read receipts site who get the site now: receivers is everyone whose reads of it the
    // team records (team_site_receivers, apps/team/folders.py overlay_data), the viewer and the owner among them. A
    // reader who no longer gets the site is neither counted nor named.
    function receipt_readers(team_reads, members, viewer_id, receivers) {
        if (!Array.isArray(receivers)) return [];
        var getting = {};
        receivers.forEach(function (user_id) { getting[String(user_id)] = true; });
        return readers(team_reads, members, viewer_id).filter(function (reader) {
            return getting[String(reader.user_id)];
        });
    }

    // A story row's pill in a read receipts site: how many of the people who get the site have read it, "3 of 5 read",
    // the viewer counted like anyone, with their names in the tip. Nothing while nobody has.
    function receipts_pill(team_reads, members, viewer_id, language, receivers) {
        var list = receipt_readers(team_reads, members, viewer_id, receivers);
        if (!list.length) return null;
        var total = receivers.length;
        return {
            text: interpolate(ngettext('%(count)s of %(total)s read', '%(count)s of %(total)s read', total),
                { count: list.length, total: total }, true),
            tip: interpolate(gettext('Read by %(names)s'), {
                names: list_names(list.map(function (reader) { return reader.name; }), language)
            }, true),
            readers: list
        };
    }

    // How long ago, in the words the feed list uses for a site's last story (models/feeds.js
    // relative_last_story_date), with "just now" for the first minute.
    function relative_time(seconds_ago) {
        seconds_ago = Math.max(0, seconds_ago || 0);
        if (seconds_ago < 60) return gettext('just now');
        if (seconds_ago < 60 * 60) {
            var minutes = Math.floor(seconds_ago / 60);
            return interpolate(ngettext('%(count)s minute ago', '%(count)s minutes ago', minutes), { count: minutes }, true);
        }
        if (seconds_ago < 24 * 60 * 60) {
            var hours = Math.floor(seconds_ago / 60 / 60);
            return interpolate(ngettext('%(count)s hour ago', '%(count)s hours ago', hours), { count: hours }, true);
        }
        var days = Math.floor(seconds_ago / 60 / 60 / 24);
        return interpolate(ngettext('%(count)s day ago', '%(count)s days ago', days), { count: days }, true);
    }

    // The open story's "Read by" line: every reader, first reader first, with when they read it. In a read receipts
    // site, the readers who get the site, as its pill counts them; in a personal site, nobody.
    function read_by_line(team_reads, members, viewer_id, now_seconds, former_names, mode, receivers) {
        if (mode == 'personal') return [];
        var list = mode == 'receipts' ? receipt_readers(team_reads, members, viewer_id, receivers) :
            readers(team_reads, members, viewer_id, former_names);
        return list.map(function (reader) {
            return _assign(reader, { when: relative_time(now_seconds - reader.time) });
        });
    }

    function _assign(target, extra) {
        var copy = {};
        Object.keys(target).forEach(function (key) { copy[key] = target[key]; });
        Object.keys(extra).forEach(function (key) { copy[key] = extra[key]; });
        return copy;
    }

    // How many people a team folder goes to: its effective audience (apps/team/folders.py overlay_data), everyone on
    // the team when it is "everyone".
    function audience_count(entry, members) {
        if (!entry) return 0;
        return entry.audience == 'everyone' || !Array.isArray(entry.audience) ? (members || []).length : entry.audience.length;
    }

    // The sentence that says how reading is shared: in a shared folder or site, for people sharing the read state,
    // everyone a folder goes to, or everyone who reads a site with the team. In read receipts and personal ones each
    // keeps their own read state (apps/team/read_rows.py), and only training, saved stories and settings are the team's.
    // shared counts the sites of a mixed river that are shared (river_reading).
    function read_sentence(mode, people, shared) {
        // team_read_status.js: a river whose sites are read in different ways, some of them shared (river_reading).
        // A folder with no sites yet, whose folders are read in different ways (folder_mode), has no sites to count,
        // so it says so of its folders.
        if (mode == 'mixed') {
            if (!shared) {
                return gettext('Training, saved stories and settings here are the team\'s. Reads are shared in some of its folders, and you each keep your own in others.');
            }
            return interpolate(ngettext(
                'Training, saved stories and settings here are the team\'s. Reads of %(count)s site here are shared with the team, and you each keep your own read status for the rest.',
                'Training, saved stories and settings here are the team\'s. Reads of %(count)s sites here are shared with the team, and you each keep your own read status for the rest.',
                shared || 0), { count: shared || 0 }, true);
        }
        if (mode == 'own') {
            return ngettext('Training, saved stories and settings here are the team\'s. You keep your own read status here.',
                'Training, saved stories and settings here are the team\'s. You each keep your own read status here.',
                Math.max(people || 0, 1));
        }
        if (mode == 'receipts') {
            return ngettext(
                'Training, saved stories and settings here are the team\'s. You keep your own read status here, and anyone who gets it later sees who has read each story.',
                'Training, saved stories and settings here are the team\'s. You each keep your own read status here, and see who has read each story.',
                Math.max(people || 0, 1));
        }
        if (mode == 'personal') {
            return ngettext(
                'Training, saved stories and settings here are the team\'s. You keep your own read status here, and nobody sees what you read.',
                'Training, saved stories and settings here are the team\'s. You each keep your own read status here, and nobody sees what you read.',
                Math.max(people || 0, 1));
        }
        // team_read_status.js: a river whose sites are all shared, each with different teammates (river_reading), so
        // no one number says who sees its reads.
        if (mode == 'shared_by_site') {
            return gettext('Reads, training and saved stories here are the team\'s, so a story read here is read for every teammate its site is shared with.');
        }
        if (mode != 'shared') return null;
        if (people <= 1) {
            return gettext('Reads, training and saved stories here are the team\'s. You\'re the only one reading here for now, and a teammate who gets it later sees what you\'ve read.');
        }
        if (people == 2) {
            return gettext('Reads, training and saved stories here are the team\'s, so a story either of you reads is read for both of you.');
        }
        return interpolate(ngettext(
            'Reads, training and saved stories here are the team\'s, so a story read by any of you is read for all %(count)s of you.',
            'Reads, training and saved stories here are the team\'s, so a story read by any of you is read for all %(count)s of you.',
            people), { count: people }, true);
    }

    // The banner at the top of a team folder's or a team site's stories, or null when there is none to show.
    //   kind: "folder" or "site"
    //   entry: the team folder entry (a site's: the team folder it is in), with root, read_mode, audience, assignees
    //   mode: the read mode, the site's most shared one, or for a folder how its river's sites are read (river_reading)
    //   people: for a site, everyone who reads it with the team (team_site_readers), whose reads the team records in
    //     read receipts (team_site_receivers), or who gets its folder in personal mode; a folder counts its audience,
    //     unless river_reading counted who reads all of its sites with the team
    //   shared: for a folder read in several ways, how many of its sites are shared
    //   team_name, folder_title, members, viewer_id, can_edit, language
    // sentences is a list, so a later part can add a clause about notifications after the one about reading.
    function banner(options) {
        var entry = options.entry;
        if (!entry) return null;
        var counted = options.kind == 'site' || (options.people !== undefined && options.people !== null);
        var people = counted ? options.people : audience_count(entry, options.members);
        var sentence = read_sentence(options.mode || entry.read_mode, people, options.shared);
        if (!sentence) return null;

        var title;
        if (options.kind == 'site') {
            title = entry.root ?
                interpolate(gettext('Team site of %(team)s.'), { team: options.team_name }, true) :
                interpolate(gettext('Team site of %(team)s, in %(folder)s.'), { team: options.team_name, folder: options.folder_title }, true);
        } else {
            title = entry.root ?
                interpolate(gettext('The team folders of %(team)s.'), { team: options.team_name }, true) :
                interpolate(gettext('Team folder of %(team)s.'), { team: options.team_name }, true);
        }

        var assignees = (entry.assignees || []).map(function (user_id) {
            if (user_id == options.viewer_id) return gettext('you');
            var member = member_of(options.members, user_id);
            return member && member.username;
        }).filter(function (name) { return !!name; });

        return {
            title: title,
            sentences: [sentence],
            assigned: assignees.length ?
                interpolate(gettext('Assigned to %(names)s.'), { names: list_names(assignees, options.language) }, true) : null,
            assignee_ids: (entry.assignees || []).slice(),
            settings: !!options.can_edit && entry.id !== null && entry.id !== undefined
        };
    }

    // How a team folder's folders are read, by its own read mode and those of the folders inside it (team_folders,
    // each with its full path): that mode when they all agree, "mixed" when some share their reads and some don't,
    // and "own" when none does but they differ, read receipts beside personal. Its river goes by its sites
    // (river_reading), which can be read in a more shared way than any of these folders says.
    function folder_mode(entry, team_folders) {
        var modes = {};
        Object.keys(team_folders || {}).forEach(function (key) {
            var other = team_folders[key];
            var inside = other.path && other.path.length >= entry.path.length && entry.path.every(function (title, i) {
                return other.path[i] === title;
            });
            if (inside) modes[other.read_mode || 'shared'] = true;
        });
        modes[entry.read_mode || 'shared'] = true;
        var found = Object.keys(modes);
        if (found.length == 1) return found[0];
        return modes.shared ? 'mixed' : 'own';
    }

    // How a team folder's river is read by the viewer, by the modes its sites are read in for them. A site they read
    // with the team has its most shared mode in team_sites (apps/reader/views.py _team_folder_keys), and one that
    // isn't there sits only in personal folders for them. A site of a personal folder that the viewer also gets in a
    // shared folder elsewhere is read with the team here too, so the river is never said to be more private than its
    // least private site. feed_ids are the river's sites (reader.js open_list_feed_ids). Answers:
    //   mode: the one mode all of its sites are read in, "mixed" when some are shared and some aren't, "own" when none
    //     is shared and they differ, "shared_by_site" when all are shared but not with the same teammates; for a
    //     folder with no sites, its folders' modes (folder_mode)
    //   shared: how many of its sites are shared
    //   people: when its sites are all shared with the same teammates, how many they are (site_readers:
    //     team_site_readers), which the folders' audience can understate when a site is also shared through a folder
    //     that goes to others
    function river_reading(entry, team_folders, feed_ids, team_sites, site_readers) {
        var by_folders = folder_mode(entry, team_folders);
        var counts = { shared: 0, receipts: 0, personal: 0 };
        var seen = {};
        var sites = (feed_ids || []).filter(function (feed_id) {
            if (seen[feed_id]) return false;
            seen[feed_id] = true;
            var mode = (team_sites || {})[feed_id];
            counts[mode == 'shared' || mode == 'receipts' ? mode : 'personal'] += 1;
            return true;
        });
        var found = Object.keys(counts).filter(function (mode) { return counts[mode] > 0; });
        if (!found.length) return { mode: by_folders, shared: 0 };
        var reading = { mode: found.length == 1 ? found[0] : counts.shared ? 'mixed' : 'own', shared: counts.shared };
        if (reading.mode == 'shared') {
            // team_read_status.js: a number is said only when every site is read with the same teammates. Where they
            // differ, any one number understates who sees the reads of some site, so none is said.
            var readers = sites.map(function (feed_id) {
                return ((site_readers || {})[feed_id] || []).map(String).sort().join(',');
            });
            var same = readers.every(function (list) { return list === readers[0]; });
            if (!same) reading.mode = 'shared_by_site';
            else if (readers[0]) reading.people = readers[0].split(',').length;
        }
        return reading;
    }

    // How many of a team folder's own sites the viewer reads in a more shared mode than the folder's, because a shared
    // or read receipts folder they also get holds them too (team_sites).
    function more_shared_count(mode, feed_ids, team_sites) {
        var rank = { personal: 0, receipts: 1, shared: 2 };
        var seen = {};
        return (feed_ids || []).filter(function (feed_id) {
            if (seen[feed_id]) return false;
            seen[feed_id] = true;
            var site_mode = (team_sites || {})[feed_id];
            return !!site_mode && rank[site_mode] > rank[mode || 'shared'];
        }).length;
    }

    // The small mark after a team folder's name in the feed list, for a folder that isn't read as one: its glyph and a
    // tip that says the mode, and how many of its sites the viewer reads in a more shared way since another folder
    // they get holds them too (more_shared_count). Shared, the default, carries none.
    function mode_mark(mode, more_shared) {
        if (mode == 'receipts') {
            return { icon: 'receipts', tip: more_shared ? interpolate(ngettext(
                'Read receipts. You each keep your own read status and see who has read each story, except on %(count)s site that is also in a shared folder.',
                'Read receipts. You each keep your own read status and see who has read each story, except on %(count)s sites that are also in shared folders.',
                more_shared), { count: more_shared }, true) :
                gettext('Read receipts. You each keep your own read status and see who has read each story.') };
        }
        if (mode == 'personal') {
            return { icon: 'personal', tip: more_shared ? interpolate(ngettext(
                'Personal read status. You each keep your own read status and nobody sees what you read, except on %(count)s site that is also in a shared or read receipts folder.',
                'Personal read status. You each keep your own read status and nobody sees what you read, except on %(count)s sites that are also in shared or read receipts folders.',
                more_shared), { count: more_shared }, true) :
                gettext('Personal read status. You each keep your own read status and nobody sees what you read.') };
        }
        return null;
    }

    // How many teammates a bulk mark as read of these sites reaches: everyone who reads any of them with the team
    // (team_site_readers, apps/reader/views.py _team_folder_keys), counted once across the sites, never the viewer.
    function mark_reach(feed_ids, site_readers, viewer_id) {
        var seen = {};
        var count = 0;
        (feed_ids || []).forEach(function (feed_id) {
            ((site_readers || {})[feed_id] || []).forEach(function (user_id) {
                if (user_id == viewer_id || seen[user_id]) return;
                seen[user_id] = true;
                count += 1;
            });
        });
        return count;
    }

    // What a bulk mark as read asks first, or null when it asks nothing new: no team site among these sites, or
    // nobody but the viewer reads them. A mark that also takes private sites says the team part is the team sites'.
    // title names the site or folder when the whole of it is marked; a mark of some of its stories (by days, newer or
    // older) is "these stories".
    function mark_question(feed_ids, site_readers, viewer_id, title) {
        var teammates = mark_reach(feed_ids, site_readers, viewer_id);
        if (!teammates) return null;
        var mixed = (feed_ids || []).some(function (feed_id) { return !(site_readers || {})[feed_id]; });
        var text;
        if (title) {
            text = mixed ?
                ngettext('Mark %(title)s read? Team sites in it are read for the %(count)s teammate who reads them too, and you can undo that for %(days)s days.',
                    'Mark %(title)s read? Team sites in it are read for the %(count)s teammates who read them too, and you can undo that for %(days)s days.', teammates) :
                ngettext('Mark %(title)s read for you and the %(count)s teammate who reads it? You can undo it for %(days)s days.',
                    'Mark %(title)s read for you and the %(count)s teammates who read it? You can undo it for %(days)s days.', teammates);
        } else {
            text = mixed ?
                ngettext('Mark these stories read? Team sites among them are read for the %(count)s teammate who reads them too, and you can undo that for %(days)s days.',
                    'Mark these stories read? Team sites among them are read for the %(count)s teammates who read them too, and you can undo that for %(days)s days.', teammates) :
                ngettext('Mark these stories read for you and the %(count)s teammate who reads them? You can undo it for %(days)s days.',
                    'Mark these stories read for you and the %(count)s teammates who read them? You can undo it for %(days)s days.', teammates);
        }
        return {
            teammates: teammates,
            mixed: mixed,
            text: interpolate(text, { title: title, count: teammates, days: UNDO_DAYS }, true)
        };
    }

    // The line the "Mark everything read" dialog shows above its button (reader_mark_read.js), or null.
    function everything_note(site_readers, viewer_id) {
        var teammates = mark_reach(Object.keys(site_readers || {}), site_readers, viewer_id);
        if (!teammates) return null;
        return interpolate(ngettext(
            'Team sites are marked read for the %(count)s teammate who reads them too. You can undo that for %(days)s days.',
            'Team sites are marked read for the %(count)s teammates who read them too. You can undo that for %(days)s days.',
            teammates), { count: teammates, days: UNDO_DAYS }, true);
    }

    // Where Undo is once the notice has gone: the team's Activity tab, where anyone on the team can undo any
    // teammate's bulk mark for 7 days (apps/team/views.py undo_mark_read and activity). A mark that runs as a task is
    // only logged there if it changed a story, which the answer can't say yet (apps/team/reads.py keeps no record of
    // a mark that changed nothing).
    function later_text(has_button) {
        if (has_button) {
            return interpolate(gettext('Anyone on the team can undo it from the team\'s Activity tab for %(days)s days.'), { days: UNDO_DAYS }, true);
        }
        return interpolate(gettext('If it changes any story, anyone on the team can undo it from the team\'s Activity tab for %(days)s days.'), { days: UNDO_DAYS }, true);
    }

    // The notice after a bulk mark, or null for none. response is the server's answer (apps/reader/views.py
    // mark_feed_as_read, mark_all_as_read, mark_stories_as_unread, and mark_story_hashes_as_read with team_bulk),
    // context what was marked:
    //   kind: "read", "unread_days" or "read_stories" (chosen stories, as a group of a list in relevance order marks);
    //   scope: "all" (a whole site or folder), "some" (by days, newer or older) or "everything"; title: the site or
    //   folder; stories: how many chosen stories; reach: the teammates it was asked about (mark_reach)
    // An answer with team_undo_id gets Undo. One without it, from a mark by days that runs as a task, points to the
    // Activity tab, where its Undo is. A mark that reached no other teammate gets no notice, as it asked nothing.
    function mark_notice(response, context) {
        if (!response || response.code < 0) return null;
        context = context || {};
        var undo_id = response.team_undo_id;
        if (undo_id) {
            var teammates = response.teammates || 0;
            if (!teammates) return null;
            return {
                undo_id: undo_id,
                kind: context.kind || 'read',
                text: done_text(context, teammates),
                later: later_text(true)
            };
        }
        if (response.async && context.reach) {
            return {
                undo_id: null,
                kind: context.kind || 'read',
                text: context.scope == 'everything' ?
                    gettext('Marking recent stories unread for the team') :
                    interpolate(gettext('Marking recent stories in %(title)s unread for the team'), { title: context.title }, true),
                later: later_text(false),
                activity_link: true
            };
        }
        return null;
    }

    function done_text(context, teammates) {
        var values = { title: context.title, count: teammates };
        if (context.kind == 'read_stories') {
            return interpolate(gettext('Marked %(stories)s read for you and %(teammates)s'), {
                stories: interpolate(ngettext('%(count)s story', '%(count)s stories', context.stories || 0),
                    { count: context.stories || 0 }, true),
                teammates: interpolate(ngettext('%(count)s teammate', '%(count)s teammates', teammates), { count: teammates }, true)
            }, true);
        }
        if (context.kind == 'unread_days') {
            return interpolate(ngettext('Marked recent stories in %(title)s unread for you and %(count)s teammate',
                'Marked recent stories in %(title)s unread for you and %(count)s teammates', teammates), values, true);
        }
        if (context.scope == 'everything') {
            return interpolate(ngettext('Marked everything read for you and %(count)s teammate',
                'Marked everything read for you and %(count)s teammates', teammates), values, true);
        }
        if (context.scope == 'some') {
            return interpolate(ngettext('Marked stories in %(title)s read for you and %(count)s teammate',
                'Marked stories in %(title)s read for you and %(count)s teammates', teammates), values, true);
        }
        return interpolate(ngettext('Marked %(title)s read for you and %(count)s teammate',
            'Marked %(title)s read for you and %(count)s teammates', teammates), values, true);
    }

    // The line under the notice of a mark of chosen stories the server kept no team undo for, because it held more team
    // stories than one undo keeps (apps/team/reads.py CHOSEN_STORIES_LIMIT: team_undo_reason "too_many_stories" and
    // team_undo_limit), or null. The notice's own Undo still marks them unread again while it is open.
    function undo_limit_text(response) {
        if (!response || response.team_undo_reason != 'too_many_stories') return null;
        var limit = response.team_undo_limit || 0;
        return interpolate(ngettext('A mark of more than %(count)s story can\'t be undone from the team\'s Activity tab.',
            'A mark of more than %(count)s stories can\'t be undone from the team\'s Activity tab.', limit), { count: limit }, true);
    }

    // What the notice says after Undo was pressed (POST /team/undo_mark_read, apps/team/views.py undo_mark_read). A
    // refusal shows the server's own message for its reason; an answer that never came offers Undo again.
    function undo_result(response, kind) {
        if (!response || typeof response.code != 'number') {
            return { ok: false, retry: true, text: gettext('That didn\'t go through. Check your connection and try again.') };
        }
        if (response.code < 0) {
            return { ok: false, retry: false, reason: response.reason, text: response.message || gettext('That couldn\'t be undone.') };
        }
        var restored = (response.restored_feed_ids || []).length;
        var unchanged = (response.unchanged_feed_ids || []).length;
        if (!restored && unchanged) {
            return { ok: true, text: gettext('Nothing was undone: someone read those sites again since.') };
        }
        if (unchanged) {
            return { ok: true, text: interpolate(ngettext('Undone, except on %(count)s site someone read again since.',
                'Undone, except on %(count)s sites someone read again since.', unchanged), { count: unchanged }, true) };
        }
        return {
            ok: true,
            text: kind == 'unread_days' ?
                gettext('Undone. Those stories are read again for everyone.') :
                gettext('Undone. Those stories are unread again for everyone.')
        };
    }

    // team_read_status.js: how far apart the messages of one single read or unread can be heard (STORY_MESSAGE_MS),
    // how long a story this client changed keeps what it did, and how many of a site's unread stories the server
    // lists at most (apps/reader/models.py UserSubscription.story_hashes limit).
    var STORY_MESSAGE_MS = 3000;
    var LOCAL_CHANGE_MS = 10000;
    var UNREAD_HASHES_PER_SITE = 500;

    // A single read or unread of a team site's stories tells everyone who reads the site story:read or story:unread
    // for each story and feed: for the site once, from one request: the story messages first and then feed: for a read
    // (apps/reader/views.py mark_story_hashes_as_read), feed: first for an unread (mark_story_hash_as_unread). A bulk
    // mark, mark unread by days or undo sends feed:, refresh: or reload:feeds and no story message (apps/team/reads.py
    // publish_sites_changed). So a site's feed: is a single read's own only when the site's last message was a story
    // message still waiting for its feed:, and a story:unread (unread true) heard just after a feed: belongs to that
    // feed:'s request. messages keeps each site's last message: {feed_id: {kind: 'story', 'feed' or 'pair', at: ms}}.
    function heard_story_message(messages, feed_id, now, unread) {
        var last = messages[feed_id];
        var joins_feed = !!(unread && last && last.kind != 'story' && now - last.at < STORY_MESSAGE_MS);
        messages[feed_id] = { kind: joins_feed ? 'pair' : 'story', at: now };
    }

    // Whether a site's feed: is a single read's own, which the open list followed story by story already, rather than
    // a change to the whole site. Each story message pairs with one feed: at most, so a bulk change heard right after
    // a single read is followed, and one heard between a single read's story messages and its feed: takes that feed:'s
    // place, and the single read's own feed:, heard after it, is followed instead.
    function feed_message_is_single_read(messages, feed_id, now) {
        var last = messages[feed_id];
        var single = !!(last && last.kind == 'story' && now - last.at < STORY_MESSAGE_MS);
        messages[feed_id] = { kind: single ? 'pair' : 'feed', at: now };
        return single;
    }

    // The sites an open list follows after feed:, refresh: or reload:feeds (null feed_ids, every open site): team
    // sites it shows that were changed as a whole, by a teammate's mark as read, mark unread by days or undo, or on
    // another device. Sites of one's own are never followed, so an account on no team asks nothing new.
    function bulk_change_sites(feed_ids, open_feed_ids, team_sites) {
        var open = (open_feed_ids || []).map(function (feed_id) { return parseInt(feed_id, 10); });
        var seen = {};
        return (feed_ids || open).map(function (feed_id) { return parseInt(feed_id, 10); }).filter(function (feed_id) {
            if (seen[feed_id] || open.indexOf(feed_id) == -1 || !(team_sites || {})[feed_id]) return false;
            seen[feed_id] = true;
            return true;
        });
    }

    // What the server's unread stories of one site say (apps/reader/views.py unread_story_hashes with
    // include_timestamps: [[story_hash, timestamp], ...], newest first, or oldest first for order "oldest"). A list
    // shorter than UNREAD_HASHES_PER_SITE holds every unread story. A full one holds only those up to its last story,
    // its edge, so it says nothing about a story beyond the edge, unread or not. A site the answer leaves out has no
    // unread stories (UserSubscription.subs_for_feeds lists only sites with some).
    function unread_answer(story_hashes, order) {
        var unread = {};
        var oldest_first = order == 'oldest';
        var edge = null;
        (story_hashes || []).forEach(function (entry) {
            var listed = Array.isArray(entry);
            var time = listed ? Number(entry[1]) : NaN;
            unread[listed ? entry[0] : entry] = true;
            var beyond_edge = oldest_first ? edge < time : edge > time;
            if (!isNaN(time) && (edge === null || beyond_edge)) edge = time;
        });
        return {
            unread: unread,
            full: (story_hashes || []).length >= UNREAD_HASHES_PER_SITE,
            edge: edge,
            oldest_first: oldest_first
        };
    }

    // The read state a loaded story of a followed site takes from its site's unread_answer, or null to leave it: as
    // it is already, beyond what a full answer covers, or changed by this client a moment ago and maybe still on its
    // way. A story the answer lists is unread; one it doesn't is read only where the answer speaks for it. A story
    // with the edge's own time may have been cut off with others of that second, so only one strictly inside counts.
    function followed_read_status(story, answer, now) {
        if (story.local_read_change_at && now - story.local_read_change_at < LOCAL_CHANGE_MS) return null;
        var read_status = 0;
        if (!answer.unread[story.story_hash]) {
            var time = parseInt(story.story_timestamp, 10);
            var inside = answer.edge !== null && !isNaN(time) &&
                (answer.oldest_first ? time < answer.edge : time > answer.edge);
            if (answer.full && !inside) return null;
            read_status = 1;
        }
        return !!story.read_status == !!read_status ? null : read_status;
    }

    // Who read or unread team stories, from the message the server sends beside story:read and story:unread
    // (apps/team/reads.py reader_message): "team:read:<user id>:<unix time>:<story hash>[,<story hash>...]", or
    // "team:unread:..." the same way. A story hash holds a colon, so the hashes are everything after the time.
    // Returns {kind: "read" or "unread", user_id, time, story_hashes}, or null for any other message.
    function reader_message(message) {
        var match = /^team:(read|unread):(\d+):(\d+):(.+)$/.exec(message || '');
        if (!match) return null;
        return {
            kind: match[1],
            user_id: parseInt(match[2], 10),
            time: parseInt(match[3], 10),
            story_hashes: match[4].split(',')
        };
    }

    // A story's team_reads with one more reader, or null to leave it as it is: a story without team_reads is no team
    // story here, and a reader already listed keeps their first read, as the server keeps it (apps/team/reads.py
    // write_team_reads), so the viewer's own read, added at once when they read it, isn't listed twice when their own
    // message arrives.
    function with_reader(team_reads, user_id, time) {
        if (!Array.isArray(team_reads)) return null;
        for (var i = 0; i < team_reads.length; i++) {
            if (team_reads[i][0] == user_id) return null;
        }
        return team_reads.concat([[user_id, time]]);
    }

    // Who saved a story for the team, where the story says it is saved (apps/team/saves.py, team_saved_by on story
    // payloads: present only when the save shown is the team's), or null for a person's own save. label is the form
    // that stands before the date the story was saved, in place of "Saved:".
    function saved_by_text(team_saved_by, viewer_id, label) {
        if (!team_saved_by || !team_saved_by.username) return null;
        if (team_saved_by.user_id == viewer_id) {
            return label ? gettext('Saved for the team by you:') : gettext('Saved for the team by you');
        }
        return interpolate(label ? gettext('Saved for the team by %(username)s:') : gettext('Saved for the team by %(username)s'),
            { username: team_saved_by.username }, true);
    }

    // Whether an Activity entry offers Undo: a bulk read or unread of team sites, or a mark of chosen team stories
    // (UNDOABLE_ACTIONS), whose undo record still lasts, as the server says with undoable (apps/team/views.py
    // activity). Who may press it is the server's to decide.
    function activity_offers_undo(entry) {
        return !!(undo_entry(entry) && entry.undoable === true);
    }

    // Whether an Activity entry is a bulk read or unread itself, the entry Undo and its refusal belong to, rather than
    // the entry saying it was undone, which names the same undo record (apps/team/reads.py sites_read_undone).
    function undo_entry(entry) {
        return !!(entry && UNDOABLE_ACTIONS.indexOf(entry.action) != -1 && entry.details && entry.details.undo_id);
    }

    return {
        UNDO_DAYS: UNDO_DAYS,
        list_names: list_names,
        readers: readers,
        pill: pill,
        relative_time: relative_time,
        read_by_line: read_by_line,
        audience_count: audience_count,
        banner: banner,
        folder_mode: folder_mode,
        river_reading: river_reading,
        more_shared_count: more_shared_count,
        mode_mark: mode_mark,
        mark_reach: mark_reach,
        mark_question: mark_question,
        everything_note: everything_note,
        mark_notice: mark_notice,
        undo_limit_text: undo_limit_text,
        undo_result: undo_result,
        activity_offers_undo: activity_offers_undo,
        undo_entry: undo_entry,
        reader_message: reader_message,
        with_reader: with_reader,
        saved_by_text: saved_by_text,
        heard_story_message: heard_story_message,
        feed_message_is_single_read: feed_message_is_single_read,
        bulk_change_sites: bulk_change_sites,
        unread_answer: unread_answer,
        followed_read_status: followed_read_status
    };
});
