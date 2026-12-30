const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');

// team_x_feeds.test.js: on a team the team pays for X feeds (apps/team/x_feeds.py), and the web says so in the Add
// Site hint and a refused add (reader_add_feed.js) and in the Usage credits tab (reader_ai_credits.js), while an
// account on no team reads what it always has.

// team_x_feeds.test.js: a stand in for $.make keeping each element's attributes, text and children, with the few
// jQuery calls the hint and the error message make on their elements. find lists every element under it carrying a
// class.
function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [], own: '', classes_added: [] };
    node.length = 1;
    node.text = value => {
        if (value === undefined) return node.own + node.kids.map(kid => (typeof kid == 'string' ? kid : kid.text())).join('');
        node.own = String(value);
        return node;
    };
    node.classes = () => String(node.attrs.className || '').split(' ');
    node.find = class_name => node.kids.filter(kid => typeof kid != 'string').flatMap(kid =>
        (kid.classes().includes(class_name) ? [kid] : []).concat(kid.find(class_name)));
    node.append = kid => { node.kids.push(kid); return node; };
    node.empty = () => { node.kids = []; node.own = ''; return node; };
    node.addClass = name => { node.classes_added.push(name); return node; };
    node.removeClass = name => { node.classes_added = node.classes_added.filter(added => added != name); return node; };
    node.slideDown = () => node;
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

// team_x_feeds.test.js: the two modules on the underscore the reader ships, with gettext's English. team_role is
// templates/base.html NEWSBLUR.Globals.team_role: 'owner' for a team's owner, absent on no team.
function page_context(globals) {
    const elements = {};
    const context = {
        NEWSBLUR: {
            Globals: Object.assign({}, globals),
            ReaderPopover: { extend: methods => methods },
            reader: { flags: {} },
            // team_x_feeds.test.js: reader_utils.js interpolate_nodes, which the tab's month figure draws with: the
            // message's text around each %(name)s, and the node given for it, a string or number as its text.
            utils: {
                interpolate_nodes: (message, nodes) => message.split(/(%\([a-z_]+\)s)/).filter(part => part).map(part => {
                    const match = part.match(/^%\(([a-z_]+)\)s$/);
                    if (!match || !(match[1] in nodes)) return part;
                    const node = nodes[match[1]];
                    return typeof node == 'string' || typeof node == 'number' ? String(node) : node;
                }),
            },
        },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        document: { documentElement: { lang: 'en' }, createTextNode: text => String(text) },
    };
    context.$ = Object.assign(selector => elements[selector] || element('div'), {
        make: element,
        trim: value => String(value).trim(),
    });
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_ai_credits.js'), context);
    vm.runInNewContext(read('media/js/newsblur/reader/reader_add_feed.js'), context);
    return { NEWSBLUR: context.NEWSBLUR, elements };
}

// team_x_feeds.test.js: what credits cost, as apps/analyzer/ai_credits.py prices sends it: a credit is a cent.
const PRICES = {
    credit_usd: 0.01, text_classifier_stories_per_credit: 50, image_classifier_stories_per_credit: 10,
    x_post_credits: 1, x_media_post_credits: 2, x_quoted_post_credits: 1,
};
const X_FEEDS = { enabled: true, can_use: true };

// team_x_feeds.test.js: a credits state as apps/profile/models.py ai_credits_state sends it. A teammate's is the
// team's (is_managed_by_team_owner); an older answer has no is_managed_by_team_owner at all.
function credits_state(fields, x_feeds) {
    return Object.assign({
        is_unlimited: false, included: 1000, used: 120, x_used: 90, ai_used: 30, resets_on: '2027-01-01',
        is_usage_billing: true, is_billing_available: false, is_paused: false, is_warning: false, pause_reason: null,
        credit_usd: 0.01, prices: PRICES,
        x_feeds: Object.assign({}, X_FEEDS, x_feeds),
    }, fields);
}

