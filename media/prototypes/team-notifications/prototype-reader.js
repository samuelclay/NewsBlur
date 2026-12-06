// prototype-reader.js: the reader behind the dialogs, and what a reader meets outside the team dialog: the feed list
// with the team's tinted section (as the real reader draws it, reference/maya-feedlist.html), the browser permission
// card at its top (design 7.8), a team folder's story list with the banner's notifications clause (7.7), the feed
// list menu's "Notifications for the team", and a notification arriving on the desktop.

(function (N) {

    var D = N.D;
    var esc = N.esc, icon = N.icon;

    // prototype-reader.js: the stories of Transit, the folder the story list shows. Bayport Metro Service Alerts is
    // liked by the team as a whole site, so all of its stories are Focus (design 3.4).
    var STORIES = [
        { site: 'metro', title: 'Route 12 detoured around Harbor Street for water main work through Friday', author: 'Service Desk', time: '10:41am', focus: true,
            preview: 'Buses will use Front Street between 4th and 9th. The stops at Harbor and 6th and Harbor and 8th are closed.' },
        { site: 'metro', title: 'Green Line trains every 15 minutes this evening after a signal fault at Union Yard', author: 'Service Desk', time: '10:18am', focus: true,
            preview: 'Crews expect repairs by 7pm. Shuttle buses run between Union and Shoreline every 10 minutes.' },
        { site: 'riders', title: 'Riders union asks board to keep night owl routes past March', author: 'Dana Pruitt', time: '9:52am',
            preview: 'A petition with 2,400 signatures goes to the transit board on Thursday, ahead of the budget vote.' },
        { site: 'metro', title: 'Elevator out of service at Civic Center station, east entrance', author: 'Service Desk', time: '9:30am', focus: true,
            preview: 'Use the west entrance for step free access. A repair crew is scheduled for this afternoon.' },
        { site: 'rail', title: 'Regional Rail adds two Saturday trains to the coast through the holidays', author: 'Media Relations', time: '8:05am',
            preview: 'The extra trains leave Bayport Central at 8:10am and 11:40am and return at 4:15pm and 7:50pm.' },
        { site: 'metro', title: 'Fare machines at Shoreline accept cards again', author: 'Service Desk', time: '7:44am', focus: true,
            preview: 'All four machines on the inbound platform are working after Monday\'s outage.' }
    ];

    var shade = function (hex, amount) {
        var n = parseInt(hex.slice(1), 16);
        var mix = function (c) { return Math.round(amount > 0 ? c + (255 - c) * amount : c * (1 + amount)); };
        return 'rgb(' + mix(n >> 16) + ', ' + mix((n >> 8) & 255) + ', ' + mix(n & 255) + ')';
    };

    var count_html = function (count, positive) {
        var empty = function (n) { return n ? 'unread_count_full' : 'unread_count_empty'; };
        return '<div class="feed_counts_floater"><div class=" ' + (count ? (positive ? 'unread_positive' : 'unread_neutral') : '') + '">' +
            '<span class="unread_count unread_count_positive ' + empty(positive ? count : 0) + '">' + (positive ? count : 0) + '</span>' +
            '<span class="unread_count unread_count_neutral ' + empty(positive ? 0 : count) + '">' + (positive ? 0 : count) + '</span>' +
            '<span class="unread_count unread_count_negative unread_count_empty">0</span></div></div>';
    };

    var render_feed = function (site_id, count, options) {
        options = options || {};
        var site = D.SITES[site_id];
        return '<li class="feed ' + (count ? 'unread_neutral' : '') + (options.selected ? ' selected NB-selected' : '') + '"' + (options.anchor ? ' data-anchor="' + options.anchor + '"' : '') + '>' +
            '<div class="feed_counts">' + count_html(count, site.liked) + '</div>' +
            N.favicon(site_id) +
            '<span class="feed_title" dir="auto">' + esc(site.title) + '</span>' +
            '<div class="NB-feed-exception-icon"></div><div class="NB-feed-unfetched-icon"></div>' +
            '<div class="NB-feedlist-manage-icon" role="button"' + (options.anchor ? ' data-action="open-menu"' : '') + '></div><div class="NB-feed-highlight"></div></li>';
    };

    var visible = function (f) {
        return f.gets == 'everyone' || N.viewer().role == 'owner' || _.contains(f.gets, N.viewer_id());
    };

    var render_team_folder = function (f, open_id) {
        var children = _.filter(D.FOLDERS, function (child) { return child.parent == f.id && visible(child); });
        var collapsed = f.id != open_id;
        var count = f.unread;
        var feeds = '';
        if (!collapsed) {
            feeds = '<ul class="folder ">' + _.map(f.sites, function (site_id, i) {
                return render_feed(site_id, [9, 2, 1][i] || 2, { anchor: site_id == 'metro' ? 'site' : null, selected: N.S.screen == 'reader' && N.S.state == 'menu' && site_id == 'metro' });
            }).join('') + '<li class="feed NB-empty"></li></ul>';
        }
        return '<li class="folder NB-folder NB-team-folder' + (collapsed ? ' NB-folder-collapsed' : '') + (f.id == open_id && N.S.screen == 'reader' && N.S.state != 'menu' ? ' NB-selected' : '') + '">' +
            '<div class="folder_title' + (f.assigned.length ? ' NB-team-has-assignees' : '') + '">' +
                (collapsed && count ? count_html(count) : '') +
                '<div class="NB-folder-icon"><img src="/media/img/icons/nouns/folder-open.svg" class="feed_favicon"></div>' +
                '<div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div><div class="NB-feedlist-manage-icon" role="button"></div>' +
                (f.assigned.length ? '<div class="NB-team-folder-assignees" data-tip="Assigned to ' + esc(N.and_list(f.assigned)) + '">' + N.faces(f.assigned, true) + '</div>' : '') +
                '<span class="folder_title_text" dir="auto"><span>' + esc(f.name) + '</span></span>' +
            '</div>' + feeds + (children.length ? '' : '') + '</li>';
    };

    // prototype-reader.js: the browser permission card (design 7.8) at the top of the feed list. It shows once a
    // rule or setting of the person's uses Browser and this browser isn't on, until "Not now".
    N.render_browser_card = function () {
        var st = N.S.state;
        if (N.S.screen != 'browser' || _.contains(['iphone'], st)) return '';
        var body;
        if (st == 'card' || st == 'prompt') {
            body = '<div class="NB-team-notify-card-text"><b>Get notifications in this browser,</b> even when NewsBlur is closed. ' +
                (N.viewer().team ? 'Your team\'s City Hall and Courts rules send them here.' : 'Your settings for 2 sites send them here.') + '</div>' +
                '<div class="NB-team-notify-card-buttons">' + N.button('NB-team-notify-card-on', 'Turn on', 'green', ' data-action="browser-on"') +
                N.link('NB-team-notify-card-later', 'Not now', ' data-action="browser-later"') + '</div>';
        } else if (st == 'allowed') {
            body = '<div class="NB-team-notify-card-text NB-team-notify-card-done">' + icon('check') + '<span><b>Notifications are on for this browser.</b> A first one just arrived to show how they look.</span></div>';
        } else if (st == 'blocked') {
            var how = {
                chrome: 'Click the icon left of the address, then turn on Notifications.',
                edge: 'Click the lock left of the address, then set Notifications to Allow.',
                safari: 'Open Safari, Settings, Websites, Notifications, and set newsblur.com to Allow.',
                firefox: 'Click the icon left of the address, then remove the Blocked notifications permission.'
            }[N.S.browser];
            var names = { chrome: 'Chrome', edge: 'Edge', safari: 'Safari', firefox: 'Firefox' };
            body = '<div class="NB-team-notify-card-text"><b>Notifications are blocked for NewsBlur in ' + names[N.S.browser] + '.</b> ' + how + ' Then come back here.</div>' +
                '<div class="NB-team-notify-card-buttons">' + N.button('', 'Check again', 'grey', ' data-action="browser-check"') +
                N.link('NB-team-notify-card-later', 'Not now', ' data-action="browser-later"') + '</div>';
        } else if (st == 'second') {
            body = '<div class="NB-team-notify-card-text"><b>Notifications are on in Chrome on your Mac.</b> Turn them on in this browser too? Each browser gets its own.</div>' +
                '<div class="NB-team-notify-card-buttons">' + N.button('', 'Turn on here', 'green', ' data-action="browser-on"') +
                N.link('NB-team-notify-card-later', 'Not now', ' data-action="browser-later"') + '</div>';
        }
        return '<div class="NB-team-notify-card NB-team-appear' + (st == 'blocked' ? ' NB-team-notify-card-blocked' : '') + '" role="region" aria-label="Browser notifications">' +
            '<div class="NB-team-notify-card-icon">' + icon(st == 'blocked' ? 'bell-slash' : 'bell') + '</div>' + body + '</div>';
    };

    N.render_left_pane = function (open_id) {
        var top = _.filter(D.FOLDERS, function (f) { return !f.parent && visible(f); });
        var team_root = N.viewer().team ? '<li class="folder NB-folder NB-team-folder NB-team-root">' +
            '<div class="folder_title NB-toplevel NB-sticky-sidebar-folder">' +
                '<div class="NB-folder-icon NB-has-custom-icon">' + icon('team') + '</div>' +
                '<div class="NB-feedlist-collapse-icon" title="Collapse Folder"></div><div class="NB-feedlist-manage-icon" role="button"></div>' +
                '<span class="folder_title_text" dir="auto"><span>' + D.TEAM.name + '</span><span class="NB-team-root-count">' + D.PEOPLE.length + ' teammates</span></span>' +
            '</div><ul class="folder ">' + _.map(top, function (f) { return render_team_folder(f, open_id); }).join('') + '<li class="feed NB-empty"></li></ul></li>' : '';
        var private_folders = _.map(D.PRIVATE_FOLDERS, function (pf) {
            return '<li class="folder NB-folder"><div class="folder_title NB-toplevel NB-sticky-sidebar-folder">' +
                '<div class="NB-folder-icon"></div><div class="NB-feedlist-collapse-icon"></div><div class="NB-feedlist-manage-icon" role="button"></div>' +
                '<span class="folder_title_text" dir="auto"><span>' + esc(pf.name) + '</span></span></div>' +
                '<ul class="folder ">' + _.map(pf.feeds, function (feed) { return render_feed(feed[0], feed[1]); }).join('') + '<li class="feed NB-empty"></li></ul></li>';
        }).join('');
        var v = N.viewer();
        return '<div class="left-pane ui-layout-pane ui-layout-pane-west ui-layout-container NB-narrow-pane-blue" style="position: absolute; margin: 0px; inset: 0px auto 0px 0px; z-index: 2; width: 282px; display: block;">' +
            '<div class="left-north ui-layout-pane ui-layout-pane-north" style="position: absolute; margin: 0px; inset: 0px 0px auto; width: auto; z-index: 0; height: 37px; display: block;">' +
                '<div class="NB-feeds-header-user"><div class="NB-feeds-header-user-image"><img src="/media/img/reader/default_profile_photo.png"></div>' +
                '<div class="NB-feeds-header-user-name" dir="auto">' + v.id + '</div>' +
                '<div class="NB-feeds-header-collapse-sidebar" role="button"><img src="/media//img/icons/nouns/nav-left.svg"></div>' +
                '<div class="NB-feeds-header-user-interactions" role="button"><img src="/media//img/icons/nouns/pulse.svg"></div>' +
                '<div class="NB-feeds-header-dashboard"><div class="NB-feeds-header-left"><span class="NB-feeds-header-count NB-feeds-header-negative ">0</span>' +
                '<span class="NB-feeds-header-count NB-feeds-header-neutral ">219</span><span class="NB-feeds-header-count NB-feeds-header-positive ">31</span></div></div></div>' +
            '</div>' +
            '<div class="left-center ui-layout-pane ui-layout-pane-center ui-layout-container" style="position: absolute; margin: 0px; inset: 37px 0px 36px; z-index: 0; display: block;">' +
                '<div class="left-center-content NB-sidebar NB-feedlists ui-layout-pane ui-layout-pane-center unread_view_neutral" style="position: absolute; margin: 0px; inset: 0px; z-index: 0; display: block; overflow-y: auto;">' +
                    N.render_browser_card() +
                    '<div class="NB-feeds-header-container NB-feeds-header-river-container NB-feeds-header-river-dashboard-container NB-sticky-sidebar-primary"><div class="NB-feeds-header NB-feeds-header-river-dashboard NB-empty" role="link"><img class="NB-feeds-header-icon" src="/media/img/icons/nouns/home.svg"><div class="NB-feeds-header-title">NewsBlur Dashboard</div></div></div>' +
                    '<div class="NB-feeds-header-container NB-feeds-header-river-container NB-feeds-header-river-sites-container NB-sticky-sidebar-section" style="display: block; opacity: 1;"><div class="NB-feeds-header NB-feeds-header-river-sites NB-empty" role="link"><img class="NB-feeds-header-icon" src="/media/img/icons/nouns/all-stories.svg"><div class="NB-feeds-header-title">All Site Stories</div></div></div>' +
                    '<ul class="folder NB-feedlist NB-sort-alphabetical" id="feed_list" style="display: block; opacity: 1;"><li class="folder NB-folder"><ul class="folder NB-root">' + team_root + private_folders + '</ul></li></ul>' +
                '</div>' +
            '</div>' +
            '<div class="left-south ui-layout-pane ui-layout-pane-south" style="position: absolute; margin: 0px; inset: auto 0px 0px; width: auto; z-index: 0; height: 36px; display: block;">' +
                '<div class="NB-taskbar-container"><div class="NB-feed-taskbar"><div class="NB-task-button NB-task-add" role="button"><div class="NB-task-image"></div></div><div class="NB-task-button NB-task-manage" role="button"><div class="NB-task-image"></div></div>' +
                '<div class="NB-taskbar-intelligence"><div class="NB-intelligence-slider"><ul class="segmented-control"><li class="NB-intelligence-slider-control NB-intelligence-slider-red" role="button"> All </li>' +
                '<li class="NB-intelligence-slider-control NB-intelligence-slider-yellow NB-active" role="button"><img src="/media/embed/icons/nouns/indicator-unread.svg"><span class="NB-intelligence-label">Unread</span></li>' +
                '<li class="NB-intelligence-slider-control NB-intelligence-slider-green" role="button"><img src="/media/embed/icons/nouns/indicator-focus.svg"><span class="NB-intelligence-label">Focus</span></li></ul></div></div></div></div>' +
            '</div>' +
        '</div>' +
        '<div class="ui-layout-resizer ui-layout-resizer-west ui-layout-resizer-open" style="position: absolute; z-index: 4; left: 282px; top: 0px; bottom: 0px; width: 1px;"></div>';
    };

    // prototype-reader.js: the team folder banner (views/story_titles_view.js, common/team_read_status.js banner),
    // with the clause about notifications that banner() leaves room for (design 7.7). Everyone sees the checkup, so
    // everyone gets its link; Folder settings stays the owner's and managers'. Visual question 7's other side,
    // ?banner=none, leaves the clause out.
    var render_banner = function () {
        var f = N.folder('transit');
        var rule = N.rule_for('transit');
        var reach = rule ? N.audience(rule) : [];
        var on = _.filter(reach, function (id) { return N.rule_state(rule, id) == 'good' || N.rule_state(rule, id) == 'wait'; });
        var notify = N.S.banner == 'none' ? '' : rule && rule.trigger != 'off' ?
            '<div class="NB-team-notify-banner-line">' + icon('bell') + '<span class="NB-team-notify-banner-text"><b>Team notifications:</b> ' + (N.is_focus(rule.trigger) ? 'only Focus stories' : 'every new story') +
                (rule.frequency ? ', ' + N.frequency_name(rule.frequency).toLowerCase() : '') + ', for ' + esc(N.and_list(_.map(reach, N.name))) + '. ' +
                '<span class="' + (on.length < reach.length ? 'NB-team-notify-banner-short' : '') + '">Reaching ' + on.length + ' of ' + reach.length + '.</span></span> ' +
                '<button type="button" class="NB-team-link" data-action="open-checkup">Checkup</button></div>' :
            '<div class="NB-team-notify-banner-line NB-team-notify-banner-none">' + icon('bell') + '<span class="NB-team-notify-banner-text">No team notifications.</span> <button type="button" class="NB-team-link" data-action="open-editor">Set them up</button></div>';
        var manager = !N.is_member();
        return '<div class="NB-team-folder-banner"><div class="NB-team-folder-banner-icon">' + icon('team') + '</div><div class="NB-team-folder-banner-text">' +
            '<div class="NB-team-folder-banner-sentence"><span dir="auto" class="NB-team-folder-banner-title">Team folder of Harbor Dispatch.</span> ' +
            '<span class="NB-team-folder-banner-detail">Reads, training and saved stories here are the team\'s, so a story read by any of you is read for all 5 of you.</span></div>' +
            '<div class="NB-team-folder-banner-assigned">' + N.faces(f.assigned, true) + '<span dir="auto" class="NB-team-folder-banner-assignees">Assigned to ' + N.name('noor') + '.</span>' +
                (manager ? '<span class="NB-team-folder-banner-settings"><button type="button" class="NB-team-link" data-action="open-editor">' + icon('gear') + 'Folder settings</button></span>' : '') + '</div>' +
            notify + '</div></div>';
    };

    var render_story_row = function (story, i) {
        var site = D.SITES[story.site];
        return '<div class="NB-story-title-container' + (i === 0 ? ' NB-selected' : '') + '"><div class="NB-story-title NB-story-title-split ' + (story.focus ? 'NB-story-positive' : 'NB-story-neutral') + (i === 0 ? ' NB-selected' : '') + '">' +
            '<div class="NB-storytitles-feed-border-inner" style="background-color: ' + shade(site.color, 0.55) + ';"></div><div class="NB-storytitles-feed-border-outer" style="background-color: ' + site.color + ';"></div>' +
            '<a href="#" class="story_title NB-hidden-fade" data-action="none"><div class="NB-storytitles-sentiment" role="button"></div><div class="NB-story-manage-icon" role="button"></div>' +
            '<div class="NB-story-feed">' + N.favicon(story.site) + '<span class="feed_title" dir="auto">' + esc(site.title) + '</span></div>' +
            '<div class="NB-storytitles-star"></div><div class="NB-storytitles-share"></div>' +
            '<span class="NB-storytitles-title" dir="auto">' + esc(story.title) + '</span>' +
            '<div class="NB-storytitles-content-preview " dir="auto">' + esc(story.preview) + '</div>' +
            '<div class="NB-story-title-split-bottom"><span class="story_date NB-hidden-fade" dir="auto">' + story.time + '</span> <span class="NB-middot">·</span> <span class="NB-storytitles-author" dir="auto">' + esc(story.author) + '</span></div>' +
            '</a></div><div class="NB-story-detail"></div></div>';
    };

    // prototype-reader.js: the open story, as team-core's prototype draws the reader's feed view story.
    var open_story = function () {
        var story = STORIES[0], site = D.SITES[story.site];
        return '<li class="NB-feed-story NB-river-story NB-selected NB-story-positive">' +
            '<div class="NB-feed-story-header-feed" style="background-color: ' + site.color + '; background-image: linear-gradient(to top, ' + site.color + ', ' + shade(site.color, 0.18) + '); text-shadow: ' + shade(site.color, -0.35) + ' 0px 1px 0px;">' +
                '<div class="NB-feed-story-feed"><div class="NB-feedlist-manage-icon" role="button"></div>' + N.favicon(story.site, 'feed_favicon NB-small-image NB-small-image-widen') +
                '<span class="NB-feed-story-header-title" dir="auto">' + esc(site.title) + '</span></div></div>' +
            '<div class="NB-feed-story-header"><div class="NB-feed-story-header-info"><div class="NB-feed-story-title-container"><div class="NB-feed-story-sentiment"></div><div class="NB-feed-story-manage-icon"></div>' +
                '<a class="NB-feed-story-title" dir="auto" href="#" data-action="none">' + esc(story.title) + '</a></div>' +
                '<div class="NB-feed-story-date-line"><div class="NB-feed-story-date" dir="auto">Today, November 30th ' + story.time + '</div>' +
                '<div class="NB-feed-story-author-wrapper"><span class="NB-middot">·</span><span dir="auto" class="NB-feed-story-author ">' + esc(story.author) + '</span></div></div></div></div>' +
            '<div class="NB-feed-story-shares-container"></div><div class="NB-story-content-container"><div class="NB-story-content-wrapper "><div class="NB-story-content-positioning-wrapper">' +
                '<div dir="auto" class="NB-feed-story-content "><p>' + esc(story.preview) + '</p><p>Expect delays of up to ten minutes on the detour. Route 12X express service is not affected and continues on Bay Avenue.</p></div>' +
            '</div></div></div></li>';
    };

    N.render_right_pane = function () {
        var f = N.folder('transit');
        return '<div class="right-pane NB-story-pane-west ui-layout-pane ui-layout-pane-center ui-layout-container" style="position: absolute; margin: 0px; inset: 0px 0px 0px 283px; z-index: 2; display: block;">' +
            '<div class="NB-feedbar content-north ui-layout-pane ui-layout-pane-north" style="position: absolute; margin: 0px; inset: 0px 0px auto; width: auto; z-index: 3; height: 36px; display: block;">' +
                '<ul class="segmented-control NB-taskbar NB-taskbar-nav"><li class="NB-taskbar-button NB-task-story-previous" role="button"><div class="NB-task-image"></div></li><li class="NB-taskbar-button NB-task-story-next-unread NB-task-story-next-neutral" role="button"><div class="NB-task-image"></div><span class="NB-task-title">Next unread</span></li><li class="NB-taskbar-button NB-task-story-next" role="button"><div class="NB-task-image"></div></li></ul>' +
                '<div class="NB-story-titles-header"><div class="folder NB-folder NB-folder-collapsed NB-team-folder"><div class="folder_title NB-toplevel NB-sticky-sidebar-folder">' +
                    '<div class="NB-feedbar-mark-feed-read-container"><div class="NB-feedbar-mark-feed-read"><div class="NB-icon"></div></div></div>' +
                    '<div class="NB-feedbar-options-container"><span class="NB-feedbar-options"><div class="NB-icon"></div> Unread <span class="NB-feedbar-options-order">· Newest</span></span></div>' +
                    '<div class="NB-folder-icon"><img src="/media/img/icons/nouns/folder-open.svg" class="feed_favicon"></div>' +
                    '<span class="folder_title_text" dir="auto"><span>' + esc(f.name) + '</span></span>' +
                '</div></div></div>' +
            '</div>' +
            '<div class="content-pane ui-layout-container ui-layout-pane ui-layout-pane-center" style="overflow: hidden; position: absolute; margin: 0px; inset: 37px 0px 37px; z-index: 0; display: block;">' +
                '<div id="story_titles" class="right-north ui-layout-pane ui-layout-pane-west NB-narrow-content NB-layout-split" style="position: absolute; margin: 0px; inset: 0px auto 0px 0px; z-index: 0; width: 420px; height: 100%; display: block; overflow-y: auto;">' +
                    render_banner() + '<div class="NB-story-titles">' + _.map(STORIES, render_story_row).join('') + '</div>' +
                '</div>' +
                '<div id="story_pane" class="content-center ui-layout-pane ui-layout-pane-center" style="position: absolute; margin: 0px; inset: 0px 0px 0px 421px; height: 100%; z-index: 0; display: block;">' +
                    '<div class="NB-story-pane-container" style="left: -100%;"><div class="NB-feed-story-view NB-narrow-content"><div class="NB-feed-stories-container" style="height: 100%; overflow-y: auto;"><ul class="NB-feed-stories NB-feed-view-feed">' +
                        open_story() +
                    '</ul></div></div></div>' +
                '</div>' +
            '</div>' +
            '<div id="story_taskbar" class="NB-taskbar-container content-south ui-layout-pane ui-layout-pane-south" style="display: block; position: absolute; margin: 0px; inset: auto 0px 0px; width: auto; z-index: 0; height: 36px;"><div class="NB-taskbar-flex"><ul class="segmented-control NB-taskbar NB-taskbar-view"><li class="NB-taskbar-button task_view_feed NB-first NB-active"><div class="NB-task-image"></div><span class="NB-task-title">Feed</span></li><li class="NB-taskbar-button task_view_text"><div class="NB-task-image"></div><span class="NB-task-title">Text</span></li><li class="NB-taskbar-button task_view_story"><div class="NB-task-image"></div><span class="NB-task-title">Story</span></li></ul><div class="NB-taskbar-info"></div></div></div>' +
        '</div>';
    };

    // prototype-reader.js: the feed list menu of a team site (reader.js show_manage_menu), with "Notifications for
    // the team" for everyone now that anyone sets rules (decision 2), above the reader's own Notifications. Visual
    // question 6's other side, ?menu=dialog, keeps the menu as it is today: team notifications only in the team dialog.
    N.render_site_menu = function () {
        var team_item = N.S.menu == 'dialog' ? '' : null;
        var item = function (class_name, title, subtitle, attrs, team) {
            return '<li role="button" class="NB-menu-item ' + class_name + (team ? ' NB-team-menu-team' : '') + '"' + (attrs || '') + '><div class="NB-menu-manage-image">' + (team ? icon(team) : '') + '</div>' +
                '<div class="NB-menu-manage-title">' + title + '</div>' + (subtitle ? '<div class="NB-menu-manage-subtitle">' + subtitle + '</div>' : '') + '</li>';
        };
        var sep = '<li class="NB-menu-separator"></li>';
        return '<div class="NB-menu-manage-container NB-team-notify-menu" style="display: block; opacity: 1; position: absolute; left: 252px; top: 330px;">' +
            '<div class="NB-menu-manage-arrow"><div class="NB-icon"></div></div><ul class="NB-menu-manage NB-menu-manage-feed"><li class="NB-menu-separator-inverse"></li>' +
            item('NB-menu-manage-mark-read NB-menu-manage-feed-mark-read', 'Mark as read for the team') +
            item('NB-menu-manage-feed-reload', 'Insta-fetch stories') + sep +
            item('NB-menu-manage-feed-stats', 'Statistics') +
            item('NB-menu-manage-feed-settings', 'Site settings', 'View settings, for the team') +
            (team_item === null ? item('NB-team-notify-menu-team', 'Notifications for the team', 'Transit: only Focus stories, set by noor', ' data-action="open-site-rule"', 'bell') : team_item) +
            (team_item === null ? item('NB-menu-manage-feed-notifications', 'Your notifications', 'Only you, on top of the team\'s') : item('NB-menu-manage-feed-notifications', 'Notifications')) + sep +
            item('NB-menu-manage-feed-train', 'Train &amp; filter', 'What the team likes and dislikes') +
            '</ul></div>';
    };

    // prototype-reader.js: a test arriving as the operating system shows a Web Push notification, and the tab a tap
    // opens (design 7.4, "What arrives"). The notification is drawn in outside.css: it is the system's, not NewsBlur's.
    N.render_arrived = function () {
        var st = N.S.state;
        if (st == 'arrived') {
            return '<div class="NB-outside-os-notification NB-team-appear" data-action="open-thanks"><img class="NB-outside-os-app" src="/media/img/favicon_32.png" alt="">' +
                '<div class="NB-outside-os-body"><div class="NB-outside-os-top"><span>Chrome</span><span>now</span></div>' +
                '<div class="NB-outside-os-title">Test from Harbor Dispatch</div>' +
                '<div class="NB-outside-os-text">maya is checking that team notifications reach you. Click to confirm.</div>' +
                '<div class="NB-outside-os-site">localhost:8586</div></div></div>' +
                '<div class="NB-outside-os-notification NB-outside-os-second NB-team-appear"><img class="NB-outside-os-app" src="' + N.favicon_src('metro') + '" alt="">' +
                '<div class="NB-outside-os-body"><div class="NB-outside-os-top"><span>Chrome</span><span>2m ago</span></div>' +
                '<div class="NB-outside-os-title">Bayport Metro Service Alerts</div>' +
                '<div class="NB-outside-os-text">Route 12 detoured around Harbor Street for water main work through Friday</div>' +
                '<div class="NB-outside-os-site">Transit · Harbor Dispatch</div></div></div>';
        }
        return '';
    };

})(window.NBN);
