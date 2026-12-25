NEWSBLUR.Views.Folder = Backbone.View.extend({

    className: 'folder',

    tagName: 'li',

    options: {
        depth: 0,
        collapsed: false,
        title: '',
        root: false
    },

    events: {
        "click .NB-feedlist-manage-icon": "show_manage_menu",
        "click .folder_title": "open",
        "click .NB-feedlist-collapse-icon": "collapse_folder",
        "click .NB-feedbar-mark-feed-read": "mark_folder_as_read",
        "click .NB-feedbar-mark-feed-read-expand": "expand_mark_read",
        "click .NB-feedbar-mark-feed-read-time": "mark_folder_as_read_days",
        "click .NB-feedbar-options": "open_options_popover",
        "click .NB-feedbar-discover-container": "open_discover_popover",
        "click .NB-story-title-indicator": "show_hidden_story_titles",
        "mousedown .folder_title": "highlight_feeds",
        "mouseenter": "add_hover_inverse",
        "mouseleave": "remove_hover_inverse",
        "click .NB-team-place-row": "open_team_place"
    },

    initialize: function () {
        _.bindAll(this, 'update_title', 'update_selected', 'delete_folder', 'check_collapsed',
            'update_hidden');

        this.options.folder_title = this.options.folder_title ||
            (this.model && this.model.get('folder_title')) || "";

        if (this.model && !this.options.feed_chooser) {
            // Root folder does not have a model.
            this.model.bind('change:folder_title', this.update_title, this);
            this.model.bind('change:selected', this.update_selected, this);
            this.model.bind('change:selected', this.update_hidden, this);
            this.collection.bind('change:feed_selected', this.update_hidden, this);
            this.collection.bind('change:counts', this.update_hidden, this);
            this.model.bind('delete', this.delete_folder, this);
            if (!this.options.feedbar) {
                this.model.folder_view = this;
            }
        } else if (this.options.feed_chooser) {
            this.collection.sort();
        }

        // Store view reference on DOM element for easy retrieval
        this.$el.data('folder_view', this);
    },

    remove: function () {
        this.destroy();
    },

    destroy: function () {
        if (this.folder_count) {
            this.folder_count.destroy();
        }
        if (this.search_view) {
            this.search_view.remove();
        }
        this.stopListening();
        if (this.model) {
            this.model.unbind(null, null, this);
            if (!this.options.feedbar) {
                this.model.folder_view = null;
            }
        }
        this.$el.empty().remove();
    },

    render: function () {
        var depth = this.options.depth;
        var folder_title = this.options.folder_title || "";
        var feed_chooser = this.options.feed_chooser;
        var organizer = this.options.organizer;
        var hierarchy = this.options.hierarchy;
        var sorting = this.options.sorting;
        var folder_collection = this.collection;
        this.options.collapsed = folder_title && _.contains(NEWSBLUR.Preferences.collapsed_folders, folder_title);
        // folder_view.js: the team folder this row draws, in the feed list only (common/team_feed_list.js).
        this.team_folder = (this.model && !feed_chooser && !organizer && !this.options.feedbar &&
            this.model.team_folder()) || null;
        var team_folder = this.team_folder;
        var $folder = this.render_folder();

        if (!this.options.only_title) {
            var $feeds = _.compact(this.collection.map(function (item) {
                if (item.is_feed()) {
                    // if (!feed_chooser && !item.feed.get('active')) return;
                    var feed_title_view = _.detect(item.feed.views, function (view) {
                        if (view.options.feed_chooser == feed_chooser &&
                            view.options.folder_title == folder_title) {
                            return view;
                        }
                    });
                    if (!feed_title_view) {
                        feed_title_view = new NEWSBLUR.Views.FeedTitleView({
                            model: item.feed,
                            type: 'feed',
                            depth: depth,
                            folder_title: folder_title,
                            folder: folder_collection,
                            team_folder: !!team_folder,
                            feed_chooser: feed_chooser,
                            organizer: organizer,
                            hierarchy: hierarchy,
                            sorting: sorting
                        }).render();
                        item.feed.views.push(feed_title_view);
                        item.feed.folders.push(folder_collection);
                    } else {
                        // Reusing feed titles in chooser needs re-rendering to attach events
                        feed_title_view.render();
                    }
                    return feed_title_view.el;
                } else if (item.is_folder()) {
                    // Reuse old feed views from previous choosers
                    var folder_view = _.detect(item.folder_views, function (view) {
                        if (view.options.feed_chooser == feed_chooser) {
                            return view;
                        }
                    });
                    if (!folder_view) {
                        folder_view = new NEWSBLUR.Views.Folder({
                            model: item,
                            collection: item.folders,
                            depth: depth + 1,
                            feed_chooser: feed_chooser,
                            organizer: organizer,
                            sorting: sorting
                        }).render();
                        item.folder_views.push(folder_view);
                    } else {
                        // Reusing folders need to be re-sorted
                        folder_view.collection.sort();
                        folder_view.render();
                    }
                    return folder_view.el;
                } else {
                    // console.log(["Not a feed or folder", item]);
                }
            }));
            $feeds.push($.make('li', { className: 'feed NB-empty' }));
            this.$('.folder').append($feeds);
        }

        this.check_collapsed({ skip_animation: true });
        this.update_hidden();
        if (this.options.depth > 0) {
            // Only attach to visible folders. Top level has no folder, so wrongly attaches to first child.
            this.$('.folder_title').eq(0).bind('contextmenu', _.bind(this.show_manage_menu_rightclick, this));
        }

        // Store view reference on DOM element (also done in initialize, but ensure it's set after render)
        this.$el.data('folder_view', this);

        return this;
    },

    render_folder: function ($feeds) {
        // folder_view.js: dir="auto" on .folder_title_text isolates the folder name, so a name in
        // another script keeps its punctuation and truncates at its own end (see reader_rtl.css).
        var $folder = _.template('<<%= list_type %> class="folder NB-folder">\
        <% if (!root) { %>\
            <div class="folder_title <% if (depth <= 1) { %>NB-toplevel NB-sticky-sidebar-folder<% } %>">\
                <% if (feedbar) { %>\
                    <div class="NB-feedbar-mark-feed-read-container">\
                        <div class="NB-feedbar-mark-feed-read"><div class="NB-icon"></div></div>\
                        <div class="NB-feedbar-mark-feed-read-time" data-days="1">1d</div>\
                        <div class="NB-feedbar-mark-feed-read-time" data-days="3">3d</div>\
                        <div class="NB-feedbar-mark-feed-read-time" data-days="7">7d</div>\
                        <div class="NB-feedbar-mark-feed-read-time" data-days="14">14d</div>\
                        <div class="NB-feedbar-mark-feed-read-expand"></div>\
                    </div>\
                    <div class="NB-search-container"></div>\
                    <div class="NB-feedbar-options-container">\
                        <span class="NB-feedbar-options">\
                            <div class="NB-icon"></div>\
                            <% \
                              var feed_id = NEWSBLUR.reader.active_feed;\
                              var start_date = NEWSBLUR.reader.flags.date_filter_start;\
                              var end_date = NEWSBLUR.reader.flags.date_filter_end;\
                              if (start_date && end_date) { %>\
                                <% if (start_date === end_date) { %>\
                                <%- interpolate(gettext("Stories on %(date)s"), {date: start_date}, true) %>\
                                <% } else { %>\
                                <%- interpolate(gettext("Stories from %(start_date)s to %(end_date)s"), {start_date: start_date, end_date: end_date}, true) %>\
                                <% } %>\
                                &middot;\
                            <% } else if (start_date) { %>\
                              <%- interpolate(gettext("Stories newer than %(date)s"), {date: start_date}, true) %>\
                              &middot;\
                            <% } else if (end_date) { %>\
                              <%- interpolate(gettext("Stories older than %(date)s"), {date: end_date}, true) %>\
                              &middot;\
                            <% } %>\
                            <%- setting_label(NEWSBLUR.assets.view_setting("river:"+folder_title, "read_filter")) %>\
                            <span class="NB-feedbar-options-order">&middot;\
                            <%- setting_label(NEWSBLUR.assets.view_setting("river:"+folder_title, "order")) %></span>\
                            <% if (has_auto_mark_read) { %>\
                                &middot;\
                                <div class="NB-feedbar-auto-mark-read-icon"></div>\
                            <% } %>\
                        </span>\
                    </div>\
                    <div class="NB-story-title-indicator">\
                        <div class="NB-story-title-indicator-count"></div>\
                        <span class="NB-story-title-indicator-text"><%- gettext("show hidden stories") %></span>\
                    </div>\
                    <% if (show_discover) { %>\
                        <div class="NB-feedbar-discover-container">\
                            <div class="NB-feedbar-discover-icon"></div>\
                            <span class="NB-feedbar-discover-text"><%- gettext("Related Sites") %></span>\
                            <div class="NB-icon"></div>\
                        </div>\
                    <% } %>\
                <% } %>\
                <% var icon_url = $.favicon("river:"+folder_title); %>\
                <% var is_custom = $.icon_url_is_custom(icon_url); %>\
                <div class="NB-folder-icon<% if (is_custom) { %> NB-has-custom-icon<% } %>">\
                    <%= $.favicon_html("river:"+folder_title) %>\
                </div>\
                <div class="NB-feedlist-collapse-icon" title="<% if (is_collapsed) { %><%- gettext("Expand Folder") %><% } else {%><%- gettext("Collapse Folder") %><% } %>"></div>\
                <div class="NB-feedlist-manage-icon" role="button"></div>\
                <span class="folder_title_text" dir="auto">\
                    <span><%- folder_title %></span>\
                </span>\
            </div>\
        <% } %>\
        <% if (!feedbar) { %>\
            <ul class="folder <% if (root) { %>NB-root<% } %>" <% if (is_collapsed) { %>style="display: none"<% } %>>\
            </ul>\
        <% } %>\
        </<%= list_type %>>\
        ', {
            depth: this.options.depth,
            folder_title: this.options.folder_title,
            is_collapsed: this.options.collapsed && !this.options.feed_chooser,
            root: this.options.root,
            feedbar: this.options.feedbar,
            show_discover: NEWSBLUR.assets.preference("show_discover"),
            setting_label: this.setting_label,
            list_type: this.options.feedbar ? 'div' : 'li',
            has_auto_mark_read: (function () {
                var setting = NEWSBLUR.assets.get_folder_auto_mark_read(this.options.folder_title);
                return setting !== null && setting !== undefined;
            }).call(this)
        });

        this.$el.replaceWith($folder);
        this.setElement($folder);
        if (this.team_folder) this.render_team_folder();

        if (this.options.feedbar) {
            this.show_collapsed_folder_count();
            this.search_view = new NEWSBLUR.Views.FeedSearchView({
                feedbar_view: this
            }).render();
            this.$(".NB-search-container").html(this.search_view.$el);
            if (NEWSBLUR.reader.flags.searching) {
                this.search_view.focus_search();
                var $search = this.$("input[name=feed_search]");
                $search.focus();
            }
        }
        return $folder;
    },

    // folder_view.js: Display label for read_filter/order view setting identifiers,
    // which stay untranslated because they are stored preferences and sent to the server.
    setting_label: function (value) {
        var labels = {
            all: gettext("All"),
            unread: gettext("Unread"),
            newest: gettext("Newest"),
            oldest: gettext("Oldest")
        };
        // folder_view.js: Relevance shows as the order only with the plan; without it the list is served Newest first
        // (common/relevance_order.js shown_order).
        if (value == 'relevance') {
            return NEWSBLUR.relevance_order.shown_order(value, NEWSBLUR.Globals) == 'relevance' ?
                gettext("Relevance") : labels.newest;
        }
        return labels[value] || value;
    },

    // folder_view.js: a team folder's row. The team's top level folder carries the team's icon and how many
    // teammates there are, and its whole tree sits on the team's tinted band (reader.css .NB-team-root). Any team
    // folder shows the faces of the teammates assigned to it, with their names in a tooltip.
    render_team_folder: function () {
        var team_folder = this.team_folder;
        var team = NEWSBLUR.assets.team_root();
        var members = (team && team.members) || [];
        var $title = this.$('.folder_title').eq(0);

        this.$el.addClass('NB-team-folder');
        if (team_folder.id && this.$el.attr) {
            this.$el.attr('data-team-folder-id', String(team_folder.id));
        }
        if (team_folder.root) {
            this.$el.addClass('NB-team-root');
            $('.NB-folder-icon', $title).addClass('NB-has-custom-icon').html(
                $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }));
            $('.folder_title_text', $title).append($.make('span', { className: 'NB-team-root-count' },
                interpolate(ngettext('%(count)s teammate', '%(count)s teammates', members.length),
                    { count: members.length }, true)));
            this.render_team_place_rows();
            if (this.stopListening && NEWSBLUR.assets.feeds) {
                this.stopListening(NEWSBLUR.assets.feeds);
                this.listenTo(NEWSBLUR.assets.feeds, 'team:notices_changed team:saved_changed team:place_changed', this.render_team_place_rows);
            }
        } else if (team_folder.id && team_folder.read_mode !== 'personal') {
            this.render_team_presence_dot();
            if (this.stopListening && NEWSBLUR.assets.feeds) {
                this.stopListening(NEWSBLUR.assets.feeds);
                this.listenTo(NEWSBLUR.assets.feeds, 'team:presence_changed', this.render_team_presence_dot);
            }
        }

        // folder_view.js: a folder in read receipts or personal mode carries a small mark after its name, whose tip
        // says the mode (common/team_read_status.js mode_mark), and how many of the sites in it the viewer reads in a
        // more shared way because another folder they get holds them too. Shared, the default, carries none.
        var own_sites = this.collection ? _.compact(this.collection.map(function (item) {
            return item.is_feed() ? item.feed.id : null;
        })) : [];
        var mark = NEWSBLUR.team_read_status.mode_mark(team_folder.read_mode,
            NEWSBLUR.team_read_status.more_shared_count(team_folder.read_mode, own_sites, NEWSBLUR.assets.team_sites));
        if (mark) {
            $('.folder_title_text', $title).append($.make('span', {
                className: 'NB-team-mode-mark NB-team-icon NB-team-icon-' + mark.icon,
                role: 'img',
                'aria-label': mark.tip,
                'data-tip': mark.tip
            }));
        }

        var assignees = _.compact(_.map(team_folder.assignees || [], function (user_id) {
            return _.find(members, function (member) { return member.user_id == user_id; });
        }));
        if (!assignees.length) return;
        $title.addClass('NB-team-has-assignees');
        var names = NEWSBLUR.Views.Folder.list_names(_.pluck(assignees, 'username'));
        var shown = assignees.slice(0, 3);
        // folder_view.js: the faces float beside the unread counts, which show_collapsed_folder_count puts first
        // in the row, so they sit just left of a count of any width, and the folder's name gives way to both.
        $('.folder_title_text', $title).before($.make('div', {
            className: 'NB-team-folder-assignees',
            'data-tip': interpolate(gettext('Assigned to %(names)s'), { names: names }, true)
        }, [
            $.make('span', { className: 'NB-team-faces' }, _.map(shown, function (member) {
                return NEWSBLUR.Views.Folder.make_face(member, 'small');
            }).concat(assignees.length > shown.length ? [
                $.make('span', { className: 'NB-team-faces-more' }, '+' + (assignees.length - shown.length))
            ] : []))
        ]));
    },

    // folder_view.js: live presence green dot on a non-personal team folder's icon (W5, Q12). Faces on the row
    // already mean "assigned", so presence is a green dot with the reader names in its tip.
    render_team_presence_dot: function () {
        var team_folder = this.team_folder;
        if (!team_folder || !team_folder.id || team_folder.read_mode === 'personal') return;
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        var $title = this.$('.folder_title').eq(0);
        var $icon = $title.find ? $title.find('.NB-folder-icon') : null;
        if (!$icon || !$icon.length) return;
        $icon.find('.NB-team-presence-dot').remove();
        if (!team || !NEWSBLUR.team_story_state) return;
        var people = NEWSBLUR.team_story_state.presence_for_folder(
            team_folder.id,
            NEWSBLUR.assets.team_presence,
            NEWSBLUR.Globals.user_id,
            Math.floor(Date.now() / 1000),
            team_folder.read_mode
        );
        if (!people.length) return;
        var name = (team_folder.path && team_folder.path[team_folder.path.length - 1]) || '';
        var tip = NEWSBLUR.team_story_state.presence_line_text(
            people, team.members || [], document.documentElement.lang || 'en', name
        );
        $icon.append($.make('span', {
            className: 'NB-team-presence-dot',
            'data-tip': tip,
            role: 'img',
            'aria-label': tip
        }));
    },

    // folder_view.js: team place rows inside the team root band: "For you" first (above the folders) with a filled
    // team-blue unread count, then "Saved by the team" (with team tags underneath only while the board is open) and
    // "Shared by the team" at the bottom of the band.
    render_team_place_rows: function () {
        if (!this.team_folder || !this.team_folder.root || !this.$el.children) return;
        var $ul = this.$el.children('ul.folder').first();
        if (!$ul.length) return;
        $ul.children('.NB-team-place-row, .NB-team-tag-rows').remove();

        var active_place = NEWSBLUR.reader && NEWSBLUR.reader.flags && NEWSBLUR.reader.flags.team_place_view;
        var active_tag = NEWSBLUR.reader && NEWSBLUR.reader.flags && NEWSBLUR.reader.flags.team_board_tag;
        var unread = NEWSBLUR.assets.team_notices_unread || 0;
        var saved = NEWSBLUR.assets.team_saved || {};
        var saved_total = saved.total || 0;
        var saved_tags = Array.isArray(saved.tags) ? saved.tags : [];

        var make_count = function (count) {
            if (!count) return null;
            return $.make('div', { className: 'feed_counts' }, [
                $.make('div', { className: 'feed_counts_floater' }, [
                    $.make('div', { className: 'unread_neutral' }, [
                        $.make('span', { className: 'unread_count unread_count_positive unread_count_empty' }, '0'),
                        $.make('span', { className: 'unread_count unread_count_neutral unread_count_full' }, String(count)),
                        $.make('span', { className: 'unread_count unread_count_negative unread_count_empty' }, '0')
                    ])
                ])
            ]);
        };

        var $for_you = $.make('li', {
            className: 'feed NB-team-place-row NB-team-place-foryou' + (active_place === 'foryou' ? ' selected NB-selected' : ''),
            'data-place': 'foryou',
            role: 'button'
        }, _.compact([
            unread > 0 && $.make('div', { className: 'feed_counts' }, [
                $.make('div', { className: 'feed_counts_floater' }, [
                    $.make('div', { className: 'NB-team-foryou-count' }, String(unread))
                ])
            ]),
            $.make('span', { className: 'NB-team-place-icon' }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-foryou', 'aria-hidden': 'true' })
            ]),
            $.make('span', { className: 'feed_title', dir: 'auto' }, gettext('For you')),
            $.make('div', { className: 'NB-feed-highlight' })
        ]));

        var $saved = $.make('li', {
            className: 'feed NB-team-place-row NB-team-place-board' +
                (saved_total ? ' unread_neutral' : '') +
                (active_place === 'board' && !active_tag ? ' selected NB-selected' : ''),
            'data-place': 'board',
            role: 'button'
        }, _.compact([
            make_count(saved_total),
            $.make('span', { className: 'NB-team-place-icon' }, [
                $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + 'img/icons/nouns/saved-stories.svg', className: 'feed_favicon', alt: '' })
            ]),
            $.make('span', { className: 'feed_title', dir: 'auto' }, gettext('Saved by the team')),
            $.make('div', { className: 'NB-feed-highlight' })
        ]));

        var $tag_rows = null;
        if (active_place === 'board' && saved_tags.length) {
            $tag_rows = $.make('ul', { className: 'folder NB-team-tag-rows' }, _.map(saved_tags, function (t) {
                return $.make('li', {
                    className: 'feed NB-team-place-row NB-team-tag-row' + (active_tag === t.tag ? ' selected NB-selected' : ''),
                    'data-place': 'board',
                    'data-tag': t.tag,
                    role: 'button'
                }, [
                    $.make('div', { className: 'feed_counts' }, [
                        $.make('div', { className: 'feed_counts_floater' }, [
                            $.make('div', { className: 'NB-team-tag-count' }, String(t.count))
                        ])
                    ]),
                    $.make('span', { className: 'NB-team-place-icon' }, [
                        $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + 'img/icons/nouns/tag.svg', className: 'feed_favicon', alt: '' })
                    ]),
                    $.make('span', { className: 'feed_title', dir: 'auto' }, t.tag),
                    $.make('div', { className: 'NB-feed-highlight' })
                ]);
            }));
        }

        var $shared = $.make('li', {
            className: 'feed NB-team-place-row NB-team-place-shared' + (active_place === 'shared' ? ' selected NB-selected' : ''),
            'data-place': 'shared',
            role: 'button'
        }, [
            $.make('span', { className: 'NB-team-place-icon' }, [
                $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + 'img/icons/nouns/all-shares.svg', className: 'feed_favicon', alt: '' })
            ]),
            $.make('span', { className: 'feed_title', dir: 'auto' }, gettext('Shared by the team')),
            $.make('div', { className: 'NB-feed-highlight' })
        ]);

        $ul.prepend($for_you);
        var $empty = $ul.children('li.NB-empty').last();
        var tail = _.compact([$saved, $tag_rows, $shared]);
        if ($empty.length) {
            _.each(tail, function ($row) { $empty.before($row); });
        } else {
            _.each(tail, function ($row) { $ul.append($row); });
        }
    },

    open_team_place: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var $row = $(e.currentTarget);
        var place = $row.attr('data-place');
        var tag = $row.attr('data-tag') || null;
        if (place === 'foryou' && NEWSBLUR.reader.open_team_for_you) {
            NEWSBLUR.reader.open_team_for_you();
        } else if (place === 'board' && NEWSBLUR.reader.open_team_board) {
            NEWSBLUR.reader.open_team_board({ tag: tag });
        } else if (place === 'shared' && NEWSBLUR.reader.open_team_shares) {
            NEWSBLUR.reader.open_team_shares();
        }
    },

    // folder_view.js: a folder's title is text, never markup. A team folder's title is chosen by a manager and
    // shows in every teammate's feed list.
    update_title: function () {
        this.$('.folder_title_text span').eq(0).text(this.model.get('folder_title'));
    },

    update_selected: function () {
        this.$el.toggleClass('NB-selected', this.model.get('selected'));
    },

    update_hidden: function () {
        if (!this.model) return;

        var has_unreads = this.model.has_unreads({ include_selected: true });
        if (!has_unreads && NEWSBLUR.assets.preference('hide_read_feeds')) {
            this.$el.addClass('NB-hidden');
        } else {
            this.$el.removeClass('NB-hidden');
        }
    },

    // ===========
    // = Actions =
    // ===========

    check_collapsed: function (options) {
        options = options || {};
        var self = this;
        if (!this.options.folder_title || !this.options.folder_title.length) return;

        var show_folder_counts = NEWSBLUR.assets.preference('folder_counts');
        var collapsed = _.contains(NEWSBLUR.Preferences.collapsed_folders, this.options.folder_title);
        if (collapsed || show_folder_counts) {
            this.show_collapsed_folder_count(options);
        }
    },

    show_collapsed_folder_count: function (options) {
        options = options || {};
        var $folder_title = this.$('.folder_title').eq(0);
        var $counts = $('.feed_counts_floater', $folder_title);
        var $river = $('.NB-feedlist-collapse-icon', $folder_title);

        this.$el.addClass('NB-folder-collapsed');
        $counts.remove();

        if ($folder_title.hasClass('NB-hover')) {
            $river.animate({ 'opacity': 0 }, { 'duration': options.skip_animation ? 0 : 100 });
            $folder_title.addClass('NB-feedlist-folder-title-recently-collapsed');
            $folder_title.one('mouseover', function () {
                $river.css({ 'opacity': '' });
                $folder_title.removeClass('NB-feedlist-folder-title-recently-collapsed');
            });
        }

        if (this.folder_count) {
            this.folder_count.destroy();
        }
        this.folder_count = new NEWSBLUR.Views.UnreadCount({
            collection: this.collection
        }).render();
        var $counts = this.folder_count.$el;
        if (this.options.feedbar) {
            this.$('.NB-story-title-indicator-count').html($counts.clone());
        } else {
            $folder_title.prepend($counts.css({
                'opacity': 0
            }));
        }
        $counts.animate({ 'opacity': 1 }, { 'duration': options.skip_animation ? 0 : 400 });
    },

    hide_collapsed_folder_count: function () {
        var $folder_title = this.$('.folder_title').eq(0);
        var $counts = $('.feed_counts_floater', $folder_title);
        var $river = $('.NB-feedlist-collapse-icon', $folder_title);

        $counts.animate({ 'opacity': 0 }, {
            'duration': 300
        });

        $river.animate({ 'opacity': .6 }, { 'duration': 400 });
        $folder_title.removeClass('NB-feedlist-folder-title-recently-collapsed');
        $folder_title.one('mouseover', function () {
            $river.css({ 'opacity': '' });
            $folder_title.removeClass('NB-feedlist-folder-title-recently-collapsed');
        });
    },

    // ==========
    // = Events =
    // ==========

    open: function (e) {
        if (this.options.feed_chooser) return;
        e.preventDefault();
        e.stopPropagation();
        var $folder = $(e.currentTarget).closest('li.folder');
        if ($folder[0] != this.el) return;
        if ($(e.currentTarget)[0] != this.$('.folder_title')[0]) return;
        if (e.which >= 2) return;
        if (e.which == 1 && $('.NB-menu-manage-container:visible').length) return;

        NEWSBLUR.reader.open_river_stories(this.$el, this.model);
    },

    show_manage_menu_rightclick: function (e) {
        if (!e.mobile_long_press && !NEWSBLUR.assets.preference('show_contextmenus')) return;

        return this.show_manage_menu(e);
    },

    show_manage_menu: function (e) {
        if (this.options.feed_chooser) return;
        e.preventDefault();
        e.stopPropagation();

        NEWSBLUR.reader.show_manage_menu('folder', this.$el, {
            toplevel: this.options.depth == 0,
            folder_title: this.options.folder_title,
            rightclick: e.which >= 2
        });

        return false;
    },

    add_hover_inverse: function () {
        if (this.$el.offset().top > $(window).height() - 246) {
            this.$el.addClass('NB-hover-inverse');
        }
    },

    remove_hover_inverse: function () {
        this.$el.removeClass('NB-hover-inverse');
    },

    delete_folder: function () {
        this.$el.slideUp(500);

        var feed_ids_in_folder = this.model.feed_ids_in_folder();
        if (_.contains(feed_ids_in_folder, NEWSBLUR.reader.active_feed)) {
            NEWSBLUR.reader.reset_feed();
            NEWSBLUR.reader.show_splash_page();
        }
    },

    collapse_folder: function (e, options) {
        e.preventDefault();
        e.stopPropagation();
        options = options || {};
        var self = this;
        var $children = this.$el.children('ul.folder');
        var $folder = $(e.currentTarget).closest('li.folder');
        if ($folder[0] != this.el) return;
        $children.stop(true, true);

        // Hiding / Collapsing
        if (options.force_collapse ||
            ($children.length &&
                $children.eq(0).is(':visible') &&
                !this.collection.collapsed)) {
            NEWSBLUR.log(["hiding folder", $children, this.collection, this.options.folder_title]);
            // Don't save preference in feed_chooser mode (temporary collapse)
            if (!this.options.feed_chooser) {
                NEWSBLUR.assets.collapsed_folders(this.options.folder_title, true);
            }
            this.collection.collapsed = true;
            this.$el.addClass('NB-folder-collapsed');
            $children.animate({ 'opacity': 0 }, {
                'queue': false,
                'duration': options.force_collapse ? 0 : NEWSBLUR.motion.fade_duration(100),
                'complete': function () {
                    self.show_collapsed_folder_count();
                    self.show_folder_highlight_status();
                    $children.slideUp({
                        'duration': NEWSBLUR.motion.duration(170),
                        'easing': 'easeOutQuart'
                    });
                }
            });
        }
        // Showing / Expanding
        else if ($children.length &&
            (this.collection.collapsed || !$children.eq(0).is(':visible'))) {
            NEWSBLUR.log(["showing folder", this.collection, this.options.folder_title]);
            // Don't save preference in feed_chooser mode (temporary collapse)
            if (!this.options.feed_chooser) {
                NEWSBLUR.assets.collapsed_folders(this.options.folder_title, false);
            }
            this.collection.collapsed = false;
            this.$el.removeClass('NB-folder-collapsed');
            // Remove folder highlight status when expanding
            this.$('.folder_title').eq(0).find('.NB-folder-highlight-status').remove();
            if (!NEWSBLUR.assets.preference('folder_counts')) {
                this.hide_collapsed_folder_count();
            }
            $children.css({ 'opacity': 1 }).slideDown({
                'duration': NEWSBLUR.motion.duration(260),
                'easing': 'easeInOutCubic'
            });
            // folder_view.js skips clipping against $children so slideDown's initial zero height does not suppress the cascade.
            NEWSBLUR.motion.cascade($children.children().toArray(), 12, { opening: $children[0] });
        }
    },

    all_children_highlighted: function () {
        var folder_title = this.options.folder_title;
        var all_children_highlighted = this.collection.all(function (item) {
            if (item.is_feed()) {
                var view = _.any(item.feed.views, function (view) {
                    return view.options.feed_chooser &&
                        view.options.folder_title == folder_title;
                });

                if (!view) return true;

                return item.feed.highlighted_in_folder(folder_title);
            } else if (item.is_folder()) {
                return _.all(item.folder_views, function (view) {
                    if (!view.options.feed_chooser) return true;
                    return view.all_children_highlighted();
                });
            }
            return true;
        });

        return all_children_highlighted;
    },

    no_children_highlighted: function () {
        var folder_title = this.options.folder_title;
        var no_children_highlighted = this.collection.all(function (item) {
            if (item.is_feed()) {
                var view = _.any(item.feed.views, function (view) {
                    return view.options.feed_chooser &&
                        view.options.folder_title == folder_title;
                });

                if (!view) return true;

                return !item.feed.highlighted_in_folder(folder_title);
            } else if (item.is_folder()) {
                return _.all(item.folder_views, function (view) {
                    if (!view.options.feed_chooser) return true;
                    return view.no_children_highlighted();
                });
            }
            return true;
        });

        return no_children_highlighted;
    },

    show_folder_highlight_status: function () {
        if (!this.options.feed_chooser) return;

        var $folder_title = this.$('.folder_title').eq(0);
        var $status = $folder_title.find('.NB-folder-highlight-status');

        // Remove existing status
        $status.remove();

        // Only show status if folder is collapsed
        if (!this.$el.hasClass('NB-folder-collapsed')) return;

        var all_highlighted = this.all_children_highlighted();
        var none_highlighted = this.no_children_highlighted();

        if (all_highlighted) {
            $folder_title.append($.make('span', { className: 'NB-folder-highlight-status NB-folder-on' }, gettext('ON')));
        } else if (none_highlighted) {
            $folder_title.append($.make('span', { className: 'NB-folder-highlight-status NB-folder-off' }, gettext('OFF')));
        }
        // If mixed, don't show any status
    },

    highlighted_count_unique_folders: function () {
        var folder_title = this.options.folder_title;
        var count = this.collection.reduce(function (memo, item) {
            if (item.is_feed()) {
                var view = _.detect(item.feed.views, function (view) {
                    return view.options.feed_chooser &&
                        view.options.folder_title == folder_title;
                });

                if (!view) return memo;

                return item.feed.highlighted_in_folder(folder_title) ? memo + 1 : memo;
            } else {
                return memo + _.reduce(item.folder_views, function (m, view) {
                    if (!view.options.feed_chooser) return m;
                    return m + view.highlighted_count_unique_folders();
                }, 0);
            }
        }, 0);

        return count;
    },

    highlighted_count: function () {
        var count = NEWSBLUR.assets.feeds.reduce(function (memo, item) {
            var view = _.detect(item.views, function (view) {
                return view.options.feed_chooser;
            });

            if (!view) return memo;

            var folders = item.get('highlighted_in_folders');
            return (folders && folders.length) ? memo + 1 : memo;
        }, 0);

        return count;
    },

    highlight_feeds: function (options) {
        options = options || {};
        if (!this.options.feed_chooser) return;
        // Don't toggle selection when clicking the collapse icon
        if (options.target && $(options.target).hasClass('NB-feedlist-collapse-icon')) return;
        var $folder = options.currentTarget && $(options.currentTarget).closest('li.folder');
        if ($folder && $folder[0] != this.el) return;
        var all_children_highlighted = this.all_children_highlighted();
        if (options.force_highlight) all_children_highlighted = false;
        if (options.force_deselect) all_children_highlighted = true;
        var folder_title = this.options.folder_title;

        this.collection.each(function (item) {
            if (item.is_feed()) {
                var view = _.detect(item.feed.views, function (view) {
                    if (view.options.feed_chooser &&
                        view.options.folder_title == folder_title) {
                        return view;
                    }
                });

                if (!view) return;

                if (all_children_highlighted) {
                    view.highlight(false, true);
                } else {
                    view.highlight(true, false);
                }
            } else if (item.is_folder()) {
                _.each(item.folder_views, function (view) {
                    if (!all_children_highlighted) {
                        view.highlight_feeds({ force_highlight: true });
                    } else {
                        view.highlight_feeds({ force_deselect: options.force_deselect });
                    }
                });
            }
        });
    },

    highlighted_feeds: function (options, feeds) {
        if (!this.options.feed_chooser) return feeds;
        options = options || {};
        feeds = feeds || [];

        var folder_title = this.options.folder_title;
        var collection = options.collection || this.collection;

        // If using overridden collection, only use for root level. Used for organizer.
        if (options.collection) delete options.collection;

        collection.each(function (item) {
            if (item.is_feed() && item.feed.get('highlighted')) {
                if (_.contains(item.feed.get('highlighted_in_folders'), folder_title)) {
                    feeds.push([item.feed.id, folder_title]);
                }
            } else if (item.is_folder()) {
                _.each(item.folder_views, function (view) {
                    feeds = view.highlighted_feeds(options, feeds);
                });
            }
        });

        return feeds;
    },

    mark_folder_as_read: function (e, days_back) {
        var self = this;
        var $container = this.$('.NB-feedbar-mark-feed-read-container');
        if ($container.length && NEWSBLUR.reader.should_confirm_mark_read('folder', this.model.feed_ids_in_folder())) {
            NEWSBLUR.reader.show_mark_read_confirm($container, function () {
                NEWSBLUR.reader.mark_folder_as_read(self.model, days_back);
                $container.fadeOut(400);
            }, { days: days_back });
            return;
        }
        // folder_view.js: a mark that reaches teammates asks in these controls first (reader.js mark_feeds_as_read),
        // so they fade once it is sent.
        NEWSBLUR.reader.mark_folder_as_read(this.model, days_back, null, {
            $container: $container.length ? $container : null,
            anchor: $container.length ? null : this.$el,
            on_sent: function () { $container.fadeOut(400); }
        });
    },

    mark_folder_as_read_days: function (e) {
        var days = parseInt($(e.target).data('days'), 10);
        this.mark_folder_as_read(e, days);
    },

    expand_mark_read: function () {
        NEWSBLUR.Views.FeedTitleView.prototype.expand_mark_read.call(this);
    },

    open_options_popover: function () {
        NEWSBLUR.FeedOptionsPopover.create({
            anchor: this.$(".NB-feedbar-options"),
            feed_id: "river:" + this.options.folder_title
        });
    },

    show_hidden_story_titles: function () {
        NEWSBLUR.app.story_titles_header.show_hidden_story_titles();
    },

    open_discover_popover: function () {
        NEWSBLUR.DiscoverFeedsPopover.create({
            anchor: this.$(".NB-feedbar-discover-container"),
            feed_ids: this.model.feed_ids_in_folder(),
            selected_folder_title: this.options.folder_title
        });
    }

}, {

    // folder_view.js: a teammate as a small round face, their photo or their initial on the hue the team dialog
    // gives their username (common/team_feed_list.js hue). Usernames stay as they are.
    make_face: function (member, size) {
        var class_name = 'NB-team-face' + (size ? ' NB-team-face-' + size : '');
        var username = member.username || '';
        if (member.photo_url) {
            return $.make('img', { className: class_name + ' NB-team-face-photo', src: member.photo_url, alt: '' });
        }
        return $.make('span', {
            className: class_name,
            style: '--nb-avatar-hue: ' + NEWSBLUR.team_feed_list.hue(username),
            'aria-hidden': 'true'
        }).text((username.charAt(0) || '?').toUpperCase());
    },

    // folder_view.js: names joined the way the reader's language joins a list ("maya and devon").
    list_names: function (names) {
        if (window.Intl && Intl.ListFormat) {
            return new Intl.ListFormat(document.documentElement.lang || 'en', { type: 'conjunction' }).format(names);
        }
        return names.join(', ');
    }

});
