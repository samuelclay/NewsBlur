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
            var stories = r.options.dashboard_stories;
            var context = 'read_context' in stories ? stories.read_context : 'feed';
            if (!options || !('read_context' in options) || options.read_context === context) {
                stories.set_story_read_status(story_hash, read_status, options);
            }
        });
    },

    redraw: function () {
        this.rivers.forEach(function (r) { return r.redraw(); });
    }


});
