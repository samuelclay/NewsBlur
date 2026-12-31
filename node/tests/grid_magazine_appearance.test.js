// grid_magazine_appearance.test.js: verifies taskbar Style menu routing and preset label sync
// across Split, Full, List, Magazine, and Grid layouts with and without an expanded inline story.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');
const assert = require('node:assert/strict');

const root = path.resolve(__dirname, '..', '..');

function load_appearance_env(overrides = {}) {
    const underscore_file = fs
        .readdirSync(path.join(root, 'media/js/vendor'))
        .find((name) => /^underscore-.*\.js$/.test(name) && !name.includes('string'));
    const underscore_src = fs.readFileSync(path.join(root, 'media/js/vendor', underscore_file), 'utf8');
    const appearance_src = fs.readFileSync(
        path.join(root, 'media/js/newsblur/views/appearance_popover.js'),
        'utf8'
    );

    const created_popovers = [];
    const layout_switches = [];
    const cleared_overrides = [];
    const prefs_opens = [];

    function make_node(tag, attrs, content) {
        const node = {
            tag,
            className: (attrs && attrs.className) || '',
            attrs: Object.assign({}, attrs || {}),
            text: typeof content === 'string' ? content : '',
            children: Array.isArray(content) ? content.filter(Boolean) : [],
            handlers: [],
            attr(k, v) {
                if (typeof k === 'object') {
                    Object.assign(node.attrs, k);
                    return node;
                }
                if (arguments.length === 1) return node.attrs[k];
                node.attrs[k] = v;
                return node;
            },
            on(event, selector, fn) {
                if (typeof selector === 'function') {
                    node.handlers.push({ event, selector: null, fn: selector });
                } else {
                    node.handlers.push({ event, selector, fn });
                }
                return node;
            },
            empty() {
                node.children = [];
                node.text = '';
                return node;
            },
            append(child) {
                if (child) node.children.push(child);
                return node;
            },
            prepend(child) {
                if (child) node.children.unshift(child);
                return node;
            },
            addClass(cls) {
                for (const part of String(cls || '').split(/\s+/).filter(Boolean)) {
                    if (!node.className.split(/\s+/).includes(part)) {
                        node.className = (node.className + ' ' + part).trim();
                    }
                }
                return node;
            },
            hasClass(cls) {
                return node.className.split(/\s+/).includes(cls);
            },
            toggleClass(cls, state) {
                const classes = new Set(node.className.split(/\s+/).filter(Boolean));
                if (state) classes.add(cls);
                else classes.delete(cls);
                node.className = Array.from(classes).join(' ');
                return node;
            },
            toggle(visible) {
                node.visible = !!visible;
                return node;
            },
            find(selector) {
                const matches = node.find_all((n) => {
                    if (selector === '.NB-appearance-option[data-pref]') {
                        return n.hasClass('NB-appearance-option') && n.attrs['data-pref'] !== undefined;
                    }
                    if (selector === '.NB-appearance-option[data-virtual]') {
                        return n.hasClass('NB-appearance-option') && n.attrs['data-virtual'] !== undefined;
                    }
                    if (selector.startsWith('.')) {
                        return n.hasClass(selector.slice(1));
                    }
                    return false;
                });
                const list = {
                    length: matches.length,
                    each(fn) {
                        matches.forEach((m, i) => fn.call(m, i, m));
                        return list;
                    },
                    toggleClass(cls, state) {
                        matches.forEach((m) => m.toggleClass(cls, state));
                        return list;
                    },
                    toggle(visible) {
                        matches.forEach((m) => m.toggle(visible));
                        return list;
                    },
                    get(idx) {
                        return matches[idx];
                    },
                };
                return list;
            },
            find_all(pred, acc = []) {
                if (pred(node)) acc.push(node);
                for (const c of node.children) {
                    if (c && typeof c.find_all === 'function') c.find_all(pred, acc);
                }
                return acc;
            },
            trigger_delegated(event, target_selector, target_node) {
                for (const h of node.handlers) {
                    if (h.event === event && h.selector && h.selector.split(',').map((s) => s.trim()).includes(target_selector)) {
                        h.fn.call(target_node, { preventDefault() {}, stopPropagation() {} });
                    }
                }
            },
        };
        return node;
    }

    const taskbar_el = {
        value_text: null,
        layout_text: null,
        layout_icon_class: null,
        attrs: {},
        classes: new Set(),
        length: 1,
        empty() {
            taskbar_el.value_text = null;
            taskbar_el.layout_text = null;
            taskbar_el.layout_icon_class = null;
            return taskbar_el;
        },
        attr(k, v) {
            if (typeof k === 'object') {
                Object.assign(taskbar_el.attrs, k);
                return taskbar_el;
            }
            return taskbar_el.attrs[k];
        },
        find(sel) {
            if (sel === '.NB-appearance-trigger-value') {
                return {
                    remove() {
                        taskbar_el.value_text = null;
                    },
                };
            }
            return { remove() {}, length: 0 };
        },
        append(node) {
            if (node && node.className === 'NB-appearance-trigger-value') {
                taskbar_el.value_text = node.text;
            } else if (node && node.className === 'NB-taskbar-style-layout') {
                taskbar_el.layout_text = node.text;
            } else if (node && String(node.className || '').includes('NB-appearance-layout-icon')) {
                taskbar_el.layout_icon_class = node.className;
            }
            return taskbar_el;
        },
        addClass(cls) {
            taskbar_el.classes.add(cls);
            return taskbar_el;
        },
        removeClass(cls) {
            taskbar_el.classes.delete(cls);
            return taskbar_el;
        },
        filter() {
            return taskbar_el;
        },
        first() {
            return taskbar_el;
        },
        outerWidth() {
            return 168;
        },
        outerHeight() {
            return 24;
        },
    };

    const empty_jq = {
        length: 0,
        each() {
            return empty_jq;
        },
        on() {
            return empty_jq;
        },
        toggleClass() {
            return empty_jq;
        },
        hasClass(cls) {
            return cls === 'NB-mobile' ? !!overrides.is_mobile : false;
        },
        removeClass() {
            return empty_jq;
        },
        addClass() {
            return empty_jq;
        },
        filter() {
            return empty_jq;
        },
        first() {
            return empty_jq;
        },
        ready() {
            return empty_jq;
        },
    };

    const body_classes = new Set(overrides.is_mobile ? ['NB-mobile'] : []);
    const body_jq = {
        length: 1,
        toggleClass(cls, state) {
            if (state) body_classes.add(cls);
            else body_classes.delete(cls);
            return body_jq;
        },
        hasClass(cls) {
            return body_classes.has(cls);
        },
    };

    function $(sel) {
        if (sel === 'body') return body_jq;
        if (sel === '.NB-taskbar-options' || sel === taskbar_el) return taskbar_el;
        if (overrides.pane_widths && sel in overrides.pane_widths) {
            return { 0: { clientWidth: overrides.pane_widths[sel] }, length: 1 };
        }
        if (sel && typeof sel === 'object' && sel.tag) return sel;
        return empty_jq;
    }
    $.make = function (tag, attrs, text) {
        if (typeof attrs === 'string' || Array.isArray(attrs)) return make_node(tag, {}, attrs);
        return make_node(tag, attrs, text);
    };

    const preferences = Object.assign(
        {
            story_layout: 'split',
            view_settings: {},
            feed_font: 'whitney',
            feed_size: 'm',
            density: 'comfortable',
            story_styling: 'sans-serif',
            story_size: 'm',
            story_line_spacing: 'm',
            story_position: 'stretch',
            story_pane_anchor: 'west',
            feed_view_single_story: '0',
            show_content_preview: 'medium',
            image_preview: 'small-right',
            list_style: 'stacked',
            // Distinct non-default presets per area so label routing cannot accidentally pass.
            sd_header: 'longform',
            sd_tsize: 'xl',
            sd_tweight: 'bold',
            sd_meta: 'author',
            sd_tags: 'caps',
            sg_card: 'poster',
            sg_bar: 'none',
            sg_aspect: '16x9',
            sg_size: 'l',
            sg_title: 'bold',
            sg_preview: 'small',
            sg_author: 'off',
            sg_tag: 'off',
            sm_layout: 'broadsheet',
            sm_image: 'top',
            sm_bar: 'none',
            sm_size: 'l',
            st_row: 'minimal',
            st_size: 'm',
            st_title: 'medium',
            st_color: 'dark',
            st_mcolor: 'lighter',
            st_pcolor: 'light',
            st_bar: 'none',
            st_read: 'soft',
        },
        overrides.preferences || {}
    );

    const reader = Object.assign(
        {
            story_layout: 'grid',
            active_feed: 'river:Apple News',
            active_story: null,
            $s: { $taskbar_options: taskbar_el },
            apply_story_styling() {},
            switch_story_layout(layout, force, opts) {
                layout_switches.push({ layout, force: !!force, opts: opts || {} });
                reader.story_layout = layout;
            },
            open_preferences_modal(opts) {
                prefs_opens.push(opts || {});
            },
        },
        overrides.reader || {}
    );

    const local_storage_map = new Map();
    const STYLE_KEY_MAP = {
        split: ['sp', 'spv', 'style_split'],
        titles: ['st', 'stv', 'style_titles'],
        magazine: ['sm', 'smv', 'style_magazine'],
        grid: ['sg', 'sgv', 'style_grid'],
        detail: ['sd', 'sdv', 'style_detail'],
    };

    const context = {
        window: {
            localStorage: {
                getItem: (k) => (local_storage_map.has(k) ? local_storage_map.get(k) : null),
                setItem: (k, v) => local_storage_map.set(k, String(v)),
                removeItem: (k) => local_storage_map.delete(k),
            },
            getComputedStyle() {
                return {
                    getPropertyValue(prop) {
                        if (overrides.computed_props && prop in overrides.computed_props) {
                            return overrides.computed_props[prop];
                        }
                        if (prop === '--st-column-width') return '800px';
                        if (prop === '--sm-max-width') return '800px';
                        if (prop === '--sm-pad-x') return '20px';
                        return '';
                    },
                };
            },
        },
        document: {},
        $,
        gettext: (s) => s,
        interpolate: (fmt, vars) => fmt.replace(/%\((\w+)\)s/g, (_, k) => (vars && k in vars ? vars[k] : '')),
        NEWSBLUR: {
            Globals: { is_premium: true, is_authenticated: true },
            utils: { is_rtl: () => !!overrides.rtl },
            Preferences: preferences,
            assets: {
                third_party_sharing_services: {},
                get_feed(feed_id) {
                    const feeds = overrides.feeds || {};
                    return feeds[String(feed_id)] || null;
                },
                social_feeds: {
                    get(feed_id) {
                        const socials = overrides.social_feeds || {};
                        return socials[String(feed_id)] || null;
                    },
                },
                preference(k, v) {
                    if (arguments.length > 1) preferences[k] = v;
                    return preferences[k];
                },
                save_preferences(changed) {
                    Object.assign(preferences, changed);
                },
                has_layout_override(feed_id) {
                    const entry = preferences.view_settings[String(feed_id)];
                    return !!(entry && entry.l && entry.l !== preferences.story_layout);
                },
                style_override(feed_id, area_name) {
                    const spec = STYLE_KEY_MAP[area_name];
                    const entry = feed_id && spec && preferences.view_settings[String(feed_id)];
                    if (!entry || typeof entry === 'string' || !entry[spec[0]]) return null;
                    return { style: entry[spec[0]], variant: entry[spec[1]] || 'default' };
                },
                set_style_override(feed_id, area_name, style_name, variant_id) {
                    const spec = STYLE_KEY_MAP[area_name];
                    if (!feed_id || !spec) return;
                    const key = String(feed_id);
                    const cur = Object.assign({}, typeof preferences.view_settings[key] === 'string'
                        ? { v: preferences.view_settings[key] }
                        : (preferences.view_settings[key] || {}));
                    cur[spec[0]] = style_name;
                    cur[spec[1]] = variant_id || 'default';
                    preferences.view_settings[key] = cur;
                },
                clear_style_override(feed_id, area_name) {
                    const spec = STYLE_KEY_MAP[area_name];
                    if (!feed_id || !spec) return;
                    context.NEWSBLUR.assets.clear_view_settings(spec[2], null, feed_id);
                },
                clear_view_settings(type, cb, feed_id) {
                    cleared_overrides.push({ type, feed_id });
                    if (feed_id && preferences.view_settings[String(feed_id)]) {
                        const entry = preferences.view_settings[String(feed_id)];
                        if (type === 'layout') delete entry.l;
                        for (const [, spec] of Object.entries(STYLE_KEY_MAP)) {
                            if (type === spec[2] || type === 'style') {
                                delete entry[spec[0]];
                                delete entry[spec[1]];
                            }
                        }
                    }
                    if (cb) cb({ removed: 1, view_settings: preferences.view_settings });
                },
            },
            reader,
            app: {},
            ReaderPopover: {
                extend(proto) {
                    return {
                        prototype: proto,
                        create(opts) {
                            created_popovers.push({ kind: 'AppearancePopover', opts });
                            return { opts };
                        },
                    };
                },
            },
            StoryOptionsPopover: {
                create(opts) {
                    created_popovers.push({ kind: 'StoryOptionsPopover', opts });
                    return { opts };
                },
            },
        },
    };
    context.window = context;

    vm.createContext(context);
    vm.runInContext(underscore_src, context);
    vm.runInContext(appearance_src, context);

    return {
        Appearance: context.NEWSBLUR.Appearance,
        assets: context.NEWSBLUR.assets,
        reader,
        preferences,
        body_classes,
        taskbar_el,
        created_popovers,
        layout_switches,
        cleared_overrides,
        prefs_opens,
    };
}

function make_story({ selected, has_inline_detail = false, has_inline_text = false }) {
    return {
        get(attr) {
            return attr === 'selected' ? selected : undefined;
        },
        story_title_view: {
            story_detail: has_inline_detail ? {} : null,
            text_view: has_inline_text ? {} : null,
        },
    };
}

test('taskbar Style always routes to Story (detail) across all layouts and shows a subtle banner when no story is open', () => {
    const env = load_appearance_env({ reader: { flags: { splash_page_frontmost: false } } });
    assert.equal(typeof env.Appearance.taskbar_area, 'function', 'Appearance.taskbar_area must exist');
    assert.equal(typeof env.Appearance.has_open_story, 'function', 'Appearance.has_open_story must exist');

    for (const layout of ['full', 'split', 'list', 'magazine', 'grid']) {
        env.reader.story_layout = layout;
        env.reader.active_story = null;
        assert.equal(env.Appearance.taskbar_area(), 'detail', `${layout} with no active story`);

        env.reader.active_story = make_story({ selected: false, has_inline_detail: false });
        assert.equal(env.Appearance.taskbar_area(), 'detail', `${layout} with collapsed story`);

        env.reader.active_story = make_story({ selected: true, has_inline_detail: true });
        assert.equal(env.Appearance.taskbar_area(), 'detail', `${layout} with inline detail`);

        env.reader.active_story = make_story({ selected: true, has_inline_text: true });
        assert.equal(env.Appearance.taskbar_area(), 'detail', `${layout} with inline text view`);
    }

    // has_open_story reflects whether a story body is visible to preview Story styles live.
    env.reader.active_feed = 'river:Tech';
    env.assets.stories = { length: 5 };
    env.reader.story_layout = 'list';
    env.reader.active_story = null;
    assert.equal(env.Appearance.has_open_story(), false, 'List with no expanded story has no open story');
    const switched = [];
    const banner_list = env.Appearance.make_no_story_banner({ switch_area: (a) => switched.push(a) });
    assert.ok(banner_list.className.includes('NB-appearance-no-story-banner'));
    const link_btn = banner_list.children.find((c) => c && c.className && c.className.includes('NB-appearance-no-story-link'));
    assert.ok(link_btn, 'List view banner includes quick switch button to Style List');

    env.reader.active_story = make_story({ selected: true, has_inline_detail: true });
    assert.equal(env.Appearance.has_open_story(), true, 'List with expanded inline story has an open story');

    env.reader.story_layout = 'split';
    env.reader.active_story = null;
    assert.equal(env.Appearance.has_open_story(), true, 'Split with loaded stories has stories visible');
    env.reader.flags.splash_page_frontmost = true;
    assert.equal(env.Appearance.has_open_story(), false, 'Dashboard has no open story');
});

test('taskbar Style pill displays the Story preset and open_taskbar_menu always opens StoryOptionsPopover anchored to the taskbar', () => {
    const env = load_appearance_env();
    env.Appearance.choose_preset('detail', 'longform');
    env.Appearance.choose_preset('grid', 'poster');
    env.Appearance.choose_preset('magazine', 'broadsheet');
    const grid_preset = env.Appearance.current_preset('grid');
    const detail_preset = env.Appearance.current_preset('detail');
    assert.ok(grid_preset && detail_preset);
    assert.notEqual(grid_preset.label, detail_preset.label);

    env.reader.story_layout = 'grid';
    env.reader.active_story = null;
    env.Appearance.label_triggers();
    assert.equal(env.taskbar_el.layout_text, 'Grid');
    assert.ok(env.taskbar_el.layout_icon_class.includes('NB-appearance-layout-icon-grid'));
    assert.equal(env.taskbar_el.value_text, detail_preset.label);

    assert.equal(typeof env.Appearance.open_taskbar_menu, 'function', 'Appearance.open_taskbar_menu must exist');
    env.Appearance.open_taskbar_menu(env.taskbar_el);
    assert.equal(env.created_popovers.length, 1);
    assert.equal(env.created_popovers[0].kind, 'StoryOptionsPopover');
    assert.equal(env.created_popovers[0].opts.anchor, env.taskbar_el);
    assert.equal(env.created_popovers[0].opts.offset.left, -166, 'right-aligned taskbar popover tracks anchor width');

    env.reader.story_layout = 'list';
    env.Appearance.label_triggers();
    assert.equal(env.taskbar_el.layout_text, 'List');
    assert.ok(env.taskbar_el.layout_icon_class.includes('NB-appearance-layout-icon-list'));
    assert.equal(env.taskbar_el.value_text, detail_preset.label);
    env.Appearance.open_taskbar_menu(env.taskbar_el);
    assert.equal(env.created_popovers[1].kind, 'StoryOptionsPopover');
    assert.equal(env.created_popovers[1].opts.anchor, env.taskbar_el);
});

