// story_share_quote.test.js: verifies structured story quoting, entity decoding without
// double-escaping, quote clearing/replacement, highlight quote picker, and Send to… formatting.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const root = path.resolve(__dirname, '../..');

function create_dom() {
    class FakeElement {
        constructor(tag = 'div', attrs = {}) {
            this.tagName = String(tag).toUpperCase();
            this.attrs = {};
            this.classes = new Set();
            this.children = [];
            this.parentNode = null;
            this.style = {};
            this._text = '';
            this.value = '';
            this.selected = false;
            for (const [k, v] of Object.entries(attrs || {})) {
                if (k === 'className' || k === 'class') {
                    this.add_class(v);
                } else {
                    this.attrs[k] = String(v);
                }
            }
        }
        add_class(names) {
            for (const name of String(names || '').split(/\s+/).filter(Boolean)) {
                this.classes.add(name);
            }
        }
        remove_class(names) {
            for (const name of String(names || '').split(/\s+/).filter(Boolean)) {
                this.classes.delete(name);
            }
        }
        has_class(name) {
            return this.classes.has(name);
        }
        setAttribute(k, v) {
            if (k === 'class') {
                this.classes = new Set();
                this.add_class(v);
            } else {
                this.attrs[k] = String(v);
            }
        }
        getAttribute(k) {
            if (k === 'class') return [...this.classes].join(' ');
            return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null;
        }
        removeAttribute(k) {
            delete this.attrs[k];
        }
        appendChild(child) {
            if (child.parentNode) child.parentNode.removeChild(child);
            this.children.push(child);
            child.parentNode = this;
            return child;
        }
        removeChild(child) {
            const idx = this.children.indexOf(child);
            if (idx >= 0) this.children.splice(idx, 1);
            child.parentNode = null;
            return child;
        }
        insertBefore(child, ref) {
            if (child.parentNode) child.parentNode.removeChild(child);
            const idx = this.children.indexOf(ref);
            if (idx >= 0) this.children.splice(idx, 0, child);
            else this.children.push(child);
            child.parentNode = this;
            return child;
        }
        remove() {
            if (this.parentNode) this.parentNode.removeChild(this);
        }
        select() {
            this.selected = true;
        }
        get textContent() {
            if (this.children.length) {
                return this._text + this.children.map((c) => c.textContent).join('');
            }
            return this._text;
        }
        set textContent(v) {
            this.children = [];
            this._text = String(v == null ? '' : v);
        }
        clone() {
            const copy = new FakeElement(this.tagName, Object.assign({}, this.attrs));
            copy.classes = new Set(this.classes);
            copy._text = this._text;
            copy.value = this.value;
            for (const c of this.children) copy.appendChild(c.clone());
            return copy;
        }
    }

    function matches_part(node, part) {
        if (!node || !(node instanceof FakeElement)) return false;
        const trimmed = part.trim();
        if (!trimmed) return false;
        const attr_match = trimmed.match(/^\[([^\]]+)\]$/);
        if (attr_match) {
            return node.getAttribute(attr_match[1]) !== null;
        }
        if (trimmed.startsWith('.')) {
            return trimmed
                .split('.')
                .filter(Boolean)
                .every((cls) => node.has_class(cls));
        }
        return node.tagName.toLowerCase() === trimmed.toLowerCase();
    }

    function matches_selector(node, selector) {
        return String(selector)
            .split(',')
            .some((group) => {
                const tokens = group.trim().split(/\s+/).filter(Boolean);
                if (!tokens.length) return false;
                if (!matches_part(node, tokens[tokens.length - 1])) return false;
                let cur = node.parentNode;
                for (let i = tokens.length - 2; i >= 0; i--) {
                    while (cur && !matches_part(cur, tokens[i])) cur = cur.parentNode;
                    if (!cur) return false;
                    cur = cur.parentNode;
                }
                return true;
            });
    }

    // Minimal HTML parser sufficient for StoryShareView's template output.
    function parse_html_into(parent, html) {
        parent.children = [];
        parent._text = '';
        const stack = [parent];
        const token_re = /<(\/?)([a-zA-Z0-9-]+)([^>]*)>|([^<]+)/g;
        let match;
        while ((match = token_re.exec(html)) !== null) {
            const current = stack[stack.length - 1];
            if (match[4] !== undefined) {
                const raw_text = match[4];
                if (current.tagName === 'TEXTAREA') {
                    current.value += raw_text;
                } else if (raw_text.trim()) {
                    current._text += raw_text;
                }
                continue;
            }
            const is_close = match[1] === '/';
            const tag = match[2].toLowerCase();
            const attr_str = match[3] || '';
            if (is_close) {
                for (let i = stack.length - 1; i > 0; i--) {
                    if (stack[i].tagName.toLowerCase() === tag) {
                        stack.length = i;
                        break;
                    }
                }
                continue;
            }
            const attrs = {};
            const attr_re = /([a-zA-Z0-9_-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'))?/g;
            let am;
            while ((am = attr_re.exec(attr_str)) !== null) {
                if (!am[1]) continue;
                attrs[am[1]] = am[2] !== undefined ? am[2] : (am[3] !== undefined ? am[3] : '');
            }
            const el = new FakeElement(tag, attrs);
            current.appendChild(el);
            if (!attr_str.trim().endsWith('/') && tag !== 'br' && tag !== 'img' && tag !== 'input') {
                stack.push(el);
            }
        }
    }

    class JQ extends Array {
        static get [Symbol.species]() {
            return Array;
        }
        find(selector) {
            const found = [];
            const visit = (node) => {
                for (const child of node.children) {
                    if (matches_selector(child, selector)) found.push(child);
                    visit(child);
                }
            };
            this.forEach(visit);
            return $(found);
        }
        closest(selector) {
            const found = [];
            for (const node of this) {
                let cur = node;
                while (cur && !matches_selector(cur, selector)) cur = cur.parentNode;
                if (cur && !found.includes(cur)) found.push(cur);
            }
            return $(found);
        }
        html(markup) {
            if (arguments.length === 0) return this[0] ? this[0]._raw_html || '' : '';
            for (const node of this) {
                node.children = [];
                node._text = '';
                if (markup instanceof JQ || markup instanceof FakeElement) {
                    for (const child of $(markup)) node.appendChild(child);
                } else {
                    node._raw_html = String(markup);
                    parse_html_into(node, String(markup));
                }
            }
            return this;
        }
        text(value) {
            if (arguments.length === 0) return this.map((n) => n.textContent).join('');
            for (const node of this) node.textContent = value;
            return this;
        }
        val(value) {
            if (arguments.length === 0) return this[0] ? this[0].value : '';
            for (const node of this) node.value = String(value == null ? '' : value);
            return this;
        }
        attr(name, value) {
            if (typeof name === 'object') {
                for (const [k, v] of Object.entries(name)) this.attr(k, v);
                return this;
            }
            if (arguments.length === 1) return this[0] ? this[0].getAttribute(name) : undefined;
            for (const node of this) node.setAttribute(name, value);
            return this;
        }
        removeAttr(name) {
            for (const node of this) node.removeAttribute(name);
            return this;
        }
        addClass(cls) {
            for (const node of this) node.add_class(cls);
            return this;
        }
        removeClass(cls) {
            for (const node of this) node.remove_class(cls);
            return this;
        }
        toggleClass(cls, state) {
            for (const node of this) {
                const on = arguments.length > 1 ? !!state : !node.has_class(cls);
                if (on) node.add_class(cls);
                else node.remove_class(cls);
            }
            return this;
        }
        hasClass(cls) {
            return this.some((node) => node.has_class(cls));
        }
        before(item) {
            const target = this[0];
            if (!target || !target.parentNode) return this;
            for (const child of $(item)) {
                target.parentNode.insertBefore(child, target);
            }
            return this;
        }
        after(item) {
            const target = this[0];
            if (!target || !target.parentNode) return this;
            const parent = target.parentNode;
            let idx = parent.children.indexOf(target) + 1;
            for (const child of $(item)) {
                if (child.parentNode) child.parentNode.removeChild(child);
                parent.children.splice(idx++, 0, child);
                child.parentNode = parent;
            }
            return this;
        }
        append(item) {
            if (!this[0]) return this;
            for (const child of $(item)) {
                if (child instanceof FakeElement) this[0].appendChild(child);
                else if (typeof child === 'string') this[0]._text += child;
            }
            return this;
        }
        empty() {
            for (const node of this) {
                node.children = [];
                node._text = '';
            }
            return this;
        }
        remove() {
            for (const node of this) node.remove();
            return this;
        }
        contents() {
            const out = [];
            for (const node of this) out.push(...node.children);
            return $(out);
        }
        unwrap() {
            for (const node of this) {
                const parent = node.parentNode;
                if (!parent || !parent.parentNode) continue;
                const grand = parent.parentNode;
                grand.insertBefore(node, parent);
                parent.remove();
            }
            return this;
        }
        each(fn) {
            this.forEach((node, idx) => fn.call(node, idx, node));
            return this;
        }
        clone() {
            return $(this.map((n) => n.clone()));
        }
        css(prop, val) {
            for (const node of this) {
                if (typeof prop === 'object') Object.assign(node.style, prop);
                else node.style[prop] = val;
            }
            return this;
        }
        height() {
            return 120;
        }
        data() {
            return undefined;
        }
        removeData() {
            return this;
        }
        animate(_, opts) {
            if (opts && opts.complete) opts.complete();
            return this;
        }
        autosize() {
            return this;
        }
        focus() {
            return this;
        }
        on() {
            return this;
        }
        off() {
            return this;
        }
        bind() {
            return this;
        }
        unbind() {
            return this;
        }
        siblings() {
            return $();
        }
    }

    const body = new FakeElement('body');
    const document = {
        body,
        createElement(tag) {
            return new FakeElement(tag);
        },
        execCommand() {
            return true;
        },
    };

    function $(item, context_root) {
        if (item == null) return new JQ();
        if (item instanceof JQ) return item;
        if (item instanceof FakeElement) return new JQ(item);
        if (Array.isArray(item)) return new JQ(...item);
        if (typeof item === 'string') {
            if (context_root) return $(context_root).find(item);
            if (item.trim().startsWith('<')) {
                const wrapper = new FakeElement('div');
                parse_html_into(wrapper, item);
                return new JQ(...wrapper.children);
            }
            return $(body).find(item);
        }
        return new JQ();
    }

    $.make = function (tag, attrs, content) {
        if (typeof attrs === 'string' || Array.isArray(attrs)) {
            content = attrs;
            attrs = {};
        }
        const el = new FakeElement(tag, attrs || {});
        if (Array.isArray(content)) {
            for (const child of content) {
                if (!child) continue;
                if (child instanceof FakeElement) el.appendChild(child);
                else if (child instanceof JQ) child.forEach((c) => el.appendChild(c));
                else if (typeof child === 'string') el._text += child;
            }
        } else if (typeof content === 'string') {
            el._text = content;
        }
        return $(el);
    };
    $.extend = Object.assign;
    $.isFunction = (fn) => typeof fn === 'function';
    $.isArray = Array.isArray;

    return { FakeElement, $, document, body };
}

function load_quote_env(options = {}) {
    const dom = create_dom();
    const ajax_calls = [];
    const toast_calls = [];
    const share_requests = [];

    dom.$.ajax = (opts) => {
        ajax_calls.push(opts);
        if (options.ajax_response && opts.success) {
            opts.success(options.ajax_response);
        }
    };

    const selection_clears = [];
    const window_obj = {
        getSelection() {
            return {
                removeAllRanges() {
                    selection_clears.push(true);
                },
            };
        },
    };

    const NEWSBLUR = {
        Globals: {
            is_authenticated: true,
            is_archive: true,
            user_id: 1,
            blurblog_user_id: 1,
            MEDIA_URL: '/media/',
        },
        Views: {
            ProfileThumb: { create: () => null },
        },
        Models: {},
        Collections: {},
        app: {},
        reader: {
            active_feed: '42',
            flags: {},
            blur_to_page() {},
            hide_confirm_story_share_menu_item() {},
        },
        assets: {
            social_services: {},
            user_profile: { get: () => '' },
            user_profiles: {
                find: () => ({ get: (k) => ({ username: 'sam', photo_url: '/avatar.png', protected: false }[k]) }),
            },
            get_feed: () => ({ get: () => 99 }),
            mark_story_as_shared(data, cb) {
                share_requests.push(data);
                if (options.on_share) options.on_share(data, cb);
            },
            mark_story_as_unshared(data, cb) {
                share_requests.push({ unshare: true, ...data });
                if (options.on_unshare) options.on_unshare(data, cb);
            },
        },
        ReaderToast: {
            feed_accent_color: () => '#3D8B40',
            show(opts) {
                toast_calls.push(opts);
            },
        },
        log() {},
    };

    const context = {
        window: window_obj,
        document: dom.document,
        navigator: options.navigator || {},
        $: dom.$,
        jQuery: dom.$,
        gettext: (s) => s,
        interpolate: (fmt, vars) => fmt.replace(/%\((\w+)\)s/g, (_, k) => (vars && k in vars ? vars[k] : '')),
        NEWSBLUR,
        console,
        setTimeout,
        clearTimeout,
    };
    window_obj.NEWSBLUR = NEWSBLUR;

    vm.createContext(context);
    for (const file of [
        'media/js/vendor/underscore-1.4.3.js',
        'media/js/vendor/underscore.string.js',
        'media/js/vendor/backbone-1.0.0.js',
        'media/js/newsblur/common/assetmodel.js',
        'media/js/newsblur/social_page/social_page_assets.js',
        'media/js/newsblur/views/story_share_view.js',
        'media/js/newsblur/views/story_comment_view.js',
        'media/js/newsblur/views/story_detail_view.js',
    ]) {
        vm.runInContext(fs.readFileSync(path.join(root, file), 'utf8'), context);
    }

    return {
        context,
        dom,
        NEWSBLUR,
        Backbone: context.Backbone,
        _: context._,
        ajax_calls,
        toast_calls,
        share_requests,
        selection_clears,
    };
}

function mount_share_view(env, story_attrs) {
    const story = new env.Backbone.Model(
        Object.assign(
            {
                id: 'story:1',
                story_feed_id: 42,
                shared: false,
                shared_comments: '',
                highlights: [],
            },
            story_attrs
        )
    );
    const root_el = env.dom.document.createElement('div');
    env.dom.body.appendChild(root_el);
    const view = new env.NEWSBLUR.Views.StoryShareView({
        model: story,
        el: root_el,
    });
    view.render();
    return { view, story, root_el };
}

test('extract_quote_from_comments decodes HTML entities in a single pass and avoids double-escaping on round-trip', () => {
    const env = load_quote_env();
    const proto = env.NEWSBLUR.Views.StoryShareView.prototype;

    const extracted = proto.extract_quote_from_comments(
        '<blockquote>Tenting traps &amp; turns &lt;crust&gt; &quot;soft&quot; &#x27;fast&#39; 1&#x2F;2<br>Line &amp;lt;2&amp;gt;</blockquote>\nBest tip.'
    );
    assert.equal(extracted.quote, 'Tenting traps & turns <crust> "soft" \'fast\' 1/2\nLine &lt;2&gt;');
    assert.equal(extracted.comments, 'Best tip.');

    // Initializing from legacy shared_comments without shared_quote populates decoded pending_quote
    // and escapes it exactly once when rendering HTML and rebuilding blockquote on save.
    const { view } = mount_share_view(env, {
        shared: true,
        shared_comments: '<blockquote>A &amp; B &lt; &quot;C&quot;</blockquote>\nMy note',
    });
    assert.equal(view.pending_quote, 'A & B < "C"');
    assert.ok(view.$el.html().includes('<blockquote>A &amp; B &lt; &quot;C&quot;</blockquote>'));
    assert.ok(!view.$el.html().includes('&amp;amp;'), 'rendered template must never double-escape entities');

    view.mark_story_as_shared({ source: 'sideoption' });
    assert.equal(env.share_requests.length, 1);
    assert.equal(env.share_requests[0].quote, 'A & B < "C"');
    assert.equal(
        env.share_requests[0].comments,
        '<blockquote>A &amp; B &lt; &quot;C&quot;</blockquote>\nMy note'
    );
    assert.ok(!env.share_requests[0].comments.includes('&amp;amp;'), 'submitted comments must never double-escape');
});

test('StoryShareView prefers structured shared_quote and StoryComment escapes structured quote safely once', () => {
    const env = load_quote_env();
    const { view } = mount_share_view(env, {
        shared: true,
        shared_quote: 'Structured & <clean> quote',
        shared_comments: '<blockquote>Stale quote</blockquote>\nFollow-up comment',
    });
    assert.equal(view.pending_quote, 'Structured & <clean> quote');
    assert.equal(view.$('.NB-sideoption-share-comments').val(), 'Follow-up comment');

    // StoryComment prefers structured quote and escapes HTML once (preventing XSS and double-escaping).
    const comment_model = new env.Backbone.Model({
        user_id: 1,
        quote: 'Heat & <script>alert(1)</script>\nSecond line',
        comments: '<blockquote>Heat &amp; bad</blockquote>\nGreat article',
        shared_date: '2 minutes',
        liking_users: [],
    });
    const comment_view = new env.NEWSBLUR.Views.StoryComment({
        model: comment_model,
        story: new env.Backbone.Model({ id: 'story:1' }),
    });
    comment_view.render();
    const content_el = comment_view.$('.NB-story-comment-content')[0];
    assert.ok(content_el._text.includes('<blockquote>Heat &amp; &lt;script&gt;alert(1)&lt;&#x2F;script&gt;<br>Second line</blockquote>'));
    assert.ok(!content_el._text.includes('<script>'), 'comment quote must never inject unescaped tags');
    assert.ok(!content_el._text.includes('&amp;amp;'), 'comment quote must never double-escape');
});

test('single-quote replacement, explicit quote clearing (quote: ""), and post_share_story sync work end-to-end', () => {
    const env = load_quote_env();
    const { view, story } = mount_share_view(env, {
        shared: true,
        shared_quote: 'First quote',
        shared_comments: '<blockquote>First quote</blockquote>\nMy take',
    });

    // Setting a second quote replaces the first; only one blockquote exists.
    view.set_quote('Replacement quote');
    assert.equal(view.pending_quote, 'Replacement quote');
    assert.equal(view.$('.NB-sideoption-share-quote').length, 1);
    assert.equal(view.$('.NB-sideoption-share-quote blockquote').text(), 'Replacement quote');
    assert.equal(view.$('.NB-sideoption-share-save').text(), 'Share with comment');
    assert.equal(view.$('.NB-sideoption-share-unshare').hasClass('NB-hidden'), false);

    // Clearing the comment leaves quote-only label ("Share with quote").
    view.$('.NB-sideoption-share-comments').val('');
    view.update_share_button_label();
    assert.equal(view.$('.NB-sideoption-share-save').text(), 'Share with quote');
    assert.equal(view.$('.NB-sideoption-share-unshare').hasClass('NB-hidden'), false);

    // Removing the quote clears pending_quote and sends quote: "" explicitly on save.
    view.$('.NB-sideoption-share-comments').val('Keeping only my note');
    view.remove_quote();
    assert.equal(view.pending_quote, null);
    assert.equal(view.$('.NB-sideoption-share-quote').length, 0);
    assert.equal(view.$('.NB-sideoption-share-save').text(), 'Share with comment');

    view.mark_story_as_shared({ source: 'sideoption' });
    assert.equal(env.share_requests[0].quote, '');
    assert.equal(env.share_requests[0].comments, 'Keeping only my note');

    // post_share_story syncs from returned story payload and clears cleanly on unshare.
    view.post_share_story(true, {
        story: {
            shared_quote: 'Server quote & note',
            shared_comments: '<blockquote>Server quote &amp; note</blockquote>\nSaved body',
        },
    });
    assert.equal(view.pending_quote, 'Server quote & note');
    assert.equal(view.$('.NB-sideoption-share-quote blockquote').text(), 'Server quote & note');
    assert.equal(view.$('.NB-sideoption-share-comments').val(), 'Saved body');

    view.post_share_story(false, {});
    assert.equal(view.pending_quote, null);
    assert.equal(story.get('shared_quote'), '');
    assert.equal(story.get('shared_comments'), '');
    assert.equal(view.$('.NB-sideoption-share-quote').length, 0);
    assert.equal(view.$('.NB-sideoption-share-comments').val(), '');
});

test('AssetModel and SocialPageAssets pass explicit quote (including "") and omit quote when undefined', () => {
    const env = load_quote_env();
    const asset_requests = [];
    const assets = Object.create(env.NEWSBLUR.AssetModel.prototype);
    assets.make_request = (url, data) => asset_requests.push({ url, data });

    assets.mark_story_as_shared({ story_id: 's1', story_feed_id: 42, comments: 'Hi', quote: '' }, () => {}, () => {});
    assert.equal(asset_requests[0].url, '/social/share_story');
    assert.equal(asset_requests[0].data.quote, '');

    assets.mark_story_as_shared({ story_id: 's1', story_feed_id: 42, comments: '<blockquote>Legacy</blockquote>' }, () => {}, () => {});
    assert.equal('quote' in asset_requests[1].data, false, 'omitting quote must not overwrite legacy blockquote');

    const social_requests = [];
    const social_assets = Object.create(env.NEWSBLUR.SocialPageAssets.prototype);
    social_assets.make_request = (url, data) => social_requests.push({ url, data });

    social_assets.mark_story_as_shared({ story_id: 's1', story_feed_id: 42, comments: 'Hi', quote: 'Quoted text' }, () => {}, () => {});
    assert.equal(social_requests[0].url, '/social/share_story');
    assert.equal(social_requests[0].data.quote, 'Quoted text');

    social_assets.mark_story_as_shared({ story_id: 's1', story_feed_id: 42, comments: 'Hi', quote: '' }, () => {}, () => {});
    assert.equal(social_requests[1].data.quote, '');
});

test('StoryShareView highlight picker attaches single highlight immediately, toggles list for multiple, and syncs on change:highlights', () => {
    const env = load_quote_env();
    const { view, story } = mount_share_view(env, { highlights: [] });

    // No highlights: picker stays hidden.
    assert.equal(view.$('.NB-sideoption-share-highlights').hasClass('NB-hidden'), true);

    // Adding a single highlight via change:highlights reveals the button without opening a list.
    story.set('highlights', ['Only highlight']);
    assert.equal(view.$('.NB-sideoption-share-highlights').hasClass('NB-hidden'), false);
    assert.equal(view.$('.NB-sideoption-share-highlight-count').length, 0);

    view.click_highlight_trigger();
    assert.equal(view.pending_quote, 'Only highlight');
    assert.equal(view.highlight_picker_open, false);
    assert.equal(view.$('.NB-sideoption-share-quote blockquote').text(), 'Only highlight');

    // Adding a second highlight updates the count badge and lets clicking toggle the inline list.
    story.set('highlights', ['First highlight', 'Second highlight']);
    assert.equal(view.$('.NB-sideoption-share-highlight-count').text(), '(2)');

    view.click_highlight_trigger();
    assert.equal(view.highlight_picker_open, true);
    assert.equal(view.$('.NB-sideoption-share-highlight-list').hasClass('NB-hidden'), false);
    const options = view.$('.NB-sideoption-share-highlight-option');
    assert.equal(options.length, 2);
    assert.equal(options[1].textContent, 'Second highlight');

    // Picking the second highlight replaces the quote and closes the list.
    view.select_highlight_quote({
        currentTarget: options[1],
        preventDefault() {},
        stopPropagation() {},
    });
    assert.equal(view.pending_quote, 'Second highlight');
    assert.equal(view.highlight_picker_open, false);
    assert.equal(view.$('.NB-sideoption-share-highlight-list').hasClass('NB-hidden'), true);
    assert.equal(view.$('.NB-sideoption-share-quote blockquote').text(), 'Second highlight');
});

test('StoryDetailView selection menu includes Quote + Send to… and formats Send to… text with entity decoding', () => {
    const env = load_quote_env();
    const story = new env.Backbone.Model({
        id: 'story:1',
        story_feed_id: 42,
        story_title: '<em>Resting</em> Pork Chops &amp; &ldquo;Crisp&rdquo; Crusts &#x27;101&#x27;',
        story_permalink: 'https://example.com/pork-chops',
    });
    const detail = Object.assign(Object.create(env.NEWSBLUR.Views.StoryDetailView.prototype), {
        model: story,
    });

    for (const is_highlighted of [false, true]) {
        const html = detail.selection_menu_html(is_highlighted);
        const quote_idx = html.indexOf('NB-quote-selection');
        const send_idx = html.indexOf('NB-send-selection');
        assert.ok(quote_idx > 0, 'selection menu must include Quote');
        assert.ok(send_idx > quote_idx, 'selection menu must place Send to… right beside Quote');
        assert.ok(html.includes('Send to…'));
    }

    const with_title = detail.format_quote_for_send(
        'Tenting traps steam & turns it soft.',
        story.get('story_title'),
        story.get('story_permalink')
    );
    assert.equal(
        with_title.formatted,
        '\u201CTenting traps steam & turns it soft.\u201D \u2014 Resting Pork Chops & \u201CCrisp\u201D Crusts \'101\'\nhttps://example.com/pork-chops'
    );
    assert.equal(
        with_title.share_text,
        '\u201CTenting traps steam & turns it soft.\u201D \u2014 Resting Pork Chops & \u201CCrisp\u201D Crusts \'101\''
    );

    const without_title = detail.format_quote_for_send(
        'Important passage',
        '',
        'https://example.com/no-title'
    );
    assert.equal(without_title.share_text, '\u201CImportant passage\u201D');
    assert.equal(without_title.formatted, '\u201CImportant passage\u201D\nhttps://example.com/no-title');
});

test('send_selected_text cleans up selection, uses navigator.share when present, ignores AbortError, and falls back to clipboard + toast', async () => {
    const share_calls = [];
    const clipboard_writes = [];
    let share_impl = (data) => {
        share_calls.push(data);
        return Promise.resolve();
    };

    const env = load_quote_env({
        navigator: {
            share: (data) => share_impl(data),
            clipboard: {
                writeText: (text) => {
                    clipboard_writes.push(text);
                    return Promise.resolve();
                },
            },
        },
    });

    let tooltip_hides = 0;
    let reapplied = 0;
    const story = new env.Backbone.Model({
        id: 'story:1',
        story_feed_id: 42,
        story_title: 'Wire Rack &amp; Crust',
        story_permalink: 'https://example.com/rack',
    });
    const detail = Object.assign(Object.create(env.NEWSBLUR.Views.StoryDetailView.prototype), {
        model: story,
        serialized_highlight: 'Airflow keeps it crisp.',
        tooltip: { tooltips: [{ hide: () => { tooltip_hides += 1; } }] },
        $(sel) {
            return env.dom.$();
        },
        apply_starred_story_selections() {
            reapplied += 1;
        },
    });

    // 1. navigator.share succeeds
    assert.equal(detail.send_selected_text(), true);
    assert.equal(tooltip_hides, 1);
    assert.equal(reapplied, 1);
    assert.equal(env.selection_clears.length, 1);
    assert.deepEqual(JSON.parse(JSON.stringify(share_calls[0])), {
        title: 'Wire Rack & Crust',
        text: '\u201CAirflow keeps it crisp.\u201D \u2014 Wire Rack & Crust',
        url: 'https://example.com/rack',
    });
    assert.equal(clipboard_writes.length, 0);

    // 2. navigator.share AbortError is ignored (does NOT copy to clipboard)
    share_impl = () => Promise.reject(Object.assign(new Error('cancelled'), { name: 'AbortError' }));
    detail.send_selected_text();
    await new Promise((r) => setImmediate(r));
    assert.equal(clipboard_writes.length, 0);

    // 3. navigator.share non-abort error falls back to clipboard + toast
    share_impl = () => Promise.reject(Object.assign(new Error('not allowed'), { name: 'NotAllowedError' }));
    detail.send_selected_text();
    await new Promise((r) => setImmediate(r));
    await new Promise((r) => setImmediate(r));
    assert.equal(
        clipboard_writes[0],
        '\u201CAirflow keeps it crisp.\u201D \u2014 Wire Rack & Crust\nhttps://example.com/rack'
    );
    assert.equal(env.toast_calls.length, 1);
    assert.equal(env.toast_calls[0].title, 'Quote copied to clipboard');

    // 4. Without navigator.share or navigator.clipboard, textarea execCommand fallback runs and shows toast
    delete env.context.navigator.share;
    delete env.context.navigator.clipboard;
    let exec_copied = 0;
    env.dom.document.execCommand = (cmd) => {
        if (cmd === 'copy') exec_copied += 1;
        return true;
    };
    detail.send_selected_text();
    assert.equal(exec_copied, 1);
    assert.equal(env.toast_calls.length, 2);
});
