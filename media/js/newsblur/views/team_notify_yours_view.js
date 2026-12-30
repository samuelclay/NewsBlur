// team_notify_yours_view.js: "Set by your team" in a person's own notifications (design 2, 4.2): the notifications
// dialog's Site Notifications and the story list's options popover on a site team rules reach them on
// (reader/reader_notifications.js, views/feed_options_popover.js), and "From your team" in the dialog's All
// Notifications. Each rule reaching them is a block: what it sends in one sentence and who set it, and on an optional
// rule a chip for each channel it names and a switch for the whole rule, saved at once through
// assetmodel.js save_team_notify_choice; a required rule is locked, says who required it and leads to its editor.
// For one site the person's own setting follows ("Also notify me", views/feed_notification_view.js) and the result
// line, what reaches them there. The words and what a press sends are common/team_notifications.js's. Only a site
// whose feed list entry carries team_notifications gets this view, so an account on no team never builds one.
NEWSBLUR.Views.TeamNotifyYoursView = Backbone.View.extend({

    className: 'NB-team-notify-yours',

    events: {
        'click .NB-team-notify-yours-chip': 'press_chip',
        'click .NB-team-notify-switch': 'press_switch',
        'click .NB-team-notify-yours-open': 'open_rule',
        'click .NB-team-notice-choice-chip': 'press_notice_chip',
        'click .NB-team-notice-choice-switch': 'press_notice_switch',
        'click .NB-team-schedule-choice-chip': 'press_schedule_choice_chip',
        'click .NB-team-schedule-choice-switch': 'press_schedule_choice_switch',
        'click .NB-team-coverage-report-switch': 'press_coverage_report_switch',
        'click .NB-team-personal-quiet-switch': 'press_personal_quiet_switch',
        'click .NB-team-personal-quiet-save': 'save_personal_quiet_hours',
        'change .NB-team-personal-quiet-start': 'update_personal_quiet_draft',
        'change .NB-team-personal-quiet-end': 'update_personal_quiet_draft',
        'change .NB-team-personal-quiet-tz': 'update_personal_quiet_draft'
    },

    // options.model is the site, or options.all draws "From your team" for every site. options.popover draws the
    // popover's narrower blocks. options.leave(open) closes the dialog or popover it is in, then opens the team
    // dialog.
    initialize: function (options) {
        this.options = options || {};
        // team_notify_yours_view.js: a choice sent and not yet answered, shown at once (choice_applied), the refusal
        // each rule shows under it, and the control the keyboard was on before a redraw.
        this.pending = {};
        this.errors = {};
        this.saved_rule = null;
        this.focus_key = null;
        this.notice_choices = null;
        this.notice_loading = false;
        this.notice_saving = false;
        this.notice_saved = false;
        this.notice_error = null;
        this.schedule_choices = null;
        this.schedule_saving = false;
        this.schedule_saved = false;
        this.schedule_error = null;
        this.coverage_report = null;
        this.report_saving = false;
        this.report_saved = false;
        this.report_error = null;
        this.personal_quiet = null;
        this.personal_quiet_loaded = false;
        this.personal_quiet_loading = false;
        this.personal_quiet_draft = null;
        this.personal_quiet_saving = false;
        this.personal_quiet_saved = false;
        this.personal_quiet_error = null;
        if (this.model) {
            this.listenTo(this.model, 'change:team_notifications change:notification_types', this.heard);
        } else {
            this.listenTo(NEWSBLUR.assets.feeds, 'change:team_notifications', this.heard);
        }
    },

    render: function () {
        var rules = NEWSBLUR.team_notifications;
        // team_notify_yours_view.js: the own row is kept across redraws, with its events and what it shows.
        if (this.own_view) this.own_view.$el.detach();
        this.$el.empty();
        if (this.options.all) {
            var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
            var listed = rules.rules_reaching_me(NEWSBLUR.assets.feeds.map(function (feed) {
                return _.extend({ id: feed.id }, feed.attributes);
            }));
            var show_any = !!(team || listed.length);
            this.$el.toggleClass('NB-hidden', !show_any).addClass('NB-team-notify-from-team');
            if (!show_any) return this;
            this.$el.append($.make('div', { className: 'NB-notification-scope-label NB-team-notify-from-team-label' }, [
                this.make_glyph('team'),
                gettext('From your team')
            ]));
            if (team) {
                this.ensure_notice_choices();
                this.$el.append(this.make_notice_choices_block());
                this.$el.append(this.make_schedule_choices_block());
                this.$el.append(this.make_coverage_report_block(team));
                if (NEWSBLUR.team_alerts && NEWSBLUR.assets.fetch_team_quiet_hours) {
                    this.ensure_personal_quiet_hours(team);
                    this.$el.append(this.make_personal_quiet_hours_block(team));
                }
            }
            _.each(listed, function (listing) {
                this.$el.append(this.make_block(listing.entry, listing.feed_ids[0]));
            }, this);
            this.restore_focus();
            return this;
        }

        var feed = this.model;
        var entries = feed.get('team_notifications') || [];
        this.$blocks = $.make('div', { className: 'NB-team-notify-yours-blocks' }, _.map(entries, function (entry) {
            return this.make_block(entry, feed.id);
        }, this));
        if (!this.own_view) this.own_view = new NEWSBLUR.Views.FeedNotificationView({ model: feed, popover: this.options.popover }).render();
        this.$result = this.make_result();
        this.$el.toggleClass('NB-team-notify-yours-popover', !!this.options.popover);
        this.$el.append(this.$blocks);
        if (entries.length) {
            this.$el.append($.make('div', { className: 'NB-team-notify-own-label' }, gettext('Also notify me')));
        }
        this.$el.append(this.own_view.$el);
        if (entries.length) this.$el.append(this.$result);
        this.own_view.delegateEvents();
        this.restore_focus();
        return this;
    },

    make_glyph: function (name) {
        return $.make('span', { className: 'NB-team-icon NB-team-icon-' + name, 'aria-hidden': 'true' });
    },

    // team_notify_yours_view.js: a sentence from team_notifications.js with its names and places in bold.
    make_sentence: function (said) {
        var nodes = {};
        _.each(said.values, function (value, key) {
            nodes[key] = $.make('b', { dir: 'auto' }).text(value)[0];
        });
        return NEWSBLUR.utils.interpolate_nodes(said.message, nodes);
    },

    place_name: function (entry) {
        if (entry.place && entry.place.kind == 'site') {
            var feed = NEWSBLUR.assets.get_feed(entry.place.feed_id);
            return feed ? NEWSBLUR.text_utils.decode_entities(feed.get('feed_title')) : gettext('A site');
        }
        return NEWSBLUR.team_notifications.place_name(entry.place, NEWSBLUR.assets.team_root_title());
    },

    // team_notify_yours_view.js: one rule reaching the person, as they get it now or as the choice they just sent
    // leaves it.
    make_block: function (entry, feed_id) {
        var rules = NEWSBLUR.team_notifications;
        var shown = this.pending[entry.rule_id] || entry;
        var view = rules.block_view(shown);
        var place = this.place_name(shown);
        var busy = !!this.pending[entry.rule_id];
        var by = rules.entry_by(shown, place);
        var error = this.errors[entry.rule_id];
        var saved = this.saved_rule === entry.rule_id;
        var switch_label = interpolate(gettext('Get the team\'s notifications for %(place)s'), { place: place }, true);
        return $.make('div', {
            className: 'NB-team-notify-yours-rule' + (view.required ? ' NB-team-notify-yours-required' : '') +
                (view.off ? ' NB-team-notify-yours-off' : '') + (busy ? ' NB-team-notify-yours-busy' : ''),
            'data-rule-id': entry.rule_id,
            'data-feed-id': feed_id,
            'aria-busy': busy ? 'true' : 'false'
        }, _.compact([
            $.make('div', { className: 'NB-team-notify-yours-head' }, [
                // team_notify_yours_view.js: under "From your team" every block is the team's, so the badge would
                // only repeat it; the sentence leads instead.
                this.options.all ? $.make('span', { className: 'NB-team-notify-yours-sentence NB-team-notify-yours-lead' },
                    this.make_sentence(rules.entry_sentence(shown, place))) :
                    $.make('span', { className: 'NB-team-notify-yours-badge' }, [this.make_glyph('team'), gettext('Set by your team')]),
                $.make('span', { className: 'NB-team-notify-yours-status' + (saved || busy ? ' NB-visible' : ''), role: 'status' },
                    busy ? gettext('Saving...') : saved ? gettext('Saved') : ''),
                view.required ? $.make('span', { className: 'NB-team-notify-yours-required-tag' }, [this.make_glyph('lock'), gettext('Required')]) :
                    $.make('button', {
                        type: 'button', className: 'NB-team-notify-switch' + (view.switch_on ? ' NB-active' : ''), role: 'switch',
                        'aria-checked': view.switch_on ? 'true' : 'false', 'aria-label': switch_label, title: switch_label,
                        'data-focus': 'switch:' + entry.rule_id
                    }, [$.make('span', { className: 'NB-team-notify-switch-knob' })])
            ]),
            this.options.all ? (!view.required && by.length && $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-yours-set-by' }, this.make_sentence(by[0]))) :
                $.make('div', { className: 'NB-team-notify-yours-sentence' }, this.make_sentence(rules.entry_sentence(shown, place)).concat(
                    !view.required && by.length ? [' '].concat(this.make_sentence(by[0])) : [])),
            (shown.on_duty || shown.escalate_minutes) && $.make('div', { className: 'NB-team-notify-yours-meta' }, _.compact([
                shown.on_duty && $.make('span', { className: 'NB-team-notify-yours-tag' }, [
                    this.make_glyph('clock'),
                    gettext('Only while on duty')
                ]),
                shown.escalate_minutes && $.make('span', { className: 'NB-team-notify-yours-tag' }, [
                    this.make_glyph('warning'),
                    interpolate(
                        ngettext('Escalates to the team after %(minutes)s min',
                            'Escalates to the team after %(minutes)s min', shown.escalate_minutes),
                        { minutes: shown.escalate_minutes },
                        true
                    )
                ])
            ])),
            !view.off && $.make('div', { className: 'NB-team-notify-yours-chips', role: 'group', 'aria-label': switch_label }, _.map(view.chips, function (chip) {
                return $.make('button', _.extend({
                    type: 'button',
                    className: 'NB-team-notify-yours-chip' + (chip.on ? ' NB-active' : '') + (chip.locked ? ' NB-locked' : ''),
                    'aria-pressed': chip.on ? 'true' : 'false',
                    'data-channel': chip.channel,
                    'data-focus': 'chip:' + entry.rule_id + ':' + chip.channel
                }, chip.locked ? { disabled: 'disabled', 'aria-disabled': 'true' } : {}), _.compact([
                    this.make_glyph(chip.channel),
                    rules.channel_name(chip.channel),
                    chip.locked && this.make_glyph('lock')
                ]));
            }, this)),
            view.required && $.make('div', { className: 'NB-team-notify-yours-ask' }, [
                this.make_glyph('lock'),
                $.make('div', _.compact([
                    $.make('div', this.make_sentence(by[0])),
                    !this.options.popover && $.make('div', this.make_sentence(by[1])),
                    !this.options.popover && $.make('button', { type: 'button', className: 'NB-team-notify-yours-open', 'data-focus': 'open:' + entry.rule_id },
                        gettext('Open the rule'))
                ]))
            ]),
            view.off && !view.required && $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-yours-offline' }, gettext('Turned off for you.')),
            error && $.make('div', { className: 'NB-team-notify-yours-error', role: 'alert' }).text(error)
        ]));
    },

    // team_notify_yours_view.js: what reaches the person on this site from every source together, as the server
    // joins them into notification_types (common/team_notifications.js result_sentence).
    make_result: function () {
        var feed = this.model;
        var said = NEWSBLUR.team_notifications.result_sentence(feed.get('notification_types'));
        var title = NEWSBLUR.text_utils.decode_entities(feed.get('feed_title') || '');
        return $.make('div', { className: 'NB-team-notify-result' + (said.channels.length ? '' : ' NB-team-notify-result-none') }, [
            this.make_glyph(said.channels.length ? 'bell' : 'bell-slash'),
            $.make('span', NEWSBLUR.utils.interpolate_nodes(said.message, { site: $.make('b', { dir: 'auto' }).text(title)[0] }))
        ]);
    },

    // team_notify_yours_view.js: the feed list's notification fields changed, after a choice or an own save on this
    // page (assetmodel.js take_feed_notifications). A view no longer on the page stops listening.
    heard: function () {
        if (!document.documentElement.contains(this.el)) {
            this.stopListening();
            return;
        }
        if (this.redraw_asked) return;
        this.redraw_asked = true;
        _.defer(_.bind(function () {
            this.redraw_asked = false;
            this.render();
        }, this));
    },

    restore_focus: function () {
        if (!this.focus_key) return;
        var $focus = this.$('[data-focus="' + this.focus_key + '"]');
        this.focus_key = null;
        if ($focus.length && !$focus.prop('disabled')) $focus[0].focus();
    },

    entry_of: function ($target) {
        var $rule = $target.closest('.NB-team-notify-yours-rule');
        var rule_id = parseInt($rule.attr('data-rule-id'), 10);
        var feed = NEWSBLUR.assets.get_feed($rule.attr('data-feed-id'));
        var entry = feed && _.find(feed.get('team_notifications') || [], function (entry) { return entry.rule_id === rule_id; });
        return entry || null;
    },

    press_chip: function (e) {
        e.preventDefault();
        var $chip = $(e.currentTarget);
        var entry = this.entry_of($chip);
        if (!entry) return;
        this.send_choice(entry, NEWSBLUR.team_notifications.choice_change(entry, 'chip', $chip.attr('data-channel')), $chip.attr('data-focus'));
    },

    press_switch: function (e) {
        e.preventDefault();
        var $switch = $(e.currentTarget);
        var entry = this.entry_of($switch);
        if (!entry) return;
        this.send_choice(entry, NEWSBLUR.team_notifications.choice_change(entry, 'switch'), $switch.attr('data-focus'));
    },

    // team_notify_yours_view.js: a choice shows at once and saves at once. A refusal shows the server's sentence under
    // the rule and the control goes back to what the feed list holds. Nothing is sent for a required rule's controls,
    // nor while another choice is out (assetmodel.js save_team_notify_choice).
    send_choice: function (entry, change, focus_key) {
        if (!change || this.pending[entry.rule_id]) return;
        var rule_id = entry.rule_id;
        var errors = this.errors;
        var held_error = errors[rule_id];
        delete errors[rule_id];
        this.pending[rule_id] = NEWSBLUR.team_notifications.choice_applied(entry, change);
        var sent = NEWSBLUR.assets.save_team_notify_choice(rule_id, change, _.bind(function () {
            delete this.pending[rule_id];
            this.saved_rule = rule_id;
            this.redraw(focus_key);
            _.delay(_.bind(function () {
                if (this.saved_rule !== rule_id) return;
                this.saved_rule = null;
                this.$('.NB-team-notify-yours-rule[data-rule-id="' + rule_id + '"] .NB-team-notify-yours-status').removeClass('NB-visible').text('');
            }, this), 2000);
        }, this), _.bind(function (message) {
            delete this.pending[rule_id];
            this.errors[rule_id] = message || gettext('That change could not be saved');
            this.redraw(focus_key);
        }, this));
        if (!sent) {
            delete this.pending[rule_id];
            if (held_error) errors[rule_id] = held_error;
            return;
        }
        if (this.pending[rule_id]) this.redraw(focus_key);
    },

    redraw: function (focus_key) {
        this.focus_key = focus_key || null;
        this.render();
    },

    // team_notify_yours_view.js: a required rule is changed in its place's settings in the team dialog, which anyone
    // on the team may do (reader.js open_team_notifications for a site's own rule).
    open_rule: function (e) {
        e.preventDefault();
        var entry = this.entry_of($(e.currentTarget));
        if (!entry || !entry.place) return;
        var place = entry.place;
        var open = function () {
            if (place.kind == 'site') {
                NEWSBLUR.reader.open_team_notifications('feed', place.feed_id, null);
            } else {
                NEWSBLUR.reader.open_team_modal({ tab: 'folders', folder_id: place.folder_id, notify: true });
            }
        };
        if (this.options.leave) {
            this.options.leave(open);
        } else {
            open();
        }
    },

    // team_notify_yours_view.js: "Mentions and stories sent to you" (W2, Q7: phone, browser, and email all ON by
    // default), saved via GET/POST /team/notices/choices.
    ensure_notice_choices: function () {
        if (this.notice_choices !== null || this.notice_loading) return;
        this.notice_loading = true;
        NEWSBLUR.assets.fetch_team_notice_choices(_.bind(function (res) {
            this.notice_loading = false;
            if (res && res.code > 0) {
                if (res.choices) this.notice_choices = res.choices;
                if (res.schedule_choices) this.schedule_choices = res.schedule_choices;
                if (typeof res.coverage_report === 'boolean') this.coverage_report = res.coverage_report;
                this.render();
            }
        }, this), _.bind(function () {
            this.notice_loading = false;
        }, this));
    },

    make_notice_choices_block: function () {
        // Default all three channels ON per Q7 until the server answers.
        var c = this.notice_choices || { phone: true, browser: true, email: true };
        var any_on = !!(c.phone || c.browser || c.email);
        var channels = [
            ['phone', gettext('Phone'), gettext('on your phone')],
            ['browser', gettext('Browser'), gettext('in this browser')],
            ['email', gettext('Email'), gettext('by email')]
        ];
        var active_words = _.compact(_.map(channels, function (ch) { return c[ch[0]] ? ch[2] : null; }));
        var result_text = active_words.length ?
            interpolate(gettext('You get them %(where)s, and in For you.'), {
                where: NEWSBLUR.team_story_state ?
                    NEWSBLUR.team_story_state.list_names(active_words, document.documentElement.lang || 'en') :
                    active_words.join(', ')
            }, true) :
            gettext('You see them only in For you, in NewsBlur.');

        return $.make('div', {
            className: 'NB-team-notify-yours-rule NB-team-notice-choice' + (any_on ? '' : ' NB-team-notify-yours-off')
        }, _.compact([
            $.make('div', { className: 'NB-team-notify-yours-head' }, [
                $.make('span', { className: 'NB-team-notify-yours-sentence NB-team-notify-yours-lead' }, [
                    $.make('b', gettext('Mentions and stories sent to you'))
                ]),
                $.make('span', {
                    className: 'NB-team-notify-yours-status' + (this.notice_saving || this.notice_saved ? ' NB-visible' : ''),
                    role: 'status'
                }, this.notice_saving ? gettext('Saving...') : this.notice_saved ? gettext('Saved') : ''),
                $.make('button', {
                    type: 'button',
                    role: 'switch',
                    'aria-checked': any_on ? 'true' : 'false',
                    'aria-label': gettext('Notify me about mentions and stories sent to me'),
                    className: 'NB-team-notify-switch NB-team-notice-choice-switch' + (any_on ? ' NB-active' : ''),
                    'data-focus': 'notice:switch'
                }, [$.make('span', { className: 'NB-team-notify-switch-knob' })])
            ]),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-yours-set-by' },
                gettext('When a teammate mentions you in a comment, sends you a story, assigns you one, or flags a must read.')),
            $.make('div', {
                role: 'group',
                'aria-label': gettext('Where to get them'),
                className: 'NB-team-notify-yours-chips'
            }, _.map(channels, _.bind(function (ch) {
                var on = !!c[ch[0]];
                return $.make('button', {
                    type: 'button',
                    'aria-pressed': on ? 'true' : 'false',
                    className: 'NB-team-notify-yours-chip NB-team-notice-choice-chip' + (on ? ' NB-active' : ''),
                    'data-channel': ch[0],
                    'data-focus': 'notice:chip:' + ch[0]
                }, [this.make_glyph(ch[0]), ch[1]]);
            }, this))),
            $.make('div', { className: 'NB-team-notice-result' }, [
                this.make_glyph('foryou'),
                result_text
            ]),
            this.notice_error && $.make('div', { className: 'NB-team-notify-yours-error', role: 'alert' }, this.notice_error)
        ]));
    },

    press_notice_chip: function (e) {
        e.preventDefault();
        var channel = $(e.currentTarget).attr('data-channel');
        var current = _.clone(this.notice_choices || { phone: true, browser: true, email: true });
        current[channel] = !current[channel];
        this.save_notice_choices(current, $(e.currentTarget).attr('data-focus'));
    },

    press_notice_switch: function (e) {
        e.preventDefault();
        var current = _.clone(this.notice_choices || { phone: true, browser: true, email: true });
        var any_on = !!(current.phone || current.browser || current.email);
        var next = any_on ?
            { phone: false, browser: false, email: false } :
            { phone: true, browser: true, email: true };
        this.save_notice_choices(next, $(e.currentTarget).attr('data-focus'));
    },

    save_notice_choices: function (next, focus_key) {
        if (this.notice_saving) return;
        var prev = this.notice_choices;
        this.notice_choices = next;
        this.notice_saving = true;
        this.notice_error = null;
        this.redraw(focus_key);
        NEWSBLUR.assets.save_team_notice_choices({
            phone: next.phone ? 1 : 0,
            browser: next.browser ? 1 : 0,
            email: next.email ? 1 : 0
        }, _.bind(function (res) {
            this.notice_saving = false;
            if (res && res.code > 0 && res.choices) {
                this.notice_choices = res.choices;
                this.notice_saved = true;
                this.redraw(focus_key);
                _.delay(_.bind(function () {
                    this.notice_saved = false;
                    this.render();
                }, this), 2000);
            } else {
                this.notice_choices = prev;
                this.notice_error = (res && res.message) || gettext('That change could not be saved');
                this.redraw(focus_key);
            }
        }, this), _.bind(function () {
            this.notice_saving = false;
            this.notice_choices = prev;
            this.notice_error = gettext('That change could not be saved');
            this.redraw(focus_key);
        }, this));
    },

    // team_notify_yours_view.js: "Schedules and alerts" (W5, Q14: phone, browser, and email all ON by default),
    // saved via POST /team/notices/schedule_choices.
    make_schedule_choices_block: function () {
        var c = this.schedule_choices || { phone: true, browser: true, email: true };
        var any_on = !!(c.phone || c.browser || c.email);
        var channels = [
            ['phone', gettext('Phone'), gettext('on your phone')],
            ['browser', gettext('Browser'), gettext('in this browser')],
            ['email', gettext('Email'), gettext('by email')]
        ];
        var active_words = _.compact(_.map(channels, function (ch) { return c[ch[0]] ? ch[2] : null; }));
        var result_text = active_words.length ?
            interpolate(gettext('You get them %(where)s, and in For you.'), {
                where: NEWSBLUR.team_story_state ?
                    NEWSBLUR.team_story_state.list_names(active_words, document.documentElement.lang || 'en') :
                    active_words.join(', ')
            }, true) :
            gettext('You see them only in For you, in NewsBlur.');

        return $.make('div', {
            className: 'NB-team-notify-yours-rule NB-team-schedule-choice' + (any_on ? '' : ' NB-team-notify-yours-off')
        }, _.compact([
            $.make('div', { className: 'NB-team-notify-yours-head' }, [
                $.make('span', { className: 'NB-team-notify-yours-sentence NB-team-notify-yours-lead' }, [
                    $.make('b', gettext('Schedules and alerts'))
                ]),
                $.make('span', {
                    className: 'NB-team-notify-yours-status' + (this.schedule_saving || this.schedule_saved ? ' NB-visible' : ''),
                    role: 'status'
                }, this.schedule_saving ? gettext('Saving...') : this.schedule_saved ? gettext('Saved') : ''),
                $.make('button', {
                    type: 'button',
                    role: 'switch',
                    'aria-checked': any_on ? 'true' : 'false',
                    'aria-label': gettext('Notify me about schedules and coverage alerts'),
                    className: 'NB-team-notify-switch NB-team-schedule-choice-switch' + (any_on ? ' NB-active' : ''),
                    'data-focus': 'schedule-notice:switch'
                }, [$.make('span', { className: 'NB-team-notify-switch-knob' })])
            ]),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-yours-set-by' },
                gettext('Covering for a teammate on Time off, your turn on a rotation, handoff notes, unread escalations, and folders that go unread.')),
            $.make('div', {
                role: 'group',
                'aria-label': gettext('Where to get schedules and alerts'),
                className: 'NB-team-notify-yours-chips'
            }, _.map(channels, _.bind(function (ch) {
                var on = !!c[ch[0]];
                return $.make('button', {
                    type: 'button',
                    'aria-pressed': on ? 'true' : 'false',
                    className: 'NB-team-notify-yours-chip NB-team-schedule-choice-chip' + (on ? ' NB-active' : ''),
                    'data-channel': ch[0],
                    'data-focus': 'schedule-notice:chip:' + ch[0]
                }, [this.make_glyph(ch[0]), ch[1]]);
            }, this))),
            $.make('div', { className: 'NB-team-notice-result' }, [
                this.make_glyph('clock'),
                result_text
            ]),
            this.schedule_error && $.make('div', { className: 'NB-team-notify-yours-error', role: 'alert' }, this.schedule_error)
        ]));
    },

    press_schedule_choice_chip: function (e) {
        e.preventDefault();
        var channel = $(e.currentTarget).attr('data-channel');
        var current = _.clone(this.schedule_choices || { phone: true, browser: true, email: true });
        current[channel] = !current[channel];
        this.save_schedule_choices(current, $(e.currentTarget).attr('data-focus'));
    },

    press_schedule_choice_switch: function (e) {
        e.preventDefault();
        var current = _.clone(this.schedule_choices || { phone: true, browser: true, email: true });
        var any_on = !!(current.phone || current.browser || current.email);
        var next = any_on ?
            { phone: false, browser: false, email: false } :
            { phone: true, browser: true, email: true };
        this.save_schedule_choices(next, $(e.currentTarget).attr('data-focus'));
    },

    save_schedule_choices: function (next, focus_key) {
        if (this.schedule_saving) return;
        var prev = this.schedule_choices;
        this.schedule_choices = next;
        this.schedule_saving = true;
        this.schedule_error = null;
        this.redraw(focus_key);
        NEWSBLUR.assets.save_team_schedule_notice_choices({
            phone: next.phone ? 1 : 0,
            browser: next.browser ? 1 : 0,
            email: next.email ? 1 : 0
        }, _.bind(function (res) {
            this.schedule_saving = false;
            if (res && res.code > 0 && res.schedule_choices) {
                this.schedule_choices = res.schedule_choices;
                this.schedule_saved = true;
                this.redraw(focus_key);
                _.delay(_.bind(function () {
                    this.schedule_saved = false;
                    this.render();
                }, this), 2000);
            } else {
                this.schedule_choices = prev;
                this.schedule_error = (res && res.message) || gettext('That change could not be saved');
                this.redraw(focus_key);
            }
        }, this), _.bind(function () {
            this.schedule_saving = false;
            this.schedule_choices = prev;
            this.schedule_error = gettext('That change could not be saved');
            this.redraw(focus_key);
        }, this));
    },

    // team_notify_yours_view.js: "Weekly coverage report" toggle (W5, Q11/Q12: Friday afternoon email, ON by default
    // for all active teammates), saved via POST /team/coverage/report.
    make_coverage_report_block: function (team) {
        var on = this.coverage_report !== null ? !!this.coverage_report : !!team;
        return $.make('div', {
            className: 'NB-team-notify-yours-rule NB-team-coverage-report-block' + (on ? '' : ' NB-team-notify-yours-off')
        }, _.compact([
            $.make('div', { className: 'NB-team-notify-yours-head' }, [
                $.make('span', { className: 'NB-team-notify-yours-sentence NB-team-notify-yours-lead' }, [
                    $.make('b', gettext('Weekly coverage report'))
                ]),
                $.make('span', {
                    className: 'NB-team-notify-yours-status' + (this.report_saving || this.report_saved ? ' NB-visible' : ''),
                    role: 'status'
                }, this.report_saving ? gettext('Saving...') : this.report_saved ? gettext('Saved') : ''),
                $.make('button', {
                    type: 'button',
                    role: 'switch',
                    'aria-checked': on ? 'true' : 'false',
                    'aria-label': gettext('Send me the weekly coverage report by email'),
                    className: 'NB-team-notify-switch NB-team-coverage-report-switch' + (on ? ' NB-active' : ''),
                    'data-focus': 'coverage-report:switch'
                }, [$.make('span', { className: 'NB-team-notify-switch-knob' })])
            ]),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-yours-set-by' },
                gettext('A Friday afternoon email covering the past 7 days: unread folders, time to first read, escalations, and gaps.')),
            $.make('div', { className: 'NB-team-notice-result' }, [
                this.make_glyph('email'),
                on ? gettext('Sent every Friday at 4:00 PM in your timezone.') :
                    gettext('Off. Turn this on to get the Friday afternoon summary by email.')
            ]),
            this.report_error && $.make('div', { className: 'NB-team-notify-yours-error', role: 'alert' }, this.report_error)
        ]));
    },

    press_coverage_report_switch: function (e) {
        e.preventDefault();
        if (this.report_saving) return;
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        if (!team || !team.team_id) return;
        var focus_key = $(e.currentTarget).attr('data-focus');
        var prev = this.coverage_report !== null ? !!this.coverage_report : true;
        var next = !prev;
        this.coverage_report = next;
        this.report_saving = true;
        this.report_error = null;
        this.redraw(focus_key);
        NEWSBLUR.assets.save_team_coverage_report(team.team_id, next, _.bind(function (res) {
            this.report_saving = false;
            if (res && res.code > 0) {
                this.coverage_report = !!res.coverage_report;
                this.report_saved = true;
                this.redraw(focus_key);
                _.delay(_.bind(function () {
                    this.report_saved = false;
                    this.render();
                }, this), 2000);
            } else {
                this.coverage_report = prev;
                this.report_error = (res && res.message) || gettext('That change could not be saved');
                this.redraw(focus_key);
            }
        }, this), _.bind(function () {
            this.report_saving = false;
            this.coverage_report = prev;
            this.report_error = gettext('That change could not be saved');
            this.redraw(focus_key);
        }, this));
    },

    // team_notify_yours_view.js: personal quiet hours under "From your team" (Step 19, GET /team/quiet_hours,
    // POST /team/quiet_hours/personal). Held stories flush as a summary once quiet hours end.
    ensure_personal_quiet_hours: function (team) {
        if (!team || !team.team_id || this.personal_quiet_loaded || this.personal_quiet_loading) return;
        this.personal_quiet_loading = true;
        NEWSBLUR.assets.fetch_team_quiet_hours(team.team_id, _.bind(function (res) {
            this.personal_quiet_loading = false;
            this.personal_quiet_loaded = true;
            if (res && res.code > 0) {
                this.personal_quiet = res.personal || null;
                this.render();
            }
        }, this), _.bind(function () {
            this.personal_quiet_loading = false;
        }, this));
    },

    personal_quiet_draft_values: function () {
        var alerts = NEWSBLUR.team_alerts;
        if (this.personal_quiet_draft) return this.personal_quiet_draft;
        var win = this.personal_quiet;
        if (win) {
            return {
                enabled: true,
                start: alerts.minute_to_hhmm(win.start_minute),
                end: alerts.minute_to_hhmm(win.end_minute),
                timezone: win.timezone || alerts.browser_timezone()
            };
        }
        return {
            enabled: false,
            start: '22:00',
            end: '07:00',
            timezone: alerts.browser_timezone()
        };
    },

    make_personal_quiet_hours_block: function () {
        var alerts = NEWSBLUR.team_alerts;
        var draft = this.personal_quiet_draft_values();
        var on = !!draft.enabled;
        var summary = alerts.quiet_hours_summary(this.personal_quiet);
        var tz_list = alerts.timezone_choices(draft.timezone, alerts.browser_timezone());

        return $.make('div', {
            className: 'NB-team-notify-yours-rule NB-team-personal-quiet-block' + (on ? '' : ' NB-team-notify-yours-off')
        }, _.compact([
            $.make('div', { className: 'NB-team-notify-yours-head' }, [
                $.make('span', { className: 'NB-team-notify-yours-sentence NB-team-notify-yours-lead' }, [
                    $.make('b', gettext('Personal quiet hours'))
                ]),
                $.make('span', {
                    className: 'NB-team-notify-yours-status' + (this.personal_quiet_saving || this.personal_quiet_saved ? ' NB-visible' : ''),
                    role: 'status'
                }, this.personal_quiet_saving ? gettext('Saving...') : this.personal_quiet_saved ? gettext('Saved') : ''),
                $.make('button', {
                    type: 'button',
                    role: 'switch',
                    'aria-checked': on ? 'true' : 'false',
                    'aria-label': gettext('Enable personal quiet hours for team notifications'),
                    className: 'NB-team-notify-switch NB-team-personal-quiet-switch' + (on ? ' NB-active' : ''),
                    'data-focus': 'personal-quiet:switch'
                }, [$.make('span', { className: 'NB-team-notify-switch-knob' })])
            ]),
            $.make('div', { className: 'NB-team-notify-quiet NB-team-notify-yours-set-by' },
                gettext('Hold non-critical team alerts during these hours and send a summary when they end. Unread escalations still come through.')),
            on && $.make('div', { className: 'NB-team-quiet-controls NB-team-personal-quiet-controls' }, [
                $.make('input', {
                    type: 'time',
                    className: 'NB-team-input NB-team-personal-quiet-start',
                    value: draft.start,
                    disabled: this.personal_quiet_saving,
                    'aria-label': gettext('Quiet hours start time')
                }),
                $.make('span', { className: 'NB-team-shift-dash' }, '–'),
                $.make('input', {
                    type: 'time',
                    className: 'NB-team-input NB-team-personal-quiet-end',
                    value: draft.end,
                    disabled: this.personal_quiet_saving,
                    'aria-label': gettext('Quiet hours end time')
                }),
                $.make('select', {
                    className: 'NB-team-personal-quiet-tz',
                    disabled: this.personal_quiet_saving,
                    'aria-label': gettext('Quiet hours timezone')
                }, _.map(tz_list, function (tz) {
                    return $.make('option', { value: tz, selected: tz === draft.timezone }, tz);
                })),
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-green NB-team-personal-quiet-save',
                    disabled: this.personal_quiet_saving
                }, gettext('Save'))
            ]),
            $.make('div', { className: 'NB-team-notice-result' }, [
                this.make_glyph('moon'),
                this.personal_quiet ?
                    interpolate(gettext('Active: %(window)s.'), { window: summary }, true) :
                    gettext('Off. Team notifications follow your rules and the team\'s quiet hours.')
            ]),
            this.personal_quiet_error && $.make('div', { className: 'NB-team-notify-yours-error', role: 'alert' }, this.personal_quiet_error)
        ]));
    },

    update_personal_quiet_draft: function () {
        var cur = this.personal_quiet_draft_values();
        this.personal_quiet_draft = {
            enabled: true,
            start: this.$('.NB-team-personal-quiet-start').val() || cur.start,
            end: this.$('.NB-team-personal-quiet-end').val() || cur.end,
            timezone: this.$('.NB-team-personal-quiet-tz').val() || cur.timezone
        };
        this.personal_quiet_error = null;
    },

    press_personal_quiet_switch: function (e) {
        e.preventDefault();
        if (this.personal_quiet_saving) return;
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        if (!team || !team.team_id) return;
        var focus_key = $(e.currentTarget).attr('data-focus');
        var cur = this.personal_quiet_draft_values();
        if (!cur.enabled) {
            this.personal_quiet_draft = {
                enabled: true,
                start: cur.start || '22:00',
                end: cur.end || '07:00',
                timezone: cur.timezone || NEWSBLUR.team_alerts.browser_timezone()
            };
            this.personal_quiet_error = null;
            this.redraw(focus_key);
            return;
        }
        // Turning off clears saved personal quiet hours immediately.
        if (!this.personal_quiet) {
            this.personal_quiet_draft = null;
            this.personal_quiet_error = null;
            this.redraw(focus_key);
            return;
        }
        this.personal_quiet_saving = true;
        this.personal_quiet_error = null;
        this.redraw(focus_key);
        NEWSBLUR.assets.save_team_quiet_hours(team.team_id, 'personal', {
            start_minute: '',
            end_minute: '',
            timezone: ''
        }, _.bind(function (res) {
            this.personal_quiet_saving = false;
            if (res && res.code > 0) {
                this.personal_quiet = res.personal || null;
                this.personal_quiet_draft = null;
                this.personal_quiet_saved = true;
                this.redraw(focus_key);
                _.delay(_.bind(function () {
                    this.personal_quiet_saved = false;
                    this.render();
                }, this), 2000);
            } else {
                this.personal_quiet_error = (res && res.message) || gettext('That change could not be saved');
                this.redraw(focus_key);
            }
        }, this), _.bind(function () {
            this.personal_quiet_saving = false;
            this.personal_quiet_error = gettext('That change could not be saved');
            this.redraw(focus_key);
        }, this));
    },

    save_personal_quiet_hours: function (e) {
        e.preventDefault();
        if (this.personal_quiet_saving) return;
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        if (!team || !team.team_id) return;
        var alerts = NEWSBLUR.team_alerts;
        var cur = this.personal_quiet_draft_values();
        var start_val = this.$('.NB-team-personal-quiet-start').val() || cur.start;
        var end_val = this.$('.NB-team-personal-quiet-end').val() || cur.end;
        var tz_val = this.$('.NB-team-personal-quiet-tz').val() || cur.timezone;
        var check = alerts.validate_window(start_val, end_val, tz_val);
        if (!check.valid) {
            this.personal_quiet_draft = { enabled: true, start: start_val, end: end_val, timezone: tz_val };
            this.personal_quiet_error = check.error;
            this.render();
            return;
        }
        this.personal_quiet_saving = true;
        this.personal_quiet_error = null;
        this.render();
        NEWSBLUR.assets.save_team_quiet_hours(team.team_id, 'personal', {
            start_minute: check.start_minute,
            end_minute: check.end_minute,
            timezone: check.timezone
        }, _.bind(function (res) {
            this.personal_quiet_saving = false;
            if (res && res.code > 0) {
                this.personal_quiet = res.personal || null;
                this.personal_quiet_draft = null;
                this.personal_quiet_saved = true;
                this.render();
                _.delay(_.bind(function () {
                    this.personal_quiet_saved = false;
                    this.render();
                }, this), 2000);
            } else {
                this.personal_quiet_error = (res && res.message) || gettext('That change could not be saved');
                this.render();
            }
        }, this), _.bind(function () {
            this.personal_quiet_saving = false;
            this.personal_quiet_error = gettext('That change could not be saved');
            this.render();
        }, this));
    }

});
