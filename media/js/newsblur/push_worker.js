// push_worker.js: NewsBlur's service worker for Web Push. reader_web_push.js registers it for the scope /push/, where
// no page lives, and apps/notifications/views.py serves this file at /push_worker.js as it is: plain JavaScript with no
// import and no build step, kept out of the page's bundle (newsblur_web/assets.yml bundles js/newsblur's folders, not
// the files beside them). It shows each push the server sends (apps/notifications/web_push.py): a story, one summary
// of a site's held stories, or a test, which it acknowledges once it is shown. It has no fetch handler, since it
// serves no page.
//
// The page registers it as /push_worker.js?user_id=<id>&plain=<sentence>: the account signed in to this browser,
// whose stories alone it shows, and the one sentence of its own, in the reader's language.

var NB_PUSH_WORKER = {

    // push_worker.js: the sentence for a push that is not shown as itself, in English when the page gave none.
    PLAIN: "New stories on NewsBlur",
    ICON: "/media/img/logo_144.png",
    // push_worker.js: how long a click waits for an open NewsBlur tab to say it is the reader before opening one.
    READER_WAIT: 1000,

    // push_worker.js: the account and the sentence the page gave in the worker's address.
    account: function (search) {
        var params = new URLSearchParams(search || '');
        return { user_id: params.get('user_id') || '', plain: params.get('plain') || NB_PUSH_WORKER.PLAIN };
    },

    // push_worker.js: the push's JSON, or null for a push with none or with something else.
    read: function (data) {
        var payload = null;
        if (!data) return null;
        try {
            payload = data.json();
        } catch (e) {
            return null;
        }
        return payload && typeof payload == 'object' ? payload : null;
    },

    is_story_hash: function (story_hash) {
        return typeof story_hash == 'string' && /^\d+:\w+$/.test(story_hash);
    },

    text: function (value) {
        return typeof value == 'string' ? value : '';
    },

    // push_worker.js: what a push shows. A story or a summary shows only for the account the page gave; another
    // account's, and anything this worker does not know, shows the plain sentence and nothing of the story, since a
    // browser requires a notification for every push. A test also answers what to acknowledge once it is shown.
    notification_for: function (payload, account) {
        var worker = NB_PUSH_WORKER;
        var plain = { title: account.plain, options: { icon: worker.ICON, data: { kind: 'plain' } }, ack: null };
        if (!payload) return plain;

        var mine = account.user_id !== '' && String(payload.user_id) === String(account.user_id);
        var feed_id = parseInt(payload.story_feed_id, 10);
        if (payload.type == 'story' && mine && feed_id && worker.is_story_hash(payload.story_hash)) {
            return {
                title: worker.text(payload.title) || account.plain,
                options: {
                    body: worker.text(payload.body),
                    icon: worker.text(payload.icon) || worker.ICON,
                    tag: payload.story_hash,
                    data: { kind: 'story', feed_id: feed_id, story_hash: payload.story_hash }
                },
                ack: null
            };
        }
        if (payload.type == 'summary' && mine && feed_id) {
            return {
                title: worker.text(payload.title) || account.plain,
                options: { body: worker.text(payload.body), icon: worker.ICON, data: { kind: 'summary', feed_id: feed_id } },
                ack: null
            };
        }
        if (payload.type == 'test') {
            return {
                title: worker.text(payload.title) || account.plain,
                options: { body: worker.text(payload.body), icon: worker.ICON, data: { kind: 'test' } },
                ack: payload.test_id ? { test_id: payload.test_id, device_id: payload.device_id, ack: payload.ack } : null
            };
        }
        return plain;
    },

    // push_worker.js: the acknowledgement of a test, as apps/notifications/views.py test_ack takes it.
    ack_body: function (ack) {
        return ['test_id', 'device_id', 'ack'].map(function (name) {
            return name + '=' + encodeURIComponent(ack[name] == null ? '' : ack[name]);
        }).join('&') + '&shown=true';
    },

    // push_worker.js: where a click goes: a story's site at the story, a summary's site, or the reader.
    click_target: function (data) {
        data = data || {};
        var feed_id = parseInt(data.feed_id, 10);
        if (data.kind == 'story' && feed_id && NB_PUSH_WORKER.is_story_hash(data.story_hash)) {
            return { feed_id: feed_id, story_hash: data.story_hash, url: '/site/' + feed_id + '?story=' + data.story_hash };
        }
        if (data.kind == 'summary' && feed_id) {
            return { feed_id: feed_id, story_hash: null, url: '/site/' + feed_id };
        }
        return { feed_id: null, story_hash: null, url: '/' };
    },

    // push_worker.js: NewsBlur's open windows, the focused one first, then the visible ones, in the browser's order.
    order_windows: function (windows) {
        var rank = function (client) {
            if (client.focused) return 0;
            return client.visibilityState == 'visible' ? 1 : 2;
        };
        return windows.map(function (client, index) {
            return { client: client, rank: rank(client), index: index };
        }).sort(function (a, b) {
            return a.rank - b.rank || a.index - b.index;
        }).map(function (entry) {
            return entry.client;
        });
    },

    // push_worker.js: the first open window whose page answers that it is the reader (reader_web_push.js
    // heard_worker), or null after READER_WAIT. A NewsBlur page that is not the reader, such as the FAQ, never answers.
    find_reader: function (windows) {
        return new Promise(function (resolve) {
            var found = false;
            var finish = function (client) {
                if (found) return;
                found = true;
                resolve(client);
            };
            if (!windows.length) return finish(null);
            setTimeout(function () { finish(null); }, NB_PUSH_WORKER.READER_WAIT);
            windows.forEach(function (client) {
                var channel = new MessageChannel();
                channel.port1.onmessage = function (event) {
                    if (event.data && event.data.reader) finish(client);
                };
                client.postMessage({ type: 'nb_push_ping' }, [channel.port2]);
            });
        });
    },

    news_windows: function () {
        return self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    }
};

