const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// reorganize_room.test.js: the Reorganize with AI tab (media/js/newsblur/reader/reader_organizer_ai.js) as the page
// loads it, with gettext's English. $.make and NEWSBLUR.utils.interpolate_nodes stand in for the page's, keeping
// what they would draw as plain objects and text, and leaving a placeholder they have no value for as it is.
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
    const $ = {
        make(tag, attributes, children) {
            const node = { tag, attributes, children, text(value) { node.text_value = value; return node; } };
            return node;
        },
    };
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
    return NEWSBLUR.ReaderOrganizerAI;
}

// reorganize_room.test.js: the tab with a review open, as review_data builds one, with its dead sites as [action,
// active] and how many suggested sites are set to be added. The limits are what GET /reorganize/status gives
// (apps/reorganize/usage.py): sites_left, the team's shared room on a team, and team_name, null on no team. A
// summary from an older answer may still carry a `room`.
function review_tab(options) {
    const ReaderOrganizerAI = organizer();
    const review = { dead: [], plan: { dead: {} } };
    (options.dead || []).forEach(([action, active], index) => {
        const id = 'd' + index;
        review.dead.push({ id, entry: { id, feed_id: 100 + index }, feed: { get: name => (name == 'active' ? active !== false : undefined) } });
        review.plan.dead[id] = { offered: true, action };
    });
    return Object.assign(Object.create(ReaderOrganizerAI.prototype), {
        limits: { can_apply: true, sites_left: options.sites_left, team_name: options.team_name === undefined ? null : options.team_name },
        proposal: Object.assign({ id: 7, status: 'ready' }, 'room' in options ? { room: options.room } : {}),
        review,
    });
}

// reorganize_room.test.js: the line the review and confirm screens show under Suggested sites, with `adding` the
// review's tally of suggested sites set to be added.
const room_sentence = (tab, adding) => tab.suggest_room_sentence(tab.suggest_room(), adding);

test('on a team the line names the team\'s shared room and says suggested sites may be left out, never how many will be', () => {
    const tab = review_tab({ sites_left: 3, team_name: 'Harbor Dispatch' });
    assert.equal(room_sentence(tab, 5), 'Harbor Dispatch has room for 3 more sites. Some suggested sites may be left out.');
    assert.equal(room_sentence(review_tab({ sites_left: 1, team_name: 'Harbor Dispatch' }), 2),
        'Harbor Dispatch has room for 1 more site. Some suggested sites may be left out.');
    assert.equal(room_sentence(tab, 3), '');
});

test('on a team with no room left the line says suggested sites may not be added', () => {
    const tab = review_tab({ sites_left: 0, team_name: 'Harbor Dispatch' });
    assert.equal(room_sentence(tab, 2), 'Harbor Dispatch has no room for more sites, so suggested sites may not be added.');
    assert.equal(room_sentence(tab, 0), '');
});

test('on a team the room counts the reader\'s own sites: a mute or unsubscribe of a still active site frees one, a kept or already muted site none', () => {
    const tab = review_tab({ sites_left: 0, team_name: 'Harbor Dispatch',
        dead: [['mute'], ['unsubscribe'], ['keep'], ['mute', false]] });
    assert.equal(room_sentence(tab, 3), 'Harbor Dispatch has room for 2 more sites. Some suggested sites may be left out.');
    assert.equal(room_sentence(tab, 2), '');
});

test('a room in an older answer changes nothing, on a team or off one', () => {
    const room = { frees: [], followed: [100] };
    for (const team_name of [null, 'Harbor Dispatch']) {
        const before = room_sentence(review_tab({ sites_left: 0, team_name, dead: [['mute']] }), 3);
        assert.equal(room_sentence(review_tab({ sites_left: 0, team_name, dead: [['mute']], room }), 3), before, String(team_name));
    }
});

test('a reader on no team reads how many suggested sites will be left out, counted from a still active site set to mute or unsubscribe', () => {
    const tab = review_tab({ sites_left: 0, dead: [['mute'], ['unsubscribe', false], ['keep']] });
    assert.equal(room_sentence(tab, 3), 'Your plan has room for 1 more site. 2 suggested sites will be left out.');
    assert.equal(room_sentence(review_tab({ sites_left: 0 }), 1), "Your plan has no room for more sites, so these won't be added.");
});

test('the applied screen says suggested sites left out for want of room were left out because the team has no room, naming the team from the limits, and because the plan has none for a reader on no team', () => {
    const skipped = [{ id: 'a0', reason: 'site_limit' }, { id: 'a1', reason: 'site_limit' }];
    const summary_text = tab => plain(tab.make_summary(tab.skipped_add_lines(skipped), '').children.map(line => line.children[1].children));
    assert.deepEqual(summary_text(review_tab({ sites_left: 0, team_name: 'Harbor Dispatch' })),
        ["[2] suggested sites weren't added because Harbor Dispatch has no room for more sites."]);
    assert.deepEqual(summary_text(review_tab({ sites_left: 0 })),
        ["[2] suggested sites weren't added because your plan has no room for more sites."]);
});