// team_x_feeds.test.js: the Add Site popover's hint as update_x_pricing_hint draws it for an X address typed in.
function add_site_hint(state, globals) {
    const page = page_context(globals);
    page.NEWSBLUR.Globals.usage_credits = state;
    const hint = element('div');
    const url = element('input');
    url.val = () => 'https://x.com/harbordispatch';
    const view = Object.assign(Object.create(page.NEWSBLUR.ReaderAddFeed), {
        $: selector => ({ '.NB-add-x-hint': hint, '.NB-add-url': url })[selector] || element('div'),
    });
    view.update_x_pricing_hint();
    const links = hint.kids.filter(kid => typeof kid != 'string' && kid.tag == 'a');
    return {
        text: hint.kids.filter(kid => typeof kid == 'string').join(''),
        links: links.map(link => ({ label: link.text(), className: link.attrs.className })),
        hidden: hint.classes_added.includes('NB-hidden'),
    };
}

// team_x_feeds.test.js: the error under the address after /reader/add_url refuses it, as error draws it.
function refused_add(data, globals) {
    const page = page_context(globals);
    const message = element('div');
    page.elements['.NB-error-message'] = message;
    const view = Object.assign(Object.create(page.NEWSBLUR.ReaderAddFeed), { $: () => element('div') });
    view.error(data);
    const action = message.find('NB-add-x-billing-action')[0];
    return {
        message: message.kids.filter(kid => typeof kid == 'string').join(''),
        buttons: action ? action.find('NB-add-open-usage-credits').map(button => button.text()) : [],
        rates: action ? action.find('NB-add-x-billing-rates').map(rates => rates.text()) : [],
    };
}

// team_x_feeds.test.js: the same refusal where the two other places that add a site draw it, the Add & Discover Sites
// card (views/add_site_view.js subscribe_to_feed) and the Try feed badge (views/feed_badge_view.js error), both through
// reader_ai_credits.js make_x_billing_action.
function refused_on_card_and_badge(data, globals) {
    const context = {
        NEWSBLUR: { Globals: Object.assign({}, globals), Views: {}, reader: { flags: {} } },
        Backbone: { View: { extend: methods => methods } },
        gettext: text => text,
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
        document: { documentElement: { lang: 'en' }, createTextNode: text => String(text) },
        console: { log: () => {} },
    };
    context.$ = Object.assign(selector => (selector && selector.tag ? selector : element('div')), { make: element });
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    for (const file of ['reader/reader_ai_credits.js', 'views/add_site_view.js', 'views/feed_badge_view.js']) {
        vm.runInNewContext(read('media/js/newsblur/' + file), context);
    }
    context.NEWSBLUR.assets = { save_add_url: (url, folder, callback) => callback(data) };

    const card = element('div', { className: 'NB-add-site-card' });
    card.find = () => ({ val: () => '', remove: () => card });
    const add = element('div', { className: 'NB-add-site-subscribe-btn' });
    add.closest = () => card;
    add.data = () => 'https://x.com/harbordispatch';
    Object.create(context.NEWSBLUR.Views.AddSiteView).subscribe_to_feed({ currentTarget: add });

    const badge_error = element('div');
    const badge = Object.assign(Object.create(context.NEWSBLUR.Views.FeedBadge), {
        $: selector => (selector == '.NB-error' ? badge_error : element('div')),
    });
    badge.error(data);

    const drawn = $error => ({
        message: $error.kids.filter(kid => typeof kid == 'string').join(''),
        buttons: $error.find('NB-add-open-usage-credits').map(button => button.text()),
        rates: $error.find('NB-add-x-billing-rates').length,
    });
    return { card: drawn(card.kids[0]), badge: drawn(badge_error) };
}

