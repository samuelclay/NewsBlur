const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// team_coverage.test.js: the Coverage tab's rules (media/js/newsblur/common/team_coverage.js) and the team dialog's
// Coverage tab (media/js/newsblur/reader/reader_team.js) on the underscore the reader ships, with gettext's English.
function coverage_context() {
    const context = {
        NEWSBLUR: { Modal: function () {}, SettingsDialog: {} },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        JSON: JSON,
        Intl: Intl,
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_coverage.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team.js'), context);
    return context;
}

const DAY = 24 * 60 * 60;
const AS_OF = 1796023642;

// team_coverage.test.js: GET /team/coverage as apps/team/coverage.py team_coverage answers maya, the owner of
// Harbor Dispatch: Labor (inside Port and Shipping) has nobody assigned, Transit has gone 9 days unread, and
// Courts was last read by tomas, who has left the team. Each folder says who gets it (audience) and which sites sit
// directly in it (own_sites, feed_ids), as the folder listing below says them.
function coverage_answer(changes) {
    const folder = (id, parent_id, title, feed_ids, extra) => Object.assign({
        id: id, parent_id: parent_id, title: title, path: parent_id === null ? [] : [title], read_mode: 'shared', audience: 'everyone', own_sites: feed_ids.length,
        feed_ids: feed_ids, shows_reading: true, assignees: [], sites: 1, unread: { ps: 0, nt: 10, ng: 0 }, last_read: null,
        last_story_date: AS_OF - 60, unassigned: false, stale: false,
    }, extra);
    const answer = {
        code: 1, team_id: 1, as_of: AS_OF, can_edit: true, stale_days: 7, stale_days_editors: [23, 24],
        people: [
            { user_id: 23, username: 'maya', role: 'owner', photo_url: null, assigned: [2], last_read: AS_OF - 600 },
            { user_id: 24, username: 'devon', role: 'manager', photo_url: null, assigned: [2, 4, 5], last_read: null },
            { user_id: 25, username: 'priya', role: 'member', photo_url: null, assigned: [3], last_read: null },
            { user_id: 27, username: 'noor', role: 'member', photo_url: null, assigned: [], last_read: null },
        ],
        folders: [
            folder(1, null, 'Harbor Dispatch', [], { sites: 9, unread: { ps: 1, nt: 60, ng: 3 } }),
            folder(2, 1, 'City Hall', [84, 113], { assignees: [23, 24], unread: { ps: 2, nt: 20, ng: 1 }, last_read: { user_id: 23, username: 'maya', date: AS_OF - 600 } }),
            folder(3, 1, 'Courts', [69], { audience: [23, 24, 25], assignees: [25], last_read: { user_id: 99, username: 'tomas', date: AS_OF - 3 * DAY } }),
            folder(4, 1, 'Port and Shipping', [48, 134], { assignees: [24], unread: { ps: 0, nt: 15, ng: 0 } }),
            folder(5, 4, 'Labor', [381, 41], { path: ['Port and Shipping', 'Labor'], unassigned: true, unread: { ps: 0, nt: 5, ng: 0 } }),
            folder(6, 1, 'Transit', [414], { assignees: [24], stale: true, last_read: { user_id: 24, username: 'devon', date: AS_OF - 9 * DAY - 3600 } }),
        ],
    };
    if (changes) changes(answer);
    return answer;
}

// team_coverage.test.js: the folder listing apps/team/views.py folders sends the owner, and an assignment answers
// with, which holds a folder Coverage may leave out (Private, id 8) and says who gets each folder and which sites sit
// directly in it.
function folder_listing(changes) {
    const folder = (id, parent_id, title, sites, extra) => Object.assign({
        id: id, parent_id: parent_id, title: title, audience: 'everyone', effective_audience: 'everyone', assignees: [],
        sites: sites.map(feed_id => ({ feed_id: feed_id, feed_title: 'Site ' + feed_id, muted: false })),
    }, extra);
    const result = {
        code: 1, team_id: 1, can_edit: true,
        members: [{ user_id: 23, username: 'maya', role: 'owner' }, { user_id: 24, username: 'devon', role: 'manager' }],
        folders: [
            folder(1, null, 'Harbor Dispatch', []),
            folder(2, 1, 'City Hall', [84, 113], { assignees: [23, 24] }),
            folder(3, 1, 'Courts', [69], { assignees: [25], effective_audience: [23, 24, 25] }),
            folder(4, 1, 'Port and Shipping', [48, 134], { assignees: [24] }),
            folder(5, 4, 'Labor', [381, 41]),
            folder(6, 1, 'Transit', [414], { assignees: [24] }),
            folder(8, 1, 'Private', [500], { audience: [23, 26], effective_audience: [23, 26], assignees: [26] }),
        ],
    };
    if (changes) changes(result);
    return result;
}

test('the grid\'s columns are the folders the viewer sees in the server\'s order, and the top level folder only when sites sit directly in it', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    const titles = coverage => rules.columns(coverage).map(folder => folder.title);

    assert.deepEqual(titles(coverage_answer()), ['City Hall', 'Courts', 'Port and Shipping', 'Labor', 'Transit']);
    // apps/team/folders.py: a site added straight to the top level folder sits in it, a muted one too.
    assert.equal(titles(coverage_answer(answer => { answer.folders[0].own_sites = 1; answer.folders[0].feed_ids = [12]; }))[0], 'Harbor Dispatch');
    // An answer that doesn't say which sites sit in a folder: the server's own call out of the top level folder says
    // it holds sites.
    const unsaid = answer => answer.folders.forEach(folder => { delete folder.own_sites; });
    assert.equal(titles(coverage_answer(unsaid))[0], 'City Hall');
    assert.equal(titles(coverage_answer(answer => { unsaid(answer); answer.folders[0].unassigned = true; }))[0], 'Harbor Dispatch');
});

