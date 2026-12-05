// reorganize_team.test.js: Reorganize with AI on a team's folders, in the Organize sites dialog
// (media/js/newsblur/reader/reader_organizer_ai.js), sending its requests through the page's own
// common/assetmodel.js, whose make_request is recorded instead of sent. Dates are read in a zone
// other than UTC, so a date read as local time shows.
process.env.TZ = 'America/Los_Angeles';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
// reorganize_team.test.js: a value from the page's realm, compared as plain data.
const plain = value => JSON.parse(JSON.stringify(value));

// reorganize_team.test.js: a stand in for what $.make returns, keeping its text, children, classes and attributes.
function element(tag, attributes, children) {
    const node = {
        tag, attributes: {}, kids: [], own_text: '', classes: new Set(),
        text(value) {
            if (value === undefined) return node.own_text + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
            node.own_text = String(value);
            node.kids = [];
            return node;
        },
        append(...items) {
            items.flat(Infinity).forEach(item => { if (item || item === 0) node.kids.push(typeof item == 'number' ? String(item) : item); });
            return node;
        },
        prepend(...items) { node.kids.unshift(...items.flat(Infinity).filter(Boolean)); return node; },
        empty() { node.kids = []; node.own_text = ''; return node; },
        attr(key, value) {
            if (typeof key == 'object') { Object.assign(node.attributes, key); return node; }
            if (value === undefined) return node.attributes[key];
            node.attributes[key] = value;
            return node;
        },
        prop(key, value) { return node.attr(key, value); },
        toggleClass(names, on) {
            names.split(/\s+/).filter(Boolean).forEach(name => {
                const add = on === undefined ? !node.classes.has(name) : !!on;
                if (add) node.classes.add(name); else node.classes.delete(name);
            });
            return node;
        },
        addClass(names) { return node.toggleClass(names, true); },
        removeClass(names) { return node.toggleClass(names, false); },
        hasClass(name) { return node.classes.has(name); },
        css() { return node; },
        bind() { return node; },
        focus() { return node; },
        val(value) { if (value === undefined) return node.value; node.value = value; return node; },
        scrollTop() { return 0; },
        outerHeight() { return 0; },
    };
    node[0] = node;
    if (typeof attributes == 'string' || typeof attributes == 'number') {
        node.own_text = String(attributes);
    } else if (Array.isArray(attributes)) {
        node.append(attributes);
    } else if (attributes) {
        Object.entries(attributes).forEach(([key, value]) => {
            if (key == 'className') node.toggleClass(value, true);
            else if (value !== null && value !== undefined) node.attributes[key] = value;
        });
    }
    if (typeof children == 'string' || typeof children == 'number') node.own_text = String(children);
    else if (Array.isArray(children)) node.append(children);
    return node;
}

// reorganize_team.test.js: every element under `node` that `matches`.
function find_all(node, matches) {
    const found = [];
    const walk = item => {
        if (!item || typeof item != 'object') return;
        if (matches(item)) found.push(item);
        (item.kids || []).forEach(walk);
    };
    walk(node);
    return found;
}

const DEVON = { user_id: 2, username: 'devon' };
const MAYA = { user_id: 1, username: 'maya' };
const TEAM_RUN = { team_id: 1, team_name: 'Harbor Dispatch' };
const GENERAL = 'Something went wrong. Please try again.';

