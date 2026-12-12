// reader_organizer_ai.js: the "Reorganize with AI" tab of the Organize sites dialog
// (reader_organizer.js). The AI proposes a new arrangement of the reader's sites and folders, the
// reader approves or rejects each change, and the approved changes are applied, all through
// apps/reorganize/views.py. A proposal is made in the background by apps/reorganize/tasks.py. Its
// progress arrives over the socket (handle_reorganize_event in reader.js), and the tab also polls
// while a run works in case the socket is down.
//
// The tab shows one screen at a time, picked from the current proposal's status by current_screen():
// setup, progress, review, confirm or applied. Each screen is built by its own make_*_screen method.
//
// An owner or manager of a team also gets the team's run: "My folders" and "Team folders" above the
// screens (make_scope_switch). Team folders is the same dialog on the team's tree, its locks and the
// team's one proposal, which any owner or manager can open, revise, apply and undo. Its requests
// carry scope=team, and a member or an account on no team is never sent one (reader_organizer_ai.js
// switch_scope, common/assetmodel.js reorganize_*).

NEWSBLUR.ReaderOrganizerAI = function (organizer) {
    this.organizer = organizer;
    this.model = NEWSBLUR.assets;
    // Whose folders the tab is on: "personal" or "team". team_run is the status's {team_id,
    // team_name}, set only for an owner or manager of an active team. scope_count goes up at every
    // switch, so an answer to a request sent before it is dropped.
    this.scope = 'personal';
    this.team_run = null;
    this.scope_count = 0;
    // The team's status beside its proposal: {tree, pinned_feed_ids, superseded_undo}.
    this.team_status = null;
    this.limits = null;
    // The reader's folders and their locks, as the server lists them (setup in
    // apps/reorganize/review.py), from the latest status or lock save.
    this.setup = null;
    this.proposal = null;
    this.form = {
        level: 'reorganize',
        find_dead: true,
        find_sites: true,
        site_amount: 'some',
        max_folder_sites: NEWSBLUR.ReaderOrganizerAI.FOLDER_SIZE.fallback,
        instructions: ''
    };
    this.screen = null;
    this.error_code = null;
    this.revisiting_setup = false;
    this.proposing = false;
    this.closed = false;
    this.poll_timer = null;
    this.pending_lock_saves = 0;
    this.lock_save_count = 0;
    this.folded_keep_locks = false;
    this.folder_rows = [];

    // The review of proposal `review_for` (make_review_screen), the reader's taps on it not yet sent
    // (pending_actions, intents of apps/reorganize/intents.py), whether a save of them is on its
    // way, and how many requests are out that answer with a review (review_busy).
    this.review = null;
    this.review_for = null;
    this.pending_actions = [];
    this.saving_decisions = false;
    this.review_requests = 0;
    this.save_waiters = [];
    this.review_view = 'folders';
    this.review_filter = 'all';
    this.review_error = null;
    this.revise_text = '';
    this.revise_error = null;
    this.revise_refusal = null;
    this.revise_failed = false;
    this.revising = false;
    // The version of the team proposal's choices the screen shows, taken only together with those
    // choices from one answer (adopt_decisions), and sent with the apply.
    this.decisions_version = null;
    // The team's ready proposal the reader is asked about setting aside before a new one starts.
    this.set_aside_offer = null;
    // The team's status loaded quietly after a teammate's change, at most once every
    // QUIET_LOAD_INTERVAL (quiet_team_load).
    this.quiet_load_at = 0;
    this.quiet_load_timer = null;
    // What the last team undo answered ({put_back, replaced, left, left_items, renamed}), for the
    // undone screen.
    this.undo_outcome = null;

    // Applying and undoing: the confirm screen, the requests in flight, and the applied screen's state.
    this.confirming = false;
    this.applying = false;
    this.undoing = false;
    this.asking_undo = false;
    this.showing_skipped = false;
    this.review_scroll = 0;

    this.$steps = this.make_steps();
    this.$scope_switch = this.make_scope_switch();
    this.$notice = $.make('div', { className: 'NB-organizer-ai-notice NB-hidden' });
    this.$screen = $.make('div', { className: 'NB-organizer-ai-screen' });
    this.$tab = $.make('div', { className: 'NB-tab NB-tab-ai NB-organizer-ai' }, [
        this.$steps,
        this.$scope_switch,
        this.$notice,
        this.$screen
    ]);

    this.$tab.bind('click', $.rescope(this.handle_click, this));
    this.$tab.bind('change', $.rescope(this.handle_change, this));
    this.$tab.bind('input', $.rescope(this.handle_input, this));
    this.$tab.bind('keydown', $.rescope(this.handle_keydown, this));
    // The steps can sit in the dialog's title row, outside this tab (place_steps), so they listen
    // for themselves.
    this.$steps.bind('click', $.rescope(this.handle_steps_click, this));
    this.$steps.bind('keydown', $.rescope(this.handle_keydown, this));
};

_.extend(NEWSBLUR.ReaderOrganizerAI, {

    POLL_INTERVAL: 4000,

    INSTRUCTIONS_LIMIT: 4000,

    // UNDO_DAYS in apps/reorganize/apply.py: how long an applied proposal can be undone.
    UNDO_DAYS: 30,

    // How long the team's record of an apply is kept for its undo (apps/team/reorganize.py), which the
    // confirm screen promises before there is a record. Once applied, the proposal's own undo_until
    // says when, never this.
    TEAM_UNDO_DAYS: 7,

    // How long a ready team proposal waits for its choices before it expires
    // (apps/reorganize/team_proposals.py), which its expired sentence names.
    TEAM_PROPOSAL_DAYS: 7,

    // The least time between two quiet loads of the team's status after a teammate's change
    // (quiet_team_load).
    QUIET_LOAD_INTERVAL: 2000,

    // The codes of contract section 4 that a team request can be refused with, and the errors a team
    // run can fail with (section 5): each has a sentence of its own (error_message, run_error_message).
    TEAM_REFUSALS: ['not_allowed', 'not_found', 'team_inactive', 'team_moving', 'already_running',
        'proposal_waiting', 'nothing_to_organize', 'unknown_level', 'unknown_site_amount', 'unknown_folder_size',
        'monthly_limit', 'daily_cap', 'daily_revisions', 'run_failed', 'empty_request', 'invalid_locks',
        'invalid_decisions', 'proposal_expired', 'replaced', 'not_ready', 'already_applied', 'decisions_changed',
        'proposal_outdated', 'undo_not_found', 'already_undone', 'undo_expired', 'superseded', 'handed_over'],
    TEAM_RUN_ERRORS: ['model_declined', 'model_failed', 'run_failed', 'stalled', 'no_api_key', 'nothing_to_organize',
        'proposal_expired', 'not_started', 'not_queued', 'not_found', 'not_allowed', 'team_inactive', 'team_moving'],

    // Milliseconds since the epoch of a date the server sends, read as UTC in both of its forms:
    // every /reorganize/ date is ISO with a zone ("2026-12-12T20:57:35Z"), and Activity's
    // (GET /team/activity) is naive UTC with a space and microseconds ("2026-12-12 20:57:35.129915"),
    // which `new Date` would read as local time, or refuse. NaN for anything else.
    parse_date: function (value) {
        if (!_.isString(value)) return NaN;
        var naive = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?$/.exec(value);
        if (naive) {
            var milliseconds = naive[7] ? parseInt((naive[7] + '00').slice(0, 3), 10) : 0;
            return Date.UTC(+naive[1], +naive[2] - 1, +naive[3], +naive[4], +naive[5], +naive[6], milliseconds);
        }
        return Date.parse(value);
    },

    // SITES_PER_FOLDER in apps/reorganize/generate.py: how many new sites a proposal suggests for each
    // folder at each amount the reader can pick, in the order the setup screen offers them.
    SITES_PER_FOLDER: { few: 1, some: 3, many: 5 },

    // The levels the review's Suggested sites switch offers ("site_amount" in a proposal's summary,
    // apps/reorganize/views.py): none, or the amounts above. Every proposal holds each folder's best
    // five, ranked, and a level keeps that many of each (review_data in apps/reorganize/review.py).
    SUGGEST_LEVELS: ['none', 'few', 'some', 'many'],

    // How many sites a folder may hold before the AI splits it (max_folder_sites in
    // apps/reorganize/views.py propose): min to max in steps of step, or 0 for no limit, and fallback
    // when the reader hasn't chosen. The setup slider's last stop, one step past max, means no limit.
    FOLDER_SIZE: { min: 20, max: 200, step: 10, fallback: 50 },

    // The most folders the line under the folder size slider names before "and N more". Fewer when
    // they don't fit its rows (fill_folder_size_context).
    FOLDER_SIZE_NAMES: 3,

    // How long after a revision failed (the summary's "failed_revision" in apps/reorganize/views.py)
    // a reopened dialog still says why and puts its request back in the box. Later, it opens clean.
    RECENT_FAILURE_MINUTES: 10,

    // The least the tab holds while it first loads (show_first_load): about the height of the setup
    // screen a reader without a proposal lands on, in English, so a first open doesn't grow when that
    // screen arrives.
    FIRST_LOAD_MIN_HEIGHT: 510,

    // The height the tab had when it last showed a screen in this page (show_screen), which the next
    // first load holds (hold_height).
    last_screen_height: 0,

    // Where this browser keeps that height between pages (remember_screen_height), so the first open
    // after a page load holds the height of the screen the reader last saw, such as a review that
    // fills the window, instead of growing to it.
    SCREEN_HEIGHT_KEY: 'NB:reorganize:screen_height',

    // The groups the review shows dead sites in, by the `cause` apps/reorganize/sites.py gives them.
    DEAD_GROUPS: ['failing', 'quiet'],

    // What a dead site can be set to, in the order its buttons and the Dead sites segments show.
    DEAD_ACTIONS: ['keep', 'mute', 'unsubscribe'],

    OUTCOME_CLASSES: 'NB-organizer-ai-row-move NB-organizer-ai-row-both NB-organizer-ai-row-ask NB-organizer-ai-row-stay'

});

// ==================
// = Decision rules =
// ==================
//
// What the reader's decisions do, worked out the way apps/reorganize/plan.py works them out, so the
// review screen shows what applying will do. resolve() is resolve_decisions(), plan() follows
// _Applier.run() step by step, and merge_decisions() is merge_decisions() in
// apps/reorganize/decisions.py. They read and touch nothing but their arguments.
//
// A tree is the reader's folders as [{path, feed_ids}] in stored order: the top level first with an
// empty path, then every folder, with the feeds directly in it.