test('the callout names each folder that needs someone and why, counting days from the answer\'s own time', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    const said = coverage => rules.needs(coverage).map(need => rules.need_sentences(coverage, need, 'en')
        .map(sentence => sentence.message.replace(/%\((\w+)\)s/g, (match, name) => sentence.values[name])).join(' '));

    assert.deepEqual(said(coverage_answer()), [
        'Labor has no one assigned.',
        'Nobody has read Transit in 9 days. devon is assigned.',
    ]);
    assert.equal(rules.callout_title(2), '2 folders need someone');
    assert.deepEqual(plain(rules.needs(coverage_answer()).map(need => [need.folder.id, need.action, need.days])), [[5, 'assign', null], [6, 'change', 9]]);

    // A folder never read, and one with nobody assigned that has also gone unread.
    const never = coverage_answer(answer => {
        answer.folders[5].last_read = null;
        answer.folders[4].stale = true;
        answer.folders[4].last_read = { user_id: 24, username: 'devon', date: AS_OF - DAY };
    });
    assert.deepEqual(said(never), [
        'Labor has no one assigned, and nobody has read it in 1 day.',
        'Nobody has read Transit yet. devon is assigned.',
    ]);
    // Nothing called out: one calm line with the team's days.
    const calm = coverage_answer(answer => answer.folders.forEach(folder => { folder.unassigned = false; folder.stale = false; }));
    assert.equal(rules.needs(calm).length, 0);
    assert.equal(rules.all_clear(calm), 'Every folder has someone assigned, and none has gone unread for 7 days.');
});

test('the team\'s top level folder is called out and listed only when sites sit directly in it, as the grid shows it, and otherwise its folders speak for themselves', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    const said = coverage => rules.needs(coverage).map(need => rules.need_sentences(coverage, need, 'en')
        .map(sentence => sentence.message.replace(/%\((\w+)\)s/g, (match, name) => sentence.values[name])).join(' '));
    const maya = coverage => plain(rules.person_rows(coverage, {}, 'neutral').find(row => row.person.username == 'maya'));

    // apps/team/coverage.py: with the days low, the top level folder, holding only folders, has gone unread too, and
    // maya is assigned to it.
    const folders_only = coverage_answer(answer => {
        Object.assign(answer.folders[0], { stale: true, assignees: [23] });
        answer.people[0].assigned = [1, 2];
    });
    assert.deepEqual(said(folders_only), ['Labor has no one assigned.', 'Nobody has read Transit in 9 days. devon is assigned.']);
    assert.deepEqual([maya(folders_only).folders.map(folder => folder.title), maya(folders_only).still_to_read], [['City Hall'], 22]);

    // Sites put straight into the top level folder: a folder like any other, in the grid, the callout and her row,
    // whose count holds the shared folders inside it.
    const with_sites = coverage_answer(answer => {
        Object.assign(answer.folders[0], { stale: true, assignees: [23], own_sites: 2, feed_ids: [12, 13] });
        answer.people[0].assigned = [1, 2];
    });
    assert.equal(rules.columns(with_sites)[0].title, 'Harbor Dispatch');
    assert.equal(said(with_sites)[0], 'Nobody has read Harbor Dispatch yet. maya is assigned.');
    assert.deepEqual([maya(with_sites).folders.map(folder => folder.title), maya(with_sites).still_to_read],
        [['Harbor Dispatch', 'City Hall'], 61]);
});

test('each cell says whether a teammate is assigned, gets the folder or doesn\'t, and only the owner and managers can press one', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    const coverage = coverage_answer();
    const person = id => rules.person_by_id(coverage, id);
    const courts = rules.folder_by_id(coverage, 3);

    assert.deepEqual(plain(rules.cell(coverage, person(25), courts)), { state: 'assigned', pressable: true });
    assert.deepEqual(plain(rules.cell(coverage, person(24), courts)), { state: 'open', pressable: true });
    // Courts goes to maya, devon and priya only (audience), so noor can't be assigned to it.
    assert.deepEqual(plain(rules.cell(coverage, person(27), courts)), { state: 'none', pressable: false });
    // While an assignment is out, the cell shows the list being sent.
    assert.equal(rules.cell(coverage, person(24), courts, [25, 24]).state, 'assigned');

    // A member sees every cell, and presses none.
    const member_view = coverage_answer(answer => { answer.can_edit = false; });
    assert.deepEqual(plain(rules.cell(member_view, person(25), courts)), { state: 'assigned', pressable: false });
    assert.deepEqual(plain(rules.controls(member_view)), { assign: false, days: false, callout_actions: false, open_settings: true });
});

