// prototype.js: a clickable prototype of "Sort by relevance" (media/prototypes/relevance). It draws the reader's
// own markup, copied from the running reader into reference/, so css/reader/*.css styles it, and prototype.css
// adds what is new. Pieces the reader builds with a lot of markup (the feed options popover, the story menu,
// the sideoptions and the premium upgrade dialog) are read from reference/ at load and changed in place.
// Nothing here talks to a server or persists.
//
// State lives in the URL: the screen in the hash (#sort, #list, #headers, #moreless, #why, #learned, #team,
// #river, #empty, #phone) and everything else in the query (?theme=dark&as=priya&look=chevron&design=toolbar
// &layout=list&bottom=closed&state=moved&tier=-1&tab=votes&scope=team&mark=none&move=still&focus=1).

(function () {

    var D = window.NB_RELEVANCE_DATA;
    var REF = {};

    // ==========
    // = State  =
    // ==========

    var SCREENS = [
        { id: 'sort', title: 'Sort' },
        { id: 'list', title: 'Order' },
        { id: 'headers', title: 'Headers' },
        { id: 'moreless', title: 'More, Less' },
        { id: 'why', title: 'Why' },
        { id: 'learned', title: 'Learned' },
        { id: 'team', title: 'Team' },
        { id: 'river', title: 'All sites' },
        { id: 'empty', title: 'First run' },
        { id: 'phone', title: 'Phone' }
    ];
    // prototype.js: each screen's states, in the order the second bar shows them. The first is the default.
    var STATES = {
        sort: ['newest', 'relevance', 'plan', 'plan-chosen', 'plan-upgrade'],
        list: ['top', 'scrolled', 'end'],
        headers: ['list', 'compare'],
        moreless: ['hover', 'focus', 'pressed', 'moved', 'switch', 'cleared', 'rescue', 'failed', 'story', 'menu'],
        why: ['popover'],
        learned: ['interests', 'add', 'added', 'reset', 'cap'],
        team: ['list', 'sort', 'why', 'learned'],
        river: ['list', 'why'],
        empty: ['first', 'nothing', 'ranking', 'ranked', 'done'],
        phone: ['list', 'sheet', 'sort', 'story', 'moved']
    };
    var DEFAULTS = {
        screen: 'list', theme: 'light', as: 'maya', look: 'signal', design: 'arrows', layout: 'split',
        bottom: 'open', state: '', tier: '2', tab: 'interests', scope: 'yours', mark: 'team', move: 'animate',
        focus: '0', frame: '', fail: '0'
    };
    var S = _.clone(DEFAULTS);
    // prototype.js: what the page remembers between redraws but does not put in the URL.
    var UI = {};
    var STORY = {};

    var reset_ui = function () {
        UI = {
            collapsed: {},       // folder key -> { tier value: true }
            toast: null,         // { kind, text, action, story, prev }
            menu: null,          // story id whose row menu is open
            why: null,           // story id whose Why popover is open
            popover: false,      // the feed options popover
            upsell: false,       // the inline Premium Pro offer under the order control
            upgrade: false,      // the premium upgrade dialog
            learned: false,      // the learned dialog
            learned_tab: null,
            learned_scope: null,
            learned_state: '',
            back: null,          // where Esc goes from the learned dialog
            dismissed_card: false,
            hover: null, focus: null, pressing: null,
            interests: JSON.parse(JSON.stringify(D.INTERESTS)),
            votes: JSON.parse(JSON.stringify(D.VOTES)),
            added: null,
            removed: {},
            taught_removed: {},
            status: null,
            phone_sheet: null
        };
    };

    var reset_store = function () {
        STORY = {};
        _.each([D.LOCAL, D.CITYHALL, D.RIVER_EXTRA], function (list) {
            _.each(list, function (story) { STORY[story.id] = JSON.parse(JSON.stringify(story)); });
        });
    };

    var read_url = function () {
        S = _.clone(DEFAULTS);
        var hash = window.location.hash.replace('#', '');
        if (_.find(SCREENS, function (screen) { return screen.id == hash; })) S.screen = hash;
        _.each(window.location.search.replace('?', '').split('&'), function (pair) {
            var parts = pair.split('=');
            if (parts[0] && _.has(DEFAULTS, parts[0])) S[parts[0]] = decodeURIComponent(parts[1] || '');
        });
        if (!D.VIEWERS[S.as]) S.as = 'maya';
        // prototype.js: a team folder needs a teammate, and only the sort control is drawn for an account without
        // the plan.
        if (S.screen == 'team' && !D.VIEWERS[S.as].team) S.as = 'maya';
        if (S.as == 'ellis' && S.screen != 'sort') S.screen = 'sort';
        if (!_.contains(STATES[S.screen], S.state)) S.state = default_state();
        if (!_.contains(['2', '1', '0', '-1', '-2'], S.tier)) S.tier = '2';
    };

    var default_state = function () {
        if (S.screen == 'sort' && S.as == 'ellis') return 'plan';
        return STATES[S.screen][0];
    };

    var write_url = function () {
        if (S.frame) return;
        var query = _.compact(_.map(DEFAULTS, function (value, key) {
            if (key == 'screen' || key == 'frame') return null;
            if (key == 'state' && S.state == default_state()) return null;
            if (S[key] == value) return null;
            return key + '=' + encodeURIComponent(S[key]);
        })).join('&');
        window.history.replaceState(null, '', window.location.pathname + (query ? '?' + query : '') + '#' + S.screen);
    };

    var viewer = function () { return D.VIEWERS[S.as]; };
    // prototype.js: the intelligence slider at Focus (screen 2's Slider switch).
    var focus_on = function () { return S.focus == '1' && S.screen == 'list'; };
    var on_team = function () { return viewer().team; };

    // ============
    // = Helpers  =
    // ============

    var esc = function (text) {
        return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    };

    var icon = function (name, extra) {
        return '<span class="NB-relevance-icon NB-relevance-icon-' + name + (extra ? ' ' + extra : '') + '" aria-hidden="true"></span>';
    };
    var team_icon = function (name) {
        return '<span class="NB-team-icon NB-team-icon-' + name + '" aria-hidden="true"></span>';
    };

    var favicon = function (site_id) {
        var site = D.SITES[site_id];
        var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" rx="7" fill="' + site.color + '"/>' +
            '<text x="16" y="22.5" font-family="Helvetica, Arial, sans-serif" font-size="19" font-weight="700" fill="#fff" text-anchor="middle">' + site.letter + '</text></svg>';
        return 'data:image/svg+xml,' + encodeURIComponent(svg);
    };

    var shade = function (hex, amount) {
        var n = parseInt(hex.slice(1), 16);
        var mix = function (c) { return Math.round(amount > 0 ? c + (255 - c) * amount : c * (1 + amount)); };
        return 'rgb(' + mix(n >> 16) + ', ' + mix((n >> 8) & 255) + ', ' + mix(n & 255) + ')';
    };

    var display_name = function (id) { return id == viewer().id ? 'you' : id; };
    var Display_name = function (id) { return id == viewer().id ? 'You' : id; };

    var tier_info = function (value) { return _.find(D.TIERS, function (t) { return t.value == value; }); };

    var plural = function (count, one, many) { return count + ' ' + (count == 1 ? one : many); };

    // prototype.js: at Focus the feed list shows green counts only (positive), as the reader does.
    var count_html = function (count, positive) {
        positive = positive || 0;
        return '<div class="feed_counts_floater"><div class=" ' + (positive ? 'unread_positive ' : '') + (count ? 'unread_neutral' : '') + '">' +
            '<span class="unread_count unread_count_positive ' + (positive ? 'unread_count_full' : 'unread_count_empty') + '">' + positive + '</span>' +
            '<span class="unread_count unread_count_neutral ' + (count ? 'unread_count_full' : 'unread_count_empty') + '">' + count + '</span>' +
            '<span class="unread_count unread_count_negative unread_count_empty">0</span></div></div>';
    };
    var FOCUS_COUNTS = { herald: 1, local: 1, cityhall: 1, courts: 3, port: 2, schools: 1, reading: 2 };
    var focus_count = function (id) { return focus_on() ? (FOCUS_COUNTS[id] || 0) : 0; };

    var parse_html = function (html) {
        var template = document.createElement('template');
        template.innerHTML = html.trim();
        return template.content.firstElementChild;
    };

    // ============================
    // = The folder being ranked  =
    // ============================

    // prototype.js: which list a screen shows. Local news is the viewer's own folder, City Hall the team's.
    var list_context = function () {
        if (S.screen == 'team') return { key: 'cityhall', title: 'City Hall', ids: _.pluck(D.CITYHALL, 'id'), team: true };
        if (S.screen == 'river') {
            // prototype.js: someone without a team has no team sites, so their river is their own sites only.
            var refs = _.filter(D.RIVER, function (r) { return on_team() || !r.team; });
            return { key: 'river', title: 'All Site Stories', ids: _.pluck(refs, 'ref'), river: true };
        }
        return { key: 'local', title: 'Local news', ids: _.pluck(D.LOCAL, 'id') };
    };

    var is_team_story = function (story) {
        return !!(story.team || _.find(D.CITYHALL, function (s) { return s.id == story.id; }));
    };

    // prototype.js: "a reader with nothing learned yet" sees every story in Neutral and no training.
    var nothing_learned = function () { return S.screen == 'empty' && S.state == 'nothing'; };
    var shown_tier = function (story) { return nothing_learned() ? 0 : story.tier; };
    var shown_training = function (story) { return nothing_learned() ? null : story.trained; };
    var shown_vote = function (story) { return nothing_learned() ? 0 : (story.vote || 0); };

    var tier_groups = function (ctx) {
        var stories = _.map(ctx.ids, function (id) { return STORY[id]; });
        return _.compact(_.map(D.TIERS, function (tier) {
            var in_tier = _.sortBy(_.filter(stories, function (s) { return shown_tier(s) == tier.value; }), function (s) { return -s.ts; });
            if (!in_tier.length) return null;
            var unread = _.filter(in_tier, function (s) { return !story_is_read(s); });
            var hidden = tier.value == -2 ? _.filter(unread, function (s) { var t = shown_training(s); return t && t.score < 0; }).length : 0;
            return { tier: tier, stories: in_tier, unread: unread.length, hidden: hidden };
        }));
    };

    var story_is_read = function (story) {
        return !!(story.read || (story.read_by && S.screen == 'team'));
    };

    var collapsed = function (key) {
        if (!UI.collapsed[key]) {
            UI.collapsed[key] = {};
            if (S.bottom == 'closed') UI.collapsed[key]['-2'] = true;
        }
        return UI.collapsed[key];
    };

    // ===============
    // = Feed list   =
    // ===============

    var render_feed = function (site_id, count, options) {
        options = options || {};
        var site = D.SITES[site_id];
        return '<li class="feed ' + (count ? 'unread_neutral' : '') + (options.selected ? ' NB-selected selected' : '') + '">' +
            '<div class="feed_counts">' + count_html(count, focus_count(site_id)) + '</div>' +
            '<img src="' + favicon(site_id) + '" class="feed_favicon">' +
            '<span class="feed_title" dir="auto">' + esc(site.title) + '</span>' +
            '<div class="NB-feed-exception-icon"></div><div class="NB-feed-unfetched-icon"></div>' +
            '<div class="NB-feedlist-manage-icon" role="button"></div><div class="NB-feed-highlight"></div></li>';
    };

    var TEAM_FOLDERS = [
        { id: 'cityhall', name: 'City Hall', icon: 'bank', unread: 9, sites: [['council', 3], ['mayor', 3], ['ledger', 2], ['budget', 1]] },
        { id: 'courts', name: 'Courts', icon: 'folder', unread: 41, collapsed: true },
        { id: 'port', name: 'Port and Shipping', icon: 'folder', unread: 17, collapsed: true },
        { id: 'transit', name: 'Transit', icon: 'folder', unread: 38, collapsed: true },
        { id: 'schools', name: 'Schools', icon: 'folder', unread: 14, collapsed: true }
    ];

    var render_team_folder = function (f, selected_key) {
        var selected = selected_key == f.id;
        var open = !f.collapsed && selected_key == 'cityhall';
        var feeds = open ? '<ul class="folder ">' + _.map(f.sites, function (site) { return render_feed(site[0], site[1], { team: true }); }).join('') + '<li class="feed NB-empty"></li></ul>' : '';
        return '<li class="folder NB-folder NB-team-folder' + (open ? '' : ' NB-folder-collapsed') + (selected ? ' NB-selected' : '') + '">' +
            '<div class="folder_title' + (selected ? ' NB-selected' : '') + '" data-action="open-folder" data-folder="' + f.id + '">' +
                (open ? '' : count_html(f.unread, focus_count(f.id))) +
                '<div class="NB-folder-icon' + (f.icon != 'folder' ? ' NB-has-custom-icon' : '') + '">' + (f.icon != 'folder' ? team_icon(f.icon) : '') + '</div>' +
                '<div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div><div class="NB-feedlist-manage-icon" role="button"></div>' +
                '<span class="folder_title_text" dir="auto"><span>' + esc(f.name) + '</span></span>' +
            '</div>' + feeds + '</li>';
    };

    var LOCAL_SITES = [['harbordaily', 4], ['herald', 5], ['tribune', 4], ['kbpt', 5], ['current', 1], ['kbay', 3], ['neighbors', 3], ['eastside', 2], ['bayweekly', 4], ['dockers', 1], ['prep', 1]];

    var render_private_folder = function (id, name, selected_key) {
        var selected = selected_key == id;
        var open = id == 'local' && selected_key == 'local';
        var unread = id == 'local' ? local_unread() : 31;
        var done = S.screen == 'empty' && S.state == 'done';
        var feeds = open ? '<ul class="folder ">' + _.map(LOCAL_SITES, function (site) { return render_feed(site[0], done ? 0 : site[1]); }).join('') + '<li class="feed NB-empty"></li></ul>' : '';
        return '<li class="folder NB-folder' + (open ? '' : ' NB-folder-collapsed') + (selected ? ' NB-selected' : '') + '">' +
            '<div class="folder_title NB-toplevel NB-sticky-sidebar-folder' + (selected ? ' NB-selected' : '') + '" data-action="open-folder" data-folder="' + id + '">' +
                (open ? '' : count_html(unread, focus_count(id))) +
                '<div class="NB-folder-icon"></div><div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div><div class="NB-feedlist-manage-icon" role="button"></div>' +
                '<span class="folder_title_text" dir="auto"><span>' + esc(name) + '</span></span>' +
            '</div>' + feeds + '</li>';
    };

    var local_unread = function () {
        if (S.screen == 'empty' && S.state == 'done') return 0;
        return _.filter(D.LOCAL, function (s) { return !STORY[s.id].read; }).length;
    };

    var feeds_header = function (class_name, icon_src, title, selected) {
        return '<div class="NB-feeds-header-container NB-feeds-header-river-container ' + class_name + '-container NB-sticky-sidebar-section" style="display: block; opacity: 1;">' +
            '<div class="NB-feeds-header ' + class_name + (selected ? ' NB-selected' : '') + ' NB-empty" role="link"' + (class_name == 'NB-feeds-header-river-sites' ? ' data-action="open-folder" data-folder="river"' : '') + '>' +
            '<img class="NB-feeds-header-icon" src="' + icon_src + '"><div class="NB-feeds-header-title">' + title + '</div></div></div>';
    };

    var render_left_pane = function () {
        var key = list_context().key;
        var team_root = on_team() ? '<li class="folder NB-folder NB-team-root">' +
            '<div class="folder_title NB-toplevel NB-sticky-sidebar-folder">' +
                '<div class="NB-folder-icon NB-has-custom-icon">' + team_icon('team') + '</div>' +
                '<div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div><div class="NB-feedlist-manage-icon" role="button"></div>' +
                '<span class="folder_title_text" dir="auto"><span>' + esc(D.TEAM.name) + '</span><span class="NB-team-root-count">5 teammates</span></span>' +
            '</div><ul class="folder ">' + _.map(TEAM_FOLDERS, function (f) { return render_team_folder(f, key); }).join('') + '<li class="feed NB-empty"></li></ul></li>' : '';
        return '<div class="left-pane ui-layout-pane ui-layout-pane-west ui-layout-container NB-narrow-pane-blue" style="position: absolute; margin: 0px; inset: 0px auto 0px 0px; z-index: 2; width: 282px; display: block;">' +
            '<div class="left-north ui-layout-pane ui-layout-pane-north" style="position: absolute; margin: 0px; inset: 0px 0px auto; width: auto; z-index: 0; height: 37px; display: block;">' +
                '<div class="NB-feeds-header-user"><div class="NB-feeds-header-user-image"><img src="/media/img/reader/default_profile_photo.png"></div>' +
                '<div class="NB-feeds-header-user-name" dir="auto">' + viewer().id + '</div>' +
                '<div class="NB-feeds-header-collapse-sidebar" role="button"><img src="/media//img/icons/nouns/nav-left.svg"></div>' +
                '<div class="NB-feeds-header-user-interactions" role="button"><div class="NB-feeds-header-user-interactions-badge NB-hidden"></div><img src="/media//img/icons/nouns/pulse.svg"></div>' +
                '<div class="NB-feeds-header-dashboard"><div class="NB-feeds-header-left"><span class="NB-feeds-header-count NB-feeds-header-negative ">6</span><span class="NB-feeds-header-count NB-feeds-header-neutral ">' + (on_team() ? 163 : 59) + '</span><span class="NB-feeds-header-count NB-feeds-header-positive ">4</span></div></div></div>' +
            '</div>' +
            '<div class="left-center ui-layout-pane ui-layout-pane-center ui-layout-container" style="position: absolute; margin: 0px; inset: 37px 0px 36px; z-index: 0; display: block;">' +
                '<div class="left-center-content NB-sidebar NB-feedlists ui-layout-pane ui-layout-pane-center ' + (focus_on() ? 'unread_view_positive' : 'unread_view_neutral') + '" style="position: absolute; margin: 0px; inset: 0px; z-index: 0; display: block; overflow-y: auto;">' +
                    '<div class="NB-feeds-header-container NB-feeds-header-river-container NB-feeds-header-river-dashboard-container NB-sticky-sidebar-primary"><div class="NB-feeds-header NB-feeds-header-river-dashboard NB-empty" role="link"><img class="NB-feeds-header-icon" src="/media/img/icons/nouns/home.svg"><div class="NB-feeds-header-title">NewsBlur Dashboard</div></div></div>' +
                    '<div class="NB-feeds-header-wrapper">' + feeds_header('NB-feeds-header-add-site', '/media/img/icons/nouns/add.svg', 'Add + Discover Sites') + '</div>' +
                    feeds_header('NB-feeds-header-river-sites', '/media/img/icons/nouns/all-stories.svg', 'All Site Stories', key == 'river') +
                    '<ul class="folder NB-feedlist NB-sort-alphabetical" id="feed_list" style="display: block; opacity: 1;"><li class="folder NB-folder"><ul class="folder NB-root">' +
                        team_root + render_private_folder('local', 'Local news', key) + render_private_folder('reading', 'Reading', key) +
                    '</ul></li></ul>' +
                    '<div class="NB-feeds-header-container NB-feeds-header-read-container NB-sticky-sidebar-section NB-block" style="display: block;"><div class="NB-feeds-header NB-feeds-header-read" role="link"><img class="NB-feeds-header-icon" src="/media/img/icons/nouns/indicator-unread.svg"><div class="NB-feeds-header-title">Read Stories</div></div></div>' +
                    feeds_header('NB-feeds-header-river-global', '/media/img/icons/nouns/global-shares.svg', 'Global Shared Stories') +
                '</div>' +
            '</div>' +
            '<div class="left-south ui-layout-pane ui-layout-pane-south" style="position: absolute; margin: 0px; inset: auto 0px 0px; width: auto; z-index: 0; height: 36px; display: block;">' +
                '<div class="NB-taskbar-container"><div class="NB-feed-taskbar"><div class="NB-task-button NB-task-add" role="button"><div class="NB-task-image"></div></div><div class="NB-task-button NB-task-manage" role="button"><div class="NB-task-image"></div></div>' +
                '<div class="NB-taskbar-intelligence"><div class="NB-intelligence-slider"><ul class="segmented-control">' +
                    '<li class="NB-intelligence-slider-control NB-intelligence-slider-red" role="button"> All </li>' +
                    '<li class="NB-intelligence-slider-control NB-intelligence-slider-yellow' + (focus_on() ? '' : ' NB-active') + '" role="button"><img src="/media/embed/icons/nouns/indicator-unread.svg"><span class="NB-intelligence-label">Unread</span></li>' +
                    '<li class="NB-intelligence-slider-control NB-intelligence-slider-green' + (focus_on() ? ' NB-active' : '') + '" role="button"><img src="/media/embed/icons/nouns/indicator-focus.svg"><span class="NB-intelligence-label">Focus</span></li>' +
                    '<li class="NB-intelligence-slider-control NB-intelligence-slider-blue" role="button"><img src="/media/embed/icons/nouns/saved-stories.svg"><span class="NB-intelligence-label">Saved</span></li>' +
                '</ul></div></div></div></div>' +
            '</div>' +
        '</div>' +
        '<div class="ui-layout-resizer ui-layout-resizer-west ui-layout-resizer-open ui-layout-resizer-west-open" style="position: absolute; padding: 0px; margin: 0px; overflow: visible; z-index: 4; left: 282px; top: 0px; bottom: 0px; width: 1px;"></div>';
    };

    // ==================
    // = Tier headers   =
    // ==================

    // prototype.js: the tier glyph for each header look. Signal draws four bars, all four filled for Highly
    // relevant and none for Not at all relevant. None of them use the trainer's green and red.
    var CHEVRONS = { '2': 'caret-double-up', '1': 'caret-up', '0': 'minus', '-1': 'caret-down', '-2': 'caret-double-down' };

    var tier_glyph = function (tier, look) {
        look = look || S.look;
        if (look == 'chevron') return '<span class="NB-relevance-tier-glyph NB-relevance-glyph-chevron">' + icon(CHEVRONS[tier.value]) + '</span>';
        if (look == 'scale') return '<span class="NB-relevance-tier-glyph NB-relevance-glyph-scale">' + tier.scale + '</span>';
        var level = tier.value + 2;
        return '<span class="NB-relevance-tier-glyph NB-relevance-glyph-signal" data-level="' + level + '" aria-hidden="true">' +
            _.map(_.range(4), function (i) { return '<i class="' + (i < level ? 'NB-on' : '') + '"></i>'; }).join('') + '</span>';
    };

    var render_tier_header = function (group, key, look, options) {
        options = options || {};
        var tier = group.tier;
        var is_collapsed = !options.static && !!collapsed(key)[tier.value];
        var label = tier.label;
        // prototype.js: the bottom tier says how many of its stories training would hide in Newest or Oldest.
        if (group.hidden) {
            label += '<span class="NB-relevance-tier-hidden">' + (key == 'cityhall' ?
                'including ' + group.hidden + ' your team\'s training hides' :
                'including ' + group.hidden + ' your training hides') + '</span>';
        }
        return '<div class="NB-relevance-tier-header NB-relevance-look-' + (look || S.look) + (is_collapsed ? ' NB-collapsed' : '') + '" role="button" tabindex="0" aria-expanded="' + !is_collapsed + '" data-action="toggle-tier" data-tier="' + tier.value + '">' +
            '<span class="NB-relevance-tier-collapse" aria-hidden="true"></span>' +
            tier_glyph(tier, look) +
            '<span class="NB-relevance-tier-label">' + label + '</span>' +
            '<span class="NB-relevance-tier-count" data-count="' + group.unread + '" title="' + plural(group.unread, 'unread story', 'unread stories') + '">' + group.unread + '</span>' +
        '</div>';
    };

    // ==================
    // = Story rows     =
    // ==================

    var vote_label = function (value) { return value > 0 ? 'More like this' : 'Less like this'; };

    // prototype.js: design "arrows": two icon buttons at the end of the row's date line. They show on hover and
    // keyboard focus, and a pressed one stays visible at rest.
    var arrows_html = function (story) {
        var vote = shown_vote(story);
        return '<span class="NB-relevance-vote" role="group" aria-label="Relevance">' +
            _.map([1, -1], function (value) {
                var active = vote == value;
                return '<button type="button" class="NB-relevance-vote-button NB-relevance-vote-' + (value > 0 ? 'more' : 'less') + (active ? ' NB-active' : '') +
                    (UI.pressing == story.id + ':' + value ? ' NB-pressing' : '') + (UI.focus == story.id + ':' + value ? ' NB-focus' : '') + '"' +
                    ' aria-pressed="' + active + '" aria-label="' + vote_label(value) + '" data-action="vote" data-value="' + value + '" data-story="' + story.id + '"' +
                    ' data-tip="' + (active ? vote_label(value) + '. Press again to clear' : vote_label(value)) + '" data-key="' + (value > 0 ? ']' : '[') + '">' +
                    icon(value > 0 ? 'more' : 'less') + '</button>';
            }).join('') + '</span>';
    };

    // prototype.js: design "toolbar": a small toolbar with words that sits across the row's top edge on hover,
    // the way message actions do. A choice stays legible at rest as a tag in the date line.
    var toolbar_html = function (story) {
        var vote = shown_vote(story);
        return '<span class="NB-relevance-toolbar" role="group" aria-label="Relevance">' +
            _.map([1, -1], function (value) {
                var active = vote == value;
                return '<button type="button" class="NB-relevance-toolbar-button' + (active ? ' NB-active' : '') +
                    (UI.pressing == story.id + ':' + value ? ' NB-pressing' : '') + (UI.focus == story.id + ':' + value ? ' NB-focus' : '') + '"' +
                    ' aria-pressed="' + active + '" data-action="vote" data-value="' + value + '" data-story="' + story.id + '" data-tip="' + (active ? 'Press again to clear' : (value > 0 ? 'Shortcut: ]' : 'Shortcut: [')) + '">' +
                    icon(value > 0 ? 'more' : 'less') + '<span>' + vote_label(value) + '</span></button>';
            }).join('') +
            '<span class="NB-relevance-toolbar-divider"></span>' +
            '<button type="button" class="NB-relevance-toolbar-button NB-relevance-toolbar-why" data-action="why" data-story="' + story.id + '" data-tip="Why it\'s here">' + icon('why') + '</button>' +
        '</span>';
    };

    var vote_tag = function (story) {
        var vote = shown_vote(story);
        if (!vote || S.design == 'arrows') return '';
        return ' <span class="NB-middot">·</span> <span class="NB-relevance-vote-tag">' + icon(vote > 0 ? 'more' : 'less') + vote_label(vote) + '</span>';
    };

    var trained_class = function (story) {
        var trained = shown_training(story);
        if (!trained) return 'NB-story-neutral';
        return trained.score > 0 ? 'NB-story-positive' : 'NB-story-negative';
    };

    var team_meta = function (story) {
        if (S.screen != 'team') return '';
        var html = '';
        if (story.read_by) html += ' <span class="NB-middot">·</span> <span class="NB-team-read-pill">' + team_icon('shared') + 'Read by ' + esc(display_name(story.read_by)) + '</span>';
        if (story.saved_by) html += ' <span class="NB-middot">·</span> <span class="NB-team-saved-by">Saved for the team by ' + esc(display_name(story.saved_by)) + '</span>';
        return html;
    };

    // prototype.js: All Site Stories marks a story ranked by the team's taste with the team-core corner mark on
    // its favicon (variant "team"), or marks nothing (variant "none").
    var river_mark = function (story) {
        if (S.screen != 'river' || S.mark != 'team' || !is_team_story(story)) return '';
        return '<span class="NB-team-site-mark NB-relevance-river-mark"><span class="NB-team-badge"></span></span>';
    };

    var row_classes = function (story, kind) {
        var classes = ['NB-story-title', 'NB-story-title-' + kind, trained_class(story)];
        if (story_is_read(story)) classes.push('read');
        if (selected_story_id() == story.id) classes.push('NB-selected');
        if (story.saved_by) classes.push('NB-story-starred');
        if (shown_vote(story)) classes.push('NB-relevance-voted');
        if (UI.hover == story.id) classes.push('NB-relevance-hover');
        if (UI.focus && UI.focus.split(':')[0] == story.id) classes.push('NB-relevance-focus-within');
        if (UI.menu == story.id) classes.push('NB-showing-menu');
        return classes.join(' ');
    };

    var selected_story_id = function () {
        if (S.layout == 'list' && _.contains(['list', 'headers', 'moreless'], S.screen)) return null;
        if (S.screen == 'phone' && S.state != 'story') return null;
        if (S.screen == 'empty' && S.state == 'done') return null;
        if (UI.selected && STORY[UI.selected]) return UI.selected;
        if (S.screen == 'river') return 'h1';
        return S.screen == 'team' ? 'c5' : 'h1';
    };

    var render_split_row = function (story) {
        var site = D.SITES[story.site];
        var controls = S.design == 'toolbar' ? toolbar_html(story) : '';
        return '<div class="NB-story-title-container' + (selected_story_id() == story.id ? ' NB-selected' : '') + '" data-story="' + story.id + '">' +
            '<div class="' + row_classes(story, 'split') + '" data-action="select-story" data-story="' + story.id + '">' +
                '<div class="NB-storytitles-feed-border-inner" style="background-color: ' + shade(site.color, 0.55) + ';"></div>' +
                '<div class="NB-storytitles-feed-border-outer" style="background-color: ' + site.color + ';"></div>' +
                '<a href="#" class="story_title NB-hidden-fade">' +
                    '<div class="NB-storytitles-sentiment" role="button" data-action="menu" data-story="' + story.id + '"></div>' +
                    '<div class="NB-story-manage-icon" role="button" data-action="menu" data-story="' + story.id + '"></div>' +
                    '<div class="NB-story-feed"><img src="' + favicon(story.site) + '" class="feed_favicon">' + river_mark(story) + '<span class="feed_title" dir="auto">' + esc(site.title) + '</span></div>' +
                    '<div class="NB-storytitles-star"></div><div class="NB-storytitles-share"></div>' +
                    '<span class="NB-storytitles-title" dir="auto">' + esc(story.title) + '</span>' +
                    '<div class="NB-storytitles-content-preview " dir="auto">' + esc(story.preview) + '</div>' +
                    '<div class="NB-story-title-split-bottom">' +
                        '<span class="story_date NB-hidden-fade" dir="auto">' + story.time + '</span> ' +
                        '<span class="NB-middot">·</span> <span class="NB-storytitles-author" dir="auto">' + esc(story.author) + '</span>' +
                        trained_tag(story) + team_meta(story) + vote_tag(story) +
                        (S.design == 'arrows' ? arrows_html(story) : '') +
                    '</div>' +
                '</a>' +
            '</div>' + controls + '<div class="NB-story-detail"></div></div>';
    };

    var render_list_row = function (story) {
        var site = D.SITES[story.site];
        var controls = S.design == 'toolbar' ? toolbar_html(story) : '';
        return '<div class="NB-story-title-container" data-story="' + story.id + '">' +
            '<div class="' + row_classes(story, 'list') + ' NB-story-title-hide-preview" data-action="select-story" data-story="' + story.id + '">' +
                '<div class="NB-storytitles-feed-border-inner" style="background-color: ' + shade(site.color, 0.55) + ';"></div>' +
                '<div class="NB-storytitles-feed-border-outer" style="background-color: ' + site.color + ';"></div>' +
                '<a href="#" class="story_title NB-hidden-fade">' +
                    '<div class="NB-storytitles-sentiment" role="button" data-action="menu" data-story="' + story.id + '"></div>' +
                    '<div class="NB-story-manage-icon" role="button" data-action="menu" data-story="' + story.id + '"></div>' +
                    '<div class="NB-story-feed"><img src="' + favicon(story.site) + '" class="feed_favicon">' + river_mark(story) + '<span class="feed_title" dir="auto">' + esc(site.title) + '</span></div>' +
                    '<div class="NB-storytitles-star"></div><div class="NB-storytitles-share"></div>' +
                    '<span class="NB-storytitles-title" dir="auto">' + esc(story.title) + '</span>' +
                    '<span class="NB-middot">·</span> <span class="NB-storytitles-author" dir="auto">' + esc(story.author) + '</span>' +
                    trained_tag(story) + vote_tag(story) +
                '</a>' +
                '<div class="NB-story-title-list-bottom">' + (S.design == 'arrows' ? arrows_html(story) : '') + '<span class="story_date NB-hidden-fade" dir="auto">' + story.time + '</span></div>' +
            '</div>' + controls + '<div class="NB-story-detail"></div></div>';
    };

    // prototype.js: a story the trainer colored shows what was trained in its date line, so it is clear why a
    // red story sits in Not at all relevant (and a green one in Highly relevant).
    var trained_tag = function (story) {
        var trained = shown_training(story);
        if (!trained || newest_order()) return '';
        var kind = { tag: 'Tag', author: 'Author', site: 'Site', title: 'Title' }[trained.type];
        return ' <span class="NB-middot">·</span> <span class="NB-relevance-trained NB-relevance-trained-' + (trained.score > 0 ? 'like' : 'dislike') + '" data-tip="' +
            (trained.by ? 'Trained for the team by ' + esc(display_name(trained.by)) : 'You trained this ' + kind.toLowerCase()) + '">' +
            '<span class="NB-relevance-trained-thumb"></span>' + esc(trained.value) + '</span>';
    };

    var render_rows = function (stories) {
        var layout = S.screen == 'phone' ? 'split' : S.layout;
        return _.map(stories, layout == 'list' ? render_list_row : render_split_row).join('');
    };

    // ===================
    // = The story list  =
    // ===================

    // prototype.js: on screen 1 the list behind the popover is in whatever order the control shows. Newest first
    // has no tiers, and an account without the plan always sees Newest first.
    var newest_order = function () {
        return S.screen == 'sort' && (!viewer().has_plan || S.state != 'relevance');
    };

    var render_story_list = function (ctx) {
        if (newest_order()) {
            // prototype.js: Newest first at Unread hides what training hides, as the reader does today.
            var shown = _.filter(_.map(ctx.ids, function (id) { return STORY[id]; }), function (story) { return !(story.trained && story.trained.score < 0); });
            var by_date = _.sortBy(shown, function (story) { return -story.ts; });
            return '<div class="NB-story-titles">' + render_rows(by_date) + '</div><div class="NB-end-line"><div class="NB-fleuron"></div></div>';
        }
        var groups = tier_groups(ctx);
        var state = collapsed(ctx.key);
        var intro = render_list_intro(ctx);
        if (S.screen == 'empty' && S.state == 'done') {
            return intro + '<div class="NB-story-titles">' + render_nothing_unread(ctx) + '</div>';
        }
        var tiers = _.map(groups, function (group) {
            var is_collapsed = !!state[group.tier.value];
            return '<div class="NB-relevance-tier NB-relevance-tier-' + group.tier.key + (is_collapsed ? ' NB-collapsed' : '') + '" data-tier="' + group.tier.value + '">' +
                render_tier_header(group, ctx.key) +
                '<div class="NB-relevance-tier-stories"><div class="NB-relevance-tier-stories-inner">' + render_rows(group.stories) + '</div></div>' +
            '</div>';
        }).join('');
        var hidden = _.filter(groups, function (g) { return state[g.tier.value] && g.unread; });
        var hidden_note = '';
        if (hidden.length) {
            var count = _.reduce(hidden, function (sum, g) { return sum + g.unread; }, 0);
            hidden_note = '<div class="NB-relevance-hidden-note">' + count + ' unread in ' + (hidden.length == 1 ? 'a collapsed group' : 'collapsed groups') +
                ' <button type="button" class="NB-relevance-button NB-relevance-button-quiet" data-action="expand-all">Show</button></div>';
        }
        return intro + '<div class="NB-story-titles NB-relevance-titles">' + tiers + '</div>' + hidden_note +
            '<div class="NB-end-line"><div class="NB-fleuron"></div></div>';
    };

    var render_list_intro = function (ctx) {
        var html = '';
        if (ctx.team) html += render_team_banner();
        if (S.screen == 'empty' && !UI.dismissed_card && (S.state == 'first' || S.state == 'nothing')) {
            var nothing = S.state == 'nothing';
            html += '<div class="NB-story-titles-explainer NB-relevance-card">' +
                '<div class="NB-story-titles-explainer-header">' + icon('sort', 'NB-relevance-card-icon') +
                    '<div class="NB-story-titles-explainer-label">Relevance</div><div class="NB-story-titles-explainer-rule"></div>' +
                    '<button type="button" class="NB-relevance-card-close" data-action="dismiss-card" aria-label="Dismiss">' + icon('x') + '</button></div>' +
                '<div class="NB-story-titles-explainer-body">' + (nothing ?
                    'Nothing to go on yet, so every story is Neutral for now. Press More like this or Less like this on a few stories and they\'ll start to sort.' :
                    'Relevance puts the stories you\'re most likely to want at the top. It learns from what you read, save, share and train, and from More like this and Less like this.') + '</div>' +
                '<div class="NB-relevance-card-actions">' +
                    '<button type="button" class="NB-relevance-button NB-relevance-button-quiet" data-action="dismiss-card">Got it</button>' +
                    '<button type="button" class="NB-relevance-link" data-action="open-learned">' + (nothing ? 'How it learns' : 'What it has learned') + '</button>' +
                '</div></div>';
        }
        if (S.screen == 'empty' && S.state == 'ranking') {
            html += '<div class="NB-relevance-ranking">' + '<span class="NB-relevance-ranking-spinner" aria-hidden="true"></span>' +
                '<span>Ranking 1,240 more stories. They\'ll sort when you open this again.</span></div>';
        }
        if (S.screen == 'empty' && S.state == 'ranked') {
            html += '<div class="NB-relevance-ranking NB-relevance-ranked">' + icon('check') +
                '<span>1,240 more stories are ranked.</span><button type="button" class="NB-relevance-button NB-relevance-button-quiet" data-action="sort-again">Sort again</button></div>';
        }
        return html;
    };

    var render_nothing_unread = function (ctx) {
        return '<div class="NB-relevance-empty">' + icon('check', 'NB-relevance-empty-icon') +
            '<div class="NB-relevance-empty-title">Nothing unread in ' + esc(ctx.title) + '</div>' +
            '<div class="NB-relevance-empty-text">New stories go into their groups as they arrive.</div>' +
            '<button type="button" class="NB-relevance-link" data-action="none">Show read stories</button></div>' +
            '<div class="NB-end-line"><div class="NB-fleuron"></div></div>';
    };

    // prototype.js: the team-core banner, with one more line: the ranking here is the team's.
    var render_team_banner = function () {
        return '<div class="NB-team-folder-banner">' +
            '<div class="NB-team-folder-banner-icon">' + team_icon('team') + '</div>' +
            '<div class="NB-team-folder-banner-text">' +
                '<span class="NB-team-folder-banner-title">Team folder.</span> ' +
                '<span class="NB-team-folder-banner-mode">' + team_icon('shared') + 'Shared read status.</span>' +
                '<div class="NB-team-folder-banner-detail">Reads, training and saved stories here are the team\'s.</div>' +
                '<div class="NB-relevance-team-line">' + icon('sort') + '<span><b>Ranked for the team.</b> One order for all 5 of you, taught by anyone\'s More, Less, training and saves. <button type="button" class="NB-relevance-link" data-action="open-learned" data-scope="team">What it has learned</button></span></div>' +
            '</div>' +
        '</div>';
    };

    // ==================
    // = Feed bar       =
    // ==================

    var order_label = function () {
        if (S.screen == 'sort' && !viewer().has_plan) return 'Newest';
        if (S.screen == 'sort' && S.state == 'newest') return 'Newest';
        return 'Relevance';
    };

    var render_feedbar = function (ctx) {
        var folder_icon = ctx.river ? '<img src="/media/img/icons/nouns/all-stories.svg" class="feed_favicon">' :
            (ctx.team ? team_icon('bank') : '<img src="/media/img/icons/nouns/folder-open.svg" class="feed_favicon">');
        return '<div class="NB-feedbar content-north ui-layout-pane ui-layout-pane-north" style="position: absolute; margin: 0px; inset: 0px 0px auto; width: auto; z-index: 3; height: 36px; display: block;">' +
            '<ul class="segmented-control NB-taskbar NB-taskbar-nav">' +
                '<li class="NB-taskbar-button NB-task-story-previous" role="button"><div class="NB-task-image"></div></li>' +
                '<li class="NB-taskbar-button NB-task-story-next-unread NB-task-story-next-neutral" role="button"><div class="NB-task-image"></div><span class="NB-task-title">Next unread</span></li>' +
                '<li class="NB-taskbar-button NB-task-story-next" role="button"><div class="NB-task-image"></div></li>' +
            '</ul>' +
            '<div class="NB-story-titles-expand-sidebar"></div>' +
            '<div class="NB-story-titles-header"><div class="folder NB-folder NB-folder-collapsed' + (ctx.team ? ' NB-team-folder' : '') + '">' +
                '<div class="folder_title NB-toplevel NB-sticky-sidebar-folder">' +
                    '<div class="NB-feedbar-mark-feed-read-container"><div class="NB-feedbar-mark-feed-read"><div class="NB-icon"></div></div>' +
                    '<div class="NB-feedbar-mark-feed-read-time" data-days="1">1d</div><div class="NB-feedbar-mark-feed-read-time" data-days="3">3d</div>' +
                    '<div class="NB-feedbar-mark-feed-read-time" data-days="7">7d</div><div class="NB-feedbar-mark-feed-read-time" data-days="14">14d</div><div class="NB-feedbar-mark-feed-read-expand"></div></div>' +
                    '<div class="NB-search-container"><div class="NB-story-title-search"><input type="text" name="feed_search" class="NB-story-title-search-input NB-search-input" value=""><div class="NB-search-icon"></div><div class="NB-search-close"></div></div></div>' +
                    '<div class="NB-feedbar-options-container"><span class="NB-feedbar-options' + (UI.popover ? ' NB-active' : '') + '" role="button" data-action="open-popover"><div class="NB-icon"></div> ' + (focus_on() ? 'Focus' : 'Unread') + ' <span class="NB-feedbar-options-order">· ' + order_label() + '</span></span></div>' +
                    '<div class="NB-story-title-indicator" style="display: none;"></div>' +
                    '<div class="NB-feedbar-discover-container"><div class="NB-feedbar-discover-icon"></div><span class="NB-feedbar-discover-text">Related Sites</span><div class="NB-icon"></div></div>' +
                    '<div class="NB-folder-icon' + (ctx.team ? ' NB-has-custom-icon' : '') + '">' + folder_icon + '</div>' +
                    '<div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div><div class="NB-feedlist-manage-icon" role="button"></div>' +
                    '<span class="folder_title_text" dir="auto"><span>' + esc(ctx.title) + '</span></span>' +
                '</div></div></div>' +
        '</div>';
    };

    // ==================
    // = Open story     =
    // ==================

    // prototype.js: the reader's sideoptions (reference/sideoptions.html) with Email and Related turned off in
    // the demo account's preferences, and More and Less added after Train.
    var render_sideoptions = function (story) {
        var vote = shown_vote(story);
        var relevance;
        if (S.design == 'toolbar') {
            relevance = '<div class="NB-sideoption NB-relevance-sideoption-pair" role="group" aria-label="Relevance">' +
                _.map([1, -1], function (value) {
                    return '<button type="button" class="NB-relevance-pair-button' + (vote == value ? ' NB-active' : '') + '" aria-pressed="' + (vote == value) + '" data-action="vote" data-value="' + value + '" data-story="' + story.id + '">' +
                        icon(value > 0 ? 'more' : 'less') + '<span>' + vote_label(value) + '</span></button>';
                }).join('') + '</div>';
        } else {
            relevance = _.map([1, -1], function (value) {
                return '<div class="NB-sideoption NB-relevance-sideoption' + (vote == value ? ' NB-active' : '') + '" role="button" tabindex="0" aria-pressed="' + (vote == value) + '" data-action="vote" data-value="' + value + '" data-story="' + story.id + '" data-tip="' + (vote == value ? 'Press again to clear' : 'Shortcut: ' + (value > 0 ? ']' : '[')) + '">' +
                    '<div class="NB-sideoption-title">' + (value > 0 ? 'More' : 'Less') + '</div>' +
                    '<div class="NB-sideoption-icon">' + icon(value > 0 ? 'more' : 'less') + '</div></div>';
            }).join('');
        }
        return '<div class="NB-feed-story-sideoptions-container"><div class="NB-feed-story-sideoptions">' +
            '<div class="NB-sideoption NB-feed-story-train" role="button"><div class="NB-sideoption-title">Train</div><div class="NB-sideoption-icon NB-sideoption-icon-train">&nbsp;</div></div>' +
            relevance +
            '<div class="NB-sideoption NB-feed-story-save" role="button"><div class="NB-sideoption-title">Save</div><div class="NB-sideoption-icon">&nbsp;</div></div>' +
            '<div class="NB-sideoption NB-feed-story-share" role="button"><div class="NB-sideoption-title">Share</div><div class="NB-sideoption-icon">&nbsp;</div></div>' +
            '<div class="NB-sideoption NB-feed-story-ask-ai" role="button"><div class="NB-sideoption-title">Ask AI</div><div class="NB-sideoption-icon NB-sideoption-icon-ask-ai">&nbsp;</div></div>' +
            '<div class="NB-sideoption NB-feed-story-listen" role="button"><div class="NB-sideoption-title">Listen</div><div class="NB-sideoption-icon NB-sideoption-icon-listen">&nbsp;</div></div>' +
        '</div></div>';
    };

    var render_open_story = function () {
        var id = selected_story_id();
        if (!id) return '';
        var story = STORY[id];
        var site = D.SITES[story.site];
        var tier = tier_info(shown_tier(story));
        var date = story.time.indexOf('Yesterday') == 0 ? 'Yesterday, November 30th ' + story.time.replace('Yesterday ', '') : 'Today, December 1st ' + story.time;
        return '<li class="NB-feed-story NB-river-story read NB-selected ' + trained_class(story) + '">' +
            '<div class="NB-feed-story-header-feed" style="background-color: ' + site.color + '; background-image: linear-gradient(to top, ' + site.color + ', ' + shade(site.color, 0.18) + '); text-shadow: ' + shade(site.color, -0.35) + ' 0px 1px 0px;">' +
                '<div class="NB-feed-story-feed"><div class="NB-feedlist-manage-icon" role="button"></div><img src="' + favicon(story.site) + '" class="feed_favicon NB-small-image NB-small-image-widen"><span class="NB-feed-story-header-title" dir="auto">' + esc(site.title) + '</span></div>' +
            '</div>' +
            '<div class="NB-feed-story-header"><div class="NB-feed-story-header-info">' +
                '<div class="NB-feed-story-title-container"><div class="NB-feed-story-sentiment"></div><div class="NB-feed-story-manage-icon"></div>' +
                '<a class="NB-feed-story-title" dir="auto" href="#" data-action="none">' + esc(story.title) + '</a></div>' +
                '<div class="NB-feed-story-date-line"><div class="NB-feed-story-date" dir="auto">' + date + '</div>' +
                '<div class="NB-feed-story-author-wrapper"><span class="NB-middot">·</span><span dir="auto" class="NB-feed-story-author ">' + esc(story.author) + '</span></div>' +
                '<div class="NB-relevance-story-tier"><span class="NB-middot">·</span><button type="button" class="NB-relevance-story-tier-button" data-action="why" data-story="' + story.id + '" data-tip="Why it\'s here">' + tier_glyph(tier) + tier.label + '</button></div></div>' +
            '</div></div>' +
            '<div class="NB-feed-story-shares-container"></div>' +
            '<div class="NB-story-content-container"><div class="NB-story-content-wrapper "><div class="NB-story-content-positioning-wrapper">' +
                '<div dir="auto" class="NB-feed-story-content ">' + _.map(D.BODY[story.id] || [], function (p) { return '<p>' + esc(p) + '</p>'; }).join('') + '</div>' +
            '</div></div><div class="NB-feed-story-comments-container"></div>' + render_sideoptions(story) + '</div>' +
        '</li>';
    };

    // ==================
    // = Right pane     =
    // ==================

    var render_right_pane = function () {
        var ctx = list_context();
        var list = S.layout == 'list' && _.contains(['list', 'headers', 'moreless'], S.screen);
        var titles = '<div id="story_titles" class="right-north ui-layout-pane ' + (list ? 'ui-layout-pane-center NB-layout-list NB-wide-content' : 'ui-layout-pane-west NB-narrow-content NB-layout-split') + '" style="position: absolute; margin: 0px; inset: 0px ' + (list ? '0px' : 'auto') + ' 0px 0px; z-index: 0; ' + (list ? '' : 'width: 420px; ') + 'height: 100%; display: block; overflow-y: auto;">' +
            render_story_list(ctx) + '</div>';
        var pane = list ? '' :
            '<div id="story_pane" class="content-center ui-layout-pane ui-layout-pane-center" style="position: absolute; margin: 0px; inset: 0px 0px 0px 421px; height: 100%; z-index: 0; display: block;">' +
                '<div class="NB-story-pane-container" style="left: -100%;"><div class="NB-feed-story-view NB-narrow-content"><div class="NB-feed-stories-container" style="height: 100%; overflow-y: auto;">' +
                    '<ul class="NB-feed-stories NB-feed-view-feed">' + render_open_story() + '</ul>' +
                '</div></div></div>' +
            '</div>' +
            '<div class="ui-layout-resizer ui-layout-resizer-west ui-layout-resizer-open ui-layout-resizer-west-open" style="position: absolute; padding: 0px; margin: 0px; z-index: 2; left: 420px; top: 0px; bottom: 0px; width: 1px;"></div>';
        return '<div class="right-pane' + (list ? '' : ' NB-story-pane-west') + ' ui-layout-pane ui-layout-pane-center ui-layout-container" style="position: absolute; margin: 0px; inset: 0px 0px 0px 283px; z-index: 2; display: block;">' +
            render_feedbar(ctx) +
            '<div class="content-pane ui-layout-container ui-layout-pane ui-layout-pane-center' + (list ? ' NB-relevance-list-layout' : '') + '" style="overflow: hidden; position: absolute; margin: 0px; inset: 37px 0px 37px; z-index: 0; display: block;">' +
                titles + pane + render_toast() +
            '</div>' +
            render_story_taskbar(list) +
        '</div>';
    };

    var render_story_taskbar = function (list) {
        return '<div id="story_taskbar" class="NB-taskbar-container content-south ui-layout-pane ui-layout-pane-south" style="display: block; position: absolute; margin: 0px; inset: auto 0px 0px; width: auto; z-index: 0; height: 36px;">' +
            '<div class="NB-taskbar-flex"><ul class="segmented-control NB-taskbar NB-taskbar-view">' +
                '<li class="NB-taskbar-button task_view_feed NB-first NB-active"><div class="NB-task-image"></div><span class="NB-task-title">Feed</span></li>' +
                '<li class="NB-taskbar-button task_view_text"><div class="NB-task-image"></div><span class="NB-task-title">Text</span></li>' +
                (list ? '' : '<li class="NB-taskbar-button task_view_story"><div class="NB-task-image"></div><span class="NB-task-title">Story</span></li>') +
            '</ul><div class="NB-taskbar-info"></div>' +
            '<div class="NB-taskbar-options-container"><span class="NB-taskbar-options" role="button"><div class="NB-icon"></div> Style </span></div>' +
            '<ul class="segmented-control NB-taskbar NB-taskbar-layout">' +
                '<li class="NB-taskbar-button NB-task-layout-full"><div class="NB-task-image"></div><span class="NB-task-title">Full</span></li>' +
                '<li class="NB-taskbar-button NB-task-layout-split' + (list ? '' : ' NB-active') + '" data-action="layout" data-layout="split"><div class="NB-task-image"></div><span class="NB-task-title">Split</span></li>' +
                '<li class="NB-taskbar-button NB-task-layout-list' + (list ? ' NB-active' : '') + '" data-action="layout" data-layout="list"><div class="NB-task-image"></div><span class="NB-task-title">List</span></li>' +
                '<li class="NB-taskbar-button NB-task-layout-magazine"><div class="NB-task-image"></div><span class="NB-task-title">Magazine</span></li>' +
                '<li class="NB-taskbar-button NB-task-layout-grid"><div class="NB-task-image"></div><span class="NB-task-title">Grid</span></li>' +
            '</ul></div></div>';
    };

    // ==================
    // = Toast          =
    // ==================

    var render_toast = function () {
        var toast = UI.toast;
        if (!toast) return '';
        var failed = toast.kind == 'failed';
        return '<div class="NB-relevance-toast' + (failed ? ' NB-relevance-toast-failed' : '') + (toast.fresh ? ' NB-relevance-toast-enter' : '') + '" role="status" aria-live="polite">' +
            icon(failed ? 'warning' : (toast.kind == 'undone' ? 'undo' : 'check'), 'NB-relevance-toast-icon') +
            '<span class="NB-relevance-toast-text">' + toast.text + '</span>' +
            (toast.action ? '<button type="button" class="NB-relevance-toast-action" data-action="' + (failed ? 'retry' : 'undo') + '">' + (failed ? 'Retry' : 'Undo') + '</button>' : '') +
            (toast.action && !failed && !toast.pinned ? '<span class="NB-relevance-toast-timer"></span>' : '') +
        '</div>';
    };

    var show_toast = function (toast) {
        clearTimeout(UI.toast_timer);
        toast.fresh = true;
        UI.toast = toast;
        if (!toast.pinned) {
            UI.toast_timer = setTimeout(function () {
                UI.toast = null;
                var el = document.querySelector('.NB-relevance-toast');
                if (el) {
                    el.classList.add('NB-relevance-toast-leave');
                    setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 180);
                }
            }, toast.kind == 'undone' ? 2200 : 8000);
        }
    };

    // ======================
    // = More and Less      =
    // ======================

    // prototype.js: the stories a press moves. A story with kin moves those; any other moves up to three
    // stories from the same site that sit below it, never past a trainer floor and never above the story the
    // reader is on.
    var kin_for = function (story, value, ctx) {
        if (story.kin) {
            var listed = _.filter(story.kin, function (k) { return k[1] == value && STORY[k[0]]; });
            if (listed.length) return _.map(listed, function (k) { return k[0]; });
        }
        var order = flat_order(ctx);
        var index = _.indexOf(order, story.id);
        return _.first(_.filter(order.slice(index + 1), function (id) {
            var other = STORY[id];
            if (other.site != story.site || other.trained || other.vote) return false;
            return value > 0 ? other.tier < 2 : other.tier > -2;
        }), 3);
    };

    var flat_order = function (ctx) {
        return _.flatten(_.map(tier_groups(ctx), function (g) { return _.pluck(g.stories, 'id'); }));
    };

    // prototype.js: one press. Pressing the other choice switches in one click, and pressing the current
    // choice clears it. The pressed story stays where it is; similar stories below it move.
    var press = function (story_id, value, options) {
        options = options || {};
        var ctx = list_context();
        var story = STORY[story_id];
        var before = story.vote || 0;
        var after = before == value ? 0 : value;
        if (S.fail == '1' && !options.silent) {
            story.vote = after;
            redraw(function () {
                setTimeout(function () {
                    story.vote = before;
                    show_toast({ kind: 'failed', text: 'Couldn\'t save. Try again.', action: true, retry: [story_id, value] });
                    redraw();
                }, 450);
            });
            return;
        }
        var moved = [];
        var previous = {};
        if (before) {
            // prototype.js: switching or clearing first puts back what the earlier press moved.
            _.each(story.moved || [], function (m) { STORY[m[0]].tier = m[1]; });
            story.moved = [];
        }
        if (after && S.move == 'animate') {
            _.each(kin_for(story, after, ctx), function (id) {
                var other = STORY[id];
                var target = Math.max(-2, Math.min(2, other.tier + after));
                if (target == other.tier) return;
                previous[id] = other.tier;
                moved.push([id, other.tier]);
                other.tier = target;
            });
        }
        story.vote = after;
        story.moved = moved;
        var undo = { story: story_id, before: before, after: after };
        var text;
        if (!after) {
            text = 'Cleared. Stories it moved are back in their groups.';
        } else if (S.move != 'animate') {
            text = 'Got it. Stories like this will rank ' + (after > 0 ? 'higher' : 'lower') + ' next time you open ' + esc(ctx.title) + '.';
        } else if (moved.length) {
            text = (before ? 'Switched to ' + vote_label(after) + '. ' : 'Got it. ') + plural(moved.length, 'similar story', 'similar stories') + ' moved ' + (after > 0 ? 'up' : 'down') + '.';
        } else {
            text = (before ? 'Switched to ' + vote_label(after) + '.' : 'Got it. We\'ll show ' + (after > 0 ? 'more' : 'less') + ' like this.');
        }
        // prototype.js: More on a story training hides says so, with a way to make the rescue permanent.
        if (after > 0 && story.trained && story.trained.score < 0) {
            text += '<span class="NB-relevance-toast-rescue">Your training hides stories like this. <button type="button" class="NB-relevance-toast-link" data-action="edit-training" data-story="' + story.id + '">Edit training</button></span>';
        }
        if (!options.silent) show_toast({ kind: 'saved', text: text, action: true, undo: undo, pinned: options.pinned });
        else UI.toast = { kind: 'saved', text: text, action: true, undo: undo, pinned: true };
        if (options.no_redraw) return;
        redraw(null, { moved: _.keys(previous) });
    };

    var undo_press = function () {
        var undo = UI.toast && UI.toast.undo;
        if (!undo) return;
        var story = STORY[undo.story];
        var moved_back = _.map(story.moved || [], function (m) { STORY[m[0]].tier = m[1]; return m[0]; });
        story.moved = [];
        story.vote = undo.before;
        show_toast({ kind: 'undone', text: 'Undone.' });
        redraw(null, { moved: moved_back });
    };

    // =================
    // = Row menu      =
    // =================

    // prototype.js: the reader's story menu (reference/story_menu.html) with the relevance items after Train.
    var render_row_menu = function () {
        if (!UI.menu || !REF.story_menu) return '';
        var story = STORY[UI.menu];
        var vote = shown_vote(story);
        var tier = tier_info(shown_tier(story));
        var menu = parse_html(REF.story_menu);
        menu.removeAttribute('style');
        menu.classList.add('NB-relevance-proto-menu');
        menu.setAttribute('data-story', story.id);
        var list = menu.querySelector('ul.NB-menu-manage-story');
        // prototype.js: the dump's site submenu is for another account's site; this menu names the story's.
        var feed_item = list.querySelector('.NB-menu-manage-story-feed');
        if (feed_item) {
            feed_item.querySelector('.NB-menu-manage-title').textContent = D.SITES[story.site].title;
            feed_item.querySelector('img').setAttribute('src', favicon(story.site));
        }
        var share_confirm = list.querySelector('.NB-menu-manage-story-share-confirm');
        if (share_confirm) share_confirm.remove();
        var train = list.querySelector('.NB-menu-manage-story-train');
        var items;
        if (S.design == 'toolbar') {
            items = '<li class="NB-menu-item NB-relevance-menu-pair-item"><div class="NB-menu-manage-image">' + icon('sort') + '</div>' +
                '<div class="NB-menu-manage-title">Relevance</div>' +
                '<div class="NB-relevance-menu-pair" role="group">' + _.map([1, -1], function (value) {
                    return '<button type="button" class="NB-relevance-pair-button' + (vote == value ? ' NB-active' : '') + '" aria-pressed="' + (vote == value) + '" data-action="vote" data-value="' + value + '" data-story="' + story.id + '">' + icon(value > 0 ? 'more' : 'less') + '<span>' + vote_label(value) + '</span></button>';
                }).join('') + '</div></li>';
        } else {
            items = _.map([1, -1], function (value) {
                var active = vote == value;
                return '<li role="button" class="NB-menu-item NB-relevance-menu-item' + (active ? ' NB-active' : '') + '" data-action="vote" data-value="' + value + '" data-story="' + story.id + '" aria-pressed="' + active + '">' +
                    '<div class="NB-menu-manage-image">' + icon(value > 0 ? 'more' : 'less') + '</div>' +
                    '<div class="NB-menu-manage-title">' + vote_label(value) + '</div>' +
                    '<span class="NB-relevance-menu-key">' + (value > 0 ? ']' : '[') + '</span>' +
                    (active ? '<div class="NB-menu-manage-subtitle">Chosen. Choose it again to clear</div>' : '') + '</li>';
            }).join('');
        }
        items += '<li role="button" class="NB-menu-item NB-relevance-menu-why" data-action="why" data-story="' + story.id + '">' +
            '<div class="NB-menu-manage-image">' + icon('why') + '</div><div class="NB-menu-manage-title">Why it\'s here</div>' +
            '<div class="NB-menu-manage-subtitle">' + tier.label + '</div></li>';
        var fragment = document.createElement('template');
        fragment.innerHTML = items;
        var anchor = train.nextSibling;
        _.each(_.toArray(fragment.content.childNodes), function (node) { list.insertBefore(node, anchor); });
        return menu.outerHTML;
    };

    // =================
    // = Why popover   =
    // =================

    var reason_html = function (code, story) {
        var parts = code.split(':');
        var kind = parts[0], arg = parts[1];
        var trained = story.trained;
        var who_trained = function (t) { return t.by ? esc(display_name(t.by)) + ' trained' : 'You trained'; };
        var pill = function (t) {
            return '<span class="NB-relevance-trained NB-relevance-trained-' + (t.score > 0 ? 'like' : 'dislike') + '"><span class="NB-relevance-trained-thumb"></span>' + esc(t.value) + '</span>';
        };
        var interest = function (scope, id) { return _.find(UI.interests[scope], function (i) { return i.id == id; }); };
        var titles = function (list) {
            return '<ul class="NB-relevance-why-titles">' + _.map(list, function (t) { return '<li><a href="#" data-action="none">' + esc(t) + '</a></li>'; }).join('') + '</ul>';
        };
        if (kind == 'trained' || kind == 'team_trained') {
            var noun = { tag: 'the tag', author: 'the author', site: 'the site', title: 'the title word' }[trained.type];
            var like = trained.score > 0;
            return { icon: like ? 'thumb-up' : 'thumb-down', tone: like ? 'like' : 'dislike',
                html: who_trained(trained) + ' ' + noun + ' ' + pill(trained) + (like ? '' : ' as a dislike.') +
                    (like ? '' : '<div class="NB-relevance-why-note">Stories your training would hide sit here instead, so you can still see them.</div>') };
        }
        if (kind == 'interest' || kind == 'team_interest') {
            var item = interest(kind == 'interest' ? 'yours' : 'team', arg);
            return { icon: 'sparkle', html: 'Matches ' + (kind == 'interest' ? 'your' : 'the team\'s') + ' interest <b>' + esc(item.label) + '</b>' +
                (item.added_by ? ', added by ' + esc(display_name(item.added_by)) : '') + '.' };
        }
        if (kind == 'saved') {
            return { icon: 'bookmark', html: 'Similar to stories you saved:' + titles(['Inside the night shift at Bayport\'s container terminal', 'Port commission delays vote on the Pier 7 lease', 'Teamsters picket outside the Gulfline warehouse']) };
        }
        if (kind == 'site') {
            return { icon: 'book', html: 'You read most stories from <b>' + esc(D.SITES[arg].title) + '</b>.' };
        }
        if (kind == 'site_low') {
            return { icon: 'book', html: 'You read few stories from <b>' + esc(D.SITES[arg].title) + '</b>.' };
        }
        if (kind == 'vote') {
            return { icon: arg == 'more' ? 'more' : 'less', html: 'You said <b>' + (arg == 'more' ? 'More like this' : 'Less like this') + '</b> on this story.' };
        }
        if (kind == 'similar') {
            return { icon: 'more', html: 'Similar to a story you said More like this to:' + titles([STORY[arg] ? STORY[arg].title : 'Port commission delays vote on the Pier 7 lease']) };
        }
        if (kind == 'similar_less') {
            return { icon: 'less', html: 'Similar to a story you marked Less like this:' + titles([arg == 'x4' ? STORY.x4.title : 'Gift guide: 12 stocking stuffers under $20']) };
        }
        if (kind == 'team_vote') {
            return { icon: 'more', html: '<b>' + esc(display_name(arg)) + '</b> said More like this on a similar story:' + titles(['Planning commission sends cannery pier towers to council']) };
        }
        if (kind == 'team_saved') {
            return { icon: 'bookmark', html: 'Saved for the team by <b>' + esc(display_name(arg)) + '</b>.' };
        }
        if (kind == 'team_less') {
            return { icon: 'less', html: '<b>' + esc(display_name(arg)) + '</b> said Less like this on a similar story:' + titles(['Council proclamation honors the harbor\'s oldest tugboat captain']) };
        }
        if (kind == 'team_site') {
            return { icon: 'book', html: 'The team reads most stories from <b>' + esc(D.SITES[arg].title) + '</b>.' };
        }
        return { icon: 'neutral', html: 'Nothing points either way yet. It matches none of ' + (S.screen == 'team' ? 'the team\'s' : 'your') + ' interests, and you read about half the stories from <b>' + esc(D.SITES[story.site].title) + '</b>.' };
    };

    var render_why = function () {
        if (!UI.why) return '';
        var story = STORY[UI.why];
        var tier = tier_info(shown_tier(story));
        var vote = shown_vote(story);
        var reasons = _.map(story.why, function (code) { return reason_html(code, story); });
        var team = is_team_story(story);
        return '<div class="NB-relevance-why" role="dialog" aria-label="Why it\'s here" data-story="' + story.id + '">' +
            '<div class="NB-relevance-why-arrow"></div>' +
            '<div class="NB-relevance-why-header">' + tier_glyph(tier) + '<span class="NB-relevance-why-tier">' + tier.label + '</span>' +

                '<button type="button" class="NB-relevance-why-close" data-action="close-why" aria-label="Close">' + icon('x') + '</button></div>' +
            '<div class="NB-relevance-why-title">' + esc(story.title) + '</div>' +
            (S.screen == 'river' || S.screen == 'team' ? '<div class="NB-relevance-why-taste">' + (team ? team_icon('team') + 'Ranked by your team\'s taste' : icon('sort') + 'Ranked by your taste') + '</div>' : '') +
            '<ul class="NB-relevance-why-reasons">' + _.map(reasons, function (r) {
                return '<li class="' + (r.tone ? 'NB-relevance-why-' + r.tone : '') + '">' + icon(r.icon, 'NB-relevance-why-icon') + '<div>' + r.html + '</div></li>';
            }).join('') + '</ul>' +
            '<div class="NB-relevance-why-footer">' +
                '<span class="NB-relevance-why-ask">Not right?</span>' +
                _.map([1, -1], function (value) {
                    return '<button type="button" class="NB-relevance-pair-button NB-relevance-why-vote' + (vote == value ? ' NB-active' : '') + '" aria-pressed="' + (vote == value) + '" data-action="vote" data-value="' + value + '" data-story="' + story.id + '">' + icon(value > 0 ? 'more' : 'less') + '<span>' + (value > 0 ? 'More' : 'Less') + '</span></button>';
                }).join('') +
            '</div>' +
            '<button type="button" class="NB-relevance-why-learned" data-action="open-learned"' + (team ? ' data-scope="team"' : '') + '>What ' + (team ? 'the team\'s ' : '') + 'relevance has learned</button>' +
        '</div>';
    };

    // ======================
    // = Feed options       =
    // ======================

    // prototype.js: the reader's feed options popover (reference/feed_options_popover.html) with a third
    // segment on the order control. Without the plan, Relevance carries the Premium Pro mark.
    var render_popover = function () {
        if (!UI.popover || !REF.popover) return '';
        var pop = parse_html(REF.popover);
        pop.removeAttribute('style');
        pop.classList.add('NB-relevance-proto-popover');
        var has_plan = viewer().has_plan;
        var relevance = has_plan && (S.screen != 'sort' || S.state == 'relevance');
        var order = pop.querySelector('.NB-menu-manage-view-setting-order');
        order.innerHTML =
            '<li role="button" class="NB-view-setting-option NB-view-setting-order-newest' + (relevance ? '' : ' NB-active') + '" data-action="order" data-order="newest">' + (relevance ? 'Newest' : 'Newest first') + '</li>' +
            '<li role="button" class="NB-view-setting-option NB-view-setting-order-oldest" data-action="order" data-order="oldest">Oldest</li>' +
            '<li role="button" class="NB-view-setting-option NB-view-setting-order-relevance' + (relevance ? ' NB-active' : '') + (UI.upsell ? ' NB-relevance-asking' : '') + '" data-action="order" data-order="relevance">Relevance' +
                (has_plan ? '' : '<span class="NB-relevance-plan-mark" title="Premium Archive">Archive</span>') + '</li>';
        var control = pop.querySelector('.NB-popover-icon-control-order');
        var note = '';
        if (relevance) {
            note = '<div class="NB-relevance-order-note">Most relevant first, and newest first inside each group. <button type="button" class="NB-relevance-link" data-action="open-learned"' + (S.screen == 'team' ? ' data-scope="team"' : '') + '>What relevance has learned</button></div>';
        } else if (UI.upsell) {
            note = '<div class="NB-relevance-upsell">' +
                '<div class="NB-relevance-upsell-text">Relevance sorts this list into five groups, from highly relevant to not at all, learning from what you read, save and train.</div>' +
                '<div class="NB-relevance-upsell-actions"><button type="button" class="NB-relevance-button NB-relevance-button-plan" data-action="open-upgrade">Get Premium Archive</button></div></div>';
        }
        // prototype.js: on a team folder the order is the team's view setting; collapsed groups stay personal.
        if (S.screen == 'team') note += '<div class="NB-relevance-order-note NB-relevance-order-team">' + team_icon('team') + '<span>The order of a team folder is set for the whole team. Collapsed groups stay yours.</span></div>';
        if (note) control.insertAdjacentHTML('afterend', note);
        return pop.outerHTML;
    };

    // ======================
    // = Upgrade dialog     =
    // ======================

    // prototype.js: the reader's premium upgrade dialog (reference/premium_upgrade.html) opened the way
    // open_premium_upgrade_modal({ highlight_feature: 'relevance' }) would open it, with a new Pro row.
    var render_upgrade = function () {
        if (!UI.upgrade || !REF.upgrade) return '';
        var container = parse_html(REF.upgrade);
        container.removeAttribute('style');
        container.classList.add('NB-relevance-proto-upgrade');
        container.setAttribute('data-scroll-key', 'upgrade');
        var close = container.querySelector('.simplemodal-close');
        if (close) close.setAttribute('data-action', 'close-modal');
        // prototype.js: the dump was taken on a trial account; ellis already pays for Premium.
        var trial = container.querySelector('.NB-premium-trial-badge');
        if (trial) trial.innerHTML = 'You have <strong>Premium</strong>';
        _.each(container.querySelectorAll('.NB-premium-tier-trial-status, .NB-premium-tier-free-status'), function (el) { el.remove(); });
        var premium_buttons = container.querySelector('.NB-premium-tier-premium .NB-premium-tier-buttons');
        if (premium_buttons) premium_buttons.innerHTML = '<div class="NB-premium-tier-trial-status">Your plan</div>';
        // prototype.js: relevance comes with Premium Archive, highlighted there as the plan this offer is for, and
        // Pro lists it too. The team plans are not in this dialog's dump; they list it the same way.
        _.each([['archive', true], ['pro', false]], function (tier) {
            var list = container.querySelector('.NB-premium-tier-features-' + tier[0]);
            if (!list) return;
            var item = document.createElement('li');
            item.className = 'NB-feature-relevance' + (tier[1] ? ' NB-premium-feature-highlighted' : '');
            item.innerHTML = '<div class="NB-premium-bullet-image"></div>Sort any folder by relevance, with More like this and Less like this';
            list.insertBefore(item, list.children[1]);
        });
        return '<div id="simplemodal-overlay" class="simplemodal-overlay" data-action="close-modal"></div>' + container.outerHTML;
    };

    // ======================
    // = Learned dialog     =
    // ======================

    // prototype.js: the same markup as common/settings_dialog.js make_group and make_row.
    var group = function (title, rows, class_name) {
        return '<div class="NB-preference-group ' + (class_name || '') + '">' + (title ? '<div class="NB-preference-group-title">' + title + '</div>' : '') +
            '<div class="NB-preference-group-rows">' + _.compact(rows).join('') + '</div></div>';
    };
    var row = function (class_name, title, hint, controls) {
        return '<div class="NB-preference ' + class_name + '"><div class="NB-preference-label"><div class="NB-preference-title">' + title + '</div>' +
            (hint ? '<div class="NB-preference-sublabel">' + hint + '</div>' : '') + '</div>' +
            '<div class="NB-preference-options">' + controls + '</div></div>';
    };

    var segmented = function (options, active, action, data) {
        return '<ul class="segmented-control NB-relevance-segmented">' + _.map(options, function (option) {
            return '<li role="button" tabindex="0" class="' + (option[0] == active ? 'NB-active' : '') + '" data-action="' + action + '" data-value="' + option[0] + '"' + (data || '') + '>' + option[1] + '</li>';
        }).join('') + '</ul>';
    };

    var learned_scope = function () { return on_team() ? (UI.learned_scope || S.scope) : 'yours'; };

    // prototype.js: an interest typed in the reader's own words, turned into a neutral topic and a direction the
    // way describe_filter does for AI filters ("no more crypto" becomes crypto, shown less).
    var typed_interest = function (text, scope) {
        var topic = text.replace(/^(no more|less|more|stop showing|i don't want|i want)\s+/i, '');
        var less = /^(no more|less|stop|i don't want)/i.test(text);
        return { scope: scope, item: { id: 'typed', label: topic.charAt(0).toUpperCase() + topic.slice(1), criterion: 'Stories about ' + topic, direction: less ? -1 : 1, strength: 2, manual: true, typed: true,
            understood: less ? topic : null, added_by: scope == 'team' ? viewer().id : null, evidence: { saves: 0, presses: 0, stories: [] } } };
    };

    var render_interest_row = function (item, scope) {
        if (UI.removed[item.id]) {
            return '<div class="NB-preference NB-relevance-interest NB-relevance-interest-removed"><div class="NB-preference-label"><div class="NB-preference-sublabel">Removed <b>' + esc(item.label) + '</b>. <button type="button" class="NB-relevance-link" data-action="restore-interest" data-interest="' + item.id + '">Undo</button></div></div></div>';
        }
        var evidence = item.evidence;
        var source = [];
        if (evidence.saves) source.push(plural(evidence.saves, 'save', 'saves'));
        if (evidence.presses) source.push(plural(evidence.presses, 'press', 'presses'));
        var who = scope == 'team' ? (item.added_by ? 'Added by ' + esc(display_name(item.added_by)) : 'Learned from the team') : (item.manual ? 'You edited this' : 'Learned');
        var meta = '<span class="NB-relevance-interest-meta">' + who + (source.length ? ', from ' + source.join(' and ') : '') +
            ' <button type="button" class="NB-relevance-link" data-action="toggle-evidence" data-interest="' + item.id + '">' + (UI.evidence == item.id ? 'Hide stories' : 'Show stories') + '</button></span>';
        var stories = UI.evidence == item.id ? '<ul class="NB-relevance-evidence">' + _.map(evidence.stories, function (t) { return '<li>' + esc(t) + '</li>'; }).join('') + '</ul>' : '';
        var label = '<div class="NB-preference-title">' + esc(item.label) +
            (item.tentative ? '<span class="NB-relevance-tag">New</span>' : '') + (item.paused ? '<span class="NB-relevance-tag NB-relevance-tag-paused">Paused</span>' : '') +
            (item.typed ? '<span class="NB-relevance-tag">Added</span>' : '') + '</div>' +
            '<div class="NB-preference-sublabel">' + esc(item.criterion) + '</div>' +
            (item.understood ? '<div class="NB-relevance-understood">' + icon('sparkle') + 'Understood as <b>' + esc(item.understood) + '</b>, shown less</div>' : '') +
            meta + stories;
        var controls = '<div class="NB-relevance-interest-controls">' +
            segmented([['1', icon('more') + 'More'], ['-1', icon('less') + 'Less']], String(item.direction), 'interest-direction', ' data-interest="' + item.id + '"') +
            segmented([['1', 'A little'], ['2', 'Some'], ['3', 'A lot']], String(item.strength), 'interest-strength', ' data-interest="' + item.id + '"') +
            '<button type="button" class="NB-relevance-icon-button" data-action="pause-interest" data-interest="' + item.id + '" data-tip="' + (item.paused ? 'Resume' : 'Pause') + '" aria-label="' + (item.paused ? 'Resume' : 'Pause') + '">' + icon(item.paused ? 'play' : 'pause') + '</button>' +
            '<button type="button" class="NB-relevance-icon-button" data-action="remove-interest" data-interest="' + item.id + '" data-tip="Remove" aria-label="Remove">' + icon('trash') + '</button>' +
        '</div>';
        return '<div class="NB-preference NB-relevance-interest' + (item.paused ? ' NB-relevance-interest-paused' : '') + (item.direction < 0 ? ' NB-relevance-interest-less' : '') + '" data-interest="' + item.id + '">' +
            '<div class="NB-preference-label">' + label + '</div><div class="NB-preference-options">' + controls + '</div></div>';
    };

    var render_learned_interests = function (scope) {
        var items = UI.interests[scope];
        var adding = (UI.learned_state || S.state) == 'add';
        var add_row = '<div class="NB-preference NB-relevance-add">' +
            '<div class="NB-preference-label"><div class="NB-preference-title">Add one in your own words</div><div class="NB-preference-sublabel">AI turns it into a topic, the way AI filters do.</div></div>' +
            '<div class="NB-preference-options"><div class="NB-relevance-add-field">' +
                '<input type="text" class="NB-relevance-input" placeholder="For example: no more crypto" value="' + (adding && !UI.added ? 'no more crypto' : '') + '" aria-label="New interest">' +
                '<button type="button" class="NB-modal-submit-button NB-modal-submit-green" data-action="add-interest">Add</button></div></div></div>';
        var cap = (UI.learned_state || S.state) == 'cap' ? '<div class="NB-relevance-cap">' + icon('pause') + '<span>AI matching is resting until December 1. Stories are still ranked from ' + (scope == 'team' ? 'the team\'s' : 'your') + ' reading and training, and from More and Less.</span></div>' : '';
        var rows = _.map(items, function (item) { return render_interest_row(item, scope); });
        if (UI.added && scope == UI.added.scope) rows.push(render_interest_row(UI.added.item, scope));
        return cap + group('Interests', [
            '<div class="NB-preference NB-relevance-intro"><div class="NB-preference-label"><div class="NB-preference-sublabel">' +
                (scope == 'team' ? 'AI writes these from everyone\'s saves, shares and presses on team sites. Anyone on the team can change them, and changes stay.' :
                    'AI writes these from your saves, shares and presses. Change any of them and your changes stay.') + '</div></div></div>'
        ].concat(rows).concat([add_row]));
    };

    var render_learned_votes = function (scope) {
        var votes = UI.votes[scope];
        var row_for = function (vote, index) {
            return '<div class="NB-preference NB-relevance-vote-row' + (vote.value ? '' : ' NB-relevance-vote-cleared') + '">' +
                '<div class="NB-preference-label"><div class="NB-preference-title NB-relevance-vote-title"><img src="' + favicon(vote.site) + '" class="feed_favicon">' + esc(vote.title) + '</div>' +
                '<div class="NB-preference-sublabel">' + esc(D.SITES[vote.site].title) + ' · ' + vote.when + (vote.by ? ' · ' + esc(Display_name(vote.by)) : '') +
                    (vote.expired ? ' · <span class="NB-relevance-tag NB-relevance-tag-quiet">No longer in your feeds</span>' : '') + '</div></div>' +
                '<div class="NB-preference-options"><div class="NB-relevance-interest-controls">' +
                    segmented([['1', icon('more') + 'More like this'], ['-1', icon('less') + 'Less like this']], String(vote.value), 'history-vote', ' data-index="' + index + '"') +
                    '<button type="button" class="NB-relevance-link NB-relevance-clear" data-action="history-clear" data-index="' + index + '"' + (vote.value ? '' : ' disabled') + '>' + (vote.value ? 'Clear' : 'Cleared') + '</button>' +
                '</div></div></div>';
        };
        var recent = _.filter(_.map(votes, function (v, i) { return [v, i]; }), function (p) { return p[1] < 3; });
        var earlier = _.filter(_.map(votes, function (v, i) { return [v, i]; }), function (p) { return p[1] >= 3; });
        return group('This week', _.map(recent, function (p) { return row_for(p[0], p[1]); })) +
            group('Earlier', _.map(earlier, function (p) { return row_for(p[0], p[1]); }).concat(['<div class="NB-preference NB-relevance-more-rows"><button type="button" class="NB-relevance-link" data-action="none">Show 20 older</button></div>']));
    };

    // prototype.js: "What you taught": the viewer's own contributions, each removable. On a team, the team's totals
    // sit above their own rows; reading on team folders always teaches the team, with no switch (owner decision).
    var reading_label = function (seconds) {
        if (seconds < 60) return 'Opened for ' + plural(seconds, 'second', 'seconds');
        return 'Read for ' + plural(Math.round(seconds / 60), 'minute', 'minutes');
    };

    var render_learned_taught = function (scope) {
        var mine = scope == 'team' ? (D.TAUGHT.team[viewer().id] || { saves: [], opened: [], opened_total: 0 }) : D.TAUGHT.yours;
        var presses = _.filter(_.map(UI.votes[scope], function (v, i) { return _.extend({ index: i }, v); }), function (v) {
            return v.value && (scope == 'yours' || v.by == viewer().id);
        });
        var taught_row = function (item, kind_html) {
            if (UI.taught_removed[item.id]) {
                return '<div class="NB-preference NB-relevance-vote-row NB-relevance-vote-cleared"><div class="NB-preference-label"><div class="NB-preference-sublabel">Removed <b>' + esc(item.title) + '</b>. It no longer teaches relevance. <button type="button" class="NB-relevance-link" data-action="taught-restore" data-item="' + item.id + '">Undo</button></div></div><div class="NB-preference-options"></div></div>';
            }
            return '<div class="NB-preference NB-relevance-vote-row">' +
                '<div class="NB-preference-label"><div class="NB-preference-title NB-relevance-vote-title"><img src="' + favicon(item.site) + '" class="feed_favicon">' + esc(item.title) + '</div>' +
                '<div class="NB-preference-sublabel">' + esc(D.SITES[item.site].title) + ' · ' + item.when + '</div></div>' +
                '<div class="NB-preference-options"><div class="NB-relevance-interest-controls">' + kind_html +
                '<button type="button" class="NB-relevance-link NB-relevance-clear" data-action="taught-remove" data-item="' + item.id + '">Remove</button></div></div></div>';
        };
        var press_rows = _.map(presses.slice(0, 3), function (v) {
            return taught_row({ id: 'press-' + v.index, title: v.title, site: v.site, when: v.when },
                '<span class="NB-relevance-vote-tag">' + icon(v.value > 0 ? 'more' : 'less') + vote_label(v.value) + '</span>');
        });
        if (presses.length > 3) press_rows.push('<div class="NB-preference NB-relevance-more-rows"><button type="button" class="NB-relevance-link" data-action="learned-tab" data-tab="votes">All ' + presses.length + ' in More and less</button></div>');
        if (!presses.length) press_rows.push('<div class="NB-preference NB-relevance-more-rows">No presses yet.</div>');
        var save_rows = _.map(mine.saves, function (item) {
            return taught_row(item, '<span class="NB-relevance-tag NB-relevance-tag-quiet">' + item.kind + '</span>');
        });
        var read_rows = _.map(mine.opened, function (item) {
            return taught_row(item, '<span class="NB-relevance-tag NB-relevance-tag-quiet">' + reading_label(item.seconds) + '</span>');
        }).concat(['<div class="NB-preference NB-relevance-more-rows"><button type="button" class="NB-relevance-link" data-action="none">Show all ' + mine.opened_total + '</button></div>']);
        var html = '';
        if (scope == 'team') {
            var totals = D.TAUGHT.team.totals;
            html += '<div class="NB-relevance-readonly">' + icon('info') + '<span>Teammates see your presses by name. Your reading counts only in the team\'s totals, and nobody sees it as yours.</span></div>' +
                group('The team this month', [
                    '<div class="NB-preference NB-relevance-totals"><div class="NB-preference-label"><div class="NB-preference-title">Learned from ' + totals.read + ' stories the team read, ' + totals.saves + ' saves and shares, and ' + totals.presses + ' presses</div>' +
                    '<div class="NB-preference-sublabel">Totals for all 5 of you, on team folders only. Nobody\'s private reading is counted.</div></div><div class="NB-preference-options"></div></div>'
                ]);
        } else {
            html += '<div class="NB-relevance-readonly">' + icon('info') + '<span>Everything you taught relevance on your own folders. Remove anything and it stops counting. A save you remove here stays in Saved Stories.</span></div>';
        }
        var who = scope == 'team' ? 'Your ' : '';
        return html + group(who + (scope == 'team' ? 'presses' : 'Presses'), press_rows) +
            group(scope == 'team' ? 'Your saves and shares on team folders' : 'Saves and shares', save_rows) +
            group(scope == 'team' ? 'Stories you opened on team folders' : 'Stories you opened', read_rows);
    };

    var render_learned_sites = function (scope) {
        var habits = D.SITE_HABITS[scope];
        var site_row = function (habit) {
            var width = Math.round(Math.abs(habit.weight) * 100);
            return '<div class="NB-preference NB-relevance-site-row">' +
                '<div class="NB-preference-label"><div class="NB-preference-title NB-relevance-vote-title"><img src="' + favicon(habit.site) + '" class="feed_favicon">' + esc(D.SITES[habit.site].title) + '</div>' +
                '<div class="NB-preference-sublabel">' + habit.reason + '</div></div>' +
                '<div class="NB-preference-options"><div class="NB-relevance-site-meter NB-relevance-site-meter-' + (habit.weight > 0 ? 'up' : 'down') + '" title="' + (habit.weight > 0 ? 'Ranks up' : 'Ranks down') + '"><span style="width: ' + width + '%"></span></div></div></div>';
        };
        return '<div class="NB-relevance-readonly">' + icon('info') + '<span>Read only. Relevance works these out from the last 30 days of ' + (scope == 'team' ? 'the team\'s ' : 'your ') + 'reading. To change a site for good, train it.</span></div>' +
            group('Ranked up', _.map(habits.up, site_row)) + group('Ranked down', _.map(habits.down, site_row));
    };

    var render_learned = function () {
        if (!UI.learned) return '';
        var scope = learned_scope();
        var tab = UI.learned_tab || S.tab || 'interests';
        var state = UI.learned_state || (S.screen == 'learned' ? S.state : '');
        var tabs = [['interests', 'Interests'], ['votes', 'More and less'], ['taught', 'What you taught'], ['sites', 'Sites']];
        var tab_html = _.map(tabs, function (t) {
            return '<div role="tab" tabindex="0" data-action="learned-tab" data-tab="' + t[0] + '" class="NB-modal-tab NB-modal-tab-' + t[0] + (t[0] == tab ? ' NB-active' : '') + '">' + t[1] + '</div>';
        }).join('');
        var status = UI.status ? '<div role="status" class="NB-preferences-status NB-visible NB-saved">Saved</div>' : '<div role="status" class="NB-preferences-status"></div>';
        var scope_switch = on_team() ? '<div class="NB-relevance-scope">' +
            segmented([['yours', 'Yours'], ['team', team_icon('team') + D.TEAM.name]], scope, 'learned-scope') +
            '<span class="NB-relevance-scope-note">' + (scope == 'team' ? 'Ranks the team\'s folders, one order for all 5 of you. Anyone on the team teaches it.' : 'Ranks your own folders, from your reading alone.') + '</span></div>' : '';
        var body = tab == 'votes' ? render_learned_votes(scope) : (tab == 'sites' ? render_learned_sites(scope) : (tab == 'taught' ? render_learned_taught(scope) : render_learned_interests(scope)));
        var interests_count = _.filter(UI.interests[scope], function (i) { return !UI.removed[i.id]; }).length;
        var votes_count = _.filter(UI.votes[scope], function (v) { return v.value; }).length;
        var footer = state == 'reset' ?
            '<div class="NB-relevance-footer NB-relevance-footer-confirm">' + icon('warning') + '<span>Clear ' + plural(votes_count, 'press', 'presses') + ' and ' + plural(interests_count, 'interest', 'interests') + (scope == 'team' ? ' for the whole team' : '') + '? Training, saves and reading stay.</span>' +
                '<button type="button" class="NB-modal-submit-button NB-modal-submit-red" data-action="reset-confirm">Reset</button><button type="button" class="NB-modal-submit-button NB-modal-submit-grey" data-action="reset-cancel">Cancel</button></div>' :
            '<div class="NB-relevance-footer"><button type="button" class="NB-relevance-link NB-relevance-reset" data-action="reset-ask">' + icon('undo') + 'Reset ' + (scope == 'team' ? 'the team\'s ' : '') + 'relevance</button>' +
                '<span class="NB-relevance-footer-note">Resetting clears presses and interests, never training.</span></div>';
        return '<div id="simplemodal-overlay" class="simplemodal-overlay" data-action="close-modal"></div>' +
            '<div id="simplemodal-container" role="dialog" aria-modal="true" class="simplemodal-container NB-relevance-proto-learned" data-scroll-key="learned:' + tab + ':' + scope + '" style="width: 920px; border-radius: 6px;">' +
                '<a class="modalCloseImg simplemodal-close" title="Close" role="button" data-action="close-modal"></a>' +
                '<div tabindex="-1" class="simplemodal-wrap" style="height: 100%; outline: 0px; width: 100%; overflow: visible;">' +
                    '<div class="NB-modal-preferences NB-modal-relevance NB-modal simplemodal-data" id="simplemodal-data">' +
                        '<div class="NB-modal-tabs">' + status + tab_html + '</div>' +
                        '<h2 class="NB-modal-title">' + icon('sort', 'NB-relevance-modal-icon') + 'What relevance has learned</h2>' +
                        '<div class="NB-relevance-modal-body"><div class="NB-tab NB-tab-' + tab + ' NB-active">' + scope_switch + body + '</div></div>' +
                        footer +
                    '</div>' +
                '</div>' +
            '</div>';
    };

    // ======================
    // = Header comparison  =
    // ======================

    // prototype.js: screen 3's comparison board: every look, every tier, in the current theme.
    var render_compare = function () {
        var looks = [['chevron', 'Chevrons', 'The design document\'s neutral glyphs.'], ['scale', 'Scale', '+2 to −2, as the owner put it.'], ['signal', 'Signal', 'Four bars, filled by how relevant. Recommended.']];
        var counts = { '2': 5, '1': 6, '0': 6, '-1': 5, '-2': 5 };
        return '<div class="NB-relevance-compare">' + _.map(looks, function (look) {
            return '<div class="NB-relevance-compare-column"><div class="NB-relevance-compare-title">' + look[1] + '</div><div class="NB-relevance-compare-note">' + look[2] + '</div>' +
                '<div class="NB-relevance-compare-headers">' + _.map(D.TIERS, function (tier, i) {
                    var header = render_tier_header({ tier: tier, unread: counts[tier.value], hidden: tier.value == -2 ? 3 : 0 }, 'compare', look[0], { static: true });
                    if (i == 4) header = header.replace('NB-relevance-tier-header ', 'NB-relevance-tier-header NB-collapsed ');
                    return header;
                }).join('') + '</div></div>';
        }).join('') + '</div>';
    };

    // ======================
    // = Phone              =
    // ======================

    // prototype.js: screen 10 shows the phone layout in a 390 by 844 frame: the same page with ?frame=phone,
    // which turns on body.NB-mobile so css/reader/mobile.css lays it out as the reader does on a phone.
    var render_phone_stage = function () {
        var query = _.compact(_.map(DEFAULTS, function (value, key) {
            if (key == 'screen' || key == 'frame') return null;
            return S[key] != value ? key + '=' + encodeURIComponent(S[key]) : null;
        }));
        query.push('frame=phone');
        var notes = {
            list: 'Tier headers run full width and stick while their stories scroll, with 44 pixel targets. Tap a header to collapse it.',
            sheet: 'No hover on a phone: a long press on a row opens the reader\'s story sheet, with More and Less and Why it\'s here.',
            sort: 'The sort control is the feed options sheet. Relevance is the third segment.',
            story: 'The open story has More and Less beside Train, Save and Share.',
            moved: 'After a press the toast sits above the bottom of the screen, clear of the thumb, with Undo.'
        };
        return '<div class="NB-relevance-phone-stage"><div class="NB-relevance-phone-device"><iframe class="NB-relevance-phone-frame" src="index.html?' + query.join('&') + '#phone" title="Phone layout"></iframe></div>' +
            '<div class="NB-relevance-phone-notes"><div class="NB-relevance-phone-notes-title">Phone, 390 by 844</div><p>' + notes[S.state] + '</p>' +
            '<p class="NB-relevance-phone-notes-quiet">Design: ' + (S.design == 'arrows' ? 'Arrows' : 'Toolbar') + '. Switch it on screen 4.</p></div></div>';
    };

    var render_phone = function () {
        var ctx = list_context();
        var body = document.body.classList;
        var story_open = S.state == 'story';
        body.add('NB-mobile', 'NB-narrow-content', 'NB-extra-narrow-content', 'NB-narrow', 'NB-show-reader');
        body.toggle('NB-mobile-screen-is-titles', !story_open);
        body.toggle('NB-mobile-screen-is-story', story_open);
        body.toggle('NB-mobile-sheet-open', S.state == 'sheet' || S.state == 'sort');
        var titles = '<div class="right-pane ui-layout-pane ui-layout-pane-center NB-mobile-screen NB-story-pane-west ui-layout-container NB-mobile-pos-center NB-mobile-layout-page">' +
            '<div class="NB-mobile-bar NB-mobile-titles-bar"><div role="button" class="NB-mobile-bar-back"><div class="NB-mobile-bar-back-icon"></div><div class="NB-mobile-bar-back-label">Feeds</div></div>' +
                '<div class="NB-mobile-bar-title"><span class="NB-mobile-bar-favicon"><img src="/media/img/icons/nouns/folder-open.svg" class="feed_favicon"></span><span dir="auto" class="NB-mobile-bar-title-text">' + esc(ctx.title) + '</span></div>' +
                '<div class="NB-mobile-bar-actions"><div role="button" aria-label="Mark as read" class="NB-mobile-bar-button NB-mobile-mark-read"><div class="NB-mobile-icon NB-mobile-icon-markread"></div></div><div role="button" class="NB-mobile-bar-button NB-mobile-layout-toggle" aria-label="Layout"><div class="NB-mobile-icon NB-mobile-icon-layout-page"></div></div></div></div>' +
            render_feedbar(ctx).replace('height: 36px', 'height: 26px') +
            '<div class="content-pane ui-layout-pane ui-layout-pane-center ui-layout-container" style="position: absolute; margin: 0px; inset: 55px 0px 37px; z-index: 0; display: block; overflow: hidden;">' +
                '<div id="story_titles" class="right-north ui-layout-pane ui-layout-pane-center NB-narrow-content NB-extra-narrow-content NB-narrow NB-layout-list" style="position: absolute; margin: 0px; inset: 0px; z-index: 0; display: block; overflow-y: auto;">' +
                    render_story_list(ctx) + '</div>' + render_toast() +
            '</div></div>';
        var story = '';
        if (story_open) {
            story = '<div class="NB-mobile-story-screen NB-mobile-screen NB-mobile-pos-center">' +
                '<div class="NB-mobile-bar NB-mobile-story-bar"><div role="button" class="NB-mobile-bar-back"><div class="NB-mobile-bar-back-icon"></div></div>' +
                    '<div class="NB-mobile-bar-title"><div class="NB-mobile-segmented NB-mobile-story-views"><div data-view="feed" role="button" class="NB-mobile-segmented-option NB-mobile-story-view-option NB-active">Feed</div><div data-view="text" role="button" class="NB-mobile-segmented-option NB-mobile-story-view-option">Text</div><div data-view="story" role="button" class="NB-mobile-segmented-option NB-mobile-story-view-option">Story</div></div></div>' +
                    '<div class="NB-mobile-bar-actions"><div role="button" class="NB-mobile-bar-button NB-mobile-story-options"><div class="NB-mobile-icon NB-mobile-icon-options"></div></div></div></div>' +
                '<div class="NB-mobile-story-pager NB-relevance-phone-pager"><div class="NB-feed-story-view NB-narrow-content"><div class="NB-feed-stories-container"><ul class="NB-feed-stories NB-feed-view-feed">' + render_open_story() + '</ul></div></div></div>' +
            '</div>';
        }
        var sheet = '';
        if (S.state == 'sheet') {
            UI.menu = UI.menu || 'l1';
            sheet = render_row_menu().replace('class="NB-menu-manage-container', 'style="display: block; opacity: 1;" class="NB-menu-manage-container NB-mobile-sheet');
        }
        if (S.state == 'sort') { UI.popover = true; sheet = render_popover(); }
        return '<div class="NB-layout ui-layout-container NB-view-river" style="overflow: hidden;">' + titles + '</div>' + story + '<div class="NB-mobile-sheet-shade" data-action="close-sheet"></div>' + sheet;
    };

    // =================
    // = Chrome        =
    // =================

    var proto_group = function (key, options, current) {
        return '<div class="NB-proto-group">' + _.map(options, function (option) {
            return '<button type="button" data-proto="' + key + '" data-value="' + option[0] + '" class="' + (option[0] == current ? 'NB-active' : '') + '"' + (option[2] ? ' title="' + option[2] + '"' : '') + '>' + option[1] + '</button>';
        }).join('') + '</div>';
    };

    var REC = '<span class="NB-proto-rec" title="Recommended">★</span>';

    var STATE_NAMES = {
        sort: { newest: 'Newest first', relevance: 'Relevance chosen', plan: 'Premium', 'plan-chosen': 'Premium, chose it', 'plan-upgrade': 'Get Premium Archive' },
        list: { top: 'Top', scrolled: 'Scrolled, header stuck', end: 'Unread only in collapsed groups' },
        headers: { list: 'In the list, four collapsed', compare: 'All looks side by side' },
        moreless: { hover: 'Hover', focus: 'Keyboard focus', pressed: 'Pressing', moved: 'After a press', 'switch': 'Switched', cleared: 'Cleared', rescue: 'More on a hidden story', failed: 'Failed save', story: 'Open story', menu: 'Row menu' },
        why: { popover: 'Popover' },
        learned: { interests: 'As is', add: 'Typing one', added: 'Added', reset: 'Reset', cap: 'At the AI cap' },
        team: { list: 'The list', sort: 'Sort control', why: 'Why, naming a teammate', learned: 'Team and Yours' },
        river: { list: 'The list', why: 'Why on a team story' },
        empty: { first: 'First time', nothing: 'Nothing learned', ranking: 'Ranking', ranked: 'Ready to sort again', done: 'Nothing unread' },
        phone: { list: 'List', sheet: 'Long press', sort: 'Sort sheet', story: 'Open story', moved: 'After a press' }
    };

    var render_chrome = function () {
        var screens = proto_group('screen', _.map(SCREENS, function (screen, i) {
            return [screen.id, '<span class="NB-proto-num">' + (i + 1) + '</span>' + screen.title];
        }), S.screen);
        var context = [];
        var note = '';
        var states = function (label) {
            context.push('<span class="NB-proto-label">' + (label || 'State') + '</span>' + proto_group('state', _.map(STATES[S.screen], function (st) {
                return [st, STATE_NAMES[S.screen][st]];
            }), S.state));
        };
        if (S.screen == 'sort') {
            states();
            note = viewer().has_plan ? 'Click Relevance, or the link under it.' : 'ellis has Premium. Click Relevance: the order stays Newest first.';
        } else if (S.screen == 'list') {
            states('View');
            context.push('<span class="NB-proto-label">Layout</span>' + proto_group('layout', [['split', 'Split'], ['list', 'List']], S.layout));
            context.push('<span class="NB-proto-label">Not at all relevant</span>' + proto_group('bottom', [['open', 'Starts open'], ['closed', 'Starts collapsed']], S.bottom));
            context.push('<span class="NB-proto-label">Slider</span>' + proto_group('focus', [['0', 'Unread'], ['1', 'Focus']], S.focus));
            note = S.focus == '1' ? 'At Focus the list still shows all five tiers.' : 'Click a header to collapse it. Remembered per folder.';
        } else if (S.screen == 'headers') {
            states('View');
            context.push('<span class="NB-proto-label">Look</span>' + proto_group('look', [['chevron', 'Chevrons'], ['scale', 'Scale +2 to −2'], ['signal', 'Signal' + REC]], S.look));
            context.push('<span class="NB-proto-label">Layout</span>' + proto_group('layout', [['split', 'Split'], ['list', 'List']], S.layout));
        } else if (S.screen == 'moreless') {
            context.push('<span class="NB-proto-label">Design</span>' + proto_group('design', [['arrows', 'Arrows' + REC], ['toolbar', 'Toolbar']], S.design));
            states();
            context.push('<span class="NB-proto-label">After a press</span>' + proto_group('move', [['animate', 'Stories move' + REC], ['still', 'Nothing moves']], S.move));
            context.push(proto_group('fail', [['0', 'Saves work'], ['1', 'Saves fail']], S.fail));
        } else if (S.screen == 'why') {
            context.push('<span class="NB-proto-label">Story in</span>' + proto_group('tier', _.map(D.TIERS, function (t) { return [String(t.value), t.label]; }), S.tier));
            note = 'Also from any row menu, and from the tier name in the open story.';
        } else if (S.screen == 'learned') {
            context.push('<span class="NB-proto-label">Tab</span>' + proto_group('tab', [['interests', 'Interests'], ['votes', 'More and less'], ['taught', 'What you taught'], ['sites', 'Sites']], S.tab));
            states();
            if (on_team()) context.push('<span class="NB-proto-label">For</span>' + proto_group('scope', [['yours', 'Yours'], ['team', 'Team']], S.scope));
        } else if (S.screen == 'team') {
            states();
            note = S.as == 'priya' ? 'priya is a teammate: the same order as maya sees.' : 'maya owns Harbor Dispatch.';
        } else if (S.screen == 'river') {
            states();
            context.push('<span class="NB-proto-label">Team stories</span>' + proto_group('mark', [['team', 'Corner mark' + REC], ['none', 'No mark']], S.mark));
            note = 'Each story is ranked by its own site\'s taste. Tiers mean the same in both.';
        } else if (S.screen == 'empty') {
            states();
        } else if (S.screen == 'phone') {
            states();
            context.push('<span class="NB-proto-label">Design</span>' + proto_group('design', [['arrows', 'Arrows' + REC], ['toolbar', 'Toolbar']], S.design));
        }
        var viewers = _.map(D.VIEWERS, function (v) { return [v.id, { ellis: 'ellis, Premium', casey: 'casey, no team' }[v.id] || v.id]; });
        return '<div class="NB-proto-row">' +
                '<div class="NB-proto-name">Relevance<span>Prototype</span></div>' + screens +
                '<div class="NB-proto-spacer"></div>' +
                proto_group('theme', [['light', 'Light'], ['sepia', 'Warm'], ['gray', 'Gray'], ['dark', 'Dark']], S.theme) +
                proto_group('as', viewers, S.as) +
            '</div>' +
            '<div class="NB-proto-row">' + context.join('') + '<span class="NB-proto-note">' + note + '</span></div>';
    };

    // =================
    // = Drawing       =
    // =================

    var apply_theme = function () {
        var body = document.body.classList;
        body.toggle('NB-intelligence-positive', focus_on());
        body.toggle('NB-intelligence-neutral', !focus_on());
        body.toggle('NB-dark', S.theme == 'dark' || S.theme == 'gray');
        body.toggle('NB-gray', S.theme == 'gray');
        body.toggle('NB-sepia', S.theme == 'sepia');
        body.toggle('NB-team-mark-band', true);
        body.toggle('NB-relevance-design-arrows', S.design == 'arrows');
        body.toggle('NB-relevance-design-toolbar', S.design == 'toolbar');
        body.toggle('NB-relevance-phone', S.frame == 'phone');
    };

    // prototype.js: puts each screen's deep link state into UI before drawing.
    var apply_state = function () {
        reset_store();
        var keep_collapsed = UI.collapsed;
        reset_ui();
        UI.collapsed = S.screen == 'list' || S.screen == 'headers' || !keep_collapsed ? {} : keep_collapsed;
        // prototype.js: screen 3 starts with four tiers collapsed, so every header shows at once in the list, and
        // Not at all relevant open under them.
        if (S.screen == 'headers') UI.collapsed.local = { '2': true, '1': true, '0': true, '-1': true };
        if (S.screen == 'sort') {
            UI.popover = true;
            if (S.state == 'plan-chosen') UI.upsell = true;
            if (S.state == 'plan-upgrade') { UI.upgrade = true; UI.popover = false; }
        } else if (S.screen == 'list' && S.state == 'end') {
            // prototype.js: the reader has read down to the end; what is left unread sits in collapsed tiers.
            UI.collapsed.local = { '-1': true, '-2': true };
            _.each(D.LOCAL, function (story) { if (story.tier >= 0) STORY[story.id].read = true; });
        } else if (S.screen == 'moreless') {
            if (S.state == 'hover') UI.hover = 'l1';
            if (S.state == 'focus') { UI.focus = 'l1:1'; UI.hover = null; }
            if (S.state == 'pressed') { UI.hover = 'l1'; UI.pressing = 'l1:1'; }
            if (S.state == 'moved') { press('l1', 1, { silent: true, no_redraw: true }); UI.recent = S.move == 'animate' ? _.pluck(STORY.l1.moved, 0) : []; }
            if (S.state == 'switch') { press('l1', 1, { silent: true, no_redraw: true }); press('l1', -1, { silent: true, no_redraw: true }); UI.recent = _.pluck(STORY.l1.moved, 0); }
            if (S.state == 'cleared') { press('l1', 1, { silent: true, no_redraw: true }); press('l1', 1, { silent: true, no_redraw: true }); }
            if (S.state == 'rescue') { press('x3', 1, { silent: true, no_redraw: true }); }
            if (S.state == 'failed') { UI.hover = 'l1'; UI.toast = { kind: 'failed', text: 'Couldn\'t save. Try again.', action: true, retry: ['l1', 1], pinned: true }; }
            if (S.state == 'menu') UI.menu = 'l1';
            if (S.state == 'story') STORY.h1.vote = 1;
        } else if (S.screen == 'why') {
            UI.why = { '2': 'h2', '1': 'l5', '0': 'n2', '-1': 's1', '-2': 'x3' }[S.tier];
        } else if (S.screen == 'learned') {
            UI.learned = true;
            if (S.state == 'add') UI.learned_state = 'add';
            if (S.state == 'added') { UI.added = typed_interest('no more crypto', learned_scope()); UI.learned_state = 'added'; }
            if (S.state == 'reset') UI.learned_state = 'reset';
        } else if (S.screen == 'team') {
            if (S.state == 'sort') UI.popover = true;
            if (S.state == 'why') UI.why = 'c1';
            if (S.state == 'learned') { UI.learned = true; UI.learned_scope = 'team'; }
        } else if (S.screen == 'river') {
            if (S.state == 'why') UI.why = 'c1';
        } else if (S.screen == 'phone' && S.frame == 'phone') {
            if (S.state == 'moved') { press('l1', 1, { silent: true, no_redraw: true }); UI.recent = _.pluck(STORY.l1.moved, 0); }
            if (S.state == 'story') STORY.h1.vote = 1;
        }
    };

    var render = function () {
        hide_tip();
        apply_theme();
        if (S.frame == 'phone') {
            document.querySelector('.NB-proto-chrome').innerHTML = '';
            document.querySelector('.NB-proto-frame').innerHTML = render_phone();
            after_render();
            return;
        }
        document.querySelector('.NB-proto-chrome').innerHTML = render_chrome();
        var frame = document.querySelector('.NB-proto-frame');
        if (S.screen == 'phone') {
            frame.innerHTML = render_phone_stage();
            write_url();
            return;
        }
        var reader = '<div class="NB-layout ui-layout-container NB-view-river" style="overflow: hidden;">' + render_left_pane() + render_right_pane() + '</div>';
        if (S.screen == 'headers' && S.state == 'compare') reader += '<div class="NB-relevance-compare-overlay">' + render_compare() + '</div>';
        frame.innerHTML = reader + render_row_menu() + render_why() + render_popover() + render_learned() + render_upgrade();
        after_render();
        write_url();
    };

    // prototype.js: redraws only the story list and open story, keeping the scroll, and slides the rows that
    // changed tier from where they were to where they are now.
    var redraw = function (done, options) {
        options = options || {};
        var titles = document.getElementById('story_titles');
        if (!titles) { render(); if (done) done(); return; }
        var first = {};
        _.each(titles.querySelectorAll('.NB-story-title-container[data-story]'), function (el) {
            first[el.getAttribute('data-story')] = el.getBoundingClientRect().top;
        });
        var counts = {};
        _.each(titles.querySelectorAll('.NB-relevance-tier-count'), function (el) {
            counts[el.closest('.NB-relevance-tier-header').getAttribute('data-tier')] = el.textContent;
        });
        var scroll = titles.scrollTop;
        var ctx = list_context();
        titles.innerHTML = render_story_list(ctx);
        titles.scrollTop = scroll;
        var pane = document.querySelector('.NB-feed-stories');
        if (pane) pane.innerHTML = render_open_story();
        var content = titles.parentNode;
        var old_toast = content.querySelector('.NB-relevance-toast');
        if (old_toast) old_toast.remove();
        if (UI.toast) content.insertAdjacentHTML('beforeend', render_toast());
        if (UI.toast) UI.toast.fresh = false;
        var menu = document.querySelector('.NB-relevance-proto-menu');
        if (menu) { menu.outerHTML = render_row_menu(); place_menu(); }
        var why = document.querySelector('.NB-relevance-why');
        if (why) { why.outerHTML = render_why(); place_why(); }
        _.each(options.moved || [], function (id) {
            var el = titles.querySelector('.NB-story-title-container[data-story="' + id + '"]');
            if (!el) return;
            var last = el.getBoundingClientRect().top;
            var delta = first[id] !== undefined ? first[id] - last : 0;
            el.classList.add('NB-relevance-moved');
            if (!delta || el.offsetParent === null) return;
            // prototype.js: a moving row slides over the rows it passes and under the sticky tier headers.
            el.style.position = 'relative';
            el.style.zIndex = '4';
            el.style.transform = 'translateY(' + delta + 'px)';
            el.style.transition = 'none';
            el.getBoundingClientRect();
            el.style.transition = 'transform 460ms cubic-bezier(0.2, 0, 0, 1)';
            el.style.transform = '';
            setTimeout(function () { el.style.transition = ''; el.style.zIndex = ''; el.style.position = ''; }, 500);
        });
        _.each(titles.querySelectorAll('.NB-relevance-tier-count'), function (el) {
            var tier = el.closest('.NB-relevance-tier-header').getAttribute('data-tier');
            if (counts[tier] !== undefined && counts[tier] != el.textContent) el.classList.add('NB-relevance-count-bump');
        });
        if (done) done();
    };

    // prototype.js: where an element sits inside a scrolling container, whatever its offsetParent.
    var offset_in = function (el, container) {
        return el.getBoundingClientRect().top - container.getBoundingClientRect().top + container.scrollTop;
    };

    var after_render = function () {
        var titles = document.getElementById('story_titles');
        if (titles && S.screen == 'list' && S.state == 'scrolled') {
            var tier = titles.querySelector('.NB-relevance-tier[data-tier="1"]');
            if (tier) titles.scrollTop = offset_in(tier, titles) + 150;
        }
        if (titles && UI.recent) {
            _.each(UI.recent, function (id) {
                var el = titles.querySelector('.NB-story-title-container[data-story="' + id + '"]');
                if (el) el.classList.add('NB-relevance-moved', 'NB-relevance-moved-still');
            });
            UI.recent = null;
        }
        if (titles && S.screen == 'moreless' && _.contains(['moved', 'switch', 'cleared', 'failed', 'hover', 'focus', 'pressed', 'menu'], S.state)) {
            // prototype.js: after a press, the end of Highly relevant (where two stories landed) shows above
            // the pressed row.
            var row = titles.querySelector('.NB-story-title-container[data-story="l1"]');
            var lift = _.contains(['moved', 'switch', 'cleared'], S.state) ? 330 : 140;
            if (row) titles.scrollTop = Math.max(0, offset_in(row, titles) - lift);
        }
        if (titles && ((S.screen == 'moreless' && S.state == 'rescue') || (S.screen == 'list' && S.state == 'end'))) titles.scrollTop = titles.scrollHeight;
        if (titles && (S.screen == 'why' || (S.screen == 'river' && UI.why) || (S.screen == 'team' && UI.why))) {
            var target = titles.querySelector('.NB-story-title-container[data-story="' + UI.why + '"]');
            if (target) titles.scrollTop = Math.max(0, offset_in(target, titles) - 160);
        }
        if (S.frame == 'phone' && titles && S.state == 'moved') {
            var phone_row = titles.querySelector('.NB-story-title-container[data-story="l1"]');
            if (phone_row) titles.scrollTop = Math.max(0, offset_in(phone_row, titles) - 120);
        }
        place_menu();
        place_why();
        place_popover();
        place_modal();
        var focused = document.querySelector('.NB-relevance-vote-button.NB-focus, .NB-relevance-toolbar-button.NB-focus');
        if (focused) focused.focus({ preventScroll: true });
    };

    // prototype.js: the row menu opens under the row's manage icon, or above it with its items turned over when
    // there is no room below, as reader.js show_manage_menu does.
    var place_menu = function () {
        var menu = document.querySelector('.NB-relevance-proto-menu');
        if (!menu) return;
        if (S.frame == 'phone') return;
        var row = document.querySelector('.NB-story-title-container[data-story="' + UI.menu + '"] .NB-story-title');
        if (!row) { menu.remove(); return; }
        var frame = document.querySelector('.NB-proto-frame').getBoundingClientRect();
        // prototype.js: the manage icon sits in the row's left gutter, beside the unread dot.
        var row_rect = row.getBoundingClientRect();
        var rect = { left: row_rect.left + 40, top: row_rect.top + 12, bottom: row_rect.top + 34 };
        var anchor = row;
        menu.style.position = 'absolute';
        menu.style.display = 'block';
        menu.style.opacity = '1';
        menu.style.left = Math.max(4, rect.left - frame.left - 6) + 'px';
        var height = menu.offsetHeight;
        if (rect.bottom - frame.top + height > frame.height - 8) {
            menu.classList.add('NB-inverse');
            var list = menu.querySelector('.NB-menu-manage');
            _.each(_.toArray(list.children).reverse(), function (item) { list.appendChild(item); });
            menu.style.top = Math.max(4, rect.top - frame.top - height) + 'px';
            menu.style.borderRadius = '0px 8px 8px 0px';
        } else {
            menu.style.top = (rect.bottom - frame.top) + 'px';
            menu.style.borderRadius = '0px 8px 0px 0px';
        }
        anchor.classList.add('NB-showing-menu');
    };

    // prototype.js: the Why popover sits beside its row, over the story pane, with its arrow on the row.
    var place_why = function () {
        var why = document.querySelector('.NB-relevance-why');
        if (!why) return;
        var row = document.querySelector('.NB-story-title-container[data-story="' + UI.why + '"] .NB-story-title');
        var frame = document.querySelector('.NB-proto-frame').getBoundingClientRect();
        if (!row) {
            var tier_button = document.querySelector('.NB-relevance-story-tier-button');
            row = tier_button;
            if (!row) return;
        }
        var rect = row.getBoundingClientRect();
        var list_layout = !!document.querySelector('#story_titles.NB-layout-list');
        var height = why.offsetHeight;
        var top, left;
        if (list_layout || row.classList.contains('NB-relevance-story-tier-button')) {
            left = Math.min(rect.left - frame.left + 40, frame.width - why.offsetWidth - 16);
            top = rect.bottom - frame.top + 10;
            why.classList.add('NB-relevance-why-below');
            why.querySelector('.NB-relevance-why-arrow').style.left = Math.max(16, rect.left - frame.left + 60 - left) + 'px';
        } else {
            left = rect.right - frame.left + 12;
            top = Math.max(12, Math.min(rect.top - frame.top + rect.height / 2 - 40, frame.height - height - 12));
            why.querySelector('.NB-relevance-why-arrow').style.top = (rect.top - frame.top + rect.height / 2 - top - 8) + 'px';
        }
        why.style.left = left + 'px';
        why.style.top = top + 'px';
    };

    var place_popover = function () {
        var pop = document.querySelector('.NB-relevance-proto-popover');
        if (!pop || S.frame == 'phone') return;
        var anchor = document.querySelector('.NB-feedbar-options');
        var frame = document.querySelector('.NB-proto-frame').getBoundingClientRect();
        var rect = anchor.getBoundingClientRect();
        var width = 354;
        pop.style.position = 'absolute';
        pop.style.width = width + 'px';
        pop.style.display = 'block';
        var left = Math.min(rect.left - frame.left + rect.width / 2 - width + 48, frame.width - width - 8);
        pop.style.left = left + 'px';
        pop.style.top = (rect.bottom - frame.top + 10) + 'px';
        var arrow = pop.querySelector('.arrow');
        if (arrow) arrow.style.left = (rect.left - frame.left + rect.width / 2 - left) + 'px';
        var content = pop.querySelector('.popover-content');
        if (content) content.style.maxHeight = (frame.height - (rect.bottom - frame.top) - 40) + 'px';
    };

    var place_modal = function () {
        var container = document.getElementById('simplemodal-container');
        if (!container || S.frame == 'phone') return;
        var frame = document.querySelector('.NB-proto-frame');
        var upgrade = container.classList.contains('NB-relevance-proto-upgrade');
        var width = Math.min(upgrade ? 1050 : 920, frame.clientWidth - 48);
        var height = Math.min(upgrade ? 820 : 720, frame.clientHeight - 48);
        container.style.position = 'absolute';
        container.style.width = width + 'px';
        container.style.height = height + 'px';
        container.style.left = Math.round((frame.clientWidth - width) / 2) + 'px';
        container.style.top = Math.round((frame.clientHeight - height) / 2) + 'px';
        if (upgrade) {
            var wrap = container.querySelector('.simplemodal-wrap');
            wrap.style.overflow = 'auto';
            return;
        }
        var body = container.querySelector('.NB-relevance-modal-body');
        var footer = container.querySelector('.NB-relevance-footer');
        if (body) {
            var top = body.getBoundingClientRect().top - container.getBoundingClientRect().top;
            body.style.height = (height - top - (footer ? footer.offsetHeight : 0) - 2) + 'px';
            body.scrollTop = UI.modal_scroll || 0;
        }
    };

    // =================
    // = Tooltips      =
    // =================

    // prototype.js: reader_utils.js show_tip, the one instant tooltip the reader moves between elements.
    var show_tip = function (target) {
        var tip = document.querySelector('.NB-tip');
        if (!tip) {
            tip = document.createElement('div');
            tip.className = 'NB-tip';
            tip.setAttribute('role', 'tooltip');
            tip.innerHTML = '<div class="NB-tip-text"></div><div class="NB-tip-arrow"></div>';
            document.body.appendChild(tip);
        }
        var rect = target.getBoundingClientRect();
        var key = target.getAttribute('data-key');
        tip.querySelector('.NB-tip-text').innerHTML = esc(target.getAttribute('data-tip')) + (key ? ' <span class="NB-relevance-tip-key">' + key + '</span>' : '');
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

    var hide_tip = function () {
        var tip = document.querySelector('.NB-tip');
        if (tip) tip.classList.remove('NB-visible');
    };

    // =================
    // = Events        =
    // =================

    var saved = function () {
        UI.status = 'saved';
        clearTimeout(UI.status_timer);
        UI.status_timer = setTimeout(function () {
            UI.status = null;
            var pill = document.querySelector('.NB-preferences-status');
            if (pill) pill.classList.remove('NB-visible');
        }, 2400);
    };

    var goto_screen = function (screen, extra) {
        S.screen = screen;
        _.extend(S, extra || {});
        if (!extra || !extra.state) S.state = default_state();
        apply_state();
        render();
    };

    // prototype.js: the learned dialog opens over wherever the person is, and Esc or a click outside puts them
    // back exactly there.
    var open_learned = function (scope) {
        UI.back = { screen: S.screen, state: S.state, why: UI.why, popover: UI.popover };
        UI.why = null;
        UI.popover = false;
        UI.menu = null;
        UI.learned = true;
        UI.learned_tab = 'interests';
        UI.learned_scope = scope || (S.screen == 'team' ? 'team' : 'yours');
        UI.modal_scroll = 0;
        render();
    };

    var close_learned = function () {
        if (S.screen == 'learned') { UI.learned = false; UI.learned_state = ''; goto_screen('list'); return; }
        UI.learned = false;
        UI.learned_state = '';
        if (UI.back) {
            UI.why = UI.back.why;
            UI.popover = UI.back.popover;
            UI.back = null;
        }
        if (S.screen == 'team' && S.state == 'learned') S.state = 'list';
        render();
    };

    var close_all = function () {
        if (S.frame == 'phone' && (S.state == 'sheet' || S.state == 'sort')) {
            S.state = 'list';
            UI.menu = null;
            UI.popover = false;
            render();
            return true;
        }
        if (UI.learned) { close_learned(); return true; }
        if (UI.upgrade) {
            UI.upgrade = false;
            if (S.screen == 'sort' && _.contains(['plan-chosen', 'plan-upgrade'], S.state)) S.state = 'plan-chosen';
            UI.popover = S.screen == 'sort';
            UI.upsell = S.screen == 'sort' && S.state == 'plan-chosen';
            render();
            return true;
        }
        if (UI.why) { UI.why = null; if (S.screen == 'team' || S.screen == 'river') S.state = 'list'; render(); return true; }
        if (UI.menu) { UI.menu = null; if (S.screen == 'moreless' && S.state == 'menu') S.state = 'hover'; render(); return true; }
        if (UI.upsell) { UI.upsell = false; if (S.state == 'plan-chosen') S.state = 'plan'; render(); return true; }
        if (UI.popover) { UI.popover = false; if (S.screen == 'team' && S.state == 'sort') S.state = 'list'; render(); return true; }
        return false;
    };

    var toggle_tier = function (value) {
        var ctx = list_context();
        var state = collapsed(ctx.key);
        state[value] = !state[value];
        var tier = document.querySelector('.NB-relevance-tier[data-tier="' + value + '"]');
        var header = tier && tier.querySelector('.NB-relevance-tier-header');
        if (!tier) { render(); return; }
        tier.classList.toggle('NB-collapsed', !!state[value]);
        header.classList.toggle('NB-collapsed', !!state[value]);
        header.setAttribute('aria-expanded', String(!state[value]));
        // prototype.js: collapsing a tier whose header is stuck at the top brings that header back to the top
        // instead of leaving the reader deep in the next tier.
        var titles = document.getElementById('story_titles');
        if (state[value] && titles && offset_in(tier, titles) < titles.scrollTop) titles.scrollTop = offset_in(tier, titles);
        var note_old = titles.querySelector('.NB-relevance-hidden-note');
        var scroll = titles.scrollTop;
        setTimeout(function () {
            if (titles.querySelector('.NB-relevance-hidden-note') == note_old) {
                titles.innerHTML = render_story_list(ctx);
                titles.scrollTop = scroll;
            }
        }, 240);
    };

    document.addEventListener('click', function (e) {
        var proto = e.target.closest('[data-proto]');
        if (proto) {
            var key = proto.getAttribute('data-proto');
            var value = proto.getAttribute('data-value');
            if (key == 'screen') {
                if (value == 'team' && !on_team()) S.as = 'maya';
                if (value != 'sort' && S.as == 'ellis') S.as = 'maya';
                goto_screen(value);
                return;
            }
            if (key == 'as' && value == 'ellis' && S.screen != 'sort') { S.as = 'ellis'; goto_screen('sort', { state: 'plan' }); return; }
            if (key == 'as' && value == 'casey' && S.screen == 'team') { S.as = 'casey'; goto_screen('list'); return; }
            S[key] = value;
            if (key == 'as' && S.screen == 'sort') S.state = default_state();
            if (key == 'as' && value != 'ellis' && S.screen == 'sort' && _.contains(['plan', 'plan-chosen', 'plan-upgrade'], S.state)) S.state = 'newest';
            if (key == 'design' && S.screen == 'phone') { render(); return; }
            apply_state();
            render();
            return;
        }
        if (e.target.closest('a[href="#"]')) e.preventDefault();
        var el = e.target.closest('[data-action]');
        // prototype.js: a click outside an open menu, popover or Why closes it, as in the reader.
        if (!e.target.closest('.NB-proto-chrome')) {
            var inside = e.target.closest('.NB-relevance-proto-menu, .NB-relevance-why, .NB-relevance-proto-popover, #simplemodal-container');
            var opener = el && _.contains(['menu', 'why', 'open-popover'], el.getAttribute('data-action'));
            if (!inside && !opener && (UI.menu || UI.why || UI.popover) && !UI.learned && !UI.upgrade) {
                if (close_all()) return;
            }
        }
        if (!el) return;
        var action = el.getAttribute('data-action');
        var story_id = el.getAttribute('data-story');
        if (action == 'none') { e.preventDefault(); return; }
        if (action == 'close-modal') { e.preventDefault(); close_all(); return; }
        if (action == 'select-story') {
            // prototype.js: clicking a row opens it in the story pane, as the reader does.
            e.preventDefault();
            if (document.querySelector('#story_titles.NB-layout-list')) return;
            UI.selected = story_id;
            redraw();
            return;
        }
        if (action == 'vote') {
            e.preventDefault();
            e.stopPropagation();
            UI.pressing = null;
            // prototype.js: on a phone, choosing from the long press sheet closes it, as an action sheet does.
            if (S.frame == 'phone' && S.state == 'sheet') { S.state = 'list'; UI.menu = null; render(); }
            press(story_id, parseInt(el.getAttribute('data-value'), 10));
            return;
        }
        if (action == 'undo') { undo_press(); return; }
        // prototype.js: Edit training opens the reader's story trainer, which this prototype does not draw; Why stands in
        // for it here, since it names the training that hides the story.
        if (action == 'edit-training') { UI.toast = null; UI.why = story_id; render(); return; }
        if (action == 'retry') {
            var retry = UI.toast && UI.toast.retry;
            UI.toast = null;
            S.fail = '0';
            if (retry) press(retry[0], retry[1]);
            document.querySelector('.NB-proto-chrome').innerHTML = render_chrome();
            return;
        }
        if (action == 'menu') {
            e.preventDefault();
            e.stopPropagation();
            UI.menu = UI.menu == story_id ? null : story_id;
            UI.why = null;
            render();
            return;
        }
        if (action == 'why') {
            e.preventDefault();
            e.stopPropagation();
            UI.why = story_id;
            UI.menu = null;
            render();
            return;
        }
        if (action == 'close-why') { close_all(); return; }
        if (action == 'toggle-tier') { toggle_tier(el.getAttribute('data-tier')); return; }
        if (action == 'expand-all') { UI.collapsed[list_context().key] = {}; render(); return; }
        if (action == 'open-popover') { UI.popover = !UI.popover; UI.upsell = false; render(); return; }
        if (action == 'order') {
            var order = el.getAttribute('data-order');
            if (order == 'relevance' && !viewer().has_plan) {
                UI.upsell = true;
                S.state = 'plan-chosen';
                render();
                return;
            }
            if (S.screen == 'sort') S.state = order == 'relevance' ? 'relevance' : 'newest';
            UI.upsell = false;
            render();
            return;
        }
        if (action == 'close-upsell') { UI.upsell = false; S.state = 'plan'; render(); return; }
        if (action == 'open-upgrade') { UI.upgrade = true; UI.popover = false; UI.upsell = false; if (S.screen == 'sort') S.state = 'plan-upgrade'; render(); return; }
        if (action == 'open-learned') { e.preventDefault(); open_learned(el.getAttribute('data-scope')); return; }
        if (action == 'learned-tab') { UI.learned_tab = el.getAttribute('data-tab'); UI.modal_scroll = 0; if (S.screen == 'learned') S.tab = UI.learned_tab; render(); return; }
        if (action == 'learned-scope') { UI.learned_scope = el.getAttribute('data-value'); UI.modal_scroll = 0; if (S.screen == 'learned') S.scope = UI.learned_scope; render(); return; }
        if (action == 'dismiss-card') { UI.dismissed_card = true; render(); return; }
        if (action == 'sort-again') { S.state = 'first'; UI.dismissed_card = true; render(); return; }
        if (action == 'layout') { S.layout = el.getAttribute('data-layout'); render(); return; }
        if (action == 'open-folder') {
            var folder_id = el.getAttribute('data-folder');
            if (folder_id == 'cityhall' && on_team()) goto_screen('team');
            else if (folder_id == 'local') goto_screen('list');
            else if (folder_id == 'river') goto_screen('river');
            return;
        }
        var scope = learned_scope();
        var interest = function () {
            var id = el.getAttribute('data-interest');
            return _.find(UI.interests[scope], function (i) { return i.id == id; }) || (UI.added && UI.added.item.id == id ? UI.added.item : null);
        };
        var keep_scroll = function () {
            var body = document.querySelector('.NB-relevance-modal-body');
            UI.modal_scroll = body ? body.scrollTop : 0;
        };
        if (action == 'interest-direction') { keep_scroll(); interest().direction = parseInt(el.getAttribute('data-value'), 10); interest().manual = true; saved(); render(); return; }
        if (action == 'interest-strength') { keep_scroll(); interest().strength = parseInt(el.getAttribute('data-value'), 10); interest().manual = true; saved(); render(); return; }
        if (action == 'pause-interest') { keep_scroll(); interest().paused = !interest().paused; saved(); render(); return; }
        if (action == 'remove-interest') { keep_scroll(); UI.removed[el.getAttribute('data-interest')] = true; saved(); render(); return; }
        if (action == 'restore-interest') { keep_scroll(); delete UI.removed[el.getAttribute('data-interest')]; saved(); render(); return; }
        if (action == 'toggle-evidence') { keep_scroll(); UI.evidence = UI.evidence == el.getAttribute('data-interest') ? null : el.getAttribute('data-interest'); render(); return; }
        if (action == 'add-interest') {
            keep_scroll();
            var input = document.querySelector('.NB-relevance-input');
            var text = input && input.value.trim();
            if (!text) return;
            UI.added = typed_interest(text, scope);
            UI.learned_state = 'added';
            saved();
            render();
            var body = document.querySelector('.NB-relevance-modal-body');
            if (body) body.scrollTop = body.scrollHeight;
            return;
        }
        if (action == 'history-vote') {
            keep_scroll();
            var vote = UI.votes[scope][parseInt(el.getAttribute('data-index'), 10)];
            var value = parseInt(el.getAttribute('data-value'), 10);
            vote.value = vote.value == value ? 0 : value;
            saved();
            render();
            return;
        }
        if (action == 'history-clear') { keep_scroll(); UI.votes[scope][parseInt(el.getAttribute('data-index'), 10)].value = 0; saved(); render(); return; }
        if (action == 'taught-remove') { keep_scroll(); UI.taught_removed[el.getAttribute('data-item')] = true; saved(); render(); return; }
        if (action == 'taught-restore') { keep_scroll(); delete UI.taught_removed[el.getAttribute('data-item')]; saved(); render(); return; }
        if (action == 'reset-ask') { keep_scroll(); UI.learned_state = 'reset'; render(); return; }
        if (action == 'reset-cancel') { keep_scroll(); UI.learned_state = ''; render(); return; }
        if (action == 'reset-confirm') {
            UI.interests[scope] = [];
            _.each(UI.votes[scope], function (v) { v.value = 0; });
            UI.added = null;
            UI.learned_state = '';
            saved();
            render();
            return;
        }
        if (action == 'close-sheet') { S.state = 'list'; UI.menu = null; UI.popover = false; render(); return; }
    });

    // prototype.js: pressing a button shows its pressed state for as long as the mouse is down.
    document.addEventListener('mousedown', function (e) {
        var button = e.target.closest('.NB-relevance-vote-button, .NB-relevance-toolbar-button, .NB-relevance-pair-button, .NB-relevance-sideoption');
        if (button) button.classList.add('NB-pressing');
    });
    document.addEventListener('mouseup', function () {
        _.each(document.querySelectorAll('.NB-pressing'), function (el) { el.classList.remove('NB-pressing'); });
    });

    document.addEventListener('mouseover', function (e) {
        var target = e.target.closest('[data-tip]');
        if (target) show_tip(target); else hide_tip();
        // prototype.js: the hover state from a deep link gives way to the real pointer.
        var row = e.target.closest('.NB-story-title');
        if (UI.hover && row && !row.classList.contains('NB-relevance-hover')) {
            UI.hover = null;
            _.each(document.querySelectorAll('.NB-relevance-hover'), function (el) { el.classList.remove('NB-relevance-hover'); });
        }
    });

    document.addEventListener('keydown', function (e) {
        if (e.target.tagName == 'INPUT') {
            if (e.keyCode == 13 && e.target.classList.contains('NB-relevance-input')) document.querySelector('[data-action="add-interest"]').click();
            if (e.keyCode != 27) return;
        }
        if (e.keyCode == 27) {
            if (close_all()) e.preventDefault();
            return;
        }
        // prototype.js: ] says More like this and [ says Less like this about the open story.
        if ((e.key == ']' || e.key == '[') && selected_story_id() && S.frame != 'phone') {
            press(selected_story_id(), e.key == ']' ? 1 : -1);
            return;
        }
        if ((e.keyCode == 13 || e.keyCode == 32) && e.target.classList && e.target.classList.contains('NB-relevance-tier-header')) {
            e.preventDefault();
            toggle_tier(e.target.getAttribute('data-tier'));
        }
        if ((e.keyCode == 13 || e.keyCode == 32) && e.target.closest && e.target.closest('[data-action="learned-tab"], .NB-relevance-segmented li, .NB-relevance-sideoption')) {
            e.preventDefault();
            e.target.click();
        }
    });

    window.addEventListener('hashchange', function () { read_url(); apply_state(); render(); });
    window.addEventListener('resize', function () { render(); });

    // prototype.js: the dumped reader markup this draws with, read once at load.
    var load = function (name, path) {
        return fetch(path).then(function (r) { return r.text(); }).then(function (text) { REF[name] = text; });
    };

    read_url();
    Promise.all([
        load('popover', 'reference/feed_options_popover.html'),
        load('story_menu', 'reference/story_menu.html'),
        load('upgrade', 'reference/premium_upgrade.html')
    ]).then(function () {
        apply_state();
        render();
        document.body.classList.add('NB-relevance-ready');
    });

    // prototype.js: lets the screenshot script reset the demo and run a press between captures.
    window.NB_RELEVANCE_PROTO = {
        press: function (id, value) { press(id, value); },
        state: function () { return { S: S, toast: UI.toast && UI.toast.text }; },
        set: function (values) { _.extend(UI, values); render(); }
    };

})();
