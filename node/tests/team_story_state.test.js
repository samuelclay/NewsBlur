const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

// node/tests/team_story_state.test.js: provide Django i18n globals as the browser loads them.
global.gettext = (s) => s;
global.ngettext = (s, p, n) => (n === 1 ? s : p);
global.interpolate = (fmt, obj, named) => {
    if (!named) return fmt;
    return fmt.replace(/%\((\w+)\)s/g, (_, key) => (obj[key] !== undefined ? String(obj[key]) : ''));
};

const state = require(path.join(__dirname, '../../media/js/newsblur/common/team_story_state.js'));

const MEMBERS = [
    { user_id: 1, username: 'maya', role: 'owner' },
    { user_id: 2, username: 'devon', role: 'manager' },
    { user_id: 3, username: 'priya', role: 'member' },
    { user_id: 4, username: 'jordan', role: 'member' },
];

test('row_summary puts must read, sent-to-you, claim, assignment, status in order and drops redundant Done', () => {
    const summary = state.row_summary({
        claimed_by: 2,
        assignee: 3,
        assigned_by: 1,
        due: '2026-12-10',
        status: 'in_review',
        must_read: { by: 1, at: 1700000000, acks: [[1, 1700000000]], audience: 4 },
        reactions: { '👀': [2], '👍': [1, 3, 4] },
        comments: 3,
        comment_thread: [{ id: 'c1', mentions: [3], removed: false }],
    }, { members: MEMBERS, viewer_id: 3, today_ymd: '2026-12-11', language: 'en' });

    assert.deepEqual(summary.words.map((w) => [w.kind, w.text]), [
        ['must', 'Must read'],
        ['claim', 'devon has this'],
        ['overdue', 'You, overdue since Dec 10'],
        ['status', 'In review'],
    ]);
    // Reactions sorted by count descending, comments at end with mention highlight.
    assert.deepEqual(summary.counts.map((c) => [c.kind, c.emoji || c.icon, c.count, !!c.mentioned]), [
        ['reaction', '👍', 3, false],
        ['reaction', '👀', 1, false],
        ['comments', 'at', 3, true],
    ]);

    // A done assignment does not repeat status=done.
    const done_summary = state.row_summary({
        assignee: 2,
        assigned_by: 1,
        assign_done_at: 1700000500,
        status: 'done',
    }, { members: MEMBERS, viewer_id: 1, today_ymd: '2026-12-11' });
    assert.deepEqual(done_summary.words.map((w) => [w.kind, w.text]), [
        ['done', 'Done by devon'],
    ]);

    // In For you, "devon sent you this" is suppressed so it does not repeat the For you line.
    const for_you = state.row_summary({
        assignee: 3,
        assigned_by: 2,
        handed: true,
    }, { members: MEMBERS, viewer_id: 3, in_for_you: true });
    assert.equal(for_you, null);
});

test('due_state classifies overdue, today, tomorrow, later without timezone drift', () => {
    assert.equal(state.due_state('2026-12-10', null, '2026-12-11'), 'overdue');
    assert.equal(state.due_state('2026-12-11', null, '2026-12-11'), 'today');
    assert.equal(state.due_state('2026-12-12', null, '2026-12-11'), 'tomorrow');
    assert.equal(state.due_state('2026-12-18', null, '2026-12-11'), 'later');
    assert.equal(state.due_state('2026-12-10', 1700000000, '2026-12-11'), 'done');
    assert.equal(state.format_due('2026-12-11', '2026-12-11', 'en'), 'today');
    assert.equal(state.format_due('2026-12-12', '2026-12-11', 'en'), 'tomorrow');
    assert.equal(state.format_due('2026-12-18', '2026-12-11', 'en'), 'Dec 18');
});

test('must_read_info tracks acks, waiting list, and explicit Got it wording', () => {
    const info = state.must_read_info({
        must_read: { by: 1, at: 1700000000, acks: [[1, 1700000000], [2, 1700000100]], audience: 4 },
    }, MEMBERS, 3, {}, [1, 2, 3, 4]);
    assert.equal(info.acked, false);
    assert.equal(info.count, 2);
    assert.equal(info.total, 4);
    assert.equal(info.count_words, '2 of 4 got it');
    assert.deepEqual(info.waiting_ids, [3, 4]);

    const viewer_acked = state.must_read_info({
        must_read: { by: 1, at: 1700000000, acks: [[1, 1700000000], [3, 1700000200]], audience: 4 },
    }, MEMBERS, 3, {}, [1, 2, 3, 4]);
    assert.equal(viewer_acked.acked, true);
});

