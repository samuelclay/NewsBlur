const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// team_plans.test.js: the upgrade dialog's "For teams" row (media/js/newsblur/common/team_plans.js and
// media/js/newsblur/reader/reader_premium_upgrade.js) on the underscore the reader ships, with gettext's English.
function load() {
    const posted = [];
    const context = {
        NEWSBLUR: { Modal: function () {}, Globals: {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        document: { documentElement: { lang: 'en' } },
        setTimeout: setTimeout,
        $: { redirectPost: (url, data) => posted.push({ url: url, data: data }), trim: value => String(value).trim() },
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_plans.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_premium_upgrade.js'), context);
    return { plans: context.NEWSBLUR.team_plans, Dialog: context.NEWSBLUR.ReaderPremiumUpgrade, posted: posted, context: context };
}

// team_plans.test.js: the rates templates/base.html writes for every signed in account (team_rates, from
// apps/team/client_billing.py offered_rates_canonical), as the contract's example gives them.
const team_rates = {
    version: 1, currency: 'usd',
    team: { base_cents: 4900, teammate_cents: 600, message: 'It\'s $49 a month, plus $6 for each other teammate who reads a story that month.' },
    team_enterprise: { base_cents: 7900, teammate_cents: 900, message: 'It\'s $79 a month, plus $9 for each other teammate who reads a story that month.' },
};
const signed_in = { is_authenticated: true, team_rates: team_rates };

// team_plans.test.js: NEWSBLUR.Globals as templates/base.html writes them for each demo account
// (apps/team/models.py team_plan_fields gives the billing provider and paid through date to the owner only).
const paid_through = new Date(Date.UTC(2026, 11, 27, 10));
const accounts = {
    casey: { ...signed_in, is_premium: true, is_premium_trial: true },
    free: { ...signed_in },
    paypal_pro: { ...signed_in, is_premium: true, is_pro: true, active_provider: 'paypal', premium_renewal: true },
    stripe_archive: { ...signed_in, is_premium: true, is_archive: true, active_provider: 'stripe', premium_renewal: true },
    stripe_owner: { ...signed_in, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'owner', team_billing_provider: 'stripe', team_paid_through: paid_through },
    stripe_enterprise_owner: { ...signed_in, is_premium: true, is_pro: true, team_plan: 'team_enterprise', team_role: 'owner', team_billing_provider: 'stripe', team_paid_through: paid_through },
    switching_owner: { ...signed_in, is_premium: true, is_pro: true, team_plan: 'team_enterprise', team_role: 'owner', team_billing_provider: 'stripe', team_paid_through: paid_through, team_pending_plan: 'team' },
    maya: { ...signed_in, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'owner', team_billing_provider: 'comp' },
    devon: { ...signed_in, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'manager' },
    priya: { ...signed_in, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'member' },
    asked_to_take_over: { ...signed_in, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'member', team_is_pending_owner: true, team_transfer_base_cents: 4900, team_transfer_teammate_cents: 600, team_transfer_seat_limit: 10 },
    asked_to_take_over_comp: { ...signed_in, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'manager', team_is_pending_owner: true, team_transfer_base_cents: 0, team_transfer_teammate_cents: 0, team_transfer_seat_limit: 10 },
};

// team_plans.test.js: what a card's button posts. A switch posts straight away; buying opens the start step, which
// posts once a size is typed, and pressing its button agrees to the rates (team_plans.js start_step).
const NOON = Date.UTC(2026, 11, 15, 12) / 1000;
function posts(plans, plan, view) {
    const card = plans.card(plan, view);
    if (card.action && card.action.kind == 'checkout') return plans.start_step(plan, view, { size: '4' }, NOON).request;
    return plans.action_request(card.action);
}
const checkout = (plan, size, version) => ({
    url: '/profile/switch_stripe_subscription',
    data: { plan: plan, agreed_plan: plan, agreed_rate_version: version || 1, seat_limit: size || 4 },
});

test('each kind of account sees the team cards it can use, and each button posts where the server takes it', () => {
    const { plans } = load();
    const cards = name => {
        const view = plans.viewer(accounts[name]);
        return plain(plans.TEAM_PLANS.map(plan => {
            const card = plans.card(plan, view);
            return [card.kind, card.action && card.action.kind, posts(plans, plan, view)];
        }));
    };
    const stripe = plan => ({ url: '/profile/switch_stripe_subscription', data: { plan: plan } });
    const billing = ['team_dialog', null];

    // Someone on no team starts either plan through Stripe (apps/profile/views.py switch_stripe_subscription), with
    // the size they chose and the rates they agreed to (apps/team/stripe_billing.py team_checkout).
    assert.deepEqual(cards('casey'), [
        ['start', 'checkout', checkout('team')],
        ['start', 'checkout', checkout('team_enterprise')],
    ]);

    // The owner's own plan leads to the Billing tab, and the other plan switches through Stripe, which bills every
    // team, at once either way (apps/team/stripe_billing.py switch_team_plan), posting the plan alone.
    assert.deepEqual(cards('stripe_owner'), [
        ['current'].concat(billing),
        ['switch_up', 'switch', stripe('team_enterprise')],
    ]);
    assert.deepEqual(cards('stripe_enterprise_owner'), [
        ['switch_down', 'switch', stripe('team')],
        ['current'].concat(billing),
    ]);
    // A switch down already scheduled is said, not offered again.
    assert.deepEqual(cards('switching_owner'), [['switch_scheduled'].concat(billing), ['current'].concat(billing)]);
    assert.equal(plans.card('team_enterprise', plans.viewer(accounts.switching_owner)).pending_plan, 'team');
    // A comp can't be changed on the web.
    assert.deepEqual(cards('maya'), [['current'].concat(billing), ['comped'].concat(billing)]);
    // Stripe bills every team the server sells (apps/team/models.py Team.PROVIDER_CHOICES), so a team the page says
    // anything else of is offered no switch, to a team plan or to a plan of the owner's own.
    for (const provider of ['paypal', 'app_store', null]) {
        const view = plans.viewer(Object.assign({}, accounts.stripe_owner, { team_billing_provider: provider }));
        assert.deepEqual(plain(plans.card('team_enterprise', view)), { plan: 'team_enterprise', kind: 'comped', action: { kind: 'team_dialog', tab: 'billing' }, provider: provider, date: paid_through.toISOString() }, String(provider));
        assert.equal(plans.personal_card('pro', view).action, null, String(provider));
    }

    // A manager or member sees their team's plan, managed by the owner, and nothing to buy; the card leads to the
    // team dialog's Members tab, since billing is the owner's alone.
    const members = ['team_dialog', null];
    assert.deepEqual(cards('devon'), [['teammate'].concat(members), ['teammate_other', null, null]]);
    assert.deepEqual(cards('priya'), [['teammate'].concat(members), ['teammate_other', null, null]]);
    assert.equal(plans.card('team', plans.viewer(accounts.priya)).action.tab, 'members');

    // The teammate asked to take the team over accepts by buying its plan at the team's own size, or in the team
    // dialog for a comp (apps/team/stripe_billing.py team_purchase_refusal).
    assert.deepEqual(cards('asked_to_take_over'), [
        ['take_over', 'checkout', checkout('team', 10)],
        ['teammate_other', null, null],
    ]);
    assert.deepEqual(cards('asked_to_take_over_comp')[0], ['take_over_comped', 'team_dialog', null]);
});

test('a team plan is bought through Stripe whoever bills the account\'s own plan, and only a Stripe plan is said to be prorated', () => {
    const { plans } = load();
    const bought = globals => plain(plans.TEAM_PLANS.map(plan => {
        const view = plans.viewer(globals);
        const card = plans.card(plan, view);
        return card.action && card.action.kind == 'checkout' ? posts(plans, plan, view) : null;
    }));
    const paypal = accounts.paypal_pro;

    // Team plans are paid by card through Stripe only (apps/profile/views.py switch_paypal_subscription sells none),
    // so a PayPal payer starts, renews and takes over a team there like everyone else.
    for (const globals of [accounts.casey, accounts.free, accounts.stripe_archive, paypal,
        Object.assign({}, paypal, { team_owned_inactive_plan: 'team' })]) {
        assert.deepEqual(bought(globals), [checkout('team'), checkout('team_enterprise')]);
    }
    assert.deepEqual(bought(Object.assign({}, accounts.asked_to_take_over, { active_provider: 'paypal', premium_renewal: true })),
        [checkout('team', 10), null]);

    // apps/team/renewals.py stop_renewals_made_before credits the unused part of a Stripe plan of the account's own,
    // and lets a PayPal one run to the end of the period paid for.
    assert.equal(plans.card('team', plans.viewer(accounts.stripe_archive)).prorated, true);
    assert.equal(plans.card('team', plans.viewer(paypal)).prorated, false);
});

test('someone on a team sees the personal plans come with it, and only an owner billed on the web can move to a plan of their own', () => {
    const { plans } = load();
    const personal = (name, plan) => {
        const card = plans.personal_card(plan, plans.viewer(accounts[name]));
        return card && [card.kind, plain(plans.action_request(card.action))];
    };

    assert.equal(personal('casey', 'pro'), null);
    assert.deepEqual(personal('priya', 'pro'), ['team_includes', null]);
    assert.deepEqual(personal('devon', 'archive'), ['team_includes', null]);
    assert.deepEqual(personal('maya', 'pro'), ['team_includes', null]);
    assert.deepEqual(personal('stripe_owner', 'pro'), ['owner_switch_down', { url: '/profile/switch_stripe_subscription', data: { plan: 'pro' } }]);
    assert.deepEqual(personal('stripe_enterprise_owner', 'archive'), ['owner_switch_down', { url: '/profile/switch_stripe_subscription', data: { plan: 'archive' } }]);
    // A move to a plan of the owner's own that is already coming is said, not offered again.
    const scheduled = plans.personal_card('pro', plans.viewer(Object.assign({}, accounts.stripe_owner, { team_pending_plan: 'pro' })));
    assert.deepEqual([scheduled.kind, scheduled.action], ['switch_scheduled', null]);
});

test('the callouts to the team plans are for a signed in account on no team, and nobody on a team gets them', () => {
    const { plans } = load();
    const shows = name => plans.shows_callouts(plans.viewer(accounts[name]));

    assert.equal(shows('casey'), true);
    assert.equal(shows('free'), true);
    assert.equal(shows('paypal_pro'), true);
    for (const name of ['maya', 'devon', 'priya', 'stripe_owner', 'asked_to_take_over']) {
        assert.equal(shows(name), false, name);
    }
    assert.equal(plans.shows_callouts(plans.viewer({ is_authenticated: false })), false);
});

test('someone who pays for a plan of their own in a store is told starting a team doesn\'t cancel it, naming that store', () => {
    const { plans } = load();
    const note = globals => plain(plans.own_plan_note(plans.viewer(Object.assign({ is_authenticated: true }, globals))));

    // templates/base.html names the store that bills the account's own plan (apps/team/grants.py own_plan_store),
    // only for an account on no team whose own plan a store bills.
    assert.deepEqual(note({ is_premium: true, own_plan_store: 'app_store' }), { store: 'app_store', renewing: false });
    assert.deepEqual(note({ is_premium: true, own_plan_store: 'play' }), { store: 'play', renewing: false });
    // A gift, a lifetime plan, or a plan Stripe or PayPal bills has no store named, and gets no note.
    assert.equal(note({ is_premium: true, is_archive: true }), null);
    assert.equal(note({ is_premium: true, active_provider: 'google-play' }), null);
    assert.equal(note({ is_premium: true, active_provider: 'stripe', premium_renewal: true }), null);
    assert.equal(note({}), null);
    assert.equal(note(Object.assign({}, accounts.priya, { own_plan_store: 'app_store' })), null);
    // The owner of a team whose plan ended is renewing it, not starting one.
    assert.deepEqual(note({ is_premium: true, own_plan_store: 'play', team_owned_inactive_plan: 'team' }), { store: 'play', renewing: true });
});

test('the owner of a team whose plan ended renews it from the row, on the plan it had or the other one, and nobody else does', () => {
    const { plans } = load();
    const cards = globals => plain(plans.TEAM_PLANS.map(plan => {
        const view = plans.viewer(globals);
        return [plans.card(plan, view).kind, posts(plans, plan, view)];
    }));

    // apps/team/billing.py record_team_payment: buying a team plan brings the lapsed team back on the plan bought.
    const lapsed_owner = { ...signed_in, is_premium: true, is_pro: true, team_owned_inactive_plan: 'team_enterprise' };
    assert.deepEqual(cards(lapsed_owner), [['renew_on', checkout('team')], ['renew', checkout('team_enterprise')]]);
    assert.deepEqual(cards(Object.assign({}, lapsed_owner, { team_owned_inactive_plan: 'team' })),
        [['renew', checkout('team')], ['renew_on', checkout('team_enterprise')]]);
    // Everyone else on no team starts one.
    assert.deepEqual(cards(accounts.casey), [['start', checkout('team')], ['start', checkout('team_enterprise')]]);
});

test('the team cards show the rates the server sells now, and the checkout agrees to that version at any size the buyer chooses', () => {
    const { plans } = load();
    // apps/team/rates.py: newer rates offered, version 2, which every account's page now carries.
    const newer = {
        version: 2, currency: 'usd',
        team: { base_cents: 5500, teammate_cents: 700, message: 'It\'s $55 a month, plus $7 for each other teammate who reads a story that month.' },
        team_enterprise: { base_cents: 8950, teammate_cents: 1125, message: 'It\'s $89.50 a month, plus $11.25 for each other teammate who reads a story that month.' },
    };
    const view = plans.viewer(Object.assign({}, accounts.casey, { team_rates: newer }));

    assert.deepEqual(plain(plans.card_rates('team', view, 'en')), { base: '$55', teammate: '$7' });
    assert.deepEqual(plain(plans.card_rates('team_enterprise', view, 'en')), { base: '$89.50', teammate: '$11.25' });
    // No team plan has a ceiling on its size (PREMIUM_TEAM.md, Decided on 2026-12-02), and the checkout posts the
    // plan agreed to at the version shown (apps/team/stripe_billing.py team_checkout refuses any other).
    assert.deepEqual(plain(plans.start_step('team_enterprise', view, { size: '25' }, NOON).request),
        checkout('team_enterprise', 25, 2));
    // A page with no rates (signed out) shows no price and can't start a checkout.
    const no_rates = plans.viewer({ is_authenticated: false });
    assert.equal(plans.card_rates('team', no_rates, 'en'), null);
    assert.equal(plans.start_step('team', no_rates, { size: '3' }, NOON).ready, false);
});

test('the buy button is on once a whole number of at least 1 is typed, and pressing it agrees to the rates shown at that size, but never in the half hour before a 1st', () => {
    const { plans } = load();
    // templates/base.html team_month_turning: the half hour before 00:00 UTC on January 1.
    const until = Date.UTC(2027, 0, 1) / 1000;
    const turning = { from: until - 1860, until: until, message: 'Every team\'s month turns over at midnight UTC on the 1st, so no team plan can be bought in the half hour before it. Try again after 4:00pm.' };
    const view = plans.viewer(Object.assign({}, accounts.casey, { team_month_turning: turning }));
    const step = (size, now) => plans.start_step('team', view, { size: size }, now || NOON);

    for (const size of ['', '   ', '0', '-2', '2.5', '1e1', 'ten', null, undefined]) {
        const empty = step(size);
        assert.deepEqual([empty.ready, empty.size, empty.request], [false, null, null], String(size));
    }
    assert.equal(step(' 1 ').ready, true);
    // PREMIUM_TEAM.md, Decided on 2026-12-03: pressing the button is the agreement, so a size alone turns it on, and
    // the press posts the plan agreed to, the rate version the line under it showed and the size typed
    // (apps/team/stripe_billing.py team_checkout).
    const typed = step('4');
    assert.deepEqual([typed.ready, plain(typed.request)], [true, checkout('team', 4)]);

    // In the half hour, the button is off and says what the server says, and back on at the time it gives.
    const during = step('4', until - 60);
    assert.deepEqual([during.ready, during.request, during.turning.message], [false, null, turning.message]);
    assert.equal(step('4', until - 1861).ready, true);
    assert.equal(step('4', until).ready, true);
});

test('the most a team can cost in a month is its base plus the teammate rate for everyone else its size has room for', () => {
    const { plans } = load();
    const view = plans.viewer(accounts.casey);
    const most = (plan, size) => plans.start_step(plan, view, { size: size }, NOON).most_cents;

    // apps/team/client_billing.py owner_billing: "At its maximum size of 5 people, the team costs at most $73 a month."
    assert.equal(most('team', '5'), 7300);
    assert.equal(most('team', '1'), 4900);
    assert.equal(most('team_enterprise', '12'), 7900 + 11 * 900);
    assert.equal(most('team', ''), null);
});

test('taking a team over is at what the server says it costs, at the team\'s own size, and only both prices at 0 make it free', () => {
    const { plans } = load();
    // apps/team/client_billing.py transfer_terms: the plan's base and teammate rate sold now, and the size the
    // checkout must confirm.
    const asked = Object.assign({}, accounts.asked_to_take_over, { team_transfer_base_cents: 5500, team_transfer_teammate_cents: 700, team_transfer_seat_limit: 12 });
    const view = plans.viewer(asked);
    const step = plans.start_step('team', view, { size: '3' }, NOON);
    assert.deepEqual([step.size, step.most_cents, step.terms.base_cents, step.terms.teammate_cents], [12, 5500 + 11 * 700, 5500, 700]);
    assert.deepEqual(plain(step.request), checkout('team', 12));

    // A page that names no price for the hand over is not a comp: the buyer goes to the checkout, which the server
    // answers. Only the server's 0 and 0 is.
    for (const missing of [{}, { team_transfer_base_cents: null, team_transfer_teammate_cents: null }, { team_transfer_base_cents: 0, team_transfer_teammate_cents: 700 }]) {
        const globals = Object.assign({}, asked, { team_transfer_base_cents: undefined, team_transfer_teammate_cents: undefined }, missing);
        assert.equal(plans.card('team', plans.viewer(globals)).kind, 'take_over', JSON.stringify(missing));
    }
    assert.equal(plans.card('team', plans.viewer(accounts.asked_to_take_over_comp)).kind, 'take_over_comped');
});

// team_plans.test.js: the dialog's own handling, on an object made from its prototype with the drawing replaced.
// typed is what the start step's size field holds.
function dialog_for(name, extra) {
    const loaded = load();
    loaded.context.NEWSBLUR.Globals = accounts[name];
    const typed = { size: '' };
    const node = fields => Object.assign({
        length: 1, 0: { focus() {} }, first() { return this; }, last() { return this; }, focus() {},
        text() { return this; }, prop() { return this; }, toggleClass() { return this; },
    }, fields);
    const step = {
        find: selector => {
            if (selector == '.NB-premium-team-size-input') return node({ val: () => typed.size });
            return node({ find: () => node({}) });
        },
    };
    const dialog = Object.assign(Object.create(loaded.Dialog.prototype), {
        team_view: loaded.plans.viewer(accounts[name]),
        team_confirm: null,
        team_start: null,
        team_billing: null,
        team_billing_failed: false,
        renders: [],
        redraws: 0,
        render_team_card(plan) { this.renders.push(['card', plan, this.team_confirm, this.team_start && this.team_start.plan]); },
        redraw_team_cards() { this.redraws += 1; },
        resize_modal() {},
        $modal: { find: selector => (selector.includes('NB-premium-team-start-step') ? step : node({ find: () => node({}) })) },
    }, extra);
    return Object.assign(loaded, { dialog: dialog, typed: typed });
}

// team_plans.test.js: an owner's team.billing (GET /team/, apps/team/client_billing.py owner_billing) while newer rates
// are in their notice period: the team pays version 1 this month, version 2 is sold to new teams now and reaches the
// team on January 1, 2028.
const newer_rates = {
    version: 2, currency: 'usd', max_seat_limit: 2147483647,
    team: { base_cents: 5500, teammate_cents: 700, message: 'It\'s $55 a month, plus $7 for each other teammate who reads a story that month.' },
    team_enterprise: { base_cents: 8900, teammate_cents: 1100, message: 'It\'s $89 a month, plus $11 for each other teammate who reads a story that month.' },
};
const billing_in_notice = {
    currency: 'usd', provider: 'stripe', comped: false, month: '2027-12',
    rates: team_rates, offered_rates: newer_rates, base_cents: 4900, teammate_cents: 600,
    next_rates: Object.assign({}, newer_rates, {
        from_month: Date.UTC(2028, 0, 1) / 1000, month: '2028-01', base_cents: 5500, teammate_cents: 700,
        message: 'From January 1, 2028, your team\'s plan costs $55 a month, plus $7 for each other teammate who reads a story that month.',
    }),
};

test('Start a team opens the step before Stripe, whose button posts once a size is typed, agreeing to the rates as it is pressed, and a switch Stripe would make at once is asked about in place first', () => {
    const start = dialog_for('casey');
    const button = { prop() { return this; }, addClass() { return this; }, text() { return this; } };
    start.dialog.take_team_action(start.plans.card('team_enterprise', start.dialog.team_view), button);
    assert.deepEqual(start.posted, []);
    assert.deepEqual(start.dialog.renders, [['card', 'team_enterprise', null, 'team_enterprise']]);
    // Nothing goes to Stripe without a size; with one, the press posts the plan, the rates agreed to and the size.
    start.dialog.send_team_checkout(button);
    assert.deepEqual(start.posted, []);
    start.typed.size = '6';
    start.dialog.send_team_checkout(button);
    assert.deepEqual(plain(start.posted), [checkout('team_enterprise', 6)]);
    // Cancel, or Esc, puts the card back.
    assert.equal(start.dialog.cancel_team_start(), true);
    assert.equal(start.dialog.team_start, null);

    const owner = dialog_for('stripe_owner', { team_billing: billing_in_notice });
    const switch_up = owner.plans.card('team_enterprise', owner.dialog.team_view);
    owner.dialog.take_team_action(switch_up, button);
    assert.deepEqual(owner.posted, []);
    assert.deepEqual(owner.dialog.renders, [['card', 'team_enterprise', 'team_enterprise', null]]);
    // Cancel, or Esc, puts the card back, and nothing was posted.
    assert.equal(owner.dialog.cancel_team_confirm(), true);
    assert.equal(owner.dialog.team_confirm, null);
    assert.equal(owner.dialog.cancel_team_confirm(), false);
    assert.deepEqual(owner.posted, []);
    // Asked, then agreed to.
    owner.dialog.take_team_action(switch_up, button);
    owner.dialog.take_team_action(switch_up, button);
    assert.deepEqual(plain(owner.posted), [{ url: '/profile/switch_stripe_subscription', data: { plan: 'team_enterprise', agreed_rate_version: 1 } }]);

    // A teammate's card opens the team dialog's Members tab instead of posting anything.
    const opened = [];
    const member = dialog_for('priya', { close(callback) { callback(); } });
    member.context.NEWSBLUR.reader = { open_team_modal: options => opened.push(options) };
    member.dialog.take_team_action(member.plans.card('team', member.dialog.team_view), button);
    assert.deepEqual(member.posted, []);
    assert.deepEqual(plain(opened), [{ tab: 'members' }]);
});

test('the owner of a team is shown, asked and switched at the team\'s rates in force this month, told when newer ones start, and everyone else sees the rates sold now', () => {
    const { plans } = load();
    const owner = plans.viewer(Object.assign({}, accounts.stripe_owner, { team_rates: newer_rates }));
    const casey = plans.viewer(Object.assign({}, accounts.casey, { team_rates: newer_rates }));

    // apps/team/stripe_billing.py switch_team_plan charges the new plan at the team's rates in force this month.
    assert.deepEqual(plain(plans.card_rates('team_enterprise', owner, 'en', billing_in_notice)), { base: '$79', teammate: '$9' });
    assert.deepEqual(plain(plans.switch_terms('team_enterprise', billing_in_notice, 'en')), {
        version: 1, base: '$79', teammate: '$9', next: { date: 'January 1, 2028', base: '$89', teammate: '$11' },
    });
    // Until the team's billing is read, the owner's cards show no price and no switch is offered.
    assert.equal(plans.card_rates('team_enterprise', owner, 'en', null), null);
    assert.equal(plans.switch_terms('team_enterprise', null, 'en'), null);
    // With no newer rates told of, nothing is said about them.
    assert.equal(plans.switch_terms('team', Object.assign({}, billing_in_notice, { next_rates: null }), 'en').next, null);
    // Someone on no team is sold the rates sold now.
    assert.deepEqual(plain(plans.card_rates('team_enterprise', casey, 'en', billing_in_notice)), { base: '$89', teammate: '$11' });

    // The dialog asks about the switch only once the team's rates are read (reader_premium_upgrade.js
    // load_team_billing), and then at those rates.
    const answers = [];
    const loaded = dialog_for('stripe_owner', { model: { fetch_team: (success, failure) => answers.push({ success: success, failure: failure }) } });
    const dialog = loaded.dialog;
    const button = { prop() { return this; }, addClass() { return this; }, text() { return this; } };
    const switch_up = plans.card('team_enterprise', dialog.team_view);
    dialog.take_team_action(switch_up, button);
    assert.deepEqual([dialog.renders, loaded.posted], [[], []]);
    dialog.load_team_billing();
    answers[0].success({ code: 1, team: { role: 'owner', billing: billing_in_notice } });
    assert.deepEqual([dialog.team_billing, dialog.redraws], [billing_in_notice, 1]);
    dialog.take_team_action(switch_up, button);
    assert.deepEqual(dialog.renders, [['card', 'team_enterprise', 'team_enterprise', null]]);

    // A read that fails leaves the switch off and says so.
    const failed = dialog_for('stripe_owner', { model: { fetch_team: (success, failure) => failure({}) } });
    failed.dialog.load_team_billing();
    failed.dialog.take_team_action(switch_up, button);
    assert.deepEqual([failed.dialog.team_billing_failed, failed.dialog.renders, failed.posted], [true, [], []]);
});

test('a switch between the team plans posts the version of the rates it showed, and one sent back because the rates changed is read again and asked again', () => {
    const switched = (version) => [{ url: '/profile/switch_stripe_subscription', data: { plan: 'team_enterprise', agreed_rate_version: version } }];
    const button = { prop() { return this; }, addClass() { return this; }, text() { return this; } };

    // The question showed version 1, so the switch posts 1 (apps/team/stripe_billing.py switch_team_plan checks it).
    const answers = [];
    const loaded = dialog_for('stripe_owner', { model: { fetch_team: success => answers.push(success) } });
    const dialog = loaded.dialog;
    const switch_up = loaded.plans.card('team_enterprise', dialog.team_view);
    dialog.load_team_billing();
    answers[0]({ code: 1, team: { role: 'owner', billing: billing_in_notice } });
    dialog.take_team_action(switch_up, button);
    dialog.take_team_action(switch_up, button);
    assert.deepEqual(plain(loaded.posted), switched(1));

    // The month turned before it reached the server, which sent the owner back with "rates_changed"
    // (views/feed_list_view.js opens the upgrade dialog for it). The page that lands carries the server's sentence.
    assert.equal(loaded.plans.refusal_dialog('rates_changed'), 'upgrade');
    assert.equal(loaded.plans.refusal_dialog('card_declined'), 'team');
    const sentence = 'Your team\'s rates changed after this page showed them, so nothing was switched. Look them over again, then confirm the switch.';
    const again = dialog_for('stripe_owner', { model: { fetch_team: success => answers.push(success) } });
    again.dialog.take_team_purchase({ plan: 'teams', team_purchase: 'rates_changed' },
        Object.assign({}, accounts.stripe_owner, { team_purchase_refusal: { reason: 'rates_changed', message: sentence, retry_at: null } }));
    assert.equal(again.dialog.team_notice, sentence);
    // The dialog reads the team again, and version 2 is in force now: the question is open again at its rates, and
    // nothing is switched until the owner confirms.
    again.dialog.load_team_billing();
    const in_force_now = Object.assign({}, billing_in_notice, { rates: newer_rates, next_rates: null });
    answers[1]({ code: 1, team: { role: 'owner', billing: in_force_now } });
    assert.deepEqual([again.dialog.team_confirm, again.posted], ['team_enterprise', []]);
    assert.equal(again.plans.switch_terms('team_enterprise', again.dialog.team_billing, 'en').base, '$89');
    again.dialog.take_team_action(switch_up, button);
    assert.deepEqual(plain(again.posted), switched(2));
});

test('the start step takes a maximum size up to the largest the server takes and no larger, and says why', () => {
    const { plans, dialog } = dialog_for('casey');
    // apps/team/client_billing.py offered_rates_canonical: team_rates.max_seat_limit.
    const view = plans.viewer(Object.assign({}, accounts.casey, { team_rates: newer_rates }));
    const step = size => plans.start_step('team', view, { size: size }, NOON);

    const largest = step('2147483647');
    assert.deepEqual([largest.ready, largest.too_large, largest.request.data.seat_limit], [true, false, 2147483647]);
    for (const size of ['2147483648', '99999999999999999999']) {
        const above = step(size);
        assert.deepEqual([above.ready, above.too_large, above.size, above.request], [false, true, null, null], size);
        assert.equal(dialog.team_most_text(above), 'The largest maximum size a team can have is 2,147,483,647 people.');
    }
    // A page that sends no largest size leaves the top to the server.
    const unbounded = plans.viewer(Object.assign({}, accounts.casey, { team_rates: team_rates }));
    assert.equal(plans.start_step('team', unbounded, { size: '2147483648' }, NOON).ready, true);
});

test('someone PayPal bills buys and changes a plan of their own through PayPal, as before', () => {
    const { dialog, posted, context } = dialog_for('paypal_pro');
    const button = () => ({ hasClass() { return false; }, attr() { return this; }, text() { return this; }, addClass() { return this; } });
    // team_plans.test.js: jquery.newsblur.js targetIs, for a press on the personal card button named.
    context.$.targetIs = (e, options, callback) => {
        if (options.tagSelector == e.pressed) callback(button());
    };
    const press = selector => dialog.handle_mousedown(null, { pressed: selector, preventDefault() {} });

    // Team plans are sold through Stripe alone, but the personal cards' buttons still go to PayPal for an account
    // PayPal bills (apps/profile/views.py switch_paypal_subscription).
    press('.NB-provider-button-archive');
    press('.NB-provider-button-pro');
    press('.NB-provider-button-change');
    assert.deepEqual(plain(posted), [
        { url: '/profile/switch_paypal_subscription', data: { plan: 'archive' } },
        { url: '/profile/switch_paypal_subscription', data: { plan: 'pro' } },
        { url: '/profile/switch_paypal_subscription', data: { plan: 'change_paypal' } },
    ]);
});
