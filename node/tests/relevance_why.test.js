const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// relevance_why.test.js: the rules run with gettext's English, as the page runs them with the language's.
globalThis.gettext = text => text;
globalThis.ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
globalThis.interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

const rules = require('../../media/js/newsblur/common/relevance_why.js');

// relevance_why.test.js: NEWSBLUR.Globals as templates/base.html writes them for each plan.
const FREE = { is_premium: false, is_archive: false, is_pro: false };
const PREMIUM = { is_premium: true, is_archive: false, is_pro: false };
const ARCHIVE = { is_premium: true, is_archive: true, is_pro: false };
const PRO = { is_premium: true, is_archive: true, is_pro: true };

const MAYA = 23;
const DEVON = 24;
const TEAM = { scope: 'team', team_name: 'Harbor Dispatch' };
const PERSONAL = { scope: 'personal', team_name: null };
const FEEDS = { 48: { id: 48, feed_title: 'Ars Technica' }, 134: { id: 134, feed_title: 'ZDNET' } };

// relevance_why.test.js: what each reason says, as the popover writes it out (apps/relevance/why.py explain answers).
const said = (ranked_by, reasons, feeds) => rules.reason_lines({ ranked_by, reasons, feeds: feeds || FEEDS }, MAYA, () => '', 'en');
const texts = lines => lines.map(line => line.text);

test('a press says who made it, the viewer as you and a teammate by name, and training says what it trained and whose it is', () => {
    assert.deepEqual(texts(said(PERSONAL, [{ kind: 'press', value: 1, user_id: MAYA, username: 'maya', decided: true }])),
        ['You said More like this on this story.']);
    assert.deepEqual(texts(said(TEAM, [
        { kind: 'press', value: -1, user_id: DEVON, username: 'devon', decided: true },
    ])), ['devon said Less like this on this story.']);
    assert.deepEqual(texts(said(TEAM, [{ kind: 'press', value: 1, user_id: MAYA, username: 'maya', decided: true }])),
        ['You said More like this on this story.']);
    // apps/relevance/why.py: a presser no longer on the team has no username.
    assert.deepEqual(texts(said(TEAM, [{ kind: 'press', value: 1, user_id: 99, username: null, decided: true }])),
        ['A former teammate said More like this on this story.']);

    const training = (fields, ranked_by) => said(ranked_by || PERSONAL, [Object.assign({ kind: 'training', regex: false, scope: 'feed', decided: true }, fields)])[0];
    assert.equal(training({ trained: 'author', value: 'Ann Lee', sign: 'like' }).text, 'Your training likes the author Ann Lee.');
    assert.equal(training({ trained: 'title', value: 'gala', sign: 'like' }).text, 'Your training likes the title phrase gala.');
    assert.equal(training({ trained: 'title', regex: true, value: '^Pier', sign: 'dislike' }).text, 'Your training dislikes the title pattern ^Pier.');
    assert.equal(training({ trained: 'tag', value: 'ferries', sign: 'hide' }, TEAM).text, "The team's training hides the tag ferries.");
    assert.equal(training({ trained: 'url', regex: true, value: '/sponsored/', sign: 'dislike' }).text, 'Your training dislikes the address pattern /sponsored/.');
    assert.equal(training({ trained: 'ai_filter', value: 'crypto price talk', sign: 'dislike', scope: null }, TEAM).text,
        "The team's training dislikes the AI filter crypto price talk.");
    // A rule kept on a team folder the person doesn't see is named only as the team's training on a folder.
    assert.equal(training({ trained: 'author', value: null, sign: 'like', scope: 'folder' }, TEAM).text,
        "The team's training on a folder likes this story.");

    // The trained word is the trainer's pill, in its colors; a story training would hide sits at the bottom, which
    // dislikes and hides say and likes don't.
    const liked = training({ trained: 'author', value: 'Ann Lee', sign: 'like' });
    assert.deepEqual(plain([liked.values.what.values.value, liked.tone, liked.note]), [{ text: 'Ann Lee', trained: 'like' }, 'like', null]);
    const hidden = training({ trained: 'tag', value: 'ferries', sign: 'hide' }, TEAM);
    assert.deepEqual([hidden.values.what.values.value.trained, hidden.tone, hidden.note],
        ['dislike', 'dislike', "Stories the team's training would hide sit here instead, so you can still see them."]);
    assert.equal(training({ trained: 'author', value: 'Ann Lee', sign: 'dislike' }).note,
        'Stories your training would hide sit here instead, so you can still see them.');

    // Training a press overruled says the press decides, and only the first such rule offers Edit training.
    const rescued = said(PERSONAL, [
        { kind: 'press', value: 1, user_id: MAYA, username: 'maya', decided: true },
        { kind: 'training', trained: 'author', regex: false, value: 'Mike Torres', sign: 'dislike', scope: 'feed', decided: false },
        { kind: 'training', trained: 'tag', regex: false, value: 'baseball', sign: 'hide', scope: 'feed', decided: false },
    ]);
    assert.deepEqual(plain(rescued.map(line => [line.kind, line.edit_training, line.note])), [
        ['press', false, null],
        ['training', true, 'The press decides where this story sits, over this training.'],
        ['training', false, 'The press decides where this story sits, over this training.'],
    ]);
    assert.equal(said(PERSONAL, [{ kind: 'training', trained: 'author', regex: false, value: 'Mike Torres', sign: 'dislike', scope: 'feed', decided: true }])[0].edit_training, false);
});

