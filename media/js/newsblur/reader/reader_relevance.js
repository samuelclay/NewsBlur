// reader_relevance.js: "What relevance has learned", the dialog where a person with relevance (Premium Archive and
// up, common/relevance_press.js has_plan) reviews what it learns from them. It is made of the same pieces as
// Preferences and the team dialog (common/settings_dialog.js): tabs, titled groups of rows and the pill that says a
// change was saved. Interests lists what relevance learned the profile wants more and less of, each edited in place,
// paused, removed and restored, with one added in the person's own words, and says when AI matching rests and what it
// used of the month's credits; More and less lists every press on a profile, each switched or cleared in place; What
// you taught lists the person's own presses, saves, shares and the stories they opened, each removable; Sites lists,
// read only, the sites its reading habits rank up or down. Someone on a team chooses between their own profile and
// the team's at the top. Under that, on every tab, a header says what the profile has learned from, or that it has
// nothing to go on yet, and at the bottom Reset forgets what it learned once the word is typed. The rules are in
// common/relevance_learned.js. A press goes out with the rules of common/relevance_press.js on the presses' own queue
// (assetmodel.js save_relevance_press), as a press on a story's row does, and shows on the copies of its story loaded
// in the reader.

NEWSBLUR.ReaderRelevance = function (options) {
    var defaults = {
        width: Math.min(920, $(window).width() - 48)
    };

    this.options = $.extend({}, defaults, options);
    this.model = NEWSBLUR.assets;
    this.rules = NEWSBLUR.relevance_learned;
    // reader_relevance.js: the team whose folders the team's profile ranks, by the name the feed list gives it, or
    // none for someone on no team, who gets no Team and Yours switch.
    this.team_name = this.model.team_root() ? this.model.team_root_title() : null;
    var opening = this.rules.opening(this.options, !!this.team_name);
    this.active_tab = opening.tab;
    this.scope = opening.scope;
    // reader_relevance.js: lists holds each list by what it lists and whose profile (relevance_learned.js list_key).
    // Presses still being made are kept in the store the reader's story rows share (press_store), and
    // contribution_states holds, per profile, each contribution changed in the dialog: what the server last confirmed
    // it holds with the stamp of that answer (page_stamp), the person's latest choice, which the row shows, and whether
    // its one request is still out. A request that fails puts the row back to what the server confirmed.
    // press_records holds, per press list, what the server confirmed of each press saved in the dialog, with the stamp
    // of that answer, for a page asked before the answer (apply_states). notes are the lines a press or a change leaves under its
    // row. profiles holds what the header knows of each profile, asked once a profile whichever tab is open, and
    // resets each profile's Reset, asked in place at the bottom.
    this.lists = {};
    this.profiles = {};
    this.resets = {};
    this.contribution_states = {};
    this.press_records = {};
    // reader_relevance.js: interest_states holds, per profile, the Interests tab's own state: the edit waiting for its
    // answer (one at a time, since each names the revision the last answer gave), what is typed in the add field and
    // in each interest being edited in place, which interests show their stories, and whether Removed is open.
    this.interest_states = {};
    this.taken_count = 0;
    this.notes = {};
    this.note_timers = {};
    this.runner();
};

NEWSBLUR.ReaderRelevance.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderRelevance.prototype.constructor = NEWSBLUR.ReaderRelevance;

