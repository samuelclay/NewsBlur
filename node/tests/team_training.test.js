const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));

// team_training.test.js: a stand in for $.make keeping each element's attributes, text and children, so a test reads
// what the trainer and the rule editor draw. find lists every element under it carrying a class.
function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [], own: '' };
    node.text = value => {
        if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
        node.own = String(value);
        return node;
    };
    node.classes = () => String(node.attrs.className || '').split(' ');
    node.find = class_name => node.kids.filter(kid => typeof kid != 'string').flatMap(kid =>
        (kid.classes().includes(class_name) ? [kid] : []).concat(kid.find(class_name)));
    const take = value => {
        if (typeof value == 'string') node.own = value;
        else if (Array.isArray(value)) value.flat(Infinity).forEach(kid => { if (kid) node.kids.push(kid); });
        else if (value && value.tag) node.kids.push(value);
        else if (value) Object.assign(node.attrs, value);
    };
    take(attributes);
    if (children !== undefined) take(children);
    return node;
}

// team_training.test.js: the reader's modules on the underscore it ships, with gettext's English. assets answers
// which sites are the team's (common/assetmodel.js is_team_site) and the team's top level folder.
function page_context(options) {
    options = options || {};
    const team_sites = options.team_sites || [];
    const calls = { feed_classifier: [], feed_trainer: [], trainer: [] };
    const context = {
        NEWSBLUR: {
            Modal: function () {}, Globals: { user_id: options.user_id || 25 }, Preferences: {},
            utils: { interpolate_nodes: message => [message] },
            Views: { FeedNotificationView: { frequency_options: () => [], frequency_note: () => '' } },
            text_utils: { decode_entities: text => text },
            assets: {
                is_team_site: feed_id => team_sites.includes(feed_id),
                team_root: () => (options.no_team ? null : { team_name: 'Harbor Dispatch', root: true }),
                team_root_title: () => (options.no_team ? null : 'Dispatch desk'),
                // The reader's folders by title, each with its titles from the top level down (models/folders.js
                // folder_path), as common/assetmodel.js get_folder finds the first of a title.
                get_folder: name => {
                    const folder_path = (options.folders || {})[name.replace('river:', '')];
                    return folder_path ? { folder_path: () => folder_path } : null;
                },
                get_folders: () => ({ each() {} }),
                feeds: { chain: () => ({ filter() { return this; }, sortBy() { return this; }, each() { return this; } }) },
            },
            reader: { open_feed_intelligence_modal: (score, feed_id, feed_loaded) => calls.feed_trainer.push([score, feed_id, feed_loaded]) },
            ReaderClassifierTrainer: function (trainer_options) { calls.trainer.push(trainer_options); },
        },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        document: { documentElement: { lang: 'en' } },
        JSON: JSON,
    };
    context.$ = Object.assign(() => ({ length: 0 }), {
        make: element,
        favicon_el: () => null,
        modal: { close: callback => callback && callback() },
    });
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/vendor/underscore.string.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/settings_dialog.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_notifications.js'), context);
    vm.runInNewContext(read('media/js/newsblur/common/team_training.js'), context);
    const trainer_class = context.NEWSBLUR.ReaderClassifierTrainer;
    vm.runInNewContext(read('media/js/newsblur/reader/reader_team.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_classifier.js'), context);
    // reader_classifier.js defines the trainer; the team dialog opens the stand in, which records what it was given.
    context.NEWSBLUR.ReaderClassifierTrainer = trainer_class;
    return { context, calls };
}

// team_training.test.js: a site or story trainer as reader_classifier.js builds it, with its drawing left out.
function trainer(kind, feed_id, options) {
    const page = page_context(options);
    const NEWSBLUR = page.context.NEWSBLUR;
    const prototype = kind == 'story' ? NEWSBLUR.ReaderClassifierStory.prototype : NEWSBLUR.ReaderClassifierFeed.prototype;
    const drawn = [];
    const view = Object.assign(Object.create(prototype), {
        feed_id: feed_id,
        original_feed_id: feed_id,
        options: Object.assign({ feed_loaded: true }, (options && options.trainer_options) || {}),
        flags: { story: kind == 'story', publisher: kind != 'story' },
        feed: { get: name => ({ feed_title: 'Courthouse Wire' })[name] },
        model: { get_feed_classifier: (asked, callback) => page.calls.feed_classifier.push({ feed_id: asked, callback }) },
        draw_team_training() { drawn.push(this.team_training); },
    });
    return { page, view, drawn, NEWSBLUR };
}

