const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

function repo_file(relative_path) {
    return fs.readFileSync(path.join(__dirname, '..', '..', relative_path), 'utf8');
}

test('notification channel controls share icons and a flat enabled underline', function () {
    const popover_js = repo_file('media/js/newsblur/views/classifier_notification_popover.js');
    const feed_js = repo_file('media/js/newsblur/views/feed_notification_view.js');
    const classifier_js = repo_file('media/js/newsblur/views/classifier_notification_view.js');
    const css = repo_file('media/css/reader/reader.css');

    assert.match(popover_js, /make_channel_content/);
    assert.match(popover_js, /NB-notification-channel-option/);
    assert.match(popover_js, /NB-notification-channel-icon/);
    assert.match(feed_js, /NB-notification-channel-option/);
    assert.match(feed_js, /NB-notification-channel-icon/);
    assert.match(classifier_js, /make_channel_content/);
    assert.match(classifier_js, /NB-notification-channel-option/);

    assert.match(css, /\.NB-notification-channel-option\s*\{[^}]*display:\s*inline-flex;[^}]*border:\s*0;/s);
    assert.match(css, /\.NB-notification-channel-icon svg\s*\{/);
    assert.match(
        css,
        /\.NB-notification-channel-option\.NB-active\s*\{[^}]*box-shadow:\s*inset 0 -2px 0 #4A90D9;/s
    );
});

test('all four channels keep their existing shared icon source', function () {
    const popover_js = repo_file('media/js/newsblur/views/classifier_notification_popover.js');

    for (const channel of ['email', 'web', 'ios', 'android']) {
        assert.match(popover_js, new RegExp("make_channel_content\\('" + channel + "'"));
        assert.match(popover_js, new RegExp(channel + ": '<svg"));
    }
});

test('four-channel controls leave enough room for the Android icon and label', function () {
    const css = repo_file('media/css/reader/reader.css');

    assert.match(
        css,
        /\.NB-feed-notification \.NB-feed-notification-types,\s*\.NB-classifier-notification \.NB-classifier-notification-types\s*\{[^}]*width:\s*248px;/s
    );
});

// notification_channel_controls.test.js: a site's notification view (views/feed_notification_view.js) and the page's
// own common/assetmodel.js, loaded in a vm, whose make_request is recorded instead of sent, so the request asserted
// is the one the page sends. The view's drawing is stood in for: this.$ answers its lookups with nothing.
const vm = require('node:vm');

function notification_page(options = {}) {
    const sent = [];
    const titles = [];
    const chain = new Proxy(function () {}, {
        get: (target, key) => (key === 'length' ? 0 : key === Symbol.toPrimitive ? () => 0 : chain),
        apply: () => chain,
    });
    const context = vm.createContext({
        NEWSBLUR: {
            Views: {}, Globals: { is_authenticated: true },
            reader: { make_feed_title_in_stories: () => titles.push(true) },
        },
        Backbone: {
            Router: { extend: proto => proto },
            View: { extend: (proto, statics) => Object.assign(function () {}, statics, { prototype: proto }) },
        },
        $: Object.assign(target => (target && target.frequency ? { attr: () => target.frequency } : chain), { toJSON: JSON.stringify }),
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        npgettext: (context, singular, plural, count) => (count == 1 ? singular : plural),
        pgettext: (context, text) => text,
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
    });
    vm.runInContext(repo_file('media/js/vendor/underscore-1.4.3.js'), context);
    vm.runInContext(repo_file('media/js/newsblur/common/assetmodel.js'), context);
    vm.runInContext(repo_file('media/js/newsblur/views/feed_notification_view.js'), context);
    const NEWSBLUR = context.NEWSBLUR;
    NEWSBLUR.assets = Object.assign(Object.create(NEWSBLUR.AssetModel), {
        make_request(url, data, callback, error_callback) { sent.push({ url, data, callback, error_callback }); },
        is_team_site: () => !!options.team_site,
    });
    const View = NEWSBLUR.Views.FeedNotificationView;
    // notification_channel_controls.test.js: a site as the feed list gives it, a Backbone model's get and set.
    const site = attributes => {
        const feed = { id: 42, attributes: Object.assign({}, attributes) };
        feed.get = key => feed.attributes[key];
        feed.set = (key, value) => { feed.attributes[key] = value; };
        return feed;
    };
    const view_of = feed => Object.assign(Object.create(View.prototype), { model: feed, options: {}, $: () => chain });
    return { View, site, view_of, sent, titles };
}

