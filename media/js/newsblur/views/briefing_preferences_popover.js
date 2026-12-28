NEWSBLUR.BRIEFING_SECTION_DEFINITIONS = [
    {key: "top_stories", name: gettext("Top stories"), subtitle: gettext("The most important stories from your feeds")},
    {key: "infrequent", name: gettext("From infrequent sites"), subtitle: gettext("Stories from feeds that rarely publish")},
    {key: "long_read", name: gettext("Long reads for later"), subtitle: gettext("Longer articles worth setting time aside for")},
    {key: "classifier_match", name: gettext("Based on your interests"), subtitle: gettext("Stories matching your trained topics and authors")},
    {key: "follow_up", name: gettext("Follow-ups"), subtitle: gettext("New posts from feeds you recently read")},
    {key: "widely_covered", name: gettext("Widely covered"), subtitle: gettext("Stories covered by 3+ feeds")},
    {key: "widely_read", name: gettext("Widely Read on NewsBlur"), subtitle: gettext("What the NewsBlur community is reading")},
    {key: "long_reads", name: gettext("Long Reads on NewsBlur"), subtitle: gettext("Deep reads the community gave real time to")},
    {key: "good_reads", name: gettext("Good Reads on NewsBlur"), subtitle: gettext("Stories readers finished, saved, and shared")},
    {key: "timeless_reads", name: gettext("Timeless Reads on NewsBlur"), subtitle: gettext("Evergreen essays and enduring long-form writing")},
    {key: "global_shared", name: gettext("Global Shared Stories"), subtitle: gettext("Hand-picked shares from across NewsBlur")}
];

NEWSBLUR.MAX_CUSTOM_SECTIONS = 5;

// briefing_preferences_popover.js: Example keywords are only shown as placeholders and hints, so they are translated.
NEWSBLUR.BRIEFING_KEYWORD_EXAMPLES = [
    gettext("artificial intelligence"),
    gettext("climate change"),
    gettext("open source"),
    gettext("electric vehicles"),
    gettext("space exploration"),
    gettext("cybersecurity"),
    gettext("remote work"),
    gettext("machine learning"),
    gettext("renewable energy"),
    gettext("supply chain"),
    gettext("quantum computing"),
    gettext("gene therapy"),
    gettext("indie games"),
    gettext("urban planning"),
    gettext("book reviews"),
    gettext("interest rates"),
    gettext("browser engines"),
    gettext("labor unions"),
    gettext("nuclear fusion"),
    gettext("food science"),
    gettext("housing market"),
    gettext("public transit"),
    gettext("podcast industry"),
    gettext("data privacy"),
    gettext("autonomous vehicles"),
    gettext("bird migration"),
    gettext("film criticism"),
    gettext("central banking"),
    gettext("web standards"),
    gettext("microplastics"),
    gettext("board games"),
    gettext("trade policy"),
    gettext("dark matter"),
    gettext("local elections"),
    gettext("vintage computing"),
    gettext("soil health"),
    gettext("streaming wars"),
    gettext("right to repair"),
    gettext("coral reefs"),
    gettext("typography")
];