test('similar stories are named by what made them examples, by one heading when they came from one kind and with a tag each when they didn\'t', () => {
    const example = (story_hash, kind, extra) => Object.assign({
        story_hash, story_feed_id: parseInt(story_hash, 10), story_title: 'Story ' + story_hash,
        story_permalink: 'https://example.com/' + story_hash, story_date: '2026-11-29T11:52:41Z', example: kind, expired: false,
    }, extra);
    const similar = (ranked_by, sign, examples) => said(ranked_by, [{ kind: 'similar', sign, decided: true, examples }])[0];

    assert.equal(similar(PERSONAL, 1, [example('48:a1', 'save'), example('48:b2', 'save')]).text, 'Similar to stories you saved:');
    assert.equal(similar(PERSONAL, 1, [example('48:a1', 'save')]).text, 'Similar to a story you saved:');
    assert.equal(similar(TEAM, 1, [example('48:a1', 'read'), example('134:c3', 'read')]).text, 'Similar to stories the team read:');
    assert.equal(similar(PERSONAL, -1, [example('48:a1', 'less')]).text, 'Similar to a story you said Less like this on:');
    assert.equal(similar(TEAM, -1, [example('48:a1', 'trained')]).text, "Similar to a story the team's training dislikes:");
    // On a team's profile a press example says who pressed it (apps/relevance/why.py _draw_examples).
    const devon = similar(TEAM, 1, [example('48:a1', 'more', { user_id: DEVON, username: 'devon' }),
        example('48:b2', 'more', { user_id: DEVON, username: 'devon' })]);
    assert.deepEqual([devon.text, devon.values.username.text, devon.icon], ['devon said More like this on similar stories:', 'devon', 'more']);
    assert.equal(similar(TEAM, 1, [example('48:a1', 'more', { user_id: MAYA, username: 'maya' })]).text,
        'Similar to a story you said More like this on:');

    // Presses by two people, or a press and a read, are not one kind: each example says what it was.
    const mixed = similar(TEAM, 1, [
        example('48:a1', 'more', { user_id: DEVON, username: 'devon' }), example('134:c3', 'read'),
        example('48:b2', 'more', { user_id: MAYA, username: 'maya' }),
    ]);
    assert.equal(mixed.text, 'Similar to stories the team wants more of:');
    assert.deepEqual(plain(mixed.examples.map(each => [each.title, each.site_title, each.tag])), [
        ['Story 48:a1', 'Ars Technica', 'devon said More like this'], ['Story 134:c3', 'ZDNET', 'Read'],
        ['Story 48:b2', 'Ars Technica', 'You said More like this']]);

    // An expired example is marked; a link is only an http or https address; no examples says which way.
    const kept = similar(PERSONAL, 1, [
        example('48:a1', 'save', { expired: true, story_permalink: 'javascript:alert(1)' }),
        example('48:b2', 'save', { story_title: null, story_permalink: null, expired: true }),
    ]);
    assert.deepEqual(plain(kept.examples.map(each => [each.expired, each.link, each.title, each.tag])),
        [[true, null, 'Story 48:a1', null], [true, null, '', null]]);
    assert.deepEqual([similar(PERSONAL, 1, []).text, similar(TEAM, -1, []).text],
        ['Similar to what you want more of.', 'Similar to what the team wants less of.']);
});

