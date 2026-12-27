function loadImages() {
    var imgs = document.images;
    var inline_contexts = new WeakMap();
    for (var i = 0, len = imgs.length; i < len; i++) {
        setImage(imgs[i], inline_contexts);
    }
}

function hasClass(img, className) {
    return !!img.classList && img.classList.contains(className);
}

function hasProtectedImageClass(img) {
    return hasClass(img, 'NB-briefing-inline-favicon') ||
        hasClass(img, 'NB-briefing-section-icon') ||
        hasClass(img, 'NB-classifier-icon-like') ||
        hasClass(img, 'NB-classifier-icon-dislike') ||
        hasClass(img, 'NB-classifier-icon-dislike-inner');
}

// storyDetailView.js sends only article images to the origin-scoped native viewer bridge.
var NB_story_image_sequence = 0;
function NB_story_image_rect(token, generation) {
    var load = document.querySelector('meta[name="newsblur-image-generation"]');
    if (!load || load.content !== String(generation) || !/^\d+$/.test(token)) return null;
    var image = document.querySelector('img[data-nb-viewer-token="' + token + '"]');
    if (!image) return null;
    var rect = image.getBoundingClientRect();
    return {x: rect.left, y: rect.top, width: rect.width, height: rect.height,
        viewportWidth: document.documentElement.clientWidth};
}

// A long-press (show_actions) opens the same viewer with the image's title text and its Copy,
// Save, and Share actions showing, like the iOS app; a linked photo also offers its link.
function NB_open_story_image(image, show_actions) {
    var load = document.querySelector('meta[name="newsblur-image-generation"]');
    if (!window.NewsBlurImages || !load || !image || image.tagName !== 'IMG' ||
        !image.closest('.NB-story') || hasProtectedImageClass(image) ||
        image.closest('.NB-twitter-rss-author,.NB-twitter-rss-retweet') ||
        !image.complete || image.naturalWidth <= 1 || image.naturalHeight <= 1) return false;
    var src = image.currentSrc || image.src;
    if (!/^(https?:|data:image\/)/i.test(src)) return false;
    var cached = /^https:\/\/appassets\.androidplatform\.net\/images\//i.test(src);
    var original_src = image.getAttribute('data-nb-original-src');
    var browser_src = cached ? original_src : src;
    var thumbnail_src = null;
    var link = image.closest('a[href]');
    if (link && link.href !== src) {
        var public_link = /^https?:$/i.test(link.protocol) && link.hostname !== 'appassets.androidplatform.net';
        var links_to_photo = public_link && (link.href === image.src || link.href === original_src ||
            /\.(?:jpe?g|png|gif|webp|avif|bmp|ico)$/i.test(link.pathname));
        if (links_to_photo) {
            if (link.href !== browser_src) {
                thumbnail_src = src;
                src = link.href;
            }
            browser_src = link.href;
        } else if (!show_actions) {
            return false;
        }
    }
    var token = image.getAttribute('data-nb-viewer-token');
    if (!token) {
        token = String(++NB_story_image_sequence);
        image.setAttribute('data-nb-viewer-token', token);
    }
    window.NewsBlurImages.postMessage(JSON.stringify({
        generation: load.content, token: token, src: src, title: image.alt || image.title || 'Story image',
        browserSrc: browser_src, thumbnailSrc: thumbnail_src,
        hoverText: image.title || '', showActions: show_actions === true,
        link: show_actions === true && link && /^https?:/i.test(link.href) ? link.href : null,
        naturalWidth: image.naturalWidth, naturalHeight: image.naturalHeight,
        rect: NB_story_image_rect(token, load.content)
    }));
    return true;
}

// storyDetailView.js hit-tests native tap candidates; ReaderTapGestures.kt confirms before revealing controls.
function NB_is_blank_story_tap_at(x, y, native_width) {
    if (!(native_width > 0)) return false;
    var viewport = window.visualViewport;
    var scale = (viewport ? viewport.width : document.documentElement.clientWidth) / native_width;
    var target = document.elementFromPoint(x * scale + (viewport ? viewport.offsetLeft : 0),
        y * scale + (viewport ? viewport.offsetTop : 0));
    var selection = window.getSelection && window.getSelection();
    if (!target || !target.closest || !target.closest('.NB-story') ||
        target.closest('a,button,input,textarea,select,label,summary,img,video,audio,iframe,' +
            '[contenteditable],[role="button"],[role="link"],.NB-media-card,' +
            '.NB-starred-story-selection-highlight,.NB-highlight') ||
        (selection && !selection.isCollapsed)) return false;
    return true;
}

