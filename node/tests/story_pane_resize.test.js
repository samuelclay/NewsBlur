const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const repo_root = path.resolve(__dirname, '..', '..');

function load_reader_prototype() {
    const underscore_file = fs
        .readdirSync(path.join(repo_root, 'media/js/vendor'))
        .find((name) => /^underscore-.*\.js$/.test(name) && !name.includes('string'));
    const underscore_src = fs.readFileSync(path.join(repo_root, 'media/js/vendor', underscore_file), 'utf8');
    const underscore_string_file = fs
        .readdirSync(path.join(repo_root, 'media/js/vendor'))
        .find((name) => /^underscore\.string.*\.js$/.test(name));
    const underscore_string_src = fs.readFileSync(
        path.join(repo_root, 'media/js/vendor', underscore_string_file),
        'utf8'
    );
    const backbone_file = fs
        .readdirSync(path.join(repo_root, 'media/js/vendor'))
        .find((name) => /^backbone-.*\.js$/.test(name));
    const backbone_src = fs.readFileSync(path.join(repo_root, 'media/js/vendor', backbone_file), 'utf8');
    const reader_src = fs.readFileSync(path.join(repo_root, 'media/js/newsblur/reader/reader.js'), 'utf8');

    const stub_jq_node = () => {
        const node = {
            length: 0,
            hide() { return node; },
            show() { return node; },
            stop() { return node; },
            css() { return node; },
            addClass() { return node; },
            removeClass() { return node; },
            toggleClass() { return node; },
            hasClass() { return false; },
            width() { return 800; },
            height() { return 600; },
            bind() { return node; },
            unbind() { return node; },
            find() { return node; },
            eq() { return node; },
        };
        return node;
    };
    const $fn = () => stub_jq_node();
    const NEWSBLUR = {
        Globals: {},
        app: {},
        assets: {
            view_setting: () => 'split',
        },
        motion: {
            duration: (ms) => ms,
        },
    };
    const context = {
        window: {},
        addEventListener() {},
        document: { addEventListener() {} },
        setTimeout: () => 0,
        clearTimeout() {},
        clearInterval() {},
        $: $fn,
        jQuery: $fn,
        gettext: (s) => s,
        NEWSBLUR,
    };
    context.window = context;
    vm.createContext(context);
    vm.runInContext(underscore_src, context);
    vm.runInContext(underscore_string_src, context);
    vm.runInContext(backbone_src, context);
    vm.runInContext(reader_src, context);
    return { NEWSBLUR, stub_jq_node };
}

test('resize_window does not throw when triggered before taskbar_info and story views finish initializing', function () {
    const { NEWSBLUR, stub_jq_node } = load_reader_prototype();
    const reader = Object.assign(Object.create(NEWSBLUR.Reader.prototype), {
        story_view: 'feed',
        active_feed: 'timeless:science',
        flags: {},
        locks: {},
        model: {
            view_setting() {},
            get_feed() { return null; },
        },
        $s: {
            $feed_view: stub_jq_node(),
            $feed_iframe: stub_jq_node(),
            $story_pane: stub_jq_node(),
        },
        position_mouse_indicator() {},
        adjust_for_narrow_window() {},
    });
    NEWSBLUR.reader = reader;

    // NEWSBLUR.app is empty (taskbar_info, story_titles, story_list are still undefined).
    assert.doesNotThrow(() => {
        reader.resize_window();
    });

    // Also verify resize.reader is not bound in init() before NEWSBLUR.app.taskbar_info is created.
    const reader_src = fs.readFileSync(path.join(repo_root, 'media/js/newsblur/reader/reader.js'), 'utf8');
    const resize_bind_idx = reader_src.indexOf("$(window).bind('resize.reader'");
    const taskbar_init_idx = reader_src.indexOf('NEWSBLUR.app.taskbar_info = new NEWSBLUR.Views.ReaderTaskbarInfo()');
    assert.notEqual(resize_bind_idx, -1);
    assert.notEqual(taskbar_init_idx, -1);
    assert.ok(
        resize_bind_idx > taskbar_init_idx,
        'resize.reader listener must be bound after NEWSBLUR.app.taskbar_info is initialized'
    );
});

test('split story pane carousel stays aligned throughout live resizing', function () {
    const reader = fs.readFileSync(
        path.join(repo_root, 'media/js/newsblur/reader/reader.js'),
        'utf8'
    );
    const duration_uses = reader.match(/'duration': story_pane_animation_duration/g) || [];
    const view_moves = reader.match(/this\.position_story_pane\('(page|feed|text|story)', options\);/g) || [];

    assert.match(
        reader,
        /var story_pane_animation_duration\s*=\s*options\.resize\s*\?\s*0\s*:/
    );
    assert.equal(duration_uses.length, 1);
    assert.equal(view_moves.length, 4);
    assert.match(reader, /story_pane_view_for_resize:\s*function/);
    assert.match(reader, /'page':\s*0/);
    assert.match(reader, /'feed':\s*1/);
    assert.match(reader, /'text':\s*2/);
    assert.match(reader, /'story':\s*3/);
    assert.match(reader, /page_view_showing_feed_view/);
    assert.match(reader, /feed_view_showing_story_view/);
    assert.match(reader, /temporary_story_view/);
    assert.match(reader, /this\.align_story_pane_to_current_view\(\);/);
    assert.match(reader, /position_story_pane:\s*function/);
    assert.match(
        reader,
        /options\.resize\s*\?\s*-100 \* offset_multiplier \+ '%'\s*:/
    );
    assert.match(
        reader,
        /this\.\$s\.\$story_pane\.stop\(true\)\.css\('left', story_pane_position\);/
    );
});
