// StoryDetailObjCViewController.m must receive readiness even if optional media or touch setup fails.
function notifyStoryDOMReady() {
    if (!window.sampleText) {
        notifyLoaded();
    }
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', notifyStoryDOMReady, { once: true });
} else {
    setTimeout(notifyStoryDOMReady, 0);
}

var loadImages = function() {
    
    $('.NB-story img, .NB-story video').each(function () {
        if (this.classList && this.classList.contains('NB-score-icon')) return;
        if ($(this).closest('.NB-twitter-rss-author,.NB-twitter-rss-retweet').length) return;
        setImage(this);
    });

    $('.NB-story img, .NB-story video').bind('load', function () {
        if (this.classList && this.classList.contains('NB-score-icon')) return;
        if ($(this).closest('.NB-twitter-rss-author,.NB-twitter-rss-retweet').length) return;
        setImage(this);
    });

};

var fitVideos = function() {
       $(".NB-story").fitVids({
            customSelector: "iframe[src*='youtu.be'],iframe[src*='flickr.com'],iframe[src*='vimeo.com']"
       });
};

var linkAt = function(x, y, attribute) {
    var el = document.elementFromPoint(x, y);
    return el && el[attribute];
};

// StoryDetailObjCViewController.m supplies native coordinates, including the WebView's content inset.
function newsblur_is_blank_story_tap_at(x, y, offset_x, offset_y, view_width) {
    if (view_width <= 0) return false;
    var selection = window.getSelection();
    if (selection && !selection.isCollapsed) return false;
    var scale = window.innerWidth / view_width;
    var target = document.elementFromPoint((x + offset_x) * scale - window.scrollX,
                                           (y + offset_y) * scale - window.scrollY);
    var interactive = 'a,button,input,textarea,select,label,summary,img,video,audio,iframe,' +
                      '[contenteditable],[role="button"],[role="link"],.NB-media-card,' +
                      '.NB-story-tag,.NB-feed-story-tag,.NB-story-ai-classifier,.NB-button,.NB-duo-page-feed-bar';
    if (document.body && document.body.classList.contains('NB-duo-paged')) {
        return !(target && target.closest(interactive));
    }
    return !!(target && target.closest('.NB-story') && !target.closest(interactive));
}

// StoryImageViewerController.swift converts document coordinates through the native scroll offset.
var newsblur_image_sequence = 0;
function newsblurImageRect(token, load_id) {
    var load = document.querySelector('meta[name="newsblur-story-load"]');
    if (!load || load.content !== load_id) return null;
    var image = document.querySelector('img[data-newsblur-image-token="' + token + '"]');
    if (!image) return null;
    // An image opened from the header's lead is hidden in the text, so it grows from where the header drew it.
    var rect = (image.newsblur_lead_area || image).getBoundingClientRect();
    return {x: rect.left + window.scrollX, y: rect.top + window.scrollY, width: rect.width, height: rect.height,
            viewportWidth: window.innerWidth};
}

function newsblurIsStoryImage(image) {
    if (!image || (image.classList && image.classList.contains('NB-score-icon'))) return false;
    return image.tagName === 'IMG' && image.closest('.NB-story') &&
        image.complete && image.naturalWidth > 1 && image.naturalHeight > 1;
}

// storyDetailView.js: Cover, Front Page, Card, Split Hero, Overlap and Longform draw the header's lead image (storyDetailView.css).
function newsblurLayoutShowsLeadImage() {
    var body = document.body;
    if (!body || !body.classList) return false;
    return body.classList.contains('NB-sd-header-front') ||
        body.classList.contains('NB-sd-header-cover') ||
        body.classList.contains('NB-sd-header-card') ||
        body.classList.contains('NB-sd-header-splithero') ||
        body.classList.contains('NB-sd-header-overlap') ||
        body.classList.contains('NB-sd-header-longform');
}

function newsblurVisibleLeadControl(header) {
    if (!header || !header.classList.contains('NB-has-lead') || !newsblurLayoutShowsLeadImage()) return null;
    var body = document.body;
    var selector = (body.classList.contains('NB-sd-header-front') ||
        body.classList.contains('NB-sd-header-splithero') ||
        body.classList.contains('NB-sd-header-overlap') ||
        body.classList.contains('NB-sd-header-longform'))
        ? '.NB-feed-story-lead-below'
        : '.NB-feed-story-lead-inside';
    return header.querySelector(selector);
}

// storyDetailView.js: detect an enclosing link whose only content is the hidden inline lead image so
// activating the header control can still follow the link when the image viewer cannot open it.
function newsblurImageOnlyLink(image) {
    if (!image || !image.closest) return null;
    var link = image.closest('a[href]');
    if (!link) return null;
    if ((link.textContent || '').replace(/\s+/g, '').length > 0) return null;
    var other = link.querySelectorAll('img:not([data-nb-lead-copy]),video,audio,iframe,svg,canvas');
    return other.length === 0 ? link : null;
}

// storyDetailView.js: a Header layout that draws the story's lead image (Cover, Front Page, Card, Split Hero,
// Overlap, Longform in storyDetailView.css) hides the story's own copy of it, so a tap on the header's image
// opens that copy. In Cover the image is the header's whole ground; a tap on a link or tag there is still that
// link's or tag's.
function newsblurLeadImageAt(target) {
    if (!target || !target.closest || !newsblurLayoutShowsLeadImage()) return null;
    var header = target.closest('.NB-header.NB-has-lead[data-lead]');
    if (!header) return null;
    var area = target.closest('.NB-feed-story-lead');
    if (!area) {
        if (!document.body.classList.contains('NB-sd-header-cover')) return null;
        if (target.closest('a,button,[role="button"],[role="link"],.NB-story-tag,.NB-feed-story-tag,.NB-story-url,.NB-story-ai-classifier')) return null;
        area = header.querySelector('.NB-header-inner') || header;
    }
    var copy = document.querySelector('.NB-story img[data-nb-lead-copy]');
    return copy ? {image: copy, area: area} : null;
}

function newsblurActivateLeadImage(image, area, accessibility_activation, show_actions) {
    if (!image) return false;
    if (newsblurOpenImage(image, accessibility_activation, show_actions, area)) return true;
    if (show_actions) return false;
    var link = newsblurImageOnlyLink(image);
    if (link) {
        link.click();
        return true;
    }
    return false;
}

function newsblurOpenImage(image, accessibility_activation, show_actions, lead_area) {
    var bridge = window.webkit && window.webkit.messageHandlers.newsblurStoryImage;
    var load = document.querySelector('meta[name="newsblur-story-load"]');
    if (!bridge || !load || !newsblurIsStoryImage(image)) return false;
    image.newsblur_lead_area = lead_area || null;
    var token = image.getAttribute('data-newsblur-image-token');
    if (!token) {
        token = String(++newsblur_image_sequence);
        image.setAttribute('data-newsblur-image-token', token);
    }
    var link = image.closest('a[href]');
    bridge.postMessage({loadID: load.content, token: token,
        accessibilityActivation: accessibility_activation === true,
        showActions: show_actions === true,
        src: image.currentSrc || image.src,
        originalURL: image.getAttribute('data-newsblur-original-src') || image.currentSrc || image.src,
        link: link ? link.href : '', title: image.alt || image.title || 'Story image',
        hoverText: image.title || '',
        naturalWidth: image.naturalWidth, naturalHeight: image.naturalHeight,
        rect: newsblurImageRect(token, load.content)});
    return true;
}

function newsblurOpenImageAt(x, y, offset_x, offset_y, view_width, show_actions) {
    var scale = window.innerWidth / view_width;
    var target = document.elementFromPoint((x + offset_x) * scale - window.scrollX,
                                           (y + offset_y) * scale - window.scrollY);
    var lead = newsblurLeadImageAt(target);
    if (lead) return newsblurActivateLeadImage(lead.image, lead.area, false, show_actions);
    return newsblurOpenImage(target, false, show_actions);
}

// storyDetailView.js detects taps on user-highlighted passages for StoryDetailViewController.swift.
function newsblurHighlightAt(x, y, offset_x, offset_y, view_width) {
    if (!view_width) return null;
    var scale = window.innerWidth / view_width;
    var el = document.elementFromPoint(
        (x + offset_x) * scale - window.scrollX,
        (y + offset_y) * scale - window.scrollY
    );
    if (!el || !el.closest) return null;
    if (el.closest('a[href]')) return null;
    var mark = el.closest('mark.NB-starred-story-selection-highlight');
    if (!mark) return null;
    var indexAttr = mark.getAttribute('data-highlight-index');
    var index = indexAttr !== null ? parseInt(indexAttr, 10) : -1;
    var rect = mark.getBoundingClientRect();
    return {
        index: isNaN(index) ? -1 : index,
        text: mark.textContent || '',
        x: (rect.left + window.scrollX) / scale - offset_x,
        y: (rect.top + window.scrollY) / scale - offset_y,
        width: rect.width / scale,
        height: rect.height / scale
    };
}

// storyDetailView.js collapses Duo paged-mode image, highlight, and blank-tap hit-testing into a
// single WKWebView IPC round-trip so edge taps turn pages with minimal latency.
function newsblurClassifyDuoTapAt(x, y, offset_x, offset_y, view_width, check_highlight) {
    if (view_width <= 0) return { type: 'none' };
    var scale = window.innerWidth / view_width;
    var clientX = (x + offset_x) * scale - window.scrollX;
    var clientY = (y + offset_y) * scale - window.scrollY;
    var target = document.elementFromPoint(clientX, clientY);

    var lead = newsblurLeadImageAt(target);
    if (lead && newsblurActivateLeadImage(lead.image, lead.area, false, false)) {
        return { type: 'image' };
    }
    if (newsblurOpenImage(target, false, false)) {
        return { type: 'image' };
    }

    if (check_highlight && target && target.closest && !target.closest('a[href]')) {
        var mark = target.closest('mark.NB-starred-story-selection-highlight');
        if (mark) {
            var indexAttr = mark.getAttribute('data-highlight-index');
            var index = indexAttr !== null ? parseInt(indexAttr, 10) : -1;
            var rect = mark.getBoundingClientRect();
            return {
                type: 'highlight',
                highlight: {
                    index: isNaN(index) ? -1 : index,
                    text: mark.textContent || '',
                    x: (rect.left + window.scrollX) / scale - offset_x,
                    y: (rect.top + window.scrollY) / scale - offset_y,
                    width: rect.width / scale,
                    height: rect.height / scale
                }
            };
        }
    }

    var selection = window.getSelection();
    if (selection && !selection.isCollapsed) return { type: 'selection' };
    var interactive = 'a,button,input,textarea,select,label,summary,img,video,audio,iframe,' +
                      '[contenteditable],[role="button"],[role="link"],.NB-media-card,' +
                      '.NB-story-tag,.NB-feed-story-tag,.NB-story-ai-classifier,.NB-button,.NB-duo-page-feed-bar';
    if (!(target && target.closest && target.closest(interactive))) {
        return { type: 'blank' };
    }
    return { type: 'interactive' };
}

document.addEventListener('click', function(event) {
    if (newsblurIsStoryImage(event.target)) {
        event.preventDefault();
        event.stopImmediatePropagation();
        // StoryDetailObjCViewController.m owns pointer taps after scroll and double-tap recognition.
        if (event.detail === 0) newsblurOpenImage(event.target, true);
        return;
    }
    // storyDetailView.js: VoiceOver activates the visible header lead control via a synthetic click (detail === 0).
    var leadControl = event.target && event.target.closest ? event.target.closest('.NB-feed-story-lead[role="button"]') : null;
    if (leadControl) {
        var lead = newsblurLeadImageAt(leadControl);
        if (!lead) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        if (event.detail === 0) newsblurActivateLeadImage(lead.image, lead.area, true, false);
    }
}, true);

document.addEventListener('keydown', function(event) {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    var leadControl = event.target && event.target.closest ? event.target.closest('.NB-feed-story-lead[role="button"]') : null;
    if (!leadControl) return;
    var lead = newsblurLeadImageAt(leadControl);
    if (!lead) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    newsblurActivateLeadImage(lead.image, lead.area, true, false);
}, true);

$('a.NB-show-profile').live('click', function () {
    var offset = $('img', this).offset();
    console.log(offset);
    var url = $(this).attr('href') + "/" + offset.left + "/" + (offset.top - window.pageYOffset) + "/" + offset.width + "/" + offset.height;
    window.location = url;
    return false;
});

