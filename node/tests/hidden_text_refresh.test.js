const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

// hidden_text_refresh.test.js exercises the reader's Backbone model and views with separate
// responses for the feed excerpt and the article returned by /rss_feeds/original_text.
function reader() {
    const NEWSBLUR = { Views: {}, reader: {} };
    const context = vm.createContext({ NEWSBLUR, gettext: text => text });
    for (const file of ['vendor/underscore-1.4.3.js', 'vendor/backbone-1.0.0.js',
        'newsblur/common/assetmodel.js', 'newsblur/views/story_detail_view.js']) {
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
        } else if (url === '/rss_feeds/original_text') {
            success({ original_text: 'Full article', has_hidden_text: true });
        } else {
            assert.fail(url);
        }
    };
    return { assets, StoryDetailView: NEWSBLUR.Views.StoryDetailView };
}

for (const excerpt of ['Excerpt. Ad', 'Excerpt']) {
    test('Text view keeps the full article after filtering a feed containing "' + excerpt + '"', () => {
        const { assets, StoryDetailView } = reader();
        assets.stories.add({ story_hash: '1:abc', story_content: excerpt, original_text: 'Full article. Ad' });
        const story = assets.stories.last();
        story.original_text = () => story.get('original_text');
        story.story_content = () => story.get('story_content');
        let article = story.original_text();
        const view = Object.assign(Object.create(StoryDetailView.prototype), {
            model: story, options: { text_view: true }, el: { isConnected: true },
            $el: { bind() {} },
            $: () => ({ html(value) { article = value; }, text() {} }),
            render_header() {}, attach_handlers() {}, toggle_classes() {}
        });
        view.initialize();
        assets.refresh_hidden_text();
        assert.equal(article, 'Full article');
        assert.equal(story.get('original_text_has_hidden_text'), true);
    });
}

test('a trainer opened beyond the first 100 stories still refreshes the trained story', () => {
    const { assets } = reader();
    for (let i = 0; i < 100; i++) assets.stories.add({ story_hash: '1:' + i });
    assets.stories.add({ story_hash: '2:abc', story_content: 'Excerpt. Ad' });
    const story = assets.stories.last();
    assets.refresh_hidden_text(story);
    assert.equal(story.get('story_content'), 'Excerpt');
});
