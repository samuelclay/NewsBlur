const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_read_status.test.js: the rules run with gettext's English, as the page runs them with the language's.
globalThis.gettext = text => text;
globalThis.ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
globalThis.interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

const rules = require('../../media/js/newsblur/common/team_read_status.js');

const plain = value => JSON.parse(JSON.stringify(value));

// team_read_status.test.js: Harbor Dispatch as the feed list's team_folders describe it
// (apps/reader/views.py _team_folder_keys): maya owns it, devon manages, priya, jordan and noor are members.
const MEMBERS = [
    { user_id: 23, username: 'maya' }, { user_id: 24, username: 'devon' }, { user_id: 25, username: 'priya' },
    { user_id: 26, username: 'jordan' }, { user_id: 27, username: 'noor' },
];
const MAYA = 23;
const PRIYA = 25;
const CITY_HALL = { id: 2, path: ['Harbor Dispatch', 'City Hall'], read_mode: 'shared', audience: 'everyone', assignees: [23, 24] };

test('a story row names who read it first, says how many more did, and says nothing when nobody has or it is no team story', () => {
    const pill = (team_reads, viewer_id) => rules.pill(team_reads, MEMBERS, viewer_id || PRIYA, 'en');

    // apps/team/reads.py: team_reads is absent on a story that is not a team story for this viewer, and [] on one
    // nobody has read.
    assert.equal(pill(undefined), null);
    assert.equal(pill(null), null);
    assert.equal(pill([]), null);

    assert.equal(pill([[24, 1000]]).text, 'Read by devon');
    // A story marked unread again keeps its readers; the pill is about who has seen it, not its read state.
    const three = pill([[26, 3000], [24, 1000], [27, 2000]]);
    assert.equal(three.text, 'Read by devon and 2 others');
    assert.equal(three.tip, 'Read by devon, noor, and jordan');
    assert.equal(pill([[24, 1000], [26, 2000]]).text, 'Read by devon and 1 other');

    // The viewer is "you", wherever they are in the order.
    assert.equal(pill([[PRIYA, 1000]]).text, 'Read by you');
    assert.equal(pill([[24, 1000], [PRIYA, 2000]]).tip, 'Read by devon and you');

    // Someone who has left the team is still listed while the server lists them, without a name the feed list no
    // longer carries.
    assert.equal(pill([[99, 1000]]).text, 'Read by a former teammate');
    assert.equal(pill([[99, 1000], [24, 2000]]).text, 'Read by a former teammate and 1 other');
    assert.equal(pill([[99, 1000], [24, 2000], [98, 3000]]).tip, 'Read by devon and 2 former teammates');
});

test('a row in a read receipts site counts who of those who get the site have read it, the viewer like anyone, a teammate heard reading it counts at once, and a personal site says nothing of anyone', () => {
    // apps/reader/views.py _team_folder_keys: team_site_receivers, everyone whose reads of the site the team records.
    const RECEIVERS = [23, 24, 25, 26, 27];
    const pill = (team_reads, mode, receivers) => {
        const found = rules.pill(team_reads, MEMBERS, MAYA, 'en', {}, mode, receivers || RECEIVERS);
        return found && [found.text, found.tip];
    };
    const line = (team_reads, mode) => rules.read_by_line(team_reads, MEMBERS, MAYA, 1796000500, {}, mode, RECEIVERS)
        .map(reader => reader.name);

    // devon and maya read it; jordan did too, before Courts stopped going to him.
    const reads = [[24, 1796000000], [23, 1796000100], [26, 1796000050]];
    assert.deepEqual(pill(reads, 'receipts', [23, 24, 25, 27]), ['2 of 4 read', 'Read by devon and you']);
    assert.deepEqual(pill(reads, 'receipts'), ['3 of 5 read', 'Read by devon, jordan, and you']);
    assert.deepEqual(line(reads, 'receipts'), ['devon', 'jordan', 'you']);
    // Nobody who gets it has read it: no pill.
    assert.equal(pill([[99, 1796000000]], 'receipts'), null);
    assert.equal(pill([], 'receipts'), null);

    // reader.js heard_team_reader: noor reads it while the list is open, and the story is listed with one more reader.
    assert.deepEqual(pill(rules.with_reader(reads, 27, 1796000400), 'receipts'), ['4 of 5 read', 'Read by devon, jordan, you, and noor']);

    // A personal site shows nothing of anyone's reading, whatever a story carries, and a shared one names them.
    assert.equal(pill(reads, 'personal'), null);
    assert.deepEqual(line(reads, 'personal'), []);
    assert.deepEqual(pill(reads, 'shared'), ['Read by devon and 2 others', 'Read by devon, jordan, and you']);
});