test('desktop View switcher includes Full with NewsBlur layout icons and parallel H4 scope bar (revert + promote)', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            view_settings: { 'river:Apple News': { l: 'magazine' } },
        },
        reader: {
            story_layout: 'magazine',
            active_feed: 'river:Apple News',
        },
    });

    const switched = [];
    const popover_stub = {
        switch_area(area, layout) {
            switched.push({ area, layout });
        },
        close(cb) {
            if (cb) cb();
        },
    };

    const $switcher = env.Appearance.make_view_switcher('magazine', popover_stub);
    const options = $switcher.find_all((n) => n.className.includes('NB-appearance-view-option'));
    assert.deepEqual(
        options.map((n) => n.attr('data-view')),
        ['full', 'split', 'list', 'magazine', 'grid']
    );
    for (const opt of options) {
        const view = opt.attr('data-view');
        const icons = opt.find_all((n) => n.className.includes('NB-appearance-layout-icon-' + view));
        assert.equal(icons.length, 1, `missing NB-appearance-layout-icon-${view}`);
    }
    const active = options.filter((n) => n.className.includes('NB-active')).map((n) => n.attr('data-view'));
    assert.deepEqual(active, ['magazine']);

    // Overridden folder shows H4 tinted source bar with self-contained folder name (zero "Only"/"Just"/"Saved for"),
    // "Use as default" promote pill, and circular X revert button.
    const view_bar = $switcher.find_all((n) => n.hasClass('NB-appearance-view-scope-bar'))[0];
    assert.ok(view_bar && view_bar.hasClass('NB-is-override'));
    const name_el = view_bar.find_all((n) => n.hasClass('NB-appearance-h4-name'))[0];
    assert.equal(name_el.text, 'Apple News');
    const promote_btn = view_bar.find_all((n) => n.hasClass('NB-appearance-h4-promote'))[0];
    assert.equal(promote_btn.text, 'Use as default');
    assert.equal(promote_btn.attr('data-action'), 'promote-view');
    const clear_btn = view_bar.find_all((n) => n.hasClass('NB-appearance-h4-clear'))[0];
    assert.equal(clear_btn.attr('aria-label'), 'Revert to default (Split)');

    // Clicking X clears this folder's override and reverts to the global default without re-saving an override.
    $switcher.trigger_delegated('click', '.NB-appearance-h4-clear[data-action="clear-view"]', clear_btn);
    assert.deepEqual(env.cleared_overrides, [{ type: 'layout', feed_id: 'river:Apple News' }]);
    assert.equal(env.layout_switches[0].layout, 'split');
    assert.equal(env.layout_switches[0].opts.skip_save, true);
    assert.deepEqual(switched[0], { area: 'split', layout: 'split' });
    assert.equal(view_bar.hasClass('NB-is-global'), true);
    assert.equal(view_bar.find_all((n) => n.hasClass('NB-appearance-h4-name'))[0].text, 'All feeds (Split)');
    assert.equal(view_bar.find_all((n) => n.hasClass('NB-appearance-h4-hint'))[0].text, 'Saves per folder');

    // Choosing Full from Story titles routes the popover to Story (detail).
    const full_btn = options.find((n) => n.attr('data-view') === 'full');
    $switcher.trigger_delegated('click', '.NB-appearance-view-option', full_btn);
    assert.equal(env.layout_switches[1].layout, 'full');
    assert.deepEqual(switched[1], { area: 'detail', layout: 'full' });

    // Promoting an overridden layout updates global story_layout, clears this folder's override,
    // and returns the H4 View bar cleanly to the neutral "All feeds (Grid)" slot.
    env.preferences.view_settings['river:Apple News'] = { l: 'grid' };
    env.reader.story_layout = 'grid';
    const $grid_switcher = env.Appearance.make_view_switcher('grid', popover_stub);
    const grid_bar = $grid_switcher.find_all((n) => n.hasClass('NB-appearance-view-scope-bar'))[0];
    assert.equal(grid_bar.hasClass('NB-is-override'), true);
    const grid_promote = grid_bar.find_all((n) => n.hasClass('NB-appearance-h4-promote'))[0];
    $grid_switcher.trigger_delegated('click', '.NB-appearance-h4-promote[data-action="promote-view"]', grid_promote);
    assert.equal(env.preferences.story_layout, 'grid');
    assert.equal(env.preferences.view_settings['river:Apple News'].l, undefined);
    assert.equal(grid_bar.hasClass('NB-is-global'), true);
    assert.equal(grid_bar.find_all((n) => n.hasClass('NB-appearance-h4-name'))[0].text, 'All feeds (Grid)');
    assert.equal(grid_bar.find_all((n) => n.hasClass('NB-appearance-h4-hint'))[0].text, 'Saves per folder');
});

test('auto-override H4 Styles bar: auto-overrides on style/variant pick, clears on global match or X, promotes to default, and preserves baseline-delta Customize', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            view_settings: {},
            sd_header: 'standard',
            sd_variant: 'default',
            sd_tags: 'pill',
            sd_tint: 'none',
            st_row: 'standard',
            st_variant: 'default',
            st_title: 'bold',
            st_read: 'dim',
            st_bar: 'inset',
            sm_layout: 'standard',
            sm_variant: 'default',
            sm_bar: 'inset',
            sm_image: 'right',
            sg_card: 'standard',
            sg_variant: 'default',
            sg_bar: 'inset',
            sg_read: 'dim',
        },
        reader: {
            story_layout: 'split',
            active_feed: 'river:Cooking',
        },
    });

    // Global Detail is Standard (No tint). Old segmented toggle is completely gone; H4 slot starts neutral.
    const detail_tint = env.Appearance.settings('detail').find((s) => s.pref === 'sd_tint');
    assert.equal(env.Appearance.value(detail_tint), 'none');

    const menu = env.Appearance.attach({ append() {} }, 'detail');
    assert.equal(menu.find_all((n) => n.hasClass('NB-appearance-scope-toggle')).length, 0);
    const style_bar = menu.find_all((n) => n.hasClass('NB-appearance-style-scope-bar'))[0];
    const styles_body = menu.find_all((n) => n.hasClass('NB-appearance-styles-body'))[0];
    assert.ok(style_bar && style_bar.hasClass('NB-is-global'));
    assert.equal(styles_body.hasClass('NB-is-override'), false);
    assert.equal(style_bar.find_all((n) => n.hasClass('NB-appearance-h4-name'))[0].text, 'All Stories (Standard)');
    assert.equal(style_bar.find_all((n) => n.hasClass('NB-appearance-h4-hint'))[0].text, 'Saves per folder');

    // Picking Poster auto-overrides Cooking without touching global sd_header, illuminates H4 bar + left spine,
    // shows global default tick on Standard chip, and inherits Poster's Dark tint baseline!
    const poster_chip = menu.find_all((n) => n.attr('data-style') === 'poster')[0];
    menu.trigger_delegated('click', '.NB-appearance-preset', poster_chip);
    assert.equal(env.Appearance.current_style('detail').name, 'poster');
    assert.equal(env.preferences.sd_header, 'standard', 'auto-override must not overwrite global sd_header');
    assert.deepEqual(env.preferences.view_settings['river:Cooking'], { sd: 'poster', sdv: 'default' });
    assert.equal(env.Appearance.value(detail_tint), 'dark', 'overridden Poster must inherit Poster Dark tint baseline');
    assert.equal(env.Appearance.is_modified('detail'), false);
    assert.equal(style_bar.hasClass('NB-is-override'), true);
    assert.equal(styles_body.hasClass('NB-is-override'), true);
    assert.equal(style_bar.find_all((n) => n.hasClass('NB-appearance-h4-name'))[0].text, 'Cooking');
    assert.equal(style_bar.find_all((n) => n.hasClass('NB-appearance-h4-promote'))[0].text, 'Use as default for Stories');
    assert.equal(style_bar.find_all((n) => n.hasClass('NB-appearance-h4-clear'))[0].attr('aria-label'), 'Revert to default (Standard)');
    const standard_chip = menu.find_all((n) => n.attr('data-style') === 'standard')[0];
    assert.equal(standard_chip.hasClass('NB-appearance-global-default'), true);

    // Tapping No tint (equals global Standard default) pins Customize so it takes immediate effect and never sticks.
    env.Appearance.change('detail', 'sd_tint', 'none');
    assert.equal(env.Appearance.value(detail_tint), 'none');
    assert.equal(env.Appearance.is_modified('detail'), true);

    // Inline Reset restores Poster's Dark tint while preserving the Cooking Poster override.
    env.Appearance.reset_style('detail');
    assert.equal(env.Appearance.current_style('detail').name, 'poster');
    assert.equal(env.Appearance.value(detail_tint), 'dark');
    assert.equal(env.Appearance.is_modified('detail'), false);

    // Switching to another feed sees Global Standard untouched.
    env.reader.active_feed = '42';
    assert.equal(env.Appearance.current_style('detail').name, 'standard');
    assert.equal(env.Appearance.value(detail_tint), 'none');

    // Back on Cooking, tapping Standard (matching global) auto-clears the override cleanly!
    env.reader.active_feed = 'river:Cooking';
    menu.trigger_delegated('click', '.NB-appearance-preset', standard_chip);
    assert.equal(env.Appearance.active_style_override('detail'), null);
    assert.equal(env.Appearance.current_style('detail').name, 'standard');
    assert.equal(style_bar.hasClass('NB-is-global'), true);
    assert.equal(styles_body.hasClass('NB-is-override'), false);

    // Choosing a non-default variant on the global style auto-overrides, and choosing the global variant auto-clears!
    env.Appearance.choose_variant('detail', 'band');
    assert.deepEqual(env.Appearance.active_style_override('detail').variant.id, 'band');
    assert.equal(env.preferences.sd_variant, 'default', 'auto-override on variant must not mutate global sd_variant');
    env.Appearance.choose_variant('detail', 'default');
    assert.equal(env.Appearance.active_style_override('detail'), null);

    // Clicking X clears an active override and reverts live to global Standard.
    menu.trigger_delegated('click', '.NB-appearance-preset', poster_chip);
    assert.equal(style_bar.hasClass('NB-is-override'), true);
    const clear_style_btn = style_bar.find_all((n) => n.hasClass('NB-appearance-h4-clear'))[0];
    menu.trigger_delegated('click', '.NB-appearance-h4-clear[data-action="clear-style"]', clear_style_btn);
    assert.equal(env.Appearance.active_style_override('detail'), null);
    assert.equal(env.Appearance.current_style('detail').name, 'standard');
    assert.equal(style_bar.hasClass('NB-is-global'), true);
    assert.equal(styles_body.hasClass('NB-is-override'), false);

    // Clicking "Use as default for Stories" promotes Poster + Dark tint to global and clears Cooking's override!
    menu.trigger_delegated('click', '.NB-appearance-preset', poster_chip);
    const promote_style_btn = style_bar.find_all((n) => n.hasClass('NB-appearance-h4-promote'))[0];
    menu.trigger_delegated('click', '.NB-appearance-h4-promote[data-action="promote-style"]', promote_style_btn);
    assert.equal(env.preferences.sd_header, 'poster');
    assert.equal(env.preferences.sd_tint, 'dark');
    assert.equal(env.Appearance.active_style_override('detail'), null);
    assert.equal(style_bar.hasClass('NB-is-global'), true);
    assert.equal(style_bar.find_all((n) => n.hasClass('NB-appearance-h4-name'))[0].text, 'All Stories (Poster)');

    // Verify exact promote button copy across Split, List, Magazine, and Grid as well.
    for (const [area, style_id, expected_heading, expected_promote, expected_all] of [
        ['split', 'wire', 'Split Styles', 'Use as default for Split', 'All Split views (Wire)'],
        ['titles', 'wire', 'List Styles', 'Use as default for List', 'All List views (Wire)'],
        ['magazine', 'quiet', 'Magazine Styles', 'Use as default for Magazine', 'All Magazine views (Quiet Essay)'],
        ['grid', 'cover', 'Grid Styles', 'Use as default for Grid', 'All Grid views (Cover)'],
    ]) {
        const area_menu = env.Appearance.attach({ append() {} }, area);
        const heading_el = area_menu.find_all((n) => n.hasClass('NB-appearance-styles-title'))[0];
        assert.equal(heading_el.text, expected_heading);
        const chip = area_menu.find_all((n) => n.attr('data-style') === style_id)[0];
        area_menu.trigger_delegated('click', '.NB-appearance-preset', chip);
        const bar = area_menu.find_all((n) => n.hasClass('NB-appearance-style-scope-bar'))[0];
        const promote = bar.find_all((n) => n.hasClass('NB-appearance-h4-promote'))[0];
        assert.equal(promote.text, expected_promote);
        area_menu.trigger_delegated('click', '.NB-appearance-h4-promote[data-action="promote-style"]', promote);
        assert.equal(env.Appearance.active_style_override(area), null);
        assert.equal(bar.find_all((n) => n.hasClass('NB-appearance-h4-name'))[0].text, expected_all);
    }

    // Wire and Quiet styles default read stories dimming to 'dim' (never 'weight'/Full).
    assert.equal(env.preferences.ss_read, 'dim');
    assert.equal(env.preferences.st_read, 'dim');
    assert.equal(env.preferences.sm_read, 'dim');
});

test('active_scope enriches feed favicon + safe accent color, social photo, folder, and special views', () => {
    const env = load_appearance_env({
        feeds: {
            '101': {
                get(k) {
                    return { feed_title: 'Kitchn | Inspiring cooks, nourishing homes', favicon_color: 'd4a017' }[k];
                },
                favicon_url() {
                    return '/rss_feeds/icon/101';
                },
            },
            '102': {
                get(k) {
                    return { feed_title: 'Pale White Site', favicon_color: '#fafafa' }[k];
                },
                favicon_url() {
                    return '/rss_feeds/icon/102';
                },
            },
            '103': {
                get(k) {
                    return { feed_title: 'Near Black Site', favicon_color: '090909' }[k];
                },
                favicon_url() {
                    return '/rss_feeds/icon/103';
                },
            },
        },
        social_feeds: {
            'social:7': {
                get(k) {
                    return { feed_title: 'Sam Clay', photo_url: 'https://example.com/sam.png' }[k];
                },
            },
        },
        reader: { active_feed: '101' },
    });

    assert.deepEqual(JSON.parse(JSON.stringify(env.Appearance.active_scope('titles'))), {
        feed_id: '101',
        name: 'Kitchn | Inspiring cooks, nourishing homes',
        kind: 'feed',
        favicon_url: '/rss_feeds/icon/101',
        color: '#d4a017',
    });

    env.reader.active_feed = '102';
    assert.equal(env.Appearance.active_scope('titles').color, '#4c73d6', 'overly pale white falls back to #4c73d6');

    env.reader.active_feed = '103';
    assert.equal(env.Appearance.active_scope('titles').color, '#4c73d6', 'near-black falls back to #4c73d6');

    env.reader.active_feed = 'social:7';
    assert.deepEqual(JSON.parse(JSON.stringify(env.Appearance.active_scope('detail'))), {
        feed_id: 'social:7',
        name: 'Sam Clay',
        kind: 'feed',
        favicon_url: 'https://example.com/sam.png',
        color: '#4c73d6',
    });

    env.reader.active_feed = 'river:Code';
    assert.deepEqual(JSON.parse(JSON.stringify(env.Appearance.active_scope('titles'))), {
        feed_id: 'river:Code',
        name: 'Code',
        kind: 'folder',
        favicon_url: null,
        color: '#4c73d6',
    });

    env.reader.active_feed = 'starred';
    assert.deepEqual(JSON.parse(JSON.stringify(env.Appearance.active_scope('grid'))), {
        feed_id: 'starred',
        name: 'Saved',
        kind: 'view',
        favicon_url: null,
        color: '#3b8a66',
    });

    assert.equal(env.Appearance.active_scope('feeds'), null);

    // When active_scope is null (no active feed) or area is feeds, choose_style / choose_variant mutate global directly.
    env.reader.active_feed = null;
    env.Appearance.choose_style('titles', 'gazette');
    assert.equal(env.preferences.st_row, 'gazette');
    env.Appearance.choose_variant('titles', 'front-page');
    assert.equal(env.preferences.st_variant, 'front-page');
    env.Appearance.choose_style('feeds', 'cards');
    assert.equal(env.preferences.fl_list, 'cards');
});

test('magazine Column setting offers left, center, right, wide and survives preset switches', () => {
    const env = load_appearance_env({ preferences: { sm_width: 'narrow' } });
    const column_setting = env.Appearance.settings('magazine').find((s) => s.pref === 'sm_column');
    assert.ok(column_setting, 'magazine sm_column setting must exist');
    assert.deepEqual(Array.from(column_setting.values), ['left', 'center', 'right', 'wide']);
    assert.equal(column_setting.def, 'center');
    assert.equal(column_setting.keep_on_preset, true);
    assert.equal(
        env.Appearance.settings('magazine').find((s) => s.pref === 'sm_width'),
        undefined,
        'web magazine menu should replace sm_width with sm_column'
    );

    // Changing column alignment keeps the active style unmodified and survives style switches.
    env.Appearance.choose_style('magazine', 'broadsheet');
    for (const col of ['left', 'center', 'right', 'wide']) {
        env.Appearance.change('magazine', 'sm_column', col);
        assert.equal(env.preferences.sm_column, col);
        assert.equal(env.Appearance.current_style('magazine')?.name, 'broadsheet');
        assert.equal(env.Appearance.is_modified('magazine'), false);
    }
    // Legacy 'showcase' normalizes to Standard + Top hero variant while preserving sm_column.
    env.Appearance.choose_preset('magazine', 'showcase');
    assert.equal(env.preferences.sm_column, 'wide');
    assert.equal(env.Appearance.current_style('magazine')?.name, 'standard');
    assert.equal(env.Appearance.current_variant('magazine')?.id, 'top-hero');
    assert.equal(env.preferences.sm_width, 'narrow', 'style switch must not overwrite legacy/native sm_width');
});

