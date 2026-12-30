const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = file => fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
const text_utils = require('../../media/js/newsblur/common/text_utils.js');

// site_names.test.js: the text a browser shows for markup holding no tags, read from the references underscore's
// escape (<%- %>) writes.
function shown(markup) {
    assert.doesNotMatch(markup, /<[a-z/!]/i, 'a name was drawn as markup: ' + markup);
    const references = { amp: '&', lt: '<', gt: '>', quot: '"', '#x27': '\'', '#x2F': '/' };
    return markup.replace(/&(amp|lt|gt|quot|#x27|#x2F);/g, (reference, name) => references[name]);
}

// site_names.test.js: every view, dialog and model that draws a site's name, on the underscore the reader ships,
// without a page. Markup a view would put in the page is kept in drawn, as the browser would read it; a value a
// dialog sets on one of its controls is kept in set as [selector, 'text' or 'html', value].
function views() {
    const drawn = [];
    const set = [];
    const control = selector => {
        const element = {
            length: 0,
            first: () => element,
            replaceWith() {},
            prepend() {},
            hide: () => element,
            show: () => element,
            text(value) { set.push([selector, 'text', value]); return element; },
            html(value) { set.push([selector, 'html', value]); return element; },
        };
        return element;
    };
    const context = {
        NEWSBLUR: {
            Views: { ClassifierNotificationPopover: { CHANNEL_ICONS: {} } },
            Models: {},
            Collections: {},
            reader: { flags: {} },
            app: {},
            assets: {
                is_team_site: feed_id => feed_id == 84,
                view_setting: () => 'all',
                preference: () => false,
                get_feed_folders: () => [],
                get_folder_auto_mark_read: () => null,
                user_profiles: { find: () => null },
            },
            classifier_filter_utils: { read_filter_for_matching_view: read_filter => read_filter },
        },
        // site_names.test.js: a view's second argument holds its static rules, which Backbone puts on the view itself.
        Backbone: { View: { extend: (methods, statics) => Object.assign(methods, statics) }, Model: { extend: methods => methods }, Collection: { extend: methods => methods } },
        $: Object.assign(target => {
            if (typeof target == 'string' && target.trim().charAt(0) == '<') {
                drawn.push(target);
                return {};
            }
            return control(target);
        }, { favicon_html: () => '', favicon_el: () => null }),
        Inflector: { commas: number => String(number) },
        gettext: text => text,
        ngettext: (singular, plural, count) => (count == 1 ? singular : plural),
        interpolate: (format, values) => format.replace(/%\((\w+)\)s/g, (match, name) => String(values[name])),
    };
    vm.runInNewContext(read('media/js/vendor/underscore-1.4.3.js'), context);
    for (const file of ['common/text_utils.js', 'common/modal.js', 'views/feed_title_view.js', 'views/story_title_view.js',
        'views/story_detail_view.js', 'views/feed_notification_view.js', 'views/feed_search_header.js',
        'models/saved_searches.js', 'models/dashboard_rivers.js', 'reader/reader_classifier.js']) {
        vm.runInNewContext(read('media/js/newsblur/' + file), context);
    }
    return { context, drawn, set, views: context.NEWSBLUR.Views };
}

function site(id, feed_title, kind) {
    return {
        id: id,
        get: name => ({ feed_title: feed_title, num_subscribers: 12, notification_types: [], average_stories_per_month: 40 })[name],
        unread_counts: () => ({ ps: 0, nt: 0, ng: 0 }),
        is_feed: () => kind != 'search',
        is_search: () => kind == 'search',
        is_social: () => false,
        is_starred: () => false,
    };
}

// site_names.test.js: the text inside each <b> of a sentence the reader marks up itself.
const bold_text = markup => [...markup.matchAll(/<b>([\s\S]*?)<\/b>/g)].map(match => shown(match[1]));

// site_names.test.js: a stored name with a reference in it, one with a tag typed into it, and what each shows.
const NAMES = [['Tom &amp; Jerry', 'Tom & Jerry'], ['<i>Harbor</i> Ledger', '<i>Harbor</i> Ledger']];

// site_names.test.js: views/feed_title_view.js render, for a row of the feed list, keeping what is between the
// row's feed_title tags.
function feed_list_row(feed) {
    const page = views();
    const row = Object.assign(Object.create(page.views.FeedTitleView), {
        model: feed,
        options: { type: 'feed', depth: 1 },
        $el: { replaceWith() {}, unbind() { return this; }, bind() { return this; } },
        extra_classes: () => '',
        setElement() {},
        render_team_marks() {},
        render_counts() {},
        setup_tooltips() {},
        render_updated_time() {},
    });
    row.render();
    return page.drawn[0].match(/<span class="feed_title" dir="auto">\s*([\s\S]*?)\s*<\/span>/)[1];
}

test('a site\'s stored name is decoded once into text', () => {
    const decode = text_utils.decode_entities;
    assert.equal(decode('Tom &amp; Jerry'), 'Tom & Jerry');
    assert.equal(decode('Tom &amp;amp; Jerry'), 'Tom &amp; Jerry');
    assert.equal(decode('&lt;b&gt;Harbor&lt;/b&gt;'), '<b>Harbor</b>');
    // Numeric references, and the named ones beyond the five underscore knows.
    assert.equal(decode('Caf&#233; &#x2014; Pilot&rsquo;s&nbsp;Log &#x1F4F0;'), 'Café — Pilot’s Log 📰');
    // A reference to no character reads as the replacement character, as a browser reads it.
    assert.equal(decode('Tide &#xD800; Table'), 'Tide � Table');
    // Text that only looks like a reference stays as it was stored.
    assert.equal(decode('AT&T &notareference; Q&A'), 'AT&T &notareference; Q&A');
    assert.equal(decode('<b>Harbor</b>'), '<b>Harbor</b>');
    assert.equal(decode(null), '');
});

test('the feed list draws every site\'s name as text decoded once, a team site\'s and one\'s own alike', () => {
    // Site 84 is a team site (NEWSBLUR.assets.is_team_site above), site 12 one of the person's own.
    for (const id of [84, 12]) {
        const which = 'site ' + id;
        assert.equal(shown(feed_list_row(site(id, 'Tom &amp; Jerry'))), 'Tom & Jerry', which);
        assert.equal(shown(feed_list_row(site(id, 'Tom &amp;amp; Jerry'))), 'Tom &amp; Jerry', which);
        assert.equal(shown(feed_list_row(site(id, '&lt;b&gt;Harbor&lt;/b&gt;'))), '<b>Harbor</b>', which);
        // A tag in a name is shown as the tag's own characters.
        assert.equal(shown(feed_list_row(site(id, '<i>Harbor</i> Ledger'))), '<i>Harbor</i> Ledger', which);
    }
    // models/saved_searches.js: a saved search's title is the reader's own markup, its query and site in bold.
    assert.equal(feed_list_row(site('search:84:tide', '"<b>tide</b>" in <b>Harbor Ledger</b>', 'search')),
        '"<b>tide</b>" in <b>Harbor Ledger</b>');
});

test('the story list and the story header draw a site\'s name the same way, and so does a rename heard while a story is open', () => {
    const page = views();
    const feed = site(84, 'Tom &amp;amp; <i>Jerry</i>');
    const story = {
        get: name => ({
            story_title: 'Dredging resumes', story_permalink: 'https://harbor.example/dredging', story_tags: [],
            comment_count_friends: 0, commented_by_friends: [],
        })[name],
        image_url: () => null,
        story_authors: () => '',
        formatted_short_date: () => 'Today',
        formatted_long_date: () => 'Today, 9:00am',
    };
    const params = {
        story, feed, story_feed: feed, options: {}, show_content_preview: false, content_preview_class: '',
        show_image_preview: false, show_inline_author: false, pane_anchor: 'west',
        row_style: '', row_layout: 'split', row_pieces: '', row: {},
    };
    const titles = page.views.StoryTitleView;
    for (const [template, extra] of [
        ['template', { row_layout: 'split' }],
        ['template', { row_layout: 'list' }],
        ['grid_template', {}],
        ['magazine_template', {}],
    ]) {
        const markup = titles[template](Object.assign({}, params, extra)).match(/<span class="feed_title" dir="auto">([\s\S]*?)<\/span>/)[1];
        assert.equal(shown(markup), 'Tom &amp; <i>Jerry</i>', template);
    }
    const header = page.views.StoryDetailView.story_header_template(Object.assign({}, params, {
        title: 'Dredging resumes', authors_score: null, tags_score: null, url_match: null, prompt_classifiers: [],
        score_icon_html: () => '', classifier_filter_button_html: () => '',
        site_feed: feed, site_color: '', site_fade: '', site_border: '', site_domain: '', lead_image: null, tag: '',
        header_dates: { relative: 'Today', month: 'Dec', day: '25', weekday: 'Fri', short_date: 'Dec 25', sortable: '2026-12-25' },
        reading_minutes: 3,
    }));
    assert.equal(shown(header.match(/<span class="NB-feed-story-header-title" dir="auto">([\s\S]*?)<\/span>/)[1]), 'Tom &amp; <i>Jerry</i>');

    // A rename heard while the story is drawn (models/feeds.js change:feed_title) sets the same text.
    for (const [view, selector] of [[titles, '.feed_title'], [page.views.StoryDetailView, '.NB-feed-story-header-title']]) {
        const set = [];
        const drawing = Object.assign(Object.create(view), {
            story_feed: site(84, 'Tom &amp; Jerry'),
            $: asked => ({ text: value => set.push([asked, value]), html: value => set.push([asked, 'markup', value]) }),
        });
        drawing.update_feed_title();
        assert.deepEqual(set, [[selector, 'Tom & Jerry']]);
    }
});

test('a dialog\'s subtitle draws the site\'s name as text decoded once, in the site dialogs and the trainer', () => {
    for (const [stored, expected] of NAMES) {
        // common/modal.js initialize_feed, under site settings, statistics, notifications and recommend.
        const page = views();
        const dialog = { options: {}, $modal: {}, model: { get_feed: () => site(84, stored) } };
        page.context.NEWSBLUR.Modal.prototype.initialize_feed.call(dialog, 84);
        const title = '.NB-modal-subtitle .NB-modal-feed-title';
        assert.deepEqual(page.set.filter(entry => entry[0] == title), [[title, 'text', expected]], 'site dialog: ' + stored);

        // reader/reader_classifier.js find_story_and_feed, under the trainer.
        const trainer_page = views();
        const trainer = Object.assign(Object.create(trainer_page.context.NEWSBLUR.ReaderClassifierFeed.prototype), {
            feed_id: 84, options: { feed_loaded: true }, $modal: {},
            model: { get_feed: () => site(84, stored), get_feed_tags: () => [], get_feed_authors: () => [] },
        });
        trainer.find_story_and_feed();
        assert.deepEqual(trainer_page.set.filter(entry => entry[0] == title), [[title, 'text', expected]], 'trainer: ' + stored);
    }
});

test('the notifications dialog draws each site\'s name as text decoded once', () => {
    for (const [stored, expected] of NAMES) {
        const page = views();
        const row = Object.assign(Object.create(page.views.FeedNotificationView), {
            model: site(84, stored),
            options: { popover: false },
            $el: { replaceWith() {} },
            setElement() {},
        });
        row.render();
        assert.equal(shown(page.drawn[0].match(/<div class="NB-feed-title">([\s\S]*?)<\/div>/)[1]), expected, stored);
    }
});

test('searching a site names the site and the query as text inside the sentence\'s own bold', () => {
    const searched = (stored, query) => {
        const page = views();
        Object.assign(page.context.NEWSBLUR.reader, {
            active_feed: 84,
            flags: { search: query, searching: true },
            feed_title: () => stored,
        });
        page.context.NEWSBLUR.assets.get_feed = () => site(84, stored);
        Object.create(page.views.FeedSearchHeader).make_title();
        return bold_text(page.drawn[0]);
    };
    for (const [stored, expected] of NAMES) {
        assert.deepEqual(searched(stored, 'tide & wind'), [expected, 'tide & wind'], stored);
    }
    // A query with a tag typed into it shows as typed.
    assert.deepEqual(searched('Harbor Ledger', '<img src=x> tide'), ['Harbor Ledger', '<img src=x> tide']);
});

test('a saved search\'s and a dashboard river\'s title is the reader\'s markup with the query and the site\'s name as text in it', () => {
    const titled = (model, stored, query) => {
        const page = views();
        page.context.NEWSBLUR.reader.feed_title = () => stored;
        const attributes = { feed_id: 'feed:84', river_id: 'feed:84', query: query };
        const instance = Object.assign(Object.create(page.context.NEWSBLUR.Models[model]), {
            get: name => attributes[name],
            set: (name, value) => { attributes[name] = value; },
            favicon_url: () => '/media/img/icons/nouns/search.svg',
        });
        instance.initialize();
        return attributes.feed_title;
    };
    for (const model of ['SavedSearchFeed', 'DashboardRiver']) {
        for (const [stored, expected] of NAMES) {
            assert.deepEqual(bold_text(titled(model, stored, 'tide & wind')), ['tide & wind', expected], model + ': ' + stored);
        }
        assert.deepEqual(bold_text(titled(model, 'Harbor Ledger', '<img src=x> tide')), ['<img src=x> tide', 'Harbor Ledger'], model);
    }
    // The feed list draws a saved search's title as the markup it is (feed_title_view.js title_markup).
    const title = titled('SavedSearchFeed', '<i>Harbor</i> Ledger', '<img src=x> tide');
    assert.deepEqual(bold_text(feed_list_row(site('search:feed:84:tide', title, 'search'))), ['<img src=x> tide', '<i>Harbor</i> Ledger']);
});