test('a team folder in read receipts or personal mode carries a mark saying its mode in the feed list, a shared one none, and a folder holding folders of other modes is read as mixed', () => {
    assert.deepEqual(plain(rules.mode_mark('receipts')),
        { icon: 'receipts', tip: 'Read receipts. You each keep your own read status and see who has read each story.' });
    assert.deepEqual(plain(rules.mode_mark('personal')),
        { icon: 'personal', tip: 'Personal read status. You each keep your own read status and nobody sees what you read.' });
    assert.equal(rules.mode_mark('shared'), null);

    // The feed list's team_folders, by flat path, each with its full path.
    const folder = (path, read_mode) => ({ path: ['Harbor Dispatch'].concat(path), read_mode: read_mode });
    const team_folders = {
        'Harbor Dispatch': folder([], 'shared'), 'Harbor Dispatch - Courts': folder(['Courts'], 'receipts'),
        'Harbor Dispatch - Courts - Appeals': folder(['Courts', 'Appeals'], 'personal'),
        'Harbor Dispatch - Transit': folder(['Transit'], 'shared'), 'Harbor Dispatch - Schools': folder(['Schools'], 'personal'),
    };
    const mode = flat => rules.folder_mode(team_folders[flat], team_folders);
    assert.equal(mode('Harbor Dispatch'), 'mixed');
    assert.equal(mode('Harbor Dispatch - Courts'), 'own');
    assert.equal(mode('Harbor Dispatch - Transit'), 'shared');
    assert.equal(mode('Harbor Dispatch - Schools'), 'personal');
});

// team_read_status.test.js: Harbor Dispatch's folders as the feed list's team_folders give them to priya, and how
// she reads each site (apps/reader/views.py _team_folder_keys): City Hall is shared with everyone, Transit shared
// with maya, devon and priya, Courts has read receipts, and Schools, with Districts inside it, is personal. Schools
// holds 501 and 502 of its own, which are in no other folder, so they are in none of her team keys.
const RIVER_FOLDERS = {
    'Harbor Dispatch': { id: 1, root: true, path: ['Harbor Dispatch'], read_mode: 'shared', audience: 'everyone', assignees: [] },
    'Harbor Dispatch - City Hall': CITY_HALL,
    'Harbor Dispatch - Transit': { id: 6, path: ['Harbor Dispatch', 'Transit'], read_mode: 'shared', audience: [23, 24, 25], assignees: [] },
    'Harbor Dispatch - Courts': { id: 3, path: ['Harbor Dispatch', 'Courts'], read_mode: 'receipts', audience: [23, 24, 25], assignees: [25] },
    'Harbor Dispatch - Schools': { id: 7, path: ['Harbor Dispatch', 'Schools'], read_mode: 'personal', audience: 'everyone', assignees: [27] },
    'Harbor Dispatch - Schools - Districts': { id: 9, path: ['Harbor Dispatch', 'Schools', 'Districts'], read_mode: 'personal', audience: 'everyone', assignees: [] },
};
const RIVER_KEYS = {
    team_sites: { 84: 'shared', 113: 'shared', 70: 'shared', 69: 'receipts' },
    team_site_readers: { 84: MEMBERS.map(member => member.user_id), 113: MEMBERS.map(member => member.user_id), 70: [23, 24, 25] },
};

// team_read_status.test.js: the banner over a team folder's river as views/story_titles_view.js places it, with the
// reader on that folder's river reading these sites (reader.js open_list_feed_ids), and the feed list's keys as
// RIVER_KEYS gives them unless the test gives its own.
function river_banner(flat_path, feed_ids, keys) {
    const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
    const context = { NEWSBLUR: { Views: {}, team_read_status: rules }, gettext, ngettext, interpolate };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    context.Backbone = { View: { extend: methods => ({ prototype: methods }) } };
    vm.runInNewContext(read('media/js/newsblur/views/story_titles_view.js'), context);
    const team = Object.assign({ team_name: 'Harbor Dispatch', members: MEMBERS, can_edit: false }, RIVER_FOLDERS['Harbor Dispatch']);
    context.NEWSBLUR.assets = Object.assign({ team_folders: RIVER_FOLDERS, team_root: () => team }, keys || RIVER_KEYS);
    context.NEWSBLUR.reader = {
        flags: { river_view: true },
        active_folder: { team_folder: () => RIVER_FOLDERS[flat_path] },
        open_list_feed_ids: () => feed_ids,
    };
    const place = context.NEWSBLUR.Views.StoryTitlesView.prototype.team_banner_place();
    return rules.banner({
        kind: place.kind, entry: place.entry, mode: place.mode, people: place.people, shared: place.shared,
        team_name: 'Harbor Dispatch', members: MEMBERS, viewer_id: PRIYA, language: 'en',
    }).sentences[0];
}

