NEWSBLUR.Views.StoryListView = Backbone.View.extend({

    el: '.NB-feed-stories',

    events: {
        "click .NB-feed-story-premium-only a": function (e) {
            e.preventDefault();
            // story_list_view.js: The notice link's data-feature names the tier
            // line to highlight (river, saved-tags, or search).
            NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: $(e.currentTarget).data('feature') });
        }
    },

    initialize: function () {
        _.bindAll(this, 'check_feed_view_scrolled_to_bottom',
            'check_feed_view_scrolling_from_top',
            'scroll');
        this.collection.bind('reset', this.reset_flags, this);
        this.collection.bind('reset', this.render, this);
        this.collection.bind('reset', this.reset_story_positions, this);
        this.collection.bind('add', this.add, this);
        this.collection.bind('add', this.reset_story_positions, this);
        this.collection.bind('no_more_stories', this.check_premium_river, this);
        this.collection.bind('no_more_stories', this.check_premium_search, this);
        this.collection.bind('change:selected', this.switch_story_view, this);
        this.collection.bind('change:selected', this.show_only_selected_story, this);
        this.collection.bind('change:selected', this.check_feed_view_scrolled_to_bottom, this);
        this.$el.bind('mousemove', _.bind(this.handle_mousemove_feed_view, this));
        NEWSBLUR.reader.$s.$feed_scroll.scroll(this.scroll);
        this.reset_flags();
    },

    reset_flags: function () {
        // story_list_view.js: Skip event-triggered resets during briefing view
        // to avoid destroying story views and resetting scroll position.
        if (NEWSBLUR.reader.flags.briefing_view &&
            arguments.length && arguments[0] && arguments[0].models) {
            return;
        }
        this.stop_maintaining_scroll();
        this.clear();
        this.cache = {
            story_pane_position: null,
            feed_title_floater_feed_id: null,
            feed_view_story_positions: {},
            feed_view_story_positions_keys: [],
            latest_mark_read_scroll_position: -1
        };
        this.flags = {
            mousemove_timeout: false,
            maintaining_scroll: null
        };
        this.counts = {
            positions_timer: 0
        };
    },

    // ==========
    // = Render =
    // ==========

    render: function (options) {
        // story_list_view.js: When triggered by a collection reset event in
        // briefing view, skip re-rendering to avoid resetting scroll position.
        // Backbone passes the collection as the first arg on reset events.
        if (NEWSBLUR.reader.flags.briefing_view &&
            arguments.length && arguments[0] && arguments[0].models) {
            return;
        }
        // console.log(["Rendering story list", NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')]);
        if (!_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) return;

        // story_options_popover.js switches between one and all stories around the open article.
        var keep = options && options.keep_view;
        if (keep) this.stories = _.without(this.stories, keep);
        // reader.js can redraw the current layout without resetting the collection or its paging state.
        this.destroy_story_views();
        var collection = this.collection;
        var stories = _.compact(this.collection.map(function (story) {
            if (keep && keep.model === story) return keep;
            var view = new NEWSBLUR.Views.StoryDetailView({
                model: story,
                collection: collection
            });
            if (NEWSBLUR.assets.preference('feed_view_single_story')) {
                return view;
            } else {
                return view.render();
            }
        }));

        if (NEWSBLUR.assets.preference('feed_view_single_story')) {
            this.show_correct_explainer();
            if (keep && keep._truncated) keep.expand_story({ instant: true });
        } else if (keep) {
            var elements = _.pluck(stories, 'el');
            var index = _.indexOf(elements, keep.el);
            keep.$el.before(elements.slice(0, index)).after(elements.slice(index + 1));
            _.invoke(_.without(stories, keep), 'attach_handlers');
        } else {
            this.$el.html(_.pluck(stories, 'el'));
            _.invoke(stories, 'attach_handlers');
        }
        this.render_timeless_filter_bar();
        this.stories = stories;
        if (NEWSBLUR.assets.preference('feed_view_single_story') && !keep &&
            NEWSBLUR.reader.active_story && NEWSBLUR.reader.active_story.get('selected')) {
            this.show_only_selected_story(NEWSBLUR.reader.active_story);
        }
        if (keep) this.show_no_more_stories();
        _.defer(this.check_feed_view_scrolled_to_bottom);
        this.end_loading();
    },

    // story_list_view.js: Mount TimelessFilterView inside the visible article stream when
    // Full layout hides the story-titles pane so sort, length, and topic controls stay reachable.
    render_timeless_filter_bar: function () {
        var layout = NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        if (!NEWSBLUR.reader.is_timeless_feed() || layout !== 'full') {
            if (this.timeless_filter_view) {
                this.timeless_filter_view.$el.detach();
            }
            this._timeless_motion_scope = null;
            return;
        }
        if (!this.timeless_filter_view) {
            this.timeless_filter_view = new NEWSBLUR.Views.TimelessFilterView();
        }
        this.timeless_filter_view.render();
        if (this.timeless_filter_view.el.parentNode !== this.el) {
            this.$el.prepend(this.timeless_filter_view.el);
        }
        this.timeless_filter_view.delegateEvents();
        // story_list_view.js: Match the story-titles header entrance on feed switches while
        // keeping the bar steady across same-feed filter reloads.
        if (this._timeless_motion_scope !== NEWSBLUR.reader.active_feed) {
            this._timeless_motion_scope = NEWSBLUR.reader.active_feed;
            if (NEWSBLUR.motion && NEWSBLUR.motion.enter) {
                NEWSBLUR.motion.enter(this.timeless_filter_view.el, 0, 16, 175);
            }
        }
    },

    add: function (options) {
        if (!_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) return;

        if (options.added) {
            var collection = this.collection;
            // story_list_view.js: stories.js insert_realtime_stories names the stories it placed inside the list;
            // a page that loaded is the last stories in the collection.
            var added = options.inserted || this.collection.models.slice(-1 * options.added);
            var stories = _.compact(_.map(added, function (story) {
                if (story.story_view) return;
                var view = new NEWSBLUR.Views.StoryDetailView({
                    model: story,
                    collection: collection
                });
                if (NEWSBLUR.assets.preference('feed_view_single_story')) {
                    return view;
                } else {
                    return view.render();
                }
            }));
            if (!NEWSBLUR.assets.preference('feed_view_single_story')) {
                if (options.inserted) {
                    // story_list_view.js: placed last to first, so the story after each one is already in place.
                    var placing = _.sortBy(stories, function (view) {
                        return -collection.indexOf(view.model);
                    });
                    _.each(placing, function (view) {
                        // story_list_view.js: before the next story whose view is in this list, skipping any whose
                        // story view lives elsewhere.
                        var next_el = null;
                        for (var i = collection.indexOf(view.model) + 1; i < collection.length && !next_el; i++) {
                            var next_view = collection.at(i).story_view;
                            if (next_view && next_view.el.parentNode === this.el) next_el = next_view.el;
                        }
                        if (next_el) {
                            this.el.insertBefore(view.el, next_el);
                        } else {
                            this.$el.append(view.el);
                        }
                    }, this);
                } else {
                    this.$el.append(_.pluck(stories, 'el'));
                }
                _.invoke(stories, 'attach_handlers');
            }

            this.stories = this.stories.concat(stories);
            if (options.inserted) {
                this.stories = _.sortBy(this.stories, function (view) {
                    return collection.indexOf(view.model);
                });
            }
            _.defer(this.check_feed_view_scrolled_to_bottom);
            this.show_correct_explainer();
        } else {
            this.show_no_more_stories();
        }

        this.end_loading();
    },

    // story_list_view.js: after a press in relevance order (reader.js place_relevance_moves), the stories it moved
    // take their new places among the stories drawn here, in the list's order, as their rows do in the story titles
    // (story_titles_view.js move_relevance_rows), and the stories that left the list go, torn down as clear() tears
    // down every story, so nothing holds or calls them after. Nothing moves above the story the reader is on, so the
    // pane doesn't jump; the stories' places are measured again for the feed view's scrolling.
    move_relevance_stories: function (moved, left) {
        if (!this.stories) return;
        var gone = _.filter(this.stories, function (view) { return _.contains(left, view.model); });
        _.invoke(gone, 'destroy');
        this.stories = _.difference(this.stories, gone);
        var collection = this.collection;
        var placing = _.sortBy(_.filter(this.stories, function (view) {
            return _.contains(moved, view.model) && view.el.parentNode === this.el;
        }, this), function (view) { return -collection.indexOf(view.model); });
        _.each(placing, function (view) {
            // story_list_view.js: before the next story whose view is in this list, as add places inserted stories.
            var next_el = null;
            for (var i = collection.indexOf(view.model) + 1; i < collection.length && !next_el; i++) {
                var next_view = collection.at(i).story_view;
                if (next_view && next_view !== view && next_view.el.parentNode === this.el) next_el = next_view.el;
            }
            if (next_el) {
                this.el.insertBefore(view.el, next_el);
            } else {
                this.$el.append(view.el);
            }
        }, this);
        this.stories = _.sortBy(this.stories, function (view) { return collection.indexOf(view.model); });
        if (gone.length || placing.length) this.reset_story_positions();
    },

    depart: function () {
        // story_list_view.js: reader.js reset_feed fades the open stories out before it scrolls this pane
        // to the top and empties it. Layout switches call clear() without fading.
        NEWSBLUR.motion.depart(this.el, { snapshot_layout: true });
    },

    destroy_story_views: function () {
        _.invoke(this.stories, 'destroy');
        this.stories = [];
    },

    clear: function () {
        this.destroy_story_views();
        this.$el.empty();
        // story_list_view.js: Reset the Timeless filter entrance scope only when leaving
        // Timeless so same-feed filter reloads do not replay the header animation.
        if (!NEWSBLUR.reader || !NEWSBLUR.reader.is_timeless_feed()) {
            this._timeless_motion_scope = null;
        }
        this.collection.page_fill_outs = 0;
        this.collection.no_more_stories = false;
        this.clear_explainer();
    },

    clear_explainer: function () {
        this.$(".NB-story-list-empty").remove();
        this.$el.removeClass("NB-empty");
    },

    show_correct_explainer: function () {
        if (NEWSBLUR.assets.preference('feed_view_single_story') &&
            NEWSBLUR.assets.stories.visible().length) {
            this.show_explainer_single_story_mode();
        } else if (!NEWSBLUR.assets.stories.visible().length) {
            this.show_explainer_no_stories();
        } else {
            this.clear_explainer();
        }
    },

    show_explainer_single_story_mode: function () {
        this.clear_explainer();

        if (NEWSBLUR.reader.active_story) return;

        var $empty = $.make("div", { className: "NB-story-list-empty" }, [
            $.make('div', { className: 'NB-world' }),
            gettext('Select a story to read')
        ]);

        this.$el.append($empty);
    },

    show_explainer_no_stories: function () {
        this.clear_explainer();

        if (NEWSBLUR.reader.active_story) return;
        if (!this.collection.no_more_stories) return;

        var counts = NEWSBLUR.reader.get_unread_count();
        var unread_view_score = NEWSBLUR.reader.get_unread_view_score();
        var hidden_stories = false;
        if (unread_view_score > 0 && (counts['nt'] || counts['ng'])) {
            hidden_stories = counts['nt'] + counts['ng'];
        } else if (unread_view_score >= 0 && counts['ng']) {
            hidden_stories = counts['ng'];
        }
        if (NEWSBLUR.reader.flags.search) {
            hidden_stories = false;
        }
        var $empty = $.make("div", { className: "NB-story-list-empty" }, [
            gettext('No stories to read'),
            $.make('div', { className: 'NB-world' }),
            (hidden_stories && $.make('div', { className: 'NB-story-list-empty-subtitle' },
                interpolate(ngettext('There is %(count)s hidden story', 'There are %(count)s hidden stories', hidden_stories),
                    { count: Inflector.commas(hidden_stories) }, true)
            ))
        ]);

        this.$el.append($empty);

        this.$el.addClass("NB-empty");
    },

    // ===========
    // = Actions =
    // ===========

    scroll_to_selected_story: function (story, options) {
        options = options || {};
        if (!story) story = NEWSBLUR.reader.active_story;
        if (!story || !story.story_view) return;
        var $story = story.story_view.$el;

        if (NEWSBLUR.assets.preference('feed_view_single_story')) {
            options.immediate = true;
        }
        if (!NEWSBLUR.motion.duration(1)) options.immediate = true;
        if (options.scroll_to_comments) {
            $story = $('.NB-feed-story-comments', $story);
        }

        if (options.only_if_hidden && NEWSBLUR.reader.$s.$feed_scroll.isScrollVisible($story, true)) {
            return;
        }

        if (!options.scroll_to_top && !$story.closest(NEWSBLUR.reader.$s.$feed_scroll).length) {
            console.log(['Story not visible, not scrolling', $story]);
            return;
        }

        this.stop_maintaining_scroll();
        clearTimeout(NEWSBLUR.reader.locks.scrolling);
        NEWSBLUR.reader.flags.scrolling_by_selecting_story_title = true;
        var self = this;
        var scroll_to = options.scroll_to_top ? 0 : $story;
        NEWSBLUR.reader.$s.$feed_scroll.stop().scrollTo(scroll_to, {
            duration: options.immediate ? 0 : 340,
            axis: 'y',
            easing: 'easeInOutQuint',
            offset: options.scroll_offset || 0,
            queue: false,
            onAfter: function () {
                NEWSBLUR.reader.locks.scrolling = setTimeout(function () {
                    NEWSBLUR.reader.flags.scrolling_by_selecting_story_title = false;
                }, 100);
                self.maintain_scroll_position(story, options);
            }
        });
    },

    show_only_selected_story: function (model) {
        if (!model) model = NEWSBLUR.reader.active_story;
        if (!NEWSBLUR.assets.preference('feed_view_single_story')) return;
        if (!_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) return;
        if (!model.get('selected')) {
            return;
        }

        this.clear_explainer();

        if (this.timeless_filter_view) {
            this.timeless_filter_view.$el.detach();
        }

        this.collection.any(_.bind(function (story) {
            if (story && story.get('selected') && story.story_view) {
                this.$el.html(story.story_view.el);
                story.story_view.setElement(story.story_view.el);
                story.story_view.render();
                return true;
            }
        }, this));

        this.render_timeless_filter_bar();
        this.show_no_more_stories();
    },

    show_no_more_stories: function () {
        if (!this.collection.no_more_stories) return;

        if (!NEWSBLUR.assets.stories.visible().length) {
            this.show_explainer_no_stories();
            // return;
        }

        var pane_height = NEWSBLUR.reader.$s.$story_pane.height();
        var indicator_position = NEWSBLUR.assets.preference('lock_mouse_indicator');
        var endbar_height = 20;
        if (indicator_position &&
            _.contains(['full', 'split'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
            var last_visible_story = _.last(NEWSBLUR.assets.stories.visible());
            var last_story_height = last_visible_story && last_visible_story.story_view && last_visible_story.story_view.$el.height() || 100;
            var last_story_offset = _.last(this.cache.feed_view_story_positions_keys) || 0;
            endbar_height = pane_height - indicator_position - last_story_height;
            if (endbar_height <= 20) endbar_height = 20;

            var empty_space = pane_height - last_story_offset - last_story_height - endbar_height;
            if (empty_space > 0) endbar_height += empty_space + 1;
            // console.log(["endbar height full/split", endbar_height, empty_space, pane_height, last_story_offset, last_story_height]);
        }

        NEWSBLUR.motion.remove(this.$('.NB-end-line'));
        if (NEWSBLUR.assets.preference('feed_view_single_story')) {
            var last_story = NEWSBLUR.assets.stories.last();
            if (last_story && !last_story.get('selected')) return;
        }

        endbar_height /= 2; // Splitting padding between top and bottom
        var $end_stories_line = $.make('div', {
            className: 'NB-end-line'
        }, [
            $.make('div', { className: 'NB-fleuron' })
        ]).css('paddingBottom', endbar_height).css('paddingTop', endbar_height);

        this.$el.append($end_stories_line);
    },

    show_stories_preference_in_feed_view: function (is_creating) {
        if (NEWSBLUR.reader.active_story &&
            NEWSBLUR.assets.preference('feed_view_single_story')) {
            this.$el.removeClass('NB-feed-view-feed').addClass('NB-feed-view-story');
            NEWSBLUR.reader.$s.$feed_stories.scrollTop('0px');
            this.flags['feed_view_positions_calculated'] = false;
        } else {
            this.$el.removeClass('NB-feed-view-story').addClass('NB-feed-view-feed');
            NEWSBLUR.reader.show_story_titles_above_intelligence_level({ 'animate': false });
        }
        this.cache.story_pane_position = NEWSBLUR.reader.$s.$story_pane.offset().top;;
    },

    fill_out: function (options) {
        if (this.collection.no_more_stories ||
            !NEWSBLUR.reader.flags.story_titles_closed) {
            return;
        }

        options = options || {};

        if (this.collection.page_fill_outs < NEWSBLUR.reader.constants.FILL_OUT_PAGES &&
            !this.collection.no_more_stories) {
            // var $last = this.$('.NB-feed-story:visible:last');
            // var container_height = NEWSBLUR.reader.$s.$story_titles.height();
            // NEWSBLUR.log(["fill out", $last.length && $last.position().top, container_height, $last.length, NEWSBLUR.reader.$s.$story_titles.scrollTop()]);
            this.collection.page_fill_outs += 1;
            _.delay(_.bind(function () {
                this.scroll();
            }, this), 10);
        }
    },

    show_loading: function (options) {
        options = options || {};
        if (this.collection.no_more_stories) return;

        var $feed_scroll = NEWSBLUR.reader.$s.$feed_scroll;
        this.$('.NB-end-line').remove();
        var $endline = $.make('div', { className: "NB-end-line NB-load-line NB-short" });
        $endline.css({ 'background': '#FFF' });
        $feed_scroll.append($endline);
        NEWSBLUR.motion.enter($endline[0], 0, 10);
    },

    check_premium_river: function () {
        if (!NEWSBLUR.Globals.is_premium &&
            NEWSBLUR.Globals.is_authenticated &&
            !NEWSBLUR.reader.flags['timeless_view'] &&
            NEWSBLUR.reader.flags['river_view']) {
            this.show_no_more_stories();
            this.append_river_premium_only_notification();
        } else if (this.collection.no_more_stories) {
            this.show_no_more_stories();
        }
    },

    check_premium_search: function () {
        if (!NEWSBLUR.Globals.is_premium &&
            !NEWSBLUR.reader.flags['timeless_view'] &&
            NEWSBLUR.reader.flags.search) {
            this.show_no_more_stories();
            this.append_search_premium_only_notification();
        }
    },

    end_loading: function () {
        var $endbar = NEWSBLUR.reader.$s.$feed_scroll.find('.NB-end-line');
        NEWSBLUR.motion.remove($endbar);

        if (this.collection.no_more_stories) {
            this.show_no_more_stories();
        }
    },

    // story_list_view.js: Each premium notice is one complete translated sentence whose
    // %(link_start)s/%(link_end)s markers wrap the upgrade link.
    make_premium_only_text: function (message, feature) {
        var link_start = '<a href="#" class="NB-splash-link"' +
            (feature ? ' data-feature="' + feature + '"' : '') + '>';
        var $text = $.make('div', { className: 'NB-feed-story-premium-only-text' });
        $text.html(interpolate(_.escape(message), { link_start: link_start, link_end: '</a>' }, true));
        return $text;
    },

    append_river_premium_only_notification: function () {
        var message = gettext('The full River of News is a %(link_start)spremium feature%(link_end)s.');
        var feature = 'river';
        if (NEWSBLUR.reader.flags['starred_view']) {
            if (NEWSBLUR.reader.flags['starred_highlights']) {
                message = gettext('Reading saved story highlights is a %(link_start)spremium feature%(link_end)s.');
            } else {
                message = gettext('Reading saved stories by tag is a %(link_start)spremium feature%(link_end)s.');
            }
            feature = 'saved-tags';
        }
        if (NEWSBLUR.reader.active_feed == "read") {
            message = gettext('This read stories list is a %(link_start)spremium feature%(link_end)s.');
            feature = null;
        }

        var $notice = $.make('div', { className: 'NB-feed-story-premium-only' }, [
            this.make_premium_only_text(message, feature)
        ]);
        this.$('.NB-feed-story-premium-only').remove();
        if (_.contains(['full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
            $(".NB-story-list-empty").append($notice);
        } else {
            this.$(".NB-end-line").append($notice);
        }

        // console.log(["append_search_premium_only_notification", this.$(".NB-end-line")]);
    },

    append_search_premium_only_notification: function () {
        var $notice = $.make('div', { className: 'NB-feed-story-premium-only' }, [
            this.make_premium_only_text(gettext('Search is a %(link_start)spremium feature%(link_end)s.'), 'search')
        ]);
        this.$('.NB-feed-story-premium-only').remove();
        this.$(".NB-end-line").append($notice);
    },

    // =============
    // = Positions =
    // =============

    is_feed_loaded_for_location_fetch: function () {
        var images_begun = NEWSBLUR.assets.stories.any(function (s) {
            return !_.isUndefined(s.get('images_loaded'));
        });
        if (images_begun) {
            var images_loaded = NEWSBLUR.assets.stories.all(function (s) {
                return s.get('images_loaded');
            });
            return images_loaded;
        }

        return images_begun;
    },

    prefetch_story_locations_in_feed_view: function () {
        var self = this;
        var stories = NEWSBLUR.assets.stories;
        if (!_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) return;
        if (NEWSBLUR.assets.preference('feed_view_single_story')) return;

        // NEWSBLUR.log(['Prefetching Feed', this.flags['feed_view_positions_calculated'],  this.is_feed_loaded_for_location_fetch()]);

        if (!NEWSBLUR.assets.stories.size()) return;

        if (!this.flags['feed_view_positions_calculated']) {

            $.extend(this.cache, {
                'feed_view_story_positions': {},
                'feed_view_story_positions_keys': []
            });

            NEWSBLUR.assets.stories.any(_.bind(function (story) {
                if (!story.story_view) return;
                this.determine_feed_view_story_position(story);
                var $story = story.story_view.$el;
                if (!$story || !$story.length || this.flags['feed_view_positions_calculated']) {
                    return true;
                }
            }, this));

            clearTimeout(this.flags['prefetch']);
            this.flags['prefetch'] = setTimeout(_.bind(function () {
                if (!this.flags['feed_view_positions_calculated']) {
                    this.prefetch_story_locations_in_feed_view();
                }
            }, this), 2000);
        }

        if (this.is_feed_loaded_for_location_fetch()) {
            this.fetch_story_locations_in_feed_view({ 'reset_timer': true });
        } else {
            // NEWSBLUR.log(['Still loading feed view...', this.cache.feed_view_story_positions_keys.length]);
        }
    },

    fetch_story_locations_in_feed_view: function (options) {
        options = options || {};
        var stories = NEWSBLUR.assets.stories;

        if (!_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) return;
        if (NEWSBLUR.assets.preference('feed_view_single_story')) return;
        if (!stories || !stories.length) return;
        if (options.reset_timer) this.counts['positions_timer'] = 0;

        $.extend(this.cache, {
            'feed_view_story_positions': {},
            'feed_view_story_positions_keys': []
        });

        NEWSBLUR.assets.stories.each(_.bind(function (story) {
            this.determine_feed_view_story_position(story);
        }, this));

        this.flags['feed_view_positions_calculated'] = true;
        // NEWSBLUR.log(['Feed view entirely loaded', NEWSBLUR.assets.stories.length + " stories", this.counts['positions_timer']/1000 + " sec delay"]);

        this.counts['positions_timer'] = Math.min(Math.max(this.counts['positions_timer'] + 1000, 1000), 15 * 1000);
        clearTimeout(this.flags['next_fetch']);
        this.flags['next_fetch'] = _.delay(_.bind(this.fetch_story_locations_in_feed_view, this),
            this.counts['positions_timer']);
    },

    determine_feed_view_story_position: function (story) {
        if (!story.story_view) return;
        var $story = story.story_view.$el;
        if (story && $story.is(':visible')) {
            var position_original = parseInt($story.position().top, 10);
            var position_offset = parseInt($story.offsetParent().scrollTop(), 10);
            var position = position_original + position_offset;
            this.cache.feed_view_story_positions[position] = story;
            this.cache.feed_view_story_positions_keys.push(position);
            this.cache.feed_view_story_positions_keys.sort(function (a, b) { return a - b; });
            // NEWSBLUR.log(['Positioning story', position, story.get('story_title')]);
        }
    },

    check_feed_view_scrolled_to_bottom: function (model, selected) {
        // console.log(['check_feed_view_scrolled_to_bottom', model, selected]);
        if (!_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) return;
        if (NEWSBLUR.assets.preference('feed_view_single_story')) return;
        if (this.collection.no_more_stories) return;
        if (!NEWSBLUR.assets.stories.size()) return;
        if (!NEWSBLUR.reader.active_feed) return;
        if (selected === false) return;
        // story_list_view.js: Never paginate from a hidden story pane (e.g. mobile single-pane
        // story list), where zeroed heights would otherwise trigger an infinite pagination storm.
        if (!NEWSBLUR.reader.$s.$feed_scroll.is(':visible')) return;

        var last_story = _.last(NEWSBLUR.assets.stories.visible());
        if (!last_story || last_story.get('selected')) {
            NEWSBLUR.reader.load_page_of_feed_stories({ scroll_to_loadbar: false });
            return;
        }
        if (NEWSBLUR.assets.preference('feed_view_single_story')) return;

        if (!last_story.story_view) return;

        var $last_story = last_story.story_view.$el;
        if (!$last_story.length || !$last_story.is(':visible')) return;
        var container_offset = NEWSBLUR.reader.$s.$feed_scroll.position().top;
        var full_height = $last_story.offset().top + $last_story.height() - container_offset;
        var visible_height = NEWSBLUR.reader.$s.$feed_scroll.height() * 2;
        var scroll_y = NEWSBLUR.reader.$s.$feed_scroll.scrollTop();

        // Fudge factor is simply because it looks better at 64 pixels off.
        // NEWSBLUR.log(['check_feed_view_scrolled_to_bottom', full_height, container_offset, visible_height, scroll_y, NEWSBLUR.reader.flags['opening_feed']]);
        if ((visible_height + 2048) >= full_height) {
            // NEWSBLUR.log(['check_feed_view_scrolled_to_bottom', full_height, container_offset, visible_height, scroll_y, NEWSBLUR.reader.flags['opening_feed']]);
            NEWSBLUR.reader.load_page_of_feed_stories({ scroll_to_loadbar: false });
        }
    },

    check_feed_view_scrolling_from_top: function (scroll_top) {
        var cursor_position = NEWSBLUR.reader.cache.mouse_position_y + scroll_top;
        var positions = this.cache.feed_view_story_positions_keys;
        _.any(positions, _.bind(function (position) {
            if (position > cursor_position) return true;
            if (position <= this.cache.latest_mark_read_scroll_position) return false;

            var story = this.cache.feed_view_story_positions[position];
            if (!story.get('read_status')) story.mark_read();

            this.cache.latest_mark_read_scroll_position = position;
            return false;
        }, this));
    },

    reset_story_positions: function (models) {
        if (!_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) return;
        if (NEWSBLUR.assets.preference('feed_view_single_story')) return;

        if (!models || !models.length) {
            models = NEWSBLUR.assets.stories;
        }
        if (!models.length) return;

        this.flags['feed_view_positions_calculated'] = false;

        if (this.cache.story_pane_position == null) {
            this.cache.story_pane_position = NEWSBLUR.reader.$s.$story_pane.offset().top;
        }

        models.each(_.bind(function (story) {
            if (!story.story_view) return;
            var image_count = story.story_view.$('.NB-feed-story-content img').length;
            if (!image_count) {
                // NEWSBLUR.log(["No images", story.get('story_title')]);
                story.set('images_loaded', true);
            } else if (!story.get('images_loaded')) {
                // Progressively load the images in each story, so that when one story
                // loads, the position is calculated and the next story can calculate
                // its position (after its own images are loaded).
                story.set('images_loaded', false);
                (function (story, image_count) {
                    story.story_view.$('.NB-feed-story-content img').on('load', function () {
                        // NEWSBLUR.log(['Loaded image', story.get('story_title'), image_count]);
                        if (image_count <= 1) {
                            story.set('images_loaded', true);
                        } else {
                            image_count--;
                        }
                        return true;
                    });
                })(story, image_count);
            }
        }, this));

        this.prefetch_story_locations_in_feed_view();
    },

    switch_story_view: function (story, selected, options) {
        // console.log(['switch_story_view list', story, selected, options]);
        options = options || {};
        if (selected && !options.selected_by_scrolling) {
            var story_view = NEWSBLUR.assets.view_setting(story.get('story_feed_id'), 'view');
            if (story_view != NEWSBLUR.reader.story_view) {
                var slide = !options.selected_automatically;
                console.log(['story list, switch story view', NEWSBLUR.reader.story_view]);
                NEWSBLUR.reader.set_correct_story_view_for_feed();
                // story_list_view.js: a story picked by hand whose site keeps another view slides the story pane
                // across to it (reader.js position_story_pane), as the view buttons do; automatic open selection jumps.
                NEWSBLUR.reader.switch_to_correct_view({ slide: slide });
                NEWSBLUR.reader.switch_taskbar_view(null, { slide: slide });
            }
        }
    },

    // ==========
    // = Events =
    // ==========

    handle_mousemove_feed_view: function (e) {
        var self = this;

        if (NEWSBLUR.assets.preference('feed_view_single_story')) {
            return NEWSBLUR.reader.hide_mouse_indicator();
        } else {
            NEWSBLUR.reader.show_mouse_indicator();
        }

        if (parseInt(NEWSBLUR.assets.preference('lock_mouse_indicator'), 10)) {
            return;
        }

        // console.log(["mousemove", e.pageY, this.cache.story_pane_position, NEWSBLUR.reader.cache.mouse_position_y]);
        NEWSBLUR.reader.cache.mouse_position_y = e.pageY - this.cache.story_pane_position;
        NEWSBLUR.reader.$s.$mouse_indicator.css('top', NEWSBLUR.reader.cache.mouse_position_y - 8);

        if (this.flags['mousemove_timeout'] ||
            NEWSBLUR.reader.flags['scrolling_by_selecting_story_title']) {
            return;
        }

        var from_top = NEWSBLUR.reader.cache.mouse_position_y + NEWSBLUR.reader.$s.$feed_scroll.scrollTop();
        var offset = this.cache.offset || 0;
        if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full' && !this.cache.offset) {
            offset = this.cache.offset = this.$el.siblings().height();
        }
        var position = from_top - offset;
        var positions = this.cache.feed_view_story_positions_keys;
        var closest = $.closest(position, positions);
        var story = this.cache.feed_view_story_positions[positions[closest]];
        // console.log(["mousemove", from_top, offset, position, positions]);
        if (!story) return;
        if (!story.get('selected')) {
            story.set('selected', true, { selected_by_scrolling: true, mouse: true, immediate: true });
        }
    },

    maintain_scroll_position: function (story, options) {
        if (NEWSBLUR.assets.preference('feed_view_single_story')) return;
        if (options && options.scroll_to_top) return;
        if (!story || !story.story_view) return;

        var $target = (options && options.scroll_to_comments)
            ? story.story_view.$('.NB-feed-story-comments')
            : story.story_view.$el;
        if (!$target || !$target.length) return;

        var self = this;
        var $feed_scroll = NEWSBLUR.reader.$s.$feed_scroll;
        var scroll_offset = (options && options.scroll_offset) || 0;
        var DRIFT_THRESHOLD = 10;
        var MONITORING_DURATION = 2000;

        this.flags['maintaining_scroll'] = {
            raf_handle: null,
            correcting: false,
            expired: false,
            cancel_timeout: null
        };
        var state = this.flags['maintaining_scroll'];

        $feed_scroll.on(
            'wheel.maintain_scroll mousedown.maintain_scroll touchstart.maintain_scroll',
            function () {
                console.log(['maintain_scroll: cancelled by user interaction']);
                self.stop_maintaining_scroll();
            }
        );
        $(document).on('keydown.maintain_scroll', function () {
            console.log(['maintain_scroll: cancelled by keyboard']);
            self.stop_maintaining_scroll();
        });

        state.cancel_timeout = setTimeout(function () {
            if (self.flags['maintaining_scroll'] !== state) return;
            // Let jquery.scrollTo.js finish the last correction. User input can still interrupt it.
            state.expired = true;
            if (!state.correcting) self.stop_maintaining_scroll();
        }, MONITORING_DURATION);

        console.log(['maintain_scroll: started', story.get('story_title')]);

        var check = function () {
            if (self.flags['maintaining_scroll'] !== state || state.expired) return;
            if (!$target.closest($feed_scroll).length) {
                self.stop_maintaining_scroll();
                return;
            }
            if (state.correcting) {
                state.raf_handle = requestAnimationFrame(check);
                return;
            }

            var container_top = $feed_scroll[0].getBoundingClientRect().top;
            var target_top = $target[0].getBoundingClientRect().top;
            var drift = (target_top - container_top) + scroll_offset;

            if (Math.abs(drift) > DRIFT_THRESHOLD) {
                console.log(['maintain_scroll: correcting drift', drift, story.get('story_title')]);
                state.correcting = true;

                clearTimeout(NEWSBLUR.reader.locks.scrolling);
                NEWSBLUR.reader.flags.scrolling_by_selecting_story_title = true;

                $feed_scroll.stop().scrollTo($target, {
                    duration: 200,
                    axis: 'y',
                    easing: 'easeOutQuint',
                    offset: scroll_offset,
                    queue: false,
                    onAfter: function () {
                        if (self.flags['maintaining_scroll'] !== state) return;
                        state.correcting = false;
                        if (state.expired) self.stop_maintaining_scroll();
                        NEWSBLUR.reader.locks.scrolling = setTimeout(function () {
                            NEWSBLUR.reader.flags.scrolling_by_selecting_story_title = false;
                        }, 100);
                    }
                });
            }

            state.raf_handle = requestAnimationFrame(check);
        };

        state.raf_handle = requestAnimationFrame(check);
    },

    stop_maintaining_scroll: function () {
        var state = this.flags && this.flags['maintaining_scroll'];
        if (!state) return;

        if (state.raf_handle) {
            cancelAnimationFrame(state.raf_handle);
        }
        if (state.cancel_timeout) {
            clearTimeout(state.cancel_timeout);
        }

        // jquery.scrollTo.js won't run onAfter when interrupted. A wheel or touch
        // during a correction must take over scrolling and release the selection lock.
        if (state.correcting) {
            NEWSBLUR.reader.$s.$feed_scroll.stop();
            NEWSBLUR.reader.flags.scrolling_by_selecting_story_title = false;
        }
        NEWSBLUR.reader.$s.$feed_scroll.off('.maintain_scroll');
        $(document).off('.maintain_scroll');
        this.flags['maintaining_scroll'] = null;
    },

    scroll: function (elem, e) {
        var self = this;
        var story_view = NEWSBLUR.reader.story_view;
        var offset = this.cache.offset || 0;
        if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full' && !this.cache.offset) {
            // offset = this.cache.offset = $(".NB-feed-story-view-header").outerHeight();
        }

        if ((story_view == 'feed' ||
            (story_view == 'page' && NEWSBLUR.reader.flags['page_view_showing_feed_view'])) &&
            !NEWSBLUR.reader.flags['scrolling_by_selecting_story_title'] &&
            !NEWSBLUR.assets.preference('feed_view_single_story')) {
            var scroll_top = NEWSBLUR.reader.$s.$feed_scroll.scrollTop();
            var from_top = NEWSBLUR.reader.cache.mouse_position_y + scroll_top;
            var position = from_top - offset;
            var positions = this.cache.feed_view_story_positions_keys;
            var closest = $.closest(position, positions);
            var story = this.cache.feed_view_story_positions[positions[closest]];

            if (!story) return;
            // NEWSBLUR.log(["Scroll Feed", NEWSBLUR.reader.cache.mouse_position_y, NEWSBLUR.reader.$s.$feed_scroll.scrollTop(), from_top, offset, position, closest, story.get('story_title')]);
            if (!story.get('selected')) {
                story.set('selected', true, { selected_by_scrolling: true, mouse: true, immediate: true });
            }

            this.check_feed_view_scrolled_to_bottom();
            if (scroll_top < 10 || NEWSBLUR.reader.is_mark_read_on_scroll_titles()) {
                this.check_feed_view_scrolling_from_top(scroll_top);
            }
        }

        if ((NEWSBLUR.reader.flags['river_view'] || NEWSBLUR.reader.flags['social_view']) &&
            !NEWSBLUR.assets.preference('feed_view_single_story')) {
            var story;
            if (NEWSBLUR.reader.flags['scrolling_by_selecting_story_title']) {
                story = this.active_story;
            } else {
                var from_top = Math.max(1, NEWSBLUR.reader.$s.$feed_scroll.scrollTop());
                var positions = this.cache.feed_view_story_positions_keys;
                var closest = $.closest(from_top - offset, positions);
                story = this.cache.feed_view_story_positions[positions[closest]];
            }
        }
    }

});