test('story Feed bar options are preset-owned across all 17 Story styles, honor legacy sd_sticky=off, and collapse sub-rows when Off', () => {
    // Legacy user who had sd_sticky=off without sd_bar set must stay Off until switching styles.
    const legacy_env = load_appearance_env({ preferences: { sd_header: 'standard', sd_sticky: 'off' } });
    const legacy_bar = legacy_env.Appearance.settings('detail').find((s) => s.pref === 'sd_bar');
    assert.ok(legacy_bar, 'detail sd_bar setting must exist');
    assert.equal(legacy_env.Appearance.value(legacy_bar), 'off');
    legacy_env.Appearance.apply();
    assert.ok(legacy_env.body_classes.has('NB-sd-bar-off'));
    assert.ok(legacy_env.body_classes.has('NB-sd-sticky-off'));

    // Switching presets globally adopts each preset's curated Feed bar defaults and mirrors sd_sticky.
    const env = load_appearance_env({
        preferences: { sd_header: 'band', sd_tsize: 'l', sd_tags: 'pill' },
        reader: { active_feed: null },
    });
    env.Appearance.choose_preset('detail', 'band');
    assert.equal(env.Appearance.current_style('detail')?.name, 'standard');
    assert.equal(env.Appearance.current_variant('detail')?.id, 'band');
    assert.equal(env.preferences.sd_bar, 'top');
    assert.equal(env.preferences.sd_bar_color, 'rich');
    assert.equal(env.preferences.sd_bar_size, 'tall');
    assert.equal(env.preferences.sd_bar_date, 'on');
    assert.equal(env.preferences.sd_sticky, 'on');

    env.Appearance.choose_variant('detail', 'default');
    assert.equal(env.preferences.sd_bar_size, 'slim');
    assert.equal(env.preferences.sd_bar_date, 'off');

    // Every one of the 17 Story styles has valid curated Feed bar defaults and stays unmodified on select.
    const expected_modes = {
        standard: 'top',
        reader: 'scroll',
        byline: 'scroll',
        quiet: 'scroll',
        terminal: 'top',
        gazette: 'scroll',
        section: 'top',
        margin: 'scroll',
        dateline: 'top',
        dossier: 'scroll',
        tinted: 'top',
        poster: 'scroll',
        spine: 'top',
        cover: 'scroll',
        card: 'top',
        splithero: 'scroll',
        overlap: 'scroll',
    };
    for (const style of env.Appearance.areas().detail.styles) {
        env.Appearance.choose_style('detail', style.name);
        assert.equal(env.preferences.sd_bar, expected_modes[style.name], `style ${style.name} default sd_bar`);
        assert.equal(env.preferences.sd_bar_icon, 'on', `style ${style.name} default sd_bar_icon`);
        assert.ok(['soft', 'medium', 'rich', 'dark'].includes(env.preferences.sd_bar_color), `style ${style.name} sd_bar_color`);
        assert.ok(['slim', 'regular', 'tall'].includes(env.preferences.sd_bar_size), `style ${style.name} sd_bar_size`);
        assert.equal(env.Appearance.is_modified('detail'), false, `selecting ${style.name} must not mark Modified`);
    }

    // Reader: Compact ledger switches from On scroll (Clean hairline) to Top + Slim + Date.
    env.Appearance.choose_style('detail', 'reader');
    assert.equal(env.preferences.sd_bar, 'scroll');
    env.Appearance.choose_variant('detail', 'ledger');
    assert.equal(env.preferences.sd_bar, 'top');
    assert.equal(env.preferences.sd_bar_size, 'slim');
    assert.equal(env.preferences.sd_bar_date, 'on');

    // Turning Feed bar Off mirrors sd_sticky=off, marks preset Modified, and Reset restores preset baseline.
    env.Appearance.choose_style('detail', 'gazette');
    env.Appearance.change('detail', 'sd_bar', 'off');
    env.Appearance.apply();
    assert.equal(env.preferences.sd_bar, 'off');
    assert.equal(env.preferences.sd_sticky, 'off');
    assert.equal(env.Appearance.is_modified('detail'), true);
    assert.ok(env.body_classes.has('NB-sd-bar-off'));
    assert.ok(env.body_classes.has('NB-sd-sticky-off'));

    // Contextual Feed bar row visibility: non-Standard styles collapse Color/Height/Show when Off; Standard keeps them.
    const host = { append() {}, children: [] };
    const $root = env.Appearance.attach(host, 'detail');
    env.Appearance.mark($root, 'detail');
    assert.equal($root.find('.NB-appearance-control-sd_bar_color').get(0).visible, false);
    assert.equal($root.find('.NB-appearance-control-sd_bar_size').get(0).visible, false);
    assert.equal($root.find('.NB-appearance-control-sd_bar_show').get(0).visible, false);

    env.Appearance.reset_style('detail');
    env.Appearance.mark($root, 'detail');
    assert.equal(env.preferences.sd_bar, 'scroll');
    assert.equal(env.preferences.sd_sticky, 'on');
    assert.equal($root.find('.NB-appearance-control-sd_bar_color').get(0).visible, true);
    assert.equal($root.find('.NB-appearance-control-sd_bar_size').get(0).visible, true);
    assert.equal($root.find('.NB-appearance-control-sd_bar_show').get(0).visible, true);
    assert.equal($root.find('.NB-appearance-toggle-sd_bar_title').get(0).visible, true);

    env.Appearance.choose_style('detail', 'standard');
    env.Appearance.change('detail', 'sd_bar', 'off');
    env.Appearance.mark($root, 'detail');
    assert.equal($root.find('.NB-appearance-control-sd_bar_color').get(0).visible, true, 'Standard keeps bar color when non-sticky');
    assert.equal($root.find('.NB-appearance-control-sd_bar_size').get(0).visible, true, 'Standard keeps bar height when non-sticky');
    assert.equal($root.find('.NB-appearance-control-sd_bar_show').get(0).visible, true, 'Standard keeps bar show chips when non-sticky');
    assert.equal($root.find('.NB-appearance-toggle-sd_bar_title').get(0).visible, false, 'Story title on scroll hides when sticky is Off');

    // Per-feed Story style override adopts that preset's Feed bar baseline even after tweaking a previous preset's Feed bar.
    const scoped = load_appearance_env({
        preferences: { sd_header: 'standard', sd_variant: 'default', sd_bar: 'top', sd_bar_color: 'rich', sd_bar_size: 'slim', sd_bar_date: 'off' },
        reader: { active_feed: '42' },
    });
    scoped.Appearance.choose_style('detail', 'gazette');
    assert.equal(scoped.Appearance.effective_pref('sd_bar', 'detail'), 'scroll');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_color', 'detail'), 'soft');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_date', 'detail'), 'on');

    // Tweaking Gazette's Feed bar applies immediately on Gazette, but switching to Overlap or Cover
    // must unpin Feed bar keys so each preset owns its own Feed bar defaults!
    scoped.Appearance.change('detail', 'sd_bar_color', 'dark');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_color', 'detail'), 'dark');
    scoped.Appearance.choose_style('detail', 'overlap');
    assert.equal(scoped.Appearance.effective_pref('sd_bar', 'detail'), 'scroll');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_color', 'detail'), 'rich');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_date', 'detail'), 'off');

    scoped.Appearance.choose_style('detail', 'cover');
    assert.equal(scoped.Appearance.effective_pref('sd_bar', 'detail'), 'scroll');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_color', 'detail'), 'dark');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_size', 'detail'), 'tall');

    // Switching back to global Standard restores Standard's curated Feed bar defaults cleanly.
    scoped.Appearance.choose_style('detail', 'standard');
    assert.equal(scoped.Appearance.effective_pref('sd_bar', 'detail'), 'top');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_color', 'detail'), 'rich');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_size', 'detail'), 'slim');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_date', 'detail'), 'off');

    // Standard: Flat band vs Classic gradient variants flip Feed bar size and date cleanly in scoped views too.
    scoped.Appearance.choose_variant('detail', 'band');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_size', 'detail'), 'tall');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_date', 'detail'), 'on');
    scoped.Appearance.choose_variant('detail', 'default');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_size', 'detail'), 'slim');
    assert.equal(scoped.Appearance.effective_pref('sd_bar_date', 'detail'), 'off');

    // Standard never places its feedbar underneath the header (On scroll coerces to Top and hides its chip).
    const standard_scroll = load_appearance_env({
        preferences: { sd_header: 'overlap', sd_bar: 'scroll' },
        reader: { active_feed: 'river:Hardware' },
    });
    standard_scroll.Appearance.change('detail', 'sd_bar', 'scroll');
    standard_scroll.Appearance.choose_style('detail', 'standard');
    assert.equal(standard_scroll.Appearance.effective_pref('sd_bar', 'detail'), 'top', 'Standard must coerce pinned On scroll to Top');
    const std_host = { append() {}, children: [] };
    const $std_root = standard_scroll.Appearance.attach(std_host, 'detail');
    standard_scroll.Appearance.mark($std_root, 'detail');
    const bar_options = $std_root.find('.NB-appearance-option[data-pref]').each ? [] : [];
    $std_root.find('.NB-appearance-option[data-pref]').each(function () {
        if (this.attr('data-pref') === 'sd_bar') bar_options.push({ v: this.attr('data-value'), visible: this.visible });
    });
    assert.equal(bar_options.find((o) => o.v === 'scroll').visible, false, 'On scroll option must hide for Standard');
});

test('story Image size defaults to 100%, toggles body classes cleanly, and persists across presets and resets', () => {
    const env = load_appearance_env({
        preferences: { sd_header: 'standard', sd_variant: 'default' },
        reader: { active_feed: null },
    });
    env.Appearance.choose_style('detail', 'standard');

    // Story style groups separate Customize Header from Customize Story cleanly.
    const detail_groups = env.Appearance.areas().detail.groups;
    assert.deepEqual(
        Array.from(detail_groups, (g) => g.title),
        ['Customize Header', 'Customize Story', 'Feed bar', 'Actions', 'Split layout']
    );
    assert.deepEqual(
        Array.from(detail_groups[0].controls, (c) => c.label),
        ['Show', 'Tags', 'Title', 'Header pad', 'Tint']
    );
    assert.deepEqual(
        Array.from(detail_groups[1].controls, (c) => c.label),
        ['Text size', 'Line space', 'Image size', 'Font', 'Show', 'Position']
    );

    const image_setting = env.Appearance.settings('detail').find((s) => s.pref === 'sd_image_scale');
    assert.ok(image_setting, 'detail sd_image_scale setting must exist');
    assert.deepEqual(Array.from(image_setting.values), ['25', '50', '75', '100']);
    assert.equal(image_setting.def, '100');
    assert.equal(image_setting.keep_on_preset, true);
    assert.equal(env.Appearance.value(image_setting), '100');

    env.Appearance.apply();
    assert.ok(env.body_classes.has('NB-sd-image_scale-100'));
    assert.ok(!env.body_classes.has('NB-sd-image_scale-50'));

    for (const step of ['75', '50', '25', '100']) {
        env.Appearance.change('detail', 'sd_image_scale', step);
        env.Appearance.apply();
        assert.equal(env.preferences.sd_image_scale, step);
        assert.equal(env.Appearance.is_modified('detail'), false, 'Image size is keep_on_preset and must not mark Modified');
        for (const other of ['25', '50', '75', '100']) {
            assert.equal(
                env.body_classes.has(`NB-sd-image_scale-${other}`),
                other === step,
                `only NB-sd-image_scale-${step} should be active`
            );
        }
    }

    // Persists across style switches, variant switches, style resets, and per-feed overrides.
    env.Appearance.change('detail', 'sd_image_scale', '50');
    env.Appearance.choose_style('detail', 'overlap');
    assert.equal(env.preferences.sd_image_scale, '50');
    env.Appearance.choose_variant('detail', 'no-pill');
    assert.equal(env.preferences.sd_image_scale, '50');
    env.Appearance.reset_style('detail');
    assert.equal(env.preferences.sd_image_scale, '50');

    const scoped = load_appearance_env({
        preferences: { sd_header: 'standard', sd_image_scale: 50 },
        reader: { active_feed: '3281' },
    });
    scoped.Appearance.choose_style('detail', 'cover');
    assert.equal(scoped.Appearance.effective_pref('sd_image_scale', 'detail'), '50', 'numeric stored value must resolve cleanly across scoped styles');
    scoped.Appearance.apply();
    assert.ok(scoped.body_classes.has('NB-sd-image_scale-50'));
});

test('sticky Style selection, Per-Style Variants, inline Reset, and 5-step Density work across all 5 areas', () => {
    const env = load_appearance_env({
        preferences: {
            st_row: 'standard',
            st_variant: 'default',
            st_bar: 'inset',
            st_title: 'bold',
            st_read: 'dim',
        },
        reader: { story_layout: 'split', active_feed: 'river:Tech' },
    });

    // Exact approved style counts (15 feeds, 16 split, 16 list, 16 magazine, 15 grid, 17 detail).
    assert.equal(env.Appearance.areas().feeds.styles.length, 15);
    assert.equal(env.Appearance.areas().split.styles.length, 16);
    assert.equal(env.Appearance.areas().titles.styles.length, 16);
    assert.equal(env.Appearance.areas().magazine.styles.length, 16);
    assert.equal(env.Appearance.areas().grid.styles.length, 15);
    assert.equal(env.Appearance.areas().detail.styles.length, 17);

    // Choose Duplex on titles, switch Variant to img-right -> still unmodified!
    env.Appearance.choose_style('titles', 'duplex');
    assert.equal(env.Appearance.current_style('titles').name, 'duplex');
    assert.equal(env.Appearance.is_modified('titles'), false);
    env.Appearance.choose_variant('titles', 'img-right');
    assert.equal(env.Appearance.current_variant('titles').id, 'img-right');
    assert.equal(env.Appearance.is_modified('titles'), false);

    // Tweak 5-step Density to airy -> Style STAYS Duplex, is_modified becomes true, inline reset visible.
    const menu = env.Appearance.attach({ append() {} }, 'titles');
    env.Appearance.change('titles', 'story_title_density', 'airy');
    env.Appearance.mark(menu, 'titles');
    assert.equal(env.Appearance.current_style('titles').name, 'duplex');
    assert.equal(env.Appearance.is_modified('titles'), true);
    const reset_btn = menu.find('.NB-appearance-inline-reset').get(0);
    assert.equal(reset_btn.hasClass('NB-hidden'), false);
    const duplex_chip = menu.find_all((n) => n.attr('data-style') === 'duplex')[0];
    assert.equal(duplex_chip.hasClass('NB-active'), true);
    assert.equal(duplex_chip.hasClass('NB-modified'), true);

    // Clicking inline Reset restores Duplex defaults while preserving active variant (img-right) and feed_font.
    env.Appearance.change('titles', 'feed_font', 'gotham');
    env.Appearance.reset_style('titles');
    env.Appearance.mark(menu, 'titles');
    assert.equal(env.Appearance.is_modified('titles'), false);
    assert.equal(env.preferences.story_title_density, 'comfortable');
    assert.equal(env.Appearance.current_variant('titles').id, 'img-right');
    assert.equal(env.preferences.feed_font, 'gotham');
    assert.equal(reset_btn.hasClass('NB-hidden'), true);
});

test('the last action can be hidden and restored without resetting At rest', () => {
    const env = load_appearance_env({ preferences: { sd_actionrest: 'full' } });
    const menu = env.Appearance.attach({ append() {} }, 'detail');
    const rest = menu.find('.NB-appearance-control-sd_actionrest').get(0);
    env.Appearance.change('detail', 'show_sideoption_listen', 'off');
    env.Appearance.mark(menu, 'detail');
    assert.equal(rest.visible, false);
    env.body_classes.add('NB-pref-manual-read');
    env.Appearance.mark(menu, 'detail');
    assert.equal(rest.visible, true, 'Mark Read still uses the action style');
    env.body_classes.delete('NB-pref-manual-read');
    env.Appearance.change('detail', 'show_sideoption_email', 'on');
    env.Appearance.mark(menu, 'detail');
    assert.equal(rest.visible, true);
    const active = rest.find_all((n) => n.hasClass('NB-active'));
    assert.deepEqual(active.map((n) => n.attr('data-value')), ['full']);
});

test('legacy style aliases normalize cleanly across all five areas', () => {
    const env = load_appearance_env();
    assert.equal(env.Appearance.resolve_style_and_variant('feeds', 'rounded', '').variant.id, 'round');
    assert.equal(env.Appearance.resolve_style_and_variant('titles', 'front', '').style.name, 'gazette');
    assert.equal(env.Appearance.resolve_style_and_variant('titles', 'front', '').variant.id, 'front-page');
    assert.equal(env.Appearance.resolve_style_and_variant('titles', 'banner', '').style.name, 'card');
    assert.equal(env.Appearance.resolve_style_and_variant('titles', 'banner', '').variant.id, 'banner');
    assert.equal(env.Appearance.resolve_style_and_variant('magazine', 'sunday', '').style.name, 'broadsheet');
    assert.equal(env.Appearance.resolve_style_and_variant('magazine', 'sunday', '').variant.id, 'sunday');
    assert.equal(env.Appearance.resolve_style_and_variant('grid', 'top_rail', '').style.name, 'standard');
    assert.equal(env.Appearance.resolve_style_and_variant('grid', 'top_rail', '').variant.id, 'top-rail');
    assert.equal(env.Appearance.resolve_style_and_variant('grid', 'gallery', '').style.name, 'framed');
    assert.equal(env.Appearance.resolve_style_and_variant('grid', 'gallery', '').variant.id, 'gallery-mat');
    assert.equal(env.Appearance.resolve_style_and_variant('detail', 'night', '').style.name, 'poster');
    assert.equal(env.Appearance.resolve_style_and_variant('detail', 'night', '').variant.id, 'night');
});

test('the phone Grid falls back to two columns without replacing the desktop selection', () => {
    const env = load_appearance_env({ preferences: { sg_cols: 4 } });
    const menu = env.Appearance.attach({ append() {} }, 'grid');
    const columns = menu.find_all((n) => n.attr('data-pref') === 'sg_cols');
    function active() {
        env.Appearance.mark(menu, 'grid');
        return columns.filter((n) => n.hasClass('NB-active')).map((n) => n.attr('data-value'));
    }

    env.body_classes.add('NB-mobile');
    assert.deepEqual(active(), ['2']);
    assert.equal(env.preferences.sg_cols, 4);
    env.body_classes.delete('NB-mobile');
    assert.deepEqual(active(), ['4']);
});

test('Magazine Image Hide/Show restores the active Style + Variant placement', () => {
    const env = load_appearance_env();
    env.Appearance.choose_style('magazine', 'standard', 'photo-left');
    assert.equal(env.Appearance.effective_pref('sm_image', 'magazine'), 'left');
    const menu = env.Appearance.attach({ append() {} }, 'magazine');
    const hide_opt = menu.find_all((n) => n.attr('data-virtual') === 'sm_image_toggle' && n.attr('data-value') === 'none')[0];
    const show_opt = menu.find_all((n) => n.attr('data-virtual') === 'sm_image_toggle' && n.attr('data-value') === 'show')[0];
    menu.trigger_delegated('click', '.NB-appearance-option[data-virtual]', hide_opt);
    assert.equal(env.preferences.sm_image, 'none');
    assert.equal(env.Appearance.is_modified('magazine'), true);
    menu.trigger_delegated('click', '.NB-appearance-option[data-virtual]', show_opt);
    assert.equal(env.preferences.sm_image, 'left');
    assert.equal(env.Appearance.is_modified('magazine'), false);
});

test('Detail Tags spectrum hides and restores tags cleanly', () => {
    const env = load_appearance_env();
    env.Appearance.choose_style('detail', 'standard');
    const menu = env.Appearance.attach({ append() {} }, 'detail');
    const hide_opt = menu.find_all((n) => n.attr('data-virtual') === 'sd_tags_tier' && n.attr('data-value') === 'off')[0];
    const hash_opt = menu.find_all((n) => n.attr('data-virtual') === 'sd_tags_tier' && n.attr('data-value') === 'hash')[0];
    menu.trigger_delegated('click', '.NB-appearance-option[data-virtual]', hide_opt);
    assert.equal(env.preferences.sd_showtags, 'off');
    assert.equal(env.Appearance.is_modified('detail'), true);
    menu.trigger_delegated('click', '.NB-appearance-option[data-virtual]', hash_opt);
    assert.equal(env.preferences.sd_showtags, 'on');
    assert.equal(env.preferences.sd_tags, 'hash');
});

test('legacy st_title=larger falls back to bold + xl when st_size is unset and pins xl on weight change', () => {
    const base_html = fs.readFileSync(path.join(root, 'templates/base.html'), 'utf8');
    assert.ok(
        !/'st_size'\s*:/.test(base_html),
        'templates/base.html must not default st_size so legacy st_title=larger fallback can run'
    );

    const env = load_appearance_env({ preferences: { st_title: 'larger', st_size: undefined } });
    const title_setting = env.Appearance.settings('titles').find((s) => s.pref === 'st_title');
    const size_setting = env.Appearance.settings('titles').find((s) => s.pref === 'st_size');
    assert.equal(env.Appearance.value(title_setting), 'bold');
    assert.equal(env.Appearance.value(size_setting), 'xl');

    env.Appearance.change('titles', 'st_title', 'medium');
    assert.equal(env.preferences.st_title, 'medium');
    assert.equal(env.preferences.st_size, 'xl', 'changing legacy st_title=larger must pin st_size=xl');
});