// team_training.test.js: the rule editor on Courts as the team dialog (reader_team.js) shows it, with an estimate
// answered for the trigger it shows.
function rule_editor(trigger, answer, options) {
    const page = page_context(options);
    const NEWSBLUR = page.context.NEWSBLUR;
    const folder = (id, parent_id, title, fields) => Object.assign({ id: id, parent_id: parent_id, title: title, path: parent_id === null ? [] : [title], sites: [] }, fields);
    const dialog = Object.assign(Object.create(NEWSBLUR.ReaderTeam.prototype), {
        team: { id: 1, name: 'Harbor Dispatch', status: 'active', role: 'member' },
        folders: { listing: { team_id: 1, members: [], folders: [
            folder(1, null, 'Harbor Dispatch'),
            folder(3, 1, 'Courts', { sites: [{ feed_id: 74, feed_title: 'MetaFilter', also_in: [] }] }),
            folder(4, 1, 'Port and Shipping'),
            folder(5, 4, 'Labor', { path: ['Port and Shipping', 'Labor'] }),
        ] } },
        notify: { listing: { code: 1, rules: [], limits: {} } },
        notify_estimates: {},
        folder_view: Object.assign({ folder_id: 3, from: 'list' }, options && options.folder_view),
        active_tab: 'folders',
        render() {},
    });
    const place = dialog.open_rule_place();
    const rule = { trigger: trigger, frequency: 'immediately' };
    dialog.notify_estimates[place.key] = { key: dialog.rule_estimate_key(rule), trigger: trigger, answer: answer && Object.assign({ code: 1, per_day: 2.5, stories: 75, days: 30, site_count: 3, sites: [], liked_sites: [], limited_by: [] }, answer) };
    return { page, dialog, place, rule, NEWSBLUR };
}

function estimate_line(trigger, answer, options) {
    const editor = rule_editor(trigger, answer, options);
    const $line = editor.dialog.make_rule_estimate(editor.place, editor.rule);
    return { text: $line.kids[1].text(), links: $line.find('NB-team-notify-training-link').map(link => link.text()) };
}

const LIKED = [
    { kind: 'title', value: 'port expansion', is_regex: false },
    { kind: 'author', value: 'Ana Ruiz', is_regex: false },
    { kind: 'tag', value: 'zoning', is_regex: false },
    { kind: 'prompt', value: 'zoning decisions', is_regex: false },
    { kind: 'title', value: '^Budget', is_regex: true },
    { kind: 'url', value: '/hearings/', is_regex: false },
];

// Rule: a team site's trainer says the training is the team's, in the site trainer and the story trainer, and a site
// that is no team's, or a blurblog's, says nothing.
test('a team site\'s trainer says its training is the team\'s, in the site trainer and the story trainer, and no other site does', () => {
    const line = view => view.make_team_lines().find('NB-classifier-team-line').map(each => each.text());
    const team_story = trainer('story', 74, { team_sites: [74] });
    assert.equal(team_story.view.is_trainer_team_site(), true);
    assert.deepEqual(line(team_story.view), ['Training on Courthouse Wire is your team\'s. Anyone on Harbor Dispatch can change it, and it decides Focus and hidden stories for everyone.']);
    assert.equal(trainer('feed', 74, { team_sites: [74] }).view.is_trainer_team_site(), true);

    assert.equal(trainer('feed', 260, { team_sites: [74] }).view.is_trainer_team_site(), false);
    assert.equal(trainer('story', 'social:9', { team_sites: [74], trainer_options: { social_feed: true } }).view.is_trainer_team_site(), false);
});

