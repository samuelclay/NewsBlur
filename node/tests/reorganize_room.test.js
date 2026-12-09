const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// reorganize_room.test.js: the Reorganize with AI tab (media/js/newsblur/reader/reader_organizer_ai.js) as the page
// loads it, with gettext's English. $.make and NEWSBLUR.utils.interpolate_nodes stand in for the page's, keeping
// what they would draw as plain objects and text, and leaving a placeholder they have no value for as it is. $(...)
// finds nothing on a page that isn't there.
function organizer() {
    const NEWSBLUR = {
        utils: {
            interpolate_nodes: (message, nodes) => message.replace(/%\((\w+)\)s/g, (match, name) => {
                if (!(name in nodes)) return match;
                const node = nodes[name];
                return typeof node == 'string' ? node : '[' + node.text_value + ']';
            }),
        },
    };
    const nothing = new Proxy(function () {}, { get: (target, key) => (key === 'length' ? 0 : nothing), apply: () => nothing });
    const $ = Object.assign(() => nothing, {
        make(tag, attributes, children) {
            const node = {
                tag, attributes, children, classes: new Set(),
                text(value) { if (value === undefined) return node.text_value; node.text_value = value; return node; },
                toggleClass(name, on) { if (on) node.classes.add(name); else node.classes.delete(name); return node; },
                hasClass: name => node.classes.has(name),
                attr() { return node; },
                prop() { return node; },
                empty() { return node; },
                append() { return node; },
            };
            return node;
        },
    });
    const context = vm.createContext({
        NEWSBLUR, $,
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        npgettext: (context, singular, plural, count) => (count == 1 ? singular : plural),
        pgettext: (context, text) => text,
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        Inflector: { commas: value => String(value) },
    });
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_organizer_ai.js'), context);
    return { ReaderOrganizerAI: NEWSBLUR.ReaderOrganizerAI, $ };
}

// reorganize_room.test.js: what the review's Suggested sites module says of the room (_suggest_json in
// apps/reorganize/review.py), with `adding` the suggested sites set to be added. On a team the review sends `frees`,
// what the apply frees of the room, and no room of its own, since the room is the team's; on no team it sends the
// room there is once the apply has run (suggest_room). An answer from before `frees` sends a room on a team too.
const team_suggest = (frees, adding) => ({ shown: true, total: adding, counts: { add: adding, skip: 0 }, level: 'some', room: null, frees, adding });
const plan_suggest = (room, adding) => ({ shown: true, total: adding, counts: { add: adding, skip: 0 }, level: 'some', room, adding });

// reorganize_room.test.js: the tab with a ready proposal open, its review's `suggest` as the server sends it and its
// tally counting the same sites set to be added. The limits are what GET /reorganize/status gives
// (apps/reorganize/usage.py): sites_left, the team's shared room on a team, and team_name, null on no team. A summary
// from an older answer may still carry a `room` of its own.
function review_tab(options) {
    const { ReaderOrganizerAI, $ } = organizer();
    const suggest = options.suggest;
    const review = { suggest, tally: { approved: suggest.adding, open: 0, added: suggest.adding } };
    return Object.assign(Object.create(ReaderOrganizerAI.prototype), {
        limits: { can_apply: true, sites_left: options.sites_left, team_name: options.team_name === undefined ? null : options.team_name },
        proposal: Object.assign({ id: 7, status: 'ready', review }, 'room' in options ? { room: options.room } : {}),
        $steps: $.make('div'),
        $review_suggest_title: $.make('div'),
    });
}

// reorganize_room.test.js: every text under an element the confirm screen made.
function texts(node) {
    if (!node || typeof node != 'object') return typeof node == 'string' ? [node] : [];
    if (Array.isArray(node)) return node.flatMap(texts);
    return (node.text_value ? [node.text_value] : []).concat(texts(node.children));
}

// reorganize_room.test.js: the line about the room under Suggested sites on the review (make_suggest_module and
// fill_suggest_module), and the one on the confirm screen (make_confirm_screen), '' where there is none.
function room_lines(tab) {
    tab.review = { data: tab.proposal.review };
    tab.$review_suggest = tab.make_suggest_module();
    tab.fill_suggest_module();
    const confirm = texts(tab.make_confirm_screen()).filter(text => / has (no )?room /.test(text));
    return [tab.review.suggest_control.$room.text(), confirm.join(' ')];
}

// reorganize_room.test.js: both lines say `sentence`.
const both = sentence => [sentence, sentence];

test('on a team the line names the team\'s shared room and says suggested sites may be left out, never how many will be', () => {
    const team = { team_name: 'Harbor Dispatch' };
    assert.deepEqual(room_lines(review_tab(Object.assign({ sites_left: 3, suggest: team_suggest(0, 5) }, team))),
        both('Harbor Dispatch has room for 3 more sites. Some suggested sites may be left out.'));
    assert.deepEqual(room_lines(review_tab(Object.assign({ sites_left: 1, suggest: team_suggest(0, 2) }, team))),
        both('Harbor Dispatch has room for 1 more site. Some suggested sites may be left out.'));
    assert.deepEqual(room_lines(review_tab(Object.assign({ sites_left: 3, suggest: team_suggest(0, 3) }, team))), both(''));
});