test('still to read follows the reader\'s unread view, and the feed list\'s counts where it covers a folder, each site once', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    const coverage = coverage_answer();
    const city_hall = rules.folder_by_id(coverage, 2);

    // models/folders.js unread_counts: Focus alone, those and unscored ones, or every story.
    assert.deepEqual([
        rules.still_to_read(city_hall, {}, 'positive'), rules.still_to_read(city_hall, {}, 'neutral'), rules.still_to_read(city_hall, {}, 'negative'),
    ], [2, 22, 23]);
    assert.equal(rules.still_to_read(Object.assign({}, city_hall, { shows_reading: false }), {}, 'neutral'), null);

    // The feed list's counts, read after a teammate read a City Hall story the server hasn't recounted yet.
    const feeds = { 84: { ps: 1, nt: 9, ng: 0 }, 113: { ps: 1, nt: 10, ng: 1 }, 48: { ps: 0, nt: 4, ng: 0 }, 134: { ps: 0, nt: 5, ng: 0 },
        381: { ps: 0, nt: 2, ng: 0 }, 41: { ps: 0, nt: 3, ng: 0 }, 414: { ps: 0, nt: 7, ng: 0 }, 500: { ps: 0, nt: 40, ng: 0 },
        69: { ps: 0, nt: 6, ng: 0 } };
    // Labor's 41 is in Port and Shipping too, and is counted once there; a muted site, which the feed list shows as
    // inactive, isn't counted at all.
    coverage.folders[3].feed_ids.push(41, 777);
    feeds[777] = { ps: 0, nt: 50, ng: 0, active: false };
    const fresh = rules.fresh_counts(coverage, feed_id => feeds[feed_id] || null);
    assert.equal(rules.still_to_read(city_hall, fresh, 'neutral'), 21);
    assert.equal(rules.still_to_read(rules.folder_by_id(coverage, 4), fresh, 'neutral'), 14);
    // The top level folder counts what is inside it that the viewer sees, so Private, which Coverage leaves out of
    // maya's answer here, adds nothing.
    assert.equal(rules.still_to_read(rules.folder_by_id(coverage, 1), fresh, 'neutral'), 48);
    // A site the feed list hasn't loaded leaves the folder with the server's counts.
    delete feeds[414];
    const partial = rules.fresh_counts(coverage, feed_id => feeds[feed_id] || null);
    assert.equal(partial[6], undefined);
    assert.equal(rules.still_to_read(rules.folder_by_id(coverage, 6), partial, 'neutral'), 10);
    // A muted or inactive site in the feed list counts nothing, as the server leaves muted sites out.
    feeds[414] = { ps: 0, nt: 7, ng: 0, active: false };
    assert.deepEqual(plain(rules.fresh_counts(coverage, feed_id => feeds[feed_id] || null)[6]), { ps: 0, nt: 0, ng: 0 });
});

test('a teammate\'s row lists their folders and sums what is still to read in them without counting a folder inside another twice', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    const rows = rules.person_rows(coverage_answer(), {}, 'neutral');
    const row = name => rows.find(item => item.person.username == name);

    // devon has City Hall (22), Port and Shipping (15, Labor's 5 inside it) and Labor itself.
    assert.deepEqual(plain(row('devon').folders.map(folder => folder.title)), ['City Hall', 'Port and Shipping', 'Labor']);
    assert.equal(row('devon').still_to_read, 37);
    assert.equal(row('maya').still_to_read, 22);
    // Someone assigned to nothing, and someone whose only folder shows no reading.
    assert.deepEqual([row('noor').folders.length, row('noor').still_to_read], [0, null]);
    const personal = rules.person_rows(coverage_answer(answer => { answer.folders[2].shows_reading = false; }), {}, 'neutral');
    assert.equal(personal.find(item => item.person.username == 'priya').still_to_read, null);
});

