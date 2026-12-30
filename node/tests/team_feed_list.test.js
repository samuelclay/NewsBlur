const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));
const rules = require('../../media/js/newsblur/common/team_feed_list.js');
const cache = require('../../media/js/newsblur/common/feed_list_cache.js');

// team_feed_list.test.js: the feed list's team keys as apps/reader/views.py _team_folder_keys sends them, for a
// team named so its folder sorts last alphabetically, with one folder inside it. can_edit is the server's answer
// (apps/team/models.py TeamMember.can_edit_folders): the owner and managers, and members while the team lets them.
function team_folders(role, members_edit) {
    const can_edit = role != 'member' || !!members_edit;
    return {
        'Zebra Desk': {
            id: 1, path: ['Zebra Desk'], read_mode: 'shared', audience: 'everyone', assignees: [], can_edit: can_edit,
            root: true, team_id: 1, team_name: 'Zebra Desk', role: role,
            members: [{ user_id: 23, username: 'maya', photo_url: null }, { user_id: 25, username: 'priya', photo_url: null }],
        },
        'Zebra Desk - City Hall': {
            id: 2, path: ['Zebra Desk', 'City Hall'], read_mode: 'shared', audience: 'everyone', assignees: [23],
            can_edit: can_edit,
        },
    };
}

// team_feed_list.test.js: models/folders.js on the Backbone and underscore the reader ships, with a feed list
// holding the given team keys. Returns the top level folder collection built from a server folder list.
function feed_list(folders, team) {
    const titles = { 1: 'Alpha', 2: 'Beta', 3: 'Gamma', 4: 'Delta', 5: 'Epsilon' };
    const context = { NEWSBLUR: { Models: {}, Collections: {} } };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/vendor/backbone-1.0.0.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_feed_list.js'), context);
    vm.runInNewContext(read('media/js/newsblur/models/folders.js'), context);
    const app = context.NEWSBLUR;
    app.assets = {
        team_folders: team || null,
        feeds: { get: id => titles[id] && { id: id, get: name => (name == 'feed_title' ? titles[id] : null) } },
        preference: () => 'alphabetical',
        team_root_title() { return app.team_feed_list.root_title(this.team_folders); },
        team_folder_for_path(folder_path) { return app.team_feed_list.entry_for_path(this.team_folders, folder_path); },
    };
    const collection = new app.Collections.Folders([]);
    collection.reset(folders, { parse: true });
    return collection;
}

const drawn = collection => plain(collection.map(item => (item.is_feed() ? item.feed.id : item.get('folder_title'))));

// apps/reader/folders.py resolve_folders adds the team's folder after the person's own.
const SERVER_FOLDERS = [5, { Reading: [2, 1] }, 4, { Archive: [3] }, { 'Zebra Desk': [{ 'City Hall': [1] }] }];

test('the team\'s folder is drawn first, and the person\'s own rows keep their own order below it', () => {
    const collection = feed_list(SERVER_FOLDERS, team_folders('member'));
    assert.deepEqual(drawn(collection), ['Zebra Desk', 4, 5, 'Archive', 'Reading']);
    assert.deepEqual(plain(collection.at(0).team_folder()), plain(team_folders('member')['Zebra Desk']));
    assert.equal(collection.at(0).folders.at(0).team_folder().id, 2);
    assert.equal(collection.at(3).team_folder(), null);

    // team_feed_list.test.js: an account on no team draws its folders as it always has.
    const own = feed_list(SERVER_FOLDERS.slice(0, 4), null);
    assert.deepEqual(drawn(own), [4, 5, 'Archive', 'Reading']);
    assert.equal(own.at(2).team_folder(), null);
});

test('the folder order saved is the person\'s own, never with the team\'s folder in it', () => {
    const drawn_tree = [{ 'Zebra Desk': [{ 'City Hall': [1] }] }, 4, 5, { Archive: [3] }, { Reading: [2, 1] }];
    assert.deepEqual(rules.saved_order(drawn_tree, team_folders('manager')), [4, 5, { Archive: [3] }, { Reading: [2, 1] }]);
    // A folder of the person's own that holds a folder named like the team's is theirs, and is saved.
    const nested = [{ Reading: [{ 'Zebra Desk': [2] }] }];
    assert.deepEqual(rules.saved_order(nested, team_folders('manager')), nested);
    assert.deepEqual(rules.saved_order(drawn_tree.slice(1), null), drawn_tree.slice(1));
});

