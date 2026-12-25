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
        this.init_hero_animation();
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

    open_zoom_lightbox: function (src, title, dark_src_attr) {
        if (!src) return;
        if (document.body.classList.contains('NB-dark')) {
            if (dark_src_attr) {
                src = dark_src_attr;
            } else if (window.NB_THEMED_SCREENSHOTS) {
                var dark_src = window.NB_THEMED_SCREENSHOTS.dark_for(src);
                if (dark_src) src = dark_src;
            }
        }
        if (this.hero_anim && this.hero_anim.set_lightbox_open) {
            this.hero_anim.set_lightbox_open(true);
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
        if (this.hero_anim && this.hero_anim.set_lightbox_open) {
            this.hero_anim.set_lightbox_open(false);
        }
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
            var dark_src = $el.attr('data-wv-zoom-dark');
            if (!src) {
                src = $el.find('img').first().attr('src');
            }
            var title = $el.attr('data-wv-zoom-title') || $el.find('img').first().attr('alt') || '';
            self.open_zoom_lightbox(src, title, dark_src);
        });

        $(document).on('keydown', '[data-wv-zoom], [data-wv-zoom-self]', function (e) {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                $(this).trigger('click');
            }
        });
    },

    // =========================================
    // = Synced Hero Three-Part Loop Animation =
    // =========================================

    init_hero_animation: function () {
        var container = document.querySelector('[data-hero-anim]');
        if (!container) return;

        var web_stage = container.querySelector('[data-hero-stage="web"]');
        var ios_stage = container.querySelector('[data-hero-stage="ios"]');
        if (!web_stage || !ios_stage) return;

        var web_wrap = container.querySelector('.NB-wv-dev-laptop');
        var ios_wrap = container.querySelector('.NB-wv-dev-phone');

        // welcome.js: 10-beat synced loop covering Feed List -> Folder -> Story 1 -> Story 2 -> Story List -> Folder 2 -> repeat.
        // Tap coordinates are normalized (0..1) against each screenshot's native dimensions and mapped onto object-fit: cover at runtime.
        var BEATS = [
            {
                web: 'feeds', ios: 'feeds', hold: 1450,
                web_tap: { x: 0.081, y: 0.207, box: [0.008, 0.193, 0.146, 0.028] },
                ios_tap: { x: 0.48,  y: 0.489, box: [0.015, 0.467, 0.97,  0.044] },
                next_web_fx: 'fade', next_ios_fx: 'push'
            },
            {
                web: 'blogs-list', ios: 'blogs-list', hold: 1550,
                web_tap: { x: 0.580, y: 0.127, box: [0.314, 0.049, 0.533, 0.156] },
                ios_tap: { x: 0.48,  y: 0.272, box: [0.025, 0.205, 0.95,  0.135] },
                next_web_fx: 'fade', next_ios_fx: 'push'
            },
            {
                web: 'blogs-s1', ios: 'blogs-s1', hold: 1700,
                web_tap: { x: 0.315, y: 0.230, box: [0.161, 0.165, 0.309, 0.131] },
                ios_tap: { x: 0.855, y: 0.959, box: [0.75,  0.935, 0.21,  0.048] },
                next_web_fx: 'fade', next_ios_fx: 'pager'
            },
            {
                web: 'blogs-s2', ios: 'blogs-s2', hold: 1700,
                web_tap: { x: 0.202, y: 0.018, box: [0.165, 0.005, 0.075, 0.026] },
                ios_tap: { x: 0.14,  y: 0.094, box: [0.02,  0.072, 0.24,  0.044] },
                next_web_fx: 'fade', next_ios_fx: 'pop'
            },
            {
                web: 'blogs-list', ios: 'blogs-list', hold: 1200,
                web_tap: { x: 0.081, y: 0.170, box: [0.008, 0.157, 0.146, 0.027] },
                ios_tap: { x: 0.138, y: 0.096, box: [0.038, 0.072, 0.20,  0.048] },
                next_web_fx: 'fade', next_ios_fx: 'pop'
            },
            {
                web: 'feeds', ios: 'feeds', hold: 1250,
                web_tap: { x: 0.081, y: 0.338, box: [0.008, 0.324, 0.146, 0.028] },
                ios_tap: { x: 0.48,  y: 0.444, box: [0.015, 0.422, 0.97,  0.044] },
                next_web_fx: 'fade', next_ios_fx: 'push'
            },
            {
                web: 'art-list', ios: 'art-list', hold: 1550,
                web_tap: { x: 0.418, y: 0.585, box: [0.260, 0.466, 0.315, 0.255] },
                ios_tap: { x: 0.48,  y: 0.365, box: [0.025, 0.298, 0.95,  0.135] },
                next_web_fx: 'fade', next_ios_fx: 'push'
            },
            {
                web: 'art-s1', ios: 'art-s1', hold: 1700,
                web_tap: { x: 0.315, y: 0.362, box: [0.161, 0.297, 0.309, 0.131] },
                ios_tap: { x: 0.855, y: 0.959, box: [0.75,  0.935, 0.21,  0.048] },
                next_web_fx: 'fade', next_ios_fx: 'pager'
            },
            {
                web: 'art-s2', ios: 'art-s2', hold: 1700,
                web_tap: { x: 0.215, y: 0.018, box: [0.165, 0.005, 0.100, 0.026] },
                ios_tap: { x: 0.13,  y: 0.094, box: [0.02,  0.072, 0.22,  0.044] },
                next_web_fx: 'fade', next_ios_fx: 'pop'
            },
            {
                web: 'art-list', ios: 'art-list', hold: 1200,
                web_tap: { x: 0.081, y: 0.170, box: [0.008, 0.157, 0.146, 0.027] },
                ios_tap: { x: 0.138, y: 0.096, box: [0.038, 0.072, 0.20,  0.048] },
                next_web_fx: 'fade', next_ios_fx: 'pop'
            }
        ];

        var TAP_LEAD_MS = 420;
        var TRANSITION_MS = 460;
        var current_beat = 0;
        var current_web = 'feeds';
        var current_ios = 'feeds';
        var hold_timer = null;
        var tap_timer = null;
        var settle_timer = null;
        var run_id = 0;
        var paused_hover = false;
        var paused_lightbox = false;
        var paused_offscreen = false;
        var paused_hidden = false;
        var paused_manual = false;
        var reduce_motion = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

        function is_paused() {
            return reduce_motion || paused_hover || paused_lightbox || paused_offscreen || paused_hidden || paused_manual;
        }

        function slide_el(stage, id) {
            return stage.querySelector('[data-hero-slide="' + id + '"]');
        }

        function active_theme_img_selector() {
            return document.body.classList.contains('NB-dark') ? '.NB-hero-img-dark' : '.NB-hero-img-light';
        }

        // welcome.js: hydrate only the current theme variant so light-mode visitors do not download dark hero images.
        function hydrate_slide(slide) {
            if (!slide) return;
            var img = slide.querySelector(active_theme_img_selector() + '[data-hero-src]');
            if (img && !img.getAttribute('src')) {
                img.setAttribute('src', img.getAttribute('data-hero-src'));
            }
        }

        function ensure_slide_ready(slide, cb) {
            hydrate_slide(slide);
            if (!slide) { cb(); return; }
            var img = slide.querySelector(active_theme_img_selector());
            if (!img || (img.complete && img.naturalWidth > 0)) {
                cb();
                return;
            }
            var done = false;
            var finish = function () {
                if (done) return;
                done = true;
                cb();
            };
            img.addEventListener('load', finish, { once: true });
            img.addEventListener('error', finish, { once: true });
            setTimeout(finish, 1800);
        }

        function sync_zoom_attrs(stage, wrap, id) {
            if (!wrap) return;
            var slide = slide_el(stage, id);
            if (!slide) return;
            var light = slide.querySelector('.NB-hero-img-light');
            var dark = slide.querySelector('.NB-hero-img-dark');
            if (light) wrap.setAttribute('data-wv-zoom', light.getAttribute('src') || light.getAttribute('data-hero-src') || '');
            if (dark) wrap.setAttribute('data-wv-zoom-dark', dark.getAttribute('src') || dark.getAttribute('data-hero-src') || '');
        }

        function clear_fx_classes(stage) {
            var slides = stage.querySelectorAll('.NB-hero-slide');
            for (var i = 0; i < slides.length; i++) {
                slides[i].classList.remove(
                    'NB-hero-animating', 'NB-hero-go',
                    'NB-hero-fade-in',
                    'NB-hero-push-in', 'NB-hero-push-out',
                    'NB-hero-pop-in', 'NB-hero-pop-out',
                    'NB-hero-pager-in', 'NB-hero-pager-out'
                );
            }
        }

        function set_instant_slide(stage, wrap, id) {
            clear_fx_classes(stage);
            var slides = stage.querySelectorAll('.NB-hero-slide');
            for (var i = 0; i < slides.length; i++) {
                slides[i].classList.toggle('NB-active', slides[i].getAttribute('data-hero-slide') === id);
            }
            hydrate_slide(slide_el(stage, id));
            sync_zoom_attrs(stage, wrap, id);
        }

        function map_cover_rect(stage, norm_x, norm_y, box) {
            var vw = stage.clientWidth;
            var vh = stage.clientHeight;
            var nat_w = parseFloat(stage.getAttribute('data-nat-w')) || 1500;
            var nat_h = parseFloat(stage.getAttribute('data-nat-h')) || 1115;
            var align_left = stage.getAttribute('data-align') === 'left';
            var zoom = parseFloat(window.getComputedStyle(stage).getPropertyValue('--nb-hero-zoom')) || 1;
            var scale = Math.max(vw / nat_w, vh / nat_h) * zoom;
            var rw = nat_w * scale;
            var rh = nat_h * scale;
            var ox = align_left ? 0 : (vw - rw) / 2;
            var raw_x = ox + norm_x * rw;
            var raw_y = norm_y * rh;
            if (raw_y > vh - 6 || raw_x > vw - 6 || raw_x < 6) {
                return null;
            }
            var res = {
                x: Math.max(10, Math.min(vw - 10, raw_x)),
                y: Math.max(10, Math.min(vh - 10, raw_y))
            };
            if (box) {
                res.left = Math.max(0, ox + box[0] * rw);
                res.top = Math.max(0, box[1] * rh);
                res.width = Math.max(8, Math.min(vw - res.left, box[2] * rw));
                res.height = Math.max(8, Math.min(vh - res.top, box[3] * rh));
            }
            return res;
        }

        function fire_tap_cue(stage, tap) {
            if (!tap) return;
            var pos = map_cover_rect(stage, tap.x, tap.y, tap.box);
            if (!pos) {
                clear_tap_cues(stage);
                return;
            }
            var hi = stage.querySelector('[data-hero-highlight]');
            var rip = stage.querySelector('[data-hero-ripple]');
            if (hi && tap.box) {
                hi.style.left = pos.left.toFixed(1) + 'px';
                hi.style.top = pos.top.toFixed(1) + 'px';
                hi.style.width = pos.width.toFixed(1) + 'px';
                hi.style.height = pos.height.toFixed(1) + 'px';
                hi.classList.remove('NB-on');
                void hi.offsetWidth;
                hi.classList.add('NB-on');
            }
            if (rip) {
                rip.style.left = pos.x.toFixed(1) + 'px';
                rip.style.top = pos.y.toFixed(1) + 'px';
                rip.classList.remove('NB-pulse');
                void rip.offsetWidth;
                rip.classList.add('NB-pulse');
            }
        }

        function clear_tap_cues(stage) {
            var hi = stage.querySelector('[data-hero-highlight]');
            var rip = stage.querySelector('[data-hero-ripple]');
            if (hi) hi.classList.remove('NB-on');
            if (rip) rip.classList.remove('NB-pulse');
        }

        function transition_stage(stage, wrap, from_id, to_id, fx) {
            clear_tap_cues(stage);
            if (from_id === to_id) {
                sync_zoom_attrs(stage, wrap, to_id);
                return;
            }
            var from_el = slide_el(stage, from_id);
            var to_el = slide_el(stage, to_id);
            if (!from_el || !to_el) {
                set_instant_slide(stage, wrap, to_id);
                return;
            }

            clear_fx_classes(stage);
            hydrate_slide(to_el);
            sync_zoom_attrs(stage, wrap, to_id);

            from_el.classList.add('NB-active', 'NB-hero-animating');
            to_el.classList.add('NB-hero-animating');

            if (fx === 'push') {
                from_el.classList.add('NB-hero-push-out');
                to_el.classList.add('NB-hero-push-in');
            } else if (fx === 'pop') {
                from_el.classList.add('NB-hero-pop-out');
                to_el.classList.add('NB-hero-pop-in');
            } else if (fx === 'pager') {
                from_el.classList.add('NB-hero-pager-out');
                to_el.classList.add('NB-hero-pager-in');
            } else {
                to_el.classList.add('NB-hero-fade-in');
            }

            void to_el.offsetWidth;
            from_el.classList.add('NB-hero-go');
            to_el.classList.add('NB-hero-go');
        }

        function clear_timers() {
            run_id++;
            if (hold_timer) { clearTimeout(hold_timer); hold_timer = null; }
            if (tap_timer) { clearTimeout(tap_timer); tap_timer = null; }
            if (settle_timer) { clearTimeout(settle_timer); settle_timer = null; }
        }

        function schedule_next() {
            clear_timers();
            if (is_paused()) return;
            var my_run = run_id;
            var beat = BEATS[current_beat];
            var next_index = (current_beat + 1) % BEATS.length;
            var next_beat = BEATS[next_index];

            // Pre-hydrate upcoming slide cleanly during the hold window.
            hydrate_slide(slide_el(web_stage, next_beat.web));
            hydrate_slide(slide_el(ios_stage, next_beat.ios));

            hold_timer = setTimeout(function () {
                if (my_run !== run_id || is_paused()) return;
                fire_tap_cue(web_stage, beat.web_tap);
                fire_tap_cue(ios_stage, beat.ios_tap);

                tap_timer = setTimeout(function () {
                    if (my_run !== run_id || is_paused()) {
                        clear_tap_cues(web_stage);
                        clear_tap_cues(ios_stage);
                        return;
                    }
                    var web_target = slide_el(web_stage, next_beat.web);
                    var ios_target = slide_el(ios_stage, next_beat.ios);
                    ensure_slide_ready(web_target, function () {
                        if (my_run !== run_id || is_paused()) return;
                        ensure_slide_ready(ios_target, function () {
                            if (my_run !== run_id || is_paused()) return;
                            transition_stage(web_stage, web_wrap, current_web, next_beat.web, beat.next_web_fx);
                            transition_stage(ios_stage, ios_wrap, current_ios, next_beat.ios, beat.next_ios_fx);
                            current_web = next_beat.web;
                            current_ios = next_beat.ios;
                            current_beat = next_index;

                            settle_timer = setTimeout(function () {
                                if (my_run !== run_id) return;
                                set_instant_slide(web_stage, web_wrap, current_web);
                                set_instant_slide(ios_stage, ios_wrap, current_ios);
                                schedule_next();
                            }, TRANSITION_MS);
                        });
                    });
                }, TAP_LEAD_MS);
            }, beat.hold);
        }

        function sync_running_state() {
            if (is_paused()) {
                clear_timers();
                clear_tap_cues(web_stage);
                clear_tap_cues(ios_stage);
            } else if (!hold_timer && !tap_timer && !settle_timer) {
                schedule_next();
            }
        }

        function hydrate_current_theme() {
            hydrate_slide(slide_el(web_stage, current_web));
            hydrate_slide(slide_el(ios_stage, current_ios));
            if (!reduce_motion) {
                var next_beat = BEATS[(current_beat + 1) % BEATS.length];
                if (next_beat) {
                    hydrate_slide(slide_el(web_stage, next_beat.web));
                    hydrate_slide(slide_el(ios_stage, next_beat.ios));
                }
            }
        }

        if (reduce_motion) {
            current_beat = 1;
            current_web = 'blogs-list';
            current_ios = 'art-list';
            set_instant_slide(web_stage, web_wrap, current_web);
            set_instant_slide(ios_stage, ios_wrap, current_ios);
        } else {
            sync_zoom_attrs(web_stage, web_wrap, current_web);
            sync_zoom_attrs(ios_stage, ios_wrap, current_ios);
            hydrate_current_theme();
            schedule_next();
        }

        container.addEventListener('mouseenter', function () {
            paused_hover = true;
            sync_running_state();
        });
        container.addEventListener('mouseleave', function () {
            paused_hover = false;
            sync_running_state();
        });

        document.addEventListener('visibilitychange', function () {
            paused_hidden = !!document.hidden;
            sync_running_state();
        });

        if (window.IntersectionObserver) {
            var obs = new IntersectionObserver(function (entries) {
                if (!entries || !entries.length) return;
                paused_offscreen = !entries[0].isIntersecting;
                sync_running_state();
            }, { threshold: 0.15 });
            obs.observe(container);
        }

        this.hero_anim = {
            beats: BEATS,
            get_beat: function () { return current_beat; },
            hydrate_current_theme: hydrate_current_theme,
            pause: function () { paused_manual = true; sync_running_state(); },
            resume: function () { paused_manual = false; sync_running_state(); },
            set_lightbox_open: function (open) { paused_lightbox = !!open; sync_running_state(); },
            go_to_beat: function (index, animate) {
                var target = ((index % BEATS.length) + BEATS.length) % BEATS.length;
                clear_timers();
                clear_tap_cues(web_stage);
                clear_tap_cues(ios_stage);
                var prev = BEATS[current_beat];
                var next = BEATS[target];
                hydrate_slide(slide_el(web_stage, next.web));
                hydrate_slide(slide_el(ios_stage, next.ios));
                if (animate) {
                    var my_run = run_id;
                    transition_stage(web_stage, web_wrap, current_web, next.web, prev.next_web_fx);
                    transition_stage(ios_stage, ios_wrap, current_ios, next.ios, prev.next_ios_fx);
                    current_web = next.web;
                    current_ios = next.ios;
                    current_beat = target;
                    settle_timer = setTimeout(function () {
                        if (my_run !== run_id) return;
                        set_instant_slide(web_stage, web_wrap, current_web);
                        set_instant_slide(ios_stage, ios_wrap, current_ios);
                        if (!is_paused()) schedule_next();
                    }, TRANSITION_MS);
                } else {
                    current_web = next.web;
                    current_ios = next.ios;
                    current_beat = target;
                    set_instant_slide(web_stage, web_wrap, current_web);
                    set_instant_slide(ios_stage, ios_wrap, current_ios);
                    if (!is_paused()) schedule_next();
                }
            },
            trigger_tap_preview: function () {
                var beat = BEATS[current_beat];
                fire_tap_cue(web_stage, beat.web_tap);
                fire_tap_cue(ios_stage, beat.ios_tap);
            }
        };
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
        if (!target) return;

        var align = function () {
            var target_rect = target.getBoundingClientRect();
            var top_offset = 54;
            var uses_inner = scroller &&
                window.getComputedStyle(scroller).overflowY === 'auto' &&
                scroller.scrollHeight > scroller.clientHeight;
            if (uses_inner) {
                var scroller_rect = scroller.getBoundingClientRect();
                scroller.scrollTop = Math.max(0, scroller.scrollTop + (target_rect.top - scroller_rect.top) - top_offset);
            } else {
                var current_y = window.pageYOffset || document.documentElement.scrollTop || 0;
                window.scrollTo(0, Math.max(0, current_y + target_rect.top - top_offset));
            }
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
        var self = this;
        var observer = new MutationObserver(function (mutations) {
            for (var i = 0; i < mutations.length; i++) {
                if (mutations[i].attributeName === 'class') {
                    var isDark = $('body').hasClass('NB-dark');
                    var bg = isDark ? '#101e1e' : '#faf6ec';
                    document.documentElement.style.backgroundColor = bg;
                    document.body.style.backgroundColor = bg;
                    if (NEWSBLUR.WelcomeBackground) {
                        NEWSBLUR.WelcomeBackground.setTheme(isDark);
                    }
                    if (self.hero_anim && self.hero_anim.hydrate_current_theme) {
                        self.hero_anim.hydrate_current_theme();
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

        window.scrollTo(0, 0);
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
            window.scrollTo(0, 0);
            $('body').addClass('NB-mobile-single-pane NB-welcome-tryout-active');
            NEWSBLUR.reader.layout.outerLayout.sizePane(NEWSBLUR.utils.layout_edge('west'), window.innerWidth);
        }

        var open = NEWSBLUR.reader.toggle_sidebar();

        if (open) {
            window.scrollTo(0, 0);
        }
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
