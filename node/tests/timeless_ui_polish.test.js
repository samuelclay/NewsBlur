// timeless_ui_polish.test.js: verifies Timeless Reads sidebar scrolling, fade+slide entrance
// animations for the top explainer/filter header, and flex-column tag layout in the story bar.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..', '..');
const underscore_file = fs
    .readdirSync(path.join(root, 'media/js/vendor'))
    .find((name) => /^underscore-.*\.js$/.test(name) && !name.includes('string'));
const underscore_src = fs.readFileSync(path.join(root, 'media/js/vendor', underscore_file), 'utf8');

function load_feed_list_env({
    active_feed = 'trending:timeless_reads',
    timeless_theme = '',
    feed_lists_scroll_top = 0,
    feed_lists_height = 600,
    feed_lists_offset_top = 80,
    header_offset_top = 1880,
    header_height = 34,
    header_visible = true,
    folder_offset_top = 1914,
    folder_visible = true,
    theme_rows = {},
} = {}) {
    let scroll_top = feed_lists_scroll_top;
    const scroll_calls = [];

    function make_node(opts) {
        const node = {
            length: 1,
            0: {},
            _opts: opts,
            closest(sel) {
                if (sel === '.NB-feeds-header-container' && opts.container) return opts.container;
                return node;
            },
            is(sel) {
                if (sel === ':visible') return opts.visible !== false;
                return false;
            },
            offset() {
                return { top: opts.offset_top };
            },
            position() {
                return { top: opts.position_top !== undefined ? opts.position_top : (opts.offset_top - feed_lists_offset_top) };
            },
            outerHeight() {
                return opts.height || 26;
            },
            css(arg) {
                if (typeof arg === 'string') return opts.styles && opts.styles[arg];
                opts.styles = Object.assign(opts.styles || {}, arg);
                if (arg && arg.display === 'block') opts.visible = true;
                if (arg && arg.display === 'none') opts.visible = false;
                return node;
            },
            find(sel) {
                if (opts.find_fn) return opts.find_fn(sel);
                return { length: 0, is: () => false };
            },
            empty() {
                if (opts.children) opts.children.length = 0;
                return node;
            },
            append(items) {
                if (opts.children) {
                    const list = Array.isArray(items) ? items : [items];
                    opts.children.push(...list);
                }
                return node;
            },
            attr() { return node; },
            addClass() { return node; },
            removeClass() { return node; },
        };
        return node;
    }

    const $header_container = make_node({
        offset_top: header_offset_top,
        height: header_height,
        visible: header_visible,
    });
    const $river_timeless_reads_header = make_node({
        offset_top: header_offset_top,
        height: header_height,
        visible: header_visible,
        container: $header_container,
    });

    const rendered_rows = [];
    const $timeless_list = make_node({
        offset_top: folder_offset_top,
        height: 200,
        visible: folder_visible,
        children: rendered_rows,
        find_fn(sel) {
            if (sel === '.NB-timeless-theme-row.NB-selected') {
                const matches = rendered_rows.filter((r) => r && r.className && r.className.includes('NB-selected'));
                return { length: matches.length, is: () => matches.length > 0 && folder_visible };
            }
            return { length: 0, is: () => false };
        },
    });

    const row_nodes = {};
    for (const [slug, cfg] of Object.entries(theme_rows)) {
        row_nodes[slug] = make_node({
            offset_top: cfg.offset_top,
            position_top: cfg.position_top,
            height: cfg.height || 26,
            visible: cfg.visible !== undefined ? cfg.visible : folder_visible,
        });
    }

    const $timeless_folder = make_node({
        offset_top: folder_offset_top,
        height: 260,
        visible: folder_visible,
        find_fn(sel) {
            const m = sel.match(/^\.NB-timeless-theme-row\[data-slug="([^"]+)"\]$/);
            if (m && row_nodes[m[1]]) return row_nodes[m[1]];
            return { length: 0, is: () => false };
        },
    });

    const $feed_lists = {
        length: 1,
        0: {},
        offset() { return { top: feed_lists_offset_top }; },
        height() { return feed_lists_height; },
        outerHeight() { return feed_lists_height; },
        scrollTop(val) {
            if (val === undefined) return scroll_top;
            scroll_top = val;
            scroll_calls.push(val);
            return $feed_lists;
        },
        isScrollVisible($elem) {
            if (!$elem || !$elem.length) return false;
            const elem_top = $elem.offset().top - feed_lists_offset_top;
            const elem_bottom = elem_top + $elem.outerHeight();
            return elem_top >= 0 && elem_bottom <= feed_lists_height;
        },
    };

    const $fn = function (sel, ctx) {
        if (sel === '.NB-timeless-folder') return $timeless_folder;
        if (sel === '.NB-timeless-feeds' && ctx === $timeless_folder) return $timeless_list;
        const m = typeof sel === 'string' && sel.match(/\.NB-timeless-theme-row\[data-slug="([^"]+)"\]/);
        if (m && row_nodes[m[1]]) return row_nodes[m[1]];
        return { length: 0, is: () => false, css() { return this; }, find() { return this; } };
    };
    $fn.make = (tag, attrs, children) => ({
        tag,
        className: (attrs && attrs.className) || '',
        attrs: attrs || {},
        children: children || [],
    });

    let FeedListProto = null;
    const context = {
        window: {},
        document: {},
        $: $fn,
        gettext: (s) => s,
        Inflector: { commas: (n) => String(n) },
        Backbone: {
            View: {
                extend(proto) {
                    FeedListProto = proto;
                    return function () {};
                },
            },
        },
        NEWSBLUR: {
            Views: {},
            assets: {
                folders: { selected: () => null },
                feeds: { selected: () => null },
                social_feeds: { selected: () => null },
                starred_feeds: { selected: () => null },
                searches_feeds: { selected: () => null },
                preference: (k) => k === 'show_timeless_reads',
            },
            app: {
                sidebar: {
                    check_timeless_collapsed: () => !folder_visible,
                },
            },
            reader: {
                active_feed,
                timeless_state: { theme: timeless_theme },
                is_timeless_feed(id) {
                    const f = id || this.active_feed;
                    return typeof f === 'string' && (f === 'trending:timeless_reads' || f.startsWith('timeless:'));
                },
                _timeless_theme_name: (slug) => slug,
                $s: {
                    $feed_lists,
                    $river_timeless_reads_header,
                    $timeless_feeds: $timeless_folder,
                },
            },
        },
    };
    context.window = context;
    vm.createContext(context);
    vm.runInContext(underscore_src, context);
    vm.runInContext(
        fs.readFileSync(path.join(root, 'media/js/newsblur/views/feed_list_view.js'), 'utf8'),
        context
    );

    const view = Object.assign(Object.create(FeedListProto), {
        $s: context.NEWSBLUR.reader.$s,
    });

    return { view, context, scroll_calls, get_scroll_top: () => scroll_top, rendered_rows, row_nodes, $timeless_folder };
}

