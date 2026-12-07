NEWSBLUR.FeedOptionsPopover = NEWSBLUR.ReaderPopover.extend({

    className: "NB-filter-popover",

    options: {
        'width': 354,
        'anchor': '.NB-feedbar-options',
        'placement': 'bottom right',
        'offset': {
            top: 18,
            left: -110
        },
        'overlay_top': true,
        'popover_class': 'NB-filter-popover-container',
        'show_markscroll': true,
        'show_density': true,
        'show_readfilter': true,
        'show_contentpreview': true,
        'show_imagepreview': true,
        'show_order': true
    },

    events: {
        "click .NB-view-setting-option": "change_view_setting",
        "click .NB-filter-popover-filter-icon": "open_site_settings",
        "click .NB-filter-popover-stats-icon": "open_site_statistics",
        "click .NB-filter-popover-notifications-icon": "open_notifications",
        "click .NB-feedbar-options-team-notifications": "open_team_notifications",
        "click .NB-filter-popover-auto-mark-read-icon": "open_auto_mark_read",
        "click .NB-filter-popover-dashboard-add-module-left": "add_dashboard_module_left",
        "click .NB-filter-popover-dashboard-add-module-right": "add_dashboard_module_right",
        "click .NB-filter-popover-dashboard-remove-module": "remove_dashboard_module",
        "change .NB-modal-feed-chooser": "change_feed",
        "input .NB-date-input": "debounced_change_date_range",
        "blur .NB-date-input": "on_date_input_blur",
        "click .NB-clear-date-button": "clear_date_range",
        "click .NB-date-filter-duration": "change_date_filter_duration",
        "click .NB-auto-mark-read-option": "change_auto_mark_read_setting",
        "input .NB-auto-mark-read-slider": "on_auto_mark_read_slider_input",
        "click .NB-auto-mark-read-upgrade-notice": "open_premium_modal",
        "click .NB-date-filter-upgrade-notice": "open_premium_modal",
        "click .NB-clustering-upgrade-notice": "open_premium_modal",
        "click .NB-clustering-option": "change_clustering_setting",
        "click .NB-relevance-learned-link": "open_relevance_learned",
        "click .NB-relevance-upgrade": "open_relevance_upgrade"
    },

    initialize: function (options) {
        // feed_options_popover.js: kept as given, so the popover can open again as it was after the upgrade dialog
        // its offer of Relevance opened closes (open_relevance_upgrade).
        this.create_options = _.clone(options);
        this.relevance_upsell = !!(options && options.relevance_upsell);
        this.options = _.extend({}, this.options, options);
        this.options.offset.left = -1 * $(this.options.anchor).width() - 31;

        if (NEWSBLUR.reader.active_feed == "read") {
            this.options['show_readfilter'] = false;
        }
        if (_.contains([NEWSBLUR.reader.active_feed, this.options.feed_id], "river:infrequent")) {
            this.options['show_infrequent'] = true;
        }
        if (NEWSBLUR.reader.flags['starred_view']) {
            this.options.feed_id = "starred"; // Ignore tags
            this.options['show_readfilter'] = false;
        }

        // console.log("Opening feed options", this.options, this.options.feed_id);

        // Initialize cached date filter state for debouncing
        this.cached_date_filter_start = NEWSBLUR.reader.flags.date_filter_start || '';
        this.cached_date_filter_end = NEWSBLUR.reader.flags.date_filter_end || '';

        NEWSBLUR.ReaderPopover.prototype.initialize.call(this, this.options);
        this.model = NEWSBLUR.assets;
        this.render();
        this.set_date_inputs_from_model();
        this.show_correct_feed_view_options_in_menu();
    },

    close: function () {
        if (this.options.on_dashboard) {
            this.options.on_dashboard.$(".NB-feedbar-options").removeClass('NB-active');
        } else {
            NEWSBLUR.app.story_titles_header.$(".NB-feedbar-options").removeClass('NB-active');
        }
        NEWSBLUR.ReaderPopover.prototype.close.apply(this, arguments);
    },

    render: function () {
        var self = this;
        var feed = NEWSBLUR.assets.active_feed;
        var is_river = _.string.contains(this.options.feed_id || NEWSBLUR.reader.active_feed, 'river:');

        if (this.options.feed_id) {
            if (is_river) {
                feed = NEWSBLUR.reader.active_folder;
            } else {
                feed = NEWSBLUR.assets.get_feed(this.options.feed_id);
            }
        }
        var is_feed = feed && feed.is_feed && feed.is_feed();
        // feed_options_popover.js: an account on no team has no team sites (assetmodel.js is_team_site).
        var is_team_site = is_feed && NEWSBLUR.assets.team_folders && NEWSBLUR.assets.is_team_site(feed.id);

        NEWSBLUR.ReaderPopover.prototype.render.call(this);

        this.$el.html($.make('div', [
            (this.options.on_dashboard && $.make('div', { className: 'NB-popover-section' }, [
                $.make('div', { className: 'NB-modal-feed-chooser-container' }, [
                    NEWSBLUR.utils.make_feed_chooser({
                        feed_id: this.options.feed_id,
                        selected_folder_title: this.options.feed_id,
                        include_folders: true,
                        toplevel: gettext("All Site Stories"),
                        include_special_folders: true
                    })
                ]),
                $.make('div', { className: 'NB-filter-popover-manage-dashboard-modules' }, [
                    $.make('div', { className: 'NB-filter-popover-manage-button NB-filter-popover-dashboard-add-module-left' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('div', { className: 'NB-text' }, gettext("Add story list"))
                    ]),
                    $.make('div', { className: 'NB-filter-popover-manage-button NB-filter-popover-dashboard-add-module-right' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('div', { className: 'NB-text' }, gettext("Add story list"))
                    ])
                ]),
                $.make('div', { className: 'NB-filter-popover-manage-dashboard-modules' }, [
                    $.make('div', { className: 'NB-filter-popover-manage-button NB-filter-popover-dashboard-remove-module' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('div', { className: 'NB-text' }, gettext("Remove this list"))
                    ]),
                ])
            ])),
            $.make('div', { className: 'NB-popover-section' }, [
                (is_feed && $.make('div', { className: 'NB-section-icon NB-filter-popover-filter-icon' })),
                $.make('div', { className: 'NB-popover-section-title' }, gettext('Filter stories')),
                (this.options.on_dashboard && $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-dashboardcount' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-dashboardcount' }, [
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-dashboardcount-5  NB-active', role: "button" }, interpolate(ngettext("%(count)s story", "%(count)s stories", 5), {count: 5}, true)),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-dashboardcount-10', role: "button" }, '10'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-dashboardcount-15', role: "button" }, '15'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-dashboardcount-20', role: "button" }, '20'),
                    ])
                ])),
                (this.options.show_readfilter && $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-readfilter' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-readfilter' }, [
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-readfilter-all  NB-active', role: "button" }, gettext('All stories')),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-readfilter-unread', role: "button" }, gettext('Unread only'))
                    ])
                ])),
                (this.options.show_order && $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-order' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-order' }, [
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-order-newest NB-active', role: "button" }, gettext('Newest first')),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-order-oldest', role: "button" }, gettext('Oldest')),
                        (this.offers_relevance() && this.make_relevance_segment())
                    ])
                ])),
                (this.options.show_order && this.offers_relevance() && $.make('div', { className: 'NB-relevance-order-line' })),
                (this.options.show_infrequent && $.make('div', { className: 'NB-popover-section-title' }, gettext('Infrequent stories per month'))),
                (this.options.show_infrequent && $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-infrequent' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-infrequent' }, [
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-5', role: "button" }, '5'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-15', role: "button" }, '15'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-30 NB-active', role: "button" }, gettext('< 30 stories/month')),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-60', role: "button" }, '60'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-90', role: "button" }, '90')
                    ])
                ])),
                $.make('div', { className: 'NB-date-filter-title-row' }, [
                    $.make('div', { className: 'NB-popover-section-title' }, gettext('Filter by date range')),
                    (!NEWSBLUR.Globals.is_archive && $.make('a', { className: 'NB-date-filter-upgrade-notice NB-premium-link', href: '#' }, [
                        $.make('span', { className: 'NB-archive-badge' }, gettext('Premium Archive'))
                    ]))
                ]),
                $.make('div', { className: 'NB-date-filter-container' }, [
                    $.make('div', { className: 'NB-date-filter-column' }, [
                        $.make('div', { className: 'NB-date-filter-label' }, gettext('Newer:')),
                        $.make('input', {
                            type: 'date',
                            className: 'NB-date-input NB-date-start',
                            placeholder: gettext('YYYY-MM-DD'),
                            autocomplete: 'off'
                        }),
                        $.make('ul', { className: 'segmented-control NB-menu-manage-date-filter-start' }, [
                            $.make('li', { className: 'NB-date-filter-duration NB-date-filter-start-1day', role: "button" }, '1d'),
                            $.make('li', { className: 'NB-date-filter-duration NB-date-filter-start-1week', role: "button" }, '1w'),
                            $.make('li', { className: 'NB-date-filter-duration NB-date-filter-start-1month', role: "button" }, '1m'),
                            $.make('li', { className: 'NB-date-filter-duration NB-date-filter-start-1year', role: "button" }, '1y')
                        ])
                    ]),
                    $.make('div', { className: 'NB-date-filter-column' }, [
                        $.make('div', { className: 'NB-date-filter-label' }, gettext('Older:')),
                        $.make('input', {
                            type: 'date',
                            className: 'NB-date-input NB-date-end',
                            placeholder: gettext('YYYY-MM-DD'),
                            autocomplete: 'off'
                        }),
                        $.make('ul', { className: 'segmented-control NB-menu-manage-date-filter-end' }, [
                            $.make('li', { className: 'NB-date-filter-duration NB-date-filter-end-1day', role: "button" }, '1d'),
                            $.make('li', { className: 'NB-date-filter-duration NB-date-filter-end-1week', role: "button" }, '1w'),
                            $.make('li', { className: 'NB-date-filter-duration NB-date-filter-end-1month', role: "button" }, '1m'),
                            $.make('li', { className: 'NB-date-filter-duration NB-date-filter-end-1year', role: "button" }, '1y')
                        ])
                    ]),
                    $.make('div', { className: 'NB-clear-date-button' })
                ])
            ]),
            (is_feed && $.make('div', { className: 'NB-popover-section' }, [
                $.make('div', { className: 'NB-section-icon NB-filter-popover-stats-icon' }),
                $.make('div', { className: 'NB-popover-section-title' }, gettext('Site stats')),
                $.make('div', { className: 'NB-feedbar-options-stat NB-stat-subscribers' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('div', { className: 'NB-stat' }, interpolate(ngettext("%(count)s subscriber", "%(count)s subscribers", feed.get('num_subscribers')), {count: Inflector.commas(feed.get('num_subscribers'))}, true))
                ]),
                (feed.get('is_push') && $.make('div', { className: 'NB-feedbar-options-stat NB-stat-realtime' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('div', { className: 'NB-stat' }, gettext("Stories arrive in real-time"))
                ])),
                (feed.get('average_stories_per_month') && $.make('div', { className: 'NB-feedbar-options-stat NB-stat-average' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('div', { className: 'NB-stat' }, interpolate(ngettext("%(count)s story per month", "%(count)s stories per month", feed.get('average_stories_per_month')), {count: Inflector.commas(feed.get('average_stories_per_month'))}, true))
                ])),
                (feed.get('archive_count') && $.make('div', { className: 'NB-feedbar-options-stat NB-stat-archive-count' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('div', { className: 'NB-stat' }, interpolate(ngettext("%(count)s story in archive", "%(count)s stories in archive", feed.get('archive_count')), {count: Inflector.commas(feed.get('archive_count'))}, true))
                ])),
                (feed.get('updated') && $.make('div', { className: 'NB-feedbar-options-stat NB-stat-updated' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('div', { className: 'NB-stat' }, interpolate(gettext("Updated %(value_1)s ago"), {value_1: feed.get('updated')}, true))
                ])),
                (feed.get('min_to_decay') && $.make('div', { className: 'NB-feedbar-options-stat NB-stat-decay' }, [
                    $.make('div', { className: 'NB-icon' }),
                    $.make('div', { className: 'NB-stat' }, interpolate(gettext("Fetched every %(value_1)s"), {value_1: NEWSBLUR.utils.calculate_update_interval(feed.get('min_to_decay'))}, true))
                ]))
            ])),
            (is_feed && $.make('div', { className: 'NB-popover-section' }, _.compact([
                $.make('div', { className: 'NB-section-icon NB-filter-popover-notifications-icon' }),
                $.make('div', { className: 'NB-popover-section-title' }, is_team_site ? gettext('Your notifications') : gettext('Notifications')),
                // feed_options_popover.js: on a team site the team's rules sit above the person's own, as in the
                // site's menu (reader.js open_team_notifications).
                is_team_site && $.make('button', { type: 'button', className: 'NB-team-link NB-feedbar-options-team-notifications' }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                    gettext('Notifications for the team')
                ]),
                // feed_options_popover.js: where team rules reach the person, each rule's line with its chips or its
                // lock comes above their own controls, and what reaches them under them
                // (views/team_notify_yours_view.js).
                $.make('div', { className: 'NB-feedbar-options-notifications' }, [
                    NEWSBLUR.Views.FeedNotificationView.is_own_row(feed) ?
                        new NEWSBLUR.Views.TeamNotifyYoursView({ model: feed, popover: true, leave: _.bind(this.leave_for_team, this) }).render().$el :
                        new NEWSBLUR.Views.FeedNotificationView({ model: feed, popover: true }).render().$el
                ])
            ]))),
            ((is_feed || is_river) && $.make('div', { className: 'NB-popover-section NB-popover-section-auto-mark-read' }, [
                $.make('div', { className: 'NB-auto-mark-read-title-row' }, [
                    $.make('div', { className: 'NB-popover-section-title' }, gettext('Auto mark as read')),
                    (!NEWSBLUR.Globals.is_archive && $.make('a', { className: 'NB-auto-mark-read-upgrade-notice NB-premium-link', href: '#' }, [
                        $.make('span', { className: 'NB-archive-badge' }, gettext('Premium Archive'))
                    ])),
                    $.make('div', { className: 'NB-filter-popover-auto-mark-read-icon' })
                ]),
                $.make('ul', { className: 'segmented-control NB-menu-manage-auto-mark-read' }, [
                    $.make('li', { className: 'NB-auto-mark-read-option NB-auto-mark-read-default', 'data-value': 'default', role: 'button' }, gettext('Default')),
                    $.make('li', { className: 'NB-auto-mark-read-option NB-auto-mark-read-days', 'data-value': 'days', role: 'button' }, gettext('Days')),
                    $.make('li', { className: 'NB-auto-mark-read-option NB-auto-mark-read-never', 'data-value': 'never', role: 'button' }, gettext('Never'))
                ]),
                $.make('div', { className: 'NB-auto-mark-read-slider-container' }, [
                    $.make('input', {
                        type: 'range',
                        className: 'NB-auto-mark-read-slider',
                        min: '1',
                        max: '400',
                        value: '14'
                    }),
                    $.make('div', { className: 'NB-auto-mark-read-slider-value' })
                ])
            ])),
            $.make('div', { className: 'NB-popover-section-global' }, [
                $.make('div', { className: 'NB-popover-section-global-label' }, gettext('Global settings')),
                $.make('div', { className: 'NB-popover-section' }, [
                    $.make('div', { className: 'NB-popover-section-title' }, gettext('Story title styling')),
                    (this.options.show_markscroll && $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-markscroll' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-markscroll' }, [
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-markscroll-read NB-active', role: "button" }, gettext('Read on scroll')),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-markscroll-unread', role: "button" }, gettext('Leave unread'))
                        ])
                    ])),
                    (this.options.show_density && $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-density' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-density' }, [
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-density-compact NB-active', role: "button" }, gettext('Compact')),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-density-comfortable', role: "button" }, gettext('Comfortable'))
                        ])
                    ])),
                    (this.options.show_contentpreview && $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-contentpreview' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-contentpreview' }, [
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-contentpreview-title', role: "button" }, gettext('Title only')),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-contentpreview-small', role: "button" }, $.make('div', { className: 'NB-icon' })),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-contentpreview-medium', role: "button" }, $.make('div', { className: 'NB-icon' })),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-contentpreview-large', role: "button" }, $.make('div', { className: 'NB-icon' })),
                        ])
                    ])),
                    (this.options.show_imagepreview && $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-imagepreview' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-imagepreview' }, [
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-imagepreview-none', role: "button" }, gettext('No image')),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-imagepreview-small-left', role: "button" }, [
                                $.make('img', { className: 'NB-icon', src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/reader/image_preview_small_left.png' })
                            ]),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-imagepreview-large-left', role: "button" }, [
                                $.make('img', { className: 'NB-icon', src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/reader/image_preview_large_left.png' })
                            ]),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-imagepreview-large-right', role: "button" }, [
                                $.make('img', { className: 'NB-icon', src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/reader/image_preview_large_right.png' })
                            ]),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-imagepreview-small-right', role: "button" }, [
                                $.make('img', { className: 'NB-icon', src: NEWSBLUR.Globals['MEDIA_URL'] + 'img/reader/image_preview_small_right.png' })
                            ])
                        ])
                    ])),
                    $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-feed-font' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('ul', { className: 'segmented-control NB-options-feed-font' }, [
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-feed-font-whitney NB-theme-feed-font-whitney', role: "button" }, [
                                $.make('div', { className: 'NB-icon' }),
                                'Whitney'
                            ]),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-feed-font-lucida NB-theme-feed-font-lucida', role: "button" }, [
                                $.make('div', { className: 'NB-icon' }),
                                'Lucida'
                            ]),
                            $.make('li', { className: 'NB-view-setting-option NB-view-setting-feed-font-gotham NB-theme-feed-font-gotham', role: "button" }, [
                                $.make('div', { className: 'NB-icon' }),
                                'Gotham'
                            ])
                        ])
                    ]),
                    $.make('div', { className: 'NB-popover-icon-control NB-popover-icon-control-feed-size' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('ul', { className: 'segmented-control NB-options-feed-size' }, [
                            $.make('li', { className: 'NB-view-setting-option NB-options-feed-size-xs', role: "button" }, 'XS'),
                            $.make('li', { className: 'NB-view-setting-option NB-options-feed-size-s', role: "button" }, 'S'),
                            $.make('li', { className: 'NB-view-setting-option NB-options-feed-size-m NB-active', role: "button" }, 'M'),
                            $.make('li', { className: 'NB-view-setting-option NB-options-feed-size-l', role: "button" }, 'L'),
                            $.make('li', { className: 'NB-view-setting-option NB-options-feed-size-xl', role: "button" }, 'XL')
                        ])
                    ])
                ]),
                ((is_feed || is_river) && $.make('div', { className: 'NB-popover-section NB-popover-section-clustering' }, [
                    $.make('div', { className: 'NB-clustering-title-row' }, [
                        $.make('div', { className: 'NB-popover-section-title' }, gettext('Story clustering'))
                    ]),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-clustering-enabled' }, [
                        $.make('li', { className: 'NB-clustering-option NB-clustering-enabled-on', 'data-setting': 'story_clustering', 'data-value': 'true', role: 'button' }, gettext('Cluster related stories')),
                        $.make('li', { className: 'NB-clustering-option NB-clustering-enabled-off', 'data-setting': 'story_clustering', 'data-value': 'false', role: 'button' }, gettext('Keep stories separate'))
                    ]),
                    $.make('div', { className: 'NB-clustering-mode-section' }, [
                        $.make('div', { className: 'NB-clustering-read-label' }, gettext('Group stories that share:')),
                        $.make('ul', { className: 'segmented-control NB-menu-manage-clustering-mode' }, [
                            $.make('li', { className: 'NB-clustering-option NB-clustering-mode-title', 'data-setting': 'cluster_mode', 'data-value': 'title', role: 'button' }, [
                                $.make('span', { className: 'NB-clustering-mode-label' }, gettext('Title only')),
                                $.make('span', { className: 'NB-cluster-tier-title NB-clustering-mode-pill' }, [
                                    $.make('span', { className: 'NB-cluster-tier-badge' }, gettext('Match'))
                                ])
                            ]),
                            $.make('li', { className: 'NB-clustering-option NB-clustering-mode-related', 'data-setting': 'cluster_mode', 'data-value': 'related', role: 'button' }, [
                                $.make('span', { className: 'NB-cluster-tier-title NB-clustering-mode-pill' }, [
                                    $.make('span', { className: 'NB-cluster-tier-badge' }, gettext('Match'))
                                ]),
                                $.make('span', { className: 'NB-clustering-mode-plus' }, '+'),
                                $.make('span', { className: 'NB-cluster-tier-related NB-clustering-mode-pill' }, [
                                    $.make('span', { className: 'NB-cluster-tier-badge' }, gettext('Related'))
                                ])
                            ])
                        ])
                    ]),
                    $.make('div', { className: 'NB-clustering-preview-section' }, [
                        $.make('div', { className: 'NB-clustering-read-label' }, gettext('Cluster preview:')),
                        $.make('ul', { className: 'segmented-control NB-menu-manage-clustering-preview' }, [
                            $.make('li', { className: 'NB-clustering-option NB-clustering-preview-single', 'data-setting': 'cluster_preview_style', 'data-value': 'single_line', role: 'button' }, gettext('Single line')),
                            $.make('li', { className: 'NB-clustering-option NB-clustering-preview-expanded', 'data-setting': 'cluster_preview_style', 'data-value': 'expanded', role: 'button' }, gettext('Expanded'))
                        ])
                    ]),
                    $.make('div', { className: 'NB-clustering-read-section' }, [
                        $.make('div', { className: 'NB-clustering-read-label' }, [
                            gettext('When reading a clustered story:'),
                            (!NEWSBLUR.Globals.is_archive && $.make('a', { href: '#', className: 'NB-clustering-upgrade-notice NB-premium-link' }, [
                                $.make('span', { className: 'NB-archive-badge' }, gettext('Premium Archive'))
                            ]))
                        ]),
                        $.make('ul', { className: 'segmented-control NB-menu-manage-clustering-read' }, [
                            $.make('li', { className: 'NB-clustering-option NB-clustering-read-on', 'data-setting': 'cluster_mark_read', 'data-value': 'true', role: 'button' }, gettext('Mark all as read')),
                            $.make('li', { className: 'NB-clustering-option NB-clustering-read-off', 'data-setting': 'cluster_mark_read', 'data-value': 'false', role: 'button' }, gettext('Keep others unread'))
                        ])
                    ])
                ]))
            ])
        ]));

        return this;
    },

    set_date_inputs_from_model: function () {
        var date_filter_start = NEWSBLUR.reader.flags.date_filter_start;
        var date_filter_end = NEWSBLUR.reader.flags.date_filter_end;

        // Set date inputs to the date_filter values if they exist
        if (date_filter_start) {
            this.$('.NB-date-start').val(date_filter_start);
        } else {
            this.$('.NB-date-start').val('');
        }
        if (date_filter_end) {
            this.$('.NB-date-end').val(date_filter_end);
        } else {
            this.$('.NB-date-end').val('');
        }
    },

    update_date_ui: function () {
        // Read actual input values
        var start_date = this.$('.NB-date-start').val() || '';
        var end_date = this.$('.NB-date-end').val() || '';

        // Update clear button visibility based on actual input values
        this.$('.NB-date-filter-container').toggleClass('NB-has-dates', !!(start_date || end_date));

        // Update segmented controls based on whether inputs match presets
        var $date_filter_start_1day = this.$('.NB-date-filter-start-1day');
        var $date_filter_start_1week = this.$('.NB-date-filter-start-1week');
        var $date_filter_start_1month = this.$('.NB-date-filter-start-1month');
        var $date_filter_start_1year = this.$('.NB-date-filter-start-1year');
        var $date_filter_end_1day = this.$('.NB-date-filter-end-1day');
        var $date_filter_end_1week = this.$('.NB-date-filter-end-1week');
        var $date_filter_end_1month = this.$('.NB-date-filter-end-1month');
        var $date_filter_end_1year = this.$('.NB-date-filter-end-1year');

        $date_filter_start_1day.toggleClass('NB-active', this.is_date_filter_for_days(start_date, 1));
        $date_filter_start_1week.toggleClass('NB-active', this.is_date_filter_for_days(start_date, 7));
        $date_filter_start_1month.toggleClass('NB-active', this.is_date_filter_for_days(start_date, 30));
        $date_filter_start_1year.toggleClass('NB-active', this.is_date_filter_for_days(start_date, 365));
        $date_filter_end_1day.toggleClass('NB-active', this.is_date_filter_for_days(end_date, 1));
        $date_filter_end_1week.toggleClass('NB-active', this.is_date_filter_for_days(end_date, 7));
        $date_filter_end_1month.toggleClass('NB-active', this.is_date_filter_for_days(end_date, 30));
        $date_filter_end_1year.toggleClass('NB-active', this.is_date_filter_for_days(end_date, 365));
    },

    show_correct_feed_view_options_in_menu: function () {
        var order = NEWSBLUR.assets.view_setting(this.options.feed_id, 'order');
        var read_filter = NEWSBLUR.classifier_filter_utils.read_filter_for_matching_view(
            NEWSBLUR.assets.view_setting(this.options.feed_id, 'read_filter'),
            NEWSBLUR.reader.flags['classifier_filter']
        );
        var dashboard_count = parseInt(NEWSBLUR.assets.view_setting(this.options.feed_id, 'dashboard_count'), 10);
        var mark_scroll = NEWSBLUR.assets.preference('mark_read_on_scroll_titles');
        var density = NEWSBLUR.assets.preference('density');
        var image_preview = NEWSBLUR.assets.preference('image_preview');
        var content_preview = NEWSBLUR.assets.preference('show_content_preview');
        var infrequent = parseInt(NEWSBLUR.assets.preference('infrequent_stories_per_month'), 10);
        var feed_size = NEWSBLUR.assets.preference('feed_size');
        var feed_font = NEWSBLUR.assets.preference('feed_font');

        // feed_options_popover.js: the order the list shows, which is Newest first for a list asking for Relevance that
        // is served by date (common/relevance_order.js shown_order). Its saved setting is left alone.
        if (NEWSBLUR.relevance_order) {
            order = NEWSBLUR.relevance_order.shown_order(order, NEWSBLUR.Globals, this.served_order());
        }
        var $oldest = this.$('.NB-view-setting-order-oldest');
        var $newest = this.$('.NB-view-setting-order-newest');
        var $unread = this.$('.NB-view-setting-readfilter-unread');
        var $all = this.$('.NB-view-setting-readfilter-all');
        var $count5 = this.$('.NB-view-setting-dashboardcount-5');
        var $count10 = this.$('.NB-view-setting-dashboardcount-10');
        var $count15 = this.$('.NB-view-setting-dashboardcount-15');
        var $count20 = this.$('.NB-view-setting-dashboardcount-20');
        var $mark_unread = this.$('.NB-view-setting-markscroll-unread');
        var $mark_read = this.$('.NB-view-setting-markscroll-read');
        var $density_compact = this.$('.NB-view-setting-density-compact');
        var $density_comfortable = this.$('.NB-view-setting-density-comfortable');
        var $content_preview_title = this.$('.NB-view-setting-contentpreview-title');
        var $content_preview_1 = this.$('.NB-view-setting-contentpreview-small');
        var $content_preview_2 = this.$('.NB-view-setting-contentpreview-medium');
        var $content_preview_3 = this.$('.NB-view-setting-contentpreview-large');
        var $image_preview_title = this.$('.NB-view-setting-imagepreview-none');
        var $image_preview_sl = this.$('.NB-view-setting-imagepreview-small-left');
        var $image_preview_sr = this.$('.NB-view-setting-imagepreview-small-right');
        var $image_preview_ll = this.$('.NB-view-setting-imagepreview-large-left');
        var $image_preview_lr = this.$('.NB-view-setting-imagepreview-large-right');

        $oldest.toggleClass('NB-active', order == 'oldest');
        $newest.toggleClass('NB-active', order == 'newest');
        $oldest.text(order == 'oldest' ? gettext('Oldest first') : gettext('Oldest'));
        $newest.text(order == 'newest' ? gettext('Newest first') : gettext('Newest'));
        this.$('.NB-view-setting-order-relevance').toggleClass('NB-active', order == 'relevance');
        this.draw_relevance_line(order);
        $unread.toggleClass('NB-active', read_filter == 'unread');
        $count5.toggleClass('NB-active', dashboard_count == 5);
        $count10.toggleClass('NB-active', dashboard_count == 10);
        $count15.toggleClass('NB-active', dashboard_count == 15);
        $count20.toggleClass('NB-active', dashboard_count == 20);
        _.each({5: $count5, 10: $count10, 15: $count15, 20: $count20}, function ($count, count) {
            count = parseInt(count, 10);
            $count.text(dashboard_count == count ?
                interpolate(ngettext("%(count)s story", "%(count)s stories", count), {count: count}, true) :
                String(count));
        });
        $all.toggleClass('NB-active', read_filter != 'unread');
        $mark_unread.toggleClass('NB-active', !mark_scroll);
        $mark_read.toggleClass('NB-active', mark_scroll);
        $density_compact.toggleClass('NB-active', density == "compact");
        $density_comfortable.toggleClass('NB-active', density == "comfortable");
        $content_preview_title.toggleClass('NB-active', content_preview == '0' || content_preview == "title");
        $content_preview_1.toggleClass('NB-active', content_preview == "small");
        $content_preview_2.toggleClass('NB-active', content_preview == "1" || content_preview == "medium");
        $content_preview_3.toggleClass('NB-active', content_preview == "large");
        $image_preview_title.toggleClass('NB-active', image_preview == "0" || image_preview == "none");
        $image_preview_sl.toggleClass('NB-active', image_preview == "small-left");
        $image_preview_sr.toggleClass('NB-active', image_preview == "small-right");
        $image_preview_ll.toggleClass('NB-active', image_preview == "large-left");
        $image_preview_lr.toggleClass('NB-active', image_preview == "1" || image_preview == "large-right");
        this.$('.NB-options-feed-size li').removeClass('NB-active');
        this.$('.NB-options-feed-size .NB-options-feed-size-' + feed_size).addClass('NB-active');
        this.$('.NB-options-feed-font .NB-view-setting-option').removeClass('NB-active');
        this.$('.NB-options-feed-font .NB-view-setting-feed-font-' + feed_font).addClass('NB-active');

        var frequencies = [5, 15, 30, 60, 90];
        for (var f in frequencies) {
            var freq = frequencies[f];
            var $infrequent = this.$('.NB-view-setting-infrequent-' + freq);
            $infrequent.toggleClass('NB-active', infrequent == freq);
            $infrequent.text(infrequent == freq ? interpolate(gettext("< %(value_1)s/month"), {value_1: freq}, true) : freq);
        }

        if (this.options.on_dashboard) {
            this.options.on_dashboard.$(".NB-feedbar-options").addClass('NB-active');
            this.$('option[value="' + this.options.feed_id + '"]').attr('selected', true);
        } else {
            NEWSBLUR.app.story_titles_header.$(".NB-feedbar-options").addClass('NB-active');
        }

        // Update clustering UI
        this.update_clustering_ui();

        // Update date filter UI based on actual input values
        this.update_date_ui();

        // Update auto-mark-read UI
        this.update_auto_mark_read_ui();
    },

    // ==================
    // = Relevance order =
    // ==================

    // feed_options_popover.js: whether this list offers Relevance beside Newest first and Oldest
    // (common/relevance_order.js offers_relevance): one of the person's own sites or folders, All Site Stories or
    // Infrequent Site Stories, here or in a dashboard module.
    offers_relevance: function () {
        if (!NEWSBLUR.relevance_order) return false;
        var feed_id = this.options.feed_id || NEWSBLUR.reader.active_feed;
        return NEWSBLUR.relevance_order.offers_relevance(feed_id, NEWSBLUR.reader.flags, !!this.options.on_dashboard);
    },

    // feed_options_popover.js: the third segment. Without the plan it carries Premium Archive's small mark, in the
    // purple of the popover's other Premium Archive badges.
    make_relevance_segment: function () {
        var has_plan = NEWSBLUR.relevance_press.has_plan(NEWSBLUR.Globals);
        return $.make('li', { className: 'NB-view-setting-option NB-view-setting-order-relevance', role: "button" }, [
            $.make('span', { className: 'NB-view-setting-order-relevance-label' }, gettext('Relevance')),
            (!has_plan && $.make('span', { className: 'NB-relevance-plan-mark', title: gettext('Premium Archive') }, gettext('Archive')))
        ]);
    },

    // feed_options_popover.js: the order this list's last answer was served in, kept on its stories
    // (common/assetmodel.js take_relevance_answer): the open list's, or a dashboard module's own. Null before it
    // answers, and for a list that isn't the one open.
    served_order: function () {
        if (this.options.on_dashboard) {
            var dashboard_stories = this.options.on_dashboard.options && this.options.on_dashboard.options.dashboard_stories;
            return (dashboard_stories && dashboard_stories.served_order) || null;
        }
        if (String(this.options.feed_id) != String(NEWSBLUR.reader.active_feed)) return null;
        return NEWSBLUR.assets.stories.served_order || null;
    },

    // feed_options_popover.js: whether this list is a team folder or a team site, whose order is the team's and which
    // relevance ranks by the team's taste.
    relevance_on_team: function () {
        var feed_id = String(this.options.feed_id || NEWSBLUR.reader.active_feed || '').replace(/^feed:/, '');
        if (!NEWSBLUR.assets.team_folders) return false;
        if (/^\d+$/.test(feed_id)) return !!NEWSBLUR.assets.is_team_site(feed_id);
        if (feed_id.indexOf('river:') !== 0) return false;
        var folder = NEWSBLUR.assets.get_folder(feed_id.replace('river:', ''));
        return !!(folder && folder.team_folder && folder.team_folder());
    },

    // feed_options_popover.js: the line under the order control. With Relevance shown it says how the list is
    // ordered and links to what relevance has learned; on a team folder it adds that the order is the team's and
    // collapsed groups stay the person's own. Without the plan, after Relevance is chosen, it says what Relevance
    // is and offers Premium Archive. Any other order has no line.
    draw_relevance_line: function (shown) {
        var $line = this.$('.NB-relevance-order-line');
        if (!$line.length) return;
        $line.empty();
        var asking = shown != 'relevance' && this.relevance_upsell;
        this.$('.NB-view-setting-order-relevance').toggleClass('NB-relevance-asking', !!asking);
        if (shown == 'relevance') {
            $line.append($.make('div', { className: 'NB-relevance-order-note' }, [
                $.make('span', gettext('Most relevant first, and newest first inside each group.')),
                ' ',
                $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-learned-link' }, gettext('What relevance has learned'))
            ]));
            if (this.relevance_on_team()) {
                $line.append($.make('div', { className: 'NB-relevance-order-note NB-relevance-order-team' }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                    $.make('span', gettext('The order of a team folder is set for the whole team. Collapsed groups stay yours.'))
                ]));
            }
        } else if (asking) {
            $line.append($.make('div', { className: 'NB-relevance-upsell' }, [
                $.make('div', { className: 'NB-relevance-upsell-text' }, gettext('Relevance sorts this list into five groups, from highly relevant to not at all, learning from what you read, save and train.')),
                $.make('div', { className: 'NB-relevance-upsell-actions' }, [
                    $.make('button', { type: 'button', className: 'NB-relevance-button NB-relevance-button-plan NB-relevance-upgrade' }, gettext('Get Premium Archive'))
                ])
            ]));
        }
    },

    open_relevance_learned: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var scope = this.relevance_on_team() ? 'team' : 'personal';
        this.close(function () {
            NEWSBLUR.reader.open_relevance_modal({ scope: scope });
        });
    },

    // feed_options_popover.js: the upgrade dialog with Relevance's row highlighted under Premium Archive. Closing it
    // (Esc, its close button, or a click outside) brings this popover back with the offer still showing.
    open_relevance_upgrade: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var reopen = _.extend({}, this.create_options, { relevance_upsell: true });
        this.close(function () {
            NEWSBLUR.reader.open_premium_upgrade_modal({
                highlight_feature: 'relevance',
                on_closed: function () {
                    if ($(reopen.anchor).closest('body').length) NEWSBLUR.FeedOptionsPopover.create(reopen);
                }
            });
        });
    },

    update_auto_mark_read_ui: function () {
        var is_river = _.string.contains(this.options.feed_id, 'river:');
        var folder_title = is_river ? this.options.feed_id.replace('river:', '') : null;
        var feed = is_river ? null : NEWSBLUR.assets.get_feed(this.options.feed_id);

        if (!feed && !is_river) return;

        var $default = this.$('.NB-auto-mark-read-default');
        var $never = this.$('.NB-auto-mark-read-never');
        var $days = this.$('.NB-auto-mark-read-days');
        var $slider = this.$('.NB-auto-mark-read-slider');
        var $slider_value = this.$('.NB-auto-mark-read-slider-value');

        // Calculate the default/inherited value
        var site_wide_days = NEWSBLUR.Preferences.days_of_unread || 14;
        var default_days = site_wide_days;
        var default_source = gettext('site-wide');

        if (!is_river && feed) {
            var folders = NEWSBLUR.assets.get_feed_folders(feed.id);
            var feed_folder_title = folders && folders.length > 0 ? folders[0] : null;
            var folder_setting = feed_folder_title ? NEWSBLUR.assets.get_folder_auto_mark_read(feed_folder_title) : null;

            if (folder_setting !== null && folder_setting !== undefined) {
                default_days = folder_setting;
                default_source = feed_folder_title;
            }
        }

        // For non-archive users, just show Default as active
        if (!NEWSBLUR.Globals.is_archive) {
            $default.addClass('NB-active');
            $never.removeClass('NB-active');
            $days.removeClass('NB-active');
            var display_days = default_days === 0 ? 400 : default_days;
            $slider.val(display_days);
            this.update_slider_status_text($slider_value, 'default', default_days, default_source);
            this.update_slider_gradient($slider, display_days);
            return;
        }

        // Get current setting
        var auto_mark_days;
        if (is_river) {
            auto_mark_days = NEWSBLUR.assets.get_folder_auto_mark_read(folder_title);
        } else {
            auto_mark_days = feed.get('auto_mark_read_days');
        }

        // Clear all active states
        $default.removeClass('NB-active');
        $never.removeClass('NB-active');
        $days.removeClass('NB-active');

        var slider_value;
        var mode;

        if (auto_mark_days === null || auto_mark_days === undefined) {
            // Default mode - show inherited value on slider
            $default.addClass('NB-active');
            mode = 'default';
            slider_value = default_days === 0 ? 400 : default_days;
        } else if (auto_mark_days === 0) {
            // Never mode - slider at max
            $never.addClass('NB-active');
            mode = 'never';
            slider_value = 400;
        } else {
            // Days mode - show actual days
            $days.addClass('NB-active');
            mode = 'days';
            slider_value = auto_mark_days;
        }

        $slider.val(slider_value);
        this.update_slider_status_text($slider_value, mode, mode === 'days' ? auto_mark_days : default_days, default_source);
        this.update_slider_gradient($slider, slider_value);
    },

    update_slider_status_text: function ($element, mode, days, source) {
        var html = '';
        // feed_options_popover.js: source may be a folder title, so escape it before .html()
        source = _.escape(source);
        if (mode === 'default') {
            if (days === 0) {
                html = interpolate(gettext("Using default: <b>never</b> (from %(source)s)"), {source: source}, true);
            } else {
                html = interpolate(ngettext("Using default: <b>%(days)s day</b> (from %(source)s)", "Using default: <b>%(days)s days</b> (from %(source)s)", days), {days: days, source: source}, true);
            }
        } else if (mode === 'never') {
            html = gettext('Stories will <b>never</b> be marked as read');
        } else {
            html = interpolate(ngettext("Stories marked as read at <b>%(days)s day</b>", "Stories marked as read at <b>%(days)s days</b>", days), {days: days}, true);
        }
        $element.html(html);
    },

    update_slider_gradient: function ($slider, value) {
        var min = parseInt($slider.attr('min'), 10) || 1;
        var max = parseInt($slider.attr('max'), 10) || 400;
        var percent = ((value - min) / (max - min)) * 100;

        // Create gradient: blue for filled, light gray for unfilled, darker gray for "never" zone (366-400)
        var never_zone_start = ((365 - min) / (max - min)) * 100;

        if (value > 365) {
            // In never zone - all blue up to never zone, then purple for never
            $slider.css('background', 'linear-gradient(to right, #4a90d9 0%, #4a90d9 ' + never_zone_start + '%, #8b5cf6 ' + never_zone_start + '%, #8b5cf6 100%)');
        } else {
            // Normal days - blue up to value, gray for rest, purple for never zone
            $slider.css('background', 'linear-gradient(to right, #4a90d9 0%, #4a90d9 ' + percent + '%, #e0e0e0 ' + percent + '%, #e0e0e0 ' + never_zone_start + '%, #d4d0e8 ' + never_zone_start + '%, #d4d0e8 100%)');
        }
    },


    // ==========
    // = Events =
    // ==========

    change_view_setting: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $target = $(e.currentTarget);
        var options = {};

        if ($target.hasClass("NB-view-setting-order-newest")) {
            this.relevance_upsell = false;
            options = { order: 'newest' };
        } else if ($target.hasClass("NB-view-setting-order-oldest")) {
            this.relevance_upsell = false;
            options = { order: 'oldest' };
        } else if ($target.hasClass("NB-view-setting-order-relevance")) {
            // feed_options_popover.js: without the plan the order stays as it is and nothing is sent; the control
            // says what Relevance is and offers Premium Archive (common/relevance_order.js choose).
            var choice = NEWSBLUR.relevance_order.choose('relevance', NEWSBLUR.Globals);
            if (choice.upsell) {
                this.relevance_upsell = true;
                this.show_correct_feed_view_options_in_menu();
                return;
            }
            options = { order: choice.save };
        } else if ($target.hasClass("NB-view-setting-dashboardcount-5")) {
            options = { dashboard_count: 5 };
        } else if ($target.hasClass("NB-view-setting-dashboardcount-10")) {
            options = { dashboard_count: 10 };
        } else if ($target.hasClass("NB-view-setting-dashboardcount-15")) {
            options = { dashboard_count: 15 };
        } else if ($target.hasClass("NB-view-setting-dashboardcount-20")) {
            options = { dashboard_count: 20 };
        } else if ($target.hasClass("NB-view-setting-readfilter-all")) {
            options = { read_filter: 'all' };
        } else if ($target.hasClass("NB-view-setting-readfilter-unread")) {
            options = { read_filter: 'unread' };
        } else if ($target.hasClass("NB-view-setting-markscroll-unread")) {
            NEWSBLUR.assets.preference('mark_read_on_scroll_titles', false);
        } else if ($target.hasClass("NB-view-setting-markscroll-read")) {
            NEWSBLUR.assets.preference('mark_read_on_scroll_titles', true);
        } else if ($target.hasClass("NB-view-setting-density-compact")) {
            NEWSBLUR.assets.preference('density', "compact");
            NEWSBLUR.reader.apply_story_styling();
        } else if ($target.hasClass("NB-view-setting-density-comfortable")) {
            NEWSBLUR.assets.preference('density', "comfortable");
            NEWSBLUR.reader.apply_story_styling();
        } else if ($target.hasClass("NB-view-setting-contentpreview-title")) {
            NEWSBLUR.assets.preference('show_content_preview', "title");
            NEWSBLUR.reader.apply_story_styling(true);
        } else if ($target.hasClass("NB-view-setting-contentpreview-small")) {
            NEWSBLUR.assets.preference('show_content_preview', "small");
            NEWSBLUR.reader.apply_story_styling(true);
        } else if ($target.hasClass("NB-view-setting-contentpreview-medium")) {
            NEWSBLUR.assets.preference('show_content_preview', "medium");
            NEWSBLUR.reader.apply_story_styling(true);
        } else if ($target.hasClass("NB-view-setting-contentpreview-large")) {
            NEWSBLUR.assets.preference('show_content_preview', "large");
            NEWSBLUR.reader.apply_story_styling(true);
        } else if ($target.hasClass("NB-view-setting-imagepreview-none")) {
            NEWSBLUR.assets.preference('image_preview', "none");
            NEWSBLUR.reader.apply_story_styling(true);
        } else if ($target.hasClass("NB-view-setting-imagepreview-small-left")) {
            NEWSBLUR.assets.preference('image_preview', "small-left");
            NEWSBLUR.reader.apply_story_styling(true);
        } else if ($target.hasClass("NB-view-setting-imagepreview-small-right")) {
            NEWSBLUR.assets.preference('image_preview', "small-right");
            NEWSBLUR.reader.apply_story_styling(true);
        } else if ($target.hasClass("NB-view-setting-imagepreview-large-left")) {
            NEWSBLUR.assets.preference('image_preview', "large-left");
            NEWSBLUR.reader.apply_story_styling(true);
        } else if ($target.hasClass("NB-view-setting-imagepreview-large-right")) {
            NEWSBLUR.assets.preference('image_preview', "large-right");
            NEWSBLUR.reader.apply_story_styling(true);
        } else if ($target.hasClass("NB-view-setting-infrequent-5")) {
            NEWSBLUR.assets.preference('infrequent_stories_per_month', 5);
            this.reload_feed();
        } else if ($target.hasClass("NB-view-setting-infrequent-15")) {
            NEWSBLUR.assets.preference('infrequent_stories_per_month', 15);
            this.reload_feed();
        } else if ($target.hasClass("NB-view-setting-infrequent-30")) {
            NEWSBLUR.assets.preference('infrequent_stories_per_month', 30);
            this.reload_feed();
        } else if ($target.hasClass("NB-view-setting-infrequent-60")) {
            NEWSBLUR.assets.preference('infrequent_stories_per_month', 60);
            this.reload_feed();
        } else if ($target.hasClass("NB-view-setting-infrequent-90")) {
            NEWSBLUR.assets.preference('infrequent_stories_per_month', 90);
            this.reload_feed();
        } else if ($target.hasClass("NB-options-feed-size-xs")) {
            this.update_feed_font_size('xs');
        } else if ($target.hasClass("NB-options-feed-size-s")) {
            this.update_feed_font_size('s');
        } else if ($target.hasClass("NB-options-feed-size-m")) {
            this.update_feed_font_size('m');
        } else if ($target.hasClass("NB-options-feed-size-l")) {
            this.update_feed_font_size('l');
        } else if ($target.hasClass("NB-options-feed-size-xl")) {
            this.update_feed_font_size('xl');
        } else if ($target.hasClass("NB-view-setting-feed-font-whitney")) {
            this.update_feed_font('whitney');
        } else if ($target.hasClass("NB-view-setting-feed-font-lucida")) {
            this.update_feed_font('lucida');
        } else if ($target.hasClass("NB-view-setting-feed-font-gotham")) {
            this.update_feed_font('gotham');
        }

        if (NEWSBLUR.reader.flags.search) {
            options.search = NEWSBLUR.reader.flags.search;
        }
        // Preserve date filters when changing view settings
        if (NEWSBLUR.reader.flags.date_filter_start) {
            options.date_filter_start = NEWSBLUR.reader.flags.date_filter_start;
        }
        if (NEWSBLUR.reader.flags.date_filter_end) {
            options.date_filter_end = NEWSBLUR.reader.flags.date_filter_end;
        }
        this.update_feed(options);
        this.show_correct_feed_view_options_in_menu();
    },

    update_feed_font_size: function (setting) {
        NEWSBLUR.assets.preference('feed_size', setting);
        NEWSBLUR.reader.apply_story_styling();
    },

    update_feed_font: function (setting) {
        NEWSBLUR.assets.preference('feed_font', setting);
        NEWSBLUR.reader.apply_story_styling();
    },

    update_feed: function (setting) {
        var options = {};
        var changed = NEWSBLUR.assets.view_setting(this.options.feed_id, setting);
        if (setting.date_filter_start || setting.date_filter_end) {
            options.date_filter_start = setting.date_filter_start;
            options.date_filter_end = setting.date_filter_end;
        } else if (!changed) {
            return;
        }

        this.reload_feed(options);
    },

    reload_feed: function (options) {
        options = options || {};

        // Preserve date filters by default unless explicitly cleared
        if (!options.hasOwnProperty('date_filter_start') && NEWSBLUR.reader.flags.date_filter_start) {
            options.date_filter_start = NEWSBLUR.reader.flags.date_filter_start;
        }
        if (!options.hasOwnProperty('date_filter_end') && NEWSBLUR.reader.flags.date_filter_end) {
            options.date_filter_end = NEWSBLUR.reader.flags.date_filter_end;
        }

        if (this.options.on_dashboard) {
            this.options.on_dashboard.initialize();
        } else {
            NEWSBLUR.reader.reload_feed(options);
        }
    },

    open_site_settings: function () {
        this.close(function () {
            NEWSBLUR.reader.open_feed_exception_modal();
        });
    },

    open_site_statistics: function () {
        this.close(function () {
            console.log(["stats"]);
            NEWSBLUR.reader.open_feed_statistics_modal();
        });
    },

    open_notifications: function () {
        this.close(_.bind(function () {
            NEWSBLUR.reader.open_notifications_modal(this.options.feed_id);
        }, this));
    },

    open_team_notifications: function () {
        var feed_id = this.options.feed_id || NEWSBLUR.reader.active_feed;
        this.close(function () {
            NEWSBLUR.reader.open_team_notifications('feed', feed_id, NEWSBLUR.reader.team_menu_place('feed', feed_id, null));
        });
    },

    // feed_options_popover.js: a rule's link out of the popover (views/team_notify_yours_view.js open_rule) closes it
    // first.
    leave_for_team: function (open) {
        this.close(open);
    },

    open_auto_mark_read: function () {
        var is_river = _.string.contains(this.options.feed_id, 'river:');
        var folder_title = is_river ? this.options.feed_id.replace('river:', '') : null;

        this.close(_.bind(function () {
            if (is_river) {
                NEWSBLUR.reader.open_feed_exception_modal(folder_title, {
                    folder_title: folder_title,
                    scroll_to_auto_mark_read: true
                });
            } else {
                NEWSBLUR.reader.open_feed_exception_modal(this.options.feed_id, { scroll_to_auto_mark_read: true });
            }
        }, this));
    },

    open_premium_modal: function (e) {
        e.preventDefault();
        e.stopPropagation();
        // feed_options_popover.js: Highlight the archive feature line that matches
        // the upgrade notice that was clicked (auto-read, date filter, or clustering).
        var $notice = $(e.currentTarget);
        var highlight_feature = null;
        if ($notice.hasClass('NB-auto-mark-read-upgrade-notice')) {
            highlight_feature = 'auto-mark-read';
        } else if ($notice.hasClass('NB-date-filter-upgrade-notice')) {
            highlight_feature = 'date-filter';
        } else if ($notice.hasClass('NB-clustering-upgrade-notice')) {
            highlight_feature = 'clustering';
        }
        this.close(_.bind(function () {
            NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: highlight_feature });
        }, this));
    },

    change_auto_mark_read_setting: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $target = $(e.currentTarget);
        var value = $target.data('value');
        var $slider = this.$('.NB-auto-mark-read-slider');
        var $slider_value = this.$('.NB-auto-mark-read-slider-value');

        // Calculate default values for slider positioning
        var site_wide_days = NEWSBLUR.Preferences.days_of_unread || 14;
        var default_days = site_wide_days;
        var default_source = gettext('site-wide');

        var is_river = _.string.contains(this.options.feed_id, 'river:');
        var folder_title = is_river ? this.options.feed_id.replace('river:', '') : null;
        var feed = is_river ? null : NEWSBLUR.assets.get_feed(this.options.feed_id);

        if (!is_river && feed) {
            var folders = NEWSBLUR.assets.get_feed_folders(feed.id);
            var feed_folder_title = folders && folders.length > 0 ? folders[0] : null;
            var folder_setting = feed_folder_title ? NEWSBLUR.assets.get_folder_auto_mark_read(feed_folder_title) : null;
            if (folder_setting !== null && folder_setting !== undefined) {
                default_days = folder_setting;
                default_source = feed_folder_title;
            }
        }

        if (!NEWSBLUR.Globals.is_archive) {
            // Snap back to default and flash the upgrade notice
            if (value !== 'default') {
                this.$('.NB-auto-mark-read-option').removeClass('NB-active');
                this.$('.NB-auto-mark-read-default').addClass('NB-active');
                this.flash_upgrade_notice();
            }
            return;
        }

        if (!feed && !is_river) return;

        // Update UI immediately
        this.$('.NB-auto-mark-read-option').removeClass('NB-active');
        $target.addClass('NB-active');

        var days = null;
        var slider_value;

        if (value === 'default') {
            days = null;
            slider_value = default_days === 0 ? 400 : default_days;
            this.update_slider_status_text($slider_value, 'default', default_days, default_source);
        } else if (value === 'never') {
            days = 0;
            slider_value = 400;
            this.update_slider_status_text($slider_value, 'never', 0, default_source);
        } else if (value === 'days') {
            var current_slider = parseInt($slider.val(), 10);
            // If slider is in never zone, default to 30 days
            days = current_slider > 365 ? 30 : current_slider;
            slider_value = days;
            this.update_slider_status_text($slider_value, 'days', days, default_source);
        }

        $slider.val(slider_value);
        this.update_slider_gradient($slider, slider_value);

        if (is_river) {
            this.save_folder_auto_mark_read(folder_title, days);
        } else {
            this.save_auto_mark_read(feed, days);
        }
    },

    on_auto_mark_read_slider_input: function (e) {
        var $slider = $(e.currentTarget);
        var slider_val = parseInt($slider.val(), 10);
        var $slider_value = this.$('.NB-auto-mark-read-slider-value');

        // Determine if we're in the "never" zone (366+)
        var is_never = slider_val > 365;
        var days = is_never ? 0 : slider_val;

        // Update gradient
        this.update_slider_gradient($slider, slider_val);

        // Calculate default source for status text
        var site_wide_days = NEWSBLUR.Preferences.days_of_unread || 14;
        var default_source = gettext('site-wide');

        if (!NEWSBLUR.Globals.is_archive) {
            // Let them see the slider move but snap back after a moment
            if (this._slider_snap_timer) {
                clearTimeout(this._slider_snap_timer);
            }
            this._slider_snap_timer = setTimeout(_.bind(function () {
                var default_days = site_wide_days;
                var snap_val = default_days === 0 ? 400 : default_days;
                $slider.val(snap_val);
                this.update_slider_status_text($slider_value, 'default', default_days, default_source);
                this.update_slider_gradient($slider, snap_val);
                this.$('.NB-auto-mark-read-option').removeClass('NB-active');
                this.$('.NB-auto-mark-read-default').addClass('NB-active');
                this.flash_upgrade_notice();
            }, this), 150);
            // Still update text while dragging
            if (is_never) {
                this.update_slider_status_text($slider_value, 'never', 0, default_source);
            } else {
                this.update_slider_status_text($slider_value, 'days', slider_val, default_source);
            }
            return;
        }

        var is_river = _.string.contains(this.options.feed_id, 'river:');
        var folder_title = is_river ? this.options.feed_id.replace('river:', '') : null;
        var feed = is_river ? null : NEWSBLUR.assets.get_feed(this.options.feed_id);

        // Auto-select appropriate option based on slider position
        this.$('.NB-auto-mark-read-option').removeClass('NB-active');
        if (is_never) {
            this.$('.NB-auto-mark-read-never').addClass('NB-active');
            this.update_slider_status_text($slider_value, 'never', 0, default_source);
        } else {
            this.$('.NB-auto-mark-read-days').addClass('NB-active');
            this.update_slider_status_text($slider_value, 'days', slider_val, default_source);
        }

        // Debounce the save
        if (this._auto_mark_read_timer) {
            clearTimeout(this._auto_mark_read_timer);
        }
        this._auto_mark_read_timer = setTimeout(_.bind(function () {
            if (is_river) {
                this.save_folder_auto_mark_read(folder_title, days);
            } else {
                this.save_auto_mark_read(feed, days);
            }
        }, this), 300);
    },

    update_clustering_ui: function () {
        var clustering_enabled = NEWSBLUR.assets.preference('story_clustering');
        var cluster_mark_read = NEWSBLUR.assets.preference('cluster_mark_read');
        var cluster_preview_style = NEWSBLUR.assets.preference('cluster_preview_style') || 'single_line';
        // feed_options_popover.js: Default to "related" (title + related) to
        // preserve the behavior existing users saw before the toggle landed.
        var cluster_mode = NEWSBLUR.assets.preference('cluster_mode') || 'related';

        // Default to true for all users
        if (clustering_enabled === undefined || clustering_enabled === null) {
            clustering_enabled = true;
        }
        if (cluster_mark_read === undefined || cluster_mark_read === null || !NEWSBLUR.Globals.is_archive) {
            cluster_mark_read = false;
        }

        this.$('.NB-clustering-enabled-on').toggleClass('NB-active', !!clustering_enabled);
        this.$('.NB-clustering-enabled-off').toggleClass('NB-active', !clustering_enabled);
        this.$('.NB-clustering-mode-title').toggleClass('NB-active', cluster_mode === 'title');
        this.$('.NB-clustering-mode-related').toggleClass('NB-active', cluster_mode !== 'title');
        this.$('.NB-clustering-preview-single').toggleClass('NB-active', cluster_preview_style === 'single_line');
        this.$('.NB-clustering-preview-expanded').toggleClass('NB-active', cluster_preview_style === 'expanded');
        this.$('.NB-clustering-read-on').toggleClass('NB-active', !!cluster_mark_read);
        this.$('.NB-clustering-read-off').toggleClass('NB-active', !cluster_mark_read);

        // Fade the mode, preview and mark-read sections when clustering is disabled
        this.$('.NB-clustering-mode-section').toggleClass('NB-disabled', !clustering_enabled);
        this.$('.NB-clustering-preview-section').toggleClass('NB-disabled', !clustering_enabled);
        this.$('.NB-clustering-read-section').toggleClass('NB-disabled', !clustering_enabled);
    },

    change_clustering_setting: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $target = $(e.currentTarget);
        var setting = $target.data('setting');
        var value = $target.data('value');

        if (!NEWSBLUR.Globals.is_archive && setting === 'cluster_mark_read') {
            this.flash_clustering_upgrade_notice();
            return;
        }

        // cluster_preview_style and cluster_mode use string values, others use booleans
        if (setting === 'cluster_preview_style' || setting === 'cluster_mode') {
            NEWSBLUR.assets.preference(setting, value);
        } else {
            var bool_value = value === 'true' || value === true;
            NEWSBLUR.assets.preference(setting, bool_value);
        }

        // Update UI
        this.update_clustering_ui();

        // Reload feed to apply clustering, preview style, or mode changes
        if (setting === 'story_clustering' || setting === 'cluster_preview_style' || setting === 'cluster_mode') {
            this.reload_feed();
        }
    },

    flash_clustering_upgrade_notice: function () {
        var $notice = this.$('.NB-clustering-upgrade-notice');
        $notice.addClass('NB-flash');
        setTimeout(function () {
            $notice.removeClass('NB-flash');
        }, 600);
    },

    flash_upgrade_notice: function () {
        var $notice = this.$('.NB-auto-mark-read-upgrade-notice');
        $notice.addClass('NB-flash');
        setTimeout(function () {
            $notice.removeClass('NB-flash');
        }, 600);
    },

    flash_date_filter_upgrade_notice: function () {
        var $notice = this.$('.NB-date-filter-upgrade-notice');
        $notice.addClass('NB-flash');
        setTimeout(function () {
            $notice.removeClass('NB-flash');
        }, 600);
    },

    save_auto_mark_read: function (feed, days) {
        NEWSBLUR.assets.save_feed_auto_mark_read(feed.id, days, function () {
            feed.set('auto_mark_read_days', days);
            // Refresh feed to recalculate unread counts, then reload feed after refresh completes
            NEWSBLUR.reader.force_feeds_refresh(function () {
                NEWSBLUR.reader.reload_feed();
            }, false, feed.id);
        });
    },

    save_folder_auto_mark_read: function (folder_title, days) {
        NEWSBLUR.assets.save_folder_auto_mark_read(folder_title, days, function () {
            // Refresh all feeds in the folder to update unread counts, then reload
            var folder = NEWSBLUR.assets.get_folder(folder_title);
            if (folder) {
                var feed_ids = folder.feed_ids_in_folder();
                NEWSBLUR.reader.force_feeds_refresh(function () {
                    NEWSBLUR.reader.reload_feed();
                }, false, feed_ids);
            } else {
                NEWSBLUR.reader.reload_feed();
            }
        });
    },

    add_dashboard_module: function (side) {
        var count = NEWSBLUR.assets.dashboard_rivers.side(side).length;
        var folder_names = NEWSBLUR.assets.folders.child_folder_names();
        var random_feed = "river:";
        if (folder_names.length) {
            random_feed = "river:" + folder_names[_.random(folder_names.length)];;
        }
        NEWSBLUR.assets.save_dashboard_river(random_feed, side, count, _.bind(function () {
            NEWSBLUR.reader.load_dashboard_rivers(true);
            this.close();
        }, this), function (e) {
            console.log(['Error saving dashboard river', e]);
        });
    },

    add_dashboard_module_left: function () {
        this.add_dashboard_module("left");
    },

    add_dashboard_module_right: function () {
        this.add_dashboard_module("right");
    },

    remove_dashboard_module: function () {
        var river_id = this.options.feed_id;
        var river_side = this.options.river_side;
        var river_order = this.options.river_order;
        NEWSBLUR.assets.remove_dashboard_river(river_id, river_side, river_order, _.bind(function () {
            NEWSBLUR.reader.load_dashboard_rivers(true);
            this.close();
        }, this), function (e) {
            console.log(['Error saving dashboard river', e]);
        });
    },

    change_feed: function () {
        var feed_id = this.$(".NB-modal-feed-chooser").val();
        console.log(['Changing feed', feed_id])
        this.options.on_dashboard.model.change_feed(feed_id);
        this.close();
    },

    debounced_change_date_range: function () {
        // Debounce the date range change to avoid hammering the server
        if (this._date_range_debounce_timer) {
            clearTimeout(this._date_range_debounce_timer);
        }

        this._date_range_debounce_timer = setTimeout(_.bind(function () {
            this.change_date_range();
        }, this), 500);
    },

    on_date_input_blur: function () {
        // When user blurs the input, immediately apply the change
        // but only if the value is different from what was last processed
        var start_date = this.$('.NB-date-start').val() || '';
        var end_date = this.$('.NB-date-end').val() || '';

        if (start_date !== this.cached_date_filter_start || end_date !== this.cached_date_filter_end) {
            // Cancel any pending debounced update
            if (this._date_range_debounce_timer) {
                clearTimeout(this._date_range_debounce_timer);
                this._date_range_debounce_timer = null;
            }
            this.change_date_range();
        }
    },

    change_date_range: function () {
        if (!NEWSBLUR.Globals.is_archive) {
            this.$('.NB-date-start').val('');
            this.$('.NB-date-end').val('');
            this.flash_date_filter_upgrade_notice();
            return;
        }

        var start_date = this.$('.NB-date-start').val();
        var end_date = this.$('.NB-date-end').val();

        // Validate date range
        if (start_date && end_date) {
            var start = new Date(start_date);
            var end = new Date(end_date);

            if (start > end) {
                // Invalid range: start date is after end date
                console.log('Invalid date range: Start date must be before or equal to end date.');
                return;
            }
        }

        // Update cached state
        this.cached_date_filter_start = start_date || '';
        this.cached_date_filter_end = end_date || '';

        var options = {
            date_filter_start: start_date || null,
            date_filter_end: end_date || null
        };

        this.update_feed(options);
        // Update segmented controls to reflect whether the manual date matches a preset
        this.update_date_ui();
    },

    clear_date_range: function () {
        if (!NEWSBLUR.Globals.is_archive) {
            this.flash_date_filter_upgrade_notice();
            return;
        }

        this.$('.NB-date-start').val('');
        this.$('.NB-date-end').val('');

        // Reset cached state
        this.cached_date_filter_start = '';
        this.cached_date_filter_end = '';

        // Explicitly clear date filters
        this.reload_feed({
            date_filter_start: null,
            date_filter_end: null
        });
        this.update_date_ui();
    },

    change_date_filter_duration: function (e) {
        e.preventDefault();
        e.stopPropagation();

        if (!NEWSBLUR.Globals.is_archive) {
            this.$('.NB-date-start').val('');
            this.$('.NB-date-end').val('');
            this.flash_date_filter_upgrade_notice();
            return;
        }

        var $target = $(e.currentTarget);
        var options = {};

        if ($target.hasClass("NB-date-filter-start-1day")) {
            var one_day_ago = this.get_date_string(1);
            options = {
                date_filter_start: one_day_ago,
                date_filter_end: null
            };
            this.$('.NB-date-start').val(one_day_ago);
            this.$('.NB-date-end').val('');
        } else if ($target.hasClass("NB-date-filter-start-1week")) {
            var one_week_ago = this.get_date_string(7);
            options = {
                date_filter_start: one_week_ago,
                date_filter_end: null
            };
            this.$('.NB-date-start').val(one_week_ago);
            this.$('.NB-date-end').val('');
        } else if ($target.hasClass("NB-date-filter-start-1month")) {
            var one_month_ago = this.get_date_string(30);
            options = {
                date_filter_start: one_month_ago,
                date_filter_end: null
            };
            this.$('.NB-date-start').val(one_month_ago);
            this.$('.NB-date-end').val('');
        } else if ($target.hasClass("NB-date-filter-start-1year")) {
            var one_year_ago = this.get_date_string(365);
            options = {
                date_filter_start: one_year_ago,
                date_filter_end: null
            };
            this.$('.NB-date-start').val(one_year_ago);
            this.$('.NB-date-end').val('');
        } else if ($target.hasClass("NB-date-filter-end-1day")) {
            var one_day_ago = this.get_date_string(1);
            options = {
                date_filter_start: null,
                date_filter_end: one_day_ago
            };
            this.$('.NB-date-start').val('');
            this.$('.NB-date-end').val(one_day_ago);
        } else if ($target.hasClass("NB-date-filter-end-1week")) {
            var one_week_ago = this.get_date_string(7);
            options = {
                date_filter_start: null,
                date_filter_end: one_week_ago
            };
            this.$('.NB-date-start').val('');
            this.$('.NB-date-end').val(one_week_ago);
        } else if ($target.hasClass("NB-date-filter-end-1month")) {
            var one_month_ago = this.get_date_string(30);
            options = {
                date_filter_start: null,
                date_filter_end: one_month_ago
            };
            this.$('.NB-date-start').val('');
            this.$('.NB-date-end').val(one_month_ago);
        } else if ($target.hasClass("NB-date-filter-end-1year")) {
            var one_year_ago = this.get_date_string(365);
            options = {
                date_filter_start: null,
                date_filter_end: one_year_ago
            };
            this.$('.NB-date-start').val('');
            this.$('.NB-date-end').val(one_year_ago);
        }

        // Update cached state to match the new values
        this.cached_date_filter_start = this.$('.NB-date-start').val() || '';
        this.cached_date_filter_end = this.$('.NB-date-end').val() || '';

        this.update_feed(options);
        this.update_date_ui();
    },

    get_date_string: function (days_ago) {
        var today = new Date();
        var one_day = 24 * 60 * 60 * 1000; // milliseconds in one day
        var past_date = new Date(today.getTime() - days_ago * one_day);
        var formatted_date = past_date.toISOString().split('T')[0];
        return formatted_date;
    },

    is_date_filter_for_days: function (date_filter, days) {
        if (!date_filter) return false;

        var target_date = this.get_date_string(days);
        return date_filter === target_date;
    }

});
