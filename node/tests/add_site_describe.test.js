const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const repo_root = path.resolve(__dirname, '..', '..');

// add_site_describe.test.js runs the real reader.js, add_site_view.js and describe_feeds_view.js with only
// the DOM and the network faked. It checks that text handed over by the add-feed popover (reader_add_feed.js)
// reaches the server whether or not the Add + Discover Sites view is already open, and that a Describe search
// the server refuses never costs the reader the search they are looking at.

// A jQuery stand-in: every method chains, val() remembers what was set per selector, and html() records what
// replaced each selector's contents.
function fake_dom() {
    const values = new Map();
    const htmls = [];
    function collection(selector) {
        const proxy = new Proxy(function () {}, {
            get: function (target, prop) {
                if (prop === 'length') return 1;
                if (prop === 'then' || prop === Symbol.toPrimitive) return undefined;
                if (prop === Symbol.iterator) return function* () {};
                if (prop === 'val') {
                    return function (value) {
                        if (arguments.length) {
                            values.set(selector, value);
                            return proxy;
                        }
                        return values.has(selector) ? values.get(selector) : '';
                    };
                }
                if (prop === 'html') {
                    return function (content) {
                        if (arguments.length) htmls.push(selector);
                        return proxy;
                    };
                }
                if (prop === 'hasClass' || prop === 'is') return function () { return false; };
                if (prop === 'data' || prop === 'attr' || prop === 'prop') return function () { return undefined; };
                if (prop === 'scrollTop' || prop === 'width' || prop === 'height' || prop === 'outerWidth' ||
                    prop === 'outerHeight' || prop === 'innerWidth' || prop === 'innerHeight') {
                    return function () { return 0; };
                }
                return function () { return proxy; };
            },
            apply: function () { return proxy; }
        });
        return proxy;
    }
    const $ = function (selector) {
        return collection(typeof selector === 'string' ? selector : 'node');
    };
    $.make = function () { return collection('made'); };
    $.trim = function (value) { return String(value).trim(); };
    $.extend = function () { return Object.assign.apply(Object, arguments); };
    return { $: $, collection: collection, values: values, htmls: htmls };
}

function popover_fixture(open_tab) {
    const dom = fake_dom();
    let timers = 0;
    const requests = [];
    const urls = [];
    // A test answers a URL with respond(url, fn); fn gets (params, callback, error_callback) the way
    // assetmodel.js make_request calls them, where any response with code < 0 goes to error_callback.
    const responders = {};
    const assets = {
        make_request: function (url, params, callback, error_callback) {
            requests.push({ url: url, params: params || {} });
            if (responders[url]) responders[url](params || {}, callback, error_callback);
        },
        preference: function () { return null; },
        view_setting: function () { return null; },
        feeds: { active: function () { return []; }, get: function () { return undefined; } }
    };
    // Backbone.View.extend returns a constructor so `new NEWSBLUR.Views.DescribeFeedsView(...)` works;
    // each view's $el and $() go to the fake DOM.
    const Backbone = {
        View: {
            extend: function (methods) {
                function View(options) {
                    this.options = options || {};
                    this.el = {};
                    this.$el = dom.collection('el');
                    this.$ = function (selector) { return dom.collection(selector); };
                    if (this.initialize) this.initialize(this.options);
                }
                View.prototype = methods;
                return View;
            }
        },
        Router: { extend: function (methods) { return methods; } },
        Events: {}
    };
    function Collection(models) {
        this.models = models || [];
        this.length = this.models.length;
    }
    Collection.prototype.reset = function (models) { this.models = models || []; this.length = this.models.length; };
    Collection.prototype.each = function (fn) { this.models.forEach(fn); };
    Collection.prototype.map = function (fn) { return this.models.map(fn); };
    Collection.prototype.on = function () {};
    Collection.prototype.off = function () {};
    // The trending list the empty Search tab shows is fetched from the server; it never answers here.
    Collection.prototype.fetch = function () {};
    const context = {
        NEWSBLUR: {
            Views: {},
            Collections: { TrendingFeeds: Collection },
            Models: {},
            Globals: { MEDIA_URL: '/media/', is_authenticated: true, is_premium: true, is_archive: true },
            log: function () {},
            assets: assets,
            router: { navigate: function (url) { urls.push(url); } },
            // A card's folder picker; the fake DOM stands in for the markup.
            utils: { make_folders: function () { return '<select></select>'; } }
        },
        Backbone: Backbone,
        $: dom.$,
        gettext: function (text) { return text; },
        ngettext: function (singular, plural, count) { return count === 1 ? singular : plural; },
        interpolate: function (text) { return text; },
        window: { addEventListener: function () {}, location: { pathname: '/add/' + open_tab } },
        document: {},
        setTimeout: function () { timers += 1; return timers; },
        clearTimeout: function () {},
        console: { log: function () {}, warn: function () {}, error: function () {} }
    };
    context.jQuery = context.$;
    vm.createContext(context);
    ['media/js/vendor/underscore-1.4.3.js', 'media/js/vendor/underscore.string.js',
        'media/js/newsblur/reader/reader.js', 'media/js/newsblur/common/router.js',
        'media/js/newsblur/views/add_site_view.js',
        'media/js/newsblur/views/describe_feeds_view.js'].forEach(function (filename) {
        vm.runInContext(fs.readFileSync(path.join(repo_root, filename), 'utf8'), context);
    });
    // _.defer would otherwise wait on a timer the sandbox never fires.
    context._.defer = function (fn) { fn(); };

    // The Add + Discover Sites view as the page renders it when opened on open_tab with no text.
    const add_site_view = new context.NEWSBLUR.Views.AddSiteView({ tab: open_tab, initial_tab: open_tab });

    const reader = Object.create(context.NEWSBLUR.Reader);
    reader.flags = { add_site_view: true };
    reader.add_site_view = add_site_view;
    context.NEWSBLUR.reader = reader;
    requests.length = 0;

    return {
        reader: reader,
        urls: urls,
        router: context.NEWSBLUR.Router,
        add_site_view: add_site_view,
        requests: requests,
        values: dom.values,
        htmls: dom.htmls,
        respond: function (url, fn) { responders[url] = fn; }
    };
}

