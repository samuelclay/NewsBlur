const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// team_notify_browser.test.js: the card at the top of the feed list that offers this browser's notifications to
// someone a team rule sends Browser to (views/team_notify_browser_card_view.js, with common/team_notifications.js
// shows_browser_card), "Turn on" through the page's own reader/reader_web_push.js, and the open tab's own
// notifications (reader/reader.js push_notification_setup and push_notification) through the vendor
// media/js/vendor/push.js the reader ships. Each page load is a fresh vm whose window is one stand-in browser that
// outlives the page, as a real one does: its notification permission, what the person answers when asked, and its
// localStorage. A prompt is counted only when a browser shows one, asked while its permission was never answered.
// Drawing is stood in for: $.make keeps what is drawn, and the feed list is an element in the document.
const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const gettext = text => text;
const ngettext = (singular, plural, count) => (count == 1 ? singular : plural);
const interpolate = (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name]));

const CHROME_MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
const SAFARI_IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1';
const BLOCKED_LINE = "This browser is blocking notifications. Allow them for NewsBlur in the browser's settings to get them when NewsBlur is closed.";
const HOME_SCREEN_LINE = 'To get notifications on this iPhone or iPad, add NewsBlur to your Home Screen: tap Share, then Add to Home Screen, and open NewsBlur from there.';
const OFFER_LINE = 'Get notifications in this browser, even when NewsBlur is closed.';

const settle = async () => {
    for (let i = 0; i < 40; i++) await new Promise(resolve => setImmediate(resolve));
};

function element(tag, attributes, children) {
    const node = { tag: tag, attrs: {}, kids: [], parent: null };
    node.classes = () => String(node.attrs.className || '').split(' ').filter(Boolean);
    node.find = class_name => node.kids.filter(kid => kid && kid.tag).flatMap(kid =>
        (kid.classes().includes(class_name) ? [kid] : []).concat(kid.find(class_name)));
    const adopt = kid => {
        if (kid.parent) kid.remove();
        kid.parent = node;
        return kid;
    };
    const take = value => {
        if (typeof value == 'string') node.kids.push(value);
        else if (Array.isArray(value)) value.flat(Infinity).forEach(item => { if (item) take(item); });
        else if (value && value.tag) node.kids.push(adopt(value));
        else if (value) Object.assign(node.attrs, value);
    };
    // team_notify_browser.test.js: what a view does with its own element, and the feed list with the card.
    node.attr = values => { Object.assign(node.attrs, values); return node; };
    node.toggleClass = (name, on) => {
        node.attrs.className = node.classes().filter(each => each != name).concat(on ? [name] : []).join(' ');
        return node;
    };
    node.empty = () => {
        node.kids.forEach(kid => { if (kid && kid.tag) kid.parent = null; });
        node.kids = [];
        return node;
    };
    node.append = value => { take(value); return node; };
    node.prepend = kid => { node.kids.unshift(adopt(kid)); return node; };
    node.remove = () => {
        if (node.parent) node.parent.kids = node.parent.kids.filter(kid => kid !== node);
        node.parent = null;
        return node;
    };
    node.contains = other => {
        for (let at = other; at; at = at.parent) if (at === node) return true;
        return false;
    };
    take(attributes);
    if (children !== undefined) take(children);
    return node;
}

// team_notify_browser.test.js: the words a drawing holds, in order.
const words = node => (typeof node == 'string' ? node : node.kids.map(words).join(' '));

