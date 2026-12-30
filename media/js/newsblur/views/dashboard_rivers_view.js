NEWSBLUR.Views.DashboardRivers = Backbone.View.extend({

    el: ".NB-dashboard-rivers",

    options: {
        side: 'left'
    },

    initialize: function () {
        var side = this.options.side;
        this.setElement($(".NB-dashboard-rivers-" + side));
        this.$el.empty();
        this.rivers = NEWSBLUR.assets.dashboard_rivers.side(side).map(_.bind(function (river, r) {
            var river_view = new NEWSBLUR.Views.DashboardRiver({
                dashboard_stories: new NEWSBLUR.Collections.Stories({ dashboard_river_id: river.get('river_id') }),
                model: river
            });
            // console.log(['Adding river', side, river.get('river_id'), river_view, river_view.$el, this.$el])
            this.$el.append(river_view.$el);

            return river_view;
        }, this));

        return this;
    },

    load_all_stories: function () {
        this.rivers.forEach(function (r) { return r.load_stories(); });
    },

    new_story: function (story_hash, timestamp) {
        this.rivers.forEach(function (r) { r.new_story(story_hash, timestamp); });
    },

    set_story_read_status: function (story_hash, read_status, options) {
        this.rivers.forEach(function (r) {
            r.options.dashboard_stories.set_story_read_status(story_hash, read_status, options, 'feed');
        });
    },

    // dashboard_rivers_view.js: each river's stories, for a teammate's read heard as it happens to name the reader
    // on every loaded copy of a team story (reader.js heard_team_reader).
    story_lists: function () {
        return this.rivers.map(function (r) { return r.options.dashboard_stories; });
    },

    redraw: function () {
        this.rivers.forEach(function (r) { return r.redraw(); });
    }


});