function describe_starts(requests) {
    return requests.filter(function (request) { return request.url === '/discover/describe/start'; });
}

test('a shared Describe URL restores the exact prompt without starting a search, even after Back', function () {
    const h = popover_fixture('search');
    const prompt = 'C++ / café & city walks?';
    const search = {prompt: prompt, status: 'complete', results: []};
    h.respond('/discover/describe/start', (params, done) => done({code: 1, search: {...search, id: 'own-id'}}));
    h.reader.open_add_site({tab: 'describe', initial_query: prompt});
    const url = h.urls.at(-1);
    assert.equal(decodeURIComponent(url), '/add/describe/' + prompt);
    const fresh = popover_fixture('search');
    let reply;
    fresh.respond('/discover/describe/lookup', (params, done) => { reply = done; });
    fresh.router.describe(decodeURIComponent(url.split('/').pop()));
    assert.equal(fresh.values.get('.NB-describe-input'), prompt);
    assert.equal(describe_starts(fresh.requests).length, 0);
    reply({code: 1, search: search});
    assert.equal(fresh.add_site_view.describe_view.search.status, 'complete');
    fresh.router.describe('another description');
    fresh.router.describe();
    reply({code: 1, search: {...search, prompt: 'another description'}});
    assert.equal(fresh.add_site_view.describe_view.search, null);
    assert.equal(fresh.values.get('.NB-describe-input'), '');
    assert.equal(fresh.urls.at(-1), '/add/describe');
});

for (const open_tab of ['describe', 'search']) {
    test('a description from the popover starts a Describe search when Add Site is already open on ' +
        open_tab, function () {
        const h = popover_fixture(open_tab);

        h.reader.open_add_site({ tab: 'describe', initial_query: 'ham radio operation' });

        assert.equal(h.add_site_view.active_tab, 'describe');
        const starts = describe_starts(h.requests);
        assert.equal(starts.length, 1, 'expected one /discover/describe/start request');
        assert.equal(starts[0].params.prompt, 'ham radio operation');
        assert.equal(h.values.get('.NB-describe-input'), 'ham radio operation');
    });
}

test('a site name from the popover searches when Add Site is already open on Describe', function () {
    const h = popover_fixture('describe');

    h.reader.open_add_site({ tab: 'search', initial_query: 'daring fireball' });

    assert.equal(h.add_site_view.active_tab, 'search');
    const searches = h.requests.filter(function (request) { return request.url === '/discover/autocomplete'; });
    assert.equal(searches.length, 1, 'expected one /discover/autocomplete request');
    assert.equal(searches[0].params.query, 'daring fireball');
});

test('opening Describe again with no text starts no search', function () {
    const h = popover_fixture('describe');

    h.reader.open_add_site({ tab: 'describe' });

    assert.equal(describe_starts(h.requests).length, 0);
});

// A search the view is showing and still waiting on: the server lets one search run per reader at a time.
function show_running_search(h) {
    const describe_view = h.add_site_view.describe_view;
    describe_view.show_search({ id: 'running-1', status: 'running', prompt: 'ham radio operators', results: [] });
    describe_view.begin_streaming();
    h.requests.length = 0;
    return describe_view;
}

test('a description from the popover leaves a Describe search that is still running alone', function () {
    const h = popover_fixture('describe');
    const describe_view = show_running_search(h);

    h.reader.open_add_site({ tab: 'describe', initial_query: 'ham radio operation' });

    assert.equal(describe_starts(h.requests).length, 0, 'the server would refuse a second search');
    assert.equal(describe_view.search.id, 'running-1');
    assert.ok(describe_view.poll_timer, 'the running search keeps getting its updates');
});

test('submitting another description keeps updating the search that is still running', function () {
    const h = popover_fixture('describe');
    const describe_view = show_running_search(h);

    describe_view.start_search('bike touring trip reports');

    assert.equal(describe_starts(h.requests).length, 0);
    assert.ok(describe_view.poll_timer, 'the running search keeps getting its updates');
});

test('a refused search leaves the results on screen in place', function () {
    const h = popover_fixture('describe');
    const describe_view = h.add_site_view.describe_view;
    describe_view.show_search({ id: 'done-1', status: 'complete', prompt: 'ham radio operators', results: [] });
    const shown_url = h.urls.at(-1);
    h.respond('/discover/describe/start', function (params, callback, error_callback) {
        error_callback({ code: -1, message: 'You already have a search running. Wait for it to finish first.' });
    });
    h.htmls.length = 0;

    describe_view.start_search('bike touring trip reports');

    assert.equal(describe_starts(h.requests).length, 1);
    assert.equal(describe_view.search.id, 'done-1');
    assert.equal(h.urls.at(-1), shown_url);
    assert.ok(h.htmls.indexOf('.NB-describe-body') === -1, 'the shown results are not replaced by an error');
});

test('a search refused for the plan shows the allowance from the refusal', function () {
    const h = popover_fixture('describe');
    const describe_view = h.add_site_view.describe_view;
    const usage = { tier: 'premium', limit: 0, used: 0, remaining: 0 };
    h.respond('/discover/describe/start', function (params, callback, error_callback) {
        error_callback({ code: -1, upgrade: true, usage: usage, message: 'Describing the feeds you want is a Premium Archive feature.' });
    });

    describe_view.start_search('ham radio operators');

    assert.deepEqual(describe_view.usage, usage);
    // A plan without Describe is told which plan has it.
    assert.equal(describe_view.usage_label(), 'Premium Archive feature');
});

