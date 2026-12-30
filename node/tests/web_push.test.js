const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

// web_push.test.js: web piece W1, the browser as a notification device. Each page load runs the page's own code
// (media/js/newsblur/reader/reader_web_push.js, views/feed_notification_view.js, and reader.js for push_notification
// and logout) in a fresh vm against one stand-in browser that outlives the page, as a real one does: its notification
// permission, localStorage, service worker registration and push subscription. The page's requests go through a
// stand-in make_request that records them and answers as the server's contract says. The service worker
// (media/js/newsblur/push_worker.js) runs in its own vm, given the events a browser dispatches.

function repo_file(relative_path) {
    return fs.readFileSync(path.join(__dirname, '..', '..', relative_path), 'utf8');
}

const ORIGIN = 'https://www.newsblur.com';
const KEY_BYTES = Buffer.alloc(65, 7);
KEY_BYTES[0] = 4;
const KEY = KEY_BYTES.toString('base64url');
const CHROME_MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
const SAFARI_IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1';
const DAY = 24 * 60 * 60 * 1000;

const settle = async () => {
    for (let i = 0; i < 40; i++) await new Promise(resolve => setImmediate(resolve));
};

// web_push.test.js: one browser profile. options.permission is Notification.permission now, options.answer what the
// person answers when asked; options.tab_on_iphone is Safari in a tab on an iPhone, which has neither notifications
// nor a push manager; options.standalone is NewsBlur opened from the Home Screen. options.root_worker is another
// service worker registered for /, with a subscription of its own: getRegistration('/push/') answers it, as browsers
// answer the longest matching scope, whenever the push worker has no registration. state.lookup_fails and
// state.subscription_lookup_fails make getRegistration and getSubscription fail; state.register_fails, 'reject' or
// 'throw', makes registering a worker fail that way, and 'nothing' makes it answer no registration at all.
//
// Registering a worker goes as in a browser: register answers the registration while the new worker is still
// installing, and the worker of before, if any, stays active until the new one has installed and activated, each
// step a turn of the event loop later with its statechange. state.install says how the installation goes:
// 'activate' (the default), 'fail' (the new worker turns redundant and the one of before stays active), 'hold' (it
// stays installing until the test calls state.resume), or 'fail_at_once' (it failed before the page looked, so
// register answers a registration with no new worker in it). Asked for the address its newest worker already has, it
// installs nothing, as a browser does.
function browser(options = {}) {
    const state = {
        permission: options.permission || 'default',
        answer: options.answer || 'granted',
        asked: 0,
        storage: new Map(),
        registration: null,
        subscription: null,
        registered: [],
        subscribed: [],
        unsubscribed: 0,
        unregistered: 0,
        timers: [],
        device_ids: 0,
        lookup_fails: false,
        subscription_lookup_fails: false,
        register_fails: false,
        install: 'activate',
        workers: [],
        root: null,
        root_unsubscribed: 0,
        root_unregistered: 0,
    };
    const subscription = (endpoint, key) => ({
        endpoint,
        options: { applicationServerKey: key ? Uint8Array.from(key).buffer : null },
        toJSON: () => ({ endpoint, expirationTime: null, keys: { p256dh: 'p256dh', auth: 'auth' } }),
        unsubscribe() {
            state.unsubscribed += 1;
            if (state.subscription === this) state.subscription = null;
            return Promise.resolve(true);
        },
    });
    // web_push.test.js: a service worker, kept in state.workers so a test can count the statechange listeners left on
    // each.
    const worker = (url, worker_state) => {
        const listeners = [];
        const made = {
            scriptURL: new URL(url, ORIGIN + '/').href,
            state: worker_state,
            listeners,
            addEventListener(type, listener) { if (type == 'statechange') listeners.push(listener); },
            removeEventListener(type, listener) {
                const at = listeners.indexOf(listener);
                if (type == 'statechange' && at >= 0) listeners.splice(at, 1);
            },
            become(next) {
                this.state = next;
                listeners.slice().forEach(listener => listener({ target: this }));
            },
        };
        state.workers.push(made);
        return made;
    };
    // web_push.test.js: a registration for /push/ whose active worker is the one at url, or none.
    const registration = url => ({
        scope: ORIGIN + '/push/',
        active: url ? worker(url, 'activated') : null,
        waiting: null,
        installing: null,
        pushManager: {
            getSubscription: () => (state.subscription_lookup_fails ? Promise.reject(new Error('lookup')) : Promise.resolve(state.subscription)),
            subscribe(subscribe_options) {
                state.subscribed.push(subscribe_options);
                state.subscription = subscription('https://push.example/' + state.subscribed.length, subscribe_options.applicationServerKey);
                return Promise.resolve(state.subscription);
            },
        },
        unregister() {
            state.unregistered += 1;
            state.registration = null;
            return Promise.resolve(true);
        },
    });
    state.subscription_at = (endpoint, key = KEY_BYTES) => subscription(endpoint, key);
    state.registration_at = registration;
    if (options.root_worker) {
        const root_subscription = {
            endpoint: 'https://push.example/root',
            options: { applicationServerKey: Uint8Array.from(KEY_BYTES).buffer },
            toJSON: () => ({ endpoint: 'https://push.example/root', keys: { p256dh: 'p256dh', auth: 'auth' } }),
            unsubscribe() { state.root_unsubscribed += 1; return Promise.resolve(true); },
        };
        state.root = {
            scope: ORIGIN + '/',
            active: { scriptURL: ORIGIN + '/another_worker.js' },
            pushManager: {
                getSubscription: () => Promise.resolve(root_subscription),
                subscribe: () => Promise.resolve(root_subscription),
            },
            unregister() { state.root_unregistered += 1; return Promise.resolve(true); },
        };
    }

    const has_push = !options.tab_on_iphone;
    const w = {
        navigator: {
            userAgent: options.user_agent || (options.tab_on_iphone || options.standalone ? SAFARI_IPHONE : CHROME_MAC),
            maxTouchPoints: options.touch_points || 0,
            serviceWorker: has_push ? {
                getRegistration: () => (state.lookup_fails ? Promise.reject(new Error('lookup')) : Promise.resolve(state.registration || state.root || undefined)),
                register(url, register_options) {
                    if (state.register_fails == 'throw') throw new Error('register');
                    if (state.register_fails == 'nothing') return Promise.resolve(undefined);
                    if (state.register_fails) return Promise.reject(new Error('register'));
                    state.registered.push({ url, scope: register_options.scope });
                    if (!state.registration) state.registration = registration(null);
                    const registered = state.registration;
                    // web_push.test.js: a browser asked for the address its newest worker already has answers the
                    // registration and installs nothing.
                    const newest = registered.installing || registered.waiting || registered.active;
                    if (newest && newest.state != 'redundant' && newest.scriptURL == new URL(url, ORIGIN + '/').href) {
                        return Promise.resolve(registered);
                    }
                    const replacement = worker(url, 'installing');
                    const install = state.install;
                    if (install == 'fail_at_once') {
                        replacement.state = 'redundant';
                        return Promise.resolve(registered);
                    }
                    registered.installing = replacement;
                    // web_push.test.js: activation comes a few turns after the installation, as it does in a browser
                    // that first lets the worker of before finish what it is doing. Each step makes the worker it
                    // replaces redundant before the slots change, in the browser's order.
                    const later = (turns, step) => (turns ? setImmediate(() => later(turns - 1, step)) : step());
                    const installed = () => {
                        if (registered.installing !== replacement) return;
                        if (install == 'fail') {
                            registered.installing = null;
                            return replacement.become('redundant');
                        }
                        const waited = registered.waiting;
                        if (waited) waited.become('redundant');
                        registered.waiting = replacement;
                        registered.installing = null;
                        replacement.become('installed');
                        later(4, () => state.promote(replacement));
                    };
                    if (install == 'hold') state.resume = () => later(1, installed);
                    else later(1, installed);
                    return Promise.resolve(registered);
                },
                addEventListener() {},
                startMessages() {},
            } : undefined,
        },
        Notification: has_push ? {
            get permission() { return state.permission; },
            requestPermission() {
                state.asked += 1;
                if (state.permission == 'default') state.permission = state.answer;
                return Promise.resolve(state.permission);
            },
        } : undefined,
        PushManager: has_push ? function PushManager() {} : undefined,
        matchMedia: query => ({ matches: !!options.standalone && query.indexOf('standalone') >= 0 }),
        localStorage: {
            getItem: key => (state.storage.has(key) ? state.storage.get(key) : null),
            setItem: (key, value) => state.storage.set(key, String(value)),
            removeItem: key => state.storage.delete(key),
        },
        location: { href: ORIGIN + '/', origin: ORIGIN },
        URL,
        atob: text => Buffer.from(text, 'base64').toString('binary'),
        crypto: { randomUUID: () => 'device-' + (state.device_ids += 1) },
        // web_push.test.js: timers never run on their own; a test fires one (fire) or sees whether it is still pending.
        setTimeout: (fn, ms) => {
            const timer = { id: state.timers.length + 1, fn, ms, cleared: false, fired: false };
            state.timers.push(timer);
            return timer.id;
        },
        clearTimeout: id => {
            const timer = state.timers.find(each => each.id === id);
            if (timer) timer.cleared = true;
        },
        addEventListener() {},
    };
    state.pending = ms => state.timers.filter(timer => timer.ms == ms && !timer.cleared && !timer.fired);
    state.fire = timer => {
        timer.fired = true;
        timer.fn();
    };
    state.listeners_left = () => state.workers.reduce((count, made) => count + made.listeners.length, 0);
    // web_push.test.js: a worker of the registration becomes its active worker, in the browser's order: the active
    // worker it replaces turns redundant first, then the slots change, then it activates.
    state.promote = promoted => {
        const registered = state.registration;
        const replaced = registered.active;
        if (replaced && replaced !== promoted) replaced.become('redundant');
        if (registered.waiting === promoted) registered.waiting = null;
        if (registered.installing === promoted) registered.installing = null;
        registered.active = promoted;
        promoted.become('activating');
        promoted.become('activated');
    };
    // web_push.test.js: a worker put in a slot of the push registration as the test sets it up.
    state.worker_at = (url, worker_state) => worker(url, worker_state);
    return { w, state };
}

