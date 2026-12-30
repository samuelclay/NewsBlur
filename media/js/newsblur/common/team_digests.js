// team_digests.js: pure rules, validation, metadata, and formatters for Step 20 (Digests and reports):
// team branding & Premium Team Enterprise White Label, scheduled email digests (3 layouts, recipient parsing,
// schedule summaries, open/click stats), daily AI team briefing settings & safe HTML sanitization, weekly
// report export URLs, and per-folder publishing (Public page, RSS/JSON feeds, Intranet embed widget).
// Kept free of the DOM so node/tests/team_digests.test.js can test every rule directly.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_digests = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_digests.js: server limits matching apps/team/branding.py, digests.py, team_briefing.py, and publishing.py.
    var DEFAULT_ACCENT_COLOR = '#3B6B46';
    var MAX_LOGO_BYTES = 512 * 1024;
    var MAX_LOGO_URL_LENGTH = 1024;
    var MAX_NAME_LENGTH = 120;
    var MAX_SENDER_NAME = 120;
    var MAX_INTRO_LENGTH = 2000;
    var MAX_PUBLIC_TITLE_LENGTH = 120;
    var MAX_PUBLIC_DESC_LENGTH = 500;
    var MAX_STORIES_MIN = 1;
    var MAX_STORIES_MAX = 50;
    var MAX_DIGESTS_PER_TEAM = 25;
    var MAX_RECIPIENTS = 200;
    var DEFAULT_BRIEFING_HOUR = 7;
    var LAYOUTS = ['magazine', 'compact', 'executive'];
    var CADENCES = ['daily', 'weekdays', 'weekly'];
    var WIDGET_THEMES = ['auto', 'light', 'dark'];
    var PUBLISH_SURFACES = ['public_page', 'feed', 'widget'];
    var REPORT_DAYS = [7, 14, 30];
    var EXPORT_FORMATS = ['pdf', 'xlsx', 'csv'];
    var ALLOWED_LOGO_MIME_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif'];
    var HEX_COLOR_RE = /^#[0-9A-Fa-f]{6}$/;
    var COMMON_TIMEZONES = [
        'UTC',
        'America/New_York',
        'America/Chicago',
        'America/Denver',
        'America/Los_Angeles',
        'America/Anchorage',
        'Pacific/Honolulu',
        'America/Toronto',
        'America/Sao_Paulo',
        'Europe/London',
        'Europe/Dublin',
        'Europe/Paris',
        'Europe/Berlin',
        'Europe/Madrid',
        'Europe/Stockholm',
        'Europe/Helsinki',
        'Africa/Johannesburg',
        'Asia/Dubai',
        'Asia/Kolkata',
        'Asia/Singapore',
        'Asia/Hong_Kong',
        'Asia/Tokyo',
        'Asia/Seoul',
        'Australia/Sydney',
        'Pacific/Auckland'
    ];

    function pad2(n) {
        return n < 10 ? '0' + n : String(n);
    }

    function browser_timezone() {
        try {
            var tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
            if (tz) return tz;
        } catch (e) {}
        return 'UTC';
    }

    function timezone_choices(current_tz, local_tz) {
        var list = COMMON_TIMEZONES.slice();
        var extras = [current_tz, local_tz];
        for (var i = 0; i < extras.length; i++) {
            var tz = extras[i];
            if (tz && list.indexOf(tz) === -1) list.unshift(tz);
        }
        return list;
    }

    function is_valid_timezone(tz) {
        var clean = String(tz || '').trim();
        if (!clean) return false;
        if (clean === 'UTC') return true;
        try {
            new Intl.DateTimeFormat('en-US', { timeZone: clean });
            return true;
        } catch (e) {
            return false;
        }
    }

    // ==========================
    // = Time & schedule labels =
    // ==========================

    // team_digests.js: Python datetime.weekday() ordering (0=Monday .. 6=Sunday), matching apps/team/digests.py.
    function weekday_names() {
        return [
            gettext('Monday'),
            gettext('Tuesday'),
            gettext('Wednesday'),
            gettext('Thursday'),
            gettext('Friday'),
            gettext('Saturday'),
            gettext('Sunday')
        ];
    }

    function format_hour(hour, options) {
        var parsed = parseInt(hour, 10);
        if (isNaN(parsed) || parsed < 0 || parsed > 23) return '';
        var opts = typeof options === 'string' ? { lang: options } : (options || {});
        if (opts.format === '24h' || opts.clock_24) {
            return pad2(parsed) + ':00';
        }
        var period = parsed >= 12 ? 'PM' : 'AM';
        var h12 = parsed % 12;
        if (h12 === 0) h12 = 12;
        return h12 + ':00 ' + period;
    }

    function hour_choices(options) {
        var out = [];
        for (var h = 0; h < 24; h++) {
            out.push({ value: h, label: format_hour(h, options) });
        }
        return out;
    }

    function cadence_label(cadence) {
        var labels = {
            daily: gettext('Daily'),
            weekdays: gettext('Weekdays'),
            weekly: gettext('Weekly')
        };
        return labels[cadence] || cadence || '';
    }

    function cadence_choices() {
        return [
            { value: 'daily', label: gettext('Daily') },
            { value: 'weekdays', label: gettext('Weekdays') },
            { value: 'weekly', label: gettext('Weekly') }
        ];
    }

    function schedule_summary(digest, options) {
        if (!digest) return '';
        var cadence = digest.cadence || 'weekly';
        var hour_text = format_hour(digest.send_hour === undefined ? 8 : digest.send_hour, options);
        var tz = digest.timezone || 'UTC';
        if (cadence === 'daily') {
            return interpolate(gettext('Daily at %(time)s (%(tz)s)'), { time: hour_text, tz: tz }, true);
        }
        if (cadence === 'weekdays') {
            return interpolate(gettext('Weekdays at %(time)s (%(tz)s)'), { time: hour_text, tz: tz }, true);
        }
        var days = weekday_names();
        var day_idx = parseInt(digest.send_day, 10);
        if (isNaN(day_idx) || day_idx < 0 || day_idx > 6) day_idx = 0;
        return interpolate(gettext('Weekly on %(day)s at %(time)s (%(tz)s)'), {
            day: days[day_idx],
            time: hour_text,
            tz: tz
        }, true);
    }

    function briefing_schedule_summary(settings, options) {
        if (!settings || !settings.enabled) return gettext('Off');
        var hour_text = format_hour(settings.hour === undefined ? DEFAULT_BRIEFING_HOUR : settings.hour, options);
        var tz = settings.timezone || 'UTC';
        return interpolate(gettext('Daily at %(time)s (%(tz)s)'), { time: hour_text, tz: tz }, true);
    }

    // ==========================
    // = Digest layout metadata =
    // ==========================

    // team_digests.js: lazy getters evaluate gettext at call time for the 3 server layouts
    // (apps/team/models.py TeamDigest.LAYOUT_CHOICES).
    var LAYOUT_META = {
        magazine: {
            key: 'magazine',
            includes_ai_summary: false,
            get label() { return gettext('Magazine'); },
            get description() { return gettext('Visual story cards with thumbnails, source labels, and excerpts.'); }
        },
        compact: {
            key: 'compact',
            includes_ai_summary: false,
            get label() { return gettext('Compact'); },
            get description() { return gettext('Scannable headline list with source, author, and publish date.'); }
        },
        executive: {
            key: 'executive',
            includes_ai_summary: true,
            get label() { return gettext('Executive'); },
            get description() { return gettext('AI executive summary callout at the top, followed by key story cards.'); }
        }
    };

    function layout_meta(layout) {
        return LAYOUT_META[layout] || LAYOUT_META.magazine;
    }

    function layout_choices() {
        return [
            LAYOUT_META.magazine,
            LAYOUT_META.compact,
            LAYOUT_META.executive
        ];
    }

    function layout_label(layout) {
        return layout_meta(layout).label;
    }

    // ============================
    // = Recipients & validation  =
    // ============================

    function is_valid_email(value) {
        var clean = String(value || '').trim().toLowerCase();
        if (!clean || clean.length > 254 || /\s/.test(clean)) return false;
        var at = clean.indexOf('@');
        if (at <= 0 || at !== clean.lastIndexOf('@')) return false;
        var local = clean.slice(0, at);
        var domain = clean.slice(at + 1);
        if (local.length > 64 || domain.length > 253) return false;
        if (local.charAt(0) === '.' || local.charAt(local.length - 1) === '.' || local.indexOf('..') !== -1) return false;
        if (domain.indexOf('.') === -1 || domain.charAt(0) === '.' || domain.charAt(domain.length - 1) === '.' || domain.indexOf('..') !== -1) return false;
        var labels = domain.split('.');
        if (labels[labels.length - 1].length < 2 || !/^[a-z]{2,}$/.test(labels[labels.length - 1])) return false;
        for (var i = 0; i < labels.length; i++) {
            if (!/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(labels[i])) return false;
        }
        return /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+$/.test(local);
    }

    // team_digests.js: mirrors apps/team/digests.py _parse_recipients (comma/semicolon/newline strings or arrays,
    // supporting "Name <email@example.com>" and plain addresses, deduplicated case-insensitively).
    function parse_recipients(raw) {
        var items;
        if (raw === null || raw === undefined || raw === '') {
            return { valid: true, recipients: [], count: 0, invalid: [] };
        }
        if (typeof raw === 'string') {
            items = raw.split(/[,;\n\r]+/);
        } else if (Array.isArray(raw)) {
            items = raw;
        } else {
            return { valid: false, recipients: [], count: 0, invalid: [String(raw)], error: gettext('Enter valid email addresses separated by commas or new lines.') };
        }
        var recipients = [];
        var seen = {};
        var invalid = [];
        for (var i = 0; i < items.length; i++) {
            var item = items[i];
            var email = '';
            var name = '';
            if (item && typeof item === 'object') {
                email = String(item.email || '').trim().toLowerCase();
                name = String(item.name || '').replace(/\s+/g, ' ').trim().slice(0, MAX_NAME_LENGTH);
            } else {
                var part = String(item || '').trim();
                if (!part) continue;
                var angle = part.match(/^(.*)<([^>]+)>$/);
                if (angle) {
                    name = angle[1].replace(/\s+/g, ' ').trim().replace(/^"+|"+$/g, '').slice(0, MAX_NAME_LENGTH);
                    email = angle[2].trim().toLowerCase();
                } else {
                    email = part.toLowerCase();
                }
            }
            if (!email) continue;
            if (!is_valid_email(email)) {
                invalid.push(email);
                continue;
            }
            if (!seen[email]) {
                seen[email] = true;
                recipients.push({ email: email, name: name });
            }
        }
        if (invalid.length) {
            return {
                valid: false,
                recipients: recipients,
                count: recipients.length,
                invalid: invalid,
                error: interpolate(gettext('Invalid email address: %(email)s'), { email: invalid[0] }, true)
            };
        }
        if (recipients.length > MAX_RECIPIENTS) {
            return {
                valid: false,
                recipients: recipients,
                count: recipients.length,
                invalid: [],
                error: interpolate(gettext('A digest can have at most %(max)s recipients.'), { max: MAX_RECIPIENTS }, true)
            };
        }
        return { valid: true, recipients: recipients, count: recipients.length, invalid: [] };
    }

    function format_recipients_text(recipients) {
        if (!Array.isArray(recipients) || !recipients.length) return '';
        var lines = [];
        for (var i = 0; i < recipients.length; i++) {
            var r = recipients[i];
            if (!r || !r.email) continue;
            if (r.name) {
                lines.push(r.name + ' <' + r.email + '>');
            } else {
                lines.push(r.email);
            }
        }
        return lines.join('\n');
    }

    function active_recipient_count(digest) {
        if (!digest) return 0;
        if (typeof digest.active_recipient_count === 'number') return digest.active_recipient_count;
        if (!Array.isArray(digest.recipients)) return 0;
        var count = 0;
        for (var i = 0; i < digest.recipients.length; i++) {
            if (!digest.recipients[i].unsubscribed) count += 1;
        }
        return count;
    }

    function unsubscribed_recipient_count(digest) {
        if (!digest || !Array.isArray(digest.recipients)) return 0;
        var count = 0;
        for (var i = 0; i < digest.recipients.length; i++) {
            if (digest.recipients[i].unsubscribed) count += 1;
        }
        return count;
    }

    function validate_digest(draft) {
        draft = draft || {};
        var name = String(draft.name || '').replace(/\s+/g, ' ').trim();
        if (!name) {
            return { valid: false, field: 'name', error: gettext('Give this digest a name.') };
        }
        if (name.length > MAX_NAME_LENGTH) {
            return { valid: false, field: 'name', error: gettext('Digest names can be at most 120 characters.') };
        }
        var layout = String(draft.layout || 'magazine').trim().toLowerCase();
        if (LAYOUTS.indexOf(layout) === -1) {
            return { valid: false, field: 'layout', error: gettext('Choose a valid digest layout.') };
        }
        var cadence = String(draft.cadence || 'weekly').trim().toLowerCase();
        if (CADENCES.indexOf(cadence) === -1) {
            return { valid: false, field: 'cadence', error: gettext('Choose a valid schedule cadence.') };
        }
        var send_day = parseInt(draft.send_day === undefined || draft.send_day === '' ? 0 : draft.send_day, 10);
        if (isNaN(send_day) || send_day < 0 || send_day > 6) {
            return { valid: false, field: 'send_day', error: gettext('Choose a valid day of the week.') };
        }
        var send_hour = parseInt(draft.send_hour === undefined || draft.send_hour === '' ? 8 : draft.send_hour, 10);
        if (isNaN(send_hour) || send_hour < 0 || send_hour > 23) {
            return { valid: false, field: 'send_hour', error: gettext('Choose a valid send hour.') };
        }
        var tz = String(draft.timezone || 'UTC').trim() || 'UTC';
        if (!is_valid_timezone(tz)) {
            return { valid: false, field: 'timezone', error: gettext('Pick a valid timezone.') };
        }
        var max_stories = parseInt(draft.max_stories === undefined || draft.max_stories === '' ? 20 : draft.max_stories, 10);
        if (isNaN(max_stories) || max_stories < MAX_STORIES_MIN || max_stories > MAX_STORIES_MAX) {
            return { valid: false, field: 'max_stories', error: gettext('Max stories must be between 1 and 50.') };
        }
        var intro_note = String(draft.intro_note || '').trim();
        if (intro_note.length > MAX_INTRO_LENGTH) {
            return { valid: false, field: 'intro_note', error: gettext('Intro note can be at most 2,000 characters.') };
        }
        var parsed_recipients = parse_recipients(draft.recipients);
        if (!parsed_recipients.valid) {
            return { valid: false, field: 'recipients', error: parsed_recipients.error };
        }
        return {
            valid: true,
            normalized: {
                name: name,
                folder_id: draft.folder_id ? String(draft.folder_id) : '',
                layout: layout,
                cadence: cadence,
                send_day: send_day,
                send_hour: send_hour,
                timezone: tz,
                max_stories: max_stories,
                intro_note: intro_note,
                include_ai_summary: !!draft.include_ai_summary || layout === 'executive',
                track_opens_clicks: draft.track_opens_clicks !== false,
                enabled: draft.enabled !== false,
                recipients: parsed_recipients.recipients
            }
        };
    }

    // =============================
    // = Open & click stats format =
    // =============================

    function format_rate(rate) {
        var num = Number(rate);
        if (!isFinite(num) || num <= 0) return '0%';
        var rounded = Math.round(num * 10) / 10;
        if (Math.floor(rounded) === rounded) return rounded + '%';
        return rounded.toFixed(1) + '%';
    }

    function format_timestamp(epoch_sec, fmt) {
        if (!epoch_sec) return '';
        var date = new Date(Number(epoch_sec) * 1000);
        if (isNaN(date.getTime())) return '';
        if (fmt && fmt.day && fmt.time) {
            return fmt.day(date) + ' ' + fmt.time(date);
        }
        return date.toISOString().replace('T', ' ').slice(0, 16) + ' UTC';
    }

    function format_send_stat(send, fmt) {
        send = send || {};
        return {
            id: send.id,
            subject: send.subject || '',
            date_text: format_timestamp(send.sent_at, fmt),
            story_count: send.story_count || 0,
            recipient_count: send.recipient_count || 0,
            opens: send.opens || 0,
            unique_opens: send.unique_opens || 0,
            open_rate: Number(send.open_rate) || 0,
            open_rate_text: format_rate(send.open_rate),
            clicks: send.clicks || 0,
            unique_clicks: send.unique_clicks || 0,
            click_rate: Number(send.click_rate) || 0,
            click_rate_text: format_rate(send.click_rate)
        };
    }

    function summarize_digest_stats(stats) {
        stats = stats || {};
        var sends = Array.isArray(stats.sends) ? stats.sends : [];
        var recipients = Array.isArray(stats.recipients) ? stats.recipients : [];
        var total_opens = 0;
        var total_clicks = 0;
        var open_rate_sum = 0;
        var click_rate_sum = 0;
        var sends_with_recipients = 0;
        for (var i = 0; i < sends.length; i++) {
            total_opens += sends[i].opens || 0;
            total_clicks += sends[i].clicks || 0;
            if (sends[i].recipient_count > 0) {
                sends_with_recipients += 1;
                open_rate_sum += Number(sends[i].open_rate) || 0;
                click_rate_sum += Number(sends[i].click_rate) || 0;
            }
        }
        var active_recipients = 0;
        var unsubscribed_recipients = 0;
        for (var j = 0; j < recipients.length; j++) {
            if (recipients[j].unsubscribed) unsubscribed_recipients += 1;
            else active_recipients += 1;
        }
        var avg_open = sends_with_recipients ? Math.round((open_rate_sum / sends_with_recipients) * 10) / 10 : 0;
        var avg_click = sends_with_recipients ? Math.round((click_rate_sum / sends_with_recipients) * 10) / 10 : 0;
        return {
            send_count: sends.length,
            total_opens: total_opens,
            total_clicks: total_clicks,
            avg_open_rate: avg_open,
            avg_open_rate_text: format_rate(avg_open),
            avg_click_rate: avg_click,
            avg_click_rate_text: format_rate(avg_click),
            active_recipients: active_recipients,
            unsubscribed_recipients: unsubscribed_recipients
        };
    }

    // ================================
    // = Branding & White Label rules =
    // ================================

    function is_valid_hex_color(value) {
        return HEX_COLOR_RE.test(String(value || '').trim());
    }

    function normalize_hex_color(value) {
        var clean = String(value || '').trim();
        if (!clean) return '';
        if (!HEX_COLOR_RE.test(clean)) return null;
        return clean.toUpperCase();
    }

    function validate_logo_url(value) {
        var text = String(value || '').trim();
        if (!text) return { valid: true, url: '' };
        if (text.indexOf('data:image/') === 0) {
            if (/^data:image\/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$/i.test(text)) {
                return { valid: true, url: text };
            }
            return { valid: false, error: gettext('Logo must be a PNG, JPEG, WebP, or GIF image.') };
        }
        if (text.length > MAX_LOGO_URL_LENGTH) {
            return { valid: false, error: gettext('Logo URL is too long.') };
        }
        if (!/^https:\/\/[^\s/$.?#].[^\s]*$/i.test(text)) {
            return { valid: false, error: gettext('Logo URL must start with https://.') };
        }
        return { valid: true, url: text };
    }

    function validate_logo_file(file) {
        if (!file) return { valid: true };
        var type = String(file.type || '').toLowerCase();
        if (ALLOWED_LOGO_MIME_TYPES.indexOf(type) === -1) {
            return { valid: false, error: gettext('Upload a PNG, JPEG, WebP, or GIF logo (SVG isn\'t allowed).') };
        }
        if (typeof file.size === 'number' && file.size > MAX_LOGO_BYTES) {
            return { valid: false, error: gettext('Logo image must be 512 KB or smaller.') };
        }
        return { valid: true };
    }

    function can_toggle_white_label(branding) {
        return !!(branding && branding.white_label_eligible && branding.can_edit !== false);
    }

    function validate_branding(draft, current_branding) {
        draft = draft || {};
        var normalized_accent = normalize_hex_color(draft.accent_color);
        if (draft.accent_color !== undefined && normalized_accent === null) {
            return { valid: false, field: 'accent_color', error: gettext('Accent color must be a 6-digit hex value like #3B6B46.') };
        }
        if (!draft.clear_logo) {
            if (draft.logo_file) {
                var file_check = validate_logo_file(draft.logo_file);
                if (!file_check.valid) return { valid: false, field: 'logo', error: file_check.error };
            } else if (draft.logo_url !== undefined) {
                var url_check = validate_logo_url(draft.logo_url);
                if (!url_check.valid) return { valid: false, field: 'logo_url', error: url_check.error };
            }
        }
        var sender_name = String(draft.sender_name || '').replace(/\s+/g, ' ').trim();
        if (sender_name.length > MAX_SENDER_NAME) {
            return { valid: false, field: 'sender_name', error: gettext('Sender name can be at most 120 characters.') };
        }
        var eligible = !!(current_branding && current_branding.white_label_eligible);
        if (draft.white_label && !eligible) {
            return { valid: false, field: 'white_label', error: gettext('White Label branding requires Premium Team Enterprise.') };
        }
        return {
            valid: true,
            normalized: {
                accent_color: normalized_accent || DEFAULT_ACCENT_COLOR,
                sender_name: sender_name,
                logo_url: draft.clear_logo ? '' : String(draft.logo_url || '').trim(),
                clear_logo: !!draft.clear_logo,
                white_label: eligible ? !!draft.white_label : false
            }
        };
    }

    // ====================================
    // = AI Daily Briefing & HTML safety  =
    // ====================================

    function validate_briefing_settings(draft) {
        draft = draft || {};
        var hour = parseInt(draft.hour === undefined || draft.hour === '' ? DEFAULT_BRIEFING_HOUR : draft.hour, 10);
        if (isNaN(hour) || hour < 0 || hour > 23) {
            return { valid: false, field: 'hour', error: gettext('Choose a valid briefing hour.') };
        }
        var tz = String(draft.timezone || 'UTC').trim() || 'UTC';
        if (!is_valid_timezone(tz)) {
            return { valid: false, field: 'timezone', error: gettext('Pick a valid timezone.') };
        }
        return { valid: true, hour: hour, timezone: tz };
    }

    // team_digests.js: strip executable tags, event handlers, and non-http(s) URLs from AI briefing HTML so
    // it can be rendered directly in the active theme without XSS risk.
    function sanitize_briefing_html(raw_html) {
        var html = String(raw_html || '');
        if (!html) return '';
        html = html.replace(/<\s*(script|style|iframe|object|embed|svg|form|input|button|textarea|select)\b[^>]*>[\s\S]*?<\s*\/\s*\1\s*>/gi, '');
        html = html.replace(/<\s*(script|style|iframe|object|embed|svg|form|input|button|textarea|select|meta|link|base)\b[^>]*\/?>/gi, '');
        html = html.replace(/\son[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi, '');
        html = html.replace(/\s(href|src)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/gi, function (match, attr, d, s, u) {
            var val = (d !== undefined ? d : (s !== undefined ? s : (u || ''))).trim();
            if (!/^https?:\/\//i.test(val)) {
                return '';
            }
            return ' ' + attr + '="' + val.replace(/"/g, '&quot;') + '"';
        });
        return html;
    }

    // ================================
    // = Weekly report export helpers =
    // ================================

    function validate_report_days(days) {
        var parsed = parseInt(days, 10);
        if (isNaN(parsed)) return 7;
        return Math.max(1, Math.min(90, parsed));
    }

    function weekly_report_export_url(team_id, format, days) {
        var clean_fmt = String(format || 'pdf').trim().toLowerCase();
        if (EXPORT_FORMATS.indexOf(clean_fmt) === -1) clean_fmt = 'pdf';
        var clean_days = validate_report_days(days);
        return '/team/reports/weekly/export?team_id=' + encodeURIComponent(String(team_id || '')) +
            '&format=' + encodeURIComponent(clean_fmt) +
            '&days=' + encodeURIComponent(String(clean_days));
    }

    // =====================================
    // = Per-folder publishing & snippets  =
    // =====================================

    function privacy_notice() {
        return gettext('Only public story metadata (title, link, summary, publish date, feed name, and author) is ever published. Team comments, claims, read status, saved notes, and teammate names are never exposed.');
    }

    function widget_theme_choices() {
        return [
            { value: 'auto', label: gettext('Auto (system)') },
            { value: 'light', label: gettext('Light') },
            { value: 'dark', label: gettext('Dark') }
        ];
    }

    function publish_surface_count(pub) {
        if (!pub) return 0;
        var n = 0;
        if (pub.public_page_enabled) n += 1;
        if (pub.feed_enabled) n += 1;
        if (pub.widget_enabled) n += 1;
        return n;
    }

    function publish_status_summary(pub) {
        if (!pub) return gettext('Off');
        var active = [];
        if (pub.public_page_enabled) active.push(gettext('Public page'));
        if (pub.feed_enabled) active.push(gettext('RSS & JSON feeds'));
        if (pub.widget_enabled) active.push(gettext('Intranet widget'));
        return active.length ? active.join(', ') : gettext('Off');
    }

    function validate_folder_publish(draft) {
        draft = draft || {};
        var title = String(draft.public_page_title || '').replace(/\s+/g, ' ').trim();
        if (title.length > MAX_PUBLIC_TITLE_LENGTH) {
            return { valid: false, field: 'public_page_title', error: gettext('Public page title can be at most 120 characters.') };
        }
        var desc = String(draft.public_page_description || '').trim();
        if (desc.length > MAX_PUBLIC_DESC_LENGTH) {
            return { valid: false, field: 'public_page_description', error: gettext('Public page description can be at most 500 characters.') };
        }
        var theme = String(draft.widget_theme || 'auto').trim().toLowerCase();
        if (WIDGET_THEMES.indexOf(theme) === -1) {
            return { valid: false, field: 'widget_theme', error: gettext('Choose Auto, Light, or Dark for the widget theme.') };
        }
        var max_stories = parseInt(draft.widget_max_stories === undefined || draft.widget_max_stories === '' ? 10 : draft.widget_max_stories, 10);
        if (isNaN(max_stories) || max_stories < MAX_STORIES_MIN || max_stories > MAX_STORIES_MAX) {
            return { valid: false, field: 'widget_max_stories', error: gettext('Widget stories must be between 1 and 50.') };
        }
        return {
            valid: true,
            normalized: {
                public_page_enabled: !!draft.public_page_enabled,
                public_page_title: title,
                public_page_description: desc,
                feed_enabled: !!draft.feed_enabled,
                widget_enabled: !!draft.widget_enabled,
                widget_theme: theme,
                widget_max_stories: max_stories,
                widget_show_summaries: draft.widget_show_summaries !== false
            }
        };
    }

    // team_digests.js: strictly gates each published surface's URLs and embed snippets on its own boolean flag.
    function format_publish_snippets(pub) {
        pub = pub || {};
        var page_url = pub.public_page_enabled && pub.public_page_url ? String(pub.public_page_url) : null;
        var rss_url = pub.feed_enabled && pub.rss_url ? String(pub.rss_url) : null;
        var json_url = pub.feed_enabled && pub.json_url ? String(pub.json_url) : null;
        var widget_url = pub.widget_enabled && pub.widget_url ? String(pub.widget_url) : null;
        var iframe_snippet = null;
        var script_snippet = null;
        if (pub.widget_enabled) {
            if (pub.iframe_snippet) {
                iframe_snippet = String(pub.iframe_snippet);
            } else if (widget_url) {
                iframe_snippet = '<iframe src="' + widget_url + '" style="width:100%;min-height:480px;border:0;" loading="lazy"></iframe>';
            }
            if (pub.script_snippet) {
                script_snippet = String(pub.script_snippet);
            } else if (widget_url) {
                var js_url = widget_url.replace(/\/?$/, '/embed.js');
                script_snippet = '<script async src="' + js_url + '"></script>';
            }
        }
        return {
            public_page_url: page_url,
            rss_url: rss_url,
            json_url: json_url,
            widget_url: widget_url,
            iframe_snippet: iframe_snippet,
            script_snippet: script_snippet
        };
    }

    return {
        DEFAULT_ACCENT_COLOR: DEFAULT_ACCENT_COLOR,
        MAX_LOGO_BYTES: MAX_LOGO_BYTES,
        MAX_LOGO_URL_LENGTH: MAX_LOGO_URL_LENGTH,
        MAX_NAME_LENGTH: MAX_NAME_LENGTH,
        MAX_SENDER_NAME: MAX_SENDER_NAME,
        MAX_INTRO_LENGTH: MAX_INTRO_LENGTH,
        MAX_PUBLIC_TITLE_LENGTH: MAX_PUBLIC_TITLE_LENGTH,
        MAX_PUBLIC_DESC_LENGTH: MAX_PUBLIC_DESC_LENGTH,
        MAX_STORIES_MIN: MAX_STORIES_MIN,
        MAX_STORIES_MAX: MAX_STORIES_MAX,
        MAX_DIGESTS_PER_TEAM: MAX_DIGESTS_PER_TEAM,
        MAX_RECIPIENTS: MAX_RECIPIENTS,
        DEFAULT_BRIEFING_HOUR: DEFAULT_BRIEFING_HOUR,
        LAYOUTS: LAYOUTS,
        CADENCES: CADENCES,
        WIDGET_THEMES: WIDGET_THEMES,
        PUBLISH_SURFACES: PUBLISH_SURFACES,
        REPORT_DAYS: REPORT_DAYS,
        EXPORT_FORMATS: EXPORT_FORMATS,
        ALLOWED_LOGO_MIME_TYPES: ALLOWED_LOGO_MIME_TYPES,
        COMMON_TIMEZONES: COMMON_TIMEZONES,
        LAYOUT_META: LAYOUT_META,
        browser_timezone: browser_timezone,
        timezone_choices: timezone_choices,
        is_valid_timezone: is_valid_timezone,
        weekday_names: weekday_names,
        format_hour: format_hour,
        hour_choices: hour_choices,
        cadence_label: cadence_label,
        cadence_choices: cadence_choices,
        schedule_summary: schedule_summary,
        briefing_schedule_summary: briefing_schedule_summary,
        layout_meta: layout_meta,
        layout_choices: layout_choices,
        layout_label: layout_label,
        is_valid_email: is_valid_email,
        parse_recipients: parse_recipients,
        format_recipients_text: format_recipients_text,
        active_recipient_count: active_recipient_count,
        unsubscribed_recipient_count: unsubscribed_recipient_count,
        validate_digest: validate_digest,
        format_rate: format_rate,
        format_timestamp: format_timestamp,
        format_send_stat: format_send_stat,
        summarize_digest_stats: summarize_digest_stats,
        is_valid_hex_color: is_valid_hex_color,
        normalize_hex_color: normalize_hex_color,
        validate_logo_url: validate_logo_url,
        validate_logo_file: validate_logo_file,
        can_toggle_white_label: can_toggle_white_label,
        validate_branding: validate_branding,
        validate_briefing_settings: validate_briefing_settings,
        sanitize_briefing_html: sanitize_briefing_html,
        validate_report_days: validate_report_days,
        weekly_report_export_url: weekly_report_export_url,
        privacy_notice: privacy_notice,
        widget_theme_choices: widget_theme_choices,
        publish_surface_count: publish_surface_count,
        publish_status_summary: publish_status_summary,
        validate_folder_publish: validate_folder_publish,
        format_publish_snippets: format_publish_snippets
    };
});