// team_notify_browser.test.js: one browser profile. options.permission is Notification.permission now, and
// options.answer what the person answers when asked: 'granted', 'denied', or 'closed' for a prompt closed without an
// answer. options.tab_on_iphone is Safari in a tab on an iPhone, which has no notifications at all, and
// options.no_notifications a browser without them.
function browser(options = {}) {
    const state = {
        permission: options.permission || 'default',
        answer: options.answer || 'granted',
        prompts: 0,
        shown: [],
        storage: new Map(),
        timers: [],
    };
    function Notification(title, notification_options) {
        state.shown.push({ title, body: notification_options.body });
        this.close = () => {};
        this.addEventListener = () => {};
    }
    Object.defineProperty(Notification, 'permission', { get: () => state.permission });
    Notification.requestPermission = callback => {
        if (state.permission == 'default') {
            state.prompts += 1;
            if (state.answer != 'closed') state.permission = state.answer;
        }
        if (callback) callback(state.permission);
        return Promise.resolve(state.permission);
    };
    const has_notifications = !options.tab_on_iphone && !options.no_notifications;
    const w = {
        navigator: { userAgent: options.tab_on_iphone ? SAFARI_IPHONE : CHROME_MAC, maxTouchPoints: 0 },
        Notification: has_notifications ? Notification : undefined,
        matchMedia: () => ({ matches: false }),
        localStorage: {
            getItem: key => (state.storage.has(key) ? state.storage.get(key) : null),
            setItem: (key, value) => state.storage.set(key, String(value)),
            removeItem: key => state.storage.delete(key),
        },
        location: { href: 'https://www.newsblur.com/', origin: 'https://www.newsblur.com' },
        URL,
        crypto: { randomUUID: () => 'device-1' },
        // team_notify_browser.test.js: timers never run on their own; a test fires one or sees that it is pending.
        setTimeout: (fn, ms) => {
            state.timers.push({ fn, ms, fired: false });
            return state.timers.length;
        },
        clearTimeout: () => {},
        focus: () => {},
        addEventListener: () => {},
    };
    state.pending = ms => state.timers.filter(timer => timer.ms == ms && !timer.fired);
    state.fire = timer => {
        timer.fired = true;
        timer.fn();
    };
    return { w, state };
}

// team_notify_browser.test.js: a team rule as the feed list gives it on a site (contract section 3).
function rule(changes) {
    return Object.assign({
        rule_id: 1, place: { kind: 'folder', folder_id: 3, folder_path: ['Courts'] }, trigger: 'focus', frequency: 'immediately',
        channels: ['phone', 'browser'], dropped: [], off: false, required: false,
        set_by: { user_id: 23, username: 'maya' }, changed_by: null, required_by: null,
    }, changes);
}

const team_site = (entries, id) => ({ id: id || 69, feed_title: 'Courts', team_notifications: [].concat(entries) });

// team_notify_browser.test.js: one page load in the browser b, signed in as options.user_id (25), with the sites of
// options.sites (one team site whose rule sends Browser). offer() is the feed list drawn (views/feed_list_view.js).
function page(b, options = {}) {
    const sites = options.sites || [team_site(rule())];
    const requests = [];
    const chain = new Proxy(function () {}, {
        get: (target, key) => (key === 'length' ? 0 : chain),
        apply: () => chain,
    });
    const root = element('html');
    const feed_lists = element('div', { className: 'NB-feedlists' });
    root.append(feed_lists);
    const feed_of = attributes => ({ id: attributes.id, attributes, get: key => attributes[key] });
    const context = vm.createContext(Object.assign({}, b.w, {
        console: { log() {} },
        document: { documentElement: root },
        NEWSBLUR: {
            Views: {},
            Globals: { is_authenticated: true, user_id: options.user_id || 25 },
            log() {},
            assets: {
                feeds: sites.map(feed_of),
                get_feed: id => sites.map(feed_of).find(feed => String(feed.id) === String(id)),
                // team_notify_browser.test.js: every request is answered as an older server answers the Web Push
                // routes, 404, which means nothing to do.
                make_request(url, data, callback, error_callback) {
                    requests.push(url);
                    Promise.resolve().then(() => error_callback({ status: 404 }));
                },
            },
        },
        Backbone: {
            Router: { extend: methods => methods },
            // team_notify_browser.test.js: Backbone.View's constructor and remove, as much of them as the card uses.
            View: {
                extend: (proto, statics) => {
                    const View = function (view_options) {
                        this.el = element('div', { className: proto.className || '' });
                        this.$el = this.el;
                        if (this.initialize) this.initialize(view_options);
                    };
                    View.prototype = Object.assign({ remove() { this.$el.remove(); return this; } }, proto);
                    return Object.assign(View, statics);
                },
            },
        },
        gettext, ngettext, interpolate,
    }));
    context.window = context;
    context.$ = context.jQuery = Object.assign(() => chain, { make: element, favicon_image_url: () => '/icon.png' });
    ['media/js/vendor/underscore-1.4.3.js', 'media/js/vendor/underscore.string.js', 'media/js/vendor/push.js',
        'media/js/newsblur/common/team_notifications.js', 'media/js/newsblur/reader/reader_web_push.js',
        'media/js/newsblur/views/team_notify_browser_card_view.js', 'media/js/newsblur/reader/reader.js',
    ].forEach(file => vm.runInContext(read(file), context));
    const NEWSBLUR = context.NEWSBLUR;
    const Card = NEWSBLUR.Views.TeamNotifyBrowserCardView;
    const reader = Object.assign(Object.create(NEWSBLUR.Reader), { flags: {} });
    return {
        sites,
        requests,
        reader,
        offer: () => Card.offer(feed_lists, sites, context.window),
        cards: () => feed_lists.find('NB-team-notify-card'),
        card: () => Card.card,
    };
}

