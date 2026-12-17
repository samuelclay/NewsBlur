const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_billing_invoices.test.js: pure rules (media/js/newsblur/common/team_billing_invoices.js) and DOM/integration
// checks for Step 24 More billing (Section 18) across assetmodel.js and reader_team.js: Invoice details & payment
// method (Card vs Invoice/PO, Net 15/30/45/60, Stripe sync), Tax IDs on invoices (dynamic placeholders, validation,
// add/remove), Purchase Orders (rate-driven live estimation, create, printable/Stripe links, void unpaid only),
// printable Team Receipts, flat-team visibility across Owner/Member and Team/Enterprise, lapsed-team read-only mode,
// and the 5 Step 24 activity log sentences.
process.env.TZ = 'America/Los_Angeles';

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));
const gettext = text => text;
const ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
const interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

const MEMBERS = [
    { user_id: 23, username: 'maya', role: 'owner' },
    { user_id: 25, username: 'priya', role: 'member' },
    { user_id: 26, username: 'jordan', role: 'member' },
];

const TAX_ID_TYPES = [
    { type: 'eu_vat', label: 'EU VAT', placeholder: 'DE123456789' },
    { type: 'gb_vat', label: 'UK VAT', placeholder: 'GB123456789' },
    { type: 'us_ein', label: 'US EIN', placeholder: '12-3456789' },
    { type: 'au_abn', label: 'Australia ABN', placeholder: '12345678912' },
    { type: 'other', label: 'Other Tax ID', placeholder: 'Tax registration number' },
];

const SAMPLE_PROFILE = {
    company_name: 'Harbor Dispatch LLC',
    billing_email: 'ap@harbordispatch.com',
    billing_address: '100 Pier Ave\nPortland, ME 04101',
    po_number: 'PO-2026-4410',
    billing_method: 'invoice',
    net_days: 30,
    notes: 'Reference Cost Center 77',
    can_edit: true,
    has_stripe_subscription: true,
    net_days_choices: [15, 30, 45, 60],
    billing_months_choices: [1, 3, 6, 12],
};

const SAMPLE_TAX_IDS = [
    {
        id: 101,
        tax_type: 'eu_vat',
        label: 'EU VAT',
        value: 'DE123456789',
        verification_status: 'verified',
        stripe_synced: true,
        created_at: 1765123200,
    },
    {
        id: 102,
        tax_type: 'us_ein',
        label: 'US EIN',
        value: '12-3456789',
        verification_status: 'pending',
        stripe_synced: false,
        created_at: 1765126800,
    },
];

const SAMPLE_POS = [
    {
        id: 301,
        invoice_number: 'NB-PO-7-0001',
        po_number: 'PO-2026-4410',
        status: 'issued',
        amount_cents: 87600,
        currency: 'usd',
        seat_count: 5,
        billing_months: 12,
        net_days: 30,
        due_date: '2027-01-16',
        period_start: '2026-12-17',
        period_end: '2027-12-12',
        company_name: 'Harbor Dispatch LLC',
        billing_email: 'ap@harbordispatch.com',
        billing_address: '100 Pier Ave\nPortland, ME 04101',
        tax_ids: [{ tax_type: 'eu_vat', label: 'EU VAT', value: 'DE123456789' }],
        notes: 'Annual procurement',
        stripe_invoice_id: 'in_po_301',
        stripe_hosted_url: 'https://invoice.stripe.com/i/po_301',
        printable_url: '/team/billing/po/301/invoice?team_id=7',
        created_by: 'priya',
        created_at: 1765929600,
        paid_at: null,
    },
    {
        id: 302,
        invoice_number: 'NB-PO-7-0002',
        po_number: 'PO-2026-1100',
        status: 'paid',
        amount_cents: 43800,
        currency: 'usd',
        seat_count: 5,
        billing_months: 6,
        net_days: 30,
        due_date: '2026-07-15',
        period_start: '2026-06-15',
        period_end: '2026-12-12',
        company_name: 'Harbor Dispatch LLC',
        billing_email: 'ap@harbordispatch.com',
        billing_address: '',
        tax_ids: [],
        notes: '',
        stripe_invoice_id: 'in_po_302',
        stripe_hosted_url: 'https://invoice.stripe.com/i/po_302',
        printable_url: '/team/billing/po/302/invoice?team_id=7',
        created_by: 'maya',
        created_at: 1750000000,
        paid_at: 1750500000,
    },
    {
        id: 303,
        invoice_number: 'NB-PO-7-0003',
        po_number: '',
        status: 'void',
        amount_cents: 21900,
        currency: 'usd',
        seat_count: 5,
        billing_months: 3,
        net_days: 45,
        due_date: '2026-05-01',
        period_start: '2026-03-17',
        period_end: '2026-06-15',
        company_name: 'Harbor Dispatch LLC',
        billing_email: 'ap@harbordispatch.com',
        billing_address: '',
        tax_ids: [],
        notes: '',
        stripe_invoice_id: 'in_po_303',
        stripe_hosted_url: 'https://invoice.stripe.com/i/po_303',
        printable_url: '/team/billing/po/303/invoice?team_id=7',
        created_by: 'priya',
        created_at: 1742000000,
        paid_at: null,
    },
];

