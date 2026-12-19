// team_notify_browser_card_view.js: the card at the top of the feed list that offers this browser's notifications to
// someone a team rule sends Browser to (common/team_notifications.js shows_browser_card). "Turn on" is
// reader/reader_web_push.js turn_on, so the browser asks in that click and nowhere else. Allowed, the card says so for
// 5 seconds and goes; blocked, or Safari in a tab on an iPhone or iPad, it says what turn_on says. "Not now" hides it
// in this browser for good, and the Browser control of the person's own setting stays the way back. The feed list
// offers it only to an account on a team (views/feed_list_view.js).
NEWSBLUR.Views.TeamNotifyBrowserCardView = Backbone.View.extend({

    className: 'NB-team-notify-card',

    events: {
        'click .NB-team-notify-card-on': 'turn_on',
        'click .NB-team-notify-card-later': 'not_now'
    },

    // options.window is the page's window.
    initialize: function (options) {
        this.options = options || {};
        this.window = this.options.window || window;
        // team_notify_browser_card_view.js: 'offer' asks; 'on' says the browser allowed them; 'said' shows the
        // sentence turn_on answered with.
        this.stage = 'offer';
        this.said = '';
        this.blocked = false;
    },

    render: function () {
        var on = this.stage == 'on';
        var offer = this.stage == 'offer';
        this.$el.attr({ role: 'region', 'aria-label': gettext('Notifications in this browser') })
            .toggleClass('NB-team-notify-card-blocked', this.blocked).empty();
        var text = on ? gettext('Notifications are on for this browser.') :
            offer ? gettext('Get notifications in this browser, even when NewsBlur is closed.') : this.said;
        this.$el.append(_.compact([
            $.make('div', { className: 'NB-team-notify-card-icon' }, [this.make_glyph(on ? 'check' : this.blocked ? 'bell-slash' : 'bell')]),
            $.make('div', offer ? { className: 'NB-team-notify-card-text' } : { className: 'NB-team-notify-card-text', role: 'status' }, text),
            !on && $.make('div', { className: 'NB-team-notify-card-buttons' }, _.compact([
                offer && $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green NB-team-notify-card-on' }, gettext('Turn on')),
                $.make('button', { type: 'button', className: 'NB-team-notify-card-later' }, gettext('Not now'))
            ]))
        ]));
        return this;
    },

    make_glyph: function (name) {
        return $.make('span', { className: 'NB-team-icon NB-team-icon-' + name, 'aria-hidden': 'true' });
    },

    // team_notify_browser_card_view.js: the browser asks in this click. A prompt closed without an answer leaves the
    // card as it was.
    turn_on: function (e) {
        e.preventDefault();
        var w = this.window;
        NEWSBLUR.web_push.turn_on(_.bind(function (said) {
            var permission = w.Notification && w.Notification.permission;
            if (said) {
                this.stage = 'said';
                this.said = said;
                this.blocked = permission == 'denied';
            } else if (permission == 'granted') {
                this.stage = 'on';
                _.delay(_.bind(this.remove, this), 5000);
            } else {
                return;
            }
            this.render();
        }, this));
    },

    not_now: function (e) {
        e.preventDefault();
        NEWSBLUR.Views.TeamNotifyBrowserCardView.dismiss(this.window);
        this.remove();
    }

}, {

    DISMISSED_KEY: 'NB:team_notify_card_dismissed',

    // team_notify_browser_card_view.js: this browser's permission in the card's words: 'ask' while it was never
    // answered, 'home_screen' for Safari in a tab on an iPhone or iPad, 'answered' once allowed or blocked, and 'none'
    // with no notifications at all.
    browser_state: function (w) {
        if (NEWSBLUR.WebPush.needs_home_screen(w)) return 'home_screen';
        if (!w.Notification) return 'none';
        return w.Notification.permission == 'default' ? 'ask' : 'answered';
    },

    // team_notify_browser_card_view.js: "Not now" holds for the account that said it, in this browser.
    dismissed: function (w) {
        try {
            var said = JSON.parse(w.localStorage.getItem(this.DISMISSED_KEY) || '[]');
            return _.contains(said, NEWSBLUR.Globals.user_id);
        } catch (e) {
            return false;
        }
    },

    dismiss: function (w) {
        try {
            var said = JSON.parse(w.localStorage.getItem(this.DISMISSED_KEY) || '[]');
            w.localStorage.setItem(this.DISMISSED_KEY, JSON.stringify(_.union(said, [NEWSBLUR.Globals.user_id])));
        } catch (e) {
            return;
        }
    },

    // team_notify_browser_card_view.js: after the feed list draws, the card is put at its top when it applies, and an
    // offer that no longer applies is taken away. A card showing what turn_on answered stays until it is closed.
    offer: function ($feed_lists, feeds_attributes, w) {
        var applies = NEWSBLUR.team_notifications.shows_browser_card(feeds_attributes, this.browser_state(w), this.dismissed(w));
        var card = this.card;
        if (card && document.documentElement.contains(card.el)) {
            if (!applies && card.stage == 'offer') {
                card.remove();
                this.card = null;
            }
            return;
        }
        this.card = null;
        if (!applies) return;
        this.card = new NEWSBLUR.Views.TeamNotifyBrowserCardView({ window: w }).render();
        $feed_lists.prepend(this.card.$el);
    }
});