document.addEventListener('click', function(event) {
    if (NB_open_story_image(event.target, false)) {
        event.preventDefault();
        event.stopImmediatePropagation();
    }
}, true);

// Android WebView turns a long-press into a contextmenu event. Taking it here keeps the native
// long-press menu (ReadingItemFragment.onCreateContextMenu) for everything that isn't a story photo.
document.addEventListener('contextmenu', function(event) {
    if (NB_open_story_image(event.target, true)) {
        event.preventDefault();
        event.stopImmediatePropagation();
    }
}, true);

function setImageClass(img, className) {
    if (img.classList) {
        img.classList.remove('NB-large-image');
        img.classList.remove('NB-small-image');
        img.classList.add(className);
        return;
    }

    var classAttr = img.getAttribute('class') || '';
    var classNames = classAttr.split(/\s+/);
    var filtered = [];
    for (var i = 0, len = classNames.length; i < len; i++) {
        if (classNames[i] && classNames[i] !== 'NB-large-image' && classNames[i] !== 'NB-small-image') {
            filtered.push(classNames[i]);
        }
    }
    filtered.push(className);
    img.setAttribute('class', filtered.join(' '));
}

function setImage(img, inline_contexts) {
    if (hasProtectedImageClass(img)) {
        return;
    }

    var pane_width = document.documentElement.clientWidth;
    var body_style = window.getComputedStyle(document.body);
    // storyDetailView.js permits only the body gutters' enlargement, never a narrower nested wrapper's.
    var content_width = pane_width - (parseFloat(body_style.paddingLeft) || 0) - (parseFloat(body_style.paddingRight) || 0);
    img.style.removeProperty('--NB-image-offset');
    if (img.complete && pane_width > 0 && img.naturalWidth >= content_width &&
        img.naturalHeight >= 50 && !NB_is_deliberately_small_image(img) &&
        NB_is_standalone_image(img, inline_contexts || new WeakMap())) {
        setImageClass(img, 'NB-large-image');
        // storyDetailView.js measures the image's actual inset, including nested wrapper padding, from
        // the story's start edge, which is the right edge when the story reads right to left.
        var rect = img.getBoundingClientRect();
        var inset = window.getComputedStyle(img).direction === 'rtl' ? pane_width - rect.right : rect.left;
        img.style.setProperty('--NB-image-offset', -inset + 'px');
    } else {
        setImageClass(img, 'NB-small-image');
    }
}

function NB_is_deliberately_small_image(img) {
    var story = img.closest('.NB-story');
    if (!story) {
        return true;
    }
    var fixed_width = /^\d+(\.\d+)?(px)?$/i;
    var declared_width = img.style.width || img.getAttribute('width') || '';
    return fixed_width.test(declared_width) && parseFloat(declared_width) < story.clientWidth;
}

function NB_is_standalone_image(img, inline_contexts) {
    if (window.getComputedStyle(img).cssFloat !== 'none') {
        return false;
    }
    var branch = img;
    var parent = img.parentElement;
    while (parent) {
        if (/^(UL|OL|LI|DL|DT|DD|TABLE|THEAD|TBODY|TFOOT|TR|TD|TH|BLOCKQUOTE|PRE)$/.test(parent.tagName)) {
            return false;
        }
        var parent_context = inline_contexts.get(parent);
        if (!parent_context) {
            var parent_style = window.getComputedStyle(parent);
            parent_context = {
                blocked: parent_style.overflowX !== 'visible' || parent_style.cssFloat !== 'none',
                inline_content: []
            };
            if (!parent_context.blocked) {
                for (var sibling = parent.firstChild; sibling; sibling = sibling.nextSibling) {
                    if (sibling.nodeType === 3 && sibling.textContent.trim()) {
                        parent_context.inline_content.push(sibling);
                    } else if (sibling.nodeType === 1 &&
                        !/^(IMG|PICTURE|SOURCE|BR|FIGCAPTION)$/.test(sibling.tagName) &&
                        window.getComputedStyle(sibling).display.indexOf('inline') === 0 && sibling.textContent.trim()) {
                        parent_context.inline_content.push(sibling);
                    }
                }
            }
            inline_contexts.set(parent, parent_context);
        }
        if (parent_context.blocked) {
            return false;
        }
        var inline_content = parent_context.inline_content;
        if (inline_content.length > 1 || (inline_content.length === 1 && inline_content[0] !== branch)) {
            return false;
        }
        if (hasClass(parent, 'NB-story')) {
            return true;
        }
        branch = parent;
        parent = parent.parentElement;
    }
    return false;
}