// web_push.test.js: a site from the feed list, a Backbone model's get and set.
function site(id, notification_types) {
    const feed = { id, attributes: { feed_title: 'Site ' + id, notification_types: notification_types.slice() } };
    feed.get = key => feed.attributes[key];
    feed.set = (key, value) => { feed.attributes[key] = value; };
    return feed;
}

// web_push.test.js: one page load in the browser b, signed in as options.user_id (23). options.available is whether
// the server offers Web Push; options.answers replaces the server's answer to a path ('hold' keeps it unanswered).
function page(b, options = {}) {
    const requests = [];
    const held = [];
    const shown = [];
    const opened = [];
    const answers = Object.assign({
        '/notifications/web_push': () => ({ answer: { code: 1, available: !!options.available, public_key: options.available ? KEY : undefined } }),
        '/notifications/device': data => ({ answer: { code: 1, device: { device_id: data.device_id, push_kind: data.push ? 'web' : 'none' } } }),
        '/notifications/device/forget': () => ({ answer: { code: 1 } }),
        '/notifications/classifiers/': () => ({ answer: { classifier_notifications: options.classifier_notifications || {} } }),
    }, options.answers || {});
    const feeds = options.feeds || [site(285, options.web_on === false ? [] : ['web'])];
    const chain = new Proxy(function () {}, {
        get: (target, key) => (key === 'length' ? 0 : chain),
        apply: () => chain,
    });
    const note = {
        value: '',
        hidden: true,
        text(value) { this.value = value; return this; },
        addClass() { this.hidden = true; return this; },
        toggleClass(name, on) { this.hidden = on; return this; },
    };
    const context = vm.createContext({
        window: b.w,
        console: { log() {} },
        NEWSBLUR: {
            Views: { ClassifierNotificationPopover: { CHANNEL_ICONS: {} } },
            Globals: { is_authenticated: true, user_id: options.user_id || 23 },
            assets: {
                feeds,
                get_feed: id => feeds.find(feed => String(feed.id) === String(id)),
                set_notifications_for_feed() {},
                make_request(url, data, callback, error_callback, request_options) {
                    const active = b.state.registration && b.state.registration.active;
                    requests.push({
                        url,
                        data: JSON.parse(JSON.stringify(data)),
                        method: (request_options && request_options.request_type) || 'POST',
                        active_worker: active ? active.scriptURL : null,
                    });
                    const answer = answers[url] ? answers[url](data) : { failure: { status: 404 } };
                    if (answer === 'hold') return held.push({ url, callback });
                    Promise.resolve().then(() => (answer.answer ? callback(answer.answer) : error_callback(answer.failure)));
                },
            },
            reader: { open_feed: (feed_id, open_options) => opened.push({ feed_id, open_options }), make_feed_title_in_stories() {} },
        },
        Backbone: {
            Router: { extend: methods => methods },
            View: { extend: (methods, statics) => Object.assign(function () {}, statics, { prototype: methods }) },
        },
        jQuery: Object.assign(() => chain, { favicon_image_url: () => '/icon.png' }),
        Push: { create: (title, push_options) => shown.push({ title, body: push_options.body }) },
        gettext: text => text,
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
    });
    context.$ = context.jQuery;
    ['media/js/vendor/underscore-1.4.3.js', 'media/js/vendor/underscore.string.js',
        'media/js/newsblur/reader/reader.js', 'media/js/newsblur/views/feed_notification_view.js',
        'media/js/newsblur/reader/reader_web_push.js'].forEach(file => vm.runInContext(repo_file(file), context));
    const NEWSBLUR = context.NEWSBLUR;
    const View = NEWSBLUR.Views.FeedNotificationView;
    // web_push.test.js: the site's notification control as drawn, its sentence under it the one element looked at.
    const control = feed => Object.assign(Object.create(View.prototype), {
        model: feed,
        options: {},
        $: selector => (selector == '.NB-feed-notification-web-note' ? note : chain),
    });
    const reader = Object.create(NEWSBLUR.Reader);
    const reports = () => requests.filter(request => request.url == '/notifications/device');
    const answer_held = () => held.splice(0).forEach(request => request.callback({ code: 1 }));
    return { NEWSBLUR, web_push: NEWSBLUR.web_push, requests, reports, held, answer_held, shown, opened, feeds, note, control, reader };
}