test('owners and managers get the team\'s edits on team rows and Move to team on their own, members neither', () => {
    const place = (role, kind, extra) => {
        const team = team_folders(role);
        return Object.assign({ team: team['Zebra Desk'] }, extra && extra(team));
    };
    const root = team => ({ folder: team['Zebra Desk'] });
    const team_folder = team => ({ folder: team['Zebra Desk - City Hall'] });
    const team_site = team => ({ folder: team['Zebra Desk - City Hall'], team_site: true });
    const private_copy = () => ({ folder: null, team_site: true });
    const menu = (role, kind, extra) => plain(rules.menu(kind, place(role, kind, extra)));

    const site_base = ['mark_read', 'reload', 'separator', 'stats', 'site_settings', 'team_notifications', 'notifications', 'separator',
        'team_note', 'train', 'mute', 'rename', 'separator'];
    for (const role of ['owner', 'manager']) {
        assert.deepEqual(menu(role, 'folder', team_folder), { items: ['mark_read', 'team_add_site', 'team_add_folder',
            'separator', 'folder_settings', 'team_settings', 'team_notifications', 'separator', 'team_move', 'team_rename', 'team_delete'] }, role);
        assert.deepEqual(menu(role, 'folder', root), { items: ['mark_read', 'team_add_site', 'team_add_folder',
            'separator', 'folder_settings', 'team_settings', 'team_notifications'] }, role);
        assert.deepEqual(menu(role, 'feed', team_site), { items: site_base.concat(['team_change_folders', 'team_remove']) }, role);
        assert.deepEqual(menu(role, 'folder'), { extra: ['move_to_team'] }, role);
        assert.deepEqual(menu(role, 'feed'), { extra: ['move_to_team'] }, role);
    }

    const managed = { items: ['mark_read', 'separator', 'folder_settings', 'team_notifications', 'separator', 'managed'] };
    assert.deepEqual(menu('member', 'folder', team_folder), managed);
    assert.deepEqual(menu('member', 'folder', root), managed);
    assert.deepEqual(menu('member', 'feed', team_site), { items: site_base.concat(['managed']) });
    assert.equal(menu('member', 'folder'), null);
    assert.equal(menu('member', 'feed'), null);

    // A private placement of a team site acts for the team, and its folders are the person's own.
    for (const role of ['manager', 'member']) {
        assert.deepEqual(menu(role, 'feed', private_copy), { items: site_base.concat(['change_folders', 'delete']) }, role);
    }
    // Only a manager is offered the fix for a team site's fetch problem (apps/rss_feeds/views.py).
    assert.equal(menu('manager', 'feed', team => Object.assign(team_site(team), { exception: true })).items[0], 'exception');
    assert.equal(menu('member', 'feed', team => Object.assign(team_site(team), { exception: true })).items[0], 'mark_read');

    // A member of a team that lets members edit its folders gets every menu a manager gets, from the server's
    // can_edit alone: the edits, Move to team and the fix.
    const editing_member = (kind, extra) => {
        const team = team_folders('member', true);
        return plain(rules.menu(kind, Object.assign({ team: team['Zebra Desk'] }, extra && extra(team))));
    };
    assert.deepEqual(editing_member('folder', team_folder), menu('manager', 'folder', team_folder));
    assert.deepEqual(editing_member('folder', root), menu('manager', 'folder', root));
    assert.deepEqual(editing_member('feed', team_site), menu('manager', 'feed', team_site));
    assert.deepEqual([editing_member('folder'), editing_member('feed')], [{ extra: ['move_to_team'] }, { extra: ['move_to_team'] }]);
    assert.equal(editing_member('feed', team => Object.assign(team_site(team), { exception: true })).items[0], 'exception');
});

test('an account on no team gets the reader\'s own menus, with nothing added', () => {
    for (const kind of ['folder', 'feed']) {
        assert.equal(rules.menu(kind, { team: null, folder: null, team_site: false }), null, kind);
        assert.equal(rules.menu(kind, {}), null, kind);
    }
    assert.deepEqual(rules.move_destinations(null), []);
});

test('Move to team offers the team folders the mover sees, the top level folder first and each folder\'s folders under it', () => {
    const team = Object.assign(team_folders('manager'), {
        'Zebra Desk - courts': { id: 4, path: ['Zebra Desk', 'courts'], read_mode: 'shared', assignees: [], can_edit: true },
        'Zebra Desk - City Hall - Budget': { id: 3, path: ['Zebra Desk', 'City Hall', 'Budget'], read_mode: 'shared', assignees: [], can_edit: true },
    });
    assert.deepEqual(rules.move_destinations(team).map(folder => [folder.id, folder.depth]), [[1, 0], [2, 1], [3, 2], [4, 1]]);
});

test('a teammate\'s cached feed list is drawn again when who is assigned or who muted a site changes', () => {
    const response = (assignees, muted_by) => {
        const team = team_folders('member');
        team['Zebra Desk - City Hall'].assignees = assignees;
        return {
            user_id: 25, folders: SERVER_FOLDERS, team_folders: team,
            feeds: [{ id: 1, feed_title: 'Alpha', active: !muted_by, team_muted_by: muted_by }],
        };
    };
    const signature = cache.structure_signature;
    assert.equal(signature(response([23], null)), signature(response([23], null)));
    assert.notEqual(signature(response([23], null)), signature(response([23, 25], null)));
    const muted = { user_id: 24, username: 'devon', date: '2026-11-29 10:00:00' };
    assert.notEqual(signature(Object.assign(response([23], null), { feeds: [{ id: 1, feed_title: 'Alpha', active: false }] })),
        signature(Object.assign(response([23], null), { feeds: [{ id: 1, feed_title: 'Alpha', active: false, team_muted_by: muted }] })));
});

// team_feed_list.test.js: views/folder_view.js on the Backbone and underscore the reader ships, without a page:
// what it would put in the page is kept as markup, or as text, the way the browser would take each.
function folder_view() {
    const context = { NEWSBLUR: { Views: {}, assets: { preference: () => false, get_folder_auto_mark_read: () => null } } };
    context.$ = { favicon: () => '/media/img/icons/nouns/folder-open.svg', icon_url_is_custom: () => false, favicon_html: () => '' };
    context.gettext = text => text;
    context.interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/vendor/backbone-1.0.0.js'), context);
    vm.runInNewContext(read('media/js/newsblur/views/folder_view.js'), context);
    return context.NEWSBLUR.Views.Folder;
}

