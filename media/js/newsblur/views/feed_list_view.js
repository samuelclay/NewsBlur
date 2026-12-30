NEWSBLUR.Views.FeedList = Backbone.View.extend({

    tagName: 'ul',

    className: 'folder NB-feedlist',

    options: {
        sorting: "alphabetical"
    },

    initialize: function () {
        this.$s = NEWSBLUR.reader.$s;

        if (!this.$el.length) return;
        if (this.options.feed_chooser) {
            this.$el.addClass('NB-feedchooser');
            this.$el.addClass('unread_view_positive');
            if (this.options.organizer) {
                this.$el.attr('id', 'NB-organizer-feeds');
            } else {
                this.$el.attr('id', 'NB-feedchooser-feeds');
            }
            return;
        }

        $('.NB-callout-ftux .NB-callout-text').text(gettext('Loading feeds...'));
        this.$s.$feed_link_loader.css({ 'display': 'block' });
        NEWSBLUR.motion.enter(this.$s.$feed_link_loader[0], 0, 10);
        this.$s.$feed_link_error.css({ 'display': 'none' });
        NEWSBLUR.assets.feeds.bind('reset', _.bind(function (options) {
            this.make_feeds(options);

            // TODO: Refactor this to load after both feeds and social feeds load.
            this.load_router();
            this.show_read_stories_header();
            this.update_dashboard_count();
            this.scroll_to_selected();
        }, this));
        NEWSBLUR.assets.social_feeds.bind('reset', _.bind(function () {
            this.make_social_feeds();
        }, this));
        NEWSBLUR.assets.starred_feeds.bind('reset', _.bind(function (models, options) {
            this.make_starred_tags(options);
        }, this));
        NEWSBLUR.assets.searches_feeds.bind('reset', _.bind(function (models, options) {
            this.make_saved_searches(options);
        }, this));
        NEWSBLUR.assets.social_feeds.bind('change:selected', this.scroll_to_selected, this);
        NEWSBLUR.assets.feeds.bind('change:selected', this.scroll_to_selected, this);
        NEWSBLUR.assets.starred_feeds.bind('change:selected', this.scroll_to_selected, this);
        NEWSBLUR.assets.searches_feeds.bind('change:selected', this.scroll_to_selected, this);
        if (!NEWSBLUR.assets.folders.size()) {
            NEWSBLUR.assets.load_feeds(null, _.bind(this.handle_error, this), { from_cache: true });
        }
        NEWSBLUR.assets.feeds.bind('add', this.update_dashboard_count, this);
        NEWSBLUR.assets.feeds.bind('remove', this.update_dashboard_count, this);

        $('.NB-feeds-header-river-global .NB-feeds-header-icon').attr('src', $.favicon('river:global'));
        $('.NB-feeds-header-river-blurblogs .NB-feeds-header-icon').attr('src', $.favicon('river:blurblogs'));
        $('.NB-feeds-header-river-infrequent .NB-feeds-header-icon').attr('src', $.favicon('river:infrequent'));
        $('.NB-feeds-header-river-sites .NB-feeds-header-icon').attr('src', $.favicon('river:'));
        $('.NB-feeds-header-read .NB-feeds-header-icon').attr('src', $.favicon('read'));
        $('.NB-feeds-header-searches .NB-feeds-header-icon').attr('src', $.favicon('searches'));
        $('.NB-feeds-header-starred .NB-feeds-header-icon').attr('src', $.favicon('starred'));
        $('.NB-feeds-header-archive .NB-feeds-header-icon').attr('src', $.favicon('archive'));
        $('.NB-feeds-header-river-well-read .NB-feeds-header-icon').attr('src', $.favicon('trending:well_read'));
        $('.NB-feeds-header-river-long-reads .NB-feeds-header-icon').attr('src', $.favicon('trending:long_reads'));
        $('.NB-feeds-header-river-good-reads .NB-feeds-header-icon').attr('src', $.favicon('trending:good_reads'));
        $('.NB-feeds-header-river-timeless-reads .NB-feeds-header-icon').attr('src', $.favicon('trending:timeless_reads'));
    },

    make_feeds: function (options) {
        options = options || {};
        var self = this;
        var folders = options.folders || NEWSBLUR.assets.folders;
        var feeds = NEWSBLUR.assets.feeds;

        this.$el.empty();
        // feed_list_view.js: keep #story_taskbar display:block (matching jquery.layout.js) so
        // .NB-taskbar-flex keeps full width when feeds reset after a cached boot, and leave it
        // untouched when rendering modal feed_chooser/feed_selector lists.
        if (!this.options.feed_chooser && !options.feed_selector) {
            this.$s.$story_taskbar.css({ 'display': 'block' });
        }
        this.folder_view = new NEWSBLUR.Views.Folder({
            collection: folders,
            root: true,
            hierarchy: this.options.hierarchy,
            feed_chooser: this.options.feed_chooser,
            organizer: this.options.organizer
        }).render();
        this.$el.stop(true).css({ 'display': 'block', 'opacity': 1 });
        this.$el.addClass("NB-sort-" + this.options.sorting);
        this.$el.html(this.folder_view.el);
        this.watch_feed_rows();
        // this.count_collapsed_unread_stories();

        this.$s.$feed_link_error.css({ 'display': 'none' });
        NEWSBLUR.motion.depart(this.$s.$feed_link_loader[0]);
        this.$s.$feed_link_loader.hide();

        if (!this.options.feed_chooser && !options.feed_selector) {
            if (NEWSBLUR.Globals.is_authenticated &&
                NEWSBLUR.assets.flags['has_chosen_feeds']) {
                _.delay(function () {
                    if (!NEWSBLUR.reader.flags['refresh_inline_feed_delay']) return;
                    NEWSBLUR.reader.start_count_unreads_after_import();
                }, 1000);
                NEWSBLUR.reader.flags['refresh_inline_feed_delay'] = true;
                NEWSBLUR.reader.force_feeds_refresh(function () {
                    NEWSBLUR.reader.flags['refresh_inline_feed_delay'] = false;
                    NEWSBLUR.reader.finish_count_unreads_after_import();
                }, true, null, function () {
                    NEWSBLUR.reader.flags['refresh_inline_feed_delay'] = false;
                    NEWSBLUR.reader.finish_count_unreads_after_import({ error: true });
                });
            }

            $('.NB-task-add').removeClass('NB-disabled');
            $('.NB-task-drag').removeClass('NB-disabled');
            if (folders.length) {
                $('.NB-task-manage').removeClass('NB-disabled');
                $('.NB-callout-ftux').fadeOut(500);
                // this.load_sortable_feeds();
                _.delay(_.bind(NEWSBLUR.reader.update_starred_count, NEWSBLUR.reader), 250);
                NEWSBLUR.reader.check_hide_getting_started();

                $('.NB-feeds-header-river-sites-container').css({
                    'display': 'block',
                    'opacity': 0
                }).animate({ 'opacity': 1 }, { 'duration': 700 });
                NEWSBLUR.app.sidebar.update_toggle_all_folders_icon();
            }

            if (NEWSBLUR.reader.flags['showing_feed_in_tryfeed_view'] ||
                NEWSBLUR.reader.flags['showing_social_feed_in_tryfeed_view']) {
                NEWSBLUR.reader.hide_tryfeed_view();
                NEWSBLUR.reader.force_feed_refresh();
            }

            this.toggle_filter_feeds();

            // feed_list_view.js: a list redrawn after its cached draw (common/assetmodel.js
            // load_feeds) already had its page load dialog.
            var refreshed_from_cache = NEWSBLUR.assets.flags['feed_list_refreshed_from_cache'];
            _.defer(_.bind(function () {
                if (!refreshed_from_cache) NEWSBLUR.reader.open_dialog_after_feeds_loaded();
                // feed_list_view.js: this browser is reported as a notification device once a page, with the
                // sites' Web channels known (reader_web_push.js start).
                if (NEWSBLUR.web_push) NEWSBLUR.web_push.start();
                // feed_list_view.js: someone on a team whom a team rule sends Browser to is offered this browser's
                // notifications at the top of the list (views/team_notify_browser_card_view.js).
                if (NEWSBLUR.web_push && NEWSBLUR.assets.team_root()) {
                    NEWSBLUR.Views.TeamNotifyBrowserCardView.offer($('.NB-feedlists'), NEWSBLUR.assets.feeds.map(function (feed) {
                        return feed.attributes;
                    }), window);
                }
                if (NEWSBLUR.assets.team_root() && NEWSBLUR.reader.start_team_reading) {
                    NEWSBLUR.reader.start_team_reading();
                }
                NEWSBLUR.reader.toggle_focus_in_slider();
                this.scroll_to_selected();
                if (NEWSBLUR.reader.socket) {
                    NEWSBLUR.reader.send_socket_active_feeds();
                } else {
                    var force_socket = NEWSBLUR.Globals.is_admin;
                    NEWSBLUR.reader.setup_socket_realtime_unread_counts(force_socket);
                }
            }, this));
        }

        return this;
    },

    watch_feed_rows: function () {
        // feed_list_view.js shares identity across count refreshes, skips scroll fade-in, and resets on filter switches.
        var rows = this.$('.feed:not(.NB-empty), .folder_title').toArray().map(function (el) {
            return { el: el, model: { id: el.getAttribute('data-id') || 'folder:' + $(el).find('.folder_title_text').text() } };
        });
        var unread_view = NEWSBLUR.assets.preference('unread_view');
        var scope = 'feeds:all';
        if (this.options.feed_chooser) {
            scope = 'feeds';
        } else if (unread_view >= 2) {
            scope = 'feeds:saved';
        } else if (unread_view > 0) {
            scope = 'feeds:focus';
        } else if (!(unread_view < 0) && NEWSBLUR.assets.preference('hide_read_feeds')) {
            scope = 'feeds:unread';
        }
        NEWSBLUR.motion.watch(this, rows, this.$s.$feed_lists[0], scope, {
            continue_cascade: true,
            animate_on_scroll: false
        });
    },

    handle_error: function (model, resp, options) {
        console.log(['Error loading feeds', model, resp, options]);

        this.$s.$feed_link_error.css({ 'display': 'block' });
        NEWSBLUR.motion.enter(this.$s.$feed_link_error[0], 0, 10);
        NEWSBLUR.motion.depart(this.$s.$feed_link_loader[0]);
        this.$s.$feed_link_loader.css({ 'display': 'none' });
    },

    retry: function () {
        if (!NEWSBLUR.assets.folders.size()) {
            this.$s.$feed_link_loader.css({ 'display': 'block' });
            NEWSBLUR.motion.enter(this.$s.$feed_link_loader[0], 0, 10);
            NEWSBLUR.motion.depart(this.$s.$feed_link_error[0]);
            this.$s.$feed_link_error.css({ 'display': 'none' });

            NEWSBLUR.assets.load_feeds(null, _.bind(this.handle_error, this));
        }
    },

    toggle_filter_feeds: function () {
        if (NEWSBLUR.assets.preference('show_global_shared_stories')) {
            $('.NB-feeds-header-river-global-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': 700 });
        } else {
            $('.NB-feeds-header-river-global-container').css({
                'display': 'none',
                'opacity': 0
            });
        }

        if (NEWSBLUR.assets.preference('show_infrequent_site_stories') && NEWSBLUR.assets.folders.length) {
            $('.NB-feeds-header-river-infrequent-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': 700 });
        } else {
            $('.NB-feeds-header-river-infrequent-container').css({
                'display': 'none',
                'opacity': 0
            });
        }

        var show_briefing = NEWSBLUR.assets.folders.length && NEWSBLUR.assets.preference('briefing_enabled');

        if (show_briefing) {
            $('.NB-feeds-header-river-briefing-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': 700 });
        } else {
            $('.NB-feeds-header-river-briefing-container').css({
                'display': 'none',
                'opacity': 0
            });
        }

        // Show Archive folder for staff users only
        if (NEWSBLUR.Globals.is_staff) {
            $('.NB-feeds-header-archive-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': 700 });
        } else {
            $('.NB-feeds-header-archive-container').css({
                'display': 'none',
                'opacity': 0
            });
        }

        if (NEWSBLUR.assets.preference('show_widely_read_stories')) {
            $('.NB-feeds-header-river-well-read-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': 700 });
        } else {
            $('.NB-feeds-header-river-well-read-container').css({
                'display': 'none',
                'opacity': 0
            });
        }

        if (NEWSBLUR.assets.preference('show_long_reads')) {
            $('.NB-feeds-header-river-long-reads-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': 700 });
        } else {
            $('.NB-feeds-header-river-long-reads-container').css({
                'display': 'none',
                'opacity': 0
            });
        }

        if (NEWSBLUR.assets.preference('show_good_reads')) {
            $('.NB-feeds-header-river-good-reads-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': 700 });
        } else {
            $('.NB-feeds-header-river-good-reads-container').css({
                'display': 'none',
                'opacity': 0
            });
        }

        if (NEWSBLUR.Globals.is_staff && NEWSBLUR.assets.preference('show_timeless_reads')) {
            $('.NB-feeds-header-river-timeless-reads-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': 700 });
            this.make_timeless_themes();
        } else {
            $('.NB-feeds-header-river-timeless-reads-container').css({
                'display': 'none',
                'opacity': 0
            });
            $('.NB-timeless-folder').css({
                'display': 'none',
                'opacity': 0
            });
        }
    },

    make_timeless_themes: function (themes_data) {
        if (!NEWSBLUR.Globals.is_staff) return;
        var self = this;
        var render_rows = function (data) {
            if (!data) return;
            var $folder = $('.NB-timeless-folder');
            var $list = $('.NB-timeless-feeds', $folder);
            var themes = data.themes || [];
            var formats = data.formats || [];
            var active_theme = NEWSBLUR.reader.timeless_state && NEWSBLUR.reader.timeless_state.theme;
            var rows = [];

            if (formats.length) {
                _.each(formats, function (f) {
                    var selected = NEWSBLUR.reader.is_timeless_feed() && active_theme === f.slug;
                    var label = NEWSBLUR.reader._timeless_theme_name(f.slug) || f.name;
                    rows.push($.make('li', {
                        className: 'NB-timeless-theme-row NB-timeless-format-row' + (selected ? ' NB-selected' : ''),
                        'data-slug': f.slug,
                        'data-name': label,
                        role: 'link'
                    }, [
                        $.make('span', { className: 'NB-timeless-theme-pill', 'data-slug': f.slug, 'aria-hidden': 'true' }, [
                            $.make('span', { className: 'NB-timeless-theme-glyph' })
                        ]),
                        $.make('span', { className: 'NB-timeless-theme-name' }, label),
                        f.count ? $.make('span', { className: 'NB-timeless-theme-count' }, Inflector.commas(f.count)) : null
                    ]));
                });
                if (themes.length) {
                    rows.push($.make('li', { className: 'NB-timeless-format-divider', 'aria-hidden': 'true' }));
                }
            }

            _.each(themes, function (t) {
                var selected = NEWSBLUR.reader.is_timeless_feed() && active_theme === t.slug;
                var label = NEWSBLUR.reader._timeless_theme_name(t.slug) || t.name;
                rows.push($.make('li', {
                    className: 'NB-timeless-theme-row' + (selected ? ' NB-selected' : ''),
                    'data-slug': t.slug,
                    'data-name': label,
                    role: 'link'
                }, [
                    $.make('span', { className: 'NB-timeless-theme-pill', 'data-slug': t.slug, 'aria-hidden': 'true' }, [
                        $.make('span', { className: 'NB-timeless-theme-glyph' })
                    ]),
                    $.make('span', { className: 'NB-timeless-theme-name' }, label),
                    t.count ? $.make('span', { className: 'NB-timeless-theme-count' }, Inflector.commas(t.count)) : null
                ]));
            });

            var had_selected_row = !!$list.find('.NB-timeless-theme-row.NB-selected').length;
            $list.empty().append(rows);
            var collapsed = NEWSBLUR.app.sidebar.check_timeless_collapsed({ skip_animation: true });
            if (!collapsed && NEWSBLUR.Globals.is_staff && NEWSBLUR.assets.preference('show_timeless_reads')) {
                $folder.css({ 'display': 'block', 'opacity': 1 });
            }
            // feed_list_view.js: scroll to the active Timeless theme row on initial async render
            // without hijacking scroll on later pagination re-renders.
            if (NEWSBLUR.reader.is_timeless_feed && NEWSBLUR.reader.is_timeless_feed() &&
                !had_selected_row &&
                $list.find('.NB-timeless-theme-row.NB-selected').length) {
                self.scroll_to_show_selected_folder();
            }
        };

        if (themes_data) {
            render_rows(themes_data);
        } else if (NEWSBLUR.assets.timeless_themes_data) {
            render_rows(NEWSBLUR.assets.timeless_themes_data);
        } else if (!this._loading_timeless_themes) {
            this._loading_timeless_themes = true;
            NEWSBLUR.assets.fetch_timeless_themes(function (data) {
                self._loading_timeless_themes = false;
                render_rows(data);
            }, function () {
                self._loading_timeless_themes = false;
            });
        }
    },

    make_social_feeds: function () {
        var $social_feeds = $('.NB-socialfeeds', this.$s.$social_feeds);
        var profile = NEWSBLUR.assets.user_profile;
        var $feeds = NEWSBLUR.assets.social_feeds.map(function (feed) {
            var feed_view = new NEWSBLUR.Views.FeedTitleView({
                model: feed,
                type: 'feed',
                depth: 0
            }).render();
            feed.views.push(feed_view);
            return feed_view.el;
        });

        $social_feeds.empty().css({
            'display': 'block',
            'opacity': 0
        });
        $social_feeds.html($feeds);
        if (NEWSBLUR.assets.social_feeds.length) {
            $('.NB-feeds-header-river-blurblogs-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': 700 });
        }

        var collapsed = NEWSBLUR.app.sidebar.check_river_blurblog_collapsed({ skip_animation: true });
        $social_feeds.animate({ 'opacity': 1 }, { 'duration': collapsed ? 0 : 700 });

        // if (this.socket) {
        //     this.send_socket_active_feeds();
        // }

        $('.NB-module-stats-count-shared-stories .NB-module-stats-count-number').text(profile.get('shared_stories_count'));
        $('.NB-module-stats-count-followers .NB-module-stats-count-number').text(profile.get('follower_count'));
        $('.NB-module-stats-count-following .NB-module-stats-count-number').text(profile.get('following_count'));
    },

    make_starred_tags: function (options) {
        options = options || {};
        var $starred_feeds = $('.NB-starred-feeds', this.$s.$starred_feeds);
        var $feeds = _.compact(NEWSBLUR.assets.starred_feeds.map(function (feed) {
            if (!feed.get('is_highlights') && (feed.get('tag') == "" || !feed.get('tag'))) return;
            var feed_view = new NEWSBLUR.Views.FeedTitleView({
                model: feed,
                type: 'feed',
                depth: 0,
                starred_tag: true
            }).render();
            feed.views.push(feed_view);
            return feed_view.el;
        }));

        $starred_feeds.empty().css({
            'display': 'block',
            'opacity': options.update ? 1 : 0
        });
        $starred_feeds.html($feeds);
        if (NEWSBLUR.assets.starred_feeds.length) {
            $('.NB-feeds-header-starred-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': options.update ? 0 : 700 });
        }

        var collapsed = NEWSBLUR.app.sidebar.check_starred_collapsed({ skip_animation: true });
        $starred_feeds.animate({ 'opacity': 1 }, { 'duration': (collapsed || options.update) ? 0 : 700 });
    },

    make_saved_searches: function (options) {
        options = options || {};
        var $searches_feeds = $('.NB-searches-feeds', this.$s.$searches_feeds);
        var $feeds = _.compact(NEWSBLUR.assets.searches_feeds.map(function (feed) {
            var feed_view = new NEWSBLUR.Views.FeedTitleView({
                model: feed,
                type: 'feed',
                depth: 0,
                saved_search: true
            }).render();
            feed.list_view = feed_view;
            return feed_view.el;
        }));

        $searches_feeds.empty().css({
            'display': 'block',
            'opacity': options.update ? 1 : 0
        });
        $searches_feeds.html($feeds);
        if (NEWSBLUR.assets.searches_feeds.length) {
            $('.NB-feeds-header-searches-container').css({
                'display': 'block',
                'opacity': 0
            }).animate({ 'opacity': 1 }, { 'duration': options.update ? 0 : 700 });
        }

        var collapsed = NEWSBLUR.app.sidebar.check_searches_collapsed({ skip_animation: true });
        $searches_feeds.animate({ 'opacity': 1 }, { 'duration': (collapsed || options.update) ? 0 : 700 });
    },

    load_router: function () {
        if (!NEWSBLUR.router) {
            NEWSBLUR.router = new NEWSBLUR.Router;
            var route_found = Backbone.history.start({ pushState: true });
            var next = this.load_url_next_param(route_found);
            if (!next && !route_found && NEWSBLUR.assets.preference("autoopen_folder")) {
                this.load_default_folder();
            }
        }
    },

    load_url_next_param: function (route_found) {
        var next = $.getQueryString('next') || $.getQueryString('test');
        if (next) console.log(['load_url_next_param', next, route_found]);
        if (next == 'optout') {
            NEWSBLUR.reader.open_account_modal({ 'animate_email': true });
        } else if (next == 'oauth-applications' || next == 'create-oauth-application') {
            NEWSBLUR.reader.flags.oauth_application_requested = true;
            NEWSBLUR.reader.open_account_modal({tab: 'oauth', create_oauth: next == 'create-oauth-application'});
        } else if (next == 'goodies') {
            NEWSBLUR.reader.open_goodies_modal();
        } else if (next == 'newsletters') {
            NEWSBLUR.reader.open_newsletters_modal();
        } else if (next == 'preferences') {
            NEWSBLUR.reader.open_preferences_modal();
        } else if (next == 'friends') {
            NEWSBLUR.reader.open_friends_modal();
        } else if (next == 'account') {
            NEWSBLUR.reader.open_account_modal();
        } else if (next == 'payments') {
            NEWSBLUR.reader.open_account_modal({ 'tab': 'premium' });
        } else if (next == 'ai_credits') {
            NEWSBLUR.reader.open_account_modal({ 'tab': 'aicredits' });
        } else if (next == 'opml') {
            NEWSBLUR.reader.open_intro_modal({ page_number: 2 });
        } else if (next == 'organizer') {
            NEWSBLUR.reader.open_organizer_modal();
        } else if (next == 'chooser' || next == 'feedchooser') {
            NEWSBLUR.reader.open_feedchooser_modal();
        } else if (next == 'premium' || next == 'renew') {
            // feed_list_view.js: plan=team, team_enterprise or teams lands on the upgrade dialog's "For teams" row
            // (reader_premium_upgrade.js show_team_row), where the team callouts lead.
            NEWSBLUR.reader.open_premium_upgrade_modal({ plan: $.getQueryString('plan') || undefined });
        } else if (next == 'password') {
            NEWSBLUR.reader.open_account_modal({ 'change_password': true });
        } else if (next == 'notifications') {
            _.delay(function () {
                NEWSBLUR.reader.open_notifications_modal(NEWSBLUR.assets.active_feed && NEWSBLUR.assets.active_feed.id);
            }, 200);
        } else if (next == 'briefing-notifications') {
            _.delay(function () {
                NEWSBLUR.BriefingPreferencesPopover.create({
                    anchor: $(".NB-briefing-preferences-icon"),
                    scroll_to: 'notifications'
                });
            }, 300);
        } else if (next == 'refer') {
            NEWSBLUR.reader.open_referrals_modal({ tab: 'refer' });
        } else if (next == 'gift') {
            NEWSBLUR.reader.open_referrals_modal({ tab: 'gift' });
        } else if (next == 'team' && !NEWSBLUR.Globals.is_authenticated) {
            // feed_list_view.js: signed out, the team dialog opens nothing and asks nothing. The log in and sign up
            // forms (templates/reader/welcome.xhtml) carry the address on, so signing in lands on the same tab
            // (common/team_channels.js team_next_after_login).
            $('form input[type="hidden"][name="next"]').val(NEWSBLUR.team_channels.team_next_after_login($.getQueryString('team_tab')));
        } else if (next == 'team') {
            // feed_list_view.js: where a team purchase ends up, and where the server sends one it refused, with
            // the reason in team_purchase (apps/profile/views.py _team_purchase_refused). team_tab opens a tab of
            // the team dialog (reader_team.js tabs), and team_folder one team folder's settings in its Folders tab.
            var team_folder = parseInt($.getQueryString('team_folder'), 10);
            var team_purchase = $.getQueryString('team_purchase');
            var team_tab = $.getQueryString('team_tab');
            // feed_list_view.js: back from "Add to Slack" (apps/team/views.py _slack_landing), slack says what came of
            // it, which the dialog acts on (reader_team.js take_slack_landing). The address loses it, so a reload
            // doesn't act on it again.
            var slack_landing = NEWSBLUR.team_channels.slack_landing(function (name) { return $.getQueryString(name); });
            if (slack_landing && window.history.replaceState) {
                window.history.replaceState({}, null, NEWSBLUR.team_channels.tidied_address(window.location.pathname, window.location.search, window.location.hash));
            }
            if (NEWSBLUR.team_plans.refusal_dialog(team_purchase) == 'upgrade') {
                // feed_list_view.js: a switch between the team plans sent back because the team's rates changed goes
                // back to the team row of the upgrade dialog, which reads the rates again and asks again
                // (reader_premium_upgrade.js take_team_purchase).
                NEWSBLUR.reader.open_premium_upgrade_modal({ plan: 'teams', team_purchase: team_purchase });
            } else {
                NEWSBLUR.reader.open_team_modal({
                    team_purchase: team_purchase,
                    tab: team_folder ? 'folders' : team_tab || undefined,
                    folder_id: team_folder || undefined,
                    slack_landing: slack_landing || undefined
                });
            }
        } else if (next == 'relevance') {
            // feed_list_view.js: "What relevance has learned" (reader_relevance.js). relevance_tab opens a tab
            // (interests, votes, taught or sites) and relevance_scope=team the team's profile, as team_tab opens a
            // tab of the team dialog. An account without relevance opens nothing (reader.js open_relevance_modal).
            NEWSBLUR.reader.open_relevance_modal({
                tab: $.getQueryString('relevance_tab') || undefined,
                scope: $.getQueryString('relevance_scope') || undefined
            });
        } else if (next == NEWSBLUR.team_join.NEXT) {
            // feed_list_view.js: an invite link (apps/team/models.py TeamInvite.join_url) opens the join screen. A
            // visitor who isn't signed in is on the welcome page, which keeps the invite until they are
            // (reader_team_join.js open_from_link).
            NEWSBLUR.ReaderTeamJoin.open_from_link($.getQueryString('team_invite'));
        } else if (next == 'team_joined') {
            NEWSBLUR.reader.show_team_joined();
        } else if (NEWSBLUR.Globals.is_authenticated) {
            // feed_list_view.js: an invite opened before logging in or signing up waits in the browser
            // (common/team_join.js remember_token) and opens here once, whichever way the visitor came back.
            NEWSBLUR.ReaderTeamJoin.open_saved();
        }

        var gift_redeemed = $.getQueryString('gift_redeemed');
        if (gift_redeemed) {
            NEWSBLUR.reader.open_account_modal({
                tab: 'premium',
                gift_redeemed: gift_redeemed,
                gift_duration: $.getQueryString('gift_duration'),
                gift_from: $.getQueryString('gift_from')
            });
        }

        var url = $.getQueryString('url') || $.getQueryString('add');
        if (url) {
            NEWSBLUR.reader.open_add_feed_modal({ url: url });

            // Only trim the ?add=url if authenticated, otherwise keep it
            if (!NEWSBLUR.Globals.is_authenticated) {
                route_found = true;
            }
        }

        // This removes the query string from the URL (unless ?test= is present).
        if (!route_found && window.history.replaceState && !$.getQueryString('test')) {
            // In case this needs to be found again: window.location.href = BACKBONE
            window.history.replaceState({}, null, '/');
        }

        return next;
    },

    load_default_folder: function () {
        var default_folder = NEWSBLUR.assets.preference('default_folder');

        if (!default_folder || default_folder == "" || default_folder == "river:") {
            NEWSBLUR.reader.open_river_stories();
        } else {
            var folder = NEWSBLUR.assets.get_folder(default_folder);
            if (folder) {
                NEWSBLUR.reader.open_river_stories(folder.folder_view.$el, folder);
            }
        }
    },

    update_dashboard_count: function () {
        var feed_count = _.unique(NEWSBLUR.assets.folders.feed_ids_in_folder()).length;
        $(".NB-module-stats-count-number-sites").html(Inflector.commas(feed_count));
    },

    // ===========
    // = Actions =
    // ===========

    scroll_to_show_selected_feed: function () {
        var $feed_lists = this.$s.$feed_lists;
        var model = NEWSBLUR.assets.feeds.selected() ||
            NEWSBLUR.assets.social_feeds.selected() ||
            NEWSBLUR.assets.starred_feeds.selected() ||
            NEWSBLUR.assets.searches_feeds.selected();
        if (!model) return;
        var feed_view = model.get("selected_title_view");
        if (!feed_view) {
            feed_view = _.detect(model.views, _.bind(function (view) {
                return !!view.$el.closest(this.$s.$feed_lists).length;
            }, this));
        }
        if (!feed_view) return;

        if (!$feed_lists.isScrollVisible(feed_view.$el)) {
            var scroll = feed_view.$el.position().top;
            var container = $feed_lists.scrollTop();
            var height = $feed_lists.outerHeight();
            $feed_lists.scrollTop(scroll + container - height / 5);
        }

        return true;
    },

    scroll_to_show_highlighted_feed: function () {
        var $feed_lists = this.$s.$feed_lists;
        var $feed = $('.NB-feed-selector-selected');

        if (!$feed.length) return;

        var is_feed_visible = $feed_lists.isScrollVisible($feed);

        if (!is_feed_visible) {
            var scroll = $feed.position().top;
            var container = $feed_lists.scrollTop();
            var height = $feed_lists.outerHeight();
            $feed_lists.scrollTop(scroll + container - height / 5);
        }
    },

    scroll_to_show_selected_folder: function () {
        var $feed_lists = this.$s.$feed_lists;
        var $selected_view;

        var folder = NEWSBLUR.assets.folders.selected();
        if (folder) {
            $selected_view = folder.folder_view.$el;
            $selected_view = $selected_view.find('.folder_title').eq(0);
        } else {
            folder = NEWSBLUR.assets.searches_feeds.selected();
            if (folder) {
                $selected_view = folder.list_view.$el;
            }
        }

        var is_timeless_header = false;
        if (!$selected_view && NEWSBLUR.reader.active_feed == 'river:') {
            $selected_view = NEWSBLUR.reader.$s.$river_sites_header.closest(".NB-feeds-header-container");
        } else if (!$selected_view && NEWSBLUR.reader.active_feed == 'river:infrequent') {
            $selected_view = NEWSBLUR.reader.$s.$river_infrequent_header.closest(".NB-feeds-header-container");
        } else if (!$selected_view && NEWSBLUR.reader.active_feed == 'starred') {
            $selected_view = NEWSBLUR.reader.$s.$starred_header.closest(".NB-feeds-header-container");
        } else if (!$selected_view && NEWSBLUR.reader.active_feed == 'read') {
            $selected_view = NEWSBLUR.reader.$s.$read_header.closest(".NB-feeds-header-container");
        } else if (!$selected_view && NEWSBLUR.reader.active_feed == 'trending:timeless_reads') {
            $selected_view = NEWSBLUR.reader.$s.$river_timeless_reads_header &&
                NEWSBLUR.reader.$s.$river_timeless_reads_header.closest(".NB-feeds-header-container");
            is_timeless_header = true;
        } else if (!$selected_view && NEWSBLUR.reader.is_timeless_feed && NEWSBLUR.reader.is_timeless_feed()) {
            var slug = NEWSBLUR.reader.active_feed.indexOf('timeless:') === 0 ?
                NEWSBLUR.reader.active_feed.slice('timeless:'.length) : '';
            var $timeless_feeds = (NEWSBLUR.reader.$s.$timeless_feeds && NEWSBLUR.reader.$s.$timeless_feeds.length) ?
                NEWSBLUR.reader.$s.$timeless_feeds : $('.NB-timeless-folder');
            var $theme_row = slug && $timeless_feeds.length ?
                $timeless_feeds.find('.NB-timeless-theme-row[data-slug="' + slug + '"]') : null;
            if ($theme_row && $theme_row.length && (!$theme_row.is || $theme_row.is(':visible'))) {
                $selected_view = $theme_row;
            } else {
                $selected_view = NEWSBLUR.reader.$s.$river_timeless_reads_header &&
                    NEWSBLUR.reader.$s.$river_timeless_reads_header.closest(".NB-feeds-header-container");
                is_timeless_header = true;
            }
        }
        if (!$selected_view || !$selected_view.length) return;
        if ($selected_view.is && !$selected_view.is(':visible')) return;

        var is_folder_visible = $feed_lists.isScrollVisible($selected_view);
        var sticky_scroll = null;

        // feed_list_view.js: .NB-feeds-header-river-timeless-reads-container uses position:sticky,
        // so when scrolled below it the header sticks at top while its non-sticky sibling
        // .NB-timeless-folder sits above it; compute natural position from the folder instead.
        if (is_timeless_header) {
            var $timeless_folder = (NEWSBLUR.reader.$s.$timeless_feeds && NEWSBLUR.reader.$s.$timeless_feeds.length) ?
                NEWSBLUR.reader.$s.$timeless_feeds : $('.NB-timeless-folder');
            if ($timeless_folder.length &&
                (!$timeless_folder.is || $timeless_folder.is(':visible')) &&
                $timeless_folder.offset && $selected_view.offset && $feed_lists.offset) {
                var folder_offset = $timeless_folder.offset();
                var header_offset = $selected_view.offset();
                var lists_offset = $feed_lists.offset();
                var header_height = $selected_view.outerHeight();
                if (folder_offset && header_offset && lists_offset &&
                    folder_offset.top < header_offset.top + header_height - 1) {
                    is_folder_visible = false;
                    sticky_scroll = folder_offset.top - header_height - lists_offset.top;
                }
            }
        }

        if (!is_folder_visible) {
            var scroll = sticky_scroll;
            if (scroll === null) {
                var selected_offset = $selected_view.offset && $selected_view.offset();
                var feed_lists_offset = $feed_lists.offset && $feed_lists.offset();
                if (selected_offset && feed_lists_offset) {
                    scroll = selected_offset.top - feed_lists_offset.top;
                } else {
                    scroll = $selected_view.position().top;
                }
            }
            var container = $feed_lists.scrollTop();
            var height = $feed_lists.outerHeight();
            $feed_lists.scrollTop(scroll + container - height / 5);
        }

        return true;
    },

    scroll_to_selected: function () {
        var found = this.scroll_to_show_selected_feed();
        if (!found) {
            this.scroll_to_show_selected_folder();
        }
    },

    start_sorting: function () {
        this.options.sorting = true;
    },

    end_sorting: function () {
        this.options.sorting = false;
    },

    is_sorting: function () {
        return this.options.sorting;
    },

    show_read_stories_header: function () {
        NEWSBLUR.reader.$s.$read_header.closest('.NB-feeds-header-read-container')
            .addClass('NB-block');
    }

});
