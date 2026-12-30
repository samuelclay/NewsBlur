// team_mark_read_popover.js: asks before a mark as read that reaches teammates, beside the feed list row it was
// started from (reader.js show_mark_read_confirm), when there is no feed bar to ask in. The question says how many
// teammates it reaches (common/team_read_status.js mark_question). Esc, No and a click outside close it unmarked;
// Yes and Enter mark.
NEWSBLUR.TeamMarkReadPopover = NEWSBLUR.ReaderPopover.extend({

    className: "NB-team-markread-popover",

    options: {
        'width': 300,
        'placement': '-bottom -left',
        'popover_class': 'NB-team-markread-popover-container',
        'message': '',
        'on_confirm': null
    },

    events: {
        "click .NB-confirm-yes": "confirm",
        "click .NB-confirm-no": "cancel"
    },

    initialize: function (options) {
        this.options = _.extend({}, this.options, options);
        // team_mark_read_popover.js: just under the row, a little in from its start.
        var $anchor = $(this.options.anchor).first();
        this.options.offset = { top: ($anchor.outerHeight() || 0) + 4, left: 16 };
        NEWSBLUR.ReaderPopover.prototype.initialize.call(this, this.options);
        _.bindAll(this, 'handle_enter');
        $(document).bind('keydown.team_markread_popover', 'return', this.handle_enter);
        this.render();
        this.$('.NB-confirm-yes').focus();
    },

    // team_mark_read_popover.js: the question is drawn before the popover is placed, so it is placed at its size.
    render: function () {
        this.$el.html($.make('div', { className: 'NB-team-markread-confirm NB-team-markread-ask' }, [
            $.make('div', { className: 'NB-confirm-text' }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                $.make('span').text(this.options.message)
            ]),
            $.make('div', { className: 'NB-team-markread-ask-buttons' }, [
                $.make('button', { type: 'button', className: 'NB-confirm-yes' }, [
                    gettext('Yes'),
                    $.make('span', { className: 'NB-confirm-shortcut' }, '↩')
                ]),
                $.make('button', { type: 'button', className: 'NB-confirm-no' }, [
                    gettext('No'),
                    $.make('span', { className: 'NB-confirm-shortcut' }, 'esc')
                ])
            ])
        ]));
        NEWSBLUR.ReaderPopover.prototype.render.call(this);
        return this;
    },

    handle_enter: function (e) {
        if (!this._open) return;
        e.preventDefault();
        e.stopPropagation();
        this.confirm();
    },

    confirm: function () {
        var on_confirm = this.options.on_confirm;
        this.close();
        on_confirm && on_confirm();
    },

    cancel: function () {
        this.close();
    },

    close: function (e, hide_callback) {
        $(document).unbind('keydown.team_markread_popover');
        return NEWSBLUR.ReaderPopover.prototype.close.call(this, e, hide_callback);
    }

});
