NEWSBLUR.Views.FeedNotificationView = Backbone.View.extend({

    events: {
        "click .NB-feed-notification-filter-unread": "toggle_unread",
        "click .NB-feed-notification-filter-focus": "toggle_focus",
        "click .NB-feed-notification-email": "toggle_email",
        "click .NB-feed-notification-ios": "toggle_ios",
        "click .NB-feed-notification-android": "toggle_android",
        "click .NB-feed-notification-web": "toggle_web",
        "click .NB-feed-notification-frequency-option": "choose_frequency"
    },

    initialize: function (m) {
    },

    render: function () {
        var feed = this.model;
        var Rules = NEWSBLUR.Views.FeedNotificationView;
        var setting = Rules.setting_of(feed);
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
            <div class="NB-feed-notification-frequency <% if (!offers_frequency) { %>NB-hidden<% } %>">\
                <div class="NB-feed-notification-frequency-label"><%- gettext("How often") %></div>\
                <ul class="segmented-control NB-feed-notification-frequency-options" role="group" aria-label="<%- gettext("How often") %>">\
                    <% _.each(frequency_options, function (option) { %>\
                        <li class="NB-feed-notification-frequency-option <% if (option.value == notify_frequency) { %>NB-active<% } %>" data-frequency="<%- option.value %>" role="button" aria-pressed="<%= option.value == notify_frequency ? "true" : "false" %>"><%- option.label %></li>\
                    <% }); %>\
                </ul>\
                <div class="NB-feed-notification-frequency-note <% if (!frequency_note) { %>NB-hidden<% } %>"><%- frequency_note %></div>\
            </div>\
            <div class="NB-feed-notification-web-note NB-hidden" role="status"></div>\
        </div>\
        ', {
            feed: feed,
            selected: this.options.selected,
            popover: this.options.popover,
            frequency: feed && this.frequency(feed.get('average_stories_per_month')),
            offers_frequency: Rules.offers_frequency(feed),
            frequency_options: Rules.frequency_options(),
            notify_frequency: Rules.frequency_of(feed),
            frequency_note: Rules.frequency_note(Rules.frequency_of(feed)),
            is_email: _.contains(setting.notification_types, 'email'),
            is_ios: _.contains(setting.notification_types, 'ios'),
            is_android: _.contains(setting.notification_types, 'android'),
            is_web: _.contains(setting.notification_types, 'web'),
            is_focus: setting.notification_filter == 'focus',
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
        this.follow_web_channel();
    },

    // feed_notification_view.js: turning Web on is the click a browser needs before it asks to show notifications, so
    // this browser subscribes from it (reader_web_push.js turn_on), and the control shows the sentence that answers:
    // the browser blocks them, or an iPhone or iPad gets them only from the Home Screen. Turning it off on the last
    // site ends the browser's subscription (turn_off).
    follow_web_channel: function () {
        var feed = this.model;
        var $note = this.$('.NB-feed-notification-web-note');
        var is_web = function () {
            return _.contains(NEWSBLUR.Views.FeedNotificationView.setting_of(feed).notification_types, 'web');
        };
        $note.text('').addClass('NB-hidden');
        if (!NEWSBLUR.web_push) return;
        if (!is_web()) return NEWSBLUR.web_push.turn_off();

        return NEWSBLUR.web_push.turn_on(function (line) {
            if (!is_web()) return;
            $note.text(line).toggleClass('NB-hidden', !line);
        });
    },

    toggle_type: function (type) {
        this.keep_held_frequency();
        var notification_types = NEWSBLUR.Views.FeedNotificationView.setting_of(this.model).notification_types;
        var is_type = _.contains(notification_types, type);
        if (is_type) {
            notification_types.splice(notification_types.indexOf(type), 1);
        } else {
            notification_types.push(type);
        }
        this.set_setting({ notification_types: notification_types });
        this.save();

        _.each(['web', 'ios', 'android', 'email'], _.bind(function (type) {
            var func = _.contains(notification_types, type) ? "addClass" : "removeClass";
            this.$(".NB-feed-notification-" + type)[func]('NB-active');
        }, this));
        this.fill_frequency();
    },

    // feed_notification_view.js: How often. The choice is saved with the channels and filter as they are, in the
    // same request (assetmodel.js set_notifications_for_feed).
    choose_frequency: function (e) {
        var frequency = $(e.currentTarget).attr('data-frequency');
        if (!_.contains(NEWSBLUR.Views.FeedNotificationView.FREQUENCIES, frequency)) return;
        if (frequency == NEWSBLUR.Views.FeedNotificationView.frequency_of(this.model)) return;
        this.keep_held_frequency();
        this.set_setting({ notification_frequency: frequency });
        this.save();
        this.fill_frequency();
    },

    // feed_notification_view.js: a change to the setting this row shows (setting_of): the person's own,
    // notification_own, on a site team rules reach them on, the site's fields elsewhere.
    set_setting: function (changes) {
        var feed = this.model;
        if (!NEWSBLUR.Views.FeedNotificationView.is_own_row(feed)) {
            _.each(changes, function (value, key) { feed.set(key, value); });
            return;
        }
        feed.set('notification_own', _.extend({}, feed.get('notification_own') || {}, changes));
    },

    // feed_notification_view.js: the How often row as the site's setting is now: there only while a channel is on,
    // since a setting with none is deleted, with the chosen option pressed and its sentence under it.
    fill_frequency: function () {
        var Rules = NEWSBLUR.Views.FeedNotificationView;
        var frequency = Rules.frequency_of(this.model);
        var note = Rules.frequency_note(frequency);
        this.$('.NB-feed-notification-frequency').toggleClass('NB-hidden', !Rules.offers_frequency(this.model));
        this.$('.NB-feed-notification-frequency-option').each(function () {
            var pressed = $(this).attr('data-frequency') == frequency;
            $(this).toggleClass('NB-active', pressed).attr('aria-pressed', pressed ? 'true' : 'false');
        });
        this.$('.NB-feed-notification-frequency-note').text(note).toggleClass('NB-hidden', !note);
    },

    toggle_focus: function () {
        this.keep_held_frequency();
        this.set_setting({ notification_filter: 'focus' });
        this.save();

        this.$(".NB-feed-notification-filter-focus").addClass("NB-active");
        this.$(".NB-feed-notification-filter-unread").removeClass("NB-active");
    },

    toggle_unread: function () {
        this.keep_held_frequency();
        this.set_setting({ notification_filter: 'unread' });
        this.save();

        this.$(".NB-feed-notification-filter-focus").removeClass("NB-active");
        this.$(".NB-feed-notification-filter-unread").addClass("NB-active");
    },

    // feed_notification_view.js: the frequency the server holds, kept before a change shows so a refusal can put it
    // back. With no save out, that is what the site shows now, the feed list's after a reload included; while one is
    // out, it is what the last save left it.
    keep_held_frequency: function () {
        if (!this.model.notification_saves_out) {
            this.model.held_notification_frequency = NEWSBLUR.Views.FeedNotificationView.frequency_of(this.model);
        }
    },

    // feed_notification_view.js: a save the server took is what it holds now, and with no channel on it deleted the
    // setting, frequency included, as the feed list then says. A refused or failed one puts How often back to what
    // the server last held.
    //
    // On a site team rules reach the person on, the answer is their whole notifications_by_feed (contract section 3),
    // laid on the feed list as a team choice's is (assetmodel.js take_feed_notifications), so the result line under
    // the row hears what reaches them now. The answer to the last save out is the one that holds.
    save: function () {
        var feed = this.model;
        var Rules = NEWSBLUR.Views.FeedNotificationView;
        var held = feed.held_notification_frequency;
        var own_row = Rules.is_own_row(feed);
        feed.notification_saves_out = (feed.notification_saves_out || 0) + 1;
        NEWSBLUR.assets.set_notifications_for_feed(feed, _.bind(function (response) {
            feed.notification_saves_out -= 1;
            if (own_row) {
                if (!feed.notification_saves_out && response) NEWSBLUR.assets.take_feed_notifications(response.notifications_by_feed);
                feed.held_notification_frequency = Rules.frequency_of(feed);
                NEWSBLUR.reader.make_feed_title_in_stories();
                return;
            }
            var saved = Rules.offers_frequency(feed) ? Rules.frequency_of(feed) : 'immediately';
            feed.held_notification_frequency = saved;
            if (!Rules.offers_frequency(feed)) feed.set('notification_frequency', saved);
            NEWSBLUR.reader.make_feed_title_in_stories();
        }, this), _.bind(function () {
            feed.notification_saves_out -= 1;
            feed.held_notification_frequency = held;
            this.set_setting({ notification_frequency: held });
            this.fill_frequency();
        }, this));
    }

}, {

    // feed_notification_view.js: how often a site's notifications come (notification_frequency in the feed list,
    // apps/notifications/views.py): every story as it comes, or the first story of a quiet window at once and the
    // rest as one summary when it ends.
    FREQUENCIES: ['immediately', 'hour_1', 'hour_6', 'hour_12', 'hour_24'],

    frequency_options: function () {
        return [
            { value: 'immediately', label: gettext("Immediately") },
            { value: 'hour_1', label: gettext("Every hour") },
            { value: 'hour_6', label: gettext("Every 6 hours") },
            { value: 'hour_12', label: gettext("Every 12 hours") },
            { value: 'hour_24', label: gettext("Every day") }
        ];
    },

    // feed_notification_view.js: a site whose feed list entry carries team_notifications has team rules reaching the
    // person (contract section 3), and there this row is their own setting alone ("Also notify me"). Everywhere else,
    // an account on no team included, it is the site's setting as it always was.
    is_own_row: function (feed) {
        return _.isArray(feed.get('team_notifications'));
    },

    // feed_notification_view.js: the setting this row shows and saves: notification_own on such a site, never the
    // notification_types the rules send there; the site's own fields everywhere else, as the feed list gives them.
    setting_of: function (feed) {
        if (!NEWSBLUR.Views.FeedNotificationView.is_own_row(feed)) {
            return {
                notification_types: feed.get('notification_types') || [],
                notification_filter: feed.get('notification_filter'),
                notification_frequency: feed.get('notification_frequency')
            };
        }
        var own = feed.get('notification_own') || {};
        return {
            notification_types: (own.notification_types || []).slice(),
            notification_filter: own.notification_filter,
            notification_frequency: own.notification_frequency
        };
    },

    // feed_notification_view.js: the frequency the feed list gave the site, "immediately" for a setting with none.
    frequency_of: function (feed) {
        var frequency = NEWSBLUR.Views.FeedNotificationView.setting_of(feed).notification_frequency;
        return _.contains(NEWSBLUR.Views.FeedNotificationView.FREQUENCIES, frequency) ? frequency : 'immediately';
    },

    // feed_notification_view.js: How often is offered while at least one channel is on. A team site's follows its
    // channels, as everywhere: whoever may change those changes it too, in the same request.
    offers_frequency: function (feed) {
        return !_.isEmpty(NEWSBLUR.Views.FeedNotificationView.setting_of(feed).notification_types);
    },

    // feed_notification_view.js: the sentence under How often for the chosen frequency, or '' for every story.
    frequency_note: function (frequency) {
        var notes = {
            hour_1: gettext("The first new story arrives at once, then one summary an hour."),
            hour_6: gettext("The first new story arrives at once, then one summary every 6 hours."),
            hour_12: gettext("The first new story arrives at once, then one summary every 12 hours."),
            hour_24: gettext("The first new story arrives at once, then one summary a day.")
        };
        return notes[frequency] || '';
    }

});
