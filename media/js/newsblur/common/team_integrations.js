// team_integrations.js: pure rules, validation, payload builders, metadata, status badges, and safe URL checks
// for Step 25 (Integrations, Section 19): Team API keys, MCP & CLI, outbound story connectors (Jira, Linear,
// Asana, Trello, Notion, Google Sheets, Salesforce, HubSpot), Zapier/IFTTT/n8n REST hooks & triggers, Microsoft
// Teams Power Automate Workflows & App Manifest v1.17, and On-Duty Schedule iCalendar (.ics / webcal://) feed.
// Kept free of the DOM so node/tests/team_integrations.test.js can test every rule directly.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_integrations = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_integrations.js: limits matching apps/team/api_keys.py, connectors.py, and channel_providers.py.
    var MAX_API_KEYS_PER_TEAM = 50;
    var MAX_CONNECTORS_PER_TEAM = 40;
    var MAX_HOOKS_PER_TEAM = 50;
    var MAX_NAME_LENGTH = 80;
    var MAX_HOOK_URL_LENGTH = 764;
    var MAX_CONNECTOR_URL_LENGTH = 512;
    var MAX_CONFIG_VALUE_LENGTH = 400;
    var MAX_PUSH_NOTE_LENGTH = 1000;

    var API_KEY_SCOPES = ['read', 'triage', 'write'];
    var SCOPE_RANK = { read: 1, triage: 2, write: 3 };
    var SALESFORCE_OBJECT_TYPES = ['Task', 'Case', 'Note'];
    var CONNECTOR_CATEGORIES = ['ticketing', 'knowledge', 'crm'];
    var MS_TEAMS_HOST_SUFFIXES = [
        '.logic.azure.com',
        '.environment.api.powerplatform.com',
        '.webhook.office.com'
    ];

    function collapse_ws(value) {
        return String(value === undefined || value === null ? '' : value).replace(/\s+/g, ' ').trim();
    }

    function trim_str(value) {
        return String(value === undefined || value === null ? '' : value).trim();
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
    // = 1. Safe URL & Hostname Checks         =
    // =========================================

    function safe_external_url(url) {
        var clean = trim_str(url);
        if (!clean) return '';
        if (/^(?:https?:\/\/|\/(?!\/))/i.test(clean)) return clean;
        return '';
    }

    function safe_calendar_url(url) {
        var clean = trim_str(url);
        if (!clean) return '';
        if (/^(?:https|webcal):\/\/[^\s"'<>]+$/i.test(clean)) return clean;
        return '';
    }

    function extract_https_host(url) {
        var match = /^https:\/\/([^/:?#]+)/i.exec(trim_str(url));
        return match ? match[1].toLowerCase() : '';
    }

    function is_private_or_local_host(host) {
        if (!host) return true;
        var h = String(host).toLowerCase();
        if (h === 'localhost' || h === '0.0.0.0' || h === '[::1]' || h === '::1') return true;
        if (h.indexOf('.') === -1) return true;
        if (/\.local$|\.internal$|\.localhost$/i.test(h)) return true;
        if (/^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(h)) return true;
        if (/^10\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(h)) return true;
        if (/^192\.168\.\d{1,3}\.\d{1,3}$/.test(h)) return true;
        if (/^169\.254\.\d{1,3}\.\d{1,3}$/.test(h)) return true;
        var rfc1918 = /^172\.(\d{1,3})\.\d{1,3}\.\d{1,3}$/.exec(h);
        if (rfc1918) {
            var second = parseInt(rfc1918[1], 10);
            if (second >= 16 && second <= 31) return true;
        }
        return false;
    }

    function is_public_https_url(url, max_len) {
        var clean = trim_str(url);
        var limit = max_len || MAX_HOOK_URL_LENGTH;
        if (!clean || clean.length > limit) return false;
        if (!/^https:\/\/[^\s"'<>]+$/i.test(clean)) return false;
        var host = extract_https_host(clean);
        if (is_private_or_local_host(host)) return false;
        return true;
    }

    function is_ms_teams_webhook_url(url) {
        if (!is_public_https_url(url, MAX_HOOK_URL_LENGTH)) return false;
        var host = extract_https_host(url);
        for (var i = 0; i < MS_TEAMS_HOST_SUFFIXES.length; i++) {
            var suffix = MS_TEAMS_HOST_SUFFIXES[i];
            if (host.length > suffix.length && host.slice(-suffix.length) === suffix) {
                return true;
            }
        }
        return false;
    }

    // =========================================
    // = 2. Metadata & Choices                 =
    // =========================================

    function api_key_scope_choices() {
        return [
            {
                value: 'read',
                label: gettext('Read'),
                hint: gettext('List folders, stories, search archive, coverage, and polling triggers')
            },
            {
                value: 'triage',
                label: gettext('Read & Triage'),
                hint: gettext('Includes read plus claim, status, must read, and team comments')
            },
            {
                value: 'write',
                label: gettext('Read, Triage & Write'),
                hint: gettext('Includes triage plus automation hooks and connector actions')
            }
        ];
    }

    // team_integrations.js: matches apps/team/api_keys.py _normalize_scopes canonical expansion.
    function expand_scopes(raw_scopes) {
        var list = [];
        if (typeof raw_scopes === 'string') {
            list = raw_scopes.split(',');
        } else if (Array.isArray(raw_scopes)) {
            list = raw_scopes;
        }
        var top = 0;
        for (var i = 0; i < list.length; i++) {
            var key = trim_str(list[i]).toLowerCase();
            if (SCOPE_RANK[key] && SCOPE_RANK[key] > top) {
                top = SCOPE_RANK[key];
            }
        }
        if (!top) return ['read'];
        var out = [];
        for (var j = 0; j < API_KEY_SCOPES.length; j++) {
            var s = API_KEY_SCOPES[j];
            if (SCOPE_RANK[s] <= top) out.push(s);
        }
        return out;
    }

    function highest_scope(scopes) {
        var expanded = expand_scopes(scopes);
        return expanded[expanded.length - 1] || 'read';
    }

    function scope_label(scope_or_list) {
        var top = Array.isArray(scope_or_list) ? highest_scope(scope_or_list) : trim_str(scope_or_list).toLowerCase();
        if (top === 'write') return gettext('Read, Triage & Write');
        if (top === 'triage') return gettext('Read & Triage');
        return gettext('Read');
    }

    // team_integrations.js: fallback provider specs matching apps/team/connectors.py CONNECTOR_PROVIDERS;
    // server-provided connector_providers always takes precedence when loaded.
    function default_connector_providers() {
        return [
            {
                provider: 'jira',
                label: gettext('Jira'),
                category: 'ticketing',
                config_fields: [
                    { key: 'site_url', label: gettext('Jira Site URL'), placeholder: 'https://your-org.atlassian.net', required: true },
                    { key: 'email', label: gettext('Atlassian Email'), placeholder: 'bot@company.com', required: true },
                    { key: 'project_key', label: gettext('Project Key'), placeholder: 'INTEL', required: true },
                    { key: 'issue_type', label: gettext('Issue Type'), placeholder: gettext('Task'), required: false }
                ],
                secret_fields: [
                    { key: 'api_token', label: gettext('API Token'), placeholder: gettext('Atlassian API token'), required: true }
                ]
            },
            {
                provider: 'linear',
                label: gettext('Linear'),
                category: 'ticketing',
                config_fields: [
                    { key: 'team_id', label: gettext('Linear Team ID'), placeholder: gettext('UUID of Linear team'), required: true }
                ],
                secret_fields: [
                    { key: 'api_key', label: gettext('API Key'), placeholder: 'lin_api_...', required: true }
                ]
            },
            {
                provider: 'asana',
                label: gettext('Asana'),
                category: 'ticketing',
                config_fields: [
                    { key: 'project_gid', label: gettext('Project GID'), placeholder: '1200000000000', required: true }
                ],
                secret_fields: [
                    { key: 'access_token', label: gettext('Personal Access Token'), placeholder: gettext('Asana PAT'), required: true }
                ]
            },
            {
                provider: 'trello',
                label: gettext('Trello'),
                category: 'ticketing',
                config_fields: [
                    { key: 'list_id', label: gettext('List ID'), placeholder: gettext('Trello list ID'), required: true }
                ],
                secret_fields: [
                    { key: 'api_key', label: gettext('API Key'), placeholder: gettext('Trello API key'), required: true },
                    { key: 'token', label: gettext('API Token'), placeholder: gettext('Trello token'), required: true }
                ]
            },
            {
                provider: 'notion',
                label: gettext('Notion'),
                category: 'knowledge',
                config_fields: [
                    { key: 'database_id', label: gettext('Database ID'), placeholder: gettext('Notion database UUID'), required: true },
                    { key: 'title_property', label: gettext('Title Property'), placeholder: gettext('Name'), required: false }
                ],
                secret_fields: [
                    { key: 'api_token', label: gettext('Internal Integration Token'), placeholder: 'secret_...', required: true }
                ]
            },
            {
                provider: 'google_sheets',
                label: gettext('Google Sheets'),
                category: 'knowledge',
                config_fields: [
                    { key: 'spreadsheet_id', label: gettext('Spreadsheet ID (optional if using webhook)'), placeholder: '1BxiMVs0XRA...', required: false },
                    { key: 'sheet_name', label: gettext('Sheet Name'), placeholder: gettext('Sheet1'), required: false }
                ],
                secret_fields: [
                    { key: 'webhook_url', label: gettext('Apps Script / Webhook URL (or leave blank to use Access Token)'), placeholder: 'https://script.google.com/macros/s/.../exec', required: false },
                    { key: 'access_token', label: gettext('Google OAuth Access Token (optional)'), placeholder: 'ya29...', required: false }
                ]
            },
            {
                provider: 'salesforce',
                label: gettext('Salesforce'),
                category: 'crm',
                config_fields: [
                    { key: 'instance_url', label: gettext('Instance URL'), placeholder: 'https://your-org.my.salesforce.com', required: true },
                    { key: 'object_type', label: gettext('Object Type (Task, Case, or Note)'), placeholder: gettext('Task'), required: false }
                ],
                secret_fields: [
                    { key: 'access_token', label: gettext('Access Token'), placeholder: gettext('Salesforce Bearer token'), required: true }
                ]
            },
            {
                provider: 'hubspot',
                label: gettext('HubSpot'),
                category: 'crm',
                config_fields: [
                    { key: 'association_note', label: gettext('Default Tag / Prefix'), placeholder: gettext('Competitive Intel'), required: false }
                ],
                secret_fields: [
                    { key: 'access_token', label: gettext('Private App Token'), placeholder: 'pat-na1-...', required: true }
                ]
            }
        ];
    }

    function resolved_connector_providers(server_providers) {
        return (Array.isArray(server_providers) && server_providers.length)
            ? server_providers
            : default_connector_providers();
    }

    function connector_provider_meta(provider, server_providers) {
        var key = trim_str(provider).toLowerCase();
        var list = resolved_connector_providers(server_providers);
        for (var i = 0; i < list.length; i++) {
            if (list[i] && list[i].provider === key) return list[i];
        }
        return null;
    }

    function connector_category_label(category) {
        var key = trim_str(category).toLowerCase();
        if (key === 'ticketing') return gettext('Ticketing');
        if (key === 'knowledge') return gettext('Docs & Knowledge');
        if (key === 'crm') return gettext('CRM');
        return gettext('Other');
    }

    function default_hook_platforms() {
        return [
            { value: 'zapier', label: gettext('Zapier') },
            { value: 'ifttt', label: gettext('IFTTT') },
            { value: 'n8n', label: gettext('n8n') },
            { value: 'custom', label: gettext('Custom') }
        ];
    }

    function resolved_hook_platforms(server_platforms) {
        return (Array.isArray(server_platforms) && server_platforms.length)
            ? server_platforms
            : default_hook_platforms();
    }

    function default_hook_events() {
        return [
            { value: 'new_story', label: gettext('New story') },
            { value: 'focus_story', label: gettext('Focus story') },
            { value: 'story_claimed', label: gettext('Story claimed') },
            { value: 'story_flagged', label: gettext('Story flagged') },
            { value: 'story_saved', label: gettext('Story saved') }
        ];
    }

    function resolved_hook_events(server_events) {
        return (Array.isArray(server_events) && server_events.length)
            ? server_events
            : default_hook_events();
    }

    function hook_platform_label(platform, server_platforms) {
        var key = trim_str(platform).toLowerCase();
        var list = resolved_hook_platforms(server_platforms);
        for (var i = 0; i < list.length; i++) {
            if (list[i] && list[i].value === key) return list[i].label;
        }
        return platform || gettext('Custom');
    }

    function hook_event_label(event, server_events) {
        var key = trim_str(event).toLowerCase();
        var list = resolved_hook_events(server_events);
        for (var i = 0; i < list.length; i++) {
            if (list[i] && list[i].value === key) return list[i].label;
        }
        return event || gettext('New story');
    }

    function folder_options_from_listing(listing) {
        var raw = (listing && Array.isArray(listing.folders)) ? listing.folders : [];
        var out = [];
        for (var i = 0; i < raw.length; i++) {
            var f = raw[i];
            if (!f || !f.id) continue;
            var title = (Array.isArray(f.path) && f.path.length) ? f.path.join(' / ') : (f.title || ('#' + f.id));
            out.push({ id: parseInt(f.id, 10), title: title });
        }
        return out;
    }

    // =========================================
    // = 3. Validators & Payload Builders      =
    // =========================================

    function validate_api_key(draft, existing_keys) {
        draft = draft || {};
        var name = collapse_ws(draft.name);
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Give this Team API key a name.') };
        }
        if (name.length > MAX_NAME_LENGTH) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(gettext('API key names can be at most %(max)s characters.'), { max: MAX_NAME_LENGTH }, true)
            };
        }
        var existing = Array.isArray(existing_keys) ? existing_keys : [];
        if (existing.length >= MAX_API_KEYS_PER_TEAM) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(
                    gettext('A team can have at most %(max)s active API keys. Revoke one first.'),
                    { max: MAX_API_KEYS_PER_TEAM },
                    true
                )
            };
        }
        var raw_scopes = draft.scopes !== undefined ? draft.scopes : (draft.scope || 'read');
        var scopes = expand_scopes(raw_scopes);
        var folder_ids = normalize_id_list(draft.folder_ids);
        return {
            valid: true,
            normalized: {
                name: name,
                scopes: scopes,
                folder_ids: folder_ids
            }
        };
    }

    function build_api_key_payload(normalized) {
        normalized = normalized || {};
        return {
            name: normalized.name || '',
            scopes: expand_scopes(normalized.scopes),
            folder_ids: normalize_id_list(normalized.folder_ids)
        };
    }

    function validate_connector(draft, server_providers, existing_connectors) {
        draft = draft || {};
        var provider = trim_str(draft.provider).toLowerCase();
        var spec = connector_provider_meta(provider, server_providers);
        if (!spec) {
            return { valid: false, field: 'provider', error: gettext('Choose a supported integration provider.') };
        }
        var name = collapse_ws(draft.name);
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Give this connector a name.') };
        }
        if (name.length > MAX_NAME_LENGTH) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(gettext('Connector names can be at most %(max)s characters.'), { max: MAX_NAME_LENGTH }, true)
            };
        }
        var connector_id = draft.connector_id || draft.id || null;
        var existing = Array.isArray(existing_connectors) ? existing_connectors : [];
        if (!connector_id && existing.length >= MAX_CONNECTORS_PER_TEAM) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(
                    gettext('A team can have at most %(max)s connectors. Delete one first.'),
                    { max: MAX_CONNECTORS_PER_TEAM },
                    true
                )
            };
        }

        var raw_config = (draft.config && typeof draft.config === 'object') ? draft.config : {};
        var raw_creds = (draft.credentials && typeof draft.credentials === 'object') ? draft.credentials : {};
        var config_fields = Array.isArray(spec.config_fields) ? spec.config_fields : [];
        var secret_fields = Array.isArray(spec.secret_fields) ? spec.secret_fields : [];

        var clean_config = {};
        for (var i = 0; i < config_fields.length; i++) {
            var cf = config_fields[i];
            var val = trim_str(raw_config[cf.key]);
            if (val.length > MAX_CONFIG_VALUE_LENGTH) {
                return {
                    valid: false,
                    field: cf.key,
                    error: interpolate(gettext('%(label)s is too long.'), { label: cf.label || cf.key }, true)
                };
            }
            if (cf.required && !val) {
                return {
                    valid: false,
                    field: cf.key,
                    error: interpolate(gettext('Enter %(label)s.'), { label: cf.label || cf.key }, true)
                };
            }
            if ((cf.key === 'site_url' || cf.key === 'instance_url') && val) {
                var clean_url = val.replace(/\/+$/, '');
                if (!is_public_https_url(clean_url, MAX_CONNECTOR_URL_LENGTH)) {
                    return {
                        valid: false,
                        field: cf.key,
                        error: interpolate(
                            gettext('%(label)s must be a public https:// URL.'),
                            { label: cf.label || cf.key },
                            true
                        )
                    };
                }
                val = clean_url;
            }
            if (cf.key === 'object_type' && provider === 'salesforce') {
                val = SALESFORCE_OBJECT_TYPES.indexOf(val) !== -1 ? val : 'Task';
            }
            if (val) {
                clean_config[cf.key] = val;
            }
        }

        var clean_creds = {};
        for (var j = 0; j < secret_fields.length; j++) {
            var sf = secret_fields[j];
            var sval = trim_str(raw_creds[sf.key]);
            if (sval) {
                clean_creds[sf.key] = sval;
            }
        }

        if (provider === 'google_sheets') {
            if (clean_creds.webhook_url) {
                var clean_wh = clean_creds.webhook_url.replace(/\/+$/, '');
                if (!is_public_https_url(clean_wh, MAX_CONNECTOR_URL_LENGTH)) {
                    return {
                        valid: false,
                        field: 'webhook_url',
                        error: gettext('Google Sheets webhook URL must be a public https:// URL.')
                    };
                }
                clean_creds.webhook_url = clean_wh;
            }
            if (!connector_id) {
                if (!clean_creds.webhook_url && !clean_creds.access_token) {
                    return {
                        valid: false,
                        field: 'webhook_url',
                        error: gettext('Enter an Apps Script / Webhook URL or a Google OAuth Access Token.')
                    };
                }
                if (clean_creds.access_token && !clean_creds.webhook_url && !clean_config.spreadsheet_id) {
                    return {
                        valid: false,
                        field: 'spreadsheet_id',
                        error: gettext('Enter a Spreadsheet ID when using a Google OAuth Access Token.')
                    };
                }
            }
        } else if (!connector_id) {
            for (var k = 0; k < secret_fields.length; k++) {
                var req_sf = secret_fields[k];
                if (req_sf.required && !clean_creds[req_sf.key]) {
                    return {
                        valid: false,
                        field: req_sf.key,
                        error: interpolate(gettext('Enter %(label)s.'), { label: req_sf.label || req_sf.key }, true)
                    };
                }
            }
        }

        return {
            valid: true,
            normalized: {
                connector_id: connector_id ? parseInt(connector_id, 10) : null,
                provider: provider,
                name: name,
                enabled: draft.enabled !== false,
                config: clean_config,
                credentials: clean_creds
            }
        };
    }

    function build_connector_payload(normalized) {
        normalized = normalized || {};
        var payload = {
            provider: normalized.provider || '',
            name: normalized.name || '',
            enabled: normalized.enabled !== false,
            config_json: JSON.stringify(normalized.config || {}),
            credentials_json: JSON.stringify(normalized.credentials || {})
        };
        if (normalized.connector_id) {
            payload.connector_id = normalized.connector_id;
        }
        return payload;
    }

    function validate_automation_hook(draft, server_platforms, server_events, existing_hooks) {
        draft = draft || {};
        var platforms = resolved_hook_platforms(server_platforms);
        var events = resolved_hook_events(server_events);
        var platform = trim_str(draft.platform || 'zapier').toLowerCase();
        var valid_platform = false;
        for (var i = 0; i < platforms.length; i++) {
            if (platforms[i] && platforms[i].value === platform) {
                valid_platform = true;
                break;
            }
        }
        if (!valid_platform) {
            return { valid: false, field: 'platform', error: gettext('Choose Zapier, IFTTT, n8n, or Custom.') };
        }
        var event = trim_str(draft.event || 'new_story').toLowerCase();
        var valid_event = false;
        for (var j = 0; j < events.length; j++) {
            if (events[j] && events[j].value === event) {
                valid_event = true;
                break;
            }
        }
        if (!valid_event) {
            return { valid: false, field: 'event', error: gettext('Choose a valid automation trigger event.') };
        }
        var target_url = trim_str(draft.target_url);
        if (!is_public_https_url(target_url, MAX_HOOK_URL_LENGTH)) {
            return {
                valid: false,
                field: 'target_url',
                error: gettext('Enter a public https:// webhook URL (up to 764 characters).')
            };
        }
        var name = collapse_ws(draft.name);
        if (name.length > MAX_NAME_LENGTH) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(gettext('Hook names can be at most %(max)s characters.'), { max: MAX_NAME_LENGTH }, true)
            };
        }
        var existing = Array.isArray(existing_hooks) ? existing_hooks : [];
        if (existing.length >= MAX_HOOKS_PER_TEAM) {
            return {
                valid: false,
                field: 'target_url',
                error: interpolate(
                    gettext('A team can have at most %(max)s automation hooks. Remove one first.'),
                    { max: MAX_HOOKS_PER_TEAM },
                    true
                )
            };
        }
        var folder_id = '';
        if (draft.folder_id !== undefined && draft.folder_id !== null && String(draft.folder_id).trim() !== '') {
            var fid = parseInt(draft.folder_id, 10);
            if (!isNaN(fid) && fid > 0) folder_id = fid;
        }
        return {
            valid: true,
            normalized: {
                platform: platform,
                event: event,
                target_url: target_url,
                folder_id: folder_id,
                name: name
            }
        };
    }

    function build_automation_hook_payload(normalized) {
        normalized = normalized || {};
        var payload = {
            platform: normalized.platform || 'zapier',
            event: normalized.event || 'new_story',
            target_url: normalized.target_url || '',
            name: normalized.name || ''
        };
        if (normalized.folder_id) {
            payload.folder_id = normalized.folder_id;
        }
        return payload;
    }

    function validate_ms_teams_channel(draft) {
        draft = draft || {};
        var name = collapse_ws(draft.name);
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Give this Microsoft Teams channel a name.') };
        }
        if (name.length > MAX_NAME_LENGTH) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(gettext('Channel names can be at most %(max)s characters.'), { max: MAX_NAME_LENGTH }, true)
            };
        }
        var address = trim_str(draft.address);
        if (!is_ms_teams_webhook_url(address)) {
            return {
                valid: false,
                field: 'address',
                error: gettext('Enter a Microsoft Teams Power Automate Workflows HTTPS URL (*.logic.azure.com, *.environment.api.powerplatform.com, or *.webhook.office.com).')
            };
        }
        var channel_label = collapse_ws(draft.channel_label);
        if (channel_label.length > MAX_NAME_LENGTH) {
            return {
                valid: false,
                field: 'channel_label',
                error: interpolate(gettext('Channel label can be at most %(max)s characters.'), { max: MAX_NAME_LENGTH }, true)
            };
        }
        return {
            valid: true,
            normalized: {
                kind: 'ms_teams',
                name: name,
                address: address,
                channel_label: channel_label
            }
        };
    }

    function build_ms_teams_payload(normalized) {
        normalized = normalized || {};
        var payload = {
            kind: 'ms_teams',
            name: normalized.name || '',
            address: normalized.address || ''
        };
        if (normalized.channel_label) {
            payload.channel_label = normalized.channel_label;
        }
        return payload;
    }

    function validate_story_push(connector_id, story_hash, note) {
        var cid = parseInt(connector_id, 10);
        if (isNaN(cid) || cid <= 0) {
            return { valid: false, field: 'connector_id', error: gettext('Choose a connector first.') };
        }
        var sh = trim_str(story_hash);
        if (!sh) {
            return { valid: false, field: 'story_hash', error: gettext('Select a team story to send.') };
        }
        var clean_note = trim_str(note);
        if (clean_note.length > MAX_PUSH_NOTE_LENGTH) {
            return {
                valid: false,
                field: 'note',
                error: interpolate(gettext('Notes can be at most %(max)s characters.'), { max: MAX_PUSH_NOTE_LENGTH }, true)
            };
        }
        return {
            valid: true,
            normalized: {
                connector_id: cid,
                story_hash: sh,
                note: clean_note
            }
        };
    }

    // =========================================
    // = 4. Status Badges & Formatting         =
    // =========================================

    function enabled_connectors(connectors) {
        if (!Array.isArray(connectors)) return [];
        var out = [];
        for (var i = 0; i < connectors.length; i++) {
            if (connectors[i] && connectors[i].enabled !== false) {
                out.push(connectors[i]);
            }
        }
        return out;
    }

    function connector_status_badge(connector) {
        connector = connector || {};
        if (connector.enabled === false) {
            return { status: 'paused', label: gettext('Paused'), tone: 'quiet' };
        }
        var last = trim_str(connector.last_status).toLowerCase();
        if (last === 'ok') {
            return { status: 'ok', label: gettext('Healthy'), tone: 'good' };
        }
        if (last === 'error') {
            return { status: 'error', label: gettext('Last push failed'), tone: 'bad' };
        }
        return { status: 'ready', label: gettext('Ready'), tone: 'info' };
    }

    function push_status_badge(push) {
        var st = trim_str(push && push.status).toLowerCase();
        if (st === 'ok') {
            return { status: 'ok', label: gettext('Sent'), tone: 'good' };
        }
        return { status: 'error', label: gettext('Failed'), tone: 'bad' };
    }

    function channel_status_badge(status) {
        var key = trim_str(status).toLowerCase();
        if (key === 'active') return { status: 'active', label: gettext('Active'), tone: 'good' };
        if (key === 'paused') return { status: 'paused', label: gettext('Paused'), tone: 'warn' };
        if (key === 'failing') return { status: 'failing', label: gettext('Failing'), tone: 'bad' };
        return { status: key || 'active', label: status || gettext('Active'), tone: 'quiet' };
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

    function connector_privacy_notice() {
        return gettext('API tokens and secrets are encrypted at rest and write-only. Leave secret fields blank when editing to keep the saved credentials.');
    }

    function api_key_once_notice() {
        return gettext('Copy this Team API key now — for security it is shown only once and clears when you leave this tab or close the dialog.');
    }

    function ms_teams_manifest_url(team_id, server_url) {
        var safe = safe_external_url(server_url);
        if (safe) return safe;
        if (!team_id) return '';
        return '/team/integrations/ms_teams/manifest?team_id=' + encodeURIComponent(String(team_id));
    }

    return {
        MAX_API_KEYS_PER_TEAM: MAX_API_KEYS_PER_TEAM,
        MAX_CONNECTORS_PER_TEAM: MAX_CONNECTORS_PER_TEAM,
        MAX_HOOKS_PER_TEAM: MAX_HOOKS_PER_TEAM,
        MAX_NAME_LENGTH: MAX_NAME_LENGTH,
        MAX_HOOK_URL_LENGTH: MAX_HOOK_URL_LENGTH,
        MAX_CONNECTOR_URL_LENGTH: MAX_CONNECTOR_URL_LENGTH,
        MAX_CONFIG_VALUE_LENGTH: MAX_CONFIG_VALUE_LENGTH,
        MAX_PUSH_NOTE_LENGTH: MAX_PUSH_NOTE_LENGTH,
        API_KEY_SCOPES: API_KEY_SCOPES,
        SALESFORCE_OBJECT_TYPES: SALESFORCE_OBJECT_TYPES,
        CONNECTOR_CATEGORIES: CONNECTOR_CATEGORIES,
        MS_TEAMS_HOST_SUFFIXES: MS_TEAMS_HOST_SUFFIXES,
        normalize_id_list: normalize_id_list,
        toggle_id: toggle_id,
        safe_external_url: safe_external_url,
        safe_calendar_url: safe_calendar_url,
        is_public_https_url: is_public_https_url,
        is_ms_teams_webhook_url: is_ms_teams_webhook_url,
        api_key_scope_choices: api_key_scope_choices,
        expand_scopes: expand_scopes,
        highest_scope: highest_scope,
        scope_label: scope_label,
        default_connector_providers: default_connector_providers,
        resolved_connector_providers: resolved_connector_providers,
        connector_provider_meta: connector_provider_meta,
        connector_category_label: connector_category_label,
        default_hook_platforms: default_hook_platforms,
        resolved_hook_platforms: resolved_hook_platforms,
        default_hook_events: default_hook_events,
        resolved_hook_events: resolved_hook_events,
        hook_platform_label: hook_platform_label,
        hook_event_label: hook_event_label,
        folder_options_from_listing: folder_options_from_listing,
        validate_api_key: validate_api_key,
        build_api_key_payload: build_api_key_payload,
        validate_connector: validate_connector,
        build_connector_payload: build_connector_payload,
        validate_automation_hook: validate_automation_hook,
        build_automation_hook_payload: build_automation_hook_payload,
        validate_ms_teams_channel: validate_ms_teams_channel,
        build_ms_teams_payload: build_ms_teams_payload,
        validate_story_push: validate_story_push,
        enabled_connectors: enabled_connectors,
        connector_status_badge: connector_status_badge,
        push_status_badge: push_status_badge,
        channel_status_badge: channel_status_badge,
        format_epoch_day: format_epoch_day,
        connector_privacy_notice: connector_privacy_notice,
        api_key_once_notice: api_key_once_notice,
        ms_teams_manifest_url: ms_teams_manifest_url
    };
});
