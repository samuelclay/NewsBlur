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
