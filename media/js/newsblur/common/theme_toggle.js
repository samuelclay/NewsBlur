/* theme_toggle.js - Dark mode toggle and Light/Dark screenshot cross-fading for landing and static pages */

(function () {
    // theme_toggle.js: filename -> dark counterpart inside media/img/features/ or media/img/welcome/.
    // Every matching <img> on /welcome and /features/* manual pages upgrades to a stacked cross-fade pair.
    var DARK_FEATURE_SCREENSHOTS = {
        'android-ask-ai.webp': 'android-ask-ai-dark.webp',
        'android-discover.png': 'android-discover-dark.webp',
        'android-story-list.png': 'android-story-list-dark.webp',
        'android-tablet.png': 'android-tablet-dark.webp',
        'api-oauth-consent.webp': 'api-oauth-consent-dark.webp',
        'apps-android.webp': 'apps-android-dark.webp',
        'apps-ipad.webp': 'apps-ipad-dark.webp',
        'apps-mac.webp': 'apps-mac-dark.webp',
        'apps-mobile-web.webp': 'apps-mobile-web-dark.webp',
        'archive-backfill.webp': 'archive-backfill-dark.webp',
        'archive-classifier-notify.webp': 'archive-classifier-notify-dark.webp',
        'archive-date-filter.webp': 'archive-date-filter-dark.webp',
        'archive-mark-read.webp': 'archive-mark-read-dark.webp',
        'archive-related.webp': 'archive-related-dark.webp',
        'ask-ai-followup.webp': 'ask-ai-followup-dark.webp',
        'ask-ai-menu.webp': 'ask-ai-menu-dark.webp',
        'ask-ai-models.png': 'ask-ai-models-dark.webp',
        'blurblog.png': 'blurblog-dark.webp',
        'changes.png': 'changes-dark.webp',
        'clustering.png': 'clustering-dark.webp',
        'daily-briefing-editorial.webp': 'daily-briefing-editorial-dark.webp',
        'daily-briefing-email.webp': 'daily-briefing-email-dark.webp',
        'daily-briefing-sections.webp': 'daily-briefing-sections-dark.webp',
        'daily-briefing-setup.webp': 'daily-briefing-setup-dark.webp',
        'daily-briefing-summary.png': 'daily-briefing-summary-dark.webp',
        'discover-categories.webp': 'discover-categories-dark.webp',
        'discover-describe.webp': 'discover-describe-dark.webp',
        'discover-related.webp': 'discover-related-dark.webp',
        'discover-search.webp': 'discover-search-dark.webp',
        'hero-ios-light.webp': 'hero-ios-dark.webp',
        'hero-web-light.webp': 'hero-web-dark.webp',
        'import-phones.webp': 'import-phones-dark.webp',
        'import-upload.webp': 'import-upload-dark.webp',
        'ios-ask-ai.webp': 'ios-ask-ai-dark.webp',
        'ios-discover.webp': 'ios-discover-dark.webp',
        'ios-ipad-magazine.png': 'ios-ipad-magazine-dark.webp',
        'ios-reader.png': 'ios-reader-dark.webp',
        'ios-story-list.png': 'ios-story-list-dark.webp',
        'layouts.png': 'layouts-dark.webp',
        'listen-podcast-card.webp': 'listen-podcast-card-dark.webp',
        'listen-voices.webp': 'listen-voices-dark.webp',
        'mobile-web.jpg': 'mobile-web-dark.webp',
        'newsletters-feed.webp': 'newsletters-feed-dark.webp',
        'original.png': 'original-dark.webp',
        'premium-notifications.webp': 'premium-notifications-dark.webp',
        'premium-river-of-news.webp': 'premium-river-of-news-dark.webp',
        'pro-fetch-frequency.webp': 'pro-fetch-frequency-dark.webp',
        'pro-regex.webp': 'pro-regex-dark.webp',
        'reddit-x-add-site.webp': 'reddit-x-add-site-dark.webp',
        'reddit-x-reader.webp': 'reddit-x-reader-dark.webp',
        'reddit-x-x-profile.webp': 'reddit-x-x-profile-dark.webp',
        'reorganize-choose-folder.webp': 'reorganize-choose-folder-dark.webp',
        'reorganize-final-preview.webp': 'reorganize-final-preview-dark.webp',
        'reorganize-review.webp': 'reorganize-review-dark.webp',
        'reorganize-setup.webp': 'reorganize-setup-dark.webp',
        'saved-stories-highlight.webp': 'saved-stories-highlight-dark.webp',
        'saved-stories-quote.webp': 'saved-stories-quote-dark.webp',
        'saved-stories-tags.webp': 'saved-stories-tags-dark.webp',
        'search.jpg': 'search-dark.webp',
        'shortcuts.png': 'shortcuts-dark.webp',
        'story-clustering-options.webp': 'story-clustering-options-dark.webp',
        'story-clustering-preferences.webp': 'story-clustering-preferences-dark.webp',
        'story-clustering-sources.webp': 'story-clustering-sources-dark.webp',
        'story-clustering-titles.webp': 'story-clustering-titles-dark.webp',
        'text-view.png': 'text-view-dark.webp',
        'training-add-classifier.webp': 'training-add-classifier-dark.webp',
        'training-image-classifier.webp': 'training-image-classifier-dark.webp',
        'training-like-dislike-hide.webp': 'training-like-dislike-hide-dark.webp',
        'training-select-text.webp': 'training-select-text-dark.webp',
        'web-feeds-hint.webp': 'web-feeds-hint-dark.webp',
        'web-feeds-paste.webp': 'web-feeds-paste-dark.webp',
        'web-feeds-patterns.webp': 'web-feeds-patterns-dark.webp',
        'youtube-add-site.webp': 'youtube-add-site-dark.webp',
        'youtube-mini-player.webp': 'youtube-mini-player-dark.webp',
        'youtube-story.webp': 'youtube-story-dark.webp',
        'youtube-tab.webp': 'youtube-tab-dark.webp'
    };

    function dark_for(src) {
        if (!src || typeof src !== 'string') return null;
        var match = src.match(/^(.*\/img\/(?:features|welcome)\/)([^/?#]+)((?:[?#].*)?)$/);
        if (!match) return null;
        var dark_name = DARK_FEATURE_SCREENSHOTS[match[2]];
        if (!dark_name) return null;
        return match[1] + dark_name + (match[3] || '');
    }

    function upgrade_screenshot(img) {
        if (!img || img.getAttribute('data-nb-themed-shot') || img.hasAttribute('data-wvn-preview-img')) return null;
        var src = img.getAttribute('src') || '';
        var dark_src = img.getAttribute('data-dark-src') || dark_for(src);
        if (!dark_src) return null;

        var parent = img.parentNode;
        if (!parent) return null;

        var is_fill = !!(
            parent.classList && (
                parent.classList.contains('NB-themed-fill') ||
                parent.classList.contains('NB-wvp-shot-wide') ||
                parent.classList.contains('NB-wvp-phone-shell') ||
                parent.classList.contains('NB-wvf-shot') ||
                parent.classList.contains('NB-wvf8-thumb')
            )
        );

        var wrap = document.createElement('span');
        wrap.className = is_fill ? 'NB-themed-shot NB-themed-shot-fill' : 'NB-themed-shot';

        var dark_img = document.createElement('img');
        dark_img.className = (img.className ? img.className + ' ' : '') + 'NB-themed-shot-dark';
        dark_img.alt = '';
        dark_img.setAttribute('aria-hidden', 'true');
        dark_img.decoding = 'async';
        if (img.getAttribute('width')) dark_img.setAttribute('width', img.getAttribute('width'));
        if (img.getAttribute('height')) dark_img.setAttribute('height', img.getAttribute('height'));
        dark_img.setAttribute('data-nb-themed-shot', 'dark');
        dark_img.setAttribute('data-nb-dark-src', dark_src);

        img.setAttribute('data-nb-themed-shot', 'light');
        parent.insertBefore(wrap, img);
        wrap.appendChild(img);
        wrap.appendChild(dark_img);

        // Eagerly decode images near/above the fold or when already in dark mode so toggling never flashes.
        var rect = wrap.getBoundingClientRect();
        var near_top = rect.top < window.innerHeight * 1.6;
        if (document.body.classList.contains('NB-dark') || near_top) {
            dark_img.src = dark_src;
        }
        return dark_img;
    }

    var upgraded_dark_imgs = [];

    function preload_all_dark(dark_imgs) {
        var list = dark_imgs || upgraded_dark_imgs;
        if (!list || !list.length) return;
        for (var i = 0; i < list.length; i++) {
            var d = list[i];
            if (!d.getAttribute('src')) {
                d.src = d.getAttribute('data-nb-dark-src');
            }
        }
    }

    window.NB_THEMED_SCREENSHOTS = {
        map: DARK_FEATURE_SCREENSHOTS,
        dark_for: dark_for,
        preload_all: function () {
            preload_all_dark(upgraded_dark_imgs);
        },
        init: function () {
            var imgs = document.querySelectorAll('img[src*="/img/features/"], img[src*="/img/welcome/"], img[data-dark-src]');
            var dark_imgs = [];
            for (var i = 0; i < imgs.length; i++) {
                var dark_img = upgrade_screenshot(imgs[i]);
                if (dark_img) {
                    dark_imgs.push(dark_img);
                    upgraded_dark_imgs.push(dark_img);
                }
            }
            if (!dark_imgs.length) return;

            var schedule_preload = function () { preload_all_dark(dark_imgs); };
            if (window.requestIdleCallback) {
                window.requestIdleCallback(schedule_preload, { timeout: 1500 });
            } else {
                setTimeout(schedule_preload, 500);
            }

            // Guarantee preload on pointer hover/focus of any theme toggle before first click.
            $(document).one('mouseenter focusin touchstart', '.NB-theme-toggle, [data-nb-mmenu-theme]', schedule_preload);
        }
    };
})();

$(document).ready(function () {
    if (window.NB_THEMED_SCREENSHOTS) {
        window.NB_THEMED_SCREENSHOTS.init();
    }

    var $toggle = $('.NB-theme-toggle');
    if (!$toggle.length) return;

    var TTL_MS = 6 * 60 * 60 * 1000; // 6 hours

    function read_override() {
        try {
            var raw = localStorage.getItem('newsblur:theme');
            if (!raw) return null;
            var obj = JSON.parse(raw);
            if (obj && obj.theme && obj.ts && (Date.now() - obj.ts < TTL_MS)) {
                return obj.theme;
            }
            localStorage.removeItem('newsblur:theme');
        } catch (e) {
            try { localStorage.removeItem('newsblur:theme'); } catch (e2) {}
        }
        return null;
    }

    function default_theme() {
        return (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    }

    function get_theme() {
        return read_override() || default_theme();
    }

    // theme_toggle.js: a click fades between themes the way the reader does (reader_utils.js
    // switch_theme_classes). Loading the page and following the system change at once.
    function apply(theme, animate) {
        var is_dark = theme === 'dark';
        if (animate && window.NEWSBLUR && NEWSBLUR.utils && NEWSBLUR.utils.switch_theme_classes) {
            NEWSBLUR.utils.switch_theme_classes({ 'NB-dark': is_dark }, true);
        } else {
            $('body').toggleClass('NB-dark', is_dark);
        }
    }

    // Apply on load (covers static pages where reader.load_theme doesn't run)
    apply(get_theme());

    // Toggle click (whole container: icons + track)
    $toggle.on('click', function (e) {
        e.preventDefault();
        e.stopPropagation();
        // theme_toggle.js: flip the live rendered body class so a stale override can never make
        // the first click a no-op.
        var next = $('body').hasClass('NB-dark') ? 'light' : 'dark';
        if (next === 'dark' && window.NB_THEMED_SCREENSHOTS && window.NB_THEMED_SCREENSHOTS.preload_all) {
            window.NB_THEMED_SCREENSHOTS.preload_all();
        }
        try {
            localStorage.setItem('newsblur:theme', JSON.stringify({theme: next, ts: Date.now()}));
        } catch (e) {}
        apply(next, true);

        // Sync with reader if it exists (welcome page)
        if (window.NEWSBLUR && NEWSBLUR.reader && NEWSBLUR.reader.switch_theme) {
            NEWSBLUR.reader.switch_theme(next);
        }
    });

    // Listen for system theme changes when no manual override is active
    if (window.matchMedia) {
        var mq = window.matchMedia('(prefers-color-scheme: dark)');
        var on_system_change = function () {
            if (!read_override()) {
                apply(default_theme());
            }
        };
        try {
            mq.addEventListener('change', on_system_change);
        } catch (e1) {
            try { mq.addListener(on_system_change); } catch (e2) {}
        }
    }
});
