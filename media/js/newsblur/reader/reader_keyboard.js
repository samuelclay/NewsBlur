// reader_keyboard.js: Full-featured Keyboard Shortcuts Customizer dialog.
// Lets readers switch keybinding presets (NewsBlur, Google Reader, Feedly,
// Inoreader, Vim), rebind any action to single keys or 2-key sequences,
// resolve conflicts inline, filter/search, undo, and export/import JSON.

NEWSBLUR.ReaderKeyboard = function (options) {
    var defaults = {
        // Wide enough for the two-column shortcut list in keyboard_shortcuts.css.
        width: Math.min(1080, $(window).width() - 48),
        modal_container_class: 'NB-modal-keyboard-container'
    };

    this.options = $.extend({}, defaults, options);
    this.ks = NEWSBLUR.KeyboardShortcuts;
    this.active_category = this.options.tab || 'all';
    this.only_customized = false;
    this.search_query = '';
    this.recording_state = null; // { action_id, index, mode, first_key, conflict, warning, error }
    this.preset_menu_open = false;
    this.pending_preset_switch = null; // target_preset_id when overrides exist
    this.show_io_drawer = false;
    this.undo_state = null; // { message, snapshot }
    this.save_status = 'idle'; // 'idle' | 'saving' | 'saved' | 'error'
    this.save_status_timer = null;
    this.scroll_save_timer = null;
    this.pending_scroll_prefs = null;
    this.bound_capture_keydown = _.bind(this.handle_capture_keydown, this);
    this.bound_modal_keydown = _.bind(this.handle_modal_keydown, this);
    this.bound_outside_click = _.bind(this.handle_outside_click, this);

    this.runner();
};

NEWSBLUR.ReaderKeyboard.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderKeyboard.prototype.constructor = NEWSBLUR.ReaderKeyboard;

