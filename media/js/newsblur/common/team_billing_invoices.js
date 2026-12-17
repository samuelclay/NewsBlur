// team_billing_invoices.js: pure rules, validation, payload builders, PO amount estimation from server-provided
// rates, status badges, and formatting helpers for Step 24 (More billing, Section 18): Pay by invoice / Purchase
// Orders & Tax IDs on invoices. Kept free of the DOM so node/tests/team_billing_invoices.test.js can test every
// rule directly.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_billing_invoices = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_billing_invoices.js: limits matching apps/team/billing_invoices.py.
    var BILLING_METHOD_CARD = 'card';
    var BILLING_METHOD_INVOICE = 'invoice';
    var BILLING_METHODS = [BILLING_METHOD_CARD, BILLING_METHOD_INVOICE];
    var NET_DAYS_CHOICES = [15, 30, 45, 60];
    var BILLING_MONTHS_CHOICES = [1, 3, 6, 12];
    var MAX_TAX_IDS_PER_TEAM = 10;
    var MAX_PO_PER_TEAM = 200;

    var MAX_COMPANY_NAME = 200;
    var MAX_BILLING_EMAIL = 254;
    var MAX_BILLING_ADDRESS = 1000;
    var MAX_PO_NUMBER = 80;
    var MAX_NOTES = 1000;
    var MAX_TAX_VALUE = 100;

    // team_billing_invoices.js: matches apps/team/billing_invoices.py TAX_VALUE_RE.
    var TAX_VALUE_RE = /^[A-Za-z0-9][A-Za-z0-9\-\./ ]{1,98}[A-Za-z0-9]$/;
    var EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

    // team_billing_invoices.js: fallback Tax ID types matching apps/team/billing_invoices.py TAX_ID_TYPES;
    // server-provided tax_id_types always takes precedence when loaded.
    function default_tax_id_types() {
        return [
            { type: 'eu_vat', label: gettext('EU VAT'), placeholder: 'DE123456789' },
            { type: 'gb_vat', label: gettext('UK VAT'), placeholder: 'GB123456789' },
            { type: 'us_ein', label: gettext('US EIN'), placeholder: '12-3456789' },
            { type: 'ca_bn', label: gettext('Canada BN'), placeholder: '123456789' },
            { type: 'ca_gst_hst', label: gettext('Canada GST/HST'), placeholder: '123456789RT0001' },
            { type: 'au_abn', label: gettext('Australia ABN'), placeholder: '12345678912' },
            { type: 'jp_cn', label: gettext('Japan Corporate Number'), placeholder: '1234567891234' },
            { type: 'in_gst', label: gettext('India GST'), placeholder: '12ABCDE3456FGZH' },
            { type: 'sg_gst', label: gettext('Singapore GST'), placeholder: 'M12345678X' },
            { type: 'ch_vat', label: gettext('Switzerland VAT'), placeholder: 'CHE-123.456.789 MWST' },
            { type: 'br_cnpj', label: gettext('Brazil CNPJ'), placeholder: '01.234.456/5432-10' },
            { type: 'nz_gst', label: gettext('New Zealand GST'), placeholder: '123456789' },
            { type: 'no_vat', label: gettext('Norway VAT'), placeholder: '123456789MVA' },
            { type: 'za_vat', label: gettext('South Africa VAT'), placeholder: '4123456789' },
            { type: 'other', label: gettext('Other Tax ID'), placeholder: gettext('Tax registration number') }
        ];
    }

    function collapse_ws(value) {
        return String(value === undefined || value === null ? '' : value).replace(/\s+/g, ' ').trim();
    }

    function trim_str(value) {
        return String(value === undefined || value === null ? '' : value).trim();
    }

    function contains_value(list, value) {
        return Array.isArray(list) && list.indexOf(value) !== -1;
    }

    // =========================================
    // = 1. Choices & Metadata                 =
    // =========================================

    function billing_method_choices() {
        return [
            { value: BILLING_METHOD_CARD, label: gettext('Card (automatic)') },
            { value: BILLING_METHOD_INVOICE, label: gettext('Invoice / PO') }
        ];
    }

    function net_days_choices(server_choices) {
        var list = (Array.isArray(server_choices) && server_choices.length) ? server_choices : NET_DAYS_CHOICES;
        var out = [];
        for (var i = 0; i < list.length; i++) {
            var d = parseInt(list[i], 10);
            if (!isNaN(d) && d > 0) {
                out.push({
                    value: d,
                    label: interpolate(gettext('Net %(days)s'), { days: d }, true)
                });
            }
        }
        return out;
    }

    function billing_months_choices(server_choices) {
        var list = (Array.isArray(server_choices) && server_choices.length) ? server_choices : BILLING_MONTHS_CHOICES;
        var out = [];
        for (var i = 0; i < list.length; i++) {
            var m = parseInt(list[i], 10);
            if (!isNaN(m) && m > 0) {
                var label = m === 12
                    ? gettext('12 months (Annual)')
                    : interpolate(ngettext('%(months)s month', '%(months)s months', m), { months: m }, true);
                out.push({ value: m, label: label });
            }
        }
        return out;
    }

    function resolved_tax_id_types(tax_id_types) {
        return (Array.isArray(tax_id_types) && tax_id_types.length) ? tax_id_types : default_tax_id_types();
    }

    function tax_id_type_meta(tax_type, tax_id_types) {
        var key = trim_str(tax_type).toLowerCase();
        var list = resolved_tax_id_types(tax_id_types);
        for (var i = 0; i < list.length; i++) {
            if (list[i] && list[i].type === key) return list[i];
        }
        return null;
    }

    function tax_id_placeholder(tax_type, tax_id_types) {
        var meta = tax_id_type_meta(tax_type, tax_id_types);
        return (meta && meta.placeholder) ? meta.placeholder : gettext('Tax registration number');
    }

    // =========================================
    // = 2. Billing Profile Validation         =
    // =========================================

    function validate_billing_profile(draft) {
        draft = draft || {};
        var company_name = collapse_ws(draft.company_name);
        if (company_name.length > MAX_COMPANY_NAME) {
            return {
                valid: false,
                field: 'company_name',
                error: interpolate(gettext('Company name can be at most %(max)s characters.'), { max: MAX_COMPANY_NAME }, true)
            };
        }
        var billing_email = trim_str(draft.billing_email);
        if (billing_email.length > MAX_BILLING_EMAIL) {
            return {
                valid: false,
                field: 'billing_email',
                error: gettext('Enter a valid billing email address.')
            };
        }
        if (billing_email && !EMAIL_RE.test(billing_email)) {
            return {
                valid: false,
                field: 'billing_email',
                error: gettext('Enter a valid billing email address.')
            };
        }
        var billing_address = trim_str(draft.billing_address);
        if (billing_address.length > MAX_BILLING_ADDRESS) {
            return {
                valid: false,
                field: 'billing_address',
                error: interpolate(gettext('Billing address can be at most %(max)s characters.'), { max: MAX_BILLING_ADDRESS }, true)
            };
        }
        var po_number = collapse_ws(draft.po_number);
        if (po_number.length > MAX_PO_NUMBER) {
            return {
                valid: false,
                field: 'po_number',
                error: interpolate(gettext('PO number can be at most %(max)s characters.'), { max: MAX_PO_NUMBER }, true)
            };
        }
        var notes = trim_str(draft.notes);
        if (notes.length > MAX_NOTES) {
            return {
                valid: false,
                field: 'notes',
                error: interpolate(gettext('Invoice notes can be at most %(max)s characters.'), { max: MAX_NOTES }, true)
            };
        }
        var billing_method = trim_str(draft.billing_method || BILLING_METHOD_CARD).toLowerCase();
        if (!contains_value(BILLING_METHODS, billing_method)) {
            return {
                valid: false,
                field: 'billing_method',
                error: gettext('Choose Card or Invoice / PO billing.')
            };
        }
        var net_days = parseInt(draft.net_days !== undefined && draft.net_days !== null && draft.net_days !== '' ? draft.net_days : 30, 10);
        if (isNaN(net_days) || !contains_value(NET_DAYS_CHOICES, net_days)) {
            return {
                valid: false,
                field: 'net_days',
                error: gettext('Choose Net 15, Net 30, Net 45, or Net 60 payment terms.')
            };
        }
        return {
            valid: true,
            normalized: {
                company_name: company_name,
                billing_email: billing_email,
                billing_address: billing_address,
                po_number: po_number,
                billing_method: billing_method,
                net_days: net_days,
                notes: notes
            }
        };
    }

    function build_billing_profile_payload(normalized) {
        normalized = normalized || {};
        return {
            company_name: normalized.company_name || '',
            billing_email: normalized.billing_email || '',
            billing_address: normalized.billing_address || '',
            po_number: normalized.po_number || '',
            billing_method: normalized.billing_method || BILLING_METHOD_CARD,
            net_days: Number(normalized.net_days || 30),
            notes: normalized.notes || ''
        };
    }

    // =========================================
    // = 3. Tax ID Validation                  =
    // =========================================

    function validate_tax_id(draft, tax_id_types, existing_tax_ids) {
        draft = draft || {};
        var tax_type = trim_str(draft.tax_type).toLowerCase();
        var meta = tax_id_type_meta(tax_type, tax_id_types);
        if (!meta) {
            return {
                valid: false,
                field: 'tax_type',
                error: gettext('Choose a valid Tax ID type.')
            };
        }
        var value = collapse_ws(draft.value).toUpperCase();
        if (!value || value.length > MAX_TAX_VALUE || !TAX_VALUE_RE.test(value)) {
            return {
                valid: false,
                field: 'value',
                error: gettext('Enter a valid tax registration number (at least 3 letters or digits).')
            };
        }
        var existing = Array.isArray(existing_tax_ids) ? existing_tax_ids : [];
        if (existing.length >= MAX_TAX_IDS_PER_TEAM) {
            return {
                valid: false,
                field: 'value',
                error: interpolate(
                    gettext('A team can store up to %(max)s Tax IDs. Remove one first.'),
                    { max: MAX_TAX_IDS_PER_TEAM },
                    true
                )
            };
        }
        for (var i = 0; i < existing.length; i++) {
            var item = existing[i];
            if (item && String(item.tax_type || '').toLowerCase() === tax_type &&
                collapse_ws(item.value).toUpperCase() === value) {
                return {
                    valid: false,
                    field: 'value',
                    error: gettext('Your team already has that Tax ID saved.')
                };
            }
        }
        return {
            valid: true,
            normalized: {
                tax_type: tax_type,
                value: value
            }
        };
    }

    // =========================================
    // = 4. Purchase Orders & Rate Estimation  =
    // =========================================

    // team_billing_invoices.js: estimates PO invoice total strictly from server-provided `rates`
    // (`base_cents`, `teammate_cents`, `currency`) — never hardcodes plan prices.
    function estimate_po_cents(rates, seat_count, billing_months) {
        if (!rates || typeof rates.base_cents !== 'number' || typeof rates.teammate_cents !== 'number') {
            return null;
        }
        var seats = parseInt(seat_count, 10);
        var months = parseInt(billing_months, 10);
        if (isNaN(seats) || seats < 1 || isNaN(months) || months < 1) {
            return null;
        }
        var extra_seats = Math.max(0, seats - 1);
        var monthly_cents = rates.base_cents + extra_seats * rates.teammate_cents;
        var total_cents = monthly_cents * months;
        return {
            base_cents: rates.base_cents,
            teammate_cents: rates.teammate_cents,
            extra_seats: extra_seats,
            seat_count: seats,
            billing_months: months,
            monthly_cents: monthly_cents,
            total_cents: total_cents,
            currency: rates.currency || 'usd'
        };
    }

    function format_money(cents, currency, language) {
        var amount = Number(cents || 0);
        if (!isFinite(amount)) amount = 0;
        var whole = amount % 100 === 0;
        return (amount / 100).toLocaleString((language || 'en') + '-u-nu-latn', {
            style: 'currency',
            currency: String(currency || 'usd').toUpperCase(),
            minimumFractionDigits: whole ? 0 : 2,
            maximumFractionDigits: whole ? 0 : 2
        });
    }

    function estimate_po_summary(rates, seat_count, billing_months, language) {
        var est = estimate_po_cents(rates, seat_count, billing_months);
        if (!est) return null;
        var total_formatted = format_money(est.total_cents, est.currency, language);
        var monthly_formatted = format_money(est.monthly_cents, est.currency, language);
        var months_label = interpolate(
            ngettext('%(months)s month', '%(months)s months', est.billing_months),
            { months: est.billing_months },
            true
        );
        var seats_label = interpolate(
            ngettext('%(seats)s seat', '%(seats)s seats', est.seat_count),
            { seats: est.seat_count },
            true
        );
        var breakdown = interpolate(
            gettext('%(monthly)s/mo for %(months)s (%(seats)s)'),
            {
                monthly: monthly_formatted,
                months: months_label,
                seats: seats_label
            },
            true
        );
        return {
            estimate: est,
            total_cents: est.total_cents,
            monthly_cents: est.monthly_cents,
            total_formatted: total_formatted,
            monthly_formatted: monthly_formatted,
            breakdown: breakdown
        };
    }

    function validate_purchase_order(draft, profile, options) {
        draft = draft || {};
        profile = profile || {};
        options = options || {};

        var company_name = collapse_ws(
            draft.company_name !== undefined && draft.company_name !== null && trim_str(draft.company_name) !== ''
                ? draft.company_name
                : profile.company_name
        );
        if (!company_name) {
            return {
                valid: false,
                field: 'company_name',
                error: gettext('Enter a legal company or organization name for the invoice.')
            };
        }
        if (company_name.length > MAX_COMPANY_NAME) {
            return {
                valid: false,
                field: 'company_name',
                error: interpolate(gettext('Company name can be at most %(max)s characters.'), { max: MAX_COMPANY_NAME }, true)
            };
        }

        var billing_email = trim_str(
            draft.billing_email !== undefined && draft.billing_email !== null && trim_str(draft.billing_email) !== ''
                ? draft.billing_email
                : profile.billing_email
        );
        if (!billing_email || billing_email.length > MAX_BILLING_EMAIL || !EMAIL_RE.test(billing_email)) {
            return {
                valid: false,
                field: 'billing_email',
                error: gettext('Enter a valid billing email address for the invoice.')
            };
        }

        var seat_raw = trim_str(draft.seat_count);
        var seat_count = /^\d+$/.test(seat_raw) ? parseInt(seat_raw, 10) : NaN;
        if (isNaN(seat_count) || seat_count < 1) {
            return {
                valid: false,
                field: 'seat_count',
                error: gettext('Enter at least 1 seat for the purchase order.')
            };
        }
        if (typeof options.max_seat_limit === 'number' && seat_count > options.max_seat_limit) {
            return {
                valid: false,
                field: 'seat_count',
                error: gettext('Seat count exceeds the maximum allowed team size.')
            };
        }

        var billing_months = parseInt(draft.billing_months, 10);
        var valid_months = (Array.isArray(profile.billing_months_choices) && profile.billing_months_choices.length)
            ? profile.billing_months_choices
            : BILLING_MONTHS_CHOICES;
        if (isNaN(billing_months) || !contains_value(valid_months, billing_months)) {
            return {
                valid: false,
                field: 'billing_months',
                error: gettext('Choose a billing term of 1, 3, 6, or 12 months.')
            };
        }

        var net_days = parseInt(
            draft.net_days !== undefined && draft.net_days !== null && draft.net_days !== ''
                ? draft.net_days
                : (profile.net_days || 30),
            10
        );
        var valid_net = (Array.isArray(profile.net_days_choices) && profile.net_days_choices.length)
            ? profile.net_days_choices
            : NET_DAYS_CHOICES;
        if (isNaN(net_days) || !contains_value(valid_net, net_days)) {
            return {
                valid: false,
                field: 'net_days',
                error: gettext('Choose Net 15, Net 30, Net 45, or Net 60 payment terms.')
            };
        }

        var po_number = collapse_ws(draft.po_number);
        if (po_number.length > MAX_PO_NUMBER) {
            return {
                valid: false,
                field: 'po_number',
                error: interpolate(gettext('PO number can be at most %(max)s characters.'), { max: MAX_PO_NUMBER }, true)
            };
        }

        var billing_address = trim_str(
            draft.billing_address !== undefined && draft.billing_address !== null
                ? draft.billing_address
                : (profile.billing_address || '')
        );
        if (billing_address.length > MAX_BILLING_ADDRESS) {
            return {
                valid: false,
                field: 'billing_address',
                error: interpolate(gettext('Billing address can be at most %(max)s characters.'), { max: MAX_BILLING_ADDRESS }, true)
            };
        }

        var notes = trim_str(draft.notes);
        if (notes.length > MAX_NOTES) {
            return {
                valid: false,
                field: 'notes',
                error: interpolate(gettext('Invoice notes can be at most %(max)s characters.'), { max: MAX_NOTES }, true)
            };
        }

        return {
            valid: true,
            normalized: {
                po_number: po_number,
                seat_count: seat_count,
                billing_months: billing_months,
                net_days: net_days,
                notes: notes,
                company_name: company_name,
                billing_email: billing_email,
                billing_address: billing_address
            }
        };
    }

    function build_purchase_order_payload(normalized) {
        normalized = normalized || {};
        var payload = {
            po_number: normalized.po_number || '',
            seat_count: Number(normalized.seat_count || 1),
            billing_months: Number(normalized.billing_months || 12),
            net_days: Number(normalized.net_days || 30),
            notes: normalized.notes || ''
        };
        if (normalized.company_name) payload.company_name = normalized.company_name;
        if (normalized.billing_email) payload.billing_email = normalized.billing_email;
        if (normalized.billing_address) payload.billing_address = normalized.billing_address;
        return payload;
    }

    function can_void_po(po) {
        if (!po) return false;
        var st = String(po.status || '').toLowerCase();
        return st === 'requested' || st === 'issued';
    }

    // =========================================
    // = 5. Status Badges & Formatting         =
    // =========================================

    function po_status_badge(status) {
        var key = trim_str(status).toLowerCase();
        if (key === 'requested') {
            return { status: 'requested', label: gettext('Requested'), tone: 'warn' };
        }
        if (key === 'issued') {
            return { status: 'issued', label: gettext('Issued'), tone: 'info' };
        }
        if (key === 'paid') {
            return { status: 'paid', label: gettext('Paid'), tone: 'good' };
        }
        if (key === 'void') {
            return { status: 'void', label: gettext('Void'), tone: 'quiet' };
        }
        return { status: key || 'unknown', label: status || gettext('Unknown'), tone: 'quiet' };
    }

    function tax_verification_badge(verification_status, stripe_synced) {
        var key = trim_str(verification_status).toLowerCase();
        if (key === 'verified') {
            return { status: 'verified', label: gettext('Verified'), tone: 'good' };
        }
        if (key === 'pending') {
            return { status: 'pending', label: gettext('Pending verification'), tone: 'warn' };
        }
        if (key === 'unavailable') {
            return { status: 'unavailable', label: gettext('Verification unavailable'), tone: 'quiet' };
        }
        return {
            status: key || 'unverified',
            label: stripe_synced ? gettext('Unverified') : gettext('On invoices'),
            tone: 'quiet'
        };
    }

    // team_billing_invoices.js: format YYYY-MM-DD on the UTC calendar so west-of-UTC readers see the exact due date.
    function format_iso_date(iso_date, language) {
        var match = /^(\d{4})-(\d{2})-(\d{2})/.exec(trim_str(iso_date));
        if (!match) return '';
        var date = new Date(Date.UTC(parseInt(match[1], 10), parseInt(match[2], 10) - 1, parseInt(match[3], 10)));
        if (isNaN(date.getTime())) return '';
        return date.toLocaleDateString((language || 'en') + '-u-nu-latn', {
            month: 'short',
            day: 'numeric',
            year: 'numeric',
            timeZone: 'UTC'
        });
    }

    function format_epoch_day(epoch_sec, language) {
        if (!epoch_sec) return '';
        var date = new Date(Number(epoch_sec) * 1000);
        if (isNaN(date.getTime())) return '';
        return date.toLocaleDateString((language || 'en') + '-u-nu-latn', {
            month: 'short',
            day: 'numeric',
            year: 'numeric',
            timeZone: 'UTC'
        });
    }

    function safe_external_url(url) {
        var clean = trim_str(url);
        if (!clean) return '';
        if (/^(?:https?:\/\/|\/(?!\/))/i.test(clean)) return clean;
        return '';
    }

    return {
        BILLING_METHOD_CARD: BILLING_METHOD_CARD,
        BILLING_METHOD_INVOICE: BILLING_METHOD_INVOICE,
        BILLING_METHODS: BILLING_METHODS,
        NET_DAYS_CHOICES: NET_DAYS_CHOICES,
        BILLING_MONTHS_CHOICES: BILLING_MONTHS_CHOICES,
        MAX_TAX_IDS_PER_TEAM: MAX_TAX_IDS_PER_TEAM,
        MAX_PO_PER_TEAM: MAX_PO_PER_TEAM,
        MAX_COMPANY_NAME: MAX_COMPANY_NAME,
        MAX_BILLING_EMAIL: MAX_BILLING_EMAIL,
        MAX_BILLING_ADDRESS: MAX_BILLING_ADDRESS,
        MAX_PO_NUMBER: MAX_PO_NUMBER,
        MAX_NOTES: MAX_NOTES,
        MAX_TAX_VALUE: MAX_TAX_VALUE,
        default_tax_id_types: default_tax_id_types,
        billing_method_choices: billing_method_choices,
        net_days_choices: net_days_choices,
        billing_months_choices: billing_months_choices,
        resolved_tax_id_types: resolved_tax_id_types,
        tax_id_type_meta: tax_id_type_meta,
        tax_id_placeholder: tax_id_placeholder,
        validate_billing_profile: validate_billing_profile,
        build_billing_profile_payload: build_billing_profile_payload,
        validate_tax_id: validate_tax_id,
        estimate_po_cents: estimate_po_cents,
        format_money: format_money,
        estimate_po_summary: estimate_po_summary,
        validate_purchase_order: validate_purchase_order,
        build_purchase_order_payload: build_purchase_order_payload,
        can_void_po: can_void_po,
        po_status_badge: po_status_badge,
        tax_verification_badge: tax_verification_badge,
        format_iso_date: format_iso_date,
        format_epoch_day: format_epoch_day,
        safe_external_url: safe_external_url
    };
});