test('a team folder\'s banner says how its sites are read for the viewer, so a personal folder holding a site also in a shared folder never says nobody sees what you read', () => {
    const nobody_sees = 'Training, saved stories and settings here are the team\'s. You each keep your own read status here, and nobody sees what you read.';
    // Schools with sites of its own only is personal through and through, and so is a folder with no sites yet.
    assert.equal(river_banner('Harbor Dispatch - Schools', [501, 502]), nobody_sees);
    assert.equal(river_banner('Harbor Dispatch - Schools - Districts', []), nobody_sees);

    // City Hall's 84 added to Schools: priya reads it with the team there too, so the river says how many sites are
    // shared. A site in Schools and Districts both is counted once.
    const one_shared = 'Training, saved stories and settings here are the team\'s. Reads of 1 site here are shared with the team, and you each keep your own read status for the rest.';
    assert.equal(river_banner('Harbor Dispatch - Schools', [501, 502, 84]), one_shared);
    assert.equal(river_banner('Harbor Dispatch - Schools', [501, 84, 84]), one_shared);
    assert.match(river_banner('Harbor Dispatch - Schools', [501, 84, 113]), /Reads of 2 sites here are shared/);

    // Courts' 69 in Districts has read receipts for her: her reading of it is seen, so nothing says nobody sees it.
    assert.equal(river_banner('Harbor Dispatch - Schools - Districts', [502, 69]),
        'Training, saved stories and settings here are the team\'s. You each keep your own read status here.');

    // Every site of the river shared: it counts the teammates who read all of them with the team, not who gets
    // Schools, since a teammate who gets Schools but not Transit reads Transit's 70 on their own.
    assert.equal(river_banner('Harbor Dispatch - Schools', [70]),
        'Reads, training and saved stories here are the team\'s, so a story read by any of you is read for all 3 of you.');
    // A shared folder still counts who gets it.
    assert.match(river_banner('Harbor Dispatch - City Hall', [84, 113]), /read for all 5 of you\.$/);
});

// team_read_status.test.js: a team folder's row in the feed list as views/folder_view.js draws it, holding these
// items (models/folders.js: a site, or a folder inside it), with priya's team keys.
function feed_list_mark(entry, items) {
    const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
    const context = { NEWSBLUR: { Views: {}, team_read_status: rules }, gettext, ngettext, interpolate };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/vendor/backbone-1.0.0.js'), context);
    vm.runInNewContext(read('media/js/newsblur/views/folder_view.js'), context);
    const made = [];
    context.$ = () => ({ append: element => made.push(element), before() {}, addClass() {}, html() {} });
    context.$.make = (tag, attributes) => attributes || {};
    context.NEWSBLUR.assets = Object.assign({ team_root: () => ({ members: MEMBERS }) }, RIVER_KEYS);
    const view = Object.assign(Object.create(context.NEWSBLUR.Views.Folder.prototype), {
        team_folder: entry,
        $el: { addClass() {} },
        $: () => ({ eq: () => ({ addClass() {} }) }),
        collection: {
            map: draw => items.map(item => draw(typeof item == 'number' ?
                { is_feed: () => true, feed: { id: item } } : { is_feed: () => false })),
        },
    });
    view.render_team_folder();
    const mark = made.find(attributes => /NB-team-mode-mark/.test(attributes.className));
    return mark && mark['data-tip'];
}

test('a river whose sites are shared with different teammates names no number of readers, so it never understates who sees a read', () => {
    // apps/reader/views.py _team_folder_keys: Transit's 70 is read with devon and priya, and a site of a second
    // shared folder, 71, with priya and jordan. Both sit in Schools too, so priya, the viewer, is all they share.
    const keys = {
        team_sites: { 70: 'shared', 71: 'shared' },
        team_site_readers: { 70: [24, 25], 71: [25, 26] },
    };
    const by_site = 'Reads, training and saved stories here are the team\'s, so a story read here is read for every teammate its site is shared with.';
    assert.equal(river_banner('Harbor Dispatch - Schools', [70, 71], keys), by_site);
    // A shared folder's sites read with different teammates say no number either; the same readers everywhere do.
    assert.equal(river_banner('Harbor Dispatch - Transit', [70, 71], keys), by_site);
    assert.match(river_banner('Harbor Dispatch - Schools', [70], keys), /a story either of you reads is read for both of you\.$/);
});

