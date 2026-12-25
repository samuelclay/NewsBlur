/* manual.js - Sidebar search filtering, folded questions and click-to-zoom full-screen screenshot lightbox
 * for public manual pages (templates/static/manual_base.xhtml, templates/static/features.xhtml). */

$(document).ready(function () {
    // manual.js: the sidebar scrolls on its own, so bring the current page's link into view inside it.
    var $side = $('.NB-manual-side-pages');
    var $current = $side.find('[aria-current="page"]');
    if ($current.length) {
        var current_top = $current[0].getBoundingClientRect().top - $side[0].getBoundingClientRect().top;
        if (current_top > $side[0].clientHeight - 80) {
            $side[0].scrollTop = current_top - $side[0].clientHeight / 2;
        }
    }

    // manual.js: a link to a folded question (templates/static/faq.xhtml) opens it.
    var open_linked_question = function () {
        var question = document.getElementById(window.location.hash.slice(1));
        if (question && question.tagName === 'DETAILS' && !question.open) {
            question.open = true;
            question.scrollIntoView();
        }
    };
    open_linked_question();
    $(window).on('hashchange', open_linked_question);

    var $input = $('.NB-manual-search-input');
    if ($input.length) {
        var $links = $('.NB-manual-side-link');
        var $groups = $('.NB-manual-side-group');

        var filter_links = function () {
            var query = $.trim($input.val()).toLowerCase();

            $links.each(function () {
                var $link = $(this);
                var matches = !query || $link.text().toLowerCase().indexOf(query) !== -1;
                $link.toggleClass('NB-manual-side-miss', !matches);
            });

            $groups.each(function () {
                var $group = $(this);
                var has_match = $group.find('.NB-manual-side-link').not('.NB-manual-side-miss').length > 0;
                $group.toggleClass('NB-manual-side-empty', !has_match);
                // manual.js: a collapsed group opens while it holds a match, so the match is visible.
                if (query && has_match && $group.is('details')) {
                    $group.attr('open', 'open');
                }
            });
        };

        $input.on('input', filter_links);

        $input.on('keydown', function (e) {
            if (e.which !== 13) return;
            var $first = $links.not('.NB-manual-side-miss').first();
            if ($.trim($input.val()) && $first.length) {
                window.location.href = $first.attr('href');
            }
        });
    }

    // manual.js: click-to-zoom full-screen screenshot lightbox on every manual page (.NB-manual-step-shot, .NB-manual-shot).
    var $shots = $('.NB-manual-step-shot, img.NB-manual-shot');
    if (!$shots.length) return;

    var $lightbox = null;
    var last_focus = null;

    function ensure_lightbox() {
        if ($lightbox && $lightbox.length) return $lightbox;
        $lightbox = $(
            '<div class="NB-manual-lightbox" role="dialog" aria-modal="true" hidden>' +
                '<div class="NB-manual-lightbox-backdrop"></div>' +
                '<button type="button" class="NB-manual-lightbox-close">&times;</button>' +
                '<div class="NB-manual-lightbox-stage">' +
                    '<img class="NB-manual-lightbox-img" src="" alt="" />' +
                    '<div class="NB-manual-lightbox-caption"></div>' +
                '</div>' +
            '</div>'
        ).appendTo(document.body);
        $lightbox.attr('aria-label', gettext('Full screenshot preview'));
        $lightbox.find('.NB-manual-lightbox-close').attr('aria-label', gettext('Close preview'));
        $lightbox.on('click', function () {
            close_lightbox();
        });
        return $lightbox;
    }

    function active_shot_info($target) {
        var $wrap = $target.hasClass('NB-manual-step-shot') ? $target : $target.closest('.NB-manual-step-shot');
        var $light_img = $wrap.length
            ? $wrap.find('img[data-nb-themed-shot="light"], img:not(.NB-themed-shot-dark)').first()
            : $target;
        var $dark_img = $wrap.length ? $wrap.find('img.NB-themed-shot-dark').first() : $();
        var is_dark = document.body.classList.contains('NB-dark');
        var src = '';
        if (is_dark) {
            src = ($dark_img.length && ($dark_img.attr('src') || $dark_img.attr('data-nb-dark-src'))) || '';
            if (!src && $light_img.length && window.NB_THEMED_SCREENSHOTS && window.NB_THEMED_SCREENSHOTS.dark_for) {
                src = window.NB_THEMED_SCREENSHOTS.dark_for($light_img.attr('src') || '') || '';
            }
        }
        if (!src && $light_img.length) {
            src = $light_img[0].currentSrc || $light_img.attr('src') || '';
        }
        var heading = $wrap.length ? $.trim($wrap.closest('.NB-manual-step').find('h3').first().text()) : '';
        var alt = ($light_img.length && $light_img.attr('alt')) || heading || '';
        return { src: src, caption: heading || alt, alt: alt };
    }

    function open_lightbox($target) {
        var info = active_shot_info($target);
        if (!info.src) return;
        last_focus = document.activeElement;
        var $lb = ensure_lightbox();
        $lb.find('.NB-manual-lightbox-img').attr({ src: info.src, alt: info.alt || gettext('NewsBlur screenshot') });
        $lb.find('.NB-manual-lightbox-caption').text(info.caption || '').toggle(!!info.caption);
        $lb[0].hidden = false;
        document.body.classList.add('NB-manual-lightbox-open');
        requestAnimationFrame(function () {
            $lb.addClass('NB-open');
            $lb.find('.NB-manual-lightbox-close').trigger('focus');
        });
    }

    function close_lightbox() {
        if (!$lightbox || !$lightbox.length || $lightbox[0].hidden) return false;
        $lightbox.removeClass('NB-open');
        document.body.classList.remove('NB-manual-lightbox-open');
        setTimeout(function () {
            if ($lightbox && !$lightbox.hasClass('NB-open')) {
                $lightbox[0].hidden = true;
            }
        }, 180);
        if (last_focus && typeof last_focus.focus === 'function') {
            last_focus.focus();
            last_focus = null;
        }
        return true;
    }

    $shots.each(function () {
        var $el = $(this);
        if ($el.is('img') && $el.closest('.NB-manual-step-shot').length) return;
        $el.addClass('NB-manual-zoomable');
        if (!$el.attr('tabindex')) $el.attr('tabindex', '0');
        if (!$el.attr('role')) $el.attr('role', 'button');
        var heading = $.trim($el.closest('.NB-manual-step').find('h3').first().text());
        if (!$el.attr('aria-label')) {
            $el.attr('aria-label', heading ?
                interpolate(gettext('Enlarge screenshot: %(heading)s'), { heading: heading }, true) :
                gettext('Enlarge screenshot'));
        }
    });

    $(document).on('click', '.NB-manual-zoomable', function (e) {
        e.preventDefault();
        open_lightbox($(this));
    });

    $(document).on('keydown', '.NB-manual-zoomable', function (e) {
        if (e.which !== 13 && e.which !== 32) return;
        e.preventDefault();
        open_lightbox($(this));
    });

    $(document).on('keydown', function (e) {
        if (e.which === 27) close_lightbox();
    });
});
