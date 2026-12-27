// story_titles_view.js: One-sentence explanations of how the four curated rivers are
// assembled, shown as a non-sticky banner above the first story title.
NEWSBLUR.Views.StoryTitlesView = Backbone.View.extend({

    el: '.NB-story-titles',

    explainers: {
        'river:global': {
            label: gettext('Global Shared Stories'),
            explanation: gettext('A fresh handful of the stories NewsBlur readers shared, chosen every hour.')
        },
        'trending:well_read': {
            label: gettext('Widely Read Stories'),
            explanation: gettext('Stories that held the most attention across NewsBlur.')
        },
        'trending:long_reads': {
            label: gettext('Long Reads'),
            explanation: gettext('Features and essays that readers gave real time to.')
        },
        'trending:good_reads': {
            label: gettext('Good Reads'),
            explanation: gettext('Not the most read, but the best received, and tilted toward small sites over big ones.')
        },
        'trending:timeless_reads': {
            label: gettext('Timeless Reads'),
            explanation: gettext('Tens of thousands of enduring essays and blogs, tagged by theme and tuned to what holds your attention.')
        }
    },

    events: {
        "click .NB-feed-story-premium-only a": function (e) {
            e.preventDefault();
            // story_titles_view.js: The notice link's data-feature names the tier
            // line to highlight (river, saved-tags, or search).
            NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: $(e.currentTarget).data('feature') });
        },
        "click .NB-briefing-generate-btn": function (e) {
            e.preventDefault();
            NEWSBLUR.reader.generate_daily_briefing();
        },
        "click .NB-classifier-filter-empty-clear": function (e) {
            e.preventDefault();
            NEWSBLUR.reader.close_classifier_filter();
        },
        "click .NB-classifier-filter-empty-widen": function (e) {
            e.preventDefault();
            this.widen_classifier_filter();
        },
        "click .NB-team-folder-banner-settings .NB-team-link": function (e) {
            e.preventDefault();
            NEWSBLUR.reader.open_team_folder_settings(parseInt($(e.currentTarget).attr('data-folder-id'), 10));
        },
        "click .NB-team-folder-info-toggle": function (e) {
            e.preventDefault();
            var $btn = $(e.currentTarget);
            var $banner = $btn.closest('.NB-team-folder-banner');
            var $panel = $banner.find('.NB-team-folder-info-panel');
            var open = !$panel.hasClass('NB-open');
            $panel.toggleClass('NB-open', open);
            $btn.toggleClass('NB-active', open).attr('aria-expanded', open ? 'true' : 'false');
        },
        // story_titles_view.js: the notifications line's Checkup opens the team dialog's checkup with the rule's
        // column lit, and its "Set them up" the folder's settings at the Notifications group (reader_team.js).
        "click .NB-team-notify-banner-checkup": function (e) {
            e.preventDefault();
            NEWSBLUR.reader.open_team_modal({ tab: 'notifications', rule_id: parseInt($(e.currentTarget).attr('data-rule-id'), 10) });
        },
        "click .NB-team-notify-banner-setup": function (e) {
            e.preventDefault();
            NEWSBLUR.reader.open_team_modal({ tab: 'folders', folder_id: parseInt($(e.currentTarget).attr('data-folder-id'), 10), notify: true });
        },
        "click .NB-team-banner-must-show": function (e) {
            e.preventDefault();
            var fid = parseInt($(e.currentTarget).attr('data-folder-id'), 10) || null;
            if (NEWSBLUR.reader.open_team_must_read) NEWSBLUR.reader.open_team_must_read(fid);
        }
    },

    initialize: function () {
        _.bindAll(this, 'scroll');
        // console.log(['initialize story titles view', this.collection]);
        this.collection.bind('reset', this.render, this);
        this.collection.bind('add', this.add, this);
        this.collection.bind('no_more_stories', this.check_premium_river, this);
        this.collection.bind('no_more_stories', this.check_premium_search, this);
        this.collection.bind('change:selected', this.scroll_to_selected_story, this);
        this.collection.bind('change:read_status', this.sync_cluster_source_read_status, this);
        // story_titles_view.js: defer past StoryTitleView.render_intelligence so NB-hidden is final.
        this.collection.bind('render:intelligence', function () {
            _.defer(_.bind(this.update_magazine_slots, this));
        }, this);
        this.$story_titles = this.options.$story_titles || NEWSBLUR.reader.$s.$story_titles;
        this.$story_titles.scroll(this.scroll);
        this.stories = [];
        // story_titles_view.js: only the story list that draws team banners hears when this page changes a team rule
        // (common/assetmodel.js forget_team_notify_summary), to draw its notifications line again.
        if (this.draws_team_banner()) {
            NEWSBLUR.assets.bind('team_notify_forgotten', this.redraw_team_notify_line, this);
        }
    },

    // ==========
    // = Render =
    // ==========

    render: function (options) {
        // story_titles_view.js: a list leaving relevance order takes its groups with it (draw_relevance).
        if (this.relevance_groups && !this.collection.relevance) this.draw_relevance();
        if (NEWSBLUR.reader.flags.briefing_view && NEWSBLUR.assets.briefing_data && !this.options.on_dashboard) {
            // story_titles_view.js: When triggered by a collection reset event
            // (Backbone passes the collection as first arg), skip re-rendering
            // briefing to avoid resetting the scroll position while reading.
            // Only re-render on explicit calls (options is undefined or a plain object).
            if (options && options.models) {
                return;
            }
            return this.render_briefing(options);
        }
        // console.log(['render story_titles', this.options.override_layout, this.collection.length, this.$story_titles[0]]);
        this.clear();
        this.$story_titles.scrollTop(0);
        var collection = this.collection;
        var story_layout = this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        var on_dashboard = this.options.on_dashboard;
        var on_discover_feed = this.options.on_discover_feed;
        var on_discover_story = this.options.on_discover_story;
        var on_trending_feed = this.options.on_trending_feed;
        var in_trending_view = this.options.in_trending_view;
        var in_popover = this.options.in_popover;
        var in_add_site_view = this.options.in_add_site_view;
        var override_layout = this.options.override_layout;
        var pane_anchor = this.options.pane_anchor;
        // story_titles_view.js: an Add Site card (add_site_view.js render_card_stories) lends its rows the
        // card's feed and handles their clicks itself.
        var feed_model = this.options.feed_model;
        var on_story_click = this.options.on_story_click;
        if (this.collection.relevance) this.prepare_relevance(story_layout);
        var stories = this.collection.map(function (story) {
            return new NEWSBLUR.Views.StoryTitleView({
                model: story,
                collection: collection,
                is_list: story_layout == 'list',
                is_grid: story_layout == 'grid',
                is_magazine: story_layout == 'magazine',
                override_layout: override_layout,
                pane_anchor: pane_anchor,
                on_dashboard: on_dashboard,
                on_discover_feed: on_discover_feed,
                on_discover_story: on_discover_story,
                on_trending_feed: on_trending_feed,
                in_trending_view: in_trending_view,
                in_popover: in_popover,
                in_add_site_view: in_add_site_view,
                feed_model: feed_model,
                on_story_click: on_story_click
            }).render();
        });
        this.stories = stories;
        var $stories = _.map(stories, function (story) {
            return story.el;
        });
        this.$el.html($stories);
        // story_titles_view.js: Mount the explainer and Timeless filter bar before motion.watch
        // measures layout so the header fades and slides in as part of the same wave as the stories.
        var header_records = this.render_explainer() || [];
        var watched = stories.slice();
        if (header_records.length) {
            watched.unshift.apply(watched, header_records);
        }
        NEWSBLUR.motion.watch(this, watched, this.$story_titles[0], NEWSBLUR.reader.active_feed, { animate_on_scroll: false });
        this.render_team_banner();
        this.draw_relevance(story_layout);
        // console.log(['Rendered story titles', this.$el, $stories]);
        this.end_loading();
        this.fill_out();
        this.override_grid();
        this.update_magazine_slots();

        this.scroll_to_selected_story(null, options);

        return this;
    },

    // story_titles_view.js: a list the server served in relevance order is drawn in its groups
    // (views/relevance_groups_view.js), in every story titles layout. The full layout and the dashboard's rivers show
    // the server's order without groups, so nothing collapses there. Every other list, and every account that never
    // chooses Relevance, returns at the first line.
    draw_relevance: function (story_layout) {
        var state = this.collection.relevance;
        var grouped = state && !this.options.on_dashboard && !this.options.override_layout && !this.options.in_popover &&
            !this.options.on_discover_feed && !this.options.on_discover_story && !this.options.on_trending_feed &&
            !this.options.in_add_site_view;
        if (!grouped) {
            if (this.relevance_groups) {
                this.relevance_groups.remove();
                this.relevance_groups = null;
                this.$story_titles.removeClass('NB-relevance-order');
            }
            return;
        }
        this.prepare_relevance(story_layout);
        if (!this.relevance_groups) this.relevance_groups = new NEWSBLUR.Views.RelevanceGroups(this);
        this.$story_titles.addClass('NB-relevance-order');
        if (this.relevance_read_bound !== this.collection) {
            this.collection.bind('change:read_status', function () {
                if (this.relevance_groups) this.relevance_groups.draw();
            }, this);
            this.relevance_read_bound = this.collection;
        }
        this.relevance_groups.draw();
    },

    // story_titles_view.js: what the rows of a list in relevance order need before they draw: whether the layout
    // shows groups (the full layout and a dashboard river don't, so nothing collapses there), and whether the list
    // mixes the person's own sites and team sites (views/story_title_view.js render_relevance_marks).
    prepare_relevance: function (story_layout) {
        var state = this.collection.relevance;
        story_layout = story_layout || NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        state.flat = story_layout == 'full' || !!this.options.on_dashboard;
        if (!this.options.on_dashboard) state.mixed = this.relevance_mixes_team_sites();
    },

    // story_titles_view.js: whether the open list mixes the person's own sites and team sites, whose team stories
    // then carry the team's corner mark on their site icon (views/story_title_view.js render_relevance_marks).
    relevance_mixes_team_sites: function () {
        if (!NEWSBLUR.assets.team_folders) return false;
        var feed_ids = NEWSBLUR.reader.open_list_feed_ids();
        var team = _.filter(feed_ids, function (feed_id) { return NEWSBLUR.assets.is_team_site(feed_id); });
        return team.length > 0 && team.length < feed_ids.length;
    },

    render_explainer: function () {
        // story_titles_view.js: The explainer only belongs above the full story list, not in
        // the dashboard rivers, discover popovers, or add site previews that reuse this view.
        if (this.options.on_dashboard || this.options.on_discover_feed ||
            this.options.on_discover_story || this.options.on_trending_feed ||
            this.options.in_trending_view || this.options.in_popover ||
            this.options.in_add_site_view) {
            return [];
        }

        var active_feed = NEWSBLUR.reader.active_feed;
        var explainer = this.explainers[active_feed];
        if (!explainer && NEWSBLUR.reader.is_timeless_feed()) {
            explainer = {
                label: NEWSBLUR.reader.feed_title(active_feed),
                explanation: gettext('Evergreen essays in this collection, ranked by lasting craft and your reading signals.')
            };
        }

        var filter_record = null;
        if (NEWSBLUR.reader.is_timeless_feed()) {
            this.render_timeless_filter_bar({ prepend: true });
            if (this.timeless_filter_view && this.timeless_filter_view.el) {
                filter_record = {
                    el: this.timeless_filter_view.el,
                    model: { id: 'timeless-filter:' + active_feed }
                };
            }
        }

        // story_titles_view.js: Return prepended header records in top-to-bottom DOM order
        // (explainer above Timeless filter bar) so motion.watch cascades them into the story rows.
        var header_records = [];
        if (explainer) {
            var $label = $.make('div', { className: 'NB-story-titles-explainer-label' }).text(explainer.label || '');
            var $body = $.make('div', { className: 'NB-story-titles-explainer-body' }).text(explainer.explanation || '');
            var $explainer = $.make('div', { className: 'NB-story-titles-explainer' }, [
                $.make('div', { className: 'NB-story-titles-explainer-header' }, [
                    $.make('img', {
                        className: 'NB-story-titles-explainer-icon',
                        src: $.favicon(active_feed)
                    }),
                    $label,
                    $.make('div', { className: 'NB-story-titles-explainer-rule' })
                ]),
                $body
            ]);

            this.$el.prepend($explainer);
            header_records.push({
                el: $explainer[0],
                model: { id: 'explainer:' + active_feed }
            });
        }

        if (filter_record) {
            header_records.push(filter_record);
        }

        return header_records;
    },

    // story_titles_view.js: Re-render the Timeless Reads filter bar in place when header search
    // or FeedOptionsPopover updates timeless_state.
    render_timeless_filter_bar: function (options) {
        if (!NEWSBLUR.reader.is_timeless_feed()) return;
        if (!this.timeless_filter_view) {
            this.timeless_filter_view = new NEWSBLUR.Views.TimelessFilterView();
        }
        this.timeless_filter_view.render();
        if (options && options.prepend) {
            this.$el.prepend(this.timeless_filter_view.el);
        }
        this.timeless_filter_view.delegateEvents();
    },

    // story_titles_view.js: the team folder or team site whose stories are open, as the banner needs it
    // (common/team_read_status.js banner), or null. A list that mixes team and private sites, such as All Site
    // Stories or a folder of one's own holding a team site, has none: its team stories carry their own pills.
    team_banner_place: function () {
        var assets = NEWSBLUR.assets;
        if (!assets.team_folders) return null;
        var reader = NEWSBLUR.reader;
        var team = assets.team_root();
        if (!team) return null;
        if (reader.flags.river_view) {
            var folder = reader.active_folder;
            var entry = folder && folder.team_folder && folder.team_folder();
            if (!entry) return null;
            // story_titles_view.js: a folder's river holds the stories of the folders inside it, so it is read as its
            // sites are, a site that is also in a more shared folder the viewer gets read that way here too
            // (common/team_read_status.js river_reading).
            var reading = NEWSBLUR.team_read_status.river_reading(entry, assets.team_folders, reader.open_list_feed_ids(),
                assets.team_sites, assets.team_site_readers);
            return { kind: 'folder', entry: entry, team: team, mode: reading.mode, people: reading.people, shared: reading.shared };
        }
        var feed_id = reader.active_feed;
        if (!feed_id || reader.flags.social_view || reader.flags.starred_view) return null;
        var feed = assets.get_feed(feed_id);
        var root_title = assets.team_root_title();
        // story_titles_view.js: the team folder the site is in, by the feed list's folders that hold it, which the
        // banner names and whose assignees it shows.
        var placed_in = _.compact(_.map((feed && feed.folders) || [], function (folder_collection) {
            var path = _.compact(folder_collection.parent_folder_names()).reverse();
            return path[0] === root_title ? assets.team_folder_for_path(path) : null;
        }))[0];
        // story_titles_view.js: the site's read mode for the viewer, personal included (assetmodel.js
        // team_site_mode). A feed list from before team_site_modes leaves a site in personal folders out of the
        // team's keys, so there its folder says it.
        var mode = assets.team_site_modes ? assets.team_site_mode(feed_id) :
            assets.team_sites[feed_id] || (placed_in && placed_in.read_mode == 'personal' ? 'personal' : null);
        if (!mode) return null;
        var site_entry = placed_in || team;
        var people = mode == 'shared' ? (assets.team_site_readers[feed_id] || []).length :
            mode == 'receipts' ? ((assets.team_site_receivers || {})[feed_id] || []).length :
            NEWSBLUR.team_read_status.audience_count(site_entry, team.members);
        return {
            kind: 'site',
            entry: site_entry,
            team: team,
            mode: mode,
            people: people
        };
    },

    // story_titles_view.js: whether this story list is the reader's own, which draws team banners, and not one in the
    // dashboard, a popover, Discover, Trending or Add site.
    draws_team_banner: function () {
        var options = this.options;
        return !(options.on_dashboard || options.on_discover_feed ||
            options.on_discover_story || options.on_trending_feed ||
            options.in_trending_view || options.in_popover ||
            options.in_add_site_view);
    },

    // story_titles_view.js: the banner above a team folder's or a team site's stories: whose it is, that a story read
    // by any of them is read for all of them, who is assigned, and for the owner and managers the folder's settings.
    // It scrolls away with the stories, like the explainer above the curated rivers.
    render_team_banner: function () {
        if (!this.draws_team_banner()) return;
        var place = this.team_banner_place();
        if (!place) return;
        var entry = place.entry;
        var team = place.team;
        var banner = NEWSBLUR.team_read_status.banner({
            kind: place.kind,
            entry: entry,
            mode: place.mode,
            people: place.people,
            shared: place.shared,
            team_name: team.team_name,
            folder_title: entry.path && entry.path[entry.path.length - 1],
            members: team.members,
            viewer_id: NEWSBLUR.Globals.user_id,
            can_edit: team.can_edit,
            language: document.documentElement.lang || 'en'
        });
        if (!banner) return;

        var assignees = _.compact(_.map(banner.assignee_ids, function (user_id) {
            return _.find(team.members || [], function (member) { return member.user_id == user_id; });
        }));
        var mode_key = place.mode || (entry && entry.read_mode) || 'shared';
        var mode_label = mode_key === 'receipts' ? gettext('Read receipts') :
            mode_key === 'personal' ? gettext('Personal') :
            mode_key === 'mixed' || mode_key === 'own' ? gettext('Mixed') :
            gettext('Shared');

        var $info_panel = $.make('div', { className: 'NB-team-folder-info-panel', role: 'region' }, _.compact([
            $.make('div', { className: 'NB-team-folder-banner-sentence' }, [
                $.make('span', { className: 'NB-team-folder-banner-title', dir: 'auto' }).text(banner.title),
                ' ',
                $.make('span', { className: 'NB-team-folder-banner-detail' }).text(banner.sentences.join(' '))
            ]),
            banner.assigned && $.make('div', { className: 'NB-team-folder-info-assigned', dir: 'auto' }).text(banner.assigned)
        ]));

        // story_titles_view.js: F4 Quiet Status Bar — single calm permanent strip with assignees, team name,
        // read-mode label, compact "?" info toggle, compact notifications checkup, and settings gear.
        var $status_bar = $.make('div', { className: 'NB-team-folder-bar' }, [
            $.make('div', { className: 'NB-team-folder-bar-left' }, _.compact([
                assignees.length && $.make('span', {
                    className: 'NB-team-faces',
                    title: banner.assigned || ''
                }, _.map(assignees.slice(0, 3), function (member) {
                    return NEWSBLUR.Views.Folder.make_face(member, 'small');
                })),
                $.make('span', { className: 'NB-team-folder-bar-team', dir: 'auto' }).text(team.team_name),
                $.make('span', { className: 'NB-team-folder-bar-sep', 'aria-hidden': 'true' }, '·'),
                $.make('span', { className: 'NB-team-folder-bar-mode' }, mode_label),
                $.make('button', {
                    type: 'button',
                    className: 'NB-team-folder-info-toggle',
                    'aria-expanded': 'false',
                    'aria-label': gettext('About this team folder'),
                    title: gettext('About this team folder')
                }, '?')
            ])),
            $.make('div', { className: 'NB-team-folder-bar-right' }, _.compact([
                place.kind == 'folder' && this.team_notify_slot(place),
                banner.settings && $.make('span', { className: 'NB-team-folder-banner-settings' }, [
                    $.make('button', {
                        type: 'button',
                        className: 'NB-team-link NB-team-folder-settings-btn',
                        'data-folder-id': entry.id,
                        'aria-label': gettext('Folder settings'),
                        title: gettext('Folder settings')
                    }, [
                        $.make('span', { className: 'NB-team-icon NB-team-icon-gear', 'aria-hidden': 'true' })
                    ])
                ])
            ]))
        ]);

        // story_titles_view.js: in relevance order the team's taste ranks the place, which appears in the
        // conditional alert strip (common/relevance_order.js).
        var $ranked = this.collection.relevance && $.make('div', { className: 'NB-relevance-team-line NB-team-alert-item' }, [
            $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-sort', 'aria-hidden': 'true' }),
            $.make('span', { className: 'NB-team-alert-text' }, [
                $.make('b', gettext('Ranked for the team.')),
                ' ',
                $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-action', 'data-action': 'learned' },
                    gettext('What it has learned'))
            ])
        ]);

        // Conditional alert strip: collapses to 0px when all clear (no must-reads, schedule gap, handoff, or presence).
        var $alerts = $.make('div', { className: 'NB-team-folder-alerts' }, _.compact([
            this.team_must_read_slot(place),
            place.kind == 'folder' && this.team_schedule_slot(place),
            place.kind == 'folder' && this.team_handoff_slot(place),
            place.kind == 'folder' && this.team_presence_slot(place),
            $ranked
        ]));

        var $banner = $.make('div', { className: 'NB-team-folder-banner NB-team-folder-banner-quiet' }, [
            $status_bar,
            $info_panel,
            $alerts
        ]);
        this.$el.prepend($banner);
    },

    // story_titles_view.js: live presence line in a non-personal team folder's banner (W5, Q12).
    team_presence_slot: function (place) {
        var $slot = $.make('div', { className: 'NB-team-presence-banner-slot' });
        this.team_presence_place = place;
        this.fill_team_presence_slot($slot, place, false);
        return $slot;
    },

    fill_team_presence_slot: function ($slot, place, flash) {
        $slot.empty();
        if (!place || !place.entry || !place.entry.id || place.entry.read_mode === 'personal' || !NEWSBLUR.team_story_state) return;
        var people = NEWSBLUR.team_story_state.presence_for_folder(
            place.entry.id,
            NEWSBLUR.assets.team_presence,
            NEWSBLUR.Globals.user_id,
            Math.floor(Date.now() / 1000),
            place.entry.read_mode
        );
        if (!people.length) return;
        var members = (place.team && place.team.members) || [];
        var faces = _.compact(_.map(people.slice(0, 4), function (uid) {
            var m = NEWSBLUR.team_story_state.member_of(members, uid);
            return m && NEWSBLUR.Views.Folder.make_face(m, 'small');
        }));
        var sentence = NEWSBLUR.team_story_state.presence_line_text(people, members, document.documentElement.lang || 'en');
        $slot.append($.make('div', { className: 'NB-team-notify-banner-line NB-team-presence-line' + (flash ? ' NB-team-flash' : '') }, [
            $.make('span', { className: 'NB-team-presence-live', 'aria-hidden': 'true' }),
            $.make('span', { className: 'NB-team-notify-banner-text' }, _.compact([
                faces.length && $.make('span', { className: 'NB-team-faces' }, faces),
                $.make('span', { dir: 'auto' }, sentence)
            ]))
        ]));
    },

    redraw_team_presence_line: function (flash) {
        var $slot = this.$el.find('.NB-team-presence-banner-slot');
        if (!$slot.length || !this.team_presence_place) return;
        this.fill_team_presence_slot($slot, this.team_presence_place, !!flash);
    },

    // story_titles_view.js: On-duty status, rotation "Hand it on", and shift-end handoff prompt (Step 18, W4).
    team_schedule_slot: function (place) {
        var $slot = $.make('div', { className: 'NB-team-schedule-banner-slot' });
        this.team_schedule_place = place;
        this.fill_team_schedule_slot($slot, place);
        return $slot;
    },

    fill_team_schedule_slot: function ($slot, place) {
        $slot.empty();
        if (!place || !place.entry || !place.entry.id || !NEWSBLUR.team_schedules) return;
        var entry = place.entry;
        var members = (place.team && place.team.members) || [];
        var me = NEWSBLUR.Globals.user_id;
        var lang = document.documentElement.lang || 'en';
        var now_sec = Math.floor(Date.now() / 1000);
        var rules = NEWSBLUR.team_schedules;
        var duty = rules.duty_status_line(entry, members, me, now_sec, lang);
        var handoffs = NEWSBLUR.assets.team_handoffs || {};
        var latest = handoffs[String(entry.id)] || null;
        if (!duty && !latest) return;

        if (duty) {
            var faces = _.compact(_.map((duty.on_duty || []).slice(0, 3), function (uid) {
                var m = rules.member_by_id(members, uid);
                return m && NEWSBLUR.Views.Folder.make_face(m, 'small');
            }));
            var can_turn = duty.is_rotation && (duty.viewer_on_duty || (place.team && place.team.can_edit));
            var primary_short = duty.fallback ? gettext('Schedule gap') : duty.primary;
            var $line = $.make('div', {
                className: 'NB-team-notify-banner-line NB-team-duty-line' + (duty.fallback ? ' NB-team-duty-fallback' : '')
            }, _.compact([
                $.make('span', { className: 'NB-team-icon NB-team-icon-clock', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-team-notify-banner-text', title: duty.primary + (duty.next_line ? ' · ' + duty.next_line : '') }, _.compact([
                    faces.length && $.make('span', { className: 'NB-team-faces' }, faces),
                    $.make('b', { dir: 'auto' }, primary_short),
                    duty.next_line && $.make('span', { className: 'NB-team-duty-next', dir: 'auto' }, ' · ' + duty.next_line)
                ])),
                can_turn && $.make('button', {
                    type: 'button',
                    className: 'NB-team-link NB-team-banner-hand-on'
                }, gettext('Hand it on')),
                $.make('button', {
                    type: 'button',
                    className: 'NB-team-link NB-team-banner-handoff-compose'
                }, gettext('Handoff'))
            ]));
            $line.find('.NB-team-banner-hand-on').on('click', _.bind(function (e) {
                e.preventDefault();
                var $btn = $(e.currentTarget).prop('disabled', true);
                var target_fid = entry.schedule_folder_id || entry.id;
                NEWSBLUR.assets.turn_team_rotation(place.team.team_id, target_fid, null, _.bind(function (res) {
                    if (res && res.code > 0) {
                        NEWSBLUR.reader.reload_feeds();
                    } else {
                        $btn.prop('disabled', false);
                    }
                }, this), function () {
                    $btn.prop('disabled', false);
                });
            }, this));
            $line.find('.NB-team-banner-handoff-compose').on('click', _.bind(function (e) {
                e.preventDefault();
                this.team_handoff_composer_open = !this.team_handoff_composer_open;
                this.redraw_team_handoff_slot(false);
            }, this));
            $slot.append($line);
        }

        // story_titles_view.js: gentle shift-end prompt when the viewer's shift ends within 30 minutes (W4).
        var prompt = rules.should_show_shift_end_prompt(entry, me, now_sec, latest);
        if (prompt && !this.team_handoff_composer_open) {
            var next_names = rules.member_names(prompt.next_on_duty, members, me, lang);
            var prompt_text = next_names ?
                interpolate(
                    ngettext('Your shift ends in %(minutes)s minute. Leave a handoff note for %(names)s?',
                        'Your shift ends in %(minutes)s minutes. Leave a handoff note for %(names)s?', prompt.minutes_left),
                    { minutes: prompt.minutes_left, names: next_names },
                    true
                ) :
                interpolate(
                    ngettext('Your shift ends in %(minutes)s minute. Leave a handoff note?',
                        'Your shift ends in %(minutes)s minutes. Leave a handoff note?', prompt.minutes_left),
                    { minutes: prompt.minutes_left },
                    true
                );
            var $prompt = $.make('div', { className: 'NB-team-shift-end-prompt' }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-clock', 'aria-hidden': 'true' }),
                $.make('span', { dir: 'auto' }, prompt_text),
                $.make('button', { type: 'button', className: 'NB-team-link NB-team-shift-end-write' }, gettext('Leave a handoff note'))
            ]);
            $prompt.find('.NB-team-shift-end-write').on('click', _.bind(function (e) {
                e.preventDefault();
                this.team_handoff_composer_open = true;
                this.redraw_team_handoff_slot(false);
            }, this));
            $slot.append($prompt);
        }
    },

    // story_titles_view.js: pinned Handoff note card, composer, and expandable history (Step 18, W4, Q10).
    team_handoff_slot: function (place) {
        var $slot = $.make('div', { className: 'NB-team-handoff-banner-slot' });
        this.team_handoff_place = place;
        this.team_handoff_composer_open = false;
        this.team_handoff_history_open = false;
        this.team_handoff_history = null;
        this.fill_team_handoff_slot($slot, place, false);
        return $slot;
    },

    fill_team_handoff_slot: function ($slot, place, flash) {
        $slot.empty();
        if (!place || !place.entry || !place.entry.id || !NEWSBLUR.team_schedules) return;
        var entry = place.entry;
        var folder_id = entry.id;
        var team_id = place.team && place.team.team_id;
        var members = (place.team && place.team.members) || [];
        var me = NEWSBLUR.Globals.user_id;
        var lang = document.documentElement.lang || 'en';
        var now_sec = Math.floor(Date.now() / 1000);
        var rules = NEWSBLUR.team_schedules;
        var handoffs = NEWSBLUR.assets.team_handoffs || {};
        var note = handoffs[String(folder_id)] || null;
        if (note && !rules.is_handoff_visible(note, now_sec)) note = null;

        if (note) {
            var author_member = rules.member_by_id(members, note.author_id);
            var author_name = note.author || (author_member && author_member.username) || gettext('A teammate');
            var when = note.created_at && NEWSBLUR.team_read_status ?
                NEWSBLUR.team_read_status.relative_time(Math.max(0, now_sec - note.created_at)) : '';
            var pinned = rules.is_handoff_pinned(note, now_sec);
            var target_names = (note.for_users || []).length ?
                rules.join_names(_.pluck(note.for_users, 'username'), lang) : '';
            var can_delete = !!(note.can_delete || note.author_id === me || (place.team && place.team.can_edit));

            var $card = $.make('div', {
                className: 'NB-team-handoff-card' + (flash ? ' NB-team-flash' : '')
            }, _.compact([
                $.make('div', { className: 'NB-team-handoff-head' }, _.compact([
                    author_member && NEWSBLUR.Views.Folder.make_face(author_member, 'small'),
                    $.make('b', { dir: 'auto' }, interpolate(gettext('Handoff from %(name)s'), { name: author_name }, true)),
                    target_names && $.make('span', { className: 'NB-team-handoff-for', dir: 'auto' },
                        interpolate(gettext('for %(names)s'), { names: target_names }, true)),
                    pinned && $.make('span', { className: 'NB-team-handoff-pin' }, gettext('Pinned for shift')),
                    when && $.make('span', { className: 'NB-team-handoff-when' }, when),
                    $.make('span', { className: 'NB-team-handoff-actions' }, _.compact([
                        $.make('button', { type: 'button', className: 'NB-team-link NB-team-handoff-history-btn' },
                            this.team_handoff_history_open ? gettext('Hide history') : gettext('History')),
                        can_delete && $.make('button', { type: 'button', className: 'NB-team-link NB-team-handoff-delete-btn' },
                            gettext('Delete'))
                    ]))
                ])),
                $.make('div', { className: 'NB-team-handoff-body', dir: 'auto' }).text(note.text)
            ]));
            $card.find('.NB-team-handoff-history-btn').on('click', _.bind(function (e) {
                e.preventDefault();
                this.team_handoff_history_open = !this.team_handoff_history_open;
                if (this.team_handoff_history_open && !this.team_handoff_history && team_id) {
                    NEWSBLUR.assets.fetch_team_handoffs(team_id, folder_id, 1, _.bind(function (res) {
                        this.team_handoff_history = (res && res.notes) || [];
                        this.redraw_team_handoff_slot(false);
                    }, this));
                }
                this.redraw_team_handoff_slot(false);
            }, this));
            $card.find('.NB-team-handoff-delete-btn').on('click', _.bind(function (e) {
                e.preventDefault();
                if (!team_id) return;
                $(e.currentTarget).prop('disabled', true);
                NEWSBLUR.assets.delete_team_handoff(team_id, note.id, _.bind(function () {
                    this.team_handoff_history = null;
                    this.redraw_team_handoff_slot(false);
                }, this));
            }, this));
            $slot.append($card);
        }

        if (this.team_handoff_composer_open && team_id) {
            var $composer = $.make('div', { className: 'NB-team-handoff-composer' }, [
                $.make('textarea', {
                    className: 'NB-team-handoff-input',
                    rows: 2,
                    maxlength: 2000,
                    placeholder: gettext('What should the next person on shift watch out for?')
                }),
                $.make('div', { className: 'NB-team-handoff-composer-foot' }, [
                    $.make('span', { className: 'NB-team-handoff-composer-error', role: 'alert' }),
                    $.make('div', { className: 'NB-team-handoff-composer-buttons' }, [
                        $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey NB-team-handoff-cancel' }, gettext('Cancel')),
                        $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green NB-team-handoff-submit' }, gettext('Post handoff'))
                    ])
                ])
            ]);
            $composer.find('.NB-team-handoff-cancel').on('click', _.bind(function (e) {
                e.preventDefault();
                this.team_handoff_composer_open = false;
                this.redraw_team_handoff_slot(false);
            }, this));
            $composer.find('.NB-team-handoff-submit').on('click', _.bind(function (e) {
                e.preventDefault();
                var text = $.trim($composer.find('.NB-team-handoff-input').val());
                if (!text) {
                    $composer.find('.NB-team-handoff-composer-error').text(gettext('Write a short note before posting.'));
                    return;
                }
                var $btn = $(e.currentTarget).prop('disabled', true);
                NEWSBLUR.assets.add_team_handoff(team_id, folder_id, text, _.bind(function (res) {
                    if (res && res.code > 0) {
                        this.team_handoff_composer_open = false;
                        this.team_handoff_history = null;
                        this.redraw_team_handoff_slot(true);
                    } else {
                        $btn.prop('disabled', false);
                        $composer.find('.NB-team-handoff-composer-error').text((res && res.message) || gettext('That handoff note could not be saved.'));
                    }
                }, this), function () {
                    $btn.prop('disabled', false);
                    $composer.find('.NB-team-handoff-composer-error').text(gettext('That handoff note could not be saved.'));
                });
            }, this));
            $slot.append($composer);
        }

        if (this.team_handoff_history_open) {
            var history = this.team_handoff_history;
            var $hist = $.make('div', { className: 'NB-team-handoff-history' }, !history ? [
                $.make('div', { className: 'NB-team-handoff-history-loading' }, gettext('Loading handoff history...'))
            ] : !history.length ? [
                $.make('div', { className: 'NB-team-handoff-history-empty' }, gettext('No earlier handoff notes.'))
            ] : _.map(history, function (item) {
                var item_when = item.created_at && NEWSBLUR.team_read_status ?
                    NEWSBLUR.team_read_status.relative_time(Math.max(0, now_sec - item.created_at)) : '';
                return $.make('div', { className: 'NB-team-handoff-history-row' }, [
                    $.make('div', { className: 'NB-team-handoff-history-meta' }, _.compact([
                        $.make('b', { dir: 'auto' }, item.author || gettext('Former teammate')),
                        item_when && $.make('span', item_when)
                    ])),
                    $.make('div', { className: 'NB-team-handoff-history-text', dir: 'auto' }).text(item.text)
                ]);
            }));
            $slot.append($hist);
        }
    },

    redraw_team_handoff_slot: function (flash) {
        var $handoff = this.$el.find('.NB-team-handoff-banner-slot');
        if ($handoff.length && this.team_handoff_place) {
            this.fill_team_handoff_slot($handoff, this.team_handoff_place, !!flash);
        }
        var $sched = this.$el.find('.NB-team-schedule-banner-slot');
        if ($sched.length && this.team_schedule_place) {
            this.fill_team_schedule_slot($sched, this.team_schedule_place);
        }
    },

    // story_titles_view.js: unacknowledged must read banner line (W1, Q4) linking to the Must read view.
    team_must_read_slot: function (place) {
        var $slot = $.make('div', { className: 'NB-team-must-banner-slot' });
        if (!place || !NEWSBLUR.team_story_state) return $slot;
        var waiting = 0;
        var me = NEWSBLUR.Globals.user_id;
        var members = (place.team && place.team.members) || [];
        if (this.collection) {
            this.collection.each(function (story) {
                var mr = NEWSBLUR.team_story_state.must_read_info(story.get('team_story'), members, me);
                if (mr && !mr.acked) waiting++;
            });
        }
        if (!waiting) return $slot;
        var folder_id = place.kind === 'folder' && place.entry ? place.entry.id : '';
        $slot.append($.make('div', { className: 'NB-team-notify-banner-line NB-team-must-line' }, [
            $.make('span', { className: 'NB-team-icon NB-team-icon-flag', 'aria-hidden': 'true' }),
            $.make('span', { className: 'NB-team-notify-banner-text' }, [
                $.make('b', { dir: 'auto' }, interpolate(ngettext(
                    '%(count)s must read',
                    '%(count)s must read',
                    waiting
                ), { count: waiting }, true))
            ]),
            $.make('button', {
                type: 'button',
                className: 'NB-team-link NB-team-banner-must-show',
                'data-folder-id': folder_id ? String(folder_id) : ''
            }, waiting === 1 ? gettext('Show it') : gettext('Show them'))
        ]));
        return $slot;
    },

    // story_titles_view.js: the notifications line of a team folder's banner, for every teammate who sees the
    // folder. The team's rules and their checkup are asked for the first time a team folder's banner draws and kept
    // for other folders (common/assetmodel.js team_notify_summary). The banner draws at once; when they are still to
    // come, the line goes into its empty slot once they do, so the stories below move by the line's height alone.
    team_notify_slot: function (place) {
        var $slot = $.make('div', { className: 'NB-team-notify-banner-slot' });
        this.team_notify_place = place;
        this.fill_team_notify_slot($slot, place);
        return $slot;
    },

    // story_titles_view.js: puts the line in the slot from what is kept, or when the answer comes, in place of the
    // line already there, which stays until then.
    fill_team_notify_slot: function ($slot, place) {
        var draw = _.bind(function (summary) {
            var $line = summary && this.make_team_notify_line(place, summary);
            $slot.empty();
            if ($line) $slot.append($line);
        }, this);
        var summary = NEWSBLUR.assets.team_notify_summary(place.team.team_id, draw);
        if (summary) draw(summary);
    },

    // story_titles_view.js: this page changed a team rule, so what was kept is gone (common/assetmodel.js
    // forget_team_notify_summary). A team folder's banner on screen asks again and its line is replaced in place,
    // without drawing the story list again, so the stories move only by the line's change in height. With no such
    // banner on screen nothing is asked, and the next banner asks.
    redraw_team_notify_line: function () {
        var $slot = this.$el.find('.NB-team-notify-banner-slot');
        if (!$slot.length || !this.team_notify_place) return;
        this.fill_team_notify_slot($slot, this.team_notify_place);
    },

    // story_titles_view.js: what the folder's rule sends, how often and to whom, whose rule it is when a folder above
    // it holds it, and how many teammates it reaches (common/team_notifications.js banner_line), with Checkup; with no
    // rule, or an Off one, a way to set them in the folder's settings.
    make_team_notify_line: function (place, summary) {
        var assets = NEWSBLUR.assets;
        var notify = NEWSBLUR.team_notifications;
        var entry = place.entry;
        var path = entry.path || [];
        var folder_ids = [];
        for (var depth = path.length; depth > 0; depth--) {
            var holding = assets.team_folder_for_path(path.slice(0, depth));
            if (holding) folder_ids.push(holding.id);
        }
        var members = place.team.members || [];
        var names = function (user_ids) {
            var usernames = _.compact(_.map(user_ids, function (user_id) {
                var member = _.find(members, function (each) { return each.user_id == user_id; });
                return member && member.username;
            }));
            return usernames.length ? NEWSBLUR.Views.Folder.list_names(usernames) : '';
        };
        var line = notify.banner_line(summary.listing, summary.checkup, folder_ids, path[path.length - 1],
            assets.team_root_title(), names);
        var sending = line.rule && line.rule.trigger != 'off';
        var tip_parts = [line.sentences.join(' ')];
        if (sending && line.reach) {
            tip_parts.push(notify.reach_sentence(line.reach));
        }
        var tooltip = tip_parts.join(' ');
        if (sending) {
            var count_label = line.reach && line.reach.count ?
                (line.reach.reaching + '/' + line.reach.count) : gettext('On');
            return $.make('button', {
                type: 'button',
                className: 'NB-team-link NB-team-notify-banner-checkup NB-team-folder-notify-pill' +
                    (line.reach && line.reach.failing.length ? ' NB-team-notify-banner-short' : ''),
                'data-rule-id': line.rule.rule_id,
                title: tooltip,
                'aria-label': tooltip
            }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-bell', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-team-folder-notify-count' }, count_label)
            ]);
        }
        return $.make('button', {
            type: 'button',
            className: 'NB-team-link NB-team-notify-banner-setup NB-team-folder-notify-pill NB-team-notify-banner-none',
            'data-folder-id': entry.id,
            title: tooltip,
            'aria-label': tooltip
        }, [
            $.make('span', { className: 'NB-team-icon NB-team-icon-bell-slash', 'aria-hidden': 'true' })
        ]);
    },

    render_briefing: function (options) {
        this.clear();
        this.$story_titles.scrollTop(0);

        var data = NEWSBLUR.assets.briefing_data;
        var briefings = data.briefings || [];
        var $groups = [];

        // story_titles_view.js: Collect summary + curated stories and load them into the
        // main stories collection so split view, selection, and story detail all work.
        var all_stories = this._collect_briefing_stories(briefings);
        if (all_stories.length) {
            this.collection.reset(all_stories, { added: all_stories.length, silent: true });
            // story_titles_view.js: Manually trigger the story list view to create
            // StoryDetailView instances for split view. We use silent reset above to
            // avoid an infinite loop (this view also listens for reset).
            if (NEWSBLUR.app.story_list) {
                NEWSBLUR.app.story_list.reset_flags();
                NEWSBLUR.app.story_list.render();
                NEWSBLUR.app.story_list.reset_story_positions();
            }
        }
        // story_titles_view.js: Set no_more_stories AFTER reset_flags, because
        // reset_flags->clear() resets it to false.
        this.collection.no_more_stories = !data.has_next_page;

        $groups = this._render_briefing_groups(briefings, data);

        // story_titles_view.js: Banner for non-archive users explaining that briefings
        // are preview-only on their plan — no schedule, and only the first few stories
        // of each briefing are unlocked.
        if (data.is_preview) {
            $groups.unshift(NEWSBLUR.utils.make_archive_callout(
                gettext("You're previewing the first 3 stories of each briefing. Upgrade to unlock every story and automatic briefings on your schedule."),
                { highlight_feature: 'briefing' }
            ));
        }

        if (!briefings.length) {
            var $empty = $.make('div', { className: 'NB-briefing-empty' }, [
                $.make('div', { className: 'NB-briefing-empty-icon' }),
                $.make('div', { className: 'NB-briefing-empty-text' },
                    gettext('No briefings yet.')),
                $.make('div', { className: 'NB-briefing-generate-btn NB-briefing-generate-btn-large' }, gettext('Generate Briefing'))
            ]);
            $groups.push($empty);
        } else {
            // story_titles_view.js: Regenerate button at the bottom of existing briefings
            var $regenerate = $.make('div', { className: 'NB-briefing-regenerate' }, [
                $.make('div', { className: 'NB-briefing-generate-btn NB-briefing-regenerate-btn' }, gettext('Regenerate Briefing'))
            ]);
            $groups.push($regenerate);
        }

        this.$el.html($groups);
        this.end_loading();

        // story_titles_view.js: If generation is in progress, restore progress UI
        if (NEWSBLUR.reader.flags.briefing_generating) {
            this.show_briefing_progress(gettext("Generating..."));
        }

        return this;
    },

    append_briefing_page: function (briefings) {
        var data = NEWSBLUR.assets.briefing_data;

        // story_titles_view.js: Add new stories to the collection for split view
        var new_stories = this._collect_briefing_stories(briefings);
        if (new_stories.length) {
            var previous_count = this.collection.length;
            this.collection.add(new_stories, { silent: true });
            // story_list_view.js keeps the selected story and its editors open when appending a page.
            if (NEWSBLUR.app.story_list && this.collection.length > previous_count) {
                NEWSBLUR.app.story_list.add({ added: this.collection.length - previous_count });
                NEWSBLUR.app.story_list.reset_story_positions();
            }
        }

        this.collection.no_more_stories = !data.has_next_page;

        // story_titles_view.js: Remove the old regenerate/loading elements, append new groups, then re-add
        this.$el.find('.NB-briefing-regenerate').remove();
        this.$el.find('.NB-briefing-loading').remove();

        var $groups = this._render_briefing_groups(briefings, data, { all_collapsed: true });
        var $regenerate = $.make('div', { className: 'NB-briefing-regenerate' }, [
            $.make('div', { className: 'NB-briefing-generate-btn NB-briefing-regenerate-btn' }, gettext('Regenerate Briefing'))
        ]);
        $groups.push($regenerate);

        this.$el.append($groups);

        if (!data.has_next_page) {
            this.show_no_more_stories();
        }
    },

    _collect_briefing_stories: function (briefings) {
        var active_section = NEWSBLUR.reader.flags.briefing_section;
        var all_stories = [];
        _.each(briefings, function (briefing) {
            if (active_section) {
                var section_hashes = (briefing.curated_sections || {})[active_section] || [];
                var section_hash_set = {};
                _.each(section_hashes, function (h) { section_hash_set[h] = true; });
                var section_html = (briefing.section_summaries || {})[active_section];
                if (section_html && briefing.summary_story) {
                    all_stories.push(_.extend({}, briefing.summary_story, {
                        story_content: section_html
                    }));
                }
                _.each(briefing.curated_stories || [], function (story_data) {
                    if (section_hash_set[story_data.story_hash]) {
                        all_stories.push(story_data);
                    }
                });
            } else {
                if (briefing.summary_story) {
                    all_stories.push(briefing.summary_story);
                }
                _.each(briefing.curated_stories || [], function (story_data) {
                    all_stories.push(story_data);
                });
            }
        });
        return all_stories;
    },

    _render_briefing_groups: function (briefings, data, options) {
        options = options || {};
        var active_section = NEWSBLUR.reader.flags.briefing_section;
        var $groups = [];
        var group_index = 0;
        _.each(briefings, function (briefing) {
            var display_briefing = briefing;
            if (active_section) {
                var section_hashes = (briefing.curated_sections || {})[active_section] || [];
                var section_hash_set = {};
                _.each(section_hashes, function (h) { section_hash_set[h] = true; });
                var section_html = (briefing.section_summaries || {})[active_section];
                var section_summary = null;
                if (section_html && briefing.summary_story) {
                    section_summary = _.extend({}, briefing.summary_story, {
                        story_content: section_html
                    });
                }
                display_briefing = _.extend({}, briefing, {
                    summary_story: section_summary,
                    curated_stories: _.filter(briefing.curated_stories || [], function (s) {
                        return section_hash_set[s.story_hash];
                    })
                });
                if (!display_briefing.curated_stories.length && !section_summary) return;
            }
            // story_titles_view.js: Only the first briefing group is expanded,
            // all subsequent ones start collapsed. Paginated groups are always collapsed.
            var group = new NEWSBLUR.Views.BriefingGroupView({
                briefing: display_briefing,
                collection: this.collection,
                collapsed: options.all_collapsed || group_index > 0
            }).render();
            $groups.push(group.el);
            group_index++;
        }, this);
        return $groups;
    },

    show_briefing_loading: function () {
        this.$el.find('.NB-briefing-loading').remove();
        var $loading = $.make('div', { className: 'NB-briefing-loading' }, [
            $.make('div', { className: 'NB-briefing-progress-spinner' }),
            $.make('div', { className: 'NB-briefing-progress-message' }, gettext('Loading more briefings...'))
        ]);
        // story_titles_view.js: Insert loading indicator before the regenerate button
        var $regenerate = this.$el.find('.NB-briefing-regenerate');
        if ($regenerate.length) {
            $regenerate.before($loading);
        } else {
            this.$el.append($loading);
        }
    },

    hide_briefing_loading: function () {
        this.$el.find('.NB-briefing-loading').remove();
    },

    _briefing_target: function () {
        var $target = this.$el.find('.NB-briefing-empty');
        if (!$target.length) {
            $target = this.$el.find('.NB-briefing-regenerate');
        }
        return $target;
    },

    show_briefing_progress: function (message) {
        this.$el.find('.NB-briefing-generate-btn').hide();
        this.$el.find('.NB-briefing-progress').remove();
        this.$el.find('.NB-briefing-error').remove();

        var $progress = $.make('div', { className: 'NB-briefing-progress' }, [
            $.make('div', { className: 'NB-briefing-progress-spinner' }),
            $.make('div', { className: 'NB-briefing-progress-message' }, message)
        ]);

        var $target = this._briefing_target();
        if ($target.length) {
            $target.append($progress);
        }
    },

    hide_briefing_progress: function () {
        this.$el.find('.NB-briefing-progress').remove();
        this.$el.find('.NB-briefing-generate-btn').show();
    },

    show_briefing_error: function (error_message) {
        this.$el.find('.NB-briefing-progress').remove();
        this.$el.find('.NB-briefing-error').remove();

        var $error = $.make('div', { className: 'NB-briefing-error' }, [
            $.make('div', { className: 'NB-briefing-error-message' }, error_message),
            $.make('div', { className: 'NB-briefing-generate-btn NB-briefing-generate-btn-small' }, gettext('Try Again'))
        ]);

        var $target = this._briefing_target();
        if ($target.length) {
            $target.append($error);
        }
    },

    add: function (options) {
        // console.log(['add story_titles', options]);
        var collection = this.collection;
        if (options.added) {
            var on_dashboard = this.options.on_dashboard;
            var on_discover_feed = this.options.on_discover_feed;
            var on_discover_story = this.options.on_discover_story;
            var on_trending_feed = this.options.on_trending_feed;
            var in_trending_view = this.options.in_trending_view;
            var in_popover = this.options.in_popover;
            var in_add_site_view = this.options.in_add_site_view;
            var override_layout = this.options.override_layout;
            var pane_anchor = this.options.pane_anchor;
            var feed_model = this.options.feed_model;
            var on_story_click = this.options.on_story_click;
            var story_layout = this.options.override_layout ||
                NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
            // story_titles_view.js: stories.js insert_realtime_stories names the stories it placed inside the
            // list; a page that loaded is the last stories in the collection.
            var added_models = options.inserted || this.collection.models.slice(-1 * options.added);
            var stories = _.compact(_.map(added_models, function (story) {
                if (story.story_title_view) return;
                return new NEWSBLUR.Views.StoryTitleView({
                    model: story,
                    collection: collection,
                    is_list: story_layout == 'list',
                    is_grid: story_layout == 'grid',
                    is_magazine: story_layout == 'magazine',
                    override_layout: override_layout,
                    pane_anchor: pane_anchor,
                    on_dashboard: on_dashboard,
                    on_discover_feed: on_discover_feed,
                    on_discover_story: on_discover_story,
                    on_trending_feed: on_trending_feed,
                    in_trending_view: in_trending_view,
                    in_popover: in_popover,
                    in_add_site_view: in_add_site_view,
                    feed_model: feed_model,
                    on_story_click: on_story_click
                }).render();
            }));
            var $stories = _.map(stories, function (story) {
                return story.el;
            });
            if (options.inserted) {
                // story_titles_view.js: placed last to first, so the story after each one is already in place.
                var placing = _.sortBy(stories, function (view) {
                    return -collection.indexOf(view.model);
                });
                _.each(placing, function (view) {
                    // story_titles_view.js: before the next story whose row is in this list, skipping any whose
                    // title view lives elsewhere.
                    var next_el = null;
                    for (var i = collection.indexOf(view.model) + 1; i < collection.length && !next_el; i++) {
                        var next_view = collection.at(i).story_title_view;
                        if (next_view && next_view.el.parentNode === this.el) next_el = next_view.el;
                    }
                    if (next_el) {
                        this.el.insertBefore(view.el, next_el);
                    } else {
                        this.$el.append(view.el);
                    }
                }, this);
                this.stories = _.sortBy(this.stories.concat(stories), function (view) {
                    return collection.indexOf(view.model);
                });
            } else {
                this.stories = this.stories.concat(stories);
                this.$el.append($stories);
            }
            // story_titles_view.js: stories from the new stories pill arrive with motion.js arrive instead of the
            // entrance a page of titles gets.
            if (!options.inserted) {
                NEWSBLUR.motion.watch(this, stories, this.$story_titles[0], NEWSBLUR.reader.active_feed, { animate_on_scroll: false });
            }
            if (this.options.on_dashboard || this.options.on_discover_feed || this.options.on_discover_story || this.options.on_trending_feed) {
                var $extras = this.$el.find('.NB-story-title-container .NB-story-title:not(.NB-hidden)').slice(5);
                $extras.addClass('NB-hidden');
            }
            if (this.relevance_groups) this.draw_relevance();
        }
        this.end_loading();
        this.update_magazine_slots();
        if (!options.inserted) this.fill_out();
    },

    // story_titles_view.js: where the rows of these stories are drawn now, before a press moves them (reader.js
    // place_relevance_moves), for their slide. places are each {story_hash}.
    relevance_row_places: function (places) {
        var before = new Map();
        _.each(places, function (place) {
            var story = this.collection.get_by_story_hash(place.story_hash);
            var view = story && story.story_title_view;
            if (view && view.el.parentNode === this.el) before.set(view.el, view.el.getBoundingClientRect());
        }, this);
        return before;
    },

    // story_titles_view.js: after a press in relevance order, the rows it moved go to their new places in the list's
    // order (stories.js move_by_rank), sliding there from where they were drawn (before, common/motion.js slide), and
    // the ones named in lit take a short light; the rows of stories that left the list (stories.js remove_moved) go,
    // torn down as clear() tears down every row, so nothing holds or calls them after. A story that comes back, by a
    // page or by hash, is a new story in the list and gets a row of its own (add). The group headers are drawn again
    // around them. With reduced motion the rows are simply in their new places.
    move_relevance_rows: function (moved, left, before, lit) {
        _.each(left, function (story) {
            var view = story.story_title_view;
            if (!view) return;
            this.stories = _.without(this.stories, view);
            view.destroy();
        }, this);
        var collection = this.collection;
        var placing = _.sortBy(_.compact(_.map(moved, function (story) {
            var view = story.story_title_view;
            return view && view.el.parentNode === this.el ? view : null;
        }, this)), function (view) { return -collection.indexOf(view.model); });
        _.each(placing, function (view) {
            // story_titles_view.js: before the next story whose row is in this list, as add places inserted rows.
            var next_el = null;
            for (var i = collection.indexOf(view.model) + 1; i < collection.length && !next_el; i++) {
                var next_view = collection.at(i).story_title_view;
                if (next_view && next_view !== view && next_view.el.parentNode === this.el) next_el = next_view.el;
            }
            if (next_el) {
                this.el.insertBefore(view.el, next_el);
            } else {
                this.$el.append(view.el);
            }
        }, this);
        this.stories = _.sortBy(this.stories, function (view) { return collection.indexOf(view.model); });
        if (this.relevance_groups) this.draw_relevance();
        if (before) NEWSBLUR.motion.slide(before);
        this.light_relevance_rows(_.filter(moved, function (story) { return _.contains(lit || [], story.get('story_hash')); }));
    },

    // story_titles_view.js: rows a press moved, or brought in by hash at their new place, light once (css/reader/
    // reader.css "Rows a press moved"), unless the reader's motion is off or reduced.
    light_relevance_rows: function (stories) {
        if (!NEWSBLUR.motion.duration(1)) return;
        _.each(stories, function (story) {
            var view = story.story_title_view;
            if (!view || !view.$st) return;
            view.$st.removeClass('NB-relevance-moved');
            void view.$st[0].offsetWidth;
            view.$st.addClass('NB-relevance-moved');
            _.delay(function () { view.$st.removeClass('NB-relevance-moved'); }, 2600);
        });
    },

    depart: function () {
        // story_titles_view.js: reader.js reset_feed fades the rows out while they still have the river
        // class, selection and scroll they were drawn with, and the clear() that follows reuses that copy.
        if (this.departed) return;
        this.departed = true;
        NEWSBLUR.motion.depart(this.el, { snapshot_layout: true });
    },

    clear: function () {
        // console.log(['clear story titles', this.stories.length, this.$el]);
        this.depart();
        this.departed = false;
        if (this.motion_observer) this.motion_observer.disconnect();
        _.invoke(this.stories, 'destroy');
        this.cache = {};
        this.collection.page_fill_outs = 0;
        this.collection.no_more_stories = false;
    },

    // story_titles_view.js: stamp repeating slot classes on visible non-cluster story containers so
    // adaptive Magazine spreads (Broadsheet, Sunday Supplement, Tinted Spread, Cover Story, Mosaic,
    // Alternating) stay aligned even when stories load incrementally, clusters appear, or stories hide.
    update_magazine_slots: function () {
        var story_layout = this.options.override_layout ||
            (NEWSBLUR.reader && NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'));
        var slot_classes = 'NB-mag-first NB-mag-even NB-mag-odd ' +
            'NB-mag-mod5-0 NB-mag-mod5-1 NB-mag-mod5-2 NB-mag-mod5-3 NB-mag-mod5-4 ' +
            'NB-mag-mod6-0 NB-mag-mod6-1 NB-mag-mod6-2 NB-mag-mod6-3 NB-mag-mod6-4 NB-mag-mod6-5';
        var $containers = this.$el.children('.NB-story-title-container');
        if (story_layout != 'magazine') {
            $containers.removeClass(slot_classes);
            return;
        }
        var index = 0;
        $containers.each(function () {
            var $container = $(this);
            $container.removeClass(slot_classes);
            if ($container.hasClass('NB-hidden')) return;
            var classes = [
                index % 2 === 0 ? 'NB-mag-even' : 'NB-mag-odd',
                'NB-mag-mod5-' + (index % 5),
                'NB-mag-mod6-' + (index % 6)
            ];
            if (index === 0) classes.push('NB-mag-first');
            $container.addClass(classes.join(' '));
            index += 1;
        });
    },

    override_grid: function () {
        var $layout = this.$story_titles;
        $layout.removeClass('NB-grid-columns-1 NB-grid-columns-2 NB-grid-columns-3 NB-grid-columns-4 ' +
            'NB-grid-height-xs NB-grid-height-s NB-grid-height-m NB-grid-height-l NB-grid-height-xl');
    },

    // story_titles_view.js: Each premium notice is one complete translated sentence whose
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
        this.$(".NB-end-line").append($notice);
    },

    append_search_premium_only_notification: function () {
        var $notice = $.make('div', { className: 'NB-feed-story-premium-only' }, [
            this.make_premium_only_text(gettext('Search is a %(link_start)spremium feature%(link_end)s.'), 'search')
        ]);
        this.$('.NB-feed-story-premium-only').remove();
        this.$(".NB-end-line").append($notice);
    },

    // ===========
    // = Actions =
    // ===========

    fill_out: function (options) {
        this.snap_back_scroll_position();
        // story_titles_view.js: an Add Site preview (add_site_view.js) shows a few stories of a feed the reader
        // hasn't opened, so it never pages in more of the reader's own.
        if (this.options.in_add_site_view ||
            this.collection.no_more_stories ||
            !this.collection.length ||
            NEWSBLUR.reader.flags.story_titles_closed) {
            return;
        }

        options = options || {};
        // story_titles_view.js: a list in relevance order that has had several pages in a row add nothing waits for
        // the reader to scroll to its end before it asks again (common/relevance_order.js follow), unless it is too
        // short to scroll.
        if (this.collection.relevance && NEWSBLUR.relevance_order.waits(this.collection.relevance)) {
            var scroller = this.$story_titles && this.$story_titles[0];
            if (scroller && scroller.scrollHeight > scroller.clientHeight) return;
        }
        // console.log(['fill out story titles', this.options.on_dashboard ? "dashboard" : "stories", options, NEWSBLUR.assets.flags['no_more_stories'], NEWSBLUR.assets.stories.length, NEWSBLUR.reader.flags.story_titles_closed]);

        if (this.collection.page_fill_outs < NEWSBLUR.reader.constants.FILL_OUT_PAGES &&
            !this.collection.no_more_stories) {
            var $last = this.$('.NB-story-title:visible:last');
            var container_height = this.$story_titles.height();
            // NEWSBLUR.log(["fill out", $last.length && $last.position().top, container_height, $last.length, this.$story_titles.scrollTop()]);
            this.collection.page_fill_outs += 1;
            _.delay(_.bind(function () {
                this.scroll();
            }, this), 10);
        }
    },

    show_loading: function (options) {
        options = options || {};
        if (this.collection.no_more_stories) return;

        var $story_titles = this.$story_titles;
        NEWSBLUR.motion.remove(this.$('.NB-end-line'));
        var $endline = $.make('div', { className: "NB-end-line NB-load-line NB-short" });
        $endline.css({ 'background': '#FFF' });
        this.$el.append($endline);
        NEWSBLUR.motion.enter($endline[0], 0, 10);

        if (options.scroll_to_loadbar) {
            this.pre_load_page_scroll_position = $('#story_titles').scrollTop();
            if (this.pre_load_page_scroll_position > 0) {
                this.pre_load_page_scroll_position += $endline.outerHeight();
            }
            // jQuery's scrollTo adds the list's scroll to an element's offset, which already counts
            // the page's scroll, so a list the page scrolls for gets the row's place in it instead.
            var loadbar = this.page_scrolls() ? $endline.offset().top - $story_titles.offset().top : $endline;
            $story_titles.stop().scrollTo(loadbar, {
                duration: 0,
                axis: 'y',
                easing: 'easeInOutQuint',
                offset: 0,
                queue: false
            });
            this.post_load_page_scroll_position = $('#story_titles').scrollTop();
        } else {
            this.pre_load_page_scroll_position = null;
            this.post_load_page_scroll_position = null;
        }
    },

    check_premium_river: function () {
        var in_river = NEWSBLUR.reader.flags['river_view'] && !NEWSBLUR.reader.flags['timeless_view'];
        var in_timeless_dashboard = this.options.on_dashboard &&
            NEWSBLUR.reader.is_timeless_feed(this.options.on_dashboard.model && this.options.on_dashboard.model.get('river_id'));
        if (!NEWSBLUR.Globals.is_premium &&
            NEWSBLUR.Globals.is_authenticated &&
            !in_timeless_dashboard &&
            (this.options.on_dashboard || this.options.on_discover_feed || this.options.on_discover_story || in_river)) {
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
        var $endbar = this.$story_titles.find('.NB-end-line');
        NEWSBLUR.motion.remove($endbar);

        if (this.collection.no_more_stories) {
            this.show_no_more_stories();
        }
    },

    show_fetching_indicator: function () {
        this.$('.NB-feed-fetching-indicator').remove();
        var $indicator = $.make('div', { className: 'NB-feed-fetching-indicator' }, [
            $.make('div', { className: 'NB-feed-fetching-spinner' }),
            $.make('div', { className: 'NB-feed-fetching-text' }, gettext('Fetching stories...'))
        ]);
        this.$el.prepend($indicator);
        _.defer(function () {
            $indicator.addClass('NB-active');
        });
    },

    hide_fetching_indicator: function () {
        var $indicator = this.$('.NB-feed-fetching-indicator');
        if (!$indicator.length) return;
        $indicator.removeClass('NB-active');
        setTimeout(function () {
            $indicator.remove();
        }, 1000);
    },

    show_no_more_stories: function () {
        NEWSBLUR.motion.remove(this.$('.NB-end-line, .NB-classifier-filter-empty'));
        var filter = NEWSBLUR.reader.flags['classifier_filter'];
        if (filter && !this.collection.length) {
            this.show_classifier_filter_empty(filter);
            return;
        }
        var $end_stories_line = $.make('div', { className: "NB-end-line" }, [
            $.make('div', { className: 'NB-fleuron' })
        ]);
        var story_layout = this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        if (_.contains(['list', 'grid', 'magazine'], story_layout) || NEWSBLUR.reader.is_mark_read_on_scroll_titles()) {
            var pane_height = this.viewport_height();
            var endbar_height = 20;
            var last_story_height = 80;
            endbar_height = pane_height - last_story_height;
            if (endbar_height <= 20) endbar_height = 20;

            var empty_space = pane_height - last_story_height - endbar_height;
            if (empty_space > 0) endbar_height += empty_space + 1;

            // endbar_height /= 2; // Splitting padding between top and bottom
            $end_stories_line.css('paddingBottom', endbar_height);
            // $end_stories_line.css('paddingTop', endbar_height);
            // console.log(["endbar height list", endbar_height, empty_space, pane_height, last_story_height]);
        }

        this.$el.append($end_stories_line);
        NEWSBLUR.motion.enter($end_stories_line.find(".NB-fleuron")[0], 0, 10);
        if (this.relevance_groups) this.relevance_groups.draw();
    },

    show_classifier_filter_empty: function (filter) {
        var active_feed = NEWSBLUR.reader.active_feed;
        var can_widen = active_feed !== 'river:';
        var context = NEWSBLUR.reader.feed_title(active_feed);
        // story_titles_view.js: One complete sentence per filter type, with and without a view name.
        var copy_with_context = {
            'tag': gettext("Tag filters found no stories in %(context)s."),
            'author': gettext("Author filters found no stories in %(context)s."),
            'title': gettext("Title filters found no stories in %(context)s."),
            'url': gettext("URL filters found no stories in %(context)s."),
            'text': gettext("Text filters found no stories in %(context)s.")
        };
        var copy_without_context = {
            'tag': gettext("Tag filters found no stories in this view."),
            'author': gettext("Author filters found no stories in this view."),
            'title': gettext("Title filters found no stories in this view."),
            'url': gettext("URL filters found no stories in this view."),
            'text': gettext("Text filters found no stories in this view.")
        };
        var empty_copy = context ?
            interpolate(copy_with_context[filter.type] || gettext("Filters found no stories in %(context)s."), { context: context }, true) :
            (copy_without_context[filter.type] || gettext("Filters found no stories in this view."));

        var $actions = $.make('div', { className: 'NB-classifier-filter-empty-actions' });
        if (can_widen) {
            $actions.append($.make('button', {
                type: 'button',
                className: 'NB-classifier-filter-empty-widen'
            }, gettext('Search All Site Stories')));
        }
        $actions.append($.make('button', {
            type: 'button',
            className: 'NB-classifier-filter-empty-clear'
        }, gettext('Clear filter')));

        var $icon = $.make('div', { className: 'NB-classifier-filter-empty-icon', 'aria-hidden': 'true' });
        $icon.html('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>');
        this.$el.append($.make('div', { className: 'NB-classifier-filter-empty' }, [
            $icon,
            $.make('div', { className: 'NB-classifier-filter-empty-title' }, interpolate(gettext("No matches for “%(value_1)s”"), {value_1: filter.value}, true)),
            $.make('div', { className: 'NB-classifier-filter-empty-copy' }, empty_copy),
            $actions
        ]));
    },

    widen_classifier_filter: function (e) {
        var filter = NEWSBLUR.reader.flags['classifier_filter'];
        if (!filter) return;
        NEWSBLUR.reader.open_river_stories(null, null, {
            classifier_filter: filter
        });
    },

    // story_titles_view.js: on a phone at rest the page scrolls in place of this list
    // (mobile_layout_view.js Page scroll). The list is then as tall as its rows, its scrollTop is
    // the page's, and the part of it on screen is the window under the screen's bars.
    page_scrolls: function () {
        return !!NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.page_scrolls(this.$story_titles[0]);
    },

    viewport_height: function () {
        return this.page_scrolls() ? NEWSBLUR.app.mobile.page_viewport_height() : this.$story_titles.height();
    },

    snap_back_scroll_position: function () {
        var $story_titles = this.$story_titles;
        if (this.post_load_page_scroll_position == $story_titles.scrollTop() &&
            this.pre_load_page_scroll_position != null &&
            !NEWSBLUR.reader.flags['select_story_in_feed']) {
            $story_titles.stop().scrollTo(this.pre_load_page_scroll_position, {
                duration: 0,
                axis: 'y',
                offset: 0,
                queue: false
            });
        }
    },

    // ============
    // = Bindings =
    // ============

    // story_titles_view.js: toggle .read in place on any rendered cluster source row whose
    // story changed read_status so CSS opacity fades smoothly without re-rendering.
    sync_cluster_source_read_status: function (story) {
        if (!story) return;
        var story_hash = story.get('story_hash');
        if (!story_hash) return;
        var $cluster_rows = this.$('.NB-story-cluster-source, .NB-story-title-cluster');
        if (!$cluster_rows.length) return;

        var read = !!story.get('read_status');
        $cluster_rows.each(function () {
            if (this.getAttribute('data-story-hash') === story_hash) {
                $(this).toggleClass('read', read);
            }
        });
        _.each(this.stories, function (view) {
            var cluster_stories = view.model && view.model.get('cluster_stories');
            if (!cluster_stories) return;
            _.each(cluster_stories, function (cs) {
                if (cs.story_hash === story_hash) {
                    cs.read_status = read ? 1 : 0;
                }
            });
        });
    },

    is_mobile_inline_list: function () {
        return !this.options.override_layout && !!NEWSBLUR.app.mobile &&
            NEWSBLUR.app.mobile.layout() === 'list';
    },

    scroll_to_selected_story: function (story, options) {
        options = options || {};
        var story_title_view = (story && story.story_title_view) ||
            (this.collection.active_story && this.collection.active_story.story_title_view);
        var story_layout = this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        var is_always_scroll_layout = _.contains(['list', 'grid', 'magazine'], story_layout);
        if (!story_title_view) return;
        if (story &&
            !story.get('selected') &&
            !options.force &&
            story_layout != 'grid') return;

        var $selected_story = options.scroll_to_comments
            ? story_title_view.$el.find('.NB-feed-story-comments').first()
            : story_title_view.$el.children('.NB-story-title-wrap').children('.NB-story-title:not(.NB-story-title-cluster)').first();

        if (!$selected_story.length) {
            $selected_story = options.scroll_to_comments
                ? story_title_view.$el.find('.NB-feed-story-comments').first()
                : story_title_view.$el.find('.NB-story-title').first();
        }
        if (!$selected_story.length) return;

        var scroll = $selected_story.position().top;
        // story_titles_view.js: a phone's inline list has little height to spare, so it scrolls
        // past the title row, which the expanded story repeats, to the story itself.
        var $story_detail = !options.scroll_to_comments && this.is_mobile_inline_list() &&
            story_title_view.$el.find('.NB-story-detail').first();
        if ($story_detail && $story_detail.find('.NB-feed-story').length) {
            $selected_story = $story_detail;
            scroll = $story_detail.offset().top - this.$story_titles.offset().top;
        }
        // Measured from the top of the list, where a list scrolling itself measures from its own
        // top edge on screen.
        if (this.page_scrolls()) scroll -= this.$story_titles.scrollTop();
        var position = NEWSBLUR.story_titles_scroll_utils &&
            NEWSBLUR.story_titles_scroll_utils.compute_selected_story_scroll_position({
                element_top: scroll,
                element_height: $selected_story.outerHeight(),
                viewport_height: this.page_scrolls() ? this.viewport_height() : this.$story_titles.outerHeight(),
                container_scroll: this.$story_titles.scrollTop(),
                force: options.force,
                always_scroll: is_always_scroll_layout,
                scroll_up_only: options.scroll_up_only
            });

        if (position == null) return;

        NEWSBLUR.reader.flags['opening_story'] = true;
        this.$story_titles.stop().scrollTo(position, {
            duration: options.immediate ? 0 : NEWSBLUR.motion.duration(260),
            queue: false,
            onAfter: function () {
                NEWSBLUR.reader.flags['opening_story'] = false;
            }
        });
    },

    // ==========
    // = Events =
    // ==========

    scroll: function () {
        var $story_titles = this.$story_titles;
        var scroll_y = $story_titles.scrollTop();

        if (this.options.on_discover_feed || this.options.on_discover_story || this.options.in_add_site_view) {
            return;
        }

        if (!this.options.on_dashboard) {
            if (NEWSBLUR.reader.flags['opening_feed']) return;
            // if (NEWSBLUR.reader.flags['opening_story']) return;
            if (NEWSBLUR.reader.is_mark_read_on_scroll_titles()) {
                this.mark_read_stories_above_scroll(scroll_y);
            }
            if (this.relevance_groups) this.relevance_groups.page_groups();
            if (this.collection.no_more_stories) return;
        }

        var position = $story_titles.position();
        if (!position) return;

        var container_offset = position.top;
        var visible_height = this.viewport_height() * 2;
        var total_height = this.$el.outerHeight() + NEWSBLUR.reader.$s.$feedbar.innerHeight();

        // console.log(["scroll titles", this.options.on_dashboard ? "dashboard" : "stories", visible_height, scroll_y, ">", total_height, this.$el, container_offset]);
        if (visible_height + scroll_y >= total_height) {
            // story_titles_view.js: For briefing view, load next page instead of feed stories
            if (NEWSBLUR.reader.flags.briefing_view) {
                NEWSBLUR.reader.load_next_briefing_page();
            } else {
                NEWSBLUR.reader.load_page_of_feed_stories({ scroll_to_loadbar: false });
            }
        }
    },

    mark_read_stories_above_scroll: function (scroll_y) {
        // story_titles_view.js: the new stories pill's own scroll and the arrival after it aren't reading
        // (reader.js hold_mark_read_for_new_stories).
        if (NEWSBLUR.reader.new_stories_arriving()) return;
        var $story_titles = this.$story_titles;
        var score = NEWSBLUR.reader.get_unread_view_score();
        var unread_stories = [];
        var story_layout = this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        var grid = story_layout == 'grid';
        var point = this.$story_titles.offset();
        var offset = grid ? { top: 100, left: 100 } : { top: 30, left: 30 };
        // story_titles_view.js: in relevance order the row the reader is on sits below the header stuck at the top.
        if (this.relevance_groups) offset.top += this.relevance_groups.header_height();
        var $story_title = $(document.elementFromPoint(point.left + offset.left,
            point.top + offset.top
        )).closest('.' + NEWSBLUR.Views.StoryTitleView.prototype.className);
        var reached_bottom = this.collection.no_more_stories &&
            this.$el.height() - this.viewport_height() - scroll_y <= 0;
        var topstory = _.detect(this.stories, function (view) {
            if (!reached_bottom && view.el == $story_title[0]) return true;
            if (view.model.get('read_status') == 0 && view.model.score() >= score) {
                unread_stories.push(view.model);
            }
        });
        // story_titles_view.js: in relevance order it marks what the reader scrolled past, stories training hides
        // included, and never a story in a collapsed group (common/relevance_order.js scroll_marks).
        if (this.relevance_groups && this.collection.relevance) {
            var rows = _.sortBy(this.stories, function (view) { return this.collection.indexOf(view.model); }, this);
            unread_stories = NEWSBLUR.relevance_order.scroll_marks(this.collection.relevance, _.pluck(rows, 'model'),
                topstory && topstory.model, reached_bottom);
        }
        if (!topstory && !reached_bottom) {
            // console.log(['no closest', topstory, $story_title[0], document.elementFromPoint(offset.left + 20, offset.top + 20)]);
            return;
        }
        // console.log(['closest', $story_title[0], topstory && topstory.model.get('story_title'), unread_stories]);
        if (NEWSBLUR.reader.flags['opening_story']) {
            console.log(['opening story, not marking read', unread_stories]);
            return;
        }
        _.invoke(unread_stories, 'mark_read');
    }

});
