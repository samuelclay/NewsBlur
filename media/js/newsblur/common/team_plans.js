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
    // team_plans.js: the stores that can bill an account's own plan (own_plan_note). A team is billed by Stripe or
    // comped by NewsBlur, nothing else (apps/team/models.py Team.PROVIDER_CHOICES).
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
    //   switch_up, switch_down: the owner of a team Stripe bills moves it to the other plan, at once either way, with
    //     the rest of the month's base prorated at the team's rates in force this month (apps/team/stripe_billing.py
    //     switch_team_plan; switch_terms).
    //   switch_scheduled: a switch to that plan is already waiting for the month's end.
    //   comped: NewsBlur comps the team, so its plan is changed by NewsBlur.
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
        if (provider != 'stripe') {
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
    // say it comes with the team. The owner of a team Stripe bills can move to a plan of their own, which takes over
    // once the month already paid for ends (apps/team/stripe_billing.py switch_team_plan).
    function personal_card(plan, view) {
        if (!view.team_plan) return null;
        var result = { plan: plan, kind: 'team_includes', action: null, team_plan: view.team_plan };
        if (view.team_role != 'owner') return result;
        result.date = view.team_paid_through;
        if (view.team_pending_plan == plan) {
            result.kind = 'switch_scheduled';
            return result;
        }
        if (view.team_billing_provider == 'stripe') {
            result.kind = 'owner_switch_down';
            result.action = { kind: 'switch', provider: 'stripe', plan: plan };
        }
        return result;
    }

    // The URL and parameters a switch posts to (apps/profile/urls.py), or null for an action that opens a dialog or
    // the start step. A switch goes to the Stripe switch, the only provider that bills a team. A switch between the
    // team plans carries rate_version, the version of the rates the owner was shown (switch_terms), which the server
    // checks against the version in force before it changes anything (apps/team/stripe_billing.py switch_team_plan,
    // refused "rates_changed" otherwise); a move to a plan of the owner's own posts the plan alone.
    function action_request(action, rate_version) {
        if (!action || action.kind != 'switch') return null;
        var data = { plan: action.plan };
        if (is_team_plan(action.plan)) data.agreed_rate_version = rate_version;
        return { url: '/profile/switch_stripe_subscription', data: data };
    }

    // The plan the owner of a Stripe billed team can switch the team to (card kind switch_up or switch_down), or null.
    function switch_plan(view) {
        for (var i = 0; i < TEAM_PLANS.length; i++) {
            var kind = card(TEAM_PLANS[i], view).kind;
            if (kind == 'switch_up' || kind == 'switch_down') return TEAM_PLANS[i];
        }
        return null;
    }

    // Why the server sent someone back from buying or switching a team plan, in the server's own words: reason is the
    // page's team_purchase (views/feed_list_view.js), and refusal is NEWSBLUR.Globals.team_purchase_refusal, which the
    // server reads from that same address and fills in only for a reason it gives (templates/base.html,
    // apps/team/client_billing.py purchase_refusal). Null when either is missing.
    function purchase_notice(reason, refusal) {
        if (!reason || !refusal || !refusal.message) return null;
        return refusal.message;
    }

    // Which dialog a refused team purchase opens: a switch refused because the team's rates changed after the owner
    // was shown them goes back to the upgrade dialog, which reads the rates again and asks again
    // (reader_premium_upgrade.js take_team_purchase); every other refusal opens the team dialog.
    function refusal_dialog(reason) {
        return reason == 'rates_changed' ? 'upgrade' : 'team';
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

    // A maximum team size as typed, checked: size is a whole number of people from 1 up to max, owner included, or
    // null. max is the largest the server takes, as it sends it (team_rates.max_seat_limit for the start step,
    // team.max_seat_limit for the size control; apps/team/models.py Team.chosen_seat_limit); a whole number above it
    // is too_large. With no max sent, only the server checks the top.
    function check_size(text, max) {
        var value = String(text === null || text === undefined ? '' : text).replace(/^\s+|\s+$/g, '');
        if (!/^\d+$/.test(value)) return { size: null, too_large: false };
        var size = parseInt(value, 10);
        if (size < 1) return { size: null, too_large: false };
        if (typeof max == 'number' && size > max) return { size: null, too_large: true };
        return { size: size, too_large: false };
    }

    function parse_size(text, max) {
        return check_size(text, max).size;
    }

    // A count of people in the reader's language, with Latin digits as the page writes every number: "2,147,483,647".
    function format_count(count, language) {
        return Number(count).toLocaleString((language || 'en') + '-u-nu-latn');
    }

    // Cents as money in the reader's language, with Latin digits as the page writes every number: "$49", "$4.25".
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

    // The 1st of a team billing month, "2028-01", as "January 1, 2028", on the same UTC calendar (format_month).
    function format_month_start(month, language) {
        var match = /^(\d{4})-(\d{2})$/.exec(month || '');
        if (!match) return '';
        var date = new Date(Date.UTC(parseInt(match[1], 10), parseInt(match[2], 10) - 1, 1));
        return date.toLocaleDateString((language || 'en') + '-u-nu-latn', { month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
    }

    // The half hour before a 1st when no team plan can be bought (templates/base.html team_month_turning, from
    // apps/team/client_billing.py month_turning), when now, in Unix seconds, falls in it: {from, until, message},
    // where message is what the buy button says. Null at any other time.
    function month_turning(turning, now) {
        if (!turning || !(now >= turning.from && now < turning.until)) return null;
        return turning;
    }

    // Whether this account owns a team that is on a team plan now.
    function owns_team(view) {
        return view.team_role == 'owner' && !!view.team_plan;
    }

    // A team card's prices: the base a month and the amount for each other teammate who reads a story that month,
    // formatted, or null when there are none to show. The owner of a team sees the team's own rates in force this
    // month (billing is team.billing from GET /team/, apps/team/client_billing.py owner_billing), which a switch
    // between the team plans is charged at and which can differ from the rates sold now while newer ones are in
    // their notice period. The page doesn't carry them, so the owner's cards show no price until the upgrade dialog
    // has read them (reader_premium_upgrade.js load_team_billing). Everyone else sees the rates sold now (team_rates).
    function card_rates(plan, view, language, billing) {
        var rates = owns_team(view) ? (billing && billing.rates) : view.team_rates;
        if (!rates || !rates[plan]) return null;
        return {
            base: format_money(rates[plan].base_cents, rates.currency, language),
            teammate: format_money(rates[plan].teammate_cents, rates.currency, language)
        };
    }

    // What a switch to plan between the team plans is charged at, for the card that offers it and the question asked
    // before it: the plan's base and teammate rate in force for the team this month (billing.rates), which is what
    // apps/team/stripe_billing.py switch_team_plan charges, their version, which the switch posts (action_request),
    // and, when newer rates the owner was told of start at a later month (billing.next_rates), that month's 1st and
    // the plan's rates from then. Null until the team's billing has been read, so no switch is offered at a price it
    // wouldn't be charged.
    function switch_terms(plan, billing, language) {
        var rates = billing && billing.rates;
        if (!rates || !rates[plan]) return null;
        var money = function (cents) { return format_money(cents, rates.currency, language); };
        var terms = { version: rates.version, base: money(rates[plan].base_cents), teammate: money(rates[plan].teammate_cents), next: null };
        var next = billing.next_rates;
        if (next && next[plan] && next.month) {
            terms.next = {
                date: format_month_start(next.month, language),
                base: money(next[plan].base_cents),
                teammate: money(next[plan].teammate_cents)
            };
        }
        return terms;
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

    // The start step as the buyer has filled it in. input is {size}: the size typed. Returns the size (the team's
    // own, taking one over), whether what was typed is above the largest size the server takes (too_large, with that
    // largest as max), the most a month can cost at the size, the half hour before a 1st when it falls now (Unix
    // seconds), whether the buy button is on, and the checkout it posts. The button is on for a whole number from 1
    // to max, and never in that half hour. Pressing it is the agreement to the rates, which the line under it states
    // (reader_premium_upgrade.js make_team_start), so the checkout carries the plan and rate version agreed to.
    function start_step(plan, view, input, now) {
        input = input || {};
        var terms = start_terms(plan, view);
        var max = view.team_rates ? view.team_rates.max_seat_limit : null;
        var check = terms && terms.take_over ? { size: terms.fixed_size, too_large: false } : check_size(input.size, max);
        var size = check.size;
        var turning = month_turning(view.team_month_turning, now);
        var ready = !!(terms && size && !turning);
        return {
            terms: terms,
            size: size,
            too_large: check.too_large,
            max: max,
            most_cents: terms && size ? most_a_month_cents(terms.base_cents, terms.teammate_cents, size) : null,
            turning: turning,
            ready: ready,
            request: ready ? checkout_request(plan, terms.rate_version, size) : null
        };
    }

    // Whether a switch is asked about in place before it is posted: Stripe, which bills every team, makes it the
    // moment it is posted.
    function switch_needs_confirming(action) {
        return !!action && action.kind == 'switch';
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
        switch_plan: switch_plan,
        purchase_notice: purchase_notice,
        refusal_dialog: refusal_dialog,
        checkout_request: checkout_request,
        switch_needs_confirming: switch_needs_confirming,
        own_plan_note: own_plan_note,
        shows_callouts: shows_callouts,
        take_over_is_free: take_over_is_free,
        transfer_is_free: transfer_is_free,
        most_a_month_cents: most_a_month_cents,
        check_size: check_size,
        parse_size: parse_size,
        format_count: format_count,
        format_money: format_money,
        format_month: format_month,
        format_month_start: format_month_start,
        month_turning: month_turning,
        owns_team: owns_team,
        card_rates: card_rates,
        switch_terms: switch_terms,
        start_terms: start_terms,
        start_step: start_step
    };
});
