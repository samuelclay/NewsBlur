// reader_move_to_team.js: the Move to team sheet, opened from a manager's own folder or site menu (reader.js
// make_team_menu_item). The folder leaves the person's own feed list and becomes a team folder with the same
// sites, or the site leaves their own folders for a team folder; newsletters and briefing feeds stay their own
// (apps/team/move_to_team.py). The sheet asks the server what would happen to each site for the folder picked
// (apps/team/views.py move_to_team_preview), shows it, and moves only when asked. Cancel, Esc and a click outside
// all close it, back to the feed list as it was.

NEWSBLUR.ReaderMoveToTeam = function (options) {
    var defaults = {
        width: Math.min(620, $(window).width() - 32)
    };

    this.options = $.extend({}, defaults, options);
    this.model = NEWSBLUR.assets;
    this.team = this.model.team_root();
    this.is_folder = this.options.kind == 'folder';
    // reader_move_to_team.js: a team with no folders yet has a top level folder without an id, which a site can
    // go into but a folder can't join.
    this.destinations = _.filter(NEWSBLUR.team_feed_list.move_destinations(this.model.team_folders), function (folder) {
        return folder.id || !this.is_folder;
    }, this);
    if (this.is_folder) {
        this.name = _.last(this.options.folder_path);
        this.destination = { kind: 'new' };
    } else {
        var feed = this.model.get_feed(this.options.feed_id);
        this.name = feed ? feed.get('feed_title') : '';
        this.destination = { kind: 'existing', folder: this.destinations[0] };
    }
    this.new_title = this.is_folder ? this.name : '';
    this.preview = null;
    this.preview_sequence = 0;
    this.loading = false;
    this.moving = false;
    this.error = null;
    this.flags = {};
    this.runner();
};

NEWSBLUR.ReaderMoveToTeam.prototype = new NEWSBLUR.Modal;
NEWSBLUR.ReaderMoveToTeam.prototype.constructor = NEWSBLUR.ReaderMoveToTeam;

