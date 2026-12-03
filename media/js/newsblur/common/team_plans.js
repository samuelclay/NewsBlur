// team_plans.js: what the upgrade dialog's "For teams" row (reader/reader_premium_upgrade.js) offers each account on
// the two team plans, Premium Team and Premium Team Enterprise, and who sees the callouts that lead to it. The
// server decides who may buy a team plan (apps/team/stripe_billing.py team_purchase_refusal) and refuses anyone
// else; these rules show each account only the button the server lets it use, read from NEWSBLUR.Globals
// (templates/base.html, apps/team/models.py team_plan_fields), so nothing here costs a request. They are kept free
// of the DOM so node/tests/team_plans.test.js can check them directly.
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
            team_transfer_monthly_price: globals.team_transfer_monthly_price,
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
    // and switched through PayPal on the personal cards.
    function buy_action(plan) {
        return { kind: 'checkout', provider: 'stripe', plan: plan };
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
    //   switch_up, switch_down: the owner moves the team to the other plan with the provider that bills it. Up
    //     takes effect at once with proration; down waits for the end of the month already paid for
    //     (apps/team/stripe_billing.py switch_team_subscription, apps/team/paypal_billing.py).
    //   switch_scheduled: that switch down is already coming.
    //   store, comped: the team's plan is changed in the App Store or Google Play, or by NewsBlur for a comp.
    //   teammate: a manager or member's team plan, which the owner manages. teammate_other: the plan they aren't on.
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
                if (!view.team_transfer_monthly_price) {
                    result.kind = 'take_over_comped';
                    result.action = { kind: 'team_dialog', tab: 'members' };
                    return result;
                }
                result.kind = 'take_over';
                result.action = buy_action(plan);
                result.price = view.team_transfer_monthly_price;
                return result;
            }
            if (plan == team_plan) {
                result.kind = 'teammate';
                result.action = billing;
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

    // The URL and parameters an action posts to (apps/profile/urls.py), or null for one that opens a dialog.
    function action_request(action) {
        if (!action || (action.kind != 'checkout' && action.kind != 'switch')) return null;
        var path = action.provider == 'paypal' ? '/profile/switch_paypal_subscription' : '/profile/switch_stripe_subscription';
        return { url: path, data: { plan: action.plan } };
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
        switch_needs_confirming: switch_needs_confirming,
        own_plan_note: own_plan_note,
        shows_callouts: shows_callouts
    };
});
