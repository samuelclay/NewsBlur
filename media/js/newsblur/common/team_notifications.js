// team_notifications.js: what the team dialog's Notifications tab (reader/reader_team.js) shows, from the server's
// answers (apps/team/views.py notifications, notification_checkup and notification_test: GET /team/notifications,
// GET /team/notifications/checkup and GET /team/notifications/test): the order of the checkup's columns, the words,
// glyph and colour of each cell, the sentence for every reason a phone, browser or email isn't working, who the
// callout names, each rule in sentences with who set it, which limits are drawn, and how a test's results read. Kept
// free of the DOM so node/tests/team_notifications.test.js can check it. Only someone on a team ever opens the tab,
// so an account on no team runs none of this. The rule editor in a folder's settings takes its rules from here too
// (the second half of this file): which cards a place has, what a save sends, the estimate's sentences and who a
// rule reaches.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_notifications = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_notifications.js: a rule's channels, in the order the checkup draws them.
    var CHANNELS = ['phone', 'browser', 'email'];
    // team_notifications.js: team rule delivery frequencies (Step 19 adds 15-minute batching, min_15).
    var FREQUENCIES = ['immediately', 'min_15', 'hour_1', 'hour_6', 'hour_12', 'hour_24'];
    // The limits the tab draws, in the order of apps/team/notify_rules.py LIMITS: the three of notifications to
    // teammates, then the two of posts to team channels (contract section 10, "The team's channel limits").
    var SHOWN_LIMITS = ['notify_hourly_limit', 'notify_fetch_limit', 'source_hourly_limit', 'channel_hourly_limit', 'channel_fetch_limit'];
    // A push with no acknowledgement this long after it was sent is "not received", and so is a delivery still
    // waiting to go this long after the test was made (contract section 4). The results are asked for again every
    // TEST_POLL_SECONDS until then.
    var TEST_WAIT_SECONDS = 120;
    var TEST_POLL_SECONDS = 5;
    var TONES = { ok: 'good', warning: 'wait', problem: 'bad' };
    var GLYPHS = { good: 'check', wait: 'clock', bad: 'x', off: 'prohibit', none: 'circle-dashed' };
    // The channel a device's notifications count toward: phone is the iOS, macOS and Android apps, browser the web
    // (contract section 8, the checkup's channels).
    var PLATFORM_CHANNELS = { ios: 'phone', mac: 'phone', android: 'phone', web: 'browser' };
    // Refusals that say the device's token or subscription will never work again (contract section 5).
    var GONE_REFUSALS = ['unregistered', 'invalid_token', 'expired'];
    // What a new rule takes for the fields its first save leaves out (contract section 8, POST
    // /team/notifications/rule), for the rule editor to draw a rule whose first save is still out.
    var RULE_DEFAULTS = { trigger: 'off', audience: 'everyone', user_ids: [], phone: false, browser: false, email: false, frequency: 'immediately', required: false };

    function contains(list, value) {
        return (list || []).indexOf(value) != -1;
    }

    // The contract's dates are UTC, "2026-12-06T15:00:00Z".
    function parse_date(value) {
        if (!value) return null;
        var match = String(value).match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})/);
        if (!match) return null;
        return new Date(Date.UTC(parseInt(match[1], 10), parseInt(match[2], 10) - 1, parseInt(match[3], 10),
            parseInt(match[4], 10), parseInt(match[5], 10), parseInt(match[6], 10)));
    }

    function seconds_between(later, earlier) {
        return (later.getTime() - earlier.getTime()) / 1000;
    }

    // Whether two dates fall on the same day where the reader is.
    function same_day(a, b) {
        return a.getFullYear() == b.getFullYear() && a.getMonth() == b.getMonth() && a.getDate() == b.getDate();
    }

    // The checkup's layout, kept in the person's own preferences: by folder unless they chose by channel.
    function layout(preferences) {
        preferences = preferences || {};
        return preferences.team_notify_checkup == 'channels' ? 'channels' : 'folders';
    }

    // ==========
    // = Places =
    // ==========

    // A rule's place in words: a site by its title, a folder by its own title, and the team's top level folder by the
    // title the reader's feed list gives it.
    function place_name(place, top_title) {
        if (!place) return '';
        if (place.kind == 'site') return place.feed_title || gettext('A site');
        var path = place.folder_path || [];
        return path.length ? path[path.length - 1] : (top_title || gettext('The team\'s folders'));
    }

    function compare_paths(a, b) {
        for (var i = 0; i < Math.min(a.length, b.length); i++) {
            var order = String(a[i]).localeCompare(String(b[i]));
            if (order) return order;
        }
        return a.length - b.length;
    }

    // The checkup's columns and the rules list, in the order of the team's folders: the top level folder first, each
    // folder before the folders inside it, and a site's own rule right after the rule of a folder holding it. A site
    // whose folders have no rule comes after every folder.
    function columns(rules) {
        rules = rules || [];
        var folders = rules.filter(function (rule) { return rule.place && rule.place.kind == 'folder'; }).sort(function (a, b) {
            return compare_paths(a.place.folder_path || [], b.place.folder_path || []) || a.rule_id - b.rule_id;
        });
        var sites = rules.filter(function (rule) { return rule.place && rule.place.kind == 'site'; }).sort(function (a, b) {
            return String(a.place.feed_title || '').localeCompare(String(b.place.feed_title || '')) || a.rule_id - b.rule_id;
        });
        var ordered = [];
        folders.forEach(function (rule) {
            ordered.push(rule);
            sites.forEach(function (site) {
                if (!contains(ordered, site) && contains(site.place.folder_ids, rule.place.folder_id)) ordered.push(site);
            });
        });
        sites.forEach(function (site) {
            if (!contains(ordered, site)) ordered.push(site);
        });
        return ordered;
    }

    function trigger_glyph(rule) {
        return rule.trigger == 'off' ? 'bell-slash' : rule.trigger == 'focus' ? 'focus' : 'bell';
    }

    // =============
    // = The cells =
    // =============

    // A person's cell for a rule, which the checkup keys by the rule's id written as a string.
    function cell_of(person, rule) {
        var cells = (person && person.cells) || {};
        return cells[String(rule.rule_id)] || null;
    }

    // A state the contract doesn't name reads as not working.
    function state_tone(state) {
        return TONES[state] || 'bad';
    }

    function tone_word(tone) {
        var words = {
            good: gettext('Working'),
            wait: gettext('Nothing sent lately'),
            bad: gettext('Won\'t arrive'),
            off: gettext('Turned off by them'),
            time_off: gettext('On Time off'),
            not_scheduled: gettext('Not on shift')
        };
        return words[tone] || null;
    }

    // What a cell of the checkup by folder shows: a reached cell its state's colour and words, and a person who turned
    // the rule off, or dropped every channel it names, the grey "Turned off by them", never red. Time off and
    // not-on-shift cells are also calm grey, never red. A rule that isn't for them is a quiet dash.
    function cell_view(cell) {
        var kind = cell ? cell.cell : null;
        var tone = 'blank';
        var glyph = null;
        var word = null;
        if (kind == 'reached') {
            tone = cell.state ? state_tone(cell.state) : 'off';
            glyph = GLYPHS[tone] || null;
            word = tone_word(tone);
        } else if (kind == 'turned_off') {
            tone = 'off';
            glyph = GLYPHS.off;
            word = tone_word('off');
        } else if (kind == 'time_off') {
            tone = 'off';
            glyph = 'clock';
            word = tone_word('time_off');
        } else if (kind == 'not_scheduled') {
            tone = 'off';
            glyph = 'clock';
            word = tone_word('not_scheduled');
        }
        return { kind: kind, tone: tone, glyph: glyph, word: word };
    }

    // The first channel of a reached cell that won't arrive, whose reason a red cell names.
    function first_problem(cell) {
        var channels = (cell && cell.channels) || {};
        for (var i = 0; i < CHANNELS.length; i++) {
            var health = channels[CHANNELS[i]];
            if (health && health.state == 'problem') return { channel: CHANNELS[i], health: health };
        }
        return null;
    }

    // One sentence for a teammate's cell, naming them and the rule's place.
    function cell_sentence(cell, username, place) {
        var view = cell_view(cell);
        var values = { username: username, place: place };
        var messages = {
            not_seeing: gettext('%(username)s doesn\'t get %(place)s.'),
            not_included: gettext('The notifications for %(place)s aren\'t for %(username)s.'),
            not_covered: gettext('The notifications for %(place)s send %(username)s nothing now: the rule is off, or a rule nearer each site takes over.'),
            turned_off: gettext('%(username)s turned off the notifications for %(place)s. It\'s their choice.'),
            time_off: cell && cell.until ?
                gettext('%(username)s is on Time off until %(until)s, so team notifications are paused for them.') :
                gettext('%(username)s is on Time off, so team notifications are paused for them.'),
            not_scheduled: gettext('%(username)s isn\'t on shift for %(place)s right now.')
        };
        if (cell && cell.until) values.until = cell.until;
        var message = messages[view.kind];
        if (view.kind == 'reached') {
            message = {
                good: gettext('%(username)s gets the notifications for %(place)s.'),
                wait: gettext('%(username)s is set up for the notifications for %(place)s, but nothing was sent or confirmed in the last 7 days.'),
                bad: gettext('%(username)s won\'t get the notifications for %(place)s.'),
                off: gettext('%(username)s turned off every way the notifications for %(place)s are sent. It\'s their choice.')
            }[view.tone];
        }
        return { message: message || gettext('There is nothing to show for %(username)s and %(place)s.'), values: values };
    }

    // The channels a rule names, each with the person's state for it or that they dropped it (contract section 8, a
    // reached cell's channels and dropped). A rule they turned off is off on every channel.
    function cell_channels(rule, cell) {
        return CHANNELS.filter(function (channel) { return rule[channel]; }).map(function (channel) {
            var dropped = (cell && cell.cell == 'turned_off') || contains(cell && cell.dropped, channel);
            return {
                channel: channel,
                dropped: dropped,
                health: !dropped && cell && cell.channels ? cell.channels[channel] || null : null
            };
        });
    }

    // A channel a teammate dropped from some rules, as a sentence naming them and the places it is off for. It is their
    // choice, never a problem (design 2, 4.3).
    function dropped_sentence(channel, username, places) {
        var messages = {
            phone: gettext('Phone is off for %(places)s, at %(username)s\'s choice.'),
            browser: gettext('Browser is off for %(places)s, at %(username)s\'s choice.'),
            email: gettext('Email is off for %(places)s, at %(username)s\'s choice.')
        };
        return interpolate(messages[channel] || messages.phone, { places: places, username: username }, true);
    }

    // ===============
    // = The reasons =
    // ===============

    function channel_name(channel) {
        return { phone: gettext('Phone'), browser: gettext('Browser'), email: gettext('Email') }[channel] || channel;
    }

    // A sentence for each reason a channel or a device has its state (contract sections 5 and 8), worded for the
    // channel where that matters. A reason the contract doesn't name reads as a plain "Not working."
    function reason_sentence(channel, health, fmt) {
        health = health || {};
        var date = parse_date(health.as_of);
        var day = date && fmt && fmt.day ? fmt.day(date) : null;
        var browser = channel == 'browser';
        switch (health.reason) {
            case null:
            case undefined:
                if (health.state != 'ok') return gettext('Not working.');
                if (channel == 'email') return gettext('Notification emails go out as usual.');
                return day ? interpolate(gettext('The last notification went out, or a test was confirmed, on %(date)s.'), { date: day }, true) :
                    gettext('Working.');
            case 'no_device':
                return browser ? gettext('No browser has notifications from NewsBlur turned on.') :
                    gettext('No phone or tablet with the NewsBlur app is set up for notifications.');
            case 'permission_denied':
                return browser ? gettext('The browser blocks notifications from NewsBlur.') :
                    gettext('Notifications for NewsBlur are turned off in the device\'s settings.');
            case 'app_off':
                return gettext('Notifications are turned off in the NewsBlur app\'s own settings.');
            case 'push_unregistered':
                return browser ? gettext('The browser ended its notification subscription. Turning notifications on again in that browser sets it up.') :
                    gettext('The device stopped taking notifications. Opening the NewsBlur app on it sets them up again.');
            case 'push_unavailable':
                return browser ? gettext('Notifications aren\'t turned on in this browser.') :
                    gettext('This copy of the NewsBlur app can\'t get notifications.');
            case 'permission_not_asked':
                return browser ? gettext('This browser hasn\'t been asked to allow notifications yet.') :
                    gettext('The NewsBlur app hasn\'t asked for permission to send notifications yet.');
            case 'nothing_delivered_yet':
                return gettext('Set up, but nothing was sent or confirmed in the last 7 days.');
            case 'not_reported_since':
                return day ? interpolate(gettext('The device hasn\'t checked in since %(date)s.'), { date: day }, true) :
                    gettext('The device hasn\'t checked in for more than 14 days.');
            case 'not_seen_90_days':
                return day ? interpolate(gettext('Not on NewsBlur since %(date)s, and NewsBlur stops notifying after 90 days away.'), { date: day }, true) :
                    gettext('Not on NewsBlur in more than 90 days, and NewsBlur stops notifying after 90 days away.');
            case 'no_email_address':
                return gettext('The account has no email address.');
            case 'email_limit_reached':
                return gettext('Today\'s 20 notification emails are used up. More go out tomorrow.');
            default:
                return gettext('Not working.');
        }
    }

    // The same reasons in a few words, for a cell.
    function short_reason(channel, health) {
        health = health || {};
        var browser = channel == 'browser';
        var words = {
            no_device: browser ? gettext('No browser') : gettext('No phone'),
            permission_denied: browser ? gettext('Blocked') : gettext('Off in settings'),
            app_off: gettext('Off in the app'),
            push_unregistered: gettext('Stopped working'),
            push_unavailable: browser ? gettext('Not turned on') : gettext('Can\'t get them'),
            permission_not_asked: gettext('Not asked yet'),
            nothing_delivered_yet: gettext('Nothing sent lately'),
            not_reported_since: gettext('Not checked in'),
            not_seen_90_days: gettext('Away 90 days'),
            no_email_address: gettext('No address'),
            email_limit_reached: gettext('Today\'s 20 used')
        };
        if (!health.reason) return health.state == 'ok' ? gettext('Working') : gettext('Not working');
        return words[health.reason] || gettext('Not working');
    }

    // ==================
    // = By channel     =
    // ==================

    // One teammate's cell for one channel in the checkup by channel: their state on it, unless every rule that would
    // send there has it dropped or turned off, which is the grey "Turned off by them", never red (decision 22). A
    // channel no rule sends them anything on is faded.
    function channel_cell(person, channel, rules) {
        var health = (person && person.channels && person.channels[channel]) || null;
        var sending = [];
        var dropped = [];
        (rules || []).forEach(function (rule) {
            if (!rule[channel]) return;
            var cell = cell_of(person, rule);
            if (!cell) return;
            if (cell.cell == 'turned_off' || (cell.cell == 'reached' && contains(cell.dropped, channel))) {
                dropped.push(rule);
            } else if (cell.cell == 'reached' && cell.channels && cell.channels[channel]) {
                sending.push(rule);
            }
        });
        var used = sending.length > 0 || dropped.length > 0;
        var turned_off = used && !sending.length;
        var tone = turned_off ? 'off' : health ? state_tone(health.state) : 'bad';
        return {
            channel: channel,
            health: health,
            tone: tone,
            glyph: GLYPHS[tone],
            word: turned_off ? tone_word('off') : short_reason(channel, health),
            sending: sending,
            dropped: dropped,
            used: used,
            turned_off: turned_off
        };
    }

    // The rules that reach a teammate, or that they turned off, for the end of their row in the checkup by channel.
    function reaching(person, rules) {
        return (rules || []).filter(function (rule) {
            var cell = cell_of(person, rule);
            return cell && (cell.cell == 'reached' || cell.cell == 'turned_off');
        });
    }

    // ===============
    // = The callout =
    // ===============

    // The teammates a rule can't reach right now: anyone with a cell whose every channel won't arrive (a reached
    // cell's state is its least severe channel's, so one working channel is enough). A channel they dropped is their
    // choice and never counts. Each comes with those rules and the reasons, once each.
    function callout(checkup, rules, fmt) {
        var problems = [];
        ((checkup && checkup.people) || []).forEach(function (person) {
            var places = [];
            var reasons = [];
            (rules || []).forEach(function (rule) {
                var cell = cell_of(person, rule);
                if (!cell || cell.cell != 'reached' || cell.state != 'problem') return;
                places.push(rule);
                CHANNELS.forEach(function (channel) {
                    var health = cell.channels && cell.channels[channel];
                    if (!health || health.state != 'problem') return;
                    var sentence = reason_sentence(channel, health, fmt);
                    if (!contains(reasons, sentence)) reasons.push(sentence);
                });
            });
            if (places.length) problems.push({ person: person, rules: places, reasons: reasons });
        });
        return problems;
    }

    function callout_title(count) {
        return interpolate(ngettext('%(count)s teammate won\'t get some team notifications',
            '%(count)s teammates won\'t get some team notifications', count), { count: count }, true);
    }

    // ==============
    // = The rules  =
    // ==============

    // What a rule sends, as whole sentences: what starts it, where it goes, how often, and who it is for. An off rule
    // sends nothing, so it is said in one sentence.
    function rule_sentences(rule, names) {
        var site = rule.place && rule.place.kind == 'site';
        if (rule.trigger == 'off') {
            return [site ? gettext('Off for this site, which quiets the rules of its folders here.') :
                gettext('Off for this folder and the folders inside it, which quiets the rules of the folders above it here.')];
        }
        var sentences = [rule.trigger == 'focus' ? gettext('Only Focus stories.') : gettext('Every new story.')];
        var key = CHANNELS.filter(function (channel) { return rule[channel]; }).join('+');
        // team_notifications.js: the team channels it also posts to (contract section 8, the listing's channels). A
        // rule that sends to no teammate and posts to a channel is a rule for channels alone, never one sent nowhere.
        var posts = posted_to(rule);
        if (!key && posts.length) {
            sentences.push(interpolate(ngettext('Posted only to the channel %(channels)s, and sent to no teammate.',
                'Posted only to the channels %(channels)s, and sent to no teammate.', posts.length), { channels: join_names(posts) }, true));
        } else {
            sentences.push({
                'phone': gettext('Sent to phones.'),
                'browser': gettext('Sent to browsers.'),
                'email': gettext('Sent by email.'),
                'phone+browser': gettext('Sent to phones and browsers.'),
                'phone+email': gettext('Sent to phones and by email.'),
                'browser+email': gettext('Sent to browsers and by email.'),
                'phone+browser+email': gettext('Sent to phones and browsers, and by email.')
            }[key] || gettext('Sent nowhere until a way to send it is chosen.'));
            if (posts.length) sentences.push(channels_sentence(posts));
        }
        sentences.push({
            min_15: gettext('The first story arrives at once, then one summary every 15 minutes.'),
            hour_1: gettext('The first story arrives at once, then one summary an hour.'),
            hour_6: gettext('The first story arrives at once, then one summary every 6 hours.'),
            hour_12: gettext('The first story arrives at once, then one summary every 12 hours.'),
            hour_24: gettext('The first story arrives at once, then one summary a day.')
        }[rule.frequency] || gettext('Each story arrives as it comes.'));
        if (rule.active_schedule) {
            var active_text = active_schedule_text(rule.active_schedule);
            if (active_text) sentences.push(interpolate(gettext('Active %(schedule)s.'), { schedule: active_text }, true));
        }
        // team_notifications.js: who it is for says nothing of a rule no teammate gets.
        if (!key && posts.length) return sentences;
        if (rule.audience == 'chosen') {
            var chosen = names ? names(rule.user_ids || []) : '';
            sentences.push(chosen ? interpolate(gettext('For %(names)s.'), { names: chosen }, true) :
                gettext('For chosen teammates, none of whom get it now.'));
        } else if (rule.audience == 'on_duty') {
            sentences.push(gettext('For whoever is on duty.'));
        } else if (rule.audience == 'assigned') {
            sentences.push(site ? gettext('For the teammates assigned to its folders.') : gettext('For the teammates assigned to this folder.'));
        } else {
            sentences.push(site ? gettext('For everyone who gets this site.') : gettext('For everyone who gets this folder.'));
        }
        if (rule.escalate_minutes) {
            sentences.push(interpolate(
                ngettext('If nobody reads it within %(minutes)s minute, notify managers.',
                    'If nobody reads it within %(minutes)s minutes, notify managers.', rule.escalate_minutes),
                { minutes: rule.escalate_minutes },
                true
            ));
        }
        return sentences;
    }

    // team_notifications.js: team rule frequency options and explanatory notes (Step 19 adds min_15).
    function frequency_options() {
        return [
            { value: 'immediately', label: gettext('Immediately') },
            { value: 'min_15', label: gettext('Every 15 minutes') },
            { value: 'hour_1', label: gettext('Every hour') },
            { value: 'hour_6', label: gettext('Every 6 hours') },
            { value: 'hour_12', label: gettext('Every 12 hours') },
            { value: 'hour_24', label: gettext('Every day') }
        ];
    }

    function frequency_note(frequency) {
        var notes = {
            min_15: gettext('The first new story arrives at once, then one summary every 15 minutes.'),
            hour_1: gettext('The first new story arrives at once, then one summary an hour.'),
            hour_6: gettext('The first new story arrives at once, then one summary every 6 hours.'),
            hour_12: gettext('The first new story arrives at once, then one summary every 12 hours.'),
            hour_24: gettext('The first new story arrives at once, then one summary a day.')
        };
        return notes[frequency] || '';
    }

    // team_notifications.js: compact summary for a rule's optional active_schedule, delegating to
    // common/team_alerts.js when present and falling back cleanly when tested standalone.
    function active_schedule_text(sched) {
        if (!sched || sched.start_minute === null || sched.start_minute === undefined ||
            sched.end_minute === null || sched.end_minute === undefined) {
            return null;
        }
        if (typeof NEWSBLUR !== 'undefined' && NEWSBLUR.team_alerts && NEWSBLUR.team_alerts.active_schedule_summary) {
            return NEWSBLUR.team_alerts.active_schedule_summary(sched);
        }
        var pad = function (n) { return n < 10 ? '0' + n : String(n); };
        var fmt_min = function (m) {
            var v = ((parseInt(m, 10) || 0) % 1440 + 1440) % 1440;
            return pad(Math.floor(v / 60)) + ':' + pad(v % 60);
        };
        var mask = sched.days === undefined || sched.days === null ? 127 : parseInt(sched.days, 10);
        var days_text;
        if (mask === 127) days_text = gettext('Every day');
        else if (mask === 31) days_text = gettext('Weekdays');
        else if (mask === 96) days_text = gettext('Weekends');
        else {
            var names = [gettext('Mon'), gettext('Tue'), gettext('Wed'), gettext('Thu'), gettext('Fri'), gettext('Sat'), gettext('Sun')];
            var bits = [1, 2, 4, 8, 16, 32, 64];
            days_text = names.filter(function (_, i) { return !!(mask & bits[i]); }).join(', ');
        }
        return interpolate(gettext('%(days)s, %(start)s – %(end)s (%(tz)s)'), {
            days: days_text,
            start: fmt_min(sched.start_minute),
            end: fmt_min(sched.end_minute),
            tz: sched.timezone || 'UTC'
        }, true);
    }

    // The names of the team channels a rule posts to, from the listing's channels, in its order.
    function posted_to(rule) {
        return ((rule && rule.channels) || []).map(function (channel) { return channel.name; });
    }

    // Names joined as a list in the reader's language.
    function join_names(names) {
        var language = (typeof document != 'undefined' && document.documentElement && document.documentElement.lang) || 'en';
        try {
            return new Intl.ListFormat(language, { style: 'long', type: 'conjunction' }).format(names);
        } catch (e) {
            return names.join(', ');
        }
    }

    // "Also posted to the channels Newsroom wall and #courts-alerts." for a rule that sends to teammates too.
    function channels_sentence(posts) {
        return interpolate(ngettext('Also posted to the channel %(channels)s.', 'Also posted to the channels %(channels)s.', posts.length),
            { channels: join_names(posts) }, true);
    }

    // Who made the rule, who last changed it and who made it required, each a sentence with the person's name in
    // %(username)s (design 2, 7.1): "Set by devon on November 28. Changed by priya today at 9:14 AM." fmt words a day
    // and a time in the reader's own zone and language.
    //
    // A rule made optional no longer says who had required it (contract section 8, making it optional clears them),
    // so the page that made it optional passes what the rule said before as made_optional, {required_by,
    // required_date, changed_date}, and says it: "Made optional by you just now. devon had made it required on
    // November 28." That change is the rule's last, so its "Changed by" line is left out while the note holds
    // (made_optional_note). Everyone else reads it in Activity. An account deleted since is never named.
    function provenance(rule, now, fmt, made_optional) {
        made_optional = made_optional_note(rule, made_optional);
        var lines = [];
        var add = function (person, value, today_message, day_message, nameless) {
            var date = parse_date(value);
            if (!date) return;
            var named = !!(person && person.username);
            var today = same_day(date, now);
            lines.push({
                message: !named && nameless ? nameless[today ? 0 : 1] : today ? today_message : day_message,
                values: {
                    username: named ? person.username : gettext('a former teammate'),
                    date: fmt.day(date),
                    time: fmt.time(date)
                }
            });
        };
        add(rule.set_by, rule.set_date, gettext('Set by %(username)s today at %(time)s.'), gettext('Set by %(username)s on %(date)s.'));
        if (!made_optional) {
            add(rule.changed_by, rule.changed_date, gettext('Changed by %(username)s today at %(time)s.'), gettext('Changed by %(username)s on %(date)s.'));
        }
        if (rule.required) {
            add(rule.required_by, rule.required_date, gettext('Required by %(username)s today at %(time)s.'), gettext('Required by %(username)s on %(date)s.'));
        } else if (made_optional) {
            lines.push({ message: gettext('Made optional by you just now.'), values: {} });
            add(made_optional.required_by, made_optional.required_date,
                gettext('%(username)s had made it required today at %(time)s.'), gettext('%(username)s had made it required on %(date)s.'),
                [gettext('It had been made required today at %(time)s.'), gettext('It had been made required on %(date)s.')]);
        }
        return lines;
    }

    // The note a page keeps after making a rule optional (provenance), or null once it no longer holds: the rule is
    // required again, or someone changed it after that change, whose changed_date the note keeps. A later change
    // brings back the ordinary "Changed by" line and the page drops the note.
    function made_optional_note(rule, note) {
        if (!note || rule.required) return null;
        var noted = parse_date(note.changed_date);
        var changed = parse_date(rule.changed_date);
        if (noted && changed && changed.getTime() > noted.getTime()) return null;
        return note;
    }

    // ===================
    // = The rule editor =
    // ===================

    // The rule a place has of its own: a folder's by its id, a site's by its feed id.
    function rule_for_place(rules, kind, id) {
        var found = null;
        (rules || []).forEach(function (rule) {
            if (found || !rule.place || rule.place.kind != kind) return;
            if (kind == 'site' ? rule.place.feed_id === id : rule.place.folder_id === id) found = rule;
        });
        return found;
    }

    // The rule that covers a place with none of its own: the rule of the nearest folder holding it, an off one too,
    // since the nearest rule wins (contract section 8). folder_ids are the folders holding it, nearest first.
    function nearest_rule(rules, folder_ids) {
        for (var i = 0; i < (folder_ids || []).length; i++) {
            var rule = rule_for_place(rules, 'folder', folder_ids[i]);
            if (rule) return rule;
        }
        return null;
    }

    // The Notify cards of a place (design 2, 7.1): a folder nothing above covers has Off, every new story and only
    // Focus stories. A folder inside a covered one, and a site, start with "Same as", then their own Off.
    function trigger_values(kind, above) {
        return kind == 'site' || above ? ['same', 'off', 'every', 'focus'] : ['off', 'every', 'focus'];
    }

    // The card a place shows: its own rule's, else "Same as" where it has one, else Off.
    function shown_trigger(rule, kind, above) {
        if (rule) return rule.trigger;
        return kind == 'site' || above ? 'same' : 'off';
    }

    // Whether removing a rule loses something its teammates would miss: it is required, it names chosen teammates,
    // or someone made their own choice on it (the checkup shows a teammate who turned it off or dropped a channel,
    // and the listing the reader's own choice).
    function rule_has_choices(rule, checkup) {
        if (rule.required || rule.choice) return true;
        if (rule.audience == 'chosen' && (rule.user_ids || []).length) return true;
        return ((checkup && checkup.people) || []).some(function (person) {
            var cell = cell_of(person, rule);
            return !!cell && (cell.cell == 'turned_off' || (cell.cell == 'reached' && (cell.dropped || []).length > 0));
        });
    }

    // What picking a Notify card does. "Same as", and Off where nothing above covers a folder, mean the place keeps no
    // rule of its own, so they remove the rule it has: at once, or after asking when the rule has something to lose.
    // Any other card saves its trigger, which makes the rule when the place has none. The card already showing does
    // nothing.
    function trigger_pick(rule, value, kind, above, checkup) {
        var removes = value == 'same' || (value == 'off' && kind != 'site' && !above);
        if (removes) {
            if (!rule) return { action: 'none' };
            return { action: rule_has_choices(rule, checkup) ? 'confirm' : 'remove' };
        }
        if (rule && rule.trigger == value) return { action: 'none' };
        return { action: 'save', fields: { trigger: value } };
    }

    // What a save sends (contract section 8, POST /team/notifications/rule): the place, and only the fields the person
    // changed, so a teammate's change to another field made meanwhile stays. A place with no rule yet is made, which
    // needs its trigger, so a change of anything else there sends nothing (null). Chosen teammates are sent only with
    // the chosen audience, and never empty, which the server refuses.
    function rule_params(team_id, place, rule, fields) {
        var params = { team_id: team_id };
        if (place.kind == 'site') params.feed_id = place.feed_id;
        else params.folder_id = place.folder_id;
        if (!rule && !fields.trigger) return null;
        var audience = fields.audience || (rule ? rule.audience : 'everyone');
        var sent = false;
        Object.keys(fields).forEach(function (name) {
            if (name == 'user_ids' && audience != 'chosen') return;
            // team_notifications.js: the rule's team channels go as a whole list, and none as one empty value, since
            // a request leaves an empty list out and the rule would keep its channels (contract section 8).
            // escalate_minutes cleared sends empty string so the server clears it.
            if (name == 'channel_ids' && !(fields[name] || []).length) {
                params[name] = '';
            } else if (name == 'escalate_minutes' && !fields[name]) {
                params[name] = '';
            } else if ((name == 'active_days' || name == 'active_start_minute' || name == 'active_end_minute' || name == 'active_timezone') &&
                (fields[name] === null || fields[name] === undefined || fields[name] === '')) {
                params[name] = '';
            } else {
                params[name] = fields[name];
            }
            sent = true;
        });
        if (audience == 'chosen' && (fields.audience == 'chosen' || fields.user_ids) && !(params.user_ids || []).length) return null;
        return sent ? params : null;
    }

    // Who a rule sends to, from the checkup. count is the teammates it is for who have not turned it off, and
    // reaching those of them it reaches, as W1's callout judges a cell (callout): only a reached cell whose every
    // channel won't arrive is one it fails to reach. A teammate who turned the whole rule off is in neither number,
    // and neither is one who dropped every channel it names, who gets nothing from it by their own choice; a
    // teammate who dropped one channel counts by the channels left. failing lists each it can't reach with the
    // reasons, and choices each teammate's own choice on it, turning it off included, for the grey lines under the
    // reach, which are never a problem. The banner of a team folder's stories counts the same way (banner_line).
    function rule_reach(checkup, rule_id, fmt) {
        var column = null;
        ((checkup && checkup.rules) || []).forEach(function (rule) {
            if (rule.rule_id === rule_id) column = rule;
        });
        if (!column) return null;
        var reach = { count: 0, reaching: 0, failing: [], choices: [] };
        (checkup.people || []).forEach(function (person) {
            var cell = cell_of(person, column);
            if (!cell || (cell.cell != 'reached' && cell.cell != 'turned_off')) return;
            if (cell.cell == 'turned_off') {
                reach.choices.push({ person: person, off: true, channels: [] });
                return;
            }
            if ((cell.dropped || []).length) reach.choices.push({ person: person, off: false, channels: cell.dropped.slice() });
            // team_notifications.js: a reached cell's state is null when they dropped every channel it names
            // (contract section 8, the checkup).
            if (!cell.state) return;
            reach.count += 1;
            if (cell.state != 'problem') {
                reach.reaching += 1;
                return;
            }
            var reasons = [];
            CHANNELS.forEach(function (channel) {
                var health = cell.channels && cell.channels[channel];
                if (!health || health.state != 'problem') return;
                var sentence = reason_sentence(channel, health, fmt);
                if (!contains(reasons, sentence)) reasons.push(sentence);
            });
            reach.failing.push({ person: person, reasons: reasons });
        });
        return reach;
    }

    function reach_sentence(reach) {
        if (!reach.count) return gettext('No teammate gets these notifications now.');
        return interpolate(ngettext('Reaching %(reached)s of %(count)s teammate.', 'Reaching %(reached)s of %(count)s teammates.', reach.count),
            { reached: reach.reaching, count: reach.count }, true);
    }

    // A teammate's own choice on a rule, grey and never a problem: "noor turned it off." or "priya turned off Phone."
    function choice_sentence(choice, names) {
        if (choice.off) return { message: gettext('%(username)s turned it off.'), values: { username: choice.person.username } };
        return {
            message: gettext('%(username)s turned off %(channels)s.'),
            values: { username: choice.person.username, channels: names(choice.channels.map(channel_name)) }
        };
    }

    // ==============
    // = The banner =
    // ==============

    // The notifications line of a team folder's banner over its stories (design 2, question 12;
    // views/story_titles_view.js team_notify_slot), from the listing and the checkup. folder_ids are the folder and
    // the folders holding it, nearest first, so the rule is the folder's own or the nearest above it (nearest_rule),
    // an Off one too. title is the folder's title, top_title the title the feed list gives the team's top level
    // folder, and names joins the usernames of teammates' ids. Returns the rule or null, whose rule it is when it is a
    // folder's above (from_above), who it reaches (rule_reach, counted as the rule editor counts) and the sentences:
    // what it sends and how often, who it is for, and whose rule it is when it comes from above. Who it is for follows
    // the server (apps/team/notify_rules.py reached): an Everyone rule reaches whoever gets the folder a site is in, so
    // it names the folder being read, while Assigned teammates are the assignees of the rule's own folder.
    function banner_line(listing, checkup, folder_ids, title, top_title, names) {
        var rule = nearest_rule(listing && listing.rules, folder_ids);
        if (!rule) return { rule: null, sentences: [gettext('No team notifications.')] };
        var from_above = rule.place.folder_id !== folder_ids[0];
        var place = from_above ? place_name(rule.place, top_title) : title;
        if (rule.trigger == 'off') {
            return {
                rule: rule, from_above: from_above, reach: null,
                sentences: [from_above ? interpolate(gettext('Team notifications are off here, by the rule of %(folder)s.'), { folder: place }, true) :
                    interpolate(gettext('Team notifications are off for %(folder)s.'), { folder: place }, true)]
            };
        }
        var said = {
            every: {
                immediately: gettext('Team notifications: every new story, as it comes.'),
                min_15: gettext('Team notifications: every new story, in a summary every 15 minutes.'),
                hour_1: gettext('Team notifications: every new story, in a summary every hour.'),
                hour_6: gettext('Team notifications: every new story, in a summary every 6 hours.'),
                hour_12: gettext('Team notifications: every new story, in a summary every 12 hours.'),
                hour_24: gettext('Team notifications: every new story, in a summary once a day.')
            },
            focus: {
                immediately: gettext('Team notifications: only Focus stories, as they come.'),
                min_15: gettext('Team notifications: only Focus stories, in a summary every 15 minutes.'),
                hour_1: gettext('Team notifications: only Focus stories, in a summary every hour.'),
                hour_6: gettext('Team notifications: only Focus stories, in a summary every 6 hours.'),
                hour_12: gettext('Team notifications: only Focus stories, in a summary every 12 hours.'),
                hour_24: gettext('Team notifications: only Focus stories, in a summary once a day.')
            }
        }[rule.trigger == 'focus' ? 'focus' : 'every'];
        var sentences = [said[rule.frequency] || said.immediately];
        var posts = posted_to(rule);
        var teammates = CHANNELS.some(function (channel) { return rule[channel]; });
        if (!teammates && posts.length) {
            sentences.push(interpolate(ngettext('Posted only to the channel %(channels)s, and sent to no teammate.',
                'Posted only to the channels %(channels)s, and sent to no teammate.', posts.length), { channels: join_names(posts) }, true));
        } else if (rule.audience == 'chosen') {
            var chosen = names(rule.user_ids || []);
            sentences.push(chosen ? interpolate(gettext('For %(names)s.'), { names: chosen }, true) :
                gettext('For chosen teammates, none of whom get it now.'));
        } else if (rule.audience == 'on_duty') {
            sentences.push(gettext('For whoever is on duty.'));
        } else if (rule.audience == 'assigned') {
            sentences.push(interpolate(gettext('For the teammates assigned to %(folder)s.'), { folder: place }, true));
        } else {
            sentences.push(interpolate(gettext('For everyone who gets %(folder)s.'), { folder: title }, true));
        }
        if (rule.escalate_minutes) {
            sentences.push(interpolate(
                ngettext('Escalates to managers if unread after %(minutes)s minute.',
                    'Escalates to managers if unread after %(minutes)s minutes.', rule.escalate_minutes),
                { minutes: rule.escalate_minutes },
                true
            ));
        }
        if (rule.active_schedule) {
            var banner_active = active_schedule_text(rule.active_schedule);
            if (banner_active) sentences.push(interpolate(gettext('Active %(schedule)s.'), { schedule: banner_active }, true));
        }
        if (teammates && posts.length) sentences.push(channels_sentence(posts));
        if (from_above) sentences.push(interpolate(gettext('It is the rule of %(folder)s.'), { folder: place }, true));
        return { rule: rule, from_above: from_above, reach: rule_reach(checkup, rule.rule_id, null), sentences: sentences };
    }

    // ================
    // = The estimate =
    // ================

    // The estimate's sentences from the server's answer (contract section 8, GET /team/notifications/estimate), for a
    // rule sending trigger: about how many a day for each teammate, where most come from, the sites liked as a whole
    // that put every story of theirs in Focus, and each limit or "how often" that keeps the number down, in the order
    // they act. Each is a whole sentence with its numbers in named placeholders and its own plural. fmt.number writes
    // a number in the reader's language with at most the decimals given, and fmt.list joins names.
    //
    // Past an hour limit the rest of that hour come in a summary for each site (apps/team/notify_send.py), so the
    // number can be more than the limit times 24, and the limit's sentence says so rather than naming a ceiling.
    //
    // liked_lines, for a Focus rule, are what the team's training likes there (common/team_training.js
    // liked_sentences), said after the sites liked as a whole and before the limits.
    function estimate_sentences(answer, trigger, fmt, liked_lines) {
        var days = answer.days || 30;
        var per_day = answer.per_day || 0;
        var lines = [];
        if (!answer.site_count) {
            lines.push(gettext('No site here would send these notifications now.'));
            return lines;
        }
        if (per_day <= 0) {
            lines.push(interpolate(ngettext('None of the stories of the last %(days)s day would have sent a notification.',
                'None of the stories of the last %(days)s days would have sent a notification.', days), { days: days }, true));
        } else {
            var decimals = per_day < 10 ? 1 : 0;
            var shown = Math.round(per_day * Math.pow(10, decimals)) / Math.pow(10, decimals);
            var values = { count: fmt.number(shown, decimals), days: days };
            lines.push(interpolate(answer.approximate ?
                (answer.on_duty ?
                    ngettext('About %(count)s notification a day while on duty, going by the stories of the last %(days)s days.',
                        'About %(count)s notifications a day while on duty, going by the stories of the last %(days)s days.', shown) :
                    ngettext('About %(count)s notification a day for each teammate, going by the stories of the last %(days)s days.',
                        'About %(count)s notifications a day for each teammate, going by the stories of the last %(days)s days.', shown)) :
                (answer.on_duty ?
                    ngettext('%(count)s notification a day while on duty, going by the stories of the last %(days)s days.',
                        '%(count)s notifications a day while on duty, going by the stories of the last %(days)s days.', shown) :
                    ngettext('%(count)s notification a day for each teammate, going by the stories of the last %(days)s days.',
                        '%(count)s notifications a day for each teammate, going by the stories of the last %(days)s days.', shown)), values, true));
            var sources = (answer.sites || []).map(function (site) { return site.feed_title; });
            if (sources.length) lines.push(interpolate(gettext('Most come from %(sites)s.'), { sites: fmt.list(sources) }, true));
        }
        var liked = (answer.liked_sites || []).slice(0, 3).map(function (site) { return site.feed_title; });
        var liked_count = Math.max(answer.liked_site_count || 0, liked.length);
        if (trigger == 'focus' && liked.length) {
            var more = liked_count - liked.length;
            if (more > 0) {
                lines.push(interpolate(ngettext('Every story from %(sites)s and %(count)s more site is in Focus, since the team likes those whole sites.',
                    'Every story from %(sites)s and %(count)s more sites is in Focus, since the team likes those whole sites.', more),
                { sites: fmt.list(liked), count: more }, true));
            } else if (liked.length == 1) {
                lines.push(interpolate(gettext('Every story from %(site)s is in Focus, since the team likes the whole site.'), { site: liked[0] }, true));
            } else {
                lines.push(interpolate(gettext('Every story from %(sites)s is in Focus, since the team likes those whole sites.'), { sites: fmt.list(liked) }, true));
            }
        }
        if (trigger == 'focus' && liked_lines) lines = lines.concat(liked_lines);
        (answer.limited_by || []).forEach(function (limit) {
            var sentence = limit_sentence(limit);
            if (sentence) lines.push(sentence);
        });
        return lines;
    }

    function limit_sentence(limit) {
        var value = limit.value;
        switch (limit.limit) {
            case 'notify_fetch_limit':
                return interpolate(ngettext('The team\'s limit of %(count)s story from a site each time it\'s checked keeps it down.',
                    'The team\'s limit of %(count)s stories from a site each time it\'s checked keeps it down.', value), { count: value }, true);
            case 'frequency':
                return {
                    min_15: gettext('Sending a summary every 15 minutes keeps it down.'),
                    hour_1: gettext('Sending a summary every hour keeps it down.'),
                    hour_6: gettext('Sending a summary every 6 hours keeps it down.'),
                    hour_12: gettext('Sending a summary every 12 hours keeps it down.'),
                    hour_24: gettext('Sending a summary once a day keeps it down.')
                }[value] || null;
            case 'source_hourly_limit':
                return interpolate(ngettext('The team\'s limit of %(count)s story an hour sent at once from each rule keeps it down. The rest of each hour come in a summary for each site.',
                    'The team\'s limit of %(count)s stories an hour sent at once from each rule keeps it down. The rest of each hour come in a summary for each site.', value), { count: value }, true);
            case 'notify_hourly_limit':
                return interpolate(ngettext('The team\'s limit of %(count)s notification an hour for each teammate keeps it down. The rest of each hour come in a summary for each site.',
                    'The team\'s limit of %(count)s notifications an hour for each teammate keeps it down. The rest of each hour come in a summary for each site.', value), { count: value }, true);
            default:
                return null;
        }
    }

    // ===============
    // = The limits  =
    // ===============

    // The limits drawn, each with its value, NewsBlur's default and its range (contract section 8, limits).
    function limit_rows(listing) {
        var limits = (listing && listing.limits) || {};
        return SHOWN_LIMITS.filter(function (name) { return !!limits[name]; }).map(function (name) {
            var limit = limits[name];
            return {
                name: name,
                value: limit.value,
                default_value: limit.default,
                least: limit.least,
                most: limit.most,
                at_default: limit.value === limit.default
            };
        });
    }

    function limits_at_default(rows) {
        return rows.every(function (row) { return row.at_default; });
    }

    function limit_title(name) {
        return {
            notify_hourly_limit: gettext('Team notifications for each teammate, an hour'),
            notify_fetch_limit: gettext('Stories from one site each time it\'s checked, for each teammate'),
            source_hourly_limit: gettext('Stories an hour from each rule, sent at once'),
            channel_hourly_limit: gettext('Posts to each channel, an hour'),
            channel_fetch_limit: gettext('Posts to each channel each time a site is checked')
        }[name] || name;
    }

    // A limit's hint: what it bounds where that needs saying, then its range and NewsBlur's default.
    function limit_hint(row) {
        var range = interpolate(gettext('From %(least)s to %(most)s. NewsBlur\'s default is %(default)s.'),
            { least: row.least, most: row.most, 'default': row.default_value }, true);
        var about = {
            notify_hourly_limit: gettext('On phones and browsers.'),
            source_hourly_limit: gettext('The rest of that hour come in a summary for each site.'),
            channel_hourly_limit: gettext('The rest of that hour come in the channel\'s summary when the hour ends.'),
            channel_fetch_limit: gettext('The rest come in the channel\'s summary when the hour ends.')
        }[row.name];
        return about ? about + ' ' + range : range;
    }

    // What the owner's limits look like to everyone else: NewsBlur's defaults, or who set them and when.
    function limits_line(listing, rows, owner_name, now, fmt) {
        if (limits_at_default(rows)) {
            return owner_name ? { message: gettext('These are NewsBlur\'s defaults. Only %(username)s, the owner, can change them.'), values: { username: owner_name } } :
                { message: gettext('These are NewsBlur\'s defaults. Only the team\'s owner can change them.'), values: {} };
        }
        var date = parse_date(listing && listing.limits_changed_date);
        var by = listing && listing.limits_changed_by;
        if (!date || !by) return { message: gettext('Set by the team\'s owner.'), values: {} };
        return {
            message: same_day(date, now) ? gettext('Set by %(username)s today at %(time)s.') : gettext('Set by %(username)s on %(date)s.'),
            values: { username: by.username, date: fmt.day(date), time: fmt.time(date) }
        };
    }

    // =========================
    // = Test notifications    =
    // =========================

    // When a refused test, or a teammate it skipped, can be sent one again, in the reader's own time (contract
    // section 8, retry_date).
    function retry_sentence(retry_value, now, fmt) {
        var date = parse_date(retry_value);
        if (!date) return null;
        var values = { date: fmt.day(date), time: fmt.time(date) };
        return interpolate(same_day(date, now) ? gettext('Try again at %(time)s.') : gettext('Try again on %(date)s at %(time)s.'), values, true);
    }

    // A refusal's sentences: the server's message, then when to try again where it says.
    function refusal_sentences(refusal, now, fmt) {
        var sentences = [refusal.message];
        var retry = retry_sentence(refusal.retry_date, now, fmt);
        if (retry) sentences.push(retry);
        return sentences;
    }

    // Whether a delivery reads "not received": a push with no acknowledgement two minutes after it was sent, or any
    // delivery still waiting to go two minutes after the test was made. An email is never "not received" for having
    // no acknowledgement, since its "I got it" may never be pressed (contract section 4).
    function not_received(channel, line, started, created_value, now) {
        var created = parse_date(created_value);
        var waited = !!created && seconds_between(now, created) >= TEST_WAIT_SECONDS;
        var outcome = line && line.outcome;
        if (started === false || outcome == 'pending' || outcome == 'sending') return waited;
        if (channel == 'email' || outcome != 'accepted' || line.acked_date) return false;
        var sent = parse_date(line.sent_date);
        return !!sent && seconds_between(now, sent) >= TEST_WAIT_SECONDS;
    }

    // One line of a test's results, for a channel or a device: its colour, whether it can still change on its own,
    // and its words.
    function test_line(channel, line, started, created_value, now, fmt) {
        line = line || {};
        var outcome = line.outcome;
        var push = channel != 'email';
        var view = function (tone, settled, words) { return { tone: tone, settled: settled, words: words }; };
        if (not_received(channel, line, started, created_value, now)) return view('wait', true, gettext('Not received.'));
        if (started === false || outcome == 'pending' || outcome == 'sending') return view('sending', false, gettext('Sending...'));
        if (!outcome) {
            return view('none', true, { phone: gettext('No phone to send to.'), browser: gettext('No browser to send to.') }[channel] ||
                gettext('No email to send to.'));
        }
        if (outcome == 'accepted') {
            var acked = parse_date(line.acked_date);
            if (acked && line.shown === false) return view('bad', true, gettext('It arrived, but notifications are off there.'));
            if (acked) {
                return view('good', true, interpolate(push ? gettext('Shown at %(time)s.') : gettext('Confirmed from the email at %(time)s.'),
                    { time: fmt.time(acked) }, true));
            }
            if (!push) return view('good', true, gettext('Email sent.'));
            return view('sending', false, channel == 'browser' ? gettext('Sent. Waiting for the browser to confirm it.') :
                gettext('Sent. Waiting for the phone to confirm it.'));
        }
        if (outcome.indexOf('refused:') === 0) {
            if (!push) return view('bad', true, gettext('The email couldn\'t be sent.'));
            return view('bad', true, contains(GONE_REFUSALS, outcome.slice('refused:'.length)) ?
                gettext('This device no longer takes notifications.') : gettext('The push service refused it.'));
        }
        var skipped = {
            'skipped:no_push': gettext('This app can\'t get notifications.'),
            'skipped:push_unavailable': gettext('Notifications for Android aren\'t available right now.'),
            'skipped:web_push_unavailable': gettext('Browser notifications aren\'t available right now.'),
            'skipped:no_address': gettext('No email address.'),
            'skipped:limit': gettext('A test email already went to them this hour.')
        }[outcome];
        if (skipped) return view('off', true, skipped);
        return view('bad', true, gettext('Not working.'));
    }

    function recipient_lines(recipient, created_value, now, fmt) {
        return CHANNELS.map(function (channel) {
            var line = recipient.channels && recipient.channels[channel];
            return { channel: channel, view: test_line(channel, line, recipient.started, created_value, now, fmt) };
        });
    }

    // Whether nothing in a test's results can change any more without a device answering: every delivery tried, and
    // every push confirmed or past its two minutes.
    function test_settled(test, now, fmt) {
        if (!test) return false;
        return (test.recipients || []).every(function (recipient) {
            var devices = (recipient.devices || []).every(function (device) {
                return test_line(device.channel, device, recipient.started, test.created_date, now, fmt).settled;
            });
            return devices && recipient_lines(recipient, test.created_date, now, fmt).every(function (line) { return line.view.settled; });
        });
    }

    // How long until a line of the results turns "not received" by itself, in seconds, or null when none will.
    function next_change_seconds(test, now) {
        if (!test) return null;
        var created = parse_date(test.created_date);
        var soonest = null;
        var consider = function (from) {
            if (!from) return;
            var left = TEST_WAIT_SECONDS - seconds_between(now, from);
            if (left > 0 && (soonest === null || left < soonest)) soonest = left;
        };
        (test.recipients || []).forEach(function (recipient) {
            var lines = CHANNELS.map(function (channel) {
                return { channel: channel, line: (recipient.channels && recipient.channels[channel]) || {} };
            }).concat((recipient.devices || []).map(function (device) { return { channel: device.channel, line: device }; }));
            lines.forEach(function (item) {
                var outcome = item.line.outcome;
                if (recipient.started === false || outcome == 'pending' || outcome == 'sending') consider(created);
                else if (item.channel != 'email' && outcome == 'accepted' && !item.line.acked_date) consider(parse_date(item.line.sent_date));
            });
        });
        return soonest;
    }

    function confirmed_on_device(recipient) {
        return ['phone', 'browser'].some(function (channel) {
            var line = recipient.channels && recipient.channels[channel];
            return !!(line && line.acked_date && line.shown !== false);
        });
    }

    // The sentence over a test's results.
    function test_summary(test, now, viewer_id, fmt) {
        if (!test) return gettext('Sending the test...');
        var recipients = test.recipients || [];
        var count = recipients.length;
        var settled = test_settled(test, now, fmt);
        var confirmed = recipients.filter(confirmed_on_device).length;
        if (count == 1 && recipients[0].user_id === viewer_id) {
            if (!settled) return gettext('Sent to you. Answers come in as each of your phones and browsers confirms it.');
            return confirmed ? gettext('Confirmed on your phone or browser.') : gettext('Not confirmed on any of your phones or browsers.');
        }
        if (!settled) {
            return interpolate(ngettext('Sent to %(count)s teammate. Answers come in as each phone and browser confirms it.',
                'Sent to %(count)s teammates. Answers come in as each phone and browser confirms it.', count), { count: count }, true);
        }
        return interpolate(ngettext('Confirmed on a phone or browser by %(confirmed)s of %(count)s teammate.',
            'Confirmed on a phone or browser by %(confirmed)s of %(count)s teammates.', count), { confirmed: confirmed, count: count }, true);
    }

    // ===========
    // = Devices =
    // ===========

    function platform_name(platform) {
        return {
            ios: gettext('iPhone or iPad'),
            mac: gettext('Mac'),
            android: gettext('Android'),
            web: gettext('Browser')
        }[platform] || gettext('Device');
    }

    function device_channel(device) {
        return PLATFORM_CHANNELS[device && device.platform] || 'phone';
    }

    // A device in a teammate's details, as the checkup gives it to the owner and managers, and to each person for
    // their own row: its state and reason, and when it last checked in and was last reached. Its state rests on its
    // last reach when it works and on its last report otherwise (contract section 5, as_of).
    function device_view(device, fmt) {
        var channel = device_channel(device);
        var tone = state_tone(device.state);
        var reported = parse_date(device.reported_date);
        var reached = parse_date(device.reached_date);
        var as_of = device.state == 'ok' ? device.reached_date : device.reported_date;
        return {
            channel: channel,
            tone: tone,
            glyph: GLYPHS[tone],
            name: device.name || platform_name(device.platform),
            platform: platform_name(device.platform),
            reason: reason_sentence(channel, { state: device.state, reason: device.reason, as_of: as_of }, fmt),
            dates: [
                reported ? interpolate(gettext('Last checked in on %(date)s.'), { date: fmt.day(reported) }, true) : null,
                reached ? interpolate(gettext('Last reached on %(date)s.'), { date: fmt.day(reached) }, true) : gettext('Nothing has reached it yet.')
            ].filter(function (line) { return !!line; })
        };
    }

    // ==================================
    // = A person's own notifications   =
    // ==================================

    // The person's own notifications dialog and the story list's options popover on a team site
    // (views/team_notify_yours_view.js) read the site's team_notifications from the feed list (contract section 3, "On
    // a team site the person sees"): one entry for each rule reaching them there, with the channels it names, the
    // ones they dropped and whether they turned it off. A site without the list has no team rules for the person and
    // reads as before.
    function has_team_entries(feed_attributes) {
        return !!feed_attributes && Array.isArray(feed_attributes.team_notifications) && feed_attributes.team_notifications.length > 0;
    }

    // An entry's block: a chip for each channel the rule names and no other, a switch for the whole rule, and on a
    // required rule every chip on and locked whatever was chosen before it was required (choices don't count then).
    // The switch is on while the rule sends them something: not turned off, and some channel left.
    function block_view(entry) {
        var named = CHANNELS.filter(function (channel) { return contains(entry.channels, channel); });
        var required = !!entry.required;
        var off = !required && !!entry.off;
        var chips = named.map(function (channel) {
            return { channel: channel, on: required || (!off && !contains(entry.dropped, channel)), locked: required };
        });
        var sending = chips.filter(function (chip) { return chip.on; }).length > 0;
        return { required: required, off: off || !sending, switch_on: required || sending, chips: chips };
    }

    // What a press on a block's control sends to POST /team/notifications/choice (contract section 8), or null when it
    // changes nothing: every control of a required rule is locked. The last chip on turns the whole rule off instead
    // of dropping its channel, so the switch goes off with it and turning it on again brings the chips back as they
    // were. Turning on a rule whose every channel was dropped takes them all back, so something arrives.
    function choice_change(entry, control, channel) {
        var view = block_view(entry);
        if (view.required) return null;
        if (control == 'switch') {
            if (view.switch_on) return { off: true };
            var change = { off: false };
            var any_left = view.chips.some(function (chip) { return !contains(entry.dropped, chip.channel); });
            if (!any_left) view.chips.forEach(function (chip) { change[chip.channel + '_off'] = false; });
            return change;
        }
        var chip = view.chips.filter(function (chip) { return chip.channel == channel; })[0];
        if (!chip || view.off) return null;
        if (!chip.on) {
            var back = {};
            back[channel + '_off'] = false;
            return back;
        }
        var others_on = view.chips.filter(function (other) { return other.on && other.channel != channel; }).length;
        if (!others_on) return { off: true };
        var drop = {};
        drop[channel + '_off'] = true;
        return drop;
    }

    // The entry as it reads once a change is sent and before the server answers, so the control shows it at once.
    function choice_applied(entry, change) {
        var applied = Object.assign({}, entry, { dropped: (entry.dropped || []).slice() });
        Object.keys(change || {}).forEach(function (key) {
            if (key == 'off') {
                applied.off = change.off;
                return;
            }
            var channel = key.replace(/_off$/, '');
            applied.dropped = applied.dropped.filter(function (dropped) { return dropped != channel; });
            if (change[key]) applied.dropped.push(channel);
        });
        return applied;
    }

    // The rule in one sentence, naming its place: "Every new story in City Hall, every hour." A site's own rule names
    // the site.
    function entry_sentence(entry, place) {
        var site = entry.place && entry.place.kind == 'site';
        var focus = entry.trigger == 'focus';
        var messages = site ? (focus ? {
            immediately: gettext('Only Focus stories from %(place)s, as they come.'),
            min_15: gettext('Only Focus stories from %(place)s, every 15 minutes.'),
            hour_1: gettext('Only Focus stories from %(place)s, every hour.'),
            hour_6: gettext('Only Focus stories from %(place)s, every 6 hours.'),
            hour_12: gettext('Only Focus stories from %(place)s, every 12 hours.'),
            hour_24: gettext('Only Focus stories from %(place)s, once a day.')
        } : {
            immediately: gettext('Every new story from %(place)s, as it comes.'),
            min_15: gettext('Every new story from %(place)s, every 15 minutes.'),
            hour_1: gettext('Every new story from %(place)s, every hour.'),
            hour_6: gettext('Every new story from %(place)s, every 6 hours.'),
            hour_12: gettext('Every new story from %(place)s, every 12 hours.'),
            hour_24: gettext('Every new story from %(place)s, once a day.')
        }) : (focus ? {
            immediately: gettext('Only Focus stories in %(place)s, as they come.'),
            min_15: gettext('Only Focus stories in %(place)s, every 15 minutes.'),
            hour_1: gettext('Only Focus stories in %(place)s, every hour.'),
            hour_6: gettext('Only Focus stories in %(place)s, every 6 hours.'),
            hour_12: gettext('Only Focus stories in %(place)s, every 12 hours.'),
            hour_24: gettext('Only Focus stories in %(place)s, once a day.')
        } : {
            immediately: gettext('Every new story in %(place)s, as it comes.'),
            min_15: gettext('Every new story in %(place)s, every 15 minutes.'),
            hour_1: gettext('Every new story in %(place)s, every hour.'),
            hour_6: gettext('Every new story in %(place)s, every 6 hours.'),
            hour_12: gettext('Every new story in %(place)s, every 12 hours.'),
            hour_24: gettext('Every new story in %(place)s, once a day.')
        });
        return { message: messages[entry.frequency] || messages.immediately, values: { place: place } };
    }

    // Who set an optional rule, and who made a required one required and where it can be changed (design 2, 7.5). An
    // account deleted since is never named.
    function entry_by(entry, place) {
        if (entry.required) {
            var by = entry.required_by && entry.required_by.username;
            return [
                by ? { message: gettext('Required by %(username)s for %(place)s.'), values: { username: by, place: place } } :
                    { message: gettext('Required for %(place)s.'), values: { place: place } },
                { message: gettext('You can change the rule in the settings of %(place)s. Everyone sees who changed it.'), values: { place: place } }
            ];
        }
        var set_by = entry.set_by && entry.set_by.username;
        return set_by ? [{ message: gettext('Set by %(username)s.'), values: { username: set_by } }] : [];
    }

    // The result line under the blocks and the person's own row: what reaches them on the site, every source together
    // as the server joins them (design 2, 1.5), read from the site's notification_types. A rule's phone is ios and
    // android both, so either is the phone.
    function result_sentence(notification_types) {
        var types = notification_types || [];
        var got = [];
        if (contains(types, 'ios') || contains(types, 'android')) got.push('phone');
        if (contains(types, 'web')) got.push('browser');
        if (contains(types, 'email')) got.push('email');
        var messages = {
            '': gettext('No notifications from %(site)s reach you.'),
            'phone': gettext('You get %(site)s on your phone.'),
            'browser': gettext('You get %(site)s in your browser.'),
            'email': gettext('You get %(site)s by email.'),
            'phone+browser': gettext('You get %(site)s on your phone and in your browser.'),
            'phone+email': gettext('You get %(site)s on your phone and by email.'),
            'browser+email': gettext('You get %(site)s in your browser and by email.'),
            'phone+browser+email': gettext('You get %(site)s on your phone, in your browser and by email.')
        };
        return { channels: got, message: messages[got.join('+')] };
    }

    // "From your team" in All Notifications: every rule reaching the person, once, from the team_notifications of
    // every site the feed list gives (feeds_attributes, a list of each site's fields). The same rule on several sites
    // carries the same choice, so the first site's entry stands for it, with the sites it reaches them on. Folders
    // come in the team's order and a site's own rule after them.
    function rules_reaching_me(feeds_attributes) {
        var by_rule = {};
        var order = [];
        (feeds_attributes || []).forEach(function (attributes) {
            if (!has_team_entries(attributes)) return;
            attributes.team_notifications.forEach(function (entry) {
                if (!by_rule[entry.rule_id]) {
                    by_rule[entry.rule_id] = { entry: entry, feed_ids: [] };
                    order.push(entry.rule_id);
                }
                by_rule[entry.rule_id].feed_ids.push(attributes.id);
            });
        });
        var listed = order.map(function (rule_id) { return by_rule[rule_id]; });
        return listed.sort(function (a, b) {
            var a_site = a.entry.place.kind == 'site', b_site = b.entry.place.kind == 'site';
            if (a_site != b_site) return a_site ? 1 : -1;
            if (a_site) return a.entry.rule_id - b.entry.rule_id;
            return compare_paths(a.entry.place.folder_path || [], b.entry.place.folder_path || []) || a.entry.rule_id - b.entry.rule_id;
        });
    }

    // ====================
    // = The browser card =
    // ====================

    // Whether the feed list's card offers this browser's notifications (views/team_notify_browser_card_view.js): a
    // team rule reaching the person sends them Browser (an entry naming browser that is required, or that they
    // haven't dropped browser from or turned off), they haven't answered "Not now" in this browser, and the browser
    // can still be asked: browser is 'ask' while its permission has never been answered, and 'home_screen' for Safari
    // in a tab on an iPhone or iPad, which is told how to get them instead. A browser already allowed or blocked, or
    // with no notifications at all, gets no card.
    function shows_browser_card(feeds_attributes, browser, dismissed) {
        if (dismissed || (browser != 'ask' && browser != 'home_screen')) return false;
        return (feeds_attributes || []).some(function (attributes) {
            return has_team_entries(attributes) && attributes.team_notifications.some(function (entry) {
                if (!contains(entry.channels, 'browser')) return false;
                return !!entry.required || (!entry.off && !contains(entry.dropped, 'browser'));
            });
        });
    }

    return {
        CHANNELS: CHANNELS,
        FREQUENCIES: FREQUENCIES,
        SHOWN_LIMITS: SHOWN_LIMITS,
        TEST_WAIT_SECONDS: TEST_WAIT_SECONDS,
        TEST_POLL_SECONDS: TEST_POLL_SECONDS,
        GLYPHS: GLYPHS,
        RULE_DEFAULTS: RULE_DEFAULTS,
        frequency_options: frequency_options,
        frequency_note: frequency_note,
        active_schedule_text: active_schedule_text,
        parse_date: parse_date,
        layout: layout,
        place_name: place_name,
        columns: columns,
        trigger_glyph: trigger_glyph,
        cell_of: cell_of,
        state_tone: state_tone,
        tone_word: tone_word,
        cell_view: cell_view,
        first_problem: first_problem,
        cell_sentence: cell_sentence,
        cell_channels: cell_channels,
        dropped_sentence: dropped_sentence,
        channel_name: channel_name,
        reason_sentence: reason_sentence,
        short_reason: short_reason,
        channel_cell: channel_cell,
        reaching: reaching,
        callout: callout,
        callout_title: callout_title,
        rule_sentences: rule_sentences,
        provenance: provenance,
        made_optional_note: made_optional_note,
        rule_for_place: rule_for_place,
        nearest_rule: nearest_rule,
        trigger_values: trigger_values,
        shown_trigger: shown_trigger,
        rule_has_choices: rule_has_choices,
        trigger_pick: trigger_pick,
        rule_params: rule_params,
        rule_reach: rule_reach,
        reach_sentence: reach_sentence,
        choice_sentence: choice_sentence,
        banner_line: banner_line,
        estimate_sentences: estimate_sentences,
        join_names: join_names,
        limit_rows: limit_rows,
        limits_at_default: limits_at_default,
        limit_title: limit_title,
        limit_hint: limit_hint,
        limits_line: limits_line,
        retry_sentence: retry_sentence,
        refusal_sentences: refusal_sentences,
        not_received: not_received,
        test_line: test_line,
        recipient_lines: recipient_lines,
        test_settled: test_settled,
        next_change_seconds: next_change_seconds,
        test_summary: test_summary,
        platform_name: platform_name,
        device_channel: device_channel,
        device_view: device_view,
        has_team_entries: has_team_entries,
        block_view: block_view,
        choice_change: choice_change,
        choice_applied: choice_applied,
        entry_sentence: entry_sentence,
        entry_by: entry_by,
        result_sentence: result_sentence,
        rules_reaching_me: rules_reaching_me,
        shows_browser_card: shows_browser_card
    };
});