test('a team folder with no sites yet whose folders are read in different ways says so of its folders, with no count of sites', () => {
    // The team's top level folder before any site is in it: its folders are shared, read receipts and personal.
    assert.equal(river_banner('Harbor Dispatch', []),
        'Training, saved stories and settings here are the team\'s. Reads are shared in some of its folders, and you each keep your own in others.');
});

test('a personal or read receipts folder\'s mark in the feed list says how many of its own sites the viewer reads in a more shared way because another folder holds them', () => {
    // Who is assigned is drawn after the mark, and isn't asked of here.
    const schools = Object.assign({}, RIVER_FOLDERS['Harbor Dispatch - Schools'], { assignees: [] });
    const courts = Object.assign({}, RIVER_FOLDERS['Harbor Dispatch - Courts'], { assignees: [] });
    assert.equal(feed_list_mark(schools, [501, 502, 'Districts']),
        'Personal read status. You each keep your own read status and nobody sees what you read.');
    // City Hall's 84 in Schools; Transit's 70 inside Districts has its own mark, not Schools'.
    assert.equal(feed_list_mark(schools, [501, 84, 'Districts']),
        'Personal read status. You each keep your own read status and nobody sees what you read, except on 1 site that is also in a shared or read receipts folder.');
    assert.match(feed_list_mark(schools, [501, 84, 69]), /except on 2 sites that are also in shared or read receipts folders\.$/);
    // A read receipts folder holding a site read with receipts elsewhere is read as it says; a shared site isn't.
    assert.equal(feed_list_mark(courts, [69]),
        'Read receipts. You each keep your own read status and see who has read each story.');
    assert.equal(feed_list_mark(courts, [69, 113]),
        'Read receipts. You each keep your own read status and see who has read each story, except on 1 site that is also in a shared folder.');
    assert.equal(feed_list_mark(Object.assign({}, CITY_HALL, { assignees: [] }), [84, 113]), undefined);
});

test('a reader who has left the team is named as the story list names them, and one it doesn\'t name is a former teammate', () => {
    // apps/reader/views.py team_former_readers: readers on the page who are no longer on the team, by user id as a
    // string. A deleted account has no entry.
    const former = { 99: 'tomas' };
    assert.equal(rules.pill([[99, 1000]], MEMBERS, PRIYA, 'en', former).text, 'Read by tomas');
    assert.equal(rules.pill([[99, 1000], [24, 2000], [98, 3000]], MEMBERS, PRIYA, 'en', former).tip,
        'Read by tomas, devon, and 1 former teammate');
    assert.deepEqual(rules.read_by_line([[98, 900], [99, 1000]], MEMBERS, PRIYA, 1000, former).map(reader => reader.name),
        ['a former teammate', 'tomas']);
    // Someone back on the team is named as a teammate, whatever an older page called them.
    assert.equal(rules.pill([[24, 1000]], MEMBERS, PRIYA, 'en', { 24: 'devon_old' }).text, 'Read by devon');
});

test('a story saved for the team says who saved it, the viewer as you, and a person\'s own save says nothing', () => {
    // apps/team/saves.py: team_saved_by is on a story only when the save shown is the team's.
    assert.equal(rules.saved_by_text({ user_id: 25, username: 'priya' }, MAYA), 'Saved for the team by priya');
    assert.equal(rules.saved_by_text({ user_id: 25, username: 'priya' }, PRIYA), 'Saved for the team by you');
    assert.equal(rules.saved_by_text({ user_id: 25, username: 'priya' }, MAYA, true), 'Saved for the team by priya:');
    assert.equal(rules.saved_by_text(undefined, MAYA), null);
});

test('the open story lists every reader first reader first, with how long ago each read it', () => {
    const now = 1000000;
    const line = rules.read_by_line([[24, now - 7200], [MAYA, now - 30], [27, now - 3 * 86400]], MEMBERS, MAYA, now);
    assert.deepEqual(line.map(reader => [reader.name, reader.when]), [
        ['noor', '3 days ago'], ['devon', '2 hours ago'], ['you', 'just now'],
    ]);
    assert.deepEqual(rules.read_by_line(undefined, MEMBERS, MAYA, now), []);
});