test('a page load reports the browser once, and the next load sends nothing until something changes or a day passes', async function () {
    const b = browser({ permission: 'default' });
    const first = page(b);
    await first.web_push.start();
    assert.deepEqual(first.reports().map(request => request.data), [{
        device_id: 'device-1', platform: 'web', permission: 'not_asked', push: '', name: 'Chrome on macOS',
    }]);

    const second = page(b);
    await second.web_push.start();
    assert.equal(second.reports().length, 0, 'nothing changed within a day');

    b.state.permission = 'denied';
    const third = page(b);
    await third.web_push.start();
    assert.deepEqual(third.reports().map(request => request.data.permission), ['denied']);

    const record = JSON.parse(b.state.storage.get('NB:notification_device_report'));
    b.state.storage.set('NB:notification_device_report', JSON.stringify(Object.assign(record, { date: record.date - DAY })));
    const fourth = page(b);
    await fourth.web_push.start();
    assert.equal(fourth.reports().length, 1, 'a day later the same report goes again');
});

test("an older server's 404 to the report is not asked again on the next page load", async function () {
    const b = browser({ permission: 'granted' });
    const first = page(b, { answers: { '/notifications/device': () => ({ failure: { status: 404 } }) } });
    await first.web_push.start();
    assert.equal(first.reports().length, 1);

    const second = page(b, { answers: { '/notifications/device': () => ({ failure: { status: 404 } }) } });
    await second.web_push.start();
    assert.equal(second.reports().length, 0);
});

test('a subscription the browser changed is reported on the next page load', async function () {
    const b = browser({ permission: 'granted' });
    b.state.registration = b.state.registration_at('/push_worker.js?user_id=23&plain=New%20stories%20on%20NewsBlur');
    b.state.subscription = b.state.subscription_at('https://push.example/first');
    const first = page(b, { available: true });
    await first.web_push.start();
    assert.match(first.reports()[0].data.push, /push\.example\/first/);

    b.state.subscription = b.state.subscription_at('https://push.example/renewed');
    const second = page(b, { available: true });
    await second.web_push.start();
    assert.equal(second.reports().length, 1);
    assert.match(second.reports()[0].data.push, /push\.example\/renewed/);
    assert.equal(b.state.subscribed.length, 0, 'the browser already held one, so none was made');
});

test('a page load never asks for permission or subscribes before the reader allows notifications', async function () {
    for (const permission of ['default', 'denied']) {
        const b = browser({ permission });
        const loaded = page(b, { available: true });
        await loaded.web_push.start();
        assert.equal(b.state.asked, 0, permission);
        assert.equal(b.state.subscribed.length, 0, permission);
        assert.equal(loaded.reports()[0].data.push, '', permission);
    }
});

test('turning on Web asks in the click, registers the worker for /push/, subscribes with the server key and reports it', async function () {
    const b = browser({ permission: 'default', answer: 'granted' });
    const loaded = page(b, { available: true, web_on: false });
    await loaded.web_push.start();
    const feed = loaded.feeds[0];
    const asked_before_click = b.state.asked;

    loaded.control(feed).toggle_web();
    assert.equal(b.state.asked, asked_before_click + 1, 'asked within the click, before any answer came back');
    await settle();

    assert.deepEqual(b.state.registered, [{ url: '/push_worker.js?user_id=23&plain=New%20stories%20on%20NewsBlur', scope: '/push/' }]);
    assert.equal(b.state.subscribed.length, 1);
    assert.equal(b.state.subscribed[0].userVisibleOnly, true);
    assert.deepEqual(Buffer.from(b.state.subscribed[0].applicationServerKey), KEY_BYTES);
    const last = loaded.reports().at(-1).data;
    assert.equal(last.permission, 'allowed');
    assert.deepEqual(JSON.parse(last.push).endpoint, 'https://push.example/1');
    assert.equal(loaded.note.hidden, true, 'nothing to say under the control');
});

test('a browser that blocks notifications keeps Web on, is not asked, and the control says why in one line', async function () {
    const b = browser({ permission: 'denied' });
    const loaded = page(b, { available: true, web_on: false });
    await loaded.web_push.start();
    const feed = loaded.feeds[0];

    loaded.control(feed).toggle_web();
    await settle();
    assert.deepEqual(feed.get('notification_types'), ['web']);
    assert.equal(b.state.asked, 0);
    assert.equal(b.state.subscribed.length, 0);
    assert.equal(loaded.note.hidden, false);
    assert.equal(loaded.note.value, "This browser is blocking notifications. Allow them for NewsBlur in the browser's settings to get them when NewsBlur is closed.");

    loaded.control(feed).toggle_web();
    await settle();
    assert.equal(loaded.note.hidden, true, 'turning Web off takes the line away');
});

test('Safari in a tab on an iPhone is told how to add NewsBlur to the Home Screen and tries nothing; the Home Screen app subscribes as any browser', async function () {
    const home_screen_line = 'To get notifications on this iPhone or iPad, add NewsBlur to your Home Screen: tap Share, then Add to Home Screen, and open NewsBlur from there.';

    const tab = browser({ tab_on_iphone: true });
    const in_tab = page(tab, { available: true, web_on: false });
    await in_tab.web_push.start();
    in_tab.control(in_tab.feeds[0]).toggle_web();
    await settle();
    assert.equal(in_tab.note.value, home_screen_line);
    assert.equal(in_tab.note.hidden, false);
    assert.deepEqual(in_tab.reports().map(request => request.data.permission), ['unknown']);
    assert.deepEqual(in_tab.requests.map(request => request.url).filter(url => url != '/notifications/feed/'),
        ['/notifications/web_push', '/notifications/device']);

    const app = browser({ standalone: true, permission: 'default', answer: 'granted' });
    const in_app = page(app, { available: true, web_on: false });
    await in_app.web_push.start();
    in_app.control(in_app.feeds[0]).toggle_web();
    await settle();
    assert.equal(in_app.note.value, '');
    assert.equal(app.state.asked, 1);
    assert.equal(app.state.subscribed.length, 1);
    assert.equal(JSON.parse(in_app.reports().at(-1).data.push).endpoint, 'https://push.example/1');
});

