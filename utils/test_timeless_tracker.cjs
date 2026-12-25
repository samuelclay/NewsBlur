const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function loadTimelessTracker() {
    const src = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/timeless_filter_view.js'),
        'utf8'
    );
    let now = 100000;
    const handlers = {};
    const sent = [];

    const doc = { hidden: false };
    const win = {};

    function makeJQ(target) {
        return {
            on(events, fn) {
                for (const ev of events.split(/\s+/)) {
                    const name = ev.split('.')[0];
                    handlers[name] = handlers[name] || [];
                    handlers[name].push(fn);
                }
                return this;
            }
        };
    }

    const $ = (target) => makeJQ(target);
    $.trim = (s) => String(s || '').trim();

    const context = {
        Date: { now: () => now },
        document: doc,
        window: win,
        navigator: {},
        $: $,
        _: { extend: Object.assign },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: {
            Globals: { is_authenticated: true },
            assets: {
                record_timeless_telemetry(payload) {
                    sent.push(payload);
                }
            },
            Views: {}
        }
    };

    vm.runInNewContext(src, context);

    return {
        tracker: context.NEWSBLUR.timeless_tracker,
        doc,
        sent,
        advance(ms) { now += ms; },
        trigger(name) {
            for (const fn of handlers[name] || []) fn();
        }
    };
}

function loadStoryTitleSanitizer() {
    const src = fs.readFileSync(
        path.join(__dirname, '..', 'media/js/newsblur/views/story_title_view.js'),
        'utf8'
    );
    const $ = () => ({});
    $.trim = (s) => String(s || '').trim();
    const context = {
        $: $,
        _: { template: () => () => '' },
        Backbone: { View: { extend: (obj) => obj } },
        NEWSBLUR: { Views: {} }
    };
    vm.runInNewContext(src, context);
    return context.NEWSBLUR.Views.StoryTitleView.sanitize_css_image_url;
}

test('timeless_tracker excludes hidden-tab and unfocused intervals from dwell and read time', () => {
    const env = loadTimelessTracker();
    const story = {
        get(key) {
            if (key === 'timeless') return { theme: 'ai' };
            if (key === 'story_hash') return '2851:abc123';
            return false;
        }
    };

    env.tracker.start_reading(story);
    env.advance(1000);

    // Tab goes hidden for 60 seconds
    env.doc.hidden = true;
    env.trigger('visibilitychange');
    env.advance(60000);

    // Tab returns visible for 500 ms
    env.doc.hidden = false;
    env.trigger('visibilitychange');
    env.advance(500);

    // Window loses focus for 30 seconds
    env.trigger('blur');
    env.advance(30000);

    // Window regains focus for 500 ms before flushing
    env.trigger('focus');
    env.advance(500);

    env.tracker.flush(false);
    assert.equal(env.sent.length, 1);
    assert.equal(env.sent[0].story_hash, '2851:abc123');
    assert.equal(env.sent[0].dwell_ms, 2000);
    assert.equal(env.sent[0].read_ms, 2000);
});

test('sanitize_css_image_url zero-pads single-digit hex escapes and rejects non-HTTP schemes', () => {
    const sanitize = loadStoryTitleSanitizer();
    assert.equal(
        sanitize("https://example.org/a\tb\nc'\"().jpg"),
        'https://example.org/a%09b%0Ac%27%22%28%29.jpg'
    );
    assert.equal(sanitize('javascript:alert(1)'), '');
});