test('the banner says whose folder it is, how many people share its reading, who is assigned, and offers settings only to who can change them', () => {
    const banner = options => plain(rules.banner(Object.assign({
        kind: 'folder', entry: CITY_HALL, team_name: 'Harbor Dispatch', members: MEMBERS, viewer_id: MAYA, can_edit: true,
    }, options)));

    assert.deepEqual(banner({}), {
        title: 'Team folder of Harbor Dispatch.',
        sentences: ['Reads, training and saved stories here are the team\'s, so a story read by any of you is read for all 5 of you.'],
        assigned: 'Assigned to you and devon.',
        assignee_ids: [23, 24],
        settings: true,
    });
    // A member gets no link to settings they can't change.
    const member = banner({ viewer_id: PRIYA, can_edit: false });
    assert.equal(member.settings, false);
    assert.equal(member.assigned, 'Assigned to maya and devon.');

    // Nobody assigned: nothing about it.
    assert.equal(banner({ entry: Object.assign({}, CITY_HALL, { assignees: [] }) }).assigned, null);

    // A folder chosen for some teammates counts those it goes to; a team of two and the owner alone read differently.
    const chosen = audience => banner({ entry: Object.assign({}, CITY_HALL, { audience: audience }) }).sentences[0];
    assert.match(chosen([23, 24, 26]), /read for all 3 of you\.$/);
    assert.equal(chosen([23, 24]), 'Reads, training and saved stories here are the team\'s, so a story either of you reads is read for both of you.');
    assert.equal(banner({ members: MEMBERS.slice(0, 1) }).sentences[0], 'Reads, training and saved stories here are the team\'s. You\'re the only one reading here for now, and a teammate who gets it later sees what you\'ve read.');

    // The top level folder and a site name themselves; a site counts everyone who reads it with the team.
    assert.equal(banner({ entry: Object.assign({}, CITY_HALL, { id: 1, root: true, path: ['Harbor Dispatch'] }) }).title,
        'The team folders of Harbor Dispatch.');
    const site = banner({ kind: 'site', people: 2, folder_title: 'City Hall', mode: 'shared' });
    assert.equal(site.title, 'Team site of Harbor Dispatch, in City Hall.');
    assert.match(site.sentences[0], /read for both of you\.$/);
    // A team with no folders yet has a top level folder without an id, whose settings can't be opened.
    assert.equal(banner({ entry: Object.assign({}, CITY_HALL, { id: null, root: true }) }).settings, false);
    // A read receipts or personal folder says each of them keeps their own read status, and what stays the team's.
    assert.equal(banner({ entry: Object.assign({}, CITY_HALL, { read_mode: 'receipts' }) }).sentences[0],
        'Training, saved stories and settings here are the team\'s. You each keep your own read status here, and see who has read each story.');
    assert.equal(banner({ entry: Object.assign({}, CITY_HALL, { read_mode: 'personal' }) }).sentences[0],
        'Training, saved stories and settings here are the team\'s. You each keep your own read status here, and nobody sees what you read.');
});

