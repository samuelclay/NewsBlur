// team_places_view.js: Reading together places and overlays (W2, W3, W4):
//   - TeamSendPickerView: reusable "Send to a teammate" / "Assign" picker used inline in StoryShareView and as a
//     clean modal from the story row menu (reader.js). Works on team sites (viewers only) and private sites (any
//     active teammate, Q10).
//   - TeamBoardView: Kanban columns by team tag + "No tag" column (Q9), with HTML5 drag-and-drop calling
//     POST /team/board/move, plus clicking a card to open its story.
//   - TeamNoticeToast: bottom-right live toast arriving on team:notice:<json>, with Open and Close buttons.
//   - TeamForYouView / TeamMustReadView / TeamSharesView: clean story-pane views for "For you", "Must read", and
//     "Shared by the team".

NEWSBLUR.Views.TeamSendPickerView = Backbone.View.extend({

    events: {
        'click [data-action="pick-person"]': 'pick_person',
        'click [data-action="pick-due"]': 'pick_due',
        'change .NB-team-date': 'change_due_date',
        'input .NB-team-picker-note': 'change_note',
        'click [data-action="pick-go"]': 'submit',
        'click [data-action="pick-confirm-cancel"]': 'cancel_confirm',
        'click [data-action="close-pop"]': 'close'
    },

    // options: { model (Story), kind ('send'|'assign'), inline (bool), on_done (fn), on_cancel (fn) }
    initialize: function (options) {
        this.options = options || {};
        this.kind = this.options.kind || 'send';
        var ts = (this.model && this.model.get('team_story')) || {};
        this.pick_person_id = null;
        this.pick_due_choice = '';
        this.pick_due_date = '';
        this.pick_note = '';
        this.pick_confirm = false;
        this.error = null;
        this.busy = false;
        this.current_assignee = ts.assignee || null;
        this._esc = _.bind(function (e) {
            if (e.key === 'Escape' && !this.options.inline) {
                e.stopPropagation();
                this.close();
            }
        }, this);
        if (!this.options.inline) {
            $(document).on('keydown.team_send_modal_' + this.cid, this._esc);
        }
    },

    remove: function () {
        $(document).off('keydown.team_send_modal_' + this.cid);
        return Backbone.View.prototype.remove.apply(this, arguments);
    },

    icon_el: function (name, extra) {
        return $.make('span', { className: 'NB-team-icon NB-team-icon-' + name + (extra ? ' ' + extra : ''), 'aria-hidden': 'true' });
    },

    render: function () {
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        if (!team) {
            this.$el.empty();
            return this;
        }
        var rules = NEWSBLUR.team_story_state;
        var members = team.members || [];
        var me = NEWSBLUR.Globals.user_id;
        var feed_id = this.model.get('story_feed_id');
        var is_private = !NEWSBLUR.assets.is_team_site(feed_id);
        var viewers = NEWSBLUR.assets.team_site_viewers(feed_id, is_private);
        var offered = _.filter(viewers, function (m) {
            return this.kind === 'assign' ? true : m.user_id != me;
        }, this);
        var folder = is_private ? null : NEWSBLUR.assets.team_folder_for_site(feed_id);
        var folder_name = (folder && folder.path && folder.path.length) ? folder.path[folder.path.length - 1] : team.team_name;
        var present = folder && folder.id ?
            rules.presence_for_folder(folder.id, NEWSBLUR.assets.team_presence, me, Math.floor(Date.now() / 1000), folder.read_mode) : [];
        var chosen = this.pick_person_id ? rules.member_of(offered, this.pick_person_id) : null;
        var left_out = is_private ? [] : _.filter(members, function (m) {
            return !_.any(viewers, function (v) { return v.user_id == m.user_id; });
        });

        var people_rows = _.map(offered, _.bind(function (m) {
            var is = this.pick_person_id == m.user_id;
            var has_now = this.current_assignee == m.user_id;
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
                NEWSBLUR.Views.Folder.make_face(m, 'small'),
                $.make('span', { className: 'NB-team-picker-name', dir: 'auto' }, m.user_id == me ? gettext('You') : m.username),
                detail && $.make('span', { className: 'NB-team-picker-detail' }, detail),
                is && this.icon_el('check', 'NB-team-picker-check')
            ]));
        }, this));

        var $due = null;
        if (this.kind === 'assign') {
            var due_chips = [
                ['', gettext('No date')],
                ['today', gettext('Today')],
                ['tomorrow', gettext('Tomorrow')],
                ['monday', gettext('Monday')],
                ['pick', gettext('Pick a date')]
            ];
            $due = $.make('div', { className: 'NB-team-picker-field' }, [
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
        }

        var quiet_text;
        if (is_private) {
            quiet_text = gettext('This site is yours alone. Only this one story is shared with the teammate you pick.');
        } else if (left_out.length) {
            quiet_text = interpolate(gettext('%(names)s don\'t get %(folder)s, so they aren\'t offered.'), {
                names: rules.list_names(_.pluck(left_out, 'username'), document.documentElement.lang || 'en'),
                folder: folder_name
            }, true);
        } else {
            quiet_text = interpolate(gettext('Everyone who gets %(folder)s is offered.'), { folder: folder_name }, true);
        }

        var $foot;
        if (this.pick_confirm && chosen && this.current_assignee) {
            var current_name = rules.person_name(this.current_assignee, members, me, NEWSBLUR.assets.team_former_readers);
            $foot = $.make('div', { className: 'NB-team-confirm-inline' }, [
                this.icon_el('warning'),
                $.make('span', this.kind === 'send' ?
                    interpolate(gettext('This story is with %(current)s. Send it to %(next)s instead?'), { current: current_name, next: chosen.username }, true) :
                    interpolate(gettext('This story is with %(current)s. Assign it to %(next)s instead?'), { current: current_name, next: chosen.username }, true)),
                $.make('span', { className: 'NB-team-pop-buttons' }, [
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'pick-confirm-cancel' }, gettext('Cancel')),
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-green', 'data-action': 'pick-go' },
                        this.kind === 'send' ?
                            interpolate(gettext('Send to %(name)s'), { name: chosen.username }, true) :
                            interpolate(gettext('Assign to %(name)s'), { name: chosen.username }, true))
                ])
            ]);
        } else {
            var hint = chosen ?
                interpolate(gettext('%(name)s is told right away, by their own notification choices.'), { name: chosen.username }, true) :
                gettext('Pick a teammate.');
            $foot = $.make('div', { className: 'NB-team-pop-foot' }, [
                $.make('span', { className: 'NB-team-pop-hint' }, hint),
                $.make('span', { className: 'NB-team-pop-buttons' }, [
                    $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey', 'data-action': 'close-pop' }, gettext('Cancel')),
                    $.make('button', _.extend({
                        type: 'button',
                        className: 'NB-modal-submit-button NB-modal-submit-green NB-team-pick-go' + (chosen && !this.busy ? '' : ' NB-disabled'),
                        'data-action': 'pick-go'
                    }, chosen && !this.busy ? {} : { disabled: 'disabled' }), this.kind === 'send' ? gettext('Send') : gettext('Assign'))
                ])
            ]);
        }

        var title = this.kind === 'send' ? gettext('Send to a teammate') : gettext('Assign this story');
        var $pop = $.make('div', {
            className: 'NB-team-pop NB-team-pop-picker NB-team-pop-wide' + (this.options.inline ? ' NB-team-pop-inline' : ' NB-team-appear'),
            role: 'dialog',
            'aria-label': title
        }, _.compact([
            $.make('div', { className: 'NB-team-pop-title' }, title),
            $.make('div', { className: 'NB-team-picker-people', role: 'listbox', 'aria-label': gettext('Teammates') }, people_rows),
            $.make('div', { className: 'NB-team-pop-quiet' }, quiet_text),
            $due,
            $.make('div', { className: 'NB-team-picker-field' }, [
                $.make('div', { className: 'NB-team-picker-label' }, gettext('Note')),
                $.make('textarea', {
                    className: 'NB-team-picker-note',
                    rows: 2,
                    maxlength: 500,
                    placeholder: gettext('Optional. What should they look at?')
                }, this.pick_note || '')
            ]),
            this.error && $.make('div', { className: 'NB-team-pop-error', role: 'alert' }).text(this.error),
            $foot
        ]));

        this.$el.empty().append($pop);
        return this;
    },

    pick_person: function (e) {
        e.preventDefault();
        this.pick_person_id = parseInt($(e.currentTarget).attr('data-person'), 10);
        this.pick_confirm = false;
        this.error = null;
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

    change_note: function (e) {
        this.pick_note = $(e.currentTarget).val();
    },

    resolved_due_ymd: function () {
        if (this.kind !== 'assign' || !this.pick_due_choice) return '';
        if (this.pick_due_choice === 'pick') return this.pick_due_date || '';
        var d = new Date();
        if (this.pick_due_choice === 'tomorrow') d.setDate(d.getDate() + 1);
        else if (this.pick_due_choice === 'monday') {
            var offset = (8 - d.getDay()) % 7 || 7;
            d.setDate(d.getDate() + offset);
        }
        return NEWSBLUR.team_story_state.local_ymd(d);
    },

    submit: function (e) {
        e.preventDefault();
        if (!this.pick_person_id || this.busy) return;
        if (this.current_assignee && this.current_assignee != this.pick_person_id && !this.pick_confirm) {
            this.pick_confirm = true;
            this.render();
            return;
        }
        this.busy = true;
        this.error = null;
        var params = {
            story_hash: this.model.get('story_hash'),
            user_id: this.pick_person_id,
            note: this.pick_note || ''
        };
        if (this.kind === 'send') params.handed = 1;
        var due = this.resolved_due_ymd();
        if (due) params.due = due;
        NEWSBLUR.assets.team_story_action('assign', params, _.bind(function (res) {
            this.busy = false;
            if (res && res.code > 0) {
                var current = this.model.get('team_story') || {};
                var merged = _.extend({}, res.team_story || {});
                if (!merged.comment_thread && current.comment_thread) {
                    merged.comment_thread = current.comment_thread;
                    if (current.comment_thread_more) merged.comment_thread_more = true;
                }
                this.model.set('team_story', merged);
                if (this.options.on_done) this.options.on_done(res.team_story);
            } else {
                this.error = (res && res.message) || gettext('Could not send that story.');
                this.render();
            }
        }, this), _.bind(function () {
            this.busy = false;
            this.error = gettext('Could not send that story.');
            this.render();
        }, this));
    },

    cancel_confirm: function (e) {
        e.preventDefault();
        this.pick_confirm = false;
        this.render();
    },

    close: function (e) {
        if (e) e.preventDefault();
        if (this.options.on_cancel) this.options.on_cancel();
    }

});