// team_notify_browser.test.js: a click on one of the card's buttons, which has to be drawn, through the card's events.
function click(card, class_name) {
    assert.ok(card.el.find(class_name).length, class_name + ' is drawn');
    card[card.events['click .' + class_name]]({ preventDefault() {} });
}

const buttons = card => ['NB-team-notify-card-on', 'NB-team-notify-card-later'].filter(name => card.el.find(name).length);

test("the card is offered while a team rule sends the person Browser, never for a rule without it, one they dropped Browser from or turned off, or a site that is no team's, and always for a required rule", () => {
    const offered = sites => {
        const loaded = page(browser(), { sites });
        loaded.offer();
        return loaded.cards().length;
    };
    assert.equal(offered([team_site(rule())]), 1);
    assert.equal(offered([team_site(rule({ channels: ['phone', 'email'] }))]), 0, 'no rule sends Browser');
    assert.equal(offered([team_site(rule({ dropped: ['browser'] }))]), 0, 'they dropped Browser');
    assert.equal(offered([team_site(rule({ off: true }))]), 0, 'they turned the rule off');
    assert.equal(offered([{ id: 70, feed_title: 'Port', notification_types: ['web'] }]), 0, "a site that is no team's");
    assert.equal(offered([team_site(rule({ dropped: ['browser'], off: true, required: true }))]), 1, 'a required rule');
    assert.equal(offered([team_site(rule({ dropped: ['browser'] })), team_site(rule({ rule_id: 2, channels: ['browser'] }), 71)]), 1,
        'another rule still sends Browser');
});

test('the card is offered only by a browser that was never asked: not once it allowed or blocked notifications, nor one without them; in an iPhone tab "Turn on" says how to add NewsBlur to the Home Screen and asks nothing', async () => {
    for (const permission of ['granted', 'denied']) {
        const answered = page(browser({ permission }));
        answered.offer();
        assert.equal(answered.cards().length, 0, permission);
    }
    const without = page(browser({ no_notifications: true }));
    without.offer();
    assert.equal(without.cards().length, 0, 'a browser without notifications');

    const tab = browser({ tab_on_iphone: true });
    const loaded = page(tab);
    loaded.offer();
    assert.equal(loaded.cards().length, 1);
    click(loaded.card(), 'NB-team-notify-card-on');
    await settle();
    assert.equal(words(loaded.card().el).includes(HOME_SCREEN_LINE), true);
    assert.deepEqual(buttons(loaded.card()), ['NB-team-notify-card-later']);
    assert.equal(tab.state.prompts, 0);
});

