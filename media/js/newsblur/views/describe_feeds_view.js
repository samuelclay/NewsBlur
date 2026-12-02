// describe_feeds_view.js: the Describe tab of the Add Site view.
//
// A written description of what you want to read is sent to /discover/describe/start,
// which runs the pipeline in apps/describe/pipeline.py. Results stream in over the
// socket as describe:* events (relayed by node/describe.coffee); when the socket is
// quiet the view polls /discover/describe/status so nothing is missed. The last 20
// searches live in a rail on the left and replay instantly from the server cache.
NEWSBLUR.Views.DescribeFeedsView = Backbone.View.extend({

    className: 'NB-describe',

    events: {
        "click .NB-describe-submit": "submit_prompt",
        "keydown .NB-describe-input": "handle_input_keydown",
        "input .NB-describe-input": "handle_input_change",
        "click .NB-describe-history-item": "open_history_item",
        "click .NB-describe-history-delete": "delete_history_item",
        "click .NB-describe-new-search": "start_new_search",
        "click .NB-describe-search-again": "search_again",
        "click .NB-describe-upgrade": "open_upgrade",
        "click .NB-describe-example": "use_example"
    },

    POLL_INTERVAL: 2500,
    SOCKET_GRACE: 6000,

    // describe_feeds_view.js: pipeline phases in order, as shown in the progress stepper.
    PHASES: [
        { id: 'expanding', label: function () { return gettext('Reading'); } },
        { id: 'searching', label: function () { return gettext('Searching feeds'); } },
        { id: 'judging', label: function () { return gettext('Judging'); } },
        { id: 'hunting', label: function () { return gettext('Searching the web'); } },
        { id: 'complete', label: function () { return gettext('Done'); } }
    ],

    // describe_feeds_view.js: shown before a first search. Varied on purpose, so a newcomer sees that a
    // description can name a subject, a format, a voice or a kind of author, not just a keyword.
    EXAMPLES: [
        function () { return gettext('Reviews of new iOS apps with lots of screenshots'); },
        function () { return gettext('Long essays about cities, housing and public transit'); },
        function () { return gettext('Indie game developers writing about their work in progress'); },
        function () { return gettext('Weeknight vegetarian recipes with step-by-step photos'); },
        function () { return gettext('Scientists explaining new research in plain language'); },
        function () { return gettext('Personal blogs about restoring old houses'); },
        function () { return gettext('Film photography with notes on cameras and film stocks'); },
        function () { return gettext('Local news and events in Portland, Oregon'); },
        function () { return gettext('Book reviews of new science fiction and fantasy'); },
        function () { return gettext('Engineers writing about how large systems fail'); },
        function () { return gettext('Bike touring and long-distance cycling trip reports'); }
    ],

    initialize: function (options) {
        this.options = options || {};
        this.add_site_view = this.options.add_site_view;
        this.history = [];
        this.usage = null;
        this.search = null;
        this.rows = {};
        this.cards = {};
        this.poll_timer = null;
        this.last_event_at = 0;
        this.pending_scroll_top = this.options.initial_scroll_top || null;
        this.history_loaded = false;
        // describe_feeds_view.js: bumped by each search picked, started or cleared; see open_search.
        this.navigation = 0;
    },

    close: function () {
        this.navigation += 1;
        this.stop_polling();
        this.$el.remove();
    },

    // =============
    // = Rendering =
    // =============

    render: function () {
        this.$el.html([
            NEWSBLUR.Globals.is_authenticated ? $.make('div', { className: 'NB-describe-rail' }, [
                $.make('div', { className: 'NB-describe-rail-header' }, [
                    $.make('div', { className: 'NB-describe-rail-title' }, gettext('Your searches')),
                    $.make('div', { className: 'NB-describe-new-search', role: 'button' }, [
                        $.make('span', { className: 'NB-describe-new-search-plus' }, '+'),
                        gettext('New')
                    ])
                ]),
                $.make('div', { className: 'NB-describe-history' }),
                $.make('div', { className: 'NB-describe-usage' })
            ]) : null,
            $.make('div', { className: 'NB-describe-main' }, [
                $.make('div', { className: 'NB-describe-composer' }, [
                    $.make('div', { className: 'NB-describe-composer-box' }, [
                        $.make('img', { className: 'NB-describe-composer-icon', src: '/media/img/icons/lucide/sparkles.svg' }),
                        $.make('textarea', {
                            className: 'NB-describe-input',
                            rows: 1,
                            placeholder: gettext('Describe the feeds you’re looking for')
                        }),
                        $.make('div', { className: 'NB-describe-submit NB-modal-submit-button NB-modal-submit-green', role: 'button' }, gettext('Find feeds')),
                        NEWSBLUR.Globals.is_authenticated ? null : $.make('a', {
                            className: 'NB-describe-login NB-modal-submit-button NB-modal-submit-grey',
                            href: '/account/login?next=%2Fadd%2Fdescribe'
                        }, gettext('Log In or Sign Up'))
                    ].filter(Boolean)),
                    $.make('div', { className: 'NB-describe-composer-hint' }, gettext('NewsBlur reads your description, searches its index of feeds and the open web, then judges every match. It can take a minute.'))
                ]),
                $.make('div', { className: 'NB-describe-status NB-hidden' }),
                $.make('div', { className: 'NB-describe-body' })
            ])
        ].filter(Boolean));
        this.$el.data('view', this);
        this.render_empty_state();
        if (NEWSBLUR.Globals.is_authenticated) this.load_history();

        if (this.options.initial_search_id) {
            if (this.options.shared_prompt) this.set_url_prompt(this.options.shared_prompt, this.options.share_token);
            this.open_search(this.options.initial_search_id, { scroll_top: this.pending_scroll_top });
        } else if (this.options.shared_prompt) {
            this.open_shared_prompt(this.options.shared_prompt, this.options.share_token, this.pending_scroll_top);
        } else if (this.options.initial_query) {
            this.$('.NB-describe-input').val(this.options.initial_query);
            this.start_search(this.options.initial_query);
        }
        return this;
    },

    // describe_feeds_view.js: called whenever the Add Site view re-renders this tab, including after the
    // Grid/List toggle or a column change, so the results are rebuilt in the new layout.
    on_shown: function () {
        this.autosize_input();
        if (this.search && this.rendered_layout !== this.current_layout()) {
            this.pending_scroll_top = this.scroll_top();
            // describe_feeds_view.js: streamed and polled updates change this.rows and the card order, not
            // the payload the search was opened with, so rebuild from what is on screen now.
            this.search.results = _.compact(_.map(this.card_order || [], _.bind(function (feed_id) {
                return this.rows[feed_id];
            }, this)));
            this.show_search(this.search);
        }
        if (!this.search) {
            this.$('.NB-describe-input').focus();
        }
    },

    current_layout: function () {
        return [this.add_site_view.view_mode, NEWSBLUR.assets.preference('add_site_grid_columns') || 'auto'].join(':');
    },

    render_empty_state: function () {
        var self = this;
        var $examples = $.make('div', { className: 'NB-describe-examples' }, _.map(this.EXAMPLES, function (example) {
            var text = example();
            return $.make('div', { className: 'NB-describe-example', role: 'button', 'data-prompt': text }, [
                $.make('img', { src: '/media/img/icons/lucide/sparkles.svg', className: 'NB-describe-example-icon' }),
                $.make('span', text)
            ]);
        }));
        this.$('.NB-describe-body').html($.make('div', { className: 'NB-describe-empty' }, [
            $.make('div', { className: 'NB-describe-empty-title' }, gettext('Try describing something like')),
            $examples
        ]));
        this.$('.NB-describe-status').addClass('NB-hidden').empty();
    },

    render_upgrade_state: function (message) {
        this.$('.NB-describe-body').html($.make('div', { className: 'NB-describe-upgrade-card' }, [
            $.make('img', { src: '/media/img/icons/lucide/sparkles.svg', className: 'NB-describe-upgrade-icon' }),
            $.make('div', { className: 'NB-describe-upgrade-title' }, gettext('Find feeds by describing them')),
            $.make('div', { className: 'NB-describe-upgrade-desc' }, message || gettext('Describing the feeds you want is a Premium Archive feature. Upgrade to search by description.')),
            $.make('div', { className: 'NB-describe-upgrade NB-modal-submit-button NB-modal-submit-green', role: 'button' }, gettext('Upgrade to Premium Archive'))
        ]));
    },

    // ===========
    // = History =
    // ===========

    load_history: function () {
        var self = this;
        NEWSBLUR.assets.make_request('/discover/describe/history', {}, function (data) {
            self.history = data.searches || [];
            self.usage = data.usage || null;
            self.history_loaded = true;
            self.render_history();
            self.render_usage();
            if (self.usage && self.usage.limit === 0 && !self.search) {
                self.render_upgrade_state();
            }
        }, function () {
            self.history_loaded = true;
            self.render_history();
        }, { request_type: 'GET' });
    },

    render_history: function () {
        var self = this;
        var $history = this.$('.NB-describe-history');
        if (!this.history.length) {
            $history.html($.make('div', { className: 'NB-describe-history-empty' },
                this.history_loaded ? gettext('Searches you run will be kept here.') : gettext('Loading…')));
            return;
        }
        var active_id = this.search && this.search.id;
        $history.html(_.map(this.history, function (entry) {
            var is_active = entry.id === active_id;
            var is_running = entry.status === 'queued' || entry.status === 'running';
            var meta;
            if (entry.status === 'error') {
                meta = gettext('Failed');
            } else if (is_running) {
                meta = gettext('Searching…');
            } else {
                meta = interpolate(ngettext('%(count)s feed', '%(count)s feeds', entry.result_count), {count: entry.result_count}, true);
            }
            return $.make('div', {
                className: 'NB-describe-history-item' + (is_active ? ' NB-active' : '') + (is_running ? ' NB-running' : ''),
                'data-search-id': entry.id,
                role: 'button'
            }, [
                $.make('div', { className: 'NB-describe-history-prompt', dir: 'auto' }, self.plain(entry.prompt)),
                $.make('div', { className: 'NB-describe-history-meta' }, [
                    $.make('span', { className: 'NB-describe-history-count' }, meta),
                    $.make('span', { className: 'NB-describe-history-date' }, self.relative_date(entry.created_date))
                ]),
                $.make('div', { className: 'NB-describe-history-delete', title: gettext('Remove from history'), role: 'button' }, '×')
            ]);
        }));
    },

    render_usage: function () {
        this.$('.NB-describe-usage').text(this.usage_label());
    },

    // describe_feeds_view.js: the line under the composer. Describe is part of Premium Archive and Premium Pro,
    // so a plan without it (a limit of 0, apps/describe/usage.py) is told so. A plan with it shows no count:
    // the daily ceiling is only mentioned by the server when a search is refused for reaching it.
    usage_label: function () {
        if (this.usage && this.usage.limit === 0) return gettext('Premium Archive feature');
        return '';
    },

    update_history_entry: function (search) {
        var entry = _.find(this.history, function (e) { return e.id === search.id; });
        var summary = {
            id: search.id,
            prompt: search.prompt,
            status: search.status,
            phase: search.phase,
            created_date: search.created_date,
            completed_date: search.completed_date,
            result_count: search.result_count
        };
        if (entry) {
            _.extend(entry, summary);
        } else {
            this.history.unshift(summary);
        }
        this.render_history();
    },

    open_history_item: function (e) {
        if ($(e.target).closest('.NB-describe-history-delete').length) return;
        var search_id = $(e.currentTarget).data('search-id');
        if (this.search && this.search.id === search_id) return;
        this.open_search(search_id);
    },

    delete_history_item: function (e) {
        e.preventDefault();
        e.stopPropagation();
        var self = this;
        var $item = $(e.currentTarget).closest('.NB-describe-history-item');
        var search_id = $item.data('search-id');
        $item.addClass('NB-deleting');
        NEWSBLUR.assets.make_request('/discover/describe/delete', { search_id: search_id }, function (data) {
            self.history = data.searches || _.reject(self.history, function (e) { return e.id === search_id; });
            if (self.search && self.search.id === search_id) {
                self.start_new_search();
            }
            self.render_history();
        }, function () {
            $item.removeClass('NB-deleting');
        });
    },

    start_new_search: function () {
        this.clear_search();
        this.set_url_prompt('');
    },

    clear_search: function () {
        this.stop_polling();
        this.navigation += 1;
        this.search = null;
        this.loading_search_id = null;
        this.pending_scroll_top = null;
        this.rows = {};
        this.cards = {};
        this.$('.NB-describe-input').val('');
        this.autosize_input();
        this.render_history();
        if (this.usage && this.usage.limit === 0) {
            this.render_upgrade_state();
        } else {
            this.render_empty_state();
        }
        this.$('.NB-describe-input').focus();
    },

    // =============
    // = Searching =
    // =============

    submit_prompt: function () {
        var prompt = (this.$('.NB-describe-input').val() || '').trim();
        if (!prompt) {
            this.$('.NB-describe-input').focus();
            return;
        }
        this.start_search(prompt);
    },

    search_again: function () {
        if (!this.search) return;
        this.start_search(this.search.prompt, this.search.id, true);
    },

    use_example: function (e) {
        this.search_for_prompt($(e.currentTarget).data('prompt'));
    },

    // describe_feeds_view.js: fill the composer with a prompt from outside it (an example, or text handed
    // over by the add-feed popover through add_site_view.js navigate_to_state) and start that search.
    search_for_prompt: function (prompt) {
        this.$('.NB-describe-input').val(prompt);
        this.autosize_input();
        this.start_search(prompt);
    },

    handle_input_keydown: function (e) {
        if (e.which === 13 && !e.shiftKey) {
            e.preventDefault();
            this.submit_prompt();
        }
    },

    handle_input_change: function () {
        this.autosize_input();
    },

    // describe_feeds_view.js: the textarea is border-box (reader.css), so scrollHeight maps straight to height.
    autosize_input: function () {
        var $input = this.$('.NB-describe-input');
        if (!$input.length) return;
        $input.css('height', '44px');
        var needed = $input[0].scrollHeight;
        if (needed > 44) {
            $input.css('height', Math.min(160, needed) + 'px');
        }
    },

    start_search: function (prompt, search_id, refresh) {
        var self = this;
        prompt = prompt.trim().replace(/\s+/g, ' ');
        var $submit = this.$('.NB-describe-submit');
        if ($submit.hasClass('NB-disabled')) return;
        // describe_feeds_view.js: one search runs per reader at a time (apps/describe/views.py start_search),
        // so a new description waits for the one still running rather than costing it its updates.
        if (this.search && !this.is_finished(this.search)) {
            this.show_notice(gettext('You already have a search running. Wait for it to finish first.'));
            return;
        }
        if (!NEWSBLUR.Globals.is_authenticated) {
            this.open_shared_prompt(prompt, this.url_prompt === prompt && this.share_token);
            return;
        }
        if (prompt.length >= 3 && prompt.length <= 500 && this.url_prompt !== prompt) this.set_url_prompt(prompt);
        $submit.addClass('NB-disabled').text(gettext('Starting…'));
        var navigation = this.navigation += 1;

        var params = { prompt: prompt };
        if (search_id) params.search_id = search_id;
        if (refresh && !search_id) params.refresh = '1';

        // describe_feeds_view.js: assetmodel.js make_request sends every response with code < 0 here, and a
        // failed request too, which carries no code. A refusal can bring the reader's allowance and, on a
        // plan without Describe, the upgrade offer.
        var refused = function (data) {
            $submit.removeClass('NB-disabled').text(gettext('Find feeds'));
            if (navigation !== self.navigation) return;
            if (self.search) self.set_url_prompt(self.search.prompt, self.search.share_token);
            data = data && data.code < 0 ? data : {};
            if (data.usage) {
                self.usage = data.usage;
                self.render_usage();
            }
            if (data.upgrade) {
                self.render_upgrade_state(data.message);
                return;
            }
            var message = data.message || gettext('The search could not be started.');
            if (self.search) {
                self.show_notice(message);
            } else {
                self.show_error(message);
            }
        };

        NEWSBLUR.assets.make_request('/discover/describe/start', params, function (data) {
            if (!(data.code > 0 && data.search)) {
                refused(data);
                return;
            }
            $submit.removeClass('NB-disabled').text(gettext('Find feeds'));
            // describe_feeds_view.js: the search runs and counts either way; a pick made while it started keeps
            // the screen.
            self.usage = data.usage || self.usage;
            self.render_usage();
            if (navigation !== self.navigation) {
                self.update_history_entry(data.search);
                return;
            }
            self.stop_polling();
            self.show_search(data.search);
            self.update_history_entry(data.search);
            if (!self.is_finished(data.search)) self.begin_streaming();
        }, refused);
    },

    set_url_prompt: function (prompt, share_token) {
        var replace = this.url_prompt === prompt && !!share_token && !this.share_token;
        this.url_prompt = prompt;
        this.share_token = share_token || '';
        if (this.add_site_view.active_tab === 'describe' && this.add_site_view.describe_view === this) {
            this.add_site_view.update_url({ replace: replace });
        }
        if (!NEWSBLUR.Globals.is_authenticated) {
            this.$('.NB-describe-login').attr('href', '/account/login?next=' + encodeURIComponent(
                this.add_site_view.describe_url()
            ));
        }
    },

    open_shared_prompt: function (prompt, share_token, scroll_top) {
        this.clear_search();
        this.set_url_prompt(prompt, share_token);
        if (!prompt) return;
        this.pending_scroll_top = scroll_top || null;
        this.$('.NB-describe-input').val(prompt);
        this.autosize_input();
        var self = this;
        var navigation = this.navigation;
        var params = { prompt: prompt };
        if (share_token) params.share_token = share_token;
        NEWSBLUR.assets.make_request('/discover/describe/lookup', params, function (data) {
            if (navigation !== self.navigation) return;
            if (!data.search) {
                if (data.message) self.show_notice(data.message);
                return;
            }
            if (share_token && !data.search.share_token) data.search.share_token = share_token;
            self.show_search(data.search);
            if (!self.is_finished(data.search)) self.begin_streaming();
        }, function () {
            if (navigation === self.navigation) self.show_error(gettext('That search could not be loaded.'));
        }, { request_type: 'GET' });
    },

    open_search: function (search_id, options) {
        var self = this;
        options = options || {};
        this.stop_polling();
        // describe_feeds_view.js: only the last search picked (or New, or a search just started) may draw;
        // an answer for one picked earlier that arrives later is dropped.
        var navigation = this.navigation += 1;
        this.loading_search_id = search_id;
        this.pending_scroll_top = options.scroll_top || null;
        this.$('.NB-describe-body').html($.make('div', { className: 'NB-describe-loading' }, gettext('Loading your search…')));
        NEWSBLUR.assets.make_request('/discover/describe/status', { search_id: search_id }, function (data) {
            if (navigation !== self.navigation) return;
            if (data.code > 0 && data.search) {
                self.show_search(data.search);
                self.update_history_entry(data.search);
                if (!self.is_finished(data.search)) {
                    self.begin_streaming();
                }
            } else {
                self.show_error(data.message || gettext('That search is no longer in your history.'));
            }
        }, function () {
            if (navigation !== self.navigation) return;
            self.show_error(gettext('That search could not be loaded.'));
        }, { request_type: 'GET' });
    },

    // describe_feeds_view.js: render a search payload from scratch (start and replay).
    show_search: function (search) {
        this.search = search;
        this.set_url_prompt(search.prompt, search.share_token);
        this.loading_search_id = search.id;
        this.$('.NB-describe-input').val(search.prompt);
        this.autosize_input();
        this.render_results(search.results || []);
        this.render_status();
        this.render_history();
        this.restore_scroll();
    },

    render_results: function (results) {
        this.rows = {};
        this.cards = {};
        var $results = this.add_site_view.make_results_container().addClass('NB-describe-results');
        this.rendered_layout = this.current_layout();
        this.$('.NB-describe-body').html($results);
        _.each(results, _.bind(function (row) {
            this.rows[row.feed_id] = row;
            $results.append(this.make_card(row));
        }, this));
        this.order_cards(_.pluck(results, 'feed_id'));
    },

    is_finished: function (search) {
        return search && (search.status === 'complete' || search.status === 'error');
    },

    // ================
    // = Live updates =
    // ================

    begin_streaming: function () {
        this.last_event_at = new Date().getTime();
        this.schedule_poll();
    },

    schedule_poll: function () {
        this.stop_polling();
        this.poll_timer = setTimeout(_.bind(this.poll_status, this), this.POLL_INTERVAL);
    },

    stop_polling: function () {
        if (this.poll_timer) {
            clearTimeout(this.poll_timer);
            this.poll_timer = null;
        }
    },

    // describe_feeds_view.js: the socket carries events as they happen; the poll only catches up when
    // the socket is disconnected or has been quiet for longer than SOCKET_GRACE.
    poll_status: function () {
        var self = this;
        this.poll_timer = null;
        if (!this.search || this.is_finished(this.search)) return;

        var socket = NEWSBLUR.reader.socket;
        var socket_live = socket && socket.connected && (new Date().getTime() - this.last_event_at) < this.SOCKET_GRACE;
        if (socket_live) {
            this.schedule_poll();
            return;
        }

        NEWSBLUR.assets.make_request('/discover/describe/status', { search_id: this.search.id }, function (data) {
            if (data.code > 0 && data.search && self.search && data.search.id === self.search.id) {
                self.apply_search_payload(data.search);
            }
            if (self.search && !self.is_finished(self.search)) {
                self.schedule_poll();
            }
        }, function () {
            if (self.search && !self.is_finished(self.search)) {
                self.schedule_poll();
            }
        }, { request_type: 'GET' });
    },

    // describe_feeds_view.js: poll catch-up touches only what changed, so cards don't flash and a prompt
    // being typed for the next search is left alone.
    apply_search_payload: function (search) {
        if (search.share_token && search.share_token !== this.search.share_token) {
            this.search.share_token = search.share_token;
            if (this.url_prompt === search.prompt) this.set_url_prompt(search.prompt, search.share_token);
        }
        var status_changed = search.status !== this.search.status ||
            search.phase !== this.search.phase ||
            search.phase_message !== this.search.phase_message ||
            (search.sub_queries || []).join('|') !== (this.search.sub_queries || []).join('|');
        var results_changed = this.results_signature(search.results) !== this.results_signature(this.displayed_rows());
        if (!status_changed && !results_changed) return;

        _.extend(this.search, _.pick(search, 'status', 'phase', 'phase_message', 'sub_queries', 'error', 'stats', 'result_count', 'completed_date'));
        if (results_changed) {
            this.pending_scroll_top = this.scroll_top();
            this.render_results(search.results || []);
            this.restore_scroll();
        }
        this.render_status();
        this.update_history_entry(this.search);
    },

    // describe_feeds_view.js: the rows in the order their cards are shown (order_cards), which is the
    // server's ranking; this.rows alone would list them by feed id.
    displayed_rows: function () {
        var rows = this.rows;
        var listed = {};
        var ordered = _.compact(_.map(this.card_order || [], function (feed_id) {
            if (listed[feed_id]) return null;
            listed[feed_id] = true;
            return rows[feed_id];
        }));
        _.each(rows, function (row, feed_id) {
            if (!listed[feed_id]) ordered.push(row);
        });
        return ordered;
    },

    results_signature: function (results) {
        return _.map(results || [], function (row) {
            return [row.feed_id, row.judged ? row.score : '-'].join(':');
        }).join(',');
    },

    handle_event: function (data) {
        if (!data || !this.search || data.search_id !== this.search.id) return;
        // describe_feeds_view.js: a "Search again" gets a new request id, so events from the run it
        // replaced are ignored.
        if (data.request_id && this.search.request_id && data.request_id !== this.search.request_id) return;
        this.last_event_at = new Date().getTime();

        switch (data.type) {
            case 'start':
                this.search.status = 'running';
                this.render_status();
                break;
            case 'phase':
                this.search.status = 'running';
                this.search.phase = data.phase;
                this.search.phase_message = data.message;
                this.render_status();
                break;
            case 'queries':
                this.search.sub_queries = data.sub_queries || [];
                this.render_status();
                break;
            case 'candidates':
                this.add_rows(data.results || []);
                if (data.order) this.order_cards(data.order);
                this.render_status();
                break;
            case 'verdicts':
                this.apply_verdicts(data.verdicts || []);
                if (data.order) this.order_cards(data.order);
                break;
            case 'remove':
                this.remove_rows(data.feed_ids || []);
                if (data.order) this.order_cards(data.order);
                this.render_status();
                break;
            case 'complete':
                this.search.status = 'complete';
                this.search.phase = 'complete';
                this.search.phase_message = '';
                this.search.result_count = data.result_count;
                this.search.stats = data.stats || this.search.stats;
                if (data.order) this.order_cards(data.order);
                this.stop_polling();
                this.render_status();
                this.update_history_entry(this.search);
                this.load_final_results();
                break;
            case 'error':
                this.search.status = 'error';
                this.search.error = data.error;
                this.stop_polling();
                this.render_status();
                this.update_history_entry(this.search);
                this.load_final_results();
                break;
            case 'usage':
                if (data.usage) {
                    this.usage = data.usage;
                    this.render_usage();
                }
                break;
        }
    },

    // describe_feeds_view.js: the finished search as stored. Its complete and error events carry only ids and
    // counts, so cards whose candidates, verdicts or removal the socket missed are put right from this once.
    load_final_results: function () {
        var self = this;
        var search_id = this.search.id;
        NEWSBLUR.assets.make_request('/discover/describe/status', { search_id: search_id }, function (data) {
            if (data.code > 0 && data.search && self.search && self.search.id === search_id) {
                self.apply_search_payload(data.search);
            }
        }, null, { request_type: 'GET' });
    },

    add_rows: function (rows) {
        var $results = this.$('.NB-describe-results');
        if (!$results.length) {
            $results = this.add_site_view.make_results_container().addClass('NB-describe-results');
            this.rendered_layout = this.current_layout();
            this.$('.NB-describe-body').html($results);
        }
        _.each(rows, _.bind(function (row) {
            if (this.rows[row.feed_id]) return;
            this.rows[row.feed_id] = row;
            var $card = this.make_card(row).addClass('NB-describe-card-new');
            $results.append($card);
            _.delay(function () { $card.removeClass('NB-describe-card-new'); }, 600);
        }, this));
    },

    apply_verdicts: function (verdicts) {
        _.each(verdicts, _.bind(function (verdict) {
            var row = this.rows[verdict.feed_id];
            if (!row) return;
            row.score = verdict.score;
            row.reason = verdict.reason;
            row.judged = true;
            var $card = this.cards[verdict.feed_id];
            if ($card) {
                $card.find('.NB-describe-match').replaceWith(this.make_match_label(row));
                $card.find('.NB-describe-reason').replaceWith(this.make_reason(row));
                $card.addClass('NB-describe-card-judged');
            }
        }, this));
    },

    remove_rows: function (feed_ids) {
        _.each(feed_ids, _.bind(function (feed_id) {
            var $card = this.cards[feed_id];
            delete this.rows[feed_id];
            delete this.cards[feed_id];
            if ($card) {
                $card.addClass('NB-describe-card-removed');
                _.delay(function () { $card.remove(); }, 400);
            }
        }, this));
    },

    // describe_feeds_view.js: reorder cards in place by feed id; unknown ids keep their position at the end.
    order_cards: function (order) {
        var $results = this.$('.NB-describe-results');
        if (!$results.length || !order) return;
        this.card_order = order;
        _.each(order, _.bind(function (feed_id) {
            var $card = this.cards[feed_id];
            if ($card) $results.append($card);
        }, this));
    },

    // =========
    // = Cards =
    // =========

    make_card: function (row) {
        var feed = _.clone(row.feed || {});
        // describe_feeds_view.js: the card and its story rows insert titles as HTML, so every title is made text
        // here and in card_stories. A site the web hunt read without saving it (row.unsaved, apps/describe/models.py
        // make_unsaved_row) arrives as plain text (apps/describe/web_preview.py clean_text) and is escaped. Every
        // feed with an id arrives as NewsBlur stores it (stored_text): index feeds, feeds the web hunt found
        // NewsBlur already had, and an unsaved find someone has saved since (hydrate_results).
        if (row.unsaved && !feed.id) {
            feed.feed_title = this.plain(feed.feed_title || row.feed_title);
            feed.tagline = this.plain(feed.tagline || row.tagline);
        } else {
            feed.feed_title = this.stored_text(feed.feed_title);
            feed.tagline = this.stored_text(feed.tagline);
        }
        var stories = this.card_stories(row);
        // describe_feeds_view.js: a site found on the web has no feed record, so its freshness comes from the
        // newest story the search read instead of saying it has none.
        if (!feed.last_story_date && stories.length) {
            feed.last_story_date = _.compact(_.pluck(stories, 'story_date')).sort().pop();
        }
        var $card = this.add_site_view.render_feed_card(feed, stories, {
            title_accessories: row.source === 'web' ? [this.make_web_icon()] : [],
            freshness_aside: this.make_match_label(row),
            lead: this.make_reason(row)
        });
        $card.addClass('NB-describe-card' + (row.judged ? ' NB-describe-card-judged' : ''));
        // describe_feeds_view.js: row.feed_id is the row's key in this search. For a site found on the web that
        // NewsBlur has not saved it is a negative number, not a feed id, so it never goes in data-feed-id.
        // Such a card carries the feed's address instead, which Try and Stats use to create the feed on demand
        // (add_site_view.js link_popular_feed) and Add uses to subscribe.
        $card.attr('data-describe-row', row.feed_id);
        if (!feed.id) {
            $card.attr('data-feed-url', feed.feed_address || row.feed_address);
        }
        this.cards[row.feed_id] = $card;
        return $card;
    },

    // describe_feeds_view.js: the stored story snapshots (apps/describe/models.py story_snapshot) as stories the
    // story title rows can draw. Searches saved before the snapshot carried story_hash and story_feed_id still
    // draw: their rows get the row key as a feed id and a made up hash, and a click tries the feed. An unsaved
    // find's snapshots are the plain text the search read, even once its feed has been saved since.
    card_stories: function (row) {
        var self = this;
        var feed_id = (row.feed && row.feed.id) || row.feed_id;
        return _.map(row.stories || [], function (story, index) {
            var timestamp = story.story_date ? self.utc_seconds(story.story_date) : null;
            var title = row.unsaved ? self.plain(story.story_title) : self.stored_text(story.story_title);
            return _.extend({}, story, {
                story_title: title,
                story_feed_id: story.story_feed_id || feed_id,
                story_hash: story.story_hash || ('describe:' + row.feed_id + ':' + index),
                story_timestamp: story.story_timestamp || (timestamp ? Math.round(timestamp) : null)
            });
        });
    },

    // describe_feeds_view.js: a snapshot's story_date is in UTC with no zone on it (apps/describe/models.py
    // story_snapshot), and Date.parse reads a date and time without a zone as the reader's local time. The
    // zone is added first, so the story row shows when the story was published.
    utc_seconds: function (iso_date) {
        var has_zone = /(Z|[+-]\d\d:?\d\d)$/i.test(iso_date);
        return Date.parse(has_zone ? iso_date : iso_date + 'Z') / 1000;
    },

    // describe_feeds_view.js: $.make inserts its text argument as HTML (jquery.newsblur.js). Everything the
    // server sends here was written by a model that read feed and web content, or typed by the user, so it is
    // escaped to plain text before it reaches $.make.
    plain: function (value) {
        return _.escape(value === null || value === undefined ? '' : String(value));
    },

    // describe_feeds_view.js: a title, tagline or story title as NewsBlur stores it can hold character references
    // ("&amp;") and markup. Whole tags are dropped, the references are kept so they still show as their
    // characters, and everything else is escaped, so what reaches the card is only ever text. A tag opens
    // the way HTML reads one, with a letter, "/", "!" or "?" right after the "<", so "x < 10 and y > 5" keeps
    // its words.
    stored_text: function (value) {
        var text = String(value === null || value === undefined ? '' : value).replace(/<[a-z\/!?][^>]*>/gi, '');
        return _.escape(text).replace(/&amp;(#\d+|#x[0-9a-f]+|[a-z][a-z0-9]*);/gi, '&$1;');
    },

    // describe_feeds_view.js: how well a feed matches, in words, after the card's freshness date. The number
    // is in the label's tooltip.
    match_level: function (row) {
        if (!row.judged || row.score === null || row.score === undefined) return 'pending';
        if (row.score >= 8) return 'strong';
        if (row.score >= 5) return 'good';
        return 'weak';
    },

    make_match_label: function (row) {
        var level = this.match_level(row);
        var labels = {
            strong: gettext('Strong match'),
            good: gettext('Good match'),
            weak: gettext('Weak match'),
            pending: gettext('Judging…')
        };
        var attrs = { className: 'NB-describe-match NB-describe-match-' + level };
        if (level !== 'pending') {
            attrs.title = interpolate(gettext('Scored %(score)s out of 10 for your description'), {score: row.score}, true);
        }
        var $label = $.make('span', attrs, labels[level]);
        if (attrs.title) {
            $label.tipsy({ gravity: 's', delayIn: 0, opacity: 1 });
        }
        return $label;
    },

    // describe_feeds_view.js: the globe explains itself with the site's own hover tooltip (tipsy), shown at once.
    make_web_icon: function () {
        var $icon = $.make('img', {
            src: '/media/img/icons/lucide/globe.svg',
            className: 'NB-describe-web-icon',
            title: gettext('Found on the web by this search. NewsBlur adds it when you try or subscribe.')
        });
        $icon.tipsy({ gravity: 's', delayIn: 0, opacity: 1 });
        return $icon;
    },

    make_reason: function (row) {
        if (row.judged && row.reason) {
            return $.make('div', { className: 'NB-describe-reason', dir: 'auto' }, this.plain(row.reason));
        }
        return $.make('div', { className: 'NB-describe-reason NB-describe-reason-pending' },
            row.matched_query ? interpolate(gettext('Matched “%(query)s”'), {query: this.plain(row.matched_query)}, true) : gettext('Waiting for a verdict…'));
    },

    // ==========
    // = Status =
    // ==========

    render_status: function () {
        var self = this;
        var search = this.search;
        var $status = this.$('.NB-describe-status');
        if (!search) {
            $status.addClass('NB-hidden').empty();
            return;
        }
        var count = _.size(this.rows);
        var is_running = !this.is_finished(search);
        var phase_index = _.indexOf(_.pluck(this.PHASES, 'id'), search.phase);
        if (search.status === 'complete') phase_index = this.PHASES.length - 1;

        var $steps = $.make('div', { className: 'NB-describe-steps' }, _.map(this.PHASES, function (phase, index) {
            var state = '';
            if (phase_index > index || search.status === 'complete') state = ' NB-done';
            else if (phase_index === index && is_running) state = ' NB-current';
            return $.make('div', { className: 'NB-describe-step' + state }, [
                $.make('span', { className: 'NB-describe-step-dot' }),
                $.make('span', { className: 'NB-describe-step-label' }, phase.label())
            ]);
        }));

        var message;
        if (search.status === 'error') {
            message = search.error || gettext('Something went wrong while searching.');
        } else if (search.status === 'complete') {
            message = count ?
                interpolate(ngettext('Found %(count)s feed that matches your description', 'Found %(count)s feeds that match your description', count), {count: count}, true) :
                gettext('No feeds matched that description. Try describing it another way.');
        } else if (search.phase_message) {
            message = search.phase_message;
        } else {
            message = gettext('Starting your search…');
        }

        var $counter = null;
        if (is_running && count) {
            $counter = $.make('span', { className: 'NB-describe-status-count' },
                interpolate(ngettext('%(count)s feed so far', '%(count)s feeds so far', count), {count: count}, true));
        }

        var $extra = [];
        if (search.sub_queries && search.sub_queries.length) {
            // describe_feeds_view.js: $.make takes a flat list of children, so the chips are concatenated in.
            $extra.push($.make('div', { className: 'NB-describe-queries' }, [
                $.make('span', { className: 'NB-describe-queries-label' }, gettext('Searching for'))
            ].concat(_.map(search.sub_queries, function (query) {
                return $.make('span', { className: 'NB-describe-query', dir: 'auto' }, self.plain(query));
            }))));
        }
        if (search.stats && search.stats.note) {
            $extra.push($.make('div', { className: 'NB-describe-usage-message' }, this.plain(search.stats.note)));
        }

        $status.removeClass('NB-hidden').toggleClass('NB-running', is_running).toggleClass('NB-error', search.status === 'error').html([
            $.make('div', { className: 'NB-describe-status-row' }, [
                $.make('div', { className: 'NB-describe-status-message' }, [
                    is_running ? $.make('span', { className: 'NB-describe-spinner' }) : null,
                    $.make('span', { className: 'NB-describe-status-text' }, this.plain(message)),
                    $counter
                ].filter(Boolean)),
                is_running || !NEWSBLUR.Globals.is_authenticated ? null : $.make('div', { className: 'NB-describe-search-again NB-modal-submit-button NB-modal-submit-grey', role: 'button' }, gettext('Search again'))
            ].filter(Boolean)),
            $steps
        ].concat($extra));
    },

    show_error: function (message) {
        this.$('.NB-describe-body').html(this.add_site_view.make_error_with_icon(message));
    },

    // describe_feeds_view.js: a search that couldn't start, said above the search on screen, which stays. The
    // next render_status clears it.
    show_notice: function (message) {
        var $status = this.$('.NB-describe-status');
        $status.find('.NB-describe-notice').remove();
        $status.removeClass('NB-hidden').append($.make('div', { className: 'NB-describe-notice' }, this.plain(message)));
    },

    // ==============
    // = Navigation =
    // ==============

    // describe_feeds_view.js: what the tryfeed "Go back" breadcrumb needs to land back on this search.
    get_origin: function () {
        if (!this.search) return {};
        var prompt = this.search.prompt || '';
        if (prompt.length > 60) prompt = prompt.substring(0, 57) + '…';
        return {
            query: prompt,
            search_id: this.search.id,
            shared_prompt: this.search.prompt,
            share_token: this.search.share_token,
            scroll_top: this.scroll_top()
        };
    },

    scrollable: function () {
        return this.$el.closest('.NB-add-site-tab-pane');
    },

    scroll_top: function () {
        var $pane = this.scrollable();
        return $pane.length ? $pane.scrollTop() : 0;
    },

    restore_scroll: function () {
        if (!this.pending_scroll_top) return;
        var scroll_top = this.pending_scroll_top;
        this.pending_scroll_top = null;
        var $pane = this.scrollable();
        _.defer(function () {
            if ($pane.length) $pane.scrollTop(scroll_top);
        });
    },

    open_upgrade: function () {
        NEWSBLUR.reader.open_premium_upgrade_modal({ highlight_feature: 'describe' });
    },

    // ===========
    // = Helpers =
    // ===========

    // describe_feeds_view.js: the server's timestamps are naive UTC (settings.TIME_ZONE is GMT), so an
    // offset-less ISO string is read as UTC rather than browser-local time.
    relative_date: function (iso_date) {
        if (!iso_date) return '';
        var date = new Date(this.utc_seconds(iso_date) * 1000);
        if (isNaN(date.getTime())) return '';
        var days_ago = Math.floor((new Date() - date) / (1000 * 60 * 60 * 24));
        if (days_ago < 1) return gettext('Today');
        if (days_ago < 7) return interpolate(ngettext('%(count)sd ago', '%(count)sd ago', days_ago), {count: days_ago}, true);
        if (days_ago < 30) {
            var weeks_ago = Math.floor(days_ago / 7);
            return interpolate(ngettext('%(count)sw ago', '%(count)sw ago', weeks_ago), {count: weeks_ago}, true);
        }
        return date.toLocaleDateString(document.documentElement.lang || undefined, { month: 'short', day: 'numeric' });
    }

});