test('the key under the grid names each read mode once, in the grid\'s order, and keys what each shows: the team\'s count, each assignee\'s own, or only who is assigned', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    // apps/team/coverage.py: a shared folder shows the team's reading, a read receipts one each assignee's backlog,
    // a personal one nothing of anyone's reading.
    const coverage = coverage_answer(answer => {
        Object.assign(answer.folders[2], { read_mode: 'receipts', shows_reading: false, unread: null, reading: 'each', backlogs: [] });
        Object.assign(answer.folders[4], { read_mode: 'personal', shows_reading: false, unread: null, reading: 'private', backlogs: null });
        Object.assign(answer.folders[5], { read_mode: 'receipts', shows_reading: false, unread: null, reading: 'each', backlogs: [] });
    });
    assert.deepEqual(plain(rules.legend(rules.columns(coverage))), [
        { mode: 'shared', shows: 'team' },
        { mode: 'receipts', shows: 'each' },
        { mode: 'personal', shows: 'assigned' },
    ]);
    // A grid of one mode keys that mode alone, and a read receipts folder from an answer without backlogs shows only
    // who is assigned.
    const receipts = coverage_answer(answer => answer.folders.forEach(folder => { Object.assign(folder, { read_mode: 'receipts', shows_reading: false }); }));
    assert.deepEqual(plain(rules.legend(rules.columns(receipts))), [{ mode: 'receipts', shows: 'assigned' }]);
});

// team_coverage.test.js: Coverage with Courts in read receipts, assigned to priya, who is caught up, and devon, whose
// own count waits for his next visit and who last read it 10 days ago, so Courts calls him out; Labor in read
// receipts with nobody assigned; and Transit personal (apps/team/coverage.py backlogs, caught_up, stale_assignees,
// reading).
function read_modes_answer(changes) {
    return coverage_answer(answer => {
        const receipts = { read_mode: 'receipts', reading: 'each', shows_reading: false, unread: null, last_read: null, last_story_date: null, stale: false };
        Object.assign(answer.folders[2], receipts, {
            assignees: [25, 24],
            backlogs: [
                { user_id: 25, unread: { ps: 0, nt: 0, ng: 0 }, recount_pending: false, last_read: AS_OF - 7200, caught_up: true, stale: false },
                { user_id: 24, unread: { ps: 1, nt: 11, ng: 2 }, recount_pending: true, last_read: AS_OF - 10 * DAY - 60, caught_up: false, stale: true },
            ],
            caught_up: 1,
            stale_assignees: [24],
        });
        Object.assign(answer.folders[4], receipts, { backlogs: [], caught_up: 0, stale_assignees: [] });
        Object.assign(answer.folders[5], {
            read_mode: 'personal', reading: 'private', shows_reading: false, unread: null, last_read: null, last_story_date: null,
            stale: false, backlogs: null, caught_up: null, stale_assignees: null,
        });
        answer.people[1].assigned = [2, 3, 4, 5, 6];
        answer.people[2].assigned = [3];
        if (changes) changes(answer);
    });
}

test('a read receipts folder shows each assignee\'s own backlog, a count waiting for their next visit as such, and calls out by name only the assignee who hasn\'t read it', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    const coverage = read_modes_answer();
    const courts = rules.folder_by_id(coverage, 3);
    const shown = user_id => plain(rules.backlog_view(rules.backlog(courts, user_id), 'neutral'));

    assert.deepEqual(shown(25), { user_id: 25, count: 0, caught_up: true, pending: false, last_read: AS_OF - 7200, stale: false });
    assert.deepEqual(shown(24), { user_id: 24, count: 12, caught_up: false, pending: true, last_read: AS_OF - 10 * DAY - 60, stale: true });
    // A count of nothing that waits for a visit isn't caught up: newer stories may be missing from it.
    const waiting = read_modes_answer(answer => Object.assign(answer.folders[2].backlogs[1], { unread: { ps: 0, nt: 0, ng: 0 }, caught_up: false }));
    assert.equal(rules.backlog_view(rules.backlog(rules.folder_by_id(waiting, 3), 24), 'neutral').caught_up, false);
    assert.deepEqual(plain(rules.caught_up_line(waiting.folders[2])), { count: 1, total: 2 });
    // The reader's unread view counts it, as it counts a shared folder.
    assert.equal(rules.backlog_view(rules.backlog(courts, 24), 'positive').count, 1);
    assert.deepEqual(plain(rules.caught_up_line(courts)), { count: 1, total: 2 });
    // Someone not assigned has no backlog, and nor does anyone in a personal folder.
    assert.equal(rules.backlog(courts, 23), null);
    assert.equal(rules.backlog(rules.folder_by_id(coverage, 6), 24), null);

    // The callout: Labor has nobody assigned and shows no reading; Courts names devon alone, from his own last read.
    const said = rules.needs(coverage).map(need => rules.need_sentences(coverage, need, 'en')
        .map(sentence => sentence.message.replace(/%\((\w+)\)s/g, (match, name) => sentence.values[name])).join(' '));
    assert.deepEqual(said, ['devon hasn\'t read Courts in 10 days.', 'Labor has no one assigned.']);
    assert.deepEqual(plain(rules.needs(coverage).map(need => [need.folder.id, need.action])), [[3, 'change'], [5, 'assign']]);
    assert.equal(rules.caught_up_line(rules.folder_by_id(coverage, 5)), null);
    assert.equal(rules.still_to_read(rules.folder_by_id(coverage, 5), {}, 'neutral'), null);
    // An assignee who never read it.
    const never = read_modes_answer(answer => { answer.folders[2].backlogs[1].last_read = null; });
    assert.deepEqual(rules.needs(never).map(need => rules.need_sentences(never, need, 'en')[0].message)[0], '%(name)s hasn\'t read %(folder)s yet.');
    // Transit, personal, is never called out and shows nothing of anyone's reading.
    const transit = rules.folder_by_id(coverage, 6);
    assert.deepEqual([rules.flagged(transit), rules.still_to_read(transit, {}, 'neutral'), rules.caught_up_line(transit)], [false, null, null]);
    assert.equal(rules.has_pending(rules.columns(coverage)), true);
});