const SAMPLE_RECEIPTS = [
    {
        payment_id: 9001,
        invoice_number: 'NB-00009001',
        date: 1765123200,
        charged_cents: 6100,
        refunded: false,
        printable_url: '/profile/invoice/9001/',
    },
    {
        payment_id: 9002,
        invoice_number: 'NB-00009002',
        date: 1762531200,
        charged_cents: 4900,
        refunded: true,
        printable_url: '/profile/invoice/9002/',
    },
];

const SAMPLE_RATES = {
    plan: 'team',
    base_cents: 4900,
    teammate_cents: 600,
    currency: 'usd',
    active_seats: 3,
    seat_limit: 5,
};

function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [], own: '', length: 1 };
    node[0] = node;
    node.text = value => {
        if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
        node.own = String(value);
        return node;
    };
    node.html = value => {
        if (value === undefined) return node.text();
        node.own = String(value);
        return node;
    };
    node.attr = (name, value) => {
        if (typeof name == 'object') Object.assign(node.attrs, name);
        else if (value === undefined) return node.attrs[name];
        else node.attrs[name] = value;
        return node;
    };
    node.prop = (name, value) => {
        if (value === undefined) return node.attrs[name];
        node.attrs[name] = value;
        return node;
    };
    node.addClass = name => {
        node.attrs.className = ((node.attrs.className || '') + ' ' + name).trim();
        return node;
    };
    node.toggleClass = (name, on) => {
        node.attrs.className = node.classes().filter(each => each && each != name).concat(on ? [name] : []).join(' ');
        return node;
    };
    node.empty = () => { node.kids = []; node.own = ''; return node; };
    node.append = value => { take(value); return node; };
    node.classes = () => String(node.attrs.className || '').split(/\s+/).filter(Boolean);
    node.find = class_name => node.kids.filter(kid => kid && typeof kid != 'string').flatMap(kid =>
        (kid.classes().includes(class_name) ? [kid] : []).concat(kid.find(class_name)));
    node.find_tag = target_tag => node.kids.filter(kid => kid && typeof kid != 'string').flatMap(kid =>
        (kid.tag === target_tag ? [kid] : []).concat(kid.find_tag(target_tag)));
    const add = items => [].concat(items).flat(Infinity).forEach(item => { if (item || item === 0) node.kids.push(item); });
    const take = value => {
        if (typeof value == 'string') node.own += value;
        else if (Array.isArray(value)) add(value);
        else if (value && value.tag) add([value]);
        else if (value) Object.assign(node.attrs, value);
    };
    take(attributes);
    if (children !== undefined) take(children);
    return node;
}

