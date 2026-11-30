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

// team_plans.test.js: NEWSBLUR.Globals as templates/base.html writes them for each demo account
// (apps/team/models.py team_plan_fields gives the billing provider and paid through date to the owner only).
const paid_through = new Date(Date.UTC(2026, 11, 27, 10));
const accounts = {
    casey: { is_authenticated: true, is_premium: true, is_premium_trial: true },
    free: { is_authenticated: true },
    paypal_pro: { is_authenticated: true, is_premium: true, is_pro: true, active_provider: 'paypal', premium_renewal: true },
    stripe_owner: { is_authenticated: true, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'owner', team_billing_provider: 'stripe', team_paid_through: paid_through },
    paypal_enterprise_owner: { is_authenticated: true, is_premium: true, is_pro: true, team_plan: 'team_enterprise', team_role: 'owner', team_billing_provider: 'paypal', team_paid_through: paid_through },
    switching_owner: { is_authenticated: true, is_premium: true, is_pro: true, team_plan: 'team_enterprise', team_role: 'owner', team_billing_provider: 'stripe', team_paid_through: paid_through, team_pending_plan: 'team' },
    app_store_owner: { is_authenticated: true, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'owner', team_billing_provider: 'app_store', team_paid_through: paid_through },
    maya: { is_authenticated: true, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'owner', team_billing_provider: 'comp' },
    devon: { is_authenticated: true, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'manager' },
    priya: { is_authenticated: true, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'member' },
    asked_to_take_over: { is_authenticated: true, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'member', team_is_pending_owner: true, team_transfer_monthly_price: 79 },
    asked_to_take_over_comp: { is_authenticated: true, is_premium: true, is_pro: true, team_plan: 'team', team_role: 'manager', team_is_pending_owner: true, team_transfer_monthly_price: 0 },
};

test('each kind of account sees the team cards it can use, and each button posts where the server takes it', () => {
    const { plans } = load();
    const cards = name => {
        const view = plans.viewer(accounts[name]);
        return plain(plans.TEAM_PLANS.map(plan => {
            const card = plans.card(plan, view);
            return [card.kind, card.action && card.action.kind, plans.action_request(card.action), card.alternate];
        }));
    };
    const stripe = plan => ({ url: '/profile/switch_stripe_subscription', data: { plan: plan } });
    const paypal = plan => ({ url: '/profile/switch_paypal_subscription', data: { plan: plan } });
    const billing = ['team_dialog', null, null];

    // Someone on no team starts either plan with Stripe and PayPal beside it, or through PayPal when it already
    // bills them (apps/profile/views.py switch_stripe_subscription and switch_paypal_subscription).
    assert.deepEqual(cards('casey'), [
        ['start', 'checkout', stripe('team'), 'paypal'],
        ['start', 'checkout', stripe('team_enterprise'), 'paypal'],
    ]);
    assert.deepEqual(cards('paypal_pro'), [
        ['start', 'checkout', paypal('team'), 'card'],
        ['start', 'checkout', paypal('team_enterprise'), 'card'],
    ]);
    assert.equal(plans.card('team', plans.viewer(accounts.paypal_pro)).prorated, true);

    // The owner's own plan leads to the Billing tab, and the other plan switches with the provider that bills the
    // team: up at once, down at the end of the paid month (apps/team/stripe_billing.py switch_team_subscription).
    assert.deepEqual(cards('stripe_owner'), [
        ['current'].concat(billing),
        ['switch_up', 'switch', stripe('team_enterprise'), null],
    ]);
    assert.deepEqual(cards('paypal_enterprise_owner'), [
        ['switch_down', 'switch', paypal('team'), null],
        ['current'].concat(billing),
    ]);
    // A switch down already scheduled is said, not offered again.
    assert.deepEqual(cards('switching_owner'), [['switch_scheduled'].concat(billing), ['current'].concat(billing)]);
    assert.equal(plans.card('team_enterprise', plans.viewer(accounts.switching_owner)).pending_plan, 'team');
    // A store's team and a comp can't be changed on the web.
    assert.deepEqual(cards('app_store_owner'), [['current'].concat(billing), ['store'].concat(billing)]);
    assert.deepEqual(cards('maya'), [['current'].concat(billing), ['comped'].concat(billing)]);

    // A manager or member sees their team's plan, managed by the owner, and nothing to buy.
    assert.deepEqual(cards('devon'), [['teammate'].concat(billing), ['teammate_other', null, null, null]]);
    assert.deepEqual(cards('priya'), [['teammate'].concat(billing), ['teammate_other', null, null, null]]);

    // The teammate asked to take the team over accepts by buying its plan, or in the team dialog for a comp
    // (apps/team/stripe_billing.py team_purchase_refusal).
    assert.deepEqual(cards('asked_to_take_over'), [
        ['take_over', 'checkout', stripe('team'), 'paypal'],
        ['teammate_other', null, null, null],
    ]);
    assert.equal(plans.card('team', plans.viewer(accounts.asked_to_take_over)).price, 79);
    assert.deepEqual(cards('asked_to_take_over_comp')[0], ['take_over_comped', 'team_dialog', null, null]);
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
    assert.deepEqual(personal('app_store_owner', 'premium'), ['team_includes', null]);
    assert.deepEqual(personal('stripe_owner', 'pro'), ['owner_switch_down', { url: '/profile/switch_stripe_subscription', data: { plan: 'pro' } }]);
    assert.deepEqual(personal('paypal_enterprise_owner', 'archive'), ['owner_switch_down', { url: '/profile/switch_paypal_subscription', data: { plan: 'archive' } }]);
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
        const card = plans.card(plan, plans.viewer(globals));
        return [card.kind, plans.action_request(card.action)];
    }));
    const stripe = plan => ({ url: '/profile/switch_stripe_subscription', data: { plan: plan } });

    // apps/team/billing.py record_team_payment: buying a team plan brings the lapsed team back on the plan bought.
    const lapsed_owner = { is_authenticated: true, is_premium: true, is_pro: true, team_owned_inactive_plan: 'team_enterprise' };
    assert.deepEqual(cards(lapsed_owner), [['renew_on', stripe('team')], ['renew', stripe('team_enterprise')]]);
    assert.deepEqual(cards(Object.assign({}, lapsed_owner, { team_owned_inactive_plan: 'team' })),
        [['renew', stripe('team')], ['renew_on', stripe('team_enterprise')]]);
    // Everyone else on no team starts one.
    assert.deepEqual(cards(accounts.casey), [['start', stripe('team')], ['start', stripe('team_enterprise')]]);
});