test('a plan that includes Describe is shown no count of searches', function () {
    const h = popover_fixture('describe');
    const describe_view = h.add_site_view.describe_view;
    // apps/describe/usage.py caps Premium Archive and Pro at ten a day; the number is only said when a search
    // is refused for reaching it.
    describe_view.usage = { tier: 'archive', limit: 10, used: 3, remaining: 7 };
    assert.equal(describe_view.usage_label(), '');
    describe_view.usage = { tier: 'pro', limit: 10, used: 10, remaining: 0 };
    assert.equal(describe_view.usage_label(), '');
});

// A result row as /discover/describe/status stores it, without stories so the card draws no story rows.
function result_row(feed_id, score) {
    return {
        feed_id: feed_id,
        feed: { id: feed_id, feed_title: 'Feed ' + feed_id, feed_address: 'https://feed' + feed_id + '.example.com/rss' },
        source: 'index',
        judged: true,
        score: score,
        reason: 'Matches',
        stories: []
    };
}

test('a finished search shows the results the socket missed', function () {
    const h = popover_fixture('describe');
    const describe_view = show_running_search(h);
    h.respond('/discover/describe/status', function (params, callback) {
        callback({ code: 1, search: { id: 'running-1', status: 'complete', phase: 'complete', prompt: 'ham radio operators', results: [result_row(42, 9)] } });
    });

    describe_view.handle_event({ type: 'complete', search_id: 'running-1', result_count: 1 });

    assert.deepEqual(Object.keys(describe_view.rows), ['42']);
    assert.equal(describe_view.search.status, 'complete');
});

test('a poll that finds the same ranked results leaves the cards in place', function () {
    const h = popover_fixture('describe');
    const describe_view = h.add_site_view.describe_view;
    // Ranked 42 then 7: not the order of their feed ids.
    const results = [result_row(42, 9), result_row(7, 8)];
    describe_view.show_search({ id: 'running-1', status: 'running', phase: 'judging', prompt: 'ham radio operators', results: results });
    h.htmls.length = 0;

    describe_view.apply_search_payload({ id: 'running-1', status: 'running', phase: 'judging', prompt: 'ham radio operators', results: results });

    assert.ok(h.htmls.indexOf('.NB-describe-body') === -1, 'unchanged results are not drawn again');
});

test('only the last search picked from history is shown when answers arrive out of order', function () {
    const h = popover_fixture('describe');
    const describe_view = h.add_site_view.describe_view;
    const answers = [];
    h.respond('/discover/describe/status', function (params, callback) {
        answers.push(function () {
            callback({ code: 1, search: { id: params.search_id, status: 'complete', phase: 'complete', prompt: 'Search ' + params.search_id, results: [] } });
        });
    });

    describe_view.open_search('first');
    describe_view.open_search('second');
    answers[1]();
    answers[0]();

    assert.equal(describe_view.search.id, 'second');
});

test('a search opened from history before New was clicked stays closed', function () {
    const h = popover_fixture('describe');
    const describe_view = h.add_site_view.describe_view;
    const answers = [];
    h.respond('/discover/describe/status', function (params, callback) {
        answers.push(function () {
            callback({ code: 1, search: { id: params.search_id, status: 'complete', phase: 'complete', prompt: 'Search ' + params.search_id, results: [] } });
        });
    });

    describe_view.open_search('first');
    describe_view.start_new_search();
    answers[0]();

    assert.equal(describe_view.search, null);
});

test('a search that starts after another was picked still counts against the allowance', function () {
    const h = popover_fixture('describe');
    const describe_view = h.add_site_view.describe_view;
    const usage = { tier: 'archive', limit: 10, used: 3, remaining: 7 };
    const answers = [];
    h.respond('/discover/describe/start', function (params, callback) {
        answers.push(function () {
            callback({ code: 1, usage: usage, search: { id: 'started-1', status: 'queued', prompt: params.prompt, results: [] } });
        });
    });

    describe_view.start_search('ham radio operators');
    describe_view.open_search('earlier-1');
    answers[0]();

    assert.deepEqual(describe_view.usage, usage);
});