// push_worker.js: a new worker, registered for another account or language, takes over at once.
self.addEventListener('install', function () {
    self.skipWaiting();
});

self.addEventListener('push', function (event) {
    var account = NB_PUSH_WORKER.account(self.location.search);
    var shown = NB_PUSH_WORKER.notification_for(NB_PUSH_WORKER.read(event.data), account);
    event.waitUntil(self.registration.showNotification(shown.title, shown.options).then(function () {
        if (!shown.ack) return;
        return fetch(self.location.origin + '/notifications/test_ack', {
            method: 'POST',
            credentials: 'omit',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: NB_PUSH_WORKER.ack_body(shown.ack)
        }).catch(function () {});
    }));
});

// push_worker.js: a click focuses an open reader and tells it what to open, or opens the reader there.
self.addEventListener('notificationclick', function (event) {
    var target = NB_PUSH_WORKER.click_target(event.notification.data);
    event.notification.close();
    event.waitUntil(NB_PUSH_WORKER.news_windows().then(function (windows) {
        return NB_PUSH_WORKER.find_reader(NB_PUSH_WORKER.order_windows(windows));
    }).then(function (reader) {
        if (!reader) return self.clients.openWindow(target.url);
        var open = function () {
            reader.postMessage({ type: 'nb_push_open', feed_id: target.feed_id, story_hash: target.story_hash });
        };
        return reader.focus().then(open, open);
    }));
});

// push_worker.js: the push service ended the subscription. A new one is made with the same key, and an open page
// reports it; with no page open, the next page load does (reader_web_push.js sync).
self.addEventListener('pushsubscriptionchange', function (event) {
    var old = event.oldSubscription;
    var key = old && old.options && old.options.applicationServerKey;
    var renewed = Promise.resolve();
    if (!event.newSubscription && key) {
        renewed = self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    }
    event.waitUntil(renewed.catch(function () {}).then(NB_PUSH_WORKER.news_windows).then(function (windows) {
        windows.forEach(function (client) {
            client.postMessage({ type: 'nb_push_report' });
        });
    }));
});