const plain = value => JSON.parse(JSON.stringify(value));

test('How often shows the frequency the feed list gave, Immediately for a setting without one, in five options', function () {
    const { View, site } = notification_page();
    assert.equal(View.frequency_of(site({ notification_types: ['email'], notification_frequency: 'hour_6' })), 'hour_6');
    assert.equal(View.frequency_of(site({ notification_types: ['email'] })), 'immediately');
    assert.equal(View.frequency_of(site({ notification_types: ['email'], notification_frequency: 'weekly' })), 'immediately');
    assert.deepEqual(plain(View.frequency_options().map(option => option.value)), ['immediately', 'hour_1', 'hour_6', 'hour_12', 'hour_24']);
    assert.equal(View.frequency_note('immediately'), '');
    assert.equal(View.frequency_note('hour_24'), 'The first new story arrives at once, then one summary a day.');
});

test('choosing How often sends it with the site\'s channels and filter as they are, in the same request', function () {
    const { site, view_of, sent } = notification_page();
    const feed = site({ notification_types: ['email', 'web'], notification_filter: 'focus', notification_frequency: 'immediately' });
    view_of(feed).choose_frequency({ currentTarget: { frequency: 'hour_12' } });
    assert.equal(sent.length, 1);
    assert.equal(sent[0].url, '/notifications/feed/');
    assert.deepEqual(plain(sent[0].data), {
        feed_id: 42, notification_types: ['email', 'web'], notification_filter: 'focus', notification_frequency: 'hour_12', own: 1,
    });
    // A channel change sends the frequency it holds, so the setting keeps it.
    view_of(feed).toggle_type('ios');
    assert.equal(sent[1].data.notification_frequency, 'hour_12');
});

test('How often is offered only while at least one channel is on', function () {
    const { View, site } = notification_page();
    assert.equal(View.offers_frequency(site({ notification_types: [] })), false);
    assert.equal(View.offers_frequency(site({})), false);
    assert.equal(View.offers_frequency(site({ notification_types: ['android'] })), true);
});

test('a refused or failed save puts How often back to what the server last held, and turning every channel off leaves Immediately', function () {
    const { site, view_of, sent } = notification_page();
    const feed = site({ notification_types: ['email'], notification_filter: 'unread', notification_frequency: 'hour_1' });
    view_of(feed).choose_frequency({ currentTarget: { frequency: 'hour_6' } });
    assert.equal(feed.get('notification_frequency'), 'hour_6');
    sent[0].error_callback({ code: -1, reason: 'invalid_frequency' });
    assert.equal(feed.get('notification_frequency'), 'hour_1');

    view_of(feed).choose_frequency({ currentTarget: { frequency: 'hour_24' } });
    sent[1].callback({ code: 1 });
    view_of(feed).choose_frequency({ currentTarget: { frequency: 'hour_12' } });
    sent[2].error_callback(null);
    assert.equal(feed.get('notification_frequency'), 'hour_24');

    // apps/notifications/views.py deletes a setting with no channel on, frequency included.
    view_of(feed).toggle_type('email');
    sent[3].callback({ code: 1 });
    assert.equal(feed.get('notification_frequency'), 'immediately');
});

test('a team site\'s How often follows its channels: offered where they are, and sent in their request', function () {
    const { View, site, view_of, sent } = notification_page({ team_site: true });
    const feed = site({ notification_types: ['web'], notification_filter: 'unread', notification_frequency: 'hour_1' });
    assert.equal(View.offers_frequency(feed), true);
    view_of(feed).choose_frequency({ currentTarget: { frequency: 'hour_6' } });
    assert.deepEqual(plain(sent[0].data), { feed_id: 42, notification_types: ['web'], notification_filter: 'unread', notification_frequency: 'hour_6', own: 1 });
    assert.equal(View.offers_frequency(site({ notification_types: [] })), false);
});
