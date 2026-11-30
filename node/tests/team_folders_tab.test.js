const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// team_folders_tab.test.js: the team dialog's Folders tab (reader_team.js) on the underscore the reader ships, with
// gettext's English. A dialog here is the dialog's prototype with its drawing, its status pill and its requests
// replaced, so a test decides when each request is answered and with what.
function team_dialog_context() {
    const context = {
        NEWSBLUR: { Modal: function () {}, SettingsDialog: {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        JSON: JSON,
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

// team_folders_tab.test.js: the listing apps/team/folders.py team_folder_listing sends the owner of a team like the
// dev team, Harbor Dispatch. Competitors goes to maya and devon only, and Pricing, inside it, follows it.
function listing(changes) {
    const folders = [
        { id: 1, parent_id: null, title: 'Harbor Dispatch', path: [], icon: null, audience: 'everyone', effective_audience: 'everyone', assignees: [], sites: [] },
        { id: 2, parent_id: 1, title: 'City Hall', path: ['City Hall'], icon: null, audience: 'everyone', effective_audience: 'everyone', assignees: [23, 24],
            sites: [{ feed_id: 412, feed_title: 'Bayport Council', also_in: [8] }, { feed_id: 84, feed_title: 'Harbor Ledger', also_in: [] }] },
        { id: 8, parent_id: 1, title: 'Competitors', path: ['Competitors'], icon: null, audience: [23, 24], effective_audience: [23, 24], assignees: [24],
            sites: [{ feed_id: 412, feed_title: 'Bayport Council', also_in: [2] }, { feed_id: 9, feed_title: 'Tidewater Journal', also_in: [9] },
                { feed_id: 295, feed_title: 'Courthouse Wire', also_in: [] }] },
        { id: 9, parent_id: 8, title: 'Pricing', path: ['Competitors', 'Pricing'], icon: null, audience: 'everyone', effective_audience: [23, 24], assignees: [24],
            sites: [{ feed_id: 9, feed_title: 'Tidewater Journal', also_in: [8] }, { feed_id: 77, feed_title: 'Rate Watch', also_in: [] }] },
    ];
    const result = {
        team_id: 1,
        can_edit: true,
        members: [
            { user_id: 23, username: 'maya', photo_url: null, role: 'owner' },
            { user_id: 24, username: 'devon', photo_url: null, role: 'manager' },
            { user_id: 25, username: 'priya', photo_url: null, role: 'member' },
        ],
        folders: folders,
    };
    if (changes) changes(result);
    return result;
}

function dialog_fixture(options) {
    options = options || {};
    const context = team_dialog_context();
    const sent = [];
    const reads = [];
    const statuses = [];
    let renders = 0;
    let closes = 0;
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: { id: 1, name: 'Harbor Dispatch', status: 'active', role: options.role || 'owner' },
        folders: { listing: listing(options.changes), loading: false, again: false, error: null, stale: false },
        folder_view: null,
        active_tab: 'folders',
        busy: {},
        errors: {},
        drafts: {},
        pending: {},
        activity: {},
        confirming: null,
        render() { renders += 1; },
        set_status(status) { statuses.push(status); },
        close() { closes += 1; },
        model: {
            team_folder_action: (action, params, answered, refused) => sent.push({ action, params: plain(params), answered, refused }),
            fetch_team_folders: (team_id, success, failure) => reads.push({ success, failure }),
        },
    });
    return {
        context, dialog, sent, reads, statuses,
        rules: context.NEWSBLUR.ReaderTeam,
        renders: () => renders,
        closes: () => closes,
        folder: id => context.NEWSBLUR.ReaderTeam.listed_folder(dialog.folders.listing, id),
    };
}

test('owners and managers change a team folder and members only read it, and the top level folder keeps its name, place and audience', () => {
    const { rules } = dialog_fixture();
    const managers = listing();
    const members = listing(result => { result.can_edit = false; });
    const city_hall = managers.folders[1];
    const root = managers.folders[0];
    const controls = (from, folder, status) => plain(rules.folder_controls(from, folder, status || 'active'));
    const everything = { editable: true, root: false, rename: true, move: true, delete: true, audience: true, icon: true, assignees: true, sites: true };
    const nothing = { editable: false, root: false, rename: false, move: false, delete: false, audience: false, icon: false, assignees: false, sites: false };

    // apps/team/views.py _manager_membership: the owner and managers have can_edit, members don't.
    assert.deepEqual(controls(managers, city_hall), everything);
    assert.deepEqual(controls(members, city_hall), nothing);
    // apps/team/folder_edits.py top_level_folder: no rename, move, delete or audience, but an icon, assignees and sites.
    assert.deepEqual(controls(managers, root), Object.assign({}, everything, { root: true, rename: false, move: false, delete: false, audience: false }));
    assert.deepEqual(controls(members, root), Object.assign({}, nothing, { root: true }));
    // apps/team/sites.py lock_folder_change: a team whose plan ended keeps its folders and takes no change.
    assert.deepEqual(controls(managers, city_hall, 'inactive'), nothing);
});

test('narrowing who gets a folder is asked about first when it would end an assignment, inside folders included', () => {
    const fixture = dialog_fixture();
    const { dialog, rules, sent } = fixture;
    const current = listing();

    // apps/team/folder_edits.py set_folder_audience drops devon from Competitors and from Pricing, which follows it.
    assert.deepEqual(plain(rules.assignments_lost(current, 8, [23])), [{ user_id: 24, folder_id: 8 }, { user_id: 24, folder_id: 9 }]);
    assert.deepEqual(plain(rules.assignments_lost(current, 8, 'everyone')), []);
    assert.deepEqual(plain(rules.assignments_lost(current, 2, [23, 25])), [{ user_id: 24, folder_id: 2 }]);

    // Clearing devon's chip sends nothing until the question is answered.
    dialog.folder_view = { folder_id: 8, from: 'list' };
    dialog.toggle_audience_person(fixture.folder(8), 24);
    assert.equal(sent.length, 0);
    assert.equal(dialog.confirming, 'audience:8');
    assert.equal(dialog.audience_change.lost.length, 2);
    dialog.save_audience(fixture.folder(8), dialog.audience_change.audience);
    assert.deepEqual(sent.map(request => [request.action, request.params]),
        [['audience', { team_id: 1, folder_id: 8, audience: 'chosen', user_ids: [23] }]]);

    // Adding priya takes the folder from nobody, so it goes at once.
    const widening = dialog_fixture();
    widening.dialog.toggle_audience_person(widening.folder(8), 25);
    assert.deepEqual(widening.sent.map(request => request.params.user_ids), [[23, 24, 25]]);
    assert.equal(widening.dialog.confirming, null);
});

test('stepping back from a folder\'s settings returns to the list where it was left, then closes the dialog', () => {
    const fixture = dialog_fixture();
    const { dialog } = fixture;

    dialog.open_folder(8, 'list', 340);
    assert.deepEqual(plain(dialog.folder_view), { folder_id: 8, from: 'list', title: 'Competitors' });
    // An open question goes first, and the settings stay.
    dialog.confirming = 'folder_delete:8';
    dialog.step_back();
    assert.equal(dialog.confirming, null);
    assert.equal(dialog.folder_view.folder_id, 8);

    dialog.step_back();
    assert.equal(dialog.folder_view, null);
    assert.deepEqual([dialog.scroll_to, dialog.light_folder], [340, '8']);
    assert.equal(fixture.closes(), 0);
    dialog.step_back();
    assert.equal(fixture.closes(), 1);

    // Opened from the reader's menus, the settings go straight back to the reader.
    const from_reader = dialog_fixture();
    from_reader.dialog.folder_view = { folder_id: 2, from: 'reader' };
    from_reader.dialog.step_back();
    assert.equal(from_reader.closes(), 1);
    // Its breadcrumb goes to the list with City Hall brought into view and lit.
    from_reader.dialog.show_folder_list();
    assert.deepEqual([from_reader.dialog.light_folder, from_reader.dialog.scroll_folder_into_view], ['2', true]);
});

test('a change the server refuses shows its message there and the control goes back to the saved value', () => {
    const fixture = dialog_fixture();
    const { dialog, sent } = fixture;
    const city_hall = () => fixture.folder(2);

    dialog.toggle_assignee(city_hall(), 25);
    assert.deepEqual(plain(dialog.shown('assignees:2', city_hall().assignees)), [23, 24, 25]);
    assert.deepEqual(sent[0].params, { team_id: 1, folder_id: 2, user_ids: [23, 24, 25] });
    // common/assetmodel.js make_request hands a refusal to the error callback.
    sent[0].refused({ code: -1, reason: 'assignee_cannot_see', message: 'priya doesn\'t get City Hall.' });
    assert.equal(dialog.errors['assignees:2'], 'priya doesn\'t get City Hall.');
    assert.deepEqual(plain(dialog.shown('assignees:2', city_hall().assignees)), [23, 24]);
    assert.equal(dialog.busy['assignees:2'], undefined);

    // An icon upload's refusal comes back through its success callback, and is a refusal all the same.
    dialog.save_folder_icon(city_hall(), { icon_type: 'emoji', icon_data: 'x', icon_color: '#000000' });
    sent[1].answered({ code: -1, reason: 'invalid_icon', message: 'That icon can\'t be used.' });
    assert.equal(dialog.errors['folder_icon:2'], 'That icon can\'t be used.');
    assert.equal(dialog.shown('folder_icon:2', city_hall().icon), null);
});

test('a draft in one section survives the tab drawing again after a change elsewhere or a teammate\'s change', () => {
    const fixture = dialog_fixture();
    const { dialog, sent, reads } = fixture;
    dialog.folder_view = { folder_id: 2, from: 'list', title: 'City Hall' };
    dialog.drafts['add_site:2'] = 'bayport ledger';
    dialog.drafts['folder_title:2'] = 'City Desk';

    dialog.toggle_assignee(fixture.folder(2), 23);
    sent[0].answered(Object.assign({ code: 1 }, listing(result => { result.folders[1].assignees = [24]; })));
    assert.deepEqual(plain(fixture.folder(2).assignees), [24]);
    assert.deepEqual(plain(dialog.drafts), { 'add_site:2': 'bayport ledger', 'folder_title:2': 'City Desk' });

    // reader.js hears reload:feeds after devon renames Courts, and the open tab reads the folders again.
    const renders = fixture.renders();
    dialog.folders_changed();
    assert.equal(reads.length, 1);
    reads[0].success(listing(result => { result.folders[1].assignees = [24]; result.folders[2].title = 'Rivals'; }));
    assert.equal(fixture.folder(8).title, 'Rivals');
    assert.ok(fixture.renders() > renders);
    assert.deepEqual(plain(dialog.drafts), { 'add_site:2': 'bayport ledger', 'folder_title:2': 'City Desk' });

    // reader_team.js capture_drafts: a field still holding what it was drawn with holds no draft, so a teammate's
    // rename shows in it, and one typed in keeps what was typed.
    const fields = [
        { attrs: { 'data-draft': 'folder_title:2', 'data-saved': 'City Hall' }, value: 'City Desk' },
        { attrs: { 'data-draft': 'folder_title:8', 'data-saved': 'Competitors' }, value: 'Competitors' },
    ];
    fixture.context.$ = (selector, scope) => (typeof selector == 'string' ?
        { each: fn => scope.fields.forEach((field, i) => fn(i, field)) } :
        { attr: name => selector.attrs[name], val: () => selector.value });
    dialog.$modal = { fields };
    dialog.drafts['folder_title:8'] = 'Competitors';
    dialog.capture_drafts();
    assert.deepEqual(plain(dialog.drafts), { 'add_site:2': 'bayport ledger', 'folder_title:2': 'City Desk' });
});

test('a folder deleted while its settings are open lands the tab on the list, saying it was deleted', () => {
    const fixture = dialog_fixture();
    const { dialog, reads } = fixture;
    dialog.open_folder(8, 'list', 120);

    dialog.folders_changed();
    reads[0].success(listing(result => { result.folders = result.folders.slice(0, 2); }));
    assert.equal(dialog.folder_view, null);
    assert.deepEqual(plain(dialog.folder_notice), { title: 'Competitors', can_edit: true });
    assert.equal(dialog.scroll_to, 120);

    // For a member the folder may only have stopped going to them, and the line says that instead.
    const member = dialog_fixture({ changes: result => { result.can_edit = false; } });
    member.dialog.open_folder(2, 'list', 0);
    member.dialog.folders_changed();
    member.reads[0].success(listing(result => { result.can_edit = false; result.folders = [result.folders[0]]; }));
    assert.deepEqual(plain(member.dialog.folder_notice), { title: 'City Hall', can_edit: false });
});

test('deleting a folder says how many folders and sites go with it and which sites stay in another team folder', () => {
    const { rules } = dialog_fixture();

    // apps/team/folder_edits.py delete_team_folder takes Pricing with Competitors. Bayport Council stays in City Hall;
    // Tidewater Journal is in Competitors and Pricing, both going, and counts once.
    assert.deepEqual(plain(rules.delete_effects(listing(), 8)), {
        folders_inside: 1, leaving: 3, staying: [{ feed_title: 'Bayport Council', folder_title: 'City Hall' }],
    });
    assert.deepEqual(plain(rules.delete_effects(listing(), 9)), {
        folders_inside: 0, leaving: 1, staying: [{ feed_title: 'Tidewater Journal', folder_title: 'Competitors' }],
    });
});