NEWSBLUR.Views.TeamSendPickerView.open_modal = function (story, kind) {
    $('.NB-team-send-modal-backdrop').remove();
    var $backdrop = $.make('div', { className: 'NB-team-send-modal-backdrop' });
    var close = function () {
        picker.remove();
        $backdrop.remove();
    };
    var picker = new NEWSBLUR.Views.TeamSendPickerView({
        model: story,
        kind: kind || 'send',
        inline: false,
        on_done: close,
        on_cancel: close
    });
    $backdrop.on('mousedown', function (e) {
        if (e.target === $backdrop[0]) close();
    });
    $backdrop.append(picker.render().$el);
    $('body').append($backdrop);
};

// ===================================================
// = TeamBoardView: Kanban columns by tag + drag/drop =
// ===================================================
NEWSBLUR.Views.TeamBoardView = Backbone.View.extend({

    className: 'NB-team-board-wrap',

    events: {
        'click .NB-team-card': 'open_card',
        'dragstart .NB-team-card': 'on_drag_start',
        'dragend .NB-team-card': 'on_drag_end',
        'dragover .NB-team-board-column': 'on_drag_over',
        'dragleave .NB-team-board-column': 'on_drag_leave',
        'drop .NB-team-board-column': 'on_drop'
    },

    initialize: function (options) {
        this.options = options || {};
        this.stories = this.options.stories || [];
        this.dragging = null;
    },

    icon_el: function (name) {
        return $.make('span', { className: 'NB-team-icon NB-team-icon-' + name, 'aria-hidden': 'true' });
    },

    column_tags: function () {
        var tags = [];
        var seen = {};
        var saved = NEWSBLUR.assets.team_saved;
        if (saved && Array.isArray(saved.tags)) {
            _.each(saved.tags, function (t) {
                if (t && t.tag && !seen[t.tag]) {
                    seen[t.tag] = true;
                    tags.push(t.tag);
                }
            });
        }
        _.each(this.stories, function (s) {
            _.each(s.get('user_tags') || [], function (tag) {
                if (tag && !seen[tag]) {
                    seen[tag] = true;
                    tags.push(tag);
                }
            });
        });
        tags.push('');
        return tags;
    },

    render: function () {
        this.$el.empty();
        if (!this.stories.length) {
            this.$el.append($.make('div', { className: 'NB-team-place-empty' }, [
                this.icon_el('kanban'),
                $.make('b', gettext('Nothing saved by the team yet.')),
                $.make('span', gettext('Save a story in any team folder and it shows up here for everyone who gets that folder, with the team\'s tags.'))
            ]));
            return this;
        }
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        var members = (team && team.members) || [];
        var me = NEWSBLUR.Globals.user_id;
        var former = NEWSBLUR.assets.team_former_readers;
        var rules = NEWSBLUR.team_story_state;
        var lang = document.documentElement.lang || 'en';
        var tags = this.column_tags();

        var $board = $.make('div', { className: 'NB-team-board', role: 'list' }, _.map(tags, _.bind(function (tag) {
            var matching = _.filter(this.stories, function (s) {
                var story_tags = s.get('user_tags') || [];
                return tag ? _.contains(story_tags, tag) : !story_tags.length;
            });
            var cards = _.map(matching, _.bind(function (s) {
                var feed = NEWSBLUR.assets.get_feed(s.get('story_feed_id'));
                var feed_title = feed ? NEWSBLUR.text_utils.decode_entities(feed.get('feed_title') || '') : '';
                var also = _.without(s.get('user_tags') || [], tag);
                var saved_by = s.get('team_saved_by');
                var saver_uid = saved_by && (saved_by.user_id || saved_by);
                var saver_name = saver_uid ? rules.person_name(saver_uid, members, me, former) : null;
                var saver_member = saver_uid ? rules.member_of(members, saver_uid) : null;
                return $.make('div', {
                    className: 'NB-team-card',
                    draggable: 'true',
                    tabindex: '0',
                    role: 'listitem',
                    'data-story-hash': s.get('story_hash'),
                    'data-feed-id': String(s.get('story_feed_id')),
                    'data-from-tag': tag
                }, [
                    $.make('div', { className: 'NB-team-card-site' }, _.compact([
                        $.make('img', { src: $.favicon(s.get('story_feed_id')), alt: '' }),
                        $.make('span', { dir: 'auto' }, feed_title),
                        $.make('span', { className: 'NB-team-card-time' }, s.get('short_parsed_date') || '')
                    ])),
                    $.make('div', { className: 'NB-team-card-title', dir: 'auto' }, NEWSBLUR.text_utils.decode_entities(s.get('story_title') || '')),
                    $.make('div', { className: 'NB-team-card-foot' }, _.compact([
                        saver_name && $.make('span', { className: 'NB-team-saved-by' }, _.compact([
                            saver_member && NEWSBLUR.Views.Folder.make_face(saver_member, 'small'),
                            document.createTextNode(interpolate(gettext('Saved by %(name)s'), { name: saver_name }, true))
                        ])),
                        also.length && $.make('span', { className: 'NB-team-card-also' },
                            interpolate(gettext('Also in %(tags)s'), { tags: rules.list_names(also, lang) }, true))
                    ]))
                ]);
            }, this));

            return $.make('div', {
                className: 'NB-team-board-column' + (tag ? '' : ' NB-team-board-untagged'),
                'data-tag': tag
            }, [
                $.make('div', { className: 'NB-team-board-column-head' }, _.compact([
                    tag && this.icon_el('tag'),
                    $.make('span', { dir: 'auto' }, tag || gettext('No tag')),
                    $.make('span', { className: 'NB-team-board-count' }, String(matching.length))
                ])),
                $.make('div', { className: 'NB-team-board-cards' },
                    cards.length ? cards : [$.make('div', { className: 'NB-team-board-drop-hint' }, gettext('Drop a story here'))])
            ]);
        }, this)));

        this.$el.append($board);
        return this;
    },

    open_card: function (e) {
        var $card = $(e.currentTarget);
        var hash = $card.attr('data-story-hash');
        var feed_id = parseInt($card.attr('data-feed-id'), 10);
        if (hash && NEWSBLUR.reader.open_team_story_by_hash) {
            NEWSBLUR.reader.open_team_story_by_hash(hash, feed_id);
        }
    },

    on_drag_start: function (e) {
        var $card = $(e.currentTarget);
        this.dragging = {
            story_hash: $card.attr('data-story-hash'),
            from_tag: $card.attr('data-from-tag') || ''
        };
        $card.addClass('NB-team-card-dragging');
        if (e.originalEvent && e.originalEvent.dataTransfer) {
            e.originalEvent.dataTransfer.effectAllowed = 'move';
            e.originalEvent.dataTransfer.setData('text/plain', this.dragging.story_hash);
        }
    },

    on_drag_end: function () {
        this.$('.NB-team-card-dragging').removeClass('NB-team-card-dragging');
        this.$('.NB-team-board-column.NB-drop').removeClass('NB-drop');
        this.dragging = null;
    },

    on_drag_over: function (e) {
        if (!this.dragging) return;
        e.preventDefault();
        $(e.currentTarget).addClass('NB-drop');
    },

    on_drag_leave: function (e) {
        var $col = $(e.currentTarget);
        if (!$col[0].contains(e.relatedTarget)) {
            $col.removeClass('NB-drop');
        }
    },

    on_drop: function (e) {
        if (!this.dragging) return;
        e.preventDefault();
        var $col = $(e.currentTarget);
        $col.removeClass('NB-drop');
        var to_tag = $col.attr('data-tag') || '';
        var info = this.dragging;
        this.dragging = null;
        if (info.from_tag === to_tag) return;

        var story = _.find(this.stories, function (s) { return s.get('story_hash') === info.story_hash; });
        if (!story) return;
        var prev_tags = (story.get('user_tags') || []).slice();
        var next_tags = _.without(prev_tags, info.from_tag);
        if (to_tag && !_.contains(next_tags, to_tag)) next_tags.push(to_tag);
        story.set('user_tags', next_tags);
        this.render();

        NEWSBLUR.assets.team_board_action('move', {
            story_hash: info.story_hash,
            from_tag: info.from_tag,
            to_tag: to_tag
        }, _.bind(function (res) {
            if (res && res.code > 0 && Array.isArray(res.user_tags)) {
                story.set('user_tags', res.user_tags);
            } else {
                story.set('user_tags', prev_tags);
            }
            this.render();
        }, this), _.bind(function () {
            story.set('user_tags', prev_tags);
            this.render();
        }, this));
    }

});

