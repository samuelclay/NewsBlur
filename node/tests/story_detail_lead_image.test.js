// story_detail_lead_image.test.js: verifies Story Detail hero lead-image minimum dimension gating
// (250x120 natural px), inline copy preservation when rejected, candidate fallback promotion,
// lightbox routing to the promoted candidate, and stale-probe cancellation in story_detail_view.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const root = path.resolve(__dirname, '../..');

function create_fake_node(tag, attrs = {}) {
    const classes = new Set(String(attrs.class || '').split(/\s+/).filter(Boolean));
    const attr_map = { ...attrs };
    delete attr_map.class;
    const style_props = {};
    const listeners = {};

    const node = {
        tagName: tag.toUpperCase(),
        attrs: attr_map,
        complete: Boolean(attrs.complete),
        naturalWidth: Number(attrs.naturalWidth || 0),
        naturalHeight: Number(attrs.naturalHeight || 0),
        get src() {
            return attr_map.src || '';
        },
        set src(val) {
            attr_map.src = String(val);
        },
        classList: {
            add: (c) => classes.add(c),
            remove: (c) => classes.delete(c),
            contains: (c) => classes.has(c),
            toggle: (c, force) => {
                if (force === undefined) {
                    if (classes.has(c)) classes.delete(c);
                    else classes.add(c);
                } else if (force) {
                    classes.add(c);
                } else {
                    classes.delete(c);
                }
            },
        },
        style: {
            setProperty: (k, v) => { style_props[k] = String(v); },
            getPropertyValue: (k) => style_props[k] || '',
            removeProperty: (k) => { delete style_props[k]; },
        },
        getAttribute: (k) => (Object.prototype.hasOwnProperty.call(attr_map, k) ? attr_map[k] : null),
        setAttribute: (k, v) => { attr_map[k] = String(v); },
        removeAttribute: (k) => { delete attr_map[k]; },
        _listeners: listeners,
        trigger: (event_name) => {
            const list = (listeners[event_name] || []).slice();
            for (const entry of list) {
                if (entry.once) {
                    listeners[event_name] = (listeners[event_name] || []).filter((item) => item !== entry);
                }
                entry.fn.call(node);
            }
        },
    };
    return node;
}

function wrap_jq(items) {
    const raw = Array.isArray(items) ? items.slice() : items ? [items] : [];
    const jq = Object.assign(raw.slice(), {
        length: raw.length,
        filter(fn) {
            return wrap_jq(raw.filter((el, i) => fn.call(el, i, el)));
        },
        first() {
            return wrap_jq(raw.length ? [raw[0]] : []);
        },
        each(fn) {
            raw.forEach((el, i) => fn.call(el, i, el));
            return jq;
        },
        addClass(cls) {
            raw.forEach((el) => el.classList.add(cls));
            return jq;
        },
        removeClass(cls) {
            raw.forEach((el) => el.classList.remove(cls));
            return jq;
        },
        hasClass(cls) {
            return raw.some((el) => el.classList.contains(cls));
        },
        attr(name, val) {
            if (arguments.length === 1) {
                return raw.length ? raw[0].getAttribute(name) : undefined;
            }
            raw.forEach((el) => el.setAttribute(name, val));
            return jq;
        },
        removeAttr(name) {
            raw.forEach((el) => el.removeAttribute(name));
            return jq;
        },
        is(selector) {
            if (!raw.length) return false;
            const el = raw[0];
            if (selector === '[srcset], [loading="lazy"]') {
                return el.getAttribute('srcset') !== null || el.getAttribute('loading') === 'lazy';
            }
            return false;
        },
        off(events) {
            const parts = String(events).split(/\s+/).filter(Boolean);
            for (const el of raw) {
                for (const part of parts) {
                    const [base, ns] = part.split('.');
                    if (!el._listeners[base]) continue;
                    el._listeners[base] = el._listeners[base].filter((entry) => (ns ? entry.ns !== ns : false));
                }
            }
            return jq;
        },
        one(events, fn) {
            const parts = String(events).split(/\s+/).filter(Boolean);
            for (const el of raw) {
                for (const part of parts) {
                    const [base, ns] = part.split('.');
                    el._listeners[base] = el._listeners[base] || [];
                    el._listeners[base].push({ ns, fn, once: true });
                }
            }
            return jq;
        },
        closest() {
            return wrap_jq([]);
        },
    });
    return jq;
}

