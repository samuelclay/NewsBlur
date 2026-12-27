const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// hidden_text_refresh.test.js exercises the reader's Backbone model and views with separate
// responses for the feed excerpt and the article returned by /rss_feeds/original_text.
function reader() {
    const NEWSBLUR = {
        Views: {}, reader: {}, Globals: { is_premium: true },
        app: { taskbar_info: { show_stories_error() {} } }
    };
    const context = vm.createContext({ NEWSBLUR, gettext: text => text });
    for (const file of ['vendor/underscore-1.4.3.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/assetmodel.js', 'newsblur/views/story_detail_view.js', 'newsblur/views/text_tab_view.js']) {
        vm.runInContext(fs.readFileSync(path.join(__dirname, '../../media/js', file), 'utf8'), context);
    }
    const assets = NEWSBLUR.assets = Object.create(NEWSBLUR.AssetModel.prototype);
    assets.stories = new context.Backbone.Collection();
    assets.get_feed = () => null;
    assets.make_request = (url, params, success) => {
        if (url === '/reader/river_stories') {
            success({ stories: params.h.slice(0, 100).map(story_hash => ({
                story_hash,
                story_content: 'Excerpt',
                has_hidden_text: assets.get_story(story_hash).get('story_content') === 'Excerpt. Ad'
            })) });
        } else {
            assert.fail(url);
        }
    };
    return { assets, views: NEWSBLUR.Views };
}

function open_text_view(excerpt) {
    const { assets, views } = reader();
    assets.stories.add({ id: 'sample', story_feed_id: 1, story_hash: '1:abc', story_content: excerpt });
    const story = assets.stories.last();
    story.original_text = () => story.get('original_text');
    story.story_content = () => story.get('story_content');
    // story_detail_view.js marks the lead image whenever the text is drawn; this article has none.
    story.image_url = () => null;

    // hidden_text_refresh.test.js uses TextTabView and StoryDetailView with an in-memory article
    // in place of the browser DOM. The statistics queue replaces the first pending request.
    const content = {
        html(value) { this.article = value; },
        text() {},
        css() {},
        show() {},
        animate() {},
        off() { return this; },
        removeClass() { return this; }
    };
    const detail = views.StoryDetailView.prototype;
    views.StoryDetailView = function (options) {
        const view = Object.assign(Object.create(detail), {
            model: story, options, el: { isConnected: true }, $el: { bind() {} }, $: () => content,
            render() { return this; }, render_header() {}, attach_handlers() {}, toggle_classes() {}
        });
        view.initialize();
        return view;
    };
    const tab = Object.assign(Object.create(views.TextTabView.prototype), {
        options: {}, $el: { html() {}, scrollTop() {} }, $: () => content,
        show_loading() { content.loading = true; }, hide_loading() { content.loading = false; }
    });
    tab.initialize();
    let pending;
    const request = assets.make_request;
    assets.make_request = (url, params, success) => {
        if (url === '/rss_feeds/original_text') pending = success;
        else request(url, params, success);
    };
    tab.fetch_and_render(story);
    return {
        assets, story, content,
        finish(data) {
            const complete = pending;
            pending = null;
            complete({ story_id: 'sample', feed_id: 1, ...data });
        }
    };
}

for (const excerpt of ['Excerpt. Ad', 'Excerpt']) {
    test('Text view keeps the full article after filtering a feed containing "' + excerpt + '"', () => {
        const { assets, story, content, finish } = open_text_view(excerpt);
        finish({ original_text: 'Full article. Ad' });
        assets.refresh_hidden_text();
        finish({ original_text: 'Full article', has_hidden_text: true });
        assert.equal(content.article, 'Full article');
        assert.equal(story.get('original_text_has_hidden_text'), true);
    });
}

test('a save during extraction finishes loading even when the article cannot be extracted', () => {
    const { assets, content, finish } = open_text_view('Excerpt. Ad');
    assert.equal(content.loading, true);
    assets.refresh_hidden_text();
    finish({ original_text: null, failed: true });
    assert.equal(content.loading, false);
    assert.equal(content.article, 'Excerpt');
});

test('hiding the entire article leaves it available to reveal instead of falling back to the excerpt', () => {
    const { story, content, finish } = open_text_view('Excerpt');
    finish({ original_text: '', has_hidden_text: true });
    assert.equal(content.article, '');
    assert.equal(story.get('original_text_has_hidden_text'), true);
});

test('a trainer opened beyond the first 100 stories still refreshes the trained story', () => {
    const { assets } = reader();
    for (let i = 0; i < 100; i++) assets.stories.add({ story_hash: '1:' + i });
    assets.stories.add({ story_hash: '2:abc', story_content: 'Excerpt. Ad' });
    const story = assets.stories.last();
    assets.refresh_hidden_text(story);
    assert.equal(story.get('story_content'), 'Excerpt');
});