test('every title reaches the Describe card as text, whether read off the web or stored by NewsBlur', function () {
    const h = popover_fixture('describe');
    const describe_view = h.add_site_view.describe_view;
    const drawn = [];
    const draw = h.add_site_view.render_feed_card;
    h.add_site_view.render_feed_card = function (feed, stories, options) {
        drawn.push({ feed: feed, stories: stories });
        return draw.call(this, feed, [], options);
    };
    const hostile = '<img src=x onerror=alert(1)//';
    // A site NewsBlur has no feed for, as apps/describe/models.py make_unsaved_row stores it.
    describe_view.make_card({
        feed_id: -1, unsaved: true, source: 'web', judged: true, score: 9, reason: 'Matches',
        feed: { feed_title: 'Ben & Jerry ' + hostile, tagline: 'Scoops ' + hostile, feed_address: 'https://found.example.com/feed/' },
        stories: [{ story_title: 'Scoop ' + hostile, story_date: '2026-11-20T09:00:00' }]
    });
    describe_view.make_card(result_row(42, 8));
    // A feed NewsBlur already had, found by the web hunt: its details and stories are as NewsBlur stores them,
    // which can hold character references and markup.
    describe_view.make_card(Object.assign(result_row(43, 8), {
        source: 'web',
        feed: {
            id: 43, feed_title: 'Research &amp; Development', tagline: 'Notes <b>from</b> the lab ' + hostile,
            feed_address: 'https://lab.example.com/rss'
        },
        stories: [
            { story_title: 'Labs &amp; Notes ' + hostile, story_date: '2026-11-20T09:00:00' },
            { story_title: 'Why x < 10 and y > 5', story_date: '2026-11-19T09:00:00' }
        ]
    }));
    // A site read off the web that someone has since subscribed to: hydrate_results sends the stored feed,
    // and the story snapshots are still the plain text the search read.
    describe_view.make_card({
        feed_id: -2, unsaved: true, source: 'web', judged: true, score: 7, reason: 'Matches',
        feed: { id: 44, feed_title: 'Saved &amp; Sound', feed_address: 'https://saved.example.com/feed/' },
        stories: [{ story_title: 'Fish & Chips', story_date: '2026-11-20T09:00:00' }]
    });

    // No markup survives, and the words do.
    for (const text of [drawn[0].feed.feed_title, drawn[0].feed.tagline, drawn[0].stories[0].story_title]) {
        assert.doesNotMatch(text, /[<>]/);
        assert.match(text, /&lt;img src=x onerror=alert\(1\)/);
    }
    assert.match(drawn[0].feed.feed_title, /^Ben &amp; Jerry /);
    assert.equal(drawn[1].feed.feed_title, 'Feed 42');
    // Stored text keeps the character references it holds, loses whole tags, and is escaped otherwise.
    assert.equal(drawn[2].feed.feed_title, 'Research &amp; Development');
    assert.match(drawn[2].feed.tagline, /^Notes from the lab &lt;img src=x onerror=alert\(1\)/);
    assert.match(drawn[2].stories[0].story_title, /^Labs &amp; Notes &lt;img src=x onerror=alert\(1\)/);
    for (const text of [drawn[2].feed.tagline, drawn[2].stories[0].story_title]) {
        assert.doesNotMatch(text, /[<>]/);
    }
    // A comparison is not a tag, so its words stay.
    assert.equal(drawn[2].stories[1].story_title, 'Why x &lt; 10 and y &gt; 5');
    assert.equal(drawn[3].feed.feed_title, 'Saved &amp; Sound');
    assert.equal(drawn[3].stories[0].story_title, 'Fish &amp; Chips');
});

test('a card story keeps the time the search stored, wherever the reader is', function () {
    // apps/describe/models.py story_snapshot stores story_date in UTC with no zone. Read as local time,
    // a story posted at 6:53pm Pacific showed on its card as "Tomorrow, 2:53am".
    const zone = process.env.TZ;
    process.env.TZ = 'America/Los_Angeles';
    try {
        const h = popover_fixture('describe');
        const stories = h.add_site_view.describe_view.card_stories({
            feed_id: 42,
            stories: [
                { story_title: 'Posted this evening', story_date: '2026-11-30T02:53:00' },
                { story_title: 'Already zoned', story_date: '2026-11-30T02:53:00+00:00' }
            ]
        });
        const stored = Date.UTC(2026, 10, 30, 2, 53, 0) / 1000;
        assert.equal(stories[0].story_timestamp, stored);
        assert.equal(stories[1].story_timestamp, stored);
    } finally {
        if (zone === undefined) delete process.env.TZ;
        else process.env.TZ = zone;
    }
});