function load_story_detail_view_prototype() {
    const source = fs.readFileSync(
        path.join(root, 'media/js/newsblur/views/story_detail_view.js'),
        'utf8'
    );
    let captured_proto = null;
    const observers = [];
    const probe_images = [];

    class FakeIntersectionObserver {
        constructor(cb) {
            this.cb = cb;
            this.observed = [];
            this.disconnected = false;
            observers.push(this);
        }
        observe(el) {
            this.observed.push(el);
        }
        disconnect() {
            this.disconnected = true;
        }
        fire(is_intersecting = true) {
            if (this.disconnected) return;
            this.cb([{ isIntersecting: is_intersecting }], this);
        }
    }

    class FakeImage {
        constructor() {
            this.naturalWidth = 0;
            this.naturalHeight = 0;
            this.onload = null;
            this.onerror = null;
            this._src = '';
            probe_images.push(this);
        }
        get src() {
            return this._src;
        }
        set src(val) {
            this._src = String(val);
        }
        resolve(width, height) {
            this.naturalWidth = width;
            this.naturalHeight = height;
            if (this.onload) this.onload();
        }
        fail() {
            if (this.onerror) this.onerror();
        }
    }

    const sandbox = {
        console,
        setTimeout,
        clearTimeout,
        gettext: (s) => s,
        ngettext: (s) => s,
        interpolate: (s) => s,
        $: (val) => wrap_jq(val),
        _: {
            template: () => () => '',
            bind: (fn, ctx) => fn.bind(ctx),
            extend: Object.assign,
            each: (list, fn, ctx) => (Array.isArray(list) ? list.forEach((v, i) => fn.call(ctx, v, i)) : null),
            first: (list) => (Array.isArray(list) ? list[0] : undefined),
        },
        Backbone: {
            View: {
                extend(proto) {
                    captured_proto = proto;
                    return function StoryDetailView() {};
                },
            },
        },
        NEWSBLUR: {
            Views: {},
            Globals: {},
            assets: { preference: () => false },
            motion: { unwatch_parts: () => {} },
        },
        Image: FakeImage,
        IntersectionObserver: FakeIntersectionObserver,
    };
    sandbox.window = sandbox;
    sandbox.document = { body: create_fake_node('body') };

    vm.runInNewContext(source, sandbox, { filename: 'story_detail_view.js' });
    return { proto: captured_proto, observers, probe_images };
}

function make_view(proto, { image_urls = [], secure_image_urls = {}, inline_imgs = [] }) {
    const header = create_fake_node('div', { class: 'NB-feed-story-header NB-has-lead' });
    if (image_urls[0]) {
        header.style.setProperty('--sd-lead', `url("${image_urls[0]}")`);
    }
    const link_inside = create_fake_node('a', { class: 'NB-feed-story-lead NB-feed-story-lead-inside', href: image_urls[0] || '' });
    const link_below = create_fake_node('a', { class: 'NB-feed-story-lead NB-feed-story-lead-below', href: image_urls[0] || '' });
    const lightbox_calls = [];

    const view = Object.create(proto);
    view.model = {
        get: (key) => {
            if (key === 'image_urls') return image_urls;
            if (key === 'secure_image_urls') return secure_image_urls;
            return undefined;
        },
        image_url: (index = 0) => {
            const raw = image_urls[index];
            if (!raw) return undefined;
            return secure_image_urls[raw] || raw;
        },
    };
    view.$ = (selector) => {
        if (selector === '.NB-feed-story-header') return wrap_jq([header]);
        if (selector === '.NB-feed-story-lead') return wrap_jq([link_inside, link_below]);
        if (selector === '.NB-feed-story-content img') return wrap_jq(inline_imgs);
        if (selector === '.NB-feed-story-content img.NB-feed-story-lead-copy') {
            return wrap_jq(inline_imgs.filter((img) => img.classList.contains('NB-feed-story-lead-copy')));
        }
        return wrap_jq([]);
    };
    view.open_lead_image_lightbox = (lead, alt) => {
        lightbox_calls.push({ lead, alt });
    };

    return { view, header, link_inside, link_below, inline_imgs, lightbox_calls };
}

