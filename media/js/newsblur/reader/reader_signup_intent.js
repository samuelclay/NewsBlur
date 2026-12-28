/**
 * reader_signup_intent.js: the reader opens what a new account signed up for.
 *
 * Every public page's "Try NewsBlur free" button carries the page's intent through signup
 * (apps/static/acquisition.py), and the new account keeps it as the `signup_intent` preference.
 * On the account's first load, reader.js open_dialog_after_feeds_loaded hands over to
 * handle_load below, which opens that feature with a short note (the growth prompt card from
 * reader_growth_prompts.js, styled as .NB-growth-prompt-welcome in growth_prompts.css) and clears
 * the preference. The usual intro waits while the note is up and opens from its "Continue
 * setting up" button. A feature that is outside the account's plan opens all the same, and its
 * own gate explains the plan.
 *
 * A feature that works on stories waits until the account has sites: until then the note says to
 * add a few sites first, the preference is kept, and the intro opens as usual.
 *
 * ?test=intent_<name> (for example ?test=intent_web_feeds) runs an intent on any account without
 * reading or clearing the preference.
 */

NEWSBLUR.SignupIntent = {

    PREFERENCE: 'signup_intent',
    TEST_PREFIX: 'intent_',

    // State for this page load only.
    flags: {
        // The intent ran: its feature opened, and the preference was cleared.
        ran: false,
        // The note's ×, Got it or Escape closed it, so the first run dialogs wait for the next load.
        held: false,
        // The intent's feature is drawing and its note is about to show.
        note_pending: false,
        // The premium dialog an intent opened is still up, and the first run dialogs wait for it.
        premium_open: false,
        // The "add sites first" note was shown, which happens at most once a page load.
        sites_first_shown: false
    },

    $note: null,

    // ===========
    // = Intents =
    // ===========

    // One entry for each intent in apps/static/acquisition.py SIGNUP_INTENTS. `name` is the
    // feature as its public page's sidebar labels it (apps/static/manual.py intent_label), which
    // is the name the sign-up form promises (templates/reader/welcome.xhtml). `icon` is the page's
    // icon in media/img/icons/nouns/. `needs_sites` features work on the stories from the
    // account's sites. `open` opens the feature, and `body` is the note's text, written from what
    // the feature shows and from its page in templates/static/. An intent without a body opens
    // with no note.
    intents: function () {
        var reader = NEWSBLUR.reader;
        var self = this;
        var open_premium = function () {
            reader.open_premium_upgrade_modal();
        };
        var open_river = function () {
            reader.open_river_stories();
        };

        return {
            web_feeds: {
                name: gettext("Web Feeds"),
                icon: 'web-feed',
                open: function () { reader.open_add_site({ tab: 'web-feed' }); },
                body: function () {
                    return gettext("Paste any website's address and NewsBlur finds the stories on the page, even when the site has no RSS feed. Pick the list you want and subscribe.");
                }
            },
            reddit_x: {
                name: gettext("Reddit & X Feeds"),
                icon: 'global-shares',
                open: function () { reader.open_add_site({ tab: 'reddit' }); },
                body: function () {
                    return gettext("Search or browse subreddits here, or click the + at the bottom of the sidebar and paste any Reddit address. X profiles work the same way once usage billing is on in Account, under Usage credits.");
                }
            },
            youtube: {
                name: gettext("YouTube Channels"),
                icon: 'youtube',
                open: function () { reader.open_add_site({ tab: 'youtube' }); },
                body: function () {
                    return gettext("Search for a channel or browse by category, and click Try to see its latest videos before you subscribe. To follow a channel you already know, click the + at the bottom of the sidebar and paste its address.");
                }
            },
            newsletters: {
                name: gettext("Email Newsletters"),
                icon: 'email',
                open: function () { reader.open_newsletters_modal(); },
                body: function () {
                    return gettext("This is your own NewsBlur email address. Subscribe to newsletters with it or forward them to it, and each sender shows up as a feed.");
                }
            },
            discover: {
                name: gettext("Discover & Describe"),
                icon: 'discover',
                open: function () { reader.open_add_site({ tab: 'search' }); },
                body: function () {
                    return gettext("Search for sites by name or topic, or open a tab to browse popular sites, YouTube, Reddit, newsletters and podcasts. In the Describe tab, write what you want to read and NewsBlur finds the feeds.");
                }
            },
            // The Manage menu's "Import or upload sites" (reader.js .NB-menu-manage-import), the
            // intro's upload page, which already says to upload an OPML file, so there is no note.
            'import': {
                name: gettext("Import & Export"),
                icon: 'dialog-import',
                open: function () { reader.open_intro_modal({ page_number: 2, force_import: true }); }
            },
            premium: { premium: true, open: open_premium },
            premium_archive: { premium: true, open: open_premium },
            premium_pro: { premium: true, open: open_premium },
            apps: {
                name: gettext("Native Apps"),
                icon: 'dialog-goodies',
                open: function () { reader.open_goodies_modal(); },
                body: function () {
                    return gettext("The NewsBlur apps for iPhone, iPad, Mac and Android are on these tabs, with other apps that sync with NewsBlur. Sign in to any of them with this account and your sites stay in sync.");
                }
            },
            // The Features & Tips dialog (reader_features.js) carries the MCP server's address and
            // setup command and the CLI's install steps.
            mcp: {
                name: gettext("MCP Server"),
                icon: 'mcp-agent',
                open: function () { reader.open_features_modal({ feature_id: 'mcp' }); },
                body: function () {
                    return gettext("Connect an AI agent to your account through NewsBlur's hosted MCP server. The command to add it and what your agent can do are listed here.");
                }
            },
            cli: {
                name: gettext("CLI Tool"),
                icon: 'cli-terminal',
                open: function () { reader.open_features_modal({ feature_id: 'cli' }); },
                body: function () {
                    return gettext("The CLI reads, searches and manages your feeds from the terminal. The steps to install it and sign in are listed here.");
                }
            },
            // The public Integrations page leads with the reading apps that sync with NewsBlur,
            // which the Goodies dialog lists for every platform.
            integrations: {
                name: gettext("Integrations"),
                icon: 'link',
                open: function () { reader.open_goodies_modal(); },
                body: function () {
                    return gettext("Unread, NetNewsWire, ReadKit and the other apps that sync with NewsBlur are listed on these tabs. The MCP Server and the CLI Tool are in Features & Tips, under the gear at the bottom of the sidebar.");
                }
            },
            training: {
                name: gettext("Intelligence Training"),
                icon: 'train',
                needs_sites: true,
                open: function () { reader.open_trainer_modal(); },
                body: function () {
                    return gettext("Like, Dislike or Hide authors, tags, title words and sites, and NewsBlur sorts every new story for you. Liked stories turn green and show in Focus.");
                }
            },
            briefing: {
                name: gettext("Daily Briefing"),
                icon: 'briefing',
                needs_sites: true,
                open: function () { reader.open_daily_briefing(); },
                body: function () {
                    return gettext("Daily Briefing picks the stories that matter to you from your sites and writes a summary in sections you choose. Click Generate Briefing for your first one.");
                }
            },
            reorganize: {
                name: gettext("Reorganize with AI"),
                icon: 'dialog-organize',
                needs_sites: true,
                open: function () { reader.open_organizer_modal({ tab: 'ai' }); },
                body: function () {
                    return gettext("Get a proposed set of folders for your sites, then approve or reject each change. Nothing changes until you press Apply.");
                }
            },
            // The story buttons sit in a row at the end of each story (story_detail_view.js
            // sideoptions_template).
            ask_ai: {
                name: gettext("Ask AI"),
                icon: 'prompt',
                needs_sites: true,
                open: open_river,
                body: function () {
                    return gettext("Open a story and click Ask AI in the row of buttons at the end of it to get a summary or ask your own question.");
                }
            },
            listen: {
                name: gettext("Listen & Podcasts"),
                icon: 'listen',
                needs_sites: true,
                open: open_river,
                body: function () {
                    return gettext("Open a story and click Listen in the row of buttons at the end of it, or press y, and NewsBlur reads it to you.");
                }
            },
            saved: {
                name: gettext("Saved Stories & Tags"),
                icon: 'tag',
                needs_sites: true,
                open: open_river,
                body: function () {
                    return gettext("Open a story and click Save in the row of buttons at the end of it, or press s, to keep it in Saved Stories with your own tags.");
                }
            },
            search: {
                name: gettext("Full-Text Search"),
                icon: 'search',
                needs_sites: true,
                open: open_river,
                body: function () {
                    return gettext("Click the magnifying glass above your stories, or press /, to search their titles, text, authors and tags.");
                }
            },
            // The story list's options menu (story_titles_header_view.js .NB-feedbar-options) is
            // labelled with its current settings, such as "Unread · Newest", so the note reads
            // that label from the page.
            archive: {
                name: gettext("Story Archive"),
                icon: 'archive',
                needs_sites: true,
                open: open_river,
                body: function () {
                    return interpolate(gettext("Open the %(menu)s menu above your stories and use Filter by date range to read the stories from any stretch of time."), { menu: self.story_options_label() }, true);
                }
            },
            clustering: {
                name: gettext("Story Clustering"),
                icon: 'stack',
                needs_sites: true,
                open: open_river,
                body: function () {
                    return interpolate(gettext("When several of your sites publish the same story, it shows once with the other versions listed under it. Story clustering in the %(menu)s menu above your stories changes that."), { menu: self.story_options_label() }, true);
                }
            }
        };
    },

    // =============
    // = Page load =
    // =============

    // Called from reader.js open_dialog_after_feeds_loaded, which runs as feeds load and again
    // after the intro and other first run dialogs close. Returns true when the call should stop
    // there, so the intro and the other first run dialogs don't open over the note.
    handle_load: function (options) {
        if (!NEWSBLUR.Globals.is_authenticated) return false;
        if (this.flags.held || this.flags.note_pending || this.flags.premium_open || this.note_holds_load()) {
            return true;
        }
        if (this.flags.ran) return false;

        var name = this.requested_intent();
        if (!name) return false;
        var intent = this.intents()[name];
        if (!intent) {
            this.clear_preference();
            return false;
        }
        // A dialog that opened first, such as the intro still adding sites, keeps the screen. A
        // later call, once it closes, runs the intent.
        if (this.dialog_open()) return false;

        if (intent.needs_sites && !this.has_sites()) {
            if (!this.flags.sites_first_shown) {
                this.flags.sites_first_shown = true;
                this.show_note(intent, { sites_first: true });
            }
            return false;
        }

        this.run(intent);
        return true;
    },

    // The ?test=intent_<name> knob, or else the account's preference.
    requested_intent: function () {
        var test_name = this.test_intent_name();
        if (test_name) return test_name;
        // Another ?test= or ?next= value is opening something of its own.
        if ($.getQueryString('test') || $.getQueryString('next')) return null;
        return NEWSBLUR.assets.preference(this.PREFERENCE) || null;
    },

    test_intent_name: function () {
        var test_param = $.getQueryString('test');
        if (!test_param || test_param.indexOf(this.TEST_PREFIX) !== 0) return null;
        return test_param.substring(this.TEST_PREFIX.length);
    },

    run: function (intent) {
        this.flags.ran = true;
        this.clear_preference();
        intent.open();

        if (intent.premium) {
            // No note over the premium dialog (reader_growth_prompts.js show_prompt won't show
            // one there). The first run dialogs follow once it closes.
            this.flags.premium_open = true;
            this.when_dialog_closes(_.bind(function () {
                this.flags.premium_open = false;
                this.continue_first_run();
            }, this));
            return;
        }
        if (intent.body) {
            // The feature's dialog or view draws first, so the note goes on top of it.
            this.flags.note_pending = true;
            _.delay(_.bind(function () {
                this.flags.note_pending = false;
                this.show_note(intent);
            }, this), 300);
        }
    },

    clear_preference: function () {
        if (this.test_intent_name()) return;
        if (NEWSBLUR.assets.preference(this.PREFERENCE)) {
            NEWSBLUR.assets.preference(this.PREFERENCE, '');
        }
    },

    // The normal first run logic in reader.js open_dialog_after_feeds_loaded, which opens the
    // intro for an account that isn't set up yet. Every ?test= value stops that logic early, so
    // under the ?test=intent_ knob the intro is opened here instead.
    continue_first_run: function () {
        if (this.test_intent_name()) {
            if (!NEWSBLUR.assets.preference('has_setup_feeds')) {
                NEWSBLUR.reader.open_intro_modal();
            }
            return;
        }
        NEWSBLUR.reader.open_dialog_after_feeds_loaded();
    },

    has_sites: function () {
        return NEWSBLUR.assets.feeds.length > 0;
    },

    // A dialog is open, or still closing (jquery.simplemodal keeps its container until it is gone).
    dialog_open: function () {
        return $('#simplemodal-container').length > 0 || $('.simplemodal-overlay').length > 0;
    },

    when_dialog_closes: function (callback) {
        var self = this;
        var check = function () {
            if (self.dialog_open()) {
                setTimeout(check, 500);
                return;
            }
            callback();
        };
        setTimeout(check, 500);
    },

    // The label on the story list's options menu, as the reader shows it right now.
    story_options_label: function () {
        var label = $('.NB-feedbar-options:visible').first().text().replace(/\s+/g, ' ').trim();
        return label || gettext("options");
    },

    // ========
    // = Note =
    // ========

    note_holds_load: function () {
        return !!(this.$note && this.$note.hasClass('NB-growth-prompt-welcome-holds') &&
                  $.contains(document.body, this.$note[0]) &&
                  !this.$note.hasClass('NB-growth-prompt-exiting'));
    },

    // The growth prompt card (reader_growth_prompts.js) with the feature's name and icon. The
    // "add sites first" form has only its ×. Otherwise the button reads "Continue setting up",
    // which goes on to the intro, or "Got it" for an account that is already set up.
    show_note: function (intent, options) {
        options = options || {};
        if (!NEWSBLUR.growth_prompts) return;
        var self = this;
        var sites_first = !!options.sites_first;
        var set_up = !!NEWSBLUR.assets.preference('has_setup_feeds');
        var title_id = _.uniqueId('NB-growth-prompt-welcome-title-');
        var body_id = _.uniqueId('NB-growth-prompt-welcome-body-');
        var body = sites_first ?
            gettext("This works on the stories from your sites, so add a few sites first.") :
            intent.body();

        var $note = $.make('div', {
            className: 'NB-growth-prompt NB-growth-prompt-welcome NB-growth-prompt-entering',
            role: 'dialog',
            'aria-labelledby': title_id,
            'aria-describedby': body_id
        }, [
            $.make('div', { className: 'NB-growth-prompt-header' }, [
                $.make('button', { type: 'button', className: 'NB-growth-prompt-close', 'aria-label': gettext('Close') }, '×'),
                $.make('div', { className: 'NB-growth-prompt-particles' }, [
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' }),
                    $.make('div', { className: 'NB-growth-prompt-particle' })
                ]),
                $.make('div', { className: 'NB-growth-prompt-icon' }, [
                    $.make('div', { className: 'NB-growth-prompt-icon-wrapper' }, [
                        $.make('img', { src: NEWSBLUR.Globals.MEDIA_URL + '/img/icons/nouns/' + intent.icon + '.svg', alt: '' })
                    ])
                ])
            ]),
            $.make('div', { className: 'NB-growth-prompt-content' }, [
                $.make('div', { className: 'NB-growth-prompt-title', id: title_id })
                    .text(interpolate(gettext("Start with %(feature)s"), { feature: intent.name }, true)),
                $.make('div', { className: 'NB-growth-prompt-body', id: body_id }).text(body),
                (!sites_first && $.make('div', { className: 'NB-growth-prompt-actions' }, [
                    $.make('button', { type: 'button', className: 'NB-growth-prompt-cta' },
                        set_up ? gettext("Got it") : gettext("Continue setting up"))
                ]))
            ])
        ]);
        $note.toggleClass('NB-growth-prompt-welcome-sites-first', sites_first);
        // The "add sites first" form sits beside the intro instead of holding it back.
        $note.toggleClass('NB-growth-prompt-welcome-holds', !sites_first);

        $note.find('.NB-growth-prompt-close').on('click', function () {
            self.dismiss_note();
        });
        $note.find('.NB-growth-prompt-cta').on('click', function () {
            if (set_up) {
                self.dismiss_note();
                return;
            }
            self.close_note();
            $.modal.close(function () {
                self.continue_first_run();
            });
        });
        $note.on('keydown', function (e) {
            if (e.which != 27) return;
            // Escape closes the note like its ×, and leaves the dialog under it open.
            e.preventDefault();
            e.stopPropagation();
            self.dismiss_note();
        });

        if (!NEWSBLUR.growth_prompts.show_prompt($note)) return;
        this.$note = $note;
        this.place_note($note);
        this.listen_for_tab();
    },

    // The note sits in the bottom right corner, where a wide dialog such as the trainer keeps its
    // main button. Over a dialog it moves to the bottom left corner when that covers less of the
    // dialog's controls. Positions come from offsetLeft and offsetTop, which leave out the
    // entrance animation's transform.
    place_note: function ($note) {
        var $controls = $('#simplemodal-container').find(
            'a[href], button, input, select, textarea, [role="button"], .NB-modal-submit-button, .NB-modal-tab'
        ).filter(':visible');
        if (!$controls.length) return;
        var note = $note[0];
        var covered = function () {
            var left = note.offsetLeft;
            var top = note.offsetTop;
            var right = left + note.offsetWidth;
            var bottom = top + note.offsetHeight;
            return _.reduce($controls, function (area, control) {
                var r = control.getBoundingClientRect();
                var width = Math.min(right, r.right) - Math.max(left, r.left);
                var height = Math.min(bottom, r.bottom) - Math.max(top, r.top);
                return area + (width > 0 && height > 0 ? width * height : 0);
            }, 0);
        };
        var covered_on_right = covered();
        if (!covered_on_right) return;
        $note.addClass('NB-growth-prompt-welcome-left');
        if (covered() >= covered_on_right) $note.removeClass('NB-growth-prompt-welcome-left');
    },

    // The ×, Got it and Escape: the note closes, the reader stays where it is, and the first run
    // dialogs wait for the next page load. The "add sites first" form held nothing back.
    dismiss_note: function () {
        if (this.$note && this.$note.hasClass('NB-growth-prompt-welcome-holds')) {
            this.flags.held = true;
        }
        this.close_note();
    },

    close_note: function () {
        var $note = this.$note;
        if (!$note) return;
        this.$note = null;
        this.stop_listening_for_tab();
        var had_focus = $.contains($note[0], document.activeElement);
        NEWSBLUR.growth_prompts.close_prompt($note);
        if (had_focus && this.dialog_open()) $.modal.focus();
    },

    // Over a dialog, jquery.simplemodal keeps Tab inside the dialog and would never reach the
    // note. While both are up, Tab runs from the dialog's last field on to the note's buttons and
    // from the note's last button back to the dialog's first field, and Shift+Tab the other way.
    // Without a dialog the browser's own Tab order reaches the note.
    listen_for_tab: function () {
        this.stop_listening_for_tab();
        this.tab_listener = _.bind(this.handle_tab, this);
        document.addEventListener('keydown', this.tab_listener, true);
    },

    stop_listening_for_tab: function () {
        if (!this.tab_listener) return;
        document.removeEventListener('keydown', this.tab_listener, true);
        this.tab_listener = null;
    },

    handle_tab: function (e) {
        if (e.key !== 'Tab' || !this.$note || !$('#simplemodal-container').length) return;
        // The fields jquery.simplemodal's own Tab handling cycles through.
        var $fields = $('#simplemodal-container :input:enabled:visible');
        var $buttons = this.$note.find('button:visible');
        var target = e.target;
        var next = null;

        if ($.contains(this.$note[0], target)) {
            var index = $buttons.index(target) + (e.shiftKey ? -1 : 1);
            if (index >= 0 && index < $buttons.length) {
                next = $buttons[index];
            } else {
                next = e.shiftKey ? $fields.last()[0] : $fields.first()[0];
            }
        } else if (!e.shiftKey && target === $fields.last()[0]) {
            next = $buttons.first()[0];
        } else if (e.shiftKey && target === $fields.first()[0]) {
            next = $buttons.last()[0];
        }
        if (!next) return;

        e.preventDefault();
        e.stopPropagation();
        next.focus();
    }

};