test('Split and List have completely disjoint preferences, independent global Style/Variant/Customize controls, and Position only in Split', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            feed_font: 'whitney',
            feed_size: 'm',
            density: 'comfortable',
            st_row: 'standard',
            st_variant: 'default',
            st_title: 'bold',
            st_bar: 'inset',
            st_read: 'dim',
            st_size: 'm',
            st_color: 'black',
            st_mcolor: 'light',
            st_pcolor: 'gray',
            show_content_preview: 'medium',
            image_preview: 'small-right',
            list_style: 'stacked',
        },
        reader: { story_layout: 'split', active_feed: null },
    });

    // Zero shared preference keys between split and titles so nothing leaks accidentally.
    const split_prefs = new Set(env.Appearance.settings('split').map((s) => s.pref));
    const titles_prefs = new Set(env.Appearance.settings('titles').map((s) => s.pref));
    const overlap = [...split_prefs].filter((p) => titles_prefs.has(p));
    assert.deepEqual(overlap, [], 'split and titles must not share any preference keys');

    // Fresh Split defaults match List defaults (Standard / default / dim read / medium preview / small-right image).
    assert.equal(env.Appearance.current_style('split').name, 'standard');
    assert.equal(env.Appearance.current_variant('split').id, 'default');
    assert.equal(env.Appearance.effective_pref('ss_read', 'split'), 'dim');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'medium');
    assert.equal(env.Appearance.effective_pref('ss_image_preview', 'split'), 'small-right');
    assert.equal(env.Appearance.is_modified('split'), false);

    // Position (story_pane_anchor) lives ONLY in Split Customize, never in List (titles).
    assert.equal(split_prefs.has('story_pane_anchor'), true);
    assert.equal(titles_prefs.has('story_pane_anchor'), false);
    const split_menu = env.Appearance.attach({ append() {} }, 'split');
    const list_menu = env.Appearance.attach({ append() {} }, 'titles');
    assert.equal(split_menu.find('.NB-appearance-control-story_pane_anchor').length, 1);
    assert.equal(split_menu.find('.NB-appearance-control-story_pane_anchor').get(0).visible, true);
    assert.equal(list_menu.find('.NB-appearance-control-story_pane_anchor').length, 0);

    // Mutate Split global Style, Variant, and every Customize control; List must stay 100% untouched.
    env.Appearance.choose_style('split', 'gazette');
    env.Appearance.choose_variant('split', 'front-page');
    env.Appearance.change('split', 'ss_density', 'airy');
    env.Appearance.change('split', 'ss_content_preview', 'large');
    env.Appearance.change_virtual('split', 'ss_image_tier', 'none');
    env.Appearance.change('split', 'ss_title', 'regular');
    env.Appearance.change('split', 'ss_read', 'ghost');
    env.Appearance.change('split', 'ss_siteicon', 'off');
    env.Appearance.change('split', 'ss_site', 'off');
    env.Appearance.change('split', 'ss_author', 'off');
    env.Appearance.change('split', 'ss_time', 'off');
    env.Appearance.change('split', 'ss_dot', 'off');
    env.Appearance.change('split', 'ss_font_size', 'xl');
    env.Appearance.change('split', 'ss_font', 'gotham');

    assert.equal(env.Appearance.current_style('split').name, 'gazette');
    assert.equal(env.Appearance.current_variant('split').id, 'front-page');
    assert.equal(env.Appearance.effective_pref('ss_density', 'split'), 'airy');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'large');
    assert.equal(env.Appearance.effective_pref('ss_image_preview', 'split'), 'none');
    assert.equal(env.Appearance.effective_pref('ss_title', 'split'), 'regular');
    assert.equal(env.Appearance.effective_pref('ss_read', 'split'), 'ghost');
    assert.equal(env.Appearance.effective_pref('ss_font_size', 'split'), 'xl');
    assert.equal(env.Appearance.effective_pref('ss_font', 'split'), 'gotham');

    // Verify List (titles) stayed completely untouched.
    assert.equal(env.Appearance.current_style('titles').name, 'standard');
    assert.equal(env.Appearance.current_variant('titles').id, 'default');
    assert.equal(env.Appearance.effective_pref('story_title_density', 'titles'), 'comfortable');
    assert.equal(env.Appearance.effective_pref('show_content_preview', 'titles'), 'medium');
    assert.equal(env.Appearance.effective_pref('image_preview', 'titles'), 'small-right');
    assert.equal(env.Appearance.effective_pref('st_title', 'titles'), 'bold');
    assert.equal(env.Appearance.effective_pref('st_read', 'titles'), 'dim');
    assert.equal(env.Appearance.effective_pref('st_siteicon', 'titles'), 'on');
    assert.equal(env.Appearance.effective_pref('st_site', 'titles'), 'on');
    assert.equal(env.Appearance.effective_pref('st_author', 'titles'), 'on');
    assert.equal(env.Appearance.effective_pref('st_time', 'titles'), 'on');
    assert.equal(env.Appearance.effective_pref('st_dot', 'titles'), 'on');
    assert.equal(env.Appearance.effective_pref('story_title_size', 'titles'), 'm');
    assert.equal(env.Appearance.effective_pref('feed_font', 'titles'), 'whitney');

    // Now mutate List global Style, Variant, and Customize controls; Split must stay 100% untouched.
    env.Appearance.choose_style('titles', 'wire');
    env.Appearance.choose_variant('titles', 'titles-only');
    env.Appearance.change('titles', 'story_title_density', 'tight');
    env.Appearance.change('titles', 'show_content_preview', 'small');
    env.Appearance.change_virtual('titles', 'st_image_tier', 'small');
    env.Appearance.change('titles', 'st_title', 'medium');
    env.Appearance.change('titles', 'st_read', 'soft');
    env.Appearance.change('titles', 'story_title_size', 'xs');
    env.Appearance.change('titles', 'feed_font', 'lucida');

    assert.equal(env.Appearance.current_style('split').name, 'gazette');
    assert.equal(env.Appearance.current_variant('split').id, 'front-page');
    assert.equal(env.Appearance.effective_pref('ss_density', 'split'), 'airy');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'large');
    assert.equal(env.Appearance.effective_pref('ss_image_preview', 'split'), 'none');
    assert.equal(env.Appearance.effective_pref('ss_title', 'split'), 'regular');
    assert.equal(env.Appearance.effective_pref('ss_read', 'split'), 'ghost');
    assert.equal(env.Appearance.effective_pref('ss_font_size', 'split'), 'xl');
    assert.equal(env.Appearance.effective_pref('ss_font', 'split'), 'gotham');

    // Pinning inherited font: when ss_font has never been set, changing List's feed_font pins ss_font first.
    const fresh = load_appearance_env({
        preferences: { feed_font: 'whitney', feed_size: 'm', density: 'comfortable' },
        reader: { story_layout: 'list', active_feed: null },
    });
    fresh.Appearance.change('titles', 'feed_font', 'gotham');
    assert.equal(fresh.Appearance.effective_pref('feed_font', 'titles'), 'gotham');
    assert.equal(fresh.Appearance.effective_pref('ss_font', 'split'), 'whitney');
});

test('Preview color follows the layout when switching styles, even after hiding the preview', () => {
    const { Appearance } = load_appearance_env({
        preferences: { st_row: 'standard', st_pcolor: undefined, ss_row: 'standard' },
        reader: { active_feed: null, story_layout: 'list' },
    });
    const choose = (area, pref, color) => {
        const menu = Appearance.attach({ append() {} }, area);
        const option = menu.find_all((n) => n.attr('data-pref') === pref && n.attr('data-value') === color)[0];
        assert.ok(option, `Missing preview color choice for ${area}`);
        menu.trigger_delegated('click', '.NB-appearance-option[data-pref]', option);
    };

    choose('titles', 'st_pcolor', 'lighter');
    choose('split', 'ss_pcolor', 'dark');
    Appearance.change('titles', 'show_content_preview', 'title');
    Appearance.choose_style('titles', 'inbox');
    Appearance.choose_style('split', 'wire');
    assert.equal(Appearance.effective_pref('st_pcolor', 'titles'), 'lighter');
    assert.equal(Appearance.effective_pref('ss_pcolor', 'split'), 'dark');
});

test('Opening a single feed suppresses repeated icons without changing folder preferences', () => {
    for (const [layout, pref] of [['split', 'ss_siteicon'], ['list', 'st_siteicon']]) {
        const env = load_appearance_env({
            reader: { story_layout: layout, active_feed: '42', flags: {} },
            preferences: { [pref]: 'on' },
        });
        env.Appearance.apply();
        assert.ok(env.body_classes.has('NB-st-siteicon-off'), layout + ' repeats the feed icon');
        assert.equal(env.preferences[pref], 'on');

        env.reader.active_feed = 'river:Tech';
        env.reader.flags.river_view = true;
        env.Appearance.apply();
        assert.ok(env.body_classes.has('NB-st-siteicon-on'), layout + ' lost folder icons');
        env.Appearance.change(layout === 'split' ? 'split' : 'titles', pref, 'off');
        env.Appearance.apply();
        assert.ok(env.body_classes.has('NB-st-siteicon-off'), layout + ' ignored the folder preference');
    }
});

test('Split and List per-feed/folder overrides (sp/spv vs st/stv), clear, and promote are completely independent', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            view_settings: {},
            ss_row: 'standard',
            ss_variant: 'default',
            st_row: 'standard',
            st_variant: 'default',
            st_bar: 'inset',
            st_title: 'bold',
            st_read: 'dim',
        },
        reader: { story_layout: 'split', active_feed: 'river:Cooking' },
    });

    // Override Split to Gazette / Front Page without touching List.
    env.Appearance.choose_style('split', 'gazette', 'front-page');
    assert.deepEqual(env.preferences.view_settings['river:Cooking'], { sp: 'gazette', spv: 'front-page' });
    assert.equal(env.preferences.ss_row, 'standard');
    assert.equal(env.Appearance.current_style('split').name, 'gazette');
    assert.equal(env.Appearance.current_variant('split').id, 'front-page');
    assert.equal(env.Appearance.active_style_override('titles'), null);
    assert.equal(env.Appearance.current_style('titles').name, 'standard');

    // Override List to Wire / Titles only on the same folder; both coexist independently.
    env.Appearance.choose_style('titles', 'wire', 'titles-only');
    assert.deepEqual(env.preferences.view_settings['river:Cooking'], {
        sp: 'gazette',
        spv: 'front-page',
        st: 'wire',
        stv: 'titles-only',
    });
    assert.equal(env.Appearance.current_style('split').name, 'gazette');
    assert.equal(env.Appearance.current_style('titles').name, 'wire');

    // Clearing Split override leaves List's override intact.
    const split_menu = env.Appearance.attach({ append() {} }, 'split');
    const split_clear = split_menu.find_all((n) => n.hasClass('NB-appearance-h4-clear'))[0];
    split_menu.trigger_delegated('click', '.NB-appearance-h4-clear[data-action="clear-style"]', split_clear);
    assert.equal(env.Appearance.active_style_override('split'), null);
    assert.equal(env.Appearance.current_style('split').name, 'standard');
    assert.equal(env.Appearance.active_style_override('titles').style.name, 'wire');
    assert.equal(env.Appearance.active_style_override('titles').variant.id, 'titles-only');

    // Promoting Split override promotes ONLY Split global prefs and leaves List override + global untouched.
    env.Appearance.choose_style('split', 'card', 'banner');
    env.Appearance.promote_style_to_default('split');
    assert.equal(env.preferences.ss_row, 'card');
    assert.equal(env.preferences.ss_variant, 'banner');
    assert.equal(env.Appearance.active_style_override('split'), null);
    assert.equal(env.preferences.st_row, 'standard');
    assert.equal(env.Appearance.active_style_override('titles').style.name, 'wire');

    // Promoting List override promotes ONLY List global prefs and leaves Split global untouched.
    env.Appearance.promote_style_to_default('titles');
    assert.equal(env.preferences.st_row, 'wire');
    assert.equal(env.preferences.st_variant, 'titles-only');
    assert.equal(env.Appearance.active_style_override('titles'), null);
    assert.equal(env.preferences.ss_row, 'card');
    assert.equal(env.preferences.ss_variant, 'banner');
});

test('List and Split Top/Bottom Column setting defaults to full, stays independent, survives style switches, and hides when narrow or Split Left', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            story_pane_anchor: 'south',
            ss_row: 'standard',
            st_row: 'standard',
        },
        reader: { story_layout: 'split', active_feed: null },
        pane_widths: {
            '#story_titles.NB-layout-split': 1200,
            '#story_titles.NB-layout-list': 1200,
        },
    });

    const split_col = env.Appearance.settings('split').find((s) => s.pref === 'ss_column');
    const titles_col = env.Appearance.settings('titles').find((s) => s.pref === 'st_column');
    assert.ok(split_col, 'split ss_column setting must exist');
    assert.ok(titles_col, 'titles st_column setting must exist');
    assert.equal(split_col.def, 'full');
    assert.equal(titles_col.def, 'full');
    assert.deepEqual(Array.from(split_col.values), ['full', 'left', 'center', 'right']);
    assert.deepEqual(Array.from(titles_col.values), ['full', 'left', 'center', 'right']);
    assert.equal(split_col.keep_on_preset, true);
    assert.equal(titles_col.keep_on_preset, true);

    // Changing ss_column does not affect st_column, keeps style unmodified, and survives style switches.
    env.Appearance.change('split', 'ss_column', 'center');
    assert.equal(env.preferences.ss_column, 'center');
    assert.equal(env.Appearance.effective_pref('st_column', 'titles'), 'full');
    assert.equal(env.Appearance.is_modified('split'), false);
    env.Appearance.choose_style('split', 'gazette');
    assert.equal(env.preferences.ss_column, 'center');

    // Changing st_column does not affect ss_column, keeps style unmodified, and survives style switches.
    env.Appearance.choose_style('titles', 'standard');
    assert.equal(env.Appearance.is_modified('titles'), false);
    env.Appearance.change('titles', 'st_column', 'right');
    assert.equal(env.preferences.st_column, 'right');
    assert.equal(env.preferences.ss_column, 'center');
    assert.equal(env.Appearance.is_modified('titles'), false);
    env.Appearance.choose_style('titles', 'wire');
    assert.equal(env.preferences.st_column, 'right');

    env.reader.story_layout = 'split';
    env.Appearance.apply();
    assert.equal(env.body_classes.has('NB-st-column-center'), true);
    assert.equal(env.body_classes.has('NB-st-column-right'), false);
    assert.equal([...env.body_classes].some((c) => c.startsWith('NB-ss-')), false);

    env.reader.story_layout = 'list';
    env.Appearance.apply();
    assert.equal(env.body_classes.has('NB-st-column-right'), true);
    assert.equal(env.body_classes.has('NB-st-column-center'), false);

    // Visibility in Split: shown for Top/Bottom when wide, hidden for Split Left, narrow panes, and mobile.
    env.reader.story_layout = 'split';
    const split_menu = env.Appearance.attach({ append() {} }, 'split');
    const split_row = split_menu.find('.NB-appearance-control-ss_column').get(0);
    assert.equal(split_row.visible, true, 'Split Bottom wide pane shows Column control');

    env.preferences.story_pane_anchor = 'north';
    env.Appearance.mark(split_menu, 'split', 1200);
    assert.equal(split_row.visible, true, 'Split Top wide pane shows Column control');

    env.preferences.story_pane_anchor = 'west';
    env.Appearance.mark(split_menu, 'split', 1200);
    assert.equal(split_row.visible, false, 'Split Left hides Column control');

    env.preferences.story_pane_anchor = 'south';
    env.Appearance.mark(split_menu, 'split', 760);
    assert.equal(split_row.visible, false, 'Split Bottom narrow pane hides Column control');

    env.body_classes.add('NB-mobile');
    env.Appearance.mark(split_menu, 'split', 1200);
    assert.equal(split_row.visible, false, 'Mobile hides Split Column control');
    env.body_classes.delete('NB-mobile');

    // Visibility in List: shown when wide on desktop, hidden when narrow or mobile.
    const list_menu = env.Appearance.attach({ append() {} }, 'titles');
    const list_row = list_menu.find('.NB-appearance-control-st_column').get(0);
    assert.equal(list_row.visible, true, 'List wide pane shows Column control');

    env.Appearance.mark(list_menu, 'titles', 760);
    assert.equal(list_row.visible, false, 'List narrow pane hides Column control');

    env.body_classes.add('NB-mobile');
    env.Appearance.mark(list_menu, 'titles', 1200);
    assert.equal(list_row.visible, false, 'Mobile hides List Column control');
});

test('story_titles.css has no hardcoded 52em list cap and story_titles_options.css constrains row wrappers for Left/Center/Right', () => {
    const titles_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles.css'), 'utf8');
    const options_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles_options.css'), 'utf8');
    const rows_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles_rows.css'), 'utf8');

    assert.equal(
        /max-width:\s*52em/.test(titles_css),
        false,
        'story_titles.css must not hardcode a 52em text-only max-width on List/Split Bottom rows'
    );
    assert.match(options_css, /--st-column-width:\s*800px/);
    assert.match(options_css, /NB-st-column-left/);
    assert.match(options_css, /NB-st-column-center/);
    assert.match(options_css, /NB-st-column-right/);
    assert.match(rows_css, /--st-column-start/);
    assert.match(rows_css, /--st-column-end/);
});

test('expanded Magazine story container uses overflow: clip so sticky feed bars stick while scrolling', () => {
    const magazine_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles_magazine.css'), 'utf8');
    const match = magazine_css.match(
        /#story_titles\.NB-layout-magazine\s*>\s*\.NB-story-titles\s*>\s*\.NB-story-title-container\.NB-selected\s*\{([^}]+)\}/
    );
    assert.ok(match, 'expanded Magazine story container rule must exist');
    assert.match(match[1], /overflow:\s*clip\s*;/, 'expanded Magazine container must use overflow: clip to preserve position: sticky');
    assert.doesNotMatch(match[1], /overflow:\s*hidden\s*;/, 'overflow: hidden creates a scroll container that disables sticky feed bars');
});

test('inline story bottom closing feed bar stays non-sticky below the top sticky feed title bar', () => {
    const headers_css = fs.readFileSync(path.join(root, 'media/css/reader/story_detail/headers.css'), 'utf8');
    const match = headers_css.match(
        /body\s+\.NB-feed-story\s*>\s*\.NB-story-content-container\s*~\s*\.NB-feed-story-header-feed\s*\{([^}]+)\}/
    );
    assert.ok(match, 'bottom closing feed bar stacking rule must exist in headers.css');
    assert.match(match[1], /position:\s*static\s*;/, 'bottom closing feed bar must be non-sticky (position: static)');
    assert.match(match[1], /z-index:\s*auto\s*;/, 'bottom closing feed bar must not stack above the top sticky feed bar');
});

test('area_for_layout, is_titles_area, and apply() project ss_* in desktop Split and st_* in List or Mobile with zero NB-ss-* classes', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            ss_row: 'gazette',
            ss_variant: 'front-page',
            ss_title: 'regular',
            ss_read: 'ghost',
            ss_content_preview: 'large',
            ss_image_preview: 'large-left',
            ss_density: 'airy',
            ss_font_size: 'xl',
            ss_font: 'gotham',
            st_row: 'wire',
            st_variant: 'titles-only',
            st_title: 'bold',
            st_read: 'soft',
            show_content_preview: 'title',
            image_preview: 'none',
            story_title_density: 'tight',
            story_title_size: 'xs',
            feed_font: 'lucida',
        },
        reader: { story_layout: 'split', active_feed: '42' },
    });

    assert.equal(env.Appearance.is_titles_area('split'), true);
    assert.equal(env.Appearance.is_titles_area('titles'), true);
    assert.equal(env.Appearance.area_for_layout('split'), 'split');
    assert.equal(env.Appearance.area_for_layout('list'), 'titles');
    assert.equal(env.Appearance.area_for_layout('magazine'), 'magazine');
    assert.equal(env.Appearance.area_for_layout('grid'), 'grid');
    assert.equal(env.Appearance.area_for_layout('full'), 'detail');

    // Desktop Split: apply() projects ss_* onto body.NB-st-* and linear classes with zero NB-ss-* classes.
    env.reader.story_layout = 'split';
    env.Appearance.apply();
    assert.equal(env.body_classes.has('NB-st-row-gazette'), true);
    assert.equal(env.body_classes.has('NB-st-variant-front-page'), true);
    assert.equal(env.body_classes.has('NB-st-title-regular'), true);
    assert.equal(env.body_classes.has('NB-st-read-ghost'), true);
    assert.equal(env.body_classes.has('NB-content-preview-large'), true);
    assert.equal(env.body_classes.has('NB-image-preview-large-left'), true);
    assert.equal(env.body_classes.has('NB-density-airy'), true);
    assert.equal(env.body_classes.has('NB-theme-feed-size-xl'), true);
    assert.equal(env.body_classes.has('NB-st-font-gotham'), true);
    assert.equal([...env.body_classes].some((c) => c.startsWith('NB-ss-')), false, 'must never emit NB-ss-* body classes');
    assert.equal(env.Appearance.linear_pref('show_content_preview'), 'large');
    assert.equal(env.Appearance.linear_pref('image_preview'), 'large-left');

    // Desktop List: apply() projects st_* onto body.NB-st-* and clears Split's projected classes.
    env.reader.story_layout = 'list';
    env.Appearance.apply();
    assert.equal(env.body_classes.has('NB-st-row-wire'), true);
    assert.equal(env.body_classes.has('NB-st-row-gazette'), false);
    assert.equal(env.body_classes.has('NB-st-variant-titles-only'), true);
    assert.equal(env.body_classes.has('NB-st-title-bold'), true);
    assert.equal(env.body_classes.has('NB-st-read-soft'), true);
    assert.equal(env.body_classes.has('NB-content-preview-title'), true);
    assert.equal(env.body_classes.has('NB-image-preview-none'), true);
    assert.equal(env.body_classes.has('NB-density-tight'), true);
    assert.equal(env.body_classes.has('NB-theme-feed-size-xs'), true);
    assert.equal(env.body_classes.has('NB-st-font-lucida'), true);
    assert.equal(env.Appearance.linear_pref('show_content_preview'), 'title');
    assert.equal(env.Appearance.linear_pref('image_preview'), 'none');

    // Mobile Web stays on List (titles) even when stored story_layout is 'split'.
    env.body_classes.add('NB-mobile');
    env.reader.story_layout = 'split';
    assert.equal(env.Appearance.area_for_layout('split'), 'titles');
    assert.equal(env.Appearance.active_titles_area(), 'titles');
    env.Appearance.apply();
    assert.equal(env.body_classes.has('NB-st-row-wire'), true);
    assert.equal(env.body_classes.has('NB-st-row-gazette'), false);
    assert.equal(env.body_classes.has('NB-density-tight'), true);
});