test('a story a press moved says who pressed More or Less on which similar stories, up or down, linked as similar stories are, and comes first when the server puts it first', () => {
    // apps/relevance/why.py _pressed_similar: the pressed stories as examples, a teammate's with who pressed.
    const pressed = (story_hash, kind, extra) => Object.assign({
        story_hash, story_feed_id: parseInt(story_hash, 10), story_title: 'Story ' + story_hash,
        story_permalink: 'https://example.com/' + story_hash, story_date: '2026-11-29T15:21:19Z', example: kind, expired: false,
    }, extra);
    const moved = (ranked_by, sign, examples, after) => said(ranked_by, [{ kind: 'pressed_similar', sign, nudge: 0.35, decided: true, examples }]
        .concat(after || []));

    const own = moved(PERSONAL, 1, [pressed('48:a1', 'more')])[0];
    assert.deepEqual(plain([own.kind, own.text, own.icon, own.examples.map(each => [each.title, each.site_title, each.link, each.tag])]),
        ['pressed_similar', 'Moved up because you pressed More like this on a similar story:', 'more',
            [['Story 48:a1', 'Ars Technica', 'https://example.com/48:a1', null]]]);
    assert.equal(moved(PERSONAL, -1, [pressed('48:a1', 'less'), pressed('134:c3', 'less')])[0].text,
        'Moved down because you pressed Less like this on similar stories:');
    const devon = moved(TEAM, 1, [pressed('48:a1', 'more', { user_id: DEVON, username: 'devon' })])[0];
    assert.deepEqual([devon.text, devon.values.username.text, devon.values.username.strong],
        ['Moved up because devon pressed More like this on a similar story:', 'devon', true]);
    assert.equal(moved(TEAM, -1, [pressed('48:a1', 'less', { user_id: 31, username: null })])[0].text,
        'Moved down because a former teammate pressed Less like this on a similar story:');
    // Pressed by two people: each story says who.
    const both = moved(TEAM, 1, [pressed('48:a1', 'more', { user_id: DEVON, username: 'devon' }),
        pressed('134:c3', 'more', { user_id: MAYA, username: 'maya' })])[0];
    assert.deepEqual(plain([both.text, both.examples.map(each => each.tag)]),
        ['Moved up because of presses on similar stories:', ['devon said More like this', 'You said More like this']]);
    // A press in a folder the viewer doesn't see names nothing.
    assert.deepEqual([moved(TEAM, 1, [])[0].text, moved(PERSONAL, -1, [])[0].text],
        ['Moved up because a press on a similar story taught your team.', 'Moved down because of a press on a similar story.']);
    // It comes first when the server puts it first.
    assert.deepEqual(plain(moved(PERSONAL, 1, [pressed('48:a1', 'more')], [{ kind: 'nothing', cause: 'weak' }]).map(line => line.kind)),
        ['pressed_similar', 'nothing']);
});