// Mini tree-tracking DOM for testing X usage-billing inline errors, hints, and CTA buttons
// across assetmodel.js, reader_add_feed.js, add_site_view.js, and feed_badge_view.js.
function x_billing_dom() {
    function make_node(tag, attrs, children) {
        const node = {
            tag: tag || 'div',
            attrs: Object.assign({}, attrs || {}),
            classes: new Set(String((attrs && attrs.className) || '').split(/\s+/).filter(Boolean)),
            children: [],
            text_value: '',
            value_prop: (attrs && attrs.value) || '',
            data_map: {},
            autocomplete_opts: null,
            visible: true
        };
        if (attrs) {
            Object.keys(attrs).forEach(function (k) {
                if (k.indexOf('data-') === 0) {
                    const key = k.slice(5);
                    node.data_map[key] = attrs[k];
                    node.data_map[key.replace(/-([a-z])/g, function (_, c) { return c.toUpperCase(); })] = attrs[k];
                }
            });
        }
        function add_child(child) {
            if (child === null || child === undefined || child === false) return;
            if (Array.isArray(child)) {
                child.forEach(add_child);
            } else if (typeof child === 'string' || typeof child === 'number') {
                node.children.push({ text_node: true, text: String(child) });
            } else if (child && child._nodes) {
                child._nodes.forEach(function (n) { node.children.push(n); });
            } else if (child && child.text_node) {
                node.children.push(child);
            } else if (child && typeof child === 'object') {
                node.children.push(child);
            }
        }
        add_child(children);
        return node;
    }

    function matches(node, selector) {
        if (!node || node.text_node) return false;
        const parts = selector.trim().split(/\s+/);
        const last = parts[parts.length - 1];
        const class_matches = last.match(/\.[A-Za-z0-9_-]+/g) || [];
        const tag_match = last.match(/^[a-zA-Z0-9]+/);
        if (tag_match && node.tag.toLowerCase() !== tag_match[0].toLowerCase()) return false;
        for (const cls of class_matches) {
            if (!node.classes.has(cls.slice(1))) return false;
        }
        return class_matches.length > 0 || Boolean(tag_match);
    }

    function find_all(root, selector) {
        const out = [];
        function walk(n) {
            if (!n || n.text_node) return;
            if (matches(n, selector)) out.push(n);
            (n.children || []).forEach(walk);
        }
        (root.children || []).forEach(walk);
        return out;
    }

    function text_of(node) {
        if (!node) return '';
        if (node.text_node) return node.text;
        let out = node.text_value || '';
        (node.children || []).forEach(function (c) { out += text_of(c); });
        return out;
    }

    function wrap(nodes) {
        const arr = (nodes || []).filter(Boolean);
        const obj = {
            _nodes: arr,
            length: arr.length,
            find: function (sel) {
                const found = [];
                arr.forEach(function (n) { find_all(n, sel).forEach(function (m) { found.push(m); }); });
                return wrap(found);
            },
            closest: function (sel) {
                for (const n of arr) {
                    if (matches(n, sel)) return wrap([n]);
                    if (n.parent && matches(n.parent, sel)) return wrap([n.parent]);
                }
                return wrap([]);
            },
            addClass: function (cls) {
                cls.split(/\s+/).filter(Boolean).forEach(function (c) {
                    arr.forEach(function (n) { n.classes.add(c); });
                });
                return obj;
            },
            removeClass: function (cls) {
                cls.split(/\s+/).filter(Boolean).forEach(function (c) {
                    arr.forEach(function (n) { n.classes.delete(c); });
                });
                return obj;
            },
            hasClass: function (cls) {
                return arr.some(function (n) { return n.classes.has(cls); });
            },
            toggleClass: function (cls, show) {
                return show ? obj.addClass(cls) : obj.removeClass(cls);
            },
            empty: function () {
                arr.forEach(function (n) { n.children = []; n.text_value = ''; });
                return obj;
            },
            remove: function () {
                arr.forEach(function (n) {
                    if (n.parent && n.parent.children) {
                        n.parent.children = n.parent.children.filter(function (c) { return c !== n; });
                    }
                });
                return obj;
            },
            html: function (child) {
                if (!arguments.length) return arr.map(text_of).join('');
                obj.empty();
                return obj.append(child);
            },
            append: function (child) {
                arr.forEach(function (n) {
                    const list = (child && child._nodes) ? child._nodes : [child];
                    list.forEach(function (c) {
                        if (!c) return;
                        if (typeof c === 'string') {
                            n.children.push({ text_node: true, text: c });
                        } else {
                            c.parent = n;
                            n.children.push(c);
                        }
                    });
                });
                return obj;
            },
            text: function (val) {
                if (!arguments.length) return arr.map(text_of).join('');
                arr.forEach(function (n) { n.children = []; n.text_value = String(val); });
                return obj;
            },
            val: function (val) {
                if (!arguments.length) return arr.length ? arr[0].value_prop : '';
                arr.forEach(function (n) { n.value_prop = String(val); });
                return obj;
            },
            data: function (key, val) {
                if (arguments.length === 1) {
                    return arr.length ? arr[0].data_map[key] : undefined;
                }
                arr.forEach(function (n) { n.data_map[key] = val; });
                return obj;
            },
            attr: function (key, val) {
                if (arguments.length === 1) return arr.length ? arr[0].attrs[key] : undefined;
                arr.forEach(function (n) { n.attrs[key] = val; });
                return obj;
            },
            slideDown: function () { arr.forEach(function (n) { n.visible = true; }); return obj; },
            slideUp: function () { arr.forEach(function (n) { n.visible = false; }); return obj; },
            focus: function () { return obj; },
            is: function () { return false; },
            bind: function () { return obj; },
            autocomplete: function (opts) {
                if (typeof opts === 'object') {
                    arr.forEach(function (n) {
                        n.autocomplete_opts = opts;
                        n.data_map['ui-autocomplete'] = {};
                    });
                }
                return obj;
            },
            outerWidth: function () { return 400; }
        };
        return obj;
    }

    const $ = function (arg, scope) {
        if (arg && arg._nodes) return arg;
        if (arg && typeof arg === 'object') return wrap([arg]);
        if (typeof arg === 'string') {
            if (scope && scope._nodes) return scope.find(arg);
            return wrap([]);
        }
        return wrap([]);
    };
    $.make = function (tag, attrs, children) {
        if (Array.isArray(attrs) || typeof attrs === 'string' || (attrs && attrs._nodes)) {
            children = attrs;
            attrs = {};
        }
        return wrap([make_node(tag, attrs, children)]);
    };
    $.trim = function (v) { return String(v || '').trim(); };
    $.extend = function () { return Object.assign.apply(Object, arguments); };
    $.rescope = function (fn, this_arg) {
        return function (a, b, c, d, e, f) {
            return fn.call(this_arg, this, a, b, c, d, e, f);
        };
    };
    return { $, make_node, wrap, text_of };
}

