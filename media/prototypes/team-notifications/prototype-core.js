// prototype-core.js: the shared state, helpers and rules of the team notifications prototype
// (media/prototypes/team-notifications). The other prototype-*.js files draw with these; prototype.js runs the
// page. It draws the reader's own markup, dumped from the running reader into reference/, so css/reader/*.css
// styles it, and prototype.css adds only what is new. Nothing here talks to a server or persists.

window.NBN = (function () {

    var D = window.NB_NOTIFY_DATA;
    var N = { D: D };

    // ==========
    // = State  =
    // ==========

    // prototype-core.js: S is what the URL holds (prototype.js read_url and write_url); UI is what a redraw keeps
    // but the URL doesn't.
    N.S = {};
    N.UI = {};

    N.viewer = function () { return D.VIEWERS[N.S.as] || D.VIEWERS.maya; };
    N.viewer_id = function () { return N.viewer().id; };
    N.is_member = function () { return N.viewer().role == 'member'; };
    N.is_owner = function () { return N.viewer().role == 'owner'; };
    N.person = function (id) { return _.find(D.PEOPLE, function (p) { return p.id == id; }) || D.VIEWERS[id]; };
    N.folder = function (id) { return _.find(D.FOLDERS, function (f) { return f.id == id; }); };
    N.site = function (id) { return D.SITES[id]; };
    N.channel = function (id) { return _.find(N.UI.channels || D.CHANNELS, function (c) { return c.id == id; }); };

    // prototype-core.js: the working copy of the rules and choices, so an edit on one screen shows on the others
    // until a deep link resets them.
    N.reset_rules = function () {
        N.UI.rules = JSON.parse(JSON.stringify(D.RULES));
        N.UI.choices = JSON.parse(JSON.stringify(D.CHOICES));
        N.UI.channels = JSON.parse(JSON.stringify(D.CHANNELS));
    };
    N.rule_for = function (place) { return _.find(N.UI.rules, function (r) { return r.place == place; }); };
    N.rule = function (id) { return _.find(N.UI.rules, function (r) { return r.id == id; }); };
    N.choice = function (person_id, rule_id) { return N.UI.choices[person_id + ':' + rule_id] || {}; };

    // ============
    // = Helpers  =
    // ============

    N.esc = function (text) {
        return String(text == null ? '' : text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    };

    // prototype-core.js: the team dialog's glyphs (reader.css .NB-team-icon-*), and the new ones in prototype.css.
    N.icon = function (name, extra) {
        return '<span class="NB-team-icon NB-team-icon-' + name + (extra ? ' ' + extra : '') + '" aria-hidden="true"></span>';
    };

    N.favicon_src = function (site_id) {
        var site = D.SITES[site_id];
        var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" rx="7" fill="' + site.color + '"/>' +
            '<text x="16" y="22.5" font-family="Helvetica, Arial, sans-serif" font-size="19" font-weight="700" fill="#fff" text-anchor="middle">' + site.letter + '</text></svg>';
        return 'data:image/svg+xml,' + encodeURIComponent(svg);
    };
    N.favicon = function (site_id, class_name) {
        return '<img src="' + N.favicon_src(site_id) + '" class="' + (class_name || 'feed_favicon') + '" alt="">';
    };

    // prototype-core.js: reader_team.js make_face and make_avatar.
    N.face = function (id, small) {
        var p = N.person(id);
        return '<span class="NB-team-face' + (small ? ' NB-team-face-small' : '') + '" style="--nb-avatar-hue: ' + p.hue + '" aria-hidden="true">' + p.name.charAt(0).toUpperCase() + '</span>';
    };
    N.faces = function (ids, small) {
        return '<span class="NB-team-faces">' + _.map(ids, function (id) { return N.face(id, small); }).join('') + '</span>';
    };
    N.avatar = function (id) {
        var p = N.person(id);
        return '<div class="NB-team-avatar NB-team-avatar-initial" style="--nb-avatar-hue: ' + p.hue + '" aria-hidden="true">' + p.name.charAt(0).toUpperCase() + '</div>';
    };

    N.and_list = function (names) {
        if (names.length <= 1) return names.join('');
        if (names.length == 2) return names[0] + ' and ' + names[1];
        return names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
    };
    N.name = function (id) { return id == N.viewer_id() ? 'you' : id; };
    // prototype-core.js: a possessive that reads right after a name ending in s ("Courts' settings").
    N.own = function (name) { return name + (/s$/.test(name) ? '\'' : '\'s'); };
    // prototype-core.js: whose, for a teammate: "your" for the viewer, "priya's" for anyone else.
    N.whose = function (id) { return id == N.viewer_id() ? 'your' : N.own(id); };
    N.Name = function (id) { return id == N.viewer_id() ? 'You' : id; };

    // ==================
    // = Dialog pieces  =
    // ==================

    // prototype-core.js: common/settings_dialog.js make_group and make_row.
    N.group = function (title, rows, class_name, extra_heading) {
        return '<div class="NB-preference-group ' + (class_name || '') + '">' +
            (extra_heading ? '<div class="NB-team-notify-group-heading"><div class="NB-preference-group-title">' + title + '</div>' + extra_heading + '</div>' :
                '<div class="NB-preference-group-title">' + title + '</div>') +
            '<div class="NB-preference-group-rows">' + _.compact(rows).join('') + '</div></div>';
    };
    N.row = function (class_name, title, hint, controls) {
        return '<div class="NB-preference ' + class_name + '"><div class="NB-preference-label"><div class="NB-preference-title">' + title + '</div>' +
            (hint ? '<div class="NB-preference-sublabel">' + hint + '</div>' : '') + '</div>' +
            '<div class="NB-preference-options">' + controls + '</div></div>';
    };
    // prototype-core.js: reader_team.js make_button and make_link_button.
    N.button = function (class_name, label, color, data) {
        return '<button type="button" class="NB-modal-submit-button NB-modal-submit-' + (color || 'grey') + ' ' + class_name + '"' + (data || '') + '>' + label + '</button>';
    };
    N.link = function (class_name, label, data) {
        return '<button type="button" class="NB-team-link-button ' + class_name + '"' + (data || '') + '>' + label + '</button>';
    };
    N.art = function (name) {
        return '<span class="NB-pref-art">' + NEWSBLUR.NotifyArt.draw(name) + '</span>';
    };
    // prototype-core.js: settings_dialog.js make_field_cards, each card a choice the click handler applies.
    N.cards = function (options, active_value, data_name, class_name) {
        return '<div class="NB-pref-cards ' + (class_name || '') + '" role="radiogroup">' + _.map(options, function (option) {
            var active = option.value == active_value;
            return '<div class="NB-pref-card NB-pref-field-card' + (active ? ' NB-active' : '') + '" role="radio" tabindex="0" aria-checked="' + active + '" data-' + data_name + '="' + option.value + '"' +
                (option.tip ? ' data-tip="' + N.esc(option.tip) + '"' : '') + '>' + N.art(option.art) + '<span class="NB-pref-caption">' + option.caption + '</span></div>';
        }).join('') + '</div>';
    };
    // prototype-core.js: settings_dialog.js make_chips, checkboxes drawn as chips.
    N.chips = function (items, class_name) {
        return '<div class="NB-pref-chips ' + (class_name || '') + '">' + _.map(items, function (item) {
            return '<div class="NB-pref-chip' + (item.class_name ? ' ' + item.class_name : '') + '"' + (item.tip ? ' data-tip="' + N.esc(item.tip) + '"' : '') + '>' +
                '<input type="checkbox" id="' + item.id + '"' + (item.checked ? ' checked' : '') + (item.disabled ? ' disabled' : '') + (item.data || '') + '>' +
                '<label for="' + item.id + '">' + (item.before || '') + item.label + '</label></div>';
        }).join('') + '</div>';
    };
    N.notice = function (kind, html) {
        return '<div class="NB-team-notice NB-team-notice-' + kind + '" role="status">' + html + '</div>';
    };
    // prototype-core.js: reader_team.js make_confirm, the question asked in place, never in a second dialog.
    N.confirm = function (question, detail, yes_label, yes_action, color) {
        return '<div class="NB-team-confirm NB-team-appear" role="group"><div class="NB-team-confirm-question"><div class="NB-team-confirm-title">' + question + '</div>' +
            (detail ? '<span class="NB-team-confirm-detail">' + detail + '</span>' : '') + '</div>' +
            '<div class="NB-team-buttons">' + N.button('', yes_label, color || 'red', ' data-action="' + yes_action + '"') +
            N.button('', 'Cancel', 'grey', ' data-action="confirm-cancel"') + '</div></div>';
    };
    N.select = function (class_name, options, current, data) {
        return '<div class="NB-team-inline-select"><select class="' + class_name + '"' + (data || '') + '>' + _.map(options, function (option) {
            return '<option value="' + option[0] + '"' + (option[0] == current ? ' selected' : '') + '>' + option[1] + '</option>';
        }).join('') + '</select></div>';
    };

    // prototype-core.js: the channel glyphs of a rule (phone, browser, email) and of outside channels.
    N.CHANNEL_NAMES = { phone: 'Phone', browser: 'Browser', email: 'Email' };
    N.CHANNEL_ICONS = { phone: 'phone', browser: 'browser', email: 'email' };
    N.KIND_NAMES = { slack: 'Slack', webhook: 'Webhook' };

    // ===========
    // = Rules   =
    // ===========

    // prototype-core.js: "training" is visual question 5's third card, "Matches team training", which behaves exactly
    // like "Only Focus stories" (decision 7). It shows only with ?triggers=three.
    N.TRIGGER_NAMES = { off: 'Off', every: 'Every new story', focus: 'Only Focus stories', training: 'Matches team training', same: 'Same as the folder' };
    N.is_focus = function (trigger) { return trigger == 'focus' || trigger == 'training'; };
    N.frequency_name = function (value) {
        return (_.find(D.FREQUENCIES, function (f) { return f[0] == value; }) || D.FREQUENCIES[0])[1];
    };
    // prototype-core.js: the product's sentence under "How often", or '' for Immediately.
    N.frequency_note = function (value) { return D.FREQUENCY_NOTES[value] || ''; };

    // prototype-core.js: whether the viewer sees a team folder: the owner sees every folder, anyone else the folders
    // they get (decision 19: the checkup and the rules, for the folders they see).
    N.sees_folder = function (folder_id) {
        var f = N.folder(folder_id);
        return N.is_owner() || f.gets == 'everyone' || _.contains(f.gets, N.viewer_id());
    };
    N.sees_rule = function (rule) { return N.sees_folder(rule.in_folder || rule.place); };

    // prototype-core.js: where a rule sits, in words: a folder's name, or a site and the folder it's in.
    N.place_name = function (rule) {
        if (rule.place.indexOf('site:') === 0) return D.SITES[rule.place.slice(5)].title;
        return N.folder(rule.place).name;
    };

    // prototype-core.js: who a rule reaches before anyone's choices (design 2.3): everyone who gets the folder, its
    // assignees, or the chosen teammates among them.
    N.audience = function (rule) {
        var folder_id = rule.place.indexOf('site:') === 0 ? rule.in_folder : rule.place;
        var f = N.folder(folder_id);
        var gets = f.gets == 'everyone' ? _.pluck(D.PEOPLE, 'id') : f.gets;
        if (rule.audience == 'assigned') return _.intersection(gets, f.assigned);
        if (rule.audience == 'chosen') return _.intersection(gets, rule.chosen);
        return gets;
    };
    N.audience_words = function (rule) {
        var n = N.audience(rule).length;
        if (rule.audience == 'assigned') return 'Assigned teammates (' + n + ')';
        if (rule.audience == 'chosen') return N.and_list(N.audience(rule)) ;
        return 'Everyone who gets it (' + n + ')';
    };
    N.channels_of = function (rule) {
        return _.filter(['phone', 'browser', 'email'], function (c) { return rule[c]; });
    };
    N.channel_words = function (channels, how) {
        var words = { phone: how ? 'on your phone' : 'phone', browser: how ? 'in your browser' : 'browser', email: how ? 'by email' : 'email' };
        return N.and_list(_.map(channels, function (c) { return words[c]; }));
    };

    // prototype-core.js: one teammate's channels on one rule after their choices (design 1.5): an optional rule
    // turned off gives none, and a dropped channel is left out. A required rule ignores choices.
    N.person_channels = function (rule, person_id) {
        var channels = N.channels_of(rule);
        if (rule.required) return channels;
        var choice = N.choice(person_id, rule.id);
        if (choice.off) return [];
        return _.reject(channels, function (c) { return choice[c]; });
    };

    // prototype-core.js: the rule sentence used in the rules list, "Set by your team" and the sentence editor.
    N.rule_sentence = function (rule, for_person) {
        if (rule.trigger == 'off') return 'Off for this site, so ' + N.esc(N.folder(rule.in_folder).name) + '\'s rule doesn\'t ring here.';
        var what = rule.trigger == 'every' ? 'Every new story' : rule.trigger == 'training' ? 'Stories that match team training' : 'Only Focus stories';
        var where = rule.place.indexOf('site:') === 0 ? ' from ' + N.esc(N.place_name(rule)) : ' in ' + N.esc(N.place_name(rule));
        var how_often = rule.frequency ? ', ' + N.frequency_name(rule.frequency).toLowerCase() : '';
        var channels = for_person ? N.person_channels(rule, for_person) : N.channels_of(rule);
        return what + where + how_often + ', ' + (channels.length ? N.channel_words(channels, !!for_person) : 'nowhere') + '.';
    };

    // ==============
    // = Checkup    =
    // ==============

    N.STATE_WORDS = { good: 'Working', wait: 'Nothing sent lately', bad: 'Won\'t arrive', never: 'Not turned on', none: 'Nothing set up', dropped: 'Turned off by them', off: 'Turned off by them', blank: 'No team notifications here' };

    // prototype-core.js: the rules reaching a person, folder rules and the site rules inside them.
    N.rules_reaching = function (person_id) {
        return _.filter(N.UI.rules, function (rule) {
            return rule.trigger != 'off' && N.channels_of(rule).length && _.contains(N.audience(rule), person_id);
        });
    };

    // prototype-core.js: the rules that post to a channel, and the folders they are on, for "Posts from" and the
    // remove confirm (design 6.0).
    N.rules_posting_to = function (channel_ids) {
        return _.filter(N.UI.rules, function (rule) { return _.intersection(rule.posts, channel_ids).length; });
    };
    N.posting_places = function (channel_ids) {
        return _.map(N.rules_posting_to(channel_ids), N.place_name);
    };
    // prototype-core.js: rules that would send nowhere once these channels go: no phone, browser or email, and no
    // other channel. They go with the channels.
    N.rules_going_with = function (channel_ids) {
        return _.filter(N.rules_posting_to(channel_ids), function (rule) {
            return !N.channels_of(rule).length && !_.difference(rule.posts, channel_ids).length;
        });
    };
    N.remove_channels = function (channel_ids) {
        var going = _.pluck(N.rules_going_with(channel_ids), 'id');
        N.UI.rules = _.reject(N.UI.rules, function (rule) { return _.contains(going, rule.id); });
        _.each(N.UI.rules, function (rule) { rule.posts = _.difference(rule.posts, channel_ids); });
        N.UI.channels = _.reject(N.UI.channels, function (c) { return _.contains(channel_ids, c.id); });
    };

    // prototype-core.js: noor away for the ?away=1 variant (design 5.1's red row for 90 days away).
    N.away = function (person_id) { return N.S.away == '1' && person_id == 'noor'; };

    // prototype-core.js: a person's state on one channel: their best device, or what the checkup says instead.
    N.channel_state = function (person_id, channel) {
        // prototype-core.js: the "All clear" state shows every channel working.
        if (N.UI.allclear) return { state: 'good', reason: 'Shown recently.', short: 'Shown today', name: '' };
        var devices = D.DEVICES[person_id];
        if (channel == 'email') return devices.email;
        var list = devices[channel];
        if (!list || !list.length) return { state: 'none', reason: 'No ' + channel + ' is set up for notifications.', short: 'None set up' };
        var order = ['good', 'wait', 'never', 'bad', 'none'];
        return _.sortBy(list, function (d) { return order.indexOf(d.state); })[0];
    };

    // prototype-core.js: a person's state for one rule, from the channels left after their choices (design 4.3):
    // green if any is green, amber if any is amber, gray for a rule they turned off, red otherwise.
    N.rule_state = function (rule, person_id) {
        if (!N.channels_of(rule).length || !_.contains(N.audience(rule), person_id)) return 'blank';
        if (N.away(person_id)) return 'bad';
        var channels = N.person_channels(rule, person_id);
        if (!channels.length) return 'off';
        var states = _.map(channels, function (c) { return N.channel_state(person_id, c).state; });
        if (_.contains(states, 'good')) return 'good';
        if (_.contains(states, 'wait')) return 'wait';
        return 'bad';
    };

    // prototype-core.js: the teammates whose team notifications won't all arrive, with the rules each will miss,
    // for the callout over the checkup.
    N.problems = function () {
        return _.compact(_.map(D.PEOPLE, function (p) {
            var missed = _.filter(N.rules_reaching(p.id), function (rule) { return N.sees_rule(rule) && N.rule_state(rule, p.id) == 'bad'; });
            if (!missed.length) return null;
            return { person: p.id, rules: missed };
        }));
    };

    // ===============
    // = Tooltips    =
    // ===============

    // prototype-core.js: reader_utils.js show_tip, the one instant tooltip the reader moves between elements.
    N.show_tip = function (target) {
        var tip = document.querySelector('.NB-tip');
        if (!tip) {
            tip = document.createElement('div');
            tip.className = 'NB-tip';
            tip.setAttribute('role', 'tooltip');
            tip.innerHTML = '<div class="NB-tip-text"></div><div class="NB-tip-arrow"></div>';
            document.body.appendChild(tip);
        }
        var anchor = target.querySelector('.NB-pref-art') || target;
        var rect = anchor.getBoundingClientRect();
        tip.querySelector('.NB-tip-text').textContent = target.getAttribute('data-tip');
        tip.classList.add('NB-visible');
        var width = tip.offsetWidth, height = tip.offsetHeight;
        var center = rect.left + rect.width / 2;
        var left = Math.max(8, Math.min(window.innerWidth - width - 8, center - width / 2));
        var below = rect.top - height - 10 < 84;
        tip.classList.toggle('NB-below', below);
        tip.style.left = left + 'px';
        tip.style.top = (below ? rect.bottom + 10 : rect.top - height - 10) + 'px';
        tip.querySelector('.NB-tip-arrow').style.left = (center - left) + 'px';
    };
    N.hide_tip = function () {
        var tip = document.querySelector('.NB-tip');
        if (tip) tip.classList.remove('NB-visible');
    };

    return N;

})();