test('"Turn on" asks in its click; allowed, the card says so and goes 5 seconds later; blocked, it says how to allow them and keeps "Not now"; a prompt closed without an answer leaves the offer as it was', async () => {
    const allowed = browser({ answer: 'granted' });
    const on = page(allowed);
    on.offer();
    click(on.card(), 'NB-team-notify-card-on');
    assert.equal(allowed.state.prompts, 1, 'asked within the click');
    await settle();
    assert.equal(words(on.card().el).includes('Notifications are on for this browser.'), true);
    assert.deepEqual(buttons(on.card()), []);
    assert.equal(on.cards().length, 1, 'still there before the 5 seconds');
    const going = allowed.state.pending(5000);
    assert.equal(going.length, 1);
    allowed.state.fire(going[0]);
    assert.equal(on.cards().length, 0);
    on.offer();
    assert.equal(on.cards().length, 0, 'the feed list drawn again offers nothing once allowed');

    const refused = browser({ answer: 'denied' });
    const blocked = page(refused);
    blocked.offer();
    click(blocked.card(), 'NB-team-notify-card-on');
    await settle();
    assert.equal(words(blocked.card().el).includes(BLOCKED_LINE), true);
    assert.equal(blocked.card().el.classes().includes('NB-team-notify-card-blocked'), true);
    assert.deepEqual(buttons(blocked.card()), ['NB-team-notify-card-later']);
    assert.deepEqual(refused.state.pending(5000), [], 'a blocked card stays until it is closed');

    const unanswered = browser({ answer: 'closed' });
    const closed = page(unanswered);
    closed.offer();
    click(closed.card(), 'NB-team-notify-card-on');
    await settle();
    assert.equal(unanswered.state.prompts, 1);
    assert.equal(words(closed.card().el).includes(OFFER_LINE), true);
    assert.deepEqual(buttons(closed.card()), ['NB-team-notify-card-on', 'NB-team-notify-card-later']);
});

test('"Not now" takes the card away for good for the account that said it in this browser, and another account signed in to the same browser is still offered it', () => {
    const b = browser();
    const first = page(b);
    first.offer();
    click(first.card(), 'NB-team-notify-card-later');
    assert.equal(first.cards().length, 0);
    first.offer();
    assert.equal(first.cards().length, 0, 'the feed list drawn again');
    const next = page(b);
    next.offer();
    assert.equal(next.cards().length, 0, 'the next page load');
    const other = page(b, { user_id: 27 });
    other.offer();
    assert.equal(other.cards().length, 1, 'another account');
    assert.equal(b.state.prompts, 0);
});

test('the feed list drawn again keeps a single card, takes the offer away once no rule sends Browser any more, and keeps a card showing what "Turn on" answered', async () => {
    const loaded = page(browser());
    loaded.offer();
    loaded.offer();
    assert.equal(loaded.cards().length, 1);
    loaded.sites[0].team_notifications = [rule({ dropped: ['browser'] })];
    loaded.offer();
    assert.equal(loaded.cards().length, 0, 'they dropped Browser from the one rule that sent it');

    const blocked = page(browser({ answer: 'denied' }));
    blocked.offer();
    click(blocked.card(), 'NB-team-notify-card-on');
    await settle();
    blocked.offer();
    assert.equal(blocked.cards().length, 1);
    assert.equal(words(blocked.cards()[0]).includes(BLOCKED_LINE), true);
});

test("the server's message that a site's notifications are set up, and a story arriving in an open tab, never ask for the permission; once it is allowed the tab shows them", () => {
    for (const options of [{}, { permission: 'denied' }, { no_notifications: true }, { tab_on_iphone: true }]) {
        const b = browser(options);
        const loaded = page(b);
        loaded.reader.handle_realtime_update('priya', 'notification:setup:69');
        loaded.reader.handle_realtime_update('priya', 'notification:69:abc123,A story');
        assert.equal(b.state.prompts, 0, JSON.stringify(options));
        assert.deepEqual(b.state.shown, [], JSON.stringify(options));
    }

    const allowed = browser({ permission: 'granted' });
    const loaded = page(allowed);
    loaded.reader.handle_realtime_update('priya', 'notification:setup:69');
    loaded.reader.handle_realtime_update('priya', 'notification:69:abc123,A story');
    assert.deepEqual(allowed.state.shown, [
        { title: 'NewsBlur', body: 'Courts notifications are set up' },
        { title: 'Courts', body: 'A story' },
    ]);
});