test('turning Web off on the last site ends the subscription and reports the browser without one, unless a classifier notification still uses Web', async function () {
    const b = browser({ permission: 'granted' });
    const loaded = page(b, { available: true });
    await loaded.web_push.start();
    assert.equal(b.state.subscribed.length, 1, 'a site on Web and notifications allowed: subscribed on load');

    const kept = page(b, { available: true, classifier_notifications: { 'title:x': { notification_types: ['web'] } } });
    await kept.web_push.start();
    kept.control(kept.feeds[0]).toggle_web();
    await settle();
    assert.equal(b.state.unsubscribed, 0, 'a classifier notification still goes to this browser');

    const ended = page(b, { available: true });
    await ended.web_push.start();
    ended.control(ended.feeds[0]).toggle_web();
    await settle();
    assert.equal(b.state.unsubscribed, 1);
    assert.equal(ended.reports().at(-1).data.push, '');
});

test('a tab stays silent for a story its service worker shows', async function () {
    const b = browser({ permission: 'granted' });
    const loaded = page(b, { available: true });
    await loaded.web_push.start();
    assert.equal(b.state.subscribed.length, 1);

    loaded.reader.push_notification('285:abc123', 'A story');
    loaded.reader.push_notification('285:abc124', '3 new stories');
    assert.deepEqual(loaded.shown, []);
});

test('a tab in a browser without a subscription the server took shows the story itself', async function () {
    const refused = browser({ permission: 'granted' });
    const loaded = page(refused, {
        available: true,
        answers: { '/notifications/device': () => ({ failure: { code: -1, reason: 'invalid_push' } }) },
    });
    await loaded.web_push.start();
    loaded.reader.push_notification('285:abc123', 'A story');
    assert.deepEqual(loaded.shown, [{ title: 'Site 285', body: 'A story' }]);

    const unoffered = browser({ permission: 'granted' });
    const older = page(unoffered, { available: false });
    await older.web_push.start();
    older.reader.push_notification('285:abc123', 'A story');
    assert.deepEqual(older.shown, [{ title: 'Site 285', body: 'A story' }]);
});

test('a different account signed in to the browser gives the worker its own id', async function () {
    const b = browser({ permission: 'granted' });
    await page(b, { available: true, user_id: 23 }).web_push.start();
    await page(b, { available: true, user_id: 23 }).web_push.start();
    await page(b, { available: true, user_id: 31 }).web_push.start();
    assert.deepEqual(b.state.registered.map(registered => registered.url), [
        '/push_worker.js?user_id=23&plain=New%20stories%20on%20NewsBlur',
        '/push_worker.js?user_id=31&plain=New%20stories%20on%20NewsBlur',
    ]);
});

test('signing out forgets the browser before the login is cleared, and names it in the sign out', async function () {
    const b = browser({ permission: 'granted' });
    const loaded = page(b, { available: true, answers: { '/notifications/device/forget': () => 'hold' } });
    await loaded.web_push.start();
    assert.equal(b.state.subscribed.length, 1);

    loaded.reader.logout();
    await settle();
    assert.deepEqual(loaded.requests.filter(request => request.url == '/notifications/device/forget').map(request => request.data),
        [{ device_id: 'device-1' }]);
    assert.equal(b.w.location.href, ORIGIN + '/', 'still signed in while the forget is out');
    assert.equal(b.state.unsubscribed, 1);
    assert.equal(b.state.unregistered, 1);

    loaded.answer_held();
    await settle();
    assert.equal(b.w.location.href, '/reader/logout?device_id=device-1');
    assert.equal(b.state.storage.has('NB:notification_device_report'), false, 'the next sign in reports anew');
});

test('a click from the worker opens its site at its story in this tab, and a summary opens the site', function () {
    const loaded = page(browser({ permission: 'granted' }));
    loaded.web_push.heard_worker({ data: { type: 'nb_push_open', feed_id: 285, story_hash: '285:abc123' } });
    loaded.web_push.heard_worker({ data: { type: 'nb_push_open', feed_id: 285, story_hash: null } });
    assert.deepEqual(JSON.parse(JSON.stringify(loaded.opened)), [
        { feed_id: 285, open_options: { story_id: '285:abc123' } },
        { feed_id: 285, open_options: {} },
    ]);
});

// web_push.test.js: a browser whose subscription the server took a day ago, so the next page load reports again.
async function subscribed_a_day_ago() {
    const b = browser({ permission: 'granted' });
    await page(b, { available: true }).web_push.start();
    assert.equal(b.state.subscribed.length, 1);
    const record = JSON.parse(b.state.storage.get('NB:notification_device_report'));
    assert.equal(record.push_kind, 'web');
    b.state.storage.set('NB:notification_device_report', JSON.stringify(Object.assign(record, { date: record.date - DAY })));
    return { b, record: b.state.storage.get('NB:notification_device_report') };
}

const offered = () => ({ answer: { code: 1, available: true, public_key: KEY } });

test('a failed Web Push check reports nothing while the server holds a subscription, and the next sync asks again', async function () {
    const { b, record } = await subscribed_a_day_ago();
    let check_fails = true;
    const loaded = page(b, { answers: { '/notifications/web_push': () => (check_fails ? { failure: { status: 502 } } : offered()) } });
    await loaded.web_push.start();
    assert.equal(loaded.reports().length, 0, 'no report, so no empty push');
    assert.equal(b.state.storage.get('NB:notification_device_report'), record, 'nothing kept');
    assert.equal(loaded.web_push.worker_shows(), true, 'the server still holds the subscription, so the worker shows the story');

    check_fails = false;
    await loaded.web_push.sync();
    assert.equal(loaded.requests.filter(request => request.url == '/notifications/web_push').length, 2);
    assert.equal(JSON.parse(loaded.reports()[0].data.push).endpoint, 'https://push.example/1');

    const fresh = browser({ permission: 'granted' });
    const unsure = page(fresh, { answers: { '/notifications/web_push': () => ({ failure: { status: 0 } }) } });
    await unsure.web_push.start();
    unsure.reader.push_notification('285:abc123', 'A story');
    assert.deepEqual(unsure.shown, [{ title: 'Site 285', body: 'A story' }], 'a held report leaves the tab showing its own');
});

test('a subscription lookup that fails reports nothing and keeps nothing, and the next sync asks again', async function () {
    const { b, record } = await subscribed_a_day_ago();
    for (const failing of ['lookup_fails', 'subscription_lookup_fails']) {
        b.state[failing] = true;
        const loaded = page(b, { available: true });
        await loaded.web_push.start();
        assert.equal(loaded.reports().length, 0, failing);
        assert.equal(b.state.storage.get('NB:notification_device_report'), record, failing);
        assert.equal(b.state.subscribed.length, 1, failing + ': no second subscription made over one it could not read');
        b.state[failing] = false;
    }
    const loaded = page(b, { available: true });
    await loaded.web_push.start();
    assert.equal(JSON.parse(loaded.reports()[0].data.push).endpoint, 'https://push.example/1');
});

test('a browser that blocks notifications is reported without a push even when the Web Push check failed', async function () {
    const { b } = await subscribed_a_day_ago();
    b.state.permission = 'denied';
    const loaded = page(b, { answers: { '/notifications/web_push': () => ({ failure: { status: 502 } }) } });
    await loaded.web_push.start();
    assert.deepEqual(loaded.reports().map(request => [request.data.permission, request.data.push]), [['denied', '']]);
});