test('switching between Split and List inside the Style popover updates area, scope bar labels, and body classes immediately', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            view_settings: {},
            ss_row: 'gazette',
            ss_variant: 'default',
            st_row: 'wire',
            st_variant: 'default',
        },
        reader: { story_layout: 'split', active_feed: 'river:Tech' },
    });

    const switches = [];
    const popover_stub = {
        switch_area(area, layout) {
            switches.push({ area, layout });
        },
        close(cb) {
            if (cb) cb();
        },
    };

    const split_menu = env.Appearance.attach({ append() {} }, 'split', popover_stub);
    assert.equal(split_menu.find_all((n) => n.hasClass('NB-appearance-styles-title'))[0].text, 'Split Styles');
    assert.equal(
        split_menu.find_all((n) => n.hasClass('NB-appearance-style-scope-bar'))[0]
            .find_all((n) => n.hasClass('NB-appearance-h4-name'))[0].text,
        'All Split views (Gazette)'
    );

    // Click List inside the Split popover's View switcher -> switches to titles area and applies List body classes.
    const list_btn = split_menu.find_all((n) => n.hasClass('NB-appearance-view-option') && n.attr('data-view') === 'list')[0];
    const split_switcher = split_menu.find_all((n) => n.hasClass('NB-appearance-view-switcher'))[0];
    split_switcher.trigger_delegated('click', '.NB-appearance-view-option', list_btn);
    assert.deepEqual(switches[0], { area: 'titles', layout: 'list' });
    assert.equal(env.body_classes.has('NB-st-row-wire'), true);
    assert.equal(env.body_classes.has('NB-st-row-gazette'), false);

    // Attach List menu, check labels, and switch back to Split -> switches to split area and restores Split body classes.
    const list_menu = env.Appearance.attach({ append() {} }, 'titles', popover_stub);
    assert.equal(list_menu.find_all((n) => n.hasClass('NB-appearance-styles-title'))[0].text, 'List Styles');
    assert.equal(
        list_menu.find_all((n) => n.hasClass('NB-appearance-style-scope-bar'))[0]
            .find_all((n) => n.hasClass('NB-appearance-h4-name'))[0].text,
        'All List views (Wire)'
    );
    const split_btn = list_menu.find_all((n) => n.hasClass('NB-appearance-view-option') && n.attr('data-view') === 'split')[0];
    const list_switcher = list_menu.find_all((n) => n.hasClass('NB-appearance-view-switcher'))[0];
    list_switcher.trigger_delegated('click', '.NB-appearance-view-option', split_btn);
    assert.deepEqual(switches[1], { area: 'split', layout: 'split' });
    assert.equal(env.body_classes.has('NB-st-row-gazette'), true);
    assert.equal(env.body_classes.has('NB-st-row-wire'), false);
});

test('assetmodel.js style_override, set_style_override, and clear_style_override keep split (sp/spv) independent of titles (st/stv) and stories_discover (s)', () => {
    const underscore_file = fs
        .readdirSync(path.join(root, 'media/js/vendor'))
        .find((name) => /^underscore-.*\.js$/.test(name) && !name.includes('string'));
    const underscore_src = fs.readFileSync(path.join(root, 'media/js/vendor', underscore_file), 'utf8');
    const assetmodel_src = fs.readFileSync(path.join(root, 'media/js/newsblur/common/assetmodel.js'), 'utf8');

    let AssetModelProto = null;
    const requests = [];
    const context = {
        window: {},
        document: {},
        gettext: (s) => s,
        Backbone: {
            Router: {
                extend(proto) {
                    AssetModelProto = proto;
                    return function () {};
                },
            },
            Model: { extend() { return function () {}; } },
            Collection: { extend() { return function () {}; } },
        },
        NEWSBLUR: {
            Globals: { is_authenticated: true },
            Preferences: {
                view_settings: {
                    '42': { s: 'feed', st: 'wire', stv: 'titles-only' },
                },
            },
            Collections: {},
            Models: {},
        },
    };
    context.window = context;
    vm.createContext(context);
    vm.runInContext(underscore_src, context);
    vm.runInContext(assetmodel_src, context);

    const model = Object.assign(Object.create(AssetModelProto), {
        make_request(url, params, cb) {
            requests.push({ url, params });
            if (cb) cb({ code: 1 });
        },
    });

    const plain = (v) => JSON.parse(JSON.stringify(v));

    model.set_style_override('42', 'split', 'gazette', 'front-page');
    assert.deepEqual(plain(context.NEWSBLUR.Preferences.view_settings['42']), {
        s: 'feed',
        st: 'wire',
        stv: 'titles-only',
        sp: 'gazette',
        spv: 'front-page',
    });
    assert.deepEqual(plain(requests[0]), {
        url: '/profile/set_view_setting',
        params: {
            feed_id: '42',
            feed_style_split_setting: 'gazette',
            feed_style_split_variant_setting: 'front-page',
        },
    });
    assert.deepEqual(plain(model.style_override('42', 'split')), { style: 'gazette', variant: 'front-page' });
    assert.deepEqual(plain(model.style_override('42', 'titles')), { style: 'wire', variant: 'titles-only' });

    model.clear_style_override('42', 'split');
    assert.deepEqual(plain(context.NEWSBLUR.Preferences.view_settings['42']), {
        s: 'feed',
        st: 'wire',
        stv: 'titles-only',
    });
    assert.equal(model.style_override('42', 'split'), null);
    assert.deepEqual(plain(model.style_override('42', 'titles')), { style: 'wire', variant: 'titles-only' });
    assert.deepEqual(plain(requests[1]), {
        url: '/profile/clear_view_setting',
        params: {
            view_setting_type: 'style_split',
            feed_id: '42',
        },
    });
});

test('Byline position (st_place / ss_place) works on stacked styles and Wire, adapts labels, and hides on fixed layouts', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'list',
            st_row: 'standard',
            st_variant: 'default',
            st_place: 'below',
            st_title: 'bold',
            st_color: 'black',
            st_mcolor: 'light',
            st_pcolor: 'gray',
            st_bar: 'inset',
            st_read: 'dim',
            st_siteicon: 'on',
            st_site: 'on',
            st_author: 'on',
            st_time: 'on',
            show_content_preview: 'medium',
            image_preview: 'small-right',
            list_style: 'stacked',
        },
        reader: { story_layout: 'list', active_feed: null, flags: { river_view: true } },
    });

    const menu = env.Appearance.attach({ append() {} }, 'titles');
    const place_row = () => menu.find_all((n) => n.hasClass('NB-appearance-control-st_place'))[0];
    const place_opt = (val) =>
        menu.find_all((n) => n.hasClass('NB-appearance-option') && n.attr('data-pref') === 'st_place' && n.attr('data-value') === val)[0];

    // Standard: Above / Middle / Below all visible, Below active and unmodified.
    assert.equal(place_row().visible, true);
    assert.equal(place_opt('above').attr('aria-label'), 'Above');
    assert.equal(place_opt('between').visible, true);
    assert.equal(place_opt('between').attr('aria-label'), 'Middle');
    assert.equal(place_opt('below').attr('aria-label'), 'Below');
    assert.equal(place_opt('below').hasClass('NB-active'), true);
    assert.equal(env.Appearance.is_modified('titles'), false);

    // Clicking Above switches st_place, updates body class, marks Modified; Reset restores Below.
    env.Appearance.change('titles', 'st_place', 'above');
    env.Appearance.apply();
    env.Appearance.mark(menu, 'titles');
    assert.equal(env.body_classes.has('NB-st-place-above'), true);
    assert.equal(place_opt('above').hasClass('NB-active'), true);
    assert.equal(env.Appearance.is_modified('titles'), true);

    env.Appearance.reset_style('titles');
    env.Appearance.apply();
    env.Appearance.mark(menu, 'titles');
    assert.equal(env.body_classes.has('NB-st-place-below'), true);
    assert.equal(env.Appearance.is_modified('titles'), false);

    // Wire: shows Start / End (hides Middle), defaults to End, supports Start (NB-st-place-above).
    env.Appearance.choose_style('titles', 'wire');
    env.Appearance.apply();
    env.Appearance.mark(menu, 'titles');
    assert.equal(place_row().visible, true);
    assert.equal(place_opt('above').attr('aria-label'), 'Start');
    assert.equal(place_opt('between').visible, false);
    assert.equal(place_opt('below').attr('aria-label'), 'End');
    assert.equal(place_opt('below').hasClass('NB-active'), true);

    env.Appearance.change('titles', 'st_place', 'above');
    env.Appearance.apply();
    env.Appearance.mark(menu, 'titles');
    assert.equal(env.body_classes.has('NB-st-row-wire'), true);
    assert.equal(env.body_classes.has('NB-st-place-above'), true);
    assert.equal(place_opt('above').hasClass('NB-active'), true);

    // Wire hides Byline row only when both Site icon and Site name are off.
    env.Appearance.change('titles', 'st_siteicon', 'off');
    env.Appearance.change('titles', 'st_site', 'off');
    env.Appearance.mark(menu, 'titles');
    assert.equal(place_row().visible, false);
    env.Appearance.change('titles', 'st_site', 'on');
    env.Appearance.mark(menu, 'titles');
    assert.equal(place_row().visible, true);

    // Index (baseline st_place=between, preview=title): hides Middle, treats Below as active, and
    // clicking Above -> Below restores Index's baseline ('between') cleanly without staying Modified.
    env.Appearance.choose_style('titles', 'index');
    env.Appearance.mark(menu, 'titles');
    assert.equal(place_row().visible, true);
    assert.equal(place_opt('between').visible, false);
    assert.equal(place_opt('below').hasClass('NB-active'), true);
    env.Appearance.change('titles', 'st_place', 'above');
    assert.equal(env.Appearance.is_modified('titles'), true);
    env.Appearance.change('titles', 'st_place', 'below');
    assert.equal(env.Appearance.effective_pref('st_place', 'titles'), 'between');
    assert.equal(env.Appearance.is_modified('titles'), false);

    // Fixed-geometry styles hide Byline; Gazette Broadsheet shows it while Front Page photo hides it.
    for (const [style_name, variant_id, expected_visible] of [
        ['gazette', 'default', true],
        ['gazette', 'front-page', false],
        ['card', 'default', true],
        ['card', 'banner', false],
        ['timeline', 'default', false],
        ['dateline', 'default', false],
        ['block', 'default', false],
        ['cover', 'default', false],
        ['duplex', 'default', false],
    ]) {
        env.Appearance.choose_style('titles', style_name, variant_id);
        env.Appearance.mark(menu, 'titles');
        assert.equal(
            place_row().visible,
            expected_visible,
            `${style_name}:${variant_id} Byline row visibility should be ${expected_visible}`
        );
    }

    // CSS safeguards: stacked NB-st-place rules exclude Wire & fixed rows; Wire allows Author and
    // places feed before title under NB-st-place-above.
    const options_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles_options.css'), 'utf8');
    const rows_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles_rows.css'), 'utf8');
    assert.match(options_css, /\.NB-st-scope\.NB-st-place-above:where\(:not\(\.NB-st-row-wire,/);
    assert.match(options_css, /\.NB-st-scope\.NB-image-preview-none\s*&\s*\.NB-storytitles-story-image-container/);
    assert.match(rows_css, /\.NB-st-scope\.NB-st-row-wire\.NB-st-place-above[\s\S]*--st-areas:\s*"dot feed title preview flags author date"/);
    assert.doesNotMatch(rows_css, /NB-st-row-wire[\s\S]{0,1200}& \.NB-storytitles-author,\s*\n\s*& \.NB-storytitles-byline \.NB-middot\s*\{\s*display:\s*none/);
});

test('Split inherits legacy image_preview=none and show_content_preview=0 until Split sets its own, and List preview changes stay in sync with unset Split', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            st_row: 'standard',
            show_content_preview: 0,
            image_preview: 'none',
            list_style: 'stacked',
        },
        reader: { story_layout: 'split', active_feed: '42' },
    });

    // Unset ss_image_preview / ss_content_preview inherit legacy Preferences values in Split.
    assert.equal(env.Appearance.linear_pref('image_preview', 'split'), 'none');
    assert.equal(env.Appearance.linear_pref('show_content_preview', 'split'), 'title');
    env.Appearance.apply();
    assert.equal(env.body_classes.has('NB-image-preview-none'), true);
    assert.equal(env.body_classes.has('NB-content-preview-title'), true);

    const split_menu = env.Appearance.attach({ append() {} }, 'split');
    const hide_img = split_menu.find_all(
        (n) => n.attr('data-virtual') === 'ss_image_tier' && n.attr('data-value') === 'none'
    )[0];
    assert.equal(hide_img.hasClass('NB-active'), true);

    // Turning images on in List pins Split's inherited 'none' first so Split stays image-free.
    env.Appearance.change_virtual('titles', 'st_image_tier', 'medium');
    assert.equal(env.Appearance.effective_pref('image_preview', 'titles'), 'small-right');
    assert.equal(env.Appearance.effective_pref('ss_image_preview', 'split'), 'none');

    // Turning preview on in List keeps unset Split in sync until Split explicitly sets its own preview.
    env.Appearance.change('titles', 'show_content_preview', 'large');
    assert.equal(env.Appearance.effective_pref('show_content_preview', 'titles'), 'large');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'large');
    env.Appearance.change('split', 'ss_content_preview', 'title');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'title');
    assert.equal(env.Appearance.effective_pref('show_content_preview', 'titles'), 'large');
});

test('Split byline (st_place / ss_place = split) stays visible when preview hides, collapses to End on Wire, and projects independently across Split and List', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'list',
            view_settings: {},
            st_row: 'standard',
            st_variant: 'default',
            st_place: 'below',
            st_order: 'author-date',
            st_title: 'bold',
            st_color: 'black',
            st_mcolor: 'light',
            st_pcolor: 'gray',
            st_bar: 'inset',
            st_read: 'dim',
            st_siteicon: 'on',
            st_site: 'on',
            st_author: 'on',
            st_time: 'on',
            show_content_preview: 'medium',
            image_preview: 'small-right',
            list_style: 'stacked',
            ss_row: 'standard',
            ss_variant: 'default',
            ss_place: 'below',
            ss_order: 'author-date',
            ss_content_preview: 'medium',
            ss_image_preview: 'small-right',
            ss_list_style: 'stacked',
        },
        reader: { story_layout: 'list', active_feed: null, flags: { river_view: true } },
    });

    const list_menu = env.Appearance.attach({ append() {} }, 'titles');
    const place_opt = (menu, pref, val) =>
        menu.find_all((n) => n.hasClass('NB-appearance-option') && n.attr('data-pref') === pref && n.attr('data-value') === val)[0];

    // Standard keeps Below as default and offers Above / Middle / Below / Split when preview is shown.
    assert.equal(env.Appearance.effective_pref('st_place', 'titles'), 'below');
    assert.equal(place_opt(list_menu, 'st_place', 'split').visible, true);
    assert.equal(place_opt(list_menu, 'st_place', 'split').attr('aria-label'), 'Split');
    assert.equal(place_opt(list_menu, 'st_place', 'below').hasClass('NB-active'), true);
    assert.equal(env.Appearance.is_modified('titles'), false);

    // Selecting Split emits NB-st-place-split, marks Modified, and survives hiding preview (while Middle hides).
    env.Appearance.change('titles', 'st_place', 'split');
    env.Appearance.apply();
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(env.body_classes.has('NB-st-place-split'), true);
    assert.equal(env.body_classes.has('NB-st-place-below'), false);
    assert.equal(place_opt(list_menu, 'st_place', 'split').hasClass('NB-active'), true);
    assert.equal(env.Appearance.is_modified('titles'), true);

    env.Appearance.change('titles', 'show_content_preview', 'title');
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(place_opt(list_menu, 'st_place', 'between').visible, false);
    assert.equal(place_opt(list_menu, 'st_place', 'split').visible, true);
    assert.equal(place_opt(list_menu, 'st_place', 'split').hasClass('NB-active'), true);
    assert.equal(place_opt(list_menu, 'st_place', 'below').hasClass('NB-active'), false);

    // Split and List placements stay independent and emit zero NB-ss-* classes.
    assert.equal(env.Appearance.effective_pref('ss_place', 'split'), 'below');
    env.reader.story_layout = 'split';
    env.Appearance.apply();
    assert.equal(env.body_classes.has('NB-st-place-below'), true);
    assert.equal(env.body_classes.has('NB-st-place-split'), false);
    assert.equal([...env.body_classes].some((c) => c.startsWith('NB-ss-')), false);

    // On Wire with a stored 'split' placement (e.g. per-feed Wire override while global List is 'split'),
    // Wire hides both Middle and Split and highlights End ('below').
    env.reader.story_layout = 'list';
    env.reader.active_feed = 'river:News';
    env.Appearance.choose_style('titles', 'wire');
    env.Appearance.apply();
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(env.Appearance.current_style('titles').name, 'wire');
    assert.equal(env.Appearance.effective_pref('st_place', 'titles'), 'split');
    assert.equal(place_opt(list_menu, 'st_place', 'above').attr('aria-label'), 'Start');
    assert.equal(place_opt(list_menu, 'st_place', 'below').attr('aria-label'), 'End');
    assert.equal(place_opt(list_menu, 'st_place', 'between').visible, false);
    assert.equal(place_opt(list_menu, 'st_place', 'split').visible, false);
    assert.equal(place_opt(list_menu, 'st_place', 'split').hasClass('NB-active'), false);
    assert.equal(place_opt(list_menu, 'st_place', 'below').hasClass('NB-active'), true);

    // Reset restores Standard's 'below' cleanly.
    env.reader.active_feed = null;
    env.Appearance.reset_style('titles');
    env.Appearance.apply();
    assert.equal(env.Appearance.effective_pref('st_place', 'titles'), 'below');
    assert.equal(env.body_classes.has('NB-st-place-below'), true);
    assert.equal(env.Appearance.is_modified('titles'), false);
});

