// Shared classifier constants reused by reader_classifier.js,
// classifier_filter_banner_view.js, and reader.js. Kept here because this
// file loads first in the pipeline and already owns the trainer.
NEWSBLUR.ClassifierConstants = {
    // Types that can drive the classifier filter banner view. Feed and
    // prompt classifiers intentionally aren't included — feed has no
    // filter surface and prompt is AI-only.
    FILTER_TYPES: ['tag', 'author', 'title', 'url', 'text'],
    // "View matching stories" glyph shared by the trainer rows here
    // (make_classifier, make_manage_classifier_item) and the story detail
    // pills in media/js/newsblur/views/story_detail_view.js so every
    // surface shows the same stacked-stories icon.
    MATCHING_STORIES_ICON: '<svg aria-hidden="true" viewBox="0 0 256 256" focusable="false"><path d="M224,104v96a16,16,0,0,1-16,16H48a16,16,0,0,1-16-16V104A16,16,0,0,1,48,88H208A16,16,0,0,1,224,104ZM56,72H200a8,8,0,0,0,0-16H56a8,8,0,0,0,0,16ZM72,40H184a8,8,0,0,0,0-16H72a8,8,0,0,0,0,16Z"/></svg>',

    // reader_classifier.js: Robot glyph for natural language (AI) filters, used by
    // the content filter section header.
    AI_FILTER_ICON: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2a4 4 0 0 0-4 4v2H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10a2 2 0 0 0-2-2h-2V6a4 4 0 0 0-4-4z"/><circle cx="9" cy="15" r="1"/><circle cx="15" cy="15" r="1"/></svg>',

    // Scope toggle icons rendered inside every classifier pill (trainer,
    // manage tab, filter banner). One entry per scope with its tooltip
    // label and inline SVG source.
    SCOPE_ICON_DATA: [
        { key: 'feed', title: gettext('This site only'), svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 11a9 9 0 0 1 9 9"/><path d="M4 4a16 16 0 0 1 16 16"/><circle cx="5" cy="19" r="1"/></svg>' },
        { key: 'folder', title: gettext('All sites in folder'), svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/></svg>' },
        { key: 'global', title: gettext('All sites'), svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/></svg>' }
    ],

    // reader_classifier.js: Pill type labels keyed by classifier type. The keys
    // are protocol identifiers; only the values are shown to the reader.
    TYPE_LABELS: {
        title: gettext('Title'),
        author: gettext('Author'),
        tag: gettext('Tag'),
        text: gettext('Text'),
        feed: gettext('Site'),
        url: gettext('URL'),
        regex: gettext('Regex'),
        prompt: gettext('Content Classifier'),
        image_prompt: gettext('Image Classifier'),
        hidden_text: gettext('Hide Text')
    },

    // reader_classifier.js: Italic text shown in each section's live pill until
    // the reader types or selects something. handle_text_highlight compares the
    // pill text against these same values to tell when nothing is selected.
    PLACEHOLDER_LABELS: {
        text: gettext('Enter text above'),
        title: gettext('Select title phrase'),
        url: gettext('Select URL portion above'),
        author: gettext('Enter author pattern above'),
        prompt: gettext('Describe what to focus or hide'),
        hidden_text: gettext('Enter text above')
    },

    // reader_classifier.js: Elements that start a new line for Hide Text matching, the
    // BLOCK_TAGS in apps/analyzer/hidden_text.py.
    HIDDEN_TEXT_BLOCK_SELECTOR: 'address, article, aside, blockquote, caption, dd, details, div, dl, dt, ' +
        'figcaption, figure, footer, h1, h2, h3, h4, h5, h6, header, li, main, nav, ol, p, pre, ' +
        'section, summary, table, td, th, tr, ul',

    // reader_classifier.js: Example in the Hide Text input, a common WordPress feed footer.
    // * matches any text within one paragraph (apps/analyzer/hidden_text.py).
    HIDDEN_TEXT_PLACEHOLDER: gettext('e.g., The post * appeared first on *'),

    // reader_classifier.js: Upgrade notice beside a trainer section header, such
    // as "Regex requires Premium Pro", as one translated sentence with the tier
    // name as the upgrade link (NEWSBLUR.utils.interpolate_nodes in
    // reader_utils.js places it).
    make_premium_notice: function (class_name, message, tier_name) {
        var $tier_link = $.make('a', { href: '#', className: 'NB-classifier-premium-link' }, tier_name);
        return $.make('span', { className: class_name },
            NEWSBLUR.utils.interpolate_nodes(message, { tier_link: $tier_link }));
    },

    // reader_classifier.js: One line of the intelligence slider legend in the
    // trainer intro and outro, such as "[focus icon] are stories you like". The
    // icon is the sentence's subject, so it is a placeholder in the message.
    make_intelligence_bullet: function (icon_name, message) {
        return NEWSBLUR.utils.interpolate_nodes(message, {
            icon: $.make('img', { className: 'NB-trainer-bullet', src: NEWSBLUR.Globals.MEDIA_URL + '/img/icons/nouns/' + icon_name + '.svg' })
        });
    },

    // reader_classifier.js: The test result under an AI filter's input, plus how the
    // filter was understood ("sports" for "Hide anything about sports") when that
    // differs from what was typed, so the reader can tell whether the wording works.
    // The description is model output, so it is set with .text(): $.make's string argument
    // goes through .html().
    make_ai_test_result: function (matched, matched_text, unmatched_text, prompt_text, description) {
        var badge_class = matched ? 'NB-image-filter-status-match' : 'NB-image-filter-status-neutral';
        var $result = [$.make('span', { className: 'NB-image-filter-status-badge ' + badge_class }).text(matched ? matched_text : unmatched_text)];
        if (description && $.trim(description).toLowerCase() !== $.trim(prompt_text).toLowerCase()) {
            $result.push($.make('span', { className: 'NB-ai-filter-understood-as' }).text(
                interpolate(gettext('Understood as: %(description)s'), { description: description }, true)));
        }
        return $result;
    },

    // reader_classifier.js: "What do you like and dislike about this site/story?"
    // as one sentence, with the like/dislike words wrapped in the given tag.
    make_like_dislike_title: function (subject, tag_name, like_class, dislike_class) {
        var message = subject === 'story' ?
            gettext("What do you %(like)s and %(dislike)s about this story?") :
            gettext("What do you %(like)s and %(dislike)s about this site?");
        return NEWSBLUR.utils.interpolate_nodes(message, {
            like: $.make(tag_name, { className: like_class }, gettext('like')),
            dislike: $.make(tag_name, { className: dislike_class }, gettext('dislike'))
        });
    },

    // reader_classifier.js: Builds the floating tooltip for scope toggles and the
    // matching stories button. Tooltip text is set as text, never parsed as HTML.
    // A caption, as on a team site's "All sites" toggle, is a second, quieter line.
    make_tooltip: function (text, extra_class, caption) {
        var $tip = $.make('div', { className: 'NB-scope-tooltip' + (extra_class ? ' ' + extra_class : '') }).text(text);
        if (caption) $tip.append($.make('div', { className: 'NB-scope-tooltip-caption' }).text(caption));
        return $tip;
    },

    // reader_classifier.js: Shows each element's data-tooltip on hover, appended to body
    // so the modal's overflow can't clip it. A click can close the trainer under the
    // pointer, and then mouseleave never fires, so pressing hides the tooltip too.
    // NEWSBLUR.Modal's onClose in common/modal.js clears any that are still up.
    bind_tooltip: function ($elements) {
        $elements.each(function () {
            var $tip = null;
            var hide_tip = function () {
                if ($tip) {
                    $tip.remove();
                    $tip = null;
                }
            };
            $(this).on('mouseenter', function () {
                var text = $(this).attr('data-tooltip');
                if (!text) return;
                hide_tip();
                $tip = NEWSBLUR.ClassifierConstants.make_tooltip(text, null, $(this).attr('data-tooltip-caption'));
                $('body').append($tip);
                var rect = this.getBoundingClientRect();
                $tip.css({
                    top: rect.top - $tip.outerHeight() - 6,
                    left: rect.left + rect.width / 2 - $tip.outerWidth() / 2
                });
            }).on('mouseleave mousedown', hide_tip);
        });
    }
};

NEWSBLUR.ReaderClassifierTrainer = function (options) {
    var defaults = {
        'width': 920,
        'height': 600,
        'training': true,
        modal_container_class: "NB-full-container NB-classifier-container"
    };

    this.flags = {
        'publisher': true,
        'story': false,
        'modal_loading': false,
        'modal_loaded': false
    };
    this.cache = {};
    this.trainer_iterator = -1;
    this.feed_id = null;
    this.options = $.extend({}, defaults, options);
    // As passed in, so make_matching_view_snapshot can reopen this trainer the same way
    this.open_options = _.extend({}, options);
    this.model = NEWSBLUR.assets;
    this.current_tab = 'sitebyside';
    this.all_classifiers_data = null;
    this.manage_dirty_feeds = {};
    // Manage tab filter state
    this.manage_filter_sentiment = 'all'; // 'all', 'like', 'dislike', 'hide'
    this.manage_filter_types = 'all'; // 'all' or specific type: 'title', 'text', 'tag', 'author', 'feed', 'url'
    this.manage_filter_scope = 'all'; // 'all', 'feed', 'folder', 'global'
    this.manage_filter_feed = null; // null = all feeds/folders, or specific feed_id/folder path
    this.manage_filter_search = ''; // search query for filtering
    this.runner_trainer();
};

NEWSBLUR.ReaderClassifierFeed = function (feed_id, options) {
    var defaults = {
        'width': 920,
        'training': false,
        'feed_loaded': true,
        modal_container_class: "NB-full-container NB-classifier-container"
    };

    this.flags = {
        'publisher': true,
        'story': false,
        'modal_loading': false,
        'modal_loaded': false
    };
    this.cache = {};
    this.feed_id = feed_id;
    this.trainer_iterator = -1;
    this.options = $.extend({}, defaults, options);
    this.open_options = _.extend({}, options);
    this.model = NEWSBLUR.assets;
    this.current_tab = 'feed';
    this.all_classifiers_data = null;
    this.manage_dirty_feeds = {};
    this.manage_filter_sentiment = 'all';
    this.manage_filter_types = 'all';
    this.manage_filter_scope = 'all';
    this.manage_filter_feed = null;
    this.manage_filter_search = '';
    this.runner_feed();
};


NEWSBLUR.ReaderClassifierStory = function (story_id, feed_id, options) {
    var defaults = {
        'width': 920,
        'feed_loaded': true,
        modal_container_class: "NB-full-container NB-classifier-container"
    };

    this.flags = {
        'publisher': false,
        'story': true,
        'modal_loading': false,
        'modal_loaded': false
    };
    this.cache = {};
    this.story_id = story_id;
    this.feed_id = feed_id;
    this.original_feed_id = feed_id;
    // if (options.social_feed_id) this.feed_id = options.social_feed_id;
    this.trainer_iterator = -1;
    this.options = $.extend({}, defaults, options);
    this.open_options = _.extend({}, options);
    this.model = NEWSBLUR.assets;
    this.current_tab = 'story';
    this.all_classifiers_data = null;
    this.manage_dirty_feeds = {};
    this.manage_filter_sentiment = 'all';
    this.manage_filter_types = 'all';
    this.manage_filter_scope = 'all';
    this.manage_filter_feed = null;
    this.manage_filter_search = '';
    this.runner_story();
};

var classifier_prototype = {

    runner_trainer: function (reload) {
        if (!reload) {
            this.user_classifiers = {};
        }

        this.classifier_notifications = {};
        this.load_classifier_notifications();

        this.make_trainer_intro();
        if (this.options.restore && this.options.restore.trainer_data) {
            this.restore_matching_view_site();
        } else {
            this.get_feeds_trainer();
        }
        this.handle_cancel();
        this.open_modal(_.bind(function () {
            this.resize_modal();
            this.matching_view_modal_ready();
        }, this));
        this.restore_matching_view_tab();
        // reader_team.js open_place_training: the team's training of a folder, in Manage Training filtered to it.
        if (this.options.manage_feed) this.switch_trainer_tab('manage');

        this.model.preference('has_trained_intelligence', true);
        NEWSBLUR.reader.check_hide_getting_started();

        this.$modal.parent().bind('click.reader_classifer', $.rescope(this.handle_clicks, this));
    },

    runner_feed: function () {
        this.options.social_feed = _.string.include(this.feed_id, 'social:');

        if (!this.model.classifiers[this.feed_id]) {
            this.model.classifiers[this.feed_id] = _.extend({}, this.model.defaults['classifiers']);
        }

        if (this.options.feed_loaded) {
            this.user_classifiers = this.model.classifiers[this.feed_id];
        } else {
            this.user_classifiers = {};
        }

        this.classifier_notifications = {};
        this.load_classifier_notifications();

        this.find_story_and_feed();
        this.make_modal_feed();
        this.handle_hidden_text_input();
        this.make_modal_title();
        this.handle_scoring_info_hover();
        this.handle_cancel();
        this.open_modal(_.bind(function () {
            this.fit_classifiers();
            this.resize_modal();
            this.matching_view_modal_ready();
        }, this));
        this.restore_matching_view_tab();
        this.$modal.parent().bind('click.reader_classifer', $.rescope(this.handle_clicks, this));

        if (!this.options.feed_loaded) {
            _.defer(_.bind(function () {
                this.load_single_feed_trainer();
            }, this));
        } else {
            this.load_team_training();
        }
    },

    runner_story: function () {
        this.options.social_feed = _.string.include(this.feed_id, 'social:');

        if (!this.model.classifiers[this.feed_id]) {
            this.model.classifiers[this.feed_id] = _.extend({}, this.model.defaults['classifiers']);
        }

        if (this.options.feed_loaded) {
            this.user_classifiers = this.model.classifiers[this.feed_id];
        } else {
            this.user_classifiers = {};
        }

        this.classifier_notifications = {};
        this.load_classifier_notifications();

        this.find_story_and_feed();
        this.make_modal_story();
        this.handle_text_highlight();
        this.handle_regex_input();
        this.make_modal_title();
        this.handle_scoring_info_hover();
        this.handle_cancel();
        this.open_modal(_.bind(function () {
            this.fit_classifiers();
            this.resize_modal();
            this.load_prompt_classifiers();
            // Initialize Tipsy tooltips for help icons (now that modal is in DOM)
            this.$modal.find('.NB-classifier-help-icon').tipsy({
                gravity: 's',
                fade: true,
                delayIn: 50,
                opacity: 1
            });
            this.matching_view_modal_ready();
            this.prefill_hidden_text();
        }, this));
        this.restore_matching_view_tab();
        this.$modal.parent().bind('click.reader_classifer', $.rescope(this.handle_clicks, this));

        if (!this.options.feed_loaded) {
            _.defer(_.bind(function () {
                this.load_single_feed_trainer();
            }, this));
        } else {
            this.load_team_training();
        }
    },

    load_previous_feed_in_trainer: function () {
        var trainer_data_length = this.trainer_data.length;
        this.trainer_iterator = this.trainer_iterator - 1;
        var trainer_data = this.trainer_data[this.trainer_iterator];
        // NEWSBLUR.log(['load_previous_feed_in_trainer', this.trainer_iterator, trainer_data]);
        if (!trainer_data || this.trainer_iterator < 0) {
            this.make_trainer_intro();
            this.reload_modal();
        } else {
            this.feed_id = trainer_data['feed_id'];
            this.load_feed(trainer_data);
        }
    },

    load_next_feed_in_trainer: function () {
        var trainer_data_length = this.trainer_data.length;
        this.trainer_iterator += 1;
        var trainer_data = this.trainer_data[this.trainer_iterator];
        // NEWSBLUR.log(['load_next_feed_in_trainer', this.trainer_iterator, trainer_data]);
        if (!trainer_data || this.trainer_iterator >= trainer_data_length) {
            this.make_trainer_outro();
            this.reload_modal();
            this.load_feeds_trainer(null, this.trainer_data);
        } else {
            this.feed_id = trainer_data['feed_id'];
            if (this.model.get_feed(this.feed_id)) {
                this.load_feed(trainer_data);
            } else {
                this.load_next_feed_in_trainer();
            }
        }
    },

    load_feed: function (trainer_data) {
        this.feed_id = trainer_data['feed_id'] || trainer_data['id'];
        this.feed = this.model.get_feed(this.feed_id);
        this.feed_tags = trainer_data['feed_tags'];
        this.feed_authors = trainer_data['feed_authors'];
        this.user_classifiers = trainer_data['classifiers'];
        // reader_classifier.js: on a team site the trainer's answer says which Focus rule its training sends
        // (draw_team_training).
        this.team_training = trainer_data['team'] ? { focus_rule: trainer_data['focus_rule'] || null } : null;
        this.feed_publishers = new Backbone.Collection(trainer_data['popular_publishers']);
        this.feed.set('num_subscribers', trainer_data['num_subscribers'], { silent: true });
        this.options.feed_loaded = true;

        if (!this.model.classifiers[this.feed_id]) {
            this.model.classifiers[this.feed_id] = _.extend({}, this.model.defaults['classifiers']);
        }

        if (this.feed_id in this.cache) {
            this.$modal = this.cache[this.feed_id];
        } else {
            if (this.flags['story']) {
                this.make_modal_story();
                this.handle_text_highlight();
            } else if (this.flags['publisher']) {
                this.make_modal_feed();
                this.handle_hidden_text_input();
                this.make_modal_trainer_count();
            }
            this.make_modal_title();
        }

        this.reload_modal(_.bind(function () {
            this.load_prompt_classifiers();
            this.restore_matching_view_tab();
            this.prefill_hidden_text();
            // After reload_modal finishes sizing the modal around the new content
            _.defer(_.bind(this.restore_matching_view_scroll, this));
        }, this));
    },

    reload_modal: function (callback) {
        this.flags.modal_loading = setInterval(_.bind(function () {
            if (this.flags.modal_loaded) {
                clearInterval(this.flags.modal_loading);

                // For tabbed trainer, update just the Site by Site tab content
                if (this.options['training'] && this.$tab_content) {
                    var $existing_modal = $('.NB-modal');
                    var $existing_tab = $existing_modal.find('.NB-tab-sitebyside');
                    if ($existing_tab.length) {
                        // Update Site by Site tab by replacing it atomically to avoid flash
                        var $new_tab = $.make('div', { className: 'NB-tab NB-tab-sitebyside NB-active' }, [this.$tab_content]);
                        $existing_tab.replaceWith($new_tab);
                        this.$modal = $existing_modal;
                    } else {
                        // First load - use full modal with tabs
                        $('.NB-modal').empty().append(this.$modal.children());
                        this.$modal = $('.NB-modal');
                    }
                    this.$tab_content = null;
                } else {
                    // Original behavior for non-trainer modals
                    $('.NB-modal').empty().append(this.$modal.children());
                    this.$modal = $('.NB-modal');
                }

                $(window).trigger('resize.simplemodal');
                this.handle_cancel();
                this.$modal.parent().scrollTop(0);
                callback && callback();
                this.fit_classifiers();
                this.resize_modal();
            }
        }, this), 125);
    },

    fit_classifiers: function () {
        // CSS flexbox now handles the layout - this function is kept for compatibility
        // but doesn't need to manually calculate heights anymore
    },

    resize_modal: function () {
        var MAX_HEIGHT = 1000;
        var available_height = window.innerHeight - 80;
        var target_height = Math.min(MAX_HEIGHT, available_height);
        var $container = this.$modal.closest('#simplemodal-container.NB-classifier-container');
        if ($container.length) {
            $container.css('height', target_height);
        }
        this.resize();
    },

    get_feeds_trainer: function () {
        this.model.get_feeds_trainer(null, $.rescope(this.load_feeds_trainer, this));
    },

    load_feeds_trainer: function (e, data) {
        var $begin = $('.NB-modal-submit-begin', this.$modal);

        this.trainer_data = data;

        if (!data || !data.length) {
            this.make_trainer_outro();
            this.reload_modal();
        } else {
            $begin.text(gettext('Begin Training'))
                .addClass('NB-modal-submit-green')
                .removeClass('NB-modal-submit-grey')
                .removeClass('NB-disabled');
        }
    },

    retrain_all_sites: function () {
        $('.NB-modal-submit-reset', this.$modal).text(gettext('Rewinding...')).attr('disabled', true).addClass('NB-disabled');

        this.model.retrain_all_sites(_.bind(function (data) {
            this.load_feeds_trainer(null, data);
            this.load_next_feed_in_trainer();
        }, this));
    },

    find_story_and_feed: function () {
        if (this.story_id) {
            this.story = this.model.get_story(this.story_id);
            if (!this.story && this.options.restore) {
                // Back from the matching stories view, the story list may not hold it anymore
                this.story = this.options.restore.story;
            }
        }

        this.feed = this.model.get_feed(this.feed_id);

        if (this.options.feed_loaded && this.feed) {
            this.feed_tags = this.model.get_feed_tags();
            this.feed_authors = this.model.get_feed_authors();
            var $feed_icon = $.favicon_el(this.feed, {
                image_class: 'NB-modal-feed-image feed_favicon',
                emoji_class: 'NB-modal-feed-image NB-feed-emoji',
                colored_class: 'NB-modal-feed-image NB-feed-icon-colored'
            });
            if ($feed_icon) {
                var $existing_icon = $('.NB-modal-subtitle .NB-modal-feed-image, .NB-modal-subtitle .NB-feed-emoji, .NB-modal-subtitle .NB-feed-icon-colored', this.$modal).first();
                if ($existing_icon.length) {
                    $existing_icon.replaceWith($feed_icon);
                } else {
                    $('.NB-modal-subtitle', this.$modal).prepend($feed_icon);
                }
            }
            // reader_classifier.js: a site's name is decoded once and drawn as text (common/text_utils.js).
            $('.NB-modal-subtitle .NB-modal-feed-title', this.$modal).text(NEWSBLUR.text_utils.decode_entities(this.feed.get('feed_title')));
            $('.NB-modal-subtitle .NB-modal-feed-subscribers', this.$modal).html(interpolate(ngettext("%(count)s subscriber", "%(count)s subscribers", this.feed.get('num_subscribers')), {count: Inflector.commas(this.feed.get('num_subscribers'))}, true));
        }
    },

    load_single_feed_trainer: function () {
        var self = this;
        var $loading = $('.NB-modal-loading', this.$modal);
        $loading.addClass('NB-active');

        var get_trainer_fn = this.model.get_feeds_trainer;
        if (this.options.social_feed) {
            get_trainer_fn = this.model.get_social_trainer;
        }
        get_trainer_fn.call(this.model, this.feed_id, function (data) {
            self.trainer_data = data;
            if (data && data.length) {
                // Should only be one feed
                self.load_feed(data[0]);
            }
        });
    },

    make_trainer_intro: function () {
        var self = this;

        var $intro_content = $.make('div', { className: 'NB-trainer-intro-content' }, [
            $.make('h3', { className: 'NB-modal-subtitle' }, gettext('Here\'s what to do:')),
            $.make('ol', { className: 'NB-trainer-points NB-classifiers' }, [
                $.make('li', [
                    $.make('div', { className: 'NB-classifier-example' }),
                    $.make('b', gettext('You will see a bunch of tags and authors.')),
                    gettext(' Sites will be ordered by popularity. Click on what you like and don\'t like.')
                ]),
                $.make('li', [
                    $.make('b', gettext('The intelligence slider filters stories.'))
                ].concat(
                    NEWSBLUR.ClassifierConstants.make_intelligence_bullet('indicator-focus', gettext('%(icon)s are stories you like')),
                    $.make('br'),
                    NEWSBLUR.ClassifierConstants.make_intelligence_bullet('indicator-unread', gettext('%(icon)s are stories you have not yet rated')),
                    $.make('br'),
                    NEWSBLUR.ClassifierConstants.make_intelligence_bullet('indicator-hidden', gettext('%(icon)s are stories you don\'t like'))
                )),
                $.make('li', [
                    $.make('b', gettext('Stop any time you like.')),
                    gettext(' You can easily train individual stories as you read.')
                ])
            ]),
            (!NEWSBLUR.Globals.is_authenticated && $.make('div', { className: 'NB-trainer-not-authenticated' }, gettext('Please create an account and add sites you read. Then you can train them.'))),
            $.make('div', { className: 'NB-modal-submit-bottom' }, [
                $.make('div', { className: 'NB-modal-submit' }, [
                    (!NEWSBLUR.Globals.is_authenticated && $.make('div', { className: 'NB-modal-submit-grey NB-modal-submit-button' }, gettext('Close'))),
                    (NEWSBLUR.Globals.is_authenticated && $.make('div', { className: 'NB-modal-submit-begin NB-modal-submit-button NB-modal-submit-grey NB-disabled' }, gettext('Loading Training...')))
                ])
            ])
        ]);

        this.$modal = $.make('div', { className: 'NB-modal-classifiers NB-modal NB-modal-trainer' }, [
            $.make('div', { className: 'NB-trainer-header' }, [
                $.make('h2', { className: 'NB-modal-title' }, [
                    $.make('div', { className: 'NB-icon' }),
                    gettext('Intelligence Trainer'),
                    $.make('div', { className: 'NB-icon-dropdown' })
                ]),
                $.make('div', { className: 'NB-modal-tabs' }, [
                    $.make('div', { className: 'NB-modal-loading' }),
                    $.make('div', { className: 'NB-modal-tab NB-active NB-modal-tab-sitebyside' }, gettext('Site by Site')),
                    $.make('div', { className: 'NB-modal-tab NB-modal-tab-manage' }, gettext('Manage Training'))
                ])
            ]),
            $.make('div', { className: 'NB-tab NB-tab-sitebyside NB-active' }, [
                $intro_content
            ]),
            $.make('div', { className: 'NB-tab NB-tab-manage' }, [
                $.make('div', { className: 'NB-manage-loading' }, [
                    $.make('div', { className: 'NB-modal-loading NB-active' }),
                    $.make('div', { className: 'NB-manage-loading-text' }, gettext('Loading classifiers...'))
                ])
            ])
        ]);

    },

    make_trainer_outro: function () {
        var self = this;

        var $outro_content = $.make('div', { className: 'NB-trainer-outro-content' }, [
            $.make('h2', { className: 'NB-modal-title' }, gettext('Congratulations! You\'re done.')),
            $.make('h3', { className: 'NB-modal-subtitle' }, gettext('Here\'s what happens next:')),
            $.make('ol', { className: 'NB-trainer-points' }, [
                $.make('li', [
                    $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + '/img/reader/sample_classifier_tag.png', style: 'float: right', width: 135 }),
                    $.make('b', gettext('You can change your opinions.')),
                    ' '
                ].concat(NEWSBLUR.utils.interpolate_nodes(
                    gettext("You can click the %(like_icon)s%(dislike_icon)s buttons next to stories as you read them."), {
                        like_icon: $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + '/img/icons/nouns/thumbs-up.svg', style: 'vertical-align: middle;padding: 0 8px 0 2px', width: 14, height: 20 }),
                        dislike_icon: $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + '/img/icons/nouns/thumbs-down.svg', style: 'vertical-align: top; padding: 0', width: 14, height: 20 })
                    }))),
                $.make('li', [
                    $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + '/img/reader/intelligence_slider_positive.png', style: 'float: right', width: 114, height: 29 }),
                    $.make('b', gettext('As a reminder, use the intelligence slider to select a filter:'))
                ].concat(
                    NEWSBLUR.ClassifierConstants.make_intelligence_bullet('indicator-hidden', gettext('%(icon)s are stories you don\'t like')),
                    $.make('br'),
                    NEWSBLUR.ClassifierConstants.make_intelligence_bullet('indicator-unread', gettext('%(icon)s are stories you have not yet rated')),
                    $.make('br'),
                    NEWSBLUR.ClassifierConstants.make_intelligence_bullet('indicator-focus', gettext('%(icon)s are stories you like'))
                )),
                $.make('li', [
                    $.make('b', gettext('You can also filter out stories you don\'t want to read.')),
                    gettext(' As great as finding good stuff is, you can just as easily ignore the stories you do not like.')
                ])
            ]),
            $.make('div', { className: 'NB-modal-submit-bottom' }, [
                $.make('div', { className: 'NB-modal-submit' }, [
                    $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-reset' }, interpolate(gettext("%(value_1)s Retrain all sites"), {value_1: $.entity('&laquo;')}, true)),
                    $.make('div', { className: 'NB-modal-submit-end NB-modal-submit-button' }, gettext('Close Training and Start Reading'))
                ])
            ])
        ]);

        // Store content for Site by Site tab
        this.$tab_content = $outro_content;
    },

    make_modal_feed: function () {
        var self = this;
        var feed = this.feed;

        // NEWSBLUR.log(['Make feed', feed, this.feed_authors, this.feed_tags, this.options['feed_loaded']]);

        var $feed_content = $.make('div', { className: 'NB-trainer-feed-content' }, [
            $.make('div', { className: 'NB-modal-loading' }),
            $.make('h2', { className: 'NB-modal-title' }, ''),
            $.make('h2', { className: 'NB-modal-subtitle' }, [
                (this.options['training'] && $.make('div', { className: 'NB-classifier-trainer-counts' })),
                $.favicon_el(this.feed, {
                    image_class: 'NB-modal-feed-image feed_favicon',
                    emoji_class: 'NB-modal-feed-image NB-feed-emoji',
                    colored_class: 'NB-modal-feed-image NB-feed-icon-colored'
                }),
                $.make('div', { className: 'NB-modal-feed-heading' }, [
                    $.make('span', { className: 'NB-modal-feed-title' }, this.feed.get('feed_title')),
                    $.make('span', { className: 'NB-modal-feed-subscribers' }, interpolate(ngettext("%(count)s subscriber", "%(count)s subscribers", this.feed.get('num_subscribers')), {count: Inflector.commas(this.feed.get('num_subscribers'))}, true))
                ])
            ]),
            (this.options['feed_loaded'] && this.make_manage_add_row({ scope_values: this.trainer_add_scope_values() })),
            (this.options['feed_loaded'] &&
                $.make('form', { method: 'post', className: 'NB-publisher' }, [
                    ((!_.isEmpty(this.user_classifiers.titles) || !_.isEmpty(this.user_classifiers.title_regex)) && $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifiers' }, [
                        $.make('h5', gettext('Title Phrases')),
                        $.make('div', { className: 'NB-classifier-titles NB-fieldset-fields NB-classifiers' },
                            this.make_user_titles().concat(this.make_user_title_regex())
                        )
                    ])),
                    ((!_.isEmpty(this.user_classifiers.texts) || !_.isEmpty(this.user_classifiers.text_regex) || !_.isEmpty(this.user_classifiers.regex)) && $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifiers' }, [
                        $.make('h5', gettext('Text Phrases')),
                        $.make('div', { className: 'NB-classifier-texts NB-fieldset-fields NB-classifiers' },
                            this.make_user_texts().concat(this.make_user_text_regex())
                        )
                    ])),
                    // Every Hide Text pattern for this site, so one no story matches can be
                    // turned off here too. No story, so no preview.
                    (!this.options.social_feed && this.make_hidden_text_section(null)),
                    (this.feed_authors.length && $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifiers' }, [
                        $.make('h5', gettext('Authors')),
                        $.make('div', { className: 'NB-classifier-authors NB-fieldset-fields NB-classifiers' },
                            this.make_authors(this.feed_authors).concat(this.make_user_authors())
                        )
                    ])),
                    (this.feed_tags.length && $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifiers' }, [
                        $.make('h5', gettext('Categories &amp; Tags')),
                        $.make('div', { className: 'NB-classifier-tags NB-fieldset-fields NB-classifiers' },
                            this.make_tags(this.feed_tags).concat(this.make_user_tags())
                        )
                    ])),
                    (this.feed_publishers && this.feed_publishers.length && $.make('div', { className: 'NB-modal-field NB-fieldset NB-publishers' }, [
                        $.make('h5', gettext('Sharing Stories From These Sites')),
                        $.make('div', { className: 'NB-classifier-publishers NB-fieldset-fields NB-classifiers' },
                            this.make_publishers(this.feed_publishers)
                        )
                    ])),
                    $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifiers' }, [
                        $.make('h5', gettext('Everything by This Publisher')),
                        $.make('div', { className: 'NB-fieldset-fields NB-classifiers' },
                            this.make_publisher(feed)
                        )
                    ])
                ])
            ),
            (!this.options['feed_loaded'] &&
                $.make('form', { method: 'post', className: 'NB-publisher' })),
            (this.options['training'] && $.make('div', { className: 'NB-modal-submit-bottom' }, [
                $.make('div', { className: 'NB-modal-submit' }, [
                    $.make('input', { name: 'feed_id', value: this.feed_id, type: 'hidden' }),
                    $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-back' }, interpolate(gettext("%(value_1)s Back"), {value_1: $.entity('&laquo;')}, true)),
                    $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-green NB-modal-submit-next NB-modal-submit-save' }, interpolate(gettext("Save & Next %(value_1)s"), {value_1: $.entity('&raquo;')}, true)),
                    $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-grey' }, gettext('Close'))
                ])
            ])),
            (!this.options['training'] && $.make('div', { className: 'NB-modal-submit-bottom' }, [
                $.make('div', { className: 'NB-modal-submit' }, [
                    $.make('input', { name: 'story_id', value: this.story_id, type: 'hidden' }),
                    $.make('input', { name: 'feed_id', value: this.feed_id, type: 'hidden' }),
                    $.make('div', { className: 'NB-modal-submit-save NB-modal-submit-button NB-modal-submit-green NB-disabled' }, gettext('Check what you like above...'))
                ])
            ]))
        ]);

        if (this.options['training']) {
            // For trainer, store content for Site by Site tab
            this.$tab_content = $feed_content;
        } else {
            // For standalone feed classifier, add tabs for Train this site / Manage Training
            // Move subtitle from $feed_content to header, remove empty title and loading
            var $subtitle = $feed_content.find('.NB-modal-subtitle').detach();
            $feed_content.find('.NB-modal-title').remove();
            $feed_content.find('.NB-modal-loading').remove();

            this.$modal = $.make('div', { className: 'NB-modal-classifiers NB-modal' }, [
                $.make('h2', { className: 'NB-modal-title' },
                    NEWSBLUR.ClassifierConstants.make_like_dislike_title('site', 'span', 'NB-classifier-like NB-like', 'NB-classifier-dislike NB-dislike')),
                $.make('div', { className: 'NB-modal-header' }, [
                    $subtitle,
                    $.make('div', { className: 'NB-modal-tabs' }, [
                        $.make('div', { className: 'NB-modal-loading' }),
                        $.make('div', { className: 'NB-modal-tab NB-active NB-modal-tab-feed' }, gettext('Train this site')),
                        $.make('div', { className: 'NB-modal-tab NB-modal-tab-manage' }, gettext('Manage Training'))
                    ])
                ]),
                $.make('div', { className: 'NB-tab NB-tab-feed NB-active' }, [
                    $feed_content
                ]),
                $.make('div', { className: 'NB-tab NB-tab-manage' }, [
                    $.make('div', { className: 'NB-manage-loading' }, [
                        $.make('div', { className: 'NB-modal-loading NB-active' }),
                        $.make('div', { className: 'NB-manage-loading-text' }, gettext('Loading classifiers...'))
                    ])
                ])
            ]);
        }
    },

    make_modal_story: function () {
        var self = this;
        var story = this.story;
        var feed = this.feed;

        // NEWSBLUR.log(['Make Story', story, feed]);

        // HTML entities decoding.
        var story_title = _.string.trim($('<div/>').html(story.get('story_title')).text());
        var selected_text = this.options.selected_text || '';

        this.$modal = $.make('div', { className: 'NB-modal-classifiers NB-modal' }, [
            $.make('div', { className: 'NB-modal-loading' }),
            $.make('h2', { className: 'NB-modal-title' },
                NEWSBLUR.ClassifierConstants.make_like_dislike_title('story', 'span', 'NB-classifier-like NB-like', 'NB-classifier-dislike NB-dislike')),
            $.make('div', { className: 'NB-modal-header' }, [
                $.make('h2', { className: 'NB-modal-subtitle' }, [
                    $.favicon_el(this.feed, {
                        image_class: 'NB-modal-feed-image feed_favicon',
                        emoji_class: 'NB-modal-feed-image NB-feed-emoji',
                        colored_class: 'NB-modal-feed-image NB-feed-icon-colored'
                    }),
                    $.make('div', { className: 'NB-modal-feed-heading' }, [
                        $.make('span', { className: 'NB-modal-feed-title' }, this.feed.get('feed_title')),
                        $.make('span', { className: 'NB-modal-feed-subscribers' }, interpolate(ngettext("%(count)s subscriber", "%(count)s subscribers", this.feed.get('num_subscribers')), {count: Inflector.commas(this.feed.get('num_subscribers'))}, true))
                    ])
                ]),
                $.make('div', { className: 'NB-modal-tabs' }, [
                    $.make('div', { className: 'NB-modal-loading' }),
                    $.make('div', { className: 'NB-modal-tab NB-active NB-modal-tab-story' }, gettext('Train this story')),
                    $.make('div', { className: 'NB-modal-tab NB-modal-tab-manage' }, gettext('Manage Training'))
                ])
            ]),
            $.make('div', { className: 'NB-tab NB-tab-story NB-active' }, [
                (this.options['feed_loaded'] && this.make_manage_add_row({ scope_values: this.trainer_add_scope_values() })),
                (this.options['feed_loaded'] &&
                    $.make('form', { method: 'post' }, [
                        // Section 1: Story Text
                        this.make_story_text_section(selected_text, story),
                        // Section 1b: Hide Text (removes text from story bodies, no score)
                        this.make_hidden_text_section(story),
                        // Section 2: Story Title
                        this.make_story_title_section(story_title),
                        // Section 3: URL
                        this.make_story_url_section(story),
                        // Section 4: AI filters, text and image, in one card
                        this.make_ai_filter_card(),
                        // Section 6: Combined Authors (story author + feed authors)
                        this.make_combined_authors_section(story),
                        // Section 7: Combined Tags (story tags + feed tags)
                        this.make_combined_tags_section(story),
                        // Section 8: Publisher
                        this.make_combined_publisher_section(feed)
                    ])
                ),
                (!this.options['feed_loaded'] &&
                    $.make('form', { method: 'post', className: 'NB-publisher' })),
                $.make('div', { className: 'NB-modal-submit-bottom' }, [
                    $.make('div', { className: 'NB-modal-submit' }, [
                        $.make('input', { name: 'story_id', value: this.story_id, type: 'hidden' }),
                        $.make('input', { name: 'feed_id', value: this.feed_id, type: 'hidden' }),
                        $.make('div', { className: 'NB-modal-submit-save NB-modal-submit-button NB-modal-submit-green NB-disabled' }, gettext('Check what you like above...'))
                    ])
                ])
            ]),
            $.make('div', { className: 'NB-tab NB-tab-manage' }, [
                $.make('div', { className: 'NB-manage-loading' }, [
                    $.make('div', { className: 'NB-modal-loading NB-active' }),
                    $.make('div', { className: 'NB-manage-loading-text' }, gettext('Loading classifiers...'))
                ])
            ])
        ]);
    },

    make_story_text_section: function (selected_text, story) {
        var story_content = story.get('story_content') || '';
        var original_text = story.get('original_text') || '';
        var combined_text = story_content + (original_text ? ' ' + original_text : '');

        // Separate text classifiers into matching and non-matching
        var matching_texts = this.make_user_texts(combined_text);
        var matching_text_regex = this.make_user_text_regex(combined_text);
        var non_matching_texts = this.make_user_texts_non_matching(combined_text);
        var non_matching_text_regex = this.make_user_text_regex_non_matching(combined_text);
        var current_folder_names = this.feed ? this.feed.flat_folder_paths() : [];
        var $scoped_groups = this.make_scoped_groups(non_matching_texts.concat(non_matching_text_regex), current_folder_names);

        var $this_story = $.make('div', { className: 'NB-classifier-this-story' }, [
            this.make_classifier('<span class="NB-classifier-text-placeholder">' + _.escape(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.text) + '</span>', '', 'text'),
            $.make('span', matching_texts),
            $.make('span', matching_text_regex)
        ]);

        return $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifier-content-section NB-classifier-text-section', 'data-section': 'text' }, [
            $.make('h5', { className: 'NB-classifier-section-header' }, [
                $.make('span', gettext('Story Text')),
                $.make('span', { className: 'NB-classifier-header-notices' }, [
                    (!NEWSBLUR.Globals.is_archive && !NEWSBLUR.Globals.is_pro && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-archive-notice', gettext('Requires %(tier_link)s'), gettext('Premium Archive'))),
                    (!NEWSBLUR.Globals.is_pro && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-pro-notice', gettext('Regex requires %(tier_link)s'), gettext('Premium Pro'))),
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-scope-notice', gettext('Classifier scope requires %(tier_link)s'), gettext('Premium Archive'))),
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-notif-notice', gettext('Notifications require %(tier_link)s'), gettext('Premium Archive')))
                ])
            ]),
            $.make('div', { className: 'NB-fieldset-fields NB-classifiers' }, [
                $.make('div', { className: 'NB-classifier-section-explainer' }, gettext('Match stories by words or phrases in the body. Highlight text in the story and click Train to auto-fill.')),
                $.make('div', { className: 'NB-classifier-input-row' }, [
                    $.make('input', { type: 'text', value: selected_text || '', className: 'NB-classifier-text-input', placeholder: gettext('Enter text to match...') }),
                    $.make('div', { className: 'NB-classifier-match-type-control' }, [
                        $.make('span', { className: 'NB-match-type-option NB-match-type-exact NB-active', 'data-type': 'exact' }, gettext('Exact phrase')),
                        $.make('span', { className: 'NB-match-type-option NB-match-type-regex', 'data-type': 'regex' }, [
                            gettext('Regex'),
                            $.make('span', { className: 'NB-regex-info-icon' }, 'ⓘ')
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-classifier-validation-inline NB-classifier-text-validation' }),
                this.make_regex_popover(),
                $.make('div', { className: 'NB-classifier-content-classifiers' },
                    [$this_story].concat($scoped_groups)
                )
            ])
        ]);
    },

    // reader_classifier.js: Hide Text removes matching text from story bodies and never
    // changes a story's score. The server does the removing (apps/analyzer/hidden_text.py);
    // the preview here runs the same matching on this story so the reader sees what goes.
    make_hidden_text_section: function (story) {
        var lines = this.hidden_text_lines(story);
        var current_folder_names = this.feed ? this.feed.flat_folder_paths() : [];
        var $matching = [];
        var $others = [];
        _.each([
            [this.user_classifiers.hidden_texts || {}, false],
            [this.user_classifiers.hidden_text_regex || {}, true]
        ], _.bind(function (patterns_and_type) {
            _.each(_.keys(patterns_and_type[0]), _.bind(function (pattern) {
                var is_regex = patterns_and_type[1];
                var $pill = this.make_classifier(pattern, pattern, 'hidden_text', null, null, is_regex);
                if (!story || this.hidden_text_matches(pattern, is_regex, lines).length) {
                    $matching.push($pill);
                } else {
                    $others.push($pill);
                }
            }, this));
        }, this));

        var $this_story = $.make('div', { className: 'NB-classifier-this-story' }, [
            this.make_classifier('<span class="NB-classifier-hidden_text-placeholder">' + _.escape(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.hidden_text) + '</span>', '', 'hidden_text'),
            $.make('span', $matching)
        ]);

        return $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifier-content-section NB-classifier-hidden-text-section', 'data-section': 'hidden_text' }, [
            $.make('h5', { className: 'NB-classifier-section-header' }, [
                $.make('span', gettext('Hide Text')),
                $.make('span', { className: 'NB-classifier-header-notices' }, [
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-archive-notice', gettext('Requires %(tier_link)s'), gettext('Premium Archive'))),
                    (!NEWSBLUR.Globals.is_pro && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-pro-notice', gettext('Regex requires %(tier_link)s'), gettext('Premium Pro')))
                ])
            ]),
            $.make('div', { className: 'NB-fieldset-fields NB-classifiers' }, [
                $.make('div', { className: 'NB-classifier-section-explainer' }, gettext('Remove repeated text from story bodies without hiding the story. Use * to match any text within a paragraph.')),
                $.make('div', { className: 'NB-classifier-input-row' }, [
                    $.make('input', _.extend({
                        type: 'text',
                        className: 'NB-classifier-hidden_text-input',
                        placeholder: NEWSBLUR.ClassifierConstants.HIDDEN_TEXT_PLACEHOLDER
                    }, NEWSBLUR.Globals.is_archive ? {} : { disabled: 'disabled' })),
                    $.make('div', { className: 'NB-classifier-match-type-control' }, [
                        $.make('span', { className: 'NB-match-type-option NB-match-type-exact NB-active', 'data-type': 'exact' }, gettext('Text')),
                        $.make('span', { className: 'NB-match-type-option NB-match-type-regex', 'data-type': 'regex' }, [
                            gettext('Regex'),
                            $.make('span', { className: 'NB-regex-info-icon' }, 'ⓘ')
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-classifier-validation-inline NB-classifier-hidden-text-validation' }),
                $.make('div', { className: 'NB-classifier-hidden-text-preview' }),
                this.make_regex_popover(),
                $.make('div', { className: 'NB-classifier-content-classifiers' },
                    [$this_story].concat(this.make_scoped_groups($others, current_folder_names))
                )
            ])
        ]);
    },

    // reader_classifier.js: The story's text split into the lines Hide Text matches
    // within, the same way as _text_lines in apps/analyzer/hidden_text.py: each block
    // element, and each run of text between <br>s, is its own line. DOMParser keeps the
    // story inert, so nothing in it loads or runs.
    // The server already removed saved patterns' text from story_content, so the trainer
    // matches against the revealed copy (story_content_with_hidden_text) once it's fetched
    // by handle_hidden_text_input.
    hidden_text_lines: function (story) {
        var html = (story && (story.get('story_content_with_hidden_text') || story.get('story_content'))) || '';
        var original_text = story && story.get('original_text');
        var lines = [];
        _.each(_.compact([html, original_text]), function (fragment) {
            var doc = new DOMParser().parseFromString(fragment, 'text/html');
            var walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
            var current = '';
            var current_block = null;
            var pending_break = false;
            var node;
            while ((node = walker.nextNode())) {
                if (node.nodeType === Node.ELEMENT_NODE) {
                    if (node.tagName === 'BR' || node.tagName === 'HR') {
                        pending_break = true;
                    }
                    continue;
                }
                var parent = node.parentElement;
                if (!parent || parent.closest('script, style, template, noscript')) continue;
                var block = parent.closest(NEWSBLUR.ClassifierConstants.HIDDEN_TEXT_BLOCK_SELECTOR);
                if (current && (pending_break || block !== current_block)) {
                    lines.push(current);
                    current = '';
                }
                current += node.nodeValue;
                current_block = block;
                pending_break = false;
            }
            if (current) lines.push(current);
        });
        return lines;
    },

    // reader_classifier.js: A pattern as a RegExp, following compile_hidden_text_pattern
    // in apps/analyzer/hidden_text.py. Returns null for a pattern the server refuses.
    compile_hidden_text_pattern: function (pattern, is_regex) {
        if (!pattern) return null;
        if (is_regex) {
            try {
                return new RegExp(pattern, 'gis');
            } catch (e) {
                return null;
            }
        }
        var parts = pattern.split('*');
        if (!_.any(parts, function (part) { return $.trim(part); })) return null;
        var pieces = [];
        _.each(parts, function (part, index) {
            var words = _.compact($.trim(part).split(/\s+/));
            if (words.length) {
                pieces.push(_.map(words, function (word) {
                    return word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
                }).join('\\s+'));
            }
            if (index < parts.length - 1) {
                var is_edge = (index === 0 && !words.length) ||
                    (index === parts.length - 2 && !$.trim(parts[parts.length - 1]));
                pieces.push(is_edge ? '\\s*[\\s\\S]*\\s*' : '\\s*[\\s\\S]*?\\s*');
            }
        });
        return new RegExp(pieces.join(''), 'gi');
    },

    // reader_classifier.js: The text a Hide Text pattern would remove from these lines.
    hidden_text_matches: function (pattern, is_regex, lines) {
        var regex = this.compile_hidden_text_pattern(pattern, is_regex);
        if (!regex) return [];
        var matches = [];
        _.each(lines, function (line) {
            regex.lastIndex = 0;
            var match;
            while ((match = regex.exec(line))) {
                if (!match[0].length) {
                    regex.lastIndex += 1;
                    continue;
                }
                matches.push(match[0]);
            }
        });
        // The same passage in the story body and the Text view counts once, even when the
        // Text view spaces it differently.
        return _.uniq(matches, false, function (match) {
            return $.trim(match.replace(/\s+/g, ' '));
        });
    },

    make_story_title_section: function (story_title) {
        // Separate title classifiers into matching and non-matching
        var matching_titles = this.make_user_titles(story_title);
        var matching_title_regex = this.make_user_title_regex_matching(story_title);
        var non_matching_titles = this.make_user_titles_non_matching(story_title);
        var non_matching_title_regex = this.make_user_title_regex_non_matching(story_title);
        var current_folder_names = this.feed ? this.feed.flat_folder_paths() : [];
        var $scoped_groups = this.make_scoped_groups(non_matching_titles.concat(non_matching_title_regex), current_folder_names);

        var $this_story = $.make('div', { className: 'NB-classifier-this-story' }, [
            this.make_classifier('<span class="NB-classifier-title-placeholder">' + _.escape(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.title) + '</span>', '', 'title'),
            $.make('span', matching_titles),
            $.make('span', matching_title_regex)
        ]);

        return $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifier-content-section NB-classifier-title-section', 'data-section': 'title' }, [
            $.make('h5', { className: 'NB-classifier-section-header' }, [
                $.make('span', gettext('Story Title')),
                $.make('span', { className: 'NB-classifier-header-notices' }, [
                    (!NEWSBLUR.Globals.is_pro && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-pro-notice', gettext('Regex requires %(tier_link)s'), gettext('Premium Pro'))),
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-scope-notice', gettext('Classifier scope requires %(tier_link)s'), gettext('Premium Archive'))),
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-notif-notice', gettext('Notifications require %(tier_link)s'), gettext('Premium Archive')))
                ])
            ]),
            $.make('div', { className: 'NB-fieldset-fields NB-classifiers' }, [
                $.make('div', { className: 'NB-classifier-section-explainer' }, gettext('Highlight words in the title to train on specific phrases.')),
                $.make('div', { className: 'NB-classifier-input-row' }, [
                    $.make('input', { type: 'text', value: story_title || '', className: 'NB-classifier-title-input' }),
                    $.make('div', { className: 'NB-classifier-match-type-control' }, [
                        $.make('span', { className: 'NB-match-type-option NB-match-type-exact NB-active', 'data-type': 'exact' }, gettext('Exact phrase')),
                        $.make('span', { className: 'NB-match-type-option NB-match-type-regex', 'data-type': 'regex' }, [
                            gettext('Regex'),
                            $.make('span', { className: 'NB-regex-info-icon' }, 'ⓘ')
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-classifier-validation-inline NB-classifier-title-validation' }),
                this.make_regex_popover(),
                $.make('div', { className: 'NB-classifier-content-classifiers' },
                    [$this_story].concat($scoped_groups)
                )
            ])
        ]);
    },

    make_story_url_section: function (story) {
        // Strip protocol from URL for display, keep domain + path
        var story_url = (story.get('story_permalink') || '').replace(/^https?:\/\//, '');

        // Only show URL section for Premium+ users
        if (!NEWSBLUR.Globals.is_premium) {
            return '';
        }

        // Separate URL classifiers into matching (found in this story's URL) and non-matching
        var matching_urls = this.make_user_urls(story_url);
        var matching_url_regex = this.make_user_url_regex_matching(story_url);
        var non_matching_urls = this.make_user_urls_non_matching(story_url);
        var non_matching_url_regex = this.make_user_url_regex_non_matching(story_url);
        var current_folder_names = this.feed ? this.feed.flat_folder_paths() : [];
        var $scoped_groups = this.make_scoped_groups(non_matching_urls.concat(non_matching_url_regex), current_folder_names);

        // Always create the "this story" div with the placeholder, plus any matching URLs
        var $this_story = $.make('div', { className: 'NB-classifier-this-story' }, [
            this.make_classifier('<span class="NB-classifier-url-placeholder">' + _.escape(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.url) + '</span>', '', 'url'),
            $.make('span', matching_urls),
            $.make('span', matching_url_regex)
        ]);

        return $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifier-content-section NB-classifier-url-section', 'data-section': 'url' }, [
            $.make('h5', { className: 'NB-classifier-section-header' }, [
                $.make('span', gettext('Story URL')),
                $.make('span', { className: 'NB-classifier-header-notices' }, [
                    (!NEWSBLUR.Globals.is_pro && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-pro-notice', gettext('Regex requires %(tier_link)s'), gettext('Premium Pro'))),
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-scope-notice', gettext('Classifier scope requires %(tier_link)s'), gettext('Premium Archive'))),
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-notif-notice', gettext('Notifications require %(tier_link)s'), gettext('Premium Archive')))
                ])
            ]),
            $.make('div', { className: 'NB-fieldset-fields NB-classifiers' }, [
                $.make('div', { className: 'NB-classifier-section-explainer' }, gettext('Select part of the URL to match patterns like sections or categories.')),
                $.make('div', { className: 'NB-classifier-input-row' }, [
                    $.make('input', { type: 'text', value: story_url || '', className: 'NB-classifier-url-input', placeholder: gettext('Enter URL pattern to match...') }),
                    $.make('div', { className: 'NB-classifier-match-type-control' }, [
                        $.make('span', { className: 'NB-match-type-option NB-match-type-exact NB-active', 'data-type': 'exact' }, gettext('Exact phrase')),
                        $.make('span', { className: 'NB-match-type-option NB-match-type-regex', 'data-type': 'regex' }, [
                            gettext('Regex'),
                            $.make('span', { className: 'NB-regex-info-icon' }, 'ⓘ')
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-classifier-validation-inline NB-classifier-url-validation' }),
                this.make_regex_popover(),
                $.make('div', { className: 'NB-classifier-content-classifiers' },
                    [$this_story].concat($scoped_groups)
                )
            ])
        ]);
    },

    make_regex_popover: function () {
        return $.make('div', { className: 'NB-classifier-regex-popover' }, [
            $.make('div', { className: 'NB-classifier-regex-popover-content' }, [
                $.make('div', { className: 'NB-classifier-regex-popover-columns' }, [
                    $.make('div', { className: 'NB-classifier-regex-popover-column' }, [
                        $.make('div', { className: 'NB-regex-tip-category' }, gettext('Word Matching')),
                        $.make('ul', { className: 'NB-classifier-regex-popover-list' }, [
                            $.make('li', [$.make('code', '\\bcat\\b'), interpolate(gettext(' — Whole word "%(word)s" only'), {word: 'cat'}, true)]),
                            $.make('li', [$.make('code', '\\bthe cat\\b'), interpolate(gettext(' — Exact phrase "%(phrase)s"'), {phrase: 'the cat'}, true)]),
                            $.make('li', [$.make('code', 'cat|dog|bird'), gettext(' — Any of these words')]),
                            $.make('li', [$.make('code', '\\b(new|latest) release\\b'), interpolate(gettext(' — "%(first)s" or "%(second)s"'), {first: 'new release', second: 'latest release'}, true)]),
                            $.make('li', [$.make('code', 'colou?r'), interpolate(gettext(' — "%(first)s" or "%(second)s" (optional letter)'), {first: 'color', second: 'colour'}, true)])
                        ]),
                        $.make('div', { className: 'NB-regex-tip-category' }, gettext('Position & Greedy')),
                        $.make('ul', { className: 'NB-classifier-regex-popover-list' }, [
                            $.make('li', [$.make('code', '^Breaking'), interpolate(gettext(' — Starts with "%(text)s"'), {text: 'Breaking'}, true)]),
                            $.make('li', [$.make('code', 'update$'), interpolate(gettext(' — Ends with "%(text)s"'), {text: 'update'}, true)]),
                            $.make('li', [$.make('code', '^\\[Video\\]'), interpolate(gettext(' — Starts with "%(text)s"'), {text: '[Video]'}, true)]),
                            $.make('li', [$.make('code', 'breaking.*news'), interpolate(gettext(' — "%(first)s" then anything then "%(second)s"'), {first: 'breaking', second: 'news'}, true)]),
                            $.make('li', [$.make('code', '".*?"'), gettext(' — Non-greedy: each quoted phrase')])
                        ])
                    ]),
                    $.make('div', { className: 'NB-classifier-regex-popover-column' }, [
                        $.make('div', { className: 'NB-regex-tip-category' }, gettext('Numbers & Symbols')),
                        $.make('ul', { className: 'NB-classifier-regex-popover-list' }, [
                            $.make('li', [$.make('code', 'v\\d+'), interpolate(gettext(' — "%(prefix)s" followed by numbers (%(examples)s)'), {prefix: 'v', examples: 'v1, v2, v10'}, true)]),
                            $.make('li', [$.make('code', '\\$\\d+'), interpolate(gettext(' — Dollar amounts (%(examples)s)'), {examples: '$5, $100'}, true)]),
                            $.make('li', [$.make('code', '#\\w+'), interpolate(gettext(' — Hashtags (%(examples)s)'), {examples: '#news, #tech'}, true)]),
                            $.make('li', [$.make('code', '@\\w+'), interpolate(gettext(' — Mentions (%(examples)s)'), {examples: '@user, @company'}, true)]),
                            $.make('li', [$.make('code', '^\\d+\\.'), gettext(' — Starts with number and period')])
                        ]),
                        $.make('div', { className: 'NB-regex-tip-category' }, gettext('Exclusions & Advanced')),
                        $.make('ul', { className: 'NB-classifier-regex-popover-list' }, [
                            $.make('li', [$.make('code', '^(?!.*sponsor)'), interpolate(gettext(' — NOT containing "%(text)s"'), {text: 'sponsor'}, true)]),
                            $.make('li', [$.make('code', '^(?!.*\\bad\\b)'), interpolate(gettext(' — NOT containing word "%(word)s"'), {word: 'ad'}, true)]),
                            $.make('li', [$.make('code', '\\d{4}'), interpolate(ngettext(' — Exactly %(count)s digit (years)', ' — Exactly %(count)s digits (years)', 4), {count: 4}, true)]),
                            $.make('li', [$.make('code', '.{50,}'), interpolate(ngettext(' — At least %(count)s character', ' — At least %(count)s characters', 50), {count: 50}, true)]),
                            $.make('li', [$.make('code', '[A-Z]{2,}'), gettext(' — Two or more capital letters')])
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-classifier-regex-popover-note' }, interpolate(gettext('All patterns are case-insensitive by default. Use %(code)s for word boundaries to avoid partial matches.'), {code: '\\b'}, true))
            ])
        ]);
    },

    make_scoring_popover: function () {
        // Helper to build a mini classifier pill for the examples
        var make_mini_pill = function (label, type, sentiment) {
            var cls = 'NB-scoring-example-pill NB-scoring-pill-' + sentiment;
            var icon_src = sentiment === 'like'
                ? '/media/embed/icons/nouns/thumbs-up.svg'
                : '/media/embed/icons/nouns/thumbs-down.svg';
            var icon_cls = 'NB-scoring-pill-icon NB-scoring-pill-icon-' + sentiment;
            return $.make('span', { className: cls }, [
                $.make('img', { src: icon_src, className: icon_cls }),
                $.make('span', { className: 'NB-scoring-pill-label' }, label)
            ]);
        };

        var make_super_pill = function (label) {
            return $.make('span', { className: 'NB-scoring-example-pill NB-scoring-pill-super-dislike' }, [
                $.make('span', { className: 'NB-scoring-pill-double-icon' }, [
                    $.make('img', { src: '/media/embed/icons/nouns/thumbs-down.svg', className: 'NB-scoring-pill-icon NB-scoring-pill-icon-super-dislike' }),
                    $.make('img', { src: '/media/embed/icons/nouns/thumbs-down.svg', className: 'NB-scoring-pill-icon NB-scoring-pill-icon-super-dislike NB-scoring-pill-icon-shadow' })
                ]),
                $.make('span', { className: 'NB-scoring-pill-label' }, label)
            ]);
        };

        // reader_classifier.js: Two examples cover the whole order, Hide beats Like beats
        // Dislike. An AI filter match is a like or a dislike in that order, like a title
        // or tag match, so it needs no example of its own.
        return $.make('div', { className: 'NB-scoring-popover' }, [
            $.make('div', { className: 'NB-scoring-popover-content' }, [
                // Section 1: Like beats dislikes
                $.make('div', { className: 'NB-scoring-example' }, [
                    $.make('div', { className: 'NB-scoring-example-header' }, gettext('A single like overrides any number of dislikes')),
                    $.make('div', { className: 'NB-scoring-example-pills' }, [
                        make_mini_pill('tech', 'tag', 'dislike'),
                        make_mini_pill('review', 'tag', 'dislike'),
                        make_mini_pill('gadgets', 'tag', 'dislike'),
                        make_mini_pill('roundup', 'title', 'dislike'),
                        make_mini_pill('John Gruber', 'author', 'like')
                    ]),
                    $.make('div', { className: 'NB-scoring-example-result NB-scoring-result-focus' }, [
                        $.make('img', { src: '/media/embed/icons/nouns/indicator-focus.svg', className: 'NB-scoring-result-indicator' }),
                        $.make('span', { className: 'NB-scoring-result-label' }, gettext('Story shows in Focus view'))
                    ])
                ]),
                $.make('hr', { className: 'NB-scoring-divider' }),
                // Section 2: Super dislike beats everything
                $.make('div', { className: 'NB-scoring-example' }, [
                    $.make('div', { className: 'NB-scoring-example-header' }, gettext('Hide overrides everything, even likes')),
                    $.make('div', { className: 'NB-scoring-example-pills' }, [
                        make_mini_pill('John Gruber', 'author', 'like'),
                        make_mini_pill('Apple', 'tag', 'like'),
                        make_mini_pill('review', 'tag', 'dislike'),
                        make_super_pill('rumor')
                    ]),
                    $.make('div', { className: 'NB-scoring-example-result NB-scoring-result-hidden' }, [
                        $.make('img', { src: '/media/embed/icons/nouns/indicator-hidden.svg', className: 'NB-scoring-result-indicator' }),
                        $.make('span', { className: 'NB-scoring-result-label' }, gettext('Story is always hidden'))
                    ])
                ])
            ])
        ]);
    },

    make_combined_authors_section: function (story) {
        var story_author = story.story_authors();
        var feed_authors = this.feed_authors || [];

        // Filter out story author from feed authors to avoid duplication
        var other_authors = feed_authors.filter(function (author_obj) {
            var author = typeof author_obj === 'string' ? author_obj : author_obj[0];
            return author !== story_author;
        });

        // Build combined authors list
        var has_story_author = story_author && story_author.length > 0;
        var has_other_authors = other_authors.length > 0;
        var has_author_regex = !_.isEmpty(this.user_classifiers.author_regex);

        if (!has_story_author && !has_other_authors && !has_author_regex) {
            return '';  // No authors to show
        }

        // Separate author regex classifiers into matching and non-matching
        var matching_author_regex = this.make_user_author_regex_matching(story_author);
        var non_matching_author_regex = this.make_user_author_regex_non_matching(story_author);
        var current_folder_names = this.feed ? this.feed.flat_folder_paths() : [];

        var $story_authors = (has_story_author || matching_author_regex.length) ?
            $.make('div', { className: 'NB-classifier-this-story' }, [
                (has_story_author ? this.make_authors([story_author]) : null),
                this.make_classifier('<span class="NB-classifier-author-placeholder">' + _.escape(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.author) + '</span>', '', 'author'),
                $.make('span', matching_author_regex)
            ]) : '';

        var $scoped_groups = (has_other_authors || non_matching_author_regex.length) ?
            this.make_scoped_groups(this.make_authors(other_authors).concat(non_matching_author_regex), current_folder_names) : [];

        return $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifier-content-section NB-classifier-author-section', 'data-section': 'author' }, [
            $.make('h5', { className: 'NB-classifier-section-header' }, [
                $.make('span', gettext('Story Authors')),
                $.make('span', { className: 'NB-classifier-header-notices' }, [
                    (!NEWSBLUR.Globals.is_pro && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-pro-notice', gettext('Regex requires %(tier_link)s'), gettext('Premium Pro'))),
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-scope-notice', gettext('Classifier scope requires %(tier_link)s'), gettext('Premium Archive'))),
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-notif-notice', gettext('Notifications require %(tier_link)s'), gettext('Premium Archive')))
                ])
            ]),
            $.make('div', { className: 'NB-fieldset-fields NB-classifiers' }, [
                $.make('div', { className: 'NB-classifier-input-row' }, [
                    $.make('input', { type: 'text', value: story_author || '', className: 'NB-classifier-author-input', placeholder: gettext('Enter author pattern...') }),
                    $.make('div', { className: 'NB-classifier-match-type-control' }, [
                        $.make('span', { className: 'NB-match-type-option NB-match-type-exact NB-active', 'data-type': 'exact' }, gettext('Exact phrase')),
                        $.make('span', { className: 'NB-match-type-option NB-match-type-regex', 'data-type': 'regex' }, [
                            gettext('Regex'),
                            $.make('span', { className: 'NB-regex-info-icon' }, 'ⓘ')
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-classifier-validation-inline NB-classifier-author-validation' }),
                this.make_regex_popover(),
                $.make('div', { className: 'NB-classifier-content-classifiers' },
                    [$story_authors].concat($scoped_groups)
                )
            ])
        ]);
    },

    make_combined_tags_section: function (story) {
        var story_tags = story.get('story_tags') || [];
        var feed_tags = this.feed_tags || [];

        // Build a count lookup from feed tags so story tags can show counts
        var feed_tag_counts = {};
        feed_tags.forEach(function (tag_obj) {
            if (typeof tag_obj !== 'string') {
                feed_tag_counts[tag_obj[0].toLowerCase()] = tag_obj[1];
            }
        });

        // Enrich story tags with counts from feed data
        var enriched_story_tags = story_tags.map(function (tag) {
            var tag_name = typeof tag === 'string' ? tag : tag[0];
            var count = feed_tag_counts[tag_name.toLowerCase()];
            if (count) {
                return [tag_name, count];
            }
            return tag;
        });

        // Get story tag names for comparison
        var story_tag_names = story_tags.map(function (tag) {
            return typeof tag === 'string' ? tag.toLowerCase() : tag[0].toLowerCase();
        });

        // Filter out story tags from feed tags to avoid duplication
        var other_tags = feed_tags.filter(function (tag_obj) {
            var tag = typeof tag_obj === 'string' ? tag_obj : tag_obj[0];
            return !_.contains(story_tag_names, tag.toLowerCase());
        });

        // Build combined tags list
        var has_story_tags = enriched_story_tags.length > 0;
        var has_other_tags = other_tags.length > 0;

        if (!has_story_tags && !has_other_tags) {
            return '';  // No tags to show
        }

        var $story_tags = has_story_tags ?
            $.make('div', { className: 'NB-classifier-this-story' }, this.make_tags(enriched_story_tags)) : '';
        var current_folder_names = this.feed ? this.feed.flat_folder_paths() : [];
        var $scoped_groups = has_other_tags ?
            this.make_scoped_groups(this.make_tags(other_tags), current_folder_names) : [];

        return $.make('div', { className: 'NB-modal-field NB-fieldset' }, [
            $.make('h5', { className: 'NB-classifier-section-header' }, [
                $.make('span', gettext('Story Categories &amp; Tags')),
                $.make('span', { className: 'NB-classifier-header-notices' }, [
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-scope-notice', gettext('Classifier scope requires %(tier_link)s'), gettext('Premium Archive'))),
                    (!NEWSBLUR.Globals.is_archive && NEWSBLUR.ClassifierConstants.make_premium_notice(
                        'NB-classifier-notif-notice', gettext('Notifications require %(tier_link)s'), gettext('Premium Archive')))
                ])
            ]),
            $.make('div', { className: 'NB-classifier-tags NB-fieldset-fields NB-classifiers' },
                [$story_tags].concat($scoped_groups)
            )
        ]);
    },

    make_combined_publisher_section: function (feed) {
        var has_other_publishers = this.feed_publishers && this.feed_publishers.length > 0;
        var current_folder_names = this.feed ? this.feed.flat_folder_paths() : [];
        var $scoped_groups = has_other_publishers ?
            this.make_scoped_groups(this.make_publishers(this.feed_publishers), current_folder_names) : [];

        return $.make('div', { className: 'NB-modal-field NB-fieldset' }, [
            $.make('h5', gettext('Publisher')),
            $.make('div', { className: 'NB-fieldset-fields NB-classifiers' },
                [$.make('div', { className: 'NB-classifier-section-explainer' }, gettext('Focus or hide all stories from this publisher.')),
                this.make_publisher(feed)].concat($scoped_groups)
            )
        ]);
    },

    make_content_filter_section: function () {
        var self = this;
        var feed_id = this.feed_id;
        var story = this.story;

        var $prompt_classifier = this.make_prompt_classifier(
            '<span class="NB-classifier-content-prompt-placeholder">' + _.escape(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.prompt) + '</span>', '', 'content'
        );

        var $section = $.make('div', { className: 'NB-classifier-content-filter-section', 'data-section': 'content_prompt' }, [
            $.make('div', { className: 'NB-fieldset-fields NB-classifiers' }, [
                $.make('div', { className: 'NB-classifier-input-row NB-ai-filter-compose' }, [
                    $.make('input', {
                        type: 'text',
                        className: 'NB-classifier-content-prompt-input',
                        placeholder: gettext('e.g., "AI and machine learning" or "local politics"')
                    }),
                    (story && $.make('div', {
                        className: 'NB-content-filter-test-button NB-modal-submit-button NB-modal-submit-green NB-disabled'
                    }, gettext('Test on this story')))
                ]),
                $.make('div', { className: 'NB-content-filter-test-status NB-ai-filter-compose' }),
                $.make('div', { className: 'NB-classifier-content-classifiers' }, [
                    $.make('div', { className: 'NB-classifier-this-story NB-ai-filter-compose', style: 'display: none' }, [
                        $prompt_classifier
                    ]),
                    $.make('div', { className: 'NB-ai-filter-upgrade-banner NB-ai-filter-compose' }),
                    $.make('div', { className: 'NB-content-filter-saved-list' })
                ])
            ])
        ]);

        var $input = $('.NB-classifier-content-prompt-input', $section);
        var $placeholder = $('.NB-classifier-content-prompt-placeholder', $section);
        var $pill_classifier = $placeholder.parents('.NB-classifier').eq(0);
        var $pill_checkboxes = $('.NB-classifier-input-like, .NB-classifier-input-dislike', $pill_classifier);

        var update_content_prompt = function () {
            var text = $.trim($input.val());
            $('.NB-classifier-this-story', $section).toggle(!!text.length);
            var $btn = $('.NB-content-filter-test-button', $section);
            var $banner = $('.NB-ai-filter-upgrade-banner', $section);
            if (text.length) {
                $placeholder.text(text);
                $placeholder.css('font-style', 'normal');
                $pill_checkboxes.val(text);
                if (!$pill_classifier.is('.NB-classifier-like,.NB-classifier-dislike')) {
                    self.change_classifier($pill_classifier, 'like');
                }
                $btn.removeClass('NB-disabled');
                self.show_ai_banner($section);
            } else {
                $placeholder.text(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.prompt);
                $placeholder.css('font-style', 'italic');
                $pill_classifier.removeClass('NB-classifier-like NB-classifier-dislike');
                $btn.addClass('NB-disabled');
                self.show_ai_banner($section);
            }
            $('.NB-content-filter-test-status', $section).empty();
        };

        $input.on('input keyup', update_content_prompt);

        // Test button: call text-only AI to classify this story
        var run_test = function () {
            if (!story) return;
            var prompt_text = $.trim($input.val());
            if (!prompt_text) return;

            var $btn = $('.NB-content-filter-test-button', $section);
            var $status = $('.NB-content-filter-test-status', $section);
            $btn.text(gettext('Testing on this story...')).addClass('NB-disabled');
            $status.empty();

            NEWSBLUR.assets.test_prompt_classifier({
                prompt: prompt_text,
                story_hash: story.get('story_hash'),
                include_images: 'false',
                classifier_type: $pill_classifier.is('.NB-classifier-dislike') ? 'hidden' : 'focus',
                feed_id: feed_id
            }, function (resp) {
                $btn.text(gettext('Test on this story')).removeClass('NB-disabled');
                if (resp.code === 0) {
                    $status.html(NEWSBLUR.ClassifierConstants.make_ai_test_result(
                        resp.classification !== 0,
                        gettext('✓ Story matches this classifier'),
                        gettext('✗ Story does not match this classifier'),
                        prompt_text,
                        resp.description
                    ));
                } else {
                    $status.html($.make('span', { className: 'NB-image-filter-status-badge NB-image-filter-status-error' }, resp.message || gettext('Test failed')));
                }
            });
        };

        $section.on('click', '.NB-content-filter-test-button', function () {
            if (!$(this).hasClass('NB-disabled')) run_test();
        });

        // Enter adds the prompt as a pill to the saved list
        $input.on('keypress', function (e) {
            if (e.which !== 13) return;
            e.preventDefault();

            var prompt_text = $.trim($input.val());
            if (!prompt_text) return;

            var is_dislike = $pill_classifier.is('.NB-classifier-dislike');
            var $pill = self.make_prompt_classifier(prompt_text, prompt_text, 'content');
            var $cl = $('.NB-classifier', $pill);
            if (is_dislike) {
                $cl.addClass('NB-classifier-dislike');
                $('.NB-classifier-input-dislike', $pill).prop('checked', true);
            } else {
                $cl.addClass('NB-classifier-like');
                $('.NB-classifier-input-like', $pill).prop('checked', true);
            }
            $cl.data('original-state', 'neutral');

            var $list = $('.NB-content-filter-saved-list', $section);
            $list.append($pill);

            $input.val('').focus();
            $('.NB-classifier-this-story', $section).hide();
            $pill_classifier.removeClass('NB-classifier-like NB-classifier-dislike');
            $placeholder.text(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.prompt);
            $placeholder.css('font-style', 'italic');
            $('.NB-content-filter-test-status', $section).empty();
            var $btn = $('.NB-content-filter-test-button', $section);
            $btn.addClass('NB-disabled');

            self.show_ai_banner($section);
        });

        return $section;
    },

    // reader_classifier.js: One card for AI filters: a Text / Images switch picks which of the two
    // compose areas shows (make_content_filter_section and make_image_filter_section keep all
    // their wiring), while both saved lists and the month's credits always show below it.
    make_ai_filter_card: function () {
        return $.make('div', { className: 'NB-modal-field NB-fieldset NB-classifier-ai-filter-card', 'data-mode': 'text' }, [
            $.make('h5', { className: 'NB-classifier-section-header' }, [
                $.make('span', { className: 'NB-content-filter-header' }, [
                    $.make('span', { className: 'NB-content-filter-header-icon' }, NEWSBLUR.ClassifierConstants.AI_FILTER_ICON),
                    gettext('Natural language text and image classifier')
                ]),
                $.make('div', { className: 'NB-ai-filter-modes', role: 'tablist' }, [
                    $.make('a', { href: '#', className: 'NB-ai-filter-mode NB-active', 'data-mode': 'text', role: 'tab', 'aria-selected': 'true' }, gettext('Text')),
                    $.make('a', { href: '#', className: 'NB-ai-filter-mode', 'data-mode': 'image', role: 'tab', 'aria-selected': 'false' }, gettext('Images'))
                ])
            ]),
            $.make('div', { className: 'NB-fieldset-fields NB-ai-filter-card-body' }, [
                (this.is_trainer_team_site() && $.make('div', { className: 'NB-classifier-team-line NB-classifier-ai-team-line', dir: 'auto' }, [
                    this.make_team_badge(),
                    $.make('span').text(NEWSBLUR.team_training.ai_line())
                ])),
                this.make_content_filter_section(),
                this.make_image_filter_section(),
                $.make('div', { className: 'NB-ai-credits-trainer' })
            ])
        ]);
    },

    switch_ai_filter_mode: function (mode) {
        var $card = this.$modal.find('.NB-classifier-ai-filter-card');
        $card.attr('data-mode', mode);
        $card.find('.NB-ai-filter-mode').each(function () {
            var selected = $(this).attr('data-mode') === mode;
            $(this).toggleClass('NB-active', selected).attr('aria-selected', selected ? 'true' : 'false');
        });
        var $section = $card.find(mode === 'image' ? '.NB-classifier-image-filter-section' : '.NB-classifier-content-filter-section');
        $section.find('.NB-classifier-content-prompt-input, .NB-classifier-prompt-input').focus();
    },

    // reader_classifier.js: The line under a compose area: for a free account with a natural
    // language classifier, that they only run on Premium; otherwise about how many credits a
    // classifier like this one spends on this site a month, from /analyzer/ai_classifier_usage
    // text_usage_credits_per_month and image_usage_credits_per_month (reader_ai_credits.js).
    show_ai_banner: function ($section) {
        var $banner = $('.NB-ai-filter-upgrade-banner', $section);
        var state = NEWSBLUR.AICredits.state();
        var include_images = $section.is('.NB-classifier-image-filter-section');
        var $content = null;
        if (state && state.pause_reason === 'plan') {
            if (this.ai_card_has_filter()) $content = NEWSBLUR.AICredits.make_plan_banner();
        } else if (NEWSBLUR.AICredits.is_counted(state) && this.ai_usage) {
            var estimate = NEWSBLUR.AICredits.estimate_text(include_images ?
                this.ai_usage.image_usage_credits_per_month : this.ai_usage.text_usage_credits_per_month, include_images);
            $content = estimate && $.make('div', { className: 'NB-ai-filter-estimate' }).text(estimate);
        }
        if ($content) {
            $banner.html($content).show();
        } else {
            $banner.empty().hide();
        }
        this.render_ai_credits_strip();
    },

    ai_card_has_filter: function () {
        if (!this.$modal) return false;
        var $card = this.$modal.find('.NB-classifier-ai-filter-card');
        return $card.find('.NB-content-filter-saved-list .NB-classifier-container, ' +
            '.NB-image-filter-saved-list .NB-classifier-container').length > 0 ||
            _.any($card.find('.NB-classifier-content-prompt-input, .NB-classifier-prompt-input'), function (input) {
                return !!$.trim($(input).val() || '');
            });
    },

    // reader_classifier.js: The month's credits at the bottom of the AI filter card, for every
    // account whose credits are counted (reader_ai_credits.js make_trainer_strip).
    render_ai_credits_strip: function () {
        if (!this.$modal) return;
        var $container = this.$modal.find('.NB-ai-credits-trainer');
        if (!$container.length) return;
        var $strip = NEWSBLUR.AICredits.make_trainer_strip(NEWSBLUR.AICredits.state());
        if ($strip) {
            $container.html($strip).show();
        } else {
            $container.empty().hide();
        }
    },

    // reader_classifier.js: Fresh credits, and what filters on this site spend, each time the
    // trainer opens, since filters may have run since the page loaded.
    refresh_ai_credits: function () {
        var self = this;
        if (this.ai_usage_requested || !NEWSBLUR.Globals.is_authenticated) return;
        this.ai_usage_requested = true;
        NEWSBLUR.assets.get_ai_classifier_usage({ feed_id: this.feed_id }, function (data) {
            if (!data || data.code !== 0 || !self.$modal) return;
            self.ai_usage = data;
            NEWSBLUR.AICredits.update(data.usage_credits);
            self.$modal.find('.NB-classifier-content-filter-section, .NB-classifier-image-filter-section').each(function () {
                self.show_ai_banner($(this));
            });
            self.render_ai_credits_strip();
        });
    },

    load_prompt_classifiers: function () {
        this.refresh_ai_credits();
        if (!this.user_classifiers) return;
        var prompts = this.user_classifiers.prompts || {};
        var image_prompts = this.user_classifiers.image_prompts || {};

        var $content_section = this.$modal.find('.NB-classifier-content-filter-section');
        var $image_section = this.$modal.find('.NB-classifier-image-filter-section');

        if ($content_section.length) {
            this.render_content_filter_list($content_section, prompts);
        }
        if ($image_section.length) {
            this.render_image_filter_list($image_section, image_prompts);
        }
        // Liked natural language classifiers send a Focus rule's notifications too.
        this.draw_team_training();
    },

    render_content_filter_list: function ($section, prompts) {
        var self = this;
        var $list = $('.NB-content-filter-saved-list', $section);
        $list.empty();

        var prompt_keys = _.keys(prompts || {});

        this.show_ai_banner($section);

        if (!prompt_keys.length) return;

        _.each(prompts, function (score, prompt_text) {
            var $pill = self.make_prompt_classifier(prompt_text, prompt_text, 'content');
            var $cl = $('.NB-classifier', $pill);

            if (score > 0) {
                $cl.addClass('NB-classifier-like');
                $('.NB-classifier-input-like', $pill).prop('checked', true);
            } else {
                $cl.addClass('NB-classifier-dislike');
                $('.NB-classifier-input-dislike', $pill).prop('checked', true);
            }
            $cl.data('original-state', score > 0 ? 'like' : 'dislike');

            $list.append($pill);
        });
    },

    make_image_filter_section: function () {
        var self = this;
        var feed_id = this.feed_id;
        var story = this.story;

        // Build image thumbnails from the current story
        var image_urls = (story && story.get('image_urls')) || [];
        var $image_grid = '';
        if (image_urls.length > 0) {
            var $thumbs = [];
            _.each(image_urls, function (url, i) {
                var secure_url = story.image_url(i) || url;
                $thumbs.push($.make('div', { className: 'NB-image-filter-thumb' }, [
                    $.make('img', { src: secure_url, loading: 'lazy' })
                ]));
            });
            $image_grid = $.make('div', { className: 'NB-image-filter-grid NB-ai-filter-compose' }, $thumbs);
        }

        // Build the live classifier pill
        var $prompt_classifier = this.make_prompt_classifier(
            '<span class="NB-classifier-prompt-placeholder">' + _.escape(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.prompt) + '</span>', ''
        );

        var $section = $.make('div', { className: 'NB-classifier-image-filter-section', 'data-section': 'prompt' }, [
            $.make('div', { className: 'NB-fieldset-fields NB-classifiers' }, [
                $image_grid,
                $.make('div', { className: 'NB-classifier-input-row NB-ai-filter-compose' }, [
                    $.make('input', {
                        type: 'text',
                        className: 'NB-classifier-prompt-input',
                        placeholder: gettext('e.g., "food photography" or "charts and graphs"')
                    }),
                    (image_urls.length > 0 && $.make('div', {
                        className: 'NB-image-filter-test-button NB-modal-submit-button NB-modal-submit-green NB-disabled'
                    }, image_urls.length === 1 ? gettext('Test on this image') : gettext('Test on these images')))
                ]),
                $.make('div', { className: 'NB-image-filter-test-status NB-ai-filter-compose' }),
                $.make('div', { className: 'NB-classifier-content-classifiers' }, [
                    $.make('div', { className: 'NB-classifier-this-story NB-ai-filter-compose', style: 'display: none' }, [
                        $prompt_classifier
                    ]),
                    $.make('div', { className: 'NB-ai-filter-upgrade-banner NB-ai-filter-compose' }),
                    $.make('div', { className: 'NB-image-filter-saved-list' })
                ])
            ])
        ]);

        // Wire up input to update the classifier pill as the user types
        var $input = $('.NB-classifier-prompt-input', $section);
        var $placeholder = $('.NB-classifier-prompt-placeholder', $section);
        var $pill_classifier = $placeholder.parents('.NB-classifier').eq(0);
        var $pill_checkboxes = $('.NB-classifier-input-like, .NB-classifier-input-dislike', $pill_classifier);

        var update_prompt_classifier = function () {
            var text = $.trim($input.val());
            $('.NB-classifier-this-story', $section).toggle(!!text.length);
            var $btn = $('.NB-image-filter-test-button', $section);
            var $banner = $('.NB-ai-filter-upgrade-banner', $section);
            if (text.length) {
                $placeholder.text(text);
                $placeholder.css('font-style', 'normal');
                $pill_checkboxes.val(text);
                if (!$pill_classifier.is('.NB-classifier-like,.NB-classifier-dislike')) {
                    self.change_classifier($pill_classifier, 'like');
                }
                $btn.removeClass('NB-disabled');
                self.show_ai_banner($section);
            } else {
                $placeholder.text(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.prompt);
                $placeholder.css('font-style', 'italic');
                $pill_classifier.removeClass('NB-classifier-like NB-classifier-dislike');
                $btn.addClass('NB-disabled');
                self.show_ai_banner($section);
            }
            // Clear previous test results when prompt changes
            self.clear_image_test_results($section);
        };

        $input.on('input keyup', update_prompt_classifier);

        // Test button: call VLM API to classify this story's images against the prompt
        var run_test = function () {
            var prompt_text = $.trim($input.val());
            if (!prompt_text) return;
            if (!story || !image_urls.length) return;

            var $btn = $('.NB-image-filter-test-button', $section);
            var $status = $('.NB-image-filter-test-status', $section);
            $btn.text(gettext('Analyzing images...')).addClass('NB-disabled');
            $status.empty();

            // Show loading state on images
            $('.NB-image-filter-thumb', $section)
                .removeClass('NB-image-filter-thumb-match NB-image-filter-thumb-neutral')
                .addClass('NB-image-filter-thumb-testing');

            NEWSBLUR.assets.test_prompt_classifier({
                prompt: prompt_text,
                story_hash: story.get('story_hash'),
                include_images: 'true',
                classifier_type: $pill_classifier.is('.NB-classifier-dislike') ? 'hidden' : 'focus',
                feed_id: feed_id
            }, function (resp) {
                $btn.text(image_urls.length === 1 ? gettext('Test on this image') : gettext('Test on these images')).removeClass('NB-disabled');
                var $thumbs = $('.NB-image-filter-thumb', $section);
                $thumbs.removeClass('NB-image-filter-thumb-testing');
                // Remove old labels
                $thumbs.find('.NB-image-filter-thumb-label').remove();

                if (resp.code === 0) {
                    var image_results = resp.image_results || [];
                    var match_count = 0;

                    // Apply per-image results. A story with many images only has its first
                    // few judged (apps/analyzer/views.py TEST_PROMPT_MAX_IMAGES), so the
                    // rest stay unlabeled.
                    $thumbs.each(function (i) {
                        if (i >= image_results.length) return;
                        var img_matched = image_results[i] === 1;
                        $(this).addClass(img_matched ? 'NB-image-filter-thumb-match' : 'NB-image-filter-thumb-neutral');
                        var label_text = img_matched ? gettext('Match') : gettext('No match');
                        var label_class = 'NB-image-filter-thumb-label' + (img_matched ? ' NB-image-filter-thumb-label-match' : '');
                        $(this).append($.make('span', { className: label_class }, label_text));
                        if (img_matched) match_count++;
                    });

                    var total = image_results.length;
                    var result_text;
                    if (match_count === 0) {
                        result_text = total === 1 ? gettext('✗ Image does not match this classifier') : gettext('✗ No images match this classifier');
                    } else if (total === 1) {
                        result_text = gettext('✓ Image matches this classifier');
                    } else {
                        result_text = interpolate(ngettext('✓ %(count)s of %(total)s image matches this classifier', '✓ %(count)s of %(total)s images match this classifier', total), {count: match_count, total: total}, true);
                    }
                    $status.html(NEWSBLUR.ClassifierConstants.make_ai_test_result(
                        match_count > 0, result_text, result_text, prompt_text, resp.description
                    ));
                } else {
                    $status.html($.make('span', { className: 'NB-image-filter-status-badge NB-image-filter-status-error' }, resp.message || gettext('Test failed')));
                }
            });
        };

        $section.on('click', '.NB-image-filter-test-button', function () {
            if (!$(this).hasClass('NB-disabled')) run_test();
        });

        // Enter adds the prompt as a pill to the saved list
        $input.on('keypress', function (e) {
            if (e.which !== 13) return;
            e.preventDefault();

            var prompt_text = $.trim($input.val());
            if (!prompt_text) return;

            var is_dislike = $pill_classifier.is('.NB-classifier-dislike');
            var $pill = self.make_prompt_classifier(prompt_text, prompt_text, 'image');
            var $cl = $('.NB-classifier', $pill);
            if (is_dislike) {
                $cl.addClass('NB-classifier-dislike');
                $('.NB-classifier-input-dislike', $pill).prop('checked', true);
            } else {
                $cl.addClass('NB-classifier-like');
                $('.NB-classifier-input-like', $pill).prop('checked', true);
            }
            $cl.data('original-state', 'neutral');

            var $list = $('.NB-image-filter-saved-list', $section);
            $list.append($pill);

            $input.val('').focus();
            $('.NB-classifier-this-story', $section).hide();
            $pill_classifier.removeClass('NB-classifier-like NB-classifier-dislike');
            $placeholder.text(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.prompt);
            $placeholder.css('font-style', 'italic');
            self.clear_image_test_results($section);
            var $btn = $('.NB-image-filter-test-button', $section);
            $btn.addClass('NB-disabled');

            self.show_ai_banner($section);

        });

        return $section;
    },

    clear_image_test_results: function ($section) {
        $('.NB-image-filter-thumb', $section)
            .removeClass('NB-image-filter-thumb-match NB-image-filter-thumb-neutral NB-image-filter-thumb-testing');
        $('.NB-image-filter-thumb-label', $section).remove();
        $('.NB-image-filter-test-status', $section).empty();
    },

    make_prompt_classifier: function (title_html, value, filter_type) {
        // Build a classifier pill for AI prompts. Follows the same DOM structure
        // as make_classifier() so all existing CSS and click handlers apply.
        // filter_type: 'image' (default) or 'content'
        filter_type = filter_type || 'image';

        // Restore the prompt's saved scope (feed-scoped by default) so the
        // scope toggles and the notification bell use the correct scope key.
        var scope_key = filter_type === 'image' ? 'image_prompts_scope' : 'prompts_scope';
        var scope_info = null;
        if (value && this.user_classifiers && this.user_classifiers[scope_key] &&
            value in this.user_classifiers[scope_key]) {
            scope_info = this.user_classifiers[scope_key][value];
        }
        var scope = scope_info ? scope_info.scope : 'feed';
        var folder_name = scope_info ? (scope_info.folder_name || '') : '';

        var label;
        if (filter_type === 'content') {
            label = gettext('Content');
        } else {
            label = gettext('Image');
        }

        // Scope toggle icons — same as make_classifier() for non-feed types
        var $scope_toggles = $.make('span', { className: 'NB-classifier-scope-toggles' });
        var all_sites_caption = NEWSBLUR.team_training.all_sites_caption(this.is_trainer_team_site());
        _.each(NEWSBLUR.ClassifierConstants.SCOPE_ICON_DATA, function (icon) {
            var $toggle = $.make('span', {
                className: 'NB-scope-toggle NB-scope-toggle-' + icon.key + (icon.key === scope ? ' NB-active' : ''),
                'data-tooltip': icon.title
            });
            if (icon.key === 'global' && all_sites_caption) $toggle.attr('data-tooltip-caption', all_sites_caption);
            $toggle.html(icon.svg);
            $toggle.data('scope', icon.key);
            $scope_toggles.append($toggle);
        });

        // Scope badge, notification bell, and type label as separate containers,
        // matching make_classifier() so all existing CSS and handlers apply.
        var $scope_badge = $.make('span', { className: 'NB-classifier-scope-badge' }, [
            $scope_toggles
        ]);
        var $type_label = $.make('span', { className: 'NB-classifier-type-badge' }, [
            $.make('span', { className: 'NB-classifier-type-label' }, label)
        ]);

        // Notification bell: only built for saved prompt pills (non-empty value),
        // never the live preview pill. CSS hides it unless the prompt is a focus
        // (liked) prompt — notifying on a hide prompt is contradictory.
        var notification_type = filter_type === 'image' ? 'image_prompt' : 'prompt';

        var $classifier = $.make('span', { className: 'NB-classifier-container' }, [
            $.make('span', { className: 'NB-classifier NB-classifier-prompt' }, [
                $.make('input', {
                    type: 'checkbox',
                    className: 'NB-classifier-input-like',
                    name: filter_type === 'image' ? 'like_image_prompt' : 'like_prompt',
                    value: value
                }),
                $.make('input', {
                    type: 'checkbox',
                    className: 'NB-classifier-input-dislike',
                    name: filter_type === 'image' ? 'dislike_image_prompt' : 'dislike_prompt',
                    value: value
                }),
                $.make('div', { className: 'NB-classifier-icon-like' }),
                $.make('div', { className: 'NB-classifier-icon-dislike' }, [
                    $.make('div', { className: 'NB-classifier-icon-dislike-inner' })
                ]),
                $.make('label', [
                    $scope_badge,
                    (value && this.make_notification_bell(notification_type, value, scope, folder_name, 1, false)),
                    $type_label,
                    $.make('span', title_html)
                ])
            ])
        ]);

        // Store original state for change tracking
        $('.NB-classifier', $classifier).data('original-state', 'neutral');
        $('.NB-classifier', $classifier).data('scope', scope);
        $('.NB-classifier', $classifier).data('original-scope', scope);
        $('.NB-classifier', $classifier).data('folder-name', folder_name);
        $('.NB-classifier', $classifier).data('original-folder-name', folder_name);

        // Standard hover behavior matching make_classifier()
        var self = this;
        $('.NB-classifier', $classifier).bind('mouseenter', function (e) {
            $(e.currentTarget).addClass('NB-classifier-hover-like');
        }).bind('mouseleave', function (e) {
            $(e.currentTarget).removeClass('NB-classifier-hover-like');
        });

        $('.NB-classifier-icon-dislike', $classifier).bind('mouseenter', function (e) {
            $('.NB-classifier', $classifier).addClass('NB-classifier-hover-dislike');
        }).bind('mouseleave', function (e) {
            $('.NB-classifier', $classifier).removeClass('NB-classifier-hover-dislike');
        });

        $('.NB-classifier-icon-super-dislike', $classifier).bind('mouseenter', function (e) {
            $('.NB-classifier', $classifier).addClass('NB-classifier-hover-super-dislike');
        }).bind('mouseleave', function (e) {
            $('.NB-classifier', $classifier).removeClass('NB-classifier-hover-super-dislike');
        });

        // Scope toggle click handlers
        $('.NB-scope-toggle', $classifier).on('click', function (e) {
            e.stopPropagation();
            e.preventDefault();
            self.select_scope($(this), $classifier);
        });

        NEWSBLUR.ClassifierConstants.bind_tooltip($('.NB-scope-toggle', $classifier));

        return $classifier;
    },

    render_image_filter_list: function ($section, image_prompts) {
        var self = this;
        var $list = $('.NB-image-filter-saved-list', $section);
        $list.empty();

        var prompt_keys = _.keys(image_prompts || {});

        this.show_ai_banner($section);

        if (!prompt_keys.length) return;

        _.each(image_prompts, function (score, prompt_text) {
            var $pill = self.make_prompt_classifier(prompt_text, prompt_text, 'image');
            var $cl = $('.NB-classifier', $pill);

            if (score > 0) {
                $cl.addClass('NB-classifier-like');
                $('.NB-classifier-input-like', $pill).prop('checked', true);
            } else {
                $cl.addClass('NB-classifier-dislike');
                $('.NB-classifier-input-dislike', $pill).prop('checked', true);
            }
            $cl.data('original-state', score > 0 ? 'like' : 'dislike');

            $list.append($pill);
        });
    },

    make_modal_title: function () {
        // For training mode, update the new tab content, not the live modal
        var $container = (this.options['training'] && this.$tab_content) ? this.$tab_content : this.$modal;
        var $modal_title = $('.NB-modal-title', $container);

        var $title = $.make('div', NEWSBLUR.ClassifierConstants.make_like_dislike_title(
            this.flags['story'] ? 'story' : 'site', 'b', 'NB-classifier-title-like', 'NB-classifier-title-dislike'));

        var $explainer = $.make('div', { className: 'NB-classifier-explainer' }, [
            $.make('div', { className: 'NB-explainer-hierarchy' }, [
                $.make('span', { className: 'NB-explainer-level NB-explainer-level-super' }, [
                    $.make('span', { className: 'NB-classifier-title-super-dislike' }, gettext('Hide ')),
                    $.make('span', { className: 'NB-explainer-icon-double-dislike' }, [
                        $.make('img', { src: '/media/embed/icons/nouns/thumbs-down.svg', className: 'NB-explainer-icon NB-explainer-icon-super-dislike' }),
                        $.make('img', { src: '/media/embed/icons/nouns/thumbs-down.svg', className: 'NB-explainer-icon NB-explainer-icon-super-dislike NB-explainer-icon-super-dislike-shadow' })
                    ])
                ]),
                // reader_classifier.js: Hide beats Like beats Dislike, the order of
                // compute_story_score in reader_utils.js. An AI filter match is a like or a
                // dislike in that order, so it has no level of its own.
                $.make('span', { className: 'NB-explainer-separator' }, [
                    $.make('span', { className: 'NB-explainer-separator-line' }),
                    $.make('span', { className: 'NB-explainer-separator-label' }, gettext('beats any')),
                    $.make('span', { className: 'NB-explainer-separator-line' })
                ]),
                $.make('span', { className: 'NB-explainer-level NB-explainer-level-like' }, [
                    $.make('span', { className: 'NB-classifier-title-like' }, gettext('Like ')),
                    $.make('img', { src: '/media/embed/icons/nouns/thumbs-up.svg', className: 'NB-explainer-icon NB-explainer-icon-like' })
                ]),
                $.make('span', { className: 'NB-explainer-separator' }, [
                    $.make('span', { className: 'NB-explainer-separator-line' }),
                    $.make('span', { className: 'NB-explainer-separator-label' }, gettext('beats any')),
                    $.make('span', { className: 'NB-explainer-separator-line' })
                ]),
                $.make('span', { className: 'NB-explainer-level NB-explainer-level-dislike' }, [
                    $.make('span', { className: 'NB-classifier-title-dislike' }, gettext('Dislike ')),
                    $.make('img', { src: '/media/embed/icons/nouns/thumbs-down.svg', className: 'NB-explainer-icon NB-explainer-icon-dislike' })
                ]),
                $.make('span', { className: 'NB-explainer-scoring-info' }, 'ⓘ')
            ]),
            this.make_scoring_popover()
        ]);

        $modal_title.html($title);
        $modal_title.next('.NB-classifier-explainer').remove();
        $modal_title.after($explainer);
        if (this.team_lines_drawn) $container.find('.NB-classifier-team-lines').remove();
        if (this.is_trainer_team_site()) {
            this.team_lines_drawn = true;
            $explainer.after(this.make_team_lines());
        }
    },

    // ===================================
    // = The team's training             =
    // ===================================

    // reader_classifier.js: training on a team site is the team's: anyone on the team changes it, it is kept on the
    // owner's account and it decides Focus and hidden stories for every teammate (common/team_training.js). A site
    // that is no team's, and every site of an account on no team, draws the trainer as it always has.
    is_trainer_team_site: function () {
        var feed_id = this.trainer_feed_id();
        if (this.team_site_feed_id !== feed_id) {
            this.team_site_feed_id = feed_id;
            this.team_site = !this.options.social_feed && !!feed_id && NEWSBLUR.assets.is_team_site(feed_id);
        }
        return this.team_site;
    },

    // The story list's small team mark (.NB-team-badge). label names it for screen readers where no words beside it
    // say it is the team's.
    make_team_badge: function (label) {
        return $.make('span', _.extend({ className: 'NB-classifier-team-badge NB-team-badge' },
            label ? { role: 'img', 'aria-label': label } : { 'aria-hidden': 'true' }));
    },

    // The line under the trainer's question on a team site, and below it, while the site's nearest team rule is a
    // Focus rule, that liked training here sends that rule's notifications (draw_team_training).
    make_team_lines: function () {
        var rules = NEWSBLUR.team_training;
        var root = NEWSBLUR.assets.team_root();
        var feed_title = this.feed ? NEWSBLUR.text_utils.decode_entities(this.feed.get('feed_title')) : '';
        return $.make('div', { className: 'NB-classifier-team-lines' }, _.compact([
            $.make('div', { className: 'NB-classifier-team-line', dir: 'auto' }, [
                this.make_team_badge(),
                $.make('span').text(rules.team_line(feed_title, root && root.team_name))
            ]),
            this.make_team_focus_line()
        ]));
    },

    make_team_focus_line: function () {
        var focus_rule = this.team_training && this.team_training.focus_rule;
        var line = NEWSBLUR.team_training.focus_line(focus_rule);
        if (!line) return null;
        return $.make('div', { className: 'NB-classifier-team-line NB-classifier-team-focus', dir: 'auto' }, [
            $.make('span', { className: 'NB-classifier-team-focus-icon NB-team-icon NB-team-icon-bell', 'aria-hidden': 'true' }),
            $.make('span').text(line)
        ]);
    },

    // The bell mark beside a liked rule whose stories a Focus rule sends, with the places it names for hover and
    // screen readers. focus_rules is a site's focus_rule, or a team folder rule's focus_places.
    make_team_focus_mark: function (focus_rules) {
        var rules = NEWSBLUR.team_training;
        var words = rules.focus_mark(rules.focus_titles(focus_rules), function (titles) {
            return NEWSBLUR.team_notifications.join_names(titles);
        });
        if (!words) return null;
        var $mark = $.make('span', {
            className: 'NB-classifier-team-focus-mark NB-team-icon NB-team-icon-bell',
            role: 'img',
            'aria-label': words,
            'data-tooltip': words
        });
        NEWSBLUR.ClassifierConstants.bind_tooltip($mark);
        return $mark;
    },

    // A team site's trainer opened on a loaded site or a story has its scores but not which Focus rule its training
    // sends, so it asks the site's training once (GET /classifier/<feed_id>, contract section 11).
    load_team_training: function () {
        var self = this;
        if (!this.is_trainer_team_site()) return;
        var feed_id = this.trainer_feed_id();
        this.model.get_feed_classifier(feed_id, function (data) {
            if (!data || !data.team || self.trainer_feed_id() !== feed_id) return;
            self.team_training = { focus_rule: data.focus_rule || null };
            self.draw_team_training();
        });
    },

    // Puts the Focus line and the marks on the liked rules of the site's trainer, once its pills are drawn and again
    // when the site's Focus rule is known. Only a team site's trainer holds team_training.
    draw_team_training: function () {
        if (!this.team_training || !this.$modal || !this.is_trainer_team_site()) return;
        var self = this;
        var focus_rule = this.team_training.focus_rule;
        var $lines = this.$modal.find('.NB-classifier-team-lines');
        $lines.find('.NB-classifier-team-focus').remove();
        $lines.append(this.make_team_focus_line());
        var $tabs = this.$modal.find('.NB-tab').not('.NB-tab-manage');
        $tabs.find('.NB-classifier-team-focus-mark').remove();
        if (!focus_rule) return;
        $tabs.find('.NB-classifier').each(function () {
            var $classifier = $(this);
            var liked = $classifier.data('original-state') === 'like';
            if (!NEWSBLUR.team_training.marks_rule(liked ? 1 : 0, $classifier.data('original-scope'))) return;
            $classifier.after(self.make_team_focus_mark([focus_rule]));
        });
    },

    make_modal_trainer_count: function () {
        // For training mode, update the new tab content, not the live modal
        var $container = (this.options['training'] && this.$tab_content) ? this.$tab_content : this.$modal;
        var $count = $('.NB-classifier-trainer-counts', $container);
        var count = this.trainer_iterator + 1;
        var total = this.trainer_data.length;
        $count.html(count + '/' + total);
    },

    make_user_titles: function (existing_title) {
        var $titles = [];
        var titles = _.keys(this.user_classifiers.titles);

        _.each(titles, _.bind(function (title) {
            // media/js/newsblur/reader/reader_classifier.js: Use scoring semantics when deciding
            // which title classifiers match the current story.
            if (!existing_title || NEWSBLUR.title_classifier_utils.find_match_position(existing_title, title) != -1) {
                var $title = this.make_classifier(title, title, 'title');
                $titles.push($title);
            }
        }, this));

        return $titles;
    },

    make_user_texts: function (story_content) {
        var $texts = [];
        var texts = _.keys(this.user_classifiers.texts || {});

        _.each(texts, _.bind(function (text) {
            // Check if text is in the story content (show all if no story_content provided)
            if (!story_content || story_content.toLowerCase().indexOf(text.toLowerCase()) != -1) {
                var $text = this.make_classifier(text, text, 'text');
                $texts.push($text);
            }
        }, this));

        return $texts;
    },

    make_user_title_regex: function () {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.title_regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            var $regex = this.make_classifier(pattern, pattern, 'title', null, null, true);
            $regexes.push($regex);
        }, this));

        return $regexes;
    },

    make_user_text_regex: function (story_content) {
        var $regexes = [];
        // Support both new 'text_regex' and legacy 'regex' storage
        var regex_classifiers = this.user_classifiers.text_regex || this.user_classifiers.regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            // Check if regex matches the story content
            try {
                var regex = new RegExp(pattern, 'i');
                if (!story_content || regex.test(story_content)) {
                    var $regex = this.make_classifier(pattern, pattern, 'text', null, null, true);
                    $regexes.push($regex);
                }
            } catch (e) {
                // Invalid regex, include it anyway so user can see/edit it
                var $regex = this.make_classifier(pattern, pattern, 'text', null, null, true);
                $regexes.push($regex);
            }
        }, this));

        return $regexes;
    },

    make_user_texts_non_matching: function (story_content) {
        var $texts = [];
        var texts = _.keys(this.user_classifiers.texts || {});

        _.each(texts, _.bind(function (text) {
            // Only include texts that DON'T match the story content
            if (story_content && story_content.toLowerCase().indexOf(text.toLowerCase()) === -1) {
                var $text = this.make_classifier(text, text, 'text');
                $texts.push($text);
            }
        }, this));

        return $texts;
    },

    make_user_text_regex_non_matching: function (story_content) {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.text_regex || this.user_classifiers.regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            // Check if regex does NOT match the story content
            try {
                var regex = new RegExp(pattern, 'i');
                if (story_content && !regex.test(story_content)) {
                    var $regex = this.make_classifier(pattern, pattern, 'text', null, null, true);
                    $regexes.push($regex);
                }
            } catch (e) {
                // Invalid regex - don't include in non-matching (already shown in matching)
            }
        }, this));

        return $regexes;
    },

    make_user_titles_non_matching: function (story_title) {
        var $titles = [];
        var titles = _.keys(this.user_classifiers.titles);

        _.each(titles, _.bind(function (title) {
            // media/js/newsblur/reader/reader_classifier.js: Keep the non-matching list inverse
            // to the word-start matcher used for story scoring.
            if (story_title && NEWSBLUR.title_classifier_utils.find_match_position(story_title, title) === -1) {
                var $title = this.make_classifier(title, title, 'title');
                $titles.push($title);
            }
        }, this));

        return $titles;
    },

    make_user_title_regex_matching: function (story_title) {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.title_regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            // Check if regex matches the story title
            try {
                var regex = new RegExp(pattern, 'i');
                if (!story_title || regex.test(story_title)) {
                    var $regex = this.make_classifier(pattern, pattern, 'title', null, null, true);
                    $regexes.push($regex);
                }
            } catch (e) {
                // Invalid regex, include it anyway so user can see/edit it
                var $regex = this.make_classifier(pattern, pattern, 'title', null, null, true);
                $regexes.push($regex);
            }
        }, this));

        return $regexes;
    },

    make_user_title_regex_non_matching: function (story_title) {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.title_regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            // Check if regex does NOT match the story title
            try {
                var regex = new RegExp(pattern, 'i');
                if (story_title && !regex.test(story_title)) {
                    var $regex = this.make_classifier(pattern, pattern, 'title', null, null, true);
                    $regexes.push($regex);
                }
            } catch (e) {
                // Invalid regex - don't include in non-matching (already shown in matching)
            }
        }, this));

        return $regexes;
    },

    make_user_urls: function (story_url) {
        var $urls = [];
        var url_classifiers = this.user_classifiers.urls || {};
        var story_url_lower = story_url ? story_url.toLowerCase() : '';

        _.each(_.keys(url_classifiers), _.bind(function (pattern) {
            // If story_url provided, only include patterns that match the story URL
            if (!story_url || story_url_lower.indexOf(pattern.toLowerCase()) !== -1) {
                var $url = this.make_classifier(pattern, pattern, 'url');
                $urls.push($url);
            }
        }, this));

        return $urls;
    },

    make_user_urls_non_matching: function (story_url) {
        var $urls = [];
        var url_classifiers = this.user_classifiers.urls || {};
        var story_url_lower = story_url ? story_url.toLowerCase() : '';

        _.each(_.keys(url_classifiers), _.bind(function (pattern) {
            // Only include patterns that DON'T match the story URL
            if (story_url && story_url_lower.indexOf(pattern.toLowerCase()) === -1) {
                var $url = this.make_classifier(pattern, pattern, 'url');
                $urls.push($url);
            }
        }, this));

        return $urls;
    },

    make_user_url_regex: function () {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.url_regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            var $regex = this.make_classifier(pattern, pattern, 'url', null, null, true);
            $regexes.push($regex);
        }, this));

        return $regexes;
    },

    make_user_url_regex_matching: function (story_url) {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.url_regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            // Check if regex matches the story URL
            try {
                var regex = new RegExp(pattern, 'i');
                if (!story_url || regex.test(story_url)) {
                    var $regex = this.make_classifier(pattern, pattern, 'url', null, null, true);
                    $regexes.push($regex);
                }
            } catch (e) {
                // Invalid regex, include it anyway so user can see/edit it
                var $regex = this.make_classifier(pattern, pattern, 'url', null, null, true);
                $regexes.push($regex);
            }
        }, this));

        return $regexes;
    },

    make_user_url_regex_non_matching: function (story_url) {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.url_regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            // Check if regex does NOT match the story URL
            try {
                var regex = new RegExp(pattern, 'i');
                if (story_url && !regex.test(story_url)) {
                    var $regex = this.make_classifier(pattern, pattern, 'url', null, null, true);
                    $regexes.push($regex);
                }
            } catch (e) {
                // Invalid regex - don't include in non-matching (already shown in matching)
            }
        }, this));

        return $regexes;
    },

    make_authors: function (authors) {
        var $authors = [];

        for (var a in authors) {
            var author_obj = authors[a];
            if (typeof author_obj == 'string') {
                var author = author_obj;
                var author_count;
            } else {
                var author = author_obj[0];
                var author_count = author_obj[1];
            }

            if (!author) continue;

            var $author = this.make_classifier(author, author, 'author', author_count);
            $authors.push($author);
        }
        return $authors;
    },

    make_user_authors: function () {
        var $authors = [];
        var user_authors = _.keys(this.user_classifiers.authors);
        var feed_authors = _.map(this.feed_authors, function (author) { return author[0]; });
        var authors = _.reduce(user_authors, function (memo, author, i) {
            if (!_.contains(feed_authors, author)) return memo.concat(author);
            return memo;
        }, []);

        return this.make_authors(authors);
    },

    make_user_author_regex: function () {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.author_regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            var $regex = this.make_classifier(pattern, pattern, 'author', null, null, true);
            $regexes.push($regex);
        }, this));

        return $regexes;
    },

    make_user_author_regex_matching: function (story_author) {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.author_regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            try {
                var regex = new RegExp(pattern, 'i');
                if (!story_author || regex.test(story_author)) {
                    var $regex = this.make_classifier(pattern, pattern, 'author', null, null, true);
                    $regexes.push($regex);
                }
            } catch (e) {
                // Invalid regex - include so user can see/edit it
                var $regex = this.make_classifier(pattern, pattern, 'author', null, null, true);
                $regexes.push($regex);
            }
        }, this));

        return $regexes;
    },

    make_user_author_regex_non_matching: function (story_author) {
        var $regexes = [];
        var regex_classifiers = this.user_classifiers.author_regex || {};

        _.each(_.keys(regex_classifiers), _.bind(function (pattern) {
            try {
                var regex = new RegExp(pattern, 'i');
                if (story_author && !regex.test(story_author)) {
                    var $regex = this.make_classifier(pattern, pattern, 'author', null, null, true);
                    $regexes.push($regex);
                }
            } catch (e) {
                // Invalid regex - skip (already shown in matching)
            }
        }, this));

        return $regexes;
    },

    make_tags: function (tags) {
        var $tags = [];

        for (var t in tags) {
            var tag_obj = tags[t];
            if (typeof tag_obj == 'string') {
                var tag = tag_obj;
                var tag_count;
            } else {
                var tag = tag_obj[0];
                var tag_count = tag_obj[1];
            }

            if (!tag) continue;

            var $tag = this.make_classifier(tag, tag, 'tag', tag_count);
            $tags.push($tag);
        }

        return $tags;
    },

    make_user_tags: function () {
        var $tags = [];
        var user_tags = _.keys(this.user_classifiers.tags);
        var feed_tags = _.map(this.feed_tags, function (tag) { return tag[0]; });
        var tags = _.reduce(user_tags, function (memo, tag, i) {
            if (!_.contains(feed_tags, tag)) return memo.concat(tag);
            return memo;
        }, []);

        return this.make_tags(tags);
    },

    make_publishers: function (publishers) {
        var $publishers = publishers.map(_.bind(function (publisher) {
            return this.make_publisher(publisher);
        }, this));

        return $publishers;
    },

    make_publisher: function (publisher) {
        var $publisher = this.make_classifier(_.string.truncate(publisher.get('feed_title'), 50),
            publisher.id, 'feed', publisher.get('story_count'), publisher);
        return $publisher;
    },

    group_classifiers_by_scope: function (classifiers, current_folder_names) {
        var groups = { feed: [], folder: [], global: [] };
        _.each(classifiers, function ($el) {
            var scope = $('.NB-classifier', $el).data('scope') || 'feed';
            if (scope === 'folder' && current_folder_names) {
                var folder_name = $('.NB-classifier', $el).data('folder-name') || '';
                if (!_.contains(current_folder_names, folder_name)) {
                    return; // Skip classifiers from other folders
                }
            }
            if (groups[scope]) {
                groups[scope].push($el);
            } else {
                groups.feed.push($el);
            }
        });
        return groups;
    },

    make_scoped_groups: function (classifiers, current_folder_names) {
        var groups = this.group_classifiers_by_scope(classifiers, current_folder_names);
        var $sections = [];

        if (groups.feed.length > 0) {
            $sections.push($.make('div', { className: 'NB-classifier-feed-items' }, groups.feed));
        }
        if (groups.folder.length > 0) {
            $sections.push($.make('div', { className: 'NB-classifier-folder-items' }, groups.folder));
        }
        if (groups.global.length > 0) {
            $sections.push($.make('div', { className: 'NB-classifier-global-items' }, groups.global));
        }

        return $sections;
    },

    // ------------------------------------------------------------------
    // Classifier notification bell + popover
    // ------------------------------------------------------------------

    load_classifier_notifications: function () {
        var self = this;
        this.model.load_classifier_notifications(function (data) {
            self.classifier_notifications = (data && data.classifier_notifications) || {};
        });
    },

    make_notification_bell: function (classifier_type, classifier_value, scope, folder_name, score, is_regex) {
        var feed_id = this.feed_id;
        var has_channels = false;
        var active_types = [];
        is_regex = is_regex || false;

        if (classifier_type === 'feed') {
            // Feed-type: read from existing feed notification data
            var feed = this.model.get_feed(classifier_value);
            if (feed) {
                active_types = feed.get('notification_types') || [];
                has_channels = active_types.length > 0;
            }
        } else {
            // Non-feed: read from classifier notifications cache
            var regex_key = is_regex ? 'regex' : '';
            var notif_key = classifier_type + ':' + classifier_value + ':' + regex_key + ':' + scope + ':' + (scope === 'feed' ? feed_id : 0) + ':' + (folder_name || '');
            var notif = this.classifier_notifications && this.classifier_notifications[notif_key];
            if (notif) {
                active_types = notif.notification_types || [];
                has_channels = active_types.length > 0;
            }
        }

        var bell_svg = NEWSBLUR.Views.ClassifierNotificationPopover.BELL_SVG;

        var $indicators = $.make('span', { className: 'NB-classifier-notif-indicators' });
        if (has_channels) {
            _.each(active_types, function (type) {
                var icon_svg = NEWSBLUR.Views.ClassifierNotificationPopover.CHANNEL_ICONS[type];
                if (icon_svg) {
                    var $icon = $.make('span', { className: 'NB-channel-indicator NB-channel-' + type });
                    $icon.html(icon_svg);
                    $indicators.append($icon);
                }
            });
        }

        var $bell_icon = $.make('span', { className: 'NB-bell-icon' });
        $bell_icon.html(bell_svg);

        var $bell = $.make('span', {
            className: 'NB-classifier-notification-bell' + (has_channels ? ' NB-active' : '')
        }, [
            $bell_icon,
            $indicators
        ]);

        // Store data for popover
        $bell.data('classifier-type', classifier_type);
        $bell.data('classifier-value', classifier_value);
        $bell.data('is-regex', is_regex);
        $bell.data('scope', scope);
        $bell.data('original-scope', scope);
        $bell.data('folder-name', folder_name || '');
        $bell.data('original-folder-name', folder_name || '');
        $bell.data('score', score);
        $bell.data('notification-types', active_types.slice());
        $bell.data('original-notification-types', active_types.slice());

        // Bind hover/click for popover
        var self = this;
        $bell.on('mouseenter', function (e) {
            var $this = $(this);
            clearTimeout(self._bell_close_timer);
            self._bell_hover_timer = setTimeout(function () {
                self.show_notification_popover($this);
            }, 200);
        }).on('mouseleave', function () {
            clearTimeout(self._bell_hover_timer);
            self._bell_close_timer = setTimeout(function () {
                if (!self._popover_hovered) {
                    self.close_notification_popover();
                }
            }, 150);
        }).on('click', function (e) {
            e.stopPropagation();
            e.preventDefault();
            clearTimeout(self._bell_hover_timer);
            self.show_notification_popover($(this));
        });

        return $bell;
    },

    show_notification_popover: function ($bell) {
        this.close_notification_popover();

        var classifier_type = $bell.data('classifier-type');
        var classifier_value = $bell.data('classifier-value');
        var scope = $bell.data('scope');
        var folder_name = $bell.data('folder-name');
        var feed_id = this.feed_id;

        // For feed-type classifiers, use existing FeedNotificationView in popover mode
        if (classifier_type === 'feed') {
            var feed = this.model.get_feed(classifier_value);
            if (feed) {
                var feed_view = new NEWSBLUR.Views.FeedNotificationView({
                    model: feed,
                    popover: true,
                    selected: true
                });
                var $popover = $.make('div', { className: 'NB-classifier-notification-popover NB-classifier-notification-popover-feed' });
                $popover.append(feed_view.render().$el);
                $('body').append($popover);

                // Position above the bell
                var rect = $bell[0].getBoundingClientRect();
                var popover_height = $popover.outerHeight();
                $popover.css({
                    top: rect.top - popover_height - 6,
                    left: Math.max(4, rect.left - 20)
                });

                this._active_popover = $popover;
                this._active_popover_bell = $bell;

                var self = this;
                $popover.on('mouseenter', function () {
                    self._popover_hovered = true;
                    clearTimeout(self._bell_close_timer);
                }).on('mouseleave', function () {
                    self._popover_hovered = false;
                    self._bell_close_timer = setTimeout(function () {
                        self.close_notification_popover();
                        // Update bell display after feed notification change
                        var types = feed.get('notification_types') || [];
                        if (types.length > 0) {
                            $bell.addClass('NB-active');
                        } else {
                            $bell.removeClass('NB-active');
                        }
                        var $ind = $bell.find('.NB-classifier-notif-indicators');
                        $ind.empty();
                        _.each(types, function (type) {
                            var svg = NEWSBLUR.Views.ClassifierNotificationPopover.CHANNEL_ICONS[type];
                            if (svg) {
                                var $icon = $.make('span', { className: 'NB-channel-indicator NB-channel-' + type });
                                $icon.html(svg);
                                $ind.append($icon);
                            }
                        });
                    }, 150);
                });

                return;
            }
        }

        // Non-feed: use the ClassifierNotificationPopover
        // Read current notification types from bell data (deferred save model)
        var active_types = $bell.data('notification-types') || [];

        var popover = new NEWSBLUR.Views.ClassifierNotificationPopover({
            classifier_type: classifier_type,
            classifier_value: classifier_value,
            is_regex: $bell.data('is-regex') || false,
            scope: scope,
            feed_id: scope === 'feed' ? feed_id : 0,
            folder_name: folder_name || '',
            is_email: _.contains(active_types, 'email'),
            is_web: _.contains(active_types, 'web'),
            is_ios: _.contains(active_types, 'ios'),
            is_android: _.contains(active_types, 'android'),
            $bell: $bell,
            trainer: this
        });

        var $popover = popover.render().$el;
        $('body').append($popover);

        // Position above the bell
        var rect = $bell[0].getBoundingClientRect();
        var popover_height = $popover.outerHeight();
        $popover.css({
            top: rect.top - popover_height - 6,
            left: Math.max(4, rect.left - 20)
        });

        this._active_popover = $popover;
        this._active_popover_bell = $bell;

        var self = this;
        $popover.on('mouseenter', function () {
            self._popover_hovered = true;
            clearTimeout(self._bell_close_timer);
        }).on('mouseleave', function () {
            self._popover_hovered = false;
            self._bell_close_timer = setTimeout(function () {
                self.close_notification_popover();
            }, 150);
        });
    },

    close_notification_popover: function () {
        if (this._active_popover) {
            this._active_popover.remove();
            this._active_popover = null;
            this._active_popover_bell = null;
        }
        this._popover_hovered = false;
    },

    make_classifier: function (classifier_title, classifier_value, classifier_type, classifier_count, classifier, is_regex) {
        var score = 0;
        // is_regex can be passed explicitly, or detected from classifier_type === 'regex'
        if (is_regex === undefined) {
            is_regex = classifier_type === 'regex';
        }
        var has_filter_view = !!classifier_value && !is_regex &&
            _.contains(NEWSBLUR.ClassifierConstants.FILTER_TYPES, classifier_type);
        var filter_feed_id = this.feed_id;
        // Storage key: regex classifiers use type + '_regex', others use type + 's'
        var storage_key = is_regex ? classifier_type + '_regex' : classifier_type + 's';
        // Input name: regex classifiers save as 'like_title_regex' or 'like_text_regex'
        var input_type = is_regex ? classifier_type + '_regex' : classifier_type;

        // NEWSBLUR.log(['classifiers', this.user_classifiers, classifier_value, this.user_classifiers[classifier_type+'s']]);
        if (this.user_classifiers[storage_key] &&
            classifier_value in this.user_classifiers[storage_key]) {
            score = this.user_classifiers[storage_key][classifier_value];
        }

        // Check scope metadata for this classifier
        var scope_key = classifier_type + 's_scope';
        var scope_info = null;
        if (this.user_classifiers[scope_key] && classifier_value in this.user_classifiers[scope_key]) {
            scope_info = this.user_classifiers[scope_key][classifier_value];
        }
        var scope = scope_info ? scope_info.scope : 'feed';
        var scope_folder_name = scope_info ? scope_info.folder_name : '';

        // Label shows the display type (Text, Title, etc.) not "Regex"
        var classifier_type_title = NEWSBLUR.ClassifierConstants.TYPE_LABELS[classifier_type] || Inflector.capitalize(classifier_type);

        var css_class = 'NB-classifier NB-classifier-' + classifier_type;
        if (is_regex) {
            css_class += ' NB-classifier-regex';
        }

        // For feed-type classifiers, no scope badge — favicon goes next to the title
        var $scope_badge;
        if (classifier_type === 'feed') {
            $scope_badge = null;
        } else {
            var $scope_toggles = $.make('span', { className: 'NB-classifier-scope-toggles' });
            var all_sites_caption = NEWSBLUR.team_training.all_sites_caption(this.is_trainer_team_site());
            _.each(NEWSBLUR.ClassifierConstants.SCOPE_ICON_DATA, function (icon) {
                var $toggle = $.make('span', {
                    className: 'NB-scope-toggle NB-scope-toggle-' + icon.key + (icon.key === scope ? ' NB-active' : ''),
                    'data-tooltip': icon.title
                });
                if (icon.key === 'global' && all_sites_caption) $toggle.attr('data-tooltip-caption', all_sites_caption);
                $toggle.html(icon.svg);
                $toggle.data('scope', icon.key);
                $scope_toggles.append($toggle);
            });

            $scope_badge = $.make('span', { className: 'NB-classifier-scope-badge' }, [
                $scope_toggles
            ]);
        }

        var $type_label = $.make('span', { className: 'NB-classifier-type-badge' }, [
            $.make('span', { className: 'NB-classifier-type-label' }, classifier_type_title)
        ]);

        var $filter_view_button = has_filter_view && $.make('button', {
            type: 'button',
            className: 'NB-classifier-filter-view-btn',
            'aria-label': gettext('View matching stories'),
            'data-tooltip': gettext('View matching stories')
        }, NEWSBLUR.ClassifierConstants.MATCHING_STORIES_ICON);

        // Hide Text pills are on or off: the "like" checkbox means the text is hidden
        // (apps/analyzer/views.py save_classifier), so there's no dislike or notification.
        var is_hidden_text = classifier_type === 'hidden_text';

        var $classifier = $.make('span', { className: 'NB-classifier-container' }, [
            $.make('span', { className: css_class }, [
                $.make('input', {
                    type: 'checkbox',
                    className: 'NB-classifier-input-like',
                    name: 'like_' + input_type,
                    value: classifier_value
                }),
                (!is_hidden_text && $.make('input', {
                    type: 'checkbox',
                    className: 'NB-classifier-input-dislike',
                    name: 'dislike_' + input_type,
                    value: classifier_value
                })),
                (classifier_type !== 'feed' && !is_hidden_text && $.make('input', {
                    type: 'checkbox',
                    className: 'NB-classifier-input-super-dislike',
                    name: 'super_dislike_' + input_type,
                    value: classifier_value
                })),
                $.make('div', { className: 'NB-classifier-icon-like' }),
                (!is_hidden_text && $.make('div', { className: 'NB-classifier-icon-dislike' }, [
                    $.make('div', { className: 'NB-classifier-icon-dislike-inner' })
                ])),
                (classifier_type !== 'feed' && !is_hidden_text && $.make('div', { className: 'NB-classifier-icon-super-dislike' })),
                $.make('label', [
                    $scope_badge,
                    (!is_hidden_text && this.make_notification_bell(classifier_type, classifier_value, scope, scope_folder_name, score, is_regex)),
                    $type_label,
                    (is_regex && $.make('span', { className: 'NB-classifier-regex-badge' }, 'REGEX')),
                    (classifier_type === 'feed' && $.favicon_el(classifier)),
                    $.make('span', classifier_title)
                ])
            ]),
            $filter_view_button,
            (classifier_count && $.make('span', { className: 'NB-classifier-count' }, [
                '&times;&nbsp;',
                classifier_count
            ]))
        ]);

        // Store scope data on the classifier element
        $('.NB-classifier', $classifier).data('scope', scope);
        $('.NB-classifier', $classifier).data('folder-name', scope_folder_name);

        // Store original state for change tracking (like, dislike, super_dislike, or neutral)
        var original_state = score > 0 ? 'like' : (score <= -2 ? 'super_dislike' : (score < 0 ? 'dislike' : 'neutral'));
        $('.NB-classifier', $classifier).data('original-state', original_state);
        $('.NB-classifier', $classifier).data('original-scope', scope || 'feed');
        $('.NB-classifier', $classifier).data('original-folder-name', scope_folder_name || '');

        if (score > 0) {
            $('.NB-classifier', $classifier).addClass('NB-classifier-like');
            $('.NB-classifier-input-like', $classifier).prop('checked', true);
        } else if (score <= -2) {
            $('.NB-classifier', $classifier).addClass('NB-classifier-super-dislike');
            $('.NB-classifier-input-super-dislike', $classifier).prop('checked', true);
        } else if (score < 0) {
            $('.NB-classifier', $classifier).addClass('NB-classifier-dislike');
            $('.NB-classifier-input-dislike', $classifier).prop('checked', true);
        }

        $('.NB-classifier', $classifier).bind('mouseenter', function (e) {
            $(e.currentTarget).addClass('NB-classifier-hover-like');
        }).bind('mouseleave', function (e) {
            $(e.currentTarget).removeClass('NB-classifier-hover-like');
        });

        $('.NB-classifier-icon-dislike', $classifier).bind('mouseenter', function (e) {
            $('.NB-classifier', $classifier).addClass('NB-classifier-hover-dislike');
        }).bind('mouseleave', function (e) {
            $('.NB-classifier', $classifier).removeClass('NB-classifier-hover-dislike');
        });

        $('.NB-classifier-icon-super-dislike', $classifier).bind('mouseenter', function (e) {
            $('.NB-classifier', $classifier).addClass('NB-classifier-hover-super-dislike');
        }).bind('mouseleave', function (e) {
            $('.NB-classifier', $classifier).removeClass('NB-classifier-hover-super-dislike');
        });

        var self = this;
        if ($filter_view_button) {
            // Finds this pill again when "Back to trainer" reopens the trainer
            $classifier.data('matching-view-key', classifier_type + ':' + classifier_value);

            $filter_view_button.on('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                var $row_classifier = $('.NB-classifier', $classifier);
                var row_scope = $row_classifier.data('scope') || 'feed';
                var row_folder = $row_classifier.data('folder-name') || '';
                var trainer_snapshot = self.make_matching_view_snapshot($classifier);
                if ($.modal && $.modal.close) {
                    $.modal.close();
                }
                _.defer(function () {
                    var filter_options = NEWSBLUR.reader.classifier_filter_context_for_matching_view(
                        filter_feed_id
                    );
                    filter_options.feed_id = filter_feed_id;
                    filter_options.classifier_scope = row_scope;
                    filter_options.classifier_folder_name = row_folder;
                    filter_options.origin = 'trainer';
                    filter_options.trainer_snapshot = trainer_snapshot;
                    NEWSBLUR.reader.open_classifier_filter(
                        classifier_type,
                        classifier_value,
                        filter_options
                    );
                });
            });

            NEWSBLUR.ClassifierConstants.bind_tooltip($filter_view_button);
        }

        // Click individual scope toggle icons to switch scope
        if (classifier_type !== 'feed') {
            $('.NB-scope-toggle', $classifier).on('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                self.select_scope($(this), $classifier);
            });

            NEWSBLUR.ClassifierConstants.bind_tooltip($('.NB-scope-toggle', $classifier));
        }

        return $classifier;
    },

    select_scope: function ($toggle, $classifier_container) {
        var $cl = $('.NB-classifier', $classifier_container);
        var new_scope = $toggle.data('scope');
        var current_scope = $cl.data('scope') || 'feed';
        var is_archive = NEWSBLUR.Globals.is_archive;

        // Already active — do nothing
        if (new_scope === current_scope) return;

        // Archive gating: non-Archive users can't use folder/global
        if (!is_archive && new_scope !== 'feed') {
            // reader_classifier.js signals a denied action with color while keeping the toggle fixed.
            $toggle.addClass('NB-scope-toggle-denied');
            setTimeout(function () { $toggle.removeClass('NB-scope-toggle-denied'); }, 800);

            // reader_classifier.js explains the unavailable scope above the blocked toggle.
            $('.NB-scope-tooltip').remove();
            var $tip = NEWSBLUR.ClassifierConstants.make_tooltip(gettext('Requires Premium Archive'), 'NB-scope-tooltip-denied');
            $('body').append($tip);
            var rect = $toggle[0].getBoundingClientRect();
            $tip.css({
                top: rect.top - $tip.outerHeight() - 6,
                left: rect.left + rect.width / 2 - $tip.outerWidth() / 2
            });
            setTimeout(function () { $tip.fadeOut(300, function () { $tip.remove(); }); }, 1500);

            // reader_classifier.js introduces the header notice and keeps it visible.
            var $section = $classifier_container.closest('.NB-fieldset');
            var $notice = $section.find('.NB-classifier-scope-notice');
            if ($notice.length && !$notice.hasClass('NB-visible')) {
                $notice.removeClass('NB-fading');
                $notice[0].offsetWidth;
                $notice.addClass('NB-visible');
            }
            return;
        }

        // For folder scope, find the folder this feed belongs to using the full
        // path (e.g., "Blogs - Tumblrs") matching the backend's flatten_folders() format.
        var folder_name = '';
        if (new_scope === 'folder') {
            if (this.feed) {
                var paths = this.feed.flat_folder_paths();
                if (paths.length) {
                    folder_name = paths[0];
                }
            }
        }

        // Update data on classifier and its bell
        $cl.data('scope', new_scope);
        $cl.data('folder-name', folder_name);
        var $bell = $cl.find('.NB-classifier-notification-bell');
        if ($bell.length) {
            $bell.data('scope', new_scope);
            $bell.data('folder-name', folder_name);
        }

        // Update toggle active states
        $toggle.closest('.NB-classifier-scope-toggles').find('.NB-scope-toggle').removeClass('NB-active');
        $toggle.addClass('NB-active');

        // Compare scope + like/dislike + notifications to original state to determine if changed
        var original_scope = $cl.data('original-scope') || 'feed';
        var current_state = $cl.hasClass('NB-classifier-like') ? 'like' :
            ($cl.hasClass('NB-classifier-dislike') ? 'dislike' : 'neutral');
        var original_state = $cl.data('original-state') || 'neutral';
        var $bell = $cl.find('.NB-classifier-notification-bell');
        var notif_changed = false;
        if ($bell.length) {
            var current_notif = ($bell.data('notification-types') || []).slice().sort().join(',');
            var original_notif = ($bell.data('original-notification-types') || []).slice().sort().join(',');
            notif_changed = current_notif !== original_notif;
        }

        if (new_scope !== original_scope || current_state !== original_state || notif_changed) {
            $cl.addClass('NB-classifier-changed');
        } else {
            $cl.removeClass('NB-classifier-changed');
        }
        this.update_save_button();
    },

    save_scope_change: function ($classifier) {
        var value = $classifier.find('.NB-classifier-input-like').val();
        var is_like = $classifier.hasClass('NB-classifier-like');
        var is_dislike = $classifier.hasClass('NB-classifier-dislike');
        var scope = $classifier.data('scope') || 'feed';
        var folder_name = $classifier.data('folder-name') || '';
        var input_name = $classifier.find('.NB-classifier-input-like').attr('name');

        if (!is_like && !is_dislike) return;

        var data = {
            'feed_id': this.feed_id,
            'scope': scope,
            'folder_name': folder_name
        };

        if (is_like) {
            data[input_name] = value;
        } else {
            data[input_name.replace('like_', 'dislike_')] = value;
        }

        NEWSBLUR.assets.save_classifier(data, function () {
            NEWSBLUR.reader.force_feeds_refresh();
        });
    },

    change_classifier: function ($classifier, classifier_opinion) {
        var $like = $('.NB-classifier-input-like', $classifier);
        var $dislike = $('.NB-classifier-input-dislike', $classifier);
        var $super_dislike = $('.NB-classifier-input-super-dislike', $classifier);

        var $close = $('.NB-modal-submit-grey', this.$modal);

        if (classifier_opinion == 'like') {
            if ($classifier.is('.NB-classifier-like')) {
                $classifier.removeClass('NB-classifier-like');
                $like.prop('checked', false);
                $dislike.prop('checked', false);
                $super_dislike.prop('checked', false);
            } else {
                $classifier.removeClass('NB-classifier-dislike NB-classifier-super-dislike');
                $classifier.addClass('NB-classifier-like');
                $like.prop('checked', true);
                $dislike.prop('checked', false);
                $super_dislike.prop('checked', false);
            }
        } else if (classifier_opinion == 'dislike') {
            if ($classifier.is('.NB-classifier-dislike')) {
                $classifier.removeClass('NB-classifier-dislike');
                $like.prop('checked', false);
                $dislike.prop('checked', false);
                $super_dislike.prop('checked', false);
            } else {
                $classifier.removeClass('NB-classifier-like NB-classifier-super-dislike');
                $classifier.addClass('NB-classifier-dislike');
                $like.prop('checked', false);
                $dislike.prop('checked', true);
                $super_dislike.prop('checked', false);
            }
        } else if (classifier_opinion == 'super_dislike') {
            if ($classifier.is('.NB-classifier-super-dislike')) {
                $classifier.removeClass('NB-classifier-super-dislike');
                $like.prop('checked', false);
                $dislike.prop('checked', false);
                $super_dislike.prop('checked', false);
            } else {
                $classifier.removeClass('NB-classifier-like NB-classifier-dislike');
                $classifier.addClass('NB-classifier-super-dislike');
                $like.prop('checked', false);
                $dislike.prop('checked', false);
                $super_dislike.prop('checked', true);
            }
        }

        // Determine current state after toggle
        var current_state = 'neutral';
        if ($classifier.is('.NB-classifier-like')) {
            current_state = 'like';
        } else if ($classifier.is('.NB-classifier-super-dislike')) {
            current_state = 'super_dislike';
        } else if ($classifier.is('.NB-classifier-dislike')) {
            current_state = 'dislike';
        }

        // Compare to original state (sentiment + scope + notifications) - only mark as changed if different
        var original_state = $classifier.data('original-state') || 'neutral';
        var current_scope = $classifier.data('scope') || 'feed';
        var original_scope = $classifier.data('original-scope') || 'feed';
        var $bell = $classifier.find('.NB-classifier-notification-bell');
        var notif_changed = false;
        if ($bell.length) {
            var current_notif = ($bell.data('notification-types') || []).slice().sort().join(',');
            var original_notif = ($bell.data('original-notification-types') || []).slice().sort().join(',');
            notif_changed = current_notif !== original_notif;
        }
        if (current_state === original_state && current_scope === original_scope && !notif_changed) {
            $classifier.removeClass('NB-classifier-changed');
        } else {
            $classifier.addClass('NB-classifier-changed');
        }

        if (this.options['training']) {
            $close.text(gettext('Save & Close'));
        } else {
            this.update_save_button();
        }
    },

    count_selected_classifiers: function () {
        // Only count classifiers that have been CHANGED during this session
        // For training modal: count all like/dislike classifiers (original behavior)
        if (this.options['training']) {
            return this.$modal.find('.NB-classifier.NB-classifier-like, .NB-classifier.NB-classifier-dislike, .NB-classifier.NB-classifier-super-dislike').length;
        }
        // For story/feed modals: count changed classifiers only in the ACTIVE tab
        var $active_tab = this.$modal.find('.NB-tab.NB-active');
        return $active_tab.find('.NB-classifier.NB-classifier-changed').length;
    },

    get_save_button_text: function (count) {
        if (count === 0) {
            return gettext('Check what you like above...');
        }
        return interpolate(ngettext('Save %(count)s classifier', 'Save %(count)s classifiers', count), {count: count}, true);
    },

    update_save_button: function () {
        var $save = $('.NB-modal-submit-save', this.$modal);
        var count = this.count_selected_classifiers();

        if (count === 0) {
            $save.addClass('NB-disabled').text(this.get_save_button_text(0));
        } else {
            $save.removeClass('NB-disabled').text(this.get_save_button_text(count));
        }
    },

    end: function () {
        this.model.preference('has_trained_intelligence', true);
        NEWSBLUR.reader.check_hide_getting_started();
        $.modal.close();
    },

    // ==========
    // = Events =
    // ==========

    handle_text_highlight: function () {
        var self = this;

        // Handle story text input - auto-update classifier as user types
        var $text_section = $('.NB-classifier-text-section', this.$modal);
        var $text_input = $('.NB-classifier-text-input', this.$modal);
        var $text_placeholder = $('.NB-classifier-text-placeholder', this.$modal);
        var $text_classifier = $text_placeholder.parents('.NB-classifier').eq(0);
        var $text_checkboxes = $('.NB-classifier-input-like, .NB-classifier-input-dislike, .NB-classifier-input-super-dislike', $text_classifier);
        var $text_validation = $('.NB-classifier-text-validation', this.$modal);

        var update_text_classifier = function () {
            var text = $.trim($text_input.val());
            var is_regex_mode = $text_section.hasClass('NB-classifier-section-regex-active');
            $text_validation.empty();

            if (text.length) {
                // Check if this text already exists as a classifier
                var existing_texts = self.user_classifiers.texts || {};
                var text_lower = text.toLowerCase();
                var text_already_exists = _.any(_.keys(existing_texts), function (k) {
                    return k.toLowerCase() === text_lower;
                });

                if (text_already_exists) {
                    // Hide the placeholder classifier — the existing one is already shown
                    $text_classifier.hide();
                } else {
                    $text_classifier.show();
                    $text_placeholder.text(text);
                    $text_placeholder.css('font-style', 'normal');
                    $text_checkboxes.val(text);
                    // Auto thumbs-up if not already rated
                    if (!$text_classifier.is('.NB-classifier-like,.NB-classifier-dislike')) {
                        self.change_classifier($text_classifier, 'like');
                    }
                }

                // Validate based on mode
                if (self.story) {
                    var story_content = $('<div>').html(self.story.get('story_content') || '').text();
                    var original_text = self.story.get('original_text') ? $('<div>').html(self.story.get('original_text')).text() : '';
                    var is_full_match = self.check_full_content_match(text, story_content, is_regex_mode);

                    if (is_regex_mode) {
                        // Regex validation
                        var validation_result = self.validate_regex(text);
                        if (validation_result.valid) {
                            $text_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-valid' }, gettext('✓ Valid')));
                            if (validation_result.regex.test(story_content) ||
                                (original_text && validation_result.regex.test(original_text))) {
                                $text_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-match' }, gettext('✓ Matches story')));
                            } else {
                                $text_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-no-match' }, gettext('No match in story')));
                            }
                        } else {
                            $text_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-error' }, validation_result.error));
                        }
                    } else {
                        // Exact phrase validation against RSS body and full article text
                        var text_lower = text.toLowerCase();
                        if (story_content.toLowerCase().indexOf(text_lower) !== -1 ||
                            (original_text && original_text.toLowerCase().indexOf(text_lower) !== -1)) {
                            $text_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-match' }, gettext('✓ Found in story')));
                        } else {
                            $text_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-no-match' }, gettext('Not found in story')));
                        }
                    }

                    // Warn if matching entire content
                    if (is_full_match) {
                        $text_validation.append($.make('div', { className: 'NB-regex-full-match-warning' }, [
                            $.make('span', { className: 'NB-regex-warning-icon' }, '⚠'),
                            $.make('span', { className: 'NB-regex-warning-text' }, gettext('This matches the entire story text and will only match this exact story. Consider using a shorter phrase or pattern.'))
                        ]));
                    }
                }
            } else {
                $text_classifier.show();
                $text_placeholder.text(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.text);
                $text_placeholder.css('font-style', 'italic');
            }
        };

        $text_input.on('input keyup', update_text_classifier);

        // If pre-populated (from selected text), trigger update immediately
        if ($text_input.val()) {
            update_text_classifier();
        }

        // Store update function for mode switching
        this.update_text_classifier = update_text_classifier;

        // Handle story title input
        var $title_section = $('.NB-classifier-title-section', this.$modal);
        var $title_input = $('.NB-classifier-title-input', this.$modal);
        var $title_placeholder = $('.NB-classifier-title-placeholder', this.$modal);
        var $title_classifier = $title_placeholder.parents('.NB-classifier').eq(0);
        var $title_checkboxes = $('.NB-classifier-input-like, .NB-classifier-input-dislike, .NB-classifier-input-super-dislike', $title_classifier);
        var $title_validation = $('.NB-classifier-title-validation', this.$modal);

        var last_title_selection = '';
        var update_title = function (e) {
            var text = $.trim($title_input.getSelection().text);
            var is_regex_mode = $title_section.hasClass('NB-classifier-section-regex-active');

            // Only update when selection has actually changed (not on every mousemove/hover)
            // For regex mode, also trigger on input events
            if (is_regex_mode) {
                text = $.trim($title_input.val());
                // Clear the selection tracking for regex mode
                last_title_selection = '';
            }

            if (text.length && (is_regex_mode || (text != last_title_selection && $title_placeholder.text() != text))) {
                if (!is_regex_mode) {
                    last_title_selection = text;
                }
                $title_placeholder.text(text);
                $title_placeholder.css('font-style', 'normal');
                $title_checkboxes.val(text);
                if (!$title_classifier.is('.NB-classifier-like,.NB-classifier-dislike')) {
                    self.change_classifier($title_classifier, 'like');
                }

                // Validate based on mode
                $title_validation.empty();
                var story_title = self.story ? self.story.get('story_title') || '' : '';
                var is_full_match = self.check_full_content_match(text, story_title, is_regex_mode);

                if (is_regex_mode) {
                    // Regex validation
                    var validation_result = self.validate_regex(text);
                    if (validation_result.valid) {
                        $title_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-valid' }, gettext('✓ Valid')));
                        if (validation_result.regex.test(story_title)) {
                            $title_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-match' }, gettext('✓ Matches title')));
                        } else {
                            $title_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-no-match' }, gettext('No match in title')));
                        }
                    } else {
                        $title_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-error' }, validation_result.error));
                    }
                } else {
                    // media/js/newsblur/reader/reader_classifier.js: Validate exact title phrases
                    // with the same word-start semantics used when the classifier is applied.
                    if (NEWSBLUR.title_classifier_utils.find_match_position(story_title, text) === -1) {
                        $title_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-no-match' }, gettext('Not found in title')));
                    }
                }

                // Warn if matching entire title
                if (is_full_match) {
                    $title_validation.append($.make('div', { className: 'NB-regex-full-match-warning' }, [
                        $.make('span', { className: 'NB-regex-warning-icon' }, '⚠'),
                        $.make('span', { className: 'NB-regex-warning-text' }, gettext('This matches the entire title and will only match this exact story. Select a portion of the title instead.'))
                    ]));
                }
            }
        };

        $title_input
            .on('select keyup mouseup input', update_title);
        $title_checkboxes.val($title_input.val());

        // Store update function for mode switching
        this.update_title_classifier = update_title;

        // Clicking the placeholder does nothing - user must select text first
        $title_placeholder.parents('.NB-classifier').bind('click', function (e) {
            // Prevent default classifier toggle behavior if placeholder text is showing
            if ($title_placeholder.text() === NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.title) {
                e.preventDefault();
                return false;
            }
        });

        // Handle URL input (for Premium+ users only)
        var $url_section = $('.NB-classifier-url-section', this.$modal);
        if ($url_section.length) {
            var $url_input = $('.NB-classifier-url-input', this.$modal);
            var $url_placeholder = $('.NB-classifier-url-placeholder', this.$modal);
            var $url_classifier = $url_placeholder.parents('.NB-classifier').eq(0);
            var $url_checkboxes = $('.NB-classifier-input-like, .NB-classifier-input-dislike, .NB-classifier-input-super-dislike', $url_classifier);
            var $url_validation = $('.NB-classifier-url-validation', this.$modal);

            var last_url_selection = '';
            var update_url = function (e) {
                var is_regex_mode = $url_section.hasClass('NB-classifier-section-regex-active');
                var text;

                if (is_regex_mode) {
                    // In regex mode, get text from input value (user can type or select)
                    text = $.trim($url_input.val());
                    // Clear selection tracking for regex mode
                    last_url_selection = '';
                } else {
                    // In exact mode, get text from selection
                    text = $.trim($url_input.getSelection().text);
                }

                // Only update when selection has actually changed (for exact mode) or on input event (for regex mode)
                if (text.length && (is_regex_mode || (text != last_url_selection && $url_placeholder.text() != text))) {
                    if (!is_regex_mode) {
                        last_url_selection = text;
                    }
                    $url_placeholder.text(text);
                    $url_placeholder.css('font-style', 'normal');
                    $url_checkboxes.val(text);
                    if (!$url_classifier.is('.NB-classifier-like,.NB-classifier-dislike')) {
                        self.change_classifier($url_classifier, 'like');
                    }

                    // Validate based on mode
                    $url_validation.empty();
                    var story_url = self.story ? (self.story.get('story_permalink') || '') : '';
                    var is_full_match = self.check_full_content_match(text, story_url, is_regex_mode);

                    if (is_regex_mode) {
                        // Regex validation
                        var validation_result = self.validate_regex(text);
                        if (validation_result.valid) {
                            $url_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-valid' }, gettext('✓ Valid')));
                            if (validation_result.regex.test(story_url)) {
                                $url_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-match' }, gettext('✓ Matches URL')));
                            } else {
                                $url_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-no-match' }, gettext('No match in URL')));
                            }
                        } else {
                            $url_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-error' }, validation_result.error));
                        }
                    } else {
                        // Exact phrase - only show badge when NOT found (since selected text is usually found)
                        if (story_url.toLowerCase().indexOf(text.toLowerCase()) === -1) {
                            $url_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-no-match' }, gettext('Not found in URL')));
                        }
                    }

                    // Show warning if matching the entire URL
                    if (is_full_match) {
                        $url_validation.append($.make('div', { className: 'NB-regex-full-match-warning' }, [
                            $.make('span', { className: 'NB-regex-warning-icon' }, '⚠'),
                            $.make('span', { className: 'NB-regex-warning-text' }, gettext('This matches the entire URL and will only match this exact story. Select a portion of the URL instead.'))
                        ]));
                    }
                }
            };

            $url_input.on('select keyup mouseup input', update_url);

            // Don't initialize checkbox value - user must select a portion
            // $url_checkboxes.val($url_input.val());

            // Store update function for mode switching
            this.update_url_classifier = update_url;

            // Clicking the placeholder does nothing - user must select URL text first
            $url_placeholder.parents('.NB-classifier').bind('click', function (e) {
                if ($url_placeholder.text() === NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.url) {
                    e.preventDefault();
                    return false;
                }
            });
        }

        // Handle author input
        var $author_section = $('.NB-classifier-author-section', this.$modal);
        if ($author_section.length) {
            var $author_input = $('.NB-classifier-author-input', this.$modal);
            var $author_placeholder = $('.NB-classifier-author-placeholder', this.$modal);
            var $author_classifier = $author_placeholder.parents('.NB-classifier').eq(0);
            var $author_checkboxes = $('.NB-classifier-input-like, .NB-classifier-input-dislike, .NB-classifier-input-super-dislike', $author_classifier);
            var $author_validation = $('.NB-classifier-author-validation', this.$modal);

            var last_author_selection = '';
            var update_author = function (e) {
                var is_regex_mode = $author_section.hasClass('NB-classifier-section-regex-active');
                var text;

                if (is_regex_mode) {
                    text = $.trim($author_input.val());
                    last_author_selection = '';
                } else {
                    text = $.trim($author_input.getSelection().text);
                }

                if (text.length && (is_regex_mode || (text != last_author_selection && $author_placeholder.text() != text))) {
                    if (!is_regex_mode) {
                        last_author_selection = text;
                    }
                    $author_placeholder.text(text);
                    $author_placeholder.css('font-style', 'normal');
                    $author_checkboxes.val(text);
                    if (!$author_classifier.is('.NB-classifier-like,.NB-classifier-dislike')) {
                        self.change_classifier($author_classifier, 'like');
                    }

                    $author_validation.empty();
                    var story_author = self.story ? (self.story.get('story_authors') || '') : '';

                    if (is_regex_mode) {
                        var validation_result = self.validate_regex(text);
                        if (validation_result.valid) {
                            $author_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-valid' }, gettext('✓ Valid')));
                            if (validation_result.regex.test(story_author)) {
                                $author_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-match' }, gettext('✓ Matches author')));
                            } else {
                                $author_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-no-match' }, gettext('No match in author')));
                            }
                        } else {
                            $author_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-error' }, validation_result.error));
                        }
                    } else {
                        if (story_author.toLowerCase().indexOf(text.toLowerCase()) === -1) {
                            $author_validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-no-match' }, gettext('Not found in author')));
                        }
                    }
                }
            };

            $author_input.on('select keyup mouseup input', update_author);

            // Store update function for mode switching
            this.update_author_classifier = update_author;

            $author_placeholder.parents('.NB-classifier').bind('click', function (e) {
                if ($author_placeholder.text() === NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.author) {
                    e.preventDefault();
                    return false;
                }
            });
        }

        this.handle_hidden_text_input();
    },

    // story_detail_view.js passes a draft. A river loads its trainer asynchronously,
    // so wait for the input and consume the selection only once.
    prefill_hidden_text: function () {
        if (!this.options.selected_hidden_text) return;
        var $input = this.$modal.find('.NB-classifier-hidden_text-input:enabled');
        if (!$input.length || !$input[0].isConnected) return;
        // apps/analyzer/models.py limits a pattern to 255 characters.
        var draft = this.options.selected_hidden_text.replace(/\s+/g, ' ');
        $input.val(Array.from(draft).slice(0, 255).join('')).trigger('input');
        delete this.options.selected_hidden_text;
        delete this.open_options.selected_hidden_text;
        _.defer(function () {
            if (!$input[0].isConnected) return;
            $input[0].scrollIntoView({ block: 'center' });
            $input.focus();
        });
    },

    // reader_classifier.js: Typing in Hide Text fills the live pill, turns it on, and
    // previews the text it would remove from this story.
    handle_hidden_text_input: function () {
        var self = this;
        var $section = $('.NB-classifier-hidden-text-section', this.$tab_content || this.$modal);
        if (!$section.length) return;
        // Train this site builds the section without a story: no preview, and its modal
        // is rebuilt per site, so the Text/Regex toggle is bound here.
        var trainer_story = $section.closest('.NB-tab-story').length ? this.story : null;
        if (!trainer_story) {
            $section.find('.NB-match-type-option').on('click', function () {
                self.select_match_type($(this));
            });
        }
        var $input = $('.NB-classifier-hidden_text-input', $section);
        var $placeholder = $('.NB-classifier-hidden_text-placeholder', $section);
        var $classifier = $placeholder.parents('.NB-classifier').eq(0);
        var $validation = $('.NB-classifier-hidden-text-validation', $section);
        var $preview = $('.NB-classifier-hidden-text-preview', $section);
        var lines = this.hidden_text_lines(trainer_story);

        var update_hidden_text_classifier = function () {
            var pattern = $.trim($input.val());
            var is_regex = $section.hasClass('NB-classifier-section-regex-active');
            $validation.empty();
            $preview.empty();

            if (!pattern) {
                $placeholder.text(NEWSBLUR.ClassifierConstants.PLACEHOLDER_LABELS.hidden_text);
                $placeholder.css('font-style', 'italic');
                $classifier.show();
                if ($classifier.is('.NB-classifier-like')) {
                    self.change_classifier($classifier, 'like');
                }
                return;
            }

            var saved = is_regex ? self.user_classifiers.hidden_text_regex : self.user_classifiers.hidden_texts;
            if (saved && _.has(saved, pattern)) {
                // The saved pill for this pattern is already in the section.
                $classifier.hide();
            } else {
                $classifier.show();
                $placeholder.text(pattern);
                $placeholder.css('font-style', 'normal');
                $('.NB-classifier-input-like', $classifier).val(pattern);
                if (!$classifier.is('.NB-classifier-like')) {
                    self.change_classifier($classifier, 'like');
                }
            }

            if (!self.compile_hidden_text_pattern(pattern, is_regex)) {
                var error = is_regex ? self.validate_regex(pattern).error : gettext('Add some text besides *');
                $validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-error' }, error));
                return;
            }
            // The server only applies regex patterns for Premium Pro (apps/analyzer/hidden_text.py),
            // so say so with or without a preview, after the result badge.
            var $pro_note = is_regex && !NEWSBLUR.Globals.is_pro &&
                $.make('div', { className: 'NB-classifier-hidden-text-pro-note' }, gettext('Regex patterns only apply with Premium Pro'));
            if (!trainer_story) {
                $validation.append($pro_note);
                return;
            }

            var matches = self.hidden_text_matches(pattern, is_regex, lines);
            if (!matches.length) {
                $validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-no-match' }, gettext('Not found in story')));
                $validation.append($pro_note);
                return;
            }
            $validation.append($.make('span', { className: 'NB-regex-badge NB-regex-badge-match' },
                interpolate(ngettext('✓ Hides %(count)s passage in this story', '✓ Hides %(count)s passages in this story', matches.length), {count: matches.length}, true)));
            $validation.append($pro_note);
            _.each(_.first(matches, 3), function (match) {
                // The match is story text, so it's set as text: $.make would parse it as HTML.
                $preview.append($.make('del', { className: 'NB-hidden-text' }).text(match));
            });
        };

        this.update_hidden_text_classifier = update_hidden_text_classifier;
        $input.on('input keyup', update_hidden_text_classifier);

        // Saved patterns already removed their text from this story, so fetch the copy with
        // that text marked and rebuild the section against it, keeping what's been typed.
        if (trainer_story && trainer_story.get('has_hidden_text') && !trainer_story.get('story_content_with_hidden_text')) {
            var story = trainer_story;
            NEWSBLUR.assets.fetch_story_changes(story.get('story_hash'), false, function (data) {
                if (!data || !data.story || self.story !== story) return;
                story.set('story_content_with_hidden_text', data.story.story_content, { silent: true });
                var typed = $input.val();
                var focused = $input.is(':focus');
                var was_regex = $section.hasClass('NB-classifier-section-regex-active');
                var $rebuilt = self.make_hidden_text_section(story);
                $section.replaceWith($rebuilt);
                self.handle_hidden_text_input();
                if (was_regex) $rebuilt.find('.NB-match-type-regex').trigger('click');
                if (typed) $rebuilt.find('.NB-classifier-hidden_text-input').val(typed).trigger('input');
                if (focused) $rebuilt.find('.NB-classifier-hidden_text-input').focus();
            }, function () {
                console.log(['Failed to fetch hidden text for the trainer']);
            }, true);
        }

        $classifier.bind('click', function (e) {
            if (!$.trim($input.val())) {
                e.preventDefault();
                return false;
            }
        });
    },

    // ================================
    // = Segmented Control & Regex   =
    // ================================

    handle_match_type_control: function () {
        var self = this;

        // Handle segmented control clicks
        this.$modal.on('click', '.NB-match-type-option', function (e) {
            self.select_match_type($(this));
        });
    },

    // reader_classifier.js: Switches a section between exact (or wildcard) and regex
    // matching. Bound for the whole modal by handle_match_type_control, and directly by
    // handle_hidden_text_input in Train this site, whose modal is rebuilt per site.
    select_match_type: function ($option) {
        var self = this;
        var $section = $option.closest('.NB-classifier-content-section');
        var section_type = $section.data('section');  // 'text' or 'title'
        var match_type = $option.data('type');
        // Only target the placeholder classifier, not existing user classifiers
        var $placeholder = $section.find('.NB-classifier-' + section_type + '-placeholder');
        var $classifier = $placeholder.closest('.NB-classifier');
        var $label = $classifier.find('label');
        var $input = $section.find('.NB-classifier-' + section_type + '-input');

        // Update active state
        $section.find('.NB-match-type-option').removeClass('NB-active');
        $option.addClass('NB-active');

        // Toggle section class for showing/hiding inputs (CSS controls visibility)
        if (match_type === 'regex') {
            $section.addClass('NB-classifier-section-regex-active');
            $section.find('.NB-classifier-pro-notice').addClass('NB-visible');

            // Update input styling for regex mode
            $input.addClass('NB-classifier-input-regex-mode');
            if (section_type === 'text') {
                $input.attr('placeholder', interpolate(gettext('e.g., %(first)s or %(second)s'), {first: '\\bcat\\b', second: 'dog|bird'}, true));
            } else if (section_type === 'title') {
                $input.attr('placeholder', interpolate(gettext('e.g., %(first)s or %(second)s'), {first: '\\bbreaking\\b', second: 'urgent|alert'}, true));
            } else if (section_type === 'url') {
                $input.attr('placeholder', interpolate(gettext('e.g., %(first)s or %(second)s'), {first: '/news/\\d+', second: '/category/'}, true));
            } else if (section_type === 'author') {
                $input.attr('placeholder', interpolate(gettext('e.g., %(first)s or %(second)s'), {first: '^Sam', second: 'smith|jones'}, true));
            } else if (section_type === 'hidden_text') {
                $input.attr('placeholder', interpolate(gettext('e.g., %(example)s'), {example: '^Sponsored by .*'}, true));
            }

            // Change classifier to regex type for saving
            $classifier.addClass('NB-classifier-regex');
            var $like = $classifier.find('.NB-classifier-input-like');
            var $dislike = $classifier.find('.NB-classifier-input-dislike');
            $like.attr('name', 'like_' + section_type + '_regex');
            $dislike.attr('name', 'dislike_' + section_type + '_regex');

            // Add small "REGEX" badge after the label text (keep "Text:" or "Title:")
            var $existing_badge = $label.find('.NB-classifier-regex-badge');
            if (!$existing_badge.length) {
                $label.find('b').after($.make('span', { className: 'NB-classifier-regex-badge' }, 'REGEX'));
            }
        } else {
            $section.removeClass('NB-classifier-section-regex-active');
            $section.find('.NB-classifier-regex-popover').removeClass('NB-visible');
            $section.find('.NB-classifier-pro-notice').removeClass('NB-visible');

            // Update input styling for exact mode
            $input.removeClass('NB-classifier-input-regex-mode');
            if (section_type === 'text') {
                $input.attr('placeholder', gettext('Enter text to match...'));
            } else if (section_type === 'url') {
                $input.attr('placeholder', gettext('Enter URL pattern to match...'));
            } else if (section_type === 'author') {
                $input.attr('placeholder', gettext('Enter author pattern...'));
            } else if (section_type === 'hidden_text') {
                $input.attr('placeholder', NEWSBLUR.ClassifierConstants.HIDDEN_TEXT_PLACEHOLDER);
            } else {
                $input.attr('placeholder', '');
            }

            // Change classifier back to original type
            $classifier.removeClass('NB-classifier-regex');
            var $like = $classifier.find('.NB-classifier-input-like');
            var $dislike = $classifier.find('.NB-classifier-input-dislike');
            $like.attr('name', 'like_' + section_type);
            $dislike.attr('name', 'dislike_' + section_type);

            // Remove regex badge
            $label.find('.NB-classifier-regex-badge').remove();
        }

        // Re-trigger validation with new mode
        if (section_type === 'text' && self.update_text_classifier) {
            self.update_text_classifier();
        } else if (section_type === 'title' && self.update_title_classifier) {
            self.update_title_classifier();
        } else if (section_type === 'url' && self.update_url_classifier) {
            self.update_url_classifier();
        } else if (section_type === 'author' && self.update_author_classifier) {
            self.update_author_classifier();
        } else if (section_type === 'hidden_text' && self.update_hidden_text_classifier) {
            self.update_hidden_text_classifier();
        }
    },

    handle_regex_input: function () {
        var self = this;
        var $modal = this.$modal;

        // Handle match type segmented control
        this.handle_match_type_control();

        // Handle regex info icon hover - show popover on mouseenter, hide on mouseleave
        // Use portal approach: move popover to body for proper overflow
        $modal.on('mouseenter', '.NB-regex-info-icon', function (e) {
            var $icon = $(this);
            var $section = $icon.closest('.NB-classifier-content-section');

            // Get popover - either from stored reference or find in section
            var $popover = $icon.data('popover') || $section.find('.NB-classifier-regex-popover');

            if (!$popover || !$popover.length) return;

            // Close any other open popovers
            $('.NB-classifier-regex-popover.NB-visible').removeClass('NB-visible');

            // Get icon position for popover placement
            var iconRect = $icon[0].getBoundingClientRect();

            // Move popover to body and position it
            $popover.appendTo('body');
            // reader_classifier.js: inline_end_alignment_css opens the popover toward the screen's middle in LTR and RTL.
            $popover.css(_.extend({
                position: 'fixed',
                top: iconRect.bottom + 8,
                bottom: 'auto'
            }, NEWSBLUR.utils.inline_end_alignment_css(iconRect)));

            // Show this popover
            $popover.addClass('NB-visible');

            // Store reference for subsequent hovers
            $icon.data('popover', $popover);
            $icon.data('section', $section);
        });

        // Hide popover when mouse leaves both icon and popover
        $modal.on('mouseleave', '.NB-regex-info-icon', function (e) {
            var $icon = $(this);
            var $popover = $icon.data('popover');

            if (!$popover) return;

            // Small delay to allow mouse to move to popover
            setTimeout(function () {
                if ($popover && !$popover.is(':hover') && !$icon.is(':hover')) {
                    $popover.removeClass('NB-visible');
                }
            }, 100);
        });

        $(document).on('mouseleave', '.NB-classifier-regex-popover', function (e) {
            var $popover = $(this);

            // Small delay to check if mouse moved back to icon
            setTimeout(function () {
                if ($popover && !$popover.is(':hover')) {
                    $popover.removeClass('NB-visible');
                }
            }, 100);
        });
    },

    // reader_classifier.js: Show the scoring popover while hovering the explainer's ⓘ.
    // Called by runner_feed and runner_story, which both build the explainer in
    // make_modal_title. The handlers are namespaced and unbound first, so calling
    // this again never stacks a second set on the modal or the document.
    handle_scoring_info_hover: function () {
        var $modal = this.$modal;

        $modal.off('.scoring_info');
        $modal.on('mouseenter.scoring_info', '.NB-explainer-scoring-info', function (e) {
            var $icon = $(this);
            var $popover = $icon.data('popover') || $icon.closest('.NB-classifier-explainer').find('.NB-scoring-popover');

            if (!$popover || !$popover.length) return;

            $('.NB-scoring-popover.NB-visible').removeClass('NB-visible');

            var iconRect = $icon[0].getBoundingClientRect();

            $popover.appendTo('body');
            // reader_classifier.js: inline_end_alignment_css opens the popover toward the screen's middle in LTR and RTL.
            $popover.css(_.extend({
                position: 'fixed',
                top: iconRect.bottom + 8,
                bottom: 'auto'
            }, NEWSBLUR.utils.inline_end_alignment_css(iconRect)));

            $popover.addClass('NB-visible');
            $icon.data('popover', $popover);
        });

        $modal.on('mouseleave.scoring_info', '.NB-explainer-scoring-info', function (e) {
            var $icon = $(this);
            var $popover = $icon.data('popover');

            if (!$popover) return;

            setTimeout(function () {
                if ($popover && !$popover.is(':hover') && !$icon.is(':hover')) {
                    $popover.removeClass('NB-visible');
                }
            }, 100);
        });

        $(document).off('mouseleave.scoring_info');
        $(document).on('mouseleave.scoring_info', '.NB-scoring-popover', function (e) {
            var $popover = $(this);

            setTimeout(function () {
                if ($popover && !$popover.is(':hover')) {
                    $popover.removeClass('NB-visible');
                }
            }, 100);
        });
    },

    validate_regex: function (pattern) {
        if (!pattern || pattern.trim() === '') {
            return { valid: false, error: gettext('Enter a pattern') };
        }

        try {
            // Default case-insensitive
            var regex = new RegExp(pattern, 'i');
            return { valid: true, regex: regex };
        } catch (e) {
            return { valid: false, error: interpolate(gettext('Invalid regex: %(error)s'), {error: e.message}, true) };
        }
    },

    check_full_content_match: function (pattern, content, is_regex_mode) {
        if (!pattern || !content) return false;

        var pattern_lower = pattern.toLowerCase().trim();
        var content_lower = content.toLowerCase().trim();

        // For exact phrase mode: check if pattern equals the entire content
        if (!is_regex_mode) {
            return pattern_lower === content_lower;
        }

        // For regex mode: check if the regex matches the entire content
        // by testing if the match is essentially the full content
        try {
            var regex = new RegExp(pattern, 'i');
            var match = content.match(regex);
            if (match && match[0]) {
                // If match is 90%+ of content length, consider it a full match
                return match[0].length >= content.length * 0.9;
            }
        } catch (e) {
            return false;
        }
        return false;
    },

    get_regex_matches: function (regex, content) {
        var matches = [];
        // Strip HTML for preview
        var text_content = $('<div>').html(content).text();
        var global_regex = new RegExp(regex.source, 'gi');
        var match;

        while ((match = global_regex.exec(text_content)) !== null) {
            matches.push({
                text: match[0],
                index: match.index,
                length: match[0].length
            });
            if (matches.length >= 10) break;  // Limit to 10 matches
        }
        return matches;
    },

    render_regex_preview: function ($preview, content, matches, label) {
        if (!matches.length) {
            $preview.html(interpolate(gettext("<span class=\"NB-preview-label\">%(value_1)s:</span> <span class=\"NB-no-matches\">No matches</span>"), {value_1: label}, true));
            return;
        }

        // Strip HTML and limit to first 300 chars for content, full for title
        var max_chars = label === 'Title' ? 200 : 300;
        var text_content = $('<div>').html(content).text().substring(0, max_chars);
        var highlighted = '<span class="NB-preview-label">' + label + ':</span> ';
        var last_index = 0;

        _.each(matches, function (match) {
            if (match.index < max_chars) {
                highlighted += _.escape(text_content.substring(last_index, match.index));
                highlighted += '<mark class="NB-regex-match">' + _.escape(match.text) + '</mark>';
                last_index = match.index + match.length;
            }
        });
        highlighted += _.escape(text_content.substring(last_index));

        $preview.html(highlighted + (content.length > max_chars ? '...' : ''));
    },

    handle_cancel: function () {
        var $cancel = $('.NB-modal-cancel', this.$modal);

        $cancel.click(function (e) {
            e.preventDefault();
            $.modal.close();
        });
    },

    handle_clicks: function (elem, e) {
        var self = this;

        $.targetIs(e, { tagSelector: '.NB-classifier-premium-link' }, function ($t, $p) {
            e.preventDefault();
            // reader_classifier.js: Highlight the tier feature line matching the
            // notice this link sits in (regex, scope, notifications, full-text, or AI filters).
            var highlight_feature = null;
            if ($t.closest('.NB-classifier-pro-notice').length) {
                highlight_feature = 'regex';
            } else if ($t.closest('.NB-classifier-scope-notice').length) {
                highlight_feature = 'training-scope';
            } else if ($t.closest('.NB-classifier-notif-notice').length) {
                highlight_feature = 'notifications';
            } else if ($t.closest('.NB-classifier-archive-notice').length) {
                highlight_feature = 'text-training';
            } else if ($t.closest('.NB-ai-filter-upgrade-banner').length) {
                highlight_feature = 'classifiers';
            }
            self.close(function () {
                NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: highlight_feature });
            });
        });

        $.targetIs(e, { tagSelector: '.NB-ai-filter-mode' }, function ($t, $p) {
            e.preventDefault();
            self.switch_ai_filter_mode($t.attr('data-mode'));
        });

        $.targetIs(e, { tagSelector: '.NB-ai-credits-open-settings' }, function ($t, $p) {
            e.preventDefault();
            self.close(function () {
                NEWSBLUR.reader.open_account_modal({ tab: 'aicredits' });
            });
        });

        $.targetIs(e, { tagSelector: '.NB-ai-credits-upgrade-link' }, function ($t, $p) {
            e.preventDefault();
            self.close(function () {
                NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'archive-credits' });
            });
        });

        // Tab switching
        $.targetIs(e, { tagSelector: '.NB-modal-tab-sitebyside' }, function ($t, $p) {
            e.preventDefault();
            self.switch_trainer_tab('sitebyside');
        });

        $.targetIs(e, { tagSelector: '.NB-modal-tab-manage' }, function ($t, $p) {
            e.preventDefault();
            self.switch_trainer_tab('manage');
        });

        // Feed/Story trainer tabs
        $.targetIs(e, { tagSelector: '.NB-modal-tab-feed' }, function ($t, $p) {
            e.preventDefault();
            self.switch_trainer_tab('feed');
        });

        $.targetIs(e, { tagSelector: '.NB-modal-tab-story' }, function ($t, $p) {
            e.preventDefault();
            self.switch_trainer_tab('story');
        });

        // Manage tab - switch to site by site from empty state
        $.targetIs(e, { tagSelector: '.NB-manage-switch-to-sitebyside' }, function ($t, $p) {
            e.preventDefault();
            self.switch_trainer_tab('sitebyside');
        });

        // Manage tab - retry after error
        $.targetIs(e, { tagSelector: '.NB-manage-retry' }, function ($t, $p) {
            e.preventDefault();
            // Reset data so it will reload
            self.all_classifiers_data = null;
            // Show loading state again
            $('.NB-tab-manage', self.$modal).html([
                $.make('div', { className: 'NB-manage-loading' }, [
                    $.make('div', { className: 'NB-modal-loading NB-active' }),
                    $.make('div', { className: 'NB-manage-loading-text' }, gettext('Loading classifiers...'))
                ])
            ]);
            self.switch_trainer_tab('manage');
        });

        // Manage tab - save button
        $.targetIs(e, { tagSelector: '.NB-manage-save:not(.NB-disabled)' }, function () {
            e.preventDefault();
            self.save_manage_classifiers();
        });

        // Manage tab - sentiment filter (single select, toggle back to all)
        $.targetIs(e, { tagSelector: '.NB-manage-sentiment-control li' }, function ($t) {
            e.preventDefault();
            var sentiment = $t.data('sentiment');
            // Toggle back to 'all' if clicking already-selected item (except 'all' itself)
            if (sentiment !== 'all' && self.manage_filter_sentiment === sentiment) {
                sentiment = 'all';
            }
            self.manage_filter_sentiment = sentiment;
            $('.NB-manage-sentiment-control li', self.$modal).removeClass('NB-active');
            $('.NB-manage-sentiment-control li[data-sentiment="' + sentiment + '"]', self.$modal).addClass('NB-active');
            self.apply_manage_filters();
        });

        // Manage tab - type filter (single select, toggle back to all)
        $.targetIs(e, { tagSelector: '.NB-manage-types-control li' }, function ($t) {
            e.preventDefault();
            var type = $t.data('type');
            // Toggle back to 'all' if clicking already-selected item (except 'all' itself)
            if (type !== 'all' && self.manage_filter_types === type) {
                type = 'all';
            }
            self.manage_filter_types = type;
            $('.NB-manage-types-control li', self.$modal).removeClass('NB-active');
            $('.NB-manage-types-control li[data-type="' + type + '"]', self.$modal).addClass('NB-active');
            self.apply_manage_filters();
        });

        // Manage tab - scope filter (single select, toggle back to all)
        $.targetIs(e, { tagSelector: '.NB-manage-scope-control li' }, function ($t) {
            e.preventDefault();
            var scope = $t.data('scope');
            // Archive gating: non-Archive users cannot filter by folder/global
            if (scope !== 'all' && scope !== 'feed' && !NEWSBLUR.Globals.is_archive) {
                // Show the archive banner
                var $banner = $('.NB-manage-scope-pro-banner', self.$modal);
                $banner.addClass('NB-visible');
                return;
            }
            // Toggle back to 'all' if clicking already-selected item (except 'all' itself)
            if (scope !== 'all' && self.manage_filter_scope === scope) {
                scope = 'all';
            }
            self.manage_filter_scope = scope;
            $('.NB-manage-scope-control li', self.$modal).removeClass('NB-active');
            $('.NB-manage-scope-control li[data-scope="' + scope + '"]', self.$modal).addClass('NB-active');
            // Hide pro banner if visible
            $('.NB-manage-scope-pro-banner', self.$modal).removeClass('NB-visible');
            self.apply_manage_filters();
        });

        // Manage tab - scope pro banner upgrade link
        $.targetIs(e, { tagSelector: '.NB-manage-scope-pro-banner a' }, function ($t) {
            e.preventDefault();
            $.modal.close(function () {
                NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'training-scope' });
            });
        });

        // Manage tab classifier clicks (handle before regular classifiers)
        var manage_stop = false;
        $.targetIs(e, { tagSelector: '.NB-manage-classifier-item .NB-classifier-icon-super-dislike' }, function ($t, $p) {
            e.preventDefault();
            manage_stop = true;
            var $item = $t.closest('.NB-manage-classifier-item');
            self.change_manage_classifier($item, 'super_dislike');
        });
        if (manage_stop) return;
        $.targetIs(e, { tagSelector: '.NB-manage-classifier-item .NB-classifier-icon-dislike' }, function ($t, $p) {
            e.preventDefault();
            manage_stop = true;
            var $item = $t.closest('.NB-manage-classifier-item');
            self.change_manage_classifier($item, 'dislike');
        });
        if (manage_stop) return;
        $.targetIs(e, { tagSelector: '.NB-manage-classifier-item .NB-classifier' }, function ($t, $p) {
            e.preventDefault();
            manage_stop = true;
            var $item = $t.closest('.NB-manage-classifier-item');
            self.change_manage_classifier($item, 'like');
        });
        if (manage_stop) return;

        if (this.options['training']) {
            $.targetIs(e, { tagSelector: '.NB-modal-submit-begin' }, function ($t, $p) {
                e.preventDefault();
                self.load_next_feed_in_trainer();
            });
            $.targetIs(e, { tagSelector: '.NB-modal-submit-save.NB-modal-submit-next' }, function ($t, $p) {
                e.preventDefault();
                self.save(true);
                self.load_next_feed_in_trainer();
            });

            $.targetIs(e, { tagSelector: '.NB-modal-submit-back' }, function ($t, $p) {
                e.preventDefault();
                self.load_previous_feed_in_trainer();
            });

            $.targetIs(e, { tagSelector: '.NB-modal-submit-reset' }, function ($t, $p) {
                e.preventDefault();
                self.retrain_all_sites();
            });

            $.targetIs(e, { tagSelector: '.NB-modal-submit-grey' }, function ($t, $p) {
                e.preventDefault();
                self.save();
            });

            $.targetIs(e, { tagSelector: '.NB-modal-submit-end' }, function ($t, $p) {
                e.preventDefault();
                NEWSBLUR.reader.force_feed_refresh();
                self.end();
                // NEWSBLUR.reader.open_feed(self.feed_id, true);
                // TODO: Update counts in active feed.
            });
        } else {
            $.targetIs(e, { tagSelector: '.NB-modal-submit-save:not(.NB-modal-submit-next)' }, function ($t, $p) {
                e.preventDefault();
                self.save();
                return false;
            });
        }

        var stop = false;
        $.targetIs(e, { tagSelector: '.NB-classifier-icon-super-dislike' }, function ($t, $p) {
            e.preventDefault();
            stop = true;
            var $classifier = $t.closest('.NB-classifier');
            var value = $('.NB-classifier-input-like', $classifier).val();
            if (value) {
                self.change_classifier($classifier, 'super_dislike');
            }
        });
        if (stop) return;
        $.targetIs(e, { tagSelector: '.NB-classifier-icon-dislike' }, function ($t, $p) {
            e.preventDefault();
            stop = true;
            var $classifier = $t.closest('.NB-classifier');
            var value = $('.NB-classifier-input-like', $classifier).val();
            if (value) {
                self.change_classifier($classifier, 'dislike');
            }
        });
        if (stop) return;
        $.targetIs(e, { tagSelector: '.NB-classifier' }, function ($t, $p) {
            e.preventDefault();
            var value = $('.NB-classifier-input-like', $t).val();
            if (value) {
                self.change_classifier($t, 'like');
            }
        });
    },

    serialize_classifier: function () {
        var data = {};
        var $active_tab = this.$modal.find('.NB-tab.NB-active');

        // Only serialize classifiers from the currently active tab
        // For main tabs (sitebyside/story/feed): serialize all classifiers
        // For manage tab: serialize only changed classifiers
        var is_manage_tab = $active_tab.hasClass('NB-tab-manage');
        var selector = is_manage_tab ? '.NB-classifier.NB-classifier-changed' : '.NB-classifier';

        $active_tab.find(selector).each(function () {
            // Skip non-feed-scope classifiers — they are saved immediately
            // by save_scope_change() and should not be included in the
            // batch save, which would incorrectly re-save them as feed-level.
            var el_scope = $(this).data('scope');
            if (el_scope && el_scope !== 'feed') {
                return;
            }

            var value = $('.NB-classifier-input-like', this).val();
            if ($('.NB-classifier-input-super-dislike', this).is(':checked')) {
                var name = $('.NB-classifier-input-super-dislike', this).attr('name');
                if (!data[name]) data[name] = [];
                data[name].push(value);
            } else if ($('.NB-classifier-input-like, .NB-classifier-input-dislike', this).is(':checked')) {
                var name = $('input:checked', this).attr('name');
                if (!data[name]) data[name] = [];
                data[name].push(value);
            } else {
                var name = 'remove_' + $('.NB-classifier-input-like', this).attr('name');
                if (!data[name]) data[name] = [];
                data[name].push(value);
            }
        });

        data['feed_id'] = this.feed_id;
        if (this.story_id) {
            data['story_id'] = this.story_id;
        }
        return data;
    },

    save: function (keep_modal_open) {
        var self = this;
        var $save = $('.NB-modal-submit-save', this.$modal);
        var $active_tab = this.$modal.find('.NB-tab.NB-active');
        var data = this.serialize_classifier();
        var feed_id = this.feed_id;
        if (this.options.social_feed && this.story_id) {
            feed_id = this.original_feed_id;
        }

        if (this.options['training']) {
            // Invalidate the DOM cache so the modal is rebuilt fresh next time.
            // jQuery .clone() doesn't copy .data() attributes (scope, original-scope),
            // so cached modals would show stale scope state.
            delete this.cache[this.feed_id];
        }
        $save.text(gettext('Saving...'));
        $save.addClass('NB-disabled');

        this.update_opinions();
        NEWSBLUR.assets.recalculate_story_scores(feed_id);
        NEWSBLUR.assets.stories.trigger('render:intelligence');

        // Collect changed non-feed-scope classifiers to save separately.
        // Also handle scope changes: if a classifier moved from one scope to
        // another (e.g. global→folder), we must remove the old-scope classifier
        // before creating the new-scope one.
        var scoped_saves = [];
        $active_tab.find('.NB-classifier.NB-classifier-changed').each(function () {
            var $cl = $(this);
            var el_scope = $cl.data('scope') || 'feed';
            var original_scope = $cl.data('original-scope') || 'feed';
            var value = $cl.find('.NB-classifier-input-like').val();
            var input_name = $cl.find('.NB-classifier-input-like').attr('name');
            var is_like = $cl.hasClass('NB-classifier-like');
            var is_dislike = $cl.hasClass('NB-classifier-dislike');
            var is_super_dislike = $cl.hasClass('NB-classifier-super-dislike');

            // If scope changed, remove the old classifier at its previous scope
            if (original_scope !== el_scope) {
                var remove_data = {
                    'feed_id': self.feed_id,
                    'scope': original_scope,
                    'folder_name': $cl.data('original-folder-name') || ''
                };
                remove_data['remove_' + input_name] = value;
                scoped_saves.push(remove_data);
            }

            // If the new scope is non-feed, save the classifier at the new scope
            if (el_scope !== 'feed') {
                var scoped_data = {
                    'feed_id': self.feed_id,
                    'scope': el_scope,
                    'folder_name': $cl.data('folder-name') || ''
                };

                if (is_like) {
                    scoped_data[input_name] = value;
                } else if (is_super_dislike) {
                    scoped_data[input_name.replace('like_', 'super_dislike_')] = value;
                } else if (is_dislike) {
                    scoped_data[input_name.replace('like_', 'dislike_')] = value;
                } else {
                    scoped_data['remove_' + input_name] = value;
                }
                scoped_saves.push(scoped_data);
            }
        });

        // Collect changed notification settings from bells to save after classifiers
        var notif_saves = [];
        $active_tab.find('.NB-classifier-notification-bell').each(function () {
            var $bell = $(this);
            var current_types = ($bell.data('notification-types') || []).slice().sort().join(',');
            var original_types = ($bell.data('original-notification-types') || []).slice().sort().join(',');
            var scope_changed = ($bell.data('scope') || 'feed') !== ($bell.data('original-scope') || 'feed');
            var folder_changed = ($bell.data('folder-name') || '') !== ($bell.data('original-folder-name') || '');
            if (current_types !== original_types || scope_changed || folder_changed) {
                notif_saves.push({
                    classifier_type: $bell.data('classifier-type'),
                    classifier_value: $bell.data('classifier-value'),
                    is_regex: $bell.data('is-regex') || false,
                    scope: $bell.data('scope'),
                    feed_id: $bell.data('scope') === 'feed' ? self.feed_id : 0,
                    folder_name: $bell.data('folder-name') || '',
                    notification_types: $bell.data('notification-types') || []
                });
            }
        });

        // Hide Text changes what loaded stories show, so they're fetched again once
        // every save below has landed (NEWSBLUR.assets.refresh_hidden_text).
        var hidden_text_changed = $active_tab.find('.NB-classifier-hidden_text.NB-classifier-changed').length > 0;
        var pending_saves = scoped_saves.length + 1;
        var finish_save = function () {
            pending_saves -= 1;
            if (!pending_saves && hidden_text_changed) {
                NEWSBLUR.assets.refresh_hidden_text(self.story);
            }
        };

        this.model.save_classifier(data, function () {
            // Save non-feed-scope classifiers with their individual scope
            _.each(scoped_saves, function (scoped_data) {
                self.model.save_classifier(scoped_data, finish_save, finish_save);
            });
            finish_save();

            // Save changed notification settings
            _.each(notif_saves, function (notif_data) {
                NEWSBLUR.assets.set_classifier_notification(notif_data, function (resp) {
                    if (resp && resp.classifier_notifications) {
                        self.classifier_notifications = resp.classifier_notifications;
                    }
                });
            });

            // Update original notification types to match saved state
            $active_tab.find('.NB-classifier-notification-bell').each(function () {
                var $bell = $(this);
                $bell.data('original-notification-types', ($bell.data('notification-types') || []).slice());
            });

            // Clear changed markers only for the tab that was saved
            $active_tab.find('.NB-classifier-changed').removeClass('NB-classifier-changed');
            self.update_save_button();

            if (!keep_modal_open) {
                if (scoped_saves.length || notif_saves.length) {
                    NEWSBLUR.reader.force_feeds_refresh();
                } else {
                    NEWSBLUR.reader.feed_unread_count(feed_id);
                }
                $.modal.close();
            }
        });
    },

    update_opinions: function () {
        var self = this;
        var feed_id = this.feed_id;
        var $active_tab = this.$modal.find('.NB-tab.NB-active');

        // Only update opinions from the currently active tab
        // For main tabs: all checkboxes; for manage tab: only changed classifiers
        var is_manage_tab = $active_tab.hasClass('NB-tab-manage');
        var selector = is_manage_tab ? '.NB-classifier-changed input[type=checkbox]' : 'input[type=checkbox]';

        $active_tab.find(selector).each(function () {
            var $this = $(this);
            var name = $this.attr('name').replace(/^(super_dis|dis)?like_/, '');
            var score = /^super_dislike/.test($this.attr('name')) ? -2 : (/^dislike/.test($this.attr('name')) ? -1 : 1);
            var value = $this.val();
            var checked = $this.prop('checked');

            if (checked) {
                if (name == 'tag') {
                    self.model.classifiers[feed_id].tags[value] = score;
                } else if (name == 'title') {
                    self.model.classifiers[feed_id].titles[value] = score;
                } else if (name == 'title_regex') {
                    if (!self.model.classifiers[feed_id].title_regex) {
                        self.model.classifiers[feed_id].title_regex = {};
                    }
                    self.model.classifiers[feed_id].title_regex[value] = score;
                } else if (name == 'text') {
                    if (!self.model.classifiers[feed_id].texts) {
                        self.model.classifiers[feed_id].texts = {};
                    }
                    self.model.classifiers[feed_id].texts[value] = score;
                } else if (name == 'text_regex') {
                    if (!self.model.classifiers[feed_id].text_regex) {
                        self.model.classifiers[feed_id].text_regex = {};
                    }
                    self.model.classifiers[feed_id].text_regex[value] = score;
                } else if (name == 'url') {
                    if (!self.model.classifiers[feed_id].urls) {
                        self.model.classifiers[feed_id].urls = {};
                    }
                    self.model.classifiers[feed_id].urls[value] = score;
                } else if (name == 'url_regex') {
                    if (!self.model.classifiers[feed_id].url_regex) {
                        self.model.classifiers[feed_id].url_regex = {};
                    }
                    self.model.classifiers[feed_id].url_regex[value] = score;
                } else if (name == 'author') {
                    self.model.classifiers[feed_id].authors[value] = score;
                } else if (name == 'author_regex') {
                    if (!self.model.classifiers[feed_id].author_regex) {
                        self.model.classifiers[feed_id].author_regex = {};
                    }
                    self.model.classifiers[feed_id].author_regex[value] = score;
                } else if (name == 'feed') {
                    self.model.classifiers[feed_id].feeds[feed_id] = score;
                } else if (name == 'prompt') {
                    if (!self.model.classifiers[feed_id].prompts) {
                        self.model.classifiers[feed_id].prompts = {};
                    }
                    self.model.classifiers[feed_id].prompts[value] = score;
                } else if (name == 'image_prompt') {
                    if (!self.model.classifiers[feed_id].image_prompts) {
                        self.model.classifiers[feed_id].image_prompts = {};
                    }
                    self.model.classifiers[feed_id].image_prompts[value] = score;
                } else if (name == 'hidden_text' || name == 'hidden_text_regex') {
                    var hidden_key = name == 'hidden_text' ? 'hidden_texts' : 'hidden_text_regex';
                    if (!self.model.classifiers[feed_id][hidden_key]) {
                        self.model.classifiers[feed_id][hidden_key] = {};
                    }
                    self.model.classifiers[feed_id][hidden_key][value] = 1;
                }
            } else {
                if (name == 'tag' && self.model.classifiers[feed_id].tags[value] == score) {
                    delete self.model.classifiers[feed_id].tags[value];
                } else if (name == 'title' && self.model.classifiers[feed_id].titles[value] == score) {
                    delete self.model.classifiers[feed_id].titles[value];
                } else if (name == 'title_regex' && self.model.classifiers[feed_id].title_regex && self.model.classifiers[feed_id].title_regex[value] == score) {
                    delete self.model.classifiers[feed_id].title_regex[value];
                } else if (name == 'text' && self.model.classifiers[feed_id].texts && self.model.classifiers[feed_id].texts[value] == score) {
                    delete self.model.classifiers[feed_id].texts[value];
                } else if (name == 'text_regex' && self.model.classifiers[feed_id].text_regex && self.model.classifiers[feed_id].text_regex[value] == score) {
                    delete self.model.classifiers[feed_id].text_regex[value];
                } else if (name == 'url' && self.model.classifiers[feed_id].urls && self.model.classifiers[feed_id].urls[value] == score) {
                    delete self.model.classifiers[feed_id].urls[value];
                } else if (name == 'url_regex' && self.model.classifiers[feed_id].url_regex && self.model.classifiers[feed_id].url_regex[value] == score) {
                    delete self.model.classifiers[feed_id].url_regex[value];
                } else if (name == 'author' && self.model.classifiers[feed_id].authors[value] == score) {
                    delete self.model.classifiers[feed_id].authors[value];
                } else if (name == 'author_regex' && self.model.classifiers[feed_id].author_regex && self.model.classifiers[feed_id].author_regex[value] == score) {
                    delete self.model.classifiers[feed_id].author_regex[value];
                } else if (name == 'feed' && self.model.classifiers[feed_id].feeds[feed_id] == score) {
                    delete self.model.classifiers[feed_id].feeds[feed_id];
                } else if (name == 'prompt' && self.model.classifiers[feed_id].prompts && self.model.classifiers[feed_id].prompts[value] == score) {
                    delete self.model.classifiers[feed_id].prompts[value];
                } else if (name == 'image_prompt' && self.model.classifiers[feed_id].image_prompts && self.model.classifiers[feed_id].image_prompts[value] == score) {
                    delete self.model.classifiers[feed_id].image_prompts[value];
                } else if (name == 'hidden_text' && self.model.classifiers[feed_id].hidden_texts) {
                    delete self.model.classifiers[feed_id].hidden_texts[value];
                } else if (name == 'hidden_text_regex' && self.model.classifiers[feed_id].hidden_text_regex) {
                    delete self.model.classifiers[feed_id].hidden_text_regex[value];
                }
            }
        });

        // Sync scope metadata for classifiers whose scope changed.
        // The *_scope keys in model.classifiers are read by make_classifier()
        // to determine scope icons when reopening the modal.
        $active_tab.find('.NB-classifier').each(function () {
            var $cl = $(this);
            var current_scope = $cl.data('scope') || 'feed';
            var original_scope = $cl.data('original-scope') || 'feed';
            if (current_scope === original_scope) return;

            var value = $cl.find('.NB-classifier-input-like').val();
            var input_name = $cl.find('.NB-classifier-input-like').attr('name') || '';
            var type_name = input_name.replace(/^(dis)?like_/, '').replace(/_regex$/, '');

            // Map input type to scope key (e.g. 'text' → 'texts_scope', 'author' → 'authors_scope')
            var scope_key_map = {
                'tag': 'tags_scope', 'title': 'titles_scope', 'text': 'texts_scope',
                'url': 'urls_scope', 'author': 'authors_scope',
                'title_regex': 'title_regex_scope', 'text_regex': 'text_regex_scope',
                'url_regex': 'url_regex_scope', 'author_regex': 'author_regex_scope',
                'hidden_text': 'hidden_texts_scope'
            };
            var scope_key = scope_key_map[type_name];
            if (!scope_key) return;

            if (current_scope === 'feed') {
                // Moved back to feed scope — remove scope metadata entry
                if (self.model.classifiers[feed_id][scope_key]) {
                    delete self.model.classifiers[feed_id][scope_key][value];
                }
            } else {
                // Moved to folder/global scope — update scope metadata
                if (!self.model.classifiers[feed_id][scope_key]) {
                    self.model.classifiers[feed_id][scope_key] = {};
                }
                self.model.classifiers[feed_id][scope_key][value] = {
                    scope: current_scope,
                    folder_name: $cl.data('folder-name') || ''
                };
            }
        });
    },

    // ==================================================
    // = Back to Trainer from the Matching Stories View =
    // ==================================================

    // reader_classifier.js: Where the reader is in this trainer, taken as "View matching
    // stories" closes it. The classifier filter banner's "Back to trainer" hands it to
    // NEWSBLUR.reader.reopen_trainer in reader.js, which opens a new trainer of the same
    // kind with the snapshot as options.restore.
    make_matching_view_snapshot: function ($anchor) {
        var key = $anchor.data('matching-view-key');
        var snapshot = {
            kind: this.flags.story ? 'story' : (this.options.training ? 'trainer' : 'feed'),
            options: _.omit(this.open_options, 'restore'),
            feed_id: this.flags.story ? this.original_feed_id : this.feed_id,
            story_id: this.story_id,
            story: this.story,
            tab: this.current_tab,
            anchor: {
                key: key,
                index: this.matching_view_anchors(key).index($anchor),
                top: $anchor[0].getBoundingClientRect().top
            }
        };

        if (this.current_tab === 'sitebyside') {
            snapshot.trainer_data = this.trainer_data;
            snapshot.trainer_iterator = this.trainer_iterator;
        } else if (this.current_tab === 'manage') {
            snapshot.manage = {
                sentiment: this.manage_filter_sentiment,
                types: this.manage_filter_types,
                scope: this.manage_filter_scope,
                feed: this.manage_filter_feed,
                search: this.manage_filter_search,
                search_text: $('.NB-manage-search-input', this.$modal).val() || '',
                dirty_feeds: $.extend(true, {}, this.manage_dirty_feeds),
                add: this.manage_add ? $.extend(true, {}, this.manage_add) : null,
                add_text: $('.NB-tab-manage .NB-manage-add-input', this.$modal).val() || ''
            };
        }

        return snapshot;
    },

    // Pills in the active tab with the same matching-view-key, in page order.
    matching_view_anchors: function (key) {
        return $('.NB-tab.NB-active', this.$modal)
            .find('.NB-classifier-container, .NB-manage-classifier-item')
            .filter(function () {
                return $(this).data('matching-view-key') === key;
            });
    },

    // Reopened by "Back to trainer": switch to the tab the reader left. A feed or story
    // trainer still fetching its site waits for load_feed, which rebuilds the whole modal
    // and would throw away a Manage Training list rendered before it.
    restore_matching_view_tab: function () {
        var restore = this.options.restore;
        if (!restore || this.matching_view_tab_restored) return;
        if (!this.options.training && !this.options.feed_loaded) return;

        this.matching_view_tab_restored = true;
        if (restore.tab === 'manage') {
            this.switch_trainer_tab('manage', restore);
        }
    },

    // Reopened on a Site by Site page: walk the same list from the same site. That site's
    // classifiers are fetched again, since the reader may have trained it from the banner
    // and Save & Next sends every pill on the page.
    restore_matching_view_site: function () {
        var self = this;
        var restore = this.options.restore;

        this.trainer_data = restore.trainer_data.slice();
        this.model.get_feeds_trainer(restore.feed_id, function (data) {
            if (data && data.length) {
                self.trainer_data[restore.trainer_iterator] = data[0];
            }
            self.trainer_iterator = restore.trainer_iterator - 1;
            self.load_next_feed_in_trainer();
        });
    },

    // From each runner's open_modal callback, once the modal has faded in at its final
    // size, so a pill's place on screen means what it did when the snapshot was taken.
    matching_view_modal_ready: function () {
        this.matching_view_ready = true;
        this.restore_matching_view_scroll();
    },

    // Scroll the reopened tab so the pill whose "View matching stories" was clicked sits
    // where it was on screen. Runs once, when both the modal and that pill are in place.
    restore_matching_view_scroll: function () {
        var restore = this.options.restore;
        if (!restore || !this.matching_view_ready || this.matching_view_scrolled) return;
        if (this.current_tab !== restore.tab) return;

        var $anchors = this.matching_view_anchors(restore.anchor.key);
        var $anchor = $anchors.eq(Math.min(restore.anchor.index, $anchors.length - 1));
        if (!$anchor.length || !$anchor.is(':visible')) return;

        this.matching_view_scrolled = true;
        var scroller = this.scroll_parent($anchor[0]);
        if (scroller) {
            scroller.scrollTop += $anchor[0].getBoundingClientRect().top - restore.anchor.top;
        }
    },

    scroll_parent: function (element) {
        for (var node = element.parentElement; node; node = node.parentElement) {
            var overflow_y = window.getComputedStyle(node).overflowY;
            if ((overflow_y === 'auto' || overflow_y === 'scroll') && node.scrollHeight > node.clientHeight) {
                return node;
            }
        }
        return null;
    },

    apply_manage_snapshot: function (manage) {
        this.manage_filter_sentiment = manage.sentiment;
        this.manage_filter_types = manage.types;
        this.manage_filter_scope = manage.scope;
        this.manage_filter_feed = manage.feed;
        this.manage_filter_search = manage.search;
        this.manage_dirty_feeds = $.extend(true, {}, manage.dirty_feeds);
        if (manage.add) {
            // Merged in place: add panels built before the restore hold this object in their
            // handlers (bind_manage_add_row), so a replacement would leave them editing a copy.
            this.manage_add = $.extend(true, this.manage_add || {}, manage.add);
            this.update_all_manage_add_rows();
        }
    },

    // The freshly rendered tab already shows the snapshot's filters. Put back what the
    // reader had typed and their unsaved pill edits, then the scroll position.
    restore_manage_snapshot_inputs: function (manage) {
        var $chooser = $('.NB-manage-feed-chooser', this.$modal);
        $chooser.val(this.manage_filter_feed || '');
        if ($chooser.length && ($chooser.val() || null) !== this.manage_filter_feed) {
            // That site or folder has no classifiers left to filter by
            this.manage_filter_feed = null;
            $chooser.val('');
            this.apply_manage_filters();
        }
        $('.NB-manage-search-input', this.$modal).val(manage.search_text);
        if (manage.add_text) {
            // The add row's own input handler refreshes its placeholder, notice and button
            $('.NB-tab-manage .NB-manage-add-input', this.$modal).val(manage.add_text).trigger('input');
        }
        this.restore_manage_dirty_items();
        this.restore_matching_view_scroll();
    },

    // =====================
    // = Manage Training Tab =
    // =====================

    // restore: a make_matching_view_snapshot snapshot whose Manage Training filters, edits
    // and add row replace the defaults once the classifiers load.
    switch_trainer_tab: function (tab, restore) {
        var self = this;
        this.current_tab = tab;

        // Use base modal's switch_tab method
        this.switch_tab(tab);

        // Update save button to show count for the active tab
        this.update_save_button();

        if (tab === 'manage') {
            // Reset filter state to defaults when switching to manage tab
            this.manage_filter_sentiment = 'all';
            this.manage_filter_types = 'all';
            this.manage_filter_scope = 'all';
            this.manage_filter_search = '';

            // Default to showing all classifiers, or once the folder the trainer was opened on (runner_trainer)
            this.manage_filter_feed = null;
            if (this.options.manage_feed) {
                this.manage_filter_feed = this.options.manage_feed;
                this.options.manage_feed = null;
            }

            // Always refresh data when switching to manage tab
            this.all_classifiers_data = null;
            this.manage_dirty_feeds = {};

            // Show loading state
            $('.NB-tab-manage', this.$modal).html([
                $.make('div', { className: 'NB-manage-loading' }, [
                    $.make('div', { className: 'NB-modal-loading NB-active' }),
                    $.make('div', { className: 'NB-manage-loading-text' }, gettext('Loading classifiers...'))
                ])
            ]);

            this.model.get_all_classifiers(function (data) {
                self.all_classifiers_data = data;
                if (restore && restore.manage) {
                    self.apply_manage_snapshot(restore.manage);
                }
                self.render_manage_tab_content();
                if (restore && restore.manage) {
                    self.restore_manage_snapshot_inputs(restore.manage);
                }
            }, function (error) {
                self.render_manage_tab_error(error);
            });
        }
    },

    render_manage_tab_error: function (error) {
        var self = this;
        var $error = $.make('div', { className: 'NB-manage-training-error' }, [
            $.make('div', { className: 'NB-manage-training-error-icon' }),
            $.make('div', { className: 'NB-manage-training-error-message' }, [
                $.make('h3', gettext('Error Loading Classifiers')),
                $.make('p', gettext('There was a problem loading your training data. Please try again.')),
                $.make('div', {
                    className: 'NB-modal-submit-button NB-modal-submit-green NB-manage-retry'
                }, gettext('Try Again'))
            ])
        ]);
        $('.NB-tab-manage', this.$modal).empty().append($error);
    },

    render_manage_tab_content: function () {
        var $content = this.make_manage_tab_content();
        $('.NB-tab-manage', this.$modal).empty().append($content);

        this.bind_manage_filter_events();

        // Apply initial filters and update counts
        this.apply_manage_filters();
    },

    bind_manage_filter_events: function () {
        var self = this;

        // Bind event handlers for feed chooser and search input
        $('.NB-manage-feed-chooser', this.$modal).on('change', function () {
            var feed_id = $(this).val();
            self.manage_filter_feed = feed_id || null;
            self.apply_manage_filters();
        });

        $('.NB-manage-search-input', this.$modal).on('input', function () {
            self.manage_filter_search = $(this).val().toLowerCase();
            self.apply_manage_filters();
        });
    },

    make_manage_tab_content: function () {
        var $content;
        // Opened on a team folder (runner_trainer), the add row starts on that folder, once.
        var add_options;
        if (this.options.manage_scope) {
            add_options = { scope_values: [this.options.manage_scope] };
            this.options.manage_scope = null;
        }

        if (!this.all_classifiers_data || this.all_classifiers_data.total_classifiers === 0) {
            // Empty state, with the add row so a first classifier can be typed in
            $content = $.make('div', { className: 'NB-manage-training-empty-content' }, [
                this.make_manage_add_row(add_options),
                $.make('div', { className: 'NB-manage-training-empty' }, [
                    $.make('div', { className: 'NB-manage-training-empty-icon' }),
                    $.make('div', { className: 'NB-manage-training-empty-message' }, [
                        $.make('h3', gettext('No Trained Classifiers Yet')),
                        $.make('p', gettext('Train your feeds to filter stories you like and dislike.')),
                        $.make('div', {
                            className: 'NB-modal-submit-button NB-modal-submit-green NB-manage-switch-to-sitebyside'
                        }, gettext('Start Training Site by Site'))
                    ])
                ])
            ]);
        } else {
            $content = $.make('div', { className: 'NB-manage-training-content' }, [
                this.make_manage_add_row(add_options),
                this.make_manage_filter_bar(),
                $.make('div', { className: 'NB-manage-training-folders' }, this.make_manage_classifier_sections()),
                $.make('div', { className: 'NB-modal-submit-bottom' }, [
                    $.make('div', { className: 'NB-modal-submit NB-manage-submit-area' }, [
                        $.make('span', { className: 'NB-manage-saved-message' }, gettext('Saved')),
                        $.make('div', {
                            className: 'NB-modal-submit-save NB-modal-submit-button NB-modal-submit-green NB-disabled NB-manage-prompt'
                        }, gettext('Check what you like above...')),
                        $.make('div', {
                            className: 'NB-modal-submit-save NB-modal-submit-button NB-modal-submit-green NB-manage-save'
                        }, gettext('Save'))
                    ])
                ])
            ]);
        }

        return $content;
    },

    make_manage_classifier_sections: function () {
        var self = this;

        // Split scoped classifiers into global (top section) and folder (under their folders)
        var $scoped_section = [];
        var folder_scoped_map = {}; // folder_name -> [$items]
        if (this.all_classifiers_data.scoped_classifiers) {
            var scoped = this.all_classifiers_data.scoped_classifiers;
            var $global_items = [];

            var route_scoped_item = function (item, type, value_key) {
                // A team folder's rule carries the team mark, who set it and the Focus rules it sends.
                var team = item.team ? { folder: true, trained_by: item.trained_by, focus_rules: item.focus_places } : null;
                var $el = self.make_manage_classifier_item(0, type, item[value_key], item.score, item.scope, item.folder_name, item.is_regex, team);
                if (item.scope === 'global') {
                    $global_items.push($el);
                } else if (item.scope === 'folder') {
                    var fn = item.folder_name || ' ';
                    if (!folder_scoped_map[fn]) folder_scoped_map[fn] = [];
                    folder_scoped_map[fn].push($el);
                }
            };

            _.each(scoped.titles || [], function (item) { route_scoped_item(item, 'title', 'title'); });
            _.each(scoped.authors || [], function (item) { route_scoped_item(item, 'author', 'author'); });
            _.each(scoped.tags || [], function (item) { route_scoped_item(item, 'tag', 'tag'); });
            _.each(scoped.texts || [], function (item) { route_scoped_item(item, 'text', 'text'); });
            _.each(scoped.urls || [], function (item) { route_scoped_item(item, 'url', 'url'); });
            _.each(scoped.hidden_texts || [], function (item) { route_scoped_item(item, 'hidden_text', 'text'); });

            if ($global_items.length) {
                $scoped_section.push($.make('div', { className: 'NB-manage-folder NB-manage-scoped-section', 'data-feed-id': 0 }, [
                    $.make('div', { className: 'NB-manage-folder-title NB-manage-scoped-title' }, [
                        $.make('span', gettext('Global Classifiers')),
                        $.make('span', { className: 'NB-manage-scoped-count' }, String($global_items.length))
                    ]),
                    $.make('div', { className: 'NB-manage-folder-feeds NB-classifiers' }, $global_items)
                ]));
            }
        }

        // Build classifier list by folder, injecting folder-scoped classifiers
        var $folders = [];

        _.each(this.all_classifiers_data.folders, function (folder) {
            var $folder_feeds = [];
            var raw_folder_name = folder.folder_name;

            // Prepend folder-scoped classifiers for this folder
            var $folder_classifiers = folder_scoped_map[raw_folder_name] || [];
            if ($folder_classifiers.length) {
                $folder_feeds.push($.make('div', {
                    className: 'NB-manage-folder-classifiers NB-classifiers',
                    'data-folder-name': raw_folder_name
                }, $folder_classifiers));
            }
            delete folder_scoped_map[raw_folder_name];

            _.each(folder.feeds, function (feed) {
                var $feed_classifiers = self.make_feed_classifiers_for_manage(feed);
                if ($feed_classifiers) {
                    $folder_feeds.push($feed_classifiers);
                }
            });

            if ($folder_feeds.length) {
                var folder_name = raw_folder_name === ' ' ? gettext('Top Level') : raw_folder_name;
                $folders.push($.make('div', { className: 'NB-manage-folder', 'data-folder-name': raw_folder_name }, [
                    $.make('div', { className: 'NB-manage-folder-title' }, folder_name),
                    $.make('div', { className: 'NB-manage-folder-feeds' }, $folder_feeds)
                ]));
            }
        });

        // Handle orphan folders (folder-scoped classifiers for folders not in the feed list)
        _.each(folder_scoped_map, function ($items, raw_folder_name) {
            if ($items.length) {
                var folder_name = raw_folder_name === ' ' ? gettext('Top Level') : raw_folder_name;
                $folders.push($.make('div', { className: 'NB-manage-folder', 'data-folder-name': raw_folder_name }, [
                    $.make('div', { className: 'NB-manage-folder-title' }, folder_name),
                    $.make('div', { className: 'NB-manage-folder-feeds' }, [
                        $.make('div', {
                            className: 'NB-manage-folder-classifiers NB-classifiers',
                            'data-folder-name': raw_folder_name
                        }, $items)
                    ])
                ]));
            }
        });

        return $scoped_section.concat($folders);
    },

    // ===================================
    // = Manage Training Tab: Add Row    =
    // ===================================

    // reader_classifier.js: The row at the top of Manage Training where a reader types
    // a title phrase, author, tag, text phrase or URL and picks where it applies, without
    // finding it in a story first (forum #13907). The tier rules and the POST body live in
    // media/js/newsblur/common/classifier_add_utils.js. The row's choices persist on
    // this.manage_add across adds and re-renders so rapid entry stays one keystroke each.
    get_manage_add_state: function () {
        if (!this.manage_add) {
            this.manage_add = {
                type: 'title',
                scope_value: NEWSBLUR.Globals.is_archive ? 'global' : this.default_manage_add_site(),
                sentiment: 'like',
                is_regex: false
            };
        }
        return this.manage_add;
    },

    // Without Premium Archive only site scope saves, so start on the open site, or the first one.
    default_manage_add_site: function () {
        var feed = this.feed_id && NEWSBLUR.assets.get_feed(this.feed_id);
        if (feed && !feed.is_social() && feed.get('active')) {
            return 'feed:' + feed.id;
        }
        var first_site = NEWSBLUR.assets.feeds.chain()
            .filter(function (site) {
                return site.get('active') && site.get('feed_title') && !site.is_social();
            })
            .sortBy(function (site) {
                return site.get('feed_title').toLowerCase();
            })
            .first()
            .value();
        return first_site ? 'feed:' + first_site.id : 'global';
    },

    // The site a site, story or Site by Site trainer trains. A blurblog story trains its
    // original site.
    trainer_feed_id: function () {
        return this.options.social_feed && this.original_feed_id ? this.original_feed_id : this.feed_id;
    },

    // Where a site, story or Site by Site trainer's add panel starts, best first: the folder
    // being read when the trainer opened from that folder's river, All sites from All Site
    // Stories, then the trainer's site. Folders and All sites need Premium Archive.
    trainer_add_scope_values: function () {
        var site_value = 'feed:' + this.trainer_feed_id();
        var reader = NEWSBLUR.reader;
        var active_feed = reader && reader.active_feed;
        var folder = reader && reader.active_folder;
        if (this.options.training || !NEWSBLUR.Globals.is_archive || !_.isString(active_feed)) {
            return [site_value];
        }
        if (active_feed === 'river:') {
            return ['global', site_value];
        }
        if (active_feed.indexOf('river:') === 0 && folder && folder.folders && !folder.get('fake')) {
            // The full path folder-scoped classifiers store, built like feed.flat_folder_paths()
            var parts = [];
            var current = folder.folders;
            while (current && current.options && current.options.title) {
                parts.unshift(current.options.title);
                current = current.parent_folder;
            }
            return ['folder:' + parts.join(' - '), site_value];
        }
        return [site_value];
    },

    // After a site, story or Site by Site trainer's add panel saves, show the classifier,
    // trained, in its section when it applies to the trainer's site, and score the open
    // stories with it right away, as save() does after the trainer's own Save.
    show_trainer_added_classifier: function ($tab, added, sentiment) {
        var feed_id = this.trainer_feed_id();
        var feed = this.model.get_feed(feed_id);
        var applies = added.scope === 'global' ||
            (added.scope === 'feed' && added.feed_id == feed_id) ||
            (added.scope === 'folder' && feed && _.contains(feed.flat_folder_paths(), added.folder_name));
        if (!applies) return;

        var score = { like: 1, dislike: -1, super_dislike: -2 }[sentiment];
        var bucket = added.type + (added.is_regex ? '_regex' : 's');
        var scope_key = added.type + (added.is_regex ? '_regex_scope' : 's_scope');
        _.each(_.uniq(_.compact([this.model.classifiers[feed_id], this.user_classifiers])), function (classifiers) {
            classifiers[bucket] = classifiers[bucket] || {};
            classifiers[bucket][added.value] = score;
            if (added.scope === 'feed') {
                if (classifiers[scope_key]) delete classifiers[scope_key][added.value];
            } else {
                classifiers[scope_key] = classifiers[scope_key] || {};
                classifiers[scope_key][added.value] = { scope: added.scope, folder_name: added.folder_name };
            }
        });
        this.model.recalculate_story_scores(feed_id);
        this.model.stories.trigger('render:intelligence');

        var input_name = 'like_' + added.type + (added.is_regex ? '_regex' : '');
        var $existing = $tab.find('.NB-classifier-input-like').filter(function () {
            return this.name === input_name && this.value === added.value;
        }).closest('.NB-classifier-container');
        var $pill = this.make_classifier(added.value, added.value, added.type, null, null, added.is_regex);
        this.show_classifier_scope($pill, added.scope, added.folder_name);

        if ($existing.length) {
            $existing.first().replaceWith($pill);
        } else {
            this.trainer_section_for(added, $tab).prepend($pill);
        }
        $pill.addClass('NB-classifier-container-added');
        setTimeout(function () {
            $pill.removeClass('NB-classifier-container-added');
        }, 2000);
    },

    // make_classifier reads a regex classifier's scope from the plain classifier's metadata, so
    // a new pill's scope icons and data are set from what was saved.
    show_classifier_scope: function ($pill, scope, folder_name) {
        var $classifier = $('.NB-classifier', $pill);
        $classifier.data('scope', scope).data('folder-name', folder_name || '')
            .data('original-scope', scope).data('original-folder-name', folder_name || '');
        // The bell saves notifications for the scope it holds (make_notification_bell), so it
        // has to match too, or a global or folder classifier's notifications cover one site.
        $('.NB-classifier-notification-bell', $pill).data('scope', scope).data('folder-name', folder_name || '')
            .data('original-scope', scope).data('original-folder-name', folder_name || '');
        $('.NB-scope-toggle', $pill).each(function () {
            $(this).toggleClass('NB-active', $(this).data('scope') === scope);
        });
    },

    // The pill list a new classifier goes in. The story trainer groups each section's pills
    // by scope after the story's own (make_scoped_groups), in site, folder, all sites order,
    // which its "More from this site" labels rely on. The site trainer lists them flat, and
    // a type it has no section for yet gets one at the top.
    trainer_section_for: function (added, $tab) {
        var type = added.type;
        if ($tab.hasClass('NB-tab-story')) {
            var $list = type === 'tag' ? $tab.find('.NB-classifier-tags') :
                $tab.find('.NB-classifier-content-section[data-section="' + type + '"] .NB-classifier-content-classifiers');
            if ($list.length) {
                var groups = ['NB-classifier-feed-items', 'NB-classifier-folder-items', 'NB-classifier-global-items'];
                var group = groups[['feed', 'folder', 'global'].indexOf(added.scope)];
                var $group = $list.children('.' + group);
                if (!$group.length) {
                    $group = $.make('div', { className: group });
                    var $before = _.find(groups.slice(groups.indexOf(group) + 1), function (later) {
                        return $list.children('.' + later).length;
                    });
                    if ($before) {
                        $list.children('.' + $before).before($group);
                    } else {
                        $list.append($group);
                    }
                }
                return $group;
            }
        }

        var $section = $tab.find('.NB-classifier-' + type + 's');
        if ($section.length) return $section.first();

        var headers = {
            title: gettext('Title Phrases'),
            text: gettext('Text Phrases'),
            author: gettext('Authors'),
            tag: gettext('Categories &amp; Tags'),
            url: gettext('URL')
        };
        $section = $.make('div', { className: 'NB-classifier-' + type + 's NB-fieldset-fields NB-classifiers' });
        $tab.find('form').first().prepend($.make('div', { className: 'NB-modal-field NB-fieldset NB-classifiers' }, [
            $.make('h5', headers[type]),
            $section
        ]));
        return $section;
    },

    // Where a typed classifier applies, for the add panel's FeedFolderPicker
    // (views/feed_folder_picker_view.js): All sites, the reader's folders by their full path
    // (the name folder-scoped classifiers store, see folder_path), then active sites by title.
    make_manage_add_scope_items: function () {
        var utils = NEWSBLUR.classifier_add_utils;
        var items = [{ value: 'global', kind: 'global', title: gettext('All sites'), icon_svg: 'global' }];
        // In a team site's trainer, "All sites" says whose sites it reaches (common/team_training.js).
        var all_sites_caption = NEWSBLUR.team_training.all_sites_caption(this.is_trainer_team_site());
        if (all_sites_caption) items[0].caption = all_sites_caption;

        var add_folders = function (folders, parent_path, depth) {
            folders.each(function (folder) {
                if (!folder.is_folder()) return;
                var folder_title = folder.get('folder_title');
                var path = utils.folder_path(parent_path, folder_title);
                items.push({
                    value: 'folder:' + path,
                    kind: 'folder',
                    title: folder_title,
                    group: gettext('Folders'),
                    depth: depth,
                    parent_path: parent_path,
                    icon_value: 'river:' + folder_title
                });
                add_folders(folder.folders, path, depth + 1);
            });
        };
        add_folders(NEWSBLUR.assets.get_folders(), '', 0);

        NEWSBLUR.assets.feeds.chain()
            .filter(function (feed) {
                return feed.get('active') && feed.get('feed_title') && !feed.is_social();
            })
            .sortBy(function (feed) {
                return feed.get('feed_title').toLowerCase();
            })
            .each(function (feed) {
                items.push({
                    value: 'feed:' + feed.id,
                    kind: 'feed',
                    title: feed.get('feed_title'),
                    group: gettext('Sites'),
                    icon_value: feed
                });
            });

        return items;
    },

    // options.scope_values starts the panel on the first of these scopes the picker has, like
    // the folder or site a site or story trainer opened on (trainer_add_scope_values).
    make_manage_add_row: function (options) {
        var self = this;
        var state = this.get_manage_add_state();
        var $row;
        options = options || {};

        var scope_label_id = _.uniqueId('NB-manage-add-scope-label-');
        var picker = new NEWSBLUR.Views.FeedFolderPicker({
            items: this.make_manage_add_scope_items(),
            value: state.scope_value,
            label_id: scope_label_id,
            on_change: function (value) {
                state.scope_value = value;
                self.update_all_manage_add_rows();
            }
        });
        var start_value = _.find(options.scope_values || [], function (value) {
            return picker.has_value(value);
        });
        if (start_value) {
            state.scope_value = start_value;
            picker.value = start_value;
        } else if (!picker.has_value(state.scope_value)) {
            // The remembered site or folder is gone, so fall back to a scope that exists
            state.scope_value = NEWSBLUR.Globals.is_archive ? 'global' : this.default_manage_add_site();
            picker.value = state.scope_value;
        }

        var $type = $.make('select', { className: 'NB-manage-add-type', 'aria-label': gettext('Classifier type') },
            _.map(NEWSBLUR.classifier_add_utils.TYPES, function (type) {
                return $.make('option', { value: type }, NEWSBLUR.ClassifierConstants.TYPE_LABELS[type]);
            }));
        $type.val(state.type);

        // Like, Dislike or Hide picks the opinion; Add (or Enter in the phrase field) saves it.
        var make_sentiment_option = function (sentiment, label) {
            // Hide is the super dislike, drawn as the pills' double thumbs down
            var $icon = sentiment === 'super_dislike' ?
                $.make('span', { className: 'NB-manage-add-sentiment-icon NB-manage-add-hide-icon' }, [
                    $.make('span', { className: 'NB-manage-add-hide-icon-back' }),
                    $.make('span', { className: 'NB-manage-add-hide-icon-front' })
                ]) :
                $.make('span', { className: 'NB-manage-add-sentiment-icon' });
            return $.make('button', {
                type: 'button',
                className: 'NB-manage-add-sentiment NB-manage-add-' + sentiment.replace('_', '-'),
                'data-sentiment': sentiment
            }, [
                $icon,
                $.make('span', { className: 'NB-manage-add-sentiment-label' }, label)
            ]);
        };

        $row = $.make('div', { className: 'NB-manage-add' }, [
            $.make('div', { className: 'NB-manage-add-heading' }, gettext('Add a classifier')),
            $.make('div', { className: 'NB-manage-add-match' }, [
                $type,
                $.make('span', { className: 'NB-manage-add-regex-badge', 'aria-hidden': 'true' }, gettext('Regex')),
                $.make('input', { type: 'text', className: 'NB-manage-add-input' }),
                $.make('button', {
                    type: 'button',
                    className: 'NB-manage-add-regex',
                    'aria-label': gettext('Regex')
                }, '.*')
            ]),
            $.make('div', { className: 'NB-manage-add-actions' }, [
                $.make('div', { className: 'NB-manage-add-scope-field' }, [
                    $.make('span', { className: 'NB-manage-add-scope-label', id: scope_label_id }, gettext('Applies to')),
                    picker.render().el
                ]),
                $.make('div', { className: 'NB-manage-add-notice', 'aria-live': 'polite' }),
                $.make('div', {
                    className: 'NB-manage-add-sentiments',
                    role: 'group',
                    'aria-label': gettext('Train this classifier')
                }, [
                    make_sentiment_option('like', gettext('Like')),
                    make_sentiment_option('dislike', gettext('Dislike')),
                    make_sentiment_option('super_dislike', gettext('Hide'))
                ]),
                $.make('button', {
                    type: 'button',
                    className: 'NB-manage-add-opinions-info',
                    'aria-label': gettext('What Like, Dislike and Hide do')
                }, '\u24D8'),
                $.make('button', { type: 'button', className: 'NB-manage-add-button' }, [
                    $.make('span', { className: 'NB-manage-add-button-label' }, gettext('Add')),
                    $.make('span', { className: 'NB-manage-add-enter-hint', 'aria-hidden': 'true' }, '↵')
                ])
            ])
        ]);

        $row.data('scope_picker', picker);
        this.update_manage_add_row($row);
        this.bind_manage_add_row($row);
        // A new panel can move the shared scope (scope_values above), so panels already open follow it
        this.update_all_manage_add_rows();

        return $row;
    },

    // A trainer can hold more than one panel (a site or story tab and Manage Training).
    // They share this.manage_add, so a change to the type, scope, opinion or regex redraws
    // every panel; otherwise one could show a site while its Add saves a global classifier.
    update_all_manage_add_rows: function () {
        var self = this;
        if (!this.$modal) return;
        $('.NB-manage-add', this.$modal).each(function () {
            self.update_manage_add_row($(this));
        });
    },

    // The phrase field is per panel, so typing still only touches its own $row.
    bind_manage_add_row: function ($row) {
        var self = this;
        var state = this.get_manage_add_state();

        $('.NB-manage-add-type', $row).on('change', function () {
            state.type = $(this).val();
            self.update_all_manage_add_rows();
        });
        $('.NB-manage-add-regex', $row).on('click', function (e) {
            e.preventDefault();
            state.is_regex = !state.is_regex;
            self.update_all_manage_add_rows();
        });
        _.each({ regex: '.NB-manage-add-regex', opinions: '.NB-manage-add-opinions-info' }, function (selector, name) {
            $(selector, $row).on('mouseenter focus', function () {
                self.show_manage_add_sheet(name, this);
            }).on('mouseleave blur', function () {
                self.hide_manage_add_sheet_soon(name, this);
            });
        });
        // The ⓘ also opens on click, for touch screens that have no hover
        $('.NB-manage-add-opinions-info', $row).on('click', function (e) {
            e.preventDefault();
            self.show_manage_add_sheet('opinions', this);
        });
        $('.NB-manage-add-input', $row).on('input', function () {
            self.update_manage_add_row($row);
        }).on('keydown', function (e) {
            // Enter that confirms an IME composition (Japanese, Chinese, Korean) isn't a submit
            if (e.which !== 13 || (e.originalEvent && e.originalEvent.isComposing)) return;
            e.preventDefault();
            self.add_manage_classifier($row);
        });
        $('.NB-manage-add-sentiment', $row).on('click', function (e) {
            e.preventDefault();
            state.sentiment = $(this).data('sentiment');
            self.update_all_manage_add_rows();
        });
        $('.NB-manage-add-button', $row).on('click', function (e) {
            e.preventDefault();
            self.add_manage_classifier($row);
        });
    },

    // Hover sheets on the add panel: the story trainer's regex quicksheet (make_regex_popover)
    // on the .* toggle, and what each opinion does on the ⓘ beside Like / Dislike / Hide.
    // They show while the pointer or keyboard focus is on their control, and live on body
    // so the scrolling tab can't clip them.
    show_manage_add_sheet: function (name, anchor) {
        var self = this;
        this.manage_add_sheets = this.manage_add_sheets || {};
        var $sheet = this.manage_add_sheets[name];
        if (!$sheet) {
            $sheet = name === 'regex' ?
                this.make_regex_popover().addClass('NB-manage-add-regex-sheet') :
                this.make_manage_add_opinions_sheet();
            $sheet.on('mouseleave', function () {
                self.hide_manage_add_sheet_soon(name, anchor);
            });
            this.manage_add_sheets[name] = $sheet;
        }
        this.hide_manage_add_sheets();

        var rect = anchor.getBoundingClientRect();
        // reader_classifier.js: inline_end_alignment_css opens it toward the screen's middle in LTR and RTL
        $sheet.appendTo('body').css(_.extend({
            position: 'fixed',
            top: rect.bottom + 8,
            bottom: 'auto'
        }, NEWSBLUR.utils.inline_end_alignment_css(rect))).addClass('NB-visible');

        // Fixed to the control's spot on screen, so a scroll anywhere would leave it behind
        if (!this.hide_manage_add_sheets_on_scroll) {
            this.hide_manage_add_sheets_on_scroll = function (e) {
                if (e.target && $(e.target).closest('.NB-classifier-regex-popover, .NB-scoring-popover').length) return;
                self.hide_manage_add_sheets();
            };
        }
        window.addEventListener('scroll', this.hide_manage_add_sheets_on_scroll, true);
    },

    // A short delay lets the pointer travel from the control into its sheet.
    hide_manage_add_sheet_soon: function (name, anchor) {
        var self = this;
        clearTimeout(this.manage_add_sheet_timer);
        this.manage_add_sheet_timer = setTimeout(function () {
            var $sheet = self.manage_add_sheets && self.manage_add_sheets[name];
            if (!$sheet || $sheet.is(':hover') || $(anchor).is(':hover')) return;
            $sheet.removeClass('NB-visible');
        }, 150);
    },

    hide_manage_add_sheets: function () {
        clearTimeout(this.manage_add_sheet_timer);
        if (this.hide_manage_add_sheets_on_scroll) {
            window.removeEventListener('scroll', this.hide_manage_add_sheets_on_scroll, true);
        }
        _.each(this.manage_add_sheets, function ($sheet) {
            $sheet.removeClass('NB-visible');
        });
    },

    // The scoring explainer (make_scoring_popover) with a line on what each opinion does first.
    make_manage_add_opinions_sheet: function () {
        var $sheet = this.make_scoring_popover().addClass('NB-manage-add-opinions-sheet');
        var make_row = function (sentiment, label, description) {
            return $.make('div', { className: 'NB-manage-add-opinion NB-manage-add-opinion-' + sentiment.replace('_', '-') }, [
                $.make('span', { className: 'NB-manage-add-opinion-name' }, label),
                $.make('span', { className: 'NB-manage-add-opinion-description' }, description)
            ]);
        };

        $('.NB-scoring-popover-content', $sheet).prepend([
            make_row('like', gettext('Like'), gettext('Matching stories show in Focus')),
            make_row('dislike', gettext('Dislike'), gettext('Matching stories are hidden unless a like also matches')),
            make_row('super_dislike', gettext('Hide'), gettext('Matching stories are always hidden, even with a like')),
            $.make('hr', { className: 'NB-scoring-divider' })
        ]);
        return $sheet;
    },

    // Placeholder, regex toggle, tier notice and button state for the current choices.
    update_manage_add_row: function ($row) {
        var state = this.get_manage_add_state();
        var utils = NEWSBLUR.classifier_add_utils;
        var value = $.trim($('.NB-manage-add-input', $row).val());
        var entry = _.extend({ value: value }, state);
        var regex_supported = utils.supports_regex(state.type);
        var regex_on = regex_supported && state.is_regex;
        var placeholders = {
            title: gettext('Phrase to match in story titles'),
            author: gettext('Author name'),
            tag: gettext('Category or tag'),
            text: gettext('Phrase to match in story text'),
            url: gettext('Part of a story URL')
        };
        // The story trainer's regex examples for each type (handle_match_type_control)
        var regex_examples = {
            title: { first: '\\bbreaking\\b', second: 'urgent|alert' },
            author: { first: '^Sam', second: 'smith|jones' },
            text: { first: '\\bcat\\b', second: 'dog|bird' },
            url: { first: '/news/\\d+', second: '/category/' }
        };
        var placeholder = regex_on ?
            interpolate(gettext('e.g., %(first)s or %(second)s'), regex_examples[state.type], true) :
            placeholders[state.type];

        // The type and scope controls show the shared state another panel may have changed
        $('.NB-manage-add-type', $row).val(state.type);
        var picker = $row.data('scope_picker');
        if (picker && picker.value !== state.scope_value && picker.has_value(state.scope_value)) {
            picker.set_value(state.scope_value);
        }

        $('.NB-manage-add-match', $row).toggleClass('NB-regex-mode', regex_on);
        $('.NB-manage-add-input', $row).attr({
            placeholder: placeholder,
            'aria-label': regex_on ? gettext('Regex') + ': ' + placeholders[state.type] : placeholders[state.type]
        });
        $('.NB-manage-add-regex', $row)
            .toggleClass('NB-hidden', !regex_supported)
            .toggleClass('NB-active', regex_on)
            .attr('aria-pressed', regex_on ? 'true' : 'false');
        if (!regex_supported && this.manage_add_sheets && this.manage_add_sheets.regex) {
            this.manage_add_sheets.regex.removeClass('NB-visible');
        }
        $('.NB-manage-add-sentiment', $row).each(function () {
            var is_selected = $(this).data('sentiment') === state.sentiment;
            $(this).toggleClass('NB-active', is_selected).attr('aria-pressed', is_selected ? 'true' : 'false');
        });
        // Add takes the selected opinion's pill color
        $('.NB-manage-add-button', $row)
            .removeClass('NB-manage-add-button-like NB-manage-add-button-dislike NB-manage-add-button-super-dislike')
            .addClass('NB-manage-add-button-' + state.sentiment.replace('_', '-'));

        var $notice = $('.NB-manage-add-notice', $row).empty();
        var missing_tier = utils.required_tier(entry, NEWSBLUR.Globals);
        var regex_error = null;
        if (missing_tier) {
            $notice.append(this.make_manage_add_tier_notice(missing_tier));
        } else if (value && state.is_regex && utils.supports_regex(state.type)) {
            var validation = this.validate_regex(value);
            if (!validation.valid) {
                regex_error = validation.error;
                $notice.append($.make('span', { className: 'NB-manage-add-error' }).text(regex_error));
            }
        }

        $('.NB-manage-add-button', $row).prop('disabled',
            !value || !!missing_tier || !!regex_error || !!this.manage_add_saving);
    },

    // The same upgrade notices as the story trainer section headers, so the tier link
    // opens the upgrade modal on the matching feature through handle_clicks.
    make_manage_add_tier_notice: function (missing_tier) {
        var notices = {
            scope: ['NB-classifier-scope-notice', gettext('Classifier scope requires %(tier_link)s'), gettext('Premium Archive')],
            text: ['NB-classifier-archive-notice', gettext('Text classifiers require %(tier_link)s'), gettext('Premium Archive')],
            url: ['NB-classifier-url-notice', gettext('URL classifiers require %(tier_link)s'), gettext('Premium')],
            regex: ['NB-classifier-pro-notice', gettext('Regex requires %(tier_link)s'), gettext('Premium Pro')]
        };
        var notice = notices[missing_tier.reason];
        return NEWSBLUR.ClassifierConstants.make_premium_notice(notice[0] + ' NB-visible', notice[1], notice[2]);
    },

    show_manage_add_status: function ($row) {
        var $notice = $('.NB-manage-add-notice', $row);
        $notice.empty().append($.make('span', { className: 'NB-manage-add-status' }, gettext('Added')));
    },

    add_manage_classifier: function ($row) {
        var self = this;
        var utils = NEWSBLUR.classifier_add_utils;
        var $input = $('.NB-manage-add-input', $row);
        var state = this.get_manage_add_state();
        var $button = $('.NB-manage-add-button', $row);
        var $button_label = $('.NB-manage-add-button-label', $button);
        var button_label = $button_label.text();
        var entry = _.extend({ value: $.trim($input.val()) }, state);

        if ($button.prop('disabled')) return;

        var data = utils.build_save_data(entry);
        var scope = utils.parse_scope(entry.scope_value);
        var added = {
            type: entry.type,
            value: entry.value,
            scope: scope.scope,
            folder_name: scope.folder_name,
            feed_id: scope.feed_id,
            is_regex: entry.is_regex && utils.supports_regex(entry.type)
        };

        this.manage_add_saving = true;
        $button.prop('disabled', true);
        $button_label.text(gettext('Adding...'));

        this.model.save_classifier(data, function () {
            self.manage_add_saving = false;
            if (!self.flags.open) {
                // The trainer closed while this saved, after handle_modal_closed already ran
                NEWSBLUR.reader.force_feeds_refresh();
                return;
            }
            $button_label.text(button_label);
            var next_value = utils.input_after_add($input.val(), entry.value);
            if (next_value) {
                // The reader started the next phrase while this one saved, so leave it and the caret
                $input.val(next_value);
            } else {
                $input.val('').focus();
            }
            // Every panel's Add was disabled while this saved, not just this one's
            self.update_all_manage_add_rows();
            self.show_manage_add_status($row);
            self.manage_add_needs_feeds_refresh = true;
            if ($row.closest('.NB-tab-manage').length) {
                self.forget_manage_dirty_item(added);
                self.refresh_manage_after_add(added);
            }
            // The story, site or Site by Site tab saves every pill it shows (serialize_classifier),
            // so it shows the add too, wherever it was made, or saving that tab would undo it.
            $('.NB-tab', self.$modal).not('.NB-tab-manage').each(function () {
                self.show_trainer_added_classifier($(this), added, entry.sentiment);
            });
        }, function (response) {
            self.manage_add_saving = false;
            $button_label.text(button_label);
            self.update_all_manage_add_rows();
            var message = (response && response.code < 0 && response.message) ||
                gettext('Could not add this classifier. Try again.');
            $('.NB-manage-add-notice', $row).empty()
                .append($.make('span', { className: 'NB-manage-add-error' }).text(message));
        });
    },

    // Called from NEWSBLUR.Modal's onClose in common/modal.js. Added classifiers refresh
    // the feeds once, when the trainer closes: a global classifier marks every subscription
    // for an unread recount, and that refresh shares the serial request queue with
    // /classifier/save, so refreshing between adds would stall the next one.
    handle_modal_closed: function () {
        // The add panel's hover sheets live on body, so they would outlive the trainer
        _.each(this.manage_add_sheets, function ($sheet) {
            $sheet.remove();
        });
        this.manage_add_sheets = {};
        this.hide_manage_add_sheets();
        $('.NB-manage-add', this.$modal).each(function () {
            var picker = $(this).data('scope_picker');
            if (picker) picker.close(false);
        });
        if (this.manage_add_needs_feeds_refresh) {
            this.manage_add_needs_feeds_refresh = false;
            NEWSBLUR.reader.force_feeds_refresh();
        }
    },

    // Reload the list so the new pill lands in its section. Only the filter bar and the
    // list are rebuilt, so the add row keeps focus and unsaved pill edits are reapplied.
    refresh_manage_after_add: function (added) {
        var self = this;

        this.model.get_all_classifiers(function (data) {
            self.all_classifiers_data = data;
            var $content = $('.NB-manage-training-content', self.$modal);

            if (!$content.length) {
                // The empty state had no list yet, so build the whole tab, then swap the
                // live add row back in so anything typed while this request ran survives.
                var $row = $('.NB-tab-manage .NB-manage-add', self.$modal);
                var input = $('.NB-manage-add-input', $row)[0];
                var had_focus = input && document.activeElement === input;
                var selection = input && [input.selectionStart, input.selectionEnd];

                $row.detach();
                self.render_manage_tab_content();
                $('.NB-tab-manage .NB-manage-add', self.$modal).replaceWith($row);

                if (had_focus) {
                    input.focus();
                    input.setSelectionRange(selection[0], selection[1]);
                }
            } else {
                var $folders = $('.NB-manage-training-folders', $content);
                var scroll_top = $folders.scrollTop();
                $('.NB-manage-filter-bar', $content).replaceWith(self.make_manage_filter_bar());
                $folders.empty().append(self.make_manage_classifier_sections());
                self.bind_manage_filter_events();
                self.restore_manage_dirty_items();
                self.apply_manage_filters();
                $folders.scrollTop(scroll_top);
            }

            self.highlight_manage_added_item(added);
        }, function () {
            // The classifier saved, so leave the current list up rather than show a load error
        });
    },

    // Key for this.manage_dirty_feeds, built from the pill's full identity so the same
    // phrase in two folders, or global and in a folder, stays two separate edits.
    manage_item_key: function ($item) {
        return NEWSBLUR.classifier_add_utils.classifier_key({
            feed_id: $item.attr('data-feed-id'),
            type: $item.attr('data-type'),
            value: $item.attr('data-value'),
            scope: $item.attr('data-scope'),
            folder_name: $item.attr('data-folder-name'),
            is_regex: $item.attr('data-is-regex')
        });
    },

    // Rebuilt pills start from their saved scores, so re-check the ones the reader
    // changed but hasn't saved yet (tracked in this.manage_dirty_feeds).
    restore_manage_dirty_items: function () {
        var self = this;

        $('.NB-manage-classifier-item', this.$modal).each(function () {
            var $item = $(this);
            var changes = self.manage_dirty_feeds[$item.attr('data-feed-id')];
            var change = changes && changes[self.manage_item_key($item)];
            if (!change) return;

            var $classifier = $('.NB-classifier', $item);
            var score = change.current_score;

            $classifier.removeClass('NB-classifier-like NB-classifier-dislike NB-classifier-super-dislike')
                .addClass('NB-classifier-changed');
            $('.NB-classifier-input-like', $item).prop('checked', score > 0);
            $('.NB-classifier-input-dislike', $item).prop('checked', score === -1);
            $('.NB-classifier-input-super-dislike', $item).prop('checked', score <= -2);
            if (score > 0) {
                $classifier.addClass('NB-classifier-like');
            } else if (score <= -2) {
                $classifier.addClass('NB-classifier-super-dislike');
            } else if (score < 0) {
                $classifier.addClass('NB-classifier-dislike');
            }
        });

        this.update_manage_save_button();
    },

    // The add just saved this classifier's new score, so an older unsaved edit to the
    // same classifier must not come back on top of it and overwrite it on Save.
    forget_manage_dirty_item: function (added) {
        var changes = this.manage_dirty_feeds[added.feed_id];
        if (!changes) return;

        delete changes[NEWSBLUR.classifier_add_utils.classifier_key(added)];
        if (_.isEmpty(changes)) {
            delete this.manage_dirty_feeds[added.feed_id];
        }
    },

    highlight_manage_added_item: function (added) {
        var self = this;
        var added_key = NEWSBLUR.classifier_add_utils.classifier_key(added);
        var $item = $('.NB-manage-classifier-item', this.$modal).filter(function () {
            return self.manage_item_key($(this)) === added_key;
        }).first();

        if (!$item.length || !$item.is(':visible')) return;

        // No scrolling to the pill: the whole tab scrolls, and the add row has to stay
        // in view for the next entry. The "Added" status covers pills below the fold.
        $item.addClass('NB-manage-classifier-item-added');
        setTimeout(function () {
            $item.removeClass('NB-manage-classifier-item-added');
        }, 2000);
    },

    count_classifiers: function (sentiment_filter, type_filter, scope_filter, allowed_feed_ids, search_filter, feeds_matching_search, filter_feed) {
        // Count classifiers, optionally filtered by sentiment, type, scope, feed, and search
        var counts = {
            all: 0,
            likes: 0,
            dislikes: 0,
            hides: 0,
            title: 0,
            author: 0,
            tag: 0,
            text: 0,
            feed: 0,
            url: 0,
            prompt: 0,
            image_prompt: 0,
            hidden_text: 0,
            scope_all: 0,
            scope_feed: 0,
            scope_folder: 0,
            scope_global: 0
        };

        if (!this.all_classifiers_data || !this.all_classifiers_data.folders) {
            return counts;
        }
        var filter_folder_path = filter_feed && _.string.startsWith(filter_feed, 'river:') ?
            this.manage_filter_folder_path(filter_feed) : null;

        var countItems = function (items, type, feed_id) {
            _.each(items || [], function (item) {
                // Hide is the super dislike (score <= -2) and gets its own bucket, so
                // Likes + Dislikes + Hide add up to All in the sentiment filter. Hide Text
                // patterns hide text rather than score, so they count as Hide too.
                var is_hide = item.score <= -2 || type === 'hidden_text';
                var is_like = item.score > 0 && !is_hide;
                var is_dislike = item.score < 0 && !is_hide;
                var sentiment = is_like ? 'like' : (is_hide ? 'hide' : (is_dislike ? 'dislike' : 'neutral'));
                var item_scope = item.scope || 'feed';

                var sentiment_match = !sentiment_filter || sentiment_filter === 'all' || sentiment_filter === sentiment;
                var type_match = !type_filter || type_filter === 'all' || type_filter === type;
                var scope_match = !scope_filter || scope_filter === 'all' || scope_filter === item_scope;
                // Feed/folder filter: global bypasses, folder matches by folder name, feed matches by feed_id
                var feed_match;
                if (item_scope === 'global') {
                    feed_match = true;
                } else if (item_scope === 'folder') {
                    if (!filter_feed) {
                        feed_match = true;
                    } else if (_.string.startsWith(filter_feed, 'river:')) {
                        feed_match = filter_folder_path === '' || filter_folder_path === (item.folder_name || '');
                    } else {
                        feed_match = false;
                    }
                } else {
                    feed_match = !allowed_feed_ids || allowed_feed_ids[feed_id];
                }
                var search_match = !search_filter;
                if (!search_match) {
                    var value = '';
                    if (type === 'title') value = item.title || '';
                    else if (type === 'author') value = item.author || '';
                    else if (type === 'tag') value = item.tag || '';
                    else if (type === 'text' || type === 'hidden_text') value = item.text || '';
                    else if (type === 'feed') value = item.feed_title || '';
                    else if (type === 'url') value = item.url || '';
                    else if (type === 'prompt' || type === 'image_prompt') value = item.prompt || '';
                    value = value.toLowerCase();
                    search_match = value.indexOf(search_filter) !== -1 ||
                                   (feeds_matching_search && feeds_matching_search[feed_id]);
                }

                if (sentiment_match && type_match && scope_match && feed_match && search_match) {
                    counts.all++;
                    counts[type]++;
                    if (is_like) counts.likes++;
                    if (is_dislike) counts.dislikes++;
                    if (is_hide) counts.hides++;
                }
                // Scope counts: filtered by sentiment, type, feed, search (but NOT scope)
                if (sentiment_match && type_match && feed_match && search_match) {
                    counts.scope_all++;
                    counts['scope_' + item_scope]++;
                }
            });
        };

        // Count scoped classifiers (global/folder)
        if (this.all_classifiers_data.scoped_classifiers) {
            var scoped = this.all_classifiers_data.scoped_classifiers;
            countItems(scoped.titles, 'title', 0);
            countItems(scoped.authors, 'author', 0);
            countItems(scoped.tags, 'tag', 0);
            countItems(scoped.texts, 'text', 0);
            countItems(scoped.urls, 'url', 0);
            countItems(scoped.hidden_texts, 'hidden_text', 0);
        }

        // Count per-feed classifiers
        _.each(this.all_classifiers_data.folders, function (folder) {
            _.each(folder.feeds, function (feed) {
                var classifiers = feed.classifiers;
                if (classifiers) {
                    countItems(classifiers.titles, 'title', feed.feed_id);
                    countItems(classifiers.authors, 'author', feed.feed_id);
                    countItems(classifiers.tags, 'tag', feed.feed_id);
                    countItems(classifiers.texts, 'text', feed.feed_id);
                    countItems(classifiers.feeds, 'feed', feed.feed_id);
                    countItems(classifiers.urls, 'url', feed.feed_id);
                    countItems(classifiers.prompts, 'prompt', feed.feed_id);
                    countItems(classifiers.image_prompts, 'image_prompt', feed.feed_id);
                    countItems(classifiers.hidden_texts, 'hidden_text', feed.feed_id);
                }
            });
        });

        return counts;
    },

    get_filtered_counts: function () {
        // Get counts for display, respecting current filters
        var sentiment = this.manage_filter_sentiment;
        var type = this.manage_filter_types;
        var scope = this.manage_filter_scope;

        // Get allowed feed IDs from folder/site filter
        var allowed_feed_ids = null;
        if (this.manage_filter_feed) {
            allowed_feed_ids = this.get_feeds_in_filter(this.manage_filter_feed);
        }

        // Build feeds matching search (by title or address)
        var search_filter = this.manage_filter_search;
        var feeds_matching_search = {};
        if (search_filter && this.all_classifiers_data && this.all_classifiers_data.folders) {
            _.each(this.all_classifiers_data.folders, function (folder) {
                _.each(folder.feeds, function (feed) {
                    var feed_model = NEWSBLUR.assets.get_feed(feed.feed_id);
                    var feed_title = (feed.feed_title || '').toLowerCase();
                    var feed_address = feed_model ? (feed_model.get('feed_address') || '').toLowerCase() : '';
                    if (feed_title.indexOf(search_filter) !== -1 ||
                        feed_address.indexOf(search_filter) !== -1) {
                        feeds_matching_search[feed.feed_id] = true;
                    }
                });
            });
        }

        // For type buttons: filter by current sentiment, scope, feed, and search
        var type_counts = this.count_classifiers(sentiment, null, scope, allowed_feed_ids, search_filter, feeds_matching_search, this.manage_filter_feed);
        // For sentiment buttons: filter by current type, scope, feed, and search
        var sentiment_counts = this.count_classifiers(null, type, scope, allowed_feed_ids, search_filter, feeds_matching_search, this.manage_filter_feed);
        // For scope buttons: filter by current sentiment, type, feed, and search (NOT scope)
        var scope_counts = this.count_classifiers(sentiment, type, null, allowed_feed_ids, search_filter, feeds_matching_search, this.manage_filter_feed);

        return {
            // Sentiment control counts (filtered by type + scope)
            sentiment_all: sentiment_counts.all,
            sentiment_likes: sentiment_counts.likes,
            sentiment_dislikes: sentiment_counts.dislikes,
            sentiment_hides: sentiment_counts.hides,
            // Type control counts (filtered by sentiment + scope)
            type_all: type_counts.all,
            type_title: type_counts.title,
            type_author: type_counts.author,
            type_tag: type_counts.tag,
            type_text: type_counts.text,
            type_feed: type_counts.feed,
            type_url: type_counts.url,
            type_prompt: type_counts.prompt,
            type_image_prompt: type_counts.image_prompt,
            type_hidden_text: type_counts.hidden_text,
            // Scope control counts (filtered by sentiment + type)
            scope_all: scope_counts.scope_all,
            scope_feed: scope_counts.scope_feed,
            scope_folder: scope_counts.scope_folder,
            scope_global: scope_counts.scope_global
        };
    },

    update_filter_counts: function () {
        var counts = this.get_filtered_counts();
        var $modal = this.$modal;

        // Helper to update count and toggle zero-count class
        var updateCount = function (selector, count) {
            var $el = $(selector, $modal);
            $el.find('.NB-type-count').text(count);
            $el.toggleClass('NB-zero-count', count === 0);
        };

        // Update sentiment control counts
        updateCount('.NB-manage-filter-sentiment-all', counts.sentiment_all);
        updateCount('.NB-manage-filter-sentiment-like', counts.sentiment_likes);
        updateCount('.NB-manage-filter-sentiment-dislike', counts.sentiment_dislikes);
        updateCount('.NB-manage-filter-sentiment-hide', counts.sentiment_hides);

        // Update type control counts
        updateCount('.NB-manage-filter-type-all', counts.type_all);
        updateCount('.NB-manage-filter-type-title', counts.type_title);
        updateCount('.NB-manage-filter-type-author', counts.type_author);
        updateCount('.NB-manage-filter-type-tag', counts.type_tag);
        updateCount('.NB-manage-filter-type-text', counts.type_text);
        updateCount('.NB-manage-filter-type-feed', counts.type_feed);
        updateCount('.NB-manage-filter-type-url', counts.type_url);

        // Update scope control counts
        updateCount('.NB-manage-filter-scope-all', counts.scope_all);
        updateCount('.NB-manage-filter-scope-feed', counts.scope_feed);
        updateCount('.NB-manage-filter-scope-folder', counts.scope_folder);
        updateCount('.NB-manage-filter-scope-global', counts.scope_global);
    },

    make_manage_filter_bar: function () {
        // Count classifiers by type for displaying in the filter bar
        var counts = this.get_filtered_counts();

        // Build set of feed IDs that have classifiers from the loaded data
        var classifier_feed_ids = {};
        if (this.all_classifiers_data && this.all_classifiers_data.folders) {
            _.each(this.all_classifiers_data.folders, function (folder) {
                _.each(folder.feeds, function (feed) {
                    if (feed.feed_id) {
                        classifier_feed_ids[feed.feed_id] = true;
                    }
                });
            });
        }

        // Also include feeds from folders that have folder-scoped classifiers
        if (this.all_classifiers_data && this.all_classifiers_data.scoped_classifiers) {
            var scoped = this.all_classifiers_data.scoped_classifiers;
            var folder_names = {};
            var collect_folder_names = function (items) {
                _.each(items, function (item) {
                    if (item.scope === 'folder' && item.folder_name) {
                        folder_names[item.folder_name] = true;
                    }
                });
            };
            collect_folder_names(scoped.titles || []);
            collect_folder_names(scoped.authors || []);
            collect_folder_names(scoped.tags || []);
            collect_folder_names(scoped.texts || []);
            collect_folder_names(scoped.urls || []);

            _.each(folder_names, function (val, folder_name) {
                var folder = NEWSBLUR.assets.get_folder(folder_name);
                if (folder) {
                    _.each(folder.feed_ids_in_folder(), function (feed_id) {
                        classifier_feed_ids[feed_id] = true;
                    });
                }
            });
        }

        // Create the feed chooser dropdown, filtered to only feeds with classifiers
        var $feed_chooser = NEWSBLUR.utils.make_feed_chooser({
            include_folders: true,
            feed_id: this.manage_filter_feed,
            filter_feed_ids: classifier_feed_ids,
            skip_social: true,
            skip_searches: true,
            skip_starred: true
        });
        $feed_chooser.addClass('NB-manage-feed-chooser');

        // Remove the "All Folders & Sites" / Top Level from inside the Folders optgroup
        // (it gets added by make_folders but we want it only at the root level)
        $feed_chooser.find('optgroup option[value="river:"]').remove();

        // Add "All Folders & Sites" as first option at the root level
        if (!$feed_chooser.find('> option[value=""]').length) {
            $feed_chooser.prepend($.make('option', { value: '' }, gettext('All Folders & Sites')));
        }
        if (!this.manage_filter_feed) {
            $feed_chooser.val('');
        }

        // Scope filter SVG icons (matching the scope toggle icons from classifier pills)
        var scope_svg_feed = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 11a9 9 0 0 1 9 9"/><path d="M4 4a16 16 0 0 1 16 16"/><circle cx="5" cy="19" r="1"/></svg>';
        var scope_svg_folder = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/></svg>';
        var scope_svg_global = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/></svg>';

        var $scope_feed_icon = $.make('span', { className: 'NB-manage-scope-icon NB-manage-scope-icon-feed' });
        $scope_feed_icon.html(scope_svg_feed);
        var $scope_folder_icon = $.make('span', { className: 'NB-manage-scope-icon NB-manage-scope-icon-folder' });
        $scope_folder_icon.html(scope_svg_folder);
        var $scope_global_icon = $.make('span', { className: 'NB-manage-scope-icon NB-manage-scope-icon-global' });
        $scope_global_icon.html(scope_svg_global);

        return $.make('div', { className: 'NB-manage-filter-bar' }, [
            // Row 1: Feed/folder dropdown + search (full width)
            $.make('div', { className: 'NB-manage-filter-row NB-manage-filter-row-1' }, [
                $.make('div', { className: 'NB-manage-filter-group NB-manage-filter-feed' }, [
                    $feed_chooser
                ]),
                $.make('div', { className: 'NB-manage-filter-group NB-manage-filter-search' }, [
                    $.make('input', {
                        type: 'text',
                        className: 'NB-manage-search-input',
                        placeholder: gettext('Filter by site or classifier...'),
                        value: this.manage_filter_search
                    })
                ])
            ]),
            // Row 2: Sentiment (left) + Scope (right)
            $.make('div', { className: 'NB-manage-filter-row NB-manage-filter-row-2' }, [
                $.make('div', { className: 'NB-manage-filter-group NB-manage-filter-sentiment' }, [
                    $.make('ul', { className: 'segmented-control NB-manage-sentiment-control' }, [
                        $.make('li', {
                            className: 'NB-manage-filter-sentiment-all' + (this.manage_filter_sentiment === 'all' ? ' NB-active' : '') + (counts.sentiment_all === 0 ? ' NB-zero-count' : ''),
                            'data-sentiment': 'all'
                        }, [
                            $.make('span', { className: 'NB-type-label' }, gettext('All')),
                            $.make('span', { className: 'NB-type-count' }, counts.sentiment_all)
                        ]),
                        $.make('li', {
                            className: 'NB-manage-filter-sentiment-like' + (this.manage_filter_sentiment === 'like' ? ' NB-active' : '') + (counts.sentiment_likes === 0 ? ' NB-zero-count' : ''),
                            'data-sentiment': 'like'
                        }, [
                            $.make('span', { className: 'NB-manage-filter-icon NB-icon-like' }),
                            $.make('span', { className: 'NB-type-label' }, gettext('Likes')),
                            $.make('span', { className: 'NB-type-count' }, counts.sentiment_likes)
                        ]),
                        $.make('li', {
                            className: 'NB-manage-filter-sentiment-dislike' + (this.manage_filter_sentiment === 'dislike' ? ' NB-active' : '') + (counts.sentiment_dislikes === 0 ? ' NB-zero-count' : ''),
                            'data-sentiment': 'dislike'
                        }, [
                            $.make('span', { className: 'NB-manage-filter-icon NB-icon-dislike' }),
                            $.make('span', { className: 'NB-type-label' }, gettext('Dislikes')),
                            $.make('span', { className: 'NB-type-count' }, counts.sentiment_dislikes)
                        ]),
                        $.make('li', {
                            className: 'NB-manage-filter-sentiment-hide' + (this.manage_filter_sentiment === 'hide' ? ' NB-active' : '') + (counts.sentiment_hides === 0 ? ' NB-zero-count' : ''),
                            'data-sentiment': 'hide'
                        }, [
                            // Two stacked thumbs down, the same hide icon the Add form and filter banner use
                            $.make('span', { className: 'NB-manage-filter-icon NB-icon-hide' }, [
                                $.make('span', { className: 'NB-icon-hide-back' }),
                                $.make('span', { className: 'NB-icon-hide-front' })
                            ]),
                            $.make('span', { className: 'NB-type-label' }, gettext('Hide')),
                            $.make('span', { className: 'NB-type-count' }, counts.sentiment_hides)
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-manage-filter-group NB-manage-filter-scope' }, [
                    $.make('ul', { className: 'segmented-control NB-manage-scope-control' }, [
                        $.make('li', {
                            className: 'NB-manage-filter-scope-all' + (this.manage_filter_scope === 'all' ? ' NB-active' : '') + (counts.scope_all === 0 ? ' NB-zero-count' : ''),
                            'data-scope': 'all'
                        }, [
                            $.make('span', { className: 'NB-type-label' }, gettext('All')),
                            $.make('span', { className: 'NB-type-count' }, counts.scope_all)
                        ]),
                        $.make('li', {
                            className: 'NB-manage-filter-scope-feed' + (this.manage_filter_scope === 'feed' ? ' NB-active' : '') + (counts.scope_feed === 0 ? ' NB-zero-count' : ''),
                            'data-scope': 'feed'
                        }, [
                            $scope_feed_icon,
                            $.make('span', { className: 'NB-type-label' }, gettext('Per Site')),
                            $.make('span', { className: 'NB-type-count' }, counts.scope_feed)
                        ]),
                        $.make('li', {
                            className: 'NB-manage-filter-scope-folder' + (this.manage_filter_scope === 'folder' ? ' NB-active' : '') + (counts.scope_folder === 0 ? ' NB-zero-count' : ''),
                            'data-scope': 'folder'
                        }, [
                            $scope_folder_icon,
                            $.make('span', { className: 'NB-type-label' }, gettext('Per Folder')),
                            $.make('span', { className: 'NB-type-count' }, counts.scope_folder)
                        ]),
                        $.make('li', {
                            className: 'NB-manage-filter-scope-global' + (this.manage_filter_scope === 'global' ? ' NB-active' : '') + (counts.scope_global === 0 ? ' NB-zero-count' : ''),
                            'data-scope': 'global'
                        }, [
                            $scope_global_icon,
                            $.make('span', { className: 'NB-type-label' }, gettext('Global')),
                            $.make('span', { className: 'NB-type-count' }, counts.scope_global)
                        ])
                    ])
                ])
            ]),
            // Archive banner for scope filter (hidden by default)
            $.make('div', { className: 'NB-manage-scope-pro-banner' }, NEWSBLUR.utils.interpolate_nodes(
                gettext('Scoped classifiers are only available to %(plan)s subscribers.'),
                { plan: $.make('a', { href: '#', className: 'NB-manage-scope-pro-link' }, gettext('Premium Archive')) },
                function (text) { return $.make('span').text(text); }
            )),
            // Row 3: Type control (full width)
            $.make('div', { className: 'NB-manage-filter-row NB-manage-filter-row-3' }, [
                $.make('ul', { className: 'segmented-control NB-manage-types-control' }, [
                    $.make('li', {
                        className: 'NB-manage-filter-type-all' + (this.manage_filter_types === 'all' ? ' NB-active' : '') + (counts.type_all === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'all'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('All')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_all)
                    ]),
                    $.make('li', {
                        className: 'NB-manage-filter-type-title' + (this.manage_filter_types === 'title' ? ' NB-active' : '') + (counts.type_title === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'title'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('Title')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_title)
                    ]),
                    $.make('li', {
                        className: 'NB-manage-filter-type-author' + (this.manage_filter_types === 'author' ? ' NB-active' : '') + (counts.type_author === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'author'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('Author')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_author)
                    ]),
                    $.make('li', {
                        className: 'NB-manage-filter-type-tag' + (this.manage_filter_types === 'tag' ? ' NB-active' : '') + (counts.type_tag === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'tag'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('Tag')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_tag)
                    ]),
                    $.make('li', {
                        className: 'NB-manage-filter-type-text' + (this.manage_filter_types === 'text' ? ' NB-active' : '') + (counts.type_text === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'text'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('Text')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_text)
                    ]),
                    $.make('li', {
                        className: 'NB-manage-filter-type-feed' + (this.manage_filter_types === 'feed' ? ' NB-active' : '') + (counts.type_feed === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'feed'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('Site')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_feed)
                    ]),
                    $.make('li', {
                        className: 'NB-manage-filter-type-url' + (this.manage_filter_types === 'url' ? ' NB-active' : '') + (counts.type_url === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'url'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('URL')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_url)
                    ]),
                    $.make('li', {
                        className: 'NB-manage-filter-type-prompt' + (this.manage_filter_types === 'prompt' ? ' NB-active' : '') + (counts.type_prompt === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'prompt'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('Content Classifier')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_prompt)
                    ]),
                    $.make('li', {
                        className: 'NB-manage-filter-type-image_prompt' + (this.manage_filter_types === 'image_prompt' ? ' NB-active' : '') + (counts.type_image_prompt === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'image_prompt'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('Image Classifier')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_image_prompt)
                    ]),
                    $.make('li', {
                        className: 'NB-manage-filter-type-hidden_text' + (this.manage_filter_types === 'hidden_text' ? ' NB-active' : '') + (counts.type_hidden_text === 0 ? ' NB-zero-count' : ''),
                        'data-type': 'hidden_text'
                    }, [
                        $.make('span', { className: 'NB-type-label' }, gettext('Hide Text')),
                        $.make('span', { className: 'NB-type-count' }, counts.type_hidden_text)
                    ])
                ])
            ])
        ]);
    },

    apply_manage_filters: function () {
        var self = this;
        // Always query the DOM for the current modal to avoid stale references
        var $modal = $('.NB-modal-classifiers');
        var $items = $('.NB-manage-classifier-item', $modal);
        var visible_feeds = {};

        // Build a set of feed IDs that match the feed/folder filter
        var allowed_feed_ids = null;
        if (this.manage_filter_feed) {
            allowed_feed_ids = this.get_feeds_in_filter(this.manage_filter_feed);
        }

        // Build a set of feed IDs whose titles or addresses match the search
        // When a feed title/address matches, we show ALL classifiers under that feed
        var feeds_matching_search = {};
        if (this.manage_filter_search) {
            $('.NB-manage-feed', $modal).each(function () {
                var $feed = $(this);
                var feed_id = $feed.data('feed-id');
                var feed_title = $feed.find('.NB-manage-feed-title').text().toLowerCase();
                var feed = NEWSBLUR.assets.get_feed(feed_id);
                var feed_address = feed ? (feed.get('feed_address') || '').toLowerCase() : '';
                if (feed_title.indexOf(self.manage_filter_search) !== -1 ||
                    feed_address.indexOf(self.manage_filter_search) !== -1) {
                    feeds_matching_search[feed_id] = true;
                }
            });
        }

        $items.each(function () {
            var $item = $(this);
            var type = $item.data('type');
            var score = $item.data('score');
            var feed_id = $item.data('feed-id');
            var item_scope = $item.data('scope') || 'feed';
            var value = String($item.data('value') || '').toLowerCase();
            // Mirrors count_classifiers: hide is score <= -2 or a Hide Text pattern,
            // dislike is -1, like is positive
            var sentiment = type === 'hidden_text' || score <= -2 ? 'hide' : (score > 0 ? 'like' : 'dislike');

            var type_match = self.manage_filter_types === 'all' || self.manage_filter_types === type;
            var sentiment_match = self.manage_filter_sentiment === 'all' || self.manage_filter_sentiment === sentiment;
            var scope_match = self.manage_filter_scope === 'all' || self.manage_filter_scope === item_scope;
            // Feed/folder filter: global bypasses, folder matches by folder name, feed matches by feed_id
            var feed_match;
            if (item_scope === 'global') {
                feed_match = true;
            } else if (item_scope === 'folder') {
                if (!self.manage_filter_feed) {
                    feed_match = true;
                } else if (_.string.startsWith(self.manage_filter_feed, 'river:')) {
                    var filter_folder = self.manage_filter_folder_path(self.manage_filter_feed);
                    var item_folder = $item.data('folder-name') || '';
                    feed_match = filter_folder === '' || filter_folder === item_folder;
                } else {
                    feed_match = false;
                }
            } else {
                feed_match = !allowed_feed_ids || allowed_feed_ids[feed_id];
            }
            // Search matches if: no search, OR classifier value matches, OR parent feed title matches
            var search_match = !self.manage_filter_search ||
                               value.indexOf(self.manage_filter_search) !== -1 ||
                               feeds_matching_search[feed_id];

            if (type_match && sentiment_match && scope_match && feed_match && search_match) {
                $item.show();
                visible_feeds[feed_id] = true;
            } else {
                $item.hide();
            }
        });

        // Hide/show feeds based on whether they have visible items
        $('.NB-manage-feed', $modal).each(function () {
            var $feed = $(this);
            var feed_id = $feed.data('feed-id');

            if (visible_feeds[feed_id]) {
                $feed.show();
            } else {
                $feed.hide();
            }
        });

        // Hide/show folder-scoped classifier containers
        $('.NB-manage-folder-classifiers', $modal).each(function () {
            var $container = $(this);
            var has_visible = $container.find('.NB-manage-classifier-item').filter(function () {
                return $(this).css('display') !== 'none';
            }).length > 0;
            if (has_visible) {
                $container.show();
            } else {
                $container.hide();
            }
        });

        // Hide/show folders based on whether they have visible feeds or items
        $('.NB-manage-folder', $modal).each(function () {
            var $folder = $(this);

            // For the global scoped section, check visible classifier items directly
            if ($folder.hasClass('NB-manage-scoped-section')) {
                var has_visible_items = $folder.find('.NB-manage-classifier-item').filter(function () {
                    return $(this).css('display') !== 'none';
                }).length > 0;
                if (has_visible_items) {
                    $folder.show();
                } else {
                    $folder.hide();
                }
                return;
            }

            // Check for visible feeds OR visible folder-scoped classifiers
            var has_visible_feed = $folder.find('.NB-manage-feed').filter(function () {
                return $(this).css('display') !== 'none';
            }).length > 0;

            var has_visible_folder_classifier = $folder.find('.NB-manage-folder-classifiers .NB-manage-classifier-item').filter(function () {
                return $(this).css('display') !== 'none';
            }).length > 0;

            if (has_visible_feed || has_visible_folder_classifier) {
                $folder.show();
            } else {
                $folder.hide();
            }
        });

        // Update the filter badge counts dynamically
        this.update_filter_counts();
    },

    // A folder rule keeps its folder as the titles from the top level down ("Port and Shipping - Labor", as
    // feed.flat_folder_paths() and the server's all_classifiers write it, a team folder under the team's top folder
    // as the reader's feed list names it), and a folder filter names the folder by its title, so the filter is
    // compared by the same path. '' is the top level, which every folder rule is in.
    manage_filter_folder_path: function (filter_value) {
        var title = filter_value.replace('river:', '');
        if (title === '') return '';
        var folder = NEWSBLUR.assets.get_folder(title);
        return folder && folder.folder_path ? folder.folder_path().join(' - ') : title;
    },

    get_feeds_in_filter: function (filter_value) {
        var feed_ids = {};

        if (!filter_value) {
            return null; // No filter, allow all
        }

        // Check if it's a river (folder) or a specific feed
        if (_.string.startsWith(filter_value, 'river:')) {
            // It's a folder - get all feeds in this folder
            var folder_name = filter_value.replace('river:', '');
            if (folder_name === '') {
                return null; // Root folder = all feeds
            }
            var folder = NEWSBLUR.assets.get_folder(folder_name);
            if (folder) {
                var folder_feeds = folder.feed_ids_in_folder();
                _.each(folder_feeds, function (id) {
                    feed_ids[id] = true;
                });
            } else {
                return null; // Folder not found, show all
            }
        } else if (_.string.startsWith(filter_value, 'feed:')) {
            // It's a specific feed
            var feed_id = filter_value.replace('feed:', '');
            feed_ids[feed_id] = true;
        } else {
            // Try as a direct feed ID
            feed_ids[filter_value] = true;
        }

        return feed_ids;
    },

    make_feed_classifiers_for_manage: function (feed) {
        var self = this;
        var classifiers = feed.classifiers;
        var $classifiers_list = [];
        // A team site's rules (all_classifiers marks the site team) say who set each and the Focus rule they send.
        var team_of = function (c) {
            return feed.team ? { trained_by: c.trained_by, focus_rules: feed.focus_rule ? [feed.focus_rule] : null } : null;
        };

        // Titles
        _.each(classifiers.titles, function (c) {
            $classifiers_list.push(self.make_manage_classifier_item(feed.feed_id, 'title', c.title, c.score, c.scope, c.folder_name, c.is_regex, team_of(c)));
        });

        // Authors (includes both regular authors and author regex, distinguished by is_regex flag)
        _.each(classifiers.authors, function (c) {
            $classifiers_list.push(self.make_manage_classifier_item(feed.feed_id, 'author', c.author, c.score, c.scope, c.folder_name, c.is_regex, team_of(c)));
        });

        // Tags
        _.each(classifiers.tags, function (c) {
            $classifiers_list.push(self.make_manage_classifier_item(feed.feed_id, 'tag', c.tag, c.score, c.scope, c.folder_name, false, team_of(c)));
        });

        // Texts
        _.each(classifiers.texts, function (c) {
            $classifiers_list.push(self.make_manage_classifier_item(feed.feed_id, 'text', c.text, c.score, c.scope, c.folder_name, c.is_regex, team_of(c)));
        });

        // URLs (includes both regular URLs and URL regex, distinguished by is_regex flag)
        _.each(classifiers.urls, function (c) {
            $classifiers_list.push(self.make_manage_classifier_item(feed.feed_id, 'url', c.url, c.score, c.scope, c.folder_name, c.is_regex, team_of(c)));
        });

        // Feed-level classifier (publisher) - use feed_id as value, display feed_title
        _.each(classifiers.feeds, function (c) {
            var $item = self.make_manage_classifier_item(feed.feed_id, 'feed', feed.feed_id, c.score, undefined, undefined, false, team_of(c));
            // Update the value span (last direct child span of label) to show feed title
            $item.find('.NB-classifier label > span:last-child').text(feed.feed_title);
            $classifiers_list.push($item);
        });

        // AI Content prompts
        _.each(classifiers.prompts, function (c) {
            $classifiers_list.push(self.make_manage_classifier_item(feed.feed_id, 'prompt', c.prompt, c.score, c.scope, c.folder_name, false, team_of(c)));
        });

        // AI Image prompts
        _.each(classifiers.image_prompts, function (c) {
            $classifiers_list.push(self.make_manage_classifier_item(feed.feed_id, 'image_prompt', c.prompt, c.score, c.scope, c.folder_name, false, team_of(c)));
        });

        // Hide Text patterns (apps/analyzer/hidden_text.py)
        _.each(classifiers.hidden_texts, function (c) {
            $classifiers_list.push(self.make_manage_classifier_item(feed.feed_id, 'hidden_text', c.text, c.score, c.scope, c.folder_name, c.is_regex));
        });

        if (!$classifiers_list.length) return null;

        return $.make('div', { className: 'NB-manage-feed', 'data-feed-id': feed.feed_id }, [
            $.make('div', { className: 'NB-manage-feed-header' }, _.compact([
                $.favicon_el(feed.feed_id, {
                    image_class: 'NB-manage-feed-favicon feed_favicon'
                }),
                $.make('span', { className: 'NB-manage-feed-title' }, feed.feed_title),
                feed.team && $.make('span', { className: 'NB-manage-feed-team' }, [
                    this.make_team_badge(),
                    $.make('span', gettext('Team'))
                ])
            ])),
            $.make('div', { className: 'NB-manage-feed-classifiers NB-classifiers' }, $classifiers_list)
        ]);
    },

    // team, for a rule of the team's training (all_classifiers marks it team), carries who set it (trained_by) and
    // the Focus rules its stories send (focus_rules: its site's focus_rule, or a team folder rule's focus_places).
    make_manage_classifier_item: function (feed_id, type, value, score, scope, folder_name, is_regex, team) {
        var type_label = NEWSBLUR.ClassifierConstants.TYPE_LABELS[type] || (type.charAt(0).toUpperCase() + type.slice(1));

        var effective_scope = scope || 'feed';
        var has_filter_view = !is_regex &&
            _.contains(NEWSBLUR.ClassifierConstants.FILTER_TYPES, type);
        var set_by = team && NEWSBLUR.team_training.set_by(team.trained_by, NEWSBLUR.Globals.user_id);
        var $focus_mark = team && NEWSBLUR.team_training.marks_rule(score, effective_scope) &&
            this.make_team_focus_mark(team.focus_rules);

        // For feed-type classifiers, no scope controls (publisher is always feed-scoped)
        var $scope_badge;
        if (type === 'feed') {
            $scope_badge = null;
        } else {
            var $scope_toggles = $.make('span', { className: 'NB-classifier-scope-toggles' });
            var all_sites_caption = NEWSBLUR.team_training.all_sites_caption(!!team);
            _.each(NEWSBLUR.ClassifierConstants.SCOPE_ICON_DATA, function (icon) {
                var $toggle = $.make('span', {
                    className: 'NB-scope-toggle NB-scope-toggle-' + icon.key + (icon.key === effective_scope ? ' NB-active' : ''),
                    'data-tooltip': icon.title
                });
                if (icon.key === 'global' && all_sites_caption) $toggle.attr('data-tooltip-caption', all_sites_caption);
                $toggle.html(icon.svg);
                $toggle.data('scope', icon.key);
                $scope_toggles.append($toggle);
            });

            $scope_badge = $.make('span', { className: 'NB-classifier-scope-badge' }, [
                $scope_toggles
            ]);
        }

        var $type_label_el = $.make('span', { className: 'NB-classifier-type-badge' }, [
            $.make('span', { className: 'NB-classifier-type-label' }, type_label)
        ]);

        var $filter_view_button = has_filter_view && $.make('button', {
            type: 'button',
            className: 'NB-classifier-filter-view-btn',
            'aria-label': gettext('View matching stories'),
            'data-tooltip': gettext('View matching stories')
        }, NEWSBLUR.ClassifierConstants.MATCHING_STORIES_ICON);

        // Hide Text pills are on or off, like make_classifier's: no dislike, no notifications.
        var is_hidden_text = type === 'hidden_text';

        var $item = $.make('div', {
            className: 'NB-manage-classifier-item',
            'data-feed-id': feed_id,
            'data-type': type,
            'data-value': value,
            'data-score': score,
            'data-scope': effective_scope,
            'data-folder-name': folder_name || '',
            'data-is-regex': is_regex ? 'true' : 'false'
        }, [
            $.make('div', { className: 'NB-classifier NB-classifier-' + type + (is_regex ? ' NB-classifier-regex' : '') + (score > 0 ? ' NB-classifier-like' : (score <= -2 ? ' NB-classifier-super-dislike' : ' NB-classifier-dislike')) }, [
                $.make('input', { type: 'checkbox', className: 'NB-classifier-input-like', name: 'like_' + (is_regex ? type + '_regex' : type), value: value }),
                (!is_hidden_text && $.make('input', { type: 'checkbox', className: 'NB-classifier-input-dislike', name: 'dislike_' + (is_regex ? type + '_regex' : type), value: value })),
                (type !== 'feed' && !is_hidden_text && $.make('input', { type: 'checkbox', className: 'NB-classifier-input-super-dislike', name: 'super_dislike_' + (is_regex ? type + '_regex' : type), value: value })),
                $.make('div', { className: 'NB-classifier-icon-like' }),
                (!is_hidden_text && $.make('div', { className: 'NB-classifier-icon-dislike' }, [
                    $.make('div', { className: 'NB-classifier-icon-dislike-inner' })
                ])),
                (type !== 'feed' && !is_hidden_text && $.make('div', { className: 'NB-classifier-icon-super-dislike' })),
                $.make('label', [
                    $scope_badge,
                    (!is_hidden_text && this.make_notification_bell(type, value, effective_scope, folder_name, score, is_regex)),
                    (team && team.folder && this.make_team_badge(gettext('Team'))),
                    (type !== 'feed' ? $type_label_el : null),
                    (is_regex && $.make('span', { className: 'NB-classifier-regex-badge' }, 'REGEX')),
                    (type === 'feed' && $.favicon_el(feed_id)),
                    $.make('span', value)
                ])
            ]),
            $focus_mark,
            (set_by && $.make('span', { className: 'NB-classifier-set-by', dir: 'auto' }).text(set_by)),
            $filter_view_button
        ]);

        // Store scope data on the classifier element
        $('.NB-classifier', $item).data('scope', effective_scope);
        $('.NB-classifier', $item).data('folder-name', folder_name || '');
        $('.NB-classifier', $item).data('original-scope', effective_scope);
        $('.NB-classifier', $item).data('original-folder-name', folder_name || '');

        // Set initial checkbox state and store original state for change tracking
        var original_state = 'neutral';
        if (score > 0) {
            $('.NB-classifier-input-like', $item).prop('checked', true);
            original_state = 'like';
        } else if (score <= -2) {
            $('.NB-classifier-input-super-dislike', $item).prop('checked', true);
            original_state = 'super_dislike';
        } else if (score < 0) {
            $('.NB-classifier-input-dislike', $item).prop('checked', true);
            original_state = 'dislike';
        }
        $('.NB-classifier', $item).data('original-state', original_state);

        var self = this;
        // Bind scope toggle clicks (same behavior as story tab)
        if (type !== 'feed') {
            $('.NB-scope-toggle', $item).on('click', function (e) {
                e.stopPropagation();
                e.preventDefault();
                self.select_scope($(this), $item);
            });

            NEWSBLUR.ClassifierConstants.bind_tooltip($('.NB-scope-toggle', $item));
        }

        if ($filter_view_button) {
            // Finds this pill again when "Back to trainer" reopens the trainer
            $item.data('matching-view-key', this.manage_item_key($item));
        }

        // Closes the trainer modal so the banner view can replace it.
        $('.NB-classifier-filter-view-btn', $item).on('click', function (e) {
            e.stopPropagation();
            e.preventDefault();
            var $row_classifier = $('.NB-classifier', $item);
            var row_scope = $row_classifier.data('scope') || 'feed';
            var row_folder = $row_classifier.data('folder-name') || '';
            var trainer_snapshot = self.make_matching_view_snapshot($item);
            if ($.modal && $.modal.close) {
                $.modal.close();
            }
            _.defer(function () {
                var filter_options = NEWSBLUR.reader.classifier_filter_context_for_matching_view(
                    feed_id
                );
                filter_options.classifier_scope = row_scope;
                filter_options.classifier_folder_name = row_folder;
                filter_options.origin = 'trainer';
                filter_options.trainer_snapshot = trainer_snapshot;
                NEWSBLUR.reader.open_classifier_filter(type, value, filter_options);
            });
        });

        NEWSBLUR.ClassifierConstants.bind_tooltip($('.NB-classifier-filter-view-btn', $item));

        return $item;
    },

    change_manage_classifier: function ($item, opinion) {
        var $classifier = $('.NB-classifier', $item);
        var feed_id = $item.data('feed-id');
        var type = $item.data('type');
        var value = $item.data('value');
        var orig_score = $item.data('score');
        var scope = $item.data('scope') || 'feed';
        var folder_name = $item.data('folder-name') || '';
        var key = this.manage_item_key($item);

        this.change_classifier($classifier, opinion);

        // Determine current score based on checkbox state
        var current_score = 0;
        if ($('.NB-classifier-input-like', $item).is(':checked')) {
            current_score = 1;
        } else if ($('.NB-classifier-input-super-dislike', $item).is(':checked')) {
            current_score = -2;
        } else if ($('.NB-classifier-input-dislike', $item).is(':checked')) {
            current_score = -1;
        }

        // Track dirty state - only if different from original
        if (!this.manage_dirty_feeds[feed_id]) {
            this.manage_dirty_feeds[feed_id] = {};
        }

        if (current_score !== orig_score) {
            // Changed from original - add to dirty
            this.manage_dirty_feeds[feed_id][key] = {
                type: type,
                value: value,
                orig_score: orig_score,
                current_score: current_score,
                scope: scope,
                folder_name: folder_name,
                is_regex: $item.attr('data-is-regex') === 'true'
            };
        } else {
            // Reverted to original - remove from dirty
            delete this.manage_dirty_feeds[feed_id][key];
            // Clean up empty feed entries
            if (Object.keys(this.manage_dirty_feeds[feed_id]).length === 0) {
                delete this.manage_dirty_feeds[feed_id];
            }
        }

        this.update_manage_save_button();
    },

    update_manage_save_button: function () {
        var $save = $('.NB-manage-save', this.$modal);
        var $prompt = $('.NB-manage-prompt', this.$modal);
        var $saved = $('.NB-manage-saved-message', this.$modal);

        // Count total changes
        var total_changes = 0;
        _.each(this.manage_dirty_feeds, function (changes) {
            total_changes += Object.keys(changes).length;
        });

        if (total_changes > 0) {
            var label = this.get_save_button_text(total_changes);
            $save.text(label).removeClass('NB-disabled').show();
            $prompt.hide();
            $saved.hide();
        } else {
            $save.addClass('NB-disabled').hide();
            $prompt.show();
        }
    },

    save_manage_classifiers: function () {
        var self = this;
        var $save = $('.NB-manage-save', this.$modal);
        var $prompt = $('.NB-manage-prompt', this.$modal);
        var $saved_message = $('.NB-manage-saved-message', this.$modal);

        // Collect all changes by feed_id
        var feeds_to_save = Object.keys(this.manage_dirty_feeds);

        if (feeds_to_save.length === 0) {
            return;
        }

        $save.addClass('NB-disabled').text(gettext('Saving...'));

        // Separate scoped classifiers (feed_id=0, non-feed scope) from feed-level ones
        var classifiers_by_feed = {};
        var scoped_saves = [];

        _.each(feeds_to_save, function (feed_id) {
            var changes = self.manage_dirty_feeds[feed_id] || {};
            var feed_changes = {};
            _.each(changes, function (change, key) {
                if (change.scope && change.scope !== 'feed') {
                    // Scoped classifier — build individual save data
                    var name = NEWSBLUR.classifier_add_utils.opinion_name(
                        change.type, change.current_score, change.orig_score, change.is_regex);
                    var save_data = {
                        'feed_id': 0,
                        'scope': change.scope,
                        'folder_name': change.folder_name || ''
                    };
                    save_data[name] = change.value;
                    scoped_saves.push(save_data);
                } else {
                    feed_changes[key] = change;
                }
            });

            if (Object.keys(feed_changes).length > 0) {
                // Temporarily replace with only feed-level changes for serialization
                self.manage_dirty_feeds[feed_id] = feed_changes;
                classifiers_by_feed[feed_id] = self.serialize_manage_classifiers_for_feed(feed_id);
            }
        });

        var pending = (Object.keys(classifiers_by_feed).length > 0 ? 1 : 0) + scoped_saves.length;
        var on_complete = function () {
            pending--;
            if (pending > 0) return;

            // Update original scores to current scores for saved items
            var saved_changes = {};
            _.each(self.manage_dirty_feeds, function (changes) {
                _.extend(saved_changes, changes);
            });
            $('.NB-manage-classifier-item', self.$modal).each(function () {
                var change = saved_changes[self.manage_item_key($(this))];
                if (change) {
                    $(this).data('score', change.current_score);
                }
            });

            self.manage_dirty_feeds = {};

            // Hide save button, show both "Saved" message and prompt immediately
            $save.removeClass('NB-disabled').hide();
            $prompt.show();
            $saved_message.stop(true).css('opacity', 1).show();

            // After delay, just fade out "Saved" - prompt stays visible
            setTimeout(function () {
                $saved_message.fadeOut(500);
            }, 1500);

            // Refresh feeds without re-opening any specific feed
            NEWSBLUR.reader.force_feeds_refresh();
        };

        var on_error = function () {
            $save.removeClass('NB-disabled');
            self.update_manage_save_button();
        };

        // Save feed-level classifiers via bulk endpoint
        if (Object.keys(classifiers_by_feed).length > 0) {
            this.model.save_all_classifiers(classifiers_by_feed, on_complete, on_error);
        }

        // Save scoped classifiers individually with scope metadata
        _.each(scoped_saves, function (save_data) {
            self.model.save_classifier(save_data, on_complete);
        });
    },

    serialize_manage_classifiers_for_feed: function (feed_id) {
        var data = {};
        var changed_items = this.manage_dirty_feeds[feed_id] || {};

        // Serialize each changed item
        _.each(changed_items, function (change) {
            var value = change.value;
            var type = change.type;
            var name = NEWSBLUR.classifier_add_utils.opinion_name(
                type, change.current_score, change.orig_score, change.is_regex);

            // For feed-level classifiers, use feed_id as the value
            if (type === 'feed') {
                value = feed_id;
            }

            if (!data[name]) data[name] = [];
            if (data[name].indexOf(value) === -1) data[name].push(value);
        });

        return data;
    }

};

NEWSBLUR.ReaderClassifierStory.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderClassifierStory.prototype.constructor = NEWSBLUR.ReaderClassifierStory;
_.extend(NEWSBLUR.ReaderClassifierStory.prototype, classifier_prototype);

NEWSBLUR.ReaderClassifierFeed.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderClassifierFeed.prototype.constructor = NEWSBLUR.ReaderClassifierFeed;
_.extend(NEWSBLUR.ReaderClassifierFeed.prototype, classifier_prototype);

NEWSBLUR.ReaderClassifierTrainer.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderClassifierTrainer.prototype.constructor = NEWSBLUR.ReaderClassifierTrainer;
_.extend(NEWSBLUR.ReaderClassifierTrainer.prototype, classifier_prototype);
