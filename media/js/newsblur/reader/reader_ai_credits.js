// reader_ai_credits.js: Monthly usage credits for natural language classifiers and X feeds
// on the web: the month bar, the strip under the trainer's AI sections, the Usage credits tab
// in the account dialog, the cost rate card, and the notice when credits run low or out.
//
// Every number comes from apps/analyzer/ai_credits.py state(), which arrives in
// templates/base.html NEWSBLUR.Globals.ai_credits and is refreshed by
// /analyzer/ai_classifier_usage (the trainer) and /profile/usage_billing_history (the account
// dialog). 1 cent buys 1,000 credits ($0.00001/credit).
NEWSBLUR.AICredits = {

    state: function () {
        return NEWSBLUR.Globals.ai_credits;
    },

    update: function (state) {
        if (!state) return;
        NEWSBLUR.Globals.ai_credits = state;
        NEWSBLUR.Globals.is_usage_billing = state.is_usage_billing;
        NEWSBLUR.Globals.usage_billing_limit = state.monthly_limit;
        NEWSBLUR.Globals.can_use_ai_classifiers = state.pause_reason !== 'plan';
    },

    // Self-hosted servers don't count credits, so there's nothing to show.
    is_counted: function (state) {
        return !!(state && !state.is_unlimited);
    },

    locale: function () {
        return (typeof document !== 'undefined' && document.documentElement && document.documentElement.lang) || undefined;
    },

    // Credits are whole numbers, grouped: "12,340".
    format_credits: function (value) {
        return Math.round(Number(value || 0)).toLocaleString(this.locale());
    },

    format_usd: function (value) {
        return Number(value || 0).toLocaleString(this.locale(), { style: 'currency', currency: 'USD' });
    },

    // Format sub-cent per-unit prices without rounding away precision (e.g. $0.0075, $0.015).
    format_unit_usd: function (value) {
        var num = Number(value || 0);
        var formatted = num.toFixed(4).replace(/0+$/, '').replace(/\.$/, '');
        var parts = formatted.split('.');
        if (parts.length < 2 || parts[1].length < 2) {
            return this.format_usd(num);
        }
        return num.toLocaleString(this.locale(), {
            style: 'currency',
            currency: 'USD',
            minimumFractionDigits: parts[1].length,
            maximumFractionDigits: parts[1].length
        });
    },

    x_feeds_info: function (state) {
        var info = (state && state.x_feeds) || {};
        return {
            enabled: !!info.enabled,
            can_use: !!info.can_use,
            pause_reason: info.pause_reason || null,
            used: Number(info.used !== undefined ? info.used : (state && state.x_used) || 0),
            used_usd: Number(info.used_usd || 0),
            posts: Number(info.posts || 0),
            lookups: Number(info.lookups || 0),
            post_credits: Number(info.post_credits !== undefined ? info.post_credits : 750),
            post_usd: Number(info.post_usd !== undefined ? info.post_usd : 0.0075),
            lookup_credits: Number(info.lookup_credits !== undefined ? info.lookup_credits : 1500),
            lookup_usd: Number(info.lookup_usd !== undefined ? info.lookup_usd : 0.015),
            feeds: info.feeds || [],
            // reader_ai_credits.js: only a team's owner is sent teammates (apps/team/x_feeds.py x_teammate_shares),
            // and only once a teammate's share exists.
            teammates: info.teammates || []
        };
    },

    // reader_ai_credits.js: on a team the team pays for X feeds (apps/team/x_feeds.py). A teammate's credits are
    // the team's (is_managed_by_team_owner), and the owner is the account whose team role says so
    // (templates/base.html NEWSBLUR.Globals.team_role). An account on no team is neither.
    is_team_x_billing: function (state) {
        return !!(state && state.is_managed_by_team_owner) || NEWSBLUR.Globals.team_role == 'owner';
    },

    // "Dec 1" from "2026-12-01", in the interface language, without a timezone shift.
    format_day: function (iso) {
        var parts = (iso || '').split('-');
        var date = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
        return date.toLocaleDateString(this.locale(), { month: 'short', day: 'numeric' });
    },

    // The month bar's color follows the intelligence colors: green while credits last, amber
    // near the end, red when filters are paused. Past the plan with usage billing it stays green.
    tone: function (state) {
        if (state.is_paused) return 'out';
        if (state.is_warning) return 'warn';
        return 'ok';
    },

    summary_text: function (state) {
        if (!state.included && state.is_usage_billing) {
            var used_rounded = Math.round(Number(state.used || 0));
            return interpolate(ngettext(
                "%(used)s credit used",
                "%(used)s credits used",
                used_rounded
            ), {
                used: this.format_credits(state.used)
            }, true);
        }
        if (state.included && state.used > state.included) {
            return interpolate(ngettext(
                "%(used)s credits used, %(over)s past your plan's %(included)s",
                "%(used)s credits used, %(over)s past your plan's %(included)s",
                state.included
            ), {
                used: this.format_credits(state.used),
                over: this.format_credits(state.used - state.included),
                included: this.format_credits(state.included)
            }, true);
        }
        return interpolate(ngettext(
            "%(used)s of %(included)s credit used",
            "%(used)s of %(included)s credits used",
            state.included
        ), {
            used: this.format_credits(state.used),
            included: this.format_credits(state.included)
        }, true);
    },

    resets_text: function (state) {
        return interpolate(gettext("Resets %(date)s"), { date: this.format_day(state.resets_on) }, true);
    },

    // The month bar: green (or amber, or red) for what's used over a light gray track, a striped
    // stretch for where the last week's pace ends the month, and a notch where the plan's credits
    // end once the bar runs past them.
    make_month_bar: function (state, options) {
        options = options || {};
        var included = state.included;
        var used = state.used;
        var projected = state.forecast ? Math.max(state.forecast.credits, used) : used;
        var furthest = Math.max(used, projected);
        var scale = Math.max(included, 1);
        if (furthest > scale) {
            // The plan's notch stays at least halfway along the bar, however far the pace runs.
            scale = included ? Math.min(furthest, included * 2) : furthest;
        }
        var percent = function (credits) {
            return Math.max(0, Math.min(100, credits / scale * 100));
        };

        return $.make('div', {
            className: 'NB-ai-credits-bar NB-ai-credits-tone-' + this.tone(state) +
                (options.large ? ' NB-ai-credits-bar-large' : ''),
            role: 'img',
            'aria-label': this.summary_text(state)
        }, [
            (projected > used && $.make('div', {
                className: 'NB-ai-credits-bar-forecast',
                style: 'width: ' + percent(projected) + '%'
            })),
            $.make('div', { className: 'NB-ai-credits-bar-used', style: 'width: ' + percent(used) + '%' }),
            (included && scale > included && $.make('div', {
                className: 'NB-ai-credits-bar-notch',
                style: 'left: ' + percent(included) + '%'
            }))
        ]);
    },

    // What usage billing would add this month, as a sentence, or null when it's nothing.
    forecast_cost_text: function (state) {
        var cost = state.forecast && state.forecast.overage_usd;
        if (!cost) return null;
        return interpolate(gettext("About %(cost)s this month at your pace."), { cost: this.format_usd(cost) }, true);
    },

    forecast_text: function (state) {
        var forecast = state.forecast;
        if (!forecast) return null;
        if (forecast.runs_out_on && !state.is_paused) {
            return interpolate(gettext("At this pace your credits run out around %(date)s."),
                { date: this.format_day(forecast.runs_out_on) }, true);
        }
        var projected = Math.round(forecast.credits);
        if (!state.is_paused && projected > Math.round(state.used)) {
            return interpolate(ngettext(
                "At this pace you'll use about %(count)s credit this month.",
                "At this pace you'll use about %(count)s credits this month.",
                projected
            ), { count: this.format_credits(projected) }, true);
        }
        return null;
    },

    // The sentences and the one action for the reader's state, shared by the trainer strip
    // and the reader notice. action is 'billing' (explain and set up usage billing), 'limit'
    // (change the monthly limit), or null.
    describe: function (state) {
        var reset_day = this.format_day(state.resets_on);
        var description = { title: null, lines: [], action: null, action_note: null };
        if (state.pause_reason === 'credits') {
            description.title = interpolate(gettext("Your natural language classifiers are paused until %(date)s."), { date: reset_day }, true);
            description.lines.push(interpolate(ngettext(
                "This month's %(count)s credit is used.",
                "This month's %(count)s credits are used.",
                state.included
            ), { count: this.format_credits(state.included) }, true));
            if (state.is_billing_available) {
                description.action = 'billing';
                description.action_label = gettext("Turn on usage billing");
                description.action_note = this.forecast_cost_text(state) ?
                    interpolate(gettext("1¢ per 1,000 credits past your plan's, about %(cost)s this month."),
                        { cost: this.format_usd(state.forecast.overage_usd) }, true) :
                    gettext("1¢ per 1,000 credits past your plan's.");
            }
        } else if (state.pause_reason === 'limit') {
            description.title = interpolate(
                gettext("Your usage credits reached your %(limit)s monthly limit. Natural language classifiers and X feeds are paused until %(date)s."),
                { limit: this.format_usd(state.monthly_limit), date: reset_day }, true);
            description.action = 'limit';
            description.action_label = gettext("Change limit");
        } else if (state.is_usage_billing) {
            if (state.included > 0) {
                description.lines.push(interpolate(ngettext(
                    "Usage billing is on. Credits past your %(count)s cost 1¢ per 1,000: %(cost)s so far this month.",
                    "Usage billing is on. Credits past your %(count)s cost 1¢ per 1,000: %(cost)s so far this month.",
                    state.included
                ), { count: this.format_credits(state.included), cost: this.format_usd(state.overage_usd) }, true));
            } else {
                description.lines.push(interpolate(
                    gettext("Usage billing is on. Credits cost 1¢ per 1,000: %(cost)s so far this month."),
                    { cost: this.format_usd(state.overage_usd) }, true));
            }
            if (state.unbilled_usd > 0) {
                description.lines.push(interpolate(
                    gettext("%(unbilled)s is waiting to be charged: at the start of next month if it's at least %(minimum)s, or right away at %(immediate)s."),
                    {
                        unbilled: this.format_usd(state.unbilled_usd),
                        minimum: this.format_usd(state.minimum_charge_usd),
                        immediate: this.format_usd(state.immediate_charge_usd)
                    }, true));
            }
            if (state.is_warning && state.monthly_limit) {
                description.lines.push(interpolate(gettext("You're close to your %(limit)s monthly limit."),
                    { limit: this.format_usd(state.monthly_limit) }, true));
                description.action = 'limit';
                description.action_label = gettext("Change limit");
            }
        } else {
            var forecast_line = this.forecast_text(state);
            if (forecast_line) description.lines.push(forecast_line);
            if (state.is_warning && state.is_billing_available) {
                description.action = 'billing';
                description.action_label = gettext("Keep classifiers running");
                var cost_line = this.forecast_cost_text(state);
                description.action_note = gettext("Past your credits, classifiers keep running at 1¢ per 1,000 credits.") +
                    (cost_line ? ' ' + cost_line : '');
            }
        }
        // reader_ai_credits.js: on a team the credits are the owner's, and only the owner turns usage billing on or
        // changes its limit (apps/profile/views.py _team_billing_refusal), so a teammate reads who does instead.
        if (state.is_managed_by_team_owner && description.action) {
            description.action = null;
            description.action_note = null;
            description.lines.push(this.team_owner_text());
        }
        return description;
    },

    team_owner_text: function () {
        return gettext("Your team's owner manages usage billing for the team's credits.");
    },

    make_action: function (description) {
        if (!description.action) return null;
        return $.make('div', { className: 'NB-ai-credits-action' }, [
            $.make('a', {
                href: '#',
                className: 'NB-ai-credits-open-settings NB-modal-submit-button ' +
                    (description.action === 'billing' ? 'NB-modal-submit-green' : 'NB-ai-credits-button-secondary')
            }, description.action_label),
            (description.action_note && $.make('span', { className: 'NB-ai-credits-action-note' }).text(description.action_note))
        ]);
    },

    // reader_ai_credits.js: Inline CTA row shown when subscribing to an X feed requires usage
    // billing or hits the monthly limit (shared by reader_add_feed.js, add_site_view.js, and
    // feed_badge_view.js).
    make_x_billing_action: function (data) {
        data = data || {};
        // reader_ai_credits.js: a teammate refused because of the team's usage billing is told so in the message
        // (apps/team/x_feeds.py team_x_message) and has nothing to open: the team's owner manages usage billing.
        // An empty set, so each caller's append draws nothing and the message stands alone.
        if (_.contains(['team_billing_off', 'team_limit'], data.x_billing_reason)) return $();
        var defaults = this.x_feeds_info(this.state());
        var post_credits = data.x_post_credits !== undefined ? data.x_post_credits : defaults.post_credits;
        var post_usd = data.x_post_usd !== undefined ? data.x_post_usd : defaults.post_usd;
        var lookup_credits = data.x_lookup_credits !== undefined ? data.x_lookup_credits : defaults.lookup_credits;
        var lookup_usd = data.x_lookup_usd !== undefined ? data.x_lookup_usd : defaults.lookup_usd;
        var label = data.x_billing_reason === 'limit' ?
            gettext('Change limit in Usage credits') :
            gettext('Open Usage credits');
        return $.make('div', { className: 'NB-add-x-billing-action' }, [
            $.make('a', {
                href: '#',
                className: 'NB-add-open-usage-credits NB-modal-submit-button NB-modal-submit-green'
            }, label),
            $.make('span', { className: 'NB-add-x-billing-rates' }).text(interpolate(
                gettext("%(post_credits)s credits (%(post_usd)s)/post \u00b7 %(lookup_credits)s (%(lookup_usd)s)/30-day lookup"),
                {
                    post_credits: this.format_credits(post_credits),
                    post_usd: this.format_unit_usd(post_usd),
                    lookup_credits: this.format_credits(lookup_credits),
                    lookup_usd: this.format_unit_usd(lookup_usd)
                },
                true
            ))
        ]);
    },

    // reader_classifier.js: The credits row at the bottom of the trainer's AI filter card, or null
    // when there's nothing to show (a self-hosted server, or a free account, whose card says so
    // instead). The row opens the account dialog's AI credits tab, which has the reset date.
    make_trainer_strip: function (state) {
        if (!this.is_counted(state) || state.pause_reason === 'plan') return null;
        var description = this.describe(state);
        return $.make('div', { className: 'NB-ai-credits-strip NB-ai-credits-tone-' + this.tone(state) }, [
            $.make('a', { href: '#', className: 'NB-ai-credits-strip-heading NB-ai-credits-open-settings' }, [
                $.make('span', { className: 'NB-ai-credits-summary' }).text(this.summary_text(state)),
                $.make('span', { className: 'NB-ai-credits-chevron', 'aria-hidden': 'true' }, '\u203a')
            ]),
            this.make_month_bar(state),
            (description.title && $.make('div', { className: 'NB-ai-credits-title' }).text(description.title)),
            _.map(description.lines, function (line) {
                return $.make('div', { className: 'NB-ai-credits-line' }).text(line);
            }),
            this.make_upgrade_line(state),
            this.make_action(description)
        ]);
    },

    // reader_ai_credits.js: For a reader on Premium alone, Premium Archive's monthly credits
    // (apps/analyzer/ai_credits.py upgrade_credits), linking to the upgrade dialog. The trainer,
    // the account dialog and the notice each open that dialog from .NB-ai-credits-upgrade-link.
    make_upgrade_line: function (state) {
        if (!state.upgrade_credits) return null;
        return $.make('div', { className: 'NB-ai-credits-line NB-ai-credits-upgrade' }, [
            $.make('a', { href: '#', className: 'NB-ai-credits-upgrade-link' }).text(interpolate(ngettext(
                "Upgrade to Premium Archive for %(count)s credit a month.",
                "Upgrade to Premium Archive for %(count)s credits a month.",
                state.upgrade_credits
            ), { count: this.format_credits(state.upgrade_credits) }, true))
        ]);
    },

    // reader_classifier.js: Under each AI section, what one filter like it spends on this site.
    estimate_text: function (credits_per_month, include_images) {
        if (credits_per_month === undefined || credits_per_month === null) return null;
        var rounded = Math.round(credits_per_month);
        if (rounded < 1) {
            return include_images ?
                gettext("An image classifier on this site uses less than one credit a month.") :
                gettext("A text classifier on this site uses less than one credit a month.");
        }
        var count = this.format_credits(rounded);
        return interpolate(include_images ?
            ngettext("An image classifier on this site uses about %(count)s credit a month.",
                "An image classifier on this site uses about %(count)s credits a month.", rounded) :
            ngettext("A text classifier on this site uses about %(count)s credit a month.",
                "A text classifier on this site uses about %(count)s credits a month.", rounded),
            { count: count }, true);
    },

    // reader_classifier.js: The banner for a free account, whose filters save but don't run.
    make_plan_banner: function () {
        var $tier_link = $.make('a', { href: '#', className: 'NB-classifier-premium-link' }, gettext('Premium'));
        return $.make('div', { className: 'NB-ai-filter-upgrade-banner-inner' }, [
            NEWSBLUR.utils.interpolate_nodes(
                gettext("Natural language classifiers are saved but only run on %(tier_link)s."),
                { tier_link: $tier_link },
                function (text) { return $.make('b').text(text); }
            ),
            document.createTextNode(' ' + gettext("Premium includes 100 credits a month, Archive 10,000 and Pro 100,000."))
        ]);
    },

    // =====================================
    // = Account dialog: Usage credits tab =
    // =====================================

    make_breakdown: function (state) {
        var self = this;
        var x = this.x_feeds_info(state);
        var ai_used = Number(state.ai_used !== undefined ? state.ai_used : Math.max(0, (state.used || 0) - x.used));
        if (!state.used && !state.is_usage_billing && !x.enabled) return null;

        var x_detail_parts = [];
        if (x.posts > 0) {
            x_detail_parts.push(interpolate(ngettext(
                "%(count)s post",
                "%(count)s posts",
                x.posts
            ), { count: this.format_credits(x.posts) }, true));
        }
        if (x.lookups > 0) {
            x_detail_parts.push(interpolate(ngettext(
                "%(count)s profile lookup",
                "%(count)s profile lookups",
                x.lookups
            ), { count: this.format_credits(x.lookups) }, true));
        }
        var x_value = x.used > 0 ?
            interpolate(gettext("%(credits)s credits (%(cost)s)"), {
                credits: this.format_credits(x.used),
                cost: this.format_unit_usd(x.used_usd)
            }, true) :
            interpolate(gettext("%(credits)s credits"), { credits: this.format_credits(0) }, true);
        var ai_value = interpolate(ngettext(
            "%(credits)s credit",
            "%(credits)s credits",
            Math.round(ai_used)
        ), { credits: this.format_credits(ai_used) }, true);

        var rows = [
            $.make('div', { className: 'NB-ai-credits-breakdown-row' }, [
                $.make('span', { className: 'NB-ai-credits-breakdown-label' }, gettext('Natural language classifiers')),
                $.make('span', { className: 'NB-ai-credits-breakdown-value' }).text(ai_value)
            ]),
            $.make('div', { className: 'NB-ai-credits-breakdown-row' }, [
                $.make('span', { className: 'NB-ai-credits-breakdown-label' }, [
                    gettext('X feeds'),
                    (x_detail_parts.length > 0 && $.make('span', { className: 'NB-ai-credits-breakdown-meta' }).text(' \u00b7 ' + x_detail_parts.join(', ')))
                ]),
                $.make('span', { className: 'NB-ai-credits-breakdown-value' }).text(x_value)
            ])
        ];

        var $feeds = null;
        if (x.feeds && x.feeds.length) {
            $feeds = $.make('ul', { className: 'NB-ai-credits-x-feeds' }, _.map(x.feeds, function (feed) {
                return self.make_x_usage_row(feed.feed_title || '', feed);
            }));
        }
        var $teammates = this.make_x_teammates(state, x);

        return $.make('div', { className: 'NB-ai-credits-breakdown' },
            rows.concat($feeds ? [$feeds] : [], $teammates ? [$teammates] : []));
    },

    // reader_ai_credits.js: one row of the X feeds group, a site or a teammate's share (make_x_teammates), so both
    // read their posts, credits and dollars the same way.
    make_x_usage_row: function (name, usage) {
        var posts_label = usage.posts ?
            ' \u00b7 ' + interpolate(ngettext("%(count)s post", "%(count)s posts", usage.posts), {
                count: this.format_credits(usage.posts)
            }, true) :
            '';
        return $.make('li', { className: 'NB-ai-credits-x-feed-row' }, [
            $.make('span', { className: 'NB-ai-credits-x-feed-name' }, [
                document.createTextNode(name),
                (posts_label && $.make('span', { className: 'NB-ai-credits-breakdown-meta' }).text(posts_label))
            ]),
            $.make('span', { className: 'NB-ai-credits-breakdown-value' }).text(
                interpolate(gettext("%(credits)s (%(cost)s)"), {
                    credits: this.format_credits(usage.credits),
                    cost: this.format_unit_usd(usage.usd)
                }, true)
            )
        ]);
    },

    // reader_ai_credits.js: a team's owner reads what each teammate's own X feeds cost the team this month, in the
    // order the server sends (most first), without the feeds, which aren't named to the owner. A deleted account has
    // no username. A teammate is sent no list and is never drawn one.
    make_x_teammates: function (state, x) {
        var self = this;
        if (state.is_managed_by_team_owner || !x.teammates.length) return null;
        return $.make('div', { className: 'NB-ai-credits-x-teammates' }, [
            $.make('div', { className: 'NB-ai-credits-x-teammates-heading' }).text(gettext("Your teammates' own X feeds")),
            $.make('ul', { className: 'NB-ai-credits-x-feeds' }, _.map(x.teammates, function (share) {
                return self.make_x_usage_row(share.username || gettext("A former teammate"), share);
            }))
        ]);
    },

    make_rates_preference: function (state) {
        var x = this.x_feeds_info(state);
        var items = [
            {
                label: gettext('Credit rate'),
                value: gettext('1,000 credits = $0.01 ($1 = 100,000)')
            },
            {
                label: gettext('Text classifier'),
                value: gettext('~1.4 credits / story')
            },
            {
                label: gettext('Image classifier'),
                value: gettext('~10 credits / story')
            },
            {
                label: gettext('X post read'),
                value: interpolate(gettext("%(credits)s credits (%(cost)s) / post"), {
                    credits: this.format_credits(x.post_credits),
                    cost: this.format_unit_usd(x.post_usd)
                }, true)
            },
            {
                label: gettext('X profile lookup'),
                value: interpolate(gettext("%(credits)s credits (%(cost)s) / 30 days"), {
                    credits: this.format_credits(x.lookup_credits),
                    cost: this.format_unit_usd(x.lookup_usd)
                }, true)
            },
            {
                label: gettext('Empty X check'),
                value: gettext('0 credits ($0.00)')
            }
        ];

        return $.make('div', { className: 'NB-preference NB-ai-credits-rates' }, [
            $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-ai-credits-rates-list' }, _.map(items, function (item) {
                    return $.make('div', { className: 'NB-ai-credits-rate-row' }, [
                        $.make('span', { className: 'NB-ai-credits-rate-label' }).text(item.label),
                        $.make('span', { className: 'NB-ai-credits-rate-value' }).text(item.value)
                    ]);
                })),
                // reader_ai_credits.js: on a team the team is charged once for a feed's posts, however many
                // teammates follow it (utils/twitter_fetcher.py charge_x_feed_subscribers).
                $.make('div', { className: 'NB-ai-credits-limit-help' }, this.is_team_x_billing(state) ?
                    gettext("X feeds require usage billing on any plan, include no per-account feed cap, and exclude replies and retweets by default. Your team pays once for each X feed's posts, however many teammates follow it.") :
                    gettext("X feeds require usage billing on any plan, include no per-account feed cap, and exclude replies and retweets by default. Each active subscriber pays for their own X posts."))
            ]),
            $.make('div', { className: 'NB-preference-label' }, [
                gettext('What credits cost'),
                $.make('div', { className: 'NB-preference-sublabel' },
                    gettext("Included plan credits are used first."))
            ])
        ]);
    },

    // reader_account.js: The Usage credits tab, rebuilt whenever usage_billing_history returns.
    make_settings_panel: function (state, history) {
        history = history || {};
        if (!this.is_counted(state)) {
            return $.make('div', { className: 'NB-ai-credits-settings' }, [
                $.make('div', { className: 'NB-preference' }, [
                    $.make('div', { className: 'NB-preference-options' },
                        gettext("Natural language classifiers and X feeds run without credits on this server.")),
                    $.make('div', { className: 'NB-preference-label' }, gettext('Usage credits'))
                ])
            ]);
        }
        var description = this.describe(state);
        var forecast_line = this.forecast_text(state);
        var $month = $.make('div', { className: 'NB-preference NB-ai-credits-month' }, [
            $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-ai-credits-strip-heading' }, [
                    $.make('span', { className: 'NB-ai-credits-summary' }).text(this.summary_text(state)),
                    $.make('span', { className: 'NB-ai-credits-resets' }).text(this.resets_text(state))
                ]),
                this.make_month_bar(state, { large: true }),
                (description.title && $.make('div', { className: 'NB-ai-credits-title' }).text(description.title)),
                (forecast_line && !state.is_usage_billing && $.make('div', { className: 'NB-ai-credits-line' }).text(forecast_line)),
                this.make_breakdown(state),
                this.make_upgrade_line(state),
                (state.pause_reason === 'plan' && $.make('div', { className: 'NB-ai-credits-line' }, [
                    document.createTextNode(gettext("Natural language classifiers are saved but only run on Premium (100 credits a month, Archive 10,000, Pro 100,000). X feeds work on any plan, including Free, once usage billing is turned on.") + ' '),
                    $.make('a', { href: '#', className: 'NB-account-premium-modal' }, gettext("Upgrade"))
                ]))
            ]),
            $.make('div', { className: 'NB-preference-label' }, [
                gettext('This month'),
                $.make('div', { className: 'NB-preference-sublabel' },
                    gettext("Shared across natural language classifiers and X feeds."))
            ])
        ]);

        var $rates = this.make_rates_preference(state);
        var $billing = state.is_billing_available && this.make_billing_preference(state, description);
        // reader_ai_credits.js: a teammate's charges are the team owner's own (apps/profile/views.py
        // usage_billing_history), so there's no list of them to show.
        var $invoices = state.is_usage_billing && !state.is_managed_by_team_owner && this.make_invoices_preference(history);

        return $.make('div', { className: 'NB-ai-credits-settings' }, [$month, $rates, $billing, $invoices]);
    },

    make_limit_field: function (state) {
        return $.make('div', { className: 'NB-ai-credits-limit' }, [
            $.make('label', { 'for': 'NB-ai-credits-limit-input', className: 'NB-ai-credits-limit-label' }, gettext("Monthly limit")),
            $.make('div', { className: 'NB-ai-credits-limit-row' }, [
                $.make('span', { className: 'NB-ai-credits-limit-dollar' }, '$'),
                $.make('input', {
                    type: 'number',
                    id: 'NB-ai-credits-limit-input',
                    className: 'NB-ai-credits-limit-input',
                    placeholder: gettext('No limit'),
                    min: '1',
                    step: '1',
                    value: state.monthly_limit || ''
                }),
                $.make('a', { href: '#', className: 'NB-ai-credits-limit-save NB-modal-submit-button NB-ai-credits-button-secondary' }, gettext("Save limit"))
            ]),
            $.make('div', { className: 'NB-ai-credits-limit-help' },
                gettext("Classifiers and X feeds pause when usage billing reaches it. Leave empty for no limit.")),
            $.make('div', { className: 'NB-ai-credits-limit-status', role: 'status' })
        ]);
    },

    make_billing_preference: function (state, description) {
        var cost_line = this.forecast_cost_text(state);
        var first_charge = this.format_usd(state.first_immediate_charge_usd !== undefined ? state.first_immediate_charge_usd : 5);
        var subsequent_charge = this.format_usd(state.subsequent_immediate_charge_usd !== undefined ? state.subsequent_immediate_charge_usd : 10);
        var min_charge = this.format_usd(state.minimum_charge_usd !== undefined ? state.minimum_charge_usd : 5);
        var $options;
        if (state.is_managed_by_team_owner) {
            $options = $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-ai-credits-line' }).text(this.team_owner_text())
            ]);
        } else if (state.is_usage_billing) {
            $options = $.make('div', { className: 'NB-preference-options' }, [
                _.map(this.describe(_.extend({}, state, { pause_reason: null, is_paused: false })).lines, function (line) {
                    return $.make('div', { className: 'NB-ai-credits-line' }).text(line);
                }),
                $.make('div', { className: 'NB-ai-credits-line NB-ai-credits-cadence' }).text(
                    state.has_completed_charge ?
                        interpolate(gettext("Charges immediately at %(subsequent)s, or at month's end once at least %(minimum)s."), {
                            subsequent: subsequent_charge,
                            minimum: min_charge
                        }, true) :
                        interpolate(gettext("Your first charge triggers right away at %(first)s; subsequent charges trigger at %(subsequent)s (or month's end once at least %(minimum)s)."), {
                            first: first_charge,
                            subsequent: subsequent_charge,
                            minimum: min_charge
                        }, true)
                ),
                (state.forecast && state.forecast.overage_usd > 0 && $.make('div', { className: 'NB-ai-credits-line' }).text(
                    interpolate(gettext("At your pace, the month comes to about %(cost)s."),
                        { cost: this.format_usd(state.monthly_limit ? Math.min(state.forecast.overage_usd, state.monthly_limit) : state.forecast.overage_usd) }, true))),
                this.make_limit_field(state),
                $.make('div', { className: 'NB-ai-credits-billing-actions' }, [
                    $.make('a', { href: '#', className: 'NB-ai-credits-manage NB-modal-submit-button NB-ai-credits-button-secondary' }, gettext("Update card on Stripe")),
                    $.make('a', { href: '#', className: 'NB-ai-credits-cancel' }, gettext("Turn off usage billing"))
                ]),
                $.make('div', { className: 'NB-ai-credits-limit-help' },
                    interpolate(gettext("Turning this off pauses X feed updates and charges any unbilled balance of at least %(minimum)s."), {
                        minimum: min_charge
                    }, true)),
                $.make('div', { className: 'NB-ai-credits-cancel-status', role: 'status' })
            ]);
        } else {
            // The button leads the section: a reader who arrives from the trainer, Add Site, or the
            // notice came to set it up. A monthly limit typed below it is still saved first.
            $options = $.make('div', { className: 'NB-preference-options' }, [
                $.make('a', { href: '#', className: 'NB-ai-credits-setup NB-modal-submit-button NB-modal-submit-green' }, gettext("Set up usage billing")),
                $.make('div', { className: 'NB-ai-credits-line' },
                    gettext("Follow unlimited X accounts on any plan and keep natural language classifiers running past your plan's credits at 1¢ per 1,000.")),
                $.make('ul', { className: 'NB-ai-credits-terms' }, [
                    $.make('li', gettext("You only pay for credits past your plan's included balance.")),
                    $.make('li', interpolate(gettext("Your first charge runs right away at %(first)s; after that, right away at %(subsequent)s."), {
                        first: first_charge,
                        subsequent: subsequent_charge
                    }, true)),
                    $.make('li', interpolate(gettext("Charged at the end of the month once it reaches %(minimum)s. Smaller amounts wait for a later month."), {
                        minimum: min_charge
                    }, true)),
                    $.make('li', gettext("Set a monthly limit, or turn usage billing off any time."))
                ]),
                (cost_line && $.make('div', { className: 'NB-ai-credits-line NB-ai-credits-forecast-cost' }).text(cost_line)),
                this.make_limit_field(state)
            ]);
        }
        return $.make('div', { className: 'NB-preference NB-ai-credits-billing' }, [
            $options,
            $.make('div', { className: 'NB-preference-label' }, [
                gettext('Usage billing'),
                $.make('div', { className: 'NB-preference-sublabel' }, state.is_usage_billing ?
                    gettext("On") : gettext("Off"))
            ])
        ]);
    },

    make_invoices_preference: function (history) {
        var self = this;
        var invoices = history.invoices || [];
        var $list = $.make('ul', { className: 'NB-account-payments NB-ai-credits-invoices' });
        if (history.upcoming_invoice) {
            $list.append($.make('li', { className: 'NB-account-payment NB-ai-credits-invoice-upcoming' }, [
                $.make('div', { className: 'NB-account-payment-date' }, this.format_day(history.upcoming_invoice.date)),
                $.make('div', { className: 'NB-account-payment-amount' }, this.format_usd(history.upcoming_invoice.amount)),
                $.make('div', { className: 'NB-account-payment-provider' }, gettext("Upcoming"))
            ]));
        }
        _.each(invoices, function (invoice) {
            $list.append($.make('li', { className: 'NB-account-payment' }, [
                $.make('div', { className: 'NB-account-payment-date' }, self.format_day(invoice.date)),
                $.make('div', { className: 'NB-account-payment-amount' }, self.format_usd(invoice.amount)),
                $.make('div', { className: 'NB-account-payment-provider' }, invoice.hosted_invoice_url ?
                    $.make('a', { href: invoice.hosted_invoice_url, target: '_blank', rel: 'noopener' }, gettext("Invoice")) :
                    invoice.status)
            ]));
        });
        if (!invoices.length && !history.upcoming_invoice) {
            $list.append($.make('li', { className: 'NB-account-payment' }, $.make('i', gettext("No usage billing charges yet."))));
        }
        return $.make('div', { className: 'NB-preference NB-ai-credits-history' }, [
            $.make('div', { className: 'NB-preference-options' }, $list),
            $.make('div', { className: 'NB-preference-label' }, gettext('Usage billing charges'))
        ]);
    },

    // Usage billing starts on Stripe Checkout, which comes back to ?next=ai_credits. A limit
    // typed before setting it up is saved first, so the very first month is capped.
    setup_usage_billing: function ($panel) {
        var self = this;
        var submit = function () {
            self.post_to('/profile/setup_usage_billing/');
        };
        var limit = $.trim($('.NB-ai-credits-limit-input', $panel).val() || '');
        if (!limit) return submit();
        NEWSBLUR.assets.save_usage_billing_limit(limit, function (data) {
            if (data.code === -1) {
                $('.NB-ai-credits-limit-status', $panel).addClass('NB-error').text(data.message);
                return;
            }
            submit();
        });
    },

    manage_usage_billing: function () {
        this.post_to('/profile/manage_usage_billing/');
    },

    // Turning usage billing off charges what's past the plan now if it's at least $5,
    // pauses X feed updates, and pauses filters once the plan's credits are used.
    cancel_usage_billing: function ($panel, callback) {
        var self = this;
        $('.NB-ai-credits-cancel-status', $panel).text(gettext('Turning off...'));
        NEWSBLUR.assets.cancel_usage_billing(function (data) {
            if (!data || data.code !== 0) {
                $('.NB-ai-credits-cancel-status', $panel).addClass('NB-error')
                    .text((data && data.message) || gettext("Couldn't turn off usage billing. Please try again."));
                return;
            }
            self.update(data.ai_credits);
            if (callback) callback(data);
        });
    },

    post_to: function (url) {
        var $form = $('<form method="POST"></form>').attr('action', url);
        $form.append($('<input type="hidden" name="csrfmiddlewaretoken">').val($.cookie('csrftoken')));
        $('body').append($form);
        $form.submit();
    },

    save_limit: function ($panel, callback) {
        var self = this;
        var $status = $('.NB-ai-credits-limit-status', $panel).removeClass('NB-error').text(gettext('Saving...'));
        var limit = $.trim($('.NB-ai-credits-limit-input', $panel).val() || '');
        NEWSBLUR.assets.save_usage_billing_limit(limit, function (data) {
            if (data.code === -1) {
                $status.addClass('NB-error').text(data.message);
                return;
            }
            self.update(data.ai_credits);
            $status.text(data.limit ? interpolate(gettext("Saved. Classifiers and X feeds pause at %(limit)s a month."),
                { limit: self.format_usd(data.limit) }, true) : gettext("Saved. No monthly limit."));
            if (callback) callback(data);
        });
    },

    // ===============================
    // = Notice when credits run low =
    // ===============================

    // reader.js: Once the feed list loads, a reader near the end of their credits, or whose
    // filters paused, sees a notice once a month for each, until they close it.
    maybe_show_notice: function () {
        var state = this.state();
        if (!this.is_counted(state) || state.pause_reason === 'plan') return;
        var kind = state.is_paused ? 'paused' : (state.is_warning ? 'warning' : null);
        if (!kind) return;
        var dismissed_key = state.month + ':' + kind;
        if (NEWSBLUR.assets.preference('ai_credits_notice_dismissed') === dismissed_key) return;
        if ($('.NB-modal').length || $('.NB-ai-credits-notice').length) return;
        this.show_notice(state, dismissed_key);
    },

    show_notice: function (state, dismissed_key) {
        var self = this;
        var description = this.describe(state);
        var title = description.title || (state.included ? interpolate(ngettext(
            "You've used %(used)s of your %(included)s credit this month.",
            "You've used %(used)s of your %(included)s credits this month.",
            state.included
        ), { used: this.format_credits(state.used), included: this.format_credits(state.included) }, true) : interpolate(ngettext(
            "You've used %(used)s credit this month.",
            "You've used %(used)s credits this month.",
            Math.round(Number(state.used || 0))
        ), { used: this.format_credits(state.used) }, true));

        var $notice = $.make('div', {
            className: 'NB-ai-credits-notice NB-ai-credits-tone-' + this.tone(state),
            role: 'status'
        }, [
            $.make('div', { className: 'NB-ai-credits-notice-close', role: 'button', 'aria-label': gettext('Close') }, '×'),
            $.make('div', { className: 'NB-ai-credits-notice-title' }).text(title),
            this.make_month_bar(state),
            _.map(description.lines, function (line) {
                return $.make('div', { className: 'NB-ai-credits-line' }).text(line);
            }),
            this.make_upgrade_line(state),
            this.make_action(description)
        ]);

        var close = function () {
            NEWSBLUR.assets.preference('ai_credits_notice_dismissed', dismissed_key);
            $notice.addClass('NB-ai-credits-notice-closing');
            _.delay(function () { $notice.remove(); }, 200);
        };
        $notice.on('click', '.NB-ai-credits-notice-close', close);
        $notice.on('click', '.NB-ai-credits-open-settings', function (e) {
            e.preventDefault();
            close();
            NEWSBLUR.reader.open_account_modal({ tab: 'aicredits' });
        });
        $notice.on('click', '.NB-ai-credits-upgrade-link', function (e) {
            e.preventDefault();
            close();
            NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'archive-credits' });
        });
        $('body').append($notice);
    }
};
