// prototype.js: runs the team notifications prototype (media/prototypes/team-notifications): the screens and their
// states, the switcher bars, drawing, and every click, key and deep link. The drawing is in prototype-reader.js,
// prototype-team.js and prototype-yours.js, on the shared pieces of prototype-core.js.
//
// State lives in the URL: the screen in the hash (#editor, #tab, #test, #yours, #channels, #browser, #reader,
// #phone) and everything else in the query (?theme=dark&as=priya&state=create&editor=sentence&triggers=three
// &grid=folders&yours=table&post=nofocus&menu=dialog&banner=none&browser=safari&away=1).

(function (N) {

    var D = N.D, S = N.S, UI = N.UI;
    var REF = {};

    var SCREENS = [
        ['editor', 'Editor'], ['tab', 'Tab'], ['test', 'Test'], ['yours', 'Set by team'],
        ['channels', 'Channels'], ['browser', 'Browser'], ['reader', 'Reader'], ['phone', 'Phone']
    ];
    var STATES = {
        editor: [['edit', 'Courts'], ['none', 'No rule'], ['create', 'Creating'], ['inner', 'Inner folder'], ['site', 'One site'], ['transit', 'Liked site'], ['remove', 'Removing'], ['folders', 'Folders list']],
        tab: [['checkup', 'Checkup'], ['cell', 'A cell'], ['allclear', 'All clear'], ['rules', 'Rules'], ['channels', 'Channels'], ['limits', 'Limits'], ['limitsdefault', 'Limits at defaults'], ['limitsrefused', 'Limit refused']],
        test: [['compose', 'To me'], ['choose', 'To one'], ['confirm', 'To everyone'], ['sending', 'Sending'], ['results', 'Arriving'], ['done', 'Done'], ['toosoon', '5 minutes'], ['recipient', '5 an hour'], ['daily', '20 a day']],
        yours: [['optional', 'Optional'], ['dropped', 'Channel off'], ['off', 'Rule off'], ['required', 'Required'], ['all', 'All notifications'], ['popover', 'Popover']],
        channels: [['list', 'List'], ['add', 'Add'], ['slack', 'Slack'], ['waiting', 'Back'], ['cancelled', 'Cancelled'], ['pick', 'Pick'], ['private', 'Private'], ['folders', 'Folders'],
            ['connected', 'Connected'], ['post', 'Post'], ['webhook', 'Webhook'], ['refused', 'Refused'], ['secret', 'Secret'], ['broken', 'Paused'],
            ['rename', 'Rename'], ['remove', 'Remove'], ['disconnect', 'Disconnect']],
        browser: [['card', 'Card'], ['prompt', 'Prompt'], ['allowed', 'Allowed'], ['blocked', 'Blocked'], ['second', 'Second browser'], ['iphone', 'iPhone']],
        reader: [['banner', 'Banner'], ['menu', 'Menu'], ['arrived', 'Arrived'], ['thanks', 'Tapped']],
        phone: [['tab', 'Tab'], ['editor', 'Editor'], ['yours', 'Set by your team']]
    };
    var DEFAULTS = { screen: 'editor', theme: 'light', as: 'maya', state: '', editor: 'rows', triggers: 'two', grid: 'channels', yours: 'blocks', post: 'full', menu: 'menu', banner: 'line', browser: 'chrome', away: '0', frame: '' };
    var REC = '<span class="NB-proto-rec" title="Recommended">★</span>';
    var TEAM_SCREENS = ['editor', 'tab', 'test', 'channels'];

    // ==========
    // = URL    =
    // ==========

    var read_url = function () {
        _.each(_.keys(S), function (k) { delete S[k]; });
        _.extend(S, DEFAULTS);
        var hash = window.location.hash.replace('#', '');
        if (_.find(SCREENS, function (s) { return s[0] == hash; })) S.screen = hash;
        _.each(window.location.search.replace('?', '').split('&'), function (pair) {
            var parts = pair.split('=');
            if (parts[0] && _.has(DEFAULTS, parts[0])) S[parts[0]] = decodeURIComponent(parts[1] || '');
        });
        if (!D.VIEWERS[S.as]) S.as = 'maya';
        // prototype.js: the invite step for public channels is gone (second interview), so its old link shows the
        // private channel that appeared after an invite.
        if (S.screen == 'channels' && S.state == 'notin') S.state = 'private';
        // prototype.js: Microsoft Teams waits for its own app (decision 31), so its old links show the two kinds left.
        if (S.screen == 'channels' && (S.state == 'teams' || S.state == 'teamstest')) S.state = 'add';
        // prototype.js: the compact post is gone (decision 35 settled the post's content); its old link shows the post
        // without the Focus reason, the side of visual question 4 nearest to it.
        if (S.post == 'compact') S.post = 'nofocus';
        // prototype.js: casey is on no team, so the team dialog's screens show maya's.
        if (S.as == 'casey' && _.contains(TEAM_SCREENS.concat(['reader']), S.screen)) S.as = 'maya';
        if (!_.find(STATES[S.screen], function (st) { return st[0] == S.state; })) S.state = STATES[S.screen][0][0];
    };

    var write_url = function () {
        if (S.frame) return;
        var query = _.compact(_.map(DEFAULTS, function (value, key) {
            if (key == 'screen' || key == 'frame') return null;
            if (key == 'state' && S.state == STATES[S.screen][0][0]) return null;
            if (S[key] == value) return null;
            return key + '=' + encodeURIComponent(S[key]);
        })).join('&');
        window.history.replaceState(null, '', window.location.pathname + (query ? '?' + query : '') + '#' + S.screen);
    };

    // ===============
    // = UI state    =
    // ===============

    var clear_ui = function () {
        _.each(_.keys(UI), function (k) { delete UI[k]; });
    };

    // prototype.js: what each deep link starts from. Everything is reset, so a link always shows the same screen.
    var apply_state = function () {
        var keep_status = UI.status;
        clear_ui();
        N.reset_rules();
        UI.own = { email: false, web: false, ios: false, android: false, focus: false };
        // prototype.js: the owner has raised each teammate's hourly team notifications to 30 (design 2.1).
        UI.limits = { notify_hourly: 30 };
        UI.limits_by = 'maya';
        UI.limits_when = 'November 29';
        UI.limit_error = {};
        UI.scroll_to = null;
        var st = S.state;
        if (S.screen == 'editor' || (S.screen == 'phone' && st == 'editor')) {
            var at = { edit: ['courts'], none: ['schools'], create: ['schools'], inner: ['labor'], site: ['courts', 'courthouse'], transit: ['transit'], remove: ['courts'], folders: [null] }[S.screen == 'phone' ? 'edit' : st];
            UI.folder = at[0];
            UI.site = at[1] || null;
            UI.editing = null;
            if (UI.site) UI.editing = N.rule_for('site:' + UI.site);
            else if (UI.folder) UI.editing = N.rule_for(UI.folder);
            if (st == 'create') {
                UI.editing = { id: 'r-new', place: 'schools', trigger: 'every', audience: 'everyone', chosen: [], phone: true, browser: true, email: false, required: false, frequency: '', posts: [], set_by: 'you', set_when: 'today', changed_by: null };
                UI.rules.push(UI.editing);
                UI.status = 'Saved';
            }
            if (st == 'remove') UI.confirm = 'remove-rule';
            UI.scroll_to = UI.site || st == 'folders' ? null : st == 'remove' ? 'remove' : 'notifications';
        }
        if (S.screen == 'tab' || (S.screen == 'phone' && st == 'tab')) {
            if (st == 'cell') UI.cell = 'priya:phone';
            if (st == 'rules') UI.scroll_to = 'rules';
            if (st == 'channels') UI.scroll_to = 'channels';
            if (st == 'limits' || st == 'limitsdefault' || st == 'limitsrefused') UI.scroll_to = 'limits';
            if (st == 'limitsdefault') UI.limits = {};
            if (st == 'limitsrefused') UI.limit_error = { notify_hourly: 'Choose a number from 5 to 40.' };
            if (st == 'allclear') {
                _.each(UI.channels, function (c) { c.state = 'good'; c.status = 'Working. Last post 4 minutes ago.'; });
                UI.allclear = true;
            }
        }
        if (S.screen == 'test') {
            UI.test = { compose: 'compose', choose: 'compose', confirm: 'confirm', sending: 'sending', results: 'results', done: 'done', toosoon: 'toosoon', recipient: 'recipient', daily: 'daily' }[st];
            UI.test_to = { compose: 'me', choose: 'choose', confirm: 'everyone', sending: 'everyone', results: 'everyone', done: 'everyone', toosoon: 'everyone', recipient: 'choose', daily: 'everyone' }[st];
            UI.test_people = st == 'choose' || st == 'recipient' ? ['priya'] : [];
            UI.test_elapsed = st == 'results' ? 3.2 : 0;
            if (st == 'results') UI.animate_from = 3.2;
        }
        if (S.screen == 'yours' || (S.screen == 'phone' && st == 'yours')) {
            delete UI.choices['priya:r-cityhall'];
            var me = N.viewer_id();
            if (st == 'dropped' || S.screen == 'phone') { UI.choices[me + ':r-cityhall'] = { browser: true }; UI.own.email = true; }
            if (st == 'off') UI.choices[me + ':r-cityhall'] = { off: true };
            if (st == 'all') UI.choices[me + ':r-cityhall'] = { browser: true };
        }
        if (S.screen == 'channels') {
            UI.scroll_to = _.contains(['list', 'broken', 'remove', 'connected', 'rename', 'disconnect'], st) ? 'channels' : 'panel';
            UI.channel_flow = { list: null, add: 'add', slack: 'slack', waiting: 'waiting', cancelled: 'cancelled', pick: 'pick', 'private': 'pick', folders: 'folders', connected: null, post: 'post',
                webhook: 'webhook', refused: 'refused', secret: 'secret', broken: null, remove: null, rename: null, disconnect: null }[st];
            if (st == 'private') UI.refreshed = true;
            if (st == 'broken') UI.light_channel = 'slack-courts';
            if (st == 'remove') UI.confirm = 'remove-channel:slack-cityhall';
            if (st == 'rename') UI.renaming = 'webhook-desk';
            if (st == 'disconnect') UI.confirm = 'disconnect';
            if (st == 'connected') {
                UI.channels.unshift({ id: 'slack-transit', kind: 'slack', name: '#transit-desk', where: 'Harbor Dispatch Slack', state: 'good', status: 'Connected just now. NewsBlur posted a hello there.',
                    by: N.viewer_id(), by_when: 'just now' });
                N.rule_for('transit').posts.push('slack-transit');
                UI.light_channel = 'slack-transit';
                UI.status = 'Saved';
            }
        }
        if (S.screen == 'reader' && st == 'thanks') UI.thanks = true;
        if (keep_status && UI.status === undefined) UI.status = null;
    };

    // ===============
    // = The chrome  =
    // ===============

    var proto_group = function (key, options, current) {
        return '<div class="NB-proto-group" role="group">' + _.map(options, function (option) {
            return '<button type="button" data-proto="' + key + '" data-value="' + option[0] + '" class="' + (option[0] == current ? 'NB-active' : '') + '">' + option[1] + '</button>';
        }).join('') + '</div>';
    };

    var NOTES = {
        editor: { edit: 'A required Focus rule, every hour. Who made it, who made it required and who last changed it come first.', none: 'Pick a trigger to make the rule; each change saves.', create: 'Picking "Every new story" made the rule with these defaults.',
            inner: 'Labor follows Port and Shipping until it gets its own.', site: 'Off on one site quiets the folder\'s rule there.', transit: 'A liked site makes every story Focus. The estimate says so.',
            remove: 'The confirm in place.', folders: 'The Folders list gains a Notifications column.' },
        tab: { checkup: 'Click a cell for its devices. Everyone sees the checkup for the folders they see.', cell: 'Owners and managers see each device\'s platform, name, state and dates; members see states and reasons.', allclear: 'Nothing wrong.', rules: 'Every rule of the folders you see, with who set it.', channels: 'Channels: anyone on the team manages them.',
            limits: 'The owner sets the limits; everyone else sees them. View as devon or priya.', limitsdefault: 'No limit changed: NewsBlur\'s defaults.', limitsrefused: 'A number out of range is refused and goes back.' },
        test: { compose: 'Anyone sends a test to anyone.', choose: 'Pick teammates.', confirm: 'Everyone asks first, in place.', sending: '', results: 'Answers arrive live.', done: 'The summary once it settles.',
            toosoon: 'One test every 5 minutes from each person.', recipient: 'At most 5 an hour to any one teammate.', daily: '20 tests a day for the team.' },
        yours: { optional: 'priya on a City Hall site, with her own checkup row. Turn channels off one by one, or all of it.', dropped: 'Browser dropped, email on as priya\'s own, with its How often: phone and email arrive.', off: 'The whole rule off for priya.',
            required: 'Courts\' rule is required: locked, with who to ask.', all: 'All Notifications lists every team rule.', popover: 'The feed options popover on a team site.' },
        channels: { list: 'The same for every teammate. View as priya.', add: 'Anyone on the team connects channels: Slack and webhooks.', slack: 'Add to Slack, in Slack\'s own style.', waiting: 'NewsBlur\'s tab after Slack sends the person back.', cancelled: 'Cancel in Slack.',
            pick: 'Any public channel can be picked at once.', 'private': 'A private channel shows after an invite and Refresh the list.', folders: 'Then the folders that post there.', connected: 'The new channel lights once, with who added it.', post: 'Drawn as Slack shows it. Question 4: with or without why it\'s in Focus.',
            webhook: '', refused: 'The refusal says why.', secret: 'Shown once, to whoever made it.', broken: 'Paused at once on a permanent refusal, with the fix.',
            rename: 'Renaming in place.', remove: 'The confirm names the folders that stop, and the rule that goes.', disconnect: 'Disconnecting Slack, the same confirm.' },
        browser: { card: 'Shown after a rule or setting uses Browser. Asks nothing until clicked.', prompt: 'The browser\'s own prompt, after the click.', allowed: 'The first push proves the path.',
            blocked: 'How to undo it in this browser.', second: 'Each browser is its own device.', iphone: 'A Safari tab on iPhone has no Web Push.' },
        reader: { banner: 'Question 7: the banner\'s notifications line, or nothing.', menu: 'Question 6: in every team site\'s menu, or only in the team dialog.', arrived: 'A test and a team story, as the system shows them.', thanks: 'What a tap on the test opens.' },
        phone: { tab: '', editor: '', yours: '' }
    };

    var render_chrome = function () {
        var screens = proto_group('screen', _.map(SCREENS, function (s, i) { return [s[0], '<span class="NB-proto-num">' + (i + 1) + '</span>' + s[1]]; }), S.screen);
        var context = [];
        // prototype.js: the channels screen has the most states, so its Slack post choice comes first, where the bar
        // never cuts it off.
        if (S.screen == 'channels') context.push('<span class="NB-proto-label">Why in Focus</span>' + proto_group('post', [['full', 'Shown' + REC], ['nofocus', 'Not shown']], S.post));
        context.push('<span class="NB-proto-label">State</span>' + proto_group('state', STATES[S.screen], S.state));
        if (S.screen == 'editor') {
            context.push('<span class="NB-proto-label">Editor</span>' + proto_group('editor', [['rows', 'Rows' + REC], ['sentence', 'Sentence']], S.editor));
            context.push('<span class="NB-proto-label">Triggers</span>' + proto_group('triggers', [['two', 'Only Focus' + REC], ['three', 'Also Matches training']], S.triggers));
        }
        if (S.screen == 'reader' && S.state == 'menu') context.push('<span class="NB-proto-label">Team item</span>' + proto_group('menu', [['menu', 'In the menu' + REC], ['dialog', 'Team dialog only']], S.menu));
        if (S.screen == 'reader' && S.state != 'menu') context.push('<span class="NB-proto-label">Banner</span>' + proto_group('banner', [['line', 'Notifications line' + REC], ['none', 'Nothing']], S.banner));
        if (S.screen == 'tab' || S.screen == 'test') {
            context.push('<span class="NB-proto-label">Checkup</span>' + proto_group('grid', [['channels', 'By channel' + REC], ['folders', 'By folder']], S.grid));
            if (S.screen == 'tab') context.push(proto_group('away', [['0', 'noor active'], ['1', 'noor away 90 days']], S.away));
        }
        if (S.screen == 'yours') context.push('<span class="NB-proto-label">Layout</span>' + proto_group('yours', [['blocks', 'Blocks' + REC], ['table', 'Table']], S.yours));
        if (S.screen == 'browser') context.push('<span class="NB-proto-label">Browser</span>' + proto_group('browser', [['chrome', 'Chrome'], ['edge', 'Edge'], ['safari', 'Safari'], ['firefox', 'Firefox']], S.browser));
        if (S.screen == 'phone') context.push('<span class="NB-proto-label">Layouts</span><span class="NB-proto-note">From the other screens\' switches</span>');
        var viewers = _.map(D.VIEWERS, function (v) { return [v.id, v.label]; });
        return '<div class="NB-proto-row"><div class="NB-proto-name">Team notifications<span>Prototype</span></div>' + screens + '<div class="NB-proto-spacer"></div>' +
            proto_group('theme', [['light', 'Light'], ['sepia', 'Warm'], ['gray', 'Gray'], ['dark', 'Dark']], S.theme) + proto_group('as', viewers, S.as) + '</div>' +
            '<div class="NB-proto-row">' + context.join('') + '<span class="NB-proto-note">' + (NOTES[S.screen][S.state] || '') + '</span></div>';
    };

    // ==============
    // = Drawing    =
    // ==============

    var apply_theme = function () {
        var body = document.body.classList;
        body.toggle('NB-dark', S.theme == 'dark' || S.theme == 'gray');
        body.toggle('NB-gray', S.theme == 'gray');
        body.toggle('NB-sepia', S.theme == 'sepia');
        body.toggle('NB-notify-phone', S.frame == 'phone');
    };

    var reader_html = function () {
        return '<div class="NB-layout ui-layout-container" style="overflow: hidden;">' + N.render_left_pane('transit') + N.render_right_pane() + '</div>';
    };

    // prototype.js: the Folders tab list (reader_team.js make_folders_tab, reference/maya-team-folders.html) with a
    // Notifications column, each folder's rule at a glance, for the folders the viewer sees.
    var folders_list = function () {
        var rows = _.map(_.filter(D.FOLDERS, function (f) { return N.sees_folder(f.id); }), function (f) {
            var rule = N.rule_for(f.id);
            var inherited = !rule && f.parent && N.rule_for(f.parent);
            var r = rule || inherited;
            var notify_none = '<span class="NB-team-notify-folder-rule NB-team-notify-quiet">None</span>';
            var notify = r ? '<span class="NB-team-notify-folder-rule">' + N.icon(r.trigger == 'off' ? 'bell-slash' : 'bell') + '<span>' + (inherited ? 'Same as ' + N.esc(N.folder(f.parent).name) : N.TRIGGER_NAMES[r.trigger]) +
                (r.required && !inherited ? N.icon('lock') : '') + '</span></span>' : notify_none;
            return '<div role="button" tabindex="0" style="--nb-team-depth: ' + (f.parent ? 1 : 0) + '" class="NB-team-folder-row" data-action="open-editor" data-folder="' + f.id + '">' +
                '<div class="NB-team-folder-name"><span class="NB-team-folder-name-icon">' + N.icon('folder') + '</span><div class="NB-team-folder-name-text"><span dir="auto" class="NB-team-folder-name-title">' + N.esc(f.name) + '</span></div></div>' +
                '<div class="NB-team-folder-gets"><span class="NB-team-folder-gets-text NB-team-folder-gets-everyone">' + (f.gets == 'everyone' ? 'Everyone' : f.gets.length + ' teammates') + '</span></div>' +
                '<div class="NB-team-folder-assigned">' + (f.assigned.length ? N.faces(f.assigned) + '<span dir="auto" class="NB-team-folder-gets-text">' + N.esc(N.and_list(f.assigned)) + '</span>' : '<span class="NB-team-folder-gets-text">No one</span>') + '</div>' +
                '<div class="NB-team-folder-notify">' + notify + '</div>' +
                '<div class="NB-team-folder-sites">' + f.sites.length + ' sites</div><div aria-hidden="true" class="NB-team-folder-open">' + N.icon('caret') + '</div></div>';
        }).join('');
        return '<div class="NB-preference-group NB-team-folders-group NB-team-notify-folders"><div class="NB-preference-group-title">Team folders</div><div class="NB-preference-group-rows NB-team-folders">' +
            '<div class="NB-team-folders-head" aria-hidden="true"><div>Folder</div><div>Who gets it</div><div>Assigned</div><div>Notifications</div><div class="NB-team-folders-head-sites">Sites</div><div></div></div>' + rows + '</div></div>';
    };

    var dialog_html = function () {
        if (UI.closed) return '';
        var screen = S.screen == 'phone' ? { tab: 'tab', editor: 'editor', yours: 'yours' }[S.state] : S.screen;
        if (screen == 'editor') {
            if (!UI.folder) return N.team_dialog('folders', folders_list(), { key: 'folders' });
            return N.team_dialog('folders', N.render_folder_settings(N.folder(UI.folder), UI.site), { key: 'editor:' + UI.folder + ':' + UI.site });
        }
        if (screen == 'tab' || screen == 'test' || screen == 'channels' || (S.screen == 'reader' && S.state == 'thanks')) return N.team_dialog('notifications', N.render_notifications_tab(), { key: 'tab' });
        if (screen == 'yours') {
            if (S.state == 'popover') return N.render_popover(REF.popover);
            return N.render_notifications_dialog();
        }
        return '';
    };

    var overlay_html = function () {
        if (S.screen == 'reader' && S.state == 'menu') return N.render_site_menu();
        if (S.screen == 'reader' && S.state == 'arrived') return N.render_arrived();
        if (S.screen == 'browser' && S.state == 'prompt') {
            return '<div class="NB-outside-browser-prompt NB-team-appear" role="dialog"><div class="NB-outside-browser-prompt-arrow"></div><div class="NB-outside-browser-prompt-close">×</div>' +
                '<div class="NB-outside-browser-prompt-title">localhost:8586 wants to</div><div class="NB-outside-browser-prompt-row"><span class="NB-outside-browser-prompt-bell"></span>Show notifications</div>' +
                '<div class="NB-outside-browser-prompt-buttons"><button type="button" data-action="browser-block">Block</button><button type="button" class="NB-outside-primary" data-action="browser-allow">Allow</button></div></div>';
        }
        if (S.screen == 'browser' && S.state == 'allowed') {
            return '<div class="NB-outside-os-notification NB-team-appear"><img class="NB-outside-os-app" src="/media/img/favicon_32.png" alt=""><div class="NB-outside-os-body"><div class="NB-outside-os-top"><span>Chrome</span><span>now</span></div>' +
                '<div class="NB-outside-os-title">NewsBlur</div><div class="NB-outside-os-text">Notifications are on for this browser. Team stories will show up here, even when NewsBlur is closed.</div><div class="NB-outside-os-site">localhost:8586</div></div></div>';
        }
        return '';
    };

    // prototype.js: screen 8 and browser on iPhone: the page itself at phone width, framed, with notes beside it.
    var render_phone_stage = function () {
        var query = _.compact(_.map(DEFAULTS, function (value, key) {
            if (key == 'frame') return null;
            if (key == 'screen') return null;
            return S[key] != value ? key + '=' + encodeURIComponent(S[key]) : null;
        }));
        query.push('frame=phone');
        var notes = {
            tab: 'The Notifications tab is one strip of tabs that scrolls sideways. The checkup by channel keeps its three columns and stacks each teammate\'s rules under them.',
            editor: 'The editor\'s cards go two to a row and its rows stack, the way Preferences does on a phone. Courts\' rule, scrolled to its Notifications group.',
            yours: 'priya\'s own notifications on a City Hall site: the team block, the chips, "Also notify me" and the result line, full screen.',
            iphone: 'In a Safari tab on iPhone there is no Web Push, so the card points to the NewsBlur app instead.'
        };
        var hash = S.screen == 'browser' ? 'browser' : 'phone';
        return '<div class="NB-notify-phone-stage"><div class="NB-notify-phone-device"><iframe class="NB-notify-phone-frame" src="index.html?' + query.join('&') + '#' + hash + '" title="Phone layout"></iframe></div>' +
            '<div class="NB-notify-phone-notes"><div class="NB-notify-phone-notes-title">Phone, 390 by 780</div><p>' + notes[S.state] + '</p></div></div>';
    };

    // prototype.js: inside the phone frame, the reader's phone layout (body.NB-mobile, css/reader/mobile.css) with the
    // dialog full screen over it.
    var render_phone = function () {
        var body = document.body.classList;
        if (S.screen == 'browser') {
            // prototype.js: a Safari tab on iPhone draws the reader's feed list at the phone's width.
            body.add('NB-team-notify-iphone-tab');
            return '<div class="NB-team-notify-phone-feeds">' + N.render_left_pane('transit').replace('width: 282px', 'width: 100%').replace(/<div class="ui-layout-resizer[^>]*><\/div>$/, '') + '</div>';
        }
        body.add('NB-mobile', 'NB-narrow-content', 'NB-extra-narrow-content', 'NB-narrow', 'NB-mobile-screen-is-feeds');
        return '<div class="NB-team-notify-phone-feeds">' + N.render_left_pane('transit').replace('width: 282px', 'width: 100%') + '</div>' + dialog_html();
    };

    // prototype-reader.js draws the iPhone card through this, since it isn't a desktop browser card.
    var iphone_card = function () {
        return '<div class="NB-team-notify-card NB-team-appear" role="region" aria-label="Notifications on iPhone"><div class="NB-team-notify-card-icon">' + N.icon('phone') + '</div>' +
            '<div class="NB-team-notify-card-text"><b>On iPhone, notifications come from the NewsBlur app.</b> Your team\'s rules send to it once you sign in there.</div>' +
            '<div class="NB-team-notify-card-buttons">' + N.button('', 'Get the app', 'green', ' data-action="none"') + N.link('NB-team-notify-card-later', 'Not now', ' data-action="none"') + '</div></div>';
    };

    var render = function () {
        N.hide_tip();
        apply_theme();
        var frame = document.querySelector('.NB-proto-frame');
        if (S.frame == 'phone') {
            document.querySelector('.NB-proto-chrome').innerHTML = '';
            var html = render_phone();
            if (S.screen == 'browser') html = html.replace('<div class="NB-feeds-header-container NB-feeds-header-river-container NB-feeds-header-river-dashboard-container', iphone_card() + '<div class="NB-feeds-header-container NB-feeds-header-river-container NB-feeds-header-river-dashboard-container');
            frame.innerHTML = html;
            after_render();
            return;
        }
        document.querySelector('.NB-proto-chrome').innerHTML = render_chrome();
        if (S.screen == 'phone' || (S.screen == 'browser' && S.state == 'iphone')) {
            frame.innerHTML = render_phone_stage();
            write_url();
            return;
        }
        frame.innerHTML = reader_html() + overlay_html() + dialog_html();
        after_render();
        write_url();
    };

    // prototype.js: reader_team.js resize_modal and the earlier prototypes' place_modal: the dialog centered in the
    // frame, its open tab scrolling under the tabs.
    var place_modal = function () {
        var container = document.getElementById('simplemodal-container');
        if (!container || S.frame == 'phone') return;
        var frame = document.querySelector('.NB-proto-frame');
        var small = container.classList.contains('NB-proto-small');
        var tab = container.querySelector('.NB-tab.NB-active');
        var width = Math.min(small ? 600 : 960, frame.clientWidth - 48);
        var height = Math.min(small ? 720 : 720, frame.clientHeight - 48);
        container.style.width = width + 'px';
        container.style.height = height + 'px';
        container.style.left = Math.round((frame.clientWidth - width - 16) / 2) + 'px';
        container.style.top = Math.round((frame.clientHeight - height - 16) / 2) + 'px';
        if (!tab) return;
        var top = tab.getBoundingClientRect().top - container.getBoundingClientRect().top;
        tab.style.height = (height - top - 4) + 'px';
        tab.style.overflowY = 'auto';
    };

    var after_render = function () {
        place_modal();
        // prototype.js: on a phone the tab strip scrolls sideways and brings the open tab into view, as
        // common/settings_dialog.js show_active_tab does.
        var strip = document.querySelector('#simplemodal-container .NB-modal-tabs');
        var active = strip && strip.querySelector('.NB-modal-tab.NB-active');
        if (S.frame == 'phone' && strip && active && strip.scrollWidth > strip.clientWidth) {
            strip.scrollLeft = active.offsetLeft - strip.clientWidth + active.offsetWidth + 24;
            strip.classList.add('NB-more-start');
        }
        var tab = document.querySelector('#simplemodal-container .NB-tab.NB-active');
        if (tab) {
            var key = document.getElementById('simplemodal-container').getAttribute('data-scroll-key');
            if (UI.scroll_to) {
                var anchor = tab.querySelector('[data-anchor="' + UI.scroll_to + '"]');
                var offset = { panel: 140, remove: 420 }[UI.scroll_to] || (tab.querySelector('.NB-team-crumbs') ? 52 : 8);
                // prototype.js: on a phone the dialog is full screen and scrolls as a whole (css/reader/mobile.css).
                if (anchor && S.frame == 'phone') anchor.scrollIntoView({ block: 'start' });
                else if (anchor) tab.scrollTop = anchor.offsetTop - offset;
                UI.scroll_to = null;
                UI.scrolls = UI.scrolls || {};
                UI.scrolls[key] = tab.scrollTop;
            } else if (UI.scrolls && UI.scrolls[key] !== undefined) {
                tab.scrollTop = UI.scrolls[key];
            }
            tab.addEventListener('scroll', function () { UI.scrolls = UI.scrolls || {}; UI.scrolls[key] = tab.scrollTop; });
        }
        place_menu();
        place_popover();
    };

    // prototype.js: the feed options popover hangs under the feed bar's options button, as the reader places it.
    var place_popover = function () {
        var popover = document.querySelector('.NB-team-notify-popover-wrap .NB-popover');
        var anchor = document.querySelector('.NB-feedbar-options');
        if (!popover || !anchor) return;
        var frame = document.querySelector('.NB-proto-frame').getBoundingClientRect();
        var rect = anchor.getBoundingClientRect();
        popover.style.inset = 'auto';
        popover.style.left = Math.round(rect.right - frame.left - popover.offsetWidth + 28) + 'px';
        popover.style.top = Math.round(rect.bottom - frame.top + 6) + 'px';
        var content = popover.querySelector('.popover-content');
        if (content) content.style.maxHeight = (frame.height - (rect.bottom - frame.top) - 24) + 'px';
        var section = popover.querySelector('.NB-feedbar-options-notifications');
        if (section && content) content.scrollTop = section.offsetTop - 80;
    };

    var place_menu = function () {
        var menu = document.querySelector('.NB-team-notify-menu');
        var row = document.querySelector('[data-anchor="site"]');
        if (!menu || !row) return;
        var rect = row.getBoundingClientRect();
        var frame = document.querySelector('.NB-proto-frame').getBoundingClientRect();
        menu.style.left = (rect.right - 30 - frame.left) + 'px';
        menu.style.top = (rect.top - frame.top - 8) + 'px';
    };

    var saved = function () {
        UI.status = 'Saved';
        clearTimeout(UI.status_timer);
        UI.status_timer = setTimeout(function () {
            UI.status = null;
            var pill = document.querySelector('.NB-preferences-status');
            if (pill) pill.classList.remove('NB-visible');
        }, 2400);
    };

    // prototype.js: the test's answers arriving, one tick at a time, as pubsub would bring them (design 5.5).
    var run_test = function (from) {
        clearInterval(UI.test_timer);
        UI.test_elapsed = from || 0;
        UI.test = 'results';
        UI.test_timer = setInterval(function () {
            UI.test_elapsed += 0.5;
            if (UI.test_elapsed >= 10) {
                clearInterval(UI.test_timer);
                UI.test = 'done';
                UI.test_sent = true;
            }
            render_keep_scroll();
        }, 500);
    };

    var render_keep_scroll = function () {
        // prototype.js: a change that opens something lower down (an add channel panel) asks to be brought into view.
        if (UI.scroll_to) { render(); return; }
        var tab = document.querySelector('#simplemodal-container .NB-tab.NB-active');
        var scroll = tab ? tab.scrollTop : 0;
        render();
        tab = document.querySelector('#simplemodal-container .NB-tab.NB-active');
        if (tab) tab.scrollTop = scroll;
    };

    var go = function (screen, state, extra) {
        S.screen = screen;
        S.state = state || STATES[screen][0][0];
        _.extend(S, extra || {});
        apply_state();
        render();
    };

    // ==============
    // = Events     =
    // ==============

    var sync_rule = function () {
        var rule = UI.editing;
        if (!rule) return;
        for (var i = 0; i < UI.rules.length; i++) {
            if (UI.rules[i].id == rule.id) UI.rules[i] = rule;
        }
        rule.changed_by = N.viewer_id() == rule.set_by || rule.set_by == 'you' ? rule.changed_by : N.viewer_id();
        if (rule.changed_by == N.viewer_id()) { rule.changed_when = 'just now'; rule.changed_what = null; }
        saved();
    };

    // prototype.js: making a rule required records who did and when; making it optional records who did and keeps who
    // had made it required (design 1.4 required_by and required_date, 5.2).
    var set_required = function (required) {
        var rule = UI.editing;
        if (!rule || rule.required == required) return;
        if (required) {
            rule.required_by = N.viewer_id(); rule.required_when = 'just now'; rule.optional_by = null;
        } else {
            rule.had_required_by = rule.required_by || rule.set_by; rule.had_required_when = rule.required_when || rule.set_when;
            rule.optional_by = N.viewer_id(); rule.required_by = null;
        }
        rule.required = required;
        sync_rule();
        // prototype.js: the provenance says this change in its own words, so it isn't also the "Changed by" line.
        rule.changed_by = null;
    };

    var set_trigger = function (value) {
        var f = N.folder(UI.folder);
        var place = UI.site ? 'site:' + UI.site : UI.folder;
        if (value == 'same' || (value == 'off' && !UI.site && !f.parent)) {
            UI.rules = _.reject(UI.rules, function (r) { return r.place == place; });
            UI.editing = null;
        } else if (!UI.editing) {
            UI.editing = { id: 'r-new-' + place, place: place, in_folder: UI.site ? UI.folder : null, trigger: value, audience: 'everyone', chosen: [], phone: true, browser: true, email: false,
                required: false, frequency: '', posts: [], set_by: 'you', set_when: 'today', changed_by: null };
            UI.rules.push(UI.editing);
        } else {
            UI.editing.trigger = value;
        }
        sync_rule();
        render_keep_scroll();
    };

    var actions = {
        'close-modal': function () { UI.closed = true; render(); },
        'tab': function (el) {
            var tab = el.getAttribute('data-tab');
            if (tab == 'notifications') go('tab');
            else if (tab == 'folders') go('editor', 'folders');
        },
        'open-editor': function (el) {
            var folder = el.getAttribute('data-folder');
            var site = el.getAttribute('data-site');
            var from_tab = !!el.closest('.NB-tab-notifications');
            S.screen = 'editor';
            S.state = site ? 'site' : folder == 'courts' ? 'edit' : folder == 'transit' ? 'transit' : folder == 'labor' ? 'inner' : 'none';
            apply_state();
            UI.folder = folder || 'transit';
            UI.site = site || null;
            UI.editing = site ? N.rule_for('site:' + site) : N.rule_for(UI.folder);
            UI.from_tab = from_tab;
            UI.scroll_to = site ? null : 'notifications';
            render();
        },
        'open-site-rule': function (el) {
            var site = el.getAttribute('data-site') || 'metro';
            var folder = _.find(D.FOLDERS, function (f) { return _.contains(f.sites, site); });
            S.screen = 'editor'; S.state = 'site';
            apply_state();
            UI.folder = folder.id; UI.site = site; UI.editing = N.rule_for('site:' + site);
            UI.scroll_to = null;
            render();
        },
        'crumb-folders': function () { go('editor', 'folders'); },
        'crumb-folder': function () { var folder = UI.folder; actions['open-editor']({ getAttribute: function (k) { return k == 'data-folder' ? folder : null; }, closest: function () { return null; } }); },
        'back-notifications': function () { go('tab'); },
        'open-checkup': function () { go('tab'); },
        'open-activity': function () { },
        'scroll-channels': function () { UI.scroll_to = 'channels'; after_render(); },
        'grid': function (el) { S.grid = el.getAttribute('data-grid'); UI.cell = null; render_keep_scroll(); },
        'open-cell': function (el) { var cell = el.getAttribute('data-cell'); UI.cell = UI.cell == cell ? null : cell; render_keep_scroll(); },
        'close-cell': function () { UI.cell = null; render_keep_scroll(); },
        'remove-rule': function () { UI.confirm = 'remove-rule'; render_keep_scroll(); },
        'remove-rule-yes': function () {
            var place = UI.editing.place;
            UI.rules = _.reject(UI.rules, function (r) { return r.place == place; });
            UI.editing = null; UI.confirm = null; saved(); render_keep_scroll();
        },
        'confirm-cancel': function () { UI.confirm = null; if (UI.test == 'confirm') UI.test = 'compose'; render_keep_scroll(); },
        'add-rule': function () { UI.adding_rule = true; render_keep_scroll(); },
        'add-rule-cancel': function () { UI.adding_rule = false; render_keep_scroll(); },
        'add-rule-go': function () {
            var folder = document.getElementById('NB-notify-add-rule').value;
            actions['open-editor']({ getAttribute: function (k) { return k == 'data-folder' ? folder : null; }, closest: function () { return true; } });
        },
        'go-add-channel': function () { go('channels', 'add'); },
        // prototype.js: sending a test.
        'test-open': function () { UI.test = 'compose'; UI.test_to = 'me'; UI.test_people = []; render_keep_scroll(); },
        'test-one': function (el) { S.screen = 'test'; S.state = 'choose'; apply_state(); UI.test_people = [el.getAttribute('data-person')]; render(); },
        'test-to': function (el) { UI.test_to = el.getAttribute('data-to'); if (UI.test != 'compose') UI.test = 'compose'; render_keep_scroll(); },
        'test-send': function () {
            if (UI.test_to == 'everyone') { UI.test = 'confirm'; render_keep_scroll(); return; }
            UI.test = 'sending'; render_keep_scroll(); setTimeout(function () { run_test(0); }, 700);
        },
        'test-send-everyone': function () { UI.test = 'sending'; render_keep_scroll(); setTimeout(function () { run_test(0); }, 700); },
        'test-cancel': function () { clearInterval(UI.test_timer); UI.test = null; render_keep_scroll(); },
        'test-see': function () { UI.test = 'done'; UI.test_to = 'everyone'; render_keep_scroll(); },
        // prototype.js: channels.
        'channel-add': function () { UI.channel_flow = 'add'; UI.scroll_to = 'panel'; render_keep_scroll(); },
        'channel-kind': function (el) { UI.channel_flow = { slack: 'slack', webhook: 'webhook' }[el.getAttribute('data-kind')]; UI.scroll_to = 'panel'; render_keep_scroll(); },
        'channel-cancel': function () { UI.channel_flow = null; UI.rolled = null; render_keep_scroll(); },
        'channel-preview': function () { UI.channel_flow = 'post'; UI.scroll_to = 'panel'; render_keep_scroll(); },
        'slack-go': function () { UI.channel_flow = 'waiting'; render_keep_scroll(); setTimeout(function () { UI.channel_flow = 'pick'; UI.scroll_to = 'panel'; saved(); render_keep_scroll(); }, 1400); },
        'slack-pick': function (el) {
            UI.picked = el.getAttribute('data-name');
            UI.channel_flow = 'folders';
            render_keep_scroll();
        },
        'slack-refresh': function () { UI.refreshed = true; render_keep_scroll(); },
        'slack-add-channel': function () { UI.channel_flow = 'pick'; UI.scroll_to = 'panel'; render_keep_scroll(); },
        'slack-disconnect': function () { UI.confirm = 'disconnect'; render_keep_scroll(); },
        'slack-disconnect-yes': function () {
            N.remove_channels(_.pluck(_.filter(UI.channels, function (c) { return c.kind == 'slack'; }), 'id'));
            UI.workspace_gone = true; UI.confirm = null; UI.scroll_to = 'channels'; saved(); render_keep_scroll();
        },
        'channel-rename': function (el) { UI.renaming = el.getAttribute('data-channel'); render_keep_scroll(); var input = document.querySelector('.NB-team-notify-rename-input'); if (input) { input.focus(); input.select(); } },
        'channel-rename-save': function (el) {
            var input = document.querySelector('.NB-team-notify-rename-input');
            var c = N.channel(el.getAttribute('data-channel'));
            if (input && input.value.trim()) c.name = input.value.trim();
            UI.renaming = null; UI.light_channel = c.id; saved(); render_keep_scroll();
        },
        'channel-rename-cancel': function () { UI.renaming = null; render_keep_scroll(); },
        'channel-reconnect': function (el) {
            var c = N.channel(el.getAttribute('data-channel'));
            UI.channel_flow = { slack: 'pick', webhook: 'webhook' }[c.kind]; UI.scroll_to = 'panel'; render_keep_scroll();
        },
        'channel-roll': function (el) { UI.rolled = N.channel(el.getAttribute('data-channel')).name; UI.channel_flow = 'secret'; UI.scroll_to = 'panel'; render_keep_scroll(); },
        'limits-defaults': function () { UI.limits = {}; UI.limit_error = {}; UI.limits_by = N.viewer_id(); UI.limits_when = 'just now'; saved(); render_keep_scroll(); },
        'slack-done': function () { go('channels', 'connected'); },
        'webhook-create': function () { UI.rolled = null; UI.channel_flow = S.state == 'refused' ? 'refused' : 'secret'; render_keep_scroll(); },
        'channel-remove': function (el) { UI.confirm = 'remove-channel:' + el.getAttribute('data-channel'); render_keep_scroll(); },
        'channel-remove-yes': function () {
            N.remove_channels([UI.confirm.split(':')[1]]);
            UI.confirm = null; saved(); render_keep_scroll();
        },
        'channel-retry': function () { },
        'channel-test': function (el) { UI.light_channel = el.getAttribute('data-channel'); saved(); render_keep_scroll(); },
        // prototype.js: "Set by your team".
        'yours-rule': function (el) {
            var rule = el.closest('[data-rule]') ? el.closest('[data-rule]').getAttribute('data-rule') : 'r-cityhall';
            var key = N.viewer_id() + ':' + (rule || 'r-cityhall');
            var choice = UI.choices[key] || {};
            choice.off = !choice.off;
            if (!choice.off) { choice.phone = false; choice.browser = false; choice.email = false; }
            UI.choices[key] = choice;
            saved(); render_keep_scroll();
        },
        'yours-rule-any': function () { actions['yours-rule']({ closest: function () { return null; } }); },
        'yours-channel': function (el) {
            var rule = N.rule(el.getAttribute('data-rule'));
            if (rule.required) return;
            var key = N.viewer_id() + ':' + rule.id;
            var choice = UI.choices[key] || {};
            var c = el.getAttribute('data-channel');
            choice[c] = !choice[c];
            if (choice.off) { choice.off = false; _.each(['phone', 'browser', 'email'], function (k) { choice[k] = k != c ? false : false; }); }
            // prototype.js: dropping the last channel turns the rule off (design 4.2).
            if (_.all(N.channels_of(rule), function (k) { return choice[k]; })) { choice.off = true; choice.phone = false; choice.browser = false; choice.email = false; }
            UI.choices[key] = choice;
            saved(); render_keep_scroll();
        },
        'own-toggle': function (el) {
            var kind = el.getAttribute('data-kind');
            if (kind == 'ios') { UI.own.ios = !UI.own.ios; UI.own.android = UI.own.ios; } else UI.own[kind] = !UI.own[kind];
            saved(); render_keep_scroll();
        },
        // prototype.js: the person's own "How often" (views/feed_notification_view.js choose_frequency).
        'own-frequency': function (el) { UI.own.frequency = el.getAttribute('data-frequency'); saved(); render_keep_scroll(); },
        // prototype.js: "Send yourself a test" from the own checkup row in the notifications dialog.
        'test-self': function () { go('test', 'compose'); },
        // prototype.js: the browser card.
        'browser-on': function () { go('browser', 'prompt'); },
        'browser-allow': function () { go('browser', 'allowed'); },
        'browser-block': function () { go('browser', 'blocked'); },
        'browser-later': function () { UI.card_gone = true; var card = document.querySelector('.NB-team-notify-card'); if (card) card.remove(); },
        'browser-check': function () { },
        'open-thanks': function () { go('reader', 'thanks'); },
        // prototype.js: rule editor controls, which save as they change (the dialog has no Save button).
        'toggle-channel': function (el) {
            if (!UI.editing) return;
            var c = el.getAttribute('data-channel');
            UI.editing[c] = !UI.editing[c];
            sync_rule(); render_keep_scroll();
        },
        'toggle-chosen': function (el) {
            var id = el.getAttribute('data-person');
            UI.editing.chosen = _.contains(UI.editing.chosen, id) ? _.without(UI.editing.chosen, id) : UI.editing.chosen.concat([id]);
            sync_rule(); render_keep_scroll();
        },
        'toggle-post': function (el) {
            var id = el.getAttribute('data-channel');
            UI.editing.posts = _.contains(UI.editing.posts, id) ? _.without(UI.editing.posts, id) : UI.editing.posts.concat([id]);
            sync_rule(); render_keep_scroll();
        },
        'none': function () { }
    };

    document.addEventListener('click', function (e) {
        var proto = e.target.closest('[data-proto]');
        if (proto) {
            var key = proto.getAttribute('data-proto');
            var value = proto.getAttribute('data-value');
            if (key == 'screen') { S.screen = value; S.state = STATES[value][0][0]; }
            else S[key] = value;
            if (key == 'as' && value == 'casey' && _.contains(TEAM_SCREENS.concat(['reader']), S.screen)) { S.screen = 'yours'; S.state = 'optional'; }
            if (key == 'screen' || key == 'state' || key == 'as' || key == 'away') apply_state();
            if (key == 'state' && S.screen == 'test' && value == 'results') { render(); run_test(3.2); return; }
            render();
            return;
        }
        // prototype.js: the dialog's field cards (settings_dialog.js make_field_cards).
        var card = e.target.closest('.NB-pref-field-card');
        if (card && card.closest('.NB-team-notify-group')) {
            if (card.hasAttribute('data-trigger')) return set_trigger(card.getAttribute('data-trigger'));
            if (card.hasAttribute('data-audience')) { UI.editing.audience = card.getAttribute('data-audience'); sync_rule(); return render_keep_scroll(); }
            if (card.hasAttribute('data-required')) { set_required(card.getAttribute('data-required') == 'required'); return render_keep_scroll(); }
        }
        var target = e.target.closest('[data-action]');
        if (!target) {
            if (UI.cell && !e.target.closest('.NB-team-notify-popover')) { UI.cell = null; render_keep_scroll(); }
            return;
        }
        var action = target.getAttribute('data-action');
        if (target.tagName == 'INPUT' && target.type == 'checkbox') {
            if (actions[action]) actions[action](target);
            return;
        }
        if (target.tagName == 'SELECT') return;
        if (actions[action]) {
            e.preventDefault();
            actions[action](target);
        }
    });

    document.addEventListener('change', function (e) {
        if (e.target.classList.contains('NB-team-notify-limit-input')) {
            var key = e.target.getAttribute('data-limit');
            var limit = _.find(D.LIMITS, function (l) { return l.key == key; });
            var raw = e.target.value.trim();
            var value = parseInt(raw, 10);
            if (raw === '') {
                delete UI.limits[key];
            } else if (_.isNaN(value) || value < limit.min || value > limit.max || String(value) != raw) {
                UI.limit_error[key] = 'Choose a number from ' + limit.min + ' to ' + limit.max + '.';
                render_keep_scroll();
                return;
            } else if (value == limit.def) {
                delete UI.limits[key];
            } else {
                UI.limits[key] = value;
            }
            UI.limit_error[key] = null;
            UI.limits_by = N.viewer_id(); UI.limits_when = 'just now';
            saved(); render_keep_scroll();
            return;
        }
        var action = e.target.getAttribute('data-action');
        if (!UI.editing && action != 'trigger-select') return;
        if (action == 'frequency' || action == 'frequency-select') { UI.editing.frequency = e.target.value; sync_rule(); render_keep_scroll(); }
        if (action == 'audience-select') { UI.editing.audience = e.target.value; sync_rule(); render_keep_scroll(); }
        if (action == 'required-select') { set_required(e.target.value == 'required'); render_keep_scroll(); }
        if (action == 'trigger-select') set_trigger(e.target.value);
    });

    document.addEventListener('mouseover', function (e) {
        var target = e.target.closest('[data-tip]');
        if (target) N.show_tip(target); else N.hide_tip();
    });

    // prototype.js: Esc steps back one level (reader_team.js): a confirm or a popover, then a flow, then from a site's
    // rule to its folder, then from folder settings to where they came from, then the dialog closes.
    document.addEventListener('keydown', function (e) {
        if (e.keyCode == 13 && e.target.classList && e.target.classList.contains('NB-team-notify-rename-input')) {
            var save = document.querySelector('[data-action="channel-rename-save"]');
            if (save) save.click();
            return;
        }
        if (e.keyCode != 27) {
            if ((e.keyCode == 13 || e.keyCode == 32) && e.target.classList && e.target.classList.contains('NB-pref-field-card')) { e.preventDefault(); e.target.click(); }
            return;
        }
        if (UI.renaming) { UI.renaming = null; render_keep_scroll(); return; }
        if (UI.confirm) { UI.confirm = null; render_keep_scroll(); return; }
        if (UI.cell) { UI.cell = null; render_keep_scroll(); return; }
        if (UI.channel_flow) { UI.channel_flow = null; render_keep_scroll(); return; }
        if (UI.test) { actions['test-cancel'](); return; }
        if (S.screen == 'editor' && UI.site) { actions['crumb-folder'](); return; }
        if (S.screen == 'editor' && UI.folder) { if (UI.from_tab) go('tab'); else go('editor', 'folders'); return; }
        if (!UI.closed) { UI.closed = true; render(); }
    });

    window.addEventListener('hashchange', function () { read_url(); apply_state(); render(); });
    window.addEventListener('resize', function () { if (!S.frame) place_modal(); });

    read_url();
    fetch('reference/priya-popover-feed.html').then(function (r) { return r.text(); }).then(function (text) {
        REF.popover = text;
        apply_state();
        render();
        if (S.screen == 'test' && S.state == 'results' && !S.frame && !window.NB_NOTIFY_STILL) run_test(3.2);
        document.body.classList.add('NB-notify-ready');
    });

    // prototype.js: lets the screenshot script stop the live test at a moment, or set UI between captures.
    window.NB_NOTIFY_PROTO = {
        state: function () { return { S: S, test: UI.test, elapsed: UI.test_elapsed }; },
        freeze: function (elapsed) { clearInterval(UI.test_timer); UI.test = 'results'; UI.test_elapsed = elapsed; render_keep_scroll(); },
        set: function (values) { _.extend(UI, values); render_keep_scroll(); }
    };

})(window.NBN);
