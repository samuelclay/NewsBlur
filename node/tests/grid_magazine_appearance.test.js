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
    const taskbar_el = {
        value_text: null,
        classes: new Set(),
        length: 1,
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
        hasClass() {
            return false;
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

    function $(sel) {
        if (sel === '.NB-taskbar-options' || sel === taskbar_el) return taskbar_el;
        return empty_jq;
    }
    $.make = function (tag, attrs, text) {
        if (typeof attrs === 'string') return { tag, className: '', text: attrs };
        return { tag, className: (attrs && attrs.className) || '', text: text || '' };
    };

    const preferences = Object.assign(
        {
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
        },
        overrides.reader || {}
    );

    const context = {
        window: {},
        document: {},
        $,
        gettext: (s) => s,
        interpolate: (s) => s,
        NEWSBLUR: {
            Globals: { is_premium: true, is_authenticated: true },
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
        taskbar_el,
        created_popovers,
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
    assert.equal(env.taskbar_el.value_text, grid_preset.label);

    assert.equal(typeof env.Appearance.open_taskbar_menu, 'function', 'Appearance.open_taskbar_menu must exist');
    env.Appearance.open_taskbar_menu(env.taskbar_el);
    assert.equal(env.created_popovers.length, 1);
    assert.equal(env.created_popovers[0].kind, 'AppearancePopover');
    assert.equal(env.created_popovers[0].opts.area, 'grid');
    assert.equal(env.created_popovers[0].opts.anchor, env.taskbar_el);

    env.reader.story_layout = 'magazine';
    env.Appearance.label_triggers();
    assert.equal(env.taskbar_el.value_text, mag_preset.label);
    env.Appearance.open_taskbar_menu(env.taskbar_el);
    assert.equal(env.created_popovers[1].kind, 'AppearancePopover');
    assert.equal(env.created_popovers[1].opts.area, 'magazine');

    // Expanding a story inline switches both label and popover back to Story (detail).
    env.reader.active_story = make_story({ selected: true, has_inline_detail: true });
    env.Appearance.label_triggers();
    assert.equal(env.taskbar_el.value_text, detail_preset.label);
    env.Appearance.open_taskbar_menu(env.taskbar_el);
    assert.equal(env.created_popovers[2].kind, 'StoryOptionsPopover');
    assert.equal(env.created_popovers[2].opts.anchor, env.taskbar_el);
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