// team_x_feeds.test.js: the Usage credits tab as reader_account.js draws it from /profile/usage_billing_history.
function credits_tab(state, globals) {
    const page = page_context(globals);
    const panel = page.NEWSBLUR.AICredits.make_settings_panel(state, { invoices: [] });
    const row = $row => ({
        name: $row.find('NB-ai-credits-x-feed-name')[0].text(),
        meta: $row.find('NB-ai-credits-breakdown-meta').map(meta => meta.text()).join(''),
        value: $row.find('NB-ai-credits-breakdown-value')[0].text(),
    });
    const breakdown = panel.find('NB-ai-credits-breakdown')[0];
    const teammates = panel.find('NB-ai-credits-x-teammates');
    const site_lists = breakdown.kids.filter(kid => kid.classes().includes('NB-ai-credits-x-feeds'));
    return {
        breakdown: breakdown,
        sites: site_lists.length ? site_lists[0].find('NB-ai-credits-x-feed-row').map(row) : [],
        teammates: teammates.map($list => ({
            heading: $list.find('NB-ai-credits-x-teammates-heading').map(heading => heading.text()),
            rows: $list.find('NB-ai-credits-x-feed-row').map(row),
        })),
        rates_note: panel.find('NB-ai-credits-rates')[0].find('NB-ai-credits-limit-help')[0].text(),
    };
}

const SITES = [
    { feed_id: 7001, feed_title: 'Harbor Pilot', credits: 3, usd: 0.03, posts: 4 },
    { feed_id: 7002, feed_title: 'Port Authority', credits: 0.75, usd: 0.0075, posts: 1 },
];
const TEAMMATES = [
    { user_id: 25, username: 'priya', credits: 2.25, usd: 0.0225, posts: 3 },
    { user_id: 966001, username: null, credits: 1.5, usd: 0.015, posts: 2 },
    { user_id: 27, username: 'noor', credits: 0.75, usd: 0.0075, posts: 1 },
];
const OWNER = { team_role: 'owner' };
const EACH_PAYS = 'X feeds need usage billing on any plan. Checking an account that has nothing new is free, and replies and retweets are left out.';
const TEAM_PAYS = EACH_PAYS + " Your team pays once for each X feed's posts, however many teammates follow it.";
const TEAM_RATES = "X feeds use your team's usage credits: 1¢ a post, 2¢ with photos or video, and 1¢ more for a quoted post.";
const RATES = 'X feeds use usage credits: 1¢ a post, 2¢ with photos or video, and 1¢ more for a quoted post. Checks that find nothing new are free.';

test.describe('Test_team_x_feeds_add_site_hint', () => {
    test('a teammate whose team has usage billing off reads who turns it on, with nothing to open', () => {
        const hint = add_site_hint(credits_state({ is_managed_by_team_owner: true, is_usage_billing: false }), { team_role: 'member' });
        assert.equal(hint.hidden, false);
        assert.deepEqual(hint.links, []);
        assert.ok(hint.text.startsWith(TEAM_RATES), hint.text);
        assert.match(hint.text, /Your team's usage billing is off, and only your team's owner can turn it on\.$/);
    });

    test("a teammate whose team has usage billing on reads the rates on the team's credits and nothing more", () => {
        const hint = add_site_hint(credits_state({ is_managed_by_team_owner: true, is_usage_billing: true }), { team_role: 'manager' });
        assert.deepEqual(hint.links, []);
        assert.equal(hint.text, TEAM_RATES + ' Checks that find nothing new are free.');
    });

    test("an account on no team and a team's owner keep the rates and the link to turn usage billing on", () => {
        const no_team = add_site_hint(credits_state({ is_usage_billing: false }), {});
        const owner = add_site_hint(credits_state({ is_usage_billing: false, is_managed_by_team_owner: false }), OWNER);
        for (const hint of [no_team, owner]) {
            assert.equal(hint.text, RATES);
            assert.deepEqual(hint.links, [{ label: 'Turn on usage billing', className: 'NB-add-open-usage-credits' }]);
        }
    });

    test('a teammate who can manage usage billing keeps team wording and gets the link to turn usage billing on', () => {
        const hint = add_site_hint(
            credits_state({ is_managed_by_team_owner: true, can_manage_usage_billing: true, is_usage_billing: false }),
            { team_role: 'member' }
        );
        assert.equal(hint.hidden, false);
        assert.equal(hint.text, TEAM_RATES + ' Checks that find nothing new are free.');
        assert.deepEqual(hint.links, [{ label: 'Turn on usage billing', className: 'NB-add-open-usage-credits' }]);
    });
});

