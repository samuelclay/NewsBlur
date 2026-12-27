// reader_ai_credits.js: Monthly usage credits for natural language classifiers and X feeds
// on the web: the month's figure and budget meter, the strip under the trainer's natural
// language classifier card, the Usage credits tab in the account dialog, the rate card, and
// the notice when credits run low or out.
//
// Every number comes from apps/analyzer/ai_credits.py state(), which arrives in
// templates/base.html NEWSBLUR.Globals.usage_credits and is refreshed by
// /analyzer/ai_classifier_usage (the trainer) and /profile/usage_billing_history (the account
// dialog). A credit is a cent (state.credit_usd), and every price and plan amount shown here
// comes from state.prices and state.plan_credits, so a price change needs no web release.
NEWSBLUR.AICredits = {

    state: function () {
        return NEWSBLUR.Globals.usage_credits;
    },

    update: function (state) {
        if (!state) return;
        NEWSBLUR.Globals.usage_credits = state;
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

    // ==============
    // = Formatting =
    // ==============

    // Credits are whole numbers, grouped: "12,340". Classifiers spend a fraction of a credit a
    // story, so a month can hold less than one, which reads "Less than 1" instead of "0".
    // in_sentence gives the lowercase form for the middle of a sentence.
    format_credits: function (value, in_sentence) {
        var number = Number(value || 0);
        if (number > 0 && number < 1) {
            return in_sentence ? gettext("less than 1") : gettext("Less than 1");
        }
        return Math.round(number).toLocaleString(this.locale());
    },

    // The count that picks a credit amount's plural form: "Less than 1" reads as one credit.
    plural_count: function (value) {
        var number = Number(value || 0);
        if (number > 0 && number < 1) return 1;
        return Math.round(number);
    },

    // "12 credits", "1 credit", "Less than 1 credit".
    credits_text: function (value) {
        return interpolate(ngettext(
            "%(count)s credit",
            "%(count)s credits",
            this.plural_count(value)
        ), { count: this.format_credits(value) }, true);
    },

    format_usd: function (value) {
        return Number(value || 0).toLocaleString(this.locale(), { style: 'currency', currency: 'USD' });
    },

    // Whole dollars without cents: "$1".
    format_whole_usd: function (value) {
        return Number(value || 0).toLocaleString(this.locale(), {
            style: 'currency',
            currency: 'USD',
            minimumFractionDigits: 0,
            maximumFractionDigits: 0
        });
    },

    // What a credit is worth in dollars, from the payload (state.credit_usd, or the prices
    // dict, which /reader/add_url sends alone as usage_credits_prices).
    credit_usd: function (source) {
        if (!source) return 0;
        if (source.credit_usd !== undefined) return Number(source.credit_usd);
        if (source.prices && source.prices.credit_usd !== undefined) return Number(source.prices.credit_usd);
        return 0;
    },

    // Credits as dollars: credits times credit_usd.
    credits_usd: function (credits, source) {
        return Number(credits || 0) * this.credit_usd(source);
    },

    // Credits as a number of cents for "1¢" style prices, to at most two decimals.
    format_cents: function (credits, source) {
        var cents = Math.round(this.credits_usd(credits, source) * 100 * 100) / 100;
        return cents.toLocaleString(this.locale(), { maximumFractionDigits: 2 });
    },

    // What credits cost and buy (apps/analyzer/ai_credits.py prices), from an /reader/add_url
    // denial when it carries them, otherwise from the reader's month.
    prices: function (state, data) {
        if (data && data.usage_credits_prices) return data.usage_credits_prices;
        return (state && state.prices) || null;
    },

    // Each plan's monthly credits (apps/analyzer/ai_credits.py plan_credits), or null for a
    // page without a signed in reader.
    plan_credits: function (state) {
        state = state || this.state();
        return (state && state.plan_credits) || null;
    },

    // The plan whose credits the reader's month includes, by name, for "100 came with Premium
    // Archive". The plan credits in the payload decide it, so it always agrees with included.
    plan_name: function (state) {
        var included = Number(state.included || 0);
        var plans = state.plan_credits || {};
        if (!included) return null;
        // reader_ai_credits.js: on a team the credits are the team's, sized for its people (apps/analyzer/ai_credits.py
        // team_credits), for its owner and for a teammate alike.
        if (this.is_team_x_billing(state)) return gettext("your team's plan");
        if (included === Number(plans.pro)) return gettext('Premium Pro');
        if (included === Number(plans.archive)) return gettext('Premium Archive');
        if (NEWSBLUR.Globals.is_pro) return gettext('Premium Pro');
        if (NEWSBLUR.Globals.is_archive) return gettext('Premium Archive');
        return gettext('Premium');
    },

    x_feeds_info: function (state) {
        var info = (state && state.x_feeds) || {};
        return {
            enabled: !!info.enabled,
            can_use: !!info.can_use,
            pause_reason: info.pause_reason || null,
            used: Number(info.used !== undefined ? info.used : (state && state.x_used) || 0),
            posts: Number(info.posts || 0),
            media_posts: Number(info.media_posts || 0),
            quoted_posts: Number(info.quoted_posts || 0),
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

    // reader_ai_credits.js: whether this account can turn usage billing on/off and edit its monthly limit
    // (apps/profile/models.py credits_payloads can_manage_usage_billing). Falls back to !is_managed_by_team_owner
    // for older payloads that don't include can_manage_usage_billing.
    can_manage_usage_billing: function (state) {
        if (!state) return false;
        if (state.can_manage_usage_billing !== undefined && state.can_manage_usage_billing !== null) {
            return !!state.can_manage_usage_billing;
        }
        return !state.is_managed_by_team_owner;
    },

    // reader_ai_credits.js: what Sort by relevance's AI matching took from the month (apps/analyzer/ai_credits.py
    // _usage_credits relevance_used), 0 included, or null when there is nothing to show for it: an account without
    // Sort by relevance whose matching took nothing this month, or a server that doesn't send the figure. On a team
    // it is the team's, for its owner and every teammate.
    relevance_used: function (state) {
        if (!state || state.relevance_used === null || state.relevance_used === undefined) return null;
        return Number(state.relevance_used);
    },

    // "Dec 1" from "2026-12-01", in the interface language, without a timezone shift.
    format_day: function (iso) {
        var parts = (iso || '').split('-');
        var date = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
        return date.toLocaleDateString(this.locale(), { month: 'short', day: 'numeric' });
    },

    // The meter's color follows the intelligence colors: green while credits last, amber near
    // the end (of the plan's credits, or of the monthly limit with usage billing), red when
    // classifiers are paused.
    tone: function (state) {
        if (state.is_paused) return 'out';
        if (state.is_warning) return 'warn';
        return 'ok';
    },

    resets_text: function (state) {
        return interpolate(gettext("Resets %(date)s"), { date: this.format_day(state.resets_on) }, true);
    },

    // The credits past the plan's that usage billing charges this month, capped at the limit.
    billed_credits: function (state) {
        return Number(state.overage_credits || 0);
    },

    // The month's credits at the reader's pace over the last week, never less than what's used.
    forecast_credits: function (state) {
        var used = Number(state.used || 0);
        if (!state.forecast) return used;
        return Math.max(Number(state.forecast.credits || 0), used);
    },

    // The monthly limit in credits, or null without one.
    limit_credits: function (state) {
        if (!state.is_usage_billing || !state.monthly_limit) return null;
        var credit_usd = this.credit_usd(state);
        if (!credit_usd) return null;
        return Number(state.monthly_limit) / credit_usd;
    },

    // ====================
    // = The month figure =
    // ====================

    // The month's credits as one figure, and the sentence that says who pays for them. In the
    // strip and the notice the figure links to the account dialog's Usage credits tab.
    make_month_figure: function (state, options) {
        options = options || {};
        var used = Number(state.used || 0);
        var included = Number(state.included || 0);
        var $number = $.make('span', { className: 'NB-ai-credits-figure-number' }).text(this.format_credits(used));
        var sentence;
        var nodes = { used: $number };
        // A batch of stories that crosses the plan's line is charged whole, so a paused month
        // can end a little past it. Then the figure is the month's credits, not "11 of 10".
        if (!state.is_usage_billing && included && used <= included) {
            sentence = ngettext(
                "%(used)s of your plan's %(included)s credit used",
                "%(used)s of your plan's %(included)s credits used",
                this.plural_count(included)
            );
            nodes.included = this.format_credits(included);
        } else {
            sentence = ngettext(
                "%(used)s credit this month",
                "%(used)s credits this month",
                this.plural_count(used)
            );
        }
        var $sentence = $.make('span', { className: 'NB-ai-credits-figure-sentence' },
            NEWSBLUR.utils.interpolate_nodes(sentence, nodes));
        var $resets = $.make('span', { className: 'NB-ai-credits-resets' }, [
            document.createTextNode(this.resets_text(state)),
            (options.link && $.make('span', { className: 'NB-ai-credits-chevron', 'aria-hidden': 'true' }, '›'))
        ]);
        var $figure = options.link ?
            $.make('a', { href: '#', className: 'NB-ai-credits-figure NB-ai-credits-open-settings' }, [$sentence, $resets]) :
            $.make('div', { className: 'NB-ai-credits-figure' }, [$sentence, $resets]);
        var explain = this.figure_explain_text(state);
        return $.make('div', { className: 'NB-ai-credits-figure-block' }, [
            $figure,
            (explain && $.make('div', { className: 'NB-ai-credits-figure-explain' }).text(explain))
        ]);
    },

    // Who pays for the month's credits, for a reader with usage billing. Without it the plan's
    // credits are all there is, and the figure already says how many are used.
    figure_explain_text: function (state) {
        if (!state.is_usage_billing) return null;
        var included = Number(state.included || 0);
        var used = Number(state.used || 0);
        var billed = this.billed_credits(state);
        var cents = this.format_cents(1, state);
        var cost = this.format_usd(this.credits_usd(billed, state));
        if (!included) {
            return interpolate(gettext("Billed at %(cents)s¢ each: %(cost)s."), { cents: cents, cost: cost }, true);
        }
        var plan = this.plan_name(state);
        if (billed <= 0 && used <= included) {
            return interpolate(ngettext(
                "All within the %(included)s that come with %(plan)s. Nothing billed so far.",
                "All within the %(included)s that come with %(plan)s. Nothing billed so far.",
                this.plural_count(included)
            ), { included: this.format_credits(included), plan: plan }, true);
        }
        // reader_ai_credits.js: a teammate's credits past the team's are billed to the team's owner, never to them
        // (apps/profile/models.py credits_payloads is_managed_by_team_owner).
        if (state.is_managed_by_team_owner) {
            return interpolate(ngettext(
                "%(included)s came with %(plan)s. The other %(over)s is billed to your team's owner at %(cents)s¢ each: %(cost)s.",
                "%(included)s came with %(plan)s. The other %(over)s are billed to your team's owner at %(cents)s¢ each: %(cost)s.",
                this.plural_count(billed)
            ), {
                included: this.format_credits(included),
                plan: plan,
                over: this.format_credits(billed, true),
                cents: cents,
                cost: cost
            }, true);
        }
        return interpolate(ngettext(
            "%(included)s came with %(plan)s. The other %(over)s is billed at %(cents)s¢ each: %(cost)s.",
            "%(included)s came with %(plan)s. The other %(over)s are billed at %(cents)s¢ each: %(cost)s.",
            this.plural_count(billed)
        ), {
            included: this.format_credits(included),
            plan: plan,
            over: this.format_credits(billed, true),
            cents: cents,
            cost: cost
        }, true);
    },

    // ====================
    // = The budget meter =
    // ====================

    // The month's spending against the reader's own budget, never a quota that fills the moment
    // they follow one X feed. Without usage billing it is the plan's credits alone, where
    // classifiers really do pause (quota). With a monthly limit it is a short quiet stretch for
    // the plan's credits, then the billing stretch scaled to the limit (budget). With usage
    // billing and no limit the billing stretch has no far end, so it fades out and shows where
    // the reader's pace lands (open). Returns null when there's nothing to measure: no plan
    // credits and no usage billing.
    make_meter: function (state, options) {
        options = options || {};
        var self = this;
        var included = Number(state.included || 0);
        var used = Number(state.used || 0);
        var billed = this.billed_credits(state);
        var forecast = this.forecast_credits(state);
        var limit_credits = this.limit_credits(state);
        var mode = !state.is_usage_billing ? 'quota' : (limit_credits !== null ? 'budget' : 'open');
        if (mode === 'quota' && !included) return null;

        var span = 0;
        if (mode === 'budget') span = limit_credits;
        // Room past the pace, so a bar with no limit never looks full.
        if (mode === 'open') span = Math.max(forecast - included, billed, included * 0.5, 20) * 1.35;

        var percent = function (part, whole) {
            if (!whole) return 0;
            return Math.max(0, Math.min(100, part / whole * 100));
        };
        var zones = [];
        // The plan's stretch keeps a visible width however large the limit is.
        var plan_share = 0;
        if (included) plan_share = span ? Math.max(0.08, Math.min(0.5, included / (included + span))) : 1;
        if (included) {
            zones.push($.make('div', {
                className: 'NB-ai-credits-meter-zone NB-ai-credits-meter-zone-plan',
                style: 'flex: ' + plan_share + ' 1 0'
            }, [
                (forecast > used && $.make('div', {
                    className: 'NB-ai-credits-meter-forecast',
                    style: 'width: ' + percent(Math.min(forecast, included), included) + '%'
                })),
                $.make('div', {
                    className: 'NB-ai-credits-meter-fill',
                    style: 'width: ' + percent(Math.min(used, included), included) + '%'
                })
            ]));
        }
        if (span) {
            zones.push($.make('div', {
                className: 'NB-ai-credits-meter-zone NB-ai-credits-meter-zone-billing',
                style: 'flex: ' + (1 - plan_share) + ' 1 0'
            }, [
                (forecast > used && $.make('div', {
                    className: 'NB-ai-credits-meter-forecast',
                    style: 'width: ' + percent(forecast - included, span) + '%'
                })),
                $.make('div', {
                    className: 'NB-ai-credits-meter-fill',
                    style: 'width: ' + percent(billed, span) + '%'
                })
            ]));
        }

        var reset_day = this.format_day(state.resets_on);
        var make_swatch = function (extra_class) {
            return $.make('span', { className: 'NB-ai-credits-swatch' + (extra_class ? ' ' + extra_class : '') });
        };
        var make_bold_usd = function (credits) {
            return $.make('b').text(self.format_usd(self.credits_usd(credits, state)));
        };

        var $plan_caption = null;
        if (included && mode !== 'quota') {
            $plan_caption = $.make('span', { className: 'NB-ai-credits-meter-caption-plan' }, [
                make_swatch('NB-ai-credits-swatch-plan'),
                document.createTextNode(used >= included ?
                    interpolate(ngettext(
                        "Plan: all %(included)s used",
                        "Plan: all %(included)s used",
                        this.plural_count(included)
                    ), { included: this.format_credits(included) }, true) :
                    interpolate(gettext("Plan: %(used)s of %(included)s"), {
                        used: this.format_credits(used, true),
                        included: this.format_credits(included)
                    }, true))
            ]);
        }
        var $budget_caption;
        if (mode === 'quota') {
            var remaining = Math.max(0, included - used);
            $budget_caption = $.make('span', { className: 'NB-ai-credits-meter-caption-budget' }).text(
                state.is_paused || !remaining ?
                    interpolate(gettext("None left until %(date)s"), { date: reset_day }, true) :
                    interpolate(ngettext(
                        "%(count)s left until %(date)s",
                        "%(count)s left until %(date)s",
                        this.plural_count(remaining)
                    ), { count: this.format_credits(remaining), date: reset_day }, true));
        } else if (mode === 'budget') {
            $budget_caption = $.make('span', { className: 'NB-ai-credits-meter-caption-budget' }, [
                make_swatch(),
                NEWSBLUR.utils.interpolate_nodes(gettext("%(billed)s of your %(limit)s monthly limit"), {
                    billed: make_bold_usd(billed),
                    limit: this.format_usd(state.monthly_limit)
                })
            ]);
        } else {
            var by_month_end = Math.max(0, forecast - included);
            $budget_caption = $.make('span', { className: 'NB-ai-credits-meter-caption-budget' }, [
                make_swatch(),
                (by_month_end > billed ?
                    NEWSBLUR.utils.interpolate_nodes(gettext("%(billed)s billed, about %(forecast)s by %(date)s at your pace"), {
                        billed: make_bold_usd(billed),
                        forecast: this.format_usd(this.credits_usd(by_month_end, state)),
                        date: reset_day
                    }) :
                    NEWSBLUR.utils.interpolate_nodes(gettext("%(billed)s billed"), { billed: make_bold_usd(billed) }))
            ]);
        }

        // The captions say in words what the bar draws, so screen readers skip the bar.
        return $.make('div', { className: 'NB-ai-credits-meter-block NB-ai-credits-tone-' + this.tone(state) }, [
            $.make('div', {
                className: 'NB-ai-credits-meter NB-ai-credits-meter-' + mode +
                    (options.compact ? ' NB-ai-credits-meter-compact' : ''),
                'aria-hidden': 'true'
            }, zones),
            $.make('div', { className: 'NB-ai-credits-meter-captions' }, [
                $plan_caption || $.make('span'),
                $budget_caption
            ])
        ]);
    },

    // ==========================
    // = Pauses, warnings, pace =
    // ==========================

    // What usage billing would add this month at the reader's pace, as a sentence, or null.
    forecast_cost_text: function (state) {
        var over = Math.max(0, this.forecast_credits(state) - Number(state.included || 0));
        if (!state.forecast || over <= 0) return null;
        return interpolate(gettext("About %(cost)s this month at your pace."),
            { cost: this.format_usd(this.credits_usd(over, state)) }, true);
    },

    // Where the plan's credits end at the reader's pace, for a reader without usage billing.
    forecast_text: function (state) {
        var forecast = state.forecast;
        if (!forecast) return null;
        if (forecast.runs_out_on && !state.is_paused) {
            return interpolate(gettext("At this pace your credits run out around %(date)s."),
                { date: this.format_day(forecast.runs_out_on) }, true);
        }
        var projected = Math.round(this.forecast_credits(state));
        if (!state.is_paused && projected > Math.round(Number(state.used || 0))) {
            return interpolate(ngettext(
                "At this pace you'll use about %(count)s credit this month.",
                "At this pace you'll use about %(count)s credits this month.",
                projected
            ), { count: this.format_credits(projected) }, true);
        }
        return null;
    },

    // The pause or warning for the reader's state, and its one action, shared by the tab, the
    // trainer strip and the reader notice. action is 'billing' (turn on usage billing), 'limit'
    // (change the monthly limit), or null. In the tab the usage billing section below already
    // says what the month would cost, so the note leaves it out.
    describe: function (state, in_tab) {
        var reset_day = this.format_day(state.resets_on);
        var cents = this.format_cents(1, state);
        var description = { title: null, lines: [], action: null, action_label: null, action_note: null };
        if (state.pause_reason === 'credits') {
            description.title = interpolate(gettext("Your natural language classifiers are paused until %(date)s."),
                { date: reset_day }, true);
            if (state.is_billing_available) {
                description.action = 'billing';
                description.action_label = gettext("Turn on usage billing");
                description.action_note = interpolate(gettext("%(cents)s¢ a credit past your plan's."), { cents: cents }, true);
            }
        } else if (state.pause_reason === 'limit') {
            description.title = interpolate(
                gettext("You reached your %(limit)s monthly limit. Natural language classifiers and X feeds are paused until %(date)s."),
                { limit: this.format_usd(state.monthly_limit), date: reset_day }, true);
            description.action = 'limit';
            description.action_label = gettext("Change limit");
        } else if (state.is_usage_billing) {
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
                description.action_note = interpolate(
                    gettext("Past your plan's credits, classifiers keep running at %(cents)s¢ a credit."),
                    { cents: cents }, true);
                var cost_line = !in_tab && this.forecast_cost_text(state);
                if (cost_line) description.action_note += ' ' + cost_line;
            }
        }
        // reader_ai_credits.js: when this account can't manage usage billing, hide the billing/limit action and
        // say the team's owner manages it instead (apps/profile/models.py can_manage_usage_billing).
        if (!this.can_manage_usage_billing(state) && description.action) {
            description.action = null;
            description.action_note = null;
            description.lines.push(this.team_owner_text());
        }
        return description;
    },

    team_owner_text: function () {
        return gettext("Your team's owner manages usage billing for the team's credits.");
    },

    // In the strip and the notice the action opens the Usage credits tab. In the tab itself it
    // starts usage billing (reader_account.js .NB-ai-credits-setup) or moves to the limit field
    // (.NB-ai-credits-focus-limit).
    make_action: function (description, in_tab) {
        if (!description.action) return null;
        var target_class = 'NB-ai-credits-open-settings';
        if (in_tab) target_class = description.action === 'billing' ? 'NB-ai-credits-setup' : 'NB-ai-credits-focus-limit';
        return $.make('div', { className: 'NB-ai-credits-action' }, [
            $.make('a', {
                href: '#',
                className: target_class + ' NB-modal-submit-button ' +
                    (description.action === 'billing' ? 'NB-modal-submit-green' : 'NB-ai-credits-button-secondary')
            }, description.action_label),
            (description.action_note && $.make('span', { className: 'NB-ai-credits-action-note' }).text(description.action_note))
        ]);
    },

    make_description: function (state, in_tab) {
        var description = this.describe(state, in_tab);
        if (!description.title && !description.lines.length && !description.action) return null;
        return $.make('div', { className: 'NB-ai-credits-description NB-ai-credits-tone-' + this.tone(state) }, [
            (description.title && $.make('div', { className: 'NB-ai-credits-title' }).text(description.title)),
            _.map(description.lines, function (line) {
                return $.make('div', { className: 'NB-ai-credits-line' }).text(line);
            }),
            this.make_action(description, in_tab)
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
                this.plural_count(state.upgrade_credits)
            ), { count: this.format_credits(state.upgrade_credits) }, true))
        ]);
    },

    // ==============================
    // = Trainer strip and X prices =
    // ==============================

    // reader_ai_credits.js: The month's figure, meter, pause and action, compact, shared by the
    // strip under the trainer and the reader notice.
    make_compact_month: function (state) {
        return [
            this.make_month_figure(state, { link: true }),
            this.make_meter(state, { compact: true }),
            this.make_description(state, false),
            this.make_upgrade_line(state)
        ];
    },

    // reader_classifier.js: The credits row at the bottom of the trainer's natural language
    // classifier card, or null when there's nothing to show (a self-hosted server, or a free
    // account, whose card says so instead). The figure opens the account dialog's Usage credits tab.
    make_trainer_strip: function (state) {
        if (!this.is_counted(state) || state.pause_reason === 'plan') return null;
        return $.make('div', { className: 'NB-ai-credits-strip NB-ai-credits-tone-' + this.tone(state) },
            this.make_compact_month(state));
    },

    // reader_ai_credits.js: What X posts cost, as one sentence, from the prices the server sends
    // (shared by the Add Site hint in reader_add_feed.js and make_x_billing_action). is_teammate
    // says they are the team's credits (apps/profile/models.py credits_payloads is_managed_by_team_owner).
    x_prices_text: function (prices, is_teammate) {
        if (!prices) return null;
        return interpolate(
            is_teammate ?
                gettext("X feeds use your team's usage credits: %(post)s¢ a post, %(media)s¢ with photos or video, and %(quoted)s¢ more for a quoted post. Checks that find nothing new are free.") :
                gettext("X feeds use usage credits: %(post)s¢ a post, %(media)s¢ with photos or video, and %(quoted)s¢ more for a quoted post. Checks that find nothing new are free."),
            {
                post: this.format_cents(prices.x_post_credits, prices),
                media: this.format_cents(prices.x_media_post_credits, prices),
                quoted: this.format_cents(prices.x_quoted_post_credits, prices)
            },
            true
        );
    },

    // reader_ai_credits.js: Inline CTA row shown when subscribing to an X feed requires usage
    // billing or hits the monthly limit (shared by reader_add_feed.js, add_site_view.js, and
    // feed_badge_view.js). Prices come from the denial's usage_credits_prices.
    make_x_billing_action: function (data) {
        data = data || {};
        // reader_ai_credits.js: a teammate refused because of the team's usage billing is told so in the message
        // (apps/team/x_feeds.py team_x_message) and has nothing to open: the team's owner manages usage billing.
        // An empty set, so each caller's append draws nothing and the message stands alone.
        if (_.contains(['team_billing_off', 'team_limit'], data.x_billing_reason)) return $();
        var rates = this.x_prices_text(this.prices(this.state(), data));
        var label = data.x_billing_reason === 'limit' ?
            gettext('Change limit in Usage credits') :
            gettext('Open Usage credits');
        return $.make('div', { className: 'NB-add-x-billing-action' }, [
            $.make('a', {
                href: '#',
                className: 'NB-add-open-usage-credits NB-modal-submit-button NB-modal-submit-green'
            }, label),
            (rates && $.make('span', { className: 'NB-add-x-billing-rates' }).text(rates))
        ]);
    },

    // reader_classifier.js: Under each natural language classifier section, what one classifier
    // like it spends on this site in a month (/analyzer/ai_classifier_usage
    // text_usage_credits_per_month and image_usage_credits_per_month).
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

    // Each plan's monthly credits as one sentence, or null without the payload.
    plan_credits_text: function (state) {
        var plans = this.plan_credits(state);
        if (!plans) return null;
        return interpolate(gettext("Premium includes %(premium)s credits a month, Premium Archive %(archive)s and Premium Pro %(pro)s."), {
            premium: this.format_credits(plans.premium),
            archive: this.format_credits(plans.archive),
            pro: this.format_credits(plans.pro)
        }, true);
    },

    // reader_classifier.js: The banner for a free account, whose classifiers save but don't run.
    make_plan_banner: function () {
        var $tier_link = $.make('a', { href: '#', className: 'NB-classifier-premium-link' }, gettext('Premium'));
        var plan_credits_text = this.plan_credits_text(this.state());
        return $.make('div', { className: 'NB-ai-filter-upgrade-banner-inner' }, [
            NEWSBLUR.utils.interpolate_nodes(
                gettext("Natural language classifiers are saved but only run on %(tier_link)s."),
                { tier_link: $tier_link },
                function (text) { return $.make('b').text(text); }
            ),
            (plan_credits_text && document.createTextNode(' ' + plan_credits_text))
        ]);
    },

    // =====================================
    // = Account dialog: Usage credits tab =
    // =====================================

    // X feeds, each X feed, then natural language classifiers, then Sort by relevance's AI matching while there is
    // a figure for it (relevance_used), in credits.
    make_breakdown: function (state) {
        var self = this;
        var x = this.x_feeds_info(state);
        if (!Number(state.used || 0) && !state.is_usage_billing) return null;
        var ai_used = Number(state.ai_used !== undefined ? state.ai_used : Math.max(0, Number(state.used || 0) - x.used));
        // reader_ai_credits.js: classifier_used leaves out what AI matching took, which has a row of its own, so the
        // rows add up to the month (apps/analyzer/ai_credits.py _usage_credits). A server without it sends ai_used,
        // classifiers and matching together, under the classifiers alone.
        var classifier_used = state.classifier_used !== undefined && state.classifier_used !== null ?
            Number(state.classifier_used) : ai_used;
        var relevance_used = this.relevance_used(state);
        var make_row = function (label, value) {
            return $.make('div', { className: 'NB-ai-credits-breakdown-row' }, [
                $.make('span', { className: 'NB-ai-credits-breakdown-label' }).text(label),
                $.make('span', { className: 'NB-ai-credits-breakdown-value' }).text(value)
            ]);
        };
        var rows = [];
        if (x.used || state.is_usage_billing) {
            rows.push(make_row(gettext('X feeds'), this.credits_text(x.used)));
            if (x.feeds.length) {
                rows.push($.make('ul', { className: 'NB-ai-credits-x-feeds' }, _.map(x.feeds, function (feed) {
                    return self.make_x_usage_row(feed.feed_title || '', feed);
                })));
            }
            var $teammates = this.make_x_teammates(state, x);
            if ($teammates) rows.push($teammates);
        }
        rows.push(make_row(gettext('Natural language classifiers'), this.credits_text(classifier_used)));
        if (relevance_used !== null) {
            rows.push(make_row(gettext('Sort by relevance'), this.credits_text(relevance_used)));
        }
        return $.make('div', { className: 'NB-ai-credits-breakdown' }, rows);
    },

    // reader_ai_credits.js: one row of the X feeds group, a site or a teammate's share (make_x_teammates), so both
    // read their credits the same way.
    make_x_usage_row: function (name, usage) {
        return $.make('li', { className: 'NB-ai-credits-x-feed-row' }, [
            $.make('span', { className: 'NB-ai-credits-x-feed-name' }).text(name),
            $.make('span', { className: 'NB-ai-credits-breakdown-value' }).text(this.format_credits(usage.credits))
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

    // A free account without usage billing: classifiers wait for Premium, X feeds for usage billing.
    make_plan_line: function (state) {
        if (state.pause_reason !== 'plan') return null;
        var plan_credits_text = this.plan_credits_text(state);
        return $.make('div', { className: 'NB-ai-credits-line NB-ai-credits-plan-line' }, [
            document.createTextNode(gettext("Natural language classifiers are saved but only run on Premium.") + ' '),
            (plan_credits_text && document.createTextNode(plan_credits_text + ' ')),
            document.createTextNode(gettext("X feeds work on any plan, including Free, once usage billing is turned on.") + ' '),
            $.make('a', { href: '#', className: 'NB-account-premium-modal' }, gettext("Upgrade"))
        ]);
    },

    make_month_preference: function (state) {
        return $.make('div', { className: 'NB-preference NB-ai-credits-month' }, [
            $.make('div', { className: 'NB-preference-options' }, [
                this.make_month_figure(state),
                this.make_meter(state),
                this.make_description(state, true),
                this.make_breakdown(state),
                this.make_upgrade_line(state),
                this.make_plan_line(state)
            ]),
            $.make('div', { className: 'NB-preference-label' }, [
                gettext('This month'),
                // reader_ai_credits.js: Sort by relevance is named while its rows show (relevance_used).
                $.make('div', { className: 'NB-preference-sublabel' },
                    this.relevance_used(state) !== null ?
                        gettext("Natural language classifiers, X feeds and Sort by relevance spend the same credits.") :
                        gettext("Natural language classifiers and X feeds spend the same credits."))
            ])
        ]);
    },

    // The rate card: what a credit is worth, then what each thing costs, from state.prices.
    make_rates_preference: function (state) {
        var self = this;
        var prices = this.prices(state);
        if (!prices) return null;
        var x = this.x_feeds_info(state);
        var items = [];
        if (x.enabled) {
            items.push({ label: gettext('X post'), value: this.credits_text(prices.x_post_credits) });
            items.push({ label: gettext('X post with photos or video'), value: this.credits_text(prices.x_media_post_credits) });
            items.push({
                label: gettext('Quoted post'),
                value: interpolate(ngettext(
                    "%(count)s more credit",
                    "%(count)s more credits",
                    this.plural_count(prices.x_quoted_post_credits)
                ), { count: this.format_credits(prices.x_quoted_post_credits) }, true)
            });
        }
        var stories_per_credit = function (count) {
            return interpolate(ngettext(
                "1 credit per %(count)s story",
                "1 credit per %(count)s stories",
                Number(count)
            ), { count: Number(count).toLocaleString(self.locale()) }, true);
        };
        items.push({ label: gettext('Text classifier'), value: stories_per_credit(prices.text_classifier_stories_per_credit) });
        items.push({ label: gettext('Image classifier'), value: stories_per_credit(prices.image_classifier_stories_per_credit) });
        // reader_ai_credits.js: Sort by relevance's AI matching spends a flat price a story too, shown with its help
        // line while the month has a figure for it (relevance_used) and the server sends the price.
        var shows_relevance = this.relevance_used(state) !== null && !!prices.relevance_stories_per_credit;
        if (shows_relevance) {
            items.push({ label: gettext('Sort by relevance'), value: stories_per_credit(prices.relevance_stories_per_credit) });
        }

        var credit_usd = this.credit_usd(prices);
        var credits_per_dollar = credit_usd ? Math.round(1 / credit_usd) : 0;
        return $.make('div', { className: 'NB-preference NB-ai-credits-rates' }, [
            $.make('div', { className: 'NB-preference-options' }, [
                (credits_per_dollar && $.make('div', { className: 'NB-ai-credits-rate-equals' }).text(
                    interpolate(gettext("1 credit = %(cents)s¢, so %(credits)s credits = %(dollar)s."), {
                        cents: this.format_cents(1, prices),
                        credits: credits_per_dollar.toLocaleString(this.locale()),
                        dollar: this.format_whole_usd(1)
                    }, true))),
                $.make('div', { className: 'NB-ai-credits-rates-list' }, _.map(items, function (item) {
                    return $.make('div', { className: 'NB-ai-credits-rate-row' }, [
                        $.make('span', { className: 'NB-ai-credits-rate-label' }).text(item.label),
                        $.make('span', { className: 'NB-ai-credits-rate-value' }).text(item.value)
                    ]);
                })),
                // reader_ai_credits.js: on a team the team is charged once for a feed's posts, however many
                // teammates follow it (utils/twitter_fetcher.py charge_x_feed_subscribers).
                (x.enabled && $.make('div', { className: 'NB-ai-credits-limit-help' },
                    gettext("X feeds need usage billing on any plan. Checking an account that has nothing new is free, and replies and retweets are left out.") +
                    (this.is_team_x_billing(state) ?
                        ' ' + gettext("Your team pays once for each X feed's posts, however many teammates follow it.") :
                        ''))),
                (shows_relevance && $.make('div', { className: 'NB-ai-credits-limit-help NB-ai-credits-relevance-help' },
                    this.relevance_help_text(state, prices)))
            ]),
            $.make('div', { className: 'NB-preference-label' }, [
                gettext('What credits cost'),
                $.make('div', { className: 'NB-preference-sublabel' },
                    gettext("Your plan's credits are used first."))
            ])
        ]);
    },

    // reader_ai_credits.js: the line under the rate card that says Sort by relevance's AI matching spends only the
    // credits the plan includes and is never billed (apps/analyzer/ai_credits.py INCLUDED_ONLY_FEATURES), and the
    // share of them used at which it pauses for the month (prices.relevance_included_percent), which is left out when
    // the server doesn't send it. On a team they are the team's plan's credits (is_team_x_billing).
    relevance_help_text: function (state, prices) {
        var team = this.is_team_x_billing(state);
        var percent = prices.relevance_included_percent;
        if (percent === undefined || percent === null) {
            return team ?
                gettext("Sort by relevance uses only the credits your team's plan includes and is never billed.") :
                gettext("Sort by relevance uses only the credits your plan includes and is never billed.");
        }
        return interpolate(team ?
            gettext("Sort by relevance uses only the credits your team's plan includes and is never billed. It pauses for the month once %(percent)s of them are used.") :
            gettext("Sort by relevance uses only the credits your plan includes and is never billed. It pauses for the month once %(percent)s of them are used."),
            { percent: (Number(percent) / 100).toLocaleString(this.locale(), { style: 'percent', maximumFractionDigits: 0 }) },
            true);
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
        var $month = this.make_month_preference(state);
        var $rates = this.make_rates_preference(state);
        var $billing = state.is_billing_available && this.make_billing_preference(state, history);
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

    // When the card is charged: right away once what's waiting reaches the next immediate
    // charge (apps/analyzer/ai_credits.py picks the first or the later amount), or at the end
    // of a month that reaches the minimum.
    charge_cadence_text: function (state) {
        return interpolate(gettext("Your card is charged when the total reaches %(immediate)s, or at the end of a month that reaches %(minimum)s. Smaller amounts wait."), {
            immediate: this.format_usd(state.immediate_charge_usd),
            minimum: this.format_usd(state.minimum_charge_usd)
        }, true);
    },

    // The most recent paid usage billing charge this month, from usage_billing_history.
    month_charge: function (state, history) {
        var month = state.month || '';
        return _.find(history.invoices || [], function (invoice) {
            return invoice.status === 'paid' && month && (invoice.date || '').indexOf(month) === 0;
        }) || null;
    },

    make_billing_preference: function (state, history) {
        var cents = this.format_cents(1, state);
        var $options;
        if (!this.can_manage_usage_billing(state)) {
            $options = $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-ai-credits-line' }).text(this.team_owner_text())
            ]);
        } else if (state.is_usage_billing) {
            var included = Number(state.included || 0);
            var charge = this.month_charge(state, history || {});
            var waiting = Number(state.unbilled_credits || 0);
            var limit_credits = this.limit_credits(state);
            var forecast_over = Math.max(0, this.forecast_credits(state) - included);
            var pace_over = limit_credits !== null ? Math.min(forecast_over, limit_credits) : 0;
            $options = $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-ai-credits-line' }).text(included ?
                    interpolate(ngettext(
                        "Usage billing is on. Credits past your plan's %(included)s are billed at %(cents)s¢ each.",
                        "Usage billing is on. Credits past your plan's %(included)s are billed at %(cents)s¢ each.",
                        this.plural_count(included)
                    ), { included: this.format_credits(included), cents: cents }, true) :
                    interpolate(gettext("Usage billing is on. Credits are billed at %(cents)s¢ each."), { cents: cents }, true)),
                (charge && $.make('div', { className: 'NB-ai-credits-line' }).text(
                    interpolate(gettext("%(amount)s was charged to your card on %(date)s."), {
                        amount: this.format_usd(charge.amount_paid || charge.amount),
                        date: this.format_day(charge.date)
                    }, true))),
                (waiting > 0 ?
                    $.make('div', { className: 'NB-ai-credits-line' }).text(
                        interpolate(gettext("%(waiting)s is waiting to be charged: right away once it reaches %(immediate)s, or at the start of next month if it's at least %(minimum)s."), {
                            waiting: this.format_usd(this.credits_usd(waiting, state)),
                            immediate: this.format_usd(state.immediate_charge_usd),
                            minimum: this.format_usd(state.minimum_charge_usd)
                        }, true)) :
                    $.make('div', { className: 'NB-ai-credits-line NB-ai-credits-cadence' }).text(this.charge_cadence_text(state))),
                // With a limit the meter ends at the limit, so the pace gets its own line here.
                (pace_over > this.billed_credits(state) && $.make('div', { className: 'NB-ai-credits-line NB-ai-credits-cadence' }).text(
                    interpolate(gettext("At your pace, the month comes to about %(cost)s."),
                        { cost: this.format_usd(this.credits_usd(pace_over, state)) }, true))),
                this.make_limit_field(state),
                $.make('div', { className: 'NB-ai-credits-billing-actions' }, [
                    $.make('a', { href: '#', className: 'NB-ai-credits-manage NB-modal-submit-button NB-ai-credits-button-secondary' }, gettext("Update card on Stripe")),
                    $.make('a', { href: '#', className: 'NB-ai-credits-cancel' }, gettext("Turn off usage billing"))
                ]),
                $.make('div', { className: 'NB-ai-credits-limit-help' },
                    interpolate(gettext("Turning this off pauses X feed updates and charges any unbilled balance of at least %(minimum)s."), {
                        minimum: this.format_usd(state.minimum_charge_usd)
                    }, true)),
                $.make('div', { className: 'NB-ai-credits-cancel-status', role: 'status' })
            ]);
        } else {
            // The button leads the section: a reader who arrives from the trainer, Add Site, or the
            // notice came to set it up. A monthly limit typed below it is still saved first.
            var cost_line = this.forecast_cost_text(state);
            $options = $.make('div', { className: 'NB-preference-options' }, [
                $.make('a', { href: '#', className: 'NB-ai-credits-setup NB-modal-submit-button NB-modal-submit-green' }, gettext("Set up usage billing")),
                $.make('div', { className: 'NB-ai-credits-line' }).text(interpolate(
                    gettext("Follow X accounts on any plan, and keep natural language classifiers running past your plan's credits, at %(cents)s¢ a credit."),
                    { cents: cents }, true)),
                $.make('ul', { className: 'NB-ai-credits-terms' }, [
                    $.make('li', gettext("You only pay for credits past the ones that come with your plan.")),
                    $.make('li').text(this.charge_cadence_text(state)),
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

    // reader_account.js: "Change limit" in the tab's pause or warning moves to the limit field.
    focus_limit: function ($panel) {
        var $input = $('.NB-ai-credits-limit-input', $panel);
        if (!$input.length) return;
        $input[0].scrollIntoView({ block: 'center', behavior: 'smooth' });
        $input.focus().select();
    },

    // Turning usage billing off charges what's past the plan now if it's at least the minimum,
    // pauses X feed updates, and pauses classifiers once the plan's credits are used.
    cancel_usage_billing: function ($panel, callback) {
        var self = this;
        $('.NB-ai-credits-cancel-status', $panel).text(gettext('Turning off...'));
        NEWSBLUR.assets.cancel_usage_billing(function (data) {
            if (!data || data.code !== 0) {
                $('.NB-ai-credits-cancel-status', $panel).addClass('NB-error')
                    .text((data && data.message) || gettext("Couldn't turn off usage billing. Please try again."));
                return;
            }
            self.update(data.usage_credits);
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
            self.update(data.usage_credits);
            $status.text(data.limit ? interpolate(gettext("Saved. Classifiers and X feeds pause at %(limit)s a month."),
                { limit: self.format_usd(data.limit) }, true) : gettext("Saved. No monthly limit."));
            if (callback) callback(data);
        });
    },

    // ===============================
    // = Notice when credits run low =
    // ===============================

    // reader.js: Once the feed list loads, a reader near the end of their credits, or whose
    // classifiers paused, sees a notice once a month for each, until they close it.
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
        var $notice = $.make('div', {
            className: 'NB-ai-credits-notice NB-ai-credits-tone-' + this.tone(state),
            role: 'status'
        }, [
            $.make('div', { className: 'NB-ai-credits-notice-close', role: 'button', 'aria-label': gettext('Close') }, '×'),
            this.make_compact_month(state)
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