// Rule: a team site's trainer opened on a loaded site or a story asks the site's training once for its Focus rule;
// any other site, and every site of an account on no team, asks nothing new.
test('the trainer asks a site\'s Focus rule only on a team site, and keeps an answer only for the site it asked about', () => {
    const own = trainer('feed', 260, { team_sites: [] });
    own.view.load_team_training();
    assert.equal(own.page.calls.feed_classifier.length, 0);

    const team = trainer('story', 74, { team_sites: [74] });
    team.view.load_team_training();
    assert.deepEqual(team.page.calls.feed_classifier.map(call => call.feed_id), [74]);
    const courts = { rule_id: 1, place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] }, title: 'Courts' };
    team.page.calls.feed_classifier[0].callback({ code: 0, team: true, payload: {}, focus_rule: courts });
    assert.deepEqual(plain(team.drawn), [{ focus_rule: courts }]);
});

// Rule: only liked training puts stories in Focus, so only a liked rule carries the Focus mark, never a disliked one
// nor one saved for all sites (the person's own), and only where the answer names a Focus rule.
test('the Focus line and mark come only from a Focus rule, and the mark only on a liked rule not saved for all sites', () => {
    const { context } = page_context();
    const rules = context.NEWSBLUR.team_training;
    assert.equal(rules.focus_line(null), null);
    assert.equal(rules.focus_line({ rule_id: 1, title: 'Courts' }), 'Liked training here sends the team\'s notifications: Courts sends Focus stories.');
    assert.deepEqual([rules.marks_rule(1, 'feed'), rules.marks_rule(2, 'folder'), rules.marks_rule(-1, 'feed'), rules.marks_rule(0, 'feed'),
        rules.marks_rule(-2, 'feed'), rules.marks_rule(1, 'global')], [true, true, false, false, false, false]);
    const list = titles => titles.join(' and ');
    assert.equal(rules.focus_mark(rules.focus_titles([{ title: 'Courts' }, { title: 'Dock desk' }, { title: 'Courts' }]), list), 'Sends notifications for Courts and Dock desk');
    assert.equal(rules.focus_mark(rules.focus_titles(undefined), list), null);
});

// Rule: in a Manage Training list mixing team and private sites, only the team's sites and the team's folder rules
// are marked and named; a private site's rules carry nothing of the team.
test('Manage Training marks only the team\'s site and folder rules in a list that mixes them with private ones', () => {
    const { view } = trainer('feed', 74, { team_sites: [74] });
    const made = [];
    view.make_manage_classifier_item = (feed_id, type, value, score, scope, folder_name, is_regex, team) => {
        made.push({ feed_id, value, team: team || null });
        return element('div', { className: 'NB-manage-classifier-item' });
    };
    const rosa = { user_id: 7, username: 'rosa' };
    const courts = { rule_id: 1, title: 'Courts' };
    view.all_classifiers_data = {
        scoped_classifiers: { titles: [
            { title: 'levy', score: 1, scope: 'folder', folder_name: 'Harbor Dispatch - Courts', team: true, trained_by: rosa, focus_places: [courts] },
            { title: 'recipes', score: 1, scope: 'folder', folder_name: 'Reading' },
        ] },
        folders: [
            { folder_name: 'Harbor Dispatch - Courts', feeds: [{ feed_id: 74, feed_title: 'MetaFilter', team: true, focus_rule: courts,
                classifiers: { titles: [{ title: 'ferry', score: -1, trained_by: rosa }], tags: [{ tag: 'zoning', score: 1 }] } }] },
            { folder_name: 'Reading', feeds: [{ feed_id: 260, feed_title: 'Kottke', classifiers: { authors: [{ author: 'Jason', score: 1 }] } }] },
        ],
    };
    const sections = view.make_manage_classifier_sections();
    assert.deepEqual(plain(made), [
        { feed_id: 0, value: 'levy', team: { folder: true, trained_by: rosa, focus_rules: [courts] } },
        { feed_id: 0, value: 'recipes', team: null },
        { feed_id: 74, value: 'ferry', team: { trained_by: rosa, focus_rules: [courts] } },
        { feed_id: 74, value: 'zoning', team: { focus_rules: [courts] } },
        { feed_id: 260, value: 'Jason', team: null },
    ]);
    const headers = sections.flatMap(section => section.find('NB-manage-feed-header'));
    assert.deepEqual(plain(headers.map(header => header.find('NB-manage-feed-team').map(mark => mark.text()))), [['Team'], []]);
});

