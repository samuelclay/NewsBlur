// team_notify_checkup_view.js: "Your checkup" in a person's own notifications dialog (reader/reader_notifications.js),
// for someone holding a seat on a team: their own row of the team's checkup (apps/team/views.py notification_checkup
// with own=1), read once each time the dialog opens. It shows how phone, browser and email reach them, worded and
// coloured as the team dialog's checkup words a cell (common/team_notifications.js channel_cell and reason_sentence),
// their own devices as the team dialog draws them (reader/reader_team.js make_notify_devices), and "Send yourself a
// test", which opens the team dialog's test sheet addressed to them. While the team's notifications are paused it
// shows only the quiet line the server gives.
NEWSBLUR.Views.TeamNotifyCheckupView = Backbone.View.extend({

    className: 'NB-fieldset NB-modal-submit NB-team-notify-own-checkup-fieldset',

    events: {
        'click .NB-team-notify-own-test': 'send_test'
    },

    // options.leave(open) closes the dialog it is in, then opens the team dialog. options.resized tells the dialog
    // its height changed once the answer is drawn.
    initialize: function (options) {
        this.options = options || {};
        this.answer = null;
        var team = NEWSBLUR.assets.team_root();
        var take = _.bind(this.take, this);
        NEWSBLUR.assets.fetch_team_notifications_checkup(team.team_id, take, take, true);
    },

    take: function (answer) {
        this.answer = answer || {};
        this.render();
        if (this.options.resized) this.options.resized();
    },

    // team_notify_checkup_view.js: what the answer leaves to show. A server from before team notifications answers
    // 404 and someone no longer on the team is refused not_found: both show no section. Any other refusal, such as
    // notifications_paused, is its sentence alone. Only the reader's own row is ever drawn, whatever else an answer
    // holds.
    shown: function () {
        var answer = this.answer;
        if (!answer) return { loading: true };
        if (answer.status == 404 || answer.reason == 'not_found') return { hidden: true };
        if (answer.code != 1 || !_.isArray(answer.people)) {
            return { quiet: (_.isString(answer.message) && answer.message) || gettext('That didn\'t go through. Check your connection and try again.') };
        }
        var row = _.find(answer.people, function (person) { return person.user_id === NEWSBLUR.Globals.user_id; });
        if (!row) return { hidden: true };
        return { row: row, columns: NEWSBLUR.team_notifications.columns(answer.rules) };
    },

    render: function () {
        var shown = this.shown();
        this.$el.toggleClass('NB-hidden', !!shown.hidden).empty();
        if (shown.hidden) return this;
        var team_dialog = NEWSBLUR.ReaderTeam.prototype;
        var body;
        if (shown.loading) {
            body = [
                this.make_intro(),
                $.make('span', { className: 'NB-team-notify-spinner', role: 'status', 'aria-label': gettext('Loading...') })
            ];
        } else if (_.has(shown, 'quiet')) {
            body = [$.make('div', { className: 'NB-team-notify-quiet NB-team-notify-own-quiet' }).text(shown.quiet)];
        } else {
            var fmt = team_dialog.notify_formats();
            body = _.compact([
                this.make_intro(),
                $.make('div', { className: 'NB-team-notify-own-cells' }, _.map(NEWSBLUR.team_notifications.CHANNELS, function (channel) {
                    return this.make_cell(shown.row, channel, shown.columns, fmt);
                }, this)),
                _.has(shown.row, 'devices') && team_dialog.make_notify_devices(shown.row.devices || [], fmt),
                $.make('div', { className: 'NB-team-notify-own-checkup-foot' }, [
                    $.make('button', { type: 'button', className: 'NB-team-notify-yours-open NB-team-notify-own-test' }, [
                        this.make_glyph('paper-plane'),
                        gettext('Send yourself a test')
                    ])
                ])
            ]);
        }
        this.$el.append($.make('fieldset', [
            $.make('legend', gettext('Your checkup')),
            $.make('div', { className: 'NB-modal-section NB-team-notify-own-checkup' }, body)
        ]));
        return this;
    },

    make_intro: function () {
        return $.make('div', { className: 'NB-team-notify-own-checkup-text' },
            gettext('How the team\'s notifications reach you, as your team\'s checkup shows it.'));
    },

    make_glyph: function (name) {
        return $.make('span', { className: 'NB-team-icon NB-team-icon-' + name, 'aria-hidden': 'true' });
    },

    // team_notify_checkup_view.js: one of the reader's channels as the team dialog's checkup by channel draws its
    // cell (reader_team.js make_notify_channel_cell), with the reason written out, since there is no detail to open
    // here. A channel they turned off for every rule that uses it is their grey choice, never red.
    make_cell: function (person, channel, columns, fmt) {
        var rules = NEWSBLUR.team_notifications;
        var team_dialog = NEWSBLUR.ReaderTeam.prototype;
        var view = rules.channel_cell(person, channel, columns);
        var top = NEWSBLUR.assets.team_root_title();
        var dropped_places = team_dialog.list_names(_.map(view.dropped, function (rule) { return rules.place_name(rule.place, top); }));
        return $.make('div', {
            className: 'NB-team-notify-cell NB-team-notify-cell-' + view.tone + (view.used ? '' : ' NB-team-notify-unused'),
            'data-channel': channel
        }, [
            team_dialog.make_notify_state(view.tone),
            $.make('span', { className: 'NB-team-notify-cell-text' }, _.compact([
                $.make('span', { className: 'NB-team-notify-cell-channel' }, [this.make_glyph(channel), rules.channel_name(channel)]),
                $.make('span', { className: 'NB-team-notify-cell-short' }).text(view.turned_off ? gettext('Turned off by you') : view.word),
                !view.turned_off && $.make('span', { className: 'NB-team-notify-own-reason' }).text(rules.reason_sentence(channel, view.health, fmt)),
                view.dropped.length && $.make('span', { className: 'NB-team-notify-cell-dropped' }, [
                    this.make_glyph('prohibit'),
                    $.make('span').text(interpolate(gettext('Off for %(places)s, by your choice.'), { places: dropped_places }, true))
                ]),
                !view.used && $.make('span', { className: 'NB-team-notify-cell-device' }, gettext('No rule sends here.'))
            ]))
        ]);
    },

    // team_notify_checkup_view.js: the team dialog opens on its Notifications tab with the test sheet addressed to the
    // reader alone (reader_team.js, options.test_me).
    send_test: function (e) {
        e.preventDefault();
        var open = function () {
            NEWSBLUR.reader.open_team_modal({ tab: 'notifications', test_me: true });
        };
        if (this.options.leave) {
            this.options.leave(open);
        } else {
            open();
        }
    }

});