// ===================================================
// = TeamNoticeToast: live toast for team:notice:     =
// ===================================================
NEWSBLUR.Views.TeamNoticeToast = {
    show: function (notice) {
        if (!notice) return;
        $('.NB-team-notice-toast').remove();
        var team = NEWSBLUR.assets.team_root && NEWSBLUR.assets.team_root();
        var members = (team && team.members) || [];
        var rules = NEWSBLUR.team_story_state;
        var alert_copy = NEWSBLUR.team_alerts && NEWSBLUR.team_alerts.notice_sentence(notice);
        var schedule_copy = alert_copy ||
            (NEWSBLUR.team_schedules && NEWSBLUR.team_schedules.notice_copy(notice, members, document.documentElement.lang || 'en'));
        var actor = notice.actor_id ? rules.member_of(members, notice.actor_id) : null;
        var actor_name = notice.actor_username || (actor && actor.username) || gettext('A teammate');
        var what;
        if (notice.kind === 'mention') what = gettext('mentioned you');
        else if (notice.kind === 'handed') what = gettext('sent you a story');
        else if (notice.kind === 'assigned') what = gettext('assigned you a story');
        else if (notice.kind === 'must_read') what = gettext('flagged a must read');
        else what = gettext('sent a team notice');

        var toast_glyph = (schedule_copy && schedule_copy.glyph) || 'clock';
        var $face = schedule_copy && !actor ?
            $.make('span', { className: 'NB-team-face NB-team-face-schedule' }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-' + toast_glyph, 'aria-hidden': 'true' })
            ]) :
            (actor ? NEWSBLUR.Views.Folder.make_face(actor) :
                $.make('span', { className: 'NB-team-face', style: '--nb-avatar-hue: ' + NEWSBLUR.team_feed_list.hue(actor_name) }, actor_name.charAt(0).toUpperCase()));

        var $title = schedule_copy ?
            $.make('div', { className: 'NB-team-notice-title', dir: 'auto' }, [$.make('b', schedule_copy.title)]) :
            $.make('div', { className: 'NB-team-notice-title' }, [
                $.make('b', { dir: 'auto' }, actor_name),
                ' ',
                what
            ]);
        var body_text = schedule_copy ? schedule_copy.body : notice.text;
        var action_label = (schedule_copy && schedule_copy.action_label) || gettext('Open');

        var $toast = $.make('div', { className: 'NB-team-notice-toast NB-team-toast-enter', role: 'status', 'aria-live': 'polite' }, [
            $face,
            $.make('div', { className: 'NB-team-notice-body' }, _.compact([
                $title,
                notice.story_title && $.make('div', { className: 'NB-team-notice-story' }, _.compact([
                    notice.story_feed_id && $.make('img', { src: $.favicon(notice.story_feed_id), alt: '' }),
                    $.make('span', { dir: 'auto' }, NEWSBLUR.text_utils.decode_entities(notice.story_title))
                ])),
                body_text && $.make('q', { className: 'NB-team-note-quote', dir: 'auto' }, body_text)
            ])),
            $.make('div', { className: 'NB-team-notice-buttons' }, [
                $.make('button', { type: 'button', className: 'NB-team-notice-open' }, action_label),
                $.make('button', { type: 'button', className: 'NB-team-notice-close', 'aria-label': gettext('Close') }, [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-close', 'aria-hidden': 'true' })
                ])
            ])
        ]);

        $toast.find('.NB-team-notice-open').on('click', function () {
            $toast.remove();
            if (notice.kind === 'broken_feed' && NEWSBLUR.reader.open_team_modal) {
                NEWSBLUR.reader.open_team_modal({ tab: 'notifications' });
            } else if (notice.story_hash && NEWSBLUR.reader.open_team_story_by_hash) {
                NEWSBLUR.reader.open_team_story_by_hash(notice.story_hash, notice.story_feed_id);
            } else if (notice.folder_id && NEWSBLUR.reader.open_team_folder_by_id) {
                NEWSBLUR.reader.open_team_folder_by_id(notice.folder_id);
            } else if (NEWSBLUR.reader.open_team_modal) {
                NEWSBLUR.reader.open_team_modal({ tab: 'coverage' });
            }
        });
        $toast.find('.NB-team-notice-close').on('click', function () {
            $toast.remove();
        });
        $('body').append($toast);
    }
};
