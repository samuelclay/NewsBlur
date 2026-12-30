// relevance_groups_view.js: a list in relevance order drawn in its five groups (common/relevance_order.js), inside the
// story titles (views/story_titles_view.js draw_relevance). Each group's header sits right before its first row, as a
// sibling of the rows, so every layout's own row markup, paging and selection stay as they are: the header sticks to
// the top of the list while its rows scroll, and the next header slides over it. A header has the Signal bars, the
// group's name, its unread count, the collapse control and a menu with Mark as read. Above the rows sit the first run
// card and the ranking line; below them, once the list has paged to its end, the end lines.
//
// Only a list the server served in relevance order is drawn here. Every other list, and every account that never
// chooses Relevance, never reaches this file.
NEWSBLUR.Views.RelevanceGroups = function (titles) {
    this.titles = titles;
    this.$headers = {};
    this.bind_events();
};

_.extend(NEWSBLUR.Views.RelevanceGroups.prototype, {

    rules: function () {
        return NEWSBLUR.relevance_order;
    },

    state: function () {
        return this.titles.collection.relevance;
    },

    // relevance_groups_view.js: the rows in the list's order, as the collection holds them.
    rows: function () {
        var el = this.titles.el;
        return _.compact(this.titles.collection.map(function (story) {
            var view = story.story_title_view;
            return view && view.el.parentNode === el ? view : null;
        }));
    },

    bind_events: function () {
        var self = this;
        var $el = this.titles.$el;
        $el.off('.relevance');
        $el.on('click.relevance', '.NB-relevance-tier-header', function (e) {
            if ($(e.target).closest('.NB-relevance-tier-menu').length) return;
            e.preventDefault();
            self.toggle(parseInt($(this).attr('data-tier'), 10));
        });
        $el.on('keydown.relevance', '.NB-relevance-tier-header', function (e) {
            if (e.target !== this || (e.which != 13 && e.which != 32)) return;
            e.preventDefault();
            e.stopPropagation();
            self.toggle(parseInt($(this).attr('data-tier'), 10));
        });
        $el.on('click.relevance', '.NB-relevance-tier-menu', function (e) {
            e.preventDefault();
            e.stopPropagation();
            self.open_menu(parseInt($(this).closest('.NB-relevance-tier-header').attr('data-tier'), 10), $(this));
        });
        $el.on('click.relevance', '.NB-relevance-action', function (e) {
            e.preventDefault();
            e.stopPropagation();
            self.act($(this).attr('data-action'));
        });
    },

    // relevance_groups_view.js: everything around the rows, drawn again whenever the rows, the counts or a group's
    // state change. Headers are kept by group, so one that has the keyboard focus keeps it.
    draw: function () {
        var state = this.state();
        if (!state) return;
        var rules = this.rules();
        var el = this.titles.el;
        var rows = this.rows();
        var stories = this.titles.collection.models;
        var groups = rules.groups(state, stories);
        var drawn = {};

        _.each(rows, function (view) {
            view.$el.toggleClass('NB-relevance-collapsed-row', rules.hides(state, view.model));
        });

        _.each(groups, function (group, index) {
            drawn[group.tier] = true;
            var $header = this.header(group);
            var first = _.find(rows, function (view) { return view.model.get('relevance_tier') == group.tier; });
            var before = first && first.el;
            if (!before) {
                // relevance_groups_view.js: a collapsed group with nothing loaded sits before the next group's rows.
                var next = _.find(rows, function (view) { return view.model.get('relevance_tier') < group.tier; });
                before = next ? (this.$headers[next.model.get('relevance_tier')] || $(next.el))[0] : this.end_anchor();
            }
            if ($header[0].nextSibling !== before || $header[0].parentNode !== el) el.insertBefore($header[0], before || null);
        }, this);
        _.each(this.$headers, function ($header, tier) {
            if (!drawn[tier]) {
                $header.remove();
                delete this.$headers[tier];
            }
        }, this);

        this.draw_intro(state, stories);
        this.draw_end(state, stories);
    },

    // relevance_groups_view.js: the element the end of the list goes before: the end line, or nothing.
    end_anchor: function () {
        var $end = this.titles.$el.children('.NB-relevance-end, .NB-end-line').first();
        return $end.length ? $end[0] : null;
    },

    header: function (group) {
        var $header = this.$headers[group.tier];
        if (!$header) {
            $header = $.make('div', {
                className: 'NB-relevance-tier-header',
                role: 'button',
                tabindex: '0',
                'data-tier': group.tier
            }, [
                $.make('span', { className: 'NB-relevance-tier-collapse', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-relevance-tier-glyph NB-relevance-glyph-signal', 'aria-hidden': 'true' },
                    _.map(_.range(4), function (i) { return $.make('i', { className: i < group.level ? 'NB-on' : '' }); })),
                $.make('span', { className: 'NB-relevance-tier-label' }, [
                    $.make('span', { className: 'NB-relevance-tier-name' }),
                    $.make('span', { className: 'NB-relevance-tier-hidden' })
                ]),
                $.make('span', { className: 'NB-relevance-tier-count' }),
                $.make('span', {
                    className: 'NB-relevance-tier-menu',
                    role: 'button',
                    tabindex: '0',
                    'aria-label': gettext('Group options'),
                    'data-tip': gettext('Group options')
                })
            ]);
            this.$headers[group.tier] = $header;
        }
        $header.toggleClass('NB-collapsed', group.collapsed).attr('aria-expanded', group.collapsed ? 'false' : 'true');
        $header.find('.NB-relevance-tier-name').text(group.label);
        $header.find('.NB-relevance-tier-hidden').text(group.hidden || '').toggle(!!group.hidden);
        $header.find('.NB-relevance-tier-count').text(Inflector.commas(group.count)).attr('title', group.count_title);
        return $header;
    },

    // relevance_groups_view.js: the first run card and the ranking line, right after the team banner or a river's
    // explainer when the list has one.
    draw_intro: function (state, stories) {
        var rules = this.rules();
        var intro = rules.intro(state, stories, !!NEWSBLUR.assets.preference('relevance_intro_dismissed'));
        if (state.stale) {
            intro.line = { kind: 'stale', text: gettext('New stories arrived after this order was made.'), action: 'refresh',
                action_title: gettext('Refresh') };
        }
        var key = JSON.stringify(intro);
        var $intro = this.titles.$el.children('.NB-relevance-intro');
        if ($intro.length && $intro.data('key') == key) return;
        $intro.remove();
        if (!intro.card && !intro.line) return;
        $intro = $.make('div', { className: 'NB-relevance-intro' }, _.compact([
            intro.card && $.make('div', { className: 'NB-story-titles-explainer NB-relevance-card' }, [
                $.make('div', { className: 'NB-story-titles-explainer-header' }, [
                    $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-sort NB-relevance-card-icon', 'aria-hidden': 'true' }),
                    $.make('div', { className: 'NB-story-titles-explainer-label' }, gettext('Relevance')),
                    $.make('div', { className: 'NB-story-titles-explainer-rule' }),
                    $.make('button', { type: 'button', className: 'NB-relevance-card-close NB-relevance-action', 'data-action': 'dismiss',
                        'aria-label': gettext('Dismiss') }, [
                        $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-x', 'aria-hidden': 'true' })
                    ])
                ]),
                $.make('div', { className: 'NB-story-titles-explainer-body' }, intro.card.text),
                $.make('div', { className: 'NB-relevance-card-actions' }, [
                    $.make('button', { type: 'button', className: 'NB-relevance-button NB-relevance-button-quiet NB-relevance-action',
                        'data-action': 'dismiss' }, gettext('Got it')),
                    $.make('button', { type: 'button', className: 'NB-relevance-link NB-relevance-action', 'data-action': 'learned' },
                        intro.card.link)
                ])
            ]),
            intro.line && this.make_line(intro.line, 'NB-relevance-ranking')
        ]));
        $intro.data('key', key);
        var $after = this.titles.$el.children('.NB-team-folder-banner, .NB-story-titles-explainer').last();
        if ($after.length) {
            $after.after($intro);
        } else {
            this.titles.$el.prepend($intro);
        }
    },

    make_line: function (line, class_name) {
        return $.make('div', { className: class_name + ' NB-relevance-line-' + line.kind }, _.compact([
            line.kind == 'ranking' && $.make('span', { className: 'NB-relevance-ranking-spinner', 'aria-hidden': 'true' }),
            line.kind == 'ranked' && $.make('span', { className: 'NB-relevance-icon NB-relevance-icon-check', 'aria-hidden': 'true' }),
            $.make('span', { className: 'NB-relevance-line-text' }, line.text),
            line.action && $.make('button', { type: 'button', className: 'NB-relevance-button NB-relevance-button-quiet NB-relevance-action',
                'data-action': line.action }, line.action_title)
        ]));
    },

    // relevance_groups_view.js: the end lines, once the list has paged to its end (story_titles_view.js
    // show_no_more_stories draws the end line they sit above).
    draw_end: function (state, stories) {
        var lines = this.titles.collection.no_more_stories ? this.rules().end_lines(state, stories) : [];
        var key = JSON.stringify(lines);
        var $end = this.titles.$el.children('.NB-relevance-end');
        if ($end.length && $end.data('key') == key && $end.next('.NB-end-line').length) return;
        $end.remove();
        if (!lines.length) return;
        $end = $.make('div', { className: 'NB-relevance-end' }, _.map(lines, function (line) {
            return this.make_line(line, 'NB-relevance-end-line');
        }, this));
        $end.data('key', key);
        var $end_line = this.titles.$el.children('.NB-end-line').last();
        if ($end_line.length) {
            $end_line.before($end);
        } else {
            this.titles.$el.append($end);
        }
    },

    act: function (action) {
        var state = this.state();
        if (action == 'dismiss') {
            NEWSBLUR.assets.preference('relevance_intro_dismissed', true);
            this.draw();
        } else if (action == 'learned') {
            NEWSBLUR.reader.open_relevance_modal({ scope: this.on_team() ? 'team' : 'personal' });
        } else if (action == 'refresh' || action == 'sort') {
            NEWSBLUR.reader.reopen_relevance_list();
        } else if (action == 'show' && state) {
            _.each(_.keys(state.collapsed), function (tier) { this.toggle(parseInt(tier, 10), true); }, this);
        }
    },

    // relevance_groups_view.js: whether the open list is ranked by the team's taste: a team folder or a team site.
    on_team: function () {
        var reader = NEWSBLUR.reader;
        if (!NEWSBLUR.assets.team_folders) return false;
        if (reader.flags.river_view) {
            var folder = reader.active_folder;
            return !!(folder && folder.team_folder && folder.team_folder());
        }
        return !!NEWSBLUR.assets.is_team_site(reader.active_feed);
    },

    // relevance_groups_view.js: collapse a group or open it again. Collapsing sends nothing but the save of the
    // person's collapsed groups for this list (common/assetmodel.js save_relevance_collapsed). A collapsed header
    // keeps its count. Collapsing a group whose header is stuck at the top of the list brings the list back to that
    // header, so the reader isn't left deep in the next group. Opening a group the list paged past asks for its
    // stories (reader.js open_relevance_group).
    toggle: function (tier, open) {
        var state = this.state();
        if (!state) return;
        var collapse = open ? false : !state.collapsed[tier];
        if (!collapse && !state.collapsed[tier]) return;
        var $header = this.$headers[tier];
        var natural = collapse && $header ? this.natural_top($header) : null;
        if (collapse) {
            state.collapsed[tier] = true;
        } else {
            NEWSBLUR.reader.open_relevance_group(tier);
        }
        NEWSBLUR.assets.save_relevance_collapsed(state.place, state.collapsed);
        this.draw();
        if (natural !== null && natural < this.scroll_top()) this.scroll_to(natural);
        this.titles.fill_out();
    },

    // relevance_groups_view.js: where a header sits in the list's flow, in the list's scroll, though it may be stuck
    // at the top: right after the element before it.
    natural_top: function ($header) {
        var previous = $header[0].previousElementSibling;
        var top = previous ? previous.getBoundingClientRect().bottom : this.titles.el.getBoundingClientRect().top;
        if (this.titles.page_scrolls()) return top + window.pageYOffset - (window.innerHeight - this.titles.viewport_height());
        return top - this.titles.$story_titles[0].getBoundingClientRect().top + this.titles.$story_titles.scrollTop();
    },

    scroll_top: function () {
        if (this.titles.page_scrolls()) return window.pageYOffset;
        return this.titles.$story_titles.scrollTop();
    },

    scroll_to: function (top) {
        if (this.titles.page_scrolls()) {
            window.scrollTo(0, top);
        } else {
            this.titles.$story_titles.scrollTop(top);
        }
    },

    // relevance_groups_view.js: the header's menu: Mark as read for the group's unread stories (reader.js
    // mark_relevance_group_read).
    open_menu: function (tier, $button) {
        this.close_menu();
        var state = this.state();
        if (!state) return;
        var count = this.rules().counts(state, this.titles.collection.models).counts[tier];
        var $menu = $.make('div', { className: 'NB-relevance-tier-menu-list', role: 'menu' }, [
            $.make('div', {
                className: 'NB-relevance-tier-menu-item' + (count ? '' : ' NB-disabled'),
                role: 'menuitem',
                tabindex: '0'
            }, [
                $.make('span', { className: 'NB-relevance-tier-menu-icon', 'aria-hidden': 'true' }),
                $.make('span', { className: 'NB-relevance-tier-menu-title' }, gettext('Mark as read')),
                $.make('span', { className: 'NB-relevance-tier-menu-subtitle' },
                    interpolate(ngettext('%(count)s unread story in %(group)s', '%(count)s unread stories in %(group)s', count),
                        { count: Inflector.commas(count), group: this.rules().tier_label(tier) }, true))
            ])
        ]);
        $('body').append($menu);
        var box = $button[0].getBoundingClientRect();
        var width = $menu.outerWidth();
        $menu.css({
            top: box.bottom + window.pageYOffset + 4,
            left: Math.max(8, Math.min(box.right - width, $(window).width() - width - 8)) + window.pageXOffset
        });
        var self = this;
        var choose = function (e) {
            e.preventDefault();
            e.stopPropagation();
            self.close_menu();
            if (count) NEWSBLUR.reader.mark_relevance_group_read(tier);
        };
        $menu.on('click', '.NB-relevance-tier-menu-item', choose);
        $menu.on('keydown', '.NB-relevance-tier-menu-item', function (e) {
            if (e.which == 13 || e.which == 32) choose(e);
        });
        this.menu_closer = function (e) {
            if (e.type == 'keydown' && e.which != 27) return;
            if (e.type == 'mousedown' && $(e.target).closest('.NB-relevance-tier-menu-list').length) return;
            if (e.type == 'keydown') {
                e.preventDefault();
                e.stopPropagation();
            }
            self.close_menu();
        };
        document.addEventListener('mousedown', this.menu_closer, true);
        document.addEventListener('keydown', this.menu_closer, true);
        this.$menu = $menu;
        $menu.find('.NB-relevance-tier-menu-item').focus();
    },

    close_menu: function () {
        if (this.$menu) this.$menu.remove();
        this.$menu = null;
        if (this.menu_closer) {
            document.removeEventListener('mousedown', this.menu_closer, true);
            document.removeEventListener('keydown', this.menu_closer, true);
            this.menu_closer = null;
        }
    },

    // relevance_groups_view.js: a group opened again after the list paged past it pages on its own as the reader
    // scrolls to the end of its rows (reader.js load_relevance_group_page).
    page_groups: function () {
        var state = this.state();
        if (!state) return;
        var viewport = this.titles.viewport_height();
        _.each(state.chains, function (chain, tier) {
            if (chain.done || chain.loading || state.collapsed[tier]) return;
            var last = _.last(_.filter(this.rows(), function (view) { return view.model.get('relevance_tier') == tier; }));
            if (!last) return;
            var bottom = last.el.getBoundingClientRect().bottom;
            if (bottom < window.innerHeight + viewport) NEWSBLUR.reader.load_relevance_group_page(parseInt(tier, 10));
        }, this);
    },

    // relevance_groups_view.js: how far below the top of the list mark read on scroll looks for the row the reader is
    // on: past a header stuck there.
    header_height: function () {
        var $header = _.find(this.$headers, function ($h) { return $h[0].offsetHeight; });
        return $header ? $header[0].offsetHeight : 0;
    },

    remove: function () {
        this.close_menu();
        this.titles.$el.off('.relevance');
        _.invoke(_.values(this.$headers), 'remove');
        this.titles.$el.children('.NB-relevance-intro, .NB-relevance-end').remove();
        this.$headers = {};
    }
});
