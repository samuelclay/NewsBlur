// prototype-team.js: the team dialog's notification screens (design 7.1 to 7.4 and 7.6, as notifications-design-2.md
// changes them): the Notifications group in a folder's settings and a single site's rule, the Notifications tab with
// its callout, checkup, rules, channels and limits, sending a test, and connecting channels. The dialog is drawn with
// reader_team.js's own markup (reference/maya-folder-courts.html, reference/maya-coverage.html).

(function (N) {

    var D = N.D, UI = N.UI;
    var esc = N.esc, icon = N.icon;

    // =================
    // = The dialog    =
    // =================

    // prototype-team.js: reader_team.js make_modal and tabs(), with Notifications after Coverage for every role.
    N.team_dialog = function (active, body, options) {
        options = options || {};
        var tabs = [['members', 'Members'], ['folders', 'Folders'], ['coverage', 'Coverage'], ['notifications', 'Notifications'], ['activity', 'Activity'], ['billing', 'Billing']];
        var status = N.UI.status ? '<div role="status" class="NB-preferences-status NB-visible NB-saved">' + N.UI.status + '</div>' : '<div role="status" class="NB-preferences-status"></div>';
        return '<div id="simplemodal-overlay" class="simplemodal-overlay" data-action="close-modal"></div>' +
            '<div id="simplemodal-container" role="dialog" aria-modal="true" class="simplemodal-container" data-scroll-key="' + (options.key || active) + '" style="width: 960px; border-radius: 6px;">' +
                '<a class="modalCloseImg simplemodal-close" title="Close" role="button" data-action="close-modal"></a>' +
                '<div tabindex="-1" class="simplemodal-wrap" style="height: 100%; outline: 0px; width: 100%; overflow: visible;">' +
                    '<div class="NB-modal-preferences NB-modal-team NB-modal simplemodal-data" id="simplemodal-data">' +
                        '<div class="NB-modal-tabs">' + status + _.map(tabs, function (tab) {
                            return '<div role="tab" tabindex="0" data-action="tab" data-tab="' + tab[0] + '" class="NB-modal-tab NB-modal-tab-' + tab[0] + (tab[0] == active ? ' NB-active' : '') + '">' + tab[1] + '</div>';
                        }).join('') + '</div>' +
                        '<h2 class="NB-modal-title"><div class="NB-icon"></div>Team</h2>' +
                        '<div class="NB-team-body"><div class="NB-tab NB-tab-' + active + ' NB-active">' + body + '</div></div>' +
                    '</div>' +
                '</div>' +
            '</div>';
    };

    // ======================
    // = Folder settings    =
    // ======================

    // prototype-team.js: reader_team.js make_folder_crumbs, with a third level for a single site's rule.
    var crumbs = function (f, site_id) {
        var back = '<button type="button" class="NB-team-crumb-link NB-team-folders-back" data-action="crumb-folders">' + icon('back') + 'Folders</button>';
        var sep = '<span class="NB-team-crumb-sep" aria-hidden="true">›</span>';
        var return_link = UI.from_tab ? N.link('NB-team-crumb-return', 'Back to Notifications', ' data-action="back-notifications"') : '';
        if (site_id) {
            return '<div class="NB-team-crumbs">' + back + sep +
                '<button type="button" class="NB-team-crumb-link" data-action="crumb-folder">' + icon('folder') + esc(f.name) + '</button>' + sep +
                '<span class="NB-team-crumb-current">' + N.favicon(site_id, 'NB-team-notify-crumb-favicon') + '<span class="NB-team-crumb-title" dir="auto">' + esc(D.SITES[site_id].title) + '</span></span>' +
                '<span class="NB-team-crumb-sub">Notifications for one site</span>' + return_link + '</div>';
        }
        var parent = f.parent ? N.folder(f.parent).name : D.TEAM.name;
        return '<div class="NB-team-crumbs">' + back + sep + '<span class="NB-team-crumb-current"><span class="NB-team-icon NB-team-icon-folder NB-team-notify-crumb-folder" aria-hidden="true"></span>' +
            '<span class="NB-team-crumb-title" dir="auto">' + esc(f.name) + '</span></span><span class="NB-team-crumb-sub">Team folder in ' + esc(parent) + '</span>' + return_link + '</div>';
    };

    // prototype-team.js: the groups above Notifications, as reader_team.js draws them for the owner (editable) and for
    // a member (read only, under "Managed by your team", which now says notifications are theirs to set too).
    var folder_top_groups = function (f) {
        var member = N.is_member();
        var out = [];
        if (member) {
            out.push(N.notice('accent NB-team-folder-managed', '<div class="NB-team-notice-text"><b>Managed by your team.</b> <b>maya and devon</b> look after this folder and can change it. ' +
                'You can still collapse it, change how you view it, train on top of it and <b>set its notifications</b>.</div>'));
            out.push(N.group('Folder', [N.row('NB-team-folder-name-row', 'Name', null, '<div class="NB-team-value"><div class="NB-team-value-main"><span dir="auto">' + esc(f.name) + '</span></div><div class="NB-team-value-detail">Inside ' + esc(f.parent ? N.folder(f.parent).name : D.TEAM.name) + '</div></div>')]));
            out.push(N.group('Who gets it', [N.row('NB-team-folder-gets-row', 'Who gets it', null, '<div class="NB-team-value"><div class="NB-team-value-main">Everyone on the team</div></div>')]));
        } else {
            out.push(N.group('Folder', [N.row('NB-team-folder-name-row', 'Name', 'Press Enter to save. It changes for everyone.', '<input type="text" class="NB-team-input NB-team-folder-title-input" value="' + esc(f.name) + '" dir="auto" aria-label="Folder name">')]));
            out.push(N.group('Who gets it', [N.row('NB-team-folder-gets-row', 'Who gets it', 'Teammates who get it see it in their feed list. Nobody else does. The owner sees every folder.',
                N.cards([{ value: 'everyone', caption: 'The whole team', art: 'team-gets-everyone' }, { value: 'chosen', caption: 'Chosen teammates', art: 'team-gets-chosen' }], 'everyone', 'gets', 'NB-team-gets-cards'))]));
        }
        out.push(N.group('Assigned', [N.row('NB-team-folder-assigned-row', 'Assigned to', member ? null : 'Who keeps up with this folder.',
            '<div class="NB-team-value"><div class="NB-team-value-main"><span class="NB-team-people-value">' + N.faces(f.assigned, true) + '<span dir="auto">' + esc(N.and_list(_.map(f.assigned, N.name))) + '</span></span></div></div>')]));
        return out.join('');
    };

    // prototype-team.js: the folder's Sites group. A site with its own rule carries a bell with the rule's trigger,
    // and every site row has a bell button that opens "Notifications for this site".
    var folder_sites_group = function (f) {
        var rows = _.map(f.sites, function (site_id) {
            var rule = N.rule_for('site:' + site_id);
            var mark = rule ? '<span class="NB-team-notify-site-mark' + (rule.trigger == 'off' ? ' NB-team-notify-site-mark-off' : '') + '" data-tip="Has its own team notifications, set by ' + esc(rule.set_by) + '">' +
                icon(rule.trigger == 'off' ? 'bell-slash' : 'bell') + N.TRIGGER_NAMES[rule.trigger] + '</span>' : '';
            return '<div class="NB-team-site" data-feed-id="' + site_id + '">' + N.favicon(site_id, 'NB-team-site-favicon') +
                '<span class="NB-team-site-title" dir="auto">' + esc(D.SITES[site_id].title) + '</span>' + mark +
                '<span class="NB-team-site-meta">' + D.SITES[site_id].per_day * 7 + ' a week</span>' +
                '<button type="button" class="NB-team-site-button NB-team-notify-site-bell" data-action="open-site-rule" data-site="' + site_id + '" data-tip="Notifications for this site" aria-label="Notifications for ' + esc(D.SITES[site_id].title) + '">' + icon('bell') + '</button></div>';
        }).join('');
        return N.group('Sites', [N.row('NB-team-folder-sites-row', 'Sites', f.sites.length + ' sites. The bell sets a site\'s own notifications.', '<div class="NB-team-sites">' + rows + '</div>')]);
    };

    // ========================
    // = The rule editor      =
    // ========================

    // prototype-team.js: who made the rule and who last changed it, the first thing in the group, for everyone now
    // that anyone on the team changes rules (answer 2).
    // On a required rule it says who made it required, and after someone makes it optional, who did and who had made it
    // required (design 7.1, from required_by and required_date).
    var when_words = function (when) { return when == 'just now' ? 'just now' : /^today/.test(when) ? when : 'on ' + when; };
    var provenance = function (rule) {
        if (!rule) return '';
        var set = rule.set_by == 'you' ? 'Set by you just now.' : 'Set by <b>' + esc(N.name(rule.set_by)) + '</b> on ' + rule.set_when + '.';
        var required = rule.required && rule.required_by ? ' Required by <b>' + esc(N.name(rule.required_by)) + '</b> ' + when_words(rule.required_when) + '.' : '';
        var optional = !rule.required && rule.optional_by ? ' Made optional by <b>' + esc(N.name(rule.optional_by)) + '</b> just now. <b>' + esc(N.Name(rule.had_required_by)) + '</b> had made it required ' + when_words(rule.had_required_when) + '.' : '';
        var changed = rule.changed_by ? ' Changed by <b>' + esc(N.name(rule.changed_by)) + '</b> ' + rule.changed_when + (rule.changed_what ? ': ' + esc(rule.changed_what) + '.' : '.') : '';
        var faces = _.uniq(_.compact([rule.set_by != 'you' && rule.set_by, rule.required && rule.required_by, rule.optional_by, rule.changed_by]));
        return '<div class="NB-team-notify-provenance">' + (faces.length ? N.faces(faces, true) : icon('bell')) + '<span>' + set + required + optional + changed +
            ' Anyone on the team can change it. <button type="button" class="NB-team-link-button" data-action="open-activity">See the Activity log</button></span></div>';
    };

    // prototype-team.js: the volume a trigger would send, from the last 30 days (design 3.4), with the reason when a
    // liked site makes every one of its stories Focus.
    var volume = function (f, rule) {
        if (!rule || rule.trigger == 'off' || rule.trigger == 'same') return '';
        var per_day = _.reduce(f.sites, function (sum, id) {
            var site = D.SITES[id];
            return sum + (rule.trigger == 'every' ? site.per_day : (site.liked ? site.per_day : Math.round(site.per_day * 0.25)));
        }, 0);
        // prototype-team.js: past Immediately each window sends its first story at once and the rest as one summary
        // (decision 13), so a window sends at most two.
        var windows = { hour_1: 24, hour_6: 4, hour_12: 2, hour_24: 1 }[rule.frequency];
        var capped = windows ? Math.min(per_day, windows * 2) : per_day;
        var liked = _.filter(f.sites, function (id) { return D.SITES[id].liked; });
        var note = N.is_focus(rule.trigger) && liked.length ?
            ' <b>' + esc(D.SITES[liked[0]].title) + '</b> is liked by the team as a whole site, so all of its stories count as Focus.' : '';
        var capped_note = capped < per_day ? ' ' + N.frequency_name(rule.frequency) + ' keeps it to about ' + capped + ': the first story at once and the rest of each window as one summary.' : '';
        if (!N.channels_of(rule).length) {
            return '<div class="NB-team-notify-volume">' + icon('clock') + '<span>About <b>' + per_day + ' posts a day</b> to the channels it posts to, from the last 30 days.</span></div>';
        }
        return '<div class="NB-team-notify-volume">' + icon('clock') + '<span>About <b>' + per_day + ' a day</b> for each teammate, from the last 30 days.' + note + capped_note + '</span></div>';
    };

    var trigger_cards = function (f, rule, site_id) {
        var options;
        var parent_rule = f.parent && N.rule_for(f.parent);
        if (site_id) {
            options = [
                { value: 'same', caption: 'Same as ' + esc(f.name), art: 'notify-same', tip: N.own(f.name) + ' rule: ' + N.TRIGGER_NAMES[(N.rule_for(f.id) || { trigger: 'off' }).trigger].toLowerCase() },
                { value: 'off', caption: 'Off for this site', art: 'notify-off', tip: 'Quiets ' + N.own(f.name) + ' rule for this site only' },
                { value: 'every', caption: 'Every new story', art: 'notify-every', tip: 'Every story the team\'s training doesn\'t hide' },
                { value: 'focus', caption: 'Only Focus stories', art: 'notify-focus', tip: 'Stories the team\'s training puts in Focus' }
            ];
        } else if (parent_rule) {
            options = [
                { value: 'same', caption: 'Same as ' + esc(N.folder(f.parent).name), art: 'notify-same', tip: N.TRIGGER_NAMES[parent_rule.trigger] + ', ' + N.audience_words(parent_rule).toLowerCase() },
                { value: 'off', caption: 'Off in this folder', art: 'notify-off', tip: 'Quiets ' + N.own(N.folder(f.parent).name) + ' rule for this folder' },
                { value: 'every', caption: 'Every new story', art: 'notify-every', tip: 'Every story the team\'s training doesn\'t hide' },
                { value: 'focus', caption: 'Only Focus stories', art: 'notify-focus', tip: 'Stories the team\'s training puts in Focus' }
            ];
        } else {
            options = [
                { value: 'off', caption: 'Off', art: 'notify-off', tip: 'No team notifications for this folder' },
                { value: 'every', caption: 'Every new story', art: 'notify-every', tip: 'Every story the team\'s training doesn\'t hide' },
                { value: 'focus', caption: 'Only Focus stories', art: 'notify-focus', tip: 'Stories the team\'s training puts in Focus: a liked title, author, tag, text, link, AI filter, or a site the team likes' }
            ];
        }
        // prototype-team.js: visual question 5's other side: a third card that behaves exactly like Focus.
        if (N.S.triggers == 'three') {
            options.push({ value: 'training', caption: 'Matches team training', art: 'notify-focus', tip: 'The same stories as Only Focus stories: whatever the team\'s training puts in Focus' });
        }
        var current = rule ? rule.trigger : (site_id || parent_rule ? 'same' : 'off');
        return N.cards(options, current, 'trigger', 'NB-team-notify-trigger-cards' + (options.length >= 4 ? ' NB-team-notify-cards-four' : ''));
    };

    var people_chips = function (f, rule) {
        var gets = f.gets == 'everyone' ? _.pluck(D.PEOPLE, 'id') : f.gets;
        return N.chips(_.map(gets, function (id) {
            return { id: 'NB-notify-chosen-' + id, label: '<span class="NB-team-chip-name">' + esc(id) + '</span>', before: N.face(id, true), checked: _.contains(rule.chosen, id),
                data: ' data-action="toggle-chosen" data-person="' + id + '"', class_name: 'NB-team-person-chip' };
        }), 'NB-team-person-chips NB-team-appear');
    };

    var channel_chips = function (rule) {
        return N.chips(_.map(['phone', 'browser', 'email'], function (c) {
            return { id: 'NB-notify-channel-' + c, label: N.CHANNEL_NAMES[c], before: icon(N.CHANNEL_ICONS[c]), checked: rule[c],
                data: ' data-action="toggle-channel" data-channel="' + c + '"', class_name: 'NB-team-notify-channel-chip' };
        }), 'NB-team-notify-channel-chips');
    };

    var post_chips = function (rule) {
        var items = _.map(UI.channels, function (channel) {
            var broken = channel.state == 'bad';
            return { id: 'NB-notify-post-' + channel.id, label: esc(channel.name), before: icon(channel.kind), checked: _.contains(rule.posts, channel.id),
                data: ' data-action="toggle-post" data-channel="' + channel.id + '"', class_name: 'NB-team-notify-post-chip' + (broken ? ' NB-team-notify-post-broken' : ''),
                tip: broken ? 'Not posting: ' + channel.status : N.KIND_NAMES[channel.kind] + ', ' + channel.where };
        });
        var add = N.link('NB-team-notify-add-channel', icon('plus') + 'Add a channel', ' data-action="go-add-channel"');
        return N.chips(items, 'NB-team-notify-post-chips') + '<div class="NB-team-notify-under">' + add + '</div>';
    };

    // prototype-team.js: the product's sentence under "How often" (views/feed_notification_view.js frequency_note),
    // none for Immediately.
    var frequency_note = function (rule) {
        var note = N.frequency_note(rule.frequency);
        return note ? '<div class="NB-team-notify-under NB-team-notify-quiet NB-team-notify-frequency-note">' + esc(note) + '</div>' : '';
    };
    // prototype-team.js: posts follow their rule's "How often" (decision 34).
    var POST_HINT = 'One post per story, however many teammates get the folder. Past Immediately, one summary post a window.';

    var choices_summary = function (rule) {
        var lines = _.compact(_.map(N.audience(rule), function (id) {
            var choice = N.choice(id, rule.id);
            if (choice.off) return '<b>' + esc(N.Name(id)) + '</b> turned it off';
            var dropped = _.filter(['phone', 'browser', 'email'], function (c) { return choice[c] && rule[c]; });
            if (dropped.length) return '<b>' + esc(N.Name(id)) + '</b> turned off ' + N.and_list(_.map(dropped, function (c) { return N.CHANNEL_NAMES[c]; }));
            return null;
        }));
        if (!lines.length) return '';
        return '<div class="NB-team-notify-under NB-team-notify-quiet">' + lines.join('. ') + '.' + (rule.required ? ' Required rules ignore these until they are optional again.' : '') + '</div>';
    };

    // prototype-team.js: who the rule reaches and who it doesn't, from the checkup (design 7.1 "Reach").
    var reach = function (rule) {
        if (!N.channels_of(rule).length) {
            return '<div class="NB-team-notify-reach"><div class="NB-team-notify-reach-title">' + icon('check') + '<span>Posts to ' +
                esc(N.and_list(_.map(rule.posts, function (id) { return N.channel(id).name; }))) + ' only. Nobody\'s phone, browser or email.</span></div></div>';
        }
        var people = N.audience(rule);
        var on = _.filter(people, function (id) { return _.contains(['good', 'wait'], N.rule_state(rule, id)); });
        var missing = _.filter(people, function (id) { return N.rule_state(rule, id) == 'bad'; });
        var reasons = _.map(missing, function (id) {
            var bad = _.filter(N.person_channels(rule, id), function (c) { return N.channel_state(id, c).state == 'bad' || N.channel_state(id, c).state == 'never'; });
            return '<li>' + N.face(id, true) + '<span><b>' + esc(N.Name(id)) + '</b>: ' + esc(N.reason_for(id, bad[0] || 'phone')) + '</span></li>';
        }).join('');
        return '<div class="NB-team-notify-reach' + (missing.length ? ' NB-team-notify-reach-short' : '') + '"><div class="NB-team-notify-reach-title">' + icon(missing.length ? 'warning' : 'check') +
            '<span>Reaching ' + on.length + ' of ' + people.length + ' teammates.</span>' + N.link('', 'Open the checkup', ' data-action="open-checkup"') + '</div>' +
            (reasons ? '<ul class="NB-team-notify-reach-list">' + reasons + '</ul>' : '') + '</div>';
    };

    // prototype-team.js: what the checkup says about a person's channel, in words a member may see (answer 10).
    N.reason_for = function (person_id, channel) {
        if (N.is_member() && D.PLAIN_REASONS[person_id + ':' + channel]) return D.PLAIN_REASONS[person_id + ':' + channel];
        return N.channel_state(person_id, channel).reason;
    };

    var remove_row = function (f, rule, site_id) {
        var what = site_id ? D.SITES[site_id].title : f.name;
        if (UI.confirm == 'remove-rule') {
            var people = N.audience(rule).length;
            var posts = _.map(rule.posts, function (id) { return N.channel(id).name; });
            var detail = rule.trigger == 'off' ? N.own(f.name) + ' rule rings for ' + what + ' again.' :
                people + ' teammates stop getting these' + (posts.length ? ', and ' + N.and_list(posts) + ' stops getting posts' : '') + '. Everyone\'s own notifications stay as they are.';
            return N.confirm('Remove ' + esc(N.own(what)) + ' team notifications for everyone?', esc(detail), 'Remove', 'remove-rule-yes');
        }
        return '<div class="NB-team-notify-remove">' + N.link('NB-team-notify-remove-link', icon('x') + 'Remove these team notifications', ' data-action="remove-rule"') + '</div>';
    };

    // prototype-team.js: the rows version of the editor, settings_dialog.js rows with cards and chips, the way the
    // rest of a folder's settings are drawn.
    var editor_rows = function (f, rule, site_id) {
        var rows = [];
        var where = site_id ? D.SITES[site_id].title : f.name;
        rows.push(N.row('NB-team-notify-trigger-row', 'Notify', 'When a new story arrives in ' + esc(where) + (site_id || f.parent ? '' : ' or the folders inside it') + '.',
            trigger_cards(f, rule, site_id) + (site_id && N.UI.two_folders ? '' : '') + volume(f, rule) +
            (site_id ? '<div class="NB-team-notify-under NB-team-notify-quiet">' + icon('team') + 'Courthouse Wire West is in Courts and Competitors. A rule here replaces both folders\' rules for it.</div>' : '')));
        if (rule && rule.trigger == 'off' && site_id) {
            rows.push(N.row('NB-team-notify-off-row', 'What it does', null, '<div class="NB-team-text">Courts\' rule rings for its other 3 sites and stays quiet for Courthouse Wire West, ' +
                'which publishes about 56 stories a week. Teammates can still ask for Courthouse Wire West in their own notifications.</div>'));
        }
        if (rule && (rule.trigger == 'every' || N.is_focus(rule.trigger))) {
            rows.push(N.row('NB-team-notify-who-row', 'Who gets them', 'Only teammates who get ' + esc(f.name) + ' can get its notifications.',
                N.cards([
                    { value: 'everyone', caption: 'Everyone who gets it (' + (f.gets == 'everyone' ? 5 : f.gets.length) + ')', art: 'team-gets-everyone', tip: 'Everyone who gets ' + f.name + ', and anyone who gets it later' },
                    { value: 'assigned', caption: 'Assigned teammates (' + f.assigned.length + ')', art: 'who-assigned', tip: f.assigned.length ? 'Now ' + N.and_list(f.assigned) + '. It follows the assignments.' : 'No one is assigned yet' },
                    { value: 'chosen', caption: 'Chosen teammates', art: 'team-gets-chosen', tip: 'Only the teammates picked here' }
                ], rule.audience, 'audience') + (rule.audience == 'chosen' ? people_chips(f, rule) : '')));
            rows.push(N.row('NB-team-notify-how-row', 'How', 'Each teammate gets them on their own phone, browser and email.' + (rule.required ? '' : ' On optional rules each can turn off the ones they don\'t want.'),
                channel_chips(rule) + (rule.email ? '<div class="NB-team-notify-under NB-team-notify-quiet">Email counts toward each teammate\'s 20 notification emails a day.</div>' : '')));
            rows.push(N.row('NB-team-notify-required-row', 'Can teammates turn them off?', null,
                N.cards([
                    { value: 'optional', caption: 'Yes, it\'s up to each of them', art: 'rule-optional', tip: 'Each teammate can turn it off, or drop Phone, Browser or Email' },
                    { value: 'required', caption: 'No, everyone gets them', art: 'rule-required', tip: 'Locked on for everyone it reaches' }
                ], rule.required ? 'required' : 'optional', 'required') +
                (rule.required ? '<div class="NB-team-notify-under NB-team-notify-quiet">' + icon('lock') + (rule.required_by ? 'Required by <b>' + esc(N.name(rule.required_by)) + '</b> ' + when_words(rule.required_when) + '. ' : '') +
                    'Anyone on the team can make it optional again, and everyone sees who did. A teammate can still block NewsBlur in their phone\'s settings; the checkup shows it if they do.</div>' : '') +
                choices_summary(rule)));
            rows.push(N.row('NB-team-notify-frequency-row', 'How often', 'For each teammate. Posts to channels follow it too.',
                N.select('NB-team-notify-frequency', D.FREQUENCIES, rule.frequency, ' data-action="frequency"') + frequency_note(rule)));
            rows.push(N.row('NB-team-notify-posts-row', 'Also post to', POST_HINT, post_chips(rule)));
            rows.push(N.row('NB-team-notify-reach-row', 'Reach', null, reach(rule)));
        }
        if (!rule && !site_id && !f.parent) {
            rows.push(N.row('NB-team-notify-empty-row', '', null, '<div class="NB-team-text NB-team-notify-quiet">No team notifications for ' + esc(f.name) + ' yet. Pick what should ring above, and who gets it comes next. Anyone on the team can set them.</div>'));
        }
        if (rule && rule.id) rows.push('<div class="NB-team-notify-foot" data-anchor="remove">' + remove_row(f, rule, site_id) + '</div>');
        return rows;
    };

    // prototype-team.js: the sentence version of the editor: the whole rule reads as one sentence of pickers, and the
    // channels it posts to, the reach and the provenance follow. Same choices, a third of the height.
    var editor_sentence = function (f, rule, site_id) {
        var pill = function (action, options, current) {
            return '<span class="NB-team-notify-pill"><select data-action="' + action + '" aria-label="' + action + '">' + _.map(options, function (o) {
                return '<option value="' + o[0] + '"' + (o[0] == current ? ' selected' : '') + '>' + o[1] + '</option>';
            }).join('') + '</select></span>';
        };
        var toggle = function (c) {
            return '<button type="button" class="NB-team-notify-word-toggle' + (rule && rule[c] ? ' NB-active' : '') + '" data-action="toggle-channel" data-channel="' + c + '" aria-pressed="' + !!(rule && rule[c]) + '">' + icon(N.CHANNEL_ICONS[c]) + N.CHANNEL_NAMES[c].toLowerCase() + '</button>';
        };
        var triggers = site_id ? [['same', 'Same as Courts'], ['off', 'Off for this site'], ['every', 'every new story'], ['focus', 'only Focus stories']] :
            [['off', 'nothing (off)'], ['every', 'every new story'], ['focus', 'only Focus stories']];
        if (N.S.triggers == 'three') triggers.push(['training', 'stories that match team training']);
        var current = rule ? rule.trigger : (site_id ? 'same' : 'off');
        var sentence;
        var sends = rule && (rule.trigger == 'every' || N.is_focus(rule.trigger));
        if (!sends) {
            sentence = 'Notify about ' + pill('trigger-select', triggers, current) + '.';
        } else {
            var count = f.gets == 'everyone' ? 5 : f.gets.length;
            sentence = 'Notify ' + pill('audience-select', [['everyone', 'everyone who gets ' + f.name + ' (' + count + ')'], ['assigned', 'the assigned teammates (' + f.assigned.length + ')'], ['chosen', 'chosen teammates']], rule.audience) +
                ' about ' + pill('trigger-select', triggers, rule.trigger) + ' on ' + toggle('phone') + toggle('browser') + toggle('email') +
                ', ' + pill('frequency-select', _.map(D.FREQUENCIES, function (f2) { return [f2[0], f2[1].toLowerCase()]; }), rule.frequency) + '. ' +
                pill('required-select', [['optional', 'Each can turn it off'], ['required', 'Required for everyone']], rule.required ? 'required' : 'optional') + '.';
        }
        var rows = ['<div class="NB-preference NB-team-notify-sentence-row"><div class="NB-team-notify-sentence">' + sentence + '</div>' +
            (sends ? frequency_note(rule) : '') +
            (rule && rule.audience == 'chosen' ? people_chips(f, rule) : '') + volume(f, rule) +
            (rule && rule.trigger != 'off' ? choices_summary(rule) : '') + '</div>'];
        if (sends) {
            rows.push(N.row('NB-team-notify-posts-row', 'Also post to', POST_HINT, post_chips(rule)));
            rows.push(N.row('NB-team-notify-reach-row', 'Reach', null, reach(rule)));
        }
        if (rule && rule.id) rows.push('<div class="NB-team-notify-foot">' + remove_row(f, rule, site_id) + '</div>');
        return rows;
    };

    // prototype-team.js: the Notifications group, between Assigned and Sites (design 7.1), the same for every role.
    N.notifications_group = function (f, site_id) {
        var rule = UI.editing;
        var rows = N.S.editor == 'sentence' ? editor_sentence(f, rule, site_id) : editor_rows(f, rule, site_id);
        var title = site_id ? 'Notifications for this site' : 'Notifications';
        return '<div class="NB-team-notify-group-anchor" data-anchor="notifications"></div>' +
            N.group(title, [provenance(rule && rule.id ? rule : null)].concat(rows), 'NB-team-notify-group' + (UI.light_group ? ' NB-team-notify-lit' : ''));
    };

    N.render_folder_settings = function (f, site_id) {
        var body = crumbs(f, site_id) + '<div class="NB-team-drill-body">';
        if (site_id) {
            body += N.notifications_group(f, site_id);
        } else {
            body += folder_top_groups(f) + N.notifications_group(f) + folder_sites_group(f);
        }
        return body + '</div>';
    };

    // ==========================
    // = The Notifications tab  =
    // ==========================

    var STATE_GLYPH = { good: 'check', wait: 'clock', bad: 'x', never: 'circle-dashed', none: 'circle-dashed', off: 'prohibit', dropped: 'prohibit', blank: '' };

    var state_mark = function (state) {
        return '<span class="NB-team-notify-state NB-team-notify-state-' + state + '" aria-hidden="true">' + (STATE_GLYPH[state] ? icon(STATE_GLYPH[state]) : '') + '</span>';
    };

    // prototype-team.js: the callout over the checkup, Coverage's calm amber (make_coverage_needs), one line a
    // teammate and one for a channel that stopped.
    var callout = function () {
        var problems = N.problems();
        var broken = _.filter(UI.channels, function (c) { return c.state == 'bad'; });
        if (!problems.length && !broken.length) {
            return '<div class="NB-team-coverage-allclear" role="status">' + icon('check') + '<span>Every teammate who should get team notifications can get them.</span></div>';
        }
        var lines = _.map(problems, function (problem) {
            var id = problem.person;
            var places = N.and_list(_.map(problem.rules, function (r) { return '<b>' + esc(N.place_name(r)) + '</b>'; }));
            var why;
            if (N.away(id)) why = (id == N.viewer_id() ? 'You haven\'t' : esc(id) + ' hasn\'t') + ' opened NewsBlur since August 2, so NewsBlur stopped notifying ' + (id == N.viewer_id() ? 'you' : esc(id)) + '.';
            else {
                var bad = _.uniq(_.flatten(_.map(problem.rules, function (r) {
                    return _.filter(N.person_channels(r, id), function (c) { return N.channel_state(id, c).state == 'bad'; });
                })));
                why = _.map(bad, function (c) {
                    if (c == 'phone') return 'notifications are off on ' + esc(N.whose(id)) + ' ' + (N.is_member() ? 'phone' : esc(D.DEVICES[id].phone[0].name));
                    if (c == 'browser') return (N.is_member() ? 'the browser' : esc(D.DEVICES[id].browser[0].name.split(' on ')[0])) + ' blocks NewsBlur';
                    return 'today\'s notification emails are used up';
                });
                why = N.and_list(why);
                why = why.charAt(0).toUpperCase() + why.slice(1) + '.';
            }
            return '<li>' + N.face(id, true) + '<span class="NB-team-coverage-need-text"><b>' + esc(N.Name(id)) + '</b> won\'t get ' + places + '. ' + why + '</span>' +
                N.link('NB-team-coverage-need-open', id == N.viewer_id() ? 'Send yourself a test' : 'Send ' + esc(id) + ' a test', ' data-action="test-one" data-person="' + id + '"') + '</li>';
        });
        _.each(broken, function (c) {
            lines.push('<li>' + icon(c.kind) + '<span class="NB-team-coverage-need-text"><b>' + esc(c.name) + '</b> stopped getting posts. ' + esc(c.callout || c.status) + '</span>' +
                N.link('NB-team-coverage-need-open', 'See the channel', ' data-action="scroll-channels"') + '</li>');
        });
        var title = problems.length == 1 ? '1 teammate won\'t get some team notifications' : problems.length + ' teammates won\'t get some team notifications';
        if (!problems.length) title = 'A channel stopped getting posts';
        return '<div role="status" class="NB-team-notice NB-team-notice-warning NB-team-coverage-needs NB-team-notify-callout"><div class="NB-team-notice-title">' + title + '</div>' +
            '<ul class="NB-team-coverage-needs-list">' + lines.join('') + '</ul></div>';
    };

    var role_names = { owner: 'Owner', manager: 'Manager', member: 'Member' };

    // prototype-team.js: the checkup by channel: teammates down the side, Phone, Browser and Email across, each cell
    // the state of that channel and its reason in a few words, and the rules reaching each person at the end of the
    // row. A channel a person dropped from a rule is never red: it is their choice (decision 22). When every rule that
    // would use the channel has it dropped, the cell is the grey "Turned off by them"; otherwise the cell keeps the
    // device's state and names the rules it is off for. Everyone sees the checkup for the folders they see (decision
    // 19); device names are for the owner and managers (decision 20).
    var checkup_by_channel = function () {
        var member = N.is_member();
        var head = '<tr><th class="NB-team-notify-who">Teammate</th>' + _.map(['phone', 'browser', 'email'], function (c) {
            return '<th>' + icon(N.CHANNEL_ICONS[c]) + N.CHANNEL_NAMES[c] + '</th>';
        }).join('') + '<th class="NB-team-notify-rules-head">Rules that reach them</th></tr>';
        var body = _.map(D.PEOPLE, function (p) {
            var reaching = N.rules_reaching(p.id);
            var cells = _.map(['phone', 'browser', 'email'], function (c) { return checkup_cell(p, c, reaching, member); }).join('');
            var chips = _.map(_.filter(reaching, N.sees_rule), function (r) {
                var st = N.rule_state(r, p.id);
                return '<span class="NB-team-notify-rule-chip NB-team-notify-rule-chip-' + st + '" data-tip="' + esc(N.place_name(r) + ': ' + N.STATE_WORDS[st]) + '">' + state_mark(st) + esc(N.place_name(r)) + (r.required ? icon('lock') : '') + '</span>';
            }).join('');
            return '<tr class="' + (N.away(p.id) ? 'NB-team-notify-row-away' : '') + '"><th class="NB-team-notify-who"><div class="NB-team-coverage-who">' + N.avatar(p.id) +
                '<div><div class="NB-team-coverage-who-name"><span dir="auto">' + esc(p.name) + '</span>' + (p.id == N.viewer_id() ? '<span class="NB-team-you">You</span>' : '') + '</div>' +
                '<div class="NB-team-coverage-who-role">' + role_names[p.role] + '</div></div></div></th>' + cells +
                '<td class="NB-team-notify-rules-td"><div class="NB-team-notify-rule-chips">' + (chips || '<span class="NB-team-notify-quiet">None</span>') + '</div></td></tr>';
        }).join('');
        return '<div class="NB-preference-group-rows NB-team-notify-checkup-panel"><table class="NB-team-notify-checkup"><colgroup><col class="NB-team-notify-col-who"><col class="NB-team-notify-col-channel"><col class="NB-team-notify-col-channel"><col class="NB-team-notify-col-channel"><col class="NB-team-notify-col-rules"></colgroup><thead>' + head + '</thead><tbody>' + body + '</tbody></table></div>' + cell_popover();
    };

    // prototype-team.js: one teammate's cell for one channel in the checkup by channel, and in their own row in the
    // notifications dialog (prototype-yours.js own_checkup).
    var checkup_cell = function (p, c, reaching, member) {
        var away = N.away(p.id);
        var used = _.any(reaching, function (r) { return r[c]; });
        var kept = _.any(reaching, function (r) { return _.contains(N.person_channels(r, p.id), c); });
        var s = N.channel_state(p.id, c);
        var dropped = _.filter(reaching, function (r) { return r[c] && !r.required && (N.choice(p.id, r.id)[c] || N.choice(p.id, r.id).off) && N.sees_rule(r); });
        var turned_off = used && !kept && !away;
        var state = away ? 'bad' : turned_off ? 'off' : s.state;
        var short = away ? 'Away since Aug 2' : turned_off ? 'Turned off by them' : s.short;
        var device = c == 'email' ? (member ? '' : p.email) : (member ? '' : _.map(D.DEVICES[p.id][c], function (d) { return d.name + (d.detail ? ', ' + d.detail : ''); }).join('; '));
        var device_class = c == 'email' ? 'NB-team-notify-cell-device NB-team-notify-cell-email' : 'NB-team-notify-cell-device';
        var open = UI.cell == p.id + ':' + c;
        var tip = away ? 'Not seen since August 2. NewsBlur stops notifying after 90 days away.' :
            turned_off ? N.Name(p.id) + ' turned it off for ' + N.and_list(_.map(dropped, N.place_name)) + '. It\'s their choice.' : N.reason_for(p.id, c);
        return '<td class="NB-team-notify-cell-td' + (used ? '' : ' NB-team-notify-unused') + '">' +
            '<button type="button" class="NB-team-notify-cell NB-team-notify-cell-' + state + (open ? ' NB-active' : '') + '" data-action="open-cell" data-cell="' + p.id + ':' + c + '" data-tip="' + esc(tip) + '">' +
                state_mark(state) + '<span class="NB-team-notify-cell-text"><span class="NB-team-notify-cell-channel">' + icon(N.CHANNEL_ICONS[c]) + N.CHANNEL_NAMES[c] + '</span><span class="NB-team-notify-cell-short">' + esc(short) + '</span>' +
                (device ? '<span class="' + device_class + '" title="' + esc(device) + '">' + esc(device) + '</span>' : '') +
                (dropped.length && !turned_off ? '<span class="NB-team-notify-cell-dropped">' + icon('prohibit') + 'Off for ' + esc(N.and_list(_.map(dropped, N.place_name))) + ', by choice</span>' : '') +
                (!used ? '<span class="NB-team-notify-cell-device">No rule sends here</span>' : '') +
            '</span></button></td>';
    };
    N.checkup_cell = checkup_cell;

    // prototype-team.js: the checkup by folder, Coverage's grid (reader.css .NB-team-matrix): a column per folder
    // the viewer sees, each cell the person's state for that folder's rule, red cells naming their first reason, and a
    // rule the person turned off a grey "Turned off by them" (decision 22).
    var checkup_by_folder = function () {
        var places = _.filter(D.FOLDERS, function (f) { return N.sees_folder(f.id); });
        var rule_of = function (f) { return N.rule_for(f.id) || (f.parent && N.rule_for(f.parent)); };
        var head = '<tr><th class="NB-team-matrix-who"></th>' + _.map(places, function (f) {
            var r = rule_of(f);
            var glyph = !r ? 'bell-slash' : N.is_focus(r.trigger) ? 'focus' : 'bell';
            var inner = _.filter(f.sites, function (id) { return N.rule_for('site:' + id); }).length;
            var tip = !r ? 'No team notifications' : (N.rule_for(f.id) ? '' : 'Same as ' + N.folder(f.parent).name + ': ') + N.TRIGGER_NAMES[r.trigger] + (inner ? '. 1 site has its own rule' : '') + '. Opens its rule.';
            return '<th><button type="button" class="NB-team-matrix-folder" data-action="open-editor" data-folder="' + f.id + '" data-tip="' + esc(tip) + '">' + icon(glyph) +
                '<span class="NB-team-matrix-folder-title" dir="auto">' + esc(f.name) + '</span>' + (inner ? '<span class="NB-team-notify-inner-count">1 site its own</span>' : '') + '</button></th>';
        }).join('') + '</tr>';
        var body = _.map(D.PEOPLE, function (p) {
            return '<tr><th class="NB-team-matrix-who"><div class="NB-team-coverage-who">' + N.avatar(p.id) + '<span class="NB-team-coverage-who-name" dir="auto">' + esc(p.name) + '</span>' +
                (p.id == N.viewer_id() ? '<span class="NB-team-you">You</span>' : '') + '<span class="NB-team-notify-who-glyphs">' + _.map(['phone', 'browser', 'email'], function (c) {
                    return '<span class="NB-team-notify-glyph-' + (N.away(p.id) ? 'bad' : N.channel_state(p.id, c).state) + '">' + icon(N.CHANNEL_ICONS[c]) + '</span>';
                }).join('') + '</span></div></th>' + _.map(places, function (f) {
                var r = rule_of(f);
                var st = r ? N.rule_state(r, p.id) : 'blank';
                var word = '';
                if (st == 'bad') {
                    var bad = _.find(N.person_channels(r, p.id), function (c) { return N.channel_state(p.id, c).state == 'bad'; });
                    word = N.away(p.id) ? 'Away' : { phone: 'Off on phone', browser: 'Blocked', email: 'Emails used up' }[bad] || 'No device';
                }
                if (st == 'off') word = 'Turned off by them';
                var tip = st == 'blank' ? 'No team notifications here' : st == 'off' ? 'Turned off by ' + p.name : N.STATE_WORDS[st] + (st == 'bad' ? '. ' + N.reason_for(p.id, _.find(N.person_channels(r, p.id), function (c) { return N.channel_state(p.id, c).state == 'bad'; }) || 'phone') : '');
                return '<td><span class="NB-team-notify-matrix-cell NB-team-notify-matrix-' + st + '" data-tip="' + esc(tip) + '">' + (st == 'blank' ? '' : state_mark(st)) +
                    (word ? '<span class="NB-team-notify-matrix-word">' + word + '</span>' : '') + '</span></td>';
            }).join('') + '</tr>';
        }).join('');
        return '<div class="NB-preference-group-rows NB-team-matrix-panel"><div class="NB-team-matrix-scroll"><table class="NB-team-matrix NB-team-notify-matrix" style="--nb-team-matrix-columns: ' + places.length + '">' +
            '<colgroup><col class="NB-team-matrix-col-who">' + _.map(places, function () { return '<col class="NB-team-matrix-col-folder">'; }).join('') + '</colgroup>' +
            '<thead>' + head + '</thead><tbody>' + body + '</tbody></table></div></div>';
    };

    // prototype-team.js: a cell's popover: the person's devices on that channel and what to do next. Device names
    // are for the owner and managers; a member reads the states and reasons only.
    var cell_popover = function () {
        if (!UI.cell) return '';
        var parts = UI.cell.split(':');
        var p = N.person(parts[0]), c = parts[1];
        var member = N.is_member();
        // prototype-team.js: the owner and managers see each device's platform, name, state and reason, and when it last
        // reported and last received something (decision 20); a member reads the states and reasons only.
        var list = c == 'email' ? [{ name: member ? 'Email' : p.email, state: D.DEVICES[p.id].email.state, reason: N.reason_for(p.id, 'email') }] :
            _.map(D.DEVICES[p.id][c], function (d) {
                return { name: member ? N.CHANNEL_NAMES[c] : d.name + (d.detail ? ', ' + d.detail : ''), state: d.state, reason: member ? N.reason_for(p.id, c) : d.reason,
                    meta: member ? '' : d.platform + ' · Last reported ' + d.reported + ' · Last received ' + d.received };
            });
        var dropped = _.filter(N.rules_reaching(p.id), function (r) { return r[c] && !r.required && (N.choice(p.id, r.id)[c] || N.choice(p.id, r.id).off) && N.sees_rule(r); });
        return '<div class="NB-team-notify-popover NB-team-appear" role="dialog" aria-label="' + esc(p.name) + ', ' + N.CHANNEL_NAMES[c] + '">' +
            '<div class="NB-team-notify-popover-title">' + N.face(p.id, true) + '<b>' + (p.id == N.viewer_id() ? 'Your ' : esc(p.name) + '\'s ') + N.CHANNEL_NAMES[c].toLowerCase() + '</b></div>' +
            _.map(list, function (d) {
                return '<div class="NB-team-notify-popover-device">' + state_mark(d.state) + '<div><div class="NB-team-notify-popover-name">' + esc(d.name) + '</div><div class="NB-team-notify-popover-reason">' + esc(d.reason) + '</div>' +
                    (d.meta ? '<div class="NB-team-notify-popover-meta">' + esc(d.meta) + '</div>' : '') + '</div></div>';
            }).join('') +
            (dropped.length ? '<div class="NB-team-notify-popover-device">' + state_mark('dropped') + '<div><div class="NB-team-notify-popover-name">Turned off for ' + esc(N.and_list(_.map(dropped, N.place_name))) + '</div><div class="NB-team-notify-popover-reason">' + esc(p.name) + ' chose that in their own notifications. Required rules ignore it.</div></div></div>' : '') +
            '<div class="NB-team-buttons">' + N.button('', p.id == N.viewer_id() ? 'Send yourself a test' : 'Send ' + esc(p.id) + ' a test', 'grey', ' data-action="test-one" data-person="' + p.id + '"') + N.link('', 'Close', ' data-action="close-cell"') + '</div></div>';
    };

    // =========================
    // = Send a test           =
    // =========================

    var test_panel = function () {
        var st = UI.test;
        if (!st) return '';
        var chosen = UI.test_people || [];
        var to_words = UI.test_to == 'me' ? 'you' : UI.test_to == 'everyone' ? 'all 5 teammates' : N.and_list(_.map(chosen, N.name));
        if (st == 'compose' || st == 'choose' || st == 'confirm' || st == 'toosoon' || st == 'recipient' || st == 'daily') {
            var to = '<div class="NB-team-segmented NB-team-notify-test-to" role="group" aria-label="Send to">' + _.map([['me', 'Me'], ['choose', 'Choose teammates'], ['everyone', 'Everyone (5)']], function (o) {
                return '<button type="button" class="' + (UI.test_to == o[0] ? 'NB-active' : '') + '" data-action="test-to" data-to="' + o[0] + '" aria-pressed="' + (UI.test_to == o[0]) + '">' + o[1] + '</button>';
            }).join('') + '</div>';
            var chips = UI.test_to == 'choose' ? N.chips(_.map(D.PEOPLE, function (p) {
                return { id: 'NB-notify-test-' + p.id, label: '<span class="NB-team-chip-name">' + esc(p.name) + '</span>', before: N.face(p.id, true), checked: _.contains(chosen, p.id),
                    data: ' data-action="test-person" data-person="' + p.id + '"', class_name: 'NB-team-person-chip' };
            }), 'NB-team-person-chips') : '';
            var refusal = '';
            if (st == 'toosoon') refusal = '<div class="NB-preference-error NB-team-error" role="alert">You sent a test less than 5 minutes ago. Try again at 10:47 AM.</div>';
            if (st == 'recipient') refusal = '<div class="NB-preference-error NB-team-error" role="alert">priya has had 5 tests this hour. Try priya again at 11:00 AM.</div>';
            if (st == 'daily') refusal = '<div class="NB-preference-error NB-team-error" role="alert">Your team has sent 20 tests today. Try again tomorrow.</div>';
            var action = st == 'confirm' ?
                N.confirm('Send a test to all 5 teammates?', 'Each of them gets one on every phone and browser they have, and an email. Everyone sees it came from ' + (N.viewer_id()) + '.', 'Send to everyone', 'test-send-everyone', 'green') :
                '<div class="NB-team-buttons">' + N.button('NB-team-notify-test-send', 'Send test', 'green', ' data-action="test-send"' + (st == 'toosoon' || st == 'daily' ? ' disabled' : '')) + N.button('', 'Cancel', 'grey', ' data-action="test-cancel"') + '</div>';
            return '<div class="NB-team-notify-test NB-team-appear"><div class="NB-team-notify-test-title">Send a test notification</div>' +
                '<div class="NB-team-notify-test-line"><span class="NB-team-notify-test-label">To</span>' + to + '</div>' + chips +
                '<div class="NB-team-notify-quiet NB-team-notify-test-note">It goes to every phone and browser they have and to their email, whatever the rules say. A phone or browser confirms it with a tap, and the email doesn\'t count toward the 20 a day.</div>' +
                refusal + action +
                '<div class="NB-team-notify-quiet NB-team-notify-test-limits">One test every 5 minutes from each of you, at most 5 an hour to any teammate, and 20 a day for the team. 3 sent today.</div></div>';
        }
        // prototype-team.js: sending, results and done: one row per teammate, a line per device, filling in live.
        var people = UI.test_to == 'me' ? [N.viewer_id()] : UI.test_to == 'everyone' ? _.pluck(D.PEOPLE, 'id') : chosen;
        var elapsed = UI.test_elapsed || 0;
        var member = N.is_member();
        var rows = _.map(people, function (id) {
            var lines = _.map(D.TEST_RESULTS[id], function (r) {
                var arrived = st == 'done' || elapsed >= r.at;
                var stage = arrived ? r.stage : 'sending';
                if (st == 'done' && r.stage == 'pending') stage = 'wait';
                var text = !arrived ? 'Sending to ' + (member ? r.plain.toLowerCase() : r.device) + '…' :
                    (st == 'done' && r.stage == 'pending' ? 'No answer yet from ' + (member ? 'a phone' : r.device) + '. It last reported 5 days ago.' : (member && r.plain_text ? r.plain_text : r.text));
                if (id == N.viewer_id()) text = text.replace(id + ' can confirm', 'You can confirm');
                return '<div class="NB-team-notify-test-device NB-team-notify-test-' + stage + (arrived && elapsed - r.at < 1.2 && st != 'done' ? ' NB-team-notify-fresh' : '') + '">' +
                    (stage == 'sending' || stage == 'pending' ? '<span class="NB-team-notify-spinner" aria-hidden="true"></span>' : state_mark(stage)) + '<span>' + esc(text) + '</span></div>';
            }).join('');
            return '<div class="NB-team-notify-test-person"><div class="NB-team-notify-test-who">' + N.avatar(id) + '<span dir="auto">' + esc(N.Name(id)) + '</span></div><div class="NB-team-notify-test-lines">' + lines + '</div></div>';
        }).join('');
        var summary;
        if (st == 'sending') summary = 'Sending a test to ' + to_words + '…';
        else if (st == 'results') summary = 'Sent to ' + to_words + '. Answers come in as each phone and browser confirms.';
        else if (people.length > 1) summary = 'Confirmed on a phone or browser by 4 of 5, and every email went out. noor\'s iPad can\'t confirm on this app version. jordan\'s phone has notifications off and Safari blocks NewsBlur, so only the email reached jordan.';
        else {
            var devices = _.filter(D.TEST_RESULTS[people[0]], function (r) { return r.plain != 'Email' && r.stage != 'never'; });
            var confirmed = _.filter(devices, function (r) { return r.stage == 'good'; });
            summary = 'Confirmed on ' + confirmed.length + ' of ' + devices.length + (devices.length == 1 ? ' phone or browser' : ' phones and browsers') + ', and the email went out.';
        }
        return '<div class="NB-team-notify-test NB-team-notify-test-results NB-team-appear" aria-live="polite">' +
            '<div class="NB-team-notify-test-summary' + (st == 'done' ? ' NB-team-notify-test-summary-done' : '') + '">' + (st == 'done' ? icon('check') : '<span class="NB-team-notify-spinner" aria-hidden="true"></span>') + '<span>' + esc(summary) + '</span></div>' +
            '<div class="NB-team-notify-test-people">' + rows + '</div>' +
            (st == 'done' ? '<div class="NB-team-buttons">' + N.button('', 'Done', 'grey', ' data-action="test-cancel"') + '<span class="NB-team-notify-quiet">You can send another test at 10:47 AM.</span></div>' : '') + '</div>';
    };

    var last_test_line = function () {
        if (UI.test || !UI.test_sent) return '';
        return '<div class="NB-team-notify-last-test">' + icon('paper-plane') + '<span>Last test: today at 10:42 AM by ' + esc(N.name('maya')) + '. Confirmed by 3 of 5.</span>' + N.link('', 'See results', ' data-action="test-see"') + '</div>';
    };

    // ===============
    // = Rules list  =
    // ===============

    // prototype-team.js: the rules of the folders the viewer sees (decision 2: anyone who sees a team folder makes,
    // changes and removes its rules).
    var rules_group = function () {
        var rows = _.map(_.sortBy(_.filter(UI.rules, N.sees_rule), function (r) { return _.indexOf(_.pluck(D.FOLDERS, 'id'), r.in_folder || r.place); }), function (r) {
            var site = r.place.indexOf('site:') === 0;
            var where = site ? N.favicon(r.place.slice(5), 'NB-team-notify-rule-favicon') : icon('folder');
            var meta = r.trigger == 'off' ? 'Off for this site, quieting Courts\' rule.' : !N.channels_of(r).length ? N.TRIGGER_NAMES[r.trigger] + ', posted to channels only.' :
                N.TRIGGER_NAMES[r.trigger] + ', to ' + N.audience_words(r).toLowerCase() + ', on ' + N.channel_words(N.channels_of(r)) +
                ', ' + N.frequency_name(r.frequency).toLowerCase() + '.';
            var posts = _.map(r.posts, function (id) {
                var c = N.channel(id);
                return '<span class="NB-team-notify-post-tag' + (c.state == 'bad' ? ' NB-team-notify-post-broken' : '') + '">' + icon(c.kind) + esc(c.name) + '</span>';
            }).join('');
            return '<div class="NB-team-notify-rule-row" data-action="open-editor" data-folder="' + (r.in_folder || r.place) + '"' + (site ? ' data-site="' + r.place.slice(5) + '"' : '') + ' role="button" tabindex="0">' +
                '<div class="NB-team-notify-rule-place">' + where + '<div><div class="NB-team-notify-rule-name" dir="auto">' + esc(N.place_name(r)) + '</div>' +
                    (site ? '<div class="NB-team-notify-rule-sub">Site in ' + esc(N.folder(r.in_folder).name) + '</div>' : '') + '</div></div>' +
                '<div class="NB-team-notify-rule-what"><div>' + esc(meta) + '</div><div class="NB-team-notify-rule-tags">' + (r.required ? '<span class="NB-team-notify-required-tag"' + (r.required_by ? ' data-tip="Required by ' + esc(N.name(r.required_by)) + ' ' + esc(when_words(r.required_when)) + '"' : '') + '>' + icon('lock') + 'Required</span>' : '') + posts +
                    '<span class="NB-team-notify-rule-by">Set by ' + esc(N.name(r.set_by)) + (r.changed_by ? ', changed by ' + esc(N.name(r.changed_by)) + ' today' : '') + '</span></div></div>' +
                '<div class="NB-team-notify-rule-edit">Edit' + icon('caret') + '</div></div>';
        }).join('');
        var add = UI.adding_rule ?
            '<div class="NB-team-notify-add-rule NB-team-appear"><label class="NB-team-field-label" for="NB-notify-add-rule">Set up notifications for</label><div class="NB-team-inline">' +
                N.select('', _.map(_.filter(D.FOLDERS, function (f) { return !N.rule_for(f.id) && N.sees_folder(f.id); }), function (f) { return [f.id, (f.parent ? '   ' : '') + f.name]; }), 'schools', ' id="NB-notify-add-rule" data-action="add-rule-pick"') +
                N.button('', 'Open its settings', 'green', ' data-action="add-rule-go"') + N.button('', 'Cancel', 'grey', ' data-action="add-rule-cancel"') + '</div></div>' :
            '<div class="NB-team-notify-rules-add">' + N.button('', icon('plus') + 'Add a rule', 'grey', ' data-action="add-rule"') + '<span class="NB-team-notify-quiet">Anyone on the team can add and change rules. Each change shows who made it.</span></div>';
        return '<div data-anchor="rules"></div>' + N.group('Rules', ['<div class="NB-team-notify-rules">' + rows + '</div>' + add]);
    };

    // ===============
    // = Channels    =
    // ===============

    // prototype-team.js: one channel, the same for every teammate (design 6.0 and 7.6): who connected it, the folders
    // that post there, and Send a test post (or Try again), Rename, Reconnect, Roll the secret on a webhook, and Remove.
    var channel_row = function (c) {
        var places = N.posting_places([c.id]);
        var primary = c.state == 'bad' ? N.button('', 'Try again', 'grey', ' data-action="channel-retry"') :
            N.button('', 'Send a test post', 'grey', ' data-action="channel-test" data-channel="' + c.id + '"');
        var links = [
            N.link('', 'Rename', ' data-action="channel-rename" data-channel="' + c.id + '"'),
            N.link('', 'Reconnect', ' data-action="channel-reconnect" data-channel="' + c.id + '"'),
            c.kind == 'webhook' ? N.link('', 'Roll the secret', ' data-action="channel-roll" data-channel="' + c.id + '"') : '',
            N.link('NB-team-notify-remove-link', 'Remove', ' data-action="channel-remove" data-channel="' + c.id + '"')
        ];
        var name = UI.renaming == c.id ?
            '<div class="NB-team-notify-rename"><input type="text" class="NB-team-input NB-team-notify-rename-input" value="' + esc(c.name) + '" aria-label="Channel name" dir="auto">' +
                N.button('', 'Save', 'green', ' data-action="channel-rename-save" data-channel="' + c.id + '"') + N.button('', 'Cancel', 'grey', ' data-action="channel-rename-cancel"') + '</div>' :
            '<div class="NB-team-notify-channel-name"><b dir="auto">' + esc(c.name) + '</b><span>' + esc(c.where) + '</span></div>';
        var row = '<div class="NB-team-notify-channel NB-team-notify-channel-' + c.state + (UI.light_channel == c.id ? ' NB-team-notify-lit' : '') + '">' +
            '<span class="NB-team-notify-kind NB-team-notify-kind-' + c.kind + '">' + icon(c.kind) + '</span>' +
            '<div class="NB-team-notify-channel-text">' + name +
            '<div class="NB-team-notify-channel-status">' + state_mark(c.state) + '<span>' + esc(c.status) + '</span></div>' +
            '<div class="NB-team-notify-quiet">' + (places.length ? 'Posts from ' + esc(N.and_list(places)) + '.' : 'No folder posts here yet.') +
                ' Added by <b>' + esc(N.name(c.by)) + '</b> ' + (c.by_when == 'just now' ? 'just now' : 'on ' + c.by_when) + '.</div>' +
            (UI.renaming == c.id ? '' : '<div class="NB-team-notify-channel-actions">' + _.compact(links).join('') + '</div>') + '</div>' +
            '<div class="NB-team-notify-channel-buttons">' + primary + '</div></div>';
        if (UI.confirm == 'remove-channel:' + c.id) row += remove_confirm(c);
        return row;
    };

    // prototype-team.js: the confirm in place before a channel goes (design 6.0): the folders that stop posting there,
    // and any rule that only posted there, which goes too.
    var remove_confirm = function (c) {
        var places = N.posting_places([c.id]);
        var going = N.rules_going_with([c.id]);
        var detail = (places.length ? N.and_list(places) + (places.length == 1 ? ' posts its' : ' post their') + ' stories there, and ' + (places.length == 1 ? 'stops.' : 'stop.') : 'No folder posts there.') +
            (going.length ? ' ' + N.and_list(_.map(going, function (r) { return N.own(N.place_name(r)); })) + ' rule only posted to ' + c.name + ', so it goes too.' : '') +
            ' Anyone on the team can add the channel again.';
        return N.confirm('Remove ' + esc(c.name) + '?', esc(detail), 'Remove ' + esc(c.name), 'channel-remove-yes');
    };

    // prototype-team.js: the connected Slack workspace's line, with who connected it, and Disconnect for everyone,
    // with the same confirm in place naming every channel that stops (design 6.0).
    var workspace_line = function () {
        if (UI.workspace_gone) {
            return '<div class="NB-team-notify-workspace">' + icon('slack') + '<span>Slack isn\'t connected.</span>' + N.link('', 'Add to Slack', ' data-action="channel-kind" data-kind="slack"') + '</div>';
        }
        var w = D.WORKSPACE;
        var slack = _.filter(UI.channels, function (c) { return c.kind == 'slack'; });
        var line = '<div class="NB-team-notify-workspace">' + icon('slack') + '<span><b>' + esc(w.name) + '</b>, connected by <b>' + esc(N.name(w.by)) + '</b> on ' + w.when + '.</span>' +
            '<span class="NB-team-notify-workspace-links">' + N.link('', 'Add a Slack channel', ' data-action="slack-add-channel"') + N.link('NB-team-notify-remove-link', 'Disconnect', ' data-action="slack-disconnect"') + '</span></div>';
        if (UI.confirm == 'disconnect') {
            var ids = _.pluck(slack, 'id');
            var going = N.rules_going_with(ids);
            var each = N.and_list(_.map(slack, function (c) {
                var places = N.posting_places([c.id]);
                return c.name + (places.length ? ' (' + places.join(', ') + ')' : '');
            }));
            var detail = 'Its ' + slack.length + (slack.length == 1 ? ' channel stops' : ' channels stop') + ' getting posts: ' + each + '.' +
                (going.length ? ' ' + N.and_list(_.map(going, function (r) { return N.own(N.place_name(r)); })) + ' rule only posted to Slack, so it goes too.' : '') +
                ' Anyone on the team can add it again.';
            line += '<div class="NB-team-notify-workspace-confirm">' + N.confirm('Disconnect the ' + esc(w.name) + '?', esc(detail), 'Disconnect', 'slack-disconnect-yes') + '</div>';
        }
        return line;
    };

    // prototype-team.js: the Slack button in Slack's own style, as Slack asks apps to show it. Drawn, not Slack's image.
    var slack_mark = '<svg class="NB-team-notify-slack-mark" viewBox="0 0 54 54" aria-hidden="true"><g fill="none" fill-rule="evenodd">' +
        '<path d="M19.712.133a5.381 5.381 0 0 0-5.376 5.387 5.381 5.381 0 0 0 5.376 5.386h5.376V5.52A5.381 5.381 0 0 0 19.712.133m0 14.365H5.376A5.381 5.381 0 0 0 0 19.884a5.381 5.381 0 0 0 5.376 5.387h14.336a5.381 5.381 0 0 0 5.376-5.387 5.381 5.381 0 0 0-5.376-5.386" fill="#36C5F0"/>' +
        '<path d="M53.76 19.884a5.381 5.381 0 0 0-5.376-5.386 5.381 5.381 0 0 0-5.376 5.386v5.387h5.376a5.381 5.381 0 0 0 5.376-5.387m-14.336 0V5.52A5.381 5.381 0 0 0 34.048.133a5.381 5.381 0 0 0-5.376 5.387v14.364a5.381 5.381 0 0 0 5.376 5.387 5.381 5.381 0 0 0 5.376-5.387" fill="#2EB67D"/>' +
        '<path d="M34.048 54a5.381 5.381 0 0 0 5.376-5.387 5.381 5.381 0 0 0-5.376-5.386h-5.376v5.386A5.381 5.381 0 0 0 34.048 54m0-14.365h14.336a5.381 5.381 0 0 0 5.376-5.386 5.381 5.381 0 0 0-5.376-5.387H34.048a5.381 5.381 0 0 0-5.376 5.387 5.381 5.381 0 0 0 5.376 5.386" fill="#ECB22E"/>' +
        '<path d="M0 34.249a5.381 5.381 0 0 0 5.376 5.386 5.381 5.381 0 0 0 5.376-5.386v-5.387H5.376A5.381 5.381 0 0 0 0 34.25m14.336-.001v14.364A5.381 5.381 0 0 0 19.712 54a5.381 5.381 0 0 0 5.376-5.387V34.25a5.381 5.381 0 0 0-5.376-5.387 5.381 5.381 0 0 0-5.376 5.387" fill="#E01E5A"/></g></svg>';

    var add_channel_panel = function () {
        var st = UI.channel_flow;
        if (!st) return '';
        var steps = function (current) {
            return '<ol class="NB-team-notify-steps">' + _.map(['Approve NewsBlur in Slack', 'Pick a channel', 'Pick the folders that post there'], function (s, i) {
                return '<li class="' + (i < current ? 'NB-done' : i == current ? 'NB-active' : '') + '"><span>' + (i < current ? icon('check') : (i + 1)) + '</span>' + s + '</li>';
            }).join('') + '</ol>';
        };
        var body;
        if (st == 'add') {
            body = '<div class="NB-team-notify-panel-title">Add a channel</div>' +
                '<div class="NB-pref-cards NB-team-notify-kind-cards">' + _.map([['slack', 'Slack', 'Any public channel, or a private one you invite NewsBlur to'], ['webhook', 'Webhook', 'Any https address, signed']], function (k) {
                    return '<div class="NB-pref-card NB-pref-field-card" role="button" tabindex="0" data-action="channel-kind" data-kind="' + k[0] + '"><span class="NB-team-notify-kind-art NB-team-notify-kind-' + k[0] + '">' + icon(k[0]) + '</span>' +
                        '<span class="NB-pref-caption">' + k[1] + '<span class="NB-team-notify-kind-sub">' + k[2] + '</span></span></div>';
                }).join('') + '</div>';
        } else if (st == 'slack') {
            body = '<div class="NB-team-notify-panel-title">Connect Slack</div>' + steps(0) +
                '<div class="NB-team-notify-slack-start"><button type="button" class="NB-team-notify-slack-button" data-action="slack-go">' + slack_mark + '<span>Add to <b>Slack</b></span></button>' +
                '<div class="NB-team-notify-quiet">Slack opens in this tab. You pick the workspace there and approve NewsBlur, then come back here to pick a channel. Your Slack admin may need to approve NewsBlur first.</div></div>' +
                '<div class="NB-team-notify-asks"><b>NewsBlur asks Slack to:</b> post messages in your public channels and in private channels you invite it to, and see channel names so you can pick one. It never reads messages.</div>';
        } else if (st == 'waiting') {
            body = '<div class="NB-team-notify-panel-title">Connect Slack</div>' + steps(0) +
                '<div class="NB-team-notify-waiting"><span class="NB-team-notify-spinner" aria-hidden="true"></span><span>Back from Slack. Connecting Harbor Dispatch Slack…</span></div>';
        } else if (st == 'cancelled') {
            body = '<div class="NB-team-notify-panel-title">Connect Slack</div>' + steps(0) +
                '<div class="NB-preference-error NB-team-error" role="alert">Slack wasn\'t connected. You pressed Cancel in Slack.</div><div class="NB-team-buttons">' + N.button('', 'Try again', 'grey', ' data-action="slack-go"') + '</div>';
        } else if (st == 'pick') {
            var listed = D.SLACK_CHANNELS.concat(UI.refreshed ? [D.SLACK_INVITED] : []);
            var rows = _.map(listed, function (sc) {
                var tag = sc.connected ? '<span class="NB-team-notify-slack-tag">Already posting</span>' :
                    sc.fresh ? '<span class="NB-team-notify-slack-tag NB-team-notify-slack-in">' + icon('check') + 'Just invited</span>' :
                    sc.private ? '<span class="NB-team-notify-slack-tag">Private</span>' : '';
                return '<button type="button" class="NB-team-notify-slack-channel' + (sc.connected ? ' NB-disabled' : '') + (sc.fresh ? ' NB-team-notify-lit' : '') + '" data-action="slack-pick" data-name="' + sc.name + '"' + (sc.connected ? ' disabled' : '') + '>' +
                    (sc.private ? icon('lock') : '<span class="NB-team-notify-hash">#</span>') + '<span class="NB-team-notify-slack-name">' + esc(sc.name.slice(1)) + '</span>' +
                    '<span class="NB-team-notify-slack-members">' + sc.members + ' members</span>' + tag + '</button>';
            }).join('');
            body = '<div class="NB-team-notify-panel-title">Pick a channel in Harbor Dispatch Slack</div>' + steps(1) +
                '<input type="text" class="NB-team-input NB-team-notify-slack-search" placeholder="Search channels" aria-label="Search channels">' +
                '<div class="NB-team-notify-slack-list">' + rows + '</div>' +
                '<div class="NB-team-notify-private-note">' + icon('lock') + '<span>Private channels show here once someone invites @NewsBlur to them in Slack: open the channel and type <code>/invite @NewsBlur</code>. Then press Refresh the list.</span>' +
                N.button('', 'Refresh the list', 'grey', ' data-action="slack-refresh"') + '</div>';
        } else if (st == 'folders') {
            body = '<div class="NB-team-notify-panel-title">Which folders post to ' + esc(UI.picked || '#transit-desk') + '?</div>' + steps(2) +
                N.chips(_.map(D.FOLDERS, function (f) {
                    return { id: 'NB-notify-post-folder-' + f.id, label: esc(f.name), checked: f.id == 'transit', class_name: '' };
                })) +
                '<div class="NB-team-notify-quiet NB-team-notify-under">A folder with no team notifications gets a rule that only posts here: every new story, to nobody\'s phone.</div>' +
                '<div class="NB-team-buttons">' + N.button('', 'Done', 'green', ' data-action="slack-done"') + '</div>';
        } else if (st == 'webhook' || st == 'refused') {
            var refused = st == 'refused';
            body = '<div class="NB-team-notify-panel-title">Add a webhook</div>' +
                '<label class="NB-team-field-label">Name</label><input type="text" class="NB-team-input" value="Newsroom wall" aria-label="Name">' +
                '<label class="NB-team-field-label">Address (https)</label><input type="text" class="NB-team-input' + (refused ? ' NB-team-notify-input-error' : '') + '" value="' + (refused ? 'http://10.0.4.12/newsblur' : 'https://wall.harbordispatch.example/newsblur') + '" aria-label="Address">' +
                (refused ? '<div class="NB-preference-error NB-team-error" role="alert">NewsBlur only posts to https addresses on the public internet. This one is http and points inside a private network.</div>' : '') +
                '<div class="NB-team-notify-quiet NB-team-notify-under">NewsBlur posts JSON for each story, signed so your server can check it came from NewsBlur. It never follows a redirect.</div>' +
                '<div class="NB-team-buttons">' + N.button('', 'Create', 'green', ' data-action="webhook-create"') + N.button('', 'Cancel', 'grey', ' data-action="channel-cancel"') + '</div>';
        } else if (st == 'secret') {
            body = '<div class="NB-team-notify-panel-title">' + (UI.rolled ? esc(UI.rolled) + ' has a new signing secret' : 'Newsroom wall is ready') + '</div>' +
                '<div class="NB-team-text">Your signing secret. Copy it now: NewsBlur won\'t show it again.' + (UI.rolled ? ' The old secret stops working now.' : '') + '</div>' +
                '<div class="NB-team-notify-secret"><code>whsec_Q2l0eUhhbGxCdWRnZXRXYXRjaC1TdG9ybXdhdGVy</code>' + N.button('', icon('copy') + 'Copy', 'grey', ' data-action="none"') + '</div>' +
                '<div class="NB-team-buttons">' + N.button('', 'Send a test', 'grey', ' data-action="none"') + N.link('', 'How to check signatures', ' data-action="none"') + N.button('', 'Done', 'green', ' data-action="channel-cancel"') + '</div>';
        } else if (st == 'post') {
            body = '<div class="NB-team-notify-panel-title">How a post looks in Slack</div>' + N.render_slack_post() +
                '<div class="NB-team-notify-quiet NB-team-notify-under">One post per story when its rule is Immediately, otherwise one summary post a window. The title opens the story on its site, and the button opens it in NewsBlur. Buttons that mark it read or save it for the team come later.</div>';
        }
        return '<div data-anchor="panel"></div><div class="NB-team-notify-panel NB-team-appear">' + body + (st != 'add' && st != 'secret' && st != 'post' ? '' : '') +
            '<button type="button" class="NB-team-notify-panel-close" data-action="channel-cancel" aria-label="Close">' + icon('x') + '</button></div>';
    };

    var channels_group = function () {
        var rows = _.map(UI.channels, channel_row).join('');
        var foot = UI.channel_flow ? '' : '<div class="NB-team-notify-rules-add">' + N.button('', icon('plus') + 'Add a channel', 'grey', ' data-action="channel-add"') +
            N.link('', 'See how a Slack post looks', ' data-action="channel-preview"') + '<span class="NB-team-notify-quiet">Anyone on the team can connect, test, rename and remove channels, and disconnect Slack. Each change shows who made it.</span></div>';
        return '<div data-anchor="channels"></div>' + N.group('Channels', [workspace_line() + '<div class="NB-team-notify-channels">' + rows + '</div>' + add_channel_panel() + foot]);
    };

    // prototype-team.js: the Limits group (design 2.1 and 7.2). The owner sets four numbers, each from its floor to
    // twice its default; everyone else sees them as text with who set them. The 20 emails a day is each account's own.
    var limits_group = function () {
        var set = _.filter(D.LIMITS, function (l) { return UI.limits[l.key] !== undefined; });
        var email = '<div class="NB-team-notify-limits-note">' + icon('email') + '<span>Notification emails stay at 20 a day for each teammate, counting their own. That limit is NewsBlur\'s, for every account, and isn\'t set here.</span></div>';
        var rows;
        if (N.is_owner()) {
            rows = _.map(D.LIMITS, function (l) {
                var value = UI.limits[l.key];
                var error = UI.limit_error && UI.limit_error[l.key];
                return N.row('NB-team-notify-limit-row', l.title, (l.hint ? l.hint + ' ' : '') + 'From ' + l.min + ' to ' + l.max + '. NewsBlur\'s default is ' + l.def + '.',
                    '<input type="number" class="NB-team-input NB-team-notify-limit-input' + (error ? ' NB-team-notify-input-error' : '') + '" min="' + l.min + '" max="' + l.max + '" step="1" value="' + (value === undefined ? l.def : value) + '" data-limit="' + l.key + '" aria-label="' + esc(l.title) + '">' +
                    (error ? '<div class="NB-preference-error NB-team-error" role="alert">' + esc(error) + '</div>' : ''));
            });
            rows.push('<div class="NB-team-notify-limits-foot">' + (set.length ? N.link('', 'Back to NewsBlur\'s defaults', ' data-action="limits-defaults"') : '<span class="NB-team-notify-quiet">These are NewsBlur\'s defaults.</span>') +
                '<span class="NB-team-notify-quiet">Only you, the owner, can change these.</span></div>' + email);
        } else {
            rows = _.map(D.LIMITS, function (l) {
                var value = UI.limits[l.key];
                return N.row('NB-team-notify-limit-row', l.title, l.hint || null, '<div class="NB-team-value"><div class="NB-team-value-main NB-team-notify-limit-value">' + (value === undefined ? l.def : value) + '</div>' +
                    (value !== undefined && value != l.def ? '<div class="NB-team-value-detail">NewsBlur\'s default is ' + l.def + '</div>' : '') + '</div>');
            });
            var by = set.length ? 'Set by <b>' + esc(N.name(UI.limits_by)) + '</b>, the owner, ' + (UI.limits_when == 'just now' ? 'just now' : 'on ' + UI.limits_when) + '.' : 'NewsBlur\'s defaults. <b>' + esc(N.name('maya')) + '</b>, the owner, can change them.';
            rows.unshift('<div class="NB-team-notify-limits-by">' + N.face('maya', true) + '<span>' + by + '</span></div>');
            rows.push(email);
        }
        return '<div data-anchor="limits"></div>' + N.group('Limits', rows, 'NB-team-notify-limits');
    };

    N.render_notifications_tab = function () {
        var grid_switch = '<div class="NB-team-segmented NB-team-layout-switch" role="group" aria-label="Show the checkup">' + _.map([['channels', 'By channel', 'phone'], ['folders', 'By folder', 'grid']], function (o) {
            return '<button type="button" data-action="grid" data-grid="' + o[0] + '" class="' + (N.S.grid == o[0] ? 'NB-active' : '') + '" aria-pressed="' + (N.S.grid == o[0]) + '">' + icon(o[2]) + o[1] + '</button>';
        }).join('') + '</div>';
        var thanks = UI.thanks ? N.notice('info NB-team-notify-thanks', '<div class="NB-team-notice-text">' + icon('check') + '<b>Thanks, that worked.</b> maya can see the test reached you in this browser.</div>') : '';
        var test_button = UI.test ? '' : N.button('NB-team-notify-test-open', icon('paper-plane') + 'Send a test', 'grey', ' data-action="test-open"');
        var legend = '<div class="NB-team-coverage-legend NB-team-notify-legend"><span>' + state_mark('good') + '<b>Working:</b> the last one went out, or a test was confirmed.</span><span>' + state_mark('wait') + '<b>Nothing sent lately:</b> set up, nothing sent or confirmed in 7 days.</span>' +
            '<span>' + state_mark('bad') + '<b>Won\'t arrive.</b></span><span>' + state_mark('never') + '<b>Not turned on</b> in a browser yet.</span><span>' + state_mark('dropped') + '<b>Turned off by them:</b> their own choice.</span>' +
            '<span class="NB-team-notify-legend-note">Older app versions can\'t confirm a test.</span></div>';
        var checkup = '<div class="NB-preference-group NB-team-notify-checkup-group' + (N.S.grid == 'folders' ? ' NB-team-matrix-group' : '') + '"><div class="NB-team-notify-group-heading"><div class="NB-preference-group-title">Checkup</div>' + test_button + '</div>' +
            test_panel() + last_test_line() + (N.S.grid == 'folders' ? checkup_by_folder() : checkup_by_channel()) + legend + '</div>';
        return thanks + '<div class="NB-team-coverage-top"><div class="NB-team-coverage-switches">' + grid_switch + '</div><div class="NB-team-coverage-asof"><span>As of Nov 30, 10:42 AM</span></div></div>' +
            callout() + checkup + rules_group() + channels_group() + limits_group();
    };

    // =====================
    // = A Slack post      =
    // =====================

    // prototype-team.js: a story as it shows in Slack (design 6.4's Block Kit), drawn in outside.css: it is Slack's
    // screen, not NewsBlur's. It holds the title, linking to the story, the site, the first 200 characters of the
    // text, the image, and Open in NewsBlur (decision 35). Visual question 4 is the line saying why the story is in
    // Focus: shown by default, left out with ?post=nofocus.
    // prototype-team.js: the story's picture in the Slack post: a drawn courthouse on the bay, not a real photo.
    var story_picture = function () {
        var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">' +
            '<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9CC3E0"/><stop offset="1" stop-color="#E8D9C4"/></linearGradient></defs>' +
            '<rect width="144" height="144" fill="url(#s)"/><rect y="104" width="144" height="40" fill="#5E87A3"/>' +
            '<path d="M30 58 L72 34 L114 58 Z" fill="#D9D2C5"/><rect x="34" y="58" width="76" height="8" fill="#CFC6B6"/>' +
            '<rect x="40" y="66" width="8" height="34" fill="#E7E1D6"/><rect x="56" y="66" width="8" height="34" fill="#E7E1D6"/>' +
            '<rect x="80" y="66" width="8" height="34" fill="#E7E1D6"/><rect x="96" y="66" width="8" height="34" fill="#E7E1D6"/>' +
            '<rect x="30" y="100" width="84" height="6" fill="#BDB3A2"/><path d="M0 112 Q36 106 72 112 T144 112 V144 H0 Z" fill="#4A7593"/></svg>';
        return 'data:image/svg+xml,' + encodeURIComponent(svg);
    };

    N.render_slack_post = function () {
        var s = D.STORY, site = D.SITES[s.site];
        var with_reason = N.S.post != 'nofocus';
        var text = s.text.length > 200 ? s.text.slice(0, 200).replace(/\s+\S*$/, '') + '…' : s.text;
        return '<div class="NB-outside-slack"><div class="NB-outside-slack-channel"># courts-alerts</div><div class="NB-outside-slack-message">' +
            '<img class="NB-outside-slack-avatar" src="/media/img/favicon_32.png" alt=""><div class="NB-outside-slack-body">' +
            '<div class="NB-outside-slack-who"><b>NewsBlur</b><span class="NB-outside-slack-app">APP</span><span class="NB-outside-slack-time">3:12 PM</span></div>' +
            '<div class="NB-outside-slack-section NB-outside-slack-with-image"><div><a href="#" data-action="none" title="Opens the story on ' + esc(site.title) + '"><b>' + esc(s.title) + '</b></a>' +
                '<div class="NB-outside-slack-text">' + esc(text) + '</div></div><div class="NB-outside-slack-thumb"><img src="' + story_picture() + '" alt="' + esc(site.title) + '"></div></div>' +
            '<div class="NB-outside-slack-context"><img src="' + N.favicon_src(s.site) + '" alt="">' + esc(site.title) + (with_reason ? ' · In Focus for the team: liked ' + esc(s.liked) : '') + '</div>' +
            '<div class="NB-outside-slack-actions"><span class="NB-outside-slack-button">Open in NewsBlur</span></div>' +
            '</div></div></div>';
    };

})(window.NBN);