test('a caught up assignee\'s hidden stories still count in the unread view that counts hidden stories, by folder and by person, and they stay caught up as the server says', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    // apps/team/coverage.py: priya has nothing in Focus or unscored left in Courts, only 3 hidden stories, so the
    // server calls her caught up.
    const coverage = read_modes_answer(answer => Object.assign(answer.folders[2].backlogs[0], { unread: { ps: 0, nt: 0, ng: 3 } }));
    const shown = unread_view => plain(rules.backlog_view(rules.backlog(rules.folder_by_id(coverage, 3), 25), unread_view));
    const priya = unread_view => rules.person_rows(coverage, {}, unread_view).find(row => row.person.username == 'priya').still_to_read;

    assert.deepEqual(['positive', 'neutral', 'negative'].map(view => [shown(view).count, shown(view).caught_up]),
        [[0, true], [0, true], [3, true]]);
    assert.deepEqual(['positive', 'neutral', 'negative'].map(priya), [0, 0, 3]);
    assert.deepEqual(plain(rules.caught_up_line(rules.folder_by_id(coverage, 3))), { count: 1, total: 2 });
});

test('by person, a teammate\'s still to read and last read take in their own read receipts backlogs, and a personal folder adds nothing of their reading', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    const row = (coverage, name) => plain(rules.person_rows(coverage, {}, 'neutral').find(item => item.person.username == name));

    // devon: City Hall 22, Port and Shipping 15, his own 12 in Courts, nothing from Labor (nobody's backlog yet) or
    // Transit (personal). His count in Courts waits for his visit, and Courts calls him out.
    const devon = row(read_modes_answer(), 'devon');
    assert.deepEqual([devon.still_to_read, devon.pending, devon.stale], [49, true, [3]]);
    // priya, caught up in Courts, read it 2 hours ago though the answer's people last_read keeps to shared folders.
    const priya = row(read_modes_answer(), 'priya');
    assert.deepEqual([priya.still_to_read, priya.pending, priya.last_read, priya.stale], [0, false, AS_OF - 7200, []]);
    // maya's own later read of a shared folder stays her last read.
    assert.equal(row(read_modes_answer(answer => { answer.people[0].assigned = [2, 3]; }), 'maya').last_read, AS_OF - 600);
    // Courts inside a read receipts folder priya is assigned to is in that folder's backlog already; inside a shared
    // one it isn't, since a shared folder counts only its shared sites.
    const nested = parent_mode => row(read_modes_answer(answer => {
        answer.folders[2].parent_id = 4;
        answer.people[2].assigned = [3, 4];
        if (parent_mode == 'receipts') {
            Object.assign(answer.folders[3], { read_mode: 'receipts', shows_reading: false, unread: null, backlogs: [
                { user_id: 25, unread: { ps: 0, nt: 30, ng: 0 }, recount_pending: false, last_read: null, caught_up: false, stale: false },
            ] });
        }
    }), 'priya').still_to_read;
    assert.deepEqual([nested('shared'), nested('receipts')], [15, 30]);
    // Someone assigned only to the personal folder: no count and no last read from it.
    const noor = row(read_modes_answer(answer => { answer.people[3].assigned = [6]; }), 'noor');
    assert.deepEqual([noor.still_to_read, noor.last_read, noor.pending], [null, null, false]);
});

test('an assignment in a read receipts folder keeps the backlogs of who stays on it, calls out only them, and reads Coverage again for someone newly assigned', () => {
    const { dialog, sent, coverage_reads, rules } = coverage_dialog();
    dialog.coverage.data = read_modes_answer();
    const courts = () => rules.folder_by_id(dialog.coverage.data, 3);

    // devon, the one Courts calls out, taken off it: priya stays caught up, and nothing is called out in Courts.
    dialog.coverage_assign(3, 24, false);
    sent[0].answered(folder_listing(result => { result.folders[2].assignees = [25]; }));
    assert.deepEqual(plain(courts().backlogs.map(entry => entry.user_id)), [25]);
    assert.deepEqual(plain([courts().stale_assignees, rules.caught_up_line(courts())]), [[], { count: 1, total: 1 }]);
    assert.deepEqual(rules.needs(dialog.coverage.data).map(need => need.folder.id), [5]);
    assert.equal(coverage_reads.length, 0);

    // maya assigned: her backlog only Coverage answers, so it is read again.
    dialog.coverage_assign(3, 23, true);
    sent[1].answered(folder_listing(result => { result.folders[2].assignees = [25, 23]; }));
    assert.equal(rules.backlog(courts(), 23), null);
    assert.equal(coverage_reads.length, 1);
});

