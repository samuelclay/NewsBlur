NEWSBLUR.Views.Sidebar = Backbone.View.extend({

    el: '.NB-sidebar',

    events: {
        "click .NB-feeds-header-starred .NB-feedlist-collapse-icon": "collapse_starred_stories",
        "click .NB-feeds-header-starred": "open_starred_stories",
        "click .NB-feeds-header-read": "open_read_stories",
        "mouseenter .NB-feeds-header-river-sites": "update_toggle_all_folders_icon",
        "click .NB-feeds-header-river-sites .NB-feedlist-toggle-all-icon": "toggle_all_folders",
        "click .NB-feeds-header-river-sites": "open_river_stories",
        "click .NB-feeds-header-river-infrequent": "open_river_infrequent_stories",
        "click .NB-feeds-header-river-blurblogs .NB-feedlist-collapse-icon": "collapse_river_blurblog",
        "click .NB-feeds-header-river-blurblogs": "open_river_blurblogs_stories",
        "click .NB-feeds-header-river-global": "open_river_global_stories",
        "click .NB-feeds-header-river-well-read": "open_well_read_stories",
        "click .NB-feeds-header-river-long-reads": "open_long_reads_stories",
        "click .NB-feeds-header-river-good-reads": "open_good_reads_stories",
        "click .NB-feeds-header-river-timeless-reads .NB-feedlist-collapse-icon": "collapse_timeless_stories",
        "click .NB-feeds-header-river-timeless-reads": "open_timeless_reads_stories",
        "click .NB-timeless-theme-row": "open_timeless_theme",
        "click .NB-feeds-header-river-dashboard": "show_splash_page",
        "click .NB-feeds-header-archive": "open_archive",
        "click .NB-feeds-header-add-site": "open_add_site",
        "click .NB-feeds-header-river-briefing": "open_daily_briefing",
        "click .NB-feeds-header-river-briefing-admin": "open_briefing_admin"
    },

    initialize: function () { },

    // ===========
    // = Actions =
    // ===========

    check_starred_collapsed: function (options) {
        options = options || {};
        var collapsed = _.contains(NEWSBLUR.Preferences.collapsed_folders, 'starred');

        if (collapsed) {
            this.show_collapsed_starred(options);
        }

        return collapsed;
    },

    show_collapsed_starred: function (options) {
        options = options || {};
        var $header = NEWSBLUR.reader.$s.$starred_header;
        var $folder = this.$('.NB-starred-folder');

        $header.addClass('NB-folder-collapsed');

        if (!options.skip_animation) {
            $header.addClass('NB-feedlist-folder-title-recently-collapsed');
            $header.one('mouseover', function () {
                $header.removeClass('NB-feedlist-folder-title-recently-collapsed');
            });
        } else {
            $folder.css({
                display: 'none',
                opacity: 0
            });
        }
    },

    check_searches_collapsed: function (options) {
        options = options || {};
        var collapsed = _.contains(NEWSBLUR.Preferences.collapsed_folders, 'searches');

        if (collapsed) {
            this.show_collapsed_searches(options);
        }

        return collapsed;
    },

    show_collapsed_searches: function (options) {
        options = options || {};
        var $header = NEWSBLUR.reader.$s.$starred_header;
        var $folder = this.$('.NB-starred-folder');

        $header.addClass('NB-folder-collapsed');

        if (!options.skip_animation) {
            $header.addClass('NB-feedlist-folder-title-recently-collapsed');
            $header.one('mouseover', function () {
                $header.removeClass('NB-feedlist-folder-title-recently-collapsed');
            });
        } else {
            $folder.css({
                display: 'none',
                opacity: 0
            });
        }
    },

    check_river_blurblog_collapsed: function (options) {
        options = options || {};
        var show_folder_counts = NEWSBLUR.assets.preference('folder_counts');
        var collapsed = _.contains(NEWSBLUR.Preferences.collapsed_folders, 'river_blurblog');

        if (collapsed) {
            this.show_collapsed_river_blurblog_count(options);
        } else if (show_folder_counts) {
            this.show_counts(options);
        }

        return collapsed;
    },

    show_collapsed_river_blurblog_count: function (options) {
        options = options || {};
        var $header = NEWSBLUR.reader.$s.$river_blurblogs_header;
        var $counts = $('.feed_counts_floater', $header);
        var $river = $('.NB-feedlist-collapse-icon', $header);
        var $folder = this.$('.NB-socialfeeds-folder');

        $header.addClass('NB-folder-collapsed');
        $counts.remove();

        if (!options.skip_animation) {
            // $river.animate({'opacity': 0}, {'duration': options.skip_animation ? 0 : 100});
            $header.addClass('NB-feedlist-folder-title-recently-collapsed');
            $header.one('mouseover', function () {
                $river.css({ 'opacity': '' });
                $header.removeClass('NB-feedlist-folder-title-recently-collapsed');
            });
        } else {
            $folder.css({
                display: 'none',
                opacity: 0
            });
        }

        this.show_counts(options);
    },

    show_counts: function (options) {
        var $header = NEWSBLUR.reader.$s.$river_blurblogs_header;
        if (this.unread_count) {
            this.unread_count.destroy();
        }
        this.unread_count = new NEWSBLUR.Views.UnreadCount({
            collection: NEWSBLUR.assets.social_feeds
        }).render();
        var $counts = this.unread_count.$el;

        if (this.options.feedbar) {
            this.$('.NB-story-title-indicator-count').html($counts.clone());
        } else {
            $header.prepend($counts.css({
                'opacity': 0
            }));
        }
        $counts.animate({ 'opacity': 1 }, { 'duration': options.skip_animation ? 0 : 400 });
    },

    hide_collapsed_river_blurblog_count: function () {
        var $header = NEWSBLUR.reader.$s.$river_blurblogs_header;
        var $counts = $('.feed_counts_floater', $header);
        var $river = $('.NB-feedlist-collapse-icon', $header);

        $counts.animate({ 'opacity': 0 }, {
            'duration': 300
        });

        $river.animate({ 'opacity': .6 }, { 'duration': 400 });
        $header.removeClass('NB-feedlist-folder-title-recently-collapsed');
        $header.one('mouseover', function () {
            $river.css({ 'opacity': '' });
            $header.removeClass('NB-feedlist-folder-title-recently-collapsed');
        });
    },

    // ==========
    // = Events =
    // ==========

    show_splash_page: function () {
        // sidebar.js: on a phone the Dashboard row pushes the dashboard as its own screen.
        if (NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.open_dashboard()) return;
        NEWSBLUR.reader.show_splash_page();
    },

    open_starred_stories: function () {
        return NEWSBLUR.reader.open_starred_stories();
    },

    open_read_stories: function () {
        return NEWSBLUR.reader.open_read_stories();
    },

    open_river_stories: function () {
        return NEWSBLUR.reader.open_river_stories();
    },

    open_river_infrequent_stories: function () {
        return NEWSBLUR.reader.open_river_stories(null, null, { 'infrequent': NEWSBLUR.assets.preference('infrequent_stories_per_month') });
    },

    collapse_river_blurblog: function (e, options) {
        e.stopPropagation();
        options = options || {};

        var $header = NEWSBLUR.reader.$s.$river_blurblogs_header;
        var $folder = this.$('.NB-socialfeeds-folder');

        // Hiding / Collapsing
        if (options.force_collapse ||
            ($folder.length &&
                $folder.eq(0).is(':visible'))) {
            NEWSBLUR.assets.collapsed_folders('river_blurblog', true);
            $header.addClass('NB-folder-collapsed');
            $folder.animate({ 'opacity': 0 }, {
                'queue': false,
                'duration': options.force_collapse ? 0 : 200,
                'complete': _.bind(function () {
                    this.show_collapsed_river_blurblog_count();
                    $folder.slideUp({
                        'duration': 270,
                        'easing': 'easeOutQuart'
                    });
                }, this)
            });
        }
        // Showing / Expanding
        else if ($folder.length &&
            (!$folder.eq(0).is(':visible'))) {
            NEWSBLUR.assets.collapsed_folders('river_blurblog', false);
            $header.removeClass('NB-folder-collapsed');
            if (!NEWSBLUR.assets.preference('folder_counts')) {
                this.hide_collapsed_river_blurblog_count();
            }
            $folder.css({ 'opacity': 0 }).slideDown({
                'duration': 240,
                'easing': 'easeInOutCubic',
                'complete': function () {
                    $folder.animate({ 'opacity': 1 }, { 'queue': false, 'duration': 200 });
                }
            });
        }

        return false;
    },

    collapse_starred_stories: function (e, options) {
        e.stopPropagation();
        options = options || {};

        var $header = NEWSBLUR.reader.$s.$starred_header;
        var $folder = this.$('.NB-starred-folder');

        // Hiding / Collapsing
        if (options.force_collapse ||
            ($folder.length &&
                $folder.eq(0).is(':visible'))) {
            NEWSBLUR.assets.collapsed_folders('starred', true);
            $header.addClass('NB-folder-collapsed');
            $folder.animate({ 'opacity': 0 }, {
                'queue': false,
                'duration': options.force_collapse ? 0 : 200,
                'complete': _.bind(function () {
                    this.show_collapsed_starred();
                    $folder.slideUp({
                        'duration': 270,
                        'easing': 'easeOutQuart'
                    });
                }, this)
            });
        }
        // Showing / Expanding
        else if ($folder.length &&
            (!$folder.eq(0).is(':visible'))) {
            NEWSBLUR.assets.collapsed_folders('starred', false);
            $header.removeClass('NB-folder-collapsed');
            $folder.css({ 'opacity': 0 }).slideDown({
                'duration': 240,
                'easing': 'easeInOutCubic',
                'complete': function () {
                    $folder.animate({ 'opacity': 1 }, { 'queue': false, 'duration': 200 });
                }
            });
        }

        return false;
    },

    open_river_blurblogs_stories: function () {
        return NEWSBLUR.reader.open_river_blurblogs_stories();
    },

    open_river_global_stories: function () {
        return NEWSBLUR.reader.open_river_blurblogs_stories({ 'global': true });
    },

    open_well_read_stories: function () {
        return NEWSBLUR.reader.open_trending_stories({ 'trending_type': 'well_read' });
    },

    open_long_reads_stories: function () {
        return NEWSBLUR.reader.open_trending_stories({ 'trending_type': 'long_reads' });
    },

    open_good_reads_stories: function () {
        return NEWSBLUR.reader.open_trending_stories({ 'trending_type': 'good_reads' });
    },

    open_timeless_reads_stories: function () {
        return NEWSBLUR.reader.open_timeless_stories({ 'theme': '' });
    },

    open_timeless_theme: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var $row = $(e.currentTarget);
        var slug = $row.data('slug');
        var name = $row.data('name');
        return NEWSBLUR.reader.open_timeless_stories({ 'theme': slug, 'theme_name': name });
    },

    _is_timeless_collapsed: function () {
        if (NEWSBLUR.Globals.is_authenticated && _.isArray(NEWSBLUR.Preferences.collapsed_folders)) {
            return _.contains(NEWSBLUR.Preferences.collapsed_folders, 'timeless');
        }
        try {
            return window.localStorage && window.localStorage.getItem('nb_timeless_collapsed') === '1';
        } catch (e) {
            return false;
        }
    },

    _set_timeless_collapsed: function (collapsed) {
        if (!_.isArray(NEWSBLUR.Preferences.collapsed_folders)) {
            NEWSBLUR.Preferences.collapsed_folders = [];
        }
        NEWSBLUR.assets.collapsed_folders('timeless', !!collapsed);
        try {
            if (window.localStorage) {
                window.localStorage.setItem('nb_timeless_collapsed', collapsed ? '1' : '0');
            }
        } catch (e) { /* ignore storage errors */ }
    },

    check_timeless_collapsed: function (options) {
        options = options || {};
        var collapsed = this._is_timeless_collapsed();
        if (collapsed) {
            this.show_collapsed_timeless(options);
        } else {
            NEWSBLUR.reader.$s.$river_timeless_reads_header.removeClass('NB-folder-collapsed');
        }
        return collapsed;
    },

    show_collapsed_timeless: function (options) {
        options = options || {};
        var $header = NEWSBLUR.reader.$s.$river_timeless_reads_header;
        var $folder = this.$('.NB-timeless-folder');

        $header.addClass('NB-folder-collapsed');
        if (!options.skip_animation) {
            $header.addClass('NB-feedlist-folder-title-recently-collapsed');
            $header.one('mouseover', function () {
                $header.removeClass('NB-feedlist-folder-title-recently-collapsed');
            });
        } else {
            $folder.css({ display: 'none', opacity: 0 });
        }
    },

    collapse_timeless_stories: function (e, options) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        options = options || {};

        var $header = NEWSBLUR.reader.$s.$river_timeless_reads_header;
        var $folder = this.$('.NB-timeless-folder');

        if (options.force_collapse || ($folder.length && $folder.eq(0).is(':visible'))) {
            this._set_timeless_collapsed(true);
            $header.addClass('NB-folder-collapsed');
            $folder.stop(true, false).animate({ 'opacity': 0 }, {
                'queue': false,
                'duration': options.force_collapse ? 0 : 180,
                'complete': _.bind(function () {
                    this.show_collapsed_timeless();
                    $folder.slideUp({ 'duration': options.force_collapse ? 0 : 240, 'easing': 'easeOutQuart' });
                }, this)
            });
        } else if ($folder.length && !$folder.eq(0).is(':visible')) {
            this._set_timeless_collapsed(false);
            $header.removeClass('NB-folder-collapsed');
            $folder.stop(true, false).css({ 'opacity': 0 }).slideDown({
                'duration': 220,
                'easing': 'easeInOutCubic',
                'complete': function () {
                    $folder.animate({ 'opacity': 1 }, { 'queue': false, 'duration': 180 });
                }
            });
        }

        return false;
    },

    open_archive: function () {
        return NEWSBLUR.reader.open_archive();
    },

    open_add_site: function () {
        return NEWSBLUR.reader.open_add_site();
    },

    open_daily_briefing: function () {
        return NEWSBLUR.reader.open_daily_briefing();
    },

    open_briefing_admin: function (e) {
        e.preventDefault();
        return NEWSBLUR.reader.open_briefing_admin();
    },

    toggle_all_folders: function (e) {
        e.stopPropagation();
        var self = this;
        var $feed_list = NEWSBLUR.reader.$s.$feed_list;
        var $header = NEWSBLUR.reader.$s.$river_sites_header;
        var $toggle_icon = $header.find('.NB-feedlist-toggle-all-icon');
        // Skip the root folder - only get folders that have a named title
        var $folders = $feed_list.find('li.folder').filter(function () {
            var $title = $(this).children('.folder_title').find('.folder_title_text');
            return $title.length && $title.text().trim().length > 0;
        });
        var folder_names = NEWSBLUR.assets.folders.child_folder_names();

        // Determine current state: are all folders collapsed?
        var all_collapsed = folder_names.length > 0 && _.all(folder_names, function (name) {
            return _.contains(NEWSBLUR.Preferences.collapsed_folders, name);
        });

        if (all_collapsed) {
            // Expand all folders (only when everything is collapsed)
            NEWSBLUR.Preferences.collapsed_folders = _.difference(
                NEWSBLUR.Preferences.collapsed_folders,
                folder_names
            );

            NEWSBLUR.assets.make_request('/profile/set_collapsed_folders', {
                'collapsed_folders': $.toJSON(NEWSBLUR.Preferences.collapsed_folders)
            });

            $folders.each(function () {
                var $folder = $(this);
                var $children = $folder.children('ul.folder');

                if ($children.length && !$children.eq(0).is(':visible')) {
                    $folder.removeClass('NB-folder-collapsed');
                    $children.css({ 'opacity': 0 }).slideDown({
                        'duration': 240,
                        'easing': 'easeInOutCubic',
                        'complete': function () {
                            $children.animate({ 'opacity': 1 }, { 'queue': false, 'duration': 200 });
                        }
                    });
                }
            });

            $header.removeClass('NB-all-folders-collapsed');
            $toggle_icon.attr('title', gettext('Collapse All Folders'));
        } else {
            // Collapse all folders (when any folder is expanded)
            _.each(folder_names, function (folder_name) {
                if (!_.contains(NEWSBLUR.Preferences.collapsed_folders, folder_name)) {
                    NEWSBLUR.Preferences.collapsed_folders.push(folder_name);
                }
            });

            NEWSBLUR.assets.make_request('/profile/set_collapsed_folders', {
                'collapsed_folders': $.toJSON(NEWSBLUR.Preferences.collapsed_folders)
            });

            $folders.each(function () {
                var $folder = $(this);
                var $children = $folder.children('ul.folder');

                if ($children.length && $children.eq(0).is(':visible')) {
                    $folder.addClass('NB-folder-collapsed');
                    $children.animate({ 'opacity': 0 }, {
                        'queue': false,
                        'duration': 200,
                        'complete': function () {
                            $children.slideUp({
                                'duration': 270,
                                'easing': 'easeOutQuart'
                            });
                        }
                    });
                }
            });

            $header.addClass('NB-all-folders-collapsed');
            $toggle_icon.attr('title', gettext('Expand All Folders'));
        }

        return false;
    },

    update_toggle_all_folders_icon: function () {
        var $header = NEWSBLUR.reader.$s.$river_sites_header;
        var $toggle_icon = $header.find('.NB-feedlist-toggle-all-icon');
        var folder_names = NEWSBLUR.assets.folders.child_folder_names();

        var all_collapsed = folder_names.length > 0 && _.all(folder_names, function (name) {
            return _.contains(NEWSBLUR.Preferences.collapsed_folders, name);
        });

        if (all_collapsed) {
            $header.addClass('NB-all-folders-collapsed');
            $toggle_icon.attr('title', gettext('Expand All Folders'));
        } else {
            $header.removeClass('NB-all-folders-collapsed');
            $toggle_icon.attr('title', gettext('Collapse All Folders'));
        }
    }

});
