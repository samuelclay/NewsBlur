/* site_nav.js - Site-wide N2 Full-Width Editorial Curtain hover menus, mobile hamburger drawer,
 * and homepage scroll-linked header logo reveal (templates/includes/_site_nav.xhtml). */

(function ($) {
    'use strict';

    function init_curtain_menus() {
        var $nav = $('[data-nb-nav-links]');
        var $portals = $('[data-nb-nav-portals]');
        if (!$nav.length || !$portals.length) return;

        // Portal to <body> so backdrop-filter & full-width positioning sit cleanly above sticky sidebars/headers.
        $portals.appendTo('body');

        var open_timer = null;
        var close_timer = null;
        var active_key = null;

        function get_trigger(key) {
            return $nav.find('[data-nb-nav-trigger="' + key + '"]');
        }

        function get_panel(key) {
            return $portals.find('[data-nb-nav-panel="' + key + '"]');
        }

        function position_panel(key) {
            var $panel = get_panel(key);
            if (!$panel.length) return;
            var topbar = document.querySelector('[data-nb-site-nav]');
            var top_y = topbar ? Math.round(topbar.getBoundingClientRect().bottom) : 52;
            $panel.css({
                top: top_y + 'px',
                left: '0px',
                right: '0px'
            });
        }

        function open_menu(key) {
            if (window.innerWidth <= 768) return;
            if (document.body.classList.contains('NB-welcome-tryout-active') ||
                document.body.classList.contains('NB-show-reader')) {
                return;
            }
            var $panel = get_panel(key);
            if (!$panel.length) return;

            if (active_key && active_key !== key) {
                get_trigger(active_key).removeClass('NB-open').find('.NB-site-nav-trigger').attr('aria-expanded', 'false');
                get_panel(active_key).removeClass('NB-open');
            }

            position_panel(key);
            get_trigger(key).addClass('NB-open').find('.NB-site-nav-trigger').attr('aria-expanded', 'true');
            $panel.addClass('NB-open');
            active_key = key;
        }

        function close_all() {
            clearTimeout(open_timer);
            clearTimeout(close_timer);
            if (!active_key) return;
            get_trigger(active_key).removeClass('NB-open').find('.NB-site-nav-trigger').attr('aria-expanded', 'false');
            get_panel(active_key).removeClass('NB-open');
            active_key = null;
        }

        $nav.on('mouseenter', '[data-nb-nav-trigger]', function () {
            if (window.innerWidth <= 768) return;
            var key = $(this).attr('data-nb-nav-trigger');
            clearTimeout(close_timer);
            clearTimeout(open_timer);
            if (active_key) {
                open_menu(key);
            } else {
                open_timer = setTimeout(function () { open_menu(key); }, 75);
            }
        });

        $nav.on('mouseleave', '[data-nb-nav-trigger]', function () {
            clearTimeout(open_timer);
            close_timer = setTimeout(close_all, 220);
        });

        $portals.on('mouseenter', '[data-nb-nav-panel]', function () {
            clearTimeout(close_timer);
            clearTimeout(open_timer);
        });

        $portals.on('mouseleave', '[data-nb-nav-panel]', function () {
            close_timer = setTimeout(close_all, 220);
        });

        $nav.on('focusin', '[data-nb-nav-trigger]', function () {
            if (window.innerWidth <= 768) return;
            var key = $(this).attr('data-nb-nav-trigger');
            clearTimeout(close_timer);
            open_menu(key);
        });

        $(document).on('keydown', function (e) {
            if (e.key === 'Escape' && active_key) close_all();
        });

        $(document).on('click', function (e) {
            if (active_key &&
                !$(e.target).closest('[data-nb-nav-links]').length &&
                !$(e.target).closest('[data-nb-nav-portals]').length) {
                close_all();
            }
        });

        $(document).on('click', '.NB-button-tryout', close_all);

        var reposition_active = function () {
            if (active_key) position_panel(active_key);
        };
        $(window).on('resize scroll', reposition_active);
        $('.NB-body-inner').on('scroll', reposition_active);
    }

    function init_mobile_menu() {
        var $burger = $('[data-nb-mmenu-burger]');
        var $drawer = $('[data-nb-mmenu-drawer]');
        var $backdrop = $('[data-nb-mmenu-backdrop]');
        if (!$burger.length || !$drawer.length) return;

        $backdrop.appendTo('body');
        $drawer.appendTo('body');

        var is_open = false;

        function position_drawer() {
            var topbar = document.querySelector('[data-nb-site-nav]');
            var top_y = topbar ? Math.round(topbar.getBoundingClientRect().bottom) : 52;
            $drawer.css({
                top: top_y + 'px',
                maxHeight: 'calc(100dvh - ' + top_y + 'px)'
            });
            $backdrop.css({ top: top_y + 'px' });
        }

        function sync_groups(active_group_el) {
            $drawer.find('[data-nb-mmenu-group]').each(function () {
                var $g = $(this);
                var open_this = !!active_group_el && ($g[0] === active_group_el);
                $g.toggleClass('NB-open', open_this);
                $g.find('[data-nb-mmenu-toggle]').attr('aria-expanded', open_this ? 'true' : 'false');
                var body = $g.find('.NB-site-mmenu-body').get(0);
                if (body) {
                    body.setAttribute('aria-hidden', open_this ? 'false' : 'true');
                    body.inert = !open_this;
                }
            });
        }

        sync_groups(null);

        function set_open(open) {
            if (open === is_open) return;
            is_open = !!open;
            $burger.toggleClass('NB-open', is_open)
                   .attr('aria-expanded', is_open ? 'true' : 'false')
                   .attr('aria-label', is_open ? 'Close menu' : 'Open menu');
            if (is_open) {
                sync_groups(null);
                position_drawer();
                $backdrop.removeAttr('hidden');
                $drawer.removeAttr('hidden');
                window.requestAnimationFrame(function () {
                    $backdrop.addClass('NB-open');
                    $drawer.addClass('NB-open');
                });
            } else {
                $backdrop.removeClass('NB-open');
                $drawer.removeClass('NB-open');
                setTimeout(function () {
                    if (!is_open) {
                        $backdrop.attr('hidden', 'hidden');
                        $drawer.attr('hidden', 'hidden');
                        sync_groups(null);
                    }
                }, 220);
            }
        }

        $burger.on('click', function (e) {
            e.preventDefault();
            e.stopPropagation();
            set_open(!is_open);
        });

        $backdrop.on('click', function () {
            set_open(false);
        });

        $drawer.on('click', '[data-nb-mmenu-toggle]', function () {
            var $btn = $(this);
            var $group = $btn.closest('[data-nb-mmenu-group]');
            var will_open = !$group.hasClass('NB-open');
            sync_groups(will_open ? $group[0] : null);
        });

        $drawer.on('click', '[data-nb-mmenu-theme]', function () {
            $('.NB-theme-toggle').first().trigger('click');
        });

        $drawer.on('click', '[data-nb-mmenu-action="signup"]', function () {
            set_open(false);
            if (window.NEWSBLUR && NEWSBLUR.welcome && NEWSBLUR.welcome.open_auth_sheet) {
                NEWSBLUR.welcome.open_auth_sheet('signup');
            }
        });

        $drawer.on('click', '[data-nb-mmenu-action="tryout"]', function () {
            set_open(false);
            var $tryout = $('.NB-wv-hero .NB-button-tryout').first();
            if ($tryout.length) $tryout.trigger('click');
        });

        $(document).on('click', '.NB-button-tryout', function () {
            set_open(false);
        });

        $(document).on('keydown', function (e) {
            if (e.key === 'Escape' && is_open) set_open(false);
        });

        $(window).on('resize', function () {
            if (is_open) {
                if (window.innerWidth > 768) {
                    set_open(false);
                } else {
                    position_drawer();
                }
            }
        });
    }

    /* Scroll-linked header logo reveal on homepage (/): passive scroll + rAF, zero scroll-jacking.
     * As the full-size hero logo slides beneath the sticky header bottom edge, the header brand
     * smoothly scales/fades up from opacity 0, scale 0.72, translateY 10px -> opacity 1, scale 1, translateY 0. */
    function init_hero_logo_reveal() {
        if (!document.body || !document.body.classList.contains('NB-has-hero-logo')) return;
        var brand = document.querySelector('[data-nb-nav-brand]');
        var hero_logo = document.querySelector('[data-nb-hero-logo]');
        var header = document.querySelector('[data-nb-site-nav]');
        if (!brand || !hero_logo || !header) return;

        var raf_id = 0;

        function update_brand() {
            raf_id = 0;
            var header_bottom = header.getBoundingClientRect().bottom;
            var logo_rect = hero_logo.getBoundingClientRect();
            var logo_h = Math.max(1, logo_rect.height);

            // Progress 0 while hero logo top sits at or below the header bottom;
            // smoothly climbs to 1 as the hero logo passes beneath the header bottom.
            var raw = (header_bottom - logo_rect.top) / logo_h;
            var p = raw <= 0 ? 0 : (raw >= 1 ? 1 : raw);

            var scale = 0.72 + (0.28 * p);
            var ty = (1 - p) * 10;

            brand.style.setProperty('--nb-brand-progress', p.toFixed(4));
            brand.style.setProperty('--nb-brand-scale', scale.toFixed(4));
            brand.style.setProperty('--nb-brand-y', ty.toFixed(2) + 'px');

            var interactive = p > 0.35;
            brand.classList.toggle('NB-brand-interactive', interactive);
            brand.setAttribute('aria-hidden', interactive ? 'false' : 'true');
            brand.tabIndex = interactive ? 0 : -1;
        }

        function schedule() {
            if (!raf_id) {
                raf_id = window.requestAnimationFrame(update_brand);
            }
        }

        update_brand();
        window.addEventListener('scroll', schedule, { passive: true });
        window.addEventListener('resize', schedule, { passive: true });
        window.addEventListener('load', schedule);

        var body_inner = document.querySelector('.NB-body-inner');
        if (body_inner) {
            body_inner.addEventListener('scroll', schedule, { passive: true });
        }
    }

    $(document).ready(function () {
        if (document.body && document.body.classList.contains('NB-body-main')) return;
        if (!$('[data-nb-site-nav]').length) return;
        init_curtain_menus();
        init_mobile_menu();
        init_hero_logo_reveal();
    });
})(jQuery);