test('rejects tiny inline Reddit thumbnail (<250x120), keeps it visible inline, and falls back to no-image header', () => {
    const { proto } = load_story_detail_view_prototype();
    const tiny = create_fake_node('img', {
        src: 'https://b.thumbs.redditmedia.com/bench-thumb.jpg',
        alt: 'Bench diagram',
        complete: true,
        naturalWidth: 140,
        naturalHeight: 105,
    });
    const { view, header, link_inside, lightbox_calls } = make_view(proto, {
        image_urls: ['https://b.thumbs.redditmedia.com/bench-thumb.jpg'],
        inline_imgs: [tiny],
    });

    view.mark_lead_image();

    assert.equal(header.classList.contains('NB-has-lead'), false);
    assert.equal(header.style.getPropertyValue('--sd-lead'), '');
    assert.equal(tiny.classList.contains('NB-feed-story-lead-copy'), false);
    assert.equal(link_inside.getAttribute('href'), null);

    view.open_lead_image();
    assert.equal(lightbox_calls.length, 0);
});

test('skips small avatar #0, keeps it inline, promotes qualifying #1 into hero and lightbox', () => {
    const { proto } = load_story_detail_view_prototype();
    const avatar = create_fake_node('img', {
        src: 'https://cdn.example/avatar.png',
        alt: 'Author avatar',
        complete: true,
        naturalWidth: 100,
        naturalHeight: 100,
    });
    const hero = create_fake_node('img', {
        src: 'https://cdn.example/photo.jpg',
        alt: 'Finished walnut desk',
        complete: true,
        naturalWidth: 480,
        naturalHeight: 320,
    });
    const { view, header, link_inside, link_below, lightbox_calls } = make_view(proto, {
        image_urls: ['https://cdn.example/avatar.png', 'https://cdn.example/photo.jpg'],
        inline_imgs: [avatar, hero],
    });

    view.mark_lead_image();

    assert.equal(header.classList.contains('NB-has-lead'), true);
    assert.equal(header.style.getPropertyValue('--sd-lead'), 'url("https://cdn.example/photo.jpg")');
    assert.equal(avatar.classList.contains('NB-feed-story-lead-copy'), false);
    assert.equal(hero.classList.contains('NB-feed-story-lead-copy'), true);
    assert.equal(link_inside.getAttribute('href'), 'https://cdn.example/photo.jpg');
    assert.equal(link_below.getAttribute('aria-label'), 'Finished walnut desk');

    view.open_lead_image();
    assert.deepEqual(lightbox_calls, [{
        lead: 'https://cdn.example/photo.jpg',
        alt: 'Finished walnut desk',
    }]);
});

test('enforces exact 250x120 natural pixel threshold at boundary', () => {
    const { proto } = load_story_detail_view_prototype();

    for (const [w, h, expected] of [
        [250, 120, true],
        [249, 120, false],
        [250, 119, false],
        [250, 500, true],
        [1000, 119, false],
    ]) {
        const img = create_fake_node('img', {
            src: `https://cdn.example/${w}x${h}.jpg`,
            complete: true,
            naturalWidth: w,
            naturalHeight: h,
        });
        const { view, header } = make_view(proto, {
            image_urls: [img.src],
            inline_imgs: [img],
        });
        view.mark_lead_image();
        assert.equal(header.classList.contains('NB-has-lead'), expected, `${w}x${h}`);
        assert.equal(img.classList.contains('NB-feed-story-lead-copy'), expected, `${w}x${h} inline mark`);
    }
});

