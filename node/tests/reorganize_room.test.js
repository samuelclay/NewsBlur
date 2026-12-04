const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// reorganize_room.test.js: the Reorganize with AI tab (media/js/newsblur/reader/reader_organizer_ai.js) as the page
// loads it, with gettext's English. $.make and NEWSBLUR.utils.interpolate_nodes stand in for the page's, keeping
// what they would draw as plain objects and text.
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

// reorganize_room.test.js: the tab with a review open, as review_data builds one: dead sites as [feed id, action,
// active] and the feed ids of suggested sites, each set to be added. sites_left is what GET /reorganize/status gives
// (apps/reorganize/usage.py), and room the proposal summary's (apps/reorganize/views.py); a summary from an older
// answer has none. The reader's feed list names their team as the team band reads it (common/assetmodel.js
// team_root).
function review_tab(options) {
    const ReaderOrganizerAI = organizer();
    const review = { dead: [], adds: [], plan: { dead: {}, adds: {} } };
    (options.dead || []).forEach(([feed_id, action, active], index) => {
        const id = 'd' + index;
        review.dead.push({ id, entry: { id, feed_id }, feed: { get: name => (name == 'active' ? active !== false : undefined) } });
        review.plan.dead[id] = { offered: true, action };
    });
    (options.adds || []).forEach((feed_id, index) => {
        const id = 'a' + index;
        review.adds.push({ id, entry: { id, feed_id } });
        review.plan.adds[id] = { offered: true, approved: true, happens: true };
    });
    const team_name = 'team_name' in options ? options.team_name : 'Harbor Dispatch';
    return Object.assign(Object.create(ReaderOrganizerAI.prototype), {
        limits: { can_apply: true, sites_left: options.sites_left },
        proposal: Object.assign({ id: 7, status: 'ready' }, 'room' in options ? { room: options.room } : {}),
        review,
        model: { team_root: () => (team_name ? { root: true, team_name } : null) },
    });
}

// reorganize_room.test.js: the line the review and confirm screens show under Suggested sites.
const room_sentence = tab => tab.suggest_room_sentence(tab.suggest_room());

test('on a team, muting a dead site a teammate also follows frees no place, so the suggested site is left out of the team\'s room', () => {
    const tab = review_tab({ sites_left: 0, room: { frees: [], followed: [] }, dead: [[11, 'mute']], adds: [21] });
    assert.equal(room_sentence(tab), "Harbor Dispatch has no room for more sites, so these won't be added.");

    // A page whose feed list doesn't name the team yet says the team's room all the same.
    const unnamed = review_tab({ sites_left: 0, room: { frees: [], followed: [] }, dead: [[11, 'mute']], adds: [21], team_name: null });
    assert.equal(room_sentence(unnamed), "Your team has no room for more sites, so these won't be added.");
});

test('on a team, unsubscribing from a dead site only the reader follows frees a place, and one kept frees none', () => {
    const tab = review_tab({ sites_left: 0, room: { frees: [11, 12], followed: [] }, dead: [[11, 'keep'], [12, 'unsubscribe']],
        adds: [21, 22] });
    assert.equal(room_sentence(tab), 'Harbor Dispatch has room for 1 more site. 1 suggested site will be left out.');
});

test('on a team, a suggested site a teammate already follows takes no place in the team\'s room', () => {
    const tab = review_tab({ sites_left: 1, room: { frees: [], followed: [21] }, adds: [21, 22, 23] });
    assert.equal(room_sentence(tab), 'Harbor Dispatch has room for 1 more site. 1 suggested site will be left out.');
    // With the room for both sites no teammate follows, there is nothing to say.
    assert.equal(room_sentence(review_tab({ sites_left: 2, room: { frees: [], followed: [21] }, adds: [21, 22, 23] })), '');
});

test('a reader on no team, and a summary with no room, count the plan\'s room as before: a still active dead site set to mute or unsubscribe frees a place, and every suggested site takes one', () => {
    for (const room of [null, 'missing']) {
        const tab = review_tab(Object.assign({ sites_left: 0, dead: [[11, 'mute'], [12, 'unsubscribe', false], [13, 'keep']],
            adds: [21, 22, 23] }, room === 'missing' ? {} : { room }));
        assert.equal(room_sentence(tab), 'Your plan has room for 1 more site. 2 suggested sites will be left out.', String(room));
    }
});

test('the applied screen says suggested sites left out for want of room were left out because the team has no room, naming the team, and because the plan has none for a reader on no team', () => {
    const skipped = [{ id: 'a0', reason: 'site_limit' }, { id: 'a1', reason: 'site_limit' }];
    const summary_text = tab => plain(tab.make_summary(tab.skipped_add_lines(skipped), '').children.map(line => line.children[1].children));
    assert.deepEqual(summary_text(review_tab({ sites_left: 0, room: { frees: [], followed: [] } })),
        ["[2] suggested sites weren't added because Harbor Dispatch has no room for more sites."]);
    assert.deepEqual(summary_text(review_tab({ sites_left: 0, room: null })),
        ["[2] suggested sites weren't added because your plan has no room for more sites."]);
});