// storyDetailView.js marks the story's own copy of its lead image (the address StoryUtil.kt writes on the
// body), so reading.css can leave it out while a header layout draws that image above the story. An image
// swapped for its offline copy keeps its address in data-nb-original-src. When addresses differ only by a
// recognized resize or image-proxy transformation (/t/abc=/400x0/photo.jpg?lossy, WordPress -800x600.jpg,
// width/quality query params, or known proxy paths), they are matched; otherwise the inline image stays visible.
var NB_IMAGE_RESIZE_PARAMS = {
    auto: true,
    crop: true,
    dpr: true,
    fit: true,
    fm: true,
    format: true,
    h: true,
    height: true,
    lossless: true,
    lossy: true,
    q: true,
    quality: true,
    resize: true,
    scale: true,
    ssl: true,
    strip: true,
    upscale: true,
    w: true,
    width: true,
    zoom: true
};

function NB_try_parse_http_url(raw_url, base_url) {
    if (!raw_url) return null;
    try {
        var parsed = base_url ? new URL(raw_url, base_url) : new URL(raw_url);
        if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
        return parsed;
    } catch (e) {
        return null;
    }
}

function NB_unwrap_image_proxy(parsed) {
    var host = parsed.hostname.toLowerCase();
    var path = parsed.pathname;

    // WordPress Jetpack Photon: i0.wp.com/example.com/path/photo.jpg?w=800&ssl=1
    if (/^i[0-3]\.wp\.com$/.test(host) && path.length > 1) {
        var photon_target = NB_try_parse_http_url('https://' + path.slice(1) + parsed.search);
        if (photon_target && photon_target.hostname.indexOf('.') !== -1) return photon_target;
    }

    // Next.js image optimizer: /_next/image?url=...&w=640&q=75
    if (path === '/_next/image') {
        var next_url = parsed.searchParams.get('url');
        if (next_url) {
            var next_target = NB_try_parse_http_url(next_url, parsed.origin);
            if (next_target) return next_target;
        }
    }

    // Cloudflare Image Resizing: /cdn-cgi/image/<options>/<inner>
    var cf_match = path.match(/^\/cdn-cgi\/image\/[^/]+\/(.+)$/);
    if (cf_match) {
        var cf_inner = cf_match[1];
        var cf_target = /^https?:\/\//i.test(cf_inner)
            ? NB_try_parse_http_url(cf_inner + parsed.search)
            : NB_try_parse_http_url('/' + cf_inner.replace(/^\/+/, '') + parsed.search, parsed.origin);
        if (cf_target) return cf_target;
    }

    // Substack or Cloudinary fetch proxy: /image/fetch/<transforms>/https%3A%2F%2F...
    var fetch_match = path.match(/^\/(?:[^/]+\/)?image\/fetch\/[^/]+\/(https?(?::\/\/|%3A%2F%2F).+)$/i);
    if (fetch_match) {
        var fetched = fetch_match[1];
        var fetch_encoded = /^https?%3A%2F%2F/i.test(fetched);
        try {
            if (fetch_encoded) fetched = decodeURIComponent(fetched);
        } catch (e) {
            return null;
        }
        var fetch_target = NB_try_parse_http_url(fetch_encoded ? fetched : fetched + parsed.search);
        if (fetch_target) return fetch_target;
    }

    // Thumbor resize prefix: /t/<sig>=/400x0/photo.jpg or /unsafe/fit-in/800x600/filters:.../https://...
    var thumbor_match = path.match(/^\/(?:t|unsafe|thumbor)\/(?:[^/]+=+\/)?(?:fit-in\/)?(?:\d+x\d+:\d+x\d+\/)?(?:\d+x\d+)(?:\/(?:smart|filters:[^/]+))*\/(.+)$/);
    if (thumbor_match) {
        var thumbor_inner = thumbor_match[1];
        var thumbor_encoded = /^https?%3A%2F%2F/i.test(thumbor_inner);
        try {
            if (thumbor_encoded) thumbor_inner = decodeURIComponent(thumbor_inner);
        } catch (e) {
            return null;
        }
        var thumbor_target = /^https?:\/\//i.test(thumbor_inner)
            ? NB_try_parse_http_url(thumbor_encoded ? thumbor_inner : thumbor_inner + parsed.search)
            : NB_try_parse_http_url('/' + thumbor_inner.replace(/^\/+/, '') + parsed.search, parsed.origin);
        if (thumbor_target) return thumbor_target;
    }

    return null;
}

