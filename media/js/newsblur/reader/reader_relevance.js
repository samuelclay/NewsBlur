// reader_relevance.js: "What relevance has learned", the dialog where a person with relevance (Premium Archive and
// up, common/relevance_press.js has_plan) reviews what it learns from them. It is made of the same pieces as
// Preferences and the team dialog (common/settings_dialog.js): tabs, titled groups of rows and the pill that says a
// change was saved. More and less lists every press on a profile, each switched or cleared in place; What you taught
// lists the person's own presses, saves, shares and the stories they opened, each removable; Sites lists, read only,
// the sites its reading habits rank up or down. Someone on a team chooses between their own profile and the team's
// at the top. Under that, on every tab, a header says what the profile has learned from, or that it has nothing to
// go on yet, and at the bottom Reset forgets what it learned once the word is typed. The rules are in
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
    // it holds, and the latest request still waiting, which is what the row shows until it is answered. A request that
    // fails puts the row back to what the server confirmed. notes are the lines a press or a change leaves under its
    // row. profiles holds what the header knows of each profile, asked once a profile whichever tab is open, and
    // resets each profile's Reset, asked in place at the bottom.
    this.lists = {};
    this.profiles = {};
    this.resets = {};
    this.contribution_states = {};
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
        var makers = { votes: this.make_votes_tab, taught: this.make_taught_tab, sites: this.make_sites_tab };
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
    // the one place that says them: one sentence from one answer, the profile's.
    make_header: function () {
        var profile = this.profile(this.scope);
        if (!profile.loaded) {
            if (profile.error) {
                return $.make('div', { className: 'NB-relevance-summary NB-relevance-summary-error', role: 'alert' }, _.compact([
                    $.make('div', { className: 'NB-relevance-error', dir: 'auto' }).text(profile.error),
                    profile.retry && this.make_button('NB-relevance-summary-retry', gettext('Try again')).attr('data-focus', 'header:retry')
                ]));
            }
            return $.make('div', { className: 'NB-relevance-summary NB-relevance-summary-loading', role: 'status', 'aria-label': gettext('Loading...') }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]);
        }
        var header = this.rules.header(profile, this.scope, this.language(), new Date());
        return $.make('div', { className: 'NB-preference-group NB-relevance-summary' + (header.learned ? '' : ' NB-relevance-summary-nothing') }, [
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
    // open, and the tabs share it.
    load_profile_once: function (scope) {
        var profile = this.profile(scope);
        if (!profile.loaded && !profile.loading && !profile.error) this.load_profile(scope);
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
                $.make('div', { className: 'NB-relevance-reset-text', dir: 'auto' }).text(_.compact([question.forgets, question.keeps, question.activity]).join(' ')),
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
    // tab's once, when it is shown), with any page still on its way set aside, its header is asked again, and the
    // reader's loaded stories ranked by it show no press. The lists behind the dialog that it ranked hear
    // relevance:ranked on the socket and offer Sort again (common/relevance_order.js heard_ranked).
    reset_profile_done: function (scope) {
        _.each(this.rules.reset_lists(scope), function (key) {
            var old = this.lists[key];
            this.lists[key] = _.extend(this.rules.new_list(), { sequence: old ? old.sequence + 1 : 0 });
        }, this);
        _.each(_.keys(this.contribution_states), function (key) {
            if (this.contribution_states[key].scope == scope) delete this.contribution_states[key];
        }, this);
        _.each(_.keys(this.notes), function (key) {
            if (key.indexOf(scope + ':') === 0) this.clear_note(key);
        }, this);
        this.forget_loaded_presses(scope);
        this.load_profile(scope);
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
            kind == this.rules.SITES ? 'fetch_relevance_sites' : 'fetch_relevance_history';
        this.render();
        this.model[fetch](this.rules.page_params(list, scope, more, kind), _.bind(function (answer) {
            if (this.lists[key].sequence !== sequence) return;
            this.lists[key] = this.rules.page_loaded(this.lists[key], kind, answer);
            this.apply_states(scope);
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
    // person's own (relevance_learned.js MINE), which can both list it.
    press_rows: function (scope, story_hash) {
        var rows = [];
        _.each([this.rules.HISTORY, this.rules.MINE], function (kind) {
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
            if (this.press_saved(entry, press, answer)) {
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

    // reader_relevance.js: a story's rows show its latest press while it waits, or else what the server confirmed,
    // with who made the press the server holds and when. A teammate's press the person made theirs joins their own
    // presses in What you taught at once, also when that list was loaded before.
    draw_press: function (entry) {
        var place = this.entry_place(entry);
        var shown = this.press_store().shown(entry);
        var rows = this.press_rows(place.scope, place.story_hash);
        var mine = this.lists[this.rules.list_key(this.rules.MINE, place.scope)];
        if (entry.taken && rows.length && mine && mine.loaded &&
            !_.find(mine.rows, function (row) { return row.story_hash == place.story_hash; })) {
            var row = _.clone(rows[0]);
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

    // reader_relevance.js: a page that arrives while presses or changes are still being made shows them as the
    // dialog knows them.
    apply_states: function (scope) {
        _.each(this.press_store().entries, function (entry) {
            if (this.entry_place(entry).scope == scope) this.draw_press(entry);
        }, this);
        _.each(this.contribution_states, function (state) {
            if (state.scope == scope) this.draw_contribution(state);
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
    // The row changes at once. Every answer that saves tells the dialog whether the server now leaves it out, and the
    // profile's header is asked again for its counts after the change. The latest change decides what the row says:
    // a refusal or a failure puts it back to what the server last confirmed, however many changes were made on the
    // row meanwhile, and says why under it.
    change_contribution: function (row_key, restore, scope) {
        var row = this.contribution_row(scope, row_key);
        if (!row || row.excluded == !restore) return;
        var key = scope + ':' + row_key;
        if (!this.contribution_states[key]) {
            this.contribution_states[key] = { scope: scope, row_key: row_key, confirmed: !!row.excluded, pending: null };
        }
        var state = this.contribution_states[key];
        var change = { row_key: row_key, restore: !!restore, scope: scope };
        state.pending = change;
        this.draw_contribution(state);
        this.clear_note(key);
        this.render();
        this.model.remove_relevance_contribution(this.rules.remove_request(row, scope, restore), _.bind(function (answer) {
            state.confirmed = !!answer.excluded;
            if (state.pending === change) {
                state.pending = null;
                this.set_status('saved');
            }
            this.draw_contribution(state);
            // reader_relevance.js: what the profile learned from changed, so its header is asked again.
            this.load_profile(scope);
            this.render();
        }, this), _.bind(function (response) {
            if (state.pending !== change) return;
            state.pending = null;
            this.draw_contribution(state);
            this.show_note(key, NEWSBLUR.relevance_press.failed_toast(response), { change: change });
            this.render();
        }, this));
    },

    draw_contribution: function (state) {
        var row = this.contribution_row(state.scope, state.row_key);
        if (row) row.excluded = state.pending ? !state.pending.restore : state.confirmed;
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
