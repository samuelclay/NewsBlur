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

        var list_row = this.options.is_list || (story_layout == 'split' && _.contains(['north', 'south'], pane_anchor));
        if (this.options.is_grid || this.options.is_magazine) {
            if (this.model.get('selected') && !this.opens_mobile_story_page()) {
                list_row = true;
            } else {
                template_name = this.options.is_grid ? 'grid_template' : 'magazine_template';
            }
        }
        // story_title_view.js: the phone list uses compact Split rows, even when expanded.
        if (this.options.is_list && this.is_mobile_layout()) list_row = false;

        var row_pieces = this.row_pieces();
        var story_feed = this.get_story_feed();
        var river_feed = (this.options.override_layout == 'split' ||
            NEWSBLUR.reader.flags.river_view ||
            NEWSBLUR.reader.flags.social_view) &&
            story_feed;
        // console.log(['render story title', template_name, this.$el[0], this.options.is_grid, this.show_image_preview(), this.options.override_layout, NEWSBLUR.assets.get_feed(this.model.get('story_feed_id'))]);
        this.$el.html(this[template_name]({
            story: this.model,
            feed: river_feed,
            story_feed: story_feed,
            options: this.options,
            show_content_preview: this.show_content_preview(template_name),
            content_preview_class: this.get_content_preview_class(),
            show_image_preview: this.show_image_preview(),
            row_layout: list_row ? 'list' : 'split',
            // story_title_view.js: what the row layouts draw beyond the standard row
            // (css/reader/story_titles_rows.css): the site's color on the row, its icon on its own,
            // a section label, the time in two pieces, a sortable time and the site's address.
            row_style: this.row_style(),
            row_pieces: this.row_pieces_template(row_pieces),
            row: row_pieces
        }));
        this.$wrap = this.$(".NB-story-title-wrap");
        this.$st = this.$(".NB-story-title");
        this.render_team_read();
        this.render_team_story_line();
        this.render_relevance_vote();
        if (this.collection && this.collection.relevance) this.render_relevance_marks();
        this.apply_story_image_style();
        this.render_cluster_sources();
        this.render_cluster_detail_badge();
        this.toggle_classes();
        this.toggle_read_status();
        this.color_feedbar();
        this.load_youtube_embeds();
        this.apply_classifier_filter_highlight();
        if (this.options.is_grid || this.options.is_magazine) this.watch_grid_image();
        if (story_layout == 'list' && this.show_image_preview()) this.watch_grid_image();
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
        var $flags = this.$st.find('.NB-storytitles-flags').first();
        if ($flags.length) {
            // story_title_view.js: in Split and List rows (.NB-storytitles-byline grid), place the
            // pill inside the flex flags slot right after the date so it stays on one line.
            $flags.prepend($read);
        } else {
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
            if (idx > 0) word_nodes.push($.make('span', { className: 'NB-team-middot' }, '\u00B7'));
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

        var $byline = this.$st.find('.NB-storytitles-byline').first();
        var $bottom = this.$st.find('.NB-storytitles-grid-bottom, .NB-storytitles-magazine-bottom').first();
        if ($byline.length) {
            // story_title_view.js: in Split and List rows, place the quiet team line after the
            // byline grid so it spans the story's title track cleanly across every row style.
            $byline.after($line);
        } else if ($bottom.length) {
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
            var $vote_host = this.$st.find('.NB-storytitles-flags').first();
            if (!$vote_host.length) {
                $vote_host = this.$st.find('.NB-storytitles-grid-bottom, .NB-storytitles-magazine-bottom, ' +
                    '.NB-story-title-split-bottom, .NB-story-title-list-bottom').first();
            }
            $vote_host.append($vote);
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
        var $byline = this.$st.find('.NB-storytitles-byline').first();
        var $flags = this.$st.find('.NB-storytitles-flags').first();
        var $line = this.$st.find('.NB-storytitles-grid-bottom, .NB-storytitles-magazine-bottom').first();
        if (this.options.on_dashboard) {
            var tier = this.model.get('relevance_tier');
            var $signal_host = $flags.length ? $flags : ($line.length ? $line : this.$st.find('.NB-story-title-split-bottom').first());
            if (typeof tier != 'number' || !$signal_host.length) return;
            $signal_host.prepend($.make('span', {
                className: 'NB-relevance-row-signal NB-relevance-glyph-signal',
                'data-tip': rules.tier_label(tier),
                'aria-label': rules.tier_label(tier)
            }, _.map(_.range(4), function (i) { return $.make('i', { className: i < tier + 2 ? 'NB-on' : '' }); })));
            return;
        }
        var feed_id = this.model.get('story_feed_id');
        var feed = NEWSBLUR.assets.get_feed(feed_id);
        var pill = rules.trained_pill(this.model, NEWSBLUR.assets.classifiers[feed_id],
            feed && (NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(feed.get('feed_title')) : feed.get('feed_title')));
        if (pill) {
            var $trained = $.make('span', {
                className: 'NB-relevance-trained NB-relevance-trained-' + (pill.like ? 'like' : 'dislike'),
                'data-tip': pill.tip
            }, [
                $.make('span', { className: 'NB-relevance-trained-thumb', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-relevance-trained-text', dir: 'auto' }).text(pill.text)
            ]);
            if ($byline.length) {
                // story_title_view.js: a line of its own under the byline grid, which keeps the date and author whole.
                $byline.after($.make('div', { className: 'NB-relevance-trained-row' }, [$trained]));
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

    // story_title_view.js: expose the site's favicon_color (--st-site) and favicon_fade
    // (--st-site-fade) on the row/card so dual-tone bars, spines, rails and color cards match the
    // publication's exact palette (story_titles_rows.css, story_titles_grid.css, story_titles_magazine.css).
    row_style: function () {
        var feed = this.get_story_feed();
        var color = feed && feed.get('favicon_color');
        if (!color || !(/^[0-9a-f]{3,8}$/i).test(color)) return '';
        var fade = feed && feed.get('favicon_fade');
        var parts = ['--st-site: #' + color];
        if (fade && (/^[0-9a-f]{3,8}$/i).test(fade)) {
            parts.push('--st-site-fade: #' + fade);
        }
        return 'style="' + parts.join('; ') + ';"';
    },

    _row_date_formatters: {},

    // story_title_view.js: cache Intl.DateTimeFormat instances by language and 12/24-hour clock
    // preference so story rows reuse formatters instead of rebuilding locale state on every render.
    row_date_formatters: function (language, hour12) {
        var key = language + '|' + (hour12 === false ? '24' : 'locale');
        var cached = this._row_date_formatters[key];
        if (!cached) {
            var make_formatter = function (options) {
                try {
                    return new Intl.DateTimeFormat(language, options);
                } catch (e) {
                    return null;
                }
            };
            cached = this._row_date_formatters[key] = {
                time: make_formatter({ hour: 'numeric', minute: '2-digit', hour12: hour12 }),
                weekday: make_formatter({ weekday: 'short' }),
                month_day: make_formatter({ month: 'short', day: 'numeric' })
            };
        }
        return cached;
    },

    // story_title_view.js: the pieces only some row layouts show. The site's icon is drawn even in a
    // single site's list, where the row has no site name. The section label is the story's first tag;
    // a story with none is labelled with its site where sites are shown. The time comes apart as a
    // lead and a rest ("9:14" and "AM" today, "Fri" and "6:30 PM" this week, "Dec 4" before that), and
    // the stamp is the time written to sort ("09:14" today, "2026-12-04 18:30" before).
    row_pieces: function () {
        var feed = this.get_story_feed();
        var shows_site = this.options.override_layout == 'split' || NEWSBLUR.reader.flags.river_view || NEWSBLUR.reader.flags.social_view;
        var tag = _.first(this.model.get('story_tags') || []);
        var date = new Date(parseInt(this.model.get('story_timestamp'), 10) * 1000);
        var valid_date = !isNaN(date.getTime());
        var now = new Date();
        var language = (document.documentElement.lang || 'en') + '-u-nu-latn';
        var hour12 = NEWSBLUR.assets.preference('dateformat') == "24" ? false : undefined;
        var formatters = this.row_date_formatters(language, hour12);
        var pad = function (number) { return (number < 10 ? '0' : '') + number; };
        var time_parts = [];
        try {
            if (!valid_date || !formatters.time) throw new Error('unavailable');
            time_parts = formatters.time.formatToParts(date);
        } catch (e) {
            time_parts = [{ type: 'literal', value: pad(date.getHours()) + ':' + pad(date.getMinutes()) }];
        }
        var period = _.pluck(_.where(time_parts, { type: 'dayPeriod' }), 'value').join('');
        var clock = $.trim(_.pluck(_.reject(time_parts, function (part) { return part.type == 'dayPeriod'; }), 'value').join(''));
        var today = date.toDateString() == now.toDateString();
        var days_ago = (now.getTime() - date.getTime()) / (24 * 60 * 60 * 1000);
        var use_weekday = days_ago >= 0 && days_ago < 6;
        var day_formatter = use_weekday ? formatters.weekday : formatters.month_day;
        var day = valid_date && day_formatter ?
            day_formatter.format(date) :
            date.toLocaleDateString(language, use_weekday ? { weekday: 'short' } : { month: 'short', day: 'numeric' });
        var stamp = pad(date.getHours()) + ':' + pad(date.getMinutes());
        var link = feed && (feed.get('feed_link') || feed.get('feed_address')) || '';
        var feed_title = feed ? (NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(feed.get('feed_title')) : feed.get('feed_title')) : '';
        return {
            emblem_feed: feed,
            tag: tag || '',
            kicker: tag || (shows_site && feed_title) || '',
            kicker_is_site: !tag,
            clock_lead: today ? clock : day,
            clock_rest: today ? period : $.trim(clock + ' ' + period),
            stamp: today ? stamp : date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' + stamp,
            stamp_short: stamp,
            domain: shows_site ? link.replace(/^[a-z]+:\/\//i, '').replace(/^www\./i, '').split(/[\/?#]/)[0] : ''
        };
    },

    row_pieces_template: _.template('\
        <% if (emblem_feed) { %>\
            <div class="NB-storytitles-emblem"><%= $.favicon_html(emblem_feed) %></div>\
        <% } %>\
        <% if (kicker) { %>\
            <div class="NB-storytitles-kicker <% if (kicker_is_site) { %>NB-storytitles-kicker-site<% } %>" dir="auto"><% if (kicker_is_site && emblem_feed) { %><%= $.favicon_html(emblem_feed) %><% } %><%- kicker %></div>\
        <% } %>\
        <div class="NB-storytitles-clock" dir="auto">\
            <span class="NB-storytitles-clock-lead"><%- clock_lead %></span>\
            <span class="NB-storytitles-clock-rest"><%- clock_rest %></span>\
        </div>\
    '),

    // story_title_view.js: dir="auto" isolates feed titles, story titles, authors, previews and
    // dates, so mixed scripts keep their punctuation and truncate at the end of their own text
    // in both LTR and RTL interfaces (see media/css/reader/reader_rtl.css).
    template: _.template('\
        <div class="NB-story-title-wrap" <%= row_style %>>\
        <div class="NB-story-title NB-story-title-<%= row_layout %> <% if (feed) { %>NB-is-river<% } else { %>NB-is-single-feed<% } %> <% if (!show_content_preview) { %>NB-story-title-hide-preview<% } %> <% if (show_image_preview) { %>NB-has-image<% } %> " <%= row_style %>>\
            <div class="NB-storytitles-feed-border-inner"></div>\
            <div class="NB-storytitles-feed-border-outer"></div>\
            <%= row_pieces %>\
            <a href="<%- story.get("story_permalink") %>" class="story_title NB-hidden-fade">\
                <div class="NB-storytitles-sentiment" role="button"></div>\
                <div class="NB-story-manage-icon" role="button"></div>\
                <% if (show_image_preview) { %>\
                    <div class="NB-storytitles-story-image-container">\
                        <div class="NB-storytitles-story-image"></div>\
                    </div>\
                <% } %>\
                <span class="NB-storytitles-title" dir="auto"><% if (story.get("timeless")) { %><%- story.get("story_title") %><% } else { %><%= story.get("story_title") %><% } %></span>\
                <% if (show_content_preview) { %>\
                    <div class="NB-storytitles-content-preview <%= content_preview_class %>" dir="auto"><%= show_content_preview %></div>\
                <% } %>\
                <div class="NB-storytitles-byline">\
                    <% if (story_feed) { %>\
                        <div class="NB-story-feed">\
                            <%= $.favicon_html(story_feed) %>\
                            <% if (feed) { %>\
                                <span class="feed_title" dir="auto"><%- NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(feed.get("feed_title")) : feed.get("feed_title") %></span>\
                                <% if (row.domain) { %><span class="NB-storytitles-domain" dir="ltr"><%- row.domain %></span><% } %>\
                            <% } %>\
                        </div>\
                    <% } %>\
                    <div class="NB-storytitles-meta">\
                        <% if (story.story_authors()) { %><span class="NB-middot">&middot;</span><% } %>\
                        <span class="NB-storytitles-author" dir="auto"><%= story.story_authors() %></span>\
                        <div class="NB-story-title-<%= row_layout %>-bottom">\
                            <span class="story_date NB-hidden-fade"><span class="NB-storytitles-date-short" dir="auto"><%= story.formatted_short_date() %></span><span class="NB-storytitles-stamp" dir="ltr"><%- row.stamp %></span></span>\
                        </div>\
                        <div class="NB-storytitles-flags">\
                            <div class="NB-storytitles-star"></div>\
                            <div class="NB-storytitles-share"></div>\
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
                    </div>\
                </div>\
            </a>\
        </div>\
        </div>\
        <div class="NB-story-detail"></div>\
    '),

    // story_title_view.js: semantic Grid card template styled across all 16 presets and sg_*
    // options purely via CSS in css/reader/story_titles_grid.css. a.story_title is the real CSS
    // grid box (no display: contents) so the entire card including its photo is a native link.
    grid_template: _.template('\
        <% var raw_img_url = story.image_url(); var img_url = raw_img_url ? NEWSBLUR.Views.StoryTitleView.prototype.sanitize_css_image_url(raw_img_url) : null; %>\
        <div class="NB-story-title-wrap" <%= row_style %>>\
        <div class="NB-story-title NB-story-title-grid <% if (img_url) { %>NB-has-image<% } else { %>NB-no-image<% } %> <% if (feed) { %>NB-is-river<% } else { %>NB-is-single-feed<% } %> <% if (row.tag) { %>NB-has-tag<% } %> <% if (!show_content_preview) { %>NB-story-title-hide-preview<% } %>" <%= row_style %>>\
            <div class="NB-storytitles-feed-border-inner"></div>\
            <div class="NB-storytitles-feed-border-outer"></div>\
            <div class="NB-sg-scrim" aria-hidden="true"></div>\
            <div class="NB-sg-outline" aria-hidden="true"></div>\
            <a href="<%- story.get("story_permalink") %>" class="story_title NB-hidden-fade">\
                <div class="NB-sg-rail" aria-hidden="true"></div>\
                <% if (img_url) { %>\
                    <div class="NB-storytitles-story-image-container NB-sg-media">\
                        <div class="NB-storytitles-story-image" style="background-image: none, url(\'<%= img_url %>\'); display: block;"></div>\
                    </div>\
                <% } %>\
                <div class="NB-sg-fallback">\
                    <% if (row.tag) { %><span class="NB-sg-fallback-tag" dir="auto"><%- row.tag %></span><% } %>\
                    <div class="NB-sg-fallback-quote" dir="auto"><%= show_content_preview || (story.get("timeless") ? _.escape(story.get("story_title")) : story.get("story_title")) %></div>\
                </div>\
                <div class="NB-sg-glass-bg" aria-hidden="true"></div>\
                <div class="NB-sg-head-bar" aria-hidden="true"></div>\
                <div class="NB-sg-spine" aria-hidden="true"></div>\
                <div class="NB-sg-kicker">\
                    <div class="NB-sg-top">\
                        <span class="NB-sg-index" aria-hidden="true"></span>\
                        <div class="NB-storytitles-sentiment" role="button"></div>\
                        <div class="NB-story-manage-icon" role="button"></div>\
                        <% if (story_feed) { %>\
                            <div class="NB-story-feed">\
                                <%= $.favicon_html(story_feed) %>\
                                <% if (feed) { %>\
                                    <span class="feed_title" dir="auto"><%- NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(feed.get("feed_title")) : feed.get("feed_title") %></span>\
                                    <% if (row.domain) { %><span class="NB-storytitles-domain" dir="ltr"><%- row.domain %></span><% } %>\
                                <% } %>\
                            </div>\
                        <% } %>\
                        <div class="NB-storytitles-star"></div>\
                        <div class="NB-storytitles-share"></div>\
                    </div>\
                    <% if (row.tag) { %>\
                        <span class="NB-storytitles-tag"><bdi><%- row.tag %></bdi></span>\
                    <% } %>\
                </div>\
                <span class="NB-storytitles-title" dir="auto"><% if (story.get("timeless")) { %><%- story.get("story_title") %><% } else { %><%= story.get("story_title") %><% } %></span>\
                <% if (show_content_preview) { %>\
                    <div class="NB-storytitles-content-preview <%= content_preview_class %>" dir="auto"><%= show_content_preview %></div>\
                <% } %>\
                <div class="NB-storytitles-grid-bottom NB-sg-foot">\
                    <% if (row.domain) { %><span class="NB-sg-foot-domain" dir="ltr"><%- row.domain %></span><% } %>\
                    <span class="NB-storytitles-author" dir="auto"><%= story.story_authors() %></span>\
                </div>\
                <span class="story_date NB-hidden-fade" dir="auto"><span class="NB-storytitles-date-short"><%= story.formatted_short_date() %></span><span class="NB-storytitles-stamp" dir="ltr"><%- row.stamp_short %></span></span>\
            </a>\
            <% if (story.get("comment_count_friends")) { %>\
                <div class="NB-storytitles-shares">\
                    <% _.each(story.get("commented_by_friends"), function(user_id) { %>\
                        <% var profile = NEWSBLUR.assets.user_profiles.find(user_id); if (profile) { %>\
                            <img class="NB-user-avatar" src="<%= profile.get("photo_url") %>">\
                        <% } %>\
                    <% }) %>\
                </div>\
            <% } %>\
        </div>\
        </div>\
        <div class="NB-story-detail"></div>\
    '),

    // story_title_view.js: semantic Magazine template styled across all 16 presets and sm_*
    // options purely via CSS in css/reader/story_titles_magazine.css. Uses real flex/grid/subgrid
    // boxes on a.story_title and .NB-sm-body (never display: contents).
    magazine_template: _.template('\
        <% var raw_img_url = story.image_url(); var img_url = raw_img_url ? NEWSBLUR.Views.StoryTitleView.prototype.sanitize_css_image_url(raw_img_url) : null; %>\
        <div class="NB-story-title-wrap" <%= row_style %>>\
        <div class="NB-story-title NB-story-title-magazine <% if (img_url) { %>NB-has-image<% } else { %>NB-no-image<% } %> <% if (feed) { %>NB-is-river<% } else { %>NB-is-single-feed<% } %> <% if (row.tag) { %>NB-has-tag<% } %> <% if (!show_content_preview) { %>NB-story-title-hide-preview<% } %>" <%= row_style %>>\
            <div class="NB-storytitles-feed-border-inner"></div>\
            <div class="NB-storytitles-feed-border-outer"></div>\
            <div class="NB-sm-scrim" aria-hidden="true"></div>\
            <div class="NB-sm-outline" aria-hidden="true"></div>\
            <a href="<%- story.get("story_permalink") %>" class="story_title NB-hidden-fade">\
                <span class="NB-sm-index" aria-hidden="true"></span>\
                <div class="NB-sm-bar" aria-hidden="true"></div>\
                <% if (img_url) { %>\
                    <div class="NB-storytitles-story-image-container NB-sm-media">\
                        <div class="NB-storytitles-story-image" style="background-image: none, url(\'<%= img_url %>\'); display: block;"></div>\
                    </div>\
                <% } %>\
                <div class="NB-sm-fallback">\
                    <span class="NB-sm-qmark" aria-hidden="true">&ldquo;</span>\
                    <div class="NB-sm-fallback-quote" dir="auto"><%= show_content_preview || (story.get("timeless") ? _.escape(story.get("story_title")) : story.get("story_title")) %></div>\
                </div>\
                <div class="NB-sm-sheet">\
                    <% if (row.tag) { %>\
                        <span class="NB-sm-seam-pill" dir="auto"><%- row.tag %></span>\
                    <% } %>\
                    <div class="NB-sm-rule-tick" aria-hidden="true"></div>\
                    <div class="NB-sm-top">\
                        <div class="NB-storytitles-sentiment" role="button"></div>\
                        <div class="NB-story-manage-icon" role="button"></div>\
                        <% if (story_feed) { %>\
                            <div class="NB-story-feed">\
                                <%= $.favicon_html(story_feed) %>\
                                <% if (feed) { %>\
                                    <span class="feed_title" dir="auto"><%- NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(feed.get("feed_title")) : feed.get("feed_title") %></span>\
                                    <% if (row.domain) { %><span class="NB-storytitles-domain" dir="ltr"><%- row.domain %></span><% } %>\
                                <% } %>\
                            </div>\
                        <% } %>\
                        <div class="NB-storytitles-star"></div>\
                        <div class="NB-storytitles-share"></div>\
                        <span class="story_date NB-hidden-fade" dir="auto"><span class="NB-storytitles-date-short"><%= story.formatted_short_date() %></span><span class="NB-storytitles-stamp" dir="ltr"><%- row.stamp_short %></span></span>\
                    </div>\
                    <div class="NB-storytitles-content NB-sm-body">\
                        <span class="NB-storytitles-title" dir="auto"><% if (story.get("timeless")) { %><%- story.get("story_title") %><% } else { %><%= story.get("story_title") %><% } %></span>\
                        <div class="NB-sm-orn" aria-hidden="true"></div>\
                        <% if (show_content_preview) { %>\
                            <div class="NB-storytitles-content-preview <%= content_preview_class %>" dir="auto"><%= show_content_preview %></div>\
                        <% } %>\
                    </div>\
                    <div class="NB-storytitles-magazine-bottom NB-sm-foot">\
                        <span class="NB-storytitles-author" dir="auto"><%= story.story_authors() %></span>\
                        <% if (row.tag) { %><span class="NB-storytitles-tag" dir="auto"><%- row.tag %></span><% } %>\
                    </div>\
                </div>\
            </a>\
            <% if (story.get("comment_count_friends")) { %>\
                <div class="NB-storytitles-shares">\
                    <% _.each(story.get("commented_by_friends"), function(user_id) { %>\
                        <% var profile = NEWSBLUR.assets.user_profiles.find(user_id); if (profile) { %>\
                            <img class="NB-user-avatar" src="<%= profile.get("photo_url") %>">\
                        <% } %>\
                    <% }) %>\
                </div>\
            <% } %>\
        </div>\
        </div>\
        <div class="NB-story-detail"></div>\
    '),

    // story_title_view.js: a grid card in the phone layout (views/mobile_layout_view.js). Embedded
    // story lists like the dashboard pass override_layout and keep their own behavior.
    is_mobile_layout: function () {
        return !!(!this.options.override_layout && NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.is_active());
    },

    // story_title_view.js: phone grids, magazine streams and full-screen lists show a story on its
    // own screen (views/mobile_story_pager_view.js) instead of expanding it in the list.
    opens_mobile_story_page: function () {
        return this.is_mobile_layout() && (!!this.options.is_grid || !!this.options.is_magazine || NEWSBLUR.app.mobile.layout() === 'page');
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
        // story_title_view.js: sync the bottom taskbar Style button to Story once an inline story
        // opens (deferring too so stories.js detect_selected_story has already set active_story).
        if (NEWSBLUR.Appearance) {
            if (temporary_text) NEWSBLUR.Appearance.refresh_story_controls();
            NEWSBLUR.Appearance.label_triggers();
            _.defer(_.bind(NEWSBLUR.Appearance.label_triggers, NEWSBLUR.Appearance));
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
        if (NEWSBLUR.Appearance) {
            NEWSBLUR.Appearance.label_triggers();
            _.defer(_.bind(NEWSBLUR.Appearance.label_triggers, NEWSBLUR.Appearance));
        }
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

    dashboard_river_id: function () {
        return this.options.on_dashboard &&
            this.options.on_dashboard.model &&
            this.options.on_dashboard.model.get('river_id');
    },

    show_content_preview: function (template_name) {
        // story_title_view.js: Grid and Magazine have their own independent sg_preview / sm_preview
        // preferences (and no-image quote fallbacks), so always render clean prose and let CSS clamp
        // or hide it live without being suppressed by List's show_content_preview setting.
        if (_.contains(['grid_template', 'magazine_template'], template_name)) {
            var card_preview = this.model.content_preview('story_content', 900);
            if (!card_preview) return false;
            var card_title = this.model.content_preview('story_title') || '';
            if (card_preview.length < 15) return false;
            if (card_title.length >= 25 && card_title.substr(0, 30) == card_preview.substr(0, 30) && card_preview.length <= card_title.length + 10) {
                return false;
            }
            return card_preview;
        }

        var story_layout = this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        var pref_layout = this.options.in_add_site_view ? 'list' : (this.options.override_layout ? null : story_layout);
        var preference = NEWSBLUR.Appearance ?
            NEWSBLUR.Appearance.linear_pref('show_content_preview', pref_layout, this.dashboard_river_id()) :
            NEWSBLUR.assets.preference('show_content_preview');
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
        var story_layout = this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        var pref_layout = this.options.in_add_site_view ? 'list' : (this.options.override_layout ? null : story_layout);
        var show_image_preview = NEWSBLUR.Appearance ?
            NEWSBLUR.Appearance.linear_pref('image_preview', pref_layout, this.dashboard_river_id()) :
            NEWSBLUR.assets.preference('image_preview');
        if (!show_image_preview || show_image_preview == "none") {
            return false;
        }

        // Always show image preview in add site view if preference is set
        if (this.options.in_add_site_view) {
            return !!this.model.image_url();
        }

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

    // story_title_view.js: sanitize untrusted story image URLs before applying CSS background-image
    sanitize_css_image_url: function (url) {
        if (!url || typeof url !== 'string') return '';
        var trimmed = $.trim(url);
        if (!/^https?:\/\//i.test(trimmed)) return '';
        return trimmed.replace(/["'()\\<>\s]/g, function (ch) {
            return '%' + ('0' + ch.charCodeAt(0).toString(16).toUpperCase()).slice(-2);
        });
    },

    apply_story_image_style: function () {
        var image_url = this.sanitize_css_image_url(this.model.image_url());
        if (!image_url) return;
        var styles = {
            'background-image': 'none, url("' + image_url + '")'
        };
        if (this.options.is_grid) {
            styles.display = 'block';
        }
        this.$(".NB-storytitles-story-image").css(styles);
    },

    found_largest_image: function (image_url) {
        if (this.load_youtube_embeds()) {
            return;
        }
        var safe_url = this.sanitize_css_image_url(image_url);
        if (!safe_url) return;

        this.$(".NB-storytitles-story-image").css({
            'background-image': 'none, url("' + safe_url + '")',
            'display': 'block'
        });
    },

    watch_grid_image: function (index) {
        if (!index) index = 0;
        var self = this;
        if (!index && this.load_youtube_embeds()) {
            return;
        }
        var raw_url = this.model.image_url(index);
        if (!raw_url) {
            if (this.$st && (this.options.is_grid || this.options.is_magazine)) {
                this.$st.removeClass('NB-has-image').addClass('NB-no-image');
            }
            return;
        }
        var safe_url = this.sanitize_css_image_url(raw_url);
        if (!safe_url) {
            self.watch_grid_image(index + 1);
            return;
        }
        var $img = $("<img>");
        $img.imagesLoaded(function () {
            if ($img[0].width > 60 && $img[0].height > 60) {
                var loaded_url = self.sanitize_css_image_url($img.attr('src'));
                if (!loaded_url) return;
                self.$(".NB-storytitles-story-image").css({
                    'background-image': 'none, url("' + loaded_url + '")',
                    'display': 'block'
                });
                if (self.$st && (self.options.is_grid || self.options.is_magazine)) {
                    self.$st.addClass('NB-has-image').removeClass('NB-no-image');
                }
            } else {
                self.watch_grid_image(index + 1);
            }
        }).attr('src', safe_url).each(function () {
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
        this.$st.removeClass('NB-story-negative NB-story-neutral NB-story-positive')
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
        if ((this.options.is_grid || this.options.is_magazine) && !this.opens_mobile_story_page()) this.render();

        if (this.$wrap) this.$wrap.toggleClass('NB-selected', !!this.model.get('selected'));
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
        var story_layout = this.options.override_layout ||
            NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout');
        var pref_layout = this.options.in_add_site_view ? 'list' : (this.options.override_layout ? null : story_layout);
        var river_id = this.dashboard_river_id();
        var image_pref = (NEWSBLUR.Appearance ?
            NEWSBLUR.Appearance.linear_pref('image_preview', pref_layout, river_id) :
            NEWSBLUR.assets.preference('image_preview')) || 'none';
        var show_image = image_pref && image_pref !== 'none';
        // story_title_view.js: honor the active linear Preview setting for expanded cluster rows.
        var preview_pref = NEWSBLUR.Appearance ?
            NEWSBLUR.Appearance.linear_pref('show_content_preview', pref_layout, river_id) :
            NEWSBLUR.assets.preference('show_content_preview');
        var show_cluster_preview = !!preview_pref && preview_pref !== 'title' && preview_pref !== 'none';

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
                if (show_cluster_preview && cs.story_content) {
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
        // story_title_view.js: keep cluster sources outside .NB-story-title-wrap so the wrapper
        // only frames the primary row/card for crisp dividers and selection rings.
        var $anchor = this.$('.NB-story-title-wrap').first();
        ($anchor.length ? $anchor : this.$('.NB-story-title')).after($container);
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
        options = options || {};
        if (selected && !options.selected_by_scrolling) {
            var story_view = NEWSBLUR.assets.view_setting(story.get('story_feed_id'), 'view');
            if (story_view != NEWSBLUR.reader.story_view) {
                var slide = !options.selected_automatically;
                console.log(['story title, switch story view', NEWSBLUR.reader.story_view]);
                NEWSBLUR.reader.set_correct_story_view_for_feed();
                // story_title_view.js: a story picked by hand whose site keeps another view slides the story pane
                // across to it (reader.js position_story_pane), as the view buttons do; automatic open selection jumps.
                NEWSBLUR.reader.switch_to_correct_view({ slide: slide });
                NEWSBLUR.reader.switch_taskbar_view(null, { slide: slide });
            }
        }
    }

});