function NB_canonical_image_url(raw_url) {
    var base = typeof document !== 'undefined' && document.baseURI ? document.baseURI : undefined;
    var parsed = NB_try_parse_http_url(raw_url, base);
    if (!parsed) return null;

    for (var depth = 0; depth < 2; depth++) {
        var unwrapped = NB_unwrap_image_proxy(parsed);
        if (!unwrapped) break;
        parsed = unwrapped;
    }

    var path = parsed.pathname;
    // Cloudinary upload transforms: /<cloud>/image/upload/w_400,c_fill/v123/path.jpg
    path = path.replace(/^(\/[^/]+\/image\/upload\/)(?:(?:[a-z]{1,3}_[^/,]+(?:,[a-z]{1,3}_[^/,]+)*)\/)+/i, '$1');
    // WordPress dimension/scaled suffix: photo-800x600.jpg or photo-scaled.jpg -> photo.jpg
    path = path.replace(/-(?:\d+x\d+|scaled)(?=\.(?:jpe?g|png|gif|webp|avif)$)/i, '');

    var kept = [];
    parsed.searchParams.forEach(function(value, key) {
        if (!NB_IMAGE_RESIZE_PARAMS[key.toLowerCase()]) {
            kept.push(encodeURIComponent(key) + '=' + encodeURIComponent(value));
        }
    });
    kept.sort();

    return parsed.host.toLowerCase() + path + (kept.length ? '?' + kept.join('&') : '');
}

function NB_mark_lead_image() {
    var imgs = document.querySelectorAll('.NB-story img');
    for (var j = 0, total = imgs.length; j < total; j++) {
        imgs[j].classList.remove('NB-feed-story-lead-copy');
    }
    var lead = document.body && document.body.getAttribute('data-nb-lead');
    if (!lead) return;
    var lead_canonical = NB_canonical_image_url(lead);
    var resized_match = null;
    for (var i = 0, len = imgs.length; i < len; i++) {
        var img = imgs[i];
        var src = img.getAttribute('data-nb-original-src') || img.getAttribute('src');
        if (src === lead || img.src === lead) {
            img.classList.add('NB-feed-story-lead-copy');
            return;
        }
        if (!resized_match && lead_canonical && src && NB_canonical_image_url(src) === lead_canonical) {
            resized_match = img;
        }
    }
    if (resized_match) resized_match.classList.add('NB-feed-story-lead-copy');
}

// storyDetailView.js exposes the hidden inline lead copy's alt text, title, and enclosing link so
// ReadingItemFragment.kt gives header lead taps and long-presses the same actions as inline photos.
function NB_lead_image_metadata() {
    var image = document.querySelector('.NB-story img.NB-feed-story-lead-copy');
    if (!image) return null;
    var src = image.currentSrc || image.src || image.getAttribute('src') || '';
    var original_src = image.getAttribute('data-nb-original-src') || null;
    var cached = /^https:\/\/appassets\.androidplatform\.net\/images\//i.test(src);
    var browser_src = cached ? original_src : (src || original_src);
    var link = image.closest('a[href]');
    var link_url = null;
    var links_to_photo = false;
    if (link && link.href && link.href !== src && /^https?:$/i.test(link.protocol) &&
        link.hostname !== 'appassets.androidplatform.net') {
        link_url = link.href;
        links_to_photo = link.href === image.src || link.href === original_src ||
            /\.(?:jpe?g|png|gif|webp|avif|bmp|ico)$/i.test(link.pathname);
    }
    return {
        src: /^(https?:|data:image\/)/i.test(src) ? src : null,
        browserSrc: browser_src,
        alt: image.alt || '',
        title: image.title || '',
        link: link_url,
        linksToPhoto: links_to_photo,
        naturalWidth: image.naturalWidth || 0,
        naturalHeight: image.naturalHeight || 0
    };
}

