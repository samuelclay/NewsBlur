NEWSBLUR.Views.ReaderTaskbarInfo = Backbone.View.extend({

    className: 'NB-taskbar-info',

    initialize: function () {
        _.bindAll(this, 'show_stories_error');
    },

    render: function () {
        NEWSBLUR.reader.$s.$story_taskbar.find('.NB-taskbar-view').after(this.$el);
        return this;
    },

    center: function (force) {
        var count_width = this.$el.children().outerWidth(true) || 0;
        var available_width = this.$el.width();

        if (!force && count_width > 0 && count_width + 12 > available_width) {
            this.$el.children().hide();
        } else {
            this.$el.children().show();
        }
    },

    // =================
    // = Story loading =
    // =================

    show_stories_progress_bar: function (feeds_loading, message) {
        message = message || gettext("Fetching stories");
        if (NEWSBLUR.ReaderToast) {
            // reader_taskbar_info.js routes story-list loading into the unified 6F Top Band-Strip card.
            var accent = NEWSBLUR.ReaderToast.feed_accent_color(NEWSBLUR.reader && NEWSBLUR.reader.active_feed);
            NEWSBLUR.ReaderToast.show({
                title: message,
                style: 'loading',
                owner: 'stories',
                accent_color: accent,
                auto_dismiss_ms: 0
            });
            return;
        }
        var $progress = $.make('div', { className: 'NB-river-progress' }, [
            $.make('div', { className: 'NB-river-progress-text' }),
            $.make('div', { className: 'NB-river-progress-bar' })
        ]).css({ 'opacity': 0 });

        this.$el.html($progress);
        this.center();

        $progress.animate({ 'opacity': 1 }, { 'duration': 500, 'queue': false });

        var $bar = $('.NB-river-progress-bar', $progress);
        var unreads;
        if (feeds_loading) unreads = feeds_loading;
        else unreads = NEWSBLUR.reader.get_total_unread_count(false) / 10;
        NEWSBLUR.reader.animate_progress_bar($bar, unreads / 10);

        $('.NB-river-progress-text', $progress).text(message);
    },

    hide_stories_progress_bar: function (callback) {
        if (NEWSBLUR.ReaderToast) {
            NEWSBLUR.ReaderToast.hide({ only_if_loading: true, owner: 'stories' });
        }
        var $progress = this.$('.NB-river-progress');
        if (!$progress.length) {
            if (callback) callback();
            return;
        }
        $progress.stop().animate({ 'opacity': 0 }, {
            'duration': 250,
            'queue': false,
            'complete': function () {
                $progress.remove();
                if (callback) callback();
            }
        });
    },

    show_stories_error: function (data, message) {
        NEWSBLUR.log(["show_stories_error", data]);
        this.hide_stories_progress_bar();
        if (NEWSBLUR.app.mobile) NEWSBLUR.app.mobile.stories_failed();

        NEWSBLUR.app.original_tab_view.iframe_not_busting();

        if (!message || message == 'error') {
            message = gettext("Oh no! <br> There was an error!");
        }

        if (data && data.status) {
            if (data.status == 502) {
                message = gettext("NewsBlur is down right now. <br> Try again soon.");
            } else if (data.status == 503) {
                message = gettext("NewsBlur is in maintenance mode. <br> Try again soon.");
                this.show_maintenance_page();
            } else if (data.status == 429) {
                message = gettext("You're being rate limited.<br> Try again soon, but not too soon.");
            }
            NEWSBLUR.assets.stories.no_more_stories = true;
            NEWSBLUR.app.story_titles.end_loading();
            NEWSBLUR.app.story_list.end_loading();
        }

        if (NEWSBLUR.ReaderToast) {
            // reader_taskbar_info.js routes story-list and server errors into the unified 6F Top Band-Strip card.
            NEWSBLUR.ReaderToast.show({
                title: message,
                style: 'error',
                owner: 'stories',
                shows_dismiss: true,
                auto_dismiss_ms: 0
            });
            return;
        }

        var type = data.proxied_https ? 'proxy' : 'feed';
        var $error = $.make('div', { className: 'NB-feed-error NB-feed-error-type-' + type }, [
            $.make('div', { className: 'NB-feed-error-icon' }),
            $.make('div', { className: 'NB-feed-error-text' }, message)
        ]).css({ 'opacity': 0 });

        this.$el.html($error);
        this.center(true);

        $error.animate({ 'opacity': 1 }, { 'duration': 500, 'queue': false });
    },

    hide_stories_error: function () {
        if (NEWSBLUR.ReaderToast && NEWSBLUR.ReaderToast.current_style === 'error') {
            NEWSBLUR.ReaderToast.hide();
        }
        var $error = this.$('.NB-feed-error');
        $error.animate({ 'opacity': 0 }, {
            'duration': 250,
            'queue': false,
            'complete': function () {
                $error.remove();
            }
        });
    },

    show_maintenance_page: function () {
        NEWSBLUR.reader.switch_taskbar_view('page', { skip_save_type: 'maintenance' });
    }

});