test('a reader who has left is named as the answer names them, and an account since deleted in plain words', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;
    const coverage = coverage_answer();

    assert.equal(rules.last_reader(rules.folder_by_id(coverage, 3), 23), 'tomas');
    assert.equal(rules.last_reader(rules.folder_by_id(coverage, 2), 23), 'you');
    assert.equal(rules.last_reader({ last_read: { user_id: 98, username: null, date: AS_OF } }, 23), 'a former teammate');
    assert.equal(rules.last_reader(rules.folder_by_id(coverage, 4), 23), null);
    assert.deepEqual(plain(rules.stale_days_text(coverage, 'en')), { value: 'After 7 days', detail: 'Set by maya and devon' });
    assert.deepEqual(plain(rules.stale_choices(7)), [3, 7, 14, 30]);
    assert.deepEqual(plain(rules.stale_choices(10)), [3, 7, 10, 14, 30]);
});

test('the grid\'s arrows page four folders at a time and turn amber for a folder that needs someone out of view that way', () => {
    const { NEWSBLUR } = coverage_context();
    const rules = NEWSBLUR.team_coverage;

    assert.equal(rules.page_scroll(0, 1, 96, 600), 384);
    assert.equal(rules.page_scroll(384, 1, 96, 600), 600);
    assert.equal(rules.page_scroll(200, -1, 96, 600), 0);
    // Twelve columns of 96 pixels, 576 pixels of them showing: Sports (column 11) is out of view to the right until
    // the grid scrolls, and Labor (column 3) then out of view to the left.
    assert.deepEqual(plain(rules.flagged_out_of_view([3, 11], 0, 576, 96)), { left: 0, right: 1 });
    assert.deepEqual(plain(rules.flagged_out_of_view([3, 11], 576, 576, 96)), { left: 1, right: 0 });
    assert.deepEqual(plain(rules.flagged_out_of_view([5, 8], 300, 576, 96)), { left: 0, right: 0 });
});

// team_coverage.test.js: the team dialog on Coverage, its drawing and requests replaced so a test answers each one.
function coverage_dialog(options) {
    options = options || {};
    const context = coverage_context();
    context.NEWSBLUR.assets = { feeds: { bind() {}, unbind() {} } };
    context.$ = () => ({ scrollTop: () => 0 });
    const sent = [];
    const coverage_reads = [];
    const folder_reads = [];
    let renders = 0;
    const dialog = Object.assign(Object.create(context.NEWSBLUR.ReaderTeam.prototype), {
        team: { id: 1, name: 'Harbor Dispatch', status: 'active', role: options.role || 'owner' },
        folders: { listing: options.listing === undefined ? folder_listing() : options.listing, loading: false, again: false, error: null, stale: !!options.stale },
        coverage: { data: coverage_answer(answer => { if (options.role == 'member') answer.can_edit = false; }), loading: false, again: false, error: null, pending_days: null },
        coverage_view: { layout: 'grid', view: 'folder', picker: null, person_picker: null, grid_scroll: 0, scroll: 0, refused: null },
        // team_coverage.test.js: a folder's settings opened from Coverage read the team's notification rules
        // (reader_team.js open_folder), which these tests leave unanswered.
        notify: { listing: null, checkup: null, loading: false, again: false, error: null, checkup_error: null, paused: null, as_of: null },
        folder_view: null,
        active_tab: 'coverage',
        busy: {}, errors: {}, drafts: {}, pending: {}, activity: {}, confirming: null,
        render() { renders += 1; },
        set_status() {},
        close() {},
        model: {
            team_folder_action: (action, params, answered, refused) => sent.push({ action, params: plain(params), answered, refused }),
            team_action: (action, params, answered, refused) => sent.push({ action, params: plain(params), answered, refused }),
            fetch_team_coverage: (team_id, success, failure) => coverage_reads.push({ success, failure }),
            fetch_team_folders: (team_id, success, failure) => folder_reads.push({ success, failure }),
            fetch_team_notifications: () => {},
            fetch_team_notifications_checkup: () => {},
        },
    });
    return { context, dialog, sent, coverage_reads, folder_reads, renders: () => renders, rules: context.NEWSBLUR.team_coverage };
}