test('scroll_to_show_selected_folder scrolls feed list down to Timeless Reads header when offscreen below', () => {
    const env = load_feed_list_env({
        active_feed: 'trending:timeless_reads',
        feed_lists_scroll_top: 0,
        feed_lists_height: 600,
        feed_lists_offset_top: 80,
        header_offset_top: 1880,
        folder_offset_top: 1914,
    });

    const scrolled = env.view.scroll_to_show_selected_folder();
    assert.equal(scrolled, true);
    assert.equal(env.get_scroll_top(), 1800 - 600 / 5);
});

test('scroll_to_show_selected_folder scrolls feed list to selected Timeless theme row and falls back to header when collapsed', () => {
    // Theme row inside an offsetParent would have small position().top (e.g. 90) even though it is
    // far down in $feed_lists (offset_top 2090 vs feed_lists offset 80 => 2010px below top).
    const expanded = load_feed_list_env({
        active_feed: 'timeless:design',
        timeless_theme: 'design',
        feed_lists_scroll_top: 0,
        feed_lists_height: 600,
        feed_lists_offset_top: 80,
        header_offset_top: 1880,
        folder_offset_top: 1914,
        folder_visible: true,
        theme_rows: {
            design: { offset_top: 2090, position_top: 90, height: 26, visible: true },
        },
    });

    assert.equal(expanded.view.scroll_to_show_selected_folder(), true);
    assert.equal(expanded.get_scroll_top(), 2010 - 600 / 5);

    // When the Timeless folder is collapsed, fall back to scrolling to the Timeless Reads header.
    const collapsed = load_feed_list_env({
        active_feed: 'timeless:design',
        timeless_theme: 'design',
        feed_lists_scroll_top: 0,
        feed_lists_height: 600,
        feed_lists_offset_top: 80,
        header_offset_top: 1880,
        folder_offset_top: 1914,
        folder_visible: false,
        theme_rows: {
            design: { offset_top: 0, position_top: 0, height: 0, visible: false },
        },
    });

    assert.equal(collapsed.view.scroll_to_show_selected_folder(), true);
    assert.equal(collapsed.get_scroll_top(), 1800 - 600 / 5);
});

