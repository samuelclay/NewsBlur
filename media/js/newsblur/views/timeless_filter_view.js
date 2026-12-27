// timeless_filter_view.js: Filter bar, topic steering pills, and adaptive dwell/scroll tracker for Timeless Reads.
NEWSBLUR.timeless_tracker = {
    current: null,
    rereads: {},
    _scroll_bound: false,
    _mobile_scroller: null,
    _window_focused: true,
    _bfcache_story: null,

    _is_active: function () {
        var page_hidden = typeof document !== 'undefined' && !!document.hidden;
        if (page_hidden) return false;
        if (!this._window_focused) return false;
        if (NEWSBLUR.ReadTimeTracker) {
            if (NEWSBLUR.ReadTimeTracker.is_page_visible === false) return false;
            if (NEWSBLUR.ReadTimeTracker.is_window_focused === false) return false;
        }
        return true;
    },

    _pause_active: function () {
        if (!this.current || this.current.active_since === null) return;
        this.current.active_ms += Math.max(0, Date.now() - this.current.active_since);
        this.current.active_since = null;
    },

    _resume_active: function () {
        if (!this.current || this.current.active_since !== null) return;
        if (!this._is_active()) return;
        this.current.active_since = Date.now();
    },

    start_reading: function (story, options) {
        if (!story || !story.get('timeless')) return;
        var hash = story.get('story_hash');
        if (!hash) return;
        if (this.current && this.current.story_hash === hash) return;

        this.flush();

        var is_bfcache_resume = !!(options && options.bfcache_resume);
        var seen_count = this.rereads[hash] || 0;
        if (!is_bfcache_resume) {
            this.rereads[hash] = seen_count + 1;
        }
        this._bind_scroll();
        if (NEWSBLUR.app && NEWSBLUR.app.mobile && NEWSBLUR.app.mobile.active && NEWSBLUR.app.mobile.page_scroller) {
            this.set_mobile_scroller(NEWSBLUR.app.mobile.page_scroller('story'));
        }
        this.current = {
            story: story,
            story_hash: hash,
            started_at: Date.now(),
            active_ms: 0,
            active_since: this._is_active() ? Date.now() : null,
            max_depth: 0,
            rereads: is_bfcache_resume ? Math.max(0, seen_count - 1) : seen_count,
            opened: true,
            started_saved: !!story.get('starred'),
            started_shared: !!story.get('shared'),
            saved: false,
            shared: false
        };
    },

    mark_action: function (story_hash, action) {
        if (!this.current || this.current.story_hash !== story_hash) return;
        if (action === 'saved') this.current.saved = true;
        if (action === 'shared') this.current.shared = true;
    },

    _active_story_el: function (container) {
        if (!this.current) return null;
        var story = this.current.story;
        var candidates = [];
        if (story) {
            if (story.story_view && story.story_view.el) candidates.push(story.story_view.el);
            if (story.latest_story_detail_view && story.latest_story_detail_view.el) {
                candidates.push(story.latest_story_detail_view.el);
            }
            if (story.inline_story_detail_view && story.inline_story_detail_view.el) {
                candidates.push(story.inline_story_detail_view.el);
            }
        }
        for (var i = 0; i < candidates.length; i++) {
            var node = candidates[i];
            if (node && (!container.contains || container.contains(node))) return node;
        }
        if (container && container.querySelector) {
            return container.querySelector('.NB-feed-story.NB-selected');
        }
        return null;
    },

    _record_scroll_depth: function (el) {
        if (!this.current || !el) return;
        var mobile = NEWSBLUR.app && NEWSBLUR.app.mobile;
        var use_page_scroll = !!(mobile && mobile.page_scrolls && mobile.page_scrolls(el));
        var depth = null;
        // timeless_filter_view.js: In desktop multi-story article streams (.NB-feed-stories-container /
        // .NB-feed-stories), measure progress relative to the active essay's own bounding box so
        // finishing the first essay reports 1.0 and opening a later essay starts at 0.0 regardless of pagination.
        var is_desktop_stream = !use_page_scroll && el !== this._mobile_scroller &&
            el.classList && el.classList.contains &&
            (el.classList.contains('NB-feed-stories-container') || el.classList.contains('NB-feed-stories'));
        if (is_desktop_stream && el.getBoundingClientRect) {
            var story_el = this._active_story_el(el);
            if (story_el && story_el.getBoundingClientRect) {
                var container_rect = el.getBoundingClientRect();
                var story_rect = story_el.getBoundingClientRect();
                var viewport_height = container_rect.height || el.clientHeight || 0;
                var story_height = story_rect.height || 0;
                if (story_height > 0 && viewport_height > 0) {
                    var story_top_in_container = story_rect.top - container_rect.top;
                    if (story_height <= viewport_height) {
                        depth = (story_top_in_container + story_height <= viewport_height + 24 &&
                            story_rect.bottom > container_rect.top) ? 1 : 0;
                    } else {
                        var scrolled_into_story = -story_top_in_container;
                        var scrollable_story = Math.max(1, story_height - viewport_height);
                        depth = Math.min(1, Math.max(0, scrolled_into_story / scrollable_story));
                    }
                }
            }
        }
        if (depth === null) {
            var scroll_top;
            var scrollable;
            if (use_page_scroll && typeof document !== 'undefined' && document.documentElement) {
                scroll_top = typeof window !== 'undefined' ? (window.scrollY || 0) : (el.scrollTop || 0);
                scrollable = Math.max(1, (document.documentElement.scrollHeight || 0) - (window.innerHeight || 0));
            } else {
                scroll_top = el.scrollTop || 0;
                scrollable = Math.max(1, (el.scrollHeight || 0) - (el.clientHeight || 0));
            }
            depth = Math.min(1, Math.max(0, scroll_top / scrollable));
        }
        if (depth > this.current.max_depth) {
            this.current.max_depth = depth;
        }
    },

    // timeless_filter_view.js: Track scroll depth on the active MobileStoryPager page only,
    // rebinding across page rotation and ignoring prefetched previous/next neighbors.
    set_mobile_scroller: function (el) {
        var next_el = el || null;
        if (this._mobile_scroller === next_el) return;
        if (this._mobile_scroller) {
            $(this._mobile_scroller).off('scroll.timeless_tracker_mobile');
        }
        this._mobile_scroller = next_el;
        if (this._mobile_scroller) {
            var self = this;
            var target = this._mobile_scroller;
            $(target).on('scroll.timeless_tracker_mobile', function () {
                self._record_scroll_depth(target);
            });
        }
    },

    _bind_scroll: function () {
        if (this._scroll_bound) return;
        this._scroll_bound = true;
        var self = this;
        var $container = $('.NB-feed-stories-container, .NB-feed-stories, .NB-text-view, .NB-story-pane');
        $container.on('scroll.timeless_tracker', function () {
            self._record_scroll_depth(this);
        });
        if (typeof document !== 'undefined') {
            $(document).on('visibilitychange.timeless_tracker', function () {
                if (document.hidden) {
                    self._pause_active();
                } else {
                    self._resume_active();
                }
            });
        }
        $(window).on('blur.timeless_tracker', function () {
            self._window_focused = false;
            self._pause_active();
        });
        $(window).on('focus.timeless_tracker', function () {
            self._window_focused = true;
            self._resume_active();
        });
        $(window).on('beforeunload.timeless_tracker pagehide.timeless_tracker', function () {
            if (self.current && self.current.story) {
                self._bfcache_story = self.current.story;
            }
            self.flush(true);
        });
        // timeless_filter_view.js: When returning via browser back/forward cache (bfcache),
        // restart reading telemetry for the visible selected essay while excluding away time.
        $(window).on('pageshow.timeless_tracker', function (e) {
            var orig = e && e.originalEvent ? e.originalEvent : e;
            if (!orig || !orig.persisted || self.current) return;
            var story = (NEWSBLUR.reader && NEWSBLUR.reader.active_story) || self._bfcache_story;
            self._bfcache_story = null;
            if (!story || !story.get || !story.get('timeless')) return;
            if (typeof document === 'undefined' || !document.hidden) {
                self._window_focused = (typeof document !== 'undefined' && typeof document.hasFocus === 'function')
                    ? document.hasFocus()
                    : true;
            }
            self.start_reading(story, { bfcache_resume: true });
        });
    },

    flush: function (use_beacon) {
        if (!use_beacon) {
            this._bfcache_story = null;
        }
        if (!this.current || !NEWSBLUR.Globals.is_authenticated) {
            this.current = null;
            return;
        }
        this._pause_active();
        var entry = this.current;
        this.current = null;
        var elapsed = Math.max(0, Math.round(entry.active_ms));
        // timeless_filter_view.js: Re-sample the live story model on flush so saves and shares
        // made during the reading session are always reported (even on a brief save-and-leave).
        var story = entry.story;
        var saved = !!(entry.saved || (story && story.get && story.get('starred')));
        var shared = !!(entry.shared || (story && story.get && story.get('shared')));
        var newly_acted = (saved && !entry.started_saved) || (shared && !entry.started_shared);
        if (elapsed < 600 && !newly_acted) return;

        var payload = {
            story_hash: entry.story_hash,
            dwell_ms: elapsed,
            read_ms: elapsed,
            depth: Math.round(entry.max_depth * 1000) / 1000,
            rereads: entry.rereads,
            opened: entry.opened ? 'true' : 'false',
            saved: saved ? 'true' : 'false',
            shared: shared ? 'true' : 'false'
        };

        if (use_beacon && navigator.sendBeacon) {
            var form = new URLSearchParams(payload);
            navigator.sendBeacon('/timeless/telemetry', form);
        } else {
            NEWSBLUR.assets.record_timeless_telemetry(payload);
        }
    }
};