// reorganize_team.test.js: the page with the dialog and the asset model loaded, as `viewer` (maya by default), and the
// requests the model was asked to make, newest last, each with the callbacks that answer it.
function page(viewer = MAYA) {
    const sent = [];
    const clock = { now: Date.UTC(2026, 11, 5, 20, 0, 0), timers: [] };
    // reorganize_team.test.js: whatever else the dialog asks of the page ($(...) and the dialog's frame), which measures 0.
    const chain = new Proxy(function () {}, {
        get: (target, key) => (key === 'length' ? 0 : key === Symbol.toPrimitive ? () => 0 : chain),
        apply: () => chain,
    });
    const $ = Object.assign(() => chain, {
        make: element,
        toJSON: JSON.stringify,
        trim: value => String(value).trim(),
        rescope: fn => fn,
        favicon_el: () => element('img'),
        // reorganize_team.test.js: the folders an apply or undo loads again are loaded at once.
        when: () => ({ always: fn => fn() }),
        Deferred: () => ({ resolve() {}, always: fn => fn() }),
    });
    const NEWSBLUR = {
        Globals: { user_id: viewer.user_id, username: viewer.username, MEDIA_URL: '/media/' },
        reader: { flags: {} },
        utils: {
            interpolate_nodes: (message, nodes) => [message.replace(/%\((\w+)\)s/g, (match, name) => {
                if (!(name in nodes)) return match;
                const node = nodes[name];
                return typeof node == 'string' ? node : node.text();
            })],
        },
        log() {},
    };
    const context = vm.createContext({
        NEWSBLUR, $, __clock: clock,
        Backbone: { Router: { extend: proto => proto }, Model: function (attributes) { this.get = key => attributes[key]; } },
        document: { documentElement: { lang: 'en' }, createTextNode: text => String(text) },
        window: { localStorage: { getItem: () => null, setItem() {} } },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        npgettext: (context, singular, plural, count) => (count == 1 ? singular : plural),
        pgettext: (context, text) => text,
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        Inflector: { commas: value => String(value) },
        setTimeout: (fn, wait) => { clock.timers.push({ fn, at: clock.now + wait }); return clock.timers.length; },
        clearTimeout: () => {},
        console,
    });
    vm.runInContext('Date.now = function () { return __clock.now; };', context);
    vm.runInContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(read('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(read('media/js/newsblur/common/team_reorganize.js'), context);
    vm.runInContext(read('media/js/newsblur/reader/reader_organizer_ai.js'), context);

    // reorganize_team.test.js: the asset model as the page has it, with one site of the reader's own in their folders.
    const model = Object.assign(Object.create(NEWSBLUR.AssetModel), {
        make_request(url, data, callback, error_callback, options) { sent.push({ url, data, callback, error_callback, options }); },
        team_root_title: () => null,
        is_team_site: () => false,
        get_feed: () => null,
        folders: {
            each(fn) { fn({ is_feed: () => true, is_folder: () => false, feed: { id: 7 } }); },
            folders: () => [],
        },
    });
    const organizer = { resize() {}, close() {}, refresh_feeds() {}, $modal: chain, $title_steps: null };
    const tab = new NEWSBLUR.ReaderOrganizerAI(organizer);
    tab.model = model;
    tab.rendered = [];
    // reorganize_team.test.js: screens are drawn by name only; their sentences are read from the methods that write them.
    tab.show_screen = function (screen) { this.screen = screen; this.rendered.push(screen); };
    const tick = wait => {
        clock.now += wait;
        const due = clock.timers.filter(timer => timer.at <= clock.now);
        clock.timers = clock.timers.filter(timer => timer.at > clock.now);
        due.forEach(timer => timer.fn());
    };
    return { tab, sent, tick, Rules: NEWSBLUR.ReaderOrganizerAI.Rules, ReaderOrganizerAI: NEWSBLUR.ReaderOrganizerAI,
        shared: NEWSBLUR.team_reorganize, clock };
}

// reorganize_team.test.js: a status as GET /reorganize/status answers it (contract 1.1 and 1.2).
function personal_status(fields = {}) {
    return Object.assign({
        code: 1,
        limits: { can_apply: true, limit: 10, next_date: null, period: 'day', remaining: 10, running: false, sites_left: 9986, team_name: 'Harbor Dispatch' },
        locks: { keep: [], skip: [] },
        proposal: null,
        team_run: TEAM_RUN,
    }, fields);
}

function team_status(fields = {}) {
    return Object.assign(personal_status(), {
        scope: 'team',
        tree: [
            { path: [], feed_ids: [11], left_out: null },
            { path: ['City Hall'], feed_ids: [12, 13], left_out: null },
            { path: ['Competitors'], feed_ids: [14], left_out: 'audience' },
        ],
        pinned_feed_ids: [14],
        superseded_undo: null,
    }, fields);
}

// reorganize_team.test.js: the team's ready proposal, choices at `version`, with two folder changes to choose on.
function team_proposal(fields = {}) {
    return Object.assign({
        id: 'p1', status: 'ready', scope: 'team', team_id: 1, level: 'reorganize', site_amount: 'some',
        created_date: '2026-12-03T17:00:00Z', revises: null, made_by: DEVON, revised_by: null, revised_date: null,
        decided_by: DEVON, decisions_version: 3, decisions: { ops: { op1: false }, moves: {}, dead: {}, adds: {}, icons: {} },
        can_undo: false, undo_until: null, applied_by: null,
        proposal: {
            folders: { e0: { path: ['City Hall'] } },
            ops: [{ id: 'op1', type: 'rename', folder: 'e0', name: 'Council' }, { id: 'op2', type: 'remove', folder: 'e0' }],
            moves: [], dead: [], adds: [], icons: [],
        },
    }, fields);
}

// reorganize_team.test.js: the team's tab with `proposal` on its review screen, as a manager who opened Team folders.
function team_review(proposal, viewer) {
    const view = page(viewer);
    const { tab, sent } = view;
    tab.open();
    sent.pop().callback(personal_status());
    tab.switch_scope('team');
    sent.pop().callback(team_status({ proposal }));
    tab.screen = 'review';
    tab.decisions_for = proposal.id;
    tab.adopt_decisions(view.Rules.merge_decisions(proposal.decisions, {}, proposal.proposal), proposal.decisions_version);
    tab.review = { proposal_id: proposal.id, all_data: proposal.proposal, data: proposal.proposal, tree: tab.collect_tree() };
    return view;
}

test('the choice of My folders and Team folders shows only when the status says the reader runs the team\'s reorganization', () => {
    const { tab, sent } = page();
    tab.open();
    // A member's status names the team (limits.team_name) but gives no team_run.
    sent.pop().callback(personal_status({ team_run: null }));
    assert.ok(tab.$scope_switch.hasClass('NB-hidden'));
    assert.equal(find_all(tab.$scope_switch, node => node.tag == 'button').length, 0);

    tab.load_status();
    sent.pop().callback(personal_status());
    assert.ok(!tab.$scope_switch.hasClass('NB-hidden'));
    const buttons = find_all(tab.$scope_switch, node => node.tag == 'button');
    assert.deepEqual(plain(buttons.map(button => button.attributes['data-ai-action'])), ['scope-personal', 'scope-team']);
    assert.equal(buttons[1].text(), 'Team foldersHarbor Dispatch');
});

test('a member and an account on no team send exactly the requests they always sent, with nothing team shaped', () => {
    for (const status of [personal_status({ team_run: null }), personal_status({ team_run: null, limits: { can_apply: true, remaining: 10, running: false, sites_left: 10000, team_name: null } })]) {
        const { tab, sent } = page({ user_id: 25, username: 'priya' });
        tab.open();
        const status_request = sent.pop();
        assert.equal(status_request.url, '/reorganize/status');
        assert.deepEqual(plain(status_request.data), {});
        status_request.callback(status);

        // The switch to the team's folders does nothing without team_run.
        tab.switch_scope('team');
        assert.equal(sent.length, 0);

        tab.propose();
        const propose = sent.pop();
        assert.deepEqual(plain(Object.keys(propose.data).sort()), ['find_dead', 'find_sites', 'instructions', 'level', 'max_folder_sites', 'site_amount']);
        propose.callback({ code: 1, proposal: { id: 'own', status: 'ready', decisions: {} }, limits: status.limits });

        tab.locks = { keep: [], skip: [['Tech']] };
        tab.save_locks();
        assert.deepEqual(plain(sent.pop().data), { keep: '[]', skip: '[["Tech"]]' });

        tab.apply_proposal();
        assert.deepEqual(plain(sent.pop().data), { proposal_id: 'own' });
    }
});

test('the version of the team proposal\'s choices is only ever the one of the choices on screen, whatever order a status and a save answer in', () => {
    const { tab, sent } = team_review(team_proposal());
    assert.equal(tab.decisions_version, 3);

    // The reader turns down op2; the save is out.
    tab.change_decisions({ ops: { op2: false } });
    const save = sent.pop();
    assert.equal(save.url, '/reorganize/decisions');

    // A quiet status sent before the save answers first, with the choices as they were.
    tab.update(team_status({ proposal: team_proposal() }));
    assert.equal(tab.decisions.ops.op2, false);

    save.callback({ code: 1, decisions: { ops: { op1: false, op2: false }, moves: {}, dead: {}, adds: {}, icons: {} }, decisions_version: 4 });
    assert.deepEqual(plain([tab.decisions.ops, tab.decisions_version]), [{ op1: false, op2: false }, 4]);

    // Another status from before the save answers last: older than the choices shown, so it changes neither.
    tab.update(team_status({ proposal: team_proposal() }));
    assert.deepEqual(plain([tab.decisions.ops, tab.decisions_version]), [{ op1: false, op2: false }, 4]);

    tab.apply_proposal();
    assert.equal(sent.pop().data.decisions_version, 4);
});

test('the team\'s apply sends the version of the choices it shows, and one refused as changed draws the review again from the answer, saying who changed it', () => {
    const { tab, sent } = team_review(team_proposal({ decisions_version: 7 }));
    tab.confirming = true;
    tab.apply_proposal();
    const apply = sent.pop();
    assert.equal(apply.url, '/reorganize/apply');
    assert.deepEqual(plain(apply.data), { proposal_id: 'p1', decisions_version: 7 });

    const now = team_proposal({ decisions_version: 9, decided_by: DEVON,
        decisions: { ops: { op1: true, op2: false }, moves: {}, dead: {}, adds: {}, icons: {} } });
    apply.error_callback({ code: -1, reason: 'decisions_changed', proposal: now, limits: personal_status().limits });
    assert.equal(tab.confirming, false);
    assert.equal(tab.screen, 'review');
    assert.deepEqual(plain([tab.decisions.ops, tab.decisions_version]), [{ op2: false }, 9]);
    assert.equal(tab.$notice.text(), 'devon changed some choices since you looked. Check them and apply again.');
});

test('a new start on the team names a ready proposal to set aside only once the reader was asked about that one', () => {
    const { tab, sent } = team_review(team_proposal({ id: 'shown' }));
    tab.revisiting_setup = true;
    tab.propose();
    assert.equal(sent.length, 0);
    assert.equal(tab.set_aside_question(tab.set_aside_offer), 'Start a new proposal? The one devon made, with the choices made on it, will be set aside.');

    tab.confirm_set_aside();
    const first = sent.pop();
    assert.deepEqual(plain([first.data.scope, first.data.set_aside]), ['team', 'shown']);

    // Meanwhile another ready proposal took its place: it is shown and asked about, and nothing is sent until then.
    first.error_callback({ code: -1, reason: 'proposal_waiting', proposal: team_proposal({ id: 'newer', made_by: MAYA }), limits: personal_status().limits });
    assert.equal(sent.length, 0);
    assert.equal(tab.proposal.id, 'newer');
    assert.equal(tab.set_aside_question(tab.set_aside_offer), 'Start a new proposal? The one you made, with the choices made on it, will be set aside.');
    tab.confirm_set_aside();
    assert.equal(sent.pop().data.set_aside, 'newer');
});

test('every refusal, run error, skipped item and item an undo left that the contract names has a sentence of its own', () => {
    const view = team_review(team_proposal());
    const { tab } = view;
    // reorganize-team-web-contract.md section 4, every code a team request can be refused with.
    const refusals = ['not_allowed', 'not_found', 'team_inactive', 'team_moving', 'already_running', 'proposal_waiting',
        'nothing_to_organize', 'unknown_level', 'unknown_site_amount', 'unknown_folder_size', 'monthly_limit', 'daily_cap',
        'daily_revisions', 'run_failed', 'empty_request', 'invalid_locks', 'invalid_decisions', 'proposal_expired', 'replaced',
        'not_ready', 'already_applied', 'decisions_changed', 'proposal_outdated', 'undo_not_found', 'already_undone',
        'undo_expired', 'superseded', 'handed_over'];
    refusals.forEach(code => assert.notEqual(tab.error_message(code), GENERAL, code));
    // Section 5, every error a team run can fail with.
    const errors = ['model_declined', 'model_failed', 'run_failed', 'stalled', 'no_api_key', 'nothing_to_organize',
        'proposal_expired', 'not_started', 'not_queued', 'not_found', 'not_allowed', 'team_inactive', 'team_moving'];
    errors.forEach(code => assert.notEqual(tab.run_error_message(code, team_proposal({ status: 'failed', error: code })), GENERAL, code));
    // A run that never began, and one that ran out, say so in words of their own, not the refusal's.
    assert.notEqual(tab.run_error_message('not_allowed'), tab.error_message('not_allowed'));
    assert.equal(tab.run_error_message('proposal_expired', team_proposal({ status: 'failed', error: 'proposal_expired' })),
        "devon's proposal from December 3, 2026 expired after 7 days without being applied.");
    // Section 7, every reason an apply skips an item for, and every reason an undo leaves one.
    ['folder_changed', 'feed_not_in_folder', 'locked', 'name_taken', 'would_cycle', 'not_empty', 'folder_rejected',
        'already_subscribed', 'site_limit', 'unavailable', 'invalid'].forEach(reason => {
        assert.notEqual(tab.skip_reason(reason), "This change couldn't be made.", reason);
    });
    ['not_covered', 'left_team', 'folder_gone', 'site_limit', 'kept_for_teammates', 'would_cycle'].forEach(reason => {
        assert.equal(typeof view.shared.undo_left_sentence(reason, 2), 'string', reason);
    });
});

test('a teammate\'s changes load the team\'s status at most once every 2 seconds, keeping choices not yet saved', () => {
    const { tab, sent, tick } = team_review(team_proposal());
    tab.change_decisions({ ops: { op2: false } });
    sent.pop();

    tab.handle_event('changed', { proposal_id: 'p1', by: DEVON });
    tick(300);
    tab.handle_event('changed', { proposal_id: 'p1', by: DEVON });
    tick(300);
    tab.handle_event('changed', { proposal_id: 'p1', by: DEVON });
    const loads = () => sent.filter(request => request.url == '/reorganize/status');
    assert.equal(loads().length, 1);
    assert.deepEqual(plain(loads()[0].data), { scope: 'team' });
    assert.equal(tab.$notice.text(), 'devon changed this proposal.');

    tick(1000);
    assert.equal(loads().length, 1);
    tick(400);
    assert.equal(loads().length, 2);

    // devon's choices arrive while the reader's own is still being saved: the reader's stays on screen.
    loads()[1].callback(team_status({ proposal: team_proposal({ decisions_version: 5, decisions: { ops: { op1: true }, moves: {}, dead: {}, adds: {}, icons: {} } }) }));
    assert.equal(tab.decisions.ops.op2, false);
});

test('a date from Activity and one from /reorganize/ are both read as UTC', () => {
    const { ReaderOrganizerAI } = page();
    assert.equal(ReaderOrganizerAI.parse_date('2026-12-12 20:57:35.129915'), Date.UTC(2026, 11, 12, 20, 57, 35, 129));
    assert.equal(ReaderOrganizerAI.parse_date('2026-12-12T20:57:35Z'), Date.UTC(2026, 11, 12, 20, 57, 35));
});

test('the team\'s applied screen offers Undo only while the server says it can be undone, until the day the server gives', () => {
    const { tab } = team_review(team_proposal({ status: 'applied', applied_by: MAYA, applied_date: '2026-12-05T20:57:35Z' }));
    tab.screen = 'applied';
    tab.$applied_actions = element('div');
    tab.fill_applied_actions();
    const undo_buttons = () => find_all(tab.$applied_actions, node => node.attributes['data-ai-action'] == 'ask-undo');
    assert.equal(undo_buttons().length, 0);

    tab.proposal.can_undo = true;
    tab.proposal.undo_until = '2026-12-12T20:57:35Z';
    tab.fill_applied_actions();
    assert.equal(undo_buttons().length, 1);
    assert.match(tab.$applied_actions.text(), /You or any manager can undo this until December 12, 2026 at 12:57/);
});

test('a manager made a member while the tab is open hears why at their next request and goes to their own folders', () => {
    const { tab, sent } = team_review(team_proposal());
    tab.toggle_lock = tab.toggle_lock.bind(tab);
    tab.save_locks();
    const save = sent.pop();
    assert.equal(save.data.scope, 'team');
    save.error_callback({ code: -1, reason: 'not_allowed' });
    assert.equal(tab.scope, 'personal');
    assert.equal(tab.$notice.text(), "Only the team's owner and managers can reorganize the team's folders.");
    const status = sent.pop();
    assert.deepEqual(plain([status.url, status.data]), ['/reorganize/status', {}]);
    status.callback(personal_status({ team_run: null }));
    assert.ok(tab.$scope_switch.hasClass('NB-hidden'));
});

test('a manager\'s own folders say the team proposal they started is being made, instead of a run of their own', () => {
    const { tab, sent } = page();
    tab.open();
    sent.pop().callback(personal_status({ limits: Object.assign(personal_status().limits, { running: true }) }));
    assert.equal(tab.propose_refusal(1), 'Your team proposal is being made. You can follow it under Team folders.');
});

test('the confirm screen says the team\'s changes are everyone\'s, and whose reorganization an apply would end the undo of', () => {
    const { tab } = team_review(team_proposal());
    tab.team_status.superseded_undo = { applied_by: DEVON, date: '2026-12-02T18:00:00Z' };
    assert.deepEqual(plain(tab.confirm_team_lines()), [
        "These changes apply for everyone on Harbor Dispatch. You or any manager can undo them from the team's Activity for 7 days.",
        "Once this is applied, devon's reorganization from December 2, 2026 can no longer be undone.",
    ]);
    tab.team_status.superseded_undo = { applied_by: null, date: '2026-12-02T18:00:00Z' };
    assert.equal(tab.confirm_team_lines()[1], 'Once this is applied, the reorganization from December 2, 2026 can no longer be undone.');
});

test('the team\'s review says who made its proposal and when, and who revised it and when, with the first date left out for a proposal kept from before', () => {
    const { tab, clock } = team_review(team_proposal());
    // 3:30 PM on December 4 where the reader is (America/Los_Angeles).
    clock.now = Date.UTC(2026, 11, 4, 23, 30);
    const revised = { revises: 'p0', made_by: DEVON, revised_by: MAYA, made_date: '2026-12-03T17:00:00Z', revised_date: '2026-12-04T23:10:00Z' };
    assert.equal(tab.made_by_sentence(team_proposal(revised)), 'Made by devon on December 3, 2026, revised by maya at 3:10 PM.');
    assert.equal(tab.made_by_sentence(team_proposal(Object.assign({}, revised, { revised_date: '2026-12-03T20:00:00Z' }))),
        'Made by devon on December 3, 2026, revised by maya on December 3, 2026.');
    assert.equal(tab.made_by_sentence(team_proposal(Object.assign({}, revised, { made_date: null }))), 'Made by devon, revised by maya at 3:10 PM.');
    assert.equal(tab.made_by_sentence(team_proposal({ made_date: '2026-12-03T17:00:00Z' })), 'Made by devon on December 3, 2026.');
});

test('the team\'s undone screen says who undid it and when and what came of it from the summary, whoever opens it, and only that it was undone once the summary no longer says', () => {
    const outcome = { put_back: 12, replaced: 3, left: 1, left_items: [{ kind: 'site', feed_id: 7, reason: 'site_limit' }], renamed: [{ folder_id: 4, title: 'Design (2)' }] };
    const undone = fields => team_proposal(Object.assign({ status: 'undone', can_undo: false }, fields));
    const screen_text = (proposal, viewer) => {
        const { tab } = team_review(proposal, viewer);
        tab.proposal = proposal;
        return tab.make_undone_screen().text();
    };
    const with_outcome = undone({ undone_by: DEVON, undone_date: '2026-12-04T18:00:00Z', undo_outcome: outcome });
    for (const viewer of [MAYA, DEVON]) {
        const text = screen_text(with_outcome, viewer);
        assert.match(text, viewer === DEVON ? /You undid it on December 4, 2026 at 10:00 AM\./ : /devon undid it on December 4, 2026 at 10:00 AM\./);
        assert.match(text, /12 folders and sites went back to how they were3 of them went back over changes teammates made since1 site stays muted, since the team has no room to make it active again/);
        assert.match(text, /A folder came back as “Design \(2\)”, since its old name is taken now\./);
    }
    assert.match(screen_text(undone({ undone_by: null, undone_date: '2026-12-04T18:00:00Z', undo_outcome: null })), /Undone on December 4, 2026 at 10:00 AM\./);
    const ran_out = screen_text(undone({ undone_by: null, undone_date: null, undo_outcome: null }));
    assert.equal(ran_out, "Reorganization undoneThe team's folders and sites it changed are back to how they were before it.Reorganize againDone");
});

test('on Team folders fourteen sentences say the team\'s, and a person\'s own run keeps its own', () => {
    const { tab } = team_review(team_proposal());
    // reorganize_team.test.js: the line under the folder size slider measures the page, which this stand in can't.
    tab.fill_folder_size = () => {};
    // reorganize_team.test.js: a review with nothing in it, for the sidebar's heading.
    Object.assign(tab.review, { moves: [], ops: [], dead: [], adds: [], icons: [] });
    // reorganize_team.test.js: each sentence read through the method that writes it, with the proposal on screen
    // swapped in for the few that read its state, and put back.
    const with_proposal = (fields, read) => {
        const shown = tab.proposal;
        tab.proposal = Object.assign({}, shown, fields);
        try { return read(); } finally { tab.proposal = shown; }
    };
    const texts = () => {
        const setup = tab.make_setup_screen();
        tab.show_first_load();
        tab.folder_rows = [{ title: 'Port', path: ['Port'], depth: 0, site_count: 3 }];
        return {
            first_load: tab.$screen.text(),
            sends: find_all(setup, node => /^Sends the names/.test(node.own_text)).map(node => node.own_text),
            nothing_sent: tab.propose_refusal(0),
            none_over: tab.folder_size_context(50, 3).text,
            largest: tab.folder_size_context(0, 3).text,
            tidy: find_all(setup, node => /File sites into/.test(node.own_text)).map(node => node.own_text),
            making: with_proposal({ status: 'working', revises: 'p0', find_sites: false }, () => tab.progress_steps(4)[1].label),
            decisions: find_all(tab.make_review_sidebar(), node => /decisions$/.test(node.own_text)).map(node => node.own_text),
            turned_down: [tab.op_blocked_sentence({}, 'folder_rejected'), tab.add_blocked_sentence({ reason: null })],
            other_choices: tab.op_blocked_sentence({}, 'feed_not_in_folder'),
            chosen: tab.chosen_label(),
            added: tab.result_lines({ added: 3 }).filter(line => line[0] == 'add').map(line => line[2]),
            undo_until: with_proposal({ status: 'applied', can_undo: true, undo_until: '2026-12-12T20:57:35Z' }, () => {
                tab.screen = 'applied';
                tab.$applied_actions = element('div');
                tab.fill_applied_actions();
                return find_all(tab.$applied_actions, node => /undo this until/.test(node.own_text)).map(node => node.own_text);
            }),
            locks: [tab.error_message('locks_failed'), tab.error_message('invalid_locks')],
            declined: tab.error_message('model_declined'),
        };
    };
    assert.deepEqual(plain(texts()), {
        first_load: "Checking the team's folder locks and latest proposal...",
        sends: ["Sends the names, addresses and recent headlines of 3 sites to the AI model. Nothing changes until it's approved."],
        nothing_sent: 'Every team site is in a folder that is locked or left out. Unlock a folder so the AI has sites to look at.',
        none_over: "None of the team's folders is over 50 now.",
        largest: "The team's largest folder is Port (3).",
        tidy: ['File sites into the folders the team already has.'],
        making: 'Making the change',
        decisions: ["The team's decisions"],
        turned_down: ['It needs a new folder that was turned down.', 'It needs a new folder that was turned down.'],
        other_choices: "This change doesn't fit with the other choices.",
        chosen: 'Chosen instead',
        added: ['The team started following %(count)s new sites'],
        undo_until: ['You or any manager can undo this until December 12, 2026 at 12:57 PM.'],
        locks: ["The team's locked folders couldn't be saved. Please try again.", "The team's locked folders couldn't be saved. Please try again."],
        declined: "The AI couldn't finish a proposal for the team's sites. Please try again.",
    });

    tab.scope = 'personal';
    tab.proposal = { id: 'own', status: 'ready', decisions: {}, proposal: team_proposal().proposal };
    assert.deepEqual(plain(texts()), {
        first_load: 'Checking your folder locks and latest proposal...',
        sends: ['Sends the names, addresses and recent headlines of 1 site to the AI model. Nothing changes until you approve it.'],
        nothing_sent: 'Every site is in a folder you left out. Open a folder so the AI has sites to look at.',
        none_over: 'None of your folders is over 50 now.',
        largest: 'Your largest folder is Port (3).',
        tidy: ['File sites into the folders you already have.'],
        making: 'Making your change',
        decisions: ['Your decisions'],
        turned_down: ['It needs a new folder you rejected.', 'It needs a new folder you rejected.'],
        other_choices: "This change doesn't fit with your other choices.",
        chosen: 'Your choice',
        added: ['Subscribed to %(count)s new sites'],
        undo_until: ['You can undo this until December 12, 2026 at 12:57 PM.'],
        locks: ["Your locked folders couldn't be saved. Please try again.", "Your locked folders couldn't be saved. Please try again."],
        declined: "The AI couldn't finish a proposal for your sites. Please try again.",
    });
});