test('a site\'s habits say most or few only when the share read is what counts, the facts behind them follow, and nothing to go on says why for each cause', () => {
    const site = (ranked_by, facts) => said(ranked_by, [Object.assign({ kind: 'site', feed_id: 48, decided: true,
        stories: 0, read: 0, measured: false, long_reads: 0, saves: 0, shares: 0, trained: 0 }, facts)])[0];
    const up = site(PERSONAL, { affinity: 0.4, direction: 1, stories: 20, read: 16, measured: true, saves: 4 });
    assert.deepEqual([up.text, up.facts], ['You read most stories from Ars Technica.', 'Read 80% of its stories · Saved 4 stories']);
    assert.equal(site(TEAM, { affinity: -0.3, direction: -1, stories: 50, read: 2, measured: true }).text,
        'The team reads few stories from Ars Technica.');
    // Too few stories to measure, or a site ranked up by a save and its training though little of it is read.
    const saved = site(PERSONAL, { affinity: 0.36, direction: 1, stories: 3, read: 1, measured: false, saves: 1, trained: 1 });
    assert.deepEqual([saved.text, saved.facts], ['Your habits rank Ars Technica up.', 'Read 1 of its 3 stories · Saved 1 story · Site trained as a like']);
    assert.equal(site(TEAM, { affinity: 0.2, direction: 1, stories: 10, read: 2, measured: true, long_reads: 3, shares: 2 }).facts,
        'Read 20% of its stories · Read 3 for a while · Shared 2 stories');
    assert.equal(site(TEAM, { affinity: -0.3, direction: -1, stories: 10, read: 9, measured: true, trained: -1 }).text,
        "The team's habits rank Ars Technica down.");

    const nothing = (ranked_by, cause) => said(ranked_by, [{ kind: 'nothing', cause }])[0].text;
    assert.equal(nothing(PERSONAL, 'nothing_learned'),
        "Nothing to go on yet. Press More like this or Less like this on a few stories and they'll start to sort.");
    assert.equal(nothing(TEAM, 'nothing_learned'),
        "Nothing to go on yet. Press More like this or Less like this on a few team stories and they'll start to sort.");
    assert.equal(nothing(PERSONAL, 'no_embedding'),
        "This story can't be compared with what relevance learned, and its site has no reading habits yet.");
    assert.equal(nothing(TEAM, 'no_habits'),
        "Relevance hasn't learned enough from the team's reading to compare stories, and this site has no reading habits yet.");
    assert.equal(nothing(PERSONAL, 'weak'), 'Nothing points either way strongly enough to move it.');
    assert.equal(nothing(PERSONAL, 'something_newer'), 'Nothing points either way strongly enough to move it.');

    // A kind this page doesn't know (one a newer apps/relevance/why.py may give) is left out, the rest kept.
    assert.deepEqual(plain(said(PERSONAL, [{ kind: 'something_newer', label: 'Ports' }, { kind: 'waiting' }, null])
        .map(line => [line.kind, line.text])), [['waiting', "This story isn't ready to compare with what relevance learned yet."]]);
});

