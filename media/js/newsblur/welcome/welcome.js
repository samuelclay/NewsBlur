/* welcome.js - Production NewsBlur homepage controller (Tryout demo, WebGL canvas,
 * auth bottom sheet, click-to-zoom lightbox, platform switchers, styles gallery,
 * pricing tabs/matrix, testimonial arrows, and FAQ accordions). */

NEWSBLUR.Welcome = Backbone.View.extend({

    el: '.NB-body-inner',
    flags: {},

    events: {
        "click .NB-button-tryout": "show_tryout",
        "click .NB-button-login": "scroll_to_login",
        "click .NB-segment-option": "toggle_form_mode"
    },

    initialize: function () {
        this.init_webgl_background();
        this.watch_theme_changes();
        this.init_auth_sheet();
        this.init_zoom_lightbox();
        this.init_platform_switchers();
        this.init_style_showcase();
        this.init_pricing_controls();
        this.init_testimonial_controls();
        this.init_faq_controls();
        this.scroll_to_hash_section();
        NEWSBLUR.reader.$s.$layout.hide();
    },

    // =================
    // = Auth Sheet    =
    // =================

    select_form_tab: function (mode) {
        var $card = $('.NB-welcome-header-formcard');
        if (!$card.length) return;
        var is_signup = mode === 'signup';
        var $segment = $card.find('.NB-welcome-header-segment');
        $segment.toggleClass('NB-segment-right', is_signup);
        $card.find('.NB-segment-login').toggleClass('NB-active', !is_signup);
        $card.find('.NB-segment-signup').toggleClass('NB-active', is_signup);
        $card.find('.NB-formcard-login').toggleClass('NB-active', !is_signup).css({ display: is_signup ? 'none' : 'block', opacity: 1 });
        $card.find('.NB-formcard-signup').toggleClass('NB-active', is_signup).css({ display: is_signup ? 'block' : 'none', opacity: 1 });
    },

    open_auth_sheet: function (mode) {
        if (!this.$auth_sheet || !this.$auth_sheet.length) return;
        this.select_form_tab(mode || 'signup');
        this.$auth_backdrop[0].hidden = false;
        this.$auth_sheet[0].hidden = false;
        void this.$auth_sheet[0].offsetHeight;
        this.$auth_backdrop.addClass('NB-open');
        this.$auth_sheet.addClass('NB-open');

        var self = this;
        setTimeout(function () {
            var $first_input = self.$auth_sheet.find('.NB-formcard-panel.NB-active input[type=text], .NB-formcard-panel.NB-active input[type=email]').first();
            if ($first_input.length) $first_input.focus();
        }, 280);
    },

    close_auth_sheet: function () {
        if (!this.$auth_sheet || !this.$auth_sheet.length) return;
        this.$auth_backdrop.removeClass('NB-open');
        this.$auth_sheet.removeClass('NB-open');
        var self = this;
        setTimeout(function () {
            if (!self.$auth_sheet.hasClass('NB-open')) {
                self.$auth_backdrop[0].hidden = true;
                self.$auth_sheet[0].hidden = true;
            }
        }, 280);
    },

    init_auth_sheet: function () {
        var self = this;
        this.$auth_sheet = $('.NB-wv-auth-sheet');
        this.$auth_backdrop = $('.NB-wv-auth-backdrop');

        $(document).on('click', '[data-wv-auth]', function (e) {
            e.preventDefault();
            var mode = $(this).attr('data-wv-auth') || 'signup';
            self.open_auth_sheet(mode);
        });

        if (!this.$auth_sheet.length) return;

        this.$auth_backdrop.on('click', function () { self.close_auth_sheet(); });
        this.$auth_sheet.find('.NB-wv-auth-close').on('click', function () { self.close_auth_sheet(); });

        $(document).on('keydown', function (e) {
            if (e.key === 'Escape') {
                if (self.close_zoom_lightbox()) return;
                self.close_auth_sheet();
            }
        });

        if (this.$auth_sheet.attr('data-open-on-load') === '1') {
            var initial_mode = this.$auth_sheet.find('.NB-segment-signup').hasClass('NB-active') ? 'signup' : 'login';
            this.open_auth_sheet(initial_mode);
        } else if (window.location.hash === '#signup') {
            this.open_auth_sheet('signup');
        }
    },

    // =================
    // = Zoom Lightbox =
    // =================

    ensure_lightbox: function () {
        if (this.$lightbox && this.$lightbox.length) return this.$lightbox;
        var self = this;
        this.$lightbox = $(
            '<div class="NB-wv-lightbox" role="dialog" aria-modal="true" hidden>' +
                '<div class="NB-wv-lightbox-backdrop"></div>' +
                '<button type="button" class="NB-wv-lightbox-close">&times;</button>' +
                '<div class="NB-wv-lightbox-stage">' +
                    '<img class="NB-wv-lightbox-img" src="" alt="" />' +
                    '<div class="NB-wv-lightbox-caption"></div>' +
                '</div>' +
            '</div>'
        ).appendTo(document.body);

        this.$lightbox.attr('aria-label', gettext('Full screenshot preview'));
        this.$lightbox.find('.NB-wv-lightbox-close').attr('aria-label', gettext('Close preview'));
        this.$lightbox.on('click', function () {
            self.close_zoom_lightbox();
        });
        return this.$lightbox;
    },

    open_zoom_lightbox: function (src, title) {
        if (!src) return;
        if (document.body.classList.contains('NB-dark') && window.NB_THEMED_SCREENSHOTS) {
            var dark_src = window.NB_THEMED_SCREENSHOTS.dark_for(src);
            if (dark_src) src = dark_src;
        }
        var $lb = this.ensure_lightbox();
        $lb.find('.NB-wv-lightbox-img').attr({ src: src, alt: title || gettext('NewsBlur screenshot') });
        $lb.find('.NB-wv-lightbox-caption').text(title || '').toggle(!!title);
        $lb[0].hidden = false;
        void $lb[0].offsetHeight;
        $lb.addClass('NB-open');
    },

    close_zoom_lightbox: function () {
        if (!this.$lightbox || !this.$lightbox.length || this.$lightbox[0].hidden) return false;
        this.$lightbox.removeClass('NB-open');
        var self = this;
        setTimeout(function () {
            if (self.$lightbox && !self.$lightbox.hasClass('NB-open')) {
                self.$lightbox[0].hidden = true;
            }
        }, 200);
        return true;
    },

    init_zoom_lightbox: function () {
        var self = this;
        $(document).on('click', '[data-wv-zoom], [data-wv-zoom-self]', function (e) {
            e.preventDefault();
            e.stopPropagation();
            var $el = $(this);
            var src = $el.attr('data-wv-zoom');
            if (!src) {
                src = $el.find('img').first().attr('src');
            }
            var title = $el.attr('data-wv-zoom-title') || $el.find('img').first().attr('alt') || '';
            self.open_zoom_lightbox(src, title);
        });

        $(document).on('keydown', '[data-wv-zoom], [data-wv-zoom-self]', function (e) {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                $(this).trigger('click');
            }
        });
    },

    // ========================
    // = Platform Switchers   =
    // ========================

    init_platform_switchers: function () {
        $(document).on('click', '[data-wvp-switch-card] [data-wvp-tab]', function () {
            var $btn = $(this);
            var $card = $btn.closest('[data-wvp-switch-card]');
            var target = $btn.attr('data-wvp-tab');
            var $next_pane = $card.find('[data-wvp-pane="' + target + '"]');
            if (!$next_pane.length || $next_pane.hasClass('NB-active')) return;

            $card.find('[data-wvp-tab]').removeClass('NB-active').attr('aria-selected', 'false');
            $btn.addClass('NB-active').attr('aria-selected', 'true');

            var $stage = $card.find('[data-wvp-stage]').first();
            var reduce_motion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
            if (!$stage.length || reduce_motion) {
                $card.find('[data-wvp-pane]').removeClass('NB-active');
                $next_pane.addClass('NB-active');
                return;
            }

            var stage_el = $stage[0];
            if (stage_el._wvp_timer) {
                clearTimeout(stage_el._wvp_timer);
                stage_el._wvp_timer = null;
            }
            var start_h = stage_el.getBoundingClientRect().height;
            stage_el.style.height = start_h + 'px';
            stage_el.style.overflow = 'hidden';

            $card.find('[data-wvp-pane]').removeClass('NB-active NB-wvp-entering');
            $next_pane.addClass('NB-active NB-wvp-entering');

            stage_el.style.height = 'auto';
            var end_h = stage_el.getBoundingClientRect().height;
            stage_el.style.height = start_h + 'px';
            void stage_el.offsetHeight;

            stage_el.style.transition = 'height 0.34s cubic-bezier(0.22, 1, 0.36, 1)';
            stage_el.style.height = end_h + 'px';
            window.requestAnimationFrame(function () {
                $next_pane.removeClass('NB-wvp-entering');
            });

            stage_el._wvp_timer = setTimeout(function () {
                stage_el.style.transition = '';
                stage_el.style.height = '';
                stage_el.style.overflow = '';
                stage_el._wvp_timer = null;
            }, 360);
        });
    },

    // ========================
    // = Reader Styles (S4)   =
    // ========================

    init_style_showcase: function () {
        var crossfade_style_img = function ($img, next_src, animate) {
            if ($img.attr('src') === next_src) return;
            var $frame = $img.closest('.NB-wvs-frame');
            var reduce_motion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
            var in_page_fade = document.documentElement.classList.contains('NB-theme-fading');
            if (!animate || reduce_motion || in_page_fade || !$frame.length) {
                $frame.children('.NB-wvs-xfade').remove();
                $img.attr('src', next_src);
                return;
            }
            var token = ($img.data('wvs-xfade-token') || 0) + 1;
            $img.data('wvs-xfade-token', token);
            var preloader = new Image();
            preloader.onload = function () {
                if ($img.data('wvs-xfade-token') !== token) return;
                $frame.children('.NB-wvs-xfade').remove();
                var $overlay = $('<img class="NB-wvs-xfade" alt="" aria-hidden="true" />').attr('src', next_src);
                $frame.append($overlay);
                void $overlay[0].offsetHeight;
                $overlay.addClass('NB-visible');
                setTimeout(function () {
                    if ($img.data('wvs-xfade-token') !== token) return;
                    $img.attr('src', next_src);
                    $overlay.remove();
                }, 370);
            };
            preloader.onerror = function () {
                if ($img.data('wvs-xfade-token') !== token) return;
                $img.attr('src', next_src);
            };
            preloader.src = next_src;
        };

        var refresh_scope_images = function ($scope, animate) {
            var $root = $scope.closest('[data-wvs-root]');
            if (!$root.length) $root = $scope;
            var base = $root.attr('data-media-base') || '/media/img/welcome/styles/';
            var theme = $scope.attr('data-theme') || 'light';

            $scope.find('img[data-wvs-img]').each(function () {
                var $img = $(this);
                var view = $img.attr('data-view');
                var style = $img.attr('data-style');
                if (view && style) {
                    crossfade_style_img($img, base + view + '-' + style + '-' + theme + '.webp', animate !== false);
                }
            });
        };

        // Preload dark style variants on idle so toggling Light <-> Dark fades immediately.
        var preload_style_dark = function () {
            $('[data-wvs-root]').each(function () {
                var base = $(this).attr('data-media-base') || '/media/img/welcome/styles/';
                $(this).find('img[data-wvs-img]').each(function () {
                    var view = $(this).attr('data-view');
                    var style = $(this).attr('data-style');
                    if (view && style) {
                        var img = new Image();
                        img.src = base + view + '-' + style + '-dark.webp';
                    }
                });
            });
        };
        if (window.requestIdleCallback) {
            window.requestIdleCallback(preload_style_dark, { timeout: 2000 });
        } else {
            setTimeout(preload_style_dark, 800);
        }

        // Theme dot switcher
        $(document).on('click', '[data-wvs-root] [data-wvs-theme]', function () {
            var $btn = $(this);
            var theme = $btn.attr('data-wvs-theme');
            if (!theme) return;
            var $scope = $btn.closest('[data-wvs-scope]');
            if (!$scope.length) $scope = $btn.closest('[data-wvs-root]');

            $scope.attr('data-theme', theme);
            $scope.attr('data-wvs-user-theme', 'true');
            $scope.find('[data-wvs-theme]').each(function () {
                var $t = $(this);
                var active = $t.attr('data-wvs-theme') === theme;
                $t.toggleClass('NB-active', active).attr('aria-checked', active ? 'true' : 'false');
            });

            refresh_scope_images($scope, true);
        });

        // Follow page Light/Dark mode unless reader explicitly tapped a card dot
        var sync_auto_themes = function (animate) {
            var page_theme = document.body.classList.contains('NB-dark') ? 'dark' : 'light';
            $('[data-wvs-root][data-wvs-auto-theme="true"] [data-wvs-scope]').each(function () {
                var $scope = $(this);
                if ($scope.attr('data-wvs-user-theme') === 'true') return;
                if ($scope.attr('data-theme') === page_theme) return;
                $scope.attr('data-theme', page_theme);
                $scope.find('[data-wvs-theme]').each(function () {
                    var $t = $(this);
                    var active = $t.attr('data-wvs-theme') === page_theme;
                    $t.toggleClass('NB-active', active).attr('aria-checked', active ? 'true' : 'false');
                });
                refresh_scope_images($scope, animate);
            });
        };
        sync_auto_themes(false);
        if (window.MutationObserver) {
            new MutationObserver(function () { sync_auto_themes(true); }).observe(document.body, {
                attributes: true,
                attributeFilter: ['class']
            });
        }

        // Sync mobile scroll-snap carousel to live header style name
        $('[data-wvs-track]').each(function () {
            var track = this;
            var $track = $(track);
            var $scope = $track.closest('[data-wvs-scope]');
            var raf_id = 0;

            var update_active = function () {
                raf_id = 0;
                var slides = track.querySelectorAll('[data-wvs-slide-idx]');
                if (!slides.length) return;
                var track_left = track.getBoundingClientRect().left;
                var best_name = '';
                var best_dist = Infinity;
                for (var i = 0; i < slides.length; i++) {
                    var dist = Math.abs(slides[i].getBoundingClientRect().left - track_left);
                    if (dist < best_dist) {
                        best_dist = dist;
                        best_name = slides[i].getAttribute('data-wvs-slide-name') || '';
                    }
                }
                if (best_name) {
                    $scope.find('[data-wvs-live-name]').text(best_name);
                }
            };

            track.addEventListener('scroll', function () {
                if (!raf_id) raf_id = window.requestAnimationFrame(update_active);
            }, { passive: true });
        });

        // Desktop prev/next scroll buttons
        $(document).on('click', '[data-wvs-scope] [data-wvs-scroll]', function () {
            var $btn = $(this);
            var dir = parseInt($btn.attr('data-wvs-scroll'), 10) || 1;
            var $scope = $btn.closest('[data-wvs-scope]');
            var track = $scope.find('[data-wvs-track]').get(0);
            if (!track) return;
            var slide = track.querySelector('.NB-wvs-slide');
            var step = slide ? slide.getBoundingClientRect().width + 14 : 320;
            track.scrollBy({ left: dir * step, behavior: 'smooth' });
        });
    },

    // ========================
    // = Pricing (P1)         =
    // ========================

    init_pricing_controls: function () {
        $(document).on('click', '[data-wpr-tabs-root] [data-wpr-tab]', function () {
            var $btn = $(this);
            var $root = $btn.closest('[data-wpr-tabs-root]');
            var target = $btn.attr('data-wpr-tab');
            if (!target) return;

            $root.attr('data-active-tier', target);

            $root.find('[data-wpr-tab]').each(function () {
                var $t = $(this);
                var is_match = $t.attr('data-wpr-tab') === target;
                $t.toggleClass('NB-active', is_match);
                if ($t.attr('role') === 'tab') {
                    $t.attr('aria-selected', is_match ? 'true' : 'false');
                }
            });

            $root.find('[data-wpr-pane]').removeClass('NB-active');
            $root.find('[data-wpr-pane="' + target + '"]').addClass('NB-active');

            $root.find('[data-wpr-col]').removeClass('NB-m-active');
            $root.find('[data-wpr-col="' + target + '"]').addClass('NB-m-active');
        });
    },

    // ========================
    // = Testimonials (T1)    =
    // ========================

    init_testimonial_controls: function () {
        $('[data-wvt-root] .NB-wvt-track').each(function () {
            var $track = $(this);
            var dur = parseFloat($track.css('animation-duration')) || ($track.hasClass('NB-wvt-row-2') ? 98 : 92);
            $track.data('wvt-duration', dur);
        });

        $(document).on('click', '[data-wvt-root] [data-wvt-advance]', function (e) {
            e.preventDefault();
            e.stopPropagation();
            var $btn = $(this);
            var direction = parseInt($btn.attr('data-wvt-advance'), 10) || 1;
            var $root = $btn.closest('[data-wvt-root]');
            if ($root.data('wvt-animating')) return;
            var $tracks = $root.find('.NB-wvt-track');
            if (!$tracks.length) return;

            $root.data('wvt-animating', true);
            var page_width = Math.max(260, window.innerWidth * 0.65);
            var track_states = [];

            $tracks.each(function () {
                var el = this;
                var $t = $(el);
                var is_row2 = $t.hasClass('NB-wvt-row-2');
                var effective_dir = is_row2 ? -direction : direction;
                var matrix = new DOMMatrixReadOnly(getComputedStyle(el).transform);
                var current_x = matrix.m41 || 0;
                var half_width = el.scrollWidth / 2;
                if (!half_width) return;

                var target_x = current_x - (effective_dir * page_width);
                if (target_x > 0) {
                    current_x -= half_width;
                    target_x -= half_width;
                } else if (target_x < -half_width * 1.95) {
                    current_x += half_width;
                    target_x += half_width;
                }

                var duration = $t.data('wvt-duration') || (is_row2 ? 98 : 92);
                track_states.push({
                    el: el,
                    $t: $t,
                    is_row2: is_row2,
                    half_width: half_width,
                    target_x: target_x,
                    duration: duration
                });

                el.style.animation = 'none';
                el.style.transform = 'translateX(' + current_x + 'px)';
            });

            void document.body.offsetHeight;

            track_states.forEach(function (st) {
                st.el.style.transition = 'transform 0.56s cubic-bezier(0.25, 0.1, 0.25, 1)';
                st.el.style.transform = 'translateX(' + st.target_x + 'px)';
            });

            setTimeout(function () {
                track_states.forEach(function (st) {
                    var el = st.el;
                    var matrix = new DOMMatrixReadOnly(getComputedStyle(el).transform);
                    var final_x = matrix.m41 || st.target_x;
                    while (final_x < -st.half_width) final_x += st.half_width;
                    while (final_x > 0) final_x -= st.half_width;

                    var progress = Math.abs(final_x) / st.half_width;
                    if (st.is_row2) progress = 1 - progress;
                    var new_delay = -(progress * st.duration);

                    el.style.transition = '';
                    el.style.transform = '';
                    el.style.animation = '';
                    st.$t.css('animation-delay', new_delay + 's');
                });
                $root.data('wvt-animating', false);
            }, 600);
        });
    },

    // ========================
    // = FAQ Accordions (Q1)  =
    // ========================

    init_faq_controls: function () {
        $('[data-wvq-accordion] [data-wvq-acc-item]').each(function () {
            var $item = $(this);
            var is_open = $item.hasClass('NB-open');
            var collapse = $item.find('.NB-wvq-acc-collapse').get(0);
            if (collapse) {
                collapse.setAttribute('aria-hidden', is_open ? 'false' : 'true');
                collapse.inert = !is_open;
            }
        });

        $(document).on('click', '[data-wvq-accordion] .NB-wvq9-q', function () {
            var $btn = $(this);
            var $item = $btn.closest('[data-wvq-acc-item]');
            var will_open = !$item.hasClass('NB-open');
            $item.toggleClass('NB-open', will_open);
            $btn.attr('aria-expanded', will_open ? 'true' : 'false');
            var collapse = $item.find('.NB-wvq-acc-collapse').get(0);
            if (collapse) {
                collapse.setAttribute('aria-hidden', will_open ? 'false' : 'true');
                collapse.inert = !will_open;
            }
        });
    },

    scroll_to_hash_section: function () {
        var hash = window.location.hash;
        if (
            hash !== '#styles' &&
            hash !== '#features' &&
            hash !== '#pricing' &&
            hash !== '#testimonials' &&
            hash !== '#faq' &&
            hash !== '#activity'
        ) {
            return;
        }
        var target = document.getElementById(hash.slice(1));
        var scroller = document.querySelector('.NB-body-inner');
        if (!target || !scroller) return;

        var align = function () {
            var scroller_rect = scroller.getBoundingClientRect();
            var target_rect = target.getBoundingClientRect();
            var top_offset = 54;
            scroller.scrollTop = Math.max(0, scroller.scrollTop + (target_rect.top - scroller_rect.top) - top_offset);
        };
        align();
        setTimeout(align, 140);
    },

    // ==========
    // = WebGL  =
    // ==========

    init_webgl_background: function () {
        var canvas = document.getElementById('welcome-canvas');
        if (!canvas) return;

        if (NEWSBLUR.WelcomeBackground && NEWSBLUR.WelcomeBackground.init(canvas)) {
            var isDark = $('body').hasClass('NB-dark');
            NEWSBLUR.WelcomeBackground.setThemeImmediate(isDark);
            NEWSBLUR.WelcomeBackground.start();
        }
    },

    // ==========
    // = Theme  =
    // ==========

    watch_theme_changes: function () {
        var observer = new MutationObserver(function (mutations) {
            for (var i = 0; i < mutations.length; i++) {
                if (mutations[i].attributeName === 'class') {
                    var isDark = $('body').hasClass('NB-dark');
                    if (NEWSBLUR.WelcomeBackground) {
                        NEWSBLUR.WelcomeBackground.setTheme(isDark);
                    }
                    break;
                }
            }
        });
        observer.observe(document.body, { attributes: true, attributeFilter: ['class'] });
        this._themeObserver = observer;
    },

    // ====================
    // = Segment Control  =
    // ====================

    toggle_form_mode: function (e) {
        var $option = $(e.currentTarget);
        var is_signup = $option.hasClass('NB-segment-signup');

        this.$('.NB-segment-option').removeClass('NB-active');
        $option.addClass('NB-active');

        this.$('.NB-welcome-header-segment')[is_signup ? 'addClass' : 'removeClass']('NB-segment-right');

        var $active = this.$('.NB-formcard-panel.NB-active');
        var $next = is_signup ? this.$('.NB-formcard-signup') : this.$('.NB-formcard-login');
        var $card = this.$('.NB-welcome-header-formcard');

        if ($active[0] === $next[0]) return;

        var start_height = $card.height();

        $active.fadeOut(150, function () {
            $active.removeClass('NB-active');
            $next.css({ display: 'block', opacity: 0 }).addClass('NB-active');
            var end_height = $card.height();
            $card.css({ height: start_height, overflow: 'hidden' });

            $card.animate({ height: end_height }, {
                duration: 200,
                easing: 'easeInOutQuint',
                complete: function () {
                    $card.css({ height: '', overflow: '' });
                    $next.animate({ opacity: 1 }, { duration: 180 });
                }
            });
        });
    },

    scroll_to_login: function () {
        this.hide_tryout();
        this.open_auth_sheet('signup');
    },

    // ==========
    // = Tryout =
    // ==========

    is_mobile: function () {
        return window.innerWidth <= 768;
    },

    activate_mobile_layout: function () {
        if (!NEWSBLUR.reader) return;
        if (this.flags.mobile_active) return;
        this.flags.mobile_active = true;

        if (!this.flags.loaded) {
            NEWSBLUR.reader.$s.$layout.layout().hide(NEWSBLUR.utils.layout_edge('west'), true);
            NEWSBLUR.reader.$s.$layout.show();
            this.flags.loaded = true;
        }

        NEWSBLUR.reader.layout.outerLayout.sizePane(NEWSBLUR.utils.layout_edge('west'), window.innerWidth);

        $('body').addClass('NB-mobile-single-pane NB-welcome-tryout-active');
        this.$('.NB-welcome-container').addClass('NB-welcome-tryout');

        this.show_signup_banner();
        this.show_back_to_login_banner();
        this.show_back_to_feeds_toolbar();
        this.watch_story_selection();
    },

    show_tryout: function () {
        if (!NEWSBLUR.reader) return;
        var is_mobile = this.is_mobile();

        if (!this.flags.loaded) {
            NEWSBLUR.reader.$s.$layout.layout().hide(NEWSBLUR.utils.layout_edge('west'), true);
            NEWSBLUR.reader.$s.$layout.show();
            this.flags.loaded = true;
        }

        if (is_mobile) {
            $('body').addClass('NB-mobile-single-pane NB-welcome-tryout-active');
            NEWSBLUR.reader.layout.outerLayout.sizePane(NEWSBLUR.utils.layout_edge('west'), window.innerWidth);
        }

        var open = NEWSBLUR.reader.toggle_sidebar();

        $('body')[open ? 'addClass' : 'removeClass']('NB-welcome-tryout-active');
        if (is_mobile) {
            $('body')[open ? 'addClass' : 'removeClass']('NB-mobile-single-pane');
        }

        if (!is_mobile) {
            this.$('.NB-wv-hero').animate({
                paddingLeft: open ? 240 : 28
            }, {
                queue: false,
                easing: 'easeInOutQuint',
                duration: 560
            });
        }

        this.$('.NB-welcome-container')[open ? 'addClass' : 'removeClass']('NB-welcome-tryout');

        if (open) {
            this.show_back_to_login_banner();
            this.show_back_to_feeds_toolbar();
            if (is_mobile) {
                this.watch_story_selection();
            }
        } else {
            this.hide_signup_banner();
            this.hide_back_to_login_banner();
            this.hide_back_to_feeds_toolbar();
        }
    },

    hide_tryout: function () {
        if (!NEWSBLUR.reader) return;

        var is_mobile = this.is_mobile();
        this.flags.mobile_active = false;

        this.$('.NB-welcome-container').removeClass('NB-welcome-tryout');
        this.hide_story_pane();
        this.unwatch_story_selection();
        this.hide_signup_banner();
        this.hide_back_to_login_banner();
        this.hide_back_to_feeds_toolbar();

        if (NEWSBLUR.router) {
            NEWSBLUR.router.navigate('');
        }

        NEWSBLUR.reader.$s.$body.removeClass('NB-show-reader');
        NEWSBLUR.reader.flags['splash_page_frontmost'] = true;

        if (is_mobile) {
            $('body').removeClass('NB-welcome-tryout-active NB-mobile-single-pane');

            if (!NEWSBLUR.reader.flags['sidebar_closed']) {
                NEWSBLUR.reader.close_sidebar();
            }

            _.delay(_.bind(function () {
                NEWSBLUR.reader.reset_feed();
                NEWSBLUR.reader.$s.$layout.hide();
                this.flags.loaded = false;
            }, this), 600);
        } else {
            $('body').removeClass('NB-welcome-tryout-active');

            if (!NEWSBLUR.reader.flags['sidebar_closed']) {
                NEWSBLUR.reader.close_sidebar();
            }

            this.$('.NB-wv-hero').animate({
                paddingLeft: 28
            }, {
                queue: false,
                easing: 'easeInOutQuint',
                duration: 560,
                complete: _.bind(function () {
                    NEWSBLUR.reader.reset_feed();
                    NEWSBLUR.reader.$s.$layout.hide();
                    this.flags.loaded = false;
                }, this)
            });
        }
    },

    // ==================
    // = Signup Banner  =
    // ==================

    show_signup_banner: function () {
        if ($('.NB-tryout-signup-banner').length) return;
        if ($('.NB-tryfeed-signup-banner').length) return;

        var self = this;
        var $banner = $.make('div', { className: 'NB-tryout-signup-banner' }, [
            $.make('div', { className: 'NB-tryout-signup-banner-logo' }),
            $.make('div', { className: 'NB-tryout-signup-banner-content' }, [
                $.make('div', { className: 'NB-tryout-signup-banner-text' }, gettext('This is just the demo.')),
                $.make('div', { className: 'NB-tryout-signup-banner-subtext' }, gettext('Sign up to read your own feeds.'))
            ]),
            $.make('div', { className: 'NB-tryout-signup-banner-button' }, gettext('Sign up'))
        ]);

        $banner.on('click', function () {
            self.scroll_to_login();
        });

        $('#story_titles').find('.NB-story-titles').before($banner);
    },

    hide_signup_banner: function () {
        $('.NB-tryout-signup-banner').remove();
    },

    // ==========================
    // = Back to Login Banner   =
    // ==========================

    show_back_to_login_banner: function () {
        if ($('.NB-tryout-back-banner').length) return;

        var self = this;
        var $banner = $.make('div', { className: 'NB-tryout-back-banner' }, [
            $.make('div', { className: 'NB-tryout-back-banner-arrow' }),
            $.make('div', { className: 'NB-tryout-back-banner-content' }, [
                $.make('div', { className: 'NB-tryout-back-banner-text' }, gettext('Log In or Sign Up'))
            ]),
            $.make('div', { className: 'NB-tryout-back-banner-cta' }, gettext('Create Account'))
        ]);

        $banner.on('click', function () {
            self.scroll_to_login();
        });

        $('.NB-feeds-header-wrapper').prepend($banner);
    },

    hide_back_to_login_banner: function () {
        $('.NB-tryout-back-banner').remove();
    },

    // ==============================
    // = Back to Feeds Toolbar      =
    // ==============================

    show_back_to_feeds_toolbar: function () {
        if ($('.NB-mobile-back-toolbar-feeds').length) return;

        var self = this;
        var $toolbar = $.make('div', { className: 'NB-mobile-back-toolbar NB-mobile-back-toolbar-feeds' }, [
            $.make('div', { className: 'NB-mobile-back-toolbar-arrow' }),
            $.make('div', { className: 'NB-mobile-back-toolbar-text' }, gettext('Back to feeds'))
        ]);

        $toolbar.on('click', function () {
            self.back_to_feeds();
        });

        $('#story_titles').prepend($toolbar);
    },

    hide_back_to_feeds_toolbar: function () {
        $('.NB-mobile-back-toolbar-feeds').remove();
    },

    back_to_feeds: function () {
        if (!NEWSBLUR.reader) return;

        this.hide_story_pane();

        NEWSBLUR.reader.reset_feed();
        NEWSBLUR.reader.$s.$body.removeClass('NB-show-reader');
        NEWSBLUR.reader.flags['splash_page_frontmost'] = true;

        if (NEWSBLUR.router) {
            NEWSBLUR.router.navigate('');
        }

        if (NEWSBLUR.reader.flags['sidebar_closed']) {
            NEWSBLUR.reader.open_sidebar();
        }
    },

    // ======================================
    // = Story Selection & Third Pane       =
    // ======================================

    watch_story_selection: function () {
        var self = this;
        this._story_click_handler = function (e) {
            if ($(e.target).closest('.NB-story-title').length) {
                _.delay(function () {
                    self.show_story_pane();
                }, 100);
            }
        };
        var el = document.getElementById('story_titles');
        if (el) el.addEventListener('click', this._story_click_handler, true);
    },

    unwatch_story_selection: function () {
        var el = document.getElementById('story_titles');
        if (el && this._story_click_handler) {
            el.removeEventListener('click', this._story_click_handler, true);
        }
        this._story_click_handler = null;
    },

    show_story_pane: function () {
        $('body').addClass('NB-mobile-story-open');
        this.show_story_back_toolbar();
        this.show_story_signup_banner();
    },

    hide_story_pane: function () {
        $('body').removeClass('NB-mobile-story-open');
        this.hide_story_back_toolbar();
        this.hide_story_signup_banner();
    },

    show_story_back_toolbar: function () {
        if ($('.NB-mobile-back-toolbar-stories').length) return;

        var self = this;
        var $toolbar = $.make('div', { className: 'NB-mobile-back-toolbar NB-mobile-back-toolbar-stories' }, [
            $.make('div', { className: 'NB-mobile-back-toolbar-arrow' }),
            $.make('div', { className: 'NB-mobile-back-toolbar-text' }, gettext('Back to stories'))
        ]);

        $toolbar.on('click', function () {
            self.hide_story_pane();
        });

        $('#story_pane').prepend($toolbar);
    },

    hide_story_back_toolbar: function () {
        $('.NB-mobile-back-toolbar-stories').remove();
    },

    // ======================================
    // = Story Pane Signup Banner           =
    // ======================================

    show_story_signup_banner: function () {
        if ($('#story_pane .NB-tryout-signup-banner').length) return;

        var self = this;
        var $banner = $.make('div', { className: 'NB-tryout-signup-banner' }, [
            $.make('div', { className: 'NB-tryout-signup-banner-logo' }),
            $.make('div', { className: 'NB-tryout-signup-banner-content' }, [
                $.make('div', { className: 'NB-tryout-signup-banner-text' }, gettext('This is just the demo.')),
                $.make('div', { className: 'NB-tryout-signup-banner-subtext' }, gettext('Sign up to read your own feeds.'))
            ]),
            $.make('div', { className: 'NB-tryout-signup-banner-button' }, gettext('Sign up'))
        ]);

        $banner.on('click', function () {
            self.scroll_to_login();
        });

        var $toolbar = $('#story_pane .NB-mobile-back-toolbar-stories');
        if ($toolbar.length) {
            $banner.insertAfter($toolbar);
        } else {
            $('#story_pane').prepend($banner);
        }
    },

    hide_story_signup_banner: function () {
        $('#story_pane .NB-tryout-signup-banner').remove();
    }

});