test('Author/Date Order (st_order / ss_order) placement, visibility rules, Split/List independence, and per-feed override customizability', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'list',
            view_settings: {},
            st_row: 'standard',
            st_variant: 'default',
            st_place: 'below',
            st_order: 'author-date',
            st_title: 'bold',
            st_color: 'black',
            st_mcolor: 'light',
            st_pcolor: 'gray',
            st_bar: 'inset',
            st_read: 'dim',
            st_siteicon: 'on',
            st_site: 'on',
            st_author: 'on',
            st_time: 'on',
            show_content_preview: 'medium',
            image_preview: 'small-right',
            list_style: 'stacked',
            ss_row: 'standard',
            ss_variant: 'default',
            ss_place: 'below',
            ss_order: 'author-date',
            ss_author: 'on',
            ss_time: 'on',
            ss_list_style: 'stacked',
        },
        reader: { story_layout: 'list', active_feed: null, flags: { river_view: true } },
    });

    // Order sits directly under Byline in both Split and List Customize groups, and neither place nor order is structural.
    for (const [area, place_key, order_key] of [
        ['split', 'ss_place', 'ss_order'],
        ['titles', 'st_place', 'st_order'],
    ]) {
        const controls = env.Appearance.areas()[area].groups[0].controls;
        const place_idx = controls.findIndex((c) => c.key === 'place');
        const order_idx = controls.findIndex((c) => c.key === 'order');
        assert.equal(order_idx, place_idx + 1, `${area}: Order must sit directly under Byline`);
        assert.equal(controls[order_idx].label, 'Order');
        assert.deepEqual(
            Array.from(controls[order_idx].options, (o) => o[0]),
            ['author-date', 'date-author']
        );
        assert.equal(env.Appearance.STRUCTURAL_PREFS[area].includes(place_key), false);
        assert.equal(env.Appearance.STRUCTURAL_PREFS[area].includes(order_key), false);
    }

    const list_menu = env.Appearance.attach({ append() {} }, 'titles');
    const order_row = () => list_menu.find_all((n) => n.hasClass('NB-appearance-control-st_order'))[0];
    const order_opt = (val) =>
        list_menu.find_all((n) => n.hasClass('NB-appearance-option') && n.attr('data-pref') === 'st_order' && n.attr('data-value') === val)[0];

    // Standard with Author & Date on: Order visible, defaults to author-date.
    assert.equal(order_row().visible, true);
    assert.equal(order_opt('author-date').hasClass('NB-active'), true);
    assert.equal(order_opt('date-author').hasClass('NB-active'), false);
    assert.equal(env.Appearance.is_modified('titles'), false);

    // Switching Order updates body class, marks Modified, and stays independent from ss_order.
    env.Appearance.change('titles', 'st_order', 'date-author');
    env.Appearance.apply();
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(env.body_classes.has('NB-st-order-date-author'), true);
    assert.equal(env.body_classes.has('NB-st-order-author-date'), false);
    assert.equal(order_opt('date-author').hasClass('NB-active'), true);
    assert.equal(env.Appearance.is_modified('titles'), true);
    assert.equal(env.Appearance.effective_pref('ss_order', 'split'), 'author-date');

    env.reader.story_layout = 'split';
    env.Appearance.apply();
    assert.equal(env.body_classes.has('NB-st-order-author-date'), true);
    assert.equal(env.body_classes.has('NB-st-order-date-author'), false);
    assert.equal([...env.body_classes].some((c) => c.startsWith('NB-ss-')), false);

    env.Appearance.change('split', 'ss_order', 'date-author');
    env.Appearance.apply();
    assert.equal(env.body_classes.has('NB-st-order-date-author'), true);

    // Back in List: verify Order visibility rules across toggles, styles, and single-line List.
    env.reader.story_layout = 'list';
    env.Appearance.apply();

    // Hides when Author is off or Date is off.
    env.Appearance.change('titles', 'st_author', 'off');
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(order_row().visible, false, 'Order hides when Author is off');
    env.Appearance.change('titles', 'st_author', 'on');
    env.Appearance.change('titles', 'st_time', 'off');
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(order_row().visible, false, 'Order hides when Date is off');
    env.Appearance.change('titles', 'st_time', 'on');
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(order_row().visible, true, 'Order reappears when both Author and Date are on');

    // Hides on Dateline even with Author & Date on.
    env.Appearance.choose_style('titles', 'dateline');
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(order_row().visible, false, 'Order hides on Dateline');

    // Hides on Inbox and Chip (st_meta == 'time'), even when Author is turned on.
    for (const time_style of ['inbox', 'chip']) {
        env.Appearance.choose_style('titles', time_style);
        env.Appearance.change('titles', 'st_author', 'on');
        env.Appearance.mark(list_menu, 'titles');
        assert.equal(order_row().visible, false, `Order hides on ${time_style} (st_meta=time) even with Author on`);
    }

    // Wire: hidden by default (st_author=off), shown when Author is turned on.
    env.Appearance.choose_style('titles', 'wire');
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(order_row().visible, false, 'Order hides on Wire when Author is off');
    env.Appearance.change('titles', 'st_author', 'on');
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(order_row().visible, true, 'Order shows on Wire when Author and Date are both on');

    // Fixed-geometry styles with inline Author + Date show Order when Author & Date are on.
    for (const [style_name, variant_id] of [
        ['timeline', 'default'],
        ['block', 'default'],
        ['gazette', 'front-page'],
        ['cover', 'default'],
        ['card', 'banner'],
        ['duplex', 'default'],
    ]) {
        env.Appearance.choose_style('titles', style_name, variant_id);
        env.Appearance.change('titles', 'st_author', 'on');
        env.Appearance.change('titles', 'st_time', 'on');
        env.Appearance.mark(list_menu, 'titles');
        assert.equal(order_row().visible, true, `Order shows on ${style_name}:${variant_id} when Author & Date are on`);
    }

    // Desktop single-line List hides Order; mobile ignores single-line List so Order stays visible.
    env.Appearance.choose_style('titles', 'standard');
    env.preferences.list_style = 'single';
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(order_row().visible, false, 'Order hides in desktop single-line List');
    env.body_classes.add('NB-mobile');
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(order_row().visible, true, 'Order stays visible on mobile even if list_style=single');
    env.body_classes.delete('NB-mobile');
    env.preferences.list_style = 'stacked';

    // Per-feed override customizability: customized st_place='split' and st_order='date-author'
    // carry across a per-feed Gazette override, and Reset restores Gazette's baseline while keeping the override.
    env.Appearance.choose_style('titles', 'standard');
    env.Appearance.change('titles', 'st_place', 'split');
    env.Appearance.change('titles', 'st_order', 'date-author');
    env.reader.active_feed = 'river:Design';
    env.Appearance.choose_style('titles', 'gazette');
    assert.equal(env.Appearance.current_style('titles').name, 'gazette');
    assert.equal(env.Appearance.effective_pref('st_place', 'titles'), 'split');
    assert.equal(env.Appearance.effective_pref('st_order', 'titles'), 'date-author');
    assert.equal(env.Appearance.is_modified('titles'), true);

    env.Appearance.reset_style('titles');
    assert.equal(env.Appearance.current_style('titles').name, 'gazette');
    assert.equal(env.Appearance.effective_pref('st_place', 'titles'), 'above');
    assert.equal(env.Appearance.effective_pref('st_order', 'titles'), 'author-date');
    assert.equal(env.Appearance.is_modified('titles'), false);
});

test('Split byline and Date · Author order DOM wrapper and CSS selectors cover stacked rows, Wire, Front Page, Section, Terminal, and narrow panes', () => {
    const title_view_js = fs.readFileSync(path.join(root, 'media/js/newsblur/views/story_title_view.js'), 'utf8');
    const titles_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles.css'), 'utf8');
    const options_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles_options.css'), 'utf8');
    const rows_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles_rows.css'), 'utf8');

    assert.match(title_view_js, /<div class="NB-storytitles-byline">[\s\S]*?<div class="NB-storytitles-meta">[\s\S]*?NB-storytitles-author[\s\S]*?story_date[\s\S]*?NB-storytitles-flags/);
    assert.match(titles_css, /\.NB-storytitles-meta\s*\{\s*display:\s*contents;\s*\}/);
    assert.match(titles_css, /content:\s*var\(--st-sep,\s*"\\00B7"\)/);

    assert.match(options_css, /\.NB-st-scope\.NB-st-place-split:not\(\.NB-st-site-off\):where\(:not\(\.NB-st-row-wire,[\s\S]*?\.NB-story-title\.NB-is-river[\s\S]*?"dot feed image"[\s\S]*?& \.NB-storytitles-meta\s*\{[\s\S]*?grid-template-areas:\s*"author date flags"[\s\S]*?"image dot feed"/);
    assert.match(options_css, /\.NB-st-scope\.NB-st-order-date-author:not\(\.NB-st-meta-time\):not\(\.NB-st-row-dateline\):not\(\.NB-st-row-wire\)[\s\S]*?grid-template-areas:\s*"feed date author flags"/);
    assert.match(options_css, /\.NB-st-scope\.NB-st-place-split\.NB-st-order-date-author:not\(\.NB-st-site-off\):not\(\.NB-st-meta-time\)[\s\S]*?grid-template-areas:\s*"date author flags"/);

    assert.match(rows_css, /\.NB-st-scope\.NB-st-row-wire\.NB-st-place-above\.NB-st-order-date-author[\s\S]*?--st-areas:\s*"dot feed title preview flags date author"/);
    assert.match(rows_css, /\.NB-st-scope\.NB-st-row-terminal &\s*\{\s*--st-sep:\s*"";/);
    assert.match(rows_css, /\.NB-st-scope:is\(\.NB-st-row-front,\s*\.NB-st-row-gazette\.NB-st-variant-front-page\)\.NB-st-order-date-author[\s\S]*?"dot date\s+author\s+flags"/);
    assert.match(rows_css, /\.NB-st-scope\.NB-st-row-section\.NB-st-order-date-author:not\(\.NB-st-meta-time\)[\s\S]*?:has\(\.NB-storytitles-kicker-site\) \.story_date::before/);
    assert.match(rows_css, /@container story-meta \(width < 17em\)/);
});


test('Image side (st_image_side / ss_image_side) switches Left/Right independently, hides when Image is hidden or fixed, and legacy Preferences inherit across Split, List, Magazine, and Grid', () => {
    const env = load_appearance_env({
        preferences: {
            density: 'compact',
            show_content_preview: 0,
            image_preview: 'none',
            story_layout: 'split',
            st_row: 'standard',
            sm_layout: 'standard',
            sg_card: 'standard',
            sm_preview: undefined,
            sg_preview: undefined,
            sm_image: undefined,
            sg_aspect: undefined,
        },
        story_layout: 'split',
    });

    // Legacy Preferences (density=compact, show_content_preview=0, image_preview=none) inherit across Split, List, Magazine, and Grid.
    assert.equal(env.Appearance.effective_pref('story_title_density', 'titles'), 'compact');
    assert.equal(env.Appearance.effective_pref('ss_density', 'split'), 'compact');
    assert.equal(env.Appearance.effective_pref('sm_spacing', 'magazine'), 'compact');
    assert.equal(env.Appearance.effective_pref('sg_spacing', 'grid'), 'compact');

    assert.equal(env.Appearance.effective_pref('show_content_preview', 'titles'), 'title');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'title');
    assert.equal(env.Appearance.effective_pref('sm_preview', 'magazine'), 'title');
    assert.equal(env.Appearance.effective_pref('sg_preview', 'grid'), 'title');

    assert.equal(env.Appearance.effective_pref('image_preview', 'titles'), 'none');
    assert.equal(env.Appearance.effective_pref('ss_image_preview', 'split'), 'none');
    assert.equal(env.Appearance.effective_pref('sm_image', 'magazine'), 'none');
    assert.equal(env.Appearance.effective_pref('sg_aspect', 'grid'), 'none');

    // Changing List image pins Magazine & Grid inherited image hide; changing List preview keeps
    // unset Split/Magazine/Grid following List until each view sets its own preview.
    env.Appearance.change('titles', 'show_content_preview', 'medium');
    env.Appearance.change_virtual('titles', 'st_image_tier', 'large');
    assert.equal(env.Appearance.effective_pref('sm_preview', 'magazine'), 'large');
    assert.equal(env.Appearance.effective_pref('sg_preview', 'grid'), 'medium');
    assert.equal(env.Appearance.effective_pref('sm_image', 'magazine'), 'none');
    assert.equal(env.Appearance.effective_pref('sg_aspect', 'grid'), 'none');
    assert.equal(env.Appearance.effective_pref('image_preview', 'titles'), 'large-right');
    assert.equal(env.Appearance.effective_pref('ss_image_preview', 'split'), 'none');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'medium');

    // Image side control visibility & Left/Right switching in List and Split.
    const list_menu = env.Appearance.attach({ append() {} }, 'titles');
    const side_row = (menu, key) => menu.find_all((n) => n.hasClass(`NB-appearance-control-${key}`))[0];
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(side_row(list_menu, 'st_image_side').visible, true, 'Image side shows when List has a side image');

    env.Appearance.change_virtual('titles', 'st_image_side', 'left');
    assert.equal(env.Appearance.effective_pref('image_preview', 'titles'), 'large-left', 'Switching to Left preserves large size');
    assert.equal(env.Appearance.effective_pref('ss_image_preview', 'split'), 'none', 'Split stays independent');

    // Hiding Image hides Image side.
    env.Appearance.change_virtual('titles', 'st_image_tier', 'none');
    env.Appearance.mark(list_menu, 'titles');
    assert.equal(side_row(list_menu, 'st_image_side').visible, false, 'Image side hides when Image is Hide');

    // Fixed-frame layouts and Wire hide Image side even when Image is shown.
    for (const [style_name, variant_id] of [
        ['wire', 'default'],
        ['timeline', 'default'],
        ['cover', 'default'],
        ['duplex', 'default'],
        ['gazette', 'front-page'],
        ['card', 'banner'],
    ]) {
        env.Appearance.choose_style('titles', style_name, variant_id);
        env.Appearance.mark(list_menu, 'titles');
        assert.equal(side_row(list_menu, 'st_image_side').visible, false, `Image side hides on ${style_name}:${variant_id}`);
    }

    // Split image side works independently.
    const split_menu = env.Appearance.attach({ append() {} }, 'split');
    env.Appearance.choose_style('split', 'standard');
    env.Appearance.change_virtual('split', 'ss_image_tier', 'small');
    env.Appearance.mark(split_menu, 'split');
    assert.equal(side_row(split_menu, 'ss_image_side').visible, true);
    env.Appearance.change_virtual('split', 'ss_image_side', 'left');
    assert.equal(env.Appearance.effective_pref('ss_image_preview', 'split'), 'small-left');
});

test('Preview Hide does not pin stale Medium onto unset Split, propagates across untouched sibling views, and suppresses expanded cluster previews', () => {
    // 1. Fresh user (base.html default show_content_preview: true) hides Preview in List/Mobile:
    // unset Split, Magazine, and Grid must all hide previews rather than freezing stale Medium.
    const from_list = load_appearance_env({
        preferences: {
            story_layout: 'split',
            show_content_preview: true,
            st_row: 'standard',
            sm_layout: 'standard',
            sg_card: 'standard',
            ss_content_preview: undefined,
            sm_preview: undefined,
            sg_preview: undefined,
        },
        reader: { story_layout: 'list', active_feed: '42' },
    });

    from_list.Appearance.change('titles', 'show_content_preview', 'title');
    assert.equal(from_list.preferences.ss_content_preview, undefined, 'List preview Hide must not pin stale Medium onto unset Split');
    assert.equal(from_list.Appearance.effective_pref('show_content_preview', 'titles'), 'title');
    assert.equal(from_list.Appearance.effective_pref('ss_content_preview', 'split'), 'title');
    assert.equal(from_list.Appearance.effective_pref('sm_preview', 'magazine'), 'title');
    assert.equal(from_list.Appearance.effective_pref('sg_preview', 'grid'), 'title');

    from_list.reader.story_layout = 'split';
    from_list.Appearance.apply();
    assert.equal(from_list.body_classes.has('NB-content-preview-title'), true);
    assert.equal(from_list.body_classes.has('NB-content-preview-medium'), false);

    // Explicitly setting Split preview afterwards diverges Split cleanly while List stays hidden.
    from_list.Appearance.change('split', 'ss_content_preview', 'small');
    assert.equal(from_list.Appearance.effective_pref('ss_content_preview', 'split'), 'small');
    assert.equal(from_list.Appearance.effective_pref('show_content_preview', 'titles'), 'title');

    // 2. Fresh user (base.html default show_content_preview: true) hides Preview in Desktop Split:
    // untouched List/Mobile, Magazine, and Grid must follow Hide until explicitly customized.
    const from_split = load_appearance_env({
        preferences: {
            story_layout: 'split',
            show_content_preview: true,
            st_row: 'standard',
            sm_layout: 'standard',
            sg_card: 'standard',
            ss_content_preview: undefined,
            sm_preview: undefined,
            sg_preview: undefined,
        },
        reader: { story_layout: 'split', active_feed: '42' },
    });

    from_split.Appearance.change('split', 'ss_content_preview', 'title');
    assert.equal(from_split.Appearance.effective_pref('ss_content_preview', 'split'), 'title');
    assert.equal(from_split.Appearance.effective_pref('show_content_preview', 'titles'), 'title');
    assert.equal(from_split.Appearance.effective_pref('sm_preview', 'magazine'), 'title');
    assert.equal(from_split.Appearance.effective_pref('sg_preview', 'grid'), 'title');

    from_split.body_classes.add('NB-mobile');
    from_split.Appearance.apply();
    assert.equal(from_split.body_classes.has('NB-content-preview-title'), true);
    assert.equal(from_split.body_classes.has('NB-content-preview-medium'), false);

    // Explicitly setting List/Mobile preview to 'medium' diverges List cleanly while Split stays hidden.
    from_split.Appearance.change('titles', 'show_content_preview', 'medium');
    assert.equal(from_split.Appearance.effective_pref('show_content_preview', 'titles'), 'medium');
    assert.equal(from_split.Appearance.effective_pref('ss_content_preview', 'split'), 'title');

    // 3. Legacy 'none' value normalizes to 'title' in both List and Split.
    const legacy_none = load_appearance_env({
        preferences: { show_content_preview: 'none', ss_content_preview: undefined },
        reader: { story_layout: 'split', active_feed: '42' },
    });
    assert.equal(legacy_none.Appearance.effective_pref('show_content_preview', 'titles'), 'title');
    assert.equal(legacy_none.Appearance.effective_pref('ss_content_preview', 'split'), 'title');

    // 4. Expanded cluster rows in story_title_view.js must skip rendering content previews when Preview is hidden.
    const underscore_file = fs
        .readdirSync(path.join(root, 'media/js/vendor'))
        .find((name) => /^underscore-.*\.js$/.test(name) && !name.includes('string'));
    const underscore_src = fs.readFileSync(path.join(root, 'media/js/vendor', underscore_file), 'utf8');
    const story_title_src = fs.readFileSync(path.join(root, 'media/js/newsblur/views/story_title_view.js'), 'utf8');
    let StoryTitleProto = null;
    const appended_html = [];
    const jq_stub = (input) => {
        if (typeof input === 'string' && input.trim().startsWith('<')) {
            let text_val = '';
            return {
                html_src: input,
                html(v) { text_val = String(v || ''); return this; },
                text() { return text_val; },
                append(child) { appended_html.push(child.html_src || ''); return this; },
            };
        }
        return {
            length: 0,
            remove() {},
            append(child) { appended_html.push(child.html_src || ''); return this; },
        };
    };
    const st_ctx = {
        window: { location: { protocol: 'https:' } },
        document: {},
        $: jq_stub,
        gettext: (s) => s,
        ngettext: (s, p, n) => (n === 1 ? s : p),
        interpolate: (fmt) => fmt,
        Backbone: {
            View: {
                extend(proto) {
                    StoryTitleProto = proto;
                    return function () {};
                },
            },
        },
        NEWSBLUR: {
            Views: {},
            Globals: { is_archive: true },
            Preferences: { story_clustering: true, cluster_preview_style: 'expanded' },
            assets: {
                preference: (k) => st_ctx.NEWSBLUR.Preferences[k],
                get_feed: () => ({ get: () => 'Test Feed' }),
                view_setting: () => 'split',
            },
            reader: { active_feed: '42', get_unread_view_score: () => 0 },
            Appearance: {
                linear_pref: () => current_cluster_preview,
            },
        },
    };
    let current_cluster_preview = 'title';
    vm.createContext(st_ctx);
    vm.runInContext(underscore_src, st_ctx);
    st_ctx._.string = {
        startsWith: (s, p) => String(s || '').startsWith(p),
        trim: (s) => String(s || '').trim(),
        prune: (s, n, suff) => (s.length > n ? s.slice(0, n) + suff : s),
    };
    st_ctx.$.favicon_html = () => '<img class="feed_favicon">';
    vm.runInContext(story_title_src, st_ctx);

    const view = Object.assign(Object.create(StoryTitleProto), {
        options: {},
        $: () => ({ length: 0, remove() {}, first() { return this; }, after() { return this; } }),
        $el: { append(node) { return node; } },
        model: {
            get(key) {
                if (key === 'cluster_stories') {
                    return [{
                        story_hash: '42:child1',
                        story_feed_id: 42,
                        story_title: 'Clustered Headline',
                        story_content: '<p>This summary must be hidden when show_content_preview is title.</p>',
                        story_authors: 'Jane',
                        score: 0,
                        cluster_tier: 'title',
                    }];
                }
                return null;
            },
        },
        show_image_preview: () => false,
    });

    current_cluster_preview = 'title';
    appended_html.length = 0;
    view.render_cluster_sources();
    assert.equal(appended_html.length, 1);
    assert.doesNotMatch(appended_html[0], /NB-storytitles-content-preview/, 'Expanded cluster row must omit preview when Preview is Hide');

    current_cluster_preview = 'medium';
    appended_html.length = 0;
    view.render_cluster_sources();
    assert.equal(appended_html.length, 1);
    assert.match(appended_html[0], /NB-storytitles-content-preview/, 'Expanded cluster row renders preview when Preview is enabled');
});

test('FeedOptionsPopover V6 appearance row renders summary chips, hides empty Reading on Dashboard, and opens Style anchored cleanly on Dashboard and reader views', () => {
    // 1. Appearance.open_area skips story-header/taskbar triggers hidden behind #NB-splash and uses dashboard fallback anchor.
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            ss_row: 'standard',
            ss_content_preview: 'title',
            st_row: 'wire',
            show_content_preview: 'small',
            view_settings: {},
        },
        reader: {
            story_layout: 'split',
            active_feed: null,
            flags: { splash_page_frontmost: true },
        },
    });
    const dashboard_btn = {
        tag: 'span',
        length: 1,
        outerHeight: () => 24,
        outerWidth: () => 118,
        filter: () => dashboard_btn,
        first: () => dashboard_btn,
        is: (sel) => sel.includes('.NB-feedbar-options'),
    };
    const fallback = {
        anchor: () => dashboard_btn,
        placement: '-bottom right',
        offset: { top: 38, left: -118 },
        overlay_top: true,
        overlay_bottom: false,
        view_layout: 'split',
    };
    // Verify summary helper exists and reports Layout, Style, Override, and Preview accurately.
    assert.equal(typeof env.Appearance.titles_summary, 'function', 'Appearance.titles_summary must exist');
    assert.deepEqual(JSON.parse(JSON.stringify(env.Appearance.titles_summary('split', { on_dashboard: true }))), {
        area: 'split',
        layout: 'split',
        layout_label: 'Split',
        style_name: 'standard',
        style_label: 'Standard',
        is_override: false,
        preview_label: 'Hide preview',
    });

    env.Appearance.open_area('split', fallback);
    assert.equal(env.created_popovers.length, 1);
    assert.equal(env.created_popovers[0].kind, 'AppearancePopover');
    assert.equal(env.created_popovers[0].opts.area, 'split');
    assert.equal(env.created_popovers[0].opts.anchor(), dashboard_btn);
    assert.equal(env.created_popovers[0].opts.view_layout, 'split');

    // Switching to Story tab on Dashboard also falls back to the dashboard anchor instead of hidden .NB-taskbar-options.
    env.Appearance.open_area('detail', fallback);
    assert.equal(env.created_popovers.length, 2);
    assert.equal(env.created_popovers[1].kind, 'StoryOptionsPopover');
    assert.equal(env.created_popovers[1].opts.anchor(), dashboard_btn);

    // 2. FeedOptionsPopover renders V6 appearance row, omits empty Reading section when show_markscroll=false (Dashboard),
    // and clicking the V6 row closes the filter popover and opens Appearance for the active titles area.
    const underscore_file = fs
        .readdirSync(path.join(root, 'media/js/vendor'))
        .find((name) => /^underscore-.*\.js$/.test(name) && !name.includes('string'));
    const underscore_src = fs.readFileSync(path.join(root, 'media/js/vendor', underscore_file), 'utf8');
    const feed_opts_src = fs.readFileSync(path.join(root, 'media/js/newsblur/views/feed_options_popover.js'), 'utf8');

    let FeedOptionsProto = null;
    const opened_areas = [];
    function make_dom_node(tag, attrs, children) {
        if (typeof attrs === 'string' || Array.isArray(attrs)) {
            children = attrs;
            attrs = {};
        }
        const flat = (Array.isArray(children) ? children : [children]).flat(Infinity).filter(Boolean);
        return {
            tag,
            className: (attrs && attrs.className) || '',
            attrs: Object.assign({}, attrs || {}),
            text: typeof children === 'string' ? children : '',
            children: flat,
            find_all(pred, acc = []) {
                if (pred(this)) acc.push(this);
                for (const c of this.children) {
                    if (c && typeof c.find_all === 'function') c.find_all(pred, acc);
                }
                return acc;
            },
        };
    }
    const feeds_trigger_stub = {
        length: 1,
        outerHeight: () => 28,
        outerWidth: () => 24,
        filter: () => feeds_trigger_stub,
        first: () => feeds_trigger_stub,
    };
    const anchor_stub = {
        length: 1,
        outerHeight: () => 24,
        outerWidth: () => 118,
        width: () => 118,
        filter: () => anchor_stub,
        first: () => anchor_stub,
        removeClass: () => anchor_stub,
    };
    let feeds_trigger_visible = true;
    const empty_jq_stub = { length: 0, filter: () => empty_jq_stub, first: () => empty_jq_stub };
    const fp_ctx = {
        window: {},
        document: {},
        $: Object.assign(
            (arg) => {
                if (arg === '.NB-appearance-trigger-feeds' && feeds_trigger_visible) return feeds_trigger_stub;
                if (arg === anchor_stub) return anchor_stub;
                return empty_jq_stub;
            },
            { make: make_dom_node }
        ),
        gettext: (s) => s,
        ngettext: (s, p, n) => (n === 1 ? s : p),
        interpolate: (fmt) => fmt,
        Inflector: { commas: (n) => String(n) },
        NEWSBLUR: {
            Globals: { is_archive: true },
            Preferences: { story_layout: 'grid' },
            utils: { make_feed_chooser: () => make_dom_node('select', {}) },
            assets: { active_feed: null, get_feed: () => null },
            reader: { active_feed: null, active_folder: null, story_layout: 'grid', is_timeless_feed: () => false },
            app: { story_titles_header: { $: () => anchor_stub } },
            Appearance: {
                active_linear_area: () => 'titles',
                active_titles_area: () => 'grid',
                titles_summary: (area_name) => {
                    const resolved = area_name || 'grid';
                    return {
                        area: resolved,
                        layout: resolved === 'titles' ? 'list' : resolved,
                        layout_label: resolved === 'titles' ? 'List' : 'Grid',
                        style_name: 'wire',
                        style_label: 'Wire',
                        is_override: resolved === 'grid',
                        preview_label: 'Hide preview',
                    };
                },
                open_area: (area, fb) => opened_areas.push({ area, fallback: fb }),
            },
            ReaderPopover: {
                extend(proto) {
                    FeedOptionsProto = proto;
                    return function () {};
                },
                prototype: { render() {} },
            },
        },
    };
    vm.createContext(fp_ctx);
    vm.runInContext(underscore_src, fp_ctx);
    fp_ctx._.string = { contains: (s, sub) => String(s || '').includes(sub) };
    vm.runInContext(feed_opts_src, fp_ctx);

    // Dashboard instance: show_markscroll=false, on_dashboard=truthy
    let rendered_tree = null;
    const dash_pop = Object.assign(Object.create(FeedOptionsProto), {
        options: {
            feed_id: 'river:',
            anchor: anchor_stub,
            on_dashboard: { $: () => anchor_stub },
            show_markscroll: false,
            show_readfilter: true,
            show_order: true,
        },
        $el: { html(node) { rendered_tree = node; } },
        close(cb) { if (cb) cb(); },
    });
    dash_pop.render();

    const appearance_sec = rendered_tree.find_all((n) => n.className.includes('NB-popover-section-appearance'));
    assert.equal(appearance_sec.length, 1, 'Dashboard FeedOptionsPopover must render V6 appearance section');
    const chips = appearance_sec[0]
        .find_all((n) => n.className.split(/\s+/).includes('NB-filter-popover-appearance-chip'))
        .map((n) => n.text);
    assert.deepEqual(chips, ['List', 'Wire', 'Hide preview']);
    const reading_titles = rendered_tree.find_all((n) => n.className.includes('NB-popover-section-title') && n.text === 'Reading');
    assert.equal(reading_titles.length, 0, 'Empty Reading section must not render when show_markscroll is false');

    dash_pop.open_style_menu({ preventDefault() {}, stopPropagation() {} });
    assert.equal(opened_areas.length, 1);
    assert.equal(opened_areas[0].area, 'titles', 'Dashboard V6 opens the active linear area styling dashboard rows');
    assert.equal(opened_areas[0].fallback.view_layout, 'list');
    assert.equal(opened_areas[0].fallback.placement, '-bottom');
    assert.equal(opened_areas[0].fallback.anchor(), feeds_trigger_stub, 'Dashboard V6 anchors to the sidebar Feeds style button when visible');

    // When sidebar is collapsed (Feeds style trigger hidden), Dashboard V6 falls back cleanly to its own anchor.
    feeds_trigger_visible = false;
    dash_pop.open_style_menu({ preventDefault() {}, stopPropagation() {} });
    assert.equal(opened_areas.length, 2);
    assert.equal(opened_areas[1].fallback.anchor(), anchor_stub);
    feeds_trigger_visible = true;

    // Regular feed instance: show_markscroll=true, on_dashboard=false
    const feed_pop = Object.assign(Object.create(FeedOptionsProto), {
        options: {
            feed_id: 'river:Tech',
            anchor: anchor_stub,
            on_dashboard: false,
            show_markscroll: true,
            show_readfilter: true,
            show_order: true,
        },
        $el: { html(node) { rendered_tree = node; } },
        close(cb) { if (cb) cb(); },
    });
    feed_pop.render();
    const feed_reading = rendered_tree.find_all((n) => n.className.includes('NB-popover-section-title') && n.text === 'Reading');
    assert.equal(feed_reading.length, 1, 'Reading section renders when show_markscroll is true');
    const feed_chips = rendered_tree.find_all((n) => n.className.split(/\s+/).includes('NB-filter-popover-appearance-chip'));
    assert.deepEqual(feed_chips.map((n) => n.text), ['Grid', 'Wire', 'Hide preview']);
    assert.equal(feed_chips[1].className.includes('NB-is-override'), true, 'Overridden style chip gets NB-is-override class');

    feed_pop.open_style_menu({ preventDefault() {}, stopPropagation() {} });
    assert.equal(opened_areas.length, 3);
    assert.equal(opened_areas[2].area, 'titles');
});