test.describe('Test_team_x_feeds_refused_add', () => {
    test("a teammate refused for the team's usage billing or its limit reads the server's message alone", () => {
        for (const reason of ['team_billing_off', 'team_limit']) {
            const message = "X feeds use your team's usage credits, and your team's owner manages usage billing. Ask them to turn it on to follow X accounts.";
            const refused = refused_add({ code: -1, message: message, x_billing_reason: reason }, { team_role: 'member' });
            assert.equal(refused.message, message);
            assert.deepEqual(refused.buttons, [], reason);
            assert.deepEqual(refused.rates, [], reason);
        }
    });

    test('an account on no team refused for its usage billing keeps the button and the rates', () => {
        const billing_off = refused_add({ code: -1, message: 'Turn on usage billing to follow X accounts.', requires_usage_billing: true, x_billing_reason: 'billing_off', usage_credits_prices: PRICES }, {});
        assert.deepEqual(billing_off.buttons, ['Open Usage credits']);
        assert.deepEqual(billing_off.rates, [RATES]);
        const limit = refused_add({ code: -1, message: 'Your usage credits reached your monthly limit.', requires_usage_billing: true, x_billing_reason: 'limit', usage_credits_prices: PRICES }, OWNER);
        assert.deepEqual(limit.buttons, ['Change limit in Usage credits']);
        assert.equal(limit.rates.length, 1);
    });

    test("the Add & Discover Sites card and the Try feed badge show a teammate the server's message alone, and everyone else the button", () => {
        const message = "X feeds use your team's usage credits, and your team's owner manages usage billing. Ask them to turn it on to follow X accounts.";
        for (const reason of ['team_billing_off', 'team_limit']) {
            const refused = refused_on_card_and_badge({ code: -1, message: message, x_billing_reason: reason }, { team_role: 'member' });
            for (const place of [refused.card, refused.badge]) {
                assert.deepEqual(place, { message: message, buttons: [], rates: 0 }, reason);
            }
        }
        const no_team = refused_on_card_and_badge({ code: -1, message: 'Turn on usage billing to follow X accounts.', requires_usage_billing: true, x_billing_reason: 'billing_off', usage_credits_prices: PRICES }, {});
        for (const place of [no_team.card, no_team.badge]) {
            assert.deepEqual(place.buttons, ['Open Usage credits']);
            assert.equal(place.rates, 1);
        }
    });
});

test.describe('Test_team_x_feeds_rates_note', () => {
    test("a teammate and a team's owner read that the team pays once for a feed", () => {
        assert.equal(credits_tab(credits_state({ is_managed_by_team_owner: true }), { team_role: 'member' }).rates_note, TEAM_PAYS);
        assert.equal(credits_tab(credits_state({ is_managed_by_team_owner: false }), OWNER).rates_note, TEAM_PAYS);
    });

    test("an account on no team, and an older answer, read the note without the team's sentence", () => {
        assert.equal(credits_tab(credits_state({ is_managed_by_team_owner: false }), { team_role: null }).rates_note, EACH_PAYS);
        assert.equal(credits_tab(credits_state({}), {}).rates_note, EACH_PAYS);
    });
});