test('a server that says it offers no Web Push still gets a report with no push', async function () {
    const answers = [
        () => ({ answer: { code: 1, available: false } }),
        () => ({ failure: { code: -1, reason: 'not_offered' } }),
        () => ({ failure: { status: 404 } }),
    ];
    for (const answer of answers) {
        const { b } = await subscribed_a_day_ago();
        const loaded = page(b, { answers: { '/notifications/web_push': answer } });
        await loaded.web_push.start();
        assert.deepEqual(loaded.reports().map(request => request.data.push), ['']);
    }
});

test('a new browser with notifications allowed and only a classifier notification on Web is subscribed at page load', async function () {
    const b = browser({ permission: 'granted' });
    const loaded = page(b, { available: true, web_on: false, classifier_notifications: { 'title:x': { notification_types: ['web'] } } });
    await loaded.web_push.start();
    assert.equal(b.state.subscribed.length, 1);
    assert.deepEqual(b.state.registered.map(registered => registered.scope), ['/push/']);
    assert.equal(JSON.parse(loaded.reports()[0].data.push).endpoint, 'https://push.example/1');
});

test('not knowing whether a classifier notification uses Web makes no subscription, and the next page load asks again', async function () {
    const b = browser({ permission: 'granted' });
    const failing = { '/notifications/classifiers/': () => ({ failure: { status: 503 } }) };
    const first = page(b, { available: true, web_on: false, answers: failing });
    await first.web_push.start();
    assert.equal(b.state.subscribed.length, 0);
    assert.equal(first.reports()[0].data.push, '');

    const second = page(b, { available: true, web_on: false, answers: failing });
    await second.web_push.start();
    assert.equal(second.requests.filter(request => request.url == '/notifications/classifiers/').length, 1);
});

test('a reader with notifications allowed and nothing on Web asks about classifier notifications once a day, not on every page load', async function () {
    const b = browser({ permission: 'granted' });
    const asked = loaded => loaded.requests.filter(request => request.url == '/notifications/classifiers/').length;
    const first = page(b, { available: true, web_on: false });
    await first.web_push.start();
    assert.equal(asked(first), 1);

    const second = page(b, { available: true, web_on: false });
    await second.web_push.start();
    assert.equal(asked(second), 0);

    const checked = JSON.parse(b.state.storage.get('NB:notification_classifiers_checked'));
    b.state.storage.set('NB:notification_classifiers_checked', JSON.stringify(Object.assign(checked, { date: checked.date - DAY })));
    const third = page(b, { available: true, web_on: false });
    await third.web_push.start();
    assert.equal(asked(third), 1);
    assert.equal(b.state.subscribed.length, 0);
});

test('another service worker registered for / is never taken for the push worker, nor unsubscribed or unregistered at sign out', async function () {
    const b = browser({ permission: 'granted', root_worker: true });
    const quiet = page(b, { available: true, web_on: false });
    await quiet.web_push.start();
    assert.deepEqual(quiet.reports().map(request => request.data.push), [''], "the other worker's subscription is not reported");
    assert.deepEqual(b.state.registered, []);

    const on_web = page(b, { available: true });
    await on_web.web_push.start();
    assert.deepEqual(b.state.registered.map(registered => registered.scope), ['/push/']);
    assert.equal(JSON.parse(on_web.reports().at(-1).data.push).endpoint, 'https://push.example/1');

    b.state.registration = null;
    b.state.subscription = null;
    page(b, { available: true }).reader.logout();
    await settle();
    assert.equal(b.state.root_unsubscribed, 0);
    assert.equal(b.state.root_unregistered, 0);
});

// web_push.test.js: push workers as reader_web_push.js worker_url names them: the one the account before (user 31) left
// in this browser, and this account's (user 23) registered while the reader used another language.
const worker_before = '/push_worker.js?user_id=31&plain=New%20stories%20on%20NewsBlur';
const worker_other_language = '/push_worker.js?user_id=23&plain=Nouvelles%20histoires';
const worker_now = '/push_worker.js?user_id=23&plain=New%20stories%20on%20NewsBlur';

// web_push.test.js: a browser holding a subscription under the worker at address, with its last report the one the
// account before had the server take, under the browser's one device_id.
function browser_left_by(address) {
    const b = browser({ permission: 'granted' });
    b.state.storage.set('NB:notification_device_id', 'this-browser');
    b.state.registration = b.state.registration_at(address);
    b.state.subscription = b.state.subscription_at('https://push.example/held');
    b.state.storage.set('NB:notification_device_report', JSON.stringify({ user_id: 31, fingerprint: 'the account before', date: Date.now(), push_kind: 'web' }));
    return b;
}

test("another account's worker that cannot be registered for this account: its subscription ends, the browser is reported for this account with no push, and a later sync restores push", async function () {
    for (const address of [worker_before, '/push_worker.js']) {
        const b = browser_left_by(address);
        b.state.register_fails = 'reject';
        const loaded = page(b, { available: true });
        await loaded.web_push.start();
        assert.equal(b.state.unsubscribed, 1, address);
        assert.deepEqual(loaded.reports().map(request => [request.data.device_id, request.data.push]), [['this-browser', '']], address);
        const kept = JSON.parse(b.state.storage.get('NB:notification_device_report'));
        assert.deepEqual([kept.user_id, kept.push_kind], [23, 'none'], address);
        loaded.reader.push_notification('285:abc123', 'A story');
        assert.deepEqual(loaded.shown, [{ title: 'Site 285', body: 'A story' }], address);

        b.state.register_fails = false;
        await loaded.web_push.sync();
        assert.deepEqual(b.state.registered.map(registered => registered.url), [worker_now], address);
        assert.equal(b.state.subscribed.length, 1, address);
        assert.equal(JSON.parse(loaded.reports().at(-1).data.push).endpoint, 'https://push.example/1', address);
    }
});

test("another account's worker that can be registered for this account keeps its subscription, reported for this account", async function () {
    const b = browser_left_by(worker_before);
    const loaded = page(b, { available: true });
    await loaded.web_push.start();
    assert.equal(b.state.unsubscribed, 0);
    assert.equal(b.state.subscribed.length, 0);
    assert.deepEqual(b.state.registered.map(registered => registered.url), [worker_now]);
    assert.deepEqual(loaded.reports().map(request => [request.data.device_id, JSON.parse(request.data.push).endpoint]),
        [['this-browser', 'https://push.example/held']]);
});

test("a failed Web Push check while another account's worker runs, and cannot be registered for this account, still ends that account's push here", async function () {
    const b = browser_left_by(worker_before);
    b.state.register_fails = 'reject';
    const loaded = page(b, { answers: { '/notifications/web_push': () => ({ failure: { status: 502 } }) } });
    await loaded.web_push.start();
    assert.equal(b.state.unsubscribed, 1);
    assert.deepEqual(loaded.reports().map(request => [request.data.device_id, request.data.push]), [['this-browser', '']]);
});

