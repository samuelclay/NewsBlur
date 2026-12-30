// team_story_view.js: the team's collaborative area inside an open story (views/story_detail_view.js):
//   - Team bar: Claim / Take over / Release, Status (New / In review / Done / Ignored), Assign (with due date &
//     note), Must read flag (owner & managers), and Reactions (quick picks + categorized Unicode emoji picker +
//     custom single-emoji input, Q3).
//   - Bar lines: inline takeover confirmation, Must read line with "N of M got it" popover and explicit "Got it"
//     button (Q4), and Assignment / Sent line with "Done" / "Reopen" button.
//   - Shared team note with last-editor attribution (team_notes_by, Q8) and inline edit.
//   - Team comment thread right under the team bar, above the story body (per 2026-12-16 prototype decision):
//     flat chronological comments, "Earlier comments" pagination, highlight-anchored comments, live @mention
//     autocomplete restricted to teammates who see the site, Edit (own) and Delete (own or manager).
NEWSBLUR.Views.TeamStoryView = Backbone.View.extend({

    className: 'NB-team-area',

    events: {
        'click [data-action="claim"]': 'press_claim',
        'click [data-action="release"]': 'press_release',
        'click [data-action="take"]': 'ask_take',
        'click [data-action="take-yes"]': 'confirm_take',
        'click [data-action="cancel-confirm"]': 'cancel_confirm',
        'click [data-action="open-pop"]': 'toggle_pop',
        'click [data-action="close-pop"]': 'close_pop',
        'click [data-action="set-status"]': 'press_status',
        'click [data-action="flag"]': 'press_must_read',
        'click [data-action="unflag"]': 'press_must_read',
        'click [data-action="ack"]': 'press_ack',
        'click [data-action="react"]': 'press_react',
        'click [data-action="emoji-tab"]': 'switch_emoji_tab',
        'submit .NB-team-emoji-custom': 'submit_custom_emoji',
        'click [data-action="pick-person"]': 'pick_person',
        'click [data-action="pick-due"]': 'pick_due',
        'change .NB-team-date': 'change_due_date',
        'input .NB-team-picker-note': 'change_pick_note',
        'click [data-action="pick-go"]': 'submit_assign',
        'click [data-action="pick-confirm-cancel"]': 'cancel_pick_confirm',
        'click [data-action="unassign"]': 'press_unassign',
        'click [data-action="assign-done"]': 'press_assign_done',
        'click [data-action="assign-reopen"]': 'press_assign_reopen',
        'click [data-action="edit-note"]': 'start_edit_note',
        'click [data-action="save-note"]': 'save_note',
        'click [data-action="show-earlier"]': 'load_earlier_comments',
        'click [data-action="edit-comment"]': 'start_edit_comment',
        'click [data-action="save-edit"]': 'save_edit_comment',
        'click [data-action="cancel-edit"]': 'cancel_edit',
        'click [data-action="delete-comment"]': 'ask_delete_comment',
        'click [data-action="delete-yes"]': 'confirm_delete_comment',
        'click [data-action="clear-highlight"]': 'clear_highlight_draft',
        'click [data-action="open-composer"]': 'open_composer',
        'click [data-action="post-comment"]': 'post_comment',
        'click [data-action="pick-mention"]': 'pick_mention',
        'click [data-action="translate-pick"]': 'press_translate_pick',
        'click [data-action="translate-close"]': 'close_translation_box',
        'click [data-action="push-select"]': 'press_push_select',
        'input .NB-team-push-note': 'change_push_note',
        'click [data-action="push-send"]': 'press_push_send',
        'click [data-action="push-open-integrations"]': 'press_open_integrations',
        'input .NB-team-composer-new .NB-team-composer-input': 'on_composer_input',
        'keydown .NB-team-composer-new .NB-team-composer-input': 'on_composer_keydown',
        'keydown .NB-team-editing .NB-team-composer-input': 'on_edit_keydown'
    },

    initialize: function () {
        this.open_pop = null;
        this.confirm = null;
        this.emoji_tab = 'work';
        this.pick_person_id = null;
        this.pick_due_choice = '';
        this.pick_due_date = '';
        this.pick_note = '';
        this.pick_confirm = false;
        this.editing_comment_id = null;
        this.editing_note = false;
        this.composer_open = false;
        this.draft_text = '';
        this.draft_highlight = '';
        this.mention_state = null;
        this.mention_index = 0;
        this.send_error = null;
        this.pop_error = null;
        this.loading_earlier = false;
        this.busy = false;
        this.translate_loading = false;
        this.translate_languages = null;
        this.translate_cached = [];
        this.active_translation = null;
        this.active_translation_cached = false;
        this.push_loading = false;
        this.push_sending = false;
        this.push_connectors = null;
        this.push_connectors_loaded = false;
        this.push_selected_id = null;
        this.push_note = '';
        this.push_history = [];
        this.push_notice = null;
        this._outside_handler = _.bind(this.on_document_click, this);
        this._esc_handler = _.bind(this.on_document_keydown, this);

        this.listenTo(this.model, 'change:team_story change:user_notes change:team_notes_by', this.render);
    },

    remove: function () {
        this.unbind_pop_dismiss();
        this.set_header_overflow(false);
        return Backbone.View.prototype.remove.apply(this, arguments);
    },

    team: function () {
        return NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
    },

    members: function () {
        var team = this.team();
        return (team && team.members) || [];
    },

    is_manager: function () {
        // team_story_view.js: flat-team principle — every active teammate has full collaborative permissions.
        return !!this.team();
    },

    team_story: function () {
        return this.model.get('team_story') || {};
    },

    is_private_story: function () {
        return !NEWSBLUR.assets.is_team_site(this.model.get('story_feed_id'));
    },

    site_viewers: function () {
        return NEWSBLUR.assets.team_site_viewers(this.model.get('story_feed_id'), this.is_private_story());
    },

    folder_name: function () {
        var entry = NEWSBLUR.assets.team_folder_for_site(this.model.get('story_feed_id'));
        if (entry && entry.path && entry.path.length) return entry.path[entry.path.length - 1];
        var team = this.team();
        return (team && team.team_name) || gettext('this folder');
    },

    icon_el: function (name, extra) {
        return $.make('span', {
            className: 'NB-team-icon NB-team-icon-' + name + (extra ? ' ' + extra : ''),
            'aria-hidden': 'true'
        });
    },

    face_el: function (user_id, size) {
        var member = NEWSBLUR.team_story_state.member_of(this.members(), user_id);
        if (member) {
            return NEWSBLUR.Views.Folder.make_face(member, size);
        }
        var info = NEWSBLUR.team_story_state.person_info(
            user_id, this.members(), NEWSBLUR.Globals.user_id, NEWSBLUR.assets.team_former_readers
        );
        var initial = (info.name || '?').charAt(0).toUpperCase();
        var hue = NEWSBLUR.team_feed_list.hue(info.name);
        return $.make('span', {
            className: 'NB-team-face' + (size === 'small' ? ' NB-team-face-small' : '') + (info.former ? ' NB-team-face-former' : ''),
            style: '--nb-avatar-hue: ' + hue,
            'aria-hidden': 'true'
        }, initial);
    },

    set_header_overflow: function (open) {
        var $header = this.$el.closest('.NB-feed-story-header-info');
        if ($header.length) $header.toggleClass('NB-team-pop-open', !!open);
    },

    bind_pop_dismiss: function () {
        this.unbind_pop_dismiss();
        $(document).on('mousedown.team_story_pop_' + this.cid, this._outside_handler);
        $(document).on('keydown.team_story_pop_' + this.cid, this._esc_handler);
    },

    unbind_pop_dismiss: function () {
        $(document).off('mousedown.team_story_pop_' + this.cid);
        $(document).off('keydown.team_story_pop_' + this.cid);
    },

    on_document_click: function (e) {
        if (!this.open_pop && !this.mention_state) return;
        if ($(e.target).closest(this.$el).length) return;
        this.open_pop = null;
        this.mention_state = null;
        this.pop_error = null;
        this.render();
    },

    on_document_keydown: function (e) {
        if (e.key !== 'Escape') return;
        if (this.pick_confirm) {
            this.pick_confirm = false;
            this.render();
            e.stopPropagation();
        } else if (this.mention_state) {
            this.mention_state = null;
            this.render_mention_picker();
            e.stopPropagation();
        } else if (this.open_pop) {
            this.open_pop = null;
            this.pop_error = null;
            this.render();
            e.stopPropagation();
        } else if (this.confirm) {
            this.confirm = null;
            this.render();
            e.stopPropagation();
        } else if (this.editing_comment_id || this.editing_note) {
            this.editing_comment_id = null;
            this.editing_note = false;
            this.render();
            e.stopPropagation();
        }
    },

    render: function () {
        var team = this.team();
        if (!team) {
            this.$el.empty();
            this.set_header_overflow(false);
            return this;
        }
        var is_private = this.is_private_story();
        var ts = this.team_story();
        // team_story_view.js: a private site only shows this area if it was explicitly sent to the team (Q10).
        if (is_private && !ts.assignee && !ts.private_story) {
            this.$el.empty();
            this.set_header_overflow(false);
            return this;
        }

        // Preserve unsent draft text & focus state across live updates.
        var $existing_input = this.$('.NB-team-composer-new .NB-team-composer-input');
        var had_composer_focus = $existing_input.length && document.activeElement === $existing_input[0];
        var sel_start = had_composer_focus ? $existing_input[0].selectionStart : null;
        if ($existing_input.length) {
            this.draft_text = $existing_input.val();
        }

        this.$el.empty();
        if (!is_private) {
            this.$el.append(this.render_bar());
        }
        var $lines = this.render_bar_lines();
        if ($lines.length) this.$el.append($lines);
        var $translation = this.render_translation_box();
        if ($translation) this.$el.append($translation);
        var $note = this.render_team_note();
        if ($note) this.$el.append($note);
        // team_story_view.js: per Sam's 2026-12-16 prototype override, the team comment thread sits right under the
        // team bar, above the story body.
        if (!is_private) {
            this.$el.append(this.render_thread());
        }

        var has_pop = !!(this.open_pop || this.mention_state);
        this.set_header_overflow(has_pop);
        if (has_pop || this.confirm || this.editing_comment_id || this.editing_note) {
            this.bind_pop_dismiss();
        } else {
            this.unbind_pop_dismiss();
        }

        if (had_composer_focus) {
            var $new_input = this.$('.NB-team-composer-new .NB-team-composer-input');
            if ($new_input.length) {
                $new_input[0].focus();
                if (sel_start !== null) {
                    $new_input[0].setSelectionRange(sel_start, sel_start);
                }
            }
        }
        return this;
    },

    render_bar: function () {
        var rules = NEWSBLUR.team_story_state;
        var ts = this.team_story();
        var members = this.members();
        var me = NEWSBLUR.Globals.user_id;
        var former = NEWSBLUR.assets.team_former_readers;
        var lang = document.documentElement.lang || 'en';
        var today = rules.local_ymd();
        var items = [];

        // 1. Claim / Release / Take over
        if (!ts.claimed_by) {
            items.push(this.make_bar_item('claim', this.make_bar_button(
                'claim', gettext('Claim'), 'claim', '', { 'data-tip': gettext('Tell the team you have this one') }
            )));
        } else if (ts.claimed_by == me) {
            items.push(this.make_bar_item('claim', this.make_bar_button(
                'release', gettext('You have this'), 'claim', 'NB-active NB-team-bar-mine', { 'data-tip': gettext('Release it') }
            )));
        } else {
            var claimer_text = rules.claim_words(ts, members, me, former);
            var $claim_btn = $.make('button', {
                type: 'button',
                className: 'NB-team-bar-button NB-active',
                'data-action': 'take',
                'data-tip': gettext('Take it over')
            }, [
                $.make('span', [this.face_el(ts.claimed_by, 'small'), document.createTextNode(claimer_text)])
            ]);
            items.push(this.make_bar_item('claim', $claim_btn));
        }

        // 2. Status
        var status = ts.status || 'new';
        var $status_btn = $.make('button', {
            type: 'button',
            className: 'NB-team-bar-button NB-team-bar-status NB-team-status-' + status + (this.open_pop === 'status' ? ' NB-pressed' : ''),
            'data-action': 'open-pop',
            'data-pop': 'status'
        }, [
            this.icon_el(rules.STATUS_ICONS[status]),
            $.make('span', [document.createTextNode(rules.status_label(status)), this.icon_el('caret-down', 'NB-team-bar-caret')])
        ]);
        items.push(this.make_bar_item('status', $status_btn, this.open_pop === 'status' ? this.render_status_pop() : null));

        // 3. Assign / Send (Q1: anyone on the team can assign with a due date or send)
        var assign = rules.assignment_words(ts, members, me, former, today, lang);
        var assign_label = assign ? assign.short : gettext('Assign');
        var $assign_btn = $.make('button', {
            type: 'button',
            className: 'NB-team-bar-button NB-team-bar-assign' +
                (assign ? ' NB-active NB-team-assign-' + assign.kind : '') +
                (this.open_pop === 'assign' ? ' NB-pressed' : ''),
            'data-action': 'open-pop',
            'data-pop': 'assign'
        }, [
            this.icon_el(ts.handed ? 'paper-plane' : 'assign'),
            $.make('span', [document.createTextNode(assign_label), this.icon_el('caret-down', 'NB-team-bar-caret')])
        ]);
        items.push(this.make_bar_item('assign', $assign_btn, this.open_pop === 'assign' ? this.render_assign_pop() : null));

        // 4. Must read (owner and managers only)
        var mr = rules.must_read_info(ts, members, me, former);
        if (this.is_manager()) {
            items.push(this.make_bar_item('must', this.make_bar_button(
                mr ? 'unflag' : 'flag',
                gettext('Must read'),
                'flag',
                'NB-team-bar-must' + (mr ? ' NB-active' : ''),
                { 'data-tip': mr ? gettext('Clear must read') : gettext('Flag it for everyone who gets this folder') }
            )));
        }

        // 4b. Translate for team (Step 22: team-cached translation)
        var team_obj = this.team();
        if (NEWSBLUR.team_search_ai && NEWSBLUR.assets.translate_team_story && team_obj && team_obj.team_id) {
            var tr_label = this.active_translation
                ? (this.active_translation.target_language_name || this.active_translation.target_language)
                : gettext('Translate');
            var $tr_btn = $.make('button', {
                type: 'button',
                className: 'NB-team-bar-button NB-team-bar-translate' +
                    (this.active_translation ? ' NB-active' : '') +
                    (this.open_pop === 'translate' ? ' NB-pressed' : ''),
                'data-action': 'open-pop',
                'data-pop': 'translate',
                'data-tip': gettext('Translate for the team (cached for teammates)')
            }, [
                this.icon_el('translate'),
                $.make('span', [document.createTextNode(tr_label), this.icon_el('caret-down', 'NB-team-bar-caret')])
            ]);
            items.push(this.make_bar_item('translate', $tr_btn, this.open_pop === 'translate' ? this.render_translate_pop() : null));
        }

        // 4c. Send to integration (Step 25: push story to Jira, Linear, Asana, Trello, Notion, Sheets, Salesforce, HubSpot)
        if (NEWSBLUR.team_integrations && NEWSBLUR.assets.push_team_story_to_connector && team_obj && team_obj.team_id) {
            var ok_pushes = _.filter(this.push_history || [], function (p) { return p && p.status === 'ok'; });
            var push_label = ok_pushes.length > 0
                ? interpolate(gettext('Sent (%(count)s)'), { count: ok_pushes.length }, true)
                : gettext('Send to…');
            var $push_btn = $.make('button', {
                type: 'button',
                className: 'NB-team-bar-button NB-team-bar-push' +
                    (ok_pushes.length > 0 ? ' NB-active' : '') +
                    (this.open_pop === 'push' ? ' NB-pressed' : ''),
                'data-action': 'open-pop',
                'data-pop': 'push',
                'data-tip': gettext('Send this story to Jira, Linear, Asana, Trello, Notion, Sheets, Salesforce, or HubSpot')
            }, [
                this.icon_el('integrations'),
                $.make('span', [document.createTextNode(push_label), this.icon_el('caret-down', 'NB-team-bar-caret')])
            ]);
            items.push(this.make_bar_item('push', $push_btn, this.open_pop === 'push' ? this.render_push_pop() : null));
        }

        // 5. Reactions (any single Unicode emoji, Q3)
        var reaction_els = _.map(rules.reaction_list(ts), _.bind(function (r) {
            var mine = _.contains(r.user_ids, me);
            return $.make('button', {
                type: 'button',
                className: 'NB-team-reaction' + (mine ? ' NB-active' : ''),
                'data-action': 'react',
                'data-reaction': r.emoji,
                'aria-pressed': mine ? 'true' : 'false',
                'data-tip': rules.reaction_tip(r.emoji, r.user_ids, members, me, former, lang)
            }, [
                $.make('span', { className: 'NB-team-emoji' }, r.emoji),
                $.make('span', { className: 'NB-team-reaction-count' }, String(r.count))
            ]);
        }, this));

        var $add_react = $.make('div', { className: 'NB-team-bar-item', 'data-item': 'react' }, _.compact([
            $.make('button', {
                type: 'button',
                className: 'NB-team-reaction NB-team-reaction-add' + (this.open_pop === 'react' ? ' NB-pressed' : ''),
                'data-action': 'open-pop',
                'data-pop': 'react',
                'data-tip': gettext('Add a reaction'),
                'aria-label': gettext('Add a reaction')
            }, [this.icon_el('smiley')]),
            this.open_pop === 'react' && this.render_react_pop()
        ]));

        return $.make('div', {
            className: 'NB-team-bar',
            role: 'toolbar',
            'aria-label': gettext('The team on this story')
        }, [
            $.make('div', { className: 'NB-team-bar-group' }, items),
            $.make('div', { className: 'NB-team-bar-group NB-team-bar-reactions' }, reaction_els.concat([$add_react]))
        ]);
    },

    make_bar_item: function (key, $button, $pop) {
        return $.make('div', { className: 'NB-team-bar-item', 'data-item': key }, _.compact([$button, $pop]));
    },

    make_bar_button: function (action, label, glyph, extra, attrs) {
        return $.make('button', _.extend({
            type: 'button',
            className: 'NB-team-bar-button' + (extra ? ' ' + extra : ''),
            'data-action': action
        }, attrs || {}), _.compact([
            glyph && this.icon_el(glyph),
            $.make('span', label)
        ]));
    },

    render_bar_lines: function () {
        var rules = NEWSBLUR.team_story_state;
        var ts = this.team_story();
        var members = this.members();
        var me = NEWSBLUR.Globals.user_id;
        var former = NEWSBLUR.assets.team_former_readers;
        var lang = document.documentElement.lang || 'en';
        var today = rules.local_ymd();
        var now_sec = Math.floor(Date.now() / 1000);
        var lines = [];

        // Inline takeover confirmation
        if (this.confirm === 'take' && ts.claimed_by && ts.claimed_by != me) {
            var holder = rules.person_name(ts.claimed_by, members, me, former);
            lines.push($.make('div', { className: 'NB-team-bar-line NB-team-line-confirm NB-team-appear' }, [
                this.icon_el('claim'),
                $.make('span', { className: 'NB-team-bar-line-text' }, [
                    $.make('b', interpolate(gettext('%(name)s has this one.'), { name: holder }, true)),
                    ' ',
                    interpolate(gettext('Take it over? %(name)s sees that you did.'), { name: holder }, true)
                ]),
                $.make('span', { className: 'NB-team-pop-buttons' }, [
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'cancel-confirm' }, gettext('Cancel')),
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green', 'data-action': 'take-yes' }, gettext('Take it over'))
                ])
            ]));
        }

        // Must read line (explicit "Got it" button, Q4)
        var viewers = this.site_viewers();
        var mr = rules.must_read_info(ts, members, me, former, _.pluck(viewers, 'user_id'));
        if (mr) {
            var when_text = mr.at ? rules.relative_time(now_sec - mr.at) : '';
            var $ack_control = mr.acked ?
                $.make('span', { className: 'NB-team-acked' }, [this.icon_el('check'), gettext('You got it')]) :
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-green NB-team-got-it',
                    'data-action': 'ack'
                }, gettext('Got it'));
            var $acks_faces = $.make('span', { className: 'NB-team-faces' }, _.map(mr.ack_ids.slice(0, 4), _.bind(function (uid) {
                return this.face_el(uid, 'small');
            }, this)));
            lines.push($.make('div', { className: 'NB-team-bar-line NB-team-line-must' + (mr.acked ? ' NB-acked' : '') }, _.compact([
                this.icon_el('flag'),
                $.make('span', { className: 'NB-team-bar-line-text' }, [
                    $.make('b', gettext('Must read')),
                    ' ',
                    document.createTextNode(when_text ?
                        interpolate(gettext('by %(name)s · %(when)s ·'), { name: mr.by_name, when: when_text }, true) :
                        interpolate(gettext('by %(name)s ·'), { name: mr.by_name }, true)),
                    ' ',
                    $.make('button', {
                        type: 'button',
                        className: 'NB-team-link NB-team-acks-link',
                        'data-action': 'open-pop',
                        'data-pop': 'acks'
                    }, [$acks_faces, document.createTextNode(mr.count_words)])
                ]),
                $ack_control,
                this.open_pop === 'acks' && this.render_acks_pop(mr, viewers, now_sec)
            ])));
        }

        // Assignment / Sent line
        var assign = rules.assignment_words(ts, members, me, former, today, lang);
        if (assign) {
            var assignee = rules.person_info(ts.assignee, members, me, former);
            var by = rules.person_info(ts.assigned_by, members, me, former);
            var text_nodes = [];
            if (ts.handed) {
                if (assignee.viewer) {
                    text_nodes.push($.make('b', interpolate(gettext('%(name)s sent you this.'), { name: by.name }, true)));
                } else if (by.viewer) {
                    text_nodes.push($.make('b', interpolate(gettext('You sent this to %(name)s.'), { name: assignee.name }, true)));
                } else {
                    text_nodes.push($.make('b', interpolate(gettext('%(by)s sent this to %(to)s.'), { by: by.name, to: assignee.name }, true)));
                }
            } else if (assign.kind === 'done') {
                var done_when = ts.assign_done_at ? (' ' + rules.relative_time(now_sec - ts.assign_done_at)) : '';
                text_nodes.push($.make('b', interpolate(gettext('Done by %(name)s'), { name: assignee.name }, true)));
                text_nodes.push(document.createTextNode(done_when + '. '));
                text_nodes.push(document.createTextNode(interpolate(gettext('%(name)s assigned it.'), { name: by.cap_name }, true)));
            } else {
                var who_head = assignee.viewer ?
                    gettext('Assigned to you') :
                    interpolate(gettext('Assigned to %(name)s'), { name: assignee.name }, true);
                text_nodes.push($.make('b', who_head));
                text_nodes.push(document.createTextNode(' ' + interpolate(gettext('by %(name)s'), { name: by.name }, true)));
                if (ts.due) {
                    var due_label = rules.format_due(ts.due, today, lang);
                    text_nodes.push(document.createTextNode(', ' + gettext('due') + ' '));
                    text_nodes.push($.make('span', { className: 'NB-team-due NB-team-due-' + (assign.due_state || 'later') },
                        assign.due_state === 'overdue' ?
                            interpolate(gettext('%(date)s, overdue'), { date: due_label }, true) :
                            due_label));
                }
                text_nodes.push(document.createTextNode('.'));
            }
            if (ts.note) {
                text_nodes.push(document.createTextNode(' '));
                text_nodes.push($.make('q', { className: 'NB-team-note-quote' }, ts.note));
            }

            var $assign_action = null;
            if (assign.kind !== 'done' && (assignee.viewer || this.is_manager())) {
                $assign_action = $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-green',
                    'data-action': 'assign-done'
                }, gettext('Done'));
            } else if (assign.kind === 'done' && (assignee.viewer || this.is_manager())) {
                $assign_action = $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-grey',
                    'data-action': 'assign-reopen'
                }, gettext('Reopen'));
            }

            lines.push($.make('div', {
                className: 'NB-team-bar-line NB-team-line-assign NB-team-line-' + assign.kind
            }, _.compact([
                this.icon_el(ts.handed ? 'paper-plane' : assign.kind === 'done' ? 'check' : 'due'),
                $.make('span', { className: 'NB-team-bar-line-text' }, text_nodes),
                $assign_action
            ])));
        }

        // Step 25: compact line listing external items created from this story via team connectors
        var ok_pushes = _.filter(this.push_history || [], function (p) { return p && p.status === 'ok'; });
        if (ok_pushes.length && NEWSBLUR.team_integrations) {
            var int_lib = NEWSBLUR.team_integrations;
            var link_nodes = _.map(ok_pushes, function (p) {
                var safe_url = int_lib.safe_external_url(p.external_url);
                var label = p.external_id
                    ? interpolate(gettext('%(connector)s: %(id)s'), { connector: p.connector_name || p.provider, id: p.external_id }, true)
                    : (p.connector_name || p.provider);
                if (safe_url) {
                    return $.make('a', {
                        className: 'NB-team-push-item-link',
                        href: safe_url,
                        target: '_blank',
                        rel: 'noopener'
                    }, [this.icon_el('external'), document.createTextNode(label)]);
                }
                return $.make('span', { className: 'NB-team-push-item-pill' }).text(label);
            }, this);
            lines.push($.make('div', { className: 'NB-team-bar-line NB-team-line-pushes NB-team-appear' }, [
                this.icon_el('integrations'),
                $.make('span', { className: 'NB-team-bar-line-text NB-team-push-line-items' }, [
                    $.make('b', gettext('Sent to:'))
                ].concat(link_nodes))
            ]));
        }

        return lines;
    },

    render_status_pop: function () {
        var rules = NEWSBLUR.team_story_state;
        var current = this.team_story().status || 'new';
        return $.make('div', { className: 'NB-team-pop NB-team-pop-status NB-team-appear', role: 'dialog', 'aria-label': gettext('Status') }, [
            $.make('div', { className: 'NB-team-menu', role: 'menu' }, _.map(rules.STATUS_KEYS, _.bind(function (s) {
                var active = s === current;
                return $.make('button', {
                    type: 'button',
                    role: 'menuitemradio',
                    'aria-checked': active ? 'true' : 'false',
                    className: 'NB-team-menu-item' + (active ? ' NB-active' : ''),
                    'data-action': 'set-status',
                    'data-status': s
                }, _.compact([
                    $.make('span', { className: 'NB-team-status-glyph NB-team-status-' + s }, [this.icon_el(rules.STATUS_ICONS[s])]),
                    $.make('span', { className: 'NB-team-menu-text' }, [
                        $.make('b', rules.status_label(s)),
                        $.make('span', rules.status_hint(s))
                    ]),
                    active && this.icon_el('check', 'NB-team-menu-check')
                ]));
            }, this)))
        ]);
    },

    render_react_pop: function () {
        var rules = NEWSBLUR.team_story_state;
        var reactions = this.team_story().reactions || {};
        var me = NEWSBLUR.Globals.user_id;
        var make_emoji_btn = function (emoji) {
            var mine = _.contains(reactions[emoji] || [], me);
            return $.make('button', {
                type: 'button',
                className: 'NB-team-react-choice' + (mine ? ' NB-active' : ''),
                'data-action': 'react',
                'data-reaction': emoji,
                'aria-pressed': mine ? 'true' : 'false'
            }, [$.make('span', { className: 'NB-team-emoji' }, emoji)]);
        };
        var active_group = _.find(rules.EMOJI_GROUPS, _.bind(function (g) { return g.key === this.emoji_tab; }, this)) || rules.EMOJI_GROUPS[0];

        return $.make('div', { className: 'NB-team-pop NB-team-pop-react NB-team-appear', role: 'dialog', 'aria-label': gettext('Add a reaction') }, _.compact([
            $.make('div', { className: 'NB-team-emoji-quick', role: 'group', 'aria-label': gettext('Quick reactions') },
                _.map(rules.QUICK_REACTIONS, make_emoji_btn)),
            $.make('div', { className: 'NB-team-emoji-tabs', role: 'tablist' }, _.map(rules.EMOJI_GROUPS, _.bind(function (g) {
                var active = g.key === active_group.key;
                return $.make('button', {
                    type: 'button',
                    role: 'tab',
                    'aria-selected': active ? 'true' : 'false',
                    className: 'NB-team-emoji-tab' + (active ? ' NB-active' : ''),
                    'data-action': 'emoji-tab',
                    'data-tab': g.key
                }, g.label());
            }, this))),
            $.make('div', { className: 'NB-team-emoji-grid' }, _.map(active_group.emojis, make_emoji_btn)),
            $.make('form', { className: 'NB-team-emoji-custom' }, [
                $.make('input', {
                    type: 'text',
                    className: 'NB-team-emoji-custom-input',
                    placeholder: gettext('Or paste any emoji…'),
                    'aria-label': gettext('Custom emoji')
                }),
                $.make('button', { type: 'submit', className: 'NB-modal-submit-button NB-modal-submit-grey' }, gettext('Add'))
            ]),
            this.pop_error && $.make('div', { className: 'NB-team-pop-error', role: 'alert' }).text(this.pop_error)
        ]));
    },

    render_acks_pop: function (mr, viewers, now_sec) {
        var rules = NEWSBLUR.team_story_state;
        var members = this.members();
        var me = NEWSBLUR.Globals.user_id;
        var former = NEWSBLUR.assets.team_former_readers;
        var seen_ids = {};
        var ordered = [];
        _.each(viewers, function (m) {
            seen_ids[String(m.user_id)] = true;
            ordered.push(m.user_id);
        });
        _.each(mr.ack_ids, function (uid) {
            if (!seen_ids[String(uid)]) ordered.push(uid);
        });
        var rows = _.map(ordered, _.bind(function (uid) {
            var did = mr.ack_times.hasOwnProperty(String(uid));
            var when = did && mr.ack_times[String(uid)] ? rules.relative_time(now_sec - mr.ack_times[String(uid)]) : '';
            var name = rules.person_name(uid, members, me, former);
            return $.make('div', { className: 'NB-team-ack-row' + (did ? ' NB-done' : '') }, [
                this.face_el(uid, 'small'),
                $.make('span', { className: 'NB-team-ack-name', dir: 'auto' }, name),
                $.make('span', { className: 'NB-team-ack-when' }, did ?
                    [this.icon_el('check'), document.createTextNode(when ? interpolate(gettext('Got it %(when)s'), { when: when }, true) : gettext('Got it'))] :
                    [document.createTextNode(gettext('Not yet'))])
            ]);
        }, this));

        return $.make('div', { className: 'NB-team-pop NB-team-pop-acks NB-team-appear', role: 'dialog', 'aria-label': mr.count_words }, [
            $.make('div', { className: 'NB-team-pop-title' }, mr.count_words)
        ].concat(rows));
    },

    render_assign_pop: function () {
        var rules = NEWSBLUR.team_story_state;
        var ts = this.team_story();
        var me = NEWSBLUR.Globals.user_id;
        var viewers = this.site_viewers();
        var members = this.members();
        var folder = NEWSBLUR.assets.team_folder_for_site(this.model.get('story_feed_id'));
        var folder_name = this.folder_name();
        var present = folder && folder.id ?
            rules.presence_for_folder(folder.id, NEWSBLUR.assets.team_presence, me, Math.floor(Date.now() / 1000), folder.read_mode) : [];
        var chosen_member = this.pick_person_id ? rules.member_of(viewers, this.pick_person_id) : null;
        var left_out = _.filter(members, function (m) {
            return !_.any(viewers, function (v) { return v.user_id == m.user_id; });
        });

        var people_rows = _.map(viewers, _.bind(function (m) {
            var is = this.pick_person_id == m.user_id;
            var has_now = ts.assignee == m.user_id;
            var reading = _.contains(present, m.user_id);
            var detail = has_now ? gettext('Has it now') :
                reading ? interpolate(gettext('Reading %(folder)s now'), { folder: folder_name }, true) : '';
            return $.make('button', {
                type: 'button',
                role: 'option',
                'aria-selected': is ? 'true' : 'false',
                className: 'NB-team-picker-person' + (is ? ' NB-active' : ''),
                'data-action': 'pick-person',
                'data-person': String(m.user_id)
            }, _.compact([
                this.face_el(m.user_id, 'small'),
                $.make('span', { className: 'NB-team-picker-name', dir: 'auto' }, m.user_id == me ? gettext('You') : m.username),
                detail && $.make('span', { className: 'NB-team-picker-detail' }, detail),
                is && this.icon_el('check', 'NB-team-picker-check')
            ]));
        }, this));

        var due_chips = [
            ['', gettext('No date')],
            ['today', gettext('Today')],
            ['tomorrow', gettext('Tomorrow')],
            ['monday', gettext('Monday')],
            ['pick', gettext('Pick a date')]
        ];
        var $due_field = $.make('div', { className: 'NB-team-picker-field' }, [
            $.make('div', { className: 'NB-team-picker-label' }, gettext('Due')),
            $.make('div', { className: 'NB-team-chips', role: 'radiogroup' }, _.map(due_chips, _.bind(function (d) {
                var on = (this.pick_due_choice || '') === d[0];
                return $.make('button', {
                    type: 'button',
                    role: 'radio',
                    'aria-checked': on ? 'true' : 'false',
                    className: 'NB-team-chip' + (on ? ' NB-active' : ''),
                    'data-action': 'pick-due',
                    'data-due': d[0]
                }, d[1]);
            }, this)).concat(this.pick_due_choice === 'pick' ? [
                $.make('input', {
                    type: 'date',
                    className: 'NB-team-date',
                    value: this.pick_due_date || rules.local_ymd(),
                    'aria-label': gettext('Due date')
                })
            ] : []))
        ]);

        var $note_field = $.make('div', { className: 'NB-team-picker-field' }, [
            $.make('div', { className: 'NB-team-picker-label' }, gettext('Note')),
            $.make('textarea', {
                className: 'NB-team-picker-note',
                rows: 2,
                maxlength: 500,
                placeholder: gettext('Optional. What should they look at?')
            }, this.pick_note || '')
        ]);

        var $foot;
        if (this.pick_confirm && chosen_member && ts.assignee) {
            var current_name = rules.person_name(ts.assignee, members, me, NEWSBLUR.assets.team_former_readers);
            $foot = $.make('div', { className: 'NB-team-confirm-inline' }, [
                this.icon_el('warning'),
                $.make('span', interpolate(gettext('This story is with %(current)s. Assign it to %(next)s instead?'), {
                    current: current_name,
                    next: chosen_member.username
                }, true)),
                $.make('span', { className: 'NB-team-pop-buttons' }, [
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'pick-confirm-cancel' }, gettext('Cancel')),
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green', 'data-action': 'pick-go' },
                        interpolate(gettext('Assign to %(name)s'), { name: chosen_member.username }, true))
                ])
            ]);
        } else {
            var hint = chosen_member ?
                (chosen_member.user_id == me ?
                    gettext('Assigned to yourself.') :
                    interpolate(gettext('%(name)s is told right away, by their own notification choices.'), { name: chosen_member.username }, true)) :
                gettext('Pick a teammate.');
            $foot = $.make('div', { className: 'NB-team-pop-foot' }, [
                $.make('span', { className: 'NB-team-pop-hint' }, hint),
                $.make('span', { className: 'NB-team-pop-buttons' }, _.compact([
                    ts.assignee && $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'unassign' }, gettext('Clear')),
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'close-pop' }, gettext('Cancel')),
                    $.make('button', _.extend({
                        type: 'button',
                        className: 'NB-modal-submit-button NB-modal-submit-green NB-team-pick-go' + (chosen_member ? '' : ' NB-disabled'),
                        'data-action': 'pick-go'
                    }, chosen_member ? {} : { disabled: 'disabled' }), gettext('Assign'))
                ]))
            ]);
        }

        var quiet_text = left_out.length ?
            interpolate(gettext('%(names)s don\'t get %(folder)s, so they aren\'t offered.'), {
                names: rules.list_names(_.pluck(left_out, 'username'), document.documentElement.lang || 'en'),
                folder: folder_name
            }, true) :
            interpolate(gettext('Everyone who gets %(folder)s is offered.'), { folder: folder_name }, true);

        return $.make('div', { className: 'NB-team-pop NB-team-pop-picker NB-team-pop-wide NB-team-appear', role: 'dialog', 'aria-label': gettext('Assign this story') }, _.compact([
            $.make('div', { className: 'NB-team-pop-title' }, gettext('Assign this story')),
            $.make('div', { className: 'NB-team-picker-people', role: 'listbox', 'aria-label': gettext('Teammates') }, people_rows),
            $.make('div', { className: 'NB-team-pop-quiet' }, quiet_text),
            $due_field,
            $note_field,
            this.pop_error && $.make('div', { className: 'NB-team-pop-error', role: 'alert' }).text(this.pop_error),
            $foot
        ]));
    },

    // team_story_view.js: Step 22 compact language popover for team-cached story translation.
    render_translate_pop: function () {
        var lib = NEWSBLUR.team_search_ai;
        var languages = lib ? lib.supported_languages(this.translate_languages) : [];
        var cached_map = {};
        _.each(this.translate_cached || [], function (tr) {
            if (tr && tr.target_language) cached_map[tr.target_language] = tr;
        });
        var rows = _.map(languages, _.bind(function (lang) {
            var is_cached = !!cached_map[lang.code];
            var is_active = this.active_translation && this.active_translation.target_language === lang.code;
            return $.make('button', {
                type: 'button',
                role: 'menuitem',
                className: 'NB-team-menu-item NB-team-translate-lang-item' + (is_active ? ' NB-active' : ''),
                'data-action': 'translate-pick',
                'data-lang': lang.code,
                disabled: !!this.translate_loading
            }, _.compact([
                $.make('span', { className: 'NB-team-translate-lang-name' }).text(lang.name),
                is_cached && $.make('span', { className: 'NB-team-translate-cached-pill' }, gettext('Cached')),
                is_active && this.icon_el('check', 'NB-team-menu-check')
            ]));
        }, this));

        return $.make('div', {
            className: 'NB-team-pop NB-team-pop-translate NB-team-appear',
            role: 'dialog',
            'aria-label': gettext('Translate for team')
        }, _.compact([
            $.make('div', { className: 'NB-team-pop-title' }, gettext('Translate for team')),
            $.make('div', { className: 'NB-team-pop-quiet' }, gettext('Cached once per language for your whole team.')),
            this.translate_loading && $.make('div', { className: 'NB-team-pop-quiet' }, gettext('Translating story...')),
            this.pop_error && $.make('div', { className: 'NB-team-pop-error', role: 'alert' }).text(this.pop_error),
            $.make('div', { className: 'NB-team-menu NB-team-translate-menu', role: 'menu' }, rows)
        ]));
    },

    // team_story_view.js: Step 25 compact popover for pushing a visible team story to configured connectors.
    render_push_pop: function () {
        var lib = NEWSBLUR.team_integrations;
        var connectors = lib ? lib.enabled_connectors(this.push_connectors || []) : [];
        var selected_id = this.push_selected_id;
        var has_selected = _.any(connectors, function (c) { return c.id == selected_id; });
        var pushes = Array.isArray(this.push_history) ? this.push_history : [];
        var body_nodes = [
            $.make('div', { className: 'NB-team-pop-title' }, gettext('Send story to integration'))
        ];

        if (this.push_loading && !this.push_connectors_loaded) {
            body_nodes.push($.make('div', { className: 'NB-team-pop-quiet' }, gettext('Loading connectors...')));
        } else if (!connectors.length) {
            body_nodes.push($.make('div', { className: 'NB-team-pop-quiet NB-team-push-empty' },
                gettext('No enabled connectors yet. Configure Jira, Linear, Asana, Trello, Notion, Google Sheets, Salesforce, or HubSpot in Team Integrations.')));
            body_nodes.push($.make('div', { className: 'NB-team-pop-foot' }, [
                $.make('span', { className: 'NB-team-pop-hint' }, ''),
                $.make('span', { className: 'NB-team-pop-buttons' }, [
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'close-pop' }, gettext('Close')),
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green NB-team-push-open-int', 'data-action': 'push-open-integrations' }, gettext('Open Integrations'))
                ])
            ]));
        } else {
            var connector_rows = _.map(connectors, _.bind(function (conn) {
                var active = conn.id == selected_id;
                return $.make('button', {
                    type: 'button',
                    role: 'option',
                    'aria-selected': active ? 'true' : 'false',
                    className: 'NB-team-picker-person NB-team-push-connector-item' + (active ? ' NB-active' : ''),
                    'data-action': 'push-select',
                    'data-connector-id': String(conn.id),
                    disabled: !!this.push_sending
                }, _.compact([
                    this.icon_el('plug'),
                    $.make('span', { className: 'NB-team-picker-name', dir: 'auto' }).text(conn.name),
                    $.make('span', { className: 'NB-team-translate-cached-pill NB-team-push-provider-pill' }).text(conn.provider_label || conn.provider),
                    active && this.icon_el('check', 'NB-team-picker-check')
                ]));
            }, this));

            body_nodes.push($.make('div', {
                className: 'NB-team-picker-people NB-team-push-connectors',
                role: 'listbox',
                'aria-label': gettext('Connectors')
            }, connector_rows));

            body_nodes.push($.make('div', { className: 'NB-team-picker-field' }, [
                $.make('div', { className: 'NB-team-picker-label' }, gettext('Note (optional)')),
                $.make('textarea', {
                    className: 'NB-team-picker-note NB-team-push-note',
                    rows: 2,
                    maxlength: lib ? lib.MAX_PUSH_NOTE_LENGTH : 1000,
                    placeholder: gettext('Optional context included in the created issue, card, or note…'),
                    disabled: !!this.push_sending
                }).text(this.push_note || '')
            ]));

            if (this.push_notice) {
                body_nodes.push($.make('div', { className: 'NB-team-push-notice', role: 'status' }).text(this.push_notice));
            }
            if (this.pop_error) {
                body_nodes.push($.make('div', { className: 'NB-team-pop-error', role: 'alert' }).text(this.pop_error));
            }

            body_nodes.push($.make('div', { className: 'NB-team-pop-foot' }, [
                $.make('span', { className: 'NB-team-pop-hint' }, gettext('Creates a linked item in the chosen tool.')),
                $.make('span', { className: 'NB-team-pop-buttons' }, [
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'close-pop' }, gettext('Cancel')),
                    $.make('button', _.extend({
                        type: 'button',
                        className: 'NB-modal-submit-button NB-modal-submit-green NB-team-push-submit' + (has_selected && !this.push_sending ? '' : ' NB-disabled'),
                        'data-action': 'push-send'
                    }, has_selected && !this.push_sending ? {} : { disabled: 'disabled' }), this.push_sending ? gettext('Sending…') : gettext('Send'))
                ])
            ]));
        }

        if (pushes.length) {
            var history_rows = _.map(pushes.slice(0, 5), _.bind(function (p) {
                var badge = lib ? lib.push_status_badge(p) : { tone: p.status === 'ok' ? 'good' : 'bad', label: p.status };
                var ext_url = lib ? lib.safe_external_url(p.external_url) : '';
                return $.make('div', { className: 'NB-team-push-history-row' }, _.compact([
                    $.make('span', { className: 'NB-team-push-history-name', dir: 'auto' }).text(p.connector_name || p.provider),
                    $.make('span', { className: 'NB-team-admin-status-pill NB-status-' + badge.tone }).text(badge.label),
                    ext_url ? $.make('a', {
                        className: 'NB-team-push-external-link',
                        href: ext_url,
                        target: '_blank',
                        rel: 'noopener'
                    }).text(p.external_id || gettext('Open item'))
                        : (p.external_id ? $.make('code', { className: 'NB-team-push-external-id', dir: 'ltr' }).text(p.external_id) : null),
                    p.status !== 'ok' && p.error && $.make('span', { className: 'NB-team-push-history-err' }).text(p.error)
                ]));
            }, this));
            body_nodes.push($.make('div', { className: 'NB-team-push-history' }, [
                $.make('div', { className: 'NB-team-picker-label' }, gettext('Sent items for this story'))
            ].concat(history_rows)));
        }

        return $.make('div', {
            className: 'NB-team-pop NB-team-pop-push NB-team-pop-wide NB-team-appear',
            role: 'dialog',
            'aria-label': gettext('Send story to integration')
        }, _.compact(body_nodes));
    },

    render_translation_box: function () {
        if (!this.active_translation || !NEWSBLUR.team_search_ai) return null;
        var tr = this.active_translation;
        var safe_html = NEWSBLUR.team_search_ai.sanitize_ai_html(tr.translated_html || '');
        var $body = $.make('div', { className: 'NB-team-story-translation-body', dir: 'auto' });
        if ($body.html) $body.html(safe_html);
        else $body.text(safe_html);

        return $.make('div', { className: 'NB-team-story-translation NB-team-appear' }, _.compact([
            $.make('div', { className: 'NB-team-story-translation-head' }, [
                $.make('span', { className: 'NB-team-story-translation-title-wrap' }, _.compact([
                    this.icon_el('translate'),
                    $.make('b', { dir: 'auto' }).text(tr.translated_title || ''),
                    $.make('span', { className: 'NB-team-translate-cached-pill' }).text(
                        this.active_translation_cached
                            ? interpolate(gettext('%(lang)s · Team cache'), { lang: tr.target_language_name || tr.target_language }, true)
                            : (tr.target_language_name || tr.target_language)
                    )
                ])),
                $.make('button', {
                    type: 'button',
                    className: 'NB-team-link',
                    'data-action': 'translate-close'
                }, gettext('Hide translation'))
            ]),
            $body
        ]));
    },

    render_team_note: function () {
        if (this.is_private_story()) return null;
        var note = this.model.get('user_notes');
        if (!note && !this.editing_note) return null;
        var rules = NEWSBLUR.team_story_state;
        var by = this.model.get('team_notes_by');
        var now_sec = Math.floor(Date.now() / 1000);

        if (this.editing_note) {
            return $.make('div', { className: 'NB-team-note NB-team-note-editing' }, [
                $.make('div', { className: 'NB-team-note-head' }, [this.icon_el('note'), $.make('b', gettext('Team note'))]),
                $.make('textarea', {
                    className: 'NB-team-composer-input NB-team-note-input',
                    rows: 3,
                    'aria-label': gettext('Team note')
                }, note || ''),
                $.make('div', { className: 'NB-team-composer-foot' }, [
                    $.make('span', { className: 'NB-team-pop-hint' }, gettext('Anyone on the team can edit it. Teammates see who edited it last.')),
                    $.make('span', { className: 'NB-team-pop-buttons' }, [
                        $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'cancel-edit' }, gettext('Cancel')),
                        $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green', 'data-action': 'save-note' }, gettext('Save'))
                    ])
                ])
            ]);
        }

        var $by = null;
        if (by && by.user_id) {
            var editor = rules.person_name(by.user_id, this.members(), NEWSBLUR.Globals.user_id, NEWSBLUR.assets.team_former_readers);
            var when = by.at ? rules.relative_time(now_sec - by.at) : '';
            $by = $.make('span', { className: 'NB-team-note-by' }, [
                this.face_el(by.user_id, 'small'),
                document.createTextNode(when ?
                    interpolate(gettext('Edited by %(name)s %(when)s'), { name: editor, when: when }, true) :
                    interpolate(gettext('Edited by %(name)s'), { name: editor }, true))
            ]);
        }
        return $.make('div', { className: 'NB-team-note' }, [
            $.make('div', { className: 'NB-team-note-head' }, _.compact([
                this.icon_el('note'),
                $.make('b', gettext('Team note')),
                $by,
                $.make('button', { type: 'button', className: 'NB-team-link', 'data-action': 'edit-note' }, gettext('Edit'))
            ])),
            $.make('div', { className: 'NB-team-note-text', dir: 'auto' }, note)
        ]);
    },

    open_composer: function (e) {
        if (e) e.preventDefault();
        this.composer_open = true;
        this.render();
        var $input = this.$('.NB-team-composer-new .NB-team-composer-input');
        if ($input.length && $input[0].focus) $input[0].focus();
    },

    render_thread: function () {
        var ts = this.team_story();
        var thread = Array.isArray(ts.comment_thread) ? ts.comment_thread : [];
        var has_more = !!ts.comment_thread_more;
        var folder_name = this.folder_name();
        var me = NEWSBLUR.Globals.user_id;
        var has_draft = !!(this.draft_text && this.draft_text.trim());

        // team_story_view.js: S10 Quiet Stream — collapse 0-comment stories to a quiet single-line trigger until clicked.
        if (!thread.length && !has_more && !this.composer_open && !has_draft && !this.draft_highlight && !this.send_error) {
            return $.make('div', { className: 'NB-team-thread NB-team-thread-collapsed', 'data-anchor': 'thread' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-team-thread-add-trigger',
                    'data-action': 'open-composer',
                    title: interpolate(gettext('Only teammates who get %(folder)s see what you write here.'), { folder: folder_name }, true)
                }, [
                    this.icon_el('comment'),
                    $.make('span', interpolate(gettext('Comment for %(folder)s…'), { folder: folder_name }, true))
                ])
            ]);
        }

        var $earlier = has_more ? $.make('button', {
            type: 'button',
            className: 'NB-team-thread-earlier',
            'data-action': 'show-earlier'
        }, [
            this.icon_el('caret-up'),
            document.createTextNode(this.loading_earlier ? gettext('Loading earlier comments…') : gettext('Earlier comments'))
        ]) : null;

        var comment_els = _.map(thread, _.bind(this.render_comment, this));

        var $error = this.send_error ? $.make('div', { className: 'NB-team-composer-error', role: 'alert' }, [
            this.icon_el('warning'),
            $.make('span', this.send_error)
        ]) : null;

        var $hl_draft = this.draft_highlight ? $.make('div', { className: 'NB-team-composer-highlight' }, [
            this.icon_el('highlight'),
            $.make('span', this.draft_highlight),
            $.make('button', { type: 'button', className: 'NB-team-comment-action', 'data-action': 'clear-highlight' }, gettext('Remove'))
        ]) : null;

        var $composer = $.make('div', { className: 'NB-team-composer NB-team-composer-new' + (has_draft ? ' NB-has-draft' : '') + (this.send_error ? ' NB-team-composer-failed' : '') }, [
            this.face_el(me, 'small'),
            $.make('div', { className: 'NB-team-composer-box' }, _.compact([
                $hl_draft,
                $.make('div', { className: 'NB-team-composer-inline' }, [
                    $.make('textarea', {
                        className: 'NB-team-composer-input',
                        rows: has_draft ? 2 : 1,
                        placeholder: interpolate(gettext('Comment for %(folder)s…'), { folder: folder_name }, true),
                        'aria-label': gettext('Comment for the team')
                    }, this.draft_text || ''),
                    $.make('button', _.extend({
                        type: 'button',
                        className: 'NB-team-post-quiet NB-team-post' + (has_draft ? '' : ' NB-disabled'),
                        'data-action': 'post-comment'
                    }, has_draft ? {} : { disabled: 'disabled' }), gettext('Post'))
                ]),
                $.make('div', { className: 'NB-team-mention-slot' }),
                has_draft && $.make('div', { className: 'NB-team-composer-foot' }, [
                    $.make('span', { className: 'NB-team-pop-hint' }, [
                        this.icon_el('lock'),
                        document.createTextNode(' ' + interpolate(gettext('Only teammates who get %(folder)s see it.'), { folder: folder_name }, true))
                    ])
                ])
            ]))
        ]);

        var $thread = $.make('div', { className: 'NB-team-thread NB-team-thread-quiet', 'data-anchor': 'thread' }, _.compact([
            $earlier
        ].concat(comment_els, [$error, $composer])));

        if (this.mention_state) {
            this.render_mention_picker($thread);
        }
        return $thread;
    },

    render_comment: function (c) {
        var rules = NEWSBLUR.team_story_state;
        var members = this.members();
        var me = NEWSBLUR.Globals.user_id;
        var former = NEWSBLUR.assets.team_former_readers;
        var now_sec = Math.floor(Date.now() / 1000);
        var author = rules.person_info(c.user_id, members, me, former);
        var own = c.user_id == me;

        if (c.removed) {
            var removed_text = c.removed_by && c.removed_by != c.user_id ?
                interpolate(gettext('Removed by %(name)s.'), {
                    name: rules.person_name(c.removed_by, members, me, former)
                }, true) :
                gettext('Removed.');
            return $.make('div', { className: 'NB-team-comment NB-team-comment-removed', 'data-comment': c.id }, [
                this.face_el(c.user_id),
                $.make('div', { className: 'NB-team-comment-body' }, [
                    $.make('div', { className: 'NB-team-comment-text' }, removed_text)
                ])
            ]);
        }

        var mentions_me = Array.isArray(c.mentions) && _.contains(c.mentions, me);
        var confirming = this.confirm === 'delete:' + c.id;
        var editing = this.editing_comment_id === c.id;
        var actions = [];
        if (own) {
            actions.push($.make('button', { type: 'button', className: 'NB-team-comment-action', 'data-action': 'edit-comment', 'data-comment': c.id }, gettext('Edit')));
            actions.push($.make('button', { type: 'button', className: 'NB-team-comment-action', 'data-action': 'delete-comment', 'data-comment': c.id }, gettext('Delete')));
        } else if (this.is_manager()) {
            actions.push($.make('button', { type: 'button', className: 'NB-team-comment-action', 'data-action': 'delete-comment', 'data-comment': c.id }, gettext('Delete')));
        }

        var when = c.created_at ? rules.relative_time(now_sec - c.created_at) : '';
        if (c.edited_at) {
            when = when ? interpolate(gettext('%(when)s, edited'), { when: when }, true) : gettext('edited');
        }

        var $body;
        if (editing) {
            $body = $.make('div', { className: 'NB-team-composer-box NB-team-editing' }, [
                $.make('textarea', {
                    className: 'NB-team-composer-input',
                    rows: 2,
                    'aria-label': gettext('Edit your comment')
                }, c.text || ''),
                $.make('div', { className: 'NB-team-composer-foot' }, [
                    $.make('span', { className: 'NB-team-pop-hint' }, gettext('Teammates see that it was edited.')),
                    $.make('span', { className: 'NB-team-pop-buttons' }, [
                        $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'cancel-edit' }, gettext('Cancel')),
                        $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green', 'data-action': 'save-edit', 'data-comment': c.id }, gettext('Save'))
                    ])
                ])
            ]);
        } else {
            var segs = rules.parse_mentions(c.text || '', members, me);
            var text_nodes = _.map(segs, function (seg) {
                if (seg.type === 'mention') {
                    return $.make('span', {
                        className: 'NB-team-mention' + (seg.is_you ? ' NB-team-mention-you' : '') + (seg.active ? '' : ' NB-team-mention-gone')
                    }, seg.text);
                }
                return document.createTextNode(seg.text);
            });
            $body = $.make('div', { className: 'NB-team-comment-text', dir: 'auto' }, text_nodes);
        }

        var $highlight = c.highlight ? $.make('blockquote', { className: 'NB-team-comment-highlight-quote', dir: 'auto' }, c.highlight) : null;

        var $confirm = confirming ? $.make('div', { className: 'NB-team-confirm-inline NB-team-appear' }, [
            this.icon_el('warning'),
            $.make('span', own ?
                gettext('Delete your comment?') :
                interpolate(gettext('Delete %(name)s\'s comment? It shows as removed by you.'), { name: author.name }, true)),
            $.make('span', { className: 'NB-team-pop-buttons' }, [
                $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'cancel-confirm' }, gettext('Cancel')),
                $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-red', 'data-action': 'delete-yes', 'data-comment': c.id }, gettext('Delete'))
            ])
        ]) : null;

        return $.make('div', {
            className: 'NB-team-comment' +
                (own ? ' NB-team-comment-own' : '') +
                (mentions_me ? ' NB-team-comment-mentions-you' : '') +
                (author.former ? ' NB-team-comment-former' : '') +
                (confirming ? ' NB-team-comment-confirming' : '') +
                (!editing && !$highlight ? ' NB-team-comment-inline' : ''),
            'data-comment': c.id
        }, [
            this.face_el(c.user_id, 'small'),
            $.make('div', { className: 'NB-team-comment-body' }, _.compact([
                !editing && !$highlight ?
                    $.make('div', { className: 'NB-team-comment-line' }, _.compact([
                        $.make('span', { className: 'NB-team-comment-name', dir: 'auto' }, author.cap_name),
                        author.former && $.make('span', { className: 'NB-team-comment-former-label' }, gettext('no longer on the team')),
                        mentions_me && $.make('span', { className: 'NB-team-comment-tag' }, gettext('Mentions you')),
                        $.make('span', { className: 'NB-team-comment-text', dir: 'auto' }, text_nodes),
                        when && $.make('span', { className: 'NB-team-comment-time' }, when),
                        actions.length && $.make('span', { className: 'NB-team-comment-actions' }, actions)
                    ])) :
                    $.make('div', { className: 'NB-team-comment-meta' }, _.compact([
                        $.make('span', { className: 'NB-team-comment-name', dir: 'auto' }, author.cap_name),
                        author.former && $.make('span', { className: 'NB-team-comment-former-label' }, gettext('no longer on the team')),
                        when && $.make('span', { className: 'NB-team-comment-time' }, when),
                        mentions_me && $.make('span', { className: 'NB-team-comment-tag' }, gettext('Mentions you')),
                        actions.length && !editing && $.make('span', { className: 'NB-team-comment-actions' }, actions)
                    ])),
                (editing || $highlight) && $highlight,
                (editing || $highlight) && $body,
                $confirm
            ]))
        ]);
    },

    mention_candidates: function () {
        if (!this.mention_state) return [];
        var q = (this.mention_state.query || '').toLowerCase();
        var me = NEWSBLUR.Globals.user_id;
        return _.filter(this.site_viewers(), function (m) {
            return m.user_id != me && (m.username || '').toLowerCase().indexOf(q) === 0;
        });
    },

    render_mention_picker: function ($root) {
        var $slot = ($root || this.$el).find('.NB-team-mention-slot');
        if (!$slot.length) return;
        $slot.empty();
        if (!this.mention_state) {
            this.set_header_overflow(!!this.open_pop);
            return;
        }
        var candidates = this.mention_candidates();
        if (this.mention_index >= candidates.length) this.mention_index = 0;
        var folder = NEWSBLUR.assets.team_folder_for_site(this.model.get('story_feed_id'));
        var folder_name = this.folder_name();
        var present = folder && folder.id ?
            NEWSBLUR.team_story_state.presence_for_folder(folder.id, NEWSBLUR.assets.team_presence, NEWSBLUR.Globals.user_id, Math.floor(Date.now() / 1000), folder.read_mode) : [];

        var $pop = $.make('div', {
            className: 'NB-team-pop NB-team-pop-mention NB-team-appear',
            role: 'listbox',
            'aria-label': gettext('Mention a teammate')
        }, _.compact([].concat(
            candidates.length ? _.map(candidates, _.bind(function (m, i) {
                var active = i === this.mention_index;
                return $.make('button', {
                    type: 'button',
                    role: 'option',
                    'aria-selected': active ? 'true' : 'false',
                    className: 'NB-team-mention-choice' + (active ? ' NB-active' : ''),
                    'data-action': 'pick-mention',
                    'data-username': m.username
                }, _.compact([
                    this.face_el(m.user_id, 'small'),
                    $.make('span', { dir: 'auto' }, m.username),
                    _.contains(present, m.user_id) && $.make('span', { className: 'NB-team-picker-detail' }, gettext('Reading now'))
                ]));
            }, this)) : [
                $.make('div', { className: 'NB-team-pop-quiet' },
                    interpolate(gettext('Nobody who gets %(folder)s starts with "%(query)s".'), {
                        folder: folder_name,
                        query: this.mention_state.query
                    }, true))
            ],
            [$.make('div', { className: 'NB-team-pop-quiet' }, interpolate(gettext('Only teammates who get %(folder)s.'), { folder: folder_name }, true))]
        )));
        $slot.append($pop);
        this.set_header_overflow(true);
        this.bind_pop_dismiss();
    },

    // ============
    // = Actions  =
    // ============

    apply_team_story: function (next_state) {
        var current = this.model.get('team_story') || {};
        var merged = _.extend({}, next_state || {});
        if (!merged.comment_thread && current.comment_thread) {
            merged.comment_thread = current.comment_thread;
            if (current.comment_thread_more) merged.comment_thread_more = true;
        }
        this.model.set('team_story', _.isEmpty(merged) ? null : merged);
    },

    press_claim: function (e) {
        e.preventDefault();
        if (this.busy) return;
        this.busy = true;
        NEWSBLUR.assets.team_story_action('claim', {
            story_hash: this.model.get('story_hash')
        }, _.bind(function (res) {
            this.busy = false;
            if (res && res.code > 0) {
                this.apply_team_story(res.team_story);
            } else if (res && res.reason === 'claimed' && res.claimed_by) {
                var ts = _.clone(this.team_story());
                ts.claimed_by = res.claimed_by;
                this.model.set('team_story', ts);
                this.confirm = 'take';
                this.render();
            }
        }, this), _.bind(function () { this.busy = false; }, this));
    },

    press_release: function (e) {
        e.preventDefault();
        if (this.busy) return;
        this.busy = true;
        NEWSBLUR.assets.team_story_action('release', {
            story_hash: this.model.get('story_hash')
        }, _.bind(function (res) {
            this.busy = false;
            if (res && res.code > 0) this.apply_team_story(res.team_story);
        }, this), _.bind(function () { this.busy = false; }, this));
    },

    ask_take: function (e) {
        e.preventDefault();
        this.open_pop = null;
        this.confirm = this.confirm === 'take' ? null : 'take';
        this.render();
    },

    confirm_take: function (e) {
        e.preventDefault();
        if (this.busy) return;
        this.busy = true;
        this.confirm = null;
        NEWSBLUR.assets.team_story_action('claim', {
            story_hash: this.model.get('story_hash'),
            take: 1
        }, _.bind(function (res) {
            this.busy = false;
            if (res && res.code > 0) this.apply_team_story(res.team_story);
        }, this), _.bind(function () { this.busy = false; this.render(); }, this));
    },

    cancel_confirm: function (e) {
        e.preventDefault();
        this.confirm = null;
        this.render();
    },

    toggle_pop: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var pop = $(e.currentTarget).attr('data-pop');
        this.pop_error = null;
        this.pick_confirm = false;
        if (this.open_pop === pop) {
            this.open_pop = null;
        } else {
            this.open_pop = pop;
            if (pop === 'assign') {
                var ts = this.team_story();
                this.pick_person_id = ts.assignee || null;
                this.pick_note = ts.note || '';
                this.pick_due_choice = ts.due ? 'pick' : '';
                this.pick_due_date = ts.due || '';
            } else if (pop === 'translate') {
                this.load_story_translations();
            } else if (pop === 'push') {
                this.push_notice = null;
                this.load_story_push_context();
            }
        }
        this.render();
    },

    load_story_translations: function () {
        var team = this.team();
        var sh = this.model.get('story_hash');
        if (!team || !team.team_id || !sh || !NEWSBLUR.assets.load_team_story_translations) return;
        NEWSBLUR.assets.load_team_story_translations(team.team_id, sh, _.bind(function (res) {
            if (!res || res.code < 0) return;
            if (_.isArray(res.languages) && res.languages.length) this.translate_languages = res.languages;
            if (_.isArray(res.translations)) this.translate_cached = res.translations;
            if (this.open_pop === 'translate') this.render();
        }, this));
    },

    press_translate_pick: function (e) {
        e.preventDefault();
        var team = this.team();
        var lang = $(e.currentTarget).attr('data-lang');
        var sh = this.model.get('story_hash');
        if (!team || !team.team_id || !lang || !sh || this.translate_loading || !NEWSBLUR.assets.translate_team_story) return;
        this.translate_loading = true;
        this.pop_error = null;
        this.render();
        var done_fail = _.bind(function (res) {
            this.translate_loading = false;
            this.pop_error = (res && res.message) || gettext('Couldn\'t translate this story right now.');
            this.render();
        }, this);
        NEWSBLUR.assets.translate_team_story(team.team_id, {
            story_hash: sh,
            target_language: lang,
            feed_id: this.model.get('story_feed_id') || ''
        }, _.bind(function (res) {
            if (!res || res.code < 0) return done_fail(res);
            this.translate_loading = false;
            this.open_pop = null;
            this.active_translation = res.translation || null;
            this.active_translation_cached = !!res.cached;
            if (res.translation) {
                this.translate_cached = _.reject(this.translate_cached || [], function (t) {
                    return t.target_language === res.translation.target_language;
                }).concat([res.translation]);
            }
            this.render();
        }, this), done_fail);
    },

    close_translation_box: function (e) {
        if (e) e.preventDefault();
        this.active_translation = null;
        this.active_translation_cached = false;
        this.render();
    },

    // team_story_view.js: Step 25 connector loading and story push handlers.
    load_story_push_context: function () {
        var team = this.team();
        var sh = this.model.get('story_hash');
        var lib = NEWSBLUR.team_integrations;
        if (!team || !team.team_id || !sh || !lib) return;

        var apply_connectors = _.bind(function (list) {
            var enabled = lib.enabled_connectors(list || []);
            this.push_connectors = enabled;
            this.push_connectors_loaded = true;
            if (!_.any(enabled, function (c) { return c.id == this.push_selected_id; }, this)) {
                this.push_selected_id = enabled.length ? enabled[0].id : null;
            }
        }, this);

        var cache = NEWSBLUR.assets.team_connectors_cache;
        if (cache && cache.team_id == team.team_id && _.isArray(cache.connectors)) {
            apply_connectors(cache.connectors);
        }

        if (NEWSBLUR.assets.load_team_integrations) {
            this.push_loading = !this.push_connectors_loaded;
            NEWSBLUR.assets.load_team_integrations(team.team_id, _.bind(function (res) {
                this.push_loading = false;
                if (res && res.code > 0 && _.isArray(res.connectors)) {
                    NEWSBLUR.assets.team_connectors_cache = { team_id: team.team_id, connectors: res.connectors };
                    apply_connectors(res.connectors);
                }
                if (this.open_pop === 'push') this.render();
            }, this), _.bind(function () {
                this.push_loading = false;
                if (this.open_pop === 'push') this.render();
            }, this));
        }

        if (NEWSBLUR.assets.load_team_connector_pushes) {
            NEWSBLUR.assets.load_team_connector_pushes(team.team_id, { story_hash: sh }, _.bind(function (res) {
                if (res && res.code > 0 && _.isArray(res.pushes)) {
                    this.push_history = res.pushes;
                    this.render();
                }
            }, this));
        }
    },

    press_push_select: function (e) {
        e.preventDefault();
        var cid = parseInt($(e.currentTarget).attr('data-connector-id'), 10);
        if (!isNaN(cid) && cid > 0) {
            this.push_selected_id = cid;
            this.pop_error = null;
            this.push_notice = null;
            this.render();
        }
    },

    change_push_note: function (e) {
        this.push_note = $(e.currentTarget).val();
    },

    press_push_send: function (e) {
        e.preventDefault();
        var team = this.team();
        var sh = this.model.get('story_hash');
        var lib = NEWSBLUR.team_integrations;
        if (!team || !team.team_id || !sh || !lib || this.push_sending || !NEWSBLUR.assets.push_team_story_to_connector) return;
        var check = lib.validate_story_push(this.push_selected_id, sh, this.push_note);
        if (!check.valid) {
            this.pop_error = check.error;
            this.render();
            return;
        }
        this.push_sending = true;
        this.pop_error = null;
        this.push_notice = null;
        this.render();
        var done_fail = _.bind(function (res) {
            this.push_sending = false;
            if (res && res.push) {
                this.push_history = [res.push].concat(_.reject(this.push_history || [], function (p) { return p.id === res.push.id; }));
            }
            this.pop_error = (res && res.message) || (res && res.push && res.push.error) || gettext('Couldn\'t send this story right now.');
            this.render();
        }, this);
        NEWSBLUR.assets.push_team_story_to_connector(
            team.team_id,
            check.normalized.connector_id,
            check.normalized.story_hash,
            check.normalized.note,
            _.bind(function (res) {
                if (!res || res.code < 0) return done_fail(res);
                this.push_sending = false;
                this.push_note = '';
                if (_.isArray(res.pushes)) {
                    this.push_history = res.pushes;
                } else if (res.push) {
                    this.push_history = [res.push].concat(this.push_history || []);
                }
                var created_id = res.push && res.push.external_id;
                var conn_name = (res.push && res.push.connector_name) || gettext('connector');
                this.push_notice = created_id
                    ? interpolate(gettext('Sent to %(connector)s (%(id)s).'), { connector: conn_name, id: created_id }, true)
                    : interpolate(gettext('Sent to %(connector)s.'), { connector: conn_name }, true);
                this.render();
            }, this),
            done_fail
        );
    },

    press_open_integrations: function (e) {
        e.preventDefault();
        this.open_pop = null;
        this.render();
        if (NEWSBLUR.reader && NEWSBLUR.reader.open_team_modal) {
            NEWSBLUR.reader.open_team_modal({ tab: 'integrations' });
        }
    },

    close_pop: function (e) {
        if (e) e.preventDefault();
        this.open_pop = null;
        this.pop_error = null;
        this.pick_confirm = false;
        this.render();
    },

    press_status: function (e) {
        e.preventDefault();
        var new_status = $(e.currentTarget).attr('data-status');
        this.open_pop = null;
        this.render();
        NEWSBLUR.assets.team_story_action('status', {
            story_hash: this.model.get('story_hash'),
            status: new_status
        }, _.bind(function (res) {
            if (res && res.code > 0) {
                this.apply_team_story(res.team_story);
                // team_story_view.js: per Q2, Done and Ignored also mark the story read on the server.
                if (new_status === 'done' || new_status === 'ignored') {
                    this.model.set('read_status', 1);
                }
            }
        }, this));
    },

    press_must_read: function (e) {
        e.preventDefault();
        var on = $(e.currentTarget).attr('data-action') === 'flag';
        NEWSBLUR.assets.team_story_action('must_read', {
            story_hash: this.model.get('story_hash'),
            on: on ? 1 : 0
        }, _.bind(function (res) {
            if (res && res.code > 0) this.apply_team_story(res.team_story);
        }, this));
    },

    press_ack: function (e) {
        e.preventDefault();
        NEWSBLUR.assets.team_story_action('acknowledge', {
            story_hash: this.model.get('story_hash')
        }, _.bind(function (res) {
            if (res && res.code > 0) this.apply_team_story(res.team_story);
        }, this));
    },

    press_react: function (e) {
        e.preventDefault();
        var emoji = $(e.currentTarget).attr('data-reaction');
        this.toggle_reaction(emoji);
    },

    toggle_reaction: function (emoji) {
        if (!emoji) return;
        var reactions = this.team_story().reactions || {};
        var mine = _.contains(reactions[emoji] || [], NEWSBLUR.Globals.user_id);
        this.pop_error = null;
        NEWSBLUR.assets.team_story_action('react', {
            story_hash: this.model.get('story_hash'),
            reaction: emoji,
            on: mine ? 0 : 1
        }, _.bind(function (res) {
            if (res && res.code > 0) {
                this.open_pop = null;
                this.apply_team_story(res.team_story);
            } else if (res && res.message) {
                this.pop_error = res.message;
                this.render();
            }
        }, this));
    },

    switch_emoji_tab: function (e) {
        e.preventDefault();
        this.emoji_tab = $(e.currentTarget).attr('data-tab');
        this.render();
    },

    submit_custom_emoji: function (e) {
        e.preventDefault();
        var val = _.string.trim(this.$('.NB-team-emoji-custom-input').val() || '');
        if (!val) return;
        this.toggle_reaction(val);
    },

    pick_person: function (e) {
        e.preventDefault();
        this.pick_person_id = parseInt($(e.currentTarget).attr('data-person'), 10);
        this.pick_confirm = false;
        this.pop_error = null;
        this.render();
    },

    pick_due: function (e) {
        e.preventDefault();
        this.pick_due_choice = $(e.currentTarget).attr('data-due');
        if (this.pick_due_choice === 'pick' && !this.pick_due_date) {
            this.pick_due_date = NEWSBLUR.team_story_state.local_ymd();
        }
        this.render();
    },

    change_due_date: function (e) {
        this.pick_due_date = $(e.currentTarget).val();
    },

    change_pick_note: function (e) {
        this.pick_note = $(e.currentTarget).val();
    },

    resolved_due_ymd: function () {
        var rules = NEWSBLUR.team_story_state;
        var choice = this.pick_due_choice;
        if (!choice) return '';
        if (choice === 'pick') return this.pick_due_date || '';
        var d = new Date();
        if (choice === 'tomorrow') d.setDate(d.getDate() + 1);
        else if (choice === 'monday') {
            var offset = (8 - d.getDay()) % 7 || 7;
            d.setDate(d.getDate() + offset);
        }
        return rules.local_ymd(d);
    },

    submit_assign: function (e) {
        e.preventDefault();
        if (!this.pick_person_id) return;
        var ts = this.team_story();
        if (ts.assignee && ts.assignee != this.pick_person_id && !this.pick_confirm) {
            this.pick_confirm = true;
            this.render();
            return;
        }
        this.pop_error = null;
        var params = {
            story_hash: this.model.get('story_hash'),
            user_id: this.pick_person_id,
            note: this.pick_note || ''
        };
        var due = this.resolved_due_ymd();
        if (due) params.due = due;
        NEWSBLUR.assets.team_story_action('assign', params, _.bind(function (res) {
            if (res && res.code > 0) {
                this.open_pop = null;
                this.pick_confirm = false;
                this.apply_team_story(res.team_story);
            } else if (res && res.message) {
                this.pop_error = res.message;
                this.render();
            }
        }, this));
    },

    cancel_pick_confirm: function (e) {
        e.preventDefault();
        this.pick_confirm = false;
        this.render();
    },

    press_unassign: function (e) {
        e.preventDefault();
        NEWSBLUR.assets.team_story_action('unassign', {
            story_hash: this.model.get('story_hash')
        }, _.bind(function (res) {
            if (res && res.code > 0) {
                this.open_pop = null;
                this.apply_team_story(res.team_story);
            }
        }, this));
    },

    press_assign_done: function (e) {
        e.preventDefault();
        NEWSBLUR.assets.team_story_action('assignment_done', {
            story_hash: this.model.get('story_hash'),
            done: 1
        }, _.bind(function (res) {
            if (res && res.code > 0) this.apply_team_story(res.team_story);
        }, this));
    },

    press_assign_reopen: function (e) {
        e.preventDefault();
        NEWSBLUR.assets.team_story_action('assignment_done', {
            story_hash: this.model.get('story_hash'),
            done: 0
        }, _.bind(function (res) {
            if (res && res.code > 0) this.apply_team_story(res.team_story);
        }, this));
    },

    start_edit_note: function (e) {
        e.preventDefault();
        this.editing_note = true;
        this.render();
        var $ta = this.$('.NB-team-note-input');
        if ($ta.length) $ta[0].focus();
    },

    save_note: function (e) {
        e.preventDefault();
        var val = this.$('.NB-team-note-input').val();
        this.editing_note = false;
        this.model.set('user_notes', val, { silent: true });
        this.model.set('team_notes_by', _.string.trim(val) ? {
            user_id: NEWSBLUR.Globals.user_id,
            at: Math.floor(Date.now() / 1000)
        } : null);
        if (!this.model.get('starred')) {
            this.model.set('starred', true);
        }
        NEWSBLUR.assets.mark_story_as_starred(this.model.id);
    },

    start_highlight_comment: function (passage) {
        if (!passage) return;
        this.draft_highlight = passage;
        this.render();
        var $input = this.$('.NB-team-composer-new .NB-team-composer-input');
        if ($input.length) {
            $input[0].scrollIntoView({ behavior: 'smooth', block: 'center' });
            $input[0].focus();
        }
    },

    clear_highlight_draft: function (e) {
        e.preventDefault();
        this.draft_highlight = '';
        this.render();
    },

    load_earlier_comments: function (e) {
        e.preventDefault();
        if (this.loading_earlier) return;
        var ts = this.team_story();
        var thread = ts.comment_thread || [];
        var oldest = thread.length ? thread[0].id : null;
        this.loading_earlier = true;
        this.render();
        NEWSBLUR.assets.fetch_team_story_comments(this.model.get('story_hash'), oldest, _.bind(function (res) {
            this.loading_earlier = false;
            if (res && res.code > 0) {
                var next = _.clone(this.team_story());
                var combined = (res.comment_thread || []).slice();
                _.each(next.comment_thread || [], function (c) {
                    combined = NEWSBLUR.team_story_state.merge_comment(combined, c);
                });
                next.comment_thread = combined;
                next.comment_thread_more = !!res.comment_thread_more;
                this.model.set('team_story', next);
            } else {
                this.render();
            }
        }, this), _.bind(function () {
            this.loading_earlier = false;
            this.render();
        }, this));
    },

    on_composer_input: function (e) {
        var el = e.currentTarget;
        this.draft_text = el.value;
        var has_draft = !!_.string.trim(this.draft_text);
        var $composer = this.$('.NB-team-composer-new');
        $composer.toggleClass('NB-has-draft', has_draft);
        var $post = $composer.find('.NB-team-post');
        $post.toggleClass('NB-disabled', !has_draft).prop('disabled', !has_draft);
        el.rows = has_draft ? Math.min(6, Math.max(2, this.draft_text.split('\n').length)) : 1;

        var query = NEWSBLUR.team_story_state.active_mention_query(this.draft_text, el.selectionStart);
        this.mention_state = query;
        this.mention_index = 0;
        this.render_mention_picker();
    },

    on_composer_keydown: function (e) {
        if (this.mention_state) {
            var candidates = this.mention_candidates();
            if (e.key === 'ArrowDown' && candidates.length) {
                e.preventDefault();
                this.mention_index = (this.mention_index + 1) % candidates.length;
                this.render_mention_picker();
                return;
            }
            if (e.key === 'ArrowUp' && candidates.length) {
                e.preventDefault();
                this.mention_index = (this.mention_index - 1 + candidates.length) % candidates.length;
                this.render_mention_picker();
                return;
            }
            if ((e.key === 'Enter' || e.key === 'Tab') && candidates.length) {
                e.preventDefault();
                this.insert_mention(candidates[this.mention_index].username);
                return;
            }
            if (e.key === 'Escape') {
                e.preventDefault();
                this.mention_state = null;
                this.render_mention_picker();
                return;
            }
        }
        if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
            e.preventDefault();
            this.post_comment(e);
        }
    },

    on_edit_keydown: function (e) {
        if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
            e.preventDefault();
            this.save_edit_comment(e);
        }
    },

    pick_mention: function (e) {
        e.preventDefault();
        this.insert_mention($(e.currentTarget).attr('data-username'));
    },

    insert_mention: function (username) {
        if (!this.mention_state || !username) return;
        var $input = this.$('.NB-team-composer-new .NB-team-composer-input');
        var val = $input.val();
        var before = val.slice(0, this.mention_state.start);
        var after = val.slice(this.mention_state.end);
        var inserted = '@' + username + ' ';
        this.draft_text = before + inserted + after;
        this.mention_state = null;
        $input.val(this.draft_text);
        var pos = before.length + inserted.length;
        $input[0].focus();
        $input[0].setSelectionRange(pos, pos);
        this.render_mention_picker();
    },

    post_comment: function (e) {
        if (e) e.preventDefault();
        var $input = this.$('.NB-team-composer-new .NB-team-composer-input');
        var text = _.string.trim($input.length ? $input.val() : this.draft_text);
        if (!text || this.busy) return;
        var mentions = NEWSBLUR.team_story_state.extract_mention_ids(text, this.site_viewers(), NEWSBLUR.Globals.user_id);
        this.busy = true;
        this.send_error = null;
        var params = {
            story_hash: this.model.get('story_hash'),
            text: text,
            mentions: mentions
        };
        if (this.draft_highlight) params.highlight = this.draft_highlight;
        NEWSBLUR.assets.team_story_action('comment', params, _.bind(function (res) {
            this.busy = false;
            if (res && res.code > 0) {
                this.draft_text = '';
                this.draft_highlight = '';
                this.mention_state = null;
                var next = _.extend({}, res.team_story || this.team_story());
                var current_thread = (this.team_story().comment_thread || []).slice();
                if (res.comment) {
                    next.comment_thread = NEWSBLUR.team_story_state.merge_comment(current_thread, res.comment);
                } else {
                    next.comment_thread = current_thread;
                }
                if (this.team_story().comment_thread_more) next.comment_thread_more = true;
                this.model.set('team_story', next);
            } else {
                this.send_error = (res && res.message) || gettext('Your comment wasn\'t posted. Check your connection, then try again. Your text is kept.');
                this.render();
            }
        }, this), _.bind(function () {
            this.busy = false;
            this.send_error = gettext('Your comment wasn\'t posted. Check your connection, then try again. Your text is kept.');
            this.render();
        }, this));
    },

    start_edit_comment: function (e) {
        e.preventDefault();
        this.editing_comment_id = $(e.currentTarget).attr('data-comment');
        this.confirm = null;
        this.render();
        var $ta = this.$('.NB-team-editing .NB-team-composer-input');
        if ($ta.length) $ta[0].focus();
    },

    save_edit_comment: function (e) {
        e.preventDefault();
        var comment_id = this.editing_comment_id;
        var text = _.string.trim(this.$('.NB-team-editing .NB-team-composer-input').val() || '');
        if (!comment_id || !text || this.busy) return;
        var mentions = NEWSBLUR.team_story_state.extract_mention_ids(text, this.site_viewers(), NEWSBLUR.Globals.user_id);
        this.busy = true;
        NEWSBLUR.assets.team_story_action('comment/edit', {
            comment_id: comment_id,
            text: text,
            mentions: mentions
        }, _.bind(function (res) {
            this.busy = false;
            if (res && res.code > 0) {
                this.editing_comment_id = null;
                var next = _.extend({}, res.team_story || this.team_story());
                next.comment_thread = NEWSBLUR.team_story_state.merge_comment(this.team_story().comment_thread || [], res.comment);
                if (this.team_story().comment_thread_more) next.comment_thread_more = true;
                this.model.set('team_story', next);
            }
        }, this), _.bind(function () { this.busy = false; }, this));
    },

    cancel_edit: function (e) {
        e.preventDefault();
        this.editing_comment_id = null;
        this.editing_note = false;
        this.render();
    },

    ask_delete_comment: function (e) {
        e.preventDefault();
        this.confirm = 'delete:' + $(e.currentTarget).attr('data-comment');
        this.render();
    },

    confirm_delete_comment: function (e) {
        e.preventDefault();
        var comment_id = $(e.currentTarget).attr('data-comment');
        if (!comment_id || this.busy) return;
        this.busy = true;
        this.confirm = null;
        NEWSBLUR.assets.team_story_action('comment/delete', {
            comment_id: comment_id
        }, _.bind(function (res) {
            this.busy = false;
            if (res && res.code > 0) {
                var next = _.extend({}, res.team_story || this.team_story());
                next.comment_thread = NEWSBLUR.team_story_state.merge_comment(this.team_story().comment_thread || [], res.comment);
                if (this.team_story().comment_thread_more) next.comment_thread_more = true;
                this.model.set('team_story', next);
            }
        }, this), _.bind(function () { this.busy = false; this.render(); }, this));
    }

});
