NEWSBLUR.Views.FeedNotificationView = Backbone.View.extend({

    events: {
        "click .NB-feed-notification-filter-unread": "toggle_unread",
        "click .NB-feed-notification-filter-focus": "toggle_focus",
        "click .NB-feed-notification-email": "toggle_email",
        "click .NB-feed-notification-ios": "toggle_ios",
        "click .NB-feed-notification-android": "toggle_android",
        "click .NB-feed-notification-web": "toggle_web"
    },

    initialize: function (m) {
    },

    render: function () {
        var feed = this.model;
        var channel_icons = NEWSBLUR.Views.ClassifierNotificationPopover.CHANNEL_ICONS;
        var $feed = $(_.template('<div class="NB-feed-notification <% if (selected) { %>selected<% } %>">\
            <div class="NB-feed-notification-controls">\
                <ul class="segmented-control NB-feed-notification-filter">\
                    <li class="NB-feed-notification-filter-unread <% if (!is_focus) { %>NB-active<% } %>" role="button">\
                        <div class="NB-unread-icon"></div>\
                        <%- gettext("Unread stories") %>\
                    </li>\
                    <li class="NB-feed-notification-filter-focus  <% if (is_focus) { %>NB-active<% } %>" role="button">\
                        <div class="NB-focus-icon"></div>\
                        <%- gettext("Focus") %>\
                    </li>\
                </ul>\
                <ul class="segmented-control NB-feed-notification-types">\
                    <li class="NB-feed-notification-option NB-feed-notification-email NB-notification-channel-option <% if (is_email) { %>NB-active<% } %>" role="button"><span class="NB-notification-channel-icon NB-notification-channel-email" aria-hidden="true"><%= channel_icons.email %></span><span class="NB-notification-channel-label"><%- channel_labels.email %></span></li>\
                    <li class="NB-feed-notification-option NB-feed-notification-web NB-notification-channel-option <% if (is_web) { %>NB-active<% } %>" role="button"><span class="NB-notification-channel-icon NB-notification-channel-web" aria-hidden="true"><%= channel_icons.web %></span><span class="NB-notification-channel-label"><%- channel_labels.web %></span></li>\
                    <li class="NB-feed-notification-option NB-feed-notification-ios NB-notification-channel-option <% if (is_ios) { %>NB-active<% } %>" role="button"><span class="NB-notification-channel-icon NB-notification-channel-ios" aria-hidden="true"><%= channel_icons.ios %></span><span class="NB-notification-channel-label"><%- channel_labels.ios %></span></li>\
                    <li class="NB-feed-notification-option NB-feed-notification-android NB-notification-channel-option <% if (is_android) { %>NB-active<% } %>" role="button"><span class="NB-notification-channel-icon NB-notification-channel-android" aria-hidden="true"><%= channel_icons.android %></span><span class="NB-notification-channel-label"><%- channel_labels.android %></span></li>\
                </ul>\
            </div>\
            <% if (!popover) { %>\
                <%= $.favicon_html(feed, { image_class: "NB-feed-icon", emoji_class: "NB-feed-icon NB-feed-emoji", colored_class: "NB-feed-icon NB-feed-icon-colored" }) %>\
                <div class="NB-feed-title"><%- NEWSBLUR.text_utils.decode_entities(feed.get("feed_title")) %></div>\
                <div class="NB-feed-frequency-icon"></div>\
                <div class="NB-feed-frequency"><%= frequency %></div>\
            <% } %>\
        </div>\
        ', {
            feed: feed,
            selected: this.options.selected,
            popover: this.options.popover,
            frequency: feed && this.frequency(feed.get('average_stories_per_month')),
            frequency_count: this.frequency_count(),
            is_email: _.contains(feed.get('notification_types'), 'email'),
            is_ios: _.contains(feed.get('notification_types'), 'ios'),
            is_android: _.contains(feed.get('notification_types'), 'android'),
            is_web: _.contains(feed.get('notification_types'), 'web'),
            is_focus: feed.get('notification_filter') == 'focus',
            channel_icons: channel_icons,
            // iOS and Android are platform names, so only Email and Web are translated.
            channel_labels: {
                email: gettext("Email"),
                web: gettext("Web"),
                ios: "iOS",
                android: "Android"
            }
        }));

        this.$el.replaceWith($feed);
        this.setElement($feed);

        return this;
    },

    frequency: function (count) {
        if (count == 0) {
            return gettext("No stories published last month");
        } else if (count < 30) {
            return interpolate(ngettext("%(count)s story per month", "%(count)s stories per month", count), { count: Inflector.commas(count) }, true);
        } else if (count >= 30) {
            var per_day = Math.round(count / 30.0);
            return interpolate(ngettext("%(count)s story per day", "%(count)s stories per day", per_day), { count: Inflector.commas(per_day) }, true);
        }
    },

    frequency_count: function () {
        var freq = this.model.get('notification_frequency');
        var story_count = this.model.get('stories_per_month') / 30.0;

        if (!freq) freq = 0;
        if (freq == 0) {
            return interpolate(ngettext("%(count)s story", "%(count)s stories", Math.ceil(story_count)), { count: Inflector.commas(Math.ceil(story_count)) }, true);
        } else if (freq < 24) {
            return interpolate(ngettext("%(count)s story", "%(count)s stories", Math.ceil(story_count)), { count: Inflector.commas(Math.ceil(story_count)) }, true);
        } else if (freq >= 24) {
            return interpolate(ngettext("%(count)s story", "%(count)s stories", story_count), { count: Inflector.commas(story_count) }, true);
        }
    },

    // ==========
    // = Events =
    // ==========

    toggle_email: function () {
        this.toggle_type('email');
    },

    toggle_ios: function () {
        this.toggle_type('ios');
    },

    toggle_android: function () {
        this.toggle_type('android');
    },

    toggle_web: function () {
        this.toggle_type('web');
    },

    toggle_type: function (type) {
        var notification_types = this.model.get('notification_types') || [];
        var is_type = _.contains(notification_types, type);
        if (is_type) {
            notification_types.splice(notification_types.indexOf(type), 1);
        } else {
            notification_types.push(type);
        }
        this.model.set('notification_types', notification_types);
        this.save();

        _.each(['web', 'ios', 'android', 'email'], _.bind(function (type) {
            var func = _.contains(notification_types, type) ? "addClass" : "removeClass";
            this.$(".NB-feed-notification-" + type)[func]('NB-active');
        }, this));

    },

    toggle_focus: function () {
        this.model.set('notification_filter', 'focus');
        this.save();

        this.$(".NB-feed-notification-filter-focus").addClass("NB-active");
        this.$(".NB-feed-notification-filter-unread").removeClass("NB-active");
    },

    toggle_unread: function () {
        this.model.set('notification_filter', 'unread');
        this.save();

        this.$(".NB-feed-notification-filter-focus").removeClass("NB-active");
        this.$(".NB-feed-notification-filter-unread").addClass("NB-active");
    },

    save: function () {
        NEWSBLUR.assets.set_notifications_for_feed(this.model, function () {
            NEWSBLUR.reader.make_feed_title_in_stories();
        });
    }

});
