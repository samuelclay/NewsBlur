// relevance_order.js: the third story order, Relevance, beside Newest first and Oldest. A list in relevance order is
// served in five groups, Highly relevant to Not at all relevant, from a snapshot the server takes when the list opens
// and pages by cursor (apps/relevance/order.py, order=relevance on /reader/river_stories and /reader/feed/<id>).
//
// These rules decide which lists offer the order, what choosing it does with and without the plan, which order the
// control shows, what each request for a list in relevance order carries and what an answer leaves the list with.
// They are kept free of the DOM so node/tests/relevance_order.test.js can check them. views/feed_options_popover.js
// draws the control, common/assetmodel.js sends the requests and reader/reader.js opens and pages the lists.
//
// Relevance comes with Premium Archive and up (common/relevance_press.js has_plan). An account that never chooses it
// gets none of this: its requests carry nothing new and its answers leave nothing behind.
(function (root, factory) {
    var api = factory(root);

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.relevance_order = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (root) {
    var NEWEST = 'newest';
    var OLDEST = 'oldest';
    var RELEVANCE = 'relevance';
    // relevance_order.js: the five groups, top to bottom (apps/relevance/order.py TIERS).
    var TIERS = [2, 1, 0, -1, -2];
    // relevance_order.js: a story's rank is (tier + 2) * TIER_SPAN + its date part (apps/relevance/order.py rank_of),
    // so a rank or a cursor names its group.
    var TIER_SPAN = 100000000000000;
    // relevance_order.js: the rivers of stories that are not the person's own sites: the global shared stories and
    // the blurblogs, served by apps/social/views.py, never in relevance order.
    var OTHER_RIVERS = ['river:global', 'river:blurblogs'];
    // relevance_order.js: how many pages in a row that add nothing to a list in relevance order it asks for at once
    // before it waits for the reader to scroll (follow).
    var EMPTY_PAGES_FOLLOWED = 3;

    // relevance_order.js: the plan's rules and the reader's flags for lists that aren't a person's own lists of sites
    // live in common/relevance_press.js, which the page loads beside this file and node loads by its path.
    function press_rules() {
        if (root.NEWSBLUR && root.NEWSBLUR.relevance_press) return root.NEWSBLUR.relevance_press;
        return typeof require === 'function' ? require('./relevance_press.js') : null;
    }

    function has_plan(globals) {
        var rules = press_rules();
        return !!(rules && rules.has_plan(globals));
    }

    // relevance_order.js: whether a list offers Relevance beside Newest first and Oldest: a site, a folder (team
    // folders too), All Site Stories and Infrequent Site Stories, opened in the reader or shown in a dashboard module.
    // feed_id is the list's view setting key (a site's id, river:<folder title>, or a dashboard module's feed:<id>),
    // flags the reader's (reader.js) for the open list, which say when it is Saved stories, a blurblog, trending, the
    // Daily Briefing, the archive, a site tried before following it, or search results. Read stories ("read") is
    // neither a site nor a river. A dashboard module is told apart by its own id, since the reader's flags are for the
    // open list.
    function offers_relevance(feed_id, flags, on_dashboard) {
        var list = feed_id === null || feed_id === undefined ? '' : String(feed_id);
        if (!on_dashboard) {
            var rules = press_rules();
            var other_flags = (rules && rules.OTHER_LIST_FLAGS) || [];
            flags = flags || {};
            for (var i = 0; i < other_flags.length; i++) {
                if (flags[other_flags[i]]) return false;
            }
        }
        if (/^\d+$/.test(list)) return !on_dashboard;
        if (on_dashboard && /^feed:\d+$/.test(list)) return true;
        return /^river:/.test(list) && takes_relevance(list);
    }

    // relevance_order.js: whether a view setting key can hold Relevance as its order: a site, a dashboard module's
    // site (feed:<id>) or a river of the person's own sites. Saved stories, Read stories, blurblogs, trending and
    // saved searches keep Newest first even when Relevance is the default order (common/assetmodel.js view_setting).
    function takes_relevance(feed_id) {
        var key = feed_id === null || feed_id === undefined ? '' : String(feed_id);
        if (/^\d+$/.test(key) || /^feed:\d+$/.test(key)) return true;
        return key.indexOf('river:') === 0 && OTHER_RIVERS.indexOf(key) < 0;
    }

    // relevance_order.js: what choosing an order in the control does. With the plan, or for Newest first and Oldest,
    // the choice is saved as the list's order (the "o" view setting) and the list loads again in it. Without the plan
    // Relevance saves nothing and sends nothing: the control says what Relevance is and offers Premium Archive.
    function choose(chosen, globals) {
        if (chosen == RELEVANCE && !has_plan(globals)) return { save: null, upsell: true };
        return { save: chosen == OLDEST || chosen == RELEVANCE ? chosen : NEWEST, upsell: false };
    }

    // relevance_order.js: the order a list shows in its control and feed bar. saved is its view setting, served the
    // order its last answer said it was served in (null before it answers). An account without the plan, and a list
    // the server serves by date though it asked for Relevance (a search, a filter view, an account that lost the
    // plan), show Newest first, and their saved setting is left alone.
    function shown_order(saved, globals, served) {
        if (saved == OLDEST) return OLDEST;
        if (saved != RELEVANCE || !has_plan(globals)) return NEWEST;
        if (served && served != RELEVANCE) return NEWEST;
        return RELEVANCE;
    }

    // relevance_order.js: whether a list asks for relevance order: its saved order is Relevance and the account has
    // the plan. An account without it sends the order as saved and is served Newest first.
    function asks_relevance(order, globals) {
        return order == RELEVANCE && has_plan(globals);
    }

    // relevance_order.js: the orders Preferences offers as the default for lists without one of their own. Relevance
    // only for an account with the plan.
    function default_orders(globals) {
        return has_plan(globals) ? [NEWEST, OLDEST, RELEVANCE] : [NEWEST, OLDEST];
    }

    // relevance_order.js: the order the story menu's Mark newer and Mark older read by (reader.js): they act on dates
    // in a list in relevance order, as they do in Newest first.
    function date_order(order) {
        return order == OLDEST ? OLDEST : NEWEST;
    }

    // relevance_order.js: a new list's relevance state, kept on its stories collection (models/stories.js) once the
    // server serves it in relevance order. place is the list's view setting key.
    function new_state(place, collapsed) {
        return {
            place: place,
            snapshot: null,
            cursor: null,
            done: false,
            served: null,
            refused: null,
            counts: {},
            hidden: 0,
            older: false,
            unranked: 0,
            ranking: 0,
            // relevance_order.js: the story date, in seconds, of the newest story the snapshot holds
            // (relevance_newest), which a Mark as read of the whole list marks up to. Null until an answer says.
            newest: null,
            // relevance_order.js: how many pages in a row have added no story (follow).
            empty_run: 0,
            // relevance_order.js: the person's collapsed groups for this list ({tier: true}), the paging of each group
            // opened again after the list paged past it ({tier: {cursor, done}}), what each loaded story was when it
            // loaded ({story hash: {tier, unread, hidden}}), and the stories marked read from a group's menu before
            // they loaded ({story hash: {tier, hidden}}).
            collapsed: collapsed || {},
            chains: {},
            loaded: {},
            marked: {},
            // relevance_order.js: stories placed in a collapsed group above where the paging that reaches the group has
            // got to, and stories asked for by hash, each kept with its group until the list holds it or an answer
            // lets it go ({story hash: tier}; keep_places, ask_kept, open_group, let_go).
            kept: {},
            // relevance_order.js: the kept stories a request by hash is out for ({story hash: true}), which opening
            // their group meanwhile asks for no second time (ask_kept, open_group, unasked).
            asking: {}
        };
    }

    // relevance_order.js: what a request for a page of a list in relevance order adds to the list's usual parameters,
    // which are sent on every page and bind its snapshot (its sites, read filter, date filters and infrequent). The
    // first page names no snapshot, so the server takes one; every later page names the snapshot and the last page's
    // cursor. A list not asking for relevance adds nothing.
    function page_params(state, first_page) {
        var params = {};
        if (!state) return params;
        // relevance_order.js: paging walks the open groups only; a collapsed one is paged on its own when it opens.
        var tiers = tiers_param(state.collapsed);
        if (tiers) params.relevance_tiers = tiers;
        if (first_page || !state.snapshot) return params;
        params.relevance_snapshot = state.snapshot;
        if (state.cursor) params.relevance_cursor = state.cursor;
        return params;
    }

    // relevance_order.js: the open groups as relevance_tiers names them: null when all five are open, which the server
    // takes as all five, and "none" when all five are collapsed, which it takes as none.
    function tiers_param(collapsed) {
        var open = [];
        for (var i = 0; i < TIERS.length; i++) {
            if (!(collapsed && collapsed[TIERS[i]])) open.push(TIERS[i]);
        }
        if (open.length == TIERS.length) return null;
        return open.length ? open.join(',') : 'none';
    }

    // relevance_order.js: a page of one group opened again after the list paged past it: that group alone in the
    // list's snapshot, from its top, then on by that group's own cursor. Also how a group's menu finds the stories
    // of the group not loaded yet.
    function group_params(state, tier) {
        var chain = state.chains[tier];
        var params = { relevance_snapshot: state.snapshot, relevance_tiers: String(tier) };
        if (chain && chain.cursor) params.relevance_cursor = chain.cursor;
        return params;
    }

    // relevance_order.js: new stories asked for by hash with the list's snapshot come back with their group and place
    // in it, and join the snapshot (apps/relevance/order.py _arrive). The request names the list's sites as its pages
    // do, when its pages name any.
    function arrival_params(state) {
        var params = { order: RELEVANCE, relevance_snapshot: state.snapshot };
        var feeds = state.list && state.list.params && state.list.params.feeds;
        if (feeds && feeds.length) params.feeds = feeds;
        return params;
    }

    // relevance_order.js: a later page can bring fewer stories than it asked for, or none, with more to come: the
    // server leaves out stories gone from their site and stories of sites the person no longer reads
    // (apps/relevance/order.py _read_snapshot), and only a page without a cursor ends the list. brought is how many
    // stories the page added. A page that added none asks for the next at once ("next"), up to EMPTY_PAGES_FOLLOWED
    // in a row; after that the list waits for the reader to scroll to its end ("wait"). A page that adds a story
    // starts the count again. null when nothing is to be asked: the page added stories, or the list ended.
    function follow(state, brought) {
        if (!state) return null;
        if (state.done || brought > 0) {
            state.empty_run = 0;
            return null;
        }
        state.empty_run = (state.empty_run || 0) + 1;
        return state.empty_run <= EMPTY_PAGES_FOLLOWED ? 'next' : 'wait';
    }

    // relevance_order.js: whether the list waits for the reader to scroll before it asks for another page (follow).
    function waits(state) {
        return !!(state && !state.done && state.empty_run > EMPTY_PAGES_FOLLOWED);
    }

    // relevance_order.js: the person's collapsed groups as the "t" view setting keeps them, tiers comma separated, or
    // "none" for all open (apps/profile/views.py set_view_setting, feed_relevance_collapsed_setting). The default is
    // all five open.
    function collapsed_from(value) {
        var collapsed = {};
        if (!value || value == 'none') return collapsed;
        var parts = String(value).split(',');
        for (var i = 0; i < parts.length; i++) {
            var tier = parseInt(parts[i], 10);
            if (TIERS.indexOf(tier) >= 0) collapsed[tier] = true;
        }
        return collapsed;
    }

    function collapsed_value(collapsed) {
        var tiers = [];
        for (var i = 0; i < TIERS.length; i++) {
            if (collapsed && collapsed[TIERS[i]]) tiers.push(TIERS[i]);
        }
        return tiers.length ? tiers.join(',') : 'none';
    }

    // relevance_order.js: the reason the server refused a page of a list in relevance order (snapshot_expired or
    // invalid_cursor, apps/relevance/order.py), or null for any other answer.
    function refusal(data) {
        return data && data.code < 0 && data.relevance_reason ? data.relevance_reason : null;
    }

    // relevance_order.js: what a page's answer leaves the list's state with. The answer says which order it was
    // served in; served in relevance order it carries the snapshot, the cursor of the next page (null at the end) and
    // the groups' counts. A refused page ends the list where it is, for the reader to offer a refresh. Returns the
    // order served ("relevance" or "newest") and whether the list has no more pages.
    function take_answer(state, data) {
        var reason = refusal(data);
        if (reason) {
            state.refused = reason;
            state.done = true;
            return { served: RELEVANCE, done: true, refused: reason };
        }
        var served = data && data.order == RELEVANCE ? RELEVANCE : NEWEST;
        state.served = served;
        if (served != RELEVANCE) return { served: served, done: false, refused: null };
        if (data.relevance_snapshot) state.snapshot = data.relevance_snapshot;
        if ('relevance_cursor' in data) {
            state.cursor = data.relevance_cursor || null;
            state.done = !data.relevance_cursor;
        }
        if (data.relevance_counts) state.counts = data.relevance_counts;
        if ('relevance_hidden' in data) state.hidden = data.relevance_hidden || 0;
        if ('relevance_older' in data) state.older = !!data.relevance_older;
        if ('relevance_unranked' in data) state.unranked = data.relevance_unranked || 0;
        if ('relevance_ranking' in data) state.ranking = data.relevance_ranking || 0;
        take_newest(state, data);
        return { served: served, done: state.done, refused: null };
    }

    // relevance_order.js: the newest story date a page's answer says the snapshot holds (relevance_newest, seconds).
    // It only ever rises: the snapshot gains newer stories as they arrive and never a newer date by losing one.
    function take_newest(state, data) {
        if (data && typeof data.relevance_newest == 'number') raise_newest(state, data.relevance_newest);
    }

    function raise_newest(state, timestamp) {
        var value = parseInt(timestamp, 10);
        if (!isFinite(value)) return;
        if (state.newest === null || state.newest === undefined || value > state.newest) state.newest = value;
    }

    // relevance_order.js: the group a rank or a cursor ("<rank>:<story hash>") sits in.
    function tier_of(rank) {
        var value = typeof rank == 'string' ? parseFloat(rank.split(':')[0]) : rank;
        if (!isFinite(value)) return null;
        return Math.floor(value / TIER_SPAN) - 2;
    }

    // relevance_order.js: stories in the server's order: higher rank first. A story without a rank (one the
    // relevance order never placed) goes after those with one, by date, newest first.
    function compare_ranks(a, b) {
        var rank_a = a.get('relevance_rank');
        var rank_b = b.get('relevance_rank');
        var placed_a = typeof rank_a == 'number';
        var placed_b = typeof rank_b == 'number';
        if (placed_a && placed_b) return rank_a > rank_b ? -1 : rank_a < rank_b ? 1 : 0;
        if (placed_a != placed_b) return placed_a ? -1 : 1;
        var time_a = parseInt(a.get('story_timestamp'), 10);
        var time_b = parseInt(b.get('story_timestamp'), 10);
        return time_a > time_b ? -1 : time_a < time_b ? 1 : 0;
    }

    // =========================
    // = The list in its groups =
    // =========================

    // relevance_order.js: a story is a Backbone model in the reader and a plain object in some callers.
    function attr(story, name) {
        return story && story.get ? story.get(name) : story && story[name];
    }

    function story_score(story) {
        return story && typeof story.score == 'function' ? story.score() : 0;
    }

    function story_tier(story) {
        var tier = attr(story, 'relevance_tier');
        return TIERS.indexOf(tier) >= 0 ? tier : 0;
    }

    function tier_label(tier) {
        if (tier == 2) return gettext('Highly relevant');
        if (tier == 1) return gettext('Likely relevant');
        if (tier == -1) return gettext('Less relevant');
        if (tier == -2) return gettext('Not at all relevant');
        return gettext('Neutral');
    }

    // relevance_order.js: whether the person has this story's group collapsed, which hides it from the list, from
    // next and previous, next unread, and mark read on scroll. A list drawn without groups (the full layout, a
    // dashboard module) collapses nothing.
    function hides(state, story) {
        return !!(state && !state.flat && state.collapsed && state.collapsed[story_tier(story)]);
    }

    // relevance_order.js: what each story was as it loaded, so a group's count follows what the reader does to it
    // from then on (counts). A story marked read from its group's menu before it loaded takes that read as it loads.
    // Returns the stories the menu had marked, now read.
    function note_stories(state, stories) {
        var marked = [];
        for (var i = 0; i < stories.length; i++) {
            var story = stories[i];
            var hash = attr(story, 'story_hash');
            if (!hash || state.loaded[hash] || typeof attr(story, 'relevance_tier') != 'number') continue;
            var hidden = story_score(story) < 0;
            if (state.marked[hash]) {
                state.loaded[hash] = { tier: state.marked[hash].tier, unread: true, hidden: state.marked[hash].hidden };
                delete state.marked[hash];
                marked.push(story);
                continue;
            }
            state.loaded[hash] = { tier: story_tier(story), unread: !attr(story, 'read_status'), hidden: hidden };
        }
        return marked;
    }

    // relevance_order.js: the unread count of each group and how many of the bottom group's unread stories training
    // hides. They start from the server's counts at the snapshot (relevance_counts, relevance_hidden), with any
    // arrivals' totals and a press's (take_moves), and follow what the reader does: a loaded story read since it
    // loaded lowers its group's count, one marked unread raises it, and stories marked read from a group's menu before
    // they loaded lower it. A story a press moved counts in the group the server's totals hold it in, which take_moves
    // keeps as where it loaded, so a move is never counted twice. A count never goes below zero, nor below the unread
    // stories loaded in its group.
    function counts(state, stories) {
        var result = {};
        var loaded_unread = {};
        var hidden = Number(state.hidden) || 0;
        for (var t = 0; t < TIERS.length; t++) {
            result[TIERS[t]] = Number(state.counts && state.counts[TIERS[t]]) || 0;
            loaded_unread[TIERS[t]] = 0;
        }
        for (var i = 0; i < stories.length; i++) {
            var hash = attr(stories[i], 'story_hash');
            var at = state.loaded[hash];
            if (!at) continue;
            var now = attr(stories[i], 'read_status') ? 0 : 1;
            var then = at.unread ? 1 : 0;
            result[at.tier] += now - then;
            if (at.hidden && at.tier == -2) hidden += now - then;
            loaded_unread[at.tier] += now;
        }
        for (var marked in state.marked) {
            if (!state.marked.hasOwnProperty(marked)) continue;
            result[state.marked[marked].tier] -= 1;
            if (state.marked[marked].tier == -2 && state.marked[marked].hidden) hidden -= 1;
        }
        for (var u = 0; u < TIERS.length; u++) {
            result[TIERS[u]] = Math.max(result[TIERS[u]], loaded_unread[TIERS[u]], 0);
        }
        return { counts: result, hidden: Math.max(hidden, 0) };
    }

    // relevance_order.js: where paging that reaches a story of this group has got to: the group's own chain when it is
    // paged on its own (group_params), else the list's (loaded_edge). null once that paging has reached the end.
    function paging_edge(state, tier) {
        var chain = state.chains && state.chains[tier];
        if (!chain) return loaded_edge(state);
        return chain.done || !chain.cursor ? null : parseFloat(String(chain.cursor).split(':')[0]);
    }

    // relevance_order.js: where each story a press moved goes in the open list (reader.js place_relevance_moves), from
    // the press's answer (apps/relevance/moves.py: moved, each {story_hash, tier, rank} with its new group and place
    // in the snapshot). The pressed story is never among them. A new place is set against the paging that will reach
    // it, its new group's own (paging_edge), and is_loaded tells whether the list holds the story:
    //   move: loaded, and the new place is above where paging has got to: the row goes to its new place;
    //   leave: loaded, and the new place is below it: the row leaves, and the page that reaches its new place
    //   brings it, once;
    //   fetch: not loaded, and the new place is above it: paging has passed it, so it is asked for by hash with the
    //   snapshot, which answers that same place, and put there;
    //   none: not loaded, and the new place is below it: paging reaches it;
    //   collapsed: its new group is collapsed: only the counts change, and a loaded copy takes its new group, out of
    //   view. One not loaded that the group's opening would miss (opening_misses) is kept for it (kept, keep_places).
    // The server places no story at or above the story the reader is on (apps/relevance/moves.py press_moves), and
    // each one is placed as it says.
    function move_places(state, moved, is_loaded) {
        var places = [];
        for (var i = 0; i < (moved || []).length; i++) {
            var entry = moved[i];
            if (!entry || !entry.story_hash || typeof entry.rank != 'number') continue;
            var loaded = !!is_loaded(entry.story_hash);
            var place;
            var kept = false;
            if (state.collapsed && state.collapsed[entry.tier]) {
                place = 'collapsed';
                kept = !loaded && opening_misses(state, entry.tier, entry.rank);
            } else {
                // relevance_order.js: the cursor's own story was loaded, so a place at its rank is among the loaded.
                var edge = paging_edge(state, entry.tier);
                var above = edge === null || entry.rank >= edge;
                place = loaded ? (above ? 'move' : 'leave') : (above ? 'fetch' : 'none');
            }
            places.push({ story_hash: entry.story_hash, tier: entry.tier, rank: entry.rank, loaded: loaded, place: place, kept: kept });
        }
        return places;
    }

    // relevance_order.js: whether a story at rank in a collapsed group would stay out of the list when the group
    // opens, because the paging that reaches the group has already gone past rank: the group's own chain when it has
    // one (paging_edge), or the list's while the list's cursor is still inside the group. A group with no chain that
    // the list has paged past opens from its top, and one the list hasn't reached is paged with the rest (open_group),
    // so either brings every story in it. A story at the rank of the cursor's own story counts as passed, as in
    // move_places.
    function opening_misses(state, tier, rank) {
        var chained = !!(state.chains && state.chains[tier]);
        var edge = paging_edge(state, tier);
        if (!chained && (edge === null || tier_of(edge) != tier)) return false;
        return edge === null || rank >= edge;
    }

    // relevance_order.js: notes each story a press or an arrival placed (move_places, arrival_places) that its
    // collapsed group's opening would miss, by hash with its group, and lets go of one placed anywhere else since,
    // which its new place brings.
    function keep_places(state, places) {
        if (!state.kept) state.kept = {};
        for (var i = 0; i < (places || []).length; i++) {
            var place = places[i];
            if (!place.story_hash) continue;
            if (place.kept) {
                state.kept[place.story_hash] = place.tier;
            } else {
                delete state.kept[place.story_hash];
            }
        }
    }

    // relevance_order.js: opening a collapsed group again (reader.js open_relevance_group). A group the list hasn't
    // paged past is paged with the rest, now that relevance_tiers names it; one it paged past with no chain of its
    // own starts one from its top ("from_top", group_params), which brings every story in it. A story kept for the
    // group stays kept until the list holds it: one the list holds now is let go, and when the group isn't read from
    // its top the rest are asked for by hash with the snapshot ("fetch"), each above where its paging has got to,
    // which only moves down, so no page brings it. One a request is still out for is not asked for again
    // (ask_kept); its answer puts it at its rank once, and a request that ends without an answer leaves it kept for
    // the next opening (unasked). A group read from its top asks for none, since its pages bring them; a later
    // opening, the group paging on its own by then, asks by hash for the ones the list doesn't hold yet, which also
    // covers a page of the group that failed and ended its chain.
    function open_group(state, tier) {
        delete state.collapsed[tier];
        var edge = loaded_edge(state);
        var passed = edge === null || tier_of(edge) < tier;
        var from_top = passed && !state.chains[tier];
        if (from_top) state.chains[tier] = { cursor: null, done: false, loading: false };
        var fetch = [];
        for (var hash in state.kept || {}) {
            if (!state.kept.hasOwnProperty(hash) || state.kept[hash] != tier) continue;
            if (state.loaded[hash]) {
                let_go(state, [hash]);
            } else if (!from_top && !(state.asking && state.asking[hash])) {
                fetch.push(hash);
            }
        }
        return { from_top: from_top, fetch: fetch };
    }

    // relevance_order.js: stories about to be asked for by hash with the snapshot (reader.js fetch_relevance_moves),
    // each {story_hash, tier}: kept with its group until an answer lets it go (let_go), with a request out for it.
    function ask_kept(state, places) {
        if (!state.kept) state.kept = {};
        if (!state.asking) state.asking = {};
        for (var i = 0; i < (places || []).length; i++) {
            state.kept[places[i].story_hash] = places[i].tier;
            state.asking[places[i].story_hash] = true;
        }
    }

    // relevance_order.js: stories an answer to a request by hash came back for. Each it brought the list holds now,
    // and one it left out has no place in the list's snapshot any longer (apps/relevance/order.py _arrive), so
    // none is kept.
    function let_go(state, story_hashes) {
        for (var i = 0; i < (story_hashes || []).length; i++) {
            if (state.kept) delete state.kept[story_hashes[i]];
            if (state.asking) delete state.asking[story_hashes[i]];
        }
    }

    // relevance_order.js: stories whose request by hash ended without an answer: they stay kept, with no request out
    // for them now, so their group's next opening asks for them again (open_group).
    function unasked(state, story_hashes) {
        for (var i = 0; i < (story_hashes || []).length; i++) {
            if (state.asking) delete state.asking[story_hashes[i]];
        }
    }

    // relevance_order.js: a press's answer, or its Undo's, carries the snapshot's totals after it (relevance_counts,
    // relevance_hidden), which hold every story it moved in its new group. A loaded story it moved counts from then on
    // in that group, so a read of it since still lowers the right count once; a row that left the list leaves its
    // count to the totals until a page brings it again. A story moved into a collapsed group that its opening would
    // miss is kept for it (keep_places). places are move_places' answer.
    function take_moves(state, answer, places) {
        if (!answer) return;
        if (answer.relevance_counts) state.counts = answer.relevance_counts;
        if ('relevance_hidden' in answer) state.hidden = answer.relevance_hidden || 0;
        keep_places(state, places);
        for (var i = 0; i < (places || []).length; i++) {
            var place = places[i];
            var at = state.loaded[place.story_hash];
            if (at) {
                if (place.place == 'leave') delete state.loaded[place.story_hash];
                else at.tier = place.tier;
            }
            if (state.marked[place.story_hash]) state.marked[place.story_hash].tier = place.tier;
        }
    }

    // relevance_order.js: the groups to draw, top to bottom, each with its header's words and count. A group with no
    // stories has no header: one is drawn for a group with loaded stories, and for a collapsed group with unread
    // stories once the list has paged past where it sits, since paging skips it.
    function groups(state, stories) {
        var tallied = counts(state, stories);
        var loaded = {};
        for (var i = 0; i < stories.length; i++) {
            var tier = story_tier(stories[i]);
            loaded[tier] = (loaded[tier] || 0) + 1;
        }
        var edge = loaded_edge(state);
        var drawn = [];
        for (var t = 0; t < TIERS.length; t++) {
            var value = TIERS[t];
            var collapsed = !!(state.collapsed && state.collapsed[value]);
            var passed = edge === null || tier_of(edge) < value || (tier_of(edge) == value && state.done);
            if (!loaded[value] && !(collapsed && tallied.counts[value] && passed)) continue;
            drawn.push({
                tier: value,
                level: value + 2,
                label: tier_label(value),
                count: tallied.counts[value],
                count_title: interpolate(ngettext('%(count)s unread story', '%(count)s unread stories',
                    tallied.counts[value]), { count: tallied.counts[value] }, true),
                hidden: value == -2 && tallied.hidden ? hidden_text(tallied.hidden) : null,
                collapsed: collapsed
            });
        }
        return drawn;
    }

    // relevance_order.js: the bottom group's header says how many of its unread stories training hides in Newest
    // first and Oldest, which relevance order shows.
    function hidden_text(count) {
        return interpolate(ngettext('%(count)s hidden by training', '%(count)s hidden by training', count),
            { count: count }, true);
    }

    // relevance_order.js: the rank of the last story the list's paging has reached, or null once it has reached the
    // end of the open groups.
    function loaded_edge(state) {
        if (!state || state.done || !state.cursor) return null;
        return parseFloat(String(state.cursor).split(':')[0]);
    }

    // relevance_order.js: the lines at the end of a list in relevance order, once it has paged to its end: unread
    // stories that only collapsed groups hold, with Show; older unread stories the snapshot left out; and a page the
    // server refused, with Refresh.
    function end_lines(state, stories) {
        var lines = [];
        if (state.refused) {
            lines.push({ kind: 'refused', text: gettext('This order is out of date.'), action: 'refresh',
                action_title: gettext('Refresh') });
            return lines;
        }
        var tallied = counts(state, stories).counts;
        var open_unread = 0;
        var collapsed_unread = 0;
        var collapsed_groups = 0;
        for (var t = 0; t < TIERS.length; t++) {
            if (state.collapsed && state.collapsed[TIERS[t]]) {
                collapsed_unread += tallied[TIERS[t]];
                if (tallied[TIERS[t]]) collapsed_groups += 1;
            } else {
                open_unread += tallied[TIERS[t]];
            }
        }
        if (collapsed_unread && !open_unread) {
            lines.push({
                kind: 'collapsed',
                text: interpolate(collapsed_groups == 1 ?
                    ngettext('%(count)s unread in a collapsed group', '%(count)s unread in a collapsed group', collapsed_unread) :
                    ngettext('%(count)s unread in collapsed groups', '%(count)s unread in collapsed groups', collapsed_unread),
                { count: commas(collapsed_unread) }, true),
                action: 'show',
                action_title: gettext('Show')
            });
        }
        if (state.older) lines.push({ kind: 'older', text: gettext('Older unread stories are in Newest first.') });
        return lines;
    }

    // relevance_order.js: what sits above a list in relevance order. The first run card, until the person dismisses
    // it (dismissed); with nothing to go on yet (every story Neutral) the card says so, or once dismissed a quiet line
    // does. Ranking still under way in the background says how many stories wait, and becomes Sort again when the
    // server says they are ranked (ranked, apps/relevance/order.py relevance:ranked), which opens the list afresh:
    // the open list never reorders on its own.
    function intro(state, stories, dismissed) {
        var tallied = counts(state, stories).counts;
        var total = 0;
        for (var t = 0; t < TIERS.length; t++) total += tallied[TIERS[t]];
        var nothing = total > 0 && total == tallied[0] && !state.ranking && !state.unranked;
        var result = { card: null, line: null };
        if (!dismissed) {
            result.card = {
                kind: nothing ? 'nothing' : 'first',
                text: nothing ?
                    gettext("Nothing to go on yet, so every story is Neutral for now. Press More like this or Less like this on a few stories and they'll start to sort.") :
                    gettext("Relevance puts the stories you're most likely to want at the top. It learns from what you read, save, share and train, and from More like this and Less like this."),
                link: nothing ? gettext('How it learns') : gettext('What it has learned')
            };
        }
        if (state.ranked) {
            result.line = { kind: 'ranked', text: ranked_text(state.ranking), action: 'sort', action_title: gettext('Sort again') };
        } else if (state.ranking) {
            result.line = { kind: 'ranking', text: interpolate(ngettext(
                "Ranking %(count)s more story. It'll sort when you open this again.",
                "Ranking %(count)s more stories. They'll sort when you open this again.", state.ranking),
            { count: commas(state.ranking) }, true) };
        } else if (nothing && dismissed) {
            result.line = { kind: 'nothing', text: gettext('Nothing to go on yet, so every story is Neutral for now.') };
        }
        return result;
    }

    function ranked_text(count) {
        if (!count) return gettext('More stories are ranked.');
        return interpolate(ngettext('%(count)s more story is ranked.', '%(count)s more stories are ranked.', count),
            { count: commas(count) }, true);
    }

    function commas(number) {
        return String(number).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    }

    // relevance_order.js: a relevance:ranked:<snapshot> message (apps/relevance/tasks.py RankRelevanceList) is for
    // the open list when it names the list's snapshot. Returns whether it was.
    function heard_ranked(state, message) {
        var match = /^relevance:ranked:(\w+)$/.exec(message || '');
        if (!state || !match || match[1] != state.snapshot) return false;
        state.ranked = true;
        return true;
    }

    // relevance_order.js: which stories mark read on scroll marks in a list in relevance order: the unread ones the
    // reader has scrolled past (before top_story), or on reaching the bottom every unread one, stories training hides
    // included, and never one in a collapsed group, which the reader hasn't seen.
    function scroll_marks(state, stories, top_story, reached_bottom) {
        var marks = [];
        for (var i = 0; i < stories.length; i++) {
            var story = stories[i];
            if (!reached_bottom && story === top_story) break;
            if (hides(state, story) || attr(story, 'read_status')) continue;
            marks.push(story);
        }
        return marks;
    }

    // relevance_order.js: what the open list does with a new story announced for it (reader.js
    // handle_realtime_new_story). asked is the state the list's first page asked with (assetmodel.js
    // relevance_page_request), null for a list not asking for relevance order, which takes new stories as it always
    // has; served is the state the server serves the list in (its stories' relevance). Only a snapshot places a new
    // story, so it waits ("wait") while that first page is out. Once the page gave a snapshot the story is asked for
    // with it ("place", arrival_params) and goes where arrival_places says. When the page failed or answered without
    // one (the order refused, or served by date), the pill counts the story and its tap opens the list afresh
    // ("count"), which sorts it in.
    function arrival_step(asked, served) {
        if (!asked) return null;
        if (!asked.answered && !asked.failed) return 'wait';
        return served && served.snapshot ? 'place' : 'count';
    }

    // relevance_order.js: where each new story fetched by hash with the snapshot goes. The server puts it at the top
    // of its group. When that is above where the list's paging has reached, it joins the list there once; otherwise
    // paging reaches it. A story of a collapsed group only counts there ("collapsed"), as a story a press moves into
    // one does (move_places): the answer's counts hold it, and it is neither offered nor put in the list, and when the
    // group's opening would miss it (opening_misses) it is kept for that opening (kept, keep_places). A story the
    // list holds already, or one without a group (not of this list), goes nowhere.
    function arrival_places(state, arrivals, held) {
        var edge = loaded_edge(state);
        var places = [];
        for (var i = 0; i < arrivals.length; i++) {
            var arrival = arrivals[i];
            var rank = attr(arrival, 'relevance_rank');
            var tier = attr(arrival, 'relevance_tier');
            var place = 'none';
            var kept = false;
            if (typeof rank == 'number' && !(held && held[attr(arrival, 'story_hash')])) {
                if (state.collapsed && state.collapsed[tier]) {
                    place = 'collapsed';
                    kept = opening_misses(state, tier, rank);
                } else {
                    place = edge === null || rank > edge ? 'insert' : 'page';
                }
            }
            places.push({ story: arrival, story_hash: attr(arrival, 'story_hash'), tier: tier, place: place, kept: kept });
        }
        return places;
    }

    // relevance_order.js: an arrival's answer carries the list's counts with the arrivals in them, and the newest
    // story date the snapshot holds now. Each arrival given a place joined the snapshot, so its own date counts too.
    function take_arrivals(state, data) {
        if (!data || refusal(data)) return false;
        if (data.relevance_counts) state.counts = data.relevance_counts;
        if ('relevance_hidden' in data) state.hidden = data.relevance_hidden || 0;
        take_newest(state, data);
        var arrivals = data.stories || [];
        for (var i = 0; i < arrivals.length; i++) {
            if (typeof attr(arrivals[i], 'relevance_rank') == 'number') raise_newest(state, attr(arrivals[i], 'story_timestamp'));
        }
        return true;
    }

    // relevance_order.js: the index a story of this rank takes among stories in the server's order.
    function rank_index(stories, rank) {
        for (var i = 0; i < stories.length; i++) {
            var other = attr(stories[i], 'relevance_rank');
            if (typeof other != 'number' || other < rank) return i;
        }
        return stories.length;
    }

    // relevance_order.js: what a group's menu marks read: the group's unread stories loaded in the list, and its
    // unread stories in the list's snapshot that paging hasn't loaded yet (fetched, read from the snapshot by the
    // group's own paging), which the reader would reach by scrolling. Stories still waiting behind the new stories
    // notice (waiting) arrived after the list opened and the reader hasn't been shown them, so they stay unread.
    // Returns the story hashes to mark, and the ones among them not loaded, for note_marked once they are sent.
    function group_marks(tier, stories, fetched, waiting) {
        var hashes = [];
        var unloaded = [];
        var seen = {};
        for (var i = 0; i < stories.length; i++) {
            var hash = attr(stories[i], 'story_hash');
            seen[hash] = true;
            if (story_tier(stories[i]) != tier || attr(stories[i], 'read_status')) continue;
            hashes.push(hash);
        }
        for (var f = 0; f < (fetched || []).length; f++) {
            var other = fetched[f];
            var other_hash = attr(other, 'story_hash');
            if (seen[other_hash] || (waiting && waiting[other_hash]) || attr(other, 'read_status')) continue;
            if (story_tier(other) != tier) continue;
            seen[other_hash] = true;
            hashes.push(other_hash);
            unloaded.push({ story_hash: other_hash, tier: tier, hidden: story_score(other) < 0 });
        }
        return { hashes: hashes, unloaded: unloaded };
    }

    // relevance_order.js: stories a group's menu marked read before they loaded lower their group's count until
    // they load (note_stories); Undo takes them back.
    function note_marked(state, unloaded) {
        for (var i = 0; i < unloaded.length; i++) {
            state.marked[unloaded[i].story_hash] = { tier: unloaded[i].tier, hidden: unloaded[i].hidden };
        }
    }

    function unmark(state, unloaded) {
        for (var i = 0; i < unloaded.length; i++) delete state.marked[unloaded[i].story_hash];
    }

    // relevance_order.js: stories a group's menu marked read before they loaded that the server lists unread again,
    // as after the team's Undo of the mark (reader.js follow_team_bulk_change), count in their group again. A story
    // read again since stays counted as read. answers maps a site to what its unread stories are
    // (common/team_read_status.js unread_answer). Returns how many came back.
    function unmark_unread(state, answers) {
        var count = 0;
        for (var hash in state.marked) {
            if (!Object.prototype.hasOwnProperty.call(state.marked, hash)) continue;
            var answer = answers[parseInt(hash, 10)];
            if (!answer || !answer.unread[hash]) continue;
            delete state.marked[hash];
            count += 1;
        }
        return count;
    }

    // relevance_order.js: the question a group's Mark as read asks on a list with team sites, before it marks the
    // group read for the teammates who read those sites too (reader.js mark_relevance_group_read). The team keeps its
    // undo for days (apps/team/reads.py TeamBulkRead), of the team's stories only, so a list that also holds sites of
    // the person's own (mixed, common/team_read_status.js mark_question) says the undo is of those.
    function group_mark_question(count, label, mixed, days) {
        var message = mixed ?
            ngettext('Mark the %(count)s unread story in %(group)s read? Team stories among them are read for the teammates who read them too, and you can undo that for %(days)s days.',
                'Mark the %(count)s unread stories in %(group)s read? Team stories among them are read for the teammates who read them too, and you can undo that for %(days)s days.', count) :
            ngettext('Mark the %(count)s unread story in %(group)s read for you and the teammates who read it? You can undo it for %(days)s days.',
                'Mark the %(count)s unread stories in %(group)s read for you and the teammates who read them? You can undo it for %(days)s days.', count);
        return interpolate(message, { count: commas(count), group: label, days: days }, true);
    }

    // relevance_order.js: the notice after a group's Mark as read when the team kept no undo of it (reader.js
    // group_mark_notice), whose Undo marks the same stories unread again while the notice is open.
    function group_mark_notice(count) {
        return interpolate(ngettext('Marked %(count)s story read for you and your teammates',
            'Marked %(count)s stories read for you and your teammates', count),
            { count: commas(count) }, true);
    }

    // relevance_order.js: the small pill a row whose story training colors carries in relevance order: what was
    // trained, in the trainer's colors (like or dislike). intelligence is the story's (apps/analyzer
    // compute_story_score), classifiers the site's (common/assetmodel.js classifiers). Returns null for a story
    // training says nothing about.
    function trained_pill(story, classifiers, feed_title) {
        var score = story_score(story);
        if (!score) return null;
        var intelligence = attr(story, 'intelligence') || {};
        var sign = score > 0 ? 1 : -1;
        var same = function (value) { return value && (value > 0 ? 1 : -1) == sign; };
        var kinds = [
            ['title', ['title', 'title_regex'], gettext('Trained title')],
            ['author', ['author', 'author_regex'], gettext('Trained author')],
            ['tag', ['tags'], gettext('Trained tag')],
            ['text', ['text', 'text_regex'], gettext('Trained text')],
            ['url', ['url', 'url_regex'], gettext('Trained URL')],
            ['prompt', ['prompt'], gettext('AI filter')]
        ];
        classifiers = classifiers || {};
        for (var k = 0; k < kinds.length; k++) {
            var fields = kinds[k][1];
            var matched = false;
            for (var f = 0; f < fields.length; f++) matched = matched || same(intelligence[fields[f]]);
            if (!matched) continue;
            return { like: sign > 0, text: trained_value(kinds[k][0], story, classifiers, sign) || kinds[k][2], tip: kinds[k][2] };
        }
        if (same(intelligence.feed)) return { like: sign > 0, text: feed_title || gettext('Trained site'), tip: gettext('Trained site') };
        return null;
    }

    function trained_value(kind, story, classifiers, sign) {
        var matches = function (map, text) {
            for (var key in map || {}) {
                if (!map.hasOwnProperty(key) || !map[key] || (map[key] > 0 ? 1 : -1) != sign) continue;
                if (text === null || String(text).toLowerCase().indexOf(String(key).toLowerCase()) >= 0) return key;
            }
            return null;
        };
        if (kind == 'title') return matches(classifiers.titles, attr(story, 'story_title') || '');
        if (kind == 'author') return attr(story, 'story_authors') || null;
        if (kind == 'tag') {
            var tags = attr(story, 'story_tags') || [];
            for (var i = 0; i < tags.length; i++) {
                var value = classifiers.tags && classifiers.tags[tags[i]];
                if (value && (value > 0 ? 1 : -1) == sign) return tags[i];
            }
            return tags[0] || null;
        }
        if (kind == 'text') return matches(classifiers.texts, attr(story, 'story_content') || '');
        return null;
    }

    return {
        NEWEST: NEWEST,
        OLDEST: OLDEST,
        RELEVANCE: RELEVANCE,
        TIERS: TIERS,
        offers_relevance: offers_relevance,
        takes_relevance: takes_relevance,
        choose: choose,
        shown_order: shown_order,
        asks_relevance: asks_relevance,
        default_orders: default_orders,
        date_order: date_order,
        new_state: new_state,
        page_params: page_params,
        refusal: refusal,
        take_answer: take_answer,
        take_newest: take_newest,
        tier_of: tier_of,
        compare_ranks: compare_ranks,
        tiers_param: tiers_param,
        group_params: group_params,
        arrival_params: arrival_params,
        follow: follow,
        waits: waits,
        collapsed_from: collapsed_from,
        collapsed_value: collapsed_value,
        tier_label: tier_label,
        hides: hides,
        note_stories: note_stories,
        counts: counts,
        groups: groups,
        hidden_text: hidden_text,
        loaded_edge: loaded_edge,
        move_places: move_places,
        take_moves: take_moves,
        keep_places: keep_places,
        open_group: open_group,
        ask_kept: ask_kept,
        let_go: let_go,
        unasked: unasked,
        end_lines: end_lines,
        intro: intro,
        heard_ranked: heard_ranked,
        scroll_marks: scroll_marks,
        arrival_step: arrival_step,
        arrival_places: arrival_places,
        take_arrivals: take_arrivals,
        rank_index: rank_index,
        group_marks: group_marks,
        note_marked: note_marked,
        unmark: unmark,
        unmark_unread: unmark_unread,
        group_mark_question: group_mark_question,
        group_mark_notice: group_mark_notice,
        trained_pill: trained_pill
    };
});