// storyDetailView.js also handles cached images and images arriving after WebView.onPageFinished.
if (!window.NB_image_listeners_installed) {
    window.NB_image_listeners_installed = true;
    NB_mark_lead_image();
    document.addEventListener('load', function(event) {
        if (event.target.tagName === 'IMG') {
            setImage(event.target);
        }
    }, true);
    document.addEventListener('error', function(event) {
        if (event.target.tagName === 'IMG') {
            setImage(event.target);
        }
    }, true);
    var NB_image_resize_pending = false;
    var NB_image_pane_width = document.documentElement.clientWidth;
    window.addEventListener('resize', function() {
        var pane_width = document.documentElement.clientWidth;
        if (pane_width === NB_image_pane_width) {
            return;
        }
        NB_image_pane_width = pane_width;
        if (NB_image_resize_pending) {
            return;
        }
        NB_image_resize_pending = true;
        window.setTimeout(function() {
            NB_image_resize_pending = false;
            loadImages();
        }, 0);
    });
    loadImages();
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', loadImages, { once: true });
    }
}

function NB_reader_document_height() {
    var document_element = document.documentElement;
    var body = document.body;
    return Math.max(
        document_element ? document_element.scrollHeight : 0,
        body ? body.scrollHeight : 0,
        1
    );
}

function NB_reader_range_rect(range) {
    if (!range) {
        return null;
    }

    var rects = range.getClientRects();
    if (rects && rects.length > 0) {
        return rects[0];
    }
    return range.getBoundingClientRect();
}

function NB_reader_fallback_element(document_y) {
    var story = document.querySelector('.NB-story') || document.body;
    if (!story) {
        return null;
    }

    var candidates = story.querySelectorAll(
        'p,li,h1,h2,h3,h4,h5,h6,blockquote,pre,figcaption,figure,table,td,th,img'
    );
    var last_visible = null;
    for (var i = 0; i < candidates.length; i++) {
        var rect = candidates[i].getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) {
            continue;
        }
        last_visible = candidates[i];
        if (rect.bottom > document_y) {
            return candidates[i];
        }
    }
    return last_visible;
}

function NB_capture_reader_anchor(document_y_fraction) {
    var document_height = NB_reader_document_height();
    var document_y = Math.max(0, Math.min(document_height - 1, document_height * document_y_fraction));
    var document_width = document.documentElement ? document.documentElement.clientWidth : 0;
    var range = null;
    var x_positions = [document_width * 0.5, document_width * 0.25, document_width * 0.75];

    if (document.caretRangeFromPoint) {
        for (var i = 0; i < x_positions.length && !range; i++) {
            range = document.caretRangeFromPoint(x_positions[i], document_y);
        }
    } else if (document.caretPositionFromPoint) {
        for (var j = 0; j < x_positions.length && !range; j++) {
            var position = document.caretPositionFromPoint(x_positions[j], document_y);
            if (position) {
                range = document.createRange();
                range.setStart(position.offsetNode, position.offset);
                range.collapse(true);
            }
        }
    }

    var range_rect = NB_reader_range_rect(range);
    if (range && range_rect) {
        window.NB_reader_anchor = {
            range: range.cloneRange(),
            element: null,
            offset_y: document_y - range_rect.top,
            offset_fraction: 0,
            document_width: document_width,
            document_height: document_height
        };
        return true;
    }

    var element = NB_reader_fallback_element(document_y);
    if (!element) {
        window.NB_reader_anchor = null;
        return false;
    }

    var element_rect = element.getBoundingClientRect();
    window.NB_reader_anchor = {
        range: null,
        element: element,
        offset_y: 0,
        offset_fraction: Math.max(0, Math.min(1, (document_y - element_rect.top) / element_rect.height)),
        document_width: document_width,
        document_height: document_height
    };
    return true;
}

function NB_resolve_reader_anchor() {
    var anchor = window.NB_reader_anchor;
    if (!anchor) {
        return null;
    }

    var rect = anchor.range ? NB_reader_range_rect(anchor.range) : anchor.element.getBoundingClientRect();
    if (!rect) {
        return null;
    }

    var document_height = NB_reader_document_height();
    var document_width = document.documentElement ? document.documentElement.clientWidth : 0;
    var document_y = anchor.range
        ? rect.top + anchor.offset_y
        : rect.top + (rect.height * anchor.offset_fraction);
    var layout_changed =
        Math.abs(document_width - anchor.document_width) > 0.5 ||
        Math.abs(document_height - anchor.document_height) > 0.5;

    return [
        Math.max(0, Math.min(1, document_y / document_height)),
        layout_changed
    ];
}