test('a folder\'s title is drawn as text, so a title a manager gives a team folder can\'t become markup in a teammate\'s feed list', () => {
    const Folder = folder_view();
    const title = '<b>bold</b>';
    let markup = null;
    const view = Object.assign(Object.create(Folder.prototype), {
        options: { folder_title: title, depth: 1, root: false, feedbar: false, collapsed: false },
        $el: { replaceWith: html => { markup = html; } },
        setElement() {},
    });
    view.render_folder();
    assert.match(markup, /<span>&lt;b&gt;bold&lt;(&#x2F;|\/)b&gt;<\/span>/);
    assert.doesNotMatch(markup, /<b>bold<\/b>/);

    // A rename that arrives while the row is drawn (models/folders.js change:folder_title).
    const shown = {};
    const title_span = {
        html: value => { shown.markup = value; return title_span; },
        text: value => { shown.text = value; return title_span; },
    };
    view.$ = () => ({ eq: () => title_span });
    view.model = { get: () => title };
    view.update_title();
    assert.deepEqual(shown, { text: title });
});

test('add site sends to a team folder only when the team folder is picked, never to a folder of one\'s own with its name', () => {
    const team = Object.assign(team_folders('manager'), {
        'Zebra Desk - Research': { id: 7, path: ['Zebra Desk', 'Research'], read_mode: 'shared', assignees: [], can_edit: true },
    });
    // reader_utils.js make_folders: the person's own "Research" is river:Research, the team's is named by its id.
    const team_research = rules.option_value(team['Zebra Desk - Research']);
    assert.notEqual(team_research, 'river:Research');
    assert.equal(rules.entry_for_option_value(team, team_research).id, 7);
    assert.equal(rules.entry_for_option_value(team, 'river:Research'), null);
    assert.equal(rules.entry_for_option_value(team, 'river:'), null);
    assert.equal(rules.entry_for_option_value(null, team_research), null);
    // A team with no folders yet has a top level folder without an id, which a site can still go into.
    const new_team = { 'Zebra Desk': Object.assign({}, team['Zebra Desk'], { id: null }) };
    assert.equal(rules.entry_for_option_value(new_team, rules.option_value(new_team['Zebra Desk'])).root, true);
});

// team_feed_list.test.js: reader/reader_add_feed.js's Add site popover without a page. Each control is a stub
// holding its value, a picker drawn again is kept, and requests are kept instead of sent.
function add_site_popover(team_folders_now, picked) {
    const requests = [];
    const redrawn = [];
    const control = value => {
        const element = {
            value: value,
            val: () => element.value,
            text(text) {
                if (text === undefined) return element.text_value || '';
                element.text_value = text;
                return element;
            },
            addClass: () => element,
            removeClass: () => element,
            hasClass: () => false,
            attr: () => element,
            slideUp: () => element,
            slideDown() { element.shown = true; return element; },
            replaceWith(replacement) { redrawn.push(replacement); return element; },
        };
        return element;
    };
    const controls = {
        '.NB-folders': control(picked),
        '.NB-add-url': control('https://bayport.example/feed'),
        '.NB-add-folder-input': control('Budget'),
        '.NB-error': control(),
        '.NB-error-message': control(),
    };
    const find = selector => controls[selector] || control();
    const context = {
        NEWSBLUR: {
            ReaderPopover: { extend: methods => methods },
            Globals: { add_feed_limit: null },
            assets: { feeds: { active: () => [] } },
            reader: {
                flags: { reloading_feeds: false },
                team_folder_param: (entry, name) => ({ [name]: entry.id }),
            },
            utils: { make_folders: (...args) => ({ redrawn_with: args }) },
        },
        $: Object.assign(selector => find(selector), { rescope: (callback, owner) => callback.bind(owner) }),
        gettext: text => text,
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_feed_list.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_add_feed.js'), context);
    const popover = Object.assign(Object.create(context.NEWSBLUR.ReaderAddFeed), {
        $: find,
        options: {},
        model: {
            team_folders: team_folders_now,
            team_folder_action: (action, params) => requests.push(['team', action, plain(params)]),
            save_add_url: (url, folder) => requests.push(['own', 'add_site', folder]),
            save_add_folder: (title, parent_folder) => requests.push(['own', 'add_folder', parent_folder]),
        },
    });
    return { popover, requests, redrawn, controls, flags: context.NEWSBLUR.reader.flags };
}

test('add site and a new folder send nothing when the team folder picked is gone, and ask for a folder again', () => {
    // devon deleted Pricing (id 9) while the popover was open; the feed list has read the team's folders since.
    const team = Object.assign(team_folders('manager'), {
        'Zebra Desk - Research': { id: 7, path: ['Zebra Desk', 'Research'], read_mode: 'shared', assignees: [], can_edit: true },
    });
    const pricing = rules.option_value({ id: 9 });

    for (const save of ['save_add_url', 'save_add_folder']) {
        const gone = add_site_popover(team, pricing);
        gone.popover[save]();
        assert.deepEqual(gone.requests, [], save);
        // The picker is drawn again from the folders as they are now, with team folders named by their ids.
        assert.equal(gone.redrawn.length, 1, save);
        assert.deepEqual(plain(gone.redrawn[0].redrawn_with[5]), { team_values: true }, save);
        assert.ok(gone.controls['.NB-error-message'].text(), save);
        assert.equal(gone.controls['.NB-error'].shown, true, save);
        assert.equal(gone.flags.reloading_feeds, false, save);
    }

    // A team folder still there goes to the team, and one's own folder to one's own feed list.
    const research = rules.option_value(team['Zebra Desk - Research']);
    const sent = (save, picked) => {
        const popover = add_site_popover(team, picked);
        popover.popover[save]();
        return popover.requests;
    };
    assert.deepEqual(sent('save_add_url', research), [['team', 'add_site', { url: 'https://bayport.example/feed', folder_id: 7 }]]);
    assert.deepEqual(sent('save_add_folder', research), [['team', 'create', { title: 'Budget', parent_id: 7 }]]);
    assert.deepEqual(sent('save_add_url', 'river:Research'), [['own', 'add_site', 'river:Research']]);
    assert.deepEqual(sent('save_add_folder', 'river:Research'), [['own', 'add_folder', 'river:Research']]);
});

// team_feed_list.test.js: reader/reader_move_to_team.js's sheet, without its drawing, with its requests held until
// a test answers them.
function move_sheet() {
    const context = { NEWSBLUR: { Modal: function () {}, reader: { flags: {} } } };
    context.$ = { trim: value => String(value).trim(), extend: Object.assign };
    context.JSON = JSON;
    context.clearTimeout = () => {};
    context.setTimeout = () => 0;
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_move_to_team.js'), context);
    const previews = [];
    const moves = [];
    const sheet = Object.assign(Object.create(context.NEWSBLUR.ReaderMoveToTeam.prototype), {
        is_folder: true,
        options: { folder_path: ['Reading'] },
        destination: { kind: 'new' },
        new_title: 'Reading',
        preview: null,
        preview_sequence: 0,
        loading: false,
        moving: false,
        render() {},
        model: {
            preview_move_to_team: (params, success) => previews.push({ params: plain(params), success }),
            move_to_team: params => moves.push(plain(params)),
        },
    });
    return { sheet, previews, moves };
}

const MOVES = { sites: [{ feed_id: 12, action: 'moves' }], folders: [{ path: ['Reading'], team_path: ['Reading'] }], problem: null };

test('Space and Enter typed in the new team folder\'s name stay in the name, and pick a choice only when it has the keyboard', () => {
    const { sheet } = move_sheet();
    const choice = { name: 'choice' };
    const name_field = { name: 'input' };
    for (const which of [13, 32]) {
        let prevented = false;
        const typed = { which: which, target: name_field, preventDefault: () => { prevented = true; } };
        assert.equal(sheet.choice_key(typed, choice), false, which);
        assert.equal(prevented, false, which);
        const pressed = { which: which, target: choice, preventDefault: () => { prevented = true; } };
        assert.equal(sheet.choice_key(pressed, choice), true, which);
        assert.equal(prevented, true, which);
    }
});

test('a move waits for the preview of the name as typed, and a preview of an earlier name is let go', () => {
    const { sheet, previews, moves } = move_sheet();
    sheet.load_preview();
    previews[0].success(MOVES);
    assert.equal(sheet.can_move(), true);

    // Typing a new name lets the preview go at once, so Enter in the field (reader_move_to_team.js move) waits.
    sheet.load_preview();
    sheet.title_changed('Reading Desk');
    previews[1].success(MOVES);
    assert.equal(sheet.preview, null);
    sheet.move();
    assert.deepEqual(moves, []);

    // Once the preview for the name as typed is back, the move goes out with that name.
    sheet.load_preview();
    previews[2].success(MOVES);
    sheet.move();
    assert.deepEqual(moves, [{ folder_path: '["Reading"]', title: 'Reading Desk' }]);

    // A preview made for one name never lets a move go out under another.
    const other = move_sheet();
    other.sheet.load_preview();
    other.previews[0].success(MOVES);
    other.sheet.new_title = 'Weekend';
    assert.equal(other.sheet.can_move(), false);
});

// team_feed_list.test.js: reader/reader_feed_exception.js's dialog drawn with a $.make that keeps each element as
// {tag, class_name, children}, the way jquery.newsblur.js make takes its arguments.
function folder_settings_dialog(options, folder) {
    const make = (tag, props, children) => {
        const element = { tag: tag, class_name: '', children: [] };
        const add = list => list.forEach(child => { if (child) element.children.push(child); });
        if (Array.isArray(props)) add(props);
        else if (props && typeof props == 'object') element.class_name = props.className || '';
        if (Array.isArray(children)) add(children);
        return element;
    };
    const context = {
        NEWSBLUR: {
            Modal: function () {},
            Globals: { MEDIA_URL: '/media/', is_premium: true, is_archive: true },
            utils: { format_mute_button_label: days => days + ' days' },
        },
        $: Object.assign(() => ({}), { make: make, extend: Object.assign }),
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_feed_exception.js'), context);
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderFeedException.prototype), {
        options: options, folder: folder, feed: null, folder_title: 'Research',
    });
    dialog.team_folder = dialog.find_team_folder();
    dialog.make_modal();
    const classes = [];
    const walk = element => {
        if (!element || typeof element != 'object' || !element.children) return;
        classes.push(element.class_name);
        element.children.forEach(walk);
    };
    walk(dialog.$modal);
    return classes;
}

test('the reader\'s folder settings offer no icon tab on a team folder, whose icon is the team\'s, and still do on one\'s own', () => {
    const team = Object.assign(team_folders('manager'), {
        'Zebra Desk - Research': { id: 7, path: ['Zebra Desk', 'Research'], read_mode: 'shared', assignees: [], can_edit: true },
    });
    const research = team['Zebra Desk - Research'];
    const folder = found => ({ rss_url: kind => '/reader/folder_rss/' + kind, team_folder: () => found });
    const has_icon_tab = classes => classes.some(name => /\bNB-modal-tab-folder-icon\b/.test(name));
    const has_settings = classes => classes.some(name => /\bNB-exception-option-auto-mark-read\b/.test(name));

    // reader.js: the feed list's menu on a team folder, for a manager or a member, names the team folder.
    const on_team_folder = folder_settings_dialog({ folder_title: 'Research', team_folder: research }, folder(research));
    assert.equal(has_icon_tab(on_team_folder), false);
    assert.equal(has_settings(on_team_folder), true);
    // One's own folder named like the team folder, opened from its own menu, keeps its icon tab.
    assert.equal(has_icon_tab(folder_settings_dialog({ folder_title: 'Research', team_folder: null }, folder(research))), true);
    // Opened without the menu (an account on no team, or another way in), the folder found by title decides.
    assert.equal(has_icon_tab(folder_settings_dialog({ folder_title: 'Research' }, folder(null))), true);
    assert.equal(has_icon_tab(folder_settings_dialog({ folder_title: 'Research' }, folder(research))), false);
});

// team_feed_list.test.js: common/assetmodel.js load_feeds on the Backbone and underscore the reader ships, for priya,
// whose own view settings are the ones her page started with (templates/base.html). Each load is answered with the
// feed list answer a test gives, as /reader/feeds would; any other request is kept in sent and never answered.
function feed_list_loads(own_view_settings) {
    const sent = [];
    const NEWSBLUR = {
        Models: {}, Collections: {}, Globals: { is_authenticated: true, user_id: 25 },
        Preferences: { view_settings: own_view_settings, default_order: 'newest', story_layout: 'split' },
        reader: { flags: {} },
    };
    const context = vm.createContext({ NEWSBLUR, gettext: text => text, window: {} });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/underscore.string.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/assetmodel.js']) {
        vm.runInContext(read('media/js/' + source), context);
    }
    const collection = () => ({ reset() {}, set() {} });
    let answer = null;
    const assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        flags: {}, favicons: {},
        feeds: {
            selected: () => null, any: () => false, trigger() {}, has_chosen_feeds: () => true,
            fetch: options => options.success(null, answer),
        },
        folders: collection(), starred_feeds: collection(), social_feeds: collection(), user_profile: collection(),
        searches_feeds: collection(), dashboard_rivers: collection(),
        make_request: (url, data, callback) => sent.push({ url, callback }),
    });
    NEWSBLUR.assets = assets;
    return {
        sent,
        assets,
        preferences: NEWSBLUR.Preferences,
        load(team_view_settings) {
            answer = { folders: [], feeds: [] };
            if (team_view_settings) answer.team_view_settings = team_view_settings;
            assets.load_feeds();
        },
        opens: (place, kind) => assets.view_setting(place, kind),
        places: () => Object.keys(NEWSBLUR.Preferences.view_settings).sort(),
    };
}