$('.NB-train-button a').live('click', function () {
    var offset = $(this).offset();
    console.log(offset);
    var url = $(this).attr('href') + "/" + offset.left + "/" + (offset.top - window.pageYOffset) + "/" + offset.width + "/" + offset.height;
    window.location = url;
    return false;
});

// storyDetailView.js sends a tapped AI classifier header pill's position so StoryDetailObjCViewController.m anchors the trainer to it.
$('a.NB-story-ai-classifier').live('click', function () {
    var offset = $(this).offset();
    var url = $(this).attr('href') + "/" + offset.left + "/" + (offset.top - window.pageYOffset) + "/" + offset.width + "/" + offset.height;
    window.location = url;
    return false;
});

$('.NB-user-tag').live('click', function () {
    var offset = $(this).offset();
    console.log(['Offset', offset]);
    var url = $(this).attr('href') + "/" + offset.left + "/" + (offset.top - window.pageYOffset) + "/" + offset.width + "/" + offset.height;
    window.location = url;
    return false;
});

$('.NB-save-button').live('click', function () {
    var offset = $('a', this).offset();
    console.log(['Offset', offset]);
    var url = $('a', this).attr('href') + "/" + offset.left + "/" + (offset.top - window.pageYOffset) + "/" + offset.width + "/" + offset.height;
    window.location = url;
    return false;
});

$('.NB-share-share-button').live('click', function () {
    var offset = $('a', this).offset();
    var url = $('a', this).attr('href') + "/" + offset.left + "/" + (offset.top - window.pageYOffset) + "/" + offset.width + "/" + offset.height;
    window.location = url;
    return false;
});

$('.NB-ask-ai-button').live('click', function () {
    var offset = $('a', this).offset();
    var url = $('a', this).attr('href') + "/" + offset.left + "/" + (offset.top - window.pageYOffset) + "/" + offset.width + "/" + offset.height;
    window.location = url;
    return false;
});

// storyDetailView.js sends the tapped Email or sharing button's frame so StoryDetailObjCViewController.m can point a
// sheet or popover at it (StoryActions.swift).
$('.NB-email-button, .NB-service-button').live('click', function () {
    var offset = $('a', this).offset();
    var url = $('a', this).attr('href') + "/" + offset.left + "/" + (offset.top - window.pageYOffset) + "/" + offset.width + "/" + offset.height;
    window.location = url;
    return false;
});

// storyDetailView.js: the Listen button holds Listen itself and, while another story plays, the + for Up Next.
$('.NB-listen-button').live('click', function (e) {
    var link = $(e.target).closest('a');
    if (!link.length) link = $('a', this).first();
    window.location = link.attr('href');
    return false;
});

$('.NB-button').live('touchstart', function () {
    $(this).addClass('active');
});

$('.NB-button').live('touchend', function (e) {
    $(this).removeClass('active');
});

// storyDetailView.js: a Header layout can draw the story's first image as its lead (StoryHeaderLayout.swift
// puts the address it draws on the header as data-lead and the one the story names as data-lead-source). The
// story's own copy of that image is marked, so
// storyDetailView.css can leave it out of the text instead of showing it twice, and when the copy was swapped
// for a downloaded one the header draws that same downloaded image. The mark is an attribute because setImage
// rewrites an image's class.
// storyDetailView.js: expose the visible header lead area as an accessible control carrying the original
// image's alt/title text (or localized fallback from StoryHeaderLayout.swift) and enclosing link reference.
var NEWSBLUR_MIN_LEAD_WIDTH = 250;
var NEWSBLUR_MIN_LEAD_HEIGHT = 120;

function newsblurIsQualifyingLeadSize(width, height) {
    return width >= NEWSBLUR_MIN_LEAD_WIDTH && height >= NEWSBLUR_MIN_LEAD_HEIGHT;
}

function newsblurCssLeadURL(url) {
    return 'url("' + String(url || '').replace(/[\\"'() \r\n]/g, function (ch) {
        var hex = ch.charCodeAt(0).toString(16).toUpperCase();
        return '%' + (hex.length < 2 ? '0' + hex : hex);
    }) + '")';
}

function newsblurLeadCandidates(header) {
    if (!header) return [];
    var raw = header.getAttribute('data-lead-candidates');
    if (raw) {
        try {
            var parsed = JSON.parse(raw);
            if (Array.isArray(parsed) && parsed.length) {
                var list = [];
                for (var i = 0; i < parsed.length; i++) {
                    var pair = parsed[i];
                    if (Array.isArray(pair) && pair[0]) {
                        list.push({ drawn: String(pair[0]), named: String(pair[1] || pair[0]) });
                    }
                }
                if (list.length) return list;
            }
        } catch (e) {
            // Fall through to single data-lead attribute.
        }
    }
    var lead = header.getAttribute('data-lead');
    if (!lead) return [];
    return [{ drawn: lead, named: header.getAttribute('data-lead-source') || lead }];
}

function newsblurFindInlineLeadImage(candidate) {
    var images = document.querySelectorAll('#NB-story img');
    for (var i = 0; i < images.length; i++) {
        var image = images[i];
        if (image.hasAttribute('data-nb-lead-synthetic')) continue;
        var source = image.getAttribute('src') || '';
        var original = image.getAttribute('data-newsblur-original-src') || '';
        var addresses = [source, original, image.src];
        if (addresses.indexOf(candidate.drawn) !== -1 || addresses.indexOf(candidate.named) !== -1) {
            return image;
        }
    }
    return null;
}

function newsblurClearLeadCopyMarks(keepSyntheticUrl) {
    var marked = document.querySelectorAll('#NB-story img[data-nb-lead-copy], #NB-story img[data-nb-lead-synthetic]');
    for (var i = 0; i < marked.length; i++) {
        var img = marked[i];
        if (img.hasAttribute('data-nb-lead-synthetic')) {
            if (keepSyntheticUrl && img.getAttribute('src') === keepSyntheticUrl) continue;
            if (img.parentNode) img.parentNode.removeChild(img);
        } else {
            img.removeAttribute('data-nb-lead-copy');
        }
    }
}

function newsblurNotifyLeadLayoutChanged() {
    if (document.body && document.body.classList && document.body.classList.contains('NB-duo-paged') &&
        typeof newsblurScheduleDuoPaginationMeasure === 'function') {
        newsblurScheduleDuoPaginationMeasure(40);
    }
}

function newsblurSyncLeadControls(header, copy) {
    if (!header || !header.querySelectorAll) return;
    if (copy) {
        copy.addEventListener('load', newsblurLeadImageChanged);
        copy.addEventListener('error', newsblurLeadImageChanged);
        var source = copy.getAttribute('src') || '';
        var local = /^(data|file):/.test(source);
        if (local) {
            header.style.setProperty('--sd-lead', newsblurCssLeadURL(source));
        }
        // The header may be drawing a secure proxy URL even when the story's own image failed.
        var lead = header.getAttribute('data-lead');
        if (local || source === lead || copy.src === lead) {
            header.classList.toggle('NB-has-lead', !copy.complete || newsblurIsQualifyingLeadSize(copy.naturalWidth, copy.naturalHeight));
        }
    }
    var controls = header.querySelectorAll('.NB-feed-story-lead');
    var active = copy ? newsblurVisibleLeadControl(header) : null;
    var alt = copy ? (copy.getAttribute('alt') || copy.getAttribute('title') || '').trim() : '';
    var fallback = (header.getAttribute('data-lead-label') || 'Open lead image').trim();
    var label = alt || fallback;
    var title = copy ? (copy.getAttribute('title') || '').trim() : '';
    var link = copy && copy.closest ? copy.closest('a[href]') : null;
    var imageOnlyLink = newsblurImageOnlyLink(copy);
    for (var i = 0; i < controls.length; i++) {
        var control = controls[i];
        if (control === active) {
            control.setAttribute('role', 'button');
            control.setAttribute('tabindex', '0');
            control.setAttribute('aria-label', label);
            control.removeAttribute('aria-hidden');
            if (title) {
                control.setAttribute('title', title);
            } else {
                control.removeAttribute('title');
            }
            if (link && link.getAttribute('href')) {
                control.setAttribute('data-lead-href', link.getAttribute('href'));
            } else {
                control.removeAttribute('data-lead-href');
            }
            if (imageOnlyLink && imageOnlyLink.getAttribute('href')) {
                control.setAttribute('data-lead-image-only-link', '1');
            } else {
                control.removeAttribute('data-lead-image-only-link');
            }
        } else {
            control.removeAttribute('role');
            control.removeAttribute('tabindex');
            control.removeAttribute('aria-label');
            control.removeAttribute('title');
            control.removeAttribute('data-lead-href');
            control.removeAttribute('data-lead-image-only-link');
            control.setAttribute('aria-hidden', 'true');
        }
    }
}

// storyDetailView.js: re-evaluate the active lead image on load/error (and when a downloaded local file
// replaces a remote image). Images below 250x120 natural px are rejected and unmarked so they stay
// visible inline while the header advances to the next qualifying candidate or falls back to no-image.
function newsblurLeadImageChanged(event) {
    var img = event && event.target;
    if (!img || !img.isConnected || !img.hasAttribute('data-nb-lead-copy')) return;
    var header = document.querySelector('.NB-header[data-lead], .NB-header[data-lead-candidates]');
    if (!header) return;
    var lead = header.getAttribute('data-lead') || '';
    var source = img.getAttribute('src') || '';
    var local = /^(data|file):/.test(source);
    var sameAsLead = local || source === lead || img.src === lead;
    var failed = event.type === 'error' || (img.complete && img.naturalWidth === 0);
    var tooSmall = img.complete && img.naturalWidth > 0 && !newsblurIsQualifyingLeadSize(img.naturalWidth, img.naturalHeight);

    if (tooSmall || (failed && sameAsLead)) {
        header._nbRejectedLeads = header._nbRejectedLeads || {};
        if (lead) header._nbRejectedLeads[lead] = true;
        newsblurMarkLeadImage();
        newsblurNotifyLeadLayoutChanged();
        return;
    }
    if (failed && !sameAsLead && !img.hasAttribute('data-nb-lead-synthetic')) {
        // Inline plain-http copy failed while the header draws a secure proxy URL; probe the proxy URL.
        header._nbInlineFailedLeads = header._nbInlineFailedLeads || {};
        if (lead) header._nbInlineFailedLeads[lead] = true;
        newsblurMarkLeadImage();
        return;
    }
    newsblurSyncLeadControls(header, img);
}