test('each interest a story matches says which, heaviest first, More by name and Less as wanted less of, with the first one the person sees linking to the interests; a team interest they don\'t see names nothing; and matching that hasn\'t looked yet, or found none, says so', () => {
    // apps/relevance/why.py _interest_reasons: label and description are null for a team interest learned on a folder
    // the person doesn't see.
    const matched = (fields) => Object.assign({ kind: 'interest', interest_id: 'i1', label: 'Ferry timetables',
        description: 'Stories about ferry schedules and route changes', direction: 1, strength: 2, set_by_hand: false, decided: true }, fields);
    const own = said(PERSONAL, [matched(), matched({ interest_id: 'i2', label: 'Crypto prices', description: 'Stories about cryptocurrency prices', direction: -1 })]);
    assert.deepEqual(plain(own.map(line => [line.kind, line.text, line.icon, line.facts, line.interests_link])), [
        ['interest', 'It matches your interest in Ferry timetables.', 'more', 'Stories about ferry schedules and route changes',
            { scope: 'personal', text: 'Edit your interests' }],
        ['interest', 'It matches Crypto prices, which you want less of.', 'less', 'Stories about cryptocurrency prices', null]]);
    assert.deepEqual([own[0].values.label.text, own[0].values.label.strong], ['Ferry timetables', true]);

    const team = said(TEAM, [matched({ label: null, description: null }), matched({ interest_id: 'i2', label: null, description: null, direction: -1 }),
        matched({ interest_id: 'i3', label: 'Port strikes', description: 'Stories about dock worker strikes' }),
        matched({ interest_id: 'i4', label: 'Cruise ads', direction: -1 })]);
    assert.deepEqual(plain(team.map(line => [line.text, line.facts || null, line.interests_link])), [
        ['It matches an interest the team learned on a folder.', null, null],
        ['It matches something the team wants less of, learned on a folder.', null, null],
        ["It matches the team's interest in Port strikes.", 'Stories about dock worker strikes', { scope: 'team', text: "Edit the team's interests" }],
        ['It matches Cruise ads, which the team wants less of.', 'Stories about ferry schedules and route changes', null]]);

    // apps/relevance/why.py KIND_INTERESTS_UNASKED and the nothing cause no_interest_match.
    assert.deepEqual(plain(said(PERSONAL, [{ kind: 'interests_unasked' }]).map(line => [line.text, line.icon])),
        [["AI matching hasn't checked this story against your interests yet, so it may still move.", 'waiting']]);
    assert.equal(said(TEAM, [{ kind: 'interests_unasked' }])[0].text,
        "AI matching hasn't checked this story against the team's interests yet, so it may still move.");
    assert.deepEqual([said(PERSONAL, [{ kind: 'nothing', cause: 'no_interest_match' }])[0].text, said(TEAM, [{ kind: 'nothing', cause: 'no_interest_match' }])[0].text],
        ['It matches none of your interests, and nothing else is strong enough to move it.',
            "It matches none of the team's interests, and nothing else is strong enough to move it."]);
});

test('the popover names the group, whose taste ranked the story and where the learned dialog opens, and each refusal says its own sentence', () => {
    const explained = rules.explained({ story_hash: '48:a1', story_feed_id: 48, tier: 2, ranked_by: TEAM, reasons: [], feeds: {} }, MAYA, () => '', 'en');
    assert.deepEqual(plain([explained.tier, explained.taste, explained.learned]), [
        { tier: 2, level: 4, label: 'Highly relevant' },
        { team: true, text: "Ranked by your team's taste", team_name: 'Harbor Dispatch' },
        { scope: 'team', text: "What the team's relevance has learned" }]);
    const own = rules.explained({ tier: -2, ranked_by: PERSONAL, reasons: [] }, MAYA, () => '', 'en');
    assert.deepEqual(plain([own.tier.level, own.tier.label, own.taste.team, own.taste.text, own.learned.scope]),
        [0, 'Not at all relevant', false, 'Ranked by your taste', 'personal']);

    // apps/relevance/views.py: every reason Why is refused for, with the server's message, and without one.
    for (const [reason, message] of [['not_allowed', 'Relevance comes with Premium Archive.'], ['invalid', "That story wasn't understood."],
        ['not_readable', "That story isn't on a site you read."], ['not_found', 'That story is no longer available.']]) {
        assert.deepEqual(plain(rules.refusal({ code: -1, reason, message: 'From the server: ' + reason })), { text: 'From the server: ' + reason, retry: false });
        assert.deepEqual(plain(rules.refusal({ code: -1, reason })), { text: message, retry: false }, reason);
    }
    assert.deepEqual(plain(rules.refusal(null)), { text: "Couldn't load why this story is here.", retry: true });
});