test('a team place opens as the team set it until the team clears it or the person stops seeing it, then as the person set it, and the team\'s is never saved as theirs', () => {
    const page = feed_list_loads({ 'river:Port and Shipping': { o: 'newest', l: 'list' }, 134: { r: 'all' }, 310: { o: 'oldest' } });

    // apps/team/view_settings.py payload: each place the team set, with priya's own setting merged under the team's.
    page.load({
        'river:Port and Shipping': { o: 'oldest', l: 'list' },
        'river:City Hall': { o: 'oldest' },
        134: { r: 'all', l: 'grid' },
    });
    assert.deepEqual([page.opens('river:Port and Shipping', 'order'), page.opens('river:City Hall', 'order')], ['oldest', 'oldest']);
    assert.equal(page.opens(134, 'layout'), 'grid');

    // devon also sets Port and Shipping to the grid; the folder keeps what priya had set under it.
    page.load({
        'river:Port and Shipping': { o: 'oldest', l: 'grid' },
        'river:City Hall': { o: 'oldest' },
        134: { r: 'all', l: 'grid' },
    });
    assert.equal(page.opens('river:Port and Shipping', 'layout'), 'grid');

    // The team clears Port and Shipping, and City Hall leaves the folders priya sees: neither is named any more.
    page.load({ 134: { r: 'all', l: 'grid' } });
    assert.deepEqual([page.opens('river:Port and Shipping', 'order'), page.opens('river:Port and Shipping', 'layout')], ['newest', 'list']);
    assert.equal(page.opens('river:City Hall', 'order'), 'newest');
    assert.equal(page.opens(134, 'layout'), 'grid');

    // priya leaves the team, so the feed list carries no team settings at all.
    page.load(null);
    assert.deepEqual([page.opens(134, 'layout'), page.opens(134, 'read_filter'), page.opens(310, 'order')], ['split', 'all', 'oldest']);
    assert.deepEqual(page.places(), ['134', '310', 'river:Port and Shipping']);
    assert.deepEqual(page.sent, []);
});