test('the request for more seats is checked with the server\'s own limits before it is sent', () => {
    const { plans } = load();
    const problem = fields => plans.contact_problem(Object.assign({ team_name: 'Harbor Dispatch', seats: '25', note: '' }, fields));

    assert.equal(problem({}), null);
    assert.equal(problem({ seats: ' 11 ', note: 'x'.repeat(2000) }), null);
    // apps/team/views.py contact: a one line name of up to 100 characters, more than 10 seats, a note of up to 2000.
    assert.equal(problem({ team_name: '   ' }), 'invalid_name');
    assert.equal(problem({ team_name: 'Harbor\nDispatch' }), 'invalid_name');
    assert.equal(problem({ team_name: 'x'.repeat(101) }), 'invalid_name');
    assert.equal(problem({ seats: '10' }), 'invalid_seats');
    assert.equal(problem({ seats: '' }), 'invalid_seats');
    assert.equal(problem({ seats: '12.5' }), 'invalid_seats');
    assert.equal(problem({ seats: 'twelve' }), 'invalid_seats');
    assert.equal(problem({ note: 'x'.repeat(2001) }), 'note_too_long');

    // Each reason the client gives is one the server gives too, so the message matches a refusal from the server.
    const source = read('apps/team/views.py');
    const body = source.slice(source.indexOf('def contact('), source.indexOf('return {"code": 1, "message": str(MORE_SEATS_SENT)}'));
    const server_reasons = new Set([...body.matchAll(/_failure\("(\w+)"\)/g)].map(match => match[1]));
    for (const reason of ['invalid_name', 'invalid_seats', 'note_too_long']) {
        assert.ok(server_reasons.has(reason), reason);
    }
});

// team_plans.test.js: the dialog's own handling, on an object made from its prototype with the drawing replaced.
function dialog_for(name, extra) {
    const loaded = load();
    const dialog = Object.assign(Object.create(loaded.Dialog.prototype), {
        team_view: loaded.plans.viewer(accounts[name]),
        team_confirm: null,
        contact: { open: true, sent: null, error: null, busy: false, values: {} },
        renders: [],
        render_team_card(plan) { this.renders.push(['card', plan, this.team_confirm]); },
        render_team_contact() { this.renders.push(['contact', this.contact.busy, this.contact.error, this.contact.sent]); },
        resize_modal() {},
        $modal: { find: () => ({ first: () => ({ focus() {} }), last: () => ({ focus() {} }) }) },
    }, extra);
    return Object.assign(loaded, { dialog: dialog });
}

