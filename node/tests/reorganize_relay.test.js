// node/tests/reorganize_relay.test.js: runs the Reorganize with AI relay (node/reorganize.coffee, compiled to
// node/reorganize.js) on the messages apps/reorganize/team_proposals.py publishes when someone changes a team's
// proposal, so a second manager's open dialog hears about it.
const test = require('node:test');
const assert = require('node:assert/strict');

const log = require('../log.js');
const { handle_reorganize_message } = require('../reorganize.js');

test.mock.method(log, 'debug', function () {});
test.mock.method(log, 'info', function () {});

const PROPOSAL_ID = '6571c0ffee0000000000abcd';

// The socket of one open page, keeping every event the relay sends it.
function make_socket() {
    const emitted = [];
    return {
        emitted: emitted,
        emit: function (name, data) {
            emitted.push([name, data]);
        }
    };
}

// A message as apps/reorganize/tasks.py publish() sends it: the prefix, then the payload as JSON.
function published(payload) {
    return 'reorganize:' + JSON.stringify(payload);
}

test('a change to a team proposal reaches the page as reorganize:changed naming the proposal and who acted', function () {
    const socket = make_socket();
    const by = { user_id: 939502, username: 'marta' };

    const handled = handle_reorganize_message(
        socket,
        'owner',
        published({ type: 'changed', proposal_id: PROPOSAL_ID, by: by })
    );

    assert.equal(handled, true);
    assert.deepEqual(socket.emitted, [['reorganize:changed', { proposal_id: PROPOSAL_ID, by: by }]]);
});

test('a team proposal that expired reaches the page as reorganize:changed with nobody named', function () {
    const socket = make_socket();

    handle_reorganize_message(socket, 'owner', published({ type: 'changed', proposal_id: PROPOSAL_ID, by: null }));

    assert.deepEqual(socket.emitted, [['reorganize:changed', { proposal_id: PROPOSAL_ID, by: null }]]);
});
