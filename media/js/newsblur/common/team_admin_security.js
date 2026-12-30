// team_admin_security.js: pure rules, validation, payload builders, URL builders, metadata, and formatters for
// Step 23 (Admin and security, Section 17): Preselected Folders & Groups on Invite, Team Groups & Enterprise
// IdP/SCIM Group Sync, Client Workspaces, Usage Dashboard (all active team plans), Premium Team Google Workspace /
// Microsoft Entra OIDC sign-in, Built-in TOTP Authenticator 2FA & Team 2FA compliance, and Enterprise Compliance
// Suite (Audit Log CSV export, SIEM Webhook Streaming, Sign-in History, IP Allowlist, Data Retention, Full Export).
// Kept free of the DOM so node/tests/team_admin_security.test.js can test every rule directly.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_admin_security = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_admin_security.js: limits matching apps/team/groups_workspaces.py, auth_security.py, and compliance.py.
    var MAX_GROUPS_PER_TEAM = 100;
    var MAX_GROUP_NAME = 80;
    var MAX_GROUP_DESCRIPTION = 240;

    var MAX_WORKSPACES_PER_TEAM = 100;
    var MAX_WORKSPACE_NAME = 120;
    var MAX_CLIENT_NAME = 120;
    var MAX_WORKSPACE_DESCRIPTION = 1000;
    var DEFAULT_WORKSPACE_COLOR = '#3B6B46';
    var WORKSPACE_COLOR_SWATCHES = [
        '#3B6B46',
        '#2563EB',
        '#7C3AED',
        '#0D9488',
        '#D97706',
        '#DC2626',
        '#DB2777',
        '#475569'
    ];

    var USAGE_DAYS_CHOICES = [7, 30, 90];
    var AUDIT_CSV_DAYS_CHOICES = [30, 90, 365, 3650];

    var MAX_SIEM_URL_LENGTH = 764;
    var SIEM_FORMATS = ['json', 'cef'];
    var MAX_IP_ALLOWLIST_ENTRIES = 100;
    var MIN_RETENTION_DAYS = 30;
    var MAX_RETENTION_DAYS = 3650;
    var RETENTION_PRESETS = ['forever', 30, 90, 180, 365, 730, 3650];

    // team_admin_security.js: regexes matching apps/team/groups_workspaces.py & apps/team/auth_security.py.
    var HEX_COLOR_RE = /^#[0-9A-Fa-f]{6}$/;
    var DOMAIN_RE = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/;
    var TENANT_RE = /^[A-Za-z0-9._-]{2,120}$/;

    // team_admin_security.js: Premium Team OIDC presets matching apps/team/auth_security.py SOCIAL_OIDC_PROVIDERS.
    var SOCIAL_OIDC_PROVIDERS = {
        google: {
            provider: 'google',
            display_name: 'Google Workspace',
            issuer: 'https://accounts.google.com',
            discovery_url: 'https://accounts.google.com/.well-known/openid-configuration'
        },
        microsoft: {
            provider: 'microsoft',
            display_name: 'Microsoft Entra ID',
            issuer: 'https://login.microsoftonline.com/{tenant}/v2.0',
            discovery_url: 'https://login.microsoftonline.com/{tenant}/v2.0/.well-known/openid-configuration'
        }
    };

    function collapse_ws(value) {
        return String(value === undefined || value === null ? '' : value).replace(/\s+/g, ' ').trim();
    }

    function normalize_id_list(ids) {
        if (!Array.isArray(ids)) return [];
        var seen = {};
        var out = [];
        for (var i = 0; i < ids.length; i++) {
            var n = parseInt(ids[i], 10);
            if (!isNaN(n) && n > 0 && !seen[n]) {
                seen[n] = true;
                out.push(n);
            }
        }
        out.sort(function (a, b) { return a - b; });
        return out;
    }

    function toggle_id(ids, id) {
        var target = parseInt(id, 10);
        var clean = normalize_id_list(ids);
        if (isNaN(target) || target <= 0) return clean;
        var idx = clean.indexOf(target);
        if (idx >= 0) {
            clean.splice(idx, 1);
            return clean;
        }
        clean.push(target);
        clean.sort(function (a, b) { return a - b; });
        return clean;
    }

    // =========================================
    // = 1. Invite Preselections               =
    // =========================================

    function build_invite_payload(emails, role, preselection) {
        var params = {
            emails: String(emails || '').trim(),
            role: role || 'member'
        };
        preselection = preselection || {};
        var folder_ids = normalize_id_list(preselection.folder_ids);
        var group_ids = normalize_id_list(preselection.group_ids);
        if (folder_ids.length) {
            params['folder_ids[]'] = folder_ids;
        }
        if (group_ids.length) {
            params['group_ids[]'] = group_ids;
        }
        return params;
    }

    function invite_preselection_summary(folder_ids, group_ids) {
        var f_count = normalize_id_list(folder_ids).length;
        var g_count = normalize_id_list(group_ids).length;
        var parts = [];
        if (f_count > 0) {
            parts.push(interpolate(
                ngettext('%(count)s folder', '%(count)s folders', f_count),
                { count: f_count },
                true
            ));
        }
        if (g_count > 0) {
            parts.push(interpolate(
                ngettext('%(count)s group', '%(count)s groups', g_count),
                { count: g_count },
                true
            ));
        }
        return parts.join(', ');
    }

    function invite_preselection_options(folders_listing, groups) {
        var raw_folders = (folders_listing && Array.isArray(folders_listing.folders)) ? folders_listing.folders : [];
        var folders = [];
        for (var i = 0; i < raw_folders.length; i++) {
            var f = raw_folders[i];
            if (!f || !f.id) continue;
            var path = Array.isArray(f.path) && f.path.length ? f.path.join(' / ') : (f.title || '');
            folders.push({
                id: parseInt(f.id, 10),
                title: path || f.title || ('#' + f.id)
            });
        }
        var raw_groups = Array.isArray(groups) ? groups : [];
        var group_list = [];
        for (var j = 0; j < raw_groups.length; j++) {
            var g = raw_groups[j];
            if (!g || !g.id) continue;
            group_list.push({
                id: parseInt(g.id, 10),
                name: g.name || ('#' + g.id),
                folder_count: Array.isArray(g.folder_ids) ? g.folder_ids.length : 0
            });
        }
        return { folders: folders, groups: group_list };
    }

    // =========================================
    // = 2. Team Groups & Enterprise IdP Sync  =
    // =========================================

    function validate_group(draft) {
        draft = draft || {};
        var name = collapse_ws(draft.name);
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Give this group a name.') };
        }
        if (name.length > MAX_GROUP_NAME) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(gettext('Group names can be at most %(max)s characters.'), { max: MAX_GROUP_NAME }, true)
            };
        }
        var description = String(draft.description || '').trim();
        if (description.length > MAX_GROUP_DESCRIPTION) {
            return {
                valid: false,
                field: 'description',
                error: interpolate(gettext('Group descriptions can be at most %(max)s characters.'), { max: MAX_GROUP_DESCRIPTION }, true)
            };
        }
        return {
            valid: true,
            normalized: {
                group_id: draft.id || draft.group_id || null,
                name: name,
                description: description,
                member_ids: normalize_id_list(draft.member_ids),
                folder_ids: normalize_id_list(draft.folder_ids)
            }
        };
    }

    function build_group_save_payload(normalized) {
        normalized = normalized || {};
        var payload = {
            name: normalized.name || '',
            description: normalized.description || '',
            member_ids: normalize_id_list(normalized.member_ids),
            folder_ids: normalize_id_list(normalized.folder_ids),
            members_present: 1,
            folders_present: 1
        };
        if (normalized.group_id) payload.group_id = normalized.group_id;
        return payload;
    }

    function validate_idp_sync_json(raw_json) {
        var text = String(raw_json === undefined || raw_json === null ? '' : raw_json).trim();
        if (!text) {
            return { valid: false, field: 'groups_json', error: gettext('Paste a JSON array of identity provider groups to sync.') };
        }
        var parsed;
        try {
            parsed = JSON.parse(text);
        } catch (e) {
            return { valid: false, field: 'groups_json', error: gettext('Invalid JSON. Provide an array of objects with external_id, name, and members.') };
        }
        if (!Array.isArray(parsed)) {
            return { valid: false, field: 'groups_json', error: gettext('IdP group payload must be a JSON array.') };
        }
        var valid_items = [];
        for (var i = 0; i < parsed.length; i++) {
            var item = parsed[i];
            if (!item || typeof item !== 'object' || Array.isArray(item)) {
                return { valid: false, field: 'groups_json', error: gettext('Each entry in the JSON array must be an object.') };
            }
            var ext_id = String(item.external_id || item.id || '').trim();
            var name = collapse_ws(item.name || item.displayName || '');
            if (!ext_id || !name) {
                return { valid: false, field: 'groups_json', error: gettext('Each IdP group must include both external_id (or id) and name (or displayName).') };
            }
            valid_items.push({
                external_id: ext_id.slice(0, 128),
                name: name.slice(0, MAX_GROUP_NAME),
                members: Array.isArray(item.members) ? item.members : []
            });
        }
        if (valid_items.length > MAX_GROUPS_PER_TEAM) {
            return {
                valid: false,
                field: 'groups_json',
                error: interpolate(gettext('A team can sync at most %(max)s groups at once.'), { max: MAX_GROUPS_PER_TEAM }, true)
            };
        }
        return {
            valid: true,
            parsed: valid_items,
            count: valid_items.length,
            groups_json: JSON.stringify(valid_items)
        };
    }

    function idp_sync_sample_json() {
        return JSON.stringify([
            {
                external_id: 'grp_research',
                name: 'Research Desk',
                members: ['maya@company.com', 'priya@company.com']
            }
        ], null, 2);
    }

    // =========================================
    // = 3. Client Workspaces                  =
    // =========================================

    function is_valid_hex_color(raw) {
        return HEX_COLOR_RE.test(String(raw || '').trim());
    }

    function normalize_workspace_color(raw) {
        var clean = String(raw || '').trim();
        return HEX_COLOR_RE.test(clean) ? clean.toUpperCase() : DEFAULT_WORKSPACE_COLOR;
    }

    function validate_workspace(draft) {
        draft = draft || {};
        var name = collapse_ws(draft.name);
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Give this client workspace a name.') };
        }
        if (name.length > MAX_WORKSPACE_NAME) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(gettext('Workspace names can be at most %(max)s characters.'), { max: MAX_WORKSPACE_NAME }, true)
            };
        }
        var client_name = collapse_ws(draft.client_name);
        if (client_name.length > MAX_CLIENT_NAME) {
            return {
                valid: false,
                field: 'client_name',
                error: interpolate(gettext('Client names can be at most %(max)s characters.'), { max: MAX_CLIENT_NAME }, true)
            };
        }
        var description = String(draft.description || '').trim();
        if (description.length > MAX_WORKSPACE_DESCRIPTION) {
            return {
                valid: false,
                field: 'description',
                error: interpolate(gettext('Workspace descriptions can be at most %(max)s characters.'), { max: MAX_WORKSPACE_DESCRIPTION }, true)
            };
        }
        var raw_color = String(draft.color || '').trim();
        if (raw_color && !HEX_COLOR_RE.test(raw_color)) {
            return { valid: false, field: 'color', error: gettext('Choose a hex color like #3B6B46.') };
        }
        return {
            valid: true,
            normalized: {
                workspace_id: draft.id || draft.workspace_id || null,
                name: name,
                client_name: client_name,
                description: description,
                color: normalize_workspace_color(raw_color),
                folder_ids: normalize_id_list(draft.folder_ids),
                channel_ids: normalize_id_list(draft.channel_ids),
                member_ids: normalize_id_list(draft.member_ids),
                group_ids: normalize_id_list(draft.group_ids)
            }
        };
    }

    function build_workspace_save_payload(normalized) {
        normalized = normalized || {};
        var payload = {
            name: normalized.name || '',
            client_name: normalized.client_name || '',
            description: normalized.description || '',
            color: normalize_workspace_color(normalized.color),
            folder_ids: normalize_id_list(normalized.folder_ids),
            channel_ids: normalize_id_list(normalized.channel_ids),
            member_ids: normalize_id_list(normalized.member_ids),
            group_ids: normalize_id_list(normalized.group_ids)
        };
        if (normalized.workspace_id) payload.workspace_id = normalized.workspace_id;
        return payload;
    }

    // =========================================
    // = 4. Usage Dashboard Formatters         =
    // =========================================

    function usage_days_choices() {
        return [
            { value: 7, label: gettext('7 days') },
            { value: 30, label: gettext('30 days') },
            { value: 90, label: gettext('90 days') }
        ];
    }

    function format_pct(pct) {
        var num = Number(pct);
        if (!isFinite(num) || num <= 0) return '0%';
        var rounded = Math.round(num * 10) / 10;
        if (Math.floor(rounded) === rounded) return rounded + '%';
        return rounded.toFixed(1) + '%';
    }

    function format_epoch_date(epoch_sec, fmt) {
        if (!epoch_sec) return '';
        var date = new Date(Number(epoch_sec) * 1000);
        if (isNaN(date.getTime())) return '';
        if (fmt && fmt.day && fmt.time) {
            return fmt.day(date) + ' ' + fmt.time(date);
        }
        return date.toISOString().replace('T', ' ').slice(0, 16) + ' UTC';
    }

    // =========================================
    // = 5. Social OIDC & Built-in TOTP 2FA    =
    // =========================================

    function social_oidc_provider_choices() {
        return [
            { value: '', label: gettext('Off') },
            { value: 'google', label: gettext('Google Workspace') },
            { value: 'microsoft', label: gettext('Microsoft Entra ID') }
        ];
    }

    function social_oidc_discovery_url(provider, tenant_id) {
        var key = String(provider || '').trim().toLowerCase();
        var meta = SOCIAL_OIDC_PROVIDERS[key];
        if (!meta) return '';
        var tenant = String(tenant_id || '').trim() || 'common';
        return meta.discovery_url.replace('{tenant}', tenant);
    }

    function validate_social_oidc(draft) {
        draft = draft || {};
        var provider = String(draft.provider || '').trim().toLowerCase();
        if (provider && !SOCIAL_OIDC_PROVIDERS[provider]) {
            return { valid: false, field: 'provider', error: gettext('Choose Google Workspace, Microsoft Entra ID, or Off.') };
        }
        var domain = String(draft.domain || '').trim().toLowerCase();
        if (provider && domain && !DOMAIN_RE.test(domain)) {
            return { valid: false, field: 'domain', error: gettext('Enter a valid work email domain (for example, acme.com).') };
        }
        var tenant_id = String(draft.tenant_id || '').trim();
        if (provider === 'microsoft' && tenant_id && !TENANT_RE.test(tenant_id)) {
            return { valid: false, field: 'tenant_id', error: gettext('Enter a valid Microsoft Entra tenant ID or domain.') };
        }
        return {
            valid: true,
            normalized: {
                provider: provider,
                domain: provider ? domain : '',
                tenant_id: provider === 'microsoft' ? tenant_id : ''
            }
        };
    }

    function format_totp_secret(secret) {
        var clean = String(secret || '').replace(/\s+/g, '').toUpperCase();
        if (!clean) return '';
        return clean.replace(/(.{4})(?=.)/g, '$1 ');
    }

    function validate_totp_code(raw, allow_recovery) {
        var clean = String(raw === undefined || raw === null ? '' : raw).replace(/[\s-]+/g, '').trim();
        if (/^\d{6}$/.test(clean)) {
            return { valid: true, kind: 'totp', normalized: clean };
        }
        if (allow_recovery && /^[A-Fa-f0-9]{8}$/.test(clean)) {
            return { valid: true, kind: 'recovery', normalized: clean.toUpperCase() };
        }
        return {
            valid: false,
            field: 'code',
            error: allow_recovery
                ? gettext('Enter your 6-digit authenticator code or an 8-character recovery code.')
                : gettext('Enter the 6-digit code from your authenticator app.')
        };
    }

    function totp_compliance_summary(auth) {
        auth = auth || {};
        var total = Number(auth.member_count || (Array.isArray(auth.teammates) ? auth.teammates.length : 0));
        var enrolled = Number(auth.enrolled_count || 0);
        var pct = total > 0 ? Math.round((1000 * enrolled) / total) / 10 : 0;
        var label = interpolate(
            ngettext(
                '%(enrolled)s of %(total)s teammate enrolled (%(pct)s)',
                '%(enrolled)s of %(total)s teammates enrolled (%(pct)s)',
                total
            ),
            { enrolled: enrolled, total: total, pct: format_pct(pct) },
            true
        );
        return {
            enrolled: enrolled,
            total: total,
            pct: pct,
            all_enrolled: total > 0 && enrolled >= total,
            label: label
        };
    }

    // =========================================
    // = 6. Enterprise Compliance Suite        =
    // =========================================

    function enterprise_badge_label() {
        return gettext('Premium Team Enterprise');
    }

    function audit_csv_days_choices() {
        return [
            { value: 30, label: gettext('Past 30 days') },
            { value: 90, label: gettext('Past 90 days') },
            { value: 365, label: gettext('Past year (365 days)') },
            { value: 3650, label: gettext('All history (up to 10 years)') }
        ];
    }

    function audit_csv_export_url(team_id, days) {
        var d = parseInt(days, 10);
        if (isNaN(d) || d < 1 || d > 3650) d = 90;
        return '/team/compliance/audit_csv?team_id=' + encodeURIComponent(String(team_id)) + '&days=' + encodeURIComponent(String(d));
    }

    function full_export_zip_url(team_id) {
        return '/team/compliance/full_export?team_id=' + encodeURIComponent(String(team_id));
    }

    function siem_format_choices() {
        return [
            { value: 'json', label: gettext('JSON (application/json)') },
            { value: 'cef', label: gettext('CEF (Common Event Format)') }
        ];
    }

    function siem_privacy_notice() {
        return gettext('Bearer tokens are encrypted at rest and write-only. Once saved, the full token is never shown again — leave the token field blank to keep the saved one.');
    }

    function validate_siem_stream(draft) {
        draft = draft || {};
        var url = String(draft.endpoint_url || '').trim();
        if (!url) {
            return { valid: false, field: 'endpoint_url', error: gettext('Enter a public https:// SIEM webhook URL.') };
        }
        if (!/^https:\/\/[^\s"'<>]+$/i.test(url) || url.length > MAX_SIEM_URL_LENGTH) {
            return { valid: false, field: 'endpoint_url', error: gettext('SIEM endpoint URLs must start with https:// and be under 764 characters.') };
        }
        var host_match = url.match(/^https:\/\/([^/:?#]+)/i);
        var host = host_match ? host_match[1].toLowerCase() : '';
        if (!host || host === 'localhost' || host === '127.0.0.1' || host === '[::1]') {
            return { valid: false, field: 'endpoint_url', error: gettext('SIEM endpoint must be a publicly reachable https:// host.') };
        }
        var fmt = String(draft.format || 'json').trim().toLowerCase();
        if (SIEM_FORMATS.indexOf(fmt) === -1) {
            return { valid: false, field: 'format', error: gettext('Choose JSON or CEF format.') };
        }
        var auth_token = String(draft.auth_token || '').trim();
        return {
            valid: true,
            normalized: {
                endpoint_url: url,
                auth_token: auth_token,
                format: fmt,
                enabled: draft.enabled !== false
            }
        };
    }

    function is_valid_ipv4(ip) {
        var parts = String(ip || '').split('.');
        if (parts.length !== 4) return false;
        for (var i = 0; i < 4; i++) {
            if (!/^\d{1,3}$/.test(parts[i])) return false;
            var n = parseInt(parts[i], 10);
            if (n < 0 || n > 255) return false;
        }
        return true;
    }

    function is_valid_ipv6(ip) {
        var s = String(ip || '');
        if (s.indexOf(':') === -1) return false;
        var dbl = s.split('::');
        if (dbl.length > 2) return false;
        var left = dbl[0] ? dbl[0].split(':') : [];
        var right = dbl.length === 2 && dbl[1] ? dbl[1].split(':') : [];
        var total_groups = 0;
        function check_part(arr, allow_ipv4_tail) {
            for (var i = 0; i < arr.length; i++) {
                var g = arr[i];
                if (allow_ipv4_tail && i === arr.length - 1 && g.indexOf('.') >= 0) {
                    if (!is_valid_ipv4(g)) return false;
                    total_groups += 2;
                    continue;
                }
                if (!/^[0-9A-Fa-f]{1,4}$/.test(g)) return false;
                total_groups += 1;
            }
            return true;
        }
        if (!check_part(left, dbl.length === 1)) return false;
        if (dbl.length === 2 && !check_part(right, true)) return false;
        if (dbl.length === 2) return total_groups < 8;
        return total_groups === 8;
    }

    function is_valid_ip_or_cidr(entry) {
        var clean = String(entry || '').trim();
        if (!clean) return false;
        var slash_parts = clean.split('/');
        if (slash_parts.length > 2) return false;
        var addr = slash_parts[0];
        var has_prefix = slash_parts.length === 2;
        var prefix = null;
        if (has_prefix) {
            if (!/^\d{1,3}$/.test(slash_parts[1])) return false;
            prefix = parseInt(slash_parts[1], 10);
        }
        if (is_valid_ipv4(addr)) {
            return !has_prefix || (prefix >= 0 && prefix <= 32);
        }
        if (is_valid_ipv6(addr)) {
            return !has_prefix || (prefix >= 0 && prefix <= 128);
        }
        return false;
    }

    function parse_ip_allowlist(raw) {
        var items = [];
        if (typeof raw === 'string') {
            items = raw.split(/[,;\r\n]+/);
        } else if (Array.isArray(raw)) {
            items = raw;
        }
        var out = [];
        var seen = {};
        for (var i = 0; i < items.length; i++) {
            var item = String(items[i] || '').trim();
            if (!item) continue;
            if (!is_valid_ip_or_cidr(item)) {
                return {
                    valid: false,
                    field: 'cidrs',
                    invalid_entry: item,
                    error: interpolate(
                        gettext('"%(entry)s" is not a valid IPv4/IPv6 address or CIDR range.'),
                        { entry: item },
                        true
                    )
                };
            }
            var key = item.toLowerCase();
            if (!seen[key]) {
                seen[key] = true;
                out.push(item);
            }
        }
        if (out.length > MAX_IP_ALLOWLIST_ENTRIES) {
            return {
                valid: false,
                field: 'cidrs',
                error: interpolate(
                    gettext('IP allowlists can contain at most %(max)s entries.'),
                    { max: MAX_IP_ALLOWLIST_ENTRIES },
                    true
                )
            };
        }
        return { valid: true, cidrs: out, text: out.join('\n') };
    }

    function retention_choices() {
        return [
            { value: 'forever', label: gettext('Keep forever') },
            { value: '30', label: gettext('30 days') },
            { value: '90', label: gettext('90 days') },
            { value: '180', label: gettext('180 days') },
            { value: '365', label: gettext('1 year (365 days)') },
            { value: '730', label: gettext('2 years (730 days)') },
            { value: '3650', label: gettext('10 years (3,650 days)') }
        ];
    }

    function validate_retention_days(raw) {
        if (raw === null || raw === undefined || raw === '' || raw === 0 || raw === '0' || String(raw).toLowerCase() === 'forever') {
            return { valid: true, normalized: 'forever', days: null };
        }
        var n = parseInt(raw, 10);
        if (isNaN(n) || String(n) !== String(raw).trim() || n < MIN_RETENTION_DAYS || n > MAX_RETENTION_DAYS) {
            return {
                valid: false,
                field: 'retention_days',
                error: interpolate(
                    gettext('Choose between %(min)s and %(max)s days, or Keep forever.'),
                    { min: MIN_RETENTION_DAYS, max: MAX_RETENTION_DAYS },
                    true
                )
            };
        }
        return { valid: true, normalized: String(n), days: n };
    }

    function retention_label(days) {
        if (!days) return gettext('Keep forever');
        return interpolate(
            ngettext('%(days)s day', '%(days)s days', Number(days)),
            { days: Number(days) },
            true
        );
    }

    function sign_in_method_label(method) {
        var key = String(method || 'password').trim().toLowerCase();
        var labels = {
            password: gettext('Password'),
            sso: gettext('Enterprise SSO'),
            saml: gettext('SAML SSO'),
            oidc: gettext('OIDC SSO'),
            google: gettext('Google Workspace'),
            microsoft: gettext('Microsoft Entra ID'),
            totp: gettext('Password + 2FA'),
            recovery_code: gettext('Recovery code')
        };
        return labels[key] || method;
    }

    function blocked_reason_label(reason) {
        var key = String(reason || '').trim().toLowerCase();
        if (!key) return '';
        var labels = {
            ip_allowlist: gettext('Blocked by IP allowlist'),
            two_factor_required: gettext('2FA required'),
            invalid_two_factor_code: gettext('Invalid 2FA code'),
            sso_required: gettext('SSO required'),
            invalid_password: gettext('Invalid password')
        };
        return labels[key] || reason;
    }

    return {
        MAX_GROUPS_PER_TEAM: MAX_GROUPS_PER_TEAM,
        MAX_GROUP_NAME: MAX_GROUP_NAME,
        MAX_GROUP_DESCRIPTION: MAX_GROUP_DESCRIPTION,
        MAX_WORKSPACES_PER_TEAM: MAX_WORKSPACES_PER_TEAM,
        MAX_WORKSPACE_NAME: MAX_WORKSPACE_NAME,
        MAX_CLIENT_NAME: MAX_CLIENT_NAME,
        MAX_WORKSPACE_DESCRIPTION: MAX_WORKSPACE_DESCRIPTION,
        DEFAULT_WORKSPACE_COLOR: DEFAULT_WORKSPACE_COLOR,
        WORKSPACE_COLOR_SWATCHES: WORKSPACE_COLOR_SWATCHES,
        USAGE_DAYS_CHOICES: USAGE_DAYS_CHOICES,
        AUDIT_CSV_DAYS_CHOICES: AUDIT_CSV_DAYS_CHOICES,
        MAX_SIEM_URL_LENGTH: MAX_SIEM_URL_LENGTH,
        SIEM_FORMATS: SIEM_FORMATS,
        MAX_IP_ALLOWLIST_ENTRIES: MAX_IP_ALLOWLIST_ENTRIES,
        MIN_RETENTION_DAYS: MIN_RETENTION_DAYS,
        MAX_RETENTION_DAYS: MAX_RETENTION_DAYS,
        RETENTION_PRESETS: RETENTION_PRESETS,
        SOCIAL_OIDC_PROVIDERS: SOCIAL_OIDC_PROVIDERS,
        normalize_id_list: normalize_id_list,
        toggle_id: toggle_id,
        build_invite_payload: build_invite_payload,
        invite_preselection_summary: invite_preselection_summary,
        invite_preselection_options: invite_preselection_options,
        validate_group: validate_group,
        build_group_save_payload: build_group_save_payload,
        validate_idp_sync_json: validate_idp_sync_json,
        idp_sync_sample_json: idp_sync_sample_json,
        is_valid_hex_color: is_valid_hex_color,
        normalize_workspace_color: normalize_workspace_color,
        validate_workspace: validate_workspace,
        build_workspace_save_payload: build_workspace_save_payload,
        usage_days_choices: usage_days_choices,
        format_pct: format_pct,
        format_epoch_date: format_epoch_date,
        social_oidc_provider_choices: social_oidc_provider_choices,
        social_oidc_discovery_url: social_oidc_discovery_url,
        validate_social_oidc: validate_social_oidc,
        format_totp_secret: format_totp_secret,
        validate_totp_code: validate_totp_code,
        totp_compliance_summary: totp_compliance_summary,
        enterprise_badge_label: enterprise_badge_label,
        audit_csv_days_choices: audit_csv_days_choices,
        audit_csv_export_url: audit_csv_export_url,
        full_export_zip_url: full_export_zip_url,
        siem_format_choices: siem_format_choices,
        siem_privacy_notice: siem_privacy_notice,
        validate_siem_stream: validate_siem_stream,
        is_valid_ipv4: is_valid_ipv4,
        is_valid_ipv6: is_valid_ipv6,
        is_valid_ip_or_cidr: is_valid_ip_or_cidr,
        parse_ip_allowlist: parse_ip_allowlist,
        retention_choices: retention_choices,
        validate_retention_days: validate_retention_days,
        retention_label: retention_label,
        sign_in_method_label: sign_in_method_label,
        blocked_reason_label: blocked_reason_label
    };
});
