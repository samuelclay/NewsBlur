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
    function new_state(place) {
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
            ranking: 0
        };
    }

    // relevance_order.js: what a request for a page of a list in relevance order adds to the list's usual parameters,
    // which are sent on every page and bind its snapshot (its sites, read filter, date filters and infrequent). The
    // first page names no snapshot, so the server takes one; every later page names the snapshot and the last page's
    // cursor. A list not asking for relevance adds nothing.
    function page_params(state, first_page) {
        var params = {};
        if (!state || first_page || !state.snapshot) return params;
        params.relevance_snapshot = state.snapshot;
        if (state.cursor) params.relevance_cursor = state.cursor;
        return params;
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
        return { served: served, done: state.done, refused: null };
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
        tier_of: tier_of,
        compare_ranks: compare_ranks
    };
});
