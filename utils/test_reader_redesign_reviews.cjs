'use strict';
// utils/test_reader_redesign_reviews.cjs: verifies XSS escaping, formatter/word-count caching,
// lead-image marking/a11y/Cover click guards, in-app lead-image lightbox, and Large feed Saved counts.

const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const underscore_src = fs.readFileSync('media/js/vendor/underscore-1.4.3.js', 'utf8');
const backbone_src = fs.readFileSync('media/js/vendor/backbone-1.0.0.js', 'utf8');
const stories_src = fs.readFileSync('media/js/newsblur/models/stories.js', 'utf8');
const starred_counts_src = fs.readFileSync('media/js/newsblur/models/starred_counts.js', 'utf8');
const story_detail_src = fs.readFileSync('media/js/newsblur/views/story_detail_view.js', 'utf8');
const story_title_src = fs.readFileSync('media/js/newsblur/views/story_title_view.js', 'utf8');
const feed_title_src = fs.readFileSync('media/js/newsblur/views/feed_title_view.js', 'utf8');
const unread_count_src = fs.readFileSync('media/js/newsblur/views/unread_count_view.js', 'utf8');
const headers_css = fs.readFileSync('media/css/reader/story_detail/headers.css', 'utf8');
const feed_list_css = fs.readFileSync('media/css/reader/feed_list_layouts.css', 'utf8');

function interpolate(fmt, obj, named) {
    if (named) {
        return fmt.replace(/%\(([^)]+)\)s/g, (_, key) => String(obj[key]));
    }
    let idx = 0;
    return fmt.replace(/%s/g, () => String(obj[idx++]));
}

function make_base_context(overrides = {}) {
    const context = {
        window: {
            location: { protocol: 'https:' },
            matchMedia: () => ({ matches: false }),
            open() { throw new Error('window.open should not be called'); }
        },
        document: {
            documentElement: { lang: 'en' },
            activeElement: null,
            body: null
        },
        console: { log() {} },
        NEWSBLUR: {
            Models: {},
            Collections: { Comments: function () {} },
            Views: {},
            Globals: { is_authenticated: true, is_archive: false, is_pro: false },
            Preferences: {},
            assets: {
                preference: () => false,
                view_setting: () => 'split',
                classifiers: {},
                social_services: {},
                third_party_sharing_services: {},
                user_profile: {},
                get_feed: () => null
            },
            reader: { story_view: 'feed', flags: {} },
            app: { media_player: null },
            motion: {
                article() {},
                article_parts() {},
                pause_parts() {},
                unwatch_parts() {}
            }
        },
        Inflector: { commas: n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ',') },
        gettext: s => s,
        ngettext: (singular, plural, count) => (count === 1 ? singular : plural),
        interpolate,
        Intl,
        Date,
        setTimeout,
        clearTimeout,
        requestAnimationFrame: fn => { fn(); return 1; },
        ...overrides
    };
    context.NEWSBLUR.reader.model = context.NEWSBLUR.assets;
    context.self = context;
    context.global = context;
    vm.createContext(context);
    vm.runInContext(underscore_src, context);
    context._.str = { startsWith: (s, prefix) => String(s).startsWith(prefix) };
    if (!context.$) {
        const dollar = () => ({ length: 0, hasClass: () => false, closest: () => ({ length: 0 }) });
        dollar.favicon_html = () => '<img class="feed_favicon">';
        dollar.trim = s => String(s || '').trim();
        context.$ = dollar;
        context.jQuery = dollar;
    }
    vm.runInContext(backbone_src, context);
    return context;
}

