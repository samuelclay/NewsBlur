// team_sources.js: pure rules, classification, validation, URL builders, and formatters for Step 21 (Sources):
// Team Library & flat-team Site Suggestions, Team Newsletter Addresses, Page Change Watchers & Shared Web Feeds,
// Google Alerts & Team Folder OPML import/export, Starter Folders & Folder Suggestions, Reddit/YouTube/Podcast
// source normalization, and team-searchable podcast/video transcripts.
// Kept free of the DOM so node/tests/team_sources.test.js can test every rule directly.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_sources = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_sources.js: limits matching apps/team/library.py, page_watchers.py, imports.py, and media_sources.py.
    var MAX_LIBRARY_ENTRIES = 500;
    var MAX_PENDING_SUGGESTIONS = 200;
    var MAX_WATCHERS_PER_TEAM = 50;
    var MAX_WATCHER_NAME_LENGTH = 160;
    var MAX_WATCHER_URL_LENGTH = 764;
    var MAX_WATCHER_SELECTOR_LENGTH = 255;
    var MAX_MIN_CHANGE_CHARS = 5000;
    var DEFAULT_WATCHER_INTERVAL = 360;
    var DEFAULT_MIN_CHANGE_CHARS = 20;
    var WATCHER_INTERVALS = [60, 360, 1440, 10080];
    var MAX_IMPORT_FEEDS = 250;
    var MAX_OPML_BYTES = 2 * 1024 * 1024;
    var MAX_TRANSCRIPT_CHARS = 250000;
    var SOURCE_KINDS = ['rss', 'reddit', 'youtube', 'podcast', 'newsletter', 'webfeed', 'page_watcher'];
    var MEDIA_KINDS = ['podcast', 'video'];

    var REDDIT_SHORT_RE = /^\/?r\/([A-Za-z0-9_]{2,40})\/?$/i;
    var REDDIT_URL_RE = /^https?:\/\/(?:www\.|old\.|new\.|np\.)?reddit\.com\/r\/([A-Za-z0-9_]{2,40})(?:\/(?:hot|new|top|rising))?\/?(?:\.rss)?$/i;
    var YOUTUBE_CHANNEL_RE = /^https?:\/\/(?:www\.|m\.)?youtube\.com\/channel\/(UC[A-Za-z0-9_-]{10,40})/i;
    var YOUTUBE_PLAYLIST_RE = /^https?:\/\/(?:www\.|m\.)?youtube\.com\/(?:playlist|watch)\?.*list=([A-Za-z0-9_-]{8,64})/i;
    var YOUTUBE_HANDLE_RE = /^https?:\/\/(?:www\.|m\.)?youtube\.com\/@([A-Za-z0-9._-]{2,60})/i;
    var APPLE_PODCAST_RE = /^https?:\/\/podcasts\.apple\.com\/.+\/id(\d+)/i;
    var GOOGLE_ALERTS_HOST_RE = /^(?:www\.)?google\.[a-z.]{2,12}$/i;
    var PODCAST_TOKENS = [
        'podcasts.apple.com',
        'feeds.transistor.fm',
        'feeds.simplecast.com',
        'feeds.megaphone.fm',
        'anchor.fm/s/',
        'feeds.buzzsprout.com',
        'feeds.captivate.fm',
        'feeds.libsyn.com',
        'feeds.fireside.fm',
        'feeds.acast.com',
        'feeds.podbean.com',
        'podcast'
    ];

    function pad2(n) {
        return n < 10 ? '0' + n : String(n);
    }

    // ==========================
    // = Source kind metadata   =
    // ==========================

    // team_sources.js: lazy getters evaluate gettext at call time for every server source_kind
    // (apps/team/media_sources.py detect_source_kind).
    var SOURCE_KIND_META = {
        rss: {
            key: 'rss',
            glyph: 'rss',
            badge_class: 'NB-team-source-kind-rss',
            get label() { return gettext('RSS'); }
        },
        reddit: {
            key: 'reddit',
            glyph: 'reddit',
            badge_class: 'NB-team-source-kind-reddit',
            get label() { return gettext('Reddit'); }
        },
        youtube: {
            key: 'youtube',
            glyph: 'youtube',
            badge_class: 'NB-team-source-kind-youtube',
            get label() { return gettext('YouTube'); }
        },
        podcast: {
            key: 'podcast',
            glyph: 'podcast',
            badge_class: 'NB-team-source-kind-podcast',
            get label() { return gettext('Podcast'); }
        },
        newsletter: {
            key: 'newsletter',
            glyph: 'email',
            badge_class: 'NB-team-source-kind-newsletter',
            get label() { return gettext('Newsletter'); }
        },
        webfeed: {
            key: 'webfeed',
            glyph: 'globe',
            badge_class: 'NB-team-source-kind-webfeed',
            get label() { return gettext('Web Feed'); }
        },
        page_watcher: {
            key: 'page_watcher',
            glyph: 'eye',
            badge_class: 'NB-team-source-kind-watcher',
            get label() { return gettext('Page Watcher'); }
        }
    };

    function source_kind_meta(kind) {
        return SOURCE_KIND_META[kind] || SOURCE_KIND_META.rss;
    }

    function source_kind_label(kind) {
        return source_kind_meta(kind).label;
    }

    function source_kind_glyph(kind) {
        return source_kind_meta(kind).glyph;
    }

    // =====================================
    // = Source URL classification/preview =
    // =====================================

    function parse_http_url(raw) {
        var text = String(raw || '').trim();
        if (!text) return null;
        if (!/^https?:\/\//i.test(text)) return null;
        var match = text.match(/^(https?):\/\/([^/?#\s]+)(\/[^?#\s]*)?(\?[^#\s]*)?(#[^\s]*)?$/i);
        if (!match) return null;
        var scheme = match[1].toLowerCase();
        var hostport = match[2];
        if (hostport.indexOf('@') !== -1) return null;
        var hostname = hostport;
        if (hostname.charAt(0) === '[') {
            var end_bracket = hostname.indexOf(']');
            if (end_bracket === -1) return null;
            hostname = hostname.slice(1, end_bracket);
        } else {
            hostname = hostname.split(':')[0];
        }
        hostname = hostname.toLowerCase();
        if (!hostname) return null;
        return {
            scheme: scheme,
            hostname: hostname,
            path: match[3] || '/',
            query: match[4] || '',
            href: text
        };
    }

    function is_private_or_local_host(hostname) {
        var host = String(hostname || '').trim().toLowerCase().replace(/\.$/, '');
        if (!host) return true;
        if (host === 'localhost' || host === '::1' || host === '0.0.0.0') return true;
        if (/\.(?:localhost|local|internal|lan|home\.arpa)$/.test(host)) return true;
        if (/^127\./.test(host) || /^10\./.test(host) || /^192\.168\./.test(host) || /^169\.254\./.test(host)) return true;
        var m172 = host.match(/^172\.(\d{1,3})\./);
        if (m172) {
            var second = parseInt(m172[1], 10);
            if (second >= 16 && second <= 31) return true;
        }
        if (/^(?:fc|fd|fe80:)/i.test(host)) return true;
        return false;
    }

    // team_sources.js: mirrors apps/team/media_sources.py detect_source_kind.
    function detect_source_kind(feed_address, feed_title) {
        var addr = String(feed_address || '').trim().toLowerCase();
        if (addr.indexOf('newsletter:') === 0) return 'newsletter';
        if (addr.indexOf('webfeed:') === 0) return 'webfeed';
        if (addr.indexOf('pagewatch:') === 0) return 'page_watcher';
        if (addr.indexOf('reddit.com/r/') !== -1 || addr.indexOf('r/') === 0 || addr.indexOf('/r/') === 0) {
            return 'reddit';
        }
        if (addr.indexOf('youtube.com/') !== -1 || addr.indexOf('youtu.be/') !== -1) {
            return 'youtube';
        }
        for (var i = 0; i < PODCAST_TOKENS.length; i++) {
            if (addr.indexOf(PODCAST_TOKENS[i]) !== -1) return 'podcast';
        }
        if (String(feed_title || '').toLowerCase().indexOf('podcast') !== -1) {
            return 'podcast';
        }
        return 'rss';
    }

    // team_sources.js: mirrors apps/team/media_sources.py classify_and_normalize_source for instant client preview
    // and pre-submit validation.
    function classify_source_input(raw_url) {
        var text = String(raw_url || '').trim();
        if (!text) {
            return {
                valid: false,
                kind: null,
                normalized_url: '',
                default_title: '',
                error: gettext('Enter a website, RSS feed, Reddit, YouTube, or podcast URL.')
            };
        }
        if (/^[a-z][a-z0-9+.-]*:/i.test(text) && !/^https?:/i.test(text)) {
            return {
                valid: false,
                kind: null,
                normalized_url: '',
                default_title: '',
                error: gettext('Enter a valid public website, RSS feed, Reddit, YouTube, or podcast URL.')
            };
        }
        var m = text.match(REDDIT_SHORT_RE);
        if (m) {
            var short_sub = m[1];
            return {
                valid: true,
                kind: 'reddit',
                normalized_url: 'https://www.reddit.com/r/' + short_sub + '/.rss',
                default_title: 'r/' + short_sub,
                error: null
            };
        }
        if (!/^https?:\/\//i.test(text)) {
            text = 'https://' + text;
        }
        m = text.match(REDDIT_URL_RE);
        if (m) {
            var sub = m[1];
            return {
                valid: true,
                kind: 'reddit',
                normalized_url: 'https://www.reddit.com/r/' + sub + '/.rss',
                default_title: 'r/' + sub,
                error: null
            };
        }
        m = text.match(YOUTUBE_CHANNEL_RE);
        if (m) {
            var cid = m[1];
            return {
                valid: true,
                kind: 'youtube',
                normalized_url: 'https://www.youtube.com/feeds/videos.xml?channel_id=' + cid,
                default_title: 'YouTube (' + cid + ')',
                error: null
            };
        }
        m = text.match(YOUTUBE_PLAYLIST_RE);
        if (m) {
            var pid = m[1];
            return {
                valid: true,
                kind: 'youtube',
                normalized_url: 'https://www.youtube.com/feeds/videos.xml?playlist_id=' + pid,
                default_title: gettext('YouTube Playlist'),
                error: null
            };
        }
        m = text.match(YOUTUBE_HANDLE_RE);
        if (m) {
            var handle = m[1];
            return {
                valid: true,
                kind: 'youtube',
                normalized_url: 'https://www.youtube.com/@' + handle,
                default_title: '@' + handle,
                error: null
            };
        }
        m = text.match(APPLE_PODCAST_RE);
        if (m) {
            return {
                valid: true,
                kind: 'podcast',
                normalized_url: text,
                default_title: interpolate(gettext('Podcast #%(id)s'), { id: m[1] }, true),
                error: null
            };
        }
        var parsed = parse_http_url(text);
        if (!parsed || parsed.hostname.indexOf('.') === -1 || /\s/.test(text)) {
            return {
                valid: false,
                kind: null,
                normalized_url: '',
                default_title: '',
                error: gettext('Enter a valid public website, RSS feed, Reddit, YouTube, or podcast URL.')
            };
        }
        if (is_private_or_local_host(parsed.hostname)) {
            return {
                valid: false,
                kind: null,
                normalized_url: '',
                default_title: '',
                error: gettext('NewsBlur can\'t connect to private or internal addresses.')
            };
        }
        return {
            valid: true,
            kind: detect_source_kind(text),
            normalized_url: text,
            default_title: parsed.hostname.replace(/^www\./, ''),
            error: null
        };
    }

    // ==========================
    // = Page Watcher rules     =
    // ==========================

    function watcher_interval_choices() {
        return [
            { value: 60, label: gettext('Every hour') },
            { value: 360, label: gettext('Every 6 hours') },
            { value: 1440, label: gettext('Daily') },
            { value: 10080, label: gettext('Weekly') }
        ];
    }

    function watcher_interval_label(minutes) {
        var val = parseInt(minutes, 10);
        var choices = watcher_interval_choices();
        for (var i = 0; i < choices.length; i++) {
            if (choices[i].value === val) return choices[i].label;
        }
        return interpolate(gettext('Every %(minutes)s min'), { minutes: val || DEFAULT_WATCHER_INTERVAL }, true);
    }

    function validate_watcher(draft) {
        draft = draft || {};
        var name = String(draft.name || '').replace(/\s+/g, ' ').trim();
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Give this page watcher a name.') };
        }
        if (name.length > MAX_WATCHER_NAME_LENGTH) {
            return { valid: false, field: 'name', error: gettext('Page watcher names can be at most 160 characters.') };
        }
        var url = String(draft.url || '').trim();
        if (!url) {
            return { valid: false, field: 'url', error: gettext('Enter the page URL to watch for changes.') };
        }
        if (/^[a-z][a-z0-9+.-]*:/i.test(url) && !/^https?:/i.test(url)) {
            return { valid: false, field: 'url', error: gettext('Page URL must start with http:// or https://.') };
        }
        if (!/^https?:\/\//i.test(url)) {
            url = 'https://' + url;
        }
        if (url.length > MAX_WATCHER_URL_LENGTH) {
            return { valid: false, field: 'url', error: gettext('Page URL is too long.') };
        }
        var parsed = parse_http_url(url);
        if (!parsed || parsed.hostname.indexOf('.') === -1) {
            return { valid: false, field: 'url', error: gettext('Enter a valid public webpage URL.') };
        }
        if (is_private_or_local_host(parsed.hostname)) {
            return { valid: false, field: 'url', error: gettext('NewsBlur can\'t connect to private or internal addresses.') };
        }
        var css_selector = String(draft.css_selector || '').trim();
        if (css_selector.length > MAX_WATCHER_SELECTOR_LENGTH) {
            return { valid: false, field: 'css_selector', error: gettext('CSS selector can be at most 255 characters.') };
        }
        var interval = parseInt(draft.check_interval_minutes === undefined || draft.check_interval_minutes === '' ? DEFAULT_WATCHER_INTERVAL : draft.check_interval_minutes, 10);
        if (WATCHER_INTERVALS.indexOf(interval) === -1) {
            return { valid: false, field: 'check_interval_minutes', error: gettext('Choose an hourly, 6-hour, daily, or weekly check interval.') };
        }
        var min_chars = parseInt(draft.min_change_chars === undefined || draft.min_change_chars === '' ? DEFAULT_MIN_CHANGE_CHARS : draft.min_change_chars, 10);
        if (isNaN(min_chars) || min_chars < 0 || min_chars > MAX_MIN_CHANGE_CHARS) {
            return { valid: false, field: 'min_change_chars', error: gettext('Minimum change size must be between 0 and 5,000 characters.') };
        }
        return {
            valid: true,
            normalized: {
                name: name,
                url: url,
                css_selector: css_selector,
                folder_id: draft.folder_id !== undefined && draft.folder_id !== null ? String(draft.folder_id) : '',
                check_interval_minutes: interval,
                min_change_chars: min_chars,
                enabled: draft.enabled !== false
            }
        };
    }

    // =========================================
    // = Google Alerts & OPML import / export  =
    // =========================================

    function is_google_alerts_url(url) {
        var parsed = parse_http_url(url);
        if (!parsed) return false;
        return GOOGLE_ALERTS_HOST_RE.test(parsed.hostname) && parsed.path.indexOf('/alerts/feeds/') === 0;
    }

    // team_sources.js: client-side preview parser mirroring apps/team/imports.py _extract_google_alert_entries.
    function parse_google_alerts_input(raw_input) {
        var text = String(raw_input || '').trim();
        if (!text) {
            return {
                total: 0,
                valid_count: 0,
                invalid_count: 0,
                is_opml: false,
                truncated: false,
                urls: [],
                invalid: []
            };
        }
        var candidates = [];
        var is_opml = text.charAt(0) === '<' && /<opml\b/i.test(text);
        if (is_opml) {
            var attr_re = /\bxmlUrl\s*=\s*(?:"([^"]+)"|'([^']+)')/gi;
            var match;
            while ((match = attr_re.exec(text)) !== null) {
                var xml_url = (match[1] || match[2] || '').trim().replace(/&amp;/g, '&');
                if (xml_url) candidates.push(xml_url);
            }
        } else {
            var parts = text.split(/[\r\n,]+/);
            for (var i = 0; i < parts.length; i++) {
                var part = parts[i].trim();
                if (!part) continue;
                var url_match = part.match(/https?:\/\/[^\s<>"']+/i);
                if (url_match) {
                    candidates.push(url_match[0].replace(/[).;,]+$/, ''));
                } else {
                    candidates.push(part);
                }
            }
        }
        var seen = {};
        var urls = [];
        var invalid = [];
        var truncated = candidates.length > MAX_IMPORT_FEEDS;
        var limit = Math.min(candidates.length, MAX_IMPORT_FEEDS);
        for (var j = 0; j < limit; j++) {
            var item = candidates[j];
            if (seen[item]) continue;
            seen[item] = true;
            if (is_google_alerts_url(item)) {
                urls.push(item);
            } else {
                invalid.push(item);
            }
        }
        return {
            total: urls.length + invalid.length,
            valid_count: urls.length,
            invalid_count: invalid.length,
            is_opml: is_opml,
            truncated: truncated,
            urls: urls,
            invalid: invalid
        };
    }

    function opml_export_url(team_id, folder_id) {
        var url = '/team/opml/export?team_id=' + encodeURIComponent(String(team_id || ''));
        if (folder_id !== undefined && folder_id !== null && String(folder_id).trim() !== '') {
            url += '&folder_id=' + encodeURIComponent(String(folder_id).trim());
        }
        return url;
    }

    function validate_opml_file(file) {
        if (!file) return { valid: false, error: gettext('Choose an OPML file to import.') };
        if (typeof file.size === 'number' && file.size > MAX_OPML_BYTES) {
            return { valid: false, error: gettext('OPML files can be at most 2 MB.') };
        }
        var name = String(file.name || '').toLowerCase();
        var type = String(file.type || '').toLowerCase();
        if (name && !/\.(opml|xml)$/.test(name) && type.indexOf('xml') === -1) {
            return { valid: false, error: gettext('Choose an .opml or .xml file.') };
        }
        return { valid: true };
    }

    function validate_opml_text(raw_xml) {
        var text = String(raw_xml || '').trim();
        if (!text) {
            return { valid: false, error: gettext('Upload an OPML file or paste OPML XML to import.') };
        }
        if (text.length > MAX_OPML_BYTES) {
            return { valid: false, error: gettext('OPML documents can be at most 2 MB.') };
        }
        var upper = text.toUpperCase();
        if (upper.indexOf('<!DOCTYPE') !== -1 || upper.indexOf('<!ENTITY') !== -1) {
            return { valid: false, error: gettext('That file doesn\'t look like a valid OPML document.') };
        }
        if (!/<opml\b/i.test(text) || !/<body\b/i.test(text)) {
            return { valid: false, error: gettext('That file doesn\'t look like a valid OPML document.') };
        }
        return { valid: true };
    }

    // =========================================
    // = Transcripts, timestamps & highlights  =
    // =========================================

    // team_sources.js: mirrors apps/team/media_sources.py format_timestamp (e.g. 134 -> "02:14", 3665 -> "1:01:05").
    function format_timestamp(seconds) {
        var num = Number(seconds);
        if (!isFinite(num) || num < 0) num = 0;
        var total = Math.floor(num);
        var hours = Math.floor(total / 3600);
        var rem = total % 3600;
        var mins = Math.floor(rem / 60);
        var secs = rem % 60;
        if (hours > 0) {
            return hours + ':' + pad2(mins) + ':' + pad2(secs);
        }
        return pad2(mins) + ':' + pad2(secs);
    }

    function parse_duration_seconds(raw) {
        var text = String(raw === undefined || raw === null ? '' : raw).trim();
        if (!text) return 0;
        if (/^\d+$/.test(text)) {
            return Math.max(0, parseInt(text, 10));
        }
        var parts = text.split(':');
        if (parts.length === 2 || parts.length === 3) {
            var nums = [];
            for (var i = 0; i < parts.length; i++) {
                if (!/^\d+$/.test(parts[i])) return null;
                nums.push(parseInt(parts[i], 10));
            }
            if (parts.length === 2) {
                return nums[0] * 60 + nums[1];
            }
            return nums[0] * 3600 + nums[1] * 60 + nums[2];
        }
        return null;
    }

    function media_kind_label(kind) {
        if (kind === 'video') return gettext('Video');
        if (kind === 'podcast') return gettext('Podcast');
        return gettext('Media');
    }

    function validate_transcript(draft) {
        draft = draft || {};
        var story_hash = String(draft.story_hash || '').trim();
        if (!story_hash || story_hash.length > 64) {
            return { valid: false, field: 'story_hash', error: gettext('Enter the story hash for this transcript.') };
        }
        var transcript_text = String(draft.transcript_text || '').trim();
        var media_url = String(draft.media_url || '').trim();
        if (!transcript_text && !media_url) {
            return { valid: false, field: 'transcript_text', error: gettext('Paste transcript text or provide a public audio/video URL.') };
        }
        if (transcript_text.length > MAX_TRANSCRIPT_CHARS) {
            return { valid: false, field: 'transcript_text', error: gettext('Transcript text is too long.') };
        }
        if (media_url) {
            var parsed_media = parse_http_url(media_url);
            if (!parsed_media || is_private_or_local_host(parsed_media.hostname)) {
                return { valid: false, field: 'media_url', error: gettext('Enter a valid public audio or video URL.') };
            }
        }
        var duration = parse_duration_seconds(draft.duration_seconds);
        if (duration === null) {
            return { valid: false, field: 'duration_seconds', error: gettext('Enter duration in seconds or MM:SS format.') };
        }
        var media_kind = String(draft.media_kind || '').trim().toLowerCase();
        if (media_kind && MEDIA_KINDS.indexOf(media_kind) === -1) {
            media_kind = '';
        }
        var segments_json = String(draft.segments_json || '').trim();
        if (segments_json) {
            try {
                var parsed_segs = JSON.parse(segments_json);
                if (!Array.isArray(parsed_segs)) {
                    return { valid: false, field: 'segments_json', error: gettext('Timestamp segments must be a JSON array.') };
                }
            } catch (e) {
                return { valid: false, field: 'segments_json', error: gettext('Timestamp segments must be valid JSON.') };
            }
        }
        return {
            valid: true,
            normalized: {
                story_hash: story_hash,
                feed_id: draft.feed_id ? String(draft.feed_id).trim() : '',
                story_title: String(draft.story_title || '').replace(/\s+/g, ' ').trim().slice(0, 300),
                media_kind: media_kind,
                media_url: media_url,
                transcript_text: transcript_text,
                segments_json: segments_json,
                duration_seconds: duration
            }
        };
    }

    // team_sources.js: splits a transcript snippet into plain and matched spans for safe DOM rendering without innerHTML.
    function highlight_snippet_parts(snippet, query) {
        var text = String(snippet || '');
        var clean_query = String(query || '').replace(/\s+/g, ' ').trim();
        if (!text || !clean_query) {
            return text ? [{ text: text, match: false }] : [];
        }
        var terms = clean_query.split(' ').filter(Boolean).slice(0, 8);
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
            var low = parts[j].toLowerCase();
            for (var k = 0; k < terms.length; k++) {
                if (low === terms[k].toLowerCase()) {
                    is_match = true;
                    break;
                }
            }
            out.push({ text: parts[j], match: is_match });
        }
        return out;
    }

    // ==========================
    // = Privacy & status copy  =
    // ==========================

    function library_privacy_notice() {
        return gettext('Private personal feeds never appear here. Only sites in team folders and sites teammates submit to the library are visible to the team.');
    }

    function opml_privacy_notice() {
        return gettext('OPML exports include only this team\'s visible folders and sites. Personal feeds are never included.');
    }

    function newsletter_privacy_notice() {
        return gettext('Newsletters sent to a team address land directly in the chosen team folder and never in any teammate\'s private folders.');
    }

    function suggestion_status_label(status) {
        if (status === 'approved') return gettext('Approved');
        if (status === 'dismissed') return gettext('Dismissed');
        return gettext('Waiting');
    }

    function pending_suggestion_count(suggestions) {
        if (!Array.isArray(suggestions)) return 0;
        var count = 0;
        for (var i = 0; i < suggestions.length; i++) {
            if (suggestions[i] && suggestions[i].status === 'pending') count += 1;
        }
        return count;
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
        MAX_LIBRARY_ENTRIES: MAX_LIBRARY_ENTRIES,
        MAX_PENDING_SUGGESTIONS: MAX_PENDING_SUGGESTIONS,
        MAX_WATCHERS_PER_TEAM: MAX_WATCHERS_PER_TEAM,
        MAX_WATCHER_NAME_LENGTH: MAX_WATCHER_NAME_LENGTH,
        MAX_WATCHER_URL_LENGTH: MAX_WATCHER_URL_LENGTH,
        MAX_WATCHER_SELECTOR_LENGTH: MAX_WATCHER_SELECTOR_LENGTH,
        MAX_MIN_CHANGE_CHARS: MAX_MIN_CHANGE_CHARS,
        DEFAULT_WATCHER_INTERVAL: DEFAULT_WATCHER_INTERVAL,
        DEFAULT_MIN_CHANGE_CHARS: DEFAULT_MIN_CHANGE_CHARS,
        WATCHER_INTERVALS: WATCHER_INTERVALS,
        MAX_IMPORT_FEEDS: MAX_IMPORT_FEEDS,
        MAX_OPML_BYTES: MAX_OPML_BYTES,
        MAX_TRANSCRIPT_CHARS: MAX_TRANSCRIPT_CHARS,
        SOURCE_KINDS: SOURCE_KINDS,
        MEDIA_KINDS: MEDIA_KINDS,
        SOURCE_KIND_META: SOURCE_KIND_META,
        source_kind_meta: source_kind_meta,
        source_kind_label: source_kind_label,
        source_kind_glyph: source_kind_glyph,
        is_private_or_local_host: is_private_or_local_host,
        detect_source_kind: detect_source_kind,
        classify_source_input: classify_source_input,
        watcher_interval_choices: watcher_interval_choices,
        watcher_interval_label: watcher_interval_label,
        validate_watcher: validate_watcher,
        is_google_alerts_url: is_google_alerts_url,
        parse_google_alerts_input: parse_google_alerts_input,
        opml_export_url: opml_export_url,
        validate_opml_file: validate_opml_file,
        validate_opml_text: validate_opml_text,
        format_timestamp: format_timestamp,
        parse_duration_seconds: parse_duration_seconds,
        media_kind_label: media_kind_label,
        validate_transcript: validate_transcript,
        highlight_snippet_parts: highlight_snippet_parts,
        library_privacy_notice: library_privacy_notice,
        opml_privacy_notice: opml_privacy_notice,
        newsletter_privacy_notice: newsletter_privacy_notice,
        suggestion_status_label: suggestion_status_label,
        pending_suggestion_count: pending_suggestion_count,
        format_epoch_date: format_epoch_date
    };
});