test("this account's worker that cannot be registered again for a new language is not reported, so the server keeps its subscription, and the next sync reports it", async function () {
    const b = browser({ permission: 'granted' });
    b.state.registration = b.state.registration_at(worker_other_language);
    b.state.subscription = b.state.subscription_at('https://push.example/held');
    const before = JSON.stringify({ user_id: 23, fingerprint: 'reported a day ago', date: Date.now() - DAY, push_kind: 'web' });
    b.state.storage.set('NB:notification_device_report', before);
    b.state.register_fails = 'reject';
    const loaded = page(b, { available: true });
    await loaded.web_push.start();
    assert.equal(loaded.reports().length, 0);
    assert.equal(b.state.storage.get('NB:notification_device_report'), before, 'nothing kept');
    assert.equal(b.state.unsubscribed, 0);
    assert.equal(loaded.web_push.worker_shows(), true, "this account's worker still shows its stories");

    b.state.register_fails = false;
    await loaded.web_push.sync();
    assert.deepEqual(b.state.registered.map(registered => registered.url), [worker_now]);
    assert.equal(b.state.subscribed.length, 0, 'the subscription held is kept, not made again');
    assert.equal(JSON.parse(loaded.reports()[0].data.push).endpoint, 'https://push.example/held');
});

test('no subscription is made on a worker that cannot be registered again, and the browser is reported without one', async function () {
    for (const failing of ['reject', 'throw']) {
        const b = browser({ permission: 'granted' });
        b.state.registration = b.state.registration_at(worker_other_language);
        b.state.register_fails = failing;
        const loaded = page(b, { available: true });
        await loaded.web_push.start();
        assert.equal(b.state.subscribed.length, 0, failing);
        assert.deepEqual(loaded.reports().map(request => request.data.push), [''], failing);
    }
});

test("another account's worker stays active when this account's replacement fails to install, and with the Web Push check failing too, that account's subscription ends and the browser is reported with no push", async function () {
    const b = browser_left_by(worker_before);
    b.state.install = 'fail';
    const loaded = page(b, { answers: { '/notifications/web_push': () => ({ failure: { status: 502 } }) } });
    await loaded.web_push.start();
    assert.equal(b.state.registration.active.scriptURL, ORIGIN + worker_before, 'the worker of before is still the active one');
    assert.equal(b.state.unsubscribed, 1);
    assert.deepEqual(loaded.reports().map(request => [request.data.device_id, request.data.push]), [['this-browser', '']]);
});

test("another account's worker is taken over only once this account's replacement is the active worker, and the subscription is reported then", async function () {
    const b = browser_left_by(worker_before);
    const loaded = page(b, { available: true });
    await loaded.web_push.start();
    assert.deepEqual(loaded.reports().map(request => [request.active_worker, JSON.parse(request.data.push).endpoint]),
        [[ORIGIN + worker_now, 'https://push.example/held']]);
    assert.equal(b.state.unsubscribed, 0);
    assert.equal(b.state.subscribed.length, 0);
});

test("this account's language update whose replacement fails to install, its worker of before still active, holds the report back as before", async function () {
    const b = browser({ permission: 'granted' });
    b.state.registration = b.state.registration_at(worker_other_language);
    b.state.subscription = b.state.subscription_at('https://push.example/held');
    const before = JSON.stringify({ user_id: 23, fingerprint: 'reported a day ago', date: Date.now() - DAY, push_kind: 'web' });
    b.state.storage.set('NB:notification_device_report', before);
    b.state.install = 'fail';
    const loaded = page(b, { available: true });
    await loaded.web_push.start();
    assert.equal(b.state.registration.active.scriptURL, ORIGIN + worker_other_language);
    assert.equal(loaded.reports().length, 0);
    assert.equal(b.state.storage.get('NB:notification_device_report'), before, 'nothing kept');
    assert.equal(b.state.unsubscribed, 0);
});

test('a replacement that never leaves installing is given up after WORKER_WAIT, as a failed take over, and the next sync still runs', async function () {
    const b = browser_left_by(worker_before);
    b.state.install = 'hold';
    const loaded = page(b, { available: true });
    loaded.web_push.start();
    await settle();
    assert.equal(loaded.reports().length, 0, 'still waiting for the replacement');
    const waits = b.state.timers.filter(timer => timer.ms == loaded.NEWSBLUR.WebPush.WORKER_WAIT);
    assert.equal(waits.length, 1);
    waits[0].fn();
    await settle();
    assert.equal(b.state.unsubscribed, 1);
    assert.deepEqual(loaded.reports().map(request => [request.data.device_id, request.data.push]), [['this-browser', '']]);

    // web_push.test.js: the next sync asks again; the browser answers with the installation still held, as its newest
    // worker has the address, and the wait follows it until it finishes.
    const next = loaded.web_push.sync();
    await settle();
    b.state.resume();
    await next;
    assert.equal(loaded.reports().at(-1).active_worker, ORIGIN + worker_now);
    assert.equal(JSON.parse(loaded.reports().at(-1).data.push).endpoint, 'https://push.example/1');
});

// web_push.test.js: a browser whose active push worker is this account's (user 23) and still activating, holding a
// subscription the server took a day ago, so the next report is due.
function browser_activating() {
    const b = browser({ permission: 'granted' });
    b.state.registration = b.state.registration_at(worker_now);
    b.state.registration.active.state = 'activating';
    b.state.subscription = b.state.subscription_at('https://push.example/held');
    b.state.storage.set('NB:notification_device_report', JSON.stringify({ user_id: 23, fingerprint: 'reported a day ago', date: Date.now() - DAY, push_kind: 'web' }));
    return b;
}

test("a sync that finds this account's worker active but still activating reports nothing until it has activated, then reports, without registering it again", async function () {
    const b = browser_activating();
    const loaded = page(b, { available: true });
    const started = loaded.web_push.start();
    await settle();
    assert.equal(loaded.reports().length, 0, 'nothing while it activates');
    b.state.registration.active.become('activated');
    await started;
    assert.deepEqual(loaded.reports().map(request => JSON.parse(request.data.push).endpoint), ['https://push.example/held']);
    assert.deepEqual(b.state.registered, [], 'the browser was not asked to register it again');
});

test("a sync whose worker never finishes activating gives it up after WORKER_WAIT and holds the report back", async function () {
    const b = browser_activating();
    const loaded = page(b, { available: true });
    const started = loaded.web_push.start();
    await settle();
    const waits = b.state.pending(loaded.NEWSBLUR.WebPush.WORKER_WAIT);
    assert.equal(waits.length, 1);
    b.state.fire(waits[0]);
    await started;
    assert.equal(loaded.reports().length, 0);
    assert.equal(b.state.unsubscribed, 0);
});

test("a wait answers when this account's activating worker activates, while an update at the same address stays installing", async function () {
    const b = browser_activating();
    b.state.registration.installing = b.state.worker_at(worker_now, 'installing');
    const loaded = page(b, { available: true });
    const started = loaded.web_push.start();
    await settle();
    assert.equal(loaded.reports().length, 0, 'nothing while it activates');
    b.state.registration.active.become('activated');
    await settle();
    assert.deepEqual(loaded.reports().map(request => JSON.parse(request.data.push).endpoint), ['https://push.example/held']);
    assert.deepEqual(b.state.pending(loaded.NEWSBLUR.WebPush.WORKER_WAIT), [], 'answered on the change, not at the bound');
    assert.equal(b.state.listeners_left(), 0);
    await started;
});