function newsblurMarkLeadImage() {
    var header = document.querySelector('.NB-header[data-lead], .NB-header[data-lead-candidates]');
    if (!header) return;
    var candidates = newsblurLeadCandidates(header);
    var signature = candidates.map(function (c) { return c.drawn + '\u0000' + c.named; }).join('\u0001');
    if (header._nbLeadSignature !== signature) {
        header._nbLeadSignature = signature;
        header._nbRejectedLeads = {};
        header._nbInlineFailedLeads = {};
    }
    var rejected = header._nbRejectedLeads || {};
    var inlineFailed = header._nbInlineFailedLeads || {};
    var story = document.querySelector('#NB-story');

    for (var idx = 0; idx < candidates.length; idx++) {
        var cand = candidates[idx];
        if (rejected[cand.drawn]) continue;

        var inline = inlineFailed[cand.drawn] ? null : newsblurFindInlineLeadImage(cand);
        if (inline) {
            var source = inline.getAttribute('src') || '';
            var local = /^(data|file):/.test(source);
            var sameAsLead = local || source === cand.drawn || inline.src === cand.drawn;
            if (inline.complete) {
                if (inline.naturalWidth > 0 && !newsblurIsQualifyingLeadSize(inline.naturalWidth, inline.naturalHeight)) {
                    rejected[cand.drawn] = true;
                    continue;
                }
                if (inline.naturalWidth === 0 && sameAsLead) {
                    rejected[cand.drawn] = true;
                    continue;
                }
                if (inline.naturalWidth === 0 && !sameAsLead) {
                    inlineFailed[cand.drawn] = true;
                    inline = null;
                }
            }
        }

        header.setAttribute('data-lead', cand.drawn);
        header.setAttribute('data-lead-source', cand.named);
        header.style.setProperty('--sd-lead', newsblurCssLeadURL(cand.drawn));

        if (inline) {
            newsblurClearLeadCopyMarks(null);
            inline.setAttribute('data-nb-lead-copy', '1');
            header.classList.add('NB-has-lead');
            newsblurSyncLeadControls(header, inline);
            return;
        }

        // The lead is not among the story's own images (or its inline http copy failed while a secure
        // proxy URL exists), so keep a hidden copy for probing dimensions and tap-to-open — only when
        // the active layout actually shows a lead image.
        if (!story || !newsblurLayoutShowsLeadImage()) {
            newsblurClearLeadCopyMarks(null);
            newsblurSyncLeadControls(header, null);
            return;
        }

        var existingSynthetic = story.querySelector('img[data-nb-lead-synthetic="1"]');
        var copy = (existingSynthetic && existingSynthetic.getAttribute('src') === cand.drawn) ? existingSynthetic : null;
        if (copy && copy.complete && !newsblurIsQualifyingLeadSize(copy.naturalWidth, copy.naturalHeight)) {
            rejected[cand.drawn] = true;
            continue;
        }
        newsblurClearLeadCopyMarks(copy ? cand.drawn : null);
        if (!copy) {
            copy = document.createElement('img');
            copy.setAttribute('data-nb-lead-copy', '1');
            copy.setAttribute('data-nb-lead-synthetic', '1');
            copy.setAttribute('alt', '');
            copy.style.display = 'none';
            copy.addEventListener('load', newsblurLeadImageChanged);
            copy.addEventListener('error', newsblurLeadImageChanged);
            copy.src = cand.drawn;
            story.appendChild(copy);
        } else {
            copy.setAttribute('data-nb-lead-copy', '1');
        }
        if (copy.complete && !newsblurIsQualifyingLeadSize(copy.naturalWidth, copy.naturalHeight)) {
            rejected[cand.drawn] = true;
            if (copy.parentNode) copy.parentNode.removeChild(copy);
            continue;
        }
        header.classList.add('NB-has-lead');
        newsblurSyncLeadControls(header, copy);
        return;
    }

    // No candidate qualified: clear lead styling and leave all small images visible inline.
    newsblurClearLeadCopyMarks(null);
    header.classList.remove('NB-has-lead');
    header.style.removeProperty('--sd-lead');
    newsblurSyncLeadControls(header, null);
}

function setImage(img) {
    if (img && img.classList && img.classList.contains('NB-score-icon')) return;
    var $img = $(img);
    var width = img.naturalWidth || $(img).width();
    var height = img.naturalHeight || $(img).height();
//    console.log("img load", img.src, width, height, img.naturalWidth, img.naturalHeight);
    if ($img.prop('tagName') == 'VIDEO') {
        $img.attr('class', 'NB-large-image');
    } else if (($img.attr('src') || '').indexOf('feedburner') != - 1) {
        $img.attr('class', 'NB-feedburner');
    } else if (width >= 300 && height >= 50) {
        $img.attr('class', 'NB-large-image');
        if ($img.parent().attr('href')) {
            $img.parent().addClass('NB-contains-image')
        }
    } else if (width >= 300 && height > 30) {
        $img.attr('class', 'NB-medium-image');
        if ($img.parent().attr('href')) {
            $img.parent().addClass('NB-contains-image')
        }
    } else {
        $img.attr('class', 'NB-small-image');
    }
    if (document.body && document.body.classList.contains('NB-duo-paged') && typeof newsblurScheduleDuoPaginationMeasure === 'function') {
        newsblurScheduleDuoPaginationMeasure(40);
    }
}

function slideToComment(commentId, highlight) {
    setTimeout(function(){
        var commentString = 'NB-user-comment-' + commentId;
        var shareString = 'NB-user-share-bar-' + commentId;
        //Get comment
        var $comment = $('#' + commentString);
        if ($comment.length) {
            $.scroll($comment.offset().top - 32, 1000, 'ease-in-out');
        } else {
            var $shareBar = $('#' + shareString);
            if ($shareBar.length) {
                $.scroll($shareBar.offset().top - 32, 1000, 'ease-in-out');
            } else {
                var $shareButton =$("#NB-share-button-id");
                $.scroll($shareButton.offset().top - 32, 1000, 'ease-in-out');
            }
        }

        if (highlight) {
            if ($comment.length) {
                setTimeout(function(){
                           $comment.addClass('NB-highlighted');
                           setTimeout(function(){
                                      $comment.removeClass('NB-highlighted');
                                      }, 2000);
                           }, 1000);
            } else if ($shareBar.length) {

                setTimeout(function(){
                    $(".NB-story-comments-shares-teaser").addClass('NB-highlighted');
                    setTimeout(function(){
                        $(".NB-story-comments-shares-teaser").removeClass('NB-highlighted');
                    }, 2000);
                }, 1000);
            }
        }
    }, 500);
    
}
          
function findPos(obj) {
    var curtop = 0; 
    if (obj.offsetParent) {
        do {
            curtop += obj.offsetTop;
        } while (obj = obj.offsetParent);
        return [curtop];
    }
}

function NoClickDelay(el) {
    this.element = typeof el == 'object' ? el : document.getElementById(el);
    if( window.Touch ) {
        this.element.removeEventListener('touchstart', this.element.notouch, false);
        this.element.notouch = this;
        this.element.addEventListener('touchstart', this.element.notouch, false);
    }
}
NoClickDelay.prototype = {
handleEvent: function(e) {
    switch(e.type) {
        case 'touchstart': this.onTouchStart(e); break;
        case 'touchmove': this.onTouchMove(e); break;
        case 'touchend': this.onTouchEnd(e); break;
    }
},
onTouchStart: function(e) {
    e.preventDefault();
    this.moved = false;
    this.x = e.targetTouches[0].clientX;
    this.y = e.targetTouches[0].clientY;
    this.theTarget = document.elementFromPoint(e.targetTouches[0].clientX, e.targetTouches[0].clientY);
    this.theTarget = $(this.theTarget).closest('a').get(0);
//    if(this.theTarget.nodeType == 3) this.theTarget = theTarget.parentNode;
    this.theTarget.className+= ' pressed';
    this.element.addEventListener('touchmove', this, false);
    this.element.addEventListener('touchend', this, false);
},
onTouchMove: function(e) {
    var x = e.targetTouches[0].clientX;
    var y = e.targetTouches[0].clientY;
    if( Math.sqrt(Math.pow(x-this.x,2)+Math.pow(y-this.y,2))>50){
        this.moved = true;
        this.theTarget.className = this.theTarget.className.replace(/ ?pressed/gi, '');
        this.theTarget.className = this.theTarget.className.replace(/ ?active/gi, '');
    } else {
        if(this.moved==true){
            this.moved=false;
            this.theTarget.className+= ' pressed';
        }
    }
},
onTouchEnd: function(e) {
    this.element.removeEventListener('touchmove', this, false);
    this.element.removeEventListener('touchend', this, false);
    if( !this.moved && this.theTarget ) {
        this.theTarget.className = this.theTarget.className.replace(/ ?pressed/gi, '');
        this.theTarget.className+= ' active';
        var theEvent = document.createEvent('MouseEvents');
        theEvent.initEvent('click', true, true);
        this.theTarget.dispatchEvent(theEvent);
    }
    this.theTarget = undefined;
}
};

function attachFastClick() {
    var avatars = document.getElementsByClassName("NB-show-profile");
    Array.prototype.slice.call(avatars, 0).forEach(function(avatar) {
                                                   new NoClickDelay(avatar);
                                                   });
    var tags = document.getElementsByClassName("NB-story-tag");
    Array.prototype.slice.call(tags, 0).forEach(function(tag) {
                                                new NoClickDelay(tag);
                                                });
    var aiClassifiers = document.getElementsByClassName("NB-story-ai-classifier");
    Array.prototype.slice.call(aiClassifiers, 0).forEach(function(pill) {
                                                new NoClickDelay(pill);
                                                });
    var userTags = document.getElementsByClassName("NB-user-tag");
    Array.prototype.slice.call(userTags, 0).forEach(function(tag) {
                                                new NoClickDelay(tag);
                                                });
    
    var author = document.getElementById("NB-story-author");
    if (author) {
        new NoClickDelay(author);
    }
}

function notifyLoaded() {
    var load = document.querySelector('meta[name="newsblur-story-load"]');
    if (load && window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.newsblurStoryReady) {
        window.webkit.messageHandlers.newsblurStoryReady.postMessage(load.getAttribute("content"));
    }
}