// Rule: "Set by" names only the person the answer names, "you" for the reader, and nothing for a rule with no name.
test('a team rule says who set it only when the answer names someone, and the reader as you', () => {
    const { context } = page_context({ user_id: 25 });
    const rules = context.NEWSBLUR.team_training;
    assert.equal(rules.set_by({ user_id: 7, username: 'rosa' }, 25), 'Set by rosa');
    assert.equal(rules.set_by({ user_id: 25, username: 'priya' }, 25), 'Set by you');
    assert.deepEqual([rules.set_by(undefined, 25), rules.set_by(null, 25), rules.set_by({ user_id: 9, username: null }, 25),
        rules.set_by({ user_id: 9, username: '' }, 25), rules.set_by({}, 25)], [null, null, null, null, null]);
});

// Rule: the Focus card names at most five liked rules, each said by its kind, in one sentence, and counts the rest.
test('the Focus card names five liked rules by their kinds in one sentence and counts the rest', () => {
    const line = estimate_line('focus', { liked: LIKED.slice(0, 5), liked_rule_count: 8 });
    assert.equal(line.text, '2.5 notifications a day for each teammate, going by the stories of the last 30 days. ' +
        'Liked here: “port expansion” in the title, the author Ana Ruiz, the tag zoning, the natural language classifier “zoning decisions”, ' +
        'and the title pattern “^Budget”, and 3 more.');
    assert.deepEqual(line.links, ['Change the team\'s training']);

    const six = estimate_line('focus', { liked: LIKED, liked_rule_count: 6 });
    assert.match(six.text, /the title pattern “\^Budget”, and one more\.$/);
    assert.doesNotMatch(six.text, /hearings/);
});

// Rule: every kind of liked rule is worded; none is dropped from the sentence.
test('every kind of liked rule the estimate names has its own words', () => {
    const { context } = page_context();
    const rules = context.NEWSBLUR.team_training;
    const kinds = ['title', 'author', 'tag', 'text', 'url', 'prompt', 'image_prompt'];
    const plain_words = kinds.map(kind => rules.liked_phrase({ kind: kind, value: 'v', is_regex: false }));
    const pattern_words = ['title', 'author', 'text', 'url'].map(kind => rules.liked_phrase({ kind: kind, value: 'v', is_regex: true }));
    const all = plain_words.concat(pattern_words);
    assert.equal(all.filter(words => !words).length, 0);
    assert.equal(new Set(all).size, all.length);
    assert.equal(rules.liked_phrase({ kind: 'image_prompt', value: 'harbor cranes', is_regex: false }), 'the natural language image classifier “harbor cranes”');
});

// Rule: when the team's training likes nothing and no whole site, the card says so instead of going quiet; a site
// liked as a whole is something liked.
test('nothing liked says the rule sends nothing until someone trains, and a site liked as a whole is not nothing', () => {
    const nothing = estimate_line('focus', { per_day: 0, liked: [], liked_rule_count: 0 });
    assert.equal(nothing.text, 'None of the stories of the last 30 days would have sent a notification. ' +
        'The team\'s training likes nothing here yet, so this rule sends nothing until someone trains it.');
    assert.deepEqual(nothing.links, ['Change the team\'s training']);

    const whole_site = estimate_line('focus', { liked: [], liked_rule_count: 0, liked_sites: [{ feed_id: 69, feed_title: 'Balloon Juice' }], liked_site_count: 1 });
    assert.match(whole_site.text, /Every story from Balloon Juice is in Focus, since the team likes the whole site\.$/);
});