NEWSBLUR.Views.TimelessFilterView = Backbone.View.extend({

    className: 'NB-timeless-filter-bar',

    events: {
        'submit .NB-timeless-search-form': 'submit_search',
        'click .NB-timeless-search-clear': 'clear_search',
        'focus .NB-timeless-search-input': 'open_recent_searches',
        'click .NB-timeless-search-input': 'open_recent_searches',
        'input .NB-timeless-search-input': 'filter_recent_searches',
        'blur .NB-timeless-search-input': 'close_recent_searches',
        'keydown .NB-timeless-search-input': 'keydown_search_input',
        'mousedown .NB-timeless-search-dropdown': 'prevent_dropdown_blur',
        'click .NB-timeless-recent-item': 'select_recent_search',
        'click .NB-timeless-recent-remove': 'remove_recent_search',
        'click .NB-timeless-recent-clear': 'clear_recent_searches',
        'click .NB-timeless-sort-btn': 'click_sort',
        'click .NB-timeless-time-btn': 'click_reading_time',
        'click .NB-timeless-pill': 'click_pill',
        'submit .NB-timeless-custom-form': 'submit_custom_interest',
        'click .NB-timeless-pills-clear': 'clear_interests',
        'click .NB-timeless-pills-toggle': 'toggle_pills_drawer',
        'click .NB-timeless-archive-upgrade': 'open_upgrade',
        'keydown input': 'stop_reader_shortcuts',
        'keypress input': 'stop_reader_shortcuts'
    },

    initialize: function () {
        this.pills_expanded = false;
        this.recent_open = false;
        this.recent_active_index = -1;
    },

    render: function () {
        var state = NEWSBLUR.reader.timeless_state || {};
        var data = NEWSBLUR.assets.timeless_meta || {};
        var profile = data.profile || {};
        var is_archive = !!NEWSBLUR.Globals.is_archive;
        var sort = state.sort || (is_archive ? 'for_you' : 'top');
        var reading_time = state.reading_time || 'all';
        var query = state.query || '';
        var boosted = profile.boosted_themes || [];
        var muted = profile.muted_themes || [];
        var custom = profile.custom_interests || [];
        var active_tags = state.tags || [];
        var starters = data.starter_pills || [
            'AI', 'AI Safety', 'Systems', 'Programming', 'Math', 'Biology',
            'Startups', 'Economics', 'Design', 'Writing', 'History', 'Philosophy',
            'Psychology', 'Cities', 'Learning', 'Deep Dive', 'Personal Essay', 'Craft'
        ];
        var active_interest_keys = {};
        _.each(boosted.concat(muted, custom, active_tags), function (l) {
            var k = String(l || '').toLowerCase();
            if (k) active_interest_keys[k] = true;
        });
        var active_interest_count = _.keys(active_interest_keys).length;

        var $search_form = $.make('form', { className: 'NB-timeless-search-form' }, [
            $.make('input', {
                type: 'search',
                className: 'NB-timeless-search-input',
                autocomplete: 'off',
                placeholder: is_archive
                    ? gettext('Search essays by theme, idea, or question…')
                    : gettext('Filter by keyword (Archive unlocks semantic search)…'),
                value: query,
                'aria-label': gettext('Search Timeless Reads'),
                'aria-autocomplete': 'list',
                'aria-expanded': 'false'
            }),
            query ? $.make('button', {
                type: 'button',
                className: 'NB-timeless-search-clear',
                title: gettext('Clear search')
            }, '×') : null,
            $.make('button', { type: 'submit', className: 'NB-timeless-search-submit' },
                is_archive ? gettext('Search by description') : gettext('Search')),
            $.make('div', {
                className: 'NB-timeless-search-dropdown',
                role: 'listbox',
                'aria-label': gettext('Recent searches')
            })
        ]);

        var sort_items = [
            { key: 'for_you', label: gettext('For You'), archive: true },
            { key: 'top', label: gettext('Top Saved') },
            { key: 'shuffle', label: gettext('Shuffle') },
            { key: 'unread', label: gettext('Unread') }
        ];
        var $sort_group = $.make('div', { className: 'NB-timeless-segmented', role: 'group', 'aria-label': gettext('Sort essays') },
            _.map(sort_items, function (item) {
                var active = sort === item.key;
                var locked = item.archive && !is_archive;
                return $.make('button', {
                    type: 'button',
                    className: 'NB-timeless-sort-btn' + (active ? ' NB-active' : '') + (locked ? ' NB-locked' : ''),
                    'data-sort': item.key,
                    'aria-pressed': active ? 'true' : 'false'
                }, [
                    item.label,
                    locked ? $.make('span', { className: 'NB-timeless-lock-badge' }, gettext('Archive')) : null
                ]);
            })
        );

        var time_items = [
            { key: 'all', label: gettext('Any length') },
            { key: 'short', label: gettext('<5m') },
            { key: 'medium', label: gettext('5–15m') },
            { key: 'long', label: gettext('15m+') }
        ];
        var $time_group = $.make('div', { className: 'NB-timeless-segmented NB-timeless-time-group', role: 'group', 'aria-label': gettext('Reading time') },
            _.map(time_items, function (item) {
                var active = reading_time === item.key;
                return $.make('button', {
                    type: 'button',
                    className: 'NB-timeless-time-btn' + (active ? ' NB-active' : ''),
                    'data-time': item.key,
                    'aria-pressed': active ? 'true' : 'false'
                }, item.label);
            })
        );

        var $toggle_btn = $.make('button', {
            type: 'button',
            className: 'NB-timeless-pills-toggle' + (active_interest_count ? ' NB-has-active' : ''),
            'aria-expanded': this.pills_expanded ? 'true' : 'false'
        }, active_interest_count
            ? gettext('Themes') + ' · ' + active_interest_count
            : gettext('Themes & Tags'));

        var $controls_row = $.make('div', { className: 'NB-timeless-controls-row' }, [
            $sort_group,
            $time_group,
            $toggle_btn
        ]);

        // timeless_filter_view.js: Keep starter pills in stable order so clicking to rotate
        // neutral -> boost (thumbs up) -> mute (thumbs down) -> neutral happens in place,
        // followed by any custom or extra active tags.
        var boosted_map = {};
        var muted_map = {};
        var custom_map = {};
        var filter_map = {};
        _.each(boosted, function (l) { var k = String(l || '').toLowerCase(); if (k) boosted_map[k] = true; });
        _.each(muted, function (l) { var k = String(l || '').toLowerCase(); if (k) muted_map[k] = true; });
        _.each(custom, function (l) { var k = String(l || '').toLowerCase(); if (k) custom_map[k] = true; });
        _.each(active_tags, function (l) { var k = String(l || '').toLowerCase(); if (k) filter_map[k] = true; });

        var all_pills = [];
        var seen_lower = {};
        var push_pill = function (label) {
            var trimmed = $.trim(String(label || ''));
            var key = trimmed.toLowerCase();
            if (!key || seen_lower[key]) return;
            seen_lower[key] = true;
            var status = 'neutral';
            var mode = 'boost';
            if (muted_map[key]) {
                status = 'mute';
                mode = 'mute';
            } else if (custom_map[key]) {
                status = 'boost';
                mode = 'custom';
            } else if (boosted_map[key]) {
                status = 'boost';
                mode = 'boost';
            } else if (filter_map[key]) {
                status = 'filter';
                mode = 'boost';
            }
            all_pills.push({ label: trimmed, status: status, mode: mode });
        };
        _.each(starters, push_pill);
        _.each(custom, push_pill);
        _.each(boosted, push_pill);
        _.each(active_tags, push_pill);
        _.each(muted, push_pill);

        // timeless_filter_view.js: Keep the Themes drawer collapsed until explicitly opened,
        // even when active boosted/muted themes exist (the toggle badge already shows the count).
        var $pills_drawer = $.make('div', {
            className: 'NB-timeless-pills-drawer' + (this.pills_expanded ? ' NB-open' : '')
        }, [
            $.make('div', { className: 'NB-timeless-pills-list' },
                _.map(all_pills, function (pill) {
                    var is_boosted = pill.status === 'boost' || pill.status === 'filter';
                    var is_muted = pill.status === 'mute';
                    var cls = 'NB-timeless-pill' + (is_boosted ? ' NB-boosted' : '') + (is_muted ? ' NB-muted' : '');
                    var ico_cls = 'NB-timeless-ico NB-timeless-topic-ico ' + (is_muted ? 'NB-timeless-ico-down' : 'NB-timeless-ico-up');
                    var tooltip;
                    if (is_archive) {
                        tooltip = is_boosted
                            ? gettext('Boosted — click to mute this topic')
                            : (is_muted ? gettext('Muted — click to clear') : gettext('Click to boost this topic'));
                    } else {
                        tooltip = is_boosted
                            ? gettext('Filtered — click to clear')
                            : gettext('Click to filter by this topic');
                    }
                    return $.make('button', {
                        type: 'button',
                        className: cls,
                        'data-label': pill.label,
                        'data-status': pill.status,
                        'data-mode': pill.mode,
                        'aria-pressed': (is_boosted || is_muted) ? 'true' : 'false',
                        title: tooltip
                    }, [
                        $.make('span', { dir: 'auto' }).text(String(pill.label || '')),
                        $.make('span', { className: ico_cls, 'aria-hidden': 'true' })
                    ]);
                })
            ),
            $.make('div', { className: 'NB-timeless-pills-footer' }, [
                is_archive ? $.make('form', { className: 'NB-timeless-custom-form' }, [
                    $.make('input', {
                        type: 'text',
                        className: 'NB-timeless-custom-input',
                        maxlength: 40,
                        placeholder: gettext('Add a custom theme (e.g. urbanism, craft)…')
                    }),
                    $.make('button', { type: 'submit', className: 'NB-timeless-custom-add' }, gettext('Add'))
                ]) : null,
                active_interest_count ? $.make('button', {
                    type: 'button',
                    className: 'NB-timeless-pills-clear'
                }, gettext('Clear filters')) : null
            ])
        ]);

        var $archive_callout = null;
        if (data.archive_required && !is_archive) {
            var msg = data.archive_feature === 'timeless_semantic_search'
                ? gettext('Showing keyword matches. Upgrade to Premium Archive for semantic search and adaptive For You ranking.')
                : gettext('Showing Top Saved essays. Upgrade to Premium Archive for adaptive For You ranking and custom theme steering.');
            $archive_callout = $.make('div', { className: 'NB-timeless-archive-banner' }, [
                $.make('span', { className: 'NB-timeless-archive-text' }, msg),
                $.make('a', { href: '#', className: 'NB-timeless-archive-upgrade' }, gettext('Upgrade to Archive'))
            ]);
        }

        this.recent_open = false;
        this.recent_active_index = -1;
        this.$el.empty().append($search_form, $controls_row, $pills_drawer, $archive_callout);
        return this;
    },

    _recent_searches: function () {
        if (!NEWSBLUR.Globals.is_authenticated) return [];
        var raw = (NEWSBLUR.assets.timeless_meta && NEWSBLUR.assets.timeless_meta.recent_searches) ||
            (NEWSBLUR.assets.timeless_themes_data && NEWSBLUR.assets.timeless_themes_data.recent_searches) || [];
        var out = [];
        _.each(raw, function (item) {
            if (!item) return;
            var q = _.isString(item) ? $.trim(item) : $.trim(item.query || '');
            if (!q) return;
            out.push({
                query: q,
                semantic_active: !_.isString(item) && !!item.semantic_active,
                result_count: !_.isString(item) ? (item.result_count || 0) : 0
            });
        });
        return out;
    },

    _set_recent_searches: function (items) {
        if (NEWSBLUR.assets.timeless_meta) {
            NEWSBLUR.assets.timeless_meta.recent_searches = items;
        }
        if (NEWSBLUR.assets.timeless_themes_data) {
            NEWSBLUR.assets.timeless_themes_data.recent_searches = items;
        }
    },

    _filtered_recent_searches: function (draft) {
        var all = this._recent_searches();
        var needle = $.trim(draft || '').toLowerCase();
        if (!needle) return all;
        return _.filter(all, function (item) {
            return item.query.toLowerCase().indexOf(needle) !== -1;
        });
    },

    _render_recent_dropdown: function (draft) {
        var items = this._filtered_recent_searches(draft);
        var $dropdown = this.$('.NB-timeless-search-dropdown');
        var $input = this.$('.NB-timeless-search-input');
        if (!items.length) {
            this.recent_open = false;
            this.recent_active_index = -1;
            $dropdown.removeClass('NB-open').empty();
            $input.attr('aria-expanded', 'false');
            return;
        }
        if (this.recent_active_index >= items.length) {
            this.recent_active_index = -1;
        }
        var active_idx = this.recent_active_index;
        var $header = $.make('div', { className: 'NB-timeless-recent-header' }, [
            $.make('span', { className: 'NB-timeless-recent-title' }).text(gettext('Recent searches')),
            $.make('button', {
                type: 'button',
                className: 'NB-timeless-recent-clear'
            }).text(gettext('Clear'))
        ]);
        var $rows = _.map(items, function (item, idx) {
            return $.make('div', {
                className: 'NB-timeless-recent-row' + (idx === active_idx ? ' NB-active' : ''),
                role: 'option',
                'aria-selected': idx === active_idx ? 'true' : 'false'
            }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-timeless-recent-item',
                    'data-query': item.query
                }, [
                    $.make('span', { className: 'NB-timeless-ico NB-timeless-ico-history', 'aria-hidden': 'true' }),
                    $.make('span', { className: 'NB-timeless-recent-query' }).text(item.query)
                ]),
                $.make('button', {
                    type: 'button',
                    className: 'NB-timeless-recent-remove',
                    'data-query': item.query,
                    title: gettext('Remove from recent searches'),
                    'aria-label': gettext('Remove from recent searches')
                }, '×')
            ]);
        });
        $dropdown.empty().append($header).append($rows).addClass('NB-open');
        $input.attr('aria-expanded', 'true');
        this.recent_open = true;
    },

    open_recent_searches: function () {
        var draft = this.$('.NB-timeless-search-input').val();
        this.recent_active_index = -1;
        this._render_recent_dropdown(draft);
    },

    filter_recent_searches: function () {
        var draft = this.$('.NB-timeless-search-input').val();
        this.recent_active_index = -1;
        this._render_recent_dropdown(draft);
    },

    close_recent_searches: function () {
        this.recent_open = false;
        this.recent_active_index = -1;
        this.$('.NB-timeless-search-dropdown').removeClass('NB-open');
        this.$('.NB-timeless-search-input').attr('aria-expanded', 'false');
    },

    prevent_dropdown_blur: function (e) {
        // timeless_filter_view.js: Keep the input focused while clicking a recent search or its × button.
        e.preventDefault();
    },

    keydown_search_input: function (e) {
        e.stopPropagation();
        var key = e.which || e.keyCode;
        var draft = this.$('.NB-timeless-search-input').val();
        var items = this._filtered_recent_searches(draft);
        if (key === 27) {
            if (this.recent_open) {
                e.preventDefault();
                this.close_recent_searches();
            }
            return;
        }
        if (key === 40) {
            if (!items.length) return;
            e.preventDefault();
            this.recent_active_index = (this.recent_active_index + 1) % items.length;
            this._render_recent_dropdown(draft);
            return;
        }
        if (key === 38) {
            if (!this.recent_open || !items.length) return;
            e.preventDefault();
            this.recent_active_index = this.recent_active_index <= 0
                ? items.length - 1
                : this.recent_active_index - 1;
            this._render_recent_dropdown(draft);
            return;
        }
        if (key === 13 && this.recent_open && this.recent_active_index >= 0 && this.recent_active_index < items.length) {
            e.preventDefault();
            var chosen = items[this.recent_active_index].query;
            this.$('.NB-timeless-search-input').val(chosen);
            this.close_recent_searches();
            NEWSBLUR.reader.update_timeless_filter({ query: chosen });
        }
    },

    select_recent_search: function (e) {
        e.preventDefault();
        var query = $(e.currentTarget).attr('data-query') || '';
        if (!query) return;
        this.$('.NB-timeless-search-input').val(query);
        this.close_recent_searches();
        NEWSBLUR.reader.update_timeless_filter({ query: query });
    },

    remove_recent_search: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var self = this;
        var query = $(e.currentTarget).attr('data-query') || '';
        if (!query) return;
        var lower = query.toLowerCase();
        var next = _.filter(this._recent_searches(), function (item) {
            return item.query.toLowerCase() !== lower;
        });
        this._set_recent_searches(next);
        this.recent_active_index = -1;
        this._render_recent_dropdown(this.$('.NB-timeless-search-input').val());
        NEWSBLUR.assets.delete_timeless_search_history({ query: query }, function () {
            if (self.recent_open) {
                self._render_recent_dropdown(self.$('.NB-timeless-search-input').val());
            }
        });
    },

    clear_recent_searches: function (e) {
        e.preventDefault();
        e.stopPropagation();
        this._set_recent_searches([]);
        this.close_recent_searches();
        NEWSBLUR.assets.delete_timeless_search_history({ clear_all: 'true' });
    },

    stop_reader_shortcuts: function (e) {
        e.stopPropagation();
    },

    submit_search: function (e) {
        e.preventDefault();
        var query = $.trim(this.$('.NB-timeless-search-input').val());
        this.close_recent_searches();
        NEWSBLUR.reader.update_timeless_filter({ query: query });
    },

    clear_search: function (e) {
        e.preventDefault();
        this.$('.NB-timeless-search-input').val('');
        this.close_recent_searches();
        NEWSBLUR.reader.update_timeless_filter({ query: '' });
    },

    click_sort: function (e) {
        e.preventDefault();
        var $btn = $(e.currentTarget);
        var sort = $btn.data('sort');
        // timeless_filter_view.js: Reflect the active segment immediately while reload is in flight.
        this.$('.NB-timeless-sort-btn').removeClass('NB-active').attr('aria-pressed', 'false');
        $btn.addClass('NB-active').attr('aria-pressed', 'true');
        var patch = { sort: sort };
        if (sort === 'shuffle') {
            patch.shuffle_seed = String(Date.now());
        }
        NEWSBLUR.reader.update_timeless_filter(patch);
    },

    click_reading_time: function (e) {
        e.preventDefault();
        var $btn = $(e.currentTarget);
        var reading_time = $btn.data('time');
        this.$('.NB-timeless-time-btn').removeClass('NB-active').attr('aria-pressed', 'false');
        $btn.addClass('NB-active').attr('aria-pressed', 'true');
        NEWSBLUR.reader.update_timeless_filter({ reading_time: reading_time });
    },

    toggle_pills_drawer: function (e) {
        e.preventDefault();
        this.pills_expanded = !this.pills_expanded;
        this.$('.NB-timeless-pills-drawer').toggleClass('NB-open', this.pills_expanded);
        this.$('.NB-timeless-pills-toggle').attr('aria-expanded', this.pills_expanded ? 'true' : 'false');
    },

    click_pill: function (e) {
        e.preventDefault();
        var self = this;
        var $btn = $(e.currentTarget);
        var label = $btn.data('label');
        var status = $btn.data('status');
        if (!label) return;
        if (NEWSBLUR.Globals.is_archive) {
            var profile = _.clone((NEWSBLUR.assets.timeless_meta && NEWSBLUR.assets.timeless_meta.profile) || {});
            var lower = String(label).toLowerCase();
            var strip_ci = function (arr) {
                return _.reject(arr || [], function (s) { return String(s).toLowerCase() === lower; });
            };
            var boosted_themes = _.clone(profile.boosted_themes || []);
            var muted_themes = _.clone(profile.muted_themes || []);
            var custom_interests = _.clone(profile.custom_interests || []);
            var is_boosted = status === 'boost' || status === 'filter' ||
                _.any(boosted_themes.concat(custom_interests), function (s) { return String(s).toLowerCase() === lower; });
            var is_muted = status === 'mute' ||
                _.any(muted_themes, function (s) { return String(s).toLowerCase() === lower; });

            // timeless_filter_view.js: Rotate neutral -> boost (thumbs up) -> mute (thumbs down) -> clear,
            // matching story_detail_view.js toggle_timeless_story_topic. When an active tag filter
            // pill rotates to mute, drop it from timeless_state.tags so the river is not filtered by a muted tag.
            var params;
            if (is_boosted) {
                params = { label: label, mode: 'mute', action: 'toggle' };
                boosted_themes = strip_ci(boosted_themes);
                custom_interests = strip_ci(custom_interests);
                muted_themes = strip_ci(muted_themes).concat([label]);
                if (NEWSBLUR.reader && NEWSBLUR.reader.timeless_state &&
                        NEWSBLUR.reader.timeless_state.tags && NEWSBLUR.reader.timeless_state.tags.length) {
                    NEWSBLUR.reader.timeless_state.tags = strip_ci(NEWSBLUR.reader.timeless_state.tags);
                }
            } else if (is_muted) {
                params = { label: label, mode: 'mute', action: 'remove' };
                muted_themes = strip_ci(muted_themes);
            } else {
                params = { label: label, mode: 'boost', action: 'toggle' };
                muted_themes = strip_ci(muted_themes);
                boosted_themes = strip_ci(boosted_themes).concat([label]);
            }

            var sync_views = function (next_profile) {
                NEWSBLUR.assets.timeless_meta = _.extend({}, NEWSBLUR.assets.timeless_meta, { profile: next_profile });
                if (self.render) self.render();
                if (NEWSBLUR.app && NEWSBLUR.app.story_titles && NEWSBLUR.app.story_titles.timeless_filter_view &&
                        NEWSBLUR.app.story_titles.timeless_filter_view !== self) {
                    NEWSBLUR.app.story_titles.timeless_filter_view.render();
                }
                if (NEWSBLUR.app && NEWSBLUR.app.story_list && NEWSBLUR.app.story_list.timeless_filter_view &&
                        NEWSBLUR.app.story_list.timeless_filter_view !== self) {
                    NEWSBLUR.app.story_list.timeless_filter_view.render();
                }
                if (NEWSBLUR.assets.stories && NEWSBLUR.assets.stories.each) {
                    NEWSBLUR.assets.stories.each(function (story) {
                        if (story.get('timeless') && story.story_view && story.story_view.render_timeless_bar) {
                            story.story_view.render_timeless_bar();
                        }
                    });
                }
            };

            sync_views(_.extend({}, profile, {
                boosted_themes: boosted_themes,
                muted_themes: muted_themes,
                custom_interests: custom_interests
            }));
            // timeless_filter_view.js: Guard against stale responses when rapidly clicking a tag through states.
            var seq = (NEWSBLUR.assets._timeless_topic_seq || 0) + 1;
            NEWSBLUR.assets._timeless_topic_seq = seq;
            NEWSBLUR.assets.update_timeless_interests(params, function (data) {
                if (seq !== NEWSBLUR.assets._timeless_topic_seq) return;
                if (data && data.profile) {
                    sync_views(data.profile);
                    NEWSBLUR.reader.reload_timeless_stories();
                }
            });
        } else {
            var current_tags = _.clone((NEWSBLUR.reader.timeless_state && NEWSBLUR.reader.timeless_state.tags) || []);
            var idx = _.findIndex(current_tags, function (t) { return t.toLowerCase() === String(label).toLowerCase(); });
            if (idx >= 0) {
                current_tags.splice(idx, 1);
            } else {
                current_tags.push(label);
            }
            NEWSBLUR.reader.update_timeless_filter({ tags: current_tags });
        }
    },

    submit_custom_interest: function (e) {
        e.preventDefault();
        var $input = this.$('.NB-timeless-custom-input');
        var label = $.trim($input.val());
        if (!label) return;
        $input.val('');
        NEWSBLUR.assets.update_timeless_interests({ label: label, mode: 'custom', action: 'toggle' }, function (data) {
            if (data && data.profile) {
                NEWSBLUR.assets.timeless_meta = _.extend({}, NEWSBLUR.assets.timeless_meta, { profile: data.profile });
                NEWSBLUR.reader.reload_timeless_stories();
            }
        });
    },

    clear_interests: function (e) {
        e.preventDefault();
        if (NEWSBLUR.Globals.is_archive) {
            NEWSBLUR.assets.update_timeless_interests({ action: 'clear' }, function (data) {
                if (data && data.profile) {
                    NEWSBLUR.assets.timeless_meta = _.extend({}, NEWSBLUR.assets.timeless_meta, { profile: data.profile });
                }
                NEWSBLUR.reader.update_timeless_filter({ tags: [], query: '', reading_time: 'all' });
            });
        } else {
            NEWSBLUR.reader.update_timeless_filter({ tags: [], query: '', reading_time: 'all' });
        }
    },

    open_upgrade: function (e) {
        e.preventDefault();
        NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'archive' });
    }

});