function scoreIconHtml(score) {
    var thumbsUp = "data:image/svg+xml;base64,PD94bWwgdmVyc2lvbj0iMS4wIiBlbmNvZGluZz0iVVRGLTgiPz4KPHN2ZyB3aWR0aD0iMTUwcHgiIGhlaWdodD0iMTUwcHgiIHZpZXdCb3g9IjAgMCAxNTAgMTUwIiB2ZXJzaW9uPSIxLjEiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyIgeG1sbnM6eGxpbms9Imh0dHA6Ly93d3cudzMub3JnLzE5OTkveGxpbmsiPgogICAgPHRpdGxlPnRodW1icy11cDwvdGl0bGU+CiAgICA8ZyBpZD0idGh1bWJzLXVwIiBzdHJva2U9Im5vbmUiIHN0cm9rZS13aWR0aD0iMSIgZmlsbD0ibm9uZSIgZmlsbC1ydWxlPSJldmVub2RkIj4KICAgICAgICA8ZyBpZD0ibm91bi10aHVtYnMtdXAtMjAwMzU5Mi05NTk3OEUiIHRyYW5zZm9ybT0idHJhbnNsYXRlKDkuNzgyNiwgMTguNDc4MykiIGZpbGw9IiNGRkMwMjEiPgogICAgICAgICAgICA8cGF0aCBkPSJNNDguMDg0NjQ3OCw0MC40NjU3MDMzIEw0OC4wODQ2NDc4LDEwNy42Nzg5NTkgQzUyLjMwNzMwOTEsMTEwLjY1NjE5NiA1NS4wNDMwOTk1LDExMy4wNDM0NzggNjEuMTA5OTk0MSwxMTMuMDQzNDc4IEwxMTAuODI2NDI2LDExMy4wNDM0NzggQzEyMC43MDMzNzMsMTEzLjA0MzQ3OCAxMjcuMzU1Nzk0LDEwNS41NTM3OTkgMTI0Ljc2NDIxLDk3Ljg3MDcwNzQgQzEyOS42MzI2NDcsOTMuMDM3NDExNSAxMzAuODYwMzU5LDg3LjQxMDUwMzcgMTI3Ljg3ODEzNSw4MS42MDgxMTExIEMxMzIuMzgxMTYxLDc1LjUzOTc5NzYgMTMyLjk5Mjg5Nyw2OS4wMzcxNDM3IDEyOC4xMTYwMzIsNjIuOTY4OTE4NSBDMTM1LjQxNDMzNyw1MS43MzI0MTMgMTI4Ljc0NDc1NSwzOC43MjMzOTU4IDExMi41MDQ1MzksMzguNzIzMzk1OCBMOTIuNjQ0MDY3MiwzOC43MjMzOTU4IEM5Mi42NjUzMDc3LDMwLjc5MjEzNDUgOTIuMTQ3MDMzMywxNy44MzQ3ODI1IDg4Ljc3Mzk4MywxMC41MjA0MTE4IEM4MS44NzQ5MTA1LC00LjQ0MTI4MjcyIDYwLjI3NzQzNTUsLTIuNjc0OTUzMTYgNjAuOTUyNzkxNiwxMC45NTUwOTY3IEM2MC4zMzY4MDM4LDIxLjY4NzMxNTEgNTcuMTkzMjAwNiwzMi4zNDc5OTcxIDQ4LjA4NDY0NzgsNDAuNDY1MTY0NiBNMCwzOC45NzgyNjgzIEwwLDExMy4wNDMxMTYgTDQwLjE3NDQ0NDIsMTEzLjA0MzExNiBMNDAuMTc0NDQ0MiwzOC45NzgyNjgzIEwwLDM4Ljk3ODI2ODMgWiIgaWQ9IlNoYXBlIj48L3BhdGg+CiAgICAgICAgPC9nPgogICAgPC9nPgo8L3N2Zz4=";
    var thumbsDown = "data:image/svg+xml;base64,PD94bWwgdmVyc2lvbj0iMS4wIiBlbmNvZGluZz0iVVRGLTgiPz4KPHN2ZyB3aWR0aD0iMTUwcHgiIGhlaWdodD0iMTUwcHgiIHZpZXdCb3g9IjAgMCAxNTAgMTUwIiB2ZXJzaW9uPSIxLjEiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyIgeG1sbnM6eGxpbms9Imh0dHA6Ly93d3cudzMub3JnLzE5OTkveGxpbmsiPgogICAgPHRpdGxlPnRodW1icy1kb3duPC90aXRsZT4KICAgIDxnIGlkPSJ0aHVtYnMtZG93biIgc3Ryb2tlPSJub25lIiBzdHJva2Utd2lkdGg9IjEiIGZpbGw9Im5vbmUiIGZpbGwtcnVsZT0iZXZlbm9kZCI+CiAgICAgICAgPGcgaWQ9Im5vdW4tdGh1bWJzLXVwLTIwMDM1OTItOTU5NzhFIiB0cmFuc2Zvcm09InRyYW5zbGF0ZSg3NS41NDM1LCA3NSkgcm90YXRlKC0xODApIHRyYW5zbGF0ZSgtNzUuNTQzNSwgLTc1KXRyYW5zbGF0ZSg5Ljc4MjYsIDE4LjQ3ODMpIiBmaWxsPSIjRkZDMDIxIj4KICAgICAgICAgICAgPHBhdGggZD0iTTQ4LjA4NDY0NzgsNDAuNDY1NzAzMyBMNDguMDg0NjQ3OCwxMDcuNjc4OTU5IEM1Mi4zMDczMDkxLDExMC42NTYxOTYgNTUuMDQzMDk5NSwxMTMuMDQzNDc4IDYxLjEwOTk5NDEsMTEzLjA0MzQ3OCBMMTEwLjgyNjQyNiwxMTMuMDQzNDc4IEMxMjAuNzAzMzczLDExMy4wNDM0NzggMTI3LjM1NTc5NCwxMDUuNTUzNzk5IDEyNC43NjQyMSw5Ny44NzA3MDc0IEMxMjkuNjMyNjQ3LDkzLjAzNzQxMTUgMTMwLjg2MDM1OSw4Ny40MTA1MDM3IDEyNy44NzgxMzUsODEuNjA4MTExMSBDMTMyLjM4MTE2MSw3NS41Mzk3OTc2IDEzMi45OTI4OTcsNjkuMDM3MTQzNyAxMjguMTE2MDMyLDYyLjk2ODkxODUgQzEzNS40MTQzMzcsNTEuNzMyNDEzIDEyOC43NDQ3NTUsMzguNzIzMzk1OCAxMTIuNTA0NTM5LDM4LjcyMzM5NTggTDkyLjY0NDA2NzIsMzguNzIzMzk1OCBDOTIuNjY1MzA3NywzMC43OTIxMzQ1IDkyLjE0NzAzMzMsMTcuODM0NzgyNSA4OC43NzM5ODMsMTAuNTIwNDExOCBDODEuODc0OTEwNSwtNC40NDEyODI3MiA2MC4yNzc0MzU1LC0yLjY3NDk1MzE2IDYwLjk1Mjc5MTYsMTAuOTU1MDk2NyBDNjAuMzM2ODAzOCwyMS42ODczMTUxIDU3LjE5MzIwMDYsMzIuMzQ3OTk3MSA0OC4wODQ2NDc4LDQwLjQ2NTE2NDYgTS0yLjkzMzE1OTUzZS0xNCwzOC45NzgyNjgzIEwtMi45MzMxNTk1M2UtMTQsMTEzLjA0MzExNiBMNDAuMTc0NDQ0MiwxMTMuMDQzMTE2IEw0MC4xNzQ0NDQyLDM4Ljk3ODI2ODMgTC0yLjkzMzE1OTUzZS0xNCwzOC45NzgyNjgzIFoiIGlkPSJTaGFwZSI+PC9wYXRoPgogICAgICAgIDwvZz4KICAgIDwvZz4KPC9zdmc+";
    if (score >= 1) {
        return '<img src="' + thumbsUp + '" class="NB-score-icon NB-score-icon-like" />';
    } else if (score <= -2) {
        return '<span class="NB-score-icon-double"><img src="' + thumbsDown + '" class="NB-score-icon NB-score-icon-super-dislike NB-score-icon-super-dislike-back" /><img src="' + thumbsDown + '" class="NB-score-icon NB-score-icon-super-dislike" /></span>';
    } else if (score <= -1) {
        return '<img src="' + thumbsDown + '" class="NB-score-icon NB-score-icon-dislike" />';
    }
    return '';
}

function applyStoryHighlights(highlights) {
    try {
        if (typeof Mark === 'undefined') return;
        var container = document.getElementById('NB-story');
        if (!container) return;

        var list = Array.isArray(highlights) ? highlights.filter(Boolean) : [];
        var instance = new Mark(container);
        instance.unmark({
            className: 'NB-starred-story-selection-highlight',
            done: function () {
                list.forEach(function (highlight, index) {
                    instance.mark(highlight, {
                        className: 'NB-starred-story-selection-highlight',
                        separateWordSearch: false,
                        accuracy: 'partially',
                        diacritics: true,
                        acrossElements: true,
                        ignoreJoiners: true,
                        each: function (element) {
                            element.setAttribute('data-highlight-index', String(index));
                        }
                    });
                });
            }
        });
    } catch (e) {
        // ignore highlight errors
    }
}

function applyClassifierHighlights(classifiers) {
    try {
        if (!classifiers) return;
        if (typeof Mark === 'undefined') return;
        var container = document.getElementById('NB-story');
        if (!container) return;

        // Strip any score icons left over from a previous run. Mark.js's unmark() only
        // unwraps the <mark> element — icons that were inserted inside it become
        // orphaned siblings in the text flow, and the next mark() would append a
        // fresh icon on top of them, stacking multiple thumbs for the same match.
        if (container.querySelectorAll) {
            var staleIcons = container.querySelectorAll('.NB-score-icon, .NB-score-icon-double');
            for (var i = 0; i < staleIcons.length; i++) {
                var icon = staleIcons[i];
                if (icon && icon.parentNode) {
                    icon.parentNode.removeChild(icon);
                }
            }
        }

        var instance = new Mark(container);
        // Only unmark classifier highlights so saved user highlights stay intact.
        var classifierClasses = [
            'NB-classifier-highlight-positive',
            'NB-classifier-highlight-negative',
            'NB-classifier-highlight-super-negative'
        ];
        var remaining = classifierClasses.length;
        function applyMarks() {
            var texts = classifiers.texts || {};
            var textRegex = classifiers.text_regex || {};

            Object.keys(texts).forEach(function (classifierText) {
                var score = texts[classifierText];
                var className = score > 0 ? "NB-classifier-highlight-positive" : (score <= -2 ? "NB-classifier-highlight-super-negative" : "NB-classifier-highlight-negative");
                var iconHtml = scoreIconHtml(score);
                instance.mark(classifierText, {
                    className: className,
                    separateWordSearch: false,
                    acrossElements: true,
                    caseSensitive: false,
                    each: function (element) {
                        if (iconHtml) {
                            element.insertAdjacentHTML('beforeend', iconHtml);
                        }
                    }
                });
            });

            Object.keys(textRegex).forEach(function (pattern) {
                try {
                    var score = textRegex[pattern];
                    var className = score > 0 ? "NB-classifier-highlight-positive" : (score <= -2 ? "NB-classifier-highlight-super-negative" : "NB-classifier-highlight-negative");
                    var iconHtml = scoreIconHtml(score);
                    var regex = new RegExp(pattern, 'gi');
                    instance.markRegExp(regex, {
                        className: className,
                        acrossElements: true,
                        each: function (element) {
                            if (iconHtml) {
                                element.insertAdjacentHTML('beforeend', iconHtml);
                            }
                        }
                    });
                } catch (e) {
                    // Invalid regex pattern, skip
                }
            });
        }

        classifierClasses.forEach(function (cls) {
            instance.unmark({
                className: cls,
                done: function () {
                    remaining -= 1;
                    if (remaining === 0) {
                        applyMarks();
                    }
                }
            });
        });
    } catch (e) {
        // ignore highlight errors
    }
}

// storyDetailView.js follow-along for Listen (Classes/Listen/ListenStoryBridge.swift). Blocks are found the way
// apps/listen/text.py finds paragraphs, and each server paragraph is matched to the next block that starts with
// the same 40 characters.
var NEWSBLUR_LISTEN_BLOCKS = {p: 1, h1: 1, h2: 1, h3: 1, h4: 1, h5: 1, h6: 1, li: 1, blockquote: 1, dd: 1, dt: 1};
var NEWSBLUR_LISTEN_CONTAINERS = {div: 1, section: 1, article: 1, main: 1, header: 1, ul: 1, ol: 1, dl: 1,
    center: 1, details: 1, summary: 1};
var NEWSBLUR_LISTEN_SKIP = {script: 1, style: 1, noscript: 1, svg: 1, canvas: 1, iframe: 1, pre: 1, table: 1,
    figure: 1, figcaption: 1, audio: 1, video: 1, object: 1, embed: 1, form: 1, button: 1, nav: 1, aside: 1,
    footer: 1, img: 1, picture: 1, select: 1, textarea: 1};
var NEWSBLUR_LISTEN_BLOCK_SELECTOR = 'p,h1,h2,h3,h4,h5,h6,li,blockquote,dd,dt,div,section,article,main,header,ul,ol,dl,center,details,summary';
var newsblur_listen = {elements: {}, last_user_scroll: 0, mini_player: false};
var NEWSBLUR_LISTEN_NOT_PROSE = /caption|credit|gallery/i;
var NEWSBLUR_LISTEN_MAX_CAPTION_CHARACTERS = 1000;

// Mirrors apps/listen/text.py _is_skipped: skip tags, aria-hidden decoration, and short elements whose class or
// id marks them as image captions, credits or galleries (a long one is an article wrapper, which is read).
function newsblurListenIsSkipped(element) {
    var tag = element.tagName.toLowerCase();
    if (NEWSBLUR_LISTEN_SKIP[tag] || element.getAttribute('aria-hidden') === 'true') return true;
    var marker = (element.getAttribute('class') || '') + ' ' + (element.getAttribute('id') || '');
    if (!NEWSBLUR_LISTEN_NOT_PROSE.test(marker)) return false;
    return (element.textContent || '').length < NEWSBLUR_LISTEN_MAX_CAPTION_CHARACTERS;
}

// A tap isn't scrolling; only drags and wheel scrolls hold off the follow-along scroll.
['touchmove', 'wheel'].forEach(function (type) {
    window.addEventListener(type, function () {
        newsblur_listen.last_user_scroll = Date.now();
    }, {passive: true});
});

function newsblurListenNormalize(text) {
    return (text || '').replace(/\s+/g, ' ').trim();
}

function newsblurListenKey(text) {
    return newsblurListenNormalize(text).substring(0, 40).toLowerCase();
}

function newsblurListenText(node) {
    if (node.nodeType === 3) return node.nodeValue;
    if (node.nodeType !== 1) return '';
    if (node.tagName.toLowerCase() === 'br') return ' ';
    if (newsblurListenIsSkipped(node)) return '';
    var pieces = [];
    for (var child = node.firstChild; child; child = child.nextSibling) {
        pieces.push(newsblurListenText(child));
    }
    return pieces.join('');
}

function newsblurListenIsContainer(element) {
    var tag = element.tagName.toLowerCase();
    return NEWSBLUR_LISTEN_BLOCKS[tag] || NEWSBLUR_LISTEN_CONTAINERS[tag] ||
        !!element.querySelector(NEWSBLUR_LISTEN_BLOCK_SELECTOR);
}