function billing_context(user_id) {
    const chain = new Proxy(function () {}, {
        get: (target, key) => (key === 'length' ? 0 : key === Symbol.toPrimitive ? () => 0 : chain),
        apply: () => chain,
    });
    const context = vm.createContext({
        NEWSBLUR: {
            Views: {},
            Modal: function () {},
            Globals: { is_authenticated: true, user_id: user_id || 25 },
            Preferences: {},
            reader: {},
            utils: {
                interpolate_nodes: (message, nodes) => [message.replace(/%\((\w+)\)s/g, (match, name) => (typeof nodes[name] == 'string' ? nodes[name] : nodes[name].text()))],
                hide_tip: () => {},
            },
            text_utils: { decode_entities: text => text },
        },
        Backbone: {
            Router: { extend: proto => proto },
            View: { extend: (proto, statics) => Object.assign(function () {}, statics, { prototype: proto }) },
        },
        gettext,
        ngettext,
        interpolate,
        pgettext: (ctx, text) => text,
        document: { documentElement: { lang: 'en' } },
        window: {},
        setTimeout: () => 0,
        clearTimeout: () => {},
        Intl: Intl,
        JSON: JSON,
    });
    context.$ = Object.assign(() => chain, {
        make: element,
        trim: value => String(value == null ? '' : value).trim(),
        extend: Object.assign,
        toJSON: JSON.stringify,
        favicon_el: () => null,
    });
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_plans.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_billing_invoices.js'), context);
    vm.runInContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

function make_dialog(options) {
    options = options || {};
    const user_id = options.user_id || 25;
    const context = billing_context(user_id);
    const requests = [];
    const asset_model = Object.assign(Object.create(context.NEWSBLUR.AssetModel), {
        make_request(url, data, callback, error_callback, req_opts) {
            requests.push({ url, data: plain(data), callback, error_callback, req_opts: req_opts || {} });
        },
    });
    const status = options.status || 'active';
    const plan = options.plan || 'team';
    const role = options.role || ((MEMBERS.find(m => m.user_id === user_id) || {}).role || 'member');
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: options.team === undefined ? {
            id: 7,
            name: 'Harbor Dispatch',
            plan: plan,
            status: status,
            role: role,
            seat_limit: 5,
            max_seat_limit: 1000,
            seats_used: 3,
            members: MEMBERS,
            billing: options.billing === undefined ? null : options.billing,
        } : options.team,
        team_billing_invoices: {
            loaded: options.loaded !== undefined ? options.loaded : true,
            loading: !!options.loading,
            error: options.error || null,
            profile: options.profile !== undefined ? options.profile : plain(Object.assign({}, SAMPLE_PROFILE, { can_edit: status === 'active' })),
            tax_ids: options.tax_ids !== undefined ? options.tax_ids : plain(SAMPLE_TAX_IDS),
            tax_id_types: options.tax_id_types !== undefined ? options.tax_id_types : plain(TAX_ID_TYPES),
            purchase_orders: options.purchase_orders !== undefined ? options.purchase_orders : plain(SAMPLE_POS),
            receipts: options.receipts !== undefined ? options.receipts : plain(SAMPLE_RECEIPTS),
            rates: options.rates !== undefined ? options.rates : plain(SAMPLE_RATES),
        },
        billing_invoices_view: {
            profile_draft: null,
            profile_notice: null,
            tax_id_type: 'eu_vat',
            tax_id_value: '',
            tax_id_notice: null,
            po_form_open: false,
            po_draft: null,
            po_notice: null,
        },
        active_tab: 'billing',
        channel_view: { sheet: null },
        busy: {},
        errors: {},
        drafts: {},
        activity: {},
        confirming: null,
        render() {},
        set_status() {},
        switch_tab() {},
        show_active_tab() {},
        resize_modal() {},
        forget_sso_token() {},
        model: asset_model,
    });
    return { context, dialog, requests, lib: context.NEWSBLUR.team_billing_invoices };
}

// ======================================================
// = 1. Pure Helpers, Validation & Server-Rate Estimation
// ======================================================