test('an assignment from Coverage sends the folder\'s whole list and draws Coverage from the answer by folder id, without reading Coverage again', () => {
    const { dialog, sent, coverage_reads, rules } = coverage_dialog();
    const labor = () => rules.folder_by_id(dialog.coverage.data, 5);

    dialog.coverage_assign(5, 27);
    assert.deepEqual(sent[0].params, { team_id: 1, folder_id: 5, user_ids: [27] });
    assert.equal(rules.cell(dialog.coverage.data, rules.person_by_id(dialog.coverage.data, 27), labor(),
        dialog.shown('assignees:5', labor().assignees)).state, 'assigned');

    // apps/team/views.py folder_assignees answers with the listing, which for the owner holds Private too, a folder
    // placed before Labor here, and Labor among the folders.
    sent[0].answered(folder_listing(result => {
        result.folders[4].assignees = [27];
        result.folders[2].assignees = [25, 23];
        result.folders.unshift(result.folders.pop());
    }));
    assert.deepEqual(plain([labor().assignees, labor().unassigned]), [[27], false]);
    assert.deepEqual(plain(rules.person_by_id(dialog.coverage.data, 27).assigned), [5]);
    assert.equal(rules.needs(dialog.coverage.data).length, 1);
    // Courts keeps what Coverage had, though the listing says otherwise, since only Labor was assigned.
    assert.deepEqual(plain(rules.folder_by_id(dialog.coverage.data, 3).assignees), [25]);
    assert.equal(coverage_reads.length, 0);

    // Taking the last teammate off a folder with sites of its own calls it out again.
    dialog.coverage_assign(5, 27);
    assert.deepEqual(sent[1].params, { team_id: 1, folder_id: 5, user_ids: [] });
    sent[1].answered(folder_listing());
    assert.deepEqual(plain([labor().assignees, labor().unassigned]), [[], true]);
});

test('a Coverage read sent while an assignment is out never draws the older assignees over the assignment\'s answer, and Coverage is read again once it is in', () => {
    const { dialog, sent, coverage_reads, rules } = coverage_dialog();
    const labor = () => rules.folder_by_id(dialog.coverage.data, 5);
    const noor_on_labor = answer => {
        answer.folders[4].assignees = [27];
        answer.folders[4].unassigned = false;
        answer.people[3].assigned = [5];
    };

    // maya puts noor on Labor, and a teammate's read makes Coverage read again (coverage_heard) while that is out.
    // apps/team/views.py coverage reads the folders before the assignment is saved, so its answer has nobody on Labor.
    dialog.coverage_assign(5, 27);
    dialog.load_coverage();
    sent[0].answered(folder_listing(result => { result.folders[4].assignees = [27]; }));
    assert.deepEqual(plain(labor().assignees), [27]);
    coverage_reads[0].success(coverage_answer());
    assert.deepEqual(plain(labor().assignees), [27]);
    assert.equal(coverage_reads.length, 2);
    const fresh = coverage_answer(noor_on_labor);
    coverage_reads[1].success(fresh);
    assert.equal(dialog.coverage.data, fresh);

    // An answer that comes while the change is still out waits for it, and Coverage is read once the change is in.
    dialog.coverage_assign(5, 27);
    dialog.load_coverage();
    coverage_reads[2].success(coverage_answer(noor_on_labor));
    assert.deepEqual(plain(dialog.shown('assignees:5', labor().assignees)), []);
    assert.equal(coverage_reads.length, 3);
    sent[1].answered(folder_listing());
    assert.deepEqual(plain(labor().assignees), []);
    assert.equal(coverage_reads.length, 4);
    coverage_reads[3].success(coverage_answer());
    assert.deepEqual(plain(labor().assignees), []);
});

test('a refused assignment shows the server\'s message beside the cell, puts the cell back, and a member presses nothing', () => {
    const { dialog, sent, rules } = coverage_dialog();
    const courts = () => rules.folder_by_id(dialog.coverage.data, 3);

    dialog.coverage_assign(3, 24);
    assert.deepEqual(plain(dialog.shown('assignees:3', courts().assignees)), [25, 24]);
    sent[0].refused({ code: -1, reason: 'assignee_cannot_see', message: 'devon doesn\'t get Courts.' });
    assert.equal(dialog.errors['assignees:3'], 'devon doesn\'t get Courts.');
    assert.deepEqual(plain(dialog.shown('assignees:3', courts().assignees)), [25]);
    assert.deepEqual(plain(dialog.coverage_view.refused), { folder_id: 3, user_id: 24 });

    const member = coverage_dialog({ role: 'member' });
    member.dialog.coverage_assign(3, 24);
    member.dialog.save_coverage_days(14);
    assert.equal(member.sent.length, 0);
});

test('the days are set by the owner and managers, Coverage is drawn from the answer, and a refusal says why', () => {
    const { dialog, sent } = coverage_dialog();

    dialog.save_coverage_days(14);
    assert.deepEqual([sent[0].action, sent[0].params], ['coverage/stale_days', { team_id: 1, days: 14 }]);
    assert.equal(dialog.coverage.pending_days, 14);
    // apps/team/views.py coverage_stale_days answers with the whole of Coverage.
    sent[0].answered(coverage_answer(answer => { answer.stale_days = 14; answer.folders[5].stale = false; }));
    assert.equal(dialog.coverage.data.stale_days, 14);
    assert.equal(dialog.coverage.pending_days, null);

    dialog.save_coverage_days(30);
    sent[1].answered({ code: -1, reason: 'not_allowed', message: 'Your role on this team can\'t do that.' });
    assert.equal(dialog.errors.stale_days, 'Your role on this team can\'t do that.');
    assert.deepEqual([dialog.coverage.data.stale_days, dialog.coverage.pending_days], [14, null]);
});

