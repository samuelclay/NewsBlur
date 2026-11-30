// reader_team_join.js: the join screen a person sees when they open an invite to a team (apps/team, an email invite
// or a join link, both TeamInvite.join_url). It says which team and who invited them, what joining means and what
// stays private, and what happens to a plan they pay for themselves, then joins on their word. Every answer the
// server can give (apps/team/views.py invite_preview and accept_invite) has its own screen (common/team_join.js).
// Built from the team dialog's pieces (common/settings_dialog.js, reader.css "Team dialog"). A visitor who isn't
// signed in sees it on the welcome page, and the invite waits until they have logged in or signed up.

NEWSBLUR.ReaderTeamJoin = function (options) {
    var defaults = {
        width: Math.min(760, $(window).width() - 48)
    };

    this.options = $.extend({}, defaults, options);
    this.model = NEWSBLUR.assets;
    this.token = this.options.token;
    this.signed_in = !!this.options.signed_in;
    this.state = { kind: 'loading' };
    this.busy = false;
    this.error = null;
    this.runner();
};

NEWSBLUR.ReaderTeamJoin.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderTeamJoin.prototype.constructor = NEWSBLUR.ReaderTeamJoin;

// ===================
// = Opening it      =
// ===================

_.extend(NEWSBLUR.ReaderTeamJoin, {

    storage: function () {
        try {
            return window.localStorage;
        } catch (e) {
            return null;
        }
    },

    // reader_team_join.js: an invite link opened (views/feed_list_view.js load_url_next_param). Signed out, the
    // invite is kept in the browser and in the welcome page's login form, so it comes back to this screen once the
    // visitor has logged in or signed up (open_saved). Signed in, the link itself is enough.
    open_from_link: function (token) {
        if (!token) return;
        var storage = NEWSBLUR.ReaderTeamJoin.storage();
        var signed_in = !!NEWSBLUR.Globals.is_authenticated;
        if (signed_in) {
            NEWSBLUR.team_join.forget_token(storage);
        } else {
            NEWSBLUR.team_join.remember_token(storage, token, Date.now());
            NEWSBLUR.ReaderTeamJoin.keep_in_login_form(token);
        }
        NEWSBLUR.ReaderTeamJoin.open(token, signed_in);
    },

    // reader_team_join.js: the invite a visitor opened before logging in or signing up, once they are back in the
    // reader. It opens once.
    open_saved: function () {
        var token = NEWSBLUR.team_join.take_token(NEWSBLUR.ReaderTeamJoin.storage(), Date.now());
        if (token) NEWSBLUR.ReaderTeamJoin.open(token, true);
    },

    open: function (token, signed_in) {
        if (NEWSBLUR.ReaderTeamJoin.opened == token) return;
        NEWSBLUR.ReaderTeamJoin.opened = token;
        NEWSBLUR.team_join_dialog = new NEWSBLUR.ReaderTeamJoin({ token: token, signed_in: signed_in });
    },

    // reader_team_join.js: logging in from the welcome page (templates/reader/welcome.xhtml) goes to the form's
    // next, so it comes back to the invite (apps/reader/views.py login).
    keep_in_login_form: function (token) {
        $('.NB-welcome-header-formcard input[name=next]').val(NEWSBLUR.team_join.join_path(token));
    }
});