test('a mark as read asks first only when it reaches another teammate, counting each teammate once across its sites', () => {
    // apps/reader/views.py _team_folder_keys: everyone who reads each shared team site with the team, the viewer and
    // the owner included.
    const readers = { 84: [23, 24, 25, 26, 27], 113: [23, 24, 25, 26, 27], 295: [23, 24, 26], 500: [23] };

    const site = rules.mark_question([84], readers, MAYA);
    assert.equal(site.teammates, 4);
    assert.equal(site.mixed, false);
    assert.equal(site.text, 'Mark these stories read for you and the 4 teammates who read them? You can undo it for 7 days.');

    // The same teammates reading two of the sites count once; a site only some read adds nobody new.
    assert.equal(rules.mark_question([84, 113, 295], readers, MAYA).teammates, 4);
    assert.equal(rules.mark_question([295], readers, PRIYA).teammates, 3);
    assert.equal(rules.mark_question([295], readers, 24).text,
        'Mark these stories read for you and the 2 teammates who read them? You can undo it for 7 days.');

    // Private sites in the same mark are marked as always, and the question says the team part is the team sites'.
    const mixed = rules.mark_question([7, 84, '9'], readers, MAYA);
    assert.equal(mixed.mixed, true);
    assert.equal(mixed.text, 'Mark these stories read? Team sites among them are read for the 4 teammates who read them too, and you can undo that for 7 days.');

    // A whole site or folder is named; a mark of some of its stories is "these stories".
    assert.equal(rules.mark_question([84], readers, MAYA, 'City Hall').text,
        'Mark City Hall read for you and the 4 teammates who read it? You can undo it for 7 days.');
    assert.equal(rules.mark_question([7, 84], readers, MAYA, 'All Site Stories').text,
        'Mark All Site Stories read? Team sites in it are read for the 4 teammates who read them too, and you can undo that for 7 days.');

    // A read receipts or personal site (69, 103) is in no one's team_site_readers: marking it is the viewer's own, so
    // nothing is asked of it alone, and beside a shared site only the shared one's readers are counted.
    assert.equal(rules.mark_question([69], readers, MAYA), null);
    assert.equal(rules.mark_question([69, 103], readers, MAYA, 'Courts'), null);
    assert.equal(rules.mark_question([69, 103, 295], readers, MAYA, 'Harbor Dispatch').teammates, 2);

    // Nothing new is asked with no team site in it, when the viewer is the only one reading it, or on no team.
    assert.equal(rules.mark_question([7, 9], readers, MAYA), null);
    assert.equal(rules.mark_question([500], readers, MAYA), null);
    assert.equal(rules.mark_question([84], {}, MAYA), null);
    assert.equal(rules.everything_note({}, MAYA), null);
    assert.equal(rules.everything_note(readers, PRIYA),
        'Team sites are marked read for the 4 teammates who read them too. You can undo that for 7 days.');
});

test('the notice after a mark offers Undo when the server kept one, and points to the Activity tab when the mark ran as a task', () => {
    const marked = { code: 1, team_undo_id: 12, teammates: 4 };
    // apps/team/views.py undo_mark_read: anyone on the team can undo any teammate's bulk mark for 7 days, from the
    // team's Activity tab, which everyone on the team has.
    assert.deepEqual(plain(rules.mark_notice(marked, { kind: 'read', scope: 'all', title: 'City Hall' })), {
        undo_id: 12, kind: 'read', text: 'Marked City Hall read for you and 4 teammates',
        later: 'Anyone on the team can undo it from the team\'s Activity tab for 7 days.',
    });
    assert.equal(rules.mark_notice(marked, { scope: 'some', title: 'City Hall' }).text, 'Marked stories in City Hall read for you and 4 teammates');
    assert.equal(rules.mark_notice({ code: 1, team_undo_id: 3, teammates: 1 }, { scope: 'everything' }).text, 'Marked everything read for you and 1 teammate');
    // apps/reader/views.py mark_story_hashes_as_read with team_bulk: chosen stories, as a group of a list in relevance
    // order marks them, counted in native plurals, the stories and the teammates each.
    assert.deepEqual(plain(rules.mark_notice({ code: 1, team_undo_id: 41, teammates: 3 }, { kind: 'read_stories', stories: 120, reach: 3 })), {
        undo_id: 41, kind: 'read_stories', text: 'Marked 120 stories read for you and 3 teammates',
        later: 'Anyone on the team can undo it from the team\'s Activity tab for 7 days.',
    });
    assert.equal(rules.mark_notice({ code: 1, team_undo_id: 42, teammates: 1 }, { kind: 'read_stories', stories: 1 }).text,
        'Marked 1 story read for you and 1 teammate');
    assert.equal(rules.undo_result({ code: 1, restored_feed_ids: [84], unchanged_feed_ids: [] }, 'read_stories').text,
        'Undone. Those stories are unread again for everyone.');
    // apps/team/reads.py CHOSEN_STORIES_LIMIT: a mark of more team stories than one undo keeps is made with no undo.
    assert.equal(rules.undo_limit_text({ code: 1, team_undo_reason: 'too_many_stories', team_undo_limit: 2000 }),
        'A mark of more than 2000 stories can\'t be undone from the team\'s Activity tab.');
    assert.equal(rules.undo_limit_text({ code: 1, team_undo_id: 41, teammates: 3 }), null);
    assert.equal(rules.undo_limit_text(null), null);

    // apps/reader/views.py mark_stories_as_unread: a folder or everything by days runs as a task and answers without
    // an undo id, so there is no Undo button that cannot work.
    const task = rules.mark_notice({ code: 1, async: true }, { kind: 'unread_days', scope: 'all', title: 'City Hall', reach: 4 });
    assert.equal(task.undo_id, null);
    assert.equal(task.text, 'Marking recent stories in City Hall unread for the team');
    // The task logs an undo only if it changes a story, which its answer can't say yet.
    assert.equal(task.later, 'If it changes any story, anyone on the team can undo it from the team\'s Activity tab for 7 days.');
    assert.equal(task.activity_link, true);

    // No notice when no other teammate was reached, no team site changed, or the mark failed.
    assert.equal(rules.mark_notice({ code: 1, team_undo_id: 5, teammates: 0 }, {}), null);
    assert.equal(rules.mark_notice({ code: 1 }, { reach: 4 }), null);
    assert.equal(rules.mark_notice({ code: 1, async: true }, { reach: 0 }), null);
    assert.equal(rules.mark_notice({ code: -1, team_undo_id: 5, teammates: 2 }, {}), null);
});

