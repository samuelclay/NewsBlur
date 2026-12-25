// new_stories_indicator_view.js: The "N new stories" pill that floats over the story titles while stories that
// arrived over the socket wait to join the open feed or folder. reader.js fetches them
// (handle_realtime_new_story) and puts them into the list when the pill is clicked. It floats at the top of a
// newest-first list and at the bottom of an oldest-first one, like the iOS and Android apps'
// (clients/ios/Classes/NewStoriesPill.swift).
//
// It keeps out of the way of reading: the first scroll away from it (down from the top pill, up from the bottom
// one) gives it REALTIME_PILL_HIDE_AFTER_SCROLLING before it slides away, whatever the reader does meanwhile, and
// it comes back only once the list hasn't scrolled for REALTIME_PILL_RETURN_AFTER_IDLE. Both numbers live in
// reader.js's constants.
//
// While stories wait, a full-width "N new stories" row also leads the list (ends an oldest-first one), part of the
// list like a story title, so the stories can be brought in even after scrolling has sent the pill away. The pill
// stays hidden while the row is on screen.
NEWSBLUR.Views.NewStoriesIndicatorView = Backbone.View.extend({

    className: 'NB-new-stories-indicator',

    events: {
        'click': 'on_click',
        'keydown': 'on_keydown'
    },

    initialize: function (options) {
        this.$container = options.$container;
        this.count = 0;
        this.at_bottom = false;
        this.row_animations = [];
        this.row_growing = false;
        this.row_collapsing = false;
        this.reset_scrolling();
        this.last_scroll_at = 0;
        this.last_scroll_top = null;
        this.own_scroll_top = null;
        this.note_scroll = _.bind(this.note_scroll, this);
        // new_stories_indicator_view.js: a phone list scrolls the page itself while at rest (mobile.css
        // NB-mobile-page-scroll), so both scrollers count.
        this.$container.on('scroll', this.note_scroll);
        $(window).on('scroll', this.note_scroll);
    },

    render: function () {
        this.$el.attr({ role: 'button', tabindex: 0 });
        this.$el.html([
            '<span class="NB-new-stories-indicator-icon" aria-hidden="true">',
            '<svg viewBox="0 0 16 16" width="14" height="14"><path d="M8 3.5 L3.5 8 H6 V12 H10 V8 H12.5 Z" fill="currentColor"></path></svg>',
            '</span>',
            '<span class="NB-new-stories-indicator-label"></span>'
        ].join(''));
        // new_stories_indicator_view.js: #story_titles is the scrolling element, so zero-height sticky anchors at
        // its top and bottom keep the pill in view without taking space in the list.
        this.$top_anchor = $.make('div', { className: 'NB-new-stories-indicator-anchor NB-top' });
        this.$bottom_anchor = $.make('div', { className: 'NB-new-stories-indicator-anchor NB-bottom' });
        this.$container.prepend(this.$top_anchor).append(this.$bottom_anchor);
        this.$top_anchor.append(this.$el);
        this.$row = $.make('div', { className: 'NB-new-stories-row', role: 'button', tabindex: 0 }, [
            $.make('div', { className: 'NB-new-stories-row-inner' }, [
                $.make('span', { className: 'NB-new-stories-indicator-icon', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-new-stories-row-label' })
            ])
        ]);
        this.$row.find('.NB-new-stories-indicator-icon').html(this.$('.NB-new-stories-indicator-icon').html());
        this.$row.on('click', _.bind(this.on_click, this)).on('keydown', _.bind(this.on_keydown, this));
        return this;
    },

    show: function (count, at_bottom) {
        if (!count) return this.hide();
        var moved = this.at_bottom != !!at_bottom;
        this.count = count;
        this.at_bottom = !!at_bottom;
        var label = interpolate(ngettext("%(count)s new story", "%(count)s new stories", count),
            { count: Inflector.commas(count) }, true);
        this.$('.NB-new-stories-indicator-label').text(label);
        this.$el.attr('aria-label', label).toggleClass('NB-at-bottom', this.at_bottom);
        this.$row.find('.NB-new-stories-row-label').text(label);
        this.$row.attr('aria-label', label).toggleClass('NB-at-bottom', this.at_bottom);
        if (moved) {
            this.$el.removeClass('NB-visible');
            (this.at_bottom ? this.$bottom_anchor : this.$top_anchor).append(this.$el);
        }
        this.place_row();
        if (this.hidden_by_scrolling) {
            this.schedule_return();
        } else {
            this.slide_in();
        }
    },

    hide: function (options) {
        var should_collapse = options && options.animate_collapse && !this.row_collapsing &&
            this.$row && this.$row[0].isConnected && !this.at_bottom &&
            this.current_scroll_top() <= 1 && this.can_animate_row_collapse();
        this.count = 0;
        this.reset_scrolling();
        this.$el.removeClass('NB-visible');
        if (should_collapse) {
            this.collapse_row_and_detach();
            return;
        }
        if (this.row_collapsing) {
            if (options && options.immediate) {
                this.cancel_row_animation();
                this.place_row();
            }
            return;
        }
        this.place_row();
    },

    can_animate_row_collapse: function () {
        if (!this.$row || !this.$row[0] || !this.$row[0].animate) return false;
        if (NEWSBLUR.motion && !NEWSBLUR.motion.fade_duration(150)) return false;
        var reduced = NEWSBLUR.motion ?
            NEWSBLUR.motion.reduced() :
            (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
        return !reduced;
    },

    scroll_container: function () {
        if ($('body').hasClass('NB-mobile-page-scroll')) return $(window);
        return (NEWSBLUR.reader && NEWSBLUR.reader.$s && NEWSBLUR.reader.$s.$story_titles) || this.$container;
    },

    current_scroll_top: function () {
        return this.scroll_container().scrollTop();
    },

    cancel_row_animation: function () {
        var animations = this.row_animations || [];
        this.row_animations = [];
        this.row_growing = false;
        this.row_collapsing = false;
        if (this.$row && this.$row[0]) this.$row[0].style.pointerEvents = '';
        _.each(animations, function (animation) {
            animation.cancel();
        });
    },

    // new_stories_indicator_view.js: collapses the tapped inline row upward at the same 320ms pace motion.js
    // unfolds the arriving story rows downward, so the list below never snaps to y=0 between click and arrival.
    collapse_row_and_detach: function () {
        var row = this.$row && this.$row[0];
        if (!row) return;
        var inner = this.$row.children('.NB-new-stories-row-inner')[0];
        var height = row.getBoundingClientRect().height;
        var computed = getComputedStyle(row);
        var border_width = computed.borderBottomWidth || '1px';
        var start_opacity = parseFloat(computed.opacity);
        if (!_.isFinite(start_opacity)) start_opacity = 1;
        this.cancel_row_animation();
        if (!height || !row.animate) {
            this.$row.detach();
            return;
        }
        this.row_collapsing = true;
        row.style.pointerEvents = 'none';
        var timing = {
            duration: 320,
            easing: 'cubic-bezier(.22, 1, .36, 1)',
            fill: 'forwards'
        };
        var row_anim = row.animate([
            { height: height + 'px', opacity: start_opacity, borderBottomWidth: border_width },
            { height: '0px', opacity: 0, borderBottomWidth: '0px' }
        ], timing);
        var animations = [row_anim];
        if (inner && inner.animate) {
            animations.push(inner.animate([
                { transform: 'translateY(0)' },
                { transform: 'translateY(' + (-height) + 'px)' }
            ], timing));
        }
        this.row_animations = animations;
        var finish = _.bind(function () {
            if (this.row_animations !== animations) return;
            this.row_collapsing = false;
            this.row_animations = [];
            row.style.pointerEvents = '';
            _.each(animations, function (animation) {
                animation.cancel();
            });
            this.$row.detach();
        }, this);
        row_anim.addEventListener('finish', finish);
    },

    // new_stories_indicator_view.js: grows the inline row from the top edge while its inner content slides down
    // inside the overflow clip, matching motion.js's ARRIVAL_DURATION (320ms) and ARRIVAL_EASING so the story
    // titles below push down smoothly instead of snapping.
    animate_row_in: function (resume_from) {
        var row = this.$row && this.$row[0];
        if (!row || !row.animate) return;
        if (NEWSBLUR.motion && !NEWSBLUR.motion.fade_duration(150)) return;
        var reduced = NEWSBLUR.motion ?
            NEWSBLUR.motion.reduced() :
            (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
        if (reduced) {
            var fade = row.animate([{ opacity: 0 }, { opacity: 1 }], {
                duration: 150,
                easing: 'ease-out',
                fill: 'backwards'
            });
            var fade_animations = [fade];
            this.row_animations = fade_animations;
            var finish_fade = _.bind(function () {
                if (this.row_animations !== fade_animations) return;
                this.row_animations = [];
            }, this);
            fade.addEventListener('finish', finish_fade);
            fade.addEventListener('cancel', finish_fade);
            return;
        }
        var inner = this.$row.children('.NB-new-stories-row-inner')[0];
        var height = row.offsetHeight;
        if (!height) return;
        var border_prop = this.at_bottom ? 'borderTopWidth' : 'borderBottomWidth';
        var border_width = getComputedStyle(row)[border_prop] || '1px';
        var start_height = resume_from ? Math.min(Math.max(resume_from.height, 0), height) : 0;
        var start_opacity = resume_from && _.isFinite(resume_from.opacity) ? resume_from.opacity : 0;
        var start_border = resume_from ? resume_from.border_width : '0px';
        var row_from = { height: start_height + 'px', opacity: start_opacity };
        var row_to = { height: height + 'px', opacity: 1 };
        row_from[border_prop] = start_border;
        row_to[border_prop] = border_width;
        var timing = {
            duration: 320,
            easing: 'cubic-bezier(.22, 1, .36, 1)',
            fill: 'backwards'
        };
        this.row_growing = true;
        var row_anim = row.animate([row_from, row_to], timing);
        var animations = [row_anim];
        if (inner && inner.animate) {
            animations.push(inner.animate([
                { transform: 'translateY(' + (-(height - start_height)) + 'px)' },
                { transform: 'translateY(0)' }
            ], timing));
        }
        this.row_animations = animations;
        var finish = _.bind(function () {
            if (this.row_animations !== animations) return;
            this.row_growing = false;
            this.row_animations = [];
        }, this);
        row_anim.addEventListener('finish', finish);
        row_anim.addEventListener('cancel', finish);
    },

    // new_stories_indicator_view.js: the row is in the list while stories are waiting. Adding or removing it above
    // the stories being read keeps them where they are on screen.
    place_row: function () {
        var wanted = !!this.count;
        if (!wanted && this.row_collapsing) return;
        var $titles = this.$container.find('.NB-story-titles').first();
        var placed = this.$row[0].isConnected;
        var in_place = placed && (this.at_bottom ? this.$row.parent().is($titles) : this.$row.next().is($titles));
        var was_collapsing = this.row_collapsing;
        if (wanted == placed && (!wanted || in_place) && !was_collapsing) {
            if (!wanted) this.cancel_row_animation();
            return;
        }
        var resume_from = null;
        if (was_collapsing && wanted && !this.at_bottom && placed) {
            var computed = getComputedStyle(this.$row[0]);
            resume_from = {
                height: this.$row[0].getBoundingClientRect().height,
                opacity: parseFloat(computed.opacity),
                border_width: computed.borderBottomWidth || '0px'
            };
        }
        var titles_top = $titles.length ? $titles[0].getBoundingClientRect().top : 0;
        var $scroller = this.scroll_container();
        var scroll_top = this.current_scroll_top();
        this.cancel_row_animation();
        this.$row.detach();
        if (wanted && $titles.length) {
            if (!this.at_bottom) {
                $titles.before(this.$row);
            } else {
                var $end = $titles.children('.NB-end-line').first();
                if ($end.length) $end.before(this.$row); else $titles.append(this.$row);
            }
        }
        var shift = $titles.length ? $titles[0].getBoundingClientRect().top - titles_top : 0;
        if (shift && scroll_top > 0) {
            // new_stories_indicator_view.js: browsers without scroll anchoring would otherwise move the stories.
            $scroller.scrollTop($scroller.scrollTop() + shift);
        }
        // new_stories_indicator_view.js: the scroll this shift makes, or the browser's scroll anchoring makes for it,
        // isn't the reader scrolling, so note_scroll lets it pass.
        var settled_top = this.current_scroll_top();
        this.own_scroll_top = settled_top != scroll_top ? settled_top : null;
        if (wanted && $titles.length && (!placed || was_collapsing) &&
                ((!this.at_bottom && scroll_top <= 0) || (this.at_bottom && this.row_on_screen()))) {
            this.animate_row_in(resume_from);
        }
    },

    slide_in: function () {
        if (this.$el.hasClass('NB-visible') || this.row_on_screen()) return;
        // new_stories_indicator_view.js: the next frame, so the CSS transition runs instead of snapping in.
        _.defer(_.bind(function () {
            if (this.count && !this.hidden_by_scrolling && !this.row_on_screen()) this.$el.addClass('NB-visible');
        }, this));
    },

    // new_stories_indicator_view.js: whether any of the row shows in the list's viewport, below a phone's bars.
    row_on_screen: function () {
        if (!this.$row || !this.$row[0].isConnected) return false;
        if (this.row_growing) {
            // new_stories_indicator_view.js: at t=0 of the grow animation, height is 0px so rect.bottom equals top;
            // keep the pill suppressed while the row grows into view.
            if (this.at_bottom || this.current_scroll_top() <= 1) return true;
        }
        var rect = this.$row[0].getBoundingClientRect();
        var top, bottom;
        if ($('body').hasClass('NB-mobile-page-scroll')) {
            top = parseFloat(getComputedStyle(this.$top_anchor[0]).top) || 0;
            bottom = window.innerHeight;
        } else {
            var pane = this.$container[0].getBoundingClientRect();
            top = pane.top;
            bottom = pane.bottom;
        }
        return rect.bottom > top + 1 && rect.top < bottom - 1;
    },

    // new_stories_indicator_view.js: the pill gives way to the row while the row is on screen.
    sync_with_row: function () {
        if (!this.count || this.hidden_by_scrolling) return;
        if (this.row_on_screen()) {
            this.$el.removeClass('NB-visible');
        } else {
            this.slide_in();
        }
    },

    reset_scrolling: function () {
        this.hidden_by_scrolling = false;
        clearTimeout(this.hide_timer);
        this.hide_timer = null;
        clearTimeout(this.return_timer);
        this.return_timer = null;
    },

    // new_stories_indicator_view.js: the first scroll away from the visible pill starts its countdown, and every
    // scroll restarts the idle wait of a pill that scrolling hid.
    note_scroll: function () {
        var scroll_top = this.current_scroll_top();
        var own_scroll = this.own_scroll_top !== null && scroll_top == this.own_scroll_top;
        this.own_scroll_top = null;
        if (own_scroll) {
            // new_stories_indicator_view.js: place_row's shift starts no countdown and doesn't restart the idle wait.
            this.last_scroll_top = scroll_top;
            return;
        }
        var previous_top = this.last_scroll_top;
        this.last_scroll_top = scroll_top;
        this.last_scroll_at = Date.now();
        if (!this.count) return;
        if (this.hidden_by_scrolling) return this.schedule_return();
        this.sync_with_row();
        if (this.hide_timer || previous_top === null || !this.$el.hasClass('NB-visible')) return;
        var away = this.at_bottom ? scroll_top < previous_top : scroll_top > previous_top;
        if (!away) return;
        this.hide_timer = setTimeout(_.bind(function () {
            this.hide_timer = null;
            if (!this.count || !this.$el.hasClass('NB-visible')) return;
            this.hidden_by_scrolling = true;
            this.hidden_at = Date.now();
            this.$el.removeClass('NB-visible');
            this.schedule_return();
        }, this), NEWSBLUR.reader.constants.REALTIME_PILL_HIDE_AFTER_SCROLLING);
    },

    // new_stories_indicator_view.js: the idle wait counts from the later of the pill hiding and the last scroll, so
    // the scroll that started its countdown doesn't shorten the wait.
    schedule_return: function () {
        clearTimeout(this.return_timer);
        var idle = NEWSBLUR.reader.constants.REALTIME_PILL_RETURN_AFTER_IDLE;
        var still_since = Math.max(this.last_scroll_at, this.hidden_at || 0);
        var wait = Math.max(0, still_since + idle - Date.now());
        this.return_timer = setTimeout(_.bind(function () {
            this.return_timer = null;
            if (!this.count || Date.now() - Math.max(this.last_scroll_at, this.hidden_at || 0) < idle) return;
            this.hidden_by_scrolling = false;
            this.slide_in();
        }, this), wait);
    },

    on_click: function (e) {
        e.preventDefault();
        if (!this.count) return;
        this.hide({ animate_collapse: true });
        NEWSBLUR.reader.insert_realtime_new_stories();
    },

    on_keydown: function (e) {
        if (e.which == 13 || e.which == 32) this.on_click(e);
    }

});
