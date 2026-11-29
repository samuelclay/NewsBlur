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
// team named so its folder sorts last alphabetically, with one folder inside it.
function team_folders(role) {
    const can_edit = role != 'member';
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

    const site_base = ['mark_read', 'reload', 'separator', 'stats', 'site_settings', 'notifications', 'separator',
        'team_note', 'train', 'mute', 'rename', 'separator'];
    for (const role of ['owner', 'manager']) {
        assert.deepEqual(menu(role, 'folder', team_folder), { items: ['mark_read', 'team_add_site', 'team_add_folder',
            'separator', 'folder_settings', 'team_settings', 'separator', 'team_move', 'team_rename', 'team_delete'] }, role);
        assert.deepEqual(menu(role, 'folder', root), { items: ['mark_read', 'team_add_site', 'team_add_folder',
            'separator', 'folder_settings', 'team_settings'] }, role);
        assert.deepEqual(menu(role, 'feed', team_site), { items: site_base.concat(['team_change_folders', 'team_remove']) }, role);
        assert.deepEqual(menu(role, 'folder'), { extra: ['move_to_team'] }, role);
        assert.deepEqual(menu(role, 'feed'), { extra: ['move_to_team'] }, role);
    }

    const managed = { items: ['mark_read', 'separator', 'folder_settings', 'separator', 'managed'] };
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