test('FeedOptionsPopover Compact Inspector collapses disclosures by default, surfaces Premium Archive callouts/routing, and keeps live summaries accurate', () => {
    const underscore_file = fs
        .readdirSync(path.join(root, 'media/js/vendor'))
        .find((name) => /^underscore-.*\.js$/.test(name) && !name.includes('string'));
    const underscore_src = fs.readFileSync(path.join(root, 'media/js/vendor', underscore_file), 'utf8');
    const feed_opts_src = fs.readFileSync(path.join(root, 'media/js/newsblur/views/feed_options_popover.js'), 'utf8');

    let FeedOptionsProto = null;
    const modal_highlights = [];
    function make_dom_node(tag, attrs, children) {
        if (typeof attrs === 'string' || Array.isArray(attrs)) {
            children = attrs;
            attrs = {};
        }
        const flat = (Array.isArray(children) ? children : [children]).flat(Infinity).filter(Boolean);
        return {
            tag,
            className: (attrs && attrs.className) || '',
            attrs: Object.assign({}, attrs || {}),
            text: typeof children === 'string' ? children : '',
            children: flat,
            has_class(cls) {
                return this.className.split(/\s+/).includes(cls);
            },
            find_all(pred, acc = []) {
                if (pred(this)) acc.push(this);
                for (const c of this.children) {
                    if (c && typeof c.find_all === 'function') c.find_all(pred, acc);
                }
                return acc;
            },
        };
    }

    function make_jq_node(initial_classes = [], text_val = '') {
        const classes = new Set(initial_classes);
        const attrs = {};
        let text = text_val;
        let closest_map = {};
        return {
            length: 1,
            _classes: classes,
            _attrs: attrs,
            get _text() { return text; },
            hasClass(c) { return classes.has(c); },
            addClass(c) { c.split(/\s+/).filter(Boolean).forEach((k) => classes.add(k)); return this; },
            removeClass(c) { c.split(/\s+/).filter(Boolean).forEach((k) => classes.delete(k)); return this; },
            toggleClass(c, state) {
                const on = state === undefined ? !classes.has(c) : !!state;
                if (on) classes.add(c);
                else classes.delete(c);
                return this;
            },
            attr(k, v) {
                if (v === undefined) return attrs[k];
                attrs[k] = v;
                return this;
            },
            text(v) {
                if (v === undefined) return text;
                text = String(v);
                return this;
            },
            closest(sel) { return closest_map[sel] || { length: 0 }; },
            _set_closest(sel, target) { closest_map[sel] = target; },
        };
    }

    const empty_jq_stub = {
        length: 0,
        filter: () => empty_jq_stub,
        first: () => empty_jq_stub,
        toggleClass: () => empty_jq_stub,
        text: () => empty_jq_stub,
        closest: () => empty_jq_stub,
    };
    const fake_feed = {
        id: 42,
        is_feed: () => true,
        get: (k) => ({
            num_subscribers: 14820,
            average_stories_per_month: 42,
            archive_count: 3891,
            is_push: true,
            updated: '12m',
            min_to_decay: 15,
            auto_mark_read_days: null,
        })[k],
    };
    const prefs = {
        story_clustering: true,
        cluster_mode: 'related',
        cluster_preview_style: 'single_line',
        cluster_mark_read: false,
    };
    const fp_ctx = {
        window: {},
        document: {},
        $: Object.assign(
            (arg) => (arg && arg.length === 1 ? arg : empty_jq_stub),
            { make: make_dom_node }
        ),
        gettext: (s) => s,
        ngettext: (s, p, n) => (n === 1 ? s : p),
        interpolate: (fmt, obj) => fmt.replace(/%\((\w+)\)s/g, (_, k) => (obj && obj[k] !== undefined ? obj[k] : '')),
        Inflector: { commas: (n) => Number(n).toLocaleString('en-US') },
        NEWSBLUR: {
            Globals: { is_archive: false },
            Preferences: { story_layout: 'split', days_of_unread: 14 },
            utils: {
                make_feed_chooser: () => make_dom_node('select', { className: 'NB-modal-feed-chooser' }),
                calculate_update_interval: (m) => m + ' min',
            },
            Views: {
                FeedNotificationView: function () {
                    this.render = () => ({ $el: make_dom_node('div', { className: 'NB-feed-notification' }) });
                },
            },
            assets: {
                active_feed: fake_feed,
                get_feed: () => fake_feed,
                preference: (k) => prefs[k],
            },
            reader: {
                active_feed: 42,
                active_folder: null,
                story_layout: 'split',
                flags: { date_filter_start: '', date_filter_end: '' },
                is_timeless_feed: () => false,
                open_premium_upgrade_modal: (opts) => modal_highlights.push(opts.highlight_feature),
            },
            app: { story_titles_header: { $: () => empty_jq_stub } },
            Appearance: {
                active_linear_area: () => 'split',
                titles_summary: () => ({
                    area: 'split',
                    layout: 'split',
                    layout_label: 'Split',
                    style_name: 'standard',
                    style_label: 'Standard',
                    is_override: false,
                    preview_label: 'Medium preview',
                }),
            },
            ReaderPopover: {
                extend(proto) {
                    FeedOptionsProto = proto;
                    return function () {};
                },
                prototype: { render() {} },
            },
        },
    };
    vm.createContext(fp_ctx);
    vm.runInContext(underscore_src, fp_ctx);
    fp_ctx._.string = { contains: (s, sub) => String(s || '').includes(sub) };
    vm.runInContext(feed_opts_src, fp_ctx);

    let rendered_tree = null;
    function make_instance(opts) {
        return Object.assign(Object.create(FeedOptionsProto), {
            options: Object.assign({
                feed_id: 42,
                on_dashboard: false,
                show_markscroll: true,
                show_readfilter: true,
                show_order: true,
            }, opts),
            $el: { html(node) { rendered_tree = node; } },
            close(cb) { if (cb) cb(); },
        });
    }

    // 1. Non-archive Feed: all three disclosures start collapsed and all three Premium Archive callouts render.
    const non_archive_feed = make_instance({ feed_id: 42 });
    non_archive_feed.render();

    const date_disc = rendered_tree.find_all((n) => n.has_class('NB-fp-disclosure-date'))[0];
    const auto_disc = rendered_tree.find_all((n) => n.has_class('NB-fp-disclosure-auto-mark-read'))[0];
    const cluster_disc = rendered_tree.find_all((n) => n.has_class('NB-fp-disclosure-clustering'))[0];
    assert.ok(date_disc && !date_disc.has_class('NB-open'), 'Date range disclosure starts collapsed when no date filter is active');
    assert.ok(auto_disc && !auto_disc.has_class('NB-open'), 'Auto mark read disclosure starts collapsed by default');
    assert.ok(cluster_disc && !cluster_disc.has_class('NB-open'), 'Story clustering disclosure starts collapsed by default');

    assert.equal(date_disc.has_class('NB-fp-archive-feature'), true, 'Date range gets Premium Archive feature highlight for non-archive users');
    assert.equal(auto_disc.has_class('NB-fp-archive-feature'), true, 'Auto mark read gets Premium Archive feature highlight for non-archive users');
    const cluster_read_sec = rendered_tree.find_all((n) => n.has_class('NB-clustering-read-section'))[0];
    assert.equal(cluster_read_sec.has_class('NB-fp-archive-callout'), true, 'Cluster mark-read sub-section gets Premium Archive callout for non-archive users');
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-date-filter-upgrade-notice')).length, 1);
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-auto-mark-read-upgrade-notice')).length, 1);
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-clustering-upgrade-notice')).length, 1);
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-fp-live-pill')).length, 1, 'Feed with is_push renders compact Live pill in stats strip');

    // Clicking each Premium Archive notice routes to the matching highlight_feature in the upgrade modal.
    for (const [cls, expected] of [
        ['NB-date-filter-upgrade-notice', 'date-filter'],
        ['NB-auto-mark-read-upgrade-notice', 'auto-mark-read'],
        ['NB-clustering-upgrade-notice', 'clustering'],
    ]) {
        const notice_jq = make_jq_node([cls, 'NB-premium-link']);
        non_archive_feed.open_premium_modal({ currentTarget: notice_jq, preventDefault() {}, stopPropagation() {} });
        assert.equal(modal_highlights[modal_highlights.length - 1], expected);
    }

    // Clicking disclosure toggles NB-open + aria-expanded, while clicking a nested Premium Archive link does not toggle it.
    const disc_jq = make_jq_node(['NB-fp-disclosure']);
    const btn_jq = make_jq_node(['NB-fp-disclosure-btn']);
    btn_jq._set_closest('.NB-fp-disclosure', disc_jq);
    const link_target = make_jq_node(['NB-archive-badge']);
    link_target._set_closest('.NB-premium-link', make_jq_node(['NB-premium-link']));
    non_archive_feed.toggle_disclosure({ target: link_target, currentTarget: btn_jq, preventDefault() {}, stopPropagation() {} });
    assert.equal(disc_jq.hasClass('NB-open'), false, 'Clicking Premium Archive link inside disclosure header must not toggle disclosure');
    non_archive_feed.toggle_disclosure({ target: btn_jq, currentTarget: btn_jq, preventDefault() {}, stopPropagation() {} });
    assert.equal(disc_jq.hasClass('NB-open'), true, 'Clicking disclosure header expands it');
    assert.equal(btn_jq.attr('aria-expanded'), 'true');

    // 2. Archive user with active date filter: zero upgrade callouts, date disclosure auto-opens, live summaries update accurately.
    fp_ctx.NEWSBLUR.Globals.is_archive = true;
    fp_ctx.NEWSBLUR.reader.flags.date_filter_start = non_archive_feed.get_date_string(7);
    const archive_feed = make_instance({ feed_id: 42 });
    archive_feed.render();
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-fp-archive-feature')).length, 0);
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-fp-archive-callout')).length, 0);
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-fp-disclosure-date'))[0].has_class('NB-open'), true, 'Active date filter auto-opens Date range disclosure');

    const date_sum_jq = make_jq_node(['NB-fp-date-summary']);
    const auto_sum_jq = make_jq_node(['NB-fp-auto-mark-summary']);
    const cluster_sum_jq = make_jq_node(['NB-fp-clustering-summary']);
    archive_feed.$ = (sel) => {
        if (sel === '.NB-fp-date-summary') return date_sum_jq;
        if (sel === '.NB-fp-auto-mark-summary') return auto_sum_jq;
        if (sel === '.NB-fp-clustering-summary') return cluster_sum_jq;
        return empty_jq_stub;
    };
    archive_feed.update_date_summary(archive_feed.get_date_string(7), '');
    assert.equal(date_sum_jq._text, 'Past 1w');
    assert.equal(date_sum_jq.hasClass('NB-is-active'), true);

    archive_feed.update_auto_mark_summary('never', 0);
    assert.equal(auto_sum_jq._text, 'Never');
    assert.equal(auto_sum_jq.hasClass('NB-is-purple'), true);
    archive_feed.update_auto_mark_summary('default', 14);
    assert.equal(auto_sum_jq._text, '14d');
    assert.equal(auto_sum_jq.hasClass('NB-is-active'), false);

    archive_feed.update_clustering_ui();
    assert.equal(cluster_sum_jq._text, 'Match + Related');
    assert.equal(cluster_sum_jq.hasClass('NB-is-active'), true);
    prefs.story_clustering = false;
    archive_feed.update_clustering_ui();
    assert.equal(cluster_sum_jq._text, 'Off');
    assert.equal(cluster_sum_jq.hasClass('NB-is-active'), false);

    // 3. Dashboard module date filters persist rolling presets per module, reload the module in place,
    // and auto-expand Date range only on modules that have a saved date filter.
    const saved_dashboard_dates = {};
    const dashboard_reloads = [];
    fp_ctx.NEWSBLUR.reader.flags.date_filter_start = '';
    fp_ctx.NEWSBLUR.reader.flags.date_filter_end = '';
    fp_ctx.NEWSBLUR.assets.dashboard_date_filter = (fid) => {
        const entry = saved_dashboard_dates[fid] || { start: '', end: '' };
        const days_map = { '1d': 1, '1w': 7, '1m': 30, '1y': 365 };
        const resolve = (v) => (days_map[v] ? archive_feed.get_date_string(days_map[v]) : v);
        return {
            start: entry.start,
            end: entry.end,
            resolved_start: resolve(entry.start),
            resolved_end: resolve(entry.end),
        };
    };
    fp_ctx.NEWSBLUR.assets.set_dashboard_date_filter = (fid, start, end) => {
        saved_dashboard_dates[fid] = { start, end };
    };

    const start_input = Object.assign(make_jq_node(['NB-date-start']), {
        _val: '',
        val(v) { if (v === undefined) return this._val; this._val = String(v); return this; },
    });
    const end_input = Object.assign(make_jq_node(['NB-date-end']), {
        _val: '',
        val(v) { if (v === undefined) return this._val; this._val = String(v); return this; },
    });
    const dash_date_summary = make_jq_node(['NB-fp-date-summary']);
    const fake_dashboard = {
        options_template() { dashboard_reloads.push('options_template'); },
        load_stories() { dashboard_reloads.push('load_stories'); },
        $: () => make_jq_node(['NB-feedbar-options']),
    };
    const dash_pop = make_instance({ feed_id: 'river:', on_dashboard: fake_dashboard, show_markscroll: false });
    dash_pop.$ = (sel) => {
        if (sel === '.NB-date-start') return start_input;
        if (sel === '.NB-date-end') return end_input;
        if (sel === '.NB-fp-date-summary') return dash_date_summary;
        return empty_jq_stub;
    };
    dash_pop.render();
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-fp-disclosure-date'))[0].has_class('NB-open'), false);

    dash_pop.change_date_filter_duration({
        currentTarget: make_jq_node(['NB-date-filter-duration', 'NB-date-filter-end-1year']),
        preventDefault() {},
        stopPropagation() {},
    });
    assert.deepEqual(saved_dashboard_dates['river:'], { start: '', end: '1y' }, 'Dashboard preset persists rolling token 1y');
    assert.deepEqual(dashboard_reloads, ['options_template', 'load_stories'], 'Dashboard reloads module header and stories in place');
    assert.equal(fp_ctx.NEWSBLUR.reader.flags.date_filter_end, '', 'Dashboard date filter must not leak into main reader flags');
    assert.equal(dash_date_summary._text, 'Older than 1y');

    // Re-rendering the popover on river: auto-opens Date range; river:Tech stays collapsed.
    dash_pop.render();
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-fp-disclosure-date'))[0].has_class('NB-open'), true);
    const other_dash = make_instance({ feed_id: 'river:Tech', on_dashboard: fake_dashboard, show_markscroll: false });
    other_dash.render();
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-fp-disclosure-date'))[0].has_class('NB-open'), false);

    // Clearing the Dashboard date filter clears persisted values and reloads the module.
    dash_pop.clear_date_range();
    assert.deepEqual(saved_dashboard_dates['river:'], { start: '', end: '' });
    assert.equal(dash_date_summary._text, 'Any date');
    assert.equal(dashboard_reloads.length, 4);

    // 4. Auto mark read settings gear routes All Site Stories (river:) to Preferences -> Behavior,
    // real folders to folder settings, feeds to feed settings, and hides Auto mark read on virtual rivers.
    const opened_modals = [];
    fp_ctx.NEWSBLUR.reader.open_preferences_modal = (opts) => opened_modals.push({ kind: 'prefs', opts });
    fp_ctx.NEWSBLUR.reader.open_feed_exception_modal = (id, opts) => opened_modals.push({ kind: 'exception', id, opts });

    dash_pop.open_auto_mark_read({ preventDefault() {}, stopPropagation() {} });
    assert.deepEqual(JSON.parse(JSON.stringify(opened_modals[0])), {
        kind: 'prefs',
        opts: { tab: 'behavior', scroll_to: 'days_of_unread' },
    });

    other_dash.open_auto_mark_read({ preventDefault() {}, stopPropagation() {} });
    assert.deepEqual(JSON.parse(JSON.stringify(opened_modals[1])), {
        kind: 'exception',
        id: 'Tech',
        opts: { folder_title: 'Tech', scroll_to_auto_mark_read: true },
    });

    archive_feed.open_auto_mark_read({ preventDefault() {}, stopPropagation() {} });
    assert.deepEqual(JSON.parse(JSON.stringify(opened_modals[2])), {
        kind: 'exception',
        id: 42,
        opts: { scroll_to_auto_mark_read: true },
    });

    const infrequent_pop = make_instance({ feed_id: 'river:infrequent', on_dashboard: fake_dashboard, show_markscroll: false });
    infrequent_pop.render();
    assert.equal(rendered_tree.find_all((n) => n.has_class('NB-popover-section-auto-mark-read')).length, 0,
        'Virtual rivers like river:infrequent must not render Auto mark read');
});

