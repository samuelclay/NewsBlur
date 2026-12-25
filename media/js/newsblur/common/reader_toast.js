/* media/js/newsblur/common/reader_toast.js: unified 6F Top Band-Strip Card toast
   for the NewsBlur web reader (desktop + mobile web). Matches iOS ReaderToastCardView.swift
   and Android ReaderToastCardView.kt: 3.5px top accent strip (shimmer while loading),
   concentric 32px icon well, 1- or 2-line typography, Cancel-only on loading, × on error. */
(function () {
    var root = typeof window !== 'undefined' ? window : globalThis;
    root.NEWSBLUR = root.NEWSBLUR || {};

    var SEMANTIC_COLORS = {
        sunrise_gold: '#D9A621',
        success_green: '#3D8B40',
        error_crimson: '#C94A38',
        info_steel: '#2C5E8A'
    };

    var BADGE_SVGS = {
        saved: '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 1.5l1.95 3.95 4.36.63-3.16 3.08.75 4.34L8 11.45 4.1 13.5l.75-4.34L1.69 6.08l4.36-.63L8 1.5z"/></svg>',
        success: '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 1.33A6.67 6.67 0 1 0 14.67 8 6.68 6.68 0 0 0 8 1.33zm3.14 5.14l-3.67 3.67a.67.67 0 0 1-.94 0L4.86 8.47a.67.67 0 1 1 .94-.94L7 8.73l3.2-3.2a.67.67 0 0 1 .94.94z"/></svg>',
        info: '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 1.33A6.67 6.67 0 1 0 14.67 8 6.68 6.68 0 0 0 8 1.33zm.67 9.67a.67.67 0 0 1-1.34 0V7.33a.67.67 0 0 1 1.34 0V11zm-.67-5a.83.83 0 1 1 .83-.83.83.83 0 0 1-.83.83z"/></svg>',
        error: '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 1.33A6.67 6.67 0 1 0 14.67 8 6.68 6.68 0 0 0 8 1.33zm-.67 3.34a.67.67 0 0 1 1.34 0v3.66a.67.67 0 0 1-1.34 0V4.67zM8 11.5a.83.83 0 1 1 .83-.83.83.83 0 0 1-.83.83z"/></svg>',
        dismiss: '<svg viewBox="0 0 12 12" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" d="M2.5 2.5l7 7M9.5 2.5l-7 7"/></svg>'
    };

    var ReaderToast = {
        SEMANTIC_COLORS: SEMANTIC_COLORS,
        $el: null,
        current_style: null,
        on_cancel: null,
        dismiss_timer: null,
        generation: 0,

        normalize_hex_color: function (raw) {
            if (!raw || typeof raw !== 'string') return null;
            var cleaned = raw.trim().replace(/^#/, '');
            if (/^[0-9a-fA-F]{3}$/.test(cleaned)) {
                cleaned = cleaned[0] + cleaned[0] + cleaned[1] + cleaned[1] + cleaned[2] + cleaned[2];
            }
            if (!/^[0-9a-fA-F]{6}$/.test(cleaned)) return null;
            return '#' + cleaned.toLowerCase();
        },

        resolve_band_color: function (style, accent_color) {
            var normalized = this.normalize_hex_color(accent_color);
            if (style === 'loading') return normalized || SEMANTIC_COLORS.sunrise_gold;
            if (style === 'saved') return SEMANTIC_COLORS.sunrise_gold;
            if (style === 'success') return SEMANTIC_COLORS.success_green;
            if (style === 'error') return SEMANTIC_COLORS.error_crimson;
            return normalized || SEMANTIC_COLORS.info_steel;
        },

        feed_accent_color: function (story_or_feed_id) {
            if (!root.NEWSBLUR || !root.NEWSBLUR.assets || !root.NEWSBLUR.assets.get_feed) {
                return null;
            }
            var feed_id = story_or_feed_id;
            if (story_or_feed_id && typeof story_or_feed_id.get === 'function') {
                feed_id = story_or_feed_id.get('story_feed_id');
            } else if (story_or_feed_id && typeof story_or_feed_id === 'object') {
                feed_id = story_or_feed_id.story_feed_id || story_or_feed_id.id;
            }
            if (!feed_id) return null;
            var feed = root.NEWSBLUR.assets.get_feed(feed_id);
            if (!feed) return null;
            var raw = typeof feed.get === 'function' ? feed.get('favicon_color') : feed.favicon_color;
            return this.normalize_hex_color(raw);
        },

        host_subtitle: function (permalink, suffix) {
            var host = '';
            if (permalink && typeof permalink === 'string') {
                try {
                    var parsed = new URL(permalink.trim());
                    host = (parsed.hostname || '').toLowerCase();
                } catch (e) {
                    var match = permalink.trim().match(/^https?:\/\/([^\/?#]+)/i);
                    host = match ? match[1].toLowerCase() : '';
                }
                if (host.indexOf('www.') === 0) {
                    host = host.slice(4);
                }
            }
            var clean_suffix = (suffix && typeof suffix === 'string') ? suffix.trim() : '';
            if (host && clean_suffix) return host + ' · ' + clean_suffix;
            if (host) return host;
            return clean_suffix || '';
        },

        strip_html_lines: function (message) {
            if (!message || typeof message !== 'string') return '';
            return message
                .replace(/<br\s*\/?>/gi, ' ')
                .replace(/<[^>]+>/g, '')
                .replace(/\s+/g, ' ')
                .trim();
        },

        _translate: function (text) {
            return typeof gettext === 'function' ? gettext(text) : text;
        },

        _ensure_element: function () {
            if (typeof $ === 'undefined' || typeof document === 'undefined') return null;
            if (this.$el && this.$el.length && document.body.contains(this.$el[0])) {
                return this.$el;
            }
            var self = this;
            var $el = $(
                '<div class="NB-reader-toast" role="status" aria-live="polite" aria-atomic="true">' +
                    '<div class="NB-reader-toast-card">' +
                        '<div class="NB-reader-toast-band"><div class="NB-reader-toast-shimmer"></div></div>' +
                        '<div class="NB-reader-toast-body">' +
                            '<div class="NB-reader-toast-icon">' +
                                '<span class="NB-reader-toast-spinner" aria-hidden="true"></span>' +
                                '<span class="NB-reader-toast-badge" aria-hidden="true"></span>' +
                            '</div>' +
                            '<div class="NB-reader-toast-copy">' +
                                '<div class="NB-reader-toast-title"></div>' +
                                '<div class="NB-reader-toast-subtitle"></div>' +
                            '</div>' +
                            '<button type="button" class="NB-reader-toast-cancel"></button>' +
                            '<button type="button" class="NB-reader-toast-dismiss"></button>' +
                        '</div>' +
                    '</div>' +
                '</div>'
            );
            $el.find('.NB-reader-toast-cancel')
                .text(this._translate('Cancel'))
                .on('click', function (e) {
                    e.preventDefault();
                    e.stopPropagation();
                    var handler = self.on_cancel;
                    self.on_cancel = null;
                    self.hide();
                    if (typeof handler === 'function') handler();
                });
            $el.find('.NB-reader-toast-dismiss')
                .attr('aria-label', this._translate('Dismiss'))
                .html(BADGE_SVGS.dismiss)
                .on('click', function (e) {
                    e.preventDefault();
                    e.stopPropagation();
                    self.hide();
                });
            $('body').append($el);
            this.$el = $el;
            return $el;
        },

        show: function (options) {
            options = options || {};
            var style = options.style || 'info';
            var title = this.strip_html_lines(options.title || '');
            if (!title) return;

            var subtitle = this.strip_html_lines(options.subtitle || '');
            var band_color = this.resolve_band_color(style, options.accent_color);
            var shows_cancel = style === 'loading' && typeof options.on_cancel === 'function';
            var shows_dismiss = !shows_cancel && (options.shows_dismiss !== undefined ? !!options.shows_dismiss : style === 'error');
            var auto_dismiss_ms = options.auto_dismiss_ms;
            if (auto_dismiss_ms === undefined) {
                if (style === 'loading') auto_dismiss_ms = 0;
                else if (style === 'error') auto_dismiss_ms = 3600;
                else auto_dismiss_ms = 1800;
            }

            if (this.dismiss_timer) {
                clearTimeout(this.dismiss_timer);
                this.dismiss_timer = null;
            }
            this.generation += 1;
            this.current_style = style;
            this.current_owner = options.owner || null;
            this.on_cancel = shows_cancel ? options.on_cancel : null;

            var $el = this._ensure_element();
            if (!$el) return;

            $el[0].style.setProperty('--toast-band', band_color);
            $el.attr('role', style === 'error' ? 'alert' : 'status');
            $el.removeClass('NB-toast-loading NB-toast-saved NB-toast-success NB-toast-info NB-toast-error')
               .addClass('NB-toast-' + style);

            $el.find('.NB-reader-toast-title').text(title);
            var $subtitle = $el.find('.NB-reader-toast-subtitle');
            if (subtitle) {
                $subtitle.text(subtitle).show();
            } else {
                $subtitle.text('').hide();
            }

            var $badge = $el.find('.NB-reader-toast-badge');
            if (style === 'loading') {
                $badge.empty();
            } else {
                $badge.html(BADGE_SVGS[style] || BADGE_SVGS.info);
            }

            $el.find('.NB-reader-toast-cancel')
                .text(this._translate('Cancel'))
                .toggle(shows_cancel);
            $el.find('.NB-reader-toast-dismiss').toggle(shows_dismiss);

            // Lift cleanly above the Listen mini player when visible at the bottom of the viewport.
            var $player = $('.NB-media-player.NB-visible');
            $el.toggleClass('NB-reader-toast-above-player', $player.length > 0);

            // Force reflow on first appearance so CSS enter transition animates smoothly.
            if (!$el.hasClass('NB-visible')) {
                void $el[0].offsetWidth;
                $el.addClass('NB-visible');
            }

            if (auto_dismiss_ms > 0) {
                var target_gen = this.generation;
                var self = this;
                this.dismiss_timer = setTimeout(function () {
                    if (self.generation === target_gen) {
                        self.hide();
                    }
                }, auto_dismiss_ms);
            }
        },

        hide: function (options) {
            options = options || {};
            if (options.only_if_loading && this.current_style !== 'loading') {
                return;
            }
            if (options.owner && this.current_owner && this.current_owner !== options.owner) {
                return;
            }
            if (this.dismiss_timer) {
                clearTimeout(this.dismiss_timer);
                this.dismiss_timer = null;
            }
            this.generation += 1;
            this.current_style = null;
            this.current_owner = null;
            this.on_cancel = null;
            if (this.$el && this.$el.length) {
                this.$el.removeClass('NB-visible');
            }
        }
    };

    root.NEWSBLUR.ReaderToast = ReaderToast;
})();
