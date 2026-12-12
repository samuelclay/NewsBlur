// team_security.js: what the team dialog's Security tab (reader/reader_team.js make_security_tab) shows and sends,
// from GET /team/sso and the changes under /team/sso (apps/team/sso_views.py, the single sign-on client contract):
// which controls a role and a plan get, what each domain's row says, the record and NewsBlur's details to copy, what
// the provider and the test sign in say, what a save of each form sends, what joining, Require single sign-on, the
// session length and SCIM say and send, and the short setup help for each SAML provider and for SCIM. Kept free of
// the DOM so node/tests/team_security.test.js can check it. Only the owner and managers of a team open the tab, so an
// account on no team, and a member, run none of this. Below the tab's rules are what a teammate, a joiner and staff
// see of single sign-on outside it: whether a team requires it, the personal email the team dialog's card and
// Account's row ask for, and a closed account in the staff dialog. Those run only while one of those dialogs is open.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_security = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_security.js: the largest metadata file the server reads (apps/team/sso_saml.py MAX_DOCUMENT). A larger one
    // is refused in the page and never sent.
    var MAX_METADATA_BYTES = 1024 * 1024;
    // team_security.js: after "Try it", the tab reads GET /team/sso again every TEST_POLL_SECONDS while it shows, for
    // at most TEST_WATCH_SECONDS, until the read carries the test's result (test_waiting).
    var TEST_POLL_SECONDS = 5;
    var TEST_WATCH_SECONDS = 10 * 60;
    // team_security.js: each domain state's tone, drawn with the Notifications tab's state marks
    // (common/team_notifications.js GLYPHS).
    var DOMAIN_TONES = { waiting: 'none', verified: 'good', failing: 'wait', lost: 'wait' };
    var NOT_VERIFIED = ['waiting', 'failing', 'lost'];
    // team_security.js: NewsBlur's details for each protocol, in the order the tab lists them (contract, "GET
    // /team/sso: the provider for a SAML connection").
    var DETAIL_KEYS = {
        saml: ['entity_id', 'acs_url', 'sign_on_url', 'metadata_url', 'acs_url_pattern'],
        oidc: ['redirect_uri']
    };
    // team_security.js: the providers the setup help covers, in the order their links show: SAML under NewsBlur's
    // details, and SCIM under its base URL.
    var HELP_PROVIDERS = ['okta', 'entra', 'google', 'onelogin'];
    var SCIM_HELP_PROVIDERS = ['scim_okta', 'scim_entra'];
    // team_security.js: the preference that keeps the id of the team whose personal email card was dismissed
    // (personal_email_dismissed).
    var PERSONAL_EMAIL_DISMISSED = 'team_personal_email_dismissed';

    // The contract's dates are UTC, "2026-12-08T15:00:00Z".
    function parse_date(value) {
        if (!value) return null;
        var match = String(value).match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})/);
        if (!match) return null;
        return new Date(Date.UTC(parseInt(match[1], 10), parseInt(match[2], 10) - 1, parseInt(match[3], 10),
            parseInt(match[4], 10), parseInt(match[5], 10), parseInt(match[6], 10)));
    }

    function same_day(a, b) {
        return a.getFullYear() == b.getFullYear() && a.getMonth() == b.getMonth() && a.getDate() == b.getDate();
    }

    // A line of the tab: a sentence of ours with its values, or, with values null, a sentence the server wrote, which
    // the tab shows as text exactly as sent (reader_team.js make_sso_lines).
    function line(message, values, tone) {
        return { message: message, values: values === null ? null : (values || {}), tone: tone || null };
    }

    // =================
    // = Who sees what =
    // =================

    // What the tab is for the reader: the owner of a team that passes the gate changes everything; a manager reads
    // it; a Premium Team sees the Enterprise card over the groups drawn disabled, with the switch for the owner alone;
    // an Enterprise team whose plan ended reads the server's sentence, and what was saved, read only. controls says
    // whether the change controls are drawn at all, disabled whether they are drawn as a preview nothing can press.
    function tab_mode(read, role) {
        var refusal = read && read.enterprise_refusal;
        if (refusal && read.plan === 'team_enterprise') {
            return { kind: 'ended', changes: false, controls: false, disabled: false, notice: refusal.message || '' };
        }
        if (refusal) {
            return { kind: 'preview', changes: false, controls: true, disabled: true, card: true, switch_plan: role === 'owner' };
        }
        if (read && read.can_change === true && role === 'owner') {
            return { kind: 'owner', changes: true, controls: true, disabled: false };
        }
        return { kind: 'manager', changes: false, controls: false, disabled: false, read_only_line: true };
    }

    // ===========
    // = Domains =
    // ===========

    function domain_by_id(read, domain_id) {
        var found = null;
        ((read && read.domains) || []).forEach(function (domain) {
            if (domain.domain_id === domain_id) found = domain;
        });
        return found;
    }

    // What a domain's row says and offers. The row is named by name, as a person reads it, never by the encoded
    // domain. Verify on a domain whose record isn't found, Remove on every domain, and its record on every domain not
    // verified, while the reader may change them and the server sent the record.
    function domain_row(domain, changes, fmt) {
        var state = DOMAIN_TONES[domain.state] ? domain.state : 'waiting';
        var lines = [];
        if (state == 'verified') {
            var verified = parse_date(domain.verified_date);
            lines.push(verified ? line(gettext('Verified on %(date)s'), { date: fmt.day(verified) }) : line(gettext('Verified')));
        } else if (state == 'failing') {
            var since = parse_date(domain.failing_since);
            var until = parse_date(domain.unverify_date);
            lines.push(since && until ?
                line(gettext('Not found since %(since)s. Teammates keep signing in, but nobody new joins through it after %(until)s.'),
                    { since: fmt.day(since), until: fmt.day(until) }) :
                line(gettext('Its DNS record wasn\'t found at the last check. Teammates keep signing in.')));
        } else {
            lines.push(line(gettext('Waiting for its DNS record')));
            if (state == 'lost') {
                lines.push(line(gettext('It lost its verification after its DNS record went missing. Verify it again once the record is back.'), {}, 'wait'));
            }
        }
        var unverified = NOT_VERIFIED.indexOf(state) >= 0;
        return {
            name: domain.name || '',
            state: state,
            tone: DOMAIN_TONES[state],
            lines: lines,
            verify: changes && unverified,
            remove: changes,
            record: changes && unverified && !!domain.record_name && !!domain.record_value
        };
    }

    // Whether a domain's Verify can be pressed: not while its look is out, nor before the retry_date a
    // verify_too_soon answer gave. view is { busy, retry_date } for that domain, retry_date a Date or null.
    function verify_open(view, now) {
        if (!view) return true;
        if (view.busy) return false;
        return !(view.retry_date && view.retry_date.getTime() > now.getTime());
    }

    function domains_full(read) {
        var limit = read && read.domains_limit;
        return !!limit && ((read.domains || []).length >= limit);
    }

    // =========================
    // = What Copy puts there  =
    // =========================

    // The exact string a Copy button copies, named by its key: a domain's "record_name:7" or "record_value:7", one of
    // NewsBlur's details, "detail:acs_url", or the SCIM base URL, "scim:base_url". Nothing is trimmed, wrapped or added;
    // null for a key the read lacks. The SCIM token is never in the read, so it is copied from its sheet alone
    // (reader_team.js copy_sso_value).
    function copy_value(read, key) {
        var parts = String(key || '').split(':');
        if (parts[0] == 'record_name' || parts[0] == 'record_value') {
            var domain = domain_by_id(read, parseInt(parts[1], 10));
            var value = domain && domain[parts[0]];
            return typeof value == 'string' ? value : null;
        }
        if (parts[0] == 'detail') {
            var details = read && read.provider && read.provider.newsblur_details;
            var detail = details && details[parts.slice(1).join(':')];
            return typeof detail == 'string' ? detail : null;
        }
        if (parts[0] == 'scim' && parts[1] == 'base_url') {
            var base_url = read && read.scim && read.scim.base_url;
            return typeof base_url == 'string' ? base_url : null;
        }
        return null;
    }

    // ========================
    // = The identity provider =
    // ========================

    function protocol_name(protocol) {
        if (protocol === 'oidc') return 'OpenID Connect';
        if (protocol === 'saml') return 'SAML';
        return '';
    }

    // Whether the card of protocol can be chosen: not while a provider of the other kind is saved, which the server
    // would refuse (provider_saved); choosing the chosen one again changes nothing, so it isn't sent.
    function protocol_choosable(provider, protocol) {
        if (!provider) return true;
        if (provider.protocol === protocol) return false;
        return !provider.saved;
    }

    // NewsBlur's details for the chosen protocol, as read only rows: [{ key, label }] for each one the read carries.
    function detail_rows(provider) {
        if (!provider || !provider.newsblur_details) return [];
        var labels = {
            entity_id: gettext('Entity ID'),
            acs_url: gettext('ACS URL'),
            sign_on_url: gettext('Sign on URL'),
            metadata_url: gettext('Metadata URL'),
            acs_url_pattern: gettext('ACS URL as a pattern (OneLogin)'),
            redirect_uri: gettext('Redirect URI')
        };
        var details = provider.newsblur_details;
        return (DETAIL_KEYS[provider.protocol] || []).filter(function (key) {
            return typeof details[key] == 'string' && details[key];
        }).map(function (key) {
            return { key: key, label: labels[key] };
        });
    }

    // A saved provider in a line or two: its host and protocol (a SAML provider with its certificate's last day), when
    // its settings were last read, the server's caution about a certificate that ends soon, and the daily check
    // failing. Each line is { message, values, tone }; a message the server wrote comes with no values.
    function provider_lines(provider, now, fmt) {
        if (!provider || !provider.saved) return [];
        var host = provider.issuer_host || provider.issuer || '';
        var protocol = protocol_name(provider.protocol);
        var lines = [];
        var until = provider.protocol === 'saml' ? parse_date(provider.certificate_valid_until) : null;
        if (until) {
            lines.push(line(gettext('%(host)s (%(protocol)s). Signing certificate valid until %(date)s.'),
                { host: host, protocol: protocol, date: fmt.full_day(until) }));
        } else {
            lines.push(line(gettext('%(host)s (%(protocol)s).'), { host: host, protocol: protocol }));
        }
        var checked = parse_date(provider.protocol === 'saml' ? provider.metadata_refreshed_date : provider.discovery_refreshed_date);
        if (checked) {
            lines.push(same_day(checked, now) ? line(gettext('Settings checked today.')) :
                line(gettext('Settings checked on %(date)s.'), { date: fmt.day(checked) }));
        }
        if (provider.certificate_warning && provider.certificate_warning.message) {
            lines.push(line(provider.certificate_warning.message, null, 'wait'));
        }
        if (provider.failing && provider.check_message) {
            lines.push(line(provider.check_message, null, 'bad'));
            var since = parse_date(provider.failing_since);
            if (since) {
                lines.push(line(gettext('Failing since %(date)s. Sign in keeps using the last settings that worked.'),
                    { date: fmt.day(since) }, 'bad'));
            }
        }
        return lines;
    }

    // What "Remove this provider" asks. The server mails nobody at a removal and the read counts nobody, so the
    // question promises no email and names no number. With SCIM on, removing turns it off too.
    function remove_provider_question(read) {
        var sentences = [
            gettext('Remove single sign-on? Teammates sign in with their passwords again. Anyone whose account single sign-on made has no password yet, and sets one with "Forgot password?" on the login page.')
        ];
        if (read && read.scim && read.scim.on) sentences.push(gettext('SCIM turns off too.'));
        return sentences;
    }

    // What an OpenID Connect save sends: the issuer and client id, and the client secret only when one was typed,
    // since leaving it out keeps the one saved.
    function oidc_params(typed) {
        var params = {
            issuer: String(typed.issuer || '').trim(),
            client_id: String(typed.client_id || '').trim()
        };
        if (String(typed.client_secret || '').trim()) params.client_secret = String(typed.client_secret);
        return params;
    }

    // What a SAML save sends, from the way chosen alone, so a URL typed earlier never rides along with a file:
    // { params, file } to send, or { refusal } the page shows without sending. A file goes as metadata_file (a real
    // upload, apps/team/sso_views.py saml_save); pasted text as metadata_xml. typed.file is the File chosen, or null.
    function saml_save(typed) {
        var subject = 'nameid';
        if (typed.subject === 'attribute') {
            var name = String(typed.attribute || '').trim();
            if (!name) {
                return { refusal: { reason: 'invalid_subject_source', message: gettext('Type the name of the attribute that says who each person is.') } };
            }
            subject = 'attribute:' + name;
        }
        if (typed.way === 'file') {
            if (typed.file) {
                if (typed.file.size > MAX_METADATA_BYTES) return { refusal: file_refusal() };
                return { params: { subject_source: subject }, file: typed.file };
            }
            return { params: { metadata_xml: String(typed.xml || ''), subject_source: subject }, file: null };
        }
        if (typed.way === 'hand') {
            return {
                params: {
                    entity_id: String(typed.entity_id || '').trim(),
                    sign_in_url: String(typed.sign_in_url || '').trim(),
                    certificate: String(typed.certificate || ''),
                    subject_source: subject
                },
                file: null
            };
        }
        return { params: { metadata_url: String(typed.url || '').trim(), subject_source: subject }, file: null };
    }

    // The server's sentence for metadata over 1 MB (contract, metadata_too_large), for a file the page won't send.
    function file_refusal() {
        return { reason: 'metadata_too_large', message: gettext('That metadata is larger than 1 MB.') };
    }

    // Where "Change" opens a saved SAML provider's form: its metadata address when it has one, else the file.
    function saml_way(provider) {
        return provider && provider.provider_metadata_url ? 'url' : 'file';
    }

    // The attribute a saved subject_source names, or '' for the NameID.
    function subject_attribute(source) {
        var match = String(source || '').match(/^attribute:(.+)$/);
        return match ? match[1] : '';
    }

    // ===================
    // = The test sign in =
    // ===================

    // The test row's state: not tried, worked (with the email the provider gave, and why that email wouldn't let a
    // teammate join), or didn't work with the server's sentence laid into one sentence. Without a saved provider it
    // says to save one first.
    function test_lines(provider, fmt) {
        if (!provider || !provider.saved) return [line(gettext('Save your provider\'s settings before trying them.'), {}, 'none')];
        var test = provider.test || {};
        var date = parse_date(test.date);
        if (test.state === 'worked' && date) {
            var lines = [test.email ?
                line(gettext('Worked on %(date)s for %(email)s.'), { date: fmt.day(date), email: test.email }, 'good') :
                line(gettext('Worked on %(date)s.'), { date: fmt.day(date) }, 'good')];
            if (test.email_note && test.email_note.message) lines.push(line(test.email_note.message, null, 'wait'));
            return lines;
        }
        if (test.state === 'failed' && date) {
            return [test.message ?
                line(gettext('Didn\'t work on %(date)s: %(message)s'), { date: fmt.day(date), message: test.message }, 'bad') :
                line(gettext('Didn\'t work on %(date)s.'), { date: fmt.day(date) }, 'bad')];
        }
        return [line(gettext('Not tried yet.'), {}, 'none')];
    }

    // Whether the tab still waits on a test sign in it started: watch is { started (ms), before (the test's date
    // when "Try it" was pressed) }. It waits at most TEST_WATCH_SECONDS, and stops once the read carries a newer test.
    function test_waiting(watch, read, now_ms) {
        if (!watch || !watch.started) return false;
        if (now_ms - watch.started > TEST_WATCH_SECONDS * 1000) return false;
        var test = read && read.provider && read.provider.test;
        return !(test && test.date && test.date !== watch.before);
    }

    // ===========
    // = Joining =
    // ===========

    // What the Joining group says (contract, "GET /team/sso gains joining"): whether people join at their first sign
    // in, pending being a choice whose change is still out, shown meanwhile; the line beside the switch that says what
    // that means; and what follows it. The owner reads the server's own sentence, which holds every amount, and the way
    // to the maximum size. Anyone else reads the maximum size alone. The page works out and formats no amount.
    function joining_view(joining, owner, pending) {
        var on = typeof pending == 'boolean' ? pending : joining.join_on_sign_in !== false;
        var priced = !!(owner && typeof joining.message == 'string' && joining.message);
        var lines = [];
        if (priced) {
            lines.push(line(joining.message, null));
        } else if (joining.seat_limit) {
            lines.push(line(gettext('Your team\'s maximum size is %(count)s.'), { count: joining.seat_limit }));
        }
        return {
            on: on,
            hint: on ? gettext('Anyone your provider signs in with an address on a verified domain joins %(team)s.') :
                gettext('Only people you invite, or people your directory adds, join when they sign in.'),
            lines: lines,
            change_size: priced
        };
    }

    // ============================
    // = Require single sign-on   =
    // ============================

    // What the Require single sign-on group says (contract, "GET /team/sso gains require_sso"). on is the switch as
    // shown, pending while its change is out. can_turn_on is the server's own answer: while it is false the switch
    // can't be turned on, and the reasons it gave, in its order, are the things to do first. Once it is on, the owner
    // reads since when and by whom, how many teammates it covers, how many of them haven't signed in through the
    // provider yet, and the server's caution when the provider needs a new test. A manager's read carries none of that.
    function require_view(require, pending, fmt) {
        var saved = require.on === true;
        var lines = [];
        if (saved) {
            var since = parse_date(require.since);
            var by = require.by && require.by.username;
            if (since) {
                lines.push(by ? line(gettext('On since %(date)s, turned on by %(username)s.'), { date: fmt.day(since), username: by }) :
                    line(gettext('On since %(date)s.'), { date: fmt.day(since) }));
            }
            if (typeof require.covered == 'number') {
                lines.push(line(ngettext('It covers %(count)s teammate.', 'It covers %(count)s teammates.', require.covered), { count: require.covered }));
            }
            if (require.unlinked > 0) {
                lines.push(line(ngettext('%(count)s of them hasn\'t signed in through this provider yet.',
                    '%(count)s of them haven\'t signed in through this provider yet.', require.unlinked), { count: require.unlinked }));
            }
            if (require.needs_test && require.needs_test_message) lines.push(line(require.needs_test_message, null, 'wait'));
        }
        var can_turn_on = !saved && require.can_turn_on === true;
        return {
            on: typeof pending == 'boolean' ? pending : saved,
            can_turn_on: can_turn_on,
            reasons: saved || can_turn_on ? [] : (require.reasons || []).filter(function (reason) {
                return reason && typeof reason.message == 'string' && reason.message;
            }).map(function (reason) {
                return line(reason.message, null);
            }),
            lines: lines
        };
    }

    // ============
    // = Sessions =
    // ============

    // Digits typed on an Arabic or Persian keyboard, which the server reads as the digits they are.
    function western_digits(text) {
        return String(text == null ? '' : text).replace(/[٠-٩۰-۹]/g, function (digit) {
            return String(digit.charCodeAt(0) & 0xF);
        });
    }

    // What the session length field sends (contract, POST /team/sso/session_days): { days: '' } for no limit, sent as
    // an empty days and never left out, since the server refuses a missing one; { days: 'N' } for a whole number from
    // min_days to max_days; or { refusal } in the server's own words for anything else, which is never sent.
    function session_days(text, session) {
        var typed = western_digits(text).trim();
        if (!typed) return { days: '' };
        var min = session.min_days;
        var max = session.max_days;
        if (/^\d+$/.test(typed)) {
            var days = parseInt(typed, 10);
            if (days >= min && days <= max) return { days: String(days) };
        }
        return {
            refusal: {
                reason: 'invalid_session_days',
                message: interpolate(gettext('Type a whole number of days from %(min)s to %(max)s, or leave it empty for no limit.'), { min: min, max: max }, true)
            }
        };
    }

    // The words around the session length field, "[30] days", one sentence in every language split where the field
    // goes, worded for the number in the field. Empty, or not a whole number, reads as no number.
    function days_words(text) {
        var typed = western_digits(text).trim();
        var message = ngettext('%(field)s day', '%(field)s days', /^\d+$/.test(typed) ? parseInt(typed, 10) : 0);
        var at = message.indexOf('%(field)s');
        if (at < 0) return { before: '', after: message };
        return { before: message.slice(0, at), after: message.slice(at + '%(field)s'.length) };
    }

    // How long teammates stay signed in, as a sentence: a manager's whole row, and the owner's line while no limit is
    // saved.
    function session_line(days) {
        if (typeof days == 'number') {
            return line(ngettext('Teammates are signed out after %(count)s day.', 'Teammates are signed out after %(count)s days.', days), { count: days });
        }
        return line(gettext('Teammates stay signed in until they sign out.'));
    }

    // ========
    // = SCIM =
    // ========

    // What the Provisioning group says about SCIM (contract, "GET /team/sso gains scim"): off, or on with when and by
    // whom its token was made and the token's last four characters, then when the provider last sent a request, said
    // as the dialog says how long ago (ago, common/team_read_status.js relative_time, given seconds). Without the token's
    // date or its hint the line says only "On.", never a sentence with a gap where a value should be.
    function scim_lines(scim, now, fmt, ago) {
        if (!scim.on) return [line(gettext('Off.'))];
        var made = parse_date(scim.token_date);
        var hint = typeof scim.token_hint == 'string' ? scim.token_hint : '';
        var by = scim.token_by && scim.token_by.username;
        var lines;
        if (made && hint) {
            var values = { date: fmt.day(made), hint: hint };
            lines = [by ? line(gettext('On. Token made %(date)s by %(username)s, ends in %(hint)s.'), _extend(values, { username: by })) :
                line(gettext('On. Token made %(date)s, ends in %(hint)s.'), values)];
        } else {
            lines = [line(gettext('On.'))];
        }
        var used = parse_date(scim.last_request_date);
        lines.push(used ? line(gettext('Last used %(when)s.'), { when: ago(Math.round((now.getTime() - used.getTime()) / 1000)) }) :
            line(gettext('Not used yet.')));
        return lines;
    }

    // How many people the directory sent and how many of them have signed in, or null while it has sent nobody.
    function scim_people(scim) {
        if (!scim || !scim.people) return null;
        return line(ngettext('%(people)s person from your directory, %(signed_in)s signed in.',
            '%(people)s people from your directory, %(signed_in)s signed in.', scim.people), { people: scim.people, signed_in: scim.signed_in || 0 });
    }

    // Whether a SCIM token's open sheet stays once the tab keeps this read, as role reads it (reader_team.js
    // load_security and sso_act). A read holds no token, so one that arrives while the sheet is open, in any order
    // with other answers, leaves it open while it says SCIM is on and the tab can still change things (tab_mode's
    // changes), the one mode the sheet is drawn in. A read that says SCIM is off or carries no scim, or that leaves
    // the tab unable to change things (the plan ended, the Premium Team preview, a manager, can_change false), closes
    // it, so the token is never held without its sheet.
    function token_stays(read, role) {
        return !!(read && read.scim && read.scim.on === true && tab_mode(read, role).changes);
    }

    // What the token's row says where it shows a refusal: the server's reason no token can be made yet, and, while
    // missed (reader_team.js show_sso_token, security_view.token_missed), that a new token was made the dialog never
    // showed, so the one before it has stopped working.
    function token_notices(scim, missed) {
        var lines = [];
        if (scim && scim.refusal && scim.refusal.message) lines.push(line(scim.refusal.message, null, 'wait'));
        if (missed) {
            lines.push(line(gettext('A new token was made but wasn\'t shown, and the one before it has stopped working. Make a new token to copy one.'), null, 'wait'));
        }
        return lines;
    }

    // Whether a kept read shows a token made since a token request the dialog never heard back from (reader_team.js
    // make_sso_scim_token, security_view.token_check): SCIM on with a token hint other than the one the tab showed as
    // that request went out ('' when SCIM was off). The same hint, none, or SCIM off: no token was made.
    function token_made_since(hint_before, read) {
        var scim = read && read.scim;
        var hint = scim && scim.on === true && typeof scim.token_hint == 'string' ? scim.token_hint : '';
        return !!hint && hint !== hint_before;
    }

    function _extend(target, extra) {
        var copy = {};
        Object.keys(target).forEach(function (key) { copy[key] = target[key]; });
        Object.keys(extra).forEach(function (key) { copy[key] = extra[key]; });
        return copy;
    }

    // ==================
    // = The setup help =
    // ==================

    // The short help for one SAML provider (contract, "What each provider needs on its side"), or for SCIM at one: where
    // to go there, each of its fields with the NewsBlur detail or SCIM base URL to paste in it (copied with its own
    // Copy), what to set besides, and where it keeps its metadata, or for SCIM who each person must be. Product names,
    // menu paths, field names and values stay as the provider prints them, as placeholders of the sentences around them.
    function help_sheet(provider) {
        var paste = function (field, key) { return { field: field, key: key }; };
        var set = function (field, value, other) {
            return other ? line(gettext('Set %(field)s to %(value)s, or to %(other)s.'), { field: field, value: value, other: other }) :
                line(gettext('Set %(field)s to %(value)s.'), { field: field, value: value });
        };
        var go = function (product, path) {
            return line(gettext('In %(product)s, go to %(path)s.'), { product: product, path: path });
        };
        var sheets = {
            okta: {
                name: 'Okta',
                where: [go('Okta', 'Applications › Create App Integration › SAML 2.0')],
                fields: [paste('Single sign-on URL', 'acs_url'), paste('Audience URI (SP Entity ID)', 'entity_id')],
                settings: [
                    set('Name ID format', 'EmailAddress', 'Persistent'),
                    set('Application username', 'Email', 'Okta username'),
                    line(gettext('Add the attribute statement %(name)s with the value %(value)s.'), { name: 'email', value: 'user.email' })
                ],
                metadata: [line(gettext('The metadata URL is on the app\'s %(tab)s tab. Paste it under "Metadata URL" here.'), { tab: 'Sign On' })]
            },
            entra: {
                name: 'Microsoft Entra ID',
                where: [
                    go('Microsoft Entra ID', 'Enterprise applications › New application › Create your own › SAML'),
                    line(gettext('Fill in %(section)s:'), { section: 'Basic SAML Configuration' })
                ],
                fields: [paste('Identifier (Entity ID)', 'entity_id'), paste('Reply URL', 'acs_url'), paste('Sign on URL', 'sign_on_url')],
                settings: [
                    line(gettext('Under %(section)s, keep the email claim.'), { section: 'Attributes and Claims' }),
                    line(gettext('For a value that never changes, add the object ID claim too. Then under "Who is each person" here, choose "An attribute" and type that claim\'s name.'))
                ],
                metadata: [line(gettext('The metadata URL is %(field)s. Paste it under "Metadata URL" here.'), { field: 'App Federation Metadata Url' })]
            },
            google: {
                name: 'Google Workspace',
                where: [go('Google Workspace', 'Admin console › Apps › Web and mobile apps › Add custom SAML app')],
                fields: [paste('ACS URL', 'acs_url'), paste('Entity ID', 'entity_id'), paste('Start URL', 'sign_on_url')],
                settings: [set('Name ID format', 'EMAIL'), set('Name ID', 'Primary email')],
                metadata: [
                    line(gettext('Google offers a metadata file, not an address. Download it and choose it under "Metadata file" here.')),
                    line(gettext('Then turn the app on for the people who should use it.'))
                ]
            },
            onelogin: {
                name: 'OneLogin',
                where: [go('OneLogin', 'Applications › SAML Custom Connector (Advanced)')],
                fields: [
                    paste('Audience (EntityID)', 'entity_id'), paste('Recipient', 'acs_url'), paste('ACS (Consumer) URL', 'acs_url'),
                    paste('ACS URL Validator', 'acs_url_pattern'), paste('Login URL', 'sign_on_url')
                ],
                settings: [set('SAML signature element', 'Both', 'Assertion')],
                metadata: [line(gettext('The metadata URL is %(field)s on the %(tab)s tab. Paste it under "Metadata URL" here.'), { field: 'Issuer URL', tab: 'SSO' })]
            },
            // team_security.js: SCIM at Okta and Microsoft Entra ID (contract, SCIM "Setting it up at the provider"),
            // its field taking the SCIM base URL (scim: true). The token goes where the provider keeps a bearer token,
            // and the person's work email is what ties a record to an account, so it must be their userName.
            scim_okta: {
                name: 'Okta',
                scim: true,
                where: [
                    open_app('Okta', 'Applications', 'General › App Settings'),
                    line(gettext('Turn on %(option)s, then save.'), { option: 'Enable SCIM provisioning' }),
                    line(gettext('Then go to %(path)s.'), { path: 'Provisioning › Integration' })
                ],
                fields: [paste('SCIM connector base URL', 'base_url')],
                settings: [
                    set('Unique identifier field for users', 'userName'),
                    line(gettext('Under %(section)s, turn on %(first)s and %(second)s, and leave %(other)s off.'), {
                        section: 'Supported provisioning actions', first: 'Push New Users', second: 'Push Profile Updates', other: 'Push Groups'
                    }),
                    set('Authentication Mode', 'HTTP Header'),
                    line(gettext('Paste your SCIM token into %(field)s, then save.'), { field: 'Authorization' }),
                    line(gettext('Then go to %(path)s and turn on %(first)s, %(second)s and %(third)s.'), {
                        path: 'Provisioning › To App', first: 'Create Users', second: 'Update User Attributes', third: 'Deactivate Users'
                    })
                ],
                metadata: [
                    work_email(),
                    line(gettext('On the %(tab)s tab, set %(field)s to %(value)s.'), { tab: 'Sign On', field: 'Application username format', value: 'Email' })
                ]
            },
            scim_entra: {
                name: 'Microsoft Entra ID',
                scim: true,
                where: [
                    open_app('Microsoft Entra ID', 'Enterprise applications', 'Provisioning'),
                    set('Provisioning Mode', 'Automatic')
                ],
                fields: [paste('Tenant URL', 'base_url')],
                settings: [
                    line(gettext('Paste your SCIM token into %(field)s, then press %(button)s.'), { field: 'Secret Token', button: 'Test Connection' }),
                    line(gettext('Under %(section)s, turn off %(mapping)s.'), { section: 'Mappings', mapping: 'Provision Microsoft Entra ID Groups' }),
                    set('Provisioning Status', 'On')
                ],
                metadata: [
                    work_email(),
                    line(gettext('If a person\'s %(source)s isn\'t their work email, map %(field)s to %(other)s instead.'), {
                        source: 'userPrincipalName', field: 'userName', other: 'mail'
                    })
                ]
            }
        };
        return sheets[provider] || null;
    }

    function open_app(product, place, path) {
        return line(gettext('In %(product)s, open the app you made for NewsBlur under %(place)s, then go to %(path)s.'), {
            product: product, place: place, path: path
        });
    }

    function work_email() {
        return line(gettext('Each person\'s %(field)s must be their work email, the address they sign in with, since that is how NewsBlur finds their account.'), { field: 'userName' });
    }

    // ===========================
    // = Outside the Security tab =
    // ===========================

    // Whether the viewer's team requires single sign-on now, from GET /team/ (reader_team.js). The server says so by
    // sending personal_email at all: the contract's "GET /team/ gains personal_email" makes it "null on any team that
    // doesn't require single sign-on now". This is the one place that reading lives, so it alone changes if the
    // payload gains a key of its own.
    function requires_sso(team) {
        return !!(team && team.personal_email);
    }

    // Whether the personal email card was dismissed for this team. Dismissing is the web's own preference, never the
    // server's: the account's preferences keep the id of the team it was dismissed for (PERSONAL_EMAIL_DISMISSED), so
    // a card dismissed stays gone across reloads and joining another team asks again.
    function personal_email_dismissed(preferences, team_id) {
        var dismissed = preferences && preferences[PERSONAL_EMAIL_DISMISSED];
        if (dismissed === undefined || dismissed === null || dismissed === '' || team_id === undefined || team_id === null) return false;
        return String(dismissed) === String(team_id);
    }

    // What the personal email shows, one way for the team dialog's card on Members (where 'card', reader_team.js
    // make_personal_email_card) and Account's row (where 'row', reader_account.js make_personal_email_row), from
    // personal_email as the server sent it (GET /team/ or GET /team/sso/personal_email) and view, what the page is
    // doing: { editing, dismissed, notice }. editing is true once "Use a different address" or "Change" opened the
    // field, notice the server's message from the last answer as { message, email }, email the waiting address it was
    // about. Returns null when nothing shows, else:
    //   hint: the server's sentence asking for an address, as sent, over the field while none is confirmed;
    //   lines: what it says now, each a line(): the server's message as sent (values null), or ours with the address as
    //   a value, which the page draws as text;
    //   address: the confirmed address, shown on its own while nothing is waiting to replace it;
    //   field: the email field and Add; send_again: the waiting address Send again adds again, or null;
    //   other_address, change, remove, cancel: whether "Use a different address", Change, Remove and Cancel show.
    // The card shows only to someone asked with no confirmed address who hasn't dismissed it. The row shows to anyone
    // asked or holding an address, and to show what a Remove answered. Someone not asked can't add an address (the
    // server refuses it, not_asked), so they get Remove alone.
    function personal_email_view(state, where, view) {
        view = view || {};
        var asked = !!(state && state.asked === true);
        var email = state && state.confirmed === true && typeof state.email == 'string' && state.email ? state.email : null;
        var pending = state && typeof state.pending_email == 'string' && state.pending_email ? state.pending_email : null;
        var notice = view.notice && typeof view.notice.message == 'string' && view.notice.message ? view.notice : null;
        if (where == 'card' && (!asked || email || view.dismissed)) return null;
        if (where != 'card' && !asked && !email && !pending && !notice) return null;
        var shown = {
            hint: null, lines: [], address: null, field: false, send_again: null, other_address: false, change: false,
            remove: false, cancel: false
        };
        // team_security.js: the server's message about the address now waiting says what our line would, and more
        // exactly ("within 7 days"), so it takes our line's place; any other message (a removal) comes first.
        var about_pending = !!(notice && pending && notice.email === pending);
        if (notice && !about_pending) shown.lines.push(line(notice.message, null));
        if (pending && !view.editing) {
            if (about_pending) {
                shown.lines.push(line(notice.message, null));
            } else if (where == 'card') {
                shown.lines.push(line(gettext('We sent a link to %(email)s. Open it to confirm the address.'), { email: pending }));
            } else {
                shown.lines.push(line(gettext('%(email)s is waiting to be confirmed. Open the link we sent.'), { email: pending }));
            }
            if (email) shown.lines.push(stays_line(email));
            shown.send_again = asked ? pending : null;
            shown.other_address = asked;
            shown.remove = !asked || !!email;
            return shown;
        }
        if (email && !view.editing) {
            shown.address = email;
            shown.change = asked;
            shown.remove = true;
            return shown;
        }
        if (!asked) return shown;
        if (email) shown.lines.push(stays_line(email));
        shown.hint = !email && typeof state.message == 'string' && state.message ? state.message : null;
        shown.field = true;
        shown.cancel = !!(view.editing && (email || pending));
        return shown;
    }

    // A confirmed address keeps working until the new one is confirmed (contract, "A replacement waits for its own
    // link while the confirmed one keeps working").
    function stays_line(email) {
        return line(gettext('%(email)s stays your personal email until the new one is confirmed.'), { email: email });
    }

    // What Add sends (POST /team/sso/personal_email/add): the address typed, trimmed, and nothing else, or null for an
    // empty field, which sends nothing. Send again sends the waiting address exactly as the server sent it, with no
    // field read.
    function personal_email_add(typed) {
        var email = String(typed == null ? '' : typed).trim();
        return email ? { email: email } : null;
    }

    // What an answer to Add, Send again or Remove leaves (POST /team/sso/personal_email/add and /remove): a success
    // gives the state the answer carries, closes the field and keeps the server's message to show as sent; a refusal
    // keeps the state and the field as they were, so what was typed stays in it, and shows the refusal's message as
    // sent, or failed (the dialog's own sentence) for an answer that never came. view is what the page was doing.
    function personal_email_answer(response, view, failed) {
        if (response && response.code == 1 && response.personal_email) {
            return {
                state: response.personal_email,
                view: {
                    editing: false,
                    error: null,
                    notice: typeof response.message == 'string' && response.message ?
                        { message: response.message, email: response.personal_email.pending_email || null } : null
                },
                sent: true
            };
        }
        var message = response && !response.status_code && typeof response.message == 'string' && response.message ? response.message : failed;
        return { state: null, view: { editing: !!(view && view.editing), error: message, notice: null }, sent: false };
    }

    // What the staff dialog's Team block says of an account a team's single sign-on closed (contract, "Staff (User
    // Admin)", closed_account), with fmt.day for dates the server wrote: when it closed and on which team (one that
    // no longer exists has no name), whether a personal email is confirmed, and when its sites were asked for and sent.
    // No address is in the answer, so none is said.
    function closed_account_lines(closed, fmt) {
        var day = function (value) {
            var date = fmt.parse(value);
            return date ? fmt.day(date) : null;
        };
        var closed_day = day(closed.closed_date) || '';
        return {
            closed: closed.team_name ?
                line(gettext('Closed on %(date)s when its seat on %(team)s ended.'), { date: closed_day, team: closed.team_name }) :
                line(gettext('Closed on %(date)s when its seat on a team that no longer exists ended.'), { date: closed_day }),
            personal_email: closed.personal_email_confirmed ? line(gettext('Personal email confirmed')) : line(gettext('No confirmed personal email')),
            asked: day(closed.export_requested_date),
            sent: day(closed.export_sent_date)
        };
    }

    // A team's closed accounts as staff list them (closed_accounts), one sentence each naming the account, when it
    // closed and whether a personal email is confirmed. Never an address.
    function closed_accounts_lines(accounts, fmt) {
        return (accounts || []).map(function (account) {
            var date = fmt.parse(account.closed_date);
            var values = { username: account.username || '', date: date ? fmt.day(date) : '' };
            return account.personal_email_confirmed ?
                line(gettext('%(username)s, closed on %(date)s, personal email confirmed'), values) :
                line(gettext('%(username)s, closed on %(date)s, no confirmed personal email'), values);
        });
    }

    return {
        MAX_METADATA_BYTES: MAX_METADATA_BYTES,
        TEST_POLL_SECONDS: TEST_POLL_SECONDS,
        TEST_WATCH_SECONDS: TEST_WATCH_SECONDS,
        HELP_PROVIDERS: HELP_PROVIDERS,
        SCIM_HELP_PROVIDERS: SCIM_HELP_PROVIDERS,
        parse_date: parse_date,
        tab_mode: tab_mode,
        domain_by_id: domain_by_id,
        domain_row: domain_row,
        verify_open: verify_open,
        domains_full: domains_full,
        copy_value: copy_value,
        protocol_name: protocol_name,
        protocol_choosable: protocol_choosable,
        detail_rows: detail_rows,
        provider_lines: provider_lines,
        remove_provider_question: remove_provider_question,
        oidc_params: oidc_params,
        saml_save: saml_save,
        file_refusal: file_refusal,
        saml_way: saml_way,
        subject_attribute: subject_attribute,
        test_lines: test_lines,
        test_waiting: test_waiting,
        joining_view: joining_view,
        require_view: require_view,
        session_days: session_days,
        days_words: days_words,
        session_line: session_line,
        scim_lines: scim_lines,
        scim_people: scim_people,
        token_stays: token_stays,
        token_notices: token_notices,
        token_made_since: token_made_since,
        help_sheet: help_sheet,
        PERSONAL_EMAIL_DISMISSED: PERSONAL_EMAIL_DISMISSED,
        requires_sso: requires_sso,
        personal_email_dismissed: personal_email_dismissed,
        personal_email_view: personal_email_view,
        personal_email_add: personal_email_add,
        personal_email_answer: personal_email_answer,
        closed_account_lines: closed_account_lines,
        closed_accounts_lines: closed_accounts_lines
    };
});
