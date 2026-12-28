NEWSBLUR.FeedOptionsPopover = NEWSBLUR.ReaderPopover.extend({

    className: "NB-filter-popover",

    options: {
        'width': 356,
        'anchor': '.NB-feedbar-options',
        'placement': 'bottom right',
        'offset': {
            top: 18,
            left: -110
        },
        'overlay_top': true,
        'popover_class': 'NB-filter-popover-container',
        'show_markscroll': true,
        'show_readfilter': true,
        'show_order': true
    },

    events: {
        "click .NB-view-setting-option": "change_view_setting",
        "click .NB-filter-popover-appearance-row": "open_style_menu",
        "keydown .NB-filter-popover-appearance-row": "handle_appearance_keydown",
        "click .NB-filter-popover-filter-icon": "open_site_settings",
        "click .NB-filter-popover-stats-icon": "open_site_statistics",
        "click .NB-fp-stats-strip": "open_site_statistics",
        "keydown .NB-fp-stats-strip": "handle_stats_keydown",
        "click .NB-filter-popover-notifications-icon": "open_notifications",
        "click .NB-feedbar-options-team-notifications": "open_team_notifications",
        "click .NB-filter-popover-auto-mark-read-icon": "open_auto_mark_read",
        "click .NB-filter-popover-dashboard-add-module-left": "add_dashboard_module_left",
        "click .NB-filter-popover-dashboard-add-module-right": "add_dashboard_module_right",
        "click .NB-filter-popover-dashboard-remove-module": "remove_dashboard_module",
        "keydown .NB-filter-popover-manage-button": "handle_manage_button_keydown",
        "keydown .NB-fp-icon-btn": "handle_icon_btn_keydown",
        "click .NB-fp-disclosure-btn": "toggle_disclosure",
        "keydown .NB-fp-disclosure-btn": "handle_disclosure_keydown",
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

    // feed_options_popover.js: monochrome 16px SVG glyphs for the Compact Inspector popover.
    ICONS: {
        add_left: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="4.5" height="10" rx="1"/><path d="M10.5 5.5v5M8 8h5"/></svg>',
        add_right: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="9.5" y="3" width="4.5" height="10" rx="1"/><path d="M5.5 5.5v5M3 8h5"/></svg>',
        trash: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4.5h10M6 4.5V3.2h4v1.3M4.5 4.5l.7 8.3h5.6l.7-8.3"/></svg>',
        hash: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M6 2.5L4.8 13.5M11.2 2.5L10 13.5M2.5 6h11M2 10h11"/></svg>',
        filter: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="6.2" cy="8" r="3.6"/><circle cx="9.8" cy="8" r="3.6"/></svg>',
        sort: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M3 4.5h10M3 8h7M3 11.5h4.5"/></svg>',
        frequency: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2 10.5h2.5l1.7-5 2.6 7 1.8-4.5H14"/></svg>',
        calendar: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="2.2" y="3.2" width="11.6" height="10.6" rx="1.8"/><path d="M2.2 6.5h11.6M5.5 2v2.2M10.5 2v2.2"/></svg>',
        clock: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="8" r="5.8"/><path d="M8 4.8V8l2.2 1.6"/></svg>',
        bell: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4.2 10.5V7a3.8 3.8 0 0 1 7.6 0v3.5l1.2 1.5H3l1.2-1.5zM6.6 13.3a1.6 1.6 0 0 0 2.8 0"/></svg>',
        stats: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M3 13V8.5M6.5 13V5.5M10 13V7M13.5 13V3.5"/></svg>',
        gear: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="8" cy="8" r="2.2"/><path d="M8 2.2v1.4M8 12.4v1.4M2.2 8h1.4M12.4 8h1.4M3.9 3.9l1 1M11.1 11.1l1 1M12.1 3.9l-1 1M4.9 11.1l-1 1"/></svg>',
        scroll: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3v10M5.2 10.2L8 13l2.8-2.8"/></svg>',
        layers: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2.5L2.5 5.5 8 8.5l5.5-3L8 2.5zM2.5 8.5L8 11.5l5.5-3M2.5 11.2L8 14l5.5-2.8"/></svg>',
        chevron: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M6.2 4.2L10 8l-3.8 3.8"/></svg>'
    },

    make_icon: function (name, extra_class) {
        var svg = this.ICONS[name] || '';
        var cls = 'NB-fp-icon NB-fp-icon-' + name + (extra_class ? ' ' + extra_class : '');
        return $.make('span', { className: cls, 'aria-hidden': 'true' }, svg);
    },

    make_site_stats_strip: function (feed) {
        var primary = [];
        var num_subs = feed.get('num_subscribers');
        var avg = feed.get('average_stories_per_month');
        var archive_count = feed.get('archive_count');
        var is_push = !!feed.get('is_push');
        var updated = feed.get('updated');
        var min_to_decay = feed.get('min_to_decay');

        if (num_subs !== undefined && num_subs !== null) {
            primary.push($.make('span', {
                className: 'NB-fp-stat-item NB-stat-subscribers',
                title: interpolate(ngettext("%(count)s subscriber", "%(count)s subscribers", num_subs), { count: Inflector.commas(num_subs) }, true)
            }, [
                $.make('b', Inflector.commas(num_subs)),
                ' ' + ngettext('sub', 'subs', num_subs)
            ]));
        }
        if (avg) {
            primary.push($.make('span', {
                className: 'NB-fp-stat-item NB-stat-average',
                title: interpolate(ngettext("%(count)s story per month", "%(count)s stories per month", avg), { count: Inflector.commas(avg) }, true)
            }, [
                $.make('b', Inflector.commas(avg)),
                gettext('/mo')
            ]));
        }
        if (archive_count) {
            primary.push($.make('span', {
                className: 'NB-fp-stat-item NB-stat-archive-count',
                title: interpolate(ngettext("%(count)s story in archive", "%(count)s stories in archive", archive_count), { count: Inflector.commas(archive_count) }, true)
            }, [
                $.make('b', Inflector.commas(archive_count)),
                ' ' + gettext('archive')
            ]));
        }

        var secondary = [];
        if (updated) {
            secondary.push($.make('span', { className: 'NB-fp-stat-item NB-stat-updated' },
                interpolate(gettext("Updated %(value_1)s ago"), { value_1: updated }, true)));
        }
        if (min_to_decay) {
            secondary.push($.make('span', { className: 'NB-fp-stat-item NB-stat-decay' },
                interpolate(gettext("Every %(value_1)s"), { value_1: NEWSBLUR.utils.calculate_update_interval(min_to_decay) }, true)));
        }

        return $.make('div', {
            className: 'NB-fp-stats-strip',
            role: 'button',
            tabindex: 0,
            title: gettext('Open site statistics')
        }, [
            $.make('div', { className: 'NB-fp-stats-primary' }, [
                $.make('div', { className: 'NB-fp-stats-metrics' }, primary),
                (is_push && $.make('span', {
                    className: 'NB-fp-live-pill NB-stat-realtime',
                    title: gettext("Stories arrive in real-time")
                }, [
                    $.make('span', { className: 'NB-fp-live-dot', 'aria-hidden': 'true' }),
                    gettext('Live')
                ]))
            ]),
            (secondary.length > 0 && $.make('div', { className: 'NB-fp-stats-secondary' }, secondary))
        ]);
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
        var active_dates = this.get_active_date_filters();
        this.cached_date_filter_start = active_dates.start || '';
        this.cached_date_filter_end = active_dates.end || '';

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
        var is_timeless = NEWSBLUR.reader.is_timeless_feed(this.options.feed_id);
        var auto_mark_scope = this.get_auto_mark_read_scope();
        var is_archive = !!(NEWSBLUR.Globals && NEWSBLUR.Globals.is_archive);
        var active_dates = this.get_active_date_filters();
        var has_date_filter = !!(active_dates.start || active_dates.end);
        var appearance_area = this.options.on_dashboard && NEWSBLUR.Appearance ?
            NEWSBLUR.Appearance.active_linear_area() :
            null;
        var appearance_summary = NEWSBLUR.Appearance && NEWSBLUR.Appearance.titles_summary ?
            NEWSBLUR.Appearance.titles_summary(appearance_area, {
                on_dashboard: !!this.options.on_dashboard,
                feed_id: this.options.feed_id
            }) :
            null;

        NEWSBLUR.ReaderPopover.prototype.render.call(this);

        this.$el.html($.make('div', { className: 'NB-fp-inspector' }, [
            (this.options.on_dashboard && $.make('div', { className: 'NB-fp-section NB-fp-section-dashboard' }, [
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
                    $.make('div', {
                        className: 'NB-filter-popover-manage-button NB-filter-popover-dashboard-add-module-left',
                        role: 'button',
                        tabindex: 0,
                        title: gettext("Add story list to left")
                    }, [
                        this.make_icon('add_left'),
                        $.make('span', { className: 'NB-text' }, gettext("Insert left"))
                    ]),
                    $.make('div', {
                        className: 'NB-filter-popover-manage-button NB-filter-popover-dashboard-add-module-right',
                        role: 'button',
                        tabindex: 0,
                        title: gettext("Add story list to right")
                    }, [
                        this.make_icon('add_right'),
                        $.make('span', { className: 'NB-text' }, gettext("Insert right"))
                    ]),
                    $.make('div', {
                        className: 'NB-filter-popover-manage-button NB-filter-popover-dashboard-remove-module',
                        role: 'button',
                        tabindex: 0,
                        title: gettext("Remove this list"),
                        'aria-label': gettext("Remove this list")
                    }, [
                        this.make_icon('trash')
                    ])
                ])
            ])),
            $.make('div', { className: 'NB-fp-section NB-fp-section-filter' }, [
                $.make('div', { className: 'NB-fp-section-head' }, [
                    $.make('div', { className: 'NB-fp-section-label' }, gettext('Filter')),
                    (is_feed && $.make('div', {
                        className: 'NB-fp-icon-btn NB-filter-popover-filter-icon',
                        role: 'button',
                        tabindex: 0,
                        title: gettext('Site settings'),
                        'aria-label': gettext('Site settings')
                    }, [this.make_icon('gear')]))
                ]),
                (this.options.on_dashboard && $.make('div', { className: 'NB-fp-row NB-fp-row-dashboardcount' }, [
                    $.make('div', { className: 'NB-fp-row-label' }, [
                        this.make_icon('hash'),
                        $.make('span', gettext('Count'))
                    ]),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-dashboardcount' }, [
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-dashboardcount-5 NB-active', role: "button" }, '5'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-dashboardcount-10', role: "button" }, '10'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-dashboardcount-15', role: "button" }, '15'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-dashboardcount-20', role: "button" }, '20')
                    ])
                ])),
                (this.options.show_readfilter && $.make('div', { className: 'NB-fp-row NB-fp-row-readfilter' }, [
                    $.make('div', { className: 'NB-fp-row-label' }, [
                        this.make_icon('filter'),
                        $.make('span', gettext('Filter'))
                    ]),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-readfilter' }, [
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-readfilter-all NB-active', role: "button" }, gettext('All')),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-readfilter-unread', role: "button" }, gettext('Unread'))
                    ])
                ])),
                (this.options.show_order && $.make('div', { className: 'NB-fp-row NB-fp-row-order' }, [
                    $.make('div', { className: 'NB-fp-row-label' }, [
                        this.make_icon('sort'),
                        $.make('span', gettext('Order'))
                    ]),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-order' }, [
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-order-newest NB-active', role: "button" }, gettext('Newest')),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-order-oldest', role: "button" }, gettext('Oldest')),
                        (this.offers_relevance() && this.make_relevance_segment())
                    ])
                ])),
                (this.options.show_order && this.offers_relevance() && $.make('div', { className: 'NB-relevance-order-line' })),
                (this.options.show_infrequent && $.make('div', { className: 'NB-fp-row NB-fp-row-infrequent' }, [
                    $.make('div', { className: 'NB-fp-row-label' }, [
                        this.make_icon('frequency'),
                        $.make('span', gettext('Per month'))
                    ]),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-infrequent' }, [
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-5', role: "button" }, '5'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-15', role: "button" }, '15'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-30 NB-active', role: "button" }, '< 30'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-60', role: "button" }, '60'),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-infrequent-90', role: "button" }, '90')
                    ])
                ])),
                $.make('div', {
                    className: 'NB-fp-disclosure NB-fp-disclosure-date' +
                        (has_date_filter ? ' NB-open' : '') +
                        (!is_archive ? ' NB-fp-archive-feature' : '')
                }, [
                    $.make('div', {
                        className: 'NB-fp-disclosure-btn',
                        role: 'button',
                        tabindex: 0,
                        'aria-expanded': has_date_filter ? 'true' : 'false'
                    }, [
                        $.make('div', { className: 'NB-fp-disclosure-left' }, [
                            this.make_icon('calendar'),
                            $.make('span', { className: 'NB-fp-disclosure-title' }, gettext('Date range'))
                        ]),
                        $.make('div', { className: 'NB-fp-disclosure-right' }, [
                            (!is_archive && $.make('a', {
                                className: 'NB-date-filter-upgrade-notice NB-premium-link',
                                href: '#'
                            }, [
                                $.make('span', { className: 'NB-archive-badge' }, gettext('Premium Archive'))
                            ])),
                            (is_archive && $.make('span', { className: 'NB-fp-disclosure-summary NB-fp-date-summary' }, gettext('Any date'))),
                            this.make_icon('chevron', 'NB-fp-chevron')
                        ])
                    ]),
                    $.make('div', { className: 'NB-fp-disclosure-body' }, [
                        $.make('div', { className: 'NB-date-filter-container' }, [
                            $.make('div', { className: 'NB-date-filter-grid' }, [
                                $.make('div', { className: 'NB-date-filter-column' }, [
                                    $.make('div', { className: 'NB-date-filter-label' }, gettext('Newer')),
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
                                    $.make('div', { className: 'NB-date-filter-label' }, gettext('Older')),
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
                                ])
                            ]),
                            $.make('div', { className: 'NB-date-filter-footer' }, [
                                $.make('div', { className: 'NB-clear-date-button', role: 'button', tabindex: 0 }, gettext('Clear date filter'))
                            ])
                        ])
                    ])
                ])
            ]),
            (is_feed && $.make('div', { className: 'NB-fp-section NB-fp-section-site' }, _.compact([
                $.make('div', { className: 'NB-fp-section-head' }, [
                    $.make('div', { className: 'NB-fp-section-label' }, gettext('Site')),
                    $.make('div', { className: 'NB-fp-section-actions' }, [
                        $.make('div', {
                            className: 'NB-fp-icon-btn NB-filter-popover-stats-icon',
                            role: 'button',
                            tabindex: 0,
                            title: gettext('Site statistics'),
                            'aria-label': gettext('Site statistics')
                        }, [this.make_icon('stats')]),
                        $.make('div', {
                            className: 'NB-fp-icon-btn NB-filter-popover-notifications-icon',
                            role: 'button',
                            tabindex: 0,
                            title: gettext('Notifications'),
                            'aria-label': gettext('Notifications')
                        }, [this.make_icon('bell')])
                    ])
                ]),
                this.make_site_stats_strip(feed),
                // feed_options_popover.js: on a team site the team's rules sit above the person's own, as in the
                // site's menu (reader.js open_team_notifications).
                is_team_site && $.make('button', { type: 'button', className: 'NB-team-link NB-feedbar-options-team-notifications' }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                    gettext('Notifications for the team')
                ]),
                // feed_options_popover.js: where team rules reach the person, each rule's line with its chips or its
                // lock comes above their own controls, and what reaches them under them
                // (views/team_notify_yours_view.js).
                $.make('div', { className: 'NB-fp-row NB-fp-row-alerts' }, [
                    $.make('div', { className: 'NB-fp-row-label' }, [
                        this.make_icon('bell'),
                        $.make('span', gettext('Alerts'))
                    ]),
                    $.make('div', { className: 'NB-feedbar-options-notifications' }, [
                        NEWSBLUR.Views.FeedNotificationView.is_own_row && NEWSBLUR.Views.FeedNotificationView.is_own_row(feed) ?
                            new NEWSBLUR.Views.TeamNotifyYoursView({ model: feed, popover: true, leave: _.bind(this.leave_for_team, this) }).render().$el :
                            new NEWSBLUR.Views.FeedNotificationView({ model: feed, popover: true }).render().$el
                    ])
                ])
            ]))),
            (auto_mark_scope && $.make('div', { className: 'NB-fp-section NB-popover-section-auto-mark-read' }, [
                $.make('div', {
                    className: 'NB-fp-disclosure NB-fp-disclosure-auto-mark-read' +
                        (!is_archive ? ' NB-fp-archive-feature' : '')
                }, [
                    $.make('div', { className: 'NB-fp-disclosure-head' }, [
                        $.make('div', {
                            className: 'NB-fp-disclosure-btn',
                            role: 'button',
                            tabindex: 0,
                            'aria-expanded': 'false'
                        }, [
                            $.make('div', { className: 'NB-fp-disclosure-left' }, [
                                this.make_icon('clock'),
                                $.make('span', { className: 'NB-fp-disclosure-title' }, gettext('Auto mark read'))
                            ]),
                            $.make('div', { className: 'NB-fp-disclosure-right' }, [
                                (!is_archive && $.make('a', {
                                    className: 'NB-auto-mark-read-upgrade-notice NB-premium-link',
                                    href: '#'
                                }, [
                                    $.make('span', { className: 'NB-archive-badge' }, gettext('Premium Archive'))
                                ])),
                                (is_archive && $.make('span', { className: 'NB-fp-disclosure-summary NB-fp-auto-mark-summary' }, '')),
                                this.make_icon('chevron', 'NB-fp-chevron')
                            ])
                        ]),
                        $.make('div', {
                            className: 'NB-fp-icon-btn NB-filter-popover-auto-mark-read-icon',
                            role: 'button',
                            tabindex: 0,
                            title: gettext('Auto mark as read settings'),
                            'aria-label': gettext('Auto mark as read settings')
                        }, [this.make_icon('gear')])
                    ]),
                    $.make('div', { className: 'NB-fp-disclosure-body' }, [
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
                    ])
                ])
            ])),
            $.make('div', { className: 'NB-popover-section-global' }, [
                $.make('div', { className: 'NB-fp-section-head' }, [
                    $.make('div', { className: 'NB-popover-section-global-label NB-fp-section-label' }, is_timeless ? gettext('Timeless Reads') : gettext('Global'))
                ]),
                (appearance_summary && $.make('div', { className: 'NB-popover-section-appearance' }, [
                    $.make('div', {
                        className: 'NB-filter-popover-appearance-row',
                        role: 'button',
                        tabindex: 0,
                        title: gettext('Story titles appearance'),
                        'aria-label': gettext('Story titles appearance')
                    }, [
                        $.make('div', { className: 'NB-filter-popover-appearance-chips' }, [
                            $.make('span', { className: 'NB-filter-popover-appearance-chip' }, appearance_summary.layout_label),
                            $.make('span', {
                                className: 'NB-filter-popover-appearance-chip' + (appearance_summary.is_override ? ' NB-is-override' : '')
                            }, appearance_summary.style_label),
                            (appearance_summary.preview_label && $.make('span', { className: 'NB-filter-popover-appearance-chip' }, appearance_summary.preview_label))
                        ]),
                        $.make('span', { className: 'NB-filter-popover-appearance-link' }, gettext('Style') + ' \u2192')
                    ])
                ])),
                (this.options.show_markscroll && $.make('div', { className: 'NB-fp-row NB-fp-row-reading' }, [
                    $.make('div', { className: 'NB-fp-row-label' }, [
                        this.make_icon('scroll'),
                        $.make('span', { className: 'NB-popover-section-title' }, gettext('Reading'))
                    ]),
                    $.make('ul', { className: 'segmented-control NB-menu-manage-view-setting-markscroll' }, [
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-markscroll-read NB-active', role: "button" }, gettext('Read on scroll')),
                        $.make('li', { className: 'NB-view-setting-option NB-view-setting-markscroll-unread', role: "button" }, gettext('Leave unread'))
                    ])
                ])),
                ((is_feed || is_river) && $.make('div', { className: 'NB-fp-disclosure NB-fp-disclosure-clustering NB-popover-section-clustering' }, [
                    $.make('div', {
                        className: 'NB-fp-disclosure-btn',
                        role: 'button',
                        tabindex: 0,
                        'aria-expanded': 'false'
                    }, [
                        $.make('div', { className: 'NB-fp-disclosure-left' }, [
                            this.make_icon('layers'),
                            $.make('span', { className: 'NB-fp-disclosure-title' }, gettext('Story clustering'))
                        ]),
                        $.make('div', { className: 'NB-fp-disclosure-right' }, [
                            $.make('span', { className: 'NB-fp-disclosure-summary NB-fp-clustering-summary' }, ''),
                            this.make_icon('chevron', 'NB-fp-chevron')
                        ])
                    ]),
                    $.make('div', { className: 'NB-fp-disclosure-body' }, [
                        $.make('ul', { className: 'segmented-control NB-menu-manage-clustering-enabled' }, [
                            $.make('li', { className: 'NB-clustering-option NB-clustering-enabled-on', 'data-setting': 'story_clustering', 'data-value': 'true', role: 'button' }, gettext('Cluster related')),
                            $.make('li', { className: 'NB-clustering-option NB-clustering-enabled-off', 'data-setting': 'story_clustering', 'data-value': 'false', role: 'button' }, gettext('Keep separate'))
                        ]),
                        $.make('div', { className: 'NB-clustering-mode-section' }, [
                            $.make('div', { className: 'NB-clustering-read-label' }, gettext('Group stories that share')),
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
                            $.make('div', { className: 'NB-clustering-read-label' }, gettext('Cluster preview')),
                            $.make('ul', { className: 'segmented-control NB-menu-manage-clustering-preview' }, [
                                $.make('li', { className: 'NB-clustering-option NB-clustering-preview-single', 'data-setting': 'cluster_preview_style', 'data-value': 'single_line', role: 'button' }, gettext('Single line')),
                                $.make('li', { className: 'NB-clustering-option NB-clustering-preview-expanded', 'data-setting': 'cluster_preview_style', 'data-value': 'expanded', role: 'button' }, gettext('Expanded'))
                            ])
                        ]),
                        $.make('div', {
                            className: 'NB-clustering-read-section' + (!is_archive ? ' NB-fp-archive-callout' : '')
                        }, [
                            $.make('div', { className: 'NB-clustering-read-label' }, [
                                $.make('span', gettext('When reading a cluster')),
                                (!is_archive && $.make('a', { href: '#', className: 'NB-clustering-upgrade-notice NB-premium-link' }, [
                                    $.make('span', { className: 'NB-archive-badge' }, gettext('Premium Archive'))
                                ]))
                            ]),
                            $.make('ul', { className: 'segmented-control NB-menu-manage-clustering-read' }, [
                                $.make('li', { className: 'NB-clustering-option NB-clustering-read-on', 'data-setting': 'cluster_mark_read', 'data-value': 'true', role: 'button' }, gettext('Mark all read')),
                                $.make('li', { className: 'NB-clustering-option NB-clustering-read-off', 'data-setting': 'cluster_mark_read', 'data-value': 'false', role: 'button' }, gettext('Keep others unread'))
                            ])
                        ])
                    ])
                ]))
            ])
        ]));

        return this;
    },

    // feed_options_popover.js: Dashboard modules store persistent per-module date filters in
    // view_settings[feed_id] (dfs/dfe), while reader views use session NEWSBLUR.reader.flags.
    get_active_date_filters: function () {
        if (this.options.on_dashboard && NEWSBLUR.assets && NEWSBLUR.assets.dashboard_date_filter) {
            var df = NEWSBLUR.assets.dashboard_date_filter(this.options.feed_id);
            return {
                start: df.resolved_start || '',
                end: df.resolved_end || '',
                raw_start: df.start || '',
                raw_end: df.end || ''
            };
        }
        var start = (NEWSBLUR.reader && NEWSBLUR.reader.flags && NEWSBLUR.reader.flags.date_filter_start) || '';
        var end = (NEWSBLUR.reader && NEWSBLUR.reader.flags && NEWSBLUR.reader.flags.date_filter_end) || '';
        return {
            start: start,
            end: end,
            raw_start: start,
            raw_end: end
        };
    },

    reload_dashboard_module: function () {
        if (!this.options.on_dashboard) return;
        if (this.options.on_dashboard.options_template) {
            this.options.on_dashboard.options_template();
            var $btn = this.options.on_dashboard.$(".NB-feedbar-options").addClass('NB-active');
            if ($btn.length) {
                this.options.anchor = $btn;
            }
        }
        if (this.options.on_dashboard.load_stories) {
            this.options.on_dashboard.load_stories();
        } else if (this.options.on_dashboard.initialize) {
            this.options.on_dashboard.initialize();
        }
    },

    set_date_inputs_from_model: function () {
        var active_dates = this.get_active_date_filters();
        var date_filter_start = active_dates.start;
        var date_filter_end = active_dates.end;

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

        this.update_date_summary(start_date, end_date);
    },

    update_date_summary: function (start_date, end_date) {
        var $summary = this.$('.NB-fp-date-summary');
        if (!$summary.length) return;

        var label = gettext('Any date');
        var is_active = false;
        var presets = [
            { days: 1, tag: '1d' },
            { days: 7, tag: '1w' },
            { days: 30, tag: '1m' },
            { days: 365, tag: '1y' }
        ];
        var matched_start = _.find(presets, _.bind(function (p) { return this.is_date_filter_for_days(start_date, p.days); }, this));
        var matched_end = _.find(presets, _.bind(function (p) { return this.is_date_filter_for_days(end_date, p.days); }, this));

        if (start_date && end_date) {
            is_active = true;
            label = start_date + ' \u2013 ' + end_date;
        } else if (start_date) {
            is_active = true;
            label = matched_start ?
                interpolate(gettext("Past %(range)s"), { range: matched_start.tag }, true) :
                interpolate(gettext("Since %(date)s"), { date: start_date }, true);
        } else if (end_date) {
            is_active = true;
            label = matched_end ?
                interpolate(gettext("Older than %(range)s"), { range: matched_end.tag }, true) :
                interpolate(gettext("Before %(date)s"), { date: end_date }, true);
        }

        $summary.text(label).toggleClass('NB-is-active', is_active);
    },

    show_correct_feed_view_options_in_menu: function () {
        var order = NEWSBLUR.assets.view_setting(this.options.feed_id, 'order');
        var read_filter = NEWSBLUR.classifier_filter_utils.read_filter_for_matching_view(
            NEWSBLUR.assets.view_setting(this.options.feed_id, 'read_filter'),
            NEWSBLUR.reader.flags['classifier_filter']
        );
        var dashboard_count = parseInt(NEWSBLUR.assets.view_setting(this.options.feed_id, 'dashboard_count'), 10);
        var mark_scroll = NEWSBLUR.reader.is_mark_read_on_scroll_titles(this.options.feed_id);
        var infrequent = parseInt(NEWSBLUR.assets.preference('infrequent_stories_per_month'), 10);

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

        $oldest.toggleClass('NB-active', order == 'oldest');
        $newest.toggleClass('NB-active', order != 'oldest' && order != 'relevance');
        this.$('.NB-view-setting-order-relevance').toggleClass('NB-active', order == 'relevance');
        this.draw_relevance_line(order);
        $unread.toggleClass('NB-active', read_filter == 'unread');
        $count5.toggleClass('NB-active', dashboard_count == 5);
        $count10.toggleClass('NB-active', dashboard_count == 10);
        $count15.toggleClass('NB-active', dashboard_count == 15);
        $count20.toggleClass('NB-active', dashboard_count == 20);
        $all.toggleClass('NB-active', read_filter != 'unread');
        $mark_unread.toggleClass('NB-active', !mark_scroll);
        $mark_read.toggleClass('NB-active', mark_scroll);

        var frequencies = [5, 15, 30, 60, 90];
        for (var f in frequencies) {
            var freq = frequencies[f];
            var $infrequent = this.$('.NB-view-setting-infrequent-' + freq);
            $infrequent.toggleClass('NB-active', infrequent == freq);
            $infrequent.text(infrequent == freq ? interpolate(gettext("< %(value_1)s"), {value_1: freq}, true) : freq);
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

    // feed_options_popover.js: whether this list offers Relevance beside Newest and Oldest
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

    // feed_options_popover.js: Resolve whether Auto mark read applies to a feed, a real named
    // folder, or All Site Stories (river: -> site-wide days_of_unread preference). Virtual rivers
    // like river:infrequent or river:global have no auto-mark-read target.
    get_auto_mark_read_scope: function () {
        var feed_id = this.options.feed_id;
        var is_river = _.string.contains(feed_id, 'river:');
        if (is_river) {
            if (feed_id === 'river:') {
                return { type: 'all_sites' };
            }
            var folder_title = feed_id.replace('river:', '');
            if (!folder_title || _.contains(['infrequent', 'global', 'read'], folder_title)) {
                return null;
            }
            if (NEWSBLUR.assets && NEWSBLUR.assets.get_folder && !NEWSBLUR.assets.get_folder(folder_title)) {
                return null;
            }
            return { type: 'folder', folder_title: folder_title };
        }
        var feed = NEWSBLUR.assets && NEWSBLUR.assets.get_feed ? NEWSBLUR.assets.get_feed(feed_id) : null;
        if (feed && feed.is_feed && feed.is_feed()) {
            return { type: 'feed', feed: feed };
        }
        return null;
    },

    update_auto_mark_read_ui: function () {
        var scope = this.get_auto_mark_read_scope();
        if (!scope) return;

        var $default = this.$('.NB-auto-mark-read-default');
        var $never = this.$('.NB-auto-mark-read-never');
        var $days = this.$('.NB-auto-mark-read-days');
        var $slider = this.$('.NB-auto-mark-read-slider');
        var $slider_value = this.$('.NB-auto-mark-read-slider-value');

        var system_default = (NEWSBLUR.Globals && NEWSBLUR.Globals.default_days_of_unread) || 14;
        var site_wide_pref = NEWSBLUR.Preferences && NEWSBLUR.Preferences.days_of_unread;
        var site_wide_days = (!site_wide_pref || site_wide_pref === 0) ?
            system_default :
            (site_wide_pref >= 9999 ? 0 : site_wide_pref);
        var default_days = scope.type === 'all_sites' ? system_default : site_wide_days;
        var default_source = scope.type === 'all_sites' ? gettext('system default') : gettext('site-wide');

        if (scope.type === 'feed') {
            var folders = NEWSBLUR.assets.get_feed_folders(scope.feed.id);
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
            this.update_auto_mark_summary('default', default_days);
            return;
        }

        // Get current setting
        var auto_mark_days;
        if (scope.type === 'all_sites') {
            if (!site_wide_pref || site_wide_pref === 0) {
                auto_mark_days = null;
            } else if (site_wide_pref >= 9999) {
                auto_mark_days = 0;
            } else {
                auto_mark_days = site_wide_pref;
            }
        } else if (scope.type === 'folder') {
            auto_mark_days = NEWSBLUR.assets.get_folder_auto_mark_read(scope.folder_title);
        } else {
            auto_mark_days = scope.feed.get('auto_mark_read_days');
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
        this.update_auto_mark_summary(mode, mode === 'days' ? auto_mark_days : default_days);
    },

    update_auto_mark_summary: function (mode, days) {
        var $summary = this.$('.NB-fp-auto-mark-summary');
        if (!$summary.length) return;

        var label = '';
        var is_active = mode !== 'default';
        var is_purple = mode === 'never';
        if (mode === 'never' || (mode === 'default' && days === 0)) {
            label = gettext('Never');
        } else {
            label = interpolate(gettext("%(days)sd"), { days: days }, true);
        }
        $summary.text(label)
            .toggleClass('NB-is-active', is_active)
            .toggleClass('NB-is-purple', is_purple);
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
            // In never zone - accent up to never zone, then purple for never
            $slider.css('background', 'linear-gradient(to right, var(--fp-accent) 0%, var(--fp-accent) ' + never_zone_start + '%, var(--fp-purple) ' + never_zone_start + '%, var(--fp-purple) 100%)');
        } else {
            // Normal days - accent up to value, muted track for rest, soft purple for never zone
            $slider.css('background', 'linear-gradient(to right, var(--fp-accent) 0%, var(--fp-accent) ' + percent + '%, var(--fp-slider-rest) ' + percent + '%, var(--fp-slider-rest) ' + never_zone_start + '%, var(--fp-slider-never-soft) ' + never_zone_start + '%, var(--fp-slider-never-soft) 100%)');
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
            NEWSBLUR.assets.preference(NEWSBLUR.reader.mark_read_on_scroll_preference_key(this.options.feed_id), false);
        } else if ($target.hasClass("NB-view-setting-markscroll-read")) {
            NEWSBLUR.assets.preference(NEWSBLUR.reader.mark_read_on_scroll_preference_key(this.options.feed_id), true);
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
        }

        if (NEWSBLUR.reader.flags.search) {
            options.search = NEWSBLUR.reader.flags.search;
        }
        // Preserve date filters when changing view settings on reader views
        // (Dashboard modules read their own persistent dashboard_date_filter in load_stories).
        if (!this.options.on_dashboard) {
            var active_dates = this.get_active_date_filters();
            if (active_dates.start) {
                options.date_filter_start = active_dates.start;
            }
            if (active_dates.end) {
                options.date_filter_end = active_dates.end;
            }
        }
        this.update_feed(options);
        this.show_correct_feed_view_options_in_menu();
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
        // feed_options_popover.js: Pass read_filter through so reload_feed can sync Timeless Reads sort state.
        if (setting.read_filter) {
            options.read_filter = setting.read_filter;
        }

        this.reload_feed(options);
    },

    reload_feed: function (options) {
        options = options || {};

        if (this.options.on_dashboard) {
            this.reload_dashboard_module();
            return;
        }

        // Preserve date filters by default unless explicitly cleared
        if (!options.hasOwnProperty('date_filter_start') && NEWSBLUR.reader.flags.date_filter_start) {
            options.date_filter_start = NEWSBLUR.reader.flags.date_filter_start;
        }
        if (!options.hasOwnProperty('date_filter_end') && NEWSBLUR.reader.flags.date_filter_end) {
            options.date_filter_end = NEWSBLUR.reader.flags.date_filter_end;
        }

        NEWSBLUR.reader.reload_feed(options);
    },

    open_site_settings: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        var feed = NEWSBLUR.assets && NEWSBLUR.assets.get_feed ? NEWSBLUR.assets.get_feed(this.options.feed_id) : null;
        var target_feed_id = (feed && feed.id) || this.options.feed_id;
        this.close(function () {
            NEWSBLUR.reader.open_feed_exception_modal(target_feed_id);
        });
    },

    toggle_disclosure: function (e) {
        if (e && $(e.target).closest('.NB-premium-link').length) {
            return;
        }
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        var $btn = $(e.currentTarget);
        var $disclosure = $btn.closest('.NB-fp-disclosure');
        if (!$disclosure.length) return;
        var is_open = !$disclosure.hasClass('NB-open');
        $disclosure.toggleClass('NB-open', is_open);
        $btn.attr('aria-expanded', is_open ? 'true' : 'false');
        this.update_popover_scroll();
    },

    handle_disclosure_keydown: function (e) {
        if (e.which == 13 || e.which == 32) {
            this.toggle_disclosure(e);
        }
    },

    handle_stats_keydown: function (e) {
        if (e.which == 13 || e.which == 32) {
            this.open_site_statistics(e);
        }
    },

    handle_manage_button_keydown: function (e) {
        if (e.which == 13 || e.which == 32) {
            e.preventDefault();
            $(e.currentTarget).trigger('click');
        }
    },

    handle_icon_btn_keydown: function (e) {
        if (e.which == 13 || e.which == 32) {
            e.preventDefault();
            $(e.currentTarget).trigger('click');
        }
    },

    // feed_options_popover.js: re-evaluate popover scroll state after disclosures expand or collapse.
    update_popover_scroll: function () {
        if (!this.$popover || !this.$popover.length) return;
        var $content = this.$popover.find('.popover-content');
        if (!$content.length) return;
        var max_height = Math.max(240, $(window).height() - 100);
        $content.css('max-height', '');
        var needs_scroll = this.$popover.outerHeight() > max_height;
        this.$popover.toggleClass('NB-popover-scroll', needs_scroll);
        if (needs_scroll) {
            $content.css('max-height', max_height);
            this.$popover.width(this.options.width + 14);
        } else {
            this.$popover.width(this.options.width);
        }
    },

    handle_appearance_keydown: function (e) {
        if (e.which == 13 || e.which == 32) {
            this.open_style_menu(e);
        }
    },

    // feed_options_popover.js: hands off cleanly to the Story titles Style popover. On the
    // Dashboard (where the story titles header is hidden), prefer the sidebar Feeds style button
    // so switching between Feeds, Story titles, and Story tabs stays anchored in one spot.
    open_style_menu: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        if (!NEWSBLUR.Appearance) return;
        var on_dashboard = !!this.options.on_dashboard;
        var dash_ov = (on_dashboard && NEWSBLUR.Appearance.dashboard_linear_override) ?
            NEWSBLUR.Appearance.dashboard_linear_override(this.options.feed_id) :
            null;
        var target_area = on_dashboard ? (dash_ov ? dash_ov.area : NEWSBLUR.Appearance.active_linear_area()) : 'titles';
        var $feeds_trigger = on_dashboard ? $('.NB-appearance-trigger-feeds').filter(':visible').first() : $();
        var fallback = null;
        if ($feeds_trigger.length) {
            fallback = {
                anchor: function () { return $('.NB-appearance-trigger-feeds').filter(':visible').first(); },
                placement: '-bottom',
                offset: {
                    top: $feeds_trigger.outerHeight(),
                    left: 0
                },
                overlay_top: true,
                overlay_bottom: false
            };
        } else {
            var $anchor = $(_.result(this.options, 'anchor')).filter(':visible').first();
            if ($anchor.length) {
                fallback = {
                    anchor: function () { return $anchor; },
                    placement: '-bottom right',
                    offset: {
                        top: $anchor.outerHeight() + 14,
                        left: -1 * $anchor.outerWidth()
                    },
                    overlay_top: true,
                    overlay_bottom: false
                };
            }
        }
        if (fallback && on_dashboard) {
            fallback.view_layout = target_area == 'split' ? 'split' : 'list';
            if (this.options.feed_id !== undefined && this.options.feed_id !== null) {
                fallback.scope_feed_id = this.options.feed_id;
            }
        }
        this.close(function () {
            NEWSBLUR.Appearance.open_area(target_area, fallback);
        });
    },

    open_site_statistics: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        var feed = NEWSBLUR.assets && NEWSBLUR.assets.get_feed ? NEWSBLUR.assets.get_feed(this.options.feed_id) : null;
        var target_feed_id = (feed && feed.id) || this.options.feed_id;
        this.close(function () {
            console.log(["stats"]);
            NEWSBLUR.reader.open_feed_statistics_modal(target_feed_id);
        });
    },

    open_notifications: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        var feed = NEWSBLUR.assets && NEWSBLUR.assets.get_feed ? NEWSBLUR.assets.get_feed(this.options.feed_id) : null;
        var target_feed_id = (feed && feed.id) || this.options.feed_id;
        this.close(function () {
            NEWSBLUR.reader.open_notifications_modal(target_feed_id);
        });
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

    open_auto_mark_read: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        var scope = this.get_auto_mark_read_scope();

        this.close(function () {
            if (scope && scope.type === 'folder') {
                NEWSBLUR.reader.open_feed_exception_modal(scope.folder_title, {
                    folder_title: scope.folder_title,
                    scroll_to_auto_mark_read: true
                });
            } else if (scope && scope.type === 'feed') {
                NEWSBLUR.reader.open_feed_exception_modal(scope.feed.id, {
                    scroll_to_auto_mark_read: true
                });
            } else {
                NEWSBLUR.reader.open_preferences_modal({
                    tab: 'behavior',
                    scroll_to: 'days_of_unread'
                });
            }
        });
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

        var scope = this.get_auto_mark_read_scope();
        if (!scope) return;

        // Calculate default values for slider positioning
        var system_default = (NEWSBLUR.Globals && NEWSBLUR.Globals.default_days_of_unread) || 14;
        var site_wide_pref = NEWSBLUR.Preferences && NEWSBLUR.Preferences.days_of_unread;
        var site_wide_days = (!site_wide_pref || site_wide_pref === 0) ?
            system_default :
            (site_wide_pref >= 9999 ? 0 : site_wide_pref);
        var default_days = scope.type === 'all_sites' ? system_default : site_wide_days;
        var default_source = scope.type === 'all_sites' ? gettext('system default') : gettext('site-wide');

        if (scope.type === 'feed') {
            var folders = NEWSBLUR.assets.get_feed_folders(scope.feed.id);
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

        // Update UI immediately
        this.$('.NB-auto-mark-read-option').removeClass('NB-active');
        $target.addClass('NB-active');

        var days = null;
        var slider_value;

        if (value === 'default') {
            days = null;
            slider_value = default_days === 0 ? 400 : default_days;
            this.update_slider_status_text($slider_value, 'default', default_days, default_source);
            this.update_auto_mark_summary('default', default_days);
        } else if (value === 'never') {
            days = 0;
            slider_value = 400;
            this.update_slider_status_text($slider_value, 'never', 0, default_source);
            this.update_auto_mark_summary('never', 0);
        } else if (value === 'days') {
            var current_slider = parseInt($slider.val(), 10);
            // If slider is in never zone, default to 30 days
            days = current_slider > 365 ? 30 : current_slider;
            slider_value = days;
            this.update_slider_status_text($slider_value, 'days', days, default_source);
            this.update_auto_mark_summary('days', days);
        }

        $slider.val(slider_value);
        this.update_slider_gradient($slider, slider_value);

        if (scope.type === 'all_sites') {
            this.save_site_wide_auto_mark_read(days);
        } else if (scope.type === 'folder') {
            this.save_folder_auto_mark_read(scope.folder_title, days);
        } else {
            this.save_auto_mark_read(scope.feed, days);
        }
    },

    on_auto_mark_read_slider_input: function (e) {
        var scope = this.get_auto_mark_read_scope();
        if (!scope) return;

        var $slider = $(e.currentTarget);
        var slider_val = parseInt($slider.val(), 10);
        var $slider_value = this.$('.NB-auto-mark-read-slider-value');

        // Determine if we're in the "never" zone (366+)
        var is_never = slider_val > 365;
        var days = is_never ? 0 : slider_val;

        // Update gradient
        this.update_slider_gradient($slider, slider_val);

        // Calculate default source for status text
        var system_default = (NEWSBLUR.Globals && NEWSBLUR.Globals.default_days_of_unread) || 14;
        var site_wide_pref = NEWSBLUR.Preferences && NEWSBLUR.Preferences.days_of_unread;
        var site_wide_days = (!site_wide_pref || site_wide_pref === 0) ?
            system_default :
            (site_wide_pref >= 9999 ? 0 : site_wide_pref);
        var default_days = scope.type === 'all_sites' ? system_default : site_wide_days;
        var default_source = scope.type === 'all_sites' ? gettext('system default') : gettext('site-wide');

        if (!NEWSBLUR.Globals.is_archive) {
            // Let them see the slider move but snap back after a moment
            if (this._slider_snap_timer) {
                clearTimeout(this._slider_snap_timer);
            }
            this._slider_snap_timer = setTimeout(_.bind(function () {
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

        // Auto-select appropriate option based on slider position
        this.$('.NB-auto-mark-read-option').removeClass('NB-active');
        if (is_never) {
            this.$('.NB-auto-mark-read-never').addClass('NB-active');
            this.update_slider_status_text($slider_value, 'never', 0, default_source);
            this.update_auto_mark_summary('never', 0);
        } else {
            this.$('.NB-auto-mark-read-days').addClass('NB-active');
            this.update_slider_status_text($slider_value, 'days', slider_val, default_source);
            this.update_auto_mark_summary('days', slider_val);
        }

        // Debounce the save
        if (this._auto_mark_read_timer) {
            clearTimeout(this._auto_mark_read_timer);
        }
        this._auto_mark_read_timer = setTimeout(_.bind(function () {
            if (scope.type === 'all_sites') {
                this.save_site_wide_auto_mark_read(days);
            } else if (scope.type === 'folder') {
                this.save_folder_auto_mark_read(scope.folder_title, days);
            } else {
                this.save_auto_mark_read(scope.feed, days);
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

        var $summary = this.$('.NB-fp-clustering-summary');
        if ($summary.length) {
            var summary_text = !clustering_enabled ?
                gettext('Off') :
                (cluster_mode === 'title' ? gettext('Title only') : gettext('Match + Related'));
            $summary.text(summary_text).toggleClass('NB-is-active', !!clustering_enabled);
        }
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
        var $targets = this.$('.NB-clustering-upgrade-notice, .NB-clustering-read-section');
        $targets.addClass('NB-flash');
        setTimeout(function () {
            $targets.removeClass('NB-flash');
        }, 650);
    },

    flash_upgrade_notice: function () {
        var $targets = this.$('.NB-auto-mark-read-upgrade-notice, .NB-fp-disclosure-auto-mark-read');
        $targets.addClass('NB-flash');
        setTimeout(function () {
            $targets.removeClass('NB-flash');
        }, 650);
    },

    flash_date_filter_upgrade_notice: function () {
        var $targets = this.$('.NB-date-filter-upgrade-notice, .NB-fp-disclosure-date');
        $targets.addClass('NB-flash');
        setTimeout(function () {
            $targets.removeClass('NB-flash');
        }, 650);
    },

    save_site_wide_auto_mark_read: function (days) {
        var self = this;
        var pref_val = days === null ? 0 : (days === 0 ? 9999 : days);
        NEWSBLUR.assets.preference('days_of_unread', pref_val, function () {
            NEWSBLUR.reader.force_feeds_refresh(function () {
                self.reload_feed();
            }, false);
        });
    },

    save_auto_mark_read: function (feed, days) {
        var self = this;
        NEWSBLUR.assets.save_feed_auto_mark_read(feed.id, days, function () {
            feed.set('auto_mark_read_days', days);
            // Refresh feed to recalculate unread counts, then reload feed after refresh completes
            NEWSBLUR.reader.force_feeds_refresh(function () {
                self.reload_feed();
            }, false, feed.id);
        });
    },

    save_folder_auto_mark_read: function (folder_title, days) {
        var self = this;
        NEWSBLUR.assets.save_folder_auto_mark_read(folder_title, days, function () {
            // Refresh all feeds in the folder to update unread counts, then reload
            var folder = NEWSBLUR.assets.get_folder(folder_title);
            if (folder) {
                var feed_ids = folder.feed_ids_in_folder();
                NEWSBLUR.reader.force_feeds_refresh(function () {
                    self.reload_feed();
                }, false, feed_ids);
            } else {
                self.reload_feed();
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

        if (this.options.on_dashboard && NEWSBLUR.assets && NEWSBLUR.assets.set_dashboard_date_filter) {
            NEWSBLUR.assets.set_dashboard_date_filter(this.options.feed_id, start_date || '', end_date || '');
            this.reload_dashboard_module();
            this.update_date_ui();
            return;
        }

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

        if (this.options.on_dashboard && NEWSBLUR.assets && NEWSBLUR.assets.set_dashboard_date_filter) {
            NEWSBLUR.assets.set_dashboard_date_filter(this.options.feed_id, '', '');
            this.reload_dashboard_module();
            this.update_date_ui();
            return;
        }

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
        var presets = [
            { cls: 'NB-date-filter-start-1day', side: 'start', days: 1, token: '1d' },
            { cls: 'NB-date-filter-start-1week', side: 'start', days: 7, token: '1w' },
            { cls: 'NB-date-filter-start-1month', side: 'start', days: 30, token: '1m' },
            { cls: 'NB-date-filter-start-1year', side: 'start', days: 365, token: '1y' },
            { cls: 'NB-date-filter-end-1day', side: 'end', days: 1, token: '1d' },
            { cls: 'NB-date-filter-end-1week', side: 'end', days: 7, token: '1w' },
            { cls: 'NB-date-filter-end-1month', side: 'end', days: 30, token: '1m' },
            { cls: 'NB-date-filter-end-1year', side: 'end', days: 365, token: '1y' }
        ];
        var match = _.find(presets, function (p) { return $target.hasClass(p.cls); });
        if (!match) return;

        var date_str = this.get_date_string(match.days);
        var options = match.side === 'start' ?
            { date_filter_start: date_str, date_filter_end: null } :
            { date_filter_start: null, date_filter_end: date_str };
        this.$('.NB-date-start').val(options.date_filter_start || '');
        this.$('.NB-date-end').val(options.date_filter_end || '');

        // Update cached state to match the new values
        this.cached_date_filter_start = this.$('.NB-date-start').val() || '';
        this.cached_date_filter_end = this.$('.NB-date-end').val() || '';

        if (this.options.on_dashboard && NEWSBLUR.assets && NEWSBLUR.assets.set_dashboard_date_filter) {
            // feed_options_popover.js: Save rolling preset tokens (1d/1w/1m/1y) for Dashboard modules
            // so a "Past 1w" or "Older than 1y" module stays current across days.
            NEWSBLUR.assets.set_dashboard_date_filter(
                this.options.feed_id,
                match.side === 'start' ? match.token : '',
                match.side === 'end' ? match.token : ''
            );
            this.reload_dashboard_module();
            this.update_date_ui();
            return;
        }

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