test('pure billing profile, Tax ID, and PO validators enforce limits and estimate strictly from server rates', () => {
    const { lib } = make_dialog();

    // Billing profile validation.
    assert.equal(lib.validate_billing_profile({ billing_email: 'not-an-email', billing_method: 'card', net_days: 30 }).field, 'billing_email');
    assert.equal(lib.validate_billing_profile({ billing_method: 'crypto', net_days: 30 }).field, 'billing_method');
    assert.equal(lib.validate_billing_profile({ billing_method: 'invoice', net_days: 99 }).field, 'net_days');
    const ok_prof = lib.validate_billing_profile({
        company_name: '  Harbor   Media LLC ',
        billing_email: ' ap@harbor.org ',
        billing_address: ' 100 Pier Ave ',
        po_number: ' PO-2026-99 ',
        billing_method: 'INVOICE',
        net_days: '45',
        notes: ' Cost Center 7 ',
    });
    assert.equal(ok_prof.valid, true);
    assert.deepEqual(plain(lib.build_billing_profile_payload(ok_prof.normalized)), {
        company_name: 'Harbor Media LLC',
        billing_email: 'ap@harbor.org',
        billing_address: '100 Pier Ave',
        po_number: 'PO-2026-99',
        billing_method: 'invoice',
        net_days: 45,
        notes: 'Cost Center 7',
    });

    // Tax ID validation: invalid type, too short, duplicate (case-insensitive), max count, and dynamic placeholder.
    assert.equal(lib.validate_tax_id({ tax_type: 'bogus', value: 'DE123456789' }, TAX_ID_TYPES, []).field, 'tax_type');
    assert.equal(lib.validate_tax_id({ tax_type: 'eu_vat', value: 'A' }, TAX_ID_TYPES, []).field, 'value');
    assert.equal(lib.validate_tax_id({ tax_type: 'eu_vat', value: 'de123456789' }, TAX_ID_TYPES, SAMPLE_TAX_IDS).valid, false);
    const ten_ids = Array.from({ length: 10 }, (_, idx) => ({ tax_type: 'eu_vat', value: 'DE10000000' + idx }));
    assert.equal(lib.validate_tax_id({ tax_type: 'us_ein', value: '99-9999999' }, TAX_ID_TYPES, ten_ids).valid, false);
    assert.equal(lib.tax_id_placeholder('us_ein', TAX_ID_TYPES), '12-3456789');
    assert.equal(lib.tax_id_placeholder('au_abn', TAX_ID_TYPES), '12345678912');

    // PO estimation uses ONLY server-provided rates (never hardcoded prices!).
    const team_est = lib.estimate_po_summary({ base_cents: 4900, teammate_cents: 600, currency: 'usd' }, 5, 12, 'en');
    // (4900 + 4 * 600) * 12 = 7300 * 12 = 87600 cents ($876)
    assert.equal(team_est.monthly_cents, 7300);
    assert.equal(team_est.total_cents, 87600);
    assert.equal(team_est.total_formatted, '$876');
    assert.equal(team_est.breakdown, '$73/mo for 12 months (5 seats)');

    const custom_rate_est = lib.estimate_po_summary({ base_cents: 9900, teammate_cents: 1200, currency: 'usd' }, 1, 1, 'en');
    assert.equal(custom_rate_est.total_cents, 9900);
    assert.equal(custom_rate_est.breakdown, '$99/mo for 1 month (1 seat)');
    assert.equal(lib.estimate_po_summary(null, 5, 12, 'en'), null);
    assert.equal(lib.estimate_po_summary(SAMPLE_RATES, 0, 12, 'en'), null);

    // PO validation requires legal company name & valid email, checks seat count & terms.
    assert.equal(lib.validate_purchase_order({ seat_count: '5', billing_months: 12, net_days: 30 }, { company_name: '', billing_email: 'ap@x.com' }).field, 'company_name');
    assert.equal(lib.validate_purchase_order({ company_name: 'Acme', billing_email: 'bad', seat_count: '5', billing_months: 12, net_days: 30 }, {}).field, 'billing_email');
    assert.equal(lib.validate_purchase_order({ company_name: 'Acme', billing_email: 'ap@x.com', seat_count: '0', billing_months: 12, net_days: 30 }, {}).field, 'seat_count');
    assert.equal(lib.validate_purchase_order({ company_name: 'Acme', billing_email: 'ap@x.com', seat_count: '5', billing_months: 2, net_days: 30 }, {}).field, 'billing_months');

    // Status badges, void eligibility, UTC-safe date formatting, and external URL safety.
    assert.equal(lib.po_status_badge('requested').tone, 'warn');
    assert.equal(lib.po_status_badge('issued').tone, 'info');
    assert.equal(lib.po_status_badge('paid').tone, 'good');
    assert.equal(lib.po_status_badge('void').tone, 'quiet');
    assert.equal(lib.can_void_po({ status: 'requested' }), true);
    assert.equal(lib.can_void_po({ status: 'issued' }), true);
    assert.equal(lib.can_void_po({ status: 'paid' }), false);
    assert.equal(lib.can_void_po({ status: 'void' }), false);
    // West of UTC (America/Los_Angeles): ISO YYYY-MM-DD must stay on the exact UTC calendar day.
    assert.equal(lib.format_iso_date('2027-01-16', 'en'), 'Jan 16, 2027');
    assert.equal(lib.safe_external_url('javascript:alert(1)'), '');
    assert.equal(lib.safe_external_url('//evil.example/x'), '');
    assert.equal(lib.safe_external_url('/team/billing/po/301/invoice?team_id=7'), '/team/billing/po/301/invoice?team_id=7');
    assert.equal(lib.safe_external_url('https://invoice.stripe.com/i/po_301'), 'https://invoice.stripe.com/i/po_301');
});