function make_fake_dom() {
    const doc_listeners = { keydown: [], keypress: [] };
    const document_obj = {
        documentElement: { lang: 'en' },
        activeElement: null,
        body: null,
        createElement(tag) {
            const classes = new Set();
            const listeners = {};
            const attrs = {};
            const node = {
                tagName: tag.toUpperCase(),
                children: [],
                parentNode: null,
                textContent: '',
                get isConnected() {
                    let cur = this;
                    while (cur) {
                        if (cur === document_obj.body) return true;
                        cur = cur.parentNode;
                    }
                    return false;
                },
                classList: {
                    add(...names) { names.forEach(n => classes.add(n)); },
                    remove(...names) { names.forEach(n => classes.delete(n)); },
                    contains(name) { return classes.has(name); }
                },
                get className() { return [...classes].join(' '); },
                set className(val) {
                    classes.clear();
                    String(val || '').split(/\s+/).filter(Boolean).forEach(n => classes.add(n));
                },
                setAttribute(k, v) { attrs[k] = String(v); },
                getAttribute(k) { return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
                appendChild(child) {
                    child.parentNode = this;
                    this.children.push(child);
                    return child;
                },
                removeChild(child) {
                    const idx = this.children.indexOf(child);
                    if (idx !== -1) this.children.splice(idx, 1);
                    child.parentNode = null;
                    return child;
                },
                remove() {
                    if (this.parentNode) this.parentNode.removeChild(this);
                },
                addEventListener(type, fn) {
                    (listeners[type] = listeners[type] || []).push(fn);
                },
                removeEventListener(type, fn) {
                    if (!listeners[type]) return;
                    listeners[type] = listeners[type].filter(cb => cb !== fn);
                },
                dispatch(type, event = {}) {
                    event.target = event.target || this;
                    event.currentTarget = this;
                    (listeners[type] || []).slice().forEach(fn => fn(event));
                },
                focus() {
                    document_obj.activeElement = this;
                },
                find(predicate) {
                    for (const child of this.children) {
                        if (predicate(child)) return child;
                        const nested = child.find(predicate);
                        if (nested) return nested;
                    }
                    return null;
                }
            };
            return node;
        },
        addEventListener(type, fn, capture) {
            (doc_listeners[type] = doc_listeners[type] || []).push({ fn, capture: !!capture });
        },
        removeEventListener(type, fn, capture) {
            if (!doc_listeners[type]) return;
            doc_listeners[type] = doc_listeners[type].filter(item => item.fn !== fn || item.capture !== !!capture);
        },
        dispatch_doc(type, event = {}) {
            (doc_listeners[type] || []).slice().forEach(item => item.fn(event));
        },
        listener_count(type) {
            return (doc_listeners[type] || []).length;
        }
    };
    document_obj.body = document_obj.createElement('body');
    return document_obj;
}

test('#3 story_detail_view escapes kicker and both site-name spans', () => {
    const context = make_base_context();
    vm.runInContext(story_detail_src, context);
    const tpl = context.NEWSBLUR.Views.StoryDetailView.prototype.story_header_template;
    const xss_title = '<img src=x onerror=alert(1)>';
    const xss_tag = '<script>alert("tag")</script>';
    const make_params = tag => ({
        options: {},
        story: {
            get(key) {
                if (key === 'story_permalink') return 'https://example.com/post';
                if (key === 'story_tags') return [];
                if (key === 'has_modifications') return false;
                if (key === 'starred_date') return null;
                return '';
            },
            formatted_long_date: () => 'Dec 6, 2026',
            story_authors: () => ''
        },
        feed: null,
        site_feed: { get: key => (key === 'feed_title' ? xss_title : '') },
        site_domain: 'example.com',
        site_color: '336699',
        tag,
        header_dates: { relative: '1h ago', month: 'Dec', day: '6', weekday: 'Sun', short_date: 'Dec 6, 2026', sortable: '2026-12-06 10:00', time: '10:00 AM' },
        reading_minutes: 2,
        lead_image: 'https://example.com/lead.jpg',
        title: 'Safe Title',
        authors_score: 0,
        tags_score: {},
        score_icon_html: () => '',
        classifier_filter_button_html: () => '',
        prompt_classifiers: [],
        url_match: null
    });

    const html_with_tag = tpl(make_params(xss_tag));
    assert.ok(!html_with_tag.includes('<script>alert("tag")</script>'), 'raw tag script markup must be escaped');
    assert.ok(html_with_tag.includes(context._.escape(xss_tag)), 'escaped tag markup must render literally');
    assert.ok(!html_with_tag.includes('<img src=x onerror=alert(1)>'), 'raw site title markup must be escaped');
    const escaped_title_re = new RegExp(context._.escape(xss_title).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g');
    const escaped_title_matches = html_with_tag.match(escaped_title_re) || [];
    assert.equal(escaped_title_matches.length, 3, 'all site-name spans (preface, inline, dossier) must escape feed_title');

    const html_with_site_kicker = tpl(make_params(undefined));
    const escaped_with_kicker = html_with_site_kicker.match(escaped_title_re) || [];
    assert.equal(escaped_with_kicker.length, 4, 'kicker fallback to feed_title and all site-name spans must be escaped');
});

test('#11 story_title_view escapes kicker when tag or feed title contains markup', () => {
    const context = make_base_context();
    vm.runInContext(story_title_src, context);
    const tpl = context.NEWSBLUR.Views.StoryTitleView.prototype.row_pieces_template;
    const html = tpl({
        emblem_feed: null,
        kicker: '<img src=x onerror=alert(2)>',
        kicker_is_site: false,
        clock_lead: '10:00',
        clock_rest: 'AM'
    });
    assert.ok(!html.includes('<img src=x'), 'raw kicker markup must not be emitted');
    assert.ok(html.includes('&lt;img src=x onerror=alert(2)&gt;'), 'kicker markup must appear as literal text');
});

test('#4 Story caches Intl formatters across header_dates calls and caches reading_minutes per content', () => {
    let dtf_count = 0;
    let rtf_count = 0;
    const RealDTF = Intl.DateTimeFormat;
    const RealRTF = Intl.RelativeTimeFormat;
    const tracked_intl = {
        DateTimeFormat: function (...args) {
            dtf_count += 1;
            return new RealDTF(...args);
        },
        RelativeTimeFormat: function (...args) {
            rtf_count += 1;
            return new RealRTF(...args);
        }
    };
    let dateformat = '12';
    const context = make_base_context({ Intl: tracked_intl });
    context.NEWSBLUR.assets.preference = key => (key === 'dateformat' ? dateformat : false);
    vm.runInContext(stories_src, context);

    const ts = Math.floor(Date.now() / 1000) - 3600;
    const story1 = new context.NEWSBLUR.Models.Story({ story_timestamp: ts, story_content: '<p>' + 'word '.repeat(480) + '</p>' });
    const story2 = new context.NEWSBLUR.Models.Story({ story_timestamp: ts - 7200, story_content: '<p>short</p>' });

    const d1 = story1.header_dates();
    const first_dtf = dtf_count;
    const first_rtf = rtf_count;
    assert.equal(first_dtf, 5);
    assert.equal(first_rtf, 1);
    assert.ok(d1.short_date && d1.relative && d1.sortable && d1.time && d1.month && d1.day && d1.weekday);

    story2.header_dates();
    assert.equal(dtf_count, first_dtf, 'second story in same locale/clock must reuse DateTimeFormat instances');
    assert.equal(rtf_count, first_rtf, 'second story in same locale/clock must reuse RelativeTimeFormat instance');

    dateformat = '24';
    story2.header_dates();
    assert.equal(dtf_count, first_dtf + 5, 'changing 24-hour preference creates a separate cache entry');

    assert.equal(story1.reading_minutes(), 2);
    // Repeated call with identical story_content reuses cached value without scanning again.
    story1._reading_minutes = 99;
    assert.equal(story1.reading_minutes(), 99);
    // Updating story_content invalidates the cache and recomputes.
    story1.set('story_content', '<p>' + 'token '.repeat(720) + '</p>');
    assert.equal(story1.reading_minutes(), 3);
    assert.equal(story2.reading_minutes(), 1);
});

test('#14 StoryTitleView caches time and date formatters by language and clock preference', () => {
    let dtf_count = 0;
    const RealDTF = Intl.DateTimeFormat;
    const tracked_intl = {
        DateTimeFormat: function (...args) {
            dtf_count += 1;
            return new RealDTF(...args);
        }
    };
    let dateformat = '12';
    const context = make_base_context({ Intl: tracked_intl });
    context.NEWSBLUR.assets.preference = key => (key === 'dateformat' ? dateformat : false);
    vm.runInContext(story_title_src, context);

    const make_view = ts => {
        const view = Object.create(context.NEWSBLUR.Views.StoryTitleView.prototype);
        view.options = {};
        view.model = {
            get(key) {
                if (key === 'story_timestamp') return ts;
                if (key === 'story_tags') return ['News'];
                return null;
            }
        };
        return view;
    };
    const now_s = Math.floor(Date.now() / 1000);
    make_view(now_s - 60).row_pieces();
    assert.equal(dtf_count, 3);
    make_view(now_s - 2 * 86400).row_pieces();
    make_view(now_s - 20 * 86400).row_pieces();
    assert.equal(dtf_count, 3, 'subsequent rows reuse cached formatters');

    dateformat = '24';
    make_view(now_s - 60).row_pieces();
    assert.equal(dtf_count, 6, '24-hour preference uses separate cached formatters');

    context.document.documentElement.lang = 'fr';
    make_view(now_s - 60).row_pieces();
    assert.equal(dtf_count, 9, 'different document language uses separate cached formatters');
});

test('#5 render_story_content re-applies mark_lead_image after replacing article HTML', () => {
    const context = make_base_context();
    vm.runInContext(story_detail_src, context);
    const view = Object.create(context.NEWSBLUR.Views.StoryDetailView.prototype);
    const classes = new Set();
    const lead_attrs = {};
    const img = {
        getAttribute: name => (name === 'src' ? 'https://example.com/hero.jpg' : 'Hero caption')
    };
    view.model = {
        get: key => (key === 'showing_diff' ? true : undefined),
        story_content: () => '<img src="https://example.com/hero.jpg" alt="Hero caption">',
        image_url: () => 'https://example.com/hero.jpg'
    };
    view.$ = selector => {
        if (selector === '.NB-feed-story-show-changes-text') return { text() {} };
        if (selector === '.NB-feed-story-content') return { html() { classes.clear(); } };
        if (selector === '.NB-feed-story-content img') {
            return {
                filter(fn) {
                    const matched = fn.call(img) ? [img] : [];
                    return {
                        first() {
                            return {
                                length: matched.length,
                                addClass(c) { if (matched.length) classes.add(c); },
                                attr(name) { return matched.length ? img.getAttribute(name) : undefined; }
                            };
                        }
                    };
                }
            };
        }
        if (selector === '.NB-feed-story-lead') {
            return { attr(k, v) { lead_attrs[k] = v; } };
        }
        return {};
    };
    view.attach_handlers = () => {};

    view.render_story_content();
    assert.ok(classes.has('NB-feed-story-lead-copy'), 'inline lead image must be re-marked after diff swap');
    assert.equal(lead_attrs['aria-label'], 'Hero caption', 'header lead link must reuse inline alt text');
});

test('#12 & #13 StarredFeeds indexes by feed_id and FeedTitleView renders Saved count reusing prefetched counts', () => {
    const context = make_base_context();
    vm.runInContext(starred_counts_src, context);
    vm.runInContext(feed_title_src, context);
    vm.runInContext(unread_count_src, context);

    // Constructor performs silent reset; lazy index must still find initial models without linear detect.
    const starred = new context.NEWSBLUR.Collections.StarredFeeds([
        { tag: 'tech', count: 5 },
        { feed_id: 101, count: 4 },
        { feed_id: 202, count: 1 }
    ], { parse: true });

    let detect_calls = 0;
    starred.detect = () => { detect_calls += 1; return undefined; };
    assert.equal(starred.get_feed(101).get('count'), 4);
    assert.equal(starred.get_feed('202').get('count'), 1);
    assert.equal(starred.get_feed(999), undefined);
    assert.equal(starred.get_feed('constructor'), undefined);
    assert.equal(detect_calls, 0, 'get_feed must use the feed_id index instead of detect()');

    // Incremental add, remove, and reset stay in sync.
    const added = new context.NEWSBLUR.Models.StarredFeed({ feed_id: 303, count: 7 });
    starred.add(added);
    assert.equal(starred.get_feed(303).get('count'), 7);
    starred.remove(added);
    assert.equal(starred.get_feed(303), undefined);
    starred.reset([{ feed_id: 404, count: 2 }], { silent: true });
    assert.equal(starred.get_feed(101), undefined);
    assert.equal(starred.get_feed(404).get('count'), 2);

    // FeedTitleView.unread_line renders saved count span and reuses passed counts without calling unread_counts().
    let unread_counts_calls = 0;
    const view = Object.create(context.NEWSBLUR.Views.FeedTitleView.prototype);
    view.model = {
        id: 404,
        is_feed: () => true,
        is_social: () => false,
        get: key => (key === 'active' ? true : 0),
        unread_counts() {
            unread_counts_calls += 1;
            return { ps: 0, nt: 0, ng: 0, st: 2 };
        }
    };
    const line_saved = view.unread_line({ ps: 0, nt: 0, ng: 0, st: 2 });
    assert.equal(unread_counts_calls, 0, 'passing counts must skip redundant unread_counts() call');
    assert.ok(line_saved.includes('<span class="NB-feed-unread-line-starred NB-feed-unread-line-full">2 saved</span>'));
    assert.ok(line_saved.includes('<span class="NB-feed-unread-line-neutral">All read</span>'));

    const line_zero = view.unread_line({ ps: 0, nt: 0, ng: 0, st: 0 });
    assert.ok(line_zero.includes('<span class="NB-feed-unread-line-starred">No saved stories</span>'));

    // Muted feed with saved stories still shows saved count in unread_view_starred.
    view.model.get = key => (key === 'active' ? false : 0);
    const line_muted_saved = view.unread_line({ ps: 0, nt: 0, ng: 0, st: 3 });
    assert.ok(line_muted_saved.includes('Muted'));
    assert.ok(line_muted_saved.includes('<span class="NB-feed-unread-line-starred NB-feed-unread-line-full">3 saved</span>'));

    // UnreadCount.render reuses prefetched plain counts object, but ignores Backbone.Model arg from change events.
    const uc = Object.create(context.NEWSBLUR.Views.UnreadCount.prototype);
    uc.options = { include_starred: true };
    uc.model = view.model;
    let rendered_html = '';
    uc.$el = { html(h) { rendered_html = h; } };
    unread_counts_calls = 0;
    uc.render({ ps: 1, nt: 2, ng: 0, st: 5 });
    assert.equal(unread_counts_calls, 0, 'UnreadCount.render must reuse prefetched counts');
    assert.ok(rendered_html.includes('unread_count_starred'));
    uc.render(new context.Backbone.Model({ ps: 9 }));
    assert.equal(unread_counts_calls, 1, 'UnreadCount.render must recompute when triggered by Backbone change event');

    // CSS selects .NB-feed-unread-line-starred when .unread_view_starred is active.
    assert.match(feed_list_css, /\.unread_view_starred[\s\S]*\.NB-feed-unread-line > \.NB-feed-unread-line-starred/);
});

test('#32, #36 & Cover lightbox: focusable link, URL/AI pill guard, lightbox lifecycle, modifier click, and inline title CSS', () => {
    const fake_doc = make_fake_dom();
    const timers = [];
    let next_timer = 1;
    let window_open_calls = 0;
    const is_cover = { value: true };
    const matched_selectors = new Set();

    const dollar = arg => {
        if (arg === 'body') {
            return { hasClass: cls => cls === 'NB-sd-header-cover' && is_cover.value };
        }
        return {
            closest(selector) {
                const hit = selector.split(',').map(s => s.trim()).some(part => arg && arg.matches && arg.matches.has(part));
                return { length: hit ? 1 : 0 };
            }
        };
    };
    dollar.favicon_html = () => '<img class="feed_favicon">';

    const context = make_base_context({
        document: fake_doc,
        $: dollar,
        jQuery: dollar,
        window: {
            location: { protocol: 'https:' },
            matchMedia: () => ({ matches: false }),
            open() { window_open_calls += 1; }
        },
        setTimeout: (fn, ms) => {
            const id = next_timer++;
            timers.push({ id, fn, ms, cleared: false });
            return id;
        },
        clearTimeout: id => {
            const t = timers.find(item => item.id === id);
            if (t) t.cleared = true;
        },
        requestAnimationFrame: fn => { fn(); return 1; }
    });
    let animations_enabled = true;
    context.NEWSBLUR.assets.preference = key => (key === 'animations' ? animations_enabled : false);
    vm.runInContext(story_detail_src, context);

    const tpl = context.NEWSBLUR.Views.StoryDetailView.prototype.story_header_template;
    const header_html = tpl({
        options: {},
        story: {
            get: key => (key === 'story_permalink' ? 'https://example.com/article' : key === 'story_tags' ? [] : ''),
            formatted_long_date: () => 'Dec 6, 2026',
            story_authors: () => ''
        },
        feed: null,
        site_feed: null,
        site_domain: 'example.com',
        site_color: '',
        tag: null,
        header_dates: { relative: '', month: '', day: '', weekday: '', short_date: '', sortable: '', time: '' },
        reading_minutes: 1,
        lead_image: 'https://example.com/photo.jpg',
        title: 'Short',
        authors_score: 0,
        tags_score: {},
        score_icon_html: () => '',
        classifier_filter_button_html: () => '',
        prompt_classifiers: [],
        url_match: null
    });
    const escaped_lead = context._.escape('https://example.com/photo.jpg');
    assert.ok(header_html.includes(`<a class="NB-feed-story-lead NB-feed-story-lead-inside" href="${escaped_lead}" target="_blank" rel="noopener noreferrer" aria-label="Open lead image"></a>`));
    assert.ok(header_html.includes(`<a class="NB-feed-story-lead NB-feed-story-lead-below" href="${escaped_lead}" target="_blank" rel="noopener noreferrer" aria-label="Open lead image"></a>`));
    assert.ok(!header_html.includes('href="https://example.com/article" target="_blank"'), 'lead-image link must point to lead_image, never story_permalink');

    const view = Object.create(context.NEWSBLUR.Views.StoryDetailView.prototype);
    view._lead_image_alt = 'Mountain sunrise';
    view.model = { image_url: () => 'https://example.com/photo.jpg' };

    // URL safety guard blocks javascript:, data:, and protocol-relative URLs.
    assert.equal(view.safe_lead_image_url('javascript:alert(1)'), '');
    assert.equal(view.safe_lead_image_url('data:image/svg+xml,<svg/>'), '');
    assert.equal(view.safe_lead_image_url('//evil.example/a.jpg'), '');
    assert.equal(view.safe_lead_image_url('/media/local.jpg'), '/media/local.jpg');
    assert.equal(view.safe_lead_image_url('https://example.com/photo.jpg'), 'https://example.com/photo.jpg');

    // #32 URL and AI classifier pills in Cover do not open the lightbox.
    for (const pill of ['.NB-feed-story-url', '.NB-feed-story-ai-classifier', 'a']) {
        matched_selectors.clear();
        view.open_cover_image({
            target: { matches: new Set([pill]) },
            preventDefault() {},
            stopPropagation() {}
        });
        assert.equal(fake_doc.body.children.length, 0, `clicking ${pill} in Cover must not open the lightbox`);
    }

    // Clicking Cover background opens the in-app lightbox (never window.open) and moves focus to close button.
    const trigger = fake_doc.createElement('a');
    fake_doc.body.appendChild(trigger);
    trigger.focus();
    let prevented = false;
    let stopped = false;
    view.open_cover_image({
        target: { matches: new Set() },
        preventDefault() { prevented = true; },
        stopPropagation() { stopped = true; }
    });
    assert.equal(prevented, true);
    assert.equal(stopped, true);
    assert.equal(window_open_calls, 0);
    const overlays = () => fake_doc.body.children.filter(c => c.classList.contains('NB-lead-lightbox'));
    assert.equal(overlays().length, 1);
    const overlay = overlays()[0];
    assert.equal(overlay.getAttribute('role'), 'dialog');
    assert.equal(overlay.getAttribute('aria-modal'), 'true');
    assert.equal(overlay.getAttribute('aria-label'), 'Photo preview');
    const img = overlay.find(n => n.tagName === 'IMG');
    assert.equal(img.getAttribute('src'), 'https://example.com/photo.jpg');
    assert.equal(img.getAttribute('alt'), 'Mountain sunrise');
    const open_link = overlay.find(n => n.tagName === 'A');
    assert.equal(open_link.getAttribute('href'), 'https://example.com/photo.jpg');
    assert.equal(open_link.textContent, 'Open image');
    const caption = overlay.find(n => n.classList.contains('NB-lead-lightbox-caption'));
    assert.equal(caption.textContent, 'Mountain sunrise');
    const close_btn = overlay.find(n => n.tagName === 'BUTTON');
    assert.equal(fake_doc.activeElement, close_btn);
    assert.equal(fake_doc.listener_count('keydown'), 1);

    // Opening a second lightbox closes the first immediately so only one exists.
    view.open_lead_image_lightbox('https://example.com/second.jpg', '');
    assert.equal(overlays().length, 1);
    assert.equal(overlays()[0].find(n => n.tagName === 'IMG').getAttribute('src'), 'https://example.com/second.jpg');

    // Escape closes the lightbox, removes document listeners, restores focus, and removes DOM node after exit.
    let esc_prevented = false;
    let esc_stopped = false;
    fake_doc.dispatch_doc('keydown', {
        key: 'Escape',
        preventDefault() { esc_prevented = true; },
        stopImmediatePropagation() { esc_stopped = true; }
    });
    assert.equal(esc_prevented, true);
    assert.equal(esc_stopped, true);
    assert.equal(fake_doc.listener_count('keydown'), 0);
    assert.equal(fake_doc.listener_count('keypress'), 0);
    assert.equal(fake_doc.activeElement, trigger, 'focus must return to the trigger element');
    timers.filter(t => !t.cleared).forEach(t => t.fn());
    assert.equal(overlays().length, 0);

    // Clicking the image does NOT dismiss; clicking the backdrop DOES dismiss.
    view.open_lead_image_lightbox('https://example.com/third.jpg', '');
    const third = overlays()[0];
    third.dispatch('click', { target: third.find(n => n.tagName === 'IMG') });
    assert.equal(fake_doc.listener_count('keydown'), 1, 'clicking the image must keep the lightbox open');
    third.dispatch('click', { target: third });
    assert.equal(fake_doc.listener_count('keydown'), 0, 'clicking the backdrop must dismiss the lightbox');
    timers.filter(t => !t.cleared).forEach(t => t.fn());
    assert.equal(overlays().length, 0);

    // Opening a new lightbox while the previous one is still fading out removes the fading one immediately.
    view.open_lead_image_lightbox('https://example.com/fade1.jpg', '');
    overlays()[0].dispatch('click', { target: overlays()[0] });
    assert.equal(overlays().length, 1, 'fading overlay stays attached until transition finishes');
    view.open_lead_image_lightbox('https://example.com/fade2.jpg', '');
    assert.equal(overlays().length, 1, 'new lightbox must remove the fading overlay synchronously');
    overlays()[0].find(n => n.tagName === 'BUTTON').dispatch('click', {});
    timers.filter(t => !t.cleared).forEach(t => t.fn());
    assert.equal(overlays().length, 0);

    // With animations disabled, dismissal removes the overlay synchronously without waiting on a timer.
    animations_enabled = false;
    view.open_lead_image_lightbox('https://example.com/instant.jpg', '');
    overlays()[0].dispatch('click', { target: overlays()[0] });
    assert.equal(overlays().length, 0, 'reduced-motion dismissal must remove overlay immediately');
    animations_enabled = true;

    // Modifier click on <a class="NB-feed-story-lead"> lets the browser open href natively without preventDefault.
    let mod_prevented = false;
    let mod_stopped = false;
    view.open_lead_image({
        metaKey: true,
        target: { matches: new Set(['a.NB-feed-story-lead']) },
        preventDefault() { mod_prevented = true; },
        stopPropagation() { mod_stopped = true; }
    });
    assert.equal(mod_prevented, false, 'modifier click must not prevent default navigation');
    assert.equal(mod_stopped, true, 'modifier click must stop propagation to open_cover_image');
    assert.equal(overlays().length, 0);

    // Cover CSS sets inline title sizing so clicking empty space beside the title hits the photo.
    assert.match(headers_css, /body\.NB-sd-header-cover \.NB-feed-story[\s\S]*& a\.NB-feed-story-title\s*\{[^}]*display:\s*inline;/);
});