function newsblurListenCollect(container, blocks) {
    var run = [];
    var flush = function () {
        var text = newsblurListenNormalize(run.map(newsblurListenText).join(''));
        if (text && /\p{L}/u.test(text)) {
            var element;
            var elements = run.filter(function (node) { return node.nodeType === 1; });
            // A skipped block, like a captioned figure, keeps its place: the span covers the first stretch of
            // text beside it rather than wrapping the block.
            var chunks = [[]];
            run.forEach(function (node) {
                if (node.nodeType === 1 && newsblurListenIsSkipped(node) &&
                    window.getComputedStyle(node).display.indexOf('inline') !== 0) {
                    chunks.push([]);
                } else {
                    chunks[chunks.length - 1].push(node);
                }
            });
            var wrapped = chunks.filter(function (chunk) {
                return newsblurListenNormalize(chunk.map(newsblurListenText).join(''));
            })[0];
            if (!wrapped) {
                run = [];
                return;
            }
            if (wrapped.length === 1 && wrapped[0].nodeType === 1 && elements.length === 1) {
                element = wrapped[0];
            } else {
                // Loose text beside blocks gets its own span so just that run highlights.
                element = document.createElement('span');
                element.className = 'NB-listen-run';
                container.insertBefore(element, wrapped[0]);
                wrapped.forEach(function (node) { element.appendChild(node); });
            }
            blocks.push({element: element, text: text});
        }
        run = [];
    };
    Array.prototype.slice.call(container.childNodes).forEach(function (child) {
        if (child.nodeType === 3) {
            run.push(child);
            return;
        }
        if (child.nodeType !== 1) return;
        var tag = child.tagName.toLowerCase();
        if (tag === 'br' || newsblurListenIsSkipped(child)) {
            run.push(child);
        } else if (NEWSBLUR_LISTEN_BLOCKS[tag] && !child.querySelector(NEWSBLUR_LISTEN_BLOCK_SELECTOR)) {
            flush();
            blocks.push({element: child, text: newsblurListenNormalize(newsblurListenText(child))});
        } else if (newsblurListenIsContainer(child)) {
            flush();
            newsblurListenCollect(child, blocks);
        } else {
            run.push(child);
        }
    });
    flush();
}

function newsblurListenElement(index) {
    var element = newsblur_listen.elements[index];
    if (element === 'title') return document.querySelector('#NB-header-container .NB-story-title');
    return element && element.isConnected ? element : null;
}

function newsblurListenClearHighlight() {
    var highlighted = document.querySelectorAll('.NB-listen-highlight');
    for (var i = 0; i < highlighted.length; i++) {
        highlighted[i].classList.remove('NB-listen-highlight');
    }
}

function newsblurListenClear() {
    newsblurListenClearHighlight();
    var mapped = document.querySelectorAll('[data-nb-listen-index]');
    for (var i = 0; i < mapped.length; i++) {
        mapped[i].removeAttribute('data-nb-listen-index');
    }
    newsblur_listen.elements = {};
    document.body.classList.remove('NB-listen-active');
    return true;
}

function newsblurListenPrepare(paragraphs) {
    newsblurListenClear();
    var story = document.getElementById('NB-story');
    if (!story) return 0;
    var blocks = [];
    newsblurListenCollect(story, blocks);
    var cursor = 0;
    var matched = 0;
    paragraphs.forEach(function (paragraph) {
        if (paragraph.kind === 'title') {
            newsblur_listen.elements[paragraph.index] = 'title';
            matched += 1;
            return;
        }
        var key = newsblurListenKey(paragraph.text);
        if (!key) return;
        for (var i = cursor; i < blocks.length; i++) {
            if (newsblurListenKey(blocks[i].text) === key) {
                newsblur_listen.elements[paragraph.index] = blocks[i].element;
                blocks[i].element.setAttribute('data-nb-listen-index', paragraph.index);
                cursor = i + 1;
                matched += 1;
                return;
            }
        }
    });
    document.body.classList.add('NB-listen-active');
    return matched;
}

function newsblurListenScrollTo(element) {
    var rect = element.getBoundingClientRect();
    var view = window.innerHeight;
    var top_margin = 90;
    var bottom_margin = newsblur_listen.mini_player ? 170 : 110;
    if (rect.top >= top_margin && rect.bottom <= view - bottom_margin) return;
    // A tall paragraph that has already started on screen stays where it is.
    if (rect.top >= top_margin && rect.top < view - bottom_margin && rect.height > view - top_margin - bottom_margin) return;
    window.scrollTo({top: Math.max(0, window.scrollY + rect.top - view * 0.25), behavior: 'smooth'});
}

function newsblurListenHighlight(indices, scroll) {
    newsblurListenClearHighlight();
    var first = null;
    indices.forEach(function (index) {
        var element = newsblurListenElement(index);
        if (!element) return;
        element.classList.add('NB-listen-highlight');
        if (!first) first = element;
    });
    // Leave the page alone while the reader is scrolling it themselves.
    if (scroll && first && Date.now() - newsblur_listen.last_user_scroll > 2500) {
        newsblurListenScrollTo(first);
    }
    return !!first;
}

function newsblurListenIndexAt(x, y, offset_x, offset_y, view_width) {
    var scale = window.innerWidth / view_width;
    var element = document.elementFromPoint((x + offset_x) * scale - window.scrollX,
                                            (y + offset_y) * scale - window.scrollY);
    if (!element || element.closest('a[href], img, video, iframe, .NB-sideoptions, .NB-button')) return -1;
    var block = element.closest('[data-nb-listen-index]');
    if (block) return parseInt(block.getAttribute('data-nb-listen-index'), 10);
    if (newsblur_listen.elements[0] === 'title' && element.closest('#NB-header-container .NB-story-title')) return 0;
    return -1;
}

function newsblurListenSetMiniPlayer(shown) {
    newsblur_listen.mini_player = !!shown;
    document.body.classList.toggle('NB-listen-mini-player', !!shown);
    return true;
}

// storyDetailView.js: a narrow Listen button drops its "30s preview" pill before its label gets cut off. It
// measures rather than using a width breakpoint because the label and pill change length with the language.
function newsblurListenFitPill() {
    var buttons = document.querySelectorAll('.NB-listen-has-pill');
    for (var i = 0; i < buttons.length; i++) {
        var button = buttons[i];
        button.classList.remove('NB-listen-pill-hidden');
        var label = button.querySelector('.NB-sideoption-text');
        if (label && label.scrollWidth > label.clientWidth + 1) {
            button.classList.add('NB-listen-pill-hidden');
        }
    }
}

// StoryDetailObjCViewController.m refreshSideOptions replaces the buttons' HTML, so the new Listen button is
// watched again whenever the container's children change.
function newsblurListenWatchPill() {
    var container = document.getElementById('NB-sideoptions-container');
    if (!container || typeof ResizeObserver !== 'function') return;
    var resize_observer = new ResizeObserver(newsblurListenFitPill);
    var observe_buttons = function () {
        resize_observer.disconnect();
        var buttons = container.querySelectorAll('.NB-listen-has-pill');
        for (var i = 0; i < buttons.length; i++) {
            resize_observer.observe(buttons[i]);
        }
    };
    new MutationObserver(observe_buttons).observe(container, { childList: true, subtree: true });
    observe_buttons();
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', newsblurListenWatchPill);
} else {
    newsblurListenWatchPill();
}

// storyDetailView.js: Podcast episodes and other story audio play in the app's own player
// (Listen/ListenMediaPlayer.swift), with lock screen controls, skips and a place shared with the web, so each
// <audio> becomes a card. Its buttons go to Listen/ListenMediaStoryBridge.swift, which also sends the card states.
var NEWSBLUR_MEDIA_ICONS = {
    play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.14v13.72a1 1 0 0 0 1.52.85l10.6-6.86a1 1 0 0 0 0-1.7L9.52 4.29A1 1 0 0 0 8 5.14z"/></svg>',
    pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="4.5" width="4.2" height="15" rx="1.2"/><rect x="13.8" y="4.5" width="4.2" height="15" rx="1.2"/></svg>'
};

function newsblurMediaBridge() {
    return window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.newsblurStoryMedia;
}

// storyDetailView.js reads the src the way media_player_view.js detect_media_in_story does, so every platform
// names the episode with the same media_url.
function newsblurMediaSource(audio) {
    var source = audio.querySelector('source[src]');
    return (source && source.getAttribute('src')) || audio.getAttribute('src') || '';
}

function newsblurMediaButton(className, action, label) {
    // storyDetailView.js: no href, so a long press doesn't preview a link; StoryDetailObjCViewController.m still
    // ignores taps on an A for the reader's chrome.
    var button = document.createElement('a');
    button.className = className;
    button.setAttribute('tabindex', '0');
    button.setAttribute('role', 'button');
    button.setAttribute('data-nb-media-action', action);
    if (label) button.textContent = label;
    return button;
}

function newsblurPrepareMedia() {
    var config = window.newsblurMediaConfig;
    if (!config || !newsblurMediaBridge()) return;
    var labels = config.labels || {};
    var audios = document.querySelectorAll('#NB-story audio');
    Array.prototype.forEach.call(audios, function (audio) {
        var url = newsblurMediaSource(audio);
        if (!url || audio.getAttribute('data-nb-media-card')) return;
        audio.setAttribute('data-nb-media-card', 'true');
        audio.removeAttribute('autoplay');
        audio.setAttribute('preload', 'none');
        try { audio.pause(); } catch (e) { }

        var card = document.createElement('div');
        card.className = 'NB-media-card';
        card.setAttribute('data-nb-media-url', url);
        var play = newsblurMediaButton('NB-media-card-play', 'toggle');
        var icon = document.createElement('span');
        icon.className = 'NB-media-card-icon';
        var label = document.createElement('span');
        label.className = 'NB-media-card-label';
        play.appendChild(icon);
        play.appendChild(label);
        var actions = document.createElement('div');
        actions.className = 'NB-media-card-actions';
        actions.appendChild(newsblurMediaButton('NB-media-card-next', 'next', labels.play_next));
        actions.appendChild(newsblurMediaButton('NB-media-card-last', 'last', labels.play_last));
        var queued = newsblurMediaButton('NB-media-card-queued', 'unqueue', labels.queued);
        queued.setAttribute('aria-label', labels.remove_queued || labels.queued || '');
        actions.appendChild(queued);
        card.appendChild(play);
        card.appendChild(actions);
        card.addEventListener('click', function (event) {
            event.preventDefault();
            event.stopPropagation();
            var button = event.target.closest('[data-nb-media-action]');
            if (!button) return;
            var bridge = newsblurMediaBridge();
            try {
                bridge.postMessage({action: button.getAttribute('data-nb-media-action'), url: url});
            } catch (e) {
                newsblurMediaFallback(url);
            }
        });
        audio.parentNode.insertBefore(card, audio);
        audio.style.display = 'none';
    });
    newsblurMediaSetState(config.state);
}

// storyDetailView.js puts the story's own player back when the app's player can't take the audio
// (Listen/ListenMediaStoryBridge.swift calls this too), so the episode still plays inline.
function newsblurMediaFallback(url) {
    var cards = document.querySelectorAll('.NB-media-card');
    Array.prototype.forEach.call(cards, function (card) {
        if (card.getAttribute('data-nb-media-url') !== url) return;
        var audio = card.nextElementSibling;
        if (audio && audio.tagName === 'AUDIO') audio.style.display = '';
        card.parentNode.removeChild(card);
    });
}

// Listen/ListenMediaStoryBridge.swift cardState: {current, status: playing|loading|paused, queued: [urls], loaded}.
function newsblurMediaSetState(state) {
    state = state || {};
    var labels = (window.newsblurMediaConfig && window.newsblurMediaConfig.labels) || {};
    var queued = state.queued || [];
    var cards = document.querySelectorAll('.NB-media-card');
    Array.prototype.forEach.call(cards, function (card) {
        var url = card.getAttribute('data-nb-media-url');
        var status = state.current && url === state.current ? state.status : '';
        var playing = status === 'playing' || status === 'loading';
        var is_queued = !status && queued.indexOf(url) !== -1;
        card.classList.toggle('NB-media-playing', playing);
        card.classList.toggle('NB-media-loading', status === 'loading');
        card.classList.toggle('NB-media-paused', status === 'paused');
        card.classList.toggle('NB-media-queued', is_queued);
        card.classList.toggle('NB-media-can-queue', !!state.loaded && !status && !is_queued);
        var icon = card.querySelector('.NB-media-card-icon');
        var label = card.querySelector('.NB-media-card-label');
        if (icon) icon.innerHTML = playing ? NEWSBLUR_MEDIA_ICONS.pause : NEWSBLUR_MEDIA_ICONS.play;
        if (label) label.textContent = playing ? labels.pause : (status === 'paused' ? labels.resume : labels.play);
    });
}

