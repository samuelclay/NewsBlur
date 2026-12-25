NEWSBLUR.Views.FeedTitleView = Backbone.View.extend({

    options: {
        depth: 0,
        selected: false
    },

    flags: {},

    events: {
        "dblclick .feed_counts": "dblclick_mark_feed_as_read",
        "dblclick": "open_feed_link",
        "click .NB-feedbar-mark-feed-read": "mark_feed_as_read",
        "click .NB-feedbar-mark-feed-read-time": "mark_feed_as_read_days",
        "click .NB-feedbar-mark-feed-read-expand": "expand_mark_read",
        "click .NB-feedbar-train-feed": "open_trainer",
        "click .NB-feedbar-statistics": "open_statistics",
        "click .NB-feedlist-manage-icon": "show_manage_menu",
        "click .feed > .feed_favicon": "show_manage_menu",
        "click .NB-feedbar-options": "open_options_popover",
        "click .NB-feedbar-discover-container": "open_discover_popover",
        "click": "open",
        "mousedown": "highlight_event",
        "mouseenter": "add_hover_inverse",
        "mouseleave": "remove_hover_inverse"
    },

    initialize: function () {
        _.bindAll(this, 'render', 'delete_feed', 'changed', 'render_updated_time');
        if (!this.options.feed_chooser) {
            this.listenTo(this.model, 'change', this.changed);
            this.listenTo(this.model, 'change:updated', this.render_updated_time);
        } else {
            this.listenTo(this.model, 'change:highlighted', this.render);
        }

        if (this.model.is_social() && !this.model.get('feed_title')) {
            var profile = NEWSBLUR.assets.user_profiles.get(this.model.get('user_id')) || {};
            this.model.set('feed_title', profile.feed_title);
        }
    },

    changed: function (model, options) {
        options = options || {};
        var changes = _.keys(this.model.changedAttributes());
        // feed_title_view.js: a row draws none of a site's notification fields, which a team rule change sets on many
        // sites at once (common/assetmodel.js take_feed_notifications).
        var ignore_attributes = ['notification_types', 'notification_filter', 'notification_frequency', 'team_notifications', 'notification_own'];

        var only_ignored = !_.any(changes, function (key) {
            return !_.contains(ignore_attributes, key);
        });
        if (only_ignored) {
            return;
        }
        var counts_changed = _.any(changes, function (key) {
            return _.contains(['ps', 'nt', 'ng'], key);
        });
        var only_counts_changed = !_.any(changes, function (key) {
            return !_.contains(['ps', 'nt', 'ng'], key);
        });
        var only_selected_changed = !_.any(changes, function (key) {
            return key != 'selected';
        });

        if (only_counts_changed) {
            var counts = this.model.unread_counts();
            this.add_extra_classes(counts);
            this.$('.NB-feed-unread-line').html(this.unread_line(counts));
            if (this.el && this.el.style) {
                this.el.style.setProperty('--fl-meter', this.meter_pct(counts) + '%');
            }
            if (!options.instant) this.flash_changes();
        } else if (only_selected_changed) {
            this.select_feed(options);
        } else {
            this.render();
            if (!options.instant && counts_changed) this.flash_changes();
        }
    },

    remove: function () {
        if (this.counts_view) {
            this.counts_view.destroy();
        }
        if (this.search_view) {
            this.search_view.remove();
        }

        this.stopListening(this.model);
        Backbone.View.prototype.remove.call(this);
    },

    // feed_title_view.js: dir="auto" on .feed_title isolates the feed name, so a title in another
    // script keeps its punctuation and truncates at its own end (see media/css/reader/reader_rtl.css).
    render: function () {
        var feed = this.model;
        var counts = feed.unread_counts();
        var extra_classes = this.extra_classes(counts);
        var $feed = $(_.template('<<%= list_type %> class="feed <% if (selected) { %>selected<% } %> <%= extra_classes %> <% if (highlighted) { %>NB-highlighted<% } %> <% if (toplevel) { %>NB-toplevel<% } %> <% if (disable_hover) { %>NB-no-hover<% } %> <% if (site_color && site_is_light) { %>NB-fl-site-light<% } %>" data-id="<%= feed.id %>" style="<% if (site_color) { %>--fl-site: #<%= site_color %>;<% } %>--fl-meter: <%= meter_pct %>%">\
          <div class="feed_counts">\
          </div>\
          <% if (type == "story") { %>\
              <div class="NB-feedbar-mark-feed-read-container">\
                   <div class="NB-feedbar-mark-feed-read" role="button"><div class="NB-icon"></div></div>\
                   <div class="NB-feedbar-mark-feed-read-time" data-days="1" role="button">1d</div>\
                   <div class="NB-feedbar-mark-feed-read-time" data-days="3" role="button">3d</div>\
                   <div class="NB-feedbar-mark-feed-read-time" data-days="7" role="button">7d</div>\
                   <div class="NB-feedbar-mark-feed-read-time" data-days="14" role="button">14d</div>\
                   <div class="NB-feedbar-mark-feed-read-expand" role="button"></div>\
              </div>\
              <div class="NB-search-container"></div>\
              <div class="NB-feedbar-options-container">\
                  <span class="NB-feedbar-options" role="button">\
                      <div class="NB-icon"></div>\
                      <% \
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
                      <%- setting_label(read_filter) %>\
                      <span class="NB-feedbar-options-order">&middot;\
                      <%- setting_label(NEWSBLUR.assets.view_setting(feed.id, "order")) %></span>\
                      <% if (has_notifications && has_notifications.length) { %>\
                          &middot;\
                          <div class="NB-feedbar-notifications-icon"></div>\
                      <% } %>\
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
                    <% if (feed.get("similar_feeds") && feed.get("similar_feeds").length) { %>\
                        <% _.map(feed.get("similar_feeds"), (feed_id) => { %>\
                            <%= $.favicon_html(feed_id) %>\
                        <% }); %>\
                    <% } else { %>\
                        <span class="NB-feedbar-discover-text"><%- gettext("Related Sites") %></span>\
                    <% } %>\
                    <div class="NB-icon"></div>\
                </div>\
              <% } %>\
          <% } %>\
          <%= $.favicon_html(feed, { role: type == "story" ? "button" : null }) %>\
          <span class="feed_title" dir="auto">\
            <% if (title_markup) { %><%= title_markup %><% } else { %><%- NEWSBLUR.text_utils.decode_entities(feed.get("feed_title")) %><% } %>\
          </span>\
          <% if (type == "feed") { %>\
              <span class="NB-feed-unread-line"><%= unread_line %></span>\
          <% } %>\
          <div class="NB-feed-exception-icon"></div>\
          <div class="NB-feed-unfetched-icon"></div>\
          <div class="NB-feedlist-manage-icon" role="button"></div>\
          <div class="NB-feed-highlight"></div>\
          <% if (organizer) { %>\
              <div class="NB-feed-organizer-sort NB-feed-organizer-subscribers">\
                <%- interpolate(ngettext("%(count)s subscriber", "%(count)s subscribers", feed.get("num_subscribers")), {count: Inflector.commas(feed.get("num_subscribers"))}, true) %>\
              </div>\
              <div class="NB-feed-organizer-sort NB-feed-organizer-laststory">\
                <%= feed.relative_last_story_date() %>\
              </div>\
              <div class="NB-feed-organizer-sort NB-feed-organizer-monthlycount">\
                <%- interpolate(ngettext("%(count)s story/month", "%(count)s stories/month", feed.get("average_stories_per_month")), {count: Inflector.commas(feed.get("average_stories_per_month"))}, true) %>\
              </div>\
              <div class="NB-feed-organizer-sort NB-feed-organizer-opens">\
                <%- interpolate(ngettext("%(count)s open", "%(count)s opens", feed.get("feed_opens")), {count: Inflector.commas(feed.get("feed_opens"))}, true) %>\
              </div>\
          <% } %>\
        </<%= list_type %>>\
        ', {
            feed: feed,
            // feed_title_view.js: a site's name is decoded once and drawn as text (common/text_utils.js), a team
            // site's too, which any teammate can rename for the whole team (apps/team/site_settings.py
            // rename_team_site). A saved search's title is the reader's own markup, its query and site in bold
            // (models/saved_searches.js), and is drawn as that markup.
            title_markup: feed.is_search && feed.is_search() ? feed.get('feed_title') : null,
            read_filter: NEWSBLUR.classifier_filter_utils.read_filter_for_matching_view(
                NEWSBLUR.assets.view_setting(feed.id, "read_filter"),
                NEWSBLUR.reader.flags['classifier_filter']
            ),
            type: this.options.type,
            site_color: this.site_color(),
            site_is_light: !!(this.model.is_light && this.model.is_light()),
            meter_pct: this.options.type == 'feed' ? this.meter_pct(counts) : 0,
            unread_line: this.options.type == 'feed' ? this.unread_line(counts) : '',
            disable_hover: this.options.disable_hover,
            extra_classes: extra_classes,
            toplevel: this.options.depth == 0,
            list_type: this.options.type == 'feed' ? 'li' : 'div',
            selected: this.model.get('selected'),
            highlighted: this.options.feed_chooser &&
                this.model.highlighted_in_folder(this.options.folder_title),
            organizer: this.options.organizer,
            setting_label: this.setting_label,
            show_discover: NEWSBLUR.assets.preference("show_discover"),
            has_notifications: this.model.get('notification_types') || [],
            has_auto_mark_read: (function () {
                // Feed has its own setting
                if (this.model.get('auto_mark_read_days') !== null && this.model.get('auto_mark_read_days') !== undefined) {
                    return true;
                }
                // Or feed's folder has a setting (inheritance)
                var folders = NEWSBLUR.assets.get_feed_folders(this.model.id);
                var feed_folder_title = folders && folders.length > 0 ? folders[0] : null;
                if (feed_folder_title) {
                    var folder_setting = NEWSBLUR.assets.get_folder_auto_mark_read(feed_folder_title);
                    if (folder_setting !== null && folder_setting !== undefined) {
                        return true;
                    }
                }
                return false;
            }).call(this)
        }));

        if (this.options.type == 'story') {
            this.search_view = new NEWSBLUR.Views.FeedSearchView({
                feedbar_view: this
            }).render();
            $(".NB-search-container", $feed).html(this.search_view.$el);
        }

        this.$el.replaceWith($feed);
        this.setElement($feed);
        // feed_title_view.js: a feed bar drawn again keeps the notice after a team mark as read
        // (reader.js draw_team_mark_notice).
        if (this.options.type == 'story' && NEWSBLUR.reader && NEWSBLUR.reader.team_mark_notice &&
            this.$el.closest('.NB-story-titles-header').length) {
            NEWSBLUR.reader.draw_team_mark_notice();
        }
        if (this.options.type == 'feed' && !this.options.feed_chooser && !this.options.organizer) {
            this.render_team_marks();
        }
        this.render_counts(counts);
        this.setup_tooltips();
        this.render_updated_time();

        if (NEWSBLUR.reader.flags.search || NEWSBLUR.reader.flags.searching) {
            var $search = this.$("input[name=feed_search]");
            $search.focus();
        }

        this.$el.unbind('contextmenu')
            .bind('contextmenu', _.bind(this.show_manage_menu_rightclick, this));

        return this;
    },

    // feed_title_view.js: what a team site's row says beyond the reader's own. A site muted for the team says who
    // muted it on a second line (apps/reader/views.py _add_team_mutes). A private placement of a team site, outside
    // the team's band, carries a small team dot on its favicon, since saving, training or muting it there is the
    // team's too in every read mode, and reading it is too where the site's read mode shares it
    // (assetmodel.js team_site_mode). Rows on no team, and team sites inside the band, show neither.
    render_team_marks: function () {
        var feed = this.model;
        if (!feed.is_feed() || !NEWSBLUR.assets.is_team_site(feed.id)) return;

        var muted_by = !feed.get('active') && feed.get('team_muted_by');
        if (muted_by) {
            this.$el.addClass('NB-team-muted');
            this.$('.feed_title').after($.make('div', { className: 'NB-team-feed-note', dir: 'auto' },
                interpolate(gettext('Muted for the team by %(username)s'), { username: _.escape(muted_by.username) }, true)));
        }

        if (this.options.team_folder === false) {
            var folders = this.team_folder_titles();
            var mode = NEWSBLUR.assets.team_site_mode(feed.id);
            var tip;
            if (mode == 'personal') {
                tip = ngettext(
                    'Also in the team folder %(folders)s. Saving, training or muting it here counts for the whole team, and what you read stays your own.',
                    'Also in the team folders %(folders)s. Saving, training or muting it here counts for the whole team, and what you read stays your own.',
                    folders.length);
            } else if (mode == 'receipts') {
                tip = ngettext(
                    'Also in the team folder %(folders)s. Saving, training or muting it here counts for the whole team, and your teammates see which stories you read.',
                    'Also in the team folders %(folders)s. Saving, training or muting it here counts for the whole team, and your teammates see which stories you read.',
                    folders.length);
            } else {
                tip = ngettext(
                    'Also in the team folder %(folders)s. Reading, saving, training or muting it here counts for the whole team.',
                    'Also in the team folders %(folders)s. Reading, saving, training or muting it here counts for the whole team.',
                    folders.length);
            }
            // feed_title_view.js: the favicon carries the tooltip, so a click on it still opens the site's menu.
            this.$('.feed_favicon').eq(0).attr('data-tip', interpolate(tip,
                { folders: NEWSBLUR.Views.Folder.list_names(folders) }, true)).after(
                $.make('span', { className: 'NB-team-site-mark', 'aria-hidden': 'true' }, [
                    $.make('span', { className: 'NB-team-badge' })
                ])
            );
        }
    },

    // feed_title_view.js: the team folders this site is in, by their titles in the feed list.
    team_folder_titles: function () {
        var root_title = NEWSBLUR.assets.team_root_title();
        return _.uniq(_.compact(_.map(this.model.folders, function (folder_collection) {
            var titles = folder_collection.parent_folder_names();
            var path = _.compact(titles).reverse();
            return path[0] === root_title ? path[path.length - 1] : null;
        })));
    },

    // feed_title_view.js: Display label for read_filter/order view setting identifiers,
    // which stay untranslated because they are stored preferences and sent to the server.
    setting_label: function (value) {
        var labels = {
            all: gettext("All"),
            unread: gettext("Unread"),
            newest: gettext("Newest"),
            oldest: gettext("Oldest")
        };
        // feed_title_view.js: Relevance shows as the order only with the plan; without it the list is served Newest first
        // (common/relevance_order.js shown_order).
        if (value == 'relevance') {
            return NEWSBLUR.relevance_order.shown_order(value, NEWSBLUR.Globals) == 'relevance' ?
                gettext("Relevance") : labels.newest;
        }
        return labels[value] || value;
    },

    extra_classes: function (counts) {
        var feed = this.model;
        var extra_classes = '';
        var has_starred = counts && !_.isUndefined(counts.st) ?
            counts.st :
            (function () {
                var starred_feed = NEWSBLUR.assets.starred_feeds.get_feed(feed.id);
                return starred_feed && starred_feed.get('count');
            })();

        if (feed.get('ps')) {
            extra_classes += ' unread_positive';
        }
        if (feed.get('nt')) {
            extra_classes += ' unread_neutral';
        }
        if (feed.get('ng')) {
            extra_classes += ' unread_negative';
        }
        if (has_starred || feed.is_starred()) {
            extra_classes += ' unread_starred';
        }
        if (feed.is_briefing_section && feed.is_briefing_section()) {
            extra_classes += ' unread_positive NB-briefing-section-feed';
        }

        if (feed.is_feed()) {
            if (feed.get('has_exception') && feed.get('exception_type') == 'feed') {
                extra_classes += ' NB-feed-exception';
            }
            if (!feed.get('fetched_once') && !feed.get('has_exception')) {
                extra_classes += ' NB-feed-unfetched';
            }
            if (!feed.get('active') && !feed.get('subscription_user_id')) {
                extra_classes += ' NB-feed-inactive';
            }
        }

        if (feed.is_social()) {
            extra_classes += ' NB-feed-social';
            if (feed.get('subscription_user_id') && !feed.get('shared_stories_count')) {
                extra_classes += ' NB-feed-inactive';
            }
            if (feed.get('subscription_user_id') == NEWSBLUR.Globals.user_id) {
                extra_classes += ' NB-feed-self-blurblog';
            }
        }

        return extra_classes;
    },

    // feed_title_view.js: the site's own color, which the Site color layouts of the feed list draw
    // with (css/reader/feed_list_layouts.css reads it as --fl-site on the row).
    site_color: function () {
        var color = this.model.get('favicon_color');
        return (/^[0-9a-f]{6}$/i).test(color || '') ? color : '';
    },

    // feed_title_view.js: proportional unread volume percentage (0-100) for the Meter feed list style.
    meter_pct: function (counts) {
        counts = counts || this.model.unread_counts();
        var total = (counts.ps || 0) + (counts.nt || 0);
        if (!total) return 0;
        return Math.min(100, Math.round(14 + (Math.log(total + 1) / Math.log(120)) * 86));
    },

    // feed_title_view.js: the unread count written out under the site's name, which only the Large
    // layout shows (css/reader/feed_list_layouts.css). One line for each feed list filter (Focus,
    // Unread, hidden stories too, and Saved), so the sidebar's unread_view_* class picks the one to
    // show and changing the filter never has to redraw a row.
    unread_line: function (counts) {
        // A saved tag or a saved search counts stories, not unread ones, so it gets no line.
        if (!this.model.is_feed() && !this.model.is_social()) return '';
        counts = counts || this.model.unread_counts();
        var starred_count = counts.st || 0;
        var starred_text = starred_count ?
            interpolate(ngettext('%(count)s saved', '%(count)s saved', starred_count), { count: Inflector.commas(starred_count) }, true) :
            gettext('No saved stories');
        var starred_span = '<span class="NB-feed-unread-line-starred' + (starred_count ? ' NB-feed-unread-line-full' : '') + '">' + _.escape(starred_text) + '</span>';
        if (this.model.is_feed() && !this.model.get('active')) {
            return '<span class="NB-feed-unread-line-neutral">' + _.escape(gettext('Muted')) + '</span>' + (starred_count ? starred_span : '');
        }
        var views = { positive: counts.ps, neutral: counts.ps + counts.nt, negative: counts.ps + counts.nt + counts.ng };
        return _.map(views, function (count, view) {
            var text = count ?
                interpolate(ngettext('%(count)s unread', '%(count)s unread', count), { count: Inflector.commas(count) }, true) :
                gettext('All read');
            return '<span class="NB-feed-unread-line-' + view + (count ? ' NB-feed-unread-line-full' : '') + '">' + _.escape(text) + '</span>';
        }).join('') + starred_span;
    },

    render_counts: function (counts) {
        if (this.counts_view) {
            this.counts_view.destroy();
        }
        this.counts_view = new NEWSBLUR.Views.UnreadCount({
            model: this.model,
            include_starred: true,
            feed_chooser: this.options.feed_chooser
        }).render(counts);
        this.$('.feed_counts').html(this.counts_view.el);
        if (this.options.type == 'story') {
            this.$('.NB-story-title-indicator-count').html(this.counts_view.$el.clone());
        }
    },

    setup_tooltips: function () {
        if (this.options.type == 'story' && NEWSBLUR.assets.preference('show_tooltips')) {
            this.$('.NB-feedbar-train-feed, .NB-feedbar-statistics').tipsy({
                gravity: 's',
                delayIn: 375
            });
        }
    },

    render_updated_time: function () {
        if (this.options.type == 'story') {
            var updated_text = this.model.get('updated') ?
                interpolate(gettext("%(time)s ago"), { time: this.model.get('updated') }, true) :
                gettext('Loading...');
            this.$('.NB-feedbar-last-updated-date').text(updated_text);
        }
    },

    select_feed: function (options) {
        this.$el.toggleClass('selected', this.model.get('selected'));
        this.$el.toggleClass('NB-selected', this.model.get('selected'));

        _.each(this.folders, function (folder) {
            folder.view.update_hidden();
        });
    },

    flash_changes: function () {
        var $highlight = this.$('.NB-feed-highlight');
        $highlight.stop();
        $highlight.css({
            'backgroundColor': '#FED54A',
            'display': 'block'
        });
        $highlight.animate({
            'opacity': .7
        }, {
            'duration': 800,
            'queue': false,
            'complete': function () {
                $highlight.animate({ 'opacity': 0 }, {
                    'duration': 1000,
                    'queue': false,
                    'complete': function () {
                        $highlight.css('display', 'none');
                    }
                });
            }
        });
    },

    add_extra_classes: function (counts) {
        var extra_classes = this.extra_classes(counts);
        $(this.el).removeClass("unread_positive unread_neutral unread_negative unread_starred");
        $(this.el).addClass(extra_classes);
    },

    // ==========
    // = Events =
    // ==========

    click: function (e) {
        this.highlight();
        this.open(e);
    },

    open: function (e, options) {
        options = options || {};
        if (this.options.feed_chooser && !options.ignore_feed_selector) return;
        if (this.options.type != 'feed') return;
        if (e.which >= 2) return;
        if (e.which == 1 && $('.NB-menu-manage-container:visible').length) return;

        if (!options.ignore_double_click && $(e.target).closest('.feed_counts').length) {
            _.delay(_.bind(function () {
                if (!this.flags.double_click) {
                    this.open(e, { ignore_double_click: true });
                }
            }, this), 250);
            return;
        }

        e.preventDefault();
        e.stopPropagation();

        if (this.model.is_search()) {
            NEWSBLUR.reader.open_saved_search({ search_model: this.model, $feed: this.$el });
        } else if (this.model.is_social()) {
            NEWSBLUR.reader.open_social_stories(this.model.id, { force: true, $feed: this.$el });
        } else if (this.model.is_starred()) {
            NEWSBLUR.reader.open_starred_stories({
                tag: this.model.get('is_highlights') ? null : this.model.tag_slug(),
                highlights: !!this.model.get('is_highlights'),
                model: this.model,
                $feed: this.$el
            });
        } else if (this.model.is_briefing_section && this.model.is_briefing_section()) {
            NEWSBLUR.reader.open_daily_briefing({
                section: this.model.get('section_key')
            });
        } else {
            NEWSBLUR.reader.open_feed(this.model.id, { $feed: this.$el });
        }
    },

    highlight_event: function (e) {
        if (this.$el.hasClass('NB-feed-selector-active')) {
            return this.open(e, { 'ignore_feed_selector': true });
        }
        return this.highlight();
    },

    highlight: function (on, off) {
        if (!this.options.feed_chooser) return;
        var model = this.model;

        if (this.options.organizer && this.options.hierarchy != 'flat') {
            model.highlight_in_folder(this.options.folder_title, on, off);
        } else {
            // Highlight all folders
            model.highlight_in_all_folders(on, off);
        }

        // Feed chooser disables binding to changes, so need to manually render.
        this.render();
    },

    open_feed_link: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var dblclick_pref = NEWSBLUR.assets.preference('doubleclick_feed');
        if (dblclick_pref == "ignore") return;
        if (this.options.type == "story") return;
        if (this.options.starred_tag) return;
        if (this.options.briefing_section) return;
        if (this.options.feed_chooser) return;
        if ($('.NB-modal-feedchooser').is(':visible')) return;

        this.flags.double_click = true;
        _.delay(_.bind(function () {
            this.flags.double_click = false;
        }, this), 500);

        if (dblclick_pref == "open_and_read") {
            NEWSBLUR.reader.mark_feed_as_read(this.model.id, null, null, { anchor: this.$el });
        }

        if (this.model.get('feed_link')) {
            window.open(this.model.get('feed_link'), '_blank');
            window.focus();
        }

        return false;
    },

    dblclick_mark_feed_as_read: function (e) {
        if (this.options.feed_chooser) return;
        if (NEWSBLUR.assets.preference('doubleclick_unread') == "ignore") return;

        return this.mark_feed_as_read(e);
    },

    mark_feed_as_read: function (e, days) {
        if (this.options.starred_tag) return;
        if (this.options.briefing_section) return;
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }

        this.flags.double_click = true;
        _.delay(_.bind(function () {
            this.flags.double_click = false;
        }, this), 500);

        var self = this;
        var $container = this.$('.NB-feedbar-mark-feed-read-container');
        if ($container.length && NEWSBLUR.reader.should_confirm_mark_read('feed', [this.model.id])) {
            NEWSBLUR.reader.show_mark_read_confirm($container, function () {
                NEWSBLUR.reader.mark_feed_as_read(self.model.id, days);
                $container.fadeOut(400);
            }, { days: days });
            return false;
        }

        // feed_title_view.js: a mark that reaches teammates asks in these controls first
        // (reader.js mark_feeds_as_read), so they fade once it is sent. A feed list row has none and asks beside itself.
        NEWSBLUR.reader.mark_feed_as_read(this.model.id, days, null, {
            $container: $container.length ? $container : null,
            anchor: $container.length ? null : this.$el,
            on_sent: function () { $container.fadeOut(400); }
        });
        if (e) {
            return false;
        }
    },

    mark_feed_as_read_days: function (e) {
        var days = parseInt($(e.target).data('days'), 10);
        this.mark_feed_as_read(e, days, true);
    },

    expand_mark_read: function () {
        var $container = this.$(".NB-feedbar-mark-feed-read-container");
        var $markread = this.$(".NB-feedbar-mark-feed-read");
        var $hidden = this.$(".NB-story-title-indicator");
        var $expand = this.$(".NB-feedbar-mark-feed-read-expand");
        var $times = this.$(".NB-feedbar-mark-feed-read-time");
        var times_count = $times.length;
        // feed_title_view.js: the mirrored CSS (utils/rtl_css.py) pins these from the left in RTL,
        // so the times fan out from that side and the container makes room on its right.
        var is_rtl = NEWSBLUR.utils.is_rtl();
        var edge = is_rtl ? 'left' : 'right';
        var expand_to = { opacity: 0 };
        expand_to[edge] = 0;

        $hidden.hide();
        $markread.css('z-index', times_count + 1);
        $container.css(is_rtl ? 'margin-right' : 'margin-left', $times.eq(0).outerWidth(true) * (times_count - 1) + 12);
        $expand.animate(expand_to, {
            queue: false,
            easing: 'easeInQuint',
            duration: 180,
            complete: function () {
                $times.each(function (i) {
                    var fan_to = {};
                    fan_to[edge] = (32 * (i + 1)) + 6;
                    $(this).css('z-index', times_count - i);
                    $(this).animate(fan_to, {
                        queue: false,
                        easing: 'easeOutBack',
                        duration: 280 + 100 * (Math.pow(i, 0.5))
                    });
                });
            }
        });
    },

    show_manage_menu_rightclick: function (e) {
        if (!e.mobile_long_press && !NEWSBLUR.assets.preference('show_contextmenus')) return;

        return this.show_manage_menu(e);
    },

    show_manage_menu: function (e) {
        if (this.options.feed_chooser) return;

        if (this.model.is_briefing_section && this.model.is_briefing_section()) return;
        var feed_type = this.model.is_social() ? 'socialfeed' :
            this.model.is_starred() ? 'starred' :
                this.model.is_search() ? 'search' :
                    'feed';
        e.preventDefault();
        e.stopPropagation();

        NEWSBLUR.reader.show_manage_menu(feed_type, this.$el, {
            feed_id: this.model.id,
            toplevel: this.options.depth == 0,
            rightclick: e.which >= 2
        });
        return false;
    },

    delete_feed: function () {
        this.$el.slideUp(500);

        if (this.model.get('selected')) {
            NEWSBLUR.reader.reset_feed();
            NEWSBLUR.reader.show_splash_page();
        }
    },

    add_hover_inverse: function () {
        if (this.$el.offset().top > $(window).height() - 334) {
            this.$el.addClass('NB-hover-inverse');
        }
    },

    remove_hover_inverse: function () {
        this.$el.removeClass('NB-hover-inverse');
    },

    open_trainer: function () {
        if (!$('.NB-task-manage').hasClass('NB-disabled')) {
            NEWSBLUR.reader.open_feed_intelligence_modal(1, null, !NEWSBLUR.reader.flags.social_view);
        }
    },

    open_statistics: function () {
        NEWSBLUR.reader.open_feed_statistics_modal();
    },

    open_options_popover: function () {
        NEWSBLUR.FeedOptionsPopover.create({
            anchor: this.$(".NB-feedbar-options"),
            feed_id: this.model.id
        });
    },

    open_discover_popover: function () {
        NEWSBLUR.DiscoverFeedsPopover.create({
            anchor: this.$(".NB-feedbar-discover-container"),
            feed_id: this.model.id
        });
    }

});