// ======================================================
// = 2. Billing Tab Load & Invoice Profile Save         =
// ======================================================

test('Billing tab loads GET /team/billing/invoices and saves profile with Stripe sync confirmation', () => {
    const { dialog, requests } = make_dialog({ user_id: 25, role: 'member', loaded: false });

    dialog.switch_to_tab('billing');
    assert.equal(requests[0].url, '/team/billing/invoices');
    assert.deepEqual(requests[0].data, { team_id: 7 });
    assert.equal(requests[0].req_opts.request_type, 'GET');

    requests[0].callback({
        code: 1,
        profile: SAMPLE_PROFILE,
        tax_ids: SAMPLE_TAX_IDS,
        tax_id_types: TAX_ID_TYPES,
        purchase_orders: SAMPLE_POS,
        receipts: SAMPLE_RECEIPTS,
        rates: SAMPLE_RATES,
    });
    assert.equal(dialog.team_billing_invoices.loaded, true);

    const tab = element('div', {}, dialog.make_billing_tab());
    assert.equal(tab.find('NB-team-billing-profile-group').length, 1);
    assert.equal(tab.find('NB-team-billing-tax-group').length, 1);
    assert.equal(tab.find('NB-team-billing-po-group').length, 1);
    // Invoice mode renders the Stripe Net-terms helper hint.
    assert.equal(tab.find('NB-team-billing-method-hint').length, 1);

    // Client-side validation rejects bad email before posting.
    dialog.billing_invoices_view.profile_draft = Object.assign({}, SAMPLE_PROFILE, { billing_email: 'invalid' });
    dialog.save_billing_profile();
    assert.equal(requests.length, 1);
    assert.ok(dialog.errors.billing_profile);

    // Valid profile save posts to /team/billing/profile and confirms Stripe sync.
    dialog.billing_invoices_view.profile_draft = {
        company_name: 'Harbor Dispatch LLC',
        billing_email: 'finance@harbordispatch.com',
        billing_address: '100 Pier Ave\nPortland, ME 04101',
        po_number: 'PO-2026-5000',
        billing_method: 'invoice',
        net_days: 45,
        notes: 'Net 45 enterprise terms',
    };
    dialog.save_billing_profile();
    assert.equal(requests[1].url, '/team/billing/profile');
    assert.deepEqual(requests[1].data, {
        team_id: 7,
        company_name: 'Harbor Dispatch LLC',
        billing_email: 'finance@harbordispatch.com',
        billing_address: '100 Pier Ave\nPortland, ME 04101',
        po_number: 'PO-2026-5000',
        billing_method: 'invoice',
        net_days: '45',
        notes: 'Net 45 enterprise terms',
    });
    requests[1].callback({
        code: 1,
        profile: Object.assign({}, SAMPLE_PROFILE, { net_days: 45, po_number: 'PO-2026-5000' }),
        stripe_synced: true,
    });
    assert.match(dialog.billing_invoices_view.profile_notice, /Stripe/);
    assert.equal(dialog.activity.stale, true);
    assert.equal(dialog.team_billing_invoices.profile.net_days, 45);
});

// ======================================================
// = 3. Tax IDs on Invoices (Dynamic Placeholder + CRUD)
// ======================================================

