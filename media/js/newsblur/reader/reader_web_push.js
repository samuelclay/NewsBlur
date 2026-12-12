// reader_web_push.js: this browser as a notification device (apps/notifications/views.py device and forget_device).
// It reports the browser once the feed list is drawn (feed_list_view.js), subscribes it to Web Push when the reader
// turns on a site's Web channel (feed_notification_view.js toggle_web) and the server offers it, keeps the service
// worker (push_worker.js, served at /push_worker.js) registered for the scope /push/, and forgets the browser on sign
// out (reader.js logout). Bundled with the reader (newsblur_web/assets.yml takes js/newsblur/reader/*.js).
//
// An older server answers 404 to every step 10 route, which means nothing to do: nothing is shown and nothing retried.

NEWSBLUR.WebPush = function (w) {
    this.window = w;
    this.started = false;
    this.availability = null;
    this.syncing = null;
};

_.extend(NEWSBLUR.WebPush, {

    WORKER_URL: '/push_worker.js',
    WORKER_SCOPE: '/push/',
    DEVICE_ID_KEY: 'NB:notification_device_id',
    REPORT_KEY: 'NB:notification_device_report',
    // reader_web_push.js: when this browser last heard that no classifier notification is on the Web channel.
    CLASSIFIERS_KEY: 'NB:notification_classifiers_checked',
    // reader_web_push.js: a report the server took is not sent again for a day while nothing in it changes, and an
    // answer that no classifier notification is on the Web channel is not asked again for a day.
    REPORT_EVERY: 24 * 60 * 60 * 1000,
    // reader_web_push.js: the longest a sign out waits on the forget before it clears the login.
    FORGET_WAIT: 3000,
    // reader_web_push.js: the longest register waits for the worker asked for to be the active one. Syncs run one
    // after another, so a wait with no end would hold every later report back for as long as the page is open.
    WORKER_WAIT: 10000,

    blocked_line: function () {
        return gettext("This browser is blocking notifications. Allow them for NewsBlur in the browser's settings to get them when NewsBlur is closed.");
    },

    home_screen_line: function () {
        return gettext("To get notifications on this iPhone or iPad, add NewsBlur to your Home Screen: tap Share, then Add to Home Screen, and open NewsBlur from there.");
    },

    // reader_web_push.js: the worker's one sentence of its own, handed to it in its address (worker_url).
    plain_line: function () {
        return gettext("New stories on NewsBlur");
    },

    // reader_web_push.js: Notification.permission in the server's words. A browser with no notifications at all, such
    // as Safari in a tab on an iPhone, cannot be asked.
    permission_word: function (w) {
        var permission = w.Notification && w.Notification.permission;
        if (permission == 'granted') return 'allowed';
        if (permission == 'denied') return 'denied';
        if (permission == 'default') return 'not_asked';
        return 'unknown';
    },

    // reader_web_push.js: an iPhone or iPad. Safari on an iPad asks for desktop sites as a Mac, and only its touch
    // screen tells.
    is_apple_touch: function (w) {
        var navigator = w.navigator || {};
        var agent = navigator.userAgent || '';
        return /iPhone|iPad|iPod/.test(agent) || (/Macintosh/.test(agent) && navigator.maxTouchPoints > 1);
    },

    is_home_screen_app: function (w) {
        var standalone = !!(w.matchMedia && w.matchMedia('(display-mode: standalone)').matches);
        return standalone || !!(w.navigator && w.navigator.standalone === true);
    },

    // reader_web_push.js: an iPhone or iPad gets Web Push only in NewsBlur added to its Home Screen.
    needs_home_screen: function (w) {
        return NEWSBLUR.WebPush.is_apple_touch(w) && !NEWSBLUR.WebPush.is_home_screen_app(w);
    },

    can_subscribe: function (w) {
        return !!(w.Notification && w.PushManager && w.navigator && w.navigator.serviceWorker) &&
            !NEWSBLUR.WebPush.needs_home_screen(w);
    },

    // reader_web_push.js: a short name for the browser, such as "Chrome on macOS".
    device_name: function (navigator) {
        var agent = navigator.userAgent || '';
        var browser = null;
        var system = null;
        if (/Edg(e|A|iOS)?\//.test(agent)) browser = "Edge";
        else if (/OPR\/|Opera/.test(agent)) browser = "Opera";
        else if (/SamsungBrowser\//.test(agent)) browser = "Samsung Internet";
        else if (/Firefox\/|FxiOS\//.test(agent)) browser = "Firefox";
        else if (/Chrome\/|CriOS\//.test(agent)) browser = "Chrome";
        else if (/Safari\//.test(agent)) browser = "Safari";

        if (/iPhone|iPod/.test(agent)) system = "iPhone";
        else if (/iPad/.test(agent) || (/Macintosh/.test(agent) && navigator.maxTouchPoints > 1)) system = "iPad";
        else if (/Android/.test(agent)) system = "Android";
        else if (/CrOS/.test(agent)) system = "ChromeOS";
        else if (/Windows/.test(agent)) system = "Windows";
        else if (/Macintosh|Mac OS X/.test(agent)) system = "macOS";
        else if (/Linux/.test(agent)) system = "Linux";

        browser = browser || gettext("Web browser");
        if (!system) return browser;
        return interpolate(gettext("%(browser)s on %(system)s"), { browser: browser, system: system }, true);
    },

    // reader_web_push.js: whether any site has its Web channel on, from the feed list.
    wants_push: function (feeds) {
        var models = (feeds && feeds.models) || feeds || [];
        return _.any(models, function (feed) {
            return _.contains(feed.get('notification_types'), 'web');
        });
    },

    fingerprint: function (user_id, fields) {
        return JSON.stringify([String(user_id), fields.device_id, fields.platform, fields.permission, fields.push, fields.name]);
    },

    // reader_web_push.js: a report goes when nothing was reported for this account, when anything in it changed, or
    // when the last went a day ago.
    should_report: function (last, user_id, fields, now) {
        if (!last || last.fingerprint != NEWSBLUR.WebPush.fingerprint(user_id, fields)) return true;
        return !(now - last.date < NEWSBLUR.WebPush.REPORT_EVERY);
    },

    // reader_web_push.js: the server's answer to GET /notifications/web_push, as one of three. 'available', with its
    // key. 'unavailable' when the server says so, refuses with a code, or is an older server that answers 404.
    // 'unknown' when the request failed, so nothing can be told from it.
    availability_of: function (result) {
        var answer = result.answer;
        if (answer) {
            if (answer.available && answer.public_key) return { state: 'available', public_key: answer.public_key };
            return { state: 'unavailable', public_key: null };
        }
        var failure = result.failure || {};
        if (failure.code < 0 || failure.status == 404) return { state: 'unavailable', public_key: null };
        return { state: 'unknown', public_key: null };
    },

    // reader_web_push.js: whether to ask again which classifier notifications are on the Web channel: never asked for
    // this account, or the last answer that none is came a day ago or more.
    should_check_classifiers: function (checked, user_id, now) {
        if (!checked || String(checked.user_id) !== String(user_id)) return true;
        return !(now - checked.date < NEWSBLUR.WebPush.REPORT_EVERY);
    },

    // reader_web_push.js: the service worker shows a story or summary in this browser when the server last took a
    // subscription from it for this account and the browser still allows notifications. Then an open tab shows none.
    worker_shows: function (last, user_id, permission) {
        return !!last && String(last.user_id) === String(user_id) && last.push_kind == 'web' && permission == 'allowed';
    },

    // reader_web_push.js: the account a push worker was registered for, read from its address (worker_url), or '' for
    // an address that names none. The active worker is read first, since it is the one that shows what arrives, also
    // while a replacement installs or waits; a registration with none active yet is read by the one that will be.
    worker_account: function (registration) {
        var worker = registration && (registration.active || registration.waiting || registration.installing);
        var match = worker && worker.scriptURL && /[?&]user_id=([^&#]*)/.exec(worker.scriptURL);
        if (!match) return '';
        try {
            return decodeURIComponent(match[1]);
        } catch (e) {
            return '';
        }
    },

    // reader_web_push.js: whether a registration's worker at the address wanted is registered: the active one, the
    // one that shows what arrives, and done activating.
    is_registered: function (registration, wanted) {
        var active = registration && registration.active;
        return !!active && active.scriptURL == wanted && active.state == 'activated';
    },

    // reader_web_push.js: the workers of a registration at the address wanted that can still be the registered one:
    // in any of its three slots, and not redundant.
    workers_at: function (registration, wanted) {
        return _.filter([registration.active, registration.waiting, registration.installing], function (worker) {
            return worker && worker.scriptURL == wanted && worker.state != 'redundant';
        });
    },

    worker_url: function (user_id, plain) {
        return NEWSBLUR.WebPush.WORKER_URL + '?user_id=' + encodeURIComponent(user_id) + '&plain=' + encodeURIComponent(plain);
    },

    // reader_web_push.js: the server's key, base64url without padding, as the bytes subscribe takes.
    key_bytes: function (key, w) {
        var base64 = String(key).replace(/-/g, '+').replace(/_/g, '/');
        while (base64.length % 4) base64 += '=';
        var raw = w.atob(base64);
        var bytes = new Uint8Array(raw.length);
        for (var i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
        return bytes;
    },

    // reader_web_push.js: whether a subscription was made with the server's key. One made with another key, before
    // the server changed its key, cannot be sent to. A browser that does not say which key keeps its subscription.
    same_key: function (subscription, key, w) {
        var held = subscription.options && subscription.options.applicationServerKey;
        if (!held) return true;
        var bytes = new Uint8Array(held);
        var wanted = NEWSBLUR.WebPush.key_bytes(key, w);
        if (bytes.length != wanted.length) return false;
        for (var i = 0; i < bytes.length; i++) {
            if (bytes[i] != wanted[i]) return false;
        }
        return true;
    },

    // reader_web_push.js: the browser's answer to the question. Older Safari answers only through the callback.
    ask_permission: function (w) {
        return new Promise(function (resolve) {
            var answered = function (permission) {
                resolve(permission || w.Notification.permission);
            };
            var asked = w.Notification.requestPermission(answered);
            if (asked && asked.then) asked.then(answered, function () { answered(); });
        });
    },

    make_device_id: function (w) {
        if (w.crypto && w.crypto.randomUUID) return w.crypto.randomUUID();
        var bytes = new Uint8Array(16);
        var hex = '';
        w.crypto.getRandomValues(bytes);
        for (var i = 0; i < bytes.length; i++) hex += (bytes[i] + 0x100).toString(16).slice(1);
        return hex;
    }
});

_.extend(NEWSBLUR.WebPush.prototype, {

    // reader_web_push.js: once per page, signed in, after the feed list is drawn (feed_list_view.js).
    start: function () {
        if (this.started || !NEWSBLUR.Globals.is_authenticated) return Promise.resolve();
        this.started = true;
        this.listen_to_worker();
        this.listen_to_permission();
        return this.sync();
    },

    storage: function () {
        try {
            return this.window.localStorage || null;
        } catch (e) {
            return null;
        }
    },

    // reader_web_push.js: one id for this browser profile, made the first time and kept. Without storage the browser
    // is not reported, since each page would be another device.
    device_id: function (make) {
        var storage = this.storage();
        if (!storage) return null;
        try {
            var device_id = storage.getItem(NEWSBLUR.WebPush.DEVICE_ID_KEY);
            if (!device_id && make) {
                device_id = NEWSBLUR.WebPush.make_device_id(this.window);
                storage.setItem(NEWSBLUR.WebPush.DEVICE_ID_KEY, device_id);
            }
            return device_id || null;
        } catch (e) {
            return null;
        }
    },

    stored: function (key) {
        var storage = this.storage();
        try {
            return storage && JSON.parse(storage.getItem(key) || 'null');
        } catch (e) {
            return null;
        }
    },

    store: function (key, record) {
        var storage = this.storage();
        try {
            if (!storage) return;
            if (record) storage.setItem(key, JSON.stringify(record));
            else storage.removeItem(key);
        } catch (e) {
            return;
        }
    },

    last_report: function () {
        return this.stored(NEWSBLUR.WebPush.REPORT_KEY);
    },

    keep_report: function (record) {
        this.store(NEWSBLUR.WebPush.REPORT_KEY, record);
    },

    // reader.js push_notification: whether the service worker shows this browser's stories, so the tab does not.
    worker_shows: function () {
        var WebPush = NEWSBLUR.WebPush;
        return WebPush.worker_shows(this.last_report(), NEWSBLUR.Globals.user_id, WebPush.permission_word(this.window));
    },

    // reader_web_push.js: one request through the page's own (assetmodel.js make_request), never retried, that always
    // settles: with the server's answer, or with what refused it (code -1) or failed it (the request, with its status).
    request: function (url, data, request_type) {
        return new Promise(function (resolve) {
            NEWSBLUR.assets.make_request(url, data, function (answer) {
                resolve({ answer: answer || {} });
            }, function (failure) {
                resolve({ failure: failure || {} });
            }, {
                request_type: request_type || 'POST',
                ajax_group: 'rapid',
                retry: false,
                on_abandon: function () { resolve({ failure: {} }); }
            });
        });
    },

    // reader_web_push.js: GET /notifications/web_push, once a page (availability_of). An answer that tells nothing is
    // not kept for the page, so the next sync asks again.
    check_available: function () {
        var self = this;
        if (!this.availability) {
            var asked = this.request('/notifications/web_push', {}, 'GET').then(function (result) {
                var availability = NEWSBLUR.WebPush.availability_of(result);
                if (availability.state == 'unknown' && self.availability === asked) self.availability = null;
                return availability;
            });
            this.availability = asked;
        }
        return this.availability;
    },

    // reader_web_push.js: reports run one after another, each reading what the last one kept.
    sync: function (options) {
        var run = _.bind(this.sync_now, this, options || {});
        this.syncing = (this.syncing || Promise.resolve()).then(run, run);
        return this.syncing;
    },

    // reader_web_push.js: what this browser is now, reported when it changed. The report says no push only when that
    // is known: the server offers no Web Push, notifications are not allowed, or the browser holds no subscription.
    // With notifications allowed, when either the server's offer or the browser's subscription could not be told
    // (check_available or read_subscription answers 'unknown'), nothing is reported or kept, since an empty push would
    // drop the subscription the server holds, and the next sync asks again.
    sync_now: function (options) {
        var self = this;
        var WebPush = NEWSBLUR.WebPush;
        var w = this.window;
        var user_id = NEWSBLUR.Globals.user_id;
        if (!NEWSBLUR.Globals.is_authenticated) return Promise.resolve();
        var device_id = this.device_id(true);
        if (!device_id) return Promise.resolve();
        var permission = WebPush.permission_word(w);

        return this.take_over_worker().then(function (taken) {
            if (taken) return taken;
            return self.check_available().then(function (available) {
                if (available.state == 'unknown') return { state: 'unknown' };
                return self.subscription_now(available, permission, options);
            });
        }).then(function (read) {
            if (read.state == 'unknown' && permission == 'allowed') return;
            var push = '';
            if (read.state == 'held' && permission == 'allowed') push = JSON.stringify(read.subscription.toJSON());
            var fields = {
                device_id: device_id,
                platform: 'web',
                permission: permission,
                push: push,
                name: WebPush.device_name(w.navigator || {})
            };
            if (!WebPush.should_report(self.last_report(), user_id, fields, Date.now())) return;
            return self.report(user_id, fields);
        });
    },

    // reader_web_push.js: a push worker another account left in this browser (its address names another account, or
    // none) is registered for the account signed in before anything else is read, whatever the server's Web Push
    // answer. When that works, the subscription under it is this account's to report. When it fails, the worker still
    // running is the other account's, so the subscription under it is ended, and the answer is 'none': this browser is
    // reported for the account signed in with no push, which gives the device to this account on the server and ends
    // the other account's push there too. The next sync registers the worker again and, once that works, makes a
    // subscription for this account. null when there is nothing to take over, or when the registration cannot be read,
    // since then whose worker it is cannot be told.
    take_over_worker: function () {
        var self = this;
        return this.registration().then(function (found) {
            if (found.state != 'found') return null;
            var registration = found.registration;
            if (NEWSBLUR.WebPush.worker_account(registration) === String(NEWSBLUR.Globals.user_id)) return null;
            return self.register(registration).then(function () {
                return null;
            }, function () {
                return self.end_subscription_of(registration, false).then(function () {
                    return { state: 'none' };
                });
            });
        });
    },

    // reader_web_push.js: the subscription the browser holds now (read_subscription), made first when it holds none
    // and one is wanted: notifications allowed, Web Push offered, and a reason to (wants_subscription).
    subscription_now: function (available, permission, options) {
        var self = this;
        return this.read_subscription(available).then(function (read) {
            if (read.state != 'none' || permission != 'allowed' || available.state != 'available') return read;
            if (!NEWSBLUR.WebPush.can_subscribe(self.window)) return read;
            return self.wants_subscription(options).then(function (wanted) {
                return wanted ? self.make_subscription(read.registration, available) : read;
            });
        });
    },

    // reader_web_push.js: whether a missing subscription is wanted: the reader's click (options.make), a site on the
    // Web channel, or a classifier notification on it. The page holds no classifier notifications when it loads, so
    // they are asked for (classifiers_on_web) only here, when a subscription would otherwise be missing, and while the
    // answer is that none is on Web, at most once a day for the browser. Not knowing makes nothing.
    wants_subscription: function (options) {
        var self = this;
        var WebPush = NEWSBLUR.WebPush;
        var user_id = NEWSBLUR.Globals.user_id;
        if (options.make || WebPush.wants_push(NEWSBLUR.assets.feeds)) return Promise.resolve(true);
        if (!WebPush.should_check_classifiers(this.stored(WebPush.CLASSIFIERS_KEY), user_id, Date.now())) {
            return Promise.resolve(false);
        }
        return this.classifiers_on_web().then(function (on_web) {
            if (on_web === false) self.store(WebPush.CLASSIFIERS_KEY, { user_id: user_id, date: Date.now() });
            return on_web === true;
        });
    },

    // reader_web_push.js: the push subscription for /push/, as one of three. 'held', with it. 'none' when the browser
    // holds none, or cannot hold one here (Web Push not offered, or no push manager). 'unknown' when reading it failed.
    // A subscription made with another key than the server's is ended and read as none. By now the worker is this
    // account's (take_over_worker), and the worker of a registration that holds one is registered again when the
    // reader's language changed; when that fails, the worker still running is this account's, so the subscription
    // reads as 'unknown' and is not reported, which keeps the one the server holds, and the next sync tries again.
    read_subscription: function (available) {
        var self = this;
        var WebPush = NEWSBLUR.WebPush;
        var w = this.window;
        if (available.state != 'available' || !WebPush.can_subscribe(w)) return Promise.resolve({ state: 'none' });

        return this.registration().then(function (found) {
            if (found.state != 'found') return found;
            var registration = found.registration;
            return registration.pushManager.getSubscription().then(function (subscription) {
                if (!subscription) return { state: 'none', registration: registration };
                if (!WebPush.same_key(subscription, available.public_key, w)) {
                    return subscription.unsubscribe().then(function () {
                        return { state: 'none', registration: registration };
                    });
                }
                var held = function () {
                    return { state: 'held', subscription: subscription, registration: registration };
                };
                return self.register(registration).then(held);
            });
        }).then(null, function () {
            return { state: 'unknown' };
        });
    },

    // reader_web_push.js: a new subscription with the server's key, from the push worker registered for this account.
    // One the browser could not make leaves it holding none. When the worker cannot be registered for this account,
    // nothing is subscribed, so no subscription is ever made on another account's worker.
    make_subscription: function (registration, available) {
        var WebPush = NEWSBLUR.WebPush;
        var w = this.window;
        return this.register(registration).then(function (registration) {
            return registration.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: WebPush.key_bytes(available.public_key, w)
            });
        }).then(function (subscription) {
            return { state: 'held', subscription: subscription, registration: null };
        }, function () {
            return { state: 'none' };
        });
    },

    // reader_web_push.js: the worker at /push_worker.js with this account and sentence, answered once it is
    // registered, which means one thing everywhere (is_registered): it is the registration's active worker, the one
    // that shows what arrives, and it has activated. During an update the worker of before stays active until this one
    // has installed and activated. When the worker at this address is already the active one, still activating, there
    // is nothing to register: the wait starts from the registration at hand rather than asking the browser again.
    // Otherwise the browser is asked to register it, and the wait follows the new worker (when_active).
    register: function (registration) {
        var WebPush = NEWSBLUR.WebPush;
        var w = this.window;
        var url = WebPush.worker_url(NEWSBLUR.Globals.user_id, WebPush.plain_line());
        var wanted = new w.URL(url, w.location.href).href;
        if (WebPush.is_registered(registration, wanted)) return Promise.resolve(registration);
        var active = registration && registration.active;
        if (active && active.scriptURL == wanted && active.state != 'redundant') {
            return this.when_active(function () { return registration; }, wanted);
        }
        return this.when_active(function () {
            return w.navigator.serviceWorker.register(url, { scope: WebPush.WORKER_SCOPE });
        }, wanted);
    },

    // reader_web_push.js: asks for the registration (ask: the browser's register, or the registration at hand), then
    // answers once its worker at the address wanted is registered (is_registered), whichever worker's change brings
    // that about. It listens to every worker of the registration at that address (workers_at: active, waiting and
    // installing) and looks again on any change of theirs, picking up any other worker at the address then in a slot.
    // Rejects when the browser throws or rejects, when none of them can still be registered (each slot empty, at
    // another address, or holding a worker turned redundant: its installation failed, another replaced it, or the
    // registration ended), and when WORKER_WAIT runs out. However the wait ends, it ends once: every listener it
    // attached is removed and the timer cleared, and a registration answered after the wait ran out is not watched.
    when_active: function (ask, wanted) {
        var w = this.window;
        var WebPush = NEWSBLUR.WebPush;
        return new Promise(function (resolve, reject) {
            var registration = null;
            var watched = [];
            var ended = false;
            var timer = null;
            var end = function (error) {
                if (ended) return;
                ended = true;
                if (timer !== null) w.clearTimeout(timer);
                _.each(watched, function (worker) {
                    worker.removeEventListener('statechange', check);
                });
                if (error) reject(error);
                else resolve(registration);
            };
            var fail = function (error) {
                end(error || new Error('reader_web_push.js: the push worker could not be registered'));
            };
            var check = function () {
                if (ended) return;
                try {
                    if (WebPush.is_registered(registration, wanted)) return end(null);
                    var candidates = WebPush.workers_at(registration, wanted);
                    if (!candidates.length) return fail(new Error('reader_web_push.js: no push worker at the address asked for can be registered'));
                    _.each(candidates, function (worker) {
                        if (_.contains(watched, worker)) return;
                        watched.push(worker);
                        worker.addEventListener('statechange', check);
                    });
                } catch (e) {
                    fail(e);
                }
            };
            timer = w.setTimeout(function () {
                fail(new Error('reader_web_push.js: the push worker did not become active in time'));
            }, WebPush.WORKER_WAIT);
            var asked;
            try {
                asked = ask();
            } catch (e) {
                return fail(e);
            }
            Promise.resolve(asked).then(function (registered) {
                registration = registered;
                check();
            }, fail);
        });
    },

    // reader_web_push.js: POST /notifications/device. What the server took is kept, with the subscription it holds
    // now. A refusal or an older server's 404 is kept as nothing pushed, so the next try is a day later; a request
    // that failed is not kept, so the next page load tries again.
    report: function (user_id, fields) {
        var self = this;
        var WebPush = NEWSBLUR.WebPush;
        return this.request('/notifications/device', fields).then(function (result) {
            var push_kind = null;
            if (result.answer) push_kind = (result.answer.device && result.answer.device.push_kind) || 'none';
            else if (result.failure.code < 0 || result.failure.status == 404) push_kind = 'none';
            if (!push_kind) return;
            self.keep_report({
                user_id: user_id,
                fingerprint: WebPush.fingerprint(user_id, fields),
                date: Date.now(),
                push_kind: push_kind
            });
        });
    },

    // feed_notification_view.js toggle_web: the reader turned a Web channel on, the click a browser needs before it
    // asks. The question is asked here, in the click, whether or not the server offers Web Push, since the open tab's
    // own notifications need it too. on_line gets the sentence the control shows under it, or ''.
    turn_on: function (on_line) {
        var self = this;
        var WebPush = NEWSBLUR.WebPush;
        var w = this.window;
        on_line = on_line || function () {};
        if (WebPush.needs_home_screen(w)) {
            on_line(WebPush.home_screen_line());
            return Promise.resolve();
        }
        if (!w.Notification) return Promise.resolve();

        var permission = w.Notification.permission;
        var asked = permission == 'default' ? WebPush.ask_permission(w) : Promise.resolve(permission);
        return asked.then(function (permission) {
            on_line(permission == 'denied' ? WebPush.blocked_line() : '');
            return self.sync({ make: true });
        });
    },

    // feed_notification_view.js toggle_web: the reader turned a site's Web channel off. With no site and no
    // classifier notification left on it, the browser's subscription ends and the browser is reported without one.
    turn_off: function () {
        var self = this;
        if (NEWSBLUR.WebPush.wants_push(NEWSBLUR.assets.feeds)) return Promise.resolve();
        return this.classifiers_on_web().then(function (on_web) {
            if (on_web !== false) return;
            return self.end_subscription().then(function () {
                return self.sync();
            });
        });
    },

    // reader_web_push.js: whether a classifier notification is on the Web channel (apps/notifications/views.py
    // get_classifier_notifications): true, false, or null when it could not be told. turn_off keeps the subscription
    // when not knowing, and wants_subscription makes none.
    classifiers_on_web: function () {
        return this.request('/notifications/classifiers/', {}, 'GET').then(function (result) {
            var notifications = result.answer && result.answer.classifier_notifications;
            if (!notifications) return null;
            return _.any(notifications, function (notification) {
                return _.contains(notification.notification_types, 'web');
            });
        });
    },

    // reader_web_push.js: the push worker's registration, as one of three: 'found', 'none', or 'unknown' when reading
    // it failed. getRegistration answers the registration whose scope is the longest match for /push/, which is
    // another worker's, registered for /, when the push worker has none. Only a registration for exactly /push/ is
    // taken, so nothing of another worker is read, unsubscribed, unregistered or replaced.
    registration: function () {
        var w = this.window;
        var container = w.navigator && w.navigator.serviceWorker;
        if (!container) return Promise.resolve({ state: 'none', registration: null });
        var scope = new w.URL(NEWSBLUR.WebPush.WORKER_SCOPE, w.location.href).href;
        var lookup;
        try {
            lookup = container.getRegistration(NEWSBLUR.WebPush.WORKER_SCOPE);
        } catch (e) {
            return Promise.resolve({ state: 'unknown', registration: null });
        }
        return Promise.resolve(lookup).then(function (registration) {
            if (registration && registration.scope == scope) return { state: 'found', registration: registration };
            return { state: 'none', registration: null };
        }, function () {
            return { state: 'unknown', registration: null };
        });
    },

    // reader_web_push.js: ends the push worker's subscription, and with unregister, the worker too.
    end_subscription: function (unregister) {
        var self = this;
        return this.registration().then(function (found) {
            if (found.state != 'found') return null;
            return self.end_subscription_of(found.registration, unregister);
        });
    },

    // reader_web_push.js: the subscription of a registration is read and ended in a step of its own, so whatever that
    // does (no push manager, a throw, a rejection) the worker is still unregistered when asked, and the answer settles.
    end_subscription_of: function (registration, unregister) {
        var ended = new Promise(function (resolve) {
            resolve(registration.pushManager.getSubscription());
        }).then(function (subscription) {
            return subscription && subscription.unsubscribe();
        }).then(null, function () {
            return null;
        });
        return ended.then(function () {
            return unregister && registration.unregister();
        }).then(null, function () {
            return null;
        });
    },

    // reader.js logout: before the login is cleared, the browser's subscription and worker are removed and the server
    // forgets the browser. done(device_id) runs once both are through, or after FORGET_WAIT at most.
    sign_out: function (done) {
        var device_id = this.device_id(false);
        var finished = false;
        var finish = function () {
            if (finished) return;
            finished = true;
            done(device_id);
        };
        this.keep_report(null);
        this.store(NEWSBLUR.WebPush.CLASSIFIERS_KEY, null);
        if (!device_id) return finish();
        this.window.setTimeout(finish, NEWSBLUR.WebPush.FORGET_WAIT);

        var removed = this.end_subscription(true);
        var forgotten = this.request('/notifications/device/forget', { device_id: device_id });
        Promise.all([removed, forgotten]).then(finish, finish);
    },

    // reader_web_push.js: what the worker says (push_worker.js): a click to open, a question whether this page is the
    // reader, or a new subscription to report.
    listen_to_worker: function () {
        var container = this.window.navigator && this.window.navigator.serviceWorker;
        if (!container || !container.addEventListener) return;
        container.addEventListener('message', _.bind(this.heard_worker, this));
        if (container.startMessages) container.startMessages();
    },

    heard_worker: function (event) {
        var data = (event && event.data) || {};
        if (data.type == 'nb_push_ping') {
            if (event.ports && event.ports[0]) event.ports[0].postMessage({ reader: true });
        } else if (data.type == 'nb_push_open') {
            this.open_from_worker(data);
        } else if (data.type == 'nb_push_report') {
            this.sync();
        }
    },

    // reader_web_push.js: a notification clicked with this tab open: its site, at its story when it names one.
    open_from_worker: function (data) {
        var feed_id = parseInt(data.feed_id, 10);
        if (!feed_id) return;
        var options = {};
        if (typeof data.story_hash == 'string' && /^\d+:\w+$/.test(data.story_hash)) options.story_id = data.story_hash;
        NEWSBLUR.reader.open_feed(feed_id, options);
    },

    // reader_web_push.js: a browser that tells when its permission changes is reported then.
    listen_to_permission: function () {
        var self = this;
        var permissions = this.window.navigator && this.window.navigator.permissions;
        if (!permissions || !permissions.query) return;
        try {
            permissions.query({ name: 'notifications' }).then(function (status) {
                status.onchange = function () { self.sync(); };
            }, function () {});
        } catch (e) {
            return;
        }
    }
});

NEWSBLUR.web_push = new NEWSBLUR.WebPush(window);