test.describe('Test_team_x_feeds_owner_teammates', () => {
    test("a team's owner reads each teammate's share under the sites, in the server's order and the sites' form", () => {
        const tab = credits_tab(credits_state({ is_managed_by_team_owner: false }, { feeds: SITES, teammates: TEAMMATES }), OWNER);
        assert.deepEqual(tab.sites.map(site => site.name), ['Harbor Pilot', 'Port Authority']);
        assert.equal(tab.teammates.length, 1);
        assert.deepEqual(tab.teammates[0].heading, ["Your teammates' own X feeds"]);
        // team_x_feeds.test.js: a row shows its credits alone, as each site's row does (reader_ai_credits.js
        // make_x_usage_row), in whole credits or "Less than 1" (format_credits).
        assert.deepEqual(tab.teammates[0].rows, [
            { name: 'priya', meta: '', value: '2' },
            { name: 'A former teammate', meta: '', value: '2' },
            { name: 'noor', meta: '', value: 'Less than 1' },
        ]);
        // team_x_feeds.test.js: noor's share and Port Authority have the same posts, credits and dollars.
        const port = tab.sites[1];
        assert.deepEqual([port.meta, port.value], [tab.teammates[0].rows[2].meta, tab.teammates[0].rows[2].value]);
    });

    test('a teammate is never drawn a list of shares', () => {
        const tab = credits_tab(credits_state({ is_managed_by_team_owner: true }, { teammates: TEAMMATES }), { team_role: 'member' });
        assert.deepEqual(tab.teammates, []);
    });

    test('with no share yet, the X feeds group is drawn exactly as an answer without the key', () => {
        const without_key = credits_tab(credits_state({ is_managed_by_team_owner: false }, { feeds: SITES }), OWNER);
        const empty = credits_tab(credits_state({ is_managed_by_team_owner: false }, { feeds: SITES, teammates: [] }), OWNER);
        assert.deepEqual(empty.teammates, []);
        assert.deepEqual(without_key.teammates, []);
        assert.equal(JSON.stringify(empty.breakdown), JSON.stringify(without_key.breakdown));
        assert.equal(empty.breakdown.kids.length, 3);
    });
});

// team_x_feeds.test.js: Sort by relevance's AI matching on the same tab, drawn by the same harness. The server sends
// what matching took from the month (relevance_used, null for an account without Sort by relevance whose matching
// took nothing), what classifiers took apart from it (classifier_used), and the price and pause line in prices
// (apps/analyzer/ai_credits.py _usage_credits and prices).
const RELEVANCE_PRICES = Object.assign({}, PRICES, { relevance_stories_per_credit: 20, relevance_included_percent: 80 });
const PLAN_PAYS = 'Sort by relevance uses only the credits your plan includes and is never billed.';
const TEAM_PLAN_PAYS = "Sort by relevance uses only the credits your team's plan includes and is never billed.";
const PAUSES_AT_80 = ' It pauses for the month once 80% of them are used.';

// team_x_feeds.test.js: the rate card's rows and the help lines under it, and the breakdown's rows (not its X feeds
// lists), each row as its label and value.
function credits_card(state, globals) {
    const panel = page_context(globals).NEWSBLUR.AICredits.make_settings_panel(state, { invoices: [] });
    const rates = panel.find('NB-ai-credits-rates')[0];
    const breakdown = panel.find('NB-ai-credits-breakdown')[0];
    const row = (label, value) => $row => [$row.find(label)[0].text(), $row.find(value)[0].text()];
    return {
        month_sublabel: panel.find('NB-ai-credits-month')[0].find('NB-preference-sublabel')[0].text(),
        rates: rates.find('NB-ai-credits-rate-row').map(row('NB-ai-credits-rate-label', 'NB-ai-credits-rate-value')),
        help: rates.find('NB-ai-credits-limit-help').map($help => $help.text()),
        breakdown: breakdown.kids.filter(kid => kid.classes().includes('NB-ai-credits-breakdown-row'))
            .map(row('NB-ai-credits-breakdown-label', 'NB-ai-credits-breakdown-value')),
    };
}

// team_x_feeds.test.js: a month of 120 credits, 90 on X feeds and 30 on classifiers and matching together (ai_used),
// as each server sends it: an older one without classifier_used and relevance_used.
function relevance_state(fields) {
    return credits_state(Object.assign({ prices: RELEVANCE_PRICES, is_managed_by_team_owner: false }, fields));
}

