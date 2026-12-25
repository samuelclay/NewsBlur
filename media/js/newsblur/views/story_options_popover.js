// story_options_popover.js: the Style menu, opened from the taskbar under the story. Every control in
// it is described and drawn by NEWSBLUR.Appearance (views/appearance_popover.js, area "detail"); this
// file opens the menu and holds what changing the older settings has to do beyond saving them
// (resizing panes, redrawing the grid), which the description names with `update`.

NEWSBLUR.StoryOptionsPopover = NEWSBLUR.ReaderPopover.extend({

    className: "NB-style-popover NB-appearance-popover",

    options: {
        'width': 470,
        'anchor': '.NB-taskbar-options',
        'placement': 'top right',
        'offset': {
            top: 12,
            left: -64
        },
        'overlay_bottom': true,
        'popover_class': 'NB-style-popover-container NB-appearance-popover-container'
    },

    events: {
        "click .NB-premium-link": "open_premium_modal"
    },

    initialize: function (options) {
        this.options = _.extend({ area: 'detail' }, this.options, options);
        this.view_layout = this.options.view_layout || null;
        NEWSBLUR.ReaderPopover.prototype.initialize.call(this, this.options);
        this.model = NEWSBLUR.assets;
        NEWSBLUR.Appearance.active_popover = this;
        this.render();
        NEWSBLUR.reader.$s.$taskbar_options.addClass('NB-active');
    },

    close: function () {
        if (NEWSBLUR.Appearance.active_popover === this) {
            NEWSBLUR.Appearance.active_popover = null;
        }
        NEWSBLUR.reader.$s.$taskbar_options.removeClass('NB-active');
        NEWSBLUR.ReaderPopover.prototype.close.apply(this, arguments);
    },

    render: function () {
        this.$el.empty().append(NEWSBLUR.Appearance.heading('detail', this));
        NEWSBLUR.Appearance.attach(this.$el, 'detail', this);
        this.options.width = NEWSBLUR.Appearance.fit_width(this.$el);
        NEWSBLUR.ReaderPopover.prototype.render.call(this);
        NEWSBLUR.Appearance.settle_width(this);
        return this;
    },

    // story_options_popover.js: keep Full/Split layout switches inside the open Story popover,
    // and hand off List/Magazine/Grid switches to AppearancePopover at the same taskbar anchor.
    switch_area: function (area_name, view_layout, focus_view) {
        if (!this.$popover) return;
        this.view_layout = view_layout || null;
        if (area_name != 'detail') {
            var anchor = this.anchor();
            var where = anchor && anchor.is('.NB-taskbar-options') ?
                NEWSBLUR.Appearance.taskbar_popover_options(anchor) :
                _.pick(this.options, 'anchor', 'placement', 'offset', 'overlay_top', 'overlay_bottom');
            this.close(function () {
                NEWSBLUR.AppearancePopover.create(_.extend({ area: area_name, view_layout: view_layout }, where));
                if (focus_view) NEWSBLUR.Appearance.focus_menu(true);
            });
            return;
        }
        var $content = this.$popover.find('.popover-content');
        this.$el.empty().append(NEWSBLUR.Appearance.heading('detail', this));
        NEWSBLUR.Appearance.attach(this.$el, 'detail', this);
        this.$popover.removeClass('NB-popover-scroll');
        $content.css('max-height', '');
        this.options.width = NEWSBLUR.Appearance.fit_width(this.$el);
        $content.empty().append(this.$el);
        this.$popover.width(this.options.width);
        var $anchor = this.anchor();
        if ($anchor && $anchor.length) {
            if ($anchor.is('.NB-taskbar-options')) {
                this.options.offset = NEWSBLUR.Appearance.taskbar_popover_options($anchor).offset;
            }
            this.$popover.align($anchor, this.options.placement, this.options.offset);
            NEWSBLUR.utils.mirror_aligned_element(this.$popover, $anchor);
            NEWSBLUR.Appearance.settle_width(this);
        }
        this.check_height();
        NEWSBLUR.reader.$s.$taskbar_options.addClass('NB-active');
        if (focus_view) NEWSBLUR.Appearance.focus_menu(true);
    },

    // ===========
    // = Updates =
    // ===========

    update_font_family: function (setting) {
        NEWSBLUR.assets.preference('story_styling', setting);
        NEWSBLUR.reader.apply_story_styling();
    },

    update_story_font_size: function (setting) {
        NEWSBLUR.assets.preference('story_size', setting);
        NEWSBLUR.reader.apply_story_styling();
    },

    update_line_spacing: function (setting) {
        NEWSBLUR.assets.preference('story_line_spacing', setting);
        NEWSBLUR.reader.apply_story_styling();
    },

    update_story_titles_pane: function (setting) {
        var old_anchor = NEWSBLUR.assets.preference('story_pane_anchor');
        if (setting == old_anchor) return;
        var pane_size = NEWSBLUR.assets.preference('story_titles_pane_size');

        if (setting == 'west' && _.contains(['north', 'south'], old_anchor)) {
            // Moving from top to side
            pane_size *= 2;
        } else if (_.contains(['north', 'south'], setting) && old_anchor == 'west') {
            // Moving from side to top
            pane_size /= 2;
        }
        NEWSBLUR.assets.preference('story_pane_anchor', setting);
        NEWSBLUR.assets.preference('story_titles_pane_size', pane_size);
        NEWSBLUR.reader.apply_resizable_layout({ right_side: true });
        NEWSBLUR.app.story_titles.render();
        // story_options_popover.js: keep any open appearance popover marked and aligned after moving the titles pane.
        var popover = NEWSBLUR.Appearance && NEWSBLUR.Appearance.active_popover;
        if (popover && popover._open && popover.$el) {
            NEWSBLUR.Appearance.mark(popover.$el, popover.options.area);
            NEWSBLUR.Appearance.align_menu(popover);
            _.defer(function () {
                if (popover._open && popover.$popover && popover.$popover.is(':visible')) {
                    NEWSBLUR.Appearance.align_menu(popover);
                }
            });
        }
    },

    update_story_position: function (setting) {
        NEWSBLUR.assets.preference('story_position', setting);
        NEWSBLUR.reader.add_body_classes();
    },

    update_single_story: function (setting) {
        if (NEWSBLUR.assets.preference('feed_view_single_story') == setting) return;
        var reader = NEWSBLUR.reader;
        var list = NEWSBLUR.app.story_list;
        var story = reader.active_story;
        var view = story && story.get('selected') && story.story_view;
        if (view && view.el.parentNode !== list.el) view = null;
        var offset = view && reader.$s.$feed_scroll[0].getBoundingClientRect().top - view.el.getBoundingClientRect().top;

        // Keep the current article in story_list_view.js. Deferring resize lets the
        // scroll event from rebuilding the list select and mark another story read.
        NEWSBLUR.assets.preference('feed_view_single_story', setting);
        list.render({ keep_view: view });
        // reader.js only updates the Feed display mode on resize when Feed is open.
        // A hidden last story looks like the end of the list to story_list_view.js.
        if (_.contains(['split', 'full'], reader.story_layout) && reader.story_pane_view_for_resize() !== 'feed') {
            list.show_stories_preference_in_feed_view();
        }
        reader.resize_window();
        if (view) list.scroll_to_selected_story(story, { immediate: true, scroll_offset: Math.max(0, offset) });
    },

    open_premium_modal: function (e) {
        this.close(e, function () {
            NEWSBLUR.reader.open_premium_upgrade_modal();
        });
    }


});