test("a wait answers when this account's activating worker activates, while another address installs", async function () {
    const b = browser_activating();
    b.state.registration.installing = b.state.worker_at(worker_before, 'installing');
    const loaded = page(b, { available: true });
    const started = loaded.web_push.start();
    await settle();
    b.state.registration.active.become('activated');
    await started;
    assert.deepEqual(loaded.reports().map(request => JSON.parse(request.data.push).endpoint), ['https://push.example/held']);
});

test("a wait that starts with this account's worker waiting, installed, takes over once it activates", async function () {
    const b = browser_left_by(worker_before);
    b.state.registration.waiting = b.state.worker_at(worker_now, 'installed');
    const loaded = page(b, { available: true });
    const started = loaded.web_push.start();
    await settle();
    assert.deepEqual(b.state.registered.map(registered => registered.url), [worker_now], 'asked once, and nothing new installed');
    assert.equal(loaded.reports().length, 0);
    b.state.promote(b.state.registration.waiting);
    await started;
    assert.equal(b.state.unsubscribed, 0);
    assert.deepEqual(loaded.reports().map(request => [request.active_worker, JSON.parse(request.data.push).endpoint]),
        [[ORIGIN + worker_now, 'https://push.example/held']]);
});

test("a wait with this account's worker waiting and an update at the same address installing goes on when the update fails, and takes over when the waiting one activates", async function () {
    const b = browser_left_by(worker_before);
    const waiting = b.state.worker_at(worker_now, 'installed');
    const update = b.state.worker_at(worker_now, 'installing');
    b.state.registration.waiting = waiting;
    b.state.registration.installing = update;
    const loaded = page(b, { available: true });
    const started = loaded.web_push.start();
    await settle();
    b.state.registration.installing = null;
    update.become('redundant');
    await settle();
    assert.equal(loaded.reports().length, 0, 'still waiting on the worker that waits');
    b.state.promote(waiting);
    await started;
    assert.equal(b.state.unsubscribed, 0);
    assert.deepEqual(loaded.reports().map(request => [request.active_worker, JSON.parse(request.data.push).endpoint]),
        [[ORIGIN + worker_now, 'https://push.example/held']]);
});

test('a wait with no worker at the address that can still be registered fails at once, without waiting for the bound', async function () {
    const setups = {
        'the installation failed before the page looked': () => {},
        'the only worker at the address is redundant': registration => {
            registration.waiting = { scriptURL: ORIGIN + worker_now, state: 'redundant', addEventListener() {}, removeEventListener() {} };
        },
        'the browser answers no registration': (registration, state) => { state.register_fails = 'nothing'; },
    };
    for (const [name, set_up] of Object.entries(setups)) {
        const b = browser_left_by(worker_before);
        b.state.install = 'fail_at_once';
        set_up(b.state.registration, b.state);
        const loaded = page(b, { available: true });
        loaded.web_push.start();
        await settle();
        assert.equal(b.state.unsubscribed, 1, name);
        assert.deepEqual(loaded.reports().map(request => request.data.push), [''], name);
        assert.deepEqual(b.state.pending(loaded.NEWSBLUR.WebPush.WORKER_WAIT), [], name);
    }
});

test('a wait that ends with the worker registered leaves no listener on it and no timer pending', async function () {
    const b = browser_left_by(worker_before);
    const loaded = page(b, { available: true });
    await loaded.web_push.start();
    assert.equal(b.state.registration.active.scriptURL, ORIGIN + worker_now);
    assert.equal(b.state.listeners_left(), 0);
    assert.deepEqual(b.state.pending(loaded.NEWSBLUR.WebPush.WORKER_WAIT), []);
});

test('a wait that ends with the worker turned redundant leaves no listener on it and no timer pending', async function () {
    const b = browser_left_by(worker_before);
    b.state.install = 'fail';
    const loaded = page(b, { available: true });
    await loaded.web_push.start();
    assert.equal(b.state.unsubscribed, 1, 'the take over failed');
    assert.equal(b.state.listeners_left(), 0);
    assert.deepEqual(b.state.pending(loaded.NEWSBLUR.WebPush.WORKER_WAIT), []);
});

test('a wait that runs out leaves no listener on the worker it waited for', async function () {
    const b = browser_left_by(worker_before);
    b.state.install = 'hold';
    const loaded = page(b, { available: true });
    const started = loaded.web_push.start();
    await settle();
    assert.equal(b.state.listeners_left(), 1, 'the wait is watching the replacement');
    b.state.fire(b.state.pending(loaded.NEWSBLUR.WebPush.WORKER_WAIT)[0]);
    await started;
    assert.equal(b.state.listeners_left(), 0);
    assert.deepEqual(b.state.pending(loaded.NEWSBLUR.WebPush.WORKER_WAIT), []);
});

test('signing out unregisters the push worker whatever reading its subscription does, and still forgets the browser and finishes', async function () {
    const breaks = {
        'no push manager': registration => { delete registration.pushManager; },
        'getSubscription throws': registration => { registration.pushManager.getSubscription = () => { throw new Error('read'); }; },
        'getSubscription rejects': registration => { registration.pushManager.getSubscription = () => Promise.reject(new Error('read')); },
        'unsubscribe rejects': (registration, state) => { state.subscription.unsubscribe = () => Promise.reject(new Error('end')); },
    };
    for (const [name, broken] of Object.entries(breaks)) {
        const b = browser({ permission: 'granted' });
        const loaded = page(b, { available: true });
        await loaded.web_push.start();
        assert.equal(b.state.subscribed.length, 1, name);
        broken(b.state.registration, b.state);
        loaded.reader.logout();
        await settle();
        assert.equal(b.state.unregistered, 1, name);
        assert.deepEqual(loaded.requests.filter(request => request.url == '/notifications/device/forget').map(request => request.data),
            [{ device_id: 'device-1' }], name);
        assert.equal(b.w.location.href, '/reader/logout?device_id=device-1', name);
    }
});