test('handles async inline load rejecting #0 and promoting #1 when #1 finishes loading', () => {
    const { proto } = load_story_detail_view_prototype();
    const first = create_fake_node('img', {
        src: 'https://cdn.example/small.jpg',
        alt: 'Small icon',
        complete: false,
    });
    const second = create_fake_node('img', {
        src: 'https://cdn.example/wide.jpg',
        alt: 'Wide hero',
        complete: false,
    });
    const { view, header, lightbox_calls } = make_view(proto, {
        image_urls: [first.src, second.src],
        inline_imgs: [first, second],
    });

    view.mark_lead_image();
    assert.equal(header.classList.contains('NB-has-lead'), true);
    assert.equal(first.classList.contains('NB-feed-story-lead-copy'), true);

    // #0 finishes loading as 120x120 -> unmarked immediately, header clears while #1 loads
    first.complete = true;
    first.naturalWidth = 120;
    first.naturalHeight = 120;
    first.trigger('load');

    assert.equal(first.classList.contains('NB-feed-story-lead-copy'), false);
    assert.equal(header.classList.contains('NB-has-lead'), false);

    // #1 finishes loading as 640x360 -> promoted into hero and marked
    second.complete = true;
    second.naturalWidth = 640;
    second.naturalHeight = 360;
    second.trigger('load');

    assert.equal(header.classList.contains('NB-has-lead'), true);
    assert.equal(header.style.getPropertyValue('--sd-lead'), 'url("https://cdn.example/wide.jpg")');
    assert.equal(second.classList.contains('NB-feed-story-lead-copy'), true);

    view.open_lead_image();
    assert.deepEqual(lightbox_calls, [{ lead: 'https://cdn.example/wide.jpg', alt: 'Wide hero' }]);
});

test('probes feed-only candidates via IntersectionObserver, skips too-small #0, and promotes #1 immediately', () => {
    const { proto, observers, probe_images } = load_story_detail_view_prototype();
    const { view, header } = make_view(proto, {
        image_urls: ['https://cdn.example/thumb-only.jpg', 'https://cdn.example/hero-only.jpg'],
        inline_imgs: [],
    });

    view.mark_lead_image();
    assert.equal(observers.length, 1);
    assert.equal(probe_images.length, 0);

    // Header enters viewport in a photo hero style -> probes candidate #0
    observers[0].fire(true);
    assert.equal(probe_images.length, 1);
    assert.equal(probe_images[0].src, 'https://cdn.example/thumb-only.jpg');

    // Candidate #0 resolves as 140x140 -> immediately probes candidate #1 without waiting for a second observer
    probe_images[0].resolve(140, 140);
    assert.equal(probe_images.length, 2);
    assert.equal(probe_images[1].src, 'https://cdn.example/hero-only.jpg');
    assert.equal(header.classList.contains('NB-has-lead'), false);

    // Candidate #1 resolves as 800x450 -> promoted
    probe_images[1].resolve(800, 450);
    assert.equal(header.classList.contains('NB-has-lead'), true);
    assert.equal(header.style.getPropertyValue('--sd-lead'), 'url("https://cdn.example/hero-only.jpg")');
});

test('ignores stale probe callbacks after mark_lead_image is re-invoked', () => {
    const { proto, observers, probe_images } = load_story_detail_view_prototype();
    const { view, header } = make_view(proto, {
        image_urls: ['https://cdn.example/first.jpg'],
        inline_imgs: [],
    });

    view.mark_lead_image();
    observers[0].fire(true);
    const stale_probe = probe_images[0];

    // Re-render switches story to no images
    view.model.get = (k) => (k === 'image_urls' ? [] : undefined);
    view.model.image_url = () => undefined;
    view.mark_lead_image();
    assert.equal(header.classList.contains('NB-has-lead'), false);

    // Stale probe finishes late with qualifying size -> must not re-enable NB-has-lead
    stale_probe.resolve(1200, 800);
    assert.equal(header.classList.contains('NB-has-lead'), false);
    assert.equal(header.style.getPropertyValue('--sd-lead'), '');
});