_.extend(NEWSBLUR.ReaderTeamJoin.prototype, NEWSBLUR.SettingsDialog, {

    runner: function () {
        this.options.onOpen = _.bind(function () {
            this.resize();
        }, this);
        this.make_modal();
        this.bind_events();
        this.open_modal();
        this.load();
    },

    make_modal: function () {
        this.$modal = $.make('div', { className: 'NB-modal-preferences NB-modal-team NB-modal-team-join NB-team-single NB-modal' }, [
            $.make('h2', { className: 'NB-modal-title' }, [
                $.make('div', { className: 'NB-icon' }),
                gettext('Join a team')
            ]),
            $.make('div', { className: 'NB-team-body' }, [
                $.make('div', { className: 'NB-tab NB-active NB-team-loading' }, [
                    $.make('div', { className: 'NB-modal-loading NB-active' })
                ])
            ])
        ]);
    },

    // reader_team_join.js: what the invite is for, and for someone on a team, which team that is, so the screen
    // can say they are on it already or have to leave it first. An account on no team asks nothing more.
    load: function () {
        var answers = { preview: null, team: null };
        var waiting = 1;
        var finish = _.bind(function () {
            waiting -= 1;
            if (waiting) return;
            this.state = NEWSBLUR.team_join.preview_state(answers.preview, { signed_in: this.signed_in, team: answers.team });
            this.render();
        }, this);
        if (this.signed_in && NEWSBLUR.Globals.team_plan) {
            waiting += 1;
            this.model.fetch_team(function (data) {
                answers.team = data && data.team ? { name: data.team.name, role: data.team.role } : null;
                finish();
            }, finish);
        }
        this.model.fetch_team_invite_preview(this.token, function (response) {
            answers.preview = response;
            finish();
        }, function (response) {
            answers.preview = response;
            finish();
        });
    },

    // ===========
    // = Drawing =
    // ===========

    render: function () {
        if (!this.$modal) return;
        var state = this.state;
        var children;
        switch (state.kind) {
            case 'ready':
            case 'signed_out':
                children = this.make_invite(state);
                break;
            case 'joined':
                children = [this.make_notice('info', this.team_sentence(gettext('You joined %(team)s'), state.team && state.team.name),
                    gettext('Taking you to the team\'s folders...'))];
                break;
            case 'already_member':
                children = [
                    this.make_notice('info', this.team_sentence(gettext('You\'re already on %(team)s'), state.team_name),
                        gettext('Its folders are at the top of your feed list.')),
                    this.make_buttons([
                        this.make_button('NB-team-join-open-team', gettext('Open your team'), 'green'),
                        this.make_button('NB-team-join-close', gettext('Close'))
                    ])
                ];
                break;
            case 'on_other_team':
                children = [
                    this.make_notice('warning', state.team_name ?
                        this.team_sentence(gettext('You\'re on %(team)s'), state.team_name) :
                        gettext('You\'re on another team'), this.other_team_text(state)),
                    this.make_buttons([
                        this.make_button('NB-team-join-open-team', gettext('Open your team'), 'green'),
                        this.make_button('NB-team-join-close', gettext('Close'))
                    ])
                ];
                break;
            case 'refused':
                children = [
                    this.make_notice(state.reason == 'failed' ? 'error' : 'warning', this.refusal_title(state.reason),
                        this.refusal_text(state.reason) || state.message || gettext('Check your connection and try again.')),
                    this.make_buttons(_.compact([
                        state.reason == 'failed' && this.make_button('NB-team-join-retry', gettext('Try again'), 'green'),
                        this.make_button('NB-team-join-close', gettext('Close'))
                    ]))
                ];
                break;
            default:
                children = [$.make('div', { className: 'NB-modal-loading NB-active' })];
        }
        var $tab = $.make('div', { className: 'NB-tab NB-active NB-team-join-' + state.kind }, _.compact(children));
        $('.NB-team-body', this.$modal).empty().append($tab);
        this.resize();
        if (state.kind == 'signed_out') this.name_team_on_welcome_page(state.invite);
    },

    make_invite: function (state) {
        var invite = state.invite;
        var team = invite.team_name;
        var title = invite.inviter ?
            this.make_sentence(gettext('%(inviter)s invited you to join %(team)s'), { inviter: invite.inviter, team: team }, ['inviter', 'team']) :
            this.make_sentence(gettext('You\'re invited to join %(team)s'), { team: team }, ['team']);
        var people = interpolate(ngettext('%(count)s person is on the team now.', '%(count)s people are on the team now.', invite.member_count), { count: invite.member_count }, true);
        var role = invite.role == 'manager' ? gettext('You\'d join as a manager.') : gettext('You\'d join as a member.');
        var own_plan = state.kind == 'ready' && state.own_plan && state.own_plan.message ? state.own_plan : null;

        return [
            this.make_notice('accent NB-team-join-invitation', title, people + ' ' + role),
            state.other_email && this.make_notice('warning', gettext('This invite was sent to another email address'),
                gettext('You can still join with this account. Each email invite works once, so the person it was sent to would need a new one.')),
            this.make_group(gettext('What joining means'), [
                this.make_row('NB-team-about', gettext('Premium Pro'), null, this.make_paragraph(
                    gettext('Your seat comes with Premium Pro. The team shares one Premium Pro allowance: 10,000 sites and 10 hours of Listen a week between you.'))),
                this.make_row('NB-team-about', gettext('Team folders'), null, this.make_paragraph(
                    gettext('The team\'s folders appear at the top of your feed list, above your own.'))),
                this.make_row('NB-team-about', gettext('Shared reading'), null, this.make_paragraph(
                    gettext('Reading in team folders is shared. A story anyone reads there is read for everyone, and teammates can see who read it. A site that is in a team folder is shared wherever it sits in your feed list.')))
            ]),
            this.make_group(gettext('What stays yours'), [
                this.make_row('NB-team-about', gettext('Your own sites'), null, this.make_paragraph(
                    gettext('Your own sites, folders, training, saved stories and reading stay private. Nobody on the team sees them, and nothing is copied into or out of your account.'))),
                this.make_row('NB-team-about', gettext('Leaving'), null, this.make_paragraph(
                    gettext('You can leave whenever you like, and your account goes back to its own plan right away.')))
            ]),
            own_plan && this.make_group(gettext('The plan you pay for'), [
                this.make_row('NB-team-join-own-plan', gettext('Your plan'), null, _.compact([
                    this.make_paragraph(own_plan.message),
                    own_plan.manage_url && $.make('div', { className: 'NB-team-buttons' }, [
                        $.make('a', {
                            className: 'NB-modal-submit-button NB-modal-submit-grey NB-team-join-manage',
                            href: own_plan.manage_url,
                            target: '_blank',
                            rel: 'noopener'
                        }, own_plan.subscription == 'play' ? gettext('Open Google Play subscriptions') : gettext('Open App Store subscriptions'))
                    ])
                ]))
            ]),
            state.kind == 'signed_out' && this.make_notice('info NB-team-join-signin', gettext('Log in or create an account to join'),
                gettext('Joining needs a NewsBlur account. Use the one you have, or make one. This invite waits for you while you do.')),
            this.make_buttons(state.kind == 'signed_out' ? [
                this.make_button('NB-team-join-login', gettext('Log in'), 'green'),
                this.make_button('NB-team-join-signup', gettext('Create an account')),
                this.make_button('NB-team-join-close', gettext('Not now'))
            ] : [
                this.make_button('NB-team-join-accept', this.busy ? gettext('Joining...') :
                    interpolate(gettext('Join %(team)s'), { team: team }, true), 'green', this.busy),
                this.make_button('NB-team-join-close', gettext('Not now'), null, this.busy)
            ]),
            this.error && $.make('div', { className: 'NB-preference-error NB-team-error', role: 'alert' }).text(this.error)
        ];
    },

    other_team_text: function (state) {
        if (!state.team_name) {
            return state.message || gettext('You can only be on one team at a time. Leave your current team first, then open this invite again.');
        }
        return interpolate(state.owner ?
            gettext('Each account can be on one team. To join this one, hand %(team)s to a teammate from its Members tab, leave it, then open this invite again.') :
            gettext('Each account can be on one team. To join this one, leave %(team)s from its Members tab, then open this invite again.'),
        { team: state.team_name }, true);
    },

    refusal_title: function (reason) {
        var titles = {
            invite_not_found: gettext('This invite isn\'t valid'),
            invite_expired: gettext('This invite has expired'),
            invite_revoked: gettext('This invite was cancelled'),
            invite_used: gettext('This invite was already used'),
            team_inactive: gettext('This team isn\'t taking teammates right now'),
            seat_limit: gettext('This team is full'),
            removed_by_team: gettext('You were removed from this team')
        };
        return titles[reason] || gettext('That didn\'t load');
    },

    // reader_team_join.js: what happened and what to do next, for each reason the server gives (apps/team/models.py
    // TeamInvite.refusal_reason and accept). A reason this screen doesn't know shows the server's own message.
    refusal_text: function (reason) {
        var texts = {
            invite_not_found: gettext('Check that the whole link was copied, or ask the team for a new invite.'),
            invite_expired: gettext('Email invites last 14 days. Ask the team for a new one.'),
            invite_revoked: gettext('A manager cancelled it, or made a new join link in its place. Ask the team for a new one.'),
            invite_used: gettext('Each email invite works once, and someone has joined with this one. Ask the team for a new one.'),
            team_inactive: gettext('The team\'s plan has ended, so it can\'t take new teammates. Once its owner renews the plan, try this invite again.'),
            seat_limit: gettext('All of its seats are taken. Ask the team\'s owner to free one up.'),
            removed_by_team: gettext('Only a new email invite brings you back. Ask a manager on the team to send you one.')
        };
        return texts[reason] || null;
    },

    // reader_team_join.js: the welcome page names the team beside its login and signup forms, so the invite is
    // still in sight once this screen is closed.
    name_team_on_welcome_page: function (invite) {
        var $card = $('.NB-welcome-header-formcard');
        if (!$card.length || !invite) return;
        $('.NB-welcome-team-invite', $card).remove();
        $card.prepend($.make('div', { className: 'NB-welcome-team-invite' }, [
            $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
            $.make('span', this.make_sentence(gettext('Log in or sign up to join %(team)s'), { team: invite.team_name }, ['team']))
        ]));
    },

    make_notice: function (kind, title, text) {
        return $.make('div', { className: 'NB-team-notice NB-team-notice-' + kind, role: kind == 'error' ? 'alert' : 'status' }, _.compact([
            title && $.make('div', { className: 'NB-team-notice-title' }, _.isString(title) ? [document.createTextNode(title)] : title),
            text && $.make('div', { className: 'NB-team-notice-text' }).text(text)
        ]));
    },

    make_paragraph: function (text) {
        return $.make('div', { className: 'NB-team-text' }).text(text);
    },

    make_buttons: function (buttons) {
        return $.make('div', { className: 'NB-team-buttons NB-team-join-buttons' }, buttons);
    },

    make_button: function (class_name, label, color, disabled) {
        return $.make('button', {
            type: 'button',
            className: 'NB-modal-submit-button NB-modal-submit-' + (color || 'grey') + ' ' + class_name,
            disabled: !!disabled
        }).text(label);
    },

    // reader_team_join.js: a translated sentence with names in it, the names in bold and kept as text.
    make_sentence: function (message, values, bold) {
        var nodes = {};
        _.each(values, function (value, key) {
            nodes[key] = _.contains(bold || [], key) ? $.make('b', { dir: 'auto' }).text(String(value))[0] : String(value);
        });
        return NEWSBLUR.utils.interpolate_nodes(message, nodes);
    },

    team_sentence: function (message, team_name) {
        return this.make_sentence(message, { team: team_name || gettext('the team') }, ['team']);
    },

    // ===========
    // = Actions =
    // ===========

    // reader_team_join.js: joins (apps/team/views.py accept_invite). Joining gives the account Premium Pro and the
    // team's folders, which the reader shows once it loads again, with one line saying so (reader.js
    // show_team_joined).
    join: function () {
        if (this.busy || this.state.kind != 'ready') return;
        this.busy = true;
        this.error = null;
        this.render();
        var answered = _.bind(function (response) {
            this.busy = false;
            if (response && (response.code == 1 || response.reason)) {
                this.state = NEWSBLUR.team_join.accept_state(response, this.state);
                this.render();
                if (this.state.kind == 'joined') {
                    _.delay(function () { window.location.href = NEWSBLUR.team_join.JOINED_URL; }, 700);
                }
                return;
            }
            this.error = gettext('That didn\'t go through. Check your connection and try again.');
            this.render();
        }, this);
        this.model.team_action('accept_invite', { token: this.token }, answered, answered);
    },

    // reader_team_join.js: the welcome page's forms take over, with the invite kept until the visitor is back.
    show_welcome_form: function (segment) {
        this.close(function () {
            $('.NB-welcome-header-segment .NB-segment-' + segment).trigger('click');
            if (NEWSBLUR.welcome && NEWSBLUR.welcome.$el) {
                NEWSBLUR.welcome.$el.scrollTo(0, NEWSBLUR.motion.duration(400), { queue: false });
            }
            _.delay(function () {
                $('.NB-formcard-panel.NB-active input[type=text]').filter(':visible').first().focus();
            }, 450);
        });
    },

    bind_events: function () {
        var self = this;
        var on = function (selector, handler) {
            self.$modal.on('click', selector, function (e) {
                e.preventDefault();
                if ($(this).is(':disabled')) return;
                handler.call(self, $(this), e);
            });
        };
        on('.NB-team-join-accept', function () { this.join(); });
        on('.NB-team-join-close', function () { this.close(); });
        on('.NB-team-join-retry', function () {
            this.state = { kind: 'loading' };
            this.render();
            this.load();
        });
        on('.NB-team-join-open-team', function () {
            this.close(function () {
                NEWSBLUR.reader.open_team_modal();
            });
        });
        on('.NB-team-join-login', function () { this.show_welcome_form('login'); });
        on('.NB-team-join-signup', function () { this.show_welcome_form('signup'); });
    }

});