test('clearing the person\'s own orders also clears the order kept under a team place, so it is not brought back later', () => {
    const page = feed_list_loads({ 'river:Port and Shipping': { o: 'oldest', l: 'list' } });
    page.load({ 'river:Port and Shipping': { o: 'newest', l: 'list' } });

    // Preferences' reset of every site's order (apps/profile/views.py clear_view_setting) answers with what is left,
    // the team's setting over it.
    page.assets.clear_view_settings('order', () => {});
    page.sent[0].callback({ code: 1, view_settings: { 'river:Port and Shipping': { o: 'newest', l: 'list' } } });
    assert.equal(page.opens('river:Port and Shipping', 'order'), 'newest');

    page.load(null);
    assert.deepEqual([page.opens('river:Port and Shipping', 'order'), page.opens('river:Port and Shipping', 'layout')], ['newest', 'list']);
});

test('a change to a place the team set is the team\'s, so once the team\'s setting goes the place opens as the person\'s own saved setting, as a reload would', () => {
    const page = feed_list_loads({ 134: { r: 'all' } });
    page.load({ 134: { r: 'all', l: 'grid' } });

    // priya changes ZDNET's order. apps/profile/views.py set_view_setting saves a change to a team site into the team's
    // setting (apps/team/view_settings.py save), never into her own view settings.
    page.assets.view_setting(134, { order: 'oldest' });
    assert.deepEqual([page.sent.length, page.sent[0].url, page.opens(134, 'order')], [1, '/profile/set_view_setting', 'oldest']);

    // The team's setting goes (here, priya leaves the team): ZDNET opens as her own saved setting says.
    page.load(null);
    assert.deepEqual([page.opens(134, 'order'), page.opens(134, 'layout'), page.opens(134, 'read_filter')], ['newest', 'split', 'all']);
});