_.extend(NEWSBLUR.ReaderMoveToTeam.prototype, {

    runner: function () {
        this.options.onOpen = _.bind(function () {
            this.resize();
            $('.NB-team-move-name', this.$modal).focus().select();
        }, this);
        this.make_modal();
        this.render();
        this.bind_events();
        this.open_modal();
        this.load_preview();
    },

    make_modal: function () {
        this.$modal = $.make('div', { className: 'NB-modal-preferences NB-modal-team NB-team-move-sheet NB-modal' }, [
            $.make('h2', { className: 'NB-modal-title' }, [
                $.make('div', { className: 'NB-icon' }),
                gettext('Move to team'),
                $.make('span', { className: 'NB-team-modal-subtitle', dir: 'auto' }).text(this.name)
            ]),
            $.make('div', { className: 'NB-team-move-body' })
        ]);
    },

    // ===========
    // = Drawing =
    // ===========

    render: function () {
        var $body = $('.NB-team-move-body', this.$modal);
        var had_focus = $(document.activeElement).hasClass('NB-team-move-name');
        $body.empty().append(_.compact([
            this.make_intro(),
            $.make('div', { className: 'NB-team-move-label' }, gettext('Move it into')),
            $.make('div', { className: 'NB-team-choices', role: 'radiogroup' }, this.is_folder ?
                [this.make_new_choice(), this.make_existing_choice()] :
                [this.make_existing_choice(), this.make_new_choice()]),
            $.make('div', { className: 'NB-team-move-label' }, this.is_folder ? gettext('Its sites') : gettext('The site')),
            this.make_sites(),
            this.is_folder && $.make('div', { className: 'NB-team-move-note' }, [
                $.make('span', { className: 'NB-team-icon NB-team-icon-lock', 'aria-hidden': 'true' }),
                $.make('span', gettext('Newsletters and briefing feeds stay in your own feed list. They are never team sites.'))
            ]),
            this.make_problem(),
            $.make('div', { className: 'NB-team-buttons NB-team-move-buttons' }, [
                $.make('button', {
                    type: 'button',
                    className: 'NB-modal-submit-button NB-modal-submit-green NB-team-move-submit',
                    disabled: !this.can_move()
                }, this.moving ? gettext('Moving...') : gettext('Move to team')),
                $.make('button', { type: 'button', className: 'NB-modal-submit-button NB-modal-submit-grey NB-team-move-cancel' },
                    gettext('Cancel'))
            ])
        ]));
        if (had_focus) {
            var input = $('.NB-team-move-name', this.$modal)[0];
            if (input) {
                input.focus();
                input.setSelectionRange(input.value.length, input.value.length);
            }
        }
        if (this.flags && this.flags.modal_loaded) this.resize();
    },

    make_intro: function () {
        var name = $.make('b', { dir: 'auto' }).text(this.name)[0];
        var message = this.is_folder ?
            gettext('%(name)s leaves your own feed list and becomes a team folder, with its sites. Everyone it is shared with gets it, and reading, saving, training and muting there are the team\'s.') :
            gettext('%(name)s leaves your own folders and goes into a team folder. Reading, saving, training and muting it are the team\'s from then on.');
        return $.make('div', { className: 'NB-team-move-intro' }, NEWSBLUR.utils.interpolate_nodes(message, { name: name }));
    },

    make_choice: function (kind, title, children, active) {
        return $.make('div', {
            className: 'NB-team-choice NB-team-move-choice' + (active ? ' NB-active' : ''),
            role: 'radio',
            tabindex: '0',
            'aria-checked': active ? 'true' : 'false',
            'data-choice': kind
        }, [
            $.make('span', { className: 'NB-team-choice-radio' }),
            $.make('div', { className: 'NB-team-choice-text' }, [
                $.make('div', { className: 'NB-team-choice-title' }, title)
            ].concat(children))
        ]);
    },

    make_new_choice: function () {
        var active = this.destination.kind == 'new';
        return this.make_choice('new', gettext('A new team folder'), _.compact([
            $.make('div', { className: 'NB-team-choice-detail' }).text(interpolate(
                gettext('Inside %(team)s, with shared read status, for the whole team'), { team: this.team.team_name }, true)),
            active && $.make('input', {
                type: 'text',
                className: 'NB-team-input NB-team-move-name',
                value: this.new_title,
                'aria-label': gettext('Folder name'),
                maxlength: 255
            })
        ]), active);
    },

    make_existing_choice: function () {
        var active = this.destination.kind == 'existing';
        var self = this;
        if (!this.destinations.length) return null;
        if (!active) {
            return this.make_choice('existing', gettext('A team folder you already have'), [
                $.make('div', { className: 'NB-team-choice-detail' }, interpolate(ngettext(
                    '%(count)s team folder', '%(count)s team folders', this.destinations.length
                ), { count: this.destinations.length }, true))
            ], false);
        }
        var $choice = this.make_choice('existing', gettext('A team folder you already have'), [
            $.make('div', { className: 'NB-team-move-tree' }, _.map(this.destinations, function (folder) {
                var picked = self.destination.folder && self.destination.folder.path.join('\n') == folder.path.join('\n');
                return $.make('div', {
                    className: 'NB-team-choice NB-team-choice-small NB-team-move-folder' + (picked ? ' NB-active' : ''),
                    role: 'radio',
                    tabindex: '0',
                    'aria-checked': picked ? 'true' : 'false',
                    style: '--nb-team-depth: ' + folder.depth,
                    'data-path': JSON.stringify(folder.path)
                }, [
                    $.make('span', { className: 'NB-team-choice-radio' }),
                    $.make('span', { className: 'NB-team-folder-name-icon' }, [
                        $.make('span', { className: 'NB-team-icon ' + (folder.root ? 'NB-team-icon-team' : 'NB-team-icon-folder'), 'aria-hidden': 'true' })
                    ]),
                    $.make('span', { className: 'NB-team-choice-title', dir: 'auto' }).text(folder.title)
                ]);
            }))
        ], true);
        return $choice.addClass('NB-team-choice-group').removeAttr('tabindex');
    },

    make_sites: function () {
        if (!this.preview) {
            return $.make('div', { className: 'NB-team-move-list NB-team-move-loading' }, [
                $.make('div', { className: 'NB-modal-loading NB-active' })
            ]);
        }
        return $.make('div', { className: 'NB-team-move-list' }, _.map(this.preview.sites, function (site) {
            var status = this.site_status(site);
            return $.make('div', { className: 'NB-team-move-site NB-team-move-' + status.kind }, _.compact([
                $.favicon_el(site.feed_id, { image_class: 'NB-team-move-favicon' }),
                $.make('span', { className: 'NB-team-move-site-text' }, _.compact([
                    $.make('span', { className: 'NB-team-site-title', dir: 'auto' }).text(site.feed_title),
                    site.also_leaves && site.also_leaves.length && $.make('span', { className: 'NB-team-move-site-detail' }).text(
                        interpolate(gettext('Also leaves %(folders)s'), {
                            folders: NEWSBLUR.Views.Folder.list_names(_.map(site.also_leaves, function (path) {
                                return _.last(path);
                            }))
                        }, true))
                ])),
                $.make('span', _.extend({ className: 'NB-team-move-status' }, status.tip ? { 'data-tip': status.tip } : {}), [
                    $.make('span', { className: 'NB-team-icon NB-team-icon-' + status.icon, 'aria-hidden': 'true' }),
                    $.make('span').text(status.label)
                ])
            ]));
        }, this));
    },

    // reader_move_to_team.js: what the preview says will happen to one site (apps/team/move_to_team.py actions).
    site_status: function (site) {
        if (site.action == 'already_in_folder') {
            var in_folder = site.in_team_folders && site.in_team_folders[0];
            return {
                kind: 'stays',
                icon: 'team',
                label: in_folder && in_folder.length ?
                    interpolate(gettext('Already in %(folder)s'), { folder: _.last(in_folder) }, true) :
                    gettext('Already in the team folder')
            };
        }
        if (site.action == 'stays_private') {
            return { kind: 'private', icon: 'lock', label: gettext('Stays private'), tip: site.message };
        }
        return { kind: 'moves', icon: 'check', label: gettext('Moves') };
    },

    make_problem: function () {
        var message = this.error || (this.preview && this.preview.problem && this.preview.problem.message);
        if (!message) return null;
        return $.make('div', { className: 'NB-team-notice NB-team-notice-error NB-team-move-problem', role: 'alert' }, [
            $.make('div', { className: 'NB-team-notice-text', dir: 'auto' }).text(message)
        ]);
    },

    // reader_move_to_team.js: a move goes out only once the preview for exactly what it would send has come back,
    // so the button and Enter in the name field never move on a preview of an earlier name.
    can_move: function () {
        if (this.moving || this.loading || !this.preview || this.preview.problem) return false;
        if (this.previewed_params !== JSON.stringify(this.move_params())) return false;
        if (this.destination.kind == 'new' && !$.trim(this.new_title)) return false;
        return _.any(this.preview.sites, function (site) { return site.action == 'moves'; }) ||
            (this.is_folder && _.any(this.preview.folders, function (folder) { return folder.team_path; }));
    },

    // ============
    // = Requests =
    // ============

    // reader_move_to_team.js: what to move and where, as both endpoints take it.
    move_params: function () {
        var params = this.is_folder ?
            { folder_path: JSON.stringify(this.options.folder_path) } :
            { feed_id: this.options.feed_id };
        if (this.destination.kind == 'new') {
            params.title = $.trim(this.new_title);
        } else if (this.destination.folder && this.destination.folder.id) {
            params.to_folder_id = this.destination.folder.id;
        }
        return params;
    },

    load_preview: function () {
        var self = this;
        var sequence = ++this.preview_sequence;
        var params = this.move_params();
        this.loading = true;
        this.error = null;
        this.render();
        this.model.preview_move_to_team(params, function (data) {
            if (sequence != self.preview_sequence) return;
            self.loading = false;
            self.preview = data;
            self.previewed_params = JSON.stringify(params);
            self.render();
        }, function (data) {
            if (sequence != self.preview_sequence) return;
            self.loading = false;
            self.preview = null;
            self.error = (data && data.message) || gettext('That didn\'t work. Please try again.');
            self.render();
            $('.NB-team-move-loading', self.$modal).remove();
        });
    },

    move: function () {
        var self = this;
        if (!this.can_move()) return;
        this.moving = true;
        this.error = null;
        this.render();
        NEWSBLUR.reader.flags['reloading_feeds'] = true;
        this.model.move_to_team(this.move_params(), function (data) {
            NEWSBLUR.reader.flags['reloading_feeds'] = false;
            self.close(function () {
                NEWSBLUR.assets.load_feeds(function () {
                    self.light_moved_row(data);
                });
            });
        }, function (data) {
            NEWSBLUR.reader.flags['reloading_feeds'] = false;
            self.moving = false;
            self.error = (data && data.message) || gettext('That didn\'t work. Please try again.');
            self.render();
        });
    },

    // reader_move_to_team.js: once the feed list has the team's folders again, the folder or site that moved is
    // brought into view and lit once where it now is.
    light_moved_row: function (data) {
        var entry = _.find(_.values(this.model.team_folders || {}), function (folder) {
            return folder.id && folder.id == data.folder_id;
        });
        if (!entry) return;
        var folder = this.model.folders.folder_at_path(entry.path);
        var $row = folder && folder.folder_view && folder.folder_view.$('.folder_title').eq(0);
        if (!this.is_folder) {
            var feed = this.model.get_feed(this.options.feed_id);
            var feed_view = feed && _.find(feed.views, function (view) {
                var collection = view.options.folder;
                return collection && _.isEqual(_.compact(collection.parent_folder_names()).reverse(), entry.path);
            });
            if (feed_view && feed_view.$el.is(':visible')) $row = feed_view.$el;
        }
        if ($row && $row.length) NEWSBLUR.reader.light_feed_list_row($row);
    },

    // ==========
    // = Events =
    // ==========

    choose: function (destination) {
        this.destination = destination;
        this.render();
        this.load_preview();
        if (destination.kind == 'new') $('.NB-team-move-name', this.$modal).focus().select();
    },

    bind_events: function () {
        var self = this;
        this.$modal.on('click', '.NB-team-move-folder', function (e) {
            e.stopPropagation();
            var path = JSON.parse($(this).attr('data-path'));
            self.choose({ kind: 'existing', folder: _.find(self.destinations, function (folder) {
                return _.isEqual(folder.path, path);
            }) });
        });
        this.$modal.on('click', '.NB-team-move-choice', function (e) {
            var kind = $(this).attr('data-choice');
            if ($(e.target).is('input') || kind == self.destination.kind) return;
            self.choose(kind == 'new' ? { kind: 'new' } : { kind: 'existing', folder: self.destinations[0] });
        });
        this.$modal.on('keydown', '.NB-team-move-choice, .NB-team-move-folder', function (e) {
            if (self.choice_key(e, this)) $(this).trigger('click');
        });
        this.$modal.on('input', '.NB-team-move-name', function () {
            self.title_changed($(this).val());
            $('.NB-team-move-submit', self.$modal).prop('disabled', true);
        });
        this.$modal.on('keydown', '.NB-team-move-name', function (e) {
            if (e.which == 13) {
                e.preventDefault();
                self.move();
            }
        });
        this.$modal.on('click', '.NB-team-move-submit', function () {
            self.move();
        });
        this.$modal.on('click', '.NB-team-move-cancel', function () {
            self.close();
        });
    },

    // reader_move_to_team.js: Space and Enter pick a choice when the choice itself has the keyboard, the way a radio
    // button takes them. A key typed in the new folder's name field, which sits inside its choice, is the field's.
    choice_key: function (e, element) {
        if (e.target !== element || (e.which != 13 && e.which != 32)) return false;
        e.preventDefault();
        return true;
    },

    // reader_move_to_team.js: the preview on screen no longer describes the name being typed, so it is let go at
    // once, and an answer to a preview asked for earlier is dropped. A new one is asked for once typing pauses.
    title_changed: function (title) {
        var self = this;
        this.new_title = title;
        this.preview = null;
        this.previewed_params = null;
        this.preview_sequence += 1;
        clearTimeout(this.title_timer);
        this.title_timer = setTimeout(function () { self.load_preview(); }, 350);
    },

    handle_modal_closed: function () {
        clearTimeout(this.title_timer);
        this.preview_sequence += 1;
    }

});
