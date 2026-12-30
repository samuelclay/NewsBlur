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

    // team_search_ai.js: strict allowlist HTML sanitizer for AI answers and translated story HTML.
    // Uses DOMParser in the browser and an HTML5-aware allowlist tokenizer fallback when no DOM is available.
    // Strips all non-allowlisted tags/attributes (including event handlers and styles) and allows href/src only
    // with http:// or https:// schemes.
    var ALLOWED_HTML_TAGS = {
        p: 1, br: 1, hr: 1,
        strong: 1, b: 1, em: 1, i: 1, u: 1, s: 1, del: 1, ins: 1, mark: 1, small: 1, sub: 1, sup: 1,
        ul: 1, ol: 1, li: 1, dl: 1, dt: 1, dd: 1,
        h1: 1, h2: 1, h3: 1, h4: 1, h5: 1, h6: 1,
        blockquote: 1, code: 1, pre: 1, span: 1, div: 1,
        figure: 1, figcaption: 1,
        table: 1, thead: 1, tbody: 1, tfoot: 1, tr: 1, th: 1, td: 1, caption: 1,
        a: 1, img: 1
    };
    var VOID_HTML_TAGS = { br: 1, hr: 1, img: 1 };
    var DROP_CONTENT_HTML_TAGS = {
        script: 1, style: 1, iframe: 1, object: 1, embed: 1, svg: 1, math: 1,
        form: 1, input: 1, button: 1, textarea: 1, select: 1, option: 1,
        noscript: 1, template: 1, head: 1, title: 1, meta: 1, link: 1, base: 1
    };
    var DROP_VOID_HTML_TAGS = { input: 1, meta: 1, link: 1, base: 1, embed: 1 };
    var RAW_TEXT_DROP_TAGS = { script: 1, style: 1, textarea: 1, title: 1, noscript: 1 };

    function escape_html_text(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;');
    }

    function escape_html_attr(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/"/g, '&quot;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;');
    }

    function decode_html_entities(str) {
        return String(str || '').replace(/&(?:#(\d+);?|#x([0-9a-f]+);?|([a-z]+);)/gi, function (match, dec, hex, named) {
            if (dec) {
                var code = parseInt(dec, 10);
                return isFinite(code) && code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : '';
            }
            if (hex) {
                var hcode = parseInt(hex, 16);
                return isFinite(hcode) && hcode > 0 && hcode <= 0x10ffff ? String.fromCodePoint(hcode) : '';
            }
            var map = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: '\u00a0', colon: ':', tab: '\t', newline: '\n' };
            var key = String(named || '').toLowerCase();
            return Object.prototype.hasOwnProperty.call(map, key) ? map[key] : match;
        });
    }

    function sanitize_url(raw, already_decoded) {
        if (raw === null || raw === undefined) return null;
        var val = already_decoded ? String(raw) : decode_html_entities(String(raw));
        val = val.replace(/[\u0000-\u001F\u007F]+/g, '').trim();
        if (!/^https?:\/\/\S/i.test(val)) return null;
        return val;
    }

    function build_allowed_open_tag(tag, get_attr, already_decoded) {
        var attrs = '';
        if (tag === 'a') {
            var href = sanitize_url(get_attr('href'), already_decoded);
            if (href) {
                attrs += ' href="' + escape_html_attr(href) + '" target="_blank" rel="noopener noreferrer"';
            }
            var a_title = get_attr('title');
            if (a_title) {
                attrs += ' title="' + escape_html_attr(already_decoded ? a_title : decode_html_entities(a_title)) + '"';
            }
        } else if (tag === 'img') {
            var src = sanitize_url(get_attr('src'), already_decoded);
            if (!src) return null;
            attrs += ' src="' + escape_html_attr(src) + '"';
            var alt = get_attr('alt');
            if (alt !== null && alt !== undefined && alt !== '') {
                attrs += ' alt="' + escape_html_attr(already_decoded ? alt : decode_html_entities(alt)) + '"';
            }
            var img_title = get_attr('title');
            if (img_title) {
                attrs += ' title="' + escape_html_attr(already_decoded ? img_title : decode_html_entities(img_title)) + '"';
            }
        } else if (tag === 'th' || tag === 'td') {
            var colspan = get_attr('colspan');
            if (colspan && /^\d+$/.test(String(colspan).trim())) {
                attrs += ' colspan="' + String(colspan).trim() + '"';
            }
            var rowspan = get_attr('rowspan');
            if (rowspan && /^\d+$/.test(String(rowspan).trim())) {
                attrs += ' rowspan="' + String(rowspan).trim() + '"';
            }
        }
        return '<' + tag + attrs + '>';
    }

    function serialize_dom_node(node) {
        if (!node) return '';
        if (node.nodeType === 3) {
            return escape_html_text(node.nodeValue || '');
        }
        if (node.nodeType !== 1) {
            return '';
        }
        var tag = String(node.tagName || '').toLowerCase();
        if (DROP_CONTENT_HTML_TAGS[tag]) {
            return '';
        }
        var children = '';
        var list = node.childNodes || [];
        if (!VOID_HTML_TAGS[tag]) {
            for (var i = 0; i < list.length; i++) {
                children += serialize_dom_node(list[i]);
            }
        }
        if (!ALLOWED_HTML_TAGS[tag]) {
            return children;
        }
        var open = build_allowed_open_tag(tag, function (name) {
            return node.getAttribute ? node.getAttribute(name) : null;
        }, true);
        if (!open) return '';
        if (VOID_HTML_TAGS[tag]) return open;
        return open + children + '</' + tag + '>';
    }

    function sanitize_html_without_dom(html) {
        var out = [];
        var open_stack = [];
        var drop_tag = null;
        var drop_depth = 0;
        var len = html.length;
        var i = 0;

        while (i < len) {
            if (html.charAt(i) !== '<') {
                var next_lt = html.indexOf('<', i);
                var end_text = next_lt === -1 ? len : next_lt;
                if (!drop_tag) {
                    out.push(html.slice(i, end_text).replace(/>/g, '&gt;'));
                }
                i = end_text;
                continue;
            }

            if (html.slice(i, i + 4) === '<!--') {
                var comment_end = html.indexOf('-->', i + 4);
                i = comment_end === -1 ? len : comment_end + 3;
                continue;
            }

            var second = html.charAt(i + 1);
            if (second === '!' || second === '?') {
                var decl_end = html.indexOf('>', i + 2);
                i = decl_end === -1 ? len : decl_end + 1;
                continue;
            }

            var is_close = second === '/';
            var name_start = is_close ? i + 2 : i + 1;
            var name_end = name_start;
            while (name_end < len && /[a-zA-Z0-9:-]/.test(html.charAt(name_end))) {
                name_end++;
            }
            var tag_name = html.slice(name_start, name_end).toLowerCase();
            var after_name = html.charAt(name_end);
            if (!tag_name || !/^[a-z]/.test(tag_name) || (name_end < len && !/[\s/>]/.test(after_name))) {
                if (!drop_tag) {
                    out.push('&lt;');
                }
                i += 1;
                continue;
            }

            if (is_close) {
                var close_gt = html.indexOf('>', name_end);
                i = close_gt === -1 ? len : close_gt + 1;
                if (drop_tag) {
                    if (tag_name === drop_tag) {
                        drop_depth--;
                        if (drop_depth <= 0) {
                            drop_tag = null;
                            drop_depth = 0;
                        }
                    }
                    continue;
                }
                if (ALLOWED_HTML_TAGS[tag_name] && !VOID_HTML_TAGS[tag_name]) {
                    var match_idx = open_stack.lastIndexOf(tag_name);
                    if (match_idx !== -1) {
                        while (open_stack.length > match_idx) {
                            out.push('</' + open_stack.pop() + '>');
                        }
                    }
                }
                continue;
            }

            // Parse attributes up to '>', allowing '/' and closing quotes as HTML5 attribute separators.
            var pos = name_end;
            var attrs = {};
            var self_closing = false;
            var found_gt = false;
            while (pos < len) {
                while (pos < len && /[\s/]/.test(html.charAt(pos))) {
                    if (html.charAt(pos) === '/' && html.charAt(pos + 1) === '>') {
                        self_closing = true;
                    }
                    pos++;
                }
                if (pos >= len) break;
                if (html.charAt(pos) === '>') {
                    found_gt = true;
                    pos++;
                    break;
                }
                var attr_start = pos;
                while (pos < len && !/[\s=/>]/.test(html.charAt(pos))) {
                    pos++;
                }
                var attr_name = html.slice(attr_start, pos).toLowerCase();
                while (pos < len && /\s/.test(html.charAt(pos))) {
                    pos++;
                }
                var attr_val = '';
                if (pos < len && html.charAt(pos) === '=') {
                    pos++;
                    while (pos < len && /\s/.test(html.charAt(pos))) {
                        pos++;
                    }
                    if (pos < len) {
                        var q = html.charAt(pos);
                        if (q === '"' || q === "'") {
                            pos++;
                            var val_start = pos;
                            var val_end = html.indexOf(q, pos);
                            if (val_end === -1) {
                                attr_val = html.slice(val_start);
                                pos = len;
                            } else {
                                attr_val = html.slice(val_start, val_end);
                                pos = val_end + 1;
                            }
                        } else {
                            var u_start = pos;
                            while (pos < len && !/[\s>]/.test(html.charAt(pos))) {
                                pos++;
                            }
                            attr_val = html.slice(u_start, pos);
                        }
                    }
                }
                if (attr_name && !Object.prototype.hasOwnProperty.call(attrs, attr_name)) {
                    attrs[attr_name] = attr_val;
                }
            }

            i = pos;
            if (!found_gt && !DROP_CONTENT_HTML_TAGS[tag_name]) {
                continue;
            }

            if (drop_tag) {
                if (tag_name === drop_tag && !self_closing && !DROP_VOID_HTML_TAGS[tag_name] && !RAW_TEXT_DROP_TAGS[drop_tag]) {
                    drop_depth++;
                }
                continue;
            }

            if (DROP_CONTENT_HTML_TAGS[tag_name]) {
                if (!self_closing && !DROP_VOID_HTML_TAGS[tag_name]) {
                    drop_tag = tag_name;
                    drop_depth = 1;
                }
                continue;
            }

            if (!ALLOWED_HTML_TAGS[tag_name]) {
                continue;
            }

            var open_tag = build_allowed_open_tag(tag_name, function (name) {
                return Object.prototype.hasOwnProperty.call(attrs, name) ? attrs[name] : null;
            }, false);
            if (!open_tag) {
                continue;
            }
            out.push(open_tag);
            if (!VOID_HTML_TAGS[tag_name]) {
                open_stack.push(tag_name);
            }
        }

        while (open_stack.length) {
            out.push('</' + open_stack.pop() + '>');
        }
        return out.join('');
    }

    function sanitize_ai_html(raw_html) {
        var html = String(raw_html || '');
        if (!html) return '';
        if (typeof DOMParser === 'function') {
            try {
                var doc = new DOMParser().parseFromString(html, 'text/html');
                if (doc && doc.body) {
                    var out = '';
                    var nodes = doc.body.childNodes || [];
                    for (var i = 0; i < nodes.length; i++) {
                        out += serialize_dom_node(nodes[i]);
                    }
                    return out;
                }
            } catch (e) {
                // Fall back to the non-DOM allowlist tokenizer if DOMParser throws.
            }
        }
        return sanitize_html_without_dom(html);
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
