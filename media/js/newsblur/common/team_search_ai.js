// team_search_ai.js: pure rules, validation, XSS-safe HTML sanitization, metadata, and formatters for
// Step 22 (Search and AI, Section 16): Shared AI Prompt Filters (MClassifierPrompt), Ask AI across a team
// folder, Team-cached Story Translation, Unified Team Archive Search & Shared Saved Searches, Company/Person/
// Topic Entity Trackers, Pooled AI & Listen Usage Breakdown, and Bring Your Own AI Key (BYOK).
// Kept free of the DOM so node/tests/team_search_ai.test.js can test every rule directly.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_search_ai = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_search_ai.js: limits matching apps/team/prompt_filters.py, folder_ask.py, search_trackers.py, and ai_keys.py.
    var MAX_PROMPT_LENGTH = 500;
    var MAX_PROMPTS_PER_FOLDER = 25;
    var PROMPT_TYPES = ['focus', 'hidden'];

    var MAX_QUESTION_CHARS = 1000;
    var ASK_DAYS_CHOICES = [7, 14, 30];
    var USAGE_DAYS_CHOICES = [7, 30, 90];
    var TRACKER_MATCH_DAYS_CHOICES = [7, 30, 90];

    var MAX_SAVED_SEARCHES = 100;
    var MAX_SAVED_SEARCH_NAME = 120;
    var MAX_SAVED_SEARCH_QUERY = 300;

    var MAX_ENTITY_TRACKERS = 100;
    var MAX_ENTITY_NAME = 120;
    var MAX_ENTITY_NOTES = 1000;
    var MAX_ALIASES_PER_ENTITY = 20;
    var MAX_ALIAS_LENGTH = 80;
    var ENTITY_KINDS = ['company', 'person', 'topic'];

    var MIN_AI_KEY_LENGTH = 12;
    var MAX_AI_KEY_LENGTH = 512;
    var MAX_AI_KEY_LABEL = 80;

    // team_search_ai.js: 20 languages matching apps/team/folder_ask.py SUPPORTED_LANGUAGES.
    var SUPPORTED_LANGUAGES = [
        { code: 'en', name: 'English' },
        { code: 'es', name: 'Spanish' },
        { code: 'fr', name: 'French' },
        { code: 'de', name: 'German' },
        { code: 'pt', name: 'Portuguese' },
        { code: 'it', name: 'Italian' },
        { code: 'ja', name: 'Japanese' },
        { code: 'ko', name: 'Korean' },
        { code: 'zh-Hans', name: 'Chinese (Simplified)' },
        { code: 'zh-Hant', name: 'Chinese (Traditional)' },
        { code: 'ar', name: 'Arabic' },
        { code: 'ru', name: 'Russian' },
        { code: 'hi', name: 'Hindi' },
        { code: 'nl', name: 'Dutch' },
        { code: 'sv', name: 'Swedish' },
        { code: 'pl', name: 'Polish' },
        { code: 'tr', name: 'Turkish' },
        { code: 'uk', name: 'Ukrainian' },
        { code: 'he', name: 'Hebrew' },
        { code: 'id', name: 'Indonesian' }
    ];

    // team_search_ai.js: BYOK provider metadata matching apps/team/ai_keys.py PROVIDER_META.
    var AI_PROVIDERS = [
        {
            provider: 'anthropic',
            display_name: 'Anthropic',
            default_model: 'claude-haiku-4-5',
            prefixes: ['sk-ant-'],
            key_example: 'sk-ant-...'
        },
        {
            provider: 'openai',
            display_name: 'OpenAI',
            default_model: 'gpt-4o-mini',
            prefixes: ['sk-'],
            key_example: 'sk-...'
        },
        {
            provider: 'google',
            display_name: 'Google Gemini',
            default_model: 'gemini-2.0-flash',
            prefixes: ['AIza'],
            key_example: 'AIza...'
        },
        {
            provider: 'xai',
            display_name: 'xAI',
            default_model: 'grok-3-mini',
            prefixes: ['xai-'],
            key_example: 'xai-...'
        }
    ];

    var AI_PROVIDER_MAP = {};
    for (var p_idx = 0; p_idx < AI_PROVIDERS.length; p_idx++) {
        AI_PROVIDER_MAP[AI_PROVIDERS[p_idx].provider] = AI_PROVIDERS[p_idx];
    }

    function collapse_ws(value) {
        return String(value === undefined || value === null ? '' : value).replace(/\s+/g, ' ').trim();
    }

    function is_safe_http_url(raw) {
        var clean = String(raw || '').trim();
        return /^https?:\/\/[^\s"'<>]+$/i.test(clean);
    }

    // =========================================
    // = 1. Shared AI Prompt Filters           =
    // =========================================

    var PROMPT_TYPE_META = {
        focus: {
            key: 'focus',
            glyph: 'focus',
            badge_class: 'NB-team-ai-prompt-focus',
            get label() { return gettext('Focus'); }
        },
        hidden: {
            key: 'hidden',
            glyph: 'eye-slash',
            badge_class: 'NB-team-ai-prompt-hidden',
            get label() { return gettext('Hide'); }
        }
    };

    function prompt_type_meta(classifier_type) {
        var key = String(classifier_type || 'focus').trim().toLowerCase();
        return PROMPT_TYPE_META[key] || PROMPT_TYPE_META.focus;
    }

    function prompt_type_label(classifier_type) {
        return prompt_type_meta(classifier_type).label;
    }

    function validate_prompt_filter(draft) {
        draft = draft || {};
        var raw_fid = draft.folder_id === undefined || draft.folder_id === null ? '' : String(draft.folder_id).trim();
        if (!raw_fid || !/^\d+$/.test(raw_fid)) {
            return { valid: false, field: 'folder_id', error: gettext('Choose a team folder for this AI prompt filter.') };
        }
        var prompt = collapse_ws(draft.prompt);
        if (!prompt) {
            return { valid: false, field: 'prompt', error: gettext('Write an AI prompt describing stories to focus or hide.') };
        }
        if (prompt.length > MAX_PROMPT_LENGTH) {
            return {
                valid: false,
                field: 'prompt',
                error: interpolate(gettext('AI prompt filters can be at most %(max)s characters.'), { max: MAX_PROMPT_LENGTH }, true)
            };
        }
        var ctype = String(draft.classifier_type || 'focus').trim().toLowerCase();
        if (PROMPT_TYPES.indexOf(ctype) === -1) {
            return { valid: false, field: 'classifier_type', error: gettext('Choose Focus or Hide for this AI prompt filter.') };
        }
        return {
            valid: true,
            normalized: {
                folder_id: parseInt(raw_fid, 10),
                prompt: prompt,
                classifier_type: ctype,
                include_images: !!draft.include_images
            }
        };
    }

    // =========================================
    // = 2. Ask AI Across a Team Folder & XSS  =
    // =========================================

    function ask_days_choices() {
        return [
            { value: 7, label: gettext('7 days') },
            { value: 14, label: gettext('14 days') },
            { value: 30, label: gettext('30 days') }
        ];
    }

    function validate_folder_ask(draft) {
        draft = draft || {};
        var question = collapse_ws(draft.question);
        if (!question) {
            return { valid: false, field: 'question', error: gettext('Ask a question about recent stories in this folder.') };
        }
        if (question.length > MAX_QUESTION_CHARS) {
            return {
                valid: false,
                field: 'question',
                error: interpolate(gettext('Questions can be at most %(max)s characters.'), { max: MAX_QUESTION_CHARS }, true)
            };
        }
        var days = parseInt(draft.days === undefined || draft.days === '' ? 7 : draft.days, 10);
        if (isNaN(days) || days < 1 || days > 30) {
            return { valid: false, field: 'days', error: gettext('Choose a 7, 14, or 30 day window.') };
        }
        var folder_id = draft.folder_id !== undefined && draft.folder_id !== null ? String(draft.folder_id).trim() : '';
        return {
            valid: true,
            normalized: {
                question: question,
                folder_id: folder_id,
                days: days
            }
        };
    }

    // team_search_ai.js: strips executable/active elements, inline event handlers, style attributes,
    // srcdoc/formaction, and non-http(s) URLs from AI answers and translated story HTML to prevent XSS.
    function sanitize_ai_html(raw_html) {
        var html = String(raw_html || '');
        if (!html) return '';
        // Remove HTML comments that could hide payloads or break tag matching.
        html = html.replace(/<!--[\s\S]*?-->/g, '');
        // Remove dangerous container tags and their entire contents.
        html = html.replace(
            /<\s*(script|style|iframe|object|embed|svg|math|form|input|button|textarea|select|noscript|template)\b[^>]*>[\s\S]*?<\s*\/\s*\1\s*>/gi,
            ''
        );
        // Remove unclosed/self-closing dangerous tags.
        html = html.replace(
            /<\s*\/?\s*(script|style|iframe|object|embed|svg|math|form|input|button|textarea|select|meta|link|base|noscript|template)\b[^>]*\/?>/gi,
            ''
        );
        // Strip inline event handlers (on*="...", on*='...', on*=value).
        html = html.replace(/\son[a-z0-9_-]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi, '');
        // Strip style, srcdoc, formaction, and xlink:href attributes.
        html = html.replace(/\s(?:style|srcdoc|formaction|xlink:href)\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi, '');
        // Allow only http:// or https:// on href and src attributes.
        html = html.replace(/\s(href|src)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/gi, function (match, attr, d, s, u) {
            var val = (d !== undefined ? d : (s !== undefined ? s : (u || ''))).replace(/[\u0000-\u001F\u007F]+/g, '').trim();
            if (!/^https?:\/\//i.test(val)) {
                return '';
            }
            var safe = val.replace(/"/g, '&quot;');
            if (attr.toLowerCase() === 'href') {
                return ' href="' + safe + '" target="_blank" rel="noopener noreferrer"';
            }
            return ' ' + attr + '="' + safe + '"';
        });
        return html;
    }

    // =========================================
    // = 3. Team Story Translation             =
    // =========================================

    function supported_languages(server_languages) {
        if (Array.isArray(server_languages) && server_languages.length) {
            var out = [];
            for (var i = 0; i < server_languages.length; i++) {
                var item = server_languages[i];
                if (item && item.code) {
                    out.push({ code: String(item.code), name: String(item.name || item.code) });
                }
            }
            if (out.length) return out;
        }
        return SUPPORTED_LANGUAGES.slice();
    }

    function language_name(code, server_languages) {
        var target = String(code || '').trim();
        if (!target) return '';
        var list = supported_languages(server_languages);
        for (var i = 0; i < list.length; i++) {
            if (list[i].code === target) return list[i].name;
        }
        return target;
    }

    function is_supported_language(code, server_languages) {
        var target = String(code || '').trim();
        if (!target) return false;
        var list = supported_languages(server_languages);
        for (var i = 0; i < list.length; i++) {
            if (list[i].code === target) return true;
        }
        return false;
    }

    function validate_translation_request(draft, server_languages) {
        draft = draft || {};
        var story_hash = String(draft.story_hash || '').trim();
        if (!story_hash || story_hash.length > 64) {
            return { valid: false, field: 'story_hash', error: gettext('Pick a team story or enter a story hash to translate.') };
        }
        var target_language = String(draft.target_language || '').trim();
        if (!is_supported_language(target_language, server_languages)) {
            return { valid: false, field: 'target_language', error: gettext('Choose one of the supported languages for translation.') };
        }
        var feed_id = draft.feed_id !== undefined && draft.feed_id !== null ? String(draft.feed_id).trim() : '';
        return {
            valid: true,
            normalized: {
                story_hash: story_hash,
                target_language: target_language,
                feed_id: feed_id,
                force: !!draft.force
            }
        };
    }

    // =========================================
    // = 4. Archive Search & Saved Searches    =
    // =========================================

    function search_days_choices() {
        return [
            { value: '', label: gettext('All time') },
            { value: '7', label: gettext('Past 7 days') },
            { value: '30', label: gettext('Past 30 days') },
            { value: '90', label: gettext('Past 90 days') },
            { value: '365', label: gettext('Past year') }
        ];
    }

    function archive_privacy_notice() {
        return gettext('Searches cover only this team\'s visible folders and transcripts. Personal private subscriptions are never searched or exposed.');
    }

    function validate_saved_search(draft) {
        draft = draft || {};
        var name = collapse_ws(draft.name);
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Give this saved search a name.') };
        }
        if (name.length > MAX_SAVED_SEARCH_NAME) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(gettext('Saved search names can be at most %(max)s characters.'), { max: MAX_SAVED_SEARCH_NAME }, true)
            };
        }
        var query = collapse_ws(draft.query);
        if (!query) {
            return { valid: false, field: 'query', error: gettext('Enter a search query to save.') };
        }
        if (query.length > MAX_SAVED_SEARCH_QUERY) {
            return {
                valid: false,
                field: 'query',
                error: interpolate(gettext('Search queries can be at most %(max)s characters.'), { max: MAX_SAVED_SEARCH_QUERY }, true)
            };
        }
        var folder_id = draft.folder_id !== undefined && draft.folder_id !== null ? String(draft.folder_id).trim() : '';
        return {
            valid: true,
            normalized: {
                name: name,
                query: query,
                folder_id: folder_id,
                include_transcripts: draft.include_transcripts !== false,
                pinned: !!draft.pinned
            }
        };
    }

    // team_search_ai.js: splits snippet text into plain and matched parts for safe DOM rendering without innerHTML.
    // Supports both quoted phrases ("zero day") and individual terms.
    function highlight_query_parts(snippet, query) {
        var text = String(snippet || '');
        var clean_query = collapse_ws(query);
        if (!text || !clean_query) {
            return text ? [{ text: text, match: false }] : [];
        }
        var terms = [];
        var seen = {};
        var token_re = /"([^"]+)"|(\S+)/g;
        var m;
        while ((m = token_re.exec(clean_query)) !== null && terms.length < 8) {
            var tok = (m[1] || m[2] || '').trim();
            if (!tok) continue;
            var low = tok.toLowerCase();
            if (!seen[low]) {
                seen[low] = true;
                terms.push(tok);
            }
        }
        if (!terms.length) return [{ text: text, match: false }];
        terms.sort(function (a, b) { return b.length - a.length; });
        var escaped = [];
        for (var i = 0; i < terms.length; i++) {
            escaped.push(terms[i].replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
        }
        var re = new RegExp('(' + escaped.join('|') + ')', 'gi');
        var parts = text.split(re);
        var out = [];
        for (var j = 0; j < parts.length; j++) {
            if (!parts[j]) continue;
            var is_match = false;
            var part_low = parts[j].toLowerCase();
            for (var k = 0; k < terms.length; k++) {
                if (part_low === terms[k].toLowerCase()) {
                    is_match = true;
                    break;
                }
            }
            out.push({ text: parts[j], match: is_match });
        }
        return out;
    }

    // =========================================
    // = 5. Company, Person & Topic Trackers   =
    // =========================================

    var ENTITY_KIND_META = {
        company: {
            key: 'company',
            glyph: 'building',
            badge_class: 'NB-team-ai-entity-company',
            get label() { return gettext('Company'); }
        },
        person: {
            key: 'person',
            glyph: 'personal',
            badge_class: 'NB-team-ai-entity-person',
            get label() { return gettext('Person'); }
        },
        topic: {
            key: 'topic',
            glyph: 'tag',
            badge_class: 'NB-team-ai-entity-topic',
            get label() { return gettext('Topic'); }
        }
    };

    function entity_kind_meta(kind) {
        var key = String(kind || 'company').trim().toLowerCase();
        return ENTITY_KIND_META[key] || ENTITY_KIND_META.company;
    }

    function entity_kind_label(kind) {
        return entity_kind_meta(kind).label;
    }

    function entity_kind_choices() {
        return [
            ENTITY_KIND_META.company,
            ENTITY_KIND_META.person,
            ENTITY_KIND_META.topic
        ];
    }

    // team_search_ai.js: mirrors apps/team/search_trackers.py _parse_aliases (comma/semicolon/newline split,
    // whitespace collapsed, <=80 chars each, case-insensitive deduplication, max 20 aliases).
    function parse_entity_aliases(raw_aliases) {
        var parts = [];
        if (typeof raw_aliases === 'string') {
            parts = raw_aliases.split(/[,;\r\n]+/);
        } else if (Array.isArray(raw_aliases)) {
            parts = raw_aliases;
        }
        var out = [];
        var seen = {};
        for (var i = 0; i < parts.length; i++) {
            var clean = collapse_ws(parts[i]).slice(0, MAX_ALIAS_LENGTH);
            if (!clean) continue;
            var low = clean.toLowerCase();
            if (!seen[low]) {
                seen[low] = true;
                out.push(clean);
            }
            if (out.length >= MAX_ALIASES_PER_ENTITY) break;
        }
        return out;
    }

    function format_entity_aliases(aliases) {
        if (!Array.isArray(aliases) || !aliases.length) return '';
        return aliases.join(', ');
    }

    function validate_entity_tracker(draft) {
        draft = draft || {};
        var name = collapse_ws(draft.name);
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Enter a company, person, or topic name to track.') };
        }
        if (name.length > MAX_ENTITY_NAME) {
            return {
                valid: false,
                field: 'name',
                error: interpolate(gettext('Tracker names can be at most %(max)s characters.'), { max: MAX_ENTITY_NAME }, true)
            };
        }
        var kind = String(draft.kind || 'company').trim().toLowerCase();
        if (ENTITY_KINDS.indexOf(kind) === -1) {
            return { valid: false, field: 'kind', error: gettext('Choose Company, Person, or Topic.') };
        }
        var aliases = parse_entity_aliases(draft.aliases);
        var notes = String(draft.notes || '').trim();
        if (notes.length > MAX_ENTITY_NOTES) {
            return {
                valid: false,
                field: 'notes',
                error: interpolate(gettext('Tracker notes can be at most %(max)s characters.'), { max: MAX_ENTITY_NOTES }, true)
            };
        }
        var folder_id = draft.folder_id !== undefined && draft.folder_id !== null ? String(draft.folder_id).trim() : '';
        return {
            valid: true,
            normalized: {
                name: name,
                kind: kind,
                aliases: aliases,
                aliases_text: format_entity_aliases(aliases),
                notes: notes,
                folder_id: folder_id,
                enabled: draft.enabled !== false
            }
        };
    }

    // =========================================
    // = 6. Pooled AI & Listen Usage Format    =
    // =========================================

    function usage_days_choices() {
        return [
            { value: 7, label: gettext('7 days') },
            { value: 30, label: gettext('30 days') },
            { value: 90, label: gettext('90 days') }
        ];
    }

    // team_search_ai.js: mirrors apps/team/usage_breakdown.py _format_hours_minutes.
    function format_duration(seconds) {
        var num = Number(seconds);
        if (!isFinite(num) || num <= 0) return '0m';
        var total_mins = Math.round(num / 60);
        var hours = Math.floor(total_mins / 60);
        var mins = total_mins % 60;
        if (hours > 0) {
            return hours + 'h ' + mins + 'm';
        }
        return mins + 'm';
    }

    function format_usd(amount) {
        var num = Number(amount);
        if (!isFinite(num) || num <= 0) return '$0.00';
        if (num < 0.01) {
            return '$' + num.toFixed(4);
        }
        return '$' + num.toFixed(2);
    }

    function format_tokens(count) {
        var num = Number(count);
        if (!isFinite(num) || num <= 0) return '0';
        var rounded = Math.round(num);
        if (rounded >= 1000000) {
            var m = rounded / 1000000;
            return (m >= 10 ? m.toFixed(1) : m.toFixed(2)).replace(/\.?0+$/, '') + 'M';
        }
        if (rounded >= 1000) {
            var k = rounded / 1000;
            return (k >= 100 ? Math.round(k) : Number(k.toFixed(1))) + 'K';
        }
        return String(rounded);
    }

    function format_pct(pct) {
        var num = Number(pct);
        if (!isFinite(num) || num <= 0) return '0%';
        var rounded = Math.round(num * 10) / 10;
        if (Math.floor(rounded) === rounded) return rounded + '%';
        return rounded.toFixed(1) + '%';
    }

    function usage_feature_label(feature) {
        var key = String(feature || '').trim().toLowerCase();
        var map = {
            team_ask: gettext('Folder Ask AI'),
            team_translate: gettext('Story translation'),
            ask_ai: gettext('Ask AI'),
            briefing: gettext('Daily briefing'),
            team_briefing: gettext('Team briefing'),
            classifier: gettext('AI prompt filters'),
            describe: gettext('Describe feeds'),
            transcription: gettext('Transcriptions')
        };
        if (map[key]) return map[key];
        if (!key) return gettext('Other');
        return key.replace(/_/g, ' ').replace(/\b[a-z]/g, function (c) { return c.toUpperCase(); });
    }

    // =========================================
    // = 7. Bring Your Own AI Key (BYOK)       =
    // =========================================

    function provider_meta(provider) {
        var key = String(provider || '').trim().toLowerCase();
        return AI_PROVIDER_MAP[key] || null;
    }

    function provider_list(server_providers) {
        if (Array.isArray(server_providers) && server_providers.length) {
            var out = [];
            for (var i = 0; i < server_providers.length; i++) {
                var item = server_providers[i];
                if (!item || !item.provider) continue;
                var local = AI_PROVIDER_MAP[item.provider] || {};
                out.push({
                    provider: String(item.provider),
                    display_name: String(item.display_name || local.display_name || item.provider),
                    default_model: String(item.default_model || local.default_model || ''),
                    prefixes: local.prefixes || [],
                    key_example: local.key_example || ''
                });
            }
            if (out.length) return out;
        }
        return AI_PROVIDERS.slice();
    }

    function byok_privacy_notice() {
        return gettext('API keys are encrypted at rest and write-only. Once saved, the full key is never shown again — only a masked hint is kept.');
    }

    // team_search_ai.js: mirrors apps/team/ai_keys.py mask_key_hint.
    function mask_key_hint(raw_key) {
        var clean = String(raw_key || '').trim();
        if (clean.length <= 10) return '••••';
        return clean.slice(0, 6) + '...' + clean.slice(-4);
    }

    function key_matches_provider_prefix(provider, raw_key) {
        var meta = provider_meta(provider);
        var clean = String(raw_key || '').trim();
        if (!meta || !clean || !meta.prefixes || !meta.prefixes.length) return true;
        for (var i = 0; i < meta.prefixes.length; i++) {
            if (clean.indexOf(meta.prefixes[i]) === 0) return true;
        }
        return false;
    }

    function validate_ai_key(draft, existing_key) {
        draft = draft || {};
        var provider = String(draft.provider || '').trim().toLowerCase();
        var meta = provider_meta(provider);
        if (!meta) {
            return { valid: false, field: 'provider', error: gettext('Choose Anthropic, OpenAI, Google Gemini, or xAI.') };
        }
        var raw_key = String(draft.api_key || '').trim();
        if (!existing_key && !raw_key) {
            return { valid: false, field: 'api_key', error: gettext('Paste an API key to save.') };
        }
        if (raw_key) {
            if (raw_key.length < MIN_AI_KEY_LENGTH || raw_key.length > MAX_AI_KEY_LENGTH || /\s/.test(raw_key)) {
                return { valid: false, field: 'api_key', error: gettext('API keys must be 12 to 512 characters with no spaces.') };
            }
        }
        var label = collapse_ws(draft.label);
        if (label.length > MAX_AI_KEY_LABEL) {
            return {
                valid: false,
                field: 'label',
                error: interpolate(gettext('Key labels can be at most %(max)s characters.'), { max: MAX_AI_KEY_LABEL }, true)
            };
        }
        var prefix_warning = null;
        if (raw_key && !key_matches_provider_prefix(provider, raw_key)) {
            prefix_warning = interpolate(
                gettext('Most %(provider)s keys start with %(prefix)s. Double-check this key before testing.'),
                { provider: meta.display_name, prefix: meta.prefixes[0] },
                true
            );
        }
        return {
            valid: true,
            prefix_warning: prefix_warning,
            normalized: {
                provider: provider,
                api_key: raw_key,
                label: label,
                enabled: draft.enabled !== false,
                is_default: !!draft.is_default
            }
        };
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

    return {
        MAX_PROMPT_LENGTH: MAX_PROMPT_LENGTH,
        MAX_PROMPTS_PER_FOLDER: MAX_PROMPTS_PER_FOLDER,
        PROMPT_TYPES: PROMPT_TYPES,
        MAX_QUESTION_CHARS: MAX_QUESTION_CHARS,
        ASK_DAYS_CHOICES: ASK_DAYS_CHOICES,
        USAGE_DAYS_CHOICES: USAGE_DAYS_CHOICES,
        TRACKER_MATCH_DAYS_CHOICES: TRACKER_MATCH_DAYS_CHOICES,
        MAX_SAVED_SEARCHES: MAX_SAVED_SEARCHES,
        MAX_SAVED_SEARCH_NAME: MAX_SAVED_SEARCH_NAME,
        MAX_SAVED_SEARCH_QUERY: MAX_SAVED_SEARCH_QUERY,
        MAX_ENTITY_TRACKERS: MAX_ENTITY_TRACKERS,
        MAX_ENTITY_NAME: MAX_ENTITY_NAME,
        MAX_ENTITY_NOTES: MAX_ENTITY_NOTES,
        MAX_ALIASES_PER_ENTITY: MAX_ALIASES_PER_ENTITY,
        MAX_ALIAS_LENGTH: MAX_ALIAS_LENGTH,
        ENTITY_KINDS: ENTITY_KINDS,
        MIN_AI_KEY_LENGTH: MIN_AI_KEY_LENGTH,
        MAX_AI_KEY_LENGTH: MAX_AI_KEY_LENGTH,
        MAX_AI_KEY_LABEL: MAX_AI_KEY_LABEL,
        SUPPORTED_LANGUAGES: SUPPORTED_LANGUAGES,
        AI_PROVIDERS: AI_PROVIDERS,
        PROMPT_TYPE_META: PROMPT_TYPE_META,
        ENTITY_KIND_META: ENTITY_KIND_META,
        is_safe_http_url: is_safe_http_url,
        prompt_type_meta: prompt_type_meta,
        prompt_type_label: prompt_type_label,
        validate_prompt_filter: validate_prompt_filter,
        ask_days_choices: ask_days_choices,
        validate_folder_ask: validate_folder_ask,
        sanitize_ai_html: sanitize_ai_html,
        supported_languages: supported_languages,
        language_name: language_name,
        is_supported_language: is_supported_language,
        validate_translation_request: validate_translation_request,
        search_days_choices: search_days_choices,
        archive_privacy_notice: archive_privacy_notice,
        validate_saved_search: validate_saved_search,
        highlight_query_parts: highlight_query_parts,
        entity_kind_meta: entity_kind_meta,
        entity_kind_label: entity_kind_label,
        entity_kind_choices: entity_kind_choices,
        parse_entity_aliases: parse_entity_aliases,
        format_entity_aliases: format_entity_aliases,
        validate_entity_tracker: validate_entity_tracker,
        usage_days_choices: usage_days_choices,
        format_duration: format_duration,
        format_usd: format_usd,
        format_tokens: format_tokens,
        format_pct: format_pct,
        usage_feature_label: usage_feature_label,
        provider_meta: provider_meta,
        provider_list: provider_list,
        byok_privacy_notice: byok_privacy_notice,
        mask_key_hint: mask_key_hint,
        key_matches_provider_prefix: key_matches_provider_prefix,
        validate_ai_key: validate_ai_key,
        format_epoch_date: format_epoch_date
    };
});