test('Tax IDs card updates placeholder per selected type, validates duplicates, and adds/removes Tax IDs', () => {
    const { dialog, requests } = make_dialog({ user_id: 25, role: 'member' });

    // Dynamic placeholder updates when tax_id_type changes.
    dialog.billing_invoices_view.tax_id_type = 'eu_vat';
    let card = dialog.make_billing_tax_ids_group(true);
    assert.equal(card.find('NB-team-billing-tax-row').length, 2);
    assert.equal(card.find('NB-team-billing-tax-stripe').length, 1);
    assert.equal(card.find('NB-team-billing-tax-input')[0].attrs.placeholder, 'DE123456789');

    dialog.billing_invoices_view.tax_id_type = 'au_abn';
    card = dialog.make_billing_tax_ids_group(true);
    assert.equal(card.find('NB-team-billing-tax-input')[0].attrs.placeholder, '12345678912');

    // Duplicate Tax ID is blocked client-side.
    dialog.billing_invoices_view.tax_id_type = 'eu_vat';
    dialog.billing_invoices_view.tax_id_value = 'de123456789';
    dialog.add_team_tax_id();
    assert.equal(requests.length, 0);
    assert.ok(dialog.errors.tax_id_add);

    // Valid new Tax ID normalizes uppercase and posts to /team/billing/tax_ids/add.
    dialog.billing_invoices_view.tax_id_type = 'gb_vat';
    dialog.billing_invoices_view.tax_id_value = ' gb987654321 ';
    dialog.add_team_tax_id();
    assert.equal(requests[0].url, '/team/billing/tax_ids/add');
    assert.deepEqual(requests[0].data, { team_id: 7, tax_type: 'gb_vat', value: 'GB987654321' });
    const added = {
        id: 103, tax_type: 'gb_vat', label: 'UK VAT', value: 'GB987654321',
        verification_status: 'verified', stripe_synced: true, created_at: 1765929600,
    };
    requests[0].callback({ code: 1, tax_id: added, tax_ids: SAMPLE_TAX_IDS.concat([added]) });
    assert.equal(dialog.team_billing_invoices.tax_ids.length, 3);
    assert.equal(dialog.billing_invoices_view.tax_id_value, '');
    assert.match(dialog.billing_invoices_view.tax_id_notice, /Stripe/);

    // Removing a Tax ID posts to /team/billing/tax_ids/delete.
    dialog.delete_team_tax_id(101);
    assert.equal(requests[1].url, '/team/billing/tax_ids/delete');
    assert.deepEqual(requests[1].data, { team_id: 7, tax_id: 101 });
    requests[1].callback({ code: 1, tax_ids: [SAMPLE_TAX_IDS[1], added] });
    assert.equal(dialog.team_billing_invoices.tax_ids.length, 2);
});

// ======================================================
// = 4. Purchase Orders & Team Receipts                 =
// ======================================================