// team_feed_list.test.js: devon, a manager of Harbor Dispatch, with the feed list's team keys as
// common/assetmodel.js takes them (set_team_folders): City Hall is shared, and Schools, personal, holds Slate
// Magazine (103), which devon also follows in his own Reading folder. MakeUseOf (84) is in City Hall. The reader's
// feed list menu (reader/reader.js team_menu_place, make_team_menu_item) and a row's team marks
// (views/feed_title_view.js render_team_marks) run as the reader ships them; $.make gives a plain description of
// what it would make, and a row keeps the tip set on its favicon and what is put after it.
const HARBOR_FOLDERS = {
    'Harbor Dispatch': {
        id: 1, root: true, path: ['Harbor Dispatch'], read_mode: 'shared', audience: 'everyone', assignees: [],
        can_edit: true, team_id: 1, team_name: 'Harbor Dispatch', role: 'manager',
        members: [{ user_id: 23, username: 'maya' }, { user_id: 24, username: 'devon' }, { user_id: 25, username: 'priya' }],
    },
    'Harbor Dispatch - City Hall': { id: 2, path: ['Harbor Dispatch', 'City Hall'], read_mode: 'shared', audience: 'everyone', assignees: [23, 24], can_edit: true },
    'Harbor Dispatch - Schools': { id: 7, path: ['Harbor Dispatch', 'Schools'], read_mode: 'personal', audience: 'everyone', assignees: [], can_edit: true },
};