test.describe('Test_usage_credits_sort_by_relevance', () => {
    test("an account with Sort by relevance reads its rate after the image classifier and its month's matching after the classifiers, at 0 as well as with some", () => {
        for (const [relevance_used, shown] of [[0, '0 credits'], [2.35, '2 credits'], [0.15, 'Less than 1 credit']]) {
            const card = credits_card(relevance_state({ classifier_used: 30 - relevance_used, relevance_used: relevance_used }), {});
            assert.deepEqual(card.rates.slice(-3), [
                ['Text classifier', '1 credit per 50 stories'],
                ['Image classifier', '1 credit per 10 stories'],
                ['Sort by relevance', '1 credit per 20 stories'],
            ], String(relevance_used));
            assert.deepEqual(card.help, [EACH_PAYS, PLAN_PAYS + PAUSES_AT_80], String(relevance_used));
            assert.deepEqual(card.breakdown.map(([label]) => label), ['X feeds', 'Natural language classifiers', 'Sort by relevance']);
            assert.equal(card.breakdown[2][1], shown);
        }
    });

    test('an account without Sort by relevance, and a server that sends no figure, read the tab as before, and a figure without its price draws no rate', () => {
        const before = credits_card(credits_state({ is_managed_by_team_owner: false }), {});
        const without = credits_card(relevance_state({ classifier_used: 30, relevance_used: null }), {});
        for (const card of [before, without]) {
            assert.equal(card.rates[card.rates.length - 1][0], 'Image classifier');
            assert.deepEqual(card.help, [EACH_PAYS]);
            assert.deepEqual(card.breakdown, [['X feeds', '90 credits'], ['Natural language classifiers', '30 credits']]);
        }
        const unpriced = credits_card(credits_state({ is_managed_by_team_owner: false, classifier_used: 28.5, relevance_used: 1.5 }), {});
        assert.equal(unpriced.rates[unpriced.rates.length - 1][0], 'Image classifier');
        assert.deepEqual(unpriced.help, [EACH_PAYS]);
        assert.deepEqual(unpriced.breakdown[2], ['Sort by relevance', '2 credits']);
    });

    test('the classifiers row leaves out what matching took when the server says what classifiers took', () => {
        const card = credits_card(relevance_state({ classifier_used: 18, relevance_used: 12 }), {});
        assert.deepEqual(card.breakdown, [
            ['X feeds', '90 credits'], ['Natural language classifiers', '18 credits'], ['Sort by relevance', '12 credits'],
        ]);
    });

    test("the classifiers row reads classifiers and matching together from a server that doesn't say what classifiers took", () => {
        const older = credits_card(credits_state({ is_managed_by_team_owner: false }), {});
        const oldest = credits_card(credits_state({ is_managed_by_team_owner: false, ai_used: undefined }), {});
        for (const card of [older, oldest]) {
            assert.deepEqual(card.breakdown[1], ['Natural language classifiers', '30 credits']);
        }
    });

    test("the help line says the plan's credits pay for Sort by relevance, and the team's plan's for a teammate and a team's owner", () => {
        assert.equal(credits_card(relevance_state({ relevance_used: 0 }), {}).help[1], PLAN_PAYS + PAUSES_AT_80);
        const teammate = credits_card(relevance_state({ relevance_used: 0, is_managed_by_team_owner: true }), { team_role: 'member' });
        const owner = credits_card(relevance_state({ relevance_used: 0 }), OWNER);
        for (const card of [teammate, owner]) {
            assert.equal(card.help[1], TEAM_PLAN_PAYS + PAUSES_AT_80);
        }
    });

    test("the month card names Sort by relevance among what spends the credits while matching has a figure, and keeps today's sentence without one", () => {
        for (const relevance_used of [0, 2.35]) {
            assert.equal(credits_card(relevance_state({ relevance_used: relevance_used }), {}).month_sublabel,
                'Natural language classifiers, X feeds and Sort by relevance spend the same credits.', String(relevance_used));
        }
        for (const card of [credits_card(relevance_state({ relevance_used: null }), {}), credits_card(credits_state({}), {})]) {
            assert.equal(card.month_sublabel, 'Natural language classifiers and X feeds spend the same credits.');
        }
    });

    test('the help line names the percent the server sends, and leaves the pause out when none is sent', () => {
        const at = percent => Object.assign({}, RELEVANCE_PRICES, { relevance_included_percent: percent });
        assert.equal(credits_card(relevance_state({ relevance_used: 0, prices: at(75) }), {}).help[1],
            PLAN_PAYS + ' It pauses for the month once 75% of them are used.');
        for (const percent of [undefined, null]) {
            assert.equal(credits_card(relevance_state({ relevance_used: 0, prices: at(percent) }), {}).help[1], PLAN_PAYS);
            const teammate = credits_card(relevance_state({ relevance_used: 0, prices: at(percent), is_managed_by_team_owner: true }), { team_role: 'member' });
            assert.equal(teammate.help[1], TEAM_PLAN_PAYS);
        }
    });
});

