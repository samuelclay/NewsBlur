(function ($) {

    // reader.js registers before DOM-ready callbacks such as nav_dropdown.js create jQuery's shared window dispatcher.
    window.addEventListener('resize', function (event) {
        if (NEWSBLUR.app && NEWSBLUR.app.mobile) NEWSBLUR.app.mobile.skip_toolbar_resize(event);
    }, true);

    NEWSBLUR.Reader = Backbone.Router.extend({

        init: function (options) {

            var defaults = {};
            // if (console && console.clear && _.isFunction(console.clear)) console.clear();

            // ===========
            // = Globals =
            // ===========

            NEWSBLUR.assets = new NEWSBLUR.AssetModel();
            this.model = NEWSBLUR.assets;
            this.story_view = 'page';
            this.story_layout = 'split';
            this.options = _.extend({}, defaults, options);
            this.$s = {
                $body: $('body'),
                $layout: $('.NB-layout'),
                $sidebar: $('.NB-sidebar'),
                $feed_lists: $('.NB-feedlists'),
                $feed_list: $('#feed_list'),
                $social_feeds: $('.NB-socialfeeds-folder'),
                $starred_feeds: $('.NB-starred-folder'),
                $searches_feeds: $('.NB-searches-folder'),
                $story_titles: $('#story_titles'),
                $story_titles_header: $('.NB-story-titles-header'),
                $content_pane: $('.content-pane'),
                $story_taskbar: $('#story_taskbar'),
                $story_pane: $('#story_pane .NB-story-pane-container'),
                $feed_view: $('.NB-feed-story-view'),
                $feed_scroll: $('.NB-feed-stories-container'),
                $feed_stories: $('.NB-feed-stories'),
                $feed_iframe: $('.NB-feed-iframe'),
                $story_view: $('.NB-story-view'),
                $story_iframe: $('.NB-story-iframe'),
                $text_view: $('.NB-text-view'),
                $intelligence_slider: $('.NB-intelligence-slider'),
                $mouse_indicator: $('#mouse-indicator'),
                $feed_link_loader: $('.NB-feeds-list-loader'),
                $feed_link_error: $('.NB-feeds-list-error'),
                $feeds_progress: $('#NB-progress'),
                $dashboard: $('.NB-feeds-header-dashboard'),
                $header_dashboard: $('.NB-feeds-header-river-dashboard'),
                $river_sites_header: $('.NB-feeds-header-river-sites'),
                $river_infrequent_header: $('.NB-feeds-header-river-infrequent'),
                $river_blurblogs_header: $('.NB-feeds-header-river-blurblogs'),
                $river_global_header: $('.NB-feeds-header-river-global'),
                $river_well_read_header: $('.NB-feeds-header-river-well-read'),
                $river_long_reads_header: $('.NB-feeds-header-river-long-reads'),
                $river_good_reads_header: $('.NB-feeds-header-river-good-reads'),
                $river_timeless_reads_header: $('.NB-feeds-header-river-timeless-reads'),
                $timeless_feeds: $('.NB-timeless-folder'),
                $river_briefing_header: $('.NB-feeds-header-river-briefing'),
                $archive_header: $('.NB-feeds-header-archive'),
                $add_site_header: $('.NB-feeds-header-add-site'),
                $starred_header: $('.NB-feeds-header-starred'),
                $searches_header: $('.NB-feeds-header-searches'),
                $read_header: $('.NB-feeds-header-read'),
                $tryfeed_header: $('.NB-feeds-header-tryfeed'),
                $taskbar: $('.NB-taskbar-view'),
                $feedbar: $('.NB-feedbar'),
                $add_button: $('.NB-task-add'),
                $taskbar_options: $('.NB-taskbar-options'),
                $search_header: $('.NB-search-header'),
                $media_player: $('.NB-media-player')
            };
            this.flags = {
                'bouncing_callout': false,
                'has_unfetched_feeds': false,
                'count_unreads_after_import_working': false,
                'sidebar_closed': this.options.hide_sidebar,
                'splash_page_frontmost': true,
                // { type, value, scope, folder_name, origin } — set via
                // open_classifier_filter, cleared by close_classifier_filter
                // and by reset_feed on navigation.
                'classifier_filter': null
            };
            this.locks = {};
            this.counts = {
                'page': 1,
                'feature_page': 0,
                'unfetched_feeds': 0,
                'fetched_feeds': 0,
                'recommended_feed_page': 0,
                'interactions_page': 1,
                'activities_page': 1,
                'socket_reconnects': 0
            };
            this.cache = {
                'iframe_story_positions': {},
                'feed_view_story_positions': {},
                'iframe_story_positions_keys': [],
                'feed_view_story_positions_keys': [],
                'river_feeds_with_unreads': [],
                '$feed_in_social_feed_list': {}
            };
            this.views = {};
            this.layout = {};
            this.constants = {
                FEED_REFRESH_INTERVAL: (1000 * 60) * 1, // 1 minute
                // reader.js handle_realtime_new_story: gather new stories this long before fetching them, plus up
                // to 2ms per subscriber (capped) so busy feeds' readers don't all fetch at once.
                REALTIME_NEW_STORY_BATCH_DELAY: 1000,
                REALTIME_NEW_STORY_MS_PER_SUBSCRIBER: 2,
                REALTIME_NEW_STORY_MAX_JITTER: 10000,
                // Stories dated more than an hour ahead are ignored, as dashboard_river_view.js does.
                REALTIME_NEW_STORY_FUTURE_TOLERANCE: 60 * 60,
                // apps/reader/views.py load_river_stories__redis reads at most 100 story hashes.
                REALTIME_NEW_STORY_MAX_HASHES: 100,
                // reader.js fetches at most this many waiting stories; past it the pill only counts what is
                // announced, and clicking it shows the newest of them (show_newest_realtime_new_stories). The iOS and
                // Android apps use the same cap.
                REALTIME_NEW_STORY_CAP: 20,
                // reader.js ensure_socket_connected_on_return: server pingInterval is 30s; 45s without an inbound
                // frame indicates a connection that went stale while the tab or OS slept.
                REALTIME_STALE_SOCKET_MS: 45 * 1000,
                // reader.js catch_up_realtime_new_stories: minimum interval after list load or last catch-up check.
                REALTIME_CATCH_UP_COOLDOWN_MS: 30 * 1000,
                // reader.js schedule_realtime_catch_up: random jitter window after socket reconnect so
                // a Node socket server restart doesn't stampede the web servers all at once.
                REALTIME_CATCH_UP_JITTER_MS: 30 * 1000,
                // apps/reader/views.py unread_story_hashes caps each feed at 500 story hashes.
                REALTIME_UNREAD_HASHES_FEED_LIMIT: 500,
                // reader.js catch_up_realtime_new_stories: above this many feeds, omit feed_id on GET
                // unread_story_hashes or use POST on river_stories so GET URL limits aren't exceeded.
                REALTIME_MAX_FEED_IDS_GET: 100,
                // new_stories_indicator_view.js hides the pill this long after the reader first scrolls away from it,
                // and brings it back only once the list hasn't scrolled for REALTIME_PILL_RETURN_AFTER_IDLE.
                REALTIME_PILL_HIDE_AFTER_SCROLLING: 5000,
                REALTIME_PILL_RETURN_AFTER_IDLE: 3 * 60 * 1000,
                // story_titles_view.js marks nothing read on scroll for this long after the pill brings stories in:
                // the pill's own scroll, and common/motion.js arrive opening the new rows from no height (320ms,
                // staggered by at most 400ms more).
                REALTIME_NEW_STORY_ARRIVAL_HOLD: 1000,
                FILL_OUT_PAGES: 100,
                FILL_OUT_PAGES_FIND_STORY_TITLE: 5,
                FILL_OUT_PAGES_SEARCH_STORY_TITLE: 10,
                FIND_NEXT_UNREAD_STORY_TRIES: 100,
                RIVER_STORIES_FOR_STANDARD_ACCOUNT: 3,
                MIN_FEED_LIST_SIZE: 225,
                MIN_STORY_LIST_HEIGHT: 68,
                MIN_STORY_LIST_WIDTH: 320,
                MIN_STORY_WIDTH: 220
            };

            // ==================
            // = Event Handlers =
            // ==================

            $(window).bind('beforeunload.reader', _.bind(this.cleanup_before_unload, this));
            this.$s.$body.bind('click.reader', $.rescope(this.handle_clicks, this));
            this.$s.$body.bind('keyup.reader', $.rescope(this.handle_keyup, this));
            this.handle_keystrokes();

            // ==================
            // = Initialization =
            // ==================

            var refresh_page = this.check_and_load_ssl();
            if (refresh_page) return;
            this.load_javascript_elements_on_page();
            this.apply_resizable_layout();
            this.add_body_classes();
            NEWSBLUR.app.sidebar_header = new NEWSBLUR.Views.SidebarHeader({
                feed_collection: NEWSBLUR.assets.feeds,
                socialfeed_collection: NEWSBLUR.assets.social_feeds
            });
            this.apply_saved_feed_list_filter();
            NEWSBLUR.app.sidebar = new NEWSBLUR.Views.Sidebar();
            NEWSBLUR.app.feed_list = new NEWSBLUR.Views.FeedList({ el: this.$s.$feed_list[0] });
            NEWSBLUR.app.story_titles = new NEWSBLUR.Views.StoryTitlesView({
                el: this.$s.$story_titles.find('.NB-story-titles'),
                collection: NEWSBLUR.assets.stories
            });
            NEWSBLUR.app.story_list = new NEWSBLUR.Views.StoryListView({ collection: NEWSBLUR.assets.stories });
            NEWSBLUR.app.original_tab_view = new NEWSBLUR.Views.OriginalTabView({ collection: NEWSBLUR.assets.stories });
            NEWSBLUR.app.story_tab_view = new NEWSBLUR.Views.StoryTabView({ collection: NEWSBLUR.assets.stories });
            NEWSBLUR.app.text_tab_view = new NEWSBLUR.Views.TextTabView({
                el: this.$s.$text_view,
                collection: NEWSBLUR.assets.stories
            });
            NEWSBLUR.app.feed_selector = new NEWSBLUR.Views.FeedSelector();
            NEWSBLUR.app.follow_requests_module = new NEWSBLUR.Views.FollowRequestsModule();
            NEWSBLUR.app.dashboard_search = new NEWSBLUR.Views.DashboardSearch();
            NEWSBLUR.app.taskbar_info = new NEWSBLUR.Views.ReaderTaskbarInfo().render();
            NEWSBLUR.app.story_titles_header = new NEWSBLUR.Views.StoryTitlesHeader();
            NEWSBLUR.app.search_header = new NEWSBLUR.Views.FeedSearchHeader();
            NEWSBLUR.app.media_player = new NEWSBLUR.Views.MediaPlayerView();
            NEWSBLUR.app.new_stories_indicator = new NEWSBLUR.Views.NewStoriesIndicatorView({
                $container: this.$s.$story_titles
            }).render();
            this.clear_realtime_new_stories();
            // reader.js: phones get stacked full-screen screens (views/mobile_layout_view.js).
            NEWSBLUR.app.mobile = new NEWSBLUR.Views.MobileLayout();
            // reader.js: bind resize after NEWSBLUR.app views are constructed (and past the SSL redirect check)
            // so an early resize event cannot invoke resize_window before taskbar_info and story views exist.
            $(window).bind('resize.reader', _.throttle($.rescope(this.resize_window, this), 1000));

            NEWSBLUR.assets.feeds.bind('reset', _.bind(function () {
                this.load_dashboard_rivers();
                this.load_intelligence_slider();
                // Restore media player state from server (only on initial load). A feed list drawn
                // from its cache (common/assetmodel.js load_feeds) waits for the server's state.
                if (NEWSBLUR.app.media_player && !NEWSBLUR.app.media_player.state_restored &&
                    !NEWSBLUR.assets.flags['feed_list_from_cache']) {
                    NEWSBLUR.app.media_player.restore_state();
                    NEWSBLUR.app.media_player.setup_beforeunload();
                }
                // Check for growth prompts after feeds load
                if (NEWSBLUR.growth_prompts) {
                    NEWSBLUR.growth_prompts.check_on_load();
                }
                // reader.js: Tell a reader once a month when usage credits run low or out
                // (reader_ai_credits.js).
                if (NEWSBLUR.AICredits && !this.flags['ai_credits_notice_checked']) {
                    this.flags['ai_credits_notice_checked'] = true;
                    _.delay(function () { NEWSBLUR.AICredits.maybe_show_notice(); }, 1500);
                }
            }, this));

            NEWSBLUR.assets.feeds.bind('loaded_from_server', _.bind(function () {
                if (NEWSBLUR.app.media_player && !NEWSBLUR.app.media_player.state_restored) {
                    NEWSBLUR.app.media_player.restore_state();
                    NEWSBLUR.app.media_player.setup_beforeunload();
                }
                // reader.js: a feed list the server sent again can hold sites the socket isn't listening to yet, such
                // as a team site a manager just added, so it listens to the sites listed now.
                this.send_socket_active_feeds();
            }, this));
            // reader.js: a cached feed list whose refresh failed brings no playback state, so the
            // player asks for its own and restores from that, or with nothing if that fails too.
            NEWSBLUR.assets.feeds.bind('refresh_failed', function () {
                var player = NEWSBLUR.app.media_player;
                if (!player || player.state_restored) return;
                var restore = function () {
                    if (player.state_restored) return;
                    player.restore_state();
                    player.setup_beforeunload();
                };
                NEWSBLUR.assets.fetch_playback_state(restore, restore);
            });
            // reader.js: the next page load draws the feed list with the unread counts on screen; returning
            // to a visible tab or regaining network checks whether the real-time socket dropped or went stale.
            document.addEventListener('visibilitychange', _.bind(function () {
                if (document.visibilityState === 'hidden') {
                    NEWSBLUR.assets.save_feed_list_counts();
                } else if (document.visibilityState === 'visible') {
                    this.ensure_socket_connected_on_return();
                }
            }, this));
            window.addEventListener('online', _.bind(this.ensure_socket_connected_on_return, this));
            window.addEventListener('pagehide', function () {
                NEWSBLUR.assets.save_feed_list_counts();
            });

            this.handle_mouse_indicator_hover();
            this.handle_login_and_signup_forms();
            this.handle_wakeup();
            this.apply_story_styling();
            // this.load_recommended_feeds();
            this.setup_dashboard_graphs();
            this.setup_feedback_table();
            this.setup_howitworks_hovers();
            this.setup_unfetched_feed_check();
            this.switch_story_layout();
            this.load_delayed_stylesheets();
            this.load_theme();
            NEWSBLUR.utils.watch_tips();
            this.setup_read_time_tracker();
            this.setup_classifier_filter_popstate();
        },

        // Backbone's router only fires on path changes, so back/forward
        // between filtered and unfiltered views of the same feed needs a
        // manual popstate listener to keep the banner in sync.
        setup_classifier_filter_popstate: function () {
            var self = this;
            window.addEventListener('popstate', function () {
                var parsed = self.read_classifier_filter_from_url();
                var current = self.flags['classifier_filter'];

                if (parsed) {
                    var same = current &&
                        current.type === parsed.type &&
                        current.value === parsed.value &&
                        (current.scope || 'feed') === parsed.scope &&
                        (current.folder_name || '') === parsed.folder_name &&
                        (current.feed_id || null) === parsed.feed_id &&
                        (current.river_folder_name || '') === parsed.river_folder_name &&
                        (current.river_feed_id || '') === parsed.river_feed_id &&
                        (current.story_hash || '') === parsed.story_hash &&
                        (current.classifier_scope || 'feed') === parsed.classifier_scope &&
                        (current.classifier_folder_name || '') === parsed.classifier_folder_name;
                    if (same) return;
                    self.open_classifier_filter(parsed.type, parsed.value, {
                        scope: parsed.scope,
                        folder_name: parsed.folder_name || null,
                        feed_id: parsed.feed_id,
                        river_folder_name: parsed.river_folder_name || null,
                        river_feed_id: parsed.river_feed_id || null,
                        story_hash: parsed.story_hash || null,
                        classifier_scope: parsed.classifier_scope,
                        classifier_folder_name: parsed.classifier_folder_name || null,
                        origin: 'url',
                        from_router: true
                    });
                } else if (current) {
                    self.close_classifier_filter({ from_router: true });
                }
            });
        },

        // ========
        // = Page =
        // ========

        logout: function () {
            console.log(['Logout']);
            // reader.js: nothing is written back as the page hides once signed out.
            NEWSBLUR.assets.feed_list_subscriptions = null;
            if (NEWSBLUR.feed_list_cache) NEWSBLUR.feed_list_cache.clear();
            var sign_out = function (device_id) {
                window.location.href = "/reader/logout" + (device_id ? "?device_id=" + encodeURIComponent(device_id) : "");
            };
            // reader.js: this browser stops getting notifications and the server forgets it before the login is
            // cleared (reader_web_push.js sign_out). The sign out names it too, so the server forgets it there as well.
            if (!NEWSBLUR.web_push) return sign_out(null);
            NEWSBLUR.web_push.sign_out(sign_out);
        },

        check_and_load_ssl: function () {
            if (window.location.protocol == 'http:' && this.model.preference('ssl')) {
                window.location.href = window.location.href.replace('http:', 'https:');
                return true;
            }
        },

        load_javascript_elements_on_page: function () {
            $('.NB-javascript').removeClass('NB-javascript');
        },

        story_pane_view_for_resize: function () {
            if (this.flags['page_view_showing_feed_view']) {
                return 'feed';
            } else if (this.flags['feed_view_showing_story_view']) {
                return 'story';
            } else if (this.flags['temporary_story_view']) {
                return 'text';
            }
            return this.story_view;
        },

        position_story_pane: function (view, options) {
            options = options || {};
            var story_pane_view_offsets = {
                'page': 0,
                'feed': 1,
                'text': 2,
                'story': 3
            };
            var offset_multiplier = story_pane_view_offsets[view] || 0;
            var story_pane_animation_duration = options.resize ? 0 :
                NEWSBLUR.motion.duration(550);
            var story_pane_position = options.resize ? -100 * offset_multiplier + '%' :
                -1 * offset_multiplier * this.$s.$feed_iframe.width();

            if (options.resize) {
                this.$s.$story_pane.stop(true).css('left', story_pane_position);
            } else if (!options.slide) {
                // reader.js: when the reader picks the view itself (an opened folder's or site's view, a
                // fallback), nothing chosen by hand is on screen to slide away from, so the pane jumps there.
                // A view chosen by hand, or a story selected whose site keeps another view
                // (views/story_title_view.js and story_list_view.js switch_story_view), passes options.slide.
                this.$s.$story_pane.stop(true).css('left', -100 * offset_multiplier + '%');
            } else {
                this.$s.$story_pane.animate({
                    'left': story_pane_position
                }, {
                    'easing': 'easeInOutQuint',
                    'duration': story_pane_animation_duration,
                    'queue': false
                });
            }
        },

        align_story_pane_to_current_view: function () {
            this.position_story_pane(this.story_pane_view_for_resize(), { resize: true });
        },

        resize_window: function () {
            var flag;
            var view = this.story_pane_view_for_resize();

            if (this.flags['page_view_showing_feed_view']) {
                flag = 'page';
            } else if (this.flags['feed_view_showing_story_view']) {
                flag = 'story';
            } else if (this.flags['temporary_story_view']) {
                flag = 'text';
            }

            this.flags.scrolling_by_selecting_story_title = true;
            clearTimeout(this.locks.scrolling);
            this.locks.scrolling = _.delay(_.bind(function () {
                this.flags.scrolling_by_selecting_story_title = false;
            }, this), 1000);
            this.position_mouse_indicator();

            this.switch_taskbar_view(view, {
                skip_save_type: flag,
                resize: true
            });

            if (_.contains(['split', 'list', 'grid', 'magazine'],
                NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                if (NEWSBLUR.app.story_titles) NEWSBLUR.app.story_titles.fill_out();
            } else {
                if (NEWSBLUR.app.story_list) NEWSBLUR.app.story_list.fill_out();
            }

            this.flags.fetch_story_locations_in_feed_view = this.flags.fetch_story_locations_in_feed_view ||
                _.throttle(function () {
                    if (NEWSBLUR.app.story_list) NEWSBLUR.app.story_list.reset_story_positions();
                }, 2000);
            this.flags.fetch_story_locations_in_feed_view();
            this.adjust_for_narrow_window();
        },

        // jquery.layout can finish sizing the story after the window and feed divider callbacks.
        // appearance_popover.js needs the final width for Position and Margin's tag column.
        resize_story_controls: function () {
            var popover = NEWSBLUR.Appearance && NEWSBLUR.Appearance.active_popover;
            if (popover && popover._open && popover.options.area == 'detail') {
                NEWSBLUR.Appearance.mark_story_positions(popover.$el, NEWSBLUR.assets.preference('sd_header'));
            }
        },

        adjust_for_narrow_window: function () {
            // Check if layout is ready or still being assembled
            if (!NEWSBLUR.reader.layout.contentLayout) return;

            var north, center, west;
            var story_layout = NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
            var content_width;
            var $windows = this.$s.$body.add(this.$s.$feed_view)
                .add(this.$s.$story_titles)
                .add(this.$s.$text_view);
            if (story_layout == 'split') {
                north = NEWSBLUR.reader.layout.contentLayout.panes.north;
                center = NEWSBLUR.reader.layout.contentLayout.panes.center;
                // reader.js: the side-by-side titles pane is the east pane in RTL.
                west = NEWSBLUR.reader.layout.contentLayout.panes[NEWSBLUR.utils.layout_edge('west')];
            } else {
                center = NEWSBLUR.reader.layout.rightLayout.panes.center;
            }

            if (center) {
                // reader.js: the phone layout (views/mobile_layout_view.js) sizes panes with CSS,
                // so jquery.layout's pane widths are stale there. The screen is the pane.
                var center_width = this.flags.mobile ? window.innerWidth : center.width();
                var narrow = center_width < 980;
                if (NEWSBLUR.assets.preference('story_button_placement') == "bottom") {
                    narrow = true;
                }
                $windows.toggleClass('NB-narrow-content', narrow);
                var extranarrow = center_width < 666;
                $windows.toggleClass('NB-extra-narrow-content', extranarrow);
                var popover = NEWSBLUR.Appearance && NEWSBLUR.Appearance.active_popover;
                if (popover && popover._open && NEWSBLUR.Appearance.is_titles_area(popover.options.area)) {
                    popover.resize_titles(center_width);
                }
                var wide = center_width > 980;
                $windows.toggleClass('NB-wide-content', wide);
                var extrawide = center_width > 1180;
                $windows.toggleClass('NB-extra-wide-content', extrawide);
                this.flags.narrow_content = !!narrow;
                content_width = center_width + (west && !this.flags.mobile ? west.width() : 0);

                // Reposition discover view if it's open
                if (this.active_story && this.active_story.story_discover_view) {
                    this.active_story.story_discover_view.autosize();
                }
            }

            if ((north && north.width() < 640) ||
                (content_width && content_width < 780) || this.flags.mobile) {
                $windows.addClass('NB-narrow');
            } else {
                $windows.removeClass('NB-narrow');
            }

            // reader.css changes the story padding after jquery.layout has sized the pane.
            this.resize_story_controls();
            var feed_pane_edge = NEWSBLUR.utils.layout_edge('west');
            var pane = this.layout.outerLayout.panes[feed_pane_edge];
            var width = this.layout.outerLayout.state[feed_pane_edge].size;
            pane.toggleClass("NB-narrow-pane-blue", width < 306);
            pane.toggleClass("NB-narrow-pane-green", width < 278);
            pane.toggleClass("NB-narrow-pane-yellow", width < 258);

            this.apply_tipsy_titles();
        },

        apply_resizable_layout: function (options) {
            options = options || {};
            var story_anchor = this.model.preference('story_pane_anchor');
            // reader.js: story_anchor stays logical for the NB-story-pane-* classes, while
            // the jQuery Layout panes use physical edges. In RTL the feed list and the
            // side-by-side titles pane are east panes (see NEWSBLUR.utils.layout_edge).
            var story_anchor_edge = NEWSBLUR.utils.layout_edge(story_anchor);
            var feed_pane_edge = NEWSBLUR.utils.layout_edge('west');
            var story_layout = NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
            // reader.js builds the first layout before mobile_layout_view.js sets flags.mobile.
            var side_pane = story_anchor == 'west' && !window.matchMedia(NEWSBLUR.mobile_utils.MEDIA_QUERY).matches;
            var side_by_side = story_layout == 'split' && side_pane;
            var divider = 1;
            // reader.js: the feed divider must leave room for both panes inside it.
            var reader_min = side_by_side ?
                this.constants.MIN_STORY_LIST_WIDTH + divider + this.constants.MIN_STORY_WIDTH : 0;

            if (options.right_side) {
                this.layout.contentLayout && this.layout.contentLayout.destroy();
                this.layout.rightLayout && this.layout.rightLayout.destroy();
                this.layout.contentLayout = null;
                this.layout.rightLayout = null;
                // this.layout.leftCenterLayout && this.layout.leftCenterLayout.destroy();
                // this.layout.leftLayout && this.layout.leftLayout.destroy();
                // this.layout.outerLayout && this.layout.outerLayout.destroy();

                var feed_stories_bin = $.make('div').append(this.$s.$feed_stories.children());
                var story_titles_bin = $.make('div').append(this.$s.$story_titles.children());
            }

            $('.right-pane').removeClass('NB-story-pane-west')
                .removeClass('NB-story-pane-north')
                .removeClass('NB-story-pane-south')
                .removeClass('NB-story-pane-hidden')
                // reader.js: Full uses the same titles pane as Split. It is normally hidden there, but the Try
                // view opens it to hold the Subscribe bar, and without this class its rows take the padding
                // meant for a full-width list and the titles wrap in half the pane.
                .toggleClass('NB-story-pane-' + story_anchor,
                    _.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')));
            // reader.js: a phone list (views/mobile_layout_view.js) borrows the compact rows of the
            // side-by-side titles pane, which are styled under NB-story-pane-west.
            if (this.flags.mobile && story_layout == 'list') {
                $('.right-pane').addClass('NB-story-pane-west');
            }
            if (!options.right_side) {
                var outerLayoutOptions = {
                    zIndex: 2,
                    fxName: "slideOffscreen",
                    fxSettings: { duration: 560, easing: "easeInOutQuint" },
                    center__paneSelector: ".right-pane",
                    center__minWidth: reader_min,
                    // mobile_layout_view.js gives each screen the full width and
                    // calls resizeAll when the desktop panes are visible again.
                    onresizeall_start: function () { return !NEWSBLUR.reader.flags.mobile; },
                    resizerDragOpacity: 0.6,
                    resizeWhileDragging: true,
                    enableCursorHotkey: false,
                    togglerLength_open: 0
                };
                // reader.js: the feed list is the west pane in LTR and the east pane in RTL.
                outerLayoutOptions[feed_pane_edge + '__paneSelector'] = ".left-pane";
                outerLayoutOptions[feed_pane_edge + '__size'] = this.model.preference('feed_pane_size');
                outerLayoutOptions[feed_pane_edge + '__minSize'] = this.constants.MIN_FEED_LIST_SIZE;
                outerLayoutOptions[feed_pane_edge + '__onresize_end'] = _.bind(this.save_feed_pane_size, this);
                outerLayoutOptions[feed_pane_edge + '__onopen'] = _.bind(this.resize_window, this);
                // outerLayoutOptions[feed_pane_edge + '__initHidden'] = this.options.hide_sidebar;
                outerLayoutOptions[feed_pane_edge + '__spacing_open'] = this.options.hide_sidebar ? 1 : 1;
                this.layout.outerLayout = this.$s.$layout.layout(outerLayoutOptions);

                this.layout.leftLayout = $('.left-pane').layout({
                    closable: false,
                    resizeWhileDragging: true,
                    fxName: "slideOffscreen",
                    fxSettings: { duration: 560, easing: "easeInOutQuint" },
                    animatePaneSizing: true,
                    north__paneSelector: ".left-north",
                    north__size: 37,
                    north__resizeable: false,
                    north__spacing_open: 0,
                    center__paneSelector: ".left-center",
                    center__resizable: false,
                    south__paneSelector: ".left-south",
                    south__size: 37,
                    south__resizable: false,
                    enableCursorHotkey: false,
                    togglerLength_open: 0,
                    south__spacing_open: 0
                });

                this.layout.leftCenterLayout = $('.left-center').layout({
                    closable: false,
                    slidable: false,
                    resizeWhileDragging: true,
                    center__paneSelector: ".left-center-content",
                    center__resizable: false,
                    south__paneSelector: ".left-center-footer",
                    south__size: 'auto',
                    south__resizable: false,
                    south__slidable: true,
                    south__spacing_open: 0,
                    south__spacing_closed: 0,
                    south__closable: true,
                    south__initClosed: true,
                    fxName: "slideOffscreen",
                    fxSettings_close: { duration: 560, easing: "easeInOutQuint" },
                    fxSettings_open: { duration: 0 },
                    enableCursorHotkey: false,
                    togglerLength_open: 0
                });
            } else if (this.layout.outerLayout.options.center.minWidth != reader_min) {
                this.layout.outerLayout.options.center.minWidth = reader_min;
                this.layout.outerLayout.resizeAll();
            }

            if (_.contains(['split', 'full'], story_layout)) {
                var rightLayoutOptions = {
                    resizeWhileDragging: true,
                    center__paneSelector: ".content-pane",
                    spacing_open: 0,
                    resizerDragOpacity: 0.6,
                    enableCursorHotkey: false,
                    togglerLength_open: 0,
                    fxName: "slideOffscreen",
                    fxSettings_close: { duration: 560, easing: "easeInOutQuint" },
                    fxSettings_open: { duration: 0, easing: "easeInOutQuint" },
                    north__paneSelector: ".content-north",
                    north__size: 37,
                    south__paneSelector: ".content-south",
                    south__size: 37
                };

                this.layout.rightLayout = $('.right-pane').layout(rightLayoutOptions);

                var contentLayoutOptions = {
                    fxName: "slideOffscreen",
                    fxSettings_close: { duration: 560, easing: "easeInOutQuint" },
                    fxSettings_open: { duration: 0, easing: "easeInOutQuint" },
                    resizeWhileDragging: true,
                    center__paneSelector: ".content-center",
                    center__onresize_end: this.resize_story_controls,
                    center__minWidth: side_by_side ? this.constants.MIN_STORY_WIDTH : 0,
                    spacing_open: divider,
                    resizerDragOpacity: 0.6,
                    enableCursorHotkey: false,
                    togglerLength_open: 0
                };
                if (story_layout == 'full') {
                    contentLayoutOptions[story_anchor_edge + '__initHidden'] = true;
                    this.flags['story_titles_closed'] = true;
                } else {
                    this.flags['story_titles_closed'] = false;
                }
                contentLayoutOptions[story_anchor_edge + '__paneSelector'] = '.right-north';
                contentLayoutOptions[story_anchor_edge + '__minSize'] = side_pane ?
                    this.constants.MIN_STORY_LIST_WIDTH : this.constants.MIN_STORY_LIST_HEIGHT;
                contentLayoutOptions[story_anchor_edge + '__size'] = this.model.preference('story_titles_pane_size');
                contentLayoutOptions[story_anchor_edge + '__onresize_end'] = _.bind(this.save_story_titles_pane_size, this);
                contentLayoutOptions[story_anchor_edge + '__onclose_start'] = $.rescope(this.toggle_story_titles_pane, this);
                contentLayoutOptions[story_anchor_edge + '__onopen_start'] = $.rescope(this.toggle_story_titles_pane, this);
                this.layout.contentLayout = this.$s.$content_pane.layout(contentLayoutOptions);
            } else if (_.contains(['list', 'grid', 'magazine'], story_layout)) {
                var rightLayoutOptions = {
                    resizeWhileDragging: true,
                    center__paneSelector: ".content-pane",
                    spacing_open: 0,
                    resizerDragOpacity: 0.6,
                    enableCursorHotkey: false,
                    togglerLength_open: 0,
                    fxName: "slideOffscreen",
                    fxSettings: { duration: 560, easing: "easeInOutQuint" },
                    north__paneSelector: ".content-north",
                    north__size: 37,
                    south__paneSelector: ".content-south",
                    south__size: 37

                };
                this.layout.rightLayout = $('.right-pane').layout(rightLayoutOptions);

                var contentLayoutOptions = {
                    resizeWhileDragging: true,
                    center__paneSelector: ".right-north",
                    center__onresize_end: this.resize_story_controls,
                    spacing_open: 0,
                    resizerDragOpacity: 0.6,
                    enableCursorHotkey: false,
                    togglerLength_open: 0
                };
                this.layout.contentLayout = this.$s.$content_pane.layout(contentLayoutOptions);
                this.flags['story_titles_closed'] = false;
            }

            if (options.right_side) {
                this.$s.$feed_stories.append(feed_stories_bin.children());
                this.$s.$story_titles.append(story_titles_bin.children());
                this.resize_window();
            }

            this.adjust_for_narrow_window();
            this.add_drag_handles();
        },

        apply_tipsy_titles: function () {
            $('.NB-task-add').tipsy('disable');
            $('.NB-task-manage').tipsy('disable');
            $('.NB-taskbar-button.NB-tipsy').each(function () {
                $(this).tipsy('disable');
            });

            // reader.js: the add button sits at the right edge in RTL, so its tooltip opens leftward.
            var is_rtl = NEWSBLUR.utils.is_rtl();
            if (this.model.preference('show_tooltips')) {
                $('.NB-task-add').tipsy({
                    gravity: is_rtl ? 'se' : 'sw',
                    delayIn: 375
                }).tipsy('enable');
                $('.NB-task-manage').tipsy({
                    gravity: 's',
                    delayIn: 375
                }).tipsy('enable');
                $('.NB-narrow .NB-taskbar-button.NB-tipsy').tipsy({
                    gravity: 's',
                    delayIn: 175,
                    title: 'tipsy-title'
                }).each(function () {
                    $(this).tipsy('enable');
                });
            }

            $('.NB-module-content-account-realtime').tipsy('disable').tipsy({
                gravity: is_rtl ? 'sw' : 'se',
                delayIn: 0
            }).tipsy('enable');
        },

        remember_pane_size: function (state, options, preference) {
            // jquery.layout.js disables autoResize on manual resizes. Save once on
            // release, before a preset can rebuild the pane, and let it grow back
            // to the chosen size after a temporary squeeze.
            if (state.autoResize || state.isResizing) return;
            options.size = state.size;
            state.autoResize = true;
            this.model.preference(preference, state.size);
        },

        save_feed_pane_size: function (pane, $pane, state, options, name) {
            if (!this.layout.outerLayout) return;
            this.remember_pane_size(state, options, 'feed_pane_size');

            // reader.js: the feed list is the east pane in RTL (NEWSBLUR.utils.layout_edge),
            // so the dashboard splash is offset from the right edge instead of the left.
            var feed_pane_size = this.layout.outerLayout.state[NEWSBLUR.utils.layout_edge('west')].size;

            $('#NB-splash').css(NEWSBLUR.utils.is_rtl() ? 'right' : 'left', feed_pane_size);
            this.adjust_for_narrow_window();
        },

        save_story_titles_pane_size: function (pane, $pane, state, options, name) {
            if (!this.layout.contentLayout) return;
            this.remember_pane_size(state, options, 'story_titles_pane_size');

            this.flags.scrolling_by_selecting_story_title = true;
            clearTimeout(this.locks.scrolling);
            this.align_story_pane_to_current_view();

            this.locks.scrolling = _.delay(_.bind(function () {
                this.flags.scrolling_by_selecting_story_title = false;
            }, this), 1100);

            this.flags.resize_window = this.flags.resize_window || _.debounce(_.bind(function () {
                this.resize_window();
                this.flags.resize_window = null;
            }, this), 10);
            this.flags.resize_window();

        },

        add_drag_handles: function () {
            // reader.js: the feed list resizer is on the east pane in RTL.
            var $resizer = NEWSBLUR.reader.layout.outerLayout.resizers[NEWSBLUR.utils.layout_edge('west')];
            if ($resizer.find(".NB-task-drag").length) return;

            $resizer.append($.make('div', { className: "NB-task-drag" }, [
                $.make('div', { className: "NB-task-image" })
            ])).css('overflow', 'visible');
        },

        add_body_classes: function () {
            // reader.js shares the saved motion preference with mobile.css transitions.
            var animations = this.model.preference('animations');
            this.$s.$body.toggleClass('NB-no-animations', animations === false || animations === 0);
            var reduce_motion = this.model.preference('reduce_motion');
            this.$s.$body.toggleClass('NB-reduce-motion', reduce_motion === true || reduce_motion === 1);
            if (NEWSBLUR.motion && NEWSBLUR.motion.preference_changed) NEWSBLUR.motion.preference_changed();
            this.$s.$body.toggleClass('NB-is-premium', NEWSBLUR.Globals.is_premium);
            this.$s.$body.toggleClass('NB-is-anonymous', NEWSBLUR.Globals.is_anonymous);
            this.$s.$body.toggleClass('NB-is-authenticated', NEWSBLUR.Globals.is_authenticated);
            if (!!this.model.preference('full_width_story')) {
                this.model.preference('story_position', 'stretch');
                this.model.preference('full_width_story', false); // Turn off to ignore and deprecate
            }
            var columns;
            switch (this.model.preference('dashboard_columns')) {
                case 1:
                    columns = "single";
                    break;
                case 2:
                    columns = "double";
                    break;
                case 3:
                    columns = "triple";
                    break;
            }
            this.$s.$body.removeClass('NB-pref-story-position-stretch')
                .removeClass('NB-pref-story-position-left')
                .removeClass('NB-pref-story-position-center')
                .removeClass('NB-pref-story-position-right')
                .toggleClass('NB-pref-story-position-' + this.model.preference('story_position'));
            this.$s.$body.removeClass('NB-dashboard-columns-single')
                .removeClass('NB-dashboard-columns-double')
                .removeClass('NB-dashboard-columns-triple')
                .toggleClass('NB-dashboard-columns-' + columns);
            this.$s.$body.toggleClass('NB-disable-social', this.model.preference('disable_social') === true || this.model.preference('disable_social') === 'true');
            this.$s.$body.toggleClass('NB-pref-manual-read',
                NEWSBLUR.Globals.is_authenticated && this.model.preference('read_story_delay') < 0);
            var sticky_story_sideoptions = this.model.preference('sticky_story_sideoptions');
            this.$s.$body.toggleClass('NB-pref-sticky-story-sideoptions',
                sticky_story_sideoptions !== false &&
                sticky_story_sideoptions !== 'false' &&
                this.model.preference('story_button_placement') == 'right');

            // Show Archive folder for staff users only
            if (NEWSBLUR.Globals.is_staff) {
                $('.NB-feeds-header-archive-container').removeClass('NB-hidden');
            }
            if (NEWSBLUR.Appearance) {
                NEWSBLUR.Appearance.apply();
            }
        },

        load_delayed_stylesheets: function () {
            _.delay(function () {
                var $stylesheets = $("head link");
                $stylesheets.each(function () {
                    var $ss = $(this);
                    if (!$ss.attr('delay')) return;
                    $("head").append($.make('link', {
                        rel: $ss.attr('rel'),
                        type: $ss.attr('type'),
                        href: $ss.attr('delay')
                    }));
                });
            }, 500);
        },

        hide_splash_page: function () {
            var self = this;
            var resize = false;
            if (!$('.right-pane').is(':visible')) {
                resize = true;
            }
            this.$s.$body.addClass('NB-show-reader');
            this.flags['splash_page_frontmost'] = false;
            this.$s.$header_dashboard.removeClass('NB-selected');
            if (NEWSBLUR.app.mobile) NEWSBLUR.app.mobile.reader_opened();

            if (resize) {
                this.$s.$layout.layout().resizeAll();
                this.adjust_for_narrow_window();
            }

            this.apply_tipsy_titles();
            if (NEWSBLUR.Globals.is_anonymous) {
                this.setup_ftux_signup_callout();
            }
        },

        show_splash_page: function (skip_router) {
            this.reset_feed();
            this.open_sidebar();
            this.$s.$body.removeClass('NB-show-reader');
            // reader.js resets the toolbar entrance only when the reader actually disappears.
            NEWSBLUR.motion.unwatch_parts(this.$s.$feedbar[0]);
            NEWSBLUR.motion.unwatch_parts(this.$s.$story_titles_header[0]);
            this.$s.$header_dashboard.addClass('NB-selected');
            this.flags['splash_page_frontmost'] = true;
            if (NEWSBLUR.app.mobile) NEWSBLUR.app.mobile.splash_shown();
            if (NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root()) {
                this.mount_team_while_away();
            }

            if (!skip_router) {
                NEWSBLUR.log(["Navigating to splash"]);
                NEWSBLUR.router.navigate('');
            }
        },

        animate_progress_bar: function ($bar, seconds, percentage) {
            var self = this;
            percentage = percentage || 0;
            seconds = parseFloat(Math.max(1, parseInt(seconds, 10)), 10);
            var time;
            if (percentage > 90) {
                time = seconds;
            } else if (percentage > 80) {
                time = seconds / 8;
            } else if (percentage > 70) {
                time = seconds / 16;
            } else if (percentage > 60) {
                time = seconds / 40;
            } else if (percentage > 50) {
                time = seconds / 80;
            } else if (percentage > 40) {
                time = seconds / 160;
            } else if (percentage > 30) {
                time = seconds / 200;
            } else if (percentage > 20) {
                time = seconds / 300;
            } else if (percentage > 10) {
                time = seconds / 400;
            } else {
                time = seconds / 500;
            }

            if (percentage <= 100) {
                this.locks['animate_progress_bar'] = setTimeout(function () {
                    percentage += 1;
                    $bar.progressbar({ value: percentage });
                    self.animate_progress_bar($bar, seconds, percentage);
                }, time * 1000);
            }
        },

        blur_to_page: function (options) {
            options = options || {};

            if (options.manage_menu) {
                $('.NB-menu-manage-container .NB-menu-manage :focus').blur();
            } else {
                $(':focus').blur();
            }
        },

        // ==============
        // = Navigation =
        // ==============

        active_story_view: function (feed_id) {
            feed_id = feed_id || this.active_feed;

            if (_.isString(feed_id) &&
                (_.string.startsWith(feed_id, 'river:') ||
                 _.string.startsWith(feed_id, 'trending:') ||
                 _.string.startsWith(feed_id, 'timeless:'))) {
                if (this.active_story && this.active_story.get('story_feed_id')) {
                    feed_id = this.active_story.get('story_feed_id');
                    console.log(['Hijacking view setting', feed_id, ' --> ',
                        this.active_story && this.active_story.get('story_feed_id'), NEWSBLUR.assets.view_setting(feed_id, 'view')]);
                }
            }

            return feed_id;
        },

        show_next_story: function (direction, options) {
            var story = NEWSBLUR.assets.stories.get_next_story(direction, {
                score: this.get_unread_view_score()
            });
            console.log(['story show_next_story', story, direction]);
            if (story) {
                story.set('selected', true, options && options.selected_automatically ? { selected_automatically: true } : undefined);
            }

            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full' &&
                !NEWSBLUR.assets.stories.no_more_stories) {
                var visible = NEWSBLUR.assets.stories.visible();
                var visible_count = visible.length;
                var visible_index = visible.indexOf(this.active_story);

                if (visible_index >= visible_count - 3) {
                    this.load_page_of_feed_stories();
                }
            }
        },

        show_next_unread_story: function (options) {
            var unread_count = this.get_total_unread_count();
            // reader.js: continuing a multi-page unread search (options === true) keeps whether opening the feed triggered it.
            var selected_automatically = options === true ?
                !!this.flags['find_next_unread_automatically'] :
                !!(options && options.selected_automatically);
            this.flags['find_next_unread_automatically'] = selected_automatically;

            if (this.flags['feed_list_showing_starred']) {
                this.flags['find_next_unread_automatically'] = false;
                this.slide_intelligence_slider(0);
                this.flags['feed_list_showing_starred'] = false;
                this.open_next_unread_story_across_feeds();
            } else if (unread_count) {
                var next_story = NEWSBLUR.assets.stories.get_next_unread_story();
                if (next_story) {
                    this.counts['find_next_unread_on_page_of_feed_stories_load'] = 0;
                    this.flags['find_next_unread_automatically'] = false;
                    next_story.set('selected', true, selected_automatically ? { selected_automatically: true } : undefined);
                } else if (this.counts['find_next_unread_on_page_of_feed_stories_load'] <
                    this.constants.FIND_NEXT_UNREAD_STORY_TRIES &&
                    !NEWSBLUR.assets.stories.no_more_stories) {
                    // Nothing up, nothing down, but still unread. Load 1 page then find it.
                    this.counts['find_next_unread_on_page_of_feed_stories_load'] += 1;
                    this.load_page_of_feed_stories();
                } else if (this.counts['find_next_unread_on_page_of_feed_stories_load'] >=
                    this.constants.FIND_NEXT_UNREAD_STORY_TRIES) {
                    this.counts['find_next_unread_on_page_of_feed_stories_load'] = 0;
                    this.flags['find_next_unread_automatically'] = false;
                    this.open_next_unread_story_across_feeds(true);
                } else {
                    this.flags['find_next_unread_automatically'] = false;
                }
            } else if (this.counts['find_next_unread_on_page_of_feed_stories_load']) {
                // reader.js: Exhausted pagination while searching for a next unread story; advance
                // across feeds/folders (or stop cleanly if none have unreads).
                this.counts['find_next_unread_on_page_of_feed_stories_load'] = 0;
                this.flags['find_next_unread_automatically'] = false;
                this.open_next_unread_story_across_feeds(true);
            } else {
                this.flags['find_next_unread_automatically'] = false;
            }
        },

        open_next_unread_story_across_feeds: function (force_next_feed) {
            var unread_count = !force_next_feed && this.active_feed && this.get_total_unread_count();

            if (!unread_count && !this.flags['feed_list_showing_starred']) {
                var opened = false;
                if (this.flags.river_view && !this.flags.social_view) {
                    var $next_folder = this.get_next_unread_folder(1);
                    var folder = $next_folder && $next_folder.length && NEWSBLUR.assets.folders.get_view($next_folder);
                    if (folder && folder.model && folder.model != this.active_folder) {
                        this.open_river_stories($next_folder, folder.model);
                        opened = true;
                    }
                }
                if (!opened) {
                    // reader.js: Fall back to the next unread feed when no unread folder exists,
                    // and stay put (never dumping into an empty All Site Stories river:) if none exist.
                    var $next_feed = this.get_next_unread_feed(1);
                    if ($next_feed && $next_feed.length) {
                        var next_feed_id = $next_feed.data('id');
                        if (next_feed_id != this.active_feed) {
                            if (NEWSBLUR.utils.is_feed_social(next_feed_id)) {
                                this.open_social_stories(next_feed_id, { force: true, $feed: $next_feed });
                            } else {
                                next_feed_id = parseInt(next_feed_id, 10);
                                this.open_feed(next_feed_id, { force: true, $feed: $next_feed });
                            }
                            opened = true;
                        }
                    }
                }
                if (!opened) {
                    if (NEWSBLUR.app.mobile) {
                        NEWSBLUR.app.mobile.following_unread = null;
                        clearTimeout(NEWSBLUR.app.mobile.following_unread_timer);
                    }
                    return;
                }
            }

            this.show_next_unread_story();
        },

        show_last_unread_story: function () {
            var unread_count = this.get_total_unread_count();

            if (unread_count) {
                var last_story = NEWSBLUR.assets.stories.get_last_unread_story(unread_count);

                if (last_story) {
                    this.counts['find_last_unread_on_page_of_feed_stories_load'] = 0;
                    last_story.set('selected', true);
                } else if (this.counts['find_last_unread_on_page_of_feed_stories_load'] < this.constants.FILL_OUT_PAGES &&
                    !NEWSBLUR.assets.stories.no_more_stories) {
                    // Nothing up, nothing down, but still unread. Load 1 page then find it.
                    this.counts['find_last_unread_on_page_of_feed_stories_load'] += 1;
                    this.load_page_of_feed_stories();
                }
            }
        },

        select_story_in_feed: function (options) {
            options = _.extend({}, options);
            var story_id = this.flags['select_story_in_feed'] || options['story_id'];
            var story_title = this.flags['select_story_title_in_feed'] || options['story_title'];
            var loaded_page_count = this.counts['select_story_in_feed'] + 1;
            var allow_title_fallback = (loaded_page_count >= this.constants.FILL_OUT_PAGES_FIND_STORY_TITLE ||
                NEWSBLUR.assets.stories.no_more_stories);
            var story = NEWSBLUR.story_selection_utils &&
                NEWSBLUR.story_selection_utils.find_story_by_hash_or_title(NEWSBLUR.assets.stories, {
                    story_id: story_id,
                    story_title: story_title,
                    allow_title_fallback: allow_title_fallback
                });
            if (!story) story = NEWSBLUR.assets.stories.get(story_id);
            if (!story) story = NEWSBLUR.assets.stories.get_by_story_hash(story_id);
            NEWSBLUR.log(['select_story_in_feed', story_id, story, this.story_view, this.counts['select_story_in_feed'], this.flags['no_more_stories']]);

            if (story) {
                this.ensure_story_is_visible_in_feed(story);
                this.counts['select_story_in_feed'] = 0;
                this.flags['select_story_in_feed'] = null;
                this.flags['select_story_title_in_feed'] = null;
                _.delay(_.bind(function () {
                    story.set('selected', true, { scroll_to_comments: options.scroll_to_comments });
                    // reader.js: a story opened from the dashboard or a link shows full screen in
                    // a phone grid (views/mobile_layout_view.js).
                    if (NEWSBLUR.app.mobile) NEWSBLUR.app.mobile.story_requested(story);
                }, this), 100);
            } else if ((loaded_page_count >= this.constants.FILL_OUT_PAGES_SEARCH_STORY_TITLE || NEWSBLUR.assets.stories.no_more_stories) &&
                story_title &&
                !this.flags.search) {
                // Still not found but because we have a story title, we can search for it.
                NEWSBLUR.reader.flags.searching = true;
                NEWSBLUR.reader.flags.search = story_title;
                this.counts['select_story_in_feed'] = 0;
                this.flags['select_story_in_feed'] = null;
                this.flags['select_story_title_in_feed'] = null;
                this.open_feed(this.active_feed, {
                    story_id: story_id,
                    search: story_title
                });
            } else if (this.counts['select_story_in_feed'] < this.constants.FILL_OUT_PAGES &&
                !NEWSBLUR.assets.stories.no_more_stories) {
                // Nothing up, nothing down, but still not found. Load 1 page then find it.
                this.counts['select_story_in_feed'] += 1;
                this.load_page_of_feed_stories();
            } else {
                this.counts['select_story_in_feed'] = 0;
                this.flags['select_story_in_feed'] = null;
                this.flags['select_story_title_in_feed'] = null;
            }
        },

        ensure_story_is_visible_in_feed: function (story) {
            if (!story) return;
            if (story.score() >= this.get_unread_view_score()) return;

            if (NEWSBLUR.app.story_titles_header) {
                for (var i = 0; i < 2 && story.score() < this.get_unread_view_score(); i++) {
                    NEWSBLUR.app.story_titles_header.show_hidden_story_titles();
                }
            }

            if (story.score() < this.get_unread_view_score()) {
                story.set('visible', true);
                NEWSBLUR.assets.stories.trigger('render:intelligence', { temporary: true });
                if (NEWSBLUR.app.story_titles) {
                    NEWSBLUR.app.story_titles.fill_out();
                }
            }
        },

        show_previous_story: function () {
            NEWSBLUR.assets.stories.select_previous_story();
        },

        show_next_feed: function (direction, $current_feed) {
            var $feed_list = this.$s.$feed_list.add(this.$s.$social_feeds);

            if (this.flags.river_view && !this.flags.social_view) {
                return this.show_next_folder(direction, $current_feed);
            }

            var $next_feed = this.get_next_feed(direction, $current_feed, {
                include_selected: true,
                feed_id: this.active_feed
            });

            // If the user has no feeds visible and only folders, then we need to show the All Site Stories folder
            if (!$next_feed || !$next_feed.length) {
                return this.open_river_stories('river:all');
            }
            console.log(['show_next_feed', $current_feed, $next_feed]);
            if ($current_feed == $next_feed) return;
            if ($current_feed && $current_feed.data('id') == $next_feed.data('id')) return;

            var next_feed_id = $next_feed.data('id');
            if (next_feed_id && next_feed_id == this.active_feed) {
                this.show_next_feed(direction, $next_feed);
            } else if (NEWSBLUR.utils.is_feed_social(next_feed_id)) {
                this.open_social_stories(next_feed_id, { force: true, $feed: $next_feed });
            } else {
                next_feed_id = parseInt(next_feed_id, 10);
                this.open_feed(next_feed_id, { force: true, $feed: $next_feed });
            }
        },

        show_next_folder: function (direction, $current_folder) {
            var $next_folder = this.get_next_folder(direction, $current_folder);

            if (!$next_folder) {
                console.log(['No next folder', $current_folder, $next_folder]);
                return;
            }

            var folder = NEWSBLUR.assets.folders.get_view($next_folder);
            console.log(['show_next_folder', $current_folder, $next_folder, folder]);
            this.open_river_stories($next_folder, folder && folder.model);
        },

        get_next_feed: function (direction, $current_feed, options) {
            options = options || {};
            var self = this;
            var $feed_list = this.$s.$feed_list.add(this.$s.$social_feeds);
            if (!$current_feed) {
                $current_feed = $('.selected', $feed_list);
            }
            if (options.feed_id && $current_feed && $current_feed.length) {
                var current_feed = NEWSBLUR.assets.get_feed(options.feed_id);
                if (current_feed) {
                    var selected_title_view = current_feed.get("selected_title_view");
                    if (selected_title_view) {
                        $current_feed = selected_title_view.$el;
                    }
                }
            }
            var $next_feed,
                scroll;
            var $feeds = $('.feed:visible:not(.NB-empty)', $feed_list);
            if (!$current_feed.length) {
                if (options.include_selected) {
                    $feeds = $feeds.add('.NB-feedlists .feed.NB-selected');
                }
                $current_feed = $('.feed:visible:not(.NB-empty)', $feed_list)[direction == -1 ? 'last' : 'first']();
                $next_feed = $current_feed;
            } else {
                var current_feed = 0;
                $feeds.each(function (i) {
                    if (this == $current_feed[0]) {
                        current_feed = i;
                        return false;
                    }
                });
                $next_feed = $feeds.eq((current_feed + direction) % ($feeds.length));
            }

            return $next_feed;
        },

        get_next_folder: function (direction, $current_folder) {
            var self = this;
            var $feed_list = this.$s.$feed_list.add(this.$s.$social_feeds);
            var $current_folder = $('.folder.NB-selected', $feed_list);
            var $folders = $('li.folder:visible:not(.NB-empty)', $feed_list);
            var current_folder = 0;

            $folders.each(function (i) {
                if (this == $current_folder[0]) {
                    current_folder = i;
                    return false;
                }
            });

            var next_folder_index = (current_folder + direction) % ($folders.length);
            var $next_folder = $folders.eq(next_folder_index);
            console.log(['get_next_folder', direction, $current_folder, current_folder, $next_folder, next_folder_index, $folders.length]);
            return $next_folder;
        },

        get_next_unread_feed: function (direction, $current_feed) {
            var self = this;
            var $feed_list = this.$s.$feed_list.add(this.$s.$social_feeds);
            $current_feed = $current_feed || $('.selected', $feed_list);
            var unread_view = this.get_unread_view_name();
            var $next_feed;
            var current_feed;

            var $feeds = $('.feed:visible:not(.NB-empty)', $feed_list).filter(function () {
                var $this = $(this);
                if ($this.hasClass('selected')) {
                    return true;
                } else if (unread_view == 'positive') {
                    return $this.is('.unread_positive');
                } else if (unread_view == 'neutral') {
                    return $this.is('.unread_positive,.unread_neutral');
                } else if (unread_view == 'negative') {
                    return $this.is('.unread_positive,.unread_neutral,.unread_negative');
                }
            }).add('.NB-feedlists .feed.NB-selected');
            if (!$current_feed.length) {
                $next_feed = $feeds.first();
            } else {
                $feeds.each(function (i) {
                    if (this == $current_feed.get(0)) {
                        current_feed = i;
                        return false;
                    }
                });
                $next_feed = $feeds.eq((current_feed + direction) % ($feeds.length));
            }

            return $next_feed;
        },

        get_next_unread_folder: function (direction) {
            var self = this;
            var $feed_list = this.$s.$feed_list.add(this.$s.$social_feeds);
            var $current_folder = $('.folder.NB-selected', $feed_list);
            var unread_view = this.get_unread_view_name();
            var $next_folder;
            var current_folder = 0;
            var $folders = $('li.folder:visible:not(.NB-empty)', $feed_list);

            $folders = $folders.filter(function () {
                var $this = $(this);
                var folder_view = NEWSBLUR.assets.folders.get_view($this);
                var folder_model = folder_view && folder_view.model;
                if (!folder_model || !folder_model.folders) return false;

                var counts = folder_model.folders.unread_counts();

                if (this == $current_folder[0]) return true;

                if (unread_view == 'positive') {
                    return counts.ps;
                } else if (unread_view == 'neutral') {
                    return counts.ps + counts.nt;
                } else if (unread_view == 'negative') {
                    return counts.ps + counts.nt + counts.ng;
                }
            });

            if (!$folders.length) return $();

            if (!$current_folder.length) {
                return direction < 0 ? $folders.last() : $folders.first();
            }

            $folders.each(function (i) {
                if (this == $current_folder[0]) {
                    current_folder = i;
                    return false;
                }
            });
            $next_folder = $folders.eq((current_folder + direction + $folders.length) % ($folders.length));
            return $next_folder;
        },

        page_in_story: function (amount, direction) {
            amount = parseInt(amount, 10) / 100.0;
            var page_height = this.$s.$story_pane.height();
            if (_.contains(['list', 'grid', 'magazine'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                page_height = NEWSBLUR.app.story_titles.viewport_height();
            }
            var scroll_height = parseInt(page_height * amount, 10);
            var feed_view = NEWSBLUR.assets.preference('feed_view_single_story') &&
                ((this.story_view == 'feed' && !this.flags['temporary_story_view']) ||
                    this.flags['page_view_showing_feed_view']);
            var text_view = this.story_view == 'text' || this.flags['temporary_story_view'];

            this.scroll_in_story(scroll_height, direction);

            if (NEWSBLUR.assets.preference('space_bar_action') == 'scroll_only') return;
            if (NEWSBLUR.assets.preference('space_bar_action') == 'next_unread_50') {
                page_height = page_height / 2 + 36;
            }

            if (!this.active_story || !this.active_story.get('selected')) {
                this.open_next_unread_story_across_feeds();
            } else if (_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                if (direction > 0) {
                    if (feed_view) {
                        var scroll_top = this.$s.$feed_scroll.scrollTop();
                        var story_height = this.$s.$feed_scroll.find('.NB-feed-story.NB-selected').height() - 12;
                        if (page_height + scroll_top >= story_height) {
                            this.open_next_unread_story_across_feeds();
                        }
                    } else if (text_view) {
                        var scroll_top = this.$s.$text_view.scrollTop();
                        var story_height = this.$s.$text_view.find('.NB-feed-story').height() - 24;
                        if (page_height + scroll_top >= story_height) {
                            this.open_next_unread_story_across_feeds();
                        }
                    }
                } else if (split_layout && direction < 0) {
                    if (feed_view || text_view) {
                        var scroll_top = this.$s.$feed_scroll.scrollTop();
                        if (scroll_top == 0) {
                            this.show_previous_story();
                        }
                    }
                }
            } else if (_.contains(['list', 'grid', 'magazine'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                var scroll_top = this.$s.$story_titles.scrollTop();
                var $story = this.active_story.story_title_view.$el;
                var story_height = $story.height();
                var story_offset = $story.position().top;
                console.log(['space list', $story[0], scroll_top, story_height, story_offset, story_height + story_offset - scroll_height, page_height]);
                if (direction > 0 &&
                    (story_height + story_offset - scroll_height + 52 < 0 ||
                        story_height + story_offset + 52 < page_height)) {
                    this.open_next_unread_story_across_feeds();
                } else if (direction < 0 && story_offset >= 0) {
                    this.show_previous_story();
                }
            }
        },

        scroll_in_story: function (amount, direction) {
            var dir = '+';
            if (direction == -1) {
                dir = '-';
            }
            // NEWSBLUR.log(['scroll_in_story', this.$s.$story_pane, direction, amount]);
            if (_.contains(['list', 'grid', 'magazine'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                this.$s.$story_titles.stop().scrollTo({
                    top: dir + '=' + amount,
                    left: '+=0'
                }, 130, { queue: false });
            } else if (this.story_view == 'page' &&
                !this.flags['page_view_showing_feed_view'] &&
                !this.flags['temporary_story_view']) {
                this.$s.$feed_iframe.stop().scrollTo({
                    top: dir + '=' + amount,
                    left: '+=0'
                }, 130, { queue: false });
            } else if ((this.story_view == 'feed' &&
                !this.flags['temporary_story_view']) ||
                this.flags['page_view_showing_feed_view']) {
                this.$s.$feed_scroll.stop().scrollTo({
                    top: dir + '=' + amount,
                    left: '+=0'
                }, 130, { queue: false });
            } else if (this.story_view == 'text' ||
                this.flags['temporary_story_view']) {
                this.$s.$text_view.stop().scrollTo({
                    top: dir + '=' + amount,
                    left: '+=0'
                }, 130, { queue: false });
            }

            this.show_mouse_indicator();
            // _.delay(_.bind(this.hide_mouse_indicator, this), 350);
        },

        find_story_with_action_preference_on_open_feed: function () {
            var open_feed_action = this.model.preference('open_feed_action');

            // reader.js: automatic selection while opening a feed/folder jumps the story pane instead of sliding.
            if (!this.active_story && open_feed_action == 'newest' &&
                !this.flags['feed_list_showing_starred']) {
                this.show_next_unread_story({ selected_automatically: true });
            } else if (!this.active_story &&
                NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full' &&
                NEWSBLUR.assets.preference('feed_view_single_story')) {
                this.show_next_unread_story({ selected_automatically: true });
            }
        },

        // =============
        // = Feed Pane =
        // =============

        sort_feeds: function ($feeds) {
            $('.feed', $feeds).tsort('', { sortFunction: NEWSBLUR.Collections.Folders.comparator });
            $('.folder', $feeds).tsort('.folder_title_text');
        },

        load_sortable_feeds: function () {
            var self = this;

            this.$s.$feed_list.sortable({
                // reader.js: the team's rows are arranged through the team's own folder changes (its menus and the
                // team dialog), never by a drag, so none of them starts one and the team's band takes no drop
                // (views/folder_view.js render_team_folder).
                items: '.feed:not(.NB-team-root .feed),li.folder:not(.NB-team-folder)',
                connectWith: 'ul.folder,.feed.NB-empty:not(.NB-team-root .feed)',
                placeholder: 'NB-feeds-list-highlight',
                axis: 'y',
                distance: 4,
                cursor: 'move',
                containment: '#feed_list',
                tolerance: 'pointer',
                scrollSensitivity: 35,
                start: function (e, ui) {
                    self.flags['sorting_feed'] = true;
                    ui.placeholder.attr('class', ui.item.attr('class') + ' NB-feeds-list-highlight');
                    NEWSBLUR.app.feed_list.start_sorting();
                    ui.item.addClass('NB-feed-sorting');
                    ui.placeholder.data('id', ui.item.data('id'));
                    if (ui.item.is('.folder')) {
                        ui.placeholder.html(ui.item.children().clone());
                        ui.item.data('previously_collapsed', ui.item.data('collapsed'));
                        self.collapse_folder(ui.item.children('.folder_title'), true);
                        self.collapse_folder(ui.placeholder.children('.folder_title'), true);
                        ui.item.css('height', ui.item.children('.folder_title').outerHeight(true) + 'px');
                        ui.helper.css('height', ui.helper.children('.folder_title').outerHeight(true) + 'px');
                    } else {
                        ui.placeholder.html(ui.item.children().clone());
                    }
                },
                change: function (e, ui) {
                    var $feeds = ui.placeholder.closest('ul.folder');
                    self.sort_feeds($feeds);
                },
                stop: function (e, ui) {
                    setTimeout(function () {
                        self.flags['sorting_feed'] = false;
                    }, 100);
                    ui.item.removeClass('NB-feed-sorting');
                    NEWSBLUR.app.feed_list.end_sorting();
                    self.sort_feeds(e.target);
                    self.save_feed_order();
                    ui.item.css({ 'backgroundColor': '#D7DDE6' })
                        .animate({ 'backgroundColor': '#F0F076' }, { 'duration': 800 })
                        .animate({ 'backgroundColor': '#D7DDE6' }, { 'duration': 1000 });
                    if (ui.item.is('.folder') && !ui.item.data('previously_collapsed')) {
                        self.collapse_folder(ui.item.children('.folder_title'));
                        self.collapse_folder(ui.placeholder.children('.folder_title'));
                    }
                }
            });
        },

        save_feed_order: function () {
            var combine_folders = function ($folder) {
                var folders = [];
                var $items = $folder.children('li.folder, .feed');

                for (var i = 0, i_count = $items.length; i < i_count; i++) {
                    var $item = $items.eq(i);

                    if ($item.hasClass('feed')) {
                        var feed_id = parseInt($item.data('id'), 10);
                        if (feed_id) {
                            folders.push(feed_id);
                        }
                    } else if ($item.hasClass('folder')) {
                        // reader.js: the title's own span, without the teammate count the team's folder adds.
                        var folder_title = $item.find('.folder_title_text').eq(0).children('span').eq(0).text();
                        var child_folders = {};
                        child_folders[folder_title] = combine_folders($item.children('ul.folder').eq(0));
                        folders.push(child_folders);
                    }
                }

                return folders;
            };

            // reader.js: the order saved is the person's own, never with the team's folder in it
            // (common/team_feed_list.js saved_order).
            var combined_folders = NEWSBLUR.team_feed_list.saved_order(combine_folders(this.$s.$feed_list),
                this.model.team_folders);
            // NEWSBLUR.log(['Save new folder/feed order', {'combined': combined_folders}]);
            this.model.save_feed_order(combined_folders);
        },

        show_feed_chooser_button: function () {
            var self = this;
            var $progress = this.$s.$feeds_progress;
            var $bar = $('.NB-progress-bar', $progress);
            var percentage = 0;

            $('.NB-progress-title', $progress).text(gettext('Get Started'));
            $('.NB-progress-counts', $progress).hide();
            $('.NB-progress-percentage', $progress).hide();
            $progress.addClass('NB-progress-error').addClass('NB-progress-big');
            var choose_text = NEWSBLUR.Globals.max_feed_limit ?
                interpolate(ngettext("Choose %(count)s site", "Choose %(count)s sites", NEWSBLUR.Globals.max_feed_limit), {count: Inflector.commas(NEWSBLUR.Globals.max_feed_limit)}, true) :
                gettext("Choose your sites");
            $('.NB-progress-link', $progress).html($.make('div', {
                className: 'NB-modal-submit-button NB-modal-submit-green NB-menu-manage-feedchooser'
            }, [choose_text]));

            this.show_progress_bar();
        },

        hide_feed_chooser_button: function () {
            var $progress = this.$s.$feeds_progress;
            var $bar = $('.NB-progress-bar', $progress);
            $progress.removeClass('NB-progress-error').removeClass('NB-progress-big');

            this.hide_progress_bar();
        },

        open_dialog_after_feeds_loaded: function (options) {
            options = options || {};
            if (!NEWSBLUR.Globals.is_authenticated) return;

            if (this.flags.oauth_application_requested) {
                this.flags.oauth_application_requested = false;
                return;
            }

            // Handle test/next parameters for opening dialogs - skip normal dialog logic if present.
            // `next` is what the dev-autologin redirect uses; `test` is the hand-typed knob.
            // Both accept the same dialog keywords.
            var test_param = $.getQueryString('test');
            var next_param = $.getQueryString('next');
            var dialog_keywords = ['feedchooser', 'premium', 'faq', 'language', 'language_intro'];
            var dialog_param = _.contains(dialog_keywords, test_param) ? test_param
                             : _.contains(dialog_keywords, next_param) ? next_param
                             : null;
            if (dialog_param == 'language') {
                _.defer(_.bind(this.open_language_modal, this, {}));
                return;
            }
            if (dialog_param == 'language_intro') {
                _.defer(_.bind(this.open_intro_modal, this, { page_number: 0 }));
                return;
            }
            if (dialog_param == 'feedchooser') {
                _.defer(_.bind(this.open_feedchooser_modal, this), 100);
                return;
            }
            if (dialog_param == 'premium') {
                _.defer(_.bind(this.open_premium_upgrade_modal, this), 100);
                return;
            }
            if (dialog_param == 'faq') {
                _.defer(_.bind(this.open_faq_modal, this), 100);
                return;
            }
            // reader_signup_intent.js: a new account opens what it signed up for (or ?test=intent_<name>),
            // and the dialogs below wait while its note is up.
            if (NEWSBLUR.SignupIntent.handle_load(options)) return;
            // Skip normal dialog logic for other test params (growth1, growth2, etc.)
            if (test_param) {
                return;
            }

            // reader_language.js: The one-time language dialog comes before the dialogs below and resumes
            // them once it closes. People who haven't set up feeds get it as the intro's first page instead.
            if (NEWSBLUR.assets.preference('has_setup_feeds') && NEWSBLUR.ReaderLanguage.should_show_dialog()) {
                _.defer(_.bind(this.open_language_modal, this, {
                    on_close: _.bind(this.open_dialog_after_feeds_loaded, this, options)
                }));
                return;
            }

            if (!NEWSBLUR.assets.folders.length ||
                !NEWSBLUR.assets.preference('has_setup_feeds')) {
                if (options.delayed_import || this.flags.delayed_import) {
                    this.setup_ftux_add_feed_callout(gettext("Check your email..."));
                } else if (options.finished_intro || NEWSBLUR.assets.preference('has_setup_feeds')) {
                    this.setup_ftux_add_feed_callout();
                } else if (!NEWSBLUR.intro || !NEWSBLUR.intro.flags.open) {
                    _.defer(_.bind(this.open_intro_modal, this), 100);
                }
            } else if ((!NEWSBLUR.Globals.is_premium && !NEWSBLUR.assets.flags['has_chosen_feeds']) ||
                (NEWSBLUR.Globals.max_feed_limit &&
                    NEWSBLUR.assets.feeds.active().length > NEWSBLUR.Globals.max_feed_limit)) {
                // feed_list_cache.js can still show all sites muted after renewal. Only save explicit choices.
                _.defer(_.bind(this.open_feedchooser_modal, this), 100);
            }
        },

        // ================
        // = Progress Bar =
        // ================

        check_feed_fetch_progress: function () {
            $.extend(this.counts, {
                'unfetched_feeds': 0,
                'fetched_feeds': 0
            });

            var counts = this.model.count_unfetched_feeds();
            this.counts['unfetched_feeds'] = counts['unfetched_feeds'];
            this.counts['fetched_feeds'] = counts['fetched_feeds'];

            if (this.counts['unfetched_feeds'] == 0) {
                this.flags['has_unfetched_feeds'] = false;
                this.hide_unfetched_feed_progress();
            } else {
                this.flags['has_unfetched_feeds'] = true;
                this.show_unfetched_feed_progress();
            }
        },

        show_progress_bar: function () {
            var $layout = this.$s.$feeds_progress.parents('.left-center').layout();
            if (!this.flags['showing_progress_bar']) {
                this.flags['showing_progress_bar'] = true;
                $layout.open('south');
            }
            $layout.sizePane('south');
        },

        hide_progress_bar: function (permanent) {
            var self = this;

            if (permanent) {
                this.model.preference('hide_fetch_progress', true);
            }

            this.flags['showing_progress_bar'] = false;
            this.$s.$feeds_progress.parents('.left-center').layout().close('south');
        },

        show_unfetched_feed_progress: function () {
            var self = this;
            var $progress = this.$s.$feeds_progress;
            var percentage = parseInt(this.counts['fetched_feeds'] / (this.counts['unfetched_feeds'] + this.counts['fetched_feeds']) * 100, 10);

            $('.NB-progress-title', $progress).text(gettext('Fetching your feeds'));
            $('.NB-progress-counts', $progress).show();
            $('.NB-progress-counts-fetched', $progress).text(this.counts['fetched_feeds']);
            $('.NB-progress-counts-total', $progress).text(this.counts['unfetched_feeds'] + this.counts['fetched_feeds']);
            $('.NB-progress-percentage', $progress).show().text(percentage + '%');
            $('.NB-progress-bar', $progress).progressbar({
                value: percentage
            });

            if (!$progress.is(':visible') && !this.model.preference('hide_fetch_progress')) {
                setTimeout(function () {
                    self.show_progress_bar();
                }, 1000);
            }

            this.setup_feed_refresh(true);
        },

        hide_unfetched_feed_progress: function (permanent) {
            if (permanent) {
                this.model.preference('hide_fetch_progress', true);
            }

            this.setup_feed_refresh();
            this.hide_progress_bar();
        },

        // ===============================
        // = Feed bar - Individual Feeds =
        // ===============================

        reset_feed: function (options, transition) {
            options = options || {};
            if (NEWSBLUR.app.mobile) NEWSBLUR.app.mobile.feed_reset();
            // reader.js: the story titles fade out as they look now, before the river class, selection and
            // scroll position below change under them. The story pane fades too when a river or folder is on
            // either side of the switch (river openers pass entering_river); between single feeds it empties at once.
            NEWSBLUR.app.story_titles.depart();
            if (this.flags.river_view || (transition && transition.entering_river)) {
                NEWSBLUR.app.story_list.depart();
            }

            // Clean up any active voice recordings from Ask AI menu
            var $menu = $('.NB-menu-ask-ai-container');
            var menu_recorder = $menu.data('voice_recorder');
            if (menu_recorder) {
                menu_recorder.cleanup();
            }

            // Clean up any active voice recordings from Ask AI panes
            $('.NB-story-ask-ai-pane, .NB-story-ask-ai-inline').each(function () {
                var view = $(this).data('view');
                if (view && view.voice_recorder) {
                    view.voice_recorder.cleanup();
                }
            });

            // Dismiss any pending mark-read confirmation
            this.dismiss_mark_read_confirm();

            // reader.js: stories waiting for the pill belong to the list being left.
            this.clear_realtime_new_stories();

            // Flush read time for the current story before resetting
            if (NEWSBLUR.ReadTimeTracker && this.active_story) {
                var story_hash = this.active_story.get('story_hash');
                var read_time = NEWSBLUR.ReadTimeTracker.get_and_reset_read_time(story_hash);
                if (read_time > 0) {
                    NEWSBLUR.assets.queue_read_time(story_hash, read_time);
                }
                NEWSBLUR.ReadTimeTracker.stop_tracking();
                NEWSBLUR.assets.flush_read_times();
            }

            var was_team_place = !!this.flags['team_place_view'];
            if (this.team_board_view) {
                this.team_board_view.remove();
                this.team_board_view = null;
            }
            this.$s.$story_titles.removeClass('NB-team-board-pane');
            $.extend(this.flags, {
                'scrolling_by_selecting_story_title': false,
                'page_view_showing_feed_view': false,
                'feed_view_showing_story_view': false,
                'temporary_story_view': false,
                'story_titles_loaded': false,
                'iframe_prevented_from_loading': false,
                'pause_feed_refreshing': false,
                'feed_list_showing_manage_menu': false,
                'unread_threshold_temporarily': null,
                'river_view': false,
                'social_view': false,
                'starred_view': false,
                'starred_highlights': false,
                'briefing_view': false,
                'briefing_section': null,
                'trending_view': false,
                'trending_type': null,
                'select_story_in_feed': null,
                'find_next_unread_automatically': false,
                'global_blurblogs': false,
                'reloading_feeds': false,
                'team_place_view': null,
                'team_board_tag': null,
                'team_must_read_folder_id': null
            });
            if (was_team_place && NEWSBLUR.assets && NEWSBLUR.assets.feeds) {
                NEWSBLUR.assets.feeds.trigger('team:place_changed');
            }

            $.extend(this.cache, {
                'iframe': {},
                'iframe_stories': {},
                'iframe_story_positions': {},
                'feed_view_story_positions': {},
                'iframe_story_positions_keys': [],
                'feed_view_story_positions_keys': [],
                'river_feeds_with_unreads': [],
                'prefetch_last_story': 0,
                'prefetch_iteration': 0,
                'feed_title_floater_story_id': null,
                '$feed_in_social_feed_list': {}
            });

            // reader.js: paging starts over, so the page still loading for the last feed or folder is thrown out.
            NEWSBLUR.assets.cancel_story_pages();
            // reader.js: the last list's relevance order (common/assetmodel.js take_relevance_answer) goes with it.
            if (NEWSBLUR.assets.stories.relevance || NEWSBLUR.assets.stories.served_order ||
                NEWSBLUR.assets.stories.relevance_asked) {
                NEWSBLUR.assets.stories.relevance = null;
                NEWSBLUR.assets.stories.served_order = null;
                NEWSBLUR.assets.stories.relevance_asked = null;
            }
            $.extend(this.counts, {
                'page': 1,
                'find_next_unread_on_page_of_feed_stories_load': 0,
                'find_last_unread_on_page_of_feed_stories_load': 0,
                'select_story_in_feed': 0
            });

            if (options.select_story_in_feed) {
                this.flags['select_story_in_feed'] = options.select_story_in_feed;
            }
            // console.log(['reset feed', options, options.search]);

            if (_.isUndefined(options.search)) {
                this.flags.search = "";
                this.flags.searching = false;
            }
            // Clear classifier filter on navigation unless the caller is
            // re-entering the same filter view (open_classifier_filter sets
            // options.classifier_filter so the flag survives reset_feed).
            // Drop the banner view reference too — otherwise the next
            // open_classifier_filter sees a stale view instance and calls
            // update() on a $el that has already been removed from the DOM.
            if (_.isUndefined(options.classifier_filter)) {
                if (NEWSBLUR.app.classifier_filter_banner_view) {
                    NEWSBLUR.app.classifier_filter_banner_view.hide_banner();
                    NEWSBLUR.app.classifier_filter_banner_view = null;
                }
                this.flags['classifier_filter'] = null;
            }
            if (_.isUndefined(options.date_filter_start) && _.isUndefined(options.date_filter_end)) {
                this.flags.date_filter_start = null;
                this.flags.date_filter_end = null;
            } else {
                this.flags.date_filter_start = options.date_filter_start;
                this.flags.date_filter_end = options.date_filter_end;
            }
            this.$s.$feed_scroll.scrollTop(0);
            this.$s.$starred_header.removeClass('NB-selected');
            this.$s.$read_header.removeClass('NB-selected');
            this.$s.$river_sites_header.removeClass('NB-selected');
            this.$s.$river_infrequent_header.removeClass('NB-selected');
            this.$s.$river_blurblogs_header.removeClass('NB-selected');
            this.$s.$river_global_header.removeClass('NB-selected');
            this.$s.$river_well_read_header.removeClass('NB-selected');
            this.$s.$river_long_reads_header.removeClass('NB-selected');
            this.$s.$river_good_reads_header.removeClass('NB-selected');
            this.$s.$river_timeless_reads_header.removeClass('NB-selected');
            $('.NB-timeless-theme-row').removeClass('NB-selected');
            this.flags.timeless_view = false;
            if (NEWSBLUR.timeless_tracker) NEWSBLUR.timeless_tracker.flush();
            this.$s.$river_briefing_header.removeClass('NB-selected');
            this.$s.$archive_header.removeClass('NB-selected');
            if (!options.preserve_tryfeed) {
                this.$s.$tryfeed_header.removeClass('NB-selected');
            }
            this.$s.$add_site_header.removeClass('NB-selected');
            this.$s.$layout.removeClass('NB-view-river');
            this.$s.$layout.removeClass('NB-view-timeless');
            this.$s.$layout.removeClass('NB-archive-active');
            $('.task_view_page', this.$s.$taskbar).removeClass('NB-disabled');
            $('.task_view_story', this.$s.$taskbar).removeClass('NB-disabled');
            $('.task_view_page', this.$s.$taskbar).removeClass('NB-task-return');
            clearTimeout(this.flags['next_fetch']);

            if (!options.preserve_tryfeed &&
                (this.flags['showing_feed_in_tryfeed_view'] ||
                this.flags['showing_social_feed_in_tryfeed_view'])) {
                this.hide_tryfeed_view();
            }
            if (NEWSBLUR.Globals.is_anonymous) {
                if (options.router) {
                    this.$s.$layout.layout().show(NEWSBLUR.utils.layout_edge('west'), true);
                    this.$s.$layout.show();
                }
                this.hide_tryout_signup_button();
            }

            this.model.feeds.deselect();
            this.model.stories.deselect();
            this.model.starred_feeds.deselect();
            this.model.searches_feeds.deselect();
            this.model.folders.deselect();
            this.model.social_feeds.deselect();

            if (this.briefing_onboarding_view) {
                this.briefing_onboarding_view.close();
                this.briefing_onboarding_view = null;
            }

            if (this.archive_view) {
                // Restore story titles pane and taskbars that were hidden for archive view
                // reader.js: layout_edge maps the side-by-side titles pane to the east pane in RTL.
                var story_anchor = NEWSBLUR.utils.layout_edge(this.model.preference('story_pane_anchor'));
                if (this.layout.contentLayout) {
                    this.layout.contentLayout.open(story_anchor, true);
                }
                if (this.layout.rightLayout) {
                    this.layout.rightLayout.open('north', true);
                    this.layout.rightLayout.open('south', true);
                }
                this.archive_view.close();
                this.archive_view = null;
            }
            this.flags['archive_view'] = false;

            if (this.add_site_view) {
                // Restore story titles pane and taskbars instantly that were hidden for add site view
                // reader.js: layout_edge maps the side-by-side titles pane to the east pane in RTL.
                var story_anchor = NEWSBLUR.utils.layout_edge(this.model.preference('story_pane_anchor'));
                if (this.layout.contentLayout) {
                    this.layout.contentLayout.open(story_anchor, true);  // true = instant, no animation
                }
                if (this.layout.rightLayout) {
                    this.layout.rightLayout.open('north', true);
                    this.layout.rightLayout.open('south', true);
                    this.layout.rightLayout.resizeAll();
                }
                if (this.layout.contentLayout) {
                    this.layout.contentLayout.resizeAll();
                }
                this.add_site_view.close();
                this.add_site_view = null;
                this.$s.$layout.removeClass('NB-add-site-active');
            }
            this.flags['add_site_view'] = false;

            this.active_folder = null;
            this.active_feed = null;
            this.active_story = null;
            if (NEWSBLUR.Appearance) {
                NEWSBLUR.Appearance.apply();
            }

            NEWSBLUR.assets.stories.reset();
            NEWSBLUR.app.feed_selector.hide_feed_selector();
            NEWSBLUR.app.original_tab_view.unload_feed_iframe();
            NEWSBLUR.app.story_tab_view.unload_story_iframe();
            NEWSBLUR.app.text_tab_view.unload();
        },

        // ==========================
        // = Classifier Filter View =
        // ==========================

        classifier_filter_context_for_matching_view: function (source_feed_id, source_story_hash) {
            if (!source_feed_id && this.active_story) {
                source_feed_id = this.active_story.get('story_feed_id');
            }
            var is_fake_folder = this.flags['timeless_view'] ||
                this.flags['trending_view'] ||
                this.flags['starred_view'] ||
                (this.active_folder && _.isFunction(this.active_folder.get) && this.active_folder.get('fake'));
            var is_folder_river = this.flags['river_view'] && !this.flags['social_view'] && !is_fake_folder;
            var folder_name = null;

            if (is_folder_river && this.active_folder && _.isFunction(this.active_folder.get)) {
                folder_name = this.active_folder.get('folder_title');
            }
            if (is_folder_river && !folder_name && _.isString(this.active_feed) &&
                _.string.startsWith(this.active_feed, 'river:')) {
                folder_name = this.active_feed.replace('river:', '');
                if (folder_name === 'infrequent') folder_name = 'Infrequent';
            }
            if (is_folder_river && !folder_name) folder_name = 'Everything';

            var context = NEWSBLUR.classifier_filter_utils.context_for_matching_view({
                is_river: is_folder_river,
                is_social: this.flags['social_view'],
                folder_name: folder_name,
                source_feed_id: source_feed_id,
                source_story_hash: source_story_hash
            });

            var retained_folder_name = context.folder_name;
            if (!retained_folder_name) {
                var source_feed = this.model.get_feed(source_feed_id);
                var source_folder = source_feed && source_feed.folders && source_feed.folders[0];
                retained_folder_name = source_folder && source_folder.options &&
                    source_folder.options.title || 'Everything';
            }
            context.river_folder_name = retained_folder_name;
            context.river_feed_id = is_folder_river ? this.active_feed :
                'river:' + (retained_folder_name === 'Everything' ? '' : retained_folder_name);
            return context;
        },

        // media/js/newsblur/reader/reader.js
        // Enter classifier filter view for a single classifier value. The
        // current feed/folder/river stays mounted; we simply flip the flag
        // and reload_feed re-fetches through the classifier-aware backend
        // branch in apps/reader/views.py. The banner view is rendered
        // lazily and stuck above the story titles.
        //
        // type:    one of tag | author | title | url | text
        // value:   the classifier's value (e.g. the tag name, author name, ...)
        // opts:    { scope, folder_name, origin, feed_id, river_folder_name,
        //            classifier_scope, classifier_folder_name }
        //   scope    - story-list breadth: feed (default), folder, or global
        //   folder_name - only meaningful when scope='folder'
        //   origin   - 'trainer' (from the trainer dialog) or 'pill' (from a
        //              tag/author/url chip). Used to decide whether the
        //              banner shows the "Back to trainer" return link.
        //   feed_id  - fallback site when a dashboard trainer has no active
        //              story list to reload.
        //   trainer_snapshot - where the reader was in the trainer, from
        //              make_matching_view_snapshot in reader_classifier.js, so
        //              "Back to trainer" can return there (reopen_trainer).
        open_classifier_filter: function (type, value, opts) {
            opts = opts || {};
            if (!type || !value) return;
            if (!_.contains(NEWSBLUR.ClassifierConstants.FILTER_TYPES, type)) return;

            var scope = opts.scope || 'feed';

            var previous_filter = this.flags['classifier_filter'] || {};
            var source_feed_id = opts.feed_id || previous_filter.feed_id;
            if (!source_feed_id && _.isFinite(this.active_feed)) {
                source_feed_id = this.active_feed;
            }
            var river_folder_name = opts.river_folder_name ||
                (scope === 'folder' && opts.folder_name) ||
                previous_filter.river_folder_name || null;
            var classifier_scope = opts.classifier_scope ||
                previous_filter.classifier_scope || 'feed';
            var classifier_folder_name = Object.prototype.hasOwnProperty.call(
                opts,
                'classifier_folder_name'
            ) ? opts.classifier_folder_name : previous_filter.classifier_folder_name;
            if (classifier_scope !== 'feed' && !NEWSBLUR.Globals.is_archive) {
                classifier_scope = 'feed';
                classifier_folder_name = null;
            }
            var source_story_hash = Object.prototype.hasOwnProperty.call(opts, 'story_hash') ?
                opts.story_hash : previous_filter.story_hash;
            var origin = opts.origin || previous_filter.origin || 'pill';

            this.flags['classifier_filter'] = {
                type: type,
                value: value,
                scope: scope,
                folder_name: scope === 'folder' ? (opts.folder_name || river_folder_name) : null,
                feed_id: source_feed_id || null,
                river_folder_name: river_folder_name,
                river_feed_id: opts.river_feed_id || previous_filter.river_feed_id || null,
                story_hash: source_story_hash || null,
                classifier_scope: classifier_scope,
                classifier_folder_name: classifier_folder_name || null,
                origin: origin,
                trainer_snapshot: origin === 'trainer' ?
                    (opts.trainer_snapshot || previous_filter.trainer_snapshot || null) : null
            };
            var classifier_filter = this.flags['classifier_filter'];

            // The router calls us with from_router=true when it's the one
            // reading the URL; skipping the pushState in that case avoids
            // stacking a duplicate history entry on top of the one that
            // just arrived.
            if (!opts.from_router && !opts.navigate_to_scope) {
                this._sync_classifier_filter_url(classifier_filter);
            }

            var navigated_to_scope = false;
            if (opts.navigate_to_scope && scope === 'feed' && source_feed_id &&
                source_feed_id !== this.active_feed) {
                this.open_feed(source_feed_id, {
                    force: true,
                    classifier_filter: classifier_filter
                });
                navigated_to_scope = true;
            } else if (opts.navigate_to_scope && scope === 'folder') {
                var target_folder_name = river_folder_name || 'Everything';
                var target_folder = target_folder_name === 'Everything' ? null :
                    NEWSBLUR.assets.get_folder(target_folder_name);
                var river_options = { classifier_filter: classifier_filter };
                if (classifier_filter.river_feed_id === 'river:infrequent') {
                    river_options.infrequent = NEWSBLUR.assets.preference('infrequent_stories_per_month');
                    target_folder = null;
                }
                this.open_river_stories(
                    target_folder && target_folder.folder_view && target_folder.folder_view.$el,
                    target_folder,
                    river_options
                );
                navigated_to_scope = true;
            } else if (opts.navigate_to_scope && scope === 'global') {
                this.open_river_stories(null, null, { classifier_filter: classifier_filter });
                navigated_to_scope = true;
            // A dashboard trainer has no active story list. In that one case,
            // open the site represented by the trainer row and let its first
            // request carry the filter, avoiding an unfiltered request race.
            } else if (opts.feed_id &&
                (this.flags['splash_page_frontmost'] || window.location.pathname === '/') &&
                opts.feed_id !== this.active_feed) {
                this.open_feed(opts.feed_id, {
                    force: true,
                    classifier_filter: classifier_filter
                });
            } else {
                // Pass classifier_filter in options so reset_feed doesn't wipe
                // the flag during the reload.
                this.reload_feed({ classifier_filter: classifier_filter });
            }

            if (!opts.from_router && opts.navigate_to_scope) {
                this._sync_classifier_filter_url(classifier_filter, {
                    replace: navigated_to_scope
                });
            }

            if (NEWSBLUR.Views.ClassifierFilterBannerView) {
                if (NEWSBLUR.app.classifier_filter_banner_view) {
                    NEWSBLUR.app.classifier_filter_banner_view.update(classifier_filter);
                } else {
                    NEWSBLUR.app.classifier_filter_banner_view = new NEWSBLUR.Views.ClassifierFilterBannerView({
                        filter: classifier_filter
                    });
                    NEWSBLUR.app.classifier_filter_banner_view.show_banner();
                }
            }
        },

        close_classifier_filter: function (opts) {
            opts = opts || {};
            this.flags['classifier_filter'] = null;
            if (NEWSBLUR.app.classifier_filter_banner_view) {
                NEWSBLUR.app.classifier_filter_banner_view.hide_banner();
                NEWSBLUR.app.classifier_filter_banner_view = null;
            }
            if (!opts.from_router) {
                this._sync_classifier_filter_url(null);
            }
            this.reload_feed();
        },

        // Writes the current filter into the URL query string so the view
        // is bookmarkable and survives a reload. Pass null to clear.
        //
        // URL shape: ?classifier_<type>=<value> (one key per classifier
        // kind) with classifier_scope / classifier_folder riding along
        // when they aren't the default "feed" scope. pushState for opens
        // so back returns to the unfiltered feed; replaceState for closes
        // so we don't stack empty history entries.
        _sync_classifier_filter_url: function (filter, options) {
            if (!window.history || !window.history.pushState) return;
            options = options || {};
            var url = window.location.pathname + window.location.search;
            var strip_keys = ['classifier_tag', 'classifier_author', 'classifier_title',
                              'classifier_url', 'classifier_text',
                              'classifier_scope', 'classifier_folder', 'classifier_feed',
                              'classifier_context_folder', 'classifier_context_river',
                              'classifier_source_story', 'classifier_training_scope',
                              'classifier_training_folder'];
            _.each(strip_keys, function (k) {
                url = $.updateQueryString(k, null, url);
            });
            if (filter) {
                url = $.updateQueryString('classifier_' + filter.type, encodeURIComponent(filter.value), url);
                if (filter.scope && filter.scope !== 'feed') {
                    url = $.updateQueryString('classifier_scope', filter.scope, url);
                }
                if (filter.folder_name) {
                    url = $.updateQueryString('classifier_folder', encodeURIComponent(filter.folder_name), url);
                }
                if (filter.feed_id) {
                    url = $.updateQueryString('classifier_feed', filter.feed_id, url);
                }
                if (filter.river_folder_name) {
                    url = $.updateQueryString('classifier_context_folder', encodeURIComponent(filter.river_folder_name), url);
                }
                if (filter.river_feed_id) {
                    url = $.updateQueryString('classifier_context_river', encodeURIComponent(filter.river_feed_id), url);
                }
                if (filter.story_hash) {
                    url = $.updateQueryString('classifier_source_story', encodeURIComponent(filter.story_hash), url);
                }
                if (filter.classifier_scope && filter.classifier_scope !== 'feed') {
                    url = $.updateQueryString('classifier_training_scope', filter.classifier_scope, url);
                }
                if (filter.classifier_folder_name) {
                    url = $.updateQueryString('classifier_training_folder', encodeURIComponent(filter.classifier_folder_name), url);
                }
                window.history[options.replace ? 'replaceState' : 'pushState']({}, "", url);
            } else {
                window.history.replaceState({}, "", url);
            }
        },

        _safe_decode_url_param: function (raw) {
            if (!raw) return '';
            try { return decodeURIComponent(raw); } catch (e) { return raw; }
        },

        // Returns the canonical filter object from the query string or
        // null if no classifier_* params are set.
        read_classifier_filter_from_url: function () {
            var found_type = null;
            var found_value = null;
            var types = NEWSBLUR.ClassifierConstants.FILTER_TYPES;
            for (var i = 0; i < types.length; i++) {
                var raw = $.getQueryString('classifier_' + types[i]);
                if (raw) {
                    found_type = types[i];
                    found_value = this._safe_decode_url_param(raw);
                    break;
                }
            }
            if (!found_type || !found_value) return null;

            var source_feed_id = parseInt($.getQueryString('classifier_feed'), 10);
            if (!_.isFinite(source_feed_id)) source_feed_id = null;

            return {
                type: found_type,
                value: found_value,
                scope: $.getQueryString('classifier_scope') || 'feed',
                folder_name: this._safe_decode_url_param($.getQueryString('classifier_folder')),
                feed_id: source_feed_id,
                river_folder_name: this._safe_decode_url_param($.getQueryString('classifier_context_folder')),
                river_feed_id: this._safe_decode_url_param($.getQueryString('classifier_context_river')),
                story_hash: this._safe_decode_url_param($.getQueryString('classifier_source_story')),
                classifier_scope: $.getQueryString('classifier_training_scope') || 'feed',
                classifier_folder_name: this._safe_decode_url_param($.getQueryString('classifier_training_folder'))
            };
        },

        reload_feed: function (options) {
            options = NEWSBLUR.classifier_filter_utils.preserve_active_filter(
                options,
                this.flags['classifier_filter']
            );

            if (this.flags['starred_view'] && this.flags['starred_highlights']) {
                options['highlights'] = true;
                options['model'] = NEWSBLUR.assets.starred_feeds.get('starred-highlights');
                this.open_starred_stories(options);
            } else if (this.flags['starred_view'] && this.flags['starred_tag']) {
                options['tag'] = this.flags['starred_tag'];
                this.open_starred_stories(options);
            } else if (this.flags['starred_view']) {
                this.open_starred_stories(options);
            } else if (this.active_feed == 'read') {
                this.open_read_stories(options);
            } else if (this.flags['social_view'] &&
                this.active_feed == 'river:blurblogs') {
                this.open_river_blurblogs_stories(options);
            } else if (this.flags['social_view'] &&
                this.active_feed == 'river:global') {
                options.global = true;
                this.open_river_blurblogs_stories(options);
            } else if (this.flags['timeless_view'] && this.is_timeless_feed()) {
                // reader.js: Keep header search, FeedOptionsPopover read_filter, and TimelessFilterView
                // synchronized instead of falling through to river_view / All Site Stories.
                this.timeless_state = this.timeless_state || {};
                if (options && 'search' in options) {
                    this.timeless_state.query = options.search || '';
                    this.flags.search = this.timeless_state.query;
                    this.flags.searching = !!this.timeless_state.query;
                    var $header_search = NEWSBLUR.app.story_titles_header &&
                        NEWSBLUR.app.story_titles_header.$('.NB-story-title-search-input');
                    if ($header_search && $header_search.length && !$header_search.is(':focus') &&
                        $header_search.val() !== this.timeless_state.query) {
                        $header_search.val(this.timeless_state.query);
                    }
                    this.$s.$story_titles_header.toggleClass('NB-searching', !!this.timeless_state.query);
                }
                if (options && options.read_filter) {
                    if (options.read_filter === 'unread') {
                        this.timeless_state.sort = 'unread';
                    } else if (options.read_filter === 'all' && this.timeless_state.sort === 'unread') {
                        this.timeless_state.sort = NEWSBLUR.Globals.is_archive ? 'for_you' : 'top';
                    }
                    this._sync_timeless_view_settings();
                    if (NEWSBLUR.app.story_titles_header) {
                        NEWSBLUR.app.story_titles_header.render();
                    }
                }
                if (NEWSBLUR.app.story_titles && NEWSBLUR.app.story_titles.render_timeless_filter_bar) {
                    NEWSBLUR.app.story_titles.render_timeless_filter_bar();
                }
                if (NEWSBLUR.app.story_list && NEWSBLUR.app.story_list.render_timeless_filter_bar) {
                    NEWSBLUR.app.story_list.render_timeless_filter_bar();
                }
                this.reload_timeless_stories();
            } else if (this.flags['trending_view'] &&
                this.active_feed && this.active_feed.indexOf('trending:') == 0) {
                options.trending_type = this.flags.trending_type;
                this.open_trending_stories(options);
            } else if (this.flags['social_view']) {
                this.open_social_stories(this.active_feed, options);
            } else if (this.flags['river_view']) {
                if (this.active_feed == 'river:infrequent') {
                    options.infrequent = NEWSBLUR.assets.preference('infrequent_stories_per_month');
                }
                this.open_river_stories(this.active_folder &&
                    this.active_folder.folder_view &&
                    this.active_folder.folder_view.$el,
                    this.active_folder,
                    options);
            } else if (this.active_feed) {
                this.open_feed(this.active_feed, options);
            }

            if (options.search && !_.contains(['feed', 'text', 'story'], this.story_view)) {
                this.switch_taskbar_view('feed', {
                    skip_save_type: true
                });
            }
        },

        open_feed: function (feed_id, options) {
            options = options || {};

            // If over feed limit, show feedchooser modal instead of opening feed
            if (NEWSBLUR.Globals.max_feed_limit &&
                NEWSBLUR.assets.feeds.active().length > NEWSBLUR.Globals.max_feed_limit) {
                return this.open_feedchooser_modal();
            }

            var self = this;
            var $story_titles = this.$s.$story_titles;
            var feed = this.model.get_feed(feed_id) || options.feed;
            var temp = feed && feed.get('temp') && !feed.get('subscribed');

            // If already showing this feed in tryfeed view, preserve state on refresh
            if (temp && !options.try_feed &&
                this.flags['showing_feed_in_tryfeed_view'] && this.active_feed == feed_id) {
                options.try_feed = true;
                options.preserve_tryfeed = true;
            }

            if (!feed || (temp && !options.try_feed)) {
                // Setup tryfeed views first, then come back here.
                console.log(["Temp open feed", feed_id, feed, options, temp]);
                options.feed = options.feed && options.feed.attributes;
                return this.load_feed_in_tryfeed_view(feed_id, options);
            }

            this.flags['opening_feed'] = true;

            if (options.try_feed || feed) {
                // Preserve tryfeed state when refreshing the same feed (non-temp case)
                if (!options.preserve_tryfeed &&
                    this.flags['showing_feed_in_tryfeed_view'] && this.active_feed == feed_id) {
                    options.preserve_tryfeed = true;
                }

                this.reset_feed(options);
                this.hide_splash_page();
                if (options.story_id) {
                    this.flags['select_story_in_feed'] = options.story_id;
                }
                if (options.story_title) {
                    this.flags['select_story_title_in_feed'] = options.story_title;
                }

                this.active_feed = feed.id;
                this.next_feed = feed.id;

                if (options.$feed) {
                    var selected_title_view = _.detect(feed.views, function (view) {
                        return view.el == options.$feed.get(0);
                    });
                    if (selected_title_view) {
                        feed.set("selected_title_view", selected_title_view, { silent: true });
                    }
                }
                if (options.feed && options.feed.set) {
                    options.feed.set('selected', true, options);
                } else {
                    feed.set('selected', true, options);
                }

                NEWSBLUR.app.taskbar_info.hide_stories_error();
                this.iframe_scroll = null;
                this.set_correct_story_view_for_feed(feed.id);
                this.make_feed_title_in_stories();
                this.switch_taskbar_view(this.story_view);
                this.switch_story_layout();

                if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                    NEWSBLUR.app.story_list.show_loading(options);
                } else {
                    NEWSBLUR.app.story_titles.show_loading(options);
                }

                _.delay(_.bind(function () {
                    if (!options.delay || feed.id == self.next_feed) {
                        this.model.load_feed(feed.id, 1, true, $.rescope(this.post_open_feed, this),
                            NEWSBLUR.app.taskbar_info.show_stories_error);
                    }
                }, this), options.delay || 0);

                if (_.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')) &&
                    (!this.story_view || this.story_view == 'page')) {
                    _.delay(_.bind(function () {
                        if (!options.delay || feed.id == this.next_feed) {
                            NEWSBLUR.app.original_tab_view.load_feed_iframe(feed.id);
                        }
                    }, this), options.delay || 0);
                } else {
                    NEWSBLUR.app.original_tab_view.unload_feed_iframe();
                    NEWSBLUR.app.story_tab_view.unload_story_iframe();
                    NEWSBLUR.app.text_tab_view.unload();
                    this.flags['iframe_prevented_from_loading'] = true;
                }
                this.setup_mousemove_on_views();

                if (!options.silent) {
                    var feed_title = feed.get('feed_title') || '';
                    var slug = _.string.words(_.string.clean(feed_title.replace(/[^a-z0-9\. ]/ig, ''))).join('-').toLowerCase();
                    var url = "site/" + feed.id + "/" + slug;
                    if (window.location.search.length) {
                        url = url + window.location.search;
                    }
                    if (!_.string.include(window.location.pathname, url)) {
                        NEWSBLUR.log(["Navigating to url", url]);
                        var already_on_feed = _.string.include(window.location.pathname, "site/" + feed.id + "/");
                        NEWSBLUR.router.navigate(url, {replace: already_on_feed});
                    }
                }
            }
        },

        post_open_feed: function (e, data, first_load) {
            if (!data) {
                NEWSBLUR.log(["No data from feed, trying again..."]);
                return this.open_feed(this.active_feed, { force: true });
            }
            var stories = data.stories;
            var tags = data.tags;
            var feed_id = data.feed_id;

            if (data.dupe_feed_id && this.active_feed == data.dupe_feed_id) {
                this.active_feed = data.feed_id;
            }

            this.flags['opening_feed'] = false;
            this.load_next_after_load();
            NEWSBLUR.app.story_titles_header.show_feed_hidden_story_title_indicator(first_load);
            // this.show_story_titles_above_intelligence_level({'animate': false});
            if (this.counts['find_next_unread_on_page_of_feed_stories_load']) {
                this.show_next_unread_story(true);
            } else if (this.counts['find_last_unread_on_page_of_feed_stories_load']) {
                this.show_last_unread_story(true);
            } else if (this.counts['select_story_in_feed'] || this.flags['select_story_in_feed']) {
                this.select_story_in_feed();
            }
            this.flags['story_titles_loaded'] = true;
            if (first_load) {
                this.find_story_with_action_preference_on_open_feed();
                this.position_mouse_indicator();

                if (_.contains(['story', 'text'], this.story_view) &&
                    !this.active_story &&
                    _.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')) &&
                    !this.counts['find_next_unread_on_page_of_feed_stories_load']) {
                    if (this.story_view == 'text') {
                        NEWSBLUR.app.text_tab_view.show_explainer_single_story_mode();
                    } else if (this.story_view == 'story') {
                        NEWSBLUR.app.story_tab_view.show_explainer_single_story_mode();
                    }
                }
            }

            NEWSBLUR.app.taskbar_info.hide_stories_progress_bar();
            var feed = this.model.get_feed(this.active_feed);
            if (feed && feed.get('not_yet_fetched')) {
                NEWSBLUR.app.story_titles.show_fetching_indicator();
                this.poll_for_fetch_completion(this.active_feed);
            }
            if (NEWSBLUR.Globals.is_anonymous) {
                this.show_tryout_signup_button();
            } else if (this.flags['showing_feed_in_tryfeed_view']) {
                this.show_tryfeed_add_button();
                this.correct_tryfeed_title();
            }
            this.check_search_indexing(data);
        },

        load_next_after_load: function () {
            if (this.flags['loaded_next_after_load']) return;
            this.flags['loaded_next_after_load'] = true;

            var next = $.getQueryString('next') || $.getQueryString('test');
            var add_url = $.getQueryString('add') || $.getQueryString('url');
            var story = $.getQueryString('story');
            if (next == 'notifications') {
                _.defer(function () {
                    NEWSBLUR.reader.open_notifications_modal(NEWSBLUR.assets.active_feed && NEWSBLUR.assets.active_feed.id);
                });
            }
            if (next == 'feedchooser') {
                _.defer(function () {
                    NEWSBLUR.reader.open_feedchooser_modal();
                });
            }
            if (next == 'premium') {
                _.defer(function () {
                    NEWSBLUR.reader.open_premium_upgrade_modal();
                });
            }
            if (next == 'gift') {
                _.defer(function () {
                    NEWSBLUR.reader.open_referrals_modal({ tab: 'gift' });
                });
            }
            if (next == 'refer') {
                _.defer(function () {
                    NEWSBLUR.reader.open_referrals_modal({ tab: 'refer' });
                });
            }
            if (add_url) {
                NEWSBLUR.reader.open_add_feed_modal({ url: url });
            }
            if (story) {
                this.flags['select_story_in_feed'] = story;
            }

            // if (window.history.replaceState && !$.getQueryString('test')) {
            //     // In case this needs to be found again: window.location.href = BACKBONE
            //     window.history.replaceState({}, null, '/');
            // }
        },

        set_correct_story_view_for_feed: function (feed_id, view) {
            feed_id = feed_id || this.active_feed;
            feed_id = this.active_story_view(feed_id);
            var feed = NEWSBLUR.assets.get_feed(feed_id);
            var $original_tabs = $('.task_view_page, .task_view_story');
            var $page_tab = $('.task_view_page');
            view = view || NEWSBLUR.assets.view_setting(feed_id);
            // console.log(['set_correct_story_view_for_feed', feed_id, view]);

            $original_tabs.removeClass('NB-disabled-page')
                .removeClass('NB-disabled')
                .removeClass('NB-hidden')
                .removeClass('NB-exception-page');
            $original_tabs.each(function () {
                $(this).tipsy('disable');
            });

            if (feed && view == 'original' &&
                (feed.get('disabled_page') ||
                    NEWSBLUR.utils.is_url_iframe_buster(feed.get('feed_link')))) {
                view = 'feed';
                $original_tabs.addClass('NB-disabled-page')
                    .addClass('NB-disabled')
                    .attr('title', gettext('The original page has been disabled by the publisher.'))
                    .tipsy({
                        gravity: 'n',
                        fade: true,
                        delayIn: 200
                    });
                $original_tabs.each(function () {
                    $(this).tipsy('enable');
                });
            } else if (this.flags.river_view) {
                $page_tab.addClass('NB-disabled');
                $('.NB-taskbar-button.task_view_page').addClass('NB-hidden');
                $('.NB-taskbar-button.task_view_feed').addClass('NB-first');
            } else if (feed && feed.get('has_exception') && feed.get('exception_type') == 'page') {
                if (view == 'page') {
                    view = 'feed';
                }
                $('.task_view_page').addClass('NB-exception-page');
            }


            var story_layout = NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
            this.$s.$story_titles[0].className = this.$s.$story_titles[0].className.replace(/ ?NB-layout-\w+/gi, '');
            this.$s.$story_titles.addClass('NB-layout-' + story_layout);

            if (_.contains(['list', 'grid', 'magazine'], story_layout)) {
                $('.NB-taskbar-button.task_view_page').addClass('NB-hidden');
                $('.NB-taskbar-button.task_view_feed').addClass('NB-first');
                $('.NB-taskbar-button.task_view_story').addClass('NB-hidden');
                $('.NB-taskbar-button.task_view_text').addClass('NB-last');
            } else if (_.contains(['split', 'full'], story_layout)) {
                if (!this.flags.river_view) {
                    $('.NB-taskbar-button.task_view_page').removeClass('NB-hidden');
                    $('.NB-taskbar-button.task_view_feed').removeClass('NB-first');
                }
                $('.NB-taskbar-button.task_view_story').removeClass('NB-hidden');
                $('.NB-taskbar-button.task_view_text').removeClass('NB-last');
            }

            if (_.contains(['starred', 'read'], feed_id)) {
                $page_tab.addClass('NB-disabled');
            }

            // console.log(['setting reader.story_view', view, " was:", this.story_view]);
            this.story_view = view;
        },

        // ================
        // = Story Layout =
        // ================

        switch_story_layout: function (story_layout, force, options) {
            options = options || {};
            var explicit_layout = story_layout;
            var feed_layout = NEWSBLUR.assets.view_setting(this.active_feed, 'layout');
            var active_layout = this.story_layout;
            story_layout = story_layout || feed_layout || active_layout;

            // console.log(['switch_story_layout', active_layout, feed_layout, story_layout, this.active_feed, story_layout == active_layout]);
            if (story_layout == active_layout && !force) {
                if (NEWSBLUR.Appearance) {
                    NEWSBLUR.Appearance.apply();
                }
                return;
            }

            this.story_layout = story_layout;

            if (!this.active_feed) return;

            // reader.js: apply effective per-feed/folder style classes before story_titles renders.
            if (NEWSBLUR.Appearance) {
                NEWSBLUR.Appearance.apply();
            }

            // reader.js: only persist a per-feed/folder layout override when the reader explicitly
            // picks a layout (not when opening a feed). Picking the global default clears any
            // existing override on this feed/folder.
            if (explicit_layout && !options.skip_save) {
                var default_layout = NEWSBLUR.Preferences['story_layout'];
                var stored = NEWSBLUR.Preferences.view_settings && NEWSBLUR.Preferences.view_settings[this.active_feed + ''];
                if (story_layout == default_layout) {
                    if (stored && !_.isString(stored) && stored['l']) {
                        NEWSBLUR.assets.clear_view_settings('layout', null, this.active_feed);
                    }
                } else {
                    NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, { 'layout': story_layout });
                }
            }

            this.set_correct_story_view_for_feed();
            this.apply_resizable_layout({ right_side: true });

            NEWSBLUR.app.story_titles.render({ immediate: !!force });

            if (story_layout == 'list') {
                if (this.active_story) {
                    this.active_story.story_title_view.toggle_selected();
                }
                NEWSBLUR.app.story_list.clear();
            } else if (story_layout == 'grid') {
                if (this.active_story) {
                    this.active_story.story_title_view.toggle_selected();
                }
                NEWSBLUR.app.story_list.clear();
            } else if (story_layout == 'magazine') {
                if (this.active_story) {
                    this.active_story.story_title_view.toggle_selected();
                }
                NEWSBLUR.app.story_list.clear();
            } else if (story_layout == 'split') {
                NEWSBLUR.app.story_list.render();
                if (this.active_story) {
                    NEWSBLUR.app.story_list.show_only_selected_story();
                    this.active_story.story_title_view.toggle_selected();
                    this.active_story.story_view.toggle_selected();
                }
            } else if (story_layout == 'full') {
                NEWSBLUR.app.story_list.render();
                if (this.active_story) {
                    NEWSBLUR.app.story_list.show_only_selected_story();
                    this.active_story.story_title_view.toggle_selected();
                    this.active_story.story_view.toggle_selected();
                } else {
                    this.find_story_with_action_preference_on_open_feed();
                }
            }

            this.switch_to_correct_view();
            this.make_feed_title_in_stories();
            this.add_body_classes();
            // reader.js: a style change can redraw the same layout. Rebuilding its menu would
            // detach the clicked option before jquery.newsblur.js checks for an outside click.
            if (NEWSBLUR.Appearance && story_layout != active_layout) {
                NEWSBLUR.Appearance.on_layout_change(story_layout);
            }
            if (NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.is_active()) {
                NEWSBLUR.app.mobile.update_titles_bar();
            }

            _.defer(function () {
                NEWSBLUR.app.story_titles.scroll_to_selected_story();
                NEWSBLUR.app.story_list.scroll_to_selected_story();
                NEWSBLUR.app.feed_list.scroll_to_selected();
                if (_.contains(['split', 'list', 'grid', 'magazine'],
                    NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                    NEWSBLUR.app.story_titles.fill_out();
                } else {
                    NEWSBLUR.app.story_list.fill_out();
                }
            });
        },

        // ==================
        // = Saved Searches =
        // ==================

        open_saved_search: function (options) {
            var search_model = options.search_model;
            var feed_id = search_model.get('feed_id');
            var query = search_model.get('query');
            var feed_model = NEWSBLUR.assets.get_feed(feed_id);
            NEWSBLUR.reader.flags.searching = true;
            NEWSBLUR.reader.flags.search = query;
            options['search'] = query;
            options['router'] = true;
            search_model.set('selected', true);
            options.feed = options.search_model;

            if (feed_id == 'river:') {
                this.open_river_stories(options.$feed, feed_model, options);
            } else if (feed_id == 'river:daily-briefing') {
                this.open_daily_briefing(options);
            } else if (feed_id == 'river:infrequent') {
                options.infrequent = NEWSBLUR.assets.preference('infrequent_stories_per_month');
                this.open_river_stories(options.$feed, feed_model, options);
            } else if (_.string.startsWith(feed_id, 'river:')) {
                this.open_river_stories(options.$feed, feed_model, options);
            } else if (feed_id == "read") {
                this.open_read_stories(options);
            } else if (feed_id == 'starred') {
                this.open_starred_stories(options);
            } else if (feed_id == 'starred-highlights') {
                options.highlights = true;
                options.model = feed_model;
                this.open_starred_stories(options);
            } else if (_.string.startsWith(feed_id, 'starred:')) {
                if (feed_model && feed_model.get('is_highlights')) {
                    options.highlights = true;
                    options.model = feed_model;
                } else {
                    options.tag = feed_model ? feed_model.tag_slug() : feed_id.replace('starred:', '');
                }
                this.open_starred_stories(options);
            } else if (this.is_timeless_feed(feed_id)) {
                var timeless_theme = _.string.startsWith(feed_id, 'timeless:')
                    ? feed_id.replace('timeless:', '')
                    : '';
                this.open_timeless_stories(_.extend({}, options, {
                    theme: timeless_theme,
                    query: query,
                    search: query
                }));
                if (search_model) search_model.set('selected', true);
                window.history.replaceState({}, "", $.updateQueryString('search', query, window.location.pathname));
                NEWSBLUR.app.story_titles_header.show_hidden_story_titles();
                return;
            } else if (_.string.startsWith(feed_id, 'feed:')) {
                this.open_feed(parseInt(feed_id.replace('feed:', ''), 10), options);
            } else if (_.string.startsWith(feed_id, 'social:')) {
                this.open_social_stories(feed_id, options);
            }

            window.history.replaceState({}, "", $.updateQueryString('search', query, window.location.pathname));

            NEWSBLUR.reader.reload_feed(options);
            NEWSBLUR.app.story_titles_header.show_hidden_story_titles();
        },

        // ===================
        // = Starred Stories =
        // ===================

        update_starred_counts: function () {
            NEWSBLUR.assets.update_starred_counts(_.bind(function (data) {
                this.update_starred_count();
            }, this));
        },

        update_starred_count: function () {
            var starred_count = this.model.starred_count;
            var $starred_count = $('.NB-feeds-header-count', this.$s.$starred_header);
            var $starred_container = this.$s.$starred_header.closest('.NB-feeds-header-container');

            if (starred_count <= 0) {
                this.$s.$starred_header.addClass('NB-empty');
                $starred_count.text('');
                $starred_container.slideUp(350);
            } else if (starred_count > 0) {
                $starred_count.text(starred_count);
                this.$s.$starred_header.removeClass('NB-empty');
                $starred_container.slideDown(350);
            }
        },

        open_starred_stories: function (options) {
            options = options || {};
            var $story_titles = this.$s.$story_titles;

            this.reset_feed(options, { entering_river: true });
            this.hide_splash_page();
            if (options.story_id) {
                this.flags['select_story_in_feed'] = options.story_id;
            }

            this.iframe_scroll = null;
            var is_highlights = !!options.highlights || !!(options.model && options.model.get('is_highlights'));
            if (is_highlights && !options.model) {
                var highlights_model = NEWSBLUR.assets.starred_feeds.detect(function (feed) {
                    return feed.get('is_highlights');
                });
                if (highlights_model) {
                    options.model = highlights_model;
                }
            } else if (options.tag && !options.model) {
                var model = NEWSBLUR.assets.starred_feeds.detect(function (feed) {
                    return !feed.get('is_highlights') && (feed.tag_slug() == options.tag || feed.get('tag') == options.tag);
                });
                if (!model && options.tag == 'highlights') {
                    model = NEWSBLUR.assets.starred_feeds.detect(function (feed) {
                        return feed.get('is_highlights');
                    });
                    if (!model) is_highlights = true;
                }
                if (model) {
                    options.model = model;
                    options.tag = model.get('tag');
                    is_highlights = !!model.get('is_highlights');
                }
            }
            if (is_highlights) {
                this.active_feed = options.model ? options.model.id : 'starred-highlights';
                this.flags['starred_highlights'] = true;
                this.flags['starred_tag'] = null;
                if (options.model) {
                    options.model.set('selected', true);
                }
            } else if (options.tag && options.model) {
                this.active_feed = options.model.id;
                this.flags['starred_highlights'] = false;
                this.flags['starred_tag'] = options.model.get('tag');
                if (options.feed) {
                    options.feed.set('selected', true);
                } else {
                    options.model.set('selected', true);
                }
            } else {
                this.active_feed = 'starred';
                if (options.feed) {
                    options.feed.set('selected', true);
                } else {
                    this.$s.$starred_header.addClass('NB-selected');
                }
                this.flags['starred_highlights'] = false;
                this.flags['starred_tag'] = null;
            }
            this.flags['starred_view'] = true;
            this.$s.$layout.addClass('NB-view-river');
            this.flags.river_view = true;

            $('.task_view_page', this.$s.$taskbar).addClass('NB-disabled');
            var explicit_view_setting = this.model.view_setting(this.active_feed, 'view');
            if (!explicit_view_setting || explicit_view_setting == 'page') {
                explicit_view_setting = 'feed';
            }
            this.set_correct_story_view_for_feed(this.active_feed, explicit_view_setting);
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.setup_mousemove_on_views();
            this.make_feed_title_in_stories();
            NEWSBLUR.app.feed_list.scroll_to_show_selected_folder();

            if (!options.silent) {
                var url = "/saved";
                if (is_highlights) {
                    url += "/-highlights";
                } else if (options.model) {
                    url += "/" + options.model.tag_slug();
                }
                if (window.location.pathname != url) {
                    NEWSBLUR.log(["Navigating to url", url]);
                    NEWSBLUR.router.navigate(url);
                }
            }

            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading(options);
            } else {
                NEWSBLUR.app.story_titles.show_loading(options);
            }
            NEWSBLUR.app.taskbar_info.hide_stories_error();

            this.model.fetch_starred_stories(1, this.flags['starred_tag'], !!this.flags['starred_highlights'], _.bind(this.post_open_starred_stories, this),
                NEWSBLUR.app.taskbar_info.show_stories_error, true);


        },

        post_open_starred_stories: function (data, first_load) {
            if (!this.flags['starred_view']) return;

            // NEWSBLUR.log(['post_open_starred_stories', data.stories.length, first_load]);
            this.flags['opening_feed'] = false;
            if (this.counts['select_story_in_feed'] || this.flags['select_story_in_feed']) {
                this.select_story_in_feed();
            }
            if (first_load) {
                this.find_story_with_action_preference_on_open_feed();
            }
            // this.show_story_titles_above_intelligence_level({'animate': false});
            this.flags['story_titles_loaded'] = true;
        },

        // =========================
        // = Daily Briefing Feed =
        // =========================

        open_daily_briefing: function (options) {
            options = options || {};
            var self = this;
            var new_section = options.section || null;
            var same_section = new_section === this.flags.briefing_section;
            var switching_section = this.flags.briefing_view &&
                NEWSBLUR.assets.briefing_data &&
                this.active_feed == 'river:daily-briefing' &&
                new_section && !same_section;

            if (!switching_section) {
                this.reset_feed(options, { entering_river: true });
                this.hide_splash_page();
            }

            this.active_feed = 'river:daily-briefing';

            this.iframe_scroll = null;
            this.$s.$layout.addClass('NB-view-river');
            this.flags.river_view = true;
            this.flags.briefing_view = true;
            this.flags.briefing_section = options.section || null;
            if (options.story_hash) {
                this.flags['briefing_select_story'] = options.story_hash;
            }

            this.$s.$river_briefing_header.addClass('NB-selected');

            if (!options.silent) {
                var url = options.section ? "/briefing/" + options.section : "/briefing";
                if (window.location.pathname != url) {
                    NEWSBLUR.log(["Navigating to url", url]);
                    NEWSBLUR.router.navigate(url);
                }
            }

            // reader.js: If already viewing briefing, just re-render with cached data
            // instead of re-fetching from the server.
            if (switching_section) {
                if (NEWSBLUR.app.story_titles) {
                    NEWSBLUR.app.story_titles.render();
                }
                return;
            }

            this.flags['opening_feed'] = true;

            $('.task_view_page', this.$s.$taskbar).addClass('NB-disabled');
            var explicit_view_setting = this.model.view_setting(this.active_feed, 'view');
            if (!explicit_view_setting || explicit_view_setting == 'page') {
                explicit_view_setting = 'feed';
            }
            this.set_correct_story_view_for_feed(this.active_feed, explicit_view_setting);
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.setup_mousemove_on_views();
            this.make_feed_title_in_stories();

            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading(options);
            } else {
                NEWSBLUR.app.story_titles.show_loading(options);
            }

            this.model.fetch_briefing_stories(1,
                _.bind(this.post_open_daily_briefing, this),
                NEWSBLUR.app.taskbar_info.show_stories_error
            );
        },

        post_open_daily_briefing: function (data) {
            if (!this.flags['briefing_view']) return;

            this.flags['opening_feed'] = false;
            this.flags['briefing_loading_page'] = false;

            var is_append = data.page > 1;

            if (is_append) {
                // reader.js: Append new briefings to existing data for infinite scroll
                NEWSBLUR.assets.briefing_data.briefings = (NEWSBLUR.assets.briefing_data.briefings || []).concat(data.briefings || []);
                NEWSBLUR.assets.briefing_data.has_next_page = data.has_next_page;
                NEWSBLUR.assets.briefing_data.page = data.page;
            } else {
                // reader.js: Store briefing data for the story titles view to render
                NEWSBLUR.assets.briefing_data = data;
            }

            // reader.js: Build aggregate section counts from all briefings' curated_sections
            // and include sections that only exist in section_summaries (meta sections
            // like quick_catchup that reference stories from other sections).
            var all_briefings = NEWSBLUR.assets.briefing_data.briefings || [];
            var section_definitions = NEWSBLUR.assets.briefing_data.section_definitions || {};
            var aggregate_sections = {};
            _.each(all_briefings, function (briefing) {
                var sections = briefing.curated_sections || {};
                _.each(sections, function (hashes, key) {
                    if (!aggregate_sections[key]) {
                        aggregate_sections[key] = 0;
                    }
                    aggregate_sections[key] += (hashes || []).length;
                });
                // reader.js: Include sections from section_summaries that have no curated stories
                var summaries = briefing.section_summaries || {};
                _.each(summaries, function (html, key) {
                    if (!(key in aggregate_sections)) {
                        aggregate_sections[key] = 0;
                    }
                });
            });

            if (!data.enabled) {
                // reader.js: Show full-pane onboarding for users who haven't opted in
                if (this.briefing_onboarding_view) {
                    this.briefing_onboarding_view.close();
                }
                this.briefing_onboarding_view = new NEWSBLUR.Views.BriefingOnboardingView({
                    preferences: data.preferences
                });
                this.$s.$content_pane.append(this.briefing_onboarding_view.$el);
            } else {
                // reader.js: Re-render story titles for normal briefing view
                if (NEWSBLUR.app.story_titles) {
                    if (is_append) {
                        NEWSBLUR.app.story_titles.append_briefing_page(data.briefings || []);
                    } else {
                        NEWSBLUR.app.story_titles.render();
                    }
                }
            }

            this.flags['story_titles_loaded'] = true;

            // reader.js: Auto-select story from ?story=HASH query param (email deep links)
            if (this.flags['briefing_select_story']) {
                var story_hash = this.flags['briefing_select_story'];
                this.flags['briefing_select_story'] = null;
                var story = NEWSBLUR.assets.stories.get_by_story_hash(story_hash);
                if (story) {
                    _.delay(function () {
                        story.set('selected', true);
                    }, 100);
                } else if (data.is_preview) {
                    // reader.js: The linked story is beyond the 3-story preview that
                    // non-archive users receive, so there's nothing to select. Show
                    // the Premium Archive upgrade instead of silently doing nothing.
                    _.delay(function () {
                        NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'briefing' });
                    }, 100);
                }
            }
        },

        load_next_briefing_page: function () {
            if (!this.flags.briefing_view) return;
            if (this.flags.briefing_loading_page) return;
            var briefing_data = NEWSBLUR.assets.briefing_data;
            if (!briefing_data || !briefing_data.has_next_page) return;

            var next_page = (briefing_data.page || 1) + 1;
            this.flags.briefing_loading_page = true;

            if (NEWSBLUR.app.story_titles) {
                NEWSBLUR.app.story_titles.show_briefing_loading();
            }

            this.model.fetch_briefing_stories(next_page,
                _.bind(this.post_open_daily_briefing, this),
                _.bind(function () {
                    this.flags.briefing_loading_page = false;
                    if (NEWSBLUR.app.story_titles) {
                        NEWSBLUR.app.story_titles.hide_briefing_loading();
                    }
                    NEWSBLUR.app.taskbar_info.show_stories_error.apply(
                        NEWSBLUR.app.taskbar_info, arguments
                    );
                }, this)
            );
        },

        generate_daily_briefing: function (callback) {
            this.flags.briefing_generating = true;

            if (this.briefing_onboarding_view) {
                this.briefing_onboarding_view.show_progress(gettext("Starting briefing generation..."));
            } else if (NEWSBLUR.app.story_titles) {
                NEWSBLUR.app.story_titles.show_briefing_progress(gettext("Starting briefing generation..."));
            }
            this.model.generate_briefing(callback);

            // reader.js: Timeout safety net — if no socket event arrives within 90s,
            // show an error so the UI doesn't spin forever (e.g. Celery crash).
            clearTimeout(this.flags.briefing_generate_timeout);
            this.flags.briefing_generate_timeout = _.delay(_.bind(function () {
                if (!this.flags.briefing_generating) return;
                this.handle_briefing_error({ error: gettext("Briefing generation timed out. Please try again.") });
            }, this), 120 * 1000);
        },

        handle_briefing_start: function () {
            this.flags.briefing_generating = true;
            if (this.briefing_onboarding_view) {
                this.briefing_onboarding_view.show_progress(gettext("Starting briefing generation..."));
            } else if (NEWSBLUR.app.story_titles) {
                NEWSBLUR.app.story_titles.show_briefing_progress(gettext("Starting briefing generation..."));
            }
        },

        handle_briefing_progress: function (data) {
            var message = data.message || gettext("Generating...");
            if (this.briefing_onboarding_view) {
                this.briefing_onboarding_view.show_progress(message);
            } else if (NEWSBLUR.app.story_titles) {
                NEWSBLUR.app.story_titles.show_briefing_progress(message);
            }
        },

        handle_briefing_complete: function () {
            clearTimeout(this.flags.briefing_generate_timeout);
            this.flags.briefing_generating = false;
            if (this.briefing_onboarding_view) {
                this.briefing_onboarding_view.close();
                this.briefing_onboarding_view = null;
            }
            if (this.flags.briefing_view) {
                this.model.fetch_briefing_stories(1,
                    _.bind(this.post_open_daily_briefing, this),
                    NEWSBLUR.app.taskbar_info.show_stories_error
                );
            }
        },

        handle_briefing_error: function (data) {
            clearTimeout(this.flags.briefing_generate_timeout);
            this.flags.briefing_generating = false;
            var error_message = data.error || gettext("Generation failed.");
            if (this.briefing_onboarding_view) {
                this.briefing_onboarding_view.show_error(error_message);
            } else if (NEWSBLUR.app.story_titles) {
                NEWSBLUR.app.story_titles.show_briefing_error(error_message);
            }
        },

        // =====================
        // = Read Stories Feed =
        // =====================

        open_read_stories: function (options) {
            options = options || {};
            var $story_titles = this.$s.$story_titles;

            this.reset_feed(options, { entering_river: true });
            this.hide_splash_page();
            this.active_feed = 'read';
            if (options.story_id) {
                this.flags['select_story_in_feed'] = options.story_id;
            }

            this.iframe_scroll = null;
            this.$s.$read_header.addClass('NB-selected');
            this.$s.$layout.addClass('NB-view-river');
            this.flags.river_view = true;

            $('.task_view_page', this.$s.$taskbar).addClass('NB-disabled');
            var explicit_view_setting = this.model.view_setting(this.active_feed, 'view');
            if (!explicit_view_setting || explicit_view_setting == 'page') {
                explicit_view_setting = 'feed';
            }
            this.set_correct_story_view_for_feed(this.active_feed, explicit_view_setting);
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.setup_mousemove_on_views();
            this.make_feed_title_in_stories();

            if (!options.silent) {
                var url = "/read";
                if (window.location.pathname != url) {
                    NEWSBLUR.log(["Navigating to url", url]);
                    NEWSBLUR.router.navigate(url);
                }
            }

            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading(options);
            } else {
                NEWSBLUR.app.story_titles.show_loading(options);
            }
            NEWSBLUR.app.taskbar_info.hide_stories_error();

            this.model.fetch_read_stories(1, _.bind(this.post_open_read_stories, this),
                NEWSBLUR.app.taskbar_info.show_stories_error, true);
        },

        post_open_read_stories: function (data, first_load) {
            if (this.active_feed == 'read') {
                // NEWSBLUR.log(['post_open_read_stories', data.stories.length, first_load]);
                this.flags['opening_feed'] = false;
                if (this.counts['select_story_in_feed'] || this.flags['select_story_in_feed']) {
                    this.select_story_in_feed();
                }
                if (first_load) {
                    this.find_story_with_action_preference_on_open_feed();
                }
                // this.show_story_titles_above_intelligence_level({'animate': false});
                this.flags['story_titles_loaded'] = true;
            }
        },

        // =================
        // = River of News =
        // =================

        open_river_stories: function ($folder, folder, options) {
            options = options || {};

            // If over feed limit, show feedchooser modal instead of opening folder
            if (NEWSBLUR.Globals.max_feed_limit &&
                NEWSBLUR.assets.feeds.active().length > NEWSBLUR.Globals.max_feed_limit) {
                return this.open_feedchooser_modal();
            }

            $folder = $folder || this.$s.$feed_list;
            var folder_title = folder && folder.get('folder_title') || 'Everything';

            this.reset_feed(options, { entering_river: true });

            if (options.story_id) {
                this.flags['select_story_in_feed'] = options.story_id;
            }

            this.hide_splash_page();
            if (options.infrequent) {
                folder_title = "Infrequent";
                this.active_feed = 'river:infrequent';
                if (options.feed) {
                    options.feed.set('selected', true);
                } else {
                    this.$s.$river_infrequent_header.addClass('NB-selected');
                }
            } else if (!folder || folder.get('fake') || !folder.get('folder_title')) {
                this.active_feed = 'river:';
                if (options.feed) {
                    options.feed.set('selected', true);
                } else {
                    this.$s.$river_sites_header.addClass('NB-selected');
                }
            } else {
                this.active_feed = 'river:' + folder_title;
                if (options.feed) {
                    options.feed.set('selected', true);
                } else {
                    var folder_view = NEWSBLUR.assets.folders.get_view($folder) ||
                        folder && folder.folder_view;
                    if (folder_view && folder_view.model) {
                        folder_view.model.set('selected', true);
                    }
                }
            }
            this.active_folder = folder || NEWSBLUR.assets.folders;

            this.iframe_scroll = null;
            this.flags['opening_feed'] = true;
            this.$s.$layout.addClass('NB-view-river');
            this.flags.river_view = true;

            $('.task_view_page', this.$s.$taskbar).addClass('NB-disabled');
            var explicit_view_setting = this.model.view_setting(this.active_feed, 'view');
            if (!explicit_view_setting || explicit_view_setting == 'page') {
                explicit_view_setting = 'feed';
            }
            this.set_correct_story_view_for_feed(this.active_feed, explicit_view_setting);
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.setup_mousemove_on_views();
            this.make_feed_title_in_stories();
            NEWSBLUR.app.feed_list.scroll_to_show_selected_folder();

            if (!options.silent) {
                var slug = folder_title.replace(/ /g, '-').toLowerCase();
                var url = "folder/" + slug;
                if (!_.string.include(window.location.pathname, url)) {
                    NEWSBLUR.log(["Navigating to url", url]);
                    NEWSBLUR.router.navigate(url);
                }
            }

            var visible_only = this.model.view_setting(this.active_feed, 'read_filter') == 'unread';
            if (NEWSBLUR.reader.flags.search) visible_only = false;
            if (NEWSBLUR.reader.flags.feed_list_showing_starred) visible_only = false;
            var relevance_order = NEWSBLUR.relevance_order &&
                NEWSBLUR.relevance_order.asks_relevance(this.model.view_setting(this.active_feed, 'order'), NEWSBLUR.Globals);
            var feeds;
            // Guard against active_folder not having expected methods (e.g., in Add Site view)
            if (!this.active_folder || typeof this.active_folder.feed_ids_in_folder !== 'function') {
                feeds = [];
            } else if (relevance_order) {
                // reader.js: a list in relevance order names every site of the folder, those with nothing unread
                // included, on every page and new stories request: its snapshot is bound to them, and a site with
                // nothing unread when it opened takes its new stories only if it is among them
                // (apps/relevance/order.py). All Site Stories names none, which the server takes as every site the
                // person reads.
                feeds = this.active_feed == 'river:' ? [] : this.active_folder.feed_ids_in_folder();
            } else if (visible_only) {
                feeds = _.pluck(this.active_folder.feeds_with_unreads(), 'id');
                if (!feeds.length) {
                    feeds = this.active_folder.feed_ids_in_folder();
                }
            } else {
                feeds = this.active_folder.feed_ids_in_folder();
            }
            this.cache['river_feeds_with_unreads'] = feeds;
            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading(options);
            } else {
                NEWSBLUR.app.story_titles.show_loading(options);
            }
            NEWSBLUR.app.taskbar_info.hide_stories_error();
            // NEWSBLUR.app.taskbar_info.show_stories_progress_bar(feeds.length);
            // reader.js: a dashboard module's stories come from its own snapshot, so a list in relevance order opens
            // from its first page instead of from them.
            if (options.dashboard_transfer && !relevance_order) {
                NEWSBLUR.assets.stories.reset(options.dashboard_transfer.map(function (story) {
                    return story.toJSON();
                }));
                if (this.counts['select_story_in_feed'] || this.flags['select_story_in_feed']) {
                    this.select_story_in_feed();
                }
                this.model.fetch_river_stories(this.active_feed, feeds, 1, { 'infrequent': options.infrequent },
                    _.bind(this.post_open_river_stories, this), NEWSBLUR.app.taskbar_info.show_stories_error, false);
            } else {
                this.model.fetch_river_stories(this.active_feed, feeds, 1, { 'infrequent': options.infrequent },
                    _.bind(this.post_open_river_stories, this), NEWSBLUR.app.taskbar_info.show_stories_error, true);
            }
        },

        post_open_river_stories: function (data, first_load) {
            if (!data) {
                return NEWSBLUR.app.taskbar_info.show_stories_error(data);
            }

            if (this.active_feed && _.isString(this.active_feed) &&
                this.active_feed.indexOf('river:') != -1) {
                this.flags['opening_feed'] = false;
                NEWSBLUR.app.story_titles_header.show_feed_hidden_story_title_indicator(first_load);
                // this.show_story_titles_above_intelligence_level({'animate': false});
                this.flags['story_titles_loaded'] = true;
                if (this.counts['find_next_unread_on_page_of_feed_stories_load']) {
                    this.show_next_unread_story(true);
                } else if (this.counts['find_last_unread_on_page_of_feed_stories_load']) {
                    this.show_last_unread_story(true);
                } else if (this.counts['select_story_in_feed'] || this.flags['select_story_in_feed']) {
                    this.select_story_in_feed();
                }
                // NEWSBLUR.app.taskbar_info.hide_stories_progress_bar(_.bind(function() {
                if (first_load) {
                    this.position_mouse_indicator();
                }
                // }, this));
                if (NEWSBLUR.Globals.is_anonymous) {
                    this.show_tryout_signup_button();
                } else if (first_load) {
                    this.find_story_with_action_preference_on_open_feed();
                    if (NEWSBLUR.assets.preference('feed_view_single_story') &&
                        !this.active_story &&
                        _.contains(['full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')) &&
                        !this.counts['find_next_unread_on_page_of_feed_stories_load']) {
                        this.show_next_story(1, { selected_automatically: true });
                    }

                }
                this.check_search_indexing(data);
            }
        },

        // ===================
        // = River Blurblogs =
        // ===================

        open_river_blurblogs_stories: function (options) {
            options = options || {};
            var $story_titles = this.$s.$story_titles;
            var folder_title = options.global ? "Global Blurblogs" : "Blurblogs";

            this.reset_feed(options, { entering_river: true });
            this.hide_splash_page();

            this.active_feed = options.global ? 'river:global' : 'river:blurblogs';
            this.active_folder = new Backbone.Model({
                id: this.active_feed,
                folder_title: options.global ? "Global Shared Stories" : "All Shared Stories",
                fake: true,
                show_options: true
            });

            if (options.global) {
                this.$s.$river_global_header.addClass('NB-selected');
            } else {
                this.$s.$river_blurblogs_header.addClass('NB-selected');
            }

            this.iframe_scroll = null;
            this.flags['opening_feed'] = true;
            this.$s.$layout.addClass('NB-view-river');
            this.flags.river_view = true;
            this.flags.social_view = true;
            this.flags.global_blurblogs = options.global;
            if (options.story_id) {
                this.flags['select_story_in_feed'] = options.story_id;
            }

            $('.task_view_page', this.$s.$taskbar).addClass('NB-disabled');
            var explicit_view_setting = this.model.view_setting(this.active_feed, 'view');
            if (!explicit_view_setting || explicit_view_setting == 'page') {
                explicit_view_setting = 'feed';
            }
            this.set_correct_story_view_for_feed(this.active_feed, explicit_view_setting);
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.setup_mousemove_on_views();
            this.make_feed_title_in_stories();
            NEWSBLUR.app.feed_list.scroll_to_show_selected_folder();

            if (!options.silent) {
                var slug = folder_title.replace(/ /g, '-').toLowerCase();
                var url = "folder/" + slug;
                if (!_.string.include(window.location.pathname, url)) {
                    NEWSBLUR.log(["Navigating to url", url]);
                    NEWSBLUR.router.navigate(url);
                }
            }

            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading(options);
            } else {
                NEWSBLUR.app.story_titles.show_loading(options);
            }
            NEWSBLUR.app.taskbar_info.hide_stories_error();
            NEWSBLUR.app.taskbar_info.show_stories_progress_bar(100); // Assume 100 followees for popular
            if (options.dashboard_transfer) {
                NEWSBLUR.assets.stories.reset(options.dashboard_transfer.map(function (story) {
                    return story.toJSON();
                }));
                if (this.counts['select_story_in_feed'] || this.flags['select_story_in_feed']) {
                    this.select_story_in_feed();
                }
                this.model.fetch_river_blurblogs_stories(this.active_feed, 1,
                    { 'global': this.flags.global_blurblogs },
                    _.bind(this.post_open_river_blurblogs_stories, this),
                    NEWSBLUR.app.taskbar_info.show_stories_error, false);
            } else {
                this.model.fetch_river_blurblogs_stories(this.active_feed, 1,
                    { 'global': this.flags.global_blurblogs },
                    _.bind(this.post_open_river_blurblogs_stories, this),
                    NEWSBLUR.app.taskbar_info.show_stories_error, true);
            }
        },

        post_open_river_blurblogs_stories: function (data, first_load) {
            // NEWSBLUR.log(['post_open_river_stories', data, this.active_feed]);
            if (!data) {
                return NEWSBLUR.app.taskbar_info.show_stories_error(data);
            }

            if (this.active_feed && _.isString(this.active_feed) &&
                this.active_feed.indexOf('river:') != -1) {
                this.flags['opening_feed'] = false;
                NEWSBLUR.app.story_titles_header.show_feed_hidden_story_title_indicator(first_load);
                // this.show_story_titles_above_intelligence_level({'animate': false});
                this.flags['story_titles_loaded'] = true;
                if (this.counts['find_next_unread_on_page_of_feed_stories_load']) {
                    this.show_next_unread_story(true);
                } else if (this.counts['find_last_unread_on_page_of_feed_stories_load']) {
                    this.show_last_unread_story(true);
                } else if (this.counts['select_story_in_feed'] ||
                    this.flags['select_story_in_feed']) {
                    this.select_story_in_feed();
                }
                if (first_load) {
                    this.find_story_with_action_preference_on_open_feed();
                    this.position_mouse_indicator();
                }
                NEWSBLUR.app.taskbar_info.hide_stories_progress_bar();
                if (NEWSBLUR.Globals.is_anonymous) {
                    this.show_tryout_signup_button();
                }
            }
        },

        // =============================
        // = Trending Stories Feature =
        // =============================

        open_trending_stories: function (options) {
            options = options || {};
            var trending_type = options.trending_type || 'well_read';
            if (trending_type == 'timeless_reads') {
                return this.open_timeless_stories(options);
            }
            var folder_titles = {
                'well_read': gettext('Widely Read Stories'),
                'long_reads': gettext('Long Reads'),
                'good_reads': gettext('Good Reads')
            };
            var folder_title = folder_titles[trending_type] || folder_titles['well_read'];

            this.reset_feed(options, { entering_river: true });
            this.hide_splash_page();

            this.active_feed = 'trending:' + trending_type;
            this.active_folder = new Backbone.Model({
                id: this.active_feed,
                folder_title: folder_title,
                fake: true,
                show_options: true
            });

            if (trending_type == 'good_reads') {
                this.$s.$river_good_reads_header.addClass('NB-selected');
            } else if (trending_type == 'long_reads') {
                this.$s.$river_long_reads_header.addClass('NB-selected');
            } else {
                this.$s.$river_well_read_header.addClass('NB-selected');
            }

            this.iframe_scroll = null;
            this.flags['opening_feed'] = true;
            this.$s.$layout.addClass('NB-view-river');
            this.flags.river_view = true;
            this.flags.trending_view = true;
            this.flags.trending_type = trending_type;
            if (options.story_id) {
                this.flags['select_story_in_feed'] = options.story_id;
            }

            $('.task_view_page', this.$s.$taskbar).addClass('NB-disabled');
            var explicit_view_setting = this.model.view_setting(this.active_feed, 'view');
            if (!explicit_view_setting || explicit_view_setting == 'page') {
                explicit_view_setting = 'feed';
            }
            this.set_correct_story_view_for_feed(this.active_feed, explicit_view_setting);
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.setup_mousemove_on_views();
            this.make_feed_title_in_stories();
            NEWSBLUR.app.feed_list.scroll_to_show_selected_folder();

            if (!options.silent) {
                var slug = folder_title.replace(/ /g, '-').toLowerCase();
                var url = "folder/" + slug;
                if (!_.string.include(window.location.pathname, url)) {
                    NEWSBLUR.log(["Navigating to url", url]);
                    NEWSBLUR.router.navigate(url);
                }
            }

            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading(options);
            } else {
                NEWSBLUR.app.story_titles.show_loading(options);
            }
            NEWSBLUR.app.taskbar_info.hide_stories_error();

            this.model.fetch_trending_stories(this.active_feed, 1,
                { 'trending_type': trending_type },
                _.bind(this.post_open_trending_stories, this),
                NEWSBLUR.app.taskbar_info.show_stories_error, true);
        },

        post_open_trending_stories: function (data, first_load) {
            if (!data) {
                return NEWSBLUR.app.taskbar_info.show_stories_error(data);
            }

            if (this.active_feed && _.isString(this.active_feed) &&
                this.active_feed.indexOf('trending:') != -1) {
                this.flags['opening_feed'] = false;
                NEWSBLUR.app.story_titles_header.show_feed_hidden_story_title_indicator(first_load);
                this.flags['story_titles_loaded'] = true;
                if (this.counts['find_next_unread_on_page_of_feed_stories_load']) {
                    this.show_next_unread_story(true);
                } else if (this.counts['find_last_unread_on_page_of_feed_stories_load']) {
                    this.show_last_unread_story(true);
                } else if (this.counts['select_story_in_feed'] ||
                    this.flags['select_story_in_feed']) {
                    this.select_story_in_feed();
                }
                if (first_load) {
                    this.find_story_with_action_preference_on_open_feed();
                    this.position_mouse_indicator();
                }
                NEWSBLUR.app.taskbar_info.hide_stories_progress_bar();
                if (NEWSBLUR.Globals.is_anonymous) {
                    this.show_tryout_signup_button();
                }
            }
        },

        // ==========================
        // = Timeless Reads Feature =
        // ==========================

        is_timeless_feed: function (feed_id) {
            var id = feed_id || this.active_feed;
            return _.isString(id) && (id === 'trending:timeless_reads' || _.string.startsWith(id, 'timeless:'));
        },

        // reader.js: Timeless Reads keeps its own mark-read-on-scroll preference (defaulting to
        // Leave unread) so scrolling essays never alters or inherits the global site setting.
        mark_read_on_scroll_preference_key: function (feed_id) {
            return this.is_timeless_feed(feed_id)
                ? 'timeless_mark_read_on_scroll_titles'
                : 'mark_read_on_scroll_titles';
        },

        is_mark_read_on_scroll_titles: function (feed_id) {
            return !!NEWSBLUR.assets.preference(this.mark_read_on_scroll_preference_key(feed_id));
        },

        open_timeless_stories: function (options) {
            options = options || {};
            var prev = this.timeless_state || {};
            var theme = !_.isUndefined(options.theme) ? this._normalize_timeless_slug(options.theme) : '';
            var sort = !_.isUndefined(options.sort) ? options.sort : (prev.sort || (NEWSBLUR.Globals.is_archive ? 'for_you' : 'top'));
            var reading_time = !_.isUndefined(options.reading_time) ? options.reading_time : (prev.reading_time || 'all');
            var query = !_.isUndefined(options.query) ? options.query : (options.search || '');
            var tags = !_.isUndefined(options.tags) ? options.tags : [];

            var theme_label = theme ? (this._timeless_theme_name(theme) || options.theme_name || '') : '';
            var folder_title = theme_label ? (gettext('Timeless Reads') + ' · ' + theme_label) : gettext('Timeless Reads');

            this.reset_feed(options, { entering_river: true });
            this.hide_splash_page();

            this.timeless_state = {
                theme: theme,
                theme_name: theme_label,
                sort: sort,
                reading_time: reading_time,
                query: query,
                tags: tags
            };
            this.active_feed = theme ? ('timeless:' + theme) : 'trending:timeless_reads';
            this._sync_timeless_view_settings();
            this.active_folder = new Backbone.Model({
                id: this.active_feed,
                folder_title: folder_title,
                fake: true,
                show_options: true
            });

            if (!(options.feed && options.feed.is_search && options.feed.is_search())) {
                if (theme) {
                    $('.NB-timeless-theme-row[data-slug="' + theme + '"]').addClass('NB-selected');
                } else {
                    this.$s.$river_timeless_reads_header.addClass('NB-selected');
                }
            }

            this.iframe_scroll = null;
            this.flags['opening_feed'] = true;
            this.$s.$layout.addClass('NB-view-river');
            this.$s.$layout.addClass('NB-view-timeless');
            this.flags.river_view = true;
            this.flags.timeless_view = true;
            this.flags.trending_view = false;
            this.flags.search = query || '';
            this.flags.searching = !!query;
            if (options.story_id) {
                this.flags['select_story_in_feed'] = options.story_id;
            }

            $('.task_view_page', this.$s.$taskbar).addClass('NB-disabled');
            var explicit_view_setting = this.model.view_setting(this.active_feed, 'view');
            if (!explicit_view_setting || explicit_view_setting == 'page') {
                explicit_view_setting = 'feed';
            }
            this.set_correct_story_view_for_feed(this.active_feed, explicit_view_setting);
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.setup_mousemove_on_views();
            this.make_feed_title_in_stories();
            var $header_search = NEWSBLUR.app.story_titles_header &&
                NEWSBLUR.app.story_titles_header.$('.NB-story-title-search-input');
            if ($header_search && $header_search.length) {
                $header_search.val(query || '');
            }
            this.$s.$story_titles_header.toggleClass('NB-searching', !!query);
            NEWSBLUR.app.feed_list.scroll_to_show_selected_folder();

            if (!options.silent) {
                var url = theme ? ('timeless/' + theme) : 'timeless';
                var current_path = (window.location.pathname || '').replace(/^\/+|\/+$/g, '');
                if (current_path !== url) {
                    NEWSBLUR.router.navigate(url);
                }
            }

            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading(options);
            } else {
                NEWSBLUR.app.story_titles.show_loading(options);
            }
            NEWSBLUR.app.taskbar_info.hide_stories_error();

            this.counts['page'] = 1;
            this.model.fetch_timeless_stories(
                this.active_feed,
                1,
                this.timeless_state,
                _.bind(this.post_open_timeless_stories, this),
                _.bind(this._handle_timeless_stories_error, this),
                true
            );
        },

        _timeless_taxonomy_map: function () {
            return {
                'ai': gettext('AI & Machine Learning'),
                'computing': gettext('Computing & Software'),
                'internet': gettext('Internet & Digital Culture'),
                'philosophy': gettext('Philosophy & Ideas'),
                'psychology': gettext('Psychology & Mind'),
                'life': gettext('Life & Relationships'),
                'religion': gettext('Religion & Spirituality'),
                'society': gettext('Society & Institutions'),
                'politics': gettext('Politics & Law'),
                'economics': gettext('Economics & Finance'),
                'education': gettext('Education & Learning'),
                'business': gettext('Business & Startups'),
                'math': gettext('Math & Physics'),
                'space': gettext('Space & Astronomy'),
                'biology': gettext('Biology & Nature'),
                'climate': gettext('Climate & Energy'),
                'health': gettext('Health & Medicine'),
                'engineering': gettext('Engineering & Hardware'),
                'food': gettext('Food & Travel'),
                'cities': gettext('Cities & Architecture'),
                'design': gettext('Design & Craft'),
                'arts': gettext('Arts, Film & Music'),
                'games': gettext('Games & Sports'),
                'writing': gettext('Writing & Literature'),
                'history': gettext('History & Biography'),
                'deep-dives': gettext('Deep Dives'),
                'personal-essays': gettext('Personal Essays'),
                'short-reads': gettext('Short Reads')
            };
        },

        // reader.js: Whitelist Timeless route slugs against the known taxonomy so untrusted
        // /timeless/<slug> URLs can never reach jQuery selectors or HTML templates.
        _normalize_timeless_slug: function (slug) {
            if (!slug || typeof slug !== 'string') return '';
            var cleaned = $.trim(slug).toLowerCase();
            var taxonomy = this._timeless_taxonomy_map();
            if (_.has(taxonomy, cleaned)) return cleaned;
            var data = NEWSBLUR.assets && (NEWSBLUR.assets.timeless_themes_data || (NEWSBLUR.assets.timeless_meta && NEWSBLUR.assets.timeless_meta.themes));
            if (data) {
                var all = (data.themes || []).concat(data.formats || []);
                var match = _.find(all, function (item) { return item.slug === cleaned; });
                if (match && /^[a-z0-9-]+$/.test(match.slug)) return match.slug;
            }
            return '';
        },

        _timeless_theme_name: function (slug) {
            var safe_slug = this._normalize_timeless_slug(slug);
            if (!safe_slug) return '';
            // reader.js: Prefer localized gettext taxonomy labels over raw English API names.
            var taxonomy = this._timeless_taxonomy_map();
            if (taxonomy[safe_slug]) return taxonomy[safe_slug];
            var data = NEWSBLUR.assets && (NEWSBLUR.assets.timeless_themes_data || (NEWSBLUR.assets.timeless_meta && NEWSBLUR.assets.timeless_meta.themes));
            if (data) {
                var all = (data.themes || []).concat(data.formats || []);
                var match = _.find(all, function (item) { return item.slug === safe_slug; });
                if (match && match.name) return match.name;
            }
            return '';
        },

        // reader.js: Keep the active Timeless feed's in-memory read_filter view setting aligned with
        // timeless_state.sort so FeedOptionsPopover and StoryTitlesHeader stay accurate without extra saves.
        _sync_timeless_view_settings: function () {
            if (!this.is_timeless_feed() || !this.timeless_state) return;
            var feed_key = this.active_feed + '';
            var desired_read_filter = this.timeless_state.sort === 'unread' ? 'unread' : 'all';
            var current_settings = _.clone(NEWSBLUR.Preferences.view_settings[feed_key]) || {};
            if (_.isString(current_settings)) {
                current_settings = { 'v': current_settings };
            }
            if (current_settings['r'] !== desired_read_filter) {
                current_settings['r'] = desired_read_filter;
                NEWSBLUR.Preferences.view_settings[feed_key] = current_settings;
            }
        },

        update_timeless_filter: function (patch) {
            if (!this.is_timeless_feed()) return;
            patch = patch || {};
            this.timeless_state = _.extend({}, this.timeless_state, patch);
            if ('sort' in patch) {
                this._sync_timeless_view_settings();
            }
            if ('query' in patch) {
                var query = this.timeless_state.query || '';
                this.flags.search = query;
                this.flags.searching = !!query;
                var $header_search = NEWSBLUR.app.story_titles_header &&
                    NEWSBLUR.app.story_titles_header.$('.NB-story-title-search-input');
                if ($header_search && $header_search.length && $header_search.val() !== query) {
                    $header_search.val(query);
                }
                this.$s.$story_titles_header.toggleClass('NB-searching', !!query);
            }
            if ('sort' in patch && NEWSBLUR.app.story_titles_header) {
                NEWSBLUR.app.story_titles_header.render();
            }
            this.reload_timeless_stories();
        },

        reload_timeless_stories: function () {
            if (!this.is_timeless_feed()) return;
            // reader.js: Flush active dwell telemetry and clear the outgoing selection before
            // replacing Timeless stories so removed essays stop accumulating dwell and single-story
            // layouts automatically bind to the first replacement essay.
            if (NEWSBLUR.timeless_tracker) {
                NEWSBLUR.timeless_tracker.flush();
            }
            if (this.active_story) {
                this.active_story.set('selected', false);
                this.active_story = null;
            }
            // reader.js: Abort any in-flight feed_page requests before reloading page 1 so stale
            // responses cannot race or clobber filter/sort changes like Shuffle.
            this.model.cancel_story_pages();
            this.flags['opening_feed'] = true;
            this.counts['page'] = 1;
            NEWSBLUR.assets.stories.no_more_stories = false;
            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading();
            } else {
                NEWSBLUR.app.story_titles.show_loading();
            }
            NEWSBLUR.app.taskbar_info.hide_stories_error();
            this.model.fetch_timeless_stories(
                this.active_feed,
                1,
                this.timeless_state,
                _.bind(this.post_open_timeless_stories, this),
                _.bind(this._handle_timeless_stories_error, this),
                true
            );
        },

        _handle_timeless_stories_error: function () {
            // reader.js: Always release opening_feed on failure so pagination is never wedged.
            this.flags['opening_feed'] = false;
            NEWSBLUR.app.taskbar_info.show_stories_error.apply(NEWSBLUR.app.taskbar_info, arguments);
        },

        post_open_timeless_stories: function (data, first_load) {
            if (!data) {
                return this._handle_timeless_stories_error(data);
            }
            if (this.is_timeless_feed()) {
                this.flags['opening_feed'] = false;
                NEWSBLUR.app.story_titles_header.show_feed_hidden_story_title_indicator(first_load);
                this.flags['story_titles_loaded'] = true;
                if (data.themes && NEWSBLUR.app.feed_list) {
                    NEWSBLUR.app.feed_list.make_timeless_themes(data.themes);
                }
                if (this.counts['find_next_unread_on_page_of_feed_stories_load']) {
                    this.show_next_unread_story(true);
                } else if (this.counts['find_last_unread_on_page_of_feed_stories_load']) {
                    this.show_last_unread_story(true);
                } else if (this.counts['select_story_in_feed'] || this.flags['select_story_in_feed']) {
                    this.select_story_in_feed();
                }
                if (first_load) {
                    if (this.active_story && NEWSBLUR.assets.stories &&
                        !NEWSBLUR.assets.stories.get(this.active_story.id)) {
                        if (NEWSBLUR.timeless_tracker) {
                            NEWSBLUR.timeless_tracker.flush();
                        }
                        this.active_story = null;
                    }
                    this.find_story_with_action_preference_on_open_feed();
                    this.position_mouse_indicator();
                }
                NEWSBLUR.app.taskbar_info.hide_stories_progress_bar();
                if (NEWSBLUR.Globals.is_anonymous) {
                    this.show_tryout_signup_button();
                }
            }
        },

        // ===================
        // = Archive Feature =
        // ===================

        open_archive: function (options) {
            options = options || {};

            // Check if user has archive access (Premium Archive tier)
            if (!NEWSBLUR.Globals.is_archive) {
                this.open_premium_upgrade_modal({ highlight_feature: 'ask-ai' });
                return;
            }

            // Already in archive view, no need to reset
            if (this.flags['archive_view'] && this.archive_view) {
                return;
            }

            this.reset_feed(options);
            this.hide_splash_page();

            this.active_feed = 'archive';
            this.active_folder = new Backbone.Model({
                id: 'archive',
                folder_title: "Archive",
                fake: true,
                show_options: false
            });

            this.flags['archive_view'] = true;
            this.flags['river_view'] = true;  // Needed for fake folder header rendering

            this.$s.$archive_header.addClass('NB-selected');
            this.$s.$layout.addClass('NB-view-river');
            this.$s.$layout.addClass('NB-archive-active');

            // Create and append archive view to content pane
            this.archive_view = new NEWSBLUR.Views.ArchiveView();
            this.$s.$content_pane.append(this.archive_view.$el);

            // Update URL
            NEWSBLUR.router.navigate('/archive');

            this.make_feed_title_in_stories();

            // Hide story titles pane and taskbars to give archive view full width
            // Must be after make_feed_title_in_stories which may affect layout
            // reader.js: layout_edge maps the side-by-side titles pane to the east pane in RTL.
            var story_anchor = NEWSBLUR.utils.layout_edge(this.model.preference('story_pane_anchor'));
            if (this.layout.contentLayout) {
                this.layout.contentLayout.hide(story_anchor, true);
            }
            if (this.layout.rightLayout) {
                this.layout.rightLayout.hide('north', true);
                this.layout.rightLayout.hide('south', true);
                this.layout.rightLayout.resizeAll();
            }
        },

        // ==================
        // = Add Site View  =
        // ==================

        open_add_site: function (options) {
            options = options || {};

            // Already in add site view — handle navigation between sub-states
            if (this.flags['add_site_view'] && this.add_site_view) {
                if (options.tab || options.router) {
                    // reader.js: text handed over by the add-feed popover (reader_add_feed.js) goes along too,
                    // so the open view runs that search instead of only switching tabs.
                    this.add_site_view.navigate_to_state(options.tab, options.category, options.subcategory, {
                        search_id: options.search_id,
                        scroll_top: options.scroll_top,
                        initial_query: options.initial_query,
                        shared_prompt: options.shared_prompt,
                        initial_url: options.initial_url
                    });
                }
                return;
            }

            this.reset_feed(options);
            this.hide_splash_page();

            this.active_feed = 'add-site';
            this.active_folder = new Backbone.Model({
                id: 'add-site',
                folder_title: "Add + Discover Sites",
                fake: true,
                show_options: false
            });

            this.flags['add_site_view'] = true;
            this.flags['river_view'] = true;  // Needed for fake folder header rendering

            this.$s.$add_site_header.addClass('NB-selected');
            this.$s.$layout.addClass('NB-view-river');
            this.$s.$layout.addClass('NB-add-site-active');

            // Create and append add site view to content pane
            this.add_site_view = new NEWSBLUR.Views.AddSiteView({
                initial_tab: options.tab,
                initial_category: options.category,
                initial_subcategory: options.subcategory,
                initial_url: options.initial_url,
                initial_query: options.initial_query,
                shared_prompt: options.shared_prompt,
                initial_search_id: options.search_id,
                initial_scroll_top: options.scroll_top
            });
            this.$s.$content_pane.append(this.add_site_view.$el);

            // Update URL (skip if navigated here via URL/back button — URL is already correct)
            if (!options.router && options.tab === 'describe') {
                this.add_site_view.update_url();
            } else if (!options.router) {
                var slugify = function (s) {
                    return s.replace(/[^a-zA-Z0-9\s-]/g, '').replace(/\s+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '').toLowerCase();
                };
                var add_url_parts = ['add'];
                if (options.tab) add_url_parts.push(slugify(options.tab));
                if (options.category) add_url_parts.push(slugify(options.category));
                if (options.subcategory) add_url_parts.push(slugify(options.subcategory));
                NEWSBLUR.router.navigate('/' + add_url_parts.join('/'));
            }

            try {
                this.make_feed_title_in_stories();
            } catch (e) {
                // Ignore errors for fake folders like add-site
            }

            // Ensure intelligence slider shows correct selection
            this.load_intelligence_slider();

            // Hide story titles pane and taskbars instantly to give add site view full width
            // Must be after make_feed_title_in_stories which may affect layout
            // reader.js: layout_edge maps the side-by-side titles pane to the east pane in RTL.
            var story_anchor = NEWSBLUR.utils.layout_edge(this.model.preference('story_pane_anchor'));
            if (this.layout.contentLayout) {
                this.layout.contentLayout.hide(story_anchor, true);
            }
            if (this.layout.rightLayout) {
                this.layout.rightLayout.hide('north', true);
                this.layout.rightLayout.hide('south', true);
                this.layout.rightLayout.resizeAll();
            }
        },

        // ==================
        // = Social Stories =
        // ==================

        open_social_stories: function (feed_id, options) {
            // NEWSBLUR.log(["open_social_stories", feed_id, options]);
            options = options || {};
            if (_.isNumber(feed_id)) feed_id = "social:" + feed_id;

            var feed = this.model.get_feed(feed_id);
            var $story_titles = this.$s.$story_titles;
            var $social_feed = this.find_social_feed_with_feed_id(feed_id);

            if (!feed && !options.try_feed) {
                // Setup tryfeed views first, then come back here.
                var socialsub = this.model.add_social_feed({
                    id: feed_id,
                    user_id: parseInt(feed_id.replace('social:', ''), 10)
                });
                return this.load_social_feed_in_tryfeed_view(socialsub, options);
            }

            this.reset_feed(options);
            this.hide_splash_page();

            this.active_feed = feed.id;
            this.next_feed = feed.id;
            this.flags.river_view = false;
            this.flags.social_view = true;
            if (options.story_id) {
                this.flags['select_story_in_feed'] = options.story_id;
            }

            this.iframe_scroll = null;
            this.flags['opening_feed'] = true;
            if (options.feed) {
                options.feed.set('selected', true, options);
            } else {
                feed.set('selected', true, options);
            }
            this.set_correct_story_view_for_feed(this.active_feed);
            this.make_feed_title_in_stories();
            this.$s.$layout.addClass('NB-view-river');

            // TODO: Only make feed the default for blurblogs, not overriding an explicit pref.
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.setup_mousemove_on_views();

            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading(options);
            } else {
                NEWSBLUR.app.story_titles.show_loading(options);
            }
            NEWSBLUR.app.taskbar_info.hide_stories_error();
            NEWSBLUR.app.taskbar_info.show_stories_progress_bar();

            if (options.dashboard_transfer) {
                NEWSBLUR.assets.stories.reset(options.dashboard_transfer.map(function (story) {
                    return _.extend(story.toJSON(), { loaded_read_context: NEWSBLUR.assets.story_read_context(story) });
                }));
                if (this.counts['select_story_in_feed'] || this.flags['select_story_in_feed']) {
                    this.select_story_in_feed();
                }
                this.model.fetch_social_stories(this.active_feed, 1,
                    _.bind(this.post_open_social_stories, this), NEWSBLUR.app.taskbar_info.show_stories_error, false);
            } else {
                this.model.fetch_social_stories(this.active_feed, 1,
                    _.bind(this.post_open_social_stories, this), NEWSBLUR.app.taskbar_info.show_stories_error, true);
            }

            if (this.story_view == 'page') {
                _.delay(_.bind(function () {
                    if (!options.delay || feed.id == this.next_feed) {
                        NEWSBLUR.app.original_tab_view.load_feed_iframe();
                    }
                }, this), options.delay || 0);
            } else {
                this.flags['iframe_prevented_from_loading'] = true;
            }

            if (!options.silent && feed.get('feed_title')) {
                var slug = _.string.words(_.string.clean(feed.get('feed_title').replace(/[^a-z0-9\. ]/ig, ''))).join('-').toLowerCase();
                var url = "social/" + feed.get('user_id') + "/" + slug;
                if (!_.string.include(window.location.pathname, url)) {
                    var params = {};
                    if (_.string.include(window.location.pathname, "social/" + feed.get('user_id'))) {
                        params['replace'] = true;
                    }
                    NEWSBLUR.log(["Navigating to social", url, window.location.pathname]);
                    NEWSBLUR.router.navigate(url, params);
                }
            } else if (!feed.get('feed_title')) {
                NEWSBLUR.log(["No feed title on social", feed]);
                NEWSBLUR.router.navigate('');
            }
        },

        post_open_social_stories: function (data, first_load) {
            // NEWSBLUR.log(['post_open_river_stories', data, this.active_feed, this.flags['select_story_in_feed']]);
            if (!data) {
                return NEWSBLUR.app.taskbar_info.show_stories_error(data);
            }

            if (this.active_feed && NEWSBLUR.utils.is_feed_social(this.active_feed)) {
                this.flags['opening_feed'] = false;
                // this.show_story_titles_above_intelligence_level({'animate': false});
                NEWSBLUR.app.story_titles_header.show_feed_hidden_story_title_indicator(first_load);
                this.flags['story_titles_loaded'] = true;
                if (this.counts['select_story_in_feed'] || this.flags['select_story_in_feed']) {
                    this.select_story_in_feed();
                } else if (this.counts['find_next_unread_on_page_of_feed_stories_load']) {
                    this.show_next_unread_story(true);
                } else if (this.counts['find_last_unread_on_page_of_feed_stories_load']) {
                    this.show_last_unread_story(true);
                }
                if (first_load) {
                    NEWSBLUR.app.taskbar_info.hide_stories_progress_bar();
                    this.find_story_with_action_preference_on_open_feed();
                    this.position_mouse_indicator();
                }
                NEWSBLUR.app.taskbar_info.hide_stories_progress_bar();
                if (NEWSBLUR.Globals.is_anonymous) {
                    this.show_tryout_signup_button();
                } else if (this.flags['showing_social_feed_in_tryfeed_view']) {
                    this.show_tryfeed_follow_button();
                    this.correct_tryfeed_title();
                }
            }
        },

        find_social_feed_with_feed_id: function (feed_id) {
            if (_.contains(this.cache.$feed_in_social_feed_list, feed_id)) {
                return this.cache.$feed_in_social_feed_list[feed_id];
            }

            var $social_feeds = this.$s.$social_feeds;
            var $feeds = $([]);

            $('.feed', $social_feeds).each(function () {
                if ($(this).data('id') == feed_id) {
                    $feeds.push($(this).get(0));
                }
            });

            this.cache.$feed_in_social_feed_list[feed_id] = $feeds;

            return $feeds;
        },

        // ==========================
        // = Story Pane - All Views =
        // ==========================

        switch_to_correct_view: function (options) {
            options = options || {};
            // NEWSBLUR.log(['Found story', this.story_view, options.found_story_in_page, this.flags['page_view_showing_feed_view'], this.flags['feed_view_showing_story_view']]);

            if (options.story_not_found) {
                // Story not found, show in feed view with link to page view
                if (this.story_view == 'page' && !this.flags['page_view_showing_feed_view']) {
                    // NEWSBLUR.log(['turn on feed view', this.flags['page_view_showing_feed_view'], this.flags['feed_view_showing_story_view']]);
                    this.flags['page_view_showing_feed_view'] = true;
                    this.flags['feed_view_showing_story_view'] = false;
                    this.flags['temporary_story_view'] = false;
                    this.switch_taskbar_view('feed', { skip_save_type: 'page', slide: options.slide });
                    NEWSBLUR.app.story_list.show_stories_preference_in_feed_view();
                }
            } else if (_.contains(['list', 'grid', 'magazine'],
                NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')) &&
                (this.story_view == 'page' || this.story_view == 'story')) {
                this.switch_taskbar_view('feed', { skip_save_type: 'layout', slide: options.slide });
            } else if (this.story_view == 'page' && this.flags['page_view_showing_feed_view']) {
                // NEWSBLUR.log(['turn off feed view', this.flags['page_view_showing_feed_view'], this.flags['feed_view_showing_story_view']]);
                this.flags['page_view_showing_feed_view'] = false;
                this.flags['feed_view_showing_story_view'] = false;
                this.flags['temporary_story_view'] = false;
                this.switch_taskbar_view('page', { slide: options.slide });
            } else if (this.flags['feed_view_showing_story_view']) {
                // NEWSBLUR.log(['turn off story view', this.flags['page_view_showing_feed_view'], this.flags['feed_view_showing_story_view']]);
                this.flags['page_view_showing_feed_view'] = false;
                this.flags['feed_view_showing_story_view'] = false;
                this.flags['temporary_story_view'] = false;
                this.switch_taskbar_view(this.story_view, { skip_save_type: true, slide: options.slide });
            } else if (this.flags['temporary_story_view']) {
                // NEWSBLUR.log(['turn off story view', this.flags['page_view_showing_feed_view'], this.flags['feed_view_showing_story_view']]);
                this.flags['page_view_showing_feed_view'] = false;
                this.flags['feed_view_showing_story_view'] = false;
                this.flags['temporary_story_view'] = false;
                this.switch_taskbar_view(this.story_view, { skip_save_type: true, slide: options.slide });
            }
        },

        mark_active_story_read: function () {
            if (!this.active_story) return;
            var story_id = this.active_story.id;
            var story = this.model.get_story(story_id);
            if (this.active_story && !this.active_story.get('read_status')) {
                NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
                // Track story read for growth prompts
                if (NEWSBLUR.growth_prompts) {
                    NEWSBLUR.growth_prompts.increment_stories_read();
                }
            } else if (this.active_story && this.active_story.get('read_status')) {
                NEWSBLUR.assets.stories.mark_unread(story);
                if (NEWSBLUR.ReaderToast) {
                    NEWSBLUR.ReaderToast.show({
                        title: gettext('Unread'),
                        style: 'info',
                        accent_color: NEWSBLUR.ReaderToast.feed_accent_color(story),
                        auto_dismiss_ms: 1500
                    });
                }
            }
        },

        should_confirm_mark_read: function (type, feed_ids) {
            // views/mobile_layout_view.js mark_list_read: a choice from the phone's mark read
            // menu is already confirmed.
            if (this.flags['mark_read_confirmed']) return false;
            // reader.js: a mark that reaches teammates asks its own question in mark_feeds_as_read
            // (team_mark_read_question), whatever this preference says, so it is asked once.
            if (feed_ids && this.team_mark_read_question(feed_ids)) return false;
            var pref = NEWSBLUR.assets.preference('mark_read_river_confirm');
            // Backward compat with old boolean values
            if (pref === true) pref = 'folders_only';
            else if (pref === false) pref = 'never';

            if (pref === 'never') return false;
            if (pref === 'feeds_folders') return true;
            if (pref === 'folders_only') return type === 'folder';
            return false;
        },

        show_mark_read_confirm: function ($container, callback, options) {
            options = options || {};
            if (typeof options === 'string') options = { message: options };

            var message;
            if (options.message) {
                message = options.message;
            } else if (options.days) {
                message = interpolate(ngettext("Mark older than %(count)s day as read?", "Mark older than %(count)s days as read?", options.days), {count: options.days}, true);
            } else {
                message = gettext('Mark all as read?');
            }

            // reader.js: a phone hides the feed bar this confirms in, so it asks in a bottom sheet
            // (views/mobile_confirm_popover.js) instead of marking read unasked.
            if (NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.is_active()) {
                NEWSBLUR.MobileConfirmPopover.create({
                    message: message,
                    confirm_label: gettext('Mark as read'),
                    on_confirm: callback
                });
                return;
            }

            if (!$container || !$container.length) {
                // reader.js: a mark that reaches teammates is never sent unasked. With no feed bar to ask in, as
                // from the feed list's menu, it asks beside the row it was started from
                // (views/team_mark_read_popover.js).
                if (options.team) {
                    NEWSBLUR.TeamMarkReadPopover.create({
                        anchor: options.anchor || this.$s.$feed_list,
                        message: message,
                        on_confirm: callback
                    });
                    return;
                }
                callback();
                return;
            }

            // Remove any existing confirmation
            this.dismiss_mark_read_confirm();

            var $buttons = $container.children();
            $buttons.hide();

            var $confirm = $.make('div', { className: 'NB-feedbar-mark-feed-read-confirm' + (options.team ? ' NB-team-markread-confirm' : '') }, [
                $.make('span', { className: 'NB-confirm-text' }, options.team ? [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                    $.make('span').text(message)
                ] : message),
                $.make('span', { className: 'NB-confirm-yes', role: 'button' }, [
                    gettext('Yes'),
                    $.make('span', { className: 'NB-confirm-shortcut' }, '\u21A9')
                ]),
                $.make('span', { className: 'NB-confirm-no', role: 'button' }, [
                    gettext('No'),
                    $.make('span', { className: 'NB-confirm-shortcut' }, 'esc')
                ])
            ]);

            $container.append($confirm);
            $confirm.css('display', 'flex');
            // reader.js: the team's question is longer, so the feed bar's other controls step aside while it asks.
            if (options.team) $container.closest('.NB-story-titles-header').addClass('NB-team-markread-asking');

            this._mark_read_confirm_active = true;

            var self = this;
            var cleanup = function () {
                $(document).off('keydown.mark_read_confirm');
                $confirm.remove();
                $buttons.show();
                $('.NB-story-titles-header').removeClass('NB-team-markread-asking');
                self._mark_read_confirm_active = false;
            };

            $confirm.find('.NB-confirm-yes').on('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                cleanup();
                callback();
            });

            $confirm.find('.NB-confirm-no').on('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                cleanup();
            });

            $(document).on('keydown.mark_read_confirm', function (e) {
                if (e.keyCode === 13) {
                    e.preventDefault();
                    cleanup();
                    callback();
                } else if (e.keyCode === 27) {
                    e.preventDefault();
                    cleanup();
                }
            });
        },

        dismiss_mark_read_confirm: function () {
            if (this._mark_read_confirm_active) {
                $(document).off('keydown.mark_read_confirm');
                var $confirm = $('.NB-feedbar-mark-feed-read-confirm');
                if ($confirm.length) {
                    $confirm.siblings().show();
                    $confirm.remove();
                }
                $('.NB-story-titles-header').removeClass('NB-team-markread-asking');
                this._mark_read_confirm_active = false;
            }
        },

        // reader.js: Synthetic curated views (Timeless Reads, Trending, Saved, Read, Global/All Shared)
        // have no subscribable folder/feed bulk mark-read action.
        is_non_markable_view: function () {
            return !!(
                this.flags['timeless_view'] ||
                this.flags['trending_view'] ||
                this.flags['starred_view'] ||
                this.flags['briefing_view'] ||
                this.flags['briefing_admin_view'] ||
                this.flags['archive_view'] ||
                this.flags['add_site_view'] ||
                _.contains(['read', 'river:blurblogs', 'river:global'], this.active_feed) ||
                (this.active_folder && _.isFunction(this.active_folder.get) && this.active_folder.get('fake'))
            );
        },

        maybe_mark_all_as_read: function () {
            var self = this;
            if (this.is_non_markable_view()) {
                return;
            }

            var is_folder = this.flags.river_view && !this.flags.social_view;
            var type = is_folder ? 'folder' : 'feed';
            var feed_ids = !is_folder ? [this.active_feed] :
                (this.active_folder && this.active_folder.feed_ids_in_folder ? this.active_folder.feed_ids_in_folder() : []);
            var $container = $('.NB-feedbar-mark-feed-read-container:visible').first();

            if (this.should_confirm_mark_read(type, feed_ids)) {
                this.show_mark_read_confirm($container, function () {
                    if (is_folder) {
                        self.mark_folder_as_read();
                    } else {
                        self.mark_feed_as_read();
                    }
                });
            } else if (is_folder) {
                this.mark_folder_as_read(null, null, null, { $container: $container });
            } else {
                this.mark_feed_as_read(null, null, null, { $container: $container });
            }
        },

        // reader.js: ask_options are where a mark that reaches teammates asks first (mark_feeds_as_read): $container
        // is the feed bar's mark read controls it was started from, anchor the feed list row when it was started from
        // the feed list, and on_sent runs once the mark is sent, after the question when there is one.
        mark_feed_as_read: function (feed_id, days_back, direction, ask_options) {
            feed_id = feed_id || this.active_feed;
            ask_options = ask_options || {};
            var feed = this.model.get_feed(feed_id);

            this.mark_feeds_as_read([feed_id], days_back, direction, _.extend({}, ask_options, {
                title: ask_options.title || (feed && NEWSBLUR.text_utils.decode_entities(feed.get('feed_title'))),
                on_sent: _.bind(function () {
                    if (ask_options.on_sent) ask_options.on_sent();
                    if (!direction && NEWSBLUR.assets.preference('markread_nextfeed') == 'nextfeed' &&
                        NEWSBLUR.reader.active_feed == feed_id) {
                        this.show_next_feed(1);
                    }
                }, this)
            }));
        },

        mark_folder_as_read: function (folder, days_back, direction, ask_options) {
            var self = this;
            var folder = folder || this.active_folder;
            if (!folder || typeof folder.feed_ids_in_folder !== 'function') {
                return;
            }
            var feeds = folder.feed_ids_in_folder({ unreads_only: true });
            ask_options = ask_options || {};

            // reader.js: a mark that reaches teammates asks its own question, so this one is left to it.
            if (direction && !this.team_mark_read_question(feeds)) {
                var order = NEWSBLUR.assets.view_setting(this.active_feed, 'order');
                if ((direction == "newer" && order == "oldest") || (direction == "older" && order == "newest")) {
                    var unread_counts = folder.unread_counts && folder.unread_counts() || folder.folders.unread_counts();
                    var total = unread_counts['nt'] + unread_counts['ps'];
                    if (total > 100) {
                        var $container = $('.NB-feedbar-mark-feed-read-container:visible').first();
                        this.show_mark_read_confirm($container, function () {
                            self.mark_feeds_as_read(feeds, days_back, direction);
                        }, interpolate(ngettext("Mark %(count)s story as read?", "Mark %(count)s stories as read?", total), {count: Inflector.commas(total)}, true));
                        return;
                    }
                }
            }

            this.mark_feeds_as_read(feeds, days_back, direction, _.extend({}, ask_options, {
                title: ask_options.title || folder.get('folder_title') || this.feed_title(),
                on_sent: _.bind(function () {
                    if (ask_options.on_sent) ask_options.on_sent();
                    if (!direction && NEWSBLUR.assets.preference('markread_nextfeed') == 'nextfeed' &&
                        NEWSBLUR.reader.active_folder == folder) {
                        this.show_next_feed(1);
                    }
                }, this)
            }));
        },

        mark_feeds_as_read: function (feeds, days_back, direction, ask_options) {
            ask_options = ask_options || {};
            var options = {};
            var order = NEWSBLUR.assets.view_setting(this.active_feed, 'order');
            var stories_not_visible = true;
            var cutoff_timestamp = parseInt(NEWSBLUR.utils.days_back_to_timestamp(days_back) || 0, 10);
            if (!days_back) cutoff_timestamp = this.open_list_cutoff(feeds) || cutoff_timestamp;

            if ((order == 'newest' && direction == 'newer') || (order == 'oldest' && direction == 'older')) {
                var stories = this.model.stories.select(function (story) {
                    return direction == 'newer' ? story.get('story_timestamp') >= cutoff_timestamp :
                        story.get('story_timestamp') <= cutoff_timestamp;
                });
                feeds = _.unique(_.map(stories, function (story) { return story.get('story_feed_id'); }));
            }

            if (this.active_feed == 'river:infrequent') options.infrequent = NEWSBLUR.assets.preference('infrequent_stories_per_month');

            var question = this.team_mark_read_question(feeds, days_back || direction ? null : ask_options.title);
            var send = _.bind(function () {
                this.model.mark_feed_as_read(feeds, cutoff_timestamp, direction, options,
                    _.bind(function (data) {
                        if (feeds.length == 1) {
                            this.feed_unread_count(feeds[0]);
                        } else if (!this.socket || !this.socket || !this.socket.connected) {
                            this.force_feeds_refresh(null, false, feeds);
                        }
                        if (question) {
                            this.show_team_mark_notice(data, {
                                kind: 'read',
                                scope: days_back || direction ? 'some' : 'all',
                                title: ask_options.title,
                                reach: question.teammates
                            });
                        }
                    }, this));
                if (ask_options.on_sent) ask_options.on_sent();
            }, this);

            // reader.js: a mark that reaches teammates asks first, saying how many, even when the reader's own
            // question is turned off, since it marks their stories too (common/team_read_status.js mark_question).
            if (question) {
                this.show_mark_read_confirm(ask_options.$container, send, {
                    message: question.text,
                    team: true,
                    anchor: ask_options.anchor
                });
                return;
            }
            send();
        },

        // reader.js: what a mark of every story of these sites marks up to, from the open list: stories newer than
        // what the list has shown arrived since and stay unread. Only when every site marked is one of the open
        // list's own (open_list_sites): the list's own Mark as read, or a site or subfolder of it marked from the feed
        // list. A mark of any other site from the feed list takes none, since the open list says nothing of what it
        // showed there. In relevance order the newest story the list's snapshot holds (common/relevance_order.js
        // take_newest), which no loaded page needs to hold, or, when the server never said, the newest story loaded,
        // found by date since the list isn't newest first; Newest first its first story. 0 when the list holds no
        // story: the mark then goes up to now, as one from the feed list does.
        open_list_cutoff: function (feeds) {
            var sites = this.open_list_sites();
            if (!sites || !feeds || !feeds.length) return 0;
            var listed = {};
            _.each(sites, function (feed_id) { listed[String(feed_id)] = true; });
            if (!_.all(feeds, function (feed_id) { return listed[String(feed_id)]; })) return 0;
            var stories = this.model.stories;
            if (stories.relevance) {
                if (stories.relevance.newest) return stories.relevance.newest;
                if (!stories.length) return 0;
                var newest_loaded = stories.max(function (story) { return parseInt(story.get('story_timestamp'), 10); });
                return parseInt(newest_loaded.get('story_timestamp'), 10);
            }
            var order = NEWSBLUR.assets.view_setting(this.active_feed, 'order');
            if (order == 'newest' && stories.length) return stories.first().get('story_timestamp');
            return 0;
        },

        // reader.js: the sites whose stories the open list holds, as its requests name them: a site's own, a folder's
        // with its subfolders', and for All Site Stories and Infrequent every site in the feed list, which the server
        // narrows to the infrequent ones by the same option a mark sends. Null when the open list is of something
        // else (saved, read, shared or trending stories) or nothing is open.
        open_list_sites: function () {
            var feed_id = String(this.active_feed || '');
            if (/^\d+$/.test(feed_id)) return [this.active_feed];
            if (!_.string.startsWith(feed_id, 'river:') || _.contains(['river:global', 'river:blurblogs'], feed_id)) return null;
            if (!this.active_folder || typeof this.active_folder.feed_ids_in_folder !== 'function') return null;
            return this.active_folder.feed_ids_in_folder();
        },

        // ====================
        // = Team read status =
        // ====================

        // reader.js: the open list's feed bar mark read controls, where its marks ask first.
        feedbar_mark_read_container: function () {
            return $('.NB-feedbar-mark-feed-read-container:visible').first();
        },

        // reader.js: what a bulk mark as read of these sites asks first, or null when it reaches no other teammate
        // (common/team_read_status.js). An account on no team has no team_site_readers, so it is always null.
        team_mark_read_question: function (feed_ids, title) {
            if (!this.model.team_folders) return null;
            return NEWSBLUR.team_read_status.mark_question(feed_ids, this.model.team_site_readers, NEWSBLUR.Globals.user_id, title);
        },

        // reader.js: the notice after a bulk mark that reached teammates, with Undo when the server kept an undo
        // record. It stays until it is closed or a newer mark replaces it, through opening other sites, since Undo
        // works for 7 days and a notice that went away on its own could take it before anyone saw it. The team's
        // Activity tab, which everyone on the team has, keeps Undo after it closes.
        show_team_mark_notice: function (response, context) {
            var notice = NEWSBLUR.team_read_status.mark_notice(response, context);
            if (!notice) return;
            clearTimeout(this.team_mark_notice_timer);
            this.team_mark_notice = notice;
            this.draw_team_mark_notice();
        },

        dismiss_team_mark_notice: function () {
            clearTimeout(this.team_mark_notice_timer);
            this.team_mark_notice = null;
            this.draw_team_mark_notice();
        },

        // reader.js: draws the notice where the feed bar's mark read controls are (views/story_titles_header_view.js
        // and views/feed_title_view.js call this after every feed bar they draw), or along the bottom of a phone's
        // screen, which has no feed bar.
        draw_team_mark_notice: function () {
            $('.NB-team-markread-notice').remove();
            $('.NB-story-titles-header').removeClass('NB-team-markread-noticed');
            var notice = this.team_mark_notice;
            if (!notice) return;

            var phone = !!(NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.is_active());
            var $header = $('.right-pane .NB-story-titles-header').first();
            if (!phone && !$header.length) return;

            var state = notice.result ? (notice.result.ok ? 'undone' : 'refused') : 'marked';
            var icons = { marked: 'check', undone: 'undo', refused: 'x' };
            var $pill = $.make('span', { className: 'NB-team-markread-done NB-team-markread-' + state }, _.compact([
                $.make('span', { className: 'NB-team-icon NB-team-icon-' + icons[state], 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-team-markread-text', dir: 'auto' }).text(notice.result ? notice.result.text : notice.text),
                state == 'marked' && (notice.undo_id || notice.undo_relevance) && $.make('button', {
                    type: 'button', className: 'NB-team-markread-undo', disabled: !!notice.undoing
                }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-undo', 'aria-hidden': 'true' }),
                    notice.undoing ? gettext('Undoing...') : gettext('Undo')
                ]),
                state == 'refused' && notice.result.retry && $.make('button', { type: 'button', className: 'NB-team-markread-undo' }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-undo', 'aria-hidden': 'true' }),
                    gettext('Try again')
                ]),
                $.make('button', { type: 'button', className: 'NB-team-markread-dismiss', title: gettext('Close'), 'aria-label': gettext('Close') }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-close', 'aria-hidden': 'true' })
                ])
            ]));
            var $later = state == 'marked' && notice.later && $.make('div', { className: 'NB-team-markread-later' }, _.compact([
                $.make('span').text(notice.later),
                notice.activity_link && $.make('button', { type: 'button', className: 'NB-team-markread-activity' }, gettext('Open Activity'))
            ]));
            var $notice = $.make('div', {
                className: 'NB-team-markread-notice' + (phone ? ' NB-team-markread-toast' : ''),
                role: 'status'
            }, _.compact([$pill, $later]));

            $notice.on('click', '.NB-team-markread-undo', _.bind(function (e) {
                e.preventDefault();
                e.stopPropagation();
                this.undo_team_mark_read();
            }, this));
            $notice.on('click', '.NB-team-markread-dismiss', _.bind(function (e) {
                e.preventDefault();
                e.stopPropagation();
                this.dismiss_team_mark_notice();
            }, this));
            $notice.on('click', '.NB-team-markread-activity', _.bind(function (e) {
                e.preventDefault();
                e.stopPropagation();
                this.open_team_modal({ tab: 'activity' });
            }, this));

            if (phone) {
                $('body').append($notice);
                return;
            }
            // reader.js: in the feed bar's row of controls, in place of its mark read controls, which come back when
            // the notice closes. A list without them, such as Saved Stories, has it at the row's end.
            var $mark_read = $header.find('.NB-feedbar-mark-feed-read-container').first();
            $header.addClass('NB-team-markread-noticed');
            if ($mark_read.length) {
                $mark_read.before($notice);
            } else {
                $header.children().first().prepend($notice);
            }
        },

        // reader.js: Undo from the notice (apps/team/views.py undo_mark_read). Then the counts and the open list are
        // read again, and the notice says what happened, or the server's reason it couldn't.
        undo_team_mark_read: function () {
            var notice = this.team_mark_notice;
            // reader.js: a group of a list in relevance order marked read from its menu that the team kept no undo of
            // is put back by marking the same stories unread (group_mark_notice).
            if (notice && notice.undo_relevance && !notice.result) {
                notice.undo_relevance();
                notice.result = { ok: true, text: gettext('Undone. Those stories are unread again.') };
                this.draw_team_mark_notice();
                this.team_mark_notice_timer = _.delay(_.bind(function () {
                    if (this.team_mark_notice === notice) this.dismiss_team_mark_notice();
                }, this), 8000);
                return;
            }
            var team = this.model.team_root();
            if (!notice || !notice.undo_id || notice.undoing || !team) return;
            notice.undoing = true;
            notice.result = null;
            this.draw_team_mark_notice();

            var answered = _.bind(function (response) {
                if (this.team_mark_notice !== notice) return;
                notice.undoing = false;
                notice.result = NEWSBLUR.team_read_status.undo_result(response, notice.kind);
                this.draw_team_mark_notice();
                if (notice.result.ok) {
                    this.after_team_undo(response);
                    // reader.js: the result needs no answer, so it goes once it has been read.
                    this.team_mark_notice_timer = _.delay(_.bind(function () {
                        if (this.team_mark_notice === notice) this.dismiss_team_mark_notice();
                    }, this), 8000);
                }
            }, this);
            // reader.js: a refusal comes as the server's answer and a request that failed in any way as null, which
            // offers Undo again (assetmodel.js undo_team_mark_read, common/team_read_status.js undo_result).
            this.model.undo_team_mark_read({ team_id: team.team_id, undo_id: notice.undo_id }, answered, answered);
        },

        // reader.js: the open list's sites, the ones its stories come from.
        open_list_feed_ids: function () {
            var feed_ids = !this.flags.river_view ? [this.active_feed] :
                (this.active_folder && this.active_folder.feed_ids_in_folder ? this.active_folder.feed_ids_in_folder() : []);
            return _.compact(_.map(feed_ids, function (feed_id) { return parseInt(feed_id, 10) || null; }));
        },

        // reader.js: Reading together (Step 17 W1–W5): startup, realtime updates, story places, and dashboard card.
        start_team_reading: function () {
            if (!NEWSBLUR.assets.team_root || !NEWSBLUR.assets.team_root()) return;
            if (!this._team_notices_fetched) {
                this._team_notices_fetched = true;
                NEWSBLUR.assets.fetch_team_notices(1, false);
            }
            if (!this._team_presence_timer) {
                this._team_presence_timer = setInterval(_.bind(function () {
                    if (!NEWSBLUR.assets.team_root || !NEWSBLUR.assets.team_root()) return;
                    NEWSBLUR.assets.feeds.trigger('team:presence_changed');
                    if (NEWSBLUR.app.story_titles && NEWSBLUR.app.story_titles.redraw_team_presence_line) {
                        NEWSBLUR.app.story_titles.redraw_team_presence_line(false);
                    }
                }, this), 30000);
            }
            this.mount_team_while_away();
        },

        mount_team_while_away: function () {
            var $center = $('.NB-modules-center');
            if (!$center.length) return;
            if (!NEWSBLUR.assets.team_root || !NEWSBLUR.assets.team_root() || !NEWSBLUR.assets.team_away_since) {
                if (this.team_while_away_view) {
                    this.team_while_away_view.$el.empty();
                }
                return;
            }
            if (!this.team_while_away_view && NEWSBLUR.Views.TeamWhileAwayView) {
                this.team_while_away_view = new NEWSBLUR.Views.TeamWhileAwayView();
                $center.prepend(this.team_while_away_view.$el);
            } else if (this.team_while_away_view && !this.team_while_away_view.el.isConnected) {
                $center.prepend(this.team_while_away_view.$el);
            }
            if (this.team_while_away_view) {
                this.team_while_away_view.refresh();
            }
        },

        loaded_team_story_models: function (story_hash) {
            var lists = [NEWSBLUR.assets.stories].concat(_.flatten(_.map(NEWSBLUR.app.dashboard_rivers || {}, function (side) {
                return side.story_lists ? side.story_lists() : [];
            })));
            var found = [];
            _.each(lists, function (stories) {
                if (!stories || !stories.find) return;
                var model = stories.find(function (s) { return s.get('story_hash') === story_hash; });
                if (model) found.push(model);
            });
            return found;
        },

        heard_team_story: function (message) {
            if (!NEWSBLUR.team_story_state) return;
            var parsed = NEWSBLUR.team_story_state.parse_story_message(message);
            if (!parsed) return;
            _.each(this.loaded_team_story_models(parsed.story_hash), function (model) {
                var current = model.get('team_story') || {};
                var merged = _.extend({}, parsed.team_story || {});
                if (!merged.comment_thread && current.comment_thread) {
                    merged.comment_thread = current.comment_thread;
                    if (current.comment_thread_more) merged.comment_thread_more = true;
                }
                model.set('team_story', _.isEmpty(merged) ? null : merged);
                if (model.story_title_view && model.story_title_view.flash_team_update) {
                    model.story_title_view.flash_team_update();
                }
            });
        },

        heard_team_comment: function (message) {
            if (!NEWSBLUR.team_story_state) return;
            var parsed = NEWSBLUR.team_story_state.parse_comment_message(message);
            if (!parsed) return;
            _.each(this.loaded_team_story_models(parsed.story_hash), function (model) {
                var current = _.clone(model.get('team_story') || {});
                var before_len = (current.comment_thread || []).length;
                current.comment_thread = NEWSBLUR.team_story_state.merge_comment(current.comment_thread || [], parsed.comment);
                if (!current.comments || current.comment_thread.length > before_len) {
                    var active_count = _.filter(current.comment_thread, function (c) { return !c.removed; }).length;
                    current.comments = Math.max(current.comments || 0, active_count);
                }
                model.set('team_story', current);
                if (model.story_title_view && model.story_title_view.flash_team_update) {
                    model.story_title_view.flash_team_update();
                }
            });
        },

        heard_team_notice: function (message) {
            if (!NEWSBLUR.team_story_state) return;
            var notice = NEWSBLUR.team_story_state.parse_notice_message(message);
            if (!notice) return;
            NEWSBLUR.assets.team_notices_unread = (NEWSBLUR.assets.team_notices_unread || 0) + 1;
            NEWSBLUR.assets.feeds.trigger('team:notices_changed');
            if (NEWSBLUR.Views.TeamNoticeToast) {
                NEWSBLUR.Views.TeamNoticeToast.show(notice);
            }
        },

        heard_team_notices_seen: function () {
            NEWSBLUR.assets.team_notices_unread = 0;
            NEWSBLUR.assets.feeds.trigger('team:notices_changed');
        },

        heard_team_presence: function (message) {
            if (!NEWSBLUR.team_story_state) return;
            var parsed = NEWSBLUR.team_story_state.parse_presence_message(message);
            if (!parsed) return;
            NEWSBLUR.assets.team_presence = NEWSBLUR.assets.team_presence || {};
            if (parsed.place === 'none') {
                delete NEWSBLUR.assets.team_presence[String(parsed.user_id)];
            } else {
                NEWSBLUR.assets.team_presence[String(parsed.user_id)] = {
                    place: parsed.place,
                    since: parsed.at
                };
            }
            NEWSBLUR.assets.feeds.trigger('team:presence_changed');
            if (NEWSBLUR.app.story_titles && NEWSBLUR.app.story_titles.redraw_team_presence_line) {
                NEWSBLUR.app.story_titles.redraw_team_presence_line(parsed.place !== 'none');
            }
        },

        heard_team_away: function (message) {
            if (!NEWSBLUR.team_story_state) return;
            var parsed = NEWSBLUR.team_story_state.parse_away_message(message);
            if (!parsed) return;
            NEWSBLUR.assets.team_away_since = parsed.since;
            this.mount_team_while_away();
        },

        // reader.js: live handoff note update or deletion for a team folder (Step 18, W4).
        heard_team_handoff: function (message) {
            if (!NEWSBLUR.team_schedules) return;
            var parsed = NEWSBLUR.team_schedules.parse_handoff_message(message);
            if (!parsed) return;
            NEWSBLUR.assets.team_handoffs = NEWSBLUR.assets.team_handoffs || {};
            var key = String(parsed.folder_id);
            if (parsed.payload.deleted) {
                if (parsed.payload.latest) {
                    NEWSBLUR.assets.team_handoffs[key] = parsed.payload.latest;
                } else {
                    delete NEWSBLUR.assets.team_handoffs[key];
                }
            } else if (parsed.payload.id) {
                NEWSBLUR.assets.team_handoffs[key] = parsed.payload;
            }
            if (NEWSBLUR.app.story_titles && NEWSBLUR.app.story_titles.redraw_team_handoff_slot) {
                NEWSBLUR.app.story_titles.redraw_team_handoff_slot(true);
            }
        },

        // reader.js: open a team folder river by its folder_id (for clicking schedule/handoff/unread notices).
        // Walks match.entry.path one level at a time from NEWSBLUR.assets.folders so a personal folder or
        // sibling subfolder sharing the same leaf name is never opened instead.
        open_team_folder_by_id: function (folder_id) {
            var folders = NEWSBLUR.assets.team_folders || {};
            var match = null;
            _.each(folders, function (entry, flat_path) {
                if (!match && entry && entry.id === folder_id) {
                    match = { entry: entry, flat_path: flat_path };
                }
            });
            if (!match) {
                this.open_team_modal({ tab: 'coverage' });
                return;
            }
            var path = match.entry.path && match.entry.path.length ? match.entry.path : null;
            var folder_model = null;
            if (path && NEWSBLUR.assets.folders) {
                if (NEWSBLUR.assets.folders.folder_at_path) {
                    folder_model = NEWSBLUR.assets.folders.folder_at_path(path);
                } else {
                    var items = NEWSBLUR.assets.folders;
                    _.each(path, function (title) {
                        folder_model = items && items.detect(function (item) {
                            return item.is_folder() && item.get('folder_title') == title;
                        });
                        items = folder_model && folder_model.folders;
                    });
                }
            }
            if (folder_model) {
                this.open_river_stories(null, folder_model);
            } else {
                this.open_team_modal({ tab: 'folders', folder_id: folder_id });
            }
        },

        open_team_place_shell: function (place, feed_id, options) {
            options = options || {};
            this.reset_feed(options, { entering_river: true });
            this.hide_splash_page();
            this.iframe_scroll = null;
            this.active_feed = feed_id;
            this.flags['river_view'] = true;
            this.flags['team_place_view'] = place;
            if (options.tag !== undefined) this.flags['team_board_tag'] = options.tag;
            if (options.folder_id !== undefined) this.flags['team_must_read_folder_id'] = options.folder_id;
            this.$s.$layout.addClass('NB-view-river');
            $('.task_view_page', this.$s.$taskbar).addClass('NB-disabled');
            this.set_correct_story_view_for_feed(this.active_feed, 'feed');
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.setup_mousemove_on_views();
            this.make_feed_title_in_stories();
            NEWSBLUR.assets.feeds.trigger('team:place_changed');
            this.flags['opening_feed'] = true;
            this.flags['story_titles_loaded'] = false;
            NEWSBLUR.app.story_titles.show_loading();
            NEWSBLUR.app.story_list.show_loading();
        },

        // reader.js: "For you" place in the team's feed list band (W2).
        open_team_for_you: function () {
            if (!NEWSBLUR.assets.team_root || !NEWSBLUR.assets.team_root()) return;
            this.open_team_place_shell('foryou', 'team:foryou');
            NEWSBLUR.assets.fetch_team_notices(1, true, _.bind(function (res) {
                if (this.flags['team_place_view'] !== 'foryou') return;
                this.flags['opening_feed'] = false;
                this.flags['story_titles_loaded'] = true;
                NEWSBLUR.app.story_titles.hide_loading();
                NEWSBLUR.app.story_list.hide_loading();
                var $titles = this.$s.$story_titles.empty();
                var notices = (res && res.notices) || [];
                var team = NEWSBLUR.assets.team_root();
                var members = (team && team.members) || [];
                var me = NEWSBLUR.Globals.user_id;
                var former = NEWSBLUR.assets.team_former_readers;
                var rules = NEWSBLUR.team_story_state;
                var now_sec = Math.floor(Date.now() / 1000);

                if (!notices.length) {
                    $titles.append($.make('div', { className: 'NB-team-place-empty' }, [
                        $.make('span', { className: 'NB-team-icon NB-team-icon-foryou', 'aria-hidden': 'true' }),
                        $.make('b', gettext('Nothing for you right now.')),
                        $.make('span', gettext('Stories teammates send or assign to you, and comments that mention you, show up here until you mark them done.'))
                    ]));
                    return;
                }

                var sent = _.filter(notices, function (n) { return (n.kind === 'assigned' || n.kind === 'handed') && !n.done_at; });
                var mentions = _.filter(notices, function (n) { return n.kind === 'mention'; });
                var must_reads = _.filter(notices, function (n) { return n.kind === 'must_read' && !n.acknowledged; });
                var schedule_kinds = ['cover_started', 'cover_ended', 'your_turn', 'handoff', 'escalation', 'unread_folder', 'keyword_alert', 'spike_alert', 'broken_feed'];
                var schedule_notices = _.filter(notices, function (n) { return _.contains(schedule_kinds, n.kind); });

                var render_group = _.bind(function (heading, list) {
                    if (!list.length) return;
                    $titles.append($.make('div', { className: 'NB-team-list-heading' }, [
                        document.createTextNode(heading),
                        $.make('span', String(list.length))
                    ]));
                    _.each(list, _.bind(function (item) {
                        var who = rules.person_name(item.actor_id, members, me, former);
                        var actor = rules.member_of(members, item.actor_id);
                        var when = item.at ? rules.relative_time(now_sec - item.at) : '';
                        var feed = NEWSBLUR.assets.get_feed(item.story_feed_id);
                        var site_title = feed ? NEWSBLUR.text_utils.decode_entities(feed.get('feed_title') || '') : '';
                        var what_text;
                        if (item.kind === 'handed') what_text = gettext('sent you this');
                        else if (item.kind === 'mention') what_text = gettext('mentioned you');
                        else if (item.kind === 'must_read') what_text = gettext('flagged this as must read');
                        else what_text = item.due ?
                            interpolate(gettext('assigned it to you, due %(due)s'), { due: rules.format_due(item.due, rules.local_ymd(), document.documentElement.lang || 'en') }, true) :
                            gettext('assigned it to you');

                        var $done = (item.kind === 'assigned' || item.kind === 'handed') ? $.make('button', {
                            type: 'button',
                            className: 'NB-modal-submit-button NB-modal-submit-grey NB-team-foryou-done'
                        }, gettext('Done')) : null;

                        var $row = $.make('div', {
                            className: 'NB-team-place-item',
                            'data-story-hash': item.story_hash,
                            'data-feed-id': String(item.story_feed_id)
                        }, [
                            $.make('div', { className: 'NB-team-place-item-head' }, _.compact([
                                $.make('img', { src: $.favicon(item.story_feed_id), alt: '' }),
                                site_title && $.make('span', { dir: 'auto' }, site_title),
                                when && $.make('span', { style: 'margin-left: auto' }, when)
                            ])),
                            $.make('div', { className: 'NB-team-place-item-title', dir: 'auto' },
                                NEWSBLUR.text_utils.decode_entities(item.story_title || gettext('Untitled story'))),
                            $.make('div', { className: 'NB-team-place-line NB-team-foryou-line' }, _.compact([
                                $.make('div', { className: 'NB-team-place-line-text' }, _.compact([
                                    actor && NEWSBLUR.Views.Folder.make_face(actor, 'small'),
                                    $.make('b', { dir: 'auto' }, who),
                                    document.createTextNode(' ' + what_text + '.'),
                                    item.text && document.createTextNode(' '),
                                    item.text && $.make('q', { className: 'NB-team-note-quote', dir: 'auto' }, item.text)
                                ])),
                                $done
                            ]))
                        ]);
                        $row.on('click', _.bind(function (e) {
                            if ($(e.target).closest('.NB-team-foryou-done').length) return;
                            this.open_team_story_by_hash(item.story_hash, item.story_feed_id);
                        }, this));
                        if ($done) {
                            $done.on('click', _.bind(function (e) {
                                e.preventDefault();
                                e.stopPropagation();
                                $done.prop('disabled', true);
                                NEWSBLUR.assets.team_story_action('assignment_done', {
                                    story_hash: item.story_hash,
                                    done: 1
                                }, function (ans) {
                                    if (ans && ans.code > 0) $row.remove();
                                    else $done.prop('disabled', false);
                                });
                            }, this));
                        }
                        $titles.append($row);
                    }, this));
                }, this);

                render_group(gettext('Sent and assigned to you'), sent);
                render_group(gettext('Mentions of you'), mentions);
                render_group(gettext('Must read'), must_reads);
                if (schedule_notices.length && (NEWSBLUR.team_schedules || NEWSBLUR.team_alerts)) {
                    $titles.append($.make('div', { className: 'NB-team-list-heading' }, [
                        document.createTextNode(gettext('Schedules and alerts')),
                        $.make('span', String(schedule_notices.length))
                    ]));
                    _.each(schedule_notices, _.bind(function (item) {
                        var copy = (NEWSBLUR.team_alerts && NEWSBLUR.team_alerts.notice_sentence(item)) ||
                            (NEWSBLUR.team_schedules && NEWSBLUR.team_schedules.notice_copy(item, members, document.documentElement.lang || 'en'));
                        if (!copy) return;
                        var when = item.at ? rules.relative_time(now_sec - item.at) : '';
                        var icon_glyph = copy.glyph || 'clock';
                        var $row = $.make('div', { className: 'NB-team-place-item NB-team-schedule-notice-item' }, _.compact([
                            $.make('div', { className: 'NB-team-place-item-head' }, _.compact([
                                $.make('span', { className: 'NB-team-icon NB-team-icon-' + icon_glyph, 'aria-hidden': 'true' }),
                                $.make('span', { dir: 'auto' }, copy.title),
                                when && $.make('span', { style: 'margin-left: auto' }, when)
                            ])),
                            copy.body && $.make('div', { className: 'NB-team-place-item-title', dir: 'auto' }, copy.body)
                        ]));
                        $row.on('click', _.bind(function () {
                            if (item.kind === 'broken_feed') {
                                this.open_team_modal({ tab: 'notifications' });
                            } else if (item.story_hash) {
                                this.open_team_story_by_hash(item.story_hash, item.story_feed_id);
                            } else if (item.folder_id) {
                                this.open_team_folder_by_id(item.folder_id);
                            } else {
                                this.open_team_modal({ tab: 'coverage' });
                            }
                        }, this));
                        $titles.append($row);
                    }, this));
                }
            }, this));
        },

        // reader.js: "Must read" list reached from a team folder's banner (W1).
        open_team_must_read: function (folder_id) {
            if (!NEWSBLUR.assets.team_root || !NEWSBLUR.assets.team_root()) return;
            this.open_team_place_shell('must_read', 'team:must_read', { folder_id: folder_id || null });
            NEWSBLUR.assets.fetch_team_must_read(folder_id || null, 1, _.bind(function (res) {
                if (this.flags['team_place_view'] !== 'must_read') return;
                this.flags['opening_feed'] = false;
                this.flags['story_titles_loaded'] = true;
                NEWSBLUR.app.story_titles.hide_loading();
                NEWSBLUR.app.story_list.hide_loading();
                var stories = (res && res.stories) || [];
                NEWSBLUR.assets.stories.reset(stories, { parse: true });
                if (!stories.length) {
                    this.$s.$story_titles.empty().append($.make('div', { className: 'NB-team-place-empty' }, [
                        $.make('span', { className: 'NB-team-icon NB-team-icon-flag', 'aria-hidden': 'true' }),
                        $.make('b', gettext('No must read stories right now.')),
                        $.make('span', gettext('Stories flagged as must read by your team\'s owner or managers show up here.'))
                    ]));
                } else {
                    NEWSBLUR.app.story_titles.render();
                    NEWSBLUR.app.story_list.render();
                    this.find_story_with_action_preference_on_open_feed();
                }
            }, this));
        },

        // reader.js: "Saved by the team" board (W4, Q9: opens in Kanban Board columns first with List one click away).
        open_team_board: function (options) {
            if (!NEWSBLUR.assets.team_root || !NEWSBLUR.assets.team_root()) return;
            options = options || {};
            var tag = options.tag || null;
            var look = options.look || (tag ? 'list' : (this.flags['team_board_look'] || 'columns'));
            this.flags['team_board_look'] = look;
            this.open_team_place_shell('board', 'team:board', { tag: tag });
            NEWSBLUR.assets.fetch_team_board_stories(1, tag, false, _.bind(function () {
                if (this.flags['team_place_view'] !== 'board') return;
                this.flags['opening_feed'] = false;
                this.flags['story_titles_loaded'] = true;
                NEWSBLUR.app.story_titles.hide_loading();
                NEWSBLUR.app.story_list.hide_loading();
                this.render_team_board_body();
            }, this), null, true);
        },

        switch_team_board_look: function (look) {
            if (this.flags['team_place_view'] !== 'board') return;
            this.flags['team_board_look'] = look === 'list' ? 'list' : 'columns';
            this.make_feed_title_in_stories();
            this.render_team_board_body();
        },

        render_team_board_body: function () {
            if (this.team_board_view) {
                this.team_board_view.remove();
                this.team_board_view = null;
            }
            var look = this.flags['team_board_look'] || 'columns';
            if (look === 'columns' && NEWSBLUR.Views.TeamBoardView) {
                this.$s.$story_titles.addClass('NB-team-board-pane').empty();
                this.team_board_view = new NEWSBLUR.Views.TeamBoardView({
                    stories: NEWSBLUR.assets.stories.models.slice()
                });
                this.$s.$story_titles.append(this.team_board_view.render().$el);
            } else {
                this.$s.$story_titles.removeClass('NB-team-board-pane');
                if (!NEWSBLUR.assets.stories.length) {
                    this.$s.$story_titles.empty().append($.make('div', { className: 'NB-team-place-empty' }, [
                        $.make('span', { className: 'NB-team-icon NB-team-icon-kanban', 'aria-hidden': 'true' }),
                        $.make('b', gettext('Nothing saved by the team yet.')),
                        $.make('span', gettext('Save a story in any team folder and it shows up here for everyone who gets that folder, with the team\'s tags.'))
                    ]));
                } else {
                    NEWSBLUR.app.story_titles.render();
                    NEWSBLUR.app.story_list.render();
                    this.find_story_with_action_preference_on_open_feed();
                }
            }
        },

        // reader.js: "Shared by the team" private in-app list (W4, Q11 A).
        open_team_shares: function () {
            if (!NEWSBLUR.assets.team_root || !NEWSBLUR.assets.team_root()) return;
            this.open_team_place_shell('shared', 'team:shares');
            NEWSBLUR.assets.fetch_team_shares(1, _.bind(function (res) {
                if (this.flags['team_place_view'] !== 'shared') return;
                this.flags['opening_feed'] = false;
                this.flags['story_titles_loaded'] = true;
                NEWSBLUR.app.story_titles.hide_loading();
                NEWSBLUR.app.story_list.hide_loading();
                var stories = (res && res.stories) || [];
                NEWSBLUR.assets.stories.reset(stories, { parse: true });
                if (!stories.length) {
                    this.$s.$story_titles.empty().append($.make('div', { className: 'NB-team-place-empty' }, [
                        $.make('span', { className: 'NB-team-icon NB-team-icon-shared', 'aria-hidden': 'true' }),
                        $.make('b', gettext('Nothing shared by the team yet.')),
                        $.make('span', gettext('Stories teammates share from team sites show up here for everyone who gets them.'))
                    ]));
                } else {
                    NEWSBLUR.app.story_titles.render();
                    NEWSBLUR.app.story_list.render();
                    this.find_story_with_action_preference_on_open_feed();
                }
            }, this));
        },

        // reader.js: open a story referenced by hash from For you, While you were out, a Kanban board card, or a
        // live notice toast — handles both team sites and private stories explicitly sent to a teammate (Q10).
        open_team_story_by_hash: function (story_hash, feed_id) {
            if (!story_hash) return;
            var existing = NEWSBLUR.assets.stories && NEWSBLUR.assets.stories.find(function (s) {
                return s.get('story_hash') === story_hash;
            });
            if (existing && this.flags['team_place_view'] !== 'board' && !this.flags['splash_page_frontmost']) {
                this.select_story(existing);
                return;
            }
            if (feed_id && NEWSBLUR.assets.get_feed(feed_id)) {
                this.open_feed(feed_id, { story_id: story_hash });
                return;
            }
            // Private story sent by a teammate whose site the viewer does not subscribe to (Q10): open via story_hash.
            this.reset_feed({}, { entering_river: true });
            this.hide_splash_page();
            this.active_feed = 'river:';
            this.flags['river_view'] = true;
            this.$s.$layout.addClass('NB-view-river');
            this.set_correct_story_view_for_feed(this.active_feed, 'feed');
            this.switch_taskbar_view(this.story_view);
            this.switch_story_layout();
            this.make_feed_title_in_stories();
            NEWSBLUR.assets.make_request('/reader/river_stories', { h: story_hash }, _.bind(function (data) {
                if (data && data.feeds) NEWSBLUR.assets.feeds.add(data.feeds);
                NEWSBLUR.assets.take_team_former_readers(data || {});
                NEWSBLUR.assets.stories.reset((data && data.stories) || [], { parse: true });
                NEWSBLUR.app.story_titles.render();
                NEWSBLUR.app.story_list.render();
                var target = NEWSBLUR.assets.stories.first();
                if (target) this.select_story(target);
            }, this), null, { request_type: 'GET' });
        },

        // reader.js: a teammate read team stories, or this person did on another device (team:read, apps/team/reads.py
        // reader_message, heard beside that read's story:read, which changes the read state). Each loaded copy of those
        // stories lists the reader (common/team_read_status.js with_reader). Stories that aren't loaded are left
        // alone. team:unread changes nothing: a story keeps who has read it.
        heard_team_reader: function (message) {
            var heard = NEWSBLUR.team_read_status.reader_message(message);
            if (!heard) return;
            var lists = [NEWSBLUR.assets.stories].concat(_.flatten(_.map(NEWSBLUR.app.dashboard_rivers || {}, function (side) {
                return side.story_lists ? side.story_lists() : [];
            })));
            _.each(heard.story_hashes, function (story_hash) {
                _.each(lists, function (stories) {
                    stories.add_team_reader(story_hash, heard.user_id, heard.time);
                });
            });
            this.team_coverage_heard();
        },

        // reader.js: a teammate's reads move Coverage's last reads, so an open team dialog showing Coverage reads it
        // again (reader_team.js coverage_heard).
        team_coverage_heard: function () {
            if (NEWSBLUR.team_dialog && NEWSBLUR.team_dialog.coverage_heard) NEWSBLUR.team_dialog.coverage_heard();
        },

        // reader.js: a phone, browser or mailbox answered a test notification this person sent (team:test:<test_id>,
        // apps/notifications/checkups.py). The team dialog reads that test's results again when they are showing
        // (reader_team.js heard_team_test); a closed dialog does nothing.
        heard_team_test: function (message) {
            var test_id = parseInt(message.slice('team:test:'.length), 10);
            if (!test_id || !NEWSBLUR.team_dialog || !NEWSBLUR.team_dialog.heard_team_test) return;
            NEWSBLUR.team_dialog.heard_team_test(test_id);
        },

        // ==================================
        // = More like this, Less like this =
        // ==================================

        // reader.js: More like this (1) or Less like this (-1) on a story of the open list, from its row's arrows
        // (views/story_title_view.js), the open story's More and Less (views/story_detail_view.js), the row menu or the
        // ] and [ keys (common/relevance_press.js). Pressing the other choice switches in one request, and pressing the
        // current one clears it. Returns whether a press was made: an account without the plan, a list that doesn't
        // get the arrows, or a story the open list doesn't hold makes none, and sends nothing. On a list open in
        // relevance order the press names the list's snapshot and the story the reader is on (relevance_reader_place),
        // and the server moves similar stories below it (place_relevance_moves).
        press_relevance: function (story_hash, pressed) {
            var rules = NEWSBLUR.relevance_press;
            if (!rules || !rules.list_gets_arrows(NEWSBLUR.Globals, this)) return false;
            var story = NEWSBLUR.assets.stories.get_by_story_hash(story_hash);
            if (!story) return false;
            var before = story.get('relevance_vote') || 0;
            var press = { story_hash: story_hash, before: before, after: rules.next_value(before, pressed) };
            var state = this.relevance_state();
            if (state && state.snapshot) {
                press.snapshot = state.snapshot;
                press.after_story_hash = this.relevance_reader_place(story_hash);
                press.list_state = state;
            }
            this.send_relevance_press(press);
            return true;
        },

        // reader.js: the story the reader is on, for a press made in a list in relevance order: the open story or the
        // pressed one, whichever comes later in the list. The server moves stories only below it, so neither the
        // pressed row under the pointer nor the open story moves, and no moved story lands where the reader has
        // already been, for mark read on scroll to mark unseen (apps/relevance/moves.py).
        relevance_reader_place: function (story_hash) {
            var stories = NEWSBLUR.assets.stories;
            var pressed = stories.get_by_story_hash(story_hash);
            var open = this.active_story && stories.get_by_story_hash(this.active_story.get('story_hash'));
            if (!open || stories.indexOf(open) < stories.indexOf(pressed)) return story_hash;
            return open.get('story_hash');
        },

        // reader.js: the open list and each dashboard river hold their own copy of a story, and every copy shows a
        // press (stories.js set_relevance_vote).
        relevance_story_lists: function () {
            return [NEWSBLUR.assets.stories].concat(_.flatten(_.map(NEWSBLUR.app.dashboard_rivers || {}, function (side) {
                return side.story_lists ? side.story_lists() : [];
            })));
        },

        // reader.js: who made a team story's press shows beside it (common/relevance_press.js button): voted_by is the
        // presser's username. A person's own site names no one.
        show_relevance_vote: function (story_hash, value, voted_by) {
            var on_team = this.model.is_team_site(parseInt(story_hash.split(':')[0], 10));
            _.each(this.relevance_story_lists(), function (stories) {
                stories.set_relevance_vote(story_hash, value, on_team ? voted_by || null : undefined);
            });
        },

        // reader.js: a press, switch or clear on a team story heard live (relevance:vote, apps/relevance/moves.py
        // announce_press), a teammate's or this person's from another tab or device: every loaded copy of the story
        // shows it and who made it, and an open "What relevance has learned" shows it on its rows of the story
        // (reader_relevance.js press_heard). The list doesn't move; its next opening ranks with the press.
        // While a press of this person's own still waits here for its answer, that press is what every copy shows
        // until it is answered. Their own message is that press or one made before it, and is let go. A teammate's is
        // what the server holds now (relevance_press.js PressStore heard), which the copies go back to if the press
        // waiting here fails; the dialog's rows say who made it.
        heard_relevance_vote: function (message) {
            var rules = NEWSBLUR.relevance_press;
            var heard = rules && rules.has_plan(NEWSBLUR.Globals) ? rules.vote_message(message) : null;
            if (!heard) return;
            var store = this.relevance_press_store();
            var waiting = store.entries[this.relevance_press_key(heard.story_hash)];
            if (waiting) {
                if (heard.user_id == NEWSBLUR.Globals.user_id) return;
                // reader.js: held as the server holds a press it saved: a More or Less is the teammate's, made now, and
                // a clear keeps who pressed before.
                store.heard(waiting, rules.held_after_saved(waiting.confirmed, { after: heard.value }, heard, heard, new Date()));
                this.relevance_press_drawn(waiting);
                return;
            }
            this.show_relevance_vote(heard.story_hash, heard.value, heard.username);
            var dialog = NEWSBLUR.relevance_dialog;
            if (dialog && !dialog.closed && dialog.press_heard) {
                dialog.press_heard(_.extend({ date: new Date().toISOString() }, heard));
            }
        },

        // reader.js: the store of presses still being made, which the story rows and "What relevance has learned"
        // (reader_relevance.js) share (common/relevance_press.js PressStore).
        relevance_press_store: function () {
            if (!this.relevance_press_entries) this.relevance_press_entries = new NEWSBLUR.relevance_press.PressStore();
            return this.relevance_press_entries;
        },

        // reader.js: a story row's press is kept in the profile that ranks the story's site for the person: the team's
        // for a team site, their own otherwise, as the dialog keys its presses (relevance_learned.js
        // shows_on_loaded_story).
        relevance_press_key: function (story_hash) {
            var feed_id = parseInt(story_hash.split(':')[0], 10);
            return (this.model.is_team_site(feed_id) ? 'team' : 'personal') + ':' + story_hash;
        },

        // reader.js: a press shows at once, and its request goes on the presses' own queue
        // (assetmodel.js save_relevance_press). The answer to the last press of a story decides: a saved one says so in
        // the toast, with Undo, and a refused or failed one puts the story back to what the server last confirmed,
        // however many presses were made on it since, and says why. An answer to a press of a story pressed again
        // since is left to that later press.
        send_relevance_press: function (press) {
            var rules = NEWSBLUR.relevance_press;
            var store = this.relevance_press_store();
            var story = NEWSBLUR.assets.stories.get_by_story_hash(press.story_hash);
            var entry = store.send(this.relevance_press_key(press.story_hash), press, function () {
                var held = { value: story ? story.get('relevance_vote') || 0 : press.before };
                if (story && story.get('relevance_voted_by')) held.username = story.get('relevance_voted_by');
                return held;
            });
            // reader.js: a press made here is this person's, a teammate's they switch or clear included.
            this.show_relevance_vote(press.story_hash, press.after, NEWSBLUR.Globals.username);
            this.relevance_press_drawn(entry);
            NEWSBLUR.assets.save_relevance_press(rules.press_request(press), _.bind(function (answer) {
                var viewer = { user_id: NEWSBLUR.Globals.user_id, username: NEWSBLUR.Globals.username };
                var latest = store.saved(entry, press, rules.held_after_saved(entry.confirmed, press, answer, viewer, new Date()));
                this.relevance_press_drawn(entry);
                if (!latest) return;
                // reader.js: every copy shows what the server holds now, this person's press, the copies loaded while
                // it waited too.
                this.show_relevance_vote(press.story_hash, entry.confirmed.value, entry.confirmed.username);
                // reader.js: a press made in a list in relevance order moved similar stories in that list, and its
                // Undo moved them back; an Undo the server could no longer honour (undone false) moved nothing.
                if (press.list_state) this.place_relevance_moves(press.list_state, answer, press.story_hash);
                var story = NEWSBLUR.assets.stories.get_by_story_hash(press.story_hash);
                var hidden_by_training = !!story && story.score() < 0;
                this.show_relevance_toast(rules.saved_toast(press, answer, hidden_by_training), {
                    press: press, answer: answer
                });
            }, this), _.bind(function (response) {
                var value = store.failed(entry, press);
                if (value === null) return;
                this.show_relevance_vote(press.story_hash, value, entry.confirmed.username);
                this.relevance_press_drawn(entry);
                this.show_relevance_toast(rules.failed_toast(response), { press: press });
            }, this));
        },

        // reader.js: "What relevance has learned", when it is open over the list, shows a press made on a story's row
        // on its own rows of the story too (reader_relevance.js press_shown).
        relevance_press_drawn: function (entry) {
            var dialog = NEWSBLUR.relevance_dialog;
            if (dialog && !dialog.closed && dialog.press_shown) dialog.press_shown(entry);
        },

        // reader.js: Undo, from the toast after a press, sends the value the story had before it, and the stories it
        // moved go back to where the Undo's answer places them (place_relevance_moves).
        undo_relevance_press: function () {
            var shown = this.relevance_toast;
            if (!shown || !shown.press || shown.toast.action != 'undo') return;
            this.send_relevance_press(NEWSBLUR.relevance_press.undo_press(shown.press, shown.answer));
        },

        // reader.js: the stories a press made on the open list in relevance order moved, or its Undo moved back
        // (apps/relevance/moves.py), placed against where the list's paging has got to (common/relevance_order.js
        // move_places). A loaded row above it goes to its new place, sliding there with a short light; one below it
        // leaves, for the page that reaches its new place to bring it; a story paging has passed is asked for by hash
        // and put in its place; and one moved into a collapsed group changes only the counts. The counts are the
        // answer's (take_moves). The pressed story stays where it is, and nothing moves at or above the story the
        // reader is on. A list opened again since takes nothing.
        place_relevance_moves: function (state, answer, story_hash) {
            var stories = NEWSBLUR.assets.stories;
            if (stories.relevance !== state || !answer) return;
            var order = NEWSBLUR.relevance_order;
            var places = order.move_places(state, NEWSBLUR.relevance_press.moved_entries(answer, story_hash), function (hash) {
                return !!stories.get_by_story_hash(hash);
            });
            order.take_moves(state, answer, places);
            var placed = _.filter(places, function (place) { return place.place == 'move' || place.place == 'collapsed'; });
            var lit = _.pluck(_.where(places, { place: 'move' }), 'story_hash');
            var titles = NEWSBLUR.app.story_titles;
            // reader.js: the rows' places before the move, for their slide (views/story_titles_view.js).
            var before = titles && titles.relevance_row_places ? titles.relevance_row_places(placed) : null;
            var moved = stories.move_by_rank(placed);
            var left = stories.remove_moved(_.pluck(_.where(places, { place: 'leave' }), 'story_hash'));
            if (titles && titles.move_relevance_rows) {
                titles.move_relevance_rows(moved, left, before, lit);
            } else if (titles) {
                titles.draw_relevance();
            }
            // reader.js: the story pane's feed view holds the same stories in the same order (views/story_list_view.js).
            var pane = NEWSBLUR.app.story_list;
            if (pane && pane.move_relevance_stories) pane.move_relevance_stories(moved, left);
            var fetching = _.where(places, { place: 'fetch' });
            if (fetching.length) this.fetch_relevance_moves(state, fetching);
        },

        // reader.js: stories a press moved to a place in the open list that paging has passed, or that reached a
        // collapsed group above where its paging had got to as it opens (open_relevance_group), asked for by hash with
        // the list's snapshot, which answers the place the snapshot gave them (common/relevance_order.js
        // arrival_params), and put there, with the same short light. Paging never brings them again. places are each
        // {story_hash, tier}. Each story stays kept with its group until the answer comes (ask_kept, let_go); a
        // request that fails, is refused or is abandoned leaves them kept, so their group's next opening asks for
        // them again (unasked).
        fetch_relevance_moves: function (state, places) {
            var rules = NEWSBLUR.relevance_order;
            var story_hashes = _.pluck(places, 'story_hash');
            rules.ask_kept(state, places);
            var unanswered = _.bind(function () {
                if (this.model.stories.relevance === state) rules.unasked(state, story_hashes);
            }, this);
            var params = _.extend({ h: story_hashes, include_hidden: true }, rules.arrival_params(state));
            this.model.make_request('/reader/river_stories', params, _.bind(function (data) {
                var stories = this.model.stories;
                if (stories.relevance !== state) return;
                if (!rules.take_arrivals(state, data)) return unanswered();
                rules.let_go(state, story_hashes);
                if (data && data.user_profiles) this.model.add_user_profiles(data.user_profiles);
                var placed = _.filter((data && data.stories) || [], function (attributes) {
                    return _.contains(story_hashes, attributes.story_hash) && typeof attributes.relevance_rank == 'number';
                });
                var added = stories.insert_by_rank(this.model.note_relevance_stories(state, placed, stories));
                var titles = NEWSBLUR.app.story_titles;
                if (titles && titles.light_relevance_rows) titles.light_relevance_rows(added);
                if (titles) titles.draw_relevance();
            }, this), unanswered, { 'ajax_group': 'rapid', 'request_type': 'GET', 'on_abandon': unanswered });
        },

        // reader.js: Retry, from the toast after a press that failed, sends that press again from where the story is
        // now.
        retry_relevance_press: function () {
            var shown = this.relevance_toast;
            if (!shown || !shown.press || shown.toast.action != 'retry') return;
            var story = NEWSBLUR.assets.stories.get_by_story_hash(shown.press.story_hash);
            var before = story ? (story.get('relevance_vote') || 0) : shown.press.before;
            this.send_relevance_press(_.extend({}, shown.press, { before: before }));
        },

        // reader.js: the toast after a press, at the bottom of the story list and centered on it, or above the bottom
        // of the screen on a phone. It says what happened, with Undo, Retry or Edit training, for as long as the
        // toast's own seconds say, and the next press's toast takes its place.
        show_relevance_toast: function (toast, context) {
            clearTimeout(this.relevance_toast_timer);
            this.relevance_toast = _.extend({ toast: toast }, context);
            this.draw_relevance_toast();
            this.relevance_toast_timer = setTimeout(_.bind(this.hide_relevance_toast, this), toast.seconds * 1000);
        },

        hide_relevance_toast: function () {
            clearTimeout(this.relevance_toast_timer);
            this.relevance_toast = null;
            var $toast = $('.NB-relevance-toast');
            if (!$toast.length) return;
            $toast.addClass('NB-relevance-toast-leave');
            _.delay(function () { $toast.remove(); }, 180);
        },

        draw_relevance_toast: function () {
            $('.NB-relevance-toast').remove();
            var shown = this.relevance_toast;
            if (!shown) return;
            var toast = shown.toast;
            var icons = { saved: 'check', undone: 'undo', failed: 'warning' };
            var $toast = $.make('div', {
                className: 'NB-relevance-toast NB-relevance-toast-enter NB-relevance-toast-' + toast.kind,
                role: 'status',
                'aria-live': 'polite'
            }, _.compact([
                $.make('span', { className: 'NB-relevance-icon NB-relevance-toast-icon NB-relevance-icon-' + icons[toast.kind], 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-relevance-toast-text', dir: 'auto' }, _.compact([
                    $.make('span').text(toast.text),
                    toast.training && $.make('span', { className: 'NB-relevance-toast-rescue' }, [
                        $.make('span').text(toast.training.text),
                        ' ',
                        $.make('button', { type: 'button', className: 'NB-relevance-toast-link' }).text(toast.training.link)
                    ])
                ])),
                toast.action && $.make('button', { type: 'button', className: 'NB-relevance-toast-action' }).text(toast.action_title),
                toast.action == 'undo' && $.make('span', { className: 'NB-relevance-toast-timer', 'aria-hidden': 'true' })
            ]));

            $toast.on('click', '.NB-relevance-toast-action', _.bind(function (e) {
                e.preventDefault();
                e.stopPropagation();
                if (toast.action == 'undo') this.undo_relevance_press();
                if (toast.action == 'retry') this.retry_relevance_press();
            }, this));
            $toast.on('click', '.NB-relevance-toast-link', _.bind(function (e) {
                e.preventDefault();
                e.stopPropagation();
                var story = NEWSBLUR.assets.stories.get_by_story_hash(shown.press.story_hash);
                this.hide_relevance_toast();
                if (story) this.open_story_trainer(story.id, story.get('story_feed_id'));
            }, this));

            // reader.js: centered on the story list wherever it is on the page, which differs by layout, or on the
            // screen on a phone, above its bottom (css/reader/reader.css). Set here on the left in either direction of
            // text, as the toast's own centering transform is (utils/rtl_css.py mirrors left and right, not
            // transforms).
            var $titles = this.$s.$story_titles;
            var phone = $('body').hasClass('NB-mobile');
            var position = { left: window.innerWidth / 2, right: 'auto' };
            if (!phone && $titles && $titles.is(':visible')) {
                var bounds = $titles[0].getBoundingClientRect();
                position = {
                    left: bounds.left + bounds.width / 2,
                    right: 'auto',
                    bottom: Math.max(14, window.innerHeight - bounds.bottom + 14),
                    maxWidth: Math.min(396, bounds.width - 24)
                };
            }
            $('body').append($toast.css(position));
        },

        // reader.js: a story of a site was just read or unread on its own (story:read, story:unread), so the feed: of
        // the same request is that story's, not a whole site marked at once (follow_team_bulk_change,
        // common/team_read_status.js heard_story_message).
        note_team_story_message: function (story_hash, unread) {
            if (!NEWSBLUR.assets.team_folders) return;
            this.team_site_messages = this.team_site_messages || {};
            NEWSBLUR.team_read_status.heard_story_message(this.team_site_messages,
                parseInt(story_hash.split(':')[0], 10), Date.now(), unread);
        },

        // reader.js: a team site in the open list was marked read, marked unread by days or put back by an undo, by a
        // teammate or on another device (apps/team/reads.py tells every reader feed:, refresh: or reload:feeds, with
        // no message per story). Its loaded stories take the read state the server has now, so the list follows the
        // counts. options.feed_message says feed_ids is one site's feed:, which a single read sends too, so it is
        // followed only when it isn't a single read's own (common/team_read_status.js feed_message_is_single_read).
        // The server is asked in the open list's order, so its answer covers the stories the list has loaded, and a
        // story past what a full answer covers keeps its state (followed_read_status). A story this client is marking
        // unread is left to that request (heard_story_read_status), and any other story read or unread here in the
        // last moments keeps what this client did, as its own mark may still be on its way. Sites of one's own are
        // left as they are, so an account on no team asks nothing new.
        follow_team_bulk_change: function (feed_ids, options) {
            options = options || {};
            var assets = NEWSBLUR.assets;
            if (!assets.team_folders) return;
            if (options.feed_message) {
                this.team_site_messages = this.team_site_messages || {};
                if (NEWSBLUR.team_read_status.feed_message_is_single_read(this.team_site_messages,
                    parseInt(feed_ids[0], 10), Date.now())) return;
            }
            var changed = NEWSBLUR.team_read_status.bulk_change_sites(feed_ids, this.open_list_feed_ids(),
                assets.team_sites);
            if (!changed.length) return;
            if (options.recount) _.each(changed, function (feed_id) { this.feed_unread_count(feed_id); }, this);
            var order = assets.view_setting(this.active_feed, 'order') == 'oldest' ? 'oldest' : 'newest';
            assets.fetch_unread_story_hashes(changed, order, _.bind(function (data) {
                var by_site = (data && data.unread_feed_story_hashes) || {};
                var answers = {};
                _.each(changed, function (feed_id) {
                    answers[feed_id] = NEWSBLUR.team_read_status.unread_answer(by_site[feed_id], order);
                });
                var answered = Date.now();
                var reader = this;
                assets.stories.each(function (story) {
                    var answer = answers[parseInt(story.get('story_feed_id'), 10)];
                    if (!answer) return;
                    var story_hash = story.get('story_hash');
                    // reader.js: a story this client is marking unread hears the answer whatever the moment since,
                    // since its request decides what it shows and checks what the server said once it settles
                    // (heard_story_read_status). The moment kept by the client's own change only covers what no
                    // request of it tracks: a read on its way, or an unread just settled.
                    var unread_on_its_way = !!assets.pending_unread_requests[story_hash];
                    var read_status = NEWSBLUR.team_read_status.followed_read_status({
                        story_hash: story_hash,
                        story_timestamp: story.get('story_timestamp'),
                        read_status: story.get('read_status'),
                        local_read_change_at: unread_on_its_way ? null : story.local_read_change_at
                    }, answer, answered);
                    if (read_status !== null) story.set('read_status', reader.heard_story_read_status(story_hash, read_status));
                });
                // reader.js: in relevance order, stories a group's Mark as read marked before they loaded and the
                // server lists unread again, after an Undo from the notice or the team's Activity tab, count in their
                // group again (common/relevance_order.js unmark_unread).
                var state = this.relevance_state();
                if (state && NEWSBLUR.relevance_order.unmark_unread(state, answers) && NEWSBLUR.app.story_titles) {
                    NEWSBLUR.app.story_titles.draw_relevance();
                }
            }, this));
        },

        // reader.js: after an undo, from the notice or the team's Activity tab, the sites put back are counted again,
        // and an open list holding any of them shows its stories as they are now: the stories it has loaded take the
        // server's read state where they are (follow_team_bulk_change), and a list holding none of them, opened after
        // the mark, is read again once the sites are counted, since the server lists a site's unread stories only
        // once its count is right.
        after_team_undo: function (response) {
            var restored = _.map((response && response.restored_feed_ids) || [], function (feed_id) {
                return parseInt(feed_id, 10);
            });
            if (!restored.length) return;
            var open = _.intersection(this.open_list_feed_ids(), restored).length > 0;
            var loaded = this.model.stories.any(function (story) {
                return _.contains(restored, parseInt(story.get('story_feed_id'), 10));
            });
            this.model.refresh_feeds(_.bind(function (data) {
                this.post_feed_refresh(data);
                if (open && !loaded) this.reload_feed();
            }, this), false, restored);
            if (open && loaded) this.follow_team_bulk_change(restored);
        },

        // ===================
        // = Relevance order =
        // ===================

        // reader.js: the open list's relevance order (common/relevance_order.js), or null for a list in date order.
        relevance_state: function () {
            return NEWSBLUR.assets.stories.relevance || null;
        },

        // reader.js: Refresh and Sort again open the list afresh, which takes a new snapshot. The open list never
        // reorders on its own.
        reopen_relevance_list: function () {
            this.reload_feed();
        },

        // reader.js: the person opens a collapsed group again (views/relevance_groups_view.js). A group the list
        // hasn't paged past is paged with the rest, now that relevance_tiers names it; one the list paged past is
        // asked for on its own, from its top, with the list's snapshot, and follows its own cursor from there. New
        // stories and a press's moves that reached the group while it was collapsed, above where its paging had got
        // to, are asked for by hash and put at their places (common/relevance_order.js open_group).
        open_relevance_group: function (tier) {
            var state = this.relevance_state();
            if (!state) return;
            var opened = NEWSBLUR.relevance_order.open_group(state, tier);
            if (opened.from_top) this.load_relevance_group_page(tier);
            if (opened.fetch.length) {
                this.fetch_relevance_moves(state, _.map(opened.fetch, function (story_hash) {
                    return { story_hash: story_hash, tier: tier };
                }));
            }
        },

        // reader.js: the next page of a group opened again after the list paged past it. Its stories join the list at
        // their places (stories.js insert_by_rank).
        load_relevance_group_page: function (tier) {
            var state = this.relevance_state();
            var chain = state && state.chains[tier];
            if (!chain || chain.done || chain.loading || state.refused) return;
            chain.loading = true;
            var stories = NEWSBLUR.assets.stories;
            this.model.fetch_relevance_group(state, tier, {}, _.bind(function (data) {
                chain.loading = false;
                if (stories.relevance !== state) return;
                chain.cursor = data.relevance_cursor || null;
                chain.done = !chain.cursor;
                if (data.user_profiles) this.model.add_user_profiles(data.user_profiles);
                stories.insert_by_rank(this.model.note_relevance_stories(state, data.stories || [], stories));
                if (NEWSBLUR.app.story_titles) NEWSBLUR.app.story_titles.draw_relevance();
            }, this), _.bind(function () {
                chain.loading = false;
                chain.done = true;
                if (stories.relevance === state && NEWSBLUR.app.story_titles) NEWSBLUR.app.story_titles.draw_relevance();
            }, this));
        },

        // reader.js: a group's menu marks the group read (common/relevance_order.js group_marks): its unread stories
        // loaded in the list, and those of the list's snapshot paging hasn't reached, read from the snapshot through
        // the group's own paging without their content. On a list with team sites it asks the team's question first,
        // and its notice offers Undo (group_mark_notice).
        mark_relevance_group_read: function (tier) {
            var rules = NEWSBLUR.relevance_order;
            var state = this.relevance_state();
            if (!state) return;
            var stories = NEWSBLUR.assets.stories;
            var unread_loaded = stories.filter(function (story) {
                return story.get('relevance_tier') == tier && !story.get('read_status');
            }).length;
            var to_fetch = rules.counts(state, stories.models).counts[tier] > unread_loaded;
            var fetched = [];
            var chain = { cursor: null };
            var pages = 0;
            var fetch_page = _.bind(function () {
                var paging = _.extend({}, state, { chains: _.object([[tier, chain]]) });
                this.model.fetch_relevance_group(paging, tier, { include_story_content: false, limit: 500 }, _.bind(function (data) {
                    fetched = fetched.concat(data.stories || []);
                    chain.cursor = data.relevance_cursor || null;
                    pages += 1;
                    if (chain.cursor && pages < 4) return fetch_page();
                    this.mark_relevance_group_stories(state, tier, fetched);
                }, this), _.bind(function () {
                    this.mark_relevance_group_stories(state, tier, fetched);
                }, this));
            }, this);
            if (to_fetch && state.snapshot) {
                fetch_page();
            } else {
                this.mark_relevance_group_stories(state, tier, []);
            }
        },

        mark_relevance_group_stories: function (state, tier, fetched) {
            var rules = NEWSBLUR.relevance_order;
            var stories = NEWSBLUR.assets.stories;
            if (stories.relevance !== state) return;
            var waiting = {};
            var queued = this.realtime_new_stories || {};
            _.each([queued.buffered, queued.overflow, queued.pending_at], function (hashes) {
                _.each(_.keys(hashes || {}), function (hash) { waiting[hash] = true; });
            });
            var marks = rules.group_marks(tier, stories.models, fetched, waiting);
            if (!marks.hashes.length) return;
            var fetched_by_hash = _.object(_.map(fetched, function (story) { return [story.story_hash, story]; }));
            var feed_ids = _.uniq(_.map(marks.hashes, function (hash) { return parseInt(hash, 10); }));
            var question = this.team_mark_read_question(feed_ids);
            var send = _.bind(function () {
                this.set_relevance_group_read(state, marks, fetched_by_hash, 1);
                this.model.mark_relevance_stories(marks.hashes, true, _.bind(function (data) {
                    if (question) this.group_mark_notice(data, question, state, marks, fetched_by_hash);
                }, this));
            }, this);
            if (question) {
                this.show_mark_read_confirm(this.feedbar_mark_read_container(), send, {
                    message: rules.group_mark_question(marks.hashes.length, rules.tier_label(tier), question.mixed,
                        NEWSBLUR.team_read_status.UNDO_DAYS),
                    team: true
                });
                return;
            }
            send();
        },

        // reader.js: the notice after a group's Mark as read on a list with team sites, once the server answers. When
        // the team kept its undo of the mark (team_undo_id, apps/team/reads.py TeamBulkRead) it is the team's notice,
        // as after a site's or a folder's mark: its Undo goes through the team (undo_team_mark_read) and stays in the
        // team's Activity tab for 7 days. Otherwise (the mark held more team stories than one undo keeps, which the
        // notice says, or no answer came) its Undo marks the same stories unread again while the notice is open.
        group_mark_notice: function (data, question, state, marks, fetched_by_hash) {
            if (data && data.team_undo_id) {
                this.show_team_mark_notice(data, { kind: 'read_stories', stories: marks.hashes.length, reach: question.teammates });
                return;
            }
            clearTimeout(this.team_mark_notice_timer);
            this.team_mark_notice = {
                undo_id: null,
                kind: 'read',
                text: NEWSBLUR.relevance_order.group_mark_notice(marks.hashes.length),
                later: NEWSBLUR.team_read_status.undo_limit_text(data),
                undo_relevance: _.bind(function () {
                    this.set_relevance_group_read(state, marks, fetched_by_hash, 0);
                    this.model.mark_relevance_stories(marks.hashes, false);
                }, this)
            };
            this.draw_team_mark_notice();
        },

        // reader.js: the stories a group's menu marked, read (1) or unread again (0): loaded ones in the list, with
        // their sites' counts, and the ones not loaded counted against their group and their sites.
        set_relevance_group_read: function (state, marks, fetched_by_hash, read) {
            var stories = NEWSBLUR.assets.stories;
            var rules = NEWSBLUR.relevance_order;
            if (read) rules.note_marked(state, marks.unloaded);
            else rules.unmark(state, marks.unloaded);
            _.each(marks.hashes, function (hash) {
                var story = stories.get_by_story_hash(hash);
                if (story) {
                    if (!!story.get('read_status') == !!read) return;
                    story.set('read_status', read);
                    stories.update_read_count(story, read ? {} : { unread: true });
                    return;
                }
                var attributes = fetched_by_hash[hash];
                var feed = attributes && NEWSBLUR.assets.get_feed(attributes.story_feed_id);
                if (!feed) return;
                var score = NEWSBLUR.utils.compute_story_score(new NEWSBLUR.Models.Story(attributes));
                var field = score > 0 ? 'ps' : score < 0 ? 'ng' : 'nt';
                feed.set(field, Math.max((feed.get(field) || 0) + (read ? -1 : 1), 0), { instant: true });
            });
            if (NEWSBLUR.app.story_titles) NEWSBLUR.app.story_titles.draw_relevance();
        },

        open_story_trainer: function (story_id, feed_id, options) {
            options = options || {};
            story_id = story_id || this.active_story && this.active_story.id;
            feed_id = feed_id || (story_id && this.model.get_story(story_id).get('story_feed_id'));
            var story = this.model.get_story(story_id);
            // console.log(["open_story_trainer", story_id, feed_id, options]);

            if (story_id && feed_id) {
                options['feed_loaded'] = !this.flags['river_view'];
                if (this.flags['social_view']) {
                    options['feed_loaded'] = true;
                }
                if (this.flags['social_view'] && !_.string.contains(this.active_feed, 'river:')) {
                    options['social_feed_id'] = this.active_feed;
                } else if (this.flags['social_view'] && story.get('friend_user_ids')) {
                    options['social_feed_id'] = 'social:' + story.get('friend_user_ids')[0];
                }
                NEWSBLUR.classifier = new NEWSBLUR.ReaderClassifierStory(story_id, feed_id, options);
            }
        },

        // ===========
        // = Send To =
        // ===========

        send_story_to_thirdparty: function (story_id, service) {
            if (this['send_story_to_' + service]) {
                this['send_story_to_' + service](story_id);
            } else {
                this.send_story_to_email(story_id);
            }
        },

        send_story_to_instapaper: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://www.instapaper.com/edit';
            var instapaper_url = [
                url,
                '?url=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title'))
            ].join('');
            window.open(instapaper_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_readitlater: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://getpocket.com/save';
            var readitlater_url = [
                url,
                '?url=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title'))
            ].join('');
            window.open(readitlater_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_tumblr: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://www.tumblr.com/share';
            var tumblr_url = [
                url,
                '?v=3&u=',
                encodeURIComponent(story.get('story_permalink')),
                '&t=',
                encodeURIComponent(story.get('story_title'))
            ].join('');
            window.open(tumblr_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_blogger: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://www.blogger.com/blog-this.g';
            var blogger_url = [
                url,
                '?n=',
                encodeURIComponent(story.get('story_title')),
                '&source=newsblur&b=',
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(blogger_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_delicious: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'http://www.delicious.com/save';
            var delicious_url = [
                url,
                '?v=6&url=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title'))
            ].join('');
            window.open(delicious_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_twitter: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://x.com/intent/post';
            var twitter_url = [
                url,
                '?text=',
                encodeURIComponent(story.get('story_title')),
                '&url=',
                encodeURIComponent(story.get('story_permalink')),
                '&via=NewsBlur'
            ].join('');
            window.open(twitter_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_facebook: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://www.facebook.com/sharer/sharer.php';
            var facebook_url = [
                url,
                '?u=',
                encodeURIComponent(story.get('story_permalink')),
                '&t=',
                encodeURIComponent(story.get('story_title'))
            ].join('');
            window.open(facebook_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_reddit: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://www.reddit.com/submit?';
            var reddit_url = [
                url,
                'url=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title'))
            ].join('');
            window.open(reddit_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_pinboard: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://pinboard.in/add?';
            var pinboard_url = [
                url,
                'url=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title')),
                '&tags=',
                encodeURIComponent(story.get('story_tags').join(', '))
            ].join('');
            window.open(pinboard_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_raindrop: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://app.raindrop.io/add?';
            var raindrop_url = [
                url,
                'link=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title')),
                '&tags=',
                encodeURIComponent(story.get('story_tags').join(', '))
            ].join('');
            window.open(raindrop_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_linkedin: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://www.linkedin.com/sharing/share-offsite/?url=';
            var linkedin_url = [
                url,
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(linkedin_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_whatsapp: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = [
                'https://api.whatsapp.com/send?text=',
                encodeURIComponent(story.get('story_title')),
                "%20",
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_bluesky: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = [
                'https://bsky.app/intent/compose?text=',
                encodeURIComponent(story.get('story_title')),
                "%20",
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_mastodon: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = [
                'https://mastodon.social/share?text=',
                encodeURIComponent(story.get('story_title')),
                "%20",
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_livejournal: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = [
                'http://www.livejournal.com/update.bml?subject=',
                encodeURIComponent(story.get('story_title')),
                "&event=",
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_hackernews: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = [
                'https://news.ycombinator.com/submitlink?t=',
                encodeURIComponent(story.get('story_title')),
                "&u=",
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_flipboard: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = [
                'https://share.flipboard.com/bookmarklet/popout?v=2&title=',
                encodeURIComponent(story.get('story_title')),
                "&url=",
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_lineme: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = [
                'https://social-plugins.line.me/lineit/share?url=',
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_copyurl: function (story_id) {
            // Copy story url to clipboard
            var story = this.model.get_story(story_id);
            navigator.clipboard.writeText(story.get('story_permalink'));
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
            var $thirdparty = $('.NB-menu-manage-story-thirdparty');
            $('.NB-menu-manage-title', $thirdparty).text(gettext('Copied URL'));
        },

        send_story_to_copytext: function (story_id) {
            // Copy story title to clipboard
            var story = this.model.get_story(story_id);
            var content_text = story.get('story_content');
            content_text = $(content_text).text();
            navigator.clipboard.writeText(story.get('story_title') + "\n\n" + story.get('story_permalink') + "\n\n" + content_text);
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
            var $thirdparty = $('.NB-menu-manage-story-thirdparty');
            $('.NB-menu-manage-title', $thirdparty).text(gettext('Copied text'));

        },

        send_story_to_print: function (story_id) {
            var story = this.model.get_story(story_id);
            var text_view = this.story_view == 'text';
            // Open /rss_feeds/print?story_id=story_id
            var url = '/reader/print?story_hash=' + story.get('story_hash');
            if (text_view) {
                url += '&text=true';
            }
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_telegram: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = [
                'https://telegram.me/share/url?url=',
                encodeURIComponent(story.get('story_permalink')),
                "&text=",
                encodeURIComponent(story.get('story_title'))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_pinterest: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://www.pinterest.com/pin/find/?';
            var pinterest_url = [
                url,
                'url=',
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(pinterest_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_buffer: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://bufferapp.com/add?source=newsblur&';
            var buffer_url = [
                url,
                'url=',
                encodeURIComponent(story.get('story_permalink')),
                '&text=',
                encodeURIComponent(story.get('story_title'))
            ].join('');
            window.open(buffer_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_diigo: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://www.diigo.com/post?';
            var url = [
                url,
                'url=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title')),
                '&tags=',
                encodeURIComponent(story.get('story_tags').join(', '))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_evernote: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://www.evernote.com/clip.action?';
            var url = [
                url,
                'url=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title')),
                '&tags=',
                encodeURIComponent(story.get('story_tags').join(', '))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_googleplus: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://plus.google.com/share';
            var googleplus_url = [
                url,
                '?url=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title')),
                '&tags=',
                encodeURIComponent(story.get('story_tags').join(', '))
            ].join('');
            window.open(googleplus_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_readwise: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://readwise.io/save?';
            var url = [
                url,
                'url=',
                encodeURIComponent(story.get('story_permalink')),
                '&title=',
                encodeURIComponent(story.get('story_title'))
            ].join('');
            window.open(url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_wallabag: function (story_id) {
            var story = this.model.get_story(story_id);
            var url = 'https://app.wallabag.it/bookmarklet?url=';
            var wallabag_url = [
                url,
                encodeURIComponent(story.get('story_permalink'))
            ].join('');
            window.open(wallabag_url, '_blank');
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        send_story_to_email: function (story) {
            // If story is a story_id (string), get the story object
            if (_.isString(story)) {
                story = this.model.get_story(story);
            }
            NEWSBLUR.reader_send_email = new NEWSBLUR.ReaderSendEmail(story);
            NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
        },

        // ===========
        // = Stories =
        // ===========

        load_page_of_feed_stories: function (options) {
            options = _.extend({}, { 'scroll_to_loadbar': true }, options);
            var $story_titles = this.$s.$story_titles;
            var feed_id = this.active_feed;
            var feed = this.model.get_feed(feed_id);

            // console.log(['load_page_of_feed_stories', this.flags['opening_feed'], this.counts['page']]);
            if (this.flags['opening_feed']) return;
            // reader.js: Briefing view has all stories already; no paging needed.
            if (this.flags['briefing_view']) return;

            this.flags['opening_feed'] = true;
            this.counts['page'] += 1;
            if (NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout') == 'full') {
                NEWSBLUR.app.story_list.show_loading(options);
            } else {
                NEWSBLUR.app.story_titles.show_loading(options);
            }

            if (this.active_feed == 'river:infrequent') options.infrequent = NEWSBLUR.assets.preference('infrequent_stories_per_month');

            if (this.flags['starred_view']) {
                this.model.fetch_starred_stories(this.counts['page'], this.flags['starred_tag'], !!this.flags['starred_highlights'], _.bind(this.post_open_starred_stories, this),
                    NEWSBLUR.app.taskbar_info.show_stories_error, false);
            } else if (this.active_feed == 'read') {
                this.model.fetch_read_stories(this.counts['page'], _.bind(this.post_open_read_stories, this),
                    NEWSBLUR.app.taskbar_info.show_stories_error, false);
            } else if (this.flags['timeless_view'] && this.is_timeless_feed()) {
                var loaded_hashes = NEWSBLUR.assets.stories.pluck('story_hash');
                this.model.fetch_timeless_stories(
                    this.active_feed,
                    this.counts['page'],
                    _.extend({}, this.timeless_state, { exclude_hashes: loaded_hashes }),
                    _.bind(this.post_open_timeless_stories, this),
                    _.bind(this._handle_timeless_stories_error, this),
                    false
                );
            } else if (this.flags['trending_view'] && this.active_feed && this.active_feed.indexOf('trending:') == 0) {
                this.model.fetch_trending_stories(this.active_feed,
                    this.counts['page'],
                    { 'trending_type': this.flags.trending_type },
                    _.bind(this.post_open_trending_stories, this),
                    NEWSBLUR.app.taskbar_info.show_stories_error, false);
            } else if (this.flags['social_view'] && _.contains(['river:blurblogs', 'river:global'], this.active_feed)) {
                this.model.fetch_river_blurblogs_stories(this.active_feed,
                    this.counts['page'],
                    { 'global': this.flags.global_blurblogs },
                    _.bind(this.post_open_river_blurblogs_stories, this),
                    NEWSBLUR.app.taskbar_info.show_stories_error, false);
            } else if (this.flags['social_view']) {
                this.model.fetch_social_stories(this.active_feed,
                    this.counts['page'], _.bind(this.post_open_social_stories, this),
                    NEWSBLUR.app.taskbar_info.show_stories_error, false);
            } else if (this.flags['river_view']) {
                this.model.fetch_river_stories(this.active_feed, this.cache['river_feeds_with_unreads'],
                    this.counts['page'], { 'infrequent': options.infrequent },
                    _.bind(this.post_open_river_stories, this),
                    NEWSBLUR.app.taskbar_info.show_stories_error, false);
            } else {
                this.model.load_feed(feed_id, this.counts['page'], false,
                    $.rescope(this.post_open_feed, this), NEWSBLUR.app.taskbar_info.show_stories_error);
            }
        },

        make_feed_title_in_stories: function (options) {
            NEWSBLUR.app.search_header.render();
            if (NEWSBLUR.app.mobile) NEWSBLUR.app.mobile.update_titles_bar();

            if ((this.flags.search || this.flags.searching)
                && NEWSBLUR.app.story_titles_header.search_has_focus()) {
                console.log(["make_feed_title_in_stories not destroying", this.flags.search]);
                return;
            }

            if (NEWSBLUR.app.story_titles_header) {
                NEWSBLUR.app.story_titles_header.remove();
            }

            NEWSBLUR.app.story_titles_header.render({
                feed_id: this.active_feed,
                layout: NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')
            });
        },

        feed_title: function (feed_id) {
            if (!feed_id) {
                feed_id = this.active_feed;
            }
            var feed_title;

            if (feed_id == 'archive') {
                feed_title = gettext("Archive");
            } else if (feed_id == 'river:') {
                feed_title = gettext("All Site Stories");
            } else if (feed_id == 'river:global') {
                feed_title = gettext("Global Shared Stories");
            } else if (feed_id == 'trending:well_read') {
                feed_title = gettext("Widely Read Stories");
            } else if (feed_id == 'trending:long_reads') {
                feed_title = gettext("Long Reads");
            } else if (feed_id == 'trending:good_reads') {
                feed_title = gettext("Good Reads");
            } else if (feed_id == 'trending:timeless_reads') {
                feed_title = gettext("Timeless Reads");
            } else if (_.string.startsWith(feed_id, 'timeless:')) {
                var slug = feed_id.replace('timeless:', '');
                var safe_theme_name = this._timeless_theme_name(slug);
                feed_title = safe_theme_name ? (gettext("Timeless Reads") + " · " + safe_theme_name) : gettext("Timeless Reads");
            } else if (feed_id == 'river:blurblogs') {
                feed_title = gettext("All Shared Stories");
            } else if (feed_id == 'river:infrequent') {
                feed_title = gettext("Infrequent Site Stories");
            } else if (feed_id == 'river:daily-briefing') {
                feed_title = gettext("Daily Briefing");
            } else if (_.string.startsWith(feed_id, 'river:')) {
                var feed = NEWSBLUR.assets.get_feed(feed_id);
                if (!feed) return;
                feed_title = feed.get('folder_title');
            } else if (feed_id == "read") {
                feed_title = gettext("Read Stories");
            } else if (feed_id == "team:foryou") {
                feed_title = gettext("For you");
            } else if (feed_id == "team:must_read") {
                feed_title = gettext("Must read");
            } else if (feed_id == "team:board") {
                feed_title = this.flags['team_board_tag'] ?
                    interpolate(gettext('Saved by the team - %(tag)s'), { tag: this.flags['team_board_tag'] }, true) :
                    gettext("Saved by the team");
            } else if (feed_id == "team:shares") {
                feed_title = gettext("Shared by the team");
            } else if (feed_id == 'starred-highlights') {
                feed_title = gettext("Saved Stories") + " - " + gettext("Highlights");
            } else if (_.string.startsWith(feed_id, 'starred')) {
                feed_title = gettext("Saved Stories");
                var tag = feed_id.replace('starred:', '');
                var model = NEWSBLUR.assets.starred_feeds.detect(function (feed) {
                    return !feed.get('is_highlights') && (feed.tag_slug() == tag || feed.get('tag') == tag);
                });
                if (model && model.get('tag')) {
                    feed_title = feed_title + " - " + model.get('tag');
                } else if (model && model.get('feed_title')) {
                    feed_title = feed_title + " - " + model.get('feed_title');
                } else if (feed_id == 'starred:highlights') {
                    feed_title = feed_title + " - " + gettext("Highlights");
                }
            } else if (_.string.startsWith(feed_id, 'feed:') || _.isNumber(feed_id)) {
                if (!_.isNumber(feed_id)) {
                    feed_id = parseInt(feed_id.replace('feed:', ''), 10);
                }
                var feed = NEWSBLUR.assets.get_feed(feed_id);
                if (!feed) return;

                feed_title = feed.get('feed_title');
            } else if (_.string.startsWith(feed_id, 'social:')) {
                var feed = NEWSBLUR.assets.get_feed(feed_id);
                if (!feed) return;

                feed_title = feed.get('feed_title');
            } else if (_.string.startsWith(feed_id, 'search:')) {
                var feed = NEWSBLUR.assets.get_feed(feed_id);
                if (!feed) return;

                feed_title = feed.get('feed_title');
            }

            if (this.flags['tryfeed_title'] && this.flags['showing_feed_in_tryfeed_view']) {
                feed_title = this.flags['tryfeed_title'];
            }

            return feed_title;
        },

        open_feed_intelligence_modal: function (score, feed_id, feed_loaded) {
            feed_id = feed_id || this.active_feed;

            if (feed_id) {
                NEWSBLUR.classifier = new NEWSBLUR.ReaderClassifierFeed(feed_id, {
                    'score': score,
                    'feed_loaded': feed_loaded
                });
            }
        },

        open_trainer_modal: function (score) {
            var feed_id = this.active_feed;

            // NEWSBLUR.classifier = new NEWSBLUR.ReaderClassifierFeed(feed_id, {'score': score});
            NEWSBLUR.classifier = new NEWSBLUR.ReaderClassifierTrainer({ 'score': score });
        },

        // reader.js: "Back to trainer" from the classifier filter banner. Reopens the
        // trainer the reader left, opened the same way, and hands it the snapshot from
        // make_matching_view_snapshot in reader_classifier.js to restore its tab and place.
        reopen_trainer: function (snapshot) {
            var options = _.extend({}, snapshot.options, { restore: snapshot });

            if (snapshot.kind === 'story') {
                NEWSBLUR.classifier = new NEWSBLUR.ReaderClassifierStory(snapshot.story_id, snapshot.feed_id, options);
            } else if (snapshot.kind === 'feed') {
                NEWSBLUR.classifier = new NEWSBLUR.ReaderClassifierFeed(snapshot.feed_id, options);
            } else {
                NEWSBLUR.classifier = new NEWSBLUR.ReaderClassifierTrainer(options);
            }
        },

        open_friends_modal: function () {
            NEWSBLUR.assets.preference('has_found_friends', true);
            NEWSBLUR.reader.check_hide_getting_started();

            NEWSBLUR.intro = new NEWSBLUR.ReaderIntro({ 'page': 3 });
        },

        open_profile_editor_modal: function () {
            NEWSBLUR.reader_profile_editor = new NEWSBLUR.ReaderProfileEditor();
        },

        open_recommend_modal: function (feed_id) {
            NEWSBLUR.recommend_feed = new NEWSBLUR.ReaderRecommendFeed(feed_id);
        },

        open_features_modal: function (options) {
            NEWSBLUR.features = new NEWSBLUR.ReaderFeatures(options);
        },

        open_intro_modal: function (options) {
            NEWSBLUR.intro = new NEWSBLUR.ReaderIntro(options);
        },

        open_language_modal: function (options) {
            NEWSBLUR.language_modal = new NEWSBLUR.ReaderLanguage(options);
        },

        open_user_admin_modal: function (options) {
            $.modal.close(function () {
                NEWSBLUR.user_admin = new NEWSBLUR.ReaderUserAdmin(options);
            });
        },

        open_story_options_popover: function () {
            NEWSBLUR.Appearance.open_taskbar_menu(this.$s.$taskbar_options);
        },

        show_authentication_lost: function () {
            NEWSBLUR.auth_lost = new NEWSBLUR.ReaderAuthLost();
        },

        check_hide_getting_started: function (force) {
            var feeds = this.model.preference('has_setup_feeds');
            var friends = this.model.preference('has_found_friends');
            var trained = this.model.preference('has_trained_intelligence');

            if (force ||
                (friends && trained && feeds)) {
                var $gettingstarted = $('.NB-module-gettingstarted');
                $gettingstarted.animate({
                    'opacity': 0
                }, {
                    'duration': 380,
                    'complete': function () {
                        $gettingstarted.slideUp(350);
                    }
                });
                this.model.preference('hide_getting_started', true);
            } else {
                var $progress = $(".NB-intro-progress");
                var $sites = $('.NB-intro-goal-sites');
                var $findfriends = $('.NB-intro-goal-friends');
                var $trainer = $('.NB-intro-goal-train');

                $sites.toggleClass('NB-done', feeds);
                $findfriends.toggleClass('NB-done', friends);
                $trainer.toggleClass('NB-done', trained);

                $sites.toggleClass('NB-not-done', !feeds);
                $findfriends.toggleClass('NB-not-done', !friends);
                $trainer.toggleClass('NB-not-done', !trained);

                $(".bar-first", $progress).toggleClass('bar-striped', !feeds);
                $(".bar-second", $progress).toggleClass('bar-striped', !friends);
            }
        },

        hide_trial_module: function () {
            var $trial = $('.NB-module-trial-offer');
            $trial.animate({
                'opacity': 0
            }, {
                'duration': 380,
                'complete': function () {
                    $trial.slideUp(350);
                }
            });
            this.model.preference('hide_trial_module', true);
        },

        // ==========================
        // = Story Pane - Feed View =
        // ==========================

        apply_story_styling: function (reset_stories) {
            var $body = this.$s.$body;
            $body.removeClass('NB-theme-sans-serif')
                .removeClass('NB-theme-serif')
                .removeClass('NB-theme-gotham')
                .removeClass('NB-theme-sentinel')
                .removeClass('NB-theme-whitney')
                .removeClass('NB-theme-chronicle');
            $body.addClass('NB-theme-' + NEWSBLUR.Preferences['story_styling']);

            $body.removeClass('NB-theme-size-xs')
                .removeClass('NB-theme-size-s')
                .removeClass('NB-theme-size-m')
                .removeClass('NB-theme-size-l')
                .removeClass('NB-theme-size-xl');
            $body.addClass('NB-theme-size-' + NEWSBLUR.Preferences['story_size']);
            $body.removeClass('NB-theme-feed-size-xs')
                .removeClass('NB-theme-feed-size-s')
                .removeClass('NB-theme-feed-size-m')
                .removeClass('NB-theme-feed-size-l')
                .removeClass('NB-theme-feed-size-xl');
            // reader.js: story titles and the feed list are sized and spaced separately. Story titles
            // (and the dashboard) use the NB-theme-feed-size-* and NB-density-* classes; the feed
            // list has its own NB-feedlist-size-* and NB-feedlist-density-*. An account that has
            // never set the story titles' own values keeps using the feed list's.
            var title_size = (NEWSBLUR.Appearance && NEWSBLUR.Appearance.linear_pref('story_title_size')) ||
                NEWSBLUR.Preferences['story_title_size'] || NEWSBLUR.Preferences['feed_size'];
            var title_density = (NEWSBLUR.Appearance && NEWSBLUR.Appearance.linear_pref('story_title_density')) ||
                NEWSBLUR.Preferences['story_title_density'] || NEWSBLUR.Preferences['density'];
            $body.addClass('NB-theme-feed-size-' + title_size);
            _.each(['xs', 's', 'm', 'l', 'xl'], function (size) {
                $body.toggleClass('NB-feedlist-size-' + size, size == NEWSBLUR.Preferences['feed_size']);
            });
            _.each(['tight', 'compact', 'comfortable', 'roomy', 'airy'], function (density) {
                $body.toggleClass('NB-feedlist-density-' + density, density == NEWSBLUR.Preferences['density']);
            });
            $body.removeClass('NB-theme-feed-font-whitney')
                .removeClass('NB-theme-feed-font-lucida')
                .removeClass('NB-theme-feed-font-gotham');
            $body.addClass('NB-theme-feed-font-' + NEWSBLUR.Preferences['feed_font']);

            $body.removeClass('NB-line-spacing-xs')
                .removeClass('NB-line-spacing-s')
                .removeClass('NB-line-spacing-m')
                .removeClass('NB-line-spacing-l')
                .removeClass('NB-line-spacing-xl');
            $body.addClass('NB-line-spacing-' + NEWSBLUR.Preferences['story_line_spacing']);

            _.each(['tight', 'compact', 'comfortable', 'roomy', 'airy'], function (density) {
                $body.toggleClass('NB-density-' + density, density == title_density);
            });

            // reader.js: List style (Stacked or Single line), drawn by css/reader/story_titles.css.
            var list_style = (NEWSBLUR.Appearance && NEWSBLUR.Appearance.linear_pref('list_style')) ||
                NEWSBLUR.Preferences['list_style'];
            $body.toggleClass('NB-list-style-single', list_style == 'single');

            var content_preview = (NEWSBLUR.Appearance && NEWSBLUR.Appearance.linear_pref('show_content_preview')) ||
                NEWSBLUR.Preferences['show_content_preview'];
            $body.removeClass('NB-content-preview-title')
                .removeClass('NB-content-preview-small')
                .removeClass('NB-content-preview-medium')
                .removeClass('NB-content-preview-large');
            $body.addClass('NB-content-preview-' + content_preview);

            var image_preview = (NEWSBLUR.Appearance && NEWSBLUR.Appearance.linear_pref('image_preview')) ||
                NEWSBLUR.Preferences['image_preview'];
            $body.removeClass('NB-image-preview-none')
                .removeClass('NB-image-preview-small-left')
                .removeClass('NB-image-preview-small-right')
                .removeClass('NB-image-preview-large-left')
                .removeClass('NB-image-preview-large-right');
            $body.addClass('NB-image-preview-' + image_preview);

            // reader.js: the newer appearance settings of the Feeds, Story titles and Style menus.
            NEWSBLUR.Appearance.apply();

            if (reset_stories) {
                this.show_story_titles_above_intelligence_level({ 'animate': true, 'follow': true });
                NEWSBLUR.app.dashboard_rivers.left.redraw();
                NEWSBLUR.app.dashboard_rivers.right.redraw();
                NEWSBLUR.app.story_titles.render({ "immediate": true });
                this.switch_story_layout(null, true);
            }

            this.load_theme();
        },

        // ===================
        // = Taskbar - Story =
        // ===================

        switch_taskbar_view: function (view, options) {
            options = options || {};
            var self = this;
            var feed_id = this.active_story_view();
            var feed = this.model.get_feed(feed_id);
            view = view || this.story_view;
            // NEWSBLUR.log(['switch_taskbar_view', view, options.skip_save_type, feed]);

            if (view == 'page' && feed && feed.get('has_exception') &&
                feed.get('exception_type') == 'page') {
                this.open_feed_exception_modal();
                return;
            } else if (_.contains(['page', 'story'], view) &&
                feed && (feed.get('disabled_page') ||
                    NEWSBLUR.utils.is_url_iframe_buster(feed.get('feed_link')))) {
                view = 'feed';
            } else if ($('.task_view_' + view).hasClass('NB-disabled') ||
                $('.task_view_' + view).hasClass('NB-hidden')) {
                return;
            } else if (_.contains(['list', 'grid', 'magazine'],
                NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')) &&
                _.contains(['page', 'story'], view)) {
                view = 'feed';
                // reader.js: a phone (views/mobile_layout_view.js) reads split feeds as lists, so
                // this fallback must not overwrite the Original or Story view saved on desktop.
                if (this.flags.mobile) options.skip_save_view = true;
            }

            var $taskbar_buttons = $('.NB-taskbar-view .NB-taskbar-button');
            var $feed_view = this.$s.$feed_view;
            var $to_feed_arrow = $('.NB-taskbar .NB-task-view-to-feed-arrow');
            var $to_story_arrow = $('.NB-taskbar .NB-task-view-to-story-arrow');
            var $to_text_arrow = $('.NB-taskbar .NB-task-view-to-text-arrow');

            if (!options.skip_save_type && !options.skip_save_view && this.story_view != view) {
                this.model.view_setting(feed_id, { 'view': view });
            }

            if (NEWSBLUR.app.taskbar_info) NEWSBLUR.app.taskbar_info.hide_stories_error();
            $to_feed_arrow.hide();
            $to_story_arrow.hide();
            $to_text_arrow.hide();
            this.flags['page_view_showing_feed_view'] = false;
            this.flags['feed_view_showing_story_view'] = false;
            this.flags['temporary_story_view'] = false;
            if (options.skip_save_type == 'page') {
                $to_feed_arrow.show();
                this.flags['page_view_showing_feed_view'] = true;
            } else if (options.skip_save_type == 'story') {
                $to_story_arrow.show();
                this.flags['feed_view_showing_story_view'] = true;
            } else if (options.skip_save_type == 'text') {
                $to_text_arrow.show();
                this.flags['temporary_story_view'] = true;
            } else {
                $taskbar_buttons.removeClass('NB-active');
                $('.NB-taskbar-button.task_view_' + view).addClass('NB-active');
                this.story_view = view;
            }

            this.flags.scrolling_by_selecting_story_title = true;
            clearInterval(this.locks.scrolling);
            this.locks.scrolling = setTimeout(function () {
                self.flags.scrolling_by_selecting_story_title = false;
            }, 550);
            if (view == 'page') {
                // NEWSBLUR.log(["iframe_prevented_from_loading", this.flags['iframe_prevented_from_loading']]);
                if (NEWSBLUR.app.original_tab_view) {
                    if (this.flags['iframe_prevented_from_loading']) {
                        NEWSBLUR.app.original_tab_view.load_feed_iframe();
                    }
                    NEWSBLUR.app.original_tab_view.scroll_to_selected_story(this.active_story, {
                        immediate: true,
                        only_if_hidden: options.resize
                    });
                }

                this.position_story_pane('page', options);
            } else if (view == 'feed') {
                if (NEWSBLUR.app.story_list) {
                    NEWSBLUR.app.story_list.scroll_to_selected_story(this.active_story, {
                        immediate: true,
                        only_if_hidden: options.resize
                    });
                    NEWSBLUR.app.story_list.show_stories_preference_in_feed_view();
                }
                if (NEWSBLUR.app.story_titles) {
                    NEWSBLUR.app.story_titles.scroll_to_selected_story(this.active_story);
                }

                this.position_story_pane('feed', options);

                if (NEWSBLUR.app.story_list) {
                    NEWSBLUR.app.story_list.reset_story_positions();
                }
                if (!options.resize && this.active_story &&
                    _.contains(['list', 'grid', 'magazine'],
                        NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                    if (NEWSBLUR.app.text_tab_view) NEWSBLUR.app.text_tab_view.unload();
                    if (this.active_story.get('selected')) {
                        this.active_story.story_title_view.render_inline_story_detail();
                    }
                }
            } else if (view == 'text') {
                if (NEWSBLUR.app.story_titles) {
                    NEWSBLUR.app.story_titles.scroll_to_selected_story(this.active_story);
                }

                this.position_story_pane('text', options);
                if (_.contains(['split', 'full'],
                    NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                    if (NEWSBLUR.app.text_tab_view) {
                        NEWSBLUR.app.text_tab_view.fetch_and_render();
                        if (!this.active_story) {
                            NEWSBLUR.app.text_tab_view.show_explainer_single_story_mode();
                        }
                    }
                } else if (!options.resize && this.active_story &&
                    this.active_story.get('selected') &&
                    _.contains(['list', 'grid', 'magazine'],
                        NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                    this.active_story.story_title_view.render_inline_story_detail();
                }
            } else if (view == 'story') {
                this.position_story_pane('story', options);
                if (NEWSBLUR.app.story_tab_view) {
                    if (!this.active_story) {
                        NEWSBLUR.app.story_tab_view.show_explainer_single_story_mode();
                    } else if (!options.resize) {
                        NEWSBLUR.app.story_tab_view.open_story();
                    }
                }
            }

            if (!options.resize && NEWSBLUR.Appearance) NEWSBLUR.Appearance.refresh_story_controls();

            this.setup_mousemove_on_views();
            // reader.js keeps persistent navigation still between stories, revealing only new or changed controls.
            if (NEWSBLUR.motion && NEWSBLUR.motion.feedbar_parts && this.$s.$feedbar) {
                NEWSBLUR.motion.feedbar_parts(this.$s.$feedbar[0]);
            }
            if (NEWSBLUR.motion && NEWSBLUR.motion.watch_parts && this.$s.$story_taskbar) {
                NEWSBLUR.motion.watch_parts(this.$s.$story_taskbar[0], '.NB-taskbar-button, .NB-taskbar-options');
            }
        },

        switch_taskbar_view_direction: function (direction) {
            var $active = $('.NB-taskbar-view .NB-active');
            var view;

            if (_.contains(['list', 'grid', 'magazine'],
                NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                if (direction == -1) {
                    if ($active.hasClass('task_view_feed')) {
                        // view = 'page';
                    } else if ($active.hasClass('task_view_text')) {
                        view = 'feed';
                    }
                } else if (direction == 1) {
                    if ($active.hasClass('task_view_feed')) {
                        view = 'text';
                    } else if ($active.hasClass('task_view_text')) {
                        // view = 'story';
                    }
                }
            } else {
                if (direction == -1) {
                    if ($active.hasClass('task_view_page')) {
                        // view = 'page';
                    } else if ($active.hasClass('task_view_feed')) {
                        view = 'page';
                    } else if ($active.hasClass('task_view_text')) {
                        view = 'feed';
                    } else if ($active.hasClass('task_view_story')) {
                        view = 'text';
                    }
                } else if (direction == 1) {
                    if ($active.hasClass('task_view_page')) {
                        view = 'feed';
                    } else if ($active.hasClass('task_view_feed')) {
                        view = 'text';
                    } else if ($active.hasClass('task_view_text')) {
                        view = 'story';
                    } else if ($active.hasClass('task_view_story')) {
                        // view = 'text';
                    }
                }
            }

            if (view) {
                // reader.js: stepping between views by keyboard is a choice made by hand, so the pane slides.
                this.switch_taskbar_view(view, { slide: true });
            }
        },

        // ===================
        // = Taskbar - Feeds =
        // ===================

        open_add_feed_modal: function (options) {
            clearInterval(this.flags['bouncing_callout']);
            $.modal.close();

            if (NEWSBLUR.Globals.is_anonymous && NEWSBLUR.welcome) {
                NEWSBLUR.welcome.show_signin_form();
            } else {
                NEWSBLUR.add_feed = NEWSBLUR.ReaderAddFeed.create(options);
            }
        },

        open_manage_feed_modal: function (feed_id) {
            feed_id = feed_id || this.active_feed;

            NEWSBLUR.manage_feed = new NEWSBLUR.ReaderManageFeed(feed_id);
        },

        open_mark_read_modal: function (options) {
            NEWSBLUR.mark_read = new NEWSBLUR.ReaderMarkRead(options);
        },

        open_keyboard_shortcuts_modal: function (options) {
            if (NEWSBLUR.KeyboardShortcuts && NEWSBLUR.KeyboardShortcuts.is_keyboard_modal_open()) {
                $.modal.close();
                return;
            }
            NEWSBLUR.keyboard = new NEWSBLUR.ReaderKeyboard(options);
        },

        open_goodies_modal: function () {
            NEWSBLUR.goodies = new NEWSBLUR.ReaderGoodies();
        },

        open_faq_modal: function (options) {
            NEWSBLUR.faq = new NEWSBLUR.ReaderFaq(options);
        },

        open_referrals_modal: function (options) {
            NEWSBLUR.referrals = new NEWSBLUR.ReaderReferrals(options);
        },

        open_notifications_modal: function (feed_id) {
            NEWSBLUR.notifications = new NEWSBLUR.ReaderNotifications(feed_id);
        },

        open_newsletters_modal: function () {
            NEWSBLUR.newsletters = new NEWSBLUR.ReaderNewsletters();
        },

        open_facebook_modal: function () {
            NEWSBLUR.facebook_dialog = new NEWSBLUR.ReaderFacebook(this.active_story.get('story_permalink'), this.active_story.get('shared_comments'));
        },

        open_preferences_modal: function (options) {
            NEWSBLUR.preferences = new NEWSBLUR.ReaderPreferences(options);
        },

        open_account_modal: function (options) {
            NEWSBLUR.account = new NEWSBLUR.ReaderAccount(options);
        },

        // reader.js: the team dialog (reader_team.js). options.team_purchase is why a team purchase was refused,
        // options.tab the tab to open.
        open_team_modal: function (options) {
            NEWSBLUR.team_dialog = new NEWSBLUR.ReaderTeam(options);
        },

        // reader.js: "What relevance has learned" (reader_relevance.js), for an account with relevance
        // (common/relevance_press.js has_plan). Without it nothing opens and nothing is asked, as the manage menus
        // leave out what a plan doesn't include. options.tab (interests, votes, taught or sites) and options.scope
        // (personal or team) choose where it opens. Returns whether it opened.
        open_relevance_modal: function (options) {
            if (!NEWSBLUR.relevance_press || !NEWSBLUR.relevance_press.has_plan(NEWSBLUR.Globals)) return false;
            NEWSBLUR.relevance_dialog = new NEWSBLUR.ReaderRelevance(options);
            return true;
        },

        open_feedchooser_modal: function (options) {
            NEWSBLUR.feedchooser = new NEWSBLUR.ReaderFeedchooser(options);
        },

        get_premium_menu_title: function () {
            if (NEWSBLUR.Globals.is_pro) {
                return gettext('Premium Pro Account');
            } else if (NEWSBLUR.Globals.is_archive) {
                return gettext('Upgrade to Premium Pro');
            } else if (NEWSBLUR.Globals.is_premium) {
                return gettext('Upgrade to Archive or Pro');
            } else {
                return gettext('Upgrade to Premium');
            }
        },

        open_premium_upgrade_modal: function (options) {
            NEWSBLUR.premium_upgrade = new NEWSBLUR.ReaderPremiumUpgrade(options);
        },

        start_premium_trial: function () {
            var $button = $('.NB-module-trial-offer-button');
            $button.addClass('NB-disabled').text(gettext('Starting trial...'));
            window.location.href = '/profile/activate_premium_trial';
        },

        open_organizer_modal: function (options) {
            NEWSBLUR.organizer = new NEWSBLUR.ReaderOrganizer(options);
        },

        open_feed_exception_modal: function (feed_id, options) {
            feed_id = feed_id || this.active_feed;

            NEWSBLUR.feed_exception = new NEWSBLUR.ReaderFeedException(feed_id, options);
        },

        open_tag_settings_modal: function (feed_id) {
            NEWSBLUR.tag_settings = new NEWSBLUR.ReaderTagSettings(feed_id);
        },

        open_feed_statistics_modal: function (feed_id) {
            feed_id = feed_id || this.active_feed;

            NEWSBLUR.statistics = new NEWSBLUR.ReaderStatistics(feed_id);
        },

        open_ask_ai_menu: function (story_id) {
            story_id = story_id || this.active_story && this.active_story.id;
            if (!story_id) return;

            var story = this.model.get_story(story_id);
            if (!story) return;

            var story_view = story.latest_story_detail_view;
            if (!story_view) {
                console.log(['No story view found for Ask AI menu', story]);
                return;
            }

            // Call show_ask_ai_menu on the story view
            // Create a fake event object since the function expects one
            var fake_event = {
                preventDefault: function () { },
                stopPropagation: function () { }
            };
            story_view.show_ask_ai_menu(fake_event);
        },

        // reader.js: Listen reads a story aloud through the sidebar media player
        // (media_player_view.js, apps/listen). Toggles play/pause when it's the story playing.
        toggle_listen: function (story) {
            if (!story) story = this.active_story;
            if (story && !story.get) story = this.model.get_story(story);
            if (!story || !NEWSBLUR.app.media_player) return;
            NEWSBLUR.app.media_player.listen_to_story(story);
        },

        open_ask_ai_pane: function (story, question_id, custom_question, transcription_error, model, thinking) {
            var story_view = story.latest_story_detail_view;
            if (!story_view) {
                console.log(['No story view found for Ask AI', story]);
                return;
            }

            var $story_el = story_view.$el;
            var $positioning_wrapper = $story_el.find('.NB-story-content-positioning-wrapper');

            if (!$positioning_wrapper.length) {
                console.log(['No positioning wrapper found for Ask AI', story]);
                return;
            }

            var ask_ai_pane = new NEWSBLUR.Views.StoryAskAiView({
                story: story,
                question_id: question_id || 'custom',
                custom_question: custom_question,
                transcription_error: transcription_error,
                model: model,
                thinking: thinking,
                inline: true
            });

            // Find the last Ask AI section in this story, or append inside positioning wrapper
            var $existing_ask_ai = $positioning_wrapper.find('.NB-story-ask-ai-inline').last();
            if ($existing_ask_ai.length) {
                $existing_ask_ai.after(ask_ai_pane.render().$el);
            } else {
                $positioning_wrapper.append(ask_ai_pane.render().$el);
            }

            // Smooth scroll to bring the new Ask AI section into view
            _.delay(function () {
                var $new_ask_ai_el = $story_el.find('.NB-story-ask-ai-inline').last();
                if ($new_ask_ai_el.length) {
                    $new_ask_ai_el[0].scrollIntoView({
                        behavior: 'smooth',
                        block: 'nearest',
                        inline: 'nearest'
                    });
                }
            }, 100);
        },

        close_ask_ai_pane: function () {
            $('.NB-story-ask-ai-inline').fadeOut(200, function () {
                $(this).remove();
            });
            if (this.ask_ai_pane) {
                this.ask_ai_pane.remove();
                this.ask_ai_pane = null;
            }
        },

        open_social_profile_modal: function (user_id) {
            if (!user_id) user_id = NEWSBLUR.Globals.user_id;
            if (_.string.contains(user_id, 'social:')) {
                user_id = parseInt(user_id.replace('social:', ''), 10);
            }
            NEWSBLUR.social_profile = new NEWSBLUR.ReaderSocialProfile(user_id);
        },

        close_social_profile: function () {
            if (NEWSBLUR.social_profile) {
                NEWSBLUR.social_profile.close();
            }
        },

        switch_feed_font: function (feed_font) {
            NEWSBLUR.Appearance.pin_inherited('feed_font');
            this.model.preference('feed_font', feed_font);
            this.apply_story_styling();
        },

        switch_feed_font_size: function (feed_size) {
            NEWSBLUR.Appearance.pin_inherited('feed_size');
            this.model.preference('feed_size', feed_size);
            this.apply_story_styling();
        },

        switch_density: function (density) {
            NEWSBLUR.Appearance.pin_inherited('density');
            this.model.preference('density', density);
            this.apply_story_styling();
        },

        switch_theme: function (theme) {
            // reader.js: Auto switches between the last light pick and the last dark pick
            // (assetmodel.js theme), so each side's variant is saved along with the theme itself.
            var preferences = { 'theme': theme };
            if (theme == 'light' || theme == 'sepia') {
                preferences['theme_light'] = theme;
            } else if (theme == 'dark' || theme == 'gray') {
                preferences['theme_dark'] = theme;
            }
            var changed = _.any(preferences, function (value, preference) {
                return NEWSBLUR.Preferences[preference] != value;
            });
            if (changed && NEWSBLUR.Globals.is_authenticated) {
                this.model.save_preferences(preferences);
            } else {
                _.extend(NEWSBLUR.Preferences, preferences);
            }
            this.apply_story_styling();
        },

        // reader.js: choose which light theme or which dark theme Auto switches to, without leaving
        // whatever theme is showing now (reader_preferences.js make_theme_chooser).
        switch_auto_theme: function (theme) {
            var preference = (theme == 'light' || theme == 'sepia') ? 'theme_light' : 'theme_dark';
            this.model.preference(preference, theme);
            this.apply_story_styling();
        },

        load_theme: function () {
            var theme = NEWSBLUR.assets.theme();
            var auto_theme = NEWSBLUR.assets.preference('theme'); // Add auto

            if (!this.flags.watching_system_theme && window.matchMedia) {
                var darkMediaQuery = window.matchMedia('(prefers-color-scheme: dark)');

                try {
                    // Chrome & Firefox
                    darkMediaQuery.addEventListener('change', _.bind(function (e) {
                        console.log(['Chrome/FF switching themes', e]);
                        this.load_theme();
                    }, this));
                } catch (e1) {
                    try {
                        // Safari
                        darkMediaQuery.addListener(_.bind(function (e) {
                            console.log(['Safari switching themes', e]);
                            this.load_theme();
                        }, this));
                    } catch (e2) {
                        console.error(e2);
                    }
                }
                this.flags.watching_system_theme = true;
            }

            // Select theme options in manage menu on the dashboard
            $('.NB-theme-option').removeClass('NB-active');
            $('.NB-options-theme-' + auto_theme).addClass('NB-active');

            // reader.js: the page fades from one theme to the next (reader_utils.js switch_theme_classes),
            // except as it first loads and when animations are turned off.
            var animate = !!this.flags['theme_loaded'] && !$("body").hasClass('NB-no-animations');
            this.flags['theme_loaded'] = true;

            // reader.js: gray is the dark theme with its palette swapped (css/reader/graymode.css), so it
            // carries NB-dark too. Sepia restyles the light theme (css/reader/sepiamode.css).
            NEWSBLUR.utils.switch_theme_classes({
                'NB-dark': theme == 'dark' || theme == 'gray',
                'NB-gray': theme == 'gray',
                'NB-sepia': theme == 'sepia'
            }, animate);
        },

        close_interactions_popover: function () {
            NEWSBLUR.InteractionsPopover.close();
        },

        toggle_sidebar: function () {
            if (this.flags['sidebar_closed']) {
                this.open_sidebar();
                return true;
            } else {
                this.close_sidebar();
                return false;
            }
        },

        close_sidebar: function () {
            this.layout.outerLayout.hide(NEWSBLUR.utils.layout_edge('west'));
            this.resize_window();
            this.flags['sidebar_closed'] = true;
            NEWSBLUR.app.story_titles_header.watch_toggled_sidebar();
        },

        open_sidebar: function () {
            this.layout.outerLayout.open(NEWSBLUR.utils.layout_edge('west'));
            this.resize_window();
            this.flags['sidebar_closed'] = false;
            NEWSBLUR.app.story_titles_header.watch_toggled_sidebar();
        },

        toggle_story_titles_pane: function (update_layout) {
            if (this.flags['story_titles_closed']) {
                this.open_story_titles_pane(update_layout === true);
            } else {
                this.close_story_titles_pane(update_layout === true);
            }
        },

        close_story_titles_pane: function (update_layout) {
            // reader.js: layout_edge maps the side-by-side titles pane to the east pane in RTL.
            var story_anchor = NEWSBLUR.utils.layout_edge(this.model.preference('story_pane_anchor'));
            if (update_layout) {
                var no_animation = this.flags['archive_view'] || this.flags['add_site_view'];
                NEWSBLUR.reader.layout.contentLayout.hide(story_anchor, no_animation);
            }
            this.resize_window();
            this.flags['story_titles_closed'] = true;
        },

        open_story_titles_pane: function (update_layout) {
            // reader.js: layout_edge maps the side-by-side titles pane to the east pane in RTL.
            var story_anchor = NEWSBLUR.utils.layout_edge(this.model.preference('story_pane_anchor'));
            if (update_layout) {
                var no_animation = this.flags['archive_view'] || this.flags['add_site_view'];
                NEWSBLUR.reader.layout.contentLayout.open(story_anchor, no_animation);
            }
            this.resize_window();
            this.flags['story_titles_closed'] = false;
            _.defer(function () {
                NEWSBLUR.app.story_titles.scroll_to_selected_story();
            });
        },

        // =======================
        // = Sidebar Manage Menu =
        // =======================

        make_manage_menu: function (type, feed_id, story_id, inverse, $item) {
            var $manage_menu;
            // NEWSBLUR.log(["make_manage_menu", type, feed_id, story_id, inverse, $item]);

            // reader.js: a teammate's team rows get the team's menus, and a manager's own rows gain Move to team
            // (common/team_feed_list.js menu). On no team this is null and every menu is the reader's own.
            var team_place = (type == 'feed' || type == 'folder') && this.team_menu_place(type, feed_id, $item);
            var team_menu = team_place && NEWSBLUR.team_feed_list.menu(type, team_place);
            if (team_menu && team_menu.items) {
                return this.make_team_manage_menu(type, feed_id, $item, team_place, team_menu.items);
            }

            if (type == 'site') {
                var show_chooser = !NEWSBLUR.Globals.is_premium && NEWSBLUR.Globals.is_authenticated;
                var small_screen = !!(window.matchMedia && NEWSBLUR.mobile_utils &&
                    window.matchMedia(NEWSBLUR.mobile_utils.MEDIA_QUERY).matches);
                var in_mobile_mode = !!(NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.is_active());
                $manage_menu = $.make('ul', { className: 'NB-menu-manage' }, [
                    $.make('li', { className: 'NB-menu-manage-site-info' }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('span', { className: 'NB-menu-manage-title' }, gettext("Manage NewsBlur"))
                    ]).corner('top 8px').corner('bottom 0px'),
                    $.make('li', { className: 'NB-menu-separator' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-mark-read NB-menu-manage-site-mark-read', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark everything read / unread')),
                        $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('Choose how many days back'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-trainer', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Intelligence Trainer')),
                        $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('Accurate filters are happy filters'))
                    ]),
                    // reader.js: beside the trainer, since both are about what decides which stories come first.
                    // templates/reader/manage_module.xhtml lists the same item for the dashboard.
                    (NEWSBLUR.relevance_press && NEWSBLUR.relevance_press.has_plan(NEWSBLUR.Globals) && $.make('li', { className: 'NB-menu-item NB-menu-manage-relevance', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Relevance')),
                        $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('What relevance has learned'))
                    ])),
                    (show_chooser && $.make('li', { className: 'NB-menu-item NB-menu-manage-feedchooser', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, NEWSBLUR.Globals.max_feed_limit ?
                            interpolate(ngettext("Choose Your %(count)s site", "Choose Your %(count)s sites", NEWSBLUR.Globals.max_feed_limit), {count: Inflector.commas(NEWSBLUR.Globals.max_feed_limit)}, true) :
                            gettext("Choose Your sites")),
                        $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('Enable the sites you want'))
                    ])),
                    (NEWSBLUR.Globals.is_premium && $.make('li', { className: 'NB-menu-item NB-menu-manage-feedchooser', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mute Sites')),
                        $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('Temporarily turn off feeds'))
                    ])),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-organizer', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Organize Sites')),
                        $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('Cleanup and rearrange feeds'))
                    ]),

                    $.make('li', { className: 'NB-menu-separator' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-keyboard', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Keyboard shortcuts'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-features', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Features &amp; Tips'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-goodies', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Goodies &amp; Mobile Apps'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-statistics', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Statistics &amp; History'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-notifications', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Notifications'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-newsletters', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Email Newsletters'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-referrals', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Refer &amp; Gift'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-import', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Import or upload sites'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-faq', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('FAQ'))
                    ]),
                    $.make('li', { className: 'NB-menu-separator' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-account', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-logout NB-modal-submit-green NB-modal-submit-button' }, gettext('Logout')),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Account'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-premium', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Premium Subscription'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-team', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Team'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-profile-editor', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Profile &amp; Blurblog'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-friends', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Friends &amp; Followers'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-preferences', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Preferences'))
                    ]),
                    (small_screen && $.make('li', {
                        className: 'NB-menu-item NB-menu-manage-mobile-layout',
                        role: "button",
                        'data-mode': in_mobile_mode ? 'desktop' : 'auto'
                    }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' },
                            in_mobile_mode ? gettext('Desktop layout') : gettext('Mobile layout'))
                    ])),
                    $.make('li', { className: 'NB-menu-separator' }),
                    // reader.js: font, size and spacing are in the Feeds style menu (views/appearance_popover.js)
                    // and are not repeated here. The theme is in no style menu, so it stays.
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-theme' }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        // reader.js: Auto, then each theme as a circle of its own color, as the iOS menus
                        // draw it (clients/ios/Classes/MenuViewController.m). The names stay as tooltips (reader_utils.js show_tip).
                        $.make('ul', { className: 'segmented-control NB-options-theme' }, [
                            $.make('li', { className: 'NB-theme-option NB-options-theme-auto', role: "button" }, gettext('Auto')),
                            $.make('li', { className: 'NB-theme-option NB-options-theme-light', role: "button", 'data-tip': gettext('Light'), 'aria-label': gettext('Light') }, [
                                $.make('div', { className: 'NB-theme-swatch NB-theme-swatch-light' })
                            ]),
                            $.make('li', { className: 'NB-theme-option NB-options-theme-sepia', role: "button", 'data-tip': pgettext('theme', 'Warm'), 'aria-label': pgettext('theme', 'Warm') }, [
                                $.make('div', { className: 'NB-theme-swatch NB-theme-swatch-sepia' })
                            ]),
                            $.make('li', { className: 'NB-theme-option NB-options-theme-gray', role: "button", 'data-tip': pgettext('theme', 'Gray'), 'aria-label': pgettext('theme', 'Gray') }, [
                                $.make('div', { className: 'NB-theme-swatch NB-theme-swatch-gray' })
                            ]),
                            $.make('li', { className: 'NB-theme-option NB-options-theme-dark', role: "button", 'data-tip': gettext('Dark'), 'aria-label': gettext('Dark') }, [
                                $.make('div', { className: 'NB-theme-swatch NB-theme-swatch-dark' })
                            ])
                        ])
                    ])
                ]);
                $manage_menu.addClass('NB-menu-manage-notop');
                var theme = this.model.preference('theme');
                $(".NB-options-theme-light", $manage_menu).toggleClass('NB-active', theme == 'light');
                $(".NB-options-theme-sepia", $manage_menu).toggleClass('NB-active', theme == 'sepia');
                $(".NB-options-theme-gray", $manage_menu).toggleClass('NB-active', theme == 'gray');
                $(".NB-options-theme-dark", $manage_menu).toggleClass('NB-active', theme == 'dark');
                $(".NB-options-theme-auto", $manage_menu).toggleClass('NB-active', theme == 'auto');
            } else if (type == 'feed') {
                var feed = this.model.get_feed(feed_id);
                if (!feed) return;
                var unread_count = this.get_total_unread_count(feed_id);
                var tab_unread_count = Math.min(25, unread_count);
                var muted = !feed.get('active');
                $manage_menu = $.make('ul', { className: 'NB-menu-manage NB-menu-manage-feed' }, [
                    $.make('li', { className: 'NB-menu-separator-inverse' }),
                    (feed.get('has_exception') && feed.get('exception_type') == 'feed' && $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-exception', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Fix this misbehaving site'))
                    ])),
                    (feed.get('has_exception') && feed.get('exception_type') == 'feed' && $.make('li', { className: 'NB-menu-separator-inverse' })),
                    (feed.get('exception_type') != 'feed' && $.make('li', { className: 'NB-menu-item NB-menu-manage-mark-read NB-menu-manage-feed-mark-read', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark as read'))
                    ])),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-reload', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Insta-fetch stories'))
                    ]),
                    $.make('li', { className: 'NB-menu-separator' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-stats', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Statistics'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-settings', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Site settings'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-notifications', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Notifications'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-train', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Train &amp; filter')),
                        $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('What you like and dislike'))
                    ]),
                    $.make('li', { className: 'NB-menu-separator' }),
                    (NEWSBLUR.Globals.is_admin && $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-recommend', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Recommend this site'))
                    ])),
                    (NEWSBLUR.Globals.is_admin && $.make('li', { className: 'NB-menu-separator' })),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-move NB-menu-manage-feed-move', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-move-save NB-menu-manage-feed-move-save NB-modal-submit-green NB-modal-submit-button' }, gettext('Save')),
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Change folders'))
                    ]),
                    $.make('li', { className: 'NB-menu-subitem NB-menu-manage-confirm NB-menu-manage-feed-move-confirm NB-modal-submit', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-confirm-position' }, [
                            $.make('div', { className: 'NB-change-folders' })
                        ])
                    ]),
                    (muted && $.make('li', { className: 'NB-menu-item NB-menu-manage-unmute NB-menu-manage-feed-unmute', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, [
                            gettext('Un-mute this site'),
                            (feed.get('mute_expires_at') && $.make('span', { className: 'NB-mute-time-remaining' },
                                ' \u00b7 ' + NEWSBLUR.utils.mute_time_remaining(feed.get('mute_expires_at'))
                            ))
                        ])
                    ])),
                    (!muted && $.make('li', { className: 'NB-menu-item NB-menu-manage-mute NB-menu-manage-feed-mute', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mute this site'))
                    ])),
                    (!muted && $.make('li', { className: 'NB-menu-subitem NB-menu-manage-confirm NB-menu-manage-feed-mute-confirm NB-modal-submit', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-confirm-position' }, [
                            $.make('div', { className: 'NB-mute-slider-container' }, [
                                $.make('input', {
                                    type: 'range',
                                    className: 'NB-mute-slider',
                                    min: '0',
                                    max: '15',
                                    value: '6',
                                    step: '1'
                                }),
                                $.make('div', { className: 'NB-mute-buttons' }, [
                                    $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-green NB-mute-slider-save' }, NEWSBLUR.utils.format_mute_button_label(7)),
                                    $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-green NB-mute-forever-save' }, gettext('Mute indefinitely'))
                                ])
                            ])
                        ])
                    ])),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-rename NB-menu-manage-feed-rename', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Rename this site'))
                    ]),
                    $.make('li', { className: 'NB-menu-subitem NB-menu-manage-confirm NB-menu-manage-feed-rename-confirm NB-modal-submit', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-confirm-position' }, [
                            $.make('div', { className: 'NB-menu-manage-rename-save NB-menu-manage-feed-rename-save NB-modal-submit-green NB-modal-submit-button' }, gettext('Save')),
                            $.make('div', { className: 'NB-menu-manage-image' }),
                            $.make('input', { name: 'new_title', className: 'NB-menu-manage-title NB-input', value: feed.get('feed_title') })
                        ])
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-delete NB-menu-manage-feed-delete', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Delete this site'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-delete-confirm NB-menu-manage-feed-delete-confirm', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Really delete?'))
                    ])
                ]);
                $manage_menu.data('feed_id', feed_id);
                $manage_menu.data('$feed', $item);
                if (feed_id && unread_count == 0) {
                    $('.NB-menu-manage-feed-mark-read', $manage_menu).addClass('NB-disabled');
                }
            } else if (type == 'socialfeed') {
                var feed = this.model.get_feed(feed_id);
                if (!feed) return;
                var unread_count = this.get_total_unread_count(feed_id);
                var tab_unread_count = Math.min(25, unread_count);
                $manage_menu = $.make('ul', { className: 'NB-menu-manage NB-menu-manage-feed' }, [
                    $.make('li', { className: 'NB-menu-separator-inverse' }),
                    (feed.get('has_exception') && feed.get('exception_type') == 'feed' && $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-exception', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Fix this misbehaving site'))
                    ])),
                    (feed.get('has_exception') && feed.get('exception_type') == 'feed' && $.make('li', { className: 'NB-menu-separator-inverse' })),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-social-profile', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('View profile'))
                    ]),
                    (feed.get('exception_type') != 'feed' && $.make('li', { className: 'NB-menu-separator' })),
                    (feed.get('exception_type') != 'feed' && $.make('li', { className: 'NB-menu-item NB-menu-manage-mark-read NB-menu-manage-feed-mark-read', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark as read'))
                    ])),
                    $.make('li', { className: 'NB-menu-separator' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-stats', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Statistics'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-settings', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Site settings'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-train', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Train &amp; filter')),
                        $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('What you like and dislike'))
                    ]),
                    $.make('li', { className: 'NB-menu-separator' }),
                    (feed.get('user_id') != NEWSBLUR.Globals.user_id && $.make('li', { className: 'NB-menu-item NB-menu-manage-delete NB-menu-manage-socialfeed-delete', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Unfollow'))
                    ])),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-delete-confirm NB-menu-manage-socialfeed-delete-confirm', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Really unfollow?'))
                    ])
                ]);
                $manage_menu.data('feed_id', feed_id);
                $manage_menu.data('$feed', $item);
                if (feed_id && unread_count == 0) {
                    $('.NB-menu-manage-feed-mark-read', $manage_menu).addClass('NB-disabled');
                }
            } else if (type == 'starred') {
                var settings_label = feed_id == 'starred-highlights' ? gettext('Highlights settings') : gettext('Tag settings');
                $manage_menu = $.make('ul', { className: 'NB-menu-manage NB-menu-manage-feed' }, [
                    $.make('li', { className: 'NB-menu-separator-inverse' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-settings', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, settings_label)
                    ])
                ]);
                $manage_menu.data('feed_id', feed_id);
                $manage_menu.data('$feed', $item);
            } else if (type == 'search') {
                $manage_menu = $.make('ul', { className: 'NB-menu-manage NB-menu-manage-feed' }, [
                    $.make('li', { className: 'NB-menu-separator-inverse' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-delete-search', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Delete saved search'))
                    ])
                ]);
                $manage_menu.data('feed_id', feed_id);
                $manage_menu.data('$feed', $item);
            } else if (type == 'folder') {
                $manage_menu = $.make('ul', { className: 'NB-menu-manage NB-menu-manage-folder' }, [
                    $.make('li', { className: 'NB-menu-separator-inverse' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-mark-read NB-menu-manage-folder-mark-read', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark folder as read'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-folder-subscribe', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Add a site to this folder'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-folder-subfolder', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Create a new subfolder'))
                    ]),
                    $.make('li', { className: 'NB-menu-separator' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-folder-settings', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Folder settings'))
                    ]),
                    // reader.js: for an account on no team, the way to the team plans (common/team_plans.js
                    // shows_callouts). An owner or manager has Move to team here instead.
                    (NEWSBLUR.team_plans.shows_callouts(NEWSBLUR.team_plans.viewer(NEWSBLUR.Globals)) &&
                        $.make('li', { className: 'NB-menu-item NB-menu-manage-team-callout NB-team-menu-team', role: "button" }, [
                            $.make('div', { className: 'NB-menu-manage-image' }, [
                                $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' })
                            ]),
                            $.make('div', { className: 'NB-menu-manage-title' }, gettext('Share this folder with a team')),
                            $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('See Premium Team'))
                        ])),
                    $.make('li', { className: 'NB-menu-separator' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-move NB-menu-manage-folder-move', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-move-save NB-menu-manage-folder-move-save NB-modal-submit-green NB-modal-submit-button' }, gettext('Save')),
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Move to folder'))
                    ]),
                    $.make('li', { className: 'NB-menu-subitem NB-menu-manage-confirm NB-menu-manage-folder-move-confirm NB-modal-submit', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-confirm-position' }, [
                            $.make('div', { className: 'NB-change-folders' })
                        ])
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-rename NB-menu-manage-folder-rename', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Rename this folder'))
                    ]),
                    $.make('li', { className: 'NB-menu-subitem NB-menu-manage-confirm NB-menu-manage-folder-rename-confirm NB-modal-submit' }, [
                        $.make('div', { className: 'NB-menu-manage-confirm-position' }, [
                            $.make('div', { className: 'NB-menu-manage-rename-save NB-menu-manage-folder-rename-save NB-modal-submit-green NB-modal-submit-button' }, gettext('Save')),
                            $.make('div', { className: 'NB-menu-manage-image' }),
                            $.make('input', { name: 'new_title', className: 'NB-menu-manage-title NB-input', value: feed_id })
                        ])
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-delete NB-menu-manage-folder-delete', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Delete this folder'))
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-delete-confirm NB-menu-manage-folder-delete-confirm', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Really delete?'))
                    ])
                ]);
                $manage_menu.data('folder_name', feed_id);
                $manage_menu.data('$folder', $item);
            } else if (type == 'story') {
                var feed = this.model.get_feed(feed_id);
                var story = this.model.get_story(story_id);
                var story_feed_id = story.get('story_feed_id');
                var story_feed = this.model.get_feed(story_feed_id);
                var starred_class = story.get('starred') ? ' NB-story-starred ' : '';
                var starred_title = story.get('starred') ? gettext('Unsave this story') : gettext('Save this story');
                var shared_class = story.get('shared') ? ' NB-story-shared ' : '';
                var shared_title = story.get('shared') ? gettext('Shared') : gettext('Share to your Blurblog');
                var is_listening = NEWSBLUR.app.media_player && NEWSBLUR.app.media_player.is_listening_to(story.get('story_hash'));
                var listen_title = is_listening && NEWSBLUR.app.media_player.is_playing ?
                    gettext('Pause listening') : gettext('Listen to this story');
                // reader.js: How long a Free or Premium preview lasts, from the server's Listen usage once the
                // player has it (apps/listen/usage.py SAMPLE_SECONDS), as in story_detail_view.js.
                var listen_usage = NEWSBLUR.app.media_player && NEWSBLUR.app.media_player.listen_usage;
                var listen_preview_seconds = (listen_usage && listen_usage.preview_seconds) || 60;
                var listen_queued = NEWSBLUR.app.media_player &&
                    NEWSBLUR.app.media_player.listen_queue_state(story.get('story_hash')) === 'queued';
                // reader.js: Mark newer and Mark older act on dates, in a list in relevance order as in Newest first
                // (common/relevance_order.js date_order).
                var order = NEWSBLUR.relevance_order.date_order(NEWSBLUR.assets.view_setting(this.active_feed, 'order'));
                var in_river = this.flags.river_view || this.flags.social_view;
                var story_feed_muted = story_feed && !story_feed.get('active');
                story.story_share_menu_view = new NEWSBLUR.Views.StoryShareView({
                    model: story
                });

                // Build feed submenu items for river/folder view
                var feed_submenu_items = [];
                if (story_feed && in_river) {
                    feed_submenu_items = [
                        $.make('li', { className: 'NB-menu-separator' }),
                        $.make('li', { className: 'NB-menu-item NB-menu-manage-story-feed', role: "button" }, [
                            $.make('div', { className: 'NB-menu-manage-image' }, [
                                $.favicon_el(story_feed)
                            ]),
                            $.make('div', { className: 'NB-menu-manage-title' }, story_feed.get('feed_title'))
                        ]),
                        $.make('li', { className: 'NB-menu-manage-story-feed-submenu-wrapper' }, [
                        $.make('ul', { className: 'NB-menu-manage NB-menu-manage-feed NB-menu-manage-story-feed-submenu' }, [
                            (story_feed.get('exception_type') != 'feed' && $.make('li', { className: 'NB-menu-item NB-menu-manage-mark-read NB-menu-manage-feed-mark-read', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark as read'))
                            ])),
                            $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-reload', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Insta-fetch stories'))
                            ]),
                            $.make('li', { className: 'NB-menu-separator' }),
                            $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-stats', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Statistics'))
                            ]),
                            $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-settings', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Site settings'))
                            ]),
                            $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-notifications', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Notifications'))
                            ]),
                            $.make('li', { className: 'NB-menu-item NB-menu-manage-feed-train', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Train &amp; filter')),
                                $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('What you like and dislike'))
                            ]),
                            $.make('li', { className: 'NB-menu-separator' }),
                            $.make('li', { className: 'NB-menu-item NB-menu-manage-move NB-menu-manage-feed-move', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-move-save NB-menu-manage-feed-move-save NB-modal-submit-green NB-modal-submit-button' }, gettext('Save')),
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Change folders'))
                            ]),
                            $.make('li', { className: 'NB-menu-subitem NB-menu-manage-confirm NB-menu-manage-feed-move-confirm NB-modal-submit', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-confirm-position' }, [
                                    $.make('div', { className: 'NB-change-folders' })
                                ])
                            ]),
                            (story_feed_muted && $.make('li', { className: 'NB-menu-item NB-menu-manage-unmute NB-menu-manage-feed-unmute', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, [
                                    gettext('Un-mute this site'),
                                    (story_feed.get('mute_expires_at') && $.make('span', { className: 'NB-mute-time-remaining' },
                                        ' \u00b7 ' + NEWSBLUR.utils.mute_time_remaining(story_feed.get('mute_expires_at'))
                                    ))
                                ])
                            ])),
                            (!story_feed_muted && $.make('li', { className: 'NB-menu-item NB-menu-manage-mute NB-menu-manage-feed-mute', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mute this site'))
                            ])),
                            (!story_feed_muted && $.make('li', { className: 'NB-menu-subitem NB-menu-manage-confirm NB-menu-manage-feed-mute-confirm NB-modal-submit', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-confirm-position' }, [
                                    $.make('div', { className: 'NB-mute-slider-container' }, [
                                        $.make('input', {
                                            type: 'range',
                                            className: 'NB-mute-slider',
                                            min: '0',
                                            max: '15',
                                            value: '6',
                                            step: '1'
                                        }),
                                        $.make('div', { className: 'NB-mute-buttons' }, [
                                            $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-green NB-mute-slider-save' }, NEWSBLUR.utils.format_mute_button_label(7)),
                                            $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-green NB-mute-forever-save' }, gettext('Mute indefinitely'))
                                        ])
                                    ])
                                ])
                            ])),
                            $.make('li', { className: 'NB-menu-item NB-menu-manage-rename NB-menu-manage-feed-rename', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Rename this site'))
                            ]),
                            $.make('li', { className: 'NB-menu-subitem NB-menu-manage-confirm NB-menu-manage-feed-rename-confirm NB-modal-submit', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-confirm-position' }, [
                                    $.make('div', { className: 'NB-menu-manage-rename-save NB-menu-manage-feed-rename-save NB-modal-submit-green NB-modal-submit-button' }, gettext('Save')),
                                    $.make('div', { className: 'NB-menu-manage-image' }),
                                    $.make('input', { name: 'new_title', className: 'NB-menu-manage-title NB-input', value: story_feed.get('feed_title') })
                                ])
                            ]),
                            $.make('li', { className: 'NB-menu-item NB-menu-manage-delete NB-menu-manage-feed-delete', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Delete this site'))
                            ]),
                            $.make('li', { className: 'NB-menu-item NB-menu-manage-delete-confirm NB-menu-manage-feed-delete-confirm', role: "button" }, [
                                $.make('div', { className: 'NB-menu-manage-image' }),
                                $.make('div', { className: 'NB-menu-manage-title' }, gettext('Really delete?'))
                            ])
                        ])])
                    ];
                }

                $manage_menu = $.make('ul', { className: 'NB-menu-manage NB-menu-manage-story ' + starred_class + shared_class }, [
                    $.make('li', { className: 'NB-menu-separator' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-story-open', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('input', { name: 'story_permalink', className: 'NB-menu-manage-open-input NB-input', value: story.get('story_permalink') }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Open'))
                    ]),
                    $.make('li', { className: 'NB-menu-separator' }),
                    (story.get('read_status') && $.make('li', { className: 'NB-menu-item NB-menu-manage-story-unread', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark as unread'))
                    ])),
                    (!story.get('read_status') && $.make('li', { className: 'NB-menu-item NB-menu-manage-story-read', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark as read'))
                    ])),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-story-star', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, starred_title)
                    ]),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-story-listen', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, listen_title),
                        (!NEWSBLUR.Globals.is_archive && !NEWSBLUR.Globals.is_pro &&
                            $.make('div', { className: 'NB-menu-manage-subtitle' },
                                interpolate(gettext('%(seconds)s second preview'), { seconds: listen_preview_seconds }, true)))
                    ]),
                    (!is_listening && $.make('li', { className: 'NB-menu-item NB-menu-manage-story-listen-queue', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, listen_queued ? gettext('Remove from Up Next') : gettext('Add to Up Next'))
                    ])),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-story-thirdparty' }, _.map(NEWSBLUR.assets.third_party_sharing_services, function (label, key) {
                        return NEWSBLUR.Preferences['story_share_' + key] && $.make('div', { className: 'NB-menu-manage-thirdpartyicon NB-menu-manage-thirdparty-' + key }).bind('mouseenter', _.bind(function (e) {
                            $(e.target).siblings('.NB-menu-manage-title').text(label).parent().addClass('NB-menu-manage-highlight-' + key);
                        }, this)).bind('mouseleave', _.bind(function (e) {
                            $(e.target).siblings('.NB-menu-manage-title').text(gettext('Email story')).parent().removeClass('NB-menu-manage-highlight-' + key);
                        }, this))
                    }).concat(
                        $.make('div', { className: 'NB-menu-manage-thirdpartyicon NB-menu-manage-thirdparty-email', role: "button" }),
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Email story'))
                    )).bind('click', _.bind(function (e) {
                        e.preventDefault();
                        e.stopPropagation();
                        var $target = $(e.target);
                        var service = $target.hasClass('NB-menu-manage-thirdpartyicon') ? $target.attr('class').match(/NB-menu-manage-thirdparty-(\w+)/)[1] : 'email';
                        if (service && service.length > 0) {
                            this.send_story_to_thirdparty(story.id, service);
                        }
                    }, this)),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-story NB-menu-manage-story-share', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, shared_title)
                    ]),
                    $.make('li', { className: 'NB-menu-subitem NB-menu-manage-story NB-menu-manage-confirm NB-menu-manage-story-share-confirm NB-modal-submit', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-confirm-position' }, [
                            story.story_share_menu_view.render().el
                        ])
                    ])
                ].concat(this.make_team_story_menu_items(story)).concat([
                    $.make('li', { className: 'NB-menu-separator' }),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-story-train', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Train &amp; filter')),
                        $.make('div', { className: 'NB-menu-manage-subtitle' }, gettext('What you like and dislike'))
                    ])
                ]).concat(this.make_relevance_menu_items(story), this.make_relevance_why_item(story), feed_submenu_items).concat(this.is_non_markable_view() ? [] : [
                    $.make('li', { className: 'NB-menu-separator' }),
                    (order == "newest" && $.make('li', { className: 'NB-menu-item NB-menu-manage-story-mark-read-newer NB-up', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark newer stories read'))
                    ])),
                    $.make('li', { className: 'NB-menu-item NB-menu-manage-story-mark-read-older ' + (order == "oldest" ? "NB-up" : "NB-down"), role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark older stories read'))
                    ]),
                    (order == "oldest" && $.make('li', { className: 'NB-menu-item NB-menu-manage-story-mark-read-newer NB-down', role: "button" }, [
                        $.make('div', { className: 'NB-menu-manage-image' }),
                        $.make('div', { className: 'NB-menu-manage-title' }, gettext('Mark newer stories read'))
                    ]))
                ]));
                $manage_menu.data('feed_id', story_feed_id || feed_id);
                $manage_menu.data('story_id', story_id);
                $manage_menu.data('$story', $item);

                // this.update_share_button_label($('.NB-sideoption-share-comments', $manage_menu));
            }

            if (team_menu && team_menu.extra) {
                this.add_team_menu_items($manage_menu, type, feed_id, team_place, team_menu.extra);
            }

            return $manage_menu;
        },

        // reader.js: story row manage menu items for Reading together (W1, W3, W4, Q10). Empty for accounts on no team.
        make_team_story_menu_items: function (story) {
            var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
            if (!team || !story) return [];
            var is_team_site = NEWSBLUR.assets.is_team_site(story.get('story_feed_id'));
            var ts = story.get('team_story') || {};
            var me = NEWSBLUR.Globals.user_id;
            var make_item = function (cls, glyph, title, sub) {
                return $.make('li', { className: 'NB-menu-item NB-team-menu-team ' + cls, role: 'button' }, _.compact([
                    $.make('div', { className: 'NB-menu-manage-image' }, [
                        $.make('span', { className: 'NB-team-icon NB-team-icon-' + glyph, 'aria-hidden': 'true' })
                    ]),
                    $.make('div', { className: 'NB-menu-manage-title' }, title),
                    sub && $.make('div', { className: 'NB-menu-manage-subtitle' }, sub)
                ]));
            };
            var items = [
                make_item('NB-team-menu-send', 'paper-plane', gettext('Send to a teammate'), gettext('In NewsBlur, with a note'))
            ];
            if (is_team_site) {
                var claim_title;
                var claim_sub = null;
                if (!ts.claimed_by) {
                    claim_title = gettext('Claim this story');
                    claim_sub = gettext('Tell the team you have it');
                } else if (ts.claimed_by == me) {
                    claim_title = gettext('Release your claim');
                } else {
                    var holder = NEWSBLUR.team_story_state ?
                        NEWSBLUR.team_story_state.person_name(ts.claimed_by, team.members || [], me, NEWSBLUR.assets.team_former_readers) :
                        gettext('a teammate');
                    claim_title = interpolate(gettext('Take it over from %(name)s'), { name: holder }, true);
                }
                items.push(
                    $.make('li', { className: 'NB-menu-separator' }),
                    make_item('NB-team-menu-claim', 'claim', claim_title, claim_sub),
                    make_item('NB-team-menu-assign', 'assign', gettext('Assign with a due date'))
                );
            } else {
                // Q10: add a story from a caller's own private site to the team's board.
                items.push(
                    make_item('NB-team-menu-board-add', 'kanban', gettext('Add to team board'), gettext('Share only this story on the team board'))
                );
            }
            return items;
        },

        // reader.js: More like this and Less like this in a story's menu, after Train, with their keys, the chosen one
        // saying under it who chose it on a team story. They are how a
        // phone, whose rows show no arrows to press, gets them (press_relevance). An account without the plan, or a list
        // that doesn't get the arrows, gets nothing here (common/relevance_press.js row_gets_arrows).
        make_relevance_menu_items: function (story) {
            var rules = NEWSBLUR.relevance_press;
            if (!rules || !rules.row_gets_arrows(NEWSBLUR.Globals, this, {}, story.get('story_hash'))) return [];
            var on_team = this.model.is_team_site(story.get('story_feed_id'));
            return _.map(rules.buttons(story.get('relevance_vote') || 0, on_team, story.get('relevance_voted_by'),
                NEWSBLUR.Globals.username), function (button) {
                return $.make('li', {
                    className: 'NB-menu-item NB-menu-manage-story-relevance NB-menu-manage-story-relevance-' + button.kind +
                        (button.pressed ? ' NB-active' : ''),
                    role: 'button',
                    'aria-pressed': button.pressed ? 'true' : 'false',
                    'aria-label': button.tip,
                    'data-value': button.value
                }, _.compact([
                    $.make('div', { className: 'NB-menu-manage-image' }, [
                        $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-' + button.kind, 'aria-hidden': 'true' })
                    ]),
                    $.make('div', { className: 'NB-menu-manage-title' }).text(button.title),
                    $.make('span', { className: 'NB-relevance-menu-key', 'aria-hidden': 'true' }).text(button.key),
                    button.subtitle && $.make('div', { className: 'NB-menu-manage-subtitle' }).text(button.subtitle)
                ]));
            });
        },

        // reader.js: "Why it's here" in a story's menu, its row's and the open story's alike, for an account with
        // relevance on a story of a list that takes relevance, whatever order the list is in (common/relevance_why.js
        // offers_why). In a list in relevance order it names the story's group. Nothing for anyone else.
        make_relevance_why_item: function (story) {
            var rules = NEWSBLUR.relevance_why;
            if (!rules || !rules.offers_why(NEWSBLUR.Globals, this, story.get('story_hash'))) return [];
            var tier = this.relevance_state() ? story.get('relevance_tier') : null;
            return [$.make('li', { className: 'NB-menu-item NB-menu-manage-story-why', role: 'button' }, _.compact([
                $.make('div', { className: 'NB-menu-manage-image' }, [
                    $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-why', 'aria-hidden': 'true' })
                ]),
                $.make('div', { className: 'NB-menu-manage-title' }, gettext("Why it's here")),
                _.isNumber(tier) && $.make('div', { className: 'NB-menu-manage-subtitle' }).text(NEWSBLUR.relevance_order.tier_label(tier))
            ]))];
        },

        // reader.js: the "Why it's here" popover for a story (views/relevance_why_popover.js), pointing at what its
        // menu was opened from, the row or the open story. It asks the server once as it opens. Returns whether it
        // opened: an account without relevance, or a story of a list that doesn't take it, opens and asks nothing.
        open_relevance_why: function (story_id, $item) {
            var rules = NEWSBLUR.relevance_why;
            var story = this.model.get_story(story_id);
            if (!rules || !story || !rules.offers_why(NEWSBLUR.Globals, this, story.get('story_hash'))) return false;
            NEWSBLUR.RelevanceWhyPopover.create({ story: story, $item: $item });
            return true;
        },

        // ======================
        // = Manage menu - Team =
        // ======================

        // reader.js: where a feed list row sits for common/team_feed_list.js menu: the team's top level entry, the
        // team folder the row is or is placed in, and for a site whether it is a team site. Empty on no team.
        team_menu_place: function (type, feed_id, $item) {
            var team = this.model.team_root();
            if (!team) return null;
            if (type == 'folder') {
                var folder_view = $item && NEWSBLUR.assets.folders.get_view($item);
                var folder_model = folder_view && folder_view.model;
                if (!folder_model) return null;
                return {
                    team: team,
                    folder: folder_model.team_folder(),
                    folder_path: folder_model.folder_path(),
                    folder_view: folder_view
                };
            }

            var feed = this.model.get_feed(feed_id);
            if (!feed || !feed.is_feed()) return null;
            var feed_view = $item && feed.get_view($item);
            var collection = feed_view && feed_view.options.folder;
            // reader.js: opened from the story list's feed bar, the row is the team's placement when there is one.
            if (!feed_view) {
                collection = _.find(feed.folders, function (folder_collection) {
                    var path = _.compact(folder_collection.parent_folder_names()).reverse();
                    return !!this.model.team_folder_for_path(path);
                }, this) || feed.folders[0];
            }
            var path = collection ? _.compact(collection.parent_folder_names()).reverse() : [];
            var team_folder = this.model.team_folder_for_path(path);
            return {
                team: team,
                folder: team_folder,
                folder_path: path,
                // reader.js: a team site in any read mode, wherever this row places it (assetmodel.js
                // is_team_site), so a private placement of a site the team keeps in a personal folder gets the
                // team's menu too. The team folder found above answers only for a row placed in one, which a feed
                // list from before team_site_modes still needs for a personal folder's sites.
                team_site: this.model.is_team_site(feed.id) || !!team_folder,
                exception: !!(feed.get('has_exception') && feed.get('exception_type') == 'feed'),
                feed_view: feed_view
            };
        },

        make_team_manage_menu: function (type, feed_id, $item, place, items) {
            var $manage_menu = $.make('ul', {
                className: 'NB-menu-manage NB-team-manage-menu NB-menu-manage-' + (type == 'folder' ? 'folder' : 'feed')
            }, [$.make('li', { className: 'NB-menu-separator-inverse' })].concat(
                _.flatten(_.map(items, function (key) {
                    return this.make_team_menu_item(key, type, feed_id, place);
                }, this))
            ));
            if (type == 'folder') {
                $manage_menu.data('folder_name', feed_id);
                $manage_menu.data('$folder', $item);
            } else {
                $manage_menu.data('feed_id', feed_id);
                $manage_menu.data('$feed', $item);
                if (this.get_total_unread_count(feed_id) == 0) {
                    $('.NB-menu-manage-feed-mark-read', $manage_menu).addClass('NB-disabled');
                }
            }
            $manage_menu.data('team_place', place);
            return $manage_menu;
        },

        // reader.js: Move to team in a manager's own folder and site menus, after Folder settings on a folder and
        // before Change folders on a site.
        add_team_menu_items: function ($manage_menu, type, feed_id, place, items) {
            var $items = _.flatten(_.map(items, function (key) {
                return this.make_team_menu_item(key, type, feed_id, place);
            }, this));
            var $anchor = type == 'folder' ?
                $('.NB-menu-manage-folder-settings', $manage_menu) :
                $('.NB-menu-manage-feed-move', $manage_menu);
            if (type == 'folder') {
                $anchor.after($items);
            } else {
                $anchor.before($items);
            }
            $manage_menu.data('team_place', place);
        },

        // reader.js: one item of a team menu, in the markup and class names of the reader's own items, so the
        // reader's handlers and confirmations work on it. Some items come with the row their confirmation opens.
        make_team_menu_item: function (key, type, feed_id, place) {
            var item = function (class_name, title, subtitle, options) {
                options = options || {};
                return $.make('li', _.extend({
                    className: 'NB-menu-item ' + class_name + (options.team_icon ? ' NB-team-menu-team' : ''),
                    role: 'button'
                }, options.attrs || {}), _.compact([
                    options.save_class && $.make('div', {
                        className: options.save_class + ' NB-modal-submit-green NB-modal-submit-button'
                    }, gettext('Save')),
                    $.make('div', { className: 'NB-menu-manage-image' }, options.team_icon ? [
                        $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' })
                    ] : []),
                    $.make('div', { className: 'NB-menu-manage-title' }, title),
                    subtitle && $.make('div', { className: 'NB-menu-manage-subtitle' }, subtitle)
                ]));
            };
            var confirm = function (class_name, children) {
                return $.make('li', { className: 'NB-menu-subitem NB-menu-manage-confirm ' + class_name + ' NB-modal-submit', role: 'button' }, [
                    $.make('div', { className: 'NB-menu-manage-confirm-position' }, children)
                ]);
            };
            var team = place.team;
            var feed = type == 'feed' && this.model.get_feed(feed_id);
            var shared = type == 'folder' ?
                place.folder && place.folder.read_mode == 'shared' :
                this.model.team_sites[feed_id] == 'shared';
            var folder_title = place.folder && place.folder.path[place.folder.path.length - 1];

            switch (key) {
                case 'separator':
                    return $.make('li', { className: 'NB-menu-separator' });
                case 'mark_read':
                    if (type == 'folder') {
                        return item('NB-menu-manage-mark-read NB-menu-manage-folder-mark-read',
                            shared ? gettext('Mark folder as read for the team') : gettext('Mark folder as read'));
                    }
                    return item('NB-menu-manage-mark-read NB-menu-manage-feed-mark-read',
                        shared ? gettext('Mark as read for the team') : gettext('Mark as read'));
                case 'team_add_site':
                    return item('NB-menu-manage-folder-subscribe', gettext('Add a site to this folder'));
                case 'team_add_folder':
                    return item('NB-menu-manage-folder-subfolder', gettext('Create a new subfolder'));
                case 'folder_settings':
                    return item('NB-menu-manage-folder-settings', gettext('Folder settings'));
                case 'team_settings':
                    return item('NB-menu-manage-team-folder-settings', gettext('Team folder settings'), null, { team_icon: true });
                case 'team_move':
                    return [
                        item('NB-menu-manage-move NB-menu-manage-folder-move', gettext('Move to folder'), null, {
                            save_class: 'NB-menu-manage-move-save NB-menu-manage-folder-move-save'
                        }),
                        confirm('NB-menu-manage-folder-move-confirm', [$.make('div', { className: 'NB-change-folders' })])
                    ];
                case 'team_rename':
                    return [
                        item('NB-menu-manage-rename NB-menu-manage-folder-rename', gettext('Rename this folder')),
                        confirm('NB-menu-manage-folder-rename-confirm', [
                            $.make('div', { className: 'NB-menu-manage-rename-save NB-menu-manage-folder-rename-save NB-modal-submit-green NB-modal-submit-button' }, gettext('Save')),
                            $.make('div', { className: 'NB-menu-manage-image' }),
                            $.make('input', { name: 'new_title', className: 'NB-menu-manage-title NB-input', value: feed_id })
                        ])
                    ];
                case 'team_delete':
                    return [
                        item('NB-menu-manage-delete NB-menu-manage-folder-delete', gettext('Delete this folder')),
                        item('NB-menu-manage-delete-confirm NB-menu-manage-folder-delete-confirm', gettext('Really delete?'))
                    ];
                // reader.js: a member's menu while the team keeps its folders to the owner and managers
                // (apps/team/models.py Team.members_may_edit_folders), which says who changes them.
                case 'managed':
                    return item('NB-team-menu-managed', gettext('Managed by your team'), type == 'folder' ?
                        gettext('The owner and managers change this team\'s folders') :
                        gettext('The owner and managers move and remove this team\'s sites'), { team_icon: true });
                case 'exception':
                    return item('NB-menu-manage-feed-exception', gettext('Fix this misbehaving site'));
                case 'reload':
                    return item('NB-menu-manage-feed-reload', gettext('Insta-fetch stories'));
                case 'stats':
                    return item('NB-menu-manage-feed-stats', gettext('Statistics'));
                case 'site_settings':
                    return item('NB-menu-manage-feed-settings', gettext('Site settings'));
                // reader.js: on a team site the person's own notifications sit under the team's
                // (open_team_notifications), so they are named as theirs.
                case 'notifications':
                    return item('NB-menu-manage-feed-notifications', gettext('Your notifications'));
                case 'team_notifications':
                    return item('NB-team-menu-notifications', gettext('Notifications for the team'), null, { team_icon: true });
                case 'team_note':
                    return $.make('li', { className: 'NB-team-menu-note' }, [
                        $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                        $.make('span', gettext('Training, muting and renaming act for the whole team'))
                    ]);
                case 'train':
                    return item('NB-menu-manage-feed-train', gettext('Train &amp; filter'), gettext('What the team likes and dislikes'));
                case 'mute':
                    if (!feed.get('active')) {
                        var muted_by = feed.get('team_muted_by');
                        return item('NB-menu-manage-unmute NB-menu-manage-feed-unmute', _.compact([
                            gettext('Un-mute for the team'),
                            feed.get('mute_expires_at') && $.make('span', { className: 'NB-mute-time-remaining' },
                                ' · ' + NEWSBLUR.utils.mute_time_remaining(feed.get('mute_expires_at')))
                        ]), muted_by && interpolate(gettext('Muted for the team by %(username)s'), { username: _.escape(muted_by.username) }, true));
                    }
                    return [
                        item('NB-menu-manage-mute NB-menu-manage-feed-mute', gettext('Mute for the team'), null, {
                            attrs: { 'data-title': gettext('Mute for the team') }
                        }),
                        confirm('NB-menu-manage-feed-mute-confirm', [
                            $.make('div', { className: 'NB-mute-slider-container' }, [
                                $.make('input', { type: 'range', className: 'NB-mute-slider', min: '0', max: '15', value: '6', step: '1' }),
                                $.make('div', { className: 'NB-mute-buttons' }, [
                                    $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-green NB-mute-slider-save' }, NEWSBLUR.utils.format_mute_button_label(7)),
                                    $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-green NB-mute-forever-save' }, gettext('Mute indefinitely'))
                                ])
                            ])
                        ])
                    ];
                case 'rename':
                    return [
                        item('NB-menu-manage-rename NB-menu-manage-feed-rename', gettext('Rename for the team'), null, {
                            attrs: { 'data-title': gettext('Rename for the team') }
                        }),
                        confirm('NB-menu-manage-feed-rename-confirm', [
                            $.make('div', { className: 'NB-menu-manage-rename-save NB-menu-manage-feed-rename-save NB-modal-submit-green NB-modal-submit-button' }, gettext('Save')),
                            $.make('div', { className: 'NB-menu-manage-image' }),
                            $.make('input', { name: 'new_title', className: 'NB-menu-manage-title NB-input', value: feed.get('feed_title') })
                        ])
                    ];
                case 'change_folders':
                case 'team_change_folders':
                    return [
                        item('NB-menu-manage-move NB-menu-manage-feed-move', gettext('Change folders'),
                            key == 'team_change_folders' ? gettext('Between team folders') : null, {
                                save_class: 'NB-menu-manage-move-save NB-menu-manage-feed-move-save'
                            }),
                        confirm('NB-menu-manage-feed-move-confirm', [$.make('div', { className: 'NB-change-folders' })])
                    ];
                case 'delete':
                    return [
                        item('NB-menu-manage-delete NB-menu-manage-feed-delete', gettext('Delete this site')),
                        item('NB-menu-manage-delete-confirm NB-menu-manage-feed-delete-confirm', gettext('Really delete?'))
                    ];
                case 'team_remove':
                    var remove_title = interpolate(gettext('Remove from %(folder)s'), { folder: _.escape(folder_title) }, true);
                    return [
                        item('NB-menu-manage-delete NB-menu-manage-feed-delete', remove_title, gettext('For everyone'), {
                            attrs: { 'data-title': remove_title }
                        }),
                        item('NB-menu-manage-delete-confirm NB-menu-manage-feed-delete-confirm', gettext('Really remove?'))
                    ];
                case 'move_to_team':
                    return item('NB-team-menu-move', gettext('Move to team'), type == 'folder' ?
                        interpolate(gettext('Make it a %(team)s folder'), { team: _.escape(team.team_name) }, true) :
                        gettext('Put it in a team folder'), { team_icon: true });
            }
            return [];
        },

        // reader.js: a refusal from the team endpoints, in the menu that asked, which stays open until Esc or a
        // click outside closes it.
        show_team_menu_error: function (message) {
            var $container = $('.NB-menu-manage-container');
            var $menu = $('.NB-menu-manage', $container);
            $('.NB-team-menu-error', $menu).remove();
            var $error = $.make('li', { className: 'NB-team-menu-error', role: 'alert' }, [
                $.make('span', { dir: 'auto' }).text(message || gettext('That didn\'t work. Please try again.'))
            ]);
            if ($container.hasClass('NB-inverse')) {
                $menu.append($error);
            } else {
                $menu.children('.NB-menu-separator-inverse').first().after($error);
            }
            this.flags['showing_confirm_input_on_manage_menu'] = true;
        },

        // reader.js: one change to the team's folders from a feed list menu (assetmodel.js team_folder_action).
        // The feed list reads the team's folders again once it is made; a refusal stays in the menu. A folder or site
        // the server no longer finds for this person was deleted or stopped going to them a moment ago
        // (apps/team/folders.py FolderReach), so the feed list reads the team's folders again then too, and the menu
        // says the server's own calm words.
        team_menu_action: function (action, data, success, failure) {
            var self = this;
            this.flags['reloading_feeds'] = true;
            this.model.team_folder_action(action, data, function (response) {
                self.flags['reloading_feeds'] = false;
                if (success) success(response);
                NEWSBLUR.assets.load_feeds();
            }, function (response) {
                self.flags['reloading_feeds'] = false;
                if (failure) failure(response);
                self.show_team_menu_error(response && response.message);
                if (response && response.reason == 'not_found') NEWSBLUR.assets.load_feeds();
            });
        },

        // reader.js: the team's id for a team folder entry, left out for the team's top level folder, which the
        // team endpoints take as their default (apps/team/views.py _folder_id).
        team_folder_param: function (entry, name) {
            var params = {};
            if (entry && !entry.root && entry.id) params[name] = entry.id;
            return params;
        },

        // reader.js: a team folder's settings live in the team dialog (reader_team.js), under its Folders tab.
        open_team_folder_settings: function (folder_id) {
            this.hide_manage_menu();
            this.open_team_modal({ tab: 'folders', folder_id: folder_id });
        },

        // reader.js: "Notifications for the team" in a team folder's or a team site's menu opens the team dialog on
        // that place's rule: the folder's settings at the Notifications group, or the site's own level in the team
        // folder its row is placed in. A private placement of a team site opens it in the first team folder holding
        // the site that the person sees.
        open_team_notifications: function (type, feed_id, team_place) {
            this.hide_manage_menu();
            var folder = team_place && team_place.folder;
            var feed = type == 'feed' && this.model.get_feed(feed_id);
            if (feed && !folder) {
                folder = _.find(_.map(feed.folders || [], function (collection) {
                    return this.model.team_folder_for_path(_.compact(collection.parent_folder_names()).reverse());
                }, this), _.identity);
            }
            var options = { tab: 'folders', notify: true };
            if (folder) options.folder_id = folder.id;
            if (feed) options.site_id = feed.id;
            this.open_team_modal(options);
        },

        // reader.js: after joining a team (reader_team_join.js), one line over the feed list says where the team's
        // folders are, and the team's top level folder lights once. It stays until it is closed. A team that requires
        // single sign-on adds the server's sentence on how to sign in from now on, which the joined screen kept for
        // this page in the tab's session storage (common/team_join.js take_joined); it is taken whether or not the
        // line can be drawn, so it shows once.
        show_team_joined: function () {
            var sso_message = NEWSBLUR.team_join.take_joined(NEWSBLUR.ReaderTeamJoin.session_storage());
            var team = this.model.team_root();
            var $root = $('.NB-feedlist .NB-team-root', this.$s.$feed_lists).first();
            $('.NB-team-joined-notice').remove();
            if (!team || !$root.length) return;
            var $notice = $.make('div', { className: 'NB-team-joined-notice', role: 'status' }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-team-joined-text' }, NEWSBLUR.utils.interpolate_nodes(
                    gettext('You joined %(team)s. Its folders are at the top of your feed list.'),
                    { team: $.make('b', { dir: 'auto' }).text(team.team_name || '')[0] })
                    .concat(sso_message ? [$.make('span', { className: 'NB-team-joined-sso', dir: 'auto' }).text(sso_message)[0]] : [])),
                $.make('button', { type: 'button', className: 'NB-team-joined-dismiss', title: gettext('Close'), 'aria-label': gettext('Close') }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-close', 'aria-hidden': 'true' })
                ])
            ]);
            $notice.on('click', '.NB-team-joined-dismiss', function (e) {
                e.preventDefault();
                $notice.remove();
            });
            $root.closest('.NB-feedlist').before($notice);
            this.light_feed_list_row($root.children('.folder_title').first());
        },

        // reader.js: a feed list row brought into view and lit once (reader.css .NB-team-row-focus), where
        // something the person just moved now is.
        light_feed_list_row: function ($row) {
            var $feed_lists = this.$s.$feed_lists;
            if (!$feed_lists.isScrollVisible($row)) {
                $feed_lists.scrollTop($row.position().top + $feed_lists.scrollTop() - $feed_lists.outerHeight() / 5);
            }
            $row.removeClass('NB-team-row-focus');
            _.defer(function () {
                $row.addClass('NB-team-row-focus');
                _.delay(function () { $row.removeClass('NB-team-row-focus'); }, 2200);
            });
        },

        // reader.js: the Move to team sheet (reader_move_to_team.js) for one of a manager's own folders or sites.
        open_move_to_team_modal: function (type, feed_id, place) {
            this.hide_manage_menu();
            var options = type == 'folder' ?
                { kind: 'folder', folder_path: place.folder_path } :
                { kind: 'site', feed_id: feed_id };
            NEWSBLUR.move_to_team = new NEWSBLUR.ReaderMoveToTeam(options);
        },

        show_manage_menu: function (type, $item, options) {
            var self = this;
            var options = _.extend({
                'toplevel': false,
                'inverse': false
            }, options);
            var $manage_menu_container = $('.NB-menu-manage-container');

            clearTimeout(this.flags.closed_manage_menu);
            this.flags['showing_confirm_input_on_manage_menu'] = false;

            // If another menu is open, hide it first.
            // If this menu is already open, then hide it instead.
            if (($item && $item[0] == $manage_menu_container.data('item')) &&
                parseInt($manage_menu_container.css('opacity'), 10) == 1) {
                this.hide_manage_menu(type, $item);
                return;
            } else {
                this.hide_manage_menu(type, $item);
            }

            if ($item.hasClass('NB-empty')) return;

            $item.addClass('NB-showing-menu');

            // Create menu, size and position it, then attach to the right place.
            var feed_id, inverse, story_id;
            if (type == 'folder') {
                feed_id = options.folder_title;
                inverse = options.inverse || $item.hasClass("NB-hover-inverse");
            } else if (type == 'feed') {
                feed_id = options.feed_id;
                inverse = options.inverse || $item.hasClass("NB-hover-inverse");
            } else if (type == 'socialfeed') {
                feed_id = options.feed_id;
                inverse = options.inverse || $item.hasClass("NB-hover-inverse");
            } else if (type == 'starred') {
                feed_id = options.feed_id;
                inverse = options.inverse || $item.hasClass("NB-hover-inverse");
            } else if (type == 'search') {
                feed_id = options.feed_id;
                inverse = options.inverse || $item.hasClass("NB-hover-inverse");
            } else if (type == 'story') {
                story_id = options.story_id;
                if ($item.hasClass('NB-hover-inverse')) inverse = true;
            } else if (type == 'site') {
                $('.NB-task-manage').tipsy('hide');
                $('.NB-task-manage').tipsy('disable');
                if (options.inverse) inverse = true;
            }
            var toplevel = options.toplevel || $item.hasClass("NB-toplevel") ||
                $item.children('.folder_title').hasClass("NB-toplevel");
            // reader.js: on a phone (views/mobile_layout_view.js) the menu is a bottom sheet, so it
            // always reads top to bottom instead of flipping upward near the bottom of the screen.
            var mobile_sheet = !!this.flags.mobile;
            if (mobile_sheet) inverse = false;
            $manage_menu_container.toggleClass('NB-mobile-sheet', mobile_sheet);
            this.$s.$body.toggleClass('NB-mobile-sheet-open', mobile_sheet);
            // reader.js: .NB-layout is position fixed, a stacking context of its own beneath the
            // sheet's shade, so the sheet moves to body to sit above the shade and the Listen player.
            if (mobile_sheet) $manage_menu_container.appendTo(this.$s.$body);
            // reader.js: remembers what the menu is aligned to, so RTL can mirror it around that anchor.
            var $menu_anchor = $item;
            var $manage_menu = this.make_manage_menu(type, feed_id, story_id, inverse, $item);
            $manage_menu_container.empty().append($manage_menu);
            $manage_menu_container.data('item', $item && $item[0]);
            $manage_menu_container.toggleClass('NB-menu-manage-hide-style-controls', !!options.hide_style_controls);
            if (options.hide_style_controls) {
                // Hide the separator before style controls
                $('.NB-menu-manage-theme', $manage_menu_container).prev('.NB-menu-separator').hide();
            }
            $('.NB-taskbar').css('z-index', 2);
            if (type == 'site') {
                if (inverse) {
                    $('li', $manage_menu_container).each(function () {
                        $(this).prependTo($(this).parent());
                    });
                    $manage_menu_container.corner('bottom 8px').corner('top 0px');
                    $('.NB-menu-manage-site-info', $manage_menu_container).hide();
                } else {
                    $manage_menu_container.corner('top 8px').corner('bottom 0px');
                }

                if ($item.hasClass('NB-task-manage')) {
                    $manage_menu_container.align($item, 'top -left', {
                        'top': 0,
                        'left': -2
                    });
                } else if (options.right) {
                    $manage_menu_container.align($item, '-top -left', {
                        'top': -34,
                        'left': 0
                    });
                } else {
                    $manage_menu_container.align($item, '-top left', {
                        'top': -24,
                        'left': 20
                    });
                }
                if (options.body) {
                    $manage_menu_container.appendTo(this.$s.$body);
                    $manage_menu_container.css('z-index', $("#simplemodal-container").css('z-index'));
                }
                $('.NB-task-manage').addClass('NB-hover');
            } else if (type == 'feed' || type == 'folder' || type == 'story' ||
                type == 'socialfeed' || type == 'starred' || type == 'search') {
                var left, top;
                // NEWSBLUR.log(['menu open', $item, inverse, toplevel, type]);
                if (inverse) {
                    var $align = $item;
                    if (type == 'feed' && options.from_story_feed_bar) {
                        left = 0;
                        top = 4;
                        $align = $('.NB-feedlist-manage-icon', $item.find('.NB-feed-story-header-feed'));
                    } else if (type == 'feed') {
                        left = toplevel ? 2 : -22;
                        top = toplevel ? 1 : 5;
                    } else if (type == 'socialfeed' || type == 'starred' || type == 'search') {
                        left = 2;
                        top = 4;
                    } else if (type == 'folder') {
                        left = toplevel ? 8 : -20;
                        top = toplevel ? 6 : 6;
                    } else if (type == 'story') {
                        left = 7;
                        top = 3;
                        $align = $('.NB-story-manage-icon,.NB-feed-story-manage-icon', $item);
                        if (!$align.is(':visible')) {
                            $align = $('.NB-storytitles-sentiment,.NB-feed-story-sentiment', $item);
                        }
                    }

                    $menu_anchor = $align;
                    $manage_menu_container.align($align, 'top -left', {
                        'top': -1 * top,
                        'left': left
                    });

                    // reader.js: rtl_corners rounds the mirrored corner in RTL.
                    $manage_menu_container.corner(NEWSBLUR.utils.rtl_corners('br 8px')).corner(NEWSBLUR.utils.rtl_corners('bl top 0px'));
                    $('li', $manage_menu_container).not('.NB-menu-manage-story-feed-submenu li').each(function () {
                        $(this).prependTo($(this).parent());
                    });
                } else {
                    var $align = $item;
                    if (type == 'feed' && options.from_story_feed_bar) {
                        left = 0;
                        top = 20;
                        $align = $('.NB-feedlist-manage-icon', $item.find('.NB-feed-story-header-feed'));
                    } else if (type == 'feed') {
                        left = toplevel ? 0 : -2;
                        top = toplevel ? 20 : 19;
                        $align = $('.NB-feedlist-manage-icon', $item);
                    } else if (type == 'socialfeed' || type == 'starred' || type == 'search') {
                        left = toplevel ? 0 : -18;
                        top = toplevel ? 20 : 21;
                        $align = $('.NB-feedlist-manage-icon', $item);
                    } else if (type == 'folder') {
                        left = toplevel ? 8 : -22;
                        top = toplevel ? 24 : 21;
                    } else if (type == 'story') {
                        left = 7;
                        top = 19;
                        $align = $('.NB-story-manage-icon,.NB-feed-story-manage-icon', $item);
                        if (!$align.is(':visible')) {
                            $align = $('.NB-storytitles-sentiment,.NB-feed-story-sentiment', $item);
                        }
                    }
                    $menu_anchor = $align;
                    $manage_menu_container.align($align, '-bottom -left', {
                        'top': top,
                        'left': left
                    });
                    // reader.js: rtl_corners rounds the mirrored corner in RTL.
                    $manage_menu_container.corner(NEWSBLUR.utils.rtl_corners('tr 8px')).corner(NEWSBLUR.utils.rtl_corners('tl bottom 0px'));
                }
            }
            $manage_menu_container.stop().css({ 'display': 'block', 'opacity': 1 });
            // reader.js: $.fn.align only knows LTR placements, so flip the menu around its anchor in RTL.
            NEWSBLUR.utils.mirror_aligned_element($manage_menu_container, $menu_anchor);

            // reader.js commits the final menu geometry before its first animated frame.
            (function () {
                var container_offset = $manage_menu_container.offset();
                var container_height = $manage_menu_container.outerHeight();
                var window_height = $(window).height();
                var margin = 12;
                var needs_scroll = false;
                var max_height;

                if (container_offset.top < margin) {
                    // Menu extends above viewport (inverse/upward menus)
                    max_height = container_height + container_offset.top - margin;
                    $manage_menu_container.css('top', margin);
                    needs_scroll = true;
                } else if (container_offset.top + container_height > window_height - margin) {
                    // Menu extends below viewport
                    max_height = window_height - container_offset.top - margin;
                    needs_scroll = true;
                }

                if (needs_scroll && max_height > 0) {
                    $manage_menu_container.css({
                        'max-height': max_height,
                        'overflow-y': 'auto',
                        'overflow-x': 'hidden'
                    });
                } else {
                    $manage_menu_container.css({
                        'max-height': '',
                        'overflow-y': '',
                        'overflow-x': ''
                    });
                }
            })();

            // Create and position the arrow tab
            if (type == 'feed' || type == 'folder' || type == 'story' ||
                type == 'socialfeed' || type == 'starred' || type == 'search') {
                var $arrow = $.make('div', { className: 'NB-menu-manage-arrow' }, [
                    $.make('div', { className: 'NB-icon' })
                ]);
                if (inverse) {
                    $arrow.corner('bottom 5px').corner('top 0px');
                    $manage_menu_container.append($arrow);
                    $manage_menu_container.addClass('NB-inverse');
                } else {
                    $arrow.corner('top 5px').corner('bottom 0px');
                    $manage_menu_container.prepend($arrow);
                    $manage_menu_container.removeClass('NB-inverse');
                }
            }

            NEWSBLUR.motion.cascade($manage_menu.children('li').not('.NB-menu-separator').toArray(), 7);
            NEWSBLUR.motion.enter($manage_menu_container[0], 0, 8);

            // Hide menu on click outside menu.
            _.defer(function () {
                var close_menu_handler = function (e) {
                    _.defer(function () {
                        $(document).bind('click.menu', function (e) {
                            // console.log(['click outside menu']);
                            self.hide_manage_menu(type, $item, false);
                        });
                    });
                };
                if (options.rightclick) {
                    // console.log(['mouseup.menu', close_menu_handler]);
                    $(document).one('mouseup.menu', close_menu_handler);
                } else {
                    // console.log(['close menu']);
                    close_menu_handler();
                }
            });

            // Hide menu on mouseout (on a delay).
            $manage_menu_container.hover(function () {
                clearTimeout(self.flags.closed_manage_menu);
            }, function () {
                clearTimeout(self.flags.closed_manage_menu);
                self.flags.closed_manage_menu = setTimeout(function () {
                    if (self.flags.closed_manage_menu) {
                        self.hide_manage_menu(type, $item, true);
                    }
                }, 1000);
            });

            // Hide menu on esc.
            $(document).add($('input,textarea', $manage_menu_container))
                .unbind('keydown.manage_menu')
                .bind('keydown.manage_menu', 'esc', function (e) {
                    e.preventDefault();
                    self.flags['showing_confirm_input_on_manage_menu'] = false;
                    self.hide_manage_menu(type, $item, true);
                });
            if (type == 'story') {
                var share = _.bind(function (e) {
                    e.preventDefault();
                    var story = NEWSBLUR.assets.get_story(story_id);
                    story.story_share_menu_view.mark_story_as_shared({ 'source': 'menu' });
                }, this);
                $('.NB-sideoption-share-comments', $manage_menu_container).on('keydown.story_share_submit', function (e) {
                    if (NEWSBLUR.KeyboardShortcuts && NEWSBLUR.KeyboardShortcuts.matches_editor_shortcut(e, 'submit_comment')) {
                        share(e);
                    }
                });
            }

            // Hide menu on scroll.
            var $scroll;
            this.flags['feed_list_showing_manage_menu'] = true;
            if (type == 'feed' && options.from_story_feed_bar) {
                $scroll = this.$s.$story_titles.add(this.$s.$feed_scroll);
            } else if (type == 'feed' || type == 'socialfeed' || type == 'starred' || type == 'search') {
                $scroll = this.$s.$feed_list.parent();
            } else if (type == 'story') {
                $scroll = this.$s.$story_titles.add(this.$s.$feed_scroll);
            }
            $scroll && $scroll.unbind('scroll.manage_menu').bind('scroll.manage_menu', function (e) {
                if (self.flags['feed_list_showing_manage_menu']) {
                    self.hide_manage_menu(type, $item, true);
                } else {
                    $scroll.unbind('scroll.manage_menu');
                }
            });

            // Feed flyout submenu hover behavior for story manage menu
            if (type == 'story') {
                var $feed_item = $('.NB-menu-manage-story-feed', $manage_menu_container);
                var $feed_submenu = $('.NB-menu-manage-story-feed-submenu', $manage_menu_container);
                if ($feed_item.length && $feed_submenu.length) {
                    $feed_submenu.data('feed_id', $manage_menu.data('feed_id'));
                    var show_timer, hide_timer;
                    $feed_item.on('mouseenter.feed_submenu', function () {
                        clearTimeout(hide_timer);
                        show_timer = setTimeout(function () {
                            // Repositioning would undo expand_folder_picker's slide of an open picker.
                            if (self.flags['showing_confirm_input_on_manage_menu'] && $feed_submenu.is(':visible')) return;
                            self.show_story_feed_submenu($feed_item, $feed_submenu, $manage_menu_container);
                        }, 100);
                    });
                    $feed_item.on('mouseleave.feed_submenu', function () {
                        clearTimeout(show_timer);
                        hide_timer = setTimeout(function () {
                            // Typing in an open folder picker shouldn't depend on where the mouse is.
                            if (self.flags['showing_confirm_input_on_manage_menu']) return;
                            self.hide_story_feed_submenu($feed_submenu);
                        }, 300);
                    });
                    $feed_submenu.on('mouseenter.feed_submenu', function () {
                        clearTimeout(hide_timer);
                        clearTimeout(self.flags.closed_manage_menu);
                    });
                    $feed_submenu.on('mouseleave.feed_submenu', function () {
                        hide_timer = setTimeout(function () {
                            if (self.flags['showing_confirm_input_on_manage_menu']) return;
                            self.hide_story_feed_submenu($feed_submenu);
                        }, 300);
                    });
                }
            }
        },

        hide_manage_menu: function (type, $item, animate) {
            var $manage_menu_container = $('.NB-menu-manage-container');
            var height = $manage_menu_container.outerHeight();
            if (this.flags['showing_confirm_input_on_manage_menu'] && animate) return;
            // NEWSBLUR.log(['hide_manage_menu', type, $item, animate, $manage_menu_container.css('opacity')]);

            clearTimeout(this.flags.closed_manage_menu);
            this.flags['feed_list_showing_manage_menu'] = false;
            $(document).unbind('click.menu');
            $(document).unbind('mouseup.menu');
            $(document).add($('input,textarea', $manage_menu_container))
                .unbind('keydown.manage_menu');

            if (this.model.preference('show_tooltips')) {
                $('.NB-task-manage').tipsy('enable');
            }

            if ($item) $item.removeClass('NB-showing-menu');
            this.$s.$body.removeClass('NB-mobile-sheet-open');

            if (animate) {
                $manage_menu_container.stop().animate({
                    'opacity': 0
                }, {
                    'duration': 250,
                    'queue': false,
                    'complete': function () {
                        $manage_menu_container.css({ 'display': 'none', 'opacity': 0, 'max-height': '', 'overflow-y': '', 'overflow-x': '' });
                    }
                });
            } else {
                $manage_menu_container.css({ 'display': 'none', 'opacity': 0, 'max-height': '', 'overflow-y': '', 'overflow-x': '' });
            }
            $('.NB-task-manage').removeClass('NB-hover');

            // Clean up feed flyout submenu event listeners and hide
            $('.NB-menu-manage-story-feed', $manage_menu_container).off('.feed_submenu');
            $('.NB-menu-manage-story-feed-submenu', $manage_menu_container).off('.feed_submenu');
            this.hide_story_feed_submenu($('.NB-menu-manage-story-feed-submenu'));

            this.blur_to_page({ manage_menu: true });
        },

        // ====================================
        // = Manage menu - Feed flyout submenu =
        // ====================================

        show_story_feed_submenu: function ($feed_item, $feed_submenu, $manage_menu_container) {
            $feed_item.addClass('NB-active');
            $feed_submenu.css('display', 'block');

            // Position the submenu to the right of the main menu
            // Use getBoundingClientRect for viewport-relative coordinates (position: fixed)
            var menu_rect = $manage_menu_container[0].getBoundingClientRect();
            var item_rect = $feed_item[0].getBoundingClientRect();
            var submenu_width = $feed_submenu.outerWidth();
            var window_width = $(window).width();

            var submenu_left = menu_rect.right - 2;
            var submenu_top = item_rect.top;

            if (NEWSBLUR.utils.is_rtl()) {
                // reader.js: in RTL the flyout opens to the left of the menu, falling
                // back to the right when there isn't room.
                submenu_left = menu_rect.left - submenu_width + 2;
                if (submenu_left < 0) {
                    submenu_left = menu_rect.right - 2;
                }
            } else if (submenu_left + submenu_width > window_width) {
                // If not enough space on the right, position to the left
                submenu_left = menu_rect.left - submenu_width + 2;
            }

            // Ensure submenu doesn't go below viewport
            var submenu_height = $feed_submenu.outerHeight();
            var window_height = $(window).height();
            if (submenu_top + submenu_height > window_height) {
                submenu_top = window_height - submenu_height - 4;
            }

            $feed_submenu.css({
                position: 'fixed',
                left: submenu_left,
                top: submenu_top,
                'z-index': (parseInt($manage_menu_container.css('z-index'), 10) || 10) + 1
            });
        },

        hide_story_feed_submenu: function ($feed_submenu) {
            if ($feed_submenu && $feed_submenu.length) {
                $feed_submenu.css('display', 'none');
                $('.NB-menu-manage-story-feed').removeClass('NB-active');
            }
        },

        // ======================
        // = Manage menu - Mute =
        // ======================

        update_mute_slider_value: function ($slider) {
            var index = parseInt($slider.val(), 10);
            var days = NEWSBLUR.utils.mute_slider_to_days(index);
            $slider.closest('.NB-mute-slider-container').find('.NB-mute-slider-save').text(NEWSBLUR.utils.format_mute_button_label(days));
        },

        show_confirm_mute_menu_item: function () {
            var self = this;
            var $mute = $('.NB-menu-manage-feed-mute');
            var $confirm = $('.NB-menu-manage-feed-mute-confirm');

            $mute.addClass('NB-menu-manage-feed-mute-cancel');
            $('.NB-menu-manage-title', $mute).text(gettext('Cancel mute'));
            $confirm.slideDown(500);

            var $slider = $('.NB-mute-slider', $confirm);
            $slider.val(6); // index 6 = 7 days = 1 week
            this.update_mute_slider_value($slider);
            $slider.off('input.mute').on('input.mute', function () {
                self.update_mute_slider_value($(this));
            });
            $slider.off('click.mute mousedown.mute').on('click.mute mousedown.mute', function (e) {
                e.stopPropagation();
            });
        },

        hide_confirm_mute_menu_item: function () {
            var $mute = $('.NB-menu-manage-feed-mute');
            var $confirm = $('.NB-menu-manage-feed-mute-confirm');

            $mute.removeClass('NB-menu-manage-feed-mute-cancel');
            // reader.js: a team site's item says it mutes for the team (make_team_menu_item).
            $('.NB-menu-manage-title', $mute).text($mute.attr('data-title') || gettext('Mute this site'));
            $confirm.slideUp(500);
        },

        // ========================
        // = Manage menu - Delete =
        // ========================

        show_confirm_delete_menu_item: function () {
            var $delete = $('.NB-menu-manage-feed-delete,.NB-menu-manage-folder-delete');
            var $confirm = $('.NB-menu-manage-feed-delete-confirm,.NB-menu-manage-folder-delete-confirm');

            $delete.addClass('NB-menu-manage-feed-delete-cancel');
            $('.NB-menu-manage-title', $delete).text(gettext('Cancel delete'));
            $confirm.slideDown(500);
        },

        hide_confirm_delete_menu_item: function () {
            var $delete = $('.NB-menu-manage-feed-delete,.NB-menu-manage-folder-delete');
            var $confirm = $('.NB-menu-manage-feed-delete-confirm,.NB-menu-manage-folder-delete-confirm');

            $delete.removeClass('NB-menu-manage-feed-delete-cancel');

            var text = $delete.hasClass('NB-menu-manage-folder-delete') ?
                gettext('Delete this folder') :
                gettext('Delete this site');
            // reader.js: a team site's item removes it from its team folder (make_team_menu_item).
            $('.NB-menu-manage-title', $delete).text($delete.attr('data-title') || text);
            $confirm.slideUp(500);
        },

        manage_menu_delete_feed: function (feed_id, $feed) {
            var self = this;
            feed_id = feed_id || this.active_feed;
            var feed = this.model.get_feed(feed_id);
            var feed_view = feed.get_view($feed, true);
            var team_place = $('.NB-menu-manage-container .NB-menu-manage').data('team_place');
            if (team_place && team_place.folder) {
                // reader.js: a team site leaves its team folder for everyone (apps/team/views.py remove_site).
                return this.team_menu_action('remove_site', _.extend({ feed_id: feed_id },
                    this.team_folder_param(team_place.folder, 'folder_id')), function () {
                        self.hide_manage_menu('feed', $feed);
                        if (feed_view) feed_view.delete_feed();
                    });
            }
            feed.delete_feed({ view: feed_view });
        },

        manage_menu_delete_search: function (search_model_id, $feed) {
            var search_model = NEWSBLUR.assets.get_search_feeds(search_model_id);
            NEWSBLUR.assets.delete_saved_search(search_model.get('feed_id'), search_model.get('query'), _.bind(function (e) {
                console.log(['Saved searches', e]);
            }, this));

        },

        show_confirm_unfollow_menu_item: function () {
            var $unfollow = $('.NB-menu-manage-socialfeed-delete');
            var $confirm = $('.NB-menu-manage-socialfeed-delete-confirm');

            $unfollow.addClass('NB-menu-manage-socialfeed-delete-cancel');
            $('.NB-menu-manage-title', $unfollow).text(gettext('Cancel unfollow'));
            $confirm.slideDown(500);
        },

        hide_confirm_unfollow_menu_item: function () {
            var $unfollow = $('.NB-menu-manage-socialfeed-delete,.NB-menu-manage-folder-delete');
            var $confirm = $('.NB-menu-manage-socialfeed-delete-confirm,.NB-menu-manage-folder-delete-confirm');

            $unfollow.removeClass('NB-menu-manage-socialfeed-delete-cancel');

            $('.NB-menu-manage-title', $unfollow).text(gettext('Unfollow'));
            $confirm.slideUp(500);
        },

        manage_menu_unfollow_feed: function (feed, $feed) {
            var self = this;
            var feed_id = feed || this.active_feed;

            this.model.unfollow_user(feed_id, function () {
                NEWSBLUR.app.feed_list.make_social_feeds();
            });
        },


        manage_menu_delete_folder: function (folder_title, $folder) {
            var self = this;
            var folder_view = NEWSBLUR.assets.folders.get_view($folder) ||
                this.active_folder.folder_view;
            var team_folder = folder_view.model.team_folder();

            if (team_folder) {
                // reader.js: a team folder goes for everyone, with the folders and sites inside it
                // (apps/team/views.py delete_folder).
                return this.team_menu_action('delete', { folder_id: team_folder.id }, function () {
                    self.hide_manage_menu('folder', $folder);
                    folder_view.delete_folder();
                });
            }
            folder_view.model.delete_folder();
        },

        // ========================
        // = Manage menu - Move =
        // ========================

        show_confirm_move_menu_item: function (feed_id, $feed) {
            var $move = $('.NB-menu-manage-feed-move,.NB-menu-manage-folder-move');
            var $confirm = $('.NB-menu-manage-feed-move-confirm,.NB-menu-manage-folder-move-confirm');
            var $save = $('.NB-menu-manage-move-save');

            var team_place = $('.NB-menu-manage-container .NB-menu-manage').data('team_place');
            if (team_place && team_place.folder) {
                // reader.js: a team folder or team site moves only between team folders, so the picker holds the
                // team's folders alone, each named by its path (apps/team/views.py move, move_site).
                var placed_in = _.isNumber(feed_id) ? team_place.folder_path : team_place.folder_path.slice(0, -1);
                this.folder_picker = {
                    feed_id: _.isNumber(feed_id) ? feed_id : null,
                    team: true,
                    multiple: false,
                    original: [JSON.stringify(placed_in)],
                    selected: [JSON.stringify(placed_in)],
                    moving_folder_path: _.isNumber(feed_id) ? null : team_place.folder_path
                };
            } else if (_.isNumber(feed_id)) {
                var feed = this.model.get_feed(feed_id);
                var in_folders = feed.in_folders();
                this.folder_picker = {
                    feed_id: feed_id,
                    multiple: true,
                    original: in_folders,
                    selected: in_folders
                };
            } else {
                // reader.js: a folder view's collection holds its children, so its parent is
                // the collection that holds the folder's own model.
                var folder_view = NEWSBLUR.assets.folders.get_view($feed) ||
                    this.active_folder.folder_view;
                var parent_path = folder_view.model.parent_path();
                var parent_value = JSON.stringify(parent_path);
                this.folder_picker = {
                    feed_id: null,
                    multiple: false,
                    original: [parent_value],
                    selected: [parent_value],
                    moving_folder_path: parent_path.concat([folder_view.model.get('folder_title')])
                };
            }
            this.folder_picker.query = '';
            this.folder_picker.highlighted = null;

            $('.NB-change-folders', $confirm).html(this.make_folder_picker());
            this.render_folder_picker();

            $move.addClass('NB-menu-manage-feed-move-cancel');
            $('.NB-menu-manage-title', $move).text(gettext('Cancel'));
            this.expand_folder_picker($confirm);
            $save.fadeIn(380);
            this.flags['showing_confirm_input_on_manage_menu'] = true;
        },

        make_folder_picker: function () {
            var self = this;
            var $input = $.make('input', {
                type: 'text',
                className: 'NB-folder-picker-filter-input',
                placeholder: gettext('Filter folders'),
                autocomplete: 'off',
                spellcheck: 'false'
            });

            $input.on('input', function () {
                var picker = self.folder_picker;
                picker.query = $input.val();
                picker.highlighted = picker.query ?
                    NEWSBLUR.folder_picker_utils.first_match(self.folder_picker_rows()) : null;
                self.render_folder_picker_rows();
                self.scroll_folder_picker_to('.NB-folder-option-highlighted');
            });
            $input.on('keydown', function (e) {
                self.handle_folder_picker_key(e, $input);
            });

            return $.make('div', { className: 'NB-folder-picker' }, [
                $.make('div', { className: 'NB-folder-picker-filter' }, [$input]),
                $.make('div', { className: 'NB-folder-picker-list' })
            ]);
        },

        // Flattens the Backbone folder collections into the plain tree that
        // folder_picker_utils.js builds rows from.
        folder_picker_tree: function (items) {
            var self = this;
            var tree = [];
            _.each(items.models || items, function (item) {
                if (item.is_folder()) {
                    tree.push({
                        title: item.get('folder_title'),
                        children: self.folder_picker_tree(item.folders)
                    });
                }
            });
            return tree;
        },

        folder_picker_rows: function () {
            var picker = this.folder_picker;
            var folders = NEWSBLUR.assets.get_folders();
            if (picker.team) {
                // reader.js: the team's top level folder and the folders under it, and none of the person's own.
                var team_root_title = this.model.team_root_title();
                folders = folders.filter(function (item) {
                    return item.is_folder() && item.get('folder_title') == team_root_title;
                });
            }
            var rows = NEWSBLUR.folder_picker_utils.build_rows(this.folder_picker_tree(folders), {
                selected: picker.selected,
                moving_folder_path: picker.moving_folder_path,
                path_values: picker.team,
                top_level_title: gettext('Top Level')
            });
            if (picker.team) rows = _.reject(rows, function (row) { return row.depth == 0; });
            return NEWSBLUR.folder_picker_utils.filter_rows(rows, picker.query);
        },

        make_folder_picker_row: function (row) {
            var picker = this.folder_picker;
            var class_names = _.compact([
                'NB-folder-option',
                row.selected && 'NB-folder-option-active',
                row.disabled && 'NB-folder-option-disabled',
                !row.matches && 'NB-folder-option-context',
                row.value === picker.highlighted && 'NB-folder-option-highlighted'
            ]);

            // Top Level has no icon of its own, so it keeps the plain folder from reader.css.
            return $.make('div', {
                className: class_names.join(' '),
                style: '--nb-folder-depth: ' + row.depth
            }, [
                $.make('div', { className: 'NB-folder-option-check' }),
                $.make('div', { className: 'NB-folder-option-icon' }, [row.depth > 0 && $.favicon_el('river:' + row.title)]),
                // reader.js: a folder's title is text, never markup; a team folder's is chosen by a manager.
                $.make('div', { className: 'NB-folder-option-title', dir: 'auto' }).text(row.title),
                (picker.feed_id && !picker.team && $.make('div', { className: 'NB-icon-add' }))
            ]).data('folder', row.value).data('depth', row.depth);
        },

        render_folder_picker: function () {
            this.render_folder_picker_rows();
            this.render_folder_picker_save();
        },

        render_folder_picker_rows: function () {
            var $list = $('.NB-menu-manage-container .NB-folder-picker-list');
            var scroll_top = $list.scrollTop();
            var rows = this.folder_picker_rows();

            $list.empty().append(_.map(rows, this.make_folder_picker_row, this));
            if (!rows.length) {
                $list.append($.make('div', { className: 'NB-folder-picker-empty' }, gettext('No folders match')));
            }
            $list.scrollTop(scroll_top);
        },

        render_folder_picker_save: function () {
            var picker = this.folder_picker;
            var $save = $('.NB-menu-manage-container .NB-menu-manage-move-save');
            var state = NEWSBLUR.folder_picker_utils.save_state(picker.selected, picker.original);
            var label;

            if (state.action == 'empty') {
                label = gettext('Select a folder');
            } else if (state.action == 'unchanged') {
                label = picker.multiple ? gettext('Select folders') : gettext('Select a folder');
            } else if (state.action == 'move') {
                var destination = picker.multiple ? state.folder : JSON.parse(state.folder).join(' › ');
                label = interpolate(gettext('Move to %(folder)s'), {
                    folder: destination || gettext('Top Level')
                }, true);
            } else {
                label = interpolate(ngettext("Save %(count)s folder", "Save %(count)s folders", state.count), { count: state.count }, true);
            }

            var disabled = state.action == 'empty' || state.action == 'unchanged';
            $save.toggleClass('NB-disabled', disabled)
                .attr('disabled', disabled ? 'disabled' : false)
                .attr('title', label)
                .text(label);
        },

        // Sizes the folder list to show every folder the window has room for, then slides
        // the menu so the whole picker stays on screen (folder_picker_utils.js: menu_top).
        expand_folder_picker: function ($confirm) {
            var self = this;
            var utils = NEWSBLUR.folder_picker_utils;
            // reader.js: a story's menu puts Change folders in its fixed-position feed flyout
            // (show_story_feed_submenu), so that flyout is the menu to size and slide.
            var $container = $confirm.closest('.NB-menu-manage-story-feed-submenu');
            if (!$container.length) $container = $('.NB-menu-manage-container');
            var $position = $('.NB-menu-manage-confirm-position', $confirm);
            var $list = $('.NB-folder-picker-list', $confirm);
            var margin = 12;
            var window_height = $(window).height();

            $container.css({ 'max-height': '', 'overflow-y': '', 'overflow-x': '' });
            var menu_height = $container.outerHeight();
            var offset_top = $container[0].getBoundingClientRect().top;
            var css_top = parseFloat($container.css('top'));

            $position.css('position', 'relative');
            $confirm.css({ 'height': 'auto', 'display': 'block' });
            var chrome_height = $confirm.outerHeight() - $list.outerHeight();
            var list_height = utils.list_height({
                content_height: $list[0].scrollHeight,
                available_height: window_height - 2 * margin - menu_height - chrome_height,
                min_height: 120
            });
            $list.css('height', list_height);
            var height = $confirm.height();
            $position.css('position', 'absolute');

            var new_offset_top = utils.menu_top({
                top: offset_top,
                height: menu_height,
                grow: height,
                window_height: window_height,
                margin: margin,
                inverse: $container.hasClass('NB-inverse')
            });
            if (menu_height + height > window_height - 2 * margin) {
                $container.css({ 'max-height': window_height - 2 * margin, 'overflow-y': 'auto', 'overflow-x': 'hidden' });
            }
            this.folder_picker.$container = $container;
            this.folder_picker.container_top = css_top;
            $container.animate({ 'top': css_top + new_offset_top - offset_top }, {
                'duration': 380,
                'easing': 'easeOutQuart',
                'queue': false
            });

            this.scroll_folder_picker_to('.NB-folder-option-active');
            $confirm.css({ 'height': 0 }).animate({ 'height': height }, {
                'duration': 380,
                'easing': 'easeOutQuart',
                'complete': function () {
                    var input = $('.NB-folder-picker-filter-input', $confirm)[0];
                    if (input) input.focus({ preventScroll: true });
                }
            });
        },

        scroll_folder_picker_to: function (selector) {
            var $list = $('.NB-menu-manage-container .NB-folder-picker-list');
            var $row = $(selector, $list).first();
            if (!$row.length) {
                $list.scrollTop(0);
                return;
            }

            var row_top = $row[0].offsetTop;
            var row_bottom = row_top + $row.outerHeight();
            var list_height = $list.innerHeight();
            if (row_top < $list.scrollTop() || row_bottom > $list.scrollTop() + list_height) {
                $list.scrollTop(row_top - list_height / 3);
            }
        },

        handle_folder_picker_key: function (e, $input) {
            var picker = this.folder_picker;
            var utils = NEWSBLUR.folder_picker_utils;

            if (e.which == 40 || e.which == 38) {
                e.preventDefault();
                picker.highlighted = utils.next_highlight(this.folder_picker_rows(), picker.highlighted, e.which == 40 ? 1 : -1);
                this.render_folder_picker_rows();
                this.scroll_folder_picker_to('.NB-folder-option-highlighted');
            } else if (e.which == 13) {
                e.preventDefault();
                // Enter picks the highlighted folder first, and a second Enter saves it.
                if (!_.isNull(picker.highlighted) && !_.isEqual(picker.selected, [picker.highlighted])) {
                    this.choose_folder_picker_folder(picker.highlighted);
                } else {
                    this.save_folder_picker();
                }
            } else if (e.which == 27) {
                e.preventDefault();
                e.stopPropagation();
                if ($input.val()) {
                    $input.val('').trigger('input');
                } else {
                    var $menu = $('.NB-menu-manage-container .NB-menu-manage');
                    this.flags['showing_confirm_input_on_manage_menu'] = false;
                    this.hide_manage_menu(picker.feed_id ? 'feed' : 'folder', $menu.data('$feed') || $menu.data('$folder'), true);
                }
            }
        },

        choose_folder_picker_folder: function (folder_value) {
            var picker = this.folder_picker;
            if (!picker.multiple && NEWSBLUR.folder_picker_utils.inside_moving_folder(
                picker.moving_folder_path, JSON.parse(folder_value)
            )) return;

            picker.selected = NEWSBLUR.folder_picker_utils.choose_folder(picker.selected, folder_value);
            picker.highlighted = folder_value;
            this.render_folder_picker();
        },

        toggle_folder_picker_folder: function (folder_value) {
            var picker = this.folder_picker;
            if (!picker.multiple) {
                return this.choose_folder_picker_folder(folder_value);
            }

            picker.selected = NEWSBLUR.folder_picker_utils.toggle_folder(picker.selected, folder_value);
            picker.highlighted = folder_value;
            this.render_folder_picker();
        },

        save_folder_picker: function () {
            var picker = this.folder_picker;
            var state = NEWSBLUR.folder_picker_utils.save_state(picker.selected, picker.original);
            if (state.action != 'move' && state.action != 'save') return;

            var $menu = $('.NB-menu-manage-container .NB-menu-manage');
            if (picker.feed_id) {
                this.manage_menu_move_feed(picker.feed_id, $menu.data('$feed'));
            } else {
                this.manage_menu_move_folder($menu.data('folder_name'), $menu.data('$folder'));
            }
        },

        show_add_folder_in_menu: function ($folder) {
            var self = this;

            if ($folder.next('.NB-add-folder-form').length) {
                this.render_folder_picker_rows();
                return;
            }
            $('.NB-menu-manage-container .NB-add-folder-form').remove();

            var $add = $.make('div', {
                className: 'NB-add-folder-form',
                style: '--nb-folder-depth: ' + ($folder.data('depth') + 1)
            }, [
                $.make('div', { className: 'NB-icon' }),
                $.make('input', { className: 'NB-input', placeholder: gettext("New folder name...") }),
                $.make('div', { className: 'NB-menu-manage-add-folder-save NB-modal-submit-green NB-modal-submit-button' }, gettext('Add'))
            ]).data('in_folder', $folder.data('folder'));
            $folder.after($add);

            $('input', $add).focus().bind('keyup', 'return', function (e) {
                self.add_folder_to_folder();
            }).bind('keyup', 'esc', function (e) {
                self.render_folder_picker_rows();
            });
        },

        add_folder_to_folder: function () {
            var $form = $('.NB-add-folder-form');
            var folder_name = $('.NB-input', $form).val();
            var parent_folder = $form.data('in_folder');

            this.model.save_add_folder(folder_name, parent_folder,
                $.rescope(this.post_add_folder_to_folder, this));
        },

        post_add_folder_to_folder: function (e, data) {
            if (data.folders) {
                NEWSBLUR.assets.folders.reset(_.compact(data.folders), { parse: true });
            }

            NEWSBLUR.assets.feeds.trigger('reset');

            this.render_folder_picker_rows();
        },

        manage_menu_move_feed: function (feed_id, $feed) {
            var self = this;
            var feed_id = feed_id || this.active_feed;
            var feed = this.model.get_feed(feed_id);
            var in_folders = this.folder_picker.selected;
            var feed_view = feed.get_view($feed);

            if (this.folder_picker.team) {
                var team_place = $('.NB-menu-manage-container .NB-menu-manage').data('team_place');
                var to_folder = this.model.team_folder_for_path(JSON.parse(in_folders[0]));
                if (!to_folder || this.folder_picker.moving) return;
                this.folder_picker.moving = true;
                // reader.js: a team site moves from the team folder this row places it in to the one picked
                // (apps/team/views.py move_site).
                return this.team_menu_action('move_site', _.extend({ feed_id: feed_id },
                    this.team_folder_param(team_place.folder, 'from_folder_id'),
                    this.team_folder_param(to_folder, 'to_folder_id')), function () {
                        self.folder_picker.moving = false;
                        self.hide_confirm_move_menu_item(true);
                        _.delay(function () { self.hide_manage_menu('feed', $feed); }, 500);
                    }, function () {
                        self.folder_picker.moving = false;
                    });
            }

            var moved = feed.move_to_folders(in_folders, { view: feed_view });
            this.hide_confirm_move_menu_item(moved);
            if (moved) {
                _.delay(_.bind(function () {
                    this.hide_manage_menu('feed', $feed, true);
                }, this), 500);
            }
        },

        manage_menu_move_folder: function (folder, $folder) {
            var picker = this.folder_picker;
            var to_folder = picker.selected[0];
            var folder_view = NEWSBLUR.assets.folders.get_view($folder) ||
                this.active_folder.folder_view;

            if (_.isUndefined(to_folder) || to_folder === picker.original[0]) {
                return this.hide_confirm_move_menu_item();
            }

            var to_folder_path = JSON.parse(to_folder);
            if (NEWSBLUR.folder_picker_utils.inside_moving_folder(picker.moving_folder_path, to_folder_path)) return;
            if (picker.moving) return;
            var self = this;
            var team_folder = folder_view.model.team_folder();
            if (picker.team && team_folder) {
                var parent = this.model.team_folder_for_path(to_folder_path);
                if (!parent) return;
                picker.moving = true;
                // reader.js: a team folder moves under another team folder for everyone (apps/team/views.py move).
                return this.team_menu_action('move', _.extend({ folder_id: team_folder.id },
                    this.team_folder_param(parent, 'parent_id')), function () {
                        picker.moving = false;
                        self.hide_confirm_move_menu_item(true);
                        _.delay(function () { self.hide_manage_menu('folder', $folder); }, 500);
                    }, function () {
                        picker.moving = false;
                    });
            }
            picker.moving = folder_view.model.move_to_folder(to_folder_path, {
                success: function () {
                    picker.moving = false;
                    if (self.folder_picker !== picker || !self.flags['showing_confirm_input_on_manage_menu']) return;
                    self.hide_confirm_move_menu_item(true);
                    _.delay(function () {
                        if (self.folder_picker === picker) self.hide_manage_menu('folder', $folder, true);
                    }, 500);
                },
                error: function (response) {
                    picker.moving = false;
                    window.alert(response.message || gettext('An error occurred. Please try again.'));
                }
            });
        },

        hide_confirm_move_menu_item: function (moved) {
            var $move_folder = $('.NB-menu-manage-folder-move');
            var $move_feed = $('.NB-menu-manage-feed-move');
            var $confirm_folder = $('.NB-menu-manage-folder-move-confirm');
            var $confirm_feed = $('.NB-menu-manage-feed-move-confirm');
            var $save = $(".NB-menu-manage-move-save");
            var picker = this.folder_picker;

            $move_folder.removeClass('NB-menu-manage-feed-move-cancel');
            $move_feed.removeClass('NB-menu-manage-feed-move-cancel');
            var text_folder = gettext('Move to folder');
            var text_feed = gettext('Change folders');
            if (moved) {
                text_folder = gettext('Moved');
                text_feed = gettext('Moved');
                $move_folder.addClass('NB-active');
                $move_feed.addClass('NB-active');
            } else {
                $move_folder.removeClass('NB-active');
                $move_feed.removeClass('NB-active');
            }
            $('.NB-menu-manage-title', $move_folder).text(text_folder);
            $('.NB-menu-manage-title', $move_feed).text(text_feed);
            $confirm_feed.slideUp(500);
            $confirm_folder.slideUp(500);
            $save.hide();
            // reader.js: expand_folder_picker slid the menu to fit the picker, so slide it back.
            if (picker && picker.$container) {
                picker.$container.css({ 'max-height': '', 'overflow-y': '', 'overflow-x': '' })
                    .animate({ 'top': picker.container_top }, { 'duration': 500, 'queue': false });
                picker.$container = null;
            }
            this.flags['showing_confirm_input_on_manage_menu'] = false;
        },

        manage_menu_mute_feed: function (feed_id, unmute, mute_duration_days) {
            var mute = !unmute;
            console.log(["Muting feed", feed_id, "mute:", mute, "duration:", mute_duration_days]);

            NEWSBLUR.reader.flags['reloading_feeds'] = true;
            var team_menu = !!$('.NB-menu-manage-container .NB-menu-manage').data('team_place');
            this.model.set_feed_mute(feed_id, mute, mute_duration_days, _.bind(function (data) {
                // reader.js: a team site the team has no room to un-mute says so in its menu
                // (apps/team/site_settings.py unmute_team_site).
                if (team_menu && data && data.code < 0) {
                    NEWSBLUR.reader.flags['reloading_feeds'] = false;
                    return this.show_team_menu_error(data.message);
                }
                this.flags['has_saved'] = true;
                NEWSBLUR.reader.flags['reloading_feeds'] = false;
                NEWSBLUR.reader.hide_feed_chooser_button();
                NEWSBLUR.assets.load_feeds();
                this.hide_manage_menu();
            }, this));
        },

        // ========================
        // = Manage menu - Rename =
        // ========================

        show_confirm_rename_menu_item: function () {
            var self = this;
            var $rename = $('.NB-menu-manage-feed-rename,.NB-menu-manage-folder-rename');
            var $confirm = $('.NB-menu-manage-feed-rename-confirm,.NB-menu-manage-folder-rename-confirm');
            var $position = $('.NB-menu-manage-confirm-position', $confirm);

            $rename.addClass('NB-menu-manage-feed-rename-cancel');
            $('.NB-menu-manage-title', $rename).text(gettext('Cancel rename'));
            $position.css('position', 'relative');
            var height = $confirm.height();
            $position.css('position', 'absolute');
            $confirm.css({ 'height': 0, 'display': 'block' }).animate({ 'height': height }, {
                'duration': 380,
                'easing': 'easeOutQuart'
            });
            $('input', $confirm).focus().select();
            this.flags['showing_confirm_input_on_manage_menu'] = true;
            $('.NB-menu-manage-feed-rename-confirm input.NB-menu-manage-title').bind('keyup', 'return', function (e) {
                var $t = $(e.target);
                var feed_id = $t.closest('.NB-menu-manage').data('feed_id');
                var $feed = $t.closest('.NB-menu-manage').data('$feed');
                self.manage_menu_rename_feed(feed_id, $feed);
            });
            $('.NB-menu-manage-folder-rename-confirm input.NB-menu-manage-title').bind('keyup', 'return', function (e) {
                var $t = $(e.target);
                var folder_name = $t.parents('.NB-menu-manage').data('folder_name');
                var $folder = $t.parents('.NB-menu-manage').data('$folder');
                self.manage_menu_rename_folder(folder_name, $folder);
            });
        },

        hide_confirm_rename_menu_item: function (renamed) {
            var $rename = $('.NB-menu-manage-feed-rename,.NB-menu-manage-folder-rename');
            var $confirm = $('.NB-menu-manage-feed-rename-confirm,.NB-menu-manage-folder-rename-confirm');

            $rename.removeClass('NB-menu-manage-feed-rename-cancel');
            var text = $rename.attr('data-title') || ($rename.hasClass('NB-menu-manage-folder-rename') ?
                gettext('Rename this folder') :
                gettext('Rename this site'));
            if (renamed) {
                text = gettext('Renamed');
                $rename.addClass('NB-active');
            } else {
                $rename.removeClass('NB-active');
            }
            $('.NB-menu-manage-title', $rename).text(text);
            $confirm.slideUp(500);
            this.flags['showing_confirm_input_on_manage_menu'] = false;
        },

        manage_menu_rename_feed: function (feed_id) {
            var feed_id = feed_id || this.active_feed;
            var feed = this.model.get_feed(feed_id);
            var new_title = $('.NB-menu-manage-feed-rename-confirm .NB-menu-manage-title').val();

            if (new_title.length > 0) feed.rename(new_title);
            this.hide_confirm_rename_menu_item(true);
        },

        manage_menu_rename_folder: function (folder, $folder) {
            var self = this;
            var new_folder_name = $('.NB-menu-manage-folder-rename-confirm .NB-menu-manage-title').val();
            var folder_view = NEWSBLUR.assets.folders.get_view($folder) ||
                this.active_folder.folder_view;
            var team_folder = folder_view.model.team_folder();

            if (team_folder) {
                if (!new_folder_name.length) return;
                // reader.js: a team folder is renamed for everyone, and the refusal of a title taken beside it or
                // with " - " in it stays in the menu (apps/team/views.py rename_folder).
                return this.team_menu_action('rename', { folder_id: team_folder.id, title: new_folder_name }, function () {
                    self.hide_confirm_rename_menu_item(true);
                });
            }
            if (new_folder_name.length > 0) folder_view.model.rename(new_folder_name);
            this.hide_confirm_rename_menu_item(true);
        },

        // =============================
        // = Manage Menu - Share Story =
        // =============================

        show_confirm_story_share_menu_item: function (story_id) {
            var self = this;
            if (!story_id) story_id = $('.NB-menu-manage').data('story_id');
            var story = NEWSBLUR.assets.get_story(story_id);
            var $share = $('.NB-menu-manage-story-share');
            var $confirm = $('.NB-menu-manage-story-share-confirm');
            var $story_share = story.story_share_menu_view.$el;
            var $position = $('.NB-menu-manage-confirm-position', $confirm);

            $share.addClass('NB-menu-manage-story-share-cancel');
            $('.NB-menu-manage-title', $share).text(gettext('Cancel share'));
            $confirm.css({ 'height': 0, 'display': 'block' });
            story.story_share_menu_view.toggle_feed_story_share_dialog({ immediate: true });
            $position.css('position', 'relative');
            var height = $story_share.height();
            $position.css('position', 'absolute');
            $confirm.css({ 'height': 0, 'display': 'block' }).animate({ 'height': height }, {
                'duration': 380,
                'easing': 'easeOutQuart'
            });
            $('textarea', $confirm).focus().select();
            this.flags['showing_confirm_input_on_manage_menu'] = true;
        },

        hide_confirm_story_share_menu_item: function (shared) {
            var story_id = $('.NB-menu-manage-container .NB-menu-manage').data('story_id');
            var story = NEWSBLUR.assets.get_story(story_id);
            var $share = $('.NB-menu-manage-story-share');
            var $confirm = $('.NB-menu-manage-story-share-confirm');

            $share.removeClass('NB-menu-manage-story-share-cancel');
            var text = gettext('Share to your Blurblog');
            if (shared) {
                text = gettext('Shared');
                $share.addClass('NB-active');
            } else {
                $share.removeClass('NB-active');
            }
            $('.NB-menu-manage-title', $share).text(text);
            $confirm.slideUp(500, _.bind(function () {
                if (shared && story) {
                    this.hide_manage_menu('story', story.story_title_view.$el, true);
                }
            }, this));
            this.flags['showing_confirm_input_on_manage_menu'] = false;

        },

        // ====================
        // = Dashboard Rivers =
        // ====================

        load_dashboard_rivers: function (force) {
            if (!NEWSBLUR.Globals.is_authenticated) return;
            if (!NEWSBLUR.assets.dashboard_rivers.length) {
                // Create dashboard rivers if none exist by choosing folders
                this.choose_dashboard_rivers();
                return;
            }
            if (!force && NEWSBLUR.app.dashboard_rivers) return;

            NEWSBLUR.app.dashboard_rivers = {
                'left': new NEWSBLUR.Views.DashboardRivers({ side: 'left' }),
                'right': new NEWSBLUR.Views.DashboardRivers({ side: 'right' })
            };
        },

        choose_dashboard_rivers: function () {
            var existing_rivers = NEWSBLUR.assets.dashboard_rivers;
            var sides = existing_rivers.count_sides();

            if (!existing_rivers.contains(function (river) {
                river.get('river_id') == "river:";
            })) {
                NEWSBLUR.assets.save_dashboard_river("river:", "left", 0, _.bind(function () {
                    NEWSBLUR.assets.save_dashboard_river("river:infrequent", "left", 1, _.bind(function () {
                        NEWSBLUR.assets.save_dashboard_river("river:global", "left", 2, _.bind(function () {
                            this.load_dashboard_rivers();
                        }, this), function (e) {
                            console.log(['Error saving dashboard river', e]);
                        });
                    }, this), function (e) {
                        console.log(['Error saving dashboard river', e]);
                    });
                }, this), function (e) {
                    console.log(['Error saving dashboard river', e]);
                });
            }
        },

        // ==========================
        // = Taskbar - Intelligence =
        // ==========================

        // reader.js: the Unread, Focus and Saved filters hide sites through classes on the body and the sidebar,
        // which load_intelligence_slider applies once the feeds arrive. views/feed_list_view.js starts the list's
        // entrance as soon as it draws, which is earlier, so the saved filter is applied up front and the cascade
        // only covers the rows that stay shown.
        apply_saved_feed_list_filter: function () {
            var unread_view = this.get_unread_view_score();
            // reader.js: load_intelligence_slider reads this flag before it sets it, so it goes back afterwards.
            var showing_starred = this.flags['feed_list_showing_starred'];
            this.flags['feed_list_showing_starred'] = unread_view >= 2;
            this.switch_feed_view_unread_view(Math.max(0, Math.min(unread_view, 2)));
            NEWSBLUR.app.sidebar_header.toggle_hide_read_preference();
            this.flags['feed_list_showing_starred'] = showing_starred;
        },

        load_intelligence_slider: function () {
            var self = this;
            var $slider = this.$s.$intelligence_slider;
            var unread_view = this.get_unread_view_score();

            if (unread_view == 0 && !NEWSBLUR.assets.preference('hide_read_feeds')) {
                unread_view = -1;
            }
            if (NEWSBLUR.motion && NEWSBLUR.motion.prepare_filter_stamp) {
                NEWSBLUR.motion.prepare_filter_stamp();
            }
            this.slide_intelligence_slider(unread_view, true);
        },

        toggle_focus_in_slider: function () {
            var $slider = this.$s.$intelligence_slider;
            var $focus = $(".NB-intelligence-slider-green", $slider);
            var $unread = $(".NB-intelligence-slider-yellow", $slider);
            var unread_view = this.get_unread_view_name();
            var all_mode = !NEWSBLUR.assets.preference('hide_read_feeds');
            var starred_mode = this.flags['feed_list_showing_starred'];
            if (!NEWSBLUR.assets.feeds.size()) return;

            var view_not_empty;
            if (unread_view == 'starred') {
                view_not_empty = NEWSBLUR.assets.starred_feeds.any(function (feed) {
                    return feed.get('count');
                });
            } else if (unread_view == 'positive') {
                view_not_empty = NEWSBLUR.assets.feeds.any(function (feed) {
                    return feed.get('ps');
                }) || NEWSBLUR.assets.social_feeds.any(function (feed) {
                    return feed.get('ps');
                });
            } else {
                view_not_empty = NEWSBLUR.assets.feeds.any(function (feed) {
                    return feed.get('ps') || feed.get('nt');
                }) || NEWSBLUR.assets.social_feeds.any(function (feed) {
                    return feed.get('ps') || feed.get('nt');
                });
            }
            $(".NB-feeds-list-empty").remove();
            // console.log(["toggle_focus_in_slider", unread_view, view_not_empty, starred_mode]);
            if (!view_not_empty && !all_mode && !starred_mode) {
                var $empty = $.make("div", { className: "NB-feeds-list-empty" }, [
                    unread_view == 'positive' ? gettext('You have no unread stories in Focus mode.') : gettext('You have no unread stories.'),
                    $.make('br'),
                    $.make('br'),
                    unread_view == 'positive' ? gettext('Switch to All or Unread.') : ""
                ]);
                this.$s.$feed_list.after($empty);
            } else if (!view_not_empty && starred_mode) {
                var $empty = $.make("div", { className: "NB-feeds-list-empty" }, [
                    gettext('You have no saved stories.'),
                    $.make('br'),
                    $.make('br'),
                    gettext('Switch to All or Unread.')
                ]);
                this.$s.$feed_list.after($empty);
            }
            // $focus.css('display', show_focus ? 'block' : 'none');
            // if (!show_focus) {
            //     $unread.addClass("NB-last");
            //     if (NEWSBLUR.assets.preference('unread_view') > 0) {
            //         this.slide_intelligence_slider(0);
            //     }
            // } else {
            //     $unread.removeClass("NB-last");
            //     this.model.preference('lock_green_slider', true);
            // }
        },

        slide_intelligence_slider: function (value, initial_load) {
            var $slider = this.$s.$intelligence_slider;
            var real_value = value;
            var previous_unread = NEWSBLUR.assets.preference('unread_view');
            var previous_index = previous_unread >= 2 ? 3 :
                previous_unread > 0 ? 2 :
                    (!(previous_unread < 0) && NEWSBLUR.assets.preference('hide_read_feeds') ? 1 : 0);
            var next_index = real_value >= 2 ? 3 :
                real_value > 0 ? 2 : (real_value <= -1 ? 0 : 1);

            var showing_starred = this.flags['feed_list_showing_starred'];
            this.flags['feed_list_showing_starred'] = value == 2;

            if (value <= -1) {
                value = 0;
                if (!initial_load) {
                    NEWSBLUR.assets.preference('hide_read_feeds', 0);
                }
                NEWSBLUR.assets.preference('unread_view', 0);
            } else if (value == 0) {
                if (!initial_load) {
                    NEWSBLUR.assets.preference('hide_read_feeds', 1);
                }
                NEWSBLUR.assets.preference('unread_view', 0);
            } else if (value >= 2) {
                if (!initial_load) {
                    NEWSBLUR.assets.preference('hide_read_feeds', 1);
                }
                NEWSBLUR.assets.preference('unread_view', 2);
            } else if (value > 0) {
                if (!initial_load) {
                    NEWSBLUR.assets.preference('hide_read_feeds', 1);
                }
                NEWSBLUR.assets.preference('unread_view', 1);
            }
            this.flags['unread_threshold_temporarily'] = null;
            this.switch_feed_view_unread_view(value);
            if (NEWSBLUR.app.story_titles_header && this.model.active_feed) {
                NEWSBLUR.app.story_titles_header.show_feed_hidden_story_title_indicator(true);
            }
            this.show_story_titles_above_intelligence_level({ 'animate': true, 'follow': true });
            // reader.js: a lower Focus threshold can make previously rejected catch-up hashes eligible again.
            if (this.realtime_new_stories) this.realtime_new_stories.rejected_catch_up = {};
            this.show_realtime_new_stories_pill();
            this.toggle_focus_in_slider();
            if (!initial_load && this.flags['feed_list_showing_starred'] != showing_starred) {
                this.reload_feed();
            }
            NEWSBLUR.app.sidebar_header.toggle_hide_read_preference();
            NEWSBLUR.app.sidebar_header.count();
            NEWSBLUR.assets.folders.update_all_folder_visibility();
            NEWSBLUR.app.feed_list.scroll_to_selected();
            if (!initial_load && NEWSBLUR.app.feed_list) {
                NEWSBLUR.app.feed_list.watch_feed_rows();
            }
            if (NEWSBLUR.app.dashboard_rivers && !initial_load) {
                NEWSBLUR.app.dashboard_rivers['left'].load_all_stories();
                NEWSBLUR.app.dashboard_rivers['right'].load_all_stories();
            }
            this.force_feeds_refresh();
            $('.NB-active', $slider).removeClass('NB-active');
            if (this.flags['feed_list_showing_starred']) {
                $('.NB-intelligence-slider-blue', $slider).addClass('NB-active');
            } else if (real_value < 0) {
                $('.NB-intelligence-slider-red', $slider).addClass('NB-active');
            } else if (real_value > 0) {
                $('.NB-intelligence-slider-green', $slider).addClass('NB-active');
            } else {
                $('.NB-intelligence-slider-yellow', $slider).addClass('NB-active');
            }
            if (!initial_load && next_index !== previous_index && NEWSBLUR.motion && NEWSBLUR.motion.filter_stamp) {
                this.show_intelligence_filter_stamp(next_index, previous_index);
            }
        },

        show_intelligence_filter_stamp: function (next_index, previous_index) {
            // reader.js mirrors IntelligenceFilterCalloutView.swift (Liquid Ink Stamp + live count chip).
            var $slider = this.$s.$intelligence_slider;
            var specs = [
                { kind: 'all', title: gettext('All Site Stories'), selector: '.NB-intelligence-slider-red' },
                { kind: 'unread', title: gettext('Unread Stories'), selector: '.NB-intelligence-slider-yellow' },
                { kind: 'focus', title: gettext('Focus Stories'), selector: '.NB-intelligence-slider-green' },
                { kind: 'saved', title: gettext('Saved Stories'), selector: '.NB-intelligence-slider-blue' }
            ];
            var spec = specs[next_index] || specs[1];
            var count = null;
            if (spec.kind === 'all' && NEWSBLUR.assets.feeds) {
                var active_count = NEWSBLUR.assets.feeds.select(function (f) { return f.get('active'); }).length;
                var total_sites = active_count || NEWSBLUR.assets.feeds.length;
                count = Inflector.commas(total_sites) + ' ' + (total_sites === 1 ? gettext('site') : gettext('sites'));
            } else if ((spec.kind === 'unread' || spec.kind === 'focus') && NEWSBLUR.assets.folders) {
                var counts = NEWSBLUR.app.sidebar_header && NEWSBLUR.app.sidebar_header.unread_counts;
                if (!counts) {
                    counts = NEWSBLUR.assets.folders.unread_counts();
                    if (NEWSBLUR.assets.social_feeds) {
                        counts = NEWSBLUR.assets.social_feeds.unread_counts(counts);
                    }
                }
                var num = spec.kind === 'focus' ? (counts['ps'] || 0) : ((counts['nt'] || 0) + (counts['ps'] || 0));
                count = Inflector.commas(Math.max(0, num));
            } else if (spec.kind === 'saved' && _.isNumber(this.model.starred_count)) {
                count = Inflector.commas(Math.max(0, this.model.starred_count));
            }
            NEWSBLUR.motion.filter_stamp({
                kind: spec.kind,
                title: spec.title,
                count: count,
                direction: next_index >= previous_index ? 1 : -1,
                anchor: $(spec.selector, $slider)[0]
            });
        },

        move_intelligence_slider: function (direction) {
            var unread_view = this.model.preference('unread_view');
            if (!this.model.preference('hide_read_feeds')) unread_view = -1;
            var value = unread_view + direction;
            this.slide_intelligence_slider(value);
        },

        clear_active_feed_date_filters: function () {
            NEWSBLUR.reader.flags.date_filter_start = null;
            NEWSBLUR.reader.flags.date_filter_end = null;
        },

        toggle_read_filter: function () {
            var read_filter = NEWSBLUR.assets.view_setting(this.active_feed, 'read_filter');
            var setting = {
                'read_filter': (read_filter == 'unread' ? 'all' : 'unread')
            };
            var changed = NEWSBLUR.assets.view_setting(this.active_feed, setting);
            if (!changed) return;

            NEWSBLUR.reader.reload_feed(setting);
        },

        switch_feed_view_unread_view: function (unread_view) {
            if (!_.isNumber(unread_view)) unread_view = this.get_unread_view_score();
            var $sidebar = this.$s.$sidebar;
            var unread_view_name = this.get_unread_view_name(unread_view);
            var $next_story_button = $('.NB-task-story-next-unread');
            var $story_title_indicator = $('.NB-story-title-indicator', this.$story_titles);

            this.$s.$body.removeClass('NB-intelligence-positive')
                .removeClass('NB-intelligence-neutral')
                .removeClass('NB-intelligence-negative')
                .removeClass('NB-intelligence-starred')
                .addClass('NB-intelligence-' + unread_view_name);

            $sidebar.removeClass('unread_view_positive')
                .removeClass('unread_view_neutral')
                .removeClass('unread_view_negative')
                .removeClass('unread_view_starred')
                .addClass('unread_view_' + unread_view_name);

            $next_story_button.removeClass('NB-task-story-next-positive')
                .removeClass('NB-task-story-next-neutral')
                .removeClass('NB-task-story-next-negative')
                .removeClass('NB-task-story-next-starred')
                .addClass('NB-task-story-next-' + unread_view_name);

            $story_title_indicator.removeClass('unread_threshold_positive')
                .removeClass('unread_threshold_neutral')
                .removeClass('unread_threshold_negative')
                .removeClass('unread_threshold_starred')
                .addClass('unread_threshold_' + unread_view_name);

            NEWSBLUR.assets.stories.each(function (story) {
                story.unset('visible');
            });
        },

        get_unread_view_score: function (ignore_temp) {
            // Classifier filter view always shows every matching story,
            // including ones trained to dislike/super-dislike. The
            // intelligence indicator still flips on each row so the user
            // can tell what they trained, but the stories don't vanish.
            if (this.flags['classifier_filter']) return -2;
            // reader.js: a list in relevance order hides nothing by training; training puts each story in a group
            // (common/relevance_order.js).
            if (NEWSBLUR.assets && NEWSBLUR.assets.stories && NEWSBLUR.assets.stories.relevance) return -2;
            if (this.flags['feed_list_showing_starred']) return -1;
            if (this.flags['unread_threshold_temporarily'] && !ignore_temp) {
                var score_name = this.flags['unread_threshold_temporarily'];
                if (score_name == 'neutral') {
                    return 0;
                } else if (score_name == 'negative') {
                    return -2;  // Must be <= -2 to include super-downvoted stories
                }
            }

            return this.model.preference('unread_view');
        },

        get_unread_view_name: function (unread_view, ignore_temp) {
            if (this.flags['unread_threshold_temporarily'] && !ignore_temp) {
                return this.flags['unread_threshold_temporarily'];
            }

            if (typeof unread_view == 'undefined' || unread_view === null) {
                unread_view = this.get_unread_view_score(ignore_temp);
            }

            if (this.flags['feed_list_showing_starred']) return 'starred';

            return (unread_view > 0
                ? 'positive'
                : unread_view < 0
                    ? 'negative'
                    : 'neutral');
        },

        get_unread_count: function (feed_id) {
            var total = 0;
            feed_id = feed_id || this.active_feed;
            var feed = this.model.get_feed(feed_id);

            if (_.contains(['starred', 'read'], feed_id)) {
                // Umm, no. Not yet.
            } else if (feed_id === this.active_feed &&
                (this.flags['timeless_view'] || this.flags['trending_view'])) {
                // reader.js: Compute unread counts from loaded stories in curated views instead of
                // falling through to subscribed folders; keep nt >= 1 while more pages remain in
                // neutral/negative views so Next Unread paginates automatically.
                var counts = { ps: 0, nt: 0, ng: 0 };
                NEWSBLUR.assets.stories.each(function (story) {
                    if (story.get('read_status')) return;
                    var score = story.score();
                    if (score > 0) {
                        counts.ps += 1;
                    } else if (score < 0) {
                        counts.ng += 1;
                    } else {
                        counts.nt += 1;
                    }
                });
                var unread_view_name = this.get_unread_view_name();
                if (!NEWSBLUR.assets.stories.no_more_stories &&
                    unread_view_name != 'positive' &&
                    this.counts['find_next_unread_on_page_of_feed_stories_load'] <
                        this.constants.FIND_NEXT_UNREAD_STORY_TRIES) {
                    counts.nt = Math.max(counts.nt, 1);
                }
                return counts;
            } else if (feed && feed.unread_counts) {
                return feed.unread_counts();
            } else if (this.flags['river_view'] && !this.flags['social_view']) {
                var collection;
                if (!this.active_folder || !this.active_folder.folder_view) {
                    // River blurblog gets a special collection
                    collection = NEWSBLUR.assets.folders;
                } else {
                    collection = this.active_folder.folders;
                }
                return collection.unread_counts();
            } else if (this.flags['river_view'] && this.flags['social_view']) {
                return NEWSBLUR.assets.social_feeds.unread_counts();
            }

            return {};
        },

        get_total_unread_count: function (feed_id) {
            var counts = this.get_unread_count(feed_id);
            var unread_view_name = this.get_unread_view_name();

            if (unread_view_name == 'positive') {
                return counts['ps'];
            } else if (unread_view_name == 'neutral') {
                return counts['ps'] + counts['nt'];
            } else if (unread_view_name == 'negative') {
                return counts['ps'] + counts['nt'] + counts['ng'];
            } else if (unread_view_name == 'starred') {
                return counts['st'];
            }
        },

        show_story_titles_above_intelligence_level: function (opts) {
            var defaults = {
                'unread_view_name': null,
                'animate': true,
                'follow': false,
                'temporary': false
            };
            var options = $.extend({}, defaults, opts);
            var self = this;
            var $story_titles = this.$s.$story_titles;
            var unread_view_name = options['unread_view_name'] || this.get_unread_view_name();

            if (this.model.stories.length > 18) {
                options['animate'] = false;
            }

            if (this.flags['unread_threshold_temporarily']) {
                options['temporary'] = true;
            }

            NEWSBLUR.assets.stories.trigger('render:intelligence', options);

            if (!NEWSBLUR.assets.preference('feed_view_single_story')) {
                _.delay(function () {
                    NEWSBLUR.app.story_list.reset_story_positions();
                }, 500);
            }

            NEWSBLUR.app.story_list.show_correct_explainer();

            // NEWSBLUR.log(['Showing correct stories', this.story_view, unread_view_name, $stories_show.length, $stories_hide.length]);
            if (_.contains(['split', 'list', 'grid', 'magazine'],
                NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                NEWSBLUR.app.story_titles.fill_out();
            } else {
                NEWSBLUR.app.story_list.fill_out();
            }

            if (options.follow && this.active_story) {
                NEWSBLUR.app.story_list.scroll_to_selected_story(self.active_story);
                NEWSBLUR.app.story_titles.scroll_to_selected_story(self.active_story);
            }
        },

        // ===================
        // = Feed Refreshing =
        // ===================

        force_instafetch_stories: function (feed_id) {
            var self = this;
            feed_id = feed_id || this.active_feed;
            var feed = this.model.get_feed(feed_id);
            if (!feed) return;
            feed.set({
                fetched_once: false,
                has_exception: false
            });

            NEWSBLUR.app.story_titles.show_fetching_indicator();
            this.poll_for_fetch_completion(feed_id);

            this.model.save_exception_retry(feed_id, _.bind(this.force_feed_refresh, this, feed_id),
                NEWSBLUR.app.taskbar_info.show_stories_error);
        },

        setup_socket_realtime_unread_counts: function (force) {
            if (!force && NEWSBLUR.Globals.is_anonymous) return;
            // if (!force && !NEWSBLUR.Globals.is_premium) return;
            if (this.socket && !this.socket.connected) {
                NEWSBLUR.log(["Reconnecting to existing socket..."]);
                if (this.flags.socket_ever_connected) {
                    this.flags.needs_story_list_catch_up = true;
                }
                this.socket.connect();
            } else if (force || !this.socket || !this.socket.connected) {
                var server = window.location.protocol + '//' + window.location.hostname;
                var https = _.string.startsWith(window.location.protocol, 'https');
                var local = false && _.any(['nb.local.com'], function (hostname) {
                    return _.string.contains(window.location.host, hostname);
                });
                // Use the actual port from the URL to support worktrees
                var port = window.location.port || (https ? 443 : 80);
                if (local) {
                    port = https ? 8889 : 8888;
                }

                NEWSBLUR.log(["Creating new socket connection to", server + ":" + port]);

                this.socket = this.socket || io.connect(server + ":" + port, {
                    path: "/v3/socket.io",
                    reconnectionDelay: 2000,
                    connectTimeout: 45000,
                    pingTimeout: 60000,
                    pingInterval: 25000,
                    transports: ['websocket'],
                    upgrade: false
                });

                // reader.js: Socket.IO v4 reports inbound Engine.IO pings as 'packet' on socket.io.engine
                // rather than 'ping' on the socket; track activity and avoid stacking listeners on reconnect.
                var record_socket_activity = _.bind(function () {
                    this.last_socket_activity_at = Date.now();
                }, this);
                var attach_engine_packet_listener = _.bind(function () {
                    var engine = this.socket && this.socket.io && this.socket.io.engine;
                    if (!engine || typeof engine.on !== 'function') return;
                    if (this.socket_tracked_engine === engine && this.socket_engine_packet_handler) return;
                    if (this.socket_tracked_engine && this.socket_engine_packet_handler &&
                        typeof this.socket_tracked_engine.off === 'function') {
                        this.socket_tracked_engine.off('packet', this.socket_engine_packet_handler);
                    }
                    this.socket_tracked_engine = engine;
                    this.socket_engine_packet_handler = record_socket_activity;
                    engine.on('packet', record_socket_activity);
                }, this);
                if (typeof this.socket.onAny === 'function' && this.socket_any_socket !== this.socket) {
                    this.socket_any_socket = this.socket;
                    this.socket.onAny(record_socket_activity);
                }

                // Debug socket connection events
                this.socket.on('connect_error', _.bind(function (error) {
                    NEWSBLUR.log(["Socket connect_error:", error.message]);
                }, this));

                this.socket.on('connect_timeout', _.bind(function () {
                    NEWSBLUR.log(["Socket connect_timeout"]);
                }, this));

                // reader.js: in Socket.IO v4, reconnect lifecycle events fire on the Manager (socket.io).
                if (this.socket.io && typeof this.socket.io.on === 'function' &&
                    this.socket_tracked_manager !== this.socket.io) {
                    this.socket_tracked_manager = this.socket.io;
                    this.socket.io.on('reconnect', _.bind(function (attempt_number) {
                        NEWSBLUR.log(["Socket reconnected after", attempt_number, "attempts"]);
                    }, this));

                    this.socket.io.on('reconnect_attempt', _.bind(function (attempt_number) {
                        NEWSBLUR.log(["Socket reconnect attempt #", attempt_number]);
                    }, this));

                    this.socket.io.on('reconnect_error', _.bind(function (error) {
                        NEWSBLUR.log(["Socket reconnect_error:", error && error.message]);
                    }, this));

                    this.socket.io.on('reconnect_failed', _.bind(function () {
                        NEWSBLUR.log(["Socket reconnect_failed"]);
                    }, this));
                }

                this.socket.on('error', _.bind(function (error) {
                    NEWSBLUR.log(["Socket error:", error]);
                }, this));

                // this.socket.refresh_feeds = _.debounce(_.bind(this.force_feeds_refresh, this), 1000*10);
                this.socket.on('connect', _.bind(function () {
                    var now = Date.now();
                    this.last_socket_activity_at = now;
                    this.last_heartbeat_time = now;
                    attach_engine_packet_listener();

                    var should_catch_up = !!this.flags.needs_story_list_catch_up;
                    this.flags.socket_ever_connected = true;
                    this.flags.needs_story_list_catch_up = false;

                    var active_feeds = this.send_socket_active_feeds();
                    NEWSBLUR.log(["Connected to real-time pubsub with " + active_feeds.length + " feeds at", new Date().toISOString()]);
                    this.flags.feed_refreshing_in_realtime = true;
                    this.setup_feed_refresh();
                    NEWSBLUR.assets.stories.retry_failed_marked_read_stories();

                    // $('.NB-module-content-account-realtime-subtitle').html($.make('b', 'Updating in real-time'));
                    $('.NB-module-content-account-realtime').attr('title', gettext('Updating sites in real-time...')).removeClass('NB-error').addClass('NB-active');
                    this.apply_tipsy_titles();

                    if (should_catch_up) {
                        this.schedule_realtime_catch_up();
                    }
                }, this));

                this.socket.removeAllListeners('feed:update');
                this.socket.on('feed:update', _.bind(this.handle_realtime_update, this));

                this.socket.removeAllListeners('feed:story:new');
                this.socket.on('feed:story:new', _.bind(function (feed_id, message) {
                    var story_hash = message.split(',')[0];
                    var timestamp = message.split(',')[1];
                    NEWSBLUR.log(['Real-time new story', feed_id, story_hash, timestamp, message]);
                    if (NEWSBLUR.app.dashboard_rivers) {
                        NEWSBLUR.app.dashboard_rivers['left'].new_story(story_hash, timestamp);
                        NEWSBLUR.app.dashboard_rivers['right'].new_story(story_hash, timestamp);
                    }
                    this.handle_realtime_new_story(story_hash, timestamp);
                }, this));

                this.socket.removeAllListeners(NEWSBLUR.Globals.username);
                this.socket.removeAllListeners("user:update");
                this.socket.on('user:update', _.bind(this.handle_realtime_update, this));

                // Ask AI streaming event listeners
                this.socket.removeAllListeners('ask_ai:start');
                this.socket.on('ask_ai:start', _.bind(this.handle_ask_ai_start, this));

                this.socket.removeAllListeners('ask_ai:chunk');
                this.socket.on('ask_ai:chunk', _.bind(this.handle_ask_ai_chunk, this));

                this.socket.removeAllListeners('ask_ai:complete');
                this.socket.on('ask_ai:complete', _.bind(this.handle_ask_ai_complete, this));

                this.socket.removeAllListeners('ask_ai:error');
                this.socket.on('ask_ai:error', _.bind(this.handle_ask_ai_error, this));

                this.socket.removeAllListeners('ask_ai:usage');
                this.socket.on('ask_ai:usage', _.bind(this.handle_ask_ai_usage, this));

                // Archive Assistant streaming event listeners
                this.socket.removeAllListeners('archive_assistant:start');
                this.socket.on('archive_assistant:start', _.bind(this.handle_archive_assistant_start, this));

                this.socket.removeAllListeners('archive_assistant:chunk');
                this.socket.on('archive_assistant:chunk', _.bind(this.handle_archive_assistant_chunk, this));

                this.socket.removeAllListeners('archive_assistant:tool_call');
                this.socket.on('archive_assistant:tool_call', _.bind(this.handle_archive_assistant_tool_call, this));

                this.socket.removeAllListeners('archive_assistant:tool_result');
                this.socket.on('archive_assistant:tool_result', _.bind(this.handle_archive_assistant_tool_result, this));

                this.socket.removeAllListeners('archive_assistant:complete');
                this.socket.on('archive_assistant:complete', _.bind(this.handle_archive_assistant_complete, this));

                this.socket.removeAllListeners('archive_assistant:error');
                this.socket.on('archive_assistant:error', _.bind(this.handle_archive_assistant_error, this));

                this.socket.removeAllListeners('archive_assistant:truncated');
                this.socket.on('archive_assistant:truncated', _.bind(this.handle_archive_assistant_truncated, this));

                // Web Feed streaming event listeners
                this.socket.removeAllListeners('webfeed:start');
                this.socket.on('webfeed:start', _.bind(this.handle_webfeed_start, this));

                this.socket.removeAllListeners('webfeed:progress');
                this.socket.on('webfeed:progress', _.bind(this.handle_webfeed_progress, this));

                this.socket.removeAllListeners('webfeed:variants');
                this.socket.on('webfeed:variants', _.bind(this.handle_webfeed_variants, this));

                this.socket.removeAllListeners('webfeed:complete');
                this.socket.on('webfeed:complete', _.bind(this.handle_webfeed_complete, this));

                this.socket.removeAllListeners('webfeed:error');
                this.socket.on('webfeed:error', _.bind(this.handle_webfeed_error, this));

                this.socket.removeAllListeners('webfeed:subscribe_update');
                this.socket.on('webfeed:subscribe_update', _.bind(this.handle_webfeed_subscribe_update, this));

                // Reorganize with AI progress, relayed by node/reorganize.coffee
                this.socket.removeAllListeners('reorganize:start');
                this.socket.on('reorganize:start', _.bind(this.handle_reorganize_event, this, 'start'));

                this.socket.removeAllListeners('reorganize:progress');
                this.socket.on('reorganize:progress', _.bind(this.handle_reorganize_event, this, 'progress'));

                this.socket.removeAllListeners('reorganize:ready');
                this.socket.on('reorganize:ready', _.bind(this.handle_reorganize_event, this, 'ready'));

                this.socket.removeAllListeners('reorganize:error');
                this.socket.on('reorganize:error', _.bind(this.handle_reorganize_event, this, 'error'));

                // reader.js: another owner or manager changed the team's proposal (apps/reorganize/team_proposals.py).
                this.socket.removeAllListeners('reorganize:changed');
                this.socket.on('reorganize:changed', _.bind(this.handle_reorganize_event, this, 'changed'));

                // Describe feed search streaming listeners (apps/describe/tasks.py via node/describe.coffee)
                _.each(['start', 'phase', 'queries', 'candidates', 'verdicts', 'remove', 'complete', 'error', 'usage'], _.bind(function (event_type) {
                    this.socket.removeAllListeners('describe:' + event_type);
                    this.socket.on('describe:' + event_type, _.bind(this.handle_describe_event, this));
                }, this));

                // Archive Extension real-time event listeners
                this.socket.removeAllListeners('archive:new');
                this.socket.on('archive:new', _.bind(this.handle_archive_new, this));

                this.socket.removeAllListeners('archive:deleted');
                this.socket.on('archive:deleted', _.bind(this.handle_archive_deleted, this));

                this.socket.removeAllListeners('archive:categories');
                this.socket.on('archive:categories', _.bind(this.handle_archive_categories, this));

                // Briefing generation progress event listeners
                this.socket.removeAllListeners('briefing:start');
                this.socket.on('briefing:start', _.bind(this.handle_briefing_start, this));

                this.socket.removeAllListeners('briefing:progress');
                this.socket.on('briefing:progress', _.bind(this.handle_briefing_progress, this));

                this.socket.removeAllListeners('briefing:complete');
                this.socket.on('briefing:complete', _.bind(this.handle_briefing_complete, this));

                this.socket.removeAllListeners('briefing:error');
                this.socket.on('briefing:error', _.bind(this.handle_briefing_error, this));

                // Media player position sync from other tabs
                this.socket.removeAllListeners('media:update');
                this.socket.on('media:update', _.bind(function (data) {
                    if (NEWSBLUR.app.media_player) {
                        NEWSBLUR.app.media_player.handle_media_update(data);
                    }
                }, this));

                this.socket.on('disconnect', _.bind(function (reason) {
                    NEWSBLUR.log(["Lost connection to real-time pubsub due to:", reason, "at", new Date().toISOString(), "Falling back to polling."]);
                    clearTimeout(this.realtime_catch_up_timer);
                    this.realtime_catch_up_timer = null;
                    this.flags.needs_story_list_catch_up = true;
                    this.flags.feed_refreshing_in_realtime = false;
                    this.setup_feed_refresh();
                    // $('.NB-module-content-account-realtime-subtitle').html($.make('b', 'Updating every 60 sec'));
                    $('.NB-module-content-account-realtime').attr('title', interpolate(ngettext("Updating sites every %(count)s second...", "Updating sites every %(count)s seconds...", this.flags.refresh_interval), {count: this.flags.refresh_interval}, true)).addClass('NB-error').removeClass('NB-active');
                    this.apply_tipsy_titles();
                }, this));

                this.socket.on('error', _.bind(function (error) {
                    NEWSBLUR.log(["Can't connect to real-time pubsub:", error]);
                    this.flags.feed_refreshing_in_realtime = false;
                    this.setup_feed_refresh();
                    // $('.NB-module-content-account-realtime-subtitle').html($.make('b', 'Updating every 60 sec'));
                    $('.NB-module-content-account-realtime').attr('title', interpolate(ngettext("Updating sites every %(count)s second...", "Updating sites every %(count)s seconds...", this.flags.refresh_interval), {count: this.flags.refresh_interval}, true)).addClass('NB-error').removeClass('NB-active');
                    this.apply_tipsy_titles();
                    _.delay(_.bind(this.setup_socket_realtime_unread_counts, this), Math.random() * 60 * 1000);
                }, this));

                // reader.js: heartbeat detects both OS sleep timer drift and silently blackholed sockets while active.
                clearInterval(this.socket_heartbeat_interval);
                this.socket_heartbeat_interval = setInterval(_.bind(function () {
                    if (this.socket && this.socket.connected) {
                        var now = Date.now();
                        var timer_stalled = this.last_heartbeat_time && (now - this.last_heartbeat_time > 70000);
                        var activity_stalled = this.last_socket_activity_at && (now - this.last_socket_activity_at > 70000);
                        if (timer_stalled || activity_stalled) {
                            NEWSBLUR.log(["Socket heartbeat missed, reconnecting...",
                                "Last heartbeat:", this.last_heartbeat_time ? new Date(this.last_heartbeat_time).toISOString() : "none",
                                "Last activity:", this.last_socket_activity_at ? new Date(this.last_socket_activity_at).toISOString() : "none",
                                "Current time:", new Date(now).toISOString()]);
                            this.flags.needs_story_list_catch_up = true;
                            this.socket.disconnect();
                            this.socket.connect();
                        }
                        this.last_heartbeat_time = now;
                    }
                }, this), 30000); // Check every 30 seconds
            }

            // this.watch_navigator_online();
        },

        // reader.js: check socket health on tab visibility return, wakeup, or online event so a dropped or
        // silently dead connection reconnects immediately instead of waiting for Socket.IO's pingTimeout.
        ensure_socket_connected_on_return: function () {
            if (NEWSBLUR.Globals.is_anonymous) return;
            if (!this.socket) {
                this.setup_socket_realtime_unread_counts();
                return;
            }
            if (!this.socket.connected) {
                if (this.flags.socket_ever_connected) {
                    this.flags.needs_story_list_catch_up = true;
                }
                this.socket.connect();
                return;
            }
            if (this.last_socket_activity_at &&
                (Date.now() - this.last_socket_activity_at) > this.constants.REALTIME_STALE_SOCKET_MS) {
                NEWSBLUR.log(["Socket stale on return, forcing reconnect...",
                    "Silent for:", Date.now() - this.last_socket_activity_at, "ms"]);
                this.flags.needs_story_list_catch_up = true;
                this.socket.disconnect();
                this.socket.connect();
            }
        },

        handle_realtime_update: function (username, message) {
            if (_.isNumber(username) || !isNaN(username)) {
                var feed_id = username;
                NEWSBLUR.log(['Real-time feed update', feed_id, message]);
                var feed = this.model.get_feed(feed_id);
                if (feed && !feed.get('fetched_once')) {
                    NEWSBLUR.app.story_titles.hide_fetching_indicator();
                    this.force_feed_refresh(feed_id);
                } else {
                    this.feed_unread_count(feed_id, {
                        realtime: true
                    });
                }
            } else {
                NEWSBLUR.log(['Real-time user update', username, message]);
                if (this.flags.social_view) return;
                var story_read_update = /^story:(read|unread):(.+)$/.exec(message);
                if (_.string.startsWith(message, 'feed:')) {
                    feed_id = parseInt(message.replace('feed:', ''), 10);
                    var active_feed_ids = [];
                    if (this.active_folder && this.active_folder.length) {
                        active_feed_ids = this.active_folder.feed_ids_in_folder();
                    }
                    // reader.js: In briefing view, suppress feed count refresh for
                    // feeds with stories we just read (same pattern as river views).
                    // The briefing curated stories span many feeds, so treat all
                    // collection feed_ids as active to preserve optimistic updates.
                    if (this.flags.briefing_view && NEWSBLUR.assets.stories) {
                        var briefing_feed_ids = NEWSBLUR.assets.stories.pluck('story_feed_id');
                        active_feed_ids = _.union(active_feed_ids, briefing_feed_ids);
                    }
                    if (feed_id != this.active_feed &&
                        !_.contains(active_feed_ids, feed_id)) {
                        NEWSBLUR.log(['Real-time user update for feed', username, feed_id]);
                        this.feed_unread_count(feed_id);
                        this.follow_team_bulk_change([feed_id], { feed_message: true });
                    } else {
                        // reader.js: the open list's own counts follow its story messages, except after a whole
                        // team site was marked or put back (follow_team_bulk_change), which recounts it.
                        this.follow_team_bulk_change([feed_id], { recount: true, feed_message: true });
                    }
                } else if (story_read_update) {
                    var story_hash = story_read_update[2];
                    var read_status = story_read_update[1] === 'read' ? 1 : 0;
                    this.note_team_story_message(story_hash, !read_status);
                    read_status = this.heard_story_read_status(story_hash, read_status);
                    // reader.js: the open list's copy first, which moves the open site's count when the story
                    // changes there (stories.js mark_read_pubsub, mark_unread_pubsub), then every other copy.
                    if (read_status) {
                        NEWSBLUR.assets.stories.mark_read_pubsub(story_hash);
                    } else {
                        NEWSBLUR.assets.stories.mark_unread_pubsub(story_hash);
                    }
                    this.apply_story_read_status(story_hash, read_status);
                } else if (_.string.startsWith(message, 'team:read:')) {
                    this.heard_team_reader(message);
                } else if (_.string.startsWith(message, 'team:story:')) {
                    this.heard_team_story(message);
                } else if (_.string.startsWith(message, 'team:comment:')) {
                    this.heard_team_comment(message);
                } else if (_.string.startsWith(message, 'team:notice:')) {
                    this.heard_team_notice(message);
                } else if (_.string.startsWith(message, 'team:notices_seen:')) {
                    this.heard_team_notices_seen(message);
                } else if (_.string.startsWith(message, 'team:presence:')) {
                    this.heard_team_presence(message);
                } else if (_.string.startsWith(message, 'team:away:')) {
                    this.heard_team_away(message);
                } else if (_.string.startsWith(message, 'team:handoff:')) {
                    this.heard_team_handoff(message);
                } else if (_.string.startsWith(message, 'team:test:')) {
                    this.heard_team_test(message);
                } else if (_.string.startsWith(message, 'relevance:vote:')) {
                    this.heard_relevance_vote(message);
                } else if (_.string.startsWith(message, 'relevance:ranked:')) {
                    // reader.js: the background ranked the stories the open list's snapshot left in Neutral. The list
                    // offers Sort again rather than reordering itself (common/relevance_order.js heard_ranked).
                    if (NEWSBLUR.relevance_order.heard_ranked(this.relevance_state(), message) && NEWSBLUR.app.story_titles) {
                        NEWSBLUR.app.story_titles.draw_relevance();
                    }
                } else if (_.string.startsWith(message, 'story:invalidate:')) {
                    this.recheck_committed_story_reads(message.slice('story:invalidate:'.length).split(','));
                } else if (_.string.startsWith(message, 'story:starred') ||
                    _.string.startsWith(message, 'story:unstarred')) {
                    this.update_starred_counts();
                } else if (_.string.startsWith(message, 'social:')) {
                    if (message != this.active_feed) {
                        NEWSBLUR.log(['Real-time user update for social', username, message]);
                        this.feed_unread_count(message);
                    }
                } else if (message == "interaction:new") {
                    this.update_interactions_count();
                } else if (_.string.startsWith(message, "notification:setup:")) {
                    message = message.replace('notification:setup:', '');
                    this.push_notification_setup(parseInt(message, 10));
                } else if (_.string.startsWith(message, "notification:")) {
                    message = message.replace('notification:', '');
                    var story_hash = message.slice(0, message.indexOf(','));
                    var story_title = message.slice(message.indexOf(',') + 1);
                    this.push_notification(story_hash, story_title);
                } else if (_.string.startsWith(message, "search_index_complete:")) {
                    message = message.replace('search_index_complete:', '');
                    if (NEWSBLUR.app.active_search) {
                        NEWSBLUR.app.active_search.update_indexing_progress(message);
                    }
                } else if (_.string.startsWith(message, "discover_index_complete:")) {
                    message = message.replace('discover_index_complete:', '');
                    this.update_discover_indexing_progress(message);
                } else if (_.string.startsWith(message, "refresh:")) {
                    var feeds = message.replace('refresh:', '').split(",");
                    this.force_feeds_refresh(null, false, feeds);
                    this.follow_team_bulk_change(feeds);
                    this.team_coverage_heard();
                } else if (_.string.startsWith(message, "reload:")) {
                    this.follow_team_bulk_change(null);
                    if (!NEWSBLUR.reader.flags['reloading_feeds']) {
                        console.log(["Reloading feeds due to server reload", NEWSBLUR.reader.flags['reloading_feeds']]);
                        if (NEWSBLUR.reader.flags['waiting_for_mark_unread']) {
                            NEWSBLUR.reader.flags['waiting_for_mark_unread'] = false;
                            NEWSBLUR.reader.force_feeds_refresh(function () {
                                NEWSBLUR.reader.finish_count_unreads_after_import();
                            }, true);
                        } else {
                            NEWSBLUR.assets.load_feeds();
                        }
                    }
                    // reader.js: an open team dialog's Folders tab follows a change a teammate made to the
                    // team's folders (reader_team.js folders_changed). It hears it while the feed list holds its
                    // own reload too: the dialog's own change holds it (reader_team.js hold_feed_list), and the
                    // dialog then reads the folders again once that change is in.
                    if (NEWSBLUR.team_dialog && NEWSBLUR.team_dialog.folders_changed) {
                        NEWSBLUR.team_dialog.folders_changed();
                    }
                    // reader.js: an open review of the team's proposal reads it again, since the team's folders it is
                    // drawn on may have changed (reader_organizer_ai.js folders_changed).
                    if (NEWSBLUR.organizer && NEWSBLUR.organizer.ai && NEWSBLUR.organizer.ai.folders_changed) {
                        NEWSBLUR.organizer.ai.folders_changed();
                    }
                } else if (_.string.startsWith(message, 'briefing:')) {
                    try {
                        var briefing_data = JSON.parse(message.replace('briefing:', ''));
                        if (briefing_data.type === 'start') {
                            this.handle_briefing_start();
                        } else if (briefing_data.type === 'progress') {
                            this.handle_briefing_progress(briefing_data);
                        } else if (briefing_data.type === 'complete') {
                            this.handle_briefing_complete();
                        } else if (briefing_data.type === 'error') {
                            this.handle_briefing_error(briefing_data);
                        }
                    } catch (e) {
                        NEWSBLUR.log(['Error parsing briefing message', e]);
                    }
                }
            }
        },

        // ==========================
        // = Real-time New Stories =
        // ==========================

        // reader.js: New stories announced over the socket (feed:story:new) for the open feed or folder are
        // fetched in one batch, filtered the way the list filters, and offered by NewStoriesIndicatorView's pill.
        // The iOS and Android apps follow the same rules (clients/ios/Classes/Network/RealtimeUpdates.swift).
        // reader.js: The open list, if new stories can join it, and the feeds whose stories it loads.
        realtime_new_story_list: function () {
            if (!this.active_feed) return null;
            if (this.flags['splash_page_frontmost'] || this.flags['starred_view'] || this.flags['briefing_view'] ||
                this.flags['trending_view'] || this.flags['timeless_view'] || this.flags['social_view'] ||
                this.flags['archive_view'] || this.flags['classifier_filter'] || this.flags.search) return null;
            // reader.js: a date-filtered list only holds its range, and a saved-only list (the Saved slider) only
            // saved stories, so neither takes new arrivals.
            if (this.flags.date_filter_start || this.flags.date_filter_end) return null;
            if (this.model.view_setting(this.active_feed, 'read_filter') == 'starred') return null;

            var feed_ids;
            if (this.flags['river_view']) {
                if (!_.string.startsWith(this.active_feed, 'river:') || !this.active_folder) return null;
                // A free account's river shows only its first few stories.
                if (!NEWSBLUR.Globals.is_premium) return null;
                feed_ids = this.active_folder.feed_ids_in_folder();
                if (this.active_feed == 'river:infrequent') {
                    var threshold = NEWSBLUR.assets.preference('infrequent_stories_per_month');
                    feed_ids = _.filter(feed_ids, function (feed_id) {
                        var feed = NEWSBLUR.assets.get_feed(feed_id);
                        return feed && feed.get('average_stories_per_month') <= threshold;
                    });
                }
            } else if (/^\d+$/.test(String(this.active_feed))) {
                feed_ids = [this.active_feed];
            } else {
                return null;
            }

            var active_feed_ids = {};
            _.each(feed_ids, function (feed_id) {
                var feed = NEWSBLUR.assets.get_feed(feed_id);
                if (feed && feed.get('active')) active_feed_ids[String(feed_id)] = true;
            });
            if (_.isEmpty(active_feed_ids)) return null;

            var order = this.model.view_setting(this.active_feed, 'order');
            var read_filter = this.model.view_setting(this.active_feed, 'read_filter');
            var key = [this.active_feed, order, read_filter].join('|');
            var list = {
                key: key,
                // reader.js: the key without the snapshot, which new stories waiting for the first page's snapshot
                // were kept under (settle_waiting_new_stories).
                base_key: key,
                feed_ids: active_feed_ids,
                oldest_first: order == 'oldest',
                unread_only: read_filter == 'unread',
                loaded_last_page: !!this.model.stories.no_more_stories
            };
            // reader.js: a list asking for relevance order waits for its first page's snapshot, fetches its new
            // stories with it, which places each at the top of its group (common/relevance_order.js arrival_places),
            // and counts them for a tap that opens it afresh when that page gave none (arrival_step).
            var stories = this.model.stories;
            if (stories.relevance_asked) {
                list.arrivals = NEWSBLUR.relevance_order.arrival_step(stories.relevance_asked, stories.relevance);
                if (list.arrivals == 'place') {
                    list.relevance = stories.relevance;
                    list.key += '|' + list.relevance.snapshot;
                }
            }
            return list;
        },

        clear_realtime_new_stories: function (key) {
            var previous = this.realtime_new_stories || {};
            clearTimeout(previous.fetch_timer);
            clearTimeout(this.realtime_catch_up_timer);
            this.realtime_catch_up_timer = null;
            this.realtime_new_stories = {
                key: key || null,
                pending: [],
                // reader.js: every story being fetched, queued or in flight: story hash to story timestamp.
                pending_at: {},
                buffered: {},
                // Announced stories that don't belong among the REALTIME_NEW_STORY_CAP the tap shows, counted but
                // not fetched: story hash to story timestamp, so they can be ranked against the fetched ones.
                overflow: {},
                // reader.js: stories announced while a list's first page in relevance order is out, neither fetched
                // nor counted until it answers (settle_waiting_new_stories): story hash to story timestamp.
                waiting: {},
                // reader.js: counted stories being fetched to fill a place a fetched one left, still counted.
                refilling: {},
                // Reads and unreads on other devices of announced stories not yet fetched: river_stories?h= answers
                // with a placeholder read state, so these settle it when the fetch lands.
                read_elsewhere: {},
                // reader.js: story hashes fetched during reconnect catch-up that failed filtering (hidden, below
                // Focus threshold, read, or missing), so later reconnects don't re-fetch them until the list resets.
                rejected_catch_up: {},
                catch_up_in_flight: false,
                loaded_at: Date.now(),
                user_profiles: [],
                fetch_timer: null,
                fetch_at: null,
                generation: (previous.generation || 0) + 1
            };
            if (NEWSBLUR.app.new_stories_indicator) NEWSBLUR.app.new_stories_indicator.hide();
        },

        handle_realtime_new_story: function (story_hash, timestamp) {
            // reader.js: the "Show new stories as they arrive" preference (reader_preferences.js) turns the pill off;
            // the list then only gains new stories when it reloads.
            if (NEWSBLUR.assets.preference('realtime_new_stories') === false) return;
            var list = this.realtime_new_story_list();
            if (!list || !story_hash) return;
            var feed_id = story_hash.split(':')[0];
            if (!list.feed_ids[feed_id]) return;
            if (this.realtime_new_stories.key != list.key) this.clear_realtime_new_stories(list.key);

            var state = this.realtime_new_stories;
            if (this.model.stories.get_by_story_hash(story_hash) || _.has(state.pending_at, story_hash) ||
                state.buffered[story_hash] || state.overflow[story_hash] || _.has(state.waiting, story_hash)) return;
            timestamp = parseInt(timestamp, 10);
            if (timestamp > Date.now() / 1000 + this.constants.REALTIME_NEW_STORY_FUTURE_TOLERANCE) return;
            if (list.arrivals) {
                // reader.js: the server says where a new story goes in a list in relevance order, not its date.
            } else if (list.oldest_first) {
                // Until the last page loads, pagination brings the story in at the right place.
                if (!list.loaded_last_page) return;
            } else {
                // A newest-first list only grows at the top; an older story arrives with a later page.
                var oldest = this.model.stories.min(function (story) {
                    return parseInt(story.get('story_timestamp'), 10);
                });
                if (oldest && oldest !== Infinity && timestamp < parseInt(oldest.get('story_timestamp'), 10)) return;
            }
            if (state.read_elsewhere[story_hash] && list.unread_only) return;
            // reader.js: a list in relevance order without a snapshot can't place a new story. While its first page is
            // out the story waits for that page's snapshot, unseen and with nothing running meanwhile; when that page
            // gave none, the pill counts it, as it counts stories past its cap, and its tap opens the list afresh
            // (common/relevance_order.js arrival_step).
            if (list.arrivals == 'wait') {
                state.waiting[story_hash] = timestamp;
                return;
            }
            if (list.arrivals == 'count') {
                state.overflow[story_hash] = timestamp;
                return this.show_realtime_new_stories_pill();
            }
            // reader.js: the page keeps the REALTIME_NEW_STORY_CAP stories the pill's tap shows loaded, so a list
            // left open for hours doesn't fetch every story its feeds publish and the tap still shows at once. A story
            // that belongs among them is fetched now; one that doesn't is only counted.
            var places = this.realtime_new_story_places(list);
            var cap = this.constants.REALTIME_NEW_STORY_CAP;
            if (places.length >= cap &&
                !this.realtime_new_story_ranks_ahead(timestamp, places[cap - 1].timestamp, list.oldest_first)) {
                state.overflow[story_hash] = timestamp;
                this.show_realtime_new_stories_pill();
                return;
            }
            this.queue_realtime_new_story_fetch(story_hash, timestamp);
        },

        // reader.js: Whether a waiting story's date puts it ahead of another's in the list's order.
        realtime_new_story_ranks_ahead: function (timestamp, other_timestamp, oldest_first) {
            return oldest_first ? timestamp < other_timestamp : timestamp > other_timestamp;
        },

        // reader.js: Waiting stories in the order the list shows them: newest first, or oldest first.
        rank_realtime_new_stories: function (entries, oldest_first) {
            var ranked = _.sortBy(entries, function (entry) { return entry.timestamp; });
            return oldest_first ? ranked : ranked.reverse();
        },

        // reader.js: The stories taking the places the pill's tap shows, best ranked first: the fetched ones the list
        // would show and the ones being fetched. Hidden stories never take a place.
        realtime_new_story_places: function (list) {
            var places = _.map(this.realtime_offered_new_stories(), function (attributes) {
                return { story_hash: attributes.story_hash, timestamp: parseInt(attributes.story_timestamp, 10) };
            }).concat(_.map(this.realtime_new_stories.pending_at, function (timestamp, story_hash) {
                return { story_hash: story_hash, timestamp: timestamp };
            }));
            return this.rank_realtime_new_stories(places, list.oldest_first);
        },

        // reader.js: Past the cap, a fetched story that falls out of the places goes back to being counted, and a free
        // place is filled by fetching the best ranked counted story, so the tap never waits on a fetch.
        keep_realtime_new_story_places: function (list) {
            var state = this.realtime_new_stories;
            var cap = this.constants.REALTIME_NEW_STORY_CAP;
            var offered = this.rank_realtime_new_stories(_.map(this.realtime_offered_new_stories(), function (attributes) {
                return { story_hash: attributes.story_hash, timestamp: parseInt(attributes.story_timestamp, 10) };
            }), list.oldest_first);
            _.each(offered.slice(cap), function (entry) {
                state.overflow[entry.story_hash] = entry.timestamp;
                delete state.buffered[entry.story_hash];
            });
            var free = cap - Math.min(offered.length, cap) - _.size(state.pending_at);
            if (free <= 0 || _.isEmpty(state.overflow)) return;
            var counted = this.rank_realtime_new_stories(_.map(state.overflow, function (timestamp, story_hash) {
                return { story_hash: story_hash, timestamp: timestamp };
            }), list.oldest_first);
            _.each(counted.slice(0, free), function (entry) {
                delete state.overflow[entry.story_hash];
                state.refilling[entry.story_hash] = true;
                this.queue_realtime_new_story_fetch(entry.story_hash, entry.timestamp);
            }, this);
        },

        queue_realtime_new_story_fetch: function (story_hash, timestamp) {
            var state = this.realtime_new_stories;
            state.pending.push(story_hash);
            state.pending_at[story_hash] = timestamp;

            // reader.js: every subscriber hears of a new story at once, so busy feeds spread their fetches out,
            // as dashboard_river_view.js new_story does.
            var feed = NEWSBLUR.assets.get_feed(story_hash.split(':')[0]);
            var subscribers = (feed && feed.get('num_subscribers')) || 0;
            var jitter = Math.random() * Math.min(this.constants.REALTIME_NEW_STORY_MAX_JITTER,
                subscribers * this.constants.REALTIME_NEW_STORY_MS_PER_SUBSCRIBER);
            var delay = this.constants.REALTIME_NEW_STORY_BATCH_DELAY + jitter;
            var fetch_at = Date.now() + delay;
            if (state.fetch_at && state.fetch_at <= fetch_at) return;
            clearTimeout(state.fetch_timer);
            state.fetch_at = fetch_at;
            state.fetch_timer = setTimeout(_.bind(this.fetch_realtime_new_stories, this), delay);
        },

        fetch_realtime_new_stories: function () {
            var state = this.realtime_new_stories;
            state.fetch_timer = null;
            state.fetch_at = null;
            var list = this.realtime_new_story_list();
            if (!list || list.key != state.key) {
                state.pending = [];
                state.pending_at = {};
                state.refilling = {};
                return;
            }
            if (!state.pending.length) return;
            var hashes = state.pending.splice(0, this.constants.REALTIME_NEW_STORY_MAX_HASHES);
            var generation = state.generation;
            var params = { h: hashes, include_hidden: true };
            if (list.relevance) _.extend(params, NEWSBLUR.relevance_order.arrival_params(list.relevance));
            // reader.js: the rapid group never aborts a page of the list that is still loading. In relevance order the
            // request names the list's sites and its snapshot, which can be many sites in a large folder, so it goes as
            // a POST with every parameter in its body (/reader/river_stories reads either); any other list asks with
            // a GET.
            this.model.make_request('/reader/river_stories', params, _.bind(function (data) {
                if (generation != this.realtime_new_stories.generation) return;
                this.buffer_realtime_new_stories(data, hashes);
            }, this), _.bind(function (data) {
                if (generation != this.realtime_new_stories.generation) return;
                // reader.js: a snapshot that expired still answers its new stories, without places, so the list offers
                // a refresh that sorts them in (views/relevance_groups_view.js).
                if (list.relevance && NEWSBLUR.relevance_order.refusal(data)) {
                    list.relevance.stale = true;
                    _.each(hashes, function (story_hash) { delete this.realtime_new_stories.pending_at[story_hash]; }, this);
                    if (NEWSBLUR.app.story_titles) NEWSBLUR.app.story_titles.draw_relevance();
                    return this.show_realtime_new_stories_pill();
                }
                // reader.js: stories that failed to load stay counted, for the tap to fetch.
                var failed = this.realtime_new_stories;
                _.each(hashes, function (story_hash) {
                    if (_.has(failed.pending_at, story_hash)) failed.overflow[story_hash] = failed.pending_at[story_hash];
                    delete failed.pending_at[story_hash];
                    delete failed.refilling[story_hash];
                });
                this.show_realtime_new_stories_pill();
            }, this), { 'ajax_group': 'rapid', 'request_type': list.relevance ? 'POST' : 'GET' });
        },

        buffer_realtime_new_stories: function (data, requested) {
            var list = this.realtime_new_story_list();
            var state = this.realtime_new_stories;
            if (!list || list.key != state.key) return this.clear_realtime_new_stories();
            _.each(requested, function (story_hash) {
                delete state.pending_at[story_hash];
                delete state.refilling[story_hash];
            });
            var arrivals = data && data.stories;
            if (list.relevance && NEWSBLUR.relevance_order.take_arrivals(list.relevance, data)) {
                // reader.js: the answer's counts hold the new stories, and only those above where the list's paging
                // has reached wait for the pill; paging brings the rest, and one of a collapsed group only counts
                // there, kept for the group's opening when its paging has passed it (common/relevance_order.js
                // arrival_places, keep_places).
                var places = NEWSBLUR.relevance_order.arrival_places(list.relevance, arrivals || []);
                NEWSBLUR.relevance_order.keep_places(list.relevance, places);
                arrivals = _.pluck(_.filter(places, function (entry) {
                    return entry.place == 'insert';
                }), 'story');
                if (NEWSBLUR.app.story_titles) NEWSBLUR.app.story_titles.draw_relevance();
            }
            _.each(arrivals, function (attributes) {
                var story_hash = attributes.story_hash;
                if (!list.feed_ids[String(attributes.story_feed_id)]) return;
                if (this.model.stories.get_by_story_hash(story_hash) || state.buffered[story_hash]) return;
                if (_.has(state.read_elsewhere, story_hash)) attributes.read_status = state.read_elsewhere[story_hash] ? 1 : 0;
                if (list.unread_only && attributes.read_status) return;
                state.buffered[story_hash] = attributes;
            }, this);
            if (data && data.user_profiles) {
                state.user_profiles = state.user_profiles.concat(data.user_profiles);
            }
            this.keep_realtime_new_story_places(list);
            this.show_realtime_new_stories_pill();
        },

        // reader.js: The fetched waiting stories the pill offers: the ones the list shows at the current Focus level,
        // but never stories the reader's classifiers hide, even while hidden stories are shown. The iOS and Android
        // pills leave hidden stories out the same way.
        realtime_offered_new_stories: function () {
            // reader.js: a list in relevance order hides nothing by training, so it is offered every new story.
            var score = NEWSBLUR.assets.stories.relevance ? -2 : Math.max(this.get_unread_view_score(), 0);
            return _.filter(_.values(this.realtime_new_stories.buffered), function (attributes) {
                return new NEWSBLUR.Models.Story(attributes).score() >= score;
            });
        },

        realtime_visible_new_story_count: function () {
            return this.realtime_offered_new_stories().length;
        },

        // reader.js: The pill counts the fetched stories the list would show, plus the announced ones past the cap,
        // which can include a few that Focus or a read elsewhere would hide. Counted stories being fetched to fill a
        // place stay counted.
        show_realtime_new_stories_pill: function () {
            var indicator = NEWSBLUR.app.new_stories_indicator;
            var state = this.realtime_new_stories;
            var list = this.realtime_new_story_list();
            if (!indicator || !state) return;
            if (!list || list.key != state.key) return indicator.hide();
            indicator.show(this.realtime_visible_new_story_count() + _.size(state.overflow) + _.size(state.refilling),
                list.oldest_first);
        },

        // reader.js: the open list's first page in relevance order answered or failed (common/assetmodel.js
        // settle_waiting_new_stories). The new stories announced while it was out are announced again to the list as
        // it is now, in the order they came: with a snapshot they are fetched with it and placed, a story the first
        // page brought is let go, and without a snapshot the pill counts them (common/relevance_order.js
        // arrival_step). Reads elsewhere heard while they waited go with them.
        settle_waiting_new_stories: function () {
            var state = this.realtime_new_stories;
            if (!state || _.isEmpty(state.waiting)) return;
            var waiting = state.waiting;
            state.waiting = {};
            var list = this.realtime_new_story_list();
            if (!list || list.base_key != state.key) return;
            if (list.key != state.key) {
                var read_elsewhere = state.read_elsewhere;
                this.clear_realtime_new_stories(list.key);
                this.realtime_new_stories.read_elsewhere = read_elsewhere;
            }
            _.each(_.sortBy(_.pairs(waiting), function (entry) { return entry[1]; }), function (entry) {
                this.handle_realtime_new_story(entry[0], entry[1]);
            }, this);
        },

        // reader.js: spread reconnect catch-up requests across a random delay so a socket server
        // restart doesn't hit the web servers with every open tab at once.
        schedule_realtime_catch_up: function () {
            clearTimeout(this.realtime_catch_up_timer);
            this.realtime_catch_up_timer = null;
            var list = this.realtime_new_story_list();
            if (!list || list.arrivals) return;
            var expected_key = list.key;
            var expected_generation = this.realtime_new_stories && this.realtime_new_stories.generation;
            var delay = _.random(0, this.constants.REALTIME_CATCH_UP_JITTER_MS);
            this.realtime_catch_up_timer = _.delay(_.bind(function () {
                this.realtime_catch_up_timer = null;
                if (!this.socket || !this.socket.connected) return;
                var current = this.realtime_new_story_list();
                if (!current || current.key != expected_key) return;
                if (this.realtime_new_stories && this.realtime_new_stories.generation != expected_generation) return;
                this.catch_up_realtime_new_stories();
            }, this), delay);
        },

        // reader.js: after the real-time socket reconnects, reconcile the open story list against the server
        // so stories published while disconnected appear in the pill (and buffered stories read elsewhere are
        // pruned) without reloading the list or disturbing scroll position.
        catch_up_realtime_new_stories: function () {
            if (NEWSBLUR.assets.preference('realtime_new_stories') === false) return;
            var list = this.realtime_new_story_list();
            // reader.js: a list in relevance order ranks arrivals against its snapshot rather than date order.
            if (!list || list.arrivals) return;
            var state = this.realtime_new_stories;
            if (state.key && state.key != list.key) {
                this.clear_realtime_new_stories(list.key);
                state = this.realtime_new_stories;
            } else if (!state.key) {
                state.key = list.key;
            }
            var now = Date.now();
            var last_ref = Math.max(this.last_story_list_catch_up_at || 0, state.loaded_at || 0);
            if (last_ref && now - last_ref < this.constants.REALTIME_CATCH_UP_COOLDOWN_MS) return;
            if (list.oldest_first && !list.loaded_last_page) return;
            if (state.catch_up_in_flight) return;

            this.last_story_list_catch_up_at = now;
            state.catch_up_in_flight = true;
            var generation = state.generation;
            var feed_ids = _.keys(list.feed_ids);
            var on_error = _.bind(function () {
                if (generation != this.realtime_new_stories.generation) return;
                this.realtime_new_stories.catch_up_in_flight = false;
            }, this);

            if (list.unread_only) {
                var unread_params = {
                    include_timestamps: true,
                    order: list.oldest_first ? 'oldest' : 'newest'
                };
                if (feed_ids.length <= this.constants.REALTIME_MAX_FEED_IDS_GET) {
                    unread_params.feed_id = feed_ids;
                }
                this.model.make_request('/reader/unread_story_hashes', unread_params, _.bind(function (data) {
                    this.reconcile_catch_up_unread_hashes(data, generation);
                }, this), on_error, { 'ajax_group': 'rapid', 'request_type': 'GET' });
                return;
            }

            if (!this.flags['river_view'] && !NEWSBLUR.Globals.is_premium) {
                // reader.js: dashboard=true tells apps/reader/views.py load_single_feed to skip
                // feed_opens/needs_unread_recalc writes and page_load analytics for background catch-up.
                this.model.make_request('/reader/feed/' + this.active_feed, {
                    page: 1,
                    order: 'newest',
                    read_filter: 'all',
                    include_hidden: true,
                    dashboard: true
                }, _.bind(function (data) {
                    this.reconcile_catch_up_all_stories(data, generation);
                }, this), on_error, { 'ajax_group': 'rapid', 'request_type': 'GET' });
                return;
            }

            // reader.js: dashboard=true uses the separate dashboard: Redis cache prefix in
            // apps/reader/views.py so catch-up doesn't clobber the reader's river pagination cache.
            var all_params = {
                page: 1,
                order: 'newest',
                read_filter: 'all',
                limit: this.constants.REALTIME_NEW_STORY_CAP,
                include_hidden: true,
                dashboard: true
            };
            if (this.active_feed != 'river:everything') {
                all_params.feeds = feed_ids;
            }
            var request_type = (all_params.feeds && all_params.feeds.length > this.constants.REALTIME_MAX_FEED_IDS_GET) ? 'POST' : 'GET';
            this.model.make_request('/reader/river_stories', all_params, _.bind(function (data) {
                this.reconcile_catch_up_all_stories(data, generation);
            }, this), on_error, { 'ajax_group': 'rapid', 'request_type': request_type });
        },

        // reader.js: remove buffered, overflow, or pending stories that unread_story_hashes proves were read
        // elsewhere, without false-pruning stories beyond a feed's REALTIME_UNREAD_HASHES_FEED_LIMIT window.
        prune_buffered_unread_stories: function (per_feed, list) {
            var state = this.realtime_new_stories;
            var limit = this.constants.REALTIME_UNREAD_HASHES_FEED_LIMIT;
            var is_proven_read = function (story_hash, ts) {
                var feed_id = story_hash.split(':')[0];
                if (!list.feed_ids[feed_id]) return false;
                var info = per_feed[feed_id];
                if (!info) return true;
                if (_.has(info.hashes, story_hash)) return false;
                if (info.count < limit) return true;
                if (isNaN(ts)) return false;
                // reader.js: use strict bounds so equal-timestamp stories split across the 500-hash cap stay buffered.
                return list.oldest_first ? ts < info.max_ts : ts > info.min_ts;
            };

            _.each(_.keys(state.buffered), function (story_hash) {
                var ts = parseInt(state.buffered[story_hash].story_timestamp, 10);
                if (is_proven_read(story_hash, ts)) {
                    delete state.buffered[story_hash];
                }
            });

            _.each(_.keys(state.overflow), function (story_hash) {
                var ts = parseInt(state.overflow[story_hash], 10);
                if (is_proven_read(story_hash, ts)) {
                    delete state.overflow[story_hash];
                }
            });

            var pruned_pending = {};
            _.each(_.keys(state.pending_at), function (story_hash) {
                var ts = parseInt(state.pending_at[story_hash], 10);
                if (is_proven_read(story_hash, ts)) {
                    pruned_pending[story_hash] = true;
                    delete state.pending_at[story_hash];
                    delete state.refilling[story_hash];
                    // reader.js: mark read so an already in-flight river_stories?h= fetch drops it on return.
                    state.read_elsewhere[story_hash] = true;
                }
            });
            if (!_.isEmpty(pruned_pending) && state.pending.length) {
                state.pending = _.filter(state.pending, function (story_hash) {
                    return !pruned_pending[story_hash];
                });
            }
        },

        // reader.js: reconcile /reader/unread_story_hashes after reconnect for Unread and Focus views.
        reconcile_catch_up_unread_hashes: function (data, generation) {
            var state = this.realtime_new_stories;
            if (generation != state.generation) return;
            var list = this.realtime_new_story_list();
            if (!list || list.key != state.key || !list.unread_only) {
                state.catch_up_in_flight = false;
                return;
            }
            if (!data || !data.unread_feed_story_hashes) {
                state.catch_up_in_flight = false;
                return;
            }

            var per_feed = {};
            _.each(data.unread_feed_story_hashes, function (entries, feed_id) {
                var key = String(feed_id);
                if (!list.feed_ids[key]) return;
                var info = { hashes: {}, count: 0, min_ts: Infinity, max_ts: -Infinity };
                _.each(entries, function (entry) {
                    if (!entry) return;
                    var hash = Array.isArray(entry) ? entry[0] : entry;
                    var ts = Array.isArray(entry) ? parseInt(entry[1], 10) : NaN;
                    if (!hash) return;
                    info.count += 1;
                    info.hashes[hash] = ts;
                    if (!isNaN(ts)) {
                        if (ts < info.min_ts) info.min_ts = ts;
                        if (ts > info.max_ts) info.max_ts = ts;
                    }
                });
                per_feed[key] = info;
            });

            this.prune_buffered_unread_stories(per_feed, list);

            var max_future_ts = Date.now() / 1000 + this.constants.REALTIME_NEW_STORY_FUTURE_TOLERANCE;
            // reader.js: index loaded story hashes and timestamp bounds in one pass before scanning unread hashes.
            var loaded_hashes = Object.create(null);
            var oldest_listed = null;
            var newest_listed = null;
            this.model.stories.each(function (story) {
                var story_hash = story.get('story_hash');
                if (story_hash) loaded_hashes[story_hash] = true;
                var ts = parseInt(story.get('story_timestamp'), 10);
                if (!isNaN(ts)) {
                    if (oldest_listed === null || ts < oldest_listed) oldest_listed = ts;
                    if (newest_listed === null || ts > newest_listed) newest_listed = ts;
                }
            });

            var candidates = [];
            _.each(per_feed, function (info) {
                _.each(info.hashes, function (ts, story_hash) {
                    if (isNaN(ts) || ts > max_future_ts) return;
                    if (!list.oldest_first && oldest_listed !== null && ts < oldest_listed) return;
                    if (loaded_hashes[story_hash] ||
                        state.buffered[story_hash] ||
                        state.overflow[story_hash] ||
                        _.has(state.pending_at, story_hash) ||
                        state.rejected_catch_up[story_hash] ||
                        state.read_elsewhere[story_hash]) return;
                    candidates.push({ story_hash: story_hash, timestamp: ts, is_candidate: true });
                }, this);
            }, this);

            if (!candidates.length) {
                state.catch_up_in_flight = false;
                this.keep_realtime_new_story_places(list);
                this.show_realtime_new_stories_pill();
                return;
            }

            candidates = this.rank_realtime_new_stories(candidates, list.oldest_first);
            var existing_offered = _.map(this.realtime_offered_new_stories(), function (attributes) {
                return {
                    story_hash: attributes.story_hash,
                    timestamp: parseInt(attributes.story_timestamp, 10),
                    is_candidate: false
                };
            });
            var cap = this.constants.REALTIME_NEW_STORY_CAP;
            var ranked = this.rank_realtime_new_stories(existing_offered.concat(candidates), list.oldest_first);
            var to_fetch = [];
            var to_fetch_set = {};
            _.each(ranked.slice(0, cap), function (entry) {
                if (entry.is_candidate) {
                    to_fetch.push(entry);
                    to_fetch_set[entry.story_hash] = true;
                }
            });

            var allow_overflow = this.get_unread_view_score() <= 0;
            var overflow_candidates = [];
            if (allow_overflow) {
                _.each(candidates, function (entry) {
                    if (to_fetch_set[entry.story_hash]) return;
                    if (newest_listed === null || entry.timestamp > newest_listed) {
                        overflow_candidates.push(entry);
                    }
                });
            }

            if (!to_fetch.length) {
                if (this.realtime_visible_new_story_count() > 0) {
                    _.each(overflow_candidates, function (entry) {
                        state.overflow[entry.story_hash] = entry.timestamp;
                    });
                }
                state.catch_up_in_flight = false;
                this.keep_realtime_new_story_places(list);
                this.show_realtime_new_stories_pill();
                return;
            }

            var hashes = _.map(to_fetch, function (entry) { return entry.story_hash; });
            this.model.make_request('/reader/river_stories', { h: hashes, include_hidden: true }, _.bind(function (stories_data) {
                var current_state = this.realtime_new_stories;
                if (generation != current_state.generation) return;
                current_state.catch_up_in_flight = false;
                var current_list = this.realtime_new_story_list();
                if (!current_list || current_list.key != current_state.key || !current_list.unread_only) return;

                var view_score = Math.max(this.get_unread_view_score(), 0);
                var accepted_count = 0;
                var handled_hashes = {};
                _.each(stories_data && stories_data.stories, function (attributes) {
                    var story_hash = attributes && attributes.story_hash;
                    if (!story_hash) return;
                    handled_hashes[story_hash] = true;
                    if (!current_list.feed_ids[String(attributes.story_feed_id)]) {
                        current_state.rejected_catch_up[story_hash] = true;
                        return;
                    }
                    if (this.model.stories.get_by_story_hash(story_hash) || current_state.buffered[story_hash]) return;
                    var read_by_socket = _.has(current_state.read_elsewhere, story_hash) && !!current_state.read_elsewhere[story_hash];
                    if (_.has(current_state.read_elsewhere, story_hash)) {
                        attributes.read_status = current_state.read_elsewhere[story_hash] ? 1 : 0;
                    }
                    if (current_list.unread_only && attributes.read_status) {
                        // reader.js: leave socket-read stories out of rejected_catch_up so a later remote unread still surfaces.
                        if (!read_by_socket) current_state.rejected_catch_up[story_hash] = true;
                        return;
                    }
                    if (new NEWSBLUR.Models.Story(attributes).score() < view_score) {
                        current_state.rejected_catch_up[story_hash] = true;
                        return;
                    }
                    current_state.buffered[story_hash] = attributes;
                    accepted_count += 1;
                }, this);

                _.each(hashes, function (story_hash) {
                    if (!handled_hashes[story_hash] &&
                        !this.model.stories.get_by_story_hash(story_hash) &&
                        !current_state.buffered[story_hash]) {
                        current_state.rejected_catch_up[story_hash] = true;
                    }
                }, this);

                if (stories_data && stories_data.user_profiles) {
                    current_state.user_profiles = current_state.user_profiles.concat(stories_data.user_profiles);
                }

                this.keep_realtime_new_story_places(current_list);

                // reader.js: only count unverified overflow in non-Focus views once at least one verified
                // story is offered, and re-check score in case the intelligence slider changed mid-fetch.
                if (this.get_unread_view_score() <= 0 &&
                    (accepted_count > 0 || this.realtime_visible_new_story_count() > 0)) {
                    _.each(overflow_candidates, function (entry) {
                        if (!this.model.stories.get_by_story_hash(entry.story_hash) &&
                            !current_state.buffered[entry.story_hash] &&
                            !_.has(current_state.pending_at, entry.story_hash) &&
                            !current_state.rejected_catch_up[entry.story_hash] &&
                            !current_state.read_elsewhere[entry.story_hash]) {
                            current_state.overflow[entry.story_hash] = entry.timestamp;
                        }
                    }, this);
                }

                this.show_realtime_new_stories_pill();
            }, this), _.bind(function () {
                var current_state = this.realtime_new_stories;
                if (generation != current_state.generation) return;
                current_state.catch_up_in_flight = false;
                var current_list = this.realtime_new_story_list();
                if (current_list && current_list.key == current_state.key) {
                    this.keep_realtime_new_story_places(current_list);
                    this.show_realtime_new_stories_pill();
                }
            }, this), { 'ajax_group': 'rapid', 'request_type': 'GET' });
        },

        // reader.js: reconcile page 1 of /reader/river_stories (or /reader/feed/<id> for free single feeds)
        // after reconnect when the open list is in All view.
        reconcile_catch_up_all_stories: function (data, generation) {
            var state = this.realtime_new_stories;
            if (generation != state.generation) return;
            state.catch_up_in_flight = false;
            var list = this.realtime_new_story_list();
            if (!list || list.key != state.key || list.unread_only) return;
            if (!data || !data.stories) return;

            var max_future_ts = Date.now() / 1000 + this.constants.REALTIME_NEW_STORY_FUTURE_TOLERANCE;
            var oldest = this.model.stories.min(function (story) {
                return parseInt(story.get('story_timestamp'), 10);
            });
            var oldest_ts = (oldest && oldest !== Infinity) ? parseInt(oldest.get('story_timestamp'), 10) : NaN;
            var oldest_listed = isNaN(oldest_ts) ? null : oldest_ts;
            var view_score = Math.max(this.get_unread_view_score(), 0);

            _.each(data.stories, function (attributes) {
                var story_hash = attributes && attributes.story_hash;
                if (!story_hash) return;
                if (state.buffered[story_hash]) {
                    state.buffered[story_hash].read_status = attributes.read_status;
                    return;
                }
                if (!list.feed_ids[String(attributes.story_feed_id)]) return;
                if (this.model.stories.get_by_story_hash(story_hash) ||
                    state.overflow[story_hash] ||
                    _.has(state.pending_at, story_hash) ||
                    state.rejected_catch_up[story_hash]) return;
                var ts = parseInt(attributes.story_timestamp, 10);
                if (isNaN(ts) || ts > max_future_ts) return;
                if (!list.oldest_first && oldest_listed !== null && ts < oldest_listed) return;
                if (new NEWSBLUR.Models.Story(attributes).score() < view_score) {
                    state.rejected_catch_up[story_hash] = true;
                    return;
                }
                state.buffered[story_hash] = attributes;
            }, this);

            if (data.user_profiles) {
                state.user_profiles = state.user_profiles.concat(data.user_profiles);
            }
            this.keep_realtime_new_story_places(list);
            this.show_realtime_new_stories_pill();
        },

        queued_story_read_context: function () {
            var source = String(this.realtime_new_stories.key).split('|');
            if (/^\d+$/.test(source[0])) return source[2] === 'all' ? 'single_feed' : null;
            return 'feed';
        },

        story_read_contexts: function (hashes, unread_only) {
            var assets = NEWSBLUR.assets;
            var wanted = Object.create(null), result = Object.create(null);
            _.each(hashes, function (hash) { wanted[hash] = true; });
            function consider(hash, read, context) {
                if (!context || !wanted[hash] || (unread_only && read)) return;
                if (!result[hash]) result[hash] = {};
                if (!_.has(result[hash], context)) result[hash][context] = read ? 1 : 0;
            }
            function consider_collection(stories, fallback_context) {
                stories.each(function (story) {
                    var hash = story.get('story_hash');
                    if (!wanted[hash]) return;
                    consider(hash, story.get('read_status'), assets.story_read_context(story, fallback_context));
                });
            }
            function consider_briefing_story(story) {
                if (story) consider(story.story_hash, story.read_status, 'explicit');
            }
            consider_collection(assets.stories);
            _.each(NEWSBLUR.app.dashboard_rivers, function (side) {
                _.each(side.rivers, function (river) {
                    consider_collection(river.options.dashboard_stories, 'feed');
                });
            });
            _.each(assets.briefing_data && assets.briefing_data.briefings, function (briefing) {
                consider_briefing_story(briefing.summary_story);
                _.each(briefing.curated_stories, consider_briefing_story);
            });
            var queued = this.realtime_new_stories;
            if (queued) {
                var context = this.queued_story_read_context();
                _.each(queued.buffered, function (story, hash) { consider(hash, story.read_status, context); });
                _.each(queued.overflow, function (timestamp, hash) { consider(hash, queued.read_elsewhere[hash], context); });
            }
            return result;
        },

        recheck_committed_story_reads: function (hashes) {
            if (!NEWSBLUR.Globals.is_authenticated) return;
            var assets = NEWSBLUR.assets, pending = assets.pending_unread_requests;
            var changed = _.reject(hashes, function (hash) {
                if (!_.has(pending, hash)) return false;
                pending[hash].dirty = true;
                pending[hash].ambiguous = true;
                return true;
            });
            if (!changed.length) return;
            _.each(this.story_read_contexts(changed, true), function (contexts, hash) {
                var request = { passive: true };
                pending[hash] = request;
                assets.verify_story_read_status(hash, request, function (statuses) {
                    delete pending[hash];
                    _.each(statuses, function (status, context) {
                        if (status !== null) NEWSBLUR.reader.apply_story_read_status(hash, status, { read_context: context });
                    });
                    var feed = assets.get_feed(parseInt(hash, 10));
                    if (feed && (statuses.feed != null || statuses.single_feed != null)) feed.force_update_counts();
                }, _.keys(contexts));
            });
        },

        // reader.js: the read state to show for a story the server says is read_status now: in a story:read or
        // story:unread, which a teammate's read or unread of a team story sends as one's own other devices do, or in
        // the unread stories a list following a teammate's change of a whole team site asks for
        // (follow_team_bulk_change). While this client's own unread of the story is still on its way
        // (assetmodel.js mark_story_as_unread), that request decides: what the server said is kept as the state it
        // checks once it settles, and the story stays unread until then. Notices that name a reader (team:read,
        // team:unread) say nothing of read state and never come here.
        heard_story_read_status: function (story_hash, read_status) {
            var pending = NEWSBLUR.assets.pending_unread_requests[story_hash];
            if (pending) {
                if (pending.confirmed_read != null && pending.confirmed_read !== read_status) {
                    pending.ambiguous = true;
                }
                pending.confirmed_read = read_status;
                pending.dirty = true;
                if (!pending.passive) read_status = 0;
            }
            return read_status;
        },

        apply_story_read_status: function (story_hash, read_status, options) {
            var assets = NEWSBLUR.assets, stories = assets.stories;
            var scoped = options && 'read_context' in options;
            var context = scoped && options.read_context;
            if (!scoped || context === 'explicit') stories.sync_briefing_read_status(story_hash, read_status);
            stories.set_story_read_status(story_hash, read_status, options);
            var queued = this.realtime_new_stories;
            if (!scoped || (queued && context === this.queued_story_read_context() &&
                (queued.buffered[story_hash] || queued.overflow[story_hash]))) {
                this.update_realtime_new_story_read_state(story_hash, !!read_status);
            }
            _.each(NEWSBLUR.app.dashboard_rivers, function (side) {
                side.set_story_read_status(story_hash, read_status, options);
            });
        },

        update_realtime_new_story_read_state: function (story_hash, read) {
            var state = this.realtime_new_stories;
            if (!state) return;
            var list = this.realtime_new_story_list();
            var unread_only = list && list.unread_only;
            if (state.overflow[story_hash]) {
                // reader.js: river_stories?h= answers the click's fetch with a placeholder read state.
                state.read_elsewhere[story_hash] = read;
                if (read && unread_only) delete state.overflow[story_hash];
            } else if (state.buffered[story_hash]) {
                state.buffered[story_hash].read_status = read ? 1 : 0;
                if (read && unread_only) {
                    delete state.buffered[story_hash];
                    // reader.js: the place it leaves is filled from the counted stories.
                    this.keep_realtime_new_story_places(list);
                }
            } else {
                // reader.js: a story announced but not fetched yet, or announced later, keeps this read state. A
                // list that hasn't heard an announcement yet takes its key now, so its first one doesn't reset this.
                if (!list || !list.feed_ids[story_hash.split(':')[0]]) return;
                if (state.key != list.key) {
                    this.clear_realtime_new_stories(list.key);
                    state = this.realtime_new_stories;
                }
                state.read_elsewhere[story_hash] = read;
                return;
            }
            this.show_realtime_new_stories_pill();
        },

        // reader.js: stories added above the one being read move the Feed view under its mouse indicator, which
        // would select another story and pull the list to it, so the scroll lock story_list_view.js takes for its
        // own scrolls holds until the Feed view has settled.
        hold_story_scroll_for_new_stories: function () {
            this.flags.scrolling_by_selecting_story_title = true;
            clearTimeout(this.locks.scrolling);
            this.locks.scrolling = setTimeout(_.bind(function () {
                this.flags.scrolling_by_selecting_story_title = false;
            }, this), 500);
        },

        // reader.js: the scroll the pill makes and the arrival after it aren't reading. Until the new rows have their
        // height, the row under the top of the list is an old one, and story_titles_view.js
        // mark_read_stories_above_scroll would mark the new stories above it read.
        hold_mark_read_for_new_stories: function () {
            this.flags['new_stories_arriving_until'] = Date.now() + this.constants.REALTIME_NEW_STORY_ARRIVAL_HOLD;
        },

        new_stories_arriving: function () {
            return Date.now() < (this.flags['new_stories_arriving_until'] || 0);
        },

        // reader.js: The pill was clicked with more stories waiting than REALTIME_NEW_STORY_CAP. It shows the 20
        // newest-dated waiting stories as if the list had just opened: they're loaded already, so it replaces
        // the list with them and lets go of everything else, and the list pages in afresh below them as the reader
        // scrolls (a page bringing one of them again merges into it rather than listing it twice). An oldest-first
        // list instead gains its 20 oldest waiting stories at its end and keeps the rest waiting. The iOS and
        // Android apps do the same.
        show_newest_realtime_new_stories: function (list, state, announced_feed_ids, generation) {
            // reader.js: reopening or reloading the list moves the generation on, so a click on the old one is let go.
            var still_open = _.bind(function () {
                var current = this.realtime_new_story_list();
                return current && current.key == list.key && this.realtime_new_stories.generation == generation;
            }, this);
            if (!still_open()) return;
            if (this.flags['opening_feed']) {
                // reader.js: a page of the old paging is still loading; start once it lands.
                return _.delay(_.bind(function () {
                    this.show_newest_realtime_new_stories(list, state, announced_feed_ids, generation);
                }, this), 250);
            }
            // reader.js: keep_realtime_new_story_places has the first REALTIME_NEW_STORY_CAP loaded already, so only
            // stories still being fetched when the pill was clicked are fetched here.
            var view_score = Math.max(this.get_unread_view_score(), 0);
            var waiting = _.compact(_.map(state.buffered, function (attributes, story_hash) {
                if (new NEWSBLUR.Models.Story(attributes).score() < view_score) return;
                return { story_hash: story_hash, timestamp: parseInt(attributes.story_timestamp, 10), attributes: attributes };
            })).concat(_.map(_.extend({}, state.overflow, state.pending_at), function (timestamp, story_hash) {
                return { story_hash: story_hash, timestamp: timestamp };
            }));
            waiting = this.rank_realtime_new_stories(waiting, list.oldest_first);
            var chosen = waiting.slice(0, this.constants.REALTIME_NEW_STORY_CAP);
            var missing = _.pluck(_.reject(chosen, function (entry) { return entry.attributes; }), 'story_hash');
            var show = _.bind(function (fetched) {
                if (!still_open()) return;
                if (this.flags['opening_feed']) {
                    // reader.js: a page of the old paging started while the stories were fetched; let it land first.
                    return _.delay(show, 250, fetched);
                }
                var score = Math.max(this.get_unread_view_score(), 0);
                // reader.js: reads on other devices during the fetch land in the new state, and are newer.
                var read_elsewhere = _.defaults({}, this.realtime_new_stories.read_elsewhere, state.read_elsewhere);
                var stories = _.compact(_.map(chosen, function (entry) {
                    var attributes = entry.attributes || fetched[entry.story_hash];
                    if (!attributes || !list.feed_ids[String(attributes.story_feed_id)]) return;
                    if (_.has(read_elsewhere, entry.story_hash)) {
                        attributes.read_status = read_elsewhere[entry.story_hash] ? 1 : 0;
                    }
                    if (list.unread_only && attributes.read_status) return;
                    if (new NEWSBLUR.Models.Story(attributes).score() < score) return;
                    return attributes;
                }));
                var known_profiles = this.model.user_profiles;
                known_profiles.add(_.reject(state.user_profiles, function (profile) {
                    return known_profiles.get(profile.id);
                }));
                if (list.oldest_first) return this.append_oldest_realtime_new_stories(list, state, stories, waiting);
                this.restart_list_with_realtime_new_stories(list, stories, announced_feed_ids);
            }, this);
            if (!missing.length) return show({});
            this.model.make_request('/reader/river_stories', { h: missing, include_hidden: true }, _.bind(function (data) {
                var fetched = {};
                _.each(data && data.stories, function (attributes) { fetched[attributes.story_hash] = attributes; });
                if (data && data.user_profiles) state.user_profiles = state.user_profiles.concat(data.user_profiles);
                show(fetched);
            }, this), _.bind(function () {
                // reader.js: the fetch failed, so the stories wait for another click rather than disappearing.
                if (!still_open()) return;
                this.requeue_realtime_new_stories(list, state, waiting);
                var next = this.realtime_new_stories;
                next.user_profiles = next.user_profiles.concat(state.user_profiles);
                this.show_realtime_new_stories_pill();
            }, this), { 'ajax_group': 'rapid', 'request_type': 'GET' });
        },

        // reader.js: Stories go back to wait for another click. Reads on other devices since the click are newer
        // than the ones from before it, and a story read since then leaves an unread-only list's count.
        requeue_realtime_new_stories: function (list, state, waiting) {
            var next = this.realtime_new_stories;
            _.defaults(next.read_elsewhere, state.read_elsewhere);
            _.each(waiting, function (entry) {
                var read = next.read_elsewhere[entry.story_hash];
                if (entry.attributes && _.has(next.read_elsewhere, entry.story_hash)) {
                    entry.attributes.read_status = read ? 1 : 0;
                }
                if (list.unread_only && (entry.attributes ? entry.attributes.read_status : read)) return;
                if (entry.attributes) next.buffered[entry.story_hash] = entry.attributes;
                else next.overflow[entry.story_hash] = entry.timestamp;
            });
        },

        // reader.js: A newest-first list starts over from the newest waiting stories, and pages from page 1 below them.
        restart_list_with_realtime_new_stories: function (list, stories, announced_feed_ids) {
            if (this.flags['river_view'] && this.active_folder &&
                typeof this.active_folder.feeds_with_unreads === 'function') {
                // reader.js: a folder pages the feeds that had unread stories when it opened; a feed whose first
                // unread stories arrived since must be paged too, as must every feed the pill took stories from.
                var feeds = list.unread_only ? _.pluck(this.active_folder.feeds_with_unreads(), 'id') :
                    this.active_folder.feed_ids_in_folder();
                this.cache['river_feeds_with_unreads'] = _.uniq(_.map(feeds, function (feed_id) {
                    return parseInt(feed_id, 10);
                }).concat(announced_feed_ids || []));
            }
            this.hold_story_scroll_for_new_stories();
            this.hold_mark_read_for_new_stories();
            this.$s.$story_titles.stop().scrollTop(0);
            var collection = this.model.stories;
            collection.no_more_stories = false;
            collection.page_fill_outs = 0;
            this.counts['page'] = 0;
            collection.reset(_.sortBy(stories, function (attributes) {
                return -parseInt(attributes.story_timestamp, 10);
            }), { added: stories.length });
            // reader.js: a short list asks for page 1 straight away, as an opened list does.
            _.defer(function () { NEWSBLUR.app.story_titles.fill_out(); });
        },

        // reader.js: An oldest-first list gains its oldest waiting stories at its end; the rest keep waiting.
        append_oldest_realtime_new_stories: function (list, state, stories, waiting) {
            var shown = {};
            _.each(waiting.slice(0, this.constants.REALTIME_NEW_STORY_CAP), function (entry) { shown[entry.story_hash] = true; });
            var collection = this.model.stories;
            this.hold_mark_read_for_new_stories();
            NEWSBLUR.motion.arrive(NEWSBLUR.app.story_titles.el, function () {
                return _.compact(_.map(collection.insert_realtime_stories(stories, true), function (story) {
                    return story.story_title_view && story.story_title_view.el;
                }));
            }, { root: this.$s.$body.hasClass('NB-mobile-page-scroll') ? null : this.$s.$story_titles[0], from_bottom: true });
            this.requeue_realtime_new_stories(list, state, _.reject(waiting, function (entry) {
                return shown[entry.story_hash] || collection.get_by_story_hash(entry.story_hash);
            }));
            // reader.js: the next tap shows the next oldest at once too.
            this.keep_realtime_new_story_places(list);
            this.show_realtime_new_stories_pill();
            var first = stories.length && collection.get_by_story_hash(_.min(stories, function (attributes) {
                return parseInt(attributes.story_timestamp, 10);
            }).story_hash);
            if (first && first.story_title_view) {
                var $story_titles = this.$s.$story_titles;
                var container_top = $story_titles[0].getBoundingClientRect().top;
                var target = $story_titles.scrollTop() + first.story_title_view.el.getBoundingClientRect().top -
                    container_top - 40;
                $story_titles.stop().animate({ scrollTop: Math.max(0, target) },
                    this.$s.$body.hasClass('NB-reduce-motion') ? 0 : 250);
            }
        },

        // reader.js: The pill was clicked: put the waiting stories into the list and bring the first into view.
        insert_realtime_new_stories: function () {
            var list = this.realtime_new_story_list();
            var state = this.realtime_new_stories;
            var stories = this.realtime_offered_new_stories();
            var user_profiles = state.user_profiles;
            var overflowing = _.size(state.overflow) + _.size(state.refilling) > 0 ||
                this.realtime_visible_new_story_count() > this.constants.REALTIME_NEW_STORY_CAP;
            var announced_feed_ids = _.uniq(_.map(_.keys(state.buffered).concat(_.keys(state.overflow), _.keys(state.pending_at)),
                function (story_hash) { return parseInt(story_hash.split(':')[0], 10); }));
            this.clear_realtime_new_stories(list && list.key);
            if (!list || list.key != state.key) return;
            // reader.js: a list in relevance order without a snapshot places nothing itself: its tap opens it afresh,
            // which sorts in every story the pill counted.
            if (list.arrivals == 'count') {
                if (overflowing || stories.length) this.reopen_relevance_list();
                return;
            }
            if (list.relevance) return this.insert_relevance_new_stories(list, state, stories);
            if (overflowing) {
                return this.show_newest_realtime_new_stories(list, state, announced_feed_ids,
                    this.realtime_new_stories.generation);
            }
            if (!stories.length) return;

            var known_profiles = this.model.user_profiles;
            known_profiles.add(_.reject(user_profiles, function (profile) {
                return known_profiles.get(profile.id);
            }));
            // reader.js: a newest-first list goes all the way to its top before the stories arrive there, so they
            // push the rows below them down instead of the browser keeping the old rows in view.
            var $story_titles = this.$s.$story_titles;
            this.hold_mark_read_for_new_stories();
            if (!list.oldest_first) $story_titles.stop().scrollTop(0);
            this.hold_story_scroll_for_new_stories();
            // reader.js: common/motion.js slides the stories in from the top, or up into the end of an oldest-first list.
            var collection = this.model.stories;
            var added = [];
            NEWSBLUR.motion.arrive(NEWSBLUR.app.story_titles.el, function () {
                added = _.sortBy(collection.insert_realtime_stories(stories, list.oldest_first), function (story) {
                    return collection.indexOf(story);
                });
                return _.compact(_.map(added, function (story) {
                    return story.story_title_view && story.story_title_view.el;
                }));
            }, {
                root: this.$s.$body.hasClass('NB-mobile-page-scroll') ? null : $story_titles[0],
                from_bottom: list.oldest_first
            });
            if (!added.length) return;

            // reader.js: an oldest-first list gains its new stories at its end, which is brought into view.
            var first = added[0];
            if (list.oldest_first && first.story_title_view) {
                var container_top = $story_titles[0].getBoundingClientRect().top;
                var target = $story_titles.scrollTop() + first.story_title_view.el.getBoundingClientRect().top -
                    container_top - 40;
                $story_titles.stop().animate({ scrollTop: Math.max(0, target) },
                    this.$s.$body.hasClass('NB-reduce-motion') ? 0 : 250);
            }
        },

        // reader.js: the pill was clicked on a list in relevance order. Each new story joins the list once, at the top
        // of its group (stories.js insert_by_rank), and nothing listed moves. The first of them is brought into view.
        // Stories counted past the pill's cap stay counted, for the next tap.
        insert_relevance_new_stories: function (list, state, stories) {
            var next = this.realtime_new_stories;
            _.extend(next.overflow, state.overflow, state.pending_at);
            next.user_profiles = next.user_profiles.concat(state.user_profiles);
            var offered = stories.slice(0, this.constants.REALTIME_NEW_STORY_CAP);
            _.each(stories.slice(this.constants.REALTIME_NEW_STORY_CAP), function (attributes) {
                next.buffered[attributes.story_hash] = attributes;
            });
            var known_profiles = this.model.user_profiles;
            known_profiles.add(_.reject(state.user_profiles, function (profile) {
                return known_profiles.get(profile.id);
            }));
            this.hold_mark_read_for_new_stories();
            this.hold_story_scroll_for_new_stories();
            var collection = this.model.stories;
            var added = collection.insert_by_rank(this.model.note_relevance_stories(list.relevance, offered, collection));
            if (NEWSBLUR.app.story_titles) NEWSBLUR.app.story_titles.draw_relevance();
            this.show_realtime_new_stories_pill();
            var first = _.min(added, function (story) { return collection.indexOf(story); });
            if (first && first.story_title_view) {
                var $story_titles = this.$s.$story_titles;
                var container_top = $story_titles[0].getBoundingClientRect().top;
                var target = $story_titles.scrollTop() + first.story_title_view.el.getBoundingClientRect().top -
                    container_top - 40;
                $story_titles.stop().animate({ scrollTop: Math.max(0, target) },
                    this.$s.$body.hasClass('NB-reduce-motion') ? 0 : 250);
            }
        },

        // ======================
        // = Web Feed Streaming =
        // ======================

        handle_webfeed_start: function (data) {
            NEWSBLUR.log(['webfeed:start', data]);
            if (this.add_site_view) {
                this.add_site_view.handle_webfeed_start(data);
            }
        },

        handle_webfeed_progress: function (data) {
            NEWSBLUR.log(['webfeed:progress', data]);
            if (this.add_site_view) {
                this.add_site_view.handle_webfeed_progress(data);
            }
        },

        handle_webfeed_variants: function (data) {
            NEWSBLUR.log(['webfeed:variants', data]);
            if (this.add_site_view) {
                this.add_site_view.handle_webfeed_variants(data);
            }
        },

        handle_webfeed_complete: function (data) {
            NEWSBLUR.log(['webfeed:complete', data]);
            if (this.add_site_view) {
                this.add_site_view.handle_webfeed_complete(data);
            }
        },

        handle_webfeed_error: function (data) {
            NEWSBLUR.log(['webfeed:error', data]);
            if (this.add_site_view) {
                this.add_site_view.handle_webfeed_error(data);
            }
        },

        handle_webfeed_subscribe_update: function (data) {
            NEWSBLUR.log(['webfeed:subscribe_update', data]);
            if (this.add_site_view) {
                this.add_site_view.handle_webfeed_subscribe_update(data);
            }
        },

        // =============================
        // = Reorganize with AI events =
        // =============================

        handle_reorganize_event: function (event_type, data) {
            NEWSBLUR.log(['reorganize:' + event_type, data]);
            if (NEWSBLUR.organizer && NEWSBLUR.organizer.ai) {
                NEWSBLUR.organizer.ai.handle_event(event_type, data);
            }
        },

        // ============================
        // = Describe Feeds Streaming =
        // ============================

        handle_describe_event: function (data) {
            NEWSBLUR.log(['describe:' + (data && data.type), data]);
            if (this.add_site_view && this.add_site_view.describe_view) {
                this.add_site_view.describe_view.handle_event(data);
            }
        },

        handle_ask_ai_start: function (data) {
            this.find_ask_ai_view_for_story(data.story_hash, data.question_id, data.request_id);
        },

        handle_ask_ai_chunk: function (data) {
            var view = this.find_ask_ai_view_for_story(data.story_hash, data.question_id, data.request_id);
            if (view && data.chunk) {
                view.append_chunk(data.chunk);
            }
        },

        handle_ask_ai_complete: function (data) {
            var view = this.find_ask_ai_view_for_story(data.story_hash, data.question_id, data.request_id);
            if (view) {
                view.complete_response();
            }
        },

        handle_ask_ai_error: function (data) {
            var view = this.find_ask_ai_view_for_story(data.story_hash, data.question_id, data.request_id);
            if (view) {
                view.show_error(data.error);
            }
        },

        handle_ask_ai_usage: function (data) {
            var view = this.find_ask_ai_view_for_story(data.story_hash, data.question_id, data.request_id);
            if (view) {
                view.show_usage_message(data.message);
            }
        },

        find_ask_ai_view_for_story: function (story_hash, question_id, request_id) {
            var $ask_ai_elements = $('.NB-story-ask-ai-inline, .NB-story-ask-ai-pane');
            for (var i = 0; i < $ask_ai_elements.length; i++) {
                var view = $($ask_ai_elements[i]).data('view');
                if (!view) continue;
                if (view.story_hash !== story_hash) continue;
                if (view.question_id !== question_id) continue;
                // If server sends a request_id, only match views with that exact request_id
                // This prevents matching views that never got a request_id (e.g., transcription errors)
                if (request_id) {
                    if (view.active_request_id === request_id) {
                        return view;
                    }
                    continue;
                }
                // No request_id from server, match first view for this story/question
                return view;
            }
            return null;
        },

        // ===================
        // = Archive Assistant =
        // ===================

        handle_archive_assistant_start: function (data) {
            var view = this.find_archive_view_for_query(data.query_id);
            if (view) {
                view.handle_stream_start(data);
            }
        },

        handle_archive_assistant_chunk: function (data) {
            var view = this.find_archive_view_for_query(data.query_id);
            if (view && data.content) {
                view.append_chunk(data.content);
            }
        },

        handle_archive_assistant_tool_call: function (data) {
            var view = this.find_archive_view_for_query(data.query_id);
            if (view) {
                view.show_tool_call(data.tool, data.input);
            }
        },

        handle_archive_assistant_tool_result: function (data) {
            var view = this.find_archive_view_for_query(data.query_id);
            if (view) {
                view.show_tool_result(data.tool, data.summary, data.preview);
            }
        },

        handle_archive_assistant_complete: function (data) {
            var view = this.find_archive_view_for_query(data.query_id);
            if (view) {
                view.complete_response(data);
            }
        },

        handle_archive_assistant_error: function (data) {
            var view = this.find_archive_view_for_query(data.query_id);
            if (view) {
                view.show_error(data.error);
            }
        },

        handle_archive_assistant_truncated: function (data) {
            var view = this.find_archive_view_for_query(data.query_id);
            if (view) {
                view.handle_truncation(data);
            }
        },

        find_archive_view_for_query: function (query_id) {
            // Use the archive_view reference directly instead of jQuery data lookup
            if (this.archive_view && this.archive_view.active_query_id === query_id) {
                return this.archive_view;
            }
            return null;
        },

        // ==========================
        // = Archive Extension Real-time =
        // ==========================

        handle_archive_new: function (data) {
            NEWSBLUR.log(['Archive: New archives received via WebSocket', data.count]);
            var view = this.find_archive_view();
            if (view && view.handle_archive_new) {
                view.handle_archive_new(data);
            }
        },

        handle_archive_deleted: function (data) {
            NEWSBLUR.log(['Archive: Archives deleted via WebSocket', data.archive_ids]);
            var view = this.find_archive_view();
            if (view && view.handle_archive_deleted) {
                view.handle_archive_deleted(data);
            }
        },

        handle_archive_categories: function (data) {
            NEWSBLUR.log(['Archive: Categories updated via WebSocket', data.archive_id, data.categories]);
            var view = this.find_archive_view();
            if (view && view.handle_archive_categories) {
                view.handle_archive_categories(data);
            }
        },

        find_archive_view: function () {
            var $archive_view = $('.NB-archive-view');
            if ($archive_view.length) {
                return $archive_view.data('view');
            }
            return null;
        },

        update_discover_indexing_progress: function (message) {
            var $related_stories_buttons = $('.NB-sideoption.NB-feed-story-discover');

            if (message == "start") {
                this.show_discover_indexing_tooltip(true);
            } else if (message == "done") {
                var tipsy = $related_stories_buttons.data('tipsy');
                _.defer(function () {
                    if (!tipsy) return;
                    tipsy.disable();
                    tipsy.hide();
                });
                // Retry loading discover stories if the discover view is open
                if (this.current_discover_stories_view && this.current_discover_stories_view.is_open) {
                    this.current_discover_stories_view.retry_load_stories();
                }
            } else if (_.string.startsWith(message, 'feeds:')) {
                var feed_ids = message.replace('feeds:', '').split(',');
                _.each(feed_ids, function (feed_id) {
                    var feed = NEWSBLUR.assets.get_feed(parseInt(feed_id, 10));
                    if (feed) {
                        feed.set('discover_indexed', true);
                    }
                });
                this.show_discover_indexing_tooltip(false);
                var indexed = NEWSBLUR.assets.feeds.discover_indexed();
                var total = NEWSBLUR.assets.feeds.length;
                var progress = Math.ceil(indexed / total * 100);
                NEWSBLUR.utils.attach_loading_gradient($related_stories_buttons, progress);
            }

            // Forward to the discover popover if it's open
            var popover = NEWSBLUR.ReaderPopover._popover;
            if (popover && popover._open && popover.update_discover_progress) {
                popover.update_discover_progress(message);
            }
        },

        show_discover_indexing_tooltip: function (show) {
            var $related_stories_buttons = $('.NB-sideoption.NB-feed-story-discover');

            $related_stories_buttons.each(function () {
                var $button = $(this);
                var tipsy = $button.data('tipsy');
                console.log(["tipsy", $button, tipsy]);
                if (tipsy) return;

                $button.tipsy({
                    title: function () { return gettext("Hang tight, indexing..."); },
                    gravity: 'se',
                    fade: true,
                    trigger: 'hover',
                    position: 'top-right',
                    offset: 4
                });
                var tipsy = $button.data('tipsy');
                _.defer(function () {
                    tipsy.enable();
                    if (show) tipsy.show();
                });
                _.delay(function () {
                    tipsy.hide();
                }, 3 * 1000);
            });

            return $related_stories_buttons;
        },

        watch_navigator_online: function () {
            window.removeEventListener('online', _.bind(this.setup_socket_realtime_unread_counts, this));
            window.removeEventListener('offline', _.bind(this.setup_socket_realtime_unread_counts, this));
            window.addEventListener('online', _.bind(this.setup_socket_realtime_unread_counts, this));
            window.addEventListener('offline', _.bind(this.setup_socket_realtime_unread_counts, this));
        },

        send_socket_active_feeds: function () {
            if (!this.socket) return;

            var active_feeds = _.compact(this.model.feeds.map(function (feed) {
                return feed.get('active') && feed.id;
            }));
            active_feeds = active_feeds.concat(this.model.social_feeds.pluck('id'));

            if (active_feeds.length) {
                this.socket.emit('subscribe:feeds', active_feeds, NEWSBLUR.Globals.username);
            }

            return active_feeds;
        },

        handle_wakeup: function () {
            $.dreamOn();
            $.wakeUp(_.bind(function () {
                console.log(["Wakeup, reconnecting to real-time socket.io...", new Date()]);
                this.ensure_socket_connected_on_return();
            }, this), {}, 1 * 1000);
        },

        setup_feed_refresh: function (new_feeds) {
            var refresh_interval = this.constants.FEED_REFRESH_INTERVAL;
            var feed_count = this.model.feeds.size();

            if (!NEWSBLUR.Globals.is_premium) {
                refresh_interval *= 2;
            }
            if (feed_count > 250) {
                refresh_interval *= 2;
            }
            if (feed_count > 500) {
                refresh_interval *= 1.5;
            }
            if (this.flags['feed_refreshing_in_realtime'] && !this.flags['has_unfetched_feeds'] &&
                this.socket && this.socket.connected) {
                refresh_interval *= 10;
            }

            if (new_feeds && feed_count < 250) {
                refresh_interval = (1000 * 60) * 1 / 6;
            } else if (new_feeds && feed_count < 500) {
                refresh_interval = (1000 * 60) * 1 / 4;
            }

            // 10 second minimum
            refresh_interval = Math.max(10 * 1000, refresh_interval);

            // Add 0-100% random delay
            refresh_interval = parseInt(refresh_interval * (1 + Math.random()), 10);

            clearInterval(this.flags.feed_refresh);

            this.flags.feed_refresh = setInterval(function () {
                if (!NEWSBLUR.reader.flags['pause_feed_refreshing']) {
                    NEWSBLUR.reader.force_feeds_refresh();
                }
            }, refresh_interval);
            this.flags.refresh_interval = parseInt(refresh_interval / 1000, 10);
            if (!this.socket || !this.socket.connected) {
                $('.NB-module-content-account-realtime').attr('title', interpolate(ngettext("Updating sites every %(count)s second...", "Updating sites every %(count)s seconds...", this.flags.refresh_interval), {count: this.flags.refresh_interval}, true)).addClass('NB-error');
                this.apply_tipsy_titles();
            }
            NEWSBLUR.log(["Setting refresh interval to every " + this.flags.refresh_interval + " seconds."]);
            // if (this.socket && !this.socket.connected) {
            //     // force disconnected since it's probably in a bad reconnect state.
            //     console.log(["Forcing socket disconnection...", this.socket]);
            //     this.socket.disconnect();
            // }
        },

        poll_for_fetch_completion: function (feed_id) {
            clearInterval(this.flags['fetch_poll_interval']);
            var self = this;
            var attempts = 0;
            this.flags['fetch_poll_interval'] = setInterval(function () {
                attempts += 1;
                if (self.active_feed != feed_id || attempts > 30) {
                    clearInterval(self.flags['fetch_poll_interval']);
                    return;
                }
                $.ajax({
                    url: '/reader/feed/' + feed_id,
                    data: { page: 1, include_hidden: true, insta_fetch: true },
                    type: 'GET',
                    success: function (data) {
                        if (data && data.fetched_once) {
                            clearInterval(self.flags['fetch_poll_interval']);
                            NEWSBLUR.app.story_titles.hide_fetching_indicator();
                            self.force_feed_refresh(feed_id);
                        }
                    }
                });
            }, 2000);
        },

        force_feed_refresh: function (feed_id, new_feed_id) {
            if (!feed_id && this.flags['add_site_view']) {
                // reader.js: open_add_site sets active_feed to 'add-site', which is a view and not a
                // feed. Refresh every feed, which includes a site just added, and leave the view open.
                this.force_feeds_refresh(function () {
                    NEWSBLUR.reader.check_feed_fetch_progress();
                }, true, null, NEWSBLUR.app.taskbar_info.show_stories_error);
                return;
            }

            feed_id = feed_id || this.active_feed;
            new_feed_id = _.isNumber(new_feed_id) && new_feed_id || feed_id;
            console.log(["force_feed_refresh", feed_id, new_feed_id]);
            this.force_feeds_refresh(function () {
                NEWSBLUR.motion.refresh_completed(NEWSBLUR.reader.$s.$story_titles_header[0]);
                // Open the feed back up if it is being refreshed and is still open.
                if (NEWSBLUR.reader.active_feed == feed_id || NEWSBLUR.reader.active_feed == new_feed_id) {
                    NEWSBLUR.reader.open_feed(new_feed_id, { force: true });
                }

                NEWSBLUR.reader.check_feed_fetch_progress();
            }, true, new_feed_id, NEWSBLUR.app.taskbar_info.show_stories_error);
        },

        force_feeds_refresh: function (callback, replace_active_feed, feed_id, error_callback) {
            if (callback) {
                this.cache.refresh_callback = callback;
            } else {
                delete this.cache.refresh_callback;
            }

            this.flags['pause_feed_refreshing'] = true;
            this.model.refresh_feeds(_.bind(function (data) {
                this.post_feed_refresh(data);
            }, this), this.flags['has_unfetched_feeds'], feed_id, error_callback);

            if (this.socket && this.socket.connected) {
                NEWSBLUR.assets.stories.retry_failed_marked_read_stories();
            }
        },

        post_feed_refresh: function (data) {
            var feeds = this.model.feeds;

            if (this.cache.refresh_callback && $.isFunction(this.cache.refresh_callback)) {
                this.cache.refresh_callback(feeds);
                delete this.cache.refresh_callback;
            }

            NEWSBLUR.app.sidebar_header.update_interactions_count(data.interactions_count);

            this.flags['refresh_inline_feed_delay'] = false;
            this.flags['pause_feed_refreshing'] = false;
            this.check_feed_fetch_progress();
            this.toggle_focus_in_slider();
        },

        feed_unread_count: function (feed_id, options) {
            options = options || {};
            feed_id = feed_id || this.active_feed;
            if (!feed_id) return;

            var feed = this.model.get_feed(feed_id);
            if (!feed) return;

            var subs = feed.get('num_subscribers');
            var delay = options.realtime ? subs * 10 : 0; // subs/100 seconds: 6,000 subs = 60s, 20 subs = 0.2s

            _.delay(_.bind(function () {
                this.model.feed_unread_count(feed_id, options.callback);
            }, this), Math.random() * delay);
        },

        update_interactions_count: function () {
            this.model.interactions_count(function (data) {
                NEWSBLUR.app.sidebar_header.update_interactions_count(data.interactions_count);
            }, $.noop);
        },

        // reader.js: the open tab's own notices use the permission a click already got (reader_web_push.js turn_on)
        // and show nothing without it. push.js asks for the permission whenever it hasn't been told it has it, so it is
        // reached only once the browser has allowed them, where the browser answers at once and asks nothing.
        can_notify_here: function () {
            return !!(window.Notification && window.Notification.permission == 'granted');
        },

        push_notification_setup: function (feed_id) {
            if (!this.can_notify_here()) return;
            var feed = NEWSBLUR.assets.get_feed(feed_id);
            if (!feed) {
                console.log(['Notification setup failed, no feed!', feed_id]);
                return;
            }
            Push.create("NewsBlur", {
                body: interpolate(gettext("%(feed_title)s notifications are set up"), {feed_title: feed.get('feed_title')}, true),
                icon: $.favicon_image_url(feed),
                timeout: 10000,
                onClick: function () {
                    window.focus();
                    this.close();
                }
            });
        },

        push_notification: function (story_hash, story_title) {
            // reader.js: a browser the server sends Web Push to shows the story or summary from its service worker
            // (reader_web_push.js worker_shows), so its tabs show none of their own.
            if (NEWSBLUR.web_push && NEWSBLUR.web_push.worker_shows()) return;
            if (!this.can_notify_here()) return;
            var feed_id = story_hash.slice(0, story_hash.indexOf(':'));
            var feed = NEWSBLUR.assets.get_feed(feed_id);
            if (!feed) {
                console.log(['Error: Couldn\'t find find for notification', feed_id, story_hash, story_title]);
                return;
            }

            Push.create(feed.get('feed_title'), {
                body: story_title,
                icon: $.favicon_image_url(feed),
                timeout: 10000,
                onClick: function () {
                    window.focus();
                    this.close();
                    console.log(['push open', feed_id, story_hash, window.NEWSBLUR]);
                    window.NEWSBLUR.reader.open_feed(feed_id, {
                        'story_id': story_hash
                    });
                }
            });
        },

        // ===================
        // = Mouse Indicator =
        // ===================

        setup_mousemove_on_views: function () {
            this.hide_mouse_indicator();

            if (this.story_view == 'story' ||
                this.story_view == 'text' ||
                this.flags['feed_view_showing_story_view'] ||
                this.flags['temporary_story_view']) {
                this.hide_mouse_indicator();
            } else {
                _.delay(_.bind(this.show_mouse_indicator, this), 350);
            }
        },

        hide_mouse_indicator: function () {
            var self = this;

            if (!this.flags['mouse_indicator_hidden']) {
                this.flags['mouse_indicator_hidden'] = true;
                if (this.$s.$mouse_indicator) {
                    this.$s.$mouse_indicator.animate({ 'opacity': 0, 'left': -10 }, {
                        'duration': 200,
                        'queue': false,
                        'complete': function () {
                            self.flags['mouse_indicator_hidden'] = true;
                        }
                    });
                }
            }
        },

        show_mouse_indicator: function () {
            var self = this;

            if (NEWSBLUR.assets.preference('feed_view_single_story')) return;

            if (this.flags['mouse_indicator_hidden']) {
                this.flags['mouse_indicator_hidden'] = false;
                if (this.$s.$mouse_indicator) {
                    this.$s.$mouse_indicator.animate({ 'opacity': 1, 'left': 0 }, {
                        'duration': 200,
                        'queue': false,
                        'complete': function () {
                            self.flags['mouse_indicator_hidden'] = false;
                        }
                    });
                }
            }
        },

        handle_mouse_indicator_hover: function () {
            var self = this;
            var $callout = $('.NB-callout-mouse-indicator');
            $('.NB-callout-text', $callout).text(gettext('Lock'));
            $callout.corner('5px');

            this.$s.$mouse_indicator.hover(function () {
                if (self.model.preference('lock_mouse_indicator')) {
                    $('.NB-callout-text', $callout).text(gettext('Unlock'));
                } else {
                    $('.NB-callout-text', $callout).text(gettext('Lock'));
                }
                self.flags['still_hovering_on_mouse_indicator'] = true;
                setTimeout(function () {
                    if (self.flags['still_hovering_on_mouse_indicator']) {
                        $callout.css({
                            'display': 'block'
                        }).animate({
                            'opacity': 1,
                            'left': '20px'
                        }, { 'duration': 200, 'queue': false });
                    }
                }, 50);
            }, function () {
                self.flags['still_hovering_on_mouse_indicator'] = false;
                $callout.animate({ 'opacity': 0, 'left': '-100px' }, { 'duration': 200, 'queue': false });
            });
        },

        lock_mouse_indicator: function () {
            var self = this;
            var $callout = $('.NB-callout-mouse-indicator');

            if (self.model.preference('lock_mouse_indicator')) {
                self.model.preference('lock_mouse_indicator', 0);
                $('.NB-callout-text', $callout).text(gettext('Unlocked'));
            } else {

                self.model.preference('lock_mouse_indicator', this.cache.mouse_position_y);
                $('.NB-callout-text', $callout).text(gettext('Locked'));
            }

            setTimeout(function () {
                self.flags['still_hovering_on_mouse_indicator'] = true;
                $callout.fadeOut(200);
            }, 500);
        },

        position_mouse_indicator: function () {
            if (!_.contains(['split', 'full'],
                NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) return;

            var position = this.model.preference('lock_mouse_indicator');
            var container = this.layout.contentLayout.state.container.innerHeight - 30;

            if (position <= 0 || position > container) {
                position = 20; // Start with a 20 offset
            } else {
                position = position - 8; // Compensate for mouse indicator height.
            }

            this.$s.$mouse_indicator.css('top', position);
            // console.log(["position_mouse_indicator", NEWSBLUR.reader.cache.mouse_position_y, position]);
            this.cache.mouse_position_y = position;
        },

        // ==========================
        // = Login and Signup Forms =
        // ==========================

        handle_login_and_signup_forms: function () {
            var self = this;
            var $hidden_inputs = $('.NB-signup-hidden');
            var $signup_username = $('input[name=signup-username]');

            $signup_username.bind('focus', function () {
                $hidden_inputs.slideDown(300);
            }).bind('blur', function () {
                if ($signup_username.val().length < 1) {
                    $hidden_inputs.slideUp(300);
                }
            });
        },

        // ==================
        // = Features Board =
        // ==================

        load_feature_page: function (direction) {
            var self = this;
            var $module = $('.NB-module-features');
            var $next = $('.NB-module-features .NB-module-next-page');
            var $previous = $('.NB-module-features .NB-module-previous-page');

            $module.addClass('NB-loading');

            if (direction == -1 && this.counts['feature_page'] <= 0) {
                $module.removeClass('NB-loading');
                this.counts['feature_page'] = 0;
                return;
            }
            if (direction == 1 && this.flags['features_last_page']) {
                $module.removeClass('NB-loading');
                return;
            }

            this.model.get_features_page(this.counts['feature_page'] + direction, function (features) {
                $module.removeClass('NB-loading');

                if (!features) return;

                self.counts['feature_page'] += direction;

                var $table = $.make('table', { className: 'NB-features', cellSpacing: 0, cellPadding: 0 });
                for (var f in features) {
                    if (f == 3) break;
                    var feature = features[f];
                    var $tr = $.make('tr', { className: 'NB-module-feature' }, [
                        $.make('td', { className: 'NB-module-feature-date' }, feature.date),
                        $.make('td', { className: 'NB-module-feature-description' }, feature.description)
                    ]);
                    $table.append($tr);
                }

                $('.NB-module-features .NB-features').replaceWith($table);

                var features_count = features.length;
                if (features_count < 4) {
                    $next.addClass('NB-disabled');
                    self.flags['features_last_page'] = true;
                } else {
                    $next.removeClass('NB-disabled');
                    self.flags['features_last_page'] = false;
                }
                if (self.counts['feature_page'] > 0) {
                    $previous.removeClass('NB-disabled');
                } else {
                    $previous.addClass('NB-disabled');
                }

            }, function () {
                $module.removeClass('NB-loading');
            });
        },

        open_story_by_permalink: function (url) {
            var self = this;

            this.model.find_story_by_permalink(url, function (data) {
                if (data.code !== 1) {
                    window.open(url, '_blank');
                    return;
                }

                var feed_id = data.story_feed_id;
                var story_hash = data.story_hash;

                if (data.is_subscribed) {
                    self.open_feed(feed_id, { story_id: story_hash });
                } else {
                    self.load_feed_in_tryfeed_view(feed_id, {
                        feed: data.feed,
                        story_id: story_hash
                    });
                }
            }, function () {
                window.open(url, '_blank');
            });
        },

        setup_howitworks_hovers: function () {
            var $page_indicators = $('.NB-module-howitworks .NB-module-page-indicator');
            $page_indicators.bind('mouseenter', _.bind(function (e) {
                var page = $(e.target).prevAll('.NB-module-page-indicator').length;
                this.load_howitworks_page(page);
            }, this));
        },

        load_howitworks_page: function (page) {
            var self = this;
            var $next = $('.NB-module-howitworks .NB-module-next-page');
            var $previous = $('.NB-module-howitworks .NB-module-previous-page');
            var $pages = $('.NB-howitworks-page');
            var $page_indicators = $('.NB-module-howitworks .NB-module-page-indicator');
            var pages_count = $pages.length;

            if (page == -1) {
                return;
            }
            if (page >= pages_count) {
                return;
            }

            $pages.removeClass("NB-active");
            $page_indicators.removeClass("NB-active");
            $pages.eq(page).addClass("NB-active");
            $page_indicators.eq(page).addClass("NB-active");

            if (page >= pages_count - 1) {
                $next.addClass('NB-disabled');
            } else {
                $next.removeClass('NB-disabled');
            }
            if (page <= 0) {
                $previous.addClass('NB-disabled');
            } else {
                $previous.removeClass('NB-disabled');
            }
        },

        // ========
        // = FTUX =
        // ========

        setup_ftux_add_feed_callout: function (message) {
            var self = this;
            if (this.flags['bouncing_callout']) return;

            $('.NB-callout-ftux .NB-callout-text').text(message || gettext('First things first...'));
            $('.NB-callout-ftux').corner('5px');
            $('.NB-callout-ftux').css({
                'opacity': 0,
                'display': 'block'
            }).animate({
                'opacity': 1,
                'bottom': 36
            }, {
                'duration': 750,
                'easing': 'easeInOutQuint'
            }).each(function () {
                var $this = $(this);
                self.flags['bouncing_callout'] = setInterval(function () {
                    $this.animate({ 'bottom': '+=2px' }, { 'duration': 200, 'easing': 'easeInOutQuint' })
                        .animate({ 'bottom': '+=0px' }, { 'duration': 50 })
                        .animate({ 'bottom': '-=2px' }, { 'duration': 200, 'easing': 'easeInOutQuint' });
                }, 1000);
            });
        },

        setup_ftux_signup_callout: function () {
            var self = this;

            if (!this.flags['bouncing_callout']) {
                $('.NB-callout-ftux-signup .NB-callout-text').text(gettext('Signup'));
                $('.NB-callout-ftux-signup').corner('5px');
                $('.NB-callout-ftux-signup').css({
                    'opacity': 0,
                    'display': 'block'
                }).animate({
                    'opacity': 1,
                    'bottom': 36
                }, {
                    'duration': 750,
                    'easing': 'easeInOutQuint'
                }).each(function () {
                    var $this = $(this);
                    self.flags['bouncing_callout'] = setInterval(function () {
                        $this.animate({ 'bottom': '+=2px' }, { 'duration': 200, 'easing': 'easeInOutQuint' })
                            .animate({ 'bottom': '+=0px' }, { 'duration': 50 })
                            .animate({ 'bottom': '-=2px' }, { 'duration': 200, 'easing': 'easeInOutQuint' });
                    }, 10000);
                });
            }
        },

        // =============================
        // = Import from Google Reader =
        // =============================

        start_count_unreads_after_import: function () {
            var self = this;
            var $progress = this.$s.$feeds_progress;
            var $bar = $('.NB-progress-bar', $progress);
            var percentage = 0;
            var feeds_count = _.keys(this.model.feeds).length;

            if (!this.flags['pause_feed_refreshing'] || this.flags['has_unfetched_feeds']) return;

            this.flags['count_unreads_after_import_working'] = true;

            $('.NB-progress-title', $progress).text(gettext('Counting is difficult'));
            $('.NB-progress-counts', $progress).hide();
            $('.NB-progress-percentage', $progress).hide();
            $bar.progressbar({
                value: percentage
            });

            setTimeout(function () {
                if (self.flags['count_unreads_after_import_working']) {
                    self.animate_progress_bar($bar, feeds_count / 30);
                    self.show_progress_bar();
                }
            }, 500);
        },

        finish_count_unreads_after_import: function (data) {
            data = data || {};
            $('.NB-progress-bar', this.$s.$feeds_progress).progressbar({
                value: 100
            });
            this.flags['count_unreads_after_import_working'] = false;
            clearTimeout(this.locks['animate_progress_bar']);
            this.$s.$feed_link_loader.fadeOut(250);
            this.$s.$feed_link_error.css({ 'display': 'none' });
            this.setup_feed_refresh();
            if (!this.flags['has_unfetched_feeds']) {
                this.hide_progress_bar();
            }
        },

        // =====================
        // = Recommended Feeds =
        // =====================

        load_recommended_feeds: function () {
            // Reload recommended feeds every 60 minutes.
            clearInterval(this.locks.load_recommended_feed);
            this.locks.load_recommended_feed = setInterval(_.bind(function () {
                this.load_recommended_feed(0, true);
            }, this), 60 * 60 * 1000);
        },

        load_feed_in_tryfeed_view: function (feed_id, options) {
            options = options || {};
            var feed_data = options.feed && (options.feed.attributes || options.feed);
            var feed = _.extend({
                id: feed_id,
                feed_id: feed_id,
                feed_title: options.feed && options.feed.feed_title,
                temp: true
            }, feed_data);
            var $tryfeed_container = this.$s.$tryfeed_header.closest('.NB-feeds-header-container');

            this.flags['tryfeed_discover_origin'] = options.discover_origin || null;
            var dominated_titles = ['Untitled', '[Untitled]', 'search results', ''];
            this.flags['tryfeed_title'] = (feed.feed_title && dominated_titles.indexOf(feed.feed_title) === -1) ? feed.feed_title : null;

            this.reset_feed(options);
            feed = this.model.set_feed(feed_id, feed);

            $('.NB-feeds-header-title', this.$s.$tryfeed_header).text(feed.get('feed_title'));
            var $tryfeed_icon = $.favicon_el(feed, {
                image_class: 'NB-feeds-header-icon',
                emoji_class: 'NB-feeds-header-icon NB-feed-emoji',
                colored_class: 'NB-feeds-header-icon NB-feed-icon-colored'
            });
            if ($tryfeed_icon) {
                $('.NB-feeds-header-icon', this.$s.$tryfeed_header).replaceWith($tryfeed_icon);
            }

            $tryfeed_container.slideDown(350, _.bind(function () {
                options.force = true;
                options.try_feed = true;
                this.open_feed(feed_id, options);
                this.flags['showing_feed_in_tryfeed_view'] = true;
                this.$s.$tryfeed_header.addClass('NB-selected');
            }, this));
        },

        load_social_feed_in_tryfeed_view: function (social_feed, options) {
            options = options || {};
            if (_.isNumber(social_feed)) {
                social_feed = this.model.get_feed('social:' + social_feed);
            } else if (_.isString(social_feed)) {
                social_feed = this.model.get_feed(social_feed);
            }

            if (!social_feed) {
                social_feed = this.model.add_social_feed(options.feed);
            }

            var $tryfeed_container = this.$s.$tryfeed_header.closest('.NB-feeds-header-container');

            this.reset_feed();

            $('.NB-feeds-header-title', this.$s.$tryfeed_header).text(social_feed.get('username'));
            var $tryfeed_icon = $.favicon_el(social_feed, {
                image_class: 'NB-feeds-header-icon',
                emoji_class: 'NB-feeds-header-icon NB-feed-emoji',
                colored_class: 'NB-feeds-header-icon NB-feed-icon-colored'
            });
            if ($tryfeed_icon) {
                $('.NB-feeds-header-icon', this.$s.$tryfeed_header).replaceWith($tryfeed_icon);
            }

            $tryfeed_container.slideDown(350, _.bind(function () {
                this.open_social_stories(social_feed.get('id'), options);
                this.switch_taskbar_view('feed');
                this.switch_story_layout();
                this.flags['showing_social_feed_in_tryfeed_view'] = true;
                this.$s.$tryfeed_header.addClass('NB-selected');
            }, this));
        },

        hide_tryfeed_view: function () {
            var $tryfeed_container = this.$s.$tryfeed_header.closest('.NB-feeds-header-container');
            $tryfeed_container.slideUp(350);
            $('.NB-tryfeed-banner-container').remove();
            $('.NB-tryfeed-subscribe-banner').remove();
            $('.NB-tryfeed-follow-banner').remove();
            $('.NB-tryfeed-signup-banner').remove();
            $('.NB-search-indexing-banner').remove();
            this.flags['showing_feed_in_tryfeed_view'] = false;
            this.flags['showing_social_feed_in_tryfeed_view'] = false;
            this.flags['tryfeed_discover_origin'] = null;
            this.flags['tryfeed_title'] = null;
        },

        show_tryfeed_add_button: function () {
            if ($('.NB-tryfeed-subscribe-banner').length) return;

            var self = this;
            var feed_id = this.active_feed;
            var feed = this.model.get_feed(feed_id);
            var $icon = $.favicon_el(feed, {
                image_class: 'NB-tryfeed-banner-icon',
                emoji_class: 'NB-tryfeed-banner-icon NB-feed-emoji',
                colored_class: 'NB-tryfeed-banner-icon NB-feed-icon-colored'
            });

            var $go_back = this.make_tryfeed_go_back_link();

            var $banner = $.make('div', { className: 'NB-tryfeed-subscribe-banner' }, [
                $icon || $.make('div', { className: 'NB-tryfeed-banner-icon' }),
                $.make('div', { className: 'NB-tryfeed-banner-content' }, [
                    $.make('div', { className: 'NB-tryfeed-banner-text' }, this.flags['tryfeed_title'] || (feed ? feed.get('feed_title') : gettext('Subscribe'))),
                    $.make('div', { className: 'NB-tryfeed-banner-subtext' }, gettext('Subscribe to add this feed to your NewsBlur'))
                ]),
                $.make('div', { className: 'NB-tryfeed-banner-button NB-tryfeed-banner-button-green' }, gettext('Subscribe'))
            ]);

            $banner.on('click', function (e) {
                if ($(e.target).closest('.NB-tryfeed-go-back').length) return;
                e.preventDefault();
                self.add_recommended_feed(feed_id);
            });

            var $container = $.make('div', { className: 'NB-tryfeed-banner-container' }, [
                $banner,
                $go_back
            ].filter(Boolean)).css({ 'opacity': 0 });

            $('#story_titles').find('.NB-story-titles').before($container);
            $container.animate({ 'opacity': 1 }, { 'duration': 600 });
        },

        make_tryfeed_go_back_link: function () {
            var origin = this.flags['tryfeed_discover_origin'];
            if (!origin) return null;

            var self = this;
            var parts = [gettext('Discover')];
            if (origin.tab_label) {
                parts.push(origin.tab_label);
            }
            if (origin.category) {
                parts.push(origin.category.charAt(0).toUpperCase() + origin.category.slice(1));
            }
            if (origin.subcategory) {
                parts.push(origin.subcategory.charAt(0).toUpperCase() + origin.subcategory.slice(1));
            }
            if (origin.query) {
                parts.push('"' + origin.query + '"');
            }

            var breadcrumb_els = [];
            for (var i = 0; i < parts.length; i++) {
                if (i > 0) {
                    breadcrumb_els.push($.make('span', { className: 'NB-tryfeed-go-back-separator' }, ' \u203a '));
                }
                breadcrumb_els.push($.make('span', { className: 'NB-tryfeed-go-back-part' }, parts[i]));
            }

            // reader.js: "Go back to Discover › Category" as one translated
            // sentence with the breadcrumb as a placeholder.
            var $link = $.make('div', { className: 'NB-tryfeed-go-back' }, NEWSBLUR.utils.interpolate_nodes(
                gettext('Go back to %(breadcrumb)s'),
                { breadcrumb: $.make('span', { className: 'NB-tryfeed-go-back-breadcrumb' }, breadcrumb_els) },
                function (text) {
                    return $.make('span', { className: 'NB-tryfeed-go-back-label' }).text(text);
                }
            ));

            $link.on('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                self.open_add_site({
                    tab: origin.tab,
                    category: origin.category,
                    subcategory: origin.subcategory,
                    search_id: origin.search_id,
                    shared_prompt: origin.shared_prompt,
                    scroll_top: origin.scroll_top
                });
            });

            return $link;
        },

        correct_tryfeed_title: function () {
            var feed = this.model.get_feed(this.active_feed);
            var title = this.flags['tryfeed_title'] || feed.get('feed_title');
            $('.NB-feeds-header-title', this.$s.$tryfeed_header).text(title);
            $('.NB-tryfeed-banner-text').text(title);

            // Update favicon in tryfeed header
            var $header_icon = $.favicon_el(feed, {
                image_class: 'NB-feeds-header-icon',
                emoji_class: 'NB-feeds-header-icon NB-feed-emoji',
                colored_class: 'NB-feeds-header-icon NB-feed-icon-colored'
            });
            if ($header_icon) {
                $('.NB-feeds-header-icon', this.$s.$tryfeed_header).replaceWith($header_icon);
            }

            // Update favicon in subscribe banner
            var $banner_icon = $.favicon_el(feed, {
                image_class: 'NB-tryfeed-banner-icon',
                emoji_class: 'NB-tryfeed-banner-icon NB-feed-emoji',
                colored_class: 'NB-tryfeed-banner-icon NB-feed-icon-colored'
            });
            if ($banner_icon) {
                $('.NB-tryfeed-subscribe-banner .NB-tryfeed-banner-icon').replaceWith($banner_icon);
            }

            this.make_feed_title_in_stories();
        },

        show_tryfeed_follow_button: function () {
            if ($('.NB-tryfeed-follow-banner').length) return;

            var self = this;
            var feed_id = this.active_feed;
            var feed = this.model.get_feed(feed_id);
            var $icon = $.favicon_el(feed, {
                image_class: 'NB-tryfeed-banner-icon',
                emoji_class: 'NB-tryfeed-banner-icon NB-feed-emoji',
                colored_class: 'NB-tryfeed-banner-icon NB-feed-icon-colored'
            });

            var $banner = $.make('div', { className: 'NB-tryfeed-follow-banner' }, [
                $icon || $.make('div', { className: 'NB-tryfeed-banner-icon' }),
                $.make('div', { className: 'NB-tryfeed-banner-content' }, [
                    $.make('div', { className: 'NB-tryfeed-banner-text' }, feed ? feed.get('feed_title') || feed.get('username') : gettext('Follow')),
                    $.make('div', { className: 'NB-tryfeed-banner-subtext' }, gettext('Follow to see their shared stories'))
                ]),
                $.make('div', { className: 'NB-tryfeed-banner-button NB-tryfeed-banner-button-green' }, gettext('Follow'))
            ]).css({ 'opacity': 0 });

            $banner.on('click', function (e) {
                e.preventDefault();
                self.follow_user_in_tryfeed(feed_id);
            });

            $('#story_titles').find('.NB-story-titles').before($banner);
            $banner.animate({ 'opacity': 1 }, { 'duration': 600 });
        },

        show_tryout_signup_button: function () {
            if ($('.NB-tryfeed-signup-banner').length) return;

            var self = this;
            var $banner = $.make('div', { className: 'NB-tryfeed-signup-banner' }, [
                $.make('div', { className: 'NB-tryfeed-banner-logo' }),
                $.make('div', { className: 'NB-tryfeed-banner-content' }, [
                    $.make('div', { className: 'NB-tryfeed-banner-text' }, gettext('This is just the demo.')),
                    $.make('div', { className: 'NB-tryfeed-banner-subtext' }, gettext('Sign up to read your own feeds.'))
                ]),
                $.make('div', { className: 'NB-tryfeed-banner-button NB-tryfeed-banner-button-gold' }, gettext('Sign up'))
            ]).css({ 'opacity': 0 });

            $banner.on('click', function (e) {
                e.preventDefault();
                self.show_splash_page();
                if (NEWSBLUR.welcome) {
                    NEWSBLUR.welcome.show_signin_form();
                }
            });

            $('#story_titles').find('.NB-story-titles').before($banner);
            $banner.animate({ 'opacity': 1 }, { 'duration': 600 });
        },

        hide_tryout_signup_button: function () {
            $('.NB-tryfeed-signup-banner').remove();
        },

        check_search_indexing: function (data) {
            if (!data || !data.user_search || !NEWSBLUR.reader.flags.search || !NEWSBLUR.app.active_search) return;

            var user_search = (typeof data.user_search === 'string') ? JSON.parse(data.user_search) : data.user_search;
            if (user_search.subscriptions_indexing && !user_search.subscriptions_indexed) {
                var indexed = NEWSBLUR.assets.feeds.search_indexed();
                var total = NEWSBLUR.assets.feeds.length;
                var progress = total ? Math.ceil(indexed / total * 100) : 0;
                NEWSBLUR.app.active_search.show_search_indexing_banner(progress);
            }
        },

        add_recommended_feed: function (feed_id) {
            feed_id = feed_id || this.active_feed;
            var feed_address = this.model.get_feed(feed_id).get('feed_address');

            this.open_add_feed_modal({ url: feed_address });
        },

        follow_user_in_tryfeed: function (feed_id) {
            var self = this;
            var socialsub = this.model.get_feed(feed_id);
            this.model.follow_user(socialsub.get('user_id'), function (data) {
                NEWSBLUR.app.feed_list.make_social_feeds();
                self.open_social_stories(feed_id);
            });
        },

        approve_feed_in_moderation_queue: function (feed_id) {
            var self = this;
            var $module = $('.NB-module-recommended.NB-recommended-unmoderated');
            $module.addClass('NB-loading');
            var date = $('.NB-recommended-moderation-date').val();

            this.model.approve_feed_in_moderation_queue(feed_id, date, function (resp) {
                if (!resp) return;
                $module.removeClass('NB-loading');
                $module.replaceWith(resp);
                self.load_javascript_elements_on_page();
            });
        },

        decline_feed_in_moderation_queue: function (feed_id) {
            var self = this;
            var $module = $('.NB-module-recommended.NB-recommended-unmoderated');
            $module.addClass('NB-loading');

            this.model.decline_feed_in_moderation_queue(feed_id, function (resp) {
                if (!resp) return;
                $module.removeClass('NB-loading');
                $module.replaceWith(resp);
                self.load_javascript_elements_on_page();
            });
        },

        load_recommended_feed: function (direction, refresh, unmoderated) {
            var self = this;
            var $module = unmoderated ?
                $('.NB-module-recommended.NB-recommended-unmoderated') :
                $('.NB-module-recommended:not(.NB-recommended-unmoderated)');

            if (!refresh) {
                $module.addClass('NB-loading');
            }
            direction = direction || 0;

            this.model.load_recommended_feed(this.counts['recommended_feed_page'] + direction,
                !!refresh, unmoderated, function (resp) {
                    $module.removeClass('NB-loading');
                    if (!resp) return;
                    $module.replaceWith(resp);
                    self.counts['recommended_feed_page'] += direction;
                    self.load_javascript_elements_on_page();
                }, function () {
                    $module.removeClass('NB-loading');
                });
        },

        // ====================
        // = Dashboard Graphs =
        // ====================

        setup_dashboard_graphs: function () {
            // Reload dashboard graphs every 30 min in debug, 1 min for staff, 10 minutes otherwise.
            var reload_interval = NEWSBLUR.Globals.debug ? 30 * 60 * 1000 : NEWSBLUR.Globals.is_staff ? 60 * 1000 : 10 * 60 * 1000;

            clearInterval(this.locks.load_dashboard_graphs);
            this.locks.load_dashboard_graphs = setInterval(_.bind(function () {
                this.load_dashboard_graphs();
            }, this), reload_interval * (Math.random() * (1.25 - 0.75) + 0.75));
        },

        load_dashboard_graphs: function () {
            var self = this;
            var $module = $('.NB-module-site-stats');
            $module.addClass('NB-loading');

            this.model.load_dashboard_graphs(function (resp) {
                $module.removeClass('NB-loading');
                if (!resp) return;
                $module.replaceWith(resp);
                self.load_javascript_elements_on_page();
            }, function () {
                $module.removeClass('NB-loading');
            });
        },

        setup_feedback_table: function () {
            // Reload feedback every 30 min in debug, 30 sec for staff, 10 minutes otherwise.
            var reload_interval = NEWSBLUR.Globals.debug ? 30 * 60 * 1000 : NEWSBLUR.Globals.is_staff ? 0.5 * 60 * 1000 : 10 * 60 * 1000;

            clearInterval(this.locks.load_feedback_table);
            this.locks.load_feedback_table = setInterval(_.bind(function () {
                this.load_feedback_table();
                this.load_feature_page(0);
            }, this), reload_interval * (Math.random() * (1.25 - 0.75) + 0.75));
        },

        load_feedback_table: function () {
            var self = this;
            var $module = $('.NB-feedback-table');
            $module.addClass('NB-loading');

            this.model.load_feedback_table(function (resp) {
                $module.removeClass('NB-loading');
                if (!resp) return;
                $module.replaceWith(resp);
                self.load_javascript_elements_on_page();
            }, function () {
                $module.removeClass('NB-loading');
            });
        },

        // ===================
        // = Unfetched Feeds =
        // ===================

        setup_unfetched_feed_check: function () {
            clearInterval(this.locks.unfetched_feed_check);
            this.locks.unfetched_feed_check = setInterval(_.bind(function () {
                var unfetched_feeds = NEWSBLUR.assets.unfetched_feeds();
                if (unfetched_feeds.length) {
                    this.force_instafetch_stories(unfetched_feeds[0].id);
                }
            }, this), 60 * 1 * 1000);
        },

        setup_read_time_tracker: function () {
            // Initialize the read time tracker
            if (NEWSBLUR.ReadTimeTracker) {
                NEWSBLUR.ReadTimeTracker.bind_activity_events();
            }
        },

        // ==========
        // = Events =
        // ==========

        cleanup_before_unload: function () {
            // Clean up voice recordings when page is about to unload (refresh, navigate away, etc.)
            // This ensures microphone is released even if user refreshes the page

            // Clean up Ask AI menu recorder
            var $menu = $('.NB-menu-ask-ai-container');
            var menu_recorder = $menu.data('voice_recorder');
            if (menu_recorder) {
                menu_recorder.cleanup();
            }

            // Clean up all Ask AI pane recorders
            $('.NB-story-ask-ai-pane, .NB-story-ask-ai-inline').each(function () {
                var view = $(this).data('view');
                if (view && view.voice_recorder) {
                    view.voice_recorder.cleanup();
                }
            });
        },

        handle_clicks: function (elem, e) {
            var self = this;
            var stopPropagation = false;

            // NEWSBLUR.log(['click', e, e.button]);            

            $.targetIs(e, { tagSelector: '.NB-feeds-list-retry' }, function ($t, $p) {
                NEWSBLUR.app.feed_list.retry();
            });

            // = Taskbar ======================================================

            $.targetIs(e, { tagSelector: '.NB-task-add' }, function ($t, $p) {
                e.preventDefault();
                self.open_add_feed_modal();
            });
            $.targetIs(e, { tagSelector: '.NB-task-manage' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.show_manage_menu('site', $t);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-account-settings' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.show_manage_menu('site', $t, { inverse: true });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-modal-title' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var $item = $(".NB-icon", $t);
                    if ($item.length) {
                        self.show_manage_menu('site', $item, { inverse: true, right: true, body: true, hide_style_controls: true });
                    }
                }
            });
            $.targetIs(e, { tagSelector: '.NB-story-titles-expand-sidebar' }, function ($t, $p) {
                e.preventDefault();
                self.open_sidebar();
            });

            // = Context Menu ================================================

            $.targetIs(e, { tagSelector: '.NB-menu-manage-open-input' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                self.flags['showing_confirm_input_on_manage_menu'] = true;
                $t.select().blur(function () {
                    self.flags['showing_confirm_input_on_manage_menu'] = false;
                });
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-train' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                    self.open_feed_intelligence_modal(1, feed_id, false);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-train' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                    var story_id = $t.parents('.NB-menu-manage').data('story_id');
                    self.open_story_trainer(story_id, feed_id);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-relevance' }, function ($t, $p) {
                e.preventDefault();
                var story = NEWSBLUR.assets.get_story($t.closest('.NB-menu-manage').data('story_id'));
                if (story) self.press_relevance(story.get('story_hash'), parseInt($t.attr('data-value'), 10));
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-why' }, function ($t, $p) {
                e.preventDefault();
                var $menu = $t.closest('.NB-menu-manage');
                self.open_relevance_why($menu.data('story_id'), $menu.data('$story'));
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-recommend' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                self.open_recommend_modal(feed_id);
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-mark-read-newer' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled') && !self.is_non_markable_view()) {
                    var story_id = $t.closest('.NB-menu-manage').data('story_id');
                    var story = NEWSBLUR.assets.get_story(story_id);
                    var timestamp = story.get('story_timestamp');

                    var ask_options = { $container: self.feedbar_mark_read_container() };
                    if (self.flags.river_view && !self.flags.social_view) {
                        self.mark_folder_as_read(self.active_folder, timestamp, 'newer', ask_options);
                    } else {
                        self.mark_feed_as_read(self.active_feed, timestamp, 'newer', ask_options);
                    }
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-mark-read-older' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled') && !self.is_non_markable_view()) {
                    var story_id = $t.closest('.NB-menu-manage').data('story_id');
                    var story = NEWSBLUR.assets.get_story(story_id);
                    var timestamp = story.get('story_timestamp');

                    var ask_options = { $container: self.feedbar_mark_read_container() };
                    if (self.flags.river_view && !self.flags.social_view) {
                        self.mark_folder_as_read(self.active_folder, timestamp, 'older', ask_options);
                    } else {
                        self.mark_feed_as_read(self.active_feed, timestamp, 'older', ask_options);
                    }
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-trainer' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_trainer_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-relevance' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_relevance_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-features' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_features_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-intro' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_intro_modal({ page_number: 1 });
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-stats' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                    NEWSBLUR.log(['statistics feed_id', feed_id]);
                    self.open_feed_statistics_modal(feed_id);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-settings' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                    // Check if this is a starred tag
                    if (_.isString(feed_id) && (feed_id == 'starred-highlights' || _.string.startsWith(feed_id, 'starred:'))) {
                        self.open_tag_settings_modal(feed_id);
                    } else {
                        self.open_feed_exception_modal(feed_id);
                    }
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-notifications' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                    self.open_notifications_modal(feed_id);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-folder-settings' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var folder_title = $t.parents('.NB-menu-manage').data('folder_name');
                    var $folder = $t.parents('.NB-menu-manage').data('$folder');
                    var team_place = $t.parents('.NB-menu-manage').data('team_place');
                    var settings_options = { folder_title: folder_title, $folder: $folder };
                    // reader.js: on a team, the menu knows whether this row is a team folder, even one named like a
                    // folder of the person's own (reader_feed_exception.js team_folder).
                    if (team_place) settings_options.team_folder = team_place.folder || null;

                    self.open_feed_exception_modal(folder_title, settings_options);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-reload' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                    self.force_instafetch_stories(feed_id);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-delete' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                if ($t.hasClass('NB-menu-manage-feed-delete-cancel') ||
                    $t.hasClass('NB-menu-manage-folder-delete-cancel')) {
                    self.hide_confirm_delete_menu_item();
                } else if ($t.hasClass('NB-menu-manage-feed-delete') ||
                    $t.hasClass('NB-menu-manage-folder-delete')) {
                    self.show_confirm_delete_menu_item();
                } else if ($t.hasClass('NB-menu-manage-socialfeed-delete-cancel')) {
                    self.hide_confirm_unfollow_menu_item();
                } else if ($t.hasClass('NB-menu-manage-socialfeed-delete')) {
                    self.show_confirm_unfollow_menu_item();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-delete-confirm' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                var $feed = $t.parents('.NB-menu-manage').data('$feed');
                self.manage_menu_delete_feed(feed_id, $feed);
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-delete-search' }, function ($t, $p) {
                e.preventDefault();
                var search_model_id = $t.parents('.NB-menu-manage').data('feed_id');
                var $feed = $t.parents('.NB-menu-manage').data('$feed');
                self.manage_menu_delete_search(search_model_id, $feed);
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-socialfeed-delete-confirm' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                var $feed = $t.parents('.NB-menu-manage').data('$feed');
                self.manage_menu_unfollow_feed(feed_id, $feed);
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-folder-delete-confirm' }, function ($t, $p) {
                e.preventDefault();
                var folder_name = $t.parents('.NB-menu-manage').data('folder_name');
                var $folder = $t.parents('.NB-menu-manage').data('$folder');
                self.manage_menu_delete_folder(folder_name, $folder);
            });
            // reader.js: make_folder_picker_row. A folder's name moves the feed there, its check
            // circle adds or removes it as an extra folder, and its + adds a subfolder.
            $.targetIs(e, { tagSelector: '.NB-folder-option', childOf: '.NB-menu-manage' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                var $target = $(e.target);
                if ($target.closest('.NB-icon-add').length) {
                    self.show_add_folder_in_menu($t);
                } else if ($target.closest('.NB-folder-option-check').length) {
                    self.toggle_folder_picker_folder($t.data('folder'));
                } else {
                    self.choose_folder_picker_folder($t.data('folder'));
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-move' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                // The Save button sits inside this row and has its own handler below.
                if ($(e.target).closest('.NB-menu-manage-move-save').length) return;

                var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                var $feed = $t.parents('.NB-menu-manage').data('$feed');

                var folder_name = $t.parents('.NB-menu-manage').data('folder_name');
                var $folder = $t.parents('.NB-menu-manage').data('$folder');

                if ($t.hasClass('NB-menu-manage-feed-move-cancel') ||
                    $t.hasClass('NB-menu-manage-folder-move-cancel')) {
                    self.hide_confirm_move_menu_item();
                } else {
                    self.show_confirm_move_menu_item(feed_id || folder_name, $feed || $folder);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-add-folder-save' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();

                self.add_folder_to_folder();
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-move-save' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                self.save_folder_picker();
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-move-confirm' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-folder-move-confirm' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-controls' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-mute' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                if ($t.hasClass('NB-menu-manage-feed-mute-cancel')) {
                    self.hide_confirm_mute_menu_item();
                } else {
                    self.show_confirm_mute_menu_item();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-mute-slider-save' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                var $slider = $t.closest('.NB-mute-slider-container').find('.NB-mute-slider');
                var index = parseInt($slider.val(), 10);
                var days = NEWSBLUR.utils.mute_slider_to_days(index);
                var feed_id = $t.closest('.NB-menu-manage').data('feed_id');
                self.manage_menu_mute_feed(feed_id, false, days);
            });
            $.targetIs(e, { tagSelector: '.NB-mute-forever-save' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                var feed_id = $t.closest('.NB-menu-manage').data('feed_id');
                self.manage_menu_mute_feed(feed_id, false, null);
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-unmute' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                self.manage_menu_mute_feed($t.parents('.NB-menu-manage').data('feed_id'), true);
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-rename' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                if ($t.hasClass('NB-menu-manage-feed-rename-cancel') ||
                    $t.hasClass('NB-menu-manage-folder-rename-cancel')) {
                    self.hide_confirm_rename_menu_item();
                } else {
                    self.show_confirm_rename_menu_item();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-folder-rename-save' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                var folder_name = $t.parents('.NB-menu-manage').data('folder_name');
                var $folder = $t.parents('.NB-menu-manage').data('$folder');
                self.manage_menu_rename_folder(folder_name, $folder);
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-rename-save' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                var $feed = $t.parents('.NB-menu-manage').data('$feed');
                self.manage_menu_rename_feed(feed_id, $feed);
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-rename-confirm' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-folder-rename-confirm' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-share' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
                var story_id = $t.parents('.NB-menu-manage').data('story_id');
                if ($t.hasClass('NB-menu-manage-story-share-cancel')) {
                    self.hide_confirm_story_share_menu_item(story_id);
                } else {
                    self.show_confirm_story_share_menu_item(story_id);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-share-confirm' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();
            });
            $.targetIs(e, { tagSelector: '.NB-team-menu-send' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.parents('.NB-menu-manage').data('story_id');
                var story = NEWSBLUR.assets.get_story(story_id);
                self.hide_manage_menu();
                if (story && NEWSBLUR.Views.TeamSendPickerView) {
                    NEWSBLUR.Views.TeamSendPickerView.open_modal(story, 'send');
                }
            });
            $.targetIs(e, { tagSelector: '.NB-team-menu-assign' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.parents('.NB-menu-manage').data('story_id');
                var story = NEWSBLUR.assets.get_story(story_id);
                self.hide_manage_menu();
                if (story && NEWSBLUR.Views.TeamSendPickerView) {
                    NEWSBLUR.Views.TeamSendPickerView.open_modal(story, 'assign');
                }
            });
            $.targetIs(e, { tagSelector: '.NB-team-menu-claim' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.parents('.NB-menu-manage').data('story_id');
                var story = NEWSBLUR.assets.get_story(story_id);
                self.hide_manage_menu();
                if (!story) return;
                var ts = story.get('team_story') || {};
                var me = NEWSBLUR.Globals.user_id;
                var endpoint = ts.claimed_by == me ? 'release' : 'claim';
                var params = { story_hash: story.get('story_hash') };
                if (endpoint === 'claim' && ts.claimed_by && ts.claimed_by != me) params.take = 1;
                NEWSBLUR.assets.team_story_action(endpoint, params, function (res) {
                    if (res && res.code > 0) {
                        var merged = _.extend({}, res.team_story || {});
                        if (!merged.comment_thread && ts.comment_thread) {
                            merged.comment_thread = ts.comment_thread;
                            if (ts.comment_thread_more) merged.comment_thread_more = true;
                        }
                        story.set('team_story', _.isEmpty(merged) ? null : merged);
                    }
                });
            });
            $.targetIs(e, { tagSelector: '.NB-team-menu-board-add' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.parents('.NB-menu-manage').data('story_id');
                var story = NEWSBLUR.assets.get_story(story_id);
                self.hide_manage_menu();
                if (!story) return;
                NEWSBLUR.assets.team_board_action('add', {
                    story_hash: story.get('story_hash'),
                    user_tags: story.get('user_tags') || [],
                    user_notes: story.get('user_notes') || ''
                });
            });
            // reader.js: a mark from the feed list that reaches teammates asks beside the row it came from.
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-mark-read' }, function ($t, $p) {
                e.preventDefault();
                var $menu = $t.parents('.NB-menu-manage');
                var feed_id = $menu.data('feed_id');
                self.mark_feed_as_read(feed_id, null, null, { anchor: $menu.data('$feed') });
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-folder-mark-read' }, function ($t, $p) {
                e.preventDefault();
                var $folder = $t.parents('.NB-menu-manage').data('$folder');
                var folder_view = NEWSBLUR.assets.folders.get_view($folder) ||
                    self.active_folder.folder_view;
                self.mark_folder_as_read(folder_view.model, null, null, { anchor: $folder });
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-folder-subscribe' }, function ($t, $p) {
                e.preventDefault();
                var folder_name = $t.parents('.NB-menu-manage').data('folder_name');
                var $folder = $t.parents('.NB-menu-manage').data('$folder');
                var team_place = $t.parents('.NB-menu-manage').data('team_place');
                self.open_add_feed_modal({ folder_title: folder_name, team_folder: team_place && team_place.folder });
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-folder-subfolder' }, function ($t, $p) {
                e.preventDefault();
                var folder_name = $t.parents('.NB-menu-manage').data('folder_name');
                var $folder = $t.parents('.NB-menu-manage').data('$folder');
                var team_place = $t.parents('.NB-menu-manage').data('team_place');
                self.open_add_feed_modal({
                    folder_title: folder_name,
                    init_folder: true,
                    team_folder: team_place && team_place.folder
                });
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-team-folder-settings, .NB-team-menu-managed' }, function ($t, $p) {
                e.preventDefault();
                var team_place = $t.parents('.NB-menu-manage').data('team_place');
                self.open_team_folder_settings(team_place && team_place.folder && team_place.folder.id);
            });
            $.targetIs(e, { tagSelector: '.NB-team-menu-notifications' }, function ($t, $p) {
                e.preventDefault();
                var $menu = $t.parents('.NB-menu-manage');
                var type = $menu.hasClass('NB-menu-manage-folder') ? 'folder' : 'feed';
                self.open_team_notifications(type, $menu.data('feed_id'), $menu.data('team_place'));
            });
            $.targetIs(e, { tagSelector: '.NB-team-menu-move' }, function ($t, $p) {
                e.preventDefault();
                var $menu = $t.parents('.NB-menu-manage');
                var type = $menu.hasClass('NB-menu-manage-folder') ? 'folder' : 'feed';
                self.open_move_to_team_modal(type, $menu.data('feed_id'), $menu.data('team_place'));
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-team-callout' }, function ($t, $p) {
                e.preventDefault();
                self.hide_manage_menu();
                self.open_premium_upgrade_modal({ plan: 'teams' });
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-open' }, function ($t, $p) {
                e.preventDefault();
                if (!self.flags['showing_confirm_input_on_manage_menu']) {
                    var story_id = $t.closest('.NB-menu-manage-story').data('story_id');
                    var story = self.model.get_story(story_id);
                    story.open_story_in_new_tab(true);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-star' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.closest('.NB-menu-manage-story').data('story_id');
                var story = NEWSBLUR.assets.get_story(story_id);
                story.toggle_starred();
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-listen' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.closest('.NB-menu-manage-story').data('story_id');
                self.toggle_listen(NEWSBLUR.assets.get_story(story_id));
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-listen-queue' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.closest('.NB-menu-manage-story').data('story_id');
                if (NEWSBLUR.app.media_player) {
                    NEWSBLUR.app.media_player.toggle_listen_queue(NEWSBLUR.assets.get_story(story_id));
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feed-exception' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                self.open_feed_exception_modal(feed_id);
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-site-mark-read' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_mark_read_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-social-profile' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.parents('.NB-menu-manage').data('feed_id');
                $.modal.close(function () {
                    self.open_social_profile_modal(feed_id);
                });
            });

            $.targetIs(e, { tagSelector: '.NB-menu-manage-keyboard' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_keyboard_shortcuts_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-goodies' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_goodies_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-faq' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_faq_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-statistics' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_feed_statistics_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-notifications' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_notifications_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-newsletters' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_newsletters_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-referrals' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_referrals_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-import' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        NEWSBLUR.reader.open_intro_modal({
                            'page_number': 2,
                            'force_import': true
                        });
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-friends' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_friends_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-profile-editor' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_profile_editor_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-preferences' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_preferences_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-team' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_team_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-mobile-layout' }, function ($t, $p) {
                e.preventDefault();
                var mode = $t.attr('data-mode') || 'auto';
                $.modal.close(function () {
                    if (NEWSBLUR.app.mobile) {
                        NEWSBLUR.app.mobile.set_mobile_layout_mode(mode);
                    }
                });
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-theme' }, function ($t, $p) {
                e.preventDefault();
            });
            $.targetIs(e, { tagSelector: '.NB-options-theme-light' }, function ($t, $p) {
                e.preventDefault();
                self.switch_theme('light');
            });
            $.targetIs(e, { tagSelector: '.NB-options-theme-sepia' }, function ($t, $p) {
                e.preventDefault();
                self.switch_theme('sepia');
            });
            $.targetIs(e, { tagSelector: '.NB-options-theme-gray' }, function ($t, $p) {
                e.preventDefault();
                self.switch_theme('gray');
            });
            $.targetIs(e, { tagSelector: '.NB-options-theme-dark' }, function ($t, $p) {
                e.preventDefault();
                self.switch_theme('dark');
            });
            $.targetIs(e, { tagSelector: '.NB-options-theme-auto' }, function ($t, $p) {
                e.preventDefault();
                self.switch_theme('auto');
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-logout' }, function ($t, $p) {
                e.preventDefault();
                e.stopPropagation();

                if (!$t.hasClass('NB-disabled')) {
                    self.logout();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-account' }, function ($t, $p) {
                e.preventDefault();

                if (!$t.hasClass('NB-disabled') && !$($t.prevObject).hasClass('NB-menu-manage-logout')) {
                    $.modal.close(function () {
                        self.open_account_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-feedchooser' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_feedchooser_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-organizer' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_organizer_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-menu-manage-premium' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    $.modal.close(function () {
                        self.open_premium_upgrade_modal();
                    });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-account-upgrade' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.open_premium_upgrade_modal();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-account-train' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.open_trainer_modal();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-friends-button' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.open_friends_modal();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-launch-tutorial' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.open_features_modal();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-launch-intro' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.open_intro_modal({ page_number: 2 });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-premium-button' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    // reader.js: The "Reason to upgrade" module button carries the
                    // feature slug for its rotating reason, so the upgrade modal
                    // highlights the matching archive tier line.
                    self.open_premium_upgrade_modal({ highlight_feature: $t.data('highlight-feature') });
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-trial-offer-button' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.start_premium_trial();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-trial-button' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.open_premium_upgrade_modal();
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-gettingstarted-hide' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    self.check_hide_getting_started(true);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-trial-hide' }, function ($t, $p) {
                e.preventDefault();
                self.hide_trial_module();
            });

            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-unread' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.closest('.NB-menu-manage').data('story_id');
                var story = self.model.get_story(story_id);
                NEWSBLUR.assets.stories.mark_unread(story);
            });

            $.targetIs(e, { tagSelector: '.NB-menu-manage-story-read' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.closest('.NB-menu-manage').data('story_id');
                var story = self.model.get_story(story_id);
                NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
            });

            // reader.js: the taskbar view buttons are a choice made by hand, so the story pane slides to it.
            $.targetIs(e, { tagSelector: '.task_view_page:not(.NB-task-return)' }, function ($t, $p) {
                e.preventDefault();
                self.switch_taskbar_view('page', { slide: true });
            });
            $.targetIs(e, { tagSelector: '.task_view_feed' }, function ($t, $p) {
                e.preventDefault();
                self.switch_taskbar_view('feed', { slide: true });
            });
            $.targetIs(e, { tagSelector: '.task_view_story' }, function ($t, $p) {
                e.preventDefault();
                self.switch_taskbar_view('story', { slide: true });
            });
            $.targetIs(e, { tagSelector: '.task_view_text' }, function ($t, $p) {
                e.preventDefault();
                self.switch_taskbar_view('text', { slide: true });
            });
            $.targetIs(e, { tagSelector: '.NB-task-return' }, function ($t, $p) {
                e.preventDefault();
                NEWSBLUR.app.original_tab_view.load_feed_iframe();
            });
            $.targetIs(e, { tagSelector: '.NB-taskbar-button.NB-task-story-next-unread' }, function ($t, $p) {
                e.preventDefault();
                self.open_next_unread_story_across_feeds();
            });
            $.targetIs(e, { tagSelector: '.NB-taskbar-button.NB-task-story-next' }, function ($t, $p) {
                e.preventDefault();
                self.show_next_story(1);
            });
            $.targetIs(e, { tagSelector: '.NB-taskbar-button.NB-task-story-previous' }, function ($t, $p) {
                e.preventDefault();
                self.show_next_story(-1);
            });
            $.targetIs(e, { tagSelector: '.NB-taskbar-options' }, function ($t, $p) {
                e.preventDefault();
                self.open_story_options_popover();
            });
            $.targetIs(e, { tagSelector: '.NB-intelligence-slider-control' }, function ($t, $p) {
                e.preventDefault();
                var unread_value;
                if ($t.hasClass('NB-intelligence-slider-red')) {
                    unread_value = -1;
                } else if ($t.hasClass('NB-intelligence-slider-yellow')) {
                    unread_value = 0;
                } else if ($t.hasClass('NB-intelligence-slider-green')) {
                    unread_value = 1;
                } else if ($t.hasClass('NB-intelligence-slider-blue')) {
                    unread_value = 2;
                }

                self.slide_intelligence_slider(unread_value);
            });

            // =====================
            // = Recommended Feeds =
            // =====================

            $.targetIs(e, { tagSelector: '.NB-recommended-statistics' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.closest('.NB-recommended').data('feed-id');
                $('.NB-module-recommended').addClass('NB-loading');
                self.model.load_canonical_feed(feed_id, function () {
                    $('.NB-module-recommended').removeClass('NB-loading');
                    self.open_feed_statistics_modal(feed_id);
                });
            });

            $.targetIs(e, { tagSelector: '.NB-recommended-intelligence' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.closest('.NB-recommended').data('feed-id');
                $('.NB-module-recommended').addClass('NB-loading');
                self.model.load_canonical_feed(feed_id, function () {
                    $('.NB-module-recommended').removeClass('NB-loading');
                    self.open_feed_intelligence_modal(1, feed_id);
                });
            });

            $.targetIs(e, { tagSelector: '.NB-recommended-try' }, function ($t, $p) {
                e.preventDefault();
                var $recommended_feeds = $('.NB-module-recommended');
                var feed_id = $t.closest('.NB-recommended').data('feed-id');
                self.open_feed(feed_id, {
                    'feed': new NEWSBLUR.Models.Feed({
                        'feed_title': $('.NB-recommended-title', $recommended_feeds).text(),
                        'favicon_url': $('.NB-recommended-favicon', $recommended_feeds).attr('src'),
                        'temp': true
                    })
                });
            });

            $.targetIs(e, { tagSelector: '.NB-recommended-add' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.closest('.NB-recommended').data('feed-id');
                $('.NB-module-recommended').addClass('NB-loading');
                self.model.load_canonical_feed(feed_id, function () {
                    $('.NB-module-recommended').removeClass('NB-loading');
                    self.add_recommended_feed(feed_id);
                });
            });

            $.targetIs(e, { tagSelector: '.NB-recommended-decline' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.closest('.NB-recommended').data('feed-id');
                self.decline_feed_in_moderation_queue(feed_id);
            });

            $.targetIs(e, { tagSelector: '.NB-recommended-approve' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.closest('.NB-recommended').data('feed-id');
                self.approve_feed_in_moderation_queue(feed_id);
            });

            $.targetIs(e, { tagSelector: '.NB-module-recommended .NB-module-next-page' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var unmoderated = $t.closest('.NB-module-recommended').hasClass('NB-recommended-unmoderated');
                    self.load_recommended_feed(1, false, unmoderated);
                }
            });

            $.targetIs(e, { tagSelector: '.NB-module-recommended .NB-module-previous-page' }, function ($t, $p) {
                e.preventDefault();
                if (!$t.hasClass('NB-disabled')) {
                    var unmoderated = $t.closest('.NB-module-recommended').hasClass('NB-recommended-unmoderated');
                    self.load_recommended_feed(-1, false, unmoderated);
                }
            });

            $.targetIs(e, { tagSelector: '.NB-tryfeed-subscribe-banner' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = self.active_feed;
                self.add_recommended_feed(feed_id);
            });
            $.targetIs(e, { tagSelector: '.NB-tryfeed-follow-banner' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = self.active_feed;
                self.follow_user_in_tryfeed(feed_id);
            });
            $.targetIs(e, { tagSelector: '.NB-tryfeed-signup-banner' }, function ($t, $p) {
                e.preventDefault();
                self.show_splash_page();
                if (NEWSBLUR.welcome) {
                    NEWSBLUR.welcome.show_signin_form();
                }
            });

            // = Interactions Module ==========================================

            $.targetIs(e, { tagSelector: '.NB-interaction-follow, .NB-activity-follow' }, function ($t, $p) {
                e.preventDefault();
                var user_id = $t.data('userId');
                var username = $t.closest('.NB-interaction').find('.NB-interaction-username').text();

                self.close_interactions_popover();
                self.model.add_user_profiles([{ user_id: user_id, username: username }]);
                self.open_social_profile_modal(user_id);
            });
            $.targetIs(e, { tagSelector: '.NB-interaction-comment_reply, .NB-interaction-reply_reply, .NB-interaction-story_reshare, .NB-interaction-comment_like, .NB-activity-comment_reply, .NB-activity-comment_like, .NB-activity-sharedstory' }, function ($t, $p) {
                e.preventDefault();
                var $interaction = $t.closest('.NB-interaction');
                var feed_id = $interaction.data('feedId');
                var story_id = $interaction.data('contentId');
                var user_id = $interaction.data('userId');
                var username = $interaction.data('username');

                self.close_interactions_popover();
                self.close_social_profile();
                if (self.model.get_feed(feed_id)) {
                    self.open_social_stories(feed_id, { 'story_id': story_id });
                } else {
                    var comment_user_matches = feed_id.match(/social:(\d+)/, '$1');
                    if (comment_user_matches) user_id = parseInt(comment_user_matches[1], 10);
                    var socialsub = self.model.add_social_feed({
                        id: feed_id,
                        user_id: user_id,
                        username: username
                    });
                    self.load_social_feed_in_tryfeed_view(socialsub, { 'story_id': story_id });
                }
            });

            // = Activities Module ==========================================

            $.targetIs(e, { tagSelector: '.NB-activity-star' }, function ($t, $p) {
                e.preventDefault();
                var story_id = $t.closest('.NB-interaction').data('contentId');

                self.close_interactions_popover();
                self.close_social_profile();
                self.open_starred_stories({ 'story_id': story_id });
            });
            $.targetIs(e, { tagSelector: '.NB-activity-feedsub' }, function ($t, $p) {
                e.preventDefault();
                var feed_id = $t.closest('.NB-interaction').data('feedId');

                self.close_interactions_popover();
                self.close_social_profile();
                self.open_feed(feed_id);
            });
            $.targetIs(e, { tagSelector: '.NB-activity-opml_import' }, function ($t, $p) {
                e.preventDefault();
                self.close_interactions_popover();
                self.close_social_profile();

                NEWSBLUR.reader.open_intro_modal({
                    'page_number': 2,
                    'force_import': true
                });
            });
            $.targetIs(e, { tagSelector: '.NB-activity-opml_export' }, function ($t, $p) {
                e.preventDefault();
                self.close_interactions_popover();
                self.close_social_profile();

                self.open_account_modal();
            });

            // = One-offs =====================================================

            var clicked = false;
            $.targetIs(e, { tagSelector: '#mouse-indicator' }, function ($t, $p) {
                e.preventDefault();
                self.lock_mouse_indicator();
            });
            $.targetIs(e, { tagSelector: '.NB-load-user-profile img' }, function ($t, $p) {
                e.preventDefault();
                self.open_social_profile_modal();
            });
            $.targetIs(e, { tagSelector: '.NB-progress-close' }, function ($t, $p) {
                e.preventDefault();
                self.hide_unfetched_feed_progress(true);
            });
            $.targetIs(e, { tagSelector: 'a', childOf: '.NB-module-features' }, function ($t, $p) {
                var href = $t.attr('href');
                if (href && href.indexOf('blog.newsblur.com') !== -1) {
                    e.preventDefault();
                    self.open_story_by_permalink(href);
                }
            });
            $.targetIs(e, { tagSelector: '.NB-module-next-page', childOf: '.NB-module-features' }, function ($t, $p) {
                e.preventDefault();
                self.load_feature_page(1);
            });
            $.targetIs(e, { tagSelector: '.NB-module-previous-page', childOf: '.NB-module-features' }, function ($t, $p) {
                e.preventDefault();
                self.load_feature_page(-1);
            });
            $.targetIs(e, { tagSelector: '.NB-module-next-page', childOf: '.NB-module-howitworks' }, function ($t, $p) {
                e.preventDefault();
                var page = $('.NB-howitworks-page.NB-active').prevAll('.NB-howitworks-page').length;
                self.load_howitworks_page(page + 1);
            });
            $.targetIs(e, { tagSelector: '.NB-module-previous-page', childOf: '.NB-module-howitworks' }, function ($t, $p) {
                e.preventDefault();
                var page = $('.NB-howitworks-page.NB-active').prevAll('.NB-howitworks-page').length;
                self.load_howitworks_page(page - 1);
            });
            $.targetIs(e, { tagSelector: '.NB-module-page-indicator', childOf: '.NB-module-howitworks' }, function ($t, $p) {
                e.preventDefault();
                var page = $t.prevAll('.NB-module-page-indicator').length;
                self.load_howitworks_page(page);
            });
            $.targetIs(e, { tagSelector: '.NB-splash-meta-about' }, function ($t, $p) {
                e.preventDefault();
                NEWSBLUR.about = new NEWSBLUR.About();
            });
            $.targetIs(e, { tagSelector: '.NB-splash-meta-faq' }, function ($t, $p) {
                e.preventDefault();
                NEWSBLUR.faq = new NEWSBLUR.Faq();
            });

        },

        handle_keyup: function (elem, e) {
            var self = this;

        },

        copy_text_to_clipboard: function (text) {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(text).catch(function () {});
                return;
            }
            var $temp = $('<textarea>').val(text).css({
                position: 'fixed',
                left: '-9999px',
                top: '0'
            }).appendTo('body');
            $temp[0].select();
            try { document.execCommand('copy'); } catch (err) {}
            $temp.remove();
        },

        open_adjacent_folder: function (direction) {
            var $feed_list = this.$s.$feed_list.add(this.$s.$social_feeds);
            var $folders = $('li.folder:visible:not(.NB-empty)', $feed_list);
            if (!$folders.length) return;

            var $current = $('.folder.NB-selected', $feed_list);
            var next_index;
            if (!$current.length) {
                next_index = direction < 0 ? $folders.length - 1 : 0;
            } else {
                var current_index = 0;
                $folders.each(function (i) {
                    if (this === $current[0]) {
                        current_index = i;
                        return false;
                    }
                });
                next_index = ((current_index + direction) % $folders.length + $folders.length) % $folders.length;
            }

            var $next_folder = $folders.eq(next_index);
            if (!$next_folder.length) return;
            var folder_view = NEWSBLUR.assets.folders.get_view($next_folder);
            this.open_river_stories($next_folder, folder_view && folder_view.model);
        },

        toggle_sort_order: function () {
            if (!this.active_feed || this.active_feed === 'river:global') return;
            var current_order = NEWSBLUR.assets.view_setting(this.active_feed, 'order');
            var next_order = current_order === 'oldest' ? 'newest' : 'oldest';
            var changed = NEWSBLUR.assets.view_setting(this.active_feed, { 'order': next_order });
            if (!changed) return;
            this.reload_feed({ 'order': next_order });
            if (NEWSBLUR.KeyboardShortcuts) {
                NEWSBLUR.KeyboardShortcuts.show_action_toast(
                    next_order === 'oldest' ? gettext('Order: Oldest first') : gettext('Order: Newest first')
                );
            }
        },

        switch_layout_with_feedback: function (layout) {
            var labels = {
                'split': gettext('Layout: Split'),
                'full': gettext('Layout: Full'),
                'list': gettext('Layout: List'),
                'grid': gettext('Layout: Grid'),
                'magazine': gettext('Layout: Magazine')
            };
            this.switch_story_layout(layout);
            if (NEWSBLUR.KeyboardShortcuts && labels[layout]) {
                NEWSBLUR.KeyboardShortcuts.show_action_toast(labels[layout]);
            }
        },

        cycle_story_layout: function () {
            var layouts = ['split', 'full', 'list', 'grid', 'magazine'];
            var current = NEWSBLUR.assets.view_setting(this.active_feed, 'layout') || this.story_layout || 'split';
            var idx = layouts.indexOf(current);
            var next = layouts[(idx + 1) % layouts.length];
            this.switch_layout_with_feedback(next);
        },

        cycle_color_theme: function () {
            var themes = ['light', 'sepia', 'gray', 'dark'];
            var labels = {
                'light': gettext('Theme: Light'),
                'sepia': gettext('Theme: Sepia'),
                'gray': gettext('Theme: Gray'),
                'dark': gettext('Theme: Dark')
            };
            var current = NEWSBLUR.assets.theme();
            var idx = themes.indexOf(current);
            var next = themes[(idx + 1) % themes.length];
            this.switch_theme(next);
            if (NEWSBLUR.KeyboardShortcuts && labels[next]) {
                NEWSBLUR.KeyboardShortcuts.show_action_toast(labels[next]);
            }
        },

        handle_keystrokes: function () {
            var self = this;

            // reader.js: keep NEWSBLUR.hotkeys modifier state active for mouse click handlers
            // (story_title_view.js, story_detail_view.js) while dispatching all shortcuts
            // through NEWSBLUR.KeyboardShortcuts (common/keyboard_shortcuts.js).
            NEWSBLUR.hotkeys.initialize();

            var handlers = {
                open_keyboard_shortcuts: function () {
                    self.open_keyboard_shortcuts_modal();
                },
                next_story: function (e, matched_spec) {
                    if (matched_spec === 'down' && NEWSBLUR.assets.preference('keyboard_verticalarrows') == 'scroll') {
                        var amount = NEWSBLUR.assets.preference('arrow_scroll_spacing');
                        self.scroll_in_story(amount, 1);
                    } else {
                        self.show_next_story(1);
                    }
                },
                previous_story: function (e, matched_spec) {
                    if (matched_spec === 'up' && NEWSBLUR.assets.preference('keyboard_verticalarrows') == 'scroll') {
                        var amount = NEWSBLUR.assets.preference('arrow_scroll_spacing');
                        self.scroll_in_story(amount, -1);
                    } else {
                        self.show_next_story(-1);
                    }
                },
                next_unread_story: function () {
                    self.open_next_unread_story_across_feeds();
                },
                previous_visited_story: function () {
                    self.show_previous_story();
                },
                oldest_unread_story: function () {
                    self.show_last_unread_story();
                },
                page_down: function () {
                    var amount = NEWSBLUR.assets.preference('space_scroll_spacing');
                    self.page_in_story(amount, 1);
                },
                page_up: function () {
                    var amount = NEWSBLUR.assets.preference('space_scroll_spacing');
                    self.page_in_story(amount, -1);
                },
                scroll_story_down: function () {
                    var amount = NEWSBLUR.assets.preference('arrow_scroll_spacing') || 100;
                    self.scroll_in_story(amount * 2, 1);
                },
                scroll_story_up: function () {
                    var amount = NEWSBLUR.assets.preference('arrow_scroll_spacing') || 100;
                    self.scroll_in_story(amount * 2, -1);
                },
                first_story: function () {
                    var visible = NEWSBLUR.assets.stories.visible();
                    if (visible.length) {
                        visible[0].set('selected', true);
                    }
                },
                last_story: function () {
                    var visible = NEWSBLUR.assets.stories.visible();
                    if (visible.length) {
                        visible[visible.length - 1].set('selected', true);
                    }
                },

                toggle_read: function () {
                    self.mark_active_story_read();
                },
                mark_above_read: function () {
                    if (!NEWSBLUR.reader.active_story || self.is_non_markable_view()) return;
                    var story = NEWSBLUR.assets.get_story(NEWSBLUR.reader.active_story);
                    if (!story) return;
                    var timestamp = story.get('story_timestamp');
                    var direction = 'newer';
                    var order = NEWSBLUR.assets.view_setting(self.active_feed, 'order');
                    if (order == 'oldest') direction = 'older';

                    var ask_options = { $container: self.feedbar_mark_read_container() };
                    if (self.flags.river_view && !self.flags.social_view) {
                        self.mark_folder_as_read(self.active_folder, timestamp, direction, ask_options);
                    } else {
                        self.mark_feed_as_read(self.active_feed, timestamp, direction, ask_options);
                    }
                },
                mark_below_read: function () {
                    if (!NEWSBLUR.reader.active_story || self.is_non_markable_view()) return;
                    var story = NEWSBLUR.assets.get_story(NEWSBLUR.reader.active_story);
                    if (!story) return;
                    var timestamp = story.get('story_timestamp');
                    var direction = 'older';
                    var order = NEWSBLUR.assets.view_setting(self.active_feed, 'order');
                    if (order == 'oldest') direction = 'newer';

                    var ask_options = { $container: self.feedbar_mark_read_container() };
                    if (self.flags.river_view && !self.flags.social_view) {
                        self.mark_folder_as_read(self.active_folder, timestamp, direction, ask_options);
                    } else {
                        self.mark_feed_as_read(self.active_feed, timestamp, direction, ask_options);
                    }
                },
                toggle_save: function () {
                    if (self.active_story) {
                        var story = NEWSBLUR.assets.get_story(self.active_story.id);
                        if (story) story.toggle_starred();
                    }
                },
                relevance_more: function () {
                    if (self.active_story) self.press_relevance(self.active_story.get('story_hash'), 1);
                },
                relevance_less: function () {
                    if (self.active_story) self.press_relevance(self.active_story.get('story_hash'), -1);
                },
                open_story_new_tab: function () {
                    var story_id = self.active_story;
                    if (!story_id) return;
                    var story = self.model.get_story(story_id);
                    if (story) story.open_story_in_new_tab(true);
                },
                open_story_new_window: function () {
                    var story_id = self.active_story;
                    if (!story_id) return;
                    var story = self.model.get_story(story_id);
                    if (story) story.open_story_in_new_tab();
                },
                open_story_view: function () {
                    // reader.js: opening or closing Story view by hand slides the pane.
                    if (self.flags['feed_view_showing_story_view']) {
                        self.switch_to_correct_view({ slide: true });
                    } else {
                        NEWSBLUR.app.story_tab_view.prepare_story(null, true, { slide: true });
                        NEWSBLUR.app.story_tab_view.open_story();
                    }
                },
                open_text_view_temp: function () {
                    if (_.contains(['list', 'grid', 'magazine'],
                        NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                        if (!self.active_story) NEWSBLUR.reader.show_next_story(1);
                        if (self.active_story && self.active_story.story_title_view) {
                            self.active_story.story_title_view.render_inline_story_detail(true);
                        }
                    } else if (self.flags['temporary_story_view']) {
                        self.switch_to_correct_view({ slide: true });
                    } else {
                        NEWSBLUR.app.text_tab_view.fetch_and_render(null, true, { slide: true });
                    }
                },
                toggle_collapse_story: function () {
                    var story = NEWSBLUR.reader.active_story;
                    if (story && story.get('selected')) {
                        story.set('selected', false);
                    } else if (story && !story.get('selected')) {
                        story.set('selected', true);
                    }
                },
                expand_story: function () {
                    if (NEWSBLUR.reader.active_story && NEWSBLUR.reader.active_story.story_view) {
                        NEWSBLUR.reader.active_story.story_view.expand_story();
                    }
                },
                share_story: function (e) {
                    if (self.active_story) {
                        var view = 'feed';
                        if (_.contains(['split', 'full'],
                            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')) &&
                            _.contains(['page', 'story'], self.story_view)) {
                            view = 'title';
                        }
                        self.active_story.open_share_dialog(e, view);
                    }
                },
                email_story: function () {
                    var story = self.active_story;
                    if (!story) return;
                    self.send_story_to_email(story);
                },
                copy_story_url: function () {
                    if (!self.active_story) return;
                    var story = self.model.get_story(self.active_story);
                    if (!story || !story.get('story_permalink')) return;
                    self.copy_text_to_clipboard(story.get('story_permalink'));
                    NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
                    NEWSBLUR.KeyboardShortcuts.show_action_toast(gettext('Copied story link'), { style: 'success' });
                },
                copy_story_text: function () {
                    if (!self.active_story) return;
                    var story = self.model.get_story(self.active_story);
                    if (!story) return;
                    var content_html = story.get('story_content') || '';
                    var plain = $('<div>').html(content_html).text();
                    var full_text = (story.get('story_title') || '') + '\n\n' +
                        (story.get('story_permalink') || '') + '\n\n' + plain;
                    self.copy_text_to_clipboard(full_text);
                    NEWSBLUR.assets.stories.mark_read(story, { skip_delay: true });
                    NEWSBLUR.KeyboardShortcuts.show_action_toast(gettext('Copied story text'), { style: 'success' });
                },
                print_story: function () {
                    if (!self.active_story) return;
                    self.send_story_to_print(self.active_story);
                },
                scroll_to_comments: function () {
                    if (!self.active_story) return;
                    NEWSBLUR.app.story_list.scroll_to_selected_story(self.active_story, {
                        scroll_to_comments: true,
                        scroll_offset: -50
                    });
                },
                open_story_trainer: function () {
                    self.open_story_trainer();
                },
                ask_ai: function () {
                    self.open_ask_ai_menu();
                },
                listen_story: function () {
                    self.toggle_listen();
                },

                next_feed: function () {
                    self.show_next_feed(1);
                },
                previous_feed: function () {
                    self.show_next_feed(-1);
                },
                next_folder: function () {
                    self.open_adjacent_folder(1);
                },
                previous_folder: function () {
                    self.open_adjacent_folder(-1);
                },

                mark_all_read: function () {
                    self.maybe_mark_all_as_read();
                },
                mark_read_by_date: function () {
                    self.open_mark_read_modal();
                },
                reload_feed: function () {
                    if (self.active_feed) {
                        self.reload_feed();
                    }
                },
                force_instafetch: function () {
                    if (self.active_feed) {
                        self.force_instafetch_stories();
                    }
                },
                open_feed_trainer: function () {
                    self.open_feed_intelligence_modal(1);
                },
                search_feed: function () {
                    if (NEWSBLUR.app.story_titles_header && NEWSBLUR.app.story_titles_header.search_view) {
                        NEWSBLUR.app.story_titles_header.search_view.focus();
                    }
                },
                toggle_read_filter: function () {
                    self.toggle_read_filter();
                },
                toggle_sort_order: function () {
                    self.toggle_sort_order();
                },
                intelligence_up: function () {
                    self.move_intelligence_slider(1);
                },
                intelligence_down: function () {
                    self.move_intelligence_slider(-1);
                },
                open_feed_settings: function () {
                    if (!self.active_feed) return;
                    if (_.isString(self.active_feed) && self.active_feed.indexOf('river:') === 0) {
                        var folder_title = self.active_feed.replace('river:', '');
                        if (folder_title && !_.contains(['global', 'blurblogs', 'infrequent'], folder_title)) {
                            self.open_feed_exception_modal(folder_title, { folder_title: folder_title });
                        }
                    } else if (!_.isString(self.active_feed)) {
                        self.open_feed_exception_modal(self.active_feed);
                    }
                },
                open_feed_statistics: function () {
                    if (self.active_feed && !_.isString(self.active_feed)) {
                        self.open_feed_statistics_modal(self.active_feed);
                    }
                },
                open_feed_notifications: function () {
                    var feed_id = (self.active_feed && !_.isString(self.active_feed)) ? self.active_feed : null;
                    self.open_notifications_modal(feed_id);
                },

                prev_view: function (e, matched_spec) {
                    if (matched_spec === 'left' && NEWSBLUR.assets.preference('keyboard_horizontalarrows') == 'site') {
                        self.show_next_feed(-1);
                    } else if (matched_spec === 'left') {
                        // reader.js: view tabs are mirrored in RTL, so left arrow moves forward there.
                        self.switch_taskbar_view_direction(NEWSBLUR.utils.is_rtl() ? 1 : -1);
                    } else {
                        self.switch_taskbar_view_direction(-1);
                    }
                },
                next_view: function (e, matched_spec) {
                    if (matched_spec === 'right' && NEWSBLUR.assets.preference('keyboard_horizontalarrows') == 'site') {
                        self.show_next_feed(1);
                    } else if (matched_spec === 'right') {
                        self.switch_taskbar_view_direction(NEWSBLUR.utils.is_rtl() ? -1 : 1);
                    } else {
                        self.switch_taskbar_view_direction(1);
                    }
                },
                view_original: function () {
                    self.switch_taskbar_view('page', { slide: true });
                },
                view_feed: function () {
                    self.switch_taskbar_view('feed', { slide: true });
                },
                view_text: function () {
                    self.switch_taskbar_view('text', { slide: true });
                },
                view_story: function () {
                    self.switch_taskbar_view('story', { slide: true });
                },

                toggle_sidebar: function () {
                    self.toggle_sidebar();
                },
                toggle_fullscreen: function () {
                    self.toggle_sidebar();
                    self.toggle_story_titles_pane(true);
                },
                cycle_layout: function () {
                    self.cycle_story_layout();
                },
                layout_full: function () {
                    self.switch_layout_with_feedback('full');
                },
                layout_split: function () {
                    self.switch_layout_with_feedback('split');
                },
                layout_list: function () {
                    self.switch_layout_with_feedback('list');
                },
                layout_grid: function () {
                    self.switch_layout_with_feedback('grid');
                },
                layout_magazine: function () {
                    self.switch_layout_with_feedback('magazine');
                },
                cycle_theme: function () {
                    self.cycle_color_theme();
                },

                open_dashboard: function (e, matched_spec) {
                    if (matched_spec === 'esc') {
                        if (NEWSBLUR.assets.preference('keyboard-ignore-esc')) return;

                        // Check if any Ask AI view is recording and cancel it.
                        var $ask_ai_views = $('.NB-story-ask-ai-inline, .NB-story-ask-ai-pane');
                        var recording_cancelled = false;
                        $ask_ai_views.each(function () {
                            var view = $(this).data('view');
                            if (view && view.is_recording && view.is_recording()) {
                                view.cancel_recording();
                                recording_cancelled = true;
                                return false;
                            }
                        });
                        if (recording_cancelled) {
                            e.preventDefault();
                            return;
                        }

                        // reader.js: Esc closes the top thing first: the feed bar's mark read question answers it
                        // itself (show_mark_read_confirm), and the notice after a team mark as read closes.
                        if (self._mark_read_confirm_active) return;
                        if (self.team_mark_notice && !_.keys($.modal.impl.d).length && !NEWSBLUR.ReaderPopover.is_open()) {
                            e.preventDefault();
                            self.dismiss_team_mark_notice();
                            return;
                        }

                        if (!_.keys($.modal.impl.d).length &&
                            !NEWSBLUR.ReaderPopover.is_open() &&
                            !self.flags['feed_list_showing_manage_menu']) {
                            e.preventDefault();
                            self.show_splash_page();
                        }
                        return;
                    }
                    self.show_splash_page();
                },
                open_everything: function () {
                    self.open_river_stories();
                },
                open_daily_briefing: function () {
                    self.open_daily_briefing();
                },
                open_saved_stories: function () {
                    self.open_starred_stories();
                },
                open_read_stories: function () {
                    self.open_read_stories();
                },
                open_shared_stories: function () {
                    self.open_river_blurblogs_stories();
                },
                open_global_shared: function () {
                    self.open_river_blurblogs_stories({ global: true });
                },
                open_infrequent_stories: function () {
                    self.open_river_stories(null, null, {
                        infrequent: NEWSBLUR.assets.preference('infrequent_stories_per_month')
                    });
                },
                open_trending: function () {
                    self.open_trending_stories();
                },
                open_archive: function () {
                    self.open_archive();
                },

                quick_search_site: function () {
                    if (NEWSBLUR.app.feed_selector) {
                        NEWSBLUR.app.feed_selector.toggle();
                    }
                },
                add_site: function () {
                    self.open_add_feed_modal();
                },
                open_preferences: function () {
                    self.open_preferences_modal();
                },
                open_organizer: function () {
                    self.open_organizer_modal();
                }
            };

            NEWSBLUR.KeyboardShortcuts.attach(this, handlers);
        }

    });

})(jQuery);