function team_rows(answer) {
    const made = (tag, attributes, children) => {
        if (typeof attributes == 'string' || Array.isArray(attributes)) return { tag, attributes: {}, children: attributes };
        return { tag, attributes: attributes || {}, children };
    };
    const $ = Object.assign(() => ({}), {
        make: made, extend: Object.assign, isFunction: fn => typeof fn === 'function', toJSON: JSON.stringify,
        manageAjax: { create: () => ({ add() {} }) },
    });
    const context = {
        NEWSBLUR: {
            Views: { Folder: { list_names: names => names.join(' and ') } }, Globals: { user_id: 24 },
            Preferences: { view_settings: {} }, utils: { format_mute_button_label: days => 'Mute for ' + days + ' days' },
        },
        $, jQuery: $, window: { addEventListener() {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        Backbone: { Router: { extend: methods => methods }, View: { extend: methods => methods } },
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    for (const file of ['common/team_feed_list.js', 'common/team_read_status.js', 'common/assetmodel.js',
        'reader/reader.js', 'views/feed_title_view.js']) {
        vm.runInNewContext(read('media/js/newsblur/' + file), context);
    }
    const app = context.NEWSBLUR;
    const folder = path => ({ parent_folder_names: () => path.slice().reverse() });
    const reading = folder(['Reading']);
    const schools = folder(['Harbor Dispatch', 'Schools']);
    const city_hall = folder(['Harbor Dispatch', 'City Hall']);
    const site = (id, title, folders) => ({
        id, folders, is_feed: () => true,
        get: name => ({ active: true, feed_title: title })[name],
        get_view: () => ({ options: { folder: folders[0] } }),
    });
    const feeds = { 103: site(103, 'Slate Magazine', [reading, schools]), 84: site(84, 'MakeUseOf', [city_hall]) };
    const assets = Object.create(app.AssetModel);
    assets.set_team_folders(answer);
    assets.get_feed = id => feeds[id];
    app.assets = assets;
    const reader = Object.assign(Object.create(app.Reader), { model: assets });
    app.reader = reader;
    const text = node => (node === null || node === undefined || node === false ? '' :
        typeof node == 'string' ? node : Array.isArray(node) ? node.map(text).join(' ') : text(node.children));
    return {
        // team_feed_list.test.js: a site row's menu from its own row, here its first placement: the team's items
        // and what each says, or null for the reader's own menu.
        menu(feed_id) {
            const place = reader.team_menu_place('feed', feed_id, {});
            const menu = app.team_feed_list.menu('feed', place);
            if (!menu || !menu.items) return { place: plain(place.team_site), menu: plain(menu) };
            return {
                place: place.team_site,
                items: plain(menu.items),
                // team_feed_list.test.js: an item that comes with the row its confirmation opens is read by its own row.
                said: Object.fromEntries(['mark_read', 'train', 'mute', 'rename', 'team_note'].map(key => {
                    const made = reader.make_team_menu_item(key, 'feed', feed_id, place);
                    return [key, text(Array.isArray(made) ? made[0] : made).replace(/\s+/g, ' ').trim()];
                })),
            };
        },
        question: feed_ids => reader.team_mark_read_question(feed_ids, 'this'),
        // team_feed_list.test.js: what one item of a site row's team menu says, and what the team dialog opens on when
        // "Notifications for the team" is picked in it.
        item: (key, feed_id) => text(reader.make_team_menu_item(key, 'feed', feed_id, reader.team_menu_place('feed', feed_id, {}))).replace(/\s+/g, ' ').trim(),
        opens(feed_id) {
            const opened = [];
            reader.hide_manage_menu = () => {};
            reader.open_team_modal = options => opened.push(plain(options));
            reader.open_team_notifications('feed', feed_id, reader.team_menu_place('feed', feed_id, {}));
            return opened[0];
        },
        // team_feed_list.test.js: a private placement's row, outside the team's band.
        marks(feed_id) {
            const after = [];
            const favicon = { attributes: {}, attr(name, value) { this.attributes[name] = value; return this; }, after(node) { after.push(node); return this; } };
            const row = {
                model: feeds[feed_id], options: { team_folder: false },
                $el: { addClass() {} },
                $: selector => (selector == '.feed_favicon' ? { eq: () => favicon } : { after() {} }),
                team_folder_titles: app.Views.FeedTitleView.team_folder_titles,
            };
            app.Views.FeedTitleView.render_team_marks.call(row);
            return { tip: favicon.attributes['data-tip'] || null, badge: after.length > 0 };
        },
    };
}

test('a site the team keeps in a personal folder is the team\'s wherever the feed list shows it, its menu and its private row acting for the team, while marking it stays the person\'s own, and a feed list without team_site_modes keeps today\'s answers', () => {
    const rows = team_rows({
        team_folders: HARBOR_FOLDERS, team_sites: { 84: 'shared' }, team_site_readers: { 84: [23, 24, 25] },
        team_site_modes: { 84: 'shared', 103: 'personal' },
    });
    // Slate Magazine from devon's own Reading folder: the team's site menu, its folders his own.
    const slate = rows.menu(103);
    assert.equal(slate.place, true);
    assert.deepEqual(slate.items.slice(-2), ['change_folders', 'delete']);
    assert.deepEqual(slate.said, {
        mark_read: 'Mark as read',
        train: 'Train &amp; filter What the team likes and dislikes',
        mute: 'Mute for the team',
        rename: 'Rename for the team',
        team_note: 'Training, muting and renaming act for the whole team',
    });
    // Marking it read asks the team nothing, so no notice and no Undo follow; MakeUseOf, shared, asks.
    assert.equal(rows.question([103]), null);
    assert.equal(rows.question([84]).teammates, 2);
    // Its private row carries the team's mark, whose tip doesn't say reading it counts for the team.
    assert.deepEqual(rows.marks(103), {
        tip: 'Also in the team folder Schools. Saving, training or muting it here counts for the whole team, and what you read stays your own.',
        badge: true,
    });

    // A feed list from before team_site_modes: the private row is devon's own, as it was, with Move to team.
    const before = team_rows({ team_folders: HARBOR_FOLDERS, team_sites: { 84: 'shared' }, team_site_readers: { 84: [23, 24, 25] } });
    assert.deepEqual(before.menu(103), { place: false, menu: { extra: ['move_to_team'] } });
    assert.deepEqual(before.marks(103), { tip: null, badge: false });
    assert.equal(before.menu(84).said.mark_read, 'Mark as read for the team');
});

test('a team site\'s menu offers Notifications for the team above the person\'s own, named as theirs, opening the site\'s rule in a team folder holding it, and a site that is no team\'s keeps its own menu', () => {
    const rows = team_rows({
        team_folders: HARBOR_FOLDERS, team_sites: { 84: 'shared' }, team_site_readers: { 84: [23, 24, 25] },
        team_site_modes: { 84: 'shared', 103: 'personal' },
    });
    const items = rows.menu(84).items;
    assert.equal(items.indexOf('team_notifications') + 1, items.indexOf('notifications'));
    assert.deepEqual([rows.item('team_notifications', 84), rows.item('notifications', 84)], ['Notifications for the team', 'Your notifications']);

    // MakeUseOf's row is in City Hall; Slate Magazine's private row in devon's own Reading folder opens it in
    // Schools, the team folder holding it.
    assert.deepEqual(rows.opens(84), { tab: 'folders', notify: true, folder_id: 2, site_id: 84 });
    assert.deepEqual(rows.opens(103), { tab: 'folders', notify: true, folder_id: 7, site_id: 103 });

    // Without team_site_modes Slate Magazine is devon's own site: the reader's own menu, with nothing of the team's.
    const before = team_rows({ team_folders: HARBOR_FOLDERS, team_sites: { 84: 'shared' }, team_site_readers: { 84: [23, 24, 25] } });
    assert.deepEqual(before.menu(103), { place: false, menu: { extra: ['move_to_team'] } });
});

test('open_team_folder_by_id walks entry.path down NEWSBLUR.assets.folders so same-named personal or sibling folders are never opened', () => {
    const $ = Object.assign(() => ({}), {
        make: () => ({}),
        extend: Object.assign,
        isFunction: fn => typeof fn === 'function',
        toJSON: JSON.stringify,
        manageAjax: { create: () => ({ add() {} }) },
    });
    const context = {
        NEWSBLUR: { Models: {}, Collections: {}, Views: {}, Globals: { user_id: 24 }, Preferences: { view_settings: {} } },
        $, jQuery: $, window: { addEventListener() {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/vendor/backbone-1.0.0.js'), context);
    for (const file of ['common/team_feed_list.js', 'models/folders.js', 'reader/reader.js']) {
        vm.runInNewContext(read('media/js/newsblur/' + file), context);
    }
    const app = context.NEWSBLUR;
    const team = {
        'Harbor Dispatch': { id: 1, root: true, path: ['Harbor Dispatch'] },
        'Harbor Dispatch - City Hall': { id: 2, path: ['Harbor Dispatch', 'City Hall'] },
        'Harbor Dispatch - News': { id: 3, path: ['Harbor Dispatch', 'News'] },
        'Harbor Dispatch - News - Archive': { id: 5, path: ['Harbor Dispatch', 'News', 'Archive'] },
        'Harbor Dispatch - Sports': { id: 4, path: ['Harbor Dispatch', 'Sports'] },
        'Harbor Dispatch - Sports - Archive': { id: 6, path: ['Harbor Dispatch', 'Sports', 'Archive'] },
        'Harbor Dispatch - Missing - City Hall': { id: 9, path: ['Harbor Dispatch', 'Missing', 'City Hall'] },
    };
    app.assets = {
        team_folders: team,
        feeds: { get: id => ({ id, get: name => (name == 'feed_title' ? 'Feed ' + id : null) }) },
        preference: () => 'alphabetical',
        team_root_title() { return app.team_feed_list.root_title(this.team_folders); },
        team_folder_for_path(folder_path) { return app.team_feed_list.entry_for_path(this.team_folders, folder_path); },
        get_folder(name) { return this.folders.find_folder(name.toLowerCase()); },
    };
    // Personal "City Hall" and "Archive" exist alongside team folders with identical leaf names.
    const folders = new app.Collections.Folders([]);
    folders.reset([
        { 'City Hall': [10] },
        { 'Archive': [11] },
        {
            'Harbor Dispatch': [
                { 'City Hall': [12] },
                { 'News': [{ 'Archive': [13] }] },
                { 'Sports': [{ 'Archive': [14] }] },
            ],
        },
    ], { parse: true });
    app.assets.folders = folders;

    const rivers = [];
    const modals = [];
    const reader = Object.assign(Object.create(app.Reader.prototype), {
        open_river_stories(_el, folder_model) { rivers.push(folder_model); },
        open_team_modal(opts) { modals.push(plain(opts)); },
    });

    // Opens the team's "City Hall" (id 2), not the personal top-level "City Hall".
    reader.open_team_folder_by_id(2);
    assert.equal(rivers.length, 1);
    assert.equal(rivers[0].team_folder().id, 2);
    assert.deepEqual(plain(rivers[0].team_folder().path), ['Harbor Dispatch', 'City Hall']);

    // Opens Sports -> Archive (id 6), not personal "Archive" or News -> Archive (id 5).
    reader.open_team_folder_by_id(6);
    assert.equal(rivers.length, 2);
    assert.equal(rivers[1].team_folder().id, 6);
    assert.deepEqual(plain(rivers[1].team_folder().path), ['Harbor Dispatch', 'Sports', 'Archive']);

    // When the path walk fails (Missing -> City Hall, id 9), falls back to open_team_modal instead of
    // matching the personal "City Hall" folder.
    reader.open_team_folder_by_id(9);
    assert.equal(rivers.length, 2);
    assert.deepEqual(modals, [{ tab: 'folders', folder_id: 9 }]);

    // Unknown folder_id falls back to the Coverage tab.
    reader.open_team_folder_by_id(999);
    assert.deepEqual(modals[1], { tab: 'coverage' });
});