test('Purchase Orders card renders live rate estimate, creates/voids POs, and links printable & Stripe invoices', () => {
    const { dialog, requests } = make_dialog({ user_id: 25, role: 'member' });

    // Open PO form and confirm live estimate matches rates: base 4900 + 4 * 600 = 7300 * 12 = $876.
    dialog.open_billing_po_form();
    let card = dialog.make_billing_purchase_orders_group(true);
    assert.equal(card.find('NB-team-billing-po-form').length, 1);
    assert.equal(card.find('NB-team-billing-po-estimate-total')[0].text(), '$876');

    // Changing seats to 10 and term to 6 months recalculates from server rates: (4900 + 9*600)*6 = 10300*6 = $618.
    dialog.billing_invoices_view.po_draft.seat_count = '10';
    dialog.billing_invoices_view.po_draft.billing_months = 6;
    dialog.billing_invoices_view.po_draft.po_number = 'PO-2027-010';
    dialog.billing_invoices_view.po_draft.net_days = 45;
    dialog.billing_invoices_view.po_draft.notes = 'Q1 expansion';
    card = dialog.make_billing_purchase_orders_group(true);
    assert.equal(card.find('NB-team-billing-po-estimate-total')[0].text(), '$618');

    // Existing PO list shows status badges, Print Invoice (target=_blank rel=noopener), Stripe Pay Online (not for void),
    // and Void button ONLY for unpaid POs (301 issued -> yes; 302 paid -> no; 303 void -> no).
    const po_rows = card.find('NB-team-billing-po-row');
    assert.equal(po_rows.length, 3);
    assert.equal(po_rows[0].find('NB-team-billing-po-print')[0].attrs.target, '_blank');
    assert.equal(po_rows[0].find('NB-team-billing-po-print')[0].attrs.rel, 'noopener');
    assert.equal(po_rows[0].find('NB-team-billing-po-print')[0].attrs.href, '/team/billing/po/301/invoice?team_id=7');
    assert.equal(po_rows[0].find('NB-team-billing-po-stripe')[0].attrs.href, 'https://invoice.stripe.com/i/po_301');
    assert.equal(po_rows[0].find('NB-team-billing-po-stripe')[0].attrs.target, '_blank');
    assert.equal(po_rows[0].find('NB-team-billing-po-void').length, 1);
    // Paid PO (302) has no Void button.
    assert.equal(po_rows[1].find('NB-team-billing-po-void').length, 0);
    // Void PO (303) has no Void button and hides Pay online link.
    assert.equal(po_rows[2].find('NB-team-billing-po-void').length, 0);
    assert.equal(po_rows[2].find('NB-team-billing-po-stripe').length, 0);

    // Team Receipts list renders printable links opening in new tab.
    const receipt_rows = card.find('NB-team-billing-receipt-row');
    assert.equal(receipt_rows.length, 2);
    assert.equal(receipt_rows[0].find('NB-team-billing-receipt-print')[0].attrs.href, '/profile/invoice/9001/');
    assert.equal(receipt_rows[0].find('NB-team-billing-receipt-print')[0].attrs.target, '_blank');
    assert.equal(receipt_rows[0].find('NB-team-billing-receipt-print')[0].attrs.rel, 'noopener');
    assert.match(receipt_rows[1].text(), /Refunded/);

    // Create PO blocks when legal company name is missing, then sends expected payload once supplied.
    dialog.team_billing_invoices.profile.company_name = '';
    dialog.billing_invoices_view.po_draft.company_name = '';
    dialog.create_team_purchase_order();
    assert.equal(requests.length, 0);
    assert.ok(dialog.errors.po_create);

    dialog.billing_invoices_view.po_draft.company_name = 'Harbor Dispatch LLC';
    dialog.create_team_purchase_order();
    assert.equal(requests[0].url, '/team/billing/po/create');
    assert.deepEqual(requests[0].data, {
        team_id: 7,
        po_number: 'PO-2027-010',
        seat_count: '10',
        billing_months: '6',
        net_days: '45',
        notes: 'Q1 expansion',
        company_name: 'Harbor Dispatch LLC',
        billing_email: 'ap@harbordispatch.com',
        billing_address: '100 Pier Ave\nPortland, ME 04101',
    });
    const new_po = Object.assign({}, SAMPLE_POS[0], { id: 304, invoice_number: 'NB-PO-7-0004', amount_cents: 61800 });
    requests[0].callback({
        code: 1,
        purchase_order: new_po,
        purchase_orders: [new_po].concat(SAMPLE_POS),
        profile: SAMPLE_PROFILE,
    });
    assert.equal(dialog.billing_invoices_view.po_form_open, false);
    assert.equal(dialog.team_billing_invoices.purchase_orders.length, 4);
    assert.equal(dialog.team_billing_invoices.profile.company_name, 'Harbor Dispatch LLC');
    assert.match(dialog.billing_invoices_view.po_notice, /NB-PO-7-0004/);

    // Voiding unpaid PO posts to /team/billing/po/void.
    dialog.void_team_purchase_order(301);
    assert.equal(requests[1].url, '/team/billing/po/void');
    assert.deepEqual(requests[1].data, { team_id: 7, po_id: 301 });
    requests[1].callback({
        code: 1,
        purchase_orders: dialog.team_billing_invoices.purchase_orders.map(p => (p.id === 301 ? Object.assign({}, p, { status: 'void' }) : p)),
    });
    assert.equal(dialog.team_billing_invoices.purchase_orders.find(p => p.id === 301).status, 'void');
});

// ======================================================
// = 5. Flat-Team Visibility, Lapsed State & Activity   =
// ======================================================