test('DashboardRiver.new_story rejects realtime RSS inserts for Timeless Reads, Trending, saved searches, and past date-filtered modules', () => {
    const underscore_file = fs
        .readdirSync(path.join(root, 'media/js/vendor'))
        .find((name) => /^underscore-.*\.js$/.test(name) && !name.includes('string'));
    const underscore_src = fs.readFileSync(path.join(root, 'media/js/vendor', underscore_file), 'utf8');
    const dash_river_src = fs.readFileSync(path.join(root, 'media/js/newsblur/views/dashboard_river_view.js'), 'utf8');

    let DashRiverProto = null;
    const inserted = [];
    const saved_dates = {};
    const ctx = {
        window: {},
        document: {},
        Backbone: {
            View: {
                extend(proto) {
                    DashRiverProto = proto;
                    return function () {};
                },
            },
        },
        NEWSBLUR: {
            Views: {},
            Globals: { is_archive: true },
            reader: { flags: {} },
            assets: {
                folders: {
                    feed_ids_in_folder: () => [101, 202],
                    feeds_with_unreads: () => [{ id: 101 }],
                },
                get_folder: () => null,
                get_feed: (id) => ({
                    id: parseInt(id, 10),
                    get: (k) => (k === 'num_subscribers' ? 10 : k === 'is_daily_briefing' ? false : 0),
                }),
                is_starred_river_id: (rid) => rid === 'starred' || String(rid).startsWith('starred:'),
                dashboard_target_river_id: (rid) => {
                    if (String(rid).startsWith('search:')) {
                        return rid.substring('search:'.length, rid.lastIndexOf(':'));
                    }
                    return rid;
                },
                dashboard_date_filter: (rid) => saved_dates[rid] || { resolved_start: '', resolved_end: '' },
                view_setting: (rid, k) => (k === 'order' ? 'newest' : k === 'dashboard_count' ? 5 : 'unread'),
                add_dashboard_story: (hash, stories) => inserted.push({ hash, river: stories.river_id }),
            },
        },
    };
    vm.createContext(ctx);
    vm.runInContext(underscore_src, ctx);
    ctx._.string = {
        startsWith: (s, p) => String(s || '').startsWith(p),
        contains: (s, sub) => String(s || '').includes(sub),
    };
    vm.runInContext(dash_river_src, ctx);

    const now_ts = Math.floor(Date.now() / 1000) - 30;
    function run_new_story(river_id) {
        const view = Object.assign(Object.create(DashRiverProto), {
            model: { get: (k) => (k === 'river_id' ? river_id : null) },
            options: {
                dashboard_stories: {
                    river_id,
                    last: () => ({ get: () => now_ts - 86400 * 365 }),
                },
            },
        });
        view.new_story('101:abcdef', now_ts);
    }

    // Curated rivers and saved searches must never accept live All Site Stories inserts.
    for (const rid of [
        'trending:timeless_reads',
        'timeless:ai',
        'trending:good_reads',
        'trending:long_reads',
        'trending:well_read',
        'river:read',
        'search:river::ai',
    ]) {
        run_new_story(rid);
    }
    assert.deepEqual(inserted, [], 'Curated rivers and saved searches must not receive realtime RSS inserts');

    // A Dashboard river with an older-than date filter must reject today's live story.
    saved_dates['river:'] = { resolved_start: '', resolved_end: '2025-12-28' };
    run_new_story('river:');
    assert.deepEqual(inserted, [], 'Date-filtered river ending in the past must reject realtime stories');

    // Ordinary unfiltered All Site Stories still receives realtime RSS stories normally.
    delete saved_dates['river:'];
    run_new_story('river:');
    assert.equal(inserted.length, 1);
    assert.equal(inserted[0].hash, '101:abcdef');
});

test('Use as default (promote_style_to_default) promotes the overridden Style + Variant while preserving customized options', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            view_settings: {},
            ss_row: 'standard',
            ss_variant: 'default',
            ss_place: 'below',
            ss_meta: 'site',
            ss_bar: 'inset',
            ss_author: 'on',
            ss_order: 'author-date',
            ss_content_preview: 'medium',
            ss_image_preview: 'small-right',
        },
        reader: { story_layout: 'split', active_feed: 'river:' },
    });

    // Override All Stories to Inbox, then customize Preview -> Hide and Order -> Date · Author.
    env.Appearance.choose_style('split', 'inbox');
    assert.equal(env.Appearance.active_style_override('split').style.name, 'inbox');
    assert.equal(env.Appearance.effective_pref('ss_place', 'split'), 'above');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'small');

    env.Appearance.change('split', 'ss_content_preview', 'title');
    env.Appearance.change('split', 'ss_order', 'date-author');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'title');
    assert.equal(env.Appearance.effective_pref('ss_order', 'split'), 'date-author');
    assert.equal(env.Appearance.is_modified('split'), true);

    // Promote Inbox to global default for Split: must adopt Inbox's baseline (above, time, bar=none, author=off)
    // WITHOUT resetting the user's customized ss_content_preview='title' or ss_order='date-author'.
    env.Appearance.promote_style_to_default('split');
    assert.equal(env.Appearance.active_style_override('split'), null);
    assert.equal(env.preferences.ss_row, 'inbox');
    assert.equal(env.preferences.ss_place, 'above');
    assert.equal(env.preferences.ss_meta, 'time');
    assert.equal(env.preferences.ss_bar, 'none');
    assert.equal(env.preferences.ss_author, 'off');
    assert.equal(env.preferences.ss_content_preview, 'title', 'Use as default must preserve customized Preview: Hide');
    assert.equal(env.preferences.ss_order, 'date-author', 'Use as default must preserve customized Order');
    assert.equal(env.Appearance.effective_pref('ss_content_preview', 'split'), 'title');
    assert.equal(env.Appearance.is_modified('split'), true, 'Customized options remain reflected as modified until Reset');
});

test('Dashboard modules resolve and apply each folder/feed style override independently without bleeding across modules', () => {
    const env = load_appearance_env({
        preferences: {
            story_layout: 'split',
            ss_row: 'standard',
            ss_variant: 'default',
            ss_content_preview: 'medium',
            ss_image_preview: 'small-right',
            st_row: 'standard',
            show_content_preview: 'medium',
            image_preview: 'small-right',
            view_settings: {
                'river:Tech': { sp: 'wire', spv: 'titles-only' },
                '42': { st: 'pullquote', stv: 'clean-quote' },
            },
        },
        reader: {
            story_layout: 'split',
            active_feed: null,
            flags: { splash_page_frontmost: true },
        },
    });

    assert.equal(typeof env.Appearance.dashboard_linear_override, 'function', 'Appearance.dashboard_linear_override must exist');
    assert.equal(typeof env.Appearance.apply_dashboard_river, 'function', 'Appearance.apply_dashboard_river must exist');

    // Per-module linear_pref resolves Tech -> Wire Titles-only (hide preview, no image),
    // Feed 42 -> Pullquote Open rail (medium preview, no image), and Cooking -> global Standard.
    assert.equal(env.Appearance.linear_pref('show_content_preview', null, 'river:Tech'), 'title');
    assert.equal(env.Appearance.linear_pref('image_preview', null, 'river:Tech'), 'none');
    assert.equal(env.Appearance.linear_pref('show_content_preview', null, '42'), 'medium');
    assert.equal(env.Appearance.linear_pref('image_preview', null, '42'), 'none');
    assert.equal(env.Appearance.linear_pref('show_content_preview', null, 'river:Cooking'), 'medium');
    assert.equal(env.Appearance.linear_pref('image_preview', null, 'river:Cooking'), 'small-right');

    // Dashboard titles_summary reflects each module's folder/feed override accurately.
    const tech_summary = env.Appearance.titles_summary(null, { on_dashboard: true, feed_id: 'river:Tech' });
    assert.equal(tech_summary.style_name, 'wire');
    assert.equal(tech_summary.is_override, true);
    assert.equal(tech_summary.preview_label, 'Hide preview');

    const cooking_summary = env.Appearance.titles_summary(null, { on_dashboard: true, feed_id: 'river:Cooking' });
    assert.equal(cooking_summary.style_name, 'standard');
    assert.equal(cooking_summary.is_override, false);
    assert.equal(cooking_summary.preview_label, 'Medium');

    // Applying to sibling DashboardRiver modules writes independent NB-st-scope class sets onto each module.
    function make_scope_box() {
        const classes = new Set();
        const box = {
            length: 1,
            addClass(c) {
                for (const p of String(c || '').split(/\s+/).filter(Boolean)) classes.add(p);
                return box;
            },
            toggleClass(c, on) {
                if (on) classes.add(c);
                else classes.delete(c);
                return box;
            },
            hasClass(c) {
                return classes.has(c);
            },
        };
        return { box, classes };
    }

    const tech_box = make_scope_box();
    const feed42_box = make_scope_box();
    const cooking_box = make_scope_box();

    env.Appearance.apply_dashboard_river({
        model: { get: (k) => (k === 'river_id' ? 'river:Tech' : null) },
        $: () => tech_box.box,
    });
    env.Appearance.apply_dashboard_river({
        model: { get: (k) => (k === 'river_id' ? '42' : null) },
        $: () => feed42_box.box,
    });
    env.Appearance.apply_dashboard_river({
        model: { get: (k) => (k === 'river_id' ? 'river:Cooking' : null) },
        $: () => cooking_box.box,
    });

    assert.equal(tech_box.classes.has('NB-st-scope'), true);
    assert.equal(tech_box.classes.has('NB-st-row-wire'), true);
    assert.equal(tech_box.classes.has('NB-st-variant-titles-only'), true);
    assert.equal(tech_box.classes.has('NB-content-preview-title'), true);
    assert.equal(tech_box.classes.has('NB-image-preview-none'), true);

    assert.equal(feed42_box.classes.has('NB-st-scope'), true);
    assert.equal(feed42_box.classes.has('NB-st-row-pullquote'), true);
    assert.equal(feed42_box.classes.has('NB-st-variant-clean-quote'), true);
    assert.equal(feed42_box.classes.has('NB-image-preview-none'), true);

    assert.equal(cooking_box.classes.has('NB-st-scope'), true);
    assert.equal(cooking_box.classes.has('NB-st-row-standard'), true);
    assert.equal(cooking_box.classes.has('NB-st-row-wire'), false);
    assert.equal(cooking_box.classes.has('NB-content-preview-medium'), true);
    assert.equal(cooking_box.classes.has('NB-image-preview-small-right'), true);
});

test('Pullquote CSS applies !important left padding beside the full-height accent rail and prevents line-clamp padding bleed', () => {
    const rows_css = fs.readFileSync(path.join(root, 'media/css/reader/story_titles_rows.css'), 'utf8');
    assert.match(rows_css, /NB-st-row-pullquote[\s\S]*?padding:\s*0\s+13px\s+0\s+15px\s*!important/);
    assert.match(rows_css, /NB-st-row-pullquote[\s\S]*?border-block:\s*8px solid transparent/);
    assert.match(rows_css, /NB-st-row-pullquote[\s\S]*?background-origin:\s*border-box/);
    assert.match(rows_css, /NB-st-row-pullquote\.NB-st-variant-clean-quote[\s\S]*?padding:\s*0\s+4px\s+0\s+14px\s*!important/);
});