NEWSBLUR.BriefingPreferencesPopover = NEWSBLUR.ReaderPopover.extend({

    className: "NB-briefing-popover",

    SVG_DRAG_HANDLE: '<svg viewBox="0 0 24 24"><path d="M11 18c0 1.1-.9 2-2 2s-2-.9-2-2 .9-2 2-2 2 .9 2 2zm-2-8c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm0-6c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm6 4c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm0 2c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm0 6c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2z"/></svg>',

    options: {
        'width': 520,
        'anchor': '.NB-briefing-preferences-icon',
        'placement': 'bottom -left',
        'offset': {
            top: 4,
            left: 0
        },
        'overlay_top': true,
        'popover_class': 'NB-briefing-popover-container'
    },

    events: {
        "click .NB-briefing-setting-option": "change_setting",
        "click .NB-briefing-style-option": "change_setting",
        "change .NB-modal-feed-chooser": "change_folder",
        "click .NB-briefing-section-item": "toggle_section",
        "click .NB-briefing-section-hint-icon": "stop_propagation",
        "blur .NB-briefing-custom-prompt-input": "save_custom_prompt",
        "mouseenter .NB-briefing-section-hint-icon": "show_hint_popover",
        "mouseleave .NB-briefing-section-hint-icon": "hide_hint_popover",
        "click .NB-briefing-add-keyword-section": "add_custom_section",
        "click .NB-briefing-remove-custom-section": "remove_custom_section",
        "click .NB-briefing-notification-option": "toggle_notification_type",
        "click .NB-briefing-model-option": "change_model",
        "mousedown .NB-briefing-drag-handle": "start_section_drag"
    },

    initialize: function (options) {
        this.options = _.extend({}, this.options, options);
        this.prefs = {};
        this.folders = [];
        NEWSBLUR.ReaderPopover.prototype.initialize.call(this, this.options);

        // briefing_preferences_popover.js: Hide hint popover when mouse leaves the popover itself
        $(document).on('mouseleave.briefing-hint', '.NB-briefing-section-hint-popover', function () {
            var $popover = $(this);
            setTimeout(function () {
                if (!$popover.is(':hover')) {
                    $popover.removeClass('NB-visible');
                }
            }, 100);
        });

        this.load_preferences();
    },

    load_preferences: function () {
        $.ajax({
            url: '/briefing/preferences',
            type: 'GET',
            dataType: 'json',
            success: _.bind(function (data) {
                this.prefs = data;
                this.folders = data.folders || [];
                this.render();
                this.highlight_active_options();
                this.maybe_scroll_to_section();
            }, this)
        });
    },

    // briefing_preferences_popover.js: Honor scroll_to option from email deep links (e.g. ?next=briefing-notifications)
    maybe_scroll_to_section: function () {
        var scroll_to = this.options.scroll_to;
        if (!scroll_to) return;

        var section_class = 'NB-popover-section-' + scroll_to;
        var $section = this.$el.find('.' + section_class);
        if (!$section.length) return;

        _.defer(function () {
            $section[0].scrollIntoView({ behavior: 'smooth', block: 'start' });
            $section.addClass('NB-popover-section-pulse');
            _.delay(function () {
                $section.removeClass('NB-popover-section-pulse');
            }, 2200);
        });
    },

    render: function () {
        NEWSBLUR.ReaderPopover.prototype.render.call(this);

        var sources = this.prefs.story_sources || 'all';
        var selected_folder = sources.indexOf('folder:') === 0 ? sources.slice(7) : null;

        // briefing_preferences_popover.js: Folder-only chooser
        var $folder_chooser = NEWSBLUR.utils.make_folders(selected_folder, gettext("All Site Stories"), 'feed', false);
        $folder_chooser.addClass('NB-modal-feed-chooser');

        var sections = [
            this.make_section(gettext('Auto-generate'), gettext('Automatically generate briefings on schedule'), [
                this.make_control('enabled', [
                    ['true', gettext('On')],
                    ['false', gettext('Off')]
                ])
            ]),
            this.make_section(gettext('How often'), gettext('Schedule when your briefing is generated'), [
                this.make_control('frequency', [
                    ['thrice_daily', gettext('3x daily')],
                    ['twice_daily', gettext('2x daily')],
                    ['daily', gettext('Daily')],
                    ['weekly', gettext('Weekly')]
                ]),
                $.make('div', { className: 'NB-briefing-schedule-controls' }, [
                    this.make_control('preferred_time', [
                        ['morning', gettext('Morning')],
                        ['afternoon', gettext('Afternoon')],
                        ['evening', gettext('Evening')]
                    ]),
                    this.make_control('twice_daily_time', [
                        ['afternoon', gettext('Morning + Afternoon')],
                        ['evening', gettext('Morning + Evening')]
                    ]),
                    this.make_control('thrice_daily_time', [
                        ['morning', gettext('Morning')],
                        ['afternoon', gettext('Afternoon')],
                        ['evening', gettext('Evening')]
                    ]),
                    this.make_control('preferred_day', [
                        ['sun', gettext('Sun')],
                        ['mon', gettext('Mon')],
                        ['tue', gettext('Tue')],
                        ['wed', gettext('Wed')],
                        ['thu', gettext('Thu')],
                        ['fri', gettext('Fri')],
                        ['sat', gettext('Sat')]
                    ])
                ])
            ]),
            this.make_section(gettext('Briefing length'), gettext('Number of stories to include in each briefing'), [
                this.make_control('story_count', [
                    ['10', 'S'],
                    ['15', 'M'],
                    ['20', 'L'],
                    ['25', 'XL']
                ])
            ]),
            this.make_section(gettext('Writing style'), null, [
                this.make_style_chooser()
            ]),
            this.make_section(gettext('Source feeds'), gettext('Choose which feeds are used to build your briefing'), [
                $.make('div', { className: 'NB-briefing-folder-chooser-container' }, [
                    $folder_chooser
                ]),
                this.make_icon_control('read_filter', [
                    ['unread', gettext('Unread'), 'NB-unread-icon'],
                    ['focus', gettext('Focus'), 'NB-focus-icon']
                ]),
                this.make_control('include_read', [
                    ['false', gettext('Unread only')],
                    ['true', gettext('Include read')]
                ])
            ]),
            this.make_sections_ui(),
            this.make_keywords_ui(),
            this.make_model_section(),
            this.make_notification_section()
        ];

        // briefing_preferences_popover.js: Non-archive users can set a schedule here,
        // but the generation task only runs for Premium Archive/Pro accounts. Make
        // that explicit at the top so the settings don't look silently broken.
        // Close the popover before opening the upgrade modal so it isn't hidden
        // behind the popover overlay.
        if (NEWSBLUR.utils.is_briefing_preview()) {
            sections.unshift(NEWSBLUR.utils.make_archive_callout(
                gettext("Scheduled briefings require a Premium Archive subscription. On your plan, briefings are only generated when you use the Generate button."),
                {
                    on_upgrade: _.bind(function () {
                        this.close(function () {
                            NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'briefing' });
                        });
                    }, this)
                }
            ));
        }

        this.$el.html($.make('div', sections));

        this.update_schedule_controls();
        this.update_story_count_labels();

        return this;
    },

    make_section: function (title, description, rows) {
        var label_children = [
            $.make('div', { className: 'NB-popover-section-title' }, title)
        ];
        if (description) {
            label_children.push($.make('div', { className: 'NB-popover-section-description' }, description));
        }
        return $.make('div', { className: 'NB-popover-section' }, [
            $.make('div', { className: 'NB-popover-section-label' }, label_children),
            $.make('div', { className: 'NB-popover-section-controls' }, rows)
        ]);
    },

    make_control: function (setting_name, options) {
        var items = _.map(options, function (opt) {
            return $.make('li', {
                className: 'NB-briefing-setting-option',
                'data-setting': setting_name,
                'data-value': opt[0],
                role: 'button'
            }, opt[1]);
        });

        return $.make('ul', { className: 'segmented-control NB-briefing-control-' + setting_name }, items);
    },

    make_icon_control: function (setting_name, options) {
        // briefing_preferences_popover.js: Segmented control with icons (e.g. unread/focus)
        var items = _.map(options, function (opt) {
            return $.make('li', {
                className: 'NB-briefing-setting-option',
                'data-setting': setting_name,
                'data-value': opt[0],
                role: 'button'
            }, [
                $.make('div', { className: opt[2] }),
                opt[1]
            ]);
        });

        return $.make('ul', { className: 'segmented-control NB-briefing-control-' + setting_name }, items);
    },

    update_schedule_controls: function () {
        // briefing_preferences_popover.js: Show/hide time and day controls based on frequency
        var frequency = this.$('.NB-briefing-control-frequency .NB-active').data('value') || 'daily';
        var $time_control = this.$('.NB-briefing-control-preferred_time');
        var $twice_control = this.$('.NB-briefing-control-twice_daily_time');
        var $thrice_control = this.$('.NB-briefing-control-thrice_daily_time');
        var $day_control = this.$('.NB-briefing-control-preferred_day');

        if (frequency === 'thrice_daily') {
            $time_control.hide();
            $twice_control.hide();
            $thrice_control.show();
            $day_control.hide();
            // briefing_preferences_popover.js: All three slots are always active for 3x daily
            $thrice_control.find('.NB-briefing-setting-option').addClass('NB-active');
        } else if (frequency === 'twice_daily') {
            $time_control.hide();
            $twice_control.show();
            $thrice_control.hide();
            $day_control.hide();
        } else if (frequency === 'daily') {
            $time_control.show();
            $twice_control.hide();
            $thrice_control.hide();
            $day_control.hide();
        } else if (frequency === 'weekly') {
            $time_control.show();
            $twice_control.hide();
            $thrice_control.hide();
            $day_control.show();
        }
    },

    highlight_active_options: function () {
        var prefs = this.prefs;
        var preferred_time = prefs.preferred_time || 'morning';

        this.set_active('enabled', String(prefs.enabled));
        this.set_active('frequency', prefs.frequency || 'daily');
        this.set_active('preferred_time', preferred_time);
        // briefing_preferences_popover.js: For 2x daily, map preferred_time to the combo control
        var twice_value = (preferred_time === 'evening') ? 'evening' : 'afternoon';
        this.set_active('twice_daily_time', twice_value);
        this.set_active('preferred_day', prefs.preferred_day || 'sun');
        this.set_active('story_count', String(prefs.story_count || 5));
        this.set_active('summary_style', prefs.summary_style || 'bullets');
        this.set_active('read_filter', prefs.read_filter || 'unread');
        this.set_active('include_read', String(prefs.include_read));

        this.update_schedule_controls();
        this.update_story_count_labels();
    },

    set_active: function (setting_name, value) {
        var $control = this.$('.NB-briefing-control-' + setting_name);
        $control.find('.NB-briefing-setting-option').removeClass('NB-active');
        $control.find('.NB-briefing-style-option').removeClass('NB-active');
        $control.find('[data-value="' + value + '"]').addClass('NB-active');
    },

    make_sections_ui: function () {
        var sections = this.prefs.sections || {};
        var section_order = this.prefs.section_order || _.pluck(NEWSBLUR.BRIEFING_SECTION_DEFINITIONS, 'key');
        var def_by_key = {};
        _.each(NEWSBLUR.BRIEFING_SECTION_DEFINITIONS, function (def) { def_by_key[def.key] = def; });

        var items = [];
        _.each(section_order, _.bind(function (key) {
            if (key === 'timeless_reads' && !NEWSBLUR.Globals.is_staff) return;
            var def = def_by_key[key];
            if (!def) return;
            var default_enabled = key !== 'timeless_reads';
            var is_enabled = sections.hasOwnProperty(key) ? sections[key] : default_enabled;
            items.push(this.make_section_item(def, is_enabled));
        }, this));

        var $section = this.make_section(gettext('Sections'), gettext('Choose which sections appear in your briefing'), [
            $.make('div', { className: 'NB-briefing-sections' }, items)
        ]);
        $section.find('.NB-popover-section-label').append(
            $.make('div', { className: 'NB-briefing-notification-hint' },
                gettext('Drag to reorder priority. Only shown when matching stories are found.'))
        );
        return $section;
    },

    make_keywords_ui: function () {
        var sections = this.prefs.sections || {};
        var custom_prompts = this.prefs.custom_section_prompts || [];
        var items = [];

        for (var i = 0; i < custom_prompts.length; i++) {
            var custom_key = 'custom_' + (i + 1);
            items.push(this.make_keyword_section_item(i + 1, custom_prompts[i], sections[custom_key]));
        }

        if (custom_prompts.length < NEWSBLUR.MAX_CUSTOM_SECTIONS) {
            items.push($.make('div', { className: 'NB-briefing-add-keyword-section', role: 'button' }, [
                $.make('span', { className: 'NB-briefing-add-custom-icon' }, '+'),
                gettext('Add keyword section')
            ]));
        }

        return this.make_section(gettext('Keyword sections'), gettext('Add keyword filters that create their own briefing section. All keywords must match.'), [
            $.make('div', { className: 'NB-briefing-sections NB-briefing-keyword-sections' }, items)
        ]);
    },

    make_section_item: function (def, is_enabled) {
        var icon_url = $.favicon('briefing:' + def.key);
        return $.make('div', {
            className: 'NB-briefing-section-item' + (is_enabled ? ' NB-active' : ''),
            'data-section': def.key
        }, [
            $.make('div', { className: 'NB-briefing-drag-handle', title: gettext('Drag to reorder') }, this.SVG_DRAG_HANDLE),
            $.make('div', { className: 'NB-briefing-section-checkbox' }),
            $.make('img', { className: 'NB-briefing-section-item-icon', src: icon_url }),
            $.make('div', { className: 'NB-briefing-section-label' }, [
                $.make('div', { className: 'NB-briefing-section-name' }, def.name),
                $.make('div', { className: 'NB-briefing-section-subtitle' }, def.subtitle)
            ])
        ]);
    },

    make_style_chooser: function () {
        var STYLE_OPTIONS = [
            {
                value: 'bullets',
                name: gettext('Bullets'),
                subtitle: gettext('Concise bullet points highlighting key takeaways from each story'),
                icon: 'layout-magazine.svg'
            },
            {
                value: 'editorial',
                name: gettext('Editorial'),
                subtitle: gettext('Flowing narrative that connects stories into a readable digest'),
                icon: 'paragraph.svg'
            },
            {
                value: 'headlines',
                name: gettext('Headlines'),
                subtitle: gettext('Just the headlines, no commentary'),
                icon: 'content-preview-m.svg'
            }
        ];
        var items = _.map(STYLE_OPTIONS, function (opt) {
            var icon_url = NEWSBLUR.Globals.MEDIA_URL + 'img/icons/nouns/' + opt.icon;
            return $.make('div', {
                className: 'NB-briefing-style-option',
                'data-setting': 'summary_style',
                'data-value': opt.value
            }, [
                $.make('div', { className: 'NB-briefing-style-radio' }),
                $.make('img', { className: 'NB-briefing-style-option-icon', src: icon_url }),
                $.make('div', { className: 'NB-briefing-style-option-label' }, [
                    $.make('div', { className: 'NB-briefing-style-option-name' }, opt.name),
                    $.make('div', { className: 'NB-briefing-style-option-subtitle' }, opt.subtitle)
                ])
            ]);
        });
        return $.make('div', { className: 'NB-briefing-style-chooser NB-briefing-control-summary_style' }, items);
    },

    make_keyword_section_item: function (index, prompt, is_enabled) {
        var custom_key = 'custom_' + index;
        var $item = $.make('div', {
            className: 'NB-briefing-section-item NB-briefing-section-custom' + (is_enabled ? ' NB-active' : ''),
            'data-section': custom_key,
            'data-custom-index': index
        }, [
            $.make('div', { className: 'NB-briefing-section-checkbox' }),
            $.make('div', { className: 'NB-briefing-section-label' }, [
                $.make('div', { className: 'NB-briefing-section-name' }, [
                    interpolate(gettext("Keyword section %(value_1)s"), {value_1: index}, true),
                    $.make('img', {
                        className: 'NB-briefing-remove-custom-section',
                        'data-custom-index': index,
                        title: gettext('Remove'),
                        src: NEWSBLUR.Globals.MEDIA_URL + 'img/icons/nouns/close.svg'
                    })
                ]),
                $.make('div', { className: 'NB-briefing-section-subtitle' }, gettext('Matches story titles containing all keywords'))
            ])
        ]);

        var $custom_input = $.make('div', {
            className: 'NB-briefing-section-custom-input'
        }, [
            $.make('input', {
                type: 'text',
                className: 'NB-briefing-custom-prompt-input',
                'data-custom-index': index,
                placeholder: interpolate(gettext('e.g. %(example)s'), {example: NEWSBLUR.BRIEFING_KEYWORD_EXAMPLES[Math.floor(Math.random() * NEWSBLUR.BRIEFING_KEYWORD_EXAMPLES.length)]}, true),
                value: prompt || ''
            }),
            $.make('span', { className: 'NB-briefing-section-hint-icon' }, '\u24D8')
        ]);
        $item.append($custom_input);

        // briefing_preferences_popover.js: Hint popover stored inside the item
        $item.append(this.make_hint_popover());

        return $item;
    },

    make_hint_popover: function () {
        return $.make('div', { className: 'NB-briefing-section-hint-popover' }, [
            $.make('div', { className: 'NB-briefing-section-hint-content' }, [
                $.make('div', { className: 'NB-briefing-section-hint-title' }, gettext('Keyword Section')),
                $.make('div', { className: 'NB-briefing-section-hint-text' },
                    gettext('Enter keywords to create a section for matching stories. Matches exact phrases in story titles and content.')),
                $.make('div', { className: 'NB-briefing-section-hint-examples-title' }, gettext('Examples')),
                $.make('ul', { className: 'NB-briefing-section-hint-examples' },
                    _.shuffle(NEWSBLUR.BRIEFING_KEYWORD_EXAMPLES).slice(0, 4).map(function (ex) {
                        return $.make('li', ex);
                    })
                )
            ])
        ]);
    },

    update_story_count_labels: function () {
        // briefing_preferences_popover.js: Show size label with range for active, just size for others
        var size_labels = {
            '10': { short: 'S', long: 'S (5-10)' },
            '15': { short: 'M', long: 'M (10-15)' },
            '20': { short: 'L', long: 'L (15-20)' },
            '25': { short: 'XL', long: 'XL (20-25)' }
        };
        this.$('.NB-briefing-control-story_count .NB-briefing-setting-option').each(function () {
            var $opt = $(this);
            var value = String($opt.data('value'));
            var is_active = $opt.hasClass('NB-active');
            var labels = size_labels[value] || { short: value, long: value };
            $opt.text(is_active ? labels.long : labels.short);
        });
    },


    // ==========
    // = Events =
    // ==========

    change_setting: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $target = $(e.currentTarget);
        var setting_name = $target.data('setting');
        var value = $target.data('value');

        this.set_active(setting_name, String(value));

        if (setting_name === 'frequency') {
            this.update_schedule_controls();
        }

        if (setting_name === 'story_count') {
            this.update_story_count_labels();
        }

        // briefing_preferences_popover.js: Map twice_daily_time to preferred_time for storage
        if (setting_name === 'twice_daily_time') {
            this.save_preference({ preferred_time: value });
            return;
        }

        // briefing_preferences_popover.js: All three slots always active for 3x daily
        if (setting_name === 'thrice_daily_time') {
            this.$('.NB-briefing-control-thrice_daily_time .NB-briefing-setting-option').addClass('NB-active');
            return;
        }

        var data = {};
        data[setting_name] = value;
        this.save_preference(data);
    },

    change_folder: function (e) {
        var value = $(e.currentTarget).val();
        if (!value) return;

        // briefing_preferences_popover.js: Save folder selection as story_sources
        var story_sources = value ? value.replace('river:', 'folder:') : 'all';
        if (story_sources === 'folder:') {
            story_sources = 'all';
        }
        this.save_preference({ story_sources: story_sources });
    },

    stop_propagation: function (e) {
        e.stopPropagation();
    },

    toggle_section: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $target = $(e.target);
        // briefing_preferences_popover.js: Don't toggle when clicking input, remove button, drag handle, or hint icon
        if ($target.is('input') || $target.closest('.NB-briefing-remove-custom-section').length ||
            $target.closest('.NB-briefing-drag-handle').length) return;

        var $item = $(e.currentTarget);
        $item.toggleClass('NB-active');
        this.save_sections();
    },

    start_section_drag: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var self = this;
        var $item = $(e.currentTarget).closest('.NB-briefing-section-item');
        var $container = $item.closest('.NB-briefing-sections');
        var items = $container.children('.NB-briefing-section-item');
        var start_index = items.index($item);
        var item_height = $item.outerHeight();
        var start_y = e.pageY;
        var current_index = start_index;

        $item.addClass('NB-briefing-section-dragging');

        var on_mousemove = function (move_e) {
            var delta_y = move_e.pageY - start_y;
            $item.css('transform', 'translateY(' + delta_y + 'px)');

            var new_index = Math.max(0, Math.min(items.length - 1,
                start_index + Math.round(delta_y / item_height)));

            if (new_index !== current_index) {
                items.each(function (i) {
                    if (i === start_index) return;
                    var offset = 0;
                    if (start_index < new_index && i > start_index && i <= new_index) {
                        offset = -item_height;
                    } else if (start_index > new_index && i < start_index && i >= new_index) {
                        offset = item_height;
                    }
                    $(this).css('transform', offset ? 'translateY(' + offset + 'px)' : '');
                });
                current_index = new_index;
            }
        };

        var on_mouseup = function () {
            $(document).off('mousemove.section_drag mouseup.section_drag');
            $item.removeClass('NB-briefing-section-dragging');
            items.css('transform', '');

            if (current_index !== start_index) {
                // briefing_preferences_popover.js: Build new order from DOM + drag result
                var section_keys = [];
                items.each(function () { section_keys.push($(this).data('section')); });
                var moved = section_keys.splice(start_index, 1)[0];
                section_keys.splice(current_index, 0, moved);

                // Append custom section keys
                var custom_keys = [];
                _.each(self.prefs.custom_section_prompts || [], function (p, i) {
                    custom_keys.push('custom_' + (i + 1));
                });
                self.prefs.section_order = section_keys.concat(custom_keys);

                // Re-render section items in new order
                var sections = self.prefs.sections || {};
                var def_by_key = {};
                _.each(NEWSBLUR.BRIEFING_SECTION_DEFINITIONS, function (def) { def_by_key[def.key] = def; });
                $container.empty();
                _.each(section_keys, function (key) {
                    if (key === 'timeless_reads' && !NEWSBLUR.Globals.is_staff) return;
                    var def = def_by_key[key];
                    if (!def) return;
                    var default_enabled = key !== 'timeless_reads';
                    var is_enabled = sections.hasOwnProperty(key) ? sections[key] : default_enabled;
                    $container.append(self.make_section_item(def, is_enabled));
                });

                self.save_preference({ section_order: JSON.stringify(self.prefs.section_order) });
            }
        };

        $(document).on('mousemove.section_drag', on_mousemove);
        $(document).on('mouseup.section_drag', on_mouseup);
    },

    add_custom_section: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var custom_prompts = this.prefs.custom_section_prompts || [];
        if (custom_prompts.length >= NEWSBLUR.MAX_CUSTOM_SECTIONS) return;

        custom_prompts.push('');
        this.prefs.custom_section_prompts = custom_prompts;

        var new_index = custom_prompts.length;
        var custom_key = 'custom_' + new_index;

        // briefing_preferences_popover.js: Enable the new custom section by default
        if (!this.prefs.sections) this.prefs.sections = {};
        this.prefs.sections[custom_key] = true;

        // Re-render keyword sections UI
        var $sections_container = this.$('.NB-briefing-keyword-sections');
        var $add_btn = $sections_container.find('.NB-briefing-add-keyword-section');
        var $new_item = this.make_keyword_section_item(new_index, '', true);
        $add_btn.before($new_item);

        if (custom_prompts.length >= NEWSBLUR.MAX_CUSTOM_SECTIONS) {
            $add_btn.remove();
        }

        // briefing_preferences_popover.js: Append new custom key to section_order
        if (this.prefs.section_order) {
            this.prefs.section_order.push(custom_key);
            this.save_preference({ section_order: JSON.stringify(this.prefs.section_order) });
        }

        this.save_sections();
        this.save_custom_prompts();

        // Focus the new input
        $new_item.find('.NB-briefing-custom-prompt-input').focus();
    },

    remove_custom_section: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var index = $(e.currentTarget).data('custom-index');
        var custom_prompts = this.prefs.custom_section_prompts || [];

        // briefing_preferences_popover.js: Remove the custom section and re-index
        custom_prompts.splice(index - 1, 1);
        this.prefs.custom_section_prompts = custom_prompts;

        // Re-index sections keys
        if (this.prefs.sections) {
            for (var i = 1; i <= NEWSBLUR.MAX_CUSTOM_SECTIONS; i++) {
                delete this.prefs.sections['custom_' + i];
            }
            for (var j = 0; j < custom_prompts.length; j++) {
                this.prefs.sections['custom_' + (j + 1)] = true;
            }
        }

        // briefing_preferences_popover.js: Remove the DOM element directly instead of re-rendering
        var $item = $(e.currentTarget).closest('.NB-briefing-section-item');
        $item.find('.NB-briefing-section-hint-icon').each(function () {
            var $pop = $(this).data('popover');
            if ($pop) $pop.remove();
        });
        $item.remove();

        // Re-index remaining keyword section items
        var $sections_container = this.$('.NB-briefing-keyword-sections');
        $sections_container.find('.NB-briefing-section-custom').each(function (idx) {
            var new_index = idx + 1;
            var $el = $(this);
            $el.attr('data-section', 'custom_' + new_index);
            $el.find('.NB-briefing-section-name').contents().first().replaceWith(interpolate(gettext("Keyword section %(value_1)s"), {value_1: new_index}, true));
            $el.find('.NB-briefing-remove-custom-section').attr('data-custom-index', new_index);
            $el.find('.NB-briefing-custom-prompt-input').attr('data-custom-index', new_index);
        });

        // Re-show add button if under max
        if (custom_prompts.length < NEWSBLUR.MAX_CUSTOM_SECTIONS && !$sections_container.find('.NB-briefing-add-keyword-section').length) {
            $sections_container.append($.make('div', { className: 'NB-briefing-add-keyword-section' }, [
                $.make('span', { className: 'NB-briefing-add-custom-icon' }, '+'),
                gettext('Add keyword section')
            ]));
        }

        // briefing_preferences_popover.js: Update section_order to remove old custom keys and re-index
        if (this.prefs.section_order) {
            this.prefs.section_order = _.filter(this.prefs.section_order, function (k) {
                return k.indexOf('custom_') !== 0;
            });
            for (var k = 0; k < custom_prompts.length; k++) {
                this.prefs.section_order.push('custom_' + (k + 1));
            }
            this.save_preference({ section_order: JSON.stringify(this.prefs.section_order) });
        }

        // Save to backend
        this.save_sections();
        this.save_custom_prompts();
    },

    save_sections: function () {
        var sections = {};
        this.$('.NB-briefing-section-item').each(function () {
            sections[$(this).data('section')] = $(this).hasClass('NB-active');
        });
        this.prefs.sections = sections;
        this.save_preference({ sections: JSON.stringify(sections) });
    },

    save_custom_prompts: function () {
        var prompts = [];
        this.$('.NB-briefing-custom-prompt-input').each(function () {
            prompts.push($(this).val());
        });
        this.prefs.custom_section_prompts = prompts;
        this.save_preference({ custom_section_prompts: JSON.stringify(prompts) });
    },

    save_custom_prompt: function (e) {
        this.save_custom_prompts();
    },

    show_hint_popover: function (e) {
        var $icon = $(e.currentTarget);
        // briefing_preferences_popover.js: Use cached popover if available (survives portal to body)
        var $popover = $icon.data('popover');
        if (!$popover) {
            var $item = $icon.closest('.NB-briefing-section-item');
            $popover = $item.find('.NB-briefing-section-hint-popover');
        }
        if (!$popover || !$popover.length) return;

        // briefing_preferences_popover.js: Portal to body for proper overflow handling
        var icon_rect = $icon[0].getBoundingClientRect();
        $popover.appendTo('body');

        // briefing_preferences_popover.js: Measure popover height, flip above icon if no room below
        $popover.css({ position: 'fixed', visibility: 'hidden', display: 'block', top: 0, left: 0, right: 'auto', bottom: 'auto' });
        var popover_height = $popover.outerHeight();
        var space_below = window.innerHeight - icon_rect.bottom - 8;
        var space_above = icon_rect.top - 8;
        var place_above = space_below < popover_height && space_above > space_below;

        // briefing_preferences_popover.js: inline_end_alignment_css opens the popover toward the screen's middle in LTR and RTL.
        $popover.css(_.extend({
            visibility: '',
            display: ''
        }, NEWSBLUR.utils.inline_end_alignment_css(icon_rect)));
        if (place_above) {
            $popover.css({ top: 'auto', bottom: (window.innerHeight - icon_rect.top + 8) + 'px' });
        } else {
            $popover.css({ top: (icon_rect.bottom + 8) + 'px', bottom: 'auto' });
        }
        $popover.addClass('NB-visible');
        $icon.data('popover', $popover);

        // briefing_preferences_popover.js: Bind mouseleave on the portaled popover so it hides when mouse leaves
        if (!$popover.data('mouseleave-bound')) {
            $popover.on('mouseleave', function () {
                var $p = $(this);
                setTimeout(function () {
                    if (!$p.is(':hover') && !$icon.is(':hover')) {
                        $p.removeClass('NB-visible');
                    }
                }, 100);
            });
            $popover.data('mouseleave-bound', true);
        }
    },

    hide_hint_popover: function (e) {
        var $icon = $(e.currentTarget);
        var $popover = $icon.data('popover');
        if (!$popover) return;

        setTimeout(function () {
            if (!$popover.is(':hover') && !$icon.is(':hover')) {
                $popover.removeClass('NB-visible');
            }
        }, 100);
    },

    make_notification_section: function () {
        var notification_types = this.prefs.notification_types || [];

        var items = _.map([
            ['email', gettext('Email')],
            ['web', gettext('Web')],
            ['ios', 'iOS'],
            ['android', 'Android']
        ], function (opt) {
            var is_active = _.contains(notification_types, opt[0]);
            return $.make('li', {
                className: 'NB-briefing-notification-option NB-briefing-setting-option'
                    + (is_active ? ' NB-active' : ''),
                'data-type': opt[0],
                role: 'button'
            }, opt[1]);
        });

        var controls = [
            $.make('ul', {
                className: 'segmented-control NB-briefing-control-notifications'
            }, items)
        ];

        var $section = this.make_section(gettext('Notifications'), gettext('Get notified when a new briefing is ready'), controls);
        // briefing_preferences_popover.js: Marker class so scroll_to: 'notifications' can find this section
        $section.addClass('NB-popover-section-notifications');
        return $section;
    },

    toggle_notification_type: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $target = $(e.currentTarget);
        $target.toggleClass('NB-active');

        // briefing_preferences_popover.js: Save immediately if feed exists
        if (this.prefs.briefing_feed_id) {
            this.save_notification_types();
        }
    },

    save_notification_types: function () {
        var feed_id = this.prefs.briefing_feed_id;
        if (!feed_id) return;

        var notification_types = [];
        this.$('.NB-briefing-notification-option.NB-active').each(function () {
            notification_types.push($(this).data('type'));
        });

        // briefing_preferences_popover.js: Save notification prefs via existing notifications API
        $.ajax({
            url: '/notifications/feed/',
            type: 'POST',
            data: {
                'feed_id': feed_id,
                'notification_types': notification_types,
                'notification_filter': 'unread'
            }
        });
    },

    make_model_section: function () {
        var current_model = this.prefs.briefing_model || 'openai';
        var models = this.prefs.briefing_models || [];

        var items = _.map(models, function (m) {
            return $.make('div', {
                className: 'NB-briefing-style-option NB-briefing-model-option'
                    + (m.key === current_model ? ' NB-active' : ''),
                'data-setting': 'briefing_model',
                'data-value': m.key
            }, [
                $.make('div', { className: 'NB-briefing-style-radio' }),
                $.make('span', {
                    className: 'NB-provider-pill NB-provider-' + m.vendor
                }, m.vendor_display),
                $.make('div', { className: 'NB-briefing-style-option-label' }, [
                    $.make('div', { className: 'NB-briefing-style-option-name' }, m.display_name)
                ])
            ]);
        });

        var controls = [
            $.make('div', {
                className: 'NB-briefing-model-chooser NB-briefing-control-briefing_model'
            }, items)
        ];

        return this.make_section(gettext('AI Model'), gettext('Choose which AI model writes your briefing'), controls);
    },

    change_model: function (e) {
        e.preventDefault();
        e.stopPropagation();

        var $target = $(e.currentTarget);
        var value = $target.data('value');

        this.$('.NB-briefing-model-option').removeClass('NB-active');
        $target.addClass('NB-active');

        this.save_preference({ briefing_model: value });
    },

    save_preference: function (data) {
        $.ajax({
            url: '/briefing/preferences',
            type: 'POST',
            data: data
        });
    }

});