test('scroll_to_show_selected_folder scrolls back up to Timeless Reads when scrolled below it and header is stuck', () => {
    // User scrolled to scrollTop=3000 (down in Starred Tags). Timeless Reads header is stuck at
    // top: 34px inside $feed_lists (offset_top = 80 + 34 = 114), while its non-sticky sibling
    // .NB-timeless-folder sits way above the viewport (offset_top = -1086).
    const env = load_feed_list_env({
        active_feed: 'trending:timeless_reads',
        feed_lists_scroll_top: 3000,
        feed_lists_height: 600,
        feed_lists_offset_top: 80,
        header_offset_top: 114,
        header_height: 34,
        folder_offset_top: -1086,
        folder_visible: true,
    });

    assert.equal(env.view.scroll_to_show_selected_folder(), true);
    // Natural top of header = folder_offset_top - header_height - feed_lists_offset_top + scrollTop
    // = -1086 - 34 - 80 + 3000 = 1800; target = 1800 - 600 / 5 = 1680.
    assert.equal(env.get_scroll_top(), 1800 - 600 / 5);
});

test('make_timeless_themes scrolls to the selected theme row on initial render without hijacking later pagination renders', () => {
    const env = load_feed_list_env({
        active_feed: 'timeless:design',
        timeless_theme: 'design',
        feed_lists_scroll_top: 0,
        feed_lists_height: 600,
        feed_lists_offset_top: 80,
        header_offset_top: 1880,
        folder_offset_top: 1914,
        folder_visible: true,
        theme_rows: {
            design: { offset_top: 2090, height: 26, visible: true },
        },
    });

    const themes_payload = {
        themes: [{ slug: 'design', name: 'Design & Internet', count: 140 }],
        formats: [],
    };

    // First async render adds the selected theme row -> must scroll feed list to it.
    env.view.make_timeless_themes(themes_payload);
    assert.equal(env.scroll_calls.length, 1);
    assert.equal(env.get_scroll_top(), 2010 - 600 / 5);

    // Subsequent re-render (e.g. page 2 pagination) after user scrolled elsewhere must not hijack scroll.
    env.view.$s.$feed_lists.scrollTop(50);
    env.scroll_calls.length = 0;
    env.view.make_timeless_themes(themes_payload);
    assert.equal(env.scroll_calls.length, 0);
});

