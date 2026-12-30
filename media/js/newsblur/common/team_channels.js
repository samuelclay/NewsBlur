// team_channels.js: what the Channels group of the team dialog's Notifications tab (reader/reader_team.js
// make_channels_group) and "Also post to" in the rule editor show, from the server's answers (apps/team/views.py
// channels and the endpoints under /team/channels, contract section 10): each channel's state in words and colour,
// who added it, which places post there, the sentences of the confirms that ask before a channel or a Slack workspace
// goes, when a test post has landed, the Slack picker's rows, where coming back from Slack lands, what a rule's
// "Also post to" sends and what "Which folders post here?" saves. Kept free of the DOM so
// node/tests/team_channels.test.js can check it. Only someone on a team ever opens the tab, so an account on no team
// runs none of this.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_channels = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_channels.js: a test post is sent a moment after its answer, so the list is read again every
    // TEST_POLL_SECONDS for at most TEST_WAIT_SECONDS until it shows (contract section 10, POST /team/channels/test).
    var TEST_POLL_SECONDS = 2;
    var TEST_WAIT_SECONDS = 30;
    // team_channels.js: the refusals of connecting a webhook or provider channel that belong under one of its fields.
    var FIELD_REFUSALS = {
        invalid_channel_name: 'name',
        invalid_address: 'address',
        address_newsblur: 'address',
        address_not_public: 'address',
        invalid_email: 'email',
        invalid_credentials: 'credentials'
    };
    // team_channels.js: the colour of each state of a channel, as the checkup's marks are coloured
    // (team_notifications.js GLYPHS).
    var TONES = { active: 'good', failing: 'wait', paused: 'bad', quiet: 'none' };

    // The contract's dates are UTC, "2026-12-07T15:02:11Z".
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

    // A sentence with a day in it, the time alone when it is today, where the reader is.
    function dated(value, now, fmt, today_message, day_message, values) {
        var date = parse_date(value);
        if (!date) return null;
        var all = { date: fmt.day(date), time: fmt.time(date) };
        Object.keys(values || {}).forEach(function (name) { all[name] = values[name]; });
        return { message: same_day(date, now) ? today_message : day_message, values: all };
    }

    // =================
    // = One channel   =
    // =================

    // The workspace a Slack channel belongs to, from the list, or null.
    function workspace_of(listing, channel) {
        if (!channel || channel.kind != 'slack') return null;
        var found = null;
        ((listing && listing.workspaces) || []).forEach(function (workspace) {
            if (workspace.workspace_id === channel.workspace_id) found = workspace;
        });
        return found;
    }

    function channel_by_id(listing, channel_id) {
        var found = null;
        ((listing && listing.channels) || []).forEach(function (channel) {
            if (channel.channel_id === channel_id) found = channel;
        });
        return found;
    }

    // Who added a channel, or connected a workspace, and when (design 2, 6.0): "Added by priya on November 28.",
    // with "who has left the team" for someone no longer on it and "a former teammate" for an account deleted since.
    // members are the team's members as GET /team/ lists them. A Slack workspace says "Connected by".
    function added_sentence(person, value, members, now, fmt, connected) {
        var named = !!(person && person.username);
        var here = named && (members || []).some(function (member) { return member.user_id === person.user_id; });
        var messages;
        if (!named) {
            messages = connected ? [gettext('Connected by a former teammate today at %(time)s.'), gettext('Connected by a former teammate on %(date)s.')] :
                [gettext('Added by a former teammate today at %(time)s.'), gettext('Added by a former teammate on %(date)s.')];
        } else if (!here) {
            messages = connected ? [gettext('Connected by %(username)s, who has left the team, today at %(time)s.'), gettext('Connected by %(username)s, who has left the team, on %(date)s.')] :
                [gettext('Added by %(username)s, who has left the team, today at %(time)s.'), gettext('Added by %(username)s, who has left the team, on %(date)s.')];
        } else {
            messages = connected ? [gettext('Connected by %(username)s today at %(time)s.'), gettext('Connected by %(username)s on %(date)s.')] :
                [gettext('Added by %(username)s today at %(time)s.'), gettext('Added by %(username)s on %(date)s.')];
        }
        return dated(value, now, fmt, messages[0], messages[1], named ? { username: person.username } : {});
    }

    // A Slack workspace's line under its name: who connected it and when, or that Slack removed NewsBlur from it and
    // what mends that (contract section 10, workspaces).
    function workspace_sentences(workspace, members, now, fmt) {
        if (workspace.status == 'revoked') {
            return [
                dated(workspace.revoked_date, now, fmt, gettext('NewsBlur was removed from this Slack today at %(time)s.'),
                    gettext('NewsBlur was removed from this Slack on %(date)s.')) || { message: gettext('NewsBlur was removed from this Slack.'), values: {} },
                { message: gettext('Reconnect Slack to post to its channels again.'), values: {} }
            ];
        }
        var connected = added_sentence(workspace.connected_by, workspace.connected_date, members, now, fmt, true);
        return connected ? [connected] : [];
    }

    // The places whose rules post to a channel, by name, and how many more the reader doesn't get (contract section
    // 10, rules: a place is null where the asker doesn't get it). place_name names a rule's place.
    function channel_places(channel, place_name) {
        var names = [];
        var hidden = 0;
        ((channel && channel.rules) || []).forEach(function (rule) {
            if (!rule.place) {
                hidden += 1;
                return;
            }
            var name = place_name(rule.place);
            if (names.indexOf(name) == -1) names.push(name);
        });
        return { names: names, hidden: hidden };
    }

    // "Posts from Courts and Transit." under a channel. list joins names in the reader's language.
    function places_sentence(channel, place_name, list) {
        var places = channel_places(channel, place_name);
        var parts = places.names.slice();
        if (places.hidden) {
            parts.push(interpolate(ngettext('%(count)s place you don\'t get', '%(count)s places you don\'t get', places.hidden), { count: places.hidden }, true));
        }
        if (!parts.length) return gettext('No folder posts here yet.');
        return interpolate(gettext('Posts from %(places)s.'), { places: list(parts) }, true);
    }

    // What a post's outcome means, as a sentence (contract section 10, last_post). An outcome the server adds later
    // reads as the plain sentence at the end rather than its word.
    function outcome_sentence(outcome, channel, workspace) {
        var slack = channel && channel.kind == 'slack';
        var status = String(outcome || '').match(/^http_(\d{3})$/);
        if (status) return interpolate(gettext('The address refused it with status %(status)s.'), { status: status[1] }, true);
        switch (outcome) {
            case 'accepted':
                if (slack) return gettext('Slack took it.');
                if (channel && channel.kind == 'email_list') return gettext('The email went out.');
                return gettext('The address took it.');
            case 'unverified':
                return gettext('This email list hasn\'t been verified yet. Confirm the verification email sent to that address.');
            case 'gone':
                return gettext('The address answered that it is gone.');
            case 'unreachable':
                return slack ? gettext('Slack didn\'t answer. NewsBlur tries again.') : gettext('The address couldn\'t be reached, or answered with an error. NewsBlur tries again.');
            case 'redirect':
                return gettext('The address answered with a redirect, which NewsBlur never follows.');
            case 'error':
                return gettext('Sending it failed.');
            case 'too_large':
                return gettext('The post was too large to send, even cut down. That story was skipped.');
            case 'unreadable':
                return slack ? gettext('NewsBlur can no longer read its Slack connection. Reconnect Slack.') :
                    gettext('NewsBlur can no longer read this webhook\'s address. Give it its address again with Reconnect.');
            case 'rejected':
                return gettext('Slack refused that story\'s post, so the story was skipped. The channel keeps working.');
            case 'rate_limited':
                return gettext('Slack asked NewsBlur to wait, so posts to it wait a moment.');
            case 'slack_error':
                return gettext('Slack answered with an error. NewsBlur tries again.');
            case 'not_in_channel':
            case 'missing':
            case 'archived':
            case 'restricted':
            case 'missing_scope':
            case 'revoked':
                return paused_sentence(outcome, channel, workspace);
            default:
                return gettext('It didn\'t go through.');
        }
    }

    // Why a channel is paused and what mends it (contract section 10, paused_reason), with the channel's and the
    // workspace's names. A reason the server adds later reads as the plain sentence at the end.
    function paused_sentence(reason, channel, workspace) {
        var values = { name: channel.name, workspace: workspace ? workspace.name : '' };
        switch (reason) {
            case 'gone':
                return gettext('Its address answered that it is gone. Give it a new address with Reconnect.');
            case 'failing':
                return gettext('Every post to it failed for 3 days. Press Try again once it works.');
            case 'not_in_channel':
                return interpolate(gettext('NewsBlur was removed from the private channel %(name)s. Invite @NewsBlur back in Slack, then press Try again.'), values, true);
            case 'missing':
                return interpolate(gettext('Slack can\'t find %(name)s any more. If it\'s private, invite @NewsBlur back, then press Try again.'), values, true);
            case 'archived':
                return interpolate(gettext('Slack says %(name)s was archived. Unarchive it in Slack, then press Try again.'), values, true);
            case 'restricted':
                return workspace ? interpolate(gettext('The %(workspace)s Slack doesn\'t let apps post in %(name)s. Pick another channel, or ask your Slack admin.'), values, true) :
                    interpolate(gettext('Slack doesn\'t let apps post in %(name)s. Pick another channel, or ask your Slack admin.'), values, true);
            case 'missing_scope':
                return gettext('Slack didn\'t give NewsBlur the permissions it needs. Reconnect Slack, or ask your Slack admin.');
            case 'revoked':
                return workspace ? interpolate(gettext('NewsBlur was removed from the %(workspace)s Slack. Reconnect Slack to post here again.'), values, true) :
                    gettext('NewsBlur was removed from this Slack. Reconnect Slack to post here again.');
            case 'unsubscribed':
                return gettext('That email address unsubscribed from these alerts. Remove and re-add it if they want alerts again.');
            default:
                return gettext('Press Try again to post here again.');
        }
    }

    // What mends a paused channel: Reconnect Slack for a workspace Slack removed NewsBlur from or that lacks a
    // permission, Reconnect for a webhook whose address is gone, Try again otherwise.
    function mends_with(channel, workspace) {
        if (channel.kind == 'slack' && (channel.paused_reason == 'revoked' || channel.paused_reason == 'missing_scope' ||
            (workspace && workspace.status == 'revoked'))) return 'reconnect_slack';
        if (channel.kind == 'webhook' && channel.paused_reason == 'gone') return 'reconnect';
        return 'try_again';
    }

    // A channel's state in words and colour (contract section 10): paused with why, red; failing while NewsBlur keeps
    // trying, amber; working with when it last posted, green; nothing posted yet, grey. A last post that didn't go
    // through says why under the state, unless it is why the channel is paused.
    function channel_state(channel, workspace, now, fmt) {
        var lines = [];
        var tone;
        var last = channel.last_post;
        if (channel.status == 'paused') {
            tone = TONES.paused;
            var paused = dated(channel.paused_date, now, fmt, gettext('Paused today at %(time)s.'), gettext('Paused on %(date)s.'));
            lines.push(paused || { message: gettext('Paused.'), values: {} });
            lines.push({ message: paused_sentence(channel.paused_reason, channel, workspace), values: {} });
            return { tone: tone, lines: lines };
        }
        if (channel.failures > 0) {
            tone = TONES.failing;
            lines.push(dated(channel.failing_since, now, fmt, gettext('Failing since %(time)s. NewsBlur keeps trying.'),
                gettext('Failing since %(date)s. NewsBlur keeps trying.')) || { message: gettext('Failing. NewsBlur keeps trying.'), values: {} });
        } else if (!last) {
            return { tone: TONES.quiet, lines: [{ message: gettext('Nothing posted yet.'), values: {} }] };
        } else {
            tone = TONES.active;
            lines.push(dated(channel.last_accepted_date, now, fmt, gettext('Working. Last post went through today at %(time)s.'),
                gettext('Working. Last post went through on %(date)s.')) || { message: gettext('Working.'), values: {} });
        }
        if (last && last.outcome != 'accepted') {
            lines.push({ message: last_post_sentence(last), values: {} });
            lines.push({ message: outcome_sentence(last.outcome, channel, workspace), values: {} });
        }
        return { tone: tone, lines: lines };
    }

    // What the last post was, ahead of why it didn't go through.
    function last_post_sentence(last) {
        return {
            test: gettext('The last test post didn\'t go through.'),
            connected: gettext('The first post after it was picked didn\'t go through.')
        }[last.event] || gettext('The last story post didn\'t go through.');
    }

    // Which of a channel's actions show, for every teammate alike (decision 32): while the team's plan has ended only
    // Remove (can_change false). A webhook is reconnected and has its secret rolled; a Slack channel is mended through
    // its workspace. Try again shows on a paused channel and Send a test post on any other. On a channel of a Slack
    // workspace NewsBlur was removed from, both are offered and say why they can't (blocked).
    function channel_actions(listing, channel) {
        var can_change = !!(listing && listing.can_change);
        var workspace = workspace_of(listing, channel);
        var paused = channel.status == 'paused';
        var webhook = channel.kind == 'webhook';
        return {
            test: can_change && !paused,
            try_again: can_change && paused,
            rename: can_change,
            reconnect: can_change && webhook,
            roll: can_change && webhook,
            deliveries: true,
            remove: true,
            blocked: can_change && !webhook && !!workspace && workspace.status == 'revoked'
        };
    }

    // ==================================
    // = Removing a channel, and Slack  =
    // ==================================

    // Whether a rule sends to no teammate, so posting to channels is all it does: an Off rule is never one (it quiets
    // the folders above it), as apps/team/channel_edits.py _sends_to_nobody judges.
    function sends_to_nobody(rule) {
        return rule.trigger != 'off' && !rule.phone && !rule.browser && !rule.email;
    }

    // The rules that go when these channels go: each the list marks goes_with_channel, and each rule of the tab's
    // listing that sends to no teammate and posts only to these channels (a rule posting to two channels of one Slack
    // workspace goes when the workspace is disconnected, though neither channel alone takes it). Each is {rule_id,
    // place}, the place null where the reader doesn't get it.
    function rules_going(listing, channel_ids, notify_rules) {
        var going = [];
        var seen = {};
        var add = function (rule_id, place) {
            if (seen[rule_id]) return;
            seen[rule_id] = true;
            going.push({ rule_id: rule_id, place: place });
        };
        var places = {};
        channel_ids.forEach(function (channel_id) {
            var channel = channel_by_id(listing, channel_id);
            ((channel && channel.rules) || []).forEach(function (entry) {
                places[entry.rule_id] = entry.place;
                if (entry.goes_with_channel) add(entry.rule_id, entry.place);
            });
        });
        (notify_rules || []).forEach(function (rule) {
            if (!(rule.rule_id in places) || !sends_to_nobody(rule)) return;
            var ids = rule.channel_ids || [];
            if (ids.length && ids.every(function (id) { return channel_ids.indexOf(id) != -1; })) add(rule.rule_id, rule.place);
        });
        return going;
    }

    // The names of the rules that go, for the confirm: a place by its name, and the rest counted.
    function going_names(going, place_name) {
        var names = [];
        var hidden = 0;
        going.forEach(function (rule) {
            if (rule.place) names.push(place_name(rule.place));
            else hidden += 1;
        });
        if (hidden) names.push(interpolate(ngettext('%(count)s place you don\'t get', '%(count)s places you don\'t get', hidden), { count: hidden }, true));
        return names;
    }

    // The confirm in place before a channel goes (design 2, 6.0), from what the list says before anything changes:
    // "Remove #courts-alerts? Courts and Transit post their stories there, and stop. Transit's rule only posted to
    // #courts-alerts, so it goes too. Anyone on the team can add the channel again."
    function remove_question(listing, channel, notify_rules, place_name, list) {
        var places = channel_places(channel, place_name);
        var parts = places.names.slice();
        if (places.hidden) parts.push(interpolate(ngettext('%(count)s place you don\'t get', '%(count)s places you don\'t get', places.hidden), { count: places.hidden }, true));
        var count = places.names.length + places.hidden;
        var sentences = [count ?
            interpolate(ngettext('%(places)s posts its stories there, and stops.', '%(places)s post their stories there, and stop.', count), { places: list(parts) }, true) :
            gettext('No folder posts there.')];
        var going = going_names(rules_going(listing, [channel.channel_id], notify_rules), place_name);
        if (going.length) {
            sentences.push(interpolate(ngettext('%(places)s\'s rule only posted to %(name)s, so it goes too.',
                'The rules of %(places)s only posted to %(name)s, so they go too.', going.length), { places: list(going), name: channel.name }, true));
        }
        sentences.push(gettext('Anyone on the team can add the channel again.'));
        return {
            question: interpolate(gettext('Remove %(name)s?'), { name: channel.name }, true),
            detail: sentences.join(' '),
            button: interpolate(gettext('Remove %(name)s'), { name: channel.name }, true)
        };
    }

    // The confirm in place before a Slack workspace is disconnected (contract section 10): "Disconnect the Harbor
    // Dispatch Slack? Its 2 channels stop getting posts: #courts-alerts (Courts, Transit) and #transit-desk (Transit).
    // Transit's rule only posted to Slack, so it goes too. Anyone on the team can add it again."
    function disconnect_question(listing, workspace, notify_rules, place_name, list) {
        var channels = ((listing && listing.channels) || []).filter(function (channel) {
            return channel.kind == 'slack' && channel.workspace_id === workspace.workspace_id;
        });
        var sentences = [];
        if (channels.length) {
            var each = channels.map(function (channel) {
                var places = channel_places(channel, place_name);
                var parts = places.names.slice();
                if (places.hidden) parts.push(interpolate(ngettext('%(count)s place you don\'t get', '%(count)s places you don\'t get', places.hidden), { count: places.hidden }, true));
                return parts.length ? interpolate(gettext('%(name)s (%(places)s)'), { name: channel.name, places: parts.join(', ') }, true) : channel.name;
            });
            sentences.push(interpolate(ngettext('Its %(count)s channel stops getting posts: %(channels)s.', 'Its %(count)s channels stop getting posts: %(channels)s.', channels.length),
                { count: channels.length, channels: list(each) }, true));
            var going = going_names(rules_going(listing, channels.map(function (channel) { return channel.channel_id; }), notify_rules), place_name);
            if (going.length) {
                sentences.push(interpolate(ngettext('%(places)s\'s rule only posted to Slack, so it goes too.',
                    'The rules of %(places)s only posted to Slack, so they go too.', going.length), { places: list(going) }, true));
            }
        } else {
            sentences.push(gettext('None of its channels get posts now.'));
        }
        sentences.push(gettext('Anyone on the team can add it again.'));
        return {
            question: interpolate(gettext('Disconnect the %(name)s Slack?'), { name: workspace.name }, true),
            detail: sentences.join(' ')
        };
    }

    // The notice over the channels while any is paused (decision 36), naming them.
    function paused_notice(listing, list) {
        var paused = ((listing && listing.channels) || []).filter(function (channel) { return channel.status == 'paused'; });
        if (!paused.length) return null;
        return interpolate(ngettext('%(channels)s is paused and gets no posts until someone mends it. Its row says how.',
            '%(channels)s are paused and get no posts until someone mends them. Their rows say how.', paused.length),
        { channels: list(paused.map(function (channel) { return channel.name; })) }, true);
    }

    // ================
    // = A test post  =
    // ================

    // Whether a test post shows now, sent when the list the page drew said baseline (the channel's last_post then): its
    // last post is a test, and not the test the list already had. Told apart by the server's own dates, so the
    // reader's clock being off never hides it.
    function test_landed(channel, baseline) {
        var last = channel && channel.last_post;
        if (!last || last.event != 'test') return false;
        if (!baseline || baseline.event != 'test') return true;
        return last.date != baseline.date;
    }

    // Whether a test post still waiting is read again after reads reads of the list, one every TEST_POLL_SECONDS:
    // until TEST_WAIT_SECONDS of them have gone by.
    function test_reads_again(reads) {
        return reads < TEST_WAIT_SECONDS / TEST_POLL_SECONDS;
    }

    // A test post's outcome once it landed, in words.
    function test_sentences(channel, workspace, now, fmt) {
        var last = channel.last_post;
        var when = dated(last.date, now, fmt, gettext('Test post sent today at %(time)s.'), gettext('Test post sent on %(date)s.')) ||
            { message: gettext('Test post sent.'), values: {} };
        return [when, { message: last.outcome == 'accepted' ?
            (channel.kind == 'slack' ? gettext('It showed up in Slack.') :
                channel.kind == 'email_list' ? gettext('The test email was sent.') : gettext('The address took it.')) :
            outcome_sentence(last.outcome, channel, workspace), values: {} }];
    }

    // =========================
    // = Slack: the picker     =
    // =========================

    // The rows of the picker (contract section 10, GET /team/channels/slack/channels): exactly the channels Slack
    // listed, by name, filtered by what the search holds (a part of the name, with or without its #, in any case).
    // One the team has already is marked and can't be picked again.
    function picker_rows(answer, query) {
        var wanted = String(query || '').trim().toLowerCase().replace(/^#/, '');
        return ((answer && answer.channels) || []).filter(function (channel) {
            if (!wanted) return true;
            return String(channel.name || '').toLowerCase().replace(/^#/, '').indexOf(wanted) != -1;
        }).map(function (channel) {
            return {
                slack_channel_id: channel.slack_channel_id,
                name: channel.name,
                is_private: !!channel.is_private,
                members: typeof channel.members == 'number' ? channel.members : null,
                picked: channel.channel_id !== null && channel.channel_id !== undefined
            };
        });
    }

    // =========================
    // = Slack: coming back    =
    // =========================

    var LANDING_FAILURES = ['not_found', 'slack_unavailable', 'notifications_inactive', 'invalid_state', 'expired',
        'enterprise_install', 'missing_scope', 'slack_error'];

    // Where the server sent the browser back to from Slack (contract section 10, "Add to Slack"), from the page's
    // query (get reads one of its values): a workspace connected, cancelled, or failed with a reason. Anything else is
    // null.
    function slack_landing(get) {
        if (get('next') != 'team') return null;
        var slack = get('slack');
        if (!slack) return null;
        if (slack == 'cancelled') return { kind: 'cancelled' };
        if (slack == 'failed') return { kind: 'failed', reason: get('reason') || '' };
        if (!/^\d+$/.test(slack)) return null;
        return { kind: 'workspace', workspace_id: parseInt(slack, 10) };
    }

    // The page's address with what coming back from Slack added taken out, so a reload doesn't land again.
    function tidied_address(pathname, search, hash) {
        var kept = String(search || '').replace(/^\?/, '').split('&').filter(function (pair) {
            var name = decodeURIComponent(pair.split('=')[0] || '');
            return pair && ['next', 'team_tab', 'slack', 'reason'].indexOf(name) == -1;
        });
        return pathname + (kept.length ? '?' + kept.join('&') : '') + (hash || '');
    }

    // The workspace a landing opens the picker on: one of this team's, or null, so a workspace of another team
    // never opens here.
    function landing_workspace(landing, listing) {
        if (!landing || landing.kind != 'workspace') return null;
        var found = null;
        ((listing && listing.workspaces) || []).forEach(function (workspace) {
            if (workspace.workspace_id === landing.workspace_id) found = workspace;
        });
        return found;
    }

    // What a cancelled or failed landing says in the Channels group.
    function landing_sentence(landing) {
        if (!landing) return null;
        if (landing.kind == 'cancelled') return gettext('Slack wasn\'t connected. You pressed Cancel in Slack.');
        if (landing.kind != 'failed') return null;
        switch (LANDING_FAILURES.indexOf(landing.reason) == -1 ? '' : landing.reason) {
            case 'not_found':
                return gettext('Slack didn\'t connect: you\'re not on this team, or not signed in. Try again.');
            case 'slack_unavailable':
                return gettext('Slack didn\'t connect: Slack isn\'t available right now. Try again.');
            case 'notifications_inactive':
                return gettext('Slack didn\'t connect: the team\'s plan has ended. Try again.');
            case 'invalid_state':
                return gettext('Slack didn\'t connect: the Add to Slack you started was finished in another browser or already used. Try again.');
            case 'expired':
                return gettext('Slack didn\'t connect: more than 10 minutes passed since Add to Slack. Try again.');
            case 'enterprise_install':
                return gettext('Slack didn\'t connect: NewsBlur connects one Slack workspace at a time, not a whole Enterprise Grid organization. Try again.');
            case 'missing_scope':
                return gettext('Slack didn\'t connect: Slack didn\'t give NewsBlur the permissions it needs, so ask your Slack admin. Try again.');
            case 'slack_error':
                return gettext('Slack didn\'t connect: Slack didn\'t answer. Try again.');
            default:
                return gettext('Slack didn\'t connect. Try again.');
        }
    }

    // Where signing in takes a visitor who opened the team dialog's address signed out (the apps' "Manage channels on
    // the web"): the same address, carried by the log in and sign up forms' next. Only a tab name is carried.
    function team_next_after_login(team_tab) {
        return '/?next=team' + (/^[a-z]+$/.test(team_tab || '') ? '&team_tab=' + team_tab : '');
    }

    // "Add to Slack" and "Reconnect Slack" open the server's start address in the same tab.
    function slack_start_address(team_id) {
        return '/team/channels/slack/start?team_id=' + encodeURIComponent(team_id);
    }

    // =======================
    // = Rules and channels  =
    // =======================

    // The chips of a rule's "Also post to": every channel the team has, in the list's order, on when the rule posts
    // there, and any channel the rule names that the list doesn't (read from the rule's own channels) after them, so
    // it can still be turned off.
    function post_chips(rule, listing) {
        var ids = (rule && rule.channel_ids) || [];
        var chips = ((listing && listing.channels) || []).map(function (channel) {
            return {
                channel_id: channel.channel_id,
                name: channel.name,
                kind: channel.kind,
                paused: channel.status == 'paused',
                is_critical: !!channel.is_critical,
                verified: channel.verified !== false,
                on: ids.indexOf(channel.channel_id) != -1
            };
        });
        ((rule && rule.channels) || []).forEach(function (channel) {
            if (chips.some(function (chip) { return chip.channel_id === channel.channel_id; })) return;
            chips.push({ channel_id: channel.channel_id, name: channel.name, kind: channel.kind, paused: channel.status == 'paused', on: true });
        });
        return chips;
    }

    // The rule's whole channel list after one chip changes (contract section 8: channel_ids is sent as a whole list),
    // in the order the chips show them.
    function toggled_channel_ids(rule, listing, channel_id) {
        var ids = ((rule && rule.channel_ids) || []).slice();
        var on = ids.indexOf(channel_id) == -1;
        ids = on ? ids.concat([channel_id]) : ids.filter(function (id) { return id !== channel_id; });
        var order = post_chips({ channel_ids: ids, channels: rule && rule.channels }, listing).map(function (chip) { return chip.channel_id; });
        return order.filter(function (id) { return ids.indexOf(id) != -1; });
    }

    // What choosing or clearing a folder in "Which folders post here?" saves (design 7.6). A folder whose rule
    // already says so changes nothing. A folder with a rule gains or loses the channel, sending the rule's whole
    // list. A folder with no rule gets an "Every new story" rule that sends to no teammate and only posts there. A
    // rule left sending to no teammate and posting nowhere is removed, as removing the channel would remove it. An Off
    // rule posts nothing, so it is left alone.
    function folder_post_change(rule, channel_id, on, listing) {
        if (!rule) {
            if (!on) return { action: 'none' };
            return { action: 'save', fields: { trigger: 'every', phone: false, browser: false, email: false, channel_ids: [channel_id] } };
        }
        if (rule.trigger == 'off') return { action: 'none' };
        var ids = rule.channel_ids || [];
        if ((ids.indexOf(channel_id) != -1) == on) return { action: 'none' };
        var after = toggled_channel_ids(rule, listing, channel_id);
        if (!on && !after.length && sends_to_nobody(rule)) return { action: 'remove' };
        return { action: 'save', fields: { channel_ids: after } };
    }

    // The folders "Which folders post here?" offers, each on when its own rule posts to the channel. folders are the
    // Folders tab's listing's, rule_of gives a folder's own rule, and title names it.
    function folder_chips(folders, rule_of, channel_id, title) {
        return (folders || []).filter(function (folder) { return folder.id !== null && folder.id !== undefined; }).map(function (folder) {
            var rule = rule_of(folder.id);
            return {
                folder_id: folder.id,
                title: title(folder),
                on: !!rule && (rule.channel_ids || []).indexOf(channel_id) != -1,
                off_rule: !!rule && rule.trigger == 'off'
            };
        });
    }

    // Where a webhook's refusal shows: under its name, under its address, or under the sheet's buttons.
    function refusal_field(reason) {
        return FIELD_REFUSALS[reason] || null;
    }

    // ===============================
    // = How a post looks in Slack   =
    // ===============================

    // The parts of a story's post in Slack (contract section 10, "What a Slack channel is posted"): its title, the
    // first 200 characters of its text, cut at a word, beside its picture, a line with the site, the author, the
    // rule's folder and, for a Focus rule, why the story is in Focus, and the button. story holds title, text, image,
    // site and author; focus_reason is the phrase, or null.
    function slack_post(story, folder, focus_reason) {
        var text = String(story.text || '').replace(/\s+/g, ' ').trim();
        if (text.length > 200) text = text.slice(0, 200).replace(/\s+\S*$/, '') + '…';
        var context = [story.site, story.author, folder].filter(function (part) { return !!part; });
        return {
            title: story.title,
            excerpt: text,
            image: story.image || null,
            context: context,
            focus: focus_reason ? interpolate(gettext('In Focus for the team: %(why)s'), { why: focus_reason }, true) : null,
            button: gettext('Open in NewsBlur')
        };
    }

    return {
        TEST_POLL_SECONDS: TEST_POLL_SECONDS,
        TEST_WAIT_SECONDS: TEST_WAIT_SECONDS,
        parse_date: parse_date,
        workspace_of: workspace_of,
        channel_by_id: channel_by_id,
        added_sentence: added_sentence,
        workspace_sentences: workspace_sentences,
        channel_places: channel_places,
        places_sentence: places_sentence,
        outcome_sentence: outcome_sentence,
        paused_sentence: paused_sentence,
        mends_with: mends_with,
        channel_state: channel_state,
        channel_actions: channel_actions,
        sends_to_nobody: sends_to_nobody,
        rules_going: rules_going,
        remove_question: remove_question,
        disconnect_question: disconnect_question,
        paused_notice: paused_notice,
        test_landed: test_landed,
        test_reads_again: test_reads_again,
        test_sentences: test_sentences,
        picker_rows: picker_rows,
        slack_landing: slack_landing,
        tidied_address: tidied_address,
        landing_workspace: landing_workspace,
        landing_sentence: landing_sentence,
        slack_start_address: slack_start_address,
        team_next_after_login: team_next_after_login,
        post_chips: post_chips,
        toggled_channel_ids: toggled_channel_ids,
        folder_post_change: folder_post_change,
        folder_chips: folder_chips,
        refusal_field: refusal_field,
        slack_post: slack_post
    };
});