_.extend(NEWSBLUR.ReaderKeyboard.prototype, {

    runner: function () {
        this.options.onOpen = _.bind(function () {
            this.resize();
            document.addEventListener('keydown', this.bound_modal_keydown, true);
            document.addEventListener('mousedown', this.bound_outside_click, true);
        }, this);

        this.make_modal();
        this.open_modal();

        this.$modal.on('click', $.rescope(this.handle_click, this));
        this.$modal.on('input', '.NB-ks-search-input', _.bind(this.handle_search_input, this));
        this.$modal.on('input', '.NB-ks-io-textarea', _.bind(this.handle_io_input, this));
        this.$modal.on('change', '.NB-ks-io-file', _.bind(this.handle_io_file, this));
        this.$modal.on('change', '.NB-ks-scroll-radio', _.bind(this.handle_scroll_radio_change, this));
        this.$modal.on('input', '.NB-ks-scroll-range', _.bind(this.handle_scroll_range_input, this));
        this.$modal.on('change', '.NB-ks-scroll-range', _.bind(this.handle_scroll_range_change, this));
        this.render_all();
    },

    handle_modal_closed: function () {
        this.stop_recording();
        this.preset_menu_open = false;
        document.removeEventListener('keydown', this.bound_modal_keydown, true);
        document.removeEventListener('mousedown', this.bound_outside_click, true);
        if (this.save_status_timer) {
            clearTimeout(this.save_status_timer);
            this.save_status_timer = null;
        }
        if (this.scroll_save_timer) {
            clearTimeout(this.scroll_save_timer);
            this.scroll_save_timer = null;
        }
        this.flush_scroll_preferences();
        if (NEWSBLUR.utils && NEWSBLUR.utils.hide_tip) {
            NEWSBLUR.utils.hide_tip();
        }
    },

    is_premium: function () {
        return !!(NEWSBLUR.Globals && NEWSBLUR.Globals.is_premium);
    },

    flash_premium_banner: function () {
        var $banner = $('.NB-ks-top-premium-banner', this.$modal);
        if (!$banner.length) return;
        $banner.removeClass('NB-flash');
        // Force reflow so rapid clicks re-trigger the highlight pulse.
        void $banner[0].offsetWidth;
        $banner.addClass('NB-flash');
    },

    // ============
    // = Building =
    // ============

    make_modal: function () {
        var is_premium = this.is_premium();

        this.$modal = $.make('div', {
            className: 'NB-modal-keyboard NB-modal' + (is_premium ? '' : ' NB-ks-readonly')
        }, [
            $.make('div', { className: 'NB-ks-header' }, [
                $.make('div', { className: 'NB-ks-header-left' }, [
                    $.make('h2', { className: 'NB-modal-title' }, [
                        $.make('div', { className: 'NB-icon' }),
                        $.make('span', { className: 'NB-ks-title-text' }, gettext('Keyboard shortcuts')),
                        $.make('div', { className: 'NB-icon-dropdown' })
                    ]),
                    $.make('div', { className: 'NB-ks-preset-picker' }),
                    $.make('div', { className: 'NB-ks-header-summary' })
                ]),
                $.make('div', { className: 'NB-ks-header-right' }, [
                    $.make('div', { className: 'NB-ks-save-status', role: 'status', 'aria-live': 'polite' }),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-close-btn',
                        'aria-label': gettext('Close keyboard shortcuts')
                    }, '\u00D7')
                ])
            ]),

            (!is_premium && $.make('div', { className: 'NB-ks-top-premium-banner' }, [
                $.make('div', { className: 'NB-ks-top-premium-copy' }, [
                    $.make('span', { className: 'NB-ks-top-premium-badge' }, gettext('Premium')),
                    $.make('span', { className: 'NB-ks-top-premium-text' },
                        gettext('Customizing keyboard shortcuts, presets, and arrow scrolling requires a premium account.'))
                ]),
                $.make('button', {
                    type: 'button',
                    className: 'NB-ks-btn NB-ks-btn-primary NB-ks-btn-sm NB-ks-premium-link'
                }, gettext('Upgrade to Premium'))
            ])),

            $.make('div', { className: 'NB-ks-preset-confirm' }),

            $.make('div', { className: 'NB-ks-toolbar' }, [
                $.make('div', { className: 'NB-ks-categories', role: 'tablist' }),
                $.make('div', { className: 'NB-ks-search-wrap' }, [
                    $.make('span', { className: 'NB-ks-search-icon', 'aria-hidden': 'true' }),
                    $.make('input', {
                        type: 'search',
                        className: 'NB-ks-search-input',
                        placeholder: gettext('Filter actions or keys\u2026'),
                        'aria-label': gettext('Filter keyboard shortcuts')
                    }),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-search-clear',
                        title: gettext('Clear search'),
                        'aria-label': gettext('Clear search')
                    }, '\u00D7')
                ])
            ]),

            $.make('div', { className: 'NB-ks-body' }, [
                $.make('div', { className: 'NB-ks-list' })
            ]),

            $.make('div', { className: 'NB-ks-io-drawer' }),
            $.make('div', { className: 'NB-ks-undo-bar', role: 'status', 'aria-live': 'polite' }),

            $.make('div', { className: 'NB-ks-footer' }, [
                $.make('div', { className: 'NB-ks-footer-left' }, [
                    $.make('span', { className: 'NB-ks-footer-hint' })
                ]),
                $.make('div', { className: 'NB-ks-footer-right' }, [
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-ghost NB-ks-toggle-io'
                    }, gettext('Import / Export')),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-ghost NB-ks-reset-all'
                    }, gettext('Reset to preset')),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-primary NB-ks-done-btn'
                    }, gettext('Done'))
                ])
            ])
        ]);
    },

    // =============
    // = Rendering =
    // =============

    render_all: function () {
        this.render_header_summary();
        this.render_presets();
        this.render_categories();
        this.render_list();
        this.render_io_drawer();
        this.render_undo_bar();
        this.render_footer();
    },

    render_header_summary: function () {
        var modified_count = this.ks.get_modified_action_ids().length;
        var $summary = $('.NB-ks-header-summary', this.$modal).empty();

        if (this.is_premium() && modified_count > 0) {
            $summary.append($.make('span', { className: 'NB-ks-pill NB-ks-pill-modified' },
                interpolate(ngettext('%(count)s customized', '%(count)s customized', modified_count), {
                    count: modified_count
                }, true)));
        }
        if (!NEWSBLUR.Globals.is_authenticated) {
            $summary.append($.make('span', { className: 'NB-ks-pill NB-ks-pill-anon' },
                gettext('Sign in to customize')));
        }
    },

    set_save_status: function (state, custom_text) {
        var self = this;
        this.save_status = state;
        var $el = $('.NB-ks-save-status', this.$modal);
        if (this.save_status_timer) {
            clearTimeout(this.save_status_timer);
            this.save_status_timer = null;
        }
        if (this.scroll_save_timer) {
            clearTimeout(this.scroll_save_timer);
            this.scroll_save_timer = null;
        }
        this.flush_scroll_preferences();
        $el.removeClass('NB-visible NB-saving NB-saved NB-error');

        if (state === 'saving') {
            $el.text(custom_text || gettext('Saving\u2026')).addClass('NB-visible NB-saving');
        } else if (state === 'saved') {
            $el.text(custom_text || (NEWSBLUR.Globals.is_authenticated ? gettext('Saved') : gettext('Applied'))).addClass('NB-visible NB-saved');
            this.save_status_timer = setTimeout(function () {
                $el.removeClass('NB-visible');
            }, 2200);
        } else if (state === 'error') {
            $el.text(custom_text || gettext('Could not save')).addClass('NB-visible NB-error');
        }
    },

    render_presets: function () {
        var self = this;
        var is_premium = this.is_premium();
        var active_id = this.ks.get_preset_id();
        var active_preset = this.ks.get_preset(active_id);
        var $picker = $('.NB-ks-preset-picker', this.$modal).empty();

        var $trigger = $.make('button', {
            type: 'button',
            className: 'NB-ks-preset-trigger' + (this.preset_menu_open ? ' NB-open' : ''),
            'aria-haspopup': 'listbox',
            'aria-expanded': this.preset_menu_open ? 'true' : 'false',
            title: is_premium
                ? gettext('Switch keybinding preset (NewsBlur, Google Reader, Feedly, Inoreader, Vim)')
                : gettext('Keybinding presets (Premium)')
        }, [
            $.make('span', { className: 'NB-ks-preset-trigger-label' }, gettext('Preset')),
            $.make('span', { className: 'NB-ks-preset-trigger-sep', 'aria-hidden': 'true' }),
            $.make('span', { className: 'NB-ks-preset-trigger-value' }, active_preset.name()),
            $.make('span', { className: 'NB-ks-preset-trigger-caret', 'aria-hidden': 'true' }, '\u25BE')
        ]);

        var $menu = $.make('div', {
            className: 'NB-ks-preset-menu' + (this.preset_menu_open ? ' NB-visible' : ''),
            role: 'listbox',
            'aria-label': gettext('Keybinding presets')
        }, [
            $.make('div', { className: 'NB-ks-preset-menu-header' }, [
                $.make('span', gettext('Keybinding preset')),
                (!is_premium && $.make('span', { className: 'NB-ks-preset-menu-premium' }, gettext('Premium')))
            ]),
            $.make('div', { className: 'NB-ks-preset-menu-list' }, _.map(this.ks.PRESET_ORDER, function (preset_id) {
                var preset = self.ks.PRESETS[preset_id];
                var is_active = preset_id === active_id;
                var is_pending = preset_id === self.pending_preset_switch;
                var is_locked = !is_premium && !is_active;
                return $.make('button', {
                    type: 'button',
                    role: 'option',
                    'aria-selected': is_active ? 'true' : 'false',
                    'aria-disabled': is_locked ? 'true' : 'false',
                    className: 'NB-ks-preset-option' +
                        (is_active ? ' NB-active' : '') +
                        (is_pending ? ' NB-pending' : '') +
                        (is_locked ? ' NB-locked' : ''),
                    'data-preset': preset_id
                }, [
                    $.make('span', { className: 'NB-ks-preset-option-top' }, [
                        $.make('span', { className: 'NB-ks-preset-name' }, preset.name()),
                        (preset.badge && $.make('span', { className: 'NB-ks-preset-badge' }, preset.badge())),
                        $.make('span', { className: 'NB-ks-preset-highlights' }, _.map(preset.highlights.slice(0, 3), function (h) {
                            return $.make('span', { className: 'NB-ks-preset-hi' }, h);
                        })),
                        (is_active && $.make('span', { className: 'NB-ks-preset-check', 'aria-hidden': 'true' }, '\u2713'))
                    ]),
                    $.make('span', { className: 'NB-ks-preset-option-desc' }, preset.tagline())
                ]);
            }))
        ]);

        $picker.append([$trigger, $menu]);

        // Pending preset switch confirmation when user already has custom overrides.
        var $confirm = $('.NB-ks-preset-confirm', this.$modal).empty();
        if (this.pending_preset_switch && this.pending_preset_switch !== active_id) {
            var target = this.ks.get_preset(this.pending_preset_switch);
            var modified_ids = this.ks.get_modified_action_ids();
            var diff_count = this.ks.get_preset_diff(this.pending_preset_switch).length;
            $confirm.addClass('NB-visible').append([
                $.make('div', { className: 'NB-ks-preset-confirm-text' },
                    interpolate(gettext('Switch to %(preset)s? %(changes)s shortcuts differ, and you have %(custom)s custom override(s).'), {
                        preset: target.name(),
                        changes: diff_count,
                        custom: modified_ids.length
                    }, true)),
                $.make('div', { className: 'NB-ks-preset-confirm-actions' }, [
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-primary NB-ks-btn-sm NB-ks-preset-apply-replace'
                    }, gettext('Switch & reset overrides')),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-secondary NB-ks-btn-sm NB-ks-preset-apply-keep'
                    }, gettext('Switch & keep my overrides')),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-ghost NB-ks-btn-sm NB-ks-preset-cancel'
                    }, gettext('Cancel'))
                ])
            ]);
        } else {
            $confirm.removeClass('NB-visible');
        }
    },

    render_categories: function () {
        var self = this;
        var $cats = $('.NB-ks-categories', this.$modal).empty();
        var modified_count = this.ks.get_modified_action_ids().length;

        if (modified_count === 0 && this.only_customized) {
            this.only_customized = false;
        }

        _.each(this.ks.CATEGORIES, function (cat) {
            var is_active = !self.only_customized && self.active_category === cat.id;
            $cats.append($.make('button', {
                type: 'button',
                role: 'tab',
                'aria-selected': is_active ? 'true' : 'false',
                className: 'NB-ks-cat-btn' + (is_active ? ' NB-active' : ''),
                'data-category': cat.id
            }, cat.label()));
        });

        var is_scrolling = !this.only_customized && this.active_category === 'scrolling';
        $cats.append($.make('button', {
            type: 'button',
            role: 'tab',
            'aria-selected': is_scrolling ? 'true' : 'false',
            className: 'NB-ks-cat-btn NB-ks-cat-scrolling' + (is_scrolling ? ' NB-active' : ''),
            'data-category': 'scrolling'
        }, gettext('Scrolling')));

        if (modified_count > 0) {
            $cats.append($.make('button', {
                type: 'button',
                role: 'tab',
                'aria-selected': this.only_customized ? 'true' : 'false',
                className: 'NB-ks-cat-btn NB-ks-cat-customized' + (this.only_customized ? ' NB-active' : ''),
                'data-category': '__customized__'
            }, [
                $.make('span', gettext('Customized')),
                $.make('span', { className: 'NB-ks-cat-count' }, String(modified_count))
            ]));
        }

        $('.NB-ks-search-clear', this.$modal).toggleClass('NB-visible', !!this.search_query);
    },

    get_filtered_actions: function () {
        var self = this;
        var query = (this.search_query || '').toLowerCase().replace(/^\s+|\s+$/g, '');
        var effective = this.ks.get_all_effective_bindings();
        var overrides = this.ks.get_overrides();

        return _.filter(this.ks.ACTIONS, function (action) {
            if (self.only_customized && !_.has(overrides, action.id)) {
                return false;
            }
            if (!self.only_customized && !query && self.active_category !== 'all' &&
                action.category !== self.active_category) {
                return false;
            }
            if (!query) return true;

            var label = action.label().toLowerCase();
            var desc = action.description().toLowerCase();
            var group_name = (self.ks.GROUPS[action.group] ? self.ks.GROUPS[action.group]() : '').toLowerCase();
            if (label.indexOf(query) !== -1 || desc.indexOf(query) !== -1 || group_name.indexOf(query) !== -1) {
                return true;
            }
            var bindings = effective[action.id] || [];
            for (var i = 0; i < bindings.length; i++) {
                var raw = bindings[i].toLowerCase();
                var pretty = self.ks.format_spec_text(raw).toLowerCase();
                if (raw.indexOf(query) !== -1 || pretty.indexOf(query) !== -1) {
                    return true;
                }
            }
            return false;
        });
    },

    render_list: function () {
        var self = this;
        var $list = $('.NB-ks-list', this.$modal);
        var scroll_top = $list.parent().scrollTop();
        $list.empty();

        if (!this.only_customized && !this.search_query && this.active_category === 'scrolling') {
            $list.append(this.make_scrolling_panel());
            $list.parent().scrollTop(0);
            return;
        }

        var actions = this.get_filtered_actions();
        if (!actions.length) {
            $list.append($.make('div', { className: 'NB-ks-empty' }, [
                $.make('div', { className: 'NB-ks-empty-title' }, gettext('No matching shortcuts')),
                $.make('div', { className: 'NB-ks-empty-sub' },
                    this.search_query
                        ? interpolate(gettext('No actions or keybindings match "%(query)s".'), { query: this.search_query }, true)
                        : gettext('No shortcuts in this view yet.')),
                (this.search_query && $.make('button', {
                    type: 'button',
                    className: 'NB-ks-btn NB-ks-btn-secondary NB-ks-btn-sm NB-ks-clear-search-btn'
                }, gettext('Clear filter')))
            ]));
            return;
        }

        // Preserve canonical subgroup order.
        var grouped = [];
        var group_map = {};
        _.each(actions, function (action) {
            if (!group_map[action.group]) {
                group_map[action.group] = {
                    id: action.group,
                    label: self.ks.GROUPS[action.group] ? self.ks.GROUPS[action.group]() : action.group,
                    actions: []
                };
                grouped.push(group_map[action.group]);
            }
            group_map[action.group].actions.push(action);
        });

        var effective = this.ks.get_all_effective_bindings();
        var overrides = this.ks.get_overrides();
        var preset_id = this.ks.get_preset_id();

        _.each(grouped, function (group) {
            var $section = $.make('section', { className: 'NB-ks-group' }, [
                $.make('div', { className: 'NB-ks-group-header' }, [
                    $.make('h3', { className: 'NB-ks-group-title' }, group.label),
                    $.make('span', { className: 'NB-ks-group-count' }, String(group.actions.length))
                ]),
                $.make('div', { className: 'NB-ks-group-rows' }, _.map(group.actions, function (action) {
                    return self.make_action_row(action, effective[action.id] || [], _.has(overrides, action.id), preset_id);
                }))
            ]);
            $list.append($section);
        });

        $list.parent().scrollTop(scroll_top);
    },

    make_action_row: function (action, bindings, is_modified, preset_id) {
        var self = this;
        var is_premium = this.is_premium();
        var is_recording_row = is_premium && this.recording_state && this.recording_state.action_id === action.id;
        var preset_keys = this.ks.get_preset_bindings(action.id, preset_id);
        var preset_label = preset_keys.length
            ? _.map(preset_keys, function (k) { return self.ks.format_spec_text(k); }).join(', ')
            : gettext('Unassigned');

        var chips = _.map(bindings, function (spec, idx) {
            var is_editing_chip = is_recording_row && self.recording_state.index === idx;
            return $.make('span', {
                className: 'NB-ks-chip' +
                    (is_editing_chip ? ' NB-recording' : '') +
                    (is_premium ? '' : ' NB-ks-chip-readonly'),
                'data-action': action.id,
                'data-index': String(idx)
            }, _.compact([
                $.make('button', {
                    type: 'button',
                    className: 'NB-ks-chip-edit',
                    'data-action': action.id,
                    'data-index': String(idx),
                    title: is_premium
                        ? gettext('Click to rebind shortcut')
                        : gettext('Upgrade to Premium to customize shortcuts')
                }, [
                    self.ks.make_keycap_el(spec)
                ]),
                (is_premium && $.make('button', {
                    type: 'button',
                    className: 'NB-ks-chip-remove',
                    'data-action': action.id,
                    'data-index': String(idx),
                    title: gettext('Remove shortcut'),
                    'aria-label': interpolate(gettext('Remove %(key)s from %(action)s'), {
                        key: self.ks.format_spec_text(spec),
                        action: action.label()
                    }, true)
                }, '\u00D7'))
            ]));
        });

        var can_add = is_premium && bindings.length < this.ks.MAX_BINDINGS_PER_ACTION;
        var is_adding = is_recording_row && this.recording_state.index === -1;

        var $controls = $.make('div', { className: 'NB-ks-row-keys' }, [].concat(
            chips,
            (!is_premium && bindings.length === 0) ? [
                $.make('span', { className: 'NB-ks-unassigned-label' }, gettext('Unassigned'))
            ] : [],
            can_add ? [
                $.make('button', {
                    type: 'button',
                    className: 'NB-ks-add-key-btn' +
                        (bindings.length === 0 ? ' NB-ks-add-key-empty' : '') +
                        (is_adding ? ' NB-recording' : ''),
                    'data-action': action.id,
                    title: gettext('Add keyboard shortcut')
                }, bindings.length === 0 ? gettext('+ Assign key') : '+')
            ] : [],
            (is_premium && is_modified) ? [
                $.make('button', {
                    type: 'button',
                    className: 'NB-ks-row-reset',
                    'data-action': action.id,
                    title: interpolate(gettext('Reset to preset: %(keys)s'), { keys: preset_label }, true),
                    'aria-label': interpolate(gettext('Reset %(action)s to preset'), { action: action.label() }, true)
                }, '\u21BA')
            ] : []
        ));

        var meta_badges = [];
        if (is_modified) {
            meta_badges.push($.make('span', {
                className: 'NB-ks-badge NB-ks-badge-modified',
                title: interpolate(gettext('Preset default: %(keys)s'), { keys: preset_label }, true)
            }, gettext('Modified')));
        } else if (action.is_new) {
            meta_badges.push($.make('span', { className: 'NB-ks-badge NB-ks-badge-new' }, gettext('New')));
        }
        if (action.scope === 'editor') {
            meta_badges.push($.make('span', { className: 'NB-ks-badge NB-ks-badge-scope' }, gettext('In text fields')));
        }

        var row_children = [
            $.make('div', { className: 'NB-ks-row-main' }, [
                $.make('div', { className: 'NB-ks-row-info' }, [
                    $.make('div', { className: 'NB-ks-row-title-line' }, [
                        $.make('span', { className: 'NB-ks-row-title' }, action.label())
                    ].concat(meta_badges)),
                    $.make('div', { className: 'NB-ks-row-desc' }, action.description()),
                    (is_modified && $.make('div', { className: 'NB-ks-row-diff' },
                        interpolate(gettext('Preset default: %(keys)s'), { keys: preset_label }, true)))
                ]),
                $controls
            ])
        ];

        if (is_recording_row) {
            row_children.push(this.make_recorder_tray(action));
        }

        return $.make('div', {
            className: 'NB-ks-row' +
                (is_modified ? ' NB-modified' : '') +
                (is_recording_row ? ' NB-recording-row' : ''),
            'data-action': action.id
        }, row_children);
    },

    make_recorder_tray: function (action) {
        var st = this.recording_state;
        var is_editor = action.scope === 'editor';
        var is_chord_mode = !is_editor && st.mode === 'chord';

        var prompt_children = [$.make('span', { className: 'NB-ks-rec-dot', 'aria-hidden': 'true' })];
        if (st.pending_spec) {
            prompt_children.push(this.ks.make_keycap_el(st.pending_spec, 'NB-ks-keycap-accent'));
        } else if (is_chord_mode && st.first_key) {
            prompt_children.push(this.ks.make_keycap_el(st.first_key, 'NB-ks-keycap-accent'));
            prompt_children.push($.make('span', { className: 'NB-ks-rec-prompt-text' }, gettext('Now press 2nd key\u2026')));
        } else if (is_chord_mode) {
            prompt_children.push($.make('span', { className: 'NB-ks-rec-prompt-text' }, gettext('Press 1st key of sequence\u2026')));
        } else if (is_editor) {
            prompt_children.push($.make('span', { className: 'NB-ks-rec-prompt-text' }, gettext('Press Ctrl, Option/Alt, or Cmd + key\u2026')));
        } else {
            prompt_children.push($.make('span', { className: 'NB-ks-rec-prompt-text' }, gettext('Press any key or combo\u2026')));
        }

        var controls = [
            $.make('div', { className: 'NB-ks-rec-live' }, prompt_children),
            $.make('div', { className: 'NB-ks-rec-controls' }, _.compact([
                (!is_editor && $.make('div', { className: 'NB-ks-rec-mode-switch', role: 'group' }, [
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-rec-mode-btn' + (!is_chord_mode ? ' NB-active' : ''),
                        'data-mode': 'single'
                    }, gettext('Single key')),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-rec-mode-btn' + (is_chord_mode ? ' NB-active' : ''),
                        'data-mode': 'chord'
                    }, gettext('2-key sequence'))
                ])),
                (!is_editor && !is_chord_mode && !st.pending_spec && $.make('button', {
                    type: 'button',
                    className: 'NB-ks-btn NB-ks-btn-ghost NB-ks-btn-xs NB-ks-rec-bind-esc',
                    title: gettext('Assign the Escape key itself')
                }, gettext('Bind Esc'))),
                $.make('button', {
                    type: 'button',
                    className: 'NB-ks-btn NB-ks-btn-ghost NB-ks-btn-xs NB-ks-rec-cancel'
                }, gettext('Cancel'))
            ]))
        ];

        var children = [$.make('div', { className: 'NB-ks-rec-bar' }, controls)];

        if (st.error) {
            children.push($.make('div', { className: 'NB-ks-rec-alert NB-ks-rec-error' }, [
                $.make('span', { className: 'NB-ks-rec-alert-text' }, st.error)
            ]));
        } else if (st.conflict && st.conflict.length) {
            children.push(this.make_conflict_banner(action, st.pending_spec, st.conflict));
        } else if (st.browser_warning) {
            children.push($.make('div', { className: 'NB-ks-rec-alert NB-ks-rec-warning' }, [
                $.make('div', { className: 'NB-ks-rec-alert-text' },
                    interpolate(gettext('%(key)s is usually reserved by your browser and may not reach NewsBlur.'), {
                        key: this.ks.format_spec_text(st.pending_spec)
                    }, true)),
                $.make('div', { className: 'NB-ks-rec-alert-actions' }, [
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-primary NB-ks-btn-xs NB-ks-rec-force-assign'
                    }, gettext('Assign anyway')),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-ghost NB-ks-btn-xs NB-ks-rec-retry'
                    }, gettext('Try another key'))
                ])
            ]));
        }

        return $.make('div', { className: 'NB-ks-recorder' }, children);
    },

    make_conflict_banner: function (action, candidate_spec, conflicts) {
        var self = this;
        var has_prefix_conflict = _.any(conflicts, function (c) {
            return c.reason === 'prefix_blocks_chord' || c.reason === 'single_blocks_chord';
        });

        var described = _.map(conflicts.slice(0, 3), function (c) {
            var other = self.ks.ACTIONS_BY_ID[c.action_id];
            var other_name = other ? other.label() : c.action_id;
            return other_name + ' (' + self.ks.format_spec_text(c.spec) + ')';
        });
        if (conflicts.length > 3) {
            described.push(interpolate(gettext('and %(more)s more'), { more: conflicts.length - 3 }, true));
        }

        var message;
        var btn_label;
        if (has_prefix_conflict) {
            message = interpolate(gettext('%(key)s conflicts with %(others)s. A key cannot be both a single shortcut and a 2-key sequence prefix.'), {
                key: this.ks.format_spec_text(candidate_spec),
                others: described.join(', ')
            }, true);
            btn_label = gettext('Clear conflicting & assign');
        } else {
            var first_action = this.ks.ACTIONS_BY_ID[conflicts[0].action_id];
            message = interpolate(gettext('%(key)s is already assigned to %(other)s.'), {
                key: this.ks.format_spec_text(candidate_spec),
                other: first_action ? first_action.label() : conflicts[0].action_id
            }, true);
            btn_label = interpolate(gettext('Reassign to %(action)s'), { action: action.label() }, true);
        }

        return $.make('div', { className: 'NB-ks-rec-alert NB-ks-rec-conflict' }, [
            $.make('div', { className: 'NB-ks-rec-alert-text' }, message),
            $.make('div', { className: 'NB-ks-rec-alert-actions' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-ks-btn NB-ks-btn-warning NB-ks-btn-xs NB-ks-rec-reassign'
                }, btn_label),
                $.make('button', {
                    type: 'button',
                    className: 'NB-ks-btn NB-ks-btn-ghost NB-ks-btn-xs NB-ks-rec-retry'
                }, gettext('Try another key'))
            ])
        ]);
    },

    render_io_drawer: function () {
        var $drawer = $('.NB-ks-io-drawer', this.$modal).empty();
        if (!this.show_io_drawer) {
            $drawer.removeClass('NB-visible');
            return;
        }
        $drawer.addClass('NB-visible').append([
            $.make('div', { className: 'NB-ks-io-header' }, [
                $.make('div', { className: 'NB-ks-io-title' }, gettext('Export or import keymap JSON')),
                $.make('div', { className: 'NB-ks-io-actions' }, [
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-secondary NB-ks-btn-xs NB-ks-io-copy'
                    }, gettext('Copy JSON')),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-secondary NB-ks-btn-xs NB-ks-io-download'
                    }, gettext('Download .json')),
                    $.make('label', { className: 'NB-ks-btn NB-ks-btn-secondary NB-ks-btn-xs NB-ks-io-upload-label' }, [
                        $.make('span', gettext('Load file\u2026')),
                        $.make('input', { type: 'file', accept: '.json,application/json', className: 'NB-ks-io-file' })
                    ])
                ])
            ]),
            $.make('textarea', {
                className: 'NB-ks-io-textarea',
                rows: '5',
                spellcheck: 'false',
                'aria-label': gettext('Keymap JSON')
            }, this.ks.export_json()),
            $.make('div', { className: 'NB-ks-io-footer' }, [
                $.make('div', { className: 'NB-ks-io-status' }, gettext('Paste a keymap JSON above and click Apply to import.')),
                $.make('div', { className: 'NB-ks-io-footer-btns' }, [
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-ghost NB-ks-btn-xs NB-ks-io-close'
                    }, gettext('Close')),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-ks-btn NB-ks-btn-primary NB-ks-btn-xs NB-ks-io-apply'
                    }, gettext('Apply JSON'))
                ])
            ])
        ]);
    },

    render_undo_bar: function () {
        var $bar = $('.NB-ks-undo-bar', this.$modal).empty();
        if (!this.undo_state) {
            $bar.removeClass('NB-visible');
            return;
        }
        $bar.addClass('NB-visible').append([
            $.make('span', { className: 'NB-ks-undo-message' }, this.undo_state.message),
            $.make('div', { className: 'NB-ks-undo-actions' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-ks-btn NB-ks-btn-secondary NB-ks-btn-xs NB-ks-undo-btn'
                }, gettext('Undo')),
                $.make('button', {
                    type: 'button',
                    className: 'NB-ks-undo-dismiss',
                    'aria-label': gettext('Dismiss')
                }, '\u00D7')
            ])
        ]);
    },

    make_scroll_cards: function (name, current_value, options, disabled) {
        return $.make('div', { className: 'NB-ks-scroll-cards' }, _.map(options, function (opt, i) {
            var checked = current_value == opt.value;
            var id = 'NB-ks-scroll-' + name + '-' + i;
            var $art = $.make('span', { className: 'NB-pref-art', 'aria-hidden': 'true' });
            if (NEWSBLUR.PreferencesArt && NEWSBLUR.PreferencesArt.draw) {
                $art.html(NEWSBLUR.PreferencesArt.draw(opt.art));
            }
            return $.make('label', {
                className: 'NB-pref-card NB-ks-scroll-card' +
                    (checked ? ' NB-active' : '') +
                    (disabled ? ' NB-disabled' : ''),
                'for': id,
                title: opt.tip || ''
            }, [
                $.make('input', {
                    id: id,
                    type: 'radio',
                    name: name,
                    value: opt.value,
                    checked: checked,
                    disabled: !!disabled,
                    className: 'NB-ks-scroll-radio'
                }),
                $art,
                $.make('span', { className: 'NB-pref-caption NB-ks-scroll-caption' }, opt.caption)
            ]);
        }));
    },

    make_scrolling_panel: function () {
        var is_premium = !!NEWSBLUR.Globals.is_premium;
        var horiz = NEWSBLUR.assets.preference('keyboard_horizontalarrows') || 'view';
        var vert = NEWSBLUR.assets.preference('keyboard_verticalarrows') || 'story';
        var arrow_px = parseInt(NEWSBLUR.assets.preference('arrow_scroll_spacing'), 10) || 100;
        var space_act = NEWSBLUR.assets.preference('space_bar_action') || 'next_unread';
        var space_pct = parseInt(NEWSBLUR.assets.preference('space_scroll_spacing'), 10) || 40;

        var arrow_slider_dimmed = vert !== 'scroll';

        return $.make('div', { className: 'NB-ks-scrolling' }, [
            $.make('section', { className: 'NB-ks-group' }, [
                $.make('div', { className: 'NB-ks-group-header' }, [
                    $.make('h3', { className: 'NB-ks-group-title' }, gettext('Arrow keys'))
                ]),
                $.make('div', { className: 'NB-ks-group-rows NB-ks-scroll-group' }, [
                    $.make('div', { className: 'NB-ks-scroll-row' }, [
                        $.make('div', { className: 'NB-ks-scroll-row-label' }, [
                            $.make('div', { className: 'NB-ks-scroll-keys' }, [
                                this.ks.make_keycap_el('left'),
                                this.ks.make_keycap_el('right')
                            ]),
                            $.make('div', { className: 'NB-ks-scroll-row-title' }, gettext('Left & right arrows')),
                            $.make('div', { className: 'NB-ks-scroll-row-desc' }, gettext('Choose what left and right arrow keys switch between'))
                        ]),
                        $.make('div', { className: 'NB-ks-scroll-row-control' }, [
                            this.make_scroll_cards('keyboard_horizontalarrows', horiz, [
                                { value: 'view', caption: gettext('Switch views'), art: 'keys-views', tip: gettext('Switch between views (original, feed, text, story)') },
                                { value: 'site', caption: gettext('Next site'), art: 'keys-sites', tip: gettext('Open the next site/folder') }
                            ], !is_premium)
                        ])
                    ]),

                    $.make('div', { className: 'NB-ks-scroll-row NB-ks-scroll-row-vertical' }, [
                        $.make('div', { className: 'NB-ks-scroll-row-label' }, [
                            $.make('div', { className: 'NB-ks-scroll-keys' }, [
                                this.ks.make_keycap_el('down'),
                                this.ks.make_keycap_el('up')
                            ]),
                            $.make('div', { className: 'NB-ks-scroll-row-title' }, gettext('Up & down arrows')),
                            $.make('div', { className: 'NB-ks-scroll-row-desc' }, gettext('Jump between stories or scroll smoothly inside the current story'))
                        ]),
                        $.make('div', { className: 'NB-ks-scroll-row-control' }, [
                            this.make_scroll_cards('keyboard_verticalarrows', vert, [
                                { value: 'story', caption: gettext('Next story'), art: 'keys-stories', tip: gettext('Navigate between stories') },
                                { value: 'scroll', caption: gettext('Scroll the story'), art: 'keys-scroll', tip: gettext('Scroll the story by the distance set below') }
                            ], !is_premium),
                            $.make('div', {
                                className: 'NB-ks-scroll-slider-row NB-ks-arrow-slider-row' +
                                    (arrow_slider_dimmed ? ' NB-dimmed' : '') +
                                    (!is_premium ? ' NB-disabled' : '')
                            }, [
                                $.make('span', { className: 'NB-ks-scroll-slider-label' }, gettext('Scroll distance')),
                                $.make('input', {
                                    type: 'range',
                                    min: '20',
                                    max: '500',
                                    step: '20',
                                    value: String(arrow_px),
                                    disabled: !is_premium,
                                    'data-pref': 'arrow_scroll_spacing',
                                    className: 'NB-ks-scroll-range',
                                    'aria-label': gettext('Arrow scroll distance in pixels')
                                }),
                                $.make('span', { className: 'NB-ks-scroll-slider-val NB-ks-arrow-px-val' }, arrow_px + 'px')
                            ])
                        ])
                    ])
                ])
            ]),

            $.make('section', { className: 'NB-ks-group' }, [
                $.make('div', { className: 'NB-ks-group-header' }, [
                    $.make('h3', { className: 'NB-ks-group-title' }, gettext('Space bar'))
                ]),
                $.make('div', { className: 'NB-ks-group-rows NB-ks-scroll-group' }, [
                    $.make('div', { className: 'NB-ks-scroll-row' }, [
                        $.make('div', { className: 'NB-ks-scroll-row-label' }, [
                            $.make('div', { className: 'NB-ks-scroll-keys' }, [
                                this.ks.make_keycap_el('space')
                            ]),
                            $.make('div', { className: 'NB-ks-scroll-row-title' }, gettext('Space bar action')),
                            $.make('div', { className: 'NB-ks-scroll-row-desc' }, gettext('Control when paging down advances to the next unread story'))
                        ]),
                        $.make('div', { className: 'NB-ks-scroll-row-control' }, [
                            this.make_scroll_cards('space_bar_action', space_act, [
                                { value: 'next_unread', caption: gettext('Next unread at the end'), art: 'space-bottom', tip: gettext('Open next unread story when bottom of story is visible') },
                                { value: 'next_unread_50', caption: gettext('Next unread halfway'), art: 'space-half', tip: gettext('Open next unread story when story is half-way up') },
                                { value: 'scroll_only', caption: gettext('Scroll only'), art: 'space-scroll', tip: gettext('Only page down in story, do not open next unread story') }
                            ], false),
                            $.make('div', {
                                className: 'NB-ks-scroll-slider-row' + (!is_premium ? ' NB-disabled' : '')
                            }, [
                                $.make('span', { className: 'NB-ks-scroll-slider-label' }, gettext('Page down distance')),
                                $.make('input', {
                                    type: 'range',
                                    min: '10',
                                    max: '100',
                                    step: '10',
                                    value: String(space_pct),
                                    disabled: !is_premium,
                                    'data-pref': 'space_scroll_spacing',
                                    className: 'NB-ks-scroll-range',
                                    'aria-label': gettext('Space bar page down distance as percentage of screen')
                                }),
                                $.make('span', { className: 'NB-ks-scroll-slider-val NB-ks-space-pct-val' },
                                    interpolate(gettext('%(percent)s of screen'), { percent: space_pct + '%' }, true))
                            ])
                        ])
                    ])
                ])
            ])
        ]);
    },

    save_scroll_preferences: function (prefs) {
        var self = this;
        this.set_save_status('saving');
        _.each(prefs, function (val, key) {
            if (NEWSBLUR.Preferences) NEWSBLUR.Preferences[key] = val;
        });
        if (!NEWSBLUR.Globals.is_authenticated) {
            this.set_save_status('saved');
            return;
        }
        NEWSBLUR.assets.save_preferences(prefs, function (data) {
            self.handle_save_complete(null, data);
        });
    },

    handle_scroll_radio_change: function (e) {
        var $input = $(e.currentTarget);
        if ($input.is(':disabled')) return;
        var name = $input.attr('name');
        var val = $input.val();
        var prefs = {};
        prefs[name] = val;
        $input.closest('.NB-ks-scroll-cards').find('.NB-ks-scroll-card').removeClass('NB-active');
        $input.closest('.NB-ks-scroll-card').addClass('NB-active');
        if (name === 'keyboard_verticalarrows') {
            $('.NB-ks-arrow-slider-row', this.$modal).toggleClass('NB-dimmed', val !== 'scroll');
        }
        this.save_scroll_preferences(prefs);
    },

    handle_scroll_range_input: function (e) {
        var $range = $(e.currentTarget);
        if ($range.is(':disabled')) return;
        var pref = $range.data('pref');
        var val = parseInt($range.val(), 10);
        if (pref === 'arrow_scroll_spacing') {
            $('.NB-ks-arrow-px-val', this.$modal).text(val + 'px');
            // Mirror old Preferences behavior: dragging arrow scroll distance activates scroll mode.
            var $scroll_radio = $('input.NB-ks-scroll-radio[name="keyboard_verticalarrows"][value="scroll"]', this.$modal);
            if ($scroll_radio.length && !$scroll_radio.is(':checked')) {
                $scroll_radio.prop('checked', true);
                $scroll_radio.closest('.NB-ks-scroll-cards').find('.NB-ks-scroll-card').removeClass('NB-active');
                $scroll_radio.closest('.NB-ks-scroll-card').addClass('NB-active');
                $('.NB-ks-arrow-slider-row', this.$modal).removeClass('NB-dimmed');
            }
        } else if (pref === 'space_scroll_spacing') {
            $('.NB-ks-space-pct-val', this.$modal).text(
                interpolate(gettext('%(percent)s of screen'), { percent: val + '%' }, true)
            );
        }
    },

    flush_scroll_preferences: function () {
        if (!this.pending_scroll_prefs) return;
        var prefs = this.pending_scroll_prefs;
        this.pending_scroll_prefs = null;
        this.save_scroll_preferences(prefs);
    },

    handle_scroll_range_change: function (e) {
        var self = this;
        var $range = $(e.currentTarget);
        if ($range.is(':disabled')) return;
        var pref = $range.data('pref');
        var val = parseInt($range.val(), 10);
        this.pending_scroll_prefs = this.pending_scroll_prefs || {};
        this.pending_scroll_prefs[pref] = val;
        if (NEWSBLUR.Preferences) NEWSBLUR.Preferences[pref] = val;
        if (pref === 'arrow_scroll_spacing') {
            this.pending_scroll_prefs['keyboard_verticalarrows'] = 'scroll';
            if (NEWSBLUR.Preferences) NEWSBLUR.Preferences['keyboard_verticalarrows'] = 'scroll';
        }
        clearTimeout(this.scroll_save_timer);
        this.scroll_save_timer = setTimeout(function () {
            self.scroll_save_timer = null;
            self.flush_scroll_preferences();
        }, 180);
    },

    render_footer: function () {
        var is_premium = this.is_premium();
        var modified_count = this.ks.get_modified_action_ids().length;
        $('.NB-ks-reset-all', this.$modal).toggle(is_premium && modified_count > 0);
        $('.NB-ks-toggle-io', this.$modal).toggle(is_premium).toggleClass('NB-active', is_premium && this.show_io_drawer);
        var is_scrolling = !this.only_customized && !this.search_query && this.active_category === 'scrolling';
        var hint;
        if (!is_premium) {
            hint = gettext('Viewing NewsBlur defaults \u00B7 Press / to search');
        } else if (is_scrolling) {
            hint = gettext('Scroll behavior saves automatically to your account.');
        } else {
            hint = gettext('Click any key to rebind \u00B7 Press / to search');
        }
        $('.NB-ks-footer-hint', this.$modal).text(hint);
    },

    // =================
    // = Key Recording =
    // =================

    start_recording: function (action_id, index) {
        if (!this.is_premium()) {
            this.flash_premium_banner();
            return;
        }
        var action = this.ks.ACTIONS_BY_ID[action_id];
        if (!action) return;

        var existing_list = this.ks.get_effective_bindings(action_id);
        var existing_spec = (typeof index === 'number' && index >= 0) ? existing_list[index] : null;
        var initial_mode = (action.scope !== 'editor' && existing_spec && existing_spec.indexOf(' ') !== -1)
            ? 'chord'
            : 'single';

        this.preset_menu_open = false;
        this.pending_preset_switch = null;
        this.recording_state = {
            action_id: action_id,
            index: typeof index === 'number' ? index : -1,
            mode: initial_mode,
            first_key: null,
            pending_spec: null,
            conflict: null,
            browser_warning: false,
            error: null
        };

        this.ks.set_recording(true);
        window.removeEventListener('keydown', this.bound_capture_keydown, true);
        window.addEventListener('keydown', this.bound_capture_keydown, true);

        this.render_presets();
        this.render_list();

        var $row = $('.NB-ks-row[data-action="' + action_id + '"]', this.$modal);
        if ($row.length && $row[0].scrollIntoView) {
            $row[0].scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        }
    },

    stop_recording: function () {
        this.recording_state = null;
        this.ks.set_recording(false);
        window.removeEventListener('keydown', this.bound_capture_keydown, true);
    },

    handle_capture_keydown: function (e) {
        if (!this.recording_state) return;

        // Always prevent SimpleModal (Esc) or browser scrolling (Space/Arrows) while recording.
        e.preventDefault();
        e.stopImmediatePropagation();

        var key = this.ks.event_to_key(e);
        if (!key) return;

        if (key === 'esc') {
            this.stop_recording();
            this.render_list();
            return;
        }

        this.process_recorded_key(key);
    },

    process_recorded_key: function (key) {
        var st = this.recording_state;
        if (!st) return;

        var action = this.ks.ACTIONS_BY_ID[st.action_id];
        if (!action) return;

        st.error = null;
        st.conflict = null;
        st.browser_warning = false;
        st.pending_spec = null;

        if (action.scope !== 'editor' && st.mode === 'chord') {
            if (!st.first_key) {
                st.first_key = key;
                this.render_list();
                return;
            }
            var chord_spec = st.first_key + ' ' + key;
            st.first_key = null;
            this.evaluate_candidate_spec(chord_spec, false);
            return;
        }

        this.evaluate_candidate_spec(key, false);
    },

    evaluate_candidate_spec: function (candidate_spec, allow_browser_reserved) {
        var st = this.recording_state;
        if (!st) return;
        var action = this.ks.ACTIONS_BY_ID[st.action_id];

        if (action.scope === 'editor' && !this.ks.has_non_shift_modifier(candidate_spec)) {
            st.error = gettext('Comment submit shortcuts require Ctrl, Option/Alt, or Cmd so normal typing still works.');
            this.render_list();
            return;
        }

        if (!allow_browser_reserved && this.ks.is_browser_reserved(candidate_spec)) {
            st.pending_spec = candidate_spec;
            st.browser_warning = true;
            this.render_list();
            return;
        }

        var snapshot = this.ks.create_snapshot();
        var result = this.ks.set_action_binding(
            st.action_id,
            st.index,
            candidate_spec,
            { reassign_conflicts: false },
            _.bind(this.handle_save_complete, this)
        );

        if (result.ok) {
            this.set_save_status('saving');
            this.undo_state = {
                message: interpolate(gettext('Assigned %(key)s to %(action)s'), {
                    key: this.ks.format_spec_text(result.spec),
                    action: action.label()
                }, true),
                snapshot: snapshot
            };
            this.stop_recording();
            this.render_all();
            return;
        }

        if (result.error === 'duplicate_same') {
            st.error = interpolate(gettext('%(key)s is already assigned to this action.'), {
                key: this.ks.format_spec_text(candidate_spec)
            }, true);
            this.render_list();
            return;
        }

        if (result.error === 'conflict') {
            st.pending_spec = candidate_spec;
            st.conflict = result.conflicts;
            this.render_list();
            return;
        }

        if (result.error === 'max_bindings') {
            st.error = gettext('Maximum shortcuts reached for this action. Remove one first.');
            this.render_list();
            return;
        }

        st.error = gettext('Could not assign that key.');
        this.render_list();
    },

    confirm_reassign_conflict: function () {
        var st = this.recording_state;
        if (!st || !st.pending_spec) return;
        var action = this.ks.ACTIONS_BY_ID[st.action_id];
        var snapshot = this.ks.create_snapshot();

        var result = this.ks.set_action_binding(
            st.action_id,
            st.index,
            st.pending_spec,
            { reassign_conflicts: true },
            _.bind(this.handle_save_complete, this)
        );

        if (result.ok) {
            this.set_save_status('saving');
            this.undo_state = {
                message: interpolate(gettext('Reassigned %(key)s to %(action)s'), {
                    key: this.ks.format_spec_text(result.spec),
                    action: action.label()
                }, true),
                snapshot: snapshot
            };
            this.stop_recording();
            this.render_all();
        }
    },

    // ============
    // = Handlers =
    // ============

    handle_save_complete: function (err, data) {
        if (err || (data && data.code === -1)) {
            this.set_save_status('error', (data && data.message) || gettext('Could not save'));
            return;
        }
        this.set_save_status('saved');
    },

    handle_outside_click: function (e) {
        if (!this.preset_menu_open) return;
        if (!$(e.target).closest('.NB-ks-preset-picker', this.$modal).length) {
            this.preset_menu_open = false;
            this.render_presets();
        }
    },

    handle_modal_keydown: function (e) {
        if (this.recording_state) return;

        // Escape closes the open preset dropdown before SimpleModal can close the dialog.
        if (this.preset_menu_open && (e.key === 'Escape' || e.key === 'Esc' || e.keyCode === 27)) {
            e.preventDefault();
            e.stopImmediatePropagation();
            this.preset_menu_open = false;
            this.render_presets();
            $('.NB-ks-preset-trigger', this.$modal).focus();
            return;
        }

        var target = e.target;
        var is_input = target && (/^(input|textarea|select)$/i.test(target.nodeName) || target.isContentEditable);

        // Press '/' (unshifted) inside the modal to focus search quickly.
        if (!is_input && e.key === '/' && !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey) {
            e.preventDefault();
            var $input = $('.NB-ks-search-input', this.$modal);
            $input.focus().select();
        }
    },

    handle_search_input: function (e) {
        this.search_query = $(e.currentTarget).val() || '';
        if (this.search_query && this.active_category === 'scrolling') {
            this.active_category = 'all';
            this.render_categories();
        }
        $('.NB-ks-search-clear', this.$modal).toggleClass('NB-visible', !!this.search_query);
        this.render_list();
        this.render_footer();
    },

    handle_io_input: function () {
        var raw = $('.NB-ks-io-textarea', this.$modal).val() || '';
        var check = this.ks.validate_import_json(raw);
        var $status = $('.NB-ks-io-status', this.$modal);
        $status.removeClass('NB-ok NB-error');
        if (check.ok) {
            var preset = this.ks.get_preset(check.preset);
            $status.addClass('NB-ok').text(
                interpolate(gettext('Valid keymap: %(preset)s preset, %(count)s custom override(s).'), {
                    preset: preset.name(),
                    count: check.override_count
                }, true)
            );
        } else {
            $status.addClass('NB-error').text(check.error);
        }
    },

    handle_io_file: function (e) {
        var self = this;
        var file = e.target.files && e.target.files[0];
        if (!file) return;
        var reader = new FileReader();
        reader.onload = function (ev) {
            $('.NB-ks-io-textarea', self.$modal).val(ev.target.result || '');
            self.handle_io_input();
        };
        reader.readAsText(file);
        $(e.target).val('');
    },

    apply_preset_switch: function (target_preset_id, keep_overrides) {
        var snapshot = this.ks.create_snapshot();
        var diff_count = this.ks.get_preset_diff(target_preset_id).length;
        var target = this.ks.get_preset(target_preset_id);

        this.preset_menu_open = false;
        this.pending_preset_switch = null;
        this.stop_recording();

        var res = this.ks.set_preset(
            target_preset_id,
            { keep_overrides: !!keep_overrides },
            _.bind(this.handle_save_complete, this)
        );

        if (res.ok) {
            this.set_save_status('saving');
            var msg;
            if (keep_overrides && res.skipped_overrides && res.skipped_overrides.length) {
                msg = interpolate(gettext('Switched to %(preset)s (%(skipped)s conflicting override(s) skipped)'), {
                    preset: target.name(),
                    skipped: res.skipped_overrides.length
                }, true);
            } else {
                msg = interpolate(gettext('Switched to %(preset)s preset (%(count)s shortcuts updated)'), {
                    preset: target.name(),
                    count: diff_count
                }, true);
            }
            this.undo_state = { message: msg, snapshot: snapshot };
            this.render_all();
        }
    },

    handle_click: function (elem, e) {
        var self = this;

        $.targetIs(e, { tagSelector: '.NB-ks-close-btn, .NB-ks-done-btn' }, function () {
            e.preventDefault();
            $.modal.close();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-preset-trigger' }, function () {
            e.preventDefault();
            self.stop_recording();
            self.preset_menu_open = !self.preset_menu_open;
            self.render_presets();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-preset-option' }, function ($t) {
            e.preventDefault();
            var target_id = $t.data('preset');
            self.preset_menu_open = false;
            if (!target_id || target_id === self.ks.get_preset_id()) {
                self.pending_preset_switch = null;
                self.render_presets();
                return;
            }
            if (!self.is_premium()) {
                self.render_presets();
                self.flash_premium_banner();
                return;
            }
            if (self.ks.get_modified_action_ids().length > 0) {
                self.pending_preset_switch = target_id;
                self.render_presets();
            } else {
                self.apply_preset_switch(target_id, false);
            }
        });

        $.targetIs(e, { tagSelector: '.NB-ks-preset-apply-replace' }, function () {
            e.preventDefault();
            if (self.pending_preset_switch) {
                self.apply_preset_switch(self.pending_preset_switch, false);
            }
        });

        $.targetIs(e, { tagSelector: '.NB-ks-preset-apply-keep' }, function () {
            e.preventDefault();
            if (self.pending_preset_switch) {
                self.apply_preset_switch(self.pending_preset_switch, true);
            }
        });

        $.targetIs(e, { tagSelector: '.NB-ks-preset-cancel' }, function () {
            e.preventDefault();
            self.pending_preset_switch = null;
            self.render_presets();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-cat-btn' }, function ($t) {
            e.preventDefault();
            var cat = $t.data('category');
            if (cat === '__customized__') {
                self.only_customized = !self.only_customized;
            } else {
                self.only_customized = false;
                self.active_category = cat;
                if (cat === 'scrolling' && self.search_query) {
                    self.search_query = '';
                    $('.NB-ks-search-input', self.$modal).val('');
                }
            }
            self.stop_recording();
            self.render_categories();
            self.render_list();
            self.render_footer();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-search-clear, .NB-ks-clear-search-btn' }, function () {
            e.preventDefault();
            self.search_query = '';
            $('.NB-ks-search-input', self.$modal).val('').focus();
            self.render_categories();
            self.render_list();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-chip-edit' }, function ($t) {
            e.preventDefault();
            if (!self.is_premium()) {
                self.flash_premium_banner();
                return;
            }
            var action_id = $t.data('action');
            var idx = parseInt($t.data('index'), 10);
            if (self.recording_state && self.recording_state.action_id === action_id && self.recording_state.index === idx) {
                self.stop_recording();
                self.render_list();
            } else {
                self.start_recording(action_id, idx);
            }
        });

        $.targetIs(e, { tagSelector: '.NB-ks-chip-remove' }, function ($t) {
            e.preventDefault();
            var action_id = $t.data('action');
            var idx = parseInt($t.data('index'), 10);
            var action = self.ks.ACTIONS_BY_ID[action_id];
            var bindings = self.ks.get_effective_bindings(action_id);
            var removed_key = bindings[idx];
            var snapshot = self.ks.create_snapshot();

            self.stop_recording();
            if (self.ks.remove_action_binding(action_id, idx, _.bind(self.handle_save_complete, self))) {
                self.set_save_status('saving');
                self.undo_state = {
                    message: interpolate(gettext('Removed %(key)s from %(action)s'), {
                        key: self.ks.format_spec_text(removed_key),
                        action: action ? action.label() : action_id
                    }, true),
                    snapshot: snapshot
                };
                self.render_all();
            }
        });

        $.targetIs(e, { tagSelector: '.NB-ks-add-key-btn' }, function ($t) {
            e.preventDefault();
            var action_id = $t.data('action');
            if (self.recording_state && self.recording_state.action_id === action_id && self.recording_state.index === -1) {
                self.stop_recording();
                self.render_list();
            } else {
                self.start_recording(action_id, -1);
            }
        });

        $.targetIs(e, { tagSelector: '.NB-ks-row-reset' }, function ($t) {
            e.preventDefault();
            var action_id = $t.data('action');
            var action = self.ks.ACTIONS_BY_ID[action_id];
            var snapshot = self.ks.create_snapshot();

            self.stop_recording();
            if (self.ks.reset_action(action_id, _.bind(self.handle_save_complete, self))) {
                self.set_save_status('saving');
                self.undo_state = {
                    message: interpolate(gettext('Reset %(action)s to preset default'), {
                        action: action ? action.label() : action_id
                    }, true),
                    snapshot: snapshot
                };
                self.render_all();
            }
        });

        $.targetIs(e, { tagSelector: '.NB-ks-rec-mode-btn' }, function ($t) {
            e.preventDefault();
            if (!self.recording_state) return;
            self.recording_state.mode = $t.data('mode') === 'chord' ? 'chord' : 'single';
            self.recording_state.first_key = null;
            self.recording_state.pending_spec = null;
            self.recording_state.conflict = null;
            self.recording_state.browser_warning = false;
            self.recording_state.error = null;
            self.render_list();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-rec-bind-esc' }, function () {
            e.preventDefault();
            if (!self.recording_state) return;
            self.process_recorded_key('esc');
        });

        $.targetIs(e, { tagSelector: '.NB-ks-rec-cancel' }, function () {
            e.preventDefault();
            self.stop_recording();
            self.render_list();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-rec-retry' }, function () {
            e.preventDefault();
            if (!self.recording_state) return;
            self.recording_state.first_key = null;
            self.recording_state.pending_spec = null;
            self.recording_state.conflict = null;
            self.recording_state.browser_warning = false;
            self.recording_state.error = null;
            self.render_list();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-rec-reassign' }, function () {
            e.preventDefault();
            self.confirm_reassign_conflict();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-rec-force-assign' }, function () {
            e.preventDefault();
            if (self.recording_state && self.recording_state.pending_spec) {
                self.evaluate_candidate_spec(self.recording_state.pending_spec, true);
            }
        });

        $.targetIs(e, { tagSelector: '.NB-ks-undo-btn' }, function () {
            e.preventDefault();
            if (!self.undo_state) return;
            var snap = self.undo_state.snapshot;
            self.undo_state = null;
            self.stop_recording();
            self.set_save_status('saving');
            self.ks.restore_snapshot(snap, _.bind(self.handle_save_complete, self));
            self.render_all();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-undo-dismiss' }, function () {
            e.preventDefault();
            self.undo_state = null;
            self.render_undo_bar();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-reset-all' }, function () {
            e.preventDefault();
            if (!self.ks.get_modified_action_ids().length) return;
            var snapshot = self.ks.create_snapshot();
            self.stop_recording();
            self.set_save_status('saving');
            self.ks.reset_all(_.bind(self.handle_save_complete, self));
            self.undo_state = {
                message: interpolate(gettext('Reset all shortcuts to %(preset)s preset'), {
                    preset: self.ks.get_preset().name()
                }, true),
                snapshot: snapshot
            };
            self.render_all();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-toggle-io' }, function () {
            e.preventDefault();
            if (!self.is_premium()) {
                self.flash_premium_banner();
                return;
            }
            self.stop_recording();
            self.show_io_drawer = !self.show_io_drawer;
            self.render_io_drawer();
            self.render_footer();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-io-close' }, function () {
            e.preventDefault();
            self.show_io_drawer = false;
            self.render_io_drawer();
            self.render_footer();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-io-copy' }, function ($t) {
            e.preventDefault();
            var text = $('.NB-ks-io-textarea', self.$modal).val() || self.ks.export_json();
            if (NEWSBLUR.reader && NEWSBLUR.reader.copy_text_to_clipboard) {
                NEWSBLUR.reader.copy_text_to_clipboard(text);
            }
            var orig = $t.text();
            $t.text(gettext('Copied!'));
            setTimeout(function () { $t.text(orig); }, 1400);
        });

        $.targetIs(e, { tagSelector: '.NB-ks-io-download' }, function () {
            e.preventDefault();
            var blob = new Blob([self.ks.export_json()], { type: 'application/json' });
            var url = URL.createObjectURL(blob);
            var a = document.createElement('a');
            a.href = url;
            a.download = 'newsblur-keyboard-shortcuts.json';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        });

        $.targetIs(e, { tagSelector: '.NB-ks-io-apply' }, function () {
            e.preventDefault();
            var raw = $('.NB-ks-io-textarea', self.$modal).val() || '';
            var validated = self.ks.validate_import_json(raw);
            if (!validated.ok) {
                $('.NB-ks-io-status', self.$modal).removeClass('NB-ok').addClass('NB-error').text(validated.error);
                return;
            }
            var snapshot = self.ks.create_snapshot();
            self.set_save_status('saving');
            self.ks.apply_import(validated, _.bind(self.handle_save_complete, self));
            self.show_io_drawer = false;
            self.undo_state = {
                message: interpolate(gettext('Imported %(preset)s keymap (%(count)s override(s))'), {
                    preset: self.ks.get_preset(validated.preset).name(),
                    count: validated.override_count
                }, true),
                snapshot: snapshot
            };
            self.render_all();
        });

        $.targetIs(e, { tagSelector: '.NB-ks-premium-link' }, function () {
            e.preventDefault();
            $.modal.close(function () {
                NEWSBLUR.reader.open_premium_upgrade_modal();
            });
        });
    }

});