test('Undo says what it put back, shows the server\'s own message for each refusal, and offers itself again when no answer came', () => {
    // apps/team/views.py FAILURE_MESSAGES: each reason undo_mark_read refuses with comes with its own message.
    const refusals = {
        not_found: 'That team or teammate wasn\'t found.',
        undo_not_found: 'That change wasn\'t found.',
        not_allowed: 'Your role on this team can\'t do that.',
        already_undone: 'That change was already undone.',
        undo_expired: 'That change is more than 7 days old, so it can\'t be undone.',
    };
    for (const [reason, message] of Object.entries(refusals)) {
        assert.deepEqual(plain(rules.undo_result({ code: -1, reason: reason, message: message }, 'read')),
            { ok: false, retry: false, reason: reason, text: message }, reason);
    }

    assert.deepEqual(plain(rules.undo_result(undefined, 'read')),
        { ok: false, retry: true, text: 'That didn\'t go through. Check your connection and try again.' });
    assert.equal(rules.undo_result({ code: 1, restored_feed_ids: [84, 113], unchanged_feed_ids: [] }, 'read').text,
        'Undone. Those stories are unread again for everyone.');
    assert.equal(rules.undo_result({ code: 1, restored_feed_ids: [84], unchanged_feed_ids: [] }, 'unread_days').text,
        'Undone. Those stories are read again for everyone.');
    assert.equal(rules.undo_result({ code: 1, restored_feed_ids: [84], unchanged_feed_ids: [113] }, 'read').text,
        'Undone, except on 1 site someone read again since.');
    assert.equal(rules.undo_result({ code: 1, restored_feed_ids: [], unchanged_feed_ids: [113] }, 'read').text,
        'Nothing was undone: someone read those sites again since.');
});

test('only an Activity entry for a bulk read or unread the server still keeps an undo record for offers Undo', () => {
    const entry = (action, undoable, details) => ({ action: action, undoable: undoable, details: details || { undo_id: 7 } });
    assert.equal(rules.activity_offers_undo(entry('sites_marked_read', true)), true);
    assert.equal(rules.activity_offers_undo(entry('sites_marked_unread', true)), true);
    assert.equal(rules.activity_offers_undo(entry('stories_marked_read', true)), true);
    // apps/team/views.py activity: undoable is false once undone or expired, and absent on every other entry.
    assert.equal(rules.activity_offers_undo(entry('stories_marked_read', false)), false);
    assert.equal(rules.activity_offers_undo(entry('sites_marked_read', false)), false);
    assert.equal(rules.activity_offers_undo(entry('sites_read_undone', true)), false);
    assert.equal(rules.activity_offers_undo(entry('folder_renamed', undefined)), false);
    assert.equal(rules.activity_offers_undo(entry('sites_marked_read', true, {})), false);

    // A refusal belongs to the entry Undo was pressed on, not to the entry saying the same record was undone.
    assert.equal(rules.undo_entry(entry('sites_marked_read', false)), true);
    assert.equal(rules.undo_entry(entry('sites_read_undone', undefined)), false);
});