test.describe('Test_team_usage_billing_controls', () => {
    test('can_manage_usage_billing grants billing controls while is_managed_by_team_owner keeps team wording', () => {
        const member_state = relevance_state({
            is_managed_by_team_owner: true,
            can_manage_usage_billing: true,
            is_billing_available: true,
            is_usage_billing: false,
            is_paused: true,
            pause_reason: 'credits',
            relevance_used: 0,
        });
        const page = page_context({ team_role: 'member' });
        const panel = page.NEWSBLUR.AICredits.make_settings_panel(member_state, { invoices: [] });

        // Team wording stays intact for a member when is_managed_by_team_owner is true.
        const help = panel.find('NB-ai-credits-rates')[0].find('NB-ai-credits-limit-help').map(node => node.text());
        assert.deepEqual(help, [TEAM_PAYS, TEAM_PLAN_PAYS + PAUSES_AT_80]);

        // Billing setup controls and pause action are enabled via can_manage_usage_billing.
        assert.equal(panel.find('NB-ai-credits-setup').length, 2);
        const described = page.NEWSBLUR.AICredits.describe(member_state, true);
        assert.equal(described.action, 'billing');
        assert.ok(!described.lines.includes(page.NEWSBLUR.AICredits.team_owner_text()));

        // With usage billing on, member gets limit & cancel controls while overage copy still credits the team owner.
        const active_state = Object.assign({}, member_state, {
            is_usage_billing: true,
            is_paused: false,
            pause_reason: null,
            used: 1200,
            overage_credits: 200,
            monthly_limit: 50,
            immediate_charge_usd: 25,
            minimum_charge_usd: 1,
        });
        const active_panel = page.NEWSBLUR.AICredits.make_settings_panel(active_state, { invoices: [] });
        assert.equal(active_panel.find('NB-ai-credits-limit-input').length, 1);
        assert.equal(active_panel.find('NB-ai-credits-cancel').length, 1);
        assert.match(page.NEWSBLUR.AICredits.figure_explain_text(active_state), /billed to your team's owner/);
        // Teammate still never sees the owner's personal usage invoices or teammate X share breakdown.
        assert.equal(active_panel.find('NB-ai-credits-history').length, 0);
        assert.equal(active_panel.find('NB-ai-credits-x-teammates').length, 0);
    });

    test('when can_manage_usage_billing is false or omitted on a managed team account, billing controls stay disabled', () => {
        for (const extra of [{ can_manage_usage_billing: false }, {}]) {
            const state = credits_state(Object.assign({
                is_managed_by_team_owner: true,
                is_billing_available: true,
                is_usage_billing: false,
                is_paused: true,
                pause_reason: 'credits',
            }, extra));
            const page = page_context({ team_role: 'member' });
            const panel = page.NEWSBLUR.AICredits.make_settings_panel(state, { invoices: [] });
            assert.equal(panel.find('NB-ai-credits-setup').length, 0);
            assert.match(panel.find('NB-ai-credits-billing')[0].text(), /Your team's owner manages usage billing/);
            const described = page.NEWSBLUR.AICredits.describe(state, true);
            assert.equal(described.action, null);
            assert.ok(described.lines.includes(page.NEWSBLUR.AICredits.team_owner_text()));
        }
    });
});
