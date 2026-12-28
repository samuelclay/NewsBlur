// story_taskbar_layout.test.js: verifies FeedList.make_feeds() keeps #story_taskbar as a block
// container (matching jquery.layout) so .NB-taskbar-flex does not shrink-wrap to the left or
// stretch vertically when feeds reset after a cached boot or modal render.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');
const assert = require('node:assert/strict');

const root = path.resolve(__dirname, '..', '..');

function load_feed_list_view() {
    const underscore_file = fs
        .readdirSync(path.join(root, 'media/js/vendor'))
        .find((name) => /^underscore-.*\.js$/.test(name) && !name.includes('string'));
    const underscore_src = fs.readFileSync(path.join(root, 'media/js/vendor', underscore_file), 'utf8');
    const feed_list_src = fs.readFileSync(
        path.join(root, 'media/js/newsblur/views/feed_list_view.js'),
        'utf8'
    );

    const make_jq = (initial_styles = {}) => {
        const styles = Object.assign({}, initial_styles);
        const node = {
            styles,
            length: 1,
            0: {},
            css(arg) {
                if (typeof arg === 'string') return styles[arg];
                Object.assign(styles, arg);
                return node;
            },
            empty() { return node; },
            stop() { return node; },
            addClass() { return node; },
            removeClass() { return node; },
            html() { return node; },
            hide() { styles.display = 'none'; return node; },
            show() { styles.display = 'block'; return node; },
        };
        return node;
    };

    const $story_taskbar = make_jq({ display: 'block' });
    const $feed_link_error = make_jq({});
    const $feed_link_loader = make_jq({});

    function FolderStub() {
        this.el = {};
    }
    FolderStub.prototype.render = function () { return this; };

    let FeedListProto = null;
    const context = {
        window: {},
        document: {},
        setTimeout: () => 0,
        $: () => make_jq(),
        gettext: (s) => s,
        Backbone: {
            View: {
                extend(proto) {
                    FeedListProto = proto;
                    return function () {};
                },
            },
        },
        NEWSBLUR: {
            Globals: { is_authenticated: true },
            Views: { Folder: FolderStub },
            assets: {
                folders: {},
                feeds: {},
                flags: { has_chosen_feeds: false, feed_list_refreshed_from_cache: true },
                preference() { return false; },
            },
            reader: {
                flags: {},
                $s: { $story_taskbar, $feed_link_error, $feed_link_loader },
                toggle_focus_in_slider() {},
                open_dialog_after_feeds_loaded() {},
            },
            motion: {
                enter() {},
                depart() {},
            },
        },
    };
    context.window = context;

    vm.createContext(context);
    vm.runInContext(underscore_src, context);
    vm.runInContext(feed_list_src, context);

    return { FeedListProto, make_jq, $story_taskbar, $feed_link_error, $feed_link_loader };
}

test('make_feeds keeps #story_taskbar display:block so .NB-taskbar-flex keeps full width after a background feeds reset', () => {
    const env = load_feed_list_view();
    const view = Object.assign(Object.create(env.FeedListProto), {
        $el: env.make_jq(),
        $s: {
            $story_taskbar: env.$story_taskbar,
            $feed_link_error: env.$feed_link_error,
            $feed_link_loader: env.$feed_link_loader,
        },
        options: { sorting: 'alphabetical' },
        watch_feed_rows() {},
        toggle_filter_feeds() {},
        scroll_to_selected() {},
    });

    // Simulate jquery.layout having already initialized #story_taskbar as display:block on initial load.
    env.$story_taskbar.css({ display: 'block' });

    // Background /reader/feeds response differs from feed_list_cache and triggers reset -> make_feeds().
    view.make_feeds();

    assert.equal(env.$story_taskbar.styles.display, 'block');
});

test('modal feed_chooser make_feeds does not touch #story_taskbar display', () => {
    const env = load_feed_list_view();
    const view = Object.assign(Object.create(env.FeedListProto), {
        $el: env.make_jq(),
        $s: {
            $story_taskbar: env.$story_taskbar,
            $feed_link_error: env.$feed_link_error,
            $feed_link_loader: env.$feed_link_loader,
        },
        options: { sorting: 'alphabetical', feed_chooser: true },
        watch_feed_rows() {},
        toggle_filter_feeds() {},
        scroll_to_selected() {},
    });

    env.$story_taskbar.css({ display: 'none' });
    view.make_feeds();

    assert.equal(env.$story_taskbar.styles.display, 'none');
});
