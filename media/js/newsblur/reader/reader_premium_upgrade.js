NEWSBLUR.ReaderPremiumUpgrade = function (options) {
    options = options || {};
    var defaults = {
        'width': 1050,
        'height': 'auto',
        'onOpen': _.bind(function () {
            // Resize after a brief delay to let content render
            _.defer(_.bind(this.resize_modal, this));
            _.defer(_.bind(this.show_requested_team_row, this));
        }, this),
        'onClose': _.bind(function () {
            dialog.data.hide().empty().remove();
            dialog.container.hide().empty().remove();
            dialog.overlay.fadeOut(200, function () {
                dialog.overlay.empty().remove();
                $.modal.close(callback);
            });
            $('.NB-modal-holder').empty().remove();
        }, this)
    };

    this.options = $.extend({}, defaults, options);
    this.model = NEWSBLUR.assets;
    this.runner();
};

NEWSBLUR.ReaderPremiumUpgrade.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderPremiumUpgrade.prototype.constructor = NEWSBLUR.ReaderPremiumUpgrade;

_.extend(NEWSBLUR.ReaderPremiumUpgrade.prototype, {

    runner: function () {
        this.listen_hours = this.initial_listen_hours();
        // reader_premium_upgrade.js: the "For teams" row (common/team_plans.js). team_confirm is the card whose
        // switch is being asked about in place, and contact the "More than 10 teammates" form shown instead of
        // the cards.
        this.team_view = NEWSBLUR.team_plans.viewer(NEWSBLUR.Globals);
        this.team_confirm = null;
        this.contact = { open: false, sent: null, error: null, busy: false, values: {} };
        this.make_modal();
        this.bind_team_events();
        this.apply_listen_hours();
        this.highlight_feature();
        this.make_paypal_button();
        this.open_modal();
        this.$modal.bind('mousedown', $.rescope(this.handle_mousedown, this));
        // Click rather than mousedown, so Enter and Space on a focused option choose it too.
        this.$modal.on('click', '.NB-listen-hours-option', _.bind(function (e) {
            e.preventDefault();
            this.choose_listen_hours($(e.currentTarget).data('hours'));
        }, this));
        this.$modal.on('keydown', '.NB-listen-hours', _.bind(function (e) {
            if (!_.contains(['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'], e.key)) return;
            e.preventDefault();
            this.choose_listen_hours(this.listen_hours == 10 ? 1 : 10);
            this.$modal.find('.NB-listen-hours-option[aria-checked=true]').focus();
        }, this));
    },

    // reader_premium_upgrade.js: Highlight the feature line that prompted this
    // upgrade (e.g. options.highlight_feature = 'briefing' from a briefing callout).
    highlight_feature: function () {
        if (!this.options.highlight_feature) return;
        this.$modal.find('li.NB-feature-' + this.options.highlight_feature)
            .addClass('NB-premium-feature-highlighted');
    },

    make_modal: function () {
        var self = this;
        var $creditcards = $.make('div', { className: 'NB-creditcards' }, [
            $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + "/img/reader/cc_stripe.svg" }),
            $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + "/img/reader/cc_visa.svg" }),
            $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + "/img/reader/cc_mastercard.svg" }),
            $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + "/img/reader/cc_amex.svg" }),
            $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + "/img/reader/cc_discover.svg" })
        ]);

        this.$modal = $.make('div', { className: 'NB-modal-premium-upgrade NB-modal' }, [
            $.make('div', { className: 'NB-premium-upgrade-header' }, [
                $.make('h2', { className: 'NB-modal-title' }, [
                    $.make('div', { className: 'NB-icon' }),
                    gettext('Upgrade to Premium'),
                    $.make('div', { className: 'NB-icon-dropdown' })
                ]),
                (NEWSBLUR.Globals.is_premium_trial && $.make('div', { className: 'NB-premium-trial-badge' },
                    interpolate(ngettext("<strong>%(count)s day</strong> left in your premium trial", "<strong>%(count)s days</strong> left in your premium trial", NEWSBLUR.Globals.trial_days_remaining), {count: NEWSBLUR.Globals.trial_days_remaining}, true)
                ))
            ]),
            $.make('div', { className: 'NB-premium-tiers' }, [
                // Premium Tier
                $.make('div', { className: 'NB-premium-tier NB-premium-tier-premium' }, [
                    $.make('div', { className: 'NB-premium-tier-header' }, [
                        $.make('div', { className: 'NB-premium-tier-name' }, gettext('Premium')),
                        $.make('div', { className: 'NB-premium-tier-price' }, [
                            $.make('span', { className: 'NB-premium-tier-price-amount' }, '$36'),
                            $.make('span', { className: 'NB-premium-tier-price-period' }, gettext('/year'))
                        ])
                    ]),
                    $.make('ul', { className: 'NB-premium-tier-features NB-premium-tier-features-premium' }, [
                        $.make('li', { className: 'NB-premium-tier-includes' }, gettext('Everything in Free, plus:')),
                        $.make('li', { className: 'NB-1 NB-feature-site-limit' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Follow up to 1,024 sites')
                        ]),
                        $.make('li', { className: 'NB-2 NB-feature-update-frequency' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Sites updated up to 5x more often')
                        ]),
                        $.make('li', { className: 'NB-3 NB-feature-river' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('River of News (reading by folder)')
                        ]),
                        $.make('li', { className: 'NB-4 NB-feature-search' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Search sites and folders')
                        ]),
                        $.make('li', { className: 'NB-5 NB-feature-saved-tags' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Save stories with searchable tags')
                        ]),
                        $.make('li', { className: 'NB-6 NB-feature-privacy' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Privacy options for your blurblog')
                        ]),
                        $.make('li', { className: 'NB-7 NB-feature-saved-rss' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Custom RSS feeds for saved stories')
                        ]),
                        $.make('li', { className: 'NB-8 NB-feature-text-view' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Text view extracts the story')
                        ]),
                        $.make('li', { className: 'NB-9 NB-feature-discover' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Discover related stories and sites')
                        ]),
                        $.make('li', { className: 'NB-10 NB-feature-classifiers' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Natural language text and image classifiers, with 100 credits a month')
                        ])
                    ]),
                    $.make('div', { className: 'NB-premium-tier-actions' }, [
                        this.make_tier_buttons('premium', $creditcards.clone())
                    ])
                ]),
                // Archive Tier
                $.make('div', { className: 'NB-premium-tier NB-premium-tier-archive' }, [
                    $.make('div', { className: 'NB-premium-tier-header' }, [
                        $.make('div', { className: 'NB-premium-tier-name NB-premium-archive-name' }, gettext('Premium Archive')),
                        $.make('div', { className: 'NB-premium-tier-price' }, [
                            $.make('span', { className: 'NB-premium-tier-price-amount NB-premium-archive-price' }, '$99'),
                            $.make('span', { className: 'NB-premium-tier-price-period' }, gettext('/year'))
                        ])
                    ]),
                    $.make('ul', { className: 'NB-premium-tier-features NB-premium-tier-features-archive' }, [
                        $.make('li', { className: 'NB-premium-tier-includes' }, gettext('Everything in Premium, plus:')),
                        $.make('li', { className: 'NB-1 NB-feature-site-limit' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Follow up to 4,096 sites')
                        ]),
                        $.make('li', { className: 'NB-2 NB-feature-webfeeds' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Web Feeds from any website, even without RSS')
                        ]),
                        $.make('li', { className: 'NB-21 NB-feature-describe' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Find feeds by describing them')
                        ]),
                        this.make_archive_listen_feature(),
                        $.make('li', { className: 'NB-14 NB-feature-ask-ai' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Ask AI questions about stories')
                        ]),
                        this.make_relevance_feature(),
                        $.make('li', { className: 'NB-20 NB-feature-classifiers NB-feature-archive-credits' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('10,000 credits a month for natural language classifiers')
                        ]),
                        $.make('li', { className: 'NB-16 NB-feature-training-scope' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Apply training across a folder')
                        ]),
                        $.make('li', { className: 'NB-17 NB-feature-training-scope' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Apply training globally')
                        ]),
                        $.make('li', { className: 'NB-4 NB-feature-briefing' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Daily briefing with your top stories and keywords')
                        ]),
                        $.make('li', { className: 'NB-7 NB-feature-archive-forever' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Every story archived and searchable forever')
                        ]),
                        $.make('li', { className: 'NB-3 NB-feature-clustering' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Cluster duplicate stories across all your feeds')
                        ]),
                        $.make('li', { className: 'NB-9 NB-feature-text-training' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Train stories on full text content')
                        ]),
                        $.make('li', { className: 'NB-10 NB-feature-notifications' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Notifications on trained intelligence classifiers')
                        ]),
                        $.make('li', { className: 'NB-5 NB-feature-choose-mark-read' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Choose when stories are marked as read')
                        ]),
                        $.make('li', { className: 'NB-6 NB-feature-auto-mark-read' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Customize auto-read by site or folder')
                        ]),
                        $.make('li', { className: 'NB-8 NB-feature-backfill' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Feeds back-filled for complete archive')
                        ]),
                        $.make('li', { className: 'NB-11 NB-feature-discover' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Discover related stories across your archive')
                        ]),
                        $.make('li', { className: 'NB-12 NB-feature-export-folders' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Export trained stories from folders')
                        ]),
                        $.make('li', { className: 'NB-13 NB-feature-stay-unread' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Stories can stay unread forever')
                        ]),
                        $.make('li', { className: 'NB-15 NB-feature-date-filter' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Filter stories by date range')
                        ]),
                        $.make('li', { className: 'NB-18 NB-feature-mcp' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Connect AI agents with MCP server and CLI')
                        ])
                    ]),
                    $.make('div', { className: 'NB-premium-tier-actions NB-premium-archive-actions' }, [
                        $.make('div', { className: 'NB-premium-archive-plan', 'data-plan': 'archive' }, [
                            this.make_tier_buttons('archive', $creditcards.clone())
                        ]),
                        $.make('div', { className: 'NB-premium-archive-plan', 'data-plan': 'archive_extra' }, [
                            this.make_tier_buttons('archive_extra', $creditcards.clone())
                        ])
                    ])
                ]),
                // Pro Tier
                $.make('div', { className: 'NB-premium-tier NB-premium-tier-pro' }, [
                    $.make('div', { className: 'NB-premium-tier-header' }, [
                        $.make('div', { className: 'NB-premium-tier-name' }, gettext('Premium Pro')),
                        $.make('div', { className: 'NB-premium-tier-price' }, [
                            $.make('span', { className: 'NB-premium-tier-price-amount' }, '$29'),
                            $.make('span', { className: 'NB-premium-tier-price-period' }, gettext('/month'))
                        ])
                    ]),
                    $.make('ul', { className: 'NB-premium-tier-features NB-premium-tier-features-pro' }, [
                        $.make('li', { className: 'NB-premium-tier-includes' }, gettext('Everything in Archive, plus:')),
                        $.make('li', { className: 'NB-1 NB-feature-site-limit' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Follow up to 10,000 sites')
                        ]),
                        $.make('li', { className: 'NB-2 NB-feature-update-frequency' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('All feeds fetched every 5-15 minutes')
                        ]),
                        $.make('li', { className: 'NB-3 NB-feature-regex' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Train stories with regular expressions')
                        ]),
                        this.make_relevance_feature(true),
                        $.make('li', { className: 'NB-5 NB-feature-listen' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Listen to 10 hours of stories read aloud a week')
                        ]),
                        $.make('li', { className: 'NB-7 NB-feature-classifiers' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('100,000 credits a month for natural language classifiers')
                        ]),
                        $.make('li', { className: 'NB-feature-oauth' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Create OAuth applications')
                        ]),
                        $.make('li', { className: 'NB-4' }, [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            gettext('Priority support')
                        ]),
                        this.make_pro_team_link()
                    ]),
                    $.make('div', { className: 'NB-premium-tier-actions' }, [
                        this.make_tier_buttons('pro', $creditcards.clone())
                    ])
                ])
            ]),
            this.make_team_row($creditcards),
            // Bottom row: Free and Self-Hosted side by side
            $.make('div', { className: 'NB-premium-tiers-bottom' }, [
                // Free Tier
                $.make('div', { className: 'NB-premium-tier NB-premium-tier-free' }, [
                    $.make('div', { className: 'NB-premium-tier-header' }, [
                        $.make('div', { className: 'NB-premium-tier-name' }, gettext('Free'))
                    ]),
                    $.make('ul', { className: 'NB-premium-tier-features NB-premium-tier-features-free' }, [
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('Follow up to 64 sites'))
                        ]),
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('Real-time RSS updates'))
                        ]),
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('Train stories by author, tag, title'))
                        ]),
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('Public blurblog sharing'))
                        ]),
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('Save stories for later'))
                        ]),
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('iOS & Android apps'))
                        ])
                    ]),
                    (NEWSBLUR.Globals.is_premium_trial && $.make('div', { className: 'NB-premium-tier-actions' }, [
                        this.make_free_tier_status()
                    ]))
                ]),
                // Self-Hosted Tier
                $.make('div', { className: 'NB-premium-tier NB-premium-tier-selfhosted' }, [
                    $.make('div', { className: 'NB-premium-tier-header' }, [
                        $.make('div', { className: 'NB-premium-tier-label' }, gettext('DIY')),
                        $.make('div', { className: 'NB-premium-tier-name' }, gettext('Self-Hosted'))
                    ]),
                    $.make('ul', { className: 'NB-premium-tier-features NB-premium-tier-features-selfhosted' }, [
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('Run your own NewsBlur'))
                        ]),
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('Complete data ownership'))
                        ]),
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('One command with Docker'))
                        ]),
                        $.make('li', [
                            $.make('div', { className: 'NB-premium-bullet-image' }),
                            $.make('span', gettext('Customize with Claude Code'))
                        ])
                    ]),
                    $.make('div', { className: 'NB-premium-tier-actions' }, [
                        $.make('a', {
                            className: 'NB-premium-selfhosted-github NB-modal-submit-button NB-modal-submit-grey',
                            href: 'https://github.com/samuelclay/NewsBlur',
                            target: '_blank'
                        }, [
                            $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + '/img/reader/github-mark.svg', className: 'NB-github-icon' }),
                            gettext('View on GitHub')
                        ])
                    ])
                ])
            ]),
            // reader_premium_upgrade.js: "More than 10 teammates? Get in touch" opens here, in place of the plans.
            $.make('div', { className: 'NB-premium-contact NB-modal-preferences NB-modal-team' })
        ]);
    },

    // ================================
    // = For teams: the two team plans =
    // ================================

    // reader_premium_upgrade.js: the line at the foot of the Premium Pro card that brings the "For teams" row into
    // view. Someone already on a team has their team's plan in that row already.
    make_pro_team_link: function () {
        if (this.team_view.team_plan) return null;
        return $.make('li', { className: 'NB-premium-tier-team-link' }, NEWSBLUR.utils.interpolate_nodes(
            gettext('Reading with coworkers? %(see_team)s'),
            { see_team: $.make('button', { type: 'button', className: 'NB-premium-see-teams' }, gettext('See Premium Team'))[0] },
            function (text) { return $.make('span').text(text)[0]; }
        ));
    },

    // reader_premium_upgrade.js: the team plans and their features, as PREMIUM_TEAM.md "The upgrade dialog" words
    // them. Every seat carries Premium Pro, so the first card starts from Premium Pro.
    team_plan_details: function () {
        return {
            team: {
                name: gettext('Premium Team'),
                price: '$79',
                includes: gettext('Everything in Premium Pro, shared by the whole team, plus:'),
                features: [
                    gettext('Team folders that appear in every teammate\'s feed list'),
                    gettext('Add a site once and the whole team is following it'),
                    gettext('Shared read status, chosen folder by folder'),
                    gettext('See which teammates have read a story'),
                    gettext('Assign teammates to folders so every folder has an owner'),
                    gettext('Managers set notifications for the whole team'),
                    gettext('Check that every teammate\'s notifications are working'),
                    gettext('Send stories to Slack, Microsoft Teams or a webhook'),
                    gettext('Train a folder once for everybody'),
                    gettext('Sort team folders by relevance, one order taught by the whole team'),
                    gettext('One bill, with invoices')
                ]
            },
            team_enterprise: {
                name: gettext('Premium Team Enterprise'),
                price: '$129',
                includes: gettext('Everything in Premium Team, plus:'),
                features: [
                    gettext('Single sign-on with SAML or OIDC'),
                    gettext('Works with Okta, Microsoft Entra ID, Google Workspace and OneLogin'),
                    gettext('SCIM adds and removes teammates automatically'),
                    gettext('Verify your domain and coworkers join on signup'),
                    gettext('Require single sign-on for everyone on your domain'),
                    gettext('Single sign-on in the iOS and Android apps'),
                    gettext('Removing a teammate signs them out everywhere'),
                    gettext('White label reports, digests and public pages with your own branding'),
                    gettext('Audit log export, IP allow list and session limits'),
                    gettext('Data retention and full export')
                ]
            }
        };
    },

    make_team_row: function ($creditcards) {
        this.$creditcards = $creditcards;
        var note = NEWSBLUR.team_plans.own_plan_note(this.team_view);
        return $.make('div', { className: 'NB-premium-teams' }, _.compact([
            $.make('div', { className: 'NB-premium-teams-header' }, [
                $.make('div', { className: 'NB-premium-teams-title' }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                    gettext('For teams')
                ]),
                $.make('div', { className: 'NB-premium-teams-subtitle' },
                    gettext('Up to 10 NewsBlur accounts on one bill. Everyone keeps their own account with their own sites, and every teammate gets Premium Pro.'))
            ]),
            $.make('div', { className: 'NB-premium-teams-cards' }, _.map(NEWSBLUR.team_plans.TEAM_PLANS, this.make_team_card, this)),
            $.make('div', { className: 'NB-premium-teams-contact' }, NEWSBLUR.utils.interpolate_nodes(
                gettext('More than 10 teammates? %(get_in_touch)s'),
                { get_in_touch: $.make('button', { type: 'button', className: 'NB-premium-teams-contact-open' }, gettext('Get in touch.'))[0] },
                function (text) { return $.make('span').text(text)[0]; }
            )),
            note && $.make('div', { className: 'NB-premium-teams-note' }, this.own_plan_note_text(note))
        ]));
    },

    // reader_premium_upgrade.js: what the note under the row says to someone whose own plan a store bills
    // (common/team_plans.js own_plan_note).
    own_plan_note_text: function (note) {
        if (note.store == 'play') {
            return note.renewing ?
                gettext('You pay for your own plan through Google Play. Renewing your team doesn\'t cancel it: it keeps renewing until you cancel it in Google Play, and you\'re back on it if the team ends again.') :
                gettext('You pay for your own plan through Google Play. Starting a team doesn\'t cancel it: it keeps renewing until you cancel it in Google Play, and you\'re back on it if the team ever ends.');
        }
        return note.renewing ?
            gettext('You pay for your own plan through the App Store. Renewing your team doesn\'t cancel it: it keeps renewing until you cancel it in the App Store, and you\'re back on it if the team ends again.') :
            gettext('You pay for your own plan through the App Store. Starting a team doesn\'t cancel it: it keeps renewing until you cancel it in the App Store, and you\'re back on it if the team ever ends.');
    },

    make_team_card: function (plan) {
        var details = this.team_plan_details()[plan];
        var state = NEWSBLUR.team_plans.card(plan, this.team_view);
        return $.make('div', {
            className: 'NB-premium-tier NB-premium-tier-team NB-premium-tier-' + plan +
                (_.contains(['current', 'teammate', 'take_over', 'renew'], state.kind) ? ' NB-premium-tier-team-current' : ''),
            'data-plan': plan
        }, [
            $.make('div', { className: 'NB-premium-tier-header' }, [
                $.make('div', { className: 'NB-premium-tier-name' }, details.name),
                $.make('div', { className: 'NB-premium-tier-price' }, [
                    $.make('span', { className: 'NB-premium-tier-price-amount' }, details.price),
                    $.make('span', { className: 'NB-premium-tier-price-period' }, gettext('/month'))
                ]),
                $.make('div', { className: 'NB-premium-tier-seats' }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                    gettext('Up to 10 teammates')
                ])
            ]),
            $.make('ul', { className: 'NB-premium-tier-features NB-premium-tier-features-team' }, [
                $.make('li', { className: 'NB-premium-tier-includes' }, details.includes)
            ].concat(_.map(details.features, function (feature) {
                return $.make('li', [
                    $.make('div', { className: 'NB-premium-bullet-image' }),
                    $.make('span', feature)
                ]);
            }))),
            $.make('div', { className: 'NB-premium-tier-actions NB-premium-team-actions' }, this.make_team_card_actions(plan))
        ]);
    },

    // reader_premium_upgrade.js: what a team card offers this account (common/team_plans.js card). Every card ends
    // in something to do or a plain statement, never a button the server would turn away.
    make_team_card_actions: function (plan) {
        var state = NEWSBLUR.team_plans.card(plan, this.team_view);
        var plan_name = this.plan_name(plan);
        var team_plan_name = this.plan_name(this.team_view.team_plan);
        var date = this.format_team_date(state.date);
        var billing_button = $.make('button', { type: 'button', className: 'NB-premium-team-billing NB-modal-submit-button NB-modal-submit-grey' }, gettext('Billing'));

        if (this.team_confirm == plan) return this.make_team_confirm(state);

        var start_labels = {
            start: gettext('Start a team'),
            take_over: gettext('Take over the team'),
            renew: gettext('Renew your team'),
            renew_on: interpolate(gettext('Renew your team on %(plan)s'), { plan: plan_name }, true)
        };
        var start_notes = {
            take_over: interpolate(gettext('From then on you pay for the team, $%(price)s a month.'), { price: state.price }, true),
            renew: gettext('Your team\'s plan has ended. Paying for it again brings your team straight back, with everyone on it.'),
            renew_on: interpolate(gettext('Your team comes straight back, with everyone on it, on %(plan)s.'), { plan: plan_name }, true)
        };

        switch (state.kind) {
            case 'start':
            case 'take_over':
            case 'renew':
            case 'renew_on':
                return $.make('div', { className: 'NB-premium-tier-buttons' }, _.compact([
                    this.$creditcards.clone(),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-premium-team-start NB-modal-submit-button NB-modal-submit-green'
                    }, start_labels[state.kind]),
                    this.make_team_alternate(plan, state),
                    start_notes[state.kind] && $.make('div', { className: 'NB-premium-team-note' }, start_notes[state.kind]),
                    state.prorated && $.make('div', { className: 'NB-premium-prorate-message' }, gettext('Your subscription will be prorated'))
                ]));
            case 'take_over_comped':
                return this.make_team_status('active', gettext('NewsBlur comps this team, so taking it over costs nothing.'), null,
                    $.make('button', { type: 'button', className: 'NB-premium-team-members NB-modal-submit-button NB-modal-submit-green' }, gettext('Accept in the team dialog')));
            case 'current':
                var detail;
                if (state.pending_plan) {
                    detail = date ?
                        interpolate(gettext('Moves to %(plan)s on %(date)s'), { plan: this.plan_name(state.pending_plan), date: date }, true) :
                        interpolate(gettext('Moves to %(plan)s when this month ends'), { plan: this.plan_name(state.pending_plan) }, true);
                } else if (state.provider == 'app_store') {
                    detail = gettext('Billed through the App Store');
                } else if (state.provider == 'play') {
                    detail = gettext('Billed through Google Play');
                } else if (!_.contains(['stripe', 'paypal'], state.provider)) {
                    detail = gettext('NewsBlur comps your team');
                } else if (date) {
                    detail = interpolate(gettext('Paid through %(date)s'), { date: date }, true);
                }
                return this.make_team_status('active', gettext('Your team\'s plan'), detail, billing_button);
            case 'switch_up':
            case 'switch_down':
                var note;
                if (state.kind == 'switch_up') {
                    note = state.provider == 'paypal' ?
                        gettext('It starts right away, and the rest of this month is prorated. PayPal asks you to approve it.') :
                        gettext('It starts right away, and the rest of this month is prorated.');
                } else {
                    note = date ?
                        interpolate(gettext('Your team stays on %(current)s until %(date)s, then moves to %(plan)s.'), { current: team_plan_name, date: date, plan: plan_name }, true) :
                        interpolate(gettext('Your team stays on %(current)s until the month you\'ve paid for ends, then moves to %(plan)s.'), { current: team_plan_name, plan: plan_name }, true);
                }
                return $.make('div', { className: 'NB-premium-tier-buttons' }, _.compact([
                    $.make('button', {
                        type: 'button',
                        className: 'NB-premium-team-switch NB-modal-submit-button ' + (state.kind == 'switch_up' ? 'NB-modal-submit-green' : 'NB-modal-submit-grey')
                    }, interpolate(gettext('Switch to %(plan)s'), { plan: plan_name }, true)),
                    $.make('div', { className: 'NB-premium-team-note' }, note)
                ]));
            case 'switch_scheduled':
                return this.make_team_status('included', date ?
                    interpolate(gettext('Your team moves to %(plan)s on %(date)s'), { plan: plan_name, date: date }, true) :
                    interpolate(gettext('Your team moves to %(plan)s when this month ends'), { plan: plan_name }, true), null, billing_button);
            case 'store':
                return this.make_team_status('included', state.provider == 'play' ?
                    gettext('Your team\'s plan is billed through Google Play, so change it there.') :
                    gettext('Your team\'s plan is billed through the App Store, so change it there.'), null, billing_button);
            case 'comped':
                return this.make_team_status('included', gettext('NewsBlur comps your team, so its plan is changed by NewsBlur.'), null, billing_button);
            case 'teammate':
                return this.make_team_status('active', gettext('Your team\'s plan'), gettext('The team\'s owner manages it.'),
                    $.make('button', { type: 'button', className: 'NB-premium-team-billing NB-modal-submit-button NB-modal-submit-grey' }, gettext('See your team')));
            case 'teammate_other':
                return this.make_team_status('included', gettext('Only your team\'s owner can change its plan.'));
        }
        return null;
    },

    make_team_status: function (kind, text, detail, $button) {
        return $.make('div', { className: 'NB-premium-tier-status' }, _.compact([
            $.make('div', { className: 'NB-premium-tier-status-' + kind }, _.compact([
                $.make('div', { className: 'NB-premium-tier-status-icon' }),
                $.make('div', { className: 'NB-premium-tier-status-text' }, text),
                detail && $.make('div', { className: 'NB-premium-tier-status-detail' }, detail)
            ])),
            $button
        ]));
    },

    // reader_premium_upgrade.js: PayPal beside Stripe Checkout, as on the other cards. Someone PayPal already bills
    // is switched through PayPal and offered a card instead.
    make_team_alternate: function (plan, state) {
        if (state.alternate == 'card') {
            return $.make('div', { className: 'NB-provider-alternate' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-premium-team-card NB-modal-submit-button NB-modal-submit-grey'
                }, gettext('Switch to Credit Card'))
            ]);
        }
        return $.make('div', { className: 'NB-provider-alternate' }, NEWSBLUR.utils.interpolate_nodes(
            gettext('or subscribe with %(paypal_button)s'),
            { paypal_button: $.make('div', { className: 'NB-splash-link NB-paypal-button', 'data-plan': plan }, '') },
            function (text) {
                return $.trim(text) ? $.make('span', { className: 'NB-provider-text' }).text(text) : null;
            }
        ));
    },

    // reader_premium_upgrade.js: Stripe makes a switch the moment it is posted, so the card asks first, in place,
    // saying exactly what will happen.
    make_team_confirm: function (state) {
        var plan_name = this.plan_name(state.plan);
        var date = this.format_team_date(state.date);
        var question;
        if (state.kind == 'switch_up') {
            question = interpolate(gettext('Switch your team to %(plan)s now? Your card is charged the prorated difference for the rest of this month.'), { plan: plan_name }, true);
        } else if (state.kind == 'owner_switch_down') {
            question = date ?
                interpolate(gettext('End your team on %(date)s and move to %(plan)s? Everyone on the team goes back to their own plan that day.'), { plan: plan_name, date: date }, true) :
                interpolate(gettext('End your team when this month ends and move to %(plan)s? Everyone on the team goes back to their own plan that day.'), { plan: plan_name }, true);
        } else {
            question = date ?
                interpolate(gettext('Move your team to %(plan)s on %(date)s? It keeps %(current)s until then.'), { plan: plan_name, date: date, current: this.plan_name(this.team_view.team_plan) }, true) :
                interpolate(gettext('Move your team to %(plan)s when this month ends? It keeps %(current)s until then.'), { plan: plan_name, current: this.plan_name(this.team_view.team_plan) }, true);
        }
        return $.make('div', { className: 'NB-premium-team-confirm', role: 'group' }, [
            $.make('div', { className: 'NB-premium-team-confirm-question' }, question),
            $.make('div', { className: 'NB-premium-team-confirm-buttons' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-premium-team-confirm-yes NB-modal-submit-button NB-modal-submit-green',
                    'data-plan': state.plan
                }, state.kind == 'switch_up' ? gettext('Switch now') : gettext('Switch when the month ends')),
                $.make('button', { type: 'button', className: 'NB-premium-team-confirm-no NB-modal-submit-button NB-modal-submit-grey' }, gettext('Cancel'))
            ])
        ]);
    },

    format_team_date: function (date) {
        if (!date || !_.isFunction(date.toLocaleDateString)) return null;
        var language = document.documentElement.lang || 'en';
        return date.toLocaleDateString(language + '-u-nu-latn', { month: 'long', day: 'numeric', year: 'numeric' });
    },

    // reader_premium_upgrade.js: redraws one card's buttons, or a personal card's, after a confirm or a refusal.
    render_team_card: function (plan) {
        if (NEWSBLUR.team_plans.is_team_plan(plan)) {
            this.$modal.find('.NB-premium-tier-team[data-plan="' + plan + '"] .NB-premium-team-actions')
                .empty().append(this.make_team_card_actions(plan));
        } else {
            var $actions = this.$modal.find('.NB-premium-team-personal[data-plan="' + plan + '"]');
            $actions.replaceWith(this.make_team_member_tier_status(plan));
        }
        _.defer(_.bind(this.resize_modal, this));
    },

    // reader_premium_upgrade.js: what a team card's button does (common/team_plans.js action_request). Buying and
    // switching post to the same switch endpoints the other cards use, which the server checks again
    // (apps/profile/views.py switch_stripe_subscription and switch_paypal_subscription). Billing and the team
    // itself open in the team dialog.
    take_team_action: function (state, $button) {
        var action = state && state.action;
        if (!action) return;
        if (action.kind == 'team_dialog') {
            this.close(function () {
                NEWSBLUR.reader.open_team_modal({ tab: action.tab });
            });
            return;
        }
        if (NEWSBLUR.team_plans.switch_needs_confirming(action) && this.team_confirm != state.plan) {
            this.team_confirm = state.plan;
            this.render_team_card(state.plan);
            this.$modal.find('.NB-premium-team-confirm-yes').first().focus();
            return;
        }
        var request = NEWSBLUR.team_plans.action_request(action);
        if (!request) return;
        if ($button) {
            $button.prop('disabled', true).addClass('NB-disabled').text(action.provider == 'paypal' ?
                gettext('Loading PayPal...') : gettext('Loading checkout...'));
        }
        $.redirectPost(request.url, request.data);
    },

    cancel_team_confirm: function () {
        var plan = this.team_confirm;
        if (!plan) return false;
        this.team_confirm = null;
        this.render_team_card(plan);
        return true;
    },

    // reader_premium_upgrade.js: brings the "For teams" row into view and lights it once, from the Premium Pro
    // card's line, a callout (open_premium_upgrade_modal with plan "team" or highlight_feature "team") or the team
    // dialog's Change plan and Renew buttons.
    show_team_row: function (plan) {
        var $row = this.$modal && this.$modal.find('.NB-premium-teams');
        if (!$row || !$row.length || !$.contains(document, $row[0])) return;
        var $scroller = this.scroll_parent($row);
        if ($scroller) {
            var offset = $row[0].getBoundingClientRect().top - $scroller[0].getBoundingClientRect().top - 16;
            $scroller.stop(true).animate({ scrollTop: $scroller.scrollTop() + offset }, NEWSBLUR.motion.duration(360));
        }
        var $lit = NEWSBLUR.team_plans.is_team_plan(plan) ? $row.find('.NB-premium-tier-team[data-plan="' + plan + '"]') : $row;
        $lit.removeClass('NB-premium-teams-lit');
        _.defer(function () {
            $lit.addClass('NB-premium-teams-lit');
            _.delay(function () { $lit.removeClass('NB-premium-teams-lit'); }, 2400);
        });
    },

    show_requested_team_row: function () {
        if (this.team_row_requested) return;
        var plan = this.options.plan;
        if (!NEWSBLUR.team_plans.is_team_plan(plan) && plan != 'teams' && this.options.highlight_feature != 'team') return;
        this.team_row_requested = true;
        // reader_premium_upgrade.js: after resize_modal has set the dialog's height, so the scroll lands.
        _.delay(_.bind(function () { this.show_team_row(plan); }, this), 120);
    },

    // reader_premium_upgrade.js: the dialog scrolls in its container on a wide screen and in the sheet's wrap on a
    // phone (css/reader/mobile.css).
    scroll_parent: function ($el) {
        var $parent = $el.parent();
        while ($parent.length && $parent[0] !== document.body) {
            var overflow = $parent.css('overflow-y');
            if ((overflow == 'auto' || overflow == 'scroll') && $parent[0].scrollHeight > $parent[0].clientHeight) return $parent;
            $parent = $parent.parent();
        }
        return null;
    },

    // ==================================
    // = For teams: more than 10 seats  =
    // ==================================

    open_team_contact: function () {
        this.contact = { open: true, sent: null, error: null, busy: false, values: this.contact.values || {} };
        this.team_confirm = null;
        this.render_team_contact();
        this.$modal.addClass('NB-premium-contact-open');
        var $scroller = this.scroll_parent(this.$modal.find('.NB-premium-contact')) || $('#simplemodal-container');
        $scroller.scrollTop(0);
        _.defer(_.bind(this.resize_modal, this));
        this.$modal.find('.NB-premium-contact input[name=team_name]').focus();
    },

    // reader_premium_upgrade.js: back to the plans, at the row the form was opened from.
    close_team_contact: function () {
        if (!this.contact.open) return false;
        this.read_contact_values();
        this.contact.open = false;
        this.$modal.removeClass('NB-premium-contact-open');
        this.$modal.find('.NB-premium-contact').empty();
        _.defer(_.bind(this.resize_modal, this));
        _.defer(_.bind(function () {
            this.show_team_row();
            this.$modal.find('.NB-premium-teams-contact-open').focus();
        }, this));
        return true;
    },

    read_contact_values: function () {
        var $form = this.$modal.find('.NB-premium-contact');
        if (!$form.find('input[name=team_name]').length) return;
        this.contact.values = {
            team_name: $form.find('input[name=team_name]').val(),
            seats: $form.find('input[name=seats]').val(),
            note: $form.find('textarea[name=note]').val()
        };
    },

    // reader_premium_upgrade.js: the form is made of the team dialog's pieces (common/settings_dialog.js), the same
    // three fields as its own "More than 10 teammates?" row (reader_team.js make_more_seats_row).
    render_team_contact: function () {
        var dialog = NEWSBLUR.SettingsDialog;
        var contact = this.contact;
        var values = contact.values || {};
        var $sheet = this.$modal.find('.NB-premium-contact').empty();
        var $crumbs = $.make('div', { className: 'NB-team-crumbs NB-premium-contact-crumbs' }, [
            $.make('button', {
                type: 'button',
                className: 'NB-team-crumb-link NB-premium-contact-back',
                'aria-label': gettext('Back to the plans')
            }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-back', 'aria-hidden': 'true' }),
                gettext('Plans')
            ]),
            $.make('span', { className: 'NB-team-crumb-sep', 'aria-hidden': 'true' }, '›'),
            $.make('span', { className: 'NB-team-crumb-current' }, gettext('More than 10 teammates'))
        ]);
        var body;
        if (contact.sent) {
            body = [
                $.make('div', { className: 'NB-team-notice NB-team-notice-info', role: 'status' }, [
                    $.make('div', { className: 'NB-team-notice-title' }, gettext('Sent')),
                    $.make('div', { className: 'NB-team-notice-text' }).text(contact.sent),
                    $.make('div', { className: 'NB-team-notice-buttons' }, [
                        $.make('button', { type: 'button', className: 'NB-premium-contact-back NB-modal-submit-button NB-modal-submit-grey' }, gettext('Back to the plans'))
                    ])
                ])
            ];
        } else {
            body = [
                $.make('div', { className: 'NB-premium-contact-intro' },
                    gettext('Both team plans come with up to 10 teammates. Say how many seats you need and you\'ll get a reply by email.')),
                dialog.make_group(gettext('Get in touch'), [
                    dialog.make_row('NB-premium-contact-name', gettext('Team name'), null, [
                        $.make('input', { type: 'text', className: 'NB-team-input', name: 'team_name', maxlength: 100, dir: 'auto', value: values.team_name || '' })
                    ]),
                    dialog.make_row('NB-premium-contact-seats', gettext('Seats wanted'), gettext('More than 10'), [
                        $.make('input', { type: 'number', className: 'NB-team-input NB-premium-contact-seats-input', name: 'seats', min: 11, step: 1, value: values.seats || '' })
                    ]),
                    dialog.make_row('NB-premium-contact-note', gettext('Note'), gettext('If you like'), [
                        $.make('textarea', { className: 'NB-team-input', name: 'note', rows: 4, maxlength: 2000, dir: 'auto' }).val(values.note || '')
                    ])
                ]),
                $.make('div', { className: 'NB-team-buttons NB-premium-contact-buttons' }, [
                    $.make('button', {
                        type: 'button',
                        className: 'NB-premium-contact-send NB-modal-submit-button NB-modal-submit-green',
                        disabled: contact.busy
                    }, contact.busy ? gettext('Sending...') : gettext('Send')),
                    $.make('button', { type: 'button', className: 'NB-premium-contact-back NB-modal-submit-button NB-modal-submit-grey' }, gettext('Cancel'))
                ]),
                contact.error && $.make('div', { className: 'NB-preference-error NB-team-error NB-premium-contact-error', role: 'alert' }).text(contact.error)
            ];
        }
        $sheet.append([$crumbs].concat(_.compact(body)));
    },

    contact_problem_message: function (reason) {
        var messages = {
            invalid_name: gettext('Give the team a name of up to 100 characters.'),
            invalid_seats: gettext('Ask for more than 10 seats. Both team plans come with up to 10.'),
            note_too_long: gettext('That note is too long. Shorten it and send it again.')
        };
        return messages[reason] || gettext('That didn\'t go through. Check your connection and try again.');
    },

    // reader_premium_upgrade.js: checked here first with the server's own limits (common/team_plans.js
    // contact_problem), then sent to apps/team/views.py contact, whose refusal shows in the same place.
    send_team_contact: function () {
        if (this.contact.busy) return;
        this.read_contact_values();
        var values = this.contact.values;
        var problem = NEWSBLUR.team_plans.contact_problem(values);
        if (problem) {
            this.contact.error = this.contact_problem_message(problem);
            this.render_team_contact();
            return;
        }
        this.contact.busy = true;
        this.contact.error = null;
        this.render_team_contact();
        this.model.team_action('contact', {
            team_name: $.trim(values.team_name),
            seats: $.trim(values.seats),
            note: $.trim(values.note || '')
        }, _.bind(function (response) {
            this.contact.busy = false;
            this.contact.sent = (response && response.message) || gettext('Thanks, your request was sent. You\'ll get a reply by email.');
            this.contact.values = {};
            if (this.contact.open) {
                this.render_team_contact();
                _.defer(_.bind(this.resize_modal, this));
                this.$modal.find('.NB-premium-contact .NB-premium-contact-back').last().focus();
            }
        }, this), _.bind(function (response) {
            this.contact.busy = false;
            this.contact.error = response && response.reason ? (response.message || this.contact_problem_message(response.reason)) :
                this.contact_problem_message(null);
            if (this.contact.open) this.render_team_contact();
        }, this));
    },

    // ==========================
    // = For teams: the events  =
    // ==========================

    bind_team_events: function () {
        var self = this;
        var on = function (selector, handler) {
            self.$modal.on('click', selector, function (e) {
                e.preventDefault();
                if ($(this).is(':disabled')) return;
                handler.call(self, $(this), e);
            });
        };
        var card_plan = function ($button) {
            return $button.closest('[data-plan]').attr('data-plan');
        };

        on('.NB-premium-see-teams', function () { this.show_team_row(); });
        on('.NB-premium-team-start, .NB-premium-team-switch, .NB-premium-team-billing, .NB-premium-team-members', function ($button) {
            var plan = card_plan($button);
            var state = NEWSBLUR.team_plans.is_team_plan(plan) ?
                NEWSBLUR.team_plans.card(plan, this.team_view) :
                NEWSBLUR.team_plans.personal_card(plan, this.team_view);
            this.take_team_action(state, $button);
        });
        on('.NB-premium-team-card', function ($button) {
            var plan = card_plan($button);
            this.take_team_action({ plan: plan, action: { kind: 'checkout', provider: 'stripe', plan: plan } }, $button);
        });
        on('.NB-premium-team-confirm-yes', function ($button) {
            var plan = $button.attr('data-plan');
            var state = NEWSBLUR.team_plans.is_team_plan(plan) ?
                NEWSBLUR.team_plans.card(plan, this.team_view) :
                NEWSBLUR.team_plans.personal_card(plan, this.team_view);
            this.take_team_action(state, $button);
        });
        on('.NB-premium-team-confirm-no', function () { this.cancel_team_confirm(); });
        on('.NB-premium-teams-contact-open', function () { this.open_team_contact(); });
        on('.NB-premium-contact-back', function () { this.close_team_contact(); });
        on('.NB-premium-contact-send', function () { this.send_team_contact(); });
        this.$modal.on('keydown', '.NB-premium-contact input', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                self.send_team_contact();
            }
        });

        // reader_premium_upgrade.js: Esc steps back one level, a switch being asked about, then the contact form,
        // before simplemodal's own Esc (jquery.simplemodal-1.4.js) closes the dialog.
        this.escape_listener = function (e) {
            if (e.key != 'Escape' && e.keyCode != 27) return;
            if (!self.$modal || !$.contains(document, self.$modal[0])) return;
            if (self.cancel_team_confirm() || self.close_team_contact()) {
                e.preventDefault();
                e.stopPropagation();
            }
        };
        document.addEventListener('keydown', this.escape_listener, true);
    },

    handle_modal_closed: function () {
        if (this.escape_listener) document.removeEventListener('keydown', this.escape_listener, true);
        this.escape_listener = null;
        // reader_premium_upgrade.js: whoever opened the dialog can take the reader back to where they were, as the
        // order control does with its offer of Relevance (views/feed_options_popover.js open_relevance_upgrade).
        if (this.options.on_closed) this.options.on_closed();
    },

    // ============================================
    // = Premium Archive: 1 or 10 hours of Listen =
    // ============================================

    // reader_premium_upgrade.js: Premium Archive Extra is Premium Archive with 10 hours of Listen a month instead
    // of 1, so it is a toggle on the Archive card rather than its own card. Every account sees it, Pro included,
    // since a Pro subscriber can switch down to either plan.

    // reader_premium_upgrade.js: Sort by relevance (common/relevance_order.js) comes with Premium Archive and every plan
    // above it. The Archive card's row is the one the order control's offer highlights (highlight_feature
    // 'relevance'); the cards above list it under their own class, so only the plan the offer is for lights up.
    make_relevance_feature: function (listed_above) {
        return $.make('li', { className: listed_above ? 'NB-feature-relevance-listed' : 'NB-feature-relevance' }, [
            $.make('div', { className: 'NB-premium-bullet-image' }),
            gettext('Sort any folder by relevance, with More like this and Less like this')
        ]);
    },

    initial_listen_hours: function () {
        if (NEWSBLUR.Globals.is_archive_extra) return 10;
        // An Archive subscriber who came here from Listen has used up their hour, so start on 10 hours.
        if (NEWSBLUR.Globals.is_archive && this.options.highlight_feature == 'listen') return 10;
        return 1;
    },

    make_archive_listen_feature: function () {
        var make_option = _.bind(function (hours, plan, label, price) {
            var is_current = this.is_current_plan(plan) && !NEWSBLUR.Globals.is_premium_trial;
            return $.make('button', {
                type: 'button',
                role: 'radio',
                className: 'NB-listen-hours-option',
                'data-hours': hours
            }, [
                $.make('span', { className: 'NB-listen-hours-option-label' }, label),
                $.make('span', { className: 'NB-listen-hours-option-price' },
                    is_current ? gettext('Current plan') : interpolate(gettext('%(price)s/year'), { price: price }, true))
            ]);
        }, this);
        return $.make('li', { className: 'NB-19 NB-feature-listen NB-feature-listen-hours' }, [
            $.make('div', { className: 'NB-premium-bullet-image' }),
            $.make('div', { className: 'NB-listen-hours-title' }, gettext('Listen to 1 hour of stories read aloud a month')),
            $.make('div', {
                className: 'NB-listen-hours',
                role: 'radiogroup',
                'aria-label': gettext('Monthly listening')
            }, [
                $.make('div', { className: 'NB-listen-hours-thumb' }),
                make_option(1, 'archive', gettext('1 hour'), '$99'),
                make_option(10, 'archive_extra', gettext('10 hours'), '$159')
            ])
        ]);
    },

    apply_listen_hours: function () {
        var extra = this.listen_hours == 10;
        var $card = this.$modal.find('.NB-premium-tier-archive');
        $card.toggleClass('NB-premium-archive-extra', extra);
        $card.find('.NB-premium-archive-name').text(extra ? gettext('Premium Archive Extra') : gettext('Premium Archive'));
        $card.find('.NB-premium-archive-price').text(extra ? '$159' : '$99');
        $card.find('.NB-listen-hours-title').text(extra ?
            gettext('Listen to 10 hours of stories read aloud a month') :
            gettext('Listen to 1 hour of stories read aloud a month'));
        $card.find('.NB-listen-hours-option').each(_.bind(function (i, option) {
            var selected = $(option).data('hours') == this.listen_hours;
            $(option).attr('aria-checked', selected ? 'true' : 'false').attr('tabindex', selected ? '0' : '-1');
        }, this));
        $card.find('.NB-premium-archive-plan').each(function () {
            var plan = $(this).data('plan');
            $(this).toggleClass('NB-premium-archive-plan-hidden', (plan == 'archive_extra') != extra);
        });
    },

    choose_listen_hours: function (hours) {
        if (hours == this.listen_hours) return;
        this.listen_hours = hours;
        this.apply_listen_hours();
        _.defer(_.bind(this.resize_modal, this));
    },

    is_current_plan: function (plan) {
        if (plan === 'premium') return NEWSBLUR.Globals.is_premium && !NEWSBLUR.Globals.is_archive && !NEWSBLUR.Globals.is_pro;
        if (plan === 'archive') return NEWSBLUR.Globals.is_archive && !NEWSBLUR.Globals.is_archive_extra && !NEWSBLUR.Globals.is_pro;
        if (plan === 'archive_extra') return NEWSBLUR.Globals.is_archive_extra && !NEWSBLUR.Globals.is_pro;
        if (plan === 'pro') return NEWSBLUR.Globals.is_pro;
        return false;
    },

    make_tier_buttons: function (plan, $creditcards) {
        // reader_premium_upgrade.js: everyone on a team carries Premium Pro through it, whatever they pay for
        // themselves, so these cards say so instead of offering their own subscription.
        if (this.team_view.team_plan) return this.make_team_member_tier_status(plan);

        var is_trial = NEWSBLUR.Globals.is_premium_trial;
        var has_renewal = NEWSBLUR.Globals.premium_renewal;

        // Determine user's current tier level (0=free, 1=premium, 2=archive, 3=pro)
        var user_tier = this.get_user_tier();
        var plan_tier = this.get_plan_tier(plan);

        var is_current_plan = this.is_current_plan(plan);

        // Current plan with active renewal - show status
        if (is_current_plan && !is_trial && has_renewal) {
            return $.make('div', { className: 'NB-premium-tier-status' }, [
                $.make('div', { className: 'NB-premium-tier-status-active' }, [
                    $.make('div', { className: 'NB-premium-tier-status-icon' }),
                    $.make('div', { className: 'NB-premium-tier-status-text' }, interpolate(gettext("Your %(value_1)s subscription is active"), {value_1: this.plan_name(plan)}, true))
                ]),
                $.make('div', { className: 'NB-provider-button-change NB-modal-submit-button NB-modal-submit-grey' }, gettext('Change billing details'))
            ]);
        }

        // Current plan without renewal - show restart button
        if (is_current_plan && !is_trial && !has_renewal) {
            return $.make('div', { className: 'NB-premium-tier-buttons' }, [
                $.make('div', { className: 'NB-premium-tier-status-active' }, [
                    $.make('div', { className: 'NB-premium-tier-status-icon' }),
                    $.make('div', { className: 'NB-premium-tier-status-text' }, interpolate(gettext("Your %(value_1)s subscription is active"), {value_1: this.plan_name(plan)}, true))
                ]),
                $creditcards,
                $.make('div', {
                    className: 'NB-provider-button-' + plan + ' NB-modal-submit-button NB-modal-submit-green'
                }, interpolate(gettext("Restart your %(value_1)s subscription"), {value_1: this.plan_name(plan)}, true)),
                this.make_paypal_alternate(plan)
            ]);
        }

        // Trial user viewing their trial tier - show trial status and upgrade button
        if (is_trial && is_current_plan) {
            return $.make('div', { className: 'NB-premium-tier-buttons' }, [
                $.make('div', { className: 'NB-premium-tier-trial-status' }, [
                    gettext('You are trialing this plan')
                ]),
                $creditcards,
                $.make('div', {
                    className: 'NB-provider-button-' + plan + ' NB-modal-submit-button NB-modal-submit-green'
                }, interpolate(gettext("Upgrade to %(value_1)s"), {value_1: this.plan_name(plan)}, true)),
                this.make_paypal_alternate(plan)
            ]);
        }

        // Higher tier user viewing lower tier - show "includes everything" and, when the plan comes from a
        // Stripe or PayPal subscription that can move to a lower price, a switch option
        if (!is_trial && user_tier > plan_tier && user_tier > 0) {
            var current_plan_name = this.plan_name(this.get_plan_name_from_tier(user_tier));
            return $.make('div', { className: 'NB-premium-tier-status' }, [
                $.make('div', { className: 'NB-premium-tier-status-included' }, [
                    $.make('div', { className: 'NB-premium-tier-status-icon' }),
                    $.make('div', { className: 'NB-premium-tier-status-text' }, interpolate(gettext("Your %(value_1)s subscription includes everything above"), {value_1: current_plan_name}, true))
                ]),
                NEWSBLUR.Globals.can_switch_to_lower_plan && $.make('div', {
                    className: 'NB-provider-button-' + plan + ' NB-modal-submit-button NB-modal-submit-grey'
                }, interpolate(gettext("Switch to %(value_1)s"), {value_1: this.plan_name(plan)}, true))
            ]);
        }

        // Lower tier user viewing higher tier, or free/trial user - show upgrade button
        return $.make('div', { className: 'NB-premium-tier-buttons' }, [
            $creditcards,
            $.make('div', {
                className: 'NB-provider-button-' + plan + ' NB-modal-submit-button NB-modal-submit-green'
            }, interpolate(gettext("Upgrade to %(value_1)s"), {value_1: this.plan_name(plan)}, true)),
            this.make_paypal_alternate(plan),
            this.make_prorate_message(plan)
        ]);
    },

    // reader_premium_upgrade.js: a personal card for someone on a team (common/team_plans.js personal_card). The
    // owner of a team Stripe or PayPal bills can move to a plan of their own once the paid month ends.
    make_team_member_tier_status: function (plan) {
        var state = NEWSBLUR.team_plans.personal_card(plan, this.team_view);
        var team_plan_name = this.plan_name(this.team_view.team_plan);
        var plan_name = this.plan_name(plan);
        var date = this.format_team_date(state.date);
        var $wrap = $.make('div', { className: 'NB-premium-tier-status NB-premium-team-personal', 'data-plan': plan });
        if (this.team_confirm == plan) return $wrap.append(this.make_team_confirm(state));

        var text;
        if (state.kind == 'switch_scheduled') {
            text = date ?
                interpolate(gettext('Your team ends on %(date)s and you move to %(plan)s.'), { date: date, plan: plan_name }, true) :
                interpolate(gettext('Your team ends when this month ends and you move to %(plan)s.'), { plan: plan_name }, true);
        } else if (plan == 'pro') {
            text = interpolate(gettext('Premium Pro comes with your team\'s %(plan)s plan'), { plan: team_plan_name }, true);
        } else {
            text = interpolate(gettext('Your team\'s %(plan)s plan includes everything above'), { plan: team_plan_name }, true);
        }
        $wrap.append($.make('div', { className: 'NB-premium-tier-status-included' }, [
            $.make('div', { className: 'NB-premium-tier-status-icon' }),
            $.make('div', { className: 'NB-premium-tier-status-text' }, text)
        ]));
        if (state.kind == 'owner_switch_down') {
            $wrap.append([
                $.make('button', {
                    type: 'button',
                    className: 'NB-premium-team-switch NB-modal-submit-button NB-modal-submit-grey'
                }, interpolate(gettext('Switch to %(plan)s'), { plan: plan_name }, true)),
                $.make('div', { className: 'NB-premium-team-note' }, date ?
                    interpolate(gettext('Your team ends on %(date)s and this plan starts then.'), { date: date }, true) :
                    gettext('Your team ends when this month ends and this plan starts then.'))
            ]);
        }
        return $wrap;
    },

    get_user_tier: function () {
        // Returns user's current tier level: 0=free/trial, 1=premium, 2=archive, 2.5=archive extra, 3=pro
        if (NEWSBLUR.Globals.is_pro) return 3;
        if (NEWSBLUR.Globals.is_archive_extra) return 2.5;
        if (NEWSBLUR.Globals.is_archive) return 2;
        if (NEWSBLUR.Globals.is_premium && !NEWSBLUR.Globals.is_premium_trial) return 1;
        return 0;
    },

    get_plan_tier: function (plan) {
        // Returns tier level for a plan: 1=premium, 2=archive, 2.5=archive extra, 3=pro
        if (plan === 'pro') return 3;
        if (plan === 'archive_extra') return 2.5;
        if (plan === 'archive') return 2;
        if (plan === 'premium') return 1;
        return 0;
    },

    get_plan_name_from_tier: function (tier) {
        if (tier === 3) return 'pro';
        if (tier === 2.5) return 'archive_extra';
        if (tier === 2) return 'archive';
        if (tier === 1) return 'premium';
        return 'free';
    },

    plan_name: function (plan) {
        if (plan === 'premium') return gettext('Premium');
        if (plan === 'archive') return gettext('Premium Archive');
        if (plan === 'archive_extra') return gettext('Premium Archive Extra');
        if (plan === 'pro') return gettext('Premium Pro');
        if (plan === 'team') return gettext('Premium Team');
        if (plan === 'team_enterprise') return gettext('Premium Team Enterprise');
        return plan;
    },

    paypal_plan_id: function (plan) {
        if (NEWSBLUR.Globals.debug) {
            if (plan == 'premium') return "P-4RV31836YD8080909MHZROJY";
            if (plan == 'archive') return "P-2EG40290653242115MHZROQQ";
            if (plan == 'pro') return "P-1AE0908250058421JM565SVY";
        } else {
            if (plan == 'premium') return "P-48R22630SD810553FMHZONIY";
            if (plan == 'archive') return "P-5JM46230U31841226MHZOMZY";
            if (plan == 'archive_extra') return "P-42M09399PN6032344NMDG2LI";
            if (plan == 'pro') return "P-1AE0908250058421JM565SVY";
        }
        // reader_premium_upgrade.js: Archive Extra has no PayPal sandbox plan, so in development it has no
        // PayPal button.
        return null;
    },

    make_paypal_alternate: function (plan) {
        if (!this.paypal_plan_id(plan)) return;
        if (NEWSBLUR.Globals.active_provider === 'paypal') {
            return $.make('div', { className: 'NB-provider-alternate' }, [
                $.make('div', {
                    className: 'NB-stripe-button-switch-' + plan + ' NB-modal-submit-button NB-modal-submit-grey'
                }, gettext('Switch to Credit Card'))
            ]);
        }
        // reader_premium_upgrade.js: "or subscribe with [PayPal]" as one translated
        // sentence with the PayPal button as a placeholder.
        return $.make('div', { className: 'NB-provider-alternate' }, NEWSBLUR.utils.interpolate_nodes(
            gettext('or subscribe with %(paypal_button)s'),
            { paypal_button: $.make('div', { className: 'NB-splash-link NB-paypal-button', 'data-plan': plan }, '') },
            function (text) {
                return $.trim(text) ? $.make('span', { className: 'NB-provider-text' }).text(text) : null;
            }
        ));
    },

    make_prorate_message: function (plan) {
        if (!_.contains(['paypal', 'stripe'], NEWSBLUR.Globals.active_provider)) return;
        if (plan === 'premium') return; // No prorate for base premium
        return $.make('div', { className: 'NB-premium-prorate-message' },
            gettext('Your subscription will be prorated')
        );
    },

    make_free_tier_status: function () {
        var is_trial = NEWSBLUR.Globals.is_premium_trial;

        // Trial user - show when they'll become free
        if (is_trial) {
            var days = NEWSBLUR.Globals.trial_days_remaining;
            return $.make('div', { className: 'NB-premium-tier-free-status' }, [
                $.make('div', { className: 'NB-premium-tier-free-trial-notice' }, [
                    interpolate(ngettext("In %(count)s day, your premium trial ends and you'll return to Free", "In %(count)s days, your premium trial ends and you'll return to Free", days), {count: days}, true)
                ])
            ]);
        }

        // No footer needed for free or paid users
        return false;
    },

    make_paypal_button: function () {
        var self = this;
        jQuery.ajax({
            type: "GET",
            url: NEWSBLUR.URLs.paypal_checkout_js,
            dataType: "script",
            cache: true
        }).done(_.bind(function () {
            var $buttons = $(".NB-paypal-button");
            var buttons_to_render = $buttons.length;
            var buttons_rendered = 0;

            $buttons.each(function () {
                var $button = $(this);
                var plan = $button.data('plan');
                var plan_id = self.paypal_plan_id(plan);
                var random_id = 'paypal-' + Math.round(Math.random() * 100000);
                $button.attr('id', random_id);
                paypal.Buttons({
                    fundingSource: paypal.FUNDING.PAYPAL,
                    style: {
                        shape: 'rect',
                        color: 'silver',
                        layout: 'horizontal',
                        label: 'paypal',
                    },

                    createSubscription: function (data, actions) {
                        var subscribe = function (subscribe_plan_id) {
                            return actions.subscription.create({
                                'plan_id': subscribe_plan_id,
                                'application_context': {
                                    'shipping_preference': 'NO_SHIPPING',
                                    'user_action': 'SUBSCRIBE_NOW'
                                },
                                'custom_id': NEWSBLUR.Globals.user_id
                            });
                        };
                        // reader_premium_upgrade.js: a team plan's PayPal plan comes from the server, which
                        // refuses it to anyone who can't buy a team.
                        if (NEWSBLUR.team_plans.is_team_plan(plan)) {
                            return self.fetch_team_paypal_plan(plan).then(subscribe);
                        }
                        return subscribe(plan_id);
                    },

                    onApprove: function (data, actions) {
                        console.log('Paypal approve result', data.subscriptionID, JSON.stringify(data, null, 2));
                        if (NEWSBLUR.team_plans.is_team_plan(plan)) {
                            // The return page waits for the team, then opens the team dialog to name it.
                            actions.redirect(NEWSBLUR.URLs.paypal_return + '?plan=' + plan);
                        } else if (plan == "archive" || plan == "archive_extra") {
                            // The Archive return page waits for Archive Extra when its address names it.
                            actions.redirect(NEWSBLUR.URLs.paypal_archive_return + '?plan=' + plan);
                        } else if (plan == "pro") {
                            actions.redirect(NEWSBLUR.URLs.paypal_pro_return);
                        } else {
                            actions.redirect(NEWSBLUR.URLs.paypal_return);
                        }
                    },

                    onError: function (err) {
                        console.log(err);
                    }
                }).render('#' + random_id).then(function () {
                    buttons_rendered++;
                    if (buttons_rendered >= buttons_to_render) {
                        self.resize_modal();
                    }
                });
            });
        }, this));
    },

    // reader_premium_upgrade.js: the team plan PayPal subscribes to (apps/team/views.py paypal_plan), as a promise
    // the PayPal button waits on. A refusal shows under the card's button and opens nothing.
    fetch_team_paypal_plan: function (plan) {
        var self = this;
        var show_error = function (message) {
            var $actions = self.$modal.find('.NB-premium-tier-team[data-plan="' + plan + '"] .NB-premium-tier-buttons');
            $actions.find('.NB-premium-team-error').remove();
            $actions.append($.make('div', { className: 'NB-premium-team-error', role: 'alert' }).text(message));
            _.defer(_.bind(self.resize_modal, self));
        };
        return new Promise(function (resolve, reject) {
            self.model.fetch_team_paypal_plan(plan, function (response) {
                if (response && response.plan_id) {
                    resolve(response.plan_id);
                } else {
                    show_error(gettext('That didn\'t go through. Check your connection and try again.'));
                    reject(new Error('no plan'));
                }
            }, function (response) {
                show_error((response && response.reason && response.message) ||
                    gettext('That didn\'t go through. Check your connection and try again.'));
                reject(new Error((response && response.reason) || 'failed'));
            });
        });
    },

    resize_modal: function () {
        var $container = $('#simplemodal-container');
        var $modal = $('.NB-modal-premium-upgrade');
        if (!$container.length || !$modal.length) return;

        // Get the natural height of the modal content
        var content_height = $modal.outerHeight(true);
        var window_height = $(window).height();
        var max_height = window_height - 48; // Leave some padding

        // Set container height to fit content exactly
        var new_height = Math.max(500, Math.min(content_height, max_height));

        $container.css({
            'height': new_height,
            'max-height': max_height
        });

        // Center the modal vertically
        var top = Math.max(24, (window_height - new_height) / 2);
        $container.css('top', top);
    },

    open_stripe_checkout: function (plan, $button) {
        if ($button.hasClass('NB-disabled')) return;
        $button.attr('disabled', 'disabled');
        $button.text(gettext("Loading checkout..."));
        $button.addClass('NB-disabled').addClass('NB-modal-submit-grey').attr('disabled', true);

        $.redirectPost("/profile/switch_stripe_subscription", { "plan": plan });
    },

    open_paypal_checkout: function (plan, $button) {
        if ($button.hasClass('NB-disabled')) return;
        $button.attr('disabled', 'disabled');
        $button.text(gettext("Loading PayPal..."));
        $button.addClass('NB-disabled').addClass('NB-modal-submit-grey').attr('disabled', true);

        $.redirectPost("/profile/switch_paypal_subscription", { "plan": plan });
    },

    // ===========
    // = Actions =
    // ===========

    handle_mousedown: function (elem, e) {
        var self = this;

        $.targetIs(e, { tagSelector: '.NB-stripe-button-switch-premium' }, _.bind(function ($t, $p) {
            e.preventDefault();
            this.open_stripe_checkout('premium', $t);
        }, this));

        $.targetIs(e, { tagSelector: '.NB-stripe-button-switch-archive' }, _.bind(function ($t, $p) {
            e.preventDefault();
            this.open_stripe_checkout('archive', $t);
        }, this));

        $.targetIs(e, { tagSelector: '.NB-stripe-button-switch-pro' }, _.bind(function ($t, $p) {
            e.preventDefault();
            this.open_stripe_checkout('pro', $t);
        }, this));

        $.targetIs(e, { tagSelector: '.NB-stripe-button-switch-archive_extra' }, _.bind(function ($t, $p) {
            e.preventDefault();
            this.open_stripe_checkout('archive_extra', $t);
        }, this));


        $.targetIs(e, { tagSelector: '.NB-provider-button-change' }, _.bind(function ($t, $p) {
            e.preventDefault();
            if (NEWSBLUR.Globals.active_provider == "stripe") {
                this.open_stripe_checkout('change_stripe', $t);
            } else if (NEWSBLUR.Globals.active_provider == "paypal") {
                this.open_paypal_checkout('change_paypal', $t);
            }
        }, this));

        $.targetIs(e, { tagSelector: '.NB-provider-button-premium' }, _.bind(function ($t, $p) {
            e.preventDefault();
            if (!NEWSBLUR.Globals.active_provider || NEWSBLUR.Globals.active_provider == "stripe") {
                this.open_stripe_checkout('premium', $t);
            } else if (NEWSBLUR.Globals.active_provider == "paypal") {
                this.open_paypal_checkout('premium', $t);
            }
        }, this));

        $.targetIs(e, { tagSelector: '.NB-provider-button-archive' }, _.bind(function ($t, $p) {
            e.preventDefault();
            if (!NEWSBLUR.Globals.active_provider || NEWSBLUR.Globals.active_provider == "stripe") {
                this.open_stripe_checkout('archive', $t);
            } else if (NEWSBLUR.Globals.active_provider == "paypal") {
                this.open_paypal_checkout('archive', $t);
            }
        }, this));

        $.targetIs(e, { tagSelector: '.NB-provider-button-archive_extra' }, _.bind(function ($t, $p) {
            e.preventDefault();
            if (!NEWSBLUR.Globals.active_provider || NEWSBLUR.Globals.active_provider == "stripe") {
                this.open_stripe_checkout('archive_extra', $t);
            } else if (NEWSBLUR.Globals.active_provider == "paypal") {
                this.open_paypal_checkout('archive_extra', $t);
            }
        }, this));

        $.targetIs(e, { tagSelector: '.NB-provider-button-pro' }, _.bind(function ($t, $p) {
            e.preventDefault();
            if (!NEWSBLUR.Globals.active_provider || NEWSBLUR.Globals.active_provider == "stripe") {
                this.open_stripe_checkout('pro', $t);
            } else if (NEWSBLUR.Globals.active_provider == "paypal") {
                this.open_paypal_checkout('pro', $t);
            }
        }, this));
    }

});