test('on a team with no room left the line says suggested sites may not be added', () => {
    const team = { team_name: 'Harbor Dispatch', sites_left: 0 };
    assert.deepEqual(room_lines(review_tab(Object.assign({ suggest: team_suggest(0, 2) }, team))),
        both('Harbor Dispatch has no room for more sites, so suggested sites may not be added.'));
    assert.deepEqual(room_lines(review_tab(Object.assign({ suggest: team_suggest(0, 0) }, team))), both(''));
});

// reorganize_room.test.js: which of the reader's dead sites free a place (a mute or unsubscribe of a still active site
// frees one, a kept or already muted site none) is the server's to count now, and the review's `frees` says how many
// (Test_TeamRunReviewRoom in apps/reorganize/test_team_runs.py). The page adds them to the team's room.
test('on a team the room counts the reader\'s own sites: a mute or unsubscribe of a still active site frees one, a kept or already muted site none', () => {
    const team = { team_name: 'Harbor Dispatch', sites_left: 0 };
    assert.deepEqual(room_lines(review_tab(Object.assign({ suggest: team_suggest(2, 3) }, team))),
        both('Harbor Dispatch has room for 2 more sites. Some suggested sites may be left out.'));
    assert.deepEqual(room_lines(review_tab(Object.assign({ suggest: team_suggest(2, 2) }, team))), both(''));
});

test('a room in an older answer changes nothing, on a team or off one', () => {
    const room = { frees: [], followed: [100] };
    for (const [team_name, suggest] of [[null, plan_suggest(1, 3)], ['Harbor Dispatch', team_suggest(1, 3)]]) {
        const before = room_lines(review_tab({ sites_left: 0, team_name, suggest }));
        assert.deepEqual(room_lines(review_tab({ sites_left: 0, team_name, suggest, room })), before, String(team_name));
    }
});

// reorganize_room.test.js: on no team the server counts the room, a still active site set to mute or unsubscribe
// freeing one (suggest_room in apps/reorganize/review.py, Test_TeamRunReviewRoom), and the page says how many of the
// sites set to be added it leaves out.
test('a reader on no team reads how many suggested sites will be left out, counted from a still active site set to mute or unsubscribe', () => {
    assert.deepEqual(room_lines(review_tab({ sites_left: 0, suggest: plan_suggest(1, 3) })),
        both('Your plan has room for 1 more site. 2 suggested sites will be left out.'));
    assert.deepEqual(room_lines(review_tab({ sites_left: 0, suggest: plan_suggest(0, 1) })),
        both("Your plan has no room for more sites, so these won't be added."));
});

test('the applied screen says suggested sites left out for want of room were left out because the team has no room, naming the team from the limits, and because the plan has none for a reader on no team', () => {
    // reorganize_room.test.js: the applied screen's `skipped_adds` (applied in apps/reorganize/review.py).
    const skipped_adds = { site_limit: 2 };
    const summary_text = tab => plain(tab.make_summary(tab.skipped_add_lines(skipped_adds), '').children.map(line => line.children[1].children));
    assert.deepEqual(summary_text(review_tab({ sites_left: 0, team_name: 'Harbor Dispatch', suggest: team_suggest(0, 0) })),
        ["[2] suggested sites weren't added because Harbor Dispatch has no room for more sites."]);
    assert.deepEqual(summary_text(review_tab({ sites_left: 0, suggest: plan_suggest(0, 0) })),
        ["[2] suggested sites weren't added because your plan has no room for more sites."]);
});

test('on a team the room is the team\'s sites left plus what the apply frees, for none, for some and from an older answer without frees, and on no team it is the review\'s own room', () => {
    const team = { team_name: 'Harbor Dispatch', sites_left: 2 };
    assert.deepEqual(room_lines(review_tab(Object.assign({ suggest: team_suggest(0, 4) }, team))),
        both('Harbor Dispatch has room for 2 more sites. Some suggested sites may be left out.'));
    assert.deepEqual(room_lines(review_tab(Object.assign({ suggest: team_suggest(3, 6) }, team))),
        both('Harbor Dispatch has room for 5 more sites. Some suggested sites may be left out.'));
    // An answer from before `frees` sends the room it worked out, which stands as it is.
    assert.deepEqual(room_lines(review_tab(Object.assign({ suggest: plan_suggest(4, 6) }, team))),
        both('Harbor Dispatch has room for 4 more sites. Some suggested sites may be left out.'));
    // On no team the limits' sites_left plays no part: the review's room already counts it.
    assert.deepEqual(room_lines(review_tab({ sites_left: 7, suggest: plan_suggest(1, 3) })),
        both('Your plan has room for 1 more site. 2 suggested sites will be left out.'));
});
