NEWSBLUR.Views.StoryTitleView = Backbone.View.extend({

    className: 'NB-story-title-container',

    events: {
        "dblclick .NB-story-title": "open_story_in_story_view",
        "click .NB-story-title": "select_story",
        "contextmenu .NB-story-title": "show_manage_menu_rightclick",
        "click .NB-story-manage-icon": "show_manage_menu",
        "click .NB-storytitles-sentiment": "show_manage_menu",
        "click .NB-storytitles-shares": "select_story_shared",
        "click .NB-story-cluster-source": "select_cluster_story",
        "click .NB-story-title-cluster": "select_cluster_story",
        "mouseenter .NB-story-title": "mouseenter_manage_icon",
        "mouseleave .NB-story-title": "mouseleave_manage_icon",
        "click .NB-relevance-vote-button": "press_relevance",
        "dblclick .NB-relevance-vote": "keep_relevance_press",
        "mousedown .NB-relevance-vote": "hold_relevance_press",
        "mousedown .NB-story-title": "start_row_press",
        "keydown .NB-relevance-vote-button": "relevance_button_keydown"
    },

    initialize: function () {
        this.model.bind('change', this.toggle_classes, this);
        this.model.bind('change:read_status', this.toggle_read_status, this);
        this.model.bind('change:selected', this.switch_story_view, this);
        this.model.bind('change:selected', this.toggle_selected, this);
        this.model.bind('change:starred', this.toggle_starred, this);
        this.model.bind('change:intelligence', this.toggle_intelligence, this);
        this.model.bind('change:team_reads', this.render_team_read, this);
        this.model.bind('change:team_story', this.render_team_story_line, this);
        // story_title_view.js: only an account with relevance listens for presses (render_relevance_vote).
        if (NEWSBLUR.relevance_press && NEWSBLUR.relevance_press.has_plan(NEWSBLUR.Globals)) {
            this.model.bind('change:relevance_vote change:relevance_voted_by', this.render_relevance_vote, this);
        }
        this.collection.bind('render:intelligence', this.render_intelligence, this);
        // story_title_view.js: an open story's cluster section (story_detail_view.js) draws stories the list
        // already shows, and their rows in the list stay the ones the reader and the new stories pill act on.
        if (!(this.options.is_cluster_detail && this.model.story_title_view)) this.model.story_title_view = this;

        // Listen for feed title changes to update grid/list/magazine views in real time
        this.story_feed = this.get_story_feed();
        if (this.story_feed) {
            this.listenTo(this.story_feed, 'change:feed_title', this.update_feed_title);
        }
    },

    // story_title_view.js: the reader's model for this story's feed, or for a story in an Add Site card whose
    // feed you don't subscribe to, the card's own feed model (add_site_view.js render_card_stories).
    get_story_feed: function () {
        return NEWSBLUR.assets.get_feed(this.model.get('story_feed_id')) || this.options.feed_model;
    },

    // story_title_view.js: a site's name is decoded once and drawn as text, as the templates draw it
    // (common/text_utils.js).
    update_feed_title: function () {
        if (this.story_feed) {
            this.$('.feed_title').text(NEWSBLUR.text_utils.decode_entities(this.story_feed.get('feed_title')));
        }
    },

    render: function () {
        var template_name = 'template';
        var story_layout = this.options.override_layout || NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        var pane_anchor = this.options.pane_anchor || (this.options.override_layout ? "west" : NEWSBLUR.assets.preference('story_pane_anchor'));

        if (this.options.is_list) template_name = "list_template";
        if (story_layout == 'split' && _.contains(['north', 'south'], pane_anchor)) template_name = "list_template";;
        if (this.options.is_grid) template_name = "grid_template";
        if (this.options.is_magazine) template_name = "magazine_template";
        if (this.options.is_list || this.options.is_grid || this.options.is_magazine) {
            if (this.model.get('selected') && !this.opens_mobile_story_page()) template_name = "list_template";
        }
        // story_title_view.js: a phone list uses the compact rows of the desktop titles pane,
        // and still expands each story inline below its row.
        if (this.options.is_list && this.is_mobile_layout()) template_name = "template";

        // console.log(['render story title', template_name, this.$el[0], this.options.is_grid, this.show_image_preview(), this.options.override_layout, NEWSBLUR.assets.get_feed(this.model.get('story_feed_id'))]);
        this.$el.html(this[template_name]({
            story: this.model,
            feed: (this.options.override_layout == 'split' ||
                NEWSBLUR.reader.flags.river_view ||
                NEWSBLUR.reader.flags.social_view) &&
                this.get_story_feed(),
            options: this.options,
            show_content_preview: this.show_content_preview(template_name),
            content_preview_class: this.get_content_preview_class(),
            show_image_preview: this.show_image_preview(),
            show_inline_author: story_layout == "list",
            pane_anchor: this.options.pane_anchor || (this.options.override_layout ? "west" : NEWSBLUR.assets.preference('story_pane_anchor'))
        }));
        this.$st = this.$(".NB-story-title");
        this.render_team_read();
        this.render_team_story_line();
        this.render_relevance_vote();
        if (this.collection && this.collection.relevance) this.render_relevance_marks();
        this.render_cluster_sources();
        this.render_cluster_detail_badge();
        this.toggle_classes();
        this.toggle_read_status();
        this.color_feedbar();
        this.load_youtube_embeds();
        this.apply_classifier_filter_highlight();
        if (this.options.is_grid) this.watch_grid_image();
        if (_.contains(['list', 'magazine'], story_layout) && this.show_image_preview()) this.watch_grid_image();
        if (_.contains(['split'], story_layout) && this.show_image_preview() && NEWSBLUR.assets.preference('feed_view_single_story')) this.watch_grid_image();

        return this;
    },

    // story_title_view.js: who on the team has read a team story, as a pill after its author
    // (common/team_read_status.js pill). A story without team_reads, such as every story of an account on no team,
    // gets no pill and nothing else, so its row is exactly as it was. Names are drawn as text.
    render_team_read: function () {
        if (!this.$st) return;
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        if (!team && !this.drew_team_read) return;
        this.$st.find('.NB-team-read').remove();
        this.$st.find('.NB-team-read-line').removeClass('NB-team-read-line');
        this.drew_team_read = false;
        if (!team) return;
        this.render_team_saved_by();
        // story_title_view.js: each row is drawn by its own site's read mode, so a folder or river mixing modes gives
        // every story its own site's pill ("Read by devon", "3 of 5 read", or none in a personal site).
        var feed_id = this.model.get('story_feed_id');
        var mode = (NEWSBLUR.assets.team_sites || {})[feed_id];
        var pill = NEWSBLUR.team_read_status.pill(this.model.get('team_reads'), team.members,
            NEWSBLUR.Globals.user_id, document.documentElement.lang || 'en', NEWSBLUR.assets.team_former_readers,
            mode, (NEWSBLUR.assets.team_site_receivers || {})[feed_id]);
        if (!pill) return;
        this.drew_team_read = true;

        var $read = $.make('span', { className: 'NB-team-read' }, [
            ' ',
            $.make('span', { className: 'NB-middot' }, '\u00B7'),
            ' ',
            $.make('span', { className: 'NB-team-read-pill', 'data-tip': pill.tip }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-' + (mode == 'receipts' ? 'receipts' : 'shared'), 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-team-read-pill-text', dir: 'auto' }).text(pill.text)
            ]),
            ' '
        ]);
        var $line = this.$st.find('.NB-story-title-split-bottom, .NB-storytitles-grid-bottom, .NB-storytitles-magazine-bottom').first();
        if ($line.length) {
            // story_title_view.js: right after the date, so the line stays one line and a long author is the part
            // that gives way.
            var $date = $line.children('.story_date').first();
            $line.addClass('NB-team-read-line');
            if ($date.length) {
                $date.after($read);
            } else {
                $line.append($read);
            }
        } else {
            // story_title_view.js: a list row puts its date apart, so the pill follows the author in its title line.
            var $after = this.$st.find('a.story_title .NB-storytitles-author').first();
            if (!$after.length) $after = this.$st.find('a.story_title .NB-storytitles-title').first();
            $after.after($read);
        }
    },

    // story_title_view.js: a story a teammate saved for the team says who, as the star's tip, so the row keeps its
    // height (common/team_read_status.js saved_by_text). Only a team save carries team_saved_by.
    render_team_saved_by: function () {
        var text = NEWSBLUR.team_read_status.saved_by_text(this.model.get('team_saved_by'), NEWSBLUR.Globals.user_id);
        var $star = this.$st.find('.NB-storytitles-star');
        if (text) {
            $star.attr('data-tip', text);
        } else {
            $star.removeAttr('data-tip');
        }
    },

    // story_title_view.js: Reading together row line (W1, common/team_story_state.js row_summary): one quiet line
    // of words under the date line (split/grid/magazine) or under the title (list), with reaction and comment
    // counts at its end. Zero DOM work for accounts on no team or stories with no team_story.
    render_team_story_line: function () {
        if (!this.$st) return;
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        if (!team && !this.drew_team_story_line) return;
        this.$st.find('.NB-team-story-line').remove();
        this.$st.removeClass('NB-team-row-line NB-team-row-ignored');
        this.drew_team_story_line = false;
        if (!team) return;
        var ts = this.model.get('team_story');
        if (!ts) return;
        var rules = NEWSBLUR.team_story_state;
        if (!rules) return;
        if (ts.status === 'ignored') {
            this.$st.addClass('NB-team-row-ignored');
        }
        var summary = rules.row_summary(ts, {
            members: team.members || [],
            viewer_id: NEWSBLUR.Globals.user_id,
            former_names: NEWSBLUR.assets.team_former_readers || {},
            language: document.documentElement.lang || 'en',
            in_for_you: !!this.options.in_for_you
        });
        if (!summary) return;

        var word_nodes = [];
        _.each(summary.words, function (w, idx) {
            if (idx > 0) word_nodes.push($.make('span', { className: 'NB-middot' }, '\u00B7'));
            var cls = 'NB-team-word NB-team-word-' + w.kind +
                (w.acked ? ' NB-acked' : '') +
                (w.mine ? ' NB-team-word-mine' : '') +
                (w.status ? ' NB-team-word-' + w.status : '');
            word_nodes.push($.make('span', { className: cls }, _.compact([
                w.icon && $.make('span', { className: 'NB-team-icon NB-team-icon-' + w.icon, 'aria-hidden': 'true' }),
                document.createTextNode(w.text)
            ])));
        });

        var count_nodes = _.map(summary.counts, function (c) {
            if (c.kind === 'reaction') {
                return $.make('span', { className: 'NB-team-count', 'data-tip': c.tip }, [
                    $.make('span', { className: 'NB-team-emoji' }, c.emoji),
                    document.createTextNode(String(c.count))
                ]);
            }
            return $.make('span', {
                className: 'NB-team-count NB-team-count-comments' + (c.mentioned ? ' NB-team-count-mentioned' : ''),
                'data-tip': c.tip
            }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-' + c.icon, 'aria-hidden': 'true' }),
                document.createTextNode(String(c.count))
            ]);
        });

        var $line = $.make('div', { className: 'NB-team-story-line' }, _.compact([
            word_nodes.length && $.make('span', { className: 'NB-team-words' }, word_nodes),
            count_nodes.length && $.make('span', { className: 'NB-team-counts' }, count_nodes)
        ]));

        var $bottom = this.$st.find('.NB-story-title-split-bottom, .NB-storytitles-grid-bottom, .NB-storytitles-magazine-bottom').first();
        if ($bottom.length) {
            $bottom.after($line);
        } else {
            var $title_link = this.$st.find('a.story_title').first();
            if ($title_link.length) {
                $title_link.append($line);
            } else {
                this.$st.append($line);
            }
        }
        this.$st.addClass('NB-team-row-line');
        this.drew_team_story_line = true;
    },

    flash_team_update: function () {
        if (!this.$st) return;
        this.$st.removeClass('NB-team-flash');
        if (this.$st[0]) void this.$st[0].offsetWidth;
        this.$st.addClass('NB-team-flash');
    },

    // story_title_view.js: More like this and Less like this, two arrows at the end of the row's date line in every
    // layout (common/relevance_press.js), shown on hover and keyboard focus, and a pressed one at rest. The line keeps
    // their room, so nothing moves when they show (css/reader/reader.css "More like this and Less like this"). A row of
    // an account without the plan, or of a list without them, gets nothing and its markup isn't asked anything. A
    // press redraws the two in place, so the one pressed with the keyboard keeps the focus. On a team story the
    // chosen one's tip says who chose it.
    render_relevance_vote: function () {
        var rules = NEWSBLUR.relevance_press;
        if (!this.$st || !rules || !rules.row_gets_arrows(NEWSBLUR.Globals, NEWSBLUR.reader, this.options,
            this.model.get('story_hash'))) return;
        var current = this.model.get('relevance_vote') || 0;
        var buttons = rules.buttons(current, NEWSBLUR.assets.is_team_site(this.model.get('story_feed_id')),
            this.model.get('relevance_voted_by'), NEWSBLUR.Globals.username);
        this.$st.addClass('NB-relevance-row').toggleClass('NB-relevance-voted', !!current);
        var $vote = this.$st.find('.NB-relevance-vote');
        if (!$vote.length) {
            $vote = $.make('span', { className: 'NB-relevance-vote', role: 'group', 'aria-label': gettext('Relevance') },
                _.map(buttons, function (button) {
                    return $.make('button', {
                        type: 'button',
                        className: 'NB-relevance-vote-button NB-relevance-vote-' + button.kind,
                        draggable: 'false',
                        'data-value': button.value
                    }, [
                        $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-' + button.kind, 'aria-hidden': 'true' })
                    ]);
                }));
            this.$st.find('.NB-story-title-split-bottom, .NB-story-title-list-bottom, .NB-storytitles-grid-bottom, ' +
                '.NB-storytitles-magazine-bottom').first().append($vote);
        }
        _.each(buttons, function (button) {
            $vote.find('.NB-relevance-vote-' + button.kind).toggleClass('NB-active', button.pressed).attr({
                'aria-pressed': button.pressed ? 'true' : 'false',
                'aria-label': button.tip,
                'data-tip': button.tip
            });
        });
    },

    // story_title_view.js: what a row shows in relevance order only (common/relevance_order.js). A row whose story
    // training colors carries the small trained pill, in the trainer's colors, saying what was trained. In a list
    // mixing the person's own sites and team sites, a team story carries the team's corner mark on its site icon.
    // A dashboard river in relevance order has no group headers, so each of its rows carries its group's small
    // Signal bars instead.
    render_relevance_marks: function () {
        var rules = NEWSBLUR.relevance_order;
        var state = this.collection.relevance;
        if (!this.$st || !rules) return;
        var $line = this.$st.find('.NB-story-title-split-bottom, .NB-storytitles-grid-bottom, .NB-storytitles-magazine-bottom').first();
        if (this.options.on_dashboard) {
            var tier = this.model.get('relevance_tier');
            if (typeof tier != 'number' || !$line.length) return;
            $line.prepend($.make('span', {
                className: 'NB-relevance-row-signal NB-relevance-glyph-signal',
                'data-tip': rules.tier_label(tier),
                'aria-label': rules.tier_label(tier)
            }, _.map(_.range(4), function (i) { return $.make('i', { className: i < tier + 2 ? 'NB-on' : '' }); })));
            return;
        }
        var feed_id = this.model.get('story_feed_id');
        var feed = NEWSBLUR.assets.get_feed(feed_id);
        var pill = rules.trained_pill(this.model, NEWSBLUR.assets.classifiers[feed_id],
            feed && NEWSBLUR.text_utils.decode_entities(feed.get('feed_title')));
        if (pill) {
            var $trained = $.make('span', {
                className: 'NB-relevance-trained NB-relevance-trained-' + (pill.like ? 'like' : 'dislike'),
                'data-tip': pill.tip
            }, [
                $.make('span', { className: 'NB-relevance-trained-thumb', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-relevance-trained-text', dir: 'auto' }).text(pill.text)
            ]);
            if ($line.hasClass('NB-story-title-split-bottom')) {
                // story_title_view.js: a line of its own under the date line, which keeps the date and author whole.
                $line.after($.make('div', { className: 'NB-relevance-trained-row' }, [$trained]));
            } else if ($line.length) {
                // story_title_view.js: a grid card's and a magazine row's date line runs the card's width.
                $line.append($.make('span', { className: 'NB-relevance-trained-mark' }, [
                    ' ',
                    $.make('span', { className: 'NB-middot' }, '\u00B7'),
                    ' ',
                    $trained
                ]));
            } else {
                // story_title_view.js: a list row puts its date apart, so the pill follows the author in its title line.
                var $after = this.$st.find('a.story_title .NB-storytitles-author').first();
                if (!$after.length) $after = this.$st.find('a.story_title .NB-storytitles-title').first();
                $after.after($.make('span', { className: 'NB-relevance-trained-mark' }, [
                    ' ',
                    $.make('span', { className: 'NB-middot' }, '\u00B7'),
                    ' ',
                    $trained
                ]));
            }
        }
        if (state && state.mixed && NEWSBLUR.assets.is_team_site(feed_id)) {
            this.$st.find('.NB-story-feed').first().addClass('NB-relevance-team-feed').append(
                $.make('span', { className: 'NB-team-site-mark NB-relevance-river-mark', 'aria-hidden': 'true' }, [
                    $.make('span', { className: 'NB-team-badge' })
                ]));
        }
    },

    apply_classifier_filter_highlight: function () {
        var filter = NEWSBLUR.reader.flags['classifier_filter'];
        if (!filter || !filter.value || !NEWSBLUR.classifier_filter_utils) return;

        var selector = NEWSBLUR.classifier_filter_utils.story_title_highlight_selector(filter.type);
        if (selector) {
            this.$(selector).mark(filter.value, {
                className: 'NB-classifier-filter-highlight',
                separateWordSearch: false,
                acrossElements: true,
                caseSensitive: false
            });
        }

        if (filter.type !== 'url') return;
        var permalink = this.model.get('story_permalink') || '';
        var match_index = permalink.toLowerCase().indexOf(String(filter.value).toLowerCase());
        if (match_index === -1) return;

        var before = permalink.slice(0, match_index);
        var match = permalink.slice(match_index, match_index + String(filter.value).length);
        var after = permalink.slice(match_index + String(filter.value).length);
        var $url_match = $.make('div', { className: 'NB-storytitles-classifier-url' }, [
            $.make('span', { className: 'NB-storytitles-classifier-url-label' }, gettext('URL')),
            $.make('span', before),
            $.make('mark', { className: 'NB-classifier-filter-highlight' }, match),
            $.make('span', after)
        ]);
        this.$('.story_title').first().append($url_match);
    },

    // story_title_view.js: dir="auto" isolates feed titles, story titles, authors, previews and
    // dates, so mixed scripts keep their punctuation and truncate at the end of their own text
    // in both LTR and RTL interfaces (see media/css/reader/reader_rtl.css).
    template: _.template('\
        <div class="NB-story-title NB-story-title-split <% if (!show_content_preview) { %>NB-story-title-hide-preview<% } %> <% if (show_image_preview) { %>NB-has-image<% } %> ">\
            <div class="NB-storytitles-feed-border-inner"></div>\
            <div class="NB-storytitles-feed-border-outer"></div>\
            <a href="<%= story.get("story_permalink") %>" class="story_title NB-hidden-fade">\
                <div class="NB-storytitles-sentiment" role="button"></div>\
                <div class="NB-story-manage-icon" role="button"></div>\
                <% if (show_image_preview) { %>\
                    <div class="NB-storytitles-story-image-container">\
                        <div class="NB-storytitles-story-image" <% if (story.image_url()) { %>style="background-image: none, url(\'<%= story.image_url() %>\');"<% } %>></div>\
                    </div>\
                <% } %>\
                <% if (feed) { %>\
                    <div class="NB-story-feed">\
                        <%= $.favicon_html(feed) %>\
                        <span class="feed_title" dir="auto"><%- NEWSBLUR.text_utils.decode_entities(feed.get("feed_title")) %></span>\
                    </div>\
                <% } %>\
                <div class="NB-storytitles-star"></div>\
                <div class="NB-storytitles-share"></div>\
                <span class="NB-storytitles-title" dir="auto"><%= story.get("story_title") %></span>\
                <% if (pane_anchor != "west") { %>\
                    <% if (story.story_authors()) { %><span class="NB-middot">&middot;</span><% } %>\
                    <span class="NB-storytitles-author" dir="auto"><%= story.story_authors() %></span>\
                <% } %>\
                <% if (show_content_preview) { %>\
                    <div class="NB-storytitles-content-preview <%= content_preview_class %>" dir="auto"><%= show_content_preview %></div>\
                <% } %>\
                <div class="NB-story-title-split-bottom">\
                    <span class="story_date NB-hidden-fade" dir="auto"><%= story.formatted_short_date() %></span>\
                    <% if (pane_anchor == "west") { %>\
                        <% if (story.story_authors()) { %><span class="NB-middot">&middot;</span><% } %>\
                        <span class="NB-storytitles-author" dir="auto"><%= story.story_authors() %></span>\
                    <% } %>\
                </div>\
            </a>\
            <% if (story.get("comment_count_friends")) { %>\
                <div class="NB-storytitles-shares">\
                    <% _.each(story.get("commented_by_friends"), function(user_id) { %>\
                        <% if (NEWSBLUR.assets.user_profiles.find(user_id)) { %>\
                            <img class="NB-user-avatar" src="<%= NEWSBLUR.assets.user_profiles.find(user_id).get("photo_url") %>">\
                        <% } %>\
                    <% }) %>\
                </div>\
            <% } %>\
        </div>\
        <div class="NB-story-detail"></div>\
    '),

    list_template: _.template('\
        <div class="NB-story-title NB-story-title-list <% if (!show_content_preview) { %>NB-story-title-hide-preview<% } %> <% if (show_image_preview) { %>NB-has-image<% } %> ">\
            <div class="NB-storytitles-feed-border-inner"></div>\
            <div class="NB-storytitles-feed-border-outer"></div>\
            <a href="<%= story.get("story_permalink") %>" class="story_title NB-hidden-fade">\
                <div class="NB-storytitles-sentiment" role="button"></div>\
                <div class="NB-story-manage-icon" role="button"></div>\
                <% if (show_image_preview) { %>\
                    <div class="NB-storytitles-story-image-container">\
                        <div class="NB-storytitles-story-image" <% if (story.image_url()) { %>style="background-image: none, url(\'<%= story.image_url() %>\');"<% } %>></div>\
                    </div>\
                <% } %>\
                <% if (feed) { %>\
                    <div class="NB-story-feed">\
                        <%= $.favicon_html(feed) %>\
                        <span class="feed_title" dir="auto"><%- NEWSBLUR.text_utils.decode_entities(feed.get("feed_title")) %></span>\
                    </div>\
                <% } %>\
                <div class="NB-storytitles-star"></div>\
                <div class="NB-storytitles-share"></div>\
                <span class="NB-storytitles-title" dir="auto"><%= story.get("story_title") %></span>\
                <% if (story.story_authors()) { %><span class="NB-middot">&middot;</span><% } %>\
                <span class="NB-storytitles-author" dir="auto"><%= story.story_authors() %></span>\
                <% if (show_content_preview) { %>\
                    <div class="NB-storytitles-content-preview <%= content_preview_class %>" dir="auto"><%= show_content_preview %></div>\
                <% } %>\
            </a>\
            <div class="NB-story-title-list-bottom">\
                <span class="story_date NB-hidden-fade" dir="auto"><%= story.formatted_short_date() %></span>\
            </div>\
            <% if (story.get("comment_count_friends")) { %>\
                <div class="NB-storytitles-shares">\
                    <% _.each(story.get("commented_by_friends"), function(user_id) { %>\
                        <% if (NEWSBLUR.assets.user_profiles.find(user_id)) { %>\
                            <img class="NB-user-avatar" src="<%= NEWSBLUR.assets.user_profiles.find(user_id).get("photo_url") %>">\
                        <% } %>\
                    <% }) %>\
                </div>\
            <% } %>\
        </div>\
        <div class="NB-story-detail"></div>\
    '),

    grid_template: _.template('\
        <div class="NB-story-title NB-story-title-grid <% if (!show_content_preview) { %>NB-story-title-hide-preview<% } %>">\
            <div class="NB-storytitles-feed-border-inner"></div>\
            <div class="NB-storytitles-feed-border-outer"></div>\
            <% if (story.image_url()) { %>\
                <div class="NB-storytitles-story-image-container">\
                    <div class="NB-storytitles-story-image" <% if (story.image_url()) { %>style="background-image: none, url(\'<%= story.image_url() %>\'); display: block;"<% } %>></div>\
                </div>\
            <% } %>\
            <div class="NB-storytitles-content">\
                <% if (feed) { %>\
                    <div class="NB-story-feed">\
                        <%= $.favicon_html(feed) %>\
                        <span class="feed_title" dir="auto"><%- NEWSBLUR.text_utils.decode_entities(feed.get("feed_title")) %></span>\
                    </div>\
                <% } %>\
\
                <a href="<%= story.get("story_permalink") %>" class="story_title NB-hidden-fade">\
                    <div class="NB-storytitles-star"></div>\
                    <div class="NB-storytitles-share"></div>\
                    <div class="NB-storytitles-sentiment"></div>\
                    <div class="NB-story-manage-icon" role="button"></div>\
                    <span class="NB-storytitles-title" dir="auto"><%= story.get("story_title") %></span>\
                    <% if (show_content_preview) { %>\
                        <div class="NB-storytitles-content-preview <%= content_preview_class %>" dir="auto"><%= show_content_preview %></div>\
                    <% } %>\
                </a>\
            </div>\
            <div class="NB-storytitles-grid-bottom">\
                <span class="story_date NB-hidden-fade" dir="auto"><%= story.formatted_short_date() %></span>\
                <% if (story.story_authors()) { %><span class="NB-middot">&middot;</span><% } %>\
                <span class="NB-storytitles-author" dir="auto"><%= story.story_authors() %></span>\
            </div>\
            <% if (story.get("comment_count_friends")) { %>\
                <div class="NB-storytitles-shares">\
                    <% _.each(story.get("commented_by_friends"), function(user_id) { %>\
                        <img class="NB-user-avatar" src="<%= NEWSBLUR.assets.user_profiles.find(user_id).get("photo_url") %>">\
                    <% }) %>\
                </div>\
            <% } %>\
        </div>\
        <div class="NB-story-detail"></div>\
    '),

    magazine_template: _.template('\
        <div class="NB-story-title NB-story-title-magazine <% if (!show_content_preview) { %>NB-story-title-hide-preview<% } %>">\
            <div class="NB-storytitles-feed-border-inner"></div>\
            <div class="NB-storytitles-feed-border-outer"></div>\
            <% if (story.image_url()) { %>\
                <div class="NB-storytitles-story-image-container">\
                    <div class="NB-storytitles-story-image" <% if (story.image_url()) { %>style="background-image: none, url(\'<%= story.image_url() %>\');"<% } %>></div>\
                </div>\
            <% } %>\
            <div class="NB-storytitles-content">\
                <% if (feed) { %>\
                    <div class="NB-story-feed">\
                        <%= $.favicon_html(feed) %>\
                        <span class="feed_title" dir="auto"><%- NEWSBLUR.text_utils.decode_entities(feed.get("feed_title")) %></span>\
                    </div>\
                <% } %>\
\
                <a href="<%= story.get("story_permalink") %>" class="story_title NB-hidden-fade">\
                    <div class="NB-storytitles-star"></div>\
                    <div class="NB-storytitles-share"></div>\
                    <div class="NB-storytitles-sentiment"></div>\
                    <div class="NB-story-manage-icon" role="button"></div>\
                    <span class="NB-storytitles-title" dir="auto"><%= story.get("story_title") %></span>\
                    <% if (show_content_preview) { %>\
                        <div class="NB-storytitles-content-preview <%= content_preview_class %>" dir="auto"><%= show_content_preview %></div>\
                    <% } %>\
                </a>\
            </div>\
            <div class="NB-storytitles-magazine-bottom">\
                <span class="story_date NB-hidden-fade" dir="auto"><%= story.formatted_short_date() %></span>\
                <% if (story.story_authors()) { %><span class="NB-middot">&middot;</span><% } %>\
                <span class="NB-storytitles-author" dir="auto"><%= story.story_authors() %></span>\
            </div>\
            <% if (story.get("comment_count_friends")) { %>\
                <div class="NB-storytitles-shares">\
                    <% _.each(story.get("commented_by_friends"), function(user_id) { %>\
                        <img class="NB-user-avatar" src="<%= NEWSBLUR.assets.user_profiles.find(user_id).get("photo_url") %>">\
                    <% }) %>\
                </div>\
            <% } %>\
        </div>\
        <div class="NB-story-detail"></div>\
    '),

    // story_title_view.js: a grid card in the phone layout (views/mobile_layout_view.js). Embedded
    // story lists like the dashboard pass override_layout and keep their own behavior.
    is_mobile_layout: function () {
        return !!(!this.options.override_layout && NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.is_active());
    },

    // story_title_view.js: phone grids and full-screen lists show a story on its own screen
    // (views/mobile_story_pager_view.js) instead of expanding it in the list.
    opens_mobile_story_page: function () {
        return this.is_mobile_layout() && (!!this.options.is_grid || NEWSBLUR.app.mobile.layout() === 'page');
    },

    render_inline_story_detail: function (temporary_text) {
        // console.log(['render_inline_story_detail', this.model.get('story_title')]);
        // story_title_view.js: a story can be drawn again while it's open (a feed saved to another story view
        // redraws it from switch_story_view before toggle_selected does). The new drawing replaces the old one, and
        // goes only into this row's own holder, never the holders of the cluster rows (story_detail_view.js) inside
        // the story being replaced.
        this.destroy_inline_story_detail();
        var $holder = this.$el.children(".NB-story-detail");
        if (NEWSBLUR.reader.story_view == 'text' || temporary_text) {
            this.text_view = new NEWSBLUR.Views.TextTabView({
                el: null,
                inline_story_title: true,
                temporary: !!temporary_text
            });
            this.text_view.fetch_and_render(this.model, temporary_text);
            $holder.html(this.text_view.$el);
            this.text_view.story_detail.attach_handlers();
            this.text_view.setElement(this.text_view.$el);
            this.text_view.story_detail.setElement(this.text_view.story_detail.$el);
        } else {
            this.story_detail = new NEWSBLUR.Views.StoryDetailView({
                model: this.model,
                collection: this.model.collection,
                tagName: 'div',
                inline_story_title: true
            }).render();
            $holder.html(this.story_detail.$el);
            this.story_detail.attach_handlers();
            this.story_detail.setElement(this.story_detail.$el);
        }
    },

    render_magazine_story_detail: function () {
        this.render_inline_story_detail();
    },

    destroy: function () {
        // console.log(["destroy story title", this.model.get('story_title')]);
        if (this.text_view) {
            this.text_view.destroy();
        }
        if (this.story_detail) {
            this.story_detail.destroy();
        }
        this.model.unbind(null, null, this);
        this.collection.unbind(null, null, this);
        this.remove();
    },

    destroy_inline_story_detail: function () {
        // story_title_view.js: each drawing is torn down once, so an old one can't unregister the open story's
        // inline_story_detail_view (story_detail_view.js destroy) after a redraw.
        if (this.story_detail) {
            this.story_detail.destroy();
            this.story_detail = null;
        }
        if (this.text_view) {
            this.text_view.destroy();
            this.text_view = null;
        }
        // this.$(".NB-story-detail").empty();
    },

    collapse_story: function () {
        this.model.set('selected', false);
        NEWSBLUR.app.story_titles.fill_out();
    },

    render_intelligence: function (options) {
        options = options || {};
        var score = this.model.score();
        // story_title_view.js: a list in relevance order, a dashboard river's too, hides nothing by training
        // (models/stories.js unread_view_score).
        var unread_view = this.collection && this.collection.relevance ? -2 : NEWSBLUR.reader.get_unread_view_score();
        // console.log(['render_intelligence', score, unread_view, this.model.get('visible'), this.model.get('story_title')]);

        if (score >= unread_view) {
            this.$el.removeClass('NB-hidden');
            this.$st.removeClass('NB-hidden');
            this.model.set('visible', true);
        } else {
            this.$el.addClass('NB-hidden');
            this.$st.addClass('NB-hidden');
            this.model.set('visible', false);
        }
    },

    show_content_preview: function (template_name) {
        var preference = NEWSBLUR.assets.preference('show_content_preview');
        if (!preference || preference === 'title') return false;

        // For add site view, return full content - CSS will handle line clamping
        if (this.options.in_add_site_view) {
            var full_content = this.model.content_preview('story_content', 2000) || " ";
            var pruned_title = this.model.content_preview('story_title');
            if (pruned_title.substr(0, 30) == full_content.substr(0, 30)) return false;
            if (full_content.length < 30) return false;
            return full_content;
        }

        var max_length = preference == 'small' ? 300 : preference == 'medium' ? 600 : 1000;

        if (_.contains(['grid_template', 'magazine_template'], template_name)) {
            max_length = preference == 'small' ? 500 : preference == 'medium' ? 1000 : 1500;
            var preserve_paragraphs = true;
            return this.model.content_preview('story_content', max_length, preserve_paragraphs) || " ";
        }
        var pruned_description = this.model.content_preview('story_content', max_length) || " ";
        var pruned_title = this.model.content_preview('story_title');

        if (pruned_title.substr(0, 30) == pruned_description.substr(0, 30)) return false;
        if (pruned_description.length < 30) return false;

        return pruned_description;
    },

    get_content_preview_class: function () {
        if (!this.options.in_add_site_view) return '';
        var preference = NEWSBLUR.assets.preference('show_content_preview') || 'medium';
        return 'NB-content-preview-' + preference;
    },

    show_image_preview: function () {
        var show_image_preview = NEWSBLUR.assets.preference('image_preview');
        if (!show_image_preview || show_image_preview == "none") {
            return false;
        }

        // Always show image preview in add site view if preference is set
        if (this.options.in_add_site_view) {
            return !!this.model.image_url();
        }

        var story_layout = this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        var pane_anchor = this.options.override_layout ? "west" : NEWSBLUR.assets.preference('story_pane_anchor');
        // story_title_view.js: phone list rows only make room for a thumbnail when there is one.
        if (this.options.is_list && this.is_mobile_layout()) return !!this.model.image_url();
        if (_.contains(['list', 'grid', 'magazine'], story_layout)) return true;
        if (story_layout == 'split' && _.contains(['north', 'south'], pane_anchor)) return true;

        return !!this.model.image_url();
    },

    // ============
    // = Bindings =
    // ============

    color_feedbar: function () {
        var $inner = this.$st.find(".NB-storytitles-feed-border-inner");
        var $outer = this.$st.find(".NB-storytitles-feed-border-outer");
        var feed = this.get_story_feed();
        if (!feed || !feed.get('favicon_color')) return;

        $inner.css('background-color', '#' + feed.get('favicon_fade'));
        $outer.css('background-color', '#' + feed.get('favicon_color'));
    },

    found_largest_image: function (image_url) {
        if (this.load_youtube_embeds()) {
            return;
        }

        this.$(".NB-storytitles-story-image").css({
            'background-image': "none, url(\'" + image_url + "\')",
            'display': 'block'
        });
    },

    watch_grid_image: function (index) {
        if (!index) index = 0;
        var self = this;
        if (!index && this.load_youtube_embeds()) {
            return;
        }
        if (!this.model.image_url(index)) {
            // console.log(["no more image urls", index, this.model.get('story_title').substr(0, 30)]);
            return;
        }
        // console.log(["watch_grid_image", index, this.model.image_url(index), this.model.get('story_title').substr(0, 30)]);
        // this.model == NEWSBLUR.assets.stories.at(5) && console.log(["Watching images", index, this.model.image_url(index), this.model.get('story_title').substr(0, 30)]);
        var $img = $("<img>");
        $img.imagesLoaded(function () {
            // console.log(["Loaded", index, $img[0].width, $img.attr('src'), self.model.get('story_title').substr(0, 30)]);
            if ($img[0].width > 60 && $img[0].height > 60) {
                self.$(".NB-storytitles-story-image").css({
                    'background-image': "none, url(\'" + $img.attr('src') + "\')",
                    'display': 'block'
                });
            } else {
                self.watch_grid_image(index + 1);
            }
        }).attr('src', this.model.image_url(index)).each(function () {
            // fail-safe for cached images which sometimes don't trigger "load" events
            if (this.complete) $(this).trigger('load');
        });
    },

    select_regex: function (query, url) {
        if (url == null) {
            return;
        }
        var results = query.exec(url);
        if (results && results.length) {
            return results[1];
        } else {
            return;
        }
    },

    load_youtube_embeds: function () {
        var text = this.model.get('story_content');
        var g = /youtube\.com\/embed\/([A-Za-z0-9\-_]+)/gi;
        var f = /youtube\.com\/v\/([A-Za-z0-9\-_]+)/gi;
        var e = /ytimg\.com\/vi\/([A-Za-z0-9\-_]+)/gi;
        var d = /youtube\.com\/watch\?v=([A-Za-z0-9\-_]+)/gi;
        var i = this.select_regex(g, text) ||
            this.select_regex(f, text) ||
            this.select_regex(e, text) ||
            this.select_regex(d, text);
        if (i) {
            // this.$(".NB-storytitles-story-image").css({
            //     'display': 'block',
            //     'background-image': "url("+NEWSBLUR.Globals.MEDIA_URL+"img/reader/youtube_play.png), url(" + "https://img.youtube.com/vi/" + i + "/0.jpg" + ")"
            // });
            return true;
        }
    },

    toggle_classes: function () {
        if (!this.$st) return;
        var changes = this.model.changedAttributes();

        if (changes && _.all(_.keys(changes), function (change) {
            return _.contains(['intelligence', 'read_status', 'selected'], change);
        })) return;

        var story = this.model;
        var unread_view = NEWSBLUR.reader.get_unread_view_score();

        this.$st.toggleClass('NB-story-starred', !!story.get('starred'));
        this.$st.toggleClass('NB-story-shared', !!story.get('shared'));
        this.toggle_intelligence();
        this.render_intelligence();

        if (NEWSBLUR.assets.preference('show_tooltips')) {
            this.$('.NB-story-sentiment').tipsy({
                delayIn: 375,
                gravity: 's'
            });
        }
    },

    toggle_intelligence: function () {
        var score = this.model.score();
        this.$st.removeClass('NB-story-negative NB-story-neutral NB-story-postiive')
            .addClass('NB-story-' + this.model.score_name(score));
    },

    toggle_read_status: function (model, read_status, options) {
        options = options || {};
        this.$st.toggleClass('read', !!this.model.get('read_status'));

        // Optimistically mark cluster source rows as read when parent is read
        if (this.model.get('read_status') && NEWSBLUR.Globals.is_archive && NEWSBLUR.assets.preference('cluster_mark_read')) {
            this.$('.NB-story-cluster-source').addClass('read');
            this.$('.NB-story-title-cluster').addClass('read');
            var cluster_stories = this.model.get('cluster_stories');
            if (cluster_stories) {
                _.each(cluster_stories, function (cs) { cs.read_status = 1; });
            }
        }

        if (options.error_marking_unread) {
            var pane_alignment = NEWSBLUR.assets.preference('story_pane_anchor');
            var $star = this.$('.NB-storytitles-sentiment');
            $star.stop().css('opacity', null);
            $star.attr({ 'title': options.message || gettext('Failed to mark as unread') });
            $star.tipsy({
                gravity: pane_alignment == 'north' ? 'nw' : 'sw',
                fade: true,
                trigger: 'manual',
                offsetOpposite: -1
            });
            var tipsy = $star.data('tipsy');
            _.defer(function () {
                tipsy.enable();
                tipsy.show();
                _.delay(function () {
                    if (tipsy.enabled) {
                        tipsy.hide();
                        tipsy.disable();
                    }
                }, 1800);
            });
        }
    },

    toggle_selected: function (model, selected, options) {
        var story_layout = this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        if (this.options.is_grid) this.render();

        this.$st.toggleClass('NB-selected', !!this.model.get('selected'));
        this.$el.toggleClass('NB-selected', !!this.model.get('selected'));

        if (!!this.model.get('selected')) {
            if (this.opens_mobile_story_page()) {
                // story_title_view.js: the story is on its own screen, so the row or card stays
                // as it is.
                this.destroy_inline_story_detail();
            } else if (_.contains(['list', 'grid'], story_layout)) {
                this.render_inline_story_detail();
            } else if (_.contains(['magazine'], story_layout)) {
                this.render_magazine_story_detail();
            } else {
                this.destroy_inline_story_detail();
            }
            // NEWSBLUR.app.story_titles.scroll_to_selected_story(this.model, options);
        } else {
            this.destroy_inline_story_detail();
            if (_.contains(['list', 'magazine'], story_layout)) {
                NEWSBLUR.app.story_titles.scroll_to_selected_story(this.model, {force: true, scroll_up_only: true});
            }
        }
    },

    toggle_starred: function () {
        var story_titles_visible = _.contains(['split', 'full'], this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'));
        var pane_alignment = NEWSBLUR.assets.preference('story_pane_anchor');
        var $star = this.$('.NB-storytitles-star');

        if (story_titles_visible) {
            NEWSBLUR.app.story_titles.scroll_to_selected_story(this.model);
        }

        if (this.model.get('starred')) {
            $star.attr({ 'title': gettext('Saved!') });
            $star.tipsy({
                gravity: pane_alignment == 'north' ? 'nw' : 'sw',
                fade: true,
                trigger: 'manual',
                offsetOpposite: -1
            });
            var tipsy = $star.data('tipsy');
            _.defer(function () {
                tipsy.enable();
                tipsy.show();
            });

            $star.animate({
                'opacity': 1
            }, {
                'duration': 850,
                'queue': false,
                'complete': function () {
                    if (tipsy.enabled) {
                        tipsy.hide();
                        tipsy.disable();
                    }
                }
            });
        } else {
            this.$st.one('mouseout', _.bind(function () {
                this.$st.removeClass('NB-unstarred');
            }, this));
            $star.attr({ 'title': gettext('Removed') });

            $star.tipsy({
                gravity: pane_alignment == 'north' ? 'nw' : 'sw',
                fade: true,
                trigger: 'manual',
                offsetOpposite: -1
            });
            var tipsy = $star.data('tipsy');
            tipsy.enable();
            tipsy.show();

            _.delay(function () {
                if (tipsy.enabled) {
                    tipsy.hide();
                    tipsy.disable();
                }
            }, 850);

        }
    },

    // ==========
    // = Events =
    // ==========

    select_story: function (e) {
        console.log(['select_story', e, this, this.options]);
        if (NEWSBLUR.hotkeys.shift) return;
        if (this.holding_relevance_press) {
            e.preventDefault();
            return;
        }

        e.preventDefault();
        e.stopPropagation();
        if (e.which == 1 && $('.NB-menu-manage-container:visible').length) return;

        if (this.options.on_story_click) {
            this.options.on_story_click(this.model);
            return;
        }
        if (this.options.on_dashboard) {
            console.log(['clicked story on dashboard', this.model]);
            this.options.on_dashboard.open_story(this.model);
            return;
        } else if (this.options.on_discover_feed) {
            console.log(['clicked story in discover feed', this.model, this.options.on_discover_feed, this.options.in_popover]);
            var is_subscribed = this.options.on_discover_feed.feed && this.options.on_discover_feed.feed.is_subscribed();
            if (is_subscribed) {
                NEWSBLUR.reader.open_feed(this.model.get('story_feed_id'), {
                    'story_id': this.model.get('story_hash')
                });
            } else {
                NEWSBLUR.reader.load_feed_in_tryfeed_view(this.model.get('story_feed_id'), {
                    'feed': this.options.on_discover_feed.feed,
                    'select_story_in_feed': this.model.get('story_hash')
                });
            }
            if (this.options.in_popover && this.options.in_popover.close) {
                this.options.in_popover.close();
            }
        } else if (this.options.on_discover_story) {
            console.log(['clicked story in discover stories', this.model, this.options.on_discover_story, this.options.in_popover]);
            var is_subscribed = NEWSBLUR.assets.get_feed(this.model.get('story_feed_id'));
            if (is_subscribed) {
                if (NEWSBLUR.reader.active_feed == this.model.get('story_feed_id')) {
                    NEWSBLUR.reader.select_story_in_feed({
                        'story_id': this.model.get('story_hash'),
                        'story_title': this.model.get('story_title')
                    });
                } else {
                    NEWSBLUR.reader.open_feed(this.model.get('story_feed_id'), {
                        'story_id': this.model.get('story_hash'),
                        'story_title': this.model.get('story_title')
                    });
                }
            } else {
                NEWSBLUR.reader.load_feed_in_tryfeed_view(this.model.get('story_feed_id'), {
                    'feed': this.options.on_discover_story.feed,
                    'select_story_in_feed': this.model.get('story_hash'),
                    'story_title': this.model.get('story_title')
                });
            }
            if (this.options.in_popover && this.options.in_popover.close) {
                this.options.in_popover.close();
            }
        } else if (this.options.on_trending_feed) {
            console.log(['clicked story in trending feed', this.model, this.options.on_trending_feed, this.options.in_trending_view]);
            var feed = this.options.on_trending_feed.get("feed");
            var is_subscribed = NEWSBLUR.assets.get_feed(this.model.get('story_feed_id'));
            if (is_subscribed) {
                NEWSBLUR.reader.open_feed(this.model.get('story_feed_id'), {
                    'story_id': this.model.get('story_hash'),
                    'story_title': this.model.get('story_title')
                });
            } else {
                NEWSBLUR.reader.load_feed_in_tryfeed_view(this.model.get('story_feed_id'), {
                    'feed': feed,
                    'select_story_in_feed': this.model.get('story_hash'),
                    'story_title': this.model.get('story_title')
                });
            }
            return;
        } else if (this.options.on_popular_feed) {
            var feed = this.options.on_popular_feed.get("feed");
            var is_subscribed = NEWSBLUR.assets.get_feed(this.model.get('story_feed_id'));
            if (is_subscribed) {
                NEWSBLUR.reader.open_feed(this.model.get('story_feed_id'), {
                    'story_id': this.model.get('story_hash'),
                    'story_title': this.model.get('story_title')
                });
            } else {
                NEWSBLUR.reader.load_feed_in_tryfeed_view(this.model.get('story_feed_id'), {
                    'feed': feed,
                    'select_story_in_feed': this.model.get('story_hash'),
                    'story_title': this.model.get('story_title')
                });
            }
            if (this.options.in_add_site_view) {
                $.modal.close();
            }
            return;
        }

        if (this.options.is_cluster_detail) {
            var story_hash = this.model.get('story_hash');
            var story = NEWSBLUR.assets.stories.get_by_story_hash(story_hash);
            if (story) {
                NEWSBLUR.reader.ensure_story_is_visible_in_feed(story);
                story.set('selected', true, { 'click_on_story_title': true });
            } else {
                var feed_id = this.model.get('story_feed_id');
                if (feed_id) {
                    NEWSBLUR.reader.open_feed(feed_id, {
                        'story_id': story_hash,
                        'story_title': this.model.get('story_title')
                    });
                }
            }
            return;
        }

        if (this.opens_mobile_story_page()) {
            NEWSBLUR.app.mobile.open_story(this.model);
            return;
        }

        if (_.contains(['list', 'grid', 'magazine'], this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')) &&
            this.model.get('selected')) {
            this.collapse_story();
        } else {
            this.model.set('selected', true, { 'click_on_story_title': true });
        }

        if (NEWSBLUR.hotkeys.command) {
            this.model.open_story_in_new_tab(true);
        }
    },

    select_story_shared: function (e) {
        e.preventDefault();
        e.stopPropagation();

        // story_title_view.js: a phone grid or full-screen list opens the story on its own
        // screen (views/mobile_layout_view.js), so it opens there at the comments.
        if (this.opens_mobile_story_page()) {
            NEWSBLUR.app.mobile.open_story(this.model, { scroll_to_comments: true });
            return;
        }

        this.model.set('selected', true, { 'click_on_story_title': true });
        if (NEWSBLUR.reader.story_view == 'page') {
            NEWSBLUR.reader.switch_taskbar_view('feed', { skip_save_type: 'page' });
        }

        NEWSBLUR.app.story_list.scroll_to_selected_story(this.model, {
            scroll_to_comments: true,
            scroll_offset: -50
        });
    },

    // story_title_view.js: Build the metadata used to render a tier badge
    // for a single cluster sibling. Centralized so both the compact source
    // list and the detail-view badge path produce identical markup.
    _cluster_tier_meta: function (raw_tier) {
        var tier = raw_tier === 'title' ? 'title' : 'related';
        var label = tier === 'title' ? gettext('Match') : gettext('Related');
        var tooltip = tier === 'title' ? gettext('Matched via a duplicate title') : gettext('Matched via related topics');
        return {
            tier: tier,
            label: label,
            tooltip: tooltip,
            row_class: ' NB-cluster-tier-' + tier,
            badge_html: '<span class="NB-cluster-tier-badge" title="' + _.escape(tooltip) + '">' + _.escape(label) + '</span>'
        };
    },

    render_cluster_sources: function () {
        var cluster_stories = this.model.get('cluster_stories');
        if (!cluster_stories || !cluster_stories.length) return;
        if (this.options.is_cluster_detail) return;

        var preview_style = NEWSBLUR.assets.preference('cluster_preview_style') || 'single_line';
        var is_expanded = preview_style === 'expanded';
        var image_pref = NEWSBLUR.assets.preference('image_preview') || 'none';
        var show_image = image_pref && image_pref !== 'none';

        var $container = $('<div class="NB-story-cluster-sources"></div>');
        cluster_stories = _.sortBy(cluster_stories, function (cs) {
            return -parseInt(cs.story_timestamp, 10);
        });
        if (!NEWSBLUR.Globals.is_archive) {
            cluster_stories = cluster_stories.slice(0, 1);
        }
        var self = this;
        _.each(cluster_stories, function (cs) {
            var feed = NEWSBLUR.assets.get_feed(cs.story_feed_id);
            var favicon = feed ? $.favicon_html(feed) : '';
            var title = cs.story_title ? $('<div/>').html(cs.story_title).text() : '';
            var date = '';
            if (cs.story_timestamp) {
                var d = new Date(parseInt(cs.story_timestamp, 10) * 1000);
                var now = new Date();
                var diff_hours = Math.round((now - d) / (1000 * 60 * 60));
                var diff_days = Math.round(diff_hours / 24);
                date = diff_hours < 24 ?
                    interpolate(ngettext('%(count)sh ago', '%(count)sh ago', diff_hours), {count: diff_hours}, true) :
                    interpolate(ngettext('%(count)sd ago', '%(count)sd ago', diff_days), {count: diff_days}, true);
            }
            var feed_title = feed ? feed.get('feed_title') : '';
            var favicon_color = feed ? '#' + feed.get('favicon_color') : '#505050';
            var favicon_fade = feed ? '#' + feed.get('favicon_fade') : '#707070';

            // Score indicator class
            var score = cs.score || 0;
            var score_class = score > 0 ? 'NB-story-positive' : (score < 0 ? 'NB-story-negative' : 'NB-story-neutral');
            var read_class = cs.read_status ? ' read' : '';

            var tier_meta = self._cluster_tier_meta(cs.cluster_tier);
            var tier_class = tier_meta.row_class;
            var tier_badge_html = tier_meta.badge_html;

            if (is_expanded) {
                // Expanded mode: reuse .NB-story-title structure with .NB-story-title-cluster modifier
                var image_html = '';
                var has_image = show_image && cs.image_urls && cs.image_urls.length;
                if (has_image) {
                    var image_url = cs.image_urls[0];
                    if (window.location.protocol == 'https:' && _.string.startsWith(image_url, "http://")) {
                        var secure = cs.secure_image_thumbnails && cs.secure_image_thumbnails[image_url];
                        if (secure) image_url = secure;
                    }
                    image_html = '<div class="NB-storytitles-story-image-container">' +
                        '<div class="NB-storytitles-story-image" style="background-image: none, url(\'' + _.escape(image_url) + '\');"></div>' +
                        '</div>';
                }

                var content_preview = '';
                if (cs.story_content) {
                    content_preview = cs.story_content
                        .replace(/<p(>| [^>]+>)/ig, '\n\n')
                        .replace(/(<br(\s*\/)?>\s*){3,}/igm, '\n\n')
                        .replace(/<(\/)?h[1-6].*?>/igm, '\n\n')
                        .replace(/<(div).*?>/igm, '\n\n')
                        .replace(/<blockquote.*?>/igm, '\n\n')
                        .replace(/<[^>]+>/ig, ' ')
                        .replace(/&nbsp;/ig, ' ')
                        .replace(/[\u00a0\u200c]/g, ' ')
                        .replace(/\s+/gm, ' ');
                    content_preview = _.string.prune(_.string.trim(content_preview), 120, "...");
                }

                var authors = cs.story_authors || '';
                var $source = $(
                    '<div class="NB-story-title NB-story-title-cluster ' + score_class + read_class + tier_class +
                    (has_image ? ' NB-has-image' : '') + '" ' +
                    'data-story-hash="' + cs.story_hash + '" data-feed-id="' + cs.story_feed_id + '" data-story-title="' + _.escape(title) + '">' +
                    '<div class="NB-storytitles-feed-border-inner" style="background-color: ' + favicon_fade + ';"></div>' +
                    '<div class="NB-storytitles-feed-border-outer" style="background-color: ' + favicon_color + ';"></div>' +
                    '<a class="story_title">' +
                    '<div class="NB-storytitles-sentiment"></div>' +
                    image_html +
                    '<div class="NB-story-feed">' + favicon + '</div>' +
                    '<span class="NB-storytitles-title" dir="auto">' + _.escape(title) + '</span>' +
                    (content_preview ? '<div class="NB-storytitles-content-preview" dir="auto">' + _.escape(content_preview) + '</div>' : '') +
                    '<div class="NB-story-title-split-bottom">' +
                    '<span class="story_date" dir="auto">' + date + '</span> ' +
                    (authors ? '<span class="NB-middot">&middot;</span> <span class="NB-storytitles-author" dir="auto">' + _.escape(authors) + '</span>' : '') +
                    '<span class="NB-middot">&middot;</span> ' + tier_badge_html +
                    '</div>' +
                    '</a>' +
                    '</div>');
                $container.append($source);
            } else {
                // Single line mode (default)
                var cluster_image_html = '';
                var has_cluster_image = show_image && cs.image_urls && cs.image_urls.length;
                if (has_cluster_image) {
                    var cluster_image_url = cs.image_urls[0];
                    if (window.location.protocol == 'https:' && _.string.startsWith(cluster_image_url, "http://")) {
                        var cluster_secure = cs.secure_image_thumbnails && cs.secure_image_thumbnails[cluster_image_url];
                        if (cluster_secure) cluster_image_url = cluster_secure;
                    }
                    cluster_image_html = '<div class="NB-cluster-story-image" style="background-image: url(\'' + _.escape(cluster_image_url) + '\');"></div>';
                }
                var $source = $('<div class="NB-story-cluster-source ' + score_class + read_class + tier_class +
                    (has_cluster_image ? ' NB-has-cluster-image' : '') + '" ' +
                    'data-story-hash="' + cs.story_hash + '" data-feed-id="' + cs.story_feed_id + '" data-story-title="' + _.escape(title) + '">' +
                    '<div class="NB-storytitles-feed-border-outer" style="background-color: ' + favicon_color + ';"></div>' +
                    '<div class="NB-storytitles-feed-border-inner" style="background-color: ' + favicon_fade + ';"></div>' +
                    '<div class="NB-cluster-sentiment"></div>' +
                    favicon +
                    '<span class="NB-cluster-story-title" dir="auto">' + _.escape(title) + '</span>' +
                    // Tier badge sits right after the title so the reason the
                    // story was clustered is adjacent to the title itself.
                    // The image thumbnail is pushed to the right edge next to
                    // the date so it reads as a row-level affordance.
                    tier_badge_html +
                    cluster_image_html +
                    '<span class="NB-cluster-date" dir="auto">' + date + '</span>' +
                    '</div>');
                $container.append($source);
            }
        });
        this.$('.NB-story-title').after($container);
    },

    // render_cluster_sources() early-returns for cluster-detail views
    // (they render full story rows, not the compact source list), so we
    // attach the tier badge here instead.
    render_cluster_detail_badge: function () {
        if (!this.options.is_cluster_detail) return;
        var tier_meta = this._cluster_tier_meta(this.model.get('cluster_tier'));
        this.$el.addClass('NB-cluster-tier-' + tier_meta.tier);
        // Prefer the split-bottom metadata row; fall back to the title row.
        var $target = this.$('.NB-story-title-split-bottom').first();
        if (!$target.length) $target = this.$st;
        $target.append(tier_meta.badge_html);
    },

    select_cluster_story: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var story_hash = $(e.currentTarget).data('story-hash');
        var story_title = $(e.currentTarget).data('story-title');
        if (!story_hash) return;

        // Check if this story is in the current collection
        var story = NEWSBLUR.assets.stories.get_by_story_hash(story_hash);
        if (story) {
            NEWSBLUR.reader.ensure_story_is_visible_in_feed(story);
            story.set('selected', true, { 'click_on_story_title': true });
        } else {
            // Open the feed containing this story
            var feed_id = $(e.currentTarget).data('feed-id');
            if (feed_id) {
                NEWSBLUR.reader.open_feed(feed_id, {
                    'story_id': story_hash,
                    'story_title': story_title
                });
            }
        }
    },

    show_manage_menu_rightclick: function (e) {
        if (!e.mobile_long_press && !NEWSBLUR.assets.preference('show_contextmenus')) return;

        return this.show_manage_menu(e);
    },

    show_manage_menu: function (e) {
        e.preventDefault();
        e.stopPropagation();
        if (this.options.on_dashboard || this.options.on_discover_feed || this.options.on_discover_story) {
            return this.select_story(e);
        }
        // story_title_view.js: another site's version of a story, listed inside the open story,
        // is not one of the list's own stories, which reader.js make_manage_menu builds a menu
        // from. It threw there, after a phone had already dimmed the screen for the menu.
        if (!NEWSBLUR.assets.get_story(this.model.id)) return;

        // NEWSBLUR.log(["showing manage menu", this.model.is_social() ? 'socialfeed' : 'feed', $(this.el), this]);
        NEWSBLUR.reader.show_manage_menu('story', this.$st, {
            story_id: this.model.id,
            feed_id: this.model.get('story_feed_id'),
            rightclick: e.which >= 2
        });
        return false;
    },

    // story_title_view.js: an arrow's press is only a press (NEWSBLUR.reader.press_relevance): the row is not opened,
    // selected or read, and the link the row is drawn in is not followed.
    press_relevance: function (e) {
        e.preventDefault();
        e.stopPropagation();
        NEWSBLUR.utils.hide_tip();
        NEWSBLUR.reader.press_relevance(this.model.get('story_hash'), parseInt($(e.currentTarget).attr('data-value'), 10));
    },

    // story_title_view.js: reader.js binds Enter and Space on the document, to open and page through stories; an arrow
    // with the keyboard focus takes them as a button does, as the open story's Mark read button does
    // (story_detail_view.js read_button_keydown).
    relevance_button_keydown: function (e) {
        if (e.key === 'Enter' || e.key === ' ') e.stopPropagation();
    },

    // story_title_view.js: a double click on the arrows doesn't open the story.
    keep_relevance_press: function (e) {
        e.preventDefault();
        e.stopPropagation();
    },

    // story_title_view.js: in a split row the arrows sit inside the row's link, which the browser drags. A press that
    // starts on them starts no drag of it, and the click that follows still presses. One let go over the rest of the
    // row is no click on the row either (select_story), so it selects nothing.
    hold_relevance_press: function (e) {
        e.preventDefault();
        this.holding_relevance_press = true;
        $(document).one('mouseup', _.bind(function () {
            _.defer(_.bind(function () { this.holding_relevance_press = false; }, this));
        }, this));
    },

    // story_title_view.js: a press anywhere else on the row is a plain press, whose click selects the story. The hold
    // belongs only to the press that began on the arrows, so every other press lets it go here, including after a
    // press on the arrows let go outside the window, whose mouseup the page never hears. Rows without the arrows
    // never hold, and do nothing here.
    start_row_press: function (e) {
        if (!this.holding_relevance_press) return;
        if (!$(e.target).closest('.NB-relevance-vote').length) this.holding_relevance_press = false;
    },

    mouseenter_manage_icon: function () {
        var menu_height = 270;
        // console.log(["mouseenter_manage_icon", this.$el.offset().top, $(window).height(), menu_height]);
        if (this.$el.offset().top > $(window).height() - menu_height) {
            this.$st.addClass('NB-hover-inverse');
        }
    },

    mouseleave_manage_icon: function () {
        this.$st.removeClass('NB-hover-inverse');
    },

    open_story_in_story_view: function (e) {
        e.preventDefault();
        e.stopPropagation();
        // story_title_view.js: an Add Site card row (add_site_view.js open_card_story) already opened its story
        // on the first click of the double click.
        if (this.options.on_story_click) return false;
        if (this.options.on_dashboard || this.options.on_discover_feed || this.options.on_discover_story) {
            return this.select_story(e);
        }

        // story_title_view.js: this click opens the story in Story view by hand, so the story pane slides.
        NEWSBLUR.app.story_tab_view.prepare_story(this.model, true, { slide: true });
        NEWSBLUR.app.story_tab_view.open_story(this.model);
        return false;
    },

    switch_story_view: function (story, selected, options) {
        // console.log(['switch_story_view title', story, selected, options]);
        if (selected && !options.selected_by_scrolling) {
            var story_view = NEWSBLUR.assets.view_setting(story.get('story_feed_id'), 'view');
            if (story_view != NEWSBLUR.reader.story_view) {
                console.log(['story title, switch story view', NEWSBLUR.reader.story_view]);
                NEWSBLUR.reader.set_correct_story_view_for_feed();
                NEWSBLUR.reader.switch_to_correct_view();
                NEWSBLUR.reader.switch_taskbar_view();
            }
        }
    }

});