test('the note goes under its row when it fits there, over it when it fits only there, and otherwise to the side with more room, held to that room', () => {
    // relevance_why.test.js: rooms above and below the row in pixels, and the note's height with nothing held back.
    assert.deepEqual(plain(rules.note_fit(100, 500, 300)), { side: 'below', max_height: 500 });
    assert.deepEqual(plain(rules.note_fit(500, 100, 300)), { side: 'above', max_height: 500 });
    // A row in the middle of a short window: the note fits on neither side, so it goes where there is more room and
    // scrolls inside it, its last reasons and link in the window.
    assert.deepEqual(plain(rules.note_fit(260, 180, 400)), { side: 'above', max_height: 260 });
    assert.deepEqual(plain(rules.note_fit(180, 260, 400)), { side: 'below', max_height: 260 });
    // A row partly above the window's top has no room above it.
    assert.deepEqual(plain(rules.note_fit(-40, 300, 500)), { side: 'below', max_height: 300 });
});

test('Why it\'s here is offered with the plan on a story of any list that takes relevance, in any order, and nowhere else', () => {
    const reader = (active_feed, flags) => ({ active_feed, flags: flags || {} });
    for (const globals of [ARCHIVE, PRO]) {
        for (const list of [reader(627), reader('river:'), reader('river:Port and Shipping', { river_view: true }), reader('river:infrequent')]) {
            assert.equal(rules.offers_why(globals, list, '627:a1b2c3'), true, list.active_feed);
        }
    }
    for (const globals of [FREE, PREMIUM, undefined]) assert.equal(rules.offers_why(globals, reader(627), '627:a1b2c3'), false);
    for (const list of [reader('starred', { starred_view: true }), reader('read'), reader('river:global', { social_view: true }),
        reader('river:blurblogs'), reader(627, { search: 'harbor' }), reader(310, { showing_feed_in_tryfeed_view: true })]) {
        assert.equal(rules.offers_why(PRO, list, '627:a1b2c3'), false, String(list.active_feed));
    }
    assert.equal(rules.offers_why(PRO, reader(627), undefined), false);
});

// relevance_why.test.js: maya's reader with her own site Originally Reported (627) open, on the reader's own
// models/stories.js, common/assetmodel.js and reader/reader.js, with the popover's own view
// (views/relevance_why_popover.js on reader/reader_popover.js). Drawing is left out: the popover draws once the click
// that opened it is over, which never comes here. Every request waits until a test answers it.
function own_site_reader(globals, flags) {
    const NEWSBLUR = {
        Models: {}, Collections: {}, Views: {}, app: {},
        Globals: Object.assign({ is_authenticated: true, user_id: MAYA }, globals),
        Preferences: { read_story_delay: -1, default_read_filter: 'all', default_order: 'newest', view_settings: {} },
        log() {}, reader: { flags: Object.assign({ river_view: false, social_view: false }, flags), active_feed: 627 },
        utils: { compute_story_score: () => 0 },
    };
    const requests = [];
    const group = name => ({ add: request => requests.push(Object.assign(request, { group: name })) });
    // relevance_why.test.js: enough of jQuery for a Backbone view's element and the popover's Esc key.
    const element = () => ({ 0: {}, attr() { return this; }, on() { return this; }, off() { return this; }, bind() { return this; }, unbind() { return this; } });
    const jquery = Object.assign(function () { return element(); }, {
        extend: Object.assign, isFunction: fn => typeof fn === 'function', toJSON: JSON.stringify,
        make() { throw new Error('nothing is drawn here'); },
    });
    const context = vm.createContext({
        NEWSBLUR, clearTimeout() {}, setTimeout() {}, gettext, ngettext, interpolate,
        $: jquery, jQuery: jquery, window: { addEventListener() {} }, document: {},
    });
    for (const source of ['vendor/underscore-1.4.3.js', 'vendor/underscore.string.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/classifier_filter_utils.js', 'newsblur/common/relevance_press.js', 'newsblur/common/relevance_order.js',
        'newsblur/common/relevance_why.js', 'newsblur/models/stories.js', 'newsblur/common/assetmodel.js',
        'newsblur/reader/reader.js', 'newsblur/reader/reader_popover.js', 'newsblur/views/relevance_why_popover.js']) {
        vm.runInContext(read('media/js/' + source), context);
    }
    NEWSBLUR.Collections.Comments = context.Backbone.Collection;
    const groups = {};
    for (const name of ['queue', 'queue_clear', 'rapid']) groups[name] = group(name);
    const assets = Object.assign(Object.create(NEWSBLUR.AssetModel.prototype), {
        stories: new NEWSBLUR.Collections.Stories([{ id: 'thrift', story_hash: '627:a1b2c3', story_feed_id: 627, story_timestamp: '1796000000' }]),
        queued_read_stories: {}, pending_unread_requests: {}, get_feed: () => undefined, get_friend_feeds: () => [], ajax: groups, team_sites: {},
    });
    NEWSBLUR.assets = assets;
    const reader = Object.assign(Object.create(NEWSBLUR.Reader.prototype), NEWSBLUR.reader, { model: assets });
    NEWSBLUR.reader = reader;
    return {
        NEWSBLUR, reader, requests,
        why: () => requests.filter(request => request.url == '/relevance/why'),
        popover: () => NEWSBLUR.ReaderPopover._popover,
        answer(request, body) { request.answered = true; request.success(body); },
        fail(request) { request.answered = true; request.error({ status: 500 }, 'error', 'Internal Server Error'); },
    };
}

