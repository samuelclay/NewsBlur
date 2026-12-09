/**
 * NewsBlur Growth Prompts
 *
 * Strategic upgrade prompts for converting engaged free users to premium.
 * Shows once per user, ever. Triggers:
 * - After adding a feed (when user has 5+ feeds)
 * - After reading 20 stories in a session
 *
 * Apart from those, the organize prompt invites every reader with 20+ sites they haven't muted, on
 * any plan, to have their sites organized in the Organize sites dialog's Reorganize with AI tab
 * (reader_organizer_ai.js). It shows once, on load, under a preference of its own, to the share of
 * readers the server's rollout lets in, and reports whether it was shown, clicked or dismissed.
 */

NEWSBLUR.ReaderGrowthPrompts = function() {
    this.init();
};

NEWSBLUR.ReaderGrowthPrompts.prototype = {

    SESSION_STORY_THRESHOLD: 20,  // Stories read before showing milestone prompt
    MIN_FEEDS_FOR_PROMPT: 5,  // Minimum feeds before showing feed_added prompt
    MIN_FEEDS_FOR_ORGANIZE: 20,  // Sites a reader follows, muted ones left out, before the organize prompt shows
    ORGANIZE_PREFERENCE: 'growth_prompt_organize_shown',  // When the organize prompt was shown or made moot

    init: function() {
        this.session_stories_read = 0;
        this.prompt_shown_this_session = false;
    },

    // Check if test mode is enabled (bypasses premium check and cooldowns)
    // Supports: ?test=growth, ?test=growth1 (feed_added), ?test=growth2 (stories_read),
    // ?test=growth3 (organize)
    is_test_mode: function() {
        var test_param = $.getQueryString('test');
        return test_param && test_param.indexOf('growth') === 0;
    },

    // Get specific test prompt type from URL
    get_test_prompt_type: function() {
        var test_param = $.getQueryString('test');
        if (test_param === 'growth1') return 'feed_added';
        if (test_param === 'growth2') return 'stories_read';
        if (test_param === 'growth3') return 'organize';
        return null;
    },

    // Check if user is eligible for any growth prompt
    should_show_prompt: function() {
        if (this.is_test_mode()) {
            return true;
        }

        // Only target free users
        if (NEWSBLUR.Globals.is_premium) return false;
        if (!NEWSBLUR.Globals.is_authenticated) return false;

        return true;
    },

    // Get user's feed count
    get_feed_count: function() {
        return NEWSBLUR.assets.feeds.size();
    },

    // Sites the reader follows, muted ones left out, which decides who the organize prompt reaches,
    // as prompt_due in apps/reorganize/rollout.py decides it for the iOS and Android apps.
    get_active_feed_count: function() {
        return NEWSBLUR.assets.feeds.active().length;
    },

    // Check if a prompt was ever shown (only show once per user)
    was_prompt_shown_ever: function() {
        // Test mode bypasses this check
        if (this.is_test_mode()) return false;

        var last_shown = NEWSBLUR.assets.preference('growth_prompt_last_shown');
        return !!last_shown;
    },

    // Record that a prompt was shown (global timestamp)
    record_prompt_shown: function() {
        NEWSBLUR.assets.preference('growth_prompt_last_shown', Date.now());
        this.prompt_shown_this_session = true;
    },

    // Increment session stories read counter
    increment_stories_read: function() {
        if (!this.should_show_prompt()) return;

        this.session_stories_read++;

        // Check if we should show milestone prompt
        if (this.session_stories_read === this.SESSION_STORY_THRESHOLD) {
            this.maybe_show_milestone_prompt();
        }
    },

    // ============================================
    // PROMPT: Milestone prompt (after adding feed or reading stories)
    // ============================================

    // Call this when user adds a feed (only shows at 5+ feeds)
    on_feed_added: function() {
        if (!this.should_show_prompt()) return false;
        if (this.was_prompt_shown_ever()) return false;
        if (this.prompt_shown_this_session) return false;

        // Only show after user has committed with 5+ feeds
        if (this.get_feed_count() < this.MIN_FEEDS_FOR_PROMPT) return false;

        this.show_milestone_prompt('feed_added');
        return true;
    },

    // ============================================
    // PROMPT: Milestone (after reading N stories)
    // ============================================

    maybe_show_milestone_prompt: function() {
        if (!this.should_show_prompt()) return false;
        if (this.was_prompt_shown_ever()) return false;
        if (this.prompt_shown_this_session) return false;

        this.show_milestone_prompt('stories_read');
        return true;
    },

    show_milestone_prompt: function(trigger) {
        var self = this;
        trigger = trigger || 'stories_read';

        // Timeless copy based on trigger
        var title, subtitle;
        if (trigger === 'feed_added') {
            var feed_count = this.get_feed_count();
            title = gettext("Upgrade your reading");
            subtitle = interpolate(ngettext("You follow %(count)s site. Premium makes all of them better.", "You follow %(count)s sites. Premium makes all of them better.", feed_count), {count: feed_count}, true);
        } else {
            title = gettext("Get more from NewsBlur");
            subtitle = gettext("Faster updates. Full-text search. Read by folder.");
        }

        var $prompt = $.make('div', { className: 'NB-growth-prompt NB-growth-prompt-milestone NB-growth-prompt-entering' }, [
            // Full-bleed header with animation
            $.make('div', { className: 'NB-growth-prompt-header' }, [
                $.make('button', { type: 'button', className: 'NB-growth-prompt-close', 'aria-label': gettext('Close') }, '×'),
                $.make('div', { className: 'NB-growth-prompt-particles' }, [
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' })
                ]),
                $.make('div', { className: 'NB-growth-prompt-icon' }, [
                    $.make('div', { className: 'NB-growth-prompt-icon-wrapper' }, [
                        $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + '/img/icons/nouns/growth-star.svg' })
                    ])
                ])
            ]),
            $.make('div', { className: 'NB-growth-prompt-content' }, [
                $.make('div', { className: 'NB-growth-prompt-title' }, title),
                $.make('div', { className: 'NB-growth-prompt-body' }, subtitle),
                $.make('div', { className: 'NB-growth-prompt-features' }, [
                    $.make('div', { className: 'NB-growth-prompt-feature' }, [
                        $.make('div', { className: 'NB-growth-prompt-feature-icon' }),
                        $.make('span', gettext('Read stories by folder'))
                    ]),
                    $.make('div', { className: 'NB-growth-prompt-feature' }, [
                        $.make('div', { className: 'NB-growth-prompt-feature-icon' }),
                        $.make('span', gettext('Full-text search across all stories'))
                    ]),
                    $.make('div', { className: 'NB-growth-prompt-feature' }, [
                        $.make('div', { className: 'NB-growth-prompt-feature-icon' }),
                        $.make('span', gettext('5× faster feed updates'))
                    ])
                ]),
                $.make('div', { className: 'NB-growth-prompt-actions' }, [
                    $.make('button', { type: 'button', className: 'NB-growth-prompt-cta' }, gettext('Go Premium — $36/year')),
                    $.make('button', { type: 'button', className: 'NB-growth-prompt-dismiss' }, gettext('Maybe later'))
                ])
            ])
        ]);

        $prompt.find('.NB-growth-prompt-cta').click(function() {
            NEWSBLUR.reader.open_premium_upgrade_modal();
            self.close_prompt($prompt);
        });

        $prompt.find('.NB-growth-prompt-close, .NB-growth-prompt-dismiss').click(function() {
            self.close_prompt($prompt);
        });

        this.show_prompt($prompt);
        this.record_prompt_shown();
    },

    // ============================================
    // PROMPT: Feature Gate (when hitting premium feature)
    // ============================================

    show_feature_gate_prompt: function(feature_name, feature_description) {
        var self = this;

        var $prompt = $.make('div', { className: 'NB-growth-prompt NB-growth-prompt-feature-gate NB-growth-prompt-entering' }, [
            $.make('div', { className: 'NB-growth-prompt-header' }, [
                $.make('button', { type: 'button', className: 'NB-growth-prompt-close', 'aria-label': gettext('Close') }, '×'),
                $.make('div', { className: 'NB-growth-prompt-particles' }, [
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' })
                ]),
                $.make('div', { className: 'NB-growth-prompt-icon' }, [
                    $.make('div', { className: 'NB-growth-prompt-icon-wrapper' }, [
                        $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + '/img/icons/nouns/growth-rocket.svg' })
                    ])
                ])
            ]),
            $.make('div', { className: 'NB-growth-prompt-content' }, [
                $.make('div', { className: 'NB-growth-prompt-title' }, interpolate(gettext("%(value_1)s is Premium"), {value_1: feature_name}, true)),
                $.make('div', { className: 'NB-growth-prompt-body' },
                    interpolate(gettext("%(value_1)s Unlock this and all premium features."), {value_1: feature_description}, true)
                ),
                $.make('div', { className: 'NB-growth-prompt-actions' }, [
                    $.make('button', { type: 'button', className: 'NB-growth-prompt-cta' }, gettext('Unlock for $36/year')),
                    $.make('button', { type: 'button', className: 'NB-growth-prompt-dismiss' }, gettext('Not now'))
                ])
            ])
        ]);

        $prompt.find('.NB-growth-prompt-cta').click(function() {
            NEWSBLUR.reader.open_premium_upgrade_modal();
            self.close_prompt($prompt);
        });

        $prompt.find('.NB-growth-prompt-close, .NB-growth-prompt-dismiss').click(function() {
            self.close_prompt($prompt);
        });

        this.show_prompt($prompt);
    },

    // ============================================
    // PROMPT: Organize (Reorganize with AI in the Organize sites dialog)
    // ============================================

    // Waits for any dialog open at load to close, then shows the organize prompt if it is still due.
    // Another growth prompt on screen or shown in this page leaves it for a later load.
    schedule_organize_prompt: function() {
        if (this.organize_scheduled || !this.organize_prompt_due()) return;
        this.organize_scheduled = true;
        var self = this;
        var attempt_show = function() {
            if (!self.organize_prompt_due() || $('.NB-growth-prompt').length) return;
            if (self.dialog_open()) {
                setTimeout(attempt_show, 1000);
                return;
            }
            self.show_organize_prompt();
        };
        setTimeout(attempt_show, 500);
    },

    // Every signed-in reader on any plan, with MIN_FEEDS_FOR_ORGANIZE or more sites they haven't muted,
    // once, as the rollout reaches them (in_organize_rollout). ?test=growth3 shows it whatever the
    // plan, the count, the rollout or the preference.
    organize_prompt_due: function() {
        if (this.get_test_prompt_type() === 'organize') return true;
        if (!NEWSBLUR.Globals.is_authenticated) return false;
        if (!this.in_organize_rollout()) return false;
        if (NEWSBLUR.assets.preference(this.ORGANIZE_PREFERENCE)) return false;
        if (this.prompt_shown_this_session) return false;
        return this.get_active_feed_count() >= this.MIN_FEEDS_FOR_ORGANIZE;
    },

    // The prompt reaches readers a share at a time: NEWSBLUR.Globals.organize_prompt_percent is the
    // share the server lets in today, 0 to 100, and a reader is in when the last two digits of their
    // id fall under it. Without a number there nobody is. A reader left out today isn't marked as
    // shown, so a later day's share brings them in.
    in_organize_rollout: function() {
        var percent = NEWSBLUR.Globals.organize_prompt_percent;
        if (typeof percent !== 'number' || !isFinite(percent)) return false;
        return NEWSBLUR.Globals.user_id % 100 < percent;
    },

    // What became of the prompt, for the rollout's counts (reorganize_prompt_event in
    // common/assetmodel.js). Nothing is sent while a growth prompt is being tested.
    send_organize_event: function(event) {
        if (this.is_test_mode()) return;
        NEWSBLUR.assets.reorganize_prompt_event(event);
    },

    // A dialog is open, or still closing (jquery.simplemodal keeps its container until it is gone).
    dialog_open: function() {
        return $('#simplemodal-container').length > 0 || $('.simplemodal-overlay').length > 0;
    },

    show_organize_prompt: function() {
        var self = this;
        var feed_count = this.get_feed_count();

        var $prompt = $.make('div', { className: 'NB-growth-prompt NB-growth-prompt-organize NB-growth-prompt-entering' }, [
            $.make('div', { className: 'NB-growth-prompt-header' }, [
                $.make('button', { type: 'button', className: 'NB-growth-prompt-close', 'aria-label': gettext('Close') }, '×'),
                $.make('div', { className: 'NB-growth-prompt-particles' }, [
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' })
                ]),
                $.make('div', { className: 'NB-growth-prompt-icon' }, [
                    $.make('div', { className: 'NB-growth-prompt-icon-wrapper' }, [
                        // The Organize sites dialog's own icon (reader.css .NB-modal-organizer .NB-modal-title .NB-icon)
                        $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + '/img/icons/nouns/dialog-organize.svg' })
                    ])
                ])
            ]),
            $.make('div', { className: 'NB-growth-prompt-content' }, [
                $.make('div', { className: 'NB-growth-prompt-title' }, gettext("Let NewsBlur organize your sites")),
                $.make('div', { className: 'NB-growth-prompt-body' }, interpolate(ngettext(
                    "Get a proposed set of folders for your %(count)s site, then approve or reject each change.",
                    "Get a proposed set of folders for your %(count)s sites, then approve or reject each change.",
                    feed_count), { count: Inflector.commas(feed_count) }, true)),
                $.make('div', { className: 'NB-growth-prompt-actions' }, [
                    $.make('button', { type: 'button', className: 'NB-growth-prompt-cta' }, gettext('See a proposal')),
                    $.make('button', { type: 'button', className: 'NB-growth-prompt-dismiss' }, gettext('Maybe later'))
                ])
            ])
        ]);

        $prompt.find('.NB-growth-prompt-cta').click(function() {
            self.send_organize_event('clicked');
            $.modal.close(function() {
                NEWSBLUR.reader.open_organizer_modal({ tab: 'ai' });
            });
            self.close_prompt($prompt);
        });

        $prompt.find('.NB-growth-prompt-close, .NB-growth-prompt-dismiss').click(function() {
            self.send_organize_event('dismissed');
            self.close_prompt($prompt);
        });

        if (this.show_prompt($prompt)) {
            this.record_organize_seen();
            this.send_organize_event('shown');
        }
    },

    // Saved once the prompt is on screen, or once the reader opens the Organize sites dialog's
    // Reorganize with AI tab (reader_organizer_ai.js open), which also takes the prompt away if it
    // is up. Nothing is saved while a growth prompt is being tested.
    record_organize_seen: function() {
        var $prompt = $('.NB-growth-prompt-organize').not('.NB-growth-prompt-exiting');
        if ($prompt.length && $('#simplemodal-container').length) this.close_prompt($prompt);
        if (this.is_test_mode() || NEWSBLUR.assets.preference(this.ORGANIZE_PREFERENCE)) return;
        NEWSBLUR.assets.preference(this.ORGANIZE_PREFERENCE, Date.now());
    },

    // ============================================
    // Common prompt display/hide methods
    // ============================================

    show_prompt: function($prompt) {
        // Don't show growth prompt if feedchooser or premium upgrade modal is open
        if ($('.NB-modal-feedchooser').length > 0 || $('.NB-modal-premium-upgrade').length > 0) {
            return false;
        }

        // Remove any existing prompts
        $('.NB-growth-prompt').remove();

        // Enter and Space press the focused button by the browser's own means. The reader's Enter and
        // Space shortcuts (handle_keystrokes in reader.js) listen on the document and cancel that, and
        // would open or scroll a story behind the prompt, so the keys stop here, as they do in the
        // Organize sites dialog (handle_keydown in reader_organizer_ai.js).
        $prompt.on('keydown', 'button', function(e) {
            if (e.which == 13 || e.which == 32) e.stopPropagation();
        });

        // Add to body - animation handled by CSS class
        $('body').append($prompt);
        return true;
    },

    close_prompt: function($prompt) {
        $prompt.removeClass('NB-growth-prompt-entering').addClass('NB-growth-prompt-exiting');

        setTimeout(function() {
            $prompt.remove();
        }, 250);
    },

    // ============================================
    // Trigger checks on various user actions
    // ============================================

    // Called after initial feed load - auto-show in test mode
    check_on_load: function() {
        // In test mode with specific prompt type, auto-show it
        var test_type = this.get_test_prompt_type();
        if (test_type === 'organize') {
            this.schedule_organize_prompt();
            return;
        }
        if (test_type) {
            var self = this;
            // Wait for any modal to close before showing growth prompt
            var attempt_show = function() {
                if ($('.NB-modal-feedchooser').length > 0 || $('.NB-modal-premium-upgrade').length > 0) {
                    // Modal is open, wait and try again
                    setTimeout(attempt_show, 500);
                    return;
                }
                self.show_milestone_prompt(test_type);
            };
            setTimeout(attempt_show, 500);
            return;
        }

        // Normal mode: prompts triggered by user actions only:
        // - on_feed_added(): after adding a feed
        // - maybe_show_milestone_prompt(): after reading 20 stories
        // Only shown once per user, ever
        // The organize prompt is the one shown on load (schedule_organize_prompt).
        this.schedule_organize_prompt();
    }
};

// Initialize globally
NEWSBLUR.growth_prompts = new NEWSBLUR.ReaderGrowthPrompts();