test('flat-team Owner and Member on both Team and Enterprise manage Billing invoices, existing Plan card coexists, lapsed pauses edits, and all 5 Step 24 activity sentences format cleanly', () => {
    for (const [role, user_id] of [['owner', 23], ['member', 25]]) {
        for (const plan of ['team', 'team_enterprise']) {
            const { dialog } = make_dialog({ user_id, role, plan, billing: null });
            assert.ok(dialog.visible_tabs().some(t => t.name === 'billing'), `${role}/${plan} missing billing tab`);
            const tab = element('div', {}, dialog.make_billing_tab());
            assert.equal(tab.find('NB-team-billing-profile-save')[0].attrs.disabled, false, `${role}/${plan} profile save disabled`);
            assert.equal(tab.find('NB-team-billing-tax-add')[0].attrs.disabled, false, `${role}/${plan} tax add disabled`);
            assert.equal(tab.find('NB-team-billing-po-toggle')[0].attrs.disabled, false, `${role}/${plan} po toggle disabled`);
        }
    }

    // When team.billing is populated, Plan + Team size groups render above all 3 Step 24 cards.
    const with_billing = make_dialog({
        user_id: 23,
        role: 'owner',
        plan: 'team',
        billing: {
            currency: 'usd',
            provider: 'stripe',
            comped: false,
            month: '2026-12',
            paid_through: 1798761600,
            rates: { team: { base_cents: 4900, teammate_cents: 600, message: '$49/mo + $6/teammate' } },
            base_cents: 4900,
            teammate_cents: 600,
            active_teammates: [],
        },
    });
    with_billing.dialog.team.can_change_seat_limit = true;
    const combined_tab = element('div', {}, with_billing.dialog.make_billing_tab());
    assert.equal(combined_tab.find('NB-team-billing-plan').length, 1);
    assert.equal(combined_tab.find('NB-team-seat-limit').length, 1);
    assert.equal(combined_tab.find('NB-team-billing-profile-group').length, 1);
    assert.equal(combined_tab.find('NB-team-billing-tax-group').length, 1);
    assert.equal(combined_tab.find('NB-team-billing-po-group').length, 1);

    // Load error shows Retry button cleanly.
    const errored = make_dialog({ user_id: 25, role: 'member', loaded: false, error: 'Connection lost' });
    const err_tab = element('div', {}, errored.dialog.make_billing_tab());
    assert.equal(err_tab.find('NB-team-billing-inv-retry').length, 1);

    // Lapsed team pauses editing while keeping printable invoices accessible.
    const lapsed = make_dialog({ user_id: 25, role: 'member', status: 'inactive' });
    const lapsed_tab = element('div', {}, lapsed.dialog.make_billing_tab());
    assert.equal(lapsed_tab.find('NB-team-notice-warning').length, 1);
    assert.equal(lapsed_tab.find('NB-team-billing-profile-save')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-billing-tax-add')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-billing-po-toggle')[0].attrs.disabled, true);
    assert.equal(lapsed_tab.find('NB-team-billing-po-print').length, 3);
    assert.equal(lapsed_tab.find('NB-team-billing-receipt-print').length, 2);

    // All 5 Step 24 TeamActivity actions format into complete sentences with zero fallback or placeholder leaks.
    const rules = lapsed.context.NEWSBLUR.ReaderTeam;
    const cases = [
        ['billing_profile_changed', { method: 'invoice' }, 'priya updated team invoice & PO billing settings'],
        ['billing_profile_changed', { method: 'card' }, 'priya updated team billing & invoice details'],
        ['tax_id_added', { label: 'EU VAT', value: 'DE123456789' }, 'priya added a EU VAT Tax ID for team invoices'],
        ['tax_id_added', {}, 'priya added a Tax ID for team invoices'],
        ['tax_id_removed', { label: 'US EIN', value: '12-3456789' }, 'priya removed a US EIN Tax ID'],
        ['tax_id_removed', {}, 'priya removed a Tax ID'],
        ['purchase_order_created', { invoice_number: 'NB-PO-7-0001' }, 'priya created purchase order invoice NB-PO-7-0001'],
        ['purchase_order_created', {}, 'priya created a purchase order invoice'],
        ['purchase_order_voided', { invoice_number: 'NB-PO-7-0001' }, 'priya voided purchase order invoice NB-PO-7-0001'],
        ['purchase_order_voided', {}, 'priya voided a purchase order invoice'],
    ];
    for (const [action, details, expected] of cases) {
        const sentence = rules.activity_message({ action, actor: 'priya', details }, MEMBERS);
        const rendered = interpolate(sentence.message, sentence.values);
        assert.equal(rendered, expected, action);
        assert.doesNotMatch(rendered, /undefined|null|%\(/, action + ': ' + rendered);
    }
});
