NEWSBLUR.Models.StarredFeed = Backbone.Model.extend({

    initialize: function () {
        this.set('feed_title', this.get('tag'));
        if (this.get('is_highlights')) {
            this.set('feed_title', gettext("Highlights"));
        }
        this.views = [];
    },

    is_social: function () {
        return false;
    },

    is_feed: function () {
        return false;
    },

    is_starred: function () {
        return true;
    },

    is_search: function () {
        return false;
    },

    unread_counts: function () {
        return {
            ps: this.get('count') || 0,
            nt: 0,
            ng: 0
        };
    },

    tag_slug: function () {
        if (this.get('is_highlights')) {
            return "-highlights";
        }
        return Inflector.sluggify(this.get('tag') || '');
    }

});

NEWSBLUR.Collections.StarredFeeds = Backbone.Collection.extend({

    model: NEWSBLUR.Models.StarredFeed,

    initialize: function () {
        this._feeds_by_id = null;
        this.bind('reset change:feed_id', this.invalidate_feed_index, this);
        this.bind('add', this.index_feed, this);
        this.bind('remove', this.unindex_feed, this);
    },

    reset: function (models, options) {
        this._feeds_by_id = null;
        return Backbone.Collection.prototype.reset.call(this, models, options);
    },

    // starred_counts.js: index saved feed counts by feed_id so Feed.unread_counts and sidebar rows
    // do not linearly scan starred_feeds for every subscription on render and count updates.
    invalidate_feed_index: function () {
        this._feeds_by_id = null;
    },

    rebuild_feed_index: function () {
        var index = {};
        this.each(function (feed) {
            var feed_id = feed.get('feed_id');
            if (feed_id != null && feed_id !== '' && !Object.prototype.hasOwnProperty.call(index, feed_id)) {
                index[feed_id] = feed;
            }
        });
        this._feeds_by_id = index;
    },

    index_feed: function (feed) {
        if (!this._feeds_by_id) return;
        var feed_id = feed.get('feed_id');
        if (feed_id != null && feed_id !== '' && !Object.prototype.hasOwnProperty.call(this._feeds_by_id, feed_id)) {
            this._feeds_by_id[feed_id] = feed;
        }
    },

    unindex_feed: function (feed) {
        if (!this._feeds_by_id) return;
        var feed_id = feed.get('feed_id');
        if (feed_id != null && feed_id !== '' && this._feeds_by_id[feed_id] === feed) {
            this._feeds_by_id = null;
        }
    },

    parse: function (models) {
        _.each(models, function (feed) {
            if (feed.is_highlights) {
                feed.id = 'starred-highlights';
            } else {
                feed.id = 'starred:' + (feed.tag || feed.feed_id);
            }
            // feed.selected = false;
            feed.ps = feed.count;
        });
        return models;
    },

    comparator: function (a, b) {
        // starred_counts.js: Always pin Highlights first under Saved Stories.
        var a_highlights = !!a.get('is_highlights');
        var b_highlights = !!b.get('is_highlights');
        if (a_highlights !== b_highlights) return a_highlights ? -1 : 1;

        var sort_order = NEWSBLUR.reader.model.preference('feed_order');
        var title_a = a.get('feed_title') || '';
        var title_b = b.get('feed_title') || '';
        title_a = title_a.toLowerCase();
        title_b = title_b.toLowerCase();

        if (sort_order == 'MOSTUSED') {
            var opens_a = a.get('count');
            var opens_b = b.get('count');
            if (opens_a > opens_b) return -1;
            if (opens_a < opens_b) return 1;
        }

        // if (!sort_order || sort_order == 'ALPHABETICAL')
        if (title_a > title_b) return 1;
        else if (title_a < title_b) return -1;
        return 0;
    },

    selected: function () {
        return this.detect(function (feed) { return feed.get('selected'); });
    },

    deselect: function () {
        this.chain().select(function (feed) {
            return feed.get('selected');
        }).each(function (feed) {
            feed.set('selected', false);
        });
    },

    all_tags: function () {
        return this.pluck('tag');
    },

    get_feed: function (feed_id) {
        if (feed_id == null || feed_id === '') return undefined;
        if (!this._feeds_by_id) this.rebuild_feed_index();
        return Object.prototype.hasOwnProperty.call(this._feeds_by_id, feed_id) ?
            this._feeds_by_id[feed_id] : undefined;
    }

});