test('a folder\'s settings opened from Coverage go back to Coverage where it was left, an open picker closing first on Esc', () => {
    const { dialog } = coverage_dialog();
    dialog.$modal = null;

    dialog.coverage_view.picker = 5;
    dialog.step_back();
    assert.equal(dialog.coverage_view.picker, null);

    dialog.coverage_view.scroll = 0;
    dialog.open_coverage_folder(6, true);
    assert.deepEqual([dialog.active_tab, dialog.folder_view.folder_id, dialog.folder_view.from, dialog.scroll_to_assigned], ['folders', 6, 'coverage', true]);
    dialog.coverage_view.scroll = 420;
    dialog.step_back();
    assert.deepEqual([dialog.active_tab, dialog.folder_view, dialog.scroll_to], ['coverage', null, 420]);
});

test('Coverage asks the server once and draws its rows from that answer alone: the columns, who each cell can assign, the folder\'s icon and the feed list\'s counts', () => {
    // The dialog opened straight on Coverage, before the Folders tab has read the listing.
    const { context, dialog, coverage_reads, folder_reads, rules } = coverage_dialog({ listing: null, stale: true });
    const feeds = { 84: { ps: 1, nt: 9, ng: 0 }, 113: { ps: 1, nt: 10, ng: 1 }, 69: { ps: 0, nt: 6, ng: 0 } };
    context.NEWSBLUR.assets = {
        feeds: { bind() {}, unbind() {} },
        get_feed: feed_id => feeds[feed_id] && { unread_counts: () => feeds[feed_id], get: () => true },
        team_root_title: () => 'Harbor Dispatch',
        get_folder_icon: title => (title == 'Harbor Dispatch - Courts' ? { icon_type: 'emoji', icon_data: 'C' } : null),
    };
    dialog.coverage.data = null;
    dialog.load_coverage();
    assert.deepEqual([coverage_reads.length, folder_reads.length], [1, 0]);
    coverage_reads[0].success(coverage_answer());
    const data = dialog.coverage.data;

    assert.deepEqual(plain(rules.columns(data).map(folder => folder.title)), ['City Hall', 'Courts', 'Port and Shipping', 'Labor', 'Transit']);
    const courts = rules.folder_by_id(data, 3);
    // The pickers and cells: Courts goes to maya, devon and priya only, so noor is never offered it.
    assert.deepEqual(plain(data.people.filter(person => rules.gets(data, courts.id, person.user_id)).map(person => person.username)),
        ['maya', 'devon', 'priya']);
    assert.equal(rules.cell(data, rules.person_by_id(data, 27), courts).state, 'none');
    // City Hall and Courts are counted from the feed list, from the sites the answer names.
    const fresh = dialog.coverage_fresh();
    assert.deepEqual([rules.still_to_read(rules.folder_by_id(data, 2), fresh, 'neutral'), rules.still_to_read(courts, fresh, 'neutral')], [21, 6]);
    assert.deepEqual(plain(dialog.coverage_folder_icon(courts)), { icon_type: 'emoji', icon_data: 'C' });
    assert.deepEqual([coverage_reads.length, folder_reads.length], [1, 0]);
});

test('a member\'s Coverage follows the team letting members edit its folders, heard while it shows, and a reload that changes nothing of it reads no Coverage', () => {
    // priya, a member, opened the dialog on Coverage while the team kept its folders to the owner and managers.
    const { context, dialog, coverage_reads, rules } = coverage_dialog({ role: 'member', listing: null });
    const team_reads = [];
    let timers = [];
    context.setTimeout = callback => timers.push(callback);
    context.clearTimeout = () => {};
    const run_timers = () => { const due = timers; timers = []; due.forEach(callback => callback()); };
    Object.assign(dialog.team, { members_edit_folders: false, can_change_members_edit_folders: false, can_edit_folders: false });
    dialog.model.fetch_team = (success, failure) => team_reads.push({ success, failure });
    assert.equal(rules.controls(dialog.coverage.data).assign, false);

    // maya lets members edit the team's folders, and everyone is told to reload (reader.js reload:).
    dialog.folders_changed();
    team_reads[0].success({ team: Object.assign({}, dialog.team, { members_edit_folders: true, can_edit_folders: true }) });
    run_timers();
    assert.equal(coverage_reads.length, 1);
    coverage_reads[0].success(coverage_answer(answer => { answer.stale_days_editors = [23, 24, 25, 27]; }));
    assert.deepEqual(plain(rules.controls(dialog.coverage.data)), { assign: true, days: true, callout_actions: true, open_settings: true });

    // A teammate's other folder change is heard the same way, and leaves Coverage to the folders read again.
    dialog.folders_changed();
    team_reads[1].success({ team: Object.assign({}, dialog.team) });
    run_timers();
    assert.equal(coverage_reads.length, 1);
});