// Rule: an answer from a server without liked, and every "Every new story" answer, read exactly as before.
test('an older server\'s answer and an every rule\'s answer read as they always have, with no link', () => {
    const older = estimate_line('focus', { liked_sites: [{ feed_id: 69, feed_title: 'Balloon Juice' }], liked_site_count: 1 });
    assert.equal(older.text, '2.5 notifications a day for each teammate, going by the stories of the last 30 days. ' +
        'Every story from Balloon Juice is in Focus, since the team likes the whole site.');
    assert.deepEqual(older.links, []);
    const older_nothing = estimate_line('focus', { per_day: 0 });
    assert.equal(older_nothing.text, 'None of the stories of the last 30 days would have sent a notification.');

    const every = estimate_line('every', { liked: LIKED, liked_rule_count: 6 });
    assert.equal(every.text, '2.5 notifications a day for each teammate, going by the stories of the last 30 days.');
    assert.deepEqual(every.links, []);
});

// Rule: "Change the team's training" opens the trainer on the rule's own place: the site's trainer, or Manage Training
// on the folder by the title the reader's feed list gives it, the team's top folder under the reader's own title.
test('the training link opens the trainer on the rule\'s site or folder, the top folder under the reader\'s title for it', () => {
    const open = folder_view => {
        const editor = rule_editor('focus', { liked: [] }, { folder_view: folder_view });
        editor.dialog.open_place_training();
        return { trainer: plain(editor.page.calls.trainer), site: editor.page.calls.feed_trainer };
    };
    assert.deepEqual(open({ folder_id: 3, site_id: 74 }), { trainer: [], site: [[1, 74, false]] });
    assert.deepEqual(open({ folder_id: 3 }).trainer, [{ manage_feed: 'river:Courts', manage_scope: 'folder:Dispatch desk - Courts' }]);
    assert.deepEqual(open({ folder_id: 5 }).trainer, [{ manage_feed: 'river:Labor', manage_scope: 'folder:Dispatch desk - Port and Shipping - Labor' }]);
    assert.deepEqual(open({ folder_id: 1 }).trainer, [{ manage_feed: 'river:Dispatch desk', manage_scope: 'folder:Dispatch desk' }]);
});

// Rule: Manage Training filtered to a folder lists the rules scoped to that folder, a nested personal folder and a
// team folder alike (all_classifiers names a folder rule's folder by its titles from the top level down, as the
// reader's feed list names them), and never a rule of another folder with the same title.
test('a folder filter lists the folder\'s own rules, nested or the team\'s, and not another folder\'s of the same title', () => {
    const { view } = trainer('feed', 74, { team_sites: [74], folders: {
        'Courts': ['Dispatch desk', 'Courts'], 'Labor': ['Port and Shipping', 'Labor'], 'Reading': ['Reading'],
    } });
    const folder_rule = (title, folder_name) => ({ title: title, score: 1, scope: 'folder', folder_name: folder_name });
    view.all_classifiers_data = {
        scoped_classifiers: { titles: [
            Object.assign(folder_rule('levy', 'Dispatch desk - Courts'), { team: true }),
            folder_rule('strike', 'Port and Shipping - Labor'),
            folder_rule('union', 'Work - Labor'),
            folder_rule('recipes', 'Reading'),
            { title: 'ferry', score: 1, scope: 'global', folder_name: '' },
        ] },
        folders: [],
    };
    const titles = filter_feed => view.count_classifiers('all', 'all', 'all', null, '', {}, filter_feed).title;
    assert.deepEqual([titles(null), titles('river:Courts'), titles('river:Labor'), titles('river:Reading'), titles('river:')], [5, 2, 2, 2, 5]);
});

// Rule: the add row's "Applies to" choice "All sites" saves the person's own rule, so in a team site's trainer it
// says whose sites that reaches; in any other trainer the picker's choices are as they were.
test('the add row\'s "All sites" is captioned in a team site\'s trainer and nowhere else', () => {
    const all_sites = (feed_id) => plain(trainer('feed', feed_id, { team_sites: [74] }).view.make_manage_add_scope_items()[0]);
    assert.equal(all_sites(74).caption, 'Your own sites, not the team\'s');
    assert.deepEqual(all_sites(260), { value: 'global', kind: 'global', title: 'All sites', icon_svg: 'global' });
});
