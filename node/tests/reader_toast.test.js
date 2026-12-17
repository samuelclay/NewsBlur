const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function load_reader_toast() {
    const NEWSBLUR = {
        Views: {},
        reader: { story_view: 'text', switch_taskbar_view(view) { this.switched_to = view; } },
        Globals: { is_premium: true },
        app: { taskbar_info: { hide_stories_error() {}, hide_stories_progress_bar() {}, show_stories_error() {} } }
    };
    const context = vm.createContext({ NEWSBLUR, gettext: text => text, URL });
    for (const file of [
        'vendor/underscore-1.4.3.js',
        'vendor/backbone-1.0.0.js',
        'newsblur/common/reader_toast.js',
        'newsblur/common/assetmodel.js',
        'newsblur/views/story_detail_view.js',
        'newsblur/views/text_tab_view.js'
    ]) {
        vm.runInContext(fs.readFileSync(path.join(__dirname, '../../media/js', file), 'utf8'), context);
    }
    return { NEWSBLUR, context };
}

test('ReaderToast resolves feed Band color on loading/info and semantic colors for saved/success/error', () => {
    const { NEWSBLUR } = load_reader_toast();
    const toast = NEWSBLUR.ReaderToast;

    assert.equal(toast.resolve_band_color('loading', 'd9621f'), '#d9621f');
    assert.equal(toast.resolve_band_color('loading', '#D9621F'), '#d9621f');
    assert.equal(toast.resolve_band_color('loading', null), '#D9A621');
    assert.equal(toast.resolve_band_color('saved', '#d9621f'), '#D9A621');
    assert.equal(toast.resolve_band_color('success', '#d9621f'), '#3D8B40');
    assert.equal(toast.resolve_band_color('error', '#d9621f'), '#C94A38');
    assert.equal(toast.resolve_band_color('info', '#4a525a'), '#4a525a');
    assert.equal(toast.resolve_band_color('info', 'not-a-color'), '#2C5E8A');
});

test('ReaderToast formats host subtitles and strips HTML line breaks from server errors', () => {
    const { NEWSBLUR } = load_reader_toast();
    const toast = NEWSBLUR.ReaderToast;

    assert.equal(
        toast.host_subtitle('https://www.theverge.com/2026/article', 'Text'),
        'theverge.com · Text'
    );
    assert.equal(
        toast.host_subtitle('https://daringfireball.net/linked/2026', null),
        'daringfireball.net'
    );
    assert.equal(toast.host_subtitle('', 'Text'), 'Text');
    assert.equal(toast.host_subtitle(null, null), '');
    assert.equal(
        toast.strip_html_lines("Sorry, the story's text<br />could not be extracted."),
        "Sorry, the story's text could not be extracted."
    );
});

test('TextTabView.cancel_fetch ignores stale original_text responses and switches back to Story view', () => {
    const { NEWSBLUR, context } = load_reader_toast();
    const assets = NEWSBLUR.assets = Object.create(NEWSBLUR.AssetModel.prototype);
    assets.stories = new context.Backbone.Collection();
    assets.get_feed = () => ({ favicon_color: 'e03b43' });

    let pending_success = null;
    let pending_error = null;
    assets.make_request = (url, params, success, error) => {
        if (url === '/rss_feeds/original_text') {
            pending_success = success;
            pending_error = error;
        }
    };

    assets.stories.add({
        id: 'story-1',
        story_feed_id: 42,
        story_hash: '42:abc',
        story_permalink: 'https://www.siliconangle.com/story',
        story_content: '<p>Feed summary</p>'
    });
    const story = assets.stories.last();
    story.original_text = () => story.get('original_text');
    story.story_content = () => story.get('story_content');

    const toast_calls = [];
    NEWSBLUR.ReaderToast.show = opts => toast_calls.push(opts);
    NEWSBLUR.ReaderToast.hide = opts => toast_calls.push({ hidden: true, ...opts });

    const content = { html(v) { this.article = v; }, css() {}, show() {}, animate() {} };
    NEWSBLUR.Views.StoryDetailView = function () {
        return { el: {}, render() { return this; }, attach_handlers() {}, render_header() {}, mark_lead_image() {} };
    };

    const tab = Object.assign(Object.create(NEWSBLUR.Views.TextTabView.prototype), {
        options: {},
        $el: { html() {}, scrollTop() {}, empty() {} },
        $: () => content
    });
    tab.initialize();
    tab.fetch_and_render(story);

    const loading_toast = toast_calls.find(c => c.style === 'loading');
    assert.ok(loading_toast, 'TextTabView must show a loading 6F toast');
    assert.equal(loading_toast.accent_color, '#e03b43');
    assert.equal(loading_toast.subtitle, 'siliconangle.com · Text');
    assert.equal(typeof loading_toast.on_cancel, 'function');

    // User clicks Cancel while request is still in flight.
    loading_toast.on_cancel();
    assert.equal(NEWSBLUR.reader.switched_to, 'feed');

    // Late-arriving network failure or completion must be ignored completely.
    pending_error();
    pending_success({ story_id: 'story-1', feed_id: 42, original_text: '<p>Late text</p>' });
    assert.equal(content.article, undefined);
    assert.equal(toast_calls.some(c => c.style === 'error'), false);
});