test('each opening of Why asks the server once, Try again asks once more, and an account without the plan opens and asks nothing', () => {
    const page = own_site_reader(ARCHIVE);
    assert.equal(page.reader.open_relevance_why('thrift', null), true);
    assert.deepEqual(plain(page.why().map(request => [request.group, request.type, request.data])),
        [['rapid', 'GET', { story_hash: '627:a1b2c3' }]]);
    page.answer(page.why()[0], { code: 1, story_hash: '627:a1b2c3', story_feed_id: 627, tier: 0, ranked_by: PERSONAL,
        reasons: [{ kind: 'nothing', cause: 'nothing_learned' }], feeds: {} });
    assert.equal(page.popover().answer.tier, 0);

    // Opened again, it asks again. A request that gets no answer is sent once more by itself (common/assetmodel.js
    // make_request), and then offers Try again, which asks once however often it is pressed.
    page.reader.open_relevance_why('thrift', null);
    assert.equal(page.why().length, 2);
    page.fail(page.why()[1]);
    page.fail(page.why()[2]);
    assert.deepEqual(plain(page.popover().failure), { text: "Couldn't load why this story is here.", retry: true });
    page.popover().retry();
    page.popover().retry();
    assert.equal(page.why().length, 4);
    page.answer(page.why()[3], { code: -1, reason: 'not_found', message: 'That story is no longer available.' });
    assert.deepEqual(plain(page.popover().failure), { text: 'That story is no longer available.', retry: false });

    // A list that doesn't take relevance, and an account without the plan: no menu item, no popover, no request.
    const saved = own_site_reader(PRO, { starred_view: true });
    assert.equal(saved.reader.open_relevance_why('thrift', null), false);
    for (const globals of [FREE, PREMIUM]) {
        const plainer = own_site_reader(globals);
        const story = plainer.NEWSBLUR.assets.stories.get_by_story_hash('627:a1b2c3');
        assert.deepEqual(plain(plainer.reader.make_relevance_why_item(story)), []);
        assert.equal(plainer.reader.open_relevance_why('thrift', null), false);
        assert.deepEqual([plainer.requests.length, plainer.popover()], [0, undefined]);
    }
    assert.equal(saved.requests.length, 0);
});
