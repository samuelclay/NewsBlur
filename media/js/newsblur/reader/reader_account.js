NEWSBLUR.ReaderAccount = function (options) {
    var defaults = {
        // reader_account.js: six tabs sit beside the title, so the dialog is wider than most, or as
        // wide as a smaller window allows.
        'width': Math.min(1000, $(window).width() - 48),
        'modal_container_class': 'NB-account-container',
        'animate_email': false,
        'change_password': false,
        'onOpen': _.bind(function () {
            this.animate_fields();
            $(window).trigger('resize.simplemodal');
        }, this)
    };

    this.options = $.extend({}, defaults, options);
    this.model = NEWSBLUR.assets;

    this.runner();
};

NEWSBLUR.ReaderAccount.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderAccount.prototype.constructor = NEWSBLUR.ReaderAccount;

_.extend(NEWSBLUR.ReaderAccount.prototype, {

    runner: function () {
        this.options.onOpen = _.bind(function () {
            // $(window).resize();
        }, this);
        this.make_modal();
        this.open_modal();

        this.$modal.bind('click', $.rescope(this.handle_click, this));
        this.handle_change();
        this.select_preferences();
        this.fetch_email_status();
        this.fetch_connected_accounts();
        this.fetch_personal_email();

        this.fetch_payment_history();
        this.fetch_ai_credits();
        this.render_dates();
        this.fetch_classifiers_count();
        this.handle_classifier_pill_change();

        if (this.options.tab) {
            this.switch_tab(this.options.tab);
        }
    },

    make_modal: function () {
        var self = this;
        this.oauth_applications = new NEWSBLUR.AccountOAuthApplications(this);

        this.$modal = $.make('div', { className: 'NB-modal-preferences NB-modal-account NB-modal' }, [
            $.make('div', { className: 'NB-modal-tabs' }, [
                $.make('div', { className: 'NB-modal-loading' }),
                $.make('div', { className: 'NB-modal-tab NB-active NB-modal-tab-account' }, gettext('Account')),
                $.make('div', { className: 'NB-modal-tab NB-modal-tab-premium' }, gettext('Payments')),
                $.make('div', { className: 'NB-modal-tab NB-modal-tab-aicredits' }, gettext('Usage credits')),
                $.make('div', { className: 'NB-modal-tab NB-modal-tab-emails' }, gettext('Emails')),
                $.make('div', { className: 'NB-modal-tab NB-modal-tab-custom' }, gettext('Custom CSS/JavaScript')),
                $.make('button', { type: 'button', className: 'NB-modal-tab NB-modal-tab-oauth' }, gettext('OAuth applications'))
            ]),
            $.make('h2', { className: 'NB-modal-title' }, [
                $.make('div', { className: 'NB-icon' }),
                gettext('Account'),
                $.make('div', { className: 'NB-icon-dropdown' })
            ]),
            $.make('form', { className: 'NB-preferences-form' }, [
                $.make('div', { className: 'NB-tab NB-tab-account NB-active' }, [
                    $.make('div', { className: 'NB-preference NB-preference-username' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('div', { className: 'NB-preference-option' }, [
                                $.make('input', { id: 'NB-preference-username', type: 'text', name: 'username', value: NEWSBLUR.Globals.username })
                            ])
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            $.make('label', { 'for': 'NB-preference-username' }, gettext('Username')),

                            $.make('div', { className: 'NB-preference-error' })
                        ])
                    ]),
                    $.make('div', { className: 'NB-preference NB-preference-email' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('div', { className: 'NB-preference-option' }, [
                                $.make('input', { id: 'NB-preference-email', type: 'text', name: 'email', value: NEWSBLUR.Globals.email })
                            ]),
                            $.make('div', { className: 'NB-account-connected-accounts', style: 'display: none;' }, [
                                $.make('div', { className: 'NB-account-connected-heading' }, gettext('Connected accounts')),
                                $.make('ul', { className: 'NB-account-connected-list', 'aria-label': gettext('Connected accounts') }),
                                $.make('div', { className: 'NB-account-connected-message', role: 'status', 'aria-live': 'polite' }),
                                $.make('div', { className: 'NB-account-connected-actions' })
                            ])
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            $.make('label', { 'for': 'NB-preference-email' }, gettext('Email address')),

                            $.make('div', { className: 'NB-preference-error' })
                        ])
                    ]),
                    $.make('div', { className: 'NB-preference NB-preference-password' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('div', { className: 'NB-preference-option', style: (this.options.change_password ? 'opacity: .2' : '') }, [
                                $.make('label', { 'for': 'NB-preference-password-old' }, gettext('Old password')),
                                $.make('input', { id: 'NB-preference-password-old', type: 'password', name: 'old_password', value: '' })
                            ]),
                            $.make('div', { className: 'NB-preference-option' }, [
                                $.make('label', { 'for': 'NB-preference-password-new' }, gettext('New password')),
                                $.make('input', { id: 'NB-preference-password-new', type: 'password', name: 'new_password', value: '' })
                            ])
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Change password'),
                            $.make('div', { className: 'NB-preference-error' })
                        ])
                    ]),
                    $.make('div', { className: 'NB-preference NB-preference-opml' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('a', { className: 'NB-modal-submit-button NB-modal-submit-green', href: NEWSBLUR.URLs['opml-export'] }, gettext('Download OPML'))
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Backup your sites'),
                            $.make('div', { className: 'NB-preference-sublabel' }, gettext('Download this XML file as a backup'))
                        ])
                    ]),
                    $.make('div', { className: 'NB-preference NB-preference-delete NB-preference-delete-saved' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('div', { className: 'NB-preference-saved-stories-date' }),
                            $.make('div', { className: 'NB-preference-stories-count NB-preference-saved-stories-count' }),
                            $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-red NB-account-delete-saved-stories' }, gettext('Delete my saved stories'))
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Erase your saved stories')
                        ])
                    ]),
                    $.make('div', { className: 'NB-preference NB-preference-delete NB-preference-delete-shared' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('div', { className: 'NB-preference-shared-stories-date' }),
                            $.make('div', { className: 'NB-preference-stories-count NB-preference-shared-stories-count' }),
                            $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-red NB-account-delete-shared-stories' }, gettext('Delete my shared stories'))
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Erase your shared stories')
                        ])
                    ]),
                    $.make('div', { className: 'NB-preference NB-preference-delete NB-preference-delete-classifiers' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('div', { className: 'NB-preference-classifier-pills' },
                                [$.make('label', { className: 'NB-classifier-pill NB-classifier-pill-all' }, [
                                    $.make('input', { type: 'checkbox', name: 'classifier_all', value: 'all' }),
                                    $.make('span', { className: 'NB-classifier-pill-label' }, gettext('All')),
                                    $.make('span', { className: 'NB-classifier-pill-count' })
                                ])].concat(_.map([
                                    { key: 'title', label: gettext('Title') },
                                    { key: 'title_regex', label: gettext('Title Regex') },
                                    { key: 'author', label: gettext('Author') },
                                    { key: 'author_regex', label: gettext('Author Regex') },
                                    { key: 'tag', label: gettext('Tag') },
                                    { key: 'text', label: gettext('Text') },
                                    { key: 'text_regex', label: gettext('Text Regex') },
                                    { key: 'feed', label: gettext('Feed') },
                                    { key: 'url', label: gettext('URL') },
                                    { key: 'url_regex', label: gettext('URL Regex') }
                                ], function (type) {
                                    return $.make('label', { className: 'NB-classifier-pill NB-classifier-pill-' + type.key }, [
                                        $.make('input', { type: 'checkbox', name: 'classifier_type', value: type.key }),
                                        $.make('span', { className: 'NB-classifier-pill-label' }, type.label),
                                        $.make('span', { className: 'NB-classifier-pill-count' })
                                    ]);
                                }))
                            ),
                            $.make('div', { className: 'NB-preference-stories-count NB-preference-classifiers-count' }),
                            $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-red NB-account-delete-classifiers NB-disabled' }, gettext('Delete my intelligence training classifiers'))
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Erase your intelligence training classifiers')
                        ])
                    ]),
                    $.make('div', { className: 'NB-preference NB-preference-delete' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-red NB-account-delete-all-sites' }, gettext('Delete all of my sites'))
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Erase yourself'),
                            $.make('div', { className: 'NB-preference-sublabel' }, gettext('Friendly note: You will be emailed a backup of your sites'))
                        ])
                    ]),
                    $.make('div', { className: 'NB-preference NB-preference-delete' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('a', { className: 'NB-modal-submit-button NB-modal-submit-red', href: NEWSBLUR.URLs['delete-account'] }, gettext('Delete my account'))
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Erase yourself permanently'),
                            $.make('div', { className: 'NB-preference-sublabel' }, gettext('Warning: This is actually permanent'))
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-tab NB-tab-premium' }, [
                    (this.options.gift_redeemed && $.make('div', { className: 'NB-gift-redeemed-banner' }, [
                        $.make('div', { className: 'NB-gift-redeemed-banner-icon' }),
                        $.make('div', { className: 'NB-gift-redeemed-banner-text' }, [
                            $.make('div', { className: 'NB-gift-redeemed-banner-headline' },
                                interpolate(gettext("You've been gifted %(value_1)s of %(value_2)s!"), {value_1: this.options.gift_duration, value_2: this.options.gift_redeemed}, true)
                            ),
                            $.make('div', { className: 'NB-gift-redeemed-banner-subtext' },
                                this.options.gift_from
                                    ? interpolate(gettext("A gift from %(value_1)s has been applied to your account."), {value_1: this.options.gift_from}, true)
                                    : gettext('The gift has been applied to your account.')
                            )
                        ])
                    ])),
                    $.make('div', { className: 'NB-preference NB-preference-premium' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            (!NEWSBLUR.Globals.is_premium && $.make('div', [
                                $.make('div', { style: 'margin-bottom: 12px;' }, interpolate(gettext("You have a %(bold_start)sfree account%(bold_end)s."), {bold_start: '<b>', bold_end: '</b>'}, true)),
                                $.make('a', {
                                    className: 'NB-modal-submit-button NB-modal-submit-green NB-account-premium-modal'
                                }, gettext('Upgrade to a Premium account'))
                            ])),
                            (NEWSBLUR.Globals.is_premium && $.make('div', [
                                // reader_account.js: Bold markers keep each account sentence whole for translators.
                                interpolate(NEWSBLUR.Globals.is_pro ?
                                    gettext("Thank you! You have a %(bold_start)spremium pro account%(bold_end)s.") :
                                    (NEWSBLUR.Globals.is_archive ?
                                        gettext("Thank you! You have a %(bold_start)spremium archive account%(bold_end)s.") :
                                        gettext("Thank you! You have a %(bold_start)spremium account%(bold_end)s.")),
                                    {bold_start: '<b>', bold_end: '</b>'}, true),
                                (!NEWSBLUR.Globals.is_archive && $.make('a', {
                                    className: 'NB-modal-submit-button NB-modal-submit-green NB-account-premium-modal NB-block'
                                }, gettext('Upgrade to a Premium Archive account')))
                            ]))
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Premium status')
                        ])
                    ]),
                    // reader_account.js: for an account on no team, the way to the team plans
                    // (common/team_plans.js shows_callouts).
                    (NEWSBLUR.team_plans.shows_callouts(NEWSBLUR.team_plans.viewer(NEWSBLUR.Globals)) &&
                        $.make('div', { className: 'NB-preference NB-preference-team-callout' }, [
                            $.make('div', { className: 'NB-preference-options' }, [
                                $.make('div', { className: 'NB-account-team-callout-text' },
                                    gettext('Your team\'s NewsBlur accounts on one bill, at a size you choose. Everyone keeps their own account, and every teammate gets Premium Pro.')),
                                $.make('a', { href: '#', className: 'NB-modal-submit-button NB-modal-submit-grey NB-account-team-plans' }, [
                                    $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                                    gettext('See the team plans')
                                ])
                            ]),
                            $.make('div', { className: 'NB-preference-label' }, [
                                gettext('Reading with coworkers?'),
                                $.make('div', { className: 'NB-preference-sublabel' }, gettext('Premium Team'))
                            ])
                        ])),
                    (NEWSBLUR.Globals.is_premium && $.make('div', { className: 'NB-preference NB-preference-premium-renew' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('div', { className: "NB-premium-renewal-details-container" }, this.make_premium_renewal_details()),
                            $.make('div', { className: 'NB-block NB-premium-expire-container' }, this.make_premium_expire()),
                            $.make('a', { href: '#', className: 'NB-block NB-account-premium-renew NB-modal-submit-button NB-modal-submit-green' }, gettext('Change your credit card')),
                            (NEWSBLUR.Globals.premium_renewal && $.make('div', { className: 'NB-block NB-renewal-notify-container' }, [
                                $.make('input', { id: 'NB-preference-renewal-notify', type: 'checkbox', name: 'notify_before_renewal' }),
                                $.make('label', { 'for': 'NB-preference-renewal-notify', className: 'NB-renewal-notify-label' },
                                    gettext('Email me 3 days before my subscription renews'))
                            ]))
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Premium details')
                        ])
                    ])),
                    $.make('div', { className: 'NB-preference NB-preference-invoice-text' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('textarea', {
                                id: 'NB-preference-invoice-text', name: 'invoice_text',
                                className: 'NB-input NB-account-invoice-text', rows: 5, maxlength: 2000,
                                dir: 'auto', 'aria-describedby': 'NB-invoice-text-help'
                            }).val(NEWSBLUR.Preferences.invoice_text || ''),
                            $.make('div', { className: 'NB-preference-error', role: 'alert' })
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            $.make('label', { 'for': 'NB-preference-invoice-text' }, gettext('Invoice details')),
                            $.make('div', { className: 'NB-preference-sublabel', id: 'NB-invoice-text-help' },
                                gettext('Add your company name, VAT number, address, or other text. Save to update all subscription invoices, including past payments.'))
                        ])
                    ]),
                    $.make('div', { className: 'NB-preference NB-preference-premium-history' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('ul', { className: 'NB-account-payments' }, [
                                $.make('li', { className: 'NB-payments-loading' }, gettext('Loading...'))
                            ])
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Payment history')
                        ])
                    ]),
                    (NEWSBLUR.Globals.is_premium && $.make('div', { className: 'NB-preference NB-preference-premium-cancel' }, [
                        $.make('div', { className: 'NB-preference-options NB-premium-renewal-container' }, this.make_premium_renewal()),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Premium renewal')
                        ])
                    ]))
                ]),
                $.make('div', { className: 'NB-tab NB-tab-aicredits' }, [
                    NEWSBLUR.AICredits.make_settings_panel(NEWSBLUR.AICredits.state())
                ]),
                $.make('div', { className: 'NB-tab NB-tab-emails' }, [
                    $.make('div', { className: 'NB-preferences-unsubscribed' }, [
                        gettext('You are unsubscribed from all NewsBlur emails. Choose to receive emails below and save to resubscribe.')
                    ]).toggle(!NEWSBLUR.assets.preference('send_emails')),
                    $.make('div', { className: 'NB-preference NB-preference-emails' }, [
                        $.make('div', { className: 'NB-preference-options' }, [
                            $.make('div', [
                                $.make('input', { id: 'NB-preference-emails-1', type: 'radio', name: 'send_emails', value: 'true' }),
                                $.make('label', { 'for': 'NB-preference-emails-1' }, [
                                    gettext('Email me replies, re-shares, new followers, and account notices')
                                ])
                            ]),
                            $.make('div', [
                                $.make('input', { id: 'NB-preference-emails-2', type: 'radio', name: 'send_emails', value: 'false' }),
                                $.make('label', { 'for': 'NB-preference-emails-2' }, [
                                    gettext('Never ever send me an email')
                                ])
                            ])
                        ]),
                        $.make('div', { className: 'NB-preference-label' }, [
                            gettext('Emails')
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-tab NB-tab-custom' }, [
                    $.make('fieldset', [
                        $.make('legend', gettext('Custom CSS')),
                        $.make('div', { className: 'NB-modal-section NB-profile-editor-blurblog-custom-css' }, [
                            $.make('textarea', { 'className': 'NB-account-custom-css', name: 'custom_css' }, _.string.trim($("#NB-custom-css").text()))
                        ])
                    ]),
                    $.make('fieldset', [
                        $.make('legend', gettext('Custom JavaScript')),
                        $.make('div', { className: 'NB-modal-section NB-profile-editor-blurblog-custom-js' }, [
                            $.make('textarea', { 'className': 'NB-account-custom-javascript', name: 'custom_js' }, _.string.trim($("#NB-custom-js").text()))
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-modal-submit' }, [
                    $.make('input', { type: 'submit', disabled: 'true', className: 'NB-modal-submit-button NB-modal-submit-green NB-disabled', value: gettext('Change what you like above...') })
                ])
            ]).bind('submit', function (e) {
                e.preventDefault();
                self.save_account_settings();
                return false;
            }),
            this.oauth_applications.$tab
        ]);
    },

    switch_tab: function (tab) {
        this.$modal.find('.NB-preferences-form').toggle(tab !== 'oauth');
        if (tab === 'oauth') this.oauth_applications.load_applications();
        NEWSBLUR.Modal.prototype.switch_tab.call(this, tab);
        this.resize();
    },

    render_dates: function () {
        var self = this;
        var now = new Date();
        var this_year = now.getFullYear();
        var this_month = now.getMonth();
        var this_day = now.getDate();

        var make_date_selectors = function (prefix) {
            var $months = $.make('select', { name: prefix + '_month', className: 'NB-date-month' });
            _.each(NEWSBLUR.utils.monthNames, function (name, i) {
                var $option = $.make('option', { value: i + "" }, name);
                if (this_month == i) $option.prop('selected', true);
                $months.append($option);
            });

            var $days = $.make('select', { name: prefix + '_day', className: 'NB-date-day' });
            _.each(_.range(0, 31), function (name, i) {
                var $option = $.make('option', { value: i + 1 + "" }, i + 1);
                if (this_day == i + 1) $option.prop('selected', true);
                $days.append($option);
            });

            var $years = $.make('select', { name: prefix + '_year', className: 'NB-date-year' });
            _.each(_.range(2009, this_year + 1), function (name, i) {
                var $option = $.make('option', { value: name + "" }, name);
                if (this_year == name) $option.prop('selected', true);
                $years.append($option);
            });

            return { $months: $months, $days: $days, $years: $years };
        };

        // reader_account.js: "Older than: [month] [day] [year]" as one translated
        // sentence, so each language can order the date selects its own way. The
        // row is a flex container, so text goes in spans and the whitespace
        // between selects is dropped (the CSS gap spaces them).
        var make_older_than = function (selectors) {
            return NEWSBLUR.utils.interpolate_nodes(gettext('Older than: %(month)s %(day)s %(year)s'), {
                month: selectors.$months,
                day: selectors.$days,
                year: selectors.$years
            }, function (text) {
                return $.trim(text) ? $.make('span', text) : null;
            });
        };

        // Saved stories date selector
        var $saved_dates = $(".NB-preference-saved-stories-date", this.$modal);
        $saved_dates.append(make_older_than(make_date_selectors('saved')));

        // Shared stories date selector
        var $shared_dates = $(".NB-preference-shared-stories-date", this.$modal);
        $shared_dates.append(make_older_than(make_date_selectors('shared')));

        // Bind date change events to fetch counts
        $saved_dates.find('select').on('change', _.bind(this.fetch_saved_stories_count, this));
        $shared_dates.find('select').on('change', _.bind(this.fetch_shared_stories_count, this));

        // Initial count fetch
        this.fetch_saved_stories_count();
        this.fetch_shared_stories_count();
    },

    animate_fields: function () {
        if (this.options.animate_email) {
            this.switch_tab('emails');
            _.delay(_.bind(function () {
                var $emails = $('.NB-preference-emails', this.$modal);
                var bgcolor = $emails.css('backgroundColor');
                $emails.css('backgroundColor', bgcolor).animate({
                    'backgroundColor': 'orange'
                }, {
                    'queue': false,
                    'duration': 1200,
                    'easing': 'easeInQuad',
                    'complete': function () {
                        $emails.animate({
                            'backgroundColor': bgcolor
                        }, {
                            'queue': false,
                            'duration': 650,
                            'easing': 'easeOutQuad'
                        });
                    }
                });
            }, this), 200);
        } else if (this.options.change_password) {
            _.delay(_.bind(function () {
                var $emails = $('.NB-preference-password', this.$modal);
                var bgcolor = $emails.css('backgroundColor');
                $emails.css('backgroundColor', bgcolor).animate({
                    'backgroundColor': 'orange'
                }, {
                    'queue': false,
                    'duration': 1200,
                    'easing': 'easeInQuad',
                    'complete': function () {
                        $emails.animate({
                            'backgroundColor': bgcolor
                        }, {
                            'queue': false,
                            'duration': 650,
                            'easing': 'easeOutQuad'
                        });
                    }
                });
            }, this), 200);
        }

    },

    close_and_load_premium: function (options) {
        this.close(function () {
            NEWSBLUR.reader.open_premium_upgrade_modal(options);
        });
    },

    cancel_premium: function () {
        var $cancel = $(".NB-account-premium-cancel", this.$modal);
        $cancel.attr('disabled', 'disabled');
        $cancel.removeClass('NB-modal-submit-red');
        $cancel.addClass('NB-modal-submit-grey');
        $cancel.text(gettext("Cancelling..."));

        var post_cancel = function (message) {
            $cancel.remove();
            $(".NB-account-payment.NB-scheduled").addClass('NB-canceled');
            $(".NB-preference-premium-cancel .NB-error").remove();
            $(".NB-preference-premium-cancel .NB-preference-options").append($.make("div", {
                className: "NB-error"
            }, message).fadeIn(500).css('display', 'block'));
        };

        this.model.cancel_premium_subscription(_.bind(function (data) {
            NEWSBLUR.Globals.premium_renewal = false;
            post_cancel(gettext("Your subscription will no longer automatically renew."));
        }, this), _.bind(function (data) {
            NEWSBLUR.Globals.premium_renewal = false;
            post_cancel(data.message || gettext("You have no active subscriptions."));
        }, this));
    },

    delete_all_sites: function () {
        var $link = $(".NB-account-delete-all-sites", this.$modal);

        if (window.confirm(gettext("Positive you want to delete everything?"))) {
            NEWSBLUR.assets.delete_all_sites(_.bind(function () {
                NEWSBLUR.assets.load_feeds();
                $link.replaceWith($.make('div', gettext('Everything has been deleted.')));
            }, this), _.bind(function () {
                $link.replaceWith($.make('div', { className: 'NB-error' }, gettext('There was a problem deleting your sites.')));
            }, this));
        }
    },

    get_saved_timestamp: function () {
        var year = parseInt($("select[name=saved_year]", this.$modal).val(), 10);
        var month = parseInt($("select[name=saved_month]", this.$modal).val(), 10);
        var day = parseInt($("select[name=saved_day]", this.$modal).val(), 10);
        return (new Date(year, month, day)).getTime() / 1000;
    },

    get_shared_timestamp: function () {
        var year = parseInt($("select[name=shared_year]", this.$modal).val(), 10);
        var month = parseInt($("select[name=shared_month]", this.$modal).val(), 10);
        var day = parseInt($("select[name=shared_day]", this.$modal).val(), 10);
        return (new Date(year, month, day)).getTime() / 1000;
    },

    fetch_saved_stories_count: function () {
        var $count = $('.NB-preference-saved-stories-count', this.$modal);
        var timestamp = this.get_saved_timestamp();

        $count.text(gettext('Counting...'));

        NEWSBLUR.assets.count_saved_stories(timestamp, _.bind(function (data) {
            if (data.count === 0) {
                $count.text(gettext('No stories to delete'));
            } else {
                $count.text(interpolate(ngettext("%(count)s story will be deleted", "%(count)s stories will be deleted", data.count), {count: Inflector.commas(data.count)}, true));
            }
        }, this), _.bind(function () {
            $count.text('');
        }, this));
    },

    fetch_shared_stories_count: function () {
        var $count = $('.NB-preference-shared-stories-count', this.$modal);
        var timestamp = this.get_shared_timestamp();

        $count.text(gettext('Counting...'));

        NEWSBLUR.assets.count_shared_stories(timestamp, _.bind(function (data) {
            if (data.count === 0) {
                $count.text(gettext('No stories to delete'));
            } else {
                $count.text(interpolate(ngettext("%(count)s story will be deleted", "%(count)s stories will be deleted", data.count), {count: Inflector.commas(data.count)}, true));
            }
        }, this), _.bind(function () {
            $count.text('');
        }, this));
    },

    delete_saved_stories: function () {
        var $link = $(".NB-account-delete-saved-stories", this.$modal);
        var $count = $('.NB-preference-saved-stories-count', this.$modal);
        var $loading = $('.NB-modal-loading', this.$modal);
        var timestamp = this.get_saved_timestamp();

        if (window.confirm(gettext("Positive you want to delete your saved stories?"))) {
            $loading.addClass('NB-active');
            $link.attr('disabled', 'disabled');
            $link.text(gettext("Deleting..."));

            NEWSBLUR.assets.delete_saved_stories(timestamp, _.bind(function (data) {
                $loading.removeClass('NB-active');
                NEWSBLUR.reader.update_starred_count();
                $link.replaceWith($.make('div', interpolate(ngettext("%(count)s story has been deleted.", "%(count)s stories have been deleted.", data.stories_deleted), {count: Inflector.commas(data.stories_deleted)}, true)));
                $count.text('');
            }, this), _.bind(function () {
                $loading.removeClass('NB-active');
                NEWSBLUR.reader.update_starred_count();
                $link.replaceWith($.make('div', { className: 'NB-error' }, gettext('There was a problem deleting your saved stories.'))).show();
            }, this));
        }
    },

    delete_shared_stories: function () {
        var $link = $(".NB-account-delete-shared-stories", this.$modal);
        var $count = $('.NB-preference-shared-stories-count', this.$modal);
        var $loading = $('.NB-modal-loading', this.$modal);
        var timestamp = this.get_shared_timestamp();

        if (window.confirm(gettext("Positive you want to delete your shared stories?"))) {
            $loading.addClass('NB-active');
            $link.attr('disabled', 'disabled');
            $link.text(gettext("Deleting..."));

            NEWSBLUR.assets.delete_shared_stories(timestamp, _.bind(function (data) {
                $loading.removeClass('NB-active');
                $link.replaceWith($.make('div', interpolate(ngettext("%(count)s story has been deleted.", "%(count)s stories have been deleted.", data.stories_deleted), {count: Inflector.commas(data.stories_deleted)}, true)));
                $count.text('');
            }, this), _.bind(function () {
                $loading.removeClass('NB-active');
                $link.replaceWith($.make('div', { className: 'NB-error' }, gettext('There was a problem deleting your shared stories.'))).show();
            }, this));
        }
    },

    fetch_classifiers_count: function () {
        var self = this;
        var $count = $('.NB-preference-classifiers-count', this.$modal);
        var $pills = $('.NB-preference-classifier-pills', this.$modal);
        var $button = $('.NB-account-delete-classifiers', this.$modal);

        $pills.hide();
        $button.hide();
        $count.text(gettext('Loading classifiers...')).addClass('NB-empty').removeClass('NB-has-selection');

        NEWSBLUR.assets.count_classifiers(_.bind(function (data) {
            $pills.show();
            $button.show();
            self.classifier_counts = data.counts;

            // Update individual pill counts and hide 0-count pills
            _.each(data.counts, function (count, category) {
                var $pill = $('.NB-classifier-pill-' + category, self.$modal);
                $pill.find('.NB-classifier-pill-count').text(count);
                if (count === 0) {
                    $pill.hide();
                } else {
                    $pill.show();
                }
            });

            // Update "All" pill count
            var $all_pill = $('.NB-classifier-pill-all', self.$modal);
            $all_pill.find('.NB-classifier-pill-count').text(data.total);

            self.update_classifiers_count_display();
        }, this), _.bind(function () {
            $count.text('');
        }, this));
    },

    update_classifiers_count_display: function () {
        var $count = $('.NB-preference-classifiers-count', this.$modal);
        var $button = $('.NB-account-delete-classifiers', this.$modal);
        var counts = this.classifier_counts || {};
        var total = 0;

        $('input[name=classifier_type]:checked', this.$modal).each(function () {
            var category = $(this).val();
            total += (counts[category] || 0);
        });

        if (total === 0) {
            $count.text(gettext('Select classifiers to remove')).addClass('NB-empty').removeClass('NB-has-selection');
            $button.addClass('NB-disabled').attr('disabled', 'disabled');
        } else {
            $count.text(interpolate(ngettext("%(count)s classifier will be deleted", "%(count)s classifiers will be deleted", total), {count: total}, true)).removeClass('NB-empty').addClass('NB-has-selection');
            $button.removeClass('NB-disabled').removeAttr('disabled');
        }
    },

    handle_classifier_pill_change: function () {
        var self = this;

        // "All" checkbox logic
        this.$modal.on('change', 'input[name=classifier_all]', function () {
            var is_checked = $(this).is(':checked');
            $('input[name=classifier_type]', self.$modal).each(function () {
                var $pill = $(this).closest('.NB-classifier-pill');
                if ($pill.is(':visible')) {
                    $(this).prop('checked', is_checked);
                    $pill.toggleClass('NB-checked', is_checked);
                }
            });
            $(this).closest('.NB-classifier-pill').toggleClass('NB-checked', is_checked);
            self.update_classifiers_count_display();
        });

        // Individual checkbox logic
        this.$modal.on('change', 'input[name=classifier_type]', function () {
            var $pill = $(this).closest('.NB-classifier-pill');
            $pill.toggleClass('NB-checked', $(this).is(':checked'));

            // Check if all visible individuals are checked
            var $visible = $('input[name=classifier_type]', self.$modal).filter(function () {
                return $(this).closest('.NB-classifier-pill').is(':visible');
            });
            var all_checked = $visible.length === $visible.filter(':checked').length;
            $('input[name=classifier_all]', self.$modal).prop('checked', all_checked);
            $('.NB-classifier-pill-all', self.$modal).toggleClass('NB-checked', all_checked);

            self.update_classifiers_count_display();
        });
    },

    delete_classifiers: function () {
        var $link = $(".NB-account-delete-classifiers", this.$modal);
        var $count = $('.NB-preference-classifiers-count', this.$modal);
        var $loading = $('.NB-modal-loading', this.$modal);

        var categories = [];
        $('input[name=classifier_type]:checked', this.$modal).each(function () {
            categories.push($(this).val());
        });

        if (!categories.length) return;

        if (window.confirm(gettext("Positive you want to delete your intelligence training classifiers?"))) {
            $loading.addClass('NB-active');
            $link.attr('disabled', 'disabled');
            $link.text(gettext("Deleting..."));

            NEWSBLUR.assets.delete_classifiers(categories, _.bind(function (data) {
                $loading.removeClass('NB-active');
                $link.replaceWith($.make('div',
                    interpolate(ngettext("%(count)s classifier has been deleted.", "%(count)s classifiers have been deleted.", data.total_deleted), {count: data.total_deleted}, true)));
                $count.text('');
                NEWSBLUR.assets.load_feeds();
            }, this), _.bind(function () {
                $loading.removeClass('NB-active');
                $link.replaceWith($.make('div', { className: 'NB-error' },
                    gettext('There was a problem deleting your classifiers.'))).show();
            }, this));
        }
    },

    handle_cancel: function () {
        var $cancel = $('.NB-modal-cancel', this.$modal);

        $cancel.click(function (e) {
            e.preventDefault();
            $.modal.close();
        });
    },

    select_preferences: function () {
        var pref = this.model.preference;
        $('input[name=send_emails]', this.$modal).each(function () {
            if ($(this).val() == "" + pref('send_emails')) {
                $(this).prop('checked', true);
                return false;
            }
        });
        $('#NB-preference-renewal-notify', this.$modal).prop('checked', !!pref('notify_before_renewal'));
    },

    fetch_connected_accounts: function () {
        var self = this;
        var providers = {
            apple: { name: 'Apple', icon: 'img/icons/remix-fill/apple-fill.svg' },
            google: { name: 'Google', icon: 'img/reader/google-signin.png' }
        };
        this.model.make_request('/api/social/account', {}, function (data) {
            if (!data || data.code !== 1) return;
            var $section = $('.NB-account-connected-accounts', self.$modal);
            var $list = $('.NB-account-connected-list', $section).empty();
            var $actions = $('.NB-account-connected-actions', $section).empty();
            _.each(data.connect_providers || [], function (name) {
                var provider = providers[name];
                if (!provider) return;
                $actions.append($.make('button', {
                    type: 'button',
                    className: 'NB-account-connect-provider NB-social-signin-button NB-social-signin-' + name,
                    'data-provider': name
                }, [
                    $.make('img', {
                        src: NEWSBLUR.Globals.MEDIA_URL + provider.icon,
                        alt: '', width: 20, height: 20
                    }),
                    $.make('span').text(interpolate(gettext("Connect %(provider)s"), {provider: provider.name}, true))
                ]));
            });
            _.each(data.connected_accounts || [], function (account) {
                var provider = providers[account.provider];
                if (!provider) return;
                $list.append($.make('li', { className: 'NB-account-connected-row' }, [
                    $.make('img', {
                        className: 'NB-account-connected-icon NB-account-connected-' + account.provider,
                        src: NEWSBLUR.Globals.MEDIA_URL + provider.icon,
                        alt: '', width: 16, height: 16
                    }),
                    $.make('span', { className: 'NB-account-connected-provider' }).text(provider.name),
                    $.make('span', { className: 'NB-account-connected-email' }).text(account.email),
                    $.make('button', {
                        type: 'button', className: 'NB-account-disconnect-provider',
                        'data-identity-id': account.id,
                        'data-account-label': provider.name + ' (' + account.email + ')',
                        'aria-label': interpolate(gettext("Disconnect %(provider)s (%(email)s)"), {provider: provider.name, email: account.email}, true),
                        title: interpolate(gettext("Disconnect %(provider)s (%(email)s)"), {provider: provider.name, email: account.email}, true)
                    }).text('\u00d7')
                ]));
            });
            if (!$list.children().length) {
                $list.append($.make('li', { className: 'NB-account-connected-empty' }, gettext('No connected accounts')));
            }
            $section.show();
            $(window).trigger('resize.simplemodal');
        }, $.noop, { request_type: 'GET' });
    },

    connect_provider: function (provider) {
        // reader_account.js submits outside the Account form to preserve its email/password controls.
        var $form = $('<form method="POST" action="/account/social/start"></form>');
        $form.append($('<input type="hidden" name="csrfmiddlewaretoken">').val($.cookie('csrftoken')));
        $form.append($('<input type="hidden" name="purpose">').val('connect_account'));
        $form.append($('<input type="hidden" name="provider">').val(provider));
        $('body').append($form);
        $form.submit();
    },

    disconnect_provider: function ($button) {
        var self = this;
        var label = $button.attr('data-account-label');
        if (!window.confirm(interpolate(gettext("Disconnect %(account)s? You will no longer be able to use it to sign in to this NewsBlur account."), {account: label}, true))) return;
        var $message = $('.NB-account-connected-message', this.$modal).empty().removeClass('NB-error');
        $button.prop('disabled', true);
        var show_error = function (error) {
            var result = error && (error.responseJSON || error);
            $message.addClass('NB-error').text(result && result.message || gettext('Could not disconnect this account. Please try again.'));
            $button.prop('disabled', false);
            $(window).trigger('resize.simplemodal');
        };
        this.model.make_request('/account/social/disconnect', {
            identity_id: $button.attr('data-identity-id'),
            csrfmiddlewaretoken: $.cookie('csrftoken')
        }, function (data) {
            if (!data || data.code !== 1) return show_error(data);
            $message.text(interpolate(gettext("%(account)s disconnected."), {account: label}, true));
            self.fetch_connected_accounts();
        }, show_error, { retry: false });
    },

    fetch_email_status: function () {
        // The page-load preferences can be stale if emails were unsubscribed on
        // another page (e.g. the email unsubscribe link), so fetch a fresh value.
        var self = this;
        this.model.make_request('/profile/get_preference', { 'preference': 'send_emails' }, function (data) {
            if (!data || _.isUndefined(data.payload) || _.isNull(data.payload)) return;
            NEWSBLUR.Preferences['send_emails'] = data.payload;
            self.select_preferences();
            $('.NB-preferences-unsubscribed', self.$modal).toggle(!data.payload);
        }, $.noop);
    },

    // ==================
    // = Personal email =
    // ==================

    // reader_account.js: the personal email a team that requires single sign-on asks for, in a row under Email
    // address. It is read once as the dialog opens (assetmodel.js fetch_personal_email), never at page load, and the
    // row is drawn only when the read says the person is asked or holds an address; a failed read draws nothing.
    // common/team_security.js personal_email_view says what the row shows, by the rules the team dialog's card
    // follows. The row has its own field and buttons, each of which posts at once: the field has no name and isn't a
    // text input, so Save (serialize_preferences) never sends it, and Enter in it adds the address instead of
    // submitting the form. Unlike the card, the row can't be dismissed: it is where the address is kept.
    fetch_personal_email: function () {
        var self = this;
        var personal = this.personal_email = {
            state: null, view: { editing: false, notice: null, error: null, sending: null }, typed: '', opener: null, focus: null
        };
        this.model.fetch_personal_email(function (data) {
            if (!data || data.code != 1 || !data.personal_email || self.personal_email !== personal) return;
            personal.state = data.personal_email;
            self.render_personal_email();
        }, $.noop);
        this.$modal.on('keydown', '.NB-account-personal-email-input', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                self.add_personal_email(false);
            } else if (e.which == 27 && self.personal_email.view.editing) {
                // reader_account.js: Escape closes a field Change or "Use a different address" opened, not the dialog.
                e.preventDefault();
                e.stopPropagation();
                self.edit_personal_email(false);
            }
        });
    },

    // reader_account.js: draws the row again from what the server last said and what the row is doing, keeping what
    // was typed in its field, or, with captured, what the caller kept of it.
    render_personal_email: function (captured) {
        var personal = this.personal_email;
        if (!captured) this.capture_personal_email_typed();
        var shown = NEWSBLUR.team_security.personal_email_view(personal.state, 'row', personal.view);
        this.place_personal_email_row(shown ? this.make_personal_email_row(shown) : null);
    },

    capture_personal_email_typed: function () {
        var $field = $('.NB-account-personal-email-input', this.$modal);
        if ($field.length) this.personal_email.typed = $field.val();
    },

    // reader_account.js: the row goes under Email address, in place of the one drawn before. The keyboard stays on
    // the control that had it, or goes where the last change sent it, or to what the row now says.
    place_personal_email_row: function ($row) {
        var personal = this.personal_email;
        var $old = $('.NB-preference-personal-email', this.$modal);
        var $active = $(document.activeElement);
        var focus = personal.focus || ($active.closest('.NB-preference-personal-email').length ? $active.attr('data-focus') : null);
        personal.focus = null;
        if ($old.length && $row) {
            $old.replaceWith($row);
        } else if ($old.length) {
            $old.remove();
        } else if ($row) {
            $('.NB-preference-email', this.$modal).after($row);
        }
        if ($row && focus) {
            var $target = $('[data-focus="' + focus + '"]', $row).not(':disabled').first();
            if (!$target.length) $target = $('[data-focus="status"]', $row).first();
            $target.focus();
        }
        $(window).trigger('resize.simplemodal');
    },

    make_personal_email_row: function (shown) {
        var personal = this.personal_email;
        var sending = personal.view.sending;
        var busy = !!sending;
        var button = function (class_name, label, color, focus) {
            return $.make('button', {
                type: 'button',
                className: 'NB-modal-submit-button NB-modal-submit-' + color + ' ' + class_name,
                'data-focus': focus,
                disabled: busy
            }, label);
        };
        var link = function (class_name, label, focus) {
            return $.make('button', { type: 'button', className: 'NB-account-personal-email-link ' + class_name, 'data-focus': focus, disabled: busy }, label);
        };
        var lines = _.map(shown.lines, function (line) {
            var $line = $.make('div', { className: 'NB-account-personal-email-text', dir: 'auto' });
            if (!line.values) return $line.text(line.message);
            return $line.append(NEWSBLUR.utils.interpolate_nodes(line.message, { email: this.make_personal_email_address(line.values.email)[0] }));
        }, this);
        return $.make('div', { className: 'NB-preference NB-preference-personal-email' }, [
            $.make('div', { className: 'NB-preference-options' }, _.compact([
                shown.hint && $.make('div', { className: 'NB-account-personal-email-text', dir: 'auto' }).text(shown.hint),
                shown.address && $.make('div', { className: 'NB-account-personal-email-current' }, [this.make_personal_email_address(shown.address)]),
                lines.length && $.make('div', { className: 'NB-account-personal-email-lines', role: 'status', tabindex: '-1', 'data-focus': 'status' }, lines),
                shown.field && $.make('div', { className: 'NB-account-personal-email-inline' }, _.compact([
                    $.make('input', {
                        type: 'email',
                        id: 'NB-account-personal-email-input',
                        className: 'NB-account-personal-email-input',
                        dir: 'ltr',
                        autocomplete: 'email',
                        spellcheck: 'false',
                        'data-focus': 'input',
                        value: personal.typed
                    }),
                    button('NB-account-personal-email-add', busy && sending == 'add' ? gettext('Sending...') : gettext('Add'), 'green', 'add'),
                    shown.cancel && link('NB-account-personal-email-cancel', gettext('Cancel'), 'cancel')
                ])),
                (shown.send_again || shown.change || shown.remove || shown.other_address) && $.make('div', { className: 'NB-account-personal-email-buttons' }, _.compact([
                    shown.send_again && button('NB-account-personal-email-again', busy && sending == 'again' ? gettext('Sending...') : gettext('Send again'), 'grey', 'again'),
                    shown.change && button('NB-account-personal-email-change', gettext('Change'), 'grey', 'change'),
                    shown.remove && button('NB-account-personal-email-remove', gettext('Remove'), 'grey', 'remove'),
                    shown.other_address && link('NB-account-personal-email-other', gettext('Use a different address'), 'other')
                ])),
                personal.view.error && $.make('div', { className: 'NB-preference-error NB-account-personal-email-error', role: 'alert', dir: 'auto' }).text(personal.view.error)
            ])),
            $.make('div', { className: 'NB-preference-label' }, [
                shown.field ?
                    $.make('label', { 'for': 'NB-account-personal-email-input' }).text(gettext('Personal email')) :
                    $.make('span').text(gettext('Personal email'))
            ])
        ]);
    },

    // reader_account.js: an address, drawn as text and left to right whichever way the page runs.
    make_personal_email_address: function (email) {
        return $.make('span', { className: 'NB-account-personal-email-address', dir: 'ltr' }).text(email);
    },

    // reader_account.js: Add sends the address typed, Send again the one waiting as the server sent it, each alone
    // (common/team_security.js personal_email_add); an empty field sends nothing.
    add_personal_email: function (again) {
        var personal = this.personal_email;
        if (!personal || !personal.state) return;
        var $field = $('.NB-account-personal-email-input', this.$modal);
        var params = again ?
            (personal.state.pending_email ? { email: personal.state.pending_email } : null) :
            NEWSBLUR.team_security.personal_email_add($field.val());
        if (!params) {
            if (!again) $field.focus();
            return;
        }
        this.send_personal_email(again ? 'again' : 'add', 'sso/personal_email/add', params);
    },

    remove_personal_email: function () {
        this.send_personal_email('remove', 'sso/personal_email/remove', {});
    },

    // reader_account.js: one change to the personal email, with the row's buttons off while it is out. The answer
    // carries the personal email as it is now, which the row draws from with the server's sentence; a refusal keeps
    // the field and what was typed in it, with the server's words under it. What was typed while an address was
    // being added stays, unless it is the address that went.
    send_personal_email: function (kind, action, params) {
        var self = this;
        var personal = this.personal_email;
        if (!personal.state || personal.view.sending) return;
        personal.view.sending = kind;
        personal.view.error = null;
        this.render_personal_email();
        var answered = function (response) {
            self.capture_personal_email_typed();
            var answer = NEWSBLUR.team_security.personal_email_answer(response, personal.view,
                gettext('That didn\'t go through. Check your connection and try again.'));
            if (answer.state) personal.state = answer.state;
            personal.view = _.extend(answer.view, { sending: null });
            if (answer.sent && kind == 'add' && $.trim(personal.typed) == params.email) personal.typed = '';
            if (answer.sent) {
                personal.focus = { add: 'other', again: 'again', remove: 'input' }[kind];
            } else {
                personal.focus = kind == 'add' ? 'input' : kind;
            }
            self.render_personal_email(true);
        };
        this.model.team_action(action, params, answered, answered);
    },

    // reader_account.js: Change, and "Use a different address", open the field; Cancel or Escape closes it and the
    // keyboard goes back to the button that opened it.
    edit_personal_email: function (editing, opener) {
        var personal = this.personal_email;
        if (!personal || !personal.state) return;
        personal.view.editing = editing;
        personal.view.error = null;
        if (editing) personal.opener = opener;
        personal.focus = editing ? 'input' : personal.opener;
        this.render_personal_email();
    },

    serialize_preferences: function () {
        var preferences = {};
        var $form = this.$modal.find('.NB-preferences-form');

        $('input[type=radio]:checked, select, textarea, input[type=text], input[type=password]', $form).each(function () {
            var name = $(this).attr('name');
            var preference = preferences[name] = $(this).val();
            if (preference == 'true') preferences[name] = true;
            else if (preference == 'false') preferences[name] = false;
        });
        $('input[type=checkbox]', $form).each(function () {
            preferences[$(this).attr('name')] = $(this).is(':checked');
        });

        return preferences;
    },

    save_account_settings: function () {
        var self = this;
        var form = this.serialize_preferences();
        $('.NB-preference-error', this.$modal).text('');
        $('input[type=submit]', this.$modal).val(gettext('Saving...')).attr('disabled', true).addClass('NB-disabled');

        this.model.save_account_settings(form, _.bind(function (data) {
            if (data.code == -1) {
                $('.NB-preference-username .NB-preference-error', this.$modal).text(data.message);
                return self.disable_save();
            } else if (data.code == -2) {
                $('.NB-preference-email .NB-preference-error', this.$modal).text(data.message);
                return self.disable_save();
            } else if (data.code == -3) {
                $('.NB-preference-password .NB-preference-error', this.$modal).text(data.message);
                return self.disable_save();
            } else if (data.code == -4) {
                this.switch_tab('premium');
                $('.NB-preference-invoice-text .NB-preference-error', this.$modal).text(data.message);
                return self.disable_save();
            }

            NEWSBLUR.Preferences.invoice_text = data.payload.invoice_text;
            NEWSBLUR.Preferences.send_emails = data.payload.send_emails;
            NEWSBLUR.Preferences.notify_before_renewal = data.payload.notify_before_renewal;
            NEWSBLUR.Globals.username = data.payload.username;
            NEWSBLUR.Globals.email = data.payload.email;
            $('.NB-module-account-username').text(NEWSBLUR.Globals.username);
            $('.NB-feeds-header-user-name').text(NEWSBLUR.Globals.username);
            self.close();
        }, this));
    },

    make_premium_expire: function () {
        return $.make('div', [
            $.make('span', { className: 'NB-raquo' }, '&raquo;'),
            ' ',
            (NEWSBLUR.Globals.premium_expire && NEWSBLUR.utils.format_date(NEWSBLUR.Globals.premium_expire)),
            (!NEWSBLUR.Globals.premium_expire && $.make('b', gettext("Never gonna expire. Congrats!")))
        ]);
    },

    make_premium_renewal: function () {
        return $.make('div', [
            (NEWSBLUR.Globals.premium_renewal && $.make('a', { href: '#', className: 'NB-block NB-account-premium-cancel NB-modal-submit-button NB-modal-submit-red' }, gettext('Cancel subscription renewal'))),
            (!NEWSBLUR.Globals.premium_renewal && $.make('div', { className: 'NB-block' }, gettext("Your subscription is no longer active."))),
            (!NEWSBLUR.Globals.premium_renewal && $.make('a', { href: '#', className: 'NB-block NB-account-premium-renew NB-modal-submit-button NB-modal-submit-green' }, gettext('Restart your subscription')))
        ]);
    },

    make_premium_renewal_details: function () {
        return $.make('div', [
            (NEWSBLUR.Globals.premium_renewal && $.make('div', { className: 'NB-block' }, gettext('Your premium account is paid until:'))),
            (!NEWSBLUR.Globals.premium_renewal && $.make('div', { className: 'NB-block' }, gettext('Your premium account will downgrade on:')))
        ]);
    },

    // reader_account.js: The Usage credits tab, from /profile/usage_billing_history (its
    // usage_credits payload, in credits that are cents). Stripe sends the reader back here with
    // ?usage_billing=setup_complete as soon as checkout finishes, which can be a moment before
    // its webhook turns usage billing on, so this asks again until it is.
    fetch_ai_credits: function (attempt) {
        var self = this;
        attempt = attempt || 0;
        this.model.fetch_usage_billing_history(function (data) {
            if (!data || data.code !== 0 || !self.$modal || !data.usage_credits) return;
            NEWSBLUR.AICredits.update(data.usage_credits);
            self.ai_credits_history = data;
            var waiting = $.getQueryString('usage_billing') === 'setup_complete' && !data.usage_credits.is_usage_billing;
            self.render_ai_credits(waiting && attempt < 10);
            if (waiting && attempt < 10) {
                _.delay(function () { self.fetch_ai_credits(attempt + 1); }, 2000);
            }
        });
    },

    render_ai_credits: function (waiting_for_stripe) {
        var $tab = $('.NB-tab-aicredits', this.$modal);
        $tab.html(NEWSBLUR.AICredits.make_settings_panel(NEWSBLUR.AICredits.state(), this.ai_credits_history));
        if (waiting_for_stripe) {
            $tab.prepend($.make('div', { className: 'NB-ai-credits-setup-pending', role: 'status' },
                gettext("Stripe has your card. Usage billing turns on in a moment.")));
        }
    },

    // reader_account.js: Billing dates follow the interface language instead of English month names.
    format_billing_date: function (date, options) {
        return date.toLocaleDateString(document.documentElement.lang || undefined, options);
    },

    fetch_payment_history: function () {
        var self = this;
        this.model.fetch_payment_history(NEWSBLUR.Globals.user_id, _.bind(function (data) {
            var $history = $('.NB-account-payments', this.$modal).empty();

            if (NEWSBLUR.Globals.premium_renewal != data.premium_renewal) {
                NEWSBLUR.Globals.premium_renewal = data.premium_renewal;
                $(".NB-premium-renewal-container", this.$modal).html(this.make_premium_renewal());
                $(".NB-premium-renewal-details-container", this.$modal).html(this.make_premium_renewal_details());
            }

            if (NEWSBLUR.Globals.premium_expire != data.premium_expire) {
                if (data.premium_expire) {
                    NEWSBLUR.Globals.premium_expire = new Date(data.premium_expire);
                    $(".NB-premium-expire-container", this.$modal).html(this.make_premium_expire());
                }
            }

            if (!data.payments || !data.payments.length) {
                $history.append($.make('li', { className: 'NB-account-payment' }, [
                    $.make('i', gettext('No payments found.'))
                ]));
            } else {
                if (data.next_invoice) {
                    data.payments.splice(0, 0, data.next_invoice);
                }
                _.each(data.payments, function (payment) {
                    var date = new Date(payment.payment_date);
                    var $invoice_link = null;

                    // Only show invoice link for completed payments (not scheduled ones)
                    if (!payment.scheduled && payment.id) {
                        $invoice_link = $.make('a', {
                            href: '/profile/invoice/' + payment.id + '/',
                            target: '_blank',
                            className: 'NB-account-payment-invoice'
                        }, [
                            $.make('span', { className: 'NB-account-payment-invoice-icon' }),
                            gettext('Invoice')
                        ]);
                    }

                    // reader_account.js: a team owner's next bill says, in the server's words, that it is the team's base
                    // and an estimate of this month's teammates so far (apps/team/client_billing.py next_invoice_terms).
                    var message = payment.scheduled && payment.message;
                    $history.append($.make('li', { className: 'NB-account-payment ' + (payment.scheduled ? ' NB-scheduled' : '') + (payment.refunded ? ' NB-refunded' : '') + (message ? ' NB-has-message' : '') }, _.compact([
                        $.make('div', { className: 'NB-account-payment-date' }, self.format_billing_date(date, { year: 'numeric', month: 'long', day: '2-digit' })),
                        $.make('div', { className: 'NB-account-payment-amount' }, "$" + payment.payment_amount),
                        $.make('div', { className: 'NB-account-payment-provider' }, payment.payment_provider),
                        $invoice_link,
                        message && $.make('div', { className: 'NB-account-payment-message' }).text(message)
                    ])));
                });
            }

            $(window).resize();
        }, this));
    },

    handle_click: function (elem, e) {
        var self = this;

        $.targetIs(e, { tagSelector: '.NB-ai-credits-setup' }, function ($t) {
            e.preventDefault();
            NEWSBLUR.AICredits.setup_usage_billing($('.NB-tab-aicredits', self.$modal));
        });
        $.targetIs(e, { tagSelector: '.NB-ai-credits-manage' }, function ($t) {
            e.preventDefault();
            NEWSBLUR.AICredits.manage_usage_billing();
        });
        $.targetIs(e, { tagSelector: '.NB-ai-credits-cancel' }, function ($t) {
            e.preventDefault();
            NEWSBLUR.AICredits.cancel_usage_billing($('.NB-tab-aicredits', self.$modal), function () {
                self.render_ai_credits();
            });
        });
        $.targetIs(e, { tagSelector: '.NB-ai-credits-limit-save' }, function ($t) {
            e.preventDefault();
            NEWSBLUR.AICredits.save_limit($('.NB-tab-aicredits', self.$modal), function () {
                self.render_ai_credits();
            });
        });
        $.targetIs(e, { tagSelector: '.NB-ai-credits-open-settings' }, function ($t) {
            e.preventDefault();
            self.switch_tab('aicredits');
        });
        $.targetIs(e, { tagSelector: '.NB-ai-credits-focus-limit' }, function ($t) {
            e.preventDefault();
            NEWSBLUR.AICredits.focus_limit($('.NB-tab-aicredits', self.$modal));
        });
        $.targetIs(e, { tagSelector: '.NB-ai-credits-upgrade-link' }, function ($t) {
            e.preventDefault();
            self.close_and_load_premium({ highlight_feature: 'archive-credits' });
        });

        $.targetIs(e, { tagSelector: '.NB-account-connect-provider' }, function ($t) {
            e.preventDefault();
            self.connect_provider($t.attr('data-provider'));
        });
        $.targetIs(e, { tagSelector: '.NB-account-disconnect-provider' }, function ($t) {
            e.preventDefault();
            self.disconnect_provider($t);
        });
        $.targetIs(e, { tagSelector: '.NB-account-personal-email-add' }, function () {
            e.preventDefault();
            self.add_personal_email(false);
        });
        $.targetIs(e, { tagSelector: '.NB-account-personal-email-again' }, function () {
            e.preventDefault();
            self.add_personal_email(true);
        });
        $.targetIs(e, { tagSelector: '.NB-account-personal-email-remove' }, function () {
            e.preventDefault();
            self.remove_personal_email();
        });
        $.targetIs(e, { tagSelector: '.NB-account-personal-email-change' }, function () {
            e.preventDefault();
            self.edit_personal_email(true, 'change');
        });
        $.targetIs(e, { tagSelector: '.NB-account-personal-email-other' }, function () {
            e.preventDefault();
            self.edit_personal_email(true, 'other');
        });
        $.targetIs(e, { tagSelector: '.NB-account-personal-email-cancel' }, function () {
            e.preventDefault();
            self.edit_personal_email(false);
        });
        $.targetIs(e, { tagSelector: '.NB-modal-tab' }, function ($t, $p) {
            e.preventDefault();
            var newtab;
            if ($t.hasClass('NB-modal-tab-account')) {
                newtab = 'account';
            } else if ($t.hasClass('NB-modal-tab-premium')) {
                newtab = 'premium';
            } else if ($t.hasClass('NB-modal-tab-aicredits')) {
                newtab = 'aicredits';
            } else if ($t.hasClass('NB-modal-tab-emails')) {
                newtab = 'emails';
            } else if ($t.hasClass('NB-modal-tab-custom')) {
                newtab = 'custom';
            } else if ($t.hasClass('NB-modal-tab-oauth')) {
                newtab = 'oauth';
            }
            self.switch_tab(newtab);
        });
        $.targetIs(e, { tagSelector: '.NB-account-premium-modal' }, function ($t, $p) {
            e.preventDefault();

            self.close_and_load_premium();
        });
        $.targetIs(e, { tagSelector: '.NB-account-team-plans' }, function ($t, $p) {
            e.preventDefault();
            self.close_and_load_premium({ plan: 'teams' });
        });
        $.targetIs(e, { tagSelector: '.NB-account-premium-renew' }, function ($t, $p) {
            e.preventDefault();

            self.close_and_load_premium({ 'renew': true });
        });
        $.targetIs(e, { tagSelector: '.NB-account-premium-cancel' }, function ($t, $p) {
            e.preventDefault();

            self.cancel_premium();
        });
        $.targetIs(e, { tagSelector: '.NB-account-delete-all-sites' }, function ($t, $p) {
            e.preventDefault();

            self.delete_all_sites();
        });
        $.targetIs(e, { tagSelector: '.NB-account-delete-saved-stories' }, function ($t, $p) {
            e.preventDefault();

            self.delete_saved_stories();
        });
        $.targetIs(e, { tagSelector: '.NB-account-delete-shared-stories' }, function ($t, $p) {
            e.preventDefault();

            self.delete_shared_stories();
        });
        $.targetIs(e, { tagSelector: '.NB-account-delete-classifiers' }, function ($t, $p) {
            e.preventDefault();

            self.delete_classifiers();
        });
        $.targetIs(e, { tagSelector: '.NB-modal-cancel' }, function ($t, $p) {
            e.preventDefault();

            self.close();
        });
    },

    handle_change: function () {
        var $form = this.$modal.find('.NB-preferences-form');
        $('.NB-account-invoice-text', this.$modal).on('input change', _.bind(this.enable_save, this));
        $('input[type=radio],input[type=checkbox],select,input', $form).not('.NB-preference-delete-classifiers input').bind('change', _.bind(this.enable_save, this));
        $('input', $form).not('.NB-preference-delete-classifiers input').bind('keydown', _.bind(this.enable_save, this));
        $('.NB-tab-custom', this.$modal).delegate('input[type=text],textarea', 'keydown', _.bind(this.enable_save, this));
        $('.NB-tab-custom', this.$modal).delegate('input,textarea', 'change', _.bind(this.enable_save, this));
    },

    enable_save: function () {
        $('input[type=submit]', this.$modal).removeAttr('disabled').removeClass('NB-disabled').val(gettext('Save My Account'));
    },

    disable_save: function () {
        this.resize();
        $('input[type=submit]', this.$modal).attr('disabled', true).addClass('NB-disabled').val(gettext('Change what you like above...'));
    }

});
