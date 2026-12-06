// prototype-yours.js: "Set by your team" in a teammate's own notifications (design 4.2 of notifications-design-2.md):
// the reader's notifications dialog (reader/reader_notifications.js, reference/priya-notifications.html) and the feed
// options popover's Notifications section (views/feed_options_popover.js, reference/priya-popover-feed.html) on a
// team site, with the person's own setting beside the team's rules that reach them, the channels of an optional rule
// to drop one by one and the whole rule to turn off, a required rule's lock and who to ask, and the result line.

(function (N) {

    var D = N.D, UI = N.UI;
    var esc = N.esc, icon = N.icon;

    // prototype-yours.js: the channel glyphs of views/feed_notification_view.js (NB-notification-channel-icon).
    var CHANNEL_SVG = {
        email: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><rect width="20" height="16" x="2" y="4" rx="2"></rect><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"></path></svg>',
        web: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"></path><path d="M2 12h20"></path></svg>',
        phone: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><rect width="14" height="20" x="5" y="2" rx="2" ry="2"></rect><path d="M12 18h.01"></path></svg>'
    };

    // prototype-yours.js: the person's own setting for the site, as views/feed_notification_view.js draws it, with its
    // "How often" row there while a channel is on (decision 13), in the product's own markup and words.
    var own_view = function (site_id, own, popover) {
        var li = function (kind, label, on) {
            return '<li class="NB-feed-notification-option NB-feed-notification-' + kind + ' NB-notification-channel-option' + (on ? ' NB-active' : '') + '" role="button" data-action="own-toggle" data-kind="' + kind + '">' +
                '<span class="NB-notification-channel-icon NB-notification-channel-' + kind + '" aria-hidden="true">' + CHANNEL_SVG[kind == 'web' ? 'web' : kind == 'email' ? 'email' : 'phone'] + '</span><span class="NB-notification-channel-label">' + label + '</span></li>';
        };
        var any_on = own.email || own.web || own.ios || own.android;
        var frequency = own.frequency || '';
        var note = N.frequency_note(frequency);
        var how_often = '<div class="NB-feed-notification-frequency' + (any_on ? '' : ' NB-hidden') + '"><div class="NB-feed-notification-frequency-label">How often</div>' +
            '<ul class="segmented-control NB-feed-notification-frequency-options" role="group" aria-label="How often">' + _.map(D.FREQUENCIES, function (f) {
                var active = f[0] == frequency;
                return '<li class="NB-feed-notification-frequency-option' + (active ? ' NB-active' : '') + '" data-action="own-frequency" data-frequency="' + f[0] + '" role="button" aria-pressed="' + active + '">' + f[1] + '</li>';
            }).join('') + '</ul><div class="NB-feed-notification-frequency-note' + (note ? '' : ' NB-hidden') + '">' + esc(note) + '</div></div>';
        return '<div class="NB-feed-notification"><div class="NB-feed-notification-controls">' +
            '<ul class="segmented-control NB-feed-notification-filter"><li class="NB-feed-notification-filter-unread' + (own.focus ? '' : ' NB-active') + '" role="button"><div class="NB-unread-icon"></div> Unread stories </li>' +
            '<li class="NB-feed-notification-filter-focus' + (own.focus ? ' NB-active' : '') + '" role="button"><div class="NB-focus-icon"></div> Focus </li></ul>' +
            '<ul class="segmented-control NB-feed-notification-types">' + li('email', 'Email', own.email) + li('web', 'Web', own.web) + li('ios', 'iOS', own.ios) + li('android', 'Android', own.android) + '</ul></div>' +
            (popover ? '' : N.favicon(site_id, 'NB-feed-icon') + '<div class="NB-feed-title">' + esc(D.SITES[site_id].title) + '</div><div class="NB-feed-frequency-icon"></div><div class="NB-feed-frequency">' + D.SITES[site_id].per_day + ' stories per day</div>') +
            how_often + '</div>';
    };

    // prototype-yours.js: the teammate's own row of the checkup (decision 21), in their notifications dialog: their
    // phone, browser and email as the team's checkup shows them, with their own devices named, and a test to themselves.
    var own_checkup = function () {
        var p = N.person(N.viewer_id());
        var reaching = N.rules_reaching(p.id);
        var cells = _.map(['phone', 'browser', 'email'], function (c) {
            return N.checkup_cell(p, c, reaching, false).replace(' data-action="open-cell"', '');
        }).join('');
        return '<div class="NB-fieldset NB-modal-submit"><fieldset><legend>Your checkup</legend><div class="NB-modal-section NB-team-notify-own-checkup">' +
            '<div class="NB-team-notify-own-checkup-text">How the team\'s notifications reach you, as your team\'s checkup shows it.</div>' +
            '<table class="NB-team-notify-checkup NB-team-notify-own-checkup-table"><tbody><tr>' + cells + '</tr></tbody></table>' +
            '<div class="NB-team-notify-own-checkup-foot">' + N.link('', icon('paper-plane') + 'Send yourself a test', ' data-action="test-self"') + '</div></div></fieldset></div>';
    };

    var switch_html = function (on, action, label, disabled) {
        return '<button type="button" class="NB-team-notify-switch' + (on ? ' NB-active' : '') + '" role="switch" aria-checked="' + on + '" aria-label="' + esc(label) + '" data-action="' + action + '"' + (disabled ? ' disabled' : '') + '><span></span></button>';
    };

    // prototype-yours.js: the channels of a rule, as this person gets them: an optional rule's are theirs to turn off
    // one by one; a required rule's are locked on.
    var rule_channel_chips = function (rule, person_id) {
        var choice = N.choice(person_id, rule.id);
        return '<div class="NB-team-notify-yours-chips">' + _.map(N.channels_of(rule), function (c) {
            var on = rule.required ? true : !choice.off && !choice[c];
            return '<button type="button" class="NB-team-notify-yours-chip' + (on ? ' NB-active' : '') + (rule.required ? ' NB-locked' : '') + '" data-action="yours-channel" data-rule="' + rule.id + '" data-channel="' + c + '"' +
                ' aria-pressed="' + on + '"' + (rule.required ? ' disabled data-tip="Required by ' + esc(rule.required_by || rule.set_by) + '"' : '') + '>' + icon(N.CHANNEL_ICONS[c]) + N.CHANNEL_NAMES[c] + (rule.required ? icon('lock') : '') + '</button>';
        }).join('') + '</div>';
    };

    // prototype-yours.js: one rule that reaches this person, in the blocks layout.
    var rule_block = function (rule, person_id, compact) {
        var choice = N.choice(person_id, rule.id);
        var off = !rule.required && choice.off;
        var place = N.place_name(rule);
        var right = rule.required ? '<span class="NB-team-notify-required-tag">' + icon('lock') + 'Required</span>' : switch_html(!off, 'yours-rule', 'Get ' + place + '\'s team notifications');
        var by = rule.required ?
            '<div class="NB-team-notify-yours-ask">' + icon('lock') + '<span>Required by <b>' + esc(N.name(rule.required_by || rule.set_by)) + '</b> for ' + esc(place) + '. You can change the rule in ' + esc(N.own(place)) + ' settings, and everyone sees who changed it. ' +
                'You can also turn NewsBlur off in your phone\'s settings; the team\'s checkup shows that.</span>' + (compact ? '' : N.link('', 'Open ' + esc(N.own(place)) + ' settings', ' data-action="open-editor" data-folder="' + rule.place + '"')) + '</div>' :
            '<div class="NB-team-notify-yours-by">Set by ' + esc(N.name(rule.set_by)) + '. ' + (off ? 'Turned off for you.' : 'Turn off the ones you don\'t want, or all of it.') + '</div>';
        return '<div class="NB-team-notify-yours-rule' + (off ? ' NB-team-notify-yours-off' : '') + '">' +
            '<div class="NB-team-notify-yours-head"><span class="NB-team-notify-yours-badge">' + icon('team') + 'Set by your team</span>' + right + '</div>' +
            '<div class="NB-team-notify-yours-sentence">' + N.rule_sentence(rule) + '</div>' +
            (off ? '' : rule_channel_chips(rule, person_id)) + by + '</div>';
    };

    // prototype-yours.js: the result line: every source together (design 1.5), in plain words.
    var result_line = function (site_id, rules, own, person_id) {
        var got = {};
        _.each(rules, function (r) { _.each(N.person_channels(r, person_id), function (c) { got[c] = 'team'; }); });
        if (own.ios || own.android) got.phone = got.phone || 'own';
        if (own.web) got.browser = got.browser || 'own';
        if (own.email) got.email = got.email || 'own';
        var channels = _.filter(['phone', 'browser', 'email'], function (c) { return got[c]; });
        var text = channels.length ? 'You get ' + esc(D.SITES[site_id].title) + ' ' + N.channel_words(channels, true) + '.' : 'You don\'t get notifications for ' + esc(D.SITES[site_id].title) + '.';
        return '<div class="NB-team-notify-result">' + icon(channels.length ? 'bell' : 'bell-slash') + '<span>' + text + '</span></div>';
    };

    // prototype-yours.js: the table layout: one row per source, Phone, Browser and Email across, and a last row with
    // what arrives. The same choices as the blocks, read as one grid.
    var sources_table = function (site_id, rules, own, person_id) {
        var cell = function (on, named, action, data, locked) {
            if (!named) return '<td><span class="NB-team-notify-table-none" aria-label="Not sent by this">–</span></td>';
            return '<td><button type="button" class="NB-team-notify-table-check' + (on ? ' NB-active' : '') + (locked ? ' NB-locked' : '') + '" data-action="' + action + '"' + data + (locked ? ' disabled' : '') + ' aria-pressed="' + on + '">' + icon(locked ? 'lock' : 'check') + '</button></td>';
        };
        var rows = _.map(rules, function (rule) {
            var choice = N.choice(person_id, rule.id);
            return '<tr><th><div class="NB-team-notify-table-source">' + icon('team') + '<div><b>' + esc(N.place_name(rule)) + '</b>, set by ' + esc(N.name(rule.set_by)) + '<div class="NB-team-notify-quiet">' + N.TRIGGER_NAMES[rule.trigger] + (rule.required ? ', required' : '') + '</div></div>' +
                (rule.required ? '' : switch_html(!choice.off, 'yours-rule', 'Get these')) + '</div></th>' +
                _.map(['phone', 'browser', 'email'], function (c) {
                    return cell(rule.required || (!choice.off && !choice[c]), rule[c], 'yours-channel', ' data-rule="' + rule.id + '" data-channel="' + c + '"', rule.required);
                }).join('') + '</tr>';
        }).join('');
        var own_row = '<tr><th><div class="NB-team-notify-table-source">' + icon('bell') + '<div><b>Your own</b><div class="NB-team-notify-quiet">Only you</div></div>' +
            '<ul class="segmented-control NB-feed-notification-filter NB-team-notify-table-filter"><li class="NB-feed-notification-filter-unread' + (own.focus ? '' : ' NB-active') + '" role="button">Unread</li><li class="NB-feed-notification-filter-focus' + (own.focus ? ' NB-active' : '') + '" role="button">Focus</li></ul></div></th>' +
            cell(own.ios || own.android, true, 'own-toggle', ' data-kind="ios"') + cell(own.web, true, 'own-toggle', ' data-kind="web"') + cell(own.email, true, 'own-toggle', ' data-kind="email"') + '</tr>';
        var got = function (c) {
            return _.any(rules, function (r) { return _.contains(N.person_channels(r, person_id), c); }) || (c == 'phone' ? own.ios || own.android : c == 'browser' ? own.web : own.email);
        };
        var total = '<tr class="NB-team-notify-table-total"><th>What you get</th>' + _.map(['phone', 'browser', 'email'], function (c) {
            return '<td>' + (got(c) ? icon('check') + N.CHANNEL_NAMES[c] : '<span class="NB-team-notify-quiet">No</span>') + '</td>';
        }).join('') + '</tr>';
        return '<table class="NB-team-notify-table"><thead><tr><th></th>' + _.map(['phone', 'browser', 'email'], function (c) { return '<th>' + icon(N.CHANNEL_ICONS[c]) + N.CHANNEL_NAMES[c] + '</th>'; }).join('') + '</tr></thead>' +
            '<tbody>' + rows + own_row + total + '</tbody></table>';
    };

    var site_for_state = function () { return N.S.state == 'required' ? 'superior' : 'council'; };
    var folder_of_site = function (site_id) { return _.find(D.FOLDERS, function (f) { return _.contains(f.sites, site_id); }); };

    // prototype-yours.js: the rules reaching the viewer on this site: the site's own rule, or the folder's.
    var rules_for_site = function (site_id, person_id) {
        var own_rule = N.rule_for('site:' + site_id);
        var rules = own_rule ? [own_rule] : _.compact([N.rule_for(folder_of_site(site_id).id)]);
        return _.filter(rules, function (r) { return r.trigger != 'off' && _.contains(N.audience(r), person_id); });
    };

    var team_site_section = function (site_id, popover) {
        var person_id = N.viewer_id();
        var rules = rules_for_site(site_id, person_id);
        var own = UI.own;
        if (!N.viewer().team) return own_view(site_id, own, popover);
        if (N.S.yours == 'table') {
            return '<div class="NB-team-notify-yours' + (popover ? ' NB-team-notify-yours-popover' : '') + '">' + sources_table(site_id, rules, own, person_id) + '</div>';
        }
        return '<div class="NB-team-notify-yours' + (popover ? ' NB-team-notify-yours-popover' : '') + '">' + _.map(rules, function (r) { return rule_block(r, person_id, popover); }).join('') +
            '<div class="NB-team-notify-own-label">Also notify me<span>Only you, on top of the team\'s</span></div></div>' + own_view(site_id, own, popover) + result_line(site_id, rules, own, person_id);
    };

    // prototype-yours.js: "From your team" in All Notifications: every rule reaching the person, each with its switch or
    // lock, above the reader's own list of sites with notifications.
    var from_your_team = function () {
        var person_id = N.viewer_id();
        var rules = N.rules_reaching(person_id);
        return '<div class="NB-notification-scope-section NB-team-notify-from-team"><div class="NB-notification-scope-label">' + icon('team') + 'From your team</div>' +
            _.map(rules, function (r) {
                var choice = N.choice(person_id, r.id);
                var channels = N.person_channels(r, person_id);
                return '<div class="NB-team-notify-from-row' + (!r.required && choice.off ? ' NB-team-notify-yours-off' : '') + '"><div class="NB-team-notify-from-text"><b>' + esc(N.place_name(r)) + '</b>' +
                    '<span>' + N.TRIGGER_NAMES[r.trigger] + (channels.length ? ', ' + N.channel_words(channels, true) : ', turned off for you') + '. Set by ' + esc(N.name(r.set_by)) + '.</span></div>' +
                    (r.required ? '<span class="NB-team-notify-required-tag">' + icon('lock') + 'Required</span>' : switch_html(!choice.off, 'yours-rule-any', 'Get ' + N.place_name(r) + '\'s team notifications')) +
                    '</div>';
            }).join('') + '</div>';
    };

    // prototype-yours.js: reader_notifications.js make_modal, with the team's part added. An account on no team keeps
    // today's dialog and its "Set these up for your whole team" callout.
    N.render_notifications_dialog = function () {
        var site_id = site_for_state();
        var all = N.S.state == 'all';
        var person_own_list = '<div class="NB-feed-notification-group">' + own_view('poynter', { email: true }, false) + '</div>';
        var team_callout = N.viewer().team ? '' : '<div class="NB-notifications-team-callout"><span class="NB-team-icon NB-team-icon-team" aria-hidden="true"></span><span class="NB-notifications-team-text">Set these up for your whole team</span><a href="#" class="NB-notifications-team-plans" data-action="none">See Premium Team</a></div>';
        return '<div id="simplemodal-overlay" class="simplemodal-overlay" data-action="close-modal"></div>' +
            '<div id="simplemodal-container" role="dialog" aria-modal="true" class="simplemodal-container NB-proto-small" data-scroll-key="yours" style="width: 600px; border-radius: 6px;">' +
            '<a class="modalCloseImg simplemodal-close" title="Close" role="button" data-action="close-modal"></a><div tabindex="-1" class="simplemodal-wrap" style="height: 100%; outline: 0px; width: 100%; overflow: visible;">' +
            '<div class="NB-modal-notifications NB-modal simplemodal-data" id="simplemodal-data"><div class="NB-tab NB-active NB-team-notify-yours-scroll">' +
                '<div class="NB-modal-feed-chooser-container"><div class="NB-feed-folder-picker" style="width: 250px; min-width: 0px; margin-bottom: 12px;"><button type="button" class="NB-feed-folder-picker-trigger"><span class="NB-feed-folder-picker-icon NB-feed-folder-picker-icon-feed">' + N.favicon(site_id) + '</span><span class="NB-feed-folder-picker-trigger-label">' + esc(D.SITES[site_id].title) + '</span></button></div></div>' +
                '<h2 class="NB-modal-title"><div class="NB-icon"></div>Notifications<div class="NB-icon-dropdown"></div></h2>' +
                '<div class="NB-fieldset NB-modal-submit"><fieldset><legend>Notification Preferences</legend><div class="NB-modal-section NB-modal-section-preferences"><div class="NB-preference NB-preference-notification-title-only"><div class="NB-preference-options"><div><input id="NB-pnt-1" type="radio" name="notification_title_only" value="0" checked><label for="NB-pnt-1">See the story title and a short content preview</label></div><div><input id="NB-pnt-2" type="radio" name="notification_title_only" value="1"><label for="NB-pnt-2">Only see the full story title</label></div></div><div class="NB-preference-label">Story preview<div class="NB-preference-sublabel"></div></div></div></div></fieldset></div>' +
                (N.viewer().team ? own_checkup() : '') +
                (all ? '' : '<div class="NB-fieldset NB-modal-submit"><fieldset><legend>Site Notifications</legend><div class="NB-modal-section NB-modal-section-site">' + team_site_section(site_id, false) + '</div></fieldset></div>') +
                '<div class="NB-fieldset NB-modal-submit"><fieldset><legend>All Notifications</legend><div class="NB-modal-section NB-modal-section-all">' + (N.viewer().team ? from_your_team() : '') + person_own_list + '</div></fieldset></div>' +
                team_callout +
            '</div></div></div></div>';
    };

    // prototype-yours.js: the feed options popover (reference/priya-popover-feed.html) with its Notifications section
    // replaced by the team's line, the person's own controls and the result line.
    N.render_popover = function (reference) {
        var site_id = 'council';
        var html = reference.replace(/inset: [^;"]*;?/, 'right: 24px; top: 40px;');
        var start = html.indexOf('<div class="NB-feedbar-options-notifications">');
        var end = html.indexOf('<div class="NB-popover-section NB-popover-section-auto-mark-read">');
        if (start < 0 || end < 0) return html;
        var section = '<div class="NB-feedbar-options-notifications">' + team_site_section(site_id, true) + '</div></div>';
        html = html.slice(0, start) + section + html.slice(end);
        // prototype-yours.js: the dumped popover is for Balloon Juice on the dev site; the prototype's site is Bayport's.
        return '<div class="NB-team-notify-popover-wrap">' + html + '</div>';
    };

})(window.NBN);
