// team_plans.js: what the upgrade dialog's "For teams" row (reader/reader_premium_upgrade.js) offers each account on
// the two team plans, Premium Team and Premium Team Enterprise, and who sees the callouts that lead to it. The
// server decides who may buy a team plan (apps/team/stripe_billing.py team_purchase_refusal) and refuses anyone
// else; these rules show each account only the button the server lets it use, read from NEWSBLUR.Globals
// (templates/base.html, apps/team/models.py team_plan_fields), so nothing here costs a request. They are kept free
// of the DOM so node/tests/team_plans.test.js can check them directly.
//
// A team plan is billed by use: a monthly base, and an amount for each other teammate who reads a story that month,
// up to a maximum team size the owner chooses. Every price, rate, rate version and sentence comes from the server
// (apps/team/client_billing.py): team_rates for the rates sold now, the team_transfer_* globals for a hand over, and
// team.billing in the team dialog (reader/reader_team.js). Money is in cents, formatted here for the reader's
// language.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_plans = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_plans.js: lowest first, as TEAM_PLANS in apps/team/stripe_billing.py.
    var TEAM_PLANS = ['team', 'team_enterprise'];
    var WEB_PROVIDERS = ['stripe', 'paypal'];
    var STORES = ['app_store', 'play'];

    function contains(list, value) {
        return list.indexOf(value) != -1;
    }

    function is_team_plan(plan) {
        return contains(TEAM_PLANS, plan);
    }

    // The account as these rules read it, from NEWSBLUR.Globals.
    function viewer(globals) {
        globals = globals || {};
        return {
            authenticated: !!globals.is_authenticated,
            team_plan: globals.team_plan || null,
            team_role: globals.team_role || null,
            team_billing_provider: globals.team_billing_provider || null,
            team_paid_through: globals.team_paid_through || null,
            team_pending_plan: globals.team_pending_plan || null,
            team_is_pending_owner: !!globals.team_is_pending_owner,
            // team_plans.js: what the teammate asked to take a team over pays and the size they confirm, null with no
            // request waiting (apps/team/client_billing.py transfer_terms); the rates sold now, for everyone signed in;
            // and the half hour before a 1st when no team plan can be bought (templates/base.html).
            team_transfer_base_cents: globals.team_transfer_base_cents,
            team_transfer_teammate_cents: globals.team_transfer_teammate_cents,
            team_transfer_seat_limit: globals.team_transfer_seat_limit,
            team_rates: globals.team_rates || null,
            team_month_turning: globals.team_month_turning || null,
            // team_plans.js: the plan of a team this account owns whose plan has ended (apps/team/models.py
            // team_plan_fields team_owned_inactive_plan), and the store that bills the account's own plan
            // (apps/team/grants.py own_plan_store). Each is in the page only when it applies.
            team_owned_inactive_plan: globals.team_owned_inactive_plan || null,
            own_plan_store: globals.own_plan_store || null,
            active_provider: globals.active_provider || null,
            premium_renewal: !!globals.premium_renewal,
            is_premium: !!globals.is_premium,
            is_premium_trial: !!globals.is_premium_trial
        };
    }

    // How a new team plan is bought: through Stripe alone, whoever bills the account's own plan, since team plans are
    // paid by card through Stripe only (apps/profile/views.py switch_stripe_subscription, stripe_checkout;
    // switch_paypal_subscription sells no team plan). A plan of the account's own that PayPal bills is still bought
    // and switched through PayPal on the personal cards. The button opens the start step on the card
    // (reader_premium_upgrade.js make_team_start), and only that step posts the checkout (start_step).
    function buy_action(plan) {
        return { kind: 'checkout', provider: 'stripe', plan: plan };
    }

    // Whether taking a team over costs the new owner nothing: the server says so with both prices 0 (templates/base.html
    // team_transfer_base_cents and team_transfer_teammate_cents, apps/team/client_billing.py transfer_terms). A price
    // missing from the page is not a comp: Accept then goes to the checkout, which the server answers.
    function take_over_is_free(view) {
        return view.team_transfer_base_cents === 0 && view.team_transfer_teammate_cents === 0;
    }

    // The same for the team dialog's team.transfer, which also says it with no rate version to agree to.
    function transfer_is_free(transfer) {
        if (!transfer) return false;
        return transfer.rate_version === null || (transfer.base_cents === 0 && transfer.teammate_cents === 0);
    }

    // What one team card shows this account. Returns {plan, kind, action, ...}: kind names what the card says, and
    // action is what its button does, or null when it has no button.
    //   start: an account on no team starts one, which makes it the team's owner.
    //   renew, renew_on: the owner of a team whose plan has ended buys a team plan again, which brings that team back
    //     with everyone on it (apps/team/billing.py record_team_payment) rather than starting another: renew on the
    //     plan it had, renew_on on the other one, which the team then has.
    //   take_over: the teammate the owner asked to take the team over buys its plan, which is how they accept
    //     (apps/team/billing.py record_team_payment). take_over_comped: a comp is accepted in the team dialog.
    //   current: the owner's own team plan, with a way to the team dialog's Billing tab.
    //   switch_up, switch_down: the owner moves the team to the other plan with the provider that bills it, at once
    //     either way, with the rest of the month's base prorated (apps/team/stripe_billing.py switch_team_plan).
    //   switch_scheduled: a switch to that plan is already waiting for the month's end.
    //   store, comped: the team's plan is changed in the App Store or Google Play, or by NewsBlur for a comp.
    //   teammate: a manager or member's team plan, which the owner manages, with a way to the team dialog's Members
    //     tab, since billing is the owner's alone. teammate_other: the plan they aren't on.
    function card(plan, view) {
        var team_plan = view.team_plan;
        var result = { plan: plan, kind: null, action: null };
        var billing = { kind: 'team_dialog', tab: 'billing' };

        if (!team_plan) {
            result.kind = 'start';
            if (view.team_owned_inactive_plan) {
                result.kind = plan == view.team_owned_inactive_plan ? 'renew' : 'renew_on';
            }
            result.action = buy_action(plan);
            // team_plans.js: a Stripe plan of the account's own ends once the team is paid for, with its unused part
            // credited (apps/team/renewals.py stop_renewals_made_before). A PayPal one runs to the end of the period
            // paid for, so it isn't said to be prorated.
            result.prorated = view.active_provider == 'stripe' && view.premium_renewal;
            return result;
        }

        if (view.team_role != 'owner') {
            if (view.team_is_pending_owner && plan == team_plan) {
                if (take_over_is_free(view)) {
                    result.kind = 'take_over_comped';
                    result.action = { kind: 'team_dialog', tab: 'members' };
                    return result;
                }
                result.kind = 'take_over';
                result.action = buy_action(plan);
                return result;
            }
            if (plan == team_plan) {
                result.kind = 'teammate';
                result.action = { kind: 'team_dialog', tab: 'members' };
            } else {
                result.kind = 'teammate_other';
            }
            return result;
        }

        var provider = view.team_billing_provider;
        result.provider = provider;
        result.date = view.team_paid_through;
        if (plan == team_plan) {
            result.kind = 'current';
            result.action = billing;
            if (view.team_pending_plan && view.team_pending_plan != plan) result.pending_plan = view.team_pending_plan;
            return result;
        }
        if (view.team_pending_plan == plan) {
            result.kind = 'switch_scheduled';
            result.action = billing;
            return result;
        }
        if (contains(STORES, provider)) {
            result.kind = 'store';
            result.action = billing;
            return result;
        }
        if (!contains(WEB_PROVIDERS, provider)) {
            // team_plans.js: a comp, or a team staff set up with no provider, has nothing the web can switch.
            result.kind = 'comped';
            result.action = billing;
            return result;
        }
        result.kind = TEAM_PLANS.indexOf(plan) > TEAM_PLANS.indexOf(team_plan) ? 'switch_up' : 'switch_down';
        result.action = { kind: 'switch', provider: provider, plan: plan };
        return result;
    }

    // What one of the three personal cards (premium, archive, archive_extra, pro) shows someone on a team, or null
    // for an account on no team, which sees them as always. Everyone on a team carries Premium Pro, so the cards
    // say it comes with the team. The owner of a team that Stripe or PayPal bills can move to a plan of their own,
    // which takes over once the month already paid for ends (switch_team_subscription).
    function personal_card(plan, view) {
        if (!view.team_plan) return null;
        var result = { plan: plan, kind: 'team_includes', action: null, team_plan: view.team_plan };
        if (view.team_role != 'owner') return result;
        result.date = view.team_paid_through;
        if (view.team_pending_plan == plan) {
            result.kind = 'switch_scheduled';
            return result;
        }
        if (contains(WEB_PROVIDERS, view.team_billing_provider)) {
            result.kind = 'owner_switch_down';
            result.action = { kind: 'switch', provider: view.team_billing_provider, plan: plan };
        }
        return result;
    }

    // The URL and parameters a switch posts to (apps/profile/urls.py), or null for an action that opens a dialog or
    // the start step. A switch between the team plans, or to a plan of the owner's own, posts the plan alone.
    function action_request(action) {
        if (!action || action.kind != 'switch') return null;
        var path = action.provider == 'paypal' ? '/profile/switch_paypal_subscription' : '/profile/switch_stripe_subscription';
        return { url: path, data: { plan: action.plan } };
    }

    // The checkout that starts a team, brings a lapsed one back or takes one over (apps/profile/views.py
    // switch_stripe_subscription, which goes on to stripe_checkout when no team of the buyer's is billed): the plan,
    // the agreement to its rates at the version the buyer was shown, and the maximum team size they chose
    // (apps/team/stripe_billing.py team_checkout refuses it without each of them).
    function checkout_request(plan, rate_version, size) {
        return {
            url: '/profile/switch_stripe_subscription',
            data: { plan: plan, agreed_plan: plan, agreed_rate_version: rate_version, seat_limit: size }
        };
    }

    // The most a team can cost in a month at a maximum size, owner included: its base, and the teammate rate for
    // everyone else the size has room for (apps/team/client_billing.py owner_billing most_a_month_cents).
    function most_a_month_cents(base_cents, teammate_cents, size) {
        return base_cents + (size - 1) * teammate_cents;
    }

    // A maximum team size as typed: a whole number of people from 1 up, owner included, with no ceiling, or null.
    function parse_size(text) {
        var value = String(text === null || text === undefined ? '' : text).replace(/^\s+|\s+$/g, '');
        if (!/^\d+$/.test(value)) return null;
        var size = parseInt(value, 10);
        return size >= 1 ? size : null;
    }

    // Cents as money in the reader's language, with Latin digits as the page writes every number: "$29", "$4.25".
    function format_money(cents, currency, language) {
        var whole = cents % 100 === 0;
        return (cents / 100).toLocaleString((language || 'en') + '-u-nu-latn', {
            style: 'currency',
            currency: String(currency || 'usd').toUpperCase(),
            minimumFractionDigits: whole ? 0 : 2,
            maximumFractionDigits: whole ? 0 : 2
        });
    }

    // A team billing month, "2027-10", as "October 2027". Team months are calendar months in UTC, so the name is made
    // from the month's own numbers on the UTC calendar, never from a time in the reader's zone, where 00:00 UTC on
    // the 1st is still the month before west of UTC.
    function format_month(month, language) {
        var match = /^(\d{4})-(\d{2})$/.exec(month || '');
        if (!match) return '';
        var date = new Date(Date.UTC(parseInt(match[1], 10), parseInt(match[2], 10) - 1, 1));
        return date.toLocaleDateString((language || 'en') + '-u-nu-latn', { month: 'long', year: 'numeric', timeZone: 'UTC' });
    }

    // The half hour before a 1st when no team plan can be bought (templates/base.html team_month_turning, from
    // apps/team/client_billing.py month_turning), when now, in Unix seconds, falls in it: {from, until, message},
    // where message is what the buy button says. Null at any other time.
    function month_turning(turning, now) {
        if (!turning || !(now >= turning.from && now < turning.until)) return null;
        return turning;
    }

    // A team card's prices, from the rates sold now (team_rates): the base a month and the amount for each other
    // teammate who reads a story that month, formatted, or null when the page has no rates.
    function card_rates(plan, view, language) {
        var rates = view.team_rates;
        if (!rates || !rates[plan]) return null;
        return {
            base: format_money(rates[plan].base_cents, rates.currency, language),
            teammate: format_money(rates[plan].teammate_cents, rates.currency, language)
        };
    }

    // What starting, renewing or taking over a team asks the buyer to agree to before Stripe: the plan's base and
    // teammate rate, and the rate version the checkout posts with them. Taking a team over is at what the server
    // says the new owner pays, and keeps the team's size, which the buyer confirms and can't change
    // (apps/team/client_billing.py transfer_terms; its rate version is the one sold now). Null when the page has no
    // rates.
    function start_terms(plan, view) {
        var rates = view.team_rates;
        if (!rates || !rates[plan]) return null;
        var terms = {
            plan: plan,
            currency: rates.currency,
            base_cents: rates[plan].base_cents,
            teammate_cents: rates[plan].teammate_cents,
            rate_version: rates.version,
            fixed_size: null
        };
        if (card(plan, view).kind == 'take_over') {
            terms.take_over = true;
            if (typeof view.team_transfer_base_cents == 'number') terms.base_cents = view.team_transfer_base_cents;
            if (typeof view.team_transfer_teammate_cents == 'number') terms.teammate_cents = view.team_transfer_teammate_cents;
            terms.fixed_size = view.team_transfer_seat_limit || null;
        }
        return terms;
    }

    // The start step as the buyer has filled it in. input is {size, agreed}: the size typed and whether they agreed
    // to the rates. Returns the size (the team's own, taking one over), the most a month can cost at it, the half hour
    // before a 1st when it falls now (Unix seconds), whether the buy button is on, and the checkout it posts. The
    // button is on for a whole number of at least 1 with the rates agreed to, and never in that half hour.
    function start_step(plan, view, input, now) {
        input = input || {};
        var terms = start_terms(plan, view);
        var size = terms && terms.take_over ? terms.fixed_size : parse_size(input.size);
        var turning = month_turning(view.team_month_turning, now);
        var ready = !!(terms && size && input.agreed && !turning);
        return {
            terms: terms,
            size: size,
            most_cents: terms && size ? most_a_month_cents(terms.base_cents, terms.teammate_cents, size) : null,
            turning: turning,
            ready: ready,
            request: ready ? checkout_request(plan, terms.rate_version, size) : null
        };
    }

    // Whether Stripe makes the switch the moment it is posted, with nothing more to approve. Those are asked about
    // in place first; PayPal shows its own approval page.
    function switch_needs_confirming(action) {
        return !!action && action.kind == 'switch' && action.provider == 'stripe';
    }

    // A note under the row for someone on no team who pays for a plan of their own somewhere the web can't stop.
    // Starting a team stops Stripe and PayPal renewals (apps/team/stripe_billing.py sync_stripe_event), but an App
    // Store or Google Play subscription keeps renewing until it is cancelled in that store, and the account goes
    // back to it if the team ends (PREMIUM_TEAM.md, Decisions). The page names that store, "app_store" or "play",
    // only for an account on no team whose own plan a store bills (own_plan_store). renewing says the account owns a
    // team whose plan has ended, which buying brings back instead of starting one.
    function own_plan_note(view) {
        if (view.team_plan || !contains(STORES, view.own_plan_store)) return null;
        return { store: view.own_plan_store, renewing: !!view.team_owned_inactive_plan };
    }

    // The three callouts that lead to the "For teams" row: in the account dialog, in a folder's menu and in the
    // notifications dialog. Each is for a signed in account on no team. An owner or manager has Move to team in
    // their folder menus instead, and team notification rules aren't offered yet, so nobody on a team gets any.
    function shows_callouts(view) {
        return view.authenticated && !view.team_plan;
    }

    return {
        TEAM_PLANS: TEAM_PLANS,
        is_team_plan: is_team_plan,
        viewer: viewer,
        card: card,
        personal_card: personal_card,
        action_request: action_request,
        checkout_request: checkout_request,
        switch_needs_confirming: switch_needs_confirming,
        own_plan_note: own_plan_note,
        shows_callouts: shows_callouts,
        take_over_is_free: take_over_is_free,
        transfer_is_free: transfer_is_free,
        most_a_month_cents: most_a_month_cents,
        parse_size: parse_size,
        format_money: format_money,
        format_month: format_month,
        month_turning: month_turning,
        card_rates: card_rates,
        start_terms: start_terms,
        start_step: start_step
    };
});