function load_x_billing_sandbox(server_response) {
    const dom = x_billing_dom();
    const opened_modals = [];
    const opened_add_sites = [];
    const Backbone = {
        Model: { extend: function (m) { return function () {}; } },
        Collection: { extend: function (m) { return function () {}; } },
        Router: { extend: function (m) { return m; } },
        Events: {},
        View: {
            extend: function (methods) {
                function View(options) {
                    this.options = options || {};
                    this.el = dom.make_node('div', { className: methods.className || '' });
                    this.$el = dom.wrap([this.el]);
                    this.$ = function (sel) { return this.$el.find(sel); };
                    if (this.initialize) this.initialize(this.options);
                }
                View.prototype = Object.assign({
                    initialize: function () {},
                    render: function () { return this; },
                    close: function (cb) { this._closed = true; if (cb) cb(); }
                }, methods);
                View.extend = Backbone.View.extend;
                return View;
            }
        }
    };

    const context = {
        NEWSBLUR: {
            Views: {},
            Collections: {},
            Models: { Feed: function (d) { this.attrs = d || {}; this.get = function (k) { return this.attrs[k]; }; } },
            Globals: {
                MEDIA_URL: '/media/',
                is_authenticated: true,
                is_anonymous: false,
                is_premium: false,
                is_archive: false,
                is_pro: false,
                usage_credits: {
                    is_unlimited: false,
                    is_usage_billing: false,
                    credit_usd: 0.01,
                    prices: {
                        credit_usd: 0.01,
                        text_classifier_stories_per_credit: 50,
                        image_classifier_stories_per_credit: 10,
                        x_post_credits: 1.0,
                        x_media_post_credits: 2.0,
                        x_quoted_post_credits: 1.0
                    },
                    x_feeds: { enabled: true, can_use: false, pause_reason: 'billing_off', used: 0, posts: 0 }
                }
            },
            ReaderPopover: Backbone.View.extend({}),
            log: function () {},
            utils: {
                make_folders: function () { return dom.$.make('select', { className: 'NB-folders' }); },
                is_rtl: function () { return false; }
            },
            reader: {
                flags: {},
                open_add_site: function (opts) { opened_add_sites.push(Object.assign({}, opts)); },
                open_account_modal: function (opts) { opened_modals.push(Object.assign({}, opts)); },
                load_recommended_feed: function () {},
                handle_mouse_indicator_hover: function () {},
                check_hide_getting_started: function () {}
            }
        },
        Backbone: Backbone,
        $: dom.$,
        jQuery: dom.$,
        gettext: function (t) { return t; },
        ngettext: function (s, p, c) { return c === 1 ? s : p; },
        interpolate: function (fmt, obj) {
            return fmt.replace(/%\(([^)]+)\)s/g, function (_, k) { return obj && obj[k] !== undefined ? obj[k] : ''; });
        },
        Inflector: { commas: function (n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ','); } },
        document: { createTextNode: function (t) { return { text_node: true, text: String(t) }; } },
        window: { addEventListener: function () {}, location: { pathname: '/' } },
        setTimeout: function () { return 1; },
        clearTimeout: function () {},
        console: { log: function () {}, warn: function () {}, error: function () {} }
    };
    vm.createContext(context);

    // Load real underscore, reader_ai_credits, assetmodel (only save_add_url tested), reader_add_feed,
    // add_site_view, and feed_badge_view.
    [
        'media/js/vendor/underscore-1.4.3.js',
        'media/js/vendor/underscore.string.js',
        'media/js/newsblur/reader/reader_ai_credits.js',
        'media/js/newsblur/reader/reader_add_feed.js',
        'media/js/newsblur/views/add_site_view.js',
        'media/js/newsblur/views/feed_badge_view.js'
    ].forEach(function (filename) {
        vm.runInContext(fs.readFileSync(path.join(repo_root, filename), 'utf8'), context);
    });

    // Extract the real save_add_url method from assetmodel.js without booting the full AssetModel stack.
    const assetmodel_src = fs.readFileSync(path.join(repo_root, 'media/js/newsblur/common/assetmodel.js'), 'utf8');
    const match = assetmodel_src.match(/save_add_url:\s*function\s*\([\s\S]*?\n    \},/);
    assert.ok(match, 'save_add_url not found in assetmodel.js');
    const save_add_url_fn = vm.runInContext('({' + match[0] + '}).save_add_url', context);

    let current_response = server_response;
    const assets = {
        save_add_url: save_add_url_fn,
        make_request: function (url, params, callback, error_callback) {
            const resp = typeof current_response === 'function' ? current_response(url, params) : current_response;
            if (resp && resp._network_error) {
                error_callback(resp.xhr, params, 'error', 'Gateway Timeout');
            } else if (resp && resp.code < 0 && error_callback) {
                error_callback(resp, params);
            } else if (callback) {
                callback(resp, params);
            }
        },
        feeds: { active: function () { return []; } },
        get_feed: function () { return null; },
        load_feeds: function (cb) { if (cb) cb(); },
        preference: function () { return null; }
    };
    context.NEWSBLUR.assets = assets;

    return {
        context,
        dom,
        assets,
        opened_modals,
        opened_add_sites,
        set_response: function (r) { current_response = r; }
    };
}

test('save_add_url preserves X billing denial fields so the Add Site popover stays inline instead of redirecting to Web Feed', function () {
    const denial = {
        code: -1,
        message: 'Turn on usage billing in Account > Usage credits to follow X accounts (750 credits / $0.0075 per post).',
        x_billing_reason: 'billing_off',
        requires_usage_billing: true,
        x_post_credits: 750,
        x_post_usd: 0.0075,
        x_lookup_credits: 1500,
        x_lookup_usd: 0.015
    };
    const sb = load_x_billing_sandbox(denial);

    // 1. Direct save_add_url check: JSON error keeps structured fields, jqXHR error does not leak xhr fields.
    let direct_payload = null;
    sb.assets.save_add_url('https://x.com/newsblur', '', function (d) { direct_payload = d; });
    assert.equal(direct_payload.requires_usage_billing, true);
    assert.equal(direct_payload.x_billing_reason, 'billing_off');
    assert.equal(direct_payload.x_post_credits, 750);
    assert.equal(direct_payload.message, denial.message);

    sb.set_response({ _network_error: true, xhr: { readyState: 4, status: 504, statusText: 'Gateway Timeout' } });
    let xhr_payload = null;
    sb.assets.save_add_url('https://x.com/newsblur', '', function (d) { xhr_payload = d; });
    assert.equal(xhr_payload.readyState, undefined);
    assert.match(xhr_payload.message, /problem trying to add/i);

    // 2. End-to-end through ReaderAddFeed: stays open with inline error + Open Usage credits button.
    sb.set_response(denial);
    const popover = new sb.context.NEWSBLUR.ReaderAddFeed({ url: 'https://x.com/newsblur' });
    popover.save_add_url();

    assert.equal(sb.opened_add_sites.length, 0, 'X billing denial must not redirect to Web Feed tab');
    assert.notEqual(popover._closed, true, 'Add Site popover must stay open to show the billing button');
    const $err = popover.$('.NB-error-message');
    assert.match($err.text(), /Turn on usage billing/);
    const $cta = $err.find('.NB-add-open-usage-credits');
    assert.equal($cta.length, 1, 'Expected Open Usage credits button inside .NB-error-message');
    assert.equal($cta.text(), 'Open Usage credits');
});