function load_story_titles_env({ active_feed = 'trending:timeless_reads' } = {}) {
    const watch_calls = [];
    const dom_children = [];

    function make_el(className) {
        const el = {
            className,
            children: [],
            0: null,
            length: 1,
            text(t) { el.textContent = t; return el; },
            html(items) {
                dom_children.length = 0;
                const arr = Array.isArray(items) ? items : [items];
                dom_children.push(...arr.filter(Boolean));
                return el;
            },
            prepend(item) {
                const node = (item && item[0]) || item;
                dom_children.unshift(node);
                return el;
            },
            find() { return { length: 0 }; },
            children_list: dom_children,
        };
        el[0] = el;
        return el;
    }

    const $el = make_el('NB-story-titles');
    const $fn = () => make_el('');
    $fn.make = (tag, attrs, children) => {
        const el = make_el((attrs && attrs.className) || tag);
        el.tag = tag;
        el.children = children || [];
        return el;
    };
    $fn.favicon = (feed) => `/favicon/${feed}`;

    let StoryTitlesProto = null;
    const context = {
        window: {},
        document: {},
        $: $fn,
        gettext: (s) => s,
        Backbone: {
            View: {
                extend(proto) {
                    StoryTitlesProto = proto;
                    return function () {};
                },
            },
        },
        NEWSBLUR: {
            Views: {
                StoryTitleView: function (opts) {
                    this.model = opts.model;
                    this.el = { className: 'NB-story-title-container', story_id: opts.model.id };
                    this.render = () => this;
                    this.destroy = () => {};
                },
                TimelessFilterView: function () {
                    this.el = { className: 'NB-timeless-filter-bar' };
                    this.render = () => this;
                    this.delegateEvents = () => this;
                },
            },
            assets: {
                view_setting: () => 'split',
            },
            reader: {
                active_feed,
                flags: { briefing_view: false },
                is_timeless_feed(id) {
                    const f = id || this.active_feed;
                    return typeof f === 'string' && (f === 'trending:timeless_reads' || f.startsWith('timeless:'));
                },
                feed_title: (id) => `Title:${id}`,
            },
            motion: {
                depart() {},
                watch(owner, records, root_el, scope, opts) {
                    // Snapshot DOM order at the exact moment motion.watch runs!
                    watch_calls.push({
                        records: records.map((r) => ({
                            className: r.el && r.el.className,
                            id: r.model && (r.model.id || r.model.cid),
                        })),
                        dom_classes_at_watch: dom_children.map((n) => n && n.className),
                        scope,
                        opts,
                    });
                },
            },
        },
    };
    context.window = context;
    vm.createContext(context);
    vm.runInContext(underscore_src, context);
    vm.runInContext(
        fs.readFileSync(path.join(root, 'media/js/newsblur/views/story_titles_view.js'), 'utf8'),
        context
    );

    const models = [{ id: 'story:1' }, { id: 'story:2' }];
    const view = Object.assign(Object.create(StoryTitlesProto), {
        $el,
        el: $el[0],
        options: {},
        stories: [],
        $story_titles: { 0: { id: 'story_titles' }, scrollTop() {} },
        collection: {
            map: (fn) => models.map(fn),
            page_fill_outs: 0,
            no_more_stories: false,
        },
        end_loading() {},
        fill_out() {},
        override_grid() {},
        update_magazine_slots() {},
        scroll_to_selected_story() {},
    });

    return { view, context, watch_calls };
}

test('StoryTitlesView.render includes Timeless explainer and filter bar in motion.watch ahead of stories', () => {
    const env = load_story_titles_env({ active_feed: 'timeless:design' });
    env.view.render();

    assert.equal(env.watch_calls.length, 1);
    const call = env.watch_calls[0];
    assert.equal(call.scope, 'timeless:design');
    // Both header elements must already be mounted in the DOM when motion.watch measures layout.
    assert.deepEqual(call.dom_classes_at_watch.slice(0, 2), [
        'NB-story-titles-explainer',
        'NB-timeless-filter-bar',
    ]);
    // Both header elements must be watched ahead of the stories so they fade+slide in together.
    assert.deepEqual(
        call.records.map((r) => r.className),
        [
            'NB-story-titles-explainer',
            'NB-timeless-filter-bar',
            'NB-story-title-container',
            'NB-story-title-container',
        ]
    );
    assert.equal(call.records[0].id, 'explainer:timeless:design');
    assert.equal(call.records[1].id, 'timeless-filter:timeless:design');
});

test('StoryTitlesView.render also watches the explainer banner on curated feeds like Widely Read', () => {
    const env = load_story_titles_env({ active_feed: 'trending:well_read' });
    env.view.render();

    assert.equal(env.watch_calls.length, 1);
    const call = env.watch_calls[0];
    assert.deepEqual(
        call.records.map((r) => r.className),
        ['NB-story-titles-explainer', 'NB-story-title-container', 'NB-story-title-container']
    );
});