test('an open list follows a team site marked or put back as a whole elsewhere, but not a story read on its own, a site of one\'s own, or a story this client just changed', () => {
    // apps/reader/views.py _team_folder_keys team_sites: the team sites this person sees, with their read mode.
    const team_sites = { 84: 'shared', 113: 'shared', 459: 'shared' };
    const now = 1000000;

    // A teammate marked City Hall's sites read: the team sites the list shows follow, from refresh: or reload:feeds.
    assert.deepEqual(rules.bulk_change_sites(['84', '113', '7'], [84, 113, 7, 459], team_sites), [84, 113]);
    assert.deepEqual(rules.bulk_change_sites(null, [84, 7, 459], team_sites), [84, 459]);
    // A feed: right after one of the site's own stories was read is that story's, already followed story by story.
    const messages = {};
    rules.heard_story_message(messages, 84, now - 500);
    assert.equal(rules.feed_message_is_single_read(messages, 84, now), true);
    rules.heard_story_message(messages, 113, now - 5000);
    assert.equal(rules.feed_message_is_single_read(messages, 113, now), false);
    // Sites the list doesn't show, and sites of one's own, are never followed: no request on no team.
    assert.deepEqual(rules.bulk_change_sites([113], [84], team_sites), []);
    assert.deepEqual(rules.bulk_change_sites([7], [7], {}), []);

    // Each loaded story takes the server's state: read when no longer unread, unread again after an undo.
    const answer = rules.unread_answer([['84:a', 900]], 'newest');
    assert.equal(rules.followed_read_status({ story_hash: '84:b', story_timestamp: '800', read_status: 0 }, answer, now), 1);
    assert.equal(rules.followed_read_status({ story_hash: '84:a', story_timestamp: '900', read_status: 1 }, answer, now), 0);
    assert.equal(rules.followed_read_status({ story_hash: '84:a', story_timestamp: '900', read_status: 0 }, answer, now), null);
    // A story read here a moment ago keeps what this client did, as its mark may still be on its way.
    assert.equal(rules.followed_read_status({ story_hash: '84:a', read_status: 1, local_read_change_at: now - 2000 }, answer, now), null);
    assert.equal(rules.followed_read_status({ story_hash: '84:a', read_status: 1, local_read_change_at: now - 20000 }, answer, now), 0);
});

// team_read_status.test.js: views/story_detail_view.js's Read by line on a page that records what the view asks of
// its story's document, with the team the feed list has now (assets.team_root, null once the person is on no team).
function read_by_view(team) {
    const asked = [];
    const lines = [];
    const made = (tag, attributes, children) => {
        const node = { tag, attributes, children, text() { return node; }, 0: {} };
        return node;
    };
    const jquery = Object.assign(() => ({}), { make: made });
    const context = {
        $: jquery,
        jQuery: jquery,
        Backbone: { View: { extend: methods => methods } },
        gettext: text => text,
        ngettext: globalThis.ngettext,
        interpolate: globalThis.interpolate,
        NEWSBLUR: {
            Views: { Folder: { make_face: () => ({}) } },
            utils: { interpolate_nodes: () => [] },
            Globals: { user_id: PRIYA },
            assets: { team_root: () => team.now },
            team_read_status: rules,
        },
    };
    for (const file of ['vendor/underscore-1.4.3.js', 'newsblur/views/story_detail_view.js']) {
        vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../media/js', file), 'utf8'), context);
    }
    const view = Object.create(context.NEWSBLUR.Views.StoryDetailView);
    const story = { team_reads: [[24, 1000]] };
    view.model = { get: name => story[name] };
    view.$ = selector => {
        asked.push(selector);
        return {
            length: 1,
            remove() { lines.length = 0; },
            first() { return { length: 1, after(line) { lines.push(line); } }; },
        };
    };
    return { view, story, asked, lines };
}

test('the open story\'s Read by line goes when the person is no longer on the team, and a story of no team asks its document nothing', () => {
    const team = { now: { team_id: 1, members: MEMBERS } };
    const { view, story, asked, lines } = read_by_view(team);

    // priya opens a team story devon read.
    view.render_team_read_by();
    assert.equal(lines.length, 1);

    // Her seat ends while the story is open: the feed list has no team when the view next renders, and the line goes.
    team.now = null;
    view.render_team_read_by();
    assert.equal(lines.length, 0);
    // From then on the view, like one that never drew a line, asks its document nothing.
    const asked_before = asked.length;
    view.render_team_read_by();
    assert.equal(asked.length, asked_before);

    // On a team, a story nobody has read any more draws no line either.
    team.now = { team_id: 1, members: MEMBERS };
    view.render_team_read_by();
    assert.equal(lines.length, 1);
    story.team_reads = [];
    view.render_team_read_by();
    assert.equal(lines.length, 0);

    // An account that was never on a team: the story's document is never asked.
    const never = read_by_view({ now: null });
    never.view.render_team_read_by();
    assert.deepEqual(never.asked, []);
});