try {
    newsblurPrepareMedia();
} catch (e) {
    console.log(['Media cards failed', e]);
}

loadImages();
newsblurMarkLeadImage();
fitVideos();

Zepto(function($) {
      attachFastClick();
});

// storyDetailView.js starts motion only after the native paint/readiness gate opens.
var newsblurMotionSeen = new WeakSet();
var newsblurMotionStates = new Map();
var newsblurMotionRecords = new WeakMap();
var newsblurMotionObserver;
var newsblurMotionMutationObserver;
var newsblurMotionReady = false;
var newsblurReduceMotion = false;
function newsblurRefreshStoryMotion() {
    if (newsblurMotionReady) newsblurAnimateStoryEntrance();
}
function newsblurAnimateStoryEntrance(reduceMotion) {
    if (document.body && document.body.classList.contains('NB-duo-paged')) return;
    if (typeof reduceMotion === 'boolean') newsblurReduceMotion = reduceMotion;
    newsblurMotionReady = true;
    function animate(element, index) {
        var record = newsblurMotionRecords.get(element);
        if (!record || record.element !== element || element.isConnected === false) return;
        record.presented = true;
        if (!element.animate) return;
        var frames = [
            { opacity: record.changed ? .6 : 0, transform: record.changed ? 'translateY(3px)' : 'translateY(10px)' },
            { opacity: 1, transform: 'translateY(-.5px)', offset: .8 },
            { opacity: 1, transform: 'translateY(0)' }
        ];
        if (newsblurReduceMotion || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            frames.forEach(function(frame) { delete frame.transform; });
        }
        element.animate(frames, { duration: record.changed ? 220 : 320, delay: record.changed ? 0 : Math.min(index * 25, 150),
            easing: 'cubic-bezier(.2,.75,.3,1)', fill: 'backwards' });
    }
    if (!newsblurMotionObserver && window.IntersectionObserver) {
        newsblurMotionObserver = new IntersectionObserver(function(entries) {
            var index = 0;
            entries.sort(function(a, b) {
                return a.boundingClientRect.top - b.boundingClientRect.top || a.boundingClientRect.left - b.boundingClientRect.left;
            }).forEach(function(entry) {
                if (!entry.isIntersecting) return;
                newsblurMotionObserver.unobserve(entry.target);
                animate(entry.target, index++);
            });
        });
    }
    if (!newsblurMotionMutationObserver && window.MutationObserver) {
        var scheduled = false;
        newsblurMotionMutationObserver = new MutationObserver(function() {
            if (scheduled) return;
            scheduled = true;
            requestAnimationFrame(function() { scheduled = false; newsblurRefreshStoryMotion(); });
        });
        newsblurMotionMutationObserver.observe(document.body, { childList: true, subtree: true,
            attributes: true, attributeFilter: ['class', 'style'] });
    }
    var elements = document.querySelectorAll('.NB-story-title, .NB-story-date, #NB-story-author, #NB-timeless-story-bar, #NB-story, ' +
        '.NB-share-button, .NB-story-shares, .NB-story-comment, .NB-story-comment-reply, ' +
        '.NB-story-comments-friends-header, .NB-story-comments-public-header, ' +
        '.NB-story-cluster-detail-header, .NB-story-cluster-detail-item');
    var positions = new Map();
    var pending = Array.prototype.filter.call(elements, function(element) {
        // storyDetailView.js preserves identity when native refreshSideOptions/refreshComments replaces innerHTML.
        var classes = (element.className || '').split(/\s+/);
        var action = classes.find(function(name) { return /^NB-(read|train|share-share|save|ask-ai|listen)-button$/.test(name); });
        var scope = [];
        for (var parent = element.parentElement; parent; parent = parent.parentElement) {
            if (parent.id && scope[scope.length - 1] !== parent.id) scope.push(parent.id);
        }
        var base = scope.reverse().join('/') + '/' + (element.id || action || classes[0]) + '/' + (element.getAttribute('href') || '');
        var position = positions.get(base) || 0;
        positions.set(base, position + 1);
        if (newsblurMotionSeen.has(element) || !element.getClientRects().length) return false;
        newsblurMotionSeen.add(element);
        var key = base + '/' + position;
        var signature = element.className + '|' + element.innerHTML;
        var previous = newsblurMotionStates.get(key);
        if (previous && previous.signature === signature && previous.presented) return false;
        if (previous && newsblurMotionObserver) newsblurMotionObserver.unobserve(previous.element);
        var record = { signature: signature, element: element, presented: false, changed: !!(previous && previous.presented) };
        newsblurMotionStates.set(key, record);
        newsblurMotionRecords.set(element, record);
        return true;
    });
    var groups = new Map();
    pending.forEach(function(element) {
        // storyDetailView.js lets a newly inserted comment carry its replies, avoiding nested double motion.
        for (var parent = element.parentElement; parent; parent = parent.parentElement) {
            if (pending.indexOf(parent) !== -1) {
                newsblurMotionRecords.get(element).presented = true;
                return;
            }
        }
        var bounds = element.getBoundingClientRect();
        if (newsblurMotionObserver && (bounds.top >= window.innerHeight || bounds.bottom <= 0)) {
            newsblurMotionObserver.observe(element);
            return;
        }
        var index = groups.get(element.parentElement) || 0;
        groups.set(element.parentElement, index + 1);
        animate(element, index);
    });
}

