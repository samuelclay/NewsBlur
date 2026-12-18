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

    const context = {
        window: {},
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
                clear_view_settings(type, cb, feed_id) {
                    cleared_overrides.push({ type, feed_id });
                    if (feed_id && preferences.view_settings[String(feed_id)]) {
                        delete preferences.view_settings[String(feed_id)].l;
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

test('taskbar Style routes to the active titles layout when no story is expanded inline', () => {
    const env = load_appearance_env();
    assert.equal(typeof env.Appearance.taskbar_area, 'function', 'Appearance.taskbar_area must exist');

    env.reader.story_layout = 'grid';
    env.reader.active_story = null;
    assert.equal(env.Appearance.taskbar_area(), 'grid');

    env.reader.story_layout = 'magazine';
    assert.equal(env.Appearance.taskbar_area(), 'magazine');

    env.reader.story_layout = 'list';
    assert.equal(env.Appearance.taskbar_area(), 'titles');

    // A previously opened story that was collapsed stays assigned to reader.active_story with selected=false.
    env.reader.story_layout = 'grid';
    env.reader.active_story = make_story({ selected: false, has_inline_detail: false });
    assert.equal(env.Appearance.taskbar_area(), 'grid');
});

test('taskbar Style routes to Story in Split/Full or when a story is expanded inline', () => {
    const env = load_appearance_env();
    assert.equal(typeof env.Appearance.taskbar_area, 'function', 'Appearance.taskbar_area must exist');

    for (const layout of ['split', 'full']) {
        env.reader.story_layout = layout;
        env.reader.active_story = null;
        assert.equal(env.Appearance.taskbar_area(), 'detail');
    }

    for (const layout of ['list', 'magazine', 'grid']) {
        env.reader.story_layout = layout;
        env.reader.active_story = make_story({ selected: true, has_inline_detail: true });
        assert.equal(env.Appearance.taskbar_area(), 'detail', `${layout} with inline detail`);

        env.reader.active_story = make_story({ selected: true, has_inline_text: true });
        assert.equal(env.Appearance.taskbar_area(), 'detail', `${layout} with inline text view`);
    }
});

test('taskbar Style pill displays the active view preset and open_taskbar_menu opens the matching popover anchored to the taskbar', () => {
    const env = load_appearance_env();
    env.Appearance.choose_preset('detail', 'longform');
    env.Appearance.choose_preset('grid', 'poster');
    env.Appearance.choose_preset('magazine', 'broadsheet');
    const grid_preset = env.Appearance.current_preset('grid');
    const mag_preset = env.Appearance.current_preset('magazine');
    const detail_preset = env.Appearance.current_preset('detail');
    assert.ok(grid_preset && mag_preset && detail_preset);
    assert.notEqual(grid_preset.label, detail_preset.label);
    assert.notEqual(mag_preset.label, detail_preset.label);

    env.reader.story_layout = 'grid';
    env.reader.active_story = null;
    env.Appearance.label_triggers();
    assert.equal(env.taskbar_el.layout_text, 'Grid');
    assert.ok(env.taskbar_el.layout_icon_class.includes('NB-appearance-layout-icon-grid'));
    assert.equal(env.taskbar_el.value_text, grid_preset.label);

    assert.equal(typeof env.Appearance.open_taskbar_menu, 'function', 'Appearance.open_taskbar_menu must exist');
    env.Appearance.open_taskbar_menu(env.taskbar_el);
    assert.equal(env.created_popovers.length, 1);
    assert.equal(env.created_popovers[0].kind, 'AppearancePopover');
    assert.equal(env.created_popovers[0].opts.area, 'grid');
    assert.equal(env.created_popovers[0].opts.anchor, env.taskbar_el);
    assert.equal(env.created_popovers[0].opts.offset.left, -166, 'right-aligned taskbar popover tracks anchor width');

    env.reader.story_layout = 'magazine';
    env.Appearance.label_triggers();
    assert.equal(env.taskbar_el.layout_text, 'Magazine');
    assert.ok(env.taskbar_el.layout_icon_class.includes('NB-appearance-layout-icon-magazine'));
    assert.equal(env.taskbar_el.value_text, mag_preset.label);
    env.Appearance.open_taskbar_menu(env.taskbar_el);
    assert.equal(env.created_popovers[1].kind, 'AppearancePopover');
    assert.equal(env.created_popovers[1].opts.area, 'magazine');

    // Expanding a story inline switches both label and popover back to Story (detail), keeping the active layout icon/name.
    env.reader.active_story = make_story({ selected: true, has_inline_detail: true });
    env.Appearance.label_triggers();
    assert.equal(env.taskbar_el.layout_text, 'Magazine');
    assert.equal(env.taskbar_el.value_text, detail_preset.label);
    env.Appearance.open_taskbar_menu(env.taskbar_el);
    assert.equal(env.created_popovers[2].kind, 'StoryOptionsPopover');
    assert.equal(env.created_popovers[2].opts.anchor, env.taskbar_el);
});

test('desktop View switcher includes Full with NewsBlur layout icons, override reset, and Default layout link', () => {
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
    let closed_cb = null;
    const popover_stub = {
        switch_area(area, layout) {
            switched.push({ area, layout });
        },
        close(cb) {
            closed_cb = cb;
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

    // Overridden folder displays "Saved for this folder" with an X reset button and Default layout link.
    const override_spans = $switcher.find_all((n) => n.className.includes('NB-appearance-view-override'));
    assert.equal(override_spans.length, 1);
    assert.equal(override_spans[0].children[0].text, 'Saved for this folder');
    const reset_btns = $switcher.find_all((n) => n.className.includes('NB-appearance-view-reset'));
    assert.equal(reset_btns.length, 1);

    // Clicking X clears this folder's override and reverts to the global default without re-saving an override.
    $switcher.trigger_delegated('click', '.NB-appearance-view-reset', reset_btns[0]);
    assert.deepEqual(env.cleared_overrides, [{ type: 'layout', feed_id: 'river:Apple News' }]);
    assert.equal(env.layout_switches[0].layout, 'split');
    assert.equal(env.layout_switches[0].opts.skip_save, true);
    assert.deepEqual(switched[0], { area: 'titles', layout: 'split' });

    // Choosing Full from Story titles routes the popover to Story (detail).
    const full_btn = options.find((n) => n.attr('data-view') === 'full');
    $switcher.trigger_delegated('click', '.NB-appearance-view-option', full_btn);
    assert.equal(env.layout_switches[1].layout, 'full');
    assert.deepEqual(switched[1], { area: 'detail', layout: 'full' });

    // Clicking Default layout closes the popover and opens Preferences > Feeds > Default layout.
    const default_links = $switcher.find_all((n) => n.className.includes('NB-appearance-view-default-link'));
    assert.equal(default_links.length, 1);
    $switcher.trigger_delegated('click', '.NB-appearance-view-default-link', default_links[0]);
    assert.ok(closed_cb);
    assert.deepEqual(JSON.parse(JSON.stringify(env.prefs_opens)), [{ tab: 'feeds', scroll_to: 'layout' }]);

    // After override is cleared, caption switches to "Using default (Split)" with no X reset button.
    const $default_switcher = env.Appearance.make_view_switcher('detail', popover_stub);
    assert.equal($default_switcher.find_all((n) => n.className.includes('NB-appearance-view-reset')).length, 0);
    const scope = $default_switcher.find_all((n) => n.className.includes('NB-appearance-view-scope'))[0];
    assert.equal(scope.text, 'Using default (Split)');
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

    // Changing column alignment keeps the active preset recognized (not Custom) and survives preset changes.
    env.Appearance.choose_preset('magazine', 'broadsheet');
    for (const col of ['left', 'center', 'right', 'wide']) {
        env.Appearance.change('magazine', 'sm_column', col);
        assert.equal(env.preferences.sm_column, col);
        assert.equal(env.Appearance.current_preset('magazine')?.name, 'broadsheet');
    }
    env.Appearance.choose_preset('magazine', 'showcase');
    assert.equal(env.preferences.sm_column, 'wide');
    assert.equal(env.Appearance.current_preset('magazine')?.name, 'showcase');
    assert.equal(env.preferences.sm_width, 'narrow', 'preset switch must not overwrite legacy/native sm_width');
});

test('story sd_sticky defaults on, survives Story presets, applies body class, and shows only for Standard and Band', () => {
    const env = load_appearance_env({ preferences: { sd_header: 'band' } });
    const sticky_setting = env.Appearance.settings('detail').find((s) => s.pref === 'sd_sticky');
    assert.ok(sticky_setting, 'detail sd_sticky setting must exist');
    assert.equal(sticky_setting.def, 'on');
    assert.equal(sticky_setting.keep_on_preset, true);
    assert.equal(env.Appearance.value(sticky_setting), 'on');

    // Toggling sd_sticky off updates the body class without knocking Band or other presets to Custom.
    env.Appearance.choose_preset('detail', 'band');
    env.Appearance.change('detail', 'sd_sticky', 'off');
    env.Appearance.apply();
    assert.equal(env.preferences.sd_sticky, 'off');
    assert.equal(env.Appearance.current_preset('detail')?.name, 'band');
    assert.ok(env.body_classes.has('NB-sd-sticky-off'));
    assert.ok(!env.body_classes.has('NB-sd-sticky-on'));

    for (const preset of env.Appearance.areas().detail.presets) {
        env.Appearance.choose_preset('detail', preset.name);
        assert.equal(env.preferences.sd_sticky, 'off', `preset ${preset.name} must preserve sd_sticky`);
        assert.equal(env.Appearance.current_preset('detail')?.name, preset.name);
    }

    // The Feed bar Sticky control is visible only when sd_header is standard or band.
    const host = { append() {}, children: [] };
    env.Appearance.choose_preset('detail', 'standard');
    const $root = env.Appearance.attach(host, 'detail');
    const sticky_row = $root.find('.NB-appearance-control-sd_sticky').get(0);
    assert.ok(sticky_row, 'NB-appearance-control-sd_sticky row must exist');
    assert.equal(sticky_row.visible, true, 'sd_sticky row should be visible for Standard');

    env.Appearance.choose_preset('detail', 'band');
    env.Appearance.mark($root, 'detail');
    assert.equal(sticky_row.visible, true, 'sd_sticky row should be visible for Band');

    for (const layout of ['cover', 'quiet', 'reader', 'longform']) {
        env.Appearance.change('detail', 'sd_header', layout);
        env.Appearance.mark($root, 'detail');
        assert.equal(sticky_row.visible, false, `sd_sticky row should be hidden for ${layout}`);
    }
});

test('story byline order follows the location of the date without resetting the saved order', () => {
    const env = load_appearance_env({ reader: { flags: { river_view: true } } });
    const menu = env.Appearance.attach({ append() {} }, 'detail');
    function offers_order(header) {
        env.Appearance.change('detail', 'sd_header', header);
        env.Appearance.mark(menu, 'detail');
        return menu.find('.NB-appearance-control-sd_meta').get(0).visible;
    }

    assert.equal(offers_order('front'), false);
    assert.equal(offers_order('band'), false);
    env.reader.flags.river_view = false;
    assert.equal(offers_order('band'), true);
    env.reader.story_view = 'text';
    assert.equal(offers_order('band'), false);
    env.reader.flags.feed_view_showing_story_view = true;
    assert.equal(offers_order('band'), true, 'temporary Story view leaves the Text banner');
    env.reader.flags.feed_view_showing_story_view = false;
    assert.equal(offers_order('band'), false);
    env.reader.story_view = 'feed';
    env.reader.flags.temporary_story_view = true;
    assert.equal(offers_order('band'), false);
    env.reader.flags.temporary_story_view = false;
    env.reader.active_story = { inline_story_detail_view: { options: { show_feed_title: true } } };
    assert.equal(offers_order('band'), false, 'the expanded story puts the date in its own site banner');
    env.reader.active_story.inline_story_detail_view = null;
    assert.equal(offers_order('band'), true);
    assert.equal(env.preferences.sd_meta, 'author');
    env.Appearance.change('detail', 'sd_date', 'off');
    assert.equal(offers_order('standard'), false);
    env.Appearance.change('detail', 'sd_date', 'on');
    assert.equal(offers_order('standard'), true);
});

test('hiding the last byline field keeps tag controls and restores the saved byline style', () => {
    const env = load_appearance_env({
        preferences: { sd_header: 'card', sd_author: 'off', sd_showtags: 'on', sd_msize: 'xl' },
    });
    const menu = env.Appearance.attach({ append() {} }, 'detail');
    function offers_size(pref, value) {
        env.Appearance.change('detail', pref, value);
        env.Appearance.mark(menu, 'detail');
        return menu.find('.NB-appearance-control-sd_msize').get(0).visible;
    }

    assert.equal(offers_size('sd_date', 'off'), false);
    assert.equal(menu.find('.NB-appearance-group-tags').get(0).visible, true);
    assert.equal(offers_size('sd_header', 'reader'), true, 'reading time remains');
    assert.equal(offers_size('sd_header', 'quiet'), true, 'site name remains');
    assert.equal(offers_size('sd_header', 'card'), false);
    assert.equal(offers_size('sd_author', 'on'), true);
    const size = menu.find_all((n) => n.attr('data-pref') === 'sd_msize' && n.hasClass('NB-active'));
    assert.deepEqual(size.map((n) => n.attr('data-value')), ['xl']);
});

test('a Magazine image stays on its saved logical side after the language direction changes', () => {
    const env = load_appearance_env({ rtl: true, preferences: { sm_layout: 'standard', sm_image: 'left' } });
    const menu = env.Appearance.attach({ append() {} }, 'magazine');
    const image = (n) => n.attr('data-pref') === 'sm_image';
    const left = menu.find_all((n) => image(n) && n.attr('aria-label') === 'Left')[0];
    menu.trigger_delegated('click', '.NB-appearance-option[data-pref]', left);
    assert.equal(left.attr('aria-pressed'), 'true');

    const ltr = load_appearance_env({ preferences: env.preferences });
    const reopened = ltr.Appearance.attach({ append() {} }, 'magazine');
    const selected = reopened.find_all((n) => image(n) && n.hasClass('NB-active'));
    assert.deepEqual(selected.map((n) => n.attr('aria-label')), ['Right']);
});

test('the last action can be hidden and restored without resetting its shape', () => {
    const env = load_appearance_env({ preferences: { sd_actions: 'pill' } });
    const menu = env.Appearance.attach({ append() {} }, 'detail');
    const shape = menu.find('.NB-appearance-control-sd_actions').get(0);
    env.Appearance.change('detail', 'show_sideoption_listen', 'off');
    env.Appearance.mark(menu, 'detail');
    assert.equal(shape.visible, false);
    env.body_classes.add('NB-pref-manual-read');
    env.Appearance.mark(menu, 'detail');
    assert.equal(shape.visible, true, 'Mark Read still uses the action style');
    env.body_classes.delete('NB-pref-manual-read');
    env.Appearance.change('detail', 'show_sideoption_email', 'on');
    env.Appearance.mark(menu, 'detail');
    assert.equal(shape.visible, true);
    const active = shape.find_all((n) => n.hasClass('NB-active'));
    assert.deepEqual(active.map((n) => n.attr('data-value')), ['pill']);
});

test('changing a feed layout keeps unread information visible without applying a preset', () => {
    const env = load_appearance_env({ preferences: { fl_ssize: 'xl', fl_counts: 'round', fl_list: 'standard' } });
    const select = (layout) => env.Appearance.change('feeds', 'fl_list', layout);
    select('dots');
    assert.equal(env.preferences.fl_counts, 'square');
    select('large');
    assert.equal(env.preferences.fl_counts, 'hidden');
    select('standard');
    assert.equal(env.preferences.fl_counts, 'square');

    select('large');
    env.Appearance.change('feeds', 'fl_counts', 'round');
    select('standard');
    assert.equal(env.preferences.fl_counts, 'round');
    assert.equal(env.preferences.fl_ssize, 'xl');
});

test('a saved right-aligned time returns when the time rejoins the byline', () => {
    const env = load_appearance_env({
        preferences: { st_meta: 'time', st_time: 'on', st_site: 'on', st_row: 'standard' },
        reader: { story_layout: 'split', flags: { river_view: true } },
    });
    const menu = env.Appearance.attach({ append() {} }, 'titles');
    function time_option(pref, value) {
        env.Appearance.change('titles', pref, value);
        env.Appearance.mark(menu, 'titles');
        return menu.find_all((n) => n.attr('data-pref') === 'st_meta' && n.attr('data-value') === 'time')[0];
    }

    assert.equal(time_option('st_row', 'dateline').visible, false);
    assert.equal(time_option('st_time', 'off').visible, false);
    assert.equal(time_option('st_row', 'standard').visible, false);
    assert.equal(time_option('st_time', 'on').hasClass('NB-active'), true);
    assert.equal(env.preferences.st_meta, 'time');
});

test('single line can re-enable legacy disabled previews and carry the choices to stacked rows', () => {
    const env = load_appearance_env({
        preferences: { list_style: 'single', image_preview: false, show_content_preview: false },
        reader: { story_layout: 'list' },
    });
    const menu = env.Appearance.attach({ append() {} }, 'titles');
    function choices(pref) {
        return menu.find_all((n) => n.attr('data-pref') === pref && n.visible !== false);
    }

    for (const pref of ['show_content_preview', 'image_preview']) {
        const options = choices(pref);
        assert.equal(options.filter((n) => n.hasClass('NB-active')).length, 1, pref);
        menu.trigger_delegated('click', '.NB-appearance-option[data-pref]', options.find((n) => !n.hasClass('NB-active')));
    }
    env.Appearance.change('titles', 'list_style', 'stacked');
    env.Appearance.mark(menu, 'titles');
    for (const pref of ['show_content_preview', 'image_preview']) {
        assert.ok(env.preferences[pref]);
        assert.equal(choices(pref).find((n) => n.hasClass('NB-active')).attr('data-value'), env.preferences[pref]);
    }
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

test('a fixed image layout can turn the picture off and restore the previous placement', () => {
    const env = load_appearance_env({ preferences: { sm_image: 'left', sm_layout: 'standard' } });
    const menu = env.Appearance.attach({ append() {} }, 'magazine');
    function choices() {
        return menu.find_all((n) => n.attr('data-pref') === 'sm_image' && n.visible !== false);
    }
    function choose(option) {
        menu.trigger_delegated('click', '.NB-appearance-option[data-pref]', option);
    }
    function change_layout(layout) {
        env.Appearance.change('magazine', 'sm_layout', layout);
        env.Appearance.mark(menu, 'magazine');
    }

    change_layout('cover');
    assert.equal(choices().length, 2);
    choose(choices().find((n) => !n.hasClass('NB-active')));
    assert.equal(env.preferences.sm_image, 'none');
    choose(choices().find((n) => !n.hasClass('NB-active')));
    change_layout('standard');
    assert.equal(env.preferences.sm_image, 'left');
    assert.equal(choices().find((n) => n.hasClass('NB-active')).attr('data-value'), 'left');
});

test('turning Magazine photos off and on in a narrow pane restores alternating sides when widened', () => {
    const env = load_appearance_env({ preferences: { sm_image: 'alt', sm_layout: 'lead' } });
    const menu = env.Appearance.attach({ append() {} }, 'magazine');
    function visible_images() {
        return menu.find_all((n) => n.attr('data-pref') === 'sm_image' && n.visible !== false);
    }
    function choose(value) {
        const option = visible_images().find((n) => n.attr('data-value') === value);
        assert.ok(option, 'Missing image choice ' + value);
        menu.trigger_delegated('click', '.NB-appearance-option[data-pref]', option);
    }

    env.body_classes.add('NB-extra-narrow-content');
    env.Appearance.mark(menu, 'magazine');
    assert.equal(visible_images().length, 2);
    choose('none');
    assert.equal(env.preferences.sm_image, 'none');
    choose('show');
    env.body_classes.delete('NB-extra-narrow-content');
    env.Appearance.mark(menu, 'magazine');
    assert.equal(env.preferences.sm_image, 'alt');
    assert.equal(visible_images().find((n) => n.hasClass('NB-active')).attr('data-value'), 'alt');

    env.body_classes.add('NB-extra-narrow-content');
    env.body_classes.add('NB-mobile');
    env.Appearance.mark(menu, 'magazine');
    choose('right');
    assert.equal(env.preferences.sm_image, 'right', 'the phone stream still has movable thumbnails');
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
