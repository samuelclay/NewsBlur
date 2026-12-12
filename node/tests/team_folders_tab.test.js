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
        NEWSBLUR: { Modal: function () {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        JSON: JSON,
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    // team_folders_tab.test.js: the dialog is made of the settings dialogs' own pieces (common/settings_dialog.js).
    vm.runInNewContext(read('media/js/newsblur/common/settings_dialog.js'), context);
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
    // team_folders_tab.test.js: the viewer is maya (23) unless a test says, as templates/base.html writes it.
    context.NEWSBLUR.Globals = { user_id: options.user_id || 23 };
    const sent = [];
    const reads = [];
    const team_reads = [];
    const team_sent = [];
    const statuses = [];
    let renders = 0;
    let closes = 0;
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: Object.assign({ id: 1, name: 'Harbor Dispatch', status: 'active', role: options.role || 'owner' }, options.team),
        folders: { listing: listing(options.changes), loading: false, again: false, error: null, stale: false },
        // team_folders_tab.test.js: a folder's settings read the team's notification rules for their Notifications
        // group each time they open (reader_team.js open_folder), which these tests leave unanswered.
        notify: { listing: null, checkup: null, loading: false, again: false, error: null, checkup_error: null, paused: null, as_of: null },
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
            fetch_team: (success, failure) => team_reads.push({ success, failure }),
            team_action: (action, params, answered, refused) => team_sent.push({ action, params: plain(params), answered, refused }),
            fetch_team_notifications: () => {},
            fetch_team_notifications_checkup: () => {},
        },
    });
    return {
        context, dialog, sent, reads, team_reads, team_sent, statuses,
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

// team_folders_tab.test.js: reader.js's real time handler, run beside the dialog, with the feed list's reload
// counted instead of made.
function realtime_reader(fixture) {
    const context = fixture.context;
    const feed_list_loads = [];
    const jquery = Object.assign(() => ({ length: 0, removeAttr() {} }), { trim: value => String(value).trim() });
    Object.assign(context, {
        window: { addEventListener() {} },
        $: jquery,
        jQuery: jquery,
        Backbone: { Router: { extend: methods => methods } },
        console: { log() {} },
    });
    vm.runInContext(read('media/js/newsblur/reader/reader.js'), context);
    context._.string = { startsWith: (text, start) => String(text).indexOf(start) === 0 };
    const reader = Object.assign(Object.create(context.NEWSBLUR.Reader), { flags: { reloading_feeds: false } });
    Object.assign(context.NEWSBLUR, {
        reader: reader,
        team_dialog: fixture.dialog,
        log() {},
        assets: { load_feeds: () => feed_list_loads.push(true) },
    });
    return { reader, feed_list_loads };
}

test('a teammate\'s change to the team\'s folders heard while the dialog is saving shows once the save is in', () => {
    const fixture = dialog_fixture();
    const { dialog, sent, reads } = fixture;
    const { reader, feed_list_loads } = realtime_reader(fixture);
    dialog.folder_view = { folder_id: 2, from: 'list', title: 'City Hall' };

    // maya renames City Hall, and devon renames Competitors before her answer is back.
    dialog.rename_folder(fixture.folder(2), 'City Desk');
    assert.equal(reader.flags.reloading_feeds, true);
    reader.handle_realtime_update('devon', 'reload:feeds');
    // reader.js: the feed list keeps its reload for the end of the save (reader_team.js hold_feed_list).
    assert.equal(feed_list_loads.length, 0);
    assert.equal(reads.length, 0);

    // Her answer was made before devon's change, and the folders are read again once it is in.
    sent[0].answered(Object.assign({ code: 1 }, listing(result => { result.folders[1].title = 'City Desk'; })));
    assert.equal(reads.length, 1);
    reads[0].success(listing(result => { result.folders[1].title = 'City Desk'; result.folders[2].title = 'Rivals'; }));
    assert.deepEqual([fixture.folder(2).title, fixture.folder(8).title], ['City Desk', 'Rivals']);
    assert.equal(feed_list_loads.length, 1);

    // The same holds when another tab is showing by the time the teammate's change is heard.
    const elsewhere = dialog_fixture();
    const other = realtime_reader(elsewhere);
    elsewhere.dialog.rename_folder(elsewhere.folder(2), 'City Desk');
    elsewhere.dialog.active_tab = 'members';
    other.reader.handle_realtime_update('devon', 'reload:feeds');
    elsewhere.sent[0].answered(Object.assign({ code: 1 }, listing(result => { result.folders[1].title = 'City Desk'; })));
    assert.equal(elsewhere.reads.length, 1);
    elsewhere.reads[0].success(listing(result => { result.folders[2].title = 'Rivals'; }));
    assert.equal(elsewhere.folder(8).title, 'Rivals');
});

// team_folders_tab.test.js: the dialog's own handlers (reader_team.js bind_events) bound to a page that is only a
// list of them, with the document's listeners and the browser's timers run when a test says. A field is
// {value, attrs}; the team's name field holds name_field.value.
function dialog_events(fixture) {
    const { context, dialog } = fixture;
    const handlers = [];
    const listeners = [];
    const timers = [];
    const team_sent = [];
    const name_field = { value: 'Harbor Dispatch' };
    context.document = {
        addEventListener: (type, listener) => listeners.push({ type, listener }),
        removeEventListener: (type, listener) => listeners.splice(listeners.findIndex(entry => entry.listener === listener && entry.type == type), 1),
    };
    context.setTimeout = callback => timers.push(callback);
    context.NEWSBLUR.utils = { hide_tip() {} };
    context.$ = Object.assign(target => (typeof target == 'string' ?
        { length: target == '.NB-team-name-input' ? 1 : 0, val: () => name_field.value, removeAttr() {} } :
        { is: () => false, val: () => target.value, attr: name => (target.attrs || {})[name], closest: () => ({ length: 0 }) }), {
        trim: value => String(value).trim(),
        contains: () => true,
    });
    dialog.$modal = { on: (type, selector, handler) => handlers.push({ type, selector, handler }) };
    dialog.model.team_action = (action, params) => team_sent.push({ action, params: plain(params) });
    dialog.bind_events();
    return {
        team_sent,
        name_field,
        // The document hears the mouse button, a select's change or a key, before anything in the dialog does.
        press: (type, target) => listeners.filter(entry => entry.type == type).forEach(entry => entry.listener({ type, target: target || {} })),
        trigger: (type, selector, element) => handlers.filter(entry => entry.type == type && entry.selector == selector)
            .forEach(entry => entry.handler.call(element || {}, { preventDefault() {}, stopPropagation() {} })),
        run_timers: () => { while (timers.length) timers.shift()(); },
    };
}

test('the click that ends a name edit reaches what was clicked, and the name is saved once it has', () => {
    const fixture = dialog_fixture();
    const { dialog, sent } = fixture;
    const page = dialog_events(fixture);
    dialog.open_folder(2, 'list', 0);
    const renders = fixture.renders();
    const title_field = value => ({ value, attrs: { 'data-draft': 'folder_title:2', 'data-saved': 'City Hall' } });

    // maya types a new name and clicks the Folders breadcrumb: its mousedown takes the focus from the field.
    page.press('mousedown');
    page.trigger('blur', '.NB-team-folder-title-input', title_field('City Desk'));
    page.press('mouseup');
    // Nothing is drawn while the button is down, so the breadcrumb is still there for the click.
    assert.equal(fixture.renders(), renders);
    assert.equal(sent.length, 0);
    page.trigger('click', '.NB-team-folders-back');
    assert.equal(dialog.folder_view, null);
    page.run_timers();
    assert.deepEqual(sent.map(request => [request.action, request.params]), [['rename', { team_id: 1, folder_id: 2, title: 'City Desk' }]]);
    // The list drew while the field still held the new name (reader_team.js capture_drafts); the answer lets it go.
    dialog.drafts['folder_title:2'] = 'City Desk';
    sent[0].answered(Object.assign({ code: 1 }, listing(result => { result.folders[1].title = 'City Desk'; })));
    assert.equal(fixture.folder(2).title, 'City Desk');
    assert.equal(Object.keys(dialog.drafts).includes('folder_title:2'), false);

    // Leaving the field with the keyboard saves on the next turn; Escape's saved name sends nothing.
    const keyboard = dialog_fixture();
    const keys = dialog_events(keyboard);
    keyboard.dialog.open_folder(2, 'list', 0);
    keys.trigger('blur', '.NB-team-folder-title-input', title_field('City Desk'));
    assert.equal(keyboard.sent.length, 0);
    keys.run_timers();
    assert.equal(keyboard.sent.length, 1);
    keys.trigger('blur', '.NB-team-folder-title-input', title_field('City Hall'));
    keys.run_timers();
    assert.equal(keyboard.sent.length, 1);

    // A click that closes the dialog saves the name at once, as the dialog goes.
    const closing = dialog_fixture();
    const overlay = dialog_events(closing);
    closing.dialog.open_folder(2, 'list', 0);
    overlay.press('mousedown');
    overlay.trigger('blur', '.NB-team-folder-title-input', title_field('City Desk'));
    closing.dialog.handle_modal_closed();
    assert.deepEqual(closing.sent.map(request => request.params.title), ['City Desk']);

    // The team's name waits for the click the same way.
    const team_name = dialog_fixture();
    const owner = dialog_events(team_name);
    owner.name_field.value = 'Harbor Desk';
    owner.press('mousedown');
    owner.trigger('blur', '.NB-team-name-input');
    owner.run_timers();
    assert.equal(owner.team_sent.length, 0);
    owner.press('mouseup');
    owner.run_timers();
    assert.deepEqual(owner.team_sent, [{ action: 'rename', params: { team_id: 1, name: 'Harbor Desk' } }]);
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

test('the owner and managers choose who edits the team\'s folders, a member reads the choice, and a save that fails puts the choice back', () => {
    const { rules } = dialog_fixture();
    // apps/team/models.py Team payload: the setting and whether the viewer may change it. A payload without the
    // setting shows nothing of it.
    assert.deepEqual(plain(rules.members_edit_setting({ role: 'manager', members_edit_folders: false, can_change_members_edit_folders: true })),
        { allowed: false, can_change: true });
    assert.deepEqual(plain(rules.members_edit_setting({ role: 'member', members_edit_folders: true, can_change_members_edit_folders: false })),
        { allowed: true, can_change: false });
    assert.equal(rules.members_edit_setting({ role: 'owner' }), null);

    // devon, a manager, stops members. The card he picked shows while the save is out, and a second pick waits.
    const fixture = dialog_fixture({ role: 'manager', user_id: 24, team: { members_edit_folders: true, can_change_members_edit_folders: true, can_edit_folders: true } });
    const { dialog, team_sent } = fixture;
    const allowed = () => rules.members_edit_setting(dialog.team, dialog.pending_members_edit).allowed;
    dialog.set_members_edit_folders(false);
    assert.deepEqual(team_sent.map(request => [request.action, request.params]), [['members_edit_folders', { team_id: 1, allowed: false }]]);
    assert.equal(allowed(), false);
    dialog.set_members_edit_folders(true);
    assert.equal(team_sent.length, 1);

    // apps/team/models.py Team.set_members_edit_folders refuses a manager made a member while it waited: the saved
    // choice comes back, with why under the cards, and picking again sends it again.
    team_sent[0].answered({ code: -1, reason: 'not_allowed', message: 'Your role on this team can\'t do that.' });
    assert.deepEqual([allowed(), dialog.errors.members_edit_folders], [true, 'Your role on this team can\'t do that.']);
    dialog.set_members_edit_folders(false);
    team_sent[1].answered({ code: 1, team: Object.assign({}, dialog.team, { members_edit_folders: false }) });
    assert.deepEqual([allowed(), dialog.errors.members_edit_folders], [false, undefined]);

    // priya, a member, reads the choice: picking a card sends nothing.
    const member = dialog_fixture({ role: 'member', user_id: 25, team: { members_edit_folders: true, can_change_members_edit_folders: false, can_edit_folders: true } });
    member.dialog.set_members_edit_folders(false);
    assert.equal(member.team_sent.length, 0);
});

test('a member about to leave themselves out of a folder is asked first, since only the owner or a manager can give it back, and the owner and managers aren\'t', () => {
    // Courts goes to maya, devon and priya, and nobody is assigned to it. Budget, inside City Hall, goes to everyone
    // City Hall goes to.
    const courts = result => {
        result.folders.push({ id: 10, parent_id: 1, title: 'Courts', path: ['Courts'], icon: null, audience: [23, 24, 25],
            effective_audience: [23, 24, 25], assignees: [], sites: [] });
    };
    const fixture = dialog_fixture({ role: 'member', user_id: 25, changes: courts });
    const { dialog, rules, sent } = fixture;
    const priya = { user_id: 25, role: 'member' };
    // apps/team/folders.py FolderReach: a member reaches only the folders they get.
    assert.equal(rules.leaves_viewer_out(dialog.folders.listing, 10, [23, 24], priya), true);
    assert.equal(rules.leaves_viewer_out(dialog.folders.listing, 10, [23, 25], priya), false);
    assert.equal(rules.leaves_viewer_out(dialog.folders.listing, 10, [23, 24], { user_id: 24, role: 'manager' }), false);

    // Clearing her own chip asks, and sends nothing until she agrees.
    dialog.folder_view = { folder_id: 10, from: 'list' };
    dialog.toggle_audience_person(fixture.folder(10), 25);
    assert.deepEqual([sent.length, dialog.confirming, dialog.audience_change.leaves_you, dialog.audience_change.lost.length],
        [0, 'audience:10', true, 0]);
    dialog.save_audience(fixture.folder(10), dialog.audience_change.audience);
    assert.deepEqual(sent.map(request => request.params), [{ team_id: 1, folder_id: 10, audience: 'chosen', user_ids: [23, 24] }]);

    // Clearing devon's chip takes the folder from nobody who can't get it back, so it goes at once.
    const others = dialog_fixture({ role: 'member', user_id: 25, changes: courts });
    others.dialog.toggle_audience_person(others.folder(10), 24);
    assert.deepEqual(others.sent.map(request => request.params.user_ids), [[23, 25]]);
    // devon, a manager, still lists and changes a folder he leaves himself out of.
    const manager = dialog_fixture({ role: 'manager', user_id: 24, changes: courts });
    manager.dialog.toggle_audience_person(manager.folder(10), 24);
    assert.deepEqual(manager.sent.map(request => request.params.user_ids), [[23, 25]]);
});

test('a change to a folder no longer theirs reads the folders again and leaves its settings calmly, and Managed by your team stays under the control that asked', () => {
    // priya, a member of a team that lets members edit its folders, with City Hall's settings open.
    const fixture = dialog_fixture({ role: 'member', user_id: 25 });
    const { dialog, sent, reads } = fixture;
    dialog.open_folder(2, 'list', 0);

    // apps/team/folder_edits.py: deleting a folder that holds one she doesn't get is Managed by your team. It shows
    // under Delete, and nothing is read again.
    dialog.delete_folder(fixture.folder(2));
    sent[0].refused({ code: -1, reason: 'managed_by_team', message: 'Managed by your team' });
    assert.deepEqual([dialog.errors['folder_delete:2'], reads.length, dialog.folder_view.folder_id], ['Managed by your team', 0, 2]);

    // devon stopped giving her City Hall a moment ago, so her next change to it is answered as a missing folder
    // (apps/team/folders.py FolderReach). The folders are read again, and the settings close with the calm notice.
    dialog.toggle_assignee(fixture.folder(2), 25);
    sent[1].refused({ code: -1, reason: 'not_found', message: 'That team folder or site wasn\'t found. It may have just been changed.' });
    assert.equal(reads.length, 1);
    reads[0].success(listing(result => { result.folders.splice(1, 1); }));
    assert.deepEqual([dialog.folder_view, plain(dialog.folder_notice), dialog.errors['folder_delete:2'], dialog.errors['assignees:2']],
        [null, { title: 'City Hall', can_edit: true }, undefined, undefined]);

    // The feed list's menus say the server's words too, and read the team's folders again for a missing folder only.
    const { reader, feed_list_loads } = realtime_reader(dialog_fixture({ role: 'member', user_id: 25 }));
    const said = [];
    reader.show_team_menu_error = message => said.push(message);
    const refusal = { reason: 'managed_by_team', message: 'Managed by your team' };
    reader.model = { team_folder_action: (action, data, success, failure) => failure(refusal) };
    reader.team_menu_action('delete', { folder_id: 2 });
    assert.deepEqual([said, feed_list_loads.length], [['Managed by your team'], 0]);
    Object.assign(refusal, { reason: 'not_found', message: 'That team folder or site wasn\'t found. It may have just been changed.' });
    reader.team_menu_action('rename', { folder_id: 2, title: 'City Desk' });
    assert.deepEqual([said.length, feed_list_loads.length], [2, 1]);
});

test('who edits the team\'s folders, changed elsewhere, reaches the open dialog with the folders, and what is being typed stays', () => {
    // priya, a member, has City Hall's settings open with a new name typed, while the team lets members edit.
    const fixture = dialog_fixture({ role: 'member', user_id: 25, team: { members_edit_folders: true, can_change_members_edit_folders: false, can_edit_folders: true } });
    const { dialog, reads, team_reads, rules } = fixture;
    const { reader } = realtime_reader(fixture);
    dialog.folder_view = { folder_id: 2, from: 'list', title: 'City Hall' };
    dialog.drafts['folder_title:2'] = 'City Desk';
    assert.equal(rules.folder_controls(dialog.folders.listing, fixture.folder(2), 'active').rename, true);

    // maya stops members, and everyone is told to reload (apps/team/models.py Team.set_members_edit_folders).
    reader.handle_realtime_update('maya', 'reload:feeds');
    assert.deepEqual([team_reads.length, reads.length], [1, 1]);
    team_reads[0].success({ team: Object.assign({}, dialog.team, { members_edit_folders: false, can_edit_folders: false }) });
    reads[0].success(listing(result => { result.can_edit = false; }));
    assert.equal(rules.members_edit_setting(dialog.team, dialog.pending_members_edit).allowed, false);
    assert.equal(rules.folder_controls(dialog.folders.listing, fixture.folder(2), 'active').rename, false);
    assert.deepEqual([dialog.folder_view.folder_id, dialog.drafts['folder_title:2']], [2, 'City Desk']);

    // devon's dialog has his own change out when it hears it: the team is read once his answer is in, so the read
    // can't be from before his change.
    const manager = dialog_fixture({ role: 'manager', user_id: 24, team: { members_edit_folders: false, can_change_members_edit_folders: true, can_edit_folders: true } });
    const heard = realtime_reader(manager);
    manager.dialog.set_members_edit_folders(true);
    heard.reader.handle_realtime_update('maya', 'reload:feeds');
    assert.equal(manager.team_reads.length, 0);
    manager.team_sent[0].answered({ code: 1, team: Object.assign({}, manager.dialog.team, { members_edit_folders: true }) });
    assert.equal(manager.team_reads.length, 1);
    manager.team_reads[0].success({ team: Object.assign({}, manager.dialog.team, { members_edit_folders: true }) });
    assert.equal(rules.members_edit_setting(manager.dialog.team, manager.dialog.pending_members_edit).allowed, true);
});

test('a read mode picked is asked about first and sent once agreed, shows at once, a second pick waits, a refusal puts the saved mode back, and a viewer who may not edit picks nothing', () => {
    const fixture = dialog_fixture();
    const { dialog, sent } = fixture;
    const city_hall = () => fixture.folder(2);
    const shown = () => dialog.shown('read_mode:2', city_hall().read_mode || 'shared');

    // Picking Read receipts asks first, under the cards, and sends nothing.
    dialog.choose_read_mode(city_hall(), 'receipts');
    assert.deepEqual([sent.length, dialog.confirming, plain(dialog.read_mode_change)], [0, 'read_mode:2', { folder_id: 2, read_mode: 'receipts' }]);
    // Agreed: apps/team/views.py folder_read_mode, with the folder's id; the card shows at once, and a pick waits.
    dialog.save_read_mode(city_hall(), 'receipts');
    assert.deepEqual(sent.map(request => [request.action, request.params]), [['read_mode', { team_id: 1, folder_id: 2, read_mode: 'receipts' }]]);
    assert.equal(shown(), 'receipts');
    dialog.choose_read_mode(city_hall(), 'personal');
    assert.deepEqual([sent.length, dialog.confirming], [1, null]);
    // Refused: the saved mode is back, with why under the cards.
    sent[0].refused({ code: -1, reason: 'not_allowed', message: 'Only the team\'s owner and managers can change the team\'s folders.' });
    assert.deepEqual([shown(), dialog.errors['read_mode:2']], ['shared', 'Only the team\'s owner and managers can change the team\'s folders.']);
    // Asked and agreed again, the answer's listing draws it.
    dialog.choose_read_mode(city_hall(), 'receipts');
    dialog.save_read_mode(city_hall(), 'receipts');
    sent[1].answered(Object.assign({ code: 1 }, listing(result => { result.folders[1].read_mode = 'receipts'; })));
    assert.deepEqual([shown(), city_hall().read_mode, dialog.errors['read_mode:2']], ['receipts', 'receipts', undefined]);
    // The mode a folder has asks nothing; the top level folder is sent without its id.
    dialog.choose_read_mode(city_hall(), 'receipts');
    assert.equal(dialog.confirming, null);
    dialog.choose_read_mode(fixture.folder(1), 'personal');
    dialog.save_read_mode(fixture.folder(1), 'personal');
    assert.deepEqual(sent[2].params, { team_id: 1, read_mode: 'personal' });

    // priya, while the team keeps its folders to the owner and managers, reads the mode and picks nothing.
    const member = dialog_fixture({ role: 'member', user_id: 25, changes: result => { result.can_edit = false; } });
    member.dialog.choose_read_mode(member.folder(2), 'receipts');
    assert.deepEqual([member.sent.length, member.dialog.confirming], [0, null]);
});

test('the question before a read mode switch says what each of the six switches does, naming the folder and how many get it', () => {
    const { rules, context } = dialog_fixture();
    const say = (from, to, people) => {
        const question = rules.read_mode_question(from, to, 'Courts', people || 5);
        return context.interpolate(question.message, question.values);
    };
    // apps/team/read_rows.py: leaving shared, each starts from the team's read status and reads on their own.
    assert.equal(say('shared', 'receipts'), 'Switch Courts to read receipts? The 5 teammates who get it each start from the team\'s read status and read on their own from then on, and see who has read each story.');
    assert.equal(say('shared', 'personal'), 'Switch Courts to personal read status? The 5 teammates who get it each start from the team\'s read status and read on their own from then on, and nobody sees what anyone reads.');
    // Returning to shared, a story any of them read is read for all of them; from personal nobody is named.
    assert.equal(say('receipts', 'shared'), 'Switch Courts back to shared read status? Any story one of the 5 teammates who get it has read becomes read for all of them.');
    assert.equal(say('personal', 'shared'), 'Switch Courts back to shared read status? Any story one of the 5 teammates who get it has read becomes read for all of them, with nobody named as its reader.');
    // Between read receipts and personal, only what is shown changes.
    assert.equal(say('receipts', 'personal'), 'Switch Courts to personal read status? The 5 teammates who get it keep their read status as it is. Only what is shown changes: nobody sees who has read each story any more.');
    assert.equal(say('personal', 'receipts'), 'Switch Courts to read receipts? The 5 teammates who get it keep their read status as it is. Only what is shown changes: from now on everyone sees who has read each story.');
    // A folder only one person gets says so.
    assert.equal(say('personal', 'shared', 1), 'Switch Courts back to shared read status? What the one person who gets it has read becomes the team\'s read status, with nobody named as its reader.');
    // How many get a folder: everyone on the team for the whole team, else its effective audience.
    const current = listing();
    assert.deepEqual([rules.folder_people(current, current.folders[1]), rules.folder_people(current, current.folders[3])], [3, 2]);
});

test('a folder\'s settings name its sites that some of its people read in a more shared mode because another listed folder holds them too, and how many get both', () => {
    const { rules } = dialog_fixture();
    const notes = (result, index) => plain(rules.more_shared_sites(result, result.folders[index]));

    // City Hall on read receipts: Bayport Council is in Competitors too, shared, which only maya and devon of its three get.
    const receipts = listing(result => { result.folders[1].read_mode = 'receipts'; });
    assert.deepEqual(notes(receipts, 1), [
        { feed_id: 412, feed_title: 'Bayport Council', folder_title: 'Competitors', mode: 'shared', count: 2, everyone: false },
    ]);
    // Competitors personal: everyone who gets it gets City Hall (shared) and Pricing (read receipts) too, and a site in
    // both is read in the most shared, City Hall's.
    const personal = listing(result => {
        result.folders[2].read_mode = 'personal';
        result.folders[3].read_mode = 'receipts';
    });
    assert.deepEqual(notes(personal, 2), [
        { feed_id: 412, feed_title: 'Bayport Council', folder_title: 'City Hall', mode: 'shared', count: 2, everyone: true },
        { feed_id: 9, feed_title: 'Tidewater Journal', folder_title: 'Pricing', mode: 'receipts', count: 2, everyone: true },
    ]);
    // A less shared folder beside it changes nothing, and a folder the listing doesn't hold isn't named.
    assert.deepEqual(notes(listing(result => { result.folders[2].read_mode = 'personal'; }), 1), []);
    assert.deepEqual(notes(listing(result => {
        result.folders[1].read_mode = 'receipts';
        result.folders = result.folders.slice(0, 2);
    }), 1), []);
});