// storyDetailView.js adds feedback to existing actions without delaying their native bridge.
$('.NB-save-button, .NB-button').live('click', function () {
    if (!this.animate || newsblurReduceMotion || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    this.animate([{ transform: 'scale(.86)' }, { transform: 'scale(1.12)', offset: .65 }, { transform: 'scale(1)' }],
        { duration: 320, easing: 'ease-out' });
});

// ============================================================================
// iPhone Duo 2-up Paginated Book Mode (DuoPagedReaderViewController.swift)
// ============================================================================

var newsblurDuoPaginationConfig = null;
var newsblurDuoPaginationTimer = null;
var newsblurDuoPaginationObserved = false;
var newsblurDuoCurrentOffsetX = 0;

// storyDetailView.js keeps Duo pagination constants in a hoisted lazy accessor so
// pagination helpers remain callable even if an optional upstream script fails to load.
function newsblurDuoConsts() {
    if (!window._newsblurDuoConsts) {
        window._newsblurDuoConsts = {
            nonWhitespaceRe: /[^\s\u00a0\u200b\ufeff]/,
            mediaSelector: 'img, video, iframe, svg, canvas, hr, table, .NB-button, .NB-media-card, .NB-duo-page-feed-bar, .NB-story-audio-player',
            blockSelector: 'p, h1, h2, h3, h4, h5, h6, li, blockquote, pre, figure, div, section, article, aside, header, footer, dl, dt, dd, ul, ol',
            skipTextTags: { SCRIPT: true, STYLE: true, NOSCRIPT: true, TEMPLATE: true },
            blockOrMediaTags: {
                ADDRESS: true, ARTICLE: true, ASIDE: true, BLOCKQUOTE: true, CANVAS: true,
                DD: true, DIV: true, DL: true, DT: true, FIELDSET: true, FIGCAPTION: true,
                FIGURE: true, FOOTER: true, FORM: true, H1: true, H2: true, H3: true,
                H4: true, H5: true, H6: true, HEADER: true, HR: true, IFRAME: true,
                IMG: true, LI: true, MAIN: true, NAV: true, NOSCRIPT: true, OL: true,
                P: true, PICTURE: true, PRE: true, SECTION: true, TABLE: true, UL: true,
                VIDEO: true
            }
        };
    }
    return window._newsblurDuoConsts;
}

function newsblurSetDuoPageOffset(offsetX) {
    var clamped = (typeof offsetX === 'number' && isFinite(offsetX) && offsetX > 0) ? offsetX : 0;
    newsblurDuoCurrentOffsetX = clamped;
    document.documentElement.style.setProperty('--nb-page-offset-x', (-clamped) + 'px');
    if (window.scrollX !== 0 || window.scrollY !== 0) {
        window.scrollTo(0, 0);
    }
}

function newsblurDuoMeasureWordCount() {
    var story = document.getElementById('NB-story');
    if (!story) return 0;
    var text = (story.textContent || '').trim();
    if (!text) return 0;
    return text.split(/\s+/).length;
}

function newsblurDuoIsElementVisible(el, stopAt, cache) {
    if (!el || el.nodeType !== 1) return false;
    if (cache && cache.has(el)) return cache.get(el);
    var trail = [];
    var cur = el;
    var visible = true;
    while (cur && cur.nodeType === 1) {
        if (cache && cache.has(cur)) {
            visible = cache.get(cur);
            break;
        }
        trail.push(cur);
        if (newsblurDuoConsts().skipTextTags[cur.tagName] || cur.id === 'NB-duo-paged-end-sentinel') {
            visible = false;
            break;
        }
        var cs = window.getComputedStyle(cur);
        if (!cs || cs.display === 'none' || cs.visibility === 'hidden' || cs.visibility === 'collapse' || parseFloat(cs.opacity) === 0) {
            visible = false;
            break;
        }
        if (cur === stopAt) break;
        cur = cur.parentElement;
    }
    if (cache) {
        for (var i = 0; i < trail.length; i++) {
            cache.set(trail[i], visible);
        }
    }
    return visible;
}

function newsblurDuoIsStrictlyBefore(node, stopBeforeNode) {
    if (!stopBeforeNode) return true;
    if (!node || node === stopBeforeNode) return false;
    var pos = node.compareDocumentPosition(stopBeforeNode);
    return !!(pos & Node.DOCUMENT_POSITION_FOLLOWING) && !(pos & Node.DOCUMENT_POSITION_CONTAINED_BY);
}

function newsblurDuoRectColumn(rect, colRectLeft, stride) {
    var x = (rect.left - colRectLeft) + Math.min(4, rect.width * 0.5);
    return Math.floor(x / stride);
}

function newsblurDuoIsBlockOrMediaNode(node) {
    if (!node || node.nodeType !== 1) return false;
    if (newsblurDuoConsts().blockOrMediaTags[node.tagName]) return true;
    if (node.tagName === 'A' && (node.classList.contains('NB-contains-image') || node.querySelector('img, video, figure, picture'))) {
        return true;
    }
    return false;
}

function newsblurDuoFindMeaningfulSibling(node, direction) {
    var cur = direction < 0 ? node.previousSibling : node.nextSibling;
    while (cur) {
        if (cur.nodeType === 8) {
            cur = direction < 0 ? cur.previousSibling : cur.nextSibling;
            continue;
        }
        if (cur.nodeType === 3) {
            if (!newsblurDuoConsts().nonWhitespaceRe.test(cur.nodeValue || '')) {
                cur = direction < 0 ? cur.previousSibling : cur.nextSibling;
                continue;
            }
            return cur;
        }
        if (cur.nodeType === 1) {
            if (cur.tagName === 'BR' ||
                cur.classList.contains('NB-duo-collapsed-br') ||
                cur.classList.contains('NB-duo-collapsed-spacer') ||
                cur.hasAttribute('data-nb-lead-copy')) {
                cur = direction < 0 ? cur.previousSibling : cur.nextSibling;
                continue;
            }
            return cur;
        }
        cur = direction < 0 ? cur.previousSibling : cur.nextSibling;
    }
    return null;
}

// storyDetailView.js collapses redundant <br> runs, <br> adjacent to block/media boundaries,
// and whitespace-only spacer blocks in Duo 2-up mode so empty markup never creates gaps or blank pages.
function newsblurCompactDuoWhitespace(columns) {
    if (!columns) return;
    var prevCollapsed = columns.querySelectorAll('.NB-duo-collapsed-br, .NB-duo-collapsed-spacer');
    for (var i = 0; i < prevCollapsed.length; i++) {
        prevCollapsed[i].classList.remove('NB-duo-collapsed-br');
        prevCollapsed[i].classList.remove('NB-duo-collapsed-spacer');
    }

    var story = document.getElementById('NB-story');
    if (story) {
        // 1. Collapse empty spacer <p> and <div> elements that hold only whitespace / &nbsp; / <br>.
        var blocks = story.querySelectorAll('p, div');
        for (var b = 0; b < blocks.length; b++) {
            var block = blocks[b];
            if (block.classList.contains('NB-media-card') || block.getAttribute('role') === 'img') continue;
            if (newsblurDuoConsts().nonWhitespaceRe.test(block.textContent || '')) continue;
            if (block.querySelector('img:not([data-nb-lead-copy]), video, iframe, svg, canvas, hr, input, button, table, audio, object, embed')) continue;
            var blockCS = window.getComputedStyle(block);
            if (blockCS && blockCS.backgroundImage && blockCS.backgroundImage !== 'none') continue;
            block.classList.add('NB-duo-collapsed-spacer');
        }

        // 2. Collapse consecutive <br> runs and any <br> run adjacent to block/media boundaries or container edges.
        var brs = story.querySelectorAll('br');
        var visited = new WeakSet();
        for (var k = 0; k < brs.length; k++) {
            var br = brs[k];
            if (visited.has(br)) continue;
            if (br.closest && br.closest('pre')) continue;
            if (br.closest && br.closest('.NB-duo-collapsed-spacer')) continue;

            var run = [br];
            visited.add(br);
            var next = br.nextSibling;
            while (next) {
                if (next.nodeType === 8 || (next.nodeType === 3 && !newsblurDuoConsts().nonWhitespaceRe.test(next.nodeValue || ''))) {
                    next = next.nextSibling;
                    continue;
                }
                if (next.nodeType === 1 && next.tagName === 'BR') {
                    run.push(next);
                    visited.add(next);
                    next = next.nextSibling;
                    continue;
                }
                if (next.nodeType === 1 && (next.classList.contains('NB-duo-collapsed-spacer') || next.hasAttribute('data-nb-lead-copy'))) {
                    next = next.nextSibling;
                    continue;
                }
                break;
            }

            var beforeRun = newsblurDuoFindMeaningfulSibling(run[0], -1);
            var afterRun = newsblurDuoFindMeaningfulSibling(run[run.length - 1], 1);
            var parentTag = br.parentElement ? br.parentElement.tagName : '';
            var atBlockEdge = (!beforeRun || !afterRun) && !!newsblurDuoConsts().blockOrMediaTags[parentTag];
            var adjacentBlockOrMedia = newsblurDuoIsBlockOrMediaNode(beforeRun) || newsblurDuoIsBlockOrMediaNode(afterRun);

            if (atBlockEdge || adjacentBlockOrMedia) {
                for (var r = 0; r < run.length; r++) {
                    run[r].classList.add('NB-duo-collapsed-br');
                }
            } else if (run.length > 1) {
                for (var r2 = 1; r2 < run.length; r2++) {
                    run[r2].classList.add('NB-duo-collapsed-br');
                }
            }
        }
    }

    // 3. Collapse whitespace-only trailing wrappers (e.g. #NB-comments-wrapper containing template indentation).
    var trailingWrappers = columns.querySelectorAll('.NB-share-wrapper, #NB-sideoptions-container, #NB-cluster-stories-container, #NB-comments-wrapper');
    for (var w = 0; w < trailingWrappers.length; w++) {
        var wrapper = trailingWrappers[w];
        if (newsblurDuoConsts().nonWhitespaceRe.test(wrapper.textContent || '')) continue;
        if (wrapper.querySelector('img, video, iframe, svg, canvas, hr, input, button, table, a, .NB-button, .NB-story-comment')) continue;
        wrapper.classList.add('NB-duo-collapsed-spacer');
    }
}

// storyDetailView.js computes the bottom-most visible painted coordinate in targetCol
// (optionally restricted to content strictly before stopBeforeNode) for adaptive image packing.
function newsblurDuoColumnContentBottom(columns, colRect, stride, targetCol, stopBeforeNode) {
    var visCache = new WeakMap();
    var maxBottom = colRect.top;
    var trailingMargin = 0;

    function recordBottom(bottom, marginBottom) {
        if (bottom > maxBottom + 0.5) {
            maxBottom = bottom;
            trailingMargin = marginBottom || 0;
        } else if (Math.abs(bottom - maxBottom) <= 0.5 && (marginBottom || 0) > trailingMargin) {
            trailingMargin = marginBottom || 0;
        }
    }

    var range = document.createRange();
    var walker = document.createTreeWalker(columns, NodeFilter.SHOW_TEXT, null, false);
    var textNode;
    while ((textNode = walker.nextNode())) {
        if (!newsblurDuoConsts().nonWhitespaceRe.test(textNode.nodeValue || '')) continue;
        if (!newsblurDuoIsStrictlyBefore(textNode, stopBeforeNode)) continue;
        var parentEl = textNode.parentElement;
        if (!parentEl || !newsblurDuoIsElementVisible(parentEl, columns, visCache)) continue;
        range.selectNodeContents(textNode);
        var textRects = range.getClientRects();
        for (var i = 0; i < textRects.length; i++) {
            var tr = textRects[i];
            if (tr.width <= 0.5 || tr.height <= 0.5) continue;
            if (newsblurDuoRectColumn(tr, colRect.left, stride) === targetCol) {
                recordBottom(tr.bottom, 0);
            }
        }
    }

    var mediaNodes = columns.querySelectorAll(newsblurDuoConsts().mediaSelector);
    for (var m = 0; m < mediaNodes.length; m++) {
        var media = mediaNodes[m];
        if (!newsblurDuoIsStrictlyBefore(media, stopBeforeNode)) continue;
        if (!newsblurDuoIsElementVisible(media, columns, visCache)) continue;
        if (media.tagName === 'IMG' && media.naturalWidth > 0 && media.naturalWidth <= 2 && media.naturalHeight > 0 && media.naturalHeight <= 2) continue;
        var mRects = media.getClientRects();
        if (!mRects || !mRects.length) {
            var mrFallback = media.getBoundingClientRect();
            mRects = [mrFallback];
        }
        var mCS = window.getComputedStyle(media);
        var mMB = mCS ? (parseFloat(mCS.marginBottom) || 0) : 0;
        for (var j = 0; j < mRects.length; j++) {
            var mr = mRects[j];
            if (mr.width <= 2 || mr.height <= 2) continue;
            if (newsblurDuoRectColumn(mr, colRect.left, stride) === targetCol) {
                recordBottom(mr.bottom, mMB);
            }
        }
    }

    var blockNodes = columns.querySelectorAll(newsblurDuoConsts().blockSelector);
    for (var b = 0; b < blockNodes.length; b++) {
        var blk = blockNodes[b];
        if (blk === columns || blk.id === 'NB-story' || blk.id === 'NB-duo-paged-end-sentinel') continue;
        if (!newsblurDuoIsStrictlyBefore(blk, stopBeforeNode)) continue;
        if (!newsblurDuoIsElementVisible(blk, columns, visCache)) continue;
        var bRects = blk.getClientRects();
        if (!bRects || !bRects.length) continue;
        var spillsPast = false;
        var targetBottom = -1;
        for (var k = 0; k < bRects.length; k++) {
            var br = bRects[k];
            if (br.width <= 0.5 || br.height <= 0.5) continue;
            var bCol = newsblurDuoRectColumn(br, colRect.left, stride);
            if (bCol > targetCol) {
                spillsPast = true;
                break;
            }
            if (bCol === targetCol && br.bottom > targetBottom) {
                targetBottom = br.bottom;
            }
        }
        if (!spillsPast && targetBottom > colRect.top) {
            var bCS = window.getComputedStyle(blk);
            var bMB = bCS ? (parseFloat(bCS.marginBottom) || 0) : 0;
            recordBottom(targetBottom, bMB);
        }
    }

    return { bottom: maxBottom, trailingMargin: trailingMargin };
}

function newsblurDuoImageWrapper(img, story) {
    if (!img || !story) return img;
    var figure = img.closest ? img.closest('figure') : null;
    if (figure && story.contains(figure) && figure !== story) {
        return figure;
    }
    var para = img.closest ? img.closest('p') : null;
    if (para && story.contains(para) && para !== story) {
        if (!newsblurDuoConsts().nonWhitespaceRe.test(para.textContent || '') && para.querySelectorAll('img:not([data-nb-lead-copy])').length === 1) {
            return para;
        }
    }
    return img;
}

function newsblurDuoOuterVerticalMargins(img, imgRect, wrapper, wrapperRect) {
    var imgCS = window.getComputedStyle(img);
    var imgMT = imgCS ? (parseFloat(imgCS.marginTop) || 0) : 0;
    var imgMB = imgCS ? (parseFloat(imgCS.marginBottom) || 0) : 0;
    if (wrapper === img) {
        return { top: imgMT, bottom: imgMB };
    }
    var wrapCS = window.getComputedStyle(wrapper);
    var wrapMT = wrapCS ? (parseFloat(wrapCS.marginTop) || 0) : 0;
    var wrapMB = wrapCS ? (parseFloat(wrapCS.marginBottom) || 0) : 0;
    var topInside = Math.max(0, imgRect.top - wrapperRect.top);
    var bottomInside = Math.max(0, wrapperRect.bottom - imgRect.bottom);
    return {
        top: topInside > 0.5 ? wrapMT : Math.max(wrapMT, imgMT),
        bottom: bottomInside > 0.5 ? wrapMB : Math.max(wrapMB, imgMB)
    };
}

function newsblurResetDuoPackedImages(root) {
    var scope = root || document;
    var packed = scope.querySelectorAll('img[data-nb-duo-packed]');
    for (var i = 0; i < packed.length; i++) {
        packed[i].style.removeProperty('max-height');
        packed[i].removeAttribute('data-nb-duo-packed');
    }
}

// storyDetailView.js adaptively shrinks images modestly (preserving exact aspect ratio)
// when doing so pulls an image up from the top of the next column into generous remaining
// space at the bottom of the previous column, or fits a consecutive pair together cleanly.
function newsblurPackDuoImages(columns, pageWidth, pageHeight, stride) {
    if (!columns || stride <= 0) return;
    newsblurResetDuoPackedImages(columns);

    var story = document.getElementById('NB-story');
    if (!story) return;

    var colRect = columns.getBoundingClientRect();
    if (!colRect || colRect.height <= 0) return;

    var visCache = new WeakMap();
    var imgs = story.querySelectorAll('img');
    var prevEntry = null;

    for (var i = 0; i < imgs.length; i++) {
        var img = imgs[i];
        if (img.hasAttribute('data-nb-lead-copy')) continue;
        if (img.classList && img.classList.contains('NB-score-icon')) continue;
        if (!newsblurDuoIsElementVisible(img, columns, visCache)) continue;
        if (img.naturalWidth > 0 && img.naturalWidth <= 2 && img.naturalHeight > 0 && img.naturalHeight <= 2) continue;

        var imgRect = img.getBoundingClientRect();
        var origH = imgRect.height;
        if (origH < 110 || imgRect.width < 40) continue;

        var wrapper = newsblurDuoImageWrapper(img, story);
        var wrapperRect = wrapper === img ? imgRect : wrapper.getBoundingClientRect();
        var extraChrome = Math.max(0, wrapperRect.height - imgRect.height);
        var outerMargins = newsblurDuoOuterVerticalMargins(img, imgRect, wrapper, wrapperRect);
        var colIdx = newsblurDuoRectColumn(imgRect, colRect.left, stride);

        var curEntry = { img: img, wrapper: wrapper, origH: origH };

        if (colIdx >= 1) {
            var nearTop = (imgRect.top - colRect.top <= 64) || (wrapperRect.top - colRect.top <= 64);
            if (!nearTop) {
                var curColAbove = newsblurDuoColumnContentBottom(columns, colRect, stride, colIdx, wrapper);
                nearTop = curColAbove.bottom <= colRect.top + 1;
            }

            if (nearTop) {
                var prevColInfo = newsblurDuoColumnContentBottom(columns, colRect, stride, colIdx - 1, wrapper);
                var prevBottom = prevColInfo.bottom;
                if (prevBottom > colRect.top) {
                    var singleMarginChrome = Math.max(prevColInfo.trailingMargin, outerMargins.top) + outerMargins.bottom;
                    var available = (colRect.bottom - prevBottom) - extraChrome - singleMarginChrome - 6;
                    var pulledUp = false;

                    // Single-image pull-up: shrink at most ~38% (keeping >= 110px tall) and verify it actually moves up.
                    if (available >= 110 && available < origH && available >= origH * 0.62) {
                        var tryHeight = Math.floor(available);
                        img.style.setProperty('max-height', tryHeight + 'px', 'important');
                        img.setAttribute('data-nb-duo-packed', '1');
                        var newCol = newsblurDuoRectColumn(img.getBoundingClientRect(), colRect.left, stride);

                        if (newCol >= colIdx && (available - 16) >= Math.max(110, origH * 0.60)) {
                            img.style.setProperty('max-height', Math.floor(available - 16) + 'px', 'important');
                            newCol = newsblurDuoRectColumn(img.getBoundingClientRect(), colRect.left, stride);
                        }

                        if (newCol < colIdx) {
                            pulledUp = true;
                        } else {
                            img.style.removeProperty('max-height');
                            img.removeAttribute('data-nb-duo-packed');
                        }
                    }

                    // Consecutive pair-fit: if single-image pull-up did not fit and the previous image sits
                    // at the bottom of colIdx - 1, scale both uniformly (>= 68% of original) to share colIdx - 1.
                    if (!pulledUp && prevEntry) {
                        var prevImg = prevEntry.img;
                        var prevWrapper = prevEntry.wrapper;
                        var prevOrigH = prevEntry.origH;
                        var prevRect = prevImg.getBoundingClientRect();
                        var prevWrapperRect = prevWrapper === prevImg ? prevRect : prevWrapper.getBoundingClientRect();
                        var prevCol = newsblurDuoRectColumn(prevRect, colRect.left, stride);

                        if (prevCol === colIdx - 1 && prevRect.bottom >= prevBottom - 40 && prevOrigH >= 130) {
                            var beforePrevInfo = newsblurDuoColumnContentBottom(columns, colRect, stride, colIdx - 1, prevWrapper);
                            var contentBottomBeforePrev = beforePrevInfo.bottom > colRect.top ? beforePrevInfo.bottom : colRect.top;
                            var prevExtraChrome = Math.max(0, prevWrapperRect.height - prevRect.height);
                            var prevOuterMargins = newsblurDuoOuterVerticalMargins(prevImg, prevRect, prevWrapper, prevWrapperRect);
                            var betweenHeight = Math.max(0, prevBottom - prevWrapperRect.bottom);
                            var pairTopGap = Math.max(beforePrevInfo.trailingMargin, prevOuterMargins.top);
                            var pairMidGap = Math.max(prevOuterMargins.bottom, outerMargins.top);
                            var pairChrome = prevExtraChrome + extraChrome + betweenHeight + pairTopGap + pairMidGap + outerMargins.bottom;
                            var spaceForPair = (colRect.bottom - contentBottomBeforePrev) - pairChrome - 8;
                            var scale = spaceForPair / (prevOrigH + origH);

                            if (scale >= 0.68 && scale < 0.99 && (prevOrigH * scale) >= 110 && (origH * scale) >= 110) {
                                var prevPriorMaxH = prevImg.style.getPropertyValue('max-height');
                                var prevPriorPriority = prevImg.style.getPropertyPriority('max-height');
                                var prevPriorPacked = prevImg.getAttribute('data-nb-duo-packed');

                                prevImg.style.setProperty('max-height', Math.floor(prevOrigH * scale) + 'px', 'important');
                                prevImg.setAttribute('data-nb-duo-packed', '1');
                                img.style.setProperty('max-height', Math.floor(origH * scale) + 'px', 'important');
                                img.setAttribute('data-nb-duo-packed', '1');

                                var packedPrevCol = newsblurDuoRectColumn(prevImg.getBoundingClientRect(), colRect.left, stride);
                                var packedCurCol = newsblurDuoRectColumn(img.getBoundingClientRect(), colRect.left, stride);

                                if (packedPrevCol !== colIdx - 1 || packedCurCol !== colIdx - 1) {
                                    if (prevPriorMaxH) {
                                        prevImg.style.setProperty('max-height', prevPriorMaxH, prevPriorPriority);
                                    } else {
                                        prevImg.style.removeProperty('max-height');
                                    }
                                    if (prevPriorPacked !== null) {
                                        prevImg.setAttribute('data-nb-duo-packed', prevPriorPacked);
                                    } else {
                                        prevImg.removeAttribute('data-nb-duo-packed');
                                    }
                                    img.style.removeProperty('max-height');
                                    img.removeAttribute('data-nb-duo-packed');
                                }
                            }
                        }
                    }
                }
            }
        }

        prevEntry = curEntry;
    }
}

// storyDetailView.js measures exact CSS multi-column page count strictly from visible painted
// text and media rects relative to #NB-line-spacing's own left edge (transform-invariant).
function newsblurMeasureDuoPages() {
    if (!document.body || !document.body.classList.contains('NB-duo-paged')) {
        return { pageCount: 1, wordCount: newsblurDuoMeasureWordCount() };
    }
    if (window.scrollX !== 0 || window.scrollY !== 0) {
        window.scrollTo(0, 0);
    }
    if (document.documentElement.scrollTop !== 0) document.documentElement.scrollTop = 0;
    if (document.body.scrollTop !== 0) document.body.scrollTop = 0;
    var columns = document.getElementById('NB-line-spacing');
    if (!columns) {
        return { pageCount: 1, wordCount: newsblurDuoMeasureWordCount() };
    }

    var cs = window.getComputedStyle(document.documentElement);
    var pageWidth = (newsblurDuoPaginationConfig && newsblurDuoPaginationConfig.pageWidth) ||
        parseFloat(cs.getPropertyValue('--nb-page-width')) || 360;
    var pageHeight = (newsblurDuoPaginationConfig && newsblurDuoPaginationConfig.pageHeight) ||
        parseFloat(cs.getPropertyValue('--nb-page-height')) || 640;
    var pageGap = (newsblurDuoPaginationConfig && newsblurDuoPaginationConfig.pageGap) ||
        parseFloat(cs.getPropertyValue('--nb-page-gap')) || 48;
    var stride = pageWidth + pageGap;
    if (stride <= 0) {
        return { pageCount: 1, wordCount: newsblurDuoMeasureWordCount() };
    }

    newsblurCompactDuoWhitespace(columns);
    newsblurPackDuoImages(columns, pageWidth, pageHeight, stride);

    var colRect = columns.getBoundingClientRect();
    var visCache = new WeakMap();
    var maxRight = 0;

    // 1. Walk all visible non-whitespace text nodes inside #NB-line-spacing.
    var range = document.createRange();
    var walker = document.createTreeWalker(columns, NodeFilter.SHOW_TEXT, null, false);
    var textNode;
    while ((textNode = walker.nextNode())) {
        if (!newsblurDuoConsts().nonWhitespaceRe.test(textNode.nodeValue || '')) continue;
        var parentEl = textNode.parentElement;
        if (!parentEl || !newsblurDuoIsElementVisible(parentEl, columns, visCache)) continue;
        range.selectNodeContents(textNode);
        var textRects = range.getClientRects();
        for (var i = 0; i < textRects.length; i++) {
            var tr = textRects[i];
            if (tr.width > 0.5 && tr.height > 0.5) {
                maxRight = Math.max(maxRight, tr.right - colRect.left);
            }
        }
    }

    // 2. Walk visible replaced / non-text visual elements inside #NB-line-spacing.
    var visualNodes = columns.querySelectorAll(newsblurDuoConsts().mediaSelector);
    for (var v = 0; v < visualNodes.length; v++) {
        var el = visualNodes[v];
        if (!newsblurDuoIsElementVisible(el, columns, visCache)) continue;
        if (el.tagName === 'IMG' && el.naturalWidth > 0 && el.naturalWidth <= 2 && el.naturalHeight > 0 && el.naturalHeight <= 2) continue;
        var rects = el.getClientRects();
        if (!rects || !rects.length) {
            rects = [el.getBoundingClientRect()];
        }
        for (var r = 0; r < rects.length; r++) {
            var vr = rects[r];
            if (vr.width > 2 && vr.height > 2) {
                maxRight = Math.max(maxRight, vr.right - colRect.left);
            }
        }
    }

    // Subtract a 2px epsilon to avoid subpixel rounding creating a ghost empty trailing page.
    var pageCount = maxRight > 0 ? Math.max(1, Math.ceil((maxRight - 2) / stride)) : 1;

    var payload = {
        pageCount: pageCount,
        wordCount: newsblurDuoMeasureWordCount(),
        loadID: (document.querySelector('meta[name="newsblur-story-load"]') || {}).content || ''
    };
    var bridge = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.newsblurDuoPagination;
    if (bridge) {
        try { bridge.postMessage(payload); } catch (e) {}
    }
    return payload;
}

function newsblurScheduleDuoPaginationMeasure(delayMs) {
    if (newsblurDuoPaginationTimer) {
        clearTimeout(newsblurDuoPaginationTimer);
    }
    newsblurDuoPaginationTimer = setTimeout(function() {
        newsblurDuoPaginationTimer = null;
        requestAnimationFrame(function() {
            newsblurMeasureDuoPages();
        });
    }, typeof delayMs === 'number' ? delayMs : 40);
}

function newsblurApplyDuoPagination(pageWidth, pageHeight, pageGap) {
    if (!pageWidth || !pageHeight) return { pageCount: 1, wordCount: 0 };
    newsblurDuoPaginationConfig = { pageWidth: pageWidth, pageHeight: pageHeight, pageGap: pageGap };
    var root = document.documentElement;
    root.classList.add('NB-duo-paged-root');
    root.style.setProperty('--nb-page-width', pageWidth + 'px');
    root.style.setProperty('--nb-page-height', pageHeight + 'px');
    root.style.setProperty('--nb-page-gap', pageGap + 'px');
    if (document.body) {
        document.body.classList.add('NB-duo-paged');
    }
    var columns = document.getElementById('NB-line-spacing');
    if (columns && !document.getElementById('NB-duo-paged-end-sentinel')) {
        var sentinel = document.createElement('span');
        sentinel.id = 'NB-duo-paged-end-sentinel';
        columns.appendChild(sentinel);
    }
    if (!newsblurDuoPaginationObserved) {
        newsblurDuoPaginationObserved = true;
        var imgs = document.querySelectorAll('.NB-story img');
        for (var i = 0; i < imgs.length; i++) {
            if (!imgs[i].complete) {
                imgs[i].addEventListener('load', function() { newsblurScheduleDuoPaginationMeasure(60); }, { once: true });
                imgs[i].addEventListener('error', function() { newsblurScheduleDuoPaginationMeasure(60); }, { once: true });
            }
        }
        if (document.fonts && document.fonts.ready) {
            document.fonts.ready.then(function() { newsblurScheduleDuoPaginationMeasure(20); });
        }
    }
    newsblurSetDuoPageOffset(newsblurDuoCurrentOffsetX);
    var measured = newsblurMeasureDuoPages();
    newsblurScheduleDuoPaginationMeasure(80);
    return measured;
}

function newsblurClearDuoPagination() {
    newsblurDuoPaginationConfig = null;
    newsblurDuoCurrentOffsetX = 0;
    if (newsblurDuoPaginationTimer) {
        clearTimeout(newsblurDuoPaginationTimer);
        newsblurDuoPaginationTimer = null;
    }
    var columns = document.getElementById('NB-line-spacing');
    if (columns) {
        var collapsed = columns.querySelectorAll('.NB-duo-collapsed-br, .NB-duo-collapsed-spacer');
        for (var i = 0; i < collapsed.length; i++) {
            collapsed[i].classList.remove('NB-duo-collapsed-br');
            collapsed[i].classList.remove('NB-duo-collapsed-spacer');
        }
        newsblurResetDuoPackedImages(columns);
    }
    var root = document.documentElement;
    root.classList.remove('NB-duo-paged-root');
    root.style.removeProperty('--nb-page-width');
    root.style.removeProperty('--nb-page-height');
    root.style.removeProperty('--nb-page-gap');
    root.style.removeProperty('--nb-page-offset-x');
    if (document.body) {
        document.body.classList.remove('NB-duo-paged');
        document.body.style.width = '';
    }
}

if (document.body && document.body.classList.contains('NB-duo-paged')) {
    var initCS = window.getComputedStyle(document.documentElement);
    var initW = parseFloat(initCS.getPropertyValue('--nb-page-width'));
    var initH = parseFloat(initCS.getPropertyValue('--nb-page-height'));
    var initG = parseFloat(initCS.getPropertyValue('--nb-page-gap'));
    if (initW > 0 && initH > 0) {
        newsblurApplyDuoPagination(initW, initH, initG || 48);
    }
}