test('Add Site handles a Basic challenge for a publisher other than Standard Ebooks', function () {
    const requests = [];
    const sb = load_x_billing_sandbox(function (url, params) {
        requests.push(params);
        return { code: -1, requires_feed_auth: true, feed_auth_allowed: true };
    });
    const popover = new sb.context.NEWSBLUR.ReaderAddFeed({ url: 'https://publisher.example.org/member.xml' });
    popover.save_add_url();
    popover.$('.NB-feed-auth-username').val('reader');
    popover.$('.NB-feed-auth-secret').val('password');
    popover.save_add_url();
    assert.equal(requests[1].feed_auth_type, 'basic');
    assert.equal(requests[1].feed_auth_username, 'reader');
    assert.equal(requests[1].feed_auth_secret, 'password');
});

test('a login challenge upgrades an address without a scheme to explicit HTTPS', function () {
    const sb = load_x_billing_sandbox({ code: -1, requires_feed_auth: true, feed_auth_allowed: true });
    const popover = new sb.context.NEWSBLUR.ReaderAddFeed({ url: 'publisher.example/feed' });
    popover.save_add_url();
    assert.equal(popover.$('.NB-add-url').val(), 'https://publisher.example/feed');
});

test('a Standard Ebooks email works with a blank password and stays scoped to one URL', function () {
    const requests = [];
    const sb = load_x_billing_sandbox(function (url, params) {
        requests.push(params);
        return { code: -1, requires_feed_auth: true, feed_auth_allowed: true };
    });
    const url = 'https://standardebooks.org/feeds/atom/collections/martian';
    const popover = new sb.context.NEWSBLUR.ReaderAddFeed({ url: url });
    popover.save_add_url();
    assert.equal(sb.opened_add_sites.length, 0);
    assert.notEqual(popover._closed, true);
    const $email = popover.$('.NB-feed-auth-username');
    $email.val('reader@example.org');
    popover.save_add_url();
    assert.equal(requests[1].url, url);
    assert.equal(requests[1].feed_auth_username, 'reader@example.org');
    assert.equal(requests[1].feed_auth_secret, '');

    const select = popover.$('.NB-add-url')._nodes[0].autocomplete_opts.select;
    select({}, { item: { value: 'https://other.example/feed' } });
    assert.equal($email.val(), '');
    popover.save_add_url();
    assert.equal(requests[2].feed_auth_username, undefined);
    assert.equal(requests[2].feed_auth_type, undefined);
    assert.equal(sb.opened_add_sites.length, 0);
});

test('a late challenge cannot collect credentials for a different URL', function () {
    const sb = load_x_billing_sandbox();
    const popover = new sb.context.NEWSBLUR.ReaderAddFeed({ url: 'https://standardebooks.org/feeds/atom/all' });
    let reject;
    sb.assets.make_request = function (url, params, callback, error_callback) { reject = error_callback; };
    popover.save_add_url();
    popover.$('.NB-add-url').val('https://other.example/feed');
    reject({ code: -1, requires_feed_auth: true, feed_auth_allowed: true });
    assert.equal(popover.$('.NB-feed-auth').hasClass('NB-hidden'), true);
    assert.equal(sb.opened_add_sites.length, 0);
});

test('Archive and Pro can supply header credentials without a challenge and never carry them across methods', function () {
    for (const tier of ['is_archive', 'is_pro']) {
        const requests = [];
        const sb = load_x_billing_sandbox(function (url, params) {
            requests.push(params);
            return { code: -1, requires_feed_auth: true, feed_auth_allowed: true };
        });
        sb.context.NEWSBLUR.Globals[tier] = true;
        const popover = new sb.context.NEWSBLUR.ReaderAddFeed({ url: 'https://example.org/members' });
        assert.equal(popover.$('.NB-feed-auth-toggle').hasClass('NB-hidden'), false);
        popover.toggle_feed_auth();
        popover.$('.NB-feed-auth-username').val('reader');
        for (const method of ['header', 'cookie', 'bearer']) {
            popover.$('.NB-feed-auth-secret').val('old password');
            popover.$('.NB-feed-auth-type').val(method);
            popover.change_feed_auth_type();
            assert.equal(popover.$('.NB-feed-auth-secret').val(), '');
            if (method === 'header') popover.$('.NB-feed-auth-header').val('X-Key');
            popover.$('.NB-feed-auth-secret').val('private');
            popover.save_add_url();
            const params = requests.pop();
            assert.equal(params.feed_auth_type, method);
            assert.equal(params.feed_auth_secret, 'private');
            assert.equal(params.feed_auth_username, undefined);
            assert.equal(params.feed_auth_header, method === 'header' ? 'X-Key' : undefined);
        }
        assert.equal(sb.opened_add_sites.length, 0);
    }
});

test('Add Site strips rejected URL credentials and only offers an upgrade for a plan denial', function () {
    for (const upgrade of [true, false]) {
        let request;
        const sb = load_x_billing_sandbox(function (url, params) {
            request = params;
            return { code: -1, requires_feed_auth: true, feed_auth_allowed: false, feed_auth_upgrade: upgrade };
        });
        const popover = new sb.context.NEWSBLUR.ReaderAddFeed({ url: 'https://name:private@publisher.example/rss' });
        popover.save_add_url();
        assert.equal(popover.$('.NB-add-url').val(), 'https://publisher.example/rss');
        popover.toggle_feed_auth();
        popover.$('.NB-feed-auth-secret').val('private');
        popover.save_add_url();
        assert.equal(request.feed_auth_secret, undefined);
        assert.equal(popover.$('.NB-feed-auth-upgrade').length, upgrade ? 1 : 0);
        assert.equal(sb.opened_add_sites.length, 0);
    }
});