test('parse_mentions and extract_mention_ids ignore emails and strip trailing punctuation', () => {
    const text = 'Check with @Maya, email ops@newsblur.com and cc @priya! Also @alex.';
    const segs = state.parse_mentions(text, MEMBERS, 3);
    const mentions = segs.filter((s) => s.type === 'mention');
    assert.deepEqual(mentions.map((m) => [m.text, m.user_id, m.is_you, m.active]), [
        ['@Maya', 1, false, true],
        ['@priya', 3, true, true],
        ['@alex', null, false, false],
    ]);
    // Reassembled text matches original verbatim.
    assert.equal(segs.map((s) => s.text).join(''), text);
    assert.deepEqual(state.extract_mention_ids(text, MEMBERS.slice(0, 2), 3), [1]);

    // Active mention cursor detection.
    assert.deepEqual(state.active_mention_query('Hey @de', 7), { query: 'de', start: 4, end: 7 });
    assert.equal(state.active_mention_query('user@de', 7), null);
    assert.equal(state.active_mention_query('Hey @devon hello', 16), null);
});

test('site_viewers restricts team sites to folder audience while private stories offer everyone', () => {
    const narrow = state.site_viewers({
        members: MEMBERS,
        folder_entries: [{ audience: [2, 4] }],
        is_private: false,
    });
    // Owner (maya) + chosen members (devon, jordan).
    assert.deepEqual(narrow.map((m) => m.user_id), [1, 2, 4]);

    const priv = state.site_viewers({
        members: MEMBERS,
        folder_entries: [],
        is_private: true,
    });
    assert.deepEqual(priv.map((m) => m.user_id), [1, 2, 3, 4]);
});

test('merge_comment updates edits/removals in place and keeps chronological order', () => {
    const c1 = { id: 'a', created_at: 100, text: 'first' };
    const c2 = { id: 'b', created_at: 200, text: 'second' };
    let thread = state.merge_comment([c2], c1);
    assert.deepEqual(thread.map((c) => c.id), ['a', 'b']);
    thread = state.merge_comment(thread, { id: 'a', created_at: 100, text: 'edited', edited_at: 150 });
    assert.equal(thread.length, 2);
    assert.equal(thread[0].text, 'edited');
});

test('presence_for_folder excludes viewer, expired entries, and personal folders', () => {
    const presence = {
        '1': { place: 'folder:10', since: 1000 },
        '2': { place: 'folder:10', since: 1200 },
        '3': { place: 'folder:10', since: 800 }, // >300s old at t=1250
        '4': { place: 'folder:20', since: 1240 },
    };
    assert.deepEqual(state.presence_for_folder(10, presence, 1, 1250, 'shared'), [2]);
    assert.deepEqual(state.presence_for_folder(10, presence, 4, 1250, 'shared'), [1, 2]);
    assert.deepEqual(state.presence_for_folder(10, presence, 4, 1250, 'personal'), []);
    assert.equal(state.presence_line_text([2], MEMBERS, 'en'), 'devon is reading this folder now.');
    assert.equal(state.presence_line_text([1, 2], MEMBERS, 'en', 'City Hall'), 'maya and devon are reading City Hall now');
});

test('realtime message parsers decode every Step 17 prefix safely', () => {
    const story = state.parse_story_message('team:story:42:abc123:{"claimed_by":2,"comments":1}');
    assert.deepEqual(story, { story_hash: '42:abc123', team_story: { claimed_by: 2, comments: 1 } });

    const comment = state.parse_comment_message('team:comment:42:abc123:{"id":"c1","text":"hi"}');
    assert.deepEqual(comment, { story_hash: '42:abc123', comment: { id: 'c1', text: 'hi' } });

    const notice = state.parse_notice_message('team:notice:{"kind":"mention","story_hash":"42:abc123"}');
    assert.deepEqual(notice, { kind: 'mention', story_hash: '42:abc123' });

    const pres = state.parse_presence_message('team:presence:2:folder:10:1700000100');
    assert.deepEqual(pres, { user_id: 2, place: 'folder:10', at: 1700000100 });
    assert.deepEqual(state.parse_presence_message('team:presence:2:none:1700000200'), { user_id: 2, place: 'none', at: 1700000200 });

    assert.deepEqual(state.parse_away_message('team:away:1700000000'), { since: 1700000000 });
    assert.deepEqual(state.parse_away_message('team:away:none'), { since: null });
    assert.equal(state.parse_story_message('team:story:broken'), null);
});
