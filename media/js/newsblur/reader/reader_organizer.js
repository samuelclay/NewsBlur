NEWSBLUR.ReaderOrganizer = function (options) {
    var defaults = {
        width: 870,
        // The tab the dialog opens on: "ai" (Reorganize with AI) or "hand" (Manually Organize).
        tab: 'ai',
        sorting: 'alphabetical',
        onOpen: _.bind(function () {
            this.resize_modal();
        }, this),
        hierarchy: "nested",
        inverse_sorting: false
    };

    this.options = $.extend({}, defaults, options);
    this.model = NEWSBLUR.assets;
    this.init();
};

NEWSBLUR.ReaderOrganizer.prototype = new NEWSBLUR.Modal;

_.extend(NEWSBLUR.ReaderOrganizer.prototype, {

    init: function () {
        this.reset_feeds();
        this.ai = new NEWSBLUR.ReaderOrganizerAI(this);
        this.opening_tab = this.options.tab == 'hand' ? 'hand' : 'ai';
        this.make_modal();
        // The dialog is made with its first tab showing, since it is hidden until it fades in and a
        // switch then would measure nothing. Reorganize with AI starts loading its status during the
        // fade, and once the dialog shows it can measure the title row for its steps
        // (reader_organizer_ai.js shown). Manually Organize fits its site list to the window in onOpen.
        if (this.opening_tab == 'ai') {
            this.open_modal(_.bind(function () { this.ai.shown(); }, this));
            this.ai.open();
        } else {
            this.open_modal();
        }

        this.$modal.bind('click', $.rescope(this.handle_click, this));
        this.$modal.bind('change', $.rescope(this.handle_change, this));
        // The AI tab's steps move between the title row and their own row as the window narrows, and
        // its screen takes the height the window now leaves it (reader_organizer_ai.js fit_screen).
        $(window).bind('resize.organizer', _.debounce(_.bind(function () {
            if (!this.$modal.hasClass('NB-organizer-tab-ai')) return;
            this.ai.place_steps();
            this.ai.fit_screen();
            this.resize();
        }, this), 150));
    },

    switch_tab: function (tab) {
        // The AI tab holds the height the Manually Organize tab has now while its first status loads
        // (reader_organizer_ai.js show_first_load), so the dialog neither collapses nor jumps.
        var held_height = tab == 'ai' ? $('.NB-tab-hand', this.$modal).outerHeight() : null;
        NEWSBLUR.Modal.prototype.switch_tab.call(this, tab);
        this.$modal.toggleClass('NB-organizer-tab-ai', tab == 'ai');
        if (tab == 'ai') {
            this.ai.place_steps();
            this.ai.open(held_height);
        }
        this.resize();
        // Opened on the AI tab, the dialog had no height for this one to fit its site list to the
        // window with, so it fits it now, as onOpen does when the dialog opens here.
        if (tab == 'hand') {
            this.resize_modal();
            this.resize();
        }
    },

    handle_modal_closed: function () {
        $(window).unbind('resize.organizer');
        this.ai.close();
    },

    reset_feeds: function () {
        NEWSBLUR.assets.feeds.each(function (feed) {
            feed.highlight_in_all_folders(false, true, { silent: true });
        });
    },

    make_modal: function () {
        var self = this;

        // The title row holds a slot between the title and the tabs where the Reorganize with AI
        // tab puts its steps when they fit (reader_organizer_ai.js place_steps).
        this.$title_steps = $.make('div', { className: 'NB-organizer-titlebar-steps' });
        // Reorganize with AI is the first tab and, unless options.tab says otherwise, the one the
        // dialog opens on; Manually Organize is the older way, a click away.
        var on_ai = this.opening_tab == 'ai';
        this.$modal = $.make('div', { className: 'NB-modal NB-modal-organizer' + (on_ai ? ' NB-organizer-tab-ai' : '') }, [
            $.make('div', { className: 'NB-organizer-titlebar' }, [
                $.make('div', { className: 'NB-modal-tabs' }, [
                    $.make('div', { className: 'NB-modal-tab NB-modal-tab-ai' + (on_ai ? ' NB-active' : '') }, gettext('Reorganize with AI')),
                    $.make('div', { className: 'NB-modal-tab NB-modal-tab-hand' + (on_ai ? '' : ' NB-active') }, gettext('Manually Organize'))
                ]),
                $.make('h2', { className: 'NB-modal-title' }, [
                    $.make('div', { className: 'NB-modal-loading' }),
                    $.make('div', { className: 'NB-icon' }),
                    gettext('Organize sites'),
                    $.make('div', { className: 'NB-icon-dropdown' })
                ]),
                this.$title_steps
            ]),
            $.make('div', { className: 'NB-tab NB-tab-hand' + (on_ai ? '' : ' NB-active') }, [
                $.make('div', { className: 'NB-organizer-sidebar' }, [
                    $.make('div', { className: 'NB-organizer-sidebar-hierarchy' }, [
                        $.make('div', { className: 'NB-organizer-sidebar-title' }, gettext('Show Folders')),
                        $.make('div', { className: 'NB-organizer-sidebar-container' }, [
                            $.make('ul', { className: 'segmented-control' }, [
                                $.make('li', { className: 'NB-organizer-hierarchy NB-organizer-hierarchy-nested NB-active' }, gettext('Nested')),
                                $.make('li', { className: 'NB-organizer-hierarchy NB-organizer-hierarchy-flat' }, gettext('Flat'))
                            ])
                        ])
                    ]),
                    $.make('div', { className: 'NB-organizer-sidebar-move' }, [
                        $.make('div', { className: 'NB-organizer-sidebar-title' }, gettext('Move to folder')),
                        $.make('div', { className: 'NB-organizer-sidebar-container' }, [
                            NEWSBLUR.utils.make_folders(),
                            $.make('div', { className: 'NB-icon-add', title: gettext("Add folder") }),
                            $.make('div', { className: "NB-add-folder NB-hidden" }, [
                                $.make('div', { className: 'NB-icon-subfolder' }),
                                $.make('input', { type: 'text', id: 'NB-add-folder', className: 'NB-input NB-add-folder-input', name: 'new_folder_name', placeholder: gettext("New folder name...") })
                            ]),
                            $.make('div', { className: 'NB-error-move NB-error' }),
                            $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-green NB-disabled NB-action-move' }, gettext('Move')),
                            $.make('div', { className: 'NB-loading' })
                        ])
                    ]),
                    $.make('div', { className: 'NB-organizer-sidebar-delete' }, [
                        $.make('div', { className: 'NB-organizer-sidebar-title' }, gettext('Delete sites')),
                        $.make('div', { className: 'NB-organizer-sidebar-container' }, [
                            $.make('div', { className: 'NB-error-delete NB-error' }),
                            $.make('div', { className: 'NB-modal-submit-button NB-modal-submit-red NB-disabled NB-action-delete' }, gettext('Delete')),
                            $.make('div', { className: 'NB-loading' })
                        ])
                    ]),
                    $.make('div', { className: 'NB-organizer-sidebar-jump' }, [
                        $.make('div', { className: 'NB-organizer-sidebar-title' }, gettext('Jump to Folder')),
                        $.make('div', { className: 'NB-organizer-sidebar-container' }, [
                            this.make_folders()
                        ])
                    ])
                ]),
                $.make('div', { className: 'NB-organizer-actionbar' }, [
                    $.make('div', { className: 'NB-organizer-sorts' }, [
                        $.make('div', { className: 'NB-organizer-action-title' }, gettext('Sort ')),
                        $.make('div', { className: 'NB-organizer-action NB-action-alphabetical NB-active' }, gettext('Name')),
                        $.make('div', { className: 'NB-organizer-action NB-action-subscribers' }, gettext('Subscribers')),
                        $.make('div', { className: 'NB-organizer-action NB-action-frequency' }, gettext('Frequency')),
                        $.make('div', { className: 'NB-organizer-action NB-action-recency' }, gettext('Recency')),
                        $.make('div', { className: 'NB-organizer-action NB-action-mostused' }, gettext('Opens'))
                    ]),
                    $.make('div', { className: 'NB-organizer-selects' }, [
                        $.make('div', { className: 'NB-organizer-action-title' }, gettext('Select')),
                        $.make('div', { className: 'NB-organizer-action NB-action-select-all' }, gettext('All')),
                        $.make('div', { className: 'NB-organizer-action NB-action-select-none' }, gettext('None'))
                    ])
                ]),
                this.make_feeds()
            ]),
            this.ai.$tab.toggleClass('NB-active', on_ai)
        ]);
    },

    resize_modal: function (previous_height) {
        var resize_height = 0;
        var $feedlist = $('.NB-feedchooser', this.$modal);
        var content_height = $feedlist.height() + 90;
        var container_height = this.$modal.parent().height();
        if (content_height > container_height && previous_height != content_height) {
            var chooser_height = $feedlist.height();
            var diff = Math.max(4, content_height - container_height);
            resize_height = chooser_height - diff;
            $feedlist.css({ 'max-height': resize_height });
            _.defer(_.bind(function () { this.resize_modal(content_height); }, this), 1);
        }
        if (resize_height) {
            this.options.resize = resize_height;
        }
    },

    // =============
    // = Feed list =
    // =============

    make_feeds: function (options) {
        var feeds = this.model.feeds;
        if (this.options.hierarchy == "flat") {
            this.options.folders = new NEWSBLUR.Collections.Folders(NEWSBLUR.assets.feeds.pluck('id'));
        } else {
            this.options.folders = NEWSBLUR.assets.folders;
        }
        this.feed_count = _.unique(this.options.folders.feed_ids_in_folder()).length;
        NEWSBLUR.Collections.Folders.organizer_sortorder = this.options.sorting;
        NEWSBLUR.Collections.Folders.organizer_inversesort = this.options.inverse_sorting;
        this.options.folders.sort();

        this.feedlist = new NEWSBLUR.Views.FeedList({
            feed_chooser: true,
            organizer: true,
            hierarchy: this.options.hierarchy,
            sorting: this.options.sorting,
            inverse_sorting: this.options.inverse_sorting
        }).make_feeds({ folders: this.options.folders });
        var $feeds = this.feedlist.$el;
        if (this.options.resize) {
            $feeds.css({ 'max-height': this.options.resize });
        }
        if ($feeds.data('sortable')) $feeds.data('sortable').disable();

        // Expand collapsed folders
        $('.NB-folder-collapsed', $feeds).css({
            'display': 'block',
            'opacity': 1
        }).removeClass('NB-folder-collapsed');

        // Pretend unfetched feeds are fine
        $('.NB-feed-unfetched', $feeds).removeClass('NB-feed-unfetched');

        // Make sure all folders are visible
        $('.NB-folder.NB-hidden', $feeds).removeClass('NB-hidden');

        $('.NB-organizer-sorts', this.$modal).toggleClass('NB-sort-inverse', this.options.inverse_sorting);

        NEWSBLUR.Collections.Folders.organizer_sortorder = null;
        this.options.folders.sort();

        NEWSBLUR.assets.feeds.off('change:highlighted')
            .on('change:highlighted', _.bind(this.change_selection, this));

        return $feeds;
    },

    make_folders: function () {
        var $folders = $.make('div', { className: 'NB-organizer-sidebar-folderjump' }, [
            NEWSBLUR.utils.make_folders()
        ]);

        return $folders;
    },

    replace_folders: function () {
        $(".NB-folders", this.$modal).replaceWith(NEWSBLUR.utils.make_folders());
    },

    // reader_organizer_ai.js calls this once an apply or undo has loaded the folders again, so this
    // tab lists them as they are now, as move_feeds does after a move.
    refresh_feeds: function () {
        this.reset_feeds();
        $(".NB-feedlist", this.$modal).replaceWith(this.make_feeds());
        this.change_selection();
        this.replace_folders();
    },

    // =============
    // = Selecting =
    // =============

    change_select: function (select) {
        if (select == "all") {
            this.feedlist.folder_view.highlight_feeds({ force_highlight: true });
        } else if (select == "none") {
            this.feedlist.folder_view.highlight_feeds({ force_deselect: true });
        }
    },

    change_selection: function () {
        var $title = $(".NB-organizer-selects .NB-organizer-action-title", this.$modal);
        var $move = $(".NB-action-move", this.$modal);
        var $error = $(".NB-error-move", this.$modal);
        var $delete = $(".NB-action-delete", this.$modal);
        var count = this.feedlist.folder_view.highlighted_count_unique_folders();
        // console.log(['change_selection', count]);
        $title.text(count ? interpolate(ngettext("%(count)s selected", "%(count)s selected", count), {count: count}, true) : gettext("Select"));
        $error.text('');

        if (!count) {
            $delete.text(gettext('Delete')).addClass('NB-disabled');
            $move.text(gettext('Move')).addClass('NB-disabled');
        } else {
            $delete.text(interpolate(ngettext("Delete %(count)s site", "Delete %(count)s sites", count), {count: Inflector.commas(count)}, true)).removeClass('NB-disabled');
            $move.text(interpolate(ngettext("Move %(count)s site", "Move %(count)s sites", count), {count: Inflector.commas(count)}, true)).removeClass('NB-disabled');
        }

        NEWSBLUR.assets.feeds.off('change:highlighted')
            .on('change:highlighted', _.bind(this.change_selection, this));
    },

    // ===========
    // = Sorting =
    // ===========

    change_sort: function (sorting) {
        var inverse = this.options.inverse_sorting;
        if (this.options.sorting == sorting) {
            this.options.inverse_sorting = !inverse;
        } else {
            this.options.inverse_sorting = false;
        }
        this.options.sorting = sorting;
        var $feedlist = $('.NB-feedchooser', this.$modal);
        var old_position = $feedlist.scrollTop();

        $(".NB-action-" + sorting, this.$modal).addClass('NB-active').siblings().removeClass('NB-active');

        $(".NB-feedlist", this.$modal).replaceWith(this.make_feeds());
        var $feedlist = $('.NB-feedchooser', this.$modal);
        $feedlist.scrollTop(old_position);
    },

    // =============
    // = Hierarchy =
    // =============

    toggle_hierarchy: function (hierarchy) {
        this.options.hierarchy = hierarchy;
        $(".NB-organizer-hierarchy", this.$modal).removeClass('NB-active');
        $(".NB-organizer-hierarchy-" + hierarchy, this.$modal).addClass('NB-active');

        $(".NB-feedlist", this.$modal).replaceWith(this.make_feeds());
    },

    // ==========
    // = Server =
    // ==========

    serialize: function () {
        var highlighted_feeds = this.feedlist.folder_view.highlighted_feeds({
            collection: this.options.folders
        });

        return highlighted_feeds;
    },

    move_feeds: function () {
        var self = this;
        var highlighted_feeds = this.serialize();
        var $move = $('.NB-action-move', this.$modal);
        var $error = $(".NB-error-move", this.$modal).hide();
        var $loading = $('.NB-modal-loading', this.$modal);
        var $new_folder = $('.NB-add-folder-input', this.$modal);
        var new_folder = $new_folder.val();
        var $feedlist = $(".NB-feedlist", this.$modal);
        var to_folder = $('.NB-folders').val();
        $loading.addClass('NB-active');
        $move.addClass('NB-disabled').text(gettext('Moving...'));
        NEWSBLUR.reader.flags['reloading_feeds'] = true;

        if (!this._open_folder) new_folder = null;

        console.log(["Moving feeds by folder", highlighted_feeds, to_folder, new_folder]);

        NEWSBLUR.assets.move_feeds_by_folder(highlighted_feeds, to_folder, new_folder, function () {
            NEWSBLUR.reader.flags['reloading_feeds'] = false;
            $loading.removeClass('NB-active');
            NEWSBLUR.assets.feeds.trigger('reset');
            self.reset_feeds();
            $feedlist.replaceWith(self.make_feeds());
            self.change_selection();
            $move.text(gettext('Moved!'));
            if (self._open_folder) self.toggle_folder_add();
            self.replace_folders();
            $new_folder.val('');
        }, function (error) {
            NEWSBLUR.reader.flags['reloading_feeds'] = false;
            $loading.removeClass('NB-active');
            self.change_selection();
            $error.show().text(gettext("Sorry, there was a problem moving feeds."));
        });
    },

    delete_feeds: function () {
        var self = this;
        var highlighted_feeds = this.serialize();
        var $loading = $('.NB-modal-loading', this.$modal);
        var $error = $(".NB-error-delete", this.$modal).hide();
        var $delete = $('.NB-action-delete', this.$modal);
        var $feedlist = $(".NB-feedlist", this.$modal);
        $loading.addClass('NB-active');
        $delete.addClass('NB-disabled').text(gettext('Deleting...'));
        NEWSBLUR.reader.flags['reloading_feeds'] = true;

        console.log(["Deleting feeds by folder", highlighted_feeds]);

        if (this.options.hierarchy == 'flat') {
            // Ignore folder when flat, which will delte feed out of all folders
            highlighted_feeds = _.map(highlighted_feeds, function (feed_folder) {
                return [feed_folder[0], null];
            });
        }

        NEWSBLUR.assets.delete_feeds_by_folder(highlighted_feeds, function () {
            NEWSBLUR.reader.flags['reloading_feeds'] = false;
            $loading.removeClass('NB-active');
            self.reset_feeds();
            $feedlist.replaceWith(self.make_feeds());
            self.change_selection();
            NEWSBLUR.assets.feeds.trigger('reset');
            $delete.text(gettext('Deleted!'));
            if (self._open_folder) self.toggle_folder_add();
        }, function (error) {
            NEWSBLUR.reader.flags['reloading_feeds'] = false;
            $loading.removeClass('NB-active');
            self.change_selection();
            $error.show().text(gettext("Sorry, there was a problem deleting feeds."));
        });
    },

    // ===========
    // = Actions =
    // ===========

    handle_click: function (elem, e) {
        var self = this;

        $.targetIs(e, { tagSelector: '.NB-modal-tab' },
            _.bind(function ($t, $p) {
                e.preventDefault();

                this.switch_tab($t.hasClass('NB-modal-tab-ai') ? 'ai' : 'hand');
            }, this));

        $.targetIs(e, { tagSelector: '.NB-organizer-action', childOf: '.NB-organizer-sorts' },
            _.bind(function ($t, $p) {
                e.preventDefault();

                var sort = $t.attr('class').match(/\bNB-action-(\w+)\b/)[1];
                this.change_sort(sort);
            }, this));

        $.targetIs(e, { tagSelector: '.NB-organizer-action', childOf: '.NB-organizer-selects' },
            _.bind(function ($t, $p) {
                e.preventDefault();

                var select = $t.attr('class').match(/\bNB-action-select-(\w+)\b/)[1];
                this.change_select(select);
            }, this));

        $.targetIs(e, { tagSelector: '.NB-organizer-hierarchy' },
            _.bind(function ($t, $p) {
                e.preventDefault();

                var hierarchy = $t.hasClass('NB-organizer-hierarchy-nested') ? 'nested' : 'flat';
                if (this.options.hierarchy == hierarchy) return;

                this.toggle_hierarchy(hierarchy);
            }, this));

        $.targetIs(e, { tagSelector: '.NB-icon-add' },
            _.bind(function ($t, $p) {
                e.preventDefault();

                this.toggle_folder_add();
            }, this));

        $.targetIs(e, { tagSelector: '.NB-action-move' },
            _.bind(function ($t, $p) {
                e.preventDefault();

                if ($t.is('.NB-disabled')) return;
                this.move_feeds();
            }, this));

        $.targetIs(e, { tagSelector: '.NB-action-delete' },
            _.bind(function ($t, $p) {
                e.preventDefault();

                if ($t.is('.NB-disabled')) return;
                this.delete_feeds();
            }, this));
    },

    handle_change: function (elem, e) {
        $.targetIs(e, { tagSelector: '.NB-folders', childOf: '.NB-organizer-sidebar-folderjump' },
            _.bind(function ($t, $p) {
                // Folder values are "river:<folder title>" (make_folders in reader_utils.js)
                this.jump_to_folder($t.val().replace(/^river:/, ''));
            }, this));
    },

    toggle_folder_add: function () {
        var $folder = $(".NB-add-folder", this.$modal);
        var $icon = $(".NB-icon-add", this.$modal);

        if (this._open_folder) {
            $folder.slideUp(300);
            $icon.removeClass('NB-active');
            this._open_folder = false;
        } else {
            this._open_folder = true;
            $icon.addClass('NB-active');
            $folder.slideDown(300);
        }
    },

    jump_to_folder: function (folder_title) {
        if (this.options.hierarchy != 'nested') this.toggle_hierarchy('nested');
        var $feedlist = $('.NB-feedchooser', this.$modal);
        var $folder_title = $(".folder_title_text", $feedlist).filter(function (i) {
            console.log(["folder", this, _.string.trim($(this).text()), folder_title]);
            return _.string.trim($(this).text()) == folder_title;
        });
        if ($folder_title.length) $feedlist.scrollTo($folder_title, {
            duration: 850,
            axis: 'y',
            easing: 'easeInOutCubic',
            offset: -4,
            queue: false
        });
    }

});