NEWSBLUR.ReaderOrganizerAI.prototype = {

    // ==========
    // = Status =
    // ==========

    // `held_height` is the height the dialog's Manually Organize tab had when the reader switched here, which
    // the first load keeps (show_first_load).
    open: function (held_height) {
        if (held_height) this.held_height = held_height;
        // The reader has found this tab, so the growth prompt that invites them here never shows
        // (reader_growth_prompts.js record_organize_seen).
        if (NEWSBLUR.growth_prompts) NEWSBLUR.growth_prompts.record_organize_seen();
        this.load_status();
    },

    // The dialog has appeared, opened on this tab (reader_organizer.js init). Only now can the title
    // row be measured for the steps, and the dialog's height be known: a first load still under way
    // holds its height again, and a screen that arrived while the dialog was hidden fits the window.
    shown: function () {
        this.place_steps();
        if (!this.screen) {
            this.hold_height();
            return;
        }
        this.fit_screen();
        this.remember_screen_height(this.$tab.outerHeight());
    },

    close: function () {
        this.closed = true;
        this.stop_polling();
        this.close_folder_chooser(false);
    },

    // Until the tab has a screen, a load shows its own loading screen. Later loads that aren't quiet
    // show the dialog title's spinner.
    load_status: function (options) {
        options = options || {};
        if (this.closed) return;
        if (!this.screen) {
            this.show_first_load();
        } else if (!options.quiet) {
            this.set_loading(true);
        }
        var scope_count = this.scope_count;
        var preview = this.wants_preview();
        if (preview) this.loading_preview = true;
        this.model.reorganize_status(_.bind(function (data) {
            if (preview) this.loading_preview = false;
            if (scope_count != this.scope_count) return;
            this.set_loading(false);
            this.update(data);
        }, this), _.bind(function (data) {
            if (preview) this.loading_preview = false;
            if (scope_count != this.scope_count) return;
            this.set_loading(false);
            // The team's status refuses a reader who no longer owns or manages the team.
            if (this.scope == 'team' && this.is_team_refusal(data)) {
                this.leave_team_run(data.reason);
                return;
            }
            if (this.screen) {
                this.update_polling();
            } else {
                this.show_status_error();
            }
        }, this), preview, this.scope);
    },

    // Takes the response of status, propose, revise, apply or undo, using whichever of limits,
    // setup and proposal it carries. A status says whether the reader may run the team's
    // reorganization (team_run), and the team's status gives the team's tree beside its proposal.
    update: function (data) {
        if (this.closed) return;
        if (_.has(data, 'team_run')) this.team_run = _.isObject(data.team_run) ? data.team_run : null;
        if (data.scope == 'team') {
            this.team_status = {
                tree: _.isArray(data.tree) ? data.tree : [],
                pinned_feed_ids: _.isArray(data.pinned_feed_ids) ? data.pinned_feed_ids : [],
                superseded_undo: _.isObject(data.superseded_undo) ? data.superseded_undo : null
            };
        }
        if (data.limits) this.limits = data.limits;
        if (data.setup && !this.pending_lock_saves) this.setup = data.setup;
        // The team's locks are kept as the server holds them, a "keep" lock included, since they are
        // every owner's and manager's (read_team_locks): a lock saved on the team's folders sends
        // them back as they are.
        if (this.scope == 'team' && data.locks && !this.pending_lock_saves) {
            this.team_locks = this.read_team_locks(data.locks);
        }
        if (_.has(data, 'proposal')) this.set_proposal(data.proposal);
        // A "keep" lock from the old three-choice menu is saved back as "skip" once, so the folder is
        // locked on the server the way the toggle shows it (the setup list already shows it locked),
        // and a ready proposal's review is worked out again with it. Once per dialog, so a failing
        // save, which loads the status again, never repeats itself. Never on the team's folders.
        var keep = data.locks && data.locks.keep;
        if (this.scope != 'team' && data.setup && _.isArray(keep) && keep.length && !this.folded_keep_locks) {
            this.folded_keep_locks = true;
            this.save_locks(this.own_lock_paths());
        }
        this.fill_scope_switch();
        this.render();
    },

    set_proposal: function (proposal) {
        var previous = this.proposal;
        var changed = !previous || !proposal || previous.id != proposal.id || previous.status != proposal.status;
        if (!changed && proposal.status == 'working') {
            // An older answer keeps the newer progress, and the steps the server worked out from it.
            var progress = this.newer_progress(previous.progress, proposal.progress);
            if (progress !== proposal.progress) {
                proposal.progress = progress;
                proposal.progress_steps = previous.progress_steps;
            }
        }
        if (changed) {
            this.revisiting_setup = false;
            this.confirming = false;
            this.asking_undo = false;
            this.showing_skipped = false;
            if (proposal && proposal.status == 'failed') {
                this.prefill_form(proposal);
            } else if (!previous && proposal && _.has(proposal, 'max_folder_sites')) {
                // How big a folder can get is a standing preference rather than a one-off choice, so
                // the dialog opens on the size the reader's last proposal used.
                this.form.max_folder_sites = this.folder_size_from(proposal);
            }
            // A revision that fails leaves the proposal it revised as the current one, so its error
            // belongs beside the revise box. The proposal names its latest failed revision, which
            // gives the reason however the failure was learned of: the socket's error event, or a poll.
            if (previous && previous.revises && previous.status == 'working' && proposal &&
                proposal.id == previous.revises && proposal.status == 'ready') {
                var failed = proposal.failed_revision;
                var failed_code = failed && failed.id == previous.id ? failed.error : null;
                this.set_revise_error(failed_code || this.error_code || 'run_failed', null, true);
                this.error_code = null;
            }
        }
        // The question about setting aside the team's ready proposal names that one: once a teammate applied or
        // replaced it, or another proposal is current, it goes, so Propose asks about the proposal there is now.
        var offer = this.set_aside_offer;
        if (offer && !(proposal && proposal.id == offer.id && proposal.status == 'ready')) this.set_aside_offer = null;
        this.proposal = proposal;
    },

    // A failed run's settings, so trying again starts from what the reader asked for.
    prefill_form: function (proposal) {
        this.form = {
            level: proposal.level || 'reorganize',
            find_dead: !!proposal.find_dead,
            find_sites: proposal.find_sites !== false,
            site_amount: _.has(NEWSBLUR.ReaderOrganizerAI.SITES_PER_FOLDER, proposal.site_amount) ? proposal.site_amount : 'some',
            max_folder_sites: this.folder_size_from(proposal),
            instructions: proposal.instructions || ''
        };
    },

    // The folder size a proposal was made with (max_folder_sites in its summary), as the setup slider
    // can show it, or the fallback for one made before the option or with a value it can't show.
    folder_size_from: function (proposal) {
        var size = NEWSBLUR.ReaderOrganizerAI.FOLDER_SIZE;
        var value = proposal && proposal.max_folder_sites;
        var on_a_stop = _.isNumber(value) && value >= size.min && value <= size.max && (value - size.min) % size.step === 0;
        return value === 0 || on_a_stop ? value : size.fallback;
    },

    current_screen: function () {
        var status = this.proposal && this.proposal.status;
        if (status == 'working') return 'progress';
        if (status == 'ready' && !this.revisiting_setup) return this.confirming ? 'confirm' : 'review';
        if ((status == 'applying' || status == 'applied') && !this.revisiting_setup) return 'applied';
        // The team's undone proposal says what its undo did, for every owner and manager, where a
        // reader's own goes back to Set up.
        if (status == 'undone' && this.is_team_proposal() && !this.revisiting_setup) return 'undone';
        return 'setup';
    },

    render: function () {
        var screen = this.current_screen();
        if (screen == 'progress' && this.screen == 'progress' && this.progress_id == this.proposal.id) {
            this.update_progress();
        } else if (screen == 'review' && this.screen == 'review' && this.review && this.review.proposal_id == this.proposal.id) {
            this.refresh_review_from_server();
        } else {
            this.show_screen(screen);
        }
        this.update_polling();
    },

    show_screen: function (screen) {
        var makers = {
            'setup': this.make_setup_screen,
            'progress': this.make_progress_screen,
            'review': this.make_review_screen,
            'confirm': this.make_confirm_screen,
            'applied': this.make_applied_screen,
            'undone': this.make_undone_screen
        };
        this.screen = screen;
        // An open folder chooser belongs to the screen it was opened on.
        this.close_folder_chooser(false);
        this.$screen.empty().append(makers[screen].call(this));
        // The line under the folder size slider can only tell how many names fit once it is on the
        // page (fill_folder_size_context).
        if (screen == 'setup') this.fill_folder_size();
        // In the same turn as the screen arrives, so the dialog never paints without either.
        this.release_height();
        this.update_steps();
        this.fit_screen();
        this.organizer.resize();
        // The next first load holds at least this height (hold_height). A dialog that hasn't
        // appeared yet has no height to keep (shown).
        var height = this.$tab.outerHeight();
        if (height) this.remember_screen_height(height);
    },

    // The first load: an indicator and what it is doing, in the middle of a tab held at a steady
    // height (hold_height). The steps stay as they were made, none current and all disabled, until
    // a screen arrives.
    show_first_load: function () {
        this.$screen.empty().append($.make('div', {
            className: 'NB-organizer-ai-first-load',
            role: 'status'
        }, [
            $.make('div', { className: 'NB-organizer-ai-loading-ring', 'aria-hidden': 'true' }),
            $.make('p', { className: 'NB-organizer-ai-center-text NB-organizer-ai-first-load-text' }, this.scope == 'team'
                ? gettext("Checking the team's folder locks and latest proposal...")
                : gettext('Checking your folder locks and latest proposal...'))
        ]));
        this.hold_height();
        this.organizer.resize();
    },

    // A first load that fails says so in the same held place, with a way to try again.
    show_status_error: function () {
        this.$screen.empty().append($.make('div', { className: 'NB-organizer-ai-first-load' }, [
            $.make('p', { className: 'NB-organizer-ai-error', role: 'alert' }, gettext("Couldn't load Reorganize with AI.")),
            $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey NB-organizer-ai-retry' }, gettext('Try again'))
        ]));
        this.hold_height();
        this.organizer.resize();
    },

    // Keeps the tab at the height the Manually Organize tab had (open), or at the height this tab last had in
    // this page or browser if that is taller, so a later open doesn't grow when its screen arrives.
    // Never shorter than the setup screen usually is, and never taller than the dialog can grow in
    // this window: the dialog's container is at most 80px shorter than the window
    // (setContainerDimensions in jquery.simplemodal-1.4.js), and its title row and padding take their
    // share of that.
    hold_height: function () {
        var chrome = this.organizer.$modal.outerHeight(true) - this.$tab.outerHeight(true);
        var tallest = $(window).height() - 80 - chrome;
        var wanted = Math.max(this.held_height || 0, this.remembered_screen_height(),
            NEWSBLUR.ReaderOrganizerAI.FIRST_LOAD_MIN_HEIGHT);
        var height = Math.min(wanted, tallest);
        this.$tab.addClass('NB-organizer-ai-holding').css({ 'min-height': Math.max(0, Math.round(height)) });
    },

    // The height the tab last showed a screen at, in this page or else in this browser. Storage can
    // be missing or blocked, and then there is only this page's.
    remembered_screen_height: function () {
        var height = NEWSBLUR.ReaderOrganizerAI.last_screen_height;
        if (height) return height;
        try {
            return parseInt(window.localStorage.getItem(NEWSBLUR.ReaderOrganizerAI.SCREEN_HEIGHT_KEY), 10) || 0;
        } catch (error) {
            return 0;
        }
    },

    remember_screen_height: function (height) {
        height = Math.round(height);
        NEWSBLUR.ReaderOrganizerAI.last_screen_height = height;
        try {
            window.localStorage.setItem(NEWSBLUR.ReaderOrganizerAI.SCREEN_HEIGHT_KEY, String(height));
        } catch (error) {
            // Without storage the height is kept for this page only.
        }
    },

    release_height: function () {
        this.$tab.removeClass('NB-organizer-ai-holding').css({ 'min-height': '' });
    },

    // The most a screen may be tall in this window, as --nb-reorg-screen-max on the screen, which the
    // setup and review screens' columns stop at (reader.css .NB-organizer-ai-setup and
    // .NB-organizer-ai-review): the dialog's container is at most 80px shorter than the window
    // (setContainerDimensions in jquery.simplemodal-1.4.js), less the title row and everything else
    // around the screen. Past that the right-hand column scrolls inside itself, so its buttons stay in
    // reach without the whole dialog scrolling. On a phone the columns stack and the sheet scrolls.
    fit_screen: function () {
        var screen = this.$screen[0];
        // The list's size changes, and on a phone Folders after stops following it (spy_review).
        this.schedule_review_spy();
        if ($('body').hasClass('NB-mobile')) {
            screen.style.removeProperty('--nb-reorg-screen-max');
            return;
        }
        var chrome = this.organizer.$modal.outerHeight(true) - this.$screen.outerHeight(true);
        var tallest = Math.max(0, Math.round($(window).height() - 80 - chrome));
        screen.style.setProperty('--nb-reorg-screen-max', tallest + 'px');
        this.mark_side_scroll();
    },

    // While the review's right-hand column scrolls under its pinned Apply, a rule above Apply says so
    // (reader.css .NB-organizer-ai-review-side-scrolls).
    mark_side_scroll: function () {
        var $side = $('.NB-organizer-ai-review-side', this.$screen);
        if (!$side.length) return;
        $side.toggleClass('NB-organizer-ai-review-side-scrolls', $side[0].scrollHeight > $side[0].clientHeight + 1);
    },

    set_loading: function (loading) {
        $('.NB-modal-loading', this.organizer.$modal).toggleClass('NB-active', loading);
    },

    // ===========
    // = Polling =
    // ===========

    // A team's apply still "applying" is settled by the next read of its status, so it is polled too.
    update_polling: function () {
        var status = this.proposal && this.proposal.status;
        if (!this.closed && (status == 'working' || (status == 'applying' && this.is_team_proposal()))) {
            this.start_polling();
        } else {
            this.stop_polling();
        }
    },

    start_polling: function () {
        if (this.poll_timer) return;
        this.poll_timer = setTimeout(_.bind(function () {
            this.poll_timer = null;
            this.load_status({ quiet: true });
        }, this), NEWSBLUR.ReaderOrganizerAI.POLL_INTERVAL);
    },

    stop_polling: function () {
        clearTimeout(this.poll_timer);
        this.poll_timer = null;
    },

    // ==========
    // = Socket =
    // ==========

    // Events from reader.js for the proposal on screen. Events for any other proposal are ignored,
    // except on the team's run: every owner and manager hears the team's events, so one about
    // another proposal (a run a teammate started, or one that set this aside) and `changed` (a
    // teammate saved a choice, revised, applied or undid it, or it expired) load the team's status
    // quietly, keeping choices not yet saved (refresh_review_from_server).
    handle_event: function (event_type, data) {
        if (this.closed || !data) return;
        if (this.scope == 'team') {
            var on_screen = this.proposal && data.proposal_id == this.proposal.id;
            if (event_type == 'changed' || !on_screen) {
                if (event_type == 'changed') this.note_team_change(data.by);
                this.quiet_team_load();
                return;
            }
        }
        if (!this.proposal || data.proposal_id != this.proposal.id) return;

        if (event_type == 'progress') {
            this.proposal.progress = this.newer_progress(this.proposal.progress, {
                step: data.step,
                done: data.done,
                total: data.total
            });
            if (this.screen == 'progress') {
                this.update_progress();
                // Which steps are done is the server's to say (progress_steps in
                // apps/reorganize/review.py), so the checklist follows once a quiet status load
                // brings them.
                this.load_status({ quiet: true });
            }
        } else if (event_type == 'ready') {
            this.load_status();
        } else if (event_type == 'error') {
            this.error_code = data.code || 'run_failed';
            this.load_status();
        }
    },

    // A poll that started before a socket event can answer after it, so progress never goes back.
    newer_progress: function (current, incoming) {
        if (!current) return incoming || null;
        if (!incoming) return current;
        return incoming.done >= current.done ? incoming : current;
    },

    // ============
    // = Team run =
    // ============

    // "My folders" and "Team folders" above the screens, for an owner or manager of an active team
    // (team_run in the status). Team folders names the team under it. Hidden for everyone else, who
    // sees the tab as it always was.
    make_scope_switch: function () {
        return $.make('div', {
            className: 'NB-organizer-ai-switch NB-organizer-ai-scope-switch NB-hidden',
            role: 'group',
            'aria-label': gettext('Whose folders to reorganize')
        });
    },

    fill_scope_switch: function () {
        var team_name = this.team_run && this.team_run.team_name;
        this.$scope_switch.toggleClass('NB-hidden', !this.team_run);
        if (!this.team_run) return;
        var locked = this.applying || this.undoing || this.proposing || this.revising;
        var option = _.bind(function (scope, label, detail) {
            var pressed = this.scope == scope;
            return $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-switch-option NB-organizer-ai-scope-option' + (pressed ? ' NB-active' : ''),
                'data-ai-action': 'scope-' + scope,
                'aria-pressed': pressed ? 'true' : 'false',
                disabled: locked && !pressed ? 'disabled' : null
            }, [
                $.make('span', { className: 'NB-organizer-ai-scope-label' }, label),
                detail && $.make('bdi', { className: 'NB-organizer-ai-scope-detail' }).text(detail)
            ]);
        }, this);
        this.$scope_switch.empty().append([
            option('personal', gettext('My folders')),
            option('team', gettext('Team folders'), team_name)
        ]);
    },

    // Moves the tab to the reader's own folders or the team's, which loads that status and starts
    // over from its screens. Nothing moves while an apply, undo, start or revision is answering.
    switch_scope: function (scope) {
        if (scope == this.scope || this.applying || this.undoing || this.proposing || this.revising) return;
        if (scope == 'team' && !this.team_run) return;
        this.scope = scope;
        this.reset_run();
        this.clear_notice();
        this.load_status();
    },

    // Everything that belongs to one scope's proposal goes, and the next status brings the other's.
    // Requests still out for the old one are dropped as they answer (scope_count).
    reset_run: function () {
        this.scope_count += 1;
        this.stop_polling();
        clearTimeout(this.quiet_load_timer);
        this.quiet_load_timer = null;
        this.close_folder_chooser(false);
        this.cancel_save_waiters();
        this.proposal = null;
        this.team_status = null;
        this.team_locks = null;
        this.setup = null;
        this.pending_lock_saves = 0;
        this.lock_save_count += 1;
        this.form = _.extend({}, this.form, { instructions: '' });
        this.error_code = null;
        this.revisiting_setup = false;
        this.review = null;
        this.review_for = null;
        this.pending_actions = [];
        this.decisions_version = null;
        this.saving_decisions = false;
        this.review_error = null;
        this.revise_text = '';
        this.set_revise_error(null);
        this.confirming = false;
        this.asking_undo = false;
        this.showing_skipped = false;
        this.set_aside_offer = null;
        this.undo_outcome = null;
        this.screen = null;
        this.fill_scope_switch();
    },

    // Whether the proposal on screen is the team's (its summary's scope).
    is_team_proposal: function () {
        return !!(this.proposal && this.proposal.scope == 'team');
    },

    // A refusal that means the reader can no longer run the team's reorganization: they hold no
    // owner or manager seat on it now, or its plan ended.
    is_team_refusal: function (data) {
        var reason = this.refusal_reason(data);
        return reason == 'not_allowed' || reason == 'team_inactive';
    },

    // The reader was made a member, left the team, or the team's plan ended while the tab was open:
    // it says so and goes to their own folders, whose status says whether the choice still shows.
    leave_team_run: function (reason) {
        var text = this.error_message(reason);
        this.team_run = null;
        this.scope = 'personal';
        this.reset_run();
        this.show_notice(text, 'error');
        this.load_status();
    },

    // A load of the team's status after a teammate's change, at most once every
    // QUIET_LOAD_INTERVAL: one asked for sooner waits for the rest of it, and more asked for
    // meanwhile wait with it.
    quiet_team_load: function () {
        if (this.closed || this.scope != 'team' || this.quiet_load_timer) return;
        var wait = this.quiet_load_at + NEWSBLUR.ReaderOrganizerAI.QUIET_LOAD_INTERVAL - Date.now();
        if (wait > 0) {
            this.quiet_load_timer = setTimeout(_.bind(function () {
                this.quiet_load_timer = null;
                this.quiet_team_load();
            }, this), wait);
            return;
        }
        this.quiet_load_at = Date.now();
        this.load_status({ quiet: true });
    },

    // Who changed the team's proposal (`by` in the changed event), above the screen.
    note_team_change: function (by) {
        if (!_.isObject(by) || !by.username || this.is_me(by) || this.applying || this.undoing) return;
        this.show_notice(interpolate(gettext('%(name)s changed this proposal.'), { name: by.username }, true));
    },

    // The feed list loaded again after a change to the folders (reader.js reload:feeds). The team's
    // review is drawn on the team's tree, which may have changed, so it reads the team's status
    // again. The tab's own apply and undo load the folders themselves.
    folders_changed: function () {
        if (this.closed || this.scope != 'team' || this.screen != 'review' || this.applying || this.undoing) return;
        this.quiet_team_load();
    },

    // Whether a person in a summary ({user_id, username}) is the reader.
    is_me: function (person) {
        return _.isObject(person) && person.user_id == NEWSBLUR.Globals.user_id;
    },

    // The team's locks as the dialog holds them: each list as the server has it, since a "keep" lock
    // there may be one another owner or manager relies on. The toggle shows both as locked, and
    // locking adds a "skip" lock.
    read_team_locks: function (locks) {
        locks = locks || {};
        var paths = function (list) { return _.filter(_.isArray(list) ? list : [], _.isArray); };
        return { keep: paths(locks.keep), skip: paths(locks.skip) };
    },

    // The team's folders as [{path, feed_ids, left_out}], paths below the team's top level folder,
    // from its status.
    team_tree: function () {
        return this.team_status ? this.team_status.tree : [];
    },

    // The left out folder at `path` or above it: "audience" for one shared with chosen teammates,
    // "read_mode" for one read personally or with read receipts, or null.
    left_out_reason: function (path) {
        var entry = _.find(this.team_tree(), function (folder) { return _.isEqual(folder.path, path); });
        return entry && entry.left_out ? entry.left_out : null;
    },

    // =========
    // = Steps =
    // =========

    make_steps: function () {
        var steps = [
            ['setup', gettext('Set up')],
            ['review', gettext('Review')],
            ['apply', gettext('Apply')]
        ];
        return $.make('ol', { className: 'NB-organizer-ai-steps' }, _.map(steps, function (step, index) {
            return $.make('li', { className: 'NB-organizer-ai-steps-item' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-organizer-ai-step NB-organizer-ai-step-' + step[0],
                    'data-step': step[0],
                    title: step[1],
                    disabled: 'disabled'
                }, [
                    $.make('span', { className: 'NB-organizer-ai-step-number' }, String(index + 1)),
                    $.make('span', { className: 'NB-organizer-ai-step-label' }, step[1])
                ])
            ]);
        }));
    },

    // The steps sit in the dialog's title row, centered between its title and its tabs
    // (reader_organizer.js make_modal), when they fit there on one line in the reader's language:
    // with every label if they can, or else with only the current step's label beside the numbers.
    // Only when even that doesn't fit, and always on a phone, do they keep a row of their own at the
    // top of this tab. They move only when their place changes, so a focused step keeps its focus.
    place_steps: function () {
        var $slot = this.organizer.$title_steps;
        if (!$slot) return;
        var fits = false;
        var fits_slot = _.bind(function () { return this.$steps[0].scrollWidth <= $slot[0].clientWidth; }, this);
        if (!$('body').hasClass('NB-mobile')) {
            this.$steps.addClass('NB-organizer-ai-steps-in-title').removeClass('NB-organizer-ai-steps-short');
            if (this.$steps.parent()[0] !== $slot[0]) $slot.append(this.$steps);
            fits = fits_slot();
            if (!fits) {
                this.$steps.addClass('NB-organizer-ai-steps-short');
                fits = fits_slot();
            }
        }
        if (!fits) {
            this.$steps.removeClass('NB-organizer-ai-steps-in-title NB-organizer-ai-steps-short');
            if (this.$steps.parent()[0] !== this.$tab[0]) this.$tab.prepend(this.$steps);
        }
        this.$tab.toggleClass('NB-organizer-ai-steps-above', fits);
    },

    update_steps: function () {
        var current = { 'setup': 'setup', 'progress': 'setup', 'review': 'review', 'confirm': 'apply', 'applied': 'apply', 'undone': 'apply' }[this.screen];
        $('.NB-organizer-ai-step', this.$steps).each(_.bind(function (i, button) {
            var step = $(button).data('step');
            var is_current = step == current;
            $(button).toggleClass('NB-active', is_current)
                .attr('aria-current', is_current ? 'step' : null)
                .prop('disabled', !is_current && !this.can_visit_step(step));
        }, this));
        // The current step is bold, and in the short form the only one with its label, so the steps
        // in the title row are measured again.
        if (this.$steps.hasClass('NB-organizer-ai-steps-in-title')) this.place_steps();
    },

    // A ready proposal can be set aside to start again, and returned to from setup. So can an applied
    // one, from its applied screen. Nothing moves while an apply or undo is answering.
    can_visit_step: function (step) {
        var status = this.proposal && this.proposal.status;
        var is_ready = status == 'ready';
        var is_applied = status == 'applied';
        if (this.applying || this.undoing) return false;
        if (step == 'setup') {
            return (is_ready && (this.screen == 'review' || this.screen == 'confirm')) ||
                (is_applied && this.screen == 'applied') ||
                (status == 'undone' && this.screen == 'undone');
        }
        if (step == 'review') return is_ready && (this.screen == 'setup' || this.screen == 'confirm');
        if (step == 'apply') return is_applied && this.screen == 'setup';
        return false;
    },

    visit_step: function (step) {
        if (!this.can_visit_step(step)) return;
        var from_confirm = this.screen == 'confirm';
        this.revisiting_setup = step == 'setup';
        this.confirming = false;
        this.asking_undo = false;
        this.clear_notice();
        this.render();
        if (from_confirm && step == 'review') this.restore_review_scroll();
    },

    // ================
    // = Setup screen =
    // ================

    make_setup_screen: function () {
        this.$folder_list = this.make_folder_list();
        this.$setup_notes = $.make('div', { className: 'NB-organizer-ai-notes' });
        this.$propose = $.make('button', {
            type: 'button',
            className: 'NB-modal-submit-button NB-modal-submit-green NB-organizer-ai-propose'
        }, gettext('Propose changes'));

        var $screen = $.make('div', { className: 'NB-organizer-ai-setup' }, [
            $.make('div', { className: 'NB-organizer-ai-setup-folders' }, [
                $.make('div', { className: 'NB-organizer-sidebar-title' }, gettext('Lock the folders the AI should leave alone')),
                this.$folder_list
            ]),
            $.make('div', { className: 'NB-organizer-ai-setup-options' }, [
                $.make('div', { className: 'NB-organizer-sidebar-title' }, gettext('How much to change')),
                $.make('div', { className: 'NB-organizer-sidebar-container NB-organizer-ai-levels-box' }, [
                    $.make('div', { className: 'NB-organizer-ai-levels', role: 'radiogroup', 'aria-label': gettext('How much to change') }, [
                        this.make_level('tidy', gettext('Tidy'), this.scope == 'team'
                            ? gettext('File sites into the folders the team already has.')
                            : gettext('File sites into the folders you already have.')),
                        this.make_level('reorganize', gettext('Reorganize'), gettext('Also add, rename, merge, nest and remove folders.')),
                        this.make_level('fresh', gettext('Start fresh'), gettext('Propose a new set of folders. Locked folders still stay.'))
                    ]),
                    this.$folder_size = this.make_folder_size()
                ]),
                $.make('div', { className: 'NB-organizer-sidebar-title' }, gettext('Also look for')),
                $.make('div', { className: 'NB-organizer-sidebar-container' }, [
                    $.make('label', { className: 'NB-organizer-ai-check' }, [
                        $.make('input', {
                            type: 'checkbox',
                            className: 'NB-organizer-ai-find-dead',
                            checked: this.form.find_dead ? 'checked' : null
                        }),
                        $.make('span', gettext('Dead sites that stopped publishing or keep failing'))
                    ]),
                    // The amount switch sits in the checkbox's text column (reader.css
                    // .NB-organizer-ai-check-option), whatever width the browser draws the checkbox.
                    $.make('div', { className: 'NB-organizer-ai-check-option' }, [
                        $.make('label', { className: 'NB-organizer-ai-check' }, [
                            $.make('input', {
                                type: 'checkbox',
                                className: 'NB-organizer-ai-find-sites',
                                checked: this.form.find_sites ? 'checked' : null
                            }),
                            $.make('span', { id: 'NB-organizer-ai-find-sites-label' }, gettext('Suggest new sites')).prepend(this.make_suggest_icon())
                        ]),
                        this.$site_amount = this.make_site_amount()
                    ])
                ]),
                $.make('label', { className: 'NB-organizer-sidebar-title', 'for': 'NB-organizer-ai-instructions' }, gettext('Anything the AI should know')),
                $.make('div', { className: 'NB-organizer-sidebar-container' }, [
                    $.make('textarea', {
                        id: 'NB-organizer-ai-instructions',
                        className: 'NB-input NB-organizer-ai-instructions',
                        dir: 'auto',
                        maxlength: NEWSBLUR.ReaderOrganizerAI.INSTRUCTIONS_LIMIT,
                        placeholder: gettext('Keep personal blogs together. Split Tech into smaller folders.')
                    }).val(this.form.instructions)
                ]),
                this.$propose,
                this.$setup_notes
            ])
        ]);
        this.update_setup_notes();
        return $screen;
    },

    // How many new sites to suggest for each folder, under its checkbox while that is checked: one
    // segment for each amount showing only its name. How many sites a folder gets ("3 per folder" for
    // Some) is the segment's title: a tooltip, and the description a screen reader reads once after
    // the name.
    make_site_amount: function () {
        var label = _.bind(this.site_amount_label, this);
        var $switch = $.make('div', {
            className: 'NB-organizer-ai-switch NB-organizer-ai-amount-switch',
            role: 'group',
            'aria-labelledby': 'NB-organizer-ai-find-sites-label'
        }, _.map(NEWSBLUR.ReaderOrganizerAI.SITES_PER_FOLDER, _.bind(function (count, amount) {
            return $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-switch-option NB-organizer-ai-site-amount',
                'data-value': amount,
                'aria-pressed': 'false',
                title: this.site_amount_title(amount)
            }, label(amount));
        }, this)));
        var $amount = $.make('div', { className: 'NB-organizer-ai-site-amount-box' }, [$switch]);
        this.fill_site_amount($amount);
        return $amount;
    },

    // An amount of suggested sites by its name, the same words on the setup screen's switch and the
    // review's (make_suggest_module), which alone offers none.
    site_amount_label: function (amount) {
        return {
            none: pgettext('how many new sites to suggest for each folder: none at all', 'None'),
            few: pgettext('how many new sites to suggest for each folder: the fewest', 'A few'),
            some: pgettext('how many new sites to suggest for each folder: a middling number', 'Some'),
            many: pgettext('how many new sites to suggest for each folder: the most', 'Many')
        }[amount];
    },

    // How many sites each folder gets at an amount ("3 per folder" for Some), each segment's title,
    // or null for none.
    site_amount_title: function (amount) {
        var count = NEWSBLUR.ReaderOrganizerAI.SITES_PER_FOLDER[amount];
        if (!count) return null;
        return interpolate(ngettext('%(count)s per folder', '%(count)s per folder', count), { count: Inflector.commas(count) }, true);
    },

    fill_site_amount: function ($amount) {
        $amount = $amount || this.$site_amount;
        if (!$amount) return;
        var form = this.form;
        $amount.toggleClass('NB-hidden', !form.find_sites);
        $('.NB-organizer-ai-site-amount', $amount).each(function () {
            var pressed = $(this).attr('data-value') == form.site_amount;
            $(this).toggleClass('NB-active', pressed).attr('aria-pressed', pressed ? 'true' : 'false');
        });
    },

    make_level: function (level, title, description) {
        return $.make('label', { className: 'NB-organizer-ai-level' }, [
            $.make('input', {
                type: 'radio',
                name: 'NB-organizer-ai-level',
                value: level,
                className: 'NB-organizer-ai-level-input',
                checked: this.form.level == level ? 'checked' : null
            }),
            $.make('span', { className: 'NB-organizer-ai-level-text' }, [
                $.make('span', { className: 'NB-organizer-ai-level-title' }, title),
                $.make('span', { className: 'NB-organizer-ai-level-description' }, description)
            ])
        ]);
    },

    // How many sites a folder may hold before the AI splits it, under the levels it applies to
    // (Reorganize and Start fresh; Tidy changes no folders): a native range input, so arrow keys,
    // Page Up and Down, Home and End move it, from FOLDER_SIZE's min to its max in steps, then one
    // last stop that means no limit. The sentence above it says the choice in words and is also its
    // value for a screen reader (fill_folder_size).
    make_folder_size: function () {
        var size = NEWSBLUR.ReaderOrganizerAI.FOLDER_SIZE;
        var $input = $.make('input', {
            type: 'range',
            className: 'NB-organizer-ai-folder-size-input',
            min: size.min,
            max: size.max + size.step,
            step: size.step,
            'aria-label': pgettext('the slider for how many sites a folder can hold before the AI splits it', 'Folder size')
        });
        // The sentence is the slider's value text (aria-valuetext), so screen readers hear it there
        // once. Under it, out of sight, sit the longest two it can be, the largest size and no limit,
        // so the box is as tall as the longer of them and doesn't change height as the slider moves.
        // The line under the slider, which folders are over the size now, is read with it the same
        // way (fill_folder_size_context).
        var size_words = this.folder_size_words(size.max);
        var $box = $.make('div', { className: 'NB-organizer-ai-folder-size' }, [
            $.make('div', { className: 'NB-organizer-ai-folder-size-words', 'aria-hidden': 'true' }, [
                $.make('span', { className: 'NB-organizer-ai-folder-size-text' }),
                $.make('span', { className: 'NB-organizer-ai-folder-size-room' }, size_words.nodes),
                $.make('span', { className: 'NB-organizer-ai-folder-size-room' }, this.folder_size_words(0).nodes)
            ]),
            $input,
            $.make('div', { className: 'NB-organizer-ai-folder-size-context', 'aria-hidden': 'true' }, [
                $.make('div', { className: 'NB-organizer-ai-folder-size-now' })
            ])
        ]);
        this.fill_folder_size($box);
        return $box;
    },

    // The slider's place, words, fill and the line under it, from the form. Hidden at Tidy.
    fill_folder_size: function ($box) {
        $box = $box || this.$folder_size;
        if (!$box) return;
        var size = NEWSBLUR.ReaderOrganizerAI.FOLDER_SIZE;
        var sites = this.form.max_folder_sites;
        var position = sites || size.max + size.step;
        var words = this.folder_size_words(sites);
        var $input = $box.find('.NB-organizer-ai-folder-size-input');
        if (parseInt($input.val(), 10) !== position) $input.val(position);
        $box.find('.NB-organizer-ai-folder-size-text').empty().append(words.nodes);
        $box.toggleClass('NB-hidden', this.form.level == 'tidy');
        var context = this.fill_folder_size_context($box, sites);
        $input.attr('aria-valuetext', context ? interpolate(pgettext(
            'what a screen reader says for the folder size slider: the size it is set to, then which folders are over that size now',
            '%(size)s. %(folders)s'), { size: words.text, folders: context }, true) : words.text);
    },

    // The line under the slider: which of the reader's folders are over the size now, largest first,
    // naming up to FOLDER_SIZE_NAMES. Out of sight in the same grid cell sit what it says at every
    // other stop, each with three rows for names (two on a phone; reader.css and mobile.css), so the
    // box keeps the height of the tallest and doesn't change as the slider moves. The names take
    // every row the box keeps under this stop's sentence; only when they still don't fit do long
    // names give way with an ellipsis, and then it names fewer. It can only measure once the box is
    // on the page and showing (show_screen fills it again then), and until then the names have the
    // stylesheets' rows. Returns the line as text, for the slider's value text.
    fill_folder_size_context: function ($box, sites) {
        var $context = $box.find('.NB-organizer-ai-folder-size-context');
        var $now = $context.children('.NB-organizer-ai-folder-size-now');

        var size = NEWSBLUR.ReaderOrganizerAI.FOLDER_SIZE;
        var stops = _.range(size.min, size.max + 1, size.step).concat([0]);
        var others = _.compact(_.map(stops, _.bind(function (stop) { return this.folder_size_context(stop, 1); }, this)));
        var rooms = _.uniq(others, false, function (other) { return other.head + (other.names ? ' …' : ''); });
        var signature = _.map(rooms, function (room) { return room.head + (room.names ? ' …' : ''); }).join('\n');
        if (signature != $context.data('rooms')) {
            $context.data('rooms', signature).children('.NB-organizer-ai-folder-size-context-room').remove();
            _.each(rooms, _.bind(function (room) {
                $context.append($.make('div', { className: 'NB-organizer-ai-folder-size-context-room' }, this.make_folder_size_context(room)));
            }, this));
        }
        var reserved = _.max(_.map($context.children('.NB-organizer-ai-folder-size-context-room').get(), function (room) {
            return room.getBoundingClientRect().height;
        }).concat([0]));

        // The names grow into the rows left under the sentence, which is never fewer than they had in
        // the room for this stop (three, or two on a phone, by the stylesheets).
        var fill_rows = function ($names) {
            var names = $names[0];
            var line = names && parseFloat(window.getComputedStyle(names).lineHeight);
            if (!line || !reserved) return;
            var head = $names.prev('.NB-organizer-ai-folder-size-head')[0];
            var rows = Math.floor((reserved - head.getBoundingClientRect().height + 1) / line);
            if (rows > Math.round(names.clientHeight / line)) names.style.height = rows * line + 'px';
        };
        // The names overflow their rows, or a sentence that names a folder ("Your largest folder is")
        // the height the box keeps.
        var overflows = function ($names) {
            var names = $names[0];
            if (names) return names.clientHeight > 0 && names.scrollHeight > names.clientHeight + 1;
            return reserved > 0 && $now[0].getBoundingClientRect().height > reserved + 1;
        };
        // Full names first, wrapping over the rows; then each name kept to a row, cut when it is
        // longer; then to half a row; and only then fewer names.
        var context = null;
        for (var shown = NEWSBLUR.ReaderOrganizerAI.FOLDER_SIZE_NAMES; shown >= 1; shown--) {
            context = this.folder_size_context(sites, shown);
            $now.empty().append(context ? this.make_folder_size_context(context) : []);
            var $names = $now.find('.NB-organizer-ai-folder-size-names');
            fill_rows($names);
            $now.addClass('NB-organizer-ai-folder-size-wrap');
            if (!overflows($names)) break;
            $now.removeClass('NB-organizer-ai-folder-size-wrap');
            if (!overflows($names) || !$names.length) break;
            $names.addClass('NB-organizer-ai-folder-size-names-tight');
            if (!overflows($names) || context.listed <= 1) break;
        }
        return context && context.text;
    },

    // The line's nodes: its sentence, then for folders over the size a block that names them, three
    // rows tall (two on a phone) unless fill_folder_size_context gives it more.
    make_folder_size_context: function (context) {
        return [
            $.make('div', { className: 'NB-organizer-ai-folder-size-head' }, context.head_nodes),
            context.names && $.make('div', { className: 'NB-organizer-ai-folder-size-names' }, context.names)
        ];
    },

    // What the line under the slider says for `sites` (0 is no limit), naming at most `shown`
    // folders, as {head, head_nodes, names, listed, text}, or null for nothing to say. It counts the
    // folders as the lock list does: the sites directly in each, as they are now, leaving out locked
    // folders and those inside them, and a team's folders no run covers, since the AI won't touch them.
    folder_size_context: function (sites, shown) {
        // A team's folder no run covers is locked in the team's setup (apps/reorganize/views.py
        // TeamReviewInputs), so it is left out here with the locked ones.
        var open = _.reject(this.folder_rows || [], function (row) { return row.lock; });
        open = _.sortBy(open, function (row) { return -row.sites; });
        if (!open.length) return null;

        var head;
        if (!sites) {
            if (!open[0].sites) return null;
            // On the team's run the folders are the team's.
            var largest = this.scope == 'team'
                ? pgettext('under the folder size slider when the team\'s folders have no size limit; the folder is its name, then how many sites are in it',
                    "The team's largest folder is %(folder)s.")
                : pgettext('under the folder size slider when folders have no size limit; the folder is its name, then how many sites are in it',
                    'Your largest folder is %(folder)s.');
            var item = this.folder_size_item(open[0]);
            return {
                head: interpolate(largest, { folder: item.text }, true),
                head_nodes: NEWSBLUR.utils.interpolate_nodes(largest, { folder: item.node }),
                names: null,
                listed: 1,
                text: interpolate(largest, { folder: item.text }, true)
            };
        }

        var over = _.filter(open, function (row) { return row.sites > sites; });
        var size_text = Inflector.commas(sites);
        if (!over.length) {
            head = interpolate(this.scope == 'team'
                ? pgettext('under the folder size slider: none of the team\'s folders holds more sites than the size, a number of sites',
                    "None of the team's folders is over %(size)s now.")
                : pgettext('under the folder size slider: no folder holds more sites than the size, a number of sites',
                    'None of your folders is over %(size)s now.'), { size: size_text }, true);
            return { head: head, head_nodes: [document.createTextNode(head)], names: null, listed: 0, text: head };
        }
        head = interpolate(npgettext('under the folder size slider: how many folders hold more sites than the size, a number of sites, before their names',
            '%(count)s folder is over %(size)s now:', '%(count)s folders are over %(size)s now:', over.length),
            { count: Inflector.commas(over.length), size: size_text }, true);
        var items = _.map(over.slice(0, shown), _.bind(this.folder_size_item, this));
        var more = over.length - items.length;
        if (more) {
            var more_text = interpolate(npgettext('the last item of a list of folders, after the folders it names: how many more there are',
                '%(count)s more', '%(count)s more', more), { count: Inflector.commas(more) }, true);
            items.push({ text: more_text, node: $.make('span', { className: 'NB-organizer-ai-folder-size-more' }).text(more_text)[0] });
        }
        var list = this.list_parts(_.pluck(items, 'text'));
        return {
            head: head,
            head_nodes: [document.createTextNode(head)],
            names: this.list_nodes(list, _.pluck(items, 'node')),
            listed: items.length - (more ? 1 : 0),
            text: head + ' ' + _.map(list, function (part) { return part.value; }).join('')
        };
    },

    // A folder in the line under the slider: its name, as the review writes a nested folder's path,
    // and how many sites are directly in it, as the lock list counts them. A name too long for a row
    // gives way with an ellipsis, never its count.
    folder_size_item: function (row) {
        var message = pgettext('a folder in a list: its name, then how many sites are directly in it', '%(folder)s (%(count)s)');
        var name = row.path.join(' › ');
        var count = Inflector.commas(row.sites);
        var words = function (part) { return $.make('span', { className: 'NB-organizer-ai-folder-size-item-words' }, part)[0]; };
        return {
            text: interpolate(message, { folder: name, count: count }, true),
            node: $.make('span', { className: 'NB-organizer-ai-folder-size-item', title: name }, NEWSBLUR.utils.interpolate_nodes(message, {
                folder: $.make('bdi', { className: 'NB-organizer-ai-folder-size-item-name' }).text(name)[0],
                count: words(count)
            }, words))[0]
        };
    },

    // list_parts' list as nodes, each item one of `nodes`, so a row never starts or ends with a joining
    // mark or word alone: the punctuation a joining piece starts with ("," and "、") stays with the
    // item before it, and a joining word written without a space after it ("و" in Arabic, "และ" in
    // Thai, "和" in Chinese) with the item after it. Rows break only at the spaces between.
    list_nodes: function (parts, nodes) {
        var out = [];
        var carry = null;
        var unit = function (children) {
            return $.make('span', { className: 'NB-organizer-ai-folder-size-unit' }, children)[0];
        };
        _.each(parts, function (part) {
            if (part.type == 'element') {
                out.push(carry ? unit([carry, nodes[part.index]]) : nodes[part.index]);
                carry = null;
                return;
            }
            var pieces = part.value.match(/^(\s*)(\p{P}*)(.*?)(\s*)$/u);
            var lead = pieces[1], marks = pieces[2], word = pieces[3], trail = pieces[4];
            if (marks && out.length) {
                out.push(unit([out.pop(), document.createTextNode(lead + marks)]));
            } else if (lead + marks) {
                out.push(document.createTextNode(lead + marks));
            }
            if (word && !trail) {
                carry = document.createTextNode(word);
            } else if (word + trail) {
                out.push(document.createTextNode(word + trail));
            }
        });
        if (carry) out.push(carry);
        return out;
    },

    // `texts` joined the way the page's language joins a list ("A, B and C"), as Intl.ListFormat's
    // parts: {type: "element", index, value} for each text and {type: "literal", value} between
    // them. Commas where the browser can't say.
    list_parts: function (texts) {
        var lang = document.documentElement.lang || undefined;
        if (typeof Intl.ListFormat != 'function') {
            return _.flatten(_.map(texts, function (text, index) {
                var element = { type: 'element', index: index, value: text };
                return index ? [{ type: 'literal', value: ', ' }, element] : [element];
            }));
        }
        var keys = _.map(texts, function (text, index) { return String(index); });
        return _.map(new Intl.ListFormat(lang, { style: 'long', type: 'conjunction' }).formatToParts(keys), function (part) {
            if (part.type != 'element') return { type: 'literal', value: part.value };
            var index = parseInt(part.value, 10);
            return { type: 'element', index: index, value: texts[index] };
        });
    },

    // A folder size in words, as plain text and as nodes with the count in bold, the way the value
    // under NewsBlur's other sliders shows its number. 0 is no limit.
    folder_size_words: function (sites) {
        var message = sites
            ? ngettext('Split folders over %(count)s site', 'Split folders over %(count)s sites', sites)
            : gettext("Don't split folders for their size");
        var count = Inflector.commas(sites);
        return {
            text: interpolate(message, { count: count }, true),
            nodes: NEWSBLUR.utils.interpolate_nodes(message, { count: $.make('b').text(count) })
        };
    },

    // The propose button's state and the lines under it: what is sent, the limits, and any error.
    update_setup_notes: function () {
        if (!this.$setup_notes) return;
        var site_count = this.setup_site_count();
        var limits = this.limits || {};
        var refusal = this.propose_refusal(site_count);
        var notes = [];

        var error = this.setup_error_code();
        if (error) {
            notes.push($.make('div', { className: 'NB-organizer-ai-error', role: 'alert' }).text(this.setup_error_text(error)));
        }
        var asking = this.scope == 'team' && this.set_aside_offer;
        if (asking) notes.push(this.make_set_aside_question(this.set_aside_offer));
        if (refusal) {
            notes.push($.make('p', { className: 'NB-organizer-ai-note NB-organizer-ai-note-limit' }).text(refusal));
        } else {
            // On the team's run any owner or manager may apply it.
            notes.push($.make('p', { className: 'NB-organizer-ai-note' }).text(interpolate(this.scope == 'team' ? ngettext(
                "Sends the names, addresses and recent headlines of %(count)s site to the AI model. Nothing changes until it's approved.",
                "Sends the names, addresses and recent headlines of %(count)s sites to the AI model. Nothing changes until it's approved.",
                site_count) : ngettext(
                "Sends the names, addresses and recent headlines of %(count)s site to the AI model. Nothing changes until you approve it.",
                "Sends the names, addresses and recent headlines of %(count)s sites to the AI model. Nothing changes until you approve it.",
                site_count), { count: Inflector.commas(site_count) }, true)));
        }
        if (this.limits && !limits.can_apply && !refusal) {
            notes.push($.make('p', { className: 'NB-organizer-ai-note' }).text(this.monthly_limit_sentence(limits.limit)));
        }
        // On the team's run, a new start asks before the ready proposal is set aside, and an applied
        // one keeps its undo in the team's Activity.
        if (this.scope != 'team' && this.proposal && this.proposal.status == 'ready') {
            notes.push($.make('p', { className: 'NB-organizer-ai-note' }, gettext('Proposing again replaces the proposal you are reviewing.')));
        }
        // The dialog shows only the latest proposal (MReorganizeProposal.current in
        // apps/reorganize/models.py), so a new one takes the applied screen and its undo with it.
        if (this.scope != 'team' && this.proposal && this.proposal.status == 'applied' && this.proposal.can_undo) {
            notes.push($.make('p', { className: 'NB-organizer-ai-note' }, gettext('Once you propose again, your last reorganization can no longer be undone.')));
        }

        this.$setup_notes.empty().append(notes);
        var held = !!refusal || this.proposing || !!asking;
        this.$propose.toggleClass('NB-disabled', held)
            .prop('disabled', held)
            .text(this.proposing ? gettext('Proposing...') : gettext('Propose changes'));
    },

    setup_error_code: function () {
        if (this.error_code) return this.error_code;
        if (this.proposal && this.proposal.status == 'failed') return this.proposal.error || 'run_failed';
        return null;
    },

    // The setup screen's error: a run of the team's that failed says why in words of its own
    // (run_error_message), any other code as error_message says it.
    setup_error_text: function (code) {
        var proposal = this.proposal;
        if (!this.error_code && this.is_team_proposal() && proposal.status == 'failed') return this.run_error_message(code, proposal);
        return this.error_message(code);
    },

    // Why a proposal can't be started now, as a sentence, or null.
    propose_refusal: function (site_count) {
        var limits = this.limits;
        if (!limits) return gettext('Loading...');
        // A manager's own status counts the team run they started as theirs (limits.running), while
        // their own proposal isn't working: that run is the team's, and shows under Team folders.
        if (limits.running && this.scope != 'team' && this.team_run && !(this.proposal && this.proposal.status == 'working')) {
            return gettext('Your team proposal is being made. You can follow it under Team folders.');
        }
        if (limits.running) return this.error_message('already_running');
        if (limits.remaining <= 0) {
            var next_date = limits.next_date && this.format_date(limits.next_date, limits.period == 'day');
            if (limits.period == 'month') {
                return next_date
                    ? interpolate(gettext("You've had this month's proposal. The next one is available on %(date)s."), { date: next_date }, true)
                    : gettext("You've had this month's proposal.");
            }
            return next_date
                ? interpolate(ngettext(
                    "You've made %(count)s proposal in the last day. The next one is available on %(date)s.",
                    "You've made %(count)s proposals in the last day. The next one is available on %(date)s.",
                    limits.limit), { count: Inflector.commas(limits.limit), date: next_date }, true)
                : interpolate(ngettext(
                    "You've made %(count)s proposal in the last day.",
                    "You've made %(count)s proposals in the last day.",
                    limits.limit), { count: Inflector.commas(limits.limit) }, true);
        }
        if (!site_count) {
            return this.scope == 'team'
                ? gettext('Every team site is in a folder that is locked or left out. Unlock a folder so the AI has sites to look at.')
                : gettext('Every site is in a folder you left out. Open a folder so the AI has sites to look at.');
        }
        return null;
    },

    monthly_limit_sentence: function (limit) {
        if (limit == 1) {
            return gettext('You get one proposal a month. Applying one needs Premium Archive.');
        }
        return interpolate(ngettext(
            "You get %(count)s proposal a month. Applying one needs Premium Archive.",
            "You get %(count)s proposals a month. Applying one needs Premium Archive.",
            limit), { count: Inflector.commas(limit) }, true);
    },

    // On the team's run, a ready proposal waits for the team, so a new start first asks before it is
    // set aside (ask_set_aside), and names it only once the reader has said yes to that one.
    propose: function (set_aside) {
        if (this.proposing || this.propose_refusal(this.setup_site_count())) return;
        if (this.scope == 'team' && !set_aside && this.proposal && this.proposal.status == 'ready') {
            this.ask_set_aside(this.proposal);
            return;
        }
        this.proposing = true;
        this.error_code = null;
        this.set_aside_offer = null;
        this.clear_notice();
        this.update_setup_notes();
        this.fill_scope_switch();

        var form = this.form;
        var scope_count = this.scope_count;
        var options = {
            level: form.level,
            find_dead: form.find_dead,
            instructions: form.instructions,
            find_sites: form.find_sites,
            site_amount: form.site_amount,
            max_folder_sites: form.max_folder_sites
        };
        if (this.scope == 'team') {
            options.scope = 'team';
            if (set_aside) options.set_aside = set_aside;
        }
        // An answer about the team's folders the reader has left since (leave_team_run) shows nothing, but the start is
        // over either way, so the switch is let go.
        this.model.reorganize_propose(options, _.bind(function (data) {
            this.proposing = false;
            if (scope_count != this.scope_count) {
                this.fill_scope_switch();
                return;
            }
            this.update(data);
        }, this), _.bind(function (data) {
            this.proposing = false;
            this.fill_scope_switch();
            if (scope_count != this.scope_count) return;
            if (this.closed) return;
            if (data && data.limits) this.limits = data.limits;
            var reason = this.refusal_reason(data);
            if (this.scope == 'team' && this.is_team_refusal(data)) {
                this.leave_team_run(reason);
                return;
            }
            if (reason == 'already_running') {
                // The team's run someone else started shows on its progress screen, with who.
                if (data.running_by && !this.is_me(data.running_by)) {
                    this.show_notice(this.running_by_sentence(data.running_by));
                }
                this.load_status();
                return;
            }
            // A ready proposal of the team's the reader hasn't seen here: shown, with the question.
            if (this.scope == 'team' && reason == 'proposal_waiting' && _.isObject(data.proposal)) {
                this.set_proposal(data.proposal);
                this.revisiting_setup = true;
                this.ask_set_aside(data.proposal);
                return;
            }
            // A refusal the fresh limits already explain, like this month's proposal being used, shows once.
            this.error_code = this.propose_refusal(this.setup_site_count()) ? null : ((data && data.reason) || 'request_failed');
            this.update_setup_notes();
        }, this));
    },

    // "Start a new proposal?" on the setup screen, naming the team's ready proposal `proposal` and
    // who made it. Only a yes sends its id as set_aside (confirm_set_aside).
    ask_set_aside: function (proposal) {
        this.set_aside_offer = proposal;
        if (this.screen == 'setup') {
            this.update_setup_notes();
        } else {
            this.render();
        }
    },

    confirm_set_aside: function () {
        var offer = this.set_aside_offer;
        if (!offer) return;
        this.propose(offer.id);
    },

    cancel_set_aside: function () {
        this.set_aside_offer = null;
        this.update_setup_notes();
    },

    set_aside_question: function (proposal) {
        var made_by = proposal.made_by;
        if (this.is_me(made_by)) {
            return gettext('Start a new proposal? The one you made, with the choices made on it, will be set aside.');
        }
        if (_.isObject(made_by) && made_by.username) {
            return interpolate(gettext('Start a new proposal? The one %(name)s made, with the choices made on it, will be set aside.'),
                { name: made_by.username }, true);
        }
        return gettext('Start a new proposal? The one waiting, with the choices made on it, will be set aside.');
    },

    make_set_aside_question: function (proposal) {
        return $.make('div', { className: 'NB-organizer-ai-question NB-organizer-ai-set-aside', role: 'group' }, [
            $.make('p', { className: 'NB-organizer-ai-question-text NB-organizer-ai-set-aside-text' }).text(this.set_aside_question(proposal)),
            $.make('div', { className: 'NB-organizer-ai-buttons' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-grey',
                    'data-ai-action': 'review-waiting'
                }, gettext('Review it')),
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-green',
                    'data-ai-action': 'set-aside'
                }, gettext('Start a new proposal'))
            ])
        ]);
    },

    // Who is making the team's proposal, from `running_by` or the summary's made_by or revised_by.
    running_by_sentence: function (person) {
        return interpolate(gettext('%(name)s is making a proposal.'), { name: person.username }, true);
    },

    // =========
    // = Locks =
    // =========

    // The reader's folders as the server lists them (setup in apps/reorganize/review.py):
    // alphabetical, each followed by the folders nested in it, with the sites directly in each and
    // its lock.
    make_folder_list: function () {
        this.folder_rows = this.setup ? this.setup.folders : [];
        this.folder_row_locks = {};
        _.each(this.folder_rows, _.bind(function (row) { this.folder_row_locks[JSON.stringify(row.path)] = row.lock; }, this));
        // The list is as tall as the options beside it (reader.css .NB-organizer-ai-setup). For someone on
        // a team, the team's folder comes first, as their feed list pins it (make_team_folder_row).
        var team_folder = this.setup && this.setup.team_folder;
        return $.make('div', { className: 'NB-organizer-ai-folders' }, [
            _.isObject(team_folder) && this.make_team_folder_row(team_folder)
        ].concat(_.map(this.folder_rows, _.bind(this.make_folder_row, this))));
    },

    // The team's top level folder on the reader's own Set up (team_folder in the setup,
    // apps/reorganize/teams.py setup_team_folder): one locked row that says why, with no toggle, since
    // a person's own run never sees a team folder. It is no row of folder_rows, so it has no index, no
    // lock of the reader's own names it (own_lock_paths), and the line under the folder size slider
    // leaves it out.
    make_team_folder_row: function (team_folder) {
        var $row = $.make('div', { className: 'NB-organizer-ai-folder NB-organizer-ai-folder-skip' }, [
            $.make('span', { className: 'NB-organizer-ai-folder-icon-wrap' }, [$.favicon_el('river:' + team_folder.name, {
                image_class: 'NB-organizer-ai-folder-icon',
                emoji_class: 'NB-organizer-ai-folder-icon NB-folder-emoji',
                colored_class: 'NB-organizer-ai-folder-icon NB-folder-icon-colored'
            })]),
            $.make('span', { className: 'NB-organizer-ai-folder-title', dir: 'auto' }).text(team_folder.name),
            $.make('span', { className: 'NB-organizer-ai-folder-count' }).text(Inflector.commas(team_folder.sites || 0)),
            $.make('span', { className: 'NB-organizer-ai-locked-with-parent' }, [
                $.make('span', { className: 'NB-organizer-ai-lock-icon' }),
                gettext('Team folders are organized by your team')
            ])
        ]);
        $row.css({ 'padding-inline-start': '8px' });
        return $row;
    },

    // A folder whose parent is locked says so instead of offering its own toggle, since the parent's
    // lock covers it whatever its own.
    make_folder_row: function (folder, index) {
        // On the team's run a folder no run covers shows why in its lock's place (make_left_out_row).
        var left_out = this.scope == 'team' ? this.left_out_reason(folder.path) : null;
        if (left_out) return this.make_left_out_row(folder, index, left_out);
        var parent_locked = folder.lock == 'inherited' ||
            (folder.lock == 'own' && !!this.folder_row_locks[JSON.stringify(folder.path.slice(0, -1))]);
        var $icon = $.favicon_el('river:' + folder.name, {
            image_class: 'NB-organizer-ai-folder-icon',
            emoji_class: 'NB-organizer-ai-folder-icon NB-folder-emoji',
            colored_class: 'NB-organizer-ai-folder-icon NB-folder-icon-colored'
        });

        // A team's "keep" lock shows as locked of its own, like the "skip" lock the toggle makes
        // (setup_locks in apps/reorganize/views.py).
        var $row = $.make('div', {
            className: 'NB-organizer-ai-folder' + (folder.lock ? ' NB-organizer-ai-folder-skip' : ''),
            'data-index': index
        }, [
            $.make('span', { className: 'NB-organizer-ai-folder-icon-wrap' }, [$icon]),
            $.make('span', { className: 'NB-organizer-ai-folder-title', dir: 'auto' }).text(folder.name),
            $.make('span', { className: 'NB-organizer-ai-folder-count' }).text(Inflector.commas(folder.sites)),
            parent_locked
                ? $.make('span', { className: 'NB-organizer-ai-locked-with-parent' }, [
                    $.make('span', { className: 'NB-organizer-ai-lock-icon' }),
                    gettext('Locked with parent')
                ])
                : this.make_lock_toggle(folder.lock == 'own')
        ]);
        $row.css({ 'padding-inline-start': (8 + folder.depth * 22) + 'px' });
        return $row;
    },

    // A team folder no run covers (`left_out` in the team's status, `reason`), in its place: shown
    // as left alone, with why instead of a lock, since it takes none.
    make_left_out_row: function (folder, index, reason) {
        var why = this.left_out_text(reason);
        var $row = $.make('div', {
            className: 'NB-organizer-ai-folder NB-organizer-ai-folder-skip NB-organizer-ai-folder-left-out',
            'data-index': index,
            title: why.title
        }, [
            $.make('span', { className: 'NB-organizer-ai-folder-icon-wrap' }, [$.favicon_el('river:' + folder.name, {
                image_class: 'NB-organizer-ai-folder-icon',
                emoji_class: 'NB-organizer-ai-folder-icon NB-folder-emoji',
                colored_class: 'NB-organizer-ai-folder-icon NB-folder-icon-colored'
            })]),
            $.make('span', { className: 'NB-organizer-ai-folder-title', dir: 'auto' }).text(folder.name),
            $.make('span', { className: 'NB-organizer-ai-folder-count' }).text(Inflector.commas(folder.sites)),
            $.make('span', { className: 'NB-organizer-ai-locked-with-parent NB-organizer-ai-left-out-note' }, [
                $.make('span', { className: 'NB-organizer-ai-lock-icon' }),
                why.note
            ])
        ]);
        $row.css({ 'padding-inline-start': (8 + folder.depth * 22) + 'px' });
        return $row;
    },

    // Why a team folder is left out, short for its row and in full for its title.
    left_out_text: function (reason) {
        if (reason == 'audience') {
            return {
                note: gettext('Shared with chosen teammates'),
                title: gettext('Shared with chosen teammates, so the AI leaves this folder and its sites alone.')
            };
        }
        return {
            note: gettext('Read personally or with read receipts'),
            title: gettext('Read personally or with read receipts, so the AI leaves this folder and its sites alone.')
        };
    },

    // A folder's lock, on the setup screen's folder list and on the review screen's cards: one button
    // that switches the folder between unlocked and locked. Locked is the "skip" lock in
    // apps/reorganize/plan.py: the AI never sees the folder or the sites in it. `attributes` are the
    // button's own, like the data-review action the review screen reads.
    //
    // The button sits in a slot as wide as its locked face, measured by an invisible copy of that face
    // in the same grid cell (reader.css), so "Locked" appearing in any language never moves the
    // folder's name or count.
    make_lock_toggle: function (is_locked, attributes) {
        var faces = function (show_label) {
            return [
                $.make('span', { className: 'NB-organizer-ai-lock-toggle-icon' }),
                show_label && $.make('span', { className: 'NB-organizer-ai-lock-toggle-label' },
                    pgettext('the state of a folder, an adjective on its lock toggle button', 'Locked'))
            ];
        };
        var $button = $.make('button', _.extend({
            type: 'button',
            className: 'NB-organizer-ai-lock-toggle' + (is_locked ? ' NB-organizer-ai-lock-toggle-locked' : ''),
            'aria-pressed': is_locked ? 'true' : 'false',
            title: is_locked ? gettext('The AI leaves this folder and its sites alone.') : gettext('Lock this folder')
        }, attributes), faces(is_locked));
        // Unlocked, the open lock alone would leave the button without a name.
        if (!is_locked) $button.attr('aria-label', gettext('Lock this folder'));
        return $.make('span', { className: 'NB-organizer-ai-lock-slot' }, [
            $.make('span', {
                className: 'NB-organizer-ai-lock-toggle NB-organizer-ai-lock-toggle-locked NB-organizer-ai-lock-sizer',
                'aria-hidden': 'true'
            }, faces(true)),
            $button
        ]);
    },

    // The toggle flips at once; the rows inside the folder and the counts follow the server's answer
    // (save_locks).
    toggle_lock: function (index) {
        var row = this.folder_rows[index];
        if (!row) return;
        var locked = row.lock != 'own';
        var paths = this.lock_paths_with(row.path, locked);
        this.set_own_lock(row.path, locked);
        var $row = $('.NB-organizer-ai-folder[data-index="' + index + '"]', this.$folder_list);
        var $slot = $row.find('.NB-organizer-ai-lock-slot');
        var had_focus = $.contains($slot[0], document.activeElement);
        var $toggle = this.make_lock_toggle(locked);
        $slot.replaceWith($toggle);
        $row.toggleClass('NB-organizer-ai-folder-skip', locked);
        if (had_focus) $('button.NB-organizer-ai-lock-toggle', $toggle).focus();
        this.save_locks(paths);
    },

    // The folders locked by a lock of their own, as the setup list has them: every lock the dialog
    // saves is one of these (a folder inside a locked folder is covered by its parent's).
    own_lock_paths: function () {
        return _.pluck(_.where(this.setup ? this.setup.folders : [], { lock: 'own' }), 'path');
    },

    // The locks to save once the folder at `path` is locked or unlocked. Locking a folder also drops
    // the locks inside it, since its own lock now covers them.
    lock_paths_with: function (path, is_locked) {
        var keeps = function (locked_path) {
            var is_inside = locked_path.length >= path.length && _.isEqual(locked_path.slice(0, path.length), path);
            return is_locked ? !is_inside : !_.isEqual(locked_path, path);
        };
        var paths = _.filter(this.own_lock_paths(), keeps);
        if (is_locked) paths.push(path);
        return paths;
    },

    // The lock list as the reader just left it, until the server's answer brings the setup again:
    // the folder at `path` locked by a lock of its own or not, and, locked, the folders inside it
    // locked with it.
    set_own_lock: function (path, is_locked) {
        _.each(this.setup ? this.setup.folders : [], function (row) {
            if (_.isEqual(row.path, path)) {
                row.lock = is_locked ? 'own' : null;
            } else if (is_locked && row.path.length > path.length && _.isEqual(row.path.slice(0, path.length), path)) {
                row.lock = 'inherited';
            }
        });
    },

    // Sites the AI is sent with the locks as they are (sites_sent in apps/reorganize/review.py).
    setup_site_count: function () {
        return this.setup ? this.setup.sites_sent : 0;
    },

    // Saves `skip`, the folders locked by a lock of their own, in order, and only the answer to the
    // latest one is shown, so quick changes never flicker. With a ready proposal the answer carries
    // its review under the new locks too (save_locks in apps/reorganize/views.py), which the review
    // screen draws (take_review).
    save_locks: function (skip) {
        var save_number = ++this.lock_save_count;
        var scope_count = this.scope_count;
        var is_team = this.scope == 'team';
        var proposal_id = this.proposal && this.proposal.status == 'ready' ? this.proposal.id : null;
        this.pending_lock_saves += 1;
        if (proposal_id) this.review_requests += 1;
        // Every lock the dialog saves is "skip", so the "keep" list always goes out empty. The team's
        // run keeps each of the team's "keep" locks that is still locked as a "keep" lock, since the
        // locks are every owner's and manager's and the server clears a list sent empty.
        var keep = [];
        if (is_team) {
            var has = function (paths, path) { return _.any(paths, function (other) { return _.isEqual(other, path); }); };
            keep = _.filter(this.team_locks ? this.team_locks.keep : [], function (path) { return has(skip, path); });
            skip = _.reject(skip, function (path) { return has(keep, path); });
        }
        this.model.reorganize_save_locks(keep, skip, _.bind(function (data) {
            if (proposal_id) this.review_requests -= 1;
            // An answer about the scope the reader has left changes nothing here (reset_run).
            if (scope_count != this.scope_count) return;
            this.pending_lock_saves -= 1;
            if (this.closed) return;
            if (save_number == this.lock_save_count) {
                if (this.error_code == 'locks_failed') this.error_code = null;
                if (data.setup) {
                    // A lock save's setup has no team band, since it reads no seat (save_locks in
                    // apps/reorganize/views.py), and a lock never changes the team's folder, so the
                    // band on screen stays.
                    var team_folder = this.setup && this.setup.team_folder;
                    this.setup = data.setup;
                    if (team_folder && !_.has(data.setup, 'team_folder')) this.setup.team_folder = team_folder;
                }
                if (is_team && data.locks) this.team_locks = this.read_team_locks(data.locks);
                this.refresh_folder_list();
            }
            this.take_review(proposal_id, data.review);
            this.update_review_error();
            this.check_save_waiters();
        }, this), _.bind(function (data) {
            if (proposal_id) this.review_requests -= 1;
            if (scope_count != this.scope_count) return;
            this.pending_lock_saves -= 1;
            this.cancel_save_waiters();
            if (this.closed || save_number != this.lock_save_count) return;
            if (is_team && this.is_team_refusal(data)) {
                this.leave_team_run(data.reason);
                return;
            }
            this.error_code = 'locks_failed';
            this.load_status();
        }, this), proposal_id, proposal_id && this.wants_preview(), is_team ? 'team' : null);
    },

    // Rebuilt in place, keeping the scroll position and the keyboard focus on the row it was in.
    refresh_folder_list: function () {
        if (this.screen != 'setup' || !this.$folder_list) return;
        var scroll_top = this.$folder_list.scrollTop();
        var $focused_row = $(document.activeElement).closest('.NB-organizer-ai-folder');
        var focus_index = $.contains(this.$folder_list[0], document.activeElement) ? $focused_row.data('index') : null;
        var $list = this.make_folder_list();
        this.$folder_list.replaceWith($list);
        this.$folder_list = $list.scrollTop(scroll_top);
        if (focus_index != null) {
            $('.NB-organizer-ai-folder[data-index="' + focus_index + '"] button.NB-organizer-ai-lock-toggle', $list).focus();
        }
        // Locked folders don't count toward the line under the folder size slider.
        this.fill_folder_size();
        this.update_setup_notes();
    },

    // ===================
    // = Progress screen =
    // ===================

    make_progress_screen: function () {
        this.progress_id = this.proposal.id;
        var is_team = this.is_team_proposal();
        var starter = is_team && this.progress_starter();
        var $screen = $.make('div', { className: 'NB-organizer-ai-center NB-organizer-ai-progress' }, [
            $.make('h3', { className: 'NB-organizer-ai-center-title' }, this.proposal.revises
                ? gettext('AI is revising the proposal')
                : (is_team ? gettext("AI is looking through the team's sites") : gettext('AI is looking through your sites'))),
            starter && this.write_text($.make('p', { className: 'NB-organizer-ai-center-text NB-organizer-ai-progress-by' }), starter),
            $.make('div', {
                className: 'NB-organizer-ai-progress-track',
                role: 'progressbar',
                'aria-label': gettext('Progress'),
                'aria-valuemin': 0
            }, [
                $.make('div', { className: 'NB-organizer-ai-progress-bar' })
            ]),
            $.make('ol', { className: 'NB-organizer-ai-checklist' })
        ]);
        this.fill_progress($screen);
        return $screen;
    },

    update_progress: function () {
        this.fill_progress(this.$screen);
    },

    // Who started the team's run on screen, or who asked for its revision and what they asked for,
    // as [message, names] for write_text, or null for an account deleted since.
    progress_starter: function () {
        var proposal = this.proposal;
        if (proposal.revises) {
            var reviser = proposal.revised_by;
            var request = proposal.revision_request || '';
            if (this.is_me(reviser)) return [gettext('You asked for this change: “%(request)s”'), { request: request }];
            if (_.isObject(reviser) && reviser.username) {
                return [gettext('%(name)s asked for this change: “%(request)s”'), { name: reviser.username, request: request }];
            }
            return null;
        }
        var made_by = proposal.made_by;
        if (this.is_me(made_by)) return gettext('You started this proposal.');
        if (_.isObject(made_by) && made_by.username) return [gettext('%(name)s started this proposal.'), { name: made_by.username }];
        return null;
    },

    fill_progress: function ($screen) {
        var progress = this.proposal.progress || {};
        var done = progress.done || 0;
        var total = progress.total || 0;
        var fraction = total ? Math.min(1, done / total) : 0;

        $('.NB-organizer-ai-progress-track', $screen).attr({
            'aria-valuemax': total || 1,
            'aria-valuenow': total ? done : 0
        });
        $('.NB-organizer-ai-progress-bar', $screen).css({ width: Math.max(2, Math.round(fraction * 100)) + '%' });

        // The run's steps, each done, current or still to come, as the server works them out from
        // the run's reports (progress_steps in apps/reorganize/review.py).
        $('.NB-organizer-ai-checklist', $screen).empty().append(_.map(this.proposal.progress_steps || [], _.bind(function (step) {
            return $.make('li', {
                className: 'NB-organizer-ai-checklist-item NB-organizer-ai-checklist-' + step.state,
                'aria-current': step.state == 'current' ? 'step' : null
            }, [
                $.make('span', { className: 'NB-organizer-ai-checklist-icon' }),
                $.make('span').text(this.progress_step_label(step))
            ]);
        }, this)));
    },

    // A step of the run in words, by its code (progress_steps in apps/reorganize/review.py).
    progress_step_label: function (step) {
        if (step.step == 'reading') {
            var count = step.count || 0;
            return interpolate(ngettext("Reading %(count)s site", "Reading %(count)s sites", count),
                { count: Inflector.commas(count) }, true);
        }
        var labels = {
            // On the team's run the reviser may be a teammate.
            making_change: this.is_team_proposal() ? gettext('Making the change') : gettext('Making your change'),
            sketching: gettext('Sketching folders'),
            sorting: gettext('Sorting sites into folders'),
            dead: gettext('Checking for dead sites'),
            finding_sites: gettext('Finding sites to add'),
            choosing_sites: gettext('Choosing sites for each folder'),
            icons: gettext('Choosing folder icons'),
            assembling: gettext('Putting the proposal together')
        };
        return labels[step.step] || '';
    },

    // =================
    // = Review screen =
    // =================

    // The review is worked out on the server (Review in apps/reorganize/review.py) and arrives as a
    // ready proposal's `review`: every move, folder change, dead site and suggested site with what
    // its rows show, the cards By folder lists, the tallies, Folders after and the Final preview.
    // Every move is listed twice, under Arriving in the folder it enters and under Leaving in the
    // folder it leaves, and either side can stop it. The screen is built once per proposal, and each
    // review that arrives rewrites only the rows, cards and counts whose state changed
    // (render_review).
    //
    // A click flips the control it was on at once (flip_control) and queues what the reader did as
    // an intent (apps/reorganize/intents.py). The intents go out one request at a time, all that are
    // queued together (send_decisions), and each answer brings the review worked out again, which is
    // drawn once nothing newer is waiting.

    make_review_screen: function () {
        var proposal = this.proposal;
        if (this.review_for != proposal.id) {
            this.review_for = proposal.id;
            this.pending_actions = [];
            // A team's proposal: the version of the choices this review shows (adopt_decisions).
            this.decisions_version = null;
            this.adopt_decisions(proposal.decisions_version);
            this.review_view = 'folders';
            this.review_filter = 'all';
            this.review_error = null;
            if (proposal.revises) this.revise_text = '';
            this.restore_failed_revision(proposal);
        }

        var review = this.review = {
            proposal_id: proposal.id,
            data: proposal.review || {},
            moves_by_id: {},
            ops_by_id: {},
            dead_by_id: {},
            adds_by_id: {},
            // Suggested sites are ones the reader doesn't follow, so each is drawn from what the
            // proposal says of it (suggested_feeds in apps/reorganize/views.py), as a model the site
            // helpers read.
            suggested_feeds: {},
            cards: [],
            cards_by_folder: {},
            list_rows: null,
            outline_signature: null,
            card_order: null,
            // Whether a click flipped a control since the last review was drawn (flip_control).
            flipped: false
        };
        _.each(proposal.suggested_feeds || {}, function (description, feed_id) {
            if (_.isObject(description)) review.suggested_feeds[feed_id] = new Backbone.Model(description);
        });
        this.$review_list_adds = null;

        this.$review_list = $.make('div', { className: 'NB-organizer-ai-review-list' }, [
            this.$review_cards = $.make('div', { className: 'NB-organizer-ai-cards' }),
            this.$review_unchanged = $.make('div', { className: 'NB-organizer-ai-unchanged' }),
            this.$review_moves = $.make('div', { className: 'NB-organizer-ai-moves NB-hidden' }),
            this.$review_preview = $.make('div', { className: 'NB-organizer-ai-preview NB-hidden' }),
            this.$review_dead = this.make_dead_card(),
            this.$review_empty = $.make('div', { className: 'NB-organizer-ai-review-empty NB-hidden' })
        ]);
        // The list is as tall as the right-hand column (reader.css .NB-organizer-ai-review).
        this.$review_error = $.make('div', { className: 'NB-organizer-ai-error NB-organizer-ai-review-error NB-hidden', role: 'alert' });

        var $screen = $.make('div', { className: 'NB-organizer-ai-review' }, [
            $.make('div', { className: 'NB-organizer-ai-review-main' }, [
                this.make_review_toolbar(),
                this.$review_error,
                this.$review_list
            ]),
            this.make_review_sidebar()
        ]);
        this.watch_review_spy();
        this.render_review();
        this.update_review_error();
        return $screen;
    },

    // Gives every item of the review its rows, made the first time it appears, and its state from the
    // review on screen. An item a later review no longer has keeps its rows, hidden.
    sync_review_items: function () {
        var review = this.review;
        var data = review.data;
        var sync = function (items, entries, make) {
            var seen = {};
            _.each(_.isArray(entries) ? entries : [], function (json) {
                if (!_.has(items, json.id)) items[json.id] = make(json);
                items[json.id].json = json;
                seen[json.id] = true;
            });
            _.each(items, function (item, id) {
                if (!seen[id]) item.json = null;
            });
        };
        sync(review.moves_by_id, data.moves, _.bind(function (json) {
            var move = { id: json.id, json: json, feed: this.review_feed(json.feed_id), title: this.review_title(json.feed_id) };
            // A removal of an extra copy, off the top level or out of a folder the design drops, only
            // leaves: nothing arrives anywhere, so it has no Arriving row.
            move.row_in = json['in'] ? this.make_move_row(move, 'in') : null;
            move.row_out = this.make_move_row(move, 'out');
            if (review.list_rows) review.list_rows[move.id] = this.make_route_row(move);
            return move;
        }, this));
        sync(review.ops_by_id, data.ops, _.bind(function (json) {
            var op = { id: json.id, json: json };
            op.line = this.make_op_line(op);
            return op;
        }, this));
        sync(review.dead_by_id, data.dead, _.bind(function (json) {
            var dead = { id: json.id, json: json, feed: this.review_feed(json.feed_id), title: this.review_title(json.feed_id) };
            dead.row = this.make_dead_row(dead);
            return dead;
        }, this));
        sync(review.adds_by_id, data.adds, _.bind(function (json) {
            var add = { id: json.id, json: json, feed: this.review_feed(json.feed_id), title: this.review_title(json.feed_id) };
            add.row = this.make_add_row(add, false);
            if (review.list_rows) add.list_row = this.make_add_row(add, true);
            return add;
        }, this));
    },

    // Puts each row on the card the review lists it on, in the review's order, and the dead sites in
    // their groups. A row the review lists nowhere hides (fill_move_row). Arriving rows follow the
    // folders the reader chose, which can need cards of their own.
    place_review_rows: function () {
        var review = this.review;
        var data = review.data;
        var unplace = function (row) { if (row) row.placed = false; };
        _.each(review.moves_by_id, function (move) { unplace(move.row_in); unplace(move.row_out); });
        _.each(review.ops_by_id, function (op) { unplace(op.line); });
        _.each(review.adds_by_id, function (add) { unplace(add.row); });

        var listed = {};
        _.each(_.isArray(data.cards) ? data.cards : [], _.bind(function (json) {
            var card = this.review_card_for(json.folder_id);
            card.json = json;
            listed[json.folder_id] = true;
            var rows_of = function (ids, items, part) {
                return _.compact(_.map(ids || [], function (id) { return items[id] && items[id][part]; }));
            };
            this.place_rows(card, card.ops, rows_of(json.ops, review.ops_by_id, 'line'));
            this.place_rows(card, card.arriving, rows_of(json.arriving, review.moves_by_id, 'row_in'));
            this.place_rows(card, card.suggested, rows_of(json.suggested, review.adds_by_id, 'row'));
            this.place_rows(card, card.leaving, rows_of(json.leaving, review.moves_by_id, 'row_out'));
        }, this));
        _.each(review.cards, function (card) {
            if (!listed[card.id]) card.json = null;
        });

        _.each(review.dead_sections, _.bind(function (section, group) {
            var rows = _.compact(_.map(_.isArray(data.dead) ? data.dead : [], function (json) {
                return json.group == group && review.dead_by_id[json.id] ? review.dead_by_id[json.id].row : null;
            }));
            this.place_rows(null, section, rows);
        }, this));
        if (review.list_rows) this.place_list_rows();
    },

    // Puts `rows` in `section` in their order, moving any that were elsewhere.
    place_rows: function (card, section, rows) {
        _.each(rows, function (row) {
            row.placed = true;
            row.card = card;
        });
        var order = _.pluck(rows, 'key').join(',');
        if (order == section.order) return;
        section.order = order;
        section.rows = rows;
        section.$rows.append(_.pluck(rows, '$el'));
    },

    // All moves lists every move in the review's order, by site title, and its suggested sites after.
    place_list_rows: function () {
        var review = this.review;
        var data = review.data;
        var rows = _.compact(_.map(_.isArray(data.moves) ? data.moves : [], function (json) { return review.list_rows[json.id]; }));
        var order = _.pluck(rows, 'key').join(',');
        if (order != review.list_order) {
            review.list_order = order;
            this.$review_moves_legend.after(_.pluck(rows, '$el'));
        }
        if (!this.$review_list_adds) return;
        var adds = _.compact(_.map(_.isArray(data.adds) ? data.adds : [], function (json) {
            var add = review.adds_by_id[json.id];
            return add && add.list_row;
        }));
        var adds_order = _.pluck(adds, 'key').join(',');
        if (adds_order == review.list_adds_order) return;
        review.list_adds_order = adds_order;
        this.$review_list_adds_rows.append(_.pluck(adds, '$el'));
    },

    // The card for a folder id, made the first time the review lists it. Cards follow the review's
    // order (order_review_cards).
    review_card_for: function (folder_id) {
        var review = this.review;
        if (!_.has(review.cards_by_folder, folder_id)) {
            var card = this.make_card(folder_id, review.cards.length);
            review.cards.push(card);
            review.cards_by_folder[folder_id] = card;
            this.$review_cards.append(card.$el);
        }
        return review.cards_by_folder[folder_id];
    },

    // A site the review shows: one the reader follows, a suggested one, or, for one this page doesn't
    // have, a stand-in with the title the review gives it.
    review_feed: function (feed_id) {
        var feed = this.model.get_feed(feed_id) || this.review.suggested_feeds[feed_id];
        if (feed) return feed;
        return new Backbone.Model({ id: parseInt(feed_id, 10), feed_title: this.review_title(feed_id) });
    },

    // A site's title as the review gives it, entities and markup already read (site_title in
    // apps/reorganize/review.py), or the page's own.
    review_title: function (feed_id) {
        var titles = this.review.data.titles || {};
        if (_.isString(titles[feed_id])) return titles[feed_id];
        var feed = this.model.get_feed(feed_id) || this.review.suggested_feeds[feed_id];
        return feed ? this.site_title(feed) : '';
    },

    // Site titles can carry entities and markup. DOMParser reads them into a document that never runs
    // or loads anything, and only the text is kept.
    site_title: function (feed) {
        var raw = feed.get('feed_title') || '';
        return new DOMParser().parseFromString(raw, 'text/html').body.textContent || raw;
    },

    // The review's record for a folder id.
    review_folder: function (folder_id) {
        var folders = this.review.data.folders || {};
        return folder_id && _.has(folders, folder_id) ? folders[folder_id] : null;
    },

    review_folder_name: function (folder) {
        if (!folder) return '';
        return folder.id == '[]' ? gettext('Top level') : folder.name;
    },

    // Locks are kept by original path, which is what a folder id holds for every folder that exists now.
    review_folder_path: function (folder_id) {
        var path = folder_id && folder_id.charAt(0) == '[' ? JSON.parse(folder_id) : null;
        return _.isArray(path) ? path : null;
    },

    // The filters don't apply to the Final preview, so it shows whatever filter is kept for the others.
    effective_review_view: function () {
        if (this.review_view == 'preview') return 'preview';
        return this.review_filter == 'both' ? 'list' : this.review_view;
    },

    // Whether an item of the review shows under the chosen filter: the review lists the filters each
    // shows under, and none for one that isn't on offer.
    review_shows: function (json) {
        return !!json && _.contains(json.filters || [], this.review_filter);
    },

    // ===============
    // = Review: DOM =
    // ===============

    make_review_toolbar: function () {
        var make_switch = function (view, label) {
            return $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-switch-option',
                'data-review': 'view',
                'data-value': view
            }, label);
        };
        this.$review_switch = $.make('div', { className: 'NB-organizer-ai-switch NB-organizer-ai-view-switch', role: 'group', 'aria-label': gettext('Show') }, [
            make_switch('folders', gettext('By folder')),
            make_switch('list', gettext('All moves')),
            make_switch('preview', pgettext('a view of the review that shows every folder and site as they will be after applying', 'Final preview'))
        ]);
        return $.make('div', { className: 'NB-organizer-ai-toolbar' }, [this.$review_switch]);
    },

    // The filters for By folder and All moves, in the right-hand column: a row each with its name and
    // how many it shows. fill_review_filters writes them.
    make_review_filters: function () {
        var names = {
            all: gettext('Everything'),
            open: pgettext('a filter of the review: the changes still waiting for a decision', 'To decide'),
            no: pgettext('a filter of the review: the changes the reader turned down', 'Rejected'),
            both: pgettext('a filter of the review: the sites that would end up in two folders', 'In two folders'),
            suggested: pgettext('a filter of the review: the new sites suggested for the reader\'s folders', 'Suggested')
        };
        // The Suggested filter is there only when the proposal suggests sites.
        var adds = this.review.data.adds;
        var filters = _.isArray(adds) && adds.length ? ['all', 'open', 'no', 'both', 'suggested'] : ['all', 'open', 'no', 'both'];
        return $.make('div', {
            className: 'NB-organizer-sidebar-container NB-organizer-ai-filters',
            role: 'group',
            'aria-labelledby': 'NB-organizer-ai-filters-title'
        }, _.map(filters, _.bind(function (filter) {
            var $name = $.make('span', { className: 'NB-organizer-ai-filter-name' }, names[filter]);
            if (filter == 'suggested') $name.prepend(this.make_suggest_icon());
            return $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-filter NB-organizer-ai-filter-' + filter,
                'data-review': 'filter',
                'data-value': filter,
                'aria-pressed': 'false'
            }, [
                $name,
                $.make('span', { className: 'NB-organizer-ai-filter-count' })
            ]);
        }, this)));
    },

    // The Discover icon (nouns/direction.svg, as on the feed bar's Discover button in reader.css)
    // before the words wherever the dialog names suggested sites, drawn in their color
    // (.NB-organizer-ai-suggest-icon). The words say it all, so screen readers skip it.
    make_suggest_icon: function () {
        return $.make('span', { className: 'NB-organizer-ai-suggest-icon', 'aria-hidden': 'true' });
    },

    make_card: function (folder_id, index) {
        var make_section = function (side) {
            var section = { side: side, rows: [], order: null, signature: null };
            section.$title = $.make('span', { className: 'NB-organizer-ai-section-title' });
            section.$bulk = $.make('span', { className: 'NB-organizer-ai-section-bulk' });
            section.$rows = $.make('div', { className: 'NB-organizer-ai-section-rows' });
            section.$el = $.make('div', { className: 'NB-organizer-ai-section NB-organizer-ai-section-' + side }, [
                $.make('div', { className: 'NB-organizer-ai-section-head' }, [section.$title, section.$bulk]),
                section.$rows
            ]);
            return section;
        };
        var folder = this.review_folder(folder_id);
        var card = {
            id: folder_id,
            index: index,
            json: null,
            arriving: make_section('arriving'),
            suggested: make_section('suggested'),
            leaving: make_section('leaving'),
            signature: null,
            tools_signature: null
        };
        // Folder and site names carry dir="auto", so each reads in its own direction while the
        // [dir="auto"] rule in reader.css lines it up with the page. The parent's name has a span of
        // its own, so the chevron after it follows the page's direction instead of the name's.
        // A new icon for the folder, shown in the header with its mark and ✗ (fill_card_icon).
        card.icon = folder && folder.icon ? folder.icon : null;
        card.$icon_box = this.make_folder_icon(folder, 'NB-organizer-ai-card-icon');
        if (card.icon) {
            card.$icon_mark = $.make('span', { className: 'NB-organizer-ai-op-tag NB-organizer-ai-icon-mark' });
            card.$icon_no = this.make_choice_button('no', 'icon', card.icon.id, 'false').addClass('NB-organizer-ai-icon-reject');
            card.$icon_choice = $.make('span', { className: 'NB-organizer-ai-icon-choice NB-hidden' }, [card.$icon_mark, card.$icon_no]);
        }
        card.$parent_name = $.make('span', { className: 'NB-organizer-ai-card-parent-name', dir: 'auto' });
        card.$parent = $.make('span', { className: 'NB-organizer-ai-card-parent' }, [card.$parent_name]);
        card.$name = $.make('span', { className: 'NB-organizer-ai-card-title', dir: 'auto' });
        card.$count = $.make('span', { className: 'NB-organizer-ai-card-count' });
        card.$tools = $.make('div', { className: 'NB-organizer-ai-card-tools' });
        card.ops = { rows: [], order: null, $rows: $.make('div', { className: 'NB-organizer-ai-card-ops' }) };
        card.$note = $.make('div', { className: 'NB-organizer-ai-card-note' });
        card.$head = $.make('div', { className: 'NB-organizer-ai-card-head' }, [
            $.make('div', { className: 'NB-organizer-ai-card-name' }, [
                card.$icon_box,
                card.$parent,
                card.$name
            ]),
            card.$icon_choice,
            card.$count,
            card.$tools
        ]);
        // Suggested sites come after Arriving, since both bring sites in.
        card.$el = $.make('section', { className: 'NB-organizer-ai-card', 'data-card': index }, [
            card.$head,
            card.ops.$rows,
            card.arriving.$el,
            card.suggested.$el,
            card.leaving.$el,
            card.$note
        ]);
        return card;
    },

    make_site_icon: function (feed) {
        var $icon = $.favicon_el(feed, {
            image_class: 'NB-organizer-ai-site-icon',
            emoji_class: 'NB-organizer-ai-site-icon NB-feed-emoji',
            colored_class: 'NB-organizer-ai-site-icon NB-feed-icon-colored'
        });
        return $.make('span', { className: 'NB-organizer-ai-site-icon-wrap' }, [$icon]);
    },

    // A folder's icon as the feed list draws it (favicon_el in jquery.newsblur.js), so the reader's
    // own emoji, preset or uploaded icon shows. Those are kept under a folder's current name, so a
    // folder the proposal renames or nests is looked up by the name it has now. A folder the
    // proposal makes gets the default folder icon, and the top level, which has no icon in the feed
    // list, a house. Every icon is decoration beside the folder's name.
    make_folder_icon: function (folder, class_name) {
        var $icon;
        if (folder && folder.id == '[]') {
            $icon = $.make('span', { className: class_name + ' NB-organizer-ai-top-icon' });
        } else if (folder && !folder.is_new && folder.name_before) {
            $icon = $.favicon_el('river:' + folder.name_before, {
                image_class: class_name,
                emoji_class: class_name + ' NB-folder-emoji',
                colored_class: class_name + ' NB-folder-icon-colored'
            });
        } else {
            $icon = $.make_icon_element({
                icon_url: NEWSBLUR.Globals.MEDIA_URL + 'img/icons/nouns/folder-open.svg',
                image_class: class_name
            });
        }
        return $.make('span', { className: 'NB-organizer-ai-folder-icon-box', 'aria-hidden': 'true' }, [$icon]);
    },

    // A folder's icon as it will be: the preset the proposal gives it, in its color, drawn as the
    // feed list draws one (make_icon_element in jquery.newsblur.js), when applying gives it (its
    // icon's state "new"), and otherwise the icon it has now (make_folder_icon).
    make_review_folder_icon: function (folder, class_name) {
        var icon = folder && folder.icon;
        if (!icon || icon.state != 'new') return this.make_folder_icon(folder, class_name);
        var $icon = $.make_icon_element({
            icon_url: NEWSBLUR.Globals.MEDIA_URL + 'img/icons/' + icon.set + '/' + icon.icon + '.svg',
            icon_color: icon.color,
            is_preset: true,
            image_class: class_name,
            colored_class: class_name + ' NB-folder-icon-colored'
        });
        return $.make('span', { className: 'NB-organizer-ai-folder-icon-box', 'aria-hidden': 'true' }, [$icon]);
    },

    // The words that mark a folder's new icon beside its ✗, by its state: "new" when applying gives
    // it, "skipped" when the reader turned it down.
    icon_mark_text: function (state) {
        return state == 'new'
            ? pgettext('a mark on a folder that has no icon, which the AI gives one', 'New icon')
            : pgettext('a mark on a folder whose new icon the reader turned down, so it keeps no icon', 'Icon skipped');
    },

    // A By folder row's title, and beside it the site's stale mark when it is a dead site
    // (make_stale_mark, from `stale`, {since}), followed by `$fate` when the row has one
    // (make_move_row); just the title for any other site.
    make_title_line: function ($title, stale, $fate) {
        var $mark = this.make_stale_mark(stale);
        if (!$mark) return $title;
        return $.make('div', { className: 'NB-organizer-ai-title-line' }, [$title, $mark, $fate]);
    },

    // Discover's freshness mark (make_freshness_indicator in reader_add_feed.js, with its words and
    // its NB-freshness classes, so the two read alike in every theme) for a dead site: "Stale" and
    // the month of its latest story in yellow, or "No stories" in grey for one that never had a
    // story, from apps/reorganize/sites.py's `since`. Its tooltip is the full sentence (dead_cause).
    // Null for a site that isn't dead (no `stale`).
    make_stale_mark: function (stale) {
        if (!stale) return null;
        var parts = /^(\d{4})-(\d{2})$/.exec(stale.since || '');
        var label;
        if (parts) {
            var date = new Date(Date.UTC(parseInt(parts[1], 10), parseInt(parts[2], 10) - 1, 1));
            var month = date.toLocaleDateString(document.documentElement.lang || undefined, { month: 'short', year: 'numeric', timeZone: 'UTC' });
            label = interpolate(gettext("Stale %(date)s"), { date: month }, true);
        } else {
            label = gettext('No stories');
        }
        return $.make('span', {
            className: 'NB-organizer-ai-freshness ' + (parts ? 'NB-freshness-stale' : 'NB-freshness-none'),
            title: this.dead_cause(stale.since)
        }, [
            $.make('span', { className: 'NB-freshness-dot', 'aria-hidden': 'true' }),
            $.make('span', { className: 'NB-freshness-label' }, label)
        ]);
    },

    make_choice_button: function (kind, action, id, value) {
        return $.make('button', {
            type: 'button',
            className: 'NB-organizer-ai-choice NB-organizer-ai-choice-' + kind,
            'data-review': action,
            'data-id': id,
            'data-value': value,
            'aria-pressed': 'false'
        }, [$.make('span', { className: 'NB-organizer-ai-choice-icon' })]);
    },

    // A site on one line: its name, the folder at the other end of the move, a pill when the row is
    // anything but a plain approved move, and its ✗, which turns the whole move down from either side
    // (the intent "toggle_move"). An arriving site's reason for coming sits under its name.
    //
    // The link to the other folder is an arrow, that folder's icon and its name, read the way All
    // moves reads a route, from the old folder to the new one: a leaving row shows "→ Tech", where
    // its site goes, and an arriving row "Tech →", where its site comes from. Its aria-label keeps
    // the sentence the words used to say ("To Tech", "Copy from Tech").
    make_move_row: function (move, side) {
        var row = { move: move, side: side, key: move.id, signature: null, visible: false, placed: false };
        var json = move.json;
        var other = this.review_folder(json[side].folder_id);
        var $arrow = $.make('span', { className: 'NB-organizer-ai-jump-arrow', 'aria-hidden': 'true' });
        row.$jump_name = $.make('span', { className: 'NB-organizer-ai-jump-name', dir: 'auto' });
        // The folder's icon sits in a box of its own, so a leaving row can show the folder the reader
        // picks in its place (fill_move_row).
        row.$jump_icon = $.make('span', { className: 'NB-organizer-ai-jump-icon-box' }, [this.make_folder_icon(other, 'NB-organizer-ai-jump-icon')]);
        row.jump_icon_id = other ? other.id : null;
        var $folder = [
            row.$jump_icon,
            row.$jump_name,
            $.make('span', { className: 'NB-organizer-ai-jump-lock', 'aria-hidden': 'true' })
        ];
        // A leaving row's folder opens the folder chooser (open_folder_chooser) instead of showing the
        // other row, since the sidebar's Folders after already goes to any folder. An arriving row's
        // folder still shows the move where it leaves.
        var chooses = side == 'out' && json.out.chooser;
        row.$jump = $.make('button', chooses ? {
            type: 'button',
            className: 'NB-organizer-ai-jump NB-organizer-ai-jump-out NB-organizer-ai-chooser-button',
            'data-review': 'choose_folder',
            'data-id': move.id,
            'aria-haspopup': 'listbox',
            'aria-expanded': 'false'
        } : {
            type: 'button',
            className: 'NB-organizer-ai-jump NB-organizer-ai-jump-' + side,
            'data-review': 'jump',
            'data-id': move.id,
            'data-value': side == 'in' ? 'out' : 'in'
        }, side == 'in' ? $folder.concat([$arrow]) : [$arrow].concat($folder, [
            chooses && $.make('span', { className: 'NB-organizer-ai-chooser-chevron', 'aria-hidden': 'true' })
        ]));
        row.$reason = $.make('div', { className: 'NB-organizer-ai-row-reason', dir: 'auto' });
        row.$pill = $.make('span', { className: 'NB-organizer-ai-pill' });
        // Either side's ✗ turns the move down and the site stays where it is, and the ✗ of an extra
        // copy's removal keeps that copy: no copy is ever offered from here, only from All moves' Both.
        row.$no = this.make_choice_button('no', 'move', move.id, '');
        row.$choices = $.make('span', { className: 'NB-organizer-ai-choices' }, [row.$no]);
        // A dead site's row says after its stale mark what applying does to it, with Final
        // preview's badge (fill_move_row), so a change in the Dead sites card shows here too.
        row.$fate = json.stale
            ? $.make('span', { className: 'NB-organizer-ai-preview-muted NB-organizer-ai-stale-fate NB-hidden' })
            : null;
        row.$el = $.make('div', { className: 'NB-organizer-ai-row NB-organizer-ai-move-row' }, [
            this.make_site_icon(move.feed),
            $.make('div', { className: 'NB-organizer-ai-row-main' }, [
                this.make_title_line($.make('div', { className: 'NB-organizer-ai-row-title', dir: 'auto', title: move.title }).text(move.title), json.stale, row.$fate),
                side == 'in' && row.$reason
            ]),
            $.make('span', { className: 'NB-organizer-ai-row-aside' }, [row.$jump, row.$pill]),
            row.$choices
        ]);
        return row;
    },

    make_op_line: function (op) {
        var line = { op: op, key: op.id, signature: null, visible: false, placed: false };
        line.$tag = $.make('span', { className: 'NB-organizer-ai-op-tag NB-organizer-ai-op-tag-' + op.json.type });
        line.$detail = $.make('span', { className: 'NB-organizer-ai-op-detail' });
        line.$reason = $.make('span', { className: 'NB-organizer-ai-op-reason', dir: 'auto' });
        line.$note = $.make('div', { className: 'NB-organizer-ai-op-note' });
        // Only a ✗, which toggles (the intent "toggle_op"), as a site row has (fill_move_row).
        line.$no = this.make_choice_button('no', 'op', op.id, 'false');
        line.$el = $.make('div', { className: 'NB-organizer-ai-op' }, [
            $.make('div', { className: 'NB-organizer-ai-op-main' }, [
                $.make('div', { className: 'NB-organizer-ai-op-what' }, [line.$tag, line.$detail]),
                line.$reason,
                line.$note
            ]),
            $.make('span', { className: 'NB-organizer-ai-choices' }, [line.$no])
        ]);
        return line;
    },

    // The dead sites card: a section for each group the review puts dead sites in, its sites sorted
    // by title (place_review_rows). Each site keeps its own choices, so one can differ from the rest
    // of its group.
    make_dead_card: function () {
        var review = this.review;
        this.$review_dead_count = $.make('span', { className: 'NB-organizer-ai-card-count' });
        this.$review_dead_note = $.make('div', { className: 'NB-organizer-ai-card-note NB-organizer-ai-dead-intro' },
            gettext('Each site starts with a suggested choice.'));
        review.dead_sections = {};
        var $sections = _.map(NEWSBLUR.ReaderOrganizerAI.DEAD_GROUPS, function (group) {
            var section = { group: group, rows: [], order: null };
            section.$title = $.make('span', { className: 'NB-organizer-ai-section-title' });
            section.$rows = $.make('div', { className: 'NB-organizer-ai-section-rows' });
            section.$el = $.make('div', { className: 'NB-organizer-ai-section NB-organizer-ai-dead-section' }, [
                $.make('div', { className: 'NB-organizer-ai-section-head' }, [section.$title]),
                section.$rows
            ]);
            review.dead_sections[group] = section;
            return section.$el;
        });
        return $.make('section', { className: 'NB-organizer-ai-card NB-organizer-ai-dead-card NB-hidden' }, [
            $.make('div', { className: 'NB-organizer-ai-card-head' }, [
                $.make('div', { className: 'NB-organizer-ai-card-name' }, [
                    $.make('span', { className: 'NB-organizer-ai-dead-icon' }),
                    $.make('span', { className: 'NB-organizer-ai-card-title' }, gettext('Dead sites'))
                ]),
                this.$review_dead_count
            ]),
            this.$review_dead_note
        ].concat($sections));
    },

    // A dead site as a move row reads (make_move_row): its name and its stale mark on one line
    // (make_title_line), and its three choices. The pressed choice is quiet while it is the
    // suggested one (fill_dead_row).
    make_dead_row: function (dead) {
        var row = { dead: dead, key: dead.id, signature: null, visible: false, buttons: {} };
        _.each(NEWSBLUR.ReaderOrganizerAI.DEAD_ACTIONS, _.bind(function (action) {
            row.buttons[action] = $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-choice-wide NB-organizer-ai-choice-' + action,
                'data-review': 'dead',
                'data-id': dead.id,
                'data-value': action,
                'aria-pressed': 'false'
            }, this.dead_action_label(action));
        }, this));
        row.$el = $.make('div', { className: 'NB-organizer-ai-row NB-organizer-ai-dead-row' }, [
            this.make_site_icon(dead.feed),
            $.make('div', { className: 'NB-organizer-ai-row-main' }, [
                this.make_title_line($.make('div', { className: 'NB-organizer-ai-row-title', dir: 'auto', title: dead.title }).text(dead.title), { since: dead.json.since })
            ]),
            $.make('span', { className: 'NB-organizer-ai-choices NB-organizer-ai-choices-wide', role: 'group', 'aria-label': dead.title },
                _.map(NEWSBLUR.ReaderOrganizerAI.DEAD_ACTIONS, function (action) { return row.buttons[action]; }))
        ]);
        return row;
    },

    // A suggested site, read like an arriving row (make_move_row): its icon, its name, which opens the
    // site in a new tab so the reader can look before deciding, the AI's reason under it, and its ✗.
    // How many follow it and how often it publishes sit muted after its name, in the room a short
    // name leaves, and wrap under it when there is none; the name's tooltip adds its address and
    // tagline. In All moves (`in_list`) the folder it would join sits before the reason. A suggestion
    // that can't be added says why where its buttons would be (fill_add_row).
    make_add_row: function (add, in_list) {
        var row = { add: add, in_list: in_list, key: add.id, signature: null, visible: false, placed: false };
        var feed = add.feed;
        var link = feed.get('feed_link');
        var stats = this.add_stats(feed);
        var tooltip = _.compact([add.title, feed.get('address'), stats, feed.get('tagline')]).join('\n');
        var $title = /^https?:\/\//i.test(link || '')
            ? $.make('a', { className: 'NB-organizer-ai-row-title NB-organizer-ai-add-title', href: link, target: '_blank', rel: 'noopener', dir: 'auto', title: tooltip })
            : $.make('div', { className: 'NB-organizer-ai-row-title NB-organizer-ai-add-title', dir: 'auto', title: tooltip });
        $title.text(add.title);
        var $head = $.make('div', { className: 'NB-organizer-ai-add-head' }, [
            $title,
            stats && $.make('span', { className: 'NB-organizer-ai-add-stats' }, stats)
        ]);
        row.$reason = $.make('div', { className: 'NB-organizer-ai-row-reason', dir: 'auto' });
        row.$note = $.make('div', { className: 'NB-organizer-ai-add-note' });
        var $route = in_list && $.make('div', { className: 'NB-organizer-ai-row-sub' }, [
            $.make('span', { className: 'NB-organizer-ai-route' }, [
                $.make('span', { className: 'NB-organizer-ai-route-arrow' }),
                $.make('span', { className: 'NB-organizer-ai-route-folder' }, [
                    this.make_folder_icon(this.review_folder(add.json.destination_id), 'NB-organizer-ai-route-icon'),
                    row.$destination = $.make('span', { className: 'NB-organizer-ai-route-to', dir: 'auto' })
                ])
            ])
        ]);
        row.$no = this.make_choice_button('no', 'add', add.id, 'false');
        row.$choices = $.make('span', { className: 'NB-organizer-ai-choices' }, [row.$no]);
        row.$el = $.make('div', { className: 'NB-organizer-ai-row NB-organizer-ai-move-row NB-organizer-ai-add-row', 'data-add': add.id }, [
            this.make_site_icon(feed),
            $.make('div', { className: 'NB-organizer-ai-row-main' }, [$head, $route, row.$reason, row.$note]),
            row.$choices
        ]);
        return row;
    },

    // How many follow a site and how often it publishes, as one muted line, or '' when unknown.
    add_stats: function (feed) {
        var parts = [];
        var subscribers = feed.get('num_subscribers');
        var monthly = Math.round(feed.get('average_stories_per_month') || 0);
        if (_.isNumber(subscribers) && subscribers > 0) {
            parts.push(interpolate(ngettext('%(count)s subscriber', '%(count)s subscribers', subscribers), { count: Inflector.commas(subscribers) }, true));
        }
        if (monthly > 0) {
            parts.push(interpolate(ngettext('%(count)s story a month', '%(count)s stories a month', monthly), { count: Inflector.commas(monthly) }, true));
        }
        return parts.join(' · ');
    },

    dead_group_label: function (group) {
        return group == 'failing'
            ? pgettext('the name of a group of sites whose feeds fail to load', 'Failing to fetch')
            : pgettext('the name of a group of sites that have stopped publishing', 'No new stories');
    },

    dead_action_label: function (action) {
        return { keep: gettext('Keep'), mute: gettext('Mute'), unsubscribe: gettext('Unsubscribe') }[action];
    },

    // Why a site was flagged, from apps/reorganize/sites.py's `since`. Its group already says
    // whether its feed is failing to fetch.
    dead_cause: function (since) {
        var month = this.format_month(since);
        return month
            ? interpolate(gettext('No stories since %(month)s.'), { month: month }, true)
            : gettext('It has never had a story.');
    },

    // "YYYY-MM" as a month and year in the reader's language, or null.
    format_month: function (since) {
        var parts = /^(\d{4})-(\d{2})$/.exec(since || '');
        if (!parts) return null;
        var date = new Date(Date.UTC(parseInt(parts[1], 10), parseInt(parts[2], 10) - 1, 1));
        var lang = document.documentElement.lang || undefined;
        return date.toLocaleDateString(lang, { month: 'long', year: 'numeric', timeZone: 'UTC' });
    },

    // The All moves view is built the first time it is shown, its rows in the review's order
    // (place_list_rows).
    build_review_list: function () {
        var review = this.review;
        if (review.list_rows) return;
        review.list_rows = {};
        review.list_order = null;
        review.list_adds_order = null;
        this.$review_moves_legend = $.make('div', { className: 'NB-organizer-ai-moves-legend' },
            gettext('These sites are set to stay in their old folder and are also offered to a new one. Pick where each should live.'));
        this.$review_moves.append(this.$review_moves_legend);
        _.each(review.moves_by_id, _.bind(function (move) {
            review.list_rows[move.id] = this.make_route_row(move);
        }, this));
        // Suggested sites aren't moves, so they follow the moves in a block of their own, each with
        // the folder it would join.
        if (!_.size(review.adds_by_id)) return;
        this.$review_list_adds_title = $.make('span', { className: 'NB-organizer-ai-section-title' });
        this.$review_list_adds_rows = $.make('div', { className: 'NB-organizer-ai-section-rows' });
        this.$review_list_adds = $.make('div', { className: 'NB-organizer-ai-section NB-organizer-ai-section-suggested NB-organizer-ai-list-suggested' }, [
            $.make('div', { className: 'NB-organizer-ai-section-head' }, [this.$review_list_adds_title]),
            this.$review_list_adds_rows
        ]);
        _.each(review.adds_by_id, _.bind(function (add) {
            add.list_row = this.make_add_row(add, true);
        }, this));
        this.$review_moves.append(this.$review_list_adds);
    },

    // A move in All moves: its site, the route from its folder to the new one, and Move, Both and Stay.
    make_route_row: function (move) {
        var json = move.json;
        var row = { move: move, key: move.id, signature: null, visible: false, buttons: {} };
        var labels = { move: gettext('Move'), both: gettext('Both'), stay: gettext('Stay') };
        _.each(labels, function (label, route) {
            row.buttons[route] = $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-choice-wide NB-organizer-ai-choice-' + route,
                'data-review': 'route',
                'data-id': move.id,
                'data-value': route,
                'aria-pressed': 'false'
            }, label);
        });
        // Each folder carries the icon its card and the By folder links show (make_folder_icon).
        row.$source = $.make('span', { className: 'NB-organizer-ai-route-from', dir: 'auto' });
        row.$destination = $.make('span', { className: 'NB-organizer-ai-route-to', dir: 'auto' });
        row.$route = $.make('span', { className: 'NB-organizer-ai-route' }, [
            $.make('span', { className: 'NB-organizer-ai-jump-lock' }),
            $.make('span', { className: 'NB-organizer-ai-route-folder' }, [
                this.make_folder_icon(this.review_folder(json.source_id), 'NB-organizer-ai-route-icon'),
                row.$source
            ]),
            $.make('span', { className: 'NB-organizer-ai-route-arrow' }),
            $.make('span', { className: 'NB-organizer-ai-route-folder' }, [
                // In a box of its own, so it can show a folder the reader picked (fill_route_row).
                row.$destination_icon = $.make('span', { className: 'NB-organizer-ai-jump-icon-box' }, [
                    this.make_folder_icon(this.review_folder(json.destination_id), 'NB-organizer-ai-route-icon')
                ]),
                row.$destination
            ])
        ]);
        row.destination_icon_id = json.destination_id;
        row.$reason = $.make('span', { className: 'NB-organizer-ai-row-reason', dir: 'auto' });
        // The removal of an extra copy names only the folder it leaves, the top level or a folder
        // the design drops, with the folder that keeps the site in a pill as its leaving row has
        // (fill_move_row). Both would leave everything as it is, the same as Stay, so it isn't
        // offered.
        var offers_both = _.contains(json.route.buttons, 'both');
        if (json.removes_copy) {
            row.$route.children('.NB-organizer-ai-route-arrow').remove();
            row.$route.children('.NB-organizer-ai-route-folder').last().remove();
            row.$destination_icon = null;
            row.$pill = $.make('span', { className: 'NB-organizer-ai-pill NB-organizer-ai-pill-copy' });
        }
        row.$el = $.make('div', { className: 'NB-organizer-ai-row NB-organizer-ai-route-row', 'data-id': move.id }, [
            this.make_site_icon(move.feed),
            $.make('div', { className: 'NB-organizer-ai-row-main' }, [
                $.make('div', { className: 'NB-organizer-ai-row-title', dir: 'auto' }).text(move.title),
                $.make('div', { className: 'NB-organizer-ai-row-sub' }, [
                    row.$route,
                    row.$pill,
                    row.$reason
                ])
            ]),
            $.make('span', { className: 'NB-organizer-ai-choices NB-organizer-ai-choices-wide' }, [
                row.buttons.move, offers_both && row.buttons.both, row.buttons.stay
            ])
        ]);
        return row;
    },

    // The Final preview: every folder and site as applying would leave them with the decisions as
    // they stand, laid out like the feed list, read-only, as the review describes it (its `preview`).
    // It is rebuilt in one pass when it shows and whenever the review changes while it shows, and a
    // site keeps the row it was first given in a folder.
    //
    // A site that is part of a change carries `change`, {kind, id}, the change its ✗ turns down or,
    // pressed, brings back (the intent "preview_change"). One whose change the reader turned down
    // shows where it stays, the way Apply leaves it, with `declined` saying what was turned down.
    fill_review_preview: function () {
        var review = this.review;
        var preview = review.data.preview || { folders: [], foot: {} };
        var signature = JSON.stringify(preview);
        if (signature == review.preview_signature) return;
        review.preview_signature = signature;
        review.preview_rows = review.preview_rows || {};
        review.preview_collapsed = review.preview_collapsed || {};
        // The review lists a folder's sites by title; the preview lists them as the feed list will.
        var site_order = this.preview_site_order();

        var make_branch = _.bind(function (node) {
            var collapsed = _.has(review.preview_collapsed, node.id) ? review.preview_collapsed[node.id] : node.lock == 'own';
            var folder = this.review_folder(node.id);
            var name = node.id == '[]' ? gettext('Top level') : node.name;
            var $row = $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-preview-folder-row' + (node.icon ? ' NB-organizer-ai-preview-folder-row-icon' : ''),
                'data-review': 'preview_folder',
                'data-id': node.id,
                'aria-expanded': collapsed ? 'false' : 'true'
            }, [
                $.make('span', { className: 'NB-organizer-ai-preview-chevron', 'aria-hidden': 'true' }),
                this.make_review_folder_icon(folder, 'NB-organizer-ai-card-icon'),
                $.make('span', { className: 'NB-organizer-ai-preview-folder-name', dir: 'auto' }).text(name),
                node.is_new && $.make('span', { className: 'NB-organizer-ai-op-tag NB-organizer-ai-op-tag-create' }, gettext('New folder')),
                node.icon == 'new' && $.make('span', { className: 'NB-organizer-ai-op-tag NB-organizer-ai-op-tag-create' }, this.icon_mark_text('new')),
                node.icon == 'skipped' && $.make('span', { className: 'NB-organizer-ai-preview-declined' }, this.icon_mark_text('skipped')),
                node.renamed_from && $.make('span', {
                    className: 'NB-organizer-ai-op-tag NB-organizer-ai-op-tag-rename',
                    title: this.sentence_text(gettext('“%(old)s” becomes “%(new)s”'), { old: node.renamed_from, 'new': name })
                }, gettext('Renamed')),
                node.lock == 'own' && $.make('span', { className: 'NB-organizer-ai-preview-locked' }, [
                    $.make('span', { className: 'NB-organizer-ai-lock-icon' }),
                    pgettext('the state of a folder, an adjective on its lock toggle button', 'Locked')
                ]),
                node.lock == 'inherited' && $.make('span', { className: 'NB-organizer-ai-lock-icon' }),
                $.make('span', { className: 'NB-organizer-ai-preview-count' }, Inflector.commas(node.count))
            ]);
            // A button can't hold another, so a new icon's ✗ sits beside the row, over its end
            // (reader.css), turning the icon down as By folder's does.
            var icon_label = gettext('Skip this icon');
            var $icon_reject = node.icon && this.make_choice_button('no', 'preview_reject', node.icon_id, 'icon')
                .addClass('NB-organizer-ai-preview-reject NB-organizer-ai-preview-icon-reject')
                .attr({ 'aria-pressed': node.icon == 'skipped' ? 'true' : 'false', title: icon_label, 'aria-label': icon_label });
            var sites = (node.sites || []).slice().sort(site_order);
            return $.make('li', { className: 'NB-organizer-ai-preview-folder' + (collapsed ? ' NB-organizer-ai-preview-collapsed' : '') }, [
                $row,
                $icon_reject,
                $.make('ul', { className: 'NB-organizer-ai-preview-items' }, _.map(sites, function (site) {
                    return site_row(node, site);
                }).concat(_.map(node.children || [], make_branch)))
            ]);
        }, this);

        var site_row = _.bind(function (node, site) {
            var key = node.id + ' ' + site.feed_id;
            var row = review.preview_rows[key];
            if (!row) {
                var feed = this.review_feed(site.feed_id);
                var title = this.review_title(site.feed_id);
                row = review.preview_rows[key] = { signature: null };
                row.$marks = $.make('span', { className: 'NB-organizer-ai-preview-marks' });
                // One ✗ per site that is part of a change, a toggle like By folder's (fill_move_row).
                row.$reject = this.make_choice_button('no', 'preview_reject', '', '').addClass('NB-organizer-ai-preview-reject');
                row.$el = $.make('li', { className: 'NB-organizer-ai-preview-site' }, [
                    this.make_site_icon(feed),
                    $.make('span', { className: 'NB-organizer-ai-preview-site-title', dir: 'auto', title: title }).text(title),
                    row.$marks,
                    row.$reject
                ]);
            }
            var signature = JSON.stringify(site);
            if (signature != row.signature) {
                row.signature = signature;
                var declined = site.declined && this.preview_declined_text(site.declined);
                var off_names = _.map(site.off || [], function (name) { return name === null ? gettext('Top level') : name; });
                var off = site.off && [pgettext('a mark on a site in the preview of the folders after applying, whose extra copy in the named folder is taken away',
                    'No longer in %(folder)s'), { folder: this.list_text(off_names) }];
                row.$el.toggleClass('NB-organizer-ai-preview-site-muted', !!site.muted)
                    // A dead site kept by hand is being kept, so its title isn't dimmed.
                    .toggleClass('NB-organizer-ai-preview-site-declined', !!site.declined && site.declined != 'dead');
                row.$marks.empty().append(
                    site.muted && $.make('span', { className: 'NB-organizer-ai-preview-muted' }, gettext('Muted')),
                    site.from && this.make_preview_from(site),
                    site.suggested && $.make('span', { className: 'NB-organizer-ai-preview-from NB-organizer-ai-preview-suggested' },
                        pgettext('a mark on a site the AI suggested adding, in the preview of the folders after applying', 'Suggested'))
                        .prepend(this.make_suggest_icon()),
                    off && this.write_text($.make('span', { className: 'NB-organizer-ai-preview-off' }), off),
                    declined && this.write_text($.make('span', { className: 'NB-organizer-ai-preview-declined' }), declined)
                );
                var label = pgettext('a button on a site in the preview of the folders after applying: turns down the change that brings or marks it',
                    'Turn down this change');
                row.$reject.toggleClass('NB-hidden', !site.change).attr({
                    'data-id': site.change ? site.change.id : '',
                    'data-value': site.change ? site.change.kind : '',
                    'aria-pressed': site.declined ? 'true' : 'false',
                    title: label,
                    'aria-label': label
                });
            }
            return row.$el;
        }, this);

        // The confirm screen's own lines (make_confirm_screen), for what is no longer in the tree.
        var foot = preview.foot || {};
        var lines = _.filter([
            [foot.unsubscribed, ngettext('You unsubscribe from %(count)s dead site', 'You unsubscribe from %(count)s dead sites', foot.unsubscribed)],
            [foot.merged, ngettext('%(count)s folder is merged into another', '%(count)s folders are merged into others', foot.merged)],
            [foot.removed, ngettext('%(count)s empty folder is removed', '%(count)s empty folders are removed', foot.removed)]
        ], function (line) { return line[0]; });

        // The rows a site keeps move into the new tree as it is built, before the old one is emptied.
        var $tree = $.make('ul', { className: 'NB-organizer-ai-preview-tree' }, _.map(preview.folders || [], make_branch));
        var $foot = lines.length && $.make('p', { className: 'NB-organizer-ai-preview-foot' }, _.map(lines, function (line) {
            return $.make('span', interpolate(line[1], { count: Inflector.commas(line[0]) }, true));
        }));
        this.$review_preview.empty().append($tree, $foot);
    },

    // What a site in the Final preview had turned down, in a word beside its pressed ✗: a move, a
    // copy or the removal of an extra copy leaves it staying where it is, a suggested site is
    // skipped, and a dead site is kept as it is.
    preview_declined_text: function (declined) {
        if (declined == 'add') {
            return pgettext('a state shown on a site in the preview of the folders after applying: the reader turned down this suggested site, so it is not added', 'Skipped');
        }
        if (declined == 'dead') {
            return pgettext('a state shown on a site in the preview of the folders after applying: the reader turned down muting this dead site, so it stays as it is', 'Kept');
        }
        return pgettext('a state shown on a site in the preview of the folders after applying: the reader turned down its move, so it stays in this folder', 'Staying');
    },

    // Names as one phrase in the reader's language ("Top level and Boston"), with Intl.ListFormat
    // where the browser has it, so a sentence's one folder can name several.
    list_text: function (names) {
        names = _.isArray(names) ? names : [names];
        if (names.length < 2) return names[0] || '';
        try {
            return new Intl.ListFormat(document.documentElement.lang || undefined, { style: 'long', type: 'conjunction' }).format(names);
        } catch (error) {
            return names.join(', ');
        }
    },

    // The feed list's own order for the sites in a folder (NEWSBLUR.Collections.Folders.comparator
    // in media/js/newsblur/models/folders.js, which follows the reader's site order preference), so
    // the preview lists them as the reader will see them.
    preview_site_order: function () {
        var review_feed = _.bind(this.review_feed, this);
        var items = {};
        var item = function (feed_id) {
            if (!_.has(items, feed_id)) {
                items[feed_id] = {
                    feed: review_feed(feed_id),
                    is_feed: function () { return true; },
                    is_folder: function () { return false; }
                };
            }
            return items[feed_id];
        };
        return function (a, b) {
            return NEWSBLUR.Collections.Folders.comparator(item(a.feed_id), item(b.feed_id));
        };
    },

    // Where a site in the Final preview arrived from, in words on a green tint: "From Tech" or "Copy
    // from Tech", the folder shown with its icon in the sentence's own place, so the order is right in
    // every language and direction. Its title names the folder by its whole path, since a folder
    // inside another can share a name with one elsewhere.
    make_preview_from: function (site) {
        var source = this.review_folder(site.from);
        var name = this.review_folder_name(source);
        var path = source && source.place.length > 1 ? source.place.join(' › ') : name;
        var message = site.copy ? gettext('Copy from %(folder)s') : gettext('From %(folder)s');
        // The folder takes the page's direction, so its icon leads its name on either side as in By
        // folder's links; the name alone sits in a <bdi> and reads in its own direction.
        var $folder = $.make('span', { className: 'NB-organizer-ai-preview-from-folder' }, [
            this.make_folder_icon(source, 'NB-organizer-ai-jump-icon'),
            $.make('bdi', { className: 'NB-organizer-ai-preview-from-name' }).text(name)
        ]);
        // The sentence's own words keep their spaces as items of the mark's flex line.
        var words = function (part) { return $.make('span', { className: 'NB-organizer-ai-preview-from-words' }, part)[0]; };
        return $.make('span', {
            className: 'NB-organizer-ai-preview-from',
            title: this.sentence_text(message, { folder: path })
        }, NEWSBLUR.utils.interpolate_nodes(message, { folder: $folder[0] }, words));
    },

    // A folder row in the Final preview opens and closes its folder, and the screen remembers it
    // while the review stays up.
    toggle_preview_folder: function (folder_id, button) {
        var $branch = $(button).closest('.NB-organizer-ai-preview-folder');
        var collapsed = !$branch.hasClass('NB-organizer-ai-preview-collapsed');
        this.review.preview_collapsed[folder_id] = collapsed;
        $branch.toggleClass('NB-organizer-ai-preview-collapsed', collapsed);
        $(button).attr('aria-expanded', collapsed ? 'false' : 'true');
        // What the list shows at its top can change under it (spy_review).
        this.review.spy_pin = null;
        this.schedule_review_spy();
    },

    make_review_sidebar: function () {
        var make_cell = function (kind, label) {
            return $.make('div', { className: 'NB-organizer-ai-tally-cell NB-organizer-ai-tally-' + kind }, [
                $.make('span', { className: 'NB-organizer-ai-tally-number' }),
                $.make('span', { className: 'NB-organizer-ai-tally-label' }, label)
            ]);
        };
        this.$review_tally = $.make('div', { className: 'NB-organizer-sidebar-container NB-organizer-ai-tally-cells' }, [
            make_cell('approved', gettext('approved')),
            make_cell('rejected', gettext('rejected')),
            make_cell('open', gettext('to decide'))
        ]);
        this.$review_outline = $.make('ul', { className: 'NB-organizer-ai-outline' });
        this.$revise_input = $.make('textarea', {
            id: 'NB-organizer-ai-revise',
            className: 'NB-input NB-organizer-ai-revise-input',
            dir: 'auto',
            maxlength: NEWSBLUR.ReaderOrganizerAI.INSTRUCTIONS_LIMIT,
            placeholder: gettext('Keep the photo blogs together. Split News by country.')
        }).val(this.revise_text);
        this.$revise_button = $.make('button', {
            type: 'button',
            className: 'NB-modal-submit-button NB-modal-submit-grey NB-organizer-ai-revise-button',
            'data-review': 'revise'
        }, gettext('Revise proposal'));
        this.$revise_notes = $.make('div', { className: 'NB-organizer-ai-revise-notes' });
        this.$review_apply = $.make('div', { className: 'NB-organizer-ai-apply' });
        var byline = this.is_team_proposal() && this.made_by_sentence(this.proposal);

        return $.make('div', { className: 'NB-organizer-ai-review-side' }, [
            byline && $.make('p', { className: 'NB-organizer-ai-note NB-organizer-ai-review-byline' }).text(byline),
            $.make('div', { className: 'NB-organizer-sidebar-title' }, this.is_team_proposal() ? gettext("The team's decisions") : gettext('Your decisions')),
            this.$review_tally,
            $.make('div', { className: 'NB-organizer-sidebar-title NB-organizer-ai-filters-title', id: 'NB-organizer-ai-filters-title' }, gettext('Filter')),
            this.$review_filters = this.make_review_filters(),
            this.$review_dead_title =$.make('div', { className: 'NB-organizer-sidebar-title NB-organizer-ai-dead-title NB-hidden' }, gettext('Dead sites')),
            this.$review_dead_groups = this.make_dead_groups(),
            this.$review_suggest_title = $.make('div', { className: 'NB-organizer-sidebar-title NB-organizer-ai-suggest-title NB-hidden', id: 'NB-organizer-ai-suggest-title' }, gettext('Suggested sites')),
            this.$review_suggest = this.make_suggest_module(),
            $.make('div', { className: 'NB-organizer-sidebar-title' }, gettext('Folders after')),
            $.make('div', { className: 'NB-organizer-sidebar-container NB-organizer-ai-outline-box' }, [this.$review_outline]),
            $.make('label', { className: 'NB-organizer-sidebar-title', 'for': 'NB-organizer-ai-revise' }, gettext('Ask AI to revise')),
            $.make('div', { className: 'NB-organizer-sidebar-container' }, [
                this.$revise_input,
                this.$revise_button,
                this.$revise_notes
            ]),
            this.$review_apply
        ]);
    },

    // Who made the team's proposal and when, and who revised it and when: "Made by devon on
    // December 3, 2026, revised by maya at 3:10 PM." A date today is a time. The first proposal's
    // date is made_date, kept through every revision; a revision stored before it was kept has none,
    // and its line dates only the revision. Someone who has left the team is still named; an account
    // deleted since is left out.
    made_by_sentence: function (proposal) {
        var made_by = _.isObject(proposal.made_by) && proposal.made_by.username;
        var revised_by = _.isObject(proposal.revised_by) && proposal.revised_by.username;
        var made = proposal.made_date || (proposal.revises ? null : proposal.created_date);
        var when = _.bind(function (date) {
            return { today: this.is_today(date), time: this.format_time(date), date: this.format_date(date) };
        }, this);
        if (proposal.revises && revised_by) {
            var revised = when(proposal.revised_date || proposal.created_date);
            if (made_by && made) {
                var first = when(made);
                var names = { name: made_by, reviser: revised_by, made_time: first.time, made_date: first.date,
                    time: revised.time, date: revised.date };
                if (first.today) {
                    return interpolate(gettext('Made by %(name)s at %(made_time)s, revised by %(reviser)s at %(time)s.'), names, true);
                }
                return interpolate(revised.today
                    ? gettext('Made by %(name)s on %(made_date)s, revised by %(reviser)s at %(time)s.')
                    : gettext('Made by %(name)s on %(made_date)s, revised by %(reviser)s on %(date)s.'), names, true);
            }
            if (made_by) {
                return interpolate(revised.today
                    ? gettext('Made by %(name)s, revised by %(reviser)s at %(time)s.')
                    : gettext('Made by %(name)s, revised by %(reviser)s on %(date)s.'),
                    { name: made_by, reviser: revised_by, time: revised.time, date: revised.date }, true);
            }
            return interpolate(revised.today
                ? gettext('Revised by %(reviser)s at %(time)s.')
                : gettext('Revised by %(reviser)s on %(date)s.'),
                { reviser: revised_by, time: revised.time, date: revised.date }, true);
        }
        if (!made_by || !made) return null;
        var made_when = when(made);
        return interpolate(made_when.today
            ? gettext('Made by %(name)s at %(time)s.')
            : gettext('Made by %(name)s on %(date)s.'),
            { name: made_by, time: made_when.time, date: made_when.date }, true);
    },

    // The Dead sites module: a row for each group with its icon, name, count and a segmented control
    // that sets every site in the group at once (the intent "dead_group"). fill_dead_groups writes it.
    make_dead_groups: function () {
        var review = this.review;
        review.dead_controls = {};
        var $groups = _.map(NEWSBLUR.ReaderOrganizerAI.DEAD_GROUPS, _.bind(function (group) {
            var id = 'NB-organizer-ai-dead-group-' + group;
            var control = { group: group, signature: null, buttons: {} };
            _.each(NEWSBLUR.ReaderOrganizerAI.DEAD_ACTIONS, _.bind(function (action) {
                control.buttons[action] = $.make('button', {
                    type: 'button',
                    className: 'NB-organizer-ai-switch-option',
                    'data-review': 'dead_group',
                    'data-id': group,
                    'data-value': action,
                    'aria-pressed': 'false'
                }, this.dead_action_label(action));
            }, this));
            control.$count = $.make('span', { className: 'NB-organizer-ai-dead-group-count', id: id + '-count' });
            control.$split = $.make('div', { className: 'NB-organizer-ai-dead-group-split', id: id + '-split' });
            control.$el = $.make('div', { className: 'NB-organizer-ai-dead-group' }, [
                $.make('div', { className: 'NB-organizer-ai-dead-group-head' }, [
                    $.make('span', { className: 'NB-organizer-ai-dead-group-icon NB-organizer-ai-dead-group-icon-' + group, 'aria-hidden': 'true' }),
                    $.make('span', { className: 'NB-organizer-ai-dead-group-label', id: id + '-label' }, this.dead_group_label(group)),
                    control.$count
                ]),
                $.make('div', {
                    className: 'NB-organizer-ai-switch NB-organizer-ai-dead-switch',
                    role: 'group',
                    'aria-labelledby': id + '-label ' + id + '-count',
                    'aria-describedby': id + '-split'
                }, _.map(NEWSBLUR.ReaderOrganizerAI.DEAD_ACTIONS, function (action) { return control.buttons[action]; })),
                control.$split
            ]);
            review.dead_controls[group] = control;
            return control.$el;
        }, this));
        return $.make('div', { className: 'NB-organizer-sidebar-container NB-organizer-ai-dead-groups NB-hidden' }, $groups);
    },

    // The Suggested sites module, after Dead sites and built like one of its groups (make_dead_groups):
    // its icon with how many suggestions are in play as its words, a segmented control for the level
    // (None, A few, Some, Many, the setup screen's words and titles) named by the module's heading and
    // that count, and, when the reader's plan, or the room their team shares, can't take every site set
    // to be added, how much room there is (suggest_room_sentence). Each segment is a button pressed or
    // not, as on the setup screen. fill_suggest_module writes it.
    make_suggest_module: function () {
        var control = this.review.suggest_control = { signature: null, buttons: {} };
        _.each(NEWSBLUR.ReaderOrganizerAI.SUGGEST_LEVELS, _.bind(function (level) {
            control.buttons[level] = $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-switch-option',
                'data-review': 'suggest_level',
                'data-value': level,
                'aria-pressed': 'false',
                title: this.site_amount_title(level)
            }, this.site_amount_label(level));
        }, this));
        control.$count = $.make('span', { className: 'NB-organizer-ai-dead-group-label', id: 'NB-organizer-ai-suggest-count' });
        control.$split = $.make('div', { className: 'NB-organizer-ai-dead-group-split', id: 'NB-organizer-ai-suggest-split' });
        control.$room = $.make('p', { className: 'NB-organizer-ai-note NB-organizer-ai-suggest-room' });
        return $.make('div', { className: 'NB-organizer-sidebar-container NB-organizer-ai-dead-groups NB-organizer-ai-suggest NB-hidden' }, [
            $.make('div', { className: 'NB-organizer-ai-dead-group' }, [
                $.make('div', { className: 'NB-organizer-ai-dead-group-head' }, [
                    $.make('span', { className: 'NB-organizer-ai-dead-group-icon NB-organizer-ai-dead-group-icon-suggested', 'aria-hidden': 'true' }),
                    control.$count
                ]),
                $.make('div', {
                    className: 'NB-organizer-ai-switch NB-organizer-ai-dead-switch NB-organizer-ai-suggest-switch',
                    role: 'group',
                    'aria-labelledby': 'NB-organizer-ai-suggest-title NB-organizer-ai-suggest-count',
                    'aria-describedby': 'NB-organizer-ai-suggest-split'
                }, _.map(NEWSBLUR.ReaderOrganizerAI.SUGGEST_LEVELS, function (level) { return control.buttons[level]; })),
                control.$split
            ]),
            control.$room
        ]);
    },

    // ===================
    // = Review: refresh =
    // ===================

    // Draws the review on screen (this.review.data): gives each item its state, puts each row on its
    // card, and rewrites whatever changed. The element last clicked stays where it is on screen while
    // cards above it come, go or reorder.
    render_review: function () {
        var review = this.review;
        if (!review || this.screen != 'review' || !this.$review_list) return;
        var anchor = review.anchor_element && this.review_anchor(review.anchor_element);
        review.anchor_element = null;
        // What a click flipped may not be what the review now says, so everything is written again.
        if (review.flipped) {
            this.forget_review_signatures();
            review.flipped = false;
        }
        var data = review.data;
        var view = this.effective_review_view();
        this.sync_review_items();
        if (view == 'list') this.build_review_list();
        this.place_review_rows();

        _.each(review.moves_by_id, _.bind(function (move) {
            if (move.row_in) this.fill_move_row(move.row_in);
            this.fill_move_row(move.row_out);
            if (review.list_rows && review.list_rows[move.id]) this.fill_route_row(review.list_rows[move.id]);
        }, this));
        _.each(review.ops_by_id, _.bind(function (op) { this.fill_op_line(op.line); }, this));
        var dead_visible = 0;
        var dead_group_visible = { failing: 0, quiet: 0 };
        _.each(review.dead_by_id, _.bind(function (dead) {
            if (this.fill_dead_row(dead.row) && _.has(dead_group_visible, dead.json.group)) {
                dead_visible += 1;
                dead_group_visible[dead.json.group] += 1;
            }
        }, this));
        this.fill_dead_sections(dead_group_visible);
        this.fill_dead_groups();
        var list_adds_visible = 0;
        _.each(review.adds_by_id, _.bind(function (add) {
            this.fill_add_row(add.row);
            if (add.list_row && this.fill_add_row(add.list_row)) list_adds_visible += 1;
        }, this));
        if (this.$review_list_adds) {
            this.$review_list_adds.toggleClass('NB-hidden', !list_adds_visible);
            this.$review_list_adds_title.text(interpolate(npgettext('a short heading over the new sites suggested for a folder, then how many there are',
                'Suggested %(count)s', 'Suggested %(count)s', list_adds_visible), { count: Inflector.commas(list_adds_visible) }, true))
                .prepend(this.make_suggest_icon());
        }

        var cards_visible = 0;
        _.each(review.cards, _.bind(function (card) {
            if (this.fill_card(card)) cards_visible += 1;
        }, this));
        this.order_review_cards();

        var tally = data.tally || {};
        var is_list = view == 'list';
        var is_preview = view == 'preview';
        var routes_visible = is_list && (list_adds_visible > 0 || _.any(review.list_rows, function (row) { return row.visible; }));
        this.$review_cards.toggleClass('NB-hidden', is_list || is_preview);
        this.$review_moves.toggleClass('NB-hidden', !is_list);
        if (this.$review_moves_legend) this.$review_moves_legend.toggleClass('NB-hidden', this.review_filter != 'both');
        this.$review_preview.toggleClass('NB-hidden', !is_preview);
        if (is_preview) this.fill_review_preview();
        this.$review_dead.toggleClass('NB-hidden', !dead_visible || is_preview);
        this.$review_dead_count.text(interpolate(ngettext('%(count)s flagged', '%(count)s flagged', dead_visible),
            { count: Inflector.commas(dead_visible) }, true));
        this.$review_dead_note.toggleClass('NB-hidden', this.review_filter != 'all');
        this.fill_unchanged(view == 'folders' && this.review_filter == 'all');

        var nothing_shown = !is_preview && !dead_visible && (is_list ? !routes_visible : !cards_visible);
        var has_items = _.size(review.moves_by_id) || _.size(review.ops_by_id) || _.size(review.dead_by_id) ||
            _.size(review.adds_by_id) || _.any(data.folders, function (folder) { return !!folder.icon; });
        this.$review_empty.toggleClass('NB-hidden', !nothing_shown)
            .text(has_items ? gettext('Nothing matches this filter.') : gettext('The AI found nothing to change.'));

        this.fill_review_toolbar();
        this.fill_review_filters(tally);
        this.fill_suggest_module();
        this.fill_review_tally(tally);
        this.fill_review_outline();
        this.fill_revise_box();
        this.fill_review_apply(tally);
        if (anchor) this.restore_review_anchor(anchor);
        this.restore_preview_focus();
        // The right-hand column sets the screen's height, and it changes with the decisions (a Dead
        // sites group's mixed counts, the Apply note), so the dialog follows it.
        var height = this.$screen.outerHeight();
        if (review.screen_height && height != review.screen_height) this.organizer.resize();
        review.screen_height = height;
        this.mark_side_scroll();
        // Cards come, go and change height, and the view may have switched (spy_review).
        this.schedule_review_spy();
        this.load_preview();
    },

    // Whether requests that answer with a review ask for its Final preview (reorganize_status in
    // assetmodel.js): only while the review shows that view.
    wants_preview: function () {
        return this.screen == 'review' && !!this.review && this.effective_review_view() == 'preview';
    },

    // Brings the Final preview when the review shows it and the review on hand came without one,
    // which the view stays empty for until it arrives. It waits for the saves on their way, since a
    // status read beside them could answer with an older review, and a save sent once the view shows
    // asks for the preview anyway.
    load_preview: function () {
        var review = this.review;
        if (!this.wants_preview() || _.has(review.data, 'preview') || this.loading_preview || review.preview_waiting) return;
        review.preview_waiting = true;
        var done = _.bind(function () {
            review.preview_waiting = false;
            if (this.closed || this.review !== review || !this.wants_preview()) return;
            if (!_.has(review.data, 'preview') && !this.loading_preview) this.load_status();
        }, this);
        this.after_saves(done, function () { review.preview_waiting = false; });
    },

    // A click flips its control before the server answers (flip_control), so what a part last drew
    // may no longer be what is on screen. Forgetting what every part drew has the next review write
    // all of it again.
    forget_review_signatures: function () {
        var review = this.review;
        var forget = function (part) {
            if (part) part.signature = null;
        };
        _.each(review.moves_by_id, function (move) {
            forget(move.row_in);
            forget(move.row_out);
        });
        _.each(review.list_rows, forget);
        _.each(review.ops_by_id, function (op) { forget(op.line); });
        _.each(review.dead_by_id, function (dead) { forget(dead.row); });
        _.each(review.adds_by_id, function (add) {
            forget(add.row);
            forget(add.list_row);
        });
        _.each(review.cards, function (card) {
            forget(card);
            forget(card.arriving);
            forget(card.suggested);
            forget(card.leaving);
            card.tools_signature = null;
        });
        _.each(review.dead_controls, forget);
        forget(review.suggest_control);
        _.each(review.preview_rows, forget);
        review.preview_signature = null;
        review.apply_signature = null;
    },

    // The server's proposal arrived again for the proposal on screen, as from a status load. Its
    // review is drawn unless intents or lock saves are still on their way, whose answers bring a newer
    // one (take_review), or, on the team's proposal, the screen already shows a later version of its
    // choices (adopt_decisions).
    refresh_review_from_server: function () {
        if (!this.review_busy() && this.proposal.review && this.adopt_decisions(this.proposal.decisions_version)) {
            this.review.data = this.proposal.review;
            this.render_review();
        }
        this.update_review_error();
        this.update_steps();
    },

    // Takes the `version` of a team proposal's choices together with the review that answer brought
    // (a status's or a save's), as the version an apply sends, and says whether to take that review.
    // On the team's proposal an answer older than the version held (a status sent before a save,
    // answering after it) is left out, so the version never belongs to another answer's review. A
    // reader's own proposal has no version, and every answer is taken.
    adopt_decisions: function (version) {
        var held = this.decisions_version;
        if (_.isNumber(held) && _.isNumber(version) && version < held) return false;
        this.decisions_version = _.isNumber(version) ? version : null;
        return true;
    },

    // Writes a move row from its side of the move in the review (`in` or `out`) and returns whether
    // it is shown. A row has only its ✗, which toggles: everything starts approved, so an approved
    // move needs no button to say so. A turned-down one has no pill: its pressed ✗ says so, and
    // reader.css marks the row and crosses out the folder it would have gone to. The pill is kept
    // for a site in two folders, which All moves' Both makes, the one place a copy is made.
    fill_move_row: function (row) {
        var json = row.move.json;
        var side = json && json[row.side == 'in' ? 'in' : 'out'];
        if (!side || !row.placed) return this.hide_review_row(row);
        var other = this.review_folder(side.folder_id);
        var other_name = this.review_folder_name(other);
        // The link's sentence, which says where the site comes from or goes, as a copy or not.
        var labels = {
            from: gettext('From %(folder)s'),
            copy_from: gettext('Copy from %(folder)s'),
            to: gettext('To %(folder)s'),
            copy_offered_to: gettext('Copy offered to %(folder)s')
        };
        var jump_title = '';
        if (row.side == 'in') {
            jump_title = interpolate(gettext('Show this move in %(folder)s'), { folder: other_name }, true);
        } else if (side.chooser) {
            jump_title = gettext('Choose another folder');
        }
        var view = {
            visible: this.review_shows(json),
            outcome: json.outcome,
            choices: side.choices,
            jump: side.jump,
            jump_name: other_name,
            jump_icon_id: side.folder_id,
            jump_label: this.sentence_text(labels[side.label] || labels.to, { folder: other_name }),
            jump_title: jump_title,
            jump_locked: side.folder_locked,
            pill: this.move_pill(json, side.pill),
            no: side.pressed,
            declined: side.declined,
            redirected: json.redirected,
            // A dead site's badge, which its group's switch and its own choices change.
            fate: row.$fate ? json.fate : null,
            reason: row.side == 'in' ? this.move_reason(json) : '',
            no_label: row.side == 'in' ? gettext('Do not put it here') : gettext('Keep it here')
        };
        row.visible = view.visible;
        var signature = JSON.stringify(view);
        if (signature == row.signature) return row.visible;
        row.signature = signature;

        // A move left "to decide" (a copy offered by an earlier version of this screen) reads as the
        // turned-down move it is when applied, crossed out like one. The red wash goes with a pressed
        // ✗, so a "keep"-locked folder's leaving row, which has none, says it with its pill alone.
        row.$el.toggleClass('NB-hidden', !view.visible)
            .removeClass(NEWSBLUR.ReaderOrganizerAI.OUTCOME_CLASSES)
            .addClass('NB-organizer-ai-row-' + (view.outcome == 'ask' ? 'stay' : view.outcome))
            .toggleClass('NB-organizer-ai-row-declined', view.declined);
        row.$jump.attr({ title: view.jump_title, 'aria-label': view.jump_label })
            .toggleClass('NB-organizer-ai-jump-locked', view.jump_locked)
            .toggleClass('NB-organizer-ai-chooser-chosen', view.redirected && row.side == 'out')
            .toggleClass('NB-hidden', !view.jump);
        row.$jump_name.text(view.jump_name);
        // Kept sites have no badge; the words are Final preview's and the Dead sites card's.
        if (row.$fate) {
            row.$fate.toggleClass('NB-hidden', !view.fate)
                .text(view.fate == 'mute' ? gettext('Muted') : view.fate ? this.dead_action_label(view.fate) : '');
        }
        if (view.jump_icon_id && view.jump_icon_id != row.jump_icon_id) {
            row.jump_icon_id = view.jump_icon_id;
            row.$jump_icon.empty().append(this.make_folder_icon(other, 'NB-organizer-ai-jump-icon'));
        }
        if (row.side == 'in') {
            this.write_text(row.$reason, view.reason).toggleClass('NB-hidden', !view.reason);
            row.$reason.attr('title', view.reason ? row.$reason.text() : null);
        }
        var pill = view.pill && view.pill[1];
        row.$pill.toggleClass('NB-hidden', !view.pill);
        if (view.pill) {
            this.write_text(row.$pill, pill).attr({
                'class': 'NB-organizer-ai-pill NB-organizer-ai-pill-' + view.pill[0],
                title: _.isArray(pill) ? this.sentence_text(pill[0], pill[1]) : pill
            });
        }
        row.$choices.toggleClass('NB-hidden', !view.choices);
        row.$no.attr({ 'aria-pressed': view.no ? 'true' : 'false', title: view.no_label, 'aria-label': view.no_label });
        return row.visible;
    },

    // A move row's pill by its code in the review, as [its class, its words]: a site in two folders,
    // in a folder the reader picked, or, from a folder locked to keep its sites, a copy taken,
    // undecided or declined. The removal of an extra copy says where the site stays.
    move_pill: function (json, pill) {
        if (!pill) return null;
        if (pill.code == 'both') return ['both', gettext('In both folders')];
        // On the team's proposal someone else on the team may have chosen it (chosen_label).
        if (pill.code == 'chosen') return ['chosen', this.chosen_label()];
        if (pill.code == 'also_in') {
            return [json.removes_copy ? 'copy' : 'both',
                [gettext('Also in %(folder)s'), { folder: this.review_folder_name(this.review_folder(pill.folder_id)) }]];
        }
        if (pill.code == 'copy_undecided') return ['ask', gettext('Copy undecided')];
        if (pill.code == 'no_copy') return ['stay', gettext('No copy')];
        return null;
    },

    // A row the review no longer shows anywhere, as one of a folder deleted by hand since the
    // proposal was made.
    hide_review_row: function (row) {
        row.visible = false;
        row.signature = null;
        row.$el.addClass('NB-hidden');
        return false;
    },

    // The model's reason, or for a move a merge made, which comes without one, a line of our own. The
    // review gives none for a site sent to a folder the reader chose, since the AI's reason argues
    // for its own folder.
    move_reason: function (json) {
        if (json.reason) return json.reason;
        if (!json.merge_from) return '';
        return [gettext('Moves with %(folder)s as it merges.'),
            { folder: this.review_folder_name(this.review_folder(json.merge_from)) }];
    },

    fill_route_row: function (row) {
        var json = row.move.json;
        if (!json) return this.hide_review_row(row);
        var source = this.review_folder(json.source_id);
        // All moves names the folder the reader picked, when they picked one in By folder.
        var destination = this.review_folder(json.destination_id);
        var view = {
            visible: this.review_shows(json),
            outcome: json.outcome,
            locked: json.route.move_disabled,
            source: this.review_folder_name(source),
            destination: this.review_folder_name(destination),
            destination_id: json.destination_id,
            kept_in: json.removes_copy && json.kept_in ? this.review_folder_name(this.review_folder(json.kept_in)) : null,
            reason: this.move_reason(json),
            pressed: json.route.pressed
        };
        row.visible = view.visible;
        var signature = JSON.stringify(view);
        if (signature == row.signature) return;
        row.signature = signature;

        row.$el.toggleClass('NB-hidden', !view.visible)
            .removeClass(NEWSBLUR.ReaderOrganizerAI.OUTCOME_CLASSES)
            .addClass('NB-organizer-ai-row-' + view.outcome);
        row.$route.toggleClass('NB-organizer-ai-route-locked', !!view.locked);
        row.$source.text(view.source);
        row.$destination.text(view.destination);
        if (row.$destination_icon && view.destination_id != row.destination_icon_id) {
            row.destination_icon_id = view.destination_id;
            row.$destination_icon.empty().append(this.make_folder_icon(destination, 'NB-organizer-ai-route-icon'));
        }
        if (row.$pill) {
            var pill = [gettext('Also in %(folder)s'), { folder: view.kept_in }];
            this.write_text(row.$pill, pill).attr('title', this.sentence_text(pill[0], pill[1]))
                .toggleClass('NB-hidden', !view.kept_in);
        }
        this.write_text(row.$reason, view.reason).toggleClass('NB-hidden', !view.reason);
        _.each(row.buttons, function ($button, route) {
            $button.attr('aria-pressed', route == view.pressed ? 'true' : 'false');
        });
        row.buttons.move.prop('disabled', view.locked)
            .attr('title', view.locked ? gettext('Its folder is locked to keep its sites.') : null);
    },

    // Writes a folder change and returns whether it is shown.
    fill_op_line: function (line) {
        var json = line.op.json;
        if (!json || !line.placed) return this.hide_review_row(line);
        var view = {
            visible: this.review_shows(json),
            approved: json.approved,
            detail: this.op_detail(json.detail),
            reason: json.reason || (json.type == 'remove' ? gettext('Nothing is left in this folder after the other changes.') : ''),
            note: json.blocked ? this.op_blocked_sentence(json.blocked) : ''
        };
        line.visible = view.visible;
        var signature = JSON.stringify(view);
        if (signature == line.signature) return line.visible;
        line.signature = signature;

        var tags = {
            create: gettext('New folder'),
            rename: gettext('Rename'),
            nest: gettext('Nest'),
            merge: gettext('Merge'),
            remove: gettext('Remove')
        };
        line.$el.toggleClass('NB-hidden', !view.visible).toggleClass('NB-organizer-ai-op-rejected', !view.approved);
        line.$tag.text(tags[json.type] || '');
        this.write_text(line.$detail, view.detail).toggleClass('NB-hidden', !view.detail);
        line.$reason.text(view.reason).toggleClass('NB-hidden', !view.reason);
        line.$note.text(view.note).toggleClass('NB-hidden', !view.note);
        line.$no.attr({ 'aria-pressed': view.approved ? 'false' : 'true', title: gettext('Reject'), 'aria-label': gettext('Reject') });
        return line.visible;
    },

    // What a folder change says besides its kind, from the review's `detail`: where a new folder is
    // made, a rename's names, where a folder is nested or merged.
    op_detail: function (detail) {
        if (!detail) return '';
        var name = this.review_folder_name(this.review_folder(detail.folder_id));
        if (detail.code == 'inside') return [gettext('Inside %(folder)s'), { folder: name }];
        if (detail.code == 'rename') {
            return [gettext('“%(old)s” becomes “%(new)s”'), { old: detail.old || '', 'new': detail['new'] || '' }];
        }
        if (detail.code == 'nest') return [gettext('Goes inside %(folder)s'), { folder: name }];
        if (detail.code == 'merge') return [gettext('Into %(folder)s, then removed'), { folder: name }];
        return '';
    },

    // The pill on a move sent to a folder chosen instead of the one the AI proposed. On the team's run
    // a teammate may have chosen it.
    chosen_label: function () {
        return this.is_team_proposal()
            ? pgettext('a mark on a site sent to a folder someone on the team chose instead of the one the AI proposed', 'Chosen instead')
            : pgettext('a mark on a site the reader sent to a folder of their own choosing instead of the one the AI proposed', 'Your choice');
    },

    // Why an approved folder change will not happen with the reader's other choices, by the review's
    // code for it.
    op_blocked_sentence: function (blocked) {
        if (blocked.code == 'not_empty') {
            var count = blocked.count || 0;
            if (!count) return gettext('Stays, because a folder inside it stays.');
            return interpolate(ngettext('Stays, because %(count)s site stays in it.', 'Stays, because %(count)s sites stay in it.', count),
                { count: Inflector.commas(count) }, true);
        }
        if (blocked.code == 'empty') return gettext("Nothing goes into this folder, so it won't be made.");
        if (blocked.code == 'name_taken') return gettext('Another folder there already has this name.');
        // On the team's run the choices are everyone's.
        var is_team = this.is_team_proposal();
        if (blocked.code == 'folder_rejected') {
            return is_team ? gettext('It needs a new folder that was turned down.') : gettext('It needs a new folder you rejected.');
        }
        return is_team ? gettext("This change doesn't fit with the other choices.") : gettext("This change doesn't fit with your other choices.");
    },

    // Writes a dead site row and returns whether it is shown. Every dead site starts with its
    // suggestion, so none is ever to decide, and a kept one counts as rejected.
    fill_dead_row: function (row) {
        var json = row.dead.json;
        if (!json) return this.hide_review_row(row);
        var view = {
            visible: this.review_shows(json),
            action: json.action,
            suggested: json.suggested_choice
        };
        row.visible = view.visible;
        var signature = JSON.stringify(view);
        if (signature == row.signature) return row.visible;
        row.signature = signature;

        row.$el.toggleClass('NB-hidden', !view.visible).toggleClass('NB-organizer-ai-dead-default', view.suggested);
        _.each(row.buttons, function ($button, action) {
            $button.attr('aria-pressed', action == view.action ? 'true' : 'false');
        });
        return row.visible;
    },

    // Writes a suggested site's row, on its folder's card or in All moves, and returns whether it is
    // shown. Every suggestion starts approved, so none is ever to decide, and its ✗ alone toggles it.
    // One the reader turned down is crossed out with its ✗ pressed; one that can't be added has no
    // button and says why, in the words the applied screen uses for it (skip_reason).
    fill_add_row: function (row) {
        var json = row.add.json;
        if (!json || (!row.in_list && !row.placed)) return this.hide_review_row(row);
        var view = {
            visible: this.review_shows(json),
            rejected: json.rejected,
            blocked: !!json.blocked,
            destination: row.in_list ? this.review_folder_name(this.review_folder(json.destination_id)) : '',
            reason: json.reason || '',
            note: json.blocked ? this.skip_reason(json.blocked.code) : ''
        };
        row.visible = view.visible;
        var signature = JSON.stringify(view);
        if (signature == row.signature) return row.visible;
        row.signature = signature;

        row.$el.toggleClass('NB-hidden', !view.visible)
            .toggleClass('NB-organizer-ai-row-stay', view.rejected)
            .toggleClass('NB-organizer-ai-row-declined', view.rejected)
            .toggleClass('NB-organizer-ai-add-blocked', view.blocked);
        if (row.$destination) row.$destination.text(view.destination);
        row.$reason.text(view.reason).toggleClass('NB-hidden', !view.reason);
        row.$note.text(view.note).toggleClass('NB-hidden', !view.note);
        row.$choices.toggleClass('NB-hidden', view.blocked);
        var no_label = gettext('Skip this site');
        row.$no.attr({ 'aria-pressed': view.rejected ? 'true' : 'false', title: no_label, 'aria-label': no_label });
        return row.visible;
    },

    // The card's section heads, counting the rows the filter shows, like "Leaving 9" on a folder's card.
    fill_dead_sections: function (counts) {
        var titles = {
            failing: npgettext('a short heading: the name of a group of sites whose feeds fail to load, then how many there are',
                'Failing to fetch %(count)s', 'Failing to fetch %(count)s', counts.failing),
            quiet: npgettext('a short heading: the name of a group of sites that have stopped publishing, then how many there are',
                'No new stories %(count)s', 'No new stories %(count)s', counts.quiet)
        };
        _.each(this.review.dead_sections, function (section, group) {
            section.$el.toggleClass('NB-hidden', !counts[group]);
            section.$title.text(interpolate(titles[group], { count: Inflector.commas(counts[group]) }, true));
        });
    },

    // The Dead sites module, from the review's dead site groups, whatever the filter shows: how many
    // sites each has, the segment for the action they all have, or, when they differ, no segment and
    // how they split. A group the review leaves out has no sites, and the module goes when both are.
    fill_dead_groups: function () {
        var review = this.review;
        if (!review.dead_controls) return;
        var groups = {};
        _.each(review.data.dead_groups || [], function (entry) { groups[entry.group] = entry; });
        var any_site = false;
        _.each(review.dead_controls, function (control, group) {
            var entry = groups[group] || {};
            var counts = _.extend({ keep: 0, mute: 0, unsubscribe: 0 }, entry.counts);
            var total = entry.total || 0;
            var used = _.filter(NEWSBLUR.ReaderOrganizerAI.DEAD_ACTIONS, function (action) { return counts[action]; });
            var view = { total: total, counts: counts, pressed: entry.pressed || null };
            any_site = any_site || total > 0;
            var signature = JSON.stringify(view);
            if (signature == control.signature) return;
            control.signature = signature;

            control.$el.toggleClass('NB-hidden', !total);
            control.$count.text(interpolate(ngettext('%(count)s site', '%(count)s sites', total), { count: Inflector.commas(total) }, true));
            _.each(control.buttons, function ($button, action) {
                var pressed = action == view.pressed;
                $button.toggleClass('NB-active', pressed).attr('aria-pressed', pressed ? 'true' : 'false');
            });
            var split = {
                keep: npgettext('how many sites are currently chosen to be kept, a short status shown before anything is applied',
                    '%(count)s set to keep', '%(count)s set to keep', counts.keep),
                mute: npgettext('how many sites are currently chosen to be muted, a short status shown before anything is applied',
                    '%(count)s set to mute', '%(count)s set to mute', counts.mute),
                unsubscribe: npgettext('how many sites are currently chosen to be unsubscribed from, a short status shown before anything is applied',
                    '%(count)s set to unsubscribe', '%(count)s set to unsubscribe', counts.unsubscribe)
            };
            control.$split.toggleClass('NB-hidden', !total || !!view.pressed).empty().append(_.map(used, function (action) {
                return $.make('span', interpolate(split[action], { count: Inflector.commas(counts[action]) }, true));
            }));
        });
        this.$review_dead_title.toggleClass('NB-hidden', !any_site);
        this.$review_dead_groups.toggleClass('NB-hidden', !any_site);
    },

    // The Suggested sites module, from the review's `suggest`, whatever the filter shows: how many
    // suggestions are in play (0 at None), the level's segment pressed, and, when some of them are
    // turned down, how they split, as the Dead sites module shows a group (fill_dead_groups). Hidden
    // when the proposal holds no suggestions at any level, so a proposal made without them looks as
    // it always has; at None it stays, so they can be turned back on.
    fill_suggest_module: function () {
        var review = this.review;
        var control = review.suggest_control;
        if (!control) return;
        var suggest = review.data.suggest || {};
        var counts = _.extend({ add: 0, skip: 0 }, suggest.counts);
        var total = suggest.total || 0;
        var view = {
            shown: !!suggest.shown,
            total: total,
            counts: counts,
            pressed: suggest.level,
            room: this.team_room(suggest),
            adding: suggest.adding,
            team: this.team_name()
        };
        var signature = JSON.stringify(view);
        if (signature == control.signature) return;
        control.signature = signature;

        this.$review_suggest_title.toggleClass('NB-hidden', !view.shown);
        this.$review_suggest.toggleClass('NB-hidden', !view.shown);
        control.$count.text(interpolate(ngettext('%(count)s site', '%(count)s sites', total), { count: Inflector.commas(total) }, true));
        _.each(control.buttons, function ($button, level) {
            var pressed = level == view.pressed;
            $button.toggleClass('NB-active', pressed).attr('aria-pressed', pressed ? 'true' : 'false');
        });
        var split = {
            add: npgettext('how many suggested sites are currently chosen to be added, a short status shown before anything is applied',
                '%(count)s set to add', '%(count)s set to add', counts.add),
            skip: npgettext('how many suggested sites are currently chosen to be left out, a short status shown before anything is applied',
                '%(count)s set to skip', '%(count)s set to skip', counts.skip)
        };
        control.$split.toggleClass('NB-hidden', !counts.skip).empty().append(_.map(['add', 'skip'], function (action) {
            return $.make('span', interpolate(split[action], { count: Inflector.commas(counts[action]) }, true));
        }));
        var room_text = this.suggest_room_sentence(view.room, view.adding);
        control.$room.text(room_text).toggleClass('NB-hidden', !room_text);
    },

    // How many more sites there is room for once this apply has run, or null for no limit, from the
    // review's `suggest` (suggest_room in apps/reorganize/review.py). On a team the review leaves the
    // team's shared room out, since it changes with every site a teammate follows on their own, and
    // sends what this apply frees of it (`frees`), which is added here to the limits' sites_left
    // (apps/reorganize/usage.py). That is an estimate on a team: the apply also lets a suggested site
    // a teammate follows take no place, and a muted site a teammate still follows free none
    // (suggest_room_sentence). Null too for a reader who can't apply.
    team_room: function (suggest) {
        if (!_.isNumber(suggest.frees)) return _.isNumber(suggest.room) ? suggest.room : null;
        var left = this.limits && this.limits.can_apply ? this.limits.sites_left : null;
        return _.isNumber(left) ? left + suggest.frees : null;
    },

    // The name of the reader's active team, whatever their role, from the limits
    // (apps/reorganize/usage.py), or null on no team.
    team_name: function () {
        var name = this.limits && this.limits.team_name;
        return _.isString(name) && name ? name : null;
    },

    // One plain line when the room can't take every site set to be added, or '': `room` is how many
    // more sites there is room for once the apply has run (team_room), null for no limit. A reader on
    // no team is told how many will be left out, which the review counts exactly. On a team the room
    // is shared and the page knows only the reader's own sites, so the line names the team's room and
    // says what may happen, never what will; the apply's result says which sites it added
    // (skipped_add_lines).
    suggest_room_sentence: function (room, adding) {
        if (!_.isNumber(room) || adding <= room) return '';
        var team = this.team_name();
        if (team) {
            if (!room) {
                return interpolate(gettext('%(team)s has no room for more sites, so suggested sites may not be added.'), { team: team }, true);
            }
            return interpolate(ngettext('%(team)s has room for %(count)s more site.', '%(team)s has room for %(count)s more sites.', room),
                { team: team, count: Inflector.commas(room) }, true) + ' ' +
                gettext('Some suggested sites may be left out.');
        }
        if (!room) return gettext("Your plan has no room for more sites, so these won't be added.");
        return interpolate(ngettext('Your plan has room for %(count)s more site.', 'Your plan has room for %(count)s more sites.', room),
            { count: Inflector.commas(room) }, true) + ' ' +
            interpolate(ngettext('%(count)s suggested site will be left out.', '%(count)s suggested sites will be left out.', adding - room),
                { count: Inflector.commas(adding - room) }, true);
    },

    // Writes a card and returns whether it is shown: the review lists the filters it shows under.
    fill_card: function (card) {
        var json = card.json;
        var folder = this.review_folder(card.id);
        if (!json || !folder) {
            card.visible = false;
            card.signature = null;
            card.$el.addClass('NB-hidden');
            return false;
        }
        var visible = _.contains(json.filters || [], this.review_filter);
        card.visible = visible;
        var counts = {};
        _.each(['arriving', 'suggested', 'leaving'], function (side) {
            counts[side] = _.filter(card[side].rows, function (row) { return row.visible; }).length;
        });
        var count = json.count || {};
        var count_text = count.before == count.after
            ? interpolate(ngettext('%(count)s site', '%(count)s sites', count.after), { count: Inflector.commas(count.after) }, true)
            : interpolate(ngettext('%(before)s → %(count)s site', '%(before)s → %(count)s sites', count.after),
                { before: Inflector.commas(count.before), count: Inflector.commas(count.after) }, true);
        var icon_state = card.icon && folder.icon ? folder.icon.state : null;
        var view = {
            visible: visible,
            parent: folder.parent_name || '',
            name: this.review_folder_name(folder),
            gone: json.gone,
            count: count_text,
            // The note is about the whole folder, so it shows only under Everything.
            note: this.review_filter == 'all' ? this.card_note(json.note) : '',
            icon: icon_state
        };
        var signature = JSON.stringify(view);
        if (signature != card.signature) {
            card.signature = signature;
            if (card.icon) this.fill_card_icon(card, folder, icon_state);
            card.$el.toggleClass('NB-hidden', !visible).toggleClass('NB-organizer-ai-card-gone', view.gone);
            card.$parent_name.text(view.parent);
            card.$parent.toggleClass('NB-hidden', !view.parent);
            card.$name.text(view.name);
            card.$count.text(view.count);
            card.$note.text(view.note).toggleClass('NB-hidden', !view.note);
        }
        // The sections follow their rows' states as well as their counts, since the bulk links
        // depend on what the rows are set to.
        this.fill_card_section(card, card.arriving, counts.arriving, 'arriving');
        this.fill_card_section(card, card.suggested, counts.suggested, 'suggested');
        this.fill_card_section(card, card.leaving, counts.leaving, json.leaving_mode == 'copies' ? 'copies' : 'leaving');
        this.fill_card_tools(card);
        return visible;
    },

    // A card's note by the review's code: a locked folder, or how many of its sites no change touches.
    card_note: function (note) {
        if (!note) return '';
        if (note.code == 'skip_locked') return gettext('Left out. Nothing in this folder changes.');
        if (note.code == 'keep_locked') return gettext('Nothing leaves this folder.');
        var count = note.count || 0;
        if (note.code == 'others') {
            return interpolate(ngettext('%(count)s other site here is not part of any change.', '%(count)s other sites here are not part of any change.', count),
                { count: Inflector.commas(count) }, true);
        }
        if (note.code == 'none_changed') {
            return interpolate(ngettext('%(count)s site here, none part of any change.', '%(count)s sites here, none part of any change.', count),
                { count: Inflector.commas(count) }, true);
        }
        return '';
    },

    // A card's header with its folder's new icon, by its state: the folder drawn with it and marked
    // New icon, or, turned down, drawn as it is now and marked Icon skipped with its ✗ pressed.
    // Without one on offer, the folder is drawn as it is now and nothing is marked.
    fill_card_icon: function (card, folder, state) {
        var $box = this.make_review_folder_icon(folder, 'NB-organizer-ai-card-icon');
        card.$icon_box.replaceWith($box);
        card.$icon_box = $box;
        card.$icon_choice.toggleClass('NB-hidden', !state);
        if (!state) return;
        card.$icon_mark.text(this.icon_mark_text(state)).toggleClass('NB-organizer-ai-op-tag-create', state == 'new');
        var label = gettext('Skip this icon');
        card.$icon_no.attr({ 'aria-pressed': state == 'skipped' ? 'true' : 'false', title: label, 'aria-label': label });
    },

    // A section's head: its name and how many rows the filter shows, and the bulk choices the review
    // offers for them under the filter, each covering the rows it names.
    fill_card_section: function (card, section, count, mode) {
        var by_filter = (card.json.bulk_by_filter || {})[this.review_filter] || {};
        var bulk_count = (by_filter.bulk_counts || {})[section.side] || 0;
        var bulk = _.map((by_filter.bulk || {})[section.side] || [], _.bind(function (choice) {
            return [choice, this.bulk_label(choice, bulk_count)];
        }, this));
        // The links' labels belong in the signature, since a link can carry its own count.
        var signature = JSON.stringify([mode, count, bulk]);
        if (signature == section.signature) return;
        section.signature = signature;
        section.$el.toggleClass('NB-hidden', !count);
        if (!count) return;
        var titles = {
            arriving: ngettext('Arriving %(count)s', 'Arriving %(count)s', count),
            suggested: npgettext('a short heading over the new sites suggested for a folder, then how many there are',
                'Suggested %(count)s', 'Suggested %(count)s', count),
            leaving: ngettext('Leaving %(count)s', 'Leaving %(count)s', count),
            copies: ngettext('Offered elsewhere as a copy %(count)s', 'Offered elsewhere as copies %(count)s', count)
        };
        section.$el.removeClass('NB-organizer-ai-section-arriving NB-organizer-ai-section-suggested NB-organizer-ai-section-leaving NB-organizer-ai-section-copies')
            .addClass('NB-organizer-ai-section-' + mode);
        section.$title.text(interpolate(titles[mode], { count: Inflector.commas(count) }, true));
        if (mode == 'suggested') section.$title.prepend(this.make_suggest_icon());
        section.$bulk.empty().append(_.map(bulk, function (choice) {
            return $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-link',
                'data-review': 'bulk',
                'data-id': card.index,
                'data-value': choice[0]
            }, choice[1]);
        }));
    },

    // A bulk choice's words. Letting the sites go, adding them or skipping them says how many: every
    // row the choice covers (`count`).
    bulk_label: function (choice, count) {
        var values = { count: Inflector.commas(count) };
        if (choice == 'accept') return gettext('Accept all');
        if (choice == 'reject') return gettext('Reject all');
        if (choice == 'add_all') return interpolate(ngettext('Add this %(count)s site', 'Add these %(count)s sites', count), values, true);
        if (choice == 'skip_all') return interpolate(ngettext('Skip this %(count)s site', 'Skip these %(count)s sites', count), values, true);
        if (choice == 'let_go') return interpolate(ngettext('Move this %(count)s site', 'Move these %(count)s sites', count), values, true);
        if (choice == 'keep') return gettext('Keep all here');
        if (choice == 'decline') return gettext('Decline all copies');
        return '';
    },

    // A folder's lock: the lock toggle (make_lock_toggle), "Locked with parent" under a locked folder,
    // and nothing for the top level or a new folder. A toggle the keyboard was on keeps it.
    fill_card_tools: function (card) {
        var json = card.json || {};
        var signature = JSON.stringify([json.lock_tool, json.locked]);
        if (signature == card.tools_signature) return;
        card.tools_signature = signature;
        var had_focus = $.contains(card.$tools[0], document.activeElement);
        card.$tools.empty();
        if (json.lock_tool == 'with_parent') {
            card.$tools.append($.make('span', { className: 'NB-organizer-ai-locked-with-parent' }, [
                $.make('span', { className: 'NB-organizer-ai-lock-icon' }),
                gettext('Locked with parent')
            ]));
        } else if (json.lock_tool == 'toggle') {
            card.$tools.append(this.make_lock_toggle(!!json.locked, { 'data-review': 'lock', 'data-id': card.index }));
            if (had_focus) $('button.NB-organizer-ai-lock-toggle', card.$tools).focus();
        }
    },

    // Cards in the review's order, the order of the folders after the changes: alphabetical, each
    // folder followed by the folders inside it. A card the review no longer lists goes last, hidden.
    order_review_cards: function () {
        var review = this.review;
        var ordered = _.compact(_.map(review.data.cards || [], function (json) { return review.cards_by_folder[json.folder_id]; }));
        ordered = ordered.concat(_.difference(review.cards, ordered));
        var order = _.pluck(ordered, 'index').join(',');
        if (order == review.card_order) return;
        review.card_order = order;
        this.$review_cards.append(_.pluck(ordered, '$el'));
    },

    // The folders no card is shown for, listed once at the end.
    fill_unchanged: function (show) {
        var review = this.review;
        var folders = show ? _.compact(_.map(review.data.unchanged || [], _.bind(this.review_folder, this))) : [];
        var signature = JSON.stringify(_.map(folders, function (folder) { return [folder.id, folder.name, folder.after]; }));
        if (signature == review.unchanged_signature) return;
        review.unchanged_signature = signature;
        this.$review_unchanged.empty().toggleClass('NB-hidden', !folders.length);
        if (!folders.length) return;
        this.$review_unchanged.append(
            $.make('span', { className: 'NB-organizer-ai-unchanged-title' }, gettext('No changes')),
            _.map(folders, _.bind(function (folder) {
                return $.make('span', { className: 'NB-organizer-ai-unchanged-folder' }, [
                    $.make('span', { className: 'NB-organizer-ai-unchanged-name', dir: 'auto' }).text(this.review_folder_name(folder)),
                    $.make('span', { className: 'NB-organizer-ai-unchanged-count' }).text(Inflector.commas(folder.after))
                ]);
            }, this))
        );
    },

    fill_review_toolbar: function () {
        var view = this.effective_review_view();
        $('.NB-organizer-ai-switch-option', this.$review_switch).each(function () {
            var is_active = $(this).attr('data-value') == view;
            $(this).toggleClass('NB-active', is_active).attr('aria-pressed', is_active ? 'true' : 'false');
        });
    },

    // The filters' counts, from the review's tally, and the chosen one. They don't apply to the Final
    // preview, so there they stay where they are, dimmed and disabled, and the column below them
    // doesn't move.
    fill_review_filters: function (tally) {
        var counts = { all: '', open: tally.open, no: tally.rejected, both: tally.two_folders, suggested: tally.suggested };
        var filter = this.review_filter;
        var inert = this.effective_review_view() == 'preview';
        this.$review_filters.toggleClass('NB-organizer-ai-filters-inert', inert);
        $('.NB-organizer-ai-filter', this.$review_filters).each(function () {
            var value = $(this).attr('data-value');
            $(this).attr('aria-pressed', value == filter ? 'true' : 'false').prop('disabled', inert);
            $('.NB-organizer-ai-filter-count', this).text(counts[value] === '' ? '' : Inflector.commas(counts[value] || 0));
        });
    },

    // The tally counts only what will happen: approved, rejected, and still to decide, which is
    // copies on offer.
    fill_review_tally: function (tally) {
        var numbers = { approved: tally.approved, rejected: tally.rejected, open: tally.open };
        _.each(numbers, _.bind(function (number, kind) {
            $('.NB-organizer-ai-tally-' + kind + ' .NB-organizer-ai-tally-number', this.$review_tally).text(Inflector.commas(number || 0));
        }, this));
    },

    // The folders as they will be, alphabetical, with what arrives and leaves each one, from the
    // review's outline. A folder that goes is struck through where it was.
    fill_review_outline: function () {
        var review = this.review;
        var items = _.map(review.data.outline || [], _.bind(function (row) {
            return _.extend({ name: this.review_folder_name(this.review_folder(row.folder_id)) }, row);
        }, this));
        var signature = JSON.stringify(items);
        if (signature == review.outline_signature) return;
        review.outline_signature = signature;
        review.outline_rows = {};
        this.$review_outline.empty().append(_.map(items, function (item) {
            var changes = [];
            if (item.arrivals) {
                changes.push($.make('span', { className: 'NB-organizer-ai-outline-in' },
                    interpolate(gettext('+%(count)s'), { count: Inflector.commas(item.arrivals) }, true)));
            }
            if (item.departures) {
                changes.push($.make('span', { className: 'NB-organizer-ai-outline-out' },
                    interpolate(gettext('−%(count)s'), { count: Inflector.commas(item.departures) }, true)));
            }
            var $button = $.make('button', {
                type: 'button',
                className: 'NB-organizer-ai-outline-folder',
                'data-review': 'goto',
                'data-id': item.folder_id,
                title: item.name
            }, [
                $.make('span', { className: 'NB-organizer-ai-outline-name' }, [
                    item.locked && $.make('span', { className: 'NB-organizer-ai-lock-icon' }),
                    $.make('span', { className: 'NB-organizer-ai-outline-name-text', dir: 'auto' }).text(item.name)
                ]),
                $.make('span', { className: 'NB-organizer-ai-outline-counts' }, changes.concat([
                    $.make('span', { className: 'NB-organizer-ai-outline-total' }, Inflector.commas(item.after))
                ]))
            ]);
            $button.css({ 'padding-inline-start': (4 + item.depth * 12) + 'px' });
            review.outline_rows[item.folder_id] = $button[0];
            return $.make('li', { className: 'NB-organizer-ai-outline-item' + (item.gone ? ' NB-organizer-ai-outline-gone' : '') }, [$button]);
        }));
        // The rebuilt rows mark the folder the list is showing again (spy_review).
        var current = review.spy_id && review.outline_rows[review.spy_id];
        if (current) current.setAttribute('aria-current', 'location');
    },

    // A proposal can be revised as many times as the reader likes, on every plan, so the box is only
    // ever held back while a revision is being sent. It says why the last one was refused, if it
    // was, and what the proposal on screen was revised to.
    fill_revise_box: function () {
        if (!this.$revise_notes) return;
        var proposal = this.proposal;
        var notes = [];
        if (this.revise_error) {
            notes.push($.make('div', { className: 'NB-organizer-ai-error', role: 'alert' }).text(this.revise_error_text()));
        }
        if (proposal.revision_request) {
            // On the team's proposal, a teammate may have asked for it, or an account deleted since.
            var reviser = proposal.revised_by;
            var message = gettext('Revised as you asked: “%(request)s”');
            if (this.is_team_proposal() && !this.is_me(reviser)) {
                message = _.isObject(reviser) && reviser.username
                    ? gettext('Revised as %(name)s asked: “%(request)s”')
                    : gettext('Revised as asked: “%(request)s”');
            }
            notes.push($.make('p', { className: 'NB-organizer-ai-note NB-organizer-ai-revise-last' },
                this.sentence(message, { name: _.isObject(reviser) ? reviser.username : '', request: proposal.revision_request })));
        }
        this.$revise_notes.empty().append(notes);
        this.$revise_button.prop('disabled', this.revising).toggleClass('NB-disabled', this.revising)
            .text(this.revising ? gettext('Revising...') : gettext('Revise proposal'));
    },

    fill_review_apply: function (tally) {
        var approved = tally.approved || 0;
        var open = tally.open || 0;
        var signature = JSON.stringify([approved, open, this.limits && this.limits.can_apply]);
        if (signature == this.review.apply_signature) return;
        this.review.apply_signature = signature;
        // A note only while something is still to decide; with nothing left there is none, and no gap.
        var $note = open ? $.make('p', { className: 'NB-organizer-ai-note' }).text(interpolate(ngettext(
            '%(count)s still to decide. Anything left undecided stays as it is.',
            '%(count)s still to decide. Anything left undecided stays as it is.', open),
            { count: Inflector.commas(open) }, true)) : null;
        this.$review_apply.empty();
        if (this.limits && !this.limits.can_apply) {
            this.$review_apply.append(
                NEWSBLUR.utils.make_archive_callout(gettext('Applying changes needs Premium Archive. Your decisions are saved and will be here after you upgrade.'), {
                    on_upgrade: _.bind(this.open_upgrade, this)
                }),
                $note
            );
            return;
        }
        this.$review_apply.append(
            $.make('button', {
                type: 'button',
                className: 'NB-modal-submit-button NB-modal-submit-green NB-organizer-ai-apply-button' + (approved ? '' : ' NB-disabled'),
                'data-review': 'apply',
                disabled: approved ? null : 'disabled'
            }, interpolate(ngettext('Apply %(count)s change', 'Apply %(count)s changes', approved),
                { count: Inflector.commas(approved) }, true)),
            $note
        );
    },

    update_review_error: function () {
        if (!this.$review_error) return;
        var code = this.review_error || (this.error_code == 'locks_failed' ? 'locks_failed' : null);
        this.$review_error.toggleClass('NB-hidden', !code).text(code ? this.error_message(code) : '');
    },

    // =====================
    // = Review: decisions =
    // =====================

    // A click on the review. Each choice flips its control at once (flip_control) and goes to the
    // server as an intent (queue_intent); the answer redraws the review.
    handle_review_action: function ($target) {
        var action = $target.attr('data-review');
        var id = $target.attr('data-id');
        var value = $target.attr('data-value');
        var anchor = $target[0];
        var pressed = $target.attr('aria-pressed') == 'true';
        // A segment already pressed changes nothing.
        var segment_pressed = _.contains(['route', 'dead', 'dead_group', 'suggest_level'], action) && pressed;

        if (action == 'move') {
            this.decide($target, { 'do': 'toggle_move', id: id });
        } else if (action == 'route') {
            if (!segment_pressed) this.decide($target, { 'do': 'route', id: id, value: value });
        } else if (action == 'op') {
            this.decide($target, { 'do': 'toggle_op', id: id });
        } else if (action == 'dead') {
            if (!segment_pressed) this.decide($target, { 'do': 'dead', id: id, value: value });
        } else if (action == 'dead_group') {
            if (!segment_pressed) this.decide($target, { 'do': 'dead_group', group: id, value: value });
        } else if (action == 'add') {
            this.decide($target, { 'do': 'toggle_add', id: id });
        } else if (action == 'icon') {
            this.decide($target, { 'do': 'toggle_icon', id: id });
        } else if (action == 'suggest_level') {
            if (!segment_pressed) this.decide($target, { 'do': 'level', value: value });
        } else if (action == 'bulk') {
            this.decide_bulk(parseInt(id, 10), value, anchor);
        } else if (action == 'jump') {
            this.jump_to_move(id, value);
        } else if (action == 'choose_folder') {
            this.open_folder_chooser(id, anchor);
        } else if (action == 'goto') {
            this.go_to_folder(id);
        } else if (action == 'preview_folder') {
            this.toggle_preview_folder(id, anchor);
        } else if (action == 'preview_reject') {
            // The site's row may move to another folder, so the focus follows it to its new ✗
            // (restore_preview_focus).
            this.review.refocus = { kind: value, ids: id.split(',') };
            this.decide($target, { 'do': 'preview_change', kind: value, id: id });
        } else if (action == 'view') {
            this.set_review_view(value);
        } else if (action == 'filter') {
            this.set_review_filter(value);
        } else if (action == 'lock') {
            this.toggle_review_lock(parseInt(id, 10), anchor);
        } else if (action == 'revise') {
            this.revise();
        } else if (action == 'apply') {
            this.after_saves(_.bind(this.apply_changes, this));
        }
    },

    decide: function ($target, intent) {
        this.flip_control($target);
        this.queue_intent(intent, $target[0]);
    },

    // What a click shows before the server answers: the control it was on, pressed or not, and for a
    // segment the others in its group let go. Everything else follows the answer.
    flip_control: function ($target) {
        var action = $target.attr('data-review');
        this.review.flipped = true;
        if (_.contains(['route', 'dead', 'dead_group', 'suggest_level'], action)) {
            var $group = $target.closest('[role="group"], .NB-organizer-ai-choices');
            $group.find('[data-review="' + action + '"]').each(function () {
                var pressed = this === $target[0];
                $(this).attr('aria-pressed', pressed ? 'true' : 'false');
                if (action == 'dead_group' || action == 'suggest_level') $(this).toggleClass('NB-active', pressed);
            });
            return;
        }
        var pressed = $target.attr('aria-pressed') != 'true';
        $target.attr('aria-pressed', pressed ? 'true' : 'false');
        if (action == 'move' || action == 'add') $target.closest('.NB-organizer-ai-row').toggleClass('NB-organizer-ai-row-declined', pressed);
        if (action == 'op') $target.closest('.NB-organizer-ai-op').toggleClass('NB-organizer-ai-op-rejected', pressed);
    },

    // What applying does, once every choice has been saved and drawn: ask first, on the confirm screen.
    apply_changes: function () {
        if (this.screen != 'review' || this.applying) return;
        this.review_scroll = this.$review_list ? this.$review_list.scrollTop() : 0;
        this.confirming = true;
        this.clear_notice();
        this.render();
    },

    // A bulk choice covers the rows of that section the filter shows, which the server works out
    // from the filter. Nothing flips first: the answer shows every row it changed.
    decide_bulk: function (card_index, choice, anchor) {
        var card = this.review.cards[card_index];
        if (!card) return;
        this.queue_intent({ 'do': 'bulk', folder_id: card.id, choice: choice, filter: this.review_filter }, anchor);
    },

    // Queues what the reader did, an intent of apps/reorganize/intents.py, and sends it. `anchor`, the
    // element clicked, stays where it is on screen when the answer redraws the review.
    queue_intent: function (intent, anchor) {
        this.pending_actions.push(intent);
        if (anchor) this.review.anchor_element = anchor;
        this.dismiss_revise_failure();
        this.send_decisions();
    },

    // One save at a time, sending every intent queued since the last one, in order. The answer to the
    // last one in flight is drawn (take_review); a failure shows the review the server holds, or loads
    // the status when the refusal has none.
    send_decisions: function () {
        if (this.saving_decisions || !this.pending_actions.length) return;
        var proposal_id = this.review_for;
        var actions = this.pending_actions;
        this.pending_actions = [];
        this.saving_decisions = true;
        var scope_count = this.scope_count;
        this.review_requests += 1;
        this.model.reorganize_save_decisions(proposal_id, actions, _.bind(function (data) {
            this.review_requests -= 1;
            // An answer about the scope the reader has left changes nothing here (reset_run).
            if (scope_count != this.scope_count) return;
            this.saving_decisions = false;
            if (this.closed || proposal_id != this.review_for) return;
            if (this.review_error) {
                this.review_error = null;
                this.update_review_error();
            }
            if (this.proposal && this.proposal.id == proposal_id && data.decisions) this.proposal.decisions = data.decisions;
            // A team's proposal: the version of the choices this answer's review shows, which an
            // apply sends (adopt_decisions).
            this.adopt_decisions(data.decisions_version);
            this.take_review(proposal_id, data.review);
            this.send_decisions();
            this.check_save_waiters();
        }, this), _.bind(function (data) {
            this.review_requests -= 1;
            if (scope_count != this.scope_count) return;
            this.saving_decisions = false;
            this.pending_actions = [];
            this.cancel_save_waiters();
            if (this.closed || proposal_id != this.review_for) return;
            if (this.scope == 'team' && this.is_team_refusal(data)) {
                this.leave_team_run(data.reason);
                return;
            }
            var reason = data && data.reason;
            this.review_error = _.contains(['replaced', 'already_applied', 'not_ready', 'not_found', 'proposal_expired', 'invalid_decisions'], reason)
                ? reason
                : 'decisions_failed';
            this.update_review_error();
            if (data && data.review) {
                this.take_review(proposal_id, data.review);
            } else {
                this.load_status();
            }
        }, this), this.wants_preview());
    },

    // A review the server sent for proposal `proposal_id`, in the answer to a save. It is the
    // proposal's review from now on, and the screen draws it once no other save is queued or on its
    // way, since each of those answers with a newer one.
    take_review: function (proposal_id, review) {
        if (!review || !this.proposal || this.proposal.id != proposal_id) return;
        this.proposal.review = review;
        if (!this.review || this.review.proposal_id != proposal_id || this.review_busy()) return;
        this.review.data = review;
        this.render_review();
    },

    // Whether intents are queued, or a save that answers with a review is on its way.
    review_busy: function () {
        return this.pending_actions.length > 0 || this.review_requests > 0;
    },

    // After a review answer is drawn, the keyboard goes back to a Final preview ✗ that was pressed, on
    // the site's row wherever it is now, when its old row went and took the focus with it.
    restore_preview_focus: function () {
        var refocus = this.review.refocus;
        if (!refocus || this.review_busy()) return;
        this.review.refocus = null;
        var focused = document.activeElement;
        if (focused && focused !== document.body && $.contains(document.documentElement, focused)) return;
        var $reject = this.$review_preview.find('.NB-organizer-ai-preview-reject').filter(function () {
            return !$(this).hasClass('NB-hidden') && _.contains(refocus.ids, $(this).attr('data-id')) &&
                (refocus.kind == 'moves' || $(this).attr('data-value') == refocus.kind);
        }).first();
        if ($reject.length) $reject.focus();
    },

    // Runs `callback` once every choice has been saved and its answer drawn, or `cancelled` if a save
    // fails first.
    after_saves: function (callback, cancelled) {
        if (!this.review_busy()) {
            callback();
            return;
        }
        this.save_waiters.push({ callback: callback, cancelled: cancelled });
    },

    check_save_waiters: function () {
        if (this.review_busy()) return;
        var waiters = this.save_waiters;
        this.save_waiters = [];
        _.each(waiters, function (waiter) { waiter.callback(); });
    },

    cancel_save_waiters: function () {
        var waiters = this.save_waiters;
        this.save_waiters = [];
        _.each(waiters, function (waiter) { if (waiter.cancelled) waiter.cancelled(); });
    },

    // Locks apply as they are when the proposal is applied, so changing one here changes outcomes.
    // The toggle flips at once and the review that comes back with the save (save_locks) redraws the
    // rest. The card's toggle is rebuilt then, so keyboard focus goes to the new one (fill_card_tools).
    toggle_review_lock: function (card_index, anchor) {
        var card = this.review.cards[card_index];
        var path = card && this.review_folder_path(card.id);
        if (!path || !path.length) return;
        var locked = $(anchor).attr('aria-pressed') != 'true';
        var paths = this.lock_paths_with(path, locked);
        this.set_own_lock(path, locked);
        var had_focus = anchor === document.activeElement;
        card.$tools.empty().append(this.make_lock_toggle(locked, { 'data-review': 'lock', 'data-id': card.index }));
        card.tools_signature = null;
        if (had_focus) $('button.NB-organizer-ai-lock-toggle', card.$tools).focus();
        this.review.anchor_element = card.$tools.find('button.NB-organizer-ai-lock-toggle')[0];
        this.save_locks(paths);
    },

    // ======================
    // = Review: navigation =
    // ======================

    set_review_view: function (view) {
        if (view == this.review_view && this.review_filter != 'both') return;
        this.review_view = view;
        if (this.review_filter == 'both' && view != 'preview') this.review_filter = 'all';
        this.review.spy_pin = null;
        this.render_review();
        this.$review_list.scrollTop(0);
        this.organizer.resize();
    },

    set_review_filter: function (filter) {
        if (filter == this.review_filter) return;
        this.review_filter = filter;
        this.review.spy_pin = null;
        this.render_review();
        this.$review_list.scrollTop(0);
        this.organizer.resize();
    },

    // ==========================
    // = Review: folder chooser =
    // ==========================

    // The folders a move's site can be sent to, as the reader will have them once the proposal is
    // applied, from the review's chooser (folder_chooser_options in apps/reorganize/review.py): every
    // folder some move can be sent to, nested and named as they will be, and the folder this move's
    // site is in now, where choosing it keeps the site. Each is {key, folder, depth, name, path,
    // is_new, proposed, here}.
    folder_chooser_options: function (move) {
        var json = move.json;
        return _.compact(_.map(this.review.data.chooser || [], _.bind(function (option) {
            var here = option.folder_id == json.source_id;
            var folder = this.review_folder(option.folder_id);
            if ((!option.choosable && !here) || !folder) return null;
            return {
                key: option.key,
                folder: folder,
                depth: option.depth || 0,
                name: option.name || this.review_folder_name(folder),
                path: folder.place.length ? folder.place.join(' › ') : gettext('Top level'),
                is_new: option.is_new,
                proposed: option.folder_id == json.proposed_id,
                here: here
            };
        }, this)));
    },

    // A leaving row's folder: a list of the folders its site can go to (folder_chooser_options), the
    // one it goes to now checked, the proposal's marked Proposed, new ones marked as such, and the
    // folder it is in now marked with what choosing it does. It is a listbox a keyboard and a screen
    // reader work as a select (handle_chooser_keydown), drawn over the dialog below or above the row's
    // folder, or along the bottom of the screen on a phone (mobile.css). Pressing the folder again
    // closes it.
    open_folder_chooser: function (move_id, button) {
        var move = this.review && this.review.moves_by_id[move_id];
        if (!move || !move.json) return;
        var reopening = this.folder_chooser && this.folder_chooser.move_id == move_id;
        this.close_folder_chooser(false);
        if (reopening) return;
        var options = this.folder_chooser_options(move);
        var current_id = move.json.turned_down ? move.json.source_id : move.json.destination_id;
        var chooser = this.folder_chooser = { move_id: move_id, button: button, options: options, active: 0, typed: '', typed_at: 0 };
        var proposed = pgettext('a mark in the list of folders a site can be sent to: the folder the AI proposed for it', 'Proposed');
        chooser.$options = _.map(options, _.bind(function (option, index) {
            var selected = option.folder.id == current_id;
            if (selected) chooser.active = index;
            var marks = _.compact([option.proposed && proposed, option.is_new && gettext('New folder'), option.here && gettext('Keep it here')]);
            return $.make('div', {
                className: 'NB-organizer-ai-chooser-option' + (selected ? ' NB-selected' : ''),
                role: 'option',
                id: 'NB-organizer-ai-chooser-option-' + index,
                'aria-selected': selected ? 'true' : 'false',
                'aria-label': [option.path].concat(marks).join(', '),
                'data-index': index
            }, [
                $.make('span', { className: 'NB-organizer-ai-chooser-check', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-organizer-ai-chooser-folder', 'aria-hidden': 'true' }, [
                    this.make_folder_icon(option.folder, 'NB-organizer-ai-chooser-icon'),
                    $.make('span', { className: 'NB-organizer-ai-chooser-name', dir: 'auto' }).text(option.name)
                ]).css('padding-inline-start', (option.depth * 16) + 'px'),
                option.is_new && $.make('span', { className: 'NB-organizer-ai-op-tag NB-organizer-ai-op-tag-create', 'aria-hidden': 'true' }, gettext('New folder')),
                option.proposed && $.make('span', { className: 'NB-organizer-ai-chooser-mark NB-organizer-ai-chooser-proposed', 'aria-hidden': 'true' }, [
                    this.make_suggest_icon(), proposed
                ]),
                option.here && $.make('span', { className: 'NB-organizer-ai-chooser-mark', 'aria-hidden': 'true' }, gettext('Keep it here'))
            ]);
        }, this));
        chooser.$el = $.make('div', {
            className: 'NB-organizer-ai-chooser',
            role: 'listbox',
            tabindex: '-1',
            'aria-label': interpolate(gettext('Choose a folder for %(site)s'), { site: move.title }, true)
        }, chooser.$options);
        this.$screen.append(chooser.$el);
        $(button).attr('aria-expanded', 'true').addClass('NB-active');
        this.place_folder_chooser();
        this.set_chooser_active(chooser.active);
        chooser.$el.focus();

        chooser.$el.bind('keydown', _.bind(this.handle_chooser_keydown, this));
        chooser.$el.bind('mousemove', _.bind(function (e) {
            var $option = $(e.target).closest('.NB-organizer-ai-chooser-option');
            if ($option.length) this.set_chooser_active(parseInt($option.attr('data-index'), 10), true);
        }, this));
        chooser.$el.bind('click', _.bind(function (e) {
            var $option = $(e.target).closest('.NB-organizer-ai-chooser-option');
            if ($option.length) this.choose_folder_option(parseInt($option.attr('data-index'), 10));
        }, this));
        // Clicking anywhere else, scrolling the list under it or resizing closes it, as a select does.
        // A phone's sheet stays put whatever scrolls under it (and the chooser scrolls the row above
        // it, reveal_chooser_row), so only a change of width, as from turning the phone, closes it.
        $(document).bind('mousedown.nb_folder_chooser touchstart.nb_folder_chooser', _.bind(function (e) {
            if (!this.folder_chooser) return;
            if ($.contains(this.folder_chooser.$el[0], e.target) || $.contains(button, e.target) || e.target === button) return;
            this.close_folder_chooser(false);
        }, this));
        var sheet = $('body').hasClass('NB-mobile');
        var opened_width = window.innerWidth;
        $(window).bind('resize.nb_folder_chooser', _.bind(function () {
            if (!sheet || window.innerWidth != opened_width) this.close_folder_chooser(false);
        }, this));
        if (sheet) {
            this.reveal_chooser_row();
        } else if (this.$review_list) {
            this.$review_list.bind('scroll.nb_folder_chooser', _.bind(function () { this.close_folder_chooser(false); }, this));
        }
    },

    // On a phone the sheet covers the bottom of the screen, often the row being changed, so the box
    // that scrolls the review moves that row up just above it, as a phone does for its own selects.
    reveal_chooser_row: function () {
        var chooser = this.folder_chooser;
        var move = chooser && this.review.moves_by_id[chooser.move_id];
        var row = move && move.row_out && move.row_out.$el[0];
        if (!row) return;
        var scroller = row.parentElement;
        while (scroller && scroller !== document.body &&
            !(scroller.scrollHeight > scroller.clientHeight + 1 && /(auto|scroll)/.test(getComputedStyle(scroller).overflowY))) {
            scroller = scroller.parentElement;
        }
        if (!scroller || scroller === document.body) scroller = document.scrollingElement;
        var covered = row.getBoundingClientRect().bottom - (chooser.$el[0].getBoundingClientRect().top - 8);
        if (covered > 0) scroller.scrollTop += covered;
    },

    // Below the row's folder, end edges lined up so it opens over the review (the right edges, or the
    // left ones in a right-to-left language), or above it when there is more room there, as tall as
    // the room allows. A phone puts it along the bottom of the screen instead (mobile.css).
    place_folder_chooser: function () {
        var chooser = this.folder_chooser;
        if ($('body').hasClass('NB-mobile')) return;
        var $el = chooser.$el;
        var box = chooser.button.getBoundingClientRect();
        var width = Math.min(Math.max($el.outerWidth(), 240), 360, window.innerWidth - 16);
        var rtl = window.getComputedStyle(chooser.button).direction == 'rtl';
        var left = Math.max(8, Math.min(rtl ? box.left : box.right - width, window.innerWidth - width - 8));
        var below = window.innerHeight - box.bottom - 12;
        var above = box.top - 12;
        var natural = $el[0].scrollHeight + 2;
        var downwards = below >= Math.min(natural, 240) || below >= above;
        var height = Math.min(natural, downwards ? below : above, 420);
        $el.css({
            left: left + 'px',
            width: width + 'px',
            'max-height': height + 'px',
            top: (downwards ? box.bottom + 4 : box.top - 4 - height) + 'px'
        });
    },

    // The option the keyboard is on: marked, read out through aria-activedescendant and kept in view.
    set_chooser_active: function (index, from_pointer) {
        var chooser = this.folder_chooser;
        if (!chooser || !chooser.$options.length) return;
        index = Math.max(0, Math.min(index, chooser.$options.length - 1));
        chooser.active = index;
        _.each(chooser.$options, function ($option, i) { $option.toggleClass('NB-active', i == index); });
        chooser.$el.attr('aria-activedescendant', chooser.$options[index].attr('id'));
        if (!from_pointer) {
            var option = chooser.$options[index][0];
            var list = chooser.$el[0];
            if (option.offsetTop < list.scrollTop) list.scrollTop = option.offsetTop;
            else if (option.offsetTop + option.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = option.offsetTop + option.offsetHeight - list.clientHeight;
        }
    },

    // A select's keys: up and down, Home and End, typing the start of a name, Enter or Space to choose,
    // Escape or Tab to close. They stop here, so neither the reader's shortcuts nor the dialog's
    // Escape see them.
    handle_chooser_keydown: function (e) {
        var chooser = this.folder_chooser;
        if (!chooser) return;
        e.stopPropagation();
        var keys = { 38: -1, 40: 1 };
        if (_.has(keys, e.which)) {
            e.preventDefault();
            this.set_chooser_active(chooser.active + keys[e.which]);
        } else if (e.which == 36 || e.which == 35) {
            e.preventDefault();
            this.set_chooser_active(e.which == 36 ? 0 : chooser.options.length - 1);
        } else if (e.which == 13 || e.which == 32) {
            e.preventDefault();
            this.choose_folder_option(chooser.active);
        } else if (e.which == 27 || e.which == 9) {
            e.preventDefault();
            this.close_folder_chooser(true);
        } else if (e.key && e.key.length == 1 && !e.metaKey && !e.ctrlKey && !e.altKey) {
            var now = Date.now();
            chooser.typed = (now - chooser.typed_at < 800 ? chooser.typed : '') + e.key.toLowerCase();
            chooser.typed_at = now;
            var count = chooser.options.length;
            for (var step = chooser.typed.length == 1 ? 1 : 0; step <= count; step++) {
                var index = (chooser.active + step) % count;
                if (chooser.options[index].name.toLowerCase().indexOf(chooser.typed) === 0) {
                    this.set_chooser_active(index);
                    break;
                }
            }
        }
    },

    // Closes the chooser, with the keyboard back on the row's folder when `refocus`.
    close_folder_chooser: function (refocus) {
        var chooser = this.folder_chooser;
        $(document).unbind('.nb_folder_chooser');
        $(window).unbind('.nb_folder_chooser');
        if (this.$review_list) this.$review_list.unbind('.nb_folder_chooser');
        if (!chooser) return;
        this.folder_chooser = null;
        chooser.$el.remove();
        $(chooser.button).attr('aria-expanded', 'false').removeClass('NB-active');
        if (refocus && $.contains(document, chooser.button)) chooser.button.focus();
    },

    choose_folder_option: function (index) {
        var chooser = this.folder_chooser;
        if (!chooser || !chooser.options[index]) return;
        var move = this.review.moves_by_id[chooser.move_id];
        var option = chooser.options[index];
        var button = chooser.button;
        this.close_folder_chooser(false);
        this.choose_folder(move, option, button);
        if ($.contains(document, button)) button.focus();
    },

    // The reader's choice of folder for a move (the intent "choose_folder"). The leaving row shows the
    // folder at once, or, for the folder the site is in now, which keeps it there, its ✗ pressed; the
    // answer brings the rest, such as a move that comes back as a copy.
    choose_folder: function (move, option, anchor) {
        var row = move.row_out;
        this.review.flipped = true;
        row.$no.attr('aria-pressed', option.here ? 'true' : 'false');
        row.$el.toggleClass('NB-organizer-ai-row-declined', option.here);
        if (!option.here) {
            row.$jump_name.text(this.review_folder_name(option.folder));
            row.$jump_icon.empty().append(this.make_folder_icon(option.folder, 'NB-organizer-ai-jump-icon'));
            row.jump_icon_id = option.folder.id;
            row.$jump.toggleClass('NB-organizer-ai-chooser-chosen', !option.proposed);
        }
        this.queue_intent({ 'do': 'choose_folder', id: move.id, key: option.key }, anchor);
    },

    // Shows the same move in the other folder and flashes it.
    jump_to_move: function (move_id, side) {
        var move = this.review.moves_by_id[move_id];
        if (!move) return;
        if (this.effective_review_view() != 'folders' || this.review_filter != 'all') {
            this.review_view = 'folders';
            this.review_filter = 'all';
            this.render_review();
        }
        var row = side == 'in' ? move.row_in : move.row_out;
        if (!row || !row.visible) return;
        this.scroll_review_to(row.$el, 90);
        this.flash_review_row(row.$el);
        // A row under its folder's merge shows no link back, so the focus lands on its first button.
        var $focus = _.find([row.$jump, row.$no], function ($el) { return $el.is(':visible'); });
        if ($focus) $focus.focus();
    },

    // In the Final preview the folder opens there, with any folder around it, instead.
    go_to_folder: function (folder_id) {
        if (this.effective_review_view() == 'preview') {
            var $row = this.$review_preview.find('.NB-organizer-ai-preview-folder-row').filter(function () {
                return $(this).attr('data-id') == folder_id;
            });
            if (!$row.length) return;
            $row.parents('.NB-organizer-ai-preview-collapsed').each(_.bind(function (index, branch) {
                var $branch_row = $(branch).children('.NB-organizer-ai-preview-folder-row');
                this.toggle_preview_folder($branch_row.attr('data-id'), $branch_row[0]);
            }, this));
            this.scroll_review_to($row, 0);
            this.pin_outline_folder(folder_id);
            return;
        }
        if (this.effective_review_view() != 'folders' || this.review_filter != 'all') {
            this.review_view = 'folders';
            this.review_filter = 'all';
            this.render_review();
        }
        var card = this.review.cards_by_folder[folder_id];
        this.scroll_review_to(card && card.visible ? card.$el : this.$review_unchanged, 0);
        this.pin_outline_folder(folder_id);
    },

    scroll_review_to: function ($el, margin) {
        var list = this.$review_list[0];
        var top = $el[0].getBoundingClientRect().top - list.getBoundingClientRect().top;
        list.scrollTop += top - margin;
    },

    flash_review_row: function ($row) {
        $row.removeClass('NB-organizer-ai-flash');
        $row[0].offsetWidth;
        $row.addClass('NB-organizer-ai-flash');
        clearTimeout(this.flash_timer);
        this.flash_timer = setTimeout(function () { $row.removeClass('NB-organizer-ai-flash'); }, 700);
    },

    // ============================
    // = Review: Folders after spy =
    // ============================

    // As the review list scrolls, Folders after marks the folder the list shows at its top
    // (spy_review). The list's own scroll runs it, at most once a frame, so it costs nothing while
    // the list is still or hidden.
    watch_review_spy: function () {
        var review = this.review;
        var outline = this.$review_outline[0];
        this.$review_list[0].addEventListener('scroll', _.bind(this.schedule_review_spy, this), { passive: true });
        // Folders after only scrolls itself while the reader is neither pointing at it nor has just
        // scrolled it (reveal_outline_row). Its own scrolls are told apart by where they left it.
        outline.addEventListener('mouseenter', function () { review.outline_hovered = true; });
        outline.addEventListener('mouseleave', function () { review.outline_hovered = false; });
        outline.addEventListener('scroll', function () {
            if (review.outline_scrolled_to != null && Math.abs(outline.scrollTop - review.outline_scrolled_to) < 1) {
                review.outline_scrolled_to = null;
                return;
            }
            review.outline_scrolled_at = Date.now();
        }, { passive: true });
    },

    schedule_review_spy: function () {
        if (this.review_spy_frame) return;
        this.review_spy_frame = window.requestAnimationFrame(_.bind(function () {
            this.review_spy_frame = null;
            this.spy_review();
        }, this));
    },

    // Marks the folder the list shows at its top. A folder picked in Folders after (go_to_folder)
    // stays marked until the list scrolls again, even where the list couldn't bring it to the top.
    spy_review: function () {
        var review = this.review;
        if (this.closed || this.screen != 'review' || !review || !this.$review_list) return;
        var list = this.$review_list[0];
        if (!list.offsetParent) return;
        // On a phone Folders after sits further down the sheet, not beside the list, and the list
        // doesn't scroll on its own, so there is nothing to follow.
        if ($('body').hasClass('NB-mobile')) {
            this.mark_outline_folder(null);
            return;
        }
        var folder_id;
        if (review.spy_pin && Math.abs(list.scrollTop - review.spy_pin.scroll_top) < 1) {
            folder_id = review.spy_pin.id;
        } else {
            review.spy_pin = null;
            folder_id = this.review_folder_at_top(list);
        }
        if (folder_id !== undefined) this.mark_outline_folder(folder_id);
        // Every pass, so Folders after catches up once the reader stops pointing at it.
        var row = review.spy_id && review.outline_rows && review.outline_rows[review.spy_id];
        if (row) this.reveal_outline_row(row);
    },

    // The folder the list shows at its top: in By folder the card there, a folder inside another
    // having a card of its own; in All moves the folder the top site ends up in, since the moves are
    // in site order and Folders after shows the folders as they will be, and for a suggested site
    // the folder it is suggested for; in the Final preview the
    // innermost folder whose rows are there. null where the top shows no folder (No changes, Dead
    // sites, the preview's closing lines), and undefined where it can't tell, as in the gap between
    // two cards, so the mark stays where it is. One hit test, however long the list.
    review_folder_at_top: function (list) {
        var box = list.getBoundingClientRect();
        // A little below the edge, so a card that has all but scrolled away gives way to the next.
        var hit = document.elementFromPoint(box.left + box.width / 2, box.top + list.clientTop + 12);
        if (!hit || hit === list || !$.contains(list, hit)) return undefined;
        var $hit = $(hit);
        var review = this.review;
        var view = this.effective_review_view();
        if (view == 'preview') {
            var $branch = $hit.closest('.NB-organizer-ai-preview-folder');
            if ($branch.length) return $branch.children('.NB-organizer-ai-preview-folder-row').attr('data-id');
        } else if (view == 'list') {
            var move = review.moves_by_id[$hit.closest('.NB-organizer-ai-route-row').attr('data-id')];
            // A removal of an extra copy only changes the folder it leaves.
            if (move && move.json) return move.json.happens && !move.json.removes_copy ? move.json.destination_id : move.json.source_id;
            var add = review.adds_by_id[$hit.closest('.NB-organizer-ai-add-row').attr('data-add')];
            if (add && add.json) return add.json.destination_id;
        } else {
            var card = review.cards[$hit.closest('.NB-organizer-ai-card').attr('data-card')];
            if (card) return card.id;
        }
        var no_folder = '.NB-organizer-ai-unchanged, .NB-organizer-ai-dead-card, .NB-organizer-ai-review-empty, ' +
            '.NB-organizer-ai-preview-foot, .NB-organizer-ai-moves-legend';
        return $hit.closest(no_folder).length ? null : undefined;
    },

    // Marks `folder_id` in Folders after (reader.css .NB-organizer-ai-outline-folder[aria-current]),
    // or nothing for null. A folder Folders after doesn't list, such as a new one that won't be made,
    // marks nothing.
    mark_outline_folder: function (folder_id) {
        var review = this.review;
        if (folder_id == review.spy_id) return;
        var rows = review.outline_rows || {};
        var previous = review.spy_id && rows[review.spy_id];
        if (previous) previous.removeAttribute('aria-current');
        review.spy_id = folder_id;
        var row = folder_id && rows[folder_id];
        if (row) row.setAttribute('aria-current', 'location');
    },

    // Scrolls Folders after, and nothing around it, just far enough to show `row` with a row of room
    // beside it, unless the reader is pointing at Folders after or scrolled it in the last second.
    reveal_outline_row: function (row) {
        var review = this.review;
        var outline = this.$review_outline[0];
        if (outline.scrollHeight <= outline.clientHeight) return;
        if (review.outline_hovered || Date.now() - (review.outline_scrolled_at || 0) < 1000) return;
        var top = row.getBoundingClientRect().top - outline.getBoundingClientRect().top - outline.clientTop + outline.scrollTop;
        var height = row.offsetHeight;
        var room = Math.max(0, Math.min(height, (outline.clientHeight - height) / 2));
        var scroll_top = outline.scrollTop;
        if (top - room < scroll_top) {
            scroll_top = top - room;
        } else if (top + height + room > scroll_top + outline.clientHeight) {
            scroll_top = top + height + room - outline.clientHeight;
        }
        scroll_top = Math.max(0, Math.round(scroll_top));
        if (Math.abs(scroll_top - outline.scrollTop) < 1) return;
        outline.scrollTop = scroll_top;
        review.outline_scrolled_to = outline.scrollTop;
    },

    // A folder picked in Folders after is the one marked there, wherever the list could scroll to.
    pin_outline_folder: function (folder_id) {
        this.review.spy_pin = { id: folder_id, scroll_top: this.$review_list[0].scrollTop };
        this.mark_outline_folder(folder_id);
    },

    // The clicked element and its card, with where each sits on screen before the change.
    review_anchor: function (element) {
        if (!this.$review_list || !$.contains(this.$review_list[0], element)) return null;
        var $card = $(element).closest('.NB-organizer-ai-card');
        return {
            element: element,
            top: element.getBoundingClientRect().top,
            card: $card[0],
            card_top: $card.length ? $card[0].getBoundingClientRect().top : null
        };
    },

    restore_review_anchor: function (anchor) {
        var list = this.$review_list[0];
        var visible = function (element) { return element && element.offsetParent !== null; };
        if (visible(anchor.element)) {
            list.scrollTop += anchor.element.getBoundingClientRect().top - anchor.top;
        } else if (visible(anchor.card)) {
            list.scrollTop += anchor.card.getBoundingClientRect().top - anchor.card_top;
        }
    },

    // =================
    // = Review: other =
    // =================

    revise: function () {
        if (this.revising) return;
        var request = $.trim(this.revise_text);
        if (!request) {
            this.set_revise_error('empty_request');
            this.fill_revise_box();
            return;
        }
        this.revising = true;
        this.set_revise_error(null);
        this.fill_revise_box();
        this.fill_scope_switch();
        var scope_count = this.scope_count;
        this.after_saves(_.bind(function () {
            // As for a start (propose): an answer about the scope the reader has left shows nothing, but lets the
            // switch go.
            this.model.reorganize_revise(this.proposal.id, request, _.bind(function (data) {
                this.revising = false;
                if (scope_count != this.scope_count) {
                    this.fill_scope_switch();
                    return;
                }
                this.update(data);
            }, this), _.bind(function (data) {
                this.revising = false;
                this.fill_scope_switch();
                if (scope_count != this.scope_count) return;
                if (this.closed) return;
                if (data && data.limits) this.limits = data.limits;
                var reason = data && data.reason;
                if (this.scope == 'team' && this.is_team_refusal(data)) {
                    this.leave_team_run(reason);
                    return;
                }
                if (reason == 'already_running') {
                    if (this.scope == 'team' && data.running_by && !this.is_me(data.running_by)) {
                        this.show_notice(this.running_by_sentence(data.running_by));
                    }
                    this.load_status();
                    return;
                }
                // The team's proposal ran out of its days or stopped being ready: its status shows
                // what it is now, with the reason above it.
                if (this.scope == 'team' && _.contains(['proposal_expired', 'replaced', 'already_applied', 'not_ready', 'not_found'], reason)) {
                    this.show_server_state(this.proposal.id, reason);
                    return;
                }
                this.set_revise_error(reason || 'request_failed', data);
                this.fill_revise_box();
            }, this));
        }, this), _.bind(function () {
            this.revising = false;
            this.fill_scope_switch();
            this.fill_revise_box();
        }, this));
    },

    // The revise box's error, by its code, with what the refusal said about it (`next_date` and
    // `limit` from apps/reorganize/views.py) when it came in one, so revise_error_text can say when
    // the next revision is possible. Clearing the code clears those too. `failed` marks the reason a
    // revision that ran gave for failing, which goes once the reader edits the box or changes a
    // decision (dismiss_revise_failure); a refusal says when to try again, so it stays until the
    // next revision is sent.
    set_revise_error: function (code, refusal, failed) {
        this.revise_error = code;
        this.revise_refusal = code && refusal ? _.pick(refusal, 'next_date', 'limit') : null;
        this.revise_failed = !!(code && failed);
    },

    dismiss_revise_failure: function () {
        if (!this.revise_failed) return;
        this.set_revise_error(null);
        this.fill_revise_box();
    },

    // A reopened dialog says why the last revision of the proposal on screen failed, with its request
    // back in the box to try again, while that failure is recent (RECENT_FAILURE_MINUTES). The
    // summary names it as "failed_revision" (apps/reorganize/views.py). A dialog reopened while that
    // revision was still running has the reason already (set_proposal), and only lacks the request.
    restore_failed_revision: function (proposal) {
        var failed = proposal.failed_revision;
        var finished = failed && Date.parse(failed.finished_date);
        if (!finished || Date.now() - finished > NEWSBLUR.ReaderOrganizerAI.RECENT_FAILURE_MINUTES * 60 * 1000) return;
        if (!this.revise_error) this.set_revise_error(failed.error || 'run_failed', null, true);
        if (!this.revise_text) this.revise_text = failed.request || '';
    },

    // The revise box's error in words. The ceiling on revisions counts the last 24 hours, so its
    // sentence names how many there have been and when the next one can be made, as propose_refusal
    // does for proposals, without the date when the refusal had none.
    revise_error_text: function () {
        var refusal = this.revise_refusal || {};
        if (this.revise_error == 'daily_revisions' && _.isNumber(refusal.limit)) {
            var count = Inflector.commas(refusal.limit);
            var next_date = refusal.next_date && this.format_date(refusal.next_date, true);
            return next_date
                ? interpolate(ngettext(
                    "You've made %(count)s revision in the last day. The next one is available on %(date)s.",
                    "You've made %(count)s revisions in the last day. The next one is available on %(date)s.",
                    refusal.limit), { count: count, date: next_date }, true)
                : interpolate(ngettext(
                    "You've made %(count)s revision in the last day.",
                    "You've made %(count)s revisions in the last day.",
                    refusal.limit), { count: count }, true);
        }
        return this.error_message(this.revise_error);
    },

    open_upgrade: function () {
        this.organizer.close(function () {
            NEWSBLUR.reader.open_premium_upgrade_modal();
        });
    },

    // ==================
    // = Confirm screen =
    // ==================

    // Step 3 before anything changes: what applying the reviewed proposal does, from the review's
    // tally, which counts each kind of change.
    make_confirm_screen: function () {
        var review = this.proposal.review || {};
        var tally = review.tally || {};
        var can_apply = !this.limits || this.limits.can_apply;
        var undo_days = NEWSBLUR.ReaderOrganizerAI.UNDO_DAYS;
        var is_team = this.is_team_proposal();
        var lines = [
            ['move', tally.moved, ngettext('%(count)s site moves to another folder', '%(count)s sites move to another folder', tally.moved)],
            ['copy', tally.copied, ngettext('%(count)s site is added to a second folder', '%(count)s sites are added to a second folder', tally.copied)],
            ['folder', tally.created, ngettext('%(count)s folder is added', '%(count)s folders are added', tally.created)],
            ['folder', tally.renamed, ngettext('%(count)s folder is renamed', '%(count)s folders are renamed', tally.renamed)],
            ['folder', tally.nested, ngettext('%(count)s folder moves inside another', '%(count)s folders move inside others', tally.nested)],
            ['folder', tally.merged, ngettext('%(count)s folder is merged into another', '%(count)s folders are merged into others', tally.merged)],
            ['folder', tally.removed, ngettext('%(count)s empty folder is removed', '%(count)s empty folders are removed', tally.removed)],
            ['mute', tally.muted, ngettext('%(count)s dead site is muted', '%(count)s dead sites are muted', tally.muted)],
            // The team follows sites for everyone on it, not the reader alone.
            ['unsubscribe', tally.unsubscribed, is_team
                ? ngettext('The team stops following %(count)s dead site', 'The team stops following %(count)s dead sites', tally.unsubscribed)
                : ngettext('You unsubscribe from %(count)s dead site', 'You unsubscribe from %(count)s dead sites', tally.unsubscribed)],
            ['add', tally.added, is_team
                ? ngettext('The team starts following %(count)s new site', 'The team starts following %(count)s new sites', tally.added)
                : ngettext('You subscribe to %(count)s new site', 'You subscribe to %(count)s new sites', tally.added)],
            ['folder', tally.icons, ngettext('%(count)s folder gets a new icon', '%(count)s folders get a new icon', tally.icons)]
        ];
        var room_text = this.suggest_room_sentence(this.team_room(review.suggest || {}), tally.added);
        // On the team's run the changes are everyone's, and their undo is the team's: no copy of the
        // reader's own folders is saved, and a team undo follows unsubscribed sites again.
        var team_lines = is_team ? this.confirm_team_lines() : [];

        this.$confirm_back = $.make('button', {
            type: 'button',
            className: 'NB-modal-submit-button NB-modal-submit-grey',
            'data-ai-action': 'back-to-review'
        }, gettext('Back to review'));
        this.$confirm_apply = can_apply ? $.make('button', {
            type: 'button',
            className: 'NB-modal-submit-button NB-modal-submit-green',
            'data-ai-action': 'apply'
        }) : null;

        var $screen = $.make('div', { className: 'NB-organizer-ai-center NB-organizer-ai-confirm' }, [
            $.make('h3', { className: 'NB-organizer-ai-center-title' }).text(interpolate(
                ngettext('Apply %(count)s change?', 'Apply %(count)s changes?', tally.approved),
                { count: Inflector.commas(tally.approved) }, true)),
            tally.open && $.make('p', { className: 'NB-organizer-ai-center-text NB-organizer-ai-center-text-first' }).text(interpolate(ngettext(
                '%(count)s site still has no decision and stays as it is.',
                '%(count)s sites still have no decision and stay as they are.',
                tally.open), { count: Inflector.commas(tally.open) }, true)),
            is_team ? _.map(team_lines, function (line, index) {
                return $.make('p', { className: 'NB-organizer-ai-center-text' + (index ? ' NB-organizer-ai-warning' : '') }).text(line);
            }) : $.make('p', { className: 'NB-organizer-ai-center-text' }).text(interpolate(ngettext(
                'Your current folders are saved first, so this can be undone for %(count)s day.',
                'Your current folders are saved first, so this can be undone for %(count)s days.',
                undo_days), { count: Inflector.commas(undo_days) }, true)),
            this.make_summary(lines, gettext('Nothing changes.')),
            room_text && $.make('p', { className: 'NB-organizer-ai-center-text' }).text(room_text),
            !is_team && tally.unsubscribed && $.make('p', { className: 'NB-organizer-ai-warning' }).text(interpolate(ngettext(
                "Unsubscribing from %(count)s dead site can't be undone. Undo puts your folders back, but doesn't subscribe you again.",
                "Unsubscribing from %(count)s dead sites can't be undone. Undo puts your folders back, but doesn't subscribe you again.",
                tally.unsubscribed), { count: Inflector.commas(tally.unsubscribed) }, true)),
            $.make('div', { className: 'NB-organizer-ai-buttons' }, [this.$confirm_back, this.$confirm_apply]),
            !can_apply && NEWSBLUR.utils.make_archive_callout(gettext('Applying changes needs Premium Archive. Your decisions are saved and will be here after you upgrade.'), {
                on_upgrade: _.bind(this.open_upgrade, this)
            })
        ]);
        this.fill_confirm_buttons();
        return $screen;
    },

    // What the confirm screen says before the team's proposal is applied: that it is everyone's on the
    // team, with the team's undo, and, when the team status names a reorganization this apply would
    // end the undo of (superseded_undo), which one.
    confirm_team_lines: function () {
        var team = this.team_name() || '';
        var days = NEWSBLUR.ReaderOrganizerAI.TEAM_UNDO_DAYS;
        var lines = [interpolate(ngettext(
            "These changes apply for everyone on %(team)s. You or any manager can undo them from the team's Activity for %(count)s day.",
            "These changes apply for everyone on %(team)s. You or any manager can undo them from the team's Activity for %(count)s days.",
            days), { team: team, count: Inflector.commas(days) }, true)];
        var superseded = this.team_status && this.team_status.superseded_undo;
        if (superseded) {
            var date = superseded.date ? this.format_date(superseded.date) : '';
            var applied_by = superseded.applied_by;
            if (this.is_me(applied_by)) {
                lines.push(interpolate(gettext('Once this is applied, your reorganization from %(date)s can no longer be undone.'), { date: date }, true));
            } else if (_.isObject(applied_by) && applied_by.username) {
                lines.push(interpolate(gettext("Once this is applied, %(name)s's reorganization from %(date)s can no longer be undone."),
                    { name: applied_by.username, date: date }, true));
            } else {
                lines.push(interpolate(gettext('Once this is applied, the reorganization from %(date)s can no longer be undone.'), { date: date }, true));
            }
        }
        return lines;
    },

    fill_confirm_buttons: function () {
        if (this.$confirm_apply) {
            this.$confirm_apply.prop('disabled', this.applying).toggleClass('NB-disabled', this.applying)
                .text(this.applying ? gettext('Applying...') : gettext('Apply changes'));
        }
        if (this.$confirm_back) {
            this.$confirm_back.prop('disabled', this.applying).toggleClass('NB-disabled', this.applying);
        }
        this.update_steps();
    },

    // What an apply does or did, one sentence for each kind of change, leaving out the kinds with
    // nothing in them. Each line is [kind, count, its message from ngettext], and, for a message with
    // other placeholders than its count, the text for each of them.
    make_summary: function (lines, nothing_text) {
        var shown = _.filter(lines, function (line) { return line[1] > 0; });
        if (!shown.length) return $.make('p', { className: 'NB-organizer-ai-center-text' }, nothing_text);
        return $.make('ul', { className: 'NB-organizer-ai-summary' }, _.map(shown, function (line) {
            var $count = $.make('b', { className: 'NB-organizer-ai-summary-count' }).text(Inflector.commas(line[1]));
            return $.make('li', { className: 'NB-organizer-ai-summary-line NB-organizer-ai-summary-' + line[0] }, [
                $.make('span', { className: 'NB-organizer-ai-summary-mark' }),
                $.make('span', { className: 'NB-organizer-ai-summary-text' },
                    NEWSBLUR.utils.interpolate_nodes(line[2], _.extend({}, line[3], { count: $count })))
            ]);
        }));
    },

    // ============
    // = Applying =
    // ============

    apply_proposal: function () {
        var proposal = this.proposal;
        if (this.applying || !proposal || proposal.status != 'ready') return;
        this.applying = true;
        this.clear_notice();
        this.fill_confirm_buttons();
        this.fill_scope_switch();
        this.set_loading(true);
        this.start_folder_change();
        // The team's proposal is applied only with the choices of the version the screen shows.
        var version = this.is_team_proposal() ? this.decisions_version : null;
        var scope_count = this.scope_count;
        this.model.reorganize_apply(proposal.id, _.bind(function (data) {
            // The applied screen shows only the server's answer, so it goes up as soon as the apply
            // answers, and the folders load behind it. An answer about the team's folders the reader
            // has left meanwhile (leave_team_run) draws nothing, while the folders still load again.
            this.applying = false;
            this.set_loading(false);
            this.finish_folder_change(true);
            if (scope_count != this.scope_count) {
                this.fill_scope_switch();
                return;
            }
            this.update(data);
        }, this), _.bind(function (data) {
            this.apply_failed(proposal.id, data, scope_count);
        }, this), version);
    },

    // A refusal changed nothing, except already_applied, where another client may have applied it.
    // A request that failed may have applied some or all of it. Either way the reader hears at once,
    // without waiting on the folders to load, unless they have left the scope the apply was sent from
    // (`scope_count`): then the folders load again and nothing else is said or asked.
    apply_failed: function (proposal_id, data, scope_count) {
        var reason = this.refusal_reason(data);
        this.applying = false;
        this.set_loading(false);
        this.finish_folder_change(!reason || reason == 'already_applied');
        this.fill_scope_switch();
        if (this.closed || scope_count != this.scope_count) return;
        if (data && data.limits) this.limits = data.limits;
        if (reason == 'archive_required') {
            this.render();
            return;
        }
        if (this.scope == 'team') {
            if (this.is_team_refusal(data)) {
                this.leave_team_run(reason);
                return;
            }
            // A teammate changed the choices since the screen drew them: the review is drawn again
            // from the proposal as it is now, with its choices and their version.
            if (reason == 'decisions_changed' && _.isObject(data.proposal)) {
                this.redraw_changed_choices(data.proposal);
                return;
            }
            // A hand over is moving the team's sites: nothing changed, and it can be tried again.
            if (reason == 'team_moving') {
                this.show_notice(this.error_message(reason), 'error');
                this.fill_confirm_buttons();
                return;
            }
        }
        this.show_server_state(proposal_id, reason == 'not_ready' ? 'apply_not_ready' : (reason || 'apply_failed'));
    },

    // The apply was refused because the choices changed since the screen drew them: the review comes
    // back drawn from `proposal`, the summary the refusal carries, and says who changed them.
    redraw_changed_choices: function (proposal) {
        this.set_proposal(proposal);
        // The review and the version of its choices come from this one answer, whatever the screen
        // held: the review screen is drawn again from the proposal's review (make_review_screen).
        this.decisions_version = null;
        this.adopt_decisions(proposal.decisions_version);
        this.pending_actions = [];
        this.confirming = false;
        this.revisiting_setup = false;
        var decided_by = proposal.decided_by;
        this.show_notice(_.isObject(decided_by) && decided_by.username && !this.is_me(decided_by)
            ? interpolate(gettext('%(name)s changed some choices since you looked. Check them and apply again.'), { name: decided_by.username }, true)
            : gettext('Some choices changed since you looked. Check them and apply again.'), 'error');
        this.render();
    },

    // The reason in a refusal from apps/reorganize/views.py, or null for a request that failed.
    refusal_reason: function (data) {
        return data && data.code == -1 && data.reason ? data.reason : null;
    },

    // After a refusal or a failed request, shows the proposal as the server has it now, with `code`
    // explained above it. A failed request that went through after all needs no explaining: the
    // applied screen, or the restored line, says what happened.
    // `message`, when given, says it instead: a team undo's refusal carries a sentence of its own.
    show_server_state: function (proposal_id, code, message) {
        var scope_count = this.scope_count;
        this.set_loading(true);
        this.model.reorganize_status(_.bind(function (data) {
            if (scope_count != this.scope_count) return;
            this.set_loading(false);
            if (this.closed) return;
            var proposal = data.proposal;
            var same = proposal && proposal.id == proposal_id;
            if (same && code == 'apply_failed' && proposal.status != 'ready') code = null;
            if (same && code == 'undo_failed' && proposal.status == 'undone') {
                if (this.scope != 'team') {
                    this.show_notice(gettext('Your folders are back to how they were before the reorganization.'), 'done');
                }
                code = null;
            }
            if (code) this.show_notice(message || this.error_message(code), 'error');
            this.update(data);
        }, this), _.bind(function (data) {
            if (scope_count != this.scope_count) return;
            this.set_loading(false);
            if (this.closed) return;
            if (this.scope == 'team' && this.is_team_refusal(data)) {
                this.leave_team_run(data.reason);
                return;
            }
            this.show_notice(message || this.error_message(code), 'error');
            this.render();
        }, this), null, this.scope);
    },

    // ===============
    // = Catching up =
    // ===============

    // After an apply or an undo, the rest of the app catches up the way a reload:feeds message from
    // apps/reorganize/apply.py makes every open client catch up (handle_realtime_update in reader.js):
    // the folders and subscriptions load again, which redraws the feed list and refreshes unread
    // counts. That message reaches this client too, while the request is answering or the folders
    // are loading, so NEWSBLUR.reader.flags.reloading_feeds, which makes reader.js skip it, is held
    // from the request until they have loaded, and they load once.
    start_folder_change: function () {
        this.folder_changes_answering = (this.folder_changes_answering || 0) + 1;
        NEWSBLUR.reader.flags['reloading_feeds'] = true;
    },

    // Called once the apply or undo request answers. When it `changed` the folders, they load again,
    // each load after the one before, so a load asked for before an undo never lands after the
    // undo's own, and Set up, which lists the folders, is drawn again if it is showing. `callback`
    // runs once they have loaded, or at once when nothing changed and no load is waiting. The flag
    // is let go once the last load is in and no other apply or undo is still answering.
    finish_folder_change: function (changed, callback) {
        this.folder_changes_answering -= 1;
        var previous = this.folders_loaded || $.when();
        var loaded = this.folders_loaded = $.Deferred();
        var finish = _.bind(function () {
            loaded.resolve();
            if (this.folders_loaded === loaded && !this.folder_changes_answering) {
                NEWSBLUR.reader.flags['reloading_feeds'] = false;
            }
            if (changed && !this.closed) {
                this.organizer.refresh_feeds();
                if (this.screen == 'setup' && this.current_screen() == 'setup') this.render();
            }
            if (callback) callback();
        }, this);
        previous.always(_.bind(function () {
            if (changed) {
                this.model.load_feeds(finish, finish);
            } else {
                finish();
            }
        }, this));
    },

    // ==================
    // = Applied screen =
    // ==================

    // What the apply did, as the summary's `applied` says (applied in apps/reorganize/review.py, from
    // the result of apply_proposal in apps/reorganize/apply.py), and the way back. A proposal left
    // "applying" stopped partway and has no result.
    make_applied_screen: function () {
        var proposal = this.proposal;
        var finished = proposal.status == 'applied';
        var applied = proposal.applied || {};
        var date = proposal.applied_date && this.format_date(proposal.applied_date, true);
        var $text;
        if (this.is_team_proposal()) return this.make_team_applied_screen();
        if (finished) {
            $text = date && $.make('p', { className: 'NB-organizer-ai-center-text' }).text(
                interpolate(gettext('Applied on %(date)s.'), { date: date }, true));
        } else {
            $text = $.make('p', {
                className: 'NB-organizer-ai-center-text' + (proposal.can_undo ? ' NB-organizer-ai-center-text-first' : '')
            }).text(date
                ? interpolate(gettext('Applying it on %(date)s stopped partway, so some of your folders may have changed.'), { date: date }, true)
                : gettext('Applying it stopped partway, so some of your folders may have changed.'));
        }
        this.$skipped_list = null;
        this.$applied_actions = $.make('div', { className: 'NB-organizer-ai-applied-actions' });
        var $screen = $.make('div', { className: 'NB-organizer-ai-center NB-organizer-ai-applied' }, [
            $.make('h3', { className: 'NB-organizer-ai-center-title' }, finished
                ? gettext('Folders updated')
                : gettext("This reorganization didn't finish")),
            $text,
            !finished && proposal.can_undo && $.make('p', { className: 'NB-organizer-ai-center-text' },
                gettext('Undo puts your folders back as they were before it started.')),
            finished && this.make_summary(this.result_lines(applied.lines || {}).concat(this.skipped_add_lines(applied.skipped_adds || {})),
                gettext('Nothing changed.')),
            finished && this.make_skipped(applied.skipped),
            this.$applied_actions
        ]);
        this.fill_applied_actions();
        return $screen;
    },

    // The team's applied proposal: what it did, who applied it and when, and Undo while the server
    // says it can be undone (can_undo), until undo_until. One still "applying" is either under way or
    // stopped, which the next read of the team's status settles, so it says only that.
    make_team_applied_screen: function () {
        var proposal = this.proposal;
        var finished = proposal.status == 'applied';
        var date = proposal.applied_date && this.format_date(proposal.applied_date, true);
        var applied_by = proposal.applied_by;
        var applied_text = null;
        if (finished && date) {
            if (this.is_me(applied_by)) {
                applied_text = interpolate(gettext('You applied it on %(date)s.'), { date: date }, true);
            } else if (_.isObject(applied_by) && applied_by.username) {
                applied_text = interpolate(gettext('Applied by %(name)s on %(date)s.'), { name: applied_by.username, date: date }, true);
            } else {
                applied_text = interpolate(gettext('Applied on %(date)s.'), { date: date }, true);
            }
        }
        this.$skipped_list = null;
        this.$applied_actions = $.make('div', { className: 'NB-organizer-ai-applied-actions' });
        // What the apply did, as the server works it out for every client (applied in
        // apps/reorganize/review.py).
        var applied = proposal.applied || {};
        var $screen = $.make('div', { className: 'NB-organizer-ai-center NB-organizer-ai-applied' }, [
            $.make('h3', { className: 'NB-organizer-ai-center-title' }, finished
                ? gettext('Team folders updated')
                : gettext('The changes are being applied')),
            finished
                ? applied_text && $.make('p', { className: 'NB-organizer-ai-center-text' }).text(applied_text)
                : $.make('p', { className: 'NB-organizer-ai-center-text' }, gettext("This shows what changed once it's done.")),
            finished && this.make_summary(this.result_lines(applied.lines || {}).concat(this.skipped_add_lines(applied.skipped_adds || {})),
                gettext('Nothing changed.')),
            finished && this.make_skipped(applied.skipped),
            this.$applied_actions
        ]);
        this.fill_applied_actions();
        return $screen;
    },

    result_lines: function (result) {
        var count = function (name) { return _.isNumber(result[name]) ? result[name] : 0; };
        return [
            ['move', count('moved'), ngettext('%(count)s site moved to another folder', '%(count)s sites moved to another folder', count('moved'))],
            ['copy', count('copied'), ngettext('%(count)s site added to a second folder', '%(count)s sites added to a second folder', count('copied'))],
            ['folder', count('folders_created'), ngettext('%(count)s folder added', '%(count)s folders added', count('folders_created'))],
            ['folder', count('folders_changed'), ngettext('%(count)s folder renamed or moved', '%(count)s folders renamed or moved', count('folders_changed'))],
            ['folder', count('folders_merged'), ngettext('%(count)s folder merged into another', '%(count)s folders merged into others', count('folders_merged'))],
            ['folder', count('folders_removed'), ngettext('%(count)s empty folder removed', '%(count)s empty folders removed', count('folders_removed'))],
            ['mute', count('muted'), ngettext('%(count)s dead site muted', '%(count)s dead sites muted', count('muted'))],
            ['unsubscribe', count('unsubscribed'), ngettext('Unsubscribed from %(count)s dead site', 'Unsubscribed from %(count)s dead sites', count('unsubscribed'))],
            ['add', count('added'), this.is_team_proposal()
                ? ngettext('The team started following %(count)s new site', 'The team started following %(count)s new sites', count('added'))
                : ngettext('Subscribed to %(count)s new site', 'Subscribed to %(count)s new sites', count('added'))],
            ['folder', count('icons'), ngettext('%(count)s folder got a new icon', '%(count)s folders got a new icon', count('icons'))]
        ];
    },

    // The suggested sites an apply couldn't add, one summary line for each reason with how many
    // (`counts`, the applied screen's `skipped_adds`), so a reader whose plan ran out of room reads
    // that once instead of a line for every site. They follow the result's lines in the same list
    // (make_applied_screen). A suggested site skipped for any other reason is listed with the other
    // changes that couldn't be made. On a team, the room that ran out is the one the team shares, and
    // its line names the team. The line reports what the apply did, so unlike the review's estimate
    // (suggest_room_sentence) it is exact.
    skipped_add_lines: function (counts) {
        var count = function (reason) { return _.isNumber(counts[reason]) ? counts[reason] : 0; };
        var team = this.team_name();
        var site_limit_line = ['skipped', count('site_limit'), ngettext(
            "%(count)s suggested site wasn't added because your plan has no room for more sites.",
            "%(count)s suggested sites weren't added because your plan has no room for more sites.", count('site_limit'))];
        if (team) {
            site_limit_line = ['skipped', count('site_limit'), ngettext(
                "%(count)s suggested site wasn't added because %(team)s has no room for more sites.",
                "%(count)s suggested sites weren't added because %(team)s has no room for more sites.", count('site_limit')),
                { team: team }];
        }
        var followed_line = ['skipped', count('already_subscribed'), ngettext(
            "%(count)s suggested site wasn't added because you already follow it.",
            "%(count)s suggested sites weren't added because you already follow them.", count('already_subscribed'))];
        if (this.is_team_proposal()) {
            followed_line = ['skipped', count('already_subscribed'), ngettext(
                "%(count)s suggested site wasn't added because it's already in one of the team's folders.",
                "%(count)s suggested sites weren't added because they're already in the team's folders.", count('already_subscribed'))];
        }
        return [
            site_limit_line,
            followed_line,
            ['skipped', count('unavailable'), ngettext(
                "%(count)s suggested site wasn't added because it can no longer be subscribed to.",
                "%(count)s suggested sites weren't added because they can no longer be subscribed to.", count('unavailable'))],
            ['skipped', count('locked'), ngettext(
                "%(count)s suggested site wasn't added because its folder is locked.",
                "%(count)s suggested sites weren't added because their folders are locked.", count('locked'))],
            ['skipped', count('folder_changed'), ngettext(
                "%(count)s suggested site wasn't added because its folder is gone.",
                "%(count)s suggested sites weren't added because their folders are gone.", count('folder_changed'))]
        ];
    },

    // What the apply left out, the applied screen's `skipped`, counted, with the list behind a toggle.
    make_skipped: function (skipped) {
        skipped = _.isArray(skipped) ? skipped : [];
        if (!skipped.length) return null;
        this.$skipped_toggle = $.make('button', {
            type: 'button',
            className: 'NB-organizer-ai-link',
            'data-ai-action': 'toggle-skipped',
            'aria-controls': 'NB-organizer-ai-skipped-list'
        });
        this.$skipped_list = $.make('ul', { className: 'NB-organizer-ai-skipped-list', id: 'NB-organizer-ai-skipped-list' },
            _.map(skipped, _.bind(function (item) {
                item = item || {};
                return $.make('li', { className: 'NB-organizer-ai-skipped-item' }, [
                    this.write_text($.make('span', { className: 'NB-organizer-ai-skipped-what' }), this.skipped_title(item)),
                    $.make('span', { className: 'NB-organizer-ai-skipped-why' }).text(this.skip_reason(item.reason))
                ]);
            }, this)));
        var $skipped = $.make('div', { className: 'NB-organizer-ai-skipped' }, [
            $.make('p', { className: 'NB-organizer-ai-skipped-head' }, [
                $.make('span').text(interpolate(ngettext("%(count)s change couldn't be made.", "%(count)s changes couldn't be made.", skipped.length),
                    { count: Inflector.commas(skipped.length) }, true)),
                this.$skipped_toggle
            ]),
            this.$skipped_list
        ]);
        this.fill_skipped();
        return $skipped;
    },

    fill_skipped: function () {
        if (!this.$skipped_list) return;
        this.$skipped_toggle.attr('aria-expanded', this.showing_skipped ? 'true' : 'false')
            .text(this.showing_skipped ? gettext('Hide them') : gettext('Show them'));
        this.$skipped_list.toggleClass('NB-hidden', !this.showing_skipped);
    },

    toggle_skipped: function () {
        this.showing_skipped = !this.showing_skipped;
        this.fill_skipped();
        this.organizer.resize();
    },

    // A skipped item in words, as [message, names] or a message, from what the server says it was
    // (`what`) and the names it gives (`names`). A folder named null is the top level and one named
    // "" a folder the proposal doesn't know; a site named null is one the reader no longer follows.
    skipped_title: function (item) {
        var names = item.names || {};
        var folder = function (name) { return name === null ? gettext('Top level') : name || gettext('a folder'); };
        // On the team's proposal the sites are the team's.
        var gone = this.is_team_proposal() ? gettext('a site the team no longer follows') : gettext('a site you no longer follow');
        var site = function (title) { return _.isString(title) ? title : gone; };
        if (item.what == 'move') return [gettext('Move %(site)s to %(folder)s'), { site: site(names.site), folder: folder(names.folder) }];
        if (item.what == 'create') return [gettext('Add the folder %(folder)s'), { folder: folder(names.folder) }];
        if (item.what == 'rename') {
            return [gettext('Rename “%(old)s” to “%(new)s”'), { old: folder(names.old), 'new': _.isString(names['new']) ? names['new'] : '' }];
        }
        if (item.what == 'nest') return [gettext('Put %(folder)s inside %(parent)s'), { folder: folder(names.folder), parent: folder(names.parent) }];
        if (item.what == 'merge') return [gettext('Merge %(folder)s into %(into)s'), { folder: folder(names.folder), into: folder(names.into) }];
        if (item.what == 'remove') return [gettext('Remove the folder %(folder)s'), { folder: folder(names.folder) }];
        if (item.what == 'unsubscribe') return [gettext('Unsubscribe from %(site)s'), { site: site(names.site) }];
        if (item.what == 'mute') return [gettext('Mute %(site)s'), { site: site(names.site) }];
        if (item.what == 'add') return [gettext('Add %(site)s to %(folder)s'), { site: site(names.site), folder: folder(names.folder) }];
        return gettext('One of the proposed changes');
    },

    // Why plan.py skipped an item, from its reason code. The team's apply skips for the reasons of
    // the contract's section 7, some of them said of the team rather than the reader.
    skip_reason: function (reason) {
        var reasons = {
            'invalid': gettext("The proposal described it in a way that couldn't be applied."),
            'folder_changed': gettext('A folder it needs was renamed, moved or deleted after the proposal was made.'),
            'feed_not_in_folder': gettext('The site was no longer where the proposal expected it.'),
            'locked': gettext('It involves a folder you locked.'),
            'name_taken': gettext('Another folder there already has this name.'),
            'would_cycle': gettext('It would have put a folder inside itself.'),
            'not_empty': gettext('The folder still had sites or folders in it, so it stayed.'),
            'folder_rejected': gettext('It needs a new folder you rejected.'),
            'already_subscribed': gettext('You already follow this site.'),
            'site_limit': gettext('Your plan has no room for more sites.'),
            'unavailable': gettext('The site can no longer be subscribed to.')
        };
        if (this.is_team_proposal()) {
            _.extend(reasons, {
                'locked': gettext('It involves a locked folder.'),
                'folder_rejected': gettext('It needs a new folder that was turned down.'),
                'already_subscribed': gettext("The site is already in one of the team's folders."),
                'site_limit': interpolate(gettext('%(team)s has no room for another active site.'), { team: this.team_name() || '' }, true)
            });
        }
        return reasons[reason] || gettext("This change couldn't be made.");
    },

    // The applied screen's buttons, or the question that comes before an undo.
    fill_applied_actions: function () {
        if (!this.$applied_actions || this.screen != 'applied') return;
        var proposal = this.proposal;
        this.update_steps();
        this.$applied_actions.empty();
        if (this.asking_undo && proposal.can_undo) {
            this.$applied_actions.append(this.make_undo_question());
            this.organizer.resize();
            return;
        }
        var undo_until = proposal.can_undo && proposal.undo_until && this.format_date(proposal.undo_until, true);
        var note = proposal.can_undo
            ? undo_until && interpolate(this.is_team_proposal()
                ? gettext('You or any manager can undo this until %(date)s.')
                : gettext('You can undo this until %(date)s.'), { date: undo_until }, true)
            : gettext('This reorganization can no longer be undone.');
        // The team's apply still under way has no undo yet, and nothing to say about one.
        if (this.is_team_proposal() && proposal.status == 'applying') note = null;
        this.$applied_actions.append(
            $.make('div', { className: 'NB-organizer-ai-buttons' }, [
                proposal.can_undo && $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-grey NB-organizer-ai-undo-start',
                    'data-ai-action': 'ask-undo'
                }, gettext('Undo this reorganization')),
                proposal.status == 'applied' && $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-grey',
                    'data-ai-action': 'reorganize-again'
                }, gettext('Reorganize again')),
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-green',
                    'data-ai-action': 'done'
                }, gettext('Done'))
            ]),
            note && $.make('p', { className: 'NB-organizer-ai-note NB-organizer-ai-undo-note' }).text(note)
        );
        this.organizer.resize();
    },

    // ===========
    // = Undoing =
    // ===========

    // What an undo does, as undo_proposal in apps/reorganize/apply.py does it. Without a result, as
    // after an apply that stopped partway, every line that could apply is said.
    make_undo_question: function () {
        if (this.is_team_proposal()) return this.make_team_undo_question();
        var result = this.proposal.result;
        var lines = [
            gettext('Your folders go back to how they were before this reorganization.'),
            gettext("Sites you've subscribed to since then stay.")
        ];
        if (!result || result.muted) lines.push(gettext('Dead sites it muted are unmuted.'));
        if (!result) {
            lines.push(gettext('Sites it unsubscribed you from are not brought back.'));
        } else if (result.unsubscribed) {
            lines.push(interpolate(ngettext(
                'The %(count)s dead site it unsubscribed you from is not brought back.',
                'The %(count)s dead sites it unsubscribed you from are not brought back.',
                result.unsubscribed), { count: Inflector.commas(result.unsubscribed) }, true));
        }
        var disabled = this.undoing ? 'disabled' : null;
        return $.make('div', { className: 'NB-organizer-ai-question', role: 'group', 'aria-labelledby': 'NB-organizer-ai-undo-title' }, [
            $.make('div', { className: 'NB-organizer-ai-question-title', id: 'NB-organizer-ai-undo-title' }, gettext('Undo this reorganization?')),
            $.make('ul', { className: 'NB-organizer-ai-question-text' }, _.map(lines, function (line) {
                return $.make('li').text(line);
            })),
            $.make('div', { className: 'NB-organizer-ai-buttons' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-grey NB-organizer-ai-undo-cancel' + (disabled ? ' NB-disabled' : ''),
                    'data-ai-action': 'cancel-undo',
                    disabled: disabled
                }, gettext('Keep the new folders')),
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-red' + (disabled ? ' NB-disabled' : ''),
                    'data-ai-action': 'undo',
                    disabled: disabled
                }, this.undoing ? gettext('Undoing...') : gettext('Undo'))
            ])
        ]);
    },

    // The team's undo puts back what the run changed for everyone, over a teammate's later change too
    // (apps/team/reorganize.py).
    // Its words are the team dialog's Activity's too (common/team_reorganize.js undo_question).
    make_team_undo_question: function () {
        var disabled = this.undoing ? 'disabled' : null;
        var question = NEWSBLUR.team_reorganize.undo_question(this.team_name());
        return $.make('div', { className: 'NB-organizer-ai-question', role: 'group', 'aria-labelledby': 'NB-organizer-ai-undo-title' }, [
            $.make('div', { className: 'NB-organizer-ai-question-title', id: 'NB-organizer-ai-undo-title' }).text(question.title),
            $.make('p', { className: 'NB-organizer-ai-question-text NB-organizer-ai-question-plain' }).text(question.text),
            $.make('div', { className: 'NB-organizer-ai-buttons' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-grey NB-organizer-ai-undo-cancel' + (disabled ? ' NB-disabled' : ''),
                    'data-ai-action': 'cancel-undo',
                    disabled: disabled
                }, gettext('Keep the new folders')),
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-red' + (disabled ? ' NB-disabled' : ''),
                    'data-ai-action': 'undo',
                    disabled: disabled
                }, this.undoing ? gettext('Undoing...') : gettext('Undo'))
            ])
        ]);
    },

    ask_undo: function () {
        if (!this.proposal.can_undo || this.undoing) return;
        this.asking_undo = true;
        this.clear_notice();
        this.fill_applied_actions();
        $('.NB-organizer-ai-undo-cancel', this.$applied_actions).focus();
    },

    cancel_undo: function () {
        if (this.undoing) return;
        this.asking_undo = false;
        this.fill_applied_actions();
        $('.NB-organizer-ai-undo-start', this.$applied_actions).focus();
    },

    undo_proposal: function () {
        var proposal = this.proposal;
        if (this.undoing || !proposal || !proposal.can_undo) return;
        this.undoing = true;
        this.clear_notice();
        this.fill_applied_actions();
        this.fill_scope_switch();
        this.set_loading(true);
        this.start_folder_change();
        var is_team = this.is_team_proposal();
        // An answer about the team's folders the reader has left meanwhile (leave_team_run) draws and
        // asks nothing, while the folders still load again.
        var scope_count = this.scope_count;
        this.model.reorganize_undo(proposal.id, _.bind(function (data) {
            this.finish_folder_change(true, _.bind(function () {
                this.undoing = false;
                this.set_loading(false);
                this.fill_scope_switch();
                if (this.closed || scope_count != this.scope_count) return;
                if (is_team) {
                    // The undone screen says what the team's undo put back and what it left.
                    this.undo_outcome = _.extend({ proposal_id: proposal.id }, _.pick(data, 'put_back', 'replaced', 'left', 'left_items', 'renamed'));
                } else {
                    this.show_notice(gettext('Your folders are back to how they were before the reorganization.'), 'done');
                }
                this.update(data);
            }, this));
        }, this), _.bind(function (data) {
            // A refusal changed nothing, except not_applied, where another client may have undone it,
            // and on a team already_undone, where another manager may have been first. A request that
            // failed may have undone it.
            var reason = this.refusal_reason(data);
            var changed = !reason || reason == 'not_applied' || (is_team && reason == 'already_undone');
            this.finish_folder_change(changed, _.bind(function () {
                this.undoing = false;
                this.asking_undo = false;
                this.set_loading(false);
                this.fill_scope_switch();
                if (this.closed || scope_count != this.scope_count) return;
                // A team's undo refused for the reader's seat says so and leaves the team's run. Any
                // other refusal of the team's undo carries a sentence of its own (`message`).
                if (is_team && reason == 'not_allowed' && !(data && data.message)) {
                    this.leave_team_run(reason);
                    return;
                }
                this.show_server_state(proposal.id, reason || 'undo_failed', is_team && data && _.isString(data.message) ? data.message : null);
            }, this));
        }, this));
    },

    // ================
    // = Undone screen =
    // ================

    // The team's undone proposal: who undid it and when, and what the undo put back, how much of that
    // went back over a teammate's later change, and what it left, each reason in a sentence of its own,
    // and the folders that came back under a numbered title, in the words the team dialog's Activity
    // uses too (common/team_reorganize.js). The summary carries the outcome while the team keeps the
    // reorganization's record (undo_outcome), so it reads the same whenever and by whomever it is
    // opened; right after the reader's own undo, its answer gives the same. Once the record has run out
    // the summary carries none of it, and the screen says only that it was undone.
    make_undone_screen: function () {
        var proposal = this.proposal;
        var answered = this.undo_outcome && this.undo_outcome.proposal_id == proposal.id ? this.undo_outcome : null;
        var outcome = _.isObject(proposal.undo_outcome) ? proposal.undo_outcome : answered;
        var by = this.undone_by_sentence(proposal);
        var shared = NEWSBLUR.team_reorganize;
        var $screen = $.make('div', { className: 'NB-organizer-ai-center NB-organizer-ai-applied NB-organizer-ai-undone' }, [
            $.make('h3', { className: 'NB-organizer-ai-center-title' }, gettext('Reorganization undone')),
            $.make('p', { className: 'NB-organizer-ai-center-text' },
                gettext("The team's folders and sites it changed are back to how they were before it.")),
            by && $.make('p', { className: 'NB-organizer-ai-center-text NB-organizer-ai-undone-by' }).text(by),
            outcome && this.make_summary(shared.undo_lines(outcome), gettext('Nothing needed putting back.')),
            outcome && _.map(_.isArray(outcome.renamed) ? outcome.renamed : [], _.bind(function (folder) {
                return $.make('p', { className: 'NB-organizer-ai-center-text NB-organizer-ai-undo-renamed' },
                    this.sentence(shared.renamed_sentence(), { title: (folder && folder.title) || '' }));
            }, this)),
            $.make('div', { className: 'NB-organizer-ai-buttons' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-grey',
                    'data-ai-action': 'reorganize-again'
                }, gettext('Reorganize again')),
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-green',
                    'data-ai-action': 'done'
                }, gettext('Done'))
            ])
        ]);
        return $screen;
    },

    // Who undid the team's proposal and when (undone_by and undone_date in its summary), or null once
    // the summary no longer says. An account deleted since has no name.
    undone_by_sentence: function (proposal) {
        if (!proposal.undone_date) return null;
        var date = this.format_date(proposal.undone_date, true);
        var undone_by = proposal.undone_by;
        if (this.is_me(undone_by)) return interpolate(gettext('You undid it on %(date)s.'), { date: date }, true);
        if (_.isObject(undone_by) && undone_by.username) {
            return interpolate(gettext('%(name)s undid it on %(date)s.'), { name: undone_by.username, date: date }, true);
        }
        return interpolate(gettext('Undone on %(date)s.'), { date: date }, true);
    },

    // ==========
    // = Notice =
    // ==========

    // A line above the screen: why an apply or undo was refused or failed, or that the folders were
    // restored. It stays through the screen change that follows and goes at the reader's next step.
    show_notice: function (text, kind) {
        this.$notice.text(text || '').toggleClass('NB-hidden', !text)
            .toggleClass('NB-organizer-ai-error', kind == 'error')
            .toggleClass('NB-organizer-ai-notice-done', kind == 'done')
            .attr('role', kind == 'error' ? 'alert' : 'status');
        this.organizer.resize();
    },

    clear_notice: function () {
        this.show_notice(null);
    },

    restore_review_scroll: function () {
        if (this.screen == 'review' && this.$review_list) this.$review_list.scrollTop(this.review_scroll);
    },

    handle_action: function (action) {
        if (action == 'back-to-review') {
            this.visit_step('review');
        } else if (action == 'apply') {
            this.apply_proposal();
        } else if (action == 'toggle-skipped') {
            this.toggle_skipped();
        } else if (action == 'ask-undo') {
            this.ask_undo();
        } else if (action == 'cancel-undo') {
            this.cancel_undo();
        } else if (action == 'undo') {
            this.undo_proposal();
        } else if (action == 'reorganize-again') {
            this.visit_step('setup');
        } else if (action == 'done') {
            this.organizer.close();
        } else if (action == 'scope-personal') {
            this.switch_scope('personal');
        } else if (action == 'scope-team') {
            this.switch_scope('team');
        } else if (action == 'set-aside') {
            this.confirm_set_aside();
        } else if (action == 'review-waiting') {
            this.set_aside_offer = null;
            this.visit_step('review');
        }
    },

    // ===========
    // = Helpers =
    // ===========

    // A sentence for a refusal or run error code from apps/reorganize/views.py, never the code itself.
    error_message: function (code) {
        var undo_days = NEWSBLUR.ReaderOrganizerAI.UNDO_DAYS;
        var messages = {
            'archive_required': gettext('Applying changes needs Premium Archive.'),
            'apply_not_ready': gettext("This proposal isn't ready to apply."),
            'apply_failed': gettext("The changes couldn't be applied. Please try again."),
            'not_applied': gettext("This reorganization isn't applied, so there's nothing to undo."),
            'expired': interpolate(ngettext(
                "It's been more than %(count)s day, so this reorganization can no longer be undone.",
                "It's been more than %(count)s days, so this reorganization can no longer be undone.",
                undo_days), { count: Inflector.commas(undo_days) }, true),
            'superseded': gettext('A later reorganization was applied, so this one can no longer be undone.'),
            'undo_failed': gettext("The reorganization couldn't be undone. Please try again."),
            'no_api_key': gettext("The AI isn't available right now. Please try again later."),
            'nothing_to_organize': gettext('There was nothing for the AI to organize. Open more of your folders, or choose Reorganize so it can add folders.'),
            'model_declined': gettext("The AI couldn't finish a proposal for your sites. Please try again."),
            'model_failed': gettext('The AI had trouble answering. Please try again.'),
            'run_failed': gettext('Something went wrong while making the proposal. Please try again.'),
            // A revision whose answer left the proposal exactly as it was ends like a failed one.
            'unchanged': gettext("That didn't change the proposal. Try saying it another way."),
            'stalled': gettext('The proposal took too long and was stopped. Please try again.'),
            'already_applied': gettext('This proposal has already been applied.'),
            'already_running': gettext('A proposal is already being made.'),
            'monthly_limit': gettext("You've had this month's proposal."),
            'daily_cap': gettext("You've reached today's limit on proposals."),
            'unknown_level': gettext('Choose how much to change, then try again.'),
            'unknown_site_amount': gettext('Choose how many new sites to look for, then try again.'),
            'unknown_folder_size': gettext('Choose how many sites a folder can hold, then try again.'),
            'invalid_locks': gettext("Your locked folders couldn't be saved. Please try again."),
            'locks_failed': gettext("Your locked folders couldn't be saved. Please try again."),
            'decisions_failed': gettext("Your last choice couldn't be saved, so this shows the choices that are saved. Please try again."),
            'replaced': gettext('This proposal was replaced by a newer one.'),
            'not_ready': gettext("This proposal can't be changed right now."),
            'not_found': gettext("This proposal couldn't be found."),
            'empty_request': gettext('Say what the AI should change, then try again.')
        };
        // The team's run (contract section 4): what a team request can be refused with that a
        // reader's own never is, and the codes whose sentence speaks of the team instead.
        var team = this.team_name() || '';
        var team_days = NEWSBLUR.ReaderOrganizerAI.TEAM_UNDO_DAYS;
        _.extend(messages, {
            'not_allowed': gettext("Only the team's owner and managers can reorganize the team's folders."),
            'team_inactive': interpolate(gettext("The plan for %(team)s has ended, so the team's folders can't be reorganized."), { team: team }, true),
            'team_moving': interpolate(gettext('%(team)s is being handed over to a new owner. Try again in a few minutes.'), { team: team }, true),
            'proposal_waiting': gettext('A proposal for the team is waiting to be reviewed.'),
            'daily_revisions': gettext("You've reached today's limit on revisions."),
            'invalid_decisions': gettext("Your last choice couldn't be saved. Please try again."),
            'proposal_expired': interpolate(ngettext(
                'This proposal expired after %(count)s day without being applied. Start a new one.',
                'This proposal expired after %(count)s days without being applied. Start a new one.',
                NEWSBLUR.ReaderOrganizerAI.TEAM_PROPOSAL_DAYS), { count: Inflector.commas(NEWSBLUR.ReaderOrganizerAI.TEAM_PROPOSAL_DAYS) }, true),
            'decisions_changed': gettext('Some choices changed since you looked. Check them and apply again.'),
            'proposal_outdated': gettext('This proposal was made before a change to how proposals are kept, so it can no longer be applied. Start a new one.'),
            'undo_not_found': gettext("This reorganization can't be found, so it can't be undone."),
            'already_undone': gettext('This reorganization was already undone.'),
            'undo_expired': interpolate(ngettext(
                "It's been more than %(count)s day, so this reorganization can no longer be undone.",
                "It's been more than %(count)s days, so this reorganization can no longer be undone.",
                team_days), { count: Inflector.commas(team_days) }, true),
            'handed_over': gettext('The team has had a new owner since this was applied, so it can no longer be undone.')
        });
        if (this.scope == 'team') {
            _.extend(messages, {
                'superseded': gettext("A later reorganization of the team's folders was applied, so this one can no longer be undone."),
                'nothing_to_organize': gettext("There was nothing for the AI to organize. Every team folder is locked or left out, or holds no sites."),
                'already_running': gettext('A proposal for the team is already being made.'),
                'invalid_locks': gettext("The team's locked folders couldn't be saved. Please try again."),
                'locks_failed': gettext("The team's locked folders couldn't be saved. Please try again."),
                'model_declined': gettext("The AI couldn't finish a proposal for the team's sites. Please try again.")
            });
        }
        return messages[code] || gettext('Something went wrong. Please try again.');
    },

    // Why the team's run failed (its proposal's `error`, contract section 5). A run that never began
    // says nothing was used up, and one that ran out of its days says whose it was and when it was
    // made; its settings are back on the setup screen (prefill_form).
    run_error_message: function (code, proposal) {
        var days = NEWSBLUR.ReaderOrganizerAI.TEAM_PROPOSAL_DAYS;
        if (code == 'proposal_expired') {
            var made_by = proposal && proposal.made_by;
            var date = proposal && proposal.created_date ? this.format_date(proposal.created_date) : '';
            var names = { date: date, count: Inflector.commas(days) };
            if (this.is_me(made_by)) {
                return interpolate(ngettext(
                    'Your proposal from %(date)s expired after %(count)s day without being applied.',
                    'Your proposal from %(date)s expired after %(count)s days without being applied.', days), names, true);
            }
            if (_.isObject(made_by) && made_by.username) {
                return interpolate(ngettext(
                    "%(name)s's proposal from %(date)s expired after %(count)s day without being applied.",
                    "%(name)s's proposal from %(date)s expired after %(count)s days without being applied.", days),
                    _.extend(names, { name: made_by.username }), true);
            }
            return interpolate(ngettext(
                'The proposal from %(date)s expired after %(count)s day without being applied.',
                'The proposal from %(date)s expired after %(count)s days without being applied.', days), names, true);
        }
        var sentences = {
            'not_started': gettext("The proposal never started, so nothing was used up. Please try again."),
            'not_queued': gettext("The proposal couldn't be started, so nothing was used up. Please try again in a few minutes."),
            'not_allowed': gettext('The proposal stopped before it began, since whoever started it is no longer an owner or manager of the team. Nothing was used up.'),
            'team_inactive': gettext("The proposal stopped before it began, since the team's plan ended. Nothing was used up."),
            'team_moving': gettext('The proposal stopped before it began, since the team was being handed over. Nothing was used up. Please try again in a few minutes.')
        };
        return sentences[code] || this.error_message(code);
    },

    // A translated sentence with names in it, such as folder and site names or the reader's own
    // words, as nodes. Each name sits in a <bdi>, so it reads in its own direction and the sentence's
    // punctuation stays where the translation put it.
    sentence: function (message, names) {
        var nodes = {};
        _.each(names, function (name, key) {
            nodes[key] = $.make('bdi').text(name)[0];
        });
        return NEWSBLUR.utils.interpolate_nodes(message, nodes);
    },

    // The same sentence as plain text, for a title.
    sentence_text: function (message, names) {
        return interpolate(message, names, true);
    },

    // Writes text into $el: the model's or the reader's own words as they are, or a sentence given
    // as [message, names].
    write_text: function ($el, text) {
        if (_.isArray(text)) return $el.empty().append(this.sentence(text[0], text[1]));
        return $el.text(text || '');
    },

    // An ISO date from the server ("...Z") in the reader's language and time zone.
    format_date: function (iso_date, with_time) {
        var date = new Date(NEWSBLUR.ReaderOrganizerAI.parse_date(iso_date));
        var lang = document.documentElement.lang || undefined;
        if (with_time) return date.toLocaleString(lang, { dateStyle: 'long', timeStyle: 'short' });
        return date.toLocaleDateString(lang, { dateStyle: 'long' });
    },

    // A server date's time of day, in the reader's language and time zone.
    format_time: function (iso_date) {
        var lang = document.documentElement.lang || undefined;
        return new Date(NEWSBLUR.ReaderOrganizerAI.parse_date(iso_date)).toLocaleTimeString(lang, { timeStyle: 'short' });
    },

    // Whether a server date falls on today in the reader's time zone.
    is_today: function (iso_date) {
        var date = new Date(NEWSBLUR.ReaderOrganizerAI.parse_date(iso_date));
        return date.toDateString() == new Date(Date.now()).toDateString();
    },

    // ==========
    // = Events =
    // ==========

    handle_click: function (elem, e) {
        $.targetIs(e, { tagSelector: '[data-review]' }, _.bind(function ($t) {
            e.preventDefault();
            if (this.screen == 'review' && this.review) this.handle_review_action($t);
        }, this));

        $.targetIs(e, { tagSelector: '[data-ai-action]' }, _.bind(function ($t) {
            e.preventDefault();
            if (!$t.prop('disabled')) this.handle_action($t.attr('data-ai-action'));
        }, this));

        // The setup screen's lock toggles. The review screen's carry data-review="lock" instead.
        $.targetIs(e, { tagSelector: '.NB-organizer-ai-folder button.NB-organizer-ai-lock-toggle' }, _.bind(function ($t) {
            e.preventDefault();
            this.toggle_lock(parseInt($t.closest('.NB-organizer-ai-folder').data('index'), 10));
        }, this));

        $.targetIs(e, { tagSelector: '.NB-organizer-ai-propose' }, _.bind(function ($t) {
            e.preventDefault();
            this.propose();
        }, this));

        $.targetIs(e, { tagSelector: '.NB-organizer-ai-site-amount' }, _.bind(function ($t) {
            e.preventDefault();
            this.form.site_amount = $t.attr('data-value');
            this.fill_site_amount();
        }, this));

        $.targetIs(e, { tagSelector: '.NB-organizer-ai-retry' }, _.bind(function ($t) {
            e.preventDefault();
            this.load_status();
        }, this));
    },

    handle_steps_click: function (elem, e) {
        $.targetIs(e, { tagSelector: '.NB-organizer-ai-step' }, _.bind(function ($t) {
            e.preventDefault();
            this.visit_step($t.data('step'));
        }, this));
    },

    handle_change: function (elem, e) {
        // The folder size slider shows only for the levels that change folders, so the column changes height.
        $.targetIs(e, { tagSelector: '.NB-organizer-ai-level-input' }, _.bind(function ($t) {
            this.form.level = $t.val();
            this.fill_folder_size();
            this.organizer.resize();
        }, this));

        $.targetIs(e, { tagSelector: '.NB-organizer-ai-find-dead' }, _.bind(function ($t) {
            this.form.find_dead = $t.is(':checked');
        }, this));

        // The amounts show only while new sites are asked for, and the options column changes height.
        $.targetIs(e, { tagSelector: '.NB-organizer-ai-find-sites' }, _.bind(function ($t) {
            this.form.find_sites = $t.is(':checked');
            this.fill_site_amount();
            this.organizer.resize();
        }, this));
    },

    handle_input: function (elem, e) {
        $.targetIs(e, { tagSelector: '.NB-organizer-ai-instructions' }, _.bind(function ($t) {
            this.form.instructions = $t.val();
        }, this));

        // The slider's last stop, one step past the largest size, means no limit (0).
        $.targetIs(e, { tagSelector: '.NB-organizer-ai-folder-size-input' }, _.bind(function ($t) {
            var position = parseInt($t.val(), 10);
            this.form.max_folder_sites = position > NEWSBLUR.ReaderOrganizerAI.FOLDER_SIZE.max ? 0 : position;
            this.fill_folder_size();
        }, this));

        $.targetIs(e, { tagSelector: '.NB-organizer-ai-revise-input' }, _.bind(function ($t) {
            this.revise_text = $t.val();
            if (this.revise_error == 'empty_request') {
                this.set_revise_error(null);
                this.fill_revise_box();
            }
            this.dismiss_revise_failure();
        }, this));
    },

    // Enter and Space press the focused button, like the lock toggle, by the browser's own means. The
    // reader's Enter and Space shortcuts (handle_keystrokes in reader.js) listen on the document and
    // cancel that, and would open or scroll a story behind the dialog, so the keys stop here. The
    // same goes for the keys that move the folder size slider (arrows, Page Up and Down, Home, End),
    // which the reader takes for moving between stories.
    handle_keydown: function (elem, e) {
        if ((e.which == 13 || e.which == 32) && $(e.target).is('button')) e.stopPropagation();
        if (e.which >= 33 && e.which <= 40 && $(e.target).is('input[type="range"]')) e.stopPropagation();
        // Up and down on a leaving row's folder open its chooser, as they open a select.
        if ((e.which == 38 || e.which == 40) && $(e.target).is('.NB-organizer-ai-chooser-button')) {
            e.preventDefault();
            e.stopPropagation();
            if (!this.folder_chooser) this.open_folder_chooser($(e.target).attr('data-id'), e.target);
        }
    }

};
