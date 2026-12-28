NEWSBLUR.Views.TextTabView = Backbone.View.extend({

    events: {
        "click .NB-text-view-premium-only a": function (e) {
            e.preventDefault();
            NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'text-view' });
        }
    },

    initialize: function () {
        _.bindAll(this, 'render', 'error');
        this.text_fetch_generation = 0;

        if (this.collection) {
            this.collection.bind('change:selected', this.select_story, this);
        }
    },

    destroy: function () {
        this.remove();
    },

    // ===========
    // = Actions =
    // ===========

    fetch_and_render: function (story, is_temporary, options) {
        options = options || {};
        if (!story) story = NEWSBLUR.reader.active_story;
        if (!story && is_temporary) {
            NEWSBLUR.reader.show_next_story(1);
            story = NEWSBLUR.reader.active_story;
        }
        if (!story) return;

        if (is_temporary && _.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout'))) {
            // text_tab_view.js: options.slide comes from Shift+Enter, a choice made by hand, so reader.js
            // position_story_pane slides over. Listen following along passes nothing and jumps.
            NEWSBLUR.reader.switch_taskbar_view('text', {
                skip_save_type: is_temporary ? 'text' : false,
                slide: options.slide
            });
        }

        if (this.story == story) return;

        this.story = story;
        this.story_detail = new NEWSBLUR.Views.StoryDetailView({
            model: this.story,
            collection: this.story.collection,
            show_feed_title: true,
            skip_content: true,
            text_view: this,
            tagName: 'div',
            inline_story_title: this.options.inline_story_title
        }).render();
        this.$el.html(this.story_detail.el);
        this.$el.scrollTop(0);
        this.story_detail.attach_handlers();
        this.show_loading();
        this.load_original_text(false);

        return this;
    },

    // assetmodel.js cancels the previous article request. A Hide Text save can replace
    // the initial load, so every response must finish the same loading and error handling.
    load_original_text: function (show_hidden_text) {
        this.text_fetch_generation = (this.text_fetch_generation || 0) + 1;
        var generation = this.text_fetch_generation;
        var self = this;
        NEWSBLUR.assets.fetch_original_text(
            this.story.get('story_hash'),
            function (data) {
                if (generation !== self.text_fetch_generation) return;
                self.render(data);
            },
            function () {
                if (generation !== self.text_fetch_generation) return;
                self.error();
            },
            { show_hidden_text: show_hidden_text }
        );
    },

    cancel_fetch: function () {
        // text_tab_view.js cancels an in-flight Text View fetch and returns to Story view cleanly.
        this.text_fetch_generation = (this.text_fetch_generation || 0) + 1;
        this.story = null;
        this.hide_loading();
        if (NEWSBLUR.reader && NEWSBLUR.reader.story_view === 'text') {
            NEWSBLUR.reader.switch_taskbar_view('feed', { skip_save_type: 'feed' });
        }
    },

    render: function (data) {
        if (!this.story) return;

        if (data && (data.story_id != this.story.get('id') ||
            data.feed_id != this.story.get('story_feed_id'))) {
            return;
        }

        this.hide_loading();
        var $content = this.$('.NB-feed-story-content');

        // apps/rss_feeds/views.py can return an empty article with a working reveal link.
        if (!this.story.get('original_text') && !this.story.get('original_text_has_hidden_text')) {
            this.error();
        } else {
            $content.html(this.story.original_text());
            // story_detail_view.js adds or removes the reveal link when a rule changes, and
            // render_header marks the lead image again in the new text.
            this.story_detail.render_header();
            this.story_detail.attach_handlers();
            this.resize_starred_tags();
        }
        $content.css('opacity', 0);
        $content.show();
        $content.animate({
            'opacity': 1
        }, {
            duration: 250,
            queue: false
        });

        if (!NEWSBLUR.Globals.is_premium) {
            this.append_premium_only_notification();
        }
    },

    unload: function () {
        this.text_fetch_generation = (this.text_fetch_generation || 0) + 1;
        this.story = null;
        this.$el.empty();
        this.hide_loading();
    },

    show_loading: function () {
        if (NEWSBLUR.app && NEWSBLUR.app.taskbar_info && NEWSBLUR.app.taskbar_info.hide_stories_error) {
            NEWSBLUR.app.taskbar_info.hide_stories_error();
        }
        if (NEWSBLUR.ReaderToast) {
            // text_tab_view.js presents Text View extraction in the unified 6F Top Band-Strip card with Cancel.
            var permalink = this.story && this.story.get('story_permalink');
            var self = this;
            NEWSBLUR.ReaderToast.show({
                title: gettext("Fetching text"),
                subtitle: NEWSBLUR.ReaderToast.host_subtitle(permalink, gettext("Text")),
                style: 'loading',
                owner: 'text',
                accent_color: NEWSBLUR.ReaderToast.feed_accent_color(this.story),
                on_cancel: function () {
                    self.cancel_fetch();
                },
                auto_dismiss_ms: 0
            });
            return;
        }
        if (NEWSBLUR.app && NEWSBLUR.app.taskbar_info && NEWSBLUR.app.taskbar_info.show_stories_progress_bar) {
            NEWSBLUR.app.taskbar_info.show_stories_progress_bar(10, gettext("Fetching text"));
        }
    },

    hide_loading: function () {
        if (NEWSBLUR.ReaderToast) {
            NEWSBLUR.ReaderToast.hide({ only_if_loading: true, owner: 'text' });
            return;
        }
        if (NEWSBLUR.app && NEWSBLUR.app.taskbar_info && NEWSBLUR.app.taskbar_info.hide_stories_progress_bar) {
            NEWSBLUR.app.taskbar_info.hide_stories_progress_bar();
        }
    },

    error: function () {
        if (!this.story) return;
        this.hide_loading();
        if (NEWSBLUR.ReaderToast) {
            var permalink = this.story && this.story.get('story_permalink');
            NEWSBLUR.ReaderToast.show({
                title: gettext("Sorry, the story's text<br />could not be extracted."),
                subtitle: NEWSBLUR.ReaderToast.host_subtitle(permalink, null),
                style: 'error',
                shows_dismiss: true,
                auto_dismiss_ms: 3600
            });
        } else if (NEWSBLUR.app && NEWSBLUR.app.taskbar_info) {
            NEWSBLUR.app.taskbar_info.show_stories_error({}, gettext("Sorry, the story\'s text<br />could not be extracted."));
        }

        var $content = this.$('.NB-feed-story-content');
        $content.html(this.story.story_content());
        this.story_detail.mark_lead_image();
        this.story_detail.attach_handlers();
    },

    append_premium_only_notification: function () {
        var $content = this.$('.NB-feed-story-content');
        // text_tab_view.js: One translated sentence; %(icon)s is the Text view icon and the
        // link markers wrap the upgrade link.
        var $notice_text = $.make('div', { className: 'NB-feed-story-premium-only-text' });
        $notice_text.html(interpolate(_.escape(gettext('The full %(icon)s Text view is a %(link_start)spremium feature%(link_end)s.')), {
            icon: '<img src="' + _.escape(NEWSBLUR.Globals['MEDIA_URL'] + 'img/icons/circular/nav_story_text_active.png') + '">',
            link_start: '<a href="#" class="NB-splash-link">',
            link_end: '</a>'
        }, true));
        var $notice = $.make('div', { className: 'NB-text-view-premium-only' }, [
            $.make('div', { className: 'NB-feed-story-premium-only-divider' }),
            $notice_text
        ]);

        $notice.hide();
        this.$('.NB-feed-story-premium-only').remove();
        $content.after($notice);
        this.$el.addClass('NB-premium-only');

        $notice.css('opacity', 0);
        $notice.show();
        $notice.animate({ 'opacity': 1 }, { 'duration': 250, 'queue': false });
    },

    show_explainer_single_story_mode: function () {
        var $empty = $.make("div", { className: "NB-story-list-empty" }, [
            $.make('div', { className: 'NB-world' }),
            gettext('Select a story to read')
        ]);

        this.$(".NB-story-list-empty").remove();
        this.$el.append($empty);
    },

    resize_starred_tags: function () {
        if (this.story.get('starred')) {
            this.story_detail.save_view.reset_height({ immediate: true });
        }
    },


    // ==========
    // = Events =
    // ==========

    select_story: function (story, selected) {
        if (!selected) return;

        // this.hide_loading(); // Not sure why this is here?

        if ((NEWSBLUR.reader.story_view == 'text' &&
            _.contains(['split', 'full'], NEWSBLUR.assets.view_setting(NEWSBLUR.reader.active_feed, 'layout')))) {
            if (NEWSBLUR.reader.flags['temporary_story_view']) {
                NEWSBLUR.reader.switch_to_correct_view();
            }
            this.fetch_and_render(story);
        }
    }

});
