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
        this.options = _.extend({}, this.options, options);
        NEWSBLUR.ReaderPopover.prototype.initialize.call(this, this.options);
        this.model = NEWSBLUR.assets;
        this.render();
        NEWSBLUR.reader.$s.$taskbar_options.addClass('NB-active');
    },

    close: function () {
        NEWSBLUR.reader.$s.$taskbar_options.removeClass('NB-active');
        NEWSBLUR.ReaderPopover.prototype.close.apply(this, arguments);
    },

    render: function () {
        this.$el.empty().append(NEWSBLUR.Appearance.heading('detail', this));
        NEWSBLUR.Appearance.attach(this.$el, 'detail');
        this.options.width = NEWSBLUR.Appearance.fit_width(this.$el);
        NEWSBLUR.ReaderPopover.prototype.render.call(this);
        NEWSBLUR.Appearance.settle_width(this);
        return this;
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
    },

    update_story_position: function (setting) {
        NEWSBLUR.assets.preference('story_position', setting);
        NEWSBLUR.reader.add_body_classes();
    },

    update_single_story: function (setting) {
        NEWSBLUR.assets.preference('feed_view_single_story', setting);
        NEWSBLUR.app.story_list.render();
        _.defer(function () {
            NEWSBLUR.reader.resize_window();
            if (NEWSBLUR.reader.active_story) {
                NEWSBLUR.reader.active_story.set('selected', false).set('selected', true);
            }
        });
    },

    update_grid_columns: function (setting) {
        NEWSBLUR.assets.preference('grid_columns', setting);
        NEWSBLUR.app.story_list.render();
        _.defer(function () {
            NEWSBLUR.app.story_titles.override_grid();
            NEWSBLUR.reader.resize_window();
        });
    },

    update_grid_height: function (setting) {
        NEWSBLUR.assets.preference('grid_height', setting);
        NEWSBLUR.app.story_list.render();
        _.defer(function () {
            NEWSBLUR.app.story_titles.override_grid();
            NEWSBLUR.reader.resize_window();
        });
    },

    open_premium_modal: function (e) {
        this.close(e, function () {
            NEWSBLUR.reader.open_premium_upgrade_modal();
        });
    }


});