test('StoryListView.render_timeless_filter_bar animates entrance on feed switch in Full layout without re-animating same-feed updates', () => {
    const enter_calls = [];
    let StoryListProto = null;

    const filter_el = { className: 'NB-timeless-filter-bar', parentNode: null };
    const list_el = { className: 'NB-feed-stories' };

    const context = {
        window: {},
        document: {},
        $: () => ({}),
        gettext: (s) => s,
        Backbone: {
            View: {
                extend(proto) {
                    StoryListProto = proto;
                    return function () {};
                },
            },
        },
        NEWSBLUR: {
            Views: {
                TimelessFilterView: function () {
                    this.el = filter_el;
                    this.$el = {
                        detach() { filter_el.parentNode = null; },
                    };
                    this.render = () => this;
                    this.delegateEvents = () => this;
                },
            },
            assets: {
                view_setting: () => 'full',
            },
            reader: {
                active_feed: 'trending:timeless_reads',
                is_timeless_feed(id) {
                    const f = id || this.active_feed;
                    return typeof f === 'string' && (f === 'trending:timeless_reads' || f.startsWith('timeless:'));
                },
            },
            motion: {
                enter(el, delay, distance, duration) {
                    enter_calls.push({ el, delay, distance, duration });
                },
            },
        },
    };
    context.window = context;
    vm.createContext(context);
    vm.runInContext(underscore_src, context);
    vm.runInContext(
        fs.readFileSync(path.join(root, 'media/js/newsblur/views/story_list_view.js'), 'utf8'),
        context
    );

    const view = Object.assign(Object.create(StoryListProto), {
        el: list_el,
        $el: {
            prepend(el) { el.parentNode = list_el; },
        },
    });

    // Opening Timeless Reads animates the filter bar into view.
    view.render_timeless_filter_bar();
    assert.equal(enter_calls.length, 1);
    assert.equal(enter_calls[0].el, filter_el);

    // Re-rendering on the same Timeless feed (e.g. clicking a filter pill) stays steady.
    view.render_timeless_filter_bar();
    assert.equal(enter_calls.length, 1);

    // Switching to another Timeless theme animates the new header transition.
    context.NEWSBLUR.reader.active_feed = 'timeless:design';
    view.render_timeless_filter_bar();
    assert.equal(enter_calls.length, 2);

    // Leaving Timeless clears the scope so returning to timeless:design animates again.
    context.NEWSBLUR.reader.active_feed = 'feed:42';
    view.render_timeless_filter_bar();
    context.NEWSBLUR.reader.active_feed = 'timeless:design';
    view.render_timeless_filter_bar();
    assert.equal(enter_calls.length, 3);
});

test('Timeless story bar places topic tags in their own wrapping flex column beside More/Less like this', () => {
    const css = fs.readFileSync(
        path.join(root, 'media/css/controls/timeless_reads.css'),
        'utf8'
    );

    const controls_match = css.match(/(?:^|\n)\.NB-timeless-story-controls\s*\{([^}]*)\}/);
    assert.ok(controls_match, '.NB-timeless-story-controls rule missing');
    const controls_body = controls_match[1];
    assert.match(controls_body, /flex-wrap\s*:\s*nowrap/, 'controls row should keep feedback and tags column side-by-side on desktop');
    assert.match(controls_body, /align-items\s*:\s*flex-start/, 'feedback control should align with the top row of tags');

    const topics_match = css.match(/(?:^|\n)\.NB-timeless-story-topics\s*\{([^}]*)\}/);
    assert.ok(topics_match, '.NB-timeless-story-topics rule missing');
    const topics_body = topics_match[1];
    assert.doesNotMatch(topics_body, /display\s*:\s*contents/, 'topics must not use display:contents or tags wrap under More/Less like this');
    assert.match(topics_body, /display\s*:\s*flex/, 'topics should be its own flex container');
    assert.match(topics_body, /flex-wrap\s*:\s*wrap/, 'topics should wrap within their own column');
    assert.match(topics_body, /min-width\s*:\s*0/, 'topics column needs min-width:0 so flex wrapping stays inside the container');
});