_.extend(NEWSBLUR.ReaderRelevance.prototype, NEWSBLUR.SettingsDialog, {

    runner: function () {
        this.options.onOpen = _.bind(function () {
            this.resize_modal();
            this.show_active_tab();
        }, this);
        this.make_modal();
        this.render();
        this.bind_events();
        this.open_modal();
        this.load_profile_once(this.scope);
        this.load_tab();
    },

    // reader_relevance.js: the tabs relevance_learned.js names, each with what draws it. A later tab adds its name
    // there and its drawing here.
    tabs: function () {
        var makers = { interests: this.make_interests_tab, votes: this.make_votes_tab, taught: this.make_taught_tab, sites: this.make_sites_tab };
        return _.map(this.rules.tabs(), function (tab) {
            return _.extend({ make: makers[tab.name] }, tab);
        });
    },

    make_modal: function () {
        this.$modal = $.make('div', { className: 'NB-modal-preferences NB-modal-relevance NB-modal' }, [
            this.make_tabs([], null),
            $.make('h2', { className: 'NB-modal-title' }, [
                $.make('div', { className: 'NB-icon' }),
                gettext('What relevance has learned')
            ]),
            $.make('div', { className: 'NB-relevance-body' })
        ]);
    },

    // ===========
    // = Drawing =
    // ===========

    // reader_relevance.js: the open tab is drawn again from the lists and the dialog's own state after every change,
    // keeping where it was scrolled to and which control had the keyboard. The tabs are drawn again too, each with a
    // focus key of its own, so a tab chosen from the keyboard keeps it while its list loads.
    render: function () {
        if (this.closed || !this.$modal) return;
        NEWSBLUR.utils.hide_tip();
        var $body = $('.NB-relevance-body', this.$modal);
        var $old_tab = $('.NB-tab.NB-active', $body);
        var scroll_top = _.isNumber(this.scroll_to) ? this.scroll_to : $old_tab.scrollTop();
        this.scroll_to = null;
        var tab_height = $old_tab.length ? $old_tab[0].style.height : '';
        var focus = this.capture_focus();

        var $strip = $('.NB-modal-tabs', this.$modal);
        $strip.children('.NB-modal-tab').remove();
        var tabs = this.tabs();
        var active = _.find(tabs, function (tab) { return tab.name == this.active_tab; }, this) || tabs[0];
        _.each(tabs, function (tab) {
            $strip.append($.make('div', {
                className: 'NB-modal-tab NB-modal-tab-' + tab.name + (tab === active ? ' NB-active' : ''),
                role: 'tab',
                tabindex: '0',
                'aria-selected': tab === active ? 'true' : 'false',
                'data-tab': tab.name,
                'data-focus': 'tab:' + tab.name
            }, tab.title));
        });

        var $tab = this.make_tab(active.name, _.flatten([this.make_scope_switch(), this.make_header(), active.make.call(this)]), true);
        $body.empty().append(_.compact([$tab, this.make_footer()]));
        if (tab_height) $tab.css('height', tab_height);
        $tab.scrollTop(scroll_top);
        this.restore_focus(focus);
        this.show_active_tab();
    },

    // reader_relevance.js: which control has the keyboard before the dialog is drawn again: its focus key, and the
    // row it sits in with its place among that row's controls.
    capture_focus: function () {
        var active = document.activeElement;
        if (!active || !this.$modal || !$.contains(this.$modal[0], active)) return null;
        var $row = $(active).closest('[data-row]');
        return {
            key: $(active).attr('data-focus') || null,
            row: $row.attr('data-row') || null,
            index: $row.length ? this.row_controls($row).index(active) : -1
        };
    },

    row_controls: function ($row) {
        return $row.find('[data-focus]').filter(function () { return !$(this).is(':disabled'); });
    },

    // reader_relevance.js: the keyboard goes back to the control with the same focus key: a tab, a segment, or a
    // row's control, Remove and its Undo sharing one key. Where that control is gone or can't take it (Clear becomes
    // the disabled Cleared), it goes to the control of the same row now in its place or the row's last, and where the
    // row has none, to the open tab.
    restore_focus: function (focus) {
        if (!focus) return;
        var $control = focus.key ? $('[data-focus="' + focus.key + '"]', this.$modal).first() : $();
        // reader_relevance.js: a control whose key names a group ("reset:confirm") gives the keyboard to the group's
        // own control ("reset") once it is gone, as Reset's question closes back to its link.
        if (!$control.length && focus.key && focus.key.indexOf(':') > 0) {
            $control = $('[data-focus="' + focus.key.split(':')[0] + '"]', this.$modal).first();
        }
        if (!$control.length || $control.is(':disabled')) {
            var $row = focus.row ? $('[data-row="' + focus.row + '"]', this.$modal).first() : $();
            var $controls = this.row_controls($row);
            $control = $controls.length ? $controls.eq(Math.min(Math.max(focus.index, 0), $controls.length - 1)) :
                $('.NB-modal-tab.NB-active', this.$modal);
        }
        if ($control.length) $control[0].focus({ preventScroll: true });
    },

    // reader_relevance.js: for someone on a team, the switch between their own profile and the team's, which ranks
    // the team's folders. It stays as chosen while the dialog is open and is never saved.
    make_scope_switch: function () {
        if (!this.team_name) return null;
        var team = this.scope == this.rules.TEAM;
        var option = function (scope, chosen, content) {
            return $.make('li', {
                className: chosen ? 'NB-active' : '',
                role: 'radio',
                tabindex: '0',
                'aria-checked': chosen ? 'true' : 'false',
                'data-scope': scope,
                'data-focus': 'scope:' + scope
            }, content);
        };
        return $.make('div', { className: 'NB-relevance-scope' }, [
            $.make('ul', { className: 'segmented-control NB-relevance-segmented NB-relevance-scope-switch', role: 'radiogroup', 'aria-label': gettext('Whose relevance') }, [
                option(this.rules.PERSONAL, !team, gettext('Yours')),
                option(this.rules.TEAM, team, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-team', 'aria-hidden': 'true' }),
                    $.make('span', { dir: 'auto' }).text(this.team_name)
                ])
            ]),
            $.make('span', { className: 'NB-relevance-scope-note' }, team ?
                gettext('Ranks the team\'s folders, one order for the whole team. Anyone on the team teaches it.') :
                gettext('Ranks your own folders, and only you teach it.'))
        ]);
    },

    // reader_relevance.js: a list of the profile shown, made the first time it is asked for.
    list: function (kind, scope) {
        var key = this.rules.list_key(kind, scope || this.scope);
        if (!this.lists[key]) this.lists[key] = this.rules.new_list();
        return this.lists[key];
    },

    note_key: function (row, scope) {
        return (scope || this.scope) + ':' + row.key;
    },

    // reader_relevance.js: a list that hasn't come yet, or didn't come, is drawn as a spinner or as why with a way to
    // ask again. Returns null once every list the tab needs is in.
    make_waiting: function (lists) {
        var failed = _.find(lists, function (list) { return !list.loaded && list.error; });
        if (failed) {
            return $.make('div', { className: 'NB-relevance-empty' }, _.compact([
                $.make('div', { className: 'NB-relevance-error', role: 'alert', dir: 'auto' }).text(failed.error),
                failed.retry && this.make_button('NB-relevance-retry', gettext('Try again')).attr('data-focus', 'retry')
            ]));
        }
        if (_.any(lists, function (list) { return !list.loaded; })) {
            return $.make('div', { className: 'NB-relevance-empty NB-relevance-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]);
        }
        return null;
    },

    make_empty: function (text) {
        return $.make('div', { className: 'NB-relevance-empty' }, [
            $.make('div', { className: 'NB-relevance-empty-text' }, text)
        ]);
    },

    // reader_relevance.js: a list that started again from the newest because its cursor expired says so.
    make_restarted: function (list) {
        if (!list.restarted) return null;
        return $.make('div', { className: 'NB-relevance-readonly NB-relevance-restarted', role: 'status' }, [
            $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-info', 'aria-hidden': 'true' }),
            $.make('span', this.rules.restarted_notice())
        ]);
    },

    make_readonly_note: function (text) {
        return $.make('div', { className: 'NB-relevance-readonly' }, [
            $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-info', 'aria-hidden': 'true' }),
            $.make('span', text)
        ]);
    },

    // reader_relevance.js: the end of a list: Show more while the server has more, the way the team dialog's
    // Activity tab pages, and why a page didn't come, with Try again. While its page loads, Show more says so and
    // can't be pressed again, but keeps the keyboard, so it still has it when the page comes in.
    make_list_more: function (list, kind) {
        if (!list.has_more && !list.error) return null;
        return $.make('div', { className: 'NB-preference NB-relevance-more-rows' }, _.compact([
            list.error && $.make('div', { className: 'NB-relevance-error', role: 'alert', dir: 'auto' }).text(list.error),
            (list.has_more || list.retry) && this.make_button('NB-relevance-show-more', list.loading ? gettext('Loading...') : gettext('Show more'))
                .attr({ 'data-list': kind, 'data-focus': 'more:' + kind, 'aria-disabled': list.loading ? 'true' : 'false' })
        ]));
    },

    make_button: function (class_name, label, options) {
        options = options || {};
        return $.make('button', {
            type: 'button',
            className: 'NB-modal-submit-button NB-modal-submit-grey ' + class_name,
            disabled: !!options.disabled
        }, label);
    },

    // reader_relevance.js: a story's title, linking to the story itself in a new tab, after its site's icon. Story
    // titles and site names are drawn as text, in their own direction.
    make_story_title: function (row) {
        var title = row.title || gettext('Untitled story');
        var link = /^https?:\/\//i.test(row.permalink || '') ? row.permalink : null;
        return $.make('div', { className: 'NB-preference-title NB-relevance-vote-title' }, _.compact([
            $.favicon_el(row.feed_id, { image_class: 'feed_favicon' }),
            link ? $.make('a', { className: 'NB-relevance-story-link', href: link, target: '_blank', rel: 'noopener noreferrer', dir: 'auto' }).text(title) :
                $.make('span', { className: 'NB-relevance-story-link', dir: 'auto' }).text(title)
        ]));
    },

    // reader_relevance.js: the line under a story's title: its site, when, and on the team's profile who pressed. A
    // site the person no longer follows, or a pressed story the server no longer keeps, says so
    // (relevance_learned.js no_longer_in_feeds).
    make_row_meta: function (row, list, who) {
        var feed = this.model.get_feed(row.feed_id);
        var listed = list.feeds[row.feed_id];
        var site_title = feed ? feed.get('feed_title') : (listed && listed.feed_title) || '';
        var parts = _.compact([
            site_title && $.make('span', { className: 'NB-relevance-row-site', dir: 'auto' }).text(site_title),
            $.make('span', { className: 'NB-relevance-row-when' }).text(this.rules.when_label(row.date, new Date(), this.language())),
            who && $.make('span', { className: 'NB-relevance-row-who', dir: 'auto' }).text(who)
        ]);
        var meta = [];
        _.each(parts, function (part, i) {
            if (i) meta.push($.make('span', { className: 'NB-relevance-row-dot', 'aria-hidden': 'true' }, '·'));
            meta.push(part);
        });
        if (this.rules.no_longer_in_feeds(row, !!feed)) {
            meta.push($.make('span', { className: 'NB-relevance-tag NB-relevance-tag-quiet NB-relevance-tag-gone' }, gettext('No longer in your feeds')));
        }
        return $.make('div', { className: 'NB-preference-sublabel NB-relevance-row-meta' }, meta);
    },

    language: function () {
        return document.documentElement.lang || 'en';
    },

    // reader_relevance.js: what a press or a change just did, under its row: saved with Undo for as long as the
    // toast after a press on a row offers it, or why it wasn't saved, with Retry when trying again could work.
    make_note: function (key) {
        var note = this.notes[key];
        if (!note) return null;
        return $.make('div', { className: 'NB-relevance-row-note NB-relevance-row-note-' + note.kind, role: note.kind == 'failed' ? 'alert' : 'status' }, _.compact([
            $.make('span', { dir: 'auto' }).text(note.text),
            note.action && $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-note-action', 'data-note': key, 'data-focus': 'note:' + key }).text(note.action_title)
        ]));
    },

    // =================
    // = Interests tab =
    // =================

    interest_state: function (scope) {
        scope = scope || this.scope;
        if (!this.interest_states[scope]) {
            this.interest_states[scope] = { pending: null, add: this.rules.new_add_draft(), editing: {}, evidence: {}, removed_open: false };
        }
        return this.interest_states[scope];
    },

    // reader_relevance.js: the line under an interest, or under the add field (no interest_id), that says what its
    // edit did or why it wasn't made.
    interest_note_key: function (scope, interest_id) {
        return scope + ':interest:' + (interest_id || 'add');
    },

    interest_row: function (scope, interest_id) {
        var list = this.lists[this.rules.list_key(this.rules.INTERESTS, scope)];
        return list && _.find(list.rows, function (row) { return row.id == interest_id; });
    },

    // reader_relevance.js: the profile's interests (relevance_learned.js interest_groups), whose they are, the line
    // that says AI matching rests on the month's credits, the add field, the removed ones in a group of their own that
    // opens on request, and what relevance's AI work used this month. While an edit waits for its answer the others
    // wait too, since each names the revision the answer before it gave.
    make_interests_tab: function () {
        var scope = this.scope;
        var team = scope == this.rules.TEAM;
        var list = this.list(this.rules.INTERESTS);
        var waiting = this.make_waiting([list]);
        if (waiting) return [waiting];
        var state = this.interest_state(scope);
        var language = this.language();
        var resting = this.rules.interests_resting(list.matching, scope, language, new Date());
        var groups = this.rules.interest_groups(list.rows, state.pending);
        var rows = groups.listed.length ? _.map(groups.listed, function (row) { return this.make_interest_row(row, state); }, this) :
            [$.make('div', { className: 'NB-preference NB-relevance-interests-line' }, [
                $.make('div', { className: 'NB-preference-sublabel', dir: 'auto' }).text(this.rules.interests_empty(list.learning, scope, language))
            ])];
        var html = [
            resting && $.make('div', { className: 'NB-relevance-cap', role: 'status' }, [
                $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-pause', 'aria-hidden': 'true' }),
                $.make('span', { dir: 'auto' }).text(resting)
            ]),
            this.make_readonly_note(this.rules.interests_note(scope)),
            this.make_group(team ? gettext("The team's interests") : gettext('Your interests'),
                this.interest_orphan_notes(scope, list.rows).concat(rows, [this.make_interest_add(list, state)]))
        ];
        if (groups.removed.length) html.push(this.make_removed_interests(groups.removed, state));
        var credits = this.rules.interests_credits(list.matching, !!this.team_name, language);
        if (credits) html.push(this.make_interests_credits(credits));
        return html;
    },

    // reader_relevance.js: a More and Less choice, or a strength, as the segmented control the rest of the dialog
    // uses, each segment a radio. While an edit waits, it can't be chosen.
    make_interest_choice: function (class_name, label, choices, chosen, busy, attrs) {
        return $.make('ul', { className: 'segmented-control NB-relevance-segmented NB-relevance-interest-choice ' + class_name, role: 'radiogroup',
            'aria-label': label }, _.map(choices, function (choice) {
            var active = choice.value == chosen;
            return $.make('li', _.extend({
                className: active ? 'NB-active' : '',
                role: 'radio',
                tabindex: '0',
                'aria-checked': active ? 'true' : 'false',
                'aria-disabled': busy ? 'true' : 'false',
                'data-value': choice.value,
                'data-focus': attrs['data-focus'] + ':' + choice.value
            }, _.omit(attrs, 'data-focus')), _.compact([
                choice.icon && $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-' + choice.icon, 'aria-hidden': 'true' }),
                $.make('span', choice.title)
            ]));
        }));
    },

    direction_choices: function () {
        return [{ value: 1, icon: 'more', title: gettext('More') }, { value: -1, icon: 'less', title: gettext('Less') }];
    },

    // reader_relevance.js: one interest: its label and description, or the fields that change them in place, whether
    // it counts, who added or changed it, its stories on request, and what its last edit did. Beside it, More or Less
    // and its strength, then Edit, Pause or Resume, and Remove (relevance_learned.js interest_view).
    make_interest_row: function (row, state) {
        var scope = this.scope;
        var view = this.rules.interest_view(row, NEWSBLUR.Globals.user_id, scope);
        var key = this.interest_note_key(scope, row.id);
        var busy = !!state.pending;
        var draft = state.editing[row.id];
        var open = !!state.evidence[row.id];
        var focus = 'interest:' + row.id;
        var data = { 'data-interest': row.id };
        var action = function (class_name, title, extra) {
            return $.make('button', _.extend({ type: 'button', className: 'NB-relevance-link ' + class_name, 'aria-disabled': busy ? 'true' : 'false' }, data, extra), title);
        };
        return $.make('div', { className: 'NB-preference NB-relevance-interest' + (view.counts ? '' : ' NB-relevance-interest-off') +
            (row.direction < 0 ? ' NB-relevance-interest-less' : ''), 'data-row': key }, [
            $.make('div', { className: 'NB-preference-label' }, _.compact([
                $.make('div', { className: 'NB-preference-title NB-relevance-interest-title' }, _.compact([
                    $.make('span', { className: 'NB-relevance-interest-label', dir: 'auto' }).text(row.label),
                    view.status == 'paused' && $.make('span', { className: 'NB-relevance-tag NB-relevance-tag-quiet' }, gettext('Paused')),
                    view.status == 'not_counting' && $.make('span', { className: 'NB-relevance-tag NB-relevance-tag-quiet' }, gettext('Not counting'))
                ])),
                draft ? this.make_interest_editor(row, draft, state) :
                    $.make('div', { className: 'NB-preference-sublabel NB-relevance-interest-description', dir: 'auto' }).text(row.description),
                view.note && $.make('div', { className: 'NB-relevance-removed-text' }, view.note),
                this.make_interest_meta(row, view, open),
                this.make_note(key),
                open && view.evidence.length && this.make_interest_evidence(view.evidence)
            ])),
            $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-relevance-interest-controls' }, [
                    $.make('div', { className: 'NB-relevance-interest-choices' }, [
                        this.make_interest_choice('NB-relevance-interest-direction', gettext('More or Less'), this.direction_choices(), row.direction, busy,
                            _.extend({ 'data-focus': focus + ':direction' }, data)),
                        this.make_interest_choice('NB-relevance-interest-strength', gettext('Strength'), this.rules.strength_choices(), row.strength, busy,
                            _.extend({ 'data-focus': focus + ':strength' }, data))
                    ]),
                    $.make('div', { className: 'NB-relevance-interest-actions' }, _.compact([
                        !draft && action('NB-relevance-interest-edit', gettext('Edit'), { 'data-focus': focus + ':edit' }),
                        action('NB-relevance-interest-pause', row.paused ? gettext('Resume') : gettext('Pause'),
                            { 'data-action': row.paused ? 'resume' : 'pause', 'data-focus': focus + ':pause' }),
                        action('NB-relevance-interest-remove', gettext('Remove'), { 'data-focus': focus + ':remove' })
                    ]))
                ])
            ])
        ]);
    },

    // reader_relevance.js: who added or changed an interest, and the link that shows the stories it was learned from.
    make_interest_meta: function (row, view, open) {
        var parts = _.map(view.who, function (text) {
            return $.make('span', { className: 'NB-relevance-row-who', dir: 'auto' }).text(text);
        });
        if (view.evidence.length && !row.removed) {
            parts.push($.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-interest-stories', 'data-interest': row.id,
                'aria-expanded': open ? 'true' : 'false', 'data-focus': 'interest:' + row.id + ':stories' }, this.rules.evidence_toggle(view.evidence.length, open)));
        }
        var meta = [];
        _.each(parts, function (part, i) {
            if (i) meta.push($.make('span', { className: 'NB-relevance-row-dot', 'aria-hidden': 'true' }, '·'));
            meta.push(part);
        });
        return $.make('div', { className: 'NB-preference-sublabel NB-relevance-row-meta NB-relevance-interest-meta' }, meta);
    },

    // reader_relevance.js: the stories an interest was learned from, each linking to the story in a new tab, with who
    // pressed what on it, and one pressed the other way marked as speaking against the interest.
    make_interest_evidence: function (stories) {
        return $.make('ul', { className: 'NB-relevance-evidence' }, _.map(stories, function (story) {
            var title = story.title || gettext('Untitled story');
            var link = /^https?:\/\//i.test(story.permalink || '') ? story.permalink : null;
            return $.make('li', { className: story.against ? 'NB-relevance-evidence-against' : '' }, _.compact([
                $.favicon_el(story.feed_id, { image_class: 'feed_favicon' }),
                $.make('span', { className: 'NB-relevance-evidence-story' }, _.compact([
                    link ? $.make('a', { className: 'NB-relevance-story-link', href: link, target: '_blank', rel: 'noopener noreferrer', dir: 'auto' }).text(title) :
                        $.make('span', { className: 'NB-relevance-story-link', dir: 'auto' }).text(title),
                    $.make('span', { className: 'NB-relevance-evidence-meta' }, _.compact([
                        $.make('span', { dir: 'auto' }).text(story.said),
                        story.against && $.make('span', { className: 'NB-relevance-tag NB-relevance-tag-quiet NB-relevance-tag-against' }, gettext('Against this interest'))
                    ]))
                ]))
            ]));
        }));
    },

    // reader_relevance.js: an interest's label and description changed in place, as typed until Save, which sends
    // only what changed (relevance_learned.js editor_edit). Enter saves too.
    make_interest_editor: function (row, draft, state) {
        var saving = state.pending && state.pending.interest_id == row.id && state.pending.action == 'edit' &&
            (state.pending.label !== undefined || state.pending.description !== undefined);
        var busy = !!state.pending;
        var field = function (title, input) {
            return $.make('label', { className: 'NB-relevance-editor-field' }, [$.make('span', title), input]);
        };
        return $.make('div', { className: 'NB-relevance-interest-editor' }, [
            field(gettext('Label'), $.make('input', { type: 'text', className: 'NB-relevance-input NB-relevance-interest-input', value: draft.label,
                maxlength: this.rules.LABEL_CHARS, autocomplete: 'off', dir: 'auto', readonly: saving, 'data-interest': row.id, 'data-field': 'label',
                'data-focus': 'interest:' + row.id + ':label' })),
            field(gettext('Description'), $.make('textarea', { className: 'NB-relevance-input NB-relevance-interest-input', value: draft.description,
                maxlength: this.rules.DESCRIPTION_CHARS, rows: 2, dir: 'auto', readonly: saving, 'data-interest': row.id, 'data-field': 'description',
                'data-focus': 'interest:' + row.id + ':description' })),
            $.make('div', { className: 'NB-relevance-editor-buttons' }, [
                $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green NB-relevance-interest-save', 'data-interest': row.id,
                    'aria-disabled': busy ? 'true' : 'false', 'aria-busy': saving ? 'true' : 'false', 'data-focus': 'interest:' + row.id + ':save' },
                saving ? gettext('Saving...') : gettext('Save')),
                $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey NB-relevance-interest-cancel', 'data-interest': row.id,
                    'aria-disabled': saving ? 'true' : 'false', 'data-focus': 'interest:' + row.id + ':cancel' }, gettext('Cancel'))
            ])
        ]);
    },

    // reader_relevance.js: "Add an interest in your own words": what is typed, kept as it is typed, with More or Less
    // and a strength, and Add. While the add waits for its answer, which asks for the neutral rewrite and can take a
    // few seconds, it says so. A refusal leaves what was typed in the field and says why under it.
    make_interest_add: function (list, state) {
        var key = this.interest_note_key(this.scope, null);
        var draft = state.add;
        var busy = !!state.pending;
        var adding = busy && state.pending.action == 'add';
        var title = gettext('Add an interest in your own words');
        return $.make('div', { className: 'NB-preference NB-relevance-interest NB-relevance-interest-add', 'data-row': key }, [
            $.make('div', { className: 'NB-preference-label' }, _.compact([
                $.make('div', { className: 'NB-preference-title' }, title),
                $.make('div', { className: 'NB-preference-sublabel' }, this.rules.add_hint(list.learning)),
                $.make('input', { type: 'text', className: 'NB-relevance-input NB-relevance-add-text', value: draft.text, maxlength: this.rules.DESCRIPTION_CHARS,
                    placeholder: gettext('For example: city council meetings'), 'aria-label': title, autocomplete: 'off', dir: 'auto', readonly: adding,
                    'data-focus': 'interest:add:text' }),
                this.make_note(key)
            ])),
            $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-relevance-interest-controls' }, [
                    $.make('div', { className: 'NB-relevance-interest-choices' }, [
                        this.make_interest_choice('NB-relevance-add-direction', gettext('More or Less'), this.direction_choices(), draft.direction, adding,
                            { 'data-focus': 'interest:add:direction' }),
                        this.make_interest_choice('NB-relevance-add-strength', gettext('Strength'), this.rules.strength_choices(), draft.strength, adding,
                            { 'data-focus': 'interest:add:strength' })
                    ]),
                    $.make('div', { className: 'NB-relevance-interest-actions' }, [
                        $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green NB-relevance-add-button',
                            'aria-disabled': busy ? 'true' : 'false', 'aria-busy': adding ? 'true' : 'false', 'data-focus': 'interest:add:button' },
                        adding ? gettext('Adding...') : gettext('Add'))
                    ])
                ])
            ])
        ]);
    },

    // reader_relevance.js: the removed interests, in a group of their own that stays closed until asked, each with
    // Restore.
    make_removed_interests: function (rows, state) {
        var open = !!state.removed_open;
        var html = [$.make('div', { className: 'NB-preference NB-relevance-more-rows' }, [
            $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-interests-removed-toggle', 'aria-expanded': open ? 'true' : 'false',
                'data-focus': 'interests:removed' }, this.rules.removed_toggle(rows.length, open))
        ])];
        if (open) html = html.concat(_.map(rows, function (row) { return this.make_removed_interest_row(row, state); }, this));
        return this.make_group(gettext('Removed'), html);
    },

    make_removed_interest_row: function (row, state) {
        var key = this.interest_note_key(this.scope, row.id);
        var view = this.rules.interest_view(row, NEWSBLUR.Globals.user_id, this.scope);
        return $.make('div', { className: 'NB-preference NB-relevance-interest NB-relevance-interest-off NB-relevance-interest-removed', 'data-row': key }, [
            $.make('div', { className: 'NB-preference-label' }, _.compact([
                $.make('div', { className: 'NB-preference-title NB-relevance-interest-title' }, [
                    $.make('span', { className: 'NB-relevance-interest-label', dir: 'auto' }).text(row.label)
                ]),
                $.make('div', { className: 'NB-preference-sublabel NB-relevance-interest-description', dir: 'auto' }).text(row.description),
                $.make('div', { className: 'NB-relevance-removed-text' }, view.note),
                this.make_interest_meta(row, view, false),
                this.make_note(key)
            ])),
            $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-relevance-row-controls' }, [
                    $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-clear NB-relevance-interest-restore', 'data-interest': row.id,
                        'aria-disabled': state.pending ? 'true' : 'false', 'data-focus': 'interest:' + row.id + ':remove' }, gettext('Restore'))
                ])
            ])
        ]);
    },

    // reader_relevance.js: a line about an edit of an interest the list no longer holds, at the top of the list.
    interest_orphan_notes: function (scope, rows) {
        var prefix = scope + ':interest:';
        var ids = _.pluck(rows, 'id');
        return _.compact(_.map(_.keys(this.notes), function (key) {
            if (key.indexOf(prefix) !== 0) return null;
            var interest_id = key.slice(prefix.length);
            if (interest_id == 'add' || _.contains(ids, interest_id)) return null;
            return $.make('div', { className: 'NB-preference NB-relevance-interests-line', 'data-row': key }, [this.make_note(key)]);
        }, this));
    },

    // reader_relevance.js: what relevance's AI work used this month, in credits (relevance_learned.js
    // interests_credits).
    make_interests_credits: function (credits) {
        var rows = _.map(credits.rows, function (row) {
            return $.make('div', { className: 'NB-preference NB-relevance-credits-row' }, [
                $.make('div', { className: 'NB-preference-label' }, [$.make('div', { className: 'NB-preference-title' }, row.title)]),
                $.make('div', { className: 'NB-preference-options' }, [$.make('span', { className: 'NB-relevance-credits-amount' }).text(row.amount)])
            ]);
        });
        if (credits.note) {
            rows.push($.make('div', { className: 'NB-preference NB-relevance-interests-line' }, [
                $.make('div', { className: 'NB-preference-sublabel' }, credits.note)
            ]));
        }
        return this.make_group(credits.title, rows);
    },

    // ===================
    // = Interest edits  =
    // ===================

    // reader_relevance.js: More or Less (direction) or a strength chosen on an interest, one request each.
    edit_interest_field: function (interest_id, field, value) {
        var row = this.interest_row(this.scope, interest_id);
        if (!row || row[field] == value) return;
        var edit = { action: 'edit', interest_id: interest_id };
        edit[field] = value;
        this.send_interest_edit(edit, this.scope);
    },

    // reader_relevance.js: Pause, Resume, Remove or Restore on an interest.
    change_interest: function (interest_id, action) {
        if (!this.interest_row(this.scope, interest_id)) return;
        this.send_interest_edit({ action: action, interest_id: interest_id }, this.scope);
    },

    open_interest_editor: function (interest_id) {
        var row = this.interest_row(this.scope, interest_id);
        if (!row || this.interest_state().pending) return;
        this.interest_state().editing[interest_id] = this.rules.new_editor_draft(row);
        this.render();
        var $input = $('.NB-relevance-interest-input[data-field="label"][data-interest="' + interest_id + '"]', this.$modal);
        if ($input.length) $input[0].focus({ preventScroll: true });
    },

    close_interest_editor: function (interest_id) {
        var state = this.interest_state();
        var pending = state.pending;
        if (pending && pending.interest_id == interest_id && (pending.label !== undefined || pending.description !== undefined)) return;
        delete state.editing[interest_id];
        this.clear_note(this.interest_note_key(this.scope, interest_id));
        this.render();
    },

    // reader_relevance.js: whenever the list takes a profile's interests as they are now (an edit's answer, an
    // interests_changed refusal, a page), each open editor's untouched fields follow them (relevance_learned.js
    // editor_followed).
    follow_interest_editors: function (scope) {
        var state = this.interest_state(scope);
        _.each(_.keys(state.editing), function (interest_id) {
            state.editing[interest_id] = this.rules.editor_followed(state.editing[interest_id], this.interest_row(scope, interest_id));
        }, this);
    },

    // reader_relevance.js: Save on an interest edited in place sends what the person changed from what it opened
    // with; with nothing changed it closes.
    save_interest_editor: function (interest_id) {
        var draft = this.interest_state().editing[interest_id];
        var row = this.interest_row(this.scope, interest_id);
        if (!draft || !row) return;
        var edit = this.rules.editor_edit(row, draft);
        if (!edit) {
            this.close_interest_editor(interest_id);
            return;
        }
        this.send_interest_edit(edit, this.scope);
    },

    // reader_relevance.js: Add with what is typed in the add field, More or Less and its strength. With nothing typed
    // it sends nothing and the field takes the keyboard.
    add_interest: function (scope) {
        scope = scope || this.scope;
        var edit = this.rules.add_edit(this.interest_state(scope).add);
        if (!edit) {
            var $field = $('.NB-relevance-add-text', this.$modal);
            if ($field.length) $field[0].focus({ preventScroll: true });
            return;
        }
        this.send_interest_edit(edit, scope);
    },

    // reader_relevance.js: Save again or Try again after an edit wasn't made: an add, or a label or description edited
    // in place whose editor is still open, sends what its fields hold now, and any other edit (More or Less, a
    // strength, Pause and the rest) is sent again as it was, each with the revision the list holds now.
    resend_interest: function (edit, scope) {
        var in_place = edit.label !== undefined || edit.description !== undefined;
        if (edit.action == 'add') {
            this.add_interest(scope);
        } else if (in_place && this.interest_state(scope).editing[edit.interest_id] && scope == this.scope) {
            this.save_interest_editor(edit.interest_id);
        } else {
            this.send_interest_edit(edit, scope);
        }
    },

    // reader_relevance.js: one edit of a profile's interests, on the presses' queue (assetmodel.js
    // save_relevance_interest), naming the revision the list was read with. It shows at once (relevance_learned.js
    // interest_shown) and the next waits for its answer. The answer is the profile's interests as they are now, which
    // the list takes: an added interest, or a description edited in place, says what became of what was typed, and
    // an edit in place closes. A refusal says the server's words where the edit was made and keeps what was typed:
    // interests_changed brings the interests as they are now, which the list takes, and offers Save again; an
    // interest no longer there asks for the list again. No answer offers Try again. An answer that comes after the
    // list was asked for again is set aside.
    send_interest_edit: function (edit, scope) {
        var state = this.interest_state(scope);
        var key = this.rules.list_key(this.rules.INTERESTS, scope);
        var list = this.lists[key];
        if (state.pending || !list || !list.loaded) return;
        var place = this.interest_note_key(scope, edit.interest_id);
        var before = _.pluck(list.rows, 'id');
        var sequence = list.sequence;
        state.pending = edit;
        this.clear_note(place);
        this.render();
        this.model.save_relevance_interest(this.rules.interest_request(edit, scope, list.revision), _.bind(function (answer) {
            state.pending = null;
            if (this.lists[key].sequence !== sequence) return this.render();
            this.lists[key] = this.rules.interests_taken(this.lists[key], answer);
            this.follow_interest_editors(scope);
            if (edit.action == 'add') {
                state.add = this.rules.new_add_draft();
                var added = this.rules.added_row(this.lists[key].rows, before, NEWSBLUR.Globals.user_id);
                if (added) {
                    this.show_note(this.interest_note_key(scope, added.id), { kind: 'saved', text: this.rules.added_note(added, edit.text), seconds: 12 });
                }
            } else if (edit.label !== undefined || edit.description !== undefined) {
                delete state.editing[edit.interest_id];
                var rewritten = edit.description !== undefined &&
                    this.rules.edited_note(this.interest_row(scope, edit.interest_id), edit.description);
                if (rewritten) this.show_note(place, { kind: 'saved', text: rewritten, seconds: 12 });
            }
            this.set_status('saved');
            this.render();
        }, this), _.bind(function (response) {
            state.pending = null;
            var failed = this.rules.interest_refusal(response);
            if (this.lists[key].sequence === sequence) {
                if (failed.takes) {
                    this.lists[key] = this.rules.interests_taken(this.lists[key], response);
                    this.follow_interest_editors(scope);
                } else if (failed.reload) {
                    this.load_list(this.rules.INTERESTS, false, scope);
                }
            }
            this.clear_note(place);
            this.notes[place] = { kind: 'failed', text: failed.text, action: failed.action ? 'interest' : null, action_title: failed.action_title,
                interest: { edit: edit, scope: scope } };
            this.render();
        }, this));
    },

    // ======================
    // = More and less tab  =
    // ======================

    make_votes_tab: function () {
        var list = this.list(this.rules.HISTORY);
        var waiting = this.make_waiting([list]);
        if (waiting) return [waiting];
        if (!list.rows.length && !list.has_more) return [this.make_restarted(list), this.make_empty(this.rules.empty_text('votes', this.scope))];
        var groups = this.rules.press_groups(list.rows, new Date());
        return [this.make_restarted(list)].concat(_.map(groups, function (group, i) {
            var rows = _.map(group.rows, function (row) { return this.make_press_row(row, list); }, this);
            if (i == groups.length - 1) rows.push(this.make_list_more(list, this.rules.HISTORY));
            return this.make_group(group.title, rows);
        }, this));
    },

    // reader_relevance.js: one press, with More like this and Less like this in the pressed look and Clear. Pressing
    // the other choice switches it in one request, pressing the chosen one clears it (relevance_press.js
    // next_value), and a cleared press stays listed until the dialog is opened again, so it can be pressed again.
    make_press_row: function (row, list) {
        var key = this.note_key(row);
        var cleared = !row.value;
        var who = this.scope == this.rules.TEAM ? this.rules.who_pressed(row, NEWSBLUR.Globals.user_id) : null;
        var buttons = NEWSBLUR.relevance_press.buttons(row.value || 0, false);
        return $.make('div', { className: 'NB-preference NB-relevance-vote-row' + (cleared ? ' NB-relevance-vote-cleared' : ''), 'data-row': key }, [
            $.make('div', { className: 'NB-preference-label' }, _.compact([
                this.make_story_title(row),
                this.make_row_meta(row, list, who),
                this.make_note(key)
            ])),
            $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-relevance-row-controls' }, [
                    $.make('ul', { className: 'segmented-control NB-relevance-segmented NB-relevance-press-choice' }, _.map(buttons, function (button) {
                        return $.make('li', {
                            className: 'NB-relevance-press NB-relevance-press-' + button.kind + (button.pressed ? ' NB-active' : ''),
                            role: 'button',
                            tabindex: '0',
                            'aria-pressed': button.pressed ? 'true' : 'false',
                            'aria-label': button.label,
                            'data-story': row.story_hash,
                            'data-value': button.value,
                            'data-focus': 'press:' + key + ':' + button.kind
                        }, [
                            $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-' + button.kind, 'aria-hidden': 'true' }),
                            $.make('span', button.title)
                        ]);
                    })),
                    $.make('button', {
                        type: 'button',
                        className: 'NB-relevance-link NB-relevance-clear NB-relevance-clear-press',
                        disabled: cleared,
                        'data-story': row.story_hash,
                        'data-focus': 'clear:' + key
                    }, cleared ? gettext('Cleared') : gettext('Clear'))
                ])
            ])
        ]);
    },

    // ========================
    // = What you taught tab  =
    // ========================

    make_taught_tab: function () {
        var team = this.scope == this.rules.TEAM;
        var presses_list = this.list(this.rules.press_list('taught', this.scope));
        var list = this.list(this.rules.CONTRIBUTIONS);
        var html = [this.make_readonly_note(team ?
            gettext('Teammates see your presses by name. Your reading counts only in the team\'s total, and nobody sees it as yours. A save or share you remove here stays saved or shared.') :
            gettext('Everything you taught relevance on your own folders. Remove anything and it stops counting. A save or share you remove here stays saved or shared.'))];
        var waiting = this.make_waiting([presses_list, list]);
        if (waiting) return html.concat([waiting]);
        html.push(this.make_restarted(list));

        var presses = this.rules.taught_presses(presses_list, NEWSBLUR.Globals.user_id, this.scope);
        var groups = this.rules.taught_groups(list.rows);
        if (!presses.rows.length && presses.complete && !list.rows.length && !list.has_more) {
            return html.concat([this.make_empty(this.rules.empty_text('taught', this.scope))]);
        }

        var press_rows = _.map(presses.rows, function (row) { return this.make_taught_press_row(row, presses_list); }, this);
        var link = this.rules.all_presses_link(presses);
        if (link) {
            press_rows.push($.make('div', { className: 'NB-preference NB-relevance-more-rows' }, [
                $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-all-presses' }, link)
            ]));
        } else if (!presses.rows.length) {
            press_rows.push($.make('div', { className: 'NB-preference NB-relevance-more-rows NB-relevance-none' }, gettext('No presses yet.')));
        }
        html.push(this.make_group(team ? gettext('Your presses') : gettext('Presses'), press_rows));

        var sections = _.compact([
            groups.saves.length && [team ? gettext('Your saves and shares on team folders') : gettext('Saves and shares'), groups.saves],
            groups.opened.length && [team ? gettext('Stories you opened on team folders') : gettext('Stories you opened'), groups.opened]
        ]);
        _.each(sections, function (section, i) {
            var rows = _.map(section[1], function (row) { return this.make_contribution_row(row, list); }, this);
            if (i == sections.length - 1) rows.push(this.make_list_more(list, this.rules.CONTRIBUTIONS));
            html.push(this.make_group(section[0], rows));
        }, this);
        if (!sections.length) html.push(this.make_list_more(list, this.rules.CONTRIBUTIONS));
        return html;
    },

    // reader_relevance.js: a removed press or contribution keeps its place, faded, saying it no longer teaches
    // relevance, with Undo.
    make_removed_row: function (row, list, undo_class) {
        var key = this.note_key(row);
        return $.make('div', { className: 'NB-preference NB-relevance-vote-row NB-relevance-vote-cleared NB-relevance-removed', 'data-row': key }, [
            $.make('div', { className: 'NB-preference-label' }, _.compact([
                this.make_story_title(row),
                this.make_row_meta(row, list),
                $.make('div', { className: 'NB-relevance-removed-text' }, gettext('Removed. It no longer teaches relevance.')),
                this.make_note(key)
            ])),
            $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-relevance-row-controls' }, [
                    $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-clear ' + undo_class, 'data-key': row.key, 'data-focus': 'remove:' + key }, gettext('Undo'))
                ])
            ])
        ]);
    },

    make_taught_row: function (row, list, tag, remove_class) {
        var key = this.note_key(row);
        return $.make('div', { className: 'NB-preference NB-relevance-vote-row', 'data-row': key }, [
            $.make('div', { className: 'NB-preference-label' }, _.compact([
                this.make_story_title(row),
                this.make_row_meta(row, list),
                this.make_note(key)
            ])),
            $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', { className: 'NB-relevance-row-controls' }, [
                    tag,
                    $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-clear ' + remove_class, 'data-key': row.key, 'data-focus': 'remove:' + key }, gettext('Remove'))
                ])
            ])
        ]);
    },

    // reader_relevance.js: one of the person's own presses. Remove clears it, and Undo presses it again.
    make_taught_press_row: function (row, list) {
        if (!row.value) return this.make_removed_row(row, list, 'NB-relevance-restore-press');
        var button = NEWSBLUR.relevance_press.button(row.value, row.value, false);
        return this.make_taught_row(row, list, $.make('span', { className: 'NB-relevance-vote-tag' }, [
            $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-' + button.kind, 'aria-hidden': 'true' }),
            $.make('span', button.title)
        ]), 'NB-relevance-remove-press');
    },

    // reader_relevance.js: a save, share or opened story. Remove leaves it out of what relevance learns, and Undo
    // puts it back; the save or share itself stays.
    make_contribution_row: function (row, list) {
        if (row.excluded) return this.make_removed_row(row, list, 'NB-relevance-restore');
        return this.make_taught_row(row, list, $.make('span', { className: 'NB-relevance-tag NB-relevance-tag-quiet' }, this.rules.contribution_label(row)),
            'NB-relevance-remove');
    },

    // ==============
    // = The header =
    // ==============

    // reader_relevance.js: what the profile shown has learned from, or that it has nothing to go on yet, under the
    // Team and Yours switch on every tab (relevance_learned.js header). On the team's it holds the team's totals,
    // the one place that says them: one sentence from one answer, the profile's. A profile that learned nothing
    // waits for its interests (load_profile_once), since one that counts ranks stories and the header then has
    // nothing to say, unless it was reset or is rebuilding. Interests that didn't load leave the header as it was.
    make_header: function () {
        var profile = this.profile(this.scope);
        var interests = this.list(this.rules.INTERESTS, this.scope);
        var ranked_by_interests = this.rules.interests_rank(interests);
        var learned = profile.loaded && profile.answer && profile.answer.exists && profile.answer.learned;
        if (!profile.loaded || (!learned && ranked_by_interests === null && interests.loading)) {
            if (!profile.loaded && profile.error) {
                return $.make('div', { className: 'NB-relevance-summary NB-relevance-summary-error', role: 'alert' }, _.compact([
                    $.make('div', { className: 'NB-relevance-error', dir: 'auto' }).text(profile.error),
                    profile.retry && this.make_button('NB-relevance-summary-retry', gettext('Try again')).attr('data-focus', 'header:retry')
                ]));
            }
            return $.make('div', { className: 'NB-relevance-summary NB-relevance-summary-loading', role: 'status', 'aria-label': gettext('Loading...') }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]);
        }
        var header = this.rules.header(profile, this.scope, this.language(), new Date(), ranked_by_interests);
        if (!header.title && !header.meta.length && !header.status) return null;
        return $.make('div', { className: 'NB-preference-group NB-relevance-summary' + (header.nothing ? ' NB-relevance-summary-nothing' : '') }, [
            $.make('div', { className: 'NB-preference-group-rows' }, [
                $.make('div', { className: 'NB-preference NB-relevance-summary-row' }, [
                    $.make('div', { className: 'NB-preference-label' }, _.compact([
                        $.make('div', { className: 'NB-preference-title', dir: 'auto' }).text(header.title),
                        header.text && $.make('div', { className: 'NB-preference-sublabel', dir: 'auto' }).text(header.text),
                        header.people && $.make('div', { className: 'NB-preference-sublabel', dir: 'auto' }).text(header.people),
                        header.meta.length && $.make('div', { className: 'NB-preference-sublabel NB-relevance-row-meta NB-relevance-summary-meta' },
                            _.flatten(_.map(header.meta, function (part, i) {
                                return _.compact([
                                    i && $.make('span', { className: 'NB-relevance-row-dot', 'aria-hidden': 'true' }, '\u00b7'),
                                    $.make('span', { dir: 'auto' }).text(part)
                                ]);
                            }))),
                        header.status && $.make('div', { className: 'NB-relevance-summary-status NB-relevance-summary-' + header.status.kind, role: 'status' }, [
                            header.status.kind == 'rebuilding' ?
                                $.make('span', { className: 'NB-relevance-ranking-spinner', 'aria-hidden': 'true' }) :
                                $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-warning', 'aria-hidden': 'true' }),
                            $.make('span', { dir: 'auto' }).text(header.status.text)
                        ])
                    ]))
                ])
            ])
        ]);
    },

    // reader_relevance.js: what the header knows of a profile, made the first time it is asked for.
    profile: function (scope) {
        if (!this.profiles[scope]) this.profiles[scope] = this.rules.new_profile();
        return this.profiles[scope];
    },

    // reader_relevance.js: the header of a profile is asked once, when the profile is first shown, whichever tab is
    // open, and the tabs share it. So are its interests, which the header needs (make_header) and the Interests tab
    // shows.
    load_profile_once: function (scope) {
        var profile = this.profile(scope);
        if (!profile.loaded && !profile.loading && !profile.error) this.load_profile(scope);
        var interests = this.list(this.rules.INTERESTS, scope);
        if (!interests.loaded && !interests.loading && !interests.error) this.load_list(this.rules.INTERESTS, false, scope);
    },

    // reader_relevance.js: asks a profile's header (apps/relevance/views.py profile), once as it is first shown, again
    // after Try again, and again after a change that moves its counts. An answer that comes after a later request was
    // made is set aside. A header that was drawn stays drawn while it is asked again.
    load_profile: function (scope) {
        var profile = this.rules.profile_started(this.profile(scope));
        this.profiles[scope] = profile;
        var sequence = profile.sequence;
        this.render();
        this.model.fetch_relevance_profile({ scope: scope }, _.bind(function (answer) {
            if (this.profiles[scope].sequence !== sequence) return;
            this.profiles[scope] = this.rules.profile_loaded(this.profiles[scope], answer);
            this.render();
        }, this), _.bind(function (response) {
            if (this.profiles[scope].sequence !== sequence) return;
            this.profiles[scope] = this.rules.profile_failed(this.profiles[scope], response);
            this.render();
        }, this));
    },

    // =============
    // = Sites tab =
    // =============

    // reader_relevance.js: what the profile's reading habits rank up and down, read only (apps/relevance/habits.py),
    // a page at a time as the other tabs page.
    make_sites_tab: function () {
        var list = this.list(this.rules.SITES);
        var html = [this.make_readonly_note(this.rules.sites_note(this.scope))];
        var waiting = this.make_waiting([list]);
        if (waiting) return html.concat([waiting]);
        html.push(this.make_restarted(list));
        if (!list.rows.length && !list.has_more) return html.concat([this.make_empty(this.rules.empty_text('sites', this.scope))]);

        var groups = this.rules.site_rows(list, _.bind(this.site_title, this), this.language());
        var sections = _.compact([
            groups.up.length && [gettext('Ranked up'), groups.up],
            groups.down.length && [gettext('Ranked down'), groups.down]
        ]);
        _.each(sections, function (section, i) {
            var rows = _.map(section[1], function (row) { return this.make_site_row(row); }, this);
            if (i == sections.length - 1) rows.push(this.make_list_more(list, this.rules.SITES));
            html.push(this.make_group(section[0], rows));
        }, this);
        if (!sections.length) html.push(this.make_list_more(list, this.rules.SITES));
        return html;
    },

    // reader_relevance.js: a site's name in the reader's feed list, before the one the answer gives.
    site_title: function (feed_id) {
        var feed = this.model.get_feed(feed_id);
        return feed ? NEWSBLUR.text_utils.decode_entities(feed.get('feed_title') || '') : '';
    },

    // reader_relevance.js: one site, its icon and name, the habits behind its place, and a bar as long as its pull,
    // in the link blue when its habits rank it up. A site the person no longer follows says so.
    make_site_row: function (row) {
        var label = row.up ? gettext('Ranks its stories up') : gettext('Ranks its stories down');
        return $.make('div', { className: 'NB-preference NB-relevance-site-row', 'data-row': this.scope + ':site:' + row.key }, [
            $.make('div', { className: 'NB-preference-label' }, [
                $.make('div', { className: 'NB-preference-title NB-relevance-vote-title' }, _.compact([
                    $.favicon_el(row.feed_id, { image_class: 'feed_favicon' }),
                    $.make('span', { className: 'NB-relevance-site-title', dir: 'auto' }).text(row.title)
                ])),
                $.make('div', { className: 'NB-preference-sublabel NB-relevance-row-meta' }, _.compact([
                    row.facts && $.make('span', { dir: 'auto' }).text(row.facts),
                    !this.model.get_feed(row.feed_id) && $.make('span', { className: 'NB-relevance-tag NB-relevance-tag-quiet NB-relevance-tag-gone' },
                        gettext('No longer in your feeds'))
                ]))
            ]),
            $.make('div', { className: 'NB-preference-options' }, [
                $.make('div', {
                    className: 'NB-relevance-site-meter NB-relevance-site-meter-' + (row.up ? 'up' : 'down'),
                    role: 'img',
                    'aria-label': label,
                    title: label
                }, [
                    $.make('span').css('width', row.width + '%')
                ])
            ])
        ]);
    },

    // =========
    // = Reset =
    // =========

    reset_state: function (scope) {
        if (!this.resets[scope]) this.resets[scope] = { asking: false, word: '', busy: false, error: null, done: null };
        return this.resets[scope];
    },

    // reader_relevance.js: Reset, at the bottom of every tab for the profile shown, as the prototype has it. It asks in
    // place what will be forgotten and what kept, with how many presses the header counted, and on the team's that
    // the reset is everyone's and the team's Activity names who did it, and it needs the word typed. While the server
    // answers, which can take a few seconds, it says so and can't be pressed again; the rest of the dialog stays
    // usable. Anyone the server lets reset sees it, and a refusal says the server's reason. A profile that doesn't
    // exist yet has nothing to reset.
    make_footer: function () {
        var profile = this.profile(this.scope);
        if (profile.loaded && profile.answer && profile.answer.exists === false) return null;
        var state = this.reset_state(this.scope);
        var team = this.scope == this.rules.TEAM;
        if (!state.asking) {
            return $.make('div', { className: 'NB-relevance-footer' }, [
                $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-reset', 'data-focus': 'reset' }, [
                    $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-undo', 'aria-hidden': 'true' }),
                    $.make('span', team ? gettext("Reset the team's relevance") : gettext('Reset relevance'))
                ]),
                state.done ? $.make('span', { className: 'NB-relevance-footer-note NB-relevance-footer-done', role: 'status', dir: 'auto' }).text(state.done) :
                    $.make('span', { className: 'NB-relevance-footer-note' }, gettext('Resetting forgets presses and what relevance learned, never training.'))
            ]);
        }
        var presses = profile.loaded && profile.answer && profile.answer.exists ?
            Math.max(0, (profile.answer.presses || 0) + (profile.press_delta || 0)) : null;
        var question = this.rules.reset_question(this.scope, presses, this.team_name || (profile.answer && profile.answer.team_name), this.language());
        return $.make('div', { className: 'NB-relevance-footer NB-relevance-footer-confirm' + (state.busy ? ' NB-relevance-busy' : ''), role: 'group',
            'aria-label': question.question }, [
            $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-warning', 'aria-hidden': 'true' }),
            $.make('div', { className: 'NB-relevance-reset-ask' }, _.compact([
                $.make('div', { className: 'NB-relevance-reset-question', dir: 'auto' }).text(question.question),
                $.make('div', { className: 'NB-relevance-reset-text', dir: 'auto' }).text(_.compact([question.forgets, question.interests, question.keeps, question.activity]).join(' ')),
                $.make('label', { className: 'NB-relevance-reset-field' }, [
                    $.make('span').text(this.rules.reset_prompt()),
                    $.make('input', {
                        type: 'text',
                        className: 'NB-relevance-reset-word',
                        value: state.word,
                        readonly: state.busy,
                        autocomplete: 'off',
                        autocapitalize: 'off',
                        spellcheck: 'false',
                        dir: 'ltr',
                        'data-focus': 'reset:word'
                    })
                ]),
                state.error && $.make('div', { className: 'NB-relevance-error', role: 'alert', dir: 'auto' }).text(state.error)
            ])),
            $.make('div', { className: 'NB-relevance-reset-buttons' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-red NB-relevance-reset-confirm',
                    'aria-disabled': state.busy ? 'true' : 'false',
                    'aria-busy': state.busy ? 'true' : 'false',
                    'data-focus': 'reset:confirm'
                }, state.busy ? gettext('Resetting...') : gettext('Reset')),
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-grey NB-relevance-reset-cancel',
                    'aria-disabled': state.busy ? 'true' : 'false',
                    'data-focus': 'reset:cancel'
                }, gettext('Cancel'))
            ])
        ]);
    },

    ask_reset: function () {
        var state = this.reset_state(this.scope);
        _.extend(state, { asking: true, word: '', error: null, done: null });
        this.render();
        this.fit_footer();
        var $word = $('.NB-relevance-reset-word', this.$modal);
        if ($word.length) $word[0].focus({ preventScroll: true });
    },

    cancel_reset: function () {
        var state = this.reset_state(this.scope);
        if (state.busy) return;
        _.extend(state, { asking: false, word: '', error: null });
        this.render();
        this.fit_footer();
    },

    // reader_relevance.js: the open tab gives the footer the room its question takes, and takes it back after: it
    // goes back to its own height and is shortened by however much the dialog then overflows its window, at once
    // (settings_dialog.js resize_modal shortens it a few pixels a call).
    fit_footer: function () {
        if (this.closed || !this.$modal) return;
        var $tab = $('.NB-tab.NB-active', this.$modal);
        var $container = this.$modal.closest('.simplemodal-container');
        if (!$tab.length || !$container.length) return;
        $tab.css('height', '');
        var over = this.$modal.height() - ($container.height() - 24);
        if (over > 0) $tab.height(Math.max(120, $tab.height() - over));
    },

    // reader_relevance.js: Reset with the word as typed. A word that isn't the one, by the server's own rule
    // (relevance_learned.js reset_matches), is said under the field and nothing is sent: the server would only refuse
    // it, after a wait. Once the server has reset the profile, its header and every tab's lists are asked again
    // (reset_profile_done).
    confirm_reset: function () {
        var scope = this.scope;
        var state = this.reset_state(scope);
        if (state.busy) return;
        var $word = $('.NB-relevance-reset-word', this.$modal);
        if ($word.length) state.word = $word.val();
        if (!this.rules.reset_matches(state.word)) {
            state.error = this.rules.reset_mistyped();
            this.render();
            this.fit_footer();
            return;
        }
        _.extend(state, { busy: true, error: null });
        this.render();
        this.model.reset_relevance(this.rules.reset_request(scope, state.word), _.bind(function () {
            _.extend(state, { busy: false, asking: false, word: '', error: null, done: this.rules.reset_done(scope) });
            this.set_status('saved');
            this.reset_profile_done(scope);
        }, this), _.bind(function (response) {
            _.extend(state, { busy: false, error: this.rules.reset_failed(response).text });
            this.render();
            this.fit_footer();
        }, this));
    },

    // reader_relevance.js: a reset profile starts again from nothing: its lists are asked again from the top (each
    // tab's once, when it is shown), with any page still on its way set aside, its header and interests are asked
    // again, and the reader's loaded stories ranked by it show no press. The lists behind the dialog that it ranked
    // hear relevance:ranked on the socket and offer Sort again (common/relevance_order.js heard_ranked).
    reset_profile_done: function (scope) {
        _.each(this.rules.reset_lists(scope), function (key) {
            var old = this.lists[key];
            this.lists[key] = _.extend(this.rules.new_list(), { sequence: old ? old.sequence + 1 : 0 });
        }, this);
        _.each(_.keys(this.contribution_states), function (key) {
            if (this.contribution_states[key].scope == scope) delete this.contribution_states[key];
        }, this);
        _.each(_.keys(this.press_records), function (key) {
            if (this.press_records[key].scope == scope) delete this.press_records[key];
        }, this);
        _.each(_.keys(this.notes), function (key) {
            if (key.indexOf(scope + ':') === 0) this.clear_note(key);
        }, this);
        // reader_relevance.js: the interests being edited in place are gone with the rest; what is typed in the add
        // field stays, to be added to the profile as it is now.
        _.extend(this.interest_state(scope), { editing: {}, evidence: {}, removed_open: false });
        this.forget_loaded_presses(scope);
        this.load_profile(scope);
        this.load_list(this.rules.INTERESTS, false, scope);
        if (scope == this.scope) this.load_tab();
        this.render();
        this.fit_footer();
    },

    forget_loaded_presses: function (scope) {
        var reader = NEWSBLUR.reader;
        if (!reader || !reader.relevance_story_lists || !reader.show_relevance_vote) return;
        var hashes = [];
        _.each(reader.relevance_story_lists(), function (stories) {
            stories.each(function (story) {
                if (!story.get('relevance_vote')) return;
                if (this.rules.shows_on_loaded_story(scope, this.model.is_team_site(story.get('story_feed_id')))) hashes.push(story.get('story_hash'));
            }, this);
        }, this);
        _.each(_.uniq(hashes), function (story_hash) { reader.show_relevance_vote(story_hash, 0); });
    },

    // ===========
    // = Loading =
    // ===========

    // reader_relevance.js: the lists the open tab needs for the profile shown, each read once, then a page at a time.
    load_tab: function () {
        _.each(this.rules.tab_lists(this.active_tab, this.scope), function (kind) {
            var list = this.list(kind);
            if (!list.loaded && !list.loading && !list.error) this.load_list(kind, false, this.scope);
        }, this);
    },

    // reader_relevance.js: one page of a list, the first or (more) the next. An answer is kept only by the list it
    // was asked for, and only while it is that list's latest request, so a page that arrives after the person
    // switched profiles, or after the list started again, is set aside. Its rows then show what the dialog's own
    // presses and changes left them as (apply_states).
    load_list: function (kind, more, scope) {
        var key = this.rules.list_key(kind, scope);
        var list = this.rules.page_started(this.list(kind, scope), more);
        this.lists[key] = list;
        var sequence = list.sequence;
        var fetch = kind == this.rules.CONTRIBUTIONS ? 'fetch_relevance_contributions' :
            kind == this.rules.SITES ? 'fetch_relevance_sites' :
                kind == this.rules.INTERESTS ? 'fetch_relevance_interests' : 'fetch_relevance_history';
        this.render();
        this.model[fetch](this.rules.page_params(list, scope, more, kind), _.bind(function (answer) {
            if (this.lists[key].sequence !== sequence) return;
            this.lists[key] = this.rules.page_loaded(this.lists[key], kind, answer);
            if (kind == this.rules.INTERESTS) this.follow_interest_editors(scope);
            this.apply_states(scope, kind, sequence);
            this.render();
        }, this), _.bind(function (response) {
            if (this.lists[key].sequence !== sequence) return;
            this.lists[key] = this.rules.page_failed(this.lists[key], response);
            if (this.lists[key].reload) {
                this.load_list(kind, false, scope);
                return;
            }
            this.render();
        }, this));
    },

    // reader_relevance.js: Try again after a tab's first page didn't come.
    retry_tab: function () {
        _.each(this.rules.tab_lists(this.active_tab, this.scope), function (kind) {
            var list = this.list(kind);
            if (!list.loaded && !list.loading) this.load_list(kind, false, this.scope);
        }, this);
    },

    switch_to_tab: function (name) {
        if (name == this.active_tab || !_.find(this.rules.tabs(), function (tab) { return tab.name == name; })) return;
        this.active_tab = name;
        this.scroll_to = 0;
        this.render();
        this.load_tab();
        this.resize_modal();
    },

    switch_scope: function (scope) {
        if (scope == this.scope || (scope == this.rules.TEAM && !this.team_name)) return;
        this.scope = scope;
        this.scroll_to = 0;
        this.render();
        this.load_profile_once(scope);
        this.load_tab();
    },

    // ===========
    // = Presses =
    // ===========

    // reader_relevance.js: a story's rows in a profile's press lists: More and less's, and on the team's profile the
    // person's own (relevance_learned.js MINE), which can both list it, or in one of them (only).
    press_rows: function (scope, story_hash, only) {
        var rows = [];
        _.each(only ? [only] : [this.rules.HISTORY, this.rules.MINE], function (kind) {
            var list = this.lists[this.rules.list_key(kind, scope)];
            var row = list && _.find(list.rows, function (each) { return each.story_hash == story_hash; });
            if (row) rows.push(row);
        }, this);
        return rows;
    },

    press_row: function (scope, story_hash) {
        return this.press_rows(scope, story_hash)[0];
    },

    // reader_relevance.js: the store of presses still being made (common/relevance_press.js PressStore), which the
    // dialog shares with the reader's story rows (reader.js relevance_press_store), so a press made here and one made
    // on a row of the same story and profile decide for each other: whichever was made last.
    press_store: function () {
        if (NEWSBLUR.reader && NEWSBLUR.reader.relevance_press_store) return NEWSBLUR.reader.relevance_press_store();
        if (!this.own_press_store) this.own_press_store = new NEWSBLUR.relevance_press.PressStore();
        return this.own_press_store;
    },

    // reader_relevance.js: the profile and story a store entry is kept under (scope:story_hash).
    entry_place: function (entry) {
        var colon = entry.key.indexOf(':');
        return { scope: entry.key.slice(0, colon), story_hash: entry.key.slice(colon + 1) };
    },

    // reader_relevance.js: More like this (1) or Less like this (-1) from a row of the list shown, or 0 to clear it.
    press_from_list: function (story_hash, pressed) {
        var row = this.press_row(this.scope, story_hash);
        if (!row) return;
        var after = pressed ? NEWSBLUR.relevance_press.next_value(row.value || 0, pressed) : 0;
        if (after == (row.value || 0)) return;
        this.send_press({ story_hash: story_hash, before: row.value || 0, after: after, scope: this.scope, from: this.active_tab });
    },

    // reader_relevance.js: Remove on one of the person's own presses in What you taught clears it, and Undo presses
    // it again as it was.
    remove_press: function (story_hash, restore) {
        var row = this.press_row(this.scope, story_hash);
        if (!row) return;
        if (restore && !row.value) {
            this.send_press({ story_hash: story_hash, before: 0, after: row.last_value, scope: this.scope, from: 'taught' });
        } else if (!restore && row.value) {
            this.send_press({ story_hash: story_hash, before: row.value, after: 0, scope: this.scope, from: 'taught' });
        }
    },

    // reader_relevance.js: a press shows at once, in the list and on the reader's copies of the story, and goes out
    // on the presses' own queue in the profile of the list it was made in (relevance_press.js press_request). Every
    // answer that saves tells the store what the server now holds (press_saved). The answer to the latest press of a
    // story decides what the row says: in More and less a saved one says what it did with Undo, and a refused or
    // failed one puts the row and the reader's copies back to what the server last confirmed, however many presses
    // were made on the story meanwhile, here or on its row, and says why.
    send_press: function (press) {
        var press_rules = NEWSBLUR.relevance_press;
        var key = press.scope + ':' + press.story_hash;
        var row = this.press_row(press.scope, press.story_hash);
        if (!row) return;
        var store = this.press_store();
        var entry = store.send(key, press, _.bind(function () { return this.rules.confirmed_press(row); }, this));
        // reader_relevance.js: a press of the story's row may have started the entry, knowing only its value; the row
        // says who made the press the server holds and when, and whether it became the person's own here.
        _.defaults(entry.confirmed, this.rules.confirmed_press(row));
        if (entry.taken === undefined) entry.taken = row.taken || 0;
        this.draw_press(entry);
        this.show_on_reader(press, press.after, NEWSBLUR.Globals.username);
        this.clear_note(key);
        this.render();
        this.model.save_relevance_press(press_rules.press_request(press), _.bind(function (answer) {
            var latest = this.press_saved(entry, press, answer);
            this.record_press(entry);
            if (latest) {
                this.set_status('saved');
                // reader_relevance.js: the reader's copies show what the server holds now, the person's press.
                this.show_on_reader(press, entry.confirmed.value, entry.confirmed.username);
                if (press.from == 'votes') this.show_note(key, press_rules.saved_toast(press, answer, false), { press: press, answer: answer });
            }
            this.draw_press(entry);
            this.render();
        }, this), _.bind(function (response) {
            var value = store.failed(entry, press);
            if (value === null) return;
            this.draw_press(entry);
            this.show_on_reader(press, value, entry.confirmed.username);
            this.show_note(key, press_rules.failed_toast(response), { press: press });
            this.render();
        }, this));
    },

    // reader_relevance.js: a saved press is what the server holds now (relevance_press.js held_after_saved): a More
    // or Less on the team's profile is the person's own from then on, even where a teammate made the press before.
    // The counts move with it: the person's own presses the lists keep (own_delta) and every press on the profile,
    // which the header counts (press_delta). Returns whether the press is still the story's latest.
    press_saved: function (entry, press, answer) {
        var viewer = { user_id: NEWSBLUR.Globals.user_id, username: NEWSBLUR.Globals.username };
        var before = entry.confirmed;
        var latest = this.press_store().saved(entry, press,
            NEWSBLUR.relevance_press.held_after_saved(before, press, answer, viewer, new Date()));
        var after = entry.confirmed;
        if (after === before) return latest;
        var scope = this.entry_place(entry).scope;
        var changes = this.rules.press_changes(before, after, viewer.user_id);
        if (scope == this.rules.TEAM && before.user_id != viewer.user_id && after.user_id == viewer.user_id) {
            this.taken_count += 1;
            entry.taken = this.taken_count;
        }
        _.each([this.rules.HISTORY, this.rules.MINE, this.rules.CONTRIBUTIONS], function (kind) {
            var list = this.lists[this.rules.list_key(kind, scope)];
            if (!list) return;
            list.own_delta = (list.own_delta || 0) + changes.own;
        }, this);
        if (this.profiles[scope]) this.profiles[scope].press_delta = (this.profiles[scope].press_delta || 0) + changes.standing;
        return latest;
    },

    // reader_relevance.js: what the server confirmed of a press once its answer came, kept for each press list of the
    // profile with the answer's stamp (page_stamp), so a page of that list asked before the answer shows it
    // (apply_states). The entry kept is what the store's entry was once answered: nothing waits in it.
    record_press: function (entry) {
        var place = this.entry_place(entry);
        var kept = { key: entry.key, confirmed: _.clone(entry.confirmed), pending: null, taken: entry.taken };
        _.each([this.rules.HISTORY, this.rules.MINE], function (kind) {
            var key = this.rules.list_key(kind, place.scope);
            if (!this.lists[key]) return;
            this.press_records[key + ':' + place.story_hash] = { scope: place.scope, kind: kind, entry: kept,
                stamp: this.page_stamp(kind, place.scope) };
        }, this);
    },

    // reader_relevance.js: a story's rows show its latest press while it waits, or else what the server confirmed,
    // with who made the press the server holds and when, in every press list of the profile or in one (kind). A
    // teammate's press the person made theirs joins their own presses in What you taught at once, also when that
    // list was loaded before.
    draw_press: function (entry, kind) {
        var place = this.entry_place(entry);
        var shown = this.press_store().shown(entry);
        var rows = this.press_rows(place.scope, place.story_hash, kind);
        var mine = this.lists[this.rules.list_key(this.rules.MINE, place.scope)];
        var source = rows[0] || this.press_row(place.scope, place.story_hash);
        if (entry.taken && source && (!kind || kind == this.rules.MINE) && mine && mine.loaded &&
            !_.find(mine.rows, function (row) { return row.story_hash == place.story_hash; })) {
            var row = _.clone(source);
            mine.rows = [row].concat(mine.rows);
            rows.push(row);
        }
        _.each(rows, function (row) {
            row.value = shown;
            if (shown) row.last_value = shown;
            if (entry.confirmed.user_id !== undefined) {
                row.user_id = entry.confirmed.user_id;
                row.username = entry.confirmed.username;
                row.date = entry.confirmed.date;
            }
            if (entry.taken !== undefined) row.taken = entry.taken;
        });
    },

    // reader_relevance.js: a press made on a story's row while the dialog is open (reader.js relevance_press_drawn)
    // shows on the dialog's rows of the story too.
    press_shown: function (entry) {
        this.draw_press(entry);
        this.render();
    },

    // reader_relevance.js: the stamp a write's answer gets: how many pages of the list (kind) on the profile had been
    // asked by then. A list's sequence counts its page requests and only grows, also through a reset (reset_profile_done),
    // so a page whose own number is at or below the stamp was asked before the answer and is older than the write.
    page_stamp: function (kind, scope) {
        var list = this.lists[this.rules.list_key(kind, scope)];
        return list ? list.sequence : 0;
    },

    // reader_relevance.js: a page of a list (kind), asked as request number sequence, shows the presses and changes
    // made in the dialog as the dialog knows them:
    // - a press or a contribution with a request out shows the person's latest choice;
    // - one whose answer came after the page was asked (the page's number at or below the answer's stamp) shows what
    //   the answer confirmed, which stays known for the next page;
    // - one whose answer came before the page was asked shows what the page says, which is newer, and the dialog
    //   forgets what it knew of it.
    apply_states: function (scope, kind, sequence) {
        var store = this.press_store();
        _.each(store.entries, function (entry) {
            if (this.entry_place(entry).scope == scope) this.draw_press(entry);
        }, this);
        _.each(_.keys(this.press_records), function (key) {
            var record = this.press_records[key];
            if (record.scope != scope || record.kind != kind || store.entries[record.entry.key]) return;
            if (sequence <= record.stamp) this.draw_press(record.entry, kind);
            else delete this.press_records[key];
        }, this);
        if (kind != this.rules.CONTRIBUTIONS) return;
        _.each(_.keys(this.contribution_states), function (key) {
            var state = this.contribution_states[key];
            if (state.scope != scope) return;
            if (state.waiting || (state.stamp !== undefined && sequence <= state.stamp)) this.draw_contribution(state);
            else delete this.contribution_states[key];
        }, this);
    },

    // reader_relevance.js: the reader's loaded copies of the story show a press made here when its profile ranks
    // the story's site for the person (relevance_learned.js shows_on_loaded_story), with who made it (username).
    show_on_reader: function (press, value, username) {
        var reader = NEWSBLUR.reader;
        if (!reader || !reader.show_relevance_vote) return;
        var feed_id = parseInt(press.story_hash.split(':')[0], 10);
        if (!this.rules.shows_on_loaded_story(press.scope, this.model.is_team_site(feed_id))) return;
        reader.show_relevance_vote(press.story_hash, value, username);
    },

    // reader_relevance.js: a press, switch or clear on a team story heard live (reader.js heard_relevance_vote)
    // shows on the team's rows of the story at once: its value, and for a More or Less who made it and when. A More
    // or Less of a story the team's More and less tab doesn't list yet comes in with that tab's first page, asked
    // again; a clear of one it doesn't list changes nothing.
    press_heard: function (heard) {
        var scope = this.rules.TEAM;
        var rows = this.press_rows(scope, heard.story_hash);
        _.each(rows, function (row) {
            row.value = heard.value;
            if (!heard.value) return;
            row.last_value = heard.value;
            row.user_id = heard.user_id;
            row.username = heard.username;
            row.date = heard.date;
        });
        // reader_relevance.js: what the server holds now is the teammate's press, also for a page asked before it.
        _.each(this.press_records, function (record) {
            if (record.scope != scope || this.entry_place(record.entry).story_hash != heard.story_hash) return;
            var confirmed = record.entry.confirmed;
            record.entry = _.extend({}, record.entry, { confirmed: heard.value ?
                { value: heard.value, user_id: heard.user_id, username: heard.username, date: heard.date } :
                _.extend({}, confirmed, { value: 0 }) });
        }, this);
        var history = this.lists[this.rules.list_key(this.rules.HISTORY, scope)];
        if (!rows.length && heard.value && history && history.loaded && !history.loading) {
            this.load_list(this.rules.HISTORY, false, scope);
            return;
        }
        this.render();
    },

    // =================
    // = Contributions =
    // =================

    contribution_row: function (scope, row_key) {
        return _.find(this.list(this.rules.CONTRIBUTIONS, scope).rows, function (row) { return row.key == row_key; });
    },

    // reader_relevance.js: Remove (restore false) or Undo (restore true) on one of the person's own contributions.
    // The row shows the latest choice at once. One request per contribution is out at a time, so the server takes
    // them in the order they were made: a choice made while one waits goes once its answer comes, and only when it
    // differs from what the server then holds (send_contribution).
    change_contribution: function (row_key, restore, scope) {
        var row = this.contribution_row(scope, row_key);
        if (!row || row.excluded == !restore) return;
        var key = scope + ':' + row_key;
        if (!this.contribution_states[key]) {
            this.contribution_states[key] = { scope: scope, row_key: row_key, story_hash: row.story_hash, kind: row.kind,
                confirmed: !!row.excluded, chosen: !!row.excluded, waiting: false };
        }
        var state = this.contribution_states[key];
        state.chosen = !restore;
        this.draw_contribution(state);
        this.clear_note(key);
        if (!state.waiting) this.send_contribution(key, state);
        this.render();
    },

    // reader_relevance.js: the one request out for a contribution, asking for the latest choice. Its answer says
    // whether the server now leaves it out, stamped with the last page of What you taught asked by then (page_stamp),
    // the profile's header is asked again for its counts, and a choice made meanwhile that differs goes next. A
    // refusal or a failure puts the row back to what the server last confirmed, with the stamp of that answer, and
    // says why under it while that choice is still the one the person wants. An answer that comes after a reset of
    // the profile, which forgets the contribution's state, changes nothing.
    send_contribution: function (key, state) {
        var excluded = state.chosen;
        var change = { row_key: state.row_key, restore: !excluded, scope: state.scope };
        state.waiting = true;
        this.model.remove_relevance_contribution(this.rules.remove_request(state, state.scope, !excluded), _.bind(function (answer) {
            if (this.contribution_states[key] !== state) return;
            state.waiting = false;
            state.confirmed = !!answer.excluded;
            state.stamp = this.page_stamp(this.rules.CONTRIBUTIONS, state.scope);
            // reader_relevance.js: what the profile learned from changed, so its header is asked again.
            this.load_profile(state.scope);
            if (state.chosen != state.confirmed) this.send_contribution(key, state);
            else this.set_status('saved');
            this.draw_contribution(state);
            this.render();
        }, this), _.bind(function (response) {
            if (this.contribution_states[key] !== state) return;
            state.waiting = false;
            var still_wanted = state.chosen == excluded;
            state.chosen = state.confirmed;
            this.draw_contribution(state);
            if (still_wanted) this.show_note(key, NEWSBLUR.relevance_press.failed_toast(response), { change: change });
            this.render();
        }, this));
    },

    draw_contribution: function (state) {
        var row = this.contribution_row(state.scope, state.row_key);
        if (row) row.excluded = state.chosen;
    },

    // =========
    // = Notes =
    // =========

    show_note: function (key, toast, context) {
        clearTimeout(this.note_timers[key]);
        this.notes[key] = _.extend({}, toast, context);
        this.note_timers[key] = setTimeout(_.bind(function () {
            delete this.notes[key];
            delete this.note_timers[key];
            this.render();
        }, this), toast.seconds * 1000);
    },

    clear_note: function (key) {
        clearTimeout(this.note_timers[key]);
        delete this.notes[key];
        delete this.note_timers[key];
    },

    // reader_relevance.js: Undo or Retry from the line under a row.
    note_action: function (key) {
        var note = this.notes[key];
        if (!note) return;
        if (note.action == 'undo' && note.press) {
            var undo = NEWSBLUR.relevance_press.undo_press(note.press, note.answer);
            undo.from = note.press.from;
            this.send_press(undo);
        } else if (note.action == 'retry' && note.press) {
            var row = this.press_row(note.press.scope, note.press.story_hash);
            this.send_press(_.extend({}, note.press, { before: row ? row.value || 0 : note.press.before }));
        } else if (note.action == 'retry' && note.change) {
            this.change_contribution(note.change.row_key, note.change.restore, note.change.scope);
        } else if (note.action == 'interest' && note.interest) {
            this.resend_interest(note.interest.edit, note.interest.scope);
        }
    },

    // ==========
    // = Events =
    // ==========

    bind_events: function () {
        var self = this;
        var on = function (selector, handler) {
            self.$modal.on('click', selector, function (e) {
                e.preventDefault();
                if ($(this).is(':disabled')) return;
                handler.call(self, $(this), e);
            });
        };

        on('.NB-modal-tab', function ($tab) { this.switch_to_tab($tab.attr('data-tab')); });
        on('.NB-relevance-scope-switch li', function ($option) { this.switch_scope($option.attr('data-scope')); });
        on('.NB-relevance-press', function ($button) {
            this.press_from_list($button.attr('data-story'), parseInt($button.attr('data-value'), 10));
        });
        on('.NB-relevance-clear-press', function ($button) { this.press_from_list($button.attr('data-story'), 0); });
        on('.NB-relevance-remove-press', function ($button) { this.remove_press($button.attr('data-key'), false); });
        on('.NB-relevance-restore-press', function ($button) { this.remove_press($button.attr('data-key'), true); });
        on('.NB-relevance-remove', function ($button) { this.change_contribution($button.attr('data-key'), false, this.scope); });
        on('.NB-relevance-restore', function ($button) { this.change_contribution($button.attr('data-key'), true, this.scope); });
        on('.NB-relevance-note-action', function ($button) { this.note_action($button.attr('data-note')); });
        on('.NB-relevance-show-more', function ($button) {
            var kind = $button.attr('data-list');
            if (!this.list(kind).loading) this.load_list(kind, true, this.scope);
        });
        on('.NB-relevance-retry', function () { this.retry_tab(); });
        on('.NB-relevance-all-presses', function () { this.switch_to_tab('votes'); });
        on('.NB-relevance-summary-retry', function () { this.load_profile(this.scope); });
        // reader_relevance.js: the Interests tab. A control pressed while an edit waits does nothing
        // (send_interest_edit sends one at a time).
        var interest = function ($control) { return $control.attr('data-interest'); };
        on('.NB-relevance-interest-direction li', function ($option) {
            this.edit_interest_field(interest($option), 'direction', parseInt($option.attr('data-value'), 10));
        });
        on('.NB-relevance-interest-strength li', function ($option) {
            this.edit_interest_field(interest($option), 'strength', parseInt($option.attr('data-value'), 10));
        });
        on('.NB-relevance-interest-edit', function ($button) { this.open_interest_editor(interest($button)); });
        on('.NB-relevance-interest-save', function ($button) { this.save_interest_editor(interest($button)); });
        on('.NB-relevance-interest-cancel', function ($button) { this.close_interest_editor(interest($button)); });
        on('.NB-relevance-interest-pause', function ($button) { this.change_interest(interest($button), $button.attr('data-action')); });
        on('.NB-relevance-interest-remove', function ($button) { this.change_interest(interest($button), 'remove'); });
        on('.NB-relevance-interest-restore', function ($button) { this.change_interest(interest($button), 'restore'); });
        on('.NB-relevance-interest-stories', function ($button) {
            var evidence = this.interest_state().evidence;
            evidence[interest($button)] = !evidence[interest($button)];
            this.render();
        });
        on('.NB-relevance-interests-removed-toggle', function () {
            var state = this.interest_state();
            state.removed_open = !state.removed_open;
            this.render();
        });
        on('.NB-relevance-add-direction li, .NB-relevance-add-strength li', function ($option) {
            var state = this.interest_state();
            if (state.pending && state.pending.action == 'add') return;
            var field = $option.closest('.NB-relevance-add-direction').length ? 'direction' : 'strength';
            state.add[field] = parseInt($option.attr('data-value'), 10);
            this.render();
        });
        on('.NB-relevance-add-button', function () { this.add_interest(this.scope); });
        // reader_relevance.js: what is typed is kept as it is typed, without drawing the dialog again, and Enter in a
        // field adds or saves.
        this.$modal.on('input', '.NB-relevance-add-text', function () {
            self.interest_state().add.text = $(this).val();
        });
        this.$modal.on('input', '.NB-relevance-interest-input', function () {
            var draft = self.interest_state().editing[$(this).attr('data-interest')];
            if (draft) draft[$(this).attr('data-field')] = $(this).val();
        });
        this.$modal.on('keydown', '.NB-relevance-add-text, .NB-relevance-interest-input', function (e) {
            if (e.which != 13) return;
            e.preventDefault();
            if ($(this).is('.NB-relevance-add-text')) self.add_interest(self.scope);
            else self.save_interest_editor($(this).attr('data-interest'));
        });
        on('.NB-relevance-reset', function () { this.ask_reset(); });
        on('.NB-relevance-reset-cancel', function () { this.cancel_reset(); });
        on('.NB-relevance-reset-confirm', function () { this.confirm_reset(); });
        // reader_relevance.js: the word typed is kept as it is typed, without drawing the dialog again, and Enter in
        // the field is Reset.
        this.$modal.on('input', '.NB-relevance-reset-word', function () {
            self.reset_state(self.scope).word = $(this).val();
        });
        this.$modal.on('keydown', '.NB-relevance-reset-word', function (e) {
            if (e.which != 13) return;
            e.preventDefault();
            self.confirm_reset();
        });

        // reader_relevance.js: tabs and the segments of a switch are not buttons, so they get the keys a button has.
        this.$modal.on('keydown', '.NB-modal-tab, .NB-relevance-segmented li', function (e) {
            if (e.which == 13 || e.which == 32) {
                e.preventDefault();
                $(this).click();
            }
        });
        this.keep_keys_in_dialog();
        this.keep_tab_in_dialog();
        this.$modal.on('scroll', '.NB-tab', function () {
            NEWSBLUR.utils.hide_tip();
        });
    },

    // reader_relevance.js: common/modal.js calls this as the dialog closes. Nothing opens over the dialog, so Esc
    // closes it (jquery.simplemodal-1.4.js), and the lines left under rows stop counting down.
    handle_modal_closed: function () {
        this.closed = true;
        _.each(this.note_timers, function (timer) { clearTimeout(timer); });
        this.note_timers = {};
        NEWSBLUR.utils.hide_tip();
    }

});
