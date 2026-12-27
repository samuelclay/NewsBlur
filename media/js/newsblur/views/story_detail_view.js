NEWSBLUR.Views.StoryDetailView = Backbone.View.extend({

    tagName: 'li',

    className: 'NB-feed-story',

    FUDGE_CONTENT_HEIGHT_OVERAGE: 260,

    STORY_CONTENT_MAX_HEIGHT: 460, // ALSO CHANGE IN reader.css: .NB-story-content-wrapper-height-truncated

    events: {
        "click": "mark_read",
        "click .NB-timeless-feedback-vote": "save_timeless_feedback",
        "click .NB-timeless-story-topic": "toggle_timeless_story_topic",
        "click .NB-timeless-story-bar": "stop_timeless_bar_event",
        "mousedown .NB-timeless-story-bar": "stop_timeless_bar_event",
        "keydown .NB-timeless-story-bar": "stop_timeless_bar_event",
        "keypress .NB-timeless-story-bar": "stop_timeless_bar_event",
        "click .NB-feed-story-content a": "click_link_in_story",
        "click .NB-feed-story-share-container a": "click_link_in_story",
        "click .NB-feed-story-comments a": "click_link_in_story",
        "click .NB-feed-story-title": "click_link_in_story",
        "mouseenter .NB-feed-story-manage-icon": "mouseenter_manage_icon",
        "mouseleave .NB-feed-story-manage-icon": "mouseleave_manage_icon",
        "mouseenter .NB-feed-story-train": "mouseenter_sideoption_train",
        "mouseleave .NB-feed-story-train": "mouseleave_sideoption_train",
        "mouseenter .NB-feed-story-ask-ai": "mouseenter_sideoption_ask_ai",
        "mouseleave .NB-feed-story-ask-ai": "mouseleave_sideoption_ask_ai",
        "mouseenter .NB-feed-story-listen": "mouseenter_sideoption_listen",
        "mouseleave .NB-feed-story-listen": "mouseleave_sideoption_listen",
        "contextmenu .NB-feed-story-header": "show_manage_menu_rightclick",
        "mouseup .NB-story-content-wrapper": "mouseup_check_selection",
        "click .NB-feed-story-manage-icon": "show_manage_menu",
        "click .NB-feed-story-show-changes": "show_story_changes",
        "click .NB-feed-story-show-hidden-text": "toggle_hidden_text",
        "click .NB-feed-story-header-feed .NB-feedlist-manage-icon": "show_feed_manage_menu",
        "contextmenu .NB-feed-story-header-feed": "show_feed_manage_menu_rightclick",
        "mouseenter .NB-feed-story-header-feed .NB-feedlist-manage-icon": "mouseenter_feed_manage_icon",
        "mouseleave .NB-feed-story-header-feed .NB-feedlist-manage-icon": "mouseleave_feed_manage_icon",
        "click .NB-feed-story-header-title": "open_feed",
        "click .NB-feed-story-lead": "open_lead_image",
        "click .NB-has-lead .NB-feed-story-header-info": "open_cover_image",
        "click .NB-feed-story-tag": "save_classifier",
        "click .NB-feed-story-author": "save_classifier",
        "click .NB-feed-story-url": "save_url_classifier",
        "mousemove .NB-pill-view-classifier": "show_classifier_filter_tooltip",
        "mouseleave .NB-pill-view-classifier": "hide_classifier_filter_tooltip",
        "focus .NB-pill-view-classifier": "show_classifier_filter_tooltip",
        "blur .NB-pill-view-classifier": "hide_classifier_filter_tooltip",
        "click .NB-pill-view-classifier": "open_classifier_filter_from_pill",
        "click .NB-feed-story-ai-classifier": "open_trainer_from_ai_pill",
        "click .NB-feed-story-train": "open_story_trainer",
        "click .NB-feed-story-relevance": "press_relevance",
        "keydown .NB-feed-story-relevance": "read_button_keydown",
        "click .NB-feed-story-email": "open_email",
        "click .NB-sideoption-sharing": "click_sharing_service",
        "click .NB-feed-story-toggle-read": "toggle_story_read",
        "keydown .NB-sideoption, .NB-sideoption-listen-queue, .NB-pill-view-classifier, .NB-feed-story-lead": "control_keydown",
        "click .NB-feed-story-save": "toggle_starred",
        "click .NB-story-comments-label": "scroll_to_comments",
        "click .NB-story-content-expander": "expand_story",
        "click .NB-highlight-selection": "highlight_selected_text",
        "click .NB-unhighlight-selection": "unhighlight_selected_text",
        "click .NB-team-comment-selection": "comment_on_selected_text",
        "click .NB-train-selection": "train_selected_text",
        "click .NB-hide-text-selection": "train_selected_text",
        "click .NB-quote-selection": "quote_selected_text",
        "click .NB-send-selection": "send_selected_text",
        "click .NB-classifier-highlight-positive": "show_classifier_highlight_menu",
        "click .NB-classifier-highlight-negative": "show_classifier_highlight_menu",
        "click .NB-classifier-highlight-super-negative": "show_classifier_highlight_menu",
        "click .NB-search-highlight": "show_search_highlight_menu",
        "click .NB-search-site-selection": "search_selected_text_site",
        "click .NB-search-folder-selection": "search_selected_text_folder",
        "click .NB-feed-story-discover": "toggle_feed_story_discover_dialog",
        "click .NB-feed-story-ask-ai": "show_ask_ai_menu",
        "click .NB-feed-story-listen": "toggle_listen",
        "click .NB-sideoption-listen-queue": "toggle_listen_queue",
        "click .NB-listen-paragraph": "click_listen_paragraph",
        "click .NB-cluster-locked-upsell": "open_clustering_upgrade",
        "click .NB-clustering-detail-upgrade-pill": "open_clustering_upgrade",
        "mouseenter .NB-clustering-detail-info-icon": "show_clustering_tooltip",
        "mouseleave .NB-clustering-detail-info-icon": "hide_clustering_tooltip"
    },

    initialize: function () {
        _.bindAll(this, 'mouseleave', 'mouseenter', 'mouseup_check_selection', 'highlight_selected_text', 'unhighlight_selected_text', 'search_selected_text_site', 'search_selected_text_folder');
        this.model.bind('change', this.toggle_classes, this);
        this.model.bind('change:read_status', this.toggle_read_status, this);
        this.model.bind('change:selected', this.toggle_selected, this);
        this.model.bind('change:starred', this.render_starred, this);
        this.model.bind('change:intelligence', this.render_header, this);
        this.model.bind('change:team_reads', this.render_team_read_by, this);
        this.model.bind('change:highlighted_by', this.apply_starred_story_selections, this);
        // story_detail_view.js: only an account with relevance listens for presses (render_relevance_sideoptions).
        if (NEWSBLUR.relevance_press && NEWSBLUR.relevance_press.has_plan(NEWSBLUR.Globals)) {
            this.model.bind('change:relevance_vote change:relevance_voted_by', this.render_relevance_sideoptions, this);
        }
        this.model.bind('change:intelligence', this.toggle_intelligence, this);
        this.model.bind('change:shared', this.render_comments, this);
        this.model.bind('change:comments', this.render_comments, this);
        this.model.bind('change:story_content', this.render_story_content, this);
        this.model.bind('change:timeless', this.render_timeless_bar, this);
        this.model.bind('refresh:hidden_text', this.refresh_hidden_text, this);
        this.model.bind('change:images_loaded', function () {
            if (!this.save_view) return;
            this.resize_starred_tags();
            this.update_sideoptions_sticky_state();
        }, this);
        if (this.collection) {
            this.collection.bind('render:intelligence', this.render_intelligence, this);
        }

        // Listen for feed title changes to update story header in real time
        this.story_feed = NEWSBLUR.assets.get_feed(this.model.get('story_feed_id'));
        if (this.story_feed) {
            this.listenTo(this.story_feed, 'change:feed_title', this.update_feed_title);
        }

        // Binding directly instead of using event delegation. Need for speed.
        // this.$el.bind('mouseenter', this.mouseenter);
        // this.$el.bind('mouseleave', this.mouseleave);

        if (!this.options.feed_floater &&
            !this.options.text_view &&
            !this.options.inline_story_title) {
            this.model.story_view = this;
        } else if (this.options.inline_story_title) {
            this.model.story_view = this;
            this.model.inline_story_detail_view = this;
        }
        if (!this.options.feed_floater) {
            this.model.latest_story_detail_view = this;
        }
    },

    // =============
    // = Rendering =
    // =============

    render: function () {
        // story_detail_view.js animates newly presented content, never a selection of content already on screen.
        var animate_entrance = !this._motion_rendered || !this.el.isConnected || !this.el.getClientRects().length;
        this._motion_rendered = true;
        var params = this.get_render_params();
        params['story_header'] = this.story_header_template(params);
        if (!this.sideoptions_view) {
            this.sideoptions_view = new NEWSBLUR.Views.StorySideoptionsView({
                model: this.model,
                el: this.el
            });
            this.sideoptions_view.story_view = this;
            this.save_view = this.sideoptions_view.save_view;
            this.share_view = this.sideoptions_view.share_view;
        }

        params['story_save_view'] = this.save_view.render();
        params['story_share_view'] = this.share_editor_html();
        this.$el.html(this.template(params));
        this.$read_button = this.$('.NB-feed-story-toggle-read');
        // story_detail_view.js: Lets listen_follow_along.js find every rendered copy of a story.
        this.el.nb_story_detail_view = this;

        if (this.feed) {
            this.$el.toggleClass('NB-inverse', this.feed.is_light());
        }

        this.setup_classes();
        this.toggle_classes();
        this.toggle_read_status();
        this.toggle_intelligence();
        this.render_team_read_by();
        this.render_team_saved_by();
        this.render_team_story_area();
        this.generate_gradients();
        this.mark_lead_image();
        this.render_comments();
        this.render_cluster_stories();
        this.render_timeless_bar();
        this.attach_handlers();
        // story_detail_view.js: When a story is already selected before this view is constructed
        // (e.g., MobileStoryPager.open() from Grid layout), initialize dwell tracking unless this
        // view is a detached/prefetched neighbor (feed_floater).
        if (this.model.get('selected') && !this.options.feed_floater &&
            this.model.get('timeless') && NEWSBLUR.timeless_tracker) {
            NEWSBLUR.timeless_tracker.start_reading(this.model);
        }
        NEWSBLUR.motion.article_parts(this.el);
        // story_detail_view.js preserves appearance state without observing every unselected article forever.
        if (!this.model.get('selected')) NEWSBLUR.motion.pause_parts(this.el);
        if (animate_entrance && this._motion_entrance_frame == null) {
            this._motion_entrance_frame = requestAnimationFrame(_.bind(function () {
                this._motion_entrance_frame = null;
                if (this.el.isConnected) {
                    NEWSBLUR.motion.article(this.el);
                    if (!this.model.get('selected')) NEWSBLUR.motion.pause_parts(this.el);
                }
            }, this));
        }
        // if (!this.model.get('image_urls') || (this.model.get('image_urls') && this.model.get('image_urls').length == 0)) {
        // }

        return this;
    },

    setElement: function ($el) {
        Backbone.View.prototype.setElement.call(this, $el);
        if (this.save_view) this.save_view.setElement($el);
        if (this.share_view) this.share_view.setElement($el);
    },

    share_editor_html: function () {
        if (!this.share_view) return '';
        if (this.share_view.render_html) return this.share_view.render_html();
        var extracted = this.share_view.extract_quote_from_comments
            ? this.share_view.extract_quote_from_comments(this.model.get('shared_comments') || '')
            : { quote: '', comments: '' };
        return this.share_view.template ? this.share_view.template({
            story: this.model,
            quote: extracted.quote,
            comments_without_quote: extracted.comments
        }) : '';
    },

    refresh_sideoptions: function () {
        var $bar = this.$('.NB-feed-story-sideoptions');
        var $save = $bar.children('.NB-sideoption-save-wrapper');
        var $share = $bar.children('.NB-sideoption-share-wrapper');
        var params = this.sideoption_params();
        // appearance_popover.js: keep drafts and tag inputs when another button changes.
        params.story_save_view = params.show_sideoption_save && !$save.length ? this.save_view.render() : '';
        params.story_share_view = params.show_sideoption_share && !$share.length ? this.share_editor_html() : '';
        $bar.children('.NB-sideoption').not(this.$read_button).remove();
        $bar.append(this.sideoptions_template(params));
        if (!params.show_sideoption_save) {
            this.save_view.is_open = false;
            $save.remove();
        } else if ($save.length) {
            $save.insertAfter($bar.children('.NB-feed-story-save').toggleClass('NB-active', !!this.save_view.is_open));
        } else {
            this.render_starred_tags();
        }
        if (!params.show_sideoption_share) {
            this.share_view.is_open = false;
            $share.remove();
        } else if ($share.length) {
            $share.insertAfter($bar.children('.NB-feed-story-share').toggleClass('NB-active', !!this.share_view.is_open));
        }
    },

    render_starred_tags: function () {
        if (this.model.get('starred')) {
            this.save_view.toggle_feed_story_save_dialog();
        }
    },

    resize_starred_tags: function () {
        if (this.model.get('starred')) {
            this.save_view.reset_height({ immediate: true });
        }
    },

    attach_handlers: function () {
        this.mark_story_lede();
        this.watch_images_for_story_height();
        this.update_sideoptions_sticky_state();
        this.observe_sideoptions();
        this.observe_header_scroll();
        this.attach_syntax_highlighter_handler();
        this.attach_fitvid_handler();
        this.render_starred_tags();
        this.apply_starred_story_selections();
        this.watch_images_load();
        this.attach_custom_handler();
        this.attach_media_player_handler();
        this.attach_listen_handler();
    },

    // story_detail_view.js: keeps --sd-bar-h synchronized with the exact rendered feed bar height
    // so On scroll headers pull cleanly over the bar with zero sub-pixel sliver or gap (headers.css).
    update_feed_bar_height: function () {
        var strip = this.$('.NB-feed-story-header-feed-inner')[0];
        if (!strip || !this.el) return;
        var rect = strip.getBoundingClientRect();
        var height = rect.height || strip.offsetHeight || 0;
        if (height > 0) {
            this.el.style.setProperty('--sd-bar-h', height + 'px');
        }
    },

    // actions.css can resize the column without re-rendering. Its keyboard focus ring
    // also needs to clear the site strip, including any wrapped site name or date.
    observe_sideoptions: function () {
        if (this.sideoptions_observer) this.sideoptions_observer.disconnect();
        this.update_feed_bar_height();
        var sideoptions = this.$('.NB-feed-story-sideoptions')[0];
        var strip = this.$('.NB-feed-story-header-feed-inner')[0] || this.$('.NB-feed-story-header-feed')[0];
        if (!window.ResizeObserver || (!sideoptions && !strip)) return;
        this.sideoptions_observer = new ResizeObserver(_.bind(function () {
            this.update_feed_bar_height();
            if (!sideoptions) return;
            var is_scroll_bar = $('body').hasClass('NB-sd-bar-scroll');
            var active_height = strip ? strip.offsetHeight : 0;
            if (is_scroll_bar && !this.$el.hasClass('NB-header-scrolled')) {
                active_height = 0;
            }
            sideoptions.style.setProperty('--sd-strip-height', active_height + 'px');
            this.update_sideoptions_sticky_state();
        }, this));
        if (sideoptions) this.sideoptions_observer.observe(sideoptions, { box: 'border-box' });
        if (strip) this.sideoptions_observer.observe(strip, { box: 'border-box' });
    },

    // story_detail_view.js: watches when the story header scrolls above the scroll viewport so
    // On scroll sticky feed bars and Top-bar story titles reveal cleanly across Split, Full,
    // List, Grid, Magazine, Text, and Mobile Web (css/reader/story_detail/headers.css).
    find_scroll_container: function () {
        if ($('body').hasClass('NB-mobile-page-scroll')) return null;
        var node = this.el && this.el.parentElement;
        while (node && node !== document.body && node !== document.documentElement) {
            var style = window.getComputedStyle(node);
            if (style && /(auto|scroll)/.test(style.overflowY)) return node;
            node = node.parentElement;
        }
        return null;
    },

    observe_header_scroll: function () {
        if (this.header_scroll_observer) {
            this.header_scroll_observer.disconnect();
            this.header_scroll_observer = null;
        }
        if (this._header_scroll_frame != null) {
            cancelAnimationFrame(this._header_scroll_frame);
            this._header_scroll_frame = null;
        }
        if (!window.IntersectionObserver) return;
        if (!this.el || !this.el.isConnected) {
            this._header_scroll_frame = requestAnimationFrame(_.bind(function () {
                this._header_scroll_frame = null;
                if (this.el && this.el.isConnected) {
                    this.observe_header_scroll();
                }
            }, this));
            return;
        }
        var header = this.$('.NB-feed-story-header')[0];
        if (!header) return;
        var scroll_root = this.find_scroll_container();
        var top_inset = 0;
        if ($('body').hasClass('NB-mobile-page-scroll')) {
            var raw_inset = window.getComputedStyle(document.documentElement).getPropertyValue('--nb-mobile-page-bars-height');
            top_inset = parseFloat(raw_inset) || 96;
        }
        this.header_scroll_observer = new IntersectionObserver(_.bind(function (entries) {
            var entry = entries[entries.length - 1];
            if (!entry) return;
            var root_top = entry.rootBounds ? entry.rootBounds.top : top_inset;
            var scrolled = entry.boundingClientRect.height > 0 &&
                !entry.isIntersecting &&
                entry.boundingClientRect.bottom <= root_top + 2;
            if (this.$el.hasClass('NB-header-scrolled') !== scrolled) {
                this.$el.toggleClass('NB-header-scrolled', scrolled);
                var sideoptions = this.$('.NB-feed-story-sideoptions')[0];
                var strip = this.$('.NB-feed-story-header-feed-inner')[0];
                if (sideoptions && strip && $('body').hasClass('NB-sd-bar-scroll')) {
                    sideoptions.style.setProperty('--sd-strip-height', (scrolled ? strip.offsetHeight : 0) + 'px');
                }
            }
        }, this), {
            root: scroll_root,
            rootMargin: top_inset ? ('-' + Math.round(top_inset) + 'px 0px 0px 0px') : '0px',
            threshold: [0]
        });
        this.header_scroll_observer.observe(header);
    },

    attach_custom_handler: function () {
        // Use this to create your own story_content handler.
        // Add this to your Manage > Account > Custom CSS:
        // 
        // NEWSBLUR.Views.StoryDetailView.prototype.attach_custom_handler = () => { console.log(['Story selected', NEWSBLUR.reader.active_story.get('story_title'), NEWSBLUR.reader.active_story.get('story_content').length + " bytes"]); }
    },

    watch_images_load: function () {
        var pane_width;
        if (this.options.inline_story_title) {
            pane_width = this.$el.width();
        }
        if (!pane_width) {
            pane_width = NEWSBLUR.reader.$s.$story_pane.width()
        }
        if (!pane_width) {
            pane_width = NEWSBLUR.reader.$s.$story_titles.width();
        }
        pane_width = pane_width - (28 + 2); // 28px to compensate for both margins
        var has_tables = this.$("table").length;

        this.$el.imagesLoaded(_.bind(function () {
            var largest = 0;
            var $largest;
            // console.log(["Images loaded", this.model.get('story_title').substr(0, 30), this.$("img")]);
            this.$("img").each(function () {
                // story_detail_view.js: Skip briefing inline favicons and story thumbnails from image sizing
                if ($(this).hasClass('NB-briefing-inline-favicon')) return;
                if ($(this).hasClass('NB-briefing-story-thumbnail-image')) return;
                // console.log(["Largest?", this.width, this.naturalWidth, this.height, this.naturalHeight, largest, pane_width, this.src]);
                if (this.width > 60 && this.width > largest) {
                    largest = this.width;
                    $largest = $(this);
                }
                $(this)
                    .removeClass('NB-large-image')
                    .removeClass('NB-large-image-widen')
                    .removeClass('NB-medium-image')
                    .removeClass('NB-medium-image-widen')
                    .removeClass('NB-small-image')
                    .removeClass('NB-small-image-widen');
                var auto_widen = true;
                if (pane_width >= 900) {
                    auto_widen = false;
                }

                if (has_tables) {
                    // Can't even calculate widths because with tables, nothing fits
                    $(this).addClass('NB-table-image');
                }
                if (this.naturalWidth >= pane_width && this.naturalHeight >= 50) {
                    $(this).addClass('NB-large-image');
                    if (auto_widen) {
                        $(this).addClass('NB-large-image-widen');
                    }
                } else if (this.naturalWidth >= 100 && this.naturalHeight >= 50) {
                    $(this).addClass('NB-medium-image');
                    if (auto_widen) {
                        $(this).addClass('NB-medium-image-widen');
                    }
                } else {
                    $(this).addClass('NB-small-image');
                    if (auto_widen) {
                        $(this).addClass('NB-small-image-widen');
                    }
                }
            });
            if ($largest) {
                // console.log(["Largest!", $largest, this.model.get('story_title').substr(0, 30), this.model, $largest.attr('src')]);
                if (this.model.story_title_view) {
                    this.model.story_title_view.found_largest_image($largest.attr('src'));
                }
            }
        }, this));
    },

    render_header: function (model, value, options) {
        var params = this.get_render_params();
        this.$('> .NB-feed-story-header-feed:not(.NB-feed-story-footer-feed)').remove();
        this.$('.NB-feed-story-header').replaceWith($(this.story_header_template(params)));
        this.render_team_read_by();
        this.render_team_saved_by();
        this.render_team_story_area();
        this.render_timeless_bar();
        this.generate_gradients();
        this.mark_lead_image();
        this.observe_sideoptions();
        this.observe_header_scroll();
    },

    // story_detail_view.js: mount the Reading together team bar, bar lines, team note, and inline comment thread
    // (views/team_story_view.js) under the date / Read by line. Zero work for accounts on no team.
    render_team_story_area: function () {
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        if (!team && !this.team_story_view) return;
        if (this.team_story_view) {
            this.team_story_view.remove();
            this.team_story_view = null;
        }
        if (!team || !NEWSBLUR.Views.TeamStoryView) return;
        var is_team = NEWSBLUR.assets.is_team_site(this.model.get('story_feed_id'));
        var ts = this.model.get('team_story');
        if (!is_team && !(ts && (ts.assignee || ts.private_story))) return;
        this.team_story_view = new NEWSBLUR.Views.TeamStoryView({ model: this.model });
        this.team_story_view.render();
        var $after = this.$('.NB-feed-story-header-info .NB-team-read-by').first();
        if (!$after.length) $after = this.$('.NB-feed-story-header-info .NB-feed-story-starred-date').first();
        if (!$after.length) $after = this.$('.NB-feed-story-header-info .NB-feed-story-date-line').first();
        $after.after(this.team_story_view.$el);
    },

    // story_detail_view.js: a story saved for the team says who saved it where it says it is saved, "Saved for the team
    // by priya:" in place of "Saved:" (common/team_read_status.js saved_by_text). Only a team save carries
    // team_saved_by, so a person's own save, and every story of an account on no team, is left as it was without
    // asking the story's document anything.
    render_team_saved_by: function () {
        var team_saved_by = this.model.get('team_saved_by');
        if (!team_saved_by) return;
        var label = NEWSBLUR.team_read_status.saved_by_text(team_saved_by, NEWSBLUR.Globals.user_id, true);
        if (!label) return;
        this.$('.NB-feed-story-header-info .NB-feed-story-starred-date .NB-title').first().text(label + ' ');
    },

    // story_detail_view.js: on a team story, everyone on the team who has read it and when, first reader first
    // (common/team_read_status.js read_by_line), under the date line. A story marked unread again keeps it. A story
    // without team_reads, such as every story of an account on no team, gets nothing, and for an account on no team
    // the story's document is not even asked. A line drawn while the person was on a team goes once the view renders
    // without one, as when their seat ends while the story is open. Names are drawn as text.
    render_team_read_by: function () {
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        if (!team && !this.drew_team_read_by) return;
        this.$('.NB-team-read-by').remove();
        this.drew_team_read_by = false;
        if (!team) return;
        // story_detail_view.js: by the story's own site's read mode, as its row's pill (story_title_view.js).
        var feed_id = this.model.get('story_feed_id');
        var mode = (NEWSBLUR.assets.team_sites || {})[feed_id];
        var line = NEWSBLUR.team_read_status.read_by_line(this.model.get('team_reads'), team.members,
            NEWSBLUR.Globals.user_id, Math.floor(Date.now() / 1000), NEWSBLUR.assets.team_former_readers,
            mode, (NEWSBLUR.assets.team_site_receivers || {})[feed_id]);
        if (!line.length) return;

        var $line = $.make('div', { className: 'NB-team-read-by' }, [
            $.make('span', { className: 'NB-team-read-by-label' }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-' + (mode == 'receipts' ? 'receipts' : 'shared'), 'aria-hidden': 'true' }),
                gettext('Read by')
            ])
        ].concat(_.map(line, function (reader) {
            return $.make('span', { className: 'NB-team-read-by-person' + (reader.former ? ' NB-team-read-by-former' : '') }, _.compact([
                reader.member && NEWSBLUR.Views.Folder.make_face(reader.member, 'small'),
                $.make('span', { className: 'NB-team-read-by-who' }, NEWSBLUR.utils.interpolate_nodes(gettext('%(name)s, %(when)s'), {
                    name: $.make('span', { className: 'NB-team-read-by-name', dir: 'auto' }).text(reader.name)[0],
                    when: $.make('span', { className: 'NB-team-read-by-time' }).text(reader.when)[0]
                }))
            ]));
        })));
        var $after = this.$('.NB-feed-story-header-info .NB-feed-story-starred-date').first();
        if (!$after.length) $after = this.$('.NB-feed-story-header-info .NB-feed-story-date-line').first();
        $after.after($line);
        this.drew_team_read_by = true;
    },

    // story_detail_view.js: More and Less, two sideoptions after Train (common/relevance_press.js), for a story of
    // the reader's own lists, an account with the plan and show_sideoption_relevance on, as it is unless turned off
    // in Preferences. Anything else gets none, and an account without the plan isn't asked its preference. The
    // template reads them as obj.relevance_buttons, so a caller drawing it without them gets none.
    relevance_buttons: function () {
        var rules = NEWSBLUR.relevance_press;
        if (!rules || !rules.row_gets_arrows(NEWSBLUR.Globals, NEWSBLUR.reader, {}, this.model.get('story_hash'))) return [];
        if (NEWSBLUR.assets.preference('show_sideoption_relevance') === false) return [];
        return rules.buttons(this.model.get('relevance_vote') || 0,
            NEWSBLUR.assets.is_team_site(this.model.get('story_feed_id')), this.model.get('relevance_voted_by'),
            NEWSBLUR.Globals.username);
    },

    // story_detail_view.js: a press of this story from anywhere redraws More and Less in place, so the one pressed
    // with the keyboard keeps the focus.
    render_relevance_sideoptions: function () {
        _.each(this.relevance_buttons(), function (button) {
            this.$('.NB-feed-story-relevance-' + button.kind).toggleClass('NB-active', button.pressed).attr({
                'aria-pressed': button.pressed ? 'true' : 'false',
                'aria-label': button.tip,
                'data-tip': button.tip
            });
        }, this);
    },

    // story_detail_view.js: More or Less pressed in the open story (NEWSBLUR.reader.press_relevance).
    press_relevance: function (e) {
        e.preventDefault();
        e.stopPropagation();
        NEWSBLUR.utils.hide_tip();
        NEWSBLUR.reader.press_relevance(this.model.get('story_hash'), parseInt($(e.currentTarget).attr('data-value'), 10));
    },

    // story_detail_view.js: a site's name is decoded once and drawn as text, as story_header_template draws it
    // (common/text_utils.js).
    update_feed_title: function () {
        if (this.story_feed) {
            this.$('.NB-feed-story-header-title').text(NEWSBLUR.text_utils.decode_entities(this.story_feed.get('feed_title')));
        }
    },

    get_render_params: function () {
        this.feed = NEWSBLUR.assets.get_feed(this.model.get('story_feed_id'));
        this.classifiers = NEWSBLUR.assets.classifiers[this.model.get('story_feed_id')];
        var show_feed_title = NEWSBLUR.reader.flags.river_view ||
            NEWSBLUR.reader.flags.social_view ||
            this.options.show_feed_title;
        return _.extend(this.sideoption_params(), {
            feed: show_feed_title && this.feed,
            tag: _.first(this.model.get("story_tags")),
            // story_detail_view.js: what the header styles draw beyond title, date, author and tags
            // (css/reader/story_detail/headers.css): the site inside the header, in every view, the
            // other date forms, the reading time and the lead image.
            site_feed: this.feed,
            site_domain: this.site_domain(),
            site_color: this.feed && this.feed.get('favicon_color'),
            site_fade: this.feed && this.feed.get('favicon_fade'),
            site_border: this.feed && this.feed.get('favicon_border'),
            header_dates: this.model.header_dates(),
            reading_minutes: this.model.reading_minutes(),
            lead_image: this.initial_lead_image_url(),
            title: this.make_story_title(),
            authors_score: this.classifiers &&
                this.classifiers.authors[this.model.get('story_authors')],
            tags_score: this.classifiers && this.classifiers.tags,
            score_icon_html: this.score_icon_html,
            classifier_filter_button_html: this.classifier_filter_button_html,
            prompt_classifiers: this.model.get('prompt_classifiers') || [],
            url_match: this.get_url_match(),
            options: this.options,
            truncatable: this.is_truncatable(),
            inline_story_title: this.options.inline_story_title
        });
    },

    sideoption_params: function () {
        return {
            story: this.model,
            show_sideoption_email: NEWSBLUR.assets.preference("show_sideoption_email"),
            show_sideoption_train: NEWSBLUR.assets.preference("show_sideoption_train"),
            show_sideoption_save: NEWSBLUR.assets.preference("show_sideoption_save"),
            show_sideoption_share: NEWSBLUR.assets.preference("show_sideoption_share"),
            show_sideoption_related: NEWSBLUR.assets.preference("show_sideoption_related"),
            show_sideoption_ask_ai: NEWSBLUR.assets.preference("show_sideoption_ask_ai"),
            show_sideoption_listen: NEWSBLUR.assets.preference("show_sideoption_listen") !== false,
            relevance_buttons: this.relevance_buttons(),
            listen_is_preview: !NEWSBLUR.Globals.is_archive && !NEWSBLUR.Globals.is_pro,
            listen_preview_seconds: this.listen_preview_seconds(),
            listen_state: this.listen_state(),
            listen_queue_state: NEWSBLUR.app.media_player ? NEWSBLUR.app.media_player.listen_queue_state(this.model.get('story_hash')) : null,
            sharing_services: NEWSBLUR.assets.third_party_sharing_services,
        };
    },

    // story_detail_view.js: the site's address without its scheme or www, for the Terminal header.
    site_domain: function () {
        var link = this.feed && (this.feed.get('feed_link') || this.feed.get('feed_address')) || '';
        return link.replace(/^[a-z]+:\/\//i, '').replace(/^www\./i, '').split(/[\/?#]/)[0];
    },

    // story_detail_view.js: minimum original pixel dimensions required before a story image can
    // be promoted into a Story Detail hero header (Overlap, Cover, Card, Split Hero, Front, Longform).
    MIN_LEAD_IMAGE_WIDTH: 250,
    MIN_LEAD_IMAGE_HEIGHT: 120,

    // story_detail_view.js: allow only http(s) or single-slash root-relative URLs for header lead
    // image links and the in-app photo lightbox.
    safe_lead_image_url: function (url) {
        if (!url || typeof url !== 'string') return '';
        var trimmed = url.trim();
        if (/^https?:\/\//i.test(trimmed)) return trimmed;
        if (trimmed.charAt(0) === '/' && trimmed.charAt(1) !== '/') return trimmed;
        return '';
    },

    is_qualifying_lead_image: function (width, height) {
        return Number(width) >= this.MIN_LEAD_IMAGE_WIDTH &&
            Number(height) >= this.MIN_LEAD_IMAGE_HEIGHT;
    },

    css_lead_image_url: function (url) {
        return 'url("' + String(url || '').replace(/[\\"'() \r\n]/g, function (ch) {
            return '%' + ch.charCodeAt(0).toString(16).toUpperCase().padStart(2, '0');
        }) + '")';
    },

    // story_detail_view.js: return deduplicated safe hero candidates in API order, preserving the
    // raw URL alongside the resolved HTTPS URL so inline <img> elements still match.
    lead_image_candidates: function () {
        var candidates = [];
        var seen = {};
        var raw_urls = this.model && typeof this.model.get === 'function' ? this.model.get('image_urls') : null;
        if (Array.isArray(raw_urls) && raw_urls.length) {
            for (var i = 0; i < raw_urls.length; i++) {
                var raw = String(raw_urls[i] || '').trim();
                var resolved = this.safe_lead_image_url(
                    typeof this.model.image_url === 'function' ? this.model.image_url(i) : raw
                );
                if (!resolved || seen[resolved]) continue;
                seen[resolved] = true;
                candidates.push({ url: resolved, raw: raw });
            }
        } else if (this.model && typeof this.model.image_url === 'function') {
            var first = this.safe_lead_image_url(this.model.image_url(0));
            if (first) candidates.push({ url: first, raw: first });
        }
        return candidates;
    },

    initial_lead_image_url: function () {
        var candidates = this.lead_image_candidates();
        return candidates.length ? candidates[0].url : '';
    },

    find_inline_lead_image: function (candidate) {
        return this.$('.NB-feed-story-content img').filter(function () {
            var attr_src = this.getAttribute('src') || '';
            return attr_src === candidate.url ||
                this.src === candidate.url ||
                (candidate.raw && (attr_src === candidate.raw || this.src === candidate.raw));
        }).first();
    },

    // story_detail_view.js: validate candidate lead images against intrinsic pixel dimensions
    // (250x120 minimum) and load health. If candidate #0 is too small or fails, unmark its inline
    // copy so it stays visible in the story body, try the next qualifying image, or fall back to
    // the no-image header when no candidate qualifies.
    mark_lead_image: function () {
        this._lead_check_generation = (this._lead_check_generation || 0) + 1;
        var generation = this._lead_check_generation;
        if (this.lead_observer) {
            this.lead_observer.disconnect();
            this.lead_observer = null;
        }
        var $lead_imgs = this.$('.NB-feed-story-content img');
        if ($lead_imgs && $lead_imgs.off) {
            $lead_imgs.off('load.lead error.lead').removeClass('NB-feed-story-lead-copy');
        }
        this._lead_image_url = '';
        this._lead_image_alt = '';

        var header = this.$('.NB-feed-story-header')[0];
        var $links = this.$('.NB-feed-story-lead');
        var candidates = this.lead_image_candidates();
        if (!header) return;
        if (!candidates.length) {
            header.classList.remove('NB-has-lead');
            header.style.removeProperty('--sd-lead');
            return;
        }

        var self = this;
        var clear_lead = function () {
            if (generation !== self._lead_check_generation) return;
            self._lead_image_url = '';
            self._lead_image_alt = '';
            self.$('.NB-feed-story-content img.NB-feed-story-lead-copy').removeClass('NB-feed-story-lead-copy');
            header.classList.remove('NB-has-lead');
            header.style.removeProperty('--sd-lead');
            $links.removeAttr('href').attr('aria-label', gettext('Open lead image'));
        };

        var apply_lead = function (candidate, $inline) {
            if (generation !== self._lead_check_generation) return;
            self.$('.NB-feed-story-content img.NB-feed-story-lead-copy').removeClass('NB-feed-story-lead-copy');
            self._lead_image_url = candidate.url;
            self._lead_image_alt = '';
            if ($inline && $inline.length) {
                $inline.addClass('NB-feed-story-lead-copy');
                self._lead_image_alt = String($inline.attr('alt') || '').trim();
            }
            header.classList.add('NB-has-lead');
            header.style.setProperty('--sd-lead', self.css_lead_image_url(candidate.url));
            $links.attr('href', candidate.url)
                .attr('aria-label', self._lead_image_alt || gettext('Open lead image'));
        };

        var reject_and_advance = function ($inline, next_index) {
            if (generation !== self._lead_check_generation) return;
            if ($inline && $inline.length) {
                $inline.removeClass('NB-feed-story-lead-copy');
            }
            clear_lead();
            try_candidate(next_index);
        };

        var try_candidate = function (index) {
            if (generation !== self._lead_check_generation) return;
            if (index >= candidates.length) {
                clear_lead();
                return;
            }
            var candidate = candidates[index];
            var $inline = self.find_inline_lead_image(candidate);

            // headers.css uses a background, which doesn't report load errors or dimensions. Reuse
            // the article's image when possible, otherwise probe with an Image object (deferred via
            // IntersectionObserver for candidate #0 so non-hero layouts don't fetch unused URLs).
            if ($inline.length && !$inline.is('[srcset], [loading="lazy"]')) {
                var img = $inline[0];
                if (img.complete) {
                    if (self.is_qualifying_lead_image(img.naturalWidth, img.naturalHeight)) {
                        apply_lead(candidate, $inline);
                    } else {
                        reject_and_advance($inline, index + 1);
                    }
                    return;
                }
                if (index === 0) {
                    apply_lead(candidate, $inline);
                }
                $inline.off('load.lead error.lead')
                    .one('load.lead', function () {
                        if (generation !== self._lead_check_generation) return;
                        $inline.off('error.lead');
                        if (self.is_qualifying_lead_image(img.naturalWidth, img.naturalHeight)) {
                            apply_lead(candidate, $inline);
                        } else {
                            reject_and_advance($inline, index + 1);
                        }
                    })
                    .one('error.lead', function () {
                        if (generation !== self._lead_check_generation) return;
                        $inline.off('load.lead');
                        reject_and_advance($inline, index + 1);
                    });
                return;
            }

            if (index === 0) {
                apply_lead(candidate, $inline);
            }
            var probe_candidate = function () {
                if (generation !== self._lead_check_generation) return;
                var image = new Image();
                image.onload = function () {
                    if (generation !== self._lead_check_generation) return;
                    if (self.is_qualifying_lead_image(image.naturalWidth, image.naturalHeight)) {
                        apply_lead(candidate, $inline);
                    } else {
                        reject_and_advance($inline, index + 1);
                    }
                };
                image.onerror = function () {
                    if (generation !== self._lead_check_generation) return;
                    reject_and_advance($inline, index + 1);
                };
                image.src = candidate.url;
            };

            if (index === 0 && typeof window !== 'undefined' && window.IntersectionObserver && $links.length) {
                self.lead_observer = new IntersectionObserver(function (entries, observer) {
                    if (!entries.some(function (entry) { return entry.isIntersecting; })) return;
                    observer.disconnect();
                    if (self.lead_observer === observer) self.lead_observer = null;
                    probe_candidate();
                });
                $links.each(function (i, link) { self.lead_observer.observe(link); });
            } else {
                probe_candidate();
            }
        };

        try_candidate(0);
    },

    // story.css enlarges the first paragraph with text, skipping empty and image-only paragraphs.
    mark_story_lede: function () {
        var content = this.$('.NB-feed-story-content')[0];
        if (!content) return;
        // story_detail_view.js: newsletter tables also hold the article. Skip hidden preheaders
        // and standalone navigation links without discarding prose in the same cell.
        var skip = 'h1,h2,h3,h4,h5,h6,script,style,pre,svg,figure,figcaption,nav,aside,button,' +
            '[hidden],[aria-hidden=true],.preheader,.pre-header,#preheader';
        var prose = /[^\s\u200b-\u200d\u2060|·•]/;
        var is_prose = function (node) {
            if (!prose.test(node.data) || node.parentElement.closest(skip)) return false;
            for (var el = node.parentElement; el !== content; el = el.parentElement) {
                var style = el.style;
                if (style.display == 'none' || style.visibility == 'hidden' || style.opacity == '0' ||
                    (style.maxHeight == '0px' && style.overflow == 'hidden')) return false;
            }
            var link = node.parentElement.closest('td a, th a');
            if (!link) return true;
            // story_detail_view.js: visible prose after a link will select its whole paragraph.
            if (link.closest('p')) return false;
            var next = link.nextSibling;
            return next && next.nodeType == Node.TEXT_NODE && prose.test(next.data);
        };
        var walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT);
        var first = walker.nextNode();
        while (first && !is_prose(first)) first = walker.nextNode();
        if (!first || first.parentElement.closest('.NB-feed-story-lede')) return;

        var paragraph = first.parentElement.closest('p');
        if (paragraph) {
            paragraph.classList.add('NB-feed-story-lede');
            return;
        }

        // story_detail_view.js: feeds using line breaks instead of paragraphs need a wrapper
        // around the first run of text and links. Leave breaks, images and embeds in place.
        var inline = function (node) {
            return node.nodeType === Node.TEXT_NODE || (node.nodeType === Node.ELEMENT_NODE &&
                node.matches('a,b,em,i,span,strong,small,mark,abbr,cite,code,sub,sup,u') &&
                !node.querySelector('br,img,iframe,video,audio,object,embed'));
        };
        while (first.parentElement !== content && inline(first.parentElement)) first = first.parentElement;
        var lede = document.createElement('span');
        lede.className = 'NB-feed-story-lede';
        first.before(lede);
        while (lede.nextSibling && inline(lede.nextSibling)) lede.appendChild(lede.nextSibling);
    },

    // story_detail_view.js: a Header layout that draws the lead image hides the story's own copy of it
    // (css/reader/story_detail/headers.css), so clicking or activating the header's image opens a
    // lightweight in-app photo lightbox; modifier/middle clicks on the link open natively.
    open_lead_image: function (e) {
        var header = this.$('.NB-feed-story-header')[0];
        if (header && !header.classList.contains('NB-has-lead')) return;
        var lead = this.safe_lead_image_url(this._lead_image_url || this.model.image_url(0));
        if (!lead) return;
        if (e && (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.which === 2 || e.button === 1)) {
            if ($(e.target).closest('a.NB-feed-story-lead').length) {
                e.stopPropagation();
            }
            return;
        }
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        this.open_lead_image_lightbox(lead, this._lead_image_alt || '');
    },

    // story_detail_view.js: open a single accessible photo lightbox overlay for lead images,
    // dismissing on Escape, backdrop click, or the close button and restoring focus on close.
    open_lead_image_lightbox: function (lead, alt_text) {
        lead = this.safe_lead_image_url(lead);
        if (!lead) return;
        if (NEWSBLUR.Views.StoryDetailView._close_lead_lightbox) {
            NEWSBLUR.Views.StoryDetailView._close_lead_lightbox(true);
        }

        var previous_focus = document.activeElement;
        var clean_alt = String(alt_text || '').trim();
        var reduce_motion = Boolean(
            (NEWSBLUR.assets && NEWSBLUR.assets.preference && (
                NEWSBLUR.assets.preference('reduce_motion') ||
                NEWSBLUR.assets.preference('animations') === false
            )) ||
            (typeof window !== 'undefined' && window.matchMedia &&
                window.matchMedia('(prefers-reduced-motion: reduce)').matches)
        );

        var overlay = document.createElement('div');
        overlay.className = 'NB-lead-lightbox' + (clean_alt ? ' NB-lead-lightbox-has-caption' : '');
        overlay.setAttribute('role', 'dialog');
        overlay.setAttribute('aria-modal', 'true');
        overlay.setAttribute('aria-label', gettext('Photo preview'));

        var controls = document.createElement('div');
        controls.className = 'NB-lead-lightbox-controls';

        var open_link = document.createElement('a');
        open_link.className = 'NB-lead-lightbox-action NB-lead-lightbox-open-link';
        open_link.setAttribute('href', lead);
        open_link.setAttribute('target', '_blank');
        open_link.setAttribute('rel', 'noopener noreferrer');
        open_link.textContent = gettext('Open image');

        var close_btn = document.createElement('button');
        close_btn.className = 'NB-lead-lightbox-action NB-lead-lightbox-close';
        close_btn.setAttribute('type', 'button');
        close_btn.setAttribute('aria-label', gettext('Close'));
        close_btn.textContent = '\u00d7';

        controls.appendChild(open_link);
        controls.appendChild(close_btn);
        overlay.appendChild(controls);

        var image = document.createElement('img');
        image.className = 'NB-lead-lightbox-image';
        image.setAttribute('src', lead);
        image.setAttribute('alt', clean_alt);
        overlay.appendChild(image);

        if (clean_alt) {
            var caption = document.createElement('div');
            caption.className = 'NB-lead-lightbox-caption';
            caption.textContent = clean_alt;
            overlay.appendChild(caption);
        }

        document.body.appendChild(overlay);
        if (typeof close_btn.focus === 'function') {
            close_btn.focus({ preventScroll: true });
        }

        var closed = false;
        var removed = false;
        var remove_timer = null;

        function on_transition_end(e) {
            if (e.target === overlay) finish_remove();
        }

        function finish_remove() {
            if (removed) return;
            removed = true;
            if (remove_timer !== null) {
                clearTimeout(remove_timer);
                remove_timer = null;
            }
            overlay.removeEventListener('transitionend', on_transition_end);
            if (typeof overlay.remove === 'function') {
                overlay.remove();
            } else if (overlay.parentNode) {
                overlay.parentNode.removeChild(overlay);
            }
            if (NEWSBLUR.Views.StoryDetailView._close_lead_lightbox === close) {
                NEWSBLUR.Views.StoryDetailView._close_lead_lightbox = null;
            }
        }

        function handle_keydown(e) {
            // story_detail_view.js: mirror image_motion.js so modifier keys still update jquery.hotkeys.js
            // while non-modifier reader shortcuts stay blocked behind the modal dialog.
            var code = e.keyCode || e.which;
            if (e.key === 'Shift' || e.key === 'Control' || e.key === 'Alt' || e.key === 'Meta' ||
                code === 16 || code === 17 || code === 18 || code === 91 || code === 93 || code === 224) {
                return;
            }
            if (typeof e.stopImmediatePropagation === 'function') e.stopImmediatePropagation();
            if (e.key === 'Escape' || e.key === 'Esc' || code === 27) {
                if (typeof e.preventDefault === 'function') e.preventDefault();
                close();
            } else if (e.key === 'Tab' || code === 9) {
                if (e.shiftKey && document.activeElement === open_link) {
                    if (typeof e.preventDefault === 'function') e.preventDefault();
                    close_btn.focus();
                } else if (!e.shiftKey && document.activeElement === close_btn) {
                    if (typeof e.preventDefault === 'function') e.preventDefault();
                    open_link.focus();
                } else if (document.activeElement !== open_link && document.activeElement !== close_btn) {
                    if (typeof e.preventDefault === 'function') e.preventDefault();
                    close_btn.focus();
                }
            }
        }

        function handle_keypress(e) {
            if (typeof e.stopImmediatePropagation === 'function') e.stopImmediatePropagation();
        }

        function close(immediate) {
            if (!closed) {
                closed = true;
                document.removeEventListener('keydown', handle_keydown, true);
                document.removeEventListener('keypress', handle_keypress, true);
                if (previous_focus && previous_focus.isConnected && typeof previous_focus.focus === 'function') {
                    previous_focus.focus({ preventScroll: true });
                }
            }
            if (immediate || reduce_motion || typeof setTimeout !== 'function') {
                finish_remove();
            } else if (!removed && remove_timer === null) {
                overlay.setAttribute('aria-hidden', 'true');
                overlay.classList.remove('NB-lead-lightbox-open');
                overlay.addEventListener('transitionend', on_transition_end);
                remove_timer = setTimeout(finish_remove, 180);
            }
        }

        overlay.addEventListener('click', function (e) {
            if (e.target === overlay) close();
        });
        close_btn.addEventListener('click', function (e) {
            if (typeof e.preventDefault === 'function') e.preventDefault();
            if (typeof e.stopPropagation === 'function') e.stopPropagation();
            close();
        });
        document.addEventListener('keydown', handle_keydown, true);
        document.addEventListener('keypress', handle_keypress, true);
        NEWSBLUR.Views.StoryDetailView._close_lead_lightbox = close;

        if (reduce_motion || typeof requestAnimationFrame !== 'function') {
            overlay.classList.add('NB-lead-lightbox-open');
        } else {
            requestAnimationFrame(function () {
                if (!closed) overlay.classList.add('NB-lead-lightbox-open');
            });
        }
    },

    // story_detail_view.js: in Cover the image is the header's whole ground, so a click anywhere on it
    // that is not the title, the site, the author, a tag, or a URL/AI classifier pill opens the image.
    open_cover_image: function (e) {
        if (!$('body').hasClass('NB-sd-header-cover')) return;
        if ($(e.target).closest('a, button, .NB-feed-story-author, .NB-feed-story-tag, .NB-feed-story-url, .NB-feed-story-ai-classifier, .NB-feed-story-header-title, .NB-feed-story-manage-icon, .NB-feed-story-sentiment, .NB-feed-story-show-changes, .NB-feed-story-show-hidden-text').length) return;
        this.open_lead_image(e);
    },

    get_url_match: function () {
        if (!this.classifiers) return null;

        var permalink = this.model.get('story_permalink') || '';
        var url_match = null;
        var max_display_length = 80;

        // Check exact URL matches
        _.each(this.classifiers.urls, function (classifier_score, classifier_url) {
            if (url_match) return;
            var index = permalink.toLowerCase().indexOf(classifier_url.toLowerCase());
            if (index !== -1) {
                var matched = permalink.substr(index, classifier_url.length);
                url_match = this.format_url_match(permalink, index, matched.length, classifier_score, classifier_url, false, max_display_length);
            }
        }, this);

        // Check regex URL matches (PRO only)
        if (!url_match && NEWSBLUR.Globals.is_pro && this.classifiers.url_regex) {
            _.each(this.classifiers.url_regex, function (classifier_score, pattern) {
                if (url_match) return;
                try {
                    var regex = new RegExp(pattern, 'i');
                    var match = permalink.match(regex);
                    if (match) {
                        var index = match.index;
                        var matched = match[0];
                        url_match = this.format_url_match(permalink, index, matched.length, classifier_score, pattern, true, max_display_length);
                    }
                } catch (e) {
                    // Invalid regex, skip
                }
            }, this);
        }

        return url_match;
    },

    format_url_match: function (permalink, index, matched_length, score, pattern, is_regex, max_display_length) {
        var matched = permalink.substr(index, matched_length);
        var before = permalink.substr(0, index);
        var after = permalink.substr(index + matched_length);

        // Calculate how much space we have for before/after
        var available_for_context = max_display_length - matched.length;
        var before_max = Math.floor(available_for_context / 2);
        var after_max = available_for_context - before_max;

        // Truncate if needed
        if (before.length > before_max) {
            before = '…' + before.substr(before.length - before_max + 1);
        }
        if (after.length > after_max) {
            after = after.substr(0, after_max - 1) + '…';
        }

        return {
            score: score,
            pattern: pattern,
            is_regex: is_regex,
            before: before,
            matched: matched,
            after: after
        };
    },

    // story_detail_view.js: dir="auto" on feed titles, story titles, dates, authors, tags and the
    // story content lets each take the direction of its own text, so an English story reads
    // correctly in an Arabic interface and vice versa (see media/css/reader/reader_rtl.css).
    story_header_template: _.template('\
        <div class="NB-feed-story-header-feed <% if (feed) { %>NB-feed-bar-river<% } else { %>NB-feed-bar-single<% } %>" style="<% if (site_color) { %>--sd-site: #<%- site_color %>;<% } %><% if (site_fade) { %>--sd-site-fade: #<%- site_fade %>;<% } %><% if (site_border) { %>--sd-site-border: #<%- site_border %>;<% } %>">\
            <div class="NB-feed-story-header-feed-inner">\
                <% if (site_feed) { %>\
                    <div class="NB-feed-story-feed">\
                        <div class="NB-feedlist-manage-icon" role="button"></div>\
                        <span class="NB-feed-story-feed-site">\
                            <%= $.favicon_html(site_feed) %>\
                            <span class="NB-feed-story-header-title" dir="auto"><%- NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(site_feed.get("feed_title")) : site_feed.get("feed_title") %></span>\
                        </span>\
                        <span class="NB-feed-story-bar-title" dir="auto"><%= story.get("story_title") %></span>\
                        <span class="NB-feed-story-feed-date" dir="auto">\
                            <span class="NB-feed-story-feed-date-long"><%- story.formatted_long_date() %></span>\
                            <span class="NB-feed-story-feed-date-short"><%- header_dates.short_date %></span>\
                            <span class="NB-feed-story-feed-date-sortable" dir="ltr"><%- header_dates.sortable %></span>\
                        </span>\
                    </div>\
                <% } %>\
            </div>\
        </div>\
        <div class="NB-feed-story-header <% if (lead_image) { %>NB-has-lead<% } %>" style="<% if (site_color) { %>--sd-site: #<%- site_color %>;<% } %><% if (lead_image) { %>--sd-lead: url(&quot;<%- lead_image.replace(/["() ]/g, escape) %>&quot;);<% } %>">\
            <div class="NB-feed-story-header-info">\
                <% if (lead_image) { %>\
                    <a class="NB-feed-story-lead NB-feed-story-lead-inside" href="<%- lead_image %>" target="_blank" rel="noopener noreferrer" aria-label="<%- gettext("Open lead image") %>"></a>\
                <% } %>\
                <div class="NB-feed-story-preface">\
                    <% if (site_feed) { %>\
                        <div class="NB-feed-story-site">\
                            <span class="NB-feed-story-site-mark">\
                                <%= $.favicon_html(site_feed) %>\
                                <span class="NB-feed-story-site-name NB-feed-story-header-title" dir="auto"><%- NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(site_feed.get("feed_title")) : site_feed.get("feed_title") %></span>\
                            </span>\
                            <span class="NB-feed-story-site-ago" dir="auto"><%- header_dates.relative %></span>\
                        </div>\
                    <% } %>\
                    <% if (tag || site_feed) { %>\
                        <div class="NB-feed-story-kicker <% if (!tag) { %>NB-kicker-is-site<% } %>" dir="auto"><% if (!tag && site_feed) { %><%= $.favicon_html(site_feed) %><% } %><span class="NB-feed-story-kicker-text"><%- tag || (NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(site_feed.get("feed_title")) : site_feed.get("feed_title")) %></span></div>\
                    <% } %>\
                    <div class="NB-feed-story-leaf" dir="auto">\
                        <span class="NB-feed-story-leaf-month"><%- header_dates.month %></span>\
                        <span class="NB-feed-story-leaf-day"><%- header_dates.day %></span>\
                        <span class="NB-feed-story-leaf-weekday"><%- header_dates.weekday %></span>\
                    </div>\
                    <div class="NB-feed-story-dossier">\
                        <% if (site_feed) { %>\
                            <div class="NB-feed-story-dossier-cell NB-feed-story-dossier-source">\
                                <span class="NB-feed-story-dossier-key"><%- gettext("Source") %></span>\
                                <span class="NB-feed-story-dossier-val">\
                                    <%= $.favicon_html(site_feed) %>\
                                    <span class="NB-feed-story-dossier-source-name NB-feed-story-header-title" dir="auto"><%- NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(site_feed.get("feed_title")) : site_feed.get("feed_title") %></span>\
                                </span>\
                            </div>\
                        <% } %>\
                        <% if (story.story_authors()) { %>\
                            <div class="NB-feed-story-dossier-cell NB-feed-story-dossier-author">\
                                <span class="NB-feed-story-dossier-key"><%- gettext("Author") %></span>\
                                <span class="NB-feed-story-dossier-val" dir="auto"><%= story.story_authors() %></span>\
                            </div>\
                        <% } %>\
                        <div class="NB-feed-story-dossier-cell NB-feed-story-dossier-date">\
                            <span class="NB-feed-story-dossier-key"><%- gettext("Date") %></span>\
                            <span class="NB-feed-story-dossier-val" dir="auto"><%- header_dates.short_date %></span>\
                        </div>\
                        <div class="NB-feed-story-dossier-cell NB-feed-story-dossier-length">\
                            <span class="NB-feed-story-dossier-key"><%- gettext("Length") %></span>\
                            <span class="NB-feed-story-dossier-val"><%- interpolate(ngettext("%(count)s min read", "%(count)s min read", reading_minutes), { count: reading_minutes }, true) %></span>\
                        </div>\
                    </div>\
                </div>\
                <div class="NB-feed-story-title-container">\
                    <div class="NB-feed-story-sentiment"></div>\
                    <div class="NB-feed-story-manage-icon"></div>\
                    <a class="NB-feed-story-title" dir="auto" href="<%- story.get("story_permalink") %>"><%= title %></a>\
                </div>\
                <div class="NB-feed-story-date-line">\
                    <% if (story.get("has_modifications")) { %>\
                        <div class="NB-feed-story-show-changes">\
                            <span class="NB-feed-story-show-changes-text">\
                                <%- story.get("showing_diff") ? gettext("Hide story changes") : gettext("Show story changes") %>\
                            </span>\
                            <span class="NB-middot">&middot;</span>\
                        </div>\
                    <% } %>\
                    <% if (options.text_view ? story.get("original_text_has_hidden_text") : story.get("has_hidden_text")) { %>\
                        <div class="NB-feed-story-show-hidden-text">\
                            <span class="NB-feed-story-show-hidden-text-text">\
                                <%- (options.text_view ? story.get("showing_hidden_original_text") : story.get("showing_hidden_text")) ? gettext("Hide text again") : gettext("Show hidden text") %>\
                            </span>\
                            <span class="NB-middot">&middot;</span>\
                        </div>\
                    <% } %>\
                    <% if (site_feed) { %>\
                        <div class="NB-feed-story-site-inline">\
                            <%= $.favicon_html(site_feed) %>\
                            <span class="NB-feed-story-site-name NB-feed-story-header-title" dir="auto"><%- NEWSBLUR.text_utils ? NEWSBLUR.text_utils.decode_entities(site_feed.get("feed_title")) : site_feed.get("feed_title") %></span>\
                            <span class="NB-feed-story-site-domain" dir="ltr"><%- site_domain %></span>\
                        </div>\
                    <% } %>\
                    <div class="NB-feed-story-date" dir="auto">\
                        <span class="NB-feed-story-date-long"><%= story.formatted_long_date() %></span>\
                        <span class="NB-feed-story-date-short"><%- header_dates.short_date %></span>\
                        <span class="NB-feed-story-date-ago"><%- header_dates.relative %></span>\
                        <span class="NB-feed-story-date-sortable"><%- header_dates.sortable %></span>\
                        <span class="NB-feed-story-date-time"><%- header_dates.time %></span>\
                    </div>\
                    <% if (story.story_authors()) { %>\
                        <div class="NB-feed-story-author-wrapper">\
                            <span class="NB-middot">&middot;</span>\
                            <span dir="auto" class="NB-feed-story-author <% if (authors_score) { %>NB-score-<%= authors_score %><% } %>">\
                                <%= story.story_authors() %><% if (authors_score) { %><%= score_icon_html(authors_score) %><% } %>\
                                <%= classifier_filter_button_html("author", story.story_authors()) %>\
                            </span>\
                        </div>\
                    <% } %>\
                    <div class="NB-feed-story-readtime">\
                        <%- interpolate(ngettext("%(count)s min read", "%(count)s min read", reading_minutes), { count: reading_minutes }, true) %>\
                    </div>\
                    <% if (!story.get("timeless") && story.get("story_tags", []).length) { %>\
                        <div class="NB-feed-story-tags">\
                            <span class="NB-middot">&middot;</span>\
                            <% _.each(story.get("story_tags"), function(tag) { %>\
                                <div dir="auto" class="NB-feed-story-tag <% if (tags_score && tags_score[tag]) { %>NB-score-<%= tags_score[tag] %><% } %>">\
                                    <%= tag %><% if (tags_score && tags_score[tag]) { %><%= score_icon_html(tags_score[tag]) %><% } %>\
                                    <%= classifier_filter_button_html("tag", tag) %>\
                                </div>\
                            <% }) %>\
                        </div>\
                    <% } %>\
                    <% if (url_match && url_match.score) { %>\
                        <div class="NB-feed-story-url-match">\
                            <span class="NB-feed-story-url NB-score-<%= url_match.score %>">\
                                <span class="NB-feed-story-url-content"><span class="NB-feed-story-url-label"><%- gettext("URL:") %> </span><span class="NB-feed-story-url-before"><%= url_match.before %></span><span class="NB-feed-story-url-matched"><%= url_match.matched %></span><span class="NB-feed-story-url-after"><%= url_match.after %></span></span>\
                                <%= classifier_filter_button_html("url", story.get("story_permalink")) %>\
                            </span>\
                        </div>\
                    <% } %>\
                    <% if (prompt_classifiers && prompt_classifiers.length) { %>\
                        <div class="NB-feed-story-ai-classifiers">\
                            <span class="NB-middot">&middot;</span>\
                            <% _.each(prompt_classifiers, function(pc) { %>\
                                <div class="NB-feed-story-ai-classifier NB-score-<%= pc.score %>" data-prompt-type="<%= pc.include_images ? \'image\' : \'content\' %>">\
                                    <span class="NB-feed-story-ai-classifier-label"><%- pc.include_images ? gettext("Image Classifier") : gettext("Content Classifier") %></span>: <%= pc.prompt %>\
                                </div>\
                            <% }) %>\
                        </div>\
                    <% } %>\
                </div>\
                <% if (story.get("starred_date")) { %>\
                    <div class="NB-feed-story-starred-date">\
                        <span class="NB-icon"></span>\
                        <span class="NB-title"><%- gettext("Saved:") %> </span>\
                        <span class="NB-date" dir="auto"><%= story.get("starred_date") %></span>\
                    </div >\
                <% } %>\
            </div>\
            <% if (lead_image) { %>\
                <a class="NB-feed-story-lead NB-feed-story-lead-below" href="<%- lead_image %>" target="_blank" rel="noopener noreferrer" aria-label="<%- gettext("Open lead image") %>"></a>\
            <% } %>\
        </div>\
    '),

    template: function (params) {
        params.sideoptions = this.sideoptions_template(params);
        return this.story_template(params);
    },

    story_template: _.template('\
        <%= story_header %>\
        <div class="NB-feed-story-shares-container"></div>\
        <div class="NB-story-content-container">\
            <div class="NB-story-content-wrapper <% if (truncatable) { %>NB-story-content-truncatable<% } %>">\
                <div class="NB-story-content-positioning-wrapper">\
                    <div dir="auto" class="NB-feed-story-content <% if (feed && feed.get("is_newsletter")) { %>NB-newsletter<% } %>">\
                        <% if (!options.skip_content) { %>\
                            <%= story.story_content() %>\
                        <% } %>\
                    </div>\
                </div>\
                <div class="NB-story-content-expander" role="button">\
                    <div class="NB-story-content-expander-inner">\
                        <div class="NB-story-cutoff"></div>\
                        <div class="NB-story-content-expander-text"><%- gettext("Read the whole story") %></div>\
                        <div class="NB-story-content-expander-pages"></div>\
                    </div>\
                </div>\
                <div class="NB-story-content-discover-wrapper"></div>\
                <div class="NB-story-content-cluster-wrapper"></div>\
            </div>\
            <div class="NB-feed-story-comments-container"></div>\
            <div class="NB-feed-story-sideoptions-container">\
                <div class="NB-feed-story-sideoptions">\
                    <% if (NEWSBLUR.Globals.is_authenticated && story.has_persisted_hash()) { %>\
                        <button type="button" class="NB-sideoption NB-feed-story-toggle-read">\
                            <span class="NB-sideoption-title"></span>\
                            <span class="NB-sideoption-icon" aria-hidden="true"></span>\
                        </button>\
                    <% } %>\
                    <%= sideoptions %>\
                </div>\
            </div>\
        </div>\
        <% if (inline_story_title) { %>\
            <div class="NB-feed-story-header-feed NB-feed-story-footer-feed" style="<% if (site_color) { %>--sd-site: #<%- site_color %>;<% } %>">\
            </div>\
        <% } %>\
    '),

    sideoptions_template: _.template('\
                    <% if (show_sideoption_email) { %>\
                        <div class="NB-sideoption NB-feed-story-email" role="button" tabindex="0">\
                            <div class="NB-sideoption-title"><%- gettext("Email") %></div>\
                            <div class="NB-sideoption-icon NB-sideoption-icon-email">&nbsp;</div>\
                        </div>\
                    <% } %>\
                    <% _.each(sharing_services, function(label, key) { %>\
                        <% if (NEWSBLUR.Preferences["story_share_"+key]) { %>\
                            <div class="NB-sideoption NB-sideoption-sharing NB-sideoption-sharing-<%= key %>" data-service-name="<%= key %>" role="button" tabindex="0">\
                                <div class="NB-sideoption-title"><%= label %></div>\
                                <div class="NB-sideoption-icon NB-sideoption-icon-<%= key %>">&nbsp;</div>\
                            </div>\
                        <% } %>\
                    <% }) %>\
                    <% if (show_sideoption_train) { %>\
                        <div class="NB-sideoption NB-feed-story-train" role="button" tabindex="0">\
                            <div class="NB-sideoption-title"><%- gettext("Train") %></div>\
                            <div class="NB-sideoption-icon NB-sideoption-icon-train">&nbsp;</div>\
                            <div class="NB-sideoption-writerules">\
                                <div class="NB-sideoption-thirdparty NB-sideoption-thirdparty-writerules" data-action="write-rules" role="button">\
                                </div>\
                            </div>\
                        </div>\
                    <% } %>\
                    <% _.each(obj.relevance_buttons, function (button) { %>\
                        <button type="button" class="NB-sideoption NB-feed-story-relevance NB-feed-story-relevance-<%= button.kind %> <% if (button.pressed) { %>NB-active<% } %>" data-value="<%= button.value %>" aria-pressed="<%= button.pressed %>" aria-label="<%- button.tip %>" data-tip="<%- button.tip %>">\
                            <span class="NB-sideoption-title"><%- button.short_title %></span>\
                            <span class="NB-sideoption-icon" aria-hidden="true"><span class="NB-relevance-icon NB-relevance-icon-<%= button.kind %>"></span></span>\
                        </button>\
                    <% }) %>\
                    <% if (show_sideoption_save) { %>\
                        <div class="NB-sideoption NB-feed-story-save" role="button" tabindex="0">\
                            <div class="NB-sideoption-title"><%- story.get("starred") ? gettext("Saved") : gettext("Save") %></div>\
                            <div class="NB-sideoption-icon">&nbsp;</div>\
                        </div>\
                        <%= story_save_view %>\
                        <% } %>\
                    <% if (show_sideoption_share) { %>\
                        <div class="NB-sideoption NB-feed-story-share" role="button" tabindex="0">\
                            <div class="NB-sideoption-title"><%- story.get("shared") ? gettext("Shared") : gettext("Share") %></div>\
                            <div class="NB-sideoption-icon">&nbsp;</div>\
                        </div>\
                        <%= story_share_view %>\
                    <% } %>\
                    <% if (show_sideoption_related) { %>\
                        <div class="NB-sideoption NB-feed-story-discover" role="button" tabindex="0">\
                            <div class="NB-sideoption-title"><%- gettext("Related") %></div>\
                            <div class="NB-sideoption-icon">&nbsp;</div>\
                        </div>\
                    <% } %>\
                    <% if (show_sideoption_ask_ai) { %>\
                        <div class="NB-sideoption NB-feed-story-ask-ai" role="button" tabindex="0">\
                            <div class="NB-sideoption-title"><%- gettext("Ask AI") %></div>\
                            <div class="NB-sideoption-icon NB-sideoption-icon-ask-ai">&nbsp;</div>\
                        </div>\
                    <% } %>\
                    <% if (show_sideoption_listen) { %>\
                        <div class="NB-sideoption NB-feed-story-listen <% if (listen_state) { %>NB-listen-current<% } %> <% if (listen_state == "playing") { %>NB-listen-playing<% } %> <% if (listen_queue_state == "can_queue") { %>NB-listen-can-queue<% } %> <% if (listen_queue_state == "queued") { %>NB-listen-queued<% } %>" data-story-hash="<%- story.get("story_hash") %>" role="button" tabindex="0">\
                            <div class="NB-sideoption-title"><%- listen_state == "playing" ? gettext("Pause") : gettext("Listen") %></div>\
                            <div class="NB-sideoption-icon NB-sideoption-icon-listen">&nbsp;</div>\
                            <div class="NB-sideoption-listen-queue" role="button" tabindex="0" title="<%- listen_queue_state == "queued" ? gettext("Queued. Click to remove from Up Next") : gettext("Add to Up Next") %>"></div>\
                            <% if (listen_is_preview) { %>\
                                <div class="NB-sideoption-listen-preview-pill"><%- interpolate(gettext("%(seconds)ss preview"), { seconds: listen_preview_seconds }, true) %></div>\
                            <% } %>\
                        </div>\
                    <% } %>\
    '),

    generate_gradients: function () {
        var color = this.feed && this.feed.get('favicon_color');
        if (!/^[0-9a-f]{6}$/i.test(color)) return;
        var fade = this.feed && this.feed.get('favicon_fade');
        var border = this.feed && this.feed.get('favicon_border');

        // headers.css uses black or white for rich site-color bars. Both colors
        // give equal contrast at a relative luminance of 0.179.
        var rgb = color.match(/../g).map(function (channel) {
            var value = parseInt(channel, 16) / 255;
            return value <= 0.04045 ? value / 12.92 : Math.pow((value + 0.055) / 1.055, 2.4);
        });
        var luminance = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
        var $bars = this.$('.NB-feed-story-header-feed');
        $bars.each(function () {
            this.style.setProperty('--sd-site', '#' + color);
            if (/^[0-9a-f]{6}$/i.test(fade)) {
                this.style.setProperty('--sd-site-fade', '#' + fade);
            }
            if (/^[0-9a-f]{6}$/i.test(border)) {
                this.style.setProperty('--sd-site-border', '#' + border);
            }
        });
        $bars.toggleClass('NB-light-strip', luminance > 0.179);
    },

    is_truncatable: function () {
        return NEWSBLUR.assets.preference("truncate_story") == 'all' ||
            (NEWSBLUR.assets.preference("truncate_story") == 'social' &&
                NEWSBLUR.reader.flags['social_view']);
    },

    score_icon_html: function (score) {
        if (score >= 1) {
            return '<img src="/media/embed/icons/nouns/thumbs-up.svg" class="NB-score-icon NB-score-icon-like" />';
        } else if (score <= -2) {
            return '<span class="NB-score-icon-double"><img src="/media/embed/icons/nouns/thumbs-down.svg" class="NB-score-icon NB-score-icon-super-dislike NB-score-icon-super-dislike-back" /><img src="/media/embed/icons/nouns/thumbs-down.svg" class="NB-score-icon NB-score-icon-super-dislike" /></span>';
        } else if (score <= -1) {
            return '<img src="/media/embed/icons/nouns/thumbs-down.svg" class="NB-score-icon NB-score-icon-dislike" />';
        }
        return '';
    },

    make_story_title: function (story) {
        story = story || this.model;
        var title = story.get('story_title');
        if (story.get('timeless')) {
            title = _.escape(title || '');
        }
        var classifiers = NEWSBLUR.assets.classifiers[story.get('story_feed_id')];
        var feed_titles = classifiers && classifiers.titles || [];
        var self = this;

        _.each(feed_titles, function (score, title_classifier) {
            var pos = NEWSBLUR.title_classifier_utils.find_match_position(title, title_classifier);
            if (pos != -1) {
                var icon = self.score_icon_html(score);
                title = title.substr(0, pos) + '<span class="NB-score-' + score + '">' + title.substr(pos, title_classifier.length) + icon + '</span>' + title.substr(pos + title_classifier.length);
            }
        });

        return title;
    },

    render_comments: function () {
        var $original_comments = this.$('.NB-feed-story-comments-container').first();
        if (!$original_comments.length) {
            $original_comments = this.$('.NB-feed-story-comments').first();
        }
        var $original_shares = this.$('.NB-feed-story-shares-container').first();
        if (!$original_shares.length) {
            $original_shares = this.$('.NB-feed-story-shares').first();
        }

        if (this.model.get("comment_count") || this.model.get("share_count")) {
            var comments_view = new NEWSBLUR.Views.StoryCommentsView({ model: this.model });
            this.comments_view = comments_view.render();
            var $comments = this.comments_view.el;
            $original_comments.html($comments);
            var $shares = $('.NB-story-comments-shares-teaser-wrapper', $comments);
            $original_shares.replaceWith($shares);
        } else if ($original_comments.length) {
            $original_comments.replaceWith($.make('div', { className: 'NB-feed-story-comments-container' }));
            $original_shares.replaceWith($.make('div', { className: 'NB-feed-story-shares-container' }));
        }
    },

    render_cluster_stories: function () {
        if (!this.model.has_cluster()) return;

        var cluster_stories = this.model.get('cluster_stories');
        var $wrapper = this.$('.NB-story-content-cluster-wrapper');

        // Cluster metadata (title, feed_title, read_status, images) is already
        // included in the story payload from the feed/page response — no extra
        // request needed.
        var $section = this.build_cluster_section(cluster_stories);
        $wrapper.html($section);
    },

    build_cluster_section: function (stories) {
        // Clean up previous cluster title views
        if (this._cluster_title_views) {
            _.each(this._cluster_title_views, function (view) {
                view.remove();
            });
        }
        this._cluster_title_views = [];

        var $container = $('<div class="NB-story-cluster-detail"></div>');
        var is_archive = NEWSBLUR.Globals.is_archive;
        // story_detail_view.js: Sort siblings newest-first so the detail
        // cluster matches the order shown in the compact story-title cluster
        // sources list (which also sorts by -story_timestamp).
        stories = _.sortBy(stories, function (cs) {
            return -parseInt(cs.story_timestamp, 10);
        });
        var visible_stories = is_archive ? stories : stories.slice(0, 1);
        var hidden_count = stories.length - visible_stories.length;

        var header_children = [
            $.make('span', { className: 'NB-story-cluster-detail-title' },
                interpolate(ngettext("Also published by %(value_1)s site", "Also published by %(value_1)s sites", stories.length), {value_1: stories.length}, true))
        ];
        if (!is_archive) {
            header_children.push($.make('span', { className: 'NB-clustering-detail-info' }, [
                $.make('span', { className: 'NB-clustering-detail-info-icon', title: '' }, '\u24D8'),
                $.make('span', { className: 'NB-clustering-detail-info-tooltip' }, [
                    gettext('These clusters were found because other subscribers share these feeds.'),
                    $.make('br'),
                    $.make('br'),
                    gettext('Upgrade to Premium Archive to scan all your feeds for duplicates so you never miss a cluster.')
                ])
            ]));
            if (hidden_count === 0) {
                header_children.push($.make('a', {
                    href: '#',
                    className: 'NB-clustering-detail-upgrade-pill NB-archive-badge'
                }, gettext('Premium Archive')));
            }
        }
        var $header = $.make('div', { className: 'NB-story-cluster-detail-header' }, header_children);
        $container.append($header);

        var self = this;
        var parent_read = this.model.get('read_status');
        var mark_children_read = NEWSBLUR.Globals.is_archive && NEWSBLUR.assets.preference('cluster_mark_read');
        var collection = NEWSBLUR.assets.stories;

        _.each(visible_stories, function (story_data) {
            // Apply read status from parent if preference is set
            if (parent_read && mark_children_read && !story_data.read_status) {
                story_data.read_status = 1;
            }

            // Use existing model from collection or create a new one
            var story_model = collection.get_by_story_hash(story_data.story_hash);
            if (!story_model) {
                story_model = new NEWSBLUR.Models.Story(story_data);
            } else if (parent_read && mark_children_read && !story_model.get('read_status')) {
                story_model.set('read_status', 1);
            }

            var story_view = new NEWSBLUR.Views.StoryTitleView({
                model: story_model,
                collection: collection,
                override_layout: 'split',
                is_list: true,
                is_cluster_detail: true
            });
            story_view.render();
            story_view.$el.addClass('NB-story-cluster-detail-item');
            story_view.$el.attr('data-motion-key', 'cluster:' + story_data.story_hash);
            self._cluster_title_views.push(story_view);
            $container.append(story_view.$el);
        });

        if (!is_archive && hidden_count > 0) {
            var $upsell = $.make('div', { className: 'NB-cluster-locked-upsell' }, [
                $.make('span', { className: 'NB-cluster-locked-text' },
                    interpolate(ngettext("+ %(value_1)s more site", "+ %(value_1)s more sites", hidden_count), {value_1: hidden_count}, true)),
                $.make('a', {
                    href: '#',
                    className: 'NB-clustering-detail-upgrade-pill NB-archive-badge'
                }, gettext('Premium Archive'))
            ]);
            $container.append($upsell);
        }

        return $container;
    },

    open_clustering_upgrade: function (e) {
        e.preventDefault();
        e.stopPropagation();
        NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'clustering' });
    },

    show_clustering_tooltip: function (e) {
        var $icon = $(e.currentTarget);
        var $tooltip = $icon.siblings('.NB-clustering-detail-info-tooltip');
        var rect = $icon[0].getBoundingClientRect();
        // story_detail_view.js: inline_end_alignment_css opens the tooltip toward the screen's middle in LTR and RTL.
        $tooltip.css(_.extend({
            top: rect.top - $tooltip.outerHeight() - 8
        }, NEWSBLUR.utils.inline_end_alignment_css(rect, 4))).show();
    },

    hide_clustering_tooltip: function (e) {
        this.$('.NB-clustering-detail-info-tooltip').hide();
    },

    render_story_content: function () {
        this.$(".NB-feed-story-show-changes-text").text(this.model.get('showing_diff') ? gettext("Hide story changes") : gettext("Show story changes"));
        this.$(".NB-feed-story-content").html(this.model.story_content());
        this.mark_lead_image();

        this.attach_handlers();
    },

    destroy: function () {
        // console.log(["destroy story detail", this.model.get('story_title')]);
        if (this._motion_entrance_frame != null) cancelAnimationFrame(this._motion_entrance_frame);
        this._motion_entrance_frame = null;
        if (this._header_scroll_frame != null) cancelAnimationFrame(this._header_scroll_frame);
        this._header_scroll_frame = null;
        if (this.sideoptions_observer) this.sideoptions_observer.disconnect();
        if (this.header_scroll_observer) this.header_scroll_observer.disconnect();
        this._lead_check_generation = (this._lead_check_generation || 0) + 1;
        if (this.lead_observer) {
            this.lead_observer.disconnect();
            this.lead_observer = null;
        }
        NEWSBLUR.motion.unwatch_parts(this.el);
        if (this._cluster_title_views) {
            _.each(this._cluster_title_views, function (view) { view.remove(); });
            this._cluster_title_views = null;
        }
        clearTimeout(this.truncate_delay_function);
        this.images_to_load = null;
        if (this.el.nb_story_detail_view === this) this.el.nb_story_detail_view = null;
        this.$('.NB-feed-story-listen').tipsy('hide');
        this.model.unbind(null, null, this);
        if (this.collection) this.collection.unbind(null, null, this);
        if (this.save_view && this.save_view.stopListening) this.save_view.stopListening();
        if (this.share_view && this.share_view.stopListening) this.share_view.stopListening();
        if (this.comments_view) this.comments_view.destroy();
        if (this.team_story_view) {
            this.team_story_view.remove();
            this.team_story_view = null;
        }
        if (this.model.story_view === this) delete this.model.story_view;
        if (this.model.inline_story_detail_view === this) delete this.model.inline_story_detail_view;
        if (this.model.latest_story_detail_view === this) delete this.model.latest_story_detail_view;
        if (this.model.story_save_view === this.save_view) delete this.model.story_save_view;
        if (this.model.story_share_view === this.share_view) delete this.model.story_share_view;
        this.remove();
    },

    stop_timeless_bar_event: function (e) {
        e.stopPropagation();
    },

    render_timeless_bar: function () {
        var $existing = this.$('.NB-timeless-story-bar');
        if ($existing && $existing.remove) $existing.remove();
        var tl = this.model.get('timeless');
        this.$el.toggleClass('NB-feed-story-timeless', !!tl);
        if (!tl) return;

        var profile = (NEWSBLUR.assets.timeless_meta && NEWSBLUR.assets.timeless_meta.profile) || {};
        var boosted_lower = _.map((profile.boosted_themes || []).concat(profile.custom_interests || []), function (s) { return String(s).toLowerCase(); });
        var muted_lower = _.map(profile.muted_themes || [], function (s) { return String(s).toLowerCase(); });
        var vote = parseInt(tl.vote || this.model.get('recommendation_feedback') || 0, 10);

        // story_detail_view.js: Full-width seam band (compass + summary + right-aligned facts)
        // with compact thumbs More/Less feedback controls and classifier topic pills.
        var facts = [];
        var theme_label = (tl.theme && NEWSBLUR.reader && NEWSBLUR.reader._timeless_theme_name)
            ? (NEWSBLUR.reader._timeless_theme_name(tl.theme) || tl.theme_name)
            : tl.theme_name;
        if (theme_label) facts.push(theme_label);
        if (tl.reading_minutes) {
            facts.push(interpolate(ngettext('%(count)s min read', '%(count)s min read', tl.reading_minutes), {
                count: tl.reading_minutes
            }, true));
        }
        if (tl.saves_count) {
            facts.push(interpolate(ngettext('%(count)s save', '%(count)s saves', tl.saves_count), {
                count: Inflector.commas(tl.saves_count)
            }, true));
        }

        var seen_topics = {};
        var topic_labels = [];
        _.each((tl.subtopics || []).concat(tl.style_tags || []), function (raw) {
            if (!raw) return;
            var label = String(raw).trim();
            var key = label.toLowerCase();
            if (!label || seen_topics[key] || topic_labels.length >= 5) return;
            seen_topics[key] = true;
            topic_labels.push(label);
        });

        var feedback_cls = 'NB-timeless-feedback';
        if (vote === 1) feedback_cls += ' NB-feedback-more';
        else if (vote === -1) feedback_cls += ' NB-feedback-less';

        var $top = (tl.hook || facts.length) ? $.make('div', { className: 'NB-timeless-seam-top' }, [
            tl.hook ? $.make('div', { className: 'NB-timeless-seam-desc' }, [
                $.make('span', { className: 'NB-timeless-ico NB-timeless-ico-compass', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-timeless-story-hook', dir: 'auto' }).text(String(tl.hook))
            ]) : null,
            facts.length ? $.make('div', { className: 'NB-timeless-story-facts' }).text(facts.join(' · ')) : null
        ]) : null;

        var $controls = $.make('div', { className: 'NB-timeless-story-controls' }, [
            NEWSBLUR.Globals.is_authenticated ? $.make('div', {
                className: feedback_cls,
                role: 'group',
                'aria-label': gettext('Train Timeless Reads')
            }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-timeless-feedback-vote' + (vote === 1 ? ' NB-active' : ''),
                    'data-value': '1',
                    'aria-pressed': vote === 1 ? 'true' : 'false'
                }, [
                    $.make('span', { className: 'NB-timeless-ico NB-timeless-ico-up', 'aria-hidden': 'true' }),
                    $.make('span', {}, gettext('More like this'))
                ]),
                $.make('button', {
                    type: 'button',
                    className: 'NB-timeless-feedback-vote' + (vote === -1 ? ' NB-active' : ''),
                    'data-value': '-1',
                    'aria-pressed': vote === -1 ? 'true' : 'false'
                }, [
                    $.make('span', { className: 'NB-timeless-ico NB-timeless-ico-down', 'aria-hidden': 'true' }),
                    $.make('span', {}, gettext('Less like this'))
                ])
            ]) : null,
            topic_labels.length ? $.make('div', { className: 'NB-timeless-story-topics' },
                _.map(topic_labels, function (label) {
                    var lower = label.toLowerCase();
                    var is_boosted = _.contains(boosted_lower, lower);
                    var is_muted = _.contains(muted_lower, lower);
                    var state = is_boosted ? 'up' : (is_muted ? 'down' : 'neutral');
                    var cls = 'NB-timeless-story-topic' + (is_boosted ? ' NB-boosted' : '') + (is_muted ? ' NB-muted' : '');
                    var ico_cls = 'NB-timeless-ico NB-timeless-topic-ico ' + (is_muted ? 'NB-timeless-ico-down' : 'NB-timeless-ico-up');
                    var tooltip = is_boosted
                        ? gettext('Boosted — click to mute this topic')
                        : (is_muted ? gettext('Muted — click to clear') : gettext('Click to boost this topic'));
                    return $.make('button', {
                        type: 'button',
                        className: cls,
                        'data-label': label,
                        'data-state': state,
                        'aria-pressed': state === 'neutral' ? 'false' : 'true',
                        title: tooltip
                    }, [
                        $.make('span', { dir: 'auto' }).text(label),
                        $.make('span', { className: ico_cls, 'aria-hidden': 'true' })
                    ]);
                })
            ) : null
        ]);

        var $bar = $.make('div', { className: 'NB-timeless-story-bar' }, [$top, $controls]);
        var $header = this.$('.NB-feed-story-header');
        if ($header.length) {
            $header.after($bar);
        } else {
            this.$('.NB-feed-story-header-info').append($bar);
        }
    },

    save_timeless_feedback: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var $btn = $(e.currentTarget);
        var clicked = parseInt($btn.attr('data-value'), 10);
        var tl = _.clone(this.model.get('timeless') || {});
        var current = parseInt(tl.vote || 0, 10);
        var next = (current === clicked) ? 0 : clicked;

        // Optimistic update so thumbs toggle feels instant before the network round-trip finishes
        tl.vote = next;
        this.model.set({ timeless: tl, recommendation_feedback: next });
        NEWSBLUR.assets.save_timeless_feedback(this.model.get('story_hash'), next);
    },

    toggle_timeless_story_topic: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var label = $(e.currentTarget).attr('data-label');
        if (!label) return;
        if (!NEWSBLUR.Globals.is_archive) {
            NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'archive' });
            return;
        }
        var self = this;
        var profile = _.clone((NEWSBLUR.assets.timeless_meta && NEWSBLUR.assets.timeless_meta.profile) || {});
        var lower = String(label).toLowerCase();
        var boosted_themes = _.clone(profile.boosted_themes || []);
        var muted_themes = _.clone(profile.muted_themes || []);
        var custom_interests = _.clone(profile.custom_interests || []);
        var is_boosted = _.any(boosted_themes.concat(custom_interests), function (s) { return String(s).toLowerCase() === lower; });
        var is_muted = _.any(muted_themes, function (s) { return String(s).toLowerCase() === lower; });

        var strip_ci = function (arr) {
            return _.reject(arr, function (s) { return String(s).toLowerCase() === lower; });
        };

        // Cycle: neutral -> boost -> mute -> clear (optimistic update for instant click feel)
        var params;
        if (is_boosted) {
            params = { label: label, mode: 'mute', action: 'toggle' };
            boosted_themes = strip_ci(boosted_themes);
            custom_interests = strip_ci(custom_interests);
            muted_themes = strip_ci(muted_themes).concat([label]);
        } else if (is_muted) {
            params = { label: label, mode: 'mute', action: 'remove' };
            muted_themes = strip_ci(muted_themes);
        } else {
            params = { label: label, mode: 'boost', action: 'toggle' };
            muted_themes = strip_ci(muted_themes);
            boosted_themes = strip_ci(boosted_themes).concat([label]);
        }

        var apply_profile = function (next_profile) {
            NEWSBLUR.assets.timeless_meta = _.extend({}, NEWSBLUR.assets.timeless_meta, { profile: next_profile });
            self.render_timeless_bar();
            if (NEWSBLUR.assets.stories) {
                NEWSBLUR.assets.stories.each(function (story) {
                    if (story !== self.model && story.get('timeless') && story.story_view && story.story_view.render_timeless_bar) {
                        story.story_view.render_timeless_bar();
                    }
                });
            }
            if (NEWSBLUR.app.story_titles && NEWSBLUR.app.story_titles.timeless_filter_view) {
                NEWSBLUR.app.story_titles.timeless_filter_view.render();
            }
            if (NEWSBLUR.app.story_list && NEWSBLUR.app.story_list.timeless_filter_view) {
                NEWSBLUR.app.story_list.timeless_filter_view.render();
            }
        };

        apply_profile(_.extend({}, profile, {
            boosted_themes: boosted_themes,
            muted_themes: muted_themes,
            custom_interests: custom_interests
        }));

        var seq = (NEWSBLUR.assets._timeless_topic_seq || 0) + 1;
        NEWSBLUR.assets._timeless_topic_seq = seq;
        NEWSBLUR.assets.update_timeless_interests(params, function (data) {
            if (seq !== NEWSBLUR.assets._timeless_topic_seq) return;
            if (data && data.profile) {
                apply_profile(data.profile);
            }
        });
    },

    render_intelligence: function (options) {
        options = options || {};
        var score = this.model.score();
        var unread_view = NEWSBLUR.reader.get_unread_view_score();

        if (score >= unread_view) {
            this.$el.removeClass('NB-hidden');
            this.model.set('visible', true);
        } else {
            this.$el.addClass('NB-hidden');
            this.model.set('visible', false);
        }

        // Refresh classifiers reference and reapply highlights when classifiers change
        this.classifiers = NEWSBLUR.assets.classifiers[this.model.get('story_feed_id')];
        this.apply_starred_story_selections(true);
    },

    // ============
    // = Bindings =
    // ============

    toggle_classes: function () {
        var changes = this.model.changedAttributes();
        var onlySelected = changes && _.all(_.keys(changes), function (change) {
            return _.contains(['selected', 'read', 'intelligence', 'visible'], change);
        });

        if (onlySelected) return;

        if (this.model.changedAttributes()) {
            // NEWSBLUR.log(["Story changed", this.model.changedAttributes(), this.model.previousAttributes()]);
        }

        this.setup_classes();
    },

    setup_classes: function () {
        var story = this.model;
        var unread_view = NEWSBLUR.reader.get_unread_view_score();

        this.$el.toggleClass('NB-river-story', NEWSBLUR.reader.flags.river_view ||
            NEWSBLUR.reader.flags.social_view);
        this.$el.toggleClass('NB-story-starred', !!story.get('starred'));
        this.$el.toggleClass('NB-story-shared', !!story.get('shared'));
        this.toggle_intelligence();
        this.render_intelligence();

        if (NEWSBLUR.assets.preference('show_tooltips')) {
            this.$('.NB-story-sentiment').tipsy({
                delayIn: 375,
                gravity: 's'
            });
            this.$('.NB-feed-story-show-changes').tipsy({
                delayIn: 375
            });
        }
    },

    toggle_read_status: function () {
        var read = !!this.model.get('read_status');
        this.$el.toggleClass('read', read);
        if (this.$read_button) {
            this.$read_button.toggleClass('NB-mark-unread', read).find('.NB-sideoption-title')
                .text(read ? gettext('Mark as unread') : gettext('Mark as read'));
        }

        if (read && NEWSBLUR.Globals.is_archive && NEWSBLUR.assets.preference('cluster_mark_read')) {
            if (this._cluster_title_views) {
                _.each(this._cluster_title_views, function (view) {
                    if (!view.model.get('read_status')) {
                        view.model.set('read_status', 1);
                    }
                });
            }
        }
    },

    toggle_intelligence: function () {
        var score = this.model.score();
        this.$el.removeClass('NB-story-negative NB-story-neutral NB-story-positive')
            .addClass('NB-story-' + this.model.score_name(score));
    },

    toggle_selected: function (model, selected, options) {
        options = options || {};
        this.$el.toggleClass('NB-selected', !!this.model.get('selected'));
        if (this.model.get('timeless') && NEWSBLUR.timeless_tracker) {
            if (selected) {
                NEWSBLUR.timeless_tracker.start_reading(this.model);
            } else if (NEWSBLUR.timeless_tracker.current &&
                NEWSBLUR.timeless_tracker.current.story_hash === this.model.get('story_hash')) {
                NEWSBLUR.timeless_tracker.flush();
            }
        }
        // story_detail_view.js observes individual actions and async social/cluster sections without moving their bars.
        if (selected) NEWSBLUR.motion.article_parts(this.el, { animate: this._motion_entrance_frame != null });
        else NEWSBLUR.motion.pause_parts(this.el);
        _.defer(_.bind(this.update_sideoptions_sticky_state, this));
        NEWSBLUR.app.taskbar_info.hide_stories_error();

        if (selected && options.scroll_to_comments) {
            NEWSBLUR.app.story_list.scroll_to_selected_story(model, {
                scroll_offset: -50,
                scroll_to_comments: true
            });
        } else if (NEWSBLUR.assets.preference('feed_view_single_story')) {
            NEWSBLUR.app.story_list.scroll_to_selected_story(model, {
                'scroll_to_top': true
            });
        } else if (selected &&
            !options.selected_by_scrolling &&
            (NEWSBLUR.reader.story_view == 'feed' ||
                (NEWSBLUR.reader.story_view == 'page' &&
                    NEWSBLUR.reader.flags['page_view_showing_feed_view']))) {
            // NEWSBLUR.app.story_list.show_stories_preference_in_feed_view();
            NEWSBLUR.app.story_list.scroll_to_selected_story(model, options);
        }

        if (NEWSBLUR.reader.flags['feed_view_showing_story_view'] ||
            NEWSBLUR.reader.flags['temporary_story_view']) {
            NEWSBLUR.reader.switch_to_correct_view();
        }
    },

    // ============
    // = Expander =
    // ============

    truncate_story_height: function () {
        if (this._truncated) return;
        if (!this.is_truncatable()) return;

        if (NEWSBLUR.assets.preference('feed_view_single_story')) return;

        // console.log(["Checking truncate", this.$el, this.images_to_load, this.truncate_delay / 1000 + " sec delay"]);
        var $expander = this.$(".NB-story-content-expander");
        var $expander_cutoff = this.$(".NB-story-cutoff");
        var $wrapper = this.$(".NB-story-content-wrapper");
        var $content = this.$(".NB-feed-story-content");
        var max_height = parseInt($wrapper.css('maxHeight'), 10) || this.STORY_CONTENT_MAX_HEIGHT;
        var content_height = $content.outerHeight(true);

        if (content_height > max_height &&
            content_height < max_height + this.FUDGE_CONTENT_HEIGHT_OVERAGE) {
            // console.log(["Height over but within fudge", this.model.get('story_title').substr(0, 30), content_height, max_height]);
            $wrapper.addClass('NB-story-content-wrapper-height-fudged');
        } else if (content_height > max_height) {
            $expander.css('display', 'block');
            $expander_cutoff.css('display', 'block');
            $wrapper.removeClass('NB-story-content-wrapper-height-fudged');
            $wrapper.addClass('NB-story-content-wrapper-height-truncated');
            var pages = Math.round(content_height / max_height, true);
            var dots = _.map(_.range(pages), function () { return '&middot;'; }).join(' ');

            // console.log(["Height over, truncating...", this.model.get('story_title').substr(0, 30), content_height, max_height, pages]);
            this.$(".NB-story-content-expander-pages").html(dots);
            this._truncated = true;
        } else {
            // console.log(["Height under.", this.model.get('story_title').substr(0, 30), content_height, max_height]);
        }

        if (this.images_to_load > 0) {
            this.truncate_delay *= 1 + Math.random();
            clearTimeout(this.truncate_delay_function);
            this.truncate_delay_function = _.delay(_.bind(this.truncate_story_height, this), this.truncate_delay);
        }
    },

    watch_images_for_story_height: function () {
        var is_truncatable = this.is_truncatable();

        // console.log(['truncatable', is_truncatable, this.images_to_load]);
        if (!is_truncatable) return;

        this.truncate_delay = 100;
        this.images_to_load = this.$('img').length;
        if (is_truncatable) this.truncate_story_height();
        this.$('img').on('load', _.bind(function () {
            this.images_to_load -= 1;
            if (is_truncatable) this.truncate_story_height();
            if (this.images_to_load <= 0) {
                this.model.set('images_loaded', true);
            } else {
                this.model.set('images_loaded', false);
            }
            this.update_sideoptions_sticky_state();
        }, this));
    },

    update_sideoptions_sticky_state: function () {
        var container = this.$(".NB-story-content-container")[0];
        if (!container) return;

        var $sideoptions = this.$(".NB-feed-story-sideoptions");
        if (!$sideoptions.length || !NEWSBLUR.reader ||
            !NEWSBLUR.reader.$s ||
            NEWSBLUR.reader.flags.narrow_content ||
            NEWSBLUR.assets.preference('story_button_placement') != 'right') {
            this.$el.removeClass('NB-story-sideoptions-sticky');
            container.style.removeProperty('--nb-story-sideoptions-height');
            return;
        }

        var sticky_preference = NEWSBLUR.assets.preference('sticky_story_sideoptions');
        var sticky = sticky_preference !== false && sticky_preference !== 'false';

        // Clear any explicit height left over from the non-sticky share/save
        // resize path; otherwise an old inline height keeps the story area tall
        // after switching to sticky mode.
        var $story_content = this.$(".NB-feed-story-content,.NB-story-content");
        if (sticky && $story_content.data('original_height')) {
            $story_content.css({ 'height': '', 'min-height': '' });
            $story_content.removeData('original_height');
        }

        // Let reader.css keep its minimum while measuring. Clearing it first can
        // briefly shorten the list and move a reader who has scrolled to the end.
        this.$el.toggleClass('NB-story-sideoptions-sticky', sticky);
        var top_margin = 24;
        var bottom_margin = 42;
        var height = $sideoptions.outerHeight() + top_margin + bottom_margin;
        container.style.setProperty('--nb-story-sideoptions-height', Math.ceil(height) + 'px');
    },

    expand_story: function (options) {
        options = options || {};
        var $expander = this.$(".NB-story-content-expander");
        var $expander_cutoff = this.$(".NB-story-cutoff");
        var $wrapper = this.$(".NB-story-content-wrapper");
        var $content = this.$(".NB-feed-story-content");
        var max_height = parseInt($wrapper.css('maxHeight'), 10) || this.STORY_CONTENT_MAX_HEIGHT;
        var content_height = $content.outerHeight(true);
        var height_ratio = content_height / max_height;

        if (content_height < max_height) return;
        // console.log(["max height", max_height, content_height, content_height / max_height]);
        clearInterval(this._fetch_interval);
        this._fetch_interval = setInterval(function () {
            NEWSBLUR.app.story_list.fetch_story_locations_in_feed_view();
        }, 250);

        $wrapper.animate({
            maxHeight: content_height
        }, {
            duration: options.instant ? 0 : Math.min(2 * 1000, parseInt(200 * height_ratio, 10)),
            easing: 'easeInOutQuart',
            complete: _.bind(function () {
                clearInterval(this._fetch_interval);
                NEWSBLUR.app.story_list.fetch_story_locations_in_feed_view();
                $wrapper.removeClass('NB-story-content-wrapper-height-truncated');
                this.update_sideoptions_sticky_state();
            }, this)
        });

        $expander.add($expander_cutoff).animate({
            bottom: -1 * $expander.outerHeight() - 76
        }, {
            duration: options.instant ? 0 : Math.min(2 * 1000, parseInt(200 * height_ratio, 10)),
            easing: 'easeInOutQuart',
            complete: function () {
                $expander.hide();
            }
        });

    },

    // ===========
    // = Actions =
    // ===========

    control_keydown: function (e) {
        // Keep reader.js shortcuts off the focused control. Buttons and photo links activate natively.
        if (e.target !== e.currentTarget || (e.key !== 'Enter' && e.key !== ' ')) return;
        e.stopPropagation();
        if (e.currentTarget.matches('div[role="button"]')) {
            e.preventDefault();
            e.currentTarget.click();
        }
    },

    toggle_story_read: function (e) {
        // story_detail_view.js also marks article clicks read in the "When clicked" mode.
        e.stopPropagation();
        this.model.toggle_read_status();
    },

    mark_read: function () {
        var delay = NEWSBLUR.assets.preference('read_story_delay');
        if (delay == -2) {
            this.model.mark_read({ skip_delay: true });
        } else {
            this.model.mark_read();
        }
    },

    preserve_classifier_color: function (classifier_type, value, score) {
        var $tag;
        this.$('.NB-feed-story-' + classifier_type).each(function () {
            // Match save_classifier in story_detail_view.js, including tags with a matching-stories button.
            var $clean = $(this).clone();
            $clean.find('.NB-score-icon, .NB-score-icon-double, .NB-pill-view-classifier').remove();
            var el_value = classifier_type === 'tag' ? _.string.trim($clean.html()) : _.string.trim($clean.text());
            if (el_value == value) {
                $tag = $(this);
                return false;
            }
        });
        if (!$tag) return;
        $tag.removeClass('NB-score-now-1')
            .removeClass('NB-score-now--1')
            .removeClass('NB-score-now--2')
            .removeClass('NB-score-now-0')
            .addClass('NB-score-now-' + score)
            .one('mouseleave', function () {
                // console.log(["leave", score]);
                $tag.removeClass('NB-score-now-' + score);
                _.delay(function () {
                    $tag.one('mouseenter', function () {
                        // console.log(["enter", score]);
                        $tag.removeClass('NB-score-now-' + score);
                    });
                }, 100);
            });
    },

    render_starred: function () {
        var story = this.model;
        var $sideoption_title = this.$('.NB-feed-story-save .NB-sideoption-title');

        if (story.get('starred')) {
            $sideoption_title.text(gettext('Saved'));
        } else {
            $sideoption_title.text(gettext('Removed'));
            $sideoption_title.one('mouseleave', function () {
                _.delay(function () {
                    if (!story.get('starred')) {
                        $sideoption_title.text(gettext('Save'));
                    }
                }, 200);
            });
        }
    },

    attach_syntax_highlighter_handler: function () {
        _.delay(_.bind(function () {
            // hljs.configure({useBR: true}); // Don't use
            this.$('pre').each(function (i, e) {
                hljs.highlightBlock(e);
            });
        }, this), 100);
    },

    attach_fitvid_handler: function () {
        // Thanks to feedbin for the custom selector
        _.delay(_.bind(function () {
            this.$el.fitVids({
                customSelector: "iframe[src*='youtu.be'],iframe[src*='www.flickr.com'],iframe[src*='view.vzaar.com']"
            });
        }, this), 50);
    },

    attach_media_player_handler: function () {
        if (!NEWSBLUR.app.media_player) return;

        var self = this;
        var story = this.model;
        var media_player = NEWSBLUR.app.media_player;
        var media_items = media_player.detect_media_in_story(story, this.$el);
        if (!media_items.length) return;

        // Play now: headphones with small play badge
        var svg_play_now = '<svg viewBox="0 0 32 24" width="20" height="16"><path d="M10 1C5.03 1 1 5.03 1 10v8c0 1.66 1.34 3 3 3h2v-8H3v-3c0-3.87 3.13-7 7-7s7 3.13 7 7v3h-3v8h2c1.66 0 3-1.34 3-3v-8c0-4.97-4.03-9-9-9z"/><polygon points="22,8 22,16 30,12"/></svg>';
        // Play next: headphones with skip-next badge
        var svg_play_next = '<svg viewBox="0 0 32 24" width="20" height="16"><path d="M10 1C5.03 1 1 5.03 1 10v8c0 1.66 1.34 3 3 3h2v-8H3v-3c0-3.87 3.13-7 7-7s7 3.13 7 7v3h-3v8h2c1.66 0 3-1.34 3-3v-8c0-4.97-4.03-9-9-9z"/><polygon points="22,8 22,16 28,12"/><rect x="29" y="8" width="2" height="8"/></svg>';
        // Play last: headphones with plus badge
        var svg_play_last = '<svg viewBox="0 0 32 24" width="20" height="16"><path d="M10 1C5.03 1 1 5.03 1 10v8c0 1.66 1.34 3 3 3h2v-8H3v-3c0-3.87 3.13-7 7-7s7 3.13 7 7v3h-3v8h2c1.66 0 3-1.34 3-3v-8c0-4.97-4.03-9-9-9z"/><rect x="24.5" y="9" width="2" height="6" rx="1"/><rect x="22.5" y="11" width="6" height="2" rx="1"/></svg>';

        // Remove any existing overlay buttons (prevents duplicates on re-render)
        this.$('.NB-media-overlay-buttons').remove();
        this.$('.NB-media-youtube-overlay').remove();

        // Add overlay buttons on audio/video elements
        this.$('.NB-feed-story-content audio, .NB-feed-story-content video').each(function (i) {
            var $el = $(this);
            // Find matching media item
            var src = $el.find('source').attr('src') || $el.attr('src');
            var item = _.find(media_items, function (m) { return m.media_url === src; });
            if (!item) return;

            var $buttons = $('<div class="NB-media-overlay-buttons"></div>');
            var $play_now = $('<div class="NB-media-play-btn NB-media-play-now">' + svg_play_now + ' ' + _.escape(gettext('Play in Mini Media Player')) + '</div>');
            var $play_next = $('<div class="NB-media-play-btn NB-media-play-next">' + svg_play_next + ' ' + _.escape(gettext('Play Next')) + '</div>');
            var $play_last = $('<div class="NB-media-play-btn NB-media-play-last">' + svg_play_last + ' ' + _.escape(gettext('Play Last')) + '</div>');

            $buttons.append($play_now).append($play_next).append($play_last);
            $el.after($buttons);

            $play_now.on('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                var inline_el = $el[0];
                var start_position = inline_el.currentTime || 0;
                if (!inline_el.paused) inline_el.pause();
                media_player.play_media(item, { start_position: start_position });
            });
            $play_next.on('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                media_player.add_to_queue(item, 0);
            });
            $play_last.on('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                media_player.add_to_queue(item);
            });
        });

        // Add overlay buttons on YouTube iframes
        this.$('.NB-feed-story-content iframe[src*="youtube.com"], .NB-feed-story-content iframe[src*="youtu.be"]').each(function () {
            var $iframe = $(this);
            var src = $iframe.attr('src');
            var item = _.find(media_items, function (m) {
                return m.media_type === 'youtube' && m.media_url === src;
            });
            if (!item) return;

            var $buttons = $('<div class="NB-media-overlay-buttons"></div>');
            var $play_now = $('<div class="NB-media-play-btn NB-media-play-now">' + svg_play_now + ' ' + _.escape(gettext('Play in Mini Media Player')) + '</div>');
            var $play_next = $('<div class="NB-media-play-btn NB-media-play-next">' + svg_play_next + ' ' + _.escape(gettext('Play Next')) + '</div>');
            var $play_last = $('<div class="NB-media-play-btn NB-media-play-last">' + svg_play_last + ' ' + _.escape(gettext('Play Last')) + '</div>');

            $buttons.append($play_now).append($play_next).append($play_last);
            $iframe.parent().after($buttons);

            $play_now.on('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                media_player.play_media(item);
            });
            $play_next.on('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                media_player.add_to_queue(item, 0);
            });
            $play_last.on('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                media_player.add_to_queue(item);
            });
        });

        // Remove autoplay attributes to prevent automatic playback
        this.$('.NB-feed-story-content audio, .NB-feed-story-content video').removeAttr('autoplay');
    },

    // ==========
    // = Events =
    // ==========

    click_link_in_story: function (e) {
        if (NEWSBLUR.hotkeys.shift) return;
        var $target = $(e.currentTarget);

        e.preventDefault();
        e.stopPropagation();
        if (e.which >= 2) return;
        if (e.which == 1 && $('.NB-menu-manage-container:visible').length) return;

        // story_detail_view.js: Handle briefing story links and thumbnails by selecting the story
        if ($target.hasClass('NB-briefing-story-link') || $target.hasClass('NB-briefing-story-thumbnail')) {
            var story_hash = $target.data('story-hash') || $target.data('thumbnail-story-hash');
            if (story_hash && NEWSBLUR.reader.flags.briefing_view) {
                var story = NEWSBLUR.assets.stories.get_by_story_hash(story_hash);
                if (story) {
                    story.set('selected', true);
                    return false;
                }
            }
            // story_detail_view.js: Non-archive users only receive the first 3 curated
            // stories per briefing, so the rest of the briefing's links have no story
            // to select. Show the Premium Archive upgrade instead of a dead new tab.
            if (NEWSBLUR.utils.is_briefing_preview()) {
                NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'briefing' });
                return false;
            }
        }

        var href = $target.attr('href');

        // Fix footnotes
        if (_.string.contains(href, "#")) {
            try {
                footnote_href = href.replace(/^.*?\#(.*?)$/, "\#$1")
                    .replace(':', "\\\:");
                var $footnote = $(footnote_href);
            } catch (err) {
                $footnote = [];
            }
            if ($footnote.length) {
                href = footnote_href;
                var offset = $(href).offset().top;
                var $scroll;
                if (_.contains(['list', 'grid', 'magazine'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
                    $scroll = NEWSBLUR.reader.$s.$story_titles;
                } else if (NEWSBLUR.reader.flags['temporary_story_view'] ||
                    NEWSBLUR.reader.story_view == 'text') {
                    $scroll = NEWSBLUR.reader.$s.$text_view;
                } else {
                    $scroll = NEWSBLUR.reader.$s.$feed_scroll;
                }
                // story_detail_view.js: a footnote's offset already counts the page's scroll when the
                // page scrolls in place of the list (mobile_layout_view.js Page scroll).
                if (NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.page_scrolls($scroll[0])) {
                    offset -= $scroll.offset().top;
                } else {
                    offset += $scroll.scrollTop();
                }
                $scroll.stop().scrollTo(offset - 60, {
                    duration: 340,
                    axis: 'y',
                    easing: 'easeInOutQuint'
                });
                return;
            }
        }

        if (NEWSBLUR.assets.preference('new_window') == 1) {
            window.open(href, '_blank');
        } else {
            window.open(href);
        }

        this.model.set('selected', true, { selected_by_scrolling: true });

        return false;
    },

    mouseenter_manage_icon: function () {
        var menu_height = 270;
        if (this.$el.offset().top > $(window).height() - menu_height) {
            this.$el.addClass('NB-hover-inverse');
        }
    },

    mouseleave_manage_icon: function () {
        this.$el.removeClass('NB-hover-inverse');
    },

    mouseenter: function () {
        if (this.model.get('selected')) return;

        if (NEWSBLUR.reader.flags['scrolling_by_selecting_story_title'] ||
            NEWSBLUR.assets.preference('feed_view_single_story')) {
            return;
        }

        this.model.set('selected', true, { selected_by_scrolling: true });
    },

    mouseleave: function () {

    },

    mouseenter_sideoption_train: function (event) {
        var $sideoption = $(event.currentTarget);
        $sideoption.on('mousemove.train', _.bind(function (e) {
            var $target = $(e.target);
            var $thirdparty = $target.closest('.NB-sideoption-thirdparty-writerules');

            if ($thirdparty.length) {
                $sideoption.find(".NB-sideoption-title").text(gettext("Natural Language Classifier"));
                $thirdparty.addClass("NB-hover");
                $sideoption.find(".NB-sideoption-icon-train").addClass("NB-dimmed");
            } else {
                $sideoption.find(".NB-sideoption-title").text(gettext("Train"));
                $sideoption.find('.NB-sideoption-thirdparty-writerules').removeClass("NB-hover");
                $sideoption.find(".NB-sideoption-icon-train").removeClass("NB-dimmed");
            }
        }, this));
    },

    mouseleave_sideoption_train: function (event) {
        var $sideoption = $(event.currentTarget);
        $sideoption.off('mousemove.train');
        $sideoption.find(".NB-sideoption-title").text(gettext("Train"));
        $sideoption.find('.NB-sideoption-thirdparty-writerules').removeClass("NB-hover");
        $sideoption.find(".NB-sideoption-icon-train").removeClass("NB-dimmed");
    },

    mouseup_check_selection: function (e) {
        var $doc = this.$(".NB-feed-story-content");
        // console.log(['mouseup_check_selection', e, e.which, $(e.target)]);
        if (e.which == 3) {
            // Right click
            return;
        }
        if ($(e.target).hasClass("NB-highlight")) {
            this.show_unhighlight_tooltip($(e.target));
            return;
        }
        if ($(e.target).hasClass("NB-classifier-highlight-positive") ||
            $(e.target).hasClass("NB-classifier-highlight-negative") ||
            $(e.target).hasClass("NB-classifier-highlight-super-negative") ||
            $(e.target).closest("[class*='NB-classifier-highlight-']").length) {
            // Let the click handler deal with classifier highlights
            return;
        }
        if ($(e.target).hasClass("NB-search-highlight")) {
            // Let the click handler deal with search highlights
            return;
        }

        if (!NEWSBLUR.assets.preference('highlights')) return;

        this.$(".NB-starred-story-selection-highlight,[data-tippy]").contents().unwrap();
        $doc.attr('id', 'NB-highlighting');

        var text = "";
        var selection;
        if (window.getSelection) {
            selection = window.getSelection();
            text = window.getSelection().toString();
        } else if (document.selection && document.selection.type != "Control") {
            selection = document.selection.createRange();
            text = document.selection.createRange().text;
        }
        this.serialized_highlight = _.string.trim(text);
        // console.log(['mouseup_check_selection 1', this.serialized_highlight]);

        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }
        if (!this.serialized_highlight) {
            $doc.removeAttr('id');
            this.apply_starred_story_selections();
            return;
        }

        $doc.mark(this.serialized_highlight, {
            "className": "NB-starred-story-selection-highlight",
            "separateWordSearch": false,
            "acrossElements": true,
            "filter": function (node, term, total_counter, counter) {
                if (!selection.containsNode(node)) return false;
                // Highlighting the second 'baz' will fail, and the entire 'baz quz baz' will be highlighted instead.
                //     foo bar baz quz baz bar foo
                // console.log(['filter', node, term, total_counter, counter, selection.anchorNode, selection.anchorOffset, selection.focusNode, selection.focusOffset, selection.anchorNode == node, selection.containsNode(node), node.textContent.indexOf(term)]);
                // if (node.textContent.indexOf(term) != selection.anchorOffset) return false;
                return true;
            },
            "done": _.bind(function () {
                var $selection = $(".NB-starred-story-selection-highlight", $doc);
                console.log(['$selection', $selection, $selection.first().get(0), $selection.last().get(0)]);
                $selection.attr('title', this.selection_menu_html(false));
                var $t = tippy($selection.get(0), {
                    // delay: 100,
                    appendTo: this.el,
                    arrow: true,
                    arrowType: 'round',
                    size: 'large',
                    duration: 350,
                    animation: 'scale',
                    trigger: 'click',
                    interactive: true,
                    performance: true,
                    onHide: _.bind(function () {
                        $selection.removeClass("NB-starred-story-selection-highlight");
                    }, this)
                });
                this.tooltip = $t;
                _.defer(function () {
                    if ($t.tooltips && $t.tooltips.length) $t.tooltips[0].show();
                });

                $doc.removeAttr('id');
                // this.apply_starred_story_selections();

                var doc = window.document, range;
                if (window.getSelection && doc.createRange) {
                    if ($selection.length) {
                        selection.removeAllRanges();
                        range = doc.createRange();
                        range.setStart($selection.first().get(0), 0);
                        range.setEndAfter($selection.last().get(0), 0);
                        selection.addRange(range);
                    }
                    // } else if (doc.body.createTextRange) {
                    //     range = doc.body.createTextRange();
                    //     range.moveToElementText($selection[0]);
                    //     range.select();
                }
            }, this)
        });
    },

    // story_detail_view.js: Tooltip menu for selected or highlighted story text. Labels are
    // translated and escaped because tippy renders the title attribute as HTML.
    selection_menu_html: function (is_highlighted) {
        var menu_item = function (class_name, svg, label) {
            return "<span class='" + class_name + "'>" + svg + " " + _.escape(label) + "</span>";
        };
        var can_hide = NEWSBLUR.Globals.is_archive && this.model.get('story_feed_id') > 0;
        var hide_item = can_hide ? menu_item('NB-hide-text-selection',
            "<span class='NB-hide-text-icon'></span>", gettext("Hide this text")) : '';
        var first_item = is_highlighted ?
            menu_item('NB-unhighlight-selection', "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 256 256' fill='white'><path d='M225,80.4,183.6,39a24,24,0,0,0-33.94,0L31,157.66a24,24,0,0,0,0,33.94l30.06,30.06A8,8,0,0,0,66.74,224H216a8,8,0,0,0,0-16h-84.7L225,114.34A24,24,0,0,0,225,80.4ZM213.67,103,160,156.69,107.31,104,161,50.34a8,8,0,0,1,11.32,0l41.38,41.38a8,8,0,0,1,0,11.31Z'/></svg>", gettext("Unhighlight")) :
            menu_item('NB-highlight-selection', "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='m9 11-6 6v3h9l3-3'/><path d='m22 12-4.6 4.6a2 2 0 0 1-2.8 0l-5.2-5.2a2 2 0 0 1 0-2.8L14 4'/></svg>", gettext("Highlight"));
        var team_comment_item = (NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root() &&
            NEWSBLUR.assets.is_team_site(this.model.get('story_feed_id'))) ?
            menu_item('NB-team-comment-selection', "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 256 256' fill='white'><path d='M128,24A104,104,0,0,0,36.18,176.88L24.83,210.93a16,16,0,0,0,20.24,20.24l34.05-11.35A104,104,0,1,0,128,24Zm-32,88h64a8,8,0,0,1,0,16H96a8,8,0,0,1,0-16Zm0,32h40a8,8,0,0,1,0,16H96a8,8,0,0,1,0-16Z'/></svg>", gettext("Team comment")) : '';
        return first_item +
            team_comment_item +
            menu_item('NB-train-selection', "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 150 150' fill='white'><path d='M59.1 60.5V121.2c3.6 2.7 6 4.9 11.2 4.9h42.9c8.5 0 14.2-6.8 12-13.7 4.2-4.4 5.3-9.4 2.7-14.7 3.9-5.5 4.4-11.3.2-16.8 6.3-10.1.5-21.9-13.5-21.9h-17.1c0-7.2-.4-18.9-3.4-25.5-5.9-13.5-24.6-11.9-24 .4-.5 9.7-3.3 19.3-11.1 26.6M17.6 59.2V126h34.7V59.2H17.6z'/></svg>", gettext("Train")) +
            hide_item + '<br>' +
            menu_item('NB-quote-selection', "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 256 256' fill='white'><path d='M116,72v88a48.05,48.05,0,0,1-48,48,8,8,0,0,1,0-16,32,32,0,0,0,32-32v-8H40a16,16,0,0,1-16-16V72A16,16,0,0,1,40,56h60A16,16,0,0,1,116,72ZM216,56H156a16,16,0,0,0-16,16v64a16,16,0,0,0,16,16h60v8a32,32,0,0,1-32,32,8,8,0,0,0,0,16,48.05,48.05,0,0,0,48-48V72A16,16,0,0,0,216,56Z'/></svg>", gettext("Quote")) +
            menu_item('NB-send-selection', "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 256 256' fill='white'><path d='M216,112v96a16,16,0,0,1-16,16H56a16,16,0,0,1-16-16V112A16,16,0,0,1,56,96h64v48a8,8,0,0,0,16,0V96h64A16,16,0,0,1,216,112ZM136,43.31l26.34,26.35a8,8,0,0,0,11.32-11.32l-40-40a8,8,0,0,0-11.32,0l-40,40A8,8,0,0,0,93.66,69.66L120,43.31V96h16Z'/></svg>", gettext("Send to…")) +
            '<br>' +
            menu_item('NB-search-site-selection', "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='m21 21-4.34-4.34'/><circle cx='11' cy='11' r='8'/></svg>", gettext("Search site")) +
            menu_item('NB-search-folder-selection', "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M10.7 20H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H20a2 2 0 0 1 2 2v4.1'/><path d='m21 21-1.9-1.9'/><circle cx='17' cy='17' r='3'/></svg>", gettext("Search folder"));
    },

    show_unhighlight_tooltip: function ($highlight) {
        this.$highlight = $highlight;
        var highlight_index = $highlight.attr('data-highlight-index');
        var highlights = this.model.get('highlights');
        var full_highlight = (highlight_index !== undefined && _.isArray(highlights))
            ? highlights[parseInt(highlight_index, 10)]
            : null;
        this.serialized_highlight = _.string.trim(full_highlight || $highlight.text());
        $highlight.attr('title', this.selection_menu_html(true));
        var $t = tippy($highlight.get(0), {
            // delay: 100,
            appendTo: this.el,
            arrow: true,
            arrowType: 'round',
            size: 'large',
            duration: 350,
            animation: 'scale',
            trigger: 'click',
            interactive: true,
            performance: true,
            onHide: _.bind(function () {
                // $highlight.removeClass('NB-starred-story-selection-highlight');
            }, this)
        });
        this.tooltip = $t;
        _.defer(function () {
            if ($t.tooltips && $t.tooltips.length) $t.tooltips[0].show();
        });

    },

    show_classifier_highlight_menu: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $mark = $(e.currentTarget);
        var text = $mark.text();
        console.log(['show_classifier_highlight_menu', text, $mark]);

        // Set the serialized_highlight to the text from the mark
        this.serialized_highlight = _.string.trim(text);

        // Close any existing tooltip
        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }

        // Show the highlight/train/search menu
        $mark.attr('title', this.selection_menu_html(false));
        var $t = tippy($mark.get(0), {
            appendTo: this.el,
            arrow: true,
            arrowType: 'round',
            size: 'large',
            duration: 350,
            animation: 'scale',
            trigger: 'click',
            interactive: true,
            performance: true,
            onHide: _.bind(function () {
                // Cleanup if needed
            }, this)
        });
        this.tooltip = $t;
        _.defer(function () {
            if ($t.tooltips && $t.tooltips.length) $t.tooltips[0].show();
        });
    },

    highlight_selected_text: function () {
        var highlights = this.model.get('highlights');
        if (!highlights || !$.isArray(highlights)) highlights = [];
        highlights.push(this.serialized_highlight);
        if (NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root() &&
            NEWSBLUR.assets.is_team_site(this.model.get('story_feed_id'))) {
            var makers = _.clone(this.model.get('highlighted_by') || {});
            makers[this.serialized_highlight] = NEWSBLUR.Globals.user_id;
            this.model.set('highlighted_by', makers, { silent: true });
        }
        this.model.set('highlights', highlights, { silent: true });
        this.model.trigger('change:highlights');
        console.log(['highlight_selected_text', this.serialized_highlight, highlights]);

        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }

        this.apply_starred_story_selections();

        return true;
    },

    unhighlight_selected_text: function (el) {
        var highlight_index = this.$highlight.attr('data-highlight-index');
        var highlights = this.model.get('highlights');
        if (!highlights || !$.isArray(highlights)) highlights = [];

        if (highlight_index !== undefined) {
            // Remove the highlight at the specific index
            var remove_highlight = highlights[parseInt(highlight_index)];
            highlights = _.filter(highlights, function (value) { return value !== remove_highlight; });
            console.log(['Unhighlighting by index', highlight_index, remove_highlight, highlights]);
        } else {
            // Fallback to old method if no index found
            var remove_highlight = this.$highlight.text();
            highlights = _.filter(highlights, function (value) { return !_.string.contains(value, remove_highlight); });
            console.log(['Unhighlighting by text', remove_highlight, highlights]);
        }

        this.model.set('highlights', highlights, { silent: true });
        this.model.trigger('change:highlights');

        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }

        this.apply_starred_story_selections(true);

        return true;
    },

    comment_on_selected_text: function () {
        var passage = this.serialized_highlight;
        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }
        this.$(".NB-starred-story-selection-highlight").contents().unwrap();
        if (passage && this.team_story_view) {
            this.team_story_view.start_highlight_comment(passage);
        }
    },

    train_selected_text: function (e) {
        var feed_id = this.model.get('story_feed_id');
        var options = {};
        if (NEWSBLUR.reader.flags['social_view']) {
            options['social_feed'] = true;
            options['feed_loaded'] = true;
        }
        if (this.serialized_highlight) {
            var hide_text = $(e.currentTarget).hasClass('NB-hide-text-selection');
            options[hide_text ? 'selected_hidden_text' : 'selected_text'] = this.serialized_highlight;
        }

        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }

        // Clear the temporary selection highlight
        var $doc = this.$(".NB-feed-story-content");

        // Remove all temporary highlight marks
        this.$(".NB-starred-story-selection-highlight").each(function () {
            $(this).contents().unwrap();
        });
        this.$("[data-tippy]").each(function () {
            $(this).contents().unwrap();
        });

        $doc.removeAttr('id');

        // Restore permanent highlights
        this.apply_starred_story_selections();

        // Clear the window selection
        if (window.getSelection) {
            window.getSelection().removeAllRanges();
        } else if (document.selection) {
            document.selection.empty();
        }

        NEWSBLUR.reader.open_story_trainer(this.model.id, feed_id, options);

        return true;
    },

    // story_detail_view.js: Close the selection tooltip and clear any temporary selection marks.
    clear_selection_highlight: function () {
        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }

        this.$(".NB-starred-story-selection-highlight").each(function () {
            $(this).contents().unwrap();
        });
        this.$("[data-tippy]").each(function () {
            $(this).contents().unwrap();
        });

        var $doc = this.$(".NB-feed-story-content");
        $doc.removeAttr('id');
        this.apply_starred_story_selections();

        if (typeof window !== 'undefined' && window.getSelection) {
            window.getSelection().removeAllRanges();
        } else if (typeof document !== 'undefined' && document.selection) {
            document.selection.empty();
        }
    },

    quote_selected_text: function () {
        var quote_text = this.serialized_highlight;
        if (!quote_text) return false;

        this.clear_selection_highlight();

        // Set the quote on the share view and open it
        if (this.share_view) {
            this.share_view.set_quote(quote_text);
            this.share_view.toggle_feed_story_share_dialog({ animate_scroll: true, resize_open: true });
        }

        return true;
    },

    // story_detail_view.js: Format a selected or highlighted quote with decoded title and permalink for Send to….
    format_quote_for_send: function (quote_text, story_title, story_permalink) {
        var clean_quote = _.string.trim(quote_text || '');
        if (!clean_quote) return null;

        var raw_title = String(story_title || '').replace(/<[^>]+>/g, '');
        var decode = NEWSBLUR.Views.StoryShareView && NEWSBLUR.Views.StoryShareView.prototype.decode_html_entities;
        var decoded_title = decode ? decode(raw_title) : raw_title;
        var clean_title = _.string.trim(decoded_title.replace(/\s+/g, ' '));
        var clean_url = _.string.trim(story_permalink || '');

        var share_text = clean_title
            ? '\u201C' + clean_quote + '\u201D \u2014 ' + clean_title
            : '\u201C' + clean_quote + '\u201D';
        var formatted = clean_url ? share_text + '\n' + clean_url : share_text;

        return {
            quote: clean_quote,
            story_title: clean_title,
            story_permalink: clean_url,
            share_text: share_text,
            formatted: formatted
        };
    },

    show_send_copied_feedback: function () {
        if (NEWSBLUR.ReaderToast) {
            // story_detail_view.js confirms Send to… clipboard copy in the unified 6F Top Band-Strip card.
            NEWSBLUR.ReaderToast.show({
                title: gettext('Quote copied to clipboard'),
                style: 'success',
                accent_color: NEWSBLUR.ReaderToast.feed_accent_color(this.model),
                auto_dismiss_ms: 1800
            });
        }
    },

    copy_send_text_to_clipboard: function (text) {
        var self = this;
        var fallback_copy = function () {
            if (typeof document === 'undefined' || !document.createElement || !document.body) return false;
            var textarea = document.createElement('textarea');
            textarea.value = text;
            textarea.setAttribute('readonly', '');
            textarea.style.position = 'fixed';
            textarea.style.left = '-9999px';
            textarea.style.top = '0';
            textarea.style.opacity = '0';
            document.body.appendChild(textarea);
            textarea.select();
            var copied = false;
            try {
                copied = !!(document.execCommand && document.execCommand('copy'));
            } catch (err) {
                copied = false;
            }
            if (textarea.parentNode) textarea.parentNode.removeChild(textarea);
            if (copied) self.show_send_copied_feedback();
            return copied;
        };

        if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
            try {
                var write_promise = navigator.clipboard.writeText(text);
                if (write_promise && typeof write_promise.then === 'function') {
                    write_promise.then(function () {
                        self.show_send_copied_feedback();
                    }, function () {
                        fallback_copy();
                    });
                } else {
                    self.show_send_copied_feedback();
                }
                return true;
            } catch (err) {
                return fallback_copy();
            }
        }
        return fallback_copy();
    },

    send_selected_text: function () {
        var payload = this.format_quote_for_send(
            this.serialized_highlight,
            this.model.get('story_title'),
            this.model.get('story_permalink')
        );
        if (!payload) return false;

        this.clear_selection_highlight();

        if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
            var share_payload = {
                text: payload.share_text
            };
            if (payload.story_title) share_payload.title = payload.story_title;
            if (payload.story_permalink) share_payload.url = payload.story_permalink;

            var self = this;
            try {
                var share_promise = navigator.share(share_payload);
                if (share_promise && typeof share_promise.catch === 'function') {
                    share_promise.catch(function (err) {
                        if (err && err.name === 'AbortError') return;
                        self.copy_send_text_to_clipboard(payload.formatted);
                    });
                }
            } catch (err) {
                if (!err || err.name !== 'AbortError') {
                    this.copy_send_text_to_clipboard(payload.formatted);
                }
            }
            return true;
        }

        this.copy_send_text_to_clipboard(payload.formatted);
        return true;
    },

    show_search_highlight_menu: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $mark = $(e.currentTarget);
        var text = $mark.text();

        // Set the serialized_highlight to the text from the mark
        this.serialized_highlight = _.string.trim(text);

        // Close any existing tooltip
        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }

        // Show the highlight/train/search menu
        $mark.attr('title', this.selection_menu_html(false));
        var $t = tippy($mark.get(0), {
            appendTo: this.el,
            arrow: true,
            arrowType: 'round',
            size: 'large',
            duration: 350,
            animation: 'scale',
            trigger: 'click',
            interactive: true,
            performance: true,
            onHide: _.bind(function () {
                // Cleanup if needed
            }, this)
        });
        this.tooltip = $t;
        _.defer(function () {
            if ($t.tooltips && $t.tooltips.length) $t.tooltips[0].show();
        });
    },

    search_selected_text_site: function () {
        // Search current site/feed for the selected text
        var search_text = this.serialized_highlight;
        if (!search_text) return false;

        // Wrap in quotes if it contains spaces (phrase search)
        if (search_text.indexOf(' ') !== -1) {
            search_text = '"' + search_text + '"';
        }

        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }

        // Clear the temporary selection highlight
        this.$(".NB-starred-story-selection-highlight").each(function () {
            $(this).contents().unwrap();
        });
        this.$("[data-tippy]").each(function () {
            $(this).contents().unwrap();
        });

        // Set search flags and reload current context (stays in current site/feed)
        NEWSBLUR.reader.flags.searching = true;
        NEWSBLUR.reader.flags.search = search_text;
        window.history.pushState({}, "", $.updateQueryString('search', search_text, window.location.pathname));
        NEWSBLUR.reader.reload_feed({ force: true, search: search_text });
        NEWSBLUR.app.story_titles_header.show_hidden_story_titles();

        return true;
    },

    search_selected_text_folder: function () {
        // Search all site stories (folder-level) for the selected text
        var search_text = this.serialized_highlight;
        if (!search_text) return false;

        // Wrap in quotes if it contains spaces (phrase search)
        if (search_text.indexOf(' ') !== -1) {
            search_text = '"' + search_text + '"';
        }

        if (this.tooltip && this.tooltip.tooltips && this.tooltip.tooltips.length) {
            this.tooltip.tooltips[0].hide();
        }

        // Clear the temporary selection highlight
        this.$(".NB-starred-story-selection-highlight").each(function () {
            $(this).contents().unwrap();
        });
        this.$("[data-tippy]").each(function () {
            $(this).contents().unwrap();
        });

        // Open river stories (all site stories / folder-level) with search query
        NEWSBLUR.reader.flags.searching = true;
        NEWSBLUR.reader.flags.search = search_text;
        window.history.pushState({}, "", $.updateQueryString('search', search_text, window.location.pathname));
        NEWSBLUR.reader.open_river_stories(null, null, { force: true, search: search_text });
        NEWSBLUR.app.story_titles_header.show_hidden_story_titles();

        return true;
    },

    apply_starred_story_selections: function (force) {
        var highlights = this.model.user_highlights();
        var text_classifiers = this.classifiers && this.classifiers.texts ? _.keys(this.classifiers.texts) : [];
        var text_regex_classifiers = this.classifiers && this.classifiers.text_regex ? _.keys(this.classifiers.text_regex) : [];
        // Support legacy 'regex' key for backward compatibility
        var legacy_regex_classifiers = this.classifiers && this.classifiers.regex ? _.keys(this.classifiers.regex) : [];
        var search_query = NEWSBLUR.reader.flags.search;

        if (!force) {
            if ((!highlights || !highlights.length) && !text_classifiers.length && !text_regex_classifiers.length && !legacy_regex_classifiers.length && !search_query) return;
        }

        var $doc = this.$(".NB-feed-story-content");
        $doc.unmark();
        // Remove orphaned score icons and shared highlight maker faces left behind by unmark().
        $doc.find('.NB-score-icon, .NB-score-icon-double, .NB-team-highlight-face').remove();
        $doc.find('.NB-team-highlights-line').remove();

        $doc.attr('id', 'NB-highlighting');

        // Apply user saved highlights, attributing each shared team highlight to its maker (W1, design 3.5).
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        var makers_map = (team && this.model.get('highlighted_by')) || null;
        var maker_names = [];
        var seen_makers = {};
        _.each(highlights, _.bind(function (highlight, index) {
            var maker_id = makers_map && makers_map[highlight];
            var first_mark = true;
            $doc.mark(highlight, {
                "className": maker_id ? "NB-highlight NB-team-highlight" : "NB-highlight",
                "separateWordSearch": false,
                "acrossElements": true,
                "each": function (element) {
                    var $el = $(element);
                    $el.attr('data-highlight-index', index);
                    if (maker_id && NEWSBLUR.team_story_state) {
                        var name = NEWSBLUR.team_story_state.person_name(
                            maker_id, team.members || [], NEWSBLUR.Globals.user_id, NEWSBLUR.assets.team_former_readers
                        );
                        $el.attr('data-tip', interpolate(gettext('Highlighted by %(name)s'), { name: name }, true));
                        if (first_mark) {
                            first_mark = false;
                            var member = NEWSBLUR.team_story_state.member_of(team.members || [], maker_id);
                            var $face = member ? NEWSBLUR.Views.Folder.make_face(member, 'small') :
                                $.make('span', {
                                    className: 'NB-team-face NB-team-face-small NB-team-face-former',
                                    style: '--nb-avatar-hue: ' + NEWSBLUR.team_feed_list.hue(name),
                                    'aria-hidden': 'true'
                                }, (name || '?').charAt(0).toUpperCase());
                            $face.addClass('NB-team-highlight-face');
                            $el.prepend($face);
                        }
                        if (!seen_makers[String(maker_id)]) {
                            seen_makers[String(maker_id)] = true;
                            maker_names.push(name);
                        }
                    }
                }
            });
        }, this));
        if (maker_names.length && NEWSBLUR.team_story_state) {
            var joined = NEWSBLUR.team_story_state.list_names(maker_names, document.documentElement.lang || 'en');
            $doc.prepend($.make('div', { className: 'NB-team-highlights-line' }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-highlight', 'aria-hidden': 'true' }),
                document.createTextNode(interpolate(gettext('Highlights by %(names)s. Point at one to see whose it is.'), { names: joined }, true))
            ]));
        }

        // Apply text classifier highlights
        var self = this;
        _.each(text_classifiers, _.bind(function (classifier_text) {
            var classifier_score = this.classifiers.texts[classifier_text];
            var className = classifier_score > 0 ? "NB-classifier-highlight-positive" : (classifier_score <= -2 ? "NB-classifier-highlight-super-negative" : "NB-classifier-highlight-negative");
            var icon_html = self.score_icon_html(classifier_score);
            $doc.mark(classifier_text, {
                "className": className,
                "separateWordSearch": false,
                "acrossElements": true,
                "caseSensitive": false,
                "each": function (element) {
                    if (icon_html) $(element).append(icon_html);
                }
            });
        }, this));

        // Apply text regex classifier highlights
        _.each(text_regex_classifiers, _.bind(function (pattern) {
            try {
                var classifier_score = this.classifiers.text_regex[pattern];
                var className = classifier_score > 0 ? "NB-classifier-highlight-positive" : (classifier_score <= -2 ? "NB-classifier-highlight-super-negative" : "NB-classifier-highlight-negative");
                var icon_html = self.score_icon_html(classifier_score);
                var regex = new RegExp(pattern, 'gi');
                $doc.markRegExp(regex, {
                    "className": className,
                    "acrossElements": true,
                    "each": function (element) {
                        if (icon_html) $(element).append(icon_html);
                    }
                });
            } catch (e) {
                console.log(['Invalid regex pattern for highlighting', pattern, e]);
            }
        }, this));

        // Apply legacy regex classifier highlights (backward compatibility)
        _.each(legacy_regex_classifiers, _.bind(function (pattern) {
            try {
                var classifier_score = this.classifiers.regex[pattern];
                var className = classifier_score > 0 ? "NB-classifier-highlight-positive" : (classifier_score <= -2 ? "NB-classifier-highlight-super-negative" : "NB-classifier-highlight-negative");
                var icon_html = self.score_icon_html(classifier_score);
                var regex = new RegExp(pattern, 'gi');
                $doc.markRegExp(regex, {
                    "className": className,
                    "acrossElements": true,
                    "each": function (element) {
                        if (icon_html) $(element).append(icon_html);
                    }
                });
            } catch (e) {
                console.log(['Invalid regex pattern for highlighting', pattern, e]);
            }
        }, this));

        // Apply search highlights (last, so they appear on top)
        if (search_query) {
            var search_terms = this.parse_search_query(search_query);
            _.each(search_terms, _.bind(function (term) {
                $doc.mark(term, {
                    "className": "NB-search-highlight",
                    "separateWordSearch": false,
                    "acrossElements": true,
                    "caseSensitive": false
                });
            }, this));
        }

        $doc.removeAttr('id');
    },

    parse_search_query: function (query) {
        // Extract quoted phrases and generate n-grams from unquoted terms
        // Returns terms ordered longest-first for progressive highlighting
        var terms = [];
        var remaining = query;

        // Common English stop words that shouldn't be highlighted individually
        // These are only filtered for single-word terms, not phrases
        var stop_words = [
            'a', 'an', 'the', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
            'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'been',
            'be', 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would',
            'could', 'should', 'may', 'might', 'must', 'shall', 'can', 'need',
            'it', 'its', 'this', 'that', 'these', 'those', 'i', 'you', 'he',
            'she', 'we', 'they', 'what', 'which', 'who', 'whom', 'when', 'where',
            'why', 'how', 'all', 'each', 'every', 'both', 'few', 'more', 'most',
            'other', 'some', 'such', 'no', 'nor', 'not', 'only', 'own', 'same',
            'so', 'than', 'too', 'very', 'just', 'also', 'now', 'here', 'there',
            'then', 'once', 'if', 'about', 'into', 'through', 'during', 'before',
            'after', 'above', 'below', 'between', 'under', 'again', 'further',
            'any', 'because', 'being', 'get', 'got', 'him', 'her', 'his', 'hers',
            'me', 'my', 'our', 'ours', 'their', 'them', 'up', 'down', 'out', 'off'
        ];

        // Extract quoted phrases first (strip the quotes)
        // Handle straight quotes (") and curly/smart quotes (" ")
        var phrase_regex = /[""\u201C\u201D]([^""\u201C\u201D]+)[""\u201C\u201D]/g;
        var match;
        while ((match = phrase_regex.exec(query)) !== null) {
            terms.push(match[1]); // match[1] is the content without quotes
            remaining = remaining.replace(match[0], '');
        }

        // Get individual words from remaining text, filtering out operators
        var operators = ['AND', 'OR', 'NOT'];
        var words = [];
        var rawWords = remaining.trim().split(/\s+/);
        _.each(rawWords, function (word) {
            word = word.trim();
            if (word && operators.indexOf(word.toUpperCase()) === -1) {
                words.push(word);
            }
        });

        // Generate all contiguous n-grams from longest to shortest
        // For "a b c d e", generate: "a b c d e", then "a b c d", "b c d e",
        // then "a b c", "b c d", "c d e", etc.
        // Single-word stop words are filtered out to avoid highlighting common words
        if (words.length > 1) {
            for (var n = words.length; n >= 1; n--) {
                for (var i = 0; i <= words.length - n; i++) {
                    var ngram = words.slice(i, i + n).join(' ');
                    // Filter out single-word stop words
                    if (n === 1 && stop_words.indexOf(ngram.toLowerCase()) !== -1) {
                        continue;
                    }
                    terms.push(ngram);
                }
            }
        } else if (words.length === 1) {
            // Only add single word if it's not a stop word
            if (stop_words.indexOf(words[0].toLowerCase()) === -1) {
                terms.push(words[0]);
            }
        }

        return terms;
    },

    show_manage_menu_rightclick: function (e) {
        if (!e.mobile_long_press && !NEWSBLUR.assets.preference('show_contextmenus')) return;

        return this.show_manage_menu(e);
    },

    show_manage_menu: function (e) {
        e.preventDefault();
        e.stopPropagation();
        NEWSBLUR.reader.show_manage_menu('story', this.$el, {
            story_id: this.model.id,
            feed_id: this.model.get('story_feed_id'),
            rightclick: e.which >= 2
        });
        return false;
    },

    show_feed_manage_menu_rightclick: function (e) {
        if (!e.mobile_long_press && !NEWSBLUR.assets.preference('show_contextmenus')) return;
        return this.show_feed_manage_menu(e);
    },

    show_feed_manage_menu: function (e) {
        e.preventDefault();
        e.stopPropagation();
        NEWSBLUR.reader.show_manage_menu('feed', this.$el, {
            feed_id: this.model.get('story_feed_id'),
            from_story_feed_bar: true,
            rightclick: e.which >= 2
        });
        return false;
    },

    mouseenter_feed_manage_icon: function () {
        if (this.$el.offset().top > $(window).height() / 2) {
            this.$el.addClass('NB-hover-inverse');
        }
    },

    mouseleave_feed_manage_icon: function () {
        this.$el.removeClass('NB-hover-inverse');
    },

    show_story_changes: function () {
        NEWSBLUR.assets.fetch_story_changes(this.model.get('story_hash'), !this.model.get('showing_diff'), _.bind(function (data) {
            this.model.set('showing_diff', !this.model.get('showing_diff'));
            this.model.set('story_content', data.story['story_content']);
            NEWSBLUR.app.story_list.fetch_story_locations_in_feed_view();
        }, this), function () {
            console.log(['Failed to fetch story changes']);
        }, this.model.get('showing_hidden_text'));
    },

    refresh_hidden_text: function (changed) {
        if (this.options.text_view) {
            if (this.el.isConnected) this.options.text_view.load_original_text(false);
        } else if (changed) {
            this.render_story_content();
            this.render_header();
        }
    },

    // story_detail_view.js: Text removed by the reader's Hide Text patterns comes back
    // marked like a story change (apps/analyzer/hidden_text.py), and goes away again on
    // the next click. The Text view refetches the article text instead of the story.
    toggle_hidden_text: function () {
        if (this.options.text_view) {
            this.options.text_view.load_original_text(!this.model.get('showing_hidden_original_text'));
            return;
        }

        var show_hidden_text = !this.model.get('showing_hidden_text');
        NEWSBLUR.assets.fetch_story_changes(this.model.get('story_hash'), !!this.model.get('showing_diff'), _.bind(function (data) {
            this.model.set('showing_hidden_text', show_hidden_text);
            this.model.set('story_content', data.story['story_content']);
            this.render_header();
            NEWSBLUR.app.story_list.fetch_story_locations_in_feed_view();
        }, this), function () {
            console.log(['Failed to fetch hidden text']);
        }, show_hidden_text);
    },

    open_feed: function () {
        NEWSBLUR.reader.open_feed(this.model.get('story_feed_id'));
    },

    save_classifier: function (e) {
        var $tag = $(e.currentTarget);
        var classifier_type = $tag.hasClass('NB-feed-story-tag') ? 'tag' : 'author';
        // Clone and strip score icons before reading value
        var $clean = $tag.clone();
        $clean.find('.NB-score-icon, .NB-score-icon-double, .NB-pill-view-classifier').remove();
        var value = classifier_type === 'tag' ? _.string.trim($clean.html()) : _.string.trim($clean.text());
        // Cycle: +1 → -1, -1 → 0, -2 → 0, neutral → +1 (skip super downvote in inline cycle)
        var score = $tag.hasClass('NB-score-1') ? -1 : ($tag.hasClass('NB-score--1') || $tag.hasClass('NB-score--2')) ? 0 : 1;
        var feed_id = this.model.get('story_feed_id');
        var data = {
            'feed_id': feed_id
        };

        if (score == 0) {
            data['remove_like_' + classifier_type] = value;
        } else if (score == 1) {
            data['like_' + classifier_type] = value;
        } else if (score == -1) {
            data['dislike_' + classifier_type] = value;
        }
        this.model.set('visible', true, { silent: true });
        NEWSBLUR.assets.classifiers[feed_id][classifier_type + 's'][value] = score;
        NEWSBLUR.assets.recalculate_story_scores(feed_id, { story_view: this });
        NEWSBLUR.assets.save_classifier(data, function (resp) {
            NEWSBLUR.reader.feed_unread_count(feed_id);
        });

        this.model.trigger('change:intelligence');
        this.preserve_classifier_color(classifier_type, value, score);
    },

    save_url_classifier: function () {
        // Open the Intelligence Trainer instead of toggling inline
        // URL classifiers are complex and benefit from the full trainer interface
        this.open_story_trainer();
    },

    classifier_filter_button_html: function (type, value) {
        if (!type || !value) return '';

        var escaped_type = _.escape(String(type));
        var escaped_value = _.escape(String(value));
        var escaped_label = _.escape(gettext('View matching stories'));
        return '<button type="button" class="NB-pill-view-classifier" ' +
            'title="' + escaped_label + '" aria-label="' + escaped_label + '" ' +
            'data-classifier-type="' + escaped_type + '" ' +
            'data-classifier-value="' + escaped_value + '">' +
            // Same glyph as the trainer rows; defined once in
            // media/js/newsblur/reader/reader_classifier.js.
            NEWSBLUR.ClassifierConstants.MATCHING_STORIES_ICON +
            '</button>';
    },

    show_classifier_filter_tooltip: function (e) {
        var $button = $(e.currentTarget);
        var tooltip = $button.data('NB-classifier-filter-tooltip');
        if (!tooltip) {
            var tooltip_instance = tippy(e.currentTarget, {
                appendTo: this.el,
                arrow: true,
                arrowType: 'round',
                size: 'small',
                duration: 150,
                animation: 'scale',
                trigger: 'manual',
                interactive: false,
                performance: true
            });
            if (tooltip_instance && tooltip_instance.tooltips && tooltip_instance.tooltips.length) {
                tooltip = tooltip_instance.tooltips[0];
                $button.data('NB-classifier-filter-tooltip', tooltip);
            }
        }
        if (tooltip) tooltip.show();
    },

    hide_classifier_filter_tooltip: function (e) {
        var tooltip = $(e.currentTarget).data('NB-classifier-filter-tooltip');
        if (tooltip) tooltip.hide();
    },

    open_classifier_filter_from_pill: function (e) {
        if (e) { e.preventDefault(); e.stopPropagation(); }
        var $trigger = $(e.currentTarget);
        var type = $trigger.attr('data-classifier-type');
        var value = $trigger.attr('data-classifier-value');
        if (!type || !value) return;
        var filter_options = NEWSBLUR.reader.classifier_filter_context_for_matching_view(
            this.model.get('story_feed_id'),
            this.model.get('story_hash')
        );
        filter_options.classifier_scope = 'feed';
        filter_options.origin = 'pill';
        NEWSBLUR.reader.open_classifier_filter(type, value, filter_options);
    },

    open_trainer_from_ai_pill: function () {
        this.open_story_trainer();
    },

    open_story_trainer: function () {
        var feed_id = this.model.get('story_feed_id');
        var options = {};
        if (NEWSBLUR.reader.flags['social_view']) {
            options['social_feed'] = true;
            options['feed_loaded'] = true;
        }
        NEWSBLUR.reader.open_story_trainer(this.model.id, feed_id, options);
    },

    click_sharing_service: function (e) {
        var $sideoption = $(e.currentTarget);
        var service = $sideoption.data('service-name');
        NEWSBLUR.reader.send_story_to_thirdparty(this.model.id, service);

        if (service == 'copyurl' || service == 'copytext') {
            $sideoption.find(".NB-sideoption-title").text(gettext("Copied"));
            setTimeout(function () {
                var label = NEWSBLUR.assets.third_party_sharing_services[service];
                $sideoption.find(".NB-sideoption-title").text(label);
            }, 1500);
        }
    },

    open_email: function () {
        NEWSBLUR.reader.send_story_to_email(this.model);
    },

    toggle_starred: function () {
        // story_detail_view.js opens a phone's saved editor without discarding existing tags or notes.
        // The story toolbar retains its independent save/unsave toggle.
        var save_view = this.sideoptions_view && this.sideoptions_view.save_view;
        if (save_view && NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.active && this.model.get('starred')) {
            save_view.open_as_sheet = true;
            save_view.toggle_feed_story_save_dialog({ resize_open: true });
            return;
        }
        if (save_view) save_view.open_as_sheet = !this.model.get('starred');
        this.model.toggle_starred();
    },

    scroll_to_comments: function () {
        if (_.contains(['list', 'grid', 'magazine'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
            NEWSBLUR.app.story_titles.scroll_to_selected_story(this.model, {
                scroll_to_comments: true,
                scroll_offset: -50
            });
        } else {
            NEWSBLUR.app.story_list.scroll_to_selected_story(this.model, {
                scroll_to_comments: true,
                scroll_offset: -50
            });
        }
    },

    toggle_feed_story_discover_dialog: function (options) {
        if (!this.discover_view) {
            this.discover_view = new NEWSBLUR.Views.DiscoverStoriesView({
                model: this.model,
                el: this.$('.NB-story-content-container'),
                sideoptions_view: this.sideoptions_view
            }).render();
        }

        this.discover_view.toggle_feed_story_discover_dialog(options);
    },

    get_ask_ai_prompt_text: function (question_id, fallback) {
        var prompts = (NEWSBLUR.Globals && NEWSBLUR.Globals.ask_ai_prompts) || [];
        var match = _.find(prompts, function (prompt) {
            return prompt.id === question_id;
        });
        return (match && match.short_text) || fallback;
    },

    mouseenter_sideoption_ask_ai: function () {
        var menu_height = 400;
        if (this.$('.NB-feed-story-ask-ai').offset().top > $(window).height() - menu_height) {
            this.$('.NB-feed-story-ask-ai').addClass('NB-hover-inverse');
        }
    },

    mouseleave_sideoption_ask_ai: function () {
        this.$('.NB-feed-story-ask-ai').removeClass('NB-hover-inverse');
    },

    // ==========
    // = Listen =
    // ==========

    // story_detail_view.js: "playing", "paused" or null, for this story in the media player.
    listen_state: function () {
        var media_player = NEWSBLUR.app.media_player;
        if (!media_player || !media_player.is_listening_to(this.model.get('story_hash'))) return null;
        return media_player.is_playing ? 'playing' : 'paused';
    },

    toggle_listen: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        this.$('.NB-feed-story-listen').tipsy('hide');
        NEWSBLUR.reader.toggle_listen(this.model);
    },

    // story_detail_view.js: The + beside Listen adds this story to Up Next, or takes it out again.
    toggle_listen_queue: function (e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        this.$('.NB-feed-story-listen').tipsy('hide');
        if (NEWSBLUR.app.media_player) NEWSBLUR.app.media_player.toggle_listen_queue(this.model);
    },

    // story_detail_view.js: How long a Free or Premium preview lasts, from the server's Listen usage once the
    // player has it (apps/listen/usage.py SAMPLE_SECONDS), else its current length.
    listen_preview_seconds: function () {
        var usage = NEWSBLUR.app.media_player && NEWSBLUR.app.media_player.listen_usage;
        return (usage && usage.preview_seconds) || 60;
    },

    listen_tooltip: function () {
        if (NEWSBLUR.app.media_player && NEWSBLUR.app.media_player.is_listening_to(this.model.get('story_hash'))) {
            return gettext('Pause or resume reading aloud (y)');
        }
        if (!NEWSBLUR.Globals.is_archive && !NEWSBLUR.Globals.is_pro) {
            var seconds = this.listen_preview_seconds();
            return interpolate(ngettext('Hear the first %(count)s second read aloud. Premium Archive reads whole stories.',
                'Hear the first %(count)s seconds read aloud. Premium Archive reads whole stories.', seconds), { count: seconds }, true);
        }
        return gettext('Read this story aloud (y)');
    },

    // story_detail_view.js: Like Ask AI, the hover opens upward when the button is near the bottom.
    mouseenter_sideoption_listen: function () {
        var $button = this.$('.NB-feed-story-listen');
        var tooltip_height = 80;
        $button.toggleClass('NB-hover-inverse', $button.offset().top > $(window).height() - tooltip_height);
        if (!$button.data('tipsy')) {
            var self = this;
            $button.tipsy({
                trigger: 'manual',
                gravity: function () {
                    return $(this).hasClass('NB-hover-inverse') ? 's' : 'n';
                },
                title: function () {
                    return self.listen_tooltip();
                },
                opacity: 1
            });
        }
        $button.tipsy('show');
    },

    mouseleave_sideoption_listen: function () {
        var $button = this.$('.NB-feed-story-listen');
        $button.removeClass('NB-hover-inverse');
        $button.tipsy('hide');
    },

    attach_listen_handler: function () {
        if (NEWSBLUR.ListenFollowAlong) {
            NEWSBLUR.ListenFollowAlong.attach_view(this);
        }
    },

    click_listen_paragraph: function (e) {
        // story_detail_view.js: Nested mapped blocks each match the delegated selector; only the
        // innermost one handles the click.
        if ($(e.target).closest('.NB-listen-paragraph')[0] !== e.currentTarget) return;
        NEWSBLUR.ListenFollowAlong.handle_click(this, e);
    },

    show_ask_ai_menu: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $button = this.$('.NB-feed-story-ask-ai');
        var $menu = $('.NB-menu-ask-ai-container');

        if ($menu.length && $menu.is(':visible') && $menu.data('story_id') == this.model.id) {
            this.hide_ask_ai_menu();
            return;
        }

        this.hide_ask_ai_menu();

        var questions = [
            {
                id: 'summarize-group',
                text: gettext('Summarize'),
                isGroup: true,
                icon: 'paragraph',
                children: [
                    { id: 'sentence', text: pgettext('summary length', 'Brief'), detail: gettext('One sentence'), icon: 'content-preview-s', level: 'low' },
                    { id: 'bullets', text: pgettext('summary length', 'Medium'), detail: gettext('Bullet points'), icon: 'content-preview-m', level: 'medium' },
                    { id: 'paragraph', text: pgettext('summary length', 'Detailed'), detail: gettext('Full paragraph'), icon: 'content-preview-l', level: 'high' }
                ]
            },
            { id: 'context', text: this.get_ask_ai_prompt_text('context', gettext("What's the context and background?")), icon: 'world' },
            { id: 'people', text: this.get_ask_ai_prompt_text('people', gettext('Identify key people and relationships')), icon: 'subscribers' },
            { id: 'arguments', text: this.get_ask_ai_prompt_text('arguments', gettext('What are the main arguments?')), icon: 'venn' },
            { id: 'factcheck', text: this.get_ask_ai_prompt_text('factcheck', gettext('Fact check this story')), icon: 'search' }
        ];

        var menu_template = _.template('\
            <div class="NB-menu-ask-ai-container <% if (inverse) { %>NB-inverse<% } %>">\
                <div class="NB-menu-ask-ai">\
                    <ul class="NB-menu-ask-ai-options">\
                        <% _.each(questions, function(q) { %>\
                            <% if (q.isGroup) { %>\
                                <li class="NB-menu-ask-ai-group">\
                                    <div class="NB-menu-ask-ai-group-header">\
                                        <img src="/media/img/icons/nouns/<%= q.icon %>.svg" class="NB-menu-ask-ai-icon" />\
                                        <span class="NB-menu-ask-ai-text"><%= q.text %></span>\
                                    </div>\
                                    <div class="NB-menu-ask-ai-segmented-control">\
                                        <% _.each(q.children, function(child) { %>\
                                            <div class="NB-menu-ask-ai-segment NB-menu-ask-ai-level-<%= child.level %>" data-question-id="<%= child.id %>">\
                                                <img src="/media/img/icons/nouns/<%= child.icon %>.svg" class="NB-menu-ask-ai-segment-icon" />\
                                                <div class="NB-menu-ask-ai-segment-content">\
                                                    <span class="NB-menu-ask-ai-segment-text"><%= child.text %></span>\
                                                    <span class="NB-menu-ask-ai-segment-detail"><%= child.detail %></span>\
                                                </div>\
                                            </div>\
                                        <% }) %>\
                                    </div>\
                                </li>\
                            <% } else { %>\
                                <li class="NB-menu-ask-ai-option" data-question-id="<%= q.id %>">\
                                    <img src="/media/img/icons/nouns/<%= q.icon %>.svg" class="NB-menu-ask-ai-icon" />\
                                    <span class="NB-menu-ask-ai-text"><%= q.text %></span>\
                                </li>\
                            <% } %>\
                        <% }) %>\
                    </ul>\
                    <div class="NB-menu-ask-ai-custom-input-wrapper">\
                        <div class="NB-menu-ask-ai-voice-button" title="<%- gettext("Record voice question") %>">\
                            <img src="/media/img/icons/nouns/microphone.svg" class="NB-menu-ask-ai-voice-icon" />\
                            <div class="NB-menu-ask-ai-recording-indicator">\
                                <div class="NB-recording-bar"></div>\
                                <div class="NB-recording-bar"></div>\
                                <div class="NB-recording-bar"></div>\
                                <div class="NB-recording-bar"></div>\
                            </div>\
                        </div>\
                        <input type="text" class="NB-menu-ask-ai-custom-input" placeholder="<%- gettext("Ask a question...") %>" />\
                        <div class="NB-menu-ask-ai-submit-menu NB-disabled">\
                            <div class="NB-menu-ask-ai-custom-submit"><%- gettext("Ask") %></div>\
                            <div class="NB-menu-ask-ai-submit-dropdown-trigger" title="<%- gettext("Choose model") %>">\
                                <span class="NB-dropdown-arrow">▾</span>\
                            </div>\
                            <div class="NB-menu-ask-ai-model-dropdown"></div>\
                        </div>\
                    </div>\
                </div>\
            </div>\
        ');

        var inverse = $button.hasClass('NB-hover-inverse');
        $menu = $(menu_template({
            questions: questions,
            inverse: inverse
        }));

        $menu.data('story_id', this.model.id);
        $menu.data('story_view', this);

        // Populate model dropdown from backend data, with thinking toggle at bottom
        var models = (NEWSBLUR.Globals && NEWSBLUR.Globals.ask_ai_models) || [];
        var dropdown_html = '';
        _.each(models, function (m) {
            dropdown_html += '<div class="NB-model-option" data-model="' + _.escape(m.key) + '">' +
                             '<span class="NB-provider-pill NB-provider-' + _.escape(m.vendor) + '">' +
                             _.escape(m.vendor_display) + '</span> ' +
                             _.escape(m.display_name) + '</div>';
        });
        dropdown_html += '<div class="NB-thinking-toggle-wrapper">' +
            '<div class="NB-thinking-toggle-segmented">' +
                '<div class="NB-thinking-toggle-option NB-thinking-fast NB-selected" data-thinking="false">' +
                    '<img src="/media/img/icons/nouns/lightning-bolt.svg" class="NB-thinking-toggle-icon" />' +
                    '<span>' + _.escape(gettext('Fast')) + '</span>' +
                '</div>' +
                '<div class="NB-thinking-toggle-option NB-thinking-thinking" data-thinking="true">' +
                    '<img src="/media/img/icons/nouns/ai-brain.svg" class="NB-thinking-toggle-icon" />' +
                    '<span>' + _.escape(gettext('Thinking')) + '</span>' +
                '</div>' +
            '</div>' +
        '</div>';
        $menu.find('.NB-menu-ask-ai-model-dropdown').html(dropdown_html);

        // Set model from preference. Legacy keys from before keys became vendor
        // slugs (Aug 2026) still live in saved preferences, and a user who never
        // picked one starts on the first listed model.
        var saved_model = NEWSBLUR.Views.StoryAskAiView.choose_model_key(NEWSBLUR.assets.preference('ask_ai_model'));
        var $submit_menu = $menu.find('.NB-menu-ask-ai-submit-menu');
        $submit_menu.data('model', saved_model);
        $menu.find('.NB-menu-ask-ai-model-dropdown .NB-model-option').removeClass('NB-selected');
        $menu.find('.NB-menu-ask-ai-model-dropdown .NB-model-option[data-model="' + saved_model + '"]').addClass('NB-selected');

        // Set thinking from preference (default to false)
        var saved_thinking = NEWSBLUR.assets.preference('ask_ai_thinking') || false;
        $menu.data('thinking', saved_thinking);
        if (saved_thinking) {
            $menu.find('.NB-menu-ask-ai-model-dropdown .NB-thinking-toggle-option').removeClass('NB-selected');
            $menu.find('.NB-menu-ask-ai-model-dropdown .NB-thinking-toggle-option[data-thinking="true"]').addClass('NB-selected');
        }

        $('body').append($menu);

        var button_offset = $button.offset();
        var button_height = $button.outerHeight();
        var button_width = $button.outerWidth();
        var menu_height = $menu.outerHeight();
        var menu_width = $menu.outerWidth();

        // Calculate centered position relative to button
        var center_left = button_offset.left + (button_width / 2) - (menu_width / 2);

        // Check if menu would go off the right edge of the screen
        var window_width = $(window).width();
        if (center_left + menu_width > window_width) {
            center_left = window_width - menu_width - 10; // 10px padding from edge
        }

        // Check if menu would go off the left edge of the screen
        if (center_left < 10) {
            center_left = 10; // 10px padding from edge
        }

        if (inverse) {
            $menu.css({
                'top': button_offset.top - menu_height,
                'left': center_left
            });
        } else {
            $menu.css({
                'top': button_offset.top + button_height + 5,
                'left': center_left
            });
        }

        $menu.fadeIn(200);

        // Keep button highlighted while menu is open
        $button.addClass('NB-active');

        // Auto-focus the custom question input
        _.delay(function () {
            $menu.find('.NB-menu-ask-ai-custom-input').focus();
        }, 250);

        // Enable/disable Ask button based on input content
        $menu.find('.NB-menu-ask-ai-custom-input').on('input', _.bind(function (ev) {
            var $input = $(ev.currentTarget);
            var $submit_menu = $menu.find('.NB-menu-ask-ai-submit-menu');
            var has_text = $input.val().trim().length > 0;

            if (has_text) {
                $submit_menu.removeClass('NB-disabled');
            } else {
                $submit_menu.addClass('NB-disabled');
            }
        }, this));

        $menu.find('.NB-menu-ask-ai-option, .NB-menu-ask-ai-segment').on('click', _.bind(function (ev) {
            var question_id = $(ev.currentTarget).data('question-id');
            var model = $menu.find('.NB-menu-ask-ai-submit-menu').data('model');
            var thinking = $menu.data('thinking') || false;
            this.handle_ask_ai_question(question_id, model, thinking);
            this.hide_ask_ai_menu();
        }, this));

        // Model dropdown toggle
        $menu.find('.NB-menu-ask-ai-submit-dropdown-trigger').on('click', _.bind(function (ev) {
            ev.preventDefault();
            ev.stopPropagation();
            $menu.find('.NB-menu-ask-ai-submit-menu').toggleClass('NB-dropdown-open');
        }, this));

        // Model selection in dropdown
        $menu.find('.NB-menu-ask-ai-model-dropdown .NB-model-option').on('click', _.bind(function (ev) {
            ev.preventDefault();
            ev.stopPropagation();
            var $option = $(ev.currentTarget);
            var model = $option.data('model');
            var $submit_menu = $menu.find('.NB-menu-ask-ai-submit-menu');

            // Update selected state
            $menu.find('.NB-menu-ask-ai-model-dropdown .NB-model-option').removeClass('NB-selected');
            $option.addClass('NB-selected');

            // Store selected model and save preference
            $submit_menu.data('model', model);
            NEWSBLUR.assets.preference('ask_ai_model', model);

            // Close dropdown
            $submit_menu.removeClass('NB-dropdown-open');
        }, this));

        // Thinking toggle handler
        $menu.find('.NB-menu-ask-ai-model-dropdown .NB-thinking-toggle-option').on('click', _.bind(function (ev) {
            ev.preventDefault();
            ev.stopPropagation();
            var $option = $(ev.currentTarget);
            var thinking = $option.data('thinking') === true || $option.data('thinking') === 'true';

            // Update selected state
            $menu.find('.NB-menu-ask-ai-model-dropdown .NB-thinking-toggle-option').removeClass('NB-selected');
            $option.addClass('NB-selected');

            // Store thinking state and save preference
            $menu.data('thinking', thinking);
            NEWSBLUR.assets.preference('ask_ai_thinking', thinking);
        }, this));

        // Custom question input handlers
        $menu.find('.NB-menu-ask-ai-custom-input').on('keypress', _.bind(function (ev) {
            if (ev.which === 13) {  // Enter key
                ev.preventDefault();
                this.submit_custom_question_from_menu($menu);
            }
        }, this));

        $menu.find('.NB-menu-ask-ai-custom-input').on('keydown', _.bind(function (ev) {
            if (ev.which === 27) {  // Escape key
                ev.preventDefault();
                this.hide_ask_ai_menu();
            }
        }, this));

        $menu.find('.NB-menu-ask-ai-custom-submit').on('click', _.bind(function (ev) {
            ev.preventDefault();
            this.submit_custom_question_from_menu($menu);
        }, this));

        // Voice recording button handler
        $menu.find('.NB-menu-ask-ai-voice-button').on('click', _.bind(function (ev) {
            ev.preventDefault();
            this.start_voice_recording_for_menu($menu);
        }, this));

        $(document).on('click.ask_ai_menu', _.bind(function (ev) {
            if (!$(ev.target).closest('.NB-menu-ask-ai-container, .NB-feed-story-ask-ai').length) {
                this.hide_ask_ai_menu();
            }
        }, this));

        return false;
    },

    hide_ask_ai_menu: function () {
        // Stop any active voice recording before closing
        var $menu = $('.NB-menu-ask-ai-container');
        var recorder = $menu.data('voice_recorder');
        if (recorder) {
            recorder.cleanup();
        }

        $('.NB-feed-story-ask-ai').removeClass('NB-active');
        $menu.fadeOut(100, function () {
            $(this).remove();
        });
        $(document).off('click.ask_ai_menu');
    },

    submit_custom_question_from_menu: function ($menu) {
        var custom_question = $menu.find('.NB-menu-ask-ai-custom-input').val();
        var transcription_error = $menu.data('transcription_error');
        var model = $menu.find('.NB-menu-ask-ai-submit-menu').data('model');
        var thinking = $menu.data('thinking') || false;

        // Allow opening with empty question if there's a transcription error to display
        if ((!custom_question || !custom_question.trim()) && !transcription_error) {
            return;
        }

        NEWSBLUR.reader.open_ask_ai_pane(this.model, 'custom', custom_question, transcription_error, model, thinking);
        this.hide_ask_ai_menu();

        // Clear the stored error
        $menu.removeData('transcription_error');
    },

    handle_ask_ai_question: function (question_id, model, thinking) {
        NEWSBLUR.reader.open_ask_ai_pane(this.model, question_id, null, null, model, thinking);
    },

    start_voice_recording_for_menu: function ($menu) {
        var self = this;
        var $voice_button = $menu.find('.NB-menu-ask-ai-voice-button');
        var $input = $menu.find('.NB-menu-ask-ai-custom-input');
        var $submit_button = $menu.find('.NB-menu-ask-ai-custom-submit');

        // Get or create recorder instance for this menu
        var recorder = $menu.data('voice_recorder');
        if (!recorder) {
            recorder = new NEWSBLUR.VoiceRecorder({
                on_recording_start: function () {
                    $voice_button.addClass('NB-recording');
                    $input.attr('placeholder', gettext('Recording...'));
                    $voice_button.attr('title', gettext('Stop recording'));
                },
                on_recording_stop: function () {
                    $voice_button.removeClass('NB-recording');
                    $voice_button.addClass('NB-transcribing');
                    $input.attr('placeholder', gettext('Transcribing...'));
                    $voice_button.attr('title', gettext('Transcribing audio'));
                },
                on_transcription_start: function () {
                    // Already showing transcribing state
                },
                on_transcription_complete: function (text) {
                    $voice_button.removeClass('NB-transcribing');
                    $voice_button.attr('title', gettext('Record voice question'));
                    $input.attr('placeholder', gettext('Ask a question...'));

                    // Set the transcribed text and submit the question automatically
                    $input.val(text);
                    $submit_button.removeClass('NB-disabled');

                    // Auto-submit the question
                    _.delay(function () {
                        self.submit_custom_question_from_menu($menu);
                    }, 100);
                },
                on_transcription_error: function (error) {
                    $voice_button.removeClass('NB-recording NB-transcribing');
                    $voice_button.attr('title', gettext('Record voice question'));

                    // Check if this is a quota/limit error
                    var is_quota_error = error && (error.includes('limit') || error.includes('used all') || error.includes('reached'));

                    if (is_quota_error) {
                        // Store the error and open Ask AI view to display it
                        $menu.data('transcription_error', error);
                        $input.attr('placeholder', gettext('Quota exceeded'));
                        // Auto-submit to open Ask AI view which will show the full error
                        _.delay(function () {
                            self.submit_custom_question_from_menu($menu);
                        }, 100);
                    } else {
                        // For other errors, show in placeholder
                        $input.attr('placeholder', error || gettext('Error - please try again'));
                    }

                    console.error('Voice transcription error:', error);
                }
            });
            $menu.data('voice_recorder', recorder);
        }

        // Toggle recording
        if (recorder.is_recording) {
            recorder.stop_recording();
        } else {
            recorder.start_recording();
        }
    }


});