test('Start a team posts its plan, and a switch Stripe would make at once is asked about in place first', () => {
    const start = dialog_for('casey');
    const button = { prop() { return this; }, addClass() { return this; }, text() { return this; } };
    start.dialog.take_team_action(start.plans.card('team_enterprise', start.dialog.team_view), button);
    assert.deepEqual(plain(start.posted), [{ url: '/profile/switch_stripe_subscription', data: { plan: 'team_enterprise' } }]);

    const owner = dialog_for('stripe_owner');
    const switch_up = owner.plans.card('team_enterprise', owner.dialog.team_view);
    owner.dialog.take_team_action(switch_up, button);
    assert.deepEqual(owner.posted, []);
    assert.deepEqual(owner.dialog.renders, [['card', 'team_enterprise', 'team_enterprise']]);
    // Cancel, or Esc, puts the card back, and nothing was posted.
    assert.equal(owner.dialog.cancel_team_confirm(), true);
    assert.equal(owner.dialog.team_confirm, null);
    assert.equal(owner.dialog.cancel_team_confirm(), false);
    assert.deepEqual(owner.posted, []);
    // Asked, then agreed to.
    owner.dialog.take_team_action(switch_up, button);
    owner.dialog.take_team_action(switch_up, button);
    assert.deepEqual(plain(owner.posted), [{ url: '/profile/switch_stripe_subscription', data: { plan: 'team_enterprise' } }]);

    // PayPal shows its own approval page, so its switch goes straight there.
    const paypal_owner = dialog_for('paypal_enterprise_owner');
    paypal_owner.dialog.take_team_action(paypal_owner.plans.card('team', paypal_owner.dialog.team_view), button);
    assert.deepEqual(plain(paypal_owner.posted), [{ url: '/profile/switch_paypal_subscription', data: { plan: 'team' } }]);

    // A teammate's card opens the team dialog's Billing tab instead of posting anything.
    const opened = [];
    const member = dialog_for('priya', { close(callback) { callback(); } });
    member.context.NEWSBLUR.reader = { open_team_modal: options => opened.push(options) };
    member.dialog.take_team_action(member.plans.card('team', member.dialog.team_view), button);
    assert.deepEqual(member.posted, []);
    assert.deepEqual(plain(opened), [{ tab: 'billing' }]);
});

test('the request for more seats says why it can\'t be sent, says when it was sent, and shows the server\'s refusal in place', () => {
    const requests = [];
    const { dialog } = dialog_for('casey', {
        model: { team_action: (action, data, success, error) => requests.push({ action, data, success, error }) },
    });
    dialog.read_contact_values = function () { this.contact.values = this.next_values; };

    // A request the server would refuse is not sent, and the reason is shown where the form is.
    dialog.next_values = { team_name: 'Harbor Dispatch', seats: '8', note: '' };
    dialog.send_team_contact();
    assert.equal(requests.length, 0);
    assert.match(dialog.contact.error, /more than 10 seats/);

    // Sent, then answered: the form says it was sent with the server's words.
    dialog.next_values = { team_name: ' Harbor Dispatch ', seats: '25', note: 'Two newsrooms' };
    dialog.send_team_contact();
    assert.equal(requests.length, 1);
    assert.deepEqual(plain(requests[0].data), { team_name: 'Harbor Dispatch', seats: '25', note: 'Two newsrooms' });
    assert.equal(dialog.contact.busy, true);
    dialog.send_team_contact();
    assert.equal(requests.length, 1, 'a second press while sending sends nothing');
    requests[0].success({ code: 1, message: 'Thanks, your request was sent. You\'ll get a reply by email.' });
    assert.equal(dialog.contact.sent, 'Thanks, your request was sent. You\'ll get a reply by email.');
    assert.equal(dialog.contact.error, null);

    // Refused by the server: its message shows in place and the form is kept to fix and send again.
    dialog.contact = { open: true, sent: null, error: null, busy: false, values: {} };
    dialog.next_values = { team_name: 'Harbor Dispatch', seats: '25', note: '' };
    dialog.send_team_contact();
    requests[1].error({ code: -1, reason: 'note_too_long', message: 'That note is too long. Shorten it and send it again.' });
    assert.equal(dialog.contact.sent, null);
    assert.equal(dialog.contact.busy, false);
    assert.equal(dialog.contact.error, 'That note is too long. Shorten it and send it again.');
    assert.deepEqual(plain(dialog.contact.values), { team_name: 'Harbor Dispatch', seats: '25', note: '' });
});