test('Add Site keeps URLs containing credentials out of autocomplete and Web Feed fallback', function () {
    const sb = load_x_billing_sandbox({ _network_error: true, xhr: { readyState: 4, status: 504 } });
    const popover = new sb.context.NEWSBLUR.ReaderAddFeed({ url: '' });
    const $url = popover.$('.NB-add-url');
    const lookups = [];
    sb.dom.$.getJSON = function (url, params) {
        lookups.push(params.term);
        return { done() { return this; }, fail() { return this; }, always() {} };
    };
    const search = $url._nodes[0].autocomplete_opts.source;
    for (const url of [
        'https://reader@example.org@standardebooks.org/feeds/atom/collections/martian',
        'https://reader%40example.org:@standardebooks.org/feeds/atom/collections/martian',
        'https://subscriber:private password@publisher.example/rss',
        'https://publisher.example/rss?section=news&access_token=private'
    ]) {
        $url.val(url);
        search({ term: $url.val() }, function () {});
        popover.save_add_url();
    }
    search({ term: '@reader@social.example' }, function () {});
    search({ term: 'https://social.example/@reader' }, function () {});
    assert.deepEqual(lookups, ['@reader@social.example', 'https://social.example/@reader']);
    assert.equal(sb.opened_add_sites.length, 0);
});

test('selecting an X profile from Add Site autocomplete displays the X pricing hint', function () {
    const sb = load_x_billing_sandbox({ code: 1 });
    const popover = new sb.context.NEWSBLUR.ReaderAddFeed({ url: '' });
    const $input = popover.$('.NB-add-url');
    const $hint = popover.$('.NB-add-x-hint');
    assert.equal($hint.hasClass('NB-hidden'), true);

    const select_fn = $input._nodes[0].autocomplete_opts.select;
    select_fn({}, { item: { value: 'https://x.com/newsblur' } });

    assert.equal($input.val(), 'https://x.com/newsblur');
    assert.equal($hint.hasClass('NB-hidden'), false, 'Picking an X feed from autocomplete should show pricing hint');
    assert.equal($hint.find('.NB-add-open-usage-credits').length, 1);
});

test('Add & Discover Sites card shows an inline X usage-billing notice and Usage credits button on add failure', function () {
    const denial = {
        code: -1,
        message: 'Turn on usage billing in Account > Usage credits to follow X accounts (750 credits / $0.0075 per post).',
        x_billing_reason: 'billing_off',
        requires_usage_billing: true,
        x_post_credits: 750,
        x_post_usd: 0.0075,
        x_lookup_credits: 1500,
        x_lookup_usd: 0.015
    };
    const sb = load_x_billing_sandbox(denial);
    const view = Object.create(sb.context.NEWSBLUR.Views.AddSiteView.prototype);

    const $btn = sb.dom.$.make('div', {
        className: 'NB-add-site-subscribe-btn',
        'data-feed-url': 'https://x.com/newsblur'
    }, 'Add');
    const $select = sb.dom.$.make('select', { className: 'NB-add-site-folder-select' });
    const $card = sb.dom.$.make('div', { className: 'NB-add-site-card' }, [$select, $btn]);
    $btn._nodes[0].parent = $card._nodes[0];
    $select._nodes[0].parent = $card._nodes[0];

    view.subscribe_to_feed({ currentTarget: $btn._nodes[0] });

    const $notice = $card.find('.NB-add-site-card-error');
    assert.equal($notice.length, 1, 'Expected inline .NB-add-site-card-error inside the card');
    assert.match($notice.text(), /Turn on usage billing/);
    const $cta = $notice.find('.NB-add-open-usage-credits');
    assert.equal($cta.length, 1, 'Expected Open Usage credits button inside the card error');
    assert.equal($btn.text(), 'Add', 'Button should reset to Add rather than flashing Error');

    const handler_name = view.events['click .NB-add-open-usage-credits'];
    assert.ok(handler_name && typeof view[handler_name] === 'function', 'AddSiteView must wire .NB-add-open-usage-credits click');
    view[handler_name]({ preventDefault: function () {} });
    assert.deepEqual(sb.opened_modals, [{ tab: 'aicredits' }]);
});

test('Try-feed badge shows an Open Usage credits button when adding an X feed requires usage billing', function () {
    const denial = {
        code: -1,
        message: 'Turn on usage billing in Account > Usage credits to follow X accounts (750 credits / $0.0075 per post).',
        x_billing_reason: 'billing_off',
        requires_usage_billing: true,
        x_post_credits: 750,
        x_post_usd: 0.0075,
        x_lookup_credits: 1500,
        x_lookup_usd: 0.015
    };
    const sb = load_x_billing_sandbox(denial);
    const badge = Object.create(sb.context.NEWSBLUR.Views.FeedBadge.prototype);
    const $btn = sb.dom.$.make('div', { className: 'NB-badge-action-add' }, 'Add');
    const $err = sb.dom.$.make('div', { className: 'NB-error' });
    const $loading = sb.dom.$.make('div', { className: 'NB-loading' });
    const $folder = sb.dom.$.make('select', { className: 'NB-folders' });
    badge.$el = sb.dom.$.make('div', { className: 'NB-feed-badge' }, [$btn, $err, $loading, $folder]);
    badge.$ = function (sel) { return badge.$el.find(sel); };
    badge.options = {};
    badge.model = { get: function (k) { return k === 'feed_address' ? 'https://x.com/newsblur' : ''; } };

    badge.save_add_url();

    assert.match($err.text(), /Turn on usage billing/);
    const $cta = $err.find('.NB-add-open-usage-credits');
    assert.equal($cta.length, 1, 'Expected Open Usage credits button inside FeedBadge .NB-error');
    const handler_name = badge.events['click .NB-add-open-usage-credits'];
    assert.ok(handler_name && typeof badge[handler_name] === 'function', 'FeedBadge must wire .NB-add-open-usage-credits click');
    badge[handler_name]({ preventDefault: function () {} });
    assert.deepEqual(sb.opened_modals, [{ tab: 'aicredits' }]);
});