// web_push.test.js: the service worker, with the browser's events. A window is an open NewsBlur tab; one that is the
// reader answers the worker's question (reader_web_push.js heard_worker).
function service_worker(options = {}) {
    const listeners = {};
    const shown = [];
    const fetched = [];
    const opened_windows = [];
    const subscribed = [];
    const order = [];
    let release = null;
    const self = {
        location: { search: 'search' in options ? options.search : '?user_id=23&plain=Nouvelles%20histoires', origin: ORIGIN },
        addEventListener: (type, listener) => { listeners[type] = (listeners[type] || []).concat([listener]); },
        skipWaiting() {},
        registration: {
            showNotification(title, notification_options) {
                order.push('show');
                shown.push({ title, options: JSON.parse(JSON.stringify(notification_options)) });
                if (!options.hold_show) return Promise.resolve();
                return new Promise(resolve => { release = () => { order.push('shown'); resolve(); }; });
            },
            pushManager: { subscribe: subscribe_options => { subscribed.push(subscribe_options); return Promise.resolve({}); } },
        },
        clients: {
            matchAll: () => Promise.resolve(options.windows || []),
            openWindow: url => { opened_windows.push(url); return Promise.resolve(null); },
        },
    };
    function MessageChannel() {
        const port1 = { onmessage: null };
        this.port1 = port1;
        this.port2 = { postMessage: data => Promise.resolve().then(() => port1.onmessage && port1.onmessage({ data })) };
    }
    const context = vm.createContext({
        self,
        URLSearchParams,
        MessageChannel,
        setTimeout,
        fetch: (url, init) => { order.push('ack'); fetched.push({ url, init }); return Promise.resolve({ ok: true }); },
    });
    vm.runInContext(repo_file('media/js/newsblur/push_worker.js'), context);
    context.NB_PUSH_WORKER.READER_WAIT = 20;
    const dispatch = (type, event) => {
        const waits = [];
        event.waitUntil = promise => waits.push(promise);
        (listeners[type] || []).forEach(listener => listener(event));
        return Promise.all(waits);
    };
    const push = payload => dispatch('push', { data: payload === undefined ? null : { json: () => (typeof payload == 'string' ? JSON.parse(payload) : payload) } });
    return { listeners, shown, fetched, opened_windows, subscribed, order, dispatch, push, release: () => release() };
}

function news_window(options = {}) {
    const window_client = {
        focused: !!options.focused,
        visibilityState: options.focused ? 'visible' : 'hidden',
        messages: [],
        focus_count: 0,
        postMessage(data, ports) {
            this.messages.push(data);
            if (data.type == 'nb_push_ping' && options.reader) ports[0].postMessage({ reader: true });
        },
        focus() {
            this.focus_count += 1;
            return Promise.resolve(this);
        },
    };
    return window_client;
}

test('the worker shows a story as its site over its body, tagged with the story', async function () {
    const worker = service_worker();
    await worker.push({ type: 'story', story_hash: '285:abc123', story_feed_id: 285, user_id: 23, title: 'Site 285', body: 'A story\n※ Its text', icon: 'https://www.newsblur.com/rss_feeds/icon/285' });
    assert.deepEqual(worker.shown, [{
        title: 'Site 285',
        options: { body: 'A story\n※ Its text', icon: 'https://www.newsblur.com/rss_feeds/icon/285', tag: '285:abc123', data: { kind: 'story', feed_id: 285, story_hash: '285:abc123' } },
    }]);
});

test("the worker shows nothing of another account's story or summary, only its plain sentence", async function () {
    const worker = service_worker();
    await worker.push({ type: 'story', story_hash: '285:abc123', story_feed_id: 285, user_id: 99, title: 'Their site', body: 'Their story' });
    await worker.push({ type: 'summary', story_hash: '285:abc123', story_feed_id: 285, user_id: 99, count: 3, title: 'Their site', body: '3 new stories' });
    assert.deepEqual(worker.shown.map(shown => shown.title), ['Nouvelles histoires', 'Nouvelles histoires']);
    assert.deepEqual(worker.shown.map(shown => shown.options.body), [undefined, undefined]);
    assert.deepEqual(worker.shown.map(shown => shown.options.tag), [undefined, undefined]);
});

test('every push shows a notification, one with no data or one the worker does not know included', async function () {
    const worker = service_worker({ search: '' });
    await worker.push(undefined);
    await worker.push({ type: 'something_new' });
    await worker.dispatch('push', { data: { json: () => { throw new SyntaxError('not JSON'); } } });
    assert.deepEqual(worker.shown.map(shown => shown.title), ['New stories on NewsBlur', 'New stories on NewsBlur', 'New stories on NewsBlur']);
});

test('the worker acknowledges a test at its own origin, and only once it is shown', async function () {
    const worker = service_worker({ hold_show: true });
    const pushed = worker.push({ type: 'test', test_id: 't1', device_id: 'device-1', ack: 'signed', ack_url: 'https://elsewhere.example/notifications/test_ack', title: 'Test notification', body: 'If you can read this, notifications reach this device.' });
    await settle();
    assert.deepEqual(worker.fetched, [], 'nothing sent while the notification is not shown yet');
    worker.release();
    await pushed;
    assert.deepEqual(worker.order, ['show', 'shown', 'ack']);
    assert.equal(worker.shown[0].title, 'Test notification');
    assert.equal(worker.fetched[0].url, ORIGIN + '/notifications/test_ack');
    assert.equal(worker.fetched[0].init.method, 'POST');
    assert.equal(worker.fetched[0].init.body, 'test_id=t1&device_id=device-1&ack=signed&shown=true');
});

test('a click opens a story at its site and a summary at the site, in a new tab when no reader is open', async function () {
    const worker = service_worker({ windows: [news_window({ reader: false })] });
    await worker.dispatch('notificationclick', { notification: { data: { kind: 'story', feed_id: 285, story_hash: '285:abc123' }, close() {} } });
    await worker.dispatch('notificationclick', { notification: { data: { kind: 'summary', feed_id: 285 }, close() {} } });
    assert.deepEqual(worker.opened_windows, ['/site/285?story=285:abc123', '/site/285']);
});

test('a click with the reader open focuses it and tells it what to open, with no second tab', async function () {
    const faq = news_window({ focused: true });
    const reader = news_window({ reader: true });
    const worker = service_worker({ windows: [faq, reader] });
    await worker.dispatch('notificationclick', { notification: { data: { kind: 'story', feed_id: 285, story_hash: '285:abc123' }, close() {} } });
    assert.deepEqual(worker.opened_windows, []);
    assert.equal(reader.focus_count, 1);
    assert.equal(faq.focus_count, 0);
    assert.deepEqual(JSON.parse(JSON.stringify(reader.messages.at(-1))), { type: 'nb_push_open', feed_id: 285, story_hash: '285:abc123' });
});

test('the worker has no fetch handler, since it serves no page', function () {
    const worker = service_worker();
    assert.equal(worker.listeners.fetch, undefined);
    assert.ok(worker.listeners.push && worker.listeners.notificationclick && worker.listeners.pushsubscriptionchange);
});

test('a subscription the push service ended is made again with the same key and every open page is told to report it', async function () {
    const page_window = news_window({ reader: true });
    const worker = service_worker({ windows: [page_window] });
    const key = Uint8Array.from(KEY_BYTES).buffer;
    await worker.dispatch('pushsubscriptionchange', { oldSubscription: { options: { applicationServerKey: key } }, newSubscription: null });
    assert.equal(worker.subscribed.length, 1);
    assert.equal(worker.subscribed[0].userVisibleOnly, true);
    assert.equal(worker.subscribed[0].applicationServerKey, key);
    assert.deepEqual(JSON.parse(JSON.stringify(page_window.messages)), [{ type: 'nb_push_report' }]);
});
